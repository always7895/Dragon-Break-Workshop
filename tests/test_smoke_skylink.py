"""Offline SkyLink transport/schema tests; no installed game, DLL or named pipe used."""
import copy, json, unittest
from unittest import mock
from fixture import ROOT  # noqa: F401
import modops_skylink as skylink

class Clock:
    now = 0.0
    monotonic = lambda self: self.now
    sleep = lambda self, s: setattr(self, "now", self.now + s)

class Pipe:
    """Nonblocking byte stream with partial writes and split response frames."""
    def __init__(self, server, response, *, split=7, write_size=9):
        self.server_pid, self.server, self.response, self.split, self.write_size = server.pid, server, response, split, write_size
        self.written, self.reply, self.closed = bytearray(), None, False
    def write(self, data):
        if self.server.stall_write: return 0
        c = min(self.write_size, len(data))
        self.written.extend(data[:c])
        if self.written.endswith(b"\n"):
            req = json.loads(self.written)
            self.server.actions.append(req)
            self.reply = bytearray(self.response(req))
        return c
    def read(self, size):
        if self.server.stall_read: return None
        if not self.reply: return b""
        c = min(size, self.split, len(self.reply))
        res, self.reply = bytes(self.reply[:c]), self.reply[c:]
        return res
    close = lambda self: setattr(self, "closed", True)

class Server:
    def __init__(self, data=None, *, pid=42, response=None, split=7, errors=None):
        self.pid, self.data, self.actions, self.pipes, self.response, self.split, self.errors = pid, data or {}, [], [], response, split, errors or {}
        self.stall_write = self.stall_read = False
    def connect(self, deadline):
        def resp(req):
            if self.response: return self.response(req)
            if req["action"] in self.errors: return (json.dumps({"id": req["id"], "success": False, "error": self.errors[req["action"]]}) + "\n").encode()
            return (json.dumps({"id": req["id"], "success": True, "data": self.data[req["action"]]}, ensure_ascii=False) + "\n").encode()
        pipe = Pipe(self, resp, split=self.split)
        self.pipes.append(pipe)
        return pipe

def world_samples(cell_name="", cell_form="00009713", exterior=True):
    cell = {"name": cell_name, "formId": cell_form, "isExterior": exterior, "isInterior": not exterior, "posX": 1.5, "posY": -2, "posZ": 0}
    if exterior: cell.update(worldspace="Tamriel", worldspaceFormId="0000003C")
    return {"get_player_info": {"name": "Dragonborn", "level": 1, "cellName": cell_name, "worldspaceName": "Tamriel" if exterior else "interior", "posX": 1.5, "posY": -2, "posZ": 0},
            "get_cell_info": cell, "get_menu_state": {"openMenus": [], "menuCount": 0, "gameIsPaused": False},
            "get_game_safety": {"safe": True, "isLoading": False, "isPaused": False, "isSaving": False, "isInDialogue": False}}

class SkyLinkSmoke(unittest.TestCase):
    def test_world_state_utf8_unnamed_cell_and_wrong_pid(self):
        s1 = Server(world_samples(cell_name="河木鎮", cell_form="00013BAF", exterior=False), split=1)
        st1 = skylink.world_state(42, transport_factory=s1.connect)
        self.assertEqual((True, "00013BAF", {"x": 1.5, "y": -2, "z": 0}, "河木鎮", True), (st1["loaded"], st1["cell"]["formId"], st1["position"], st1["evidence"]["samples"]["get_player_info"]["cellName"], all(p.closed for p in s1.pipes)))
        st2 = skylink.world_state(42, transport_factory=Server(world_samples()).connect)
        self.assertEqual((True, "00009713", ""), (st2["loaded"], st2["cell"]["formId"], st2["cell"]["name"]))
        s3 = Server(world_samples(), pid=99)
        st3 = skylink.world_state(42, transport_factory=s3.connect)
        self.assertEqual(("UNVERIFIED", False, [], b"", True), (st3["status"], st3["loaded"], s3.actions, bytes(s3.pipes[0].written), s3.pipes[0].closed))
    def test_action_whitelist_and_parameter_validation(self):
        factory = mock.Mock()
        c0 = skylink.Client(42, transport_factory=factory)
        for action in ("teleport", "execute_console", "set_quest_stage", "add_item", "get_quest_stages", ""):
            with self.subTest(action=action), self.assertRaises(skylink.SkyLinkError): c0.request(action)
        factory.assert_not_called()
        srv = Server({"get_quest_stage": {"stage": 20}, "get_load_order": ["Skyrim.esm"], "get_loaded_skse_plugins": ["SkyrimMCPPlugin"]})
        c1 = skylink.Client(42, transport_factory=srv.connect)
        self.assertEqual(({"stage": 20}, ["Skyrim.esm"], ["SkyrimMCPPlugin"]), (c1.request("get_quest_stage", {"formId": "0003372B"}), c1.request("get_load_order"), c1.request("get_loaded_skse_plugins")))
        for act, params in (("get_cell_info", {"command": "coc riverwood"}), ("get_quest_stage", {"formId": "0003372B", "stage": 200}), ("get_quest_stage", {"formId": "0003372B; quit"}), ("get_quest_stage", {})):
            with self.subTest(params=params), self.assertRaises(skylink.SkyLinkError): c1.request(act, params)
        self.assertEqual(len(srv.actions), 3)
    def test_deadlines_bounds_and_malformed_responses(self):
        for stall in ("stall_read", "stall_write"):
            with self.subTest(stall=stall):
                clk, srv = Clock(), Server(world_samples())
                setattr(srv, stall, True)
                with mock.patch.object(skylink.time, "monotonic", clk.monotonic), mock.patch.object(skylink.time, "sleep", clk.sleep), self.assertRaises(skylink.SkyLinkError):
                    skylink.Client(42, timeout=0.02, transport_factory=srv.connect).request("get_cell_info")
                self.assertTrue(clk.now <= 0.021 and srv.pipes[0].closed)
        clk2, srv2 = Clock(), Server(world_samples())
        with mock.patch.object(skylink.time, "monotonic", clk2.monotonic), self.assertRaises(skylink.SkyLinkError):
            skylink.Client(42, timeout=0.02, transport_factory=lambda dl: (setattr(clk2, "now", dl + 1), srv2.connect(dl))[1]).request("get_player_info")
        self.assertTrue(srv2.actions == [] and srv2.pipes[0].closed)
        for tail in (b"", b"\n"):
            srv = Server(response=lambda req: b"x" * 257 + tail, split=4096)
            with self.subTest(tail=tail), self.assertRaises(skylink.SkyLinkError): skylink.Client(42, max_bytes=256, transport_factory=srv.connect).request("get_player_info")
            self.assertTrue(srv.pipes[0].closed)
        responses = (lambda r: b"\xff\n", lambda r: b"{broken}\n", lambda r: b"[]\n", lambda r: b'{"id":"other","success":true,"data":{}}\n',
                     lambda r: json.dumps({"id": r["id"], "success": 1, "data": {}}).encode() + b"\n", lambda r: f'{{"id":"{r["id"]}","success":true,"success":false,"data":{{}}}}\n'.encode(),
                     lambda r: f'{{"id":"{r["id"]}","success":true,"data":NaN}}\n'.encode(), lambda r: json.dumps({"id": r["id"], "success": True}).encode() + b"\n",
                     lambda r: json.dumps({"id": r["id"], "success": False, "error": "not ready"}).encode() + b"\n", lambda r: b"{}\n{}\n", lambda r: b'{"unfinished":true}')
        for idx, resp in enumerate(responses):
            srv = Server(response=resp, split=4096)
            with self.subTest(index=idx), self.assertRaises(skylink.SkyLinkError): skylink.Client(42, transport_factory=srv.connect).request("get_player_info")
            self.assertTrue(srv.pipes[0].closed)
    def test_non_world_errors_and_invalid_samples(self):
        for act, chg in (("get_menu_state", {"openMenus": ["InventoryMenu"], "menuCount": 1}), ("get_menu_state", {"gameIsPaused": True}), ("get_game_safety", {"safe": False, "isSaving": True}),
                         ("get_game_safety", {"isLoading": True}), ("get_game_safety", {"isInDialogue": True}), ("get_player_info", None), ("get_cell_info", {"formId": "00000000"})):
            samples = world_samples()
            if act == "get_player_info": samples[act] = chg
            else: samples[act].update(chg)
            with self.subTest(action=act, change=chg):
                st = skylink.world_state(42, transport_factory=Server(samples).connect)
                self.assertEqual(("UNVERIFIED", False), (st["status"], st["loaded"]))
        for act, err in (("get_cell_info", "Cell not available"), ("get_player_info", "Player not available")):
            with self.subTest(action=act):
                st = skylink.world_state(42, transport_factory=Server(world_samples(), errors={act: err}).connect)
                self.assertTrue(st["status"] == "UNVERIFIED" and act not in st["evidence"]["samples"])
        st_h = skylink.world_state(42, transport_factory=Server(world_samples(), response=lambda r: (json.dumps({"id": r["id"], "success": False, "error": "A" * 5000 + "\x1b[2J\n"}) + "\n").encode()).connect)
        self.assertTrue(st_h["status"] == "UNVERIFIED" and len(st_h["reason"]) < 400 and "\x1b" not in st_h["reason"] and "\n" not in st_h["reason"])
        for act, fld, val in (("get_player_info", "cellName", "Whiterun"), ("get_player_info", "posX", None), ("get_player_info", "posX", 10**400), ("get_player_info", "level", False),
                              ("get_cell_info", "formId", "garbage"), ("get_cell_info", "name", None), ("get_menu_state", "openMenus", None), ("get_menu_state", "menuCount", 3),
                              ("get_game_safety", "safe", 1), ("get_game_safety", "isLoading", None), ("get_game_safety", "isSaving", None), ("get_game_safety", "isInDialogue", True),
                              ("get_game_safety", "isInDialogue", None), ("get_cell_info", "isExterior", "yes"), ("get_cell_info", "isInterior", True), ("get_cell_info", "worldspaceFormId", "00000000"),
                              ("get_cell_info", "worldspace", "Blackreach"), ("get_player_info", "worldspaceName", "Blackreach"), ("get_player_info", "posX", 90000)):
            samples = copy.deepcopy(world_samples())
            samples[act][fld] = val
            with self.subTest(action=act, field=fld):
                st = skylink.world_state(42, transport_factory=Server(samples).connect)
                self.assertEqual((False, "UNVERIFIED"), (st["loaded"], st["status"]))
        for pid in (None, 0, -1, True, 2**32, "42"):
            with self.subTest(pid=pid), self.assertRaises(ValueError): skylink.Client(pid)
        for opts in ({"timeout": 0}, {"timeout": float("inf")}, {"timeout": True}, {"max_bytes": skylink.MAX_FRAME_BYTES + 1}, {"max_bytes": 0}):
            with self.subTest(options=opts), self.assertRaises(ValueError): skylink.Client(42, **opts)
        self.assertEqual((False, "UNVERIFIED"), (skylink.world_state(0)["loaded"], skylink.world_state(0)["status"]))

class WritePipeSmoke(unittest.TestCase):
    def test_a_closed_pipe_on_write_fails_at_once_instead_of_spinning_to_the_deadline(self):
        pipe = object.__new__(skylink._WindowsPipe)
        pipe.handle, pipe.api = 1, mock.Mock()
        pipe.api.WriteFile.return_value = 0
        with mock.patch.object(skylink.ctypes, "get_last_error", return_value=232), self.assertRaises(skylink.SkyLinkError): pipe.write(b"{}\n")
        self.assertEqual(pipe.api.WriteFile.call_count, 1)
