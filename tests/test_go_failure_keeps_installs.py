"""A failed go keeps completed mod installs and rolls back everything else."""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
from fixture import FakeMO2


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def receipt(folder, sha="a" * 64, name=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".modops-install.json").write_text(
        json.dumps({"name": name or folder.name, "sha256": sha}), encoding="utf-8")
    (folder / "x.esp").write_bytes(sha.encode())


class GoFailureKeepsInstalls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="go-keep-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.mo2 = base / "MO2"
        self.ini = base / "ini"
        self.profile_dir = self.mo2 / "profiles" / "Main"
        self.profile_dir.mkdir(parents=True)
        self.ini.mkdir()
        (self.mo2 / "mods").mkdir()
        (self.mo2 / "modops" / "states").mkdir(parents=True)
        (self.profile_dir / "modlist.txt").write_text("+Old\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[a]\nb=1\n", encoding="utf-8")
        (self.ini / "SkyrimPrefs.ini").write_text("[p]\n", encoding="utf-8")
        receipt(self.mo2 / "mods" / "Replaced", sha="1" * 64)
        self.ctx = SimpleNamespace(
            mo2=self.mo2, ini=self.ini, game=None, backup=base / "backup",
            profile="Main", profile_dir=self.profile_dir, _extra_snapshots=[])
        self.ctx.backup.mkdir()
        self.snap = quiet(modops.snapshot, self.ctx, mods=["Done", "Partial", "Replaced"])
        # the failed run
        receipt(self.mo2 / "mods" / "Done")
        receipt(self.mo2 / "mods" / "Replaced", sha="2" * 64)
        (self.mo2 / "mods" / "Partial").mkdir()
        (self.mo2 / "mods" / "Partial" / "half.dds").write_bytes(b"x")
        ident = hashlib.sha256(b"done").hexdigest()[:20]
        (self.mo2 / "modops" / "states" / f"{ident}.json").write_text("{}", encoding="utf-8")
        (self.profile_dir / "modlist.txt").write_text("+Done\n+Replaced\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[a]\nb=2\n", encoding="utf-8")
        self.state = self.mo2 / "modops" / "states" / f"{ident}.json"

    def test_go_failure_keeps_completed_removes_partial(self):
        quiet(modops.restore_go_failure, self.ctx, None, self.snap)
        mods = self.mo2 / "mods"
        self.assertTrue((mods / "Done" / ".modops-install.json").is_file())
        self.assertTrue(self.state.is_file())
        self.assertFalse((mods / "Partial").exists())
        old = json.loads((mods / "Replaced" / ".modops-install.json").read_text())
        self.assertEqual("1" * 64, old["sha256"])
        self.assertEqual("+Old\n", (self.profile_dir / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual("[a]\nb=1\n", (self.ini / "Skyrim.ini").read_text(encoding="utf-8"))

    def test_prints_kept_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            modops.restore_go_failure(self.ctx, None, self.snap)
        self.assertIn("[restore] kept 1 completed new mod installs (not enabled); next go continues from them",
                      out.getvalue())

    def test_receipt_that_is_not_valid_json_is_not_kept(self):
        (self.mo2 / "mods" / "Done" / ".modops-install.json").write_text("{bad", encoding="utf-8")
        quiet(modops.restore_go_failure, self.ctx, None, self.snap)
        self.assertFalse((self.mo2 / "mods" / "Done").exists())
        self.assertFalse(self.state.exists())

    def test_standalone_restore_removes_everything(self):
        quiet(modops.restore, self.snap)
        mods = self.mo2 / "mods"
        self.assertFalse((mods / "Done").exists())
        self.assertFalse((mods / "Partial").exists())
        self.assertFalse(self.state.exists())
        old = json.loads((mods / "Replaced" / ".modops-install.json").read_text())
        self.assertEqual("1" * 64, old["sha256"])

    def test_predicate_error_falls_back_to_full_restore(self):
        with mock.patch.object(modops, "go_failure_keep_predicate", side_effect=AttributeError("x")):
            quiet(modops.restore_go_failure, self.ctx, None, self.snap)
        self.assertFalse((self.mo2 / "mods" / "Done").exists())
        self.assertEqual("+Old\n", (self.profile_dir / "modlist.txt").read_text(encoding="utf-8"))


class NextGoAfterKeep(FakeMO2, unittest.TestCase):
    def _failed_go(self):
        row = self.entry("Nexus Kept", kind="nexus", modid=32, fileid=54, archive="kept.zip")
        archive = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/Kept.esp", b"TES4" + bytes(200))
        row["plugins"] = ["Kept.esp"]
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        snap = quiet(modops.snapshot, self.ctx, mods=[row["name"]])
        self.assertTrue(quiet(modops.install_one, self.ctx, row, archive))
        quiet(modops.restore_go_failure, self.ctx, None, snap)
        return row

    def test_next_go_sees_kept_mod_as_installed(self):
        row = self._failed_go()
        self.assertTrue((self.mo2 / "mods" / row["name"] / ".modops-install.json").is_file())
        self.assertFalse(quiet(modops.requires_install, self.ctx, row))

    def test_changed_fileid_or_reinstall_token_reinstalls(self):
        row = self._failed_go()
        self.assertTrue(quiet(modops.requires_install, self.ctx, {**row, "fileid": 55}))
        self.assertTrue(quiet(modops.requires_install, self.ctx, {**row, "reinstall": "v2"}))


if __name__ == "__main__":
    unittest.main()
