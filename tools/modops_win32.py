"""Centralized 64-bit-safe Win32 ctypes helpers (private WinDLL only, zero global windll)."""
import ctypes, os, re, struct
from ctypes import wintypes as w
from pathlib import Path

_INVALID = ctypes.c_void_p(-1).value
_REAL_WINDLL = getattr(ctypes, "WinDLL", None)
_DLL_CACHE = {}
_PID_RE = re.compile(r"(?i)^pid_(\d+)_")
FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"
IID_DXGI_FACTORY1 = "{770aae78-f26f-4dba-a829-253c83d1b387}"
IID_DXGI_ADAPTER3 = "{645967a4-1392-4310-a798-8053ce3e93fd}"

_DW, _HD, _BL, _VP, _BY, _PT, _SZ, _U64 = (
    w.DWORD, w.HANDLE, w.BOOL, ctypes.c_void_p, ctypes.byref, ctypes.POINTER, ctypes.c_size_t, ctypes.c_ulonglong,
)
_PDW, _PFT, _CSZ, _CBUF, _ERR = _PT(_DW), _PT(w.FILETIME), ctypes.sizeof, ctypes.create_string_buffer, (
    OSError, AttributeError, LookupError, ValueError, TypeError,
)


_API_T = {
    "H": _HD, "D": _DW, "B": _BL, "V": _VP, "I": ctypes.c_int, "U": w.UINT, "L": w.LONG,
    "S": w.LPCWSTR, "W": w.LPWSTR, "P": _PDW, "F": _PFT, "N": None, "Z": _SZ, "Y": w.BYTE,
    "PH": _PT(_HD), "PV": _PT(_VP), "PI": _PT(ctypes.c_int), "PW": _PT(w.LPWSTR), "UL": w.ULONG, "PUL": _PT(w.ULONG),
}
_ST_T = {
    **_API_T, "W2": w.WORD, "US": w.USHORT, "SH": w.SHORT, "WC": w.WCHAR, "F32": ctypes.c_float,
    "I64": ctypes.c_int64, "U64": _U64, "U8": ctypes.c_ubyte, "PU8": _PT(ctypes.c_ubyte),
    "FT": w.FILETIME, "HMON": w.HMONITOR, "RECT": w.RECT,
}


def struct_t(name, spec):
    f = []
    for item in spec.split(","):
        k, t = item.strip().split(":")
        tn, _, mul = t.partition("*")
        f.append((k, _ST_T[tn] * int(mul) if mul else _ST_T[tn]))
    return type(name, (ctypes.Structure,), {"_fields_": f})


GUID = struct_t("GUID", "Data1:D,Data2:W2,Data3:W2,Data4:U8*8")
LUID = struct_t("LUID", "low:D,high:L")
_ST_T["LUID"] = LUID
FILE_BASIC_INFO = struct_t("FILE_BASIC_INFO", "CreationTime:I64,LastAccessTime:I64,LastWriteTime:I64,ChangeTime:I64,FileAttributes:D")
MEMORYSTATUSEX = struct_t(
    "MEMORYSTATUSEX",
    "dwLength:D,dwMemoryLoad:D,ullTotalPhys:U64,ullAvailPhys:U64,ullTotalPageFile:U64,"
    "ullAvailPageFile:U64,ullTotalVirtual:U64,ullAvailVirtual:U64,ullAvailExtendedVirtual:U64",
)
PROCESS_MEMORY_COUNTERS_EX = struct_t(
    "PROCESS_MEMORY_COUNTERS_EX",
    "cb:D,PageFaultCount:D,PeakWorkingSetSize:Z,WorkingSetSize:Z,QuotaPeakPagedPoolUsage:Z,"
    "QuotaPagedPoolUsage:Z,QuotaPeakNonPagedPoolUsage:Z,QuotaNonPagedPoolUsage:Z,PagefileUsage:Z,PeakPagefileUsage:Z,PrivateUsage:Z",
)
UNICODE_STRING = struct_t("UNICODE_STRING", "Length:US,MaximumLength:US,Buffer:V")
_PdhVal = struct_t("_PdhVal", "status:D,val:I64")
_ST_T["PDHV"] = _PdhVal
_PdhItem = struct_t("_PdhItem", "name:S,v:PDHV")
_AdapterDesc1 = struct_t(
    "_AdapterDesc1", "desc:WC*128,vendor:U,device:U,subsys:U,rev:U,vram:Z,sysmem:Z,shared:Z,luid:LUID,flags:U",
)


def dll(name):
    cls = ctypes.WinDLL
    if cls is _REAL_WINDLL:
        key = (cls, name.lower())
        if (lib := _DLL_CACHE.get(key)) is None: lib = _DLL_CACHE[key] = cls(name, use_last_error=True)
        return lib
    return cls(name, use_last_error=True)


def api(lib, name, restype, *argtypes):
    mod = dll(lib) if isinstance(lib, str) else lib
    fn = getattr(mod, name)
    if _REAL_WINDLL is not None and isinstance(mod, _REAL_WINDLL) and isinstance(fn, ctypes._CFuncPtr):
        return ctypes.WINFUNCTYPE(restype, *argtypes, use_last_error=True)((name, mod))
    fn.argtypes, fn.restype = list(argtypes), restype
    return fn


_API_CACHE = {}


def apis(lib, spec):
    mod = dll(lib) if isinstance(lib, str) else lib
    real = _REAL_WINDLL is not None and isinstance(mod, _REAL_WINDLL)
    if real and (hit := _API_CACHE.get(k := (id(mod), spec))) is not None: return hit
    out = tuple(api(mod, n, *(_API_T[c] for c in sig.split())) for s in spec.split(",") for n, sig in (s.strip().split(":"),))
    if real: _API_CACHE[k] = out
    return out


def guid_from_str(text): return GUID.from_buffer_copy(__import__("uuid").UUID(text).bytes_le)


def _com(ptr, slot, *argtypes):
    vtbl = ctypes.cast(ptr, _PT(_PT(_VP))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, _VP, *argtypes)(vtbl[slot])


def _com_release(ptr):
    if ptr: _com(ptr, 2)(ptr)


def _close(k32, h):
    if h and h != _INVALID: apis(k32, "CloseHandle:B H")[0](h)


def _open_limited(k32, pid):
    h = apis(k32, "OpenProcess:H D B D")[0](0x1000, False, pid)
    return h if h and h != _INVALID else None


def mft_change_time_ns(path):
    if os.name != "nt": return None
    try:
        cf_fn, info_fn = apis(k32 := dll("kernel32"), "CreateFileW:H S D D V D D H,GetFileInformationByHandleEx:B H I V D")
        if not (h := cf_fn(str(path), 0, 7, None, 3, 0x02000000, None)) or h == _INVALID: return None
        try:
            info = FILE_BASIC_INFO()
            return int(info.ChangeTime) * 100 if info_fn(h, 0, _BY(info), _CSZ(info)) and info.ChangeTime > 0 else None
        finally: _close(k32, h)
    except _ERR: return None


def known_folder(folder_id, fallback=None):
    fb = Path(fallback) if fallback is not None else None
    if os.name != "nt": return fb
    try:
        gid = guid_from_str(folder_id)
        out = _VP()
        try:
            if api("shell32", "SHGetKnownFolderPath", w.LONG, _PT(GUID), _DW, _HD, _PT(_VP))(_BY(gid), 0, None, _BY(out)) or not out.value: return fb
            return Path(t) if (t := ctypes.wstring_at(out.value)) else fb
        finally:
            if out.value: apis("ole32", "CoTaskMemFree:N V")[0](out)
    except _ERR: return fb


def known_folder_documents():
    return known_folder(FOLDERID_DOCUMENTS, d := Path.home() / "Documents") or d


def _loopback_v6(raw16):
    a = __import__("ipaddress").IPv6Address(raw16)
    return a.is_loopback or bool(a.ipv4_mapped and a.ipv4_mapped.is_loopback)


_LAST_TCP_OK = True


def tcp_listening_pids(loopback_only=False):
    global _LAST_TCP_OK
    if os.name != "nt":
        _LAST_TCP_OK = False
        return {}
    import ipaddress, socket
    out = {}
    ok_any = False
    try: (table,) = apis("iphlpapi", "GetExtendedTcpTable:D V P B UL D UL")
    except _ERR:
        _LAST_TCP_OK = False
        return {}
    for fam, rsz in ((int(socket.AF_INET), 24), (int(socket.AF_INET6), 56)):
        n = _DW(0)
        raw = None
        rc0 = table(None, _BY(n), False, fam, 3, 0)
        if rc0 == 0 and not n.value:
            ok_any = True
            continue
        if rc0 != 122 or not n.value: continue
        for _ in range(4):
            rc = table(buf := _CBUF(n.value), _BY(n), False, fam, 3, 0)
            if rc == 122 and n.value: continue
            if rc == 0: raw, ok_any = buf.raw, True
            break
        if not raw or len(raw) < 4: continue
        v4 = fam == int(socket.AF_INET)
        for i in range(min(struct.unpack_from("<I", raw, 0)[0], (len(raw) - 4) // rsz)):
            off = 4 + i * rsz
            if v4:
                st, a32, lp, _, _, pid = struct.unpack_from("<6I", raw, off)
                if st != 2 or not pid or (loopback_only and not ipaddress.IPv4Address(a32.to_bytes(4, "little")).is_loopback): continue
            else:
                a16, _, lp, _, _, _, st, pid = struct.unpack_from("<16sII16sIIII", raw, off)
                if st != 2 or not pid or (loopback_only and not _loopback_v6(a16)): continue
            out.setdefault(socket.ntohs(lp & 0xFFFF), set()).add(int(pid))
    _LAST_TCP_OK = ok_any
    return out


def _rejoin_unquoted_exe(cmdline, argv):
    if argv and not cmdline.lstrip().startswith('"') and not argv[0].casefold().endswith(".exe"):
        for i in range(1, min(len(argv), 6)):
            if argv[i].startswith(("-", "/")) or ":" in argv[i]: break
            cand = " ".join(argv[: i + 1])
            if cand.casefold().endswith(".exe") and (os.name != "nt" or not os.path.isabs(cand) or os.path.exists(cand)):
                return [cand, *argv[i + 1 :]]
    return argv


def split_cmdline(cmdline):
    if not cmdline: return []
    if os.name == "nt":
        try:
            n = ctypes.c_int()
            if ptr := apis("shell32", "CommandLineToArgvW:PW S PI")[0](cmdline, _BY(n)):
                try: argv = [ptr[i] for i in range(n.value)]
                finally: apis("kernel32", "LocalFree:V V")[0](ptr)
                return _rejoin_unquoted_exe(cmdline, argv)
        except _ERR: pass
    try: return _rejoin_unquoted_exe(cmdline, [a.strip('"') for a in __import__("shlex").split(cmdline, posix=False)])
    except ValueError: return []


def process_cmdline_and_times(pid):
    if os.name != "nt" or type(pid) is not int or pid < 1: return None
    try:
        if not (h := _open_limited(k32 := dll("kernel32"), pid)): return None
        try:
            ts = [w.FILETIME() for _ in range(4)]
            if not apis(k32, "GetProcessTimes:B H F F F F")[0](h, *(_BY(t) for t in ts)): return None
            (nt_q,), size, need, cmd = apis("ntdll", "NtQueryInformationProcess:UL H I V UL PUL"), 1024, w.ULONG(0), ""
            for _ in range(4):
                st = nt_q(h, 60, buf := _CBUF(size), size, _BY(need))
                if st == 0:
                    us = UNICODE_STRING.from_buffer_copy(buf.raw[: _CSZ(UNICODE_STRING)])
                    if us.Buffer and us.Length: cmd = ctypes.wstring_at(us.Buffer, us.Length // 2)
                    break
                if st in (0xC0000004, 0xC0000023, 0x80000005) and need.value > size: size = need.value + 16
                else: break
            return {"pid": pid, "create_time_100ns": (ts[0].dwHighDateTime << 32) | ts[0].dwLowDateTime, "cmdline": cmd, "argv": split_cmdline(cmd)}
        finally: _close(k32, h)
    except _ERR: return None


def process_memory_mib(pid):
    if os.name != "nt" or type(pid) is not int or pid < 1: return None
    try:
        if not (h := _open_limited(k32 := dll("kernel32"), pid)): return None
        try:
            pmc = PROCESS_MEMORY_COUNTERS_EX(cb=_CSZ(PROCESS_MEMORY_COUNTERS_EX))
            ok = api(k32, "K32GetProcessMemoryInfo", _BL, _HD, _PT(PROCESS_MEMORY_COUNTERS_EX), _DW)(h, _BY(pmc), pmc.cb)
            return (int(pmc.WorkingSetSize >> 20), int(pmc.PrivateUsage >> 20)) if ok else None
        finally: _close(k32, h)
    except _ERR: return None


def memory_status_ex():
    if os.name != "nt": return None
    try:
        ms = MEMORYSTATUSEX(dwLength=_CSZ(MEMORYSTATUSEX))
        return ms if api("kernel32", "GlobalMemoryStatusEx", _BL, _PT(MEMORYSTATUSEX))(_BY(ms)) else None
    except _ERR: return None


def global_memory_mib():
    return (int(ms.ullAvailPhys >> 20), int(ms.ullAvailPageFile >> 20)) if (ms := memory_status_ex()) is not None else None


def _luid_pair(luid):
    pair = ((luid.high, luid.low) if isinstance(luid, LUID) else
            (luid["high"], luid["low"]) if isinstance(luid, dict) and "high" in luid and "low" in luid else
            (luid[0], luid[1]) if isinstance(luid, (tuple, list)) and len(luid) >= 2 else None)
    return None if pair is None or any(isinstance(x, bool) for x in pair) else (int(pair[0]) & 0xFFFFFFFF, int(pair[1]) & 0xFFFFFFFF)


def _luid_tag(luid):
    return f"luid_0x{p[0]:08x}_0x{p[1]:08x}_" if (p := _luid_pair(luid)) else ""


def _pdh_collect(paths):
    open_q, add_c, collect, get_arr, close_q = apis(
        "pdh", "PdhOpenQueryW:L S V PH,PdhAddEnglishCounterW:L H S V PH,PdhCollectQueryData:L H,PdhGetFormattedCounterArrayW:L H D P P V,PdhCloseQuery:L H",
    )
    if open_q(None, None, _BY(q := _HD())) != 0: return None
    try:
        cs = []
        for p in paths:
            if add_c(q, p, None, _BY(c := _HD())) != 0: return None
            cs.append(c)
        if collect(q) != 0: return None
        out = []
        for c in cs:
            sz = _DW(0)
            cnt = _DW(0)
            get_arr(c, 0x400, _BY(sz), _BY(cnt), None)
            if not sz.value or not cnt.value:
                out.append([])
                continue
            buf = (ctypes.c_byte * sz.value)()
            ok = get_arr(c, 0x400, _BY(sz), _BY(cnt), buf) == 0
            out.append([(it.name or "", int(it.v.val)) for it in (_PdhItem * cnt.value).from_buffer(buf) if it.v.status in (0, 1)] if ok else [])
        return out
    finally: close_q(q)


def pdh_gpu_vram_used_bytes(adapter_luid=None):
    if os.name != "nt": return None
    try:
        ltag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
        if (adapter_luid is not None and not ltag) or not (rows := _pdh_collect((r"\GPU Adapter Memory(*)\Dedicated Usage",))): return None
        tag = f"{ltag}phys_" if ltag else ""
        vals = [max(0, v) for nm, v in rows[0] if not tag or tag in nm.lower()]
        return sum(vals) if tag and vals else (max(vals) if vals else None)
    except _ERR: return None


def pdh_gpu_vram_used_mib(adapter_luid=None):
    return int(used >> 20) if (used := pdh_gpu_vram_used_bytes(adapter_luid)) is not None else None


def pdh_pid_vram_mib(pids, adapter_luid=None):
    want = {p for p in (pids or ()) if type(p) is int and p > 0}
    if os.name != "nt" or not want: return {}
    try:
        tag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
        if adapter_luid is not None and not tag: return {}
        if not (rows := _pdh_collect((r"\GPU Process Memory(pid_*)\Dedicated Usage", r"\GPU Process Memory(pid_*)\Shared Usage"))): return {}
        ded = {}
        shr = {}
        for pairs, tgt in zip(rows, (ded, shr)):
            for nm, v in pairs:
                if (not tag or tag in (low := nm.lower())) and (m := _PID_RE.match(nm.lower())) and (pid := int(m.group(1))) in want:
                    tgt[pid] = tgt.get(pid, 0) + max(0, v)
        return {p: (int(ded.get(p, 0) >> 20), int(shr.get(p, 0) >> 20)) for p in want if p in ded or p in shr}
    except _ERR: return {}


def dxgi_adapter_info(adapter_luid=None):
    if os.name != "nt": return None
    try:
        want = _luid_pair(adapter_luid) if adapter_luid is not None else None
        if adapter_luid is not None and want is None: return None
        fac = _VP()
        i_f1 = guid_from_str(IID_DXGI_FACTORY1)
        i_a3 = guid_from_str(IID_DXGI_ADAPTER3)
        if api("dxgi", "CreateDXGIFactory1", ctypes.c_long, _PT(GUID), _PT(_VP))(_BY(i_f1), _BY(fac)) < 0 or not fac.value: return None
        best = None
        try:
            enum1 = _com(fac, 12, w.UINT, _PT(_VP))
            idx = 0
            while enum1(fac, idx, _BY(ad1 := _VP())) >= 0 and ad1.value:
                idx, ad3 = idx + 1, _VP()
                try:
                    d = _AdapterDesc1()
                    if _com(ad1, 10, _PT(_AdapterDesc1))(ad1, _BY(d)) < 0 or d.vendor == 0x1414 or (d.flags & 2): continue
                    if want is not None and (int(d.luid.high) & 0xFFFFFFFF, int(d.luid.low) & 0xFFFFFFFF) != want: continue
                    if _com(ad1, 0, _PT(GUID), _PT(_VP))(ad1, _BY(i_a3), _BY(ad3)) < 0 or not ad3.value: continue
                    info = (_U64 * 4)()
                    if _com(ad3, 14, w.UINT, ctypes.c_int, _PT(_U64 * 4))(ad3, 0, 0, _BY(info)) >= 0:
                        key = (int(d.vram), 2 if d.vendor == 0x10DE else (1 if d.vendor == 0x1002 else 0), int(d.vendor), int(d.device))
                        if best is None or key > best[0]: best = (key, (int(info[0] >> 20), int(info[1] >> 20)))
                finally: _com_release(ad3), _com_release(ad1)
        finally: _com_release(fac)
        return best[1] if best is not None else None
    except _ERR: return None


def _nt_path(path, *, allow_root=False):
    s = os.path.abspath(str(path))
    drv, tail = os.path.splitdrive(s)
    if not tail.strip("\\/"):
        if not allow_root: return None
        s = f"{drv}\\" if drv else s
    else: s = s.rstrip("\\/")
    if os.name != "nt" or s.startswith("\\\\?\\") or len(s) < 248: return s
    return ("\\\\?\\UNC\\" + s[2:]) if s.startswith("\\\\") else ("\\\\?\\" + s)


def reparse_tag(path):
    if os.name != "nt": return 0
    try:
        target = _nt_path(path)
        if not target: return 0
        find, close = apis("kernel32", "FindFirstFileW:V S V,FindClose:I V")
        data = struct_t("_FindDataW", "dw:U*11,name:WC*274")()
        phcm, prev = None, -1
        try:
            phcm = api("ntdll", "RtlSetThreadPlaceholderCompatibilityMode", ctypes.c_byte, ctypes.c_byte)
            prev = int(phcm(2))
        except _ERR: prev = -1
        try:
            h = find(target, _BY(data))
            if h in (None, _INVALID): return 0
            try: return int(data.dw[9]) if data.dw[0] & 0x400 else 0
            finally: close(h)
        finally:
            if phcm is not None and prev >= 0: phcm(prev)
    except _ERR: return 0


def cf_placeholder_partial(attrs, tag):
    if os.name != "nt": return None
    try:
        a, t = int(attrs), int(tag)
        if (t & 0xFFFF0FFF) == 0x9000001A: a |= 0x400
        st = int(api("cldapi", "CfGetPlaceholderStateFromAttributeTag", _DW, _DW, _DW)(a, t))
        return None if st == 0xFFFFFFFF else bool((st & 0x30) or (a & 0x441000))
    except _ERR: return None


_DEVMODEW = struct_t(
    "_DEVMODEW",
    "dev:WC*32,spec:W2,drv:W2,sz:W2,extra:W2,fields:D,pad:U8*92,bits:D,w:D,h:D,flags:D,hz:D,tail:U8*32",
)
_ADV_COLOR_INFO = struct_t("_AdvColorInfo", "type:U,size:U,luid:LUID,id:U,val:U,enc:U,bpc:U")
_ADV_COLOR_INFO2 = struct_t("_AdvColorInfo2", "type:U,size:U,luid:LUID,id:U,val:U,enc:U,bpc:U,mode:U")


def enum_display_settings(device_name=None):
    if os.name != "nt": return None
    try:
        dm = _DEVMODEW(sz=_CSZ(_DEVMODEW))
        ok = api("user32", "EnumDisplaySettingsW", _BL, w.LPCWSTR, _DW, _PT(_DEVMODEW))(device_name, 0xFFFFFFFF, _BY(dm))
        if not ok or not dm.w or not dm.h: return None
        return {"width": int(dm.w), "height": int(dm.h), "refresh_hz": int(dm.hz), "bits_per_pel": int(dm.bits)}
    except _ERR: return None


def display_advanced_color_info(adapter_luid, target_id, *, info_fn=None, use_v2=None):
    if os.name != "nt" and info_fn is None: return None
    try:
        pair = _luid_pair(adapter_luid)
        if pair is None: return None
        luid = LUID(low=pair[1], high=ctypes.c_long(pair[0]).value)
        ks = "advanced_color_supported advanced_color_enabled wide_color_enforced advanced_color_force_disabled hdr10_active bits_per_channel"
        if use_v2 is True or (use_v2 is None and info_fn is None and os.name == "nt"):
            req2 = _ADV_COLOR_INFO2(type=15, size=_CSZ(_ADV_COLOR_INFO2), luid=luid, id=int(target_id))
            fn2 = info_fn or api("user32", "DisplayConfigGetDeviceInfo", ctypes.c_long, _VP)
            if fn2(_BY(req2)) == 0:
                m = int(req2.mode)
                return {**dict(zip(ks.split(), (bool(req2.val & 1), m in (1, 2), m == 1, False, m == 2, int(req2.bpc)))), "active_color_mode": m}
            if use_v2 is True: return None
        req = _ADV_COLOR_INFO(type=9, size=_CSZ(_ADV_COLOR_INFO), luid=luid, id=int(target_id))
        fn = info_fn or api("user32", "DisplayConfigGetDeviceInfo", ctypes.c_long, _VP)
        if fn(_BY(req)) != 0: return None
        v = int(req.val)
        en = bool(v & 0x2)
        wide = bool(v & 0x4)
        return dict(zip(ks.split(), (bool(v & 0x1), en, wide, bool(v & 0x8), bool(en and not wide), int(req.bpc))))
    except _ERR: return None


def cf_hydrate_placeholder(path, *, timeout_s=30.0):
    import threading
    p = Path(path)
    target = _nt_path(p) or str(p)
    out = {"ok": False, "method": "none", "error": None}
    def _work():
        if os.name == "nt":
            try:
                cf_fn, cl_fn = apis("kernel32", "CreateFileW:H S D D V D D H,CloseHandle:B H")
                h = cf_fn(target, 0x80000000, 7, None, 3, 0x02000000, None)
                if h and h != _INVALID:
                    try:
                        hy = api("cldapi", "CfHydratePlaceholder", ctypes.c_long, _HD, ctypes.c_int64, ctypes.c_int64, _DW, _VP)
                        if hy(h, 0, -1, 0, None) >= 0:
                            out.update(ok=True, method="cfapi")
                            return
                    finally: cl_fn(h)
            except _ERR: pass
        try:
            with open(target, "rb") as fh:
                while fh.read(65536): pass
            out.update(ok=True, method="read")
        except OSError as exc:
            out["error"] = f"WinError {getattr(exc, 'winerror', None)}: {exc}"
    th = threading.Thread(target=_work, daemon=True)
    th.start()
    th.join(max(0.05, float(timeout_s)))
    if th.is_alive():
        return {"ok": False, "method": "timeout", "error": f"HYDRATE_TIMEOUT:{timeout_s}s"}
    return out
