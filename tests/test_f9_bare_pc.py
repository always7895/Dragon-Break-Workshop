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
class PreflightWarnings(_Case):
    def test_pagefile_defender_and_steam_auto_update_preflights(self):
        for pf, exp_st in ((["?:\\pagefile.sys"], "OK"), (["C:\\pagefile.sys 0 0"], "OK"), (["C:\\pagefile.sys 16384 20480"], "OK"), (["C:\\pagefile.sys 4096 10240", "D:\\pagefile.sys 4096 10240"], "OK"), ([""], "WARN"), (None, "UNVERIFIED")):
            self.assertEqual(exp_st, boot.pagefile_status(pf)[0])
        self.assertEqual(("WARN", "no pagefile is configured"), boot.pagefile_status([""]))
        self.ops.paging_files = ["C:\\pagefile.sys 4096 8192"]
        rec, out = self.prepare()
        row = self.row(rec, "pagefile")
        self.assertTrue((row["status"], rec["status"]) == ("WARN", "PROVISIONED") and "8192 MB, below 20480 MB" in row["detail"] and "[preflight] WARN pagefile" in out and "sysdm.cpl" in out and "System managed size" in out and self.row(rec, "defender_exclusions")["status"] == "OK" and self.row(rec, "steam_auto_update")["status"] == "WARN" and "AutoUpdateBehavior=0" in self.row(rec, "steam_auto_update")["detail"] and "Only update this game when I launch it" in out)
        self.setUp()
        self.ops.exclusions = [str(self.game)]
        rec2, out2 = self.prepare()
        r_def, mo2 = self.row(rec2, "defender_exclusions"), (self.project / "MO2").resolve()
        self.assertTrue(r_def["status"] == "WARN" and all(str(p) in r_def["detail"] for p in (mo2, (self.project / "ModOps-Tools").resolve(), mo2 / "downloads")) and str(self.game.resolve()) + ";" not in r_def["detail"] + ";" and "Virus & threat protection > Manage settings > Exclusions" in out2)
        self.setUp()
        self.ops.exclusions = None
        rec3, out3 = self.prepare()
        self.assertTrue(self.row(rec3, "defender_exclusions")["status"] == "UNVERIFIED" and "administrator" in self.row(rec3, "defender_exclusions")["detail"] and "[preflight] UNVERIFIED defender_exclusions" in out3)
        self.setUp()
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text('"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" "AutoUpdateBehavior" "1" }', encoding="utf-8")
        self.assertEqual("OK", self.row(self.prepare()[0], "steam_auto_update")["status"])
class Refusals(_Case):
    def test_program_files_never_launched_existing_inis_and_missing_dlc(self):
        game = self.base / "Program Files (x86)" / "Steam" / "steamapps" / "common" / "Skyrim Special Edition"
        game.mkdir(parents=True)
        (game / "SkyrimSE.exe").write_bytes(b"synthetic")
        self.write_settings(game_root=str(game))
        with self.assertRaisesRegex(boot.BootstrapError, "Skyrim game folder is inside .*Program Files") as c1:
            self.bootstrap().prepare()
        self.assertTrue("Settings > Storage" in str(c1.exception) and "choose Move" in str(c1.exception) and json.loads((self.project / "config" / "local-settings.json").read_text()) == {"game_root": str(game)})
        self.setUp()
        self.write_settings(mo2_root=str(self.base / "Program Files" / "MO2"))
        with self.assertRaisesRegex(boot.BootstrapError, "MO2 folder is inside") as c2:
            self.bootstrap().prepare()
        self.assertTrue("C:\\DBW" in str(c2.exception) and "snapshot" not in self.actions())
        proj = self.base / "Program Files" / "Dragon Break Workshop"
        proj.mkdir(parents=True)
        self.assertRaisesRegex(boot.BootstrapError, "Dragon Break Workshop folder is inside", lambda: self.bootstrap(proj).prepare())
        self.assertFalse((proj / "config" / "local-settings.json").exists())
        self.setUp()
        self.ops.registry_path = None
        with self.assertRaisesRegex(boot.BootstrapError, "never been started") as c3:
            self.bootstrap().prepare()
        self.assertTrue(all(s in str(c3.exception) for s in ("Only update this game when I launch it", "start it once (Play)", "quit, then start again")) and not any(a in self.actions() for a in ("download", "snapshot", "consent")))
        docs = self.base / "Redirected Documents" / "My Games" / "Skyrim Special Edition"
        docs.mkdir(parents=True)
        (docs / "Skyrim.ini").write_bytes(b"[General]\n")
        self.assertEqual("PROVISIONED", self.prepare()[0]["status"])
        self.setUp()
        for m in ("Dragonborn.esm", "HearthFires.esm"):
            (self.game / "Data" / m).unlink()
        with self.assertRaisesRegex(boot.BootstrapError, "masters are missing .*HearthFires.esm, Dragonborn.esm") as c4:
            self.bootstrap().prepare()
        self.assertTrue("Verify integrity of game files" in str(c4.exception) and not any(a in self.actions() for a in ("download", "snapshot", "consent")) and not (self.game / "skse64_loader.exe").exists())
class RuntimeAndInis(_Case):
    def test_vc_runtime_states_and_inis_creation_or_missing_source(self):
        self.ops.vc_consent = None
        with self.assertRaisesRegex(boot.BootstrapError, "owner action required") as c1:
            self.bootstrap().prepare()
        self.assertTrue(boot.VC_RUNTIME_PAGE in str(c1.exception) and self.pins["artifacts"]["vcredist"]["url"] in str(c1.exception) and "installer" not in self.actions() and ("download", self.pins["artifacts"]["vcredist"]["url"]) not in self.ops.events)
        self.ops.vc_consent = False
        self.assertRaisesRegex(boot.BootstrapError, "installation was declined", lambda: self.bootstrap().prepare())
        self.assertNotIn("installer", self.actions())
        self.setUp()
        self.ops.vc_installed = True
        self.assertTrue(self.prepare()[0]["status"] == "PROVISIONED" and not any(a in self.actions() for a in ("consent", "installer", "signature")))
        self.setUp()
        inst = self.bootstrap()
        inst.discover()
        inst.ensure_inis()
        docs = inst.context.ini
        self.assertTrue(((self.game / "Skyrim_Default.ini").read_bytes(), (self.game / "Medium.ini").read_bytes(), ["Skyrim.ini", "SkyrimPrefs.ini"]) == ((docs / "Skyrim.ini").read_bytes(), (docs / "SkyrimPrefs.ini").read_bytes(), sorted(boot.Path(r["copy"]).name for r in inst.receipt["inis"])) and "snapshot" in self.actions())
        self.setUp()
        (self.game / "Medium.ini").unlink()
        inst2 = self.bootstrap()
        inst2.discover()
        self.assertRaisesRegex(boot.BootstrapError, "Game-supplied source for SkyrimPrefs.ini is missing", lambda: inst2.ensure_inis())
        self.assertTrue(not (inst2.context.ini / "Skyrim.ini").exists() and "snapshot" not in self.actions())
class ResumeAfterTimeout(_Case):
    def setUp(self):
        super().setUp()
        self.pins["artifacts"]["mo2"]["owner_click"] = True
    def provision(self, wait_seconds=2):
        clock, out = {"now": 0}, io.StringIO()
        with contextlib.redirect_stdout(out):
            return boot.provision(self.bootstrap(), clock=lambda: clock["now"], sleep=lambda s: clock.__setitem__("now", clock["now"] + s), wait_seconds=wait_seconds), out.getvalue()
    def test_rerun_after_timeout_and_new_missing_file_reopens_page(self):
        with self.assertRaisesRegex(boot.BootstrapError, "did not arrive .*press Start again: bootstrap resumes"):
            self.provision()
        sp = self.project / ".bootstrap" / "state.json"
        st = json.loads(sp.read_text())
        first_snaps = st["receipt"]["snapshots"]
        self.assertTrue((st["status"], st["missing"], st["page_opened"], st["completed"], self.actions().count("open_page"), self.actions().count("installer")) == ("WAITING_OWNER_DOWNLOADS", ["mo2"], True, ["runtime", "inis"], 1, 1) and bool(first_snaps))
        pin = self.pins["artifacts"]["mo2"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])
        rec, out = self.provision()
        self.assertTrue((rec["status"], self.actions().count("open_page"), self.actions().count("installer"), self.actions().count("consent"), len(rec["inis"]), json.loads(sp.read_text())["status"], (self.project / "MO2" / "ModOrganizer.exe").read_bytes()) == ("PROVISIONED", 1, 1, 1, 2, "PROVISIONED", b"synthetic MO2") and "Resuming the run that stopped" in out and "completed steps: runtime, inis" in out and set(first_snaps) <= set(rec["snapshots"]))
        self.setUp()
        sp = self.project / ".bootstrap" / "state.json"
        self.assertRaises(boot.BootstrapError, lambda: self.provision())
        st2 = json.loads(sp.read_text())
        st2["missing"] = ["skse"]
        sp.write_text(json.dumps(st2), encoding="utf-8")
        self.assertRaises(boot.BootstrapError, lambda: self.provision())
        self.assertEqual(2, self.actions().count("open_page"))
if __name__ == "__main__":
    unittest.main()
