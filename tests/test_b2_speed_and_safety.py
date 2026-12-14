import inspect, os, time, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_shared

OLD_NS = (time.time_ns() - 3600 * 10**9)


class GeneratorScopeTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.exe = self.base / "PGPatcher.exe"
        self.exe.write_bytes(b"tool one")
        self.out = self.mo2 / "mods" / "PGPatcher Output"
        self.entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        (self.mo2 / "mods" / "Meshy" / "meshes").mkdir(parents=True)
        (self.mo2 / "mods" / "PluginOnly").mkdir(parents=True)
        (self.mo2 / "mods" / "PluginOnly" / "PluginOnly.esp").write_bytes(b"TES4")
        self.runs, self.payload = [], {"a.dds": b"same", "b.dds": b"one"}

    def run_generator(self, ctx, exe, args, label, done_file=None):
        self.runs.append(label)
        (self.out / "textures").mkdir(parents=True, exist_ok=True)
        for name, data in self.payload.items(): (self.out / "textures" / name).write_bytes(data)
        done_file.write_bytes(b"TES4")

    def generate(self, modlist):
        (self.ctx.profile_dir / "modlist.txt").write_text(modlist, encoding="utf-8")
        with mock.patch.object(modops, "find_pgpatcher", return_value=self.exe), mock.patch.object(modops, "run_mo2_generator", side_effect=self.run_generator), \
             mock.patch.object(modops, "body_receipt_fingerprints", return_value={}), mock.patch.object(modops, "write_profile"):
            return modops.generate(self.ctx, self.entries)

    def test_s1_plugin_only_toggle_keeps_pgpatcher_current(self):
        self.generate("+Meshy\n+PluginOnly\n")
        self.generate("+Meshy\n-PluginOnly\n")
        self.assertEqual(1, len(self.runs))
        self.generate("-Meshy\n-PluginOnly\n")  # a mod that ships meshes still invalidates
        self.assertEqual(2, len(self.runs))
        (self.out / "textures" / "a.dds").unlink()  # output digest check stays intact
        self.generate("-Meshy\n-PluginOnly\n")
        self.assertEqual(3, len(self.runs))

    def test_s1_pure_bsa_toggle_invalidates_pgpatcher(self):
        (self.mo2 / "mods" / "PureBsa").mkdir(parents=True)
        (self.mo2 / "mods" / "PureBsa" / "PureBsa.bsa").write_bytes(b"BSA")  # meshes and textures packed, no loose folders
        self.generate("+Meshy\n+PureBsa\n+PluginOnly\n")
        self.generate("+Meshy\n+PureBsa\n-PluginOnly\n")
        self.assertEqual(1, len(self.runs))
        self.generate("+Meshy\n-PureBsa\n-PluginOnly\n")
        self.assertEqual(2, len(self.runs))

    def test_s2_identical_regenerated_file_keeps_mtime(self):
        self.generate("+Meshy\n")
        for name in ("a.dds", "b.dds"): os.utime(self.out / "textures" / name, ns=(OLD_NS, OLD_NS))
        self.exe.write_bytes(b"tool two")  # forces a re-run
        self.payload["b.dds"] = b"two"
        self.generate("+Meshy\n")
        self.assertEqual(2, len(self.runs))
        self.assertEqual(OLD_NS, (self.out / "textures" / "a.dds").stat().st_mtime_ns)
        self.assertNotEqual(OLD_NS, (self.out / "textures" / "b.dds").stat().st_mtime_ns)
        self.assertFalse(self.out.with_name(self.out.name + ".modops-prev").exists())


class HashMemoTests(FakeMO2, unittest.TestCase):
    def test_s6_memo_invalidates_on_size_and_mtime(self):
        path = self.base / "f.bin"
        path.write_bytes(b"aaaa")
        os.utime(path, ns=(OLD_NS, OLD_NS))
        first = modops_shared.hash_file(path)
        with mock.patch.object(modops_shared.hashlib, "new", side_effect=AssertionError("memo miss")):
            self.assertEqual(first, modops_shared.hash_file(path))
        path.write_bytes(b"aaaaa")
        os.utime(path, ns=(OLD_NS, OLD_NS))  # same mtime, new size
        self.assertEqual(modops_shared.sha256_bytes(b"aaaaa"), modops_shared.hash_file(path))
        path.write_bytes(b"bbbbb")
        os.utime(path, ns=(OLD_NS + 10**9, OLD_NS + 10**9))  # same size, new mtime
        self.assertEqual(modops_shared.sha256_bytes(b"bbbbb"), modops_shared.hash_file(path))
        path.write_bytes(b"ccccc")  # fresh mtime: never memoised, so a same-tick rewrite cannot go stale
        self.assertEqual(modops_shared.sha256_bytes(b"ccccc"), modops_shared.hash_file(path))
        path.write_bytes(b"ddddd")
        self.assertEqual(modops_shared.sha256_bytes(b"ddddd"), modops_shared.hash_file(path))


class SettingsAndNamesTests(FakeMO2, unittest.TestCase):
    def test_c12_corrupt_local_settings_is_modops_error(self):
        path = self.base / "local-settings.json"
        for text in ("{bad", "", "[]", "null"):
            path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}):
                with self.assertRaises(modops.ModopsError): modops.Context(SimpleNamespace())

    def test_c18_reserved_device_names(self):
        for bad in ("CON", "con.7z", "CON .7z", "NUL.txt", "COM1", "COM¹", "LPT³.zip", "CONIN$", "conout$.7z", "AUX . 7z"):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): modops.simple_name(bad)
        for bad in ("Data/CONIN$", "Data/CON .txt", "COM²/a.esp"):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): modops.archive_member(bad)
        for ok in ("Console.7z", "CONFIG", "COM10", "Connie"): self.assertEqual(ok, modops.simple_name(ok))


class InvariantTests(FakeMO2, unittest.TestCase):
    def test_inv2_truncated_root_dll_is_repaired_atomically(self):
        dll, good = self.game / "d3dx9_42.dll", b"GOOD-DLL" * 64
        dll.write_bytes(good[:10])  # left by a killed copy
        def fake_extract(archive, out, seven_zip=None): (out / "d3dx9_42.dll").write_bytes(good)
        with mock.patch.dict(os.environ, {"MODOPS_ENGINE_PART2_ARCHIVE": str(self.base / "ef.7z")}), mock.patch.object(modops, "check_hash"), \
             mock.patch.object(modops, "extract", side_effect=fake_extract), mock.patch.object(modops.shutil, "copy2", side_effect=AssertionError("non-atomic copy")):
            self.assertTrue(modops.ensure_engine_part2(self.ctx))
            self.assertEqual(good, dll.read_bytes())
            self.assertFalse(modops.ensure_engine_part2(self.ctx))  # intact copy is left alone

    def test_inv2_lod_recovery_runs_after_go_snapshot(self):
        src = inspect.getsource(modops.run_go)
        self.assertLess(src.index("snap=snapshot("), src.index("recover_killed_lod("))
        self.assertLess(src.index("snap=snapshot("), src.index("load_pending_lod("))

    def test_inv4_resolve_nexus_never_downloads(self):
        import modops_nexus_api
        row = self.entry("Manual", kind="nexus", modid=200, fileid=300, archive="manual.7z")
        with mock.patch.object(modops_nexus_api, "auto_download_pending", side_effect=AssertionError("automatic Nexus download")), \
             mock.patch.object(modops, "nexus_hash_batch", return_value={}), self.assertRaisesRegex(modops.ModopsError, "manually clicked"):
            modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertNotIn("auto_download_pending", inspect.getsource(modops))


if __name__ == "__main__":
    unittest.main()
