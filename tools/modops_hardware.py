"""DXGI 1.6 hardware probe: GPU, HDR output, texture tier and upscaler plan."""
import ctypes, datetime, hashlib, itertools, json, os, re, shutil, subprocess, sys, time, uuid
from collections import Counter
from ctypes import wintypes as w
from pathlib import Path
from types import SimpleNamespace
from modops_shared import read_json, read_json_or, run_hidden, say, write_json
HARDWARE_SCHEMA, GIB = "modops.hardware-report.v2", 2**30
# DXGI_ADAPTER_FLAG3_SOFTWARE is 0x2 (0x4 is ACG_COMPATIBLE and is set on real GPUs).
SOFTWARE_VENDOR, FLAG3_SOFTWARE, HDR10_COLOR_SPACE, HIGH_PERFORMANCE = 0x1414, 0x2, 12, 2
VENDORS = {0x10DE: "nvidia", 0x1002: "amd", 0x8086: "intel"}
UPSCALE = {"nvidia": (3, "dlss_g"), "amd": (2, "fsr_fg"), "intel": (2, "fsr_fg"), "generic": (0, "none")}  # CS 2.0.6: 2 FSR, 3 DLSS, no XeSS
FG_MIN_HZ, LOW_VRAM_GIB, INTEL_FG_MIN_GIB, RTX_MIN_DEVICE = 200, 8, 6, 0x1E00
TUNE_FG_MIN_HZ = FG_MIN_HZ  # one FG threshold: the upscaler plan and modops_stability.tune() agree
# VRR frame cap: FG caps output frames at half refresh with headroom; FG off keeps 3 fps under refresh (5 at 200 Hz and up).
def vrr_frame_cap(refresh, fg): return max(1, refresh // 2 - 3 if fg else refresh - (5 if refresh >= 200 else 3))
# DLSS Frame Generation needs Ada (AD10x from 0x2680) or Blackwell; Turing/Ampere RTX use FSR FG instead.
ADA_MIN_DEVICE = 0x2680
FG_GPU_RE = re.compile(r"\bRTX [4-9]0[5-9]0D?\b|\b(?:Ada|Blackwell|Arc)\b|\bRadeon(?:\(TM\))? (?:RX [6-9]\d{3}|PRO)\b", re.I)
def cpu_isa():
    """Highest supported x86 SIMD level for physics DLL selection (Faster HDT-SMP): avx512, avx2, avx, or none."""
    try:
        fn = _api("kernel32", "IsProcessorFeaturePresent", w.BOOL, w.DWORD)
        xstate = _api("kernel32", "GetEnabledXStateFeatures", ctypes.c_uint64)() if hasattr(ctypes.windll.kernel32, "GetEnabledXStateFeatures") else 0xE7
        if (xstate & 0xE0) == 0xE0 and fn(41): return "avx512"
        if (xstate & 0x4) == 0x4 and fn(40): return "avx2"
        if (xstate & 0x4) == 0x4 and fn(39): return "avx"
        return "none"
    except (OSError, AttributeError): return "avx"
# Turing-era NVIDIA dies without RT cores (GTX 16xx and MX/T-series): TU117 and TU116 device-id blocks.
NON_RT_RANGES = ((0x1F80, 0x1FFF), (0x2180, 0x21FF))
D3D12_RAYTRACING_TIER_1_0 = 10
# Ultrawide 4K textures: 3440x1440 (4,953,600 px) and up, with the VRAM a 4K set needs.
UW_4K_PIXELS, UW_4K_VRAM_GIB = 4_950_000, 20
# (reason, cap): lowest applicable cap wins; each sits below the size tier that needs the missing resource.
TIER_CAPS = {"RAM_16GIB_OR_LESS": 2000, "HDD_STORAGE": 2500, "VRAM_BELOW_8GIB": 2000, "VRAM_BELOW_6GIB": 1000}
# What a PC gets: the first size whose RAM, graphics memory and free disk (GiB, installed) all fit; 0 is the small base list.
SIZE_LADDER = ((1500, 32, 10, 220), (1000, 16, 6, 150), (0, 8, 0, 45))  # shortcut: ends at the largest live-verified size; add a row when a larger one passes
MIN_WINDOWS_BUILD = 17763  # Windows 10 1809: Qt 6 in MO2 needs it
ERROR_INSUFFICIENT_BUFFER, CCD_ATTEMPTS = 122, 4
AUTOHDR_KEY, AUTOHDR_GLOBAL = r"Software\Microsoft\DirectX\UserGpuPreferences", "DirectXUserGlobalSettings"
# (min ratio, aspect, fov_world, fov_1st, safe_zone_x); None keeps the game default FOV.
ASPECTS = ((3.00, "32:9", 105.0, 95.0, 0.25), (2.05, "21:9", 95.0, 90.0, 0.125), (1.68, "16:9", None, None, 0.0), (1.55, "16:10", None, None, 0.0))
IID_FACTORY6 = "{c1b6694f-ff09-44a9-b03c-77900a0a1d17}"
IID_ADAPTER4 = "{3c8d99d1-4fbf-4181-a82c-af66bf7bd24e}"
IID_OUTPUT6 = "{068346e8-aaec-4b84-add7-137f513f77a1}"
IID_DXGI_DEVICE = "{54ec77fa-1377-44e6-8c32-88fd5f44c84c}"
class HardwareError(RuntimeError): pass
class GUID(ctypes.Structure): _fields_ = [("b", ctypes.c_ubyte * 16)]
class LUID(ctypes.Structure): _fields_ = [("low", w.DWORD), ("high", w.LONG)]
class ADAPTER_DESC3(ctypes.Structure):
    _fields_ = [("desc", w.WCHAR * 128), ("vendor", w.UINT), ("device", w.UINT), ("subsys", w.UINT), ("rev", w.UINT), ("vram", ctypes.c_size_t), ("sysmem", ctypes.c_size_t), ("shared", ctypes.c_size_t), ("luid", LUID), ("flags", w.UINT), ("gfx_preempt", ctypes.c_int), ("compute_preempt", ctypes.c_int)]
class OUTPUT_DESC1(ctypes.Structure):
    _fields_ = [("name", w.WCHAR * 32), ("rect", w.RECT), ("attached", w.BOOL), ("rotation", ctypes.c_int), ("monitor", w.HMONITOR), ("bits", w.UINT), ("color_space", ctypes.c_int), ("primaries", ctypes.c_float * 8), ("min_lum", ctypes.c_float), ("max_lum", ctypes.c_float), ("max_full_frame_lum", ctypes.c_float)]
class PATH_INFO(ctypes.Structure):
    _fields_ = [("src_luid", LUID), ("src_id", w.UINT), ("src_mode", w.UINT), ("src_flags", w.UINT), ("tgt_luid", LUID),
                ("tgt_id", w.UINT), ("tgt_mode", w.UINT), ("tech", w.UINT), ("rotation", w.UINT), ("scaling", w.UINT),
                ("hz_num", w.UINT), ("hz_den", w.UINT), ("scan", w.UINT), ("available", w.BOOL), ("tgt_flags", w.UINT), ("flags", w.UINT)]
class DEVICE_INFO(ctypes.Structure): _fields_ = [("type", w.UINT), ("size", w.UINT), ("luid", LUID), ("id", w.UINT), ("payload", ctypes.c_ubyte * 64)]
class MEMORY_STATUS(ctypes.Structure): _fields_ = [("length", w.DWORD), ("load", w.DWORD), ("total_phys", ctypes.c_ulonglong), *((f"q{i}", ctypes.c_ulonglong) for i in range(6))]
def _guid(text): return GUID((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le))
def _com(ptr, slot, *argtypes):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtbl[slot])
def vram_gib(size): return round(size / GIB)  # DXGI reports 7.75 GiB on an 8 GB card
def memory_status():
    ms = MEMORY_STATUS(length=ctypes.sizeof(MEMORY_STATUS))
    return ms if _api("kernel32", "GlobalMemoryStatusEx", w.BOOL, ctypes.POINTER(MEMORY_STATUS))(ctypes.byref(ms)) else None
def has_battery():  # BatteryFlag 128: none; 255 (unknown) counts
    try: return bool(_api("kernel32", "GetSystemPowerStatus", w.BOOL, ctypes.c_void_p)(s := (w.DWORD * 3)())) and s[0] >> 8 & 0xFF != 128
    except (AttributeError, OSError): return False
def session_of(pid):
    ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(found := w.DWORD()))
    return found.value
def screen_taken():  # a full-screen program, a full-screen game or a presentation
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state := ctypes.c_int()))
    return state.value in (2, 3, 4)
def gamepad_used():
    """A button, trigger or stick is held within one second: Windows does not count a gamepad as input."""
    pad = (ctypes.c_uint8 * 16)()  # XINPUT_STATE: packet, buttons, two triggers, four sticks
    here = lambda i: not ctypes.windll.xinput1_4.XInputGetState(i, pad)
    held = lambda: any(pad[4:6]) or max(pad[6:8]) > 60 or any(abs(int.from_bytes(bytes(pad[k:k + 2]), "little", signed=True)) > 12000 for k in (8, 10, 12, 14))
    pads = [i for i in range(4) if here(i)]  # an empty slot is slow to ask: once
    return any(here(i) and held() or time.sleep(0.1) for _ in range(10) for i in pads)
def on_battery():
    try: return bool(_api("kernel32", "GetSystemPowerStatus", w.BOOL, ctypes.c_void_p)(s := (w.DWORD * 3)())) and s[0] & 0xFF == 0  # ACLineStatus
    except (AttributeError, OSError): return False
def dxgi_vrr_fallback(*, backend=None):
    """Vendor-neutral VRR fallback for AMD/Intel adapters: DXGI tearing + high-refresh (>=120 Hz) primary display."""
    if os.name != "nt" and backend is None: return None
    try:
        b = backend or DxgiDisplayBackend()
        gpu = select_primary_gpu(list(b.enum_high_perf_adapters()))
        if gpu["vendor"] not in ("amd", "intel"): return None
        tearing = b.supports_tearing() if hasattr(b, "supports_tearing") else True
        if tearing is False: return False
        hz = int(probe_hdr_display(gpu["luid"], backend=b).get("refresh_hz") or 0)
        return True if hz >= 120 and tearing is True else None
    except (AttributeError, OSError, TypeError, ValueError, HardwareError): return None
def nvapi_vrr(*, backend=None):
    """VRR possible and requested on the primary display; falls back to DXGI+refresh probe on AMD/Intel."""
    def call(fid, *args):
        fn = query(fid)
        return ctypes.CFUNCTYPE(ctypes.c_int, *map(type, args))(fn)(*args) if fn else -1
    try:
        query = ctypes.CDLL("nvapi64.dll").nvapi_QueryInterface
        query.restype, query.argtypes = ctypes.c_void_p, [w.UINT]
        display, info = w.UINT(), (w.UINT * 6)(24 | 1 << 16)  # NV_GET_VRR_INFO_VER1
        # Initialize, DISP_GetGDIPrimaryDisplayId, Disp_GetVRRInfo
        if not (call(0x0150E828) or call(0x1E9D8A31, ctypes.pointer(display)) or call(0xDF8FDA57, display, ctypes.pointer(info))):
            return info[1] & 6 == 6
    except (AttributeError, OSError, TypeError, ValueError): pass
    return dxgi_vrr_fallback(backend=backend)
def _release(ptr):
    if ptr: _com(ptr, 2)(ptr)
def _api(dll, name, restype, *argtypes):
    fn = getattr(ctypes.WinDLL(dll), name)
    fn.argtypes, fn.restype = list(argtypes), restype
    return fn
class DxgiDisplayBackend:
    def _adapters(self):
        fac, pp = ctypes.c_void_p(), ctypes.POINTER(ctypes.c_void_p)
        if _api("dxgi", "CreateDXGIFactory2", ctypes.c_long, w.UINT, ctypes.POINTER(GUID), pp)(0, ctypes.byref(_guid(IID_FACTORY6)), ctypes.byref(fac)) < 0: raise HardwareError("DXGI_FACTORY6_UNAVAILABLE")
        enum = _com(fac, 29, w.UINT, ctypes.c_int, ctypes.POINTER(GUID), pp)
        try:
            for i in itertools.count():
                ad = ctypes.c_void_p()
                if enum(fac, i, HIGH_PERFORMANCE, ctypes.byref(_guid(IID_ADAPTER4)), ctypes.byref(ad)) < 0: return
                try: yield i, ad
                finally: _release(ad)
        finally: _release(fac)
    def enum_high_perf_adapters(self):
        out = []
        for i, ad in self._adapters():
            d, umd = ADAPTER_DESC3(), ctypes.c_longlong()
            if _com(ad, 18, ctypes.POINTER(ADAPTER_DESC3))(ad, ctypes.byref(d)) < 0: continue
            ok = _com(ad, 9, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_longlong))(ad, ctypes.byref(_guid(IID_DXGI_DEVICE)), ctypes.byref(umd)) >= 0
            driver = ".".join(str(umd.value >> s & 0xFFFF) for s in (48, 32, 16, 0)) if ok else None
            out.append({"description": d.desc, "vendor_id": d.vendor, "device_id": d.device, "vram_bytes": d.vram, "flags": d.flags, "luid": [d.luid.high, d.luid.low], "driver_version": driver, "order": i})
        return out
    def query_target_display(self, adapter_luid):
        outs = []
        for _, ad in self._adapters():
            desc = ADAPTER_DESC3()
            ok = _com(ad, 18, ctypes.POINTER(ADAPTER_DESC3))(ad, ctypes.byref(desc)) >= 0
            luid = (desc.luid.high, desc.luid.low) if ok else None
            for j in itertools.count():
                o, o6 = ctypes.c_void_p(), ctypes.c_void_p()
                if _com(ad, 7, w.UINT, ctypes.POINTER(ctypes.c_void_p))(ad, j, ctypes.byref(o)) < 0: break
                try:
                    d = OUTPUT_DESC1()
                    if _com(o, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(o, ctypes.byref(_guid(IID_OUTPUT6)), ctypes.byref(o6)) >= 0:
                        if _com(o6, 27, ctypes.POINTER(OUTPUT_DESC1))(o6, ctypes.byref(d)) >= 0 and d.attached: outs.append((luid, d))
                finally: _release(o6), _release(o)
        if not outs: return {}
        luid, d = pick_output(outs, None)  # the Windows primary, like tune()
        row = ccd_row(_ccd(), luid, d.name)
        hz, white = row[0], row[1]
        pw, ph = row[2:4] if len(row) >= 4 else (0, 0)
        return {"width": pw or (d.rect.right - d.rect.left), "height": ph or (d.rect.bottom - d.rect.top), "refresh_hz": hz, "color_space": d.color_space,
                "max_luminance": round(d.max_lum, 1), "sdr_white_raw": white, "device": d.name}
    def supports_tearing(self):
        fac, pp, allow = ctypes.c_void_p(), ctypes.POINTER(ctypes.c_void_p), w.BOOL()
        hr = _api("dxgi", "CreateDXGIFactory2", ctypes.c_long, w.UINT, ctypes.POINTER(GUID), pp)(0, ctypes.byref(_guid(IID_FACTORY6)), ctypes.byref(fac))
        if hr < 0: return None
        try: return bool(allow.value) if _com(fac, 28, w.UINT, ctypes.c_void_p, w.UINT)(fac, 0, ctypes.byref(allow), ctypes.sizeof(allow)) >= 0 else None
        finally: _release(fac)
    def system_memory_bytes(self): return getattr(memory_status(), "total_phys", 0)
    def _storage(self, path, prop):  # raw answer of IOCTL_STORAGE_QUERY_PROPERTY
        drive = os.path.splitdrive(os.path.abspath(path))[0]
        create = _api("kernel32", "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
        handle = create("\\\\.\\" + drive, 0, 3, None, 3, 0, None) if drive else None
        if handle in (None, w.HANDLE(-1).value): return b""
        ioctl = _api("kernel32", "DeviceIoControl", w.BOOL, w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p)
        query, out, n = (w.DWORD * 3)(prop, 0, 0), ctypes.create_string_buffer(1024), w.DWORD()
        try: ok = ioctl(handle, 0x2D1400, query, 12, out, 1024, ctypes.byref(n), None)
        finally: _api("kernel32", "CloseHandle", w.BOOL, w.HANDLE)(handle)
        return out.raw[:n.value] if ok else b""
    def storage_is_hdd(self, path): return bool(raw[8]) if len(raw := self._storage(path, 7)) >= 9 else None  # StorageDeviceSeekPenaltyProperty
    def drives(self):
        """Internal NTFS drives: a USB disk is never chosen, and MO2 needs NTFS."""
        rows, fs = [], ctypes.create_unicode_buffer(32)
        volume = _api("kernel32", "GetVolumeInformationW", w.BOOL, w.LPCWSTR, *[ctypes.c_void_p] * 5, w.LPWSTR, w.DWORD)
        for root in (f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZAB"):
            if _api("kernel32", "GetDriveTypeW", w.UINT, w.LPCWSTR)(root) != 3 or not volume(root, *[None] * 5, fs, 32): continue
            if fs.value == "NTFS" and self._storage(root, 0)[28:29] != b"\x07":  # BusTypeUsb
                rows.append({"drive": root[:2], "free_gib": shutil.disk_usage(root).free / GIB, "hdd": self.storage_is_hdd(root)})
        return rows
    def autohdr_enabled(self, game_exe=None): return read_autohdr(game_exe)
_AUTOHDR_TOKEN_RE = re.compile(r"(?:^|;)\s*AutoHDREnable=(\d+)\s*(?=;|\Z)", re.I)
_AUTOHDR_EXE_RE = re.compile(r"^[A-Za-z]:\\(?:[^<>:\"/\\|?*\x00-\x1f]+\\)*skyrimse\.exe\Z", re.I)
def read_autohdr(game_exe=None, *, values=None):
    if values is None:
        import winreg
        values = {}
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOHDR_KEY) as key:
                for i in itertools.count():
                    name, value, _ = winreg.EnumValue(key, i)
                    values[name.casefold()] = str(value)
        except OSError: pass
    app_val, glob_val = values.get(str(game_exe or "").casefold()), values.get(AUTOHDR_GLOBAL.casefold())
    m = _AUTOHDR_TOKEN_RE.search(app_val or "") or _AUTOHDR_TOKEN_RE.search(glob_val or "")
    return None if (app_val is None and glob_val is None) else bool(m and int(m.group(1)) & 1)
def auto_hdr_policy(display, *, cs_hdr, autohdr):
    if not display.get("hdr_active"): return {"status": "SDR_DESKTOP", "action": None}
    if autohdr is None: return {"status": "AUTOHDR_UNVERIFIED", "action": "DISABLE_AUTOHDR_FOR_SKYRIMSE" if cs_hdr else None}
    if cs_hdr and autohdr: return {"status": "CONFLICT", "action": "DISABLE_AUTOHDR_FOR_SKYRIMSE"}
    return {"status": "CS_HDR" if cs_hdr else "AUTOHDR" if autohdr else "HDR_PASSTHROUGH", "action": None}
def pick_output(outs, adapter_luid):
    mine = [o for o in outs if adapter_luid is not None and o[0] == tuple(adapter_luid)]
    return min(mine or outs, key=lambda o: (o[1].rect.left, o[1].rect.top) != (0, 0))
def ccd_row(ccd, luid, name):
    if luid is not None and (tuple(luid), name) in ccd: return ccd[(tuple(luid), name)]
    return next((row for (_, n), row in ccd.items() if n == name), (0, 0, 0, 0))
def _ccd(*, sizes=None, query=None, info=None):
    pu = ctypes.POINTER(w.UINT)
    sizes = sizes or _api("user32", "GetDisplayConfigBufferSizes", ctypes.c_long, w.UINT, pu, pu)
    query = query or _api("user32", "QueryDisplayConfig", ctypes.c_long, w.UINT, pu, ctypes.POINTER(PATH_INFO), pu, ctypes.c_void_p, ctypes.c_void_p)
    for _ in range(CCD_ATTEMPTS):
        np, nm = w.UINT(), w.UINT()
        if sizes(2, ctypes.byref(np), ctypes.byref(nm)): return {}
        paths, modes = (PATH_INFO * np.value)(), (ctypes.c_ubyte * (64 * nm.value))()
        rc = query(2, ctypes.byref(np), paths, ctypes.byref(nm), modes, None)
        if rc != ERROR_INSUFFICIENT_BUFFER: break
    if rc: return {}
    info = info or _api("user32", "DisplayConfigGetDeviceInfo", ctypes.c_long, ctypes.POINTER(DEVICE_INFO))
    buf, out = bytes(modes), {}
    for p in paths[: np.value]:
        src, sdr = DEVICE_INFO(type=1, size=84, luid=p.src_luid, id=p.src_id), DEVICE_INFO(type=11, size=24, luid=p.tgt_luid, id=p.tgt_id)
        if info(ctypes.byref(src)) == 0:
            white = int.from_bytes(bytes(sdr.payload[:4]), "little") if info(ctypes.byref(sdr)) == 0 else 0
            off = 64 * p.src_mode
            src_mode = p.src_mode < nm.value and int.from_bytes(buf[off : off + 4], "little") == 1
            pw = int.from_bytes(buf[off + 16 : off + 20], "little") if src_mode else 0
            ph = int.from_bytes(buf[off + 20 : off + 24], "little") if src_mode else 0
            key = ((p.src_luid.high, p.src_luid.low), bytes(src.payload).decode("utf-16-le").split("\0")[0])
            out[key] = (round(p.hz_num / p.hz_den) if p.hz_den else 0, white, pw, ph)
    return out
def probe_dxgi_adapters(*, backend=None): return list((backend or DxgiDisplayBackend()).enum_high_perf_adapters())
def pdh_dedicated_vram_bytes(luid=None):
    """Adapter-wide dedicated VRAM bytes via Win32 PDH (works across NVIDIA, AMD, and Intel regardless of process)."""
    if os.name != "nt": return None
    try:
        pdh, q, c = ctypes.WinDLL("pdh"), w.HANDLE(), w.HANDLE()
        class _V(ctypes.Structure): _fields_ = [("status", w.DWORD), ("pad", w.DWORD), ("val", ctypes.c_longlong)]
        class _I(ctypes.Structure): _fields_ = [("name", w.LPCWSTR), ("v", _V)]
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0: return None
        try:
            if pdh.PdhAddEnglishCounterW(q, r"\GPU Adapter Memory(*)\Dedicated Usage", 0, ctypes.byref(c)) != 0 or pdh.PdhCollectQueryData(q) != 0: return None
            sz, cnt = w.DWORD(0), w.DWORD(0)
            pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(sz), ctypes.byref(cnt), None)
            if not sz.value or not cnt.value: return None
            buf = (ctypes.c_byte * sz.value)()
            if pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(sz), ctypes.byref(cnt), buf) != 0: return None
            tag = f"luid_0x{luid[0] & 0xFFFFFFFF:08x}_0x{luid[1] & 0xFFFFFFFF:08x}_phys_" if luid else ""
            vals = [it.v.val for it in (_I * cnt.value).from_buffer(buf) if it.v.status == 0 and (not tag or tag in (it.name or "").lower())]
            return sum(vals) if tag and vals else (max(vals) if vals else None)
        finally: pdh.PdhCloseQuery(q)
    except (OSError, AttributeError, ValueError, IndexError, TypeError): return None
def query_dxgi_vram_usage(*, backend=None):
    if os.name != "nt" and backend is None: return None
    best = None
    try:
        for _, ad in (backend or DxgiDisplayBackend())._adapters():
            d, info = ADAPTER_DESC3(), (ctypes.c_uint64 * 4)()  # Budget, CurrentUsage, 2 reservation fields
            if _com(ad, 18, ctypes.POINTER(ADAPTER_DESC3))(ad, ctypes.byref(d)) < 0 or d.vendor == SOFTWARE_VENDOR or d.flags & FLAG3_SOFTWARE: continue
            key = (d.vram, d.vendor, d.device, (d.luid.high, d.luid.low))
            if _com(ad, 14, w.UINT, ctypes.c_int, ctypes.POINTER(ctypes.c_uint64 * 4))(ad, 0, 0, ctypes.byref(info)) >= 0 and (best is None or key > best[0]):
                used = pdh_dedicated_vram_bytes([d.luid.high, d.luid.low]) if backend is None else None
                free = max(0, d.vram - used) if used is not None else max(0, info[0] - info[1])
                best = (key, free, max(d.vram, info[0]))
    except (OSError, ValueError, HardwareError): return None
    return best and best[1:]
def has_rt_cores(a):
    if a.get("rt_tier") is not None: return a["rt_tier"] >= D3D12_RAYTRACING_TIER_1_0
    dev = a["device_id"]
    return dev >= RTX_MIN_DEVICE and not any(lo <= dev <= hi for lo, hi in NON_RT_RANGES) and not re.search(r"\bGTX\b", a.get("description", ""))
def select_primary_gpu(adapters, *, proxy_report=None):
    hw = [a for a in adapters if a["vendor_id"] != SOFTWARE_VENDOR and not a.get("flags", 0) & FLAG3_SOFTWARE]
    if not hw: raise HardwareError("DXGI_NO_HARDWARE_ADAPTER")
    a = max(hw, key=lambda a: (a["vram_bytes"], a["vendor_id"], a["device_id"], tuple(a.get("luid") or ())))
    vendor = VENDORS.get(a["vendor_id"], "generic")
    rtx = vendor == "nvidia" and has_rt_cores(a)
    family = vendor if rtx or vendor == "amd" or vendor == "intel" and vram_gib(a["vram_bytes"]) >= INTEL_FG_MIN_GIB else "generic"
    conflict = bool(proxy_report and proxy_report.get("status") == "FAIL")
    method, fg = UPSCALE[family]
    if family == "nvidia" and a["device_id"] < ADA_MIN_DEVICE: fg = "fsr_fg"
    return {**a, "vendor": vendor, "upscale_method": method, "fg_family": fg, "fg_supported": fg != "none" and not conflict, "proxy_conflict": conflict}
def classify_aspect_ratio(width, height):
    r = width / height if width and height else 0.0
    low, name, fov_world, fov_1st, safe = next((a for a in ASPECTS if r >= a[0]), (0, "other", None, None, 0.0))
    return {"aspect": name, "ratio": round(r, 4), "fov_world": fov_world, "fov_1st": fov_1st, "safe_zone_x": safe, "ultrawide_patches": low >= 2.05}
def probe_hdr_display(adapter_luid=None, *, backend=None):
    raw = (backend or DxgiDisplayBackend()).query_target_display(adapter_luid) or {}
    width, height, hdr = raw.get("width", 0), raw.get("height", 0), raw.get("color_space") == HDR10_COLOR_SPACE
    white = raw.get("sdr_white_raw") or 0
    # shortcut: HDR capability is inferred from EDID peak >= 400 nits while HDR is off; upgrade with IDXGIOutput6 checks.
    return {"width": width, "height": height, "refresh_hz": int(raw.get("refresh_hz") or 0), **classify_aspect_ratio(width, height),
            "hdr_supported": hdr or (raw.get("max_luminance") or 0) >= 400, "hdr_active": hdr,
            "sdr_white_nits": round(white / 1000.0 * 80.0, 1) if white else (203.0 if hdr else 80.0),
            "peak_nits": (raw.get("max_luminance") or 1000.0) if hdr else 80.0}
def recommend_tiers(gpu_info, display_info, ram_bytes, *, scale_cfg, storage_hdd=None):
    tiers, vram = scale_cfg["texture_tiers"], vram_gib(gpu_info["vram_bytes"])
    height, pixels = display_info.get("height") or 0, (display_info.get("width") or 0) * (display_info.get("height") or 0)
    tall = lambda t: height >= tiers[t].get("min_display_height", 0) or t == "4K" and pixels >= UW_4K_PIXELS and vram >= UW_4K_VRAM_GIB
    fits = lambda t: vram >= tiers[t]["min_vram_gib"] and tall(t)
    texture = "4K" if fits("4K") else "2K" if fits("2K") else "1K"
    caps = [r for r, hit in (("RAM_16GIB_OR_LESS", ram_bytes <= 16 * GIB), ("HDD_STORAGE", storage_hdd is True), ("VRAM_BELOW_8GIB", vram < LOW_VRAM_GIB), ("VRAM_BELOW_6GIB", vram < 6)) if hit]
    return {"texture_tier": texture, "needs_low_vram_pass": texture == "1K" and vram <= scale_cfg.get("low_vram_gib", LOW_VRAM_GIB),
            "recommended_max_tier": min((TIER_CAPS[r] for r in caps), default=None), "tier_caps": caps}
def graphics_preset(vram, display):  # a start value until C1 has measured; beyond 4K the pixels eat the graphics memory
    fit = vram * min(1, 3840 * 2160 / max(1, (display.get("width") or 0) * (display.get("height") or 0)))
    steps = (("ultra", 16), ("ultra-gi", 12), ("high", 8), ("medium", 6), ("low", 0))
    return next(name for name, need in steps if fit >= need)
def pc_facts(*, backend=None):
    """Everything plan_pc needs; gpu is None while Windows has no graphics driver."""
    b = backend or DxgiDisplayBackend()
    try: gpu = select_primary_gpu(probe_dxgi_adapters(backend=b))
    except HardwareError: gpu = None
    native = _reg_read("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "PROCESSOR_ARCHITECTURE")  # an emulated x64 process sees AMD64
    return {"ram_gib": b.system_memory_bytes() / GIB, "gpu": gpu, "cpu_isa": cpu_isa(),
            "display": probe_hdr_display(gpu["luid"], backend=b) if gpu else {}, "drives": b.drives(),
            "build": sys.getwindowsversion().build, "arm64": native == "ARM64", "on_battery": on_battery(), "audio": __import__("modops_audio").probe_default_audio_format()["code"]}
def best_drive(drives, need=SIZE_LADDER[0][3]): return max(drives, key=lambda d: (d["free_gib"] >= need, d["hdd"] is not True, d["free_gib"]), default=None)
def plan_pc(pc, *, scale_cfg, free_gib=None):
    """List size, textures and start preset for this PC, or `refuse` with the reason; free_gib overrides the best drive (None: do not judge the disk)."""
    if pc.get("arm64"): return {"refuse": say("pc", "arm")}
    if (build := pc["build"]) < MIN_WINDOWS_BUILD: return {"refuse": say("pc", "windows", build)}
    if not (gpu := pc.get("gpu")): return {"refuse": say("pc", "vram", SIZE_LADDER[-1][2])}
    ram, vram = pc["ram_gib"], vram_gib(gpu["vram_bytes"])
    # 0.85: firmware and integrated graphics keep a share of the RAM
    size = next((n for n, r, v, d in SIZE_LADDER if ram >= r * 0.85 and vram >= v and (free_gib is None or free_gib >= d)), None)
    if size is None:
        _, least, _, disk = SIZE_LADDER[-1]
        if ram < least * 0.85: return {"refuse": say("pc", "ram_short", f"{ram:.0f}", least)}
        return {"refuse": say("pc", "disk_short", f"{free_gib:.0f}", disk)}
    rec = recommend_tiers(pc["gpu"], pc["display"], ram * GIB, scale_cfg=scale_cfg)
    _, r, v, d = SIZE_LADDER[max(0, next(i for i, row in enumerate(SIZE_LADDER) if row[0] == size) - 1)]  # the next larger list: what this PC lacks for it
    lacks = [text for text, short in (
        (say("pc", "ram", r), ram < r * 0.85),
        (say("pc", "vram", v), vram < v),
        (say("pc", "disk", d), free_gib is not None and free_gib < d)) if short]
    name = say("pc", "list", size) if size else say("pc", "basic")
    text = say("pc", "plan", f"{ram:.0f}", say("pc", "vram", vram) if vram else say("pc", "no_card"), name, rec["texture_tier"])
    if lacks: text += say("pc", "larger", say("pc", "and").join(lacks))
    if pc["on_battery"]: text += say("pc", "battery")
    if pc.get("audio") == "AUDIO_SAMPLE_RATE_ABOVE_48KHZ": text += say("pc", "audio")  # XAudio2 dies at the start
    return {"refuse": None, "size": size, "disk_gib": next(row[3] for row in SIZE_LADDER if row[0] == size),
            "texture_tier": rec["texture_tier"], "preset": graphics_preset(vram, pc["display"]), "text": text + say("pc", "end")}
def driver_age(version, *, today=None):
    """Date of the installed driver and whether it is more than a year old; {} when Windows does not say."""
    key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        subs = (f"{key}\\{i:04d}" for i in range(16))
        found = next(d for sub in subs if _reg_read("HKLM", sub, "DriverVersion") == version and (d := _reg_read("HKLM", sub, "DriverDate")))
    except (ImportError, OSError, StopIteration): return {}
    month, day, year = map(int, found.split("-"))
    return {"date": f"{year}-{month:02d}-{day:02d}", "old": ((today or datetime.date.today()) - datetime.date(year, month, day)).days > 365}
def build_hardware_report(ctx, *, backend=None, write=True):
    backend = backend or DxgiDisplayBackend()
    gpu = select_primary_gpu(adapters := probe_dxgi_adapters(backend=backend), proxy_report=getattr(ctx, "proxy_report", None))
    display = probe_hdr_display(gpu["luid"], backend=backend)
    scale = read_json(ctx.catalogue)["scale"]
    disk = getattr(ctx, "mo2", None) or getattr(ctx, "profile_dir", None) or ctx.game  # mods live on the MO2 drive, not the game's
    ram, free = backend.system_memory_bytes(), shutil.disk_usage(disk).free
    hdd = backend.storage_is_hdd(disk) if hasattr(backend, "storage_is_hdd") else None
    exe = getattr(ctx, "game_exe", None) or (getattr(ctx, "game", None) and Path(ctx.game, "SkyrimSE.exe"))
    hdr_row = _auto_hdr_row(ctx, exe, lambda *_: None, display=display, read=getattr(backend, "autohdr_enabled", lambda _: None))
    keep = ("vendor", "vendor_id", "device_id", "description", "vram_bytes", "driver_version", "luid", "upscale_method", "fg_family", "fg_supported", "proxy_conflict")
    gpu = {k: gpu.get(k) for k in keep}
    report = {"schema": HARDWARE_SCHEMA, "fingerprint": hashlib.sha256(json.dumps([gpu, display], sort_keys=True).encode()).hexdigest(), "gpu": gpu,
              "display": display, "system": {"ram_bytes": ram, "nvme_free_bytes": free, "storage_hdd": hdd, "hardware_gpus": sum(a["vendor_id"] in VENDORS for a in adapters)},
              "recommendations": {**recommend_tiers(gpu, display, ram, scale_cfg=scale, storage_hdd=hdd),
                                  "graphics_preset": graphics_preset(vram_gib(gpu["vram_bytes"] or 0), display)},
              "auto_hdr": {"status": hdr_row["policy"], "action": hdr_row["action"]}}
    pages = read_json_or(Path(__file__).resolve().parents[1] / "config" / "bootstrap-lock.json", {}).get("driver_pages") or {}
    report["driver"] = {"version": gpu["driver_version"], "url": pages.get(gpu["vendor"]), **driver_age(gpu["driver_version"])}
    if write: write_json(Path(ctx.profile_dir) / "modops-hardware-report.json", report)  # atomic, makes the profile dir
    return report
# Out-of-game optimizer: read-only audit, snapshot-first apply, restore from that snapshot.
ULTIMATE_PLAN, HIGH_PLAN = "e9a42b02-d5df-448d-aa00-03f14749eb61", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
MODOPS_ULTIMATE = "e9a42b02-d5df-448d-aa00-0d0bd0b0e1a5"  # fixed: idempotent apply/restore
OS_REGISTRY = {  # name: (hive, key, value, recommended; None keeps the default)
    "hags": ("HKLM", r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 2),
    "game_mode": ("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1),
    "game_dvr": ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0),
    "mpo": ("HKLM", r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", None)}
OS_REG_WRITABLE = frozenset(OS_REGISTRY[k][:3] for k in ("game_mode", "game_dvr", "mpo"))
MPO_OFF, AUDIO_MAX_HZ, SHADER_CACHE_GIB = 5, 48000, 10
_GUID, _DENIED = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.compile(r"(?i)access is denied|error 5\b|elevat|administrator|拒絕存取|系統管理員")
MMDEV = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
PKEY_FORMAT, PKEY_NAME = "{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0", "{a45c254e-df1c-4efd-8020-67d146a850e0},2"
NV_QUERY = ["nvidia-smi", "--query-gpu=name,driver_version,pstate,power.limit,memory.total,memory.used", "--format=csv,noheader,nounits"]
def _run(cmd): return run_hidden(cmd, timeout=60, text=False)
def _hive(name):
    import winreg
    if name not in ("HKLM", "HKCU"): raise ValueError(f"unsupported registry hive {name!r}")
    return winreg.HKEY_LOCAL_MACHINE if name == "HKLM" else winreg.HKEY_CURRENT_USER
def _dword(v): return type(v) is int and 0 <= v <= 0xFFFFFFFF
def _reg_read(hive, key, name):
    import winreg
    try:
        with winreg.OpenKey(_hive(hive), key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as h:
            if name is None: return [winreg.EnumKey(h, i) for i in range(winreg.QueryInfoKey(h)[0])]
            v, t = winreg.QueryValueEx(h, name)
            return (b"" if v is None else v) if t == winreg.REG_BINARY else v if t in (winreg.REG_DWORD, winreg.REG_SZ) else {"regtype": t}
    except FileNotFoundError: return None
def _autohdr_writable(hive, key, name):
    return (hive == "HKCU" and key == AUTOHDR_KEY and isinstance(name, str) and len(name) <= 512
            and _AUTOHDR_EXE_RE.fullmatch(name) is not None
            and not any(seg in (".", "..") for seg in name.split("\\")))
def _sz_ok(v): return v is None or isinstance(v, str) and len(v) <= 512 and "\x00" not in v
def _merge_tokens(prev, new):
    keep = [t for t in (prev or "").split(";") if t.strip() and t.partition("=")[0].strip().casefold() not in map(str.casefold, new)]
    return ";".join([*keep, *(f"{k}={v}" for k, v in new.items()), ""])
def _autohdr_off_value(prev): return _merge_tokens(prev, {"AutoHDREnable": 0})
def _reg_write(hive, key, name, value):
    import winreg
    sz = _autohdr_writable(hive, key, name) and _sz_ok(value)  # any prior string: restore writes it back
    if not sz and ((hive, key, name) not in OS_REG_WRITABLE or not (value is None or _dword(value))): raise ValueError(f"refused registry write {hive}\\{key}\\{name}={value!r}")
    flags = winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    if value is not None:
        with winreg.CreateKeyEx(_hive(hive), key, 0, flags) as h: return winreg.SetValueEx(h, name, 0, winreg.REG_SZ if sz else winreg.REG_DWORD, value)
    try:
        with winreg.OpenKey(_hive(hive), key, 0, flags) as h: winreg.DeleteValue(h, name)
    except FileNotFoundError: pass
def _out(run, cmd):
    try: r = run(cmd)
    except (OSError, subprocess.SubprocessError) as exc: return None, str(exc)
    text = "".join(v.decode("mbcs" if os.name == "nt" else "utf-8", "replace") if isinstance(v, bytes) else (v or "") for v in (r.stdout, r.stderr))
    return r.returncode, text
def _num(rx, text): return int(m.group(1)) if (m := re.search(rx, text)) else None
def _mo2_drive(ctx): return os.path.splitdrive(str(getattr(ctx, "mo2", None) or ""))[0] or None
def _row(current, recommended, ok, **extra): return {"current": current, "recommended": recommended, "status": "UNKNOWN" if current is None else "OPTIMAL" if ok else "CHANGE", **extra}
def _dir_bytes(paths, cap=200_000):
    total, seen = 0, 0
    for root in paths:
        for cur, _dirs, files in os.walk(root):
            for f in files:
                total, seen = total + _try_size(os.path.join(cur, f)), seen + 1
                if seen >= cap: return total
    return total
def _try_size(path):
    try: return os.path.getsize(path)
    except OSError: return 0
def _shader_cache_dirs():
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return [p for p in (local / "NVIDIA" / "DXCache", local.parent / "LocalLow" / "NVIDIA" / "DXCache", local.parent / "LocalLow" / "NVIDIA" / "PerDriverVersion" / "DXCache") if p.is_dir()]
def _nvidia_row(run, cache_dirs):
    rc, text = _out(run, NV_QUERY)
    cells = [c.strip() for c in text.splitlines()[0].split(",")] if rc == 0 and text.strip() else []
    if len(cells) < 6: return {"status": "ABSENT", "detail": text.strip()[:200]}
    num = lambda s: float(s) if re.fullmatch(r"\d+(?:\.\d+)?", s) else None
    cache = _dir_bytes(cache_dirs)
    return {"status": "ADVISORY", "gpu": cells[0], "driver": cells[1], "pstate": cells[2], "power_limit_w": num(cells[3]), "vram_total_mib": num(cells[4]),
            "vram_used_mib": num(cells[5]), "shader_cache_bytes": cache, "advice": [f"NVIDIA app: Shader Cache Size {SHADER_CACHE_GIB} GB or Unlimited (2000+ mods, CS 2.0.6)",
            "Low Latency Mode Off: Community Shaders Reflex handles latency", "Power management: Prefer maximum performance for SkyrimSE.exe"]}
def _audio_row(reg):
    devices = []
    for sub in reg("HKLM", MMDEV, None) or ():
        if reg("HKLM", f"{MMDEV}\\{sub}", "DeviceState") != 1: continue
        blob = reg("HKLM", f"{MMDEV}\\{sub}\\Properties", PKEY_FORMAT)
        rate = int.from_bytes(blob[12:16], "little") if isinstance(blob, bytes) and len(blob) >= 16 else None  # VT_BLOB header, then WAVEFORMATEX
        devices.append({"name": reg("HKLM", f"{MMDEV}\\{sub}\\Properties", PKEY_NAME), "sample_rate_hz": rate})
    rates = [d["sample_rate_hz"] for d in devices if d["sample_rate_hz"]]
    return {"status": "UNKNOWN" if not rates else "OPTIMAL" if max(rates) <= AUDIO_MAX_HZ else "CHANGE", "current": f"{max(rates)} Hz" if rates else None, "recommended": f"<= {AUDIO_MAX_HZ} Hz", "devices": devices}
def audit_os_optimization(ctx=None, *, runner=None, reg_reader=None, cache_dirs=None, include_mpo=False):
    run, reg, checks = runner or _run, reg_reader or _reg_read, {}
    rc, text = _out(run, ["fsutil", "behavior", "query", "disablelastaccess"])
    cur = _num(r"DisableLastAccess\s*=\s*(\d)", text) if rc == 0 else None
    checks["ntfs_last_access"] = _row(cur, 1, cur in (1, 3), **({} if cur is not None else {"detail": text.strip()[:200]}))
    if (drive := _mo2_drive(ctx)):
        rc, text = _out(run, ["fsutil", "8dot3name", "query", drive])
        cur = _num(r"([01])\s*[（(]", (text.splitlines() or [""])[0]) if rc == 0 else None  # line 1: volume state, any UI language
        checks["ntfs_8dot3"] = _row(cur, 1, cur == 1, drive=drive, **({} if cur is not None else {"detail": ("NEEDS_ELEVATION: " if rc != 0 else "") + text.strip()[:160]}))
    rc, text = _out(run, ["powercfg", "/getactivescheme"])
    m = re.search(_GUID, text.lower()) if rc == 0 else None
    cur, schemes = m and m.group(), (_out(run, ["powercfg", "/list"])[1] or "").lower()
    checks["power_plan"] = {**_row(cur, ULTIMATE_PLAN, cur in (ULTIMATE_PLAN, MODOPS_ULTIMATE) or cur == HIGH_PLAN and ULTIMATE_PLAN not in schemes and MODOPS_ULTIMATE not in schemes), "ultimate_upgrade_available": cur not in (ULTIMATE_PLAN, MODOPS_ULTIMATE), "modops_scheme_present": MODOPS_ULTIMATE in schemes}
    if checks["power_plan"]["status"] == "CHANGE" and has_battery(): checks["power_plan"].update(status="ADVISORY", note="laptop: pick High or Ultimate Performance when plugged in")
    for name, (hive, key, value, rec) in OS_REGISTRY.items():
        rec = MPO_OFF if name == "mpo" and include_mpo else rec
        try: cur = reg(hive, key, value)
        except OSError as exc: cur = exc
        bad = cur is not None and not _dword(cur)  # never planned, so restore never retypes it
        checks[name] = {"current": None if bad else cur, "recommended": rec, "status": "UNKNOWN" if bad else "ADVISORY" if rec is None else "OPTIMAL" if cur == rec else "CHANGE", **({"detail": f"unreadable or not REG_DWORD: {cur}"[:200]} if bad else {})}
    checks["mpo"]["note"] = f"OverlayTestMode={MPO_OFF} disables MPO; opt-in (--include-mpo) only when HDR/VRR flicker appears"
    checks["hags"]["note"] = "needed by CS frame generation; turn on Settings > Display > Graphics > Hardware-accelerated GPU scheduling, then reboot"
    checks["nvidia"] = _nvidia_row(run, _shader_cache_dirs() if cache_dirs is None else cache_dirs)
    try: checks["audio"] = _audio_row(reg)
    except OSError as exc: checks["audio"] = {"status": "UNKNOWN", "current": None, "recommended": f"<= {AUDIO_MAX_HZ} Hz", "detail": str(exc)[:200]}
    if (exe := getattr(ctx, "game_exe", None) or (getattr(ctx, "game", None) and Path(ctx.game, "SkyrimSE.exe"))):
        checks["auto_hdr"] = _auto_hdr_row(ctx, exe, reg)
        if ((_saved_report(ctx).get("system") or {}).get("hardware_gpus") or 0) > 1:
            checks["gpu_preference"] = _row(cur := _num(r"(?i)(?:^|;)\s*GpuPreference=(\d+)", checks["auto_hdr"]["value"]) or 0, 2, cur == 2)
    summary = dict(Counter(c.get("status") for c in checks.values()))
    return {"schema": "modops.os-optimize.v1", "checks": checks, "summary": summary, "changes_os": False}
def _saved_report(ctx): return rep if isinstance(rep := read_json_or(Path(getattr(ctx, "profile_dir", None) or ".") / "modops-hardware-report.json", {}), dict) else {}
def _auto_hdr_row(ctx, exe, reg, *, display=None, read=None):
    try: values = {n.casefold(): v for n in (str(exe), AUTOHDR_GLOBAL) if isinstance(v := reg("HKCU", AUTOHDR_KEY, n), str)}
    except OSError: values = {}
    display = display or _saved_report(ctx).get("display")
    on = read(exe) if read else read_autohdr(exe, values=values)
    # shortcut: no hardware report assumes HDR + CS HDR (SDR + Auto HDR sees CHANGE); run hardware --probe
    if (cs_hdr := getattr(ctx, "cs_hdr", None)) is None:  # what tune() wrote to SettingsUser.json; unknown means CS HDR
        try: cs_hdr = read_json(__import__("modops_stability")._find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json"))["HDR Display"]["enableHDR"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError): cs_hdr = True
    pol = auto_hdr_policy(display if isinstance(display, dict) else {"hdr_active": True}, cs_hdr=bool(cs_hdr), autohdr=on)
    status = {"CONFLICT": "CHANGE", "AUTOHDR_UNVERIFIED": "UNKNOWN"}.get(pol["status"], "OPTIMAL")
    return {"current": on, "recommended": False, "status": status, "policy": pol["status"], "action": pol["action"], "exe": str(exe), "value": values.get(str(exe).casefold(), ""), "note": "Settings > Display > Graphics > SkyrimSE.exe > Auto HDR off"}
def _os_steps(audit, ctx, include_mpo, fix_autohdr=False, reg=None):
    c, steps = audit["checks"], []
    if (la := c.get("ntfs_last_access", {})).get("status") == "CHANGE":
        steps.append({"name": "ntfs_last_access", "kind": "cmd", "previous": la["current"], "apply": [["fsutil", "behavior", "set", "disablelastaccess", "1"]]})
    if (d := c.get("ntfs_8dot3", {})).get("status") == "CHANGE":
        steps.append({"name": "ntfs_8dot3", "kind": "cmd", "previous": d["current"], "drive": d["drive"], "apply": [["fsutil", "8dot3name", "set", d["drive"], "1"]]})
    if (pw := c["power_plan"]).get("status") == "CHANGE":
        made = not pw["modops_scheme_present"]
        steps.append({"name": "power_plan", "kind": "cmd", "previous": pw["current"], "made": made, "apply": [["powercfg", "/duplicatescheme", ULTIMATE_PLAN, MODOPS_ULTIMATE]] * made + [["powercfg", "/setactive", MODOPS_ULTIMATE]]})
    for name, want in (("game_mode", 1), ("game_dvr", 0), *((("mpo", MPO_OFF),) if include_mpo else ())):
        hive, key, value, _ = OS_REGISTRY[name]
        if c[name]["status"] != "UNKNOWN" and c[name]["current"] != want: steps.append({"name": name, "kind": "reg", "hive": hive, "key": key, "value": value, "set": want, "previous": c[name]["current"]})
    change = lambda n: c.get(n, {}).get("status") == "CHANGE"
    tokens = {"AutoHDREnable": 0} if fix_autohdr and change("auto_hdr") else {}
    if change("gpu_preference"): tokens["GpuPreference"] = 2
    if tokens and _autohdr_writable("HKCU", AUTOHDR_KEY, exe := c["auto_hdr"].get("exe")):  # non-string prior: never planned
        if _sz_ok(prev := (reg or _reg_read)("HKCU", AUTOHDR_KEY, exe)) and _sz_ok(new := _merge_tokens(prev, tokens)):
            steps.append({"name": "auto_hdr" if "AutoHDREnable" in tokens else "gpu_preference", "kind": "reg", "hive": "HKCU", "key": AUTOHDR_KEY, "value": exe, "set": new, "previous": prev})
    return steps
def _os_step(step, run, write, *, revert=False):
    try:
        if step["kind"] == "reg": write(step["hive"], step["key"], step["value"], step["previous" if revert else "set"])
        for cmd in step.get("revert" if revert else "apply", ()):
            if (rc := _out(run, cmd))[0] != 0: return {"status": "NEEDS_ELEVATION" if _DENIED.search(rc[1]) else "FAILED", "detail": rc[1].strip()[:200]}
    except PermissionError as exc: return {"status": "NEEDS_ELEVATION", "detail": str(exc)[:200]}
    except OSError as exc: return {"status": "FAILED", "detail": str(exc)[:200]}
    return {"status": "RESTORED" if revert else "APPLIED"}
def apply_os_optimization(ctx, *, dry_run=True, include_mpo=False, fix_autohdr=False, backup_dir=None, runner=None, reg_writer=None, reg_reader=None, cache_dirs=None):
    audit = audit_os_optimization(ctx, runner=runner, reg_reader=reg_reader, cache_dirs=cache_dirs, include_mpo=include_mpo)
    steps, run, write = _os_steps(audit, ctx, include_mpo, fix_autohdr, reg_reader), runner or _run, reg_writer or _reg_write
    if dry_run: return {"schema": "modops.os-optimize-apply.v1", "dry_run": True, "steps": steps, "audit": audit}
    write_json(path := _os_backup_path(ctx, backup_dir), snap := {"schema": "modops.os-optimize-backup.v1", "steps": steps})
    for step in steps: step["result"] = _os_step(step, run, write)
    write_json(path, snap)
    return {"schema": "modops.os-optimize-apply.v1", "dry_run": False, "backup": str(path), "steps": steps, "audit": audit}
def _os_backup_path(ctx, backup_dir): return Path(backup_dir or getattr(ctx, "profile_dir", None) or ".") / f"os-optimize-backup-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() // 1000 % 10**6:06d}-{os.getpid()}-{uuid.uuid4().hex[:8]}.json"
def disable_skyrim_autohdr(ctx, game_exe=None, *, reg_reader=None, reg_writer=None, backup_dir=None):  # per-app only; restore_os_optimization reverts it
    exe, reg = str(game_exe or getattr(ctx, "game_exe", None) or (Path(ctx.game) / "SkyrimSE.exe" if getattr(ctx, "game", None) else "")), reg_reader or _reg_read
    if not exe or not _autohdr_writable("HKCU", AUTOHDR_KEY, exe): return {"status": "SKIPPED"}
    try:
        if read_autohdr(exe, values={n.casefold(): v for n in (exe, AUTOHDR_GLOBAL) if isinstance(v := reg("HKCU", AUTOHDR_KEY, n), str)}) is not True: return {"status": "OPTIMAL"}
        if not (_sz_ok(prev := reg("HKCU", AUTOHDR_KEY, exe)) and _sz_ok(new := _autohdr_off_value(prev))): return {"status": "SKIPPED"}
    except OSError: return {"status": "SKIPPED"}
    write_json(path := _os_backup_path(ctx, backup_dir), snap := {"schema": "modops.os-optimize-backup.v1", "steps": [step := {"name": "auto_hdr", "kind": "reg", "hive": "HKCU", "key": AUTOHDR_KEY, "value": exe, "set": new, "previous": prev}]})
    step["result"] = _os_step(step, None, reg_writer or _reg_write)
    write_json(path, snap)
    return {**step["result"], "backup": str(path), "exe": exe}
def _revert_step(s, run):
    name, prev = s.get("name"), s.get("previous")
    if name == "ntfs_last_access" and type(prev) is int and prev in (0, 1, 2, 3): cmds = [["fsutil", "behavior", "set", "disablelastaccess", str(prev)]]
    elif name == "ntfs_8dot3" and type(prev) is int and prev in (0, 1) and isinstance(d := s.get("drive"), str) and re.fullmatch(r"[A-Za-z]:", d): cmds = [["fsutil", "8dot3name", "set", d, str(prev)]]
    elif name == "power_plan" and isinstance(prev, str) and re.fullmatch(_GUID, prev) and type(made := s.get("made")) is bool:
        active = (_out(run, ["powercfg", "/getactivescheme"])[1] or "").lower()  # an owner-chosen plan stays
        cmds = [["powercfg", "/setactive", prev]] * (MODOPS_ULTIMATE in active) + [["powercfg", "/delete", MODOPS_ULTIMATE]] * made
    elif name in ("game_mode", "game_dvr", "mpo") and (s.get("hive"), s.get("key"), s.get("value")) == OS_REGISTRY[name][:3] and (prev is None or _dword(prev)):
        return {"name": name, "kind": "reg", "hive": s["hive"], "key": s["key"], "value": s["value"], "previous": prev}
    elif name in ("auto_hdr", "gpu_preference") and _autohdr_writable(s.get("hive"), s.get("key"), s.get("value")) and _sz_ok(prev):
        return {"name": name, "kind": "reg", "hive": "HKCU", "key": AUTOHDR_KEY, "value": s["value"], "previous": prev}
    else: raise ValueError(f"invalid OS optimize backup step: {str(s)[:200]}")
    return {"name": name, "kind": "cmd", "revert": cmds}
def os_needs_elevation(audit, *, include_mpo=False):
    checks = audit.get("checks") or {}
    if checks.get("ntfs_last_access", {}).get("status") == "CHANGE": return True
    d83 = checks.get("ntfs_8dot3") or {}
    if d83.get("status") == "CHANGE" or str(d83.get("detail") or "").startswith("NEEDS_ELEVATION"): return True
    return bool(include_mpo and checks.get("mpo", {}).get("status") == "CHANGE")
def _revert_plan(backup_path, run):
    snap = read_json(backup_path)
    if not isinstance(snap, dict) or snap.get("schema") != "modops.os-optimize-backup.v1" or not isinstance(raw := snap.get("steps"), list) or not all(isinstance(s, dict) for s in raw): raise ValueError(f"not an OS optimize backup: {backup_path}")
    return [_revert_step(s, run) for s in reversed(raw)]
def restore_needs_elevation(backup_path):
    plan = _revert_plan(backup_path, lambda _cmd: SimpleNamespace(returncode=0, stdout=b"", stderr=b""))
    return any(s["name"] in ("ntfs_last_access", "ntfs_8dot3", "mpo") for s in plan)
def restore_os_optimization(backup_path, *, runner=None, reg_writer=None):
    run = runner or _run
    plan = _revert_plan(backup_path, run)
    steps = [{"name": s["name"], **_os_step(s, run, reg_writer or _reg_write, revert=True)} for s in plan]
    return {"schema": "modops.os-optimize-restore.v1", "backup": str(backup_path), "steps": steps}
