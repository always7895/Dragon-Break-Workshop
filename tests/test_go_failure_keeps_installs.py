"""A failed go keeps completed mod installs and rolls back everything else."""
import contextlib, hashlib, io, json, sys, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops
from fixture import FakeMO2

quiet = lambda fn, *a, **kw: (contextlib.redirect_stdout(io.StringIO()).__enter__(), fn(*a, **kw))[-1]

def quiet_call(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **kw)

def receipt(folder, sha="a" * 64, name=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".modops-install.json").write_text(json.dumps({"name": name or folder.name, "sha256": sha}), encoding="utf-8")
    (folder / "x.esp").write_bytes(sha.encode())

class GoFailureKeepsInstalls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="go-keep-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.mo2, self.ini, self.profile_dir = base / "MO2", base / "ini", base / "MO2" / "profiles" / "Main"
        for d in (self.profile_dir, self.ini, self.mo2 / "mods", self.mo2 / "modops" / "states", base / "backup"):
            d.mkdir(parents=True)
        (self.profile_dir / "modlist.txt").write_text("+Old\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[a]\nb=1\n", encoding="utf-8")
        (self.ini / "SkyrimPrefs.ini").write_text("[p]\n", encoding="utf-8")
        receipt(self.mo2 / "mods" / "Replaced", sha="1" * 64)
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=self.ini, game=None, backup=base / "backup", profile="Main", profile_dir=self.profile_dir, _extra_snapshots=[])
        self.snap = quiet_call(modops.snapshot, self.ctx, mods=["Done", "Partial", "Replaced"])
        receipt(self.mo2 / "mods" / "Done")
        receipt(self.mo2 / "mods" / "Replaced", sha="2" * 64)
        (self.mo2 / "mods" / "Partial").mkdir()
        (self.mo2 / "mods" / "Partial" / "half.dds").write_bytes(b"x")
        self.state = self.mo2 / "modops" / "states" / f"{hashlib.sha256(b'done').hexdigest()[:20]}.json"
        self.state.write_text("{}", encoding="utf-8")
        (self.profile_dir / "modlist.txt").write_text("+Done\n+Replaced\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[a]\nb=2\n", encoding="utf-8")

    def test_keep_completed_and_print(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            modops.restore_go_failure(self.ctx, None, self.snap)
        mods = self.mo2 / "mods"
        self.assertEqual((True, True, False, "2" * 64, "+Old\n", "[a]\nb=1\n"),  # a completed upgrade stays too
                         ((mods / "Done" / ".modops-install.json").is_file(), self.state.is_file(), (mods / "Partial").exists(),
                          json.loads((mods / "Replaced" / ".modops-install.json").read_text())["sha256"],
                          (self.profile_dir / "modlist.txt").read_text(encoding="utf-8"), (self.ini / "Skyrim.ini").read_text(encoding="utf-8")))
        self.assertIn("[restore] kept 2 completed mod installs; next go continues from them", out.getvalue())

    def test_bad_json_NotKept(self):
        (self.mo2 / "mods" / "Done" / ".modops-install.json").write_text("{bad", encoding="utf-8")
        quiet_call(modops.restore_go_failure, self.ctx, None, self.snap)
        self.assertFalse((self.mo2 / "mods" / "Done").exists() or self.state.exists())

    def test_standalone_restore_and_predicate_fallback(self):
        quiet_call(modops.restore, self.snap)
        mods = self.mo2 / "mods"
        self.assertEqual((False, False, False, "1" * 64), ((mods / "Done").exists(), (mods / "Partial").exists(), self.state.exists(), json.loads((mods / "Replaced" / ".modops-install.json").read_text())["sha256"]))
        receipt(mods / "Done")
        (self.profile_dir / "modlist.txt").write_text("+Done\n", encoding="utf-8")
        with mock.patch.object(modops, "go_failure_keep_predicate", side_effect=AttributeError("x")):
            quiet_call(modops.restore_go_failure, self.ctx, None, self.snap)
        self.assertEqual((False, "+Old\n"), ((mods / "Done").exists(), (self.profile_dir / "modlist.txt").read_text(encoding="utf-8")))

class NextGoAfterKeep(FakeMO2, unittest.TestCase):
    def test_next_go_sees_kept_and_reinstalls_on_change(self):
        row = self.entry("Nexus Kept", kind="nexus", modid=32, fileid=54, archive="kept.zip", plugins=["Kept.esp"])
        arc = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(arc, "w") as z:
            z.writestr("Data/Kept.esp", b"TES4" + bytes(200))
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(arc)}
        snap = quiet_call(modops.snapshot, self.ctx, mods=[row["name"]])
        self.assertTrue(quiet_call(modops.install_one, self.ctx, row, arc))
        quiet_call(modops.restore_go_failure, self.ctx, None, snap)
        self.assertEqual((True, False, True, True),
                         ((self.mo2 / "mods" / row["name"] / ".modops-install.json").is_file(), quiet_call(modops.requires_install, self.ctx, row),
                          quiet_call(modops.requires_install, self.ctx, {**row, "fileid": 55}), quiet_call(modops.requires_install, self.ctx, {**row, "reinstall": "v2"})))
