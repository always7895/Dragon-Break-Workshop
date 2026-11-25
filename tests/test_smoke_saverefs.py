"""SSE v12 compressed .ess reader regression tests. No owner file writes."""
import os
import struct
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

import fixture  # adds the repository tools/ path used by all smoke tests
from fixture_ess import make_sse_save
from modops_saverefs import (parse_ess_plugins, save_details,
                             save_blocker, collect_save_plugins,
                             newest_save_plugin_sets)


class SaveRefsSmoke(unittest.TestCase):
    def test_real_layout_lz4_full_and_light(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "synthetic.ess"
            path.write_bytes(make_sse_save(
                full=["Skyrim.esm", "Test Full.esp"],
                light=["(sgc) Stagger On Hit.esl", "Expansion.esl"]))
            info = save_details(path)
            self.assertTrue(info["verified"])
            self.assertEqual(2, len(info["full"]))
            self.assertEqual(2, len(info["light"]))
            self.assertEqual(12, info["version"])
            self.assertEqual(78, info["form_version"])
            self.assertEqual(2, info["compression"])
            names, verified = parse_ess_plugins(path)
            self.assertTrue(verified)
            self.assertEqual(4, len(names))
            self.assertIn("(sgc) Stagger On Hit.esl", names)

    def test_zlib_type_one(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "zlib.ess"
            path.write_bytes(make_sse_save(
                full=["Full.esp"], light=["Light.esl"], compression=1))
            result = save_details(path)
            self.assertTrue(result["verified"])
            self.assertEqual(1, len(result["light"]))

    def test_malformed_unknown_truncated_and_bad_plugin_size_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            good = make_sse_save(full=["Target.esp"], light=["L.esl"])
            variants = [
                good[:-8],
                good[:22],
                make_sse_save(full=["Target.esp"], bad_plugin_size=True),
                make_sse_save(full=["Target.esp"], compression=3),
                make_sse_save(full=["Target.esp"], version=13),
            ]
            for i, raw in enumerate(variants):
                with self.subTest(i=i):
                    file = folder / f"corrupt-{i}.ess"
                    file.write_bytes(raw)
                    self.assertFalse(save_details(file)["verified"])
                    self.assertEqual(([], False), parse_ess_plugins(file))

    def test_all_saves_both_roots_even_older_and_unknown_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ini = root / "ini"
            profile = root / "profile"
            for save_root in (ini / "Saves", profile / "saves"):
                save_root.mkdir(parents=True)
            ctx = SimpleNamespace(ini=ini, profile_dir=profile)
            (ini / "Saves" / "old.ess").write_bytes(
                make_sse_save(light=["FromOld.esl"]))
            (ini / "Saves" / "new.ess").write_bytes(
                make_sse_save(full=["FromNew.esp"]))
            (profile / "saves" / "other.ess").write_bytes(
                make_sse_save(light=["SecondRoot.esl"]))
            used, unknown, reports = collect_save_plugins(ctx)
            self.assertEqual([], unknown)
            self.assertEqual(3, len(reports))
            self.assertIn("fromold.esl", used)
            self.assertIn("secondroot.esl", used)
            self.assertEqual("SAVE_REFERENCES_PLUGIN",
                             save_blocker(ctx, "FromOld.esl"))
            self.assertIsNone(save_blocker(ctx, "NotPresent.esp"))
            self.assertEqual((used, unknown), newest_save_plugin_sets(ctx))
            (profile / "saves" / "bad.ess").write_bytes(b"TESV_SAVEGAME")
            self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                             save_blocker(ctx, "NotPresent.esp",
                                          owner_override=True))
            self.assertTrue(newest_save_plugin_sets(ctx)[1])

    def test_first_real_save_consistent_when_present(self):
        directory = Path.home() / "Documents" / "My Games" / "Skyrim Special Edition" / "Saves"
        files = sorted(directory.glob("*.ess")) if directory.is_dir() else []
        if not files:
            self.skipTest("no locally available real SSE save")
        result = save_details(files[0])
        self.assertTrue(result["verified"], "real save format must validate")
        self.assertLessEqual(len(result["full"]), 255)
        self.assertLessEqual(len(result["light"]), 4096)
        # Do not print or report any owner plugin names.


    def test_persistent_profile_cache_hit_avoids_decompression(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ctx = SimpleNamespace(ini=folder/"ini", profile_dir=folder/"profile")
            root = ctx.ini/"Saves"
            root.mkdir(parents=True)
            save = root/"Test.ess"
            save.write_bytes(make_sse_save(
                full=["Skyrim.esm"], light=["Feature.esl"]))
            first = sr.collect_save_plugins(ctx)
            self.assertIn("feature.esl", first[0])
            cache = ctx.profile_dir/"modops-save-cache.json"
            self.assertTrue(cache.is_file())
            with mock.patch.object(sr, "save_details",
                                   side_effect=AssertionError("must be cache hit")):
                second = sr.collect_save_plugins(ctx)
            self.assertEqual(first[0], second[0])
            data = __import__("json").loads(cache.read_text(encoding="utf-8"))
            self.assertEqual(1, len(data["entries"]))
            self.assertTrue(all(e["verified"] for e in data["entries"].values()))

    def test_stale_size_or_mtime_reparses_once(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ctx = SimpleNamespace(ini=folder/"ini", profile_dir=folder/"profile")
            save = ctx.ini/"Saves"/"Test.ess"
            save.parent.mkdir(parents=True)
            save.write_bytes(make_sse_save(full=["Skyrim.esm"]))
            sr.collect_save_plugins(ctx)
            save.write_bytes(make_sse_save(full=["Skyrim.esm", "New.esp"]))
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as read:
                result = sr.collect_save_plugins(ctx)
            read.assert_called_once()
            self.assertIn("new.esp", result[0])
            st = save.stat()
            os.utime(save, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as read:
                sr.collect_save_plugins(ctx)
            read.assert_called_once()

    def test_corrupt_cache_and_invalid_entry_reparse_fail_closed(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ctx = SimpleNamespace(ini=folder/"ini", profile_dir=folder/"profile")
            save = ctx.ini/"Saves"/"Test.ess"
            save.parent.mkdir(parents=True)
            save.write_bytes(make_sse_save(full=["Skyrim.esm"]))
            sr.collect_save_plugins(ctx)
            cache = ctx.profile_dir/"modops-save-cache.json"
            cache.write_text("{bad json", encoding="utf-8")
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as read:
                result = sr.collect_save_plugins(ctx)
            read.assert_called_once()
            self.assertEqual([], result[1])
            data = __import__("json").loads(cache.read_text(encoding="utf-8"))
            entry = next(iter(data["entries"].values()))
            entry["full"] = ["Poisoned.esp"]  # digest no longer matches
            cache.write_text(__import__("json").dumps(data), encoding="utf-8")
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as read:
                result = sr.collect_save_plugins(ctx)
            read.assert_called_once()
            self.assertNotIn("poisoned.esp", result[0])
            # Unverifiable changed original is never covered by old cached lists.
            save.write_bytes(b"TESV_SAVEGAME corrupt")
            result = sr.collect_save_plugins(ctx)
            self.assertTrue(result[1])
            self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                             sr.save_blocker(ctx, "NotPresent.esp", owner_override=True))


    def test_c3_ctime_mismatch_reparses_verified_cache(self):
        import json
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ctx = SimpleNamespace(ini=folder / "ini",
                                  profile_dir=folder / "profile")
            save = ctx.ini / "Saves" / "Test.ess"
            save.parent.mkdir(parents=True)
            save.write_bytes(make_sse_save(full=["Skyrim.esm", "Tracked.esp"]))
            original = sr.collect_save_plugins(ctx)
            cache = ctx.profile_dir / "modops-save-cache.json"
            data = json.loads(cache.read_text(encoding="utf-8"))
            entry = next(iter(data["entries"].values()))
            self.assertEqual(save.stat().st_ctime_ns, entry["ctime_ns"])
            entry["ctime_ns"] -= 1
            cache.write_text(json.dumps(data), encoding="utf-8")
            with mock.patch.object(sr, "save_details",
                                   wraps=sr.save_details) as reparsed:
                current = sr.collect_save_plugins(ctx)
            reparsed.assert_called_once()
            self.assertEqual(original[0], current[0])
            repaired = json.loads(cache.read_text(encoding="utf-8"))
            self.assertEqual(save.stat().st_ctime_ns,
                             next(iter(repaired["entries"].values()))["ctime_ns"])

    def test_c3_unchanged_profile_cache_never_rewrites(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ctx = SimpleNamespace(ini=folder / "ini",
                                  profile_dir=folder / "profile")
            save = ctx.ini / "Saves" / "Test.ess"
            save.parent.mkdir(parents=True)
            save.write_bytes(make_sse_save(full=["Skyrim.esm"]))
            first = sr.collect_save_plugins(ctx)
            cache = ctx.profile_dir / "modops-save-cache.json"
            before = cache.read_bytes()
            with mock.patch("modops_shared.atomic_replace_bytes",
                            side_effect=AssertionError("unchanged cache must not write")):
                again = sr.collect_save_plugins(ctx)
            self.assertEqual(first[0], again[0])
            self.assertEqual(before, cache.read_bytes())


    def test_d2_unreadable_ini_subdirectory_is_typed_unknown(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ctx = SimpleNamespace(ini=root / "ini", profile_dir=root / "profile")
            protected = ctx.ini / "Saves" / "Unreadable"
            protected.mkdir(parents=True)
            original_scandir = sr.os.scandir

            def locked(path):
                if Path(path) == protected:
                    raise PermissionError(13, "synthetic denied", str(protected))
                return original_scandir(path)

            with mock.patch.object(sr.os, "scandir", new=locked):
                used, unknown, _ = sr.collect_save_plugins(ctx)
            self.assertEqual(set(), used)
            self.assertEqual(1, len(unknown))
            self.assertIn("SAVE_DIRECTORY_UNVERIFIED", unknown[0])
            self.assertIn(str(protected), unknown[0])
            self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                             sr.save_blocker(ctx, "Any.esp",
                                             inventory=(used, unknown, [])))

    def test_d3_alternate_save_scopes_keep_other_roots_cached(self):
        import json
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mo2 = root / "MO2"
            main = mo2 / "profiles" / "Main" / "saves"
            other = mo2 / "profiles" / "Other" / "saves"
            ini = root / "My Games" / "Saves"
            for directory in (main, other, ini):
                directory.mkdir(parents=True)
            ctx = SimpleNamespace(
                ini=ini.parent, profile_dir=main.parent, mo2=mo2)
            (ini / "One.ess").write_bytes(make_sse_save(full=["A.esp"]))
            (main / "Two.ess").write_bytes(make_sse_save(full=["B.esp"]))
            extra = other / "Three.ess"
            extra.write_bytes(make_sse_save(full=["C.esp"]))
            with mock.patch.object(sr, "save_details",
                                   wraps=sr.save_details) as parsed:
                current = sr.collect_save_plugins(ctx, all_profiles=False)
                self.assertEqual(2, parsed.call_count)
                shared = sr.collect_save_plugins(ctx, all_profiles=True)
                self.assertEqual(3, parsed.call_count)
                self.assertEqual({"a.esp", "b.esp"}, current[0])
                self.assertEqual({"a.esp", "b.esp", "c.esp"}, shared[0])
            with mock.patch.object(sr, "save_details",
                                   side_effect=AssertionError("scope cache miss")):
                current_again = sr.collect_save_plugins(ctx, all_profiles=False)
                shared_again = sr.collect_save_plugins(ctx, all_profiles=True)
            self.assertEqual(current[0], current_again[0])
            self.assertEqual(shared[0], shared_again[0])
            cache = ctx.profile_dir / "modops-save-cache.json"
            self.assertEqual(3, len(json.loads(cache.read_text(
                encoding="utf-8"))["entries"]))
            extra.unlink()
            sr.collect_save_plugins(ctx, all_profiles=False)
            self.assertEqual(2, len(json.loads(cache.read_text(
                encoding="utf-8"))["entries"]))


    def test_c4_link_inspection_oserror_is_typed_unknown(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory(prefix="save-link-oserror-") as temp:
            root = Path(temp)
            ctx = SimpleNamespace(ini=root / "ini",
                                  profile_dir=root / "profile")
            (ctx.ini / "Saves").mkdir(parents=True)
            ctx.profile_dir.mkdir(parents=True)
            with mock.patch.object(Path, "is_symlink",
                                   side_effect=PermissionError("lstat denied")):
                self.assertTrue(sr._linked(ctx.ini / "Saves"))
                found, unknown, rows = sr.collect_save_plugins(ctx)
            self.assertEqual(set(), found)
            self.assertEqual([], rows)
            self.assertTrue(any("UNVERIFIED" in str(x) for x in unknown))
            self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                             sr.save_blocker(ctx, "Any.esp",
                                             inventory=(found, unknown, rows)))
            if hasattr(Path("."), "is_junction"):
                with mock.patch.object(Path, "is_symlink", return_value=False), \
                     mock.patch.object(Path, "is_junction",
                                       side_effect=OSError("junction query failed")):
                    self.assertTrue(sr._linked(ctx.ini / "Saves"))

    def test_e1_junction_save_roots_fail_closed_without_traversal(self):
        import subprocess
        import modops_saverefs as sr
        if os.name != "nt" or not hasattr(Path("."), "is_junction"):
            self.skipTest("Windows junction API required")
        with tempfile.TemporaryDirectory(prefix="junction-save-") as temp:
            root = Path(temp)
            external = root / "external"
            external.mkdir()
            (external / "hidden.ess").write_bytes(
                make_sse_save(full=["Outside.esp"]))
            ini = root / "ini"
            ini.mkdir()
            linked = ini / "Saves"
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(linked), str(external)],
                capture_output=True, text=True)
            if result.returncode:
                self.skipTest("junction creation denied by test host")
            self.assertTrue(sr._linked(linked))
            ctx = SimpleNamespace(ini=ini, profile_dir=root / "profile")
            found, unknown, reports = sr.collect_save_plugins(ctx)
            self.assertEqual(set(), found)
            self.assertEqual([], reports)
            self.assertTrue(any("SAVE_DIRECTORY_UNVERIFIED" in item
                                for item in unknown))
            self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                             sr.save_blocker(ctx, "Any.esp"))
            # The shared MO2 profiles inventory must reject a junction root.
            mo2 = root / "MO2"
            mo2.mkdir()
            mo2_link = mo2 / "profiles"
            if subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(mo2_link), str(external)],
                capture_output=True, text=True).returncode == 0:
                ctx.mo2 = mo2
                self.assertIn("MO2_PROFILE_INVENTORY_UNVERIFIED",
                              sr.collect_save_plugins(ctx, all_profiles=True)[1][0])

    def test_e3_save_scan_progress_every_25_uncached_headers(self):
        import modops_saverefs as sr
        with tempfile.TemporaryDirectory(prefix="save-progress-") as temp:
            root = Path(temp)
            ctx = SimpleNamespace(ini=root / "ini", profile_dir=root / "profile")
            saves = ctx.ini / "Saves"
            saves.mkdir(parents=True)
            for index in range(51):
                (saves / f"{index:03d}.ess").write_bytes(b"test")
            fixture = {"verified": True, "full": ["Test.esp"], "light": []}
            with mock.patch.object(sr, "save_details", return_value=fixture) as parser, \
                 mock.patch("builtins.print") as printed:
                sr.collect_save_plugins(ctx)
            self.assertEqual(51, parser.call_count)
            lines = [call for call in printed.call_args_list
                     if call.args and "[saves] scanned " in str(call.args[0])]
            self.assertEqual(2, len(lines))
            self.assertIn("25 save", lines[0].args[0])
            self.assertIn("50 save", lines[1].args[0])
            self.assertTrue(all(call.kwargs.get("flush") is True for call in lines))
            # A closed stdout is not allowed to stop the save guard.
            for path in saves.glob("*.ess"):
                path.touch()
            with mock.patch.object(sr, "save_details", return_value=fixture), \
                 mock.patch("builtins.print", side_effect=BrokenPipeError):
                used, unknown, _ = sr.collect_save_plugins(ctx)
            self.assertIn("test.esp", used)
            self.assertEqual([], unknown)


if __name__ == "__main__":
    unittest.main()
