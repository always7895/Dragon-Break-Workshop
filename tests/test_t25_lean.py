import datetime, json, os, time, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, pm, pn, rbytes, rjson, rtxt, wjson, md, ae, at
import modops_vfs_engine as vfs_ln, modops_vfs_engine as vfs_ow

DAY = 86400

def touch(path, data=b"x", age=0):
    md(path.parent)
    path.write_bytes(data)
    if age: os.utime(path, (time.time() - age,) * 2)
    return path

class LeanBase(FakeMO2):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.temp_dir, self.runner = self.base / "temp", self.base / "runner"
        self.temp_dir.mkdir()
        self.runner.mkdir()
        md(self.ctx.backup)
        wjson(self.base / "catalog.json", {"entries": []})
    lean = lambda self, **kwargs: vfs_ln.lean_run(self.ctx, **({"runner_dir": self.runner, "temp_dir": self.temp_dir, "entries": []} | kwargs))
    names = lambda self, folder: sorted(p.name for p in folder.iterdir())

class QaEvidenceTests(LeanBase, unittest.TestCase):
    def runs(self, count, pass_at=None):
        root = self.pf("modops-worldqa")
        for i in range(count):
            name = f"20261101-0000{i:02d}"
            touch(root / name / "shot.png")
            wjson(root / name / "modops-world.json", {"status": "PASS" if i == pass_at else "UNVERIFIED"})
        return root
    def test_qa_evidence_retention_and_worldqa_prune(self):
        root = self.runs(8, pass_at=1)
        rep = self.lean()
        ae((["20261101-000001", "20261101-000005", "20261101-000006", "20261101-000007"], 4, 8), (self.names(root),
            len([r for r in rep["removed"] if r["rule"] == "qa_evidence"]), rep["removed_files"]))
        self.setUp()
        root2 = self.runs(5)
        touch(root2 / "notes.txt")
        touch(root2 / '20261101-0000AB/a.png')
        self.lean()
        at(len(self.names(root2)) == 5 and "notes.txt" in self.names(root2) and "20261101-0000AB" in self.names(root2))
        self.setUp()
        import modops_worldqa
        root3 = self.runs(6, pass_at=0)
        modops_worldqa.prune_runs(self.ctx.profile_dir, 3)
        at("20261101-000000" in self.names(root3) and len(self.names(root3)) == 4)

class BackupTests(LeanBase, unittest.TestCase):
    make = lambda self, prefix, count: [touch(self.ctx.backup / f"{prefix}-20261101T0000{i:02d}Z-aaaa{i:02d}" / "manifest.json").parent for i in range(count)]
    def test_backup_retention_protection_and_prune_plan(self):
        snaps = self.make("snapshot", 8)
        saves = self.make("saves", 8)
        rep = self.lean()
        ae(([False] * 7 + [True], [False] * 7 + [True], 1, 1), ([p.exists() for p in snaps], [p.exists() for p in saves], rep["kept"]["snapshots"],
            rep["kept"]["save_backups"]))
        self.setUp()
        day = lambda n: (datetime.date.today() - datetime.timedelta(n)).strftime("%Y%m%d")
        whole = {"records": [{"root": "profile"}]}
        for name, doc in (("20261101", whole), ("20261102", whole), ("20261103", {"records": [{"root": "mods"}]})): touch(self.ctx.backup / f"snapshot-{name}T000000Z-aaaaaa" / "manifest.json", json.dumps(doc).encode())
        for n in range(60): touch(self.ctx.backup / f"saves-{day(n)}T000000Z-aaaaaa" / "manifest.json", b'{"files": ["a.ess"]}')
        self.lean()
        left = self.names(self.ctx.backup)
        weeks = {(datetime.date.today() - datetime.timedelta(n)).isocalendar()[:2]: n for n in range(30, -1, -1)}
        keep_days = sorted(weeks.values())[:vfs_ln.KEEP_SAVE_BACKUPS]
        ae(sorted([f"saves-{day(n)}T000000Z-aaaaaa" for n in keep_days] + ["snapshot-20261102T000000Z-aaaaaa"]), left)  # newest profile + up to 5 weekly saves
        self.setUp()
        saves = self.make("saves", 8)
        self.ctx._go_launch_budget = mock.Mock(backup=saves[0])
        self.lean()
        at(saves[0].exists() and not saves[1].exists())
        self.setUp()
        snaps = self.make("snapshot", 8)
        self.ctx._extra_snapshots = [snaps[1]]
        self.lean(protect=[snaps[0]])
        at(snaps[0].exists() and snaps[1].exists() and not snaps[2].exists())
        self.setUp()
        touch(self.ini / 'Saves/Save1.ess')
        touch(self.pf('saves/Save2.ess'))
        other = touch(self.ctx.backup / 'keep-me/a.txt')
        self.make("saves", 9)
        self.lean()
        at((self.ini / 'Saves/Save1.ess').is_file() and (self.pf('saves/Save2.ess')).is_file() and other.is_file())
        self.setUp()
        self.make("saves", 7)
        import modops
        ae(6, len(modops._prune_plan(self.ctx, [], True)[1]["backups"]))

class RunnerAndTempTests(LeanBase, unittest.TestCase):
    def test_runner_and_temp_retention(self):
        for i in range(25):
            stem = f"run-20261101-{i:06d}"
            touch(self.runner / (stem + ".log"), age=(100 - i) * 60)
            touch(self.runner / (stem + ".exit"), age=(100 - i) * 60)
        touch(self.runner / "runner.log")
        (self.runner / "retired").mkdir()
        rep = self.lean()
        left = self.names(self.runner)
        self.assertTrue((42, 20) == (len(left), rep["kept"]["runner_runs"]) and "runner.log" in left and "retired" in left and "run-20261101-000005.log" in left and "run-20261101-000000.log" not in left and "run-20261101-000004.exit" not in left)
        self.assertNotIn("runner_runs", self.lean(runner_dir=self.base / "absent")["kept"])
        self.assertIsNone(vfs_ln.default_runner(self.ctx))
        self.ctx.local_settings = {"service": {"queue": str(self.runner)}}
        ae(self.runner, vfs_ln.default_runner(self.ctx))
        old = touch(self.temp_dir / 'fresh-bootstrap-1/a.bin', age=3 * DAY)
        old_m = touch(self.temp_dir / 'modops-xyz/a.bin', age=2 * DAY)
        new = touch(self.temp_dir / 'modops-new/a.bin')
        foreign = touch(self.temp_dir / 'other-old/a.bin', age=9 * DAY)
        plain = touch(self.temp_dir / "modops-file.txt", age=9 * DAY)
        for folder in (old.parent, old_m.parent, foreign.parent): os.utime(folder, (time.time() - 3 * DAY,) * 2)
        self.lean()
        at(not old.parent.exists() and not old_m.parent.exists() and new.exists() and foreign.exists() and plain.exists())
    def test_second_copies_of_finished_outputs_go_and_everything_still_needed_stays(self):
        auto = self.mo2 / "modops/autogen"
        tool = self.ctx.tools / "dyndolod-standalone"
        local = self.base / "local"
        cache = self.mo2 / "overwrite/SKSE/Plugins/FasterFileCopy_cache"
        gone = [auto / "lod/xlodgen/textures/a.dds", auto / "easynpc/output/merged.bsa", tool / "TexGen_Output/a.dds", tool / "Edit Scripts/Export/a.txt", cache / "Removed.bsa.decomp", local / "DragonBreak/qa_coc_deps/build-old/x.obj"]
        kept = [auto / "lod/xlodgen-evidence.json", auto / "easynpc/profile.json", tool / "DynDOLODx64.exe", tool / "Edit Scripts/DynDOLOD/a.ini",
            cache / "Here.bsa.decomp", self.mp('M/Here.bsa'),
                self.mo2 / "mods/xLODGen Output/textures/a.dds", local / "DragonBreak/qa_coc_deps/build-new/x.obj", local / "DragonBreak/qa_coc_deps/vcpkg/x", self.base / "Downloads/mine.crdownload"]
        states = [self.pf(f"modops-{n}-auto.json") for n in ("lod", "easynpc")]
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
            for status in ("RUNNING", "FAILED", "CURRENT"):
                for p in (*gone, *kept): touch(p, age=20 * DAY)
                os.utime(gone[-1].parent, (time.time() - 20 * DAY,) * 2)
                for s in states: wjson(s, {"status": status})
                self.lean(dry=True)
                at(all(p.exists() for p in (*gone, *kept)), status)
                self.lean()
                ae([], [p for p in kept if not p.exists()], status)
                ae([] if status == "CURRENT" else gone[:4], [p for p in gone if p.exists()], status)  # an unfinished run is still looked at
    def test_models_tmp_is_swept_only_without_a_custom_temp_dir(self):
        local = self.base / "local"
        system = self.base / "system-temp"
        root = local / 'DragonBreak/models-tmp'
        system.mkdir()
        def fill():
            for name, age in (("agy-canary-old", 2), ("modops-prompt-old", 2), ("modops-model-new", 0), ("other-old", 9)):
                touch(root / name / "prompt.txt")
                os.utime(root / name, (time.time() - age * DAY,) * 2)
        fill()
        old = ["agy-canary-old", "modops-prompt-old"]
        kept = ["modops-model-new", "other-old"]
        rows = lambda rep, key: sorted((Path(r["path"]).name, r["rule"]) for r in rep[key])
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}), pm("tempfile.gettempdir", str(system)):
            self.lean()
            ae(sorted(old + kept), self.names(root))
            with pm("modops_vfs_engine.shutil.rmtree", se=PermissionError("locked")): rep = self.lean(temp_dir=None)
            ae([(n, "models_temp") for n in old], rows(rep, "failed"))
            real = os.listdir
            def denied(path="."):
                if Path(path) == root: raise PermissionError("denied")
                return real(path)
            with mock.patch("os.listdir", denied): rep = self.lean(temp_dir=None)
            ae([("models-tmp", "models_temp")], rows(rep, "failed"))
            rep = self.lean(temp_dir=None)
            ae((kept, [(n, "models_temp") for n in old], []), (self.names(root), rows(rep, "removed"), rep["failed"]))

class OwnershipAndFailureTests(LeanBase, unittest.TestCase):
    def test_ownership_errors_dry_run_summary_and_empty_mods(self):
        outside = touch(self.base / 'outside/run-20200101-000000.log', age=99 * DAY)
        mod_file = touch(self.mp('Real Mod/a.esp'))
        game_file = touch(self.game / 'Data/x.esp', age=99 * DAY)
        self.lean()
        at(outside.exists() and mod_file.exists() and game_file.exists())
        state = vfs_ln._Run(False)
        victim = touch(self.base / 'elsewhere/f.txt')
        ae((False, True, "OUTSIDE_OWNED_ROOT", False), (state.remove(victim, self.ctx.backup, "x"), victim.exists(), state.failed[0]["error"],
            state.remove(self.ctx.backup, self.ctx.backup, "x")))
        folder = self.ctx.backup / "snapshot-20261101T000001Z-aaaaaa"
        touch(folder / "manifest.json")
        for i in range(2, 7): touch(self.ctx.backup / f"snapshot-20261101T00000{i}Z-aaaaaa" / "m.json")
        with pm("modops_vfs_engine.shutil.rmtree", se=PermissionError("locked")): r_err = self.lean()
        ae((True, "PermissionError", 0), (folder.exists(), r_err["failed"][0]["error"], r_err["removed_files"]))
        self.setUp()
        for i in range(6): touch(self.ctx.backup / f"saves-20261101T00000{i}Z-aaaaaa" / "m.json")
        r_dry = self.lean(dry=True)
        ae((6, 5, False), (len(self.names(self.ctx.backup)), r_dry["removed_files"], (self.pf("modops-lean.json")).exists()))
        touch(self.ctx.backup / 'saves-20261101T000006Z-aaaaaa/m.json', b"y" * 10)
        with pm("builtins.print") as pr: self.lean()
        line = [c.args[0] for c in pr.call_args_list if c.args][0]
        data = rjson(self.pf("modops-lean.json"))
        at(line.startswith("[lean] 已釋放空間：") and "6 個檔案" in line and data["schema"] == vfs_ln.LEAN_SCHEMA and data["removed_files"] == 6)
        mods = self.mo2 / "mods"
        for n in ("Empty Orphan", "Catalogued Empty", "Has File", "Block_separator"): (mods / n).mkdir()
        touch(mods / 'Has File/meta.ini')
        self.lean(entries=[self.entry("Catalogued Empty")])
        ae(["Block_separator", "Catalogued Empty", "Has File"], self.names(mods))
        self.setUp()
        mods = self.mo2 / "mods"
        for n in ("Listed Empty", "Unlisted Empty"): (mods / n).mkdir()
        (self.pf("modlist.txt")).write_text("+Listed Empty\n", "utf-8")
        self.lean()
        ae(["Listed Empty"], self.names(mods))

class OverwriteDeletionTests(LeanBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.overwrite, self.entries = self.mo2 / "overwrite", [self.entry("Pandora Output", kind="generated")]
        md(self.mp('Pandora Output'))
    put = lambda self, rel, data=b"x": touch(self.overwrite / rel, data)
    def test_overwrite_quarantine_adopt_and_expiry(self):
        beh = self.put("meshes/actors/character/behaviors/a.hkx")
        r1 = vfs_ow.quarantine(self.ctx, self.entries)
        ae((False, 1, True, False), (beh.exists(), len(r1["deleted"]), r1["regenerate"], (self.mp(vfs_ow.OW_QUARANTINE_MOD)).exists()))
        locked, real_unlink = self.put("meshes/actors/character/behaviors/a.hkx", b"old"), Path.unlink
        with pn(Path, "unlink", lambda p, *a, **k: (_ for _ in ()).throw(PermissionError("locked")) if p == locked else real_unlink(p, *a, **k)):
            r2 = vfs_ow.quarantine(self.ctx, self.entries)
        ae(([], ["meshes/actors/character/behaviors/a.hkx"], b"old"), (r2["deleted"], r2["moved"],
            rbytes(self.mp(vfs_ow.OW_QUARANTINE_MOD) / "meshes/actors/character/behaviors/a.hkx")))
        self.setUp()
        owner = self.mp('Fix Mod/SKSE/Plugins/Fix')
        md(owner)
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"edited")
        r3 = vfs_ow.quarantine(self.ctx, self.entries)
        ae((["Data/SKSE/Plugins/Fix/Settings.ini"], b"edited", False), (r3["adopted"], rbytes(owner / "Settings.ini"),
            (self.mp(vfs_ow.OW_QUARANTINE_MOD)).exists()))
        self.setUp()
        for n in ("Mod A", "Mod B"): md(self.mp(n) / 'SKSE/Plugins/Fix')
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"edited")
        r4 = vfs_ow.quarantine(self.ctx, self.entries)
        ae((1, []), (len(r4["moved"]), r4["adopted"]))
        self.setUp()
        folder = self.mp(vfs_ow.OW_QUARANTINE_MOD)
        now = time.time()
        old = touch(folder / "Data/SKSE/Plugins/a.ini", b"o")
        fresh = touch(folder / "Data/SKSE/Plugins/b.ini", b"n")
        (folder / "meta.ini").write_text("[General]\n", "utf-8")
        vfs_ow._write_receipt(folder / vfs_ow.OW_RECEIPT, {
            "schema": vfs_ow.OW_SCHEMA,
            "files": [{"path": "a", "stored_as": "Data/SKSE/Plugins/a.ini", "at": now - 40 * DAY},
                      {"path": "b", "stored_as": "Data/SKSE/Plugins/b.ini", "at": now - 1 * DAY}],
        })
        r5 = self.lean()
        ae((False, True, 1), (old.exists(), fresh.exists(), r5["overwrite_quarantine"]["files"]))
        vfs_ow._write_receipt(folder / vfs_ow.OW_RECEIPT, {
            "schema": vfs_ow.OW_SCHEMA, "files": [{"path": "b", "stored_as": "Data/SKSE/Plugins/b.ini", "at": now - 99 * DAY}],
        })
        ae((True, False), (self.lean()["overwrite_quarantine"]["mod_removed"], folder.exists()))
        kept = touch(folder / "x.ini")
        vfs_ow._write_receipt(folder / vfs_ow.OW_RECEIPT, {"schema": vfs_ow.OW_SCHEMA, "files": [{"path": "x.ini", "stored_as": "x.ini"}]})
        self.lean()
        at(kept.exists() and "at" in rjson(folder / vfs_ow.OW_RECEIPT)["files"][0])

class WiringTests(LeanBase, unittest.TestCase):
    def test_orphans_and_go_update_wiring(self):
        arch = touch(self.ctx.downloads / "Old Mod-1.0.zip", b"z" * 2048)
        touch(self.mp('Unknown Mod/a.esp'))
        rep = self.lean()
        at(arch.exists() and (self.mp("Unknown Mod") / "a.esp").exists() and rep["orphans_reported"]["archives"] == [{"name": "Old Mod-1.0.zip",
            "bytes": 2048}] and "Unknown Mod" in rep["orphans_reported"]["mods"])
        text = rtxt(Path(vfs_ln.__file__).parent / "modops.py")
        go = text[text.index("def go_plan("):]
        upd = text[text.index("def run_update("):]
        at(go.index("modops_vfs_engine.lean_run(") < go.index("go_texture_tier(")
           and upd.index("modops_vfs_engine.lean_run(") < upd.index("detect_updates(ctx"))
