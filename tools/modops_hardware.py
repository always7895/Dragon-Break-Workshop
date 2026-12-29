from os.path import splitdrive as _ospath_splitdrive
import ctypes, datetime, hashlib, itertools, json, os, re, shutil, subprocess, sys, time, uuid
from collections import Counter
from ctypes import wintypes as w
from pathlib import Path
from types import SimpleNamespace
from modops_shared import (
    REPO_ROOT, _E_AO, _E_OSUB, _E_OVKTA, _E_OVTA, ap, ap_d, cf, cfo, env, g0, ga, gd, geq, gg, gmap, gne, gnum,
    gok, gs, gseq, gt, is_bool, is_dict, is_int, is_list, is_text, isd, j0, lge, lle, llt, load_consts, mk, mku,
    nall, nany, ndict, ng, nlist, nrx, nv, nx, pf, read_json, read_json_or, run_hidden, say, scf, sub2, text_of,
    try_or, veq, vge, vget, vi, vin, vit, vlt, vne, vnin, vok, vstrip, write_json,
)
from ctypes import byref as _byref, c_int as _cint, sizeof as _csz
from itertools import count as _icnt
from re import fullmatch as _rfull, search as _rsearch
from modops_win32 import (
    GUID, LUID, _com, _com_release as _release, api as _api, apis as _apis,
    enum_display_settings as _enum_disp, guid_from_str as _guid, struct_t as _st,
)
from ctypes import POINTER as _cptr, byref as _byr, c_void_p as _cvp
_HW = load_consts(globals(), "hardware")
VENDORS = {int(k): v for k, v in vit(_HW, "vendors")}
UPSCALE = {k: tuple(v) for k, v in vit(_HW, "upscale")}
TUNE_FG_MIN_HZ = FG_MIN_HZ  # one FG threshold: the upscaler plan and modops_stability.tune() agree
# VRR frame cap: FG caps output frames at half refresh with headroom; FG off keeps 3 fps under refresh (5 at 200 Hz and up).
def vrr_frame_cap(refresh, fg): return max(1, refresh // 2 - 3 if fg else refresh - (5 if refresh >= 200 else 3))
def cpu_isa():
    try:
        fn = _api("kernel32", "IsProcessorFeaturePresent", w.BOOL, w.DWORD)
        k32 = __import__("modops_win32").dll("kernel32")
        xstate = _api(k32, "GetEnabledXStateFeatures", ctypes.c_uint64)() if hasattr(k32, "GetEnabledXStateFeatures") else 0xE7
        return ("avx512") if ((xstate & 0xE0) == 0xE0 and fn(41)) else ("avx2" if (xstate & 0x4) == 0x4 and fn(40) else ("avx" if (xstate & 0x4) == 0x4 and fn(39) else "none"))
    except _E_AO: return "avx"
# Turing-era NVIDIA dies without RT cores (GTX 16xx and MX/T-series): TU117 and TU116 device-id blocks.
NON_RT_RANGES = _QT14
# Ultrawide 4K textures: 3440x1440 (4,953,600 px) and up, with the VRAM a 4K set needs.
SIZE_LADDER = tuple(tuple(r) for r in _HW["size_ladder"])
ASPECTS = tuple(tuple(r) for r in _HW["aspects"])
class HardwareError(RuntimeError): pass
ADAPTER_DESC3 = _st(
    "ADAPTER_DESC3",
    "desc:WC*128,vendor:U,device:U,subsys:U,rev:U,vram:Z,sysmem:Z,shared:Z,luid:LUID,flags:U,gfx_preempt:I,compute_preempt:I",
)
OUTPUT_DESC1 = _st(
    "OUTPUT_DESC1",
    "name:WC*32,rect:RECT,attached:B,rotation:I,monitor:HMON,bits:U,color_space:I,"
    "primaries:F32*8,min_lum:F32,max_lum:F32,max_full_frame_lum:F32",
)
PATH_INFO = _st(
    "PATH_INFO",
    "src_luid:LUID,src_id:U,src_mode:U,src_flags:U,tgt_luid:LUID,tgt_id:U,tgt_mode:U,"
    "tech:U,rotation:U,scaling:U,hz_num:U,hz_den:U,scan:U,available:B,tgt_flags:U,flags:U",
)
DEVICE_INFO = _st("DEVICE_INFO", "type:U,size:U,luid:LUID,id:U,payload:U8*64")
MEMORY_STATUS = _st("MEMORY_STATUS", "length:D,load:D,total_phys:U64,q0:U64,q1:U64,q2:U64,q3:U64,q4:U64,q5:U64")
def vram_gib(size): return round(size / GIB)  # DXGI reports 7.75 GiB on an 8 GB card
def vram_class_gib(size):
    gb = (size or 0) / GIB
    for floor, cls in ((30.0, 32), (23.0, 24), (19.0, 20), (15.0, 16), (11.3, 12), (9.3, 10), (7.3, 8), (5.3, 6), (3.5, 4)):
        if gb >= floor: return cls
    return round(gb)
def usable_tex_vram_gb(size):
    gb = (size or 0) / GIB
    return round(max(0.0, gb - max(0.75, min(2.0, 0.12 * gb))), 2) if gb > 0 else 0.0
def clamp_edid_luminance(peak_nits, sdr_white_nits=None):
    p = float(peak_nits) if is_int(peak_nits) or isinstance(peak_nits, float) else 0.0
    s = float(sdr_white_nits) if is_int(sdr_white_nits) or isinstance(sdr_white_nits, float) else 0.0
    return (800.0 if p <= 0 or p >= 1499 else round(p, 1)), (200.0 if s <= 0 or s >= 1499 else round(s, 1))
def memory_status():
    ms = MEMORY_STATUS(length=_csz(MEMORY_STATUS))
    return ms if _api("kernel32", "GlobalMemoryStatusEx", w.BOOL, _cptr(MEMORY_STATUS))(_byr(ms)) else None
def has_battery():  # BatteryFlag 128: none; 255 (unknown) counts
    try: return bool(_apis("kernel32", "GetSystemPowerStatus:B V")[0](s := (w.DWORD * 3)())) and s[0] >> 8 & 0xFF != 128
    except _E_AO: return False
def session_of(pid):
    try:
        return int(found.value) if _apis("kernel32", "ProcessIdToSessionId:B D P")[0](pid, _byr(found := w.DWORD())) else None
    except _E_AO: return
def screen_taken():  # a full-screen program, a full-screen game or a presentation
    try:
        return _apis("shell32", "SHQueryUserNotificationState:L PI")[0](_byr(state := _cint())) == 0 and state.value in _QT13
    except _E_AO: return False
def gamepad_used():
    try:
        pad, (xget,) = (ctypes.c_uint8 * 16)(), _apis("xinput1_4", "XInputGetState:D D V")
        def here(i): return not xget(i, pad)
        def held(): return any(pad[4:6]) or max(pad[6:8]) > 60 or any(abs(int.from_bytes(bytes(pad[k:k + 2]), "little", signed=True)) > 12000 for k in _QT12)
        pads = [i for i in range(4) if here(i)]  # an empty slot is slow to ask: once
        return any(here(i) and held() or time.sleep(0.1) for _ in range(10) for i in pads)
    except _E_AO: return False
def on_battery():
    try: return bool(_apis("kernel32", "GetSystemPowerStatus:B V")[0](s := (w.DWORD * 3)())) and s[0] & 0xFF == 0
    except _E_AO: return False
def dxgi_vrr_fallback(*, backend=None, reg_reader=None):
    if os.name != "nt" and backend is None: return
    try:
        b = backend or DxgiDisplayBackend()
        gpu = select_primary_gpu(list(b.enum_high_perf_adapters()))
        if vnin(gpu, "vendor", _QT11): return
        tearing = b.supports_tearing() if hasattr(b, "supports_tearing") else True
        if tearing is False: return False
        hz = int(gnum(probe_hdr_display(gpu["luid"], backend=b), "refresh_hz"))
        if hz >= 120 and tearing is True: return True
        reader = reg_reader or (ga(backend, "reg_read") if backend is not None else _reg_read)
        if hz > 60 and tearing is True and reader is not None:
            val = try_or(lambda: reader("HKCU", AUTOHDR_KEY, AUTOHDR_GLOBAL), "", Exception)
            if is_text(val) and _QR100.search(val):
                return True
        return
    except (AttributeError, OSError, TypeError, ValueError, HardwareError): return
def nvapi_vrr(*, backend=None):
    def call(fid, *args):
        fn = query(fid)
        return ctypes.CFUNCTYPE(_cint, *map(type, args))(fn)(*args) if fn else -1
    try:
        query = ctypes.CDLL("nvapi64.dll").nvapi_QueryInterface
        query.restype, query.argtypes = ctypes.c_void_p, [w.UINT]
        display, info = w.UINT(), (w.UINT * 6)(24 | 1 << 16)  # NV_GET_VRR_INFO_VER1
        # Initialize, DISP_GetGDIPrimaryDisplayId, Disp_GetVRRInfo
        if not (call(0x0150E828) or call(0x1E9D8A31, ctypes.pointer(display)) or call(0xDF8FDA57, display, ctypes.pointer(info))):
            return info[1] & 6 == 6
    except _E_OVTA: pass
    return dxgi_vrr_fallback(backend=backend)
class DxgiDisplayBackend:
    def _adapters(self):
        fac = _cvp()
        pp = _cptr(ctypes.c_void_p)
        if _api("dxgi", "CreateDXGIFactory2", ctypes.c_long, w.UINT, ctypes.POINTER(GUID), pp)(0, _byref(_guid(IID_FACTORY6)),
                _byref(fac)) < 0: raise HardwareError("DXGI_FACTORY6_UNAVAILABLE")
        enum = _com(fac, 29, w.UINT, _cint, _cptr(GUID), pp)
        try:
            for i in _icnt():
                ad = _cvp()
                if enum(fac, i, HIGH_PERFORMANCE, _byr(_guid(IID_ADAPTER4)), _byr(ad)) < 0: return
                try: yield i, ad
                finally: _release(ad)
        finally: _release(fac)
    def enum_high_perf_adapters(self):
        out = []
        for i, ad in self._adapters():
            d = ADAPTER_DESC3()
            umd = ctypes.c_longlong()
            if _com(ad, 18, _cptr(ADAPTER_DESC3))(ad, _byr(d)) < 0: continue
            out.append(mk('description vendor_id device_id vram_bytes flags luid driver_version order', d.desc, d.vendor, d.device, d.vram, d.flags,
                    [d.luid.high,
                            d.luid.low], (".".join(str(umd.value >> s & 0xFFFF) for s in _QT10) if (_com(ad, 9, _cptr(GUID),
                                    _cptr(ctypes.c_longlong))(ad, _byr(_guid(IID_DXGI_DEVICE)), _byr(umd)) >= 0) else None), i))
        return out
    def query_target_display(self, adapter_luid):
        outs = []
        for _, ad in self._adapters():
            desc = ADAPTER_DESC3()
            luid = (desc.luid.high, desc.luid.low) if (_com(ad, 18, _cptr(ADAPTER_DESC3))(ad, _byr(desc)) >= 0) else None
            for j in _icnt():
                o = _cvp()
                o6 = _cvp()
                if _com(ad, 7, w.UINT, _cptr(ctypes.c_void_p))(ad, j, _byr(o)) < 0: break
                try:
                    d = OUTPUT_DESC1()
                    if _com(o, 0, _cptr(GUID), _cptr(ctypes.c_void_p))(o, _byr(_guid(IID_OUTPUT6)), _byr(o6)) >= 0:
                        if _com(o6, 27, _cptr(OUTPUT_DESC1))(o6, _byr(d)) >= 0 and d.attached: ap(outs, luid, d)
                finally: _release(o6), _release(o)
        if not outs: return {}
        luid, d = pick_output(outs, None)  # the Windows primary, like tune()
        row = ccd_row(_ccd(), luid, d.name)
        pw, ph = row[2:4] if lge(row, 4) else _QT101
        adv_en, wide_enf = row[4:6] if lge(row, 6) else (None, None)
        hz = row[0]
        if not (pw and ph and hz):
            eds = _enum_disp(d.name) or {}
            pw, ph, hz = pw or g0(eds, "width"), ph or g0(eds, "height"), hz or g0(eds, "refresh_hz")
        res = mk('width height refresh_hz color_space max_luminance sdr_white_raw device',
            pw or (d.rect.right - d.rect.left), ph or (d.rect.bottom - d.rect.top), hz, d.color_space, round(d.max_lum, 1), row[1], d.name,
        )
        if adv_en is not None: res.update(advanced_color_enabled=bool(adv_en), wide_color_enforced=bool(wide_enf))
        return res
    def supports_tearing(self):
        fac = _cvp()
        pp = _cptr(ctypes.c_void_p)
        allow = w.BOOL()
        if _api("dxgi", "CreateDXGIFactory2", ctypes.c_long, w.UINT, _cptr(GUID), pp)(0, _byr(_guid(IID_FACTORY6)), _byr(fac)) < 0: return
        try: return bool(allow.value) if _com(fac, 28, w.UINT, ctypes.c_void_p, w.UINT)(fac, 0, _byr(allow), _csz(allow)) >= 0 else None
        finally: _release(fac)
    def system_memory_bytes(self): return getattr(memory_status(), "total_phys", 0)
    def _storage(self, path, prop):  # raw answer of IOCTL_STORAGE_QUERY_PROPERTY
        drive = _ospath_splitdrive(os.path.abspath(path))[0]
        create, ioctl, close_h = _apis(
            "kernel32", "CreateFileW:H S D D V D D H,DeviceIoControl:B H D V D V D P V,CloseHandle:B H",
        )
        handle = create("\\\\.\\" + drive, 0, 3, None, 3, 0, None) if drive else None
        if handle in (None, w.HANDLE(-1).value): return b""
        query = (w.DWORD * 3)(prop, 0, 0)
        out = ctypes.create_string_buffer(1024)
        n = w.DWORD()
        try: ok = ioctl(handle, 0x2D1400, query, 12, out, 1024, _byr(n), None)
        finally: close_h(handle)
        return out.raw[:n.value] if ok else b""
    def storage_is_hdd(self, path): return bool(raw[8]) if lge(raw := self._storage(path, 7), 9) else None  # StorageDeviceSeekPenaltyProperty
    def drives(self):
        rows = []
        fs = ctypes.create_unicode_buffer(32)
        volume, dtype = _apis("kernel32", "GetVolumeInformationW:B S V V V V V W D,GetDriveTypeW:U S")
        for root in (f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZAB"):
            if dtype(root) != 3 or not volume(root, None, None, None, None, None, fs, 32): continue
            if fs.value == "NTFS" and self._storage(root, 0)[28:29] != b"\x07":  # BusTypeUsb
                ap_d(rows, 'drive free_gib hdd', root[:2], shutil.disk_usage(root).free / GIB, self.storage_is_hdd(root))
        return rows
    def autohdr_enabled(self, game_exe=None): return read_autohdr(game_exe)
def read_autohdr(game_exe=None, *, values=None):
    if values is None:
        import winreg
        values = {}
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOHDR_KEY) as key:
                for i in _icnt():
                    name, value, _ = winreg.EnumValue(key, i)
                    values[name.casefold()] = str(value)
        except OSError: pass
    app_val = values.get(cfo(game_exe))
    glob_val = values.get(AUTOHDR_GLOBAL.casefold())
    m = _AUTOHDR_TOKEN_RE.search(app_val or "") or _AUTOHDR_TOKEN_RE.search(glob_val or "")
    return None if (app_val is None and glob_val is None) else bool(m and vi(m, 1) & 1)
def auto_hdr_policy(display, *, cs_hdr, autohdr):
    if ng(display, "hdr_active"): return {"status": "SDR_DESKTOP", "action": None}
    if autohdr is None: return {"status": "AUTOHDR_UNVERIFIED", "action": "DISABLE_AUTOHDR_FOR_SKYRIMSE" if cs_hdr else None}
    return ({"status": "CONFLICT", "action": "DISABLE_AUTOHDR_FOR_SKYRIMSE"}) if (cs_hdr and autohdr) else ({"status": "CS_HDR" if cs_hdr else "AUTOHDR" if autohdr else "HDR_PASSTHROUGH", "action": None})
def pick_output(outs, adapter_luid):
    return min([o for o in outs if adapter_luid is not None and veq(o, 0, tuple(adapter_luid))] or outs,
            key=lambda o: (o[1].rect.left, o[1].rect.top) != _QT101)
def ccd_row(ccd, luid, name):
    return ccd[(tuple(luid), name)] if luid is not None and (tuple(luid), name) in ccd else next((row for (_, n), row in ccd.items() if n == name), _QT9)
def _ccd(*, sizes=None, query=None, info=None):
    pu = _cptr(w.UINT)
    sizes = sizes or _api("user32", "GetDisplayConfigBufferSizes", ctypes.c_long, w.UINT, pu, pu)
    query = query or _api("user32", "QueryDisplayConfig", ctypes.c_long, w.UINT, pu, _cptr(PATH_INFO), pu, ctypes.c_void_p, ctypes.c_void_p)
    for _ in range(CCD_ATTEMPTS):
        np = w.UINT()
        nm = w.UINT()
        if sizes(2, _byr(np), _byr(nm)): return {}
        paths = (PATH_INFO * np.value)()
        modes = (ctypes.c_ubyte * (64 * nm.value))()
        rc = query(2, _byr(np), paths, _byr(nm), modes, None)
        if rc != ERROR_INSUFFICIENT_BUFFER: break
    if rc: return {}
    live_info = info is None
    info = info or _api("user32", "DisplayConfigGetDeviceInfo", ctypes.c_long, _cptr(DEVICE_INFO))
    buf = bytes(modes)
    out = {}
    for p in paths[: np.value]:
        src = DEVICE_INFO(type=1, size=84, luid=p.src_luid, id=p.src_id)
        sdr = DEVICE_INFO(type=11, size=24, luid=p.tgt_luid, id=p.tgt_id)
        adv2 = DEVICE_INFO(type=15, size=36, luid=p.tgt_luid, id=p.tgt_id)
        adv = DEVICE_INFO(type=9, size=32, luid=p.tgt_luid, id=p.tgt_id)
        if info(_byr(src)) == 0:
            white = int.from_bytes(bytes(sdr.payload[:4]), "little") if info(_byr(sdr)) == 0 else 0
            adv_en = None
            wide_enf = None
            if live_info and os.name == "nt" and info(_byr(adv2)) == 0:
                mode = int.from_bytes(bytes(adv2.payload[4:8]), "little")
                adv_en = mode in (1, 2)
                wide_enf = mode == 1
            elif info(_byr(adv)) == 0:
                flags = int.from_bytes(bytes(adv.payload[:4]), "little")
                adv_en = bool(flags & 2)
                wide_enf = bool(flags & 4)
            off = 64 * p.src_mode
            src_mode = p.src_mode < nm.value and int.from_bytes(buf[off : off + 4], "little") == 1
            pw = int.from_bytes(buf[off + 16 : off + 20], "little") if src_mode else 0
            ph = int.from_bytes(buf[off + 20 : off + 24], "little") if src_mode else 0
            key = ((p.src_luid.high, p.src_luid.low), bytes(src.payload).decode("utf-16-le").split("\0")[0])
            out[key] = (round(p.hz_num / p.hz_den) if p.hz_den else 0, white, pw, ph, adv_en, wide_enf)
    return out
def probe_dxgi_adapters(*, backend=None): return list((backend or DxgiDisplayBackend()).enum_high_perf_adapters())
def pdh_dedicated_vram_bytes(luid=None):
    return __import__("modops_win32").pdh_gpu_vram_used_bytes(luid)
def query_dxgi_vram_usage(*, backend=None):
    if os.name != "nt" and backend is None: return
    best = None
    try:
        for _, ad in (backend or DxgiDisplayBackend())._adapters():
            d, info = ADAPTER_DESC3(), (ctypes.c_uint64 * 4)()  # Budget, CurrentUsage, 2 reservation fields
            if _com(ad, 18, _cptr(ADAPTER_DESC3))(ad, _byr(d)) < 0 or d.vendor == SOFTWARE_VENDOR or d.flags & FLAG3_SOFTWARE: continue
            key = (d.vram, d.vendor, d.device, (d.luid.high, d.luid.low))
            if _com(ad, 14, w.UINT, _cint, _cptr(ctypes.c_uint64 * 4))(ad, 0, 0, _byr(info)) >= 0 and (best is None or key > best[0]):
                used = pdh_dedicated_vram_bytes([d.luid.high, d.luid.low]) if backend is None else None
                best = (key, (max(0, d.vram - used) if used is not None else max(0, info[0] - info[1])), max(d.vram, info[0]))
    except (OSError, ValueError, HardwareError): return
    return best and best[1:]
def has_rt_cores(a):
    if gok(a, "rt_tier"): return vge(a, "rt_tier", D3D12_RAYTRACING_TIER_1_0)
    dev = a["device_id"]
    return dev >= RTX_MIN_DEVICE and nany((lo <= dev <= hi for lo, hi in NON_RT_RANGES)) and nrx(_QR102, gs(a, "description"))
def select_primary_gpu(adapters, *, proxy_report=None):
    hw = [a for a in adapters if vne(a, "vendor_id", SOFTWARE_VENDOR) and not g0(a, "flags") & FLAG3_SOFTWARE]
    if not hw: raise HardwareError("DXGI_NO_HARDWARE_ADAPTER")
    a = max(hw, key=lambda a: (a["vram_bytes"], a["vendor_id"], a["device_id"], tuple(gseq(a, "luid"))))
    vendor = VENDORS.get(a["vendor_id"], "generic")
    rtx = vendor == "nvidia" and has_rt_cores(a)
    family = vendor if rtx or vendor == "amd" or vendor == "intel" and vram_gib(a["vram_bytes"]) >= INTEL_FG_MIN_GIB else "generic"
    conflict = bool(proxy_report and geq(proxy_report, "status", "FAIL"))
    method, fg = UPSCALE[family]
    if family == "nvidia" and vlt(a, "device_id", ADA_MIN_DEVICE): fg = "fsr_fg"
    return mku(a, 'vendor upscale_method fg_family fg_supported proxy_conflict', vendor, method, fg, fg != "none" and not conflict, conflict)
def classify_aspect_ratio(width, height):
    r = width / height if width and height else 0.0
    low, name, fov_world, fov_1st, safe = next((a for a in ASPECTS if r >= a[0]), _QT8)
    return mk('aspect ratio fov_world fov_1st safe_zone_x ultrawide_patches', name, round(r, 4), fov_world, fov_1st, safe, low >= 2.05)
def probe_hdr_display(adapter_luid=None, *, backend=None):
    raw = (backend or DxgiDisplayBackend()).query_target_display(adapter_luid) or {}
    width = g0(raw, "width")
    height = g0(raw, "height")
    adv_en = raw.get("advanced_color_enabled")
    wide_enf = bool(raw.get("wide_color_enforced"))
    hdr = bool(adv_en and not wide_enf) if adv_en is not None else bool(geq(raw, "color_space", HDR10_COLOR_SPACE) and not wide_enf)
    white = gnum(raw, "sdr_white_raw")
    return {"width": width, "height": height, "refresh_hz": int(gnum(raw, "refresh_hz")), **classify_aspect_ratio(width, height),
            "hdr_supported": hdr or (gnum(raw, "max_luminance")) >= 400, "hdr_active": hdr, "hdr10_active": hdr,
            "advanced_color_enabled": adv_en, "wide_color_enforced": wide_enf,
            "sdr_white_nits": round(white / 1000.0 * 80.0, 1) if white else (203.0 if hdr else 80.0),
            "peak_nits": (raw.get("max_luminance") or 1000.0) if hdr else 80.0}
def gpu_arch(a):
    desc = gs(a, "description")
    dev = g0(a, "device_id")
    vendor = a.get("vendor") or VENDORS.get(a.get("vendor_id"), "generic")
    if vendor == "nvidia":
        if dev >= 0x2B00 or _rsearch(r"(?i)\bRTX\s*50[5-9]\d\b|\bBlackwell\b", desc): return "blackwell", 5
        if (dev >= ADA_MIN_DEVICE and has_rt_cores(a)) or _rsearch(r"(?i)\bRTX\s*40[5-9]\d\b|\bAda\b", desc): return "ada", 4
        return ("ampere", 3) if ((0x2200 <= dev < ADA_MIN_DEVICE and has_rt_cores(a)) or _rsearch(r"(?i)\bRTX\s*(?:30[5-9]\d|A\d{4})\b|\bAmpere\b", desc)) else (("turing", 2) if ((dev and has_rt_cores(a)) or _rsearch(r"(?i)\bRTX\s*20[5-8]\d\b|\bQuadro\s+RTX\b|\bTuring\b", desc)) else ("gtx", 1))
    if vendor == "amd":
        return ("rdna4", 4) if (_rsearch(r"(?i)\bRX\s*90\d0\b", desc)) else (("rdna3", 3) if (_rsearch(r"(?i)\bRX\s*7\d{3}\b", desc)) else (("rdna2", 2) if _rsearch(r"(?i)\bRX\s*6\d{3}\b", desc) else ("rdna1", 1)))
    return (("arc", 3) if (_rsearch(r"(?i)\bArc\b", desc) or vram_class_gib(g0(a, "vram_bytes")) >= INTEL_FG_MIN_GIB) else ("igpu", 1)) if (vendor == "intel") else ("generic", 0)
def hardware_policy(report, *, free_gib=None, scale_cfg=None):
    rep = report if is_dict(report) else {}
    gpu = select_primary_gpu(rep["adapters"]) if is_list(rep.get("adapters")) else gmap(rep, "gpu") or rep
    disp = gmap(rep, "display") or rep
    sys_info = gmap(rep, "system")
    vram_b = int(gnum(gpu, "vram_bytes"))
    vram_gb = vram_class_gib(vram_b) if vram_b > 0 else 0
    usable_gb = usable_tex_vram_gb(vram_b)
    ram_b = int(gnum(sys_info, "ram_bytes"))
    ram_gb = (ram_b / GIB) if ram_b > 0 else float(gnum(rep, "ram_gib"))
    hdd = sys_info.get("storage_hdd")
    vendor = gpu.get("vendor") or VENDORS.get(gpu.get("vendor_id"), "generic")
    arch, arch_rank = gpu_arch({**gpu, "vendor": vendor})
    proxy_bad = bool(gpu.get("proxy_conflict"))
    w = int(gnum(disp, "width"))
    h = int(gnum(disp, "height"))
    hz = int(gnum(disp, "refresh_hz"))
    aspect = classify_aspect_ratio(w, h)
    adv_en = disp.get("advanced_color_enabled")
    wide_enf = bool(disp.get("wide_color_enforced"))
    hdr10 = bool(adv_en and not wide_enf) if adv_en is not None else bool(
        (disp["hdr10_active"] if "hdr10_active" in disp else disp.get("hdr_active")) and not wide_enf
    )
    peak_nits, sdr_nits = clamp_edid_luminance(disp.get("peak_nits"), disp.get("sdr_white_nits")) if hdr10 else (80.0, 80.0)
    trp_ok = bool(vendor == "nvidia" and arch_rank >= 4 and vram_gb >= 12 and not proxy_bad)
    if vendor == "nvidia" and arch_rank >= 4: up_id, up_name, fg_fam = 3, "dlss", "dlss_g"
    elif vendor == "nvidia" and arch_rank >= 2: up_id, up_name, fg_fam = 3, "dlss", "fsr_fg"
    elif vendor in ("nvidia", "amd"): up_id, up_name, fg_fam = 2, "fsr", ("fsr_fg" if vram_gb >= 6 else "none")
    elif vendor == "intel" and arch == "arc" and vram_gb >= 6: up_id, up_name, fg_fam = 1, "xess", "fsr_fg"
    elif vendor == "intel": up_id, up_name, fg_fam = 2, "fsr", "none"
    else: up_id, up_name, fg_fam = 0, "none", "none"
    fg_on = bool(hz >= FG_MIN_HZ and fg_fam != "none" and not proxy_bad and vram_gb >= 6)
    vrr = bool(disp["vrr"]) if "vrr" in disp and vok(disp, "vrr") else bool(hz >= 120 and disp.get("tearing", True))
    cap = vrr_frame_cap(hz, fg_on) if hz > 1 and vrr else (hz // 2 if hz > 1 and fg_on else (hz if hz > 1 else None))
    uw_4k = bool(w * h >= UW_4K_PIXELS and vram_gb >= UW_4K_VRAM_GIB)
    r64 = ram_gb == 0 or ram_gb >= 64 * 0.85
    r32 = ram_gb == 0 or ram_gb >= 32 * 0.85
    if vram_gb >= 20 and r64 and (h >= 2160 or uw_4k or h == 0):
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = (
            "4K", "full", ("reference" if vram_gb >= 28 else "ultra"), "Ultra", 2, 50, True, (5000 if vram_gb >= 28 else 4500), 1500
        )
    elif vram_gb >= 16 and r32:
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = (
            ("4K" if vram_gb >= 20 and (h >= 2160 or uw_4k) else "2K"), "full", "ultra", "High", 1, 50, True,
            (4500 if vram_gb >= 20 else 4000), 1500,
        )
    elif vram_gb >= 10:
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = (
            "2K", "selective", ("ultra-gi" if h <= 1440 else "high"), ("High" if r32 else "Medium"), 1, (50 if r32 else 25), r32, 3000, 1500
        )
    elif vram_gb >= 8:
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = ("2K" if 0 < h <= 1080 else "1K"), "lite", "high", "Medium", 1, 25, False, 2000, 1000
    elif vram_gb >= 6:
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = "1K", "off", "medium", "Medium", 1, 25, False, 1500, 1000
    else:
        tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = "1K", "off", "low", "Medium", 0, 0, False, 1000, 0
    if 0 < ram_gb <= 16: mcap, pg_hi, dyn = min(mcap, 2000), False, "Medium"
    if hdd is True: mcap = min(mcap, 2500)
    if free_gib is not None and free_gib < 150: dsz = 0
    return {
        **mk('schema vendor arch arch_rank vram_gb usable_tex_vram_gb ram_gb upscale_method upscale_name fg_family '
             'fg_enabled trp_eligible trp_enabled trp_suppressed trp_neural_rendering cs_upscaler_enabled '
             'upscaler_owner texture_tier pbr_tier cs_preset dyndolod_preset grass_lod_mode grass_lod_density '
             'pg_high_mem mod_cap default_size needs_low_vram_pass hdr10_active wide_color_enforced peak_nits '
             'sdr_white_nits vrr_active frame_cap refresh_hz width height',
             "modops.hardware-policy.v1", vendor, arch, arch_rank, vram_gb, usable_gb, round(ram_gb, 1),
             up_id, up_name, fg_fam, fg_on, trp_ok, trp_ok, not trp_ok, bool(trp_ok and hz >= 120),
             bool(not trp_ok and up_id > 0), "trp" if trp_ok else ("cs" if up_id > 0 else "none"),
             tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz, bool(tex == "1K" and vram_gb <= LOW_VRAM_GIB),
             hdr10, wide_enf, peak_nits, sdr_nits, vrr, cap, hz, w, h),
        **aspect,
    }
def entry_hardware_eligible(entry, policy):
    req = gmap(entry, "hardware_requires") or gmap(entry, "requires_hardware")
    if not req or not is_dict(policy): return True
    if req.get("trp_eligible") and ng(policy, "trp_eligible"): return False
    if req.get("ultrawide_patches") and ng(policy, "ultrawide_patches"): return False
    return (False) if (req.get("hdr10_active") and ng(policy, "hdr10_active")) else ((False) if ((vmin := req.get("vram_min_gib")) is not None and gnum(policy, "vram_gb") < vmin) else (True))
def recommend_tiers(gpu_info, display_info, ram_bytes, *, scale_cfg, storage_hdd=None):
    tiers = scale_cfg["texture_tiers"]
    vram = vram_gib(gpu_info["vram_bytes"])
    height = gnum(display_info, "height")
    pixels = (gnum(display_info, "width")) * (gnum(display_info, "height"))
    def tall(t): return height >= g0(tiers[t], "min_display_height") or t == "4K" and pixels >= UW_4K_PIXELS and vram >= UW_4K_VRAM_GIB
    def fits(t): return vram >= sub2(tiers, t, "min_vram_gib") and tall(t)
    texture = "4K" if fits("4K") else "2K" if fits("2K") else "1K"
    caps = [r for r, hit in (("RAM_16GIB_OR_LESS", ram_bytes <= 16 * GIB), ("HDD_STORAGE", storage_hdd is True), ("VRAM_BELOW_8GIB", vram < LOW_VRAM_GIB), ("VRAM_BELOW_6GIB", vram < 6)) if hit]
    return mk('texture_tier needs_low_vram_pass recommended_max_tier tier_caps',
        texture, texture == "1K" and vram <= scale_cfg.get("low_vram_gib", LOW_VRAM_GIB), min((TIER_CAPS[r] for r in caps), default=None), caps,
    )
def graphics_preset(vram, display):  # a start value until C1 has measured; beyond 4K the pixels eat the graphics memory
    fit = vram * min(1, 3840 * 2160 / max(1, (gnum(display, "width")) * (gnum(display, "height"))))
    steps = _QT7
    return next(name for name, need in steps if fit >= need)
def pc_facts(*, backend=None):
    b = backend or DxgiDisplayBackend()
    try: gpu = select_primary_gpu(probe_dxgi_adapters(backend=b))
    except HardwareError: gpu = None
    native = _reg_read("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "PROCESSOR_ARCHITECTURE")  # an emulated x64 process sees AMD64
    return mk('ram_gib gpu cpu_isa display drives build arm64 on_battery audio',
        b.system_memory_bytes() / GIB, gpu, cpu_isa(), probe_hdr_display(gpu["luid"], backend=b) if gpu else {}, b.drives(),
        sys.getwindowsversion().build, native == "ARM64", on_battery(),
        try_or(lambda: __import__("modops_audio").probe_default_audio_format()["code"], "UNKNOWN", Exception),
    )
def best_drive(drives, need=sub2(SIZE_LADDER, 0, 3)): return max(drives, key=lambda d: (vge(d, "free_gib", need), d["hdd"] is not True, d["free_gib"]),
        default=None)
def plan_pc(pc, *, scale_cfg, free_gib=None):
    if pc.get("arm64"): return {"refuse": say("pc", "arm")}
    if (build := pc["build"]) < MIN_WINDOWS_BUILD: return {"refuse": say("pc", "windows", build)}
    if not (gpu := pc.get("gpu")): return {"refuse": say("pc", "vram", sub2(SIZE_LADDER, -1, 2))}
    ram = pc["ram_gib"]
    vram = vram_gib(gpu["vram_bytes"])
    # 0.85: firmware and integrated graphics keep a share of the RAM
    size = nx((n for n, r, v, d in SIZE_LADDER if ram >= r * 0.85 and vram >= v and (free_gib is None or free_gib >= d)))
    if size is None:
        _, least_r, least_v, disk = SIZE_LADDER[-1]
        return ({"refuse": say("pc", "ram_short", f"{ram:.0f}", least_r)}) if (ram < least_r * 0.85) else (({"refuse": say("pc", "vram", least_v)}) if (vram < least_v) else ({"refuse": say("pc", "disk_short", f"{(free_gib or 0):.0f}", disk)}))
    rec = recommend_tiers(pc["gpu"], pc["display"], ram * GIB, scale_cfg=scale_cfg)
    _, r, v, d = SIZE_LADDER[max(0, next(i for i, row in enumerate(SIZE_LADDER) if veq(row, 0, size)) - 1)]  # the next larger list: what this PC lacks for it
    lacks = [text for text, short in (
        (say("pc", "ram", r), ram < r * 0.85),
        (say("pc", "vram", v), vram < v),
        (say("pc", "disk", d), free_gib is not None and free_gib < d)) if short]
    name = say("pc", "list", size) if size else say("pc", "basic")
    text = say("pc", "plan", f"{ram:.0f}", say("pc", "vram", vram) if vram else say("pc", "no_card"), name, rec["texture_tier"])
    if lacks: text += say("pc", "larger", say("pc", "and").join(lacks))
    if pc["on_battery"]: text += say("pc", "battery")
    if geq(pc, "audio", "AUDIO_SAMPLE_RATE_ABOVE_48KHZ"): text += say("pc", "audio")  # XAudio2 dies at the start
    return mk('refuse size disk_gib texture_tier preset text',
        None, size, next(row[3] for row in SIZE_LADDER if veq(row, 0, size)), rec["texture_tier"], graphics_preset(vram, pc["display"]),
        text + say("pc", "end"),
    )
def driver_age(version, *, today=None):
    key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        subs = ('{}\\{:04d}'.format(key, i) for i in range(16))
        found = next(d for sub in subs if _reg_read("HKLM", sub, "DriverVersion") == version and (d := _reg_read("HKLM", sub, "DriverDate")))
    except (ImportError, OSError, StopIteration): return {}
    month, day, year = map(int, found.split("-"))
    return {"date": '{}-{:02d}-{:02d}'.format(year, month, day), "old": ((today or datetime.date.today()) - datetime.date(year, month, day)).days > 365}
def build_hardware_report(ctx, *, backend=None, write=True):
    backend = backend or DxgiDisplayBackend()
    gpu = select_primary_gpu(adapters := probe_dxgi_adapters(backend=backend), proxy_report=ga(ctx, "proxy_report"))
    display = probe_hdr_display(gpu["luid"], backend=backend)
    disk = ga(ctx, "mo2") or ga(ctx, "profile_dir") or ctx.game  # mods live on the MO2 drive, not the game's
    ram = backend.system_memory_bytes()
    free = shutil.disk_usage(disk).free
    hdd = backend.storage_is_hdd(disk) if hasattr(backend, "storage_is_hdd") else None
    exe = ga(ctx, "game_exe") or (ga(ctx, "game") and Path(ctx.game, "SkyrimSE.exe"))
    hdr_row = _auto_hdr_row(ctx, exe, lambda *_: None, display=display, read=getattr(backend, "autohdr_enabled", lambda _: None))
    keep = _QT6
    gpu = {k: gpu.get(k) for k in keep}
    report = mk('schema fingerprint gpu display system recommendations auto_hdr',
        HARDWARE_SCHEMA, hashlib.sha256(json.dumps([gpu, display], sort_keys=True).encode()).hexdigest(), gpu, display,
        mk('ram_bytes nvme_free_bytes storage_hdd hardware_gpus', ram, free, hdd, sum(vin(a, "vendor_id", VENDORS) for a in adapters)),
        {**recommend_tiers(gpu, display, ram, scale_cfg=read_json(ctx.catalogue)["scale"], storage_hdd=hdd),
                                  "graphics_preset": graphics_preset(vram_gib(gpu["vram_bytes"] or 0), display)},
        {"status": hdr_row["policy"], "action": hdr_row["action"]},
    )
    pages = gmap(read_json_or(REPO_ROOT / 'config/bootstrap-lock.json', {}), "driver_pages")
    report["driver"] = {"version": gpu["driver_version"], "url": pages.get(gpu["vendor"]), **driver_age(gpu["driver_version"])}
    if write: write_json(pf(ctx, "modops-hardware-report.json"), report)  # atomic, makes the profile dir
    return report
OS_REGISTRY = {k: tuple(v) for k, v in _HW["os_registry"].items()}
OS_REG_WRITABLE = frozenset(OS_REGISTRY[k][:3] for k in _QT2)
def _run(cmd): return run_hidden(cmd, timeout=60, text=False)
def _hive(name):
    import winreg
    if name not in _QT5: raise ValueError(f"unsupported registry hive {name!r}")
    return winreg.HKEY_LOCAL_MACHINE if name == "HKLM" else winreg.HKEY_CURRENT_USER
def _dword(v): return is_int(v) and 0 <= v <= 0xFFFFFFFF
def _reg_read(hive, key, name):
    import winreg
    try:
        with winreg.OpenKey(_hive(hive), key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as h:
            if name is None: return [winreg.EnumKey(h, i) for i in range(winreg.QueryInfoKey(h)[0])]
            v, t = winreg.QueryValueEx(h, name)
            return (b"" if v is None else v) if t == winreg.REG_BINARY else v if t in (winreg.REG_DWORD, winreg.REG_SZ) else {"regtype": t}
    except FileNotFoundError: return
def _autohdr_writable(hive, key, name):
    return (hive == "HKCU" and key == AUTOHDR_KEY and is_text(name) and lle(name, 512)
            and _AUTOHDR_EXE_RE.fullmatch(name) is not None
            and nany((seg in _QT4 for seg in name.split("\\"))))
def _sz_ok(v): return v is None or is_text(v) and lle(v, 512) and "\x00" not in v
def _merge_tokens(prev, new):
    keep = [t for t in (prev or "").split(";") if t.strip() and scf(t.partition("=")[0]) not in map(str.casefold, new)]
    return ";".join([*keep, *(f"{k}={v}" for k, v in new.items()), ""])
def _autohdr_off_value(prev): return _merge_tokens(prev, {"AutoHDREnable": 2096})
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
    except _E_OSUB as exc: return None, str(exc)
    return r.returncode, j0((v.decode("mbcs" if os.name == "nt" else "utf-8", "replace") if isinstance(v, bytes) else (v or "") for v in (r.stdout, r.stderr)))
def _num(rx, text): return vi(m, 1) if (m := _rsearch(rx, text)) else None
def _mo2_drive(ctx): return _ospath_splitdrive(text_of(ga(ctx, "mo2")))[0] or None
def _row(current, recommended, ok, **extra): return {"current": current, "recommended": recommended, "status": "UNKNOWN" if current is None else "OPTIMAL" if ok else "CHANGE", **extra}
def _dir_bytes(paths, cap=200_000):
    total = 0
    seen = 0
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
    local = Path(env("LOCALAPPDATA") or Path.home() / 'AppData/Local')
    return [p for p in (local / 'NVIDIA/DXCache', local.parent / 'LocalLow/NVIDIA/DXCache',
        local.parent / 'LocalLow/NVIDIA/PerDriverVersion/DXCache') if isd(p)]
def _nvidia_row(run, cache_dirs):
    rc, text = _out(run, NV_QUERY)
    cells = [c.strip() for c in text.splitlines()[0].split(",")] if rc == 0 and text.strip() else []
    if llt(cells, 6): return {"status": "ABSENT", "detail": text.strip()[:200]}
    def num(s): return float(s) if _QR103.fullmatch(s) else None
    cache = _dir_bytes(cache_dirs)
    return mk('status gpu driver pstate power_limit_w vram_total_mib vram_used_mib shader_cache_bytes advice',
        "ADVISORY", cells[0], cells[1], cells[2], num(cells[3]), num(cells[4]), num(cells[5]), cache,
        [f"NVIDIA app: Shader Cache Size {SHADER_CACHE_GIB} GB or Unlimited (2000+ mods, CS 2.0.6)",
            "Low Latency Mode Off: Community Shaders Reflex handles latency", "Power management: Prefer maximum performance for SkyrimSE.exe"],
    )
def _audio_row(reg):
    devices = []
    for sub in reg("HKLM", MMDEV, None) or ():
        if reg("HKLM", f"{MMDEV}\\{sub}", "DeviceState") != 1: continue
        blob = reg("HKLM", '{}\\{}\\Properties'.format(MMDEV, sub), PKEY_FORMAT)
        rate = int.from_bytes(blob[12:16], "little") if isinstance(blob, bytes) and lge(blob, 16) else None  # VT_BLOB header, then WAVEFORMATEX
        devices.append({"name": reg("HKLM", '{}\\{}\\Properties'.format(MMDEV, sub), PKEY_NAME), "sample_rate_hz": rate})
    rates = [d["sample_rate_hz"] for d in devices if d["sample_rate_hz"]]
    return mk('status current recommended devices', "UNKNOWN" if not rates else "OPTIMAL" if max(rates) <= AUDIO_MAX_HZ else "CHANGE",
            f"{max(rates)} Hz" if rates else None, f"<= {AUDIO_MAX_HZ} Hz", devices)
def audit_os_optimization(ctx=None, *, runner=None, reg_reader=None, cache_dirs=None, include_mpo=False):
    run = runner or _run
    reg = reg_reader or _reg_read
    checks = {}
    rc, text = _out(run, ["fsutil", "behavior", "query", "disablelastaccess"])
    cur = _num(r"DisableLastAccess\s*=\s*(\d)", text) if rc == 0 else None
    checks["ntfs_last_access"] = _row(cur, 1, cur in _QT104, **({} if cur is not None else {"detail": text.strip()[:200]}))
    if (drive := _mo2_drive(ctx)):
        rc, text = _out(run, ["fsutil", "8dot3name", "query", drive])
        cur = _num(r"([01])\s*[（(]", (text.splitlines() or [""])[0]) if rc == 0 else None  # line 1: volume state, any UI language
        checks["ntfs_8dot3"] = _row(cur, 1, cur == 1, drive=drive, **({} if cur is not None else {"detail": ("NEEDS_ELEVATION: " if rc != 0 else "") + text.strip()[:160]}))
    rc, text = _out(run, ["powercfg", "/getactivescheme"])
    m = _rsearch(_GUID, text.lower()) if rc == 0 else None
    cur = m and m.group()
    schemes = (_out(run, ["powercfg", "/list"])[1] or "").lower()
    checks["power_plan"] = {**_row(cur, ULTIMATE_PLAN, cur in (ULTIMATE_PLAN, MODOPS_ULTIMATE) or cur == HIGH_PLAN and ULTIMATE_PLAN not in schemes and MODOPS_ULTIMATE not in schemes), "ultimate_upgrade_available": cur not in (ULTIMATE_PLAN, MODOPS_ULTIMATE), "modops_scheme_present": MODOPS_ULTIMATE in schemes}
    if veq(checks["power_plan"], "status", "CHANGE") and has_battery(): checks["power_plan"].update(status="ADVISORY",
            note="laptop: pick High or Ultimate Performance when plugged in")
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
    except OSError as exc: checks["audio"] = mk('status current recommended detail', "UNKNOWN", None, f"<= {AUDIO_MAX_HZ} Hz", str(exc)[:200])
    if (exe := ga(ctx, "game_exe") or (ga(ctx, "game") and Path(ctx.game, "SkyrimSE.exe"))):
        checks["auto_hdr"] = _auto_hdr_row(ctx, exe, reg)
        if (gnum(gmap(_saved_report(ctx), "system"), "hardware_gpus")) > 1:
            checks["gpu_preference"] = _row(cur := _num(r"(?i)(?:^|;)\s*GpuPreference=(\d+)", sub2(checks, "auto_hdr", "value")) or 0, 2, cur == 2)
    return mk('schema checks summary changes_os', "modops.os-optimize.v1", checks, dict(Counter(c.get("status") for c in checks.values())), False)
def _saved_report(ctx): return rep if is_dict(rep := read_json_or(Path(ga(ctx, "profile_dir") or ".", "modops-hardware-report.json"), {})) else {}
def _auto_hdr_row(ctx, exe, reg, *, display=None, read=None):
    try: values = {n.casefold(): v for n in (str(exe), AUTOHDR_GLOBAL) if is_text(v := reg("HKCU", AUTOHDR_KEY, n))}
    except OSError: values = {}
    display = display or _saved_report(ctx).get("display")
    on = read(exe) if read else read_autohdr(exe, values=values)
    # shortcut: no hardware report assumes HDR + CS HDR (SDR + Auto HDR sees CHANGE); run hardware --probe
    if (cs_hdr := ga(ctx, "cs_hdr")) is None:  # what tune() wrote to SettingsUser.json; unknown means CS HDR
        try: cs_hdr = sub2(read_json(__import__("modops_stability")._find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json")),
                "HDR Display", "enableHDR")
        except _E_OVKTA: cs_hdr = True
    pol = auto_hdr_policy(display if is_dict(display) else {"hdr_active": True}, cs_hdr=bool(cs_hdr), autohdr=on)
    status = _QT974.get(pol["status"], "OPTIMAL")
    return mk('current recommended status policy action exe value note',
        on, False, status, pol["status"], pol["action"], str(exe), gs(values, cf(exe)), "Settings > Display > Graphics > SkyrimSE.exe > Auto HDR off",
    )
def _os_steps(audit, ctx, include_mpo, fix_autohdr=False, reg=None):
    c = audit["checks"]
    steps = []
    _b0 = steps.append
    if geq(la := gd(c, "ntfs_last_access"), "status", "CHANGE"):
        _b0(mk('name kind previous apply', "ntfs_last_access", "cmd", la["current"], [["fsutil", "behavior", "set", "disablelastaccess", "1"]]))
    if geq(d := gd(c, "ntfs_8dot3"), "status", "CHANGE"):
        _b0(mk('name kind previous drive apply', "ntfs_8dot3", "cmd", d["current"], d["drive"], [["fsutil", "8dot3name", "set", d["drive"], "1"]]))
    if geq(pw := c["power_plan"], "status", "CHANGE"):
        made = nv(pw, "modops_scheme_present")
        _b0(mk('name kind previous made apply', "power_plan", "cmd", pw["current"], made, [["powercfg", "/duplicatescheme", ULTIMATE_PLAN,
                MODOPS_ULTIMATE]] * made + [["powercfg", "/setactive", MODOPS_ULTIMATE]]))
    for name, want in (_QT105, _QT106, *((("mpo", MPO_OFF),) if include_mpo else ())):
        hive, key, value, _ = OS_REGISTRY[name]
        if vne(c[name], "status", "UNKNOWN") and vne(c[name], "current",
                want): _b0(mk('name kind hive key value set previous', name, "reg", hive, key, value, want, sub2(c, name, "current")))
    def change(n): return geq(gd(c, n), "status", "CHANGE")
    tokens = {"AutoHDREnable": 2096} if fix_autohdr and change("auto_hdr") else {}
    if change("gpu_preference"): tokens["GpuPreference"] = 2
    if tokens and _autohdr_writable("HKCU", AUTOHDR_KEY, exe := vget(c, "auto_hdr", "exe")):  # non-string prior: never planned
        if _sz_ok(prev := (reg or _reg_read)("HKCU", AUTOHDR_KEY, exe)) and _sz_ok(new := _merge_tokens(prev, tokens)):
            _b0(mk('name kind hive key value set previous', "auto_hdr" if "AutoHDREnable" in tokens else "gpu_preference", "reg", "HKCU", AUTOHDR_KEY,
                    exe, new, prev))
    return steps
def _os_step(step, run, write, *, revert=False):
    try:
        if veq(step, "kind", "reg"): write(step["hive"], step["key"], step["value"], step["previous" if revert else "set"])
        for cmd in gt(step, "revert" if revert else "apply"):
            if vne(rc := _out(run, cmd), 0, 0): return {"status": "NEEDS_ELEVATION" if _DENIED.search(rc[1]) else "FAILED", "detail": vstrip(rc, 1)[:200]}
    except PermissionError as exc: return {"status": "NEEDS_ELEVATION", "detail": str(exc)[:200]}
    except OSError as exc: return {"status": "FAILED", "detail": str(exc)[:200]}
    return {"status": "RESTORED" if revert else "APPLIED"}
def apply_os_optimization(ctx, *, dry_run=True, include_mpo=False, fix_autohdr=False, backup_dir=None, runner=None, reg_writer=None, reg_reader=None, cache_dirs=None):
    audit = audit_os_optimization(ctx, runner=runner, reg_reader=reg_reader, cache_dirs=cache_dirs, include_mpo=include_mpo)
    steps = _os_steps(audit, ctx, include_mpo, fix_autohdr, reg_reader)
    run = runner or _run
    write = reg_writer or _reg_write
    if dry_run: return mk('schema dry_run steps audit', "modops.os-optimize-apply.v1", True, steps, audit)
    write_json(path := _os_backup_path(ctx, backup_dir), snap := {"schema": "modops.os-optimize-backup.v1", "steps": steps})
    for step in steps: step["result"] = _os_step(step, run, write)
    write_json(path, snap)
    return mk('schema dry_run backup steps audit', "modops.os-optimize-apply.v1", False, str(path), steps, audit)
def _os_backup_path(ctx, backup_dir): return Path(backup_dir or ga(ctx, "profile_dir") or ".",
    'os-optimize-backup-{}-{:06d}-{}-{}.json'.format(time.strftime('%Y%m%d-%H%M%S'), time.time_ns() // 1000 % 10**6, os.getpid(), uuid.uuid4().hex[:8]))
def disable_skyrim_autohdr(ctx, game_exe=None, *, reg_reader=None, reg_writer=None, backup_dir=None):  # per-app only; restore_os_optimization reverts it
    exe = str(game_exe or ga(ctx, "game_exe") or (Path(ctx.game, "SkyrimSE.exe") if ga(ctx, "game") else ""))
    reg = reg_reader or _reg_read
    if not exe or not _autohdr_writable("HKCU", AUTOHDR_KEY, exe): return {"status": "SKIPPED"}
    try:
        if read_autohdr(exe, values={n.casefold(): v for n in (exe, AUTOHDR_GLOBAL) if is_text(v := reg("HKCU", AUTOHDR_KEY,
            n))}) is not True: return {"status": "OPTIMAL"}
        if not (_sz_ok(prev := reg("HKCU", AUTOHDR_KEY, exe)) and _sz_ok(new := _autohdr_off_value(prev))): return {"status": "SKIPPED"}
    except OSError: return {"status": "SKIPPED"}
    write_json(path := _os_backup_path(ctx, backup_dir),
            snap := {"schema": "modops.os-optimize-backup.v1",
                    "steps": [step := mk('name kind hive key value set previous', "auto_hdr", "reg", "HKCU", AUTOHDR_KEY, exe, new, prev)]})
    step["result"] = _os_step(step, None, reg_writer or _reg_write)
    write_json(path, snap)
    return {**step["result"], "backup": str(path), "exe": exe}
def _revert_step(s, run):
    name, prev = gg(s, 'name previous')
    if name == "ntfs_last_access" and is_int(prev) and prev in _QT3: cmds = [["fsutil", "behavior", "set", "disablelastaccess", str(prev)]]
    elif name == "ntfs_8dot3" and is_int(prev) and prev in _QT975 and is_text(d := s.get("drive")) and _rfull(r"[A-Za-z]:", d): cmds = [["fsutil",
        "8dot3name", "set", d, str(prev)]]
    elif name == "power_plan" and is_text(prev) and _rfull(_GUID, prev) and is_bool(made := s.get("made")):
        active = (_out(run, ["powercfg", "/getactivescheme"])[1] or "").lower()  # an owner-chosen plan stays
        cmds = [["powercfg", "/setactive", prev]] * (MODOPS_ULTIMATE in active) + [["powercfg", "/delete", MODOPS_ULTIMATE]] * made
    elif name in _QT2 and (s.get("hive"), s.get("key"), s.get("value")) == OS_REGISTRY[name][:3] and (prev is None or _dword(prev)):
        return mk('name kind hive key value previous', name, "reg", s["hive"], s["key"], s["value"], prev)
    elif name in _QT1 and _autohdr_writable(s.get("hive"), s.get("key"), s.get("value")) and _sz_ok(prev):
        return mk('name kind hive key value previous', name, "reg", "HKCU", AUTOHDR_KEY, s["value"], prev)
    else: raise ValueError(f"invalid OS optimize backup step: {str(s)[:200]}")
    return {"name": name, "kind": "cmd", "revert": cmds}
def os_needs_elevation(audit, *, include_mpo=False):
    checks = gmap(audit, "checks")
    if geq(gd(checks, "ntfs_last_access"), "status", "CHANGE"): return True
    d83 = gmap(checks, "ntfs_8dot3")
    return True if geq(d83, "status",
            "CHANGE") or text_of(d83.get("detail")).startswith("NEEDS_ELEVATION") else bool(include_mpo and geq(gd(checks, "mpo"), "status", "CHANGE"))
def _revert_plan(backup_path, run):
    snap = read_json(backup_path)
    if ndict(snap) or gne(snap, "schema",
            "modops.os-optimize-backup.v1") or nlist(raw := snap.get("steps")) or nall((is_dict(s)
                    for s in raw)): raise ValueError(f"not an OS optimize backup: {backup_path}")
    return [_revert_step(s, run) for s in reversed(raw)]
def restore_needs_elevation(backup_path):
    plan = _revert_plan(backup_path, lambda _cmd: SimpleNamespace(returncode=0, stdout=b"", stderr=b""))
    return any(vin(s, "name", _QT0) for s in plan)
def restore_os_optimization(backup_path, *, runner=None, reg_writer=None):
    run = runner or _run
    plan = _revert_plan(backup_path, run)
    steps = [{"name": s["name"], **_os_step(s, run, reg_writer or _reg_write, revert=True)} for s in plan]
    return {"schema": "modops.os-optimize-restore.v1", "backup": str(backup_path), "steps": steps}
