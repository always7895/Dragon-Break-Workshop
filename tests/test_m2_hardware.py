"""W-M2-2 hardware probe: adapter choice, HDR/aspect, data-driven tiers, upscaler plan."""
import json, os, random, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import ctypes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_hardware as hw

GIB = 2**30
SCALE = {"texture_tiers": {"4K": {"min_vram_gib": 20, "min_display_height": 2160}, "2K": {"min_vram_gib": 10}}}


def adapter(vendor, device, vram_gib, desc, flags=0, luid=(0, 1)):
    return {"vendor_id": vendor, "device_id": device, "vram_bytes": int(vram_gib * GIB), "description": desc, "flags": flags, "luid": list(luid)}


BASIC = adapter(0x1414, 0x8C, 0, "Microsoft Basic Render Driver", flags=0x2, luid=(0, 9))
IGPU = adapter(0x1002, 0x13C0, 0.125, "AMD Radeon(TM) Graphics", luid=(0, 8))


class FakeBackend:
    def __init__(self, adapters, display, ram=32 * GIB):
        self.adapters, self.display, self.ram = adapters, display, ram
    def enum_high_perf_adapters(self): return list(self.adapters)
    def query_target_display(self, luid): return dict(self.display)
    def system_memory_bytes(self): return self.ram


class AdapterSelection(unittest.TestCase):
    def test_shuffled_adapters_pick_dgpu_and_method(self):
        rng = random.Random(20261204)
        cases = [(adapter(0x10DE, 0x2B85, 32, "NVIDIA GeForce RTX 5090"), "nvidia", 3, "dlss_g"),
                 (adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090"), "nvidia", 3, "dlss_g"),
                 (adapter(0x1002, 0x744C, 16, "AMD Radeon RX 7900"), "amd", 2, "fsr_fg"),
                 (adapter(0x8086, 0x56A0, 8, "Intel Arc A770"), "intel", 1, "xess_fg"),
                 (adapter(0x8086, 0x56A5, 4, "Intel Arc A380"), "intel", 0, "none"),
                 (adapter(0x10DE, 0x2184, 6, "NVIDIA GeForce GTX 1660"), "nvidia", 0, "none"),
                 (adapter(0x1AE0, 0x1, 8, "Unknown GPU"), "generic", 0, "none")]
        for dgpu, vendor, method, fg in cases:
            for _ in range(50):
                pool = [BASIC, IGPU, dgpu]
                rng.shuffle(pool)
                got = hw.select_primary_gpu(pool)
                self.assertEqual((dgpu["description"], vendor, method, fg), (got["description"], got["vendor"], got["upscale_method"], got["fg_family"]))
                self.assertEqual(dgpu["vram_bytes"], got["vram_bytes"])

    def test_software_only_and_real_gpu_flags(self):
        with self.assertRaises(hw.HardwareError):
            hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x2B85, 24, "WARP", flags=0x2)])
        # Real RTX 5090 reports flags 0x2C (ACG_COMPATIBLE 0x4 set): must not be treated as software.
        self.assertEqual("nvidia", hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x2B85, 32, "NVIDIA GeForce RTX 5090", flags=0x2C)])["vendor"])

    def test_proxy_conflict_disables_frame_generation(self):
        got = hw.select_primary_gpu([adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")], proxy_report={"status": "FAIL"})
        self.assertTrue(got["proxy_conflict"])
        self.assertFalse(got["fg_supported"])


class DisplayAndTiers(unittest.TestCase):
    def test_aspect_classes(self):
        for (wdt, hgt), name, fov in (((1920, 1200), "16:10", None), ((2560, 1440), "16:9", None), ((3840, 2160), "16:9", None),
                                      ((3440, 1440), "21:9", 95.0), ((2560, 1080), "21:9", 95.0), ((5120, 1440), "32:9", 105.0), ((1024, 768), "other", None)):
            got = hw.classify_aspect_ratio(wdt, hgt)
            self.assertEqual((name, fov), (got["aspect"], got["fov_world"]), (wdt, hgt))
            self.assertEqual(name in ("21:9", "32:9"), got["ultrawide_patches"])

    def test_hdr_and_sdr_white(self):
        b = FakeBackend([], {"width": 3840, "height": 2160, "refresh_hz": 144, "color_space": 12, "max_luminance": 0.0, "sdr_white_raw": 2540})
        d = hw.probe_hdr_display(backend=b)
        self.assertEqual((True, 1000.0, 203.2), (d["hdr_active"], d["peak_nits"], d["sdr_white_nits"]))
        b.display.update(color_space=0, sdr_white_raw=0, max_luminance=300.0)
        d = hw.probe_hdr_display(backend=b)
        self.assertEqual((False, False, 80.0, 80.0), (d["hdr_active"], d["hdr_supported"], d["peak_nits"], d["sdr_white_nits"]))
        self.assertEqual(203.0, hw.probe_hdr_display(backend=FakeBackend([], {"color_space": 12}))["sdr_white_nits"])

    def test_texture_tiers_come_from_catalogue_data(self):
        tier = lambda gib, h, cfg=SCALE: hw.recommend_tiers({"vram_bytes": gib * GIB}, {"height": h}, 64 * GIB, 500 * GIB, scale_cfg=cfg)
        self.assertEqual(("4K", False), tuple(tier(20, 2160)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        self.assertEqual("2K", tier(24, 1440)["texture_tier"])
        self.assertEqual("2K", tier(16, 2160)["texture_tier"])
        self.assertEqual(("1K", True), tuple(tier(8, 2160)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        self.assertEqual(("1K", False), tuple(tier(9, 1080)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        moved = {"texture_tiers": {"4K": {"min_vram_gib": 16, "min_display_height": 1440}, "2K": {"min_vram_gib": 6}}}
        self.assertEqual("4K", tier(16, 1440, moved)["texture_tier"])
        self.assertEqual("2K", tier(8, 1080, moved)["texture_tier"])
        with self.assertRaises(KeyError):
            tier(32, 2160, {})

    def test_size_tiers(self):
        size = lambda ram, vram, disk: hw.recommend_tiers({"vram_bytes": vram * GIB}, {"height": 1440}, ram * GIB, disk * GIB, scale_cfg=SCALE)["size_tier"]
        self.assertEqual((1500, 1000, 1000, "smoke", "smoke", "smoke"), (size(32, 12, 300), size(32, 12, 160), size(16, 6, 150), size(16, 6, 149), size(16, 6, 0), size(8, 6, 500)))
        self.assertTrue(all(disk > 0 for *_, disk in hw.SIZE_RULES))

    def test_repo_catalogue_shape_when_available(self):
        cat = Path(r"D:\t\dbw-plan\wt-P8-R22\config\modlist-catalog.json")
        if not cat.is_file():
            self.skipTest("wt-P8-R22 catalogue not present")
        scale = json.loads(cat.read_text(encoding="utf-8"))["scale"]
        self.assertEqual("2K", hw.recommend_tiers({"vram_bytes": 16 * GIB}, {"height": 2160}, 0, 0, scale_cfg=scale)["texture_tier"])


class UpscalerPlan(unittest.TestCase):
    def test_refresh_fg_matrix(self):
        for hz in (60, 120, 144, 165, 240):
            for vrr in (True, False):
                for conflict in (True, False):
                    for family in ("dlss_g", "none"):
                        rep = {"gpu": {"vendor": "nvidia", "vendor_id": 0x10DE, "upscale_method": 3, "fg_family": family, "proxy_conflict": conflict},
                               "display": {"refresh_hz": hz, "height": 1440}}
                        plan = hw.resolve_upscaler_plan(rep, vrr=vrr)
                        fg = hz >= 120 and family != "none" and not conflict
                        self.assertEqual(fg, plan["fg"], (hz, vrr, conflict, family))
                        want = (hz // 2 - 3 if vrr else hz // 2) if fg else (hz - 3 if vrr else hz)
                        self.assertEqual(want, plan["fps_limit"], (hz, vrr, conflict, family))
                        self.assertEqual("DLSS", plan["method_name"])
        rep = {"gpu": {"upscale_method": 0, "fg_family": "none"}, "display": {"refresh_hz": 0}}
        self.assertEqual((None, False, "TAA"), tuple(hw.resolve_upscaler_plan(rep)[k] for k in ("fps_limit", "fg", "method_name")))
        rep["display"]["refresh_hz"] = 144
        self.assertEqual(90, hw.resolve_upscaler_plan(rep, fps_override=90)["fps_limit"])


class ReportAndLive(unittest.TestCase):
    def test_report_written_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b = FakeBackend([BASIC, IGPU, adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")],
                            {"width": 3440, "height": 1440, "refresh_hz": 175, "color_space": 0, "max_luminance": 450.0, "sdr_white_raw": 0})
            rep = hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None), backend=b)
            self.assertEqual(rep, json.loads(Path(tmp, "modops-hardware-report.json").read_text(encoding="utf-8")))
            # 3440x1440 is 4.95 MP and the 4090 has 24 GiB: the ultrawide rule makes it 4K-class (was 2K by height alone).
            self.assertEqual(("21:9", "4K", 1500), (rep["display"]["aspect"], rep["recommendations"]["texture_tier"], rep["recommendations"]["size_tier"]))
            self.assertEqual(["modops-hardware-report.json", "catalog.json"][::-1], sorted(os.listdir(tmp)))

    @unittest.skipUnless(os.name == "nt", "DXGI is Windows-only")
    def test_live_dxgi_probe_is_read_only_and_sane(self):
        b = hw.DxgiDisplayBackend()
        adapters = hw.probe_dxgi_adapters(backend=b)
        self.assertTrue(adapters)
        self.assertTrue(all(a["vram_bytes"] >= 0 and len(a["luid"]) == 2 for a in adapters))
        gpu = hw.select_primary_gpu(adapters)
        disp = hw.probe_hdr_display(gpu["luid"], backend=b)
        sid = ctypes.c_ulong(1)
        self.assertTrue(ctypes.WinDLL("kernel32").ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)))
        if sid.value != 0:
            self.assertGreater(disp["width"] * disp["height"], 0)
        else:
            self.assertTrue(disp["width"] >= 0 and disp["height"] >= 0 and disp["aspect"] in ("other", "16:9", "21:9", "32:9", "16:10"))
        self.assertGreater(b.system_memory_bytes(), GIB)

    def test_ccd_physical_resolution_overrides_dpi_virtualized_rect(self):
        real_desc = hw.OUTPUT_DESC1(name=r"\\.\DISPLAY1", rect=hw.w.RECT(0, 0, 2560, 1440), attached=1, color_space=12, max_lum=1000.0)
        b = hw.DxgiDisplayBackend()
        b._adapters = lambda: [(0, 1)]
        fill = lambda _o6, p: (ctypes.memmove(p, ctypes.byref(real_desc), ctypes.sizeof(real_desc)), 0)[1]
        com_fn = lambda _p, slot, *a: fill if slot == 27 else (lambda _a, j, _o: 0 if j == 0 else -1) if slot == 7 else (lambda *_a: 0)
        with mock.patch.object(hw, "_release", return_value=None), mock.patch.object(hw, "_com", side_effect=com_fn):
            with mock.patch.object(hw, "_ccd", return_value={((0, 0), r"\\.\DISPLAY1"): (240, 2540, 3840, 2160)}):
                disp = hw.probe_hdr_display(backend=b)
                self.assertEqual((3840, 2160, 240), (disp["width"], disp["height"], disp["refresh_hz"]))
                self.assertEqual("4K", hw.recommend_tiers({"vram_bytes": 32 * GIB}, disp, 64 * GIB, 500 * GIB, scale_cfg=SCALE)["texture_tier"])
            with mock.patch.object(hw, "_ccd", return_value={((0, 0), r"\\.\DISPLAY1"): (240, 2540)}):
                disp2 = hw.probe_hdr_display(backend=b)
                self.assertEqual((2560, 1440), (disp2["width"], disp2["height"]))


def out(name, left=0, top=0):
    return SimpleNamespace(name=name, rect=SimpleNamespace(left=left, top=top))


class RtCoresAndOutputs(unittest.TestCase):
    def test_rt_cores_by_device_id_not_name(self):
        rt = lambda dev, desc, **kw: hw.has_rt_cores({"device_id": dev, "description": desc, **kw})  # noqa: E731
        for dev, desc in ((0x24B0, "NVIDIA RTX A4000"), (0x26B5, "NVIDIA L40"), (0x1F08, "NVIDIA GeForce RTX 2060"),
                          (0x2B85, "NVIDIA GeForce RTX 5090")):
            self.assertTrue(rt(dev, desc), desc)
        for dev, desc in ((0x2182, "NVIDIA GeForce GTX 1660 Ti"), (0x1F82, "NVIDIA GeForce GTX 1650"), (0x1FB0, "NVIDIA T1000"),
                          (0x21C4, "NVIDIA GeForce 1660 SUPER"), (0x1F0A, "NVIDIA GeForce GTX 1650"), (0x1B80, "NVIDIA GeForce GTX 1080")):
            self.assertFalse(rt(dev, desc), desc)
        self.assertFalse(rt(0x2B85, "NVIDIA GeForce RTX 5090", rt_tier=0))
        self.assertTrue(rt(0x2182, "NVIDIA GeForce GTX 1660 Ti", rt_tier=11))
        l40 = hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x26B5, 48, "NVIDIA L40")])
        self.assertEqual(("nvidia", 3, "dlss_g"), (l40["vendor"], l40["upscale_method"], l40["fg_family"]))

    def test_output_follows_the_selected_adapter(self):
        igpu, dgpu = (0, 8), (0, 1)
        outs = [(igpu, out(r"\\.\DISPLAY1")), (dgpu, out(r"\\.\DISPLAY3", 2560)), (dgpu, out(r"\\.\DISPLAY2", -1920))]
        self.assertEqual(r"\\.\DISPLAY3", hw.pick_output(outs, [0, 1])[1].name)
        self.assertEqual(r"\\.\DISPLAY1", hw.pick_output(outs, None)[1].name)
        self.assertEqual(r"\\.\DISPLAY1", hw.pick_output(outs, [0, 99])[1].name)
        both = [(dgpu, out(r"\\.\DISPLAY2", -1920)), (dgpu, out(r"\\.\DISPLAY4"))]
        self.assertEqual(r"\\.\DISPLAY4", hw.pick_output(both, (0, 1))[1].name)

    def test_ccd_join_by_luid_and_name(self):
        ccd = {((0, 1), r"\\.\DISPLAY1"): (144, 0, 0, 0), ((0, 8), r"\\.\DISPLAY2"): (60, 0, 0, 0)}
        self.assertEqual(144, hw.ccd_row(ccd, (0, 1), r"\\.\DISPLAY1")[0])
        self.assertEqual(60, hw.ccd_row(ccd, None, r"\\.\DISPLAY2")[0])
        self.assertEqual(60, hw.ccd_row(ccd, [0, 1], r"\\.\DISPLAY2")[0])
        self.assertEqual((0, 0, 0, 0), hw.ccd_row(ccd, (0, 1), r"\\.\DISPLAY9"))
        dup = {((0, 1), "D1"): (144, 0, 0, 0), ((0, 8), "D1"): (60, 0, 0, 0)}  # the LUID decides when a name repeats
        self.assertEqual((60, 144), (hw.ccd_row(dup, (0, 8), "D1")[0], hw.ccd_row(dup, (0, 1), "D1")[0]))

    def test_ccd_retries_insufficient_buffer_four_times(self):
        def run(codes, size_rc=0):
            calls = {"sizes": 0, "query": 0}

            def sizes(flags, np, nm):
                calls["sizes"] += 1
                return size_rc

            def query(*args):
                calls["query"] += 1
                return codes[min(calls["query"], len(codes)) - 1]
            return hw._ccd(sizes=sizes, query=query, info=lambda p: 1), calls
        self.assertEqual(({}, {"sizes": 4, "query": 4}), run([122] * 9))
        self.assertEqual(({}, {"sizes": 3, "query": 3}), run([122, 122, 0]))
        self.assertEqual(({}, {"sizes": 1, "query": 1}), run([87]))
        self.assertEqual(({}, {"sizes": 1, "query": 0}), run([0], size_rc=87))


class UltrawideCapsAndHdr(unittest.TestCase):
    def tier(self, gib, w, h, cfg=SCALE, ram=64, hdd=None):
        return hw.recommend_tiers({"vram_bytes": gib * GIB}, {"width": w, "height": h}, ram * GIB, 500 * GIB, scale_cfg=cfg, storage_hdd=hdd)

    def test_ultrawide_pixel_area_counts_as_4k(self):
        self.assertEqual("4K", self.tier(24, 3440, 1440)["texture_tier"])
        self.assertEqual("4K", self.tier(20, 5120, 1440)["texture_tier"])
        self.assertEqual("2K", self.tier(24, 2560, 1440)["texture_tier"])
        self.assertEqual("4K", self.tier(24, 3440, 1439)["texture_tier"])  # 4,950,160 px
        self.assertEqual("2K", self.tier(24, 3440, 1438)["texture_tier"])  # 4,946,720 px
        moved = {"texture_tiers": {"4K": {"min_vram_gib": 16, "min_display_height": 2160}, "2K": {"min_vram_gib": 6}}}
        self.assertEqual("2K", self.tier(16, 3440, 1440, moved)["texture_tier"])
        self.assertEqual("4K", self.tier(20, 3440, 1440, moved)["texture_tier"])

    def test_resource_caps(self):
        cap = lambda **kw: (lambda r: (r["recommended_max_tier"], r["tier_caps"]))(self.tier(**{"gib": 24, "w": 2560, "h": 1440, **kw}))  # noqa: E731
        self.assertEqual((None, []), cap())
        self.assertEqual((2000, ["RAM_16GIB_OR_LESS"]), cap(ram=16))
        self.assertEqual((None, []), cap(ram=17))
        self.assertEqual((2500, ["HDD_STORAGE"]), cap(hdd=True))
        self.assertEqual((None, []), cap(hdd=False))
        self.assertEqual((2000, ["VRAM_BELOW_8GIB"]), cap(gib=6))
        self.assertEqual((2000, ["RAM_16GIB_OR_LESS", "HDD_STORAGE"]), cap(ram=16, hdd=True))
        self.assertTrue(all(c < 2500 for c in (hw.TIER_CAPS["RAM_16GIB_OR_LESS"], hw.TIER_CAPS["VRAM_BELOW_8GIB"])))
        self.assertLess(hw.TIER_CAPS["HDD_STORAGE"], 3000)

    def test_auto_hdr_policy_and_registry_parse(self):
        hdr, sdr = {"hdr_active": True}, {"hdr_active": False}
        self.assertEqual("CONFLICT", hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=True)["status"])
        self.assertEqual("DISABLE_AUTOHDR_FOR_SKYRIMSE", hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=None)["action"])
        self.assertEqual(("CS_HDR", None), tuple(hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=False).values()))
        self.assertEqual("AUTOHDR", hw.auto_hdr_policy(hdr, cs_hdr=False, autohdr=True)["status"])
        self.assertEqual("SDR_DESKTOP", hw.auto_hdr_policy(sdr, cs_hdr=True, autohdr=True)["status"])
        exe = r"E:\SteamLibrary\steamapps\common\Skyrim Special Edition\SkyrimSE.exe"
        glob = {"directxuserglobalsettings": "SwapEffectUpgradeEnable=1;AutoHDREnable=1;"}
        self.assertTrue(hw.read_autohdr(exe, values=glob))
        self.assertFalse(hw.read_autohdr(exe, values={**glob, exe.casefold(): "AppStatus=1;AutoHDREnable=0;"}))
        self.assertTrue(hw.read_autohdr(exe.upper(), values={exe.casefold(): "AppStatus=1;AutoHDREnable=2097;"}))
        self.assertFalse(hw.read_autohdr(None, values={"directxuserglobalsettings": "SwapEffectUpgradeEnable=1;"}))
        self.assertIsNone(hw.read_autohdr(exe, values={}))

    def test_report_carries_storage_and_auto_hdr(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b = FakeBackend([adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")], {"width": 3440, "height": 1440, "refresh_hz": 175, "color_space": 12})
            b.storage_is_hdd, b.autohdr_enabled = (lambda p: True), (lambda exe: True)
            rep = hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None, cs_hdr=True), backend=b, write=False)
            self.assertEqual((True, 2500, "4K", "CONFLICT"), (rep["system"]["storage_hdd"], rep["recommendations"]["recommended_max_tier"],
                                                               rep["recommendations"]["texture_tier"], rep["auto_hdr"]["status"]))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_live_storage_autohdr_and_ccd_keys(self):
        b = hw.DxgiDisplayBackend()
        self.assertIn(b.storage_is_hdd(os.environ.get("SystemDrive", "C:") + "\\"), (True, False, None))
        self.assertIn(b.autohdr_enabled(), (True, False, None))
        self.assertTrue(all(isinstance(k, tuple) and len(k) == 2 and len(k[0]) == 2 for k in hw._ccd()))


class M3HardwareFixes(unittest.TestCase):
    def test_dlss_g_only_on_ada_and_blackwell(self):
        for dev, desc, fg in ((0x2204, "NVIDIA GeForce RTX 3090", "fsr_fg"), (0x1E07, "NVIDIA GeForce RTX 2080 Ti", "fsr_fg"),
                              (0x24B0, "NVIDIA RTX A4000", "fsr_fg"), (0x2684, "NVIDIA GeForce RTX 4090", "dlss_g"),
                              (0x2B85, "NVIDIA GeForce RTX 5090", "dlss_g")):
            got = hw.select_primary_gpu([BASIC, adapter(0x10DE, dev, 24, desc)])
            self.assertEqual(("nvidia", 3, fg, True), (got["vendor"], got["upscale_method"], got["fg_family"], got["fg_supported"]), desc)

    def test_disk_and_storage_probe_the_mo2_drive_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b, seen = FakeBackend([adapter(0x10DE, 0x2684, 24, "NVIDIA GeForce RTX 4090")], {"width": 2560, "height": 1440}), []
            b.storage_is_hdd = lambda p: seen.append(("hdd", p)) or False
            usage = lambda p: seen.append(("free", p)) or SimpleNamespace(free=500 * GIB)  # noqa: E731
            with mock.patch.object(hw.shutil, "disk_usage", side_effect=usage):
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir="P:/prof", game="G:/game", mo2="M:/mo2"), backend=b, write=False)
                self.assertEqual([("free", "M:/mo2"), ("hdd", "M:/mo2")], seen)
                seen.clear()
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir="P:/prof", game="G:/game"), backend=b, write=False)
                self.assertEqual([("free", "P:/prof"), ("hdd", "P:/prof")], seen)

    def test_ultrawide_pixel_area_sets_balanced_quality(self):
        plan = lambda wdt, hgt: hw.resolve_upscaler_plan({"gpu": {"upscale_method": 3, "fg_family": "dlss_g"}, "display": {"width": wdt, "height": hgt, "refresh_hz": 60}})["quality_mode"]  # noqa: E731
        self.assertEqual(("balanced", "balanced", "balanced", "quality", "quality"), (plan(3840, 2160), plan(3440, 1440), plan(5120, 1440), plan(2560, 1440), plan(3440, 1438)))
        self.assertEqual(4_950_000, hw.UW_4K_PIXELS)

    def test_dxgi_vram_probe_and_safe_fallback(self):
        desc = {0: hw.ADAPTER_DESC3(vendor=0x1414, vram=0, flags=0x2), 1: hw.ADAPTER_DESC3(vendor=0x10DE, vram=24 * GIB), 2: hw.ADAPTER_DESC3(vendor=0x8086, vram=GIB)}
        info = {i: (ctypes.c_uint64 * 4)(20 * GIB, 5 * GIB, 0, 0) for i in (0, 1)} | {2: (ctypes.c_uint64 * 4)(2 * GIB, GIB, 0, 0)}
        fill = lambda src: lambda ad, *a: (ctypes.memmove(a[-1], ctypes.byref(src[ad]), ctypes.sizeof(src[ad])), 0)[1]  # noqa: E731
        backend = SimpleNamespace(_adapters=lambda: [(i, i) for i in (2, 0, 1)])
        with mock.patch.object(hw, "_com", side_effect=lambda _p, slot, *a: fill(desc if slot == 18 else info)):
            self.assertEqual((15 * GIB, 24 * GIB), hw.query_dxgi_vram_usage(backend=backend))  # Budget < dedicated: total is the card
            info[1][0] = 30 * GIB  # Budget > dedicated (shared memory counted): total follows the budget
            self.assertEqual((25 * GIB, 30 * GIB), hw.query_dxgi_vram_usage(backend=backend))
        def broken():
            raise hw.HardwareError("DXGI_FACTORY6_UNAVAILABLE")
        self.assertIsNone(hw.query_dxgi_vram_usage(backend=SimpleNamespace(_adapters=broken)))
        self.assertIsNone(hw.query_dxgi_vram_usage(backend=SimpleNamespace(_adapters=lambda: [])))
        live = hw.query_dxgi_vram_usage()
        self.assertTrue(live is None or (len(live) == 2 and 0 <= live[0] <= live[1]), live)


if __name__ == "__main__":
    unittest.main()
