"""F6: a failed or killed go costs no rebuild of finished stages and never ships a partial output.

A kill is simulated by a child process that ends with os._exit() at the chosen point, so no
finally block, rollback or cleanup of the real code runs, exactly as after a killed go.
"""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
import modops_gui_run
import modops_shared
import modops_translate as tr
from fixture import FakeMO2

CHILD = r"""
import argparse, json, os, shutil, sys
from pathlib import Path
from unittest import mock
spec = json.loads(sys.argv[1])
sys.path.insert(0, spec["tools"])
import modops, modops_gui_run
ctx = modops.Context(argparse.Namespace(**spec["args"]))
ctx.rules = {}
ctx.verified_nexus_md5 = spec.get("md5", {})
real_replace = os.replace
kill = spec["kill"]
current = [None]  # the catalogue row being installed; only spec["victim"] is killed

def replace(src, dst):
    if (kill == "install-publish" and current[0] == spec.get("victim")
            and Path(src).name == "staged"):
        os._exit(9)  # the old folder is already parked inside the staging directory
    if kill == "output-publish" and Path(src).name.endswith(".modops-new"):
        os._exit(9)  # the old output is already parked as .modops-old
    real_replace(src, dst)

real_extract = modops.extract
def extract(*a, **k):
    real_extract(*a, **k)
    if kill == "install-extract" and current[0] == spec.get("victim"):
        os._exit(9)

real_copytree = shutil.copytree
copied = []
def copy_one(s, d):
    if copied:
        os._exit(9)  # one file copied into <name>.modops-new
    copied.append(s)
    return shutil.copy2(s, d)

def copytree(src, dst, *a, **k):
    return real_copytree(src, dst, copy_function=copy_one)

def generator(ctx_, exe, argv, label, **k):
    out = Path(spec["partial"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "half.esp").write_bytes(b"partial")
    os._exit(9)

with mock.patch.object(modops.os, "replace", replace), \
     mock.patch.object(modops, "extract", extract):
    if kill.startswith("install"):
        for row in spec["entries"]:
            current[0] = row["name"]
            modops.install_one(ctx, row, Path(row["_archive"]),
                               replace=(ctx.mo2 / "mods" / row["name"]).is_dir())
    elif kill.startswith("output"):
        patch = (mock.patch.object(modops_gui_run.shutil, "copytree", copytree)
                 if kill == "output-copy" else mock.patch.dict({}))
        with patch:
            modops_gui_run.install_output(ctx, lambda *a, **k: None, lambda *a, **k: None,
                                          Path(spec["produced"]), spec["mod"],
                                          schema="test.v1", fingerprint="new")
    else:
        ctx.pandora = Path(spec["exe"])
        with mock.patch.object(modops, "find_pgpatcher", return_value=Path(spec["exe"])), \
             mock.patch.object(modops, "run_mo2_generator", generator):
            modops.generate(ctx, spec["entries"])
os._exit(0)
"""


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def files_of(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def write_output(folder, files, receipt=".modops-autogen.json", extra=None):
    folder.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(data)
    hashes = {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}
    (folder / receipt).write_text(json.dumps({"files": hashes, **(extra or {})}), encoding="utf-8")


class KilledGo(FakeMO2, unittest.TestCase):
    def kill(self, kill, **spec):
        args = {k: v for k, v in vars(self.args).items()}
        spec.update(kill=kill, tools=str(ROOT / "tools"), args=args)
        temp = self.mo2.parent / "child-temp"
        temp.mkdir(exist_ok=True)
        env = dict(os.environ, TEMP=str(temp), TMP=str(temp))
        result = subprocess.run([sys.executable, "-B", "-c", CHILD, json.dumps(spec)],
                                capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(9, result.returncode, result.stdout + result.stderr)

    def nexus(self, name, payload):
        row = self.entry(name, kind="nexus", modid=abs(hash(name)) % 9999 + 1, fileid=7,
                         archive=f"{name}.zip")
        archive = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr(f"Data/{name}.esp", b"TES4" + payload)
        row["plugins"] = [f"{name}.esp"]
        row["_archive"] = str(archive)
        self.ctx.verified_nexus_md5 = {**getattr(self.ctx, "verified_nexus_md5", {}),
                                       name: modops.md5(archive)}
        return row

    def plan(self, rows):
        return [r["name"] for r in rows if quiet(modops.requires_install, self.ctx, r)]

    def stages(self):
        return sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name.startswith(".modops-stage-"))

    def assert_receipts_match_disk(self, rows):
        for row in rows:
            meta = json.loads((self.mo2 / "mods" / row["name"] / ".modops-install.json").read_text())
            self.assertEqual(modops.sha256(Path(row["_archive"])), meta["sha256"])
            self.assertTrue((self.mo2 / "mods" / row["name"] / f"{row['name']}.esp").is_file())

    def test_kill_while_publishing_an_install_puts_the_old_install_back(self):
        done = self.nexus("Done", b"a" * 100)
        old = self.nexus("Killed", b"old" * 50)
        quiet(modops.install_one, self.ctx, old, Path(old["_archive"]))
        old_files = files_of(self.mo2 / "mods" / "Killed")
        old_sha = modops.sha256(Path(old["_archive"]))
        killed = self.nexus("Killed", b"new" * 50)
        self.kill("install-publish", entries=[done, killed], victim="Killed",
                  md5=self.ctx.verified_nexus_md5)
        self.assertEqual(1, len(self.stages()))  # the killed run left its staging behind
        self.assertFalse((self.mo2 / "mods" / "Killed").exists())  # no half folder
        actions = quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual([], self.stages())
        self.assertEqual(2, len(actions))
        # the old install is back whole, so the profile never enables a missing mod; the update
        # that was killed is the only install the next go redoes
        self.assertEqual(old_files, files_of(self.mo2 / "mods" / "Killed"))
        meta = json.loads((self.mo2 / "mods" / "Killed" / ".modops-install.json").read_text())
        self.assertEqual(old_sha, meta["sha256"])
        self.assertEqual([], self.plan([done, killed]))  # both folders are whole installs
        self.assert_receipts_match_disk([done])
        quiet(modops.install_one, self.ctx, killed, Path(killed["_archive"]), replace=True)
        self.assertEqual([], self.plan([done, killed]))
        self.assert_receipts_match_disk([done, killed])

    def test_kill_while_extracting_a_new_install(self):
        done, killed = self.nexus("Done", b"a" * 100), self.nexus("Fresh", b"c" * 100)
        self.kill("install-extract", entries=[done, killed], victim="Fresh",
                  md5=self.ctx.verified_nexus_md5)
        self.assertFalse((self.mo2 / "mods" / "Fresh").exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual([], self.stages())
        self.assertEqual(["Fresh"], self.plan([done, killed]))
        self.assert_receipts_match_disk([done])

    def test_staging_of_a_live_process_is_kept(self):
        with modops.staging_dir(self.mo2 / "mods", ".modops-stage-", owner=True) as stage:
            (stage / "unpacked").mkdir()
            quiet(modops.recover_interrupted_go, self.ctx)
            self.assertTrue((stage / "unpacked").is_dir())

    def generator_output(self):
        target = self.mo2 / "mods" / "Gen Output"
        write_output(target, {"Gen.esp": b"old build", "meshes/a.nif": b"old mesh"})
        produced = self.base / "produced"
        for rel, data in {"Gen.esp": b"new build", "meshes/a.nif": b"new mesh"}.items():
            (produced / rel).parent.mkdir(parents=True, exist_ok=True)
            (produced / rel).write_bytes(data)
        return target, produced, files_of(target)

    def test_kill_between_output_swaps_restores_the_previous_output(self):
        target, produced, before = self.generator_output()
        self.kill("output-publish", produced=str(produced), mod="Gen Output")
        self.assertFalse(target.exists())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual(before, files_of(target))
        self.assertTrue(modops._generator_output_current(target))
        self.assertEqual(["Gen Output"], [p.name for p in (self.mo2 / "mods").iterdir()])

    def test_kill_while_copying_an_output_drops_the_partial_copy(self):
        target, produced, before = self.generator_output()
        self.kill("output-copy", produced=str(produced), mod="Gen Output")
        self.assertTrue((self.mo2 / "mods" / "Gen Output.modops-new").is_dir())
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual(before, files_of(target))
        self.assertEqual(["Gen Output"], [p.name for p in (self.mo2 / "mods").iterdir()])

    def test_asides_of_a_live_replacement_are_left_alone(self):
        target, produced, before = self.generator_output()
        aside = target.with_name(target.name + ".modops-prev")
        target.rename(aside)
        (target / "half.esp").parent.mkdir()
        (target / "half.esp").write_bytes(b"partial")
        with modops_shared.aside_owner(target):  # another process is mid-replacement
            quiet(modops.recover_interrupted_go, self.ctx)
            self.assertTrue(aside.is_dir())
            self.assertTrue((target / "half.esp").is_file())
        quiet(modops.recover_interrupted_go, self.ctx)  # its owner finished or died
        self.assertEqual(before, files_of(target))
        self.assertFalse(aside.exists())

    def pgpatcher(self):
        entry = self.entry("PGPatcher Output", kind="generated")
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n", encoding="utf-8")
        output = self.mo2 / "mods" / "PGPatcher Output"
        output.mkdir()
        (output / "PGPatcher.esp").write_bytes(b"TES4 previous")
        # A receipt from an older run: not current, so the next generate reruns PGPatcher.
        (output / ".modops-generate.json").write_text('{"generator": "PGPatcher"}', encoding="utf-8")
        exe = self.base / "PGPatcher.exe"
        exe.write_bytes(b"synthetic")
        return entry, output, exe

    def test_kill_during_pgpatcher_never_leaves_its_partial_output(self):
        entry, output, exe = self.pgpatcher()
        before = files_of(output)
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(output))
        self.assertTrue((output / "half.esp").is_file())  # the killed run's partial output
        quiet(modops.recover_interrupted_go, self.ctx)
        self.assertEqual(before, files_of(output))
        self.assertFalse(output.with_name(output.name + ".modops-prev").exists())

        def finish(*a, **k):
            (output / "PGPatcher.esp").write_bytes(b"TES4 rebuilt")
        # write_profile is held still: its rewrite of modlist.txt is an input of its own.
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe), \
             mock.patch.object(modops, "write_profile"), \
             mock.patch.object(modops, "run_mo2_generator", side_effect=finish) as run:
            quiet(modops.generate, self.ctx, [entry])
            self.assertEqual(1, run.call_count)
            quiet(modops.generate, self.ctx, [entry])
            self.assertEqual(1, run.call_count)  # completed: not redone
        self.assertFalse((output / "half.esp").exists())

    def test_pgpatcher_block_recovers_without_a_go_start(self):
        entry, output, exe = self.pgpatcher()
        self.kill("pgpatcher", entries=[entry], exe=str(exe), partial=str(output))
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe), \
             mock.patch.object(modops, "run_mo2_generator", side_effect=RuntimeError("stop")):
            with self.assertRaisesRegex(RuntimeError, "stop"):
                quiet(modops.generate, self.ctx, [entry])
        self.assertEqual({"PGPatcher.esp", ".modops-generate.json"}, set(files_of(output)))

    def test_kill_during_pandora_leaves_no_current_receipt(self):
        entry = self.entry("Pandora Engine")
        (self.mo2 / "mods" / entry["name"]).mkdir()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Pandora Engine\n", encoding="utf-8")
        output = self.mo2 / "mods" / "Pandora Output"
        output.mkdir()
        (output / ".modops-generate.json").write_text('{"pandora_tag": "old"}', encoding="utf-8")
        exe = self.base / "Pandora.exe"
        exe.write_bytes(b"synthetic")
        self.kill("pandora", entries=[entry], exe=str(exe), partial=str(output))
        self.assertTrue((output / "half.esp").is_file())
        self.assertFalse((output / ".modops-generate.json").exists())


class CleanFailureKeepsOutputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="f6-keep-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.mo2 = base / "MO2"
        self.mods = self.mo2 / "mods"
        self.profile_dir = self.mo2 / "profiles" / "Main"
        self.profile_dir.mkdir(parents=True)
        (base / "ini").mkdir()
        self.mods.mkdir()
        (self.mo2 / "modops" / "states").mkdir(parents=True)
        (self.profile_dir / "modlist.txt").write_text("+Rebuilt\n", encoding="utf-8")
        write_output(self.mods / "Rebuilt", {"R.esp": b"old"})
        write_output(self.mods / "Edited", {"E.esp": b"old"})
        fill = self.mods / tr.FILL_MOD
        self.write_fill(fill, b"old fill")
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=base / "ini", game=None, backup=base / "b",
                                   profile="Main", profile_dir=self.profile_dir,
                                   _extra_snapshots=[])
        self.ctx.backup.mkdir()
        self.snap = quiet(modops.snapshot, self.ctx,
                          mods=["Rebuilt", "Edited", "New", "Partial", tr.FILL_MOD])
        # the failed run
        write_output(self.mods / "Rebuilt", {"R.esp": b"new", "meta.ini": b"[General]\n"})
        write_output(self.mods / "Edited", {"E.esp": b"new"})
        (self.mods / "Edited" / "E.esp").write_bytes(b"edited after its receipt")
        write_output(self.mods / "New", {"N.esp": b"new"})
        write_output(self.mods / "Partial", {"P.esp": b"x", "Q.esp": b"y"})
        (self.mods / "Partial" / "Q.esp").unlink()
        self.write_fill(fill, b"new fill")
        (self.profile_dir / "modlist.txt").write_text("+Rebuilt\n+New\n", encoding="utf-8")

    def write_fill(self, fill, data):
        """A fill and its profile reports, as generate_cht_fill publishes them."""
        fill.mkdir(exist_ok=True)
        (fill / "F.esp").write_bytes(data)
        reports = self.profile_dir / "modops-translate"
        reports.mkdir(exist_ok=True)
        for name in modops.CHT_FILL_REPORTS:
            (reports / name).write_bytes(data + name.encode())
        (fill / modops.CHT_FILL_RECEIPT).write_text(json.dumps(
            {"fingerprint": hashlib.sha256(data).hexdigest(),
             "outputs": {"F.esp": hashlib.sha256(data).hexdigest()},
             "report_outputs": {n: modops.sha256(reports / n) for n in modops.CHT_FILL_REPORTS}}),
            encoding="utf-8")

    def test_only_new_outputs_matching_their_receipts_survive_the_failure_restore(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            modops.restore_go_failure(self.ctx, None, self.snap)
        self.assertEqual(b"new", (self.mods / "New" / "N.esp").read_bytes())
        self.assertTrue(modops._generator_output_current(self.mods / "New"))
        # rebuilt against the inputs the restore takes back: restored, like an edited file
        self.assertEqual(b"old", (self.mods / "Rebuilt" / "R.esp").read_bytes())
        self.assertEqual(b"old fill", (self.mods / tr.FILL_MOD / "F.esp").read_bytes())
        self.assertEqual(b"old", (self.mods / "Edited" / "E.esp").read_bytes())
        for name in ("Rebuilt", "Edited", tr.FILL_MOD):
            self.assertTrue(modops._generator_output_current(self.mods / name), name)
        self.assertFalse((self.mods / "Partial").exists())
        self.assertEqual("+Rebuilt\n", (self.profile_dir / "modlist.txt").read_text(encoding="utf-8"))
        self.assertIn("[restore] kept 1 generator outputs that match their receipts: New",
                      out.getvalue())
        # the rebuilt fill and its reports are parked for reuse
        park = self.ctx.backup / modops.CHT_FILL_PARK
        self.assertEqual(b"new fill", (park / "output" / "F.esp").read_bytes())
        self.assertEqual(b"new fillcht-todo.json", (park / "reports" / "cht-todo.json").read_bytes())
        self.assertEqual(b"old fillcht-todo.json",
                         (self.profile_dir / "modops-translate" / "cht-todo.json").read_bytes())


class ParkedFillReuse(FakeMO2, unittest.TestCase):
    """The next go republishes a parked fill built from the same inputs instead of rebuilding."""

    def setUp(self):
        super().setUp()
        from test_smoke_translate import group, plugin_bytes, record, sub, z
        root = self.base / "root"
        (root / "config").mkdir(parents=True)
        (root / "config" / "cht-dictionary.json").write_text(json.dumps(
            {"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False),
            encoding="utf-8")
        patch = mock.patch.object(modops, "ROOT", root)
        patch.start()
        self.addCleanup(patch.stop)
        self.ctx.profile_dir.mkdir()
        for name, text in (("modlist.txt", "+B\n+A\n"), ("plugins.txt", "*A.esp\n*B.esp\n"),
                           ("loadorder.txt", "A.esp\nB.esp\n")):
            (self.ctx.profile_dir / name).write_text(text, encoding="utf-8")

        def mod(name, text):
            folder = self.mo2 / "mods" / name
            folder.mkdir(exist_ok=True)
            item = record("WEAP", 0x800, [sub("FULL", z(text))])
            (folder / f"{name}.esp").write_bytes(plugin_bytes([group("WEAP", item)]))
        self.mod = mod
        mod("A", "Iron Sword")
        mod("B", "Steel Sword")
        self.output = self.mo2 / "mods" / tr.FILL_MOD
        self.park = Path(self.ctx.backup) / modops.CHT_FILL_PARK

    def fail_after_rebuild(self):
        quiet(modops.generate_cht_fill, self.ctx)
        old = files_of(self.output)
        snap = quiet(modops.snapshot, self.ctx, mods=[tr.FILL_MOD])
        self.mod("A", "Steel Sword")  # the failed go updated A, then rebuilt the fill
        quiet(modops.generate_cht_fill, self.ctx)
        rebuilt = files_of(self.output)
        self.assertNotEqual(old, rebuilt)
        quiet(modops.restore_go_failure, self.ctx, None, snap)
        self.assertEqual(old, files_of(self.output))
        self.assertTrue(self.park.is_dir())
        return rebuilt

    def test_same_inputs_reuse_the_parked_fill(self):
        rebuilt = self.fail_after_rebuild()
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline:
            self.assertFalse(quiet(modops.generate_cht_fill, self.ctx)["cached"])
            self.assertEqual(0, pipeline.call_count)
            self.assertEqual(rebuilt, files_of(self.output))
            self.assertFalse(self.park.exists())
            self.assertTrue(quiet(modops.generate_cht_fill, self.ctx)["cached"])

    def test_changed_inputs_rebuild_and_drop_the_park(self):
        self.fail_after_rebuild()
        self.mod("B", "Iron Sword")  # inputs neither the old nor the parked fill was built from
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline:
            quiet(modops.generate_cht_fill, self.ctx)
            self.assertEqual(1, pipeline.call_count)
        self.assertFalse(self.park.exists())


if __name__ == "__main__":
    unittest.main()
