"""E3: AP console drive, landing proof from the .ess, dedicated slot, co-save gate, reload.

Every game, key and log is a fake; no process is started."""
import os
import time
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import modops_newgame as ng  # noqa: E402
from fixture_ess import make_sse_save  # noqa: E402

ACTIVE = ["Skyrim.esm", "Update.esm", "AlternatePerspective.esp"]


class Sender:
    def __init__(self):
        self.keys = []

    def send(self, pid, key):
        self.keys.append(key)

    def typed(self):
        out, line = [], ""
        for k in self.keys:
            if k == "enter":
                out.append(line)
                line = ""
            elif k == "grave":
                continue
            else:
                line += " " if k == "space" else "." if k == "period" else k if len(k) == 1 else "<%s>" % k
        return out


def subrec(tag, payload):
    return tag + struct.pack("<H", len(payload)) + payload


def record(kind, formid, body, flags=0):
    return kind + struct.pack("<IIIIHH", len(body), flags, formid, 0, 44, 0) + body


def group(label, items):
    body = b"".join(items)
    return b"GRUP" + struct.pack("<I", 24 + len(body)) + label + struct.pack("<IIHH", 0, 0, 0, 0) + body


def vmad(script):
    name = script.encode()
    return struct.pack("<HHH", 5, 2, 1) + struct.pack("<H", len(name)) + name + b"\x00" + struct.pack("<H", 0)


def make_ap_plugin(path):
    tes4 = record(b"TES4", 0, subrec(b"HEDR", struct.pack("<fII", 1.7, 3, 0x800)) +
                  subrec(b"MAST", b"Skyrim.esm\0") + subrec(b"DATA", b"\0" * 8))
    own = 1 << 24
    acti = record(b"ACTI", own | 0x800, subrec(b"EDID", b"APMenuBase\0") + subrec(b"VMAD", vmad("APOpenStartMenu")))
    menu = record(b"REFR", own | 0x801, subrec(b"NAME", struct.pack("<I", own | 0x800)))
    trig = record(b"REFR", own | 0x802, subrec(b"NAME", struct.pack("<I", 0x10)) +
                  subrec(b"VMAD", vmad("APEnterGameTrigger")))
    cell = record(b"CELL", own | 0x7FF, subrec(b"FULL", b"???\0"))
    path.write_bytes(tes4 + group(b"ACTI", [acti]) + group(b"CELL", [cell, menu, trig]))


class E3(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saves = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def ess(self, name="modopsng", location="Whiterun", plugins=None, skse=5):
        (self.saves / (name + ".ess")).write_bytes(
            make_sse_save(full=plugins or ACTIVE, location=location))
        if skse is not None:
            (self.saves / (name + ".skse")).write_bytes(b"x" * skse)
        # Rewrites in one filesystem tick keep the old mtime; the code under test needs a newer one.
        self._tick = getattr(self, "_tick", 0) + 1
        stamp = time.time_ns() + self._tick * 10_000_000
        for path in self.saves.glob(name + ".*"):
            os.utime(path, ns=(stamp, stamp))

    def owner(self, name, size=7):
        (self.saves / name).write_bytes(b"o" * size)

    def test_resolve_ap_refs_runtime_ids(self):
        esp = self.saves / "AlternatePerspective.esp"
        make_ap_plugin(esp)
        order = ["Skyrim.esm", "Update.esm", "Other.esp", "AlternatePerspective.esp"]
        refs = ng.resolve_ap_refs(esp, order)
        self.assertEqual(refs["menu"], ["03000801"])       # REFR of the scripted base ACTI
        self.assertEqual(refs["trigger"], ["03000802"])    # script on the REFR itself
        light = ng.runtime_formid(order, "Other.esp", 0x123456, lambda n: n == "Other.esp")
        self.assertEqual(light, "FE000456")
        self.assertEqual(ng.runtime_formid(order, "AlternatePerspective.esp", 0x801,
                                           lambda n: n == "Other.esp"), "02000801")

    def test_resolve_reads_start_cell_name_and_folds_case(self):
        esp = self.saves / "AlternatePerspective.esp"
        make_ap_plugin(esp)
        esp.write_bytes(esp.read_bytes().replace(b"APEnterGameTrigger", b"apentergametrigger"))
        refs = ng.resolve_ap_refs(esp, ACTIVE)
        self.assertEqual(refs["trigger"], ["02000802"])
        self.assertEqual(refs["start_cells"], ["???"])

    def test_question_mark_location_is_still_in_start_cell(self):
        self.ess(location="???")
        res = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
        self.assertEqual((res["status"], res["reason"]), ("UNVERIFIED", "STILL_IN_START_CELL"))
        self.ess(location="Hall of Beginnings")
        self.assertEqual(ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE, exact=["Hall of Beginnings"])["reason"],
                         "STILL_IN_START_CELL")

    def test_new_save_mid_cycle_is_not_an_owner_change_and_is_removed(self):
        self.owner("owner1.ess")
        before = ng.snapshot_saves(self.saves)
        self.owner("Save1_X.ess")
        (self.saves / "Save1_X.skse").write_bytes(b"c")
        after = ng.snapshot_saves(self.saves)
        self.assertTrue(ng.owner_saves_untouched(before, after))
        self.assertEqual(ng.new_cycle_saves(before, after), ["Save1_X.ess", "Save1_X.skse"])

    def test_cycle_with_ap_save_passes_and_cleans_up(self):
        result, _ = self.run_cycle(ap_save=True)
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(result["cycle_saves"], ["Save1_X.ess", "Save1_X.skse"])
        self.assertFalse((self.saves / "Save1_X.ess").exists())
        self.assertFalse((self.saves / "Save1_X.skse").exists())
        self.assertTrue((self.saves / "owner1.ess").exists())

    def test_game_closed_when_ap_drive_fails(self):
        closed = []
        result = ng.run_ap_cycle({"timeout_seconds": 60}, saves_dir=self.saves, active=ACTIVE,
                                 refs={"menu": ["1"], "trigger": ["2"]}, launch=lambda: 7,
                                 close=closed.append, sender=Sender(), read_skse_log=lambda: "",
                                 judge=lambda stage: False, sleep=lambda s: None)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(closed, [7])

    def test_game_closed_on_unexpected_error(self):
        closed = []

        class Boom(Sender):
            def send(self, pid, key):
                raise RuntimeError("boom")
        result = ng.run_ap_cycle({}, saves_dir=self.saves, active=ACTIVE, refs={"menu": ["1"], "trigger": ["2"]},
                                 launch=lambda: 3, close=closed.append, sender=Boom(),
                                 read_skse_log=lambda: "", sleep=lambda s: None)
        self.assertEqual((result["status"], closed), ("FAIL", [3]))

    def test_resolve_missing_reference_raises(self):
        esp = self.saves / "x.esp"
        make_ap_plugin(esp)
        esp.write_bytes(esp.read_bytes().replace(b"APEnterGameTrigger", b"APEnterGameTriggxx"))
        with self.assertRaises(ng.NewGameError):
            ng.resolve_ap_refs(esp, ACTIVE)

    def test_drive_ap_console_sequence(self):
        sender = Sender()
        ng.drive_ap(sender, 1, {"menu": ["03000801"], "trigger": ["03000802"]}, sleep=lambda s: None)
        lines = sender.typed()
        self.assertEqual(lines[:2], ["prid 03000801", "activate player"])
        self.assertLess(lines.index("prid 03000801"), lines.index("player.moveto 03000802"))

    def test_judge_can_veto_menu(self):
        with self.assertRaises(ng.NewGameError):
            ng.drive_ap(Sender(), 1, {"menu": ["1"], "trigger": ["2"]}, judge=lambda stage: False,
                        sleep=lambda s: None)

    def test_landing_pass_from_ess(self):
        self.ess()
        res = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
        self.assertEqual((res["status"], res["location"]), ("PASS", "Whiterun"))

    def test_landing_start_cell_or_empty_is_unverified(self):
        for loc in ("", "AP Start Cell"):
            self.ess(location=loc)
            res = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
            self.assertEqual((res["status"], res["reason"]), ("UNVERIFIED", "STILL_IN_START_CELL"))

    def test_landing_missing_master_fails(self):
        self.ess(plugins=ACTIVE + ["Gone.esp"])
        res = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
        self.assertEqual((res["status"], res["missing_masters"]), ("FAIL", ["Gone.esp"]))

    def test_landing_without_ap_or_unreadable(self):
        self.ess(plugins=["Skyrim.esm"])
        self.assertEqual(ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)["reason"],
                         "AP_NOT_IN_PLUGIN_TABLE")
        (self.saves / "modopsng.ess").write_bytes(b"junk")
        self.assertEqual(ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)["status"], "UNVERIFIED")

    def test_prove_landing_polls_until_pass(self):
        sender, clock, locations = Sender(), [0], ["AP Start Cell", "AP Start Cell", "Whiterun"]
        seen = [0]

        def sleep(seconds):
            clock[0] += seconds
            saves = [l for l in sender.typed() if l == "save modopsng"]
            while seen[0] < len(saves):
                self.ess(location=locations[min(seen[0], 2)])
                seen[0] += 1
        res = ng.prove_landing(sender, 1, saves_dir=self.saves, active=ACTIVE, deadline=1000,
                               sleep=sleep, now=lambda: clock[0])
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(seen[0], 3)

    def test_prove_landing_no_save_is_unverified_at_deadline(self):
        clock = [0]

        def sleep(seconds):
            clock[0] += seconds
        res = ng.prove_landing(Sender(), 1, saves_dir=self.saves, active=ACTIVE, deadline=30,
                               sleep=sleep, now=lambda: clock[0])
        self.assertEqual(res["status"], "UNVERIFIED")

    def test_console_save_and_load_only_name_the_slot(self):
        sender = Sender()
        ng.console_save(sender, 1, sleep=lambda s: None)
        ng.console_load(sender, 1, sleep=lambda s: None)
        self.assertEqual(sender.typed(), ["save modopsng", "load modopsng"])
        with self.assertRaises(ng.NewGameError):
            ng.console_save(sender, 1, "../x")

    def test_cosave_gate(self):
        self.ess(skse=None)
        self.assertEqual(ng.cosave_status(self.saves)["reason"], "COSAVE_MISSING")
        self.ess(skse=0)
        self.assertEqual(ng.cosave_status(self.saves)["reason"], "COSAVE_ZERO_BYTES")
        self.ess(skse=5)
        self.assertEqual(ng.cosave_status(self.saves)["status"], "PASS")

    def test_cosave_log_gate_unverified_when_function_missing(self):
        stub = types.ModuleType("modops_loggates")      # no skse_cosave_problems attribute
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}):
            self.assertEqual(ng.cosave_log_gate("")["status"], "UNVERIFIED")

    def test_cosave_log_gate_with_function(self):
        stub = types.ModuleType("modops_loggates")
        stub.skse_cosave_problems = lambda text: [line for line in text.splitlines() if "cosave" in line]
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}):
            self.assertEqual(ng.cosave_log_gate("ok")["status"], "PASS")
            self.assertEqual(ng.cosave_log_gate("bad cosave")["status"], "FAIL")

    def test_owner_saves_untouched(self):
        self.owner("owner1.ess")
        self.owner("Autosave1.ess")
        before = ng.snapshot_saves(self.saves)
        self.ess()
        self.assertTrue(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))
        self.owner("Autosave1.ess", 9)
        self.assertFalse(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))

    def test_ini_overrides_turn_autosaves_off(self):
        ini = ng.ini_overrides()["SkyrimPrefs.ini"]
        self.assertEqual(ini[("MAIN", "bSaveOnTravel")], "0")
        self.assertEqual(ini[("SaveGame", "fAutosaveEveryXMins")], "9999")

    def test_play_rule_unchanged_owner_saves_block(self):
        self.owner("owner1.ess")
        self.assertTrue(ng.saves_exist(self.saves))

    def run_cycle(self, *, skse_after=5, location="Whiterun", gate="ok", touch_owner=False, ap_save=False):
        sender, clock, launches = Sender(), [0], []
        self.owner("owner1.ess")
        seen = [0]

        def sleep(seconds):
            clock[0] += seconds
            saves = [line for line in sender.typed() if line == "save modopsng"]
            while seen[0] < len(saves):
                seen[0] += 1
                self.ess(location=location, skse=5 if len(launches) < 2 else skse_after)
                if touch_owner:
                    self.owner("owner1.ess", 99)
                if ap_save:
                    self.owner("Save1_X.ess")
                    (self.saves / "Save1_X.skse").write_bytes(b"c")
        stub = types.ModuleType("modops_loggates")
        if gate == "ok":
            stub.skse_cosave_problems = lambda text: []
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}):
            result = ng.run_ap_cycle(
                {"timeout_seconds": 60}, saves_dir=self.saves, active=ACTIVE,
                refs={"menu": ["1"], "trigger": ["2"]},
                launch=lambda: launches.append(1) or len(launches),
                close=lambda pid: None, sender=sender, read_skse_log=lambda: "",
                sleep=sleep, now=lambda: clock[0])
        return result, launches

    def test_cycle_pass(self):
        result, launches = self.run_cycle()
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(len(launches), 2)
        self.assertTrue(result["owner_saves_untouched"])

    def test_cycle_zero_cosave_on_reload_fails(self):
        result, _ = self.run_cycle(skse_after=0)
        self.assertEqual(result["status"], "FAIL")

    def test_cycle_owner_save_change_fails(self):
        result, _ = self.run_cycle(touch_owner=True)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["owner_saves_untouched"])

    def test_cycle_missing_gate_function_is_unverified(self):
        result, _ = self.run_cycle(gate="missing")
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_cycle_never_landed_is_unverified_and_stops(self):
        result, launches = self.run_cycle(location="AP Start Cell")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(len(launches), 1)


if __name__ == "__main__":
    unittest.main()
