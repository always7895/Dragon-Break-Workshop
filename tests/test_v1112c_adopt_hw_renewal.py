import ctypes, json, os, re as _re, struct, tempfile, unittest, zlib
from pathlib import Path
from types import SimpleNamespace as _NS
from fixture import FakeMO2, ROOT, ae, af, ain, at, md, pn, po, put, rjson, wjson
from _helpers import plugin_bytes as _pb
import modops, modops_adopt as adopt, modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw
import modops_selfupdate as su, modops_shared as sh, modops_size as size, modops_sort as sort, modops_sources as src, modops_stability as st, modops_win32 as w32

GIB = 1 << 30
_T_D = tempfile.TemporaryDirectory
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_puts = lambda root, pairs: [put(root / r, b) for r, b in pairs]
_p_dds = lambda w=4096, h=4096, **k: size.parse_dds_header(_make_dds(w, h, **k))
_v17 = lambda _: "1.7.104.0"


def _aerr(tc, code, fn):
    with tc.assertRaises(adopt.AdoptError) as cm: fn()
    ae(code, cm.exception.code)


def _mk_tc(calls, bad=None, chk=None):
    def _run(cmd, timeout=300):
        calls.append(cmd)
        if bad and cmd[-1].endswith(bad): return _NS(returncode=1, stdout="", stderr="corrupt")
        od = Path(cmd[cmd.index("-o") + 1])
        if chk: chk(od)
        put(od / Path(cmd[-1]).name, _make_dds(2048, 2048, dxgi_fmt=98))
        return _NS(returncode=0, stdout="", stderr="")
    return _run


def _lz4_literal_block(payload):
    if (n := len(payload)) < 15: return bytes([n << 4]) + payload
    extra, rem = bytearray(), n - 15
    while rem >= 255:
        extra.append(255)
        rem -= 255
    return bytes([0xF0]) + bytes(extra) + bytes([rem]) + payload


def _make_ess(regular, light=(), *, comp=2, version=12, form_ver=78, shot=(2, 2)):
    w_s = lambda s: struct.pack("<H", len(b := s.encode("utf-8"))) + b
    pinfo = bytearray([len(regular)]) + b"".join(map(w_s, regular))
    if form_ver >= 78: pinfo += struct.pack("<H", len(light)) + b"".join(map(w_s, light))
    body = struct.pack("<BI", form_ver, len(pinfo)) + bytes(pinfo) + b"\x00" * 16
    hdr = struct.pack("<I", version) + b"\x00" * 12 + struct.pack("<IIH", shot[0], shot[1], comp)
    shot_b = b"\x7f" * ((4 if version >= 12 else 3) * shot[0] * shot[1])
    if comp == 0: packed = body
    elif comp in (1, 2):
        pk = zlib.compress(body) if comp == 1 else _lz4_literal_block(body)
        packed = struct.pack("<II", len(body), len(pk)) + pk
    else: packed = struct.pack("<II", len(body), 4) + b"BAD!"
    return b"TESV_SAVEGAME" + struct.pack("<I", len(hdr)) + hdr + shot_b + packed


def _make_dds(w, h, *, fourcc=b"DX10", dxgi_fmt=98, res_dim=3, misc_flag=0, caps2=0, pf_flags=0x4):
    hdr = bytearray(128)
    hdr[0:4], hdr[84:88] = b"DDS ", fourcc
    for off, fmt, vals in ((4, "<I", (124,)), (12, "<III", (h, w, 0)), (28, "<I", (1,)), (76, "<II", (32, pf_flags)), (112, "<I", (caps2,))):
        struct.pack_into(fmt, hdr, off, *vals)
    if fourcc == b"DX10": hdr += struct.pack("<IIIII", dxgi_fmt, res_dim, misc_flag, 1, 0)
    return bytes(hdr) + b"\x00" * 16


# 17 GPUs: (desc, vendor_id, device_id, raw_vram_gib, ram_gb, exp_upscale, exp_fg, exp_trp)
GPU_MATRIX = (
    ("NVIDIA GeForce RTX 5090", 0x10DE, 0x2B85, 31.5, 192, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 5080", 0x10DE, 0x2C02, 15.7, 64, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 5070 Ti", 0x10DE, 0x2C05, 15.7, 32, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 5070", 0x10DE, 0x2F04, 11.7, 32, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 4090", 0x10DE, 0x2684, 23.6, 64, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 4080 SUPER", 0x10DE, 0x2702, 15.7, 32, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 4070 SUPER", 0x10DE, 0x2783, 11.7, 32, "dlss", "dlss_g", True),
    ("NVIDIA GeForce RTX 4060", 0x10DE, 0x2882, 7.75, 16, "dlss", "dlss_g", False),
    ("NVIDIA GeForce RTX 3090", 0x10DE, 0x2204, 23.6, 64, "dlss", "fsr_fg", False),
    ("NVIDIA GeForce RTX 3080", 0x10DE, 0x2206, 9.75, 32, "dlss", "fsr_fg", False),
    ("NVIDIA GeForce RTX 3060", 0x10DE, 0x2504, 11.7, 32, "dlss", "fsr_fg", False),
    ("NVIDIA GeForce RTX 2060", 0x10DE, 0x1F08, 5.45, 16, "dlss", "fsr_fg", False),
    ("NVIDIA GeForce GTX 1660", 0x10DE, 0x2184, 5.75, 16, "fsr", "fsr_fg", False),
    ("AMD Radeon RX 7900 XTX", 0x1002, 0x744C, 23.6, 64, "fsr", "fsr_fg", False),
    ("AMD Radeon RX 7800 XT", 0x1002, 0x747E, 15.7, 32, "fsr", "fsr_fg", False),
    ("Intel(R) Arc(TM) B580 Graphics", 0x8086, 0xE20B, 11.7, 32, "xess", "fsr_fg", False),
    ("Intel(R) Arc(TM) A770 Graphics", 0x8086, 0x56A0, 15.7, 32, "xess", "fsr_fg", False),
)


class HardwarePolicyMatrix(FakeMO2, unittest.TestCase):
    def test_17_gpus_x_4_res_x_color_x_vrr_and_cs_trp_mutex(self):
        basic = _D("description vendor_id device_id vram_bytes flags luid", "Microsoft Basic Render Driver", 0x1414, 0x008C, 64 * GIB, 2, [0, 99])
        colors = (
            (_D("advanced_color_enabled wide_color_enforced hdr_active", False, False, False), False),
            (_D("advanced_color_enabled wide_color_enforced peak_nits sdr_white_nits", True, False, 1000.0, 203.2), True),
            (_D("advanced_color_enabled wide_color_enforced peak_nits sdr_white_nits", True, True, 1000.0, 203.2), False),
        )
        checked = 0
        for desc, vid, did, vgb, rgb, up_n, fg_f, exp_t in GPU_MATRIX:
            ad = _D("description vendor_id device_id vram_bytes flags luid", desc, vid, did, int(vgb * GIB), 0, [0, 1])
            for w, h in ((1920, 1080), (2560, 1440), (3840, 2160), (3440, 1440)):
                for cdict, exp_hdr in colors:
                    for hz, vrr in ((60, False), (240, True)):
                        pol = hw.hardware_policy({"adapters": [basic, ad], "display": {"width": w, "height": h, "refresh_hz": hz, "vrr": vrr, **cdict},
                                                  "system": {"ram_bytes": int(rgb * GIB), "storage_hdd": False}})
                        checked += 1
                        ae((up_n, fg_f, exp_t, exp_hdr, not pol["trp_suppressed"], "trp" if exp_t else "cs", w == 3440),
                           (pol["upscale_name"], pol["fg_family"], pol["trp_eligible"], pol["hdr10_active"],
                            pol["trp_enabled"], pol["upscaler_owner"], pol["ultrawide_patches"]))
                        at(not (pol["trp_enabled"] and pol["cs_upscaler_enabled"]) and 0.0 < pol["usable_tex_vram_gb"] < vgb)
                        if exp_hdr: ae((1000.0, 203.2), (pol["peak_nits"], pol["sdr_white_nits"]))
        ae(17 * 4 * 3 * 2, checked)

    def test_edid_clamp_acm_helper_and_autohdr_2096_merge(self):
        for got, want in (((0.0, 0.0), (800.0, 200.0)), ((1499.0, 1500.0), (800.0, 200.0)),
                          ((10000.0, 250.0), (800.0, 250.0)), ((1000.0, 203.2), (1000.0, 203.2))):
            ae(want, hw.clamp_edid_luminance(*got))
        def fake_info(ptr):
            ptr._obj.val = 0b0111
            return 0
        acm = w32.display_advanced_color_info((0, 1), 1, info_fn=fake_info)
        merged = hw._autohdr_off_value("GpuPreference=2;AutoHDREnable=2097;")
        ae(((True, True, False), "GpuPreference=2;AutoHDREnable=2096;", False, True, False), (
            (acm["advanced_color_enabled"], acm["wide_color_enforced"], acm["hdr10_active"]), merged,
            hw.read_autohdr(r"C:\Games\SkyrimSE.exe", values={r"c:\games\skyrimse.exe": merged}),
            hw.entry_hardware_eligible({"hardware_requires": {"trp_eligible": True}}, {"trp_eligible": True}),
            hw.entry_hardware_eligible({"hardware_requires": {"trp_eligible": True}}, {"trp_eligible": False}),
        ))

    def test_tune_bidirectional_cs_trp_mutex_and_arc_xess(self):
        _puts(self.mo2 / "mods", (
            ("Engine/SKSE/Plugins/EngineFixes.toml", "[Patches]\n"), ("Display/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\n"),
            ("TRP/SKSE/Plugins/TheosRenderPipeline.dll", b"stub"), ("TRP/SKSE/Plugins/TheosRenderPipeline.ini", "[Settings]\nEnable=true\nUpscaleType=0\n"),
        ))
        wjson(self.mp("CS/SKSE/Plugins/CommunityShaders/SettingsUser.json"), {
            "Version": "2-0-6-0", "Upscaling": {"upscaleMethod": 2, "upscaleMethodNoDLSS": 2},
            "Presets": {"baselinePackIds": ["My Pack", "Theos Render Pipeline"]},
        })
        put(self.pf("modlist.txt"), "+Engine\n+Display\n+TRP\n+CS\n")
        res = st.tune(self.ctx, dry_run=True, hardware=_D(
            "width height refresh_hz vrr vendor gpu vram_bytes upscale_method fg_family",
            2560, 1440, 144, True, "intel", "Intel(R) Arc(TM) B580 Graphics", 12 * GIB, 1, "fsr_fg"))
        vals = {(Path(f["path"]).name, r["section"], r["key"]): r["new"] for f in res["files"] for r in f["settings"]}
        ae((False, "false", "3", 1, ["My Pack"], False), (
            res["trp"], vals[("TheosRenderPipeline.ini", "Settings", "Enable")], vals[("TheosRenderPipeline.ini", "Settings", "UpscaleType")],
            vals[("SettingsUser.json", "Upscaling", "upscaleMethod")], vals[("SettingsUser.json", "Presets", "baselinePackIds")],
            st.tune(self.ctx, dry_run=True, hardware=_D(
                "width height refresh_hz vrr vendor gpu vram_bytes upscale_method fg_family",
                1920, 1080, 144, True, "nvidia", "NVIDIA GeForce RTX 4060", 8 * GIB, 3, "dlss_g"))["trp"],
        ))


class FreshPcUnblockers(unittest.TestCase):
    def test_onedrive_0x00441000_hydration_success_and_error_codes(self):
        with _T_D() as td:
            src_s, dst_s = Path(td, "cloud_saves"), Path(td, "profile_saves")
            ess = put(src_s / "Save1.ess", _make_ess(["Skyrim.esm"]))
            put(src_s / "Save1.skse", b"SKSEDATA")
            fake_st = _NS(st_file_attributes=0x00441000, st_reparse_tag=0)
            with pn(os, "lstat", lambda p: fake_st):
                at(boot.is_onedrive_cloud_placeholder(ess))
                ok_r = boot.hydrate_onedrive_saves(src_s, dst_s, hydrate_fn=lambda p, timeout_s=30.0: {"ok": True})
            ae(("OK", True, ["Save1.ess", "Save1.skse"], ["Save1.ess", "Save1.skse"]),
               (ok_r["status"], ok_r["local_saves"], ok_r["hydrated"], ok_r["copied"]))
            for code in (362, 364, 389, 32):
                err = OSError("cloud err")
                err.winerror = code
                with pn(os, "lstat", lambda p: fake_st):
                    bad = boot.hydrate_onedrive_saves(src_s, Path(td, f"dst_{code}"), hydrate_fn=lambda _p, timeout_s=30.0, _e=err: (_ for _ in ()).throw(_e))
                ae(("FAILED", code), (bad["status"], bad["failed"][0]["winerror"]))

    def test_isolated_dotnet_8_and_10_env_does_not_mutate_os_environ(self):
        with _T_D() as td:
            tools = Path(td, "tools")
            for m in (8, 10):
                put(tools / f"dotnet{m}/dotnet.exe", b"MZ")
                md(tools / f"dotnet{m}/shared/Microsoft.WindowsDesktop.App/{m}.0.12")
            ctx, before = _NS(tools=tools, mo2=Path(td)), os.environ.get("DOTNET_ROOT")
            with po(el.shutil, "which", None):
                (r8, e8), (r10, e10) = (boot.ensure_isolated_dotnet(ctx, major=m, desktop=True) for m in (8, 10))
            ae((tools / "dotnet8", tools / "dotnet10", str(r8), "0", str(r10), "0", before),
               (r8, r10, e8["DOTNET_ROOT"], e8["DOTNET_MULTILEVEL_LOOKUP"], e10["DOTNET_ROOT"], e10["DOTNET_MULTILEVEL_LOOKUP"], os.environ.get("DOTNET_ROOT")))

    def test_locale_free_defender_and_securitycenter2_gate(self):
        with _T_D() as td:
            pl, sc = put(Path(td, "tool.exe"), b"signed-binary"), put(Path(td, "MpCmdRun.exe"), b"MZ")
            sha = modops.hash_file(pl)
            mk_r = lambda rc: lambda argv, **kw: _NS(returncode=rc, stdout=b"\xff\xfe non-english")
            pas = lambda: _D("active mode service_running", False, "Passive", False)
            r1 = su.verify_payload_av(pl, expected_sha256=sha, run=mk_r(0), scanner=sc)
            ae(("PASS", "CLEAN"), (r1["status"], r1["code"]))
            for st_f, av_f in (
                (lambda: _D("active mode service_running", True, "Normal", True), None), (lambda: None, None),
                *((pas, lambda p=[_D("displayName instanceGuid productState", n, g, ps)]: p) for n, g, ps in (
                    ("Windows Defender", su.DEFENDER_GUID.upper(), 0x41000), ("OldAV", "{22222222-2222-2222-2222-222222222222}", 0x41010),
                    ("OffAV", "{33333333-3333-3333-3333-333333333333}", 0x40000))),
            ):
                ae("AV_THREAT_OR_SCAN_FAILURE", su.verify_payload_av(pl, expected_sha256=sha, run=mk_r(1), scanner=sc, status_fn=st_f,
                                                                     **({"av_products_fn": av_f} if av_f else {}))["code"])
            r_ok = su.verify_payload_av(pl, expected_sha256=sha, run=mk_r(1), scanner=sc, status_fn=pas, signed_fn=lambda p: True,
                                        av_products_fn=lambda: [_D("displayName instanceGuid productState", "Kaspersky", "{44444444-4444-4444-4444-444444444444}", 0x41000)])
            ae(("PASS", "CLEAN_THIRD_PARTY_AV", "Kaspersky"), (r_ok["status"], r_ok["code"], r_ok["engine"]))
            for we in (225, 226, 5):
                err = OSError("blocked")
                err.winerror = we
                with pn(su, "hash_file", lambda _p, _e=err: (_ for _ in ()).throw(_e)): ae("AV_THREAT_DETECTED", su._motw_sync_read(pl, sha))

    def test_max_path_255_247_budget_and_junction_rewrite(self):
        with _T_D() as td:
            ok_b = boot.check_install_path_budget(Path("D:/MO2"), entries=[])
            long_r = Path(td, "VeryLongFolderName_0123456789_ABCDEFGHIJ_KLMNOPQRST")
            bad_b = boot.check_install_path_budget(long_r, entries=[])
            ini_p = put(long_r / "ModOrganizer.ini", f"[Settings]\nbase_directory={long_r}\nmod_directory={long_r}\\mods\n[customExecutables]\n1\\binary={long_r}\\tools\\skse.exe\n")
            created = []
            res = boot.create_short_mo2_junction(long_r, target_drive="E:", create_junction_fn=lambda j, t: created.append((j, t)))
            txt = ini_p.read_text("utf-8")
            ae((True, 255, 247, False, "OK", r"E:\DBW_MO2", [(r"E:\DBW_MO2", os.path.abspath(str(long_r)))]),
               (ok_b["ok"], ok_b["file_limit"], ok_b["dir_limit"], bad_b["ok"], res["status"], res["junction"], created))
            at((bad_b["max_file_path"] > 255 or bad_b["max_parent_dir_path"] > 247) and "E:/DBW_MO2" in txt and str(long_r) not in txt and Path(res["ini_backup"]).is_file())


class AdoptCloneFirst(unittest.TestCase):
    def test_ess_v12_lz4_zlib_raw_and_corrupt_fail_closed(self):
        reg, lt = ["Skyrim.esm", "Update.esm", "MyMod.esp"], ["LightPatch.esl", "Mini.esp"]
        for c in (0, 1, 2):
            g = adopt.parse_ess_masters(_make_ess(reg, lt, comp=c))
            ae((12, 78, c, reg, lt, [*reg, *lt]), (g["version"], g["form_version"], g["compression"], g["regular_masters"], g["light_masters"], g["all_masters"]))
        for bad in (b"NOT_A_SAVE", _make_ess(reg, comp=3), _make_ess(reg, comp=2)[:-10]): _aerr(self, "ESS_MASTER_PARSE_FAILED", lambda b=bad: adopt.parse_ess_masters(b))

    def test_discovery_base_directory_and_multi_instance_fail_closed(self):
        with _T_D() as td:
            i1, i2, cb = Path(td, "MO2_A"), Path(td, "MO2_B"), Path(td, "CustomBase")
            md(cb / "mods")
            md(cb / "profiles/Main")
            put(i1 / "ModOrganizer.ini", f"[Settings]\nbase_directory=@ByteArray({str(cb).replace(chr(92), '/')})\nmod_directory=%BASE_DIR%/mods\n[General]\nselected_profile=Main\n")
            put(i2 / "ModOrganizer.ini", "[General]\nselected_profile=Other\n")
            _aerr(self, "MULTIPLE_MO2_INSTANCES", lambda: adopt.discover_existing_mo2(candidates=[i1, i2], local_appdata=Path(td, "empty")))
            got = adopt.discover_existing_mo2(mo2_path=i1)
            ae((os.path.abspath(str(cb)), os.path.abspath(str(cb / "mods")), "Main"), (got["base_dir"], got["mods_dir"], got["selected_profile"]))

    def test_four_point_gate_hybrid_veto_and_strip_clone(self):
        with _T_D() as td:
            game, mods, bak = Path(td, "Game"), Path(td, "MO2/mods"), Path(td, "Bak")
            _puts(game, (("SkyrimSE.exe", b"MZ"), ("Data/Skyrim.esm", _pb([])), ("Data/StrayManualMod.esp", _pb([])), ("d3d11.dll", b"enb-dll")))
            _puts(mods, (("PureBadDLL/SKSE/Plugins/old.dll", b"MZ"), ("HybridMod/SKSE/Plugins/bad_hyb.dll", b"MZ"), ("HybridMod/Hybrid.esp", _pb([]))))
            fp = lambda p, runtime=None: _D("compatible status reason", False, "HEADER_BAD", "pre-1.7")
            _aerr(self, "RUNTIME_VERSION_MISMATCH", lambda: adopt.run_four_point_gate(game, mods, ["PureBadDLL"], version_fn=lambda _: "1.6.1170.0", skse_parser=fp))
            _aerr(self, "ROOT_ENB_DETECTED", lambda: adopt.run_four_point_gate(game, mods, ["PureBadDLL"], version_fn=_v17, skse_parser=fp))
            _aerr(self, "HYBRID_DLL_PLUGIN_CONFLICT", lambda: adopt.run_four_point_gate(
                game, mods, ["PureBadDLL", "HybridMod"], save_pinned=["Hybrid.esp"], quarantine_root_enb=True, backup_root=bak, version_fn=_v17, skse_parser=fp))
            put(game / "d3d11.dll", b"enb-dll")
            res = adopt.run_four_point_gate(game, mods, ["PureBadDLL", "HybridMod"], save_pinned=["Hybrid.esp"], quarantine_root_enb=True,
                                            allow_dll_strip_clone=True, backup_root=bak, version_fn=_v17, skse_parser=fp)
            ae((["StrayManualMod.esp"], ["PureBadDLL"], ["DBW_NoDLL_HybridMod"]),
               (res["stray_data_files"], [r["mod"] for r in res["auto_disabled_dll_mods"]], [r["clone_mod"] for r in res["stripped_clones"]]))
            at((mods / "HybridMod/SKSE/Plugins/bad_hyb.dll").is_file() and not (mods / "DBW_NoDLL_HybridMod/SKSE/Plugins/bad_hyb.dll").exists()
               and (mods / "DBW_NoDLL_HybridMod/Hybrid.esp").is_file() and len(res["warnings"]) == 1)

    def test_full_adoption_multi_profile_overwrite_split_barrier_and_bit_for_bit_rollback(self):
        with _T_D() as td:
            mo2, game, bak, docs = Path(td, "MO2"), Path(td, "Game"), Path(td, "Backups"), Path(td, "Docs")
            _puts(game, (("SkyrimSE.exe", b"MZ"), ("d3d11.dll", b"ENB-ORIGINAL-BYTES"), ("Data/Skyrim.esm", _pb([]))))
            _puts(mo2, (
                ("ModOrganizer.ini", f"[General]\nselected_profile=UserMain\ngamePath={game}\n"),
                ("mods/UserA/UserA.esp", _pb([])), ("mods/UserA/meta.ini", "[General]\nmodid=12345\nfileid=67890\n[installedFiles]\n1\\modid=12345\n1\\fileid=67890\n"),
                ("mods/UserOff/UserOff.esp", _pb([])),
                ("profiles/UserMain/modlist.txt", "# This file was automatically generated by Mod Organizer.\n+UserA\n-UserOff\n"),
                ("profiles/UserMain/plugins.txt", "*UserA.esp\nUserOff.esp\n"),
                ("profiles/UserMain/settings.ini", "[Settings]\nlocal_saves=true\nlocal_settings=true\n"),
                ("profiles/UserMain/skyrim.ini", "[General]\nsLanguage=ENGLISH\n"),
                ("profiles/UserMain/saves/Char1.ess", _make_ess(["Skyrim.esm", "UserA.esp"], ["Light.esl"], comp=2)),
                ("profiles/UserMain/saves/Char1.skse", b"CO-SAVE"), ("profiles/AltProfile/modlist.txt", "# Alt header\n+UserA\n"),
                ("overwrite/ShaderCache/s1.bin", b"CACHE"), ("overwrite/skse.log", b"LOG"),
                ("overwrite/Nemesis_Engine/cache.txt", b"NEMESIS"), ("overwrite/SKSE/Plugins/my_mcm.ini", b"USER_CFG"),
            ))
            shas = tuple(modops.hash_file(p) for p in (game / "d3d11.dll", mo2 / "profiles/UserMain/modlist.txt",
                                                       mo2 / "profiles/AltProfile/modlist.txt", mo2 / "overwrite/SKSE/Plugins/my_mcm.ini"))
            res = adopt.adopt_existing_mo2(mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs,
                                           quarantine_root_enb=True, version_fn=_v17, ts="20261229-010203")
            dst = mo2 / "profiles/UserMain-DBW"
            for pn_ in ("UserMain", "AltProfile"):
                ae(["+Adopted_Overwrite_Gen_20261229-010203", "+Adopted_Overwrite_User_20261229-010203"],
                   (mo2 / "profiles" / pn_ / "modlist.txt").read_text("utf-8").splitlines()[1:3])
            dbw_ml = (dst / "modlist.txt").read_text("utf-8").splitlines()
            at("+Adopted_Overwrite_User_20261229-010203" in dbw_ml and "-Adopted_Overwrite_Gen_20261229-010203" in dbw_ml
               and not (mo2 / "mods/UserA/.modops-install.json").exists() and (dst / "saves/Char1.ess").is_file() and (dst / "skyrim.ini").is_file())
            ae({"schema": "modops.minimal-profile.v1", "profile": "UserMain-DBW", "mode": "adopted"}, rjson(dst / ".modops-minimal-profile.json"))
            ctx = _NS(mo2=mo2, profile="UserMain-DBW", profile_dir=dst, dry=True)
            modops.require_owned_profile(ctx)
            eff = adopt.effective_entries(ctx, [{"name": "CatalogueAliasName", "modid": 12345, "fileid": 67890, "plugins": ["UserA.esp"]},
                                                {"name": "UserOff", "plugins": ["UserOff.esp"]}])
            tw = adopt.route_adopted_tweak(ctx, "SKSE/Plugins/tweak.ini", "k=1\n")
            ae(("UserA", True, False, False, False, True, False), (
                eff[0]["adopted_folder"], adopt.is_adopted_immutable(eff[0], ctx),
                any(e.get("name") == "UserOff" or e.get("adopted_folder") == "UserOff" for e in eff),
                modops._requires_install(ctx, eff[0]),
                adopt.check_plugin_slot_gate([f"F{i}.esp" for i in range(251)], reserve_full=4)["ok"],
                adopt.check_plugin_slot_gate([f"L{i}.esl" for i in range(4096)], reserve_full=4)["ok"],
                adopt.check_plugin_slot_gate([f"L{i}.esl" for i in range(4097)], reserve_full=4)["ok"],
            ))
            at(tw.is_file() and adopt.OVERLAY_MOD in tw.parts)
            ae(("RESTORED", shas, False), (
                adopt.rollback_adoption(res["rollback_manifest"])["status"],
                tuple(modops.hash_file(p) for p in (game / "d3d11.dll", mo2 / "profiles/UserMain/modlist.txt",
                                                    mo2 / "profiles/AltProfile/modlist.txt", mo2 / "overwrite/SKSE/Plugins/my_mcm.ini")),
                dst.exists(),
            ))


class CanonicalOrderRenewalAndTexconv(FakeMO2, unittest.TestCase):
    def test_canonical_14tier_order_asset_keys_tarjan_aio_and_other_bucket(self):
        gens = ("BodySlide Output", "Pandora Output", "EasyNPC Output", "PGPatcher Output", "TexGen Output", "DynDOLOD Output",
                "ModOps - Conflict Patch", "ModOps - UDR Undelete", "ModOps - Face Forward", "ModOps - CHT Fill",
                "ModOps_LOD_Patch", "ModOps_CHT_OAR", "ModOps_OAR_Overrides", "DBW_Adopted_Overlay", "DBW_VRAM_Optimized_2K")
        entries = [
            {"name": "Core Fix", "category": "1 Fixes, engine and SKSE frameworks"}, {"name": "Patch 3 Masters", "category": "Patches"},
            {"name": "Patch 1 Master", "category": "Patches"}, {"name": "External CHT Pack", "category": "Translation"},
            *({"name": g, "category": "Generated"} for g in gens),
        ]
        ae([*reversed(gens), "External CHT Pack", "Patch 3 Masters", "Patch 1 Master", "Core Fix"],
           sort.canonical_14tier_order(entries, masters_by_mod={"Patch 3 Masters": 3, "Patch 1 Master": 1}))
        put(self.mp("LooseMod/textures/wall/a.dds"), b"x")
        ak = sort._asset_keys(self.mp("LooseMod"))
        aio = sort.classify_aio_breadth({f"loose:textures/{k}" for k in ("landscape/a.dds", "architecture/b.dds", "clutter/c.dds")})
        cat3 = "3 Textures: landscape, architecture, clutter"
        at("loose:textures/wall/a.dds" in ak and "*textures/wall/a" in ak and any(set(c) == {"a", "b"} for c in sort.tarjan_scc({"a": ["b"], "b": ["a"], "c": ["b"]})))
        ae((("aio", 3), (cat3, "3.other")), ((aio["kind"], aio["breadth"]), size.classify_subcategory({"name": "Zzz Unmatched Misc Mod", "category": cat3})))

    def test_split_renewal_slots_acyclic_chains_and_tes4_reverse_master_veto(self):
        cfg = src._slots_cfg()
        smap = {s["slot_id"]: s for s in cfg["slots"]}
        rules = rjson(ROOT / "config/modops-rules.json")
        eg = {g["group"] for g in rules["exclusive_groups"]}
        at({"ocean-ice-shader", "quick-wheel-menu-dll-fix", "quick-wheel-menu-theme", "character-face-details", "leveled-list-loot",
            "container-loot-merger", "currency-overhaul", "barter-economy", "crafting-overhaul", "npc-crafting-service"} <= set(smap)
           and not smap["character-face-details"]["exclusive"] and not smap["bugfix-foundation"]["exclusive"]
           and any(c["id"] == "simplicity-of-sea" for c in smap["water-overhaul"]["known_candidates"])
           and not any(c["id"] == "wheeler-refined-167380" for c in smap["quick-wheel-menu"]["known_candidates"])
           and any(c["id"] == "wheeler-refined-167380" for c in smap["quick-wheel-menu-dll-fix"]["known_candidates"])
           and {"female-body-mesh", "male-body-mesh", "male-anatomy-framework"} <= eg and "body" not in eg
           and src.validate_upgrade_chains_acyclic(cfg)["ok"])
        af(src.validate_upgrade_chains_acyclic({"upgrade_chains": [
            {"id": "c1", "legacy": r"^Alpha\b", "successor": r"^Beta\b"}, {"id": "c2", "legacy": r"^Beta\b", "successor": r"^Alpha\b"}], "slots": []})["ok"])
        dep = put(self.mp("Addon/Dep.esp"), _pb([], masters=("Skyrim.esm", "OldMod.esp")))
        v = src.tes4_reverse_master_veto(["OldMod.esp"], {"Dep.esp": dep})
        ae((True, "TES4_REVERSE_MASTER_DEPENDENCY", {"oldmod.esp": ["Dep.esp"]}), (v["vetoed"], v["reason"], v["dependents"]))

    def test_dds_dx10_parse_sepalpha_format_preservation_and_manifest_prune(self):
        u_dds, srgb = _p_dds(dxgi_fmt=98), _p_dds(dxgi_fmt=99)
        p1 = size.classify_dds_target("textures/architecture/wall.dds", u_dds, "2K")
        ae(((4096, 4096, "BC7_UNORM", False, False, False), ("CONVERT", "BC7_UNORM", 2048, 2048), "BC7_UNORM_SRGB"), (
            (u_dds["width"], u_dds["height"], u_dds["format_name"], u_dds["is_srgb"], u_dds["is_cubemap"], u_dds["is_volume"]),
            (p1["action"], p1["format"], p1["target_w"], p1["target_h"]),
            size.classify_dds_target("textures/clutter/cup.dds", srgb, "2K")["format"],
        ))
        for suf in ("_msn", "_sk", "_e", "_em", "_g", "_b", "_n", "_p", "_rmaos", "_m", "_s"):
            ae("BC7_UNORM", size.classify_dds_target(f"textures/clutter/x{suf}.dds", srgb, "2K")["format"])
        for sp, d in (("textures/Interface/hud.dds", u_dds), ("textures/Terrain/tamriel.dds", u_dds), ("textures/dyndolod/lod.dds", u_dds),
                      ("textures/env/cube.dds", _p_dds(misc_flag=0x4)), ("textures/env/vol.dds", _p_dds(res_dim=4)),
                      ("textures/small.dds", _p_dds(1024, 1024)), ("textures/actors/character/female/femalebody_1.dds", _p_dds(2048, 2048, dxgi_fmt=98))):
            ae("SKIP", size.classify_dds_target(sp, d, "1K")["action"])
        s4 = size.classify_dds_target("textures/actors/character/female/femalehead_msn.dds", u_dds, "1K")
        ae(("CONVERT", 2048, 2048), (s4["action"], s4["target_w"], s4["target_h"]))
        _puts(self.mo2 / "mods", (("LowMod/textures/wall/stone.dds", _make_dds(4096, 4096, dxgi_fmt=98)),
                                  ("HighMod/textures/wall/stone.dds", _make_dds(4096, 4096, dxgi_fmt=99)),
                                  ("HighMod/textures/clutter/extra.dds", _make_dds(4096, 4096, dxgi_fmt=98))))
        tc, calls = put(self.base / "texconv.exe", b"MZ"), []
        run_b = lambda mods: size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=tc, run=_mk_tc(calls), active_mods_low_to_high=mods)
        r1 = run_b(["LowMod", "HighMod"])
        sc = next(c for c in calls if c[-1].endswith("stone.dds"))
        at(len(r1["converted"]) == 2 and all("-sepalpha" in c for c in calls) and "HighMod" in sc[-1] and sc[sc.index("-f") + 1] == "BC7_UNORM_SRGB")
        calls.clear()
        r2 = run_b(["LowMod", "HighMod"])
        c2 = len(calls)
        r3 = run_b(["LowMod"])
        ae(((0, 2, 0), (["textures/clutter/extra.dds"], ["textures/wall/stone.dds"]), False), (
            (len(r2["converted"]), len(r2["reused"]), c2), (r3["pruned"], r3["converted"]),
            self.mp("DBW_VRAM_Optimized_2K/textures/clutter/extra.dds").exists(),
        ))


class V1112cR2AdversarialRegressions(FakeMO2, unittest.TestCase):
    def test_s1_s2_adopt_qsettings_ess_atomic_split_effective_entries_and_idempotent_rollback(self):
        sg = adopt.check_plugin_slot_gate(["Foo.esp", "foo.esp", "  ", "Bar.esl", "bar.esl"])
        pinfo = b"\x01" + struct.pack("<H", 10) + b"Skyrim.esm"
        hdr9 = struct.pack("<I", 9) + b"\x00" * 4 + struct.pack("<II", 1, 1)
        g9 = adopt.parse_ess_masters(b"TESV_SAVEGAME" + struct.pack("<I", len(hdr9)) + hdr9 + b"\x00" * 3 + struct.pack("<BI", 77, len(pinfo)) + pinfo)
        ae(("C:\\Users\\\u4e2d\\MO2", r"C:\x64\MO2", (1, 1), (9, 0, ["Skyrim.esm"])), (
            adopt._unescape_qsettings(r"@ByteArray(C:\\Users\\\xe4\xb8\xad\\MO2)"), adopt._unescape_qsettings(r"@ByteArray(C:\\x64\\MO2)"),
            (sg["full"], sg["light"]), (g9["version"], g9["compression"], g9["regular_masters"]),
        ))
        hdr12 = struct.pack("<I", 12) + b"\x00" * 12 + struct.pack("<IIH", 0, 0, 0)
        with self.assertRaises(adopt.AdoptError):
            adopt.parse_ess_masters(b"TESV_SAVEGAME" + struct.pack("<I", len(hdr12)) + hdr12 + struct.pack("<BI", 78, len(pinfo)) + pinfo)
        with _T_D() as td:
            mo2, cb, game, bak, docs = (Path(td, k) for k in ("MO2", "Custom", "Game", "Bak", "Docs"))
            put(mo2 / "ModOrganizer.ini", f"[Settings]\nbase_directory=../Custom\n[General]\nselected_profile=Orig\ngamePath={game}\n")
            _puts(game, (("SkyrimSE.exe", b"MZ"), ("Data/Skyrim.esm", _pb([]))))
            _puts(cb, (("mods/WinDLL/SKSE/Plugins/shared.dll", b"GOOD"), ("mods/OldDLL/SKSE/Plugins/shared.dll", b"BAD"),
                       ("mods/OldDLL/OldMod.esp", _pb([])), ("mods/OldDLL/meta.ini", "[General]\nmodid=555\nfileid=666\n"),
                       ("profiles/Orig/modlist.txt", "# hdr\n+ModOps - CHT Fill\n+WinDLL\n+OldDLL\n+GhostMissing\n"),
                       ("profiles/Orig/plugins.txt", "*OldMod.esp\n"), ("overwrite/user_cfg.ini", b"ORIGINAL_USER_CFG")))
            skse_p = lambda p, runtime=None: {"compatible": b"GOOD" in Path(p).read_bytes(), "status": "OK"}
            res = adopt.adopt_existing_mo2(mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs, version_fn=_v17, skse_parser=skse_p, ts="20261229-111111")
            dst = cb / "profiles/Orig-DBW"
            for sp, code in (("Orig-DBW", "ALREADY_ADOPTED_PROFILE"), ("Orig", "TARGET_PROFILE_EXISTS")):
                _aerr(self, code, lambda s=sp: adopt.adopt_existing_mo2(mo2_path=mo2, source_profile=s, game_root=game, backup_root=bak, documents_dir=docs, version_fn=_v17, skse_parser=skse_p))
            ml = (dst / "modlist.txt").read_text("utf-8").splitlines()
            ctx = _NS(mo2=cb, profile="Orig-DBW", profile_dir=dst)
            eff = adopt.effective_entries(ctx, [{"name": "BrandNewDBWMod", "modid": 9999, "fileid": 1}, {"name": "GhostMissing", "modid": 8888, "fileid": 2}])
            at(ml.index("+ModOps - CHT Fill") < ml.index("+Adopted_Overwrite_User_20261229-111111")
               and "BrandNewDBWMod" in [e["name"] for e in eff] and not any(e.get("adopted_immutable") for e in eff if e["name"] == "GhostMissing")
               and adopt.is_adopted_immutable({"name": "OtherTitle", "modid": 555, "fileid": 666}, ctx))
            _aerr(self, "INVALID_OVERLAY_PATH", lambda: adopt.route_adopted_tweak(ctx, "../escape.ini", "x=1"))
            put(cb / "mods/Adopted_Overwrite_User_20261229-111111/user_cfg.ini", b"MODIFIED_AFTER_LAUNCH")
            ae(("RESTORED", "RESTORED", b"ORIGINAL_USER_CFG"), (
                adopt.rollback_adoption(res["rollback_manifest"])["status"], adopt.rollback_adoption(res["rollback_manifest"])["status"],
                (cb / "overwrite/user_cfg.ini").read_bytes(),
            ))

    def test_s3_s4_s5_devmodew_ram_av_junction_onedrive_reparse_and_tune(self):
        pol64 = hw.hardware_policy({"gpu": _D("description vendor_id device_id vram_bytes", "NVIDIA GeForce RTX 4090", 0x10DE, 0x2684, int(23.6 * GIB)),
                                    "display": _D("width height refresh_hz", 3840, 2160, 1), "system": {"ram_bytes": int(63.7 * GIB)}})
        with pn(hw, "SIZE_LADDER", ((1000, 16, 6, 120),)):
            ref = hw.plan_pc(_D("arm64 build ram_gib gpu display on_battery", False, 22621, 32.0, {"vram_bytes": 2 * GIB}, {}, False), scale_cfg={}, free_gib=None)
        def fv2(ptr):
            ptr._obj.val, ptr._obj.mode = 1, 1
            return 0
        acm2 = w32.display_advanced_color_info((0, 1), 1, info_fn=fv2, use_v2=True)
        ae(((220, 168, 172, 176, 180, 184), ("4K", None), ("turing", 2), ("ada", 4), 0, (True, True, False), False, None), (
            (ctypes.sizeof(w32._DEVMODEW), w32._DEVMODEW.bits.offset, w32._DEVMODEW.w.offset, w32._DEVMODEW.h.offset, w32._DEVMODEW.flags.offset, w32._DEVMODEW.hz.offset),
            (pol64["texture_tier"], pol64["frame_cap"]),
            hw.gpu_arch({"description": "NVIDIA Quadro RTX 5000", "vendor": "nvidia"}),
            hw.gpu_arch({"description": "NVIDIA RTX 5000 Ada Generation", "vendor": "nvidia"}),
            w32.reparse_tag("C:\\"), (acm2["advanced_color_enabled"], acm2["wide_color_enforced"], acm2["hdr10_active"]),
            bool(su.has_healthy_third_party_av([_D("displayName instanceGuid productState", "ExpiredAV", "{999}", 0x43000)])),
            su.query_defender_status(run=lambda *a, **k: _NS(returncode=0, stdout='{"service":"Running","has_status":false,"mode":"","enabled":false}')),
        ))
        at("refuse" in ref and ref["refuse"] and ("VRAM" in ref["refuse"].upper() or "6" in ref["refuse"]))
        with _T_D() as td:
            pl, sc = put(Path(td, "x.exe"), b"bin"), put(Path(td, "MpCmdRun.exe"), b"MZ")
            rc2 = lambda *a, **k: _NS(returncode=2, stdout=b"")
            av = lambda: [_D("displayName instanceGuid productState", "Bitdefender", "{777}", 0x41000)]
            ae(("PASS", "AV_THREAT_DETECTED"), (
                su.verify_payload_av(pl, run=rc2, scanner=sc, status_fn=lambda: _D("active mode service_running", False, "Passive", False), av_products_fn=av)["status"],
                su.verify_payload_av(pl, run=rc2, scanner=sc, status_fn=lambda: _D("active mode service_running", True, "Normal", True), av_products_fn=av)["code"],
            ))
            with pn(os, "lstat", lambda p: _NS(st_file_attributes=0x200420, st_reparse_tag=0x9000601A)), pn(w32, "cf_placeholder_partial", lambda a, t: False):
                af(boot.is_onedrive_cloud_placeholder(pl))
            for fn_l, want in ((lambda p: _NS(st_file_attributes=0x420, st_reparse_tag=0x80000017), False),
                               (lambda p: _NS(st_file_attributes=0x420, st_reparse_tag=0x9000001C), True),
                               (lambda _p: (_ for _ in ()).throw(PermissionError("denied")), True)):
                with pn(os, "lstat", fn_l): ae(want, sh.is_unsafe_reparse(pl))
            ae((None, True, {("main", "resolution"): [""]}), (sh.og([1, 2], "x"), sh.cfeq("AbC", "aBc"), st._tune_values("[Main]\nResolution = #1920x1080\n")))

    def test_s6_s7_s8_sort_renewal_sources_and_dds_srgbo_isolation(self):
        cat3 = "3 Textures: landscape, architecture, clutter"
        o1 = sort.canonical_14tier_order([{"name": "Alpha Mod", "category": cat3}, {"name": "Beta Mod", "category": cat3}], masters_by_mod={"Alpha Mod": frozenset()})
        chain = {f"n{i}": [f"n{i + 1}"] for i in range(1499)}
        chain["n1499"] = ["n0"]
        pbr = sort.classify_aio_breadth({f"loose:textures/pbr/{k}" for k in ("landscape/a.dds", "architecture/b.dds", "clutter/c.dds")})
        rules = {g["group"]: g for g in rjson(ROOT / "config/modops-rules.json")["exclusive_groups"]}
        pats = src._excl({"upgrade_chains": [{"id": "ab", "legacy": r"^Alpha\b", "successor": r"^Beta\b"},
                                             {"id": "bc", "legacy": r"^Beta\b", "successor": r"^Gamma\b"}]}, [{"name": "Gamma", "enabled": True}])
        srgb = _p_dds(dxgi_fmt=99)
        np = size.classify_dds_target("textures/wall/brick_n.dds", srgb, "2K")
        ae((o1, 1500, ("aio", 3), ["A", "B"], ["B", "A"], "INCOMPATIBLE_DLL_RUNTIME", "INCOMPATIBLE_DLL_RUNTIME",
            ("CONVERT", "BC7_UNORM", True), "SKIP", "SKIP"), (
            sort.canonical_14tier_order(o1), len(sort.tarjan_scc(chain)[0]), (pbr["kind"], pbr["breadth"]),
            sort.sort_mod_priority(["A", "B"], {"A": ["B", "Unselected"]}, rules=[{"kind": "mod_after", "dependency": "A", "mod": "B"}],
                                   sealed_rules=[{"kind": "mod_after", "dependency": "b", "mod": "a"}]),
            sort.sort_mod_priority(["A", "B"], {}, rules=[{"kind": "mod_after", "dependency": "B", "mod": "A"}],
                                   sealed_rules=[{"kind": "mod_after", "dependency": "a", "mod": "b"}]),
            src.screen_candidate_quality({"name": "OldSKSE 1.5.97", "dll": True}, []),
            src.screen_candidate_quality({"name": "Mod 1.5.97", "file_paths": ["SKSE/Plugins/old.dll"]}, []),
            (np["action"], np["format"], np["srgb_retag"]),
            size.classify_dds_target("textures/x.dds", _p_dds(dxgi_fmt=999), "2K")["action"],
            size.classify_dds_target("textures/lut.dds", _p_dds(4096, 1, res_dim=2), "2K")["action"],
        ))
        at(not _re.search(rules["female-body-mesh"]["match_words"], "CBBE 3BA (3BBB)", _re.I)
           and _re.search(rules["female-body-mesh"]["match_words"], "Caliente's Beautiful Bodies Enhancer -CBBE-", _re.I)
           and not _re.search(rules["male-body-mesh"]["match_words"], "Sounds of Skyrim Complete SE", _re.I) and any(p.search("Alpha") for p in pats))
        with self.assertRaises(ValueError): size.parse_dds_header(_make_dds(0, 4096))
        with self.assertRaises(ValueError): size.classify_dds_target("textures/x.dds", srgb, "8K")
        _puts(self.mo2 / "mods", (("M1/Textures/wall/ok_n.dds", _make_dds(4096, 4096, dxgi_fmt=99)), ("M1/Textures/wall/bad.dds", _make_dds(4096, 4096, dxgi_fmt=98))))
        tc, seen = put(self.base / "texconv.exe", b"MZ"), []
        res = size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=tc, run=_mk_tc(seen, bad="bad.dds"), active_mods_low_to_high=["M1"])
        ok_c = next(c for c in seen if c[-1].endswith("ok_n.dds"))
        ae(["Textures/wall/ok_n.dds"], res["converted"])
        at(any(s["reason"] == "TEXCONV_FAILED_1" for s in res["skipped"]) and "-sepalpha" in ok_c and "-srgbo" in ok_c
           and Path(res["manifest_path"]).parent == self.ctx.profile_dir and not self.mp("DBW_VRAM_Optimized_2K/manifest.json").exists()
           and self.mp("DBW_VRAM_Optimized_2K/meta.ini").is_file())

    def test_r3_all_19_adversarial_regressions(self):
        with _T_D() as td:
            base, bak = Path(td, "MO2"), Path(td, "Bak")
            _puts(base, (("profiles/Orig/modlist.txt", "# hdr\n+BaseMod\n"), ("overwrite/a.ini", b"AAA"), ("overwrite/b.ini", b"BBB")))
            real_ul, seen_ul = adopt._unlink_win32, []
            def fail_2nd(p):
                seen_ul.append(Path(p).name)
                if len(seen_ul) == 2: raise PermissionError(32, "locked")
                real_ul(p)
            with pn(adopt, "_unlink_win32", fail_2nd), self.assertRaises(PermissionError):
                adopt.split_overwrite_for_adoption(base, "Orig-DBW", bak, ts="20261229-222222")
            ae((b"AAA", b"BBB", "# hdr\n+BaseMod\n", False), (
                (base / "overwrite/a.ini").read_bytes(), (base / "overwrite/b.ini").read_bytes(),
                (base / "profiles/Orig/modlist.txt").read_text("utf-8"), (base / "mods/Adopted_Overwrite_User_20261229-222222").exists(),
            ))
            with pn(os, "scandir", lambda _p: (_ for _ in ()).throw(PermissionError("no"))), self.assertRaises(PermissionError):
                list(adopt._walk_safe(base / "overwrite"))
        with _T_D() as td:
            mo2, game, bak, docs = (Path(td, k) for k in ("MO2", "Game", "Bak", "Docs"))
            _puts(mo2, (("ModOrganizer.ini", "[General]\nselected_profile=Orig\ngamePath=\n"),
                        ("profiles/Orig/modlist.txt", "# hdr\n-DBW_Adopted_Overlay\n+MixBad\n+LowBad\n+ZeroMeta\n-DynDOLOD_Output\n"),
                        ("profiles/Orig/plugins.txt", "*OptPatch.esp\n*LowMod.esp\n"),
                        ("profiles/Orig/settings.ini", "[General]\nLocalSaves=false\nLocalSettings=false\nAutomaticArchiveInvalidation=false\n")))
            adopt._write_profile_settings(mo2 / "profiles/Orig/settings.ini", mo2 / "profiles/Orig/settings_out.ini", True)
            so = (mo2 / "profiles/Orig/settings_out.ini").read_text("utf-8")
            at("local_saves=true" in so and "local_settings=true" in so and "AutomaticArchiveInvalidation=true" in so
               and "LocalSaves=" not in so and "AutomaticArchiveInvalidation=false" not in so)
            _aerr(self, "GAME_ROOT_NOT_FOUND", lambda: adopt.adopt_existing_mo2(mo2_path=mo2, backup_root=bak, documents_dir=docs, version_fn=_v17))
            put(game / "SkyrimSE.exe", b"MZ")
            _puts(mo2, (("mods/MixBad/SKSE/Plugins/shared.dll", b"GOOD"), ("mods/MixBad/SKSE/Plugins/extra.dll", b"BAD"),
                        ("mods/LowBad/SKSE/Plugins/shared.dll", b"BAD"), ("mods/LowBad/LowMod.esp", _pb([]))))
            skse_p = lambda p, runtime=None: {"compatible": b"GOOD" in Path(p).read_bytes(), "status": "OK"}
            _aerr(self, "HYBRID_DLL_PLUGIN_CONFLICT", lambda: adopt.run_four_point_gate(
                game, mo2 / "mods", ["MixBad", "LowBad"], active_plugins=["LowMod.esp"], version_fn=_v17, skse_parser=skse_p))
            _puts(mo2, (("mods/LowBad/SKSE/Plugins/shared.dll", b"GOOD"),
                        ("mods/ZeroMeta/meta.ini", "[General]\nmodid=0\nfileid=0\n[installedFiles]\n1\\modid=0\n1\\fileid=0\n"),
                        ("mods/ZeroMeta/OptPatch.esp", _pb([])), ("mods/ZeroMeta/SkyUI_SE.esp", _pb([])), ("overwrite/u.ini", b"U")))
            res = adopt.adopt_existing_mo2(mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs, version_fn=_v17, skse_parser=skse_p, ts="20261229-333333")
            dst = mo2 / "profiles/Orig-DBW"
            ml = (dst / "modlist.txt").read_text("utf-8").splitlines()
            at("+DBW_Adopted_Overlay" in ml and "-DBW_Adopted_Overlay" not in ml
               and ml.index("+Adopted_Overwrite_User_20261229-333333") < ml.index("-DynDOLOD_Output")
               and "MixBad" not in res["aliases"] and "DBW_Adopted_Overlay" not in res["aliases"])
            _puts(mo2, (("mods/NewDBWMod/New.esp", _pb([])), ("mods/DynGenOut/Dyn.esp", _pb([]))))
            put(dst / "modlist.txt", "\n".join([ml[0], "+NewDBWMod", "+DynGenOut", *ml[1:]]) + "\n")
            ctx = _NS(mo2=mo2, profile="Orig-DBW", profile_dir=dst)
            eff = {e["name"]: e for e in adopt.effective_entries(ctx, [
                {"name": "NewDBWMod", "modid": 0, "fileid": 0}, {"name": "MixBad", "modid": 777, "fileid": 1},
                {"name": "ZeroMeta", "plugins": ["skyui_se.esp"], "disabled_plugins": ["optpatch.esp"]}])}
            at(not eff["NewDBWMod"].get("adopted_immutable") and not adopt.is_adopted_immutable({"name": "NonNexus", "modid": 0, "fileid": 0}, ctx)
               and "MixBad" in eff and "DynGenOut" not in eff)
            ae((["OptPatch.esp", "SkyUI_SE.esp"], []), (eff["ZeroMeta"]["plugins"], eff["ZeroMeta"]["disabled_plugins"]))
        ae((36, 20, 24, 28, 32), (ctypes.sizeof(w32._ADV_COLOR_INFO2), w32._ADV_COLOR_INFO2.val.offset, w32._ADV_COLOR_INFO2.enc.offset,
                                  w32._ADV_COLOR_INFO2.bpc.offset, w32._ADV_COLOR_INFO2.mode.offset))
        def _run_ccd(enc, bpc, mode):
            def sz(_f, np, nm):
                np._obj.value, nm._obj.value = 1, 1
                return 0
            def q(_f, _np, paths, _nm, _modes, _t):
                paths[0].src_luid.low, paths[0].tgt_luid.low, paths[0].hz_num, paths[0].hz_den = 1, 1, 120, 1
                return 0
            def inf(ptr):
                d = ptr._obj
                if d.type == 1:
                    nm = "\\\\.\\DISPLAY1\0".encode("utf-16-le")
                    d.payload[:len(nm)] = nm
                elif d.type == 15: d.payload[:16] = struct.pack("<IIII", 1, enc, bpc, mode)
                return 0
            return next(iter(hw._ccd(sizes=sz, query=q, info=inf).values()))[4:6]
        pol_px = hw.hardware_policy({"adapters": [_D("description vendor_id device_id vram_bytes", "NVIDIA GeForce RTX 4090", 0x10DE, 0x2684, 24 * GIB)],
                                     "proxy_report": {"status": "FAIL"}, "display": _D("width height refresh_hz", 2560, 1440, 144)})
        pol_sw = hw.hardware_policy({"adapters": [], "gpu": {"vendor": "amd", "vram_bytes": 8 * GIB}, "display": _D("width height refresh_hz", 1920, 1080, 60)})
        ae(((True, False), (False, False), (True, True), (False, False), "amd"), (
            _run_ccd(0, 10, 2), _run_ccd(2, 8, 0), _run_ccd(1, 10, 1), (pol_px["trp_enabled"], pol_px["fg_enabled"]), pol_sw["vendor"]))
        with _T_D() as td:
            fdir = Path(td, "drop")
            ex = put(fdir / "tool.exe", b"MZ")
            def bh(p):
                if Path(p) == ex: raise OSError(225, "virus", str(p), 225)
                return "0" * 64
            with pn(su, "hash_file", bh):
                msg = su.defender_hit(fdir, "drop", run=lambda *a, **k: _NS(returncode=1, stdout=b""),
                                      status_fn=lambda: _D("active mode service_running", False, "Passive", False),
                                      av_products_fn=lambda: [_D("displayName instanceGuid productState", "ESET", "{888}", 0x41000)])
            at(msg and "tool.exe" in msg and not ex.exists())
        env_d = boot.isolated_dotnet_env(Path("C:/Tools"), 10, base_env={"Path": r"C:\Windows", "DOTNET_ROOT_X64": r"C:\Bad", "DOTNET_ROOT(x86)": r"C:\Bad32"})
        j_st = _NS(st_file_attributes=0x410, st_reparse_tag=0xA0000003)
        at(el._is_x86_dotnet(r"C:\PROGRAM FILES (X86)\dotnet") and el._is_x86_dotnet(r"C:\PROGRA~2\dotnet")
           and "PATH" in env_d and "Path" not in env_d and "DOTNET_ROOT_X64" not in env_d and "DOTNET_ROOT(x86)" not in env_d
           and env_d["PATH"].startswith(str(Path("C:/Tools/dotnet10")))
           and boot._is_dbw_junction(Path(r"C:\DBW_MO2"), j_st) and not boot._is_dbw_junction(Path(r"C:\Other"), j_st))
        with pn(Path, "is_symlink", lambda _self: (_ for _ in ()).throw(PermissionError("denied"))):
            at(sh.is_unsafe_reparse(Path("C:/fake/path")) and not sh.is_cloud_reparse(Path("C:/fake/path"), _NS(st_file_attributes=0x420, st_reparse_tag=0x9000601A)))
        with pn(w32, "reparse_tag", lambda _p: (_ for _ in ()).throw(AssertionError("should not probe regular file"))):
            af(sh.is_cloud_reparse(Path("C:/fake/reg"), _NS(st_file_attributes=0x20, st_reparse_tag=0)))
        put(self.pf("modlist.txt"), "+CS\n+DT\n+EF\n")
        _puts(self.mo2 / "mods", (("EF/SKSE/Plugins/EngineFixes.toml", "[Patches]\nbMaxStdIO = true\n"), ("DT/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\nFullscreen = false\n")))
        cs_p = self.mp("CS/SKSE/Plugins/CommunityShaders/SettingsUser.json")
        wjson(cs_p, {"Version": "2-0-6-0", "Upscaling": {"upscaleMethod": 3, "frameGenerationMode": 1}, "HDR Display": {"enableHDR": True}})
        base_hw = _D("gpu vram_bytes width height refresh_hz", "NVIDIA RTX 4090", 24 * GIB, 2560, 1440, 144)
        st.tune(self.ctx, hardware={**base_hw, "advanced_color_enabled": True, "wide_color_enforced": False, "hdr10_active": False})
        ae(False, rjson(cs_p)["HDR Display"]["enableHDR"])
        v1_doc = {"Version": "1-3-0", "Upscaling": {**sh.qa_table("tune")["cs_upscale_base"], "upscaleMethod": 3, "qualityMode": 0, "frameGenerationMode": 1,
                                                    "reflexUseFPSLimit": False, "reflexLowLatencyMode": True, "reflexLowLatencyBoost": True, "reflexUseMarkersToOptimize": True}}
        for (sec, k), v in st.CS_FEATURE_SETTINGS.items(): v1_doc.setdefault(sec, {})[k] = v
        wjson(cs_p, v1_doc)
        for hv in (True, False):
            st.tune(self.ctx, dry_run=False, hardware={**base_hw, "hdr10_active": hv})
            af("HDR Display" in rjson(cs_p))
        rules = {g["group"]: g for g in rjson(ROOT / "config/modops-rules.json")["exclusive_groups"]}
        at(192919 not in rules["ui-skin"]["modids"] and 192919 in rules["infinity-ui-framework"]["modids"]
           and not any(_re.search(rules["female-body-mesh"]["match_words"], n, _re.I) for n in ("Bijin Skin - CBBE", "CBBE - 3BA", "CBBE SMP (3BBB)"))
           and not _re.search(rules["male-body-mesh"]["match_words"], "BnP - Male Skin (HIMBO)", _re.I)
           and not _re.search(rules["male-anatomy-framework"]["match_words"], "The New Gentleman - HIMBO Patch", _re.I))
        ents = [{"name": n, "category": c} for n, c in (("BaseTex", "3 Textures: landscape, architecture, clutter"), ("SomePatch", "Patches"),
                                                        ("SomeCHT", "Translation"), ("Custom Tool Output", "Generated"))]
        lo = sort.canonical_14tier_order(ents, disk_order=False)
        slots = {s["slot_id"]: s for s in rjson(ROOT / "config/renewal-slots.json")["slots"]}
        ae((["BaseTex", "SomePatch", "SomeCHT", "Custom Tool Output"], list(reversed(lo)), "2 UI, HUD, QoL", ("Body, Face, and Hair", False)), (
            lo, sort.canonical_14tier_order(ents, disk_order=True), slots["quick-wheel-menu-dll-fix"]["category"],
            (slots["character-face-details"]["nexus_category"], slots["character-face-details"]["save_safe_default"]),
        ))
        put(self.mp("M_C/Textures/a_cached.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        tc = put(self.base / "texconv_r3.exe", b"MZ")
        r_ok = size.build_vram_texture_overlay(
            self.ctx, tier="2K", texconv_exe=tc, active_mods_low_to_high=["M_C"],
            run=_mk_tc([], chk=lambda od: at(od.name.startswith(".tc-") and od.parent == self.mp("DBW_VRAM_Optimized_2K"))),
        )
        put(self.mp("M_C/Textures/b_new.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        with self.assertRaisesRegex(ValueError, "TEXCONV_MISSING"):
            size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=None, active_mods_low_to_high=["M_C"])
        ae(["Textures/a_cached.dds"], r_ok["converted"])
        at(self.mp("DBW_VRAM_Optimized_2K/Textures/a_cached.dds").is_file() and "textures/a_cached.dds" in rjson(Path(r_ok["manifest_path"]))["entries"])
