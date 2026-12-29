"""Centralized 64-bit-safe Win32 ctypes helpers (private WinDLL only, zero global windll)."""
import ctypes, ipaddress, os, re, shlex, socket, struct, uuid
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
_PDW, _PFT = _PT(_DW), _PT(w.FILETIME)


def _st(name, fields):
    return type(name, (ctypes.Structure,), {"_fields_": fields})


GUID = _st("GUID", [("Data1", _DW), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", ctypes.c_ubyte * 8)])
LUID = _st("LUID", [("low", _DW), ("high", w.LONG)])
FILE_BASIC_INFO = _st("FILE_BASIC_INFO", [
    *((k, ctypes.c_int64) for k in ("CreationTime", "LastAccessTime", "LastWriteTime", "ChangeTime")), ("FileAttributes", _DW),
])
MEMORYSTATUSEX = _st("MEMORYSTATUSEX", [
    ("dwLength", _DW), ("dwMemoryLoad", _DW),
    *((k, _U64) for k in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                          "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")),
])
PROCESS_MEMORY_COUNTERS_EX = _st("PROCESS_MEMORY_COUNTERS_EX", [
    ("cb", _DW), ("PageFaultCount", _DW),
    *((k, _SZ) for k in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                         "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")),
])
UNICODE_STRING = _st("UNICODE_STRING", [("Length", w.USHORT), ("MaximumLength", w.USHORT), ("Buffer", _VP)])
_PdhVal = _st("_PdhVal", [("status", _DW), ("val", ctypes.c_longlong)])
_PdhItem = _st("_PdhItem", [("name", w.LPCWSTR), ("v", _PdhVal)])
_AdapterDesc1 = _st("_AdapterDesc1", [
    ("desc", w.WCHAR * 128), ("vendor", w.UINT), ("device", w.UINT), ("subsys", w.UINT), ("rev", w.UINT),
    ("vram", _SZ), ("sysmem", _SZ), ("shared", _SZ), ("luid", LUID), ("flags", w.UINT),
])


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


def guid_from_str(text): return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


def _com(ptr, slot, *argtypes):
    vtbl = ctypes.cast(ptr, _PT(_PT(_VP))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, _VP, *argtypes)(vtbl[slot])


def _com_release(ptr):
    if ptr: _com(ptr, 2)(ptr)


def _close(k32, h):
    if h and h != _INVALID: api(k32, "CloseHandle", _BL, _HD)(h)


def _open_limited(k32, pid):
    h = api(k32, "OpenProcess", _HD, _DW, _BL, _DW)(0x1000, False, pid)
    return h if h and h != _INVALID else None


def mft_change_time_ns(path):
    if os.name != "nt": return None
    try:
        k32 = dll("kernel32")
        h = api(k32, "CreateFileW", _HD, w.LPCWSTR, _DW, _DW, _VP, _DW, _DW, _HD)(str(path), 0, 7, None, 3, 0x02000000, None)
        if not h or h == _INVALID: return None
        try:
            info = FILE_BASIC_INFO()
            if not api(k32, "GetFileInformationByHandleEx", _BL, _HD, ctypes.c_int, _VP, _DW)(h, 0, _BY(info), ctypes.sizeof(info)): return None
            return int(info.ChangeTime) * 100 if info.ChangeTime > 0 else None
        finally: _close(k32, h)
    except (OSError, AttributeError, ValueError, TypeError): return None


def known_folder(folder_id, fallback=None):
    fb = Path(fallback) if fallback is not None else None
    if os.name != "nt": return fb
    try:
        gid, out = guid_from_str(folder_id), _VP()
        try:
            if api("shell32", "SHGetKnownFolderPath", w.LONG, _PT(GUID), _DW, _HD, _PT(_VP))(_BY(gid), 0, None, _BY(out)) != 0 or not out.value:
                return fb
            return Path(t) if (t := ctypes.wstring_at(out.value)) else fb
        finally:
            if out.value: api("ole32", "CoTaskMemFree", None, _VP)(out)
    except (OSError, AttributeError, ValueError, TypeError): return fb


def known_folder_documents():
    return known_folder(FOLDERID_DOCUMENTS, Path.home() / "Documents") or (Path.home() / "Documents")


def _loopback_v6(raw16):
    a = ipaddress.IPv6Address(raw16)
    return a.is_loopback or (a.ipv4_mapped is not None and a.ipv4_mapped.is_loopback)


def tcp_listening_pids(*, loopback_only=False):
    if os.name != "nt": return {}
    out = {}
    try: table = api("iphlpapi", "GetExtendedTcpTable", _DW, _VP, _PDW, _BL, w.ULONG, _DW, w.ULONG)
    except (OSError, AttributeError): return {}
    for fam, rsz in ((int(socket.AF_INET), 24), (int(socket.AF_INET6), 56)):
        n = _DW(0)
        if table(None, _BY(n), False, fam, 3, 0) != 122 or not n.value: continue
        raw = None
        for _ in range(4):
            buf = ctypes.create_string_buffer(n.value)
            rc = table(buf, _BY(n), False, fam, 3, 0)
            if rc == 122 and n.value: continue
            if rc == 0: raw = buf.raw
            break
        if not raw or len(raw) < 4: continue
        for i in range(min(struct.unpack_from("<I", raw, 0)[0], (len(raw) - 4) // rsz)):
            off = 4 + i * rsz
            if fam == int(socket.AF_INET):
                st, a32, lp, _, _, pid = struct.unpack_from("<6I", raw, off)
                if st != 2 or not pid: continue
                if loopback_only and not ipaddress.IPv4Address(a32.to_bytes(4, "little")).is_loopback: continue
            else:
                a16, _, lp, _, _, _, st, pid = struct.unpack_from("<16sII16sIIII", raw, off)
                if st != 2 or not pid: continue
                if loopback_only and not _loopback_v6(a16): continue
            out.setdefault(socket.ntohs(lp & 0xFFFF), set()).add(int(pid))
    return out


def _rejoin_unquoted_exe(cmdline, argv):
    if argv and not cmdline.lstrip().startswith('"') and not argv[0].casefold().endswith(".exe"):
        for i in range(1, min(len(argv), 6)):
            tok = argv[i]
            if tok.startswith(("-", "/")) or ":" in tok: break
            cand = " ".join(argv[: i + 1])
            if cand.casefold().endswith(".exe") and (os.name != "nt" or not os.path.isabs(cand) or os.path.exists(cand)):
                return [cand, *argv[i + 1 :]]
    return argv


def split_cmdline(cmdline):
    if not cmdline: return []
    if os.name == "nt":
        try:
            n = ctypes.c_int()
            ptr = api("shell32", "CommandLineToArgvW", _PT(w.LPWSTR), w.LPCWSTR, _PT(ctypes.c_int))(cmdline, _BY(n))
            if ptr:
                try: argv = [ptr[i] for i in range(n.value)]
                finally: api("kernel32", "LocalFree", w.LPVOID, w.LPVOID)(ptr)
                return _rejoin_unquoted_exe(cmdline, argv)
        except (OSError, AttributeError, ValueError, TypeError): pass
    try: return _rejoin_unquoted_exe(cmdline, [a.strip('"') for a in shlex.split(cmdline, posix=False)])
    except ValueError: return []


def process_cmdline_and_times(pid):
    if os.name != "nt" or type(pid) is not int or pid < 1: return None
    try:
        k32 = dll("kernel32")
        if not (h := _open_limited(k32, pid)): return None
        try:
            ts = [w.FILETIME() for _ in range(4)]
            if not api(k32, "GetProcessTimes", _BL, _HD, _PFT, _PFT, _PFT, _PFT)(h, *(_BY(t) for t in ts)): return None
            nt_q = api("ntdll", "NtQueryInformationProcess", ctypes.c_ulong, _HD, ctypes.c_int, _VP, w.ULONG, _PT(w.ULONG))
            size, need, cmd = 1024, w.ULONG(0), ""
            for _ in range(4):
                buf = ctypes.create_string_buffer(size)
                st = nt_q(h, 60, buf, size, _BY(need))
                if st == 0:
                    us = UNICODE_STRING.from_buffer_copy(buf.raw[: ctypes.sizeof(UNICODE_STRING)])
                    if us.Buffer and us.Length: cmd = ctypes.wstring_at(us.Buffer, us.Length // 2)
                    break
                if st in (0xC0000004, 0xC0000023, 0x80000005) and need.value > size:
                    size = need.value + 16
                    continue
                break
            return {"pid": pid, "create_time_100ns": (ts[0].dwHighDateTime << 32) | ts[0].dwLowDateTime, "cmdline": cmd, "argv": split_cmdline(cmd)}
        finally: _close(k32, h)
    except (OSError, AttributeError, ValueError, TypeError): return None


def process_memory_mib(pid):
    if os.name != "nt" or type(pid) is not int or pid < 1: return None
    try:
        k32 = dll("kernel32")
        if not (h := _open_limited(k32, pid)): return None
        try:
            pmc = PROCESS_MEMORY_COUNTERS_EX(cb=ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX))
            if not api(k32, "K32GetProcessMemoryInfo", _BL, _HD, _PT(PROCESS_MEMORY_COUNTERS_EX), _DW)(h, _BY(pmc), pmc.cb): return None
            return int(pmc.WorkingSetSize >> 20), int(pmc.PrivateUsage >> 20)
        finally: _close(k32, h)
    except (OSError, AttributeError, ValueError, TypeError): return None


def memory_status_ex():
    if os.name != "nt": return None
    try:
        ms = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
        return ms if api("kernel32", "GlobalMemoryStatusEx", _BL, _PT(MEMORYSTATUSEX))(_BY(ms)) else None
    except (OSError, AttributeError, ValueError, TypeError): return None


def global_memory_mib():
    return (int(ms.ullAvailPhys >> 20), int(ms.ullAvailPageFile >> 20)) if (ms := memory_status_ex()) is not None else None


def _luid_pair(luid):
    if isinstance(luid, LUID): return int(luid.high) & 0xFFFFFFFF, int(luid.low) & 0xFFFFFFFF
    if isinstance(luid, dict) and "high" in luid and "low" in luid:
        hi, lo = luid["high"], luid["low"]
        if isinstance(hi, bool) or isinstance(lo, bool): return None
        return int(hi) & 0xFFFFFFFF, int(lo) & 0xFFFFFFFF
    if isinstance(luid, (tuple, list)) and len(luid) >= 2:
        hi, lo = luid[0], luid[1]
        if isinstance(hi, bool) or isinstance(lo, bool): return None
        return int(hi) & 0xFFFFFFFF, int(lo) & 0xFFFFFFFF
    return None


def _luid_tag(luid):
    p = _luid_pair(luid)
    return f"luid_0x{p[0]:08x}_0x{p[1]:08x}_" if p else ""


def _pdh_collect(paths):
    pdh, q = dll("pdh"), _HD()
    if api(pdh, "PdhOpenQueryW", w.LONG, w.LPCWSTR, _VP, _PT(_HD))(None, None, _BY(q)) != 0: return None
    try:
        add_c = api(pdh, "PdhAddEnglishCounterW", w.LONG, _HD, w.LPCWSTR, _VP, _PT(_HD))
        cs = []
        for p in paths:
            c = _HD()
            if add_c(q, p, None, _BY(c)) != 0: return None
            cs.append(c)
        if api(pdh, "PdhCollectQueryData", w.LONG, _HD)(q) != 0: return None
        get_arr = api(pdh, "PdhGetFormattedCounterArrayW", w.LONG, _HD, _DW, _PDW, _PDW, _VP)
        out = []
        for c in cs:
            sz, cnt = _DW(0), _DW(0)
            get_arr(c, 0x400, _BY(sz), _BY(cnt), None)
            if not sz.value or not cnt.value:
                out.append([])
                continue
            buf = (ctypes.c_byte * sz.value)()
            ok = get_arr(c, 0x400, _BY(sz), _BY(cnt), buf) == 0
            out.append([(it.name or "", int(it.v.val)) for it in (_PdhItem * cnt.value).from_buffer(buf) if it.v.status in (0, 1)] if ok else [])
        return out
    finally: api(pdh, "PdhCloseQuery", w.LONG, _HD)(q)


def pdh_gpu_vram_used_bytes(adapter_luid=None):
    if os.name != "nt": return None
    try:
        ltag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
        if adapter_luid is not None and not ltag: return None
        if not (rows := _pdh_collect((r"\GPU Adapter Memory(*)\Dedicated Usage",))): return None
        tag = f"{ltag}phys_" if ltag else ""
        vals = [max(0, v) for nm, v in rows[0] if not tag or tag in nm.lower()]
        return sum(vals) if tag and vals else (max(vals) if vals else None)
    except (OSError, AttributeError, LookupError, ValueError, TypeError): return None


def pdh_gpu_vram_used_mib(adapter_luid=None):
    return int(used >> 20) if (used := pdh_gpu_vram_used_bytes(adapter_luid)) is not None else None


def pdh_pid_vram_mib(pids, adapter_luid=None):
    want = {p for p in (pids or ()) if type(p) is int and p > 0}
    if os.name != "nt" or not want: return {}
    try:
        tag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
        if adapter_luid is not None and not tag: return {}
        rows = _pdh_collect((r"\GPU Process Memory(pid_*)\Dedicated Usage", r"\GPU Process Memory(pid_*)\Shared Usage"))
        if not rows: return {}
        ded, shr = {}, {}
        for pairs, tgt in zip(rows, (ded, shr)):
            for nm, v in pairs:
                low = nm.lower()
                if (not tag or tag in low) and (m := _PID_RE.match(low)) and (pid := int(m.group(1))) in want:
                    tgt[pid] = tgt.get(pid, 0) + max(0, v)
        return {p: (int(ded.get(p, 0) >> 20), int(shr.get(p, 0) >> 20)) for p in want if p in ded or p in shr}
    except (OSError, AttributeError, LookupError, ValueError, TypeError): return {}


def dxgi_adapter_info(adapter_luid=None):
    if os.name != "nt": return None
    try:
        want = _luid_pair(adapter_luid) if adapter_luid is not None else None
        if adapter_luid is not None and want is None: return None
        fac, i_f1, i_a3 = _VP(), guid_from_str(IID_DXGI_FACTORY1), guid_from_str(IID_DXGI_ADAPTER3)
        if api("dxgi", "CreateDXGIFactory1", ctypes.c_long, _PT(GUID), _PT(_VP))(_BY(i_f1), _BY(fac)) < 0 or not fac.value: return None
        best = None
        try:
            enum1, idx = _com(fac, 12, w.UINT, _PT(_VP)), 0
            while True:
                ad1, ad3 = _VP(), _VP()
                if enum1(fac, idx, _BY(ad1)) < 0 or not ad1.value: break
                idx += 1
                try:
                    d = _AdapterDesc1()
                    if _com(ad1, 10, _PT(_AdapterDesc1))(ad1, _BY(d)) < 0 or d.vendor == 0x1414 or (d.flags & 2): continue
                    if want is not None and (int(d.luid.high) & 0xFFFFFFFF, int(d.luid.low) & 0xFFFFFFFF) != want: continue
                    if _com(ad1, 0, _PT(GUID), _PT(_VP))(ad1, _BY(i_a3), _BY(ad3)) < 0 or not ad3.value: continue
                    info = (_U64 * 4)()
                    if _com(ad3, 14, w.UINT, ctypes.c_int, _PT(_U64 * 4))(ad3, 0, 0, _BY(info)) >= 0:
                        vrank = 2 if d.vendor == 0x10DE else (1 if d.vendor == 0x1002 else 0)
                        key = (int(d.vram), vrank, int(d.vendor), int(d.device))
                        if best is None or key > best[0]: best = (key, (int(info[0] >> 20), int(info[1] >> 20)))
                finally: _com_release(ad3), _com_release(ad1)
        finally: _com_release(fac)
        return best[1] if best is not None else None
    except (OSError, AttributeError, LookupError, ValueError, TypeError): return None
