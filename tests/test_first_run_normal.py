import hashlib
import inspect, json
import shutil
import unittest
from unittest import mock

from fixture import FakeMO2, ROOT, modops, po, put, rbytes, rjson, rtxt, wjson, md, ae, ain, at
import modops_first_run as first_run
from modops_stability import parse_skse_version

class NormalFirstRunSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.catalog([])
        self.folder = self.mp(first_run.MOD_NAME)

    def _older(self, raw=b"older pinned dll"):
        shutil.rmtree(self.folder, ignore_errors=True)
        first_run.install(self.ctx)
        put(self.folder / first_run.REL, raw)
        rec = self.folder / first_run.RECEIPT
        saved = rjson(rec)
        saved["dll_sha256"] = hashlib.sha256(raw).hexdigest()
        wjson(rec, saved)

    def test_pin_install_ownership_tamper_and_upgrades(self):
        pol = first_run.verify_pin()
        hdr = parse_skse_version(first_run.DLL)
        ae(("ModOpsFirstRun", hashlib.sha256(rbytes(first_run.SOURCE)).hexdigest(),
                          hashlib.sha256(rbytes(first_run.DLL)).hexdigest(), "HEADER_OK", True),
                         (pol["plugin"], pol["source_sha256"], pol["dll_sha256"], hdr["status"], hdr["compatible"]))
        self.folder.mkdir()
        put(self.folder / "owner.ini", "retain")
        with self.assertRaisesRegex(first_run.FirstRunError, "owned receipt"):
            first_run.install(self.ctx)
        at(rtxt(self.folder / "owner.ini") == "retain" and not (self.folder / first_run.REL).exists())
        shutil.rmtree(self.folder)
        with po(first_run, "sha256", "0" * 64), self.assertRaisesRegex(first_run.FirstRunError, "pin mismatch"):
            first_run.install(self.ctx)
        at(not (self.folder.exists()) and ("INSTALLED") == (first_run.install(self.ctx)["status"]))
        dll = self.folder / first_run.REL
        rec_p = self.folder / first_run.RECEIPT
        b_dll = rbytes(dll)
        b_rec = rbytes(rec_p)
        ae(("EXACT", b_dll, b_rec, pol["dll_sha256"]),
                         (first_run.install(self.ctx)["status"], rbytes(dll), rbytes(rec_p), first_run.sha256(dll)))
        modops.write_profile(self.ctx, [self.entry("Other")])
        ain("+" + first_run.MOD_NAME, (self.pf("modlist.txt")).read_text("utf-8-sig").splitlines())
        put(dll, b"unexpected")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        ae(b"unexpected", rbytes(dll))
        self._older()
        ae("UPGRADED", first_run.install(self.ctx)["status"])
        ae((rbytes(first_run.DLL), pol["dll_sha256"], "EXACT"),
                         (rbytes(dll), rjson(rec_p)["dll_sha256"], first_run.install(self.ctx)["status"]))
        self._older()
        put(dll, b"user edited")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        ae(b"user edited", rbytes(dll))

    def test_native_source_safety_and_go_wiring(self):
        src = rtxt(first_run.SOURCE)
        for tok in ("kNewGame", "kDataLoaded", "kPostLoadGame", "ccQDRSSE001-SurvivalMode.esl", "0x8DF", "0x826",
                    "0x828", "prompted->value = 1.0f", "enabled->value != 0.0f", "toggle->value != 0.0f",
                    "AddTask(", "FIRST_RUN_PLUGIN_INITIALIZED_NORMAL_GO_PLAY"):
            ain(tok, src)
        at(all(u not in src for u in ("SendInput(", "MessageBox(", "ShowMenu(", "WinExec(")))
        msrc = rtxt(ROOT / "tools/modops.py")
        ain('"ModOps - First Run"]', inspect.getsource(modops.go_snapshot))  # backed up before it is replaced
        ain("ModOps - First Run", msrc.split("def write_profile(", 1)[1])
