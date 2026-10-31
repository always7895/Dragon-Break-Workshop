"""Synthetic S1b qualification. No fixture is a production compatibility receipt."""
import contextlib
import copy
import hashlib
import io
import itertools
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops, run
import test_modops_performance_target as performance
import test_modops_autopilot as ap_fixtures

runtime = modops.toolkit_sibling("hardware_inventory")
H = hashlib.sha256(b"synthetic qualification receipt, not live evidence").hexdigest()
EXE = hashlib.sha256(b"synthetic Skyrim executable").hexdigest()


def fixture():
    inventory = performance.machine()
    mapping = {"version": "fixture-1", "runtime": "1.7.104", "source": "https://example.invalid/official-fixture", "evidence_sha256": H}
    data = [{"name_sha256": H, "sha256": H}]
    game = {"state": "FOUND", "install_root": "X:/example/Skyrim Special Edition", "install_root_sha256": H,
            "store": "Steam", "edition": "AE", "runtime": "1.7.104", "file_version": "1.7.104.0",
            "executable_sha256": EXE, "data": data, "data_sha256": runtime.digest(data), "language": "english",
            "update": {"buildid": "123", "stateflags": "4", "lastupdated": "100", "autoupdatebehavior": "1",
                       "bytestodownload": "0", "bytesdownloaded": "0", "language": "english"}}
    facts = {"os": {"system": "Windows", "architecture": "x64", "build": "10.0.26300", "ubr": 123},
             "game": game, "pagefile": {"configured": [{"mode": "SYSTEM_MANAGED", "initial_mib": 0, "maximum_mib": 0}],
                                       "allocated_bytes": None, "allocation_status": "UNKNOWN", "mutation_allowed": False}, "unknown": []}
    matrix = {"schema": "modops.runtime-support-matrix.v1", "revision": 1, "default_game": "steam-ae-1.7.104",
              "windows": [facts["os"] | {"qualification_sha256": H}],
              "games": [{"id": "steam-ae-1.7.104", "store": "Steam", "edition": "AE", "runtime": "1.7.104",
                         "file_version": "1.7.104.0", "status": "QUALIFIED", "qualification_sha256": H,
                         "executable_sha256": EXE, "data_sha256": game["data_sha256"], "languages": ["english"],
                         "skse": mapping, "crash_logger": copy.deepcopy(mapping), "required_plugin_abis": [copy.deepcopy(mapping)],
                         "reshade": {"status": "NOT_SELECTED"}, "reason": "synthetic contract fixture only"}]}
    return inventory, facts, matrix


def capture_pipeline_fixture(*, game_root, previous=None, check=lambda: None, qualified=True):
    """Explicit synthetic S1b inputs for the existing 1.6.1170 pipeline fixture."""
    check()
    inventory, facts, matrix = fixture()
    game = facts["game"]
    game.update(install_root=modops.redact_path(game_root), install_root_sha256=modops.path_digest(game_root),
                runtime="1.6.1170", file_version="1.6.1170.0")
    row = matrix["games"][0]
    row.update(runtime=game["runtime"], file_version=game["file_version"])
    for mapping in (row["skse"], row["crash_logger"], *row["required_plugin_abis"]):
        mapping["runtime"] = game["runtime"]
    if not qualified:
        row["status"] = "NOT_QUALIFIED"
    return runtime.supported_inventory(inventory, facts, matrix, previous)


def manifest(root, **overrides):
    fields = {"appid": "489830", "installdir": root.name, "buildid": "123", "StateFlags": "4", "LastUpdated": "100",
              "AutoUpdateBehavior": "1", "BytesToDownload": "0", "BytesDownloaded": "0", "LastOwner": "private-account"}
    fields.update(overrides)
    text = '"AppState"\n{\n' + ''.join(f'"{k}" "{v}"\n' for k, v in fields.items())
    return text + '"UserConfig" { "language" "english" }\n}\n'


class SupportedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.inventory, self.facts, self.matrix = fixture()

    def result(self, previous=None):
        return runtime.supported_inventory(self.inventory, self.facts, self.matrix, previous)

    def refused(self, expected, reason):
        value = self.result()
        self.assertEqual(value["status"], expected)
        self.assertIn(reason, value["reasons"])
        self.assertEqual(value["invalidates"], ["plan", "acquisition", "installation", "qa", "promotion"])
        self.assertFalse(value["authorizes_mutation"])
        self.assertIsNotNone(value["handoff"])

    def test_supported_windows_build_is_required(self):
        self.assertEqual(self.result()["status"], "QUALIFIED")
        self.matrix["windows"] = []
        self.refused("NOT_QUALIFIED", "OS_BUILD_NOT_QUALIFIED")
        self.facts["os"]["build"] = None
        self.refused("UNKNOWN", "OS_IDENTITY_UNKNOWN")

    def test_supported_game_store_edition_runtime_tuple_is_required(self):
        for key, value in (("store", "Other"), ("edition", "VR"), ("runtime", "1.7.99")):
            with self.subTest(key=key):
                old = self.facts["game"][key]
                self.facts["game"][key] = value
                self.refused("NOT_QUALIFIED", "GAME_TUPLE_NOT_QUALIFIED")
                self.facts["game"][key] = old

    def test_steam_ae_1_7_104_binds_exact_executable_hash(self):
        value = self.result()
        self.assertEqual(value["status"], "QUALIFIED")
        self.assertEqual(value["binding"]["runtime"]["game"]["executable_sha256"], EXE)
        self.facts["game"]["executable_sha256"] = "a" * 64
        self.refused("NOT_QUALIFIED", "GAME_EXECUTABLE_SHA256_MISMATCH")
        self.facts["game"]["executable_sha256"] = EXE
        self.facts["game"]["file_version"] = "1.7.104.1"
        self.refused("NOT_QUALIFIED", "GAME_FILE_VERSION_MISMATCH")

    def test_base_game_mapping_does_not_invent_plugin_qualification(self):
        row = self.matrix["games"][0]
        row["crash_logger"] = row["required_plugin_abis"] = None
        value = self.result()
        self.assertEqual(value["status"], "QUALIFIED")
        self.assertEqual(value["qualification_scope"], "BASE_GAME_SKSE")
        self.assertFalse(value["runtime_accepted"])
        row["skse"] = None
        with self.assertRaises(ValueError):
            runtime.validate_matrix(self.matrix)

    def test_unqualified_and_absent_identity_bindings_remain_comparable(self):
        self.matrix["games"][0]["status"] = "NOT_QUALIFIED"
        old = self.result()
        self.assertTrue(runtime.valid_binding(old))
        self.assertEqual(self.result(old)["status"], "NOT_QUALIFIED")
        self.facts["game"] = None
        old = self.result()
        self.assertTrue(runtime.valid_binding(old))
        self.assertEqual(self.result(old)["status"], "NOT_QUALIFIED")
        self.facts["game"] = fixture()[1]["game"]
        self.assertEqual(self.result(old)["reasons"], ["GAME_IDENTITY_DRIFT"])
        old["status"] = "HARD_STOP"
        self.assertEqual(self.result(old)["reasons"], ["PREVIOUS_BINDING_INVALID"])

    def test_other_build_requires_explicit_current_matrix_row(self):
        self.facts["game"].update(store="GOG", runtime="1.6.1179", file_version="1.6.1179.0")
        self.refused("NOT_QUALIFIED", "GAME_TUPLE_NOT_QUALIFIED")
        row = copy.deepcopy(self.matrix["games"][0])
        row.update(id="gog-ae-1.6.1179", store="GOG", runtime="1.6.1179", file_version="1.6.1179.0")
        for key in ("skse", "crash_logger"):
            row[key]["runtime"] = "1.6.1179"
        row["required_plugin_abis"][0]["runtime"] = "1.6.1179"
        self.matrix["games"].append(row)
        self.assertEqual(self.result()["status"], "QUALIFIED")
        row["status"] = "NOT_QUALIFIED"
        self.refused("NOT_QUALIFIED", "GAME_ROW_NOT_QUALIFIED")

    def test_absent_or_unrecognized_game_returns_exact_handoff(self):
        for state in ("ABSENT", "AMBIGUOUS", "UNREADABLE"):
            self.facts["game"]["state"] = state
            self.refused("NOT_QUALIFIED", "GAME_INSTALL_ABSENT_OR_UNRECOGNIZED")
            handoff = self.result()["handoff"]
            self.assertEqual(handoff["observed"]["state"], state)
            self.assertEqual(handoff["expected"]["default_game"], "steam-ae-1.7.104")
            self.assertIn("owner-only", handoff["action"])

    def test_store_or_epic_without_supported_skse_mapping_is_not_qualified(self):
        for store in ("Windows Store", "Epic"):
            self.facts["game"]["store"] = store
            self.refused("NOT_QUALIFIED", "GAME_TUPLE_NOT_QUALIFIED")
        self.facts["game"]["store"] = "Steam"
        self.matrix["games"][0]["skse"] = None
        self.refused("NOT_QUALIFIED", "MATRIX_INVALID")

    def test_game_hash_or_runtime_drift_hard_stops_and_invalidates_dependents(self):
        old = self.result()
        for key, changed in (("executable_sha256", "f" * 64), ("runtime", "1.7.105"), ("file_version", "1.7.104.1"), ("data_sha256", "a" * 64)):
            with self.subTest(key=key):
                previous = self.facts["game"][key]
                self.facts["game"][key] = changed
                value = self.result(old)
                self.assertEqual((value["status"], value["reasons"]), ("HARD_STOP", ["GAME_IDENTITY_DRIFT"]))
                self.assertEqual(value["invalidates"], runtime.INVALIDATES)
                self.facts["game"][key] = previous
        self.assertEqual(self.result(old)["status"], "QUALIFIED")

    def test_update_state_capture_never_changes_steam_account_or_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "steamapps" / "common" / "Skyrim Special Edition"
            root.mkdir(parents=True)
            path = root.parent.parent / "appmanifest_489830.acf"
            path.write_text(manifest(root), encoding="utf-8")
            account = Path(temp) / "loginusers.vdf"
            account.write_bytes(b"private untouched account data")
            before = {p: p.read_bytes() for p in (path, account)}
            state = runtime.steam_state(root)
            self.assertEqual(state, self.facts["game"]["update"])
            self.assertNotIn("private-account", json.dumps(state))
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.facts["game"]["update"]["stateflags"] = "6"
            self.refused("NOT_QUALIFIED", "GAME_UPDATE_PENDING")

    def test_texture_ini_and_pagefile_variants_are_explicit_machine_inputs(self):
        old = self.result()
        variants = old["binding"]["variants"]
        self.assertEqual(variants["texture_resolution_alternatives"], [1024, 2048, 4096])
        self.assertEqual({r["id"] for r in variants["ini_alternatives"]}, {"display-native", "owner-supplied"})
        self.assertEqual(variants["cpu_bottleneck"]["status"], "UNKNOWN")
        self.assertEqual(variants["vram_headroom"]["status"], "UNKNOWN")
        self.assertEqual(variants["selection_status"], "UNSELECTED")
        self.facts["pagefile"]["configured"] = [{"mode": "FIXED_LIMITS", "initial_mib": 4096, "maximum_mib": 8192}]
        self.assertEqual(self.result(old)["status"], "NOT_QUALIFIED")
        self.assertNotEqual(self.result()["binding_sha256"], old["binding_sha256"])
        self.facts["pagefile"] = None
        self.refused("UNKNOWN", "PAGEFILE_UNKNOWN")

    def test_pagefile_capture_never_writes_os_setting(self):
        class Key:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        registry = types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, REG_MULTI_SZ=7,
            OpenKey=lambda *args: Key(),
            QueryValueEx=lambda *args: ([r"C:\private-owner\pagefile.sys 0 0", r"D:\pagefile.sys 4096 8192"], 7))
        # The registry object exposes reads only. A setter/child operation fails.
        with patch.dict(sys.modules, winreg=registry), patch.object(runtime.os, "name", "nt"):
            value = runtime.pagefile_state()
        self.assertEqual(value["configured"], [{"mode": "FIXED_LIMITS", "initial_mib": 4096, "maximum_mib": 8192},
                                              {"mode": "SYSTEM_MANAGED", "initial_mib": 0, "maximum_mib": 0}])
        self.assertFalse(value["mutation_allowed"])
        self.assertIsNone(value["allocated_bytes"])
        self.assertNotIn("private-owner", json.dumps(value))

    def test_os_build_outside_matrix_is_not_qualified(self):
        for key, value in (("build", "10.0.99999"), ("ubr", 124), ("architecture", "ARM64"), ("system", "Linux")):
            old = self.facts["os"][key]
            self.facts["os"][key] = value
            self.refused("NOT_QUALIFIED", "OS_BUILD_NOT_QUALIFIED")
            self.facts["os"][key] = old

    def test_os_driver_display_update_changes_invalidate_plan_and_qa(self):
        old = self.result()
        changes = [(self.facts["os"], "ubr", 999), (self.inventory["primary_gpu"], "driver_version", "different"),
                   (self.inventory["primary_display"], "width", 800), (self.facts["game"]["update"], "lastupdated", "200")]
        for target, key, value in changes:
            was = target[key]
            target[key] = value
            result = self.result(old)
            self.assertEqual((result["status"], result["reasons"]), ("NOT_QUALIFIED", ["MACHINE_BINDING_CHANGED"]))
            self.assertEqual(result["invalidates"], runtime.INVALIDATES)
            target[key] = was

    def test_unreadable_or_tampered_binding_never_qualifies(self):
        old = self.result()
        old["binding"]["runtime"]["game"]["executable_sha256"] = "f" * 64
        self.assertEqual(self.result(old)["reasons"], ["PREVIOUS_BINDING_INVALID"])
        self.facts["unknown"] = ["game.update"]
        self.refused("UNKNOWN", "UNKNOWN_game.update")
        self.facts["unknown"] = []
        self.inventory["fingerprint"]["complete"] = False
        self.refused("UNKNOWN", "MACHINE_INPUT_UNKNOWN")

    def test_missing_language_data_and_update_are_not_pass(self):
        self.facts["game"]["language"] = "unqualified"
        self.refused("NOT_QUALIFIED", "GAME_LANGUAGE_NOT_QUALIFIED")
        self.facts["game"]["language"] = "english"
        self.facts["game"]["data"] = []
        self.refused("UNKNOWN", "GAME_IDENTITY_UNKNOWN")
        self.facts["game"]["data"] = [{"name_sha256": H, "sha256": H}]
        self.facts["game"]["update"] = None
        self.refused("UNKNOWN", "GAME_UPDATE_UNKNOWN")

    def test_incomplete_and_duplicate_matrix_rows_are_rejected(self):
        for key, value in (("schema", "other"), ("revision", True), ("default_game", "missing")):
            matrix = copy.deepcopy(self.matrix)
            matrix[key] = value
            with self.assertRaises(ValueError):
                runtime.validate_matrix(matrix)
        for collection in ("windows", "games"):
            matrix = copy.deepcopy(self.matrix)
            matrix[collection].append(copy.deepcopy(matrix[collection][0]))
            with self.assertRaises(ValueError):
                runtime.validate_matrix(matrix)
        for key, value in (("qualification_sha256", None), ("languages", []), ("reshade", {"status": "QUALIFIED"}),
                           ("required_plugin_abis", []), ("status", "PASS"), ("id", ""), ("reason", ""), ("file_version", "1.7.104")):
            matrix = copy.deepcopy(self.matrix)
            matrix["games"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                runtime.validate_matrix(matrix)
        matrix = copy.deepcopy(self.matrix)
        matrix["games"][0]["unexpected"] = True
        with self.assertRaises(ValueError):
            runtime.validate_matrix(matrix)
        matrix = copy.deepcopy(self.matrix)
        matrix["windows"][0]["architecture"] = "ARM64"
        with self.assertRaises(ValueError):
            runtime.validate_matrix(matrix)

    def test_manifest_malformed_missing_duplicate_and_foreign_are_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "steamapps" / "common" / "Skyrim Special Edition"
            root.mkdir(parents=True)
            path = root.parent.parent / "appmanifest_489830.acf"
            good = manifest(root)
            bad = [good + 'garbage garbage', good[:-2], good.replace('"appid" "489830"', '"appid" "999"'),
                   good.replace('"buildid" "123"', '"buildid" "123"\n"buildid" "124"'),
                   good.replace('"StateFlags" "4"', ''), good.replace('"language" "english"', ''),
                   good + '{ "x" "y" }', '"x" }', good + '"dangling"']
            for text in bad:
                path.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(ValueError):
                    runtime.steam_state(root)
            path.write_text(good, encoding="utf-8")
            with patch.object(runtime, "hash_file", return_value="0" * 64), self.assertRaises(ValueError):
                runtime.steam_state(root)
            self.assertIsNone(runtime.steam_state(Path(temp)))

    def test_pagefile_malformed_values_are_unknown_not_disabled(self):
        class Key:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        registry = types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, REG_MULTI_SZ=7, OpenKey=lambda *args: Key())
        for values, kind in (([], 1), (["bad"], 7), (["C:\\pagefile.sys 9 1"], 7), (["C:\\pagefile.sys 0 1"], 7)):
            registry.QueryValueEx = lambda *args: (values, kind)
            with patch.dict(sys.modules, winreg=registry), patch.object(runtime.os, "name", "nt"), self.assertRaises(ValueError):
                runtime.pagefile_state()

    def test_file_hash_and_data_inventory_bind_actual_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "Data"
            data.mkdir()
            file = data / "Skyrim.esm"
            file.write_bytes(b"synthetic master bytes")
            self.assertEqual(runtime.hash_file(file), hashlib.sha256(file.read_bytes()).hexdigest())
            first = runtime.data_inventory(root)
            file.write_bytes(b"changed master bytes")
            self.assertNotEqual(runtime.digest(first), runtime.digest(runtime.data_inventory(root)))
            with self.assertRaises(ValueError):
                runtime.hash_file(file, limit=1)
            with self.assertRaises(ValueError):
                runtime.hash_file(data)
            file.unlink()
            with self.assertRaises(ValueError):
                runtime.data_inventory(root)

    def test_hash_refuses_reparse_metadata_on_file_or_any_ancestor(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            file = root / "identity.bin"
            file.write_bytes(b"synthetic identity")
            lstat = Path.lstat
            for reparse in (file, root):
                def metadata(path):
                    info = lstat(path)
                    return types.SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400) if path == reparse else info
                with self.subTest(reparse=reparse.name), patch.object(Path, "lstat", autospec=True, side_effect=metadata):
                    with self.assertRaises(ValueError):
                        runtime.hash_file(file)

    def test_hash_stops_reading_immediately_after_growth_exceeds_byte_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "identity.bin"
            file.write_bytes(b"a")
            grew = False
            def grow():
                nonlocal grew
                if grew:
                    self.fail("hash continued reading after its byte limit was exceeded")
                grew = True
                with file.open("ab") as stream:
                    stream.write(b"b")
            with self.assertRaises(ValueError):
                runtime.hash_file(file, limit=1, check=grow)

    def test_hash_refuses_same_size_change_during_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "identity.bin"
            file.write_bytes(b"old")
            before = file.stat()
            changed = False
            def change():
                nonlocal changed
                if not changed:
                    changed = True
                    file.write_bytes(b"new")
                    runtime.os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
            with self.assertRaises(ValueError):
                runtime.hash_file(file, check=change)

    def test_data_enumeration_cap_includes_unrelated_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "Data"
            data.mkdir()
            file = data / "Skyrim.esm"
            file.write_bytes(b"synthetic master")
            entries = itertools.chain((file,), itertools.repeat(data / "unrelated.txt", 20000))
            with patch.object(Path, "iterdir", return_value=entries), self.assertRaises(ValueError):
                runtime.data_inventory(root)

    def test_data_enumeration_refuses_case_colliding_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "Data"
            data.mkdir()
            file = data / "Skyrim.esm"
            file.write_bytes(b"synthetic master")
            with patch.object(Path, "iterdir", return_value=iter((file, file.with_name("SKYRIM.ESM")))):
                with self.assertRaises(ValueError):
                    runtime.data_inventory(root)

    def test_matrix_loader_rejects_duplicate_keys_and_oversize(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "matrix.json"
            encoded = json.dumps(self.matrix)
            duplicate = encoded.replace('"schema":', '"schema": "modops.runtime-support-matrix.v1", "schema":', 1)
            # The remainder is valid: unrelated schema/JSON errors must not mask
            # duplicate-key or byte-limit bypasses.
            for text in (duplicate, encoded + ' ' * (1 << 20)):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    runtime.load_matrix(path)


class PipelineAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.ap = modops.toolkit_sibling("autopilot")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inventory, self.facts, self.matrix = fixture()
        self.p = types.SimpleNamespace(game=self.root / "game", run=self.root / "run",
                                       inputs={"runtime": "1.7.104"}, tick=lambda: None, check=lambda: None,
                                       protection_tick=lambda: None, deadline=None, caps={"stage_wall_seconds": 30})
        self.facts["game"]["install_root_sha256"] = modops.path_digest(self.p.game)
        self.facts["game"]["install_root"] = modops.redact_path(self.p.game)
        self.p._formal_verify = lambda **kwargs: {"status": "PASS"}
        self.capture = patch.object(self.ap, "supported_machine_preflight", side_effect=self.observe)
        self.capture.start()
        self.addCleanup(self.capture.stop)

    def observe(self, **kwargs):
        kwargs["check"]()
        return runtime.supported_inventory(self.inventory, self.facts, self.matrix, kwargs.get("previous"))

    def test_unsupported_launch_refuses_before_native_session_or_child(self):
        self.matrix["games"][0]["status"] = "NOT_QUALIFIED"
        self.p.supported_machine = self.ap.observe_supported_machine(self.p)
        sentinel = self.root / "unrelated.txt"
        sentinel.write_bytes(b"untouched")
        font_checks = []
        observed = types.SimpleNamespace(p=self.p, a=None,
            o=types.SimpleNamespace(j=types.SimpleNamespace(protect=lambda *args, **kwargs: None), preflight_rel="preflight"),
            context=lambda prefix: types.SimpleNamespace(), fresh_status=lambda: None,
            font_check=lambda: font_checks.append("checked"),
            native=types.SimpleNamespace(NativeSession=lambda *args: self.fail("native session must not begin")))
        with patch.object(self.ap.subprocess, "run", side_effect=AssertionError("child must not begin")):
            with self.assertRaises(self.ap.Stop) as caught:
                self.ap.ObservedRuntime.launch(observed, "runtime")
        stop = caught.exception
        self.assertEqual(font_checks, ["checked"], "font admission precedes the machine qualification refusal")
        self.assertEqual((stop.code, stop.terminal, stop.exit_code), ("TOOL_MISSING", "TOOL_MISSING", 3))
        self.assertEqual(stop.details["supported_runtime"]["status"], "NOT_QUALIFIED")
        self.assertIn("GAME_ROW_NOT_QUALIFIED", stop.details["supported_runtime"]["handoff"]["failed_prerequisites"])
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        self.assertFalse(self.p.run.exists())
        summary = self.ap.summary_document({"phase": "REFUSED", "terminal": stop.terminal, "code": stop.code,
            "exit": stop.exit_code, "finalized": False, "runtime": "NOT_RUN", "run_reusable": False, "details": stop.details})
        self.assertEqual((summary["code"], summary["exit"]), ("TOOL_MISSING", 3))
        self.assertIsNone(summary["details"])  # legacy launcher accepts only CAP_REACHED details

    def test_unqualified_and_unknown_nonlaunch_bindings_do_not_refuse_work(self):
        self.matrix["games"][0]["status"] = "NOT_QUALIFIED"
        for missing_game in (False, True):
            if missing_game:
                self.facts["game"] = None
                self.facts["unknown"] = ["game"]
            self.p.supported_machine = self.ap.observe_supported_machine(self.p)
            self.assertEqual(self.p.supported_machine["status"], "UNKNOWN" if missing_game else "NOT_QUALIFIED")
            original = copy.deepcopy(self.p.supported_machine)
            self.assertEqual(self.ap.DownloadsPreflight.before_mutation(self.p), {"status": "PASS"})
            self.assertEqual(self.ap.DownloadsPreflight.completion(self.p), {"status": "PASS"})
            self.assertEqual(self.p.supported_machine, original)
            self.assertFalse(original["runtime_accepted"])
            self.assertFalse(original["authorizes_mutation"])

    def test_unqualified_nonlaunch_os_drift_invalidates_all_dependents(self):
        self.matrix["games"][0]["status"] = "NOT_QUALIFIED"
        self.p.supported_machine = self.ap.observe_supported_machine(self.p)
        self.facts["os"]["ubr"] += 1
        with self.assertRaises(self.ap.Stop) as caught:
            self.ap.observe_supported_machine(self.p, self.p.supported_machine)
        self.assertEqual(caught.exception.code, "AUTOPILOT_INPUTS_CHANGED")
        self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["MACHINE_BINDING_CHANGED"])
        self.assertEqual(caught.exception.details["supported_runtime"]["invalidates"], runtime.INVALIDATES)

    def test_bound_game_drift_stops_at_full_stage_capture(self):
        self.p.supported_machine = self.ap.require_supported_machine(self.p)
        self.facts["game"]["executable_sha256"] = "a" * 64
        with self.assertRaises(self.ap.Stop) as caught:
            self.ap.observe_supported_machine(self.p, self.p.supported_machine)
        stop = caught.exception
        self.assertEqual((stop.code, stop.terminal, stop.exit_code), ("AUTOPILOT_INPUTS_CHANGED", "HARD_STOP", 1))
        self.assertEqual(stop.details["supported_runtime"]["reasons"], ["GAME_IDENTITY_DRIFT"])
        self.assertEqual(stop.details["supported_runtime"]["invalidates"], runtime.INVALIDATES)
        self.assertFalse(self.p.run.exists())

    def test_requested_runtime_and_root_cannot_use_another_qualified_identity(self):
        for target, key, bad in ((self.p.inputs, "runtime", "1.5.97"), (self.facts["game"], "install_root_sha256", "f" * 64)):
            old = target[key]
            target[key] = bad
            with self.assertRaises(self.ap.Stop) as caught:
                self.ap.require_supported_machine(self.p)
            self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["REQUESTED_GAME_IDENTITY_MISMATCH"])
            target[key] = old

    def test_missing_or_malformed_capture_never_admits_launch(self):
        bound = self.ap.require_supported_machine(self.p)
        with patch.object(self.ap, "supported_machine_preflight", side_effect=OSError("private-path-secret")):
            for previous, code in ((None, "TOOL_MISSING"), (bound, "AUTOPILOT_INPUTS_CHANGED")):
                self.p.supported_machine = previous
                with self.assertRaises(self.ap.Stop) as caught:
                    self.ap.require_supported_machine(self.p)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.details["supported_runtime"]["status"], "UNKNOWN")
                self.assertNotIn("private-path-secret", json.dumps(caught.exception.details))
        for malformed in (None, {"status": "PASS"}, {"status": "QUALIFIED"}):
            with patch.object(self.ap, "supported_machine_preflight", return_value=malformed), self.assertRaises(self.ap.Stop) as caught:
                self.ap.require_supported_machine(self.p)
            self.assertEqual(caught.exception.code, "AUTOPILOT_EVIDENCE_INVALID")
        with patch.object(self.ap, "supported_machine_preflight", side_effect=OSError("private-path-secret")):
            value = self.ap.observe_supported_machine(self.p)
            self.assertEqual(value["status"], "UNKNOWN")
            self.assertTrue(runtime.valid_binding(value))
            self.assertEqual(self.ap.observe_supported_machine(self.p, value), value)
            self.assertNotIn("private-path-secret", json.dumps(value))

    def test_final_identity_check_ignores_stop_but_restores_the_existing_deadline(self):
        self.p.supported_machine = self.ap.require_supported_machine(self.p)
        def stopped():
            raise self.ap.Stop("STOPPED", "STOPPED", 3)
        self.p.tick = stopped
        self.p.deadline = 123.0
        with self.assertRaises(self.ap.Stop):
            self.ap.check_supported_machine(self.p)
        self.assertEqual(self.p.deadline, 123.0)
        self.assertEqual(self.ap.DownloadsPreflight.completion(self.p), {"status": "PASS"})
        self.ap.check_supported_machine(self.p, final=True)
        self.assertEqual(self.p.deadline, 123.0)

    def test_full_capture_refuses_a_file_changed_during_observation(self):
        self.p.game.mkdir()
        exe = self.p.game / "SkyrimSE.exe"
        exe.write_bytes(b"before")
        def changing(**kwargs):
            value = self.observe(**kwargs)
            exe.write_bytes(b"after changed bytes")
            return value
        with patch.object(self.ap, "supported_machine_preflight", side_effect=changing), self.assertRaises(self.ap.Stop) as caught:
            self.ap.observe_supported_machine(self.p)
        self.assertEqual(caught.exception.code, "AUTOPILOT_INPUTS_CHANGED")
        self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_CHANGED_DURING_CAPTURE"])


class S1bEvidenceTests(ap_fixtures.ProtectionFixture):
    def test_owned_nonlaunch_session_retains_unqualified_identity_without_claiming_run(self):
        ap = modops.toolkit_sibling("autopilot")
        self.configure_baseline()
        p = self.inspect_preflight()
        with patch.object(ap.DownloadsPreflight, "inspect", return_value=p), \
                patch.object(ap, "supported_machine_preflight",
                             side_effect=lambda **kwargs: capture_pipeline_fixture(**kwargs, qualified=False)) as capture, \
                patch.object(ap_fixtures.pipeline.autonomy, "load_consent",
                             return_value={"consent_sha256": p.snapshot["consent_sha256"]}):
            owned = ap.OwnedSession(p.run, p.downloads, p.target, p.inputs["trial"], p.inputs["runtime"])
            capture.assert_not_called()
            self.assertFalse(hasattr(owned.p, "supported_machine"))
            before_claim = ap.Stop("STOPPED", "STOPPED", 3)
            with patch.object(owned.run_lease, "acquire", side_effect=before_claim), self.assertRaises(ap.Stop) as caught:
                with owned:
                    self.fail("the test must stop before claiming the run")
            self.assertIs(caught.exception, before_claim)
            self.assertEqual(owned.p.supported_machine["status"], "NOT_QUALIFIED")
            self.assertEqual(owned.run_lease.phase, "new")
            self.assertFalse(owned.run_lease.path.exists())
            self.assertEqual(p.before_mutation()["status"], "PASS")

    def test_machine_sidecar_is_hash_listed_and_cannot_be_rebound(self):
        ap = modops.toolkit_sibling("autopilot")
        self.configure_baseline()
        p = self.inspect_preflight()
        with patch.object(ap, "supported_machine_preflight", side_effect=capture_pipeline_fixture):
            p.supported_machine = ap.observe_supported_machine(p)
            original = copy.deepcopy(p.supported_machine)
            self.snapshot = p.snapshot
            self.check.side_effect = p.check
            self.create()
            self.journal.perform("preflight", lambda prefix: ap.PreflightEvidence.publish(p, self.store, prefix),
                                 completion_check=p.completion)
            rel = self.journal.state["outcomes"][-1]["evidence"]
            sidecar = rel.rsplit("/", 1)[0] + "/machine-identity.json"
            self.assertEqual(json.loads(self.store.read(sidecar)), original)
            self.assertEqual(ap.PreflightEvidence.verify(p, self.store, rel)["status"], "PASS")
            # Even a valid replacement that matches a later observation cannot replace
            # the immutable first capture in this run.
            p.supported_machine["binding"]["runtime"]["game"]["executable_sha256"] = "f" * 64
            p.supported_machine["binding_sha256"] = runtime.digest(p.supported_machine["binding"])
            with patch.object(ap, "supported_machine_preflight", return_value=p.supported_machine):
                self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: ap.PreflightEvidence.verify(p, self.store, rel))
            p.supported_machine = original
            self.store.path(sidecar).write_bytes(b"changed synthetic capture")
            self.stopped("AUTOPILOT_FILE_CHANGED", lambda: ap.PreflightEvidence.verify(p, self.store, rel))


class BoundaryIdentityTests(ap_fixtures.ProtectionFixture):
    session = ap_fixtures.OwnedSessionTests.session
    observe = ap_fixtures.OwnedSessionTests.observe
    driver_for = ap_fixtures.OwnedSessionTests.driver_for

    def setUp(self):
        super().setUp()
        self.ap = modops.toolkit_sibling("autopilot")
        self.configure_baseline()
        (self.game_data.parent / "SkyrimSE.exe").write_bytes(b"synthetic Skyrim executable")
        self.captures = []
        self.owned = None
        consent = patch.object(ap_fixtures.pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        consent.start()
        self.addCleanup(consent.stop)
        def capture(**kwargs):
            active = self.owned.j.state["active"] if self.owned is not None and self.owned.j is not None else None
            self.captures.append((active["sequence"], active["stage"]) if active else (0, "bootstrap"))
            inventory, facts, matrix = fixture()
            facts["game"].update(install_root=modops.redact_path(kwargs["game_root"]),
                install_root_sha256=modops.path_digest(kwargs["game_root"]), runtime="1.6.1170", file_version="1.6.1170.0",
                executable_sha256=runtime.hash_file(Path(kwargs["game_root"]) / "SkyrimSE.exe", check=kwargs["check"]))
            row = matrix["games"][0]
            row.update(runtime="1.6.1170", file_version="1.6.1170.0")
            for mapping in (row["skse"], row["crash_logger"], *row["required_plugin_abis"]):
                mapping["runtime"] = "1.6.1170"
            return runtime.supported_inventory(inventory, facts, matrix, kwargs.get("previous"))
        self.capture = patch.object(self.ap, "supported_machine_preflight", side_effect=capture)
        self.capture.start()
        self.addCleanup(self.capture.stop)

    def start(self):
        self.owned = self.session()
        return self.owned

    def change_game(self):
        (self.game_data.parent / "SkyrimSE.exe").write_bytes(b"changed synthetic executable")

    def assert_identity_stop(self, stop, owned, when):
        self.assertEqual((stop.code, stop.terminal, stop.exit_code), ("AUTOPILOT_INPUTS_CHANGED", "HARD_STOP", 1))
        self.assertEqual(stop.details["supported_runtime"]["invalidates"], runtime.INVALIDATES)
        self.assertEqual(owned.j.state["protections"][-1]["status"], "PASS")
        self.assertEqual(owned.j.state["protections"][-1]["when"], when)
        self.assertEqual(self.save.read_bytes(), b"synthetic formal save: never a real save")

    def test_completion_drift_keeps_formal_pass_and_inputs_changed_stop(self):
        with self.start() as owned:
            self.change_game()
            stop = owned.j.seal(self.ap.Stop("STOPPED", "STOPPED", 3),
                completion_check=owned.completion, input_check=owned.input_completion)
            self.assert_identity_stop(stop, owned, "completion")
            self.assertEqual(owned.j.state["outcomes"][-1]["code"], "AUTOPILOT_INPUTS_CHANGED")

    def test_mutation_drift_keeps_formal_pass_before_refusal(self):
        with self.start() as owned:
            self.change_game()
            sentinel = self.root / "forbidden-write"
            def mutate(prefix):
                owned.before_mutation()
                sentinel.write_bytes(b"guard was bypassed")
                return prefix + "/missing.json"
            with self.assertRaises(self.ap.Stop) as caught:
                owned.j.perform("hardware", mutate,
                    completion_check=owned.completion, input_check=owned.input_completion)
            self.assert_identity_stop(caught.exception, owned, "completion")
            self.assertFalse(sentinel.exists())
            self.assertEqual([row["status"] for row in owned.j.state["protections"]
                              if row["stage"] == "hardware" and row["when"] == "before_mutation"], ["PASS"])

    def test_ownership_full_capture_catches_content_drift_with_unchanged_stats(self):
        owned = self.start()
        exe = self.game_data.parent / "SkyrimSE.exe"
        acquire = owned.acquire_target
        def change_before_target_claim():
            stamp = exe.stat()
            exe.write_bytes(b"x" * stamp.st_size)
            runtime.os.utime(exe, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            return acquire()
        # Keep the initial observation through real S4/S5 preparation; mutate
        # immediately before deferred ownership performs its full recapture.
        with patch.object(owned, "acquire_target", side_effect=change_before_target_claim), self.assertRaises(self.ap.Stop) as caught:
            with owned:
                before = ap_fixtures.tree(self.mo2)
                ap_fixtures.RunClosureTests.claim_target(self, owned)
                self.fail("ownership must not admit changed executable content")
        self.assert_identity_stop(caught.exception, owned, "completion")
        self.assertEqual(owned.j.state["outcomes"][-1]["stage"], "ownership")
        self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_IDENTITY_DRIFT"])
        self.assertEqual(ap_fixtures.tree(self.mo2), before)
        self.assertFalse(owned.lease.path.exists())

    def test_slow_stage_capture_is_not_a_formal_protection_failure(self):
        with self.start() as owned:
            driver = self.driver_for(owned)
            def slow(**kwargs):
                later = self.ap.time.monotonic() + owned.p.caps["stage_wall_seconds"] + 1
                with patch.object(self.ap.time, "monotonic", return_value=later):
                    kwargs["check"]()
                self.fail("expired identity deadline was ignored")
            with patch.object(self.ap, "supported_machine_preflight", side_effect=slow), self.assertRaises(self.ap.Stop) as caught:
                driver.stage("hardware", lambda prefix: self.fail("stage must not dispatch"))
            self.assert_identity_stop(caught.exception, owned, "completion")
            self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["IDENTITY_DEADLINE"])

    def test_before_launch_keeps_formal_pass_on_identity_failure(self):
        with self.start() as owned:
            observed = self.ap.ObservedRuntime.__new__(self.ap.ObservedRuntime)
            observed.p, observed.o, observed.j, observed.a = owned.p, owned, owned.j, owned.j.artifacts
            observed.context = lambda prefix: types.SimpleNamespace()
            observed.fresh_status = lambda: None
            observed.font_check = lambda: None  # font admission is independent of the identity boundary under test
            observed.native = types.SimpleNamespace(NativeSession=lambda *args: self.fail("native session must not begin"))
            self.change_game()
            with self.assertRaises(self.ap.Stop) as caught:
                owned.j.perform("hardware", lambda prefix: observed.launch(prefix),
                    completion_check=owned.completion, input_check=owned.input_completion)
            self.assert_identity_stop(caught.exception, owned, "completion")
            self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_IDENTITY_DRIFT"])
            self.assertTrue(any(row["when"] == "before_launch" and row["status"] == "PASS"
                                for row in owned.j.state["protections"]))

    def test_actual_formal_change_retains_priority_over_identity_drift(self):
        with self.start() as owned:
            self.change_game()
            self.save.write_bytes(b"changed synthetic formal save")
            stop = owned.j.seal(self.ap.Stop("STOPPED", "STOPPED", 3),
                completion_check=owned.completion, input_check=owned.input_completion)
            self.assertEqual(stop.code, "AUTOPILOT_SAFETY_FACT")
            self.assertEqual(owned.j.state["protections"][-1]["status"], "CHANGED")

    def test_terminal_completion_drift_cannot_become_success_or_formal_failure(self):
        self.add()
        with self.start() as owned:
            complete = owned.completion
            def completion():
                value = complete()
                self.change_game()
                return value
            with patch.object(owned, "completion", side_effect=completion):
                driver = self.driver_for(owned)
                with self.assertRaises(self.ap.Stop) as caught:
                    driver.run()
            self.assert_identity_stop(caught.exception, owned, "completion")
            self.assertEqual(owned.j.state["outcomes"][-1]["code"], "AUTOPILOT_INPUTS_CHANGED")

    def test_quarantine_rows_have_one_full_capture_each_not_per_mutation(self):
        self.add(1)
        self.add(2)
        with self.start() as owned:
            result = self.driver_for(owned).run()
            self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
            rows = [row for row in owned.j.state["outcomes"] if row["stage"] == "quarantine"]
            self.assertEqual(len(rows), 2)
            for row in rows:
                full = [capture for capture in self.captures if capture == (row["sequence"], "quarantine")]
                self.assertEqual(len(full), 1)
            protected = [row for row in owned.j.state["protections"] if row["stage"] == "quarantine" and row["when"] == "before_mutation"]
            self.assertEqual(len(protected), 4)

    def test_unbound_reparse_stat_allows_nonlaunch_stage_but_refuses_launch(self):
        self.add()
        original_stat, original_lstat = runtime.stat_identity, Path.lstat
        parent = self.game_data.parent.parent
        def metadata(path):
            info = original_lstat(path)
            if path != parent:
                return info
            return types.SimpleNamespace(**{key: getattr(info, key) for key in
                ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns")}, st_file_attributes=0x400)
        def reparse_stat(root, check=lambda: None):
            # Model the stat sensor's reparse observation; other path-safety guards stay unchanged.
            with patch.object(Path, "lstat", autospec=True, side_effect=metadata):
                return original_stat(root, check)
        with patch.object(runtime, "stat_identity", side_effect=reparse_stat):
            with self.start() as owned:
                self.assertEqual(owned.p.supported_machine["status"], "UNKNOWN")
                self.assertIsNone(owned.p.supported_stat)
                result = self.driver_for(owned).run()
                self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
                self.assertEqual(owned.p.supported_machine["status"], "UNKNOWN")
                with self.assertRaises(self.ap.Stop) as caught:
                    self.ap.require_supported_machine(owned.p)
                self.assertEqual((caught.exception.code, caught.exception.exit_code), ("TOOL_MISSING", 3))

    def test_bound_unknown_still_refuses_stat_drift(self):
        with self.start() as owned:
            owned.p.supported_machine = dict(owned.p.supported_machine, status="UNKNOWN")
            self.change_game()
            with self.assertRaises(self.ap.Stop) as caught:
                self.ap.check_supported_machine(owned.p)
            self.assertEqual(caught.exception.code, "AUTOPILOT_INPUTS_CHANGED")
            self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_STAT_IDENTITY_DRIFT"])

    def test_identical_executable_recreation_is_stat_drift_at_next_boundary(self):
        with self.start() as owned:
            exe, parent = self.game_data.parent / "SkyrimSE.exe", self.game_data.parent
            raw, stamp, parent_stamp = exe.read_bytes(), exe.stat(), parent.stat()
            exe.unlink()
            exe.write_bytes(raw)
            runtime.os.utime(exe, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            runtime.os.utime(parent, ns=(parent_stamp.st_atime_ns, parent_stamp.st_mtime_ns))
            self.assertNotEqual(exe.stat().st_ino, stamp.st_ino)
            with self.assertRaises(self.ap.Stop) as caught:
                owned.j.perform("hardware", lambda prefix: owned.before_mutation(),
                    completion_check=owned.completion, input_check=owned.input_completion)
            self.assert_identity_stop(caught.exception, owned, "completion")
            self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_STAT_IDENTITY_DRIFT"])


class StatIdentityTests(unittest.TestCase):
    def test_boundary_stats_detect_size_mtime_file_id_and_membership_without_content_reads(self):
        ap = modops.toolkit_sibling("autopilot")
        for change in ("size", "mtime", "file_id", "added", "removed", "manifest"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / "steamapps" / "common" / "Game"
                (root / "Data").mkdir(parents=True)
                exe, master = root / "SkyrimSE.exe", root / "Data" / "Skyrim.esm"
                exe.write_bytes(b"exe")
                master.write_bytes(b"esm")
                manifest_path = root.parent.parent / "appmanifest_489830.acf"
                manifest_path.write_text(manifest(root), encoding="utf-8")
                p = types.SimpleNamespace(game=root, supported_machine={}, supported_stat=runtime.stat_identity(root),
                                          tick=lambda: None, caps={"stage_wall_seconds": 30})
                info = master.stat()
                root_info = root.stat()
                if change == "size":
                    master.write_bytes(b"longer")
                    runtime.os.utime(master, ns=(info.st_atime_ns, info.st_mtime_ns))
                elif change == "mtime":
                    runtime.os.utime(master, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000_000))
                elif change == "file_id":
                    replacement = root / "replacement"
                    replacement.write_bytes(b"esm")
                    runtime.os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
                    directory_info = (root / "Data").stat()
                    runtime.os.replace(replacement, master)
                    runtime.os.utime(root / "Data", ns=(directory_info.st_atime_ns, directory_info.st_mtime_ns))
                    runtime.os.utime(root, ns=(root_info.st_atime_ns, root_info.st_mtime_ns))
                elif change == "added":
                    (root / "Data" / "New.esm").write_bytes(b"new")
                elif change == "removed":
                    master.unlink()
                else:
                    manifest_path.write_text(manifest(root, buildid="124"), encoding="utf-8")
                    runtime.os.utime(manifest_path, ns=(0, manifest_path.stat().st_mtime_ns + 1_000_000_000))
                with patch.object(runtime, "hash_file", side_effect=AssertionError("boundary must not hash content")), \
                        patch.object(ap, "supported_machine_preflight", side_effect=AssertionError("boundary must not collect hardware")):
                    with self.assertRaises(ap.Stop) as caught:
                        ap.check_supported_machine(p)
                self.assertEqual(caught.exception.code, "AUTOPILOT_INPUTS_CHANGED")
                self.assertEqual(caught.exception.details["supported_runtime"]["reasons"], ["GAME_STAT_IDENTITY_DRIFT"])

    def test_stat_identity_rejects_reparse_inputs_and_nonfiles(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Data").mkdir()
            exe = root / "SkyrimSE.exe"
            exe.write_bytes(b"exe")
            original = Path.lstat
            for target in (exe, root, root.parent):
                def metadata(path):
                    info = original(path)
                    if path != target:
                        return info
                    return types.SimpleNamespace(**{key: getattr(info, key) for key in
                        ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns")}, st_file_attributes=0x400)
                with self.subTest(target=target.name), patch.object(Path, "lstat", autospec=True, side_effect=metadata):
                    with self.assertRaises(ValueError):
                        runtime.stat_identity(root)
            exe.unlink()
            exe.mkdir()
            with self.assertRaises(ValueError):
                runtime.stat_identity(root)

    def test_stat_identity_bounds_enumeration_and_rejects_ambiguous_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Data").mkdir()
            file = root / "Data" / "Skyrim.esm"
            file.write_bytes(b"esm")
            for entries in ((file, file), itertools.repeat(root / "Data" / "other.txt", 20001)):
                with patch.object(Path, "iterdir", return_value=iter(entries)), self.assertRaises(ValueError):
                    runtime.stat_identity(root)

    def test_stat_identity_detects_a_directory_changed_during_enumeration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "Data"
            data.mkdir()
            before = data.stat()
            def entries(path):
                runtime.os.utime(data, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
                return iter(())
            with patch.object(Path, "iterdir", autospec=True, side_effect=entries), self.assertRaises(ValueError):
                runtime.stat_identity(root)


class ShippedMatrixTests(unittest.TestCase):
    def test_shipped_default_qualifies_recorded_base_game_pins(self):
        # Hash-only observation fixture: no game bytes, private names or paths.
        pairs = """
0575613d8c2901255114b48f8234fa0f3991c8b0b8a53d04562069f48297b9c6 635f21a938a17b8677f524cf41210933afc7f23820f2e210ab3bb6d3cd837046
14fca4513de9bfaaf952adff18db5ed7d337d646dced240b22c7f3b10892180e c1fae184fd37f30709283344424822a3db550a68e70ca84292d3d688f1c4c2e3
17fd615b4fec4d31248aec7cbfe4e0afc129c079947d28b85c6e1e3bc9ef93f5 5d5f4d8dc4210424c30694d2a0e7549e4dbeefab916405a2162646228b309d94
1dc8020ca57e10bf55be99114c246669e2f33b81a3fe555b5f7a231f1aa6594a d0e4a62fac342271c27aba5338296ddfe06de790448ebe6e9cf6df7460a4f7c0
292c89aa18ccf23b763cb0abf2f2bcc05bc7dbc6ed8023aacaca8b7f548a6e41 a681fc3a5e2f09b01fd5bc12faad4730d314eb401824811832b35d4860e8ca81
3a8f7be2eb33b01ae4873b90bac092cf6bee227055774f7df0ae094e507f1363 0036c3bb38754d1681529f6f828987506efbecc97fe6008753ac05e7c6738fff
3f326518f008a01fe38f020407e4b5b733652d74e480adf316bfe04c6101c165 e198c3b85e5e48e0c92a6580d8f66e644256b68d812ee32b61735cf9b753df73
3ff3fd2b99a1bdf3a7961f3554ee07d293a3a224c3bf40e3ec48d03dedb67367 75209dbb177ea27f3abd164b6ecf07670ecdc3858cc01e4a3db8d1e2443136fe
48be985651c095e07e48d564d40fec81f447816562c7d2f5a49201c5d3a0b2eb bf177540927cb4a7dd5b9c92136fe3d8ced67ce34d43283426faa07316f9ac9c
5b9ded88d7924b74d73bad1e5e1c7a16f602e423c7e9a395c3c729a99866549e c18244acb9500db0d6e695ca27e9fd535483c9c1a0ec0d9fa7800a00231fc3b4
60c39082fabe0af6817cb721b074253d1305e7c7e202a68994d5292375f7ef94 de3906f51bbd05dddee714622aa44701971e8de6f413f5eadcaf874a8baa50e2
64c8ac91eb08a2cad9ab11caec17582444a2b9dc6a7e5f1dc075de7f0f3585aa b1e7bbf63f2f974afdf1879fe099cedf37a3e52eb5f2da595395e4aaf279bf0b
7243f2fd51b5ef74ec7b54cfad35f102175dd8d083e40da99d2b6d07db6eabc8 472343d30ee25f04fd05aeccfd7c800ef25c9faa1fbe435c9fa88fcd0f43be70
7d68a2746e452430bd15da9e431e97f970be1cec9cbb3b294c92ae390fd96fce abdbd029c2aaf1c401c7537ae8bd9201258eb68a36f0513253c54d7c0e244a3b
819b499a34544d654b2861165e7677063f3599fb125c297b3beab1f34f4024e9 30957adeb1a109c8b8079a5791c2a24c1fdd1d01957e9338480f4d8e03d9d23f
829d9e6d8bbc5e6e5d5bdb3d3641681ad6d6b6ccd93161df6e7d35d6d7f0ee82 7cbc4cb0e167236628a236059c4886ce0e089b661b3a612f012728a75fd468a3
84ce9e3ca731abec0077fa298de8a0256df4b0e8e2bcc4aaf921da8752de9977 0f681496771e6d1983c6c1c9dd6602964068837f015bfa21e69a149c3b050047
9db8c0eec2a3d4f539b994fe5199a1a021df718f94ec028dab44ad7b56209493 2a525f8486dedd9a0b1c02a09c3129121b5858497f0076809059844f24d985cf
9ec228a8ff395f3d4c24609a40485cb66b9bcfa3ba7ec7d3cbfe25be683c40df 22527a90587773e35f9e54ffc86a0bb26c7fea523b6254152e121e0ced949619
a0d8c2b2574505ce0c2baaf46ee848eb4d2899e7a1b1ce6ab69cd82f5a35894f 3d32b888215dfa9b67255f3567852cb8cd62282d4603a126888eb0d894a6e2fb
ab898e99b5a134b4bfcc83fc576f0886d461bbffe28afa31ca0d68d922cd07f6 070784062525ac872b98503cf60918bcd7e7b8aede7fcedd86839a57467add5b
aba28adfe21a39e5553e1be0c11773eb95d6076bfbf6222118452af3e2b3183d 641aef57b1123cef59a78dde6fc3eeca796a858615b9655b098e283a8dc62aa6
aba50206b0b2d3c187d24cd91aa28f5eb6199c27699fbd98605a89bae73209ab fd1ba630f443353ed21ed4ca0380968f9c7091c8434518ea3cc79bc6d38c18e7
b6a3175d66011b29cbf3c76445b3f71e53adc3d2f48948f001bed802584f6b83 b865e8187bac934042ba0051121e6f8ba0cb9fef919a81f72b97dbb012dad7dc
bb09d2754f1d5fc02d158a4e317cbe3b89341d5823bb85ba189f03b75cfffe3f d951bdc12270e121924702c61e80c05936982d049ed664e169e0f897d5669112
bbe925071519abb6a505691d3c6ee7c83f92f341cd0a38e48cd698fff8e3cc71 fc8f92cb7ed55217046ee96b84caa54c058c12f7c408ac2a71da880a7bd3eab7
c2224aff8ffe9373ecb0420921d005dad440579c6703e42446f1ee776c2f61b0 f2e1bf18f6498d637998808a06ecf17220d17d123eceddbb796eced8b68dc68a
cbc4c66fa5a7069d2b3b699f3ef1ee4da4bd707be2cb148943f379c8ae1a3d4a 3479f3aa9002e28d206a1e7366d613e52d7ba93fc6b96c207a1fcf89051a67db
cc052361f0f2330357e17d29328086db38e02ee4d18ea8e4edd48fb3953cb65a b298b0f65fa0127fd13c1f5ef6bb30eaf9d21fd19f5e6f8f91f829c9007d3280
cc37ca144b7820c38c30aa6440069576893df3061c25a531eb5f6facc9c0064c f3de11a1fcbd8b3e9582d5981be815c2c5f160f5be21044479e318de8a5183e9
d04af0ad3c08cf92c46f229bcafdd7e9dcf1986af43f27197b043507291a599b 0aeb0734128137f77fed4c2c329fd4ce71a4d043a2093871886ad84e5821ac47
d3f3e2640bd3233b8fe5bd739f00c22057252f340224962a2911b88869893d26 8572e6d210a3458484659dba25bb72ff498f2f23b49d456af75cfb1079d59130
e5764534a26eb9c6dd1b4812d98fc40aa18bcb822263ecce8ac27eebd48b4fc0 e4dfca85b0c46db84b8b3e5be648326607d248332648e87661e80a975fc3af97
e83dca81bb9bb6d9b3e5171d38d06416a872224fb7634b4dda7cd2f44f2687f0 e3d0c8d13d76ddb5cf9fc4cffe916475b708ea6cac2a46956442a558f14324de
ed1c446d8dc5893627143073b8c7dce45dc0e8c9e094367c0678a0f62f85ce75 4484f81348998b641ce2b3adb47376923d2f801cc0c7b341bb350bf3fb80c5f2
"""
        inventory, facts, _ = fixture()
        facts["os"]["ubr"] = 9711
        data = [dict(zip(("name_sha256", "sha256"), line.split())) for line in pairs.strip().splitlines()]
        facts["game"].update(executable_sha256="846efccf0c1374d71f892907f46549560f2fcb0a75cb87a3eed438baa0f1402f",
                             data=data, data_sha256=runtime.digest(data))
        matrix = runtime.load_matrix()
        value = runtime.supported_inventory(inventory, facts, matrix)
        self.assertEqual(value["status"], "QUALIFIED")
        self.assertEqual(runtime.qualify(facts, matrix)["row"], matrix["default_game"])
        row = next(row for row in matrix["games"] if row["id"] == matrix["default_game"])
        self.assertEqual((row["store"], row["edition"], row["runtime"], row["file_version"]), ("Steam", "AE", "1.7.104", "1.7.104.0"))
        self.assertEqual((row["skse"]["version"], row["skse"]["runtime"]), ("2.3.1", "1.7.104"))
        self.assertEqual(value["qualification_scope"], "BASE_GAME_SKSE")
        self.assertFalse(value["runtime_accepted"])
        facts["game"]["executable_sha256"] = EXE
        self.assertEqual(runtime.qualify(facts, matrix)["status"], "NOT_QUALIFIED")

    def test_loader_rejects_invalid_schema_not_only_json_or_size(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "matrix.json"
            value = runtime.load_matrix()
            value["schema"] = "invalid"
            path.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaises(ValueError):
                runtime.load_matrix(path)


@unittest.skipUnless(sys.platform == "win32", "Windows registry collector")
class ProductionCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "steamapps" / "common" / "Skyrim Special Edition"
        (self.root / "Data").mkdir(parents=True)
        (self.root / "SkyrimSE.exe").write_bytes(b"synthetic Skyrim executable")
        (self.root / "Data" / "Skyrim.esm").write_bytes(b"synthetic game master")
        (self.root.parent.parent / "appmanifest_489830.acf").write_text(manifest(self.root), encoding="utf-8")
        self.inventory, self.facts, self.matrix = fixture()
        self.matrix["games"][0]["data_sha256"] = runtime.digest(runtime.data_inventory(self.root))
        self.matrix_path = Path(self.temp.name) / "matrix.json"
        self.matrix_path.write_text(json.dumps(self.matrix), encoding="utf-8")
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        class Key:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        registry = types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, REG_MULTI_SZ=7, OpenKey=lambda *args: Key(),
            QueryValueEx=lambda key, name: (123, 4) if name == "UBR" else (["private-pagefile-path 0 0"], 7))
        self.stack.enter_context(patch.dict(sys.modules, winreg=registry))
        self.stack.enter_context(patch.object(runtime.sys, "getwindowsversion",
            return_value=types.SimpleNamespace(major=10, minor=0, build=26300)))
        def architecture(pointer):
            runtime.ctypes.cast(pointer, runtime.ctypes.POINTER(runtime.ctypes.c_ushort))[0] = 9
        self.stack.enter_context(patch.object(runtime.ctypes, "windll",
            types.SimpleNamespace(kernel32=types.SimpleNamespace(GetNativeSystemInfo=architecture))))
        probe = performance._hw.complete_probe()
        probe.game_data = str(self.root / "Data")
        probe.dirs.add(performance._hw.key(str(self.root / "Data")))
        probe.files[performance._hw.key(str(self.root / "SkyrimSE.exe"))] = ""
        probe.versions[performance._hw.key(str(self.root / "SkyrimSE.exe"))] = "1.7.104.0"
        self.stack.enter_context(patch.object(modops, "InventoryProbe", return_value=probe))
        self.stack.enter_context(patch.object(modops, "known_folder_path", return_value=Path(self.temp.name) / "profile"))
        self.version = self.stack.enter_context(patch.object(modops, "read_file_version", return_value="1.7.104.0"))
        self.load = runtime.load_matrix
        self.stack.enter_context(patch.object(runtime, "load_matrix", side_effect=lambda: self.load(self.matrix_path)))

    def test_real_collector_hashes_discovered_install_and_omits_private_fields(self):
        value = runtime.capture_supported(modops)
        self.assertEqual(value["status"], "QUALIFIED")
        game = value["binding"]["runtime"]["game"]
        self.assertEqual(game["executable_sha256"], EXE)
        self.assertEqual(game["file_version"], "1.7.104.0")
        self.assertEqual((game["store"], game["edition"], game["runtime"]), ("Steam", "AE", "1.7.104"))
        self.assertEqual(game["install_root_sha256"], modops.path_digest(self.root))
        self.assertEqual(game["data_sha256"], self.matrix["games"][0]["data_sha256"])
        self.assertEqual(game["language"], "english")
        self.assertEqual(game["update"]["buildid"], "123")
        self.assertEqual(value["binding"]["runtime"]["os"], self.facts["os"])
        encoded = json.dumps(value)
        for private in ("private-account", "private-pagefile-path", str(self.root)):
            self.assertNotIn(private, encoded)
        (self.root / "SkyrimSE.exe").write_bytes(b"changed executable")
        changed = runtime.capture_supported(modops, previous=value)
        self.assertEqual((changed["status"], changed["reasons"]), ("HARD_STOP", ["GAME_IDENTITY_DRIFT"]))

    def test_real_collector_reports_unreadable_version_and_manifest(self):
        self.version.side_effect = OSError("private-version-path")
        (self.root.parent.parent / "appmanifest_489830.acf").write_text("malformed", encoding="utf-8")
        value = runtime.capture_supported(modops)
        self.assertEqual(value["status"], "UNKNOWN")
        self.assertIn("game.file_version", value["binding"]["runtime"]["unknown"])
        self.assertIn("game.update", value["binding"]["runtime"]["unknown"])
        self.assertIsNone(value["binding"]["runtime"]["game"]["file_version"])
        self.assertNotIn("private-version-path", json.dumps(value))

    def cli(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = run(["--mo2", str(Path(self.temp.name) / "unused"), "supported-runtime"])
        value, _ = json.JSONDecoder().raw_decode(stdout.getvalue())
        return code, value

    def test_real_cli_exit_codes_and_machine_document(self):
        code, bound = self.cli()
        self.assertEqual((code, bound["status"]), (0, "QUALIFIED"))
        self.assertEqual(bound["binding"]["runtime"]["game"]["executable_sha256"], EXE)
        (self.root / "SkyrimSE.exe").write_bytes(b"changed executable")
        code, value = self.cli()
        self.assertEqual((code, value["status"]), (3, "NOT_QUALIFIED"))
        self.assertIn("GAME_EXECUTABLE_SHA256_MISMATCH", value["handoff"]["failed_prerequisites"])
        ap = modops.toolkit_sibling("autopilot")
        with patch.object(ap, "supported_machine_preflight", side_effect=lambda: runtime.capture_supported(modops, previous=bound)):
            code, value = self.cli()
        self.assertEqual((code, value["status"]), (1, "HARD_STOP"))
        self.assertEqual(value["invalidates"], runtime.INVALIDATES)
        self.version.side_effect = OSError("unreadable version")
        code, value = self.cli()
        self.assertEqual((code, value["status"]), (3, "UNKNOWN"))


class ShippingTests(unittest.TestCase):
    paths = ("tools/hardware_inventory.py", "config/runtime-support-matrix.json")
    root = Path(__file__).resolve().parents[1]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_export_materializes_runtime_collector_and_matrix(self):
        import importlib.util
        import io
        import tarfile
        import private_only
        private_only.require("scripts/export_public.py")
        spec = importlib.util.spec_from_file_location("s1b_export", self.root / "scripts/export_public.py")
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for rel in (*self.paths, "tests/test_modops_supported_runtime.py"):
                data = (self.root / rel).read_bytes()
                member = tarfile.TarInfo(rel)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        def transport(*args):
            if args == ("archive", "--format=tar", "fixture"):
                return archive.getvalue()
            if args[0] == "show" and args[1] in {"fixture:" + value for value in exporter.REPLACE.values()}:
                return b"Public fixture document.\n"
            raise AssertionError(args)
        with patch.object(exporter, "git", side_effect=transport):
            exporter.build("fixture", self.tmp)
        for rel in self.paths:
            self.assertEqual((self.tmp / rel).read_bytes(), (self.root / rel).read_bytes())
        self.assertFalse((self.tmp / "tests/test_modops_supported_runtime.py").exists(),
                         "the private runtime harness must not enter a public export")

    @unittest.skipUnless(sys.platform == "win32", "Windows launcher compiler")
    def test_bundle_resources_and_missing_payload_refusals(self):
        import base64
        import os
        import re
        import shutil
        import subprocess
        checkout = self.tmp / "public"
        for rel in ("tools", "scripts/runtime", "scripts/development", "docs/development"):
            shutil.copytree(self.root / rel, checkout / rel, ignore=shutil.ignore_patterns("__pycache__", "bin"))
        launcher = (self.root / "tools/Launcher/Build-Launcher.ps1").read_text(encoding="utf-8-sig")
        payload = re.search(r"(?m)^\$paths\s*=\s*(.+)$", launcher).group(1)
        for rel in re.findall(r"'([^']+)'", payload):
            source, dest = self.root / rel, checkout / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "bin"))
            else:
                shutil.copyfile(source, dest)
        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH")}
        env.update(TEMP=str(self.tmp), TMP=str(self.tmp), USERPROFILE=str(self.tmp), LOCALAPPDATA=str(self.tmp),
                   MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1")
        def build(label, inspect=False):
            out = self.tmp / label
            code = "$ErrorActionPreference='Stop'\n"
            code += "Import-Module Microsoft.PowerShell.Utility\nImport-Module Microsoft.PowerShell.Management\n"
            code += "try {\n& " + quote(checkout / "tools/Launcher/Build-Launcher.ps1") + " -OutDir " + quote(out) + " -Python " + quote(sys.executable) + "\n"
            if inspect:
                code += "$a=[Reflection.Assembly]::LoadFile(" + quote(out / "SkyrimModOps.exe") + ")\n"
                for rel in self.paths:
                    code += "$s=$a.GetManifestResourceStream(" + quote("payload/" + rel) + "); $m=New-Object IO.MemoryStream; $s.CopyTo($m)\n"
                    code += "[Console]::WriteLine('PAYLOAD:'+" + quote(rel + ":") + "+[Convert]::ToBase64String($m.ToArray())); $s.Dispose(); $m.Dispose()\n"
            code += "exit 0\n} catch { [Console]::WriteLine($_.Exception.Message); exit 1 }\n"
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(code.encode("utf-16le")).decode("ascii")]
            argv = ["cmd.exe", "/d", "/s", "/c", subprocess.list2cmdline(argv) + " 2>&1"]
            rc, stdout = modops.run_cli("S1B_BUNDLE", argv, b"", str(checkout), env, 120, limit=4 << 20)
            return rc, stdout.decode("utf-8", errors="replace"), out / "SkyrimModOps.exe"
        rc, output, exe = build("complete", inspect=True)
        self.assertEqual(rc, 0, output)
        resources = {}
        for line in output.splitlines():
            if line.startswith("PAYLOAD:"):
                rel, encoded = line[len("PAYLOAD:"):].split(":", 1)
                resources[rel] = base64.b64decode(encoded, validate=True)
        self.assertEqual(resources, {rel: (self.root / rel).read_bytes() for rel in self.paths})
        for index, rel in enumerate(self.paths):
            with self.subTest(missing=rel):
                source = checkout / rel
                data = source.read_bytes()
                source.unlink()
                try:
                    rc, output, exe = build("missing-" + str(index))
                    self.assertNotEqual(rc, 0, output)
                    self.assertFalse(exe.exists(), "an incomplete payload must not become a launcher")
                finally:
                    source.write_bytes(data)


if __name__ == "__main__":
    unittest.main()
