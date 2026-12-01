"""E4: Papyrus stack, d3dx9_42 preload, CommunityShaders and SKSE co-save log gates.

Fixtures in tests/fixtures/loggates_e4 are trimmed copies of the live logs of 2026-11-25 with user paths
replaced by <GAME>, <MYGAMES> and <USER>. Derived variants are built in the tests and say so.
"""
import datetime as dt
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_loggates as gates

FIX = ROOT / "tests" / "fixtures" / "loggates_e4"
ALLOW = gates.load_allowlists()


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


FILE_PROBE = r'File "[^"]*" does not exist or is not currently loaded'
ACF_SCRIPTS = "ACFRiftenModCompatibility|ACFFalkreathModCompatibility|ACFModCompatibility"


class Papyrus(unittest.TestCase):
    def test_live_stack_blocks_fail(self):
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), {})
        self.assertEqual("FAIL", row["status"])
        self.assertEqual("PAPYRUS_STACK_DUMP", row["reason"])
        self.assertEqual(6, row["stack_blocks"])
        self.assertEqual(6, row["unlisted_stack_blocks"])
        self.assertTrue(any('File "CFTO.esp"' in line for line in row["evidence"]))

    def test_errors_without_stack_pass_and_are_counted(self):
        row = gates.gate_papyrus(fixture("papyrus_clean_trim.log"), ALLOW)
        self.assertEqual("PASS", row["status"])
        self.assertEqual(0, row["stack_blocks"])
        self.assertGreaterEqual(row["errors"], 1)

    def test_repo_allowlist_clears_scripted_blocks(self):
        # The one unlisted block has no frames in this trimmed fixture; an unnamed script is never listed.
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), ALLOW)
        self.assertEqual("FAIL", row["status"])
        self.assertEqual(6, row["stack_blocks"])
        self.assertEqual(1, row["unlisted_stack_blocks"])

    def test_same_message_from_unlisted_script_still_fails(self):
        one = {"papyrus_stack_allowlist": [{"pattern": FILE_PROBE, "script": "ACFModCompatibility",
                                            "reason": "test: one scoped probe"}]}
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), one)
        self.assertEqual("FAIL", row["status"])
        self.assertEqual(5, row["unlisted_stack_blocks"])  # only ACFModCompatibility's probe is cleared

    def test_rule_without_script_matches_nothing(self):
        no_scope = {"papyrus_stack_allowlist": [{"pattern": FILE_PROBE, "reason": "test: message only"}]}
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), no_scope)
        self.assertEqual(6, row["unlisted_stack_blocks"])

    def test_script_scoped_rules_clear_their_blocks(self):
        scoped = {"papyrus_stack_allowlist": [
            {"pattern": FILE_PROBE, "script": ACF_SCRIPTS, "reason": "test: ACF probes"},
            {"pattern": r"Cannot call BlockActivation\(\) on a None object", "script": "KWFBlockActivation",
             "reason": "test: KWF alias empty at OnInit"}]}
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), scoped)
        self.assertEqual(1, row["unlisted_stack_blocks"])  # the framesless CFTO block stays FAIL

    def test_run20_seeker_and_moth_blocks_are_cleared_only_in_their_scope(self):
        log = "\n".join([
            "[11/30/2026 - 09:31:00AM] error:  (FF000E72): does not have any 3d and so cannot be moved to.",
            "stack:",
            '\t[ (FF000EB0)].ObjectReference.MoveToNode() - "<native>" Line ?',
            '\t[ (FF000B0E)].critterMoth.PlaceDummyMarker() - "Critter.psc" Line ?',
            "[11/30/2026 - 09:31:16AM] error: alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62): "
            "Cannot clear a non-optional alias.",
            "stack:",
            '\t[alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62)].REL_SeekerScript.Clear() - "<native>" Line ?',
            '\t[alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62)].REL_SeekerScript.OnDeath() - '
            '"REL_SeekerScript.psc" Line ?', ""])
        self.assertEqual("PASS", gates.gate_papyrus(log, ALLOW)["status"])
        other_quest = log.replace("REL_SearchQuest", "OtherQuest")
        self.assertEqual(1, gates.gate_papyrus(other_quest, ALLOW)["unlisted_stack_blocks"])
        other_msg = log.replace("Cannot clear a non-optional alias", "Cannot call Stop() on a None object")
        self.assertEqual(1, gates.gate_papyrus(other_msg, ALLOW)["unlisted_stack_blocks"])

    def test_run29_firefly_master_none_is_cleared_only_for_firefly(self):
        log = "\n".join([
            "[12/01/2026 - 02:56:51AM] error: Cannot call Master() on a None object, aborting function call",
            "stack:",
            '\t[ (FF0010A1)].Firefly.RequestMasterTickIn() - "Critter.psc" Line ?',
            '\t[ (FF0010A1)].Firefly.OnTranslationFailed() - "Critter.psc" Line ?', ""])
        self.assertEqual("PASS", gates.gate_papyrus(log, ALLOW)["status"])
        self.assertEqual(1, gates.gate_papyrus(log.replace("Firefly", "OtherCritter"), ALLOW)["unlisted_stack_blocks"])

    def test_run33_zia_artifact_scripts_are_cleared_only_in_scope(self):
        def block(script, quest="ZIA"):
            return "\n".join([
                "[12/01/2026 - 01:34:07PM] error: Cannot call GetItemCount() on a None object, aborting function call",
                "stack:",
                f'	[alias A on quest {quest} (3522932D)].{script}.BladeOwned() - "{script}.psc" Line ?',
                f'	[alias A on quest {quest} (3522932D)].{script}.OnItemAdded() - "{script}.psc" Line ?', ""])
        for script in ("zbb_v7_aliasscript", "ZSM_V7_AliasScript"):
            self.assertEqual("PASS", gates.gate_papyrus(block(script), ALLOW)["status"])
        self.assertEqual(1, gates.gate_papyrus(block("Other_AliasScript"), ALLOW)["unlisted_stack_blocks"])

    def test_unlisted_third_party_block_is_report_only(self):
        def block(script):
            return "\n".join([
                "[12/01/2026 - 01:34:07PM] error: Cannot call Foo() on a None object, aborting function call",
                "stack:",
                f'	[ (FF001234)].{script}.Run() - "{script}.psc" Line ?', ""])
        row = gates.gate_papyrus(block("SomeModScript"), ALLOW)
        self.assertEqual(("PASS", 1, 0), (row["status"], row["unlisted_stack_blocks"], row["blocking_stack_blocks"]))
        self.assertEqual("FAIL", gates.gate_papyrus(block("ModOpsQAScript"), ALLOW)["status"])
        deep = block("SomeModScript") + '\t[ (FF001234)].ModOpsQAHelper.Run() - "ModOpsQAHelper.psc" Line ?\n'
        self.assertEqual("FAIL", gates.gate_papyrus(deep, ALLOW)["status"])   # a QA script in a later frame

    def test_window_with_no_entries_is_unverified(self):
        row = gates.gate_papyrus(fixture("papyrus_live_trim.log"), ALLOW, since=dt.datetime(2026, 11, 26))
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("PAPYRUS_NO_ENTRIES_IN_WINDOW", row["reason"])

    def test_dump_forms_fail(self):  # derived: both engine dump forms, no stack: marker (provisional forms)
        base = fixture("papyrus_clean_trim.log")
        for line in ("[11/25/2026 - 08:09:00PM] Suspended stack count is over our warning threshold, "
                     "dumping stacks:",
                     "[11/25/2026 - 08:09:01PM] Dumping stack 4411:"):
            row = gates.gate_papyrus(base + line + "\n", ALLOW)
            self.assertEqual("FAIL", row["status"], line)

    def test_unknown_format_is_unverified(self):
        row = gates.gate_papyrus("no papyrus entries here\n", ALLOW)
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("PAPYRUS_FORMAT_UNKNOWN", row["reason"])

    def test_injected_stack_dump_fails(self):  # derived: a clean excerpt plus one stack block
        text = fixture("papyrus_clean_trim.log") + (
            "[11/25/2026 - 08:09:00PM] error: Synthetic test line\nstack:\n\t<unknown self>.Test() - \"T.psc\"\n")
        self.assertEqual("FAIL", gates.gate_papyrus(text, ALLOW)["status"])


class EngineFixesPreload(unittest.TestCase):
    def test_real_preload_success_passes(self):
        row = gates.gate_d3dx9_preload(fixture("d3dx9_42_preload.log"))
        self.assertEqual("PASS", row["status"])
        self.assertEqual("D3DX9_PRELOAD_OK", row["reason"])
        self.assertEqual("success", row["evidence"][1])

    def test_failed_preload_line_fails(self):  # derived: the success line replaced by a failure line
        text = fixture("d3dx9_42_preload.log").replace("\nsuccess\n", "\npreload failed\n")
        row = gates.gate_d3dx9_preload(text)
        self.assertEqual("FAIL", row["status"])
        self.assertEqual("D3DX9_PRELOAD_FAILED", row["reason"])

    def test_missing_hook_line_is_unverified(self):  # derived: the hook line removed
        text = "\n".join(line for line in fixture("d3dx9_42_preload.log").splitlines()
                         if "registering preload hook" not in line)
        row = gates.gate_d3dx9_preload(text)
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("D3DX9_PRELOAD_LINE_NOT_FOUND", row["reason"])

    def test_unexpected_line_after_hook_is_unverified(self):
        row = gates.gate_d3dx9_preload(fixture("d3dx9_42_preload.log").replace("\nsuccess\n", "\nsomething\n"))
        self.assertEqual("UNVERIFIED", row["status"])


class CommunityShaders(unittest.TestCase):
    def test_live_init_error_fails(self):
        row = gates.gate_community_shaders(fixture("cs_live_trim.log"))
        self.assertEqual("FAIL", row["status"])
        self.assertEqual("CS_INIT_OR_COMPILE_ERROR", row["reason"])
        self.assertTrue(any("EFFECTS11" in line for line in row["evidence"]))

    def test_clean_with_frame_generation_and_upscaler_passes(self):
        row = gates.gate_community_shaders(fixture("cs_clean_trim.log"))
        self.assertEqual("PASS", row["status"])
        self.assertEqual("CS_CLEAN_ACTIVE", row["reason"])

    def test_unconfirmed_frame_generation_is_unverified(self):
        row = gates.gate_community_shaders(fixture("cs_unconfirmed_trim.log"))
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("CS_ACTIVE_NOT_CONFIRMED", row["reason"])
        self.assertIn("frame_generation", row["detail"])
        self.assertIn("upscaler", row["detail"])

    def test_injected_shader_compile_error_fails(self):  # derived: a shader compile failure line added
        text = fixture("cs_clean_trim.log") + (
            "[20:09:00.000] [62712] [W] Shader compile failed for ImageSpace: test\n")
        row = gates.gate_community_shaders(text)
        self.assertEqual("FAIL", row["status"])

    def test_four_digit_thread_id_is_space_padded(self):  # derived: live run 11 wrote "[5612 ]" lines
        text = fixture("cs_clean_trim.log").replace("[62712]", "[5612 ]")
        row = gates.gate_community_shaders(text)
        self.assertEqual(("PASS", "CS_CLEAN_ACTIVE"), (row["status"], row["reason"]))
        failing = text + "[20:09:00.000] [5612 ] [E] Shader compile failed for ImageSpace: test\n"
        self.assertEqual("FAIL", gates.gate_community_shaders(failing)["status"])

    def test_frame_generation_enabled_reads_this_runs_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(ini=Path(tmp))
            (Path(tmp) / "SKSE").mkdir()
            log = Path(tmp) / "SKSE" / "CommunityShaders.log"
            self.assertFalse(gates.frame_generation_enabled(ctx, None))
            log.write_text(fixture("cs_unconfirmed_trim.log"), encoding="utf-8")
            self.assertFalse(gates.frame_generation_enabled(ctx, None))
            log.write_text(fixture("cs_clean_trim.log"), encoding="utf-8")
            self.assertTrue(gates.frame_generation_enabled(ctx, None))
            self.assertFalse(gates.frame_generation_enabled(ctx, time.time() + 60))   # stale log

    def test_other_format_is_unverified(self):
        row = gates.gate_community_shaders(fixture("d3dx9_42_preload.log"))
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("CS_FORMAT_UNKNOWN", row["reason"])


class SkseCosave(unittest.TestCase):
    def test_real_cosave_trim_has_no_problems(self):
        text = fixture("skse64_cosave_trim.log")
        self.assertEqual([], gates.skse_cosave_problems(text))
        self.assertEqual("PASS", gates.gate_skse_cosave(text)["status"])

    def test_injected_missing_slot_mapping_fails(self):  # derived: Embers XD.esm mapped to slot 255
        text = fixture("skse64_cosave_trim.log").replace("(7 -> 7)", "(255 -> 255)", 1)
        self.assertEqual(["(255 -> 255)\tEmbers XD.esm"], gates.skse_cosave_problems(text))
        self.assertEqual("FAIL", gates.gate_skse_cosave(text)["status"])

    def test_light_slot_mapping_fails(self):  # derived: a plugin mapped to 65535
        text = fixture("skse64_cosave_trim.log").replace("(7 -> 7)", "(65535 -> 65535)", 1)
        self.assertEqual("FAIL", gates.gate_skse_cosave(text)["status"])

    def test_missing_plugin_list_is_unverified(self):
        row = gates.gate_skse_cosave("nothing relevant\n")
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("SKSE_PLUGIN_LIST_NOT_FOUND", row["reason"])

    def test_unknown_format_is_unverified(self):
        self.assertEqual("UNVERIFIED", gates.gate_skse_cosave("")["status"])

    def test_empty_log_has_no_problems(self):
        self.assertEqual([], gates.skse_cosave_problems(""))


class EvaluateE4(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="e4-"))
        self.ini = self.tmp / "MyGames"
        self.game = self.tmp / "Game"
        for path, name in (((self.ini / "Logs" / "Script" / "Papyrus.0.log"), "papyrus_live_trim.log"),
                           ((self.ini / "SKSE" / "CommunityShaders.log"), "cs_clean_trim.log"),
                           ((self.ini / "SKSE" / "skse64.log"), "skse64_cosave_trim.log"),
                           ((self.game / "d3dx9_42.log"), "d3dx9_42_preload.log")):
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIX / name, path)
        self.ctx = SimpleNamespace(ini=str(self.ini), game=str(self.game))
        self.launched = dt.datetime(2026, 11, 25).timestamp()
        now = time.time()
        for path in self.tmp.rglob("*.log"):
            os.utime(path, (now, now))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_all_four_gates_on_copied_real_logs(self):
        rows = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)
        self.assertEqual("FAIL", rows["papyrus"]["status"])
        self.assertEqual("PASS", rows["engine_fixes_preload"]["status"])
        self.assertEqual("PASS", rows["community_shaders"]["status"])
        self.assertEqual("PASS", rows["skse_cosave"]["status"])
        self.assertTrue(all(row["path"] for row in rows.values()))

    def test_missing_game_root_log_is_unverified_never_fail(self):
        (self.game / "d3dx9_42.log").unlink()
        row = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)["engine_fixes_preload"]
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("D3DX9_42_LOG_MISSING", row["reason"])

    def test_stale_log_is_unverified(self):
        old = time.time() - 10 * 86400
        os.utime(self.ini / "SKSE" / "CommunityShaders.log", (old, old))
        row = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)["community_shaders"]
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("CS_STALE_LOG", row["reason"])

    def test_gate_error_is_unverified(self):
        self.ctx.ini = None
        rows = gates.evaluate_e4(self.ctx, None, allow=ALLOW)
        self.assertTrue(all(row["status"] == "UNVERIFIED" for row in rows.values()))


if __name__ == "__main__":
    unittest.main()
