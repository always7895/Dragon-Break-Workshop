"""F9 bare-PC preflight, refusals and resumable owner-download wait."""
import contextlib, io, json, unittest
from fixture import ROOT  # noqa: F401
import modops_bootstrap as boot, test_fresh_bootstrap as fresh
class _Case(unittest.TestCase):
    def setUp(self): fresh.FreshBootstrapOffline.setUp(self)
    seed_skse = fresh.FreshBootstrapOffline.seed_skse
    def bootstrap(self, project=None): return boot.Bootstrap(project or self.project, ops=self.ops, pins=self.pins, profile="Smoke")
    def prepare(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): return self.bootstrap().prepare(), out.getvalue()
    def row(self, receipt, check): return next(r for r in receipt["preflight"] if r["check"] == check)
    def write_settings(self, **values):
        p = self.project / "config" / "local-settings.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(values), encoding="utf-8")
    def actions(self): return [e[0] for e in self.ops.events]
class Refusals(_Case):
    def test_unwritable_folders_and_missing_dlc(self):
        for locked, settings in ((self.game, {}), (self.project, {}), (self.base / "MO2", {"mo2_root": str(self.base / "MO2")})):
            with self.subTest(locked=locked.name):
                self.setUp()
                self.ops.locked = [str(self.base / locked.relative_to(locked.parents[len(locked.parts) - len(self.base.parts) - 1]))]
                if settings: self.write_settings(mo2_root=str(self.base / "MO2"))
                self.assertRaisesRegex(boot.BootstrapError, "不允許寫入", lambda: self.bootstrap().prepare())
                self.assertFalse({"download", "snapshot", "host"} & set(self.actions()))
        self.setUp()
        for m in ("Dragonborn.esm", "HearthFires.esm"): (self.game / "Data" / m).unlink()
        self.ops.open_uri = lambda uri: self.ops.events.append(("uri", uri)) or [(self.game / "Data" / m).write_bytes(b"x") for m in ("Dragonborn.esm", "HearthFires.esm")]
        self.assertEqual("PROVISIONED", self.prepare()[0]["status"])  # Steam repairs its own files
        self.assertIn(("uri", "steam://validate/489830"), self.ops.events)
    def test_missing_ini_source_changes_nothing(self):
        (self.game / "Medium.ini").unlink()
        inst = self.bootstrap()
        inst.discover()
        self.assertRaisesRegex(boot.BootstrapError, "Game-supplied source for SkyrimPrefs.ini is missing", inst.ensure_inis)
        self.assertTrue(not (inst.context.ini / "Skyrim.ini").exists() and "snapshot" not in self.actions())
class ResumeAfterTimeout(_Case):
    def setUp(self):
        super().setUp()
        self.pins["artifacts"]["mo2"]["owner_click"] = True
    def provision(self, wait_seconds=2):
        clock, out = {"now": 0}, io.StringIO()
        inst = boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke", clock=lambda: clock["now"], sleep=lambda s: clock.__setitem__("now", clock["now"] + s), wait_seconds=wait_seconds)
        with contextlib.redirect_stdout(out): return inst.prepare(), out.getvalue()
    def test_rerun_after_timeout_and_new_missing_file_reopens_page(self):
        with self.assertRaisesRegex(boot.BootstrapError, "等待你點擊下載：mo2.*會從這一步接續"): self.provision()
        sp = self.project / ".bootstrap" / "state.json"
        st = json.loads(sp.read_text())
        self.assertEqual(("WAITING_OWNER_DOWNLOADS", ["mo2"], ["inis"], 1), (st["status"], st["missing"], st["completed"], self.actions().count("open_page")))
        self.assertTrue(st["receipt"]["snapshots"])
        pin = self.pins["artifacts"]["mo2"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])
        rec, out = self.provision()
        self.assertEqual(("PROVISIONED", 1, 2, "PROVISIONED", b"synthetic MO2"), (rec["status"], self.actions().count("open_page"), len(rec["inis"]), json.loads(sp.read_text())["status"], (self.project / "MO2" / "ModOrganizer.exe").read_bytes()))
        self.assertTrue(st["receipt"]["snapshots"][0] in rec["snapshots"] and "接續" in out)
        self.setUp()
        sp = self.project / ".bootstrap" / "state.json"
        self.assertRaises(boot.BootstrapError, lambda: self.provision())
        st2 = json.loads(sp.read_text())
        st2["missing"] = ["skse"]
        sp.write_text(json.dumps(st2), encoding="utf-8")
        self.assertRaises(boot.BootstrapError, lambda: self.provision())
        self.assertEqual(2, self.actions().count("open_page"))
