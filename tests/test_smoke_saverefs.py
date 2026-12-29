from fixture import pm, po, put, rbytes, rjson, wjson, md, ae, ain, at
import json, os, subprocess, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fixture  # noqa: F401
from fixture_ess import make_sse_save
import modops_vfs_engine as sr
from modops_vfs_engine import collect_save_plugins, newest_save_plugin_sets, save_blocker, save_details

class SaveRefsSmoke(unittest.TestCase):
    def test_ess_formats_malformed_cache_and_invalidation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / "synthetic.ess"
            zpath = folder / "zlib.ess"
            put(path, make_sse_save(full=["Skyrim.esm", "Test Full.esp"], light=["(sgc) Stagger On Hit.esl", "Expansion.esl"]))
            put(zpath, make_sse_save(full=["Full.esp"], light=["Light.esl"], compression=1))
            info = save_details(path)
            zres = save_details(zpath)
            ae(((True, 2, 2, 12, 78, 2), (True, 1)),
                             ((info["verified"], len(info["full"]), len(info["light"]), info["version"], info["form_version"], info["compression"]),
                              (zres["verified"], len(zres["light"]))))
            ain("(sgc) Stagger On Hit.esl", info["light"])
            good = make_sse_save(full=["Target.esp"], light=["L.esl"])
            for i, raw in enumerate((good[:-8], good[:22], make_sse_save(full=["Target.esp"], bad_plugin_size=True),
                                     make_sse_save(full=["Target.esp"], compression=3), make_sse_save(full=["Target.esp"], version=13))):
                f = folder / f"corrupt-{i}.ess"
                put(f, raw)
                ae((False, [], []), tuple(save_details(f)[k] for k in ("verified", "full", "light")))
            ini = folder / "r1/ini"
            profile = folder / "r1/profile"
            for sd in (ini / "Saves", profile / "saves"):
                md(sd)
            ctx = SimpleNamespace(ini=ini, profile_dir=profile)
            put(ini / "Saves/old.ess", make_sse_save(light=["FromOld.esl"]))
            put(ini / "Saves/new.ess", make_sse_save(full=["FromNew.esp"]))
            put(profile / "saves/other.ess", make_sse_save(light=["SecondRoot.esl"]))
            used, unknown, reports = collect_save_plugins(ctx)
            at((unknown, len(reports), save_blocker(ctx, "FromOld.esl"), save_blocker(ctx, "NotPresent.esp"), newest_save_plugin_sets(ctx))
                            == ([], 3, "SAVE_REFERENCES_PLUGIN", None, (used, unknown)) and {"fromold.esl", "secondroot.esl"} <= used)
            put(profile / "saves/bad.ess", b"TESV_SAVEGAME")
            at(save_blocker(ctx, "NotPresent.esp", owner_override=True) == "SAVE_PLUGIN_LIST_UNVERIFIED" and newest_save_plugin_sets(ctx)[1])
            c2 = SimpleNamespace(ini=folder / "r2/ini", profile_dir=folder / "r2/profile")
            save = c2.ini / "Saves/Test.ess"
            md(save.parent)
            put(save, make_sse_save(full=["Skyrim.esm"], light=["Feature.esl"]))
            first = sr.collect_save_plugins(c2)
            ain("feature.esl", first[0])
            cache = c2.profile_dir / "modops-save-cache.json"
            before_b = rbytes(cache)
            with po(sr, "save_details", se=AssertionError("cache miss")), pm("modops_shared.atomic_replace_bytes", se=AssertionError("rewrote")):
                ae(first[0], sr.collect_save_plugins(c2)[0])
            ae(before_b, rbytes(cache))
            put(save, make_sse_save(full=["Skyrim.esm", "New.esp"]))
            with po(sr, "save_details", wraps=sr.save_details) as rd:
                ain("new.esp", sr.collect_save_plugins(c2)[0])
                rd.assert_called_once()
            st = save.stat()
            os.utime(save, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
            with po(sr, "save_details", wraps=sr.save_details) as rd:
                sr.collect_save_plugins(c2)
                rd.assert_called_once()
            data = rjson(cache)
            next(iter(data["entries"].values()))["ctime_ns"] -= 1
            wjson(cache, data)
            with po(sr, "save_details", wraps=sr.save_details) as rd:
                sr.collect_save_plugins(c2)
                rd.assert_called_once()
            put(cache, "{bad json")
            with po(sr, "save_details", wraps=sr.save_details) as rd:
                ae([], sr.collect_save_plugins(c2)[1])
                rd.assert_called_once()
            data = rjson(cache)
            next(iter(data["entries"].values()))["full"] = ["Poisoned.esp"]
            wjson(cache, data)
            with po(sr, "save_details", wraps=sr.save_details) as rd:
                self.assertNotIn("poisoned.esp", sr.collect_save_plugins(c2)[0])
                rd.assert_called_once()
            put(save, b"TESV_SAVEGAME corrupt")
            at(sr.collect_save_plugins(c2)[1] and sr.save_blocker(c2, "NotPresent.esp", owner_override=True) == "SAVE_PLUGIN_LIST_UNVERIFIED")

    def test_scopes_permissions_links_junctions_and_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mo2 = root / "s1/MO2"
            ini = root / "s1/My Games/Saves"
            main = mo2 / "profiles/Main/saves"
            other = mo2 / "profiles/Other/saves"
            for d in (main, other, ini):
                md(d)
            ctx = SimpleNamespace(ini=ini.parent, profile_dir=main.parent, mo2=mo2)
            put(ini / "One.ess", make_sse_save(full=["A.esp"]))
            put(main / "Two.ess", make_sse_save(full=["B.esp"]))
            extra = other / "Three.ess"
            put(extra, make_sse_save(full=["C.esp"]))
            with po(sr, "save_details", wraps=sr.save_details) as parsed:
                cur = sr.collect_save_plugins(ctx, all_profiles=False)
                ae(2, parsed.call_count)
                sh = sr.collect_save_plugins(ctx, all_profiles=True)
                ae((3, {"a.esp", "b.esp"}, {"a.esp", "b.esp", "c.esp"}), (parsed.call_count, cur[0], sh[0]))
            with po(sr, "save_details", se=AssertionError("scope cache miss")):
                ae((cur[0], sh[0]), (sr.collect_save_plugins(ctx, all_profiles=False)[0], sr.collect_save_plugins(ctx, all_profiles=True)[0]))
            extra.unlink()
            sr.collect_save_plugins(ctx, all_profiles=False)
            ae(2, len(rjson(ctx.profile_dir / "modops-save-cache.json")["entries"]))
            c_p = SimpleNamespace(ini=root / "s2/ini", profile_dir=root / "s2/profile")
            prot = c_p.ini / "Saves/Unreadable"
            md(prot)
            md(c_p.profile_dir)
            orig_scan = sr.os.scandir
            with po(sr.os, "scandir", new=lambda p: (_ for _ in ()).throw(PermissionError(13, "denied", str(prot))) if Path(p) == prot else orig_scan(p)):
                used, unk, _ = sr.collect_save_plugins(c_p)
            at(used == set() and len(unk) == 1 and "SAVE_DIRECTORY_UNVERIFIED" in unk[0] and str(prot) in unk[0]
                            and sr.save_blocker(c_p, "Any.esp", inventory=(used, unk, [])) == "SAVE_PLUGIN_LIST_UNVERIFIED")
            with po(Path, "is_symlink", se=PermissionError("lstat")):
                at(sr._linked(c_p.ini / "Saves"))
                fnd, u2, rows = sr.collect_save_plugins(c_p)
            at(fnd == set() and rows == [] and any("UNVERIFIED" in str(x) for x in u2)
                            and sr.save_blocker(c_p, "Any.esp", inventory=(fnd, u2, rows)) == "SAVE_PLUGIN_LIST_UNVERIFIED")
            if hasattr(Path("."), "is_junction"):
                with po(Path, "is_symlink", False), mock.patch.object(Path, "is_junction", create=True, side_effect=OSError("jq")):
                    at(sr._linked(c_p.ini / "Saves"))
            c_g = SimpleNamespace(ini=root / "s3/ini", profile_dir=root / "s3/profile")
            saves = c_g.ini / "Saves"
            md(saves)
            for i in range(51):
                (saves / f"{i:03d}.ess").write_bytes(b"test")
            fx = {"verified": True, "full": ["Test.esp"], "light": []}
            with po(sr, "save_details", fx) as parser, pm("builtins.print") as pr:
                sr.collect_save_plugins(c_g)
            lines = [c for c in pr.call_args_list if c.args and "[saves] scanned " in str(c.args[0])]
            at((parser.call_count, len(lines)) == (51,
                2) and "25 save" in lines[0].args[0] and "50 save" in lines[1].args[0] and all(c.kwargs.get("flush") is True for c in lines))
            for p in saves.glob("*.ess"):
                p.touch()
            with po(sr, "save_details", fx), pm("builtins.print", se=BrokenPipeError):
                u_g, unk_g, _ = sr.collect_save_plugins(c_g)
            at("test.esp" in u_g and unk_g == [])
            if os.name == "nt" and hasattr(Path("."), "is_junction"):
                ext = root / "s4/ext"
                j_ini = root / "s4/ini"
                md(ext)
                md(j_ini)
                put(ext / "hidden.ess", make_sse_save(full=["Outside.esp"]))
                linked = j_ini / "Saves"
                if subprocess.run(["cmd", "/c", "mklink", "/J", str(linked), str(ext)], capture_output=True, text=True).returncode == 0:
                    c_j = SimpleNamespace(ini=j_ini, profile_dir=root / "s4/profile")
                    fnd_j, unk_j, reps_j = sr.collect_save_plugins(c_j)
                    at(sr._linked(linked) and fnd_j == set() and reps_j == [] and any("SAVE_DIRECTORY_UNVERIFIED" in x for x in unk_j)
                                    and sr.save_blocker(c_j, "Any.esp") == "SAVE_PLUGIN_LIST_UNVERIFIED")
                    j_mo2 = root / "s4/MO2"
                    j_mo2.mkdir()
                    if subprocess.run(["cmd", "/c", "mklink", "/J", str(j_mo2 / "profiles"), str(ext)], capture_output=True, text=True).returncode == 0:
                        c_j.mo2 = j_mo2
                        ain("MO2_PROFILE_INVENTORY_UNVERIFIED", sr.collect_save_plugins(c_j, all_profiles=True)[1][0])
