"""F6: a failed or killed go costs no rebuild of finished stages and never ships a partial output."""
import contextlib, hashlib, io, json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_gui_run, modops_shared, modops_translate as tr
from fixture import FakeMO2
CHILD = r"""import argparse, json, os, shutil, sys
from pathlib import Path
from unittest import mock
spec = json.loads(sys.argv[1])
sys.path.insert(0, spec["tools"])
import modops, modops_gui_run
ctx = modops.Context(argparse.Namespace(**spec["args"]))
ctx.rules, ctx.verified_nexus_md5 = {}, spec.get("md5", {})
real_replace, real_extract, real_copytree, kill, current, copied = os.replace, modops.extract, shutil.copytree, spec["kill"], [None], []
def replace(src, dst):
    if (kill == "install-publish" and current[0] == spec.get("victim") and Path(src).name == "staged") or (kill == "output-publish" and Path(src).name.endswith(".modops-new")): os._exit(9)
    real_replace(src, dst)
def extract(*a, **k):
    real_extract(*a, **k)
    if kill == "install-extract" and current[0] == spec.get("victim"): os._exit(9)
copy_one = lambda s, d: os._exit(9) if copied else (copied.append(s), shutil.copy2(s, d))[-1]
generator = lambda ctx_, exe, argv, label, **k: ((out := Path(spec["partial"])).mkdir(parents=True, exist_ok=True), (out / "half.esp").write_bytes(b"partial"), os._exit(9))
with mock.patch.object(modops.os, "replace", replace), mock.patch.object(modops, "extract", extract):
    if kill.startswith("install"):
        for row in spec["entries"]:
            current[0] = row["name"]
            modops.install_one(ctx, row, Path(row["_archive"]), replace=(ctx.mo2 / "mods" / row["name"]).is_dir())
    elif kill.startswith("output"):
        with (mock.patch.object(modops_gui_run.shutil, "copytree", lambda s, d, *a, **k: real_copytree(s, d, copy_function=copy_one)) if kill == "output-copy" else mock.patch.dict({})): modops_gui_run.install_output(ctx, lambda *a, **k: None, lambda *a, **k: None, Path(spec["produced"]), spec["mod"], schema="test.v1", fingerprint="new")
    else:
        ctx.pandora = Path(spec["exe"])
        with mock.patch.object(modops, "find_pgpatcher", return_value=Path(spec["exe"])), mock.patch.object(modops, "run_mo2_generator", generator): modops.generate(ctx, spec["entries"])
os._exit(0)"""
def quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **kw)
files_of = lambda folder: {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}
def write_output(folder, files, receipt=".modops-autogen.json"):
    folder.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(data)
    if receipt: (folder / receipt).write_text(json.dumps({"files": {rel: hashlib.sha256(d).hexdigest() for rel, d in files.items()}}), encoding="utf-8")
class KilledGo(FakeMO2, unittest.TestCase):
    def kill(self, kill, **spec):
        spec.update(kill=kill, tools=str(ROOT / "tools"), args=dict(vars(self.args)))
        temp = self.mo2.parent / "child-temp"
        temp.mkdir(exist_ok=True)
        res = subprocess.run([sys.executable, "-B", "-c", CHILD, json.dumps(spec)], capture_output=True, text=True, timeout=120, env=dict(os.environ, TEMP=str(temp), TMP=str(temp)))
        self.assertEqual(9, res.returncode, res.stdout + res.stderr)
    def nexus(self, name, payload):
        row = self.entry(name, kind="nexus", modid=abs(hash(name)) % 9999 + 1, fileid=7, archive=f"{name}.zip", plugins=[f"{name}.esp"])
        arc = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(arc, "w") as z: z.writestr(f"Data/{name}.esp", b"TES4" + payload)
        row["_archive"] = str(arc)
        self.ctx.verified_nexus_md5 = {**getattr(self.ctx, "verified_nexus_md5", {}), name: modops.md5(arc)}
        return row
    plan = lambda self, rows: [r["name"] for r in rows if quiet(modops.requires_install, self.ctx, r)]
    stages = lambda self: sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name.startswith(".modops-stage-"))
    def assert_receipts_match_disk(self, rows):
        for r in rows:
            meta = json.loads((self.mo2 / "mods" / r["name"] / ".modops-install.json").read_text())
            self.assertEqual((modops.sha256(Path(r["_archive"])), True), (meta["sha256"], (self.mo2 / "mods" / r["name"] / f"{r['name']}.esp").is_file()))
    def test_killed_install_and_live_staging_recovery(self):
        with modops.staging_dir(self.mo2 / "mods", ".modops-stage-", owner=True) as stage:
            (stage / "unpacked").mkdir()
            quiet(modops.recover_interrupted_go, self.ctx)
            self.assertTrue((stage / "unpacked").is_dir())
        done, old = self.nexus("Done", b"a" * 100), self.nexus("Killed", b"old" * 50)
        quiet(modops.install_one, self.ctx, old, Path(old["_archive"]))
        old_files, old_sha, killed = files_of(self.mo2 / "mods" / "Killed"), modops.sha256(Path(old["_archive"])), self.nexus("Killed", b"new" * 50)
        self.kill("install-publish", entries=[done, killed], victim="Killed", md5=self.ctx.verified_nexus_md5)
        self.assertEqual((1, False), (len(self.stages()), (self.mo2 / "mods" / "Killed").exists()))
        actions = quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual(([], 2, old_files, old_sha, []), (self.stages(), len(actions), files_of(self.mo2 / "mods" / "Killed"), json.loads((self.mo2 / "mods" / "Killed" / ".modops-install.json").read_text())["sha256"], self.plan([done, killed])))
        self.assert_receipts_match_disk([done])
        quiet(modops.install_one, self.ctx, killed, Path(killed["_archive"]), replace=True)
        self.assertEqual([], self.plan([done, killed]))
        self.assert_receipts_match_disk([done, killed])
        fresh = self.nexus("Fresh", b"c" * 100)
        self.kill("install-extract", entries=[done, fresh], victim="Fresh", md5=self.ctx.verified_nexus_md5)
        self.assertFalse((self.mo2 / "mods" / "Fresh").exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual(([], ["Fresh"]), (self.stages(), self.plan([done, fresh])))
        self.assert_receipts_match_disk([done])
    def test_killed_output_swaps_and_live_aside(self):
        target, produced = self.mo2 / "mods" / "Gen Output", self.base / "produced"
        write_output(target, {"Gen.esp": b"old build", "meshes/a.nif": b"old mesh"})
        write_output(produced, {"Gen.esp": b"new build", "meshes/a.nif": b"new mesh"}, receipt=None)
        before = files_of(target)
        self.kill("output-publish", produced=str(produced), mod="Gen Output")
        self.assertFalse(target.exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual((before, True, ["Gen Output"]), (files_of(target), modops._generator_output_current(target), [p.name for p in (self.mo2 / "mods").iterdir()]))
        self.kill("output-copy", produced=str(produced), mod="Gen Output")
        self.assertTrue((self.mo2 / "mods" / "Gen Output.modops-new").is_dir())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual((before, ["Gen Output"]), (files_of(target), [p.name for p in (self.mo2 / "mods").iterdir()]))
        aside = target.with_name(target.name + ".modops-prev")
        target.rename(aside)
        write_output(target, {"half.esp": b"partial"}, receipt=None)
        with modops_shared.aside_owner(target):
            quiet(modops.recover_interrupted_go, self.ctx)
            self.assertTrue(aside.is_dir() and (target / "half.esp").is_file())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual((before, False), (files_of(target), aside.exists()))
    def pgpatcher(self):
        entry = self.entry("PGPatcher Output", kind="generated")
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n", encoding="utf-8")
        out, exe = self.mo2 / "mods" / "PGPatcher Output", self.base / "PGPatcher.exe"
        write_output(out, {"PGPatcher.esp": b"TES4 previous", ".modops-generate.json": b'{"generator": "PGPatcher"}'}, receipt=None)
        exe.write_bytes(b"synthetic")
        return entry, out, exe
    def test_killed_pgpatcher_and_pandora(self):
        entry, out, exe = self.pgpatcher()
        before = files_of(out)
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(out))
        self.assertTrue((out / "half.esp").is_file())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual((before, False), (files_of(out), out.with_name(out.name + ".modops-prev").exists()))
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe), mock.patch.object(modops, "write_profile"), mock.patch.object(modops, "run_mo2_generator", side_effect=lambda *a, **k: (out / "PGPatcher.esp").write_bytes(b"TES4 rebuilt")) as run:
            quiet(modops.generate, self.ctx, [entry])
            quiet(modops.generate, self.ctx, [entry])
        self.assertEqual((1, False), (run.call_count, (out / "half.esp").exists()))
        entry, out, exe = self.pgpatcher()
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(out))
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe), mock.patch.object(modops, "run_mo2_generator", side_effect=RuntimeError("stop")), self.assertRaisesRegex(RuntimeError, "stop"): quiet(modops.generate, self.ctx, [entry])
        self.assertEqual({"PGPatcher.esp", ".modops-generate.json"}, set(files_of(out)))
        p_entry, p_out, p_exe = self.entry("Pandora Engine"), self.mo2 / "mods" / "Pandora Output", self.base / "Pandora.exe"
        (self.mo2 / "mods" / p_entry["name"]).mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Pandora Engine\n", encoding="utf-8")
        write_output(p_out, {".modops-generate.json": b'{"pandora_tag": "old"}'}, receipt=None)
        p_exe.write_bytes(b"synthetic")
        self.kill("pandora", entries=[p_entry], exe=str(p_exe), partial=str(p_out))
        self.assertEqual((True, False), ((p_out / "half.esp").is_file(), (p_out / ".modops-generate.json").exists()))
class CleanFailureKeepsOutputs(unittest.TestCase):
    def test_only_new_outputs_matching_their_receipts_survive_the_failure_restore(self):
        with tempfile.TemporaryDirectory(prefix="f6-keep-") as raw:
            base = Path(raw)
            mo2, mods, pdir = base / "MO2", base / "MO2" / "mods", base / "MO2" / "profiles" / "Main"
            for d in (pdir, base / "ini", mods, mo2 / "modops" / "states", base / "b"): d.mkdir(parents=True)
            (pdir / "modlist.txt").write_text("+Rebuilt\n", encoding="utf-8")
            write_output(mods / "Rebuilt", {"R.esp": b"old"})
            write_output(mods / "Edited", {"E.esp": b"old"})
            fill, reports = mods / tr.FILL_MOD, pdir / "modops-translate"
            def write_fill(data):
                fill.mkdir(exist_ok=True)
                reports.mkdir(exist_ok=True)
                (fill / "F.esp").write_bytes(data)
                for n in modops.CHT_FILL_REPORTS: (reports / n).write_bytes(data + n.encode())
                (fill / modops.CHT_FILL_RECEIPT).write_text(json.dumps({"fingerprint": hashlib.sha256(data).hexdigest(), "outputs": {"F.esp": hashlib.sha256(data).hexdigest()}, "report_outputs": {n: modops.sha256(reports / n) for n in modops.CHT_FILL_REPORTS}}), encoding="utf-8")
            write_fill(b"old fill")
            ctx = SimpleNamespace(mo2=mo2, ini=base / "ini", game=None, backup=base / "b", profile="Main", profile_dir=pdir, _extra_snapshots=[])
            snap = quiet(modops.snapshot, ctx, mods=["Rebuilt", "Edited", "New", "Partial", tr.FILL_MOD])
            write_output(mods / "Rebuilt", {"R.esp": b"new", "meta.ini": b"[General]\n"})
            write_output(mods / "Edited", {"E.esp": b"new"})
            (mods / "Edited" / "E.esp").write_bytes(b"edited after its receipt")
            write_output(mods / "New", {"N.esp": b"new"})
            write_output(mods / "Partial", {"P.esp": b"x", "Q.esp": b"y"})
            (mods / "Partial" / "Q.esp").unlink()
            write_fill(b"new fill")
            (pdir / "modlist.txt").write_text("+Rebuilt\n+New\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out): modops.restore_go_failure(ctx, None, snap)
            self.assertEqual((b"new", b"old", b"old fill", b"old", False, "+Rebuilt\n", True), ((mods / "New" / "N.esp").read_bytes(), (mods / "Rebuilt" / "R.esp").read_bytes(), (fill / "F.esp").read_bytes(), (mods / "Edited" / "E.esp").read_bytes(), (mods / "Partial").exists(), (pdir / "modlist.txt").read_text(encoding="utf-8"), all(modops._generator_output_current(mods / n) for n in ("New", "Rebuilt", "Edited", tr.FILL_MOD))))
            self.assertIn("[restore] kept 1 generator outputs that match their receipts: New", out.getvalue())
            park = ctx.backup / modops.CHT_FILL_PARK
            self.assertEqual((b"new fill", b"new fillcht-todo.json", b"old fillcht-todo.json"), ((park / "output" / "F.esp").read_bytes(), (park / "reports" / "cht-todo.json").read_bytes(), (reports / "cht-todo.json").read_bytes()))
class ParkedFillReuse(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from test_smoke_translate import group, plugin_bytes, record, sub, z
        root = self.base / "root"
        (root / "config").mkdir(parents=True)
        (root / "config" / "cht-dictionary.json").write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False), encoding="utf-8")
        p = mock.patch.object(modops, "ROOT", root)
        p.start()
        self.addCleanup(p.stop)
        self.ctx.profile_dir.mkdir()
        for n, t in (("modlist.txt", "+B\n+A\n"), ("plugins.txt", "*A.esp\n*B.esp\n"), ("loadorder.txt", "A.esp\nB.esp\n")): (self.ctx.profile_dir / n).write_text(t, encoding="utf-8")
        self.mod = lambda name, text: ((f := self.mo2 / "mods" / name).mkdir(exist_ok=True), (f / f"{name}.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))]))])))
        self.mod("A", "Iron Sword")
        self.mod("B", "Steel Sword")
        self.output, self.park = self.mo2 / "mods" / tr.FILL_MOD, Path(self.ctx.backup) / modops.CHT_FILL_PARK
    def fail_after_rebuild(self):
        quiet(modops.generate_cht_fill, self.ctx)
        old, snap = files_of(self.output), quiet(modops.snapshot, self.ctx, mods=[tr.FILL_MOD])
        self.mod("A", "Steel Sword")
        quiet(modops.generate_cht_fill, self.ctx)
        rebuilt = files_of(self.output)
        self.assertNotEqual(old, rebuilt)
        quiet(modops.restore_go_failure, self.ctx, None, snap)
        self.assertEqual((old, True), (files_of(self.output), self.park.is_dir()))
        return rebuilt
    def test_same_vs_changed_inputs(self):
        rebuilt = self.fail_after_rebuild()
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipe:
            self.assertEqual((False, 0, rebuilt, False, True), (quiet(modops.generate_cht_fill, self.ctx)["cached"], pipe.call_count, files_of(self.output), self.park.exists(), quiet(modops.generate_cht_fill, self.ctx)["cached"]))
        self.mod("A", "Iron Sword")
        self.fail_after_rebuild()
        self.mod("B", "Iron Sword")
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipe:
            quiet(modops.generate_cht_fill, self.ctx)
            self.assertEqual((1, False), (pipe.call_count, self.park.exists()))
if __name__ == "__main__": unittest.main()
