import json
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, ROOT, ae, af, ain, at, md, pm, pn, po, put, rjson, wjson
from _helpers import plugin_bytes
import modops
import modops_adopt as adopt
import modops_bootstrap as boot
import modops_elevate as el
import modops_hardware as hw
import modops_selfupdate as su
import modops_size as size
import modops_sort as sort
import modops_sources as src
import modops_stability as st
import modops_win32 as w32

GIB = 1 << 30


def _lz4_literal_block(payload):
    n = len(payload)
    if n < 15:
        return bytes([n << 4]) + payload
    extra, rem = bytearray(), n - 15
    while rem >= 255:
        extra.append(255)
        rem -= 255
    extra.append(rem)
    return bytes([0xF0]) + bytes(extra) + payload


def _make_ess(regular, light=(), *, comp=2, version=12, form_ver=78, shot=(2, 2)):
    w_s = lambda s: struct.pack("<H", len(b := s.encode("utf-8"))) + b
    pinfo = bytearray([len(regular)])
    for r in regular:
        pinfo += w_s(r)
    if form_ver >= 78:
        pinfo += struct.pack("<H", len(light))
        for lt in light:
            pinfo += w_s(lt)
    body = struct.pack("<BI", form_ver, len(pinfo)) + bytes(pinfo) + b"\x00" * 16
    hdr = struct.pack("<I", version) + b"\x00" * 12 + struct.pack("<IIH", shot[0], shot[1], comp)
    shot_bytes = b"\x7f" * ((4 if version >= 12 else 3) * shot[0] * shot[1])
    if comp == 0:
        packed = body
    elif comp == 1:
        z = zlib.compress(body)
        packed = struct.pack("<II", len(body), len(z)) + z
    elif comp == 2:
        lz = _lz4_literal_block(body)
        packed = struct.pack("<II", len(body), len(lz)) + lz
    else:
        packed = struct.pack("<II", len(body), 4) + b"BAD!"
    return b"TESV_SAVEGAME" + struct.pack("<I", len(hdr)) + hdr + shot_bytes + packed


def _make_dds(w, h, *, fourcc=b"DX10", dxgi_fmt=98, res_dim=3, misc_flag=0, caps2=0, pf_flags=0x4):
    hdr = bytearray(128)
    hdr[0:4] = b"DDS "
    struct.pack_into("<I", hdr, 4, 124)
    struct.pack_into("<III", hdr, 12, h, w, 0)
    struct.pack_into("<I", hdr, 28, 1)
    struct.pack_into("<I", hdr, 76, 32)
    struct.pack_into("<I", hdr, 80, pf_flags)
    hdr[84:88] = fourcc
    struct.pack_into("<I", hdr, 112, caps2)
    if fourcc == b"DX10":
        hdr += struct.pack("<IIIII", dxgi_fmt, res_dim, misc_flag, 1, 0)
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
        basic = {"description": "Microsoft Basic Render Driver", "vendor_id": 0x1414,
                 "device_id": 0x008C, "vram_bytes": 64 * GIB, "flags": 2, "luid": [0, 99]}
        resolutions = ((1920, 1080), (2560, 1440), (3840, 2160), (3440, 1440))
        color_modes = (
            ("sdr", {"advanced_color_enabled": False, "wide_color_enforced": False, "hdr_active": False}, False),
            ("hdr10", {"advanced_color_enabled": True, "wide_color_enforced": False,
                       "peak_nits": 1000.0, "sdr_white_nits": 203.2}, True),
            ("acm24h2", {"advanced_color_enabled": True, "wide_color_enforced": True,
                         "peak_nits": 1000.0, "sdr_white_nits": 203.2}, False),
        )
        vrr_modes = ((60, False), (240, True))
        checked = 0
        for desc, vid, did, vgb, rgb, up_name, fg_fam, exp_trp in GPU_MATRIX:
            ad = {"description": desc, "vendor_id": vid, "device_id": did,
                  "vram_bytes": int(vgb * GIB), "flags": 0, "luid": [0, 1]}
            for w, h in resolutions:
                for _cname, cdict, exp_hdr in color_modes:
                    for hz, vrr in vrr_modes:
                        rep = {"adapters": [basic, ad],
                               "display": {"width": w, "height": h, "refresh_hz": hz, "vrr": vrr, **cdict},
                               "system": {"ram_bytes": int(rgb * GIB), "storage_hdd": False}}
                        pol = hw.hardware_policy(rep)
                        checked += 1
                        ae((up_name, fg_fam, exp_trp, exp_hdr),
                           (pol["upscale_name"], pol["fg_family"], pol["trp_eligible"], pol["hdr10_active"]))
                        af(pol["trp_enabled"] and pol["cs_upscaler_enabled"])
                        ae(pol["trp_enabled"], not pol["trp_suppressed"])
                        ae("trp" if exp_trp else "cs", pol["upscaler_owner"])
                        at(0.0 < pol["usable_tex_vram_gb"] < vgb)
                        ae(w == 3440, pol["ultrawide_patches"])
                        if exp_hdr:
                            ae((1000.0, 203.2), (pol["peak_nits"], pol["sdr_white_nits"]))
        ae(17 * 4 * 3 * 2, checked)

    def test_edid_clamp_acm_helper_and_autohdr_2096_merge(self):
        ae((800.0, 200.0), hw.clamp_edid_luminance(0.0, 0.0))
        ae((800.0, 200.0), hw.clamp_edid_luminance(1499.0, 1500.0))
        ae((800.0, 250.0), hw.clamp_edid_luminance(10000.0, 250.0))
        ae((1000.0, 203.2), hw.clamp_edid_luminance(1000.0, 203.2))
        def fake_info(ptr):
            ptr._obj.val = 0b0111  # supported + enabled + wideColorEnforced (ACM)
            return 0
        acm = w32.display_advanced_color_info((0, 1), 1, info_fn=fake_info)
        ae((True, True, False), (acm["advanced_color_enabled"], acm["wide_color_enforced"], acm["hdr10_active"]))
        merged = hw._autohdr_off_value("GpuPreference=2;AutoHDREnable=2097;")
        ae("GpuPreference=2;AutoHDREnable=2096;", merged)
        af(hw.read_autohdr(r"C:\Games\SkyrimSE.exe", values={r"c:\games\skyrimse.exe": merged}))
        at(hw.entry_hardware_eligible({"hardware_requires": {"trp_eligible": True}}, {"trp_eligible": True}))
        af(hw.entry_hardware_eligible({"hardware_requires": {"trp_eligible": True}}, {"trp_eligible": False}))

    def test_tune_bidirectional_cs_trp_mutex_and_arc_xess(self):
        for rel, body in (
            ("Engine/SKSE/Plugins/EngineFixes.toml", "[Patches]\n"),
            ("Display/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\n"),
            ("TRP/SKSE/Plugins/TheosRenderPipeline.dll", b"stub"),
            ("TRP/SKSE/Plugins/TheosRenderPipeline.ini", "[Settings]\nEnable=true\nUpscaleType=0\n"),
        ):
            put(self.mp(rel), body)
        cs_p = self.mp("CS/SKSE/Plugins/CommunityShaders/SettingsUser.json")
        wjson(cs_p, {"Version": "2-0-6-0", "Upscaling": {"upscaleMethod": 2, "upscaleMethodNoDLSS": 2},
                     "Presets": {"baselinePackIds": ["My Pack", "Theos Render Pipeline"]}})
        put(self.pf("modlist.txt"), "+Engine\n+Display\n+TRP\n+CS\n")
        # Intel Arc B580 (12G): TRP disabled & stripped from baselinePackIds, CS gets XeSS (1)
        hard_arc = {"width": 2560, "height": 1440, "refresh_hz": 144, "vrr": True, "vendor": "intel",
                    "gpu": "Intel(R) Arc(TM) B580 Graphics", "vram_bytes": 12 * GIB, "upscale_method": 1, "fg_family": "fsr_fg"}
        res = st.tune(self.ctx, dry_run=True, hardware=hard_arc)
        vals = {(Path(f["path"]).name, r["section"], r["key"]): r["new"] for f in res["files"] for r in f["settings"]}
        ae((False, "false", "3", 1, ["My Pack"]), (
            res["trp"], vals[("TheosRenderPipeline.ini", "Settings", "Enable")],
            vals[("TheosRenderPipeline.ini", "Settings", "UpscaleType")],
            vals[("SettingsUser.json", "Upscaling", "upscaleMethod")],
            vals[("SettingsUser.json", "Presets", "baselinePackIds")],
        ))
        # RTX 4060 8G (<12 GB): TRP suppressed!
        hard_4060 = {"width": 1920, "height": 1080, "refresh_hz": 144, "vrr": True, "vendor": "nvidia",
                     "gpu": "NVIDIA GeForce RTX 4060", "vram_bytes": 8 * GIB, "upscale_method": 3, "fg_family": "dlss_g"}
        af(st.tune(self.ctx, dry_run=True, hardware=hard_4060)["trp"])


class FreshPcUnblockers(unittest.TestCase):
    def test_onedrive_0x00441000_hydration_success_and_error_codes(self):
        with tempfile.TemporaryDirectory() as td:
            src_s, dst_s = Path(td, "cloud_saves"), Path(td, "profile_saves")
            ess, skse = src_s / "Save1.ess", src_s / "Save1.skse"
            put(ess, _make_ess(["Skyrim.esm"]))
            put(skse, b"SKSEDATA")
            fake_st = SimpleNamespace(st_file_attributes=0x00441000, st_reparse_tag=0)
            with pn(os, "lstat", lambda p: fake_st):
                at(boot.is_onedrive_cloud_placeholder(ess))
                ok_res = boot.hydrate_onedrive_saves(src_s, dst_s, hydrate_fn=lambda p, timeout_s=30.0: {"ok": True})
            ae(("OK", True, ["Save1.ess", "Save1.skse"], ["Save1.ess", "Save1.skse"]),
               (ok_res["status"], ok_res["local_saves"], ok_res["hydrated"], ok_res["copied"]))
            for code in (362, 364, 389, 32):
                err = OSError("cloud err")
                err.winerror = code
                def fail_hyd(_p, timeout_s=30.0, _e=err):
                    raise _e
                with pn(os, "lstat", lambda p: fake_st):
                    bad = boot.hydrate_onedrive_saves(src_s, Path(td, f"dst_{code}"), hydrate_fn=fail_hyd)
                ae(("FAILED", code), (bad["status"], bad["failed"][0]["winerror"]))

    def test_isolated_dotnet_8_and_10_env_does_not_mutate_os_environ(self):
        with tempfile.TemporaryDirectory() as td:
            tools = Path(td, "tools")
            for major in (8, 10):
                put(tools / f"dotnet{major}/dotnet.exe", b"MZ")
                md(tools / f"dotnet{major}/shared/Microsoft.WindowsDesktop.App/{major}.0.12")
            ctx = SimpleNamespace(tools=tools, mo2=Path(td))
            before = os.environ.get("DOTNET_ROOT")
            with po(el.shutil, "which", None):
                r8, env8 = boot.ensure_isolated_dotnet(ctx, major=8, desktop=True)
                r10, env10 = boot.ensure_isolated_dotnet(ctx, major=10, desktop=True)
            ae((tools / "dotnet8", tools / "dotnet10"), (r8, r10))
            ae((str(r8), "0", str(r10), "0"),
               (env8["DOTNET_ROOT"], env8["DOTNET_MULTILEVEL_LOOKUP"], env10["DOTNET_ROOT"], env10["DOTNET_MULTILEVEL_LOOKUP"]))
            ae(before, os.environ.get("DOTNET_ROOT"))

    def test_locale_free_defender_and_securitycenter2_gate(self):
        with tempfile.TemporaryDirectory() as td:
            payload = put(Path(td, "tool.exe"), b"signed-binary")
            sha = modops.hash_file(payload)
            sc = Path(td, "MpCmdRun.exe")
            put(sc, b"MZ")
            mk_run = lambda rc: lambda argv, **kw: SimpleNamespace(returncode=rc, stdout=b"\xff\xfe non-english")
            # 1. rc == 0 + exists + SHA-256 -> PASS even with non-English output
            ae(("PASS", "CLEAN"), (
                (r1 := su.verify_payload_av(payload, expected_sha256=sha, run=mk_run(0), scanner=sc))["status"], r1["code"]))
            # 2. rc != 0 + active Defender -> hard fail
            active_def = lambda: {"active": True, "mode": "Normal", "service_running": True}
            ae("AV_THREAT_OR_SCAN_FAILURE", su.verify_payload_av(
                payload, expected_sha256=sha, run=mk_run(1), scanner=sc, status_fn=active_def)["code"])
            # 3. rc != 0 + status query fails -> hard fail
            ae("AV_THREAT_OR_SCAN_FAILURE", su.verify_payload_av(
                payload, expected_sha256=sha, run=mk_run(1), scanner=sc, status_fn=lambda: None)["code"])
            # 4. Passive Defender + Defender GUID only OR disabled/outdated 3rd party -> hard fail
            passive = lambda: {"active": False, "mode": "Passive", "service_running": False}
            bad_prods = (
                [{"displayName": "Windows Defender", "instanceGuid": su.DEFENDER_GUID.upper(), "productState": 0x41000}],
                [{"displayName": "OldAV", "instanceGuid": "{22222222-2222-2222-2222-222222222222}", "productState": 0x41010}],
                [{"displayName": "OffAV", "instanceGuid": "{33333333-3333-3333-3333-333333333333}", "productState": 0x40000}],
            )
            for prods in bad_prods:
                ae("AV_THREAT_OR_SCAN_FAILURE", su.verify_payload_av(
                    payload, expected_sha256=sha, run=mk_run(1), scanner=sc, status_fn=passive, av_products_fn=lambda p=prods: p)["code"])
            # 5. Passive Defender + healthy non-Defender AV + Authenticode + MOTW read -> PASS
            good_av = lambda: [{"displayName": "Kaspersky", "instanceGuid": "{44444444-4444-4444-4444-444444444444}", "productState": 0x41000}]
            r_ok = su.verify_payload_av(payload, expected_sha256=sha, run=mk_run(1), scanner=sc,
                                        status_fn=passive, av_products_fn=good_av, signed_fn=lambda p: True)
            ae(("PASS", "CLEAN_THIRD_PARTY_AV", "Kaspersky"), (r_ok["status"], r_ok["code"], r_ok["engine"]))
            # 6. WinError 225/226/5 on MOTW read -> AV_THREAT_DETECTED
            for we in (225, 226, 5):
                err = OSError("blocked")
                err.winerror = we
                def bad_hash(_p, _e=err):
                    raise _e
                with pn(su, "hash_file", bad_hash):
                    ae("AV_THREAT_DETECTED", su._motw_sync_read(payload, sha))

    def test_max_path_255_247_budget_and_junction_rewrite(self):
        with tempfile.TemporaryDirectory() as td:
            short = Path("D:/MO2")
            ok_b = boot.check_install_path_budget(short, entries=[])
            ae((True, 255, 247), (ok_b["ok"], ok_b["file_limit"], ok_b["dir_limit"]))
            long_root = Path(td, "VeryLongFolderName_0123456789_ABCDEFGHIJ_KLMNOPQRST")
            bad_b = boot.check_install_path_budget(long_root, entries=[])
            af(bad_b["ok"])
            at(bad_b["max_file_path"] > 255 or bad_b["max_parent_dir_path"] > 247)
            ini_p = put(long_root / "ModOrganizer.ini",
                        f"[Settings]\nbase_directory={long_root}\nmod_directory={long_root}\\mods\n"
                        f"[customExecutables]\n1\\binary={long_root}\\tools\\skse.exe\n")
            created = []
            res = boot.create_short_mo2_junction(long_root, target_drive="E:",
                                                 create_junction_fn=lambda j, t: created.append((j, t)))
            ae(("OK", r"E:\DBW_MO2", [(r"E:\DBW_MO2", os.path.abspath(str(long_root)))]),
               (res["status"], res["junction"], created))
            txt = ini_p.read_text("utf-8")
            at("E:/DBW_MO2" in txt and str(long_root) not in txt and Path(res["ini_backup"]).is_file())


class AdoptCloneFirst(unittest.TestCase):
    def test_ess_v12_lz4_zlib_raw_and_corrupt_fail_closed(self):
        reg, light = ["Skyrim.esm", "Update.esm", "MyMod.esp"], ["LightPatch.esl", "Mini.esp"]
        for comp in (0, 1, 2):
            got = adopt.parse_ess_masters(_make_ess(reg, light, comp=comp))
            ae((12, 78, comp, reg, light, [*reg, *light]),
               (got["version"], got["form_version"], got["compression"],
                got["regular_masters"], got["light_masters"], got["all_masters"]))
        for bad in (b"NOT_A_SAVE", _make_ess(reg, comp=3), _make_ess(reg, comp=2)[:-10]):
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.parse_ess_masters(bad)
            ae("ESS_MASTER_PARSE_FAILED", cm.exception.code)

    def test_discovery_base_directory_and_multi_instance_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            inst1, inst2, custom_base = Path(td, "MO2_A"), Path(td, "MO2_B"), Path(td, "CustomBase")
            md(custom_base / "mods")
            md(custom_base / "profiles/Main")
            put(inst1 / "ModOrganizer.ini",
                f"[Settings]\nbase_directory=@ByteArray({str(custom_base).replace(chr(92), '/')})\n"
                "mod_directory=%BASE_DIR%/mods\n[General]\nselected_profile=Main\n")
            put(inst2 / "ModOrganizer.ini", "[General]\nselected_profile=Other\n")
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.discover_existing_mo2(candidates=[inst1, inst2], local_appdata=Path(td, "empty"))
            ae("MULTIPLE_MO2_INSTANCES", cm.exception.code)
            got = adopt.discover_existing_mo2(mo2_path=inst1)
            ae((os.path.abspath(str(custom_base)), os.path.abspath(str(custom_base / "mods")), "Main"),
               (got["base_dir"], got["mods_dir"], got["selected_profile"]))

    def test_four_point_gate_hybrid_veto_and_strip_clone(self):
        with tempfile.TemporaryDirectory() as td:
            game, mods, bak = Path(td, "Game"), Path(td, "MO2/mods"), Path(td, "Bak")
            put(game / "SkyrimSE.exe", b"MZ")
            put(game / "Data/Skyrim.esm", plugin_bytes([]))
            put(game / "Data/StrayManualMod.esp", plugin_bytes([]))
            put(game / "d3d11.dll", b"enb-dll")
            put(mods / "PureBadDLL/SKSE/Plugins/old.dll", b"MZ")
            put(mods / "HybridMod/SKSE/Plugins/bad_hyb.dll", b"MZ")
            put(mods / "HybridMod/Hybrid.esp", plugin_bytes([]))
            fake_parse = lambda p, runtime=None: {"compatible": False, "status": "HEADER_BAD", "reason": "pre-1.7"}
            # (a) Wrong PE runtime fails
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.run_four_point_gate(game, mods, ["PureBadDLL"], version_fn=lambda _: "1.6.1170.0", skse_parser=fake_parse)
            ae("RUNTIME_VERSION_MISMATCH", cm.exception.code)
            # (b) Root ENB fails closed unless --quarantine-root-enb
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.run_four_point_gate(game, mods, ["PureBadDLL"], version_fn=lambda _: "1.7.104.0", skse_parser=fake_parse)
            ae("ROOT_ENB_DETECTED", cm.exception.code)
            # (d) Hybrid DLL + save_pinned plugin vetoes silent disable
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.run_four_point_gate(
                    game, mods, ["PureBadDLL", "HybridMod"], save_pinned=["Hybrid.esp"],
                    quarantine_root_enb=True, backup_root=bak, version_fn=lambda _: "1.7.104.0", skse_parser=fake_parse,
                )
            ae("HYBRID_DLL_PLUGIN_CONFLICT", cm.exception.code)
            # With --allow-dll-strip-clone: creates DBW_NoDLL_HybridMod without touching original HybridMod!
            put(game / "d3d11.dll", b"enb-dll")
            res = adopt.run_four_point_gate(
                game, mods, ["PureBadDLL", "HybridMod"], save_pinned=["Hybrid.esp"],
                quarantine_root_enb=True, allow_dll_strip_clone=True, backup_root=bak,
                version_fn=lambda _: "1.7.104.0", skse_parser=fake_parse,
            )
            ae(["StrayManualMod.esp"], res["stray_data_files"])
            ae(["PureBadDLL"], [r["mod"] for r in res["auto_disabled_dll_mods"]])
            ae(["DBW_NoDLL_HybridMod"], [r["clone_mod"] for r in res["stripped_clones"]])
            at((mods / "HybridMod/SKSE/Plugins/bad_hyb.dll").is_file())
            af((mods / "DBW_NoDLL_HybridMod/SKSE/Plugins/bad_hyb.dll").exists())
            at((mods / "DBW_NoDLL_HybridMod/Hybrid.esp").is_file() and len(res["warnings"]) == 1)

    def test_full_adoption_multi_profile_overwrite_split_barrier_and_bit_for_bit_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            mo2, game, bak, docs = Path(td, "MO2"), Path(td, "Game"), Path(td, "Backups"), Path(td, "Docs")
            put(mo2 / "ModOrganizer.ini", f"[General]\nselected_profile=UserMain\ngamePath={game}\n")
            put(game / "SkyrimSE.exe", b"MZ")
            put(game / "d3d11.dll", b"ENB-ORIGINAL-BYTES")
            put(game / "Data/Skyrim.esm", plugin_bytes([]))
            # User mods: UserA (+enabled with meta.ini alias), UserOff (-disabled)
            put(mo2 / "mods/UserA/UserA.esp", plugin_bytes([]))
            put(mo2 / "mods/UserA/meta.ini", "[General]\nmodid=12345\nfileid=67890\n[installedFiles]\n1\\modid=12345\n1\\fileid=67890\n")
            put(mo2 / "mods/UserOff/UserOff.esp", plugin_bytes([]))
            # Two pre-existing profiles: UserMain (with LocalSaves=true) and AltProfile
            ml_main = "# This file was automatically generated by Mod Organizer.\n+UserA\n-UserOff\n"
            ml_alt = "# Alt header\n+UserA\n"
            put(mo2 / "profiles/UserMain/modlist.txt", ml_main)
            put(mo2 / "profiles/UserMain/plugins.txt", "*UserA.esp\nUserOff.esp\n")
            put(mo2 / "profiles/UserMain/settings.ini", "[Settings]\nlocal_saves=true\nlocal_settings=true\n")
            put(mo2 / "profiles/UserMain/skyrim.ini", "[General]\nsLanguage=ENGLISH\n")
            put(mo2 / "profiles/UserMain/saves/Char1.ess", _make_ess(["Skyrim.esm", "UserA.esp"], ["Light.esl"], comp=2))
            put(mo2 / "profiles/UserMain/saves/Char1.skse", b"CO-SAVE")
            put(mo2 / "profiles/AltProfile/modlist.txt", ml_alt)
            # Overwrite files: ephemeral log/cache, generator artifact, user config
            put(mo2 / "overwrite/ShaderCache/s1.bin", b"CACHE")
            put(mo2 / "overwrite/skse.log", b"LOG")
            put(mo2 / "overwrite/Nemesis_Engine/cache.txt", b"NEMESIS")
            put(mo2 / "overwrite/SKSE/Plugins/my_mcm.ini", b"USER_CFG")

            enb_sha = modops.hash_file(game / "d3d11.dll")
            ml_main_sha = modops.hash_file(mo2 / "profiles/UserMain/modlist.txt")
            ml_alt_sha = modops.hash_file(mo2 / "profiles/AltProfile/modlist.txt")
            ov_user_sha = modops.hash_file(mo2 / "overwrite/SKSE/Plugins/my_mcm.ini")

            res = adopt.adopt_existing_mo2(
                mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs,
                quarantine_root_enb=True, version_fn=lambda _: "1.7.104.0", ts="20261229-010203",
            )
            dst_prof = mo2 / "profiles/UserMain-DBW"
            # Verify line-2 TOP insertion (+Gen then +User) in EVERY pre-existing profile
            for prof_name in ("UserMain", "AltProfile"):
                lines = (mo2 / "profiles" / prof_name / "modlist.txt").read_text("utf-8").splitlines()
                ae(["+Adopted_Overwrite_Gen_20261229-010203", "+Adopted_Overwrite_User_20261229-010203"], lines[1:3])
            # In UserMain-DBW: +User enabled, -Gen disabled, ZERO .modops-install.json in user folder!
            dbw_lines = (dst_prof / "modlist.txt").read_text("utf-8").splitlines()
            ain("+Adopted_Overwrite_User_20261229-010203", dbw_lines)
            ain("-Adopted_Overwrite_Gen_20261229-010203", dbw_lines)
            af((mo2 / "mods/UserA/.modops-install.json").exists())
            at((dst_prof / "saves/Char1.ess").is_file() and (dst_prof / "skyrim.ini").is_file())
            # 3-key ownership marker accepted by require_owned_profile!
            marker = rjson(dst_prof / ".modops-minimal-profile.json")
            ae({"schema": "modops.minimal-profile.v1", "profile": "UserMain-DBW", "mode": "adopted"}, marker)
            ctx = SimpleNamespace(mo2=mo2, profile="UserMain-DBW", profile_dir=dst_prof, dry=True)
            modops.require_owned_profile(ctx)
            # Active-only effective_entries + (modid, fileid) alias + write barrier + overlay routing
            eff = adopt.effective_entries(ctx, [
                {"name": "CatalogueAliasName", "modid": 12345, "fileid": 67890, "plugins": ["UserA.esp"]},
                {"name": "UserOff", "plugins": ["UserOff.esp"]},
            ])
            ae(("UserA", True), (eff[0]["adopted_folder"], adopt.is_adopted_immutable(eff[0], ctx)))
            af(any(e.get("name") == "UserOff" or e.get("adopted_folder") == "UserOff" for e in eff))
            af(modops._requires_install(ctx, eff[0]))
            tw = adopt.route_adopted_tweak(ctx, "SKSE/Plugins/tweak.ini", "k=1\n")
            at(tw.is_file() and adopt.OVERLAY_MOD in tw.parts)
            # 254 full / 4096 light slot gate
            af(adopt.check_plugin_slot_gate([f"F{i}.esp" for i in range(251)], reserve_full=4)["ok"])
            at(adopt.check_plugin_slot_gate([f"L{i}.esl" for i in range(4096)], reserve_full=4)["ok"])
            af(adopt.check_plugin_slot_gate([f"L{i}.esl" for i in range(4097)], reserve_full=4)["ok"])
            # Bit-for-bit --rollback!
            rb = adopt.rollback_adoption(res["rollback_manifest"])
            ae("RESTORED", rb["status"])
            ae((enb_sha, ml_main_sha, ml_alt_sha, ov_user_sha), (
                modops.hash_file(game / "d3d11.dll"), modops.hash_file(mo2 / "profiles/UserMain/modlist.txt"),
                modops.hash_file(mo2 / "profiles/AltProfile/modlist.txt"),
                modops.hash_file(mo2 / "overwrite/SKSE/Plugins/my_mcm.ini"),
            ))
            af(dst_prof.exists())


class CanonicalOrderRenewalAndTexconv(FakeMO2, unittest.TestCase):
    def test_canonical_14tier_order_asset_keys_tarjan_aio_and_other_bucket(self):
        entries = [
            {"name": "Core Fix", "category": "1 Fixes, engine and SKSE frameworks"},
            {"name": "Patch 3 Masters", "category": "Patches"},
            {"name": "Patch 1 Master", "category": "Patches"},
            {"name": "External CHT Pack", "category": "Translation"},
            {"name": "DynDOLOD Output", "category": "Generated"},
            {"name": "TexGen Output", "category": "Generated"},
            {"name": "PGPatcher Output", "category": "Generated"},
            {"name": "EasyNPC Output", "category": "Generated"},
            {"name": "Pandora Output", "category": "Generated"},
            {"name": "BodySlide Output", "category": "Generated"},
            {"name": "ModOps - Conflict Patch", "category": "Generated"},
            {"name": "ModOps - UDR Undelete", "category": "Generated"},
            {"name": "ModOps - Face Forward", "category": "Generated"},
            {"name": "ModOps - CHT Fill", "category": "Generated"},
            {"name": "ModOps_LOD_Patch", "category": "Generated"},
            {"name": "ModOps_CHT_OAR", "category": "Generated"},
            {"name": "ModOps_OAR_Overrides", "category": "Generated"},
            {"name": "DBW_Adopted_Overlay", "category": "Generated"},
            {"name": "DBW_VRAM_Optimized_2K", "category": "Generated"},
        ]
        disk = sort.canonical_14tier_order(entries, masters_by_mod={"Patch 3 Masters": 3, "Patch 1 Master": 1})
        # Index 0 = highest VFS priority (Theme 14b end), index -1 = lowest (Theme 01)
        expected_high_to_low = [
            "DBW_VRAM_Optimized_2K", "DBW_Adopted_Overlay", "ModOps_OAR_Overrides", "ModOps_CHT_OAR",
            "ModOps_LOD_Patch", "ModOps - CHT Fill", "ModOps - Face Forward", "ModOps - UDR Undelete",
            "ModOps - Conflict Patch", "DynDOLOD Output", "TexGen Output", "PGPatcher Output",
            "EasyNPC Output", "Pandora Output", "BodySlide Output", "External CHT Pack",
            "Patch 3 Masters", "Patch 1 Master", "Core Fix",
        ]
        ae(expected_high_to_low, disk)
        # Namespaced loose:/bsa: asset keys + Tarjan SCC + AIO breadth + *.other subcategory
        put(self.mp("LooseMod/textures/wall/a.dds"), b"x")
        ak = sort._asset_keys(self.mp("LooseMod"))
        at("loose:textures/wall/a.dds" in ak and "*textures/wall/a" in ak)
        sccs = sort.tarjan_scc({"a": ["b"], "b": ["a"], "c": ["b"]})
        at(any(set(c) == {"a", "b"} for c in sccs))
        aio = sort.classify_aio_breadth({"loose:textures/landscape/a.dds", "loose:textures/architecture/b.dds",
                                         "loose:textures/clutter/c.dds"})
        ae(("aio", 3), (aio["kind"], aio["breadth"]))
        cat3 = "3 Textures: landscape, architecture, clutter"
        ae((cat3, "3.other"), size.classify_subcategory({"name": "Zzz Unmatched Misc Mod", "category": cat3}))

    def test_split_renewal_slots_acyclic_chains_and_tes4_reverse_master_veto(self):
        cfg = src._slots_cfg()
        smap = {s["slot_id"]: s for s in cfg["slots"]}
        # Complementary splits exist and are non-exclusive where appropriate
        at({"ocean-ice-shader", "quick-wheel-menu-dll-fix", "quick-wheel-menu-theme", "character-face-details",
            "leveled-list-loot", "container-loot-merger", "currency-overhaul", "barter-economy",
            "crafting-overhaul", "npc-crafting-service"} <= set(smap))
        af(smap["character-face-details"]["exclusive"])
        af(smap["bugfix-foundation"]["exclusive"])
        at(any(c["id"] == "simplicity-of-sea" for c in smap["water-overhaul"]["known_candidates"]))
        af(any(c["id"] == "wheeler-refined-167380" for c in smap["quick-wheel-menu"]["known_candidates"]))
        at(any(c["id"] == "wheeler-refined-167380" for c in smap["quick-wheel-menu-dll-fix"]["known_candidates"]))
        rules = rjson(ROOT / "config/modops-rules.json")
        eg_names = {g["group"] for g in rules["exclusive_groups"]}
        at({"female-body-mesh", "male-body-mesh", "male-anatomy-framework"} <= eg_names and "body" not in eg_names)
        # Acyclic upgrade_chains check
        at(src.validate_upgrade_chains_acyclic(cfg)["ok"])
        cyc_cfg = {"upgrade_chains": [
            {"id": "c1", "legacy": "^Alpha\\b", "successor": "^Beta\\b"},
            {"id": "c2", "legacy": "^Beta\\b", "successor": "^Alpha\\b"},
        ], "slots": []}
        af(src.validate_upgrade_chains_acyclic(cyc_cfg)["ok"])
        # TES4 reverse-master veto
        dep_esp = put(self.mp("Addon/Dep.esp"), plugin_bytes([], masters=("Skyrim.esm", "OldMod.esp")))
        veto = src.tes4_reverse_master_veto(["OldMod.esp"], {"Dep.esp": dep_esp})
        ae((True, "TES4_REVERSE_MASTER_DEPENDENCY", {"oldmod.esp": ["Dep.esp"]}),
           (veto["vetoed"], veto["reason"], veto["dependents"]))

    def test_dds_dx10_parse_sepalpha_format_preservation_and_manifest_prune(self):
        # 1. UNORM diffuse MUST stay BC7_UNORM (never promoted to SRGB!)
        u_dds = size.parse_dds_header(_make_dds(4096, 4096, dxgi_fmt=98))
        ae((4096, 4096, "BC7_UNORM", False, False, False),
           (u_dds["width"], u_dds["height"], u_dds["format_name"], u_dds["is_srgb"], u_dds["is_cubemap"], u_dds["is_volume"]))
        ae(("CONVERT", "BC7_UNORM", 2048, 2048), (
            (p1 := size.classify_dds_target("textures/architecture/wall.dds", u_dds, "2K"))["action"],
            p1["format"], p1["target_w"], p1["target_h"],
        ))
        # 2. SRGB diffuse stays BC7_UNORM_SRGB, linear suffixes (_msn/_sk/_e/_em/_g/_b/_n/_p/_rmaos/_m/_s) stay UNORM
        srgb_dds = size.parse_dds_header(_make_dds(4096, 4096, dxgi_fmt=99))
        ae("BC7_UNORM_SRGB", size.classify_dds_target("textures/clutter/cup.dds", srgb_dds, "2K")["format"])
        for suf in ("_msn", "_sk", "_e", "_em", "_g", "_b", "_n", "_p", "_rmaos", "_m", "_s"):
            ae("BC7_UNORM", size.classify_dds_target(f"textures/clutter/x{suf}.dds", srgb_dds, "2K")["format"])
        # 3. Skip Interface/, Terrain/, DynDOLOD, cubemaps, volumes, <2048px; keep skin/face/eyes >= 2K on 1K tier
        for sp in ("textures/Interface/hud.dds", "textures/Terrain/tamriel.dds", "textures/dyndolod/lod.dds"):
            ae("SKIP", size.classify_dds_target(sp, u_dds, "1K")["action"])
        ae("SKIP", size.classify_dds_target("textures/env/cube.dds", size.parse_dds_header(_make_dds(4096, 4096, misc_flag=0x4)), "1K")["action"])
        ae("SKIP", size.classify_dds_target("textures/env/vol.dds", size.parse_dds_header(_make_dds(4096, 4096, res_dim=4)), "1K")["action"])
        ae("SKIP", size.classify_dds_target("textures/small.dds", size.parse_dds_header(_make_dds(1024, 1024)), "1K")["action"])
        skin_2k = size.parse_dds_header(_make_dds(2048, 2048, dxgi_fmt=98))
        ae("SKIP", size.classify_dds_target("textures/actors/character/female/femalebody_1.dds", skin_2k, "1K")["action"])
        skin_4k = size.classify_dds_target("textures/actors/character/female/femalehead_msn.dds", u_dds, "1K")
        ae(("CONVERT", 2048, 2048), (skin_4k["action"], skin_4k["target_w"], skin_4k["target_h"]))
        # 4. VFS-winner-only -sepalpha texconv invocation + manifest.json reuse + auto-prune on modlist change
        put(self.mp("LowMod/textures/wall/stone.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        put(self.mp("HighMod/textures/wall/stone.dds"), _make_dds(4096, 4096, dxgi_fmt=99))
        put(self.mp("HighMod/textures/clutter/extra.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        texconv = put(self.base / "texconv.exe", b"MZ")
        calls = []
        def fake_texconv(cmd, timeout=300):
            calls.append(cmd)
            out_dir = Path(cmd[cmd.index("-o") + 1])
            put(out_dir / Path(cmd[-1]).name, _make_dds(2048, 2048, dxgi_fmt=98))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        r1 = size.build_vram_texture_overlay(
            self.ctx, tier="2K", texconv_exe=texconv, run=fake_texconv, active_mods_low_to_high=["LowMod", "HighMod"],
        )
        ae(2, len(r1["converted"]))
        at(all("-sepalpha" in c for c in calls))
        # HighMod won stone.dds (BC7_UNORM_SRGB), LowMod was NOT invoked!
        stone_cmd = next(c for c in calls if c[-1].endswith("stone.dds"))
        at("HighMod" in stone_cmd[-1] and stone_cmd[stone_cmd.index("-f") + 1] == "BC7_UNORM_SRGB")
        # Second run reuses both without invoking texconv
        calls.clear()
        r2 = size.build_vram_texture_overlay(
            self.ctx, tier="2K", texconv_exe=texconv, run=fake_texconv, active_mods_low_to_high=["LowMod", "HighMod"],
        )
        ae((0, 2, 0), (len(r2["converted"]), len(r2["reused"]), len(calls)))
        # Remove HighMod -> extra.dds pruned automatically, stone.dds reconverted from LowMod!
        r3 = size.build_vram_texture_overlay(
            self.ctx, tier="2K", texconv_exe=texconv, run=fake_texconv, active_mods_low_to_high=["LowMod"],
        )
        ae((["textures/clutter/extra.dds"], ["textures/wall/stone.dds"]), (r3["pruned"], r3["converted"]))
        af(self.mp("DBW_VRAM_Optimized_2K/textures/clutter/extra.dds").exists())


class V1112cR2AdversarialRegressions(FakeMO2, unittest.TestCase):
    def test_s1_s2_adopt_qsettings_ess_atomic_split_effective_entries_and_idempotent_rollback(self):
        # S1-H1: UTF-8 @ByteArray and backslash-x64 preservation
        ae("C:\\Users\\\u4e2d\\MO2", adopt._unescape_qsettings(r"@ByteArray(C:\\Users\\\xe4\xb8\xad\\MO2)"))
        ae(r"C:\x64\MO2", adopt._unescape_qsettings(r"@ByteArray(C:\\x64\\MO2)"))
        # S1-H2: casefold dedup and blank plugin filter
        sg = adopt.check_plugin_slot_gate(["Foo.esp", "foo.esp", "  ", "Bar.esl", "bar.esl"])
        ae((1, 1), (sg["full"], sg["light"]))
        # S1-H3: pre-v12 header (no comp uint16) + form_ver>=78 truncated light count fails closed
        pinfo = b"\x01" + struct.pack("<H", 10) + b"Skyrim.esm"
        body = struct.pack("<BI", 77, len(pinfo)) + pinfo
        hdr_v9 = struct.pack("<I", 9) + b"\x00" * 4 + struct.pack("<II", 1, 1)
        got_v9 = adopt.parse_ess_masters(b"TESV_SAVEGAME" + struct.pack("<I", len(hdr_v9)) + hdr_v9 + b"\x00" * 3 + body)
        ae((9, 0, ["Skyrim.esm"]), (got_v9["version"], got_v9["compression"], got_v9["regular_masters"]))
        bad_78 = struct.pack("<BI", 78, len(pinfo)) + pinfo  # missing 2-byte light count
        hdr_12 = struct.pack("<I", 12) + b"\x00" * 12 + struct.pack("<IIH", 0, 0, 0)
        with self.assertRaises(adopt.AdoptError):
            adopt.parse_ess_masters(b"TESV_SAVEGAME" + struct.pack("<I", len(hdr_12)) + hdr_12 + bad_78)
        # S1-C1/C2 + S2-C1..C4 + S2-H1..H3 + S2-M1: full custom dirs, idempotent rollback after live edit, VFS DLL shadow
        with tempfile.TemporaryDirectory() as td:
            mo2, cbase, game, bak, docs = Path(td, "MO2"), Path(td, "Custom"), Path(td, "Game"), Path(td, "Bak"), Path(td, "Docs")
            put(mo2 / "ModOrganizer.ini", "[Settings]\nbase_directory=../Custom\n[General]\nselected_profile=Orig\ngamePath=" + str(game) + "\n")
            put(game / "SkyrimSE.exe", b"MZ")
            put(game / "Data/Skyrim.esm", plugin_bytes([]))
            put(cbase / "mods/WinDLL/SKSE/Plugins/shared.dll", b"GOOD")
            put(cbase / "mods/OldDLL/SKSE/Plugins/shared.dll", b"BAD")
            put(cbase / "mods/OldDLL/OldMod.esp", plugin_bytes([]))
            put(cbase / "mods/OldDLL/meta.ini", "[General]\nmodid=555\nfileid=666\n")
            put(cbase / "profiles/Orig/modlist.txt", "# hdr\n+ModOps - CHT Fill\n+WinDLL\n+OldDLL\n+GhostMissing\n")
            put(cbase / "profiles/Orig/plugins.txt", "*OldMod.esp\n")
            put(cbase / "overwrite/user_cfg.ini", b"ORIGINAL_USER_CFG")
            # S2-H3: WinDLL shadows OldDLL's shared.dll -> no false HYBRID_DLL_PLUGIN_CONFLICT!
            skse_p = lambda p, runtime=None: {"compatible": b"GOOD" in Path(p).read_bytes(), "status": "OK"}
            res = adopt.adopt_existing_mo2(mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs,
                                           version_fn=lambda _: "1.7.104.0", skse_parser=skse_p, ts="20261229-111111")
            dst_p = cbase / "profiles/Orig-DBW"
            # S2-H1: already-adopted & target-exists fail closed
            for sp, code in (("Orig-DBW", "ALREADY_ADOPTED_PROFILE"), ("Orig", "TARGET_PROFILE_EXISTS")):
                with self.assertRaises(adopt.AdoptError) as cm:
                    adopt.adopt_existing_mo2(mo2_path=mo2, source_profile=sp, game_root=game, backup_root=bak,
                                             documents_dir=docs, version_fn=lambda _: "1.7.104.0", skse_parser=skse_p)
                ae(code, cm.exception.code)
            # S2-H2: Adopted_Overwrite_User placed strictly BELOW Theme 12-14 row
            ml = (dst_p / "modlist.txt").read_text("utf-8").splitlines()
            at(ml.index("+ModOps - CHT Fill") < ml.index("+Adopted_Overwrite_User_20261229-111111"))
            # S2-C1/C2: effective_entries preserves non-adopted DBW entries, skips ghost folders, matches alias in is_adopted_immutable
            ctx = SimpleNamespace(mo2=cbase, profile="Orig-DBW", profile_dir=dst_p)
            eff = adopt.effective_entries(ctx, [{"name": "BrandNewDBWMod", "modid": 9999, "fileid": 1},
                                                {"name": "GhostMissing", "modid": 8888, "fileid": 2}])
            ain("BrandNewDBWMod", [e["name"] for e in eff])
            af(any(e.get("adopted_immutable") for e in eff if e["name"] == "GhostMissing"))
            at(adopt.is_adopted_immutable({"name": "OtherTitle", "modid": 555, "fileid": 666}, ctx))
            # S2-M1: traversal blocked in route_adopted_tweak
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.route_adopted_tweak(ctx, "../escape.ini", "x=1")
            ae("INVALID_OVERLAY_PATH", cm.exception.code)
            # S2-C4: rollback succeeds AND is idempotent even after user edits live Adopted_Overwrite_User file!
            put(cbase / "mods/Adopted_Overwrite_User_20261229-111111/user_cfg.ini", b"MODIFIED_AFTER_LAUNCH")
            rb1 = adopt.rollback_adoption(res["rollback_manifest"])
            rb2 = adopt.rollback_adoption(res["rollback_manifest"])
            ae(("RESTORED", "RESTORED", b"ORIGINAL_USER_CFG"),
               (rb1["status"], rb2["status"], (cbase / "overwrite/user_cfg.ini").read_bytes()))

    def test_s3_s4_s5_devmodew_ram_av_junction_onedrive_reparse_and_tune(self):
        import ctypes
        # S3-C1: exact Win32 DEVMODEW size and field offsets
        ae((220, 168, 172, 176, 180, 184), (
            ctypes.sizeof(w32._DEVMODEW), w32._DEVMODEW.bits.offset, w32._DEVMODEW.w.offset,
            w32._DEVMODEW.h.offset, w32._DEVMODEW.flags.offset, w32._DEVMODEW.hz.offset,
        ))
        # S3-H1, H2, H3, H4, M1, M2: real 63.7 GiB RAM, Quadro RTX 5000 Turing, hz=1 cap, plan_pc free_gib=None, v2 ACM
        pol64 = hw.hardware_policy({"gpu": {"description": "NVIDIA GeForce RTX 4090", "vendor_id": 0x10DE,
                                            "device_id": 0x2684, "vram_bytes": int(23.6 * GIB)},
                                    "display": {"width": 3840, "height": 2160, "refresh_hz": 1},
                                    "system": {"ram_bytes": int(63.7 * GIB)}})
        ae(("4K", None), (pol64["texture_tier"], pol64["frame_cap"]))
        ae(("turing", 2), hw.gpu_arch({"description": "NVIDIA Quadro RTX 5000", "vendor": "nvidia"}))
        ae(("ada", 4), hw.gpu_arch({"description": "NVIDIA RTX 5000 Ada Generation", "vendor": "nvidia"}))
        with pn(hw, "SIZE_LADDER", ((1000, 16, 6, 120),)):
            ref = hw.plan_pc({"arm64": False, "build": 22621, "ram_gib": 32.0, "gpu": {"vram_bytes": 2 * GIB},
                              "display": {}, "on_battery": False}, scale_cfg={}, free_gib=None)
        at("refuse" in ref and ref["refuse"] and "VRAM" in ref["refuse"].upper() or "6" in ref["refuse"])
        ae(0, w32.reparse_tag("C:\\"))
        def fake_v2_acm(ptr):
            ptr._obj.val, ptr._obj.mode = 1, 1  # WCG/ACM
            return 0
        acm2 = w32.display_advanced_color_info((0, 1), 1, info_fn=fake_v2_acm, use_v2=True)
        ae((True, True, False), (acm2["advanced_color_enabled"], acm2["wide_color_enforced"], acm2["hdr10_active"]))
        # S4-C1/H3/Neon-H1: rc=2 passive AV passes, rc=2 active Defender fails, Expired 0x3000 rejected, WMI null fails closed
        af(su.has_healthy_third_party_av([{"displayName": "ExpiredAV", "instanceGuid": "{999}", "productState": 0x43000}]))
        ae(None, su.query_defender_status(run=lambda *a, **k: SimpleNamespace(
            returncode=0, stdout='{"service":"Running","has_status":false,"mode":"","enabled":false}')))
        with tempfile.TemporaryDirectory() as td:
            pl = put(Path(td, "x.exe"), b"bin")
            sc = put(Path(td, "MpCmdRun.exe"), b"MZ")
            rc2 = lambda *a, **k: SimpleNamespace(returncode=2, stdout=b"")
            pas = lambda: {"active": False, "mode": "Passive", "service_running": False}
            act = lambda: {"active": True, "mode": "Normal", "service_running": True}
            av = lambda: [{"displayName": "Bitdefender", "instanceGuid": "{777}", "productState": 0x41000}]
            ae("PASS", su.verify_payload_av(pl, run=rc2, scanner=sc, status_fn=pas, av_products_fn=av)["status"])
            ae("AV_THREAT_DETECTED", su.verify_payload_av(pl, run=rc2, scanner=sc, status_fn=act, av_products_fn=av)["code"])
            # S4-H2: hydrated OneDrive stub without 0x00441000 is NOT flagged; failed hydration sets local_saves=False
            h_st = SimpleNamespace(st_file_attributes=0x200420, st_reparse_tag=0x9000601A)
            with pn(os, "lstat", lambda p: h_st), pn(w32, "cf_placeholder_partial", lambda a, t: False):
                af(boot.is_onedrive_cloud_placeholder(pl))
            # S5-H1: WOF (0x80000017) safe, ProjFS (0x9000001C) unsafe, PermissionError fails closed
            import modops_shared as sh
            wof_st = SimpleNamespace(st_file_attributes=0x420, st_reparse_tag=0x80000017)
            proj_st = SimpleNamespace(st_file_attributes=0x420, st_reparse_tag=0x9000001C)
            with pn(os, "lstat", lambda p: wof_st): af(sh.is_unsafe_reparse(pl))
            with pn(os, "lstat", lambda p: proj_st): at(sh.is_unsafe_reparse(pl))
            def deny(_p): raise PermissionError("denied")
            with pn(os, "lstat", deny): at(sh.is_unsafe_reparse(pl))
            ae(None, sh.og([1, 2], "x"))
            at(sh.cfeq("AbC", "aBc"))
        # S5-M5: inline comment after empty INI key
        ae({("main", "resolution"): [""]}, st._tune_values("[Main]\nResolution = #1920x1080\n"))

    def test_s6_s7_s8_sort_renewal_sources_and_dds_srgbo_isolation(self):
        # S6-H2/H5/M1: idempotent canonical_14tier_order, iterative 1500-node tarjan_scc, PBR AIO breadth
        tied = [{"name": "Alpha Mod", "category": "3 Textures: landscape, architecture, clutter"},
                {"name": "Beta Mod", "category": "3 Textures: landscape, architecture, clutter"}]
        o1 = sort.canonical_14tier_order(tied, masters_by_mod={"Alpha Mod": frozenset()})
        ae(o1, sort.canonical_14tier_order(o1))
        chain = {f"n{i}": [f"n{i + 1}"] for i in range(1499)}
        chain["n1499"] = ["n0"]
        ae(1500, len(sort.tarjan_scc(chain)[0]))
        pbr_aio = sort.classify_aio_breadth({"loose:textures/pbr/landscape/a.dds",
                                             "loose:textures/pbr/architecture/b.dds",
                                             "loose:textures/pbr/clutter/c.dds"})
        ae(("aio", 3), (pbr_aio["kind"], pbr_aio["breadth"]))
        # S6-H3: sort_mod_priority honors sealed_rules, name_key, unscoped deps, and survives soft cycles
        ae(["A", "B"], sort.sort_mod_priority(["A", "B"], {"A": ["B", "Unselected"]},
                                              rules=[{"kind": "mod_after", "dependency": "A", "mod": "B"}],
                                              sealed_rules=[{"kind": "mod_after", "dependency": "b", "mod": "a"}]))
        ae(["B", "A"], sort.sort_mod_priority(["A", "B"], {},
                                              rules=[{"kind": "mod_after", "dependency": "B", "mod": "A"}],
                                              sealed_rules=[{"kind": "mod_after", "dependency": "a", "mod": "b"}]))
        # S6-H4: CBBE vs 3BA and Sounds of Skyrim do not falsely collide
        import re as _re
        rules = {g["group"]: g for g in rjson(ROOT / "config/modops-rules.json")["exclusive_groups"]}
        af(_re.search(rules["female-body-mesh"]["match_words"], "CBBE 3BA (3BBB)", _re.I))
        at(_re.search(rules["female-body-mesh"]["match_words"], "Caliente's Beautiful Bodies Enhancer -CBBE-", _re.I))
        af(_re.search(rules["male-body-mesh"]["match_words"], "Sounds of Skyrim Complete SE", _re.I))
        # S7-H4 & S7-M6: dll=True & file_paths .dll caught; multi-hop A->B->C exclusion
        ae("INCOMPATIBLE_DLL_RUNTIME", src.screen_candidate_quality(
            {"name": "OldSKSE 1.5.97", "dll": True}, []))
        ae("INCOMPATIBLE_DLL_RUNTIME", src.screen_candidate_quality(
            {"name": "Mod 1.5.97", "file_paths": ["SKSE/Plugins/old.dll"]}, []))
        pats = src._excl({"upgrade_chains": [
            {"id": "ab", "legacy": r"^Alpha\b", "successor": r"^Beta\b"},
            {"id": "bc", "legacy": r"^Beta\b", "successor": r"^Gamma\b"},
        ]}, [{"name": "Gamma", "enabled": True}])
        at(any(p.search("Alpha") for p in pats))
        # S8-C2/H3/H4/H5/M7: -srgbo on mis-tagged linear SRGB, unknown/float/L8/1D/array DDS, outside-mods manifest, error isolation
        srgb_dds = size.parse_dds_header(_make_dds(4096, 4096, dxgi_fmt=99))
        n_plan = size.classify_dds_target("textures/wall/brick_n.dds", srgb_dds, "2K")
        ae(("CONVERT", "BC7_UNORM", True), (n_plan["action"], n_plan["format"], n_plan["srgb_retag"]))
        ae("SKIP", size.classify_dds_target("textures/x.dds", size.parse_dds_header(_make_dds(4096, 4096, dxgi_fmt=999)), "2K")["action"])
        ae("SKIP", size.classify_dds_target("textures/lut.dds", size.parse_dds_header(_make_dds(4096, 1, res_dim=2)), "2K")["action"])
        with self.assertRaises(ValueError):
            size.parse_dds_header(_make_dds(0, 4096))
        with self.assertRaises(ValueError):
            size.classify_dds_target("textures/x.dds", srgb_dds, "8K")
        # Build overlay: 1 mis-tagged _n.dds succeeds with -srgbo, 1 bad file fails without aborting, manifest in profile_dir!
        put(self.mp("M1/Textures/wall/ok_n.dds"), _make_dds(4096, 4096, dxgi_fmt=99))
        put(self.mp("M1/Textures/wall/bad.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        tc = put(self.base / "texconv.exe", b"MZ")
        seen_cmds = []
        def run_tc(cmd, timeout=300):
            seen_cmds.append(cmd)
            if cmd[-1].endswith("bad.dds"): return SimpleNamespace(returncode=1, stdout="", stderr="corrupt")
            od = Path(cmd[cmd.index("-o") + 1])
            put(od / Path(cmd[-1]).name, _make_dds(2048, 2048, dxgi_fmt=98))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        res = size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=tc, run=run_tc, active_mods_low_to_high=["M1"])
        ae(["Textures/wall/ok_n.dds"], res["converted"])
        at(any(s["reason"] == "TEXCONV_FAILED_1" for s in res["skipped"]))
        ok_cmd = next(c for c in seen_cmds if c[-1].endswith("ok_n.dds"))
        at("-sepalpha" in ok_cmd and "-srgbo" in ok_cmd)
        at(Path(res["manifest_path"]).parent == self.ctx.profile_dir and not self.mp("DBW_VRAM_Optimized_2K/manifest.json").exists())
        at(self.mp("DBW_VRAM_Optimized_2K/meta.ini").is_file())

    def test_r3_all_19_adversarial_regressions(self):
        import ctypes, re as _re
        import modops_elevate as el, modops_shared as sh
        # S1-H1 & S1-H2: atomic rollback on mid-unlink failure & _walk_safe propagates OSError
        with tempfile.TemporaryDirectory() as td:
            base, bak = Path(td, "MO2"), Path(td, "Bak")
            put(base / "profiles/Orig/modlist.txt", "# hdr\n+BaseMod\n")
            put(base / "overwrite/a.ini", b"AAA")
            put(base / "overwrite/b.ini", b"BBB")
            real_ul, seen_ul = adopt._unlink_win32, []
            def fail_2nd(p):
                seen_ul.append(Path(p).name)
                if len(seen_ul) == 2: raise PermissionError(32, "locked")
                real_ul(p)
            with pn(adopt, "_unlink_win32", fail_2nd), self.assertRaises(PermissionError):
                adopt.split_overwrite_for_adoption(base, "Orig-DBW", bak, ts="20261229-222222")
            ae((b"AAA", b"BBB", "# hdr\n+BaseMod\n"), (
                (base / "overwrite/a.ini").read_bytes(), (base / "overwrite/b.ini").read_bytes(),
                (base / "profiles/Orig/modlist.txt").read_text("utf-8"),
            ))
            af((base / "mods/Adopted_Overwrite_User_20261229-222222").exists())
            with pn(os, "scandir", lambda _p: (_ for _ in ()).throw(PermissionError("no"))), self.assertRaises(PermissionError):
                list(adopt._walk_safe(base / "overwrite"))
        # S2A-C1/C2/H3/H4/H5 & S2B-H1/H2/H3: settings [General], deferred winning_compat, (0,0) non-collision, scoped effective_entries, empty game_root
        with tempfile.TemporaryDirectory() as td:
            mo2, game, bak, docs = Path(td, "MO2"), Path(td, "Game"), Path(td, "Bak"), Path(td, "Docs")
            put(mo2 / "ModOrganizer.ini", "[General]\nselected_profile=Orig\ngamePath=\n")
            put(mo2 / "profiles/Orig/modlist.txt", "# hdr\n-DBW_Adopted_Overlay\n+MixBad\n+LowBad\n+ZeroMeta\n-DynDOLOD_Output\n")
            put(mo2 / "profiles/Orig/plugins.txt", "*OptPatch.esp\n*LowMod.esp\n")
            put(mo2 / "profiles/Orig/settings.ini", "[General]\nLocalSaves=false\nLocalSettings=false\nAutomaticArchiveInvalidation=false\n")
            # S2A-H3: _write_profile_settings updates [General], normalizes aliases, sets AutomaticArchiveInvalidation=true
            adopt._write_profile_settings(mo2 / "profiles/Orig/settings.ini", mo2 / "profiles/Orig/settings_out.ini", True)
            s_out = (mo2 / "profiles/Orig/settings_out.ini").read_text("utf-8")
            at("local_saves=true" in s_out and "local_settings=true" in s_out and "AutomaticArchiveInvalidation=true" in s_out)
            af("LocalSaves=" in s_out or "AutomaticArchiveInvalidation=false" in s_out)
            # S2B-Neon-H2: empty gamePath fails closed with GAME_ROOT_NOT_FOUND (never CWD)
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.adopt_existing_mo2(mo2_path=mo2, backup_root=bak, documents_dir=docs, version_fn=lambda _: "1.7.104.0")
            ae("GAME_ROOT_NOT_FOUND", cm.exception.code)
            # S2A-C2: auto-disabled MixBad (good shared.dll + bad extra.dll) MUST NOT shadow LowBad's bad shared.dll
            put(game / "SkyrimSE.exe", b"MZ")
            put(mo2 / "mods/MixBad/SKSE/Plugins/shared.dll", b"GOOD")
            put(mo2 / "mods/MixBad/SKSE/Plugins/extra.dll", b"BAD")
            put(mo2 / "mods/LowBad/SKSE/Plugins/shared.dll", b"BAD")
            put(mo2 / "mods/LowBad/LowMod.esp", plugin_bytes([]))
            skse_p = lambda p, runtime=None: {"compatible": b"GOOD" in Path(p).read_bytes(), "status": "OK"}
            with self.assertRaises(adopt.AdoptError) as cm:
                adopt.run_four_point_gate(game, mo2 / "mods", ["MixBad", "LowBad"], active_plugins=["LowMod.esp"],
                                          version_fn=lambda _: "1.7.104.0", skse_parser=skse_p)
            ae("HYBRID_DLL_PLUGIN_CONFLICT", cm.exception.code)
            # S2A-C1/H4/H5 & S2B-H1/H3: full adopt with disabled -DBW_Adopted_Overlay, ZeroMeta (0,0), active OptPatch.esp, auto-disabled MixBad
            put(mo2 / "mods/LowBad/SKSE/Plugins/shared.dll", b"GOOD")
            put(mo2 / "mods/ZeroMeta/meta.ini", "[General]\nmodid=0\nfileid=0\n[installedFiles]\n1\\modid=0\n1\\fileid=0\n")
            put(mo2 / "mods/ZeroMeta/OptPatch.esp", plugin_bytes([]))
            put(mo2 / "mods/ZeroMeta/SkyUI_SE.esp", plugin_bytes([]))
            put(mo2 / "overwrite/u.ini", b"U")
            res = adopt.adopt_existing_mo2(mo2_path=mo2, game_root=game, backup_root=bak, documents_dir=docs,
                                           version_fn=lambda _: "1.7.104.0", skse_parser=skse_p, ts="20261229-333333")
            dst_p = mo2 / "profiles/Orig-DBW"
            ml = (dst_p / "modlist.txt").read_text("utf-8").splitlines()
            # Disabled -DBW_Adopted_Overlay is replaced by enabled +DBW_Adopted_Overlay at TOP; disabled -DynDOLOD_Output does NOT invert user_mod
            at("+DBW_Adopted_Overlay" in ml and "-DBW_Adopted_Overlay" not in ml)
            at(ml.index("+Adopted_Overwrite_User_20261229-333333") < ml.index("-DynDOLOD_Output"))
            af("MixBad" in res["aliases"] or "DBW_Adopted_Overlay" in res["aliases"])
            # Simulate DBW installing a new catalogue mod & generated output into Orig-DBW/modlist.txt
            put(mo2 / "mods/NewDBWMod/New.esp", plugin_bytes([]))
            put(mo2 / "mods/DynGenOut/Dyn.esp", plugin_bytes([]))
            put(dst_p / "modlist.txt", "\n".join([ml[0], "+NewDBWMod", "+DynGenOut", *ml[1:]]) + "\n")
            ctx = SimpleNamespace(mo2=mo2, profile="Orig-DBW", profile_dir=dst_p)
            eff = {e["name"]: e for e in adopt.effective_entries(ctx, [
                {"name": "NewDBWMod", "modid": 0, "fileid": 0},
                {"name": "MixBad", "modid": 777, "fileid": 1},
                {"name": "ZeroMeta", "plugins": ["skyui_se.esp"], "disabled_plugins": ["optpatch.esp"]},
            ])}
            af(eff["NewDBWMod"].get("adopted_immutable"))
            af(adopt.is_adopted_immutable({"name": "NonNexus", "modid": 0, "fileid": 0}, ctx))
            ain("MixBad", eff)
            af("DynGenOut" in eff)
            ae(["OptPatch.esp", "SkyUI_SE.esp"], eff["ZeroMeta"]["plugins"])
            ae([], eff["ZeroMeta"]["disabled_plugins"])
        # S3A-C1/H1 & S3B-C1/H1: _ADV_COLOR_INFO2 SDK offsets, _ccd payload[12:16], hardware_policy proxy_conflict + empty adapters
        ae((36, 20, 24, 28, 32), (
            ctypes.sizeof(w32._ADV_COLOR_INFO2), w32._ADV_COLOR_INFO2.val.offset, w32._ADV_COLOR_INFO2.enc.offset,
            w32._ADV_COLOR_INFO2.bpc.offset, w32._ADV_COLOR_INFO2.mode.offset,
        ))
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
                elif d.type == 15:
                    d.payload[:16] = struct.pack("<IIII", 1, enc, bpc, mode)
                return 0
            return next(iter(hw._ccd(sizes=sz, query=q, info=inf).values()))[4:6]
        ae((True, False), _run_ccd(0, 10, 2))   # RGB + HDR -> adv_en=True, wide_enf=False
        ae((False, False), _run_ccd(2, 8, 0))   # YCbCr422 + SDR -> adv_en=False, wide_enf=False
        ae((True, True), _run_ccd(1, 10, 1))    # YCbCr444 + WCG/ACM -> adv_en=True, wide_enf=True
        pol_px = hw.hardware_policy({
            "adapters": [{"description": "NVIDIA GeForce RTX 4090", "vendor_id": 0x10DE, "device_id": 0x2684, "vram_bytes": 24 * GIB}],
            "proxy_report": {"status": "FAIL"}, "display": {"width": 2560, "height": 1440, "refresh_hz": 144},
        })
        ae((False, False), (pol_px["trp_enabled"], pol_px["fg_enabled"]))
        pol_sw = hw.hardware_policy({
            "adapters": [], "gpu": {"vendor": "amd", "vram_bytes": 8 * GIB}, "display": {"width": 1920, "height": 1080, "refresh_hz": 60},
        })
        ae("amd", pol_sw["vendor"])
        # S4A-H1/H2 & S4B-H1: defender_hit 3rd-party AV unlink, _is_x86_dotnet, isolated_dotnet_env scrub, _regular DBW_MO2 ancestor
        with tempfile.TemporaryDirectory() as td:
            fdir = Path(td, "drop")
            ex = put(fdir / "tool.exe", b"MZ")
            pas = lambda: {"active": False, "mode": "Passive", "service_running": False}
            av = lambda: [{"displayName": "ESET", "instanceGuid": "{888}", "productState": 0x41000}]
            def block_hash(p):
                if Path(p) == ex: raise OSError(225, "virus", str(p), 225)
                return "0" * 64
            with pn(su, "hash_file", block_hash):
                msg = su.defender_hit(fdir, "drop", run=lambda *a, **k: SimpleNamespace(returncode=1, stdout=b""), status_fn=pas, av_products_fn=av)
            at(msg and "tool.exe" in msg and not ex.exists())
        at(el._is_x86_dotnet(r"C:\PROGRAM FILES (X86)\dotnet") and el._is_x86_dotnet(r"C:\PROGRA~2\dotnet"))
        env_d = boot.isolated_dotnet_env(Path("C:/Tools"), 10, base_env={"Path": r"C:\Windows", "DOTNET_ROOT_X64": r"C:\Bad", "DOTNET_ROOT(x86)": r"C:\Bad32"})
        at("PATH" in env_d and "Path" not in env_d and "DOTNET_ROOT_X64" not in env_d and "DOTNET_ROOT(x86)" not in env_d)
        at(env_d["PATH"].startswith(str(Path("C:/Tools/dotnet10"))))
        j_st = SimpleNamespace(st_file_attributes=0x410, st_reparse_tag=0xA0000003)
        at(boot._is_dbw_junction(Path(r"C:\DBW_MO2"), j_st) and not boot._is_dbw_junction(Path(r"C:\Other"), j_st))
        # S5A-H1/H2 & S5B-H1: hdr10_active precedence over adv_en, CS v1 no crash on hdr=True/False, is_unsafe_reparse catches is_symlink OSError
        with pn(Path, "is_symlink", lambda _self: (_ for _ in ()).throw(PermissionError("denied"))):
            at(sh.is_unsafe_reparse(Path("C:/fake/path")))
            af(sh.is_cloud_reparse(Path("C:/fake/path"), SimpleNamespace(st_file_attributes=0x420, st_reparse_tag=0x9000601A)))
        with pn(w32, "reparse_tag", lambda _p: (_ for _ in ()).throw(AssertionError("should not probe regular file"))):
            af(sh.is_cloud_reparse(Path("C:/fake/reg"), SimpleNamespace(st_file_attributes=0x20, st_reparse_tag=0)))
        put(self.pf("modlist.txt"), "+CS\n+DT\n+EF\n")
        put(self.mp("EF/SKSE/Plugins/EngineFixes.toml"), "[Patches]\nbMaxStdIO = true\n")
        put(self.mp("DT/SKSE/Plugins/SSEDisplayTweaks.ini"), "[Render]\nFullscreen = false\n")
        cs_p = self.mp("CS/SKSE/Plugins/CommunityShaders/SettingsUser.json")
        wjson(cs_p, {"Version": "2-0-6-0", "Upscaling": {"upscaleMethod": 3, "frameGenerationMode": 1}, "HDR Display": {"enableHDR": True}})
        st.tune(self.ctx, hardware={"gpu": "NVIDIA RTX 4090", "vram_bytes": 24 * GIB, "width": 2560, "height": 1440, "refresh_hz": 144,
                                    "advanced_color_enabled": True, "wide_color_enforced": False, "hdr10_active": False})
        ae(False, rjson(cs_p)["HDR Display"]["enableHDR"])
        v1_doc = {"Version": "1-3-0", "Upscaling": {
            **sh.qa_table("tune")["cs_upscale_base"], "upscaleMethod": 3, "qualityMode": 0, "frameGenerationMode": 1,
            "reflexUseFPSLimit": False, "reflexLowLatencyMode": True, "reflexLowLatencyBoost": True, "reflexUseMarkersToOptimize": True,
        }}
        for (sec, k), v in st.CS_FEATURE_SETTINGS.items(): v1_doc.setdefault(sec, {})[k] = v
        wjson(cs_p, v1_doc)
        for hdr_val in (True, False):
            st.tune(self.ctx, dry_run=False, hardware={
                "gpu": "NVIDIA RTX 4090", "vram_bytes": 24 * GIB, "width": 2560, "height": 1440, "refresh_hz": 144, "hdr10_active": hdr_val,
            })
            af("HDR Display" in rjson(cs_p))
        # S6-C1/H2/H3/H4 & S7A-H1/H2: ui-skin vs infinity-ui-framework, body skin exclusions, canonical_14tier_order, renewal slots
        rules = {g["group"]: g for g in rjson(ROOT / "config/modops-rules.json")["exclusive_groups"]}
        af(192919 in rules["ui-skin"]["modids"])
        at(192919 in rules["infinity-ui-framework"]["modids"])
        for bad_nm in ("Bijin Skin - CBBE", "CBBE - 3BA", "CBBE SMP (3BBB)"):
            af(_re.search(rules["female-body-mesh"]["match_words"], bad_nm, _re.I))
        af(_re.search(rules["male-body-mesh"]["match_words"], "BnP - Male Skin (HIMBO)", _re.I))
        af(_re.search(rules["male-anatomy-framework"]["match_words"], "The New Gentleman - HIMBO Patch", _re.I))
        ents = [{"name": "BaseTex", "category": "3 Textures: landscape, architecture, clutter"},
                {"name": "SomePatch", "category": "Patches"}, {"name": "SomeCHT", "category": "Translation"},
                {"name": "Custom Tool Output", "category": "Generated"}]
        lo = sort.canonical_14tier_order(ents, disk_order=False)
        ae(["BaseTex", "SomePatch", "SomeCHT", "Custom Tool Output"], lo)
        ae(list(reversed(lo)), sort.canonical_14tier_order(ents, disk_order=True))
        slots = {s["slot_id"]: s for s in rjson(ROOT / "config/renewal-slots.json")["slots"]}
        ae("2 UI, HUD, QoL", slots["quick-wheel-menu-dll-fix"]["category"])
        ae(("Body, Face, and Hair", False), (slots["character-face-details"]["nexus_category"], slots["character-face-details"]["save_safe_default"]))
        # S8-C1/H2: mid-loop abort preserves existing cached .dds & manifest!
        put(self.mp("M_C/Textures/a_cached.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        tc = put(self.base / "texconv_r3.exe", b"MZ")
        def ok_tc(cmd, timeout=300):
            od = Path(cmd[cmd.index("-o") + 1])
            at(od.name.startswith(".tc-") and od.parent == self.mp("DBW_VRAM_Optimized_2K"))
            put(od / Path(cmd[-1]).name, _make_dds(2048, 2048, dxgi_fmt=98))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        r_ok = size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=tc, run=ok_tc, active_mods_low_to_high=["M_C"])
        ae(["Textures/a_cached.dds"], r_ok["converted"])
        put(self.mp("M_C/Textures/b_new.dds"), _make_dds(4096, 4096, dxgi_fmt=98))
        with self.assertRaisesRegex(ValueError, "TEXCONV_MISSING"):
            size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=None, active_mods_low_to_high=["M_C"])
        at(self.mp("DBW_VRAM_Optimized_2K/Textures/a_cached.dds").is_file())
        at("textures/a_cached.dds" in rjson(Path(r_ok["manifest_path"]))["entries"])
