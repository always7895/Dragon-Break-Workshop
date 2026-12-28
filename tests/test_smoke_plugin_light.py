"""Offline cold-capacity plugin classification, inventory and mismatch regressions."""
import contextlib, hashlib, io, json, os, struct, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability as stability
from test_smoke_sort import real_tes4

def _write_plugin(mo2, provider, name, *, light=False, broken=False):
    path = mo2 / "mods" / provider / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if broken:
        path.write_bytes(b"broken TES4")
    else:
        data = bytearray(real_tes4())
        if light:
            struct.pack_into("<I", data, 8, stability.LIGHT_FLAG)
        path.write_bytes(data)
    return path

class PluginLightSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.table = self.base / "owner-bound-plugin-light.json"
        s = mock.patch.dict(os.environ, {"MODOPS_PLUGIN_LIGHT": str(self.table)})
        s.start()
        self.addCleanup(s.stop)

    def row(self, name="Example", plugin="Example.esp", *, light=None, modid=17, fileid=25):
        return self.entry(name, kind="local", modid=modid, fileid=fileid, plugins=[plugin], light=light, archive=name + ".zip")

    def record(self, name, light, entries, *, rules=None):
        if rules is not None:
            self.ctx.rules = rules
        content = {"__policy__": {"generated_by": "test fixture"},
                   "plugins": {name: {"light": light, "owners": sorted(stability.plugin_owner_id(e) for e in entries), "rules": stability.plugin_light_rules_hash(self.ctx.rules, entries)}}}
        modops.write_json(self.table, content)
        return content

    def budget(self, entries):
        r = stability.measure_plugin_budget(self.ctx, entries)
        self.assertEqual((r["full"] + r["light"], r["recorded"]), (r["measured"] + r["recorded"] + r["assumed"] + r["unreadable"], r["recorded_full"] + r["recorded_light"]))
        return r

    def test_classification_precedence_owners_and_rule_hashes(self):
        bm = len(modops.BASE_MASTERS)
        entry = self.row()
        self.record("Example.esp", True, [entry])
        r = self.budget([entry])
        self.assertEqual(((bm, 1), (0, 1, bm, 0), (0, 1), False),
                         ((r["full"], r["light"]), (r["measured"], r["recorded"], r["assumed"], r["unreadable"]), (r["recorded_full"], r["recorded_light"]), "Example.esp" in r["provisional_plugins"]))
        p = _write_plugin(self.mo2, "Example", "Example.esp", light=False)
        r_inst = self.budget([entry])
        self.assertEqual(((bm + 1, 0), (1, 0), [{"plugin": "Example.esp", "light": False}]), ((r_inst["full"], r_inst["light"]), (r_inst["measured"], r_inst["recorded"]), r_inst["measured_plugin_classes"]))
        p.unlink()
        efull = self.row(light=False)
        self.record("Example.esp", True, [efull])
        r_ef = self.budget([efull])
        self.assertEqual((bm + 1, 0, 0, bm + 1), (r_ef["full"], r_ef["light"], r_ef["recorded"], r_ef["assumed"]))
        self.record("Example.esp", True, [entry])
        r_own = self.budget([entry, self.row(name="Overlay", modid=18, fileid=26)])
        self.assertEqual((0, bm + 1, True), (r_own["recorded"], r_own["full"], "Example.esp" in r_own["provisional_plugins"]))
        self.record("Example.esp", True, [entry], rules={"variant_subdir": {"17:25": "Main"}})
        self.assertEqual(1, self.budget([entry])["recorded"])
        self.ctx.rules["variant_subdir"]["17:25"] = "Other"
        r_st = self.budget([entry])
        self.assertEqual((0, bm + 1), (r_st["recorded"], r_st["full"]))
        self.ctx.rules["variant_subdir"]["17:25"], self.ctx.rules["clear_esl_flags"] = "Main", {"999:999": ["Unrelated.esp"]}
        self.assertEqual(1, self.budget([entry])["recorded"])
        self.ctx.rules = {}
        first = self.row(name="Base", light=True)
        ov = self.row(name="Translation", light=None, modid=18, fileid=26)
        self.record("Example.esp", True, [first, ov])
        r_tr = self.budget([first, ov])
        self.assertEqual(((bm, 1, 1), []), ((r_tr["full"], r_tr["light"], r_tr["recorded"]), r_tr["provisional_plugins"]))
        orig = self.row("Original", "Shared.esp", light=False)
        repl = {**self.row("Replacement", "Shared.esp", light=True, modid=18, fileid=26), "patch_for": ["Original"]}
        _write_plugin(self.mo2, "Original", "Shared.esp", light=True)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+Original\n")
        self.record("Shared.esp", True, [orig, repl])
        r_sh = self.budget([orig, repl])
        self.assertEqual((bm + 1, 0), (r_sh["full"], r_sh["recorded"]))
        self.record("Example.esp", False, [entry])
        r_rf = self.budget([entry])
        self.assertEqual((1, 0, bm, bm + 1), (r_rf["recorded_full"], r_rf["recorded_light"], r_rf["assumed"], r_rf["full"]))
        owner_row = self.row("Owner", "Owner.esp")
        rules = {"clear_esl_flags": {"17:25": ["Owner.esp"]}, "variant_subdir": {"17:25": "Main"}, "fomod_choices": {"17:25": ["Choose / A"]},
                 "fomod_preferences": [{"mod_glob": "Owner", "option_substring": "Choice", "group": "Version"}], "unrelated": {"anything": True}}
        exp_h = hashlib.sha256(json.dumps({"17:25": modops.install_rule_inputs(rules, owner_row)}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        self.assertEqual((exp_h, hashlib.sha256(b"{}").hexdigest(), "17:25", "name:Direct Owner|archive:author.zip|sha256:" + "c" * 64),
                         (stability.plugin_light_rules_hash(rules, [owner_row]), stability.plugin_light_rules_hash({}, [owner_row]),
                          stability.plugin_owner_id(owner_row), stability.plugin_owner_id(self.entry("Direct Owner", archive="author.zip", sha256="c" * 64))))

    def test_loader_validation_and_mismatch_reporting(self):
        bm = len(modops.BASE_MASTERS)
        entry = self.row()
        self.assertEqual({}, stability.load_plugin_light_table())
        self.table.write_text("{broken", encoding="utf-8")
        self.assertEqual({}, stability.load_plugin_light_table())
        for inv in ([], {}, {"plugins": []}, {"plugins": "not an object"}):
            modops.write_json(self.table, inv)
            self.assertEqual({}, stability.load_plugin_light_table())
        valid = {"light": True, "owners": [stability.plugin_owner_id(entry)], "rules": stability.plugin_light_rules_hash({}, [entry])}
        modops.write_json(self.table, {"__policy__": {"ignored": True}, "plugins": {
            "Good.esp": valid, "good.ESP": valid, "Safe.esl": valid, "Dir/Wrong.esp": valid, "BadOwner.esp": {**valid, "owners": 5}, "BadClass.esp": {**valid, "light": 1}, "BadRules.esp": {**valid, "rules": None}}})
        self.assertEqual((["safe.esl"], True), (list(stability.load_plugin_light_table()), stability.load_plugin_light_table()["safe.esl"]["light"]))
        self.table.write_bytes(b"{invalid")
        self.assertEqual((0, bm + 1), (self.budget([entry])["recorded"], self.budget([entry])["full"]))
        modops.write_json(self.table, {"plugins": {"Example.esp": {"light": "true", "owners": ["17:25"], "rules": "invalid"}}})
        self.assertEqual((0, 1), (self.budget([entry])["recorded"], len(self.budget([entry])["provisional_plugins"])))
        self.record("Example.esp", True, [entry])
        self.assertEqual([], stability.plugin_light_mismatches(stability.measure_plugin_budget(self.ctx, [entry])))
        _write_plugin(self.mo2, "Example", "Example.esp", light=True)
        self.assertEqual([], stability.plugin_light_mismatches(stability.measure_plugin_budget(self.ctx, [entry])))
        _write_plugin(self.mo2, "Example", "Example.esp", light=False)
        meas = stability.measure_plugin_budget(self.ctx, [entry])
        rep = {"schema": "modops.capacity.v1", "over_capacity": False, "budget_measurement": meas}
        out = io.StringIO()
        with mock.patch.object(stability, "measure_plugin_budget", side_effect=AssertionError("no 2nd")), contextlib.redirect_stdout(out):
            modops.annotate_plugin_light_mismatches(self.ctx, rep, [entry])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(stability, "measure_plugin_budget", side_effect=AssertionError("no 2nd")), contextlib.redirect_stdout(io.StringIO()):
            post = modops.post_cht_capacity_gate(self.ctx, lambda ctx, fix=False: {"over_capacity": False, "budget_measurement": meas}, [entry])
        self.assertTrue("[capacity] plugin-light mismatch: Example.esp recorded light measured full" in out.getvalue()
                        and rep["plugin_light_mismatches"] == [{"plugin": "Example.esp", "recorded": "light", "measured": "full"}]
                        and post["plugin_light_mismatches"] == rep["plugin_light_mismatches"]
                        and modops.load_json(self.ctx.profile_dir / "modops-capacity-post-cht.json")["plugin_light_mismatches"] == rep["plugin_light_mismatches"])
        for r_in, err_sub, patch_os in (
            ({"over_capacity": True, "budget_measurement": {"measured_plugin_classes": [{"plugin": "Example.esp", "light": False}]}}, "OSError", True),
            ({"over_capacity": False, "budget_measurement_error": "ValueError: unreadable header"}, "ValueError", False),
            ({"over_capacity": True}, "ValueError", False),
        ):
            buf = io.StringIO()
            with (mock.patch.object(stability, "load_plugin_light_table", side_effect=OSError("unavailable")) if patch_os else contextlib.nullcontext()), contextlib.redirect_stdout(buf):
                self.assertIs(r_in, modops.annotate_plugin_light_mismatches(self.ctx, r_in, [entry]))
            self.assertTrue("plugin_light_mismatches" not in r_in and f"[capacity] plugin-light mismatch check skipped: {err_sub}" in buf.getvalue())

class PluginLightInventorySmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.table = self.base / "plugin-light-only-on-write.json"
        s = mock.patch.dict(os.environ, {"MODOPS_PLUGIN_LIGHT": str(self.table)})
        s.start()
        self.addCleanup(s.stop)
        self.ctx.profile_dir.mkdir(parents=True)
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+Active\n-Inactive\n")
        self.entries = [
            self.entry("Active", kind="local", modid=1, fileid=11, plugins=["ActiveLight.esp", "Conflicting.esp"], light=None),
            self.entry("Inactive", kind="local", modid=2, fileid=22, plugins=["InactiveFull.esp", "Conflicting.esp"], light=None),
            self.entry("Missing", kind="local", modid=3, fileid=33, plugins=["Missing.esp"], light=None),
            self.entry("Unreadable", kind="local", modid=4, fileid=44, plugins=["Unreadable.esp"], light=None),
        ]
        self.catalog(self.entries)
        for prov, fn, lt, br in (("Active", "ActiveLight.esp", True, False), ("Active", "Conflicting.esp", True, False),
                                 ("Inactive", "InactiveFull.esp", False, False), ("Inactive", "Conflicting.esp", False, False), ("Unreadable", "Unreadable.esp", False, True)):
            _write_plugin(self.mo2, prov, fn, light=lt, broken=br)

    snapshot = lambda self: {str(f.relative_to(self.base)): f.read_bytes() for f in self.base.rglob("*") if f.is_file()}

    def argv(self, *, write=False):
        return ["plugin-light", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--downloads", str(self.ctx.downloads), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools), *(["--write"] if write else [])]

    def test_preview_atomic_write_and_stale_or_incomplete_owners(self):
        before = self.snapshot()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(0, modops.main(self.argv()))
        tbl, counts = stability.plugin_light_inventory(self.ctx, self.entries)
        self.assertTrue(before == self.snapshot() and not self.table.exists() and "[plugin-light] light 1, full 1, not found 1, unreadable 1, left out 1" in out.getvalue()
                        and counts == {"light": 1, "full": 1, "not_found": 1, "unreadable": 1, "left_out": 1} and set(tbl["plugins"]) == {"ActiveLight.esp", "InactiveFull.esp"})
        with contextlib.redirect_stdout(io.StringIO()) as out2:
            self.assertEqual(0, modops.main(self.argv(write=True)))
        after = self.snapshot()
        doc = modops.load_json(self.table)
        raw = self.table.read_text(encoding="utf-8")
        self.assertTrue(set(after) - set(before) == {"plugin-light-only-on-write.json"} and all(after[k] == v for k, v in before.items()) and "[plugin-light] wrote " in out2.getvalue())
        self.assertEqual(("modops.py plugin-light", "Smoke", True, ["ActiveLight.esp", "InactiveFull.esp"], True, False, ["2:22"], stability.plugin_light_rules_hash({}, [self.entries[1]])),
                         (doc["__policy__"]["generated_by"], doc["__policy__"]["profile"], bool(doc["__policy__"]["commit"]), sorted(doc["plugins"]),
                          doc["plugins"]["ActiveLight.esp"]["light"], doc["plugins"]["InactiveFull.esp"]["light"], doc["plugins"]["InactiveFull.esp"]["owners"], doc["plugins"]["InactiveFull.esp"]["rules"]))
        self.assertTrue(doc["plugins"] == {r["name"]: {"light": r["light"], "owners": r["owners"], "rules": r["rules"]} for r in stability.load_plugin_light_table().values()}
                        and raw == json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n" and "\r" not in raw)
        row = self.entry("Old Nexus", kind="nexus", modid=91, fileid=92, archive="archive-not-downloaded.zip", plugins=["OldNexus.esp"], light=None)
        _write_plugin(self.mo2, "Old Nexus", "OldNexus.esp", light=True)
        self.ctx.rules = {"variant_subdir": {"91:92": "New layout"}}
        modops.write_json(self.mo2 / "mods/Old Nexus/.modops-install.json", {"fileid": 92, "archive": row["archive"], "install_rule_inputs": {"variant_subdir": "Old layout"}})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(modops.requires_install(self.ctx, row))
            tbl, counts = stability.plugin_light_inventory(self.ctx, [row])
        self.assertEqual((False, {"light": 0, "full": 0, "not_found": 0, "unreadable": 0, "left_out": 1}), ("OldNexus.esp" in tbl["plugins"], counts))
        self.ctx.rules = {}
        r_fid = self.entry("New File ID", kind="nexus", modid=93, fileid=95, archive="new-id.zip", plugins=["Current.esp"])
        _write_plugin(self.mo2, "New File ID", "Current.esp", light=True)
        modops.write_json(self.mo2 / "mods/New File ID/.modops-install.json", {"fileid": 94, "install_rule_inputs": {}})
        tbl2, c2 = stability.plugin_light_inventory(self.ctx, [r_fid])
        self.assertTrue("Current.esp" not in tbl2["plugins"] and c2["left_out"] == 1)
        partial = self.entry("Incomplete", kind="nexus", modid=96, fileid=97, archive="missing-payload.zip", plugins=["Present.esp", "Absent.esp"])
        _write_plugin(self.mo2, "Incomplete", "Present.esp", light=True)
        tbl3, c3 = stability.plugin_light_inventory(self.ctx, [partial])
        self.assertEqual(({}, 1, 1), (tbl3["plugins"], c3["left_out"], c3["not_found"]))
        inacc = self.entry("Inaccessible", kind="local", modid=98, fileid=99, plugins=["Inaccessible.esp"])
        _write_plugin(self.mo2, "Inaccessible", "Inaccessible.esp", light=True)
        for exc in (OSError, ValueError):
            with mock.patch.object(modops, "requires_install", side_effect=exc("unavailable")):
                tbl4, c4 = stability.plugin_light_inventory(self.ctx, [inacc])
            self.assertTrue("Inaccessible.esp" not in tbl4["plugins"] and c4["left_out"] == 1)
