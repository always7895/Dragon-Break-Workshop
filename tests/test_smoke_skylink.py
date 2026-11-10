"""Offline SkyLink transport/schema tests; no installed game, DLL or named pipe used."""
import copy
import json
import unittest
from unittest import mock

from fixture import ROOT  # establishes the existing tools import path
import modops_skylink as skylink


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Pipe:
    """Nonblocking byte stream with partial writes and split response frames."""

    def __init__(self, server, response, *, split=7, write_size=9):
        self.server_pid = server.pid
        self.server, self.response = server, response
        self.split, self.write_size = split, write_size
        self.written = bytearray()
        self.reply = None
        self.closed = False

    def write(self, data):
        if self.server.stall_write:
            return 0
        count = min(self.write_size, len(data))
        self.written.extend(data[:count])
        if self.written.endswith(b"\n"):
            request = json.loads(self.written)
            self.server.actions.append(request)
            self.reply = bytearray(self.response(request))
        return count

    def read(self, size):
        if self.server.stall_read:
            return None
        if not self.reply:
            return b""
        count = min(size, self.split, len(self.reply))
        result = bytes(self.reply[:count])
        del self.reply[:count]
        return result

    def close(self):
        self.closed = True


class Server:
    def __init__(self, data=None, *, pid=42, response=None, split=7, errors=None):
        self.pid, self.data = pid, data or {}
        self.actions, self.pipes = [], []
        self.stall_write = self.stall_read = False
        self.response, self.split, self.errors = response, split, errors or {}

    def connect(self, deadline):
        def response(request):
            if self.response:
                return self.response(request)
            if request["action"] in self.errors:  # GameThread turns {"error"} into success:false
                return (json.dumps({"id": request["id"], "success": False,
                                    "error": self.errors[request["action"]]}) + "\n").encode()
            return (json.dumps({"id": request["id"], "success": True,
                                "data": self.data[request["action"]]}, ensure_ascii=False) + "\n").encode()
        pipe = Pipe(self, response, split=self.split)
        self.pipes.append(pipe)
        return pipe


def world_samples(cell_name="", cell_form="00009713", exterior=True):
    # Riverwood01 (0x9713) has no FULL name upstream: cell name is "" and cellName matches it.
    cell = {"name": cell_name, "formId": cell_form, "isExterior": exterior, "isInterior": not exterior,
            "posX": 1.5, "posY": -2, "posZ": 0}
    player = {"name": "Dragonborn", "level": 1, "cellName": cell_name,
              "worldspaceName": "Tamriel" if exterior else "interior", "posX": 1.5, "posY": -2, "posZ": 0}
    if exterior:  # upstream emits worldspace fields for exteriors only
        cell.update(worldspace="Tamriel", worldspaceFormId="0000003C")
    return {
        "get_player_info": player,
        "get_cell_info": cell,
        "get_menu_state": {"openMenus": [], "menuCount": 0, "gameIsPaused": False},
        "get_game_safety": {"safe": True, "isLoading": False, "isPaused": False,
                            "isSaving": False, "isInDialogue": False},
    }


class SkyLinkSmoke(unittest.TestCase):
    def test_fragmented_utf8_and_partial_writes_preserve_world_evidence(self):
        server = Server(world_samples(cell_name="河木鎮", cell_form="00013BAF", exterior=False), split=1)
        state = skylink.world_state(42, transport_factory=server.connect)
        self.assertTrue(state["loaded"])
        self.assertEqual(state["cell"]["formId"], "00013BAF")
        self.assertEqual(state["position"], {"x": 1.5, "y": -2, "z": 0})
        self.assertEqual(state["evidence"]["samples"]["get_player_info"]["cellName"], "河木鎮")
        self.assertTrue(all(pipe.closed for pipe in server.pipes))

    def test_unnamed_exterior_cell_loads_by_its_form_id(self):
        server = Server(world_samples())
        state = skylink.world_state(42, transport_factory=server.connect)
        self.assertTrue(state["loaded"])
        self.assertEqual(state["cell"]["formId"], "00009713")
        self.assertEqual(state["cell"]["name"], "")

    def test_wrong_pid_never_sends_request_and_closes(self):
        server = Server(world_samples(), pid=99)
        state = skylink.world_state(42, transport_factory=server.connect)
        self.assertEqual(state["status"], "UNVERIFIED")
        self.assertFalse(state["loaded"])
        self.assertEqual(server.actions, [])
        self.assertEqual(bytes(server.pipes[0].written), b"")
        self.assertTrue(server.pipes[0].closed)

    def test_all_mutating_and_unknown_actions_fail_before_connect(self):
        factory = mock.Mock()
        client = skylink.Client(42, transport_factory=factory)
        for action in ("teleport", "execute_console", "set_quest_stage", "add_item", "get_quest_stages", ""):
            with self.subTest(action=action), self.assertRaises(skylink.SkyLinkError):
                client.request(action)
        factory.assert_not_called()

    def test_read_queries_and_quest_stage_do_not_allow_extra_parameters(self):
        server = Server({"get_quest_stage": {"stage": 20}, "get_load_order": ["Skyrim.esm"],
                         "get_loaded_skse_plugins": ["SkyrimMCPPlugin"]})
        client = skylink.Client(42, transport_factory=server.connect)
        self.assertEqual(client.request("get_quest_stage", {"formId": "0003372B"}), {"stage": 20})
        self.assertEqual(client.request("get_load_order"), ["Skyrim.esm"])
        self.assertEqual(client.request("get_loaded_skse_plugins"), ["SkyrimMCPPlugin"])
        for action, params in (("get_cell_info", {"command": "coc riverwood"}),
                               ("get_quest_stage", {"formId": "0003372B", "stage": 200}),
                               ("get_quest_stage", {"formId": "0003372B; quit"}),
                               ("get_quest_stage", {})):
            with self.subTest(params=params), self.assertRaises(skylink.SkyLinkError):
                client.request(action, params)
        self.assertEqual(len(server.actions), 3)

    def test_stalled_read_and_write_share_bounded_request_deadline(self):
        for stall in ("stall_read", "stall_write"):
            with self.subTest(stall=stall):
                clock = Clock()
                server = Server(world_samples())
                setattr(server, stall, True)
                client = skylink.Client(42, timeout=0.02, transport_factory=server.connect)
                with mock.patch.object(skylink.time, "monotonic", clock.monotonic), \
                        mock.patch.object(skylink.time, "sleep", clock.sleep):
                    with self.assertRaises(skylink.SkyLinkError):
                        client.request("get_cell_info")
                self.assertLessEqual(clock.now, 0.021)
                self.assertTrue(server.pipes[0].closed)

    def test_connection_time_is_part_of_request_deadline(self):
        clock = Clock()
        server = Server(world_samples())
        def connect(deadline):
            clock.now = deadline + 1
            return server.connect(deadline)
        client = skylink.Client(42, timeout=0.02, transport_factory=connect)
        with mock.patch.object(skylink.time, "monotonic", clock.monotonic):
            with self.assertRaises(skylink.SkyLinkError):
                client.request("get_player_info")
        self.assertEqual(server.actions, [])
        self.assertTrue(server.pipes[0].closed)

    def test_response_bound_covers_unterminated_and_terminated_frames(self):
        for tail in (b"", b"\n"):
            server = Server(response=lambda request: b"x" * 257 + tail, split=4096)
            client = skylink.Client(42, max_bytes=256, transport_factory=server.connect)
            with self.subTest(tail=tail), self.assertRaises(skylink.SkyLinkError):
                client.request("get_player_info")
            self.assertTrue(server.pipes[0].closed)

    def test_rejects_malformed_mismatched_and_ambiguous_responses(self):
        responses = (
            lambda r: b"\xff\n",
            lambda r: b"{broken}\n",
            lambda r: b"[]\n",
            lambda r: b'{"id":"other","success":true,"data":{}}\n',
            lambda r: json.dumps({"id": r["id"], "success": 1, "data": {}}).encode() + b"\n",
            lambda r: ('{"id":"' + r["id"] + '","success":true,"success":false,"data":{}}\n').encode(),
            lambda r: ('{"id":"' + r["id"] + '","success":true,"data":NaN}\n').encode(),
            lambda r: json.dumps({"id": r["id"], "success": True}).encode() + b"\n",
            lambda r: json.dumps({"id": r["id"], "success": False, "error": "not ready"}).encode() + b"\n",
            lambda r: b"{}\n{}\n",
            lambda r: b'{"unfinished":true}',
        )
        for index, response in enumerate(responses):
            server = Server(response=response, split=4096)
            with self.subTest(index=index), self.assertRaises(skylink.SkyLinkError):
                skylink.Client(42, transport_factory=server.connect).request("get_player_info")
            self.assertTrue(server.pipes[0].closed)

    def test_main_menu_loading_and_null_player_never_count_as_world(self):
        variants = [
            ("get_menu_state", {"openMenus": ["InventoryMenu"], "menuCount": 1}),
            # Upstream does not enumerate Main Menu: paused/saving also veto entry.
            ("get_menu_state", {"gameIsPaused": True}),
            ("get_game_safety", {"safe": False, "isSaving": True}),
            ("get_game_safety", {"isLoading": True}),
            ("get_game_safety", {"isInDialogue": True}),  # MINOR-2: dialogue opens no upstream menu
            ("get_player_info", None),
            ("get_cell_info", {"formId": "00000000"}),
        ]
        for action, change in variants:
            samples = world_samples()
            if action == "get_player_info":
                samples[action] = change
            else:
                samples[action].update(change)
            with self.subTest(action=action, change=change):
                state = skylink.world_state(42, transport_factory=Server(samples).connect)
                self.assertEqual(state["status"], "UNVERIFIED")
                self.assertFalse(state["loaded"])

    def test_main_menu_and_player_errors_arrive_as_success_false_envelopes(self):
        # Upstream turns {"error"} results into success:false; that must never count as data.
        for action, error in (("get_cell_info", "Cell not available"),
                              ("get_player_info", "Player not available")):
            server = Server(world_samples(), errors={action: error})
            with self.subTest(action=action):
                state = skylink.world_state(42, transport_factory=server.connect)
                self.assertEqual(state["status"], "UNVERIFIED")
                self.assertNotIn(action, state["evidence"]["samples"])

    def test_server_error_text_reaches_the_reason_escaped_and_capped(self):
        hostile = "A" * 5000 + "\x1b[2J\n"
        server = Server(world_samples(), response=lambda request: (json.dumps(
            {"id": request["id"], "success": False, "error": hostile}) + "\n").encode())
        state = skylink.world_state(42, transport_factory=server.connect)
        self.assertEqual(state["status"], "UNVERIFIED")
        self.assertLess(len(state["reason"]), 400)
        self.assertNotIn("\x1b", state["reason"])
        self.assertNotIn("\n", state["reason"])

    def test_incomplete_or_transitioning_samples_fail_closed(self):
        for action, field, value in (
            ("get_player_info", "cellName", "Whiterun"),
            ("get_player_info", "posX", None),
            ("get_player_info", "posX", 10**400),
            ("get_player_info", "level", False),
            ("get_cell_info", "formId", "garbage"),
            ("get_cell_info", "name", None),
            ("get_menu_state", "openMenus", None),
            ("get_menu_state", "menuCount", 3),
            ("get_game_safety", "safe", 1),
            ("get_game_safety", "isLoading", None),
            ("get_game_safety", "isSaving", None),
            ("get_game_safety", "isInDialogue", True),
            ("get_game_safety", "isInDialogue", None),
            ("get_cell_info", "isExterior", "yes"),
            ("get_cell_info", "isInterior", True),
            ("get_cell_info", "worldspaceFormId", "00000000"),
            ("get_cell_info", "worldspace", "Blackreach"),
            ("get_player_info", "worldspaceName", "Blackreach"),
            ("get_player_info", "posX", 90000),
        ):
            samples = copy.deepcopy(world_samples())
            samples[action][field] = value
            with self.subTest(action=action, field=field):
                state = skylink.world_state(42, transport_factory=Server(samples).connect)
                self.assertFalse(state["loaded"])
                self.assertEqual(state["status"], "UNVERIFIED")

    def test_invalid_pid_and_bounds_never_connect(self):
        for pid in (None, 0, -1, True, 2**32, "42"):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                skylink.Client(pid)
        for options in ({"timeout": 0}, {"timeout": float("inf")}, {"timeout": True},
                        {"max_bytes": skylink.MAX_FRAME_BYTES + 1}, {"max_bytes": 0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                skylink.Client(42, **options)
        state = skylink.world_state(0)
        self.assertFalse(state["loaded"])
        self.assertEqual(state["status"], "UNVERIFIED")


class WritePipeSmoke(unittest.TestCase):
    def test_a_closed_pipe_on_write_fails_at_once_instead_of_spinning_to_the_deadline(self):
        pipe = object.__new__(skylink._WindowsPipe)
        pipe.handle = 1
        pipe.api = mock.Mock()
        pipe.api.WriteFile.return_value = 0
        with mock.patch.object(skylink.ctypes, "get_last_error", return_value=232), \
                self.assertRaises(skylink.SkyLinkError):
            pipe.write(b"{}\n")
        self.assertEqual(pipe.api.WriteFile.call_count, 1)
