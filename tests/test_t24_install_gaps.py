import json, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeBodySlide, FakeMO2, modops, put, zip_file, pm, po, rbytes, rtxt, wjson, md, ae, af, ain, at
import modops_build_pipeline as build, modops_vfs_engine as vfs_ow, modops_vfs_engine as vfs_tx
CATA = "meshes/actors/character/animations/OpenAnimationReplacer/CATA/Heavy Armor/male/"
GLOBAL = "meshes/actors/character/animations/male/"
def transform_entry(**extra):
    return {"name": "Leviathan Fixture", "enabled": True, "priority": 0, "kind": "direct", "modid": 0, "fileid": None, "archive": "", "version": "2.3", "plugins": [], "install_transform": {"required": True, "method": "route", "file_mappings": [ {"source_path": "Leviathan/data/" + GLOBAL + n, "destination_path": CATA + n} for n in ("mt_idle.hkx", "mt_walkforward.hkx")]}, **extra}
class InstallTransformTests(FakeMO2, unittest.TestCase):
    def archive(self):
        return zip_file(self.base / "leviathan.zip", {"Leviathan/data/" + GLOBAL + name: data for name, data in (("mt_idle.hkx", b"idle"), ("mt_walkforward.hkx", b"walk"), ("mt_unrouted.hkx", b"extra"))})
    def test_install_transform_routing_and_catalogue(self):
        row = transform_entry()
        at(modops.install_one(self.ctx, row, self.archive()))
        folder = self.mp(row["name"])
        ae((b"idle", b"walk", False), ((folder / (CATA + "mt_idle.hkx")).read_bytes(), (folder / (CATA + "mt_walkforward.hkx")).read_bytes(),
            (folder / "meshes/actors/character/animations/male").exists()))
        rec = modops.load_json(folder / ".modops-install.json")
        ae((modops.install_transform_digest(row), 2, False), (rec["install_transform"], len(rec["transformed"]), modops.requires_install(self.ctx, row)))
        (folder / GLOBAL.rstrip("/")).mkdir(parents=True)
        (folder / (GLOBAL + "mt_idle.hkx")).write_bytes(b"idle")
        at(modops.requires_install(self.ctx, row))
        modops.write_json(folder / ".modops-install.json", {"name": row["name"], "kind": "direct", "version": "2.3", "excluded": []})
        with pm("builtins.print") as out:
            at(modops.requires_install(self.ctx, row))
        ain("install_transform not applied", str(out.call_args_list))
        self.setUp()
        bad_src = transform_entry()
        bad_src["install_transform"]["file_mappings"].append({"source_path": "Leviathan/data/" + GLOBAL + "mt_missing.hkx", "destination_path": CATA + "mt_missing.hkx"})
        self.assertRaisesRegex(modops.ModopsError, "INSTALL_TRANSFORM_SOURCE_MISSING", lambda: modops.install_one(self.ctx, bad_src, self.archive()))
        af((self.mp(bad_src["name"])).exists())
        for dest, msg in (("../x/mt_idle.hkx", "INVALID_INSTALL_TRANSFORM"), ("SKSE/x.dll", "executable or plugin")):
            r = transform_entry()
            r["install_transform"]["file_mappings"][0]["destination_path"] = dest
            self.assertRaisesRegex(modops.ModopsError, msg, lambda: modops.install_transform_plan(r))
        opt = transform_entry()
        opt["install_transform"]["required"] = False
        ae(([], None, False), (modops.install_transform_plan(opt), modops.install_transform_digest(opt), modops._install_transform_wrong(self.base, opt)))
        rows = [e for e in modops.load_json(modops.ROOT / 'config/modlist-catalog.json')["entries"] if e.get("install_transform", {}).get("required")]
        self.assertGreaterEqual(len(rows), 9)
        for r in rows:
            pairs = modops.install_transform_plan(r)
            at(pairs and all("/OpenAnimationReplacer/CATA/" in dst for src, dst in pairs if src.endswith(".hkx")), r["name"])
class OverwriteQuarantineTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.overwrite, self.entries = self.mo2 / "overwrite", [self.entry("Pandora Output", kind="generated"), self.entry("PGPatcher Output", kind="generated")]
        for e in self.entries:
            (self.mp(e["name"])).mkdir(parents=True)
    def put(self, relative, data=b"x"):
        return put(self.overwrite / relative, data)
    def test_quarantine_behavior_shadow_dry_run_clash_and_fastpath(self):
        beh = "meshes/actors/character/_1stperson/Behaviors/mt_behavior.hkx"
        self.put(beh, b"old behavior")
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"[x]")
        self.put("textures/a.dds", b"stale")
        gen = put(self.mp('PGPatcher Output/textures/a.dds'), b"new")
        self.put("SKSE/Plugins/keep.log", b"log")
        at(vfs_ow.pending(self.ctx, self.entries))
        res = vfs_ow.quarantine(self.ctx, self.entries)
        folder = self.mp(vfs_ow.OW_QUARANTINE_MOD)
        self.assertEqual(
            (["Data/SKSE/Plugins/Fix/Settings.ini"], 2, True, False, False, b"[x]", b"new", True, False, 1, False),
            (res["moved"], len(res["deleted"]), res["regenerate"], (folder / beh).exists(),
             (folder / "textures/a.dds").exists(), (folder / "Data/SKSE/Plugins/Fix/Settings.ini").read_bytes(),
             gen.read_bytes(), (self.overwrite / "SKSE/Plugins/keep.log").is_file(), (self.overwrite / "Data").exists(),
             len(json.loads((folder / vfs_ow.OW_RECEIPT).read_text("utf-8"))["files"]), vfs_ow.pending(self.ctx, self.entries)),
        )
        self.setUp()
        self.put("textures/a.dds")
        put(self.mp('PGPatcher Output/textures/a.dds'), b"new")
        res2 = vfs_ow.quarantine(self.ctx, self.entries)
        ae((["textures/a.dds"], [], False), (res2["deleted"], res2["moved"], res2["regenerate"]))
        self.setUp()
        self.put("Data/x.ini")
        ae(([], True), (vfs_ow.quarantine(self.ctx, self.entries, dry_run=True)["moved"], (self.overwrite / "Data/x.ini").is_file()))
        (self.overwrite / "Data/x.ini").unlink()
        ae(([], False), (vfs_ow.quarantine(self.ctx, self.entries)["moved"], (self.mp(vfs_ow.OW_QUARANTINE_MOD)).exists()))
        self.setUp()
        self.put("Data/SKSE/Plugins/x.ini", b"second")
        qf = self.mp(vfs_ow.OW_QUARANTINE_MOD) / "Data/SKSE/Plugins"
        put(qf / "x.ini", b"first")
        vfs_ow.quarantine(self.ctx, self.entries)
        ae((b"first", b"second"), (rbytes(qf / "x.ini"), rbytes(qf / "x.ini.dup1")))
        md(self.ctx.profile_dir)
        modops.write_profile(self.ctx, [])
        ain("-" + vfs_ow.OW_QUARANTINE_MOD, rtxt(self.pf("modlist.txt")).splitlines())
        self.setUp()
        self.put("Data/x.ini")
        import modops_fastpath
        fp = wjson(self.base / "fast.json", {"schema": modops_fastpath.SCHEMA, "prelaunch_complete": True, "manifest": {"files": {"a": "b"}, "metadata": {}}})
        with po(modops_fastpath, "manifest", {"files": {"a": "b"}, "metadata": {}}), po(modops_fastpath, "_receipt", fp):
            af(modops_fastpath.current(self.ctx, self.entries, requires_install=lambda *_: False))
            vfs_ow.quarantine(self.ctx, self.entries)
            at(modops_fastpath.current(self.ctx, self.entries, requires_install=lambda *_: False))
class DataGapTests(unittest.TestCase):
    def test_mcm_exclusions_bodyslide_and_purple_signature(self):
        import modops_mcm
        presets = modops_mcm.json.loads(rtxt(modops.ROOT / 'config/mcm-presets.json'))
        modops_mcm._validate(presets)
        ok = presets["__policy__"]["defaults_ok"]
        at(len(ok) == 21 and len(set(presets) - {"__policy__"}) == 21 and not (set(ok) & (set(presets) - {"__policy__"})))
        bad = json.loads(json.dumps(presets))
        bad["__policy__"]["defaults_ok"]["Precision"] = "clash"
        self.assertRaises(modops_mcm.MCMPresetError, lambda: modops_mcm._validate(bad))
        cat = modops.load_json(modops.ROOT / 'config/modlist-catalog.json')
        wanted = {"Praedy's Apocrypha - SE 1.2", "JS Purses and Septims SE 2K Clean Direct", "Octo's Survey - PBR Mossy and Frozen Mountains 1.0.0", "Vanilla PBR AIO 1.33.1"}
        seen = set()
        for row in cat["entries"]:
            if row.get("exclude_files"):
                modops.normalized_exclusions(row)
                if row["name"] in wanted:
                    seen.add(row["name"])
                    ae("nexus", row["kind"])
        ae(wanted, seen)
        cfg = build._body_config(cat["build_pipeline"]["bodyslide"])
        ae((True, "CBBE Curvy"), (cfg["merge_missing"], cfg["preset"]))
        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp)
            self.assertIsNone(vfs_tx.pgpatcher_purple_signature(prof))
            rows = [{"severity": "PURPLE", "mod": "PGPatcher Output", "mesh": "meshes/a.nif"}, {"severity": "PURPLE", "mod": "Other", "mesh": "meshes/b.nif"}, {"severity": "DEGRADED", "mod": "PGPatcher Output", "mesh": "meshes/c.nif"}]
            rep = {"status": "COMPLETE", "rows": rows}
            wjson(prof / "modops-textures.json", rep)
            first = vfs_tx.pgpatcher_purple_signature(prof)
            ae(64, len(first))
            rows[1]["mesh"] = "meshes/z.nif"
            wjson(prof / "modops-textures.json", rep)
            ae(first, vfs_tx.pgpatcher_purple_signature(prof))
            rows[0]["mesh"] = "meshes/new.nif"
            wjson(prof / "modops-textures.json", rep)
            self.assertNotEqual(first, vfs_tx.pgpatcher_purple_signature(prof))
            rep["status"] = "PARTIAL_TIME_LIMIT"
            wjson(prof / "modops-textures.json", rep)
            self.assertIsNone(vfs_tx.pgpatcher_purple_signature(prof))
class BodySlideMergeTests(FakeBodySlide, unittest.TestCase):
    TOOL = "Tool"
    GROUPS = {"Src": "KSA Only"}
    def setUp(self):
        super().setUp()
        self.config.update(merge_missing=True, trimorphs=True)
        self.calls = []
        put(self.target / 'meshes/existing.nif', b"owner built")
        self.enterContext(po(modops, "snapshot", self.base / "snap"))
    def runner(self, args, **kw):
        self.calls.append(args)
        out = Path(args[args.index("--targetdir") + 1])
        md(out / 'meshes/kreis')
        put(out / 'meshes/existing.nif', b"would overwrite")
        put(out / 'meshes/kreis/ksa.nif', b"new ksa mesh")
        put(out / 'meshes/kreis/ksa.tri', b"new ksa tri")
        return subprocess.CompletedProcess(args, 0, "ok")
    def test_adds_only_missing_files_and_failure_paths(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertTrue((("GENERATED", 2, b"owner built", b"new ksa mesh", {"meshes/kreis/ksa.nif", "meshes/kreis/ksa.tri"})) == ((first["status"], first["added_count"], (self.target / "meshes" / "existing.nif").read_bytes(), (self.target / "meshes/kreis/ksa.nif").read_bytes(), set(json.loads((self.target / build.BODY_ADDITIONS).read_text("utf-8"))["files"]))) and (all(flag in self.calls[0] for flag in ("--groupbuild", "--preset", "--trimorphs", "--targetdir"))) and ("CURRENT") == (build.run_bodyslide(self.ctx, self.config)["status"]))
        put(self.pf("modlist.txt"), "+Other\n+Tool\n+Src\n")
        ae(("CURRENT", 1), (build.run_bodyslide(self.ctx, self.config)["status"], len(self.calls)))
        (self.target / "meshes/kreis/ksa.tri").unlink()
        again = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        ae((1, b"owner built"), (again["added_count"], rbytes(self.target / 'meshes/existing.nif')))
        self.setUp()
        res_bad = build.run_bodyslide(self.ctx, self.config, execute=True, runner=lambda a, **k: subprocess.CompletedProcess(a, 3, "boom"))
        ae(("UNVERIFIED", [self.target / "meshes"], ["existing.nif"]), (res_bad["status"], sorted(self.target.iterdir()),
            [p.name for p in (self.target / "meshes").iterdir()]))
        self.config["preset"] = "Nope"
        ae(("UNVERIFIED", []), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], self.calls))
