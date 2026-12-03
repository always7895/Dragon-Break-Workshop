"""SSE v12 compressed .ess reader regression tests. No owner file writes."""
import json, os, subprocess, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fixture  # noqa: F401
from fixture_ess import make_sse_save
import modops_saverefs as sr
from modops_saverefs import collect_save_plugins, newest_save_plugin_sets, parse_ess_plugins, save_blocker, save_details

class SaveRefsSmoke(unittest.TestCase):
    def test_ess_formats_malformed_cache_and_invalidation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path, zpath = folder / "synthetic.ess", folder / "zlib.ess"
            path.write_bytes(make_sse_save(full=["Skyrim.esm", "Test Full.esp"], light=["(sgc) Stagger On Hit.esl", "Expansion.esl"]))
            zpath.write_bytes(make_sse_save(full=["Full.esp"], light=["Light.esl"], compression=1))
            info, zres, (names, ver) = save_details(path), save_details(zpath), parse_ess_plugins(path)
            self.assertEqual(((True, 2, 2, 12, 78, 2), (True, 1)),
                             ((info["verified"], len(info["full"]), len(info["light"]), info["version"], info["form_version"], info["compression"]),
                              (zres["verified"], len(zres["light"]))))
            self.assertTrue(ver and len(names) == 4 and "(sgc) Stagger On Hit.esl" in names)
            good = make_sse_save(full=["Target.esp"], light=["L.esl"])
            for i, raw in enumerate((good[:-8], good[:22], make_sse_save(full=["Target.esp"], bad_plugin_size=True),
                                     make_sse_save(full=["Target.esp"], compression=3), make_sse_save(full=["Target.esp"], version=13))):
                f = folder / f"corrupt-{i}.ess"
                f.write_bytes(raw)
                self.assertEqual((False, ([], False)), (save_details(f)["verified"], parse_ess_plugins(f)))
            ini, profile = folder / "r1/ini", folder / "r1/profile"
            for sd in (ini / "Saves", profile / "saves"):
                sd.mkdir(parents=True)
            ctx = SimpleNamespace(ini=ini, profile_dir=profile)
            (ini / "Saves/old.ess").write_bytes(make_sse_save(light=["FromOld.esl"]))
            (ini / "Saves/new.ess").write_bytes(make_sse_save(full=["FromNew.esp"]))
            (profile / "saves/other.ess").write_bytes(make_sse_save(light=["SecondRoot.esl"]))
            used, unknown, reports = collect_save_plugins(ctx)
            self.assertTrue((unknown, len(reports), save_blocker(ctx, "FromOld.esl"), save_blocker(ctx, "NotPresent.esp"), newest_save_plugin_sets(ctx))
                            == ([], 3, "SAVE_REFERENCES_PLUGIN", None, (used, unknown)) and {"fromold.esl", "secondroot.esl"} <= used)
            (profile / "saves/bad.ess").write_bytes(b"TESV_SAVEGAME")
            self.assertTrue(save_blocker(ctx, "NotPresent.esp", owner_override=True) == "SAVE_PLUGIN_LIST_UNVERIFIED" and newest_save_plugin_sets(ctx)[1])
            c2 = SimpleNamespace(ini=folder / "r2/ini", profile_dir=folder / "r2/profile")
            save = c2.ini / "Saves/Test.ess"
            save.parent.mkdir(parents=True)
            save.write_bytes(make_sse_save(full=["Skyrim.esm"], light=["Feature.esl"]))
            first = sr.collect_save_plugins(c2)
            self.assertIn("feature.esl", first[0])
            cache = c2.profile_dir / "modops-save-cache.json"
            before_b = cache.read_bytes()
            with mock.patch.object(sr, "save_details", side_effect=AssertionError("cache miss")), mock.patch("modops_shared.atomic_replace_bytes", side_effect=AssertionError("rewrote")):
                self.assertEqual(first[0], sr.collect_save_plugins(c2)[0])
            self.assertEqual(before_b, cache.read_bytes())
            save.write_bytes(make_sse_save(full=["Skyrim.esm", "New.esp"]))
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as rd:
                self.assertIn("new.esp", sr.collect_save_plugins(c2)[0])
                rd.assert_called_once()
            st = save.stat()
            os.utime(save, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as rd:
                sr.collect_save_plugins(c2)
                rd.assert_called_once()
            data = json.loads(cache.read_text(encoding="utf-8"))
            next(iter(data["entries"].values()))["ctime_ns"] -= 1
            cache.write_text(json.dumps(data), encoding="utf-8")
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as rd:
                sr.collect_save_plugins(c2)
                rd.assert_called_once()
            cache.write_text("{bad json", encoding="utf-8")
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as rd:
                self.assertEqual([], sr.collect_save_plugins(c2)[1])
                rd.assert_called_once()
            data = json.loads(cache.read_text(encoding="utf-8"))
            next(iter(data["entries"].values()))["full"] = ["Poisoned.esp"]
            cache.write_text(json.dumps(data), encoding="utf-8")
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as rd:
                self.assertNotIn("poisoned.esp", sr.collect_save_plugins(c2)[0])
                rd.assert_called_once()
            save.write_bytes(b"TESV_SAVEGAME corrupt")
            self.assertTrue(sr.collect_save_plugins(c2)[1] and sr.save_blocker(c2, "NotPresent.esp", owner_override=True) == "SAVE_PLUGIN_LIST_UNVERIFIED")
        directory = Path.home() / "Documents/My Games/Skyrim Special Edition/Saves"
        files = sorted(directory.glob("*.ess")) if directory.is_dir() else []
        if files:
            r = save_details(files[0])
            self.assertTrue(r["verified"] and len(r["full"]) <= 255 and len(r["light"]) <= 4096)

    def test_scopes_permissions_links_junctions_and_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mo2, ini = root / "s1/MO2", root / "s1/My Games/Saves"
            main, other = mo2 / "profiles/Main/saves", mo2 / "profiles/Other/saves"
            for d in (main, other, ini):
                d.mkdir(parents=True)
            ctx = SimpleNamespace(ini=ini.parent, profile_dir=main.parent, mo2=mo2)
            (ini / "One.ess").write_bytes(make_sse_save(full=["A.esp"]))
            (main / "Two.ess").write_bytes(make_sse_save(full=["B.esp"]))
            extra = other / "Three.ess"
            extra.write_bytes(make_sse_save(full=["C.esp"]))
            with mock.patch.object(sr, "save_details", wraps=sr.save_details) as parsed:
                cur = sr.collect_save_plugins(ctx, all_profiles=False)
                self.assertEqual(2, parsed.call_count)
                sh = sr.collect_save_plugins(ctx, all_profiles=True)
                self.assertEqual((3, {"a.esp", "b.esp"}, {"a.esp", "b.esp", "c.esp"}), (parsed.call_count, cur[0], sh[0]))
            with mock.patch.object(sr, "save_details", side_effect=AssertionError("scope cache miss")):
                self.assertEqual((cur[0], sh[0]), (sr.collect_save_plugins(ctx, all_profiles=False)[0], sr.collect_save_plugins(ctx, all_profiles=True)[0]))
            extra.unlink()
            sr.collect_save_plugins(ctx, all_profiles=False)
            self.assertEqual(2, len(json.loads((ctx.profile_dir / "modops-save-cache.json").read_text(encoding="utf-8"))["entries"]))
            c_p = SimpleNamespace(ini=root / "s2/ini", profile_dir=root / "s2/profile")
            prot = c_p.ini / "Saves/Unreadable"
            prot.mkdir(parents=True)
            c_p.profile_dir.mkdir(parents=True)
            orig_scan = sr.os.scandir
            with mock.patch.object(sr.os, "scandir", new=lambda p: (_ for _ in ()).throw(PermissionError(13, "denied", str(prot))) if Path(p) == prot else orig_scan(p)):
                used, unk, _ = sr.collect_save_plugins(c_p)
            self.assertTrue(used == set() and len(unk) == 1 and "SAVE_DIRECTORY_UNVERIFIED" in unk[0] and str(prot) in unk[0]
                            and sr.save_blocker(c_p, "Any.esp", inventory=(used, unk, [])) == "SAVE_PLUGIN_LIST_UNVERIFIED")
            with mock.patch.object(Path, "is_symlink", side_effect=PermissionError("lstat")):
                self.assertTrue(sr._linked(c_p.ini / "Saves"))
                fnd, u2, rows = sr.collect_save_plugins(c_p)
            self.assertTrue(fnd == set() and rows == [] and any("UNVERIFIED" in str(x) for x in u2)
                            and sr.save_blocker(c_p, "Any.esp", inventory=(fnd, u2, rows)) == "SAVE_PLUGIN_LIST_UNVERIFIED")
            if hasattr(Path("."), "is_junction"):
                with mock.patch.object(Path, "is_symlink", return_value=False), mock.patch.object(Path, "is_junction", side_effect=OSError("jq")):
                    self.assertTrue(sr._linked(c_p.ini / "Saves"))
            c_g = SimpleNamespace(ini=root / "s3/ini", profile_dir=root / "s3/profile")
            saves = c_g.ini / "Saves"
            saves.mkdir(parents=True)
            for i in range(51):
                (saves / f"{i:03d}.ess").write_bytes(b"test")
            fx = {"verified": True, "full": ["Test.esp"], "light": []}
            with mock.patch.object(sr, "save_details", return_value=fx) as parser, mock.patch("builtins.print") as pr:
                sr.collect_save_plugins(c_g)
            lines = [c for c in pr.call_args_list if c.args and "[saves] scanned " in str(c.args[0])]
            self.assertTrue((parser.call_count, len(lines)) == (51, 2) and "25 save" in lines[0].args[0] and "50 save" in lines[1].args[0] and all(c.kwargs.get("flush") is True for c in lines))
            for p in saves.glob("*.ess"):
                p.touch()
            with mock.patch.object(sr, "save_details", return_value=fx), mock.patch("builtins.print", side_effect=BrokenPipeError):
                u_g, unk_g, _ = sr.collect_save_plugins(c_g)
            self.assertTrue("test.esp" in u_g and unk_g == [])
            if os.name == "nt" and hasattr(Path("."), "is_junction"):
                ext, j_ini = root / "s4/ext", root / "s4/ini"
                ext.mkdir(parents=True)
                j_ini.mkdir(parents=True)
                (ext / "hidden.ess").write_bytes(make_sse_save(full=["Outside.esp"]))
                linked = j_ini / "Saves"
                if subprocess.run(["cmd", "/c", "mklink", "/J", str(linked), str(ext)], capture_output=True, text=True).returncode == 0:
                    c_j = SimpleNamespace(ini=j_ini, profile_dir=root / "s4/profile")
                    fnd_j, unk_j, reps_j = sr.collect_save_plugins(c_j)
                    self.assertTrue(sr._linked(linked) and fnd_j == set() and reps_j == [] and any("SAVE_DIRECTORY_UNVERIFIED" in x for x in unk_j)
                                    and sr.save_blocker(c_j, "Any.esp") == "SAVE_PLUGIN_LIST_UNVERIFIED")
                    j_mo2 = root / "s4/MO2"
                    j_mo2.mkdir()
                    if subprocess.run(["cmd", "/c", "mklink", "/J", str(j_mo2 / "profiles"), str(ext)], capture_output=True, text=True).returncode == 0:
                        c_j.mo2 = j_mo2
                        self.assertIn("MO2_PROFILE_INVENTORY_UNVERIFIED", sr.collect_save_plugins(c_j, all_profiles=True)[1][0])

if __name__ == "__main__":
    unittest.main()
