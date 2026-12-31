import io, json, re, struct, time, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock
from fixture import FakeMO2, ROOT, ae, af, ain, at, md, put, rbytes, rjson, rtxt, wjson
from _helpers import bsa_file, edid, group, plugin_bytes, record, sub
from test_p3_order_faces_textures import Base as _FFBase, NPC, npc, write_plugin
from easynpc_fixture import facegeom
import modops, modops_adopt as adopt, modops_bootstrap as boot, modops_compact as compact
import modops_faceforward as ff, modops_mcm as mcm, modops_relief as relief
import modops_shared as sh, modops_stability as st, modops_vfs_engine as vfs

jl, _P, _D, _po = json.loads, mock.patch, mock.DEFAULT, mock.patch.object
_esp = lambda recs, m=(), fl=0: plugin_bytes(recs, masters=m, flags=fl)
_rec = lambda k, fid, b=None, m=("Skyrim.esm",), fl=0: _esp([group(k, [record(k, fid, [edid("R")] if b is None else b)])], m, fl)
_puts = lambda pairs: [put(p, d) for p, d in pairs]


def _zip_b(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for r, d in files.items(): zf.writestr(r, d)
    return buf.getvalue()


class V1113aReliefAdoptBootFFTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        _puts(((self.game / "Data/Skyrim.esm", _esp([], fl=1)), (self.pf("modlist.txt"), "+ModA\n")))
        self._pl(("A.esp",))
        self.mod_a = self.mp("ModA")
        md(self.mod_a)

    def _pl(self, ps, prof=None):
        p = prof or self.ctx.profile_dir
        xs = ("Skyrim.esm", *ps)
        _puts(((p / "plugins.txt", "".join(f"*{n}\n" for n in xs)), (p / "loadorder.txt", "".join(f"{n}\n" for n in xs))))

    def test_g01_dotnet_desktop_pins_precedence_and_prepare(self):
        ctx = self.ctx
        ar = self.assertRaises
        lock = rjson(ROOT / "config/bootstrap-lock.json")["artifacts"]
        for k in ("dotnet8_desktop", "dotnet10_desktop", "texconv"):
            p = lock[k]
            at(p["url"].startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", p["sha256"]) and p["filename"] and p["version"])
        ver = "10.0.16"
        good = _zip_b({"dotnet.exe": b"MZ", f"shared/Microsoft.NETCore.App/{ver}/coreclr.dll": b"MZ",
                       f"shared/Microsoft.WindowsDesktop.App/{ver}/WindowsBase.dll": b"MZ"})
        bad = _zip_b({"dotnet.exe": b"MZ", f"shared/Microsoft.NETCore.App/{ver}/coreclr.dll": b"MZ"})
        bad_no_core = _zip_b({"dotnet.exe": b"MZ", f"shared/Microsoft.WindowsDesktop.App/{ver}/WindowsBase.dll": b"MZ"})
        sg = sh.sha256_bytes(good)
        sb = sh.sha256_bytes(bad)
        snc = sh.sha256_bytes(bad_no_core)
        pin_doc = {"artifacts": {k: dict(url=f"https://builds.dotnet.microsoft.com/{k}.zip", filename=f"{k}.zip", version=ver, sha256=sg)
                                 for k in ("dotnet10_desktop", "dotnet8", "dotnet")}}
        def _ops(blob):
            def ex(arc, dst, _=None):
                with zipfile.ZipFile(arc) as zf: zf.extractall(dst)
            return _NS(download=lambda u, d, sha256=None: put(d, blob), extract=ex)
        with _po(boot, "read_json", return_value=pin_doc):
            r_nd, _ = boot.ensure_isolated_dotnet(ctx, major=10, ops=_ops(bad), desktop=False)
            at(r_nd.is_dir())
            root, env = boot.ensure_isolated_dotnet(ctx, major=10, ops=_ops(good), desktop=True)
            ae((str(root), True), (env["DOTNET_ROOT"], (root / f"shared/Microsoft.WindowsDesktop.App/{ver}/WindowsBase.dll").is_file()))
            with ar(boot.BootstrapError): boot.ensure_isolated_dotnet(ctx, major=8, ops=_ops(good), desktop=True)
        sh.rm_tree(root)
        for blob, sha_x in ((bad, sb), (bad_no_core, snc)):
            with _po(boot, "read_json", return_value={"artifacts": {"dotnet10_desktop": {**pin_doc["artifacts"]["dotnet10_desktop"], "sha256": sha_x}}}), \
                 ar(boot.BootstrapError):
                boot.ensure_isolated_dotnet(ctx, major=10, ops=_ops(blob), desktop=True)
        af(root.exists())
        b = boot.Bootstrap(self.mo2.parent, ops=_NS(provision_host=lambda *_: {}, extract=None))
        b.context = ctx
        b.game = self.game
        b.settings = {}
        calls = []
        noop = lambda *a, **k: None
        pm = {k: noop for k in (
            "resume_from_state await_drives take_over check_pc stop_updates await_clicks "
            "ensure_inis ensure_mo2 configure_mo2 save_state _step_done").split()}
        with _P.multiple(b, discover=lambda: True, clicks=lambda: [], packages=lambda: [], **pm), \
             _po(boot, "ensure_isolated_dotnet", side_effect=lambda *a, **kw: (calls.append(kw), (root, {}))[1]):
            b.prepare()
        at({c.get("major") for c in calls if c.get("desktop") is True} >= {8, 10}
           and b.receipt["dotnet8_desktop"] == str(root) and b.receipt["dotnet10_desktop"] == str(root))

    def test_g02_adopt_effective_entries_and_immutable_routing(self):
        ctx = self.ctx
        pf = self.pf
        mp = self.mp
        op = self.mo2 / "profiles/Orig"
        om = mp("OrigMod")
        md(op)
        _puts((
            (op / "modlist.txt", "+OrigMod\n"), (pf("modlist.txt"), "+OrigMod\n"),
            (om / "SKSE/Plugins/EngineFixes.toml", "[Patches]\nMaxStdIO = 2048\n"),
            (om / "SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\nFullscreen=true\n"),
            (om / "SKSE/Plugins/po3_BaseObjectSwapper.dll", b"MZ"), (om / "legacy_SWAP.ini", "[Forms]\n"),
            (om / "Orig.esp", _rec("MISC", 0x01000801)), (om / "Textures/a.dds", b"DDS " + b"\x00" * 124),
            *((om / f"O{i}.esp", _rec("MISC", 0x00000801, [edid(f"O{i}")], fl=0x200)) for i in range(4)),
        ))
        self._pl(("Orig.esp", *(f"O{i}.esp" for i in range(4))), op)
        self._pl(("Orig.esp", *(f"O{i}.esp" for i in range(4))))
        wjson(pf("modops-adopted.json"), dict(schema=adopt.ADOPT_SCHEMA, source_profile_dir=str(op),
                                              mods_dir=str(self.mo2 / "mods"), immutable_mods=["OrigMod"]))
        wjson(ctx.catalogue, jl('{"schema":"modops.catalogue.v1","entries":[]}'))
        dig = sh.folder_digest(om)
        at(any(r["name"] == "OrigMod" and r.get("adopted_immutable") for r in modops.read_catalogue(ctx)))
        st.tune(ctx)
        mcm_rep = mcm.apply_runtime_settings(ctx, cpu_cores=8, ram_gb=32)
        ml_lines = rtxt(pf("modlist.txt")).splitlines()
        at((mp(adopt.OVERLAY_MOD) / "SKSE/Plugins/EngineFixes.toml").is_file()
           and (mp(adopt.OVERLAY_MOD) / "SKSE/Plugins/SSEDisplayTweaks.ini").is_file()
           and (om / "legacy_SWAP.ini").is_file()
           and ml_lines.index("+" + adopt.OVERLAY_MOD) < ml_lines.index("+OrigMod")
           and any("ADOPTED_IMMUTABLE_DELETE_BLOCKED" in str(b) for b in mcm_rep.get("blocked", ())))
        with _po(vfs, "dirty_plugins", return_value={"clean": ["Orig.esp"]}), _po(modops, "clean_official_masters", return_value=[]), \
             _po(modops, "run_quick_auto_clean", side_effect=AssertionError("immutable")):
            af(modops.go_clean_plugins(ctx))
        ae(("ADOPTED_IMMUTABLE",) * 3 + ("MERGED", "NO_ELIGIBLE_ASSETS", dig, rtxt(op / "plugins.txt")), (
            compact.compact_one(ctx, "Orig.esp", provider="OrigMod", allow=True)["reason"],
            relief.apply_layer1(ctx, [dict(plugin="Orig.esp", mod="OrigMod")], engine_fixes={"bESLCellLoadBug": True})[1][0]["reason"],
            relief.apply_layer4(ctx, force=True, spec_count=700_000)["skipped"][0]["reason"],
            relief.apply_layer3(ctx, force=True)["status"],
            relief.pack_loose_asset_packs(ctx, force=True)["status"], sh.folder_digest(om), rtxt(op / "plugins.txt"),
        ))
        for bad_rel in ("../evil.ini", "\\evil.ini", "C:evil.ini", "SKSE/../../evil.ini", "meta.ini"):
            with self.assertRaises(adopt.AdoptError) as cm: adopt.route_adopted_tweak(ctx, bad_rel, b"x")
            ae("INVALID_OVERLAY_PATH", cm.exception.code)
        # R2 a2-carbon regressions: phantom plugins + catalogue disabled_plugins + alias double-claim + realpath immutable preference + write_or_route fail-closed
        rm = mp("RealMod")
        md(mp("EmptyStub"))
        _puts(((rm / "meta.ini", "[General]\nmodid=700\nfileid=800\n"), (rm / "Real.esp", _rec("MISC", 0x01000801)),
               (rm / "CatOff.esp", _rec("MISC", 0x01000802)), (op / "modlist.txt", "+OrigMod\n+RealMod\n+EmptyStub\n"),
               (pf("modlist.txt"), "+OrigMod\n+RealMod\n+EmptyStub\n")))
        wjson(pf("modops-adopted.json"), dict(schema=adopt.ADOPT_SCHEMA, source_profile_dir=str(op),
                                              mods_dir=str(self.mo2 / "mods"), immutable_mods=["OrigMod", "RealMod", "EmptyStub"]))
        self._pl(("Orig.esp", "Real.esp"), op)
        self._pl(("Orig.esp", "Real.esp"))
        cat_a2 = jl('[{"name":"Alias1","modid":700,"fileid":800,"plugins":["Real.esp"]},'
                    '{"name":"RealMod","modid":700,"fileid":800,"plugins":["Real.esp","Phantom.esp"],"disabled_plugins":["CatOff.esp"]},'
                    '{"name":"Alias2","modid":700,"fileid":800,"plugins":["Real.esp"]},'
                    '{"name":"EmptyStub","plugins":["Stub.esp"]}]')
        eff_a2 = {e["name"]: e for e in adopt.effective_entries(ctx, cat_a2)}
        at("Phantom.esp" not in eff_a2["RealMod"]["plugins"] and "CatOff.esp" in eff_a2["RealMod"]["disabled_plugins"]
           and eff_a2["EmptyStub"]["plugins"] == ["Stub.esp"]
           and not eff_a2["Alias1"].get("adopted_immutable") and not eff_a2["Alias2"].get("adopted_immutable"))
        mut_p = mp("MutMod/SKSE/Plugins/link.ini")
        with _po(adopt.os.path, "realpath", side_effect=lambda s: str(om / "SKSE/Plugins/link.ini") if str(s) == str(mut_p) else str(s)):
            ae(("OrigMod", "SKSE/Plugins/link.ini"), adopt.mod_rel_of(ctx, mut_p))
            routed_j = adopt.write_or_route(ctx, "MutMod", mut_p, "j=1\n")
        at(adopt.OVERLAY_MOD in routed_j.parts and not (om / "SKSE/Plugins/link.ini").exists())
        for bad_t in (om, self.mo2.parent / "outside.ini"):
            with self.assertRaises(adopt.AdoptError) as cm: adopt.write_or_route(ctx, "OrigMod", bad_t, b"x")
            ae("INVALID_OVERLAY_PATH", cm.exception.code)

    def test_g03_g04_g05_l3_land_vfs_ini_and_loot_order_rollback(self):
        ctx = self.ctx
        ma = self.mod_a
        pf = self.pf
        def _cell_nested(kind, fid, fl=0):
            ch = record(kind, fid, [sub("DATA", b"\x00" * 4)])
            cg = b"GRUP" + struct.pack("<I4sIII", 24 + len(ch), struct.pack("<I", 0x00000100), 8, 0, 0) + ch
            return _esp([group("CELL", [record("CELL", 0x00000100, [sub("DATA", b"\x01\x00")]) + cg])], ("Skyrim.esm",), fl)
        for k in jl('["LAND","PGRE","PMIS","PHZD","PARW","PBEA","PFLA","PCON","PBAR"]'):
            put(p := ma / f"bad_{k}.esp", _rec(k, 0x00000801, [sub("DATA", b"\x00" * 4)], fl=0x200))
            ae((None, "UNSUPPORTED_TYPE:" + k), relief._decode_esl_plugin(p.name, p))
        put(pn := ma / "bad_nested.esp", _cell_nested("LAND", 0x00000801, fl=0x200))
        ae((None, "UNSUPPORTED_TYPE:CELL"), relief._decode_esl_plugin(pn.name, pn))
        ps = [f"P{i}.esp" for i in range(1, 7)]
        _puts([(ma / fn, _rec("MISC", 0x00000801, [edid(fn)], fl=0x200)) for fn in ps] + [(pf("modlist.txt"), "+ModB\n+ModA\n")])
        self._pl(ps)
        put(b_ini := self.mp("ModB") / "p1.INI", "[G]\n")
        w_b = [n for w in relief._l3_windows(ctx, *relief._active_vis(ctx), None, False) for n, _ in w]
        ae(ps[1:], w_b)
        put(pf("modlist.txt"), "-ModB\n+ModA\n")
        ae(ps, [n for w in relief._l3_windows(ctx, *relief._active_vis(ctx), None, False) for n, _ in w])
        b_ini.unlink()
        put(ow_ini := self.mo2 / "overwrite/P2.ini", "[G]\n")
        ae(ps[2:], [n for w in relief._l3_windows(ctx, *relief._active_vis(ctx), None, False) for n, _ in w])
        ow_ini.unlink()
        put(ma / "Mid.esp", _rec("MISC", 0x00000801, [edid("Mid")]))
        self._pl((*ps, "Mid.esp"))
        orig_pl, orig_lo, orig_ml = rtxt(pf("plugins.txt")), rtxt(pf("loadorder.txt")), rtxt(pf("modlist.txt"))
        orig_ps = {fn: rbytes(ma / fn) for fn in ps}
        res = relief.apply_layer3(ctx, force=True, loot_fn=lambda c: self._pl(("Mid.esp", "ModOps - Light Patch Merge 1.esp")))
        at(res["status"] == "ROLLED_BACK" and "L3_LOOT_ORDER_CONFLICT" in res["reason"]
           and (rtxt(pf("plugins.txt")), rtxt(pf("loadorder.txt")), rtxt(pf("modlist.txt"))) == (orig_pl, orig_lo, orig_ml)
           and all(rbytes(ma / fn) == orig_ps[fn] for fn in ps)
           and not (self.mp(relief._MERGE_MOD) / "ModOps - Light Patch Merge 1.esp").exists())

    def test_g06_g07_l4_order_conflict_ov_kinds_and_vfs_bsa_seq(self):
        ctx, ma = self.ctx, self.mod_a
        ae(set(jl('["LAND","NAVM","REFR","ACHR","PGRE","PMIS","PHZD","PARW","PBAR","PBEA","PCON","PFLA"]')),
           set(rjson(ROOT / "config/qa-tables.json")["relief_c"]["bfrozensets"]["_OV_KINDS"]))
        for k in ("LAND", "PGRE", "PFLA"):
            ch = record(k, 0x00000801, [sub("DATA", b"\x00" * 4)])
            cg = b"GRUP" + struct.pack("<I4sIII", 24 + len(ch), struct.pack("<I", 0x00000100), 8, 0, 0) + ch
            put(p := ma / f"ov_{k}.esp", _esp([group("CELL", [record("CELL", 0x00000100, [sub("DATA", b"\x01\x00")]) + cg])], ("Skyrim.esm",)))
            ae((0, "MASTER_OVERRIDE_" + k), relief._esmify_check(p, ["Skyrim.esm"], ma))
        ec = lambda s: relief._esmify_check(qe, ["Skyrim.esm"], ma, seq_set=s)
        put(qe := ma / "QuestMod.esp", _rec("QUST", 0x01000801, [edid("Q1"), sub("DNAM", b"\x01\x00\x00\x00")]))
        self._pl(("QuestMod.esp",))
        ae((0, "MISSING_SEQ_FOR_START_ENABLED_QUEST"), ec(set()))
        put(so := self.mp("ModOps_SEQ_Overrides") / "Seq/QuestMod.seq", b"\x01\x00\x00\x00")
        ae((0, "MISSING_SEQ_FOR_START_ENABLED_QUEST"), ec(relief._vfs_seq_set(ctx, ["ModA"])))
        ae((0, None), ec(relief._vfs_seq_set(ctx, ["ModOps_SEQ_Overrides", "ModA"])))
        so.unlink()
        put(ma / "QuestMod.bsa", bsa_file({"seq/QuestMod.seq": b"\x01\x00\x00\x00"}))
        ae((0, None), ec(relief._vfs_seq_set(ctx, ["ModA"])))
        refs = [record("REFR", 0x01000900 + i, [sub("NAME", struct.pack("<I", 0x10))]) for i in range(8)]
        _puts(((ma / "Early.esp", _rec("MISC", 0x00000801, [edid("E")])),
               (ma / "Host.esp", _esp([group("MISC", [record("MISC", 0x00000801, [edid("H")])]), group("REFR", refs)], ("Skyrim.esm",)))))
        self._pl(("Early.esp", "Host.esp"))
        l4 = lambda **k: relief.apply_layer4(ctx, force=True, spec_count=700_000, **k)
        with _po(relief, "ESMIFY_MIN_REFS", 5): r1 = l4()
        at(any(s["plugin"] == "Host.esp" and s["reason"] == "ESMIFY_ORDER_CONFLICT" for s in r1["skipped"]))
        put(ma / "Prior.esm", _rec("MISC", 0x00000801, [edid("P")], fl=1))
        self._pl(("Prior.esm", "Host.esp"))
        h_orig, pl_orig, lo_orig = rbytes(ma / "Host.esp"), rtxt(self.pf("plugins.txt")), rtxt(self.pf("loadorder.txt"))
        with _po(relief, "ESMIFY_MIN_REFS", 5): r2 = l4(loot_fn=lambda c: self._pl(("Host.esp", "Prior.esm")))
        at(r2["status"] == "ROLLED_BACK" and "ESMIFY_ORDER_CONFLICT" in r2["reason"]
           and (rbytes(ma / "Host.esp"), rtxt(self.pf("plugins.txt")), rtxt(self.pf("loadorder.txt"))) == (h_orig, pl_orig, lo_orig))
        with _po(relief, "ESMIFY_MIN_REFS", 5), _po(relief, "count_refs", return_value={"spec_count": 700_000}):
            r3 = l4()
        at(r3["status"] == "ROLLED_BACK" and "REF_COUNT_NOT_REDUCED" in r3["reason"] and rbytes(ma / "Host.esp") == h_orig)

    def test_g08_g09_auto_l4_external_stash_dual_bsa_tier14b_bsarch_and_rollback(self):
        ctx = self.ctx
        ma = self.mod_a
        pf = self.pf
        pk_f = lambda **k: relief.pack_loose_asset_packs(ctx, force=True, **k)
        rr_f = lambda: relief.restore_relief(ctx, layer=3)
        put(ma / "A.esp", _rec("MISC", 0x01000801))
        for no_e, want in ((False, True), (True, False)):
            ctx.no_esmify, ctx.pack_assets, ctx._in_go_sort = no_e, True, True
            snaps = []
            with _po(relief, "count_refs", return_value={"spec_count": 660_000}), \
                 _po(relief, "apply_layer4", return_value={"status": "NO_CANDIDATES"}) as m4, _po(relief, "pack_loose_asset_packs") as mp_:
                st.capacity(ctx, fix=True, snapshot_fn=snaps.append)
            ae((want, False, 1 if want else 0), (m4.called, mp_.called, len(snaps)))
        go = _NS(ctx=ctx, retexture=False)
        ctx._go_report, ctx.no_pack_assets = {}, False
        with _po(relief, "pack_loose_asset_packs", return_value={"status": "NO_ELIGIBLE_ASSETS", "packs": []}): modops.go_asset_pack(go)
        af(go.retexture)
        with _po(relief, "pack_loose_asset_packs", return_value={"status": "PACKED", "packs": [{}]}) as mp_: modops.go_asset_pack(go)
        at(mp_.called and go.retexture)
        ctx.no_pack_assets = True
        with _po(relief, "pack_loose_asset_packs") as mp2: modops.go_asset_pack(go)
        af(mp2.called)
        nif_b = b"Gamebryo\x00" + b"N" * 32
        dds_b = b"DDS " + b"D" * 128
        _puts(((ma / "meshes/foo/item.nif", nif_b), (ma / "textures/foo/item.dds", dds_b),
               (self.game / "Data/meshes/foo/van.nif", b"VAN"), (ma / "meshes/foo/van.nif", b"MOD"),
               (pf("modlist.txt"), "# Generated by MO2\n+ModOps - CHT Fill\n+ModA\n")))
        for bad_s in (self.mo2 / "mods/bad", self.mo2):
            with self.assertRaisesRegex(ValueError, "STASH_INSIDE_MODS_FORBIDDEN"): pk_f(stash_dir=bad_s)
        res = pk_f()
        pk = res["packs"][0]
        pdir = self.mp(relief._PACK_MOD)
        ml = rtxt(pf("modlist.txt")).splitlines()
        tx = relief.load_tx_log(ctx)["transactions"][-1]
        ae(("PACKED", "ModOps - Asset Pack 1.bsa", "ModOps - Asset Pack 1 - Textures.bsa", True),
           (res["status"], pk["bsa"], pk["textures_bsa"], (ma / "meshes/foo/van.nif").is_file()))
        at(ml[0].startswith("#") and ml.index("+ModOps - CHT Fill") < ml.index("+" + relief._PACK_MOD) < ml.index("+ModA")
           and all(sf["stash"].startswith("modops/relief-stash/") for sf in tx["stashed_files"]) and not (ma / "meshes/foo/item.nif").exists())
        ae(("RESTORED", nif_b, dds_b, False, False, False, False), (rr_f()["status"], rbytes(ma / "meshes/foo/item.nif"),
            rbytes(ma / "textures/foo/item.dds"), (pdir / pk["textures_bsa"]).exists(), (pdir / pk["bsa"]).exists(),
            (pdir / pk["esl"]).exists(), "+" + relief._PACK_MOD in rtxt(pf("modlist.txt")).splitlines()))
        put(fb := self.mo2.parent / "BSArch.exe", b"MZ")
        ctx.bsarch_exe = str(fb)
        cmds = []
        def frun(argv, **kw):
            cmds.append(argv)
            sd = Path(argv[2])
            relief.write_bsa_v105(Path(argv[3]), [(str(q.relative_to(sd)).replace("\\", "/"), rbytes(q)) for q in sd.rglob("*") if q.is_file()])
            return _NS(returncode=0)
        with _po(relief, "run_hidden", side_effect=frun): pk_f()
        at(len(cmds) == 2 and all("-sse" in c and "-z" in c for c in cmds))
        rr_f()
        for rel in ("meshes/foo/item.nif", "textures/foo/item.dds"): (ma / rel).unlink()
        _puts(((ma / "sound/fx/hit.wav", b"RIFF" + b"\x00" * 32), (ma / "meshes/foo/mix.nif", nif_b)))
        cmds.clear()
        with _po(relief, "run_hidden", side_effect=frun): pk_f()
        at(len(cmds) == 1 and "-sse" in cmds[0] and "-z" not in cmds[0])
        rr_f()
        for rel in ("sound/fx/hit.wav", "meshes/foo/mix.nif", "meshes/foo/van.nif"): (ma / rel).unlink()
        (self.game / "Data/meshes/foo/van.nif").unlink()
        ctx.bsarch_exe = None
        _puts(((ma / "meshes/foo/a.nif", nif_b), (ma / "meshes/foo/b.nif", nif_b + b"2")))
        rmv = relief._move_stash
        cnt = [0]
        def fail2(s, d):
            cnt[0] += 1
            if cnt[0] == 2: raise OSError("disk full")
            return rmv(s, d)
        with _po(relief, "_move_stash", side_effect=fail2), self.assertRaises(OSError): pk_f()
        ae((nif_b, nif_b + b"2", False, []), (rbytes(ma / "meshes/foo/a.nif"), rbytes(ma / "meshes/foo/b.nif"),
            (pdir / "ModOps - Asset Pack 1.esp").exists(), [q for q in (self.mo2 / "modops/relief-stash").rglob("*") if q.is_file()]))
        # R2 a3a/a3b regressions: _move_stash RO dst, overwrite L1 round-trip, _rb_flips backup preservation, L1 vs L3/L4 guard, NTFS mtime skew
        ro_src, ro_dst = self.mo2.parent / "ro_s.bin", self.mo2.parent / "ro_d.bin"
        _puts(((ro_src, b"new"), (ro_dst, b"old")))
        relief.os.chmod(ro_dst, 0o444)
        relief._move_stash(ro_src, ro_dst)
        ae((b"new", False), (rbytes(ro_dst), ro_src.exists()))
        ov_p = self.mo2 / "overwrite/Ov.esp"
        ov_b = _rec("MISC", 0x01000801)
        put(ov_p, ov_b)
        put(pf("modlist.txt"), "+ModA\n")
        self._pl(("Ov.esp",))
        flg_o, skp_o, t_ov = relief.apply_layer1(ctx, [{"plugin": "Ov.esp", "mod": "overwrite"}], engine_fixes={"bESLCellLoadBug": True})
        ae((["Ov.esp"], []), (flg_o, skp_o))
        ae(("DRY_RUN", ["Ov.esp"]), (relief.restore_relief(ctx, tx_id=t_ov, dry_run=True)["status"], relief.restore_relief(ctx, tx_id=t_ov, dry_run=True)["restored_plugins"]))
        t_l3c = relief.record_tx(ctx, 3, "l3_merge", [], created_plugins=["ModA/Ov.esp"])
        with self.assertRaisesRegex(ValueError, "RELIEF_HIGHER_LAYER_ACTIVE"): relief.mark_plugin_restored(ctx, "Ov.esp", layer=1)
        at((self.mo2 / "overwrite/.modops-relief/Ov.esp.L1.orig").is_file())
        relief.restore_relief(ctx, tx_id=t_l3c)
        ae(("RESTORED", ov_b, False, "RESTORED"), (relief.restore_relief(ctx, tx_id=t_ov)["status"], rbytes(ov_p),
            (self.mo2 / "overwrite/.modops-relief/Ov.esp.L1.orig").exists(), rjson(self.mo2 / "overwrite/.modops-relief/Ov.esp.L1.json")["status"]))
        bp_keep = self.mo2.parent / "keep.L1.orig"
        put(bp_keep, b"bak")
        with _po(relief, "_arb", side_effect=OSError("ENOSPC")): relief._rb_flips([(ov_p, ov_b, bp_keep)])
        at(bp_keep.is_file())
        cp_rec = self.mp("ModOps - Conflict Patch/.modops-generate.json")
        put(cp_rec, "{}")
        relief.os.utime(cp_rec, (100.0, 100.0))
        t_inv = relief.record_tx(ctx, 2, "l2_compact", [], invalidated=("ModOps - Conflict Patch.esp",))
        ae(["ModOps - Conflict Patch.esp"], relief.pending_invalidations(ctx))
        at(bool(relief.invalidate_step6_receipts(ctx)) and not cp_rec.exists())
        put(cp_rec, '{"ok":true}')
        relief.os.utime(cp_rec, (100.0, 100.0))
        ae(([], [], True), (relief.pending_invalidations(ctx), relief.invalidate_step6_receipts(ctx), cp_rec.is_file()))
        relief.restore_relief(ctx, tx_id=t_inv)

    def test_g11a_to_g17a_and_live_purple_gate_wiring(self):
        ctx = self.ctx
        base = self.mo2.parent
        stab_s = rtxt(ROOT / "tools/modops_stability.py")
        at("2-0-6-0" not in stab_s and "CS 2.0.6" not in stab_s and "mo2.resolve()" not in rtxt(ROOT / "tools/modops_mcm.py"))
        ctx._go_report = {}
        ov_c = []
        wjson(ctx.catalogue, jl(
            '{"schema":"modops.catalogue.v1","entries":[],"scale":{"texture_tiers":'
            '{"4K":{"min_vram_gib":20,"min_display_height":2160},"2K":{"min_vram_gib":10}}}}'))
        hw8 = jl('{"vram_bytes":8589934592,"display_width":1920,"display_height":1080,"gpu_name":"RTX 4060"}')
        with _P("modops_stability.planning_hardware", return_value=hw8), \
             _P("modops_size.maybe_build_vram_overlay", create=True, side_effect=lambda c, p: (ov_c.append(p), {"status": "BUILT"})[1]):
            modops.go_texture_tier(ctx, [])
        at(len(ov_c) == 1 and ov_c[0]["vram_gb"] == 8 and ctx._go_report["vram_overlay"]["status"] == "BUILT")
        lm = base / ("a" * 50) / ("b" * 50) / "MO2"
        md(lm)
        jc = []
        j_tgt = Path((base.drive or "C:") + "\\DBW_TJ")
        b = boot.Bootstrap(base, ops=_NS(steam_roots=lambda: [], documents=lambda: base / "Docs", writable=lambda _: True,
                                         runtime_version=lambda _: "1.7.104.0", create_junction=lambda j, t: jc.append((j, t))))
        put(self.game / "SkyrimSE.exe", b"MZ")
        wjson(base / "config/local-settings.json", dict(game_root=str(self.game), mo2_root=str(lm),
                                                        ini_dir=str(base / "ini"), backup_dir=str(base / "bak")))
        with _po(boot, "check_install_path_budget", return_value=dict(ok=False, recommended_junction=str(j_tgt), max_file_path=280, max_parent_dir_path=260)), \
             _po(boot.os.path, "lexists", return_value=False), _po(b, "ensure_files"):
            at(b.discover() and len(jc) == 1 and str(b.context.mo2) == str(j_tgt))
        es = jl('[{"name":"M1","kind":"nexus","modid":100,"fileid":1,"archive":"m1.7z","file_name":"m1.7z"},'
                '{"name":"M2","kind":"nexus","modid":100,"fileid":2,"archive":"m2.7z","file_name":"m2.7z"},'
                '{"name":"M3","kind":"nexus","modid":200,"fileid":3,"archive":"m3.7z","file_name":"m3.7z"}]')
        mh = []
        with _P("modops_sources.match_mirror_entry", create=True,
                side_effect=lambda e, ms, **kw: (mh.append((e["fileid"], kw.get("shared_modid"))), None)[1]), \
             _P("modops_sources.all_direct_mirrors", return_value=[]), \
             _P.multiple(modops, resolve_nexus=lambda *a, **k: {}, read_catalogue=lambda *_: es):
            modops.acquire(ctx, es, wait_seconds=0, force=True)
        ae([(1, True), (2, True), (3, False)], mh)
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"):
            modops.normalized_exclusions({"exclude_files": "SKSE/Plugins/bad.dll"})
        xml = ('<config><installSteps><installStep name="S1"><optionalFileGroups><group name="G1" type="SelectExactlyOne">'
               '<plugins><plugin name="OptA"><files><file source="A.esp" destination="A.esp"/></files></plugin>'
               '<plugin name="OptB"><files><file source="A.esp" destination="A.esp"/></files></plugin>'
               '</plugins></group></optionalFileGroups></installStep></installSteps></config>')
        put(arc := base / "dl/f.zip", _zip_b({"fomod/ModuleConfig.xml": xml, "A.esp": b"TES4"}))
        with zipfile.ZipFile(arc) as zf: zf.extractall(stage := base / "stage")
        rules, ent = jl('{"fomod_plugins":{"FMod":["Missing.esp"]}}'), jl('{"name":"FMod","kind":"nexus","added_by_owner":true,"plugins":["Missing.esp"]}')
        with self.assertRaisesRegex(modops.ModopsError, "FOMOD_MISSING_WANTED_PLUGINS"): modops.assemble_fomod(stage, base / "d1", rules, ent)
        ad = []
        modops.assemble_fomod(stage, base / "d2", rules, {**ent, "allow_missing_fomod_plugins": True}, auto_defaulted=ad)
        ae("OptA", ad[0]["picked"])
        seen = []
        go_i = _NS(ctx=ctx, args=_NS(wait_seconds=0, force=False), requirements={"fallback": True}, progressive=False, deferred={}, touched=[], payload=None,
                   waiting_parents=[], entries=jl('[{"name":"Hub","kind":"nexus","category":"Patches","patch_for":["CoreA"]},'
                                                  '{"name":"CoreA","kind":"nexus","category":"Core"}]'))
        def _acq(c, es_, **kw):
            seen.extend(e["name"] for e in es_)
            raise RuntimeError("stop")
        with _P.multiple(modops, requires_install=lambda *_: True, ensure_skse=_D, ensure_engine_part2=_D, acquire=_acq), \
             _po(modops.modops_first_run, "install", return_value=jl('{"status":"OK","sha256":"0"}')):
            try: modops.go_install(go_i)
            except RuntimeError: pass
        ae(["CoreA", "Hub"], seen[:2])
        ska = []
        for oc, pgp, dp, sm, wg in ((0, 0, 0, 5, "PASS"), (3, 0, 0, 5, "FAIL"), (0, 2, 0, 5, "FAIL"), (0, 0, 1, 5, "FAIL"), (0, 0, 0, 0, "FAIL")):
            tqa = lambda c, e, _sm=sm, **kw: (ska.append(kw.get("skip_if_unchanged")), jl(
                f'{{"schema":"modops.textures.v2","rows":[],"purple_count":0,"missing_mesh_count":2,"scanned_meshes":{_sm},"cache_misses":0}}'))[1]
            pg_r = jl(f'{{"status":"FAIL","purple_outside_allowlist":{oc},"pgpatcher_purple":{pgp},"dyndolod_purple":{dp}}}')
            with _P.multiple(vfs, texture_qa=tqa, purple_gate=lambda *_: pg_r, texture_summary=lambda *_: "", gate_line=lambda *_: ""):
                ae(wg, modops.run_texture_qa(ctx, [], skip_if_unchanged=True)["purple_gate"])
        ae([True] * 5, ska)
        ctx._go_report = jl('{"mode":"VERIFY","startup":{"status":"PASS"},"ime":{},"prune":{}}')
        ctx._go_launch_budget = _NS(launch_attempts=1, retry=None, game_pids={1}, wer_clones=[])
        uc, fw = [], jl('{"status":"PASS","reason":"WORLD_PASS","startup":{"status":"PASS"},"profile_restored":true,"game_closed":true,"evidence":{}}')
        import modops_worldqa as wq
        with _po(wq, "run_go_game_unified", create=True, side_effect=lambda c, a, e, **kw: (uc.append(kw), fw)[1]), \
             _P.multiple(wq, advisor_wanted=lambda *a: False, attempt_chain=lambda *a: "1", advisor_line=lambda *a: ""), _po(modops, "prune"):
            ae(0, modops.run_one_game_stage(ctx, _NS(launch_timeout=60, save_check=False, _smoke=False), []))
        at(len(uc) == 1 and uc[0]["callbacks"]["world"] is True and uc[0]["callbacks"]["tour"] is True and ctx._go_report["unified_session_done"] is True)
        go_g = _NS(ctx=ctx)
        with _P.multiple(modops, go_c1=mock.Mock(side_effect=AssertionError("skip")), e3_last_step=mock.Mock(side_effect=AssertionError("skip"))):
            modops.go_quality(go_g)
            modops.go_new_game(go_g)
        ctx._go_report["unified_e3_done"] = False
        e3_called = []
        with _po(modops, "e3_last_step", side_effect=lambda c, x: e3_called.append(x)): modops.go_new_game(go_g)
        ae([0], e3_called)
        ctx._go_report = jl('{"mode":"VERIFY","startup":{"status":"PASS"},"ime":{},"prune":{}}')
        fw_fail = jl('{"status":"FAIL","reason":"WORLD_FAIL","startup":{"status":"PASS"},"profile_restored":true,"game_closed":true,"evidence":{}}')
        with _po(wq, "run_go_game_unified", create=True, return_value=fw_fail), \
             _P.multiple(wq, advisor_wanted=lambda *a: False, attempt_chain=lambda *a: "1", advisor_line=lambda *a: ""):
            ae(1, modops.run_one_game_stage(ctx, _NS(launch_timeout=60, save_check=False, _smoke=False), []))
        af(ctx._go_report.get("unified_session_done"))
        ctx._go_report = {"mode": "BOOT_ONLY"}
        modops.go_first_start(go_g)
        at(ctx._go_report["first_start_skipped"] is True)


class V1113aFaceForwardPartitionTests(_FFBase):
    def test_g10_partition_parity_pre_cht_and_fail_closed(self):
        steps = [k for k, _ in modops.GO_BUILD]
        at(steps.index("face_forward") < steps.index("cht_fill"))
        self.skyrim = {NPC + i: npc(edid=f"Npc{i}") for i in range(4)}
        self.write_game()
        put(self.mods / "Donor/D.esp", _esp([group("NPC_", [
            record("NPC_", NPC + i, [sub(t, p) for t, p in npc(face_ftst=0x01000800 + i, edid=f"Npc{i}")]) for i in range(3)
        ])], ("Skyrim.esm",)))
        for i in range(3):
            _puts(((self.mods / "Donor" / facegeom("skyrim.esm", NPC + i), b"NIF"),
                   (self.mods / "Donor" / f"textures/actors/character/facegendata/facetint/skyrim.esm/{NPC + i:08x}.dds", b"DDS")))
            write_plugin(self.mods / f"M{i}/M{i}.esp", ["Skyrim.esm"], {b"NPC_": {NPC + i: npc(face_ftst=768, edid=f"Npc{i}")}})
        put(self.mods / "Donor" / facegeom("skyrim.esm", NPC + 3), b"NIF")
        mo2 = self.base / "mo2"
        md(mo2 / "mods")
        md(mo2 / "profiles/P")
        st_p = mo2 / "profiles/P/modops-faceforward.json"
        cl = dict(mods_dir=self.mods, mods_lowest_first=jl('["Donor","M0","M1","M2"]'), game_data=self.game,
                  plugin_names=jl('["Skyrim.esm","D.esp","M0.esp","M1.esp","M2.esp"]'), forbid_cht_master=True)
        run_ff = lambda mm, c=cl, keep_st=False: (None if keep_st else st_p.unlink(missing_ok=True), ff.run(c, mo2, st_p, max_masters=mm, partition=True))[1]
        r3 = run_ff(3)
        r2 = run_ff(4, keep_st=True)
        ff_dir = mo2 / "mods" / ff.MOD
        p2_b = rbytes(ff_dir / "ModOps - Face Forward 2.esp")
        p2_t4 = ff.read_tes4(io.BytesIO(p2_b), len(p2_b))
        ae(("GENERATED", 3, jl('["ModOps - Face Forward.esp","ModOps - Face Forward 2.esp","ModOps - Face Forward 3.esp"]'),
            "GENERATED", 3, jl('["ModOps - Face Forward.esp","ModOps - Face Forward 2.esp"]'),
            True, True, False, True, True),
           (r3["status"], len(r3["npcs"]), r3["plugins"], r2["status"], len(r2["npcs"]), r2["plugins"],
            (ff_dir / "ModOps - Face Forward.esp").is_file(), (ff_dir / "ModOps - Face Forward 2.esp").is_file(),
            (ff_dir / "ModOps - Face Forward 3.esp").exists(), bool(p2_t4["flags"] & 512), "D.esp" in p2_t4["masters"]))
        at(any(m["npc"].endswith(f"{NPC + 3:08x}") and m["has_nif"] and not m["has_dds"] for m in r2["facegen_parity_mismatches"]))
        write_plugin(self.mods / "CHT/ModOps - CHT Fill.esp", ["Skyrim.esm"], {b"NPC_": {NPC: npc(face_ftst=768, edid="Npc0")}})
        bad_c = run_ff(10, {**cl, "mods_lowest_first": ["Donor", "CHT"], "plugin_names": ["Skyrim.esm", "D.esp", "ModOps - CHT Fill.esp"]})
        at(bad_c["status"] == "VALIDATION_FAILED" and any("CHT_FILL_MASTER_FORBIDDEN" in p for p in bad_c["problems"])
           and (ff_dir / "ModOps - Face Forward.esp").is_file() and (ff_dir / "ModOps - Face Forward 2.esp").is_file())
        bad = run_ff(1)
        at(bad["status"] == "UNFIXABLE" and any("MORE_THAN_" in r for _, r in bad["unfixed"]))
        # R2 a5-carbon regressions: _strings without .roots, single_plugin limit reason + non-opaque priority, validate Skip/localized fail-closed, stale partition kept on RECEIPT write failure
        loc_p = self.mods / "Loc/Loc.esp"
        put(loc_p, _esp([], ("Skyrim.esm",), fl=0x80))
        ae(False, ff._strings(_NS(plugins={"Loc.esp": loc_p}), "Loc.esp"))
        r2_re = run_ff(4)
        ae(2, len(r2_re["plugins"]))
        with _po(ff, "write_json", side_effect=OSError("receipt write fail")), self.assertRaises(OSError):
            run_ff(10, keep_st=True)
        at((ff_dir / "ModOps - Face Forward 2.esp").is_file() and (ff_dir / ff.RECEIPT).is_file())
        m_load = ff._load_order(cl)
        fl_m = ff.detect(m_load)
        _, _, sk_lim = ff.build(m_load, fl_m, max_masters=3)
        at(any(r == "MORE_THAN_3_MASTERS" for _, r in sk_lim))
        with _po(ff, "_decode", side_effect=ff._con_Skip("BAD_FACE")), _po(ff, "_strings", return_value=False):
            vp = ff.validate(ff_dir / "ModOps - Face Forward.esp", m_load, [(fl_m[0][0], fl_m[0][1], fl_m[0][2])], fl_m)
        at(any(p.startswith("FACE_CHANGED ") for p in vp) and any(p.startswith("NON_FACE_CHANGED ") for p in vp))
        # R3 a5-carbon regression: self-unsatisfiable opaque key_1 must not poison buckets[0] and drop fixable opaque key_2 in single_plugin=True
        write_plugin(self.mods / "Early/Early.esm", ["Skyrim.esm"], {b"HDPT": {0x01000900: [(b"EDID", b"EarlyHair\x00"), (b"MODL", b"e.nif\x00"), (b"PNAM", struct.pack("<I", 1))]}})
        write_plugin(self.mods / "DonorOp/DonorOp.esp", ["Skyrim.esm", "Early.esm"], {b"NPC_": {
            NPC: npc(face_ftst=0x777, parts=(0x01000900,), edid="Op1"),
            NPC + 1: npc(face_ftst=0x777, parts=(0x211,), edid="Op2"),
        }})
        for i, tag in ((0, b"EarlyHair"), (1, b"NIF")):
            _puts(((self.mods / "DonorOp" / facegeom("skyrim.esm", NPC + i), tag),
                   (self.mods / "DonorOp" / f"textures/actors/character/facegendata/facetint/skyrim.esm/{NPC + i:08x}.dds", b"DDS")))
        write_plugin(self.mods / "WinOp/WinOp.esp", ["Skyrim.esm"], {b"NPC_": {
            NPC: npc(face_ftst=768, edid="Op1") + [(b"ZZZZ", b"\x01\x02\x03\x04")],
            NPC + 1: npc(face_ftst=768, edid="Op2") + [(b"ZZZZ", b"\x01\x02\x03\x04")],
        }})
        cl_op = dict(mods_dir=self.mods, mods_lowest_first=["Early", "DonorOp", "WinOp"], game_data=self.game,
                     plugin_names=["Skyrim.esm", "Early.esm", "DonorOp.esp", "WinOp.esp"])
        m_op = ff._load_order(cl_op)
        fl_op = ff.detect(m_op)
        blob_op, kept_op, sk_op = ff.build(m_op, fl_op)
        k1, k2 = ("skyrim.esm", f"{NPC:08x}"), ("skyrim.esm", f"{NPC + 1:08x}")
        at(bool(blob_op) and [k for k, _, _ in kept_op] == [k2] and any(k == k1 and "UNKNOWN_LAYOUT" in r for k, r in sk_op))
        out_op = self.base / "op_single.esp"
        put(out_op, blob_op)
        ae([], ff.validate(out_op, m_op, kept_op, fl_op))
        st_op = mo2 / "profiles/P/modops-ff-op.json"
        rm_op = ff.run(cl_op, mo2, st_op, partition=False)
        ae(("GENERATED", [f"skyrim.esm:{NPC + 1:08x}"], [ff.PLUGIN]), (rm_op["status"], rm_op["npcs"], rm_op["plugins"]))
        at(any(k == f"skyrim.esm:{NPC:08x}" and r for k, r in rm_op["unfixed"]))

    def test_g11_facegen_parity_preindexed_scandir_and_perf(self):
        r0, r1, r_err, r_none = self.base / "fg_r0", self.base / "fg_r1", self.base / "fg_err", self.base / "fg_missing"
        # Mixed-case master folders and filenames across multiple roots
        _puts((
            (r0 / "meshes/actors/character/facegendata/facegeom/Skyrim.ESM/00001000.NIF", b"NIF"),
            (r1 / "textures/actors/character/facegendata/facetint/SKYRIM.esm/00001000.DDS", b"DDS"),
            (r0 / "meshes/actors/character/facegendata/facegeom/Skyrim.ESM/00001001.NIF", b"NIF"),
            (r1 / "textures/actors/character/facegendata/facetint/Skyrim.esm/00001002.dds", b"DDS"),
            (r0 / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00001003.nif", b"NIF"),
            (r0 / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00001004.nif", b"NIF"),
            (r_err / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00001002.nif", b"NIF"),
        ))
        ks = [("skyrim.esm", f"{0x1000 + i:08x}") for i in range(5)]
        recs = {"Skyrim.esm": {k: {"templated": (i == 4)} for i, k in enumerate(ks)}}
        prov = lambda kind, k: kind == "tint" and k == ks[3]
        model = _NS(records=recs, plugins={}, winner=lambda k: "Skyrim.esm", roots=[r0, r1, r_none], provider=prov)
        got = ff.facegen_parity(model)
        # Verify exact case-folded parity across roots (Windows/POSIX portable oracle)
        on_disk = {p.relative_to(r).as_posix().casefold() for r in model.roots if r.is_dir() for p in r.rglob("*") if p.is_file()}
        expected = []
        for k in sorted(ks):
            if recs["Skyrim.esm"][k]["templated"]:
                continue
            nr, dr = ff._fg_k(model, k)
            hn = bool(prov("geom", k)) or nr.casefold() in on_disk
            hd = bool(prov("tint", k)) or dr.casefold() in on_disk
            if hn != hd:
                expected.append({"npc": ff._fmt(k), "winner": "Skyrim.esm", "nif": nr, "dds": dr, "has_nif": hn, "has_dds": hd})
        ae(expected, got)
        ae([("skyrim.esm:00001001", True, False), ("skyrim.esm:00001002", False, True)],
           [(m["npc"], m["has_nif"], m["has_dds"]) for m in got])
        # Negative: OSError during scandir on an inaccessible root is handled cleanly without crashing
        real_scandir = ff.os.scandir
        def _flaky_scandir(p):
            if "fg_err" in str(p):
                raise PermissionError("access denied")
            return real_scandir(p)
        model_err = _NS(records=recs, plugins={}, winner=lambda k: "Skyrim.esm", roots=[r_err, r0, r1], provider=prov)
        with _po(ff.os, "scandir", side_effect=_flaky_scandir):
            ae(expected, ff.facegen_parity(model_err))
        # Performance: 500 synthetic roots x 1,000 NPC keys must finish well within 1.5s even under 16-core CI load
        perf_base = self.base / "fg_perf"
        roots_500 = [perf_base / f"m{i:03d}" for i in range(500)]
        for r in roots_500:
            md(r)
        put(roots_500[0] / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00002000.nif", b"NIF")
        put(roots_500[1] / "textures/actors/character/facegendata/facetint/skyrim.esm/00002000.dds", b"DDS")
        put(roots_500[2] / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00002001.nif", b"NIF")
        perf_ks = [("skyrim.esm", f"{0x2000 + i:08x}") for i in range(1000)]
        perf_model = _NS(
            records={"Skyrim.esm": {k: {"templated": False} for k in perf_ks}},
            plugins={}, winner=lambda k: "Skyrim.esm", roots=roots_500, provider=None,
        )
        t0 = time.perf_counter()
        perf_out = ff.facegen_parity(perf_model)
        dt = time.perf_counter() - t0
        ae([("skyrim.esm:00002001", True, False)], [(m["npc"], m["has_nif"], m["has_dds"]) for m in perf_out])
        self.assertLess(dt, 1.5, f"facegen_parity took {dt:.4f}s across 500 roots x 1000 NPCs")


if __name__ == "__main__":
    unittest.main()
