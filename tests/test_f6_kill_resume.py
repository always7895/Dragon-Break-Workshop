import contextlib, hashlib, io, json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import ROOT, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, at
import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops, modops_shared, modops_translate as tr
from fixture import CHILD_LIMIT, FakeMO2, quiet
CHILD = rtxt(Path(__file__).parent / 'fixtures/kill_resume_child.py')
files_of = lambda folder: {p.relative_to(folder).as_posix(): rbytes(p) for p in sorted(folder.rglob("*")) if p.is_file()}
def write_output(folder, files, receipt=".modops-autogen.json"):
    md(folder)
    for rel, data in files.items():
        put(folder / rel, data)
    if receipt: wjson(folder / receipt, {"files": {rel: hashlib.sha256(d).hexdigest() for rel, d in files.items()}})
class KilledGo(FakeMO2, unittest.TestCase):
    def kill(self, kill, **spec):
        spec.update(kill=kill, tools=str(ROOT / "tools"), args=dict(vars(self.args)))
        temp = self.mo2.parent / "child-temp"
        md(temp)
        res = subprocess.run([sys.executable, "-B", "-c", CHILD, json.dumps(spec)], capture_output=True, text=True, timeout=CHILD_LIMIT, env=dict(os.environ, TEMP=str(temp), TMP=str(temp)))
        ae(9, res.returncode, res.stdout + res.stderr)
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
            meta = json.loads((self.mp(r["name"]) / ".modops-install.json").read_text())
            ae((modops.sha256(Path(r["_archive"])), True), (meta["sha256"], (self.mp(r["name"]) / f"{r['name']}.esp").is_file()))
    def test_killed_install_and_live_staging_recovery(self):
        with modops.staging_dir(self.mo2 / "mods", ".modops-stage-", owner=True) as stage:
            (stage / "unpacked").mkdir()
            quiet(modops.recover_interrupted_go, self.ctx)
            at((stage / "unpacked").is_dir())
        done = self.nexus("Done", b"a" * 100)
        old = self.nexus("Killed", b"old" * 50)
        quiet(modops.install_one, self.ctx, old, Path(old["_archive"]))
        old_files = files_of(self.mp('Killed'))
        old_sha = modops.sha256(Path(old["_archive"]))
        killed = self.nexus("Killed", b"new" * 50)
        self.kill("install-publish", entries=[done, killed], victim="Killed", md5=self.ctx.verified_nexus_md5)
        ae((1, False), (len(self.stages()), (self.mp('Killed')).exists()))
        actions = quiet(modops.recover_interrupted_go, self.ctx)
        ae(([], 2, old_files, old_sha, []), (self.stages(), len(actions), files_of(self.mp('Killed')),
            rjson(self.mp('Killed/.modops-install.json'))["sha256"], self.plan([done, killed])))
        self.assert_receipts_match_disk([done])
        quiet(modops.install_one, self.ctx, killed, Path(killed["_archive"]), replace=True)
        ae([], self.plan([done, killed]))
        self.assert_receipts_match_disk([done, killed])
        fresh = self.nexus("Fresh", b"c" * 100)
        self.kill("install-extract", entries=[done, fresh], victim="Fresh", md5=self.ctx.verified_nexus_md5)
        af((self.mp('Fresh')).exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        ae(([], ["Fresh"]), (self.stages(), self.plan([done, fresh])))
        self.assert_receipts_match_disk([done])
    def test_killed_output_swaps_and_live_aside(self):
        target = self.mp('Gen Output')
        produced = self.base / "produced"
        write_output(target, {"Gen.esp": b"old build", "meshes/a.nif": b"old mesh"})
        write_output(produced, {"Gen.esp": b"new build", "meshes/a.nif": b"new mesh"}, receipt=None)
        before = files_of(target)
        self.kill("output-publish", produced=str(produced), mod="Gen Output")
        af(target.exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        ae((before, True, ["Gen Output"]), (files_of(target), modops._generator_output_current(target), [p.name for p in (self.mo2 / "mods").iterdir()]))
        self.kill("output-copy", produced=str(produced), mod="Gen Output")
        at((self.mp('Gen Output.modops-new')).is_dir())
        quiet(modops.recover_interrupted_go, self.ctx)
        ae((before, ["Gen Output"]), (files_of(target), [p.name for p in (self.mo2 / "mods").iterdir()]))
        aside = target.with_name(target.name + ".modops-prev")
        target.rename(aside)
        write_output(target, {"half.esp": b"partial"}, receipt=None)
        with modops_shared.aside_owner(target):
            quiet(modops.recover_interrupted_go, self.ctx)
            at(aside.is_dir() and (target / "half.esp").is_file())
        quiet(modops.recover_interrupted_go, self.ctx)
        ae((before, False), (files_of(target), aside.exists()))
    def pgpatcher(self):
        entry = self.entry("PGPatcher Output", kind="generated")
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+PGPatcher Output\n")
        out = self.mp('PGPatcher Output')
        exe = self.base / "PGPatcher.exe"
        write_output(out, {"PGPatcher.esp": b"TES4 previous", ".modops-generate.json": b'{"generator": "PGPatcher"}'}, receipt=None)
        put(exe, b"synthetic")
        return entry, out, exe
    def test_killed_pgpatcher_and_pandora(self):
        entry, out, exe = self.pgpatcher()
        before = files_of(out)
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(out))
        at((out / "half.esp").is_file())
        quiet(modops.recover_interrupted_go, self.ctx)
        ae((before, False), (files_of(out), out.with_name(out.name + ".modops-prev").exists()))
        with po(modops, "find_pgpatcher", exe), po(modops, "write_profile"), po(modops, "run_mo2_generator", se=lambda *a,
            **k: (out / "PGPatcher.esp").write_bytes(b"TES4 rebuilt")) as run:
            quiet(modops.generate, self.ctx, [entry])
            quiet(modops.generate, self.ctx, [entry])
        ae((1, False), (run.call_count, (out / "half.esp").exists()))
        entry, out, exe = self.pgpatcher()
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(out))
        with po(modops, "find_pgpatcher", exe), po(modops, "run_mo2_generator", se=RuntimeError("stop")), self.assertRaisesRegex(RuntimeError,
            "stop"): quiet(modops.generate, self.ctx, [entry])
        ae({"PGPatcher.esp", ".modops-generate.json"}, set(files_of(out)))
        p_entry = self.entry("Pandora Engine")
        p_out = self.mp('Pandora Output')
        p_exe = self.base / "Pandora.exe"
        (self.mp(p_entry["name"])).mkdir()
        put(self.pf("modlist.txt"), "+Pandora Engine\n")
        write_output(p_out, {".modops-generate.json": b'{"pandora_tag": "old"}'}, receipt=None)
        put(p_exe, b"synthetic")
        self.kill("pandora", entries=[p_entry], exe=str(p_exe), partial=str(p_out))
        ae((True, False), ((p_out / "half.esp").is_file(), (p_out / ".modops-generate.json").exists()))
class CleanFailureKeepsOutputs(unittest.TestCase):
    def test_only_new_outputs_matching_their_receipts_survive_the_failure_restore(self):
        with tempfile.TemporaryDirectory(prefix="f6-keep-") as raw:
            base = Path(raw)
            mo2 = base / "MO2"
            mods = base / 'MO2/mods'
            pdir = base / 'MO2/profiles/Main'
            for d in (pdir, base / "ini", mods, mo2 / 'modops/states', base / "b"): md(d)
            put(pdir / "modlist.txt", "+Rebuilt\n")
            write_output(mods / "Rebuilt", {"R.esp": b"old"})
            write_output(mods / "Edited", {"E.esp": b"old"})
            fill = mods / tr.FILL_MOD
            reports = pdir / "modops-translate"
            def write_fill(data):
                md(fill)
                md(reports)
                put(fill / "F.esp", data)
                for n in modops.CHT_FILL_REPORTS: put(reports / n, data + n.encode())
                (fill / modops.CHT_FILL_RECEIPT).write_text(json.dumps({"fingerprint": hashlib.sha256(data).hexdigest(), "outputs": {"F.esp": hashlib.sha256(data).hexdigest()}, "report_outputs": {n: modops.sha256(reports / n) for n in modops.CHT_FILL_REPORTS}}), "utf-8")
            write_fill(b"old fill")
            ctx = SimpleNamespace(mo2=mo2, ini=base / "ini", game=None, backup=base / "b", profile="Main", profile_dir=pdir, _extra_snapshots=[])
            snap = quiet(modops.snapshot, ctx, mods=["Rebuilt", "Edited", "New", "Partial", tr.FILL_MOD])
            write_output(mods / "Rebuilt", {"R.esp": b"new", "meta.ini": b"[General]\n"})
            write_output(mods / "Edited", {"E.esp": b"new"})
            put(mods / 'Edited/E.esp', b"edited after its receipt")
            write_output(mods / "New", {"N.esp": b"new"})
            write_output(mods / "Partial", {"P.esp": b"x", "Q.esp": b"y"})
            (mods / 'Partial/Q.esp').unlink()
            write_fill(b"new fill")
            put(pdir / "modlist.txt", "+Rebuilt\n+New\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out): modops.restore_go_failure(ctx, None, snap)
            self.assertEqual((b"new", b"old", b"old fill", b"old", False, "+Rebuilt\n", True), ((mods / "New" / "N.esp").read_bytes(), (mods / "Rebuilt" / "R.esp").read_bytes(), (fill / "F.esp").read_bytes(), (mods / "Edited" / "E.esp").read_bytes(), (mods / "Partial").exists(), (pdir / "modlist.txt").read_text("utf-8"), all(modops._generator_output_current(mods / n) for n in ("New", "Rebuilt", "Edited", tr.FILL_MOD))))
            self.assertIn("[restore] kept 1 generator outputs that match their receipts: New", out.getvalue())
            park = ctx.backup / modops.CHT_FILL_PARK
            ae((b"new fill", b"new fillcht-todo.json", b"old fillcht-todo.json"), (rbytes(park / 'output/F.esp'),
                rbytes(park / 'reports/cht-todo.json'), rbytes(reports / "cht-todo.json")))
class ParkedFillReuse(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from _helpers import group, plugin_bytes, record, sub, z
        root = self.base / "root"
        md(root / "config")
        wjson(root / 'config/cht-dictionary.json', {"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False)
        p = pn(modops, "ROOT", root)
        p.start()
        self.addCleanup(p.stop)
        self.ctx.profile_dir.mkdir()
        for n, t in (("modlist.txt", "+B\n+A\n"), ("plugins.txt", "*A.esp\n*B.esp\n"), ("loadorder.txt", "A.esp\nB.esp\n")): put(self.pf(n), t)
        self.mod = lambda name, text: ((f := self.mp(name)).mkdir(exist_ok=True), (f / f"{name}.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP",
            0x800, [sub("FULL", z(text))]))])))
        self.mod("A", "Iron Sword")
        self.mod("B", "Steel Sword")
        self.output, self.park = self.mp(tr.FILL_MOD), Path(self.ctx.backup) / modops.CHT_FILL_PARK
    def fail_after_rebuild(self):
        quiet(modops.generate_cht_fill, self.ctx)
        old = files_of(self.output)
        snap = quiet(modops.snapshot, self.ctx, mods=[tr.FILL_MOD])
        self.mod("A", "Steel Sword")
        quiet(modops.generate_cht_fill, self.ctx)
        rebuilt = files_of(self.output)
        self.assertNotEqual(old, rebuilt)
        quiet(modops.restore_go_failure, self.ctx, None, snap)
        ae((old, True), (files_of(self.output), self.park.is_dir()))
        return rebuilt
    def test_same_vs_changed_inputs(self):
        rebuilt = self.fail_after_rebuild()
        with po(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipe:
            ae((False, 0, rebuilt, False, True), (quiet(modops.generate_cht_fill, self.ctx)["cached"], pipe.call_count, files_of(self.output),
                self.park.exists(), quiet(modops.generate_cht_fill, self.ctx)["cached"]))
        self.mod("A", "Iron Sword")
        self.fail_after_rebuild()
        self.mod("B", "Iron Sword")
        with po(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipe:
            quiet(modops.generate_cht_fill, self.ctx)
            ae((1, False), (pipe.call_count, self.park.exists()))
