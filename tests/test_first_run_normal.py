"""Offline normal GO/PLAY first-run deployment. No game or MO2 is started."""
import hashlib
import json
import shutil
import unittest
from unittest import mock

from fixture import FakeMO2, ROOT, modops
import modops_first_run as first_run
from modops_stability import parse_skse_version

class NormalFirstRunSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([])
        self.folder = self.mo2 / "mods" / first_run.MOD_NAME

    def _older(self, raw=b"older pinned dll"):
        shutil.rmtree(self.folder, ignore_errors=True)
        first_run.install(self.ctx)
        (self.folder / first_run.REL).write_bytes(raw)
        rec = self.folder / first_run.RECEIPT
        saved = json.loads(rec.read_text(encoding="utf-8"))
        saved["dll_sha256"] = hashlib.sha256(raw).hexdigest()
        rec.write_text(json.dumps(saved), encoding="utf-8")

    def test_pin_install_ownership_tamper_and_upgrades(self):
        pol, hdr = first_run.verify_pin(), parse_skse_version(first_run.DLL)
        self.assertEqual(("ModOpsFirstRun", hashlib.sha256(first_run.SOURCE.read_bytes()).hexdigest(),
                          hashlib.sha256(first_run.DLL.read_bytes()).hexdigest(), "HEADER_OK", True),
                         (pol["plugin"], pol["source_sha256"], pol["dll_sha256"], hdr["status"], hdr["compatible"]))
        self.folder.mkdir()
        (self.folder / "owner.ini").write_text("retain", encoding="utf-8")
        with self.assertRaisesRegex(first_run.FirstRunError, "owned receipt"):
            first_run.install(self.ctx)
        self.assertTrue((self.folder / "owner.ini").read_text(encoding="utf-8") == "retain" and not (self.folder / first_run.REL).exists())
        shutil.rmtree(self.folder)
        with mock.patch.object(first_run, "sha256", return_value="0" * 64), self.assertRaisesRegex(first_run.FirstRunError, "pin mismatch"):
            first_run.install(self.ctx)
        self.assertFalse(self.folder.exists())
        self.assertEqual("INSTALLED", first_run.install(self.ctx)["status"])
        dll, rec_p = self.folder / first_run.REL, self.folder / first_run.RECEIPT
        b_dll, b_rec = dll.read_bytes(), rec_p.read_bytes()
        self.assertEqual(("EXACT", b_dll, b_rec, pol["dll_sha256"]),
                         (first_run.install(self.ctx)["status"], dll.read_bytes(), rec_p.read_bytes(), first_run.sha256(dll)))
        modops.write_profile(self.ctx, [self.entry("Other")])
        self.assertIn("+" + first_run.MOD_NAME, (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines())
        dll.write_bytes(b"unexpected")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        self.assertEqual(b"unexpected", dll.read_bytes())
        self._older()
        self.assertEqual("UPGRADED", first_run.install(self.ctx)["status"])
        self.assertEqual((first_run.DLL.read_bytes(), pol["dll_sha256"], "EXACT"),
                         (dll.read_bytes(), json.loads(rec_p.read_text(encoding="utf-8"))["dll_sha256"], first_run.install(self.ctx)["status"]))
        self._older()
        dll.write_bytes(b"user edited")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        self.assertEqual(b"user edited", dll.read_bytes())

    def test_native_source_safety_and_go_wiring(self):
        src = first_run.SOURCE.read_text(encoding="utf-8")
        for tok in ("kNewGame", "kDataLoaded", "kPostLoadGame", "ccQDRSSE001-SurvivalMode.esl", "0x8DF", "0x826",
                    "0x828", "prompted->value = 1.0f", "enabled->value != 0.0f", "toggle->value != 0.0f",
                    "AddTask(", "FIRST_RUN_PLUGIN_INITIALIZED_NORMAL_GO_PLAY"):
            self.assertIn(tok, src)
        self.assertTrue(all(u not in src for u in ("SendInput(", "MessageBox(", "ShowMenu(", "WinExec(")))
        msrc = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        stage = msrc.split("def run_go(", 1)[1].split("def require_mcm_presets(", 1)[0]
        self.assertTrue(stage.index("first_run = install_first_run(ctx)") < stage.index("write_profile(ctx,entries)")
                        < stage.rindex("outcome = run_one_game_stage(ctx, args, entries)"))
        self.assertTrue("fastpath_current(ctx, entries, requires_install=requires_install)" in stage
                        and 'touched.append("ModOps - First Run")' in stage and "ModOps - First Run" in msrc.split("def write_profile(", 1)[1])

if __name__ == "__main__":
    unittest.main()
