"""T24 offline install gaps: install_transform, stale overwrite, MCM, textures, BodySlide."""
import json, subprocess, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_build_pipeline as build, modops_overwrite, modops_textures
CATA = "meshes/actors/character/animations/OpenAnimationReplacer/CATA/Heavy Armor/male/"
GLOBAL = "meshes/actors/character/animations/male/"
def transform_entry(**extra):
    return {"name": "Leviathan Fixture", "enabled": True, "priority": 0, "kind": "direct", "modid": 0, "fileid": None, "archive": "", "version": "2.3", "plugins": [], "install_transform": {"required": True, "method": "route", "file_mappings": [ {"source_path": "Leviathan/data/" + GLOBAL + n, "destination_path": CATA + n} for n in ("mt_idle.hkx", "mt_walkforward.hkx")]}, **extra}
class InstallTransformTests(FakeMO2, unittest.TestCase):
    def archive(self, extra=None):
        path = self.base / "leviathan.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, data in (("mt_idle.hkx", b"idle"), ("mt_walkforward.hkx", b"walk"), ("mt_unrouted.hkx", b"extra")):
                z.writestr("Leviathan/data/" + GLOBAL + name, data)
            for name, data in (extra or {}).items():
                z.writestr(name, data)
        return path
    def test_install_transform_routing_and_catalogue(self):
        row = transform_entry()
        self.assertTrue(modops.install_one(self.ctx, row, self.archive()))
        folder = self.mo2 / "mods" / row["name"]
        self.assertEqual((b"idle", b"walk", False), ((folder / (CATA + "mt_idle.hkx")).read_bytes(), (folder / (CATA + "mt_walkforward.hkx")).read_bytes(), (folder / "meshes/actors/character/animations/male").exists()))
        rec = modops.load_json(folder / ".modops-install.json")
        self.assertEqual((modops.install_transform_digest(row), 2, False), (rec["install_transform"], len(rec["transformed"]), modops.requires_install(self.ctx, row)))
        (folder / GLOBAL.rstrip("/")).mkdir(parents=True)
        (folder / (GLOBAL + "mt_idle.hkx")).write_bytes(b"idle")
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.write_json(folder / ".modops-install.json", {"name": row["name"], "kind": "direct", "version": "2.3", "excluded": []})
        with mock.patch("builtins.print") as out:
            self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertIn("install_transform not applied", str(out.call_args_list))
        self.setUp()
        bad_src = transform_entry()
        bad_src["install_transform"]["file_mappings"].append({"source_path": "Leviathan/data/" + GLOBAL + "mt_missing.hkx", "destination_path": CATA + "mt_missing.hkx"})
        self.assertRaisesRegex(modops.ModopsError, "INSTALL_TRANSFORM_SOURCE_MISSING", lambda: modops.install_one(self.ctx, bad_src, self.archive()))
        self.assertFalse((self.mo2 / "mods" / bad_src["name"]).exists())
        for dest, msg in (("../x/mt_idle.hkx", "INVALID_INSTALL_TRANSFORM"), ("SKSE/x.dll", "executable or plugin")):
            r = transform_entry()
            r["install_transform"]["file_mappings"][0]["destination_path"] = dest
            self.assertRaisesRegex(modops.ModopsError, msg, lambda: modops.install_transform_plan(r))
        opt = transform_entry()
        opt["install_transform"]["required"] = False
        self.assertEqual(([], None, False), (modops.install_transform_plan(opt), modops.install_transform_digest(opt), modops._install_transform_wrong(self.base, opt)))
        rows = [e for e in modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["entries"] if e.get("install_transform", {}).get("required")]
        self.assertEqual(9, len(rows))
        for r in rows:
            pairs = modops.install_transform_plan(r)
            self.assertTrue(pairs and all("/OpenAnimationReplacer/CATA/" in dst and src.endswith(".hkx") for src, dst in pairs), r["name"])
class OverwriteQuarantineTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.overwrite, self.entries = self.mo2 / "overwrite", [self.entry("Pandora Output", kind="generated"), self.entry("PGPatcher Output", kind="generated")]
        for e in self.entries:
            (self.mo2 / "mods" / e["name"]).mkdir(parents=True)
    def put(self, relative, data=b"x"):
        p = self.overwrite / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p
    def test_quarantine_behavior_shadow_dry_run_clash_and_fastpath(self):
        beh = "meshes/actors/character/_1stperson/Behaviors/mt_behavior.hkx"
        self.put(beh, b"old behavior")
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"[x]")
        self.put("textures/a.dds", b"stale")
        gen = self.mo2 / "mods" / "PGPatcher Output" / "textures" / "a.dds"
        gen.parent.mkdir(parents=True)
        gen.write_bytes(b"new")
        self.put("SKSE/Plugins/keep.log", b"log")
        self.assertTrue(modops_overwrite.pending(self.ctx, self.entries))
        res = modops_overwrite.quarantine(self.ctx, self.entries)
        folder = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
        self.assertEqual((["Data/SKSE/Plugins/Fix/Settings.ini"], 2, True, False, False, b"[x]", b"new", True, False, 1, False), (res["moved"], len(res["deleted"]), res["regenerate"], (folder / beh).exists(), (folder / "textures/a.dds").exists(), (folder / "Data/SKSE/Plugins/Fix/Settings.ini").read_bytes(), gen.read_bytes(), (self.overwrite / "SKSE/Plugins/keep.log").is_file(), (self.overwrite / "Data").exists(), len(json.loads((folder / modops_overwrite.RECEIPT).read_text(encoding="utf-8"))["files"]), modops_overwrite.pending(self.ctx, self.entries)))
        self.setUp()
        self.put("textures/a.dds")
        gen2 = self.mo2 / "mods" / "PGPatcher Output" / "textures" / "a.dds"
        gen2.parent.mkdir(parents=True)
        gen2.write_bytes(b"new")
        res2 = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual((["textures/a.dds"], [], False), (res2["deleted"], res2["moved"], res2["regenerate"]))
        self.setUp()
        self.put("Data/x.ini")
        self.assertEqual(([], True), (modops_overwrite.quarantine(self.ctx, self.entries, dry_run=True)["moved"], (self.overwrite / "Data/x.ini").is_file()))
        (self.overwrite / "Data/x.ini").unlink()
        self.assertEqual(([], False), (modops_overwrite.quarantine(self.ctx, self.entries)["moved"], (self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD).exists()))
        self.setUp()
        self.put("Data/SKSE/Plugins/x.ini", b"second")
        qf = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD / "Data/SKSE/Plugins"
        qf.mkdir(parents=True)
        (qf / "x.ini").write_bytes(b"first")
        modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual((b"first", b"second"), ((qf / "x.ini").read_bytes(), (qf / "x.ini.dup1").read_bytes()))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_profile(self.ctx, [])
        self.assertIn("-" + modops_overwrite.QUARANTINE_MOD, (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines())
        self.setUp()
        self.put("Data/x.ini")
        import modops_fastpath
        fp = self.base / "fast.json"
        fp.write_text(json.dumps({"schema": modops_fastpath.SCHEMA, "prelaunch_complete": True, "manifest": {"files": {"a": "b"}}}), encoding="utf-8")
        with mock.patch.object(modops_fastpath, "manifest", return_value={"files": {"a": "b"}}), mock.patch.object(modops_fastpath, "_receipt", return_value=fp):
            self.assertFalse(modops_fastpath.current(self.ctx, self.entries, requires_install=lambda *_: False))
            modops_overwrite.quarantine(self.ctx, self.entries)
            self.assertTrue(modops_fastpath.current(self.ctx, self.entries, requires_install=lambda *_: False))
class DataGapTests(unittest.TestCase):
    def test_mcm_exclusions_bodyslide_and_purple_signature(self):
        import modops_mcm
        presets = modops_mcm.json.loads((modops.ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
        modops_mcm._validate(presets)
        ok = presets["__policy__"]["defaults_ok"]
        self.assertTrue(set(ok) == {"CompassNavigationOverhaul"} and len(set(presets) - {"__policy__"}) == 18 and not (set(ok) & (set(presets) - {"__policy__"})))
        bad = json.loads(json.dumps(presets))
        bad["__policy__"]["defaults_ok"]["Precision"] = "clash"
        self.assertRaises(modops_mcm.MCMPresetError, lambda: modops_mcm._validate(bad))
        cat = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        wanted = {"Praedy's Apocrypha - SE 1.2", "JS Purses and Septims SE 2K Clean Direct", "Octo's Survey - PBR Mossy and Frozen Mountains 1.0.0", "Vanilla PBR AIO 1.33.1"}
        seen = set()
        for row in cat["entries"]:
            if row.get("exclude_files"):
                modops.normalized_exclusions(row)
                if row["name"] in wanted:
                    seen.add(row["name"])
                    self.assertEqual("nexus", row["kind"])
        self.assertEqual(wanted, seen)
        cfg = build._body_config(cat["build_pipeline"]["bodyslide"])
        self.assertEqual((True, "CBBE Curvy"), (cfg["merge_missing"], cfg["preset"]))
        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp)
            self.assertIsNone(modops_textures.pgpatcher_purple_signature(prof))
            rows = [{"severity": "PURPLE", "mod": "PGPatcher Output", "mesh": "meshes/a.nif"}, {"severity": "PURPLE", "mod": "Other", "mesh": "meshes/b.nif"}, {"severity": "DEGRADED", "mod": "PGPatcher Output", "mesh": "meshes/c.nif"}]
            rep = {"status": "COMPLETE", "rows": rows}
            (prof / "modops-textures.json").write_text(json.dumps(rep), encoding="utf-8")
            first = modops_textures.pgpatcher_purple_signature(prof)
            self.assertEqual(64, len(first))
            rows[1]["mesh"] = "meshes/z.nif"
            (prof / "modops-textures.json").write_text(json.dumps(rep), encoding="utf-8")
            self.assertEqual(first, modops_textures.pgpatcher_purple_signature(prof))
            rows[0]["mesh"] = "meshes/new.nif"
            (prof / "modops-textures.json").write_text(json.dumps(rep), encoding="utf-8")
            self.assertNotEqual(first, modops_textures.pgpatcher_purple_signature(prof))
            rep["status"] = "PARTIAL_TIME_LIMIT"
            (prof / "modops-textures.json").write_text(json.dumps(rep), encoding="utf-8")
            self.assertIsNone(modops_textures.pgpatcher_purple_signature(prof))
class BodySlideMergeTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Tool\n+Src\n", encoding="utf-8")
        self.tool = self.mo2 / "mods" / "Tool" / "CalienteTools" / "BodySlide"
        self.tool.mkdir(parents=True)
        (self.tool / "BodySlide.exe").write_bytes(b"pinned")
        (self.tool / "Config.xml").write_text("<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath><OutputDataPath></OutputDataPath><GameDataPaths><SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>", encoding="utf-8")
        src = self.mo2 / "mods" / "Src" / "CalienteTools" / "BodySlide"
        for sub in ("SliderGroups", "SliderSets", "ShapeData", "SliderPresets"):
            (src / sub).mkdir(parents=True)
        (src / "SliderSets" / "s.osp").write_bytes(b"<SliderSet/>")
        (src / "ShapeData" / "s.nif").write_bytes(b"shape")
        (src / "SliderGroups" / "g.xml").write_text('<SliderGroups><Group name="KSA Only"/></SliderGroups>', encoding="utf-8")
        (src / "SliderPresets" / "p.xml").write_text('<SliderPresets><Preset name="CBBE Curvy"/></SliderPresets>', encoding="utf-8")
        self.config = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "Tool", "source_mods": ["Src"], "preset": "CBBE Curvy", "groups": ["KSA Only"], "output_mod": "BodySlide Output", "tool_sha256": build._hash(self.tool / "BodySlide.exe"), "timeout_seconds": 30}
        self.target, self.calls = self.mo2 / "mods" / "BodySlide Output", []
        (self.target / "meshes").mkdir(parents=True)
        (self.target / "meshes" / "existing.nif").write_bytes(b"owner built")
        for pt in (mock.patch("modops_worldqa.mo2_running", return_value=False), mock.patch("modops.skyrim_running", return_value=False), mock.patch.object(modops, "snapshot", return_value=self.base / "snap")):
            pt.start()
            self.addCleanup(pt.stop)
    def runner(self, args, **kw):
        self.calls.append(args)
        out = Path(args[args.index("--targetdir") + 1])
        (out / "meshes" / "kreis").mkdir(parents=True, exist_ok=True)
        (out / "meshes" / "existing.nif").write_bytes(b"would overwrite")
        (out / "meshes" / "kreis" / "ksa.nif").write_bytes(b"new ksa mesh")
        (out / "meshes" / "kreis" / "ksa.tri").write_bytes(b"new ksa tri")
        return subprocess.CompletedProcess(args, 0, "ok")
    def test_adds_only_missing_files_and_failure_paths(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertTrue((("GENERATED", 2, b"owner built", b"new ksa mesh", {"meshes/kreis/ksa.nif", "meshes/kreis/ksa.tri"})) == ((first["status"], first["added_count"], (self.target / "meshes" / "existing.nif").read_bytes(), (self.target / "meshes/kreis/ksa.nif").read_bytes(), set(json.loads((self.target / build.BODY_ADDITIONS).read_text(encoding="utf-8"))["files"]))) and (all(flag in self.calls[0] for flag in ("--groupbuild", "--preset", "--trimorphs", "--targetdir"))) and ("CURRENT") == (build.run_bodyslide(self.ctx, self.config)["status"]))
        (self.ctx.profile_dir / "modlist.txt").write_text("+Other\n+Tool\n+Src\n", encoding="utf-8")
        self.assertEqual(("CURRENT", 1), (build.run_bodyslide(self.ctx, self.config)["status"], len(self.calls)))
        (self.target / "meshes/kreis/ksa.tri").unlink()
        again = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual((1, b"owner built"), (again["added_count"], (self.target / "meshes" / "existing.nif").read_bytes()))
        self.setUp()
        res_bad = build.run_bodyslide(self.ctx, self.config, execute=True, runner=lambda a, **k: subprocess.CompletedProcess(a, 3, "boom"))
        self.assertEqual(("UNVERIFIED", [self.target / "meshes"], ["existing.nif"]), (res_bad["status"], sorted(self.target.iterdir()), [p.name for p in (self.target / "meshes").iterdir()]))
        self.config["preset"] = "Nope"
        self.assertEqual(("UNVERIFIED", []), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], self.calls))
if __name__ == "__main__":
    unittest.main()
