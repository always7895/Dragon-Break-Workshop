from fixture import po, put, rjson, wjson, md, ae, af, at
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture  # noqa: F401  a quiet PC
import modops_done, modops_fastpath as fp
DONE_OK = {"status": "DONE", "rows": [{"id": "generators", "status": "DONE"}, {"id": "refcount", "status": "DONE"}, {"id": "lod", "status": "DONE"}]}
class FinalSealTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="f13-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.profile, game = base / "profile", base / "game"
        for p in (self.profile, game, base / 'MO2/mods/TestMod'):
            md(p)
        put(base / 'MO2/mods/TestMod/.modops-install.json', "{}")
        put(game / "SkyrimSE.exe", b"exe")
        put(self.profile / "modlist.txt", "+TestMod\n")
        self.report("modops-deleted-records.json", "PASS")
        self.report("modops-lod-gates.json", "PASS")
        put(self.profile / "modops-lod-auto.json", '{"input_fingerprint":"a"}')
        self.ctx = SimpleNamespace(mo2=base / "MO2", profile_dir=self.profile, game=game, _go_report={"result": "VERIFY_PASS"})
        self.entries, self.receipt = [{"name": "TestMod"}], self.profile / fp.RECEIPT
    def report(self, name, status):
        wjson(self.profile / name, {"status": status})
    def final(self, outcome=0, done=DONE_OK):
        return fp.final_seal(self.ctx, self.entries, outcome, done)
    def assertNoSeal(self, args):
        put(self.receipt, "stale")
        at((self.final(**args)) is None and not (self.receipt.exists()))
    def test_healthy_and_warn_seals(self):
        at((self.receipt) == (self.final()) and (fp.current(self.ctx, self.entries, requires_install=lambda c, e: False)))
        self.setUp()
        self.report("modops-deleted-records.json", "WARN")
        ae(self.receipt, self.final())
    def test_every_blocker_leaves_no_seal_and_removes_the_stale_one(self):
        cases = { "F2 open row": lambda: {"done": {"rows": [{"id": "generators", "status": "NOT_DONE"}]}}, "no done report": lambda: {"done": None}, "F11 FAIL": lambda: self.report("modops-deleted-records.json", "FAIL") or {}, "F11 UNVERIFIED": lambda: self.report("modops-deleted-records.json", "UNVERIFIED") or {}, "F11 missing": lambda: (self.profile / "modops-deleted-records.json").unlink() or {}, "lod row NOT_DONE": lambda: {"done": {"rows": DONE_OK["rows"][:2] + [{"id": "lod", "status": "NOT_DONE"}]}}, "lod row missing": lambda: {"done": {"rows": DONE_OK["rows"][:2]}}, "grass row NOT_DONE": lambda: {"done": {"rows": DONE_OK["rows"] + [{"id": "grass", "status": "NOT_DONE"}]}}, "a second go would start a tool": lambda: {"done": {"rows": DONE_OK["rows"] + [{"id": "second_go", "status": "NOT_DONE"}]}}}
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                self.assertNoSeal(change())
        self.setUp()
        ae("PASS", rjson(self.profile / "modops-lod-gates.json")["status"])
        self.assertNoSeal({"done": {"rows": DONE_OK["rows"][:2] + [{"id": "lod", "status": "NOT_DONE"}]}})
    def test_changed_lod_or_grass_receipt_breaks_the_seal(self):
        miss = lambda: not fp.current(self.ctx, self.entries, requires_install=lambda c, e: False)
        for name in ("modops-lod-auto.json", "modops-lod-gates.json", "modops-grass-auto.json"):
            with self.subTest(name):
                self.final()
                af(miss())
                put(self.profile / name, '{"status":"PASS","changed":1}')
                at(miss())
        self.final()
        af(miss())
        with po(modops_done, "_grass_cache_status", "GENERATED"):
            at(miss())
    def test_a_failed_qa_seals_the_offline_part_only_and_every_change_makes_the_install_untested(self):
        self.final()
        ae("", fp.untested(self.ctx))
        for args in ({"outcome": 1}, {"done": {**DONE_OK, "status": "NOT_DONE"}}):
            at(
                (self.receipt) == (self.final(**args))
                and (fp.current(self.ctx, self.entries, requires_install=lambda c, e: False) and fp.untested(self.ctx))
            )
        self.ctx._go_report["result"] = "POST_VERIFY_FAILED"
        at(self.final() and fp.untested(self.ctx))
        self.ctx._go_report["result"] = "VERIFY_PASS"
        for change in (lambda: (self.ctx.mo2 / "mods/TestMod/new.nif").write_bytes(b"x"), lambda: (self.profile / "modlist.txt").write_text("-TestMod\n"), lambda: (self.ctx.game / "SkyrimSE.exe").write_bytes(b"patched")):
            self.final()
            ae("", fp.untested(self.ctx))
            change()
            self.assertNotEqual("", fp.untested(self.ctx))
