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

_DW = w.DWORD
_HD = w.HANDLE
_VP = ctypes.c_void_p
_BY = ctypes.byref
_PT = ctypes.POINTER
_SZ = ctypes.c_size_t
_CSZ = ctypes.sizeof
_CBUF = ctypes.create_string_buffer
_ERR = (OSError, AttributeError, LookupError, ValueError, TypeError)


def _ct(n): return _PT(_ct(n[1:])) if n[0] == "*" else (None if n == "-" else getattr(w, n, None) or getattr(ctypes, n))


_T = {k: _ct(n) for k, n in (x.split(":") for x in (
    "H:HANDLE D:DWORD B:BOOL V:c_void_p I:c_int U:UINT L:LONG S:LPCWSTR W:LPWSTR Z:c_size_t Y:BYTE I64:c_int64 "
    "CB:c_byte UL:ULONG N:- P:*DWORD F:*FILETIME PH:*HANDLE PV:*c_void_p PI:*c_int PW:*LPWSTR PUL:*ULONG PZ:*c_size_t "
    "W2:WORD US:USHORT SH:SHORT WC:WCHAR F32:c_float U64:c_ulonglong U8:c_ubyte PU8:*c_ubyte FT:FILETIME HMON:HMONITOR RECT:RECT"
).split())}


def struct_t(name, spec):
    f = []
    for item in spec.split(","):
        k, t = item.strip().split(":")
        tn, _, mul = t.partition("*")
        f.append((k, _T[tn] * int(mul) if mul else _T[tn]))
    return type(name, (ctypes.Structure,), {"_fields_": f})


for _sn, _sp in (x.split("=", 1) for x in (
    "GUID=Data1:D,Data2:W2,Data3:W2,Data4:U8*8\n"
    "LUID=low:D,high:L\n"
    "FILE_BASIC_INFO=CreationTime:I64,LastAccessTime:I64,LastWriteTime:I64,ChangeTime:I64,FileAttributes:D\n"
    "MEMORYSTATUSEX=dwLength:D,dwMemoryLoad:D,ullTotalPhys:U64,ullAvailPhys:U64,ullTotalPageFile:U64,ullAvailPageFile:U64,"
    "ullTotalVirtual:U64,ullAvailVirtual:U64,ullAvailExtendedVirtual:U64\n"
    "PROCESS_MEMORY_COUNTERS_EX=cb:D,PageFaultCount:D,PeakWorkingSetSize:Z,WorkingSetSize:Z,QuotaPeakPagedPoolUsage:Z,"
    "QuotaPagedPoolUsage:Z,QuotaPeakNonPagedPoolUsage:Z,QuotaNonPagedPoolUsage:Z,PagefileUsage:Z,PeakPagefileUsage:Z,PrivateUsage:Z\n"
    "UNICODE_STRING=Length:US,MaximumLength:US,Buffer:V\n"
    "_PdhVal=status:D,val:I64\n"
    "_PdhItem=name:S,v:_PdhVal\n"
    "_AdapterDesc1=desc:WC*128,vendor:U,device:U,subsys:U,rev:U,vram:Z,sysmem:Z,shared:Z,luid:LUID,flags:U\n"
    "_PBI=r1:V,peb:V,r2:V*2,pid:Z,r3:V\n"
    "_PE32W=sz:D,use:D,pid:D,heap:Z,mid:D,thr:D,ppid:D,pri:L,flg:D,exe:WC*260\n"
    "_DEVMODEW=dev:WC*32,spec:W2,drv:W2,sz:W2,extra:W2,fields:D,pad:U8*92,bits:D,w:D,h:D,flags:D,hz:D,tail:U8*32\n"
    "_ADV_COLOR_INFO=type:U,size:U,luid:LUID,id:U,val:U,enc:U,bpc:U\n"
    "_ADV_COLOR_INFO2=type:U,size:U,luid:LUID,id:U,val:U,enc:U,bpc:U,mode:U"
).splitlines()):
    _T[_sn] = globals()[_sn] = struct_t(_sn, _sp)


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
    out = tuple(api(mod, n, *(_T[c] for c in sig.split())) for s in spec.split(",") for n, sig in (s.strip().split(":"),))
    if real: _API_CACHE[k] = out
    return out


def _a1(lib, spec): return apis(lib, spec)[0]


def guid_from_str(text): return GUID.from_buffer_copy(__import__("uuid").UUID(text).bytes_le)


def _com(ptr, slot, *argtypes):
    return ctypes.WINFUNCTYPE(ctypes.c_long, _VP, *argtypes)(ctypes.cast(ptr, _PT(_PT(_VP))).contents[slot])


def _com_release(ptr):
    if ptr: _com(ptr, 2)(ptr)


def _close(k32, h):
    if h and h != _INVALID: _a1(k32, "CloseHandle:B H")(h)


def _open_file(k32, path, access):
    h = _a1(k32, "CreateFileW:H S D D V D D H")(str(path), access, 7, None, 3, 0x02000000, None)
    return h if h and h != _INVALID else None


_WND_CB = ctypes.WINFUNCTYPE(w.BOOL, _HD, _VP)


def _nt(): return os.name == "nt"
def _bad_pid(pid): return not _nt() or type(pid) is not int or pid < 1


def _open_proc(k32, access, pid):
    h = _a1(k32, "OpenProcess:H D B D")(access, False, pid)
    return h if h and h != _INVALID else None


def _with_proc(pid, access, fn, default=None):
    if _bad_pid(pid): return default
    try:
        if not (h := _open_proc(k32 := dll("kernel32"), access, pid)): return default
        try: return fn(k32, h)
        finally: _close(k32, h)
    except _ERR: return default


def _nt_safe(default=None):
    fb = default if callable(default) else lambda: default
    def dec(fn):
        def wrap(*a, **kw):
            if _nt():
                try: return fn(*a, **kw)
                except _ERR: pass
            return fb()
        wrap.__name__ = fn.__name__
        return wrap
    return dec


@_nt_safe()
def mft_change_time_ns(path):
    if not (h := _open_file(k32 := dll("kernel32"), path, 0)): return
    try:
        return info.ChangeTime * 100 if _a1(k32, "GetFileInformationByHandleEx:B H I V D")(h, 0, _BY(info := FILE_BASIC_INFO()), _CSZ(info)) and info.ChangeTime > 0 else None
    finally: _close(k32, h)


def known_folder(folder_id, fallback=None):
    fb = Path(fallback) if fallback is not None else None
    if not _nt(): return fb
    try:
        out = _VP()
        try:
            if _a1("shell32", "SHGetKnownFolderPath:L V D H PV")(_BY(guid_from_str(folder_id)), 0, None, _BY(out)) or not out.value: return fb
            return Path(t) if (t := ctypes.wstring_at(out.value)) else fb
        finally:
            if out.value: _a1("ole32", "CoTaskMemFree:N V")(out)
    except _ERR: return fb


def known_folder_documents(): return known_folder(FOLDERID_DOCUMENTS, Path.home() / "Documents")


_LAST_TCP_OK = True


def tcp_listening_pids(loopback_only=False):
    global _LAST_TCP_OK
    _LAST_TCP_OK = False
    if not _nt(): return {}
    from socket import ntohs
    out = {}
    ok_any = False
    try: table = _a1("iphlpapi", "GetExtendedTcpTable:D V P B UL D UL")
    except _ERR: return {}
    for a, b in ((2, 24), (23, 56)):
        n = _DW(0)
        raw = None
        for _ in range(5):
            if not (rc := table(buf := _CBUF(n.value) if n.value else None, _BY(n), False, a, 3, 0)):
                ok_any = True
                raw = buf.raw if buf else b""
                break
            if rc != 122 or not n.value: break
        if not raw or len(raw) < 4: continue
        for off in range(4, 4 + min(struct.unpack_from("<I", raw, 0)[0], (len(raw) - 4) // b) * b, b):
            if a == 2:
                st, a32, lp, _, _, pid = struct.unpack_from("<6I", raw, off)
                lb = (a32 & 255) == 127
            else:
                a16, _, lp, _, _, _, st, pid = struct.unpack_from("<16sII16sIIII", raw, off)
                lb = a16 == b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x01" or a16[:13] == b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xff\xff\x7f"
            if st == 2 and pid and (not loopback_only or lb): out.setdefault(ntohs(lp & 0xFFFF), set()).add(pid)
    _LAST_TCP_OK = ok_any
    return out


def _rejoin_unquoted_exe(cmdline, argv):
    if argv and not cmdline.lstrip().startswith('"') and not argv[0].casefold().endswith(".exe"):
        for i in range(1, min(len(argv), 6)):
            if argv[i].startswith(("-", "/")) or ":" in argv[i]: break
            cand = " ".join(argv[: i + 1])
            if cand.casefold().endswith(".exe") and (not _nt() or not os.path.isabs(cand) or os.path.exists(cand)):
                return [cand, *argv[i + 1 :]]
    return argv


def split_cmdline(cmdline):
    if not cmdline: return []
    if _nt():
        try:
            if ptr := _a1("shell32", "CommandLineToArgvW:PW S PI")(cmdline, _BY(n := ctypes.c_int())):
                try: argv = [ptr[i] for i in range(n.value)]
                finally: _a1("kernel32", "LocalFree:V V")(ptr)
                return _rejoin_unquoted_exe(cmdline, argv)
        except _ERR: pass
    try: return _rejoin_unquoted_exe(cmdline, [a.strip('"') for a in __import__("shlex").split(cmdline, posix=False)])
    except ValueError: return []


def _pdh_fail(ret=None):
    global _LAST_PDH_OK
    _LAST_PDH_OK = False
    return ret


def _ctime(k32, h):
    ts = [w.FILETIME() for _ in range(4)]
    return (ts[0].dwHighDateTime << 32) | ts[0].dwLowDateTime if _a1(k32, "GetProcessTimes:B H F F F F")(h, *(_BY(t) for t in ts)) else None


def _ntq(): return _a1("ntdll", "NtQueryInformationProcess:UL H I V UL PUL")


def process_cmdline_and_times(pid):
    def _do(k32, h):
        if (ct := _ctime(k32, h)) is None: return
        sz = 1024
        need = w.ULONG(0)
        cmd = ""
        for _ in range(4):
            if (st := _ntq()(h, 60, buf := _CBUF(sz), sz, _BY(need))) == 0:
                if (us := UNICODE_STRING.from_buffer_copy(buf.raw[:_CSZ(UNICODE_STRING)])).Buffer and us.Length: cmd = ctypes.wstring_at(us.Buffer, us.Length // 2)
                break
            if st in (0xC0000004, 0xC0000023, 0x80000005) and need.value > sz: sz = need.value + 16
            else: break
        return {"pid": pid, "create_time_100ns": ct, "cmdline": cmd, "argv": split_cmdline(cmd)}
    return _with_proc(pid, 0x1000, _do)


def process_create_time_100ns(pid): return _with_proc(pid, 0x1000, _ctime)


def win32_proc_cwd_env(pid, env_allowlist=()):
    if _CSZ(_VP) != 8: return None, {}
    allow = {str(k).upper() for k in (env_allowlist or ())}
    def _do(k32, h):
        if _ntq()(h, 0, _BY(pbi := _PBI()), _CSZ(pbi), None) or not pbi.peb: return None, {}
        rpm = _a1(k32, "ReadProcessMemory:B H V V Z PZ")
        rd = lambda a, n: b.raw[: g.value] if a and n and rpm(h, a, b := _CBUF(n), n, _BY(g := _SZ(0))) else b""
        u = lambda a: int.from_bytes(rd(a, 8), "little")
        if not (pp := u(pbi.peb + 0x20)): return None, {}
        dec = lambda b: b.decode("utf-16-le", "ignore")
        env_out = {}
        if allow and (ep := u(pp + 0x80)):
            lim = min(u(pp + 0x3F0) or 65536, 65536)
            raw = b""
            for off in range(0, lim, 4096):
                if not (ch := rd(ep + off, min(4096, lim - off))): break
                raw += ch
                if b"\x00\x00\x00\x00" in ch: break
            env_out = {k: v for row in dec(raw[: len(raw) & ~1]).split("\x00\x00", 1)[0].split("\x00")
                       for k, eq, v in (row.partition("="),) if eq and k.upper() in allow}
        return dec(rd(u(pp + 0x40), min(u(pp + 0x38) & 0xFFFF, 4096))).rstrip("\x00") or None, env_out
    return _with_proc(pid, 0x0410, _do, (None, {}))


@_nt_safe(dict)
def _toolhelp_ppid_map():
    sn, f1, f2 = apis(k32 := dll("kernel32"), "CreateToolhelp32Snapshot:H D D,Process32FirstW:B H V,Process32NextW:B H V")
    if not (sh := sn(2, 0)) or sh == _INVALID: return {}
    try:
        out = {}
        ok = f1(sh, _BY(e := _PE32W(sz=_CSZ(_PE32W))))
        while ok:
            out[e.pid] = (e.ppid, e.exe)
            ok = f2(sh, _BY(e))
        return out
    finally: _close(k32, sh)


def process_tree_pids(root_pid):
    if (rct := process_create_time_100ns(root_pid)) is None: return {}
    kids = {}
    tree = {root_pid: rct}
    q = [(root_pid, rct)]
    for p, (pp, _) in _toolhelp_ppid_map().items(): kids.setdefault(pp, []).append(p)
    for p, pct in q:
        for cp in kids.get(p, ()):
            if cp not in tree and (cct := process_create_time_100ns(cp)) is not None and cct >= pct:
                tree[cp] = cct
                q.append((cp, cct))
    return tree


def parent_pid_verified(child_pid):
    if (cct := process_create_time_100ns(child_pid)) is None or not (info := _toolhelp_ppid_map().get(child_pid)): return None
    return info[0] if info[0] > 4 and (pct := process_create_time_100ns(info[0])) is not None and pct <= cct else None


@_nt_safe(0)
def send_tree_wm_close(pids):
    if not (want := {p for p in (pids or ()) if type(p) is int and p > 0}): return 0
    gtpid, post_m = apis(u32 := dll("user32"), "GetWindowThreadProcessId:D H P,PostMessageW:B H U Z Z")
    sent = 0
    def _cb(hwnd, _lp):
        nonlocal sent
        gtpid(hwnd, _BY(p := _DW(0)))
        if p.value in want and post_m(hwnd, 0x0010, 0, 0): sent += 1
        return True
    api(u32, "EnumWindows", w.BOOL, _WND_CB, _VP)(_WND_CB(_cb), None)
    return sent


@_nt_safe(False)
def send_ctrl_break(pid): return False if _bad_pid(pid) else bool(_a1("kernel32", "GenerateConsoleCtrlEvent:B D D")(1, pid))


def terminate_and_wait(pid, create_time_100ns, timeout_ms=10000):
    if _bad_pid(pid): return "UNSUPPORTED"
    err = lambda: "ACCESS_DENIED" if ctypes.get_last_error() == 5 else "GONE"
    try:
        if not (h := _open_proc(k32 := dll("kernel32"), 0x00101001, pid)): return err()
        try:
            if create_time_100ns is not None and (ct := _ctime(k32, h)) != create_time_100ns: return "GONE" if ct is None else "PID_REUSED"
            term_fn, wait_fn = apis(k32, "TerminateProcess:B H U,WaitForSingleObject:D H D")
            if not term_fn(h, 1): return err()
            return "TERMINATED" if wait_fn(h, max(1, int(timeout_ms))) == 0 else "WAIT_TIMEOUT"
        finally: _close(k32, h)
    except _ERR: return "ERROR"


def process_memory_mib(pid):
    return _with_proc(pid, 0x1000, lambda k32, h: (pmc.WorkingSetSize >> 20, pmc.PrivateUsage >> 20)
                      if _a1(k32, "K32GetProcessMemoryInfo:B H V D")(h, _BY(pmc := PROCESS_MEMORY_COUNTERS_EX(cb=_CSZ(PROCESS_MEMORY_COUNTERS_EX))), pmc.cb) else None)


@_nt_safe()
def memory_status_ex():
    return ms if _a1("kernel32", "GlobalMemoryStatusEx:B V")(_BY(ms := MEMORYSTATUSEX(dwLength=_CSZ(MEMORYSTATUSEX)))) else None


def global_memory_mib():
    return (ms.ullAvailPhys >> 20, ms.ullAvailPageFile >> 20) if (ms := memory_status_ex()) is not None else None


def _luid_pair(l):
    try: p = (l.high, l.low) if isinstance(l, LUID) else (l["high"], l["low"]) if isinstance(l, dict) else (l[0], l[1]) if isinstance(l, (tuple, list)) else None
    except (KeyError, IndexError): return
    return None if not p or any(type(x) is bool for x in p) else (int(p[0]) & 0xFFFFFFFF, int(p[1]) & 0xFFFFFFFF)


def _luid_tag(luid):
    return f"luid_0x{p[0]:08x}_0x{p[1]:08x}_" if (p := _luid_pair(luid)) else ""


_LAST_PDH_OK = True


def _pdh_collect(paths):
    global _LAST_PDH_OK
    open_q, add_c, collect, get_arr, close_q = apis(
        "pdh", "PdhOpenQueryW:L S V PH,PdhAddEnglishCounterW:L H S V PH,PdhCollectQueryData:L H,PdhGetFormattedCounterArrayW:L H D P P V,PdhCloseQuery:L H",
    )
    if open_q(None, None, _BY(q := _HD())): return _pdh_fail()
    try:
        cs = []
        for p in paths:
            if add_c(q, p, None, _BY(c := _HD())): return _pdh_fail()
            cs.append(c)
        if collect(q): return _pdh_fail()
        out = []
        for c in cs:
            get_arr(c, 0x400, _BY(sz := _DW(0)), _BY(cnt := _DW(0)), None)
            out.append([(it.name or "", it.v.val) for it in (_PdhItem * cnt.value).from_buffer(buf) if it.v.status in (0, 1)]
                       if sz.value and cnt.value and not get_arr(c, 0x400, _BY(sz), _BY(cnt), buf := _CBUF(sz.value)) else [])
        _LAST_PDH_OK = True
        return out
    finally: close_q(q)


@_nt_safe()
def pdh_gpu_vram_used_bytes(adapter_luid=None):
    ltag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
    if (adapter_luid is not None and not ltag) or not (rows := _pdh_collect((r"\GPU Adapter Memory(*)\Dedicated Usage",))): return
    tag = f"{ltag}phys_" if ltag else ""
    vals = [max(0, v) for nm, v in rows[0] if not tag or tag in nm.lower()]
    return sum(vals) if tag and vals else (max(vals) if vals else None)


def pdh_gpu_vram_used_mib(adapter_luid=None):
    return used >> 20 if (used := pdh_gpu_vram_used_bytes(adapter_luid)) is not None else None


def pdh_pid_vram_mib(pids, adapter_luid=None):
    global _LAST_PDH_OK
    want = {p for p in (pids or ()) if type(p) is int and p > 0}
    if not _nt() or not want:
        _LAST_PDH_OK = _nt()
        return {}
    try:
        tag = _luid_tag(adapter_luid) if adapter_luid is not None else ""
        if (adapter_luid is not None and not tag) or (rows := _pdh_collect((
                r"\GPU Process Memory(pid_*)\Dedicated Usage", r"\GPU Process Memory(pid_*)\Shared Usage"))) is None: return _pdh_fail({})
        _LAST_PDH_OK = True
        ded = {}
        shr = {}
        for pairs, tgt in zip(rows, (ded, shr)):
            for nm, v in pairs:
                low = nm.lower()
                if (not tag or tag in low) and (m := _PID_RE.match(low)) and (pid := int(m.group(1))) in want:
                    tgt[pid] = tgt.get(pid, 0) + max(0, v)
        return {p: (ded.get(p, 0) >> 20, shr.get(p, 0) >> 20) for p in ded.keys() | shr.keys()}
    except _ERR: return _pdh_fail({})


_DXGI_KEYS = "luid dedicated_mib shared_mib local_budget_mib local_usage_mib nonlocal_budget_mib nonlocal_usage_mib uma".split()


@_nt_safe()
def dxgi_adapter_memory_detail(adapter_luid=None):
    want = _luid_pair(adapter_luid) if adapter_luid is not None else None
    if adapter_luid is not None and not want: return
    fac = _VP()
    i_a3 = guid_from_str(IID_DXGI_ADAPTER3)
    if _a1("dxgi", "CreateDXGIFactory1:L V PV")(_BY(guid_from_str(IID_DXGI_FACTORY1)), _BY(fac)) < 0 or not fac.value: return
    best = None
    q4 = ctypes.c_ulonglong * 4
    try:
        enum1 = _com(fac, 12, w.UINT, _PT(_VP))
        idx = 0
        while enum1(fac, idx, _BY(ad1 := _VP())) >= 0 and ad1.value:
            idx += 1
            ad3 = _VP()
            try:
                if _com(ad1, 10, _VP)(ad1, _BY(d := _AdapterDesc1())) < 0 or d.vendor == 0x1414 or (d.flags & 2): continue
                lp = _luid_pair(d.luid)
                if (want and lp != want) or _com(ad1, 0, _VP, _PT(_VP))(ad1, _BY(i_a3), _BY(ad3)) < 0 or not ad3.value: continue
                qvm = _com(ad3, 14, w.UINT, ctypes.c_int, _VP)
                if qvm(ad3, 0, 0, _BY(loc := q4())) < 0: continue
                nl = nloc if qvm(ad3, 0, 1, _BY(nloc := q4())) >= 0 else (0, 0)
                key = (d.vram, 2 if d.vendor == 0x10DE else int(d.vendor == 0x1002), d.vendor, d.device)
                if not best or key > best[0]:
                    best = (key, dict(zip(_DXGI_KEYS, (
                        lp, *(v >> 20 for v in (d.vram, d.shared, loc[0], loc[1], nl[0], nl[1])),
                        d.vram < 536870912 or (d.vram < loc[0] and d.shared >= 4294967296),
                    ))))
            finally:
                _com_release(ad3)
                _com_release(ad1)
    finally: _com_release(fac)
    return best[1] if best else None


def dxgi_adapter_info(adapter_luid=None):
    return (m["local_budget_mib"], m["local_usage_mib"]) if (m := dxgi_adapter_memory_detail(adapter_luid)) else None


def _nt_path(path, *, allow_root=False):
    s = os.path.abspath(str(path))
    drv, tail = os.path.splitdrive(s)
    if not tail.strip("\\/"):
        if not allow_root: return
        s = f"{drv}\\" if drv else s
    else: s = s.rstrip("\\/")
    if not _nt() or s.startswith("\\\\?\\") or len(s) < 248: return s
    return ("\\\\?\\UNC\\" + s[2:]) if s.startswith("\\\\") else ("\\\\?\\" + s)


@_nt_safe(0)
def reparse_tag(path):
    if not (target := _nt_path(path)): return 0
    find, close = apis("kernel32", "FindFirstFileW:V S V,FindClose:I V")
    phcm = None
    prev = -1
    try: prev = (phcm := _a1("ntdll", "RtlSetThreadPlaceholderCompatibilityMode:CB CB"))(2)
    except _ERR: pass
    try:
        if (h := find(target, _BY(data := struct_t("_FindDataW", "dw:U*11,name:WC*274")()))) in (None, _INVALID): return 0
        try: return data.dw[9] if data.dw[0] & 0x400 else 0
        finally: close(h)
    finally:
        if phcm is not None and prev >= 0: phcm(prev)


@_nt_safe()
def cf_placeholder_partial(attrs, tag):
    a = int(attrs) | (0x400 if (int(tag) & 0xFFFF0FFF) == 0x9000001A else 0)
    st = _a1("cldapi", "CfGetPlaceholderStateFromAttributeTag:D D D")(a, int(tag))
    return None if st == 0xFFFFFFFF else bool((st & 0x30) or (a & 0x441000))


_ADV_KS = "advanced_color_supported advanced_color_enabled wide_color_enforced advanced_color_force_disabled hdr10_active bits_per_channel".split()


@_nt_safe()
def enum_display_settings(device_name=None):
    if not _a1("user32", "EnumDisplaySettingsW:B S D V")(device_name, 0xFFFFFFFF, _BY(dm := _DEVMODEW(sz=_CSZ(_DEVMODEW)))) or not dm.w or not dm.h: return
    return {"width": dm.w, "height": dm.h, "refresh_hz": dm.hz, "bits_per_pel": dm.bits}


def display_advanced_color_info(adapter_luid, target_id, *, info_fn=None, use_v2=None):
    if not _nt() and info_fn is None: return
    try:
        if (pair := _luid_pair(adapter_luid)) is None: return
        luid = LUID(low=pair[1], high=ctypes.c_long(pair[0]).value)
        fn = info_fn or _a1("user32", "DisplayConfigGetDeviceInfo:L V")
        req_m = lambda cls, tp: cls(type=tp, size=_CSZ(cls), luid=luid, id=int(target_id))
        if use_v2 is True or (use_v2 is None and info_fn is None and _nt()):
            if fn(_BY(r2 := req_m(_ADV_COLOR_INFO2, 15))) == 0:
                m = r2.mode
                return {**dict(zip(_ADV_KS, (bool(r2.val & 1), m in (1, 2), m == 1, False, m == 2, r2.bpc))), "active_color_mode": m}
            if use_v2 is True: return
        if fn(_BY(req := req_m(_ADV_COLOR_INFO, 9))) != 0: return
        v = req.val
        return dict(zip(_ADV_KS, (bool(v & 1), en := bool(v & 2), wide := bool(v & 4), bool(v & 8), en and not wide, req.bpc)))
    except _ERR: return


def cf_hydrate_placeholder(path, *, timeout_s=30.0):
    target = _nt_path(path) or str(path)
    out = {"ok": False, "method": "none", "error": None}
    def _work():
        if _nt():
            try:
                if h := _open_file(k32 := dll("kernel32"), target, 0x80000000):
                    try:
                        if _a1("cldapi", "CfHydratePlaceholder:L H I64 I64 D V")(h, 0, -1, 0, None) >= 0:
                            out.update(ok=True, method="cfapi")
                            return
                    finally: _close(k32, h)
            except _ERR: pass
        try:
            with open(target, "rb") as fh:
                while fh.read(65536): pass
            out.update(ok=True, method="read")
        except OSError as exc: out["error"] = f"WinError {getattr(exc, 'winerror', None)}: {exc}"
    (th := __import__("threading").Thread(target=_work, daemon=True)).start()
    th.join(max(0.05, float(timeout_s)))
    return {"ok": False, "method": "timeout", "error": f"HYDRATE_TIMEOUT:{timeout_s}s"} if th.is_alive() else out
