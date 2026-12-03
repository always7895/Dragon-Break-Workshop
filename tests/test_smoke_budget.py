import struct, unittest
from fixture import FakeMO2, modops
from modops_stability import measure_plugin_budget
from test_smoke_sort import real_tes4

def _light_tes4(**kw):
    b = bytearray(real_tes4(**kw))
    struct.pack_into("<I", b, 8, 0x200)
    return bytes(b)

class PluginBudgetSmoke(FakeMO2, unittest.TestCase):
    def put_plugin(self, provider, name, data):
        p = self.mo2 / "mods" / provider / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def profile(self, lines):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def assert_budget(self, r, *, full, light, measured, assumed, unreadable, safe, recorded=0):
        self.assertEqual((full, light, measured, recorded, assumed, unreadable, recorded, full + light, safe, full - safe, light + safe),
                         (r["full"], r["light"], r["measured"], r["recorded"], r["assumed"], r["unreadable"], r["recorded_full"] + r["recorded_light"],
                          r["measured"] + r["recorded"] + r["assumed"] + r["unreadable"], r["safe_esl_candidates"], r["projected_full"], r["projected_light"]))

    def test_headers_dedup_priority_metadata_and_provisional_rules(self):
        bm = len(modops.BASE_MASTERS)
        self.put_plugin("Installed", "Flagged.esp", _light_tes4(records=[(0x800, 0)]))
        self.put_plugin("Installed", "Native.esl", real_tes4())
        good = self.put_plugin("Installed", "Good.esp", real_tes4(records=[(0x800, 0)]))
        self.put_plugin("Installed", "Bad.esp", real_tes4(records=[(0x1000, 0)]))
        self.put_plugin("Installed", "ScanError.esp", real_tes4() + b"truncated")
        self.put_plugin("Installed", "Broken.esp", b"not a TES4 header")
        self.profile(["+Installed"])
        before = good.read_bytes()
        self.assert_budget(measure_plugin_budget(self.ctx, [
            self.entry("Flagged", plugins=["Flagged.esp"], light=False), self.entry("Native", plugins=["Native.esl"], light=None),
            self.entry("Good", plugins=["Good.esp"], light=True), self.entry("Bad", plugins=["Bad.esp"], light=True),
            self.entry("ScanError", plugins=["ScanError.esp"], light=True), self.entry("Broken", plugins=["Broken.esp"], light=True),
            self.entry("Missing light", plugins=["MissingLight.esp"], light=True), self.entry("Missing null", plugins=["MissingNull.esp"], light=None),
            self.entry("Duplicate light", plugins=["Duplicate.esp"], light=True), self.entry("Duplicate full", plugins=["duplicate.ESP"], light=False),
            self.entry("Base duplicate", plugins=[modops.BASE_MASTERS[0].upper()], light=True), self.entry("Disabled", plugins=["Disabled.esp"], light=True, enabled=False),
        ]), full=11, light=3, measured=5, assumed=8, unreadable=1, safe=1)
        self.assertEqual(before, good.read_bytes())
        self.put_plugin("Dormant", "Dormant.esp", _light_tes4())
        self.profile(["-Dormant"])
        rd = measure_plugin_budget(self.ctx, [self.entry("Dormant", plugins=["Dormant.esp"], light=False)])
        self.assertEqual((1, 1, 1, 0, "Dormant"), (rd["measured"], rd["light"], rd["measured_light"], rd["assumed_light"], rd["installed_headers_observed"][0]["provider"]))
        for prov, fn, raw in (("Low", "Priority.esp", real_tes4(records=[(0x800, 0)])), ("High", "Priority.esp", _light_tes4()),
                              ("Disabled", "Priority.esp", real_tes4()), ("High", "Overwrite.esp", _light_tes4())):
            self.put_plugin(prov, fn, raw)
        (self.mo2 / "overwrite").mkdir(parents=True, exist_ok=True)
        (self.mo2 / "overwrite/Overwrite.esp").write_bytes(real_tes4(records=[(0x1000, 0)]))
        self.profile(["-Disabled", "+High", "+Low"])
        self.assert_budget(measure_plugin_budget(self.ctx, [self.entry("Candidates", plugins=["priority.ESP", "Overwrite.esp"], light=True)]), full=6, light=1, measured=2, assumed=5, unreadable=0, safe=0)
        (self.mo2 / "overwrite/Overwrite.esp").unlink()
        self.assert_budget(measure_plugin_budget(None, [
            self.entry("Light", plugins=["Light.esp"], light=True), self.entry("Unknown", plugins=["Unknown.esl"], light=None),
            self.entry("Dup true", plugins=["Shared.esp"], light=True), self.entry("Dup true again", plugins=["shared.ESP"], light=True),
            self.entry("Base", plugins=[modops.BASE_MASTERS[0].lower()], light=True),
        ]), full=6, light=2, measured=0, assumed=8, unreadable=0, safe=0)
        rp = measure_plugin_budget(None, [
            {"plugins": ["Unknown.esp"], "light": None}, {"plugins": ["unknown.ESP"]}, {"plugins": ["Maybe.esp"], "light": True}, {"plugins": ["maybe.ESP"], "light": None},
            {"name": "Original", "plugins": ["KnownFull.esp"], "light": False}, {"name": "Replacement", "plugins": ["knownfull.ESP"], "light": None},
            {"plugins": ["KnownLight.esp"], "light": True}, {"plugins": [modops.BASE_MASTERS[0].lower()], "light": None}, {"plugins": ["Disabled.esp"], "enabled": False}])
        self.assertEqual([modops.BASE_MASTERS[0], "Unknown.esp", "Maybe.esp", "KnownFull.esp"], rp["provisional_plugins"])
        self.assert_budget(rp, full=bm + 3, light=1, measured=0, assumed=bm + 4, unreadable=0, safe=0)
        self.put_plugin("Installed", "Light.esp", _light_tes4())
        self.put_plugin("Installed", "Full.esp", real_tes4())
        self.profile(["+Installed"])
        ri = measure_plugin_budget(self.ctx, [{"plugins": ["light.ESP", "full.ESP", "broken.ESP"], "light": None}, {"plugins": ["Missing.esp"]}])
        self.assertEqual((["Missing.esp"], bm + 3, 1, 2, bm + 1, 1), (ri["provisional_plugins"], ri["full"], ri["light"], ri["measured"], ri["assumed"], ri["unreadable"]))

    def test_creations_pending_replacements_and_grow_baseline(self):
        bm = len(modops.BASE_MASTERS)
        for name in ("Unknown.esp", "Full.esp", "Installed.esp"):
            self.put_plugin("Original", name, _light_tes4())
        self.put_plugin("Installed replacement", "Installed.esp", _light_tes4())
        self.profile(["+Installed replacement", "+Original"])
        r_rep = measure_plugin_budget(self.ctx, [
            self.entry("Original", plugins=["Unknown.esp", "Full.esp", "Installed.esp"], light=True),
            self.entry("Unknown replacement", plugins=["unknown.ESP"], light=None, patch_for=["oRiginal"]),
            self.entry("Full replacement", plugins=["full.ESP"], light=False, patch_for=["ORIGINAL"]),
            self.entry("Installed replacement", plugins=["installed.ESP"], light=None, patch_for=["original"])])
        self.assertEqual(["Unknown.esp"], r_rep["provisional_plugins"])
        self.assert_budget(r_rep, full=bm + 2, light=1, measured=1, assumed=bm + 2, unreadable=0, safe=0)
        self.put_plugin("Original", "Shared.esp", _light_tes4())
        self.profile(["+Original"])
        r_inv = measure_plugin_budget(self.ctx, [self.entry("Original", plugins=["Shared.esp"], light=True), self.entry("Replacement", plugins=["Shared.esp"], light=None, patch_for=["Original", 42])])
        self.assertTrue("Shared.esp" in r_inv["provisional_plugins"] and r_inv["full"] == bm + 1)
        data = self.game / "Data"
        for fn, raw in (("CreationFull.esm", real_tes4()), ("CreationLight.esl", real_tes4()), ("CreationFlagged.esm", _light_tes4()),
                        ("CreationBroken.esl", b"broken"), ("CreationWinner.esm", real_tes4()), (modops.BASE_MASTERS[0], real_tes4())):
            (data / fn).write_bytes(raw)
        (self.game / "Skyrim.ccc").write_text("\n".join(["CreationFull.esm", "creationfull.ESM", "CreationLight.esl", "CreationFlagged.esm", "CreationBroken.esl", "CreationWinner.esm", "Missing.esl", modops.BASE_MASTERS[0].upper()]) + "\n", encoding="utf-8")
        self.put_plugin("Winner", "CreationWinner.esm", _light_tes4())
        self.profile(["+Winner"])
        rc = measure_plugin_budget(self.ctx, [self.entry("Duplicate", plugins=["creationfull.ESM", "creationlight.ESL"], light=True)])
        self.assert_budget(rc, full=bm + 2, light=3, measured=5, assumed=bm - 1, unreadable=1, safe=0)
        self.assertEqual(("CreationBroken.esl", []), (rc["unreadable_headers"][0]["plugin"], rc["provisional_plugins"]))
        for p in data.glob("*"):
            p.unlink()
        (data / "Creation.esl").write_bytes(real_tes4())
        (self.game / "Skyrim.ccc").write_text("Creation.esl\n", encoding="utf-8")
        names = [f"Baseline{i:03d}.esp" for i in range(184)]
        for n in names:
            self.put_plugin("Baseline", n, _light_tes4())
        self.profile(["+Baseline"])
        baseline = self.entry("Baseline", plugins=names)
        self.catalog([baseline])
        cand = {"name": "New", "kind": "nexus", "modid": 123, "fileid": 456, "version": "1", "file_name": "Main", "file_version": "1",
                "plugins": [f"New{i:02d}.esp" for i in range(12)], "light": None, "category": "2 UI, HUD, QoL", "requires": [], "cht": None, "runtime_evidence": "unverified", "why": "test"}
        res, adds, _, bud = modops.grow_plan({"entries": [baseline]}, {"entries": [cand]}, ctx=self.ctx)
        self.assertEqual(((17, 185, 185, 17), "New", 2), ((bud["full"], bud["light"], bud["measured"], bud["assumed"]), adds[0]["name"], len(res["entries"])))

if __name__ == "__main__":
    unittest.main()
