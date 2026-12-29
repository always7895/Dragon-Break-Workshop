import contextlib, hashlib, io, json, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops
from fixture import FakeMO2, po, put, rjson, rtxt, wjson, md, ae

quiet = lambda fn, *a, **kw: (contextlib.redirect_stdout(io.StringIO()).__enter__(), fn(*a, **kw))[-1]

def quiet_call(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **kw)

def receipt(folder, sha="a" * 64, name=None):
    md(folder)
    wjson(folder / ".modops-install.json", {"name": name or folder.name, "sha256": sha})
    put(folder / "x.esp", sha.encode())

class GoFailureKeepsInstalls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="go-keep-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.mo2, self.ini, self.profile_dir = base / "MO2", base / "ini", base / 'MO2/profiles/Main'
        for d in (self.profile_dir, self.ini, self.mo2 / "mods", self.mo2 / 'modops/states', base / "backup"):
            md(d)
        put(self.profile_dir / "modlist.txt", "+Old\n")
        put(self.ini / "Skyrim.ini", "[a]\nb=1\n")
        put(self.ini / "SkyrimPrefs.ini", "[p]\n")
        receipt(self.mo2 / 'mods/Replaced', sha="1" * 64)
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=self.ini, game=None, backup=base / "backup", profile="Main", profile_dir=self.profile_dir, _extra_snapshots=[])
        self.snap = quiet_call(modops.snapshot, self.ctx, mods=["Done", "Partial", "Replaced"])
        receipt(self.mo2 / 'mods/Done')
        receipt(self.mo2 / 'mods/Replaced', sha="2" * 64)
        (self.mo2 / 'mods/Partial').mkdir()
        put(self.mo2 / 'mods/Partial/half.dds', b"x")
        self.state = self.mo2 / 'modops/states' / f"{hashlib.sha256(b'done').hexdigest()[:20]}.json"
        put(self.state, "{}")
        put(self.profile_dir / "modlist.txt", "+Done\n+Replaced\n")
        put(self.ini / "Skyrim.ini", "[a]\nb=2\n")

    def test_keep_completed_and_print(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            modops.restore_go_failure(self.ctx, None, self.snap)
        mods = self.mo2 / "mods"
        ae((True, True, False, "2" * 64, "+Old\n", "[a]\nb=1\n"),  # a completed upgrade stays too
                         ((mods / 'Done/.modops-install.json').is_file(), self.state.is_file(), (mods / "Partial").exists(),
                          rjson(mods / 'Replaced/.modops-install.json')["sha256"],
                          rtxt(self.profile_dir / "modlist.txt"), rtxt(self.ini / "Skyrim.ini")))
        self.assertIn("[restore] kept 2 completed mod installs; next go continues from them", out.getvalue())

    def test_bad_json_NotKept(self):
        put(self.mo2 / 'mods/Done/.modops-install.json', "{bad")
        quiet_call(modops.restore_go_failure, self.ctx, None, self.snap)
        self.assertFalse((self.mo2 / 'mods/Done').exists() or self.state.exists())

    def test_standalone_restore_and_predicate_fallback(self):
        quiet_call(modops.restore, self.snap)
        mods = self.mo2 / "mods"
        ae((False, False, False, "1" * 64), ((mods / "Done").exists(), (mods / "Partial").exists(), self.state.exists(),
            rjson(mods / 'Replaced/.modops-install.json')["sha256"]))
        receipt(mods / "Done")
        put(self.profile_dir / "modlist.txt", "+Done\n")
        with po(modops, "go_failure_keep_predicate", se=AttributeError("x")):
            quiet_call(modops.restore_go_failure, self.ctx, None, self.snap)
        ae((False, "+Old\n"), ((mods / "Done").exists(), rtxt(self.profile_dir / "modlist.txt")))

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
        ae((True, False, True, True),
                         ((self.mp(row["name"]) / ".modops-install.json").is_file(), quiet_call(modops.requires_install, self.ctx, row),
                          quiet_call(modops.requires_install, self.ctx, {**row, "fileid": 55}), quiet_call(modops.requires_install, self.ctx, {**row, "reinstall": "v2"})))
