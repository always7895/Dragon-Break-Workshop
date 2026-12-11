"""F3-F5 reference indexing and save preflight are entirely synthetic."""
import contextlib, io, os, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
from fixture_ess import make_sse_save
import modops_compact as compact, modops_saverefs as sr
from modops_reference_index import build_reference_index
from modops_stability import capacity
from test_smoke_archive_refs import bsa105
from test_smoke_compact import fixture

def sparse(handle):
    """Mark a new file sparse (FSCTL_SET_SPARSE) so truncate() to 129 MiB / 4 GiB writes no zeros; best effort."""
    if os.name == "nt":
        import ctypes, msvcrt
        ctypes.windll.kernel32.DeviceIoControl(ctypes.c_void_p(msvcrt.get_osfhandle(handle.fileno())), 0x000900C4, None, 0, None, 0, ctypes.byref(ctypes.c_ulong()), None)
    return handle

class ReferenceIndexSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Provider\n", encoding="utf-8")
        self.folder = self.mo2 / "mods" / "Provider"
        self.folder.mkdir(parents=True)
        for n in ("Pack.esp", "Other.esp"):
            (self.folder / n).write_bytes(fixture())

    candidates = lambda self: [{"plugin": "Pack.esp", "mod": "Provider"}, {"plugin": "Other.esp", "mod": "Provider"}]

    def test_one_index_paths_symlinks_and_archives(self):
        (self.folder / "Config.ini").write_text("plugin = Other.esp", encoding="utf-8")
        (self.folder / "Indexed.bsa").write_bytes(bsa105([("test.pex", b"GetFormFromFile Pack.esp")]))
        with mock.patch("modops_reference_index.bsa_inventory", wraps=__import__("modops_reference_index").bsa_inventory) as inv:
            idx = build_reference_index(self.ctx, self.candidates())
        self.assertEqual((1, 1, "ARCHIVE_SCRIPT_DLL_REFERENCE", "CONFIG_FORMID_REFERENCE", 2, []), (inv.call_count, idx["scanned_archives"], idx["hits"]["pack.esp"], idx["hits"]["other.esp"], idx["candidate_count"], idx["symlink_blocks"]))
        (self.folder / "Config.ini").unlink()
        (self.folder / "Indexed.bsa").unlink()

        f = self.folder / "SKSE" / "Plugins" / "Pack.esp.notes.txt"
        f.parent.mkdir(parents=True)
        f.write_text("file contents contain no target identifier", encoding="utf-8")
        idx = build_reference_index(self.ctx, self.candidates())
        self.assertEqual(("PATH_FILENAME_REFERENCE", True, "PATH_FILENAME_REFERENCE"), (idx["hits"]["pack.esp"], bool(idx["path_name_blocks"]), compact.external_blocker(self.ctx, self.folder / "Pack.esp", "Provider")))
        f.unlink()

        arc = self.folder / "Padded.bsa"
        arc.write_bytes(bsa105([("harmless.pex", b"irrelevant")], trailing=b"Pack.esp\0stale filename"))
        idx = build_reference_index(self.ctx, self.candidates())
        self.assertEqual(("ARCHIVE_FILENAME_REFERENCE", 1, []), (idx["hits"]["pack.esp"], idx["scanned_archives"], idx["archive_blocks"]))
        arc.unlink()

        for name, raw, frag in (("Broken.bsa", b"BSA\0truncated", "ArchiveUnverified"), ("Alien.ba2", b"BTDX" + bytes(30), "BA2")):
            bad = self.folder / name
            bad.write_bytes(raw)
            r = build_reference_index(self.ctx, self.candidates())
            self.assertEqual(("ARCHIVE_UNVERIFIED", [str(bad)], True), (r["hits"]["pack.esp"], [b["path"] for b in r["archive_blocks"]], frag in r["archive_blocks"][0]["reason"]))
            bad.unlink()

        path, target = self.folder / "linked.ini", self.folder / "actual.ini"
        target.write_text("no content", encoding="utf-8")
        try: path.symlink_to(target)
        except OSError: self.skipTest("Windows symlink creation disabled for this account")
        idx2 = build_reference_index(self.ctx, self.candidates())
        self.assertEqual((True, "EXTERNAL_LINK_UNVERIFIED"), (bool(idx2["symlink_blocks"]), idx2["hits"]["pack.esp"]))

    def test_capacity_json_archive_and_unreadable_blocks(self):
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n", encoding="utf-8")
        self.ctx.compact = True
        original, ba2, rpath = (self.folder / "Pack.esp").read_bytes(), self.folder / "Alien.ba2", self.ctx.profile_dir / "modops-capacity.json"
        ba2.write_bytes(b"BTDX" + bytes(30))
        res = capacity(self.ctx, fix=True)
        modops.write_json(rpath, res)
        self.assertEqual((str(ba2), "BA2 archive unsupported for Skyrim SE", original, str(ba2)), (res["archive_blocks"][0]["path"], res["archive_blocks"][0]["reason"], (self.folder / "Pack.esp").read_bytes(), modops.load_json(rpath)["archive_blocks"][0]["path"]))
        ba2.unlink()
        blocked = self.folder / "Locked.dat"
        blocked.write_bytes(b"not readable during indexing")
        orig_read = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", new=lambda p: (_ for _ in ()).throw(PermissionError("synthetic locked file")) if p == blocked else orig_read(p)):
            res2 = capacity(self.ctx, fix=True)
        modops.write_json(rpath, res2)
        self.assertEqual((str(blocked), True, str(blocked)), (res2["unreadable_blocks"][0]["path"], "PermissionError" in res2["unreadable_blocks"][0]["reason"], modops.load_json(rpath)["unreadable_blocks"][0]["path"]))

    def test_save_blockers_subfolders_symlinks_and_other_profiles(self):
        saves = self.ini / "Saves"
        saves.mkdir(parents=True)
        for p_fn, extra in ((saves / "Original.ess", ()), (saves / "Custom" / "OtherCharacter.ess", ("save_check",))):
            p_fn.parent.mkdir(parents=True, exist_ok=True)
            p_fn.write_bytes(make_sse_save(full=["Pack.esp"], light=["Other.esl"]))
            idx = build_reference_index(self.ctx, self.candidates() if not extra else self.candidates()[:1])
            self.assertEqual(((False, "SAVE_REFERENCES_PLUGIN"), "SAVE_REFERENCES_PLUGIN"), (compact.preview_one(self.ctx, "Pack.esp", provider="Provider", reference_index=idx), compact.preview_one(self.ctx, "Pack.esp", provider="Provider")[1]))
            if extra:
                self.assertEqual((True, []), ("pack.esp" in idx["saves"][0], idx["saves"][1]))
            p_fn.unlink()
        ext = saves / "External"
        ext.mkdir(parents=True)
        (ext / "save.ess").write_bytes(make_sse_save(full=["Pack.esp"]))
        real_sym = Path.is_symlink
        with mock.patch.object(Path, "is_symlink", new=lambda p: p == ext or real_sym(p)):
            plugins, unknown, _ = sr.collect_save_plugins(self.ctx)
        self.assertEqual((False, True, "SAVE_PLUGIN_LIST_UNVERIFIED"), ("pack.esp" in plugins, any(str(ext) in i and "SAVE_DIRECTORY_UNVERIFIED" in i for i in unknown), sr.save_blocker(self.ctx, "Pack.esp", inventory=(plugins, unknown, []))))
        (ext / "save.ess").unlink()
        other = self.mo2 / "profiles" / "OtherProfile" / "saves"
        other.mkdir(parents=True, exist_ok=True)
        (other / "OtherHero.ess").write_bytes(make_sse_save(full=["Pack.esp"], light=["Extra.esl"]))
        used_cur, unk_cur = sr.newest_save_plugin_sets(self.ctx)
        idx3, c_one = build_reference_index(self.ctx, self.candidates()[:1]), compact.compact_one(self.ctx, "Pack.esp", provider="Provider", allow=True)
        self.assertEqual((False, [], [], True, (False, "SAVE_REFERENCES_PLUGIN"), "SAVE_REFERENCES_PLUGIN", ("SKIPPED", "SAVE_REFERENCES_PLUGIN")),
                         ("pack.esp" in used_cur, unk_cur, idx3["saves"][1], "pack.esp" in idx3["saves"][0], compact.preview_one(self.ctx, "Pack.esp", provider="Provider", reference_index=idx3), compact.preview_one(self.ctx, "Pack.esp", provider="Provider")[1], (c_one["status"], c_one["reason"])))
        (other / "OtherHero.ess").unlink()
        unv = self.mo2 / "profiles" / "UnverifiedProfile" / "saves"
        unv.mkdir(parents=True, exist_ok=True)
        (unv / "Unreadable.ess").write_bytes(b"TESV_SAVEGAME" + bytes(30))
        idx4 = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual((True, (False, "SAVE_PLUGIN_LIST_UNVERIFIED")), (bool(idx4["saves"][1]), compact.preview_one(self.ctx, "Pack.esp", provider="Provider", reference_index=idx4)))

    def test_large_sparse_unreadable_overcap_and_progress(self):
        blob = self.folder / "LargeDebugSymbols.pdb"
        with blob.open("wb") as h:
            sparse(h).truncate((129 << 20) + 111)
            h.seek((128 << 20) + 45)
            h.write(b"\x00Pack.esp\x00")
        idx = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual(("CONFIG_FORMID_REFERENCE", []), (idx["hits"]["pack.esp"], idx["unreadable_blocks"]))
        with blob.open("r+b") as h:
            h.seek((128 << 20) + 45)
            h.write(bytes(len(b"\x00Pack.esp\x00")))
        cleared = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual((None, []), (cleared["hits"]["pack.esp"], cleared["unreadable_blocks"]))
        blob.unlink()
        unr = self.folder / "Unreadable.txt"
        unr.write_text("no reference", encoding="utf-8")
        orig_open = Path.open
        with mock.patch.object(Path, "open", new=lambda t, *a, **kw: (_ for _ in ()).throw(PermissionError("synthetic sharing violation")) if t == unr else orig_open(t, *a, **kw)):
            idx_u = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual(("CONFIG_UNREADABLE", str(unr), True), (idx_u["hits"]["pack.esp"], idx_u["unreadable_blocks"][0]["path"], "PermissionError" in idx_u["unreadable_blocks"][0]["reason"]))
        unr.unlink()
        cap = self.folder / "OverHardCap.pdb"
        with cap.open("wb") as h:
            sparse(h).truncate((4 << 30) + 1)
        idx_c = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual(("CONFIG_UNREADABLE", str(cap), True), (idx_c["hits"]["pack.esp"], idx_c["unreadable_blocks"][0]["path"], "4_GIB" in idx_c["unreadable_blocks"][0]["reason"]))
        cap.unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            idx_p = build_reference_index(self.ctx, self.candidates()[:1], progress_every=1)
        self.assertTrue("[capacity-index] scanned 1 files" in out.getvalue() and "candidates=1" in out.getvalue() and idx_p["scanned_files"] >= 2)

if __name__ == "__main__":
    unittest.main()
