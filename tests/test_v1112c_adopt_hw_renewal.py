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
            at(r"E:\DBW_MO2" in txt and str(long_root) not in txt and Path(res["ini_backup"]).is_file())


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
        at({"ocean-ice-shader", "quick-wheel-menu-theme", "character-face-details", "leveled-list-loot",
            "currency-overhaul", "barter-economy", "crafting-overhaul", "npc-crafting-service"} <= set(smap))
        af(smap["character-face-details"]["exclusive"])
        af(smap["bugfix-foundation"]["exclusive"])
        af(any(c["id"] == "simplicity-of-sea" for c in smap["water-overhaul"]["known_candidates"]))
        af(any(c["id"] == "wheeler-refined-167380" for c in smap["quick-wheel-menu"]["known_candidates"]))
        rules = rjson(ROOT / "config/modops-rules.json")
        eg_names = {g["group"] for g in rules["exclusive_groups"]}
        at({"female-body-mesh", "male-body-mesh"} <= eg_names and "body" not in eg_names)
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
