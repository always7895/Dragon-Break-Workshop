import ctypes
from ctypes import wintypes as w
from modops_shared import use_shared
use_shared(globals())
from modops_win32 import GUID, LUID, _com, _com_release as _release, api as _api, apis as _apis, enum_display_settings as _enum_disp, guid_from_str as _guid, struct_t as _st
_HW = load_consts(globals(), 'hardware')
VENDORS = {int(k): v for k, v in vit(_HW, 'vendors')}
UPSCALE = {k: tuple(v) for k, v in vit(_HW, 'upscale')}
TUNE_FG_MIN_HZ = FG_MIN_HZ

def vrr_frame_cap(refresh, fg):
    return max(1, refresh // 2 - 3 if fg else refresh - (5 if refresh >= 200 else 3))

def cpu_isa():
    try:
        fn = _api('kernel32', 'IsProcessorFeaturePresent', w.BOOL, w.DWORD)
        xstate = _api(k32, 'GetEnabledXStateFeatures', _cu64)() if hasattr((k32 := __import__('modops_win32').dll('kernel32')),
            'GetEnabledXStateFeatures') else 231
        return 'avx512' if xstate & 224 == 224 and fn(41) else 'avx2' if xstate & 4 == 4 and fn(40) else 'avx' if xstate & 4 == 4 and fn(39) else 'none'
    except _E_AO:
        return 'avx'
NON_RT_RANGES = _QT14
SIZE_LADDER = m_tup(tuple, _HW['size_ladder'])
ASPECTS = m_tup(tuple, _HW['aspects'])

class HardwareError(RuntimeError):
    pass
ADAPTER_DESC3 = _st('ADAPTER_DESC3',
    'desc:WC*128,vendor:U,device:U,subsys:U,rev:U,vram:Z,sysmem:Z,shared:Z,luid:LUID,flags:U,gfx_preempt:I,compute_preempt:I')
OUTPUT_DESC1 = _st('OUTPUT_DESC1',
    'name:WC*32,rect:RECT,attached:B,rotation:I,monitor:HMON,bits:U,color_space:I,primaries:F32*8,min_lum:F32,max_lum:F32,max_full_frame_lum:F32')
PATH_INFO = _st('PATH_INFO',
    'src_luid:LUID,src_id:U,src_mode:U,src_flags:U,tgt_luid:LUID,tgt_id:U,tgt_mode:U,tech:U,rotation:U,scaling:U,hz_num:U,hz_den:U,scan:U,available:B,tgt_flags:U,flags:U')
DEVICE_INFO = _st('DEVICE_INFO', 'type:U,size:U,luid:LUID,id:U,payload:U8*64')
MEMORY_STATUS = _st('MEMORY_STATUS', 'length:D,load:D,total_phys:U64,q0:U64,q1:U64,q2:U64,q3:U64,q4:U64,q5:U64')

def vram_gib(size):
    return round(size / GIB)

def vram_class_gib(size):
    gb = (size or 0) / GIB
    for floor, cls in _VRAM_FLOORS:
        if gb >= floor:
            return cls
    return round(gb)

def usable_tex_vram_gb(size):
    return r2(max(0.0, gb - max(0.75, min(2.0, 0.12 * gb)))) if (gb := ((size or 0) / GIB)) > 0 else 0.0

def clamp_edid_luminance(peak_nits, sdr_white_nits=None):

    def _c(v, d):
        return d if (x := (float(v) if is_int(v) or isinstance(v, float) else 0.0)) <= 0 or x >= 1499 else r1(x)
    return (_c(peak_nits, 800.0), _c(sdr_white_nits, 200.0))

def memory_status():
    return ms if _api('kernel32', 'GlobalMemoryStatusEx', w.BOOL, _cptr(MEMORY_STATUS))(_byref((ms := MEMORY_STATUS(length=_csz(MEMORY_STATUS))))) else None

def _pwr():
    try: return s[0] if _apis('kernel32', 'GetSystemPowerStatus:B V')[0]((s := (w.DWORD * 3)())) else None
    except _E_AO: return

def has_battery():
    return (v := _pwr()) is not None and v >> 8 & 255 != 128

def session_of(pid):
    try: return int(found.value) if _apis('kernel32', 'ProcessIdToSessionId:B D P')[0](pid, _byref((found := w.DWORD()))) else None
    except _E_AO: return

def screen_taken():
    try: return _apis('shell32', 'SHQueryUserNotificationState:L PI')[0](_byref((state := _cint()))) == 0 and state.value in _QT13
    except _E_AO: return False

def gamepad_used():
    try:
        pad = (ctypes.c_uint8 * 16)()
        xget = _apis('xinput1_4', 'XInputGetState:D D V')[0]

        def here(i):
            return not xget(i, pad)
        pads = lflt(here, range(4))
        return any((here(i) and (any(pad[4:6]) or max(pad[6:8]) > 60 or any((abs(int.from_bytes(bytes(pad[k:k + 2]), 'little',
                signed=True)) > 12000 for k in _QT12))) or time.sleep(0.1) for _ in range(10) for i in pads))
    except _E_AO:
        return False

def on_battery():
    return (v := _pwr()) is not None and not v & 255

def dxgi_vrr_fallback(*, backend=None, reg_reader=None):
    if not_nt() and backend is None:
        return
    try:
        if vnin((gpu := select_primary_gpu(list((b := (backend or DxgiDisplayBackend())).enum_high_perf_adapters()))), 'vendor', _QT11):
            return
        if (tearing := (b.supports_tearing() if hasattr(b, 'supports_tearing') else True)) is False:
            return False
        if (hz := gi0(probe_hdr_display(gpu['luid'], backend=b), 'refresh_hz')) >= 120 and tearing is True:
            return True
        reader = reg_reader or (ga(backend, 'reg_read') if backend is not None else _reg_read)
        if hz > 60 and tearing is True and (reader is not None):
            if is_text((val := try_or(lambda: reader('HKCU', AUTOHDR_KEY, AUTOHDR_GLOBAL), '', Exception))) and _QR100.search(val):
                return True
        return
    except (AttributeError, OSError, TypeError, ValueError, HardwareError):
        return

def nvapi_vrr(*, backend=None):

    def call(fid, *args):
        return ctypes.CFUNCTYPE(_cint, *map(type, args))(fn)(*args) if (fn := query(fid)) else -1
    try:
        query = ctypes.CDLL('nvapi64.dll').nvapi_QueryInterface
        query.restype = ctypes.c_void_p
        query.argtypes = [w.UINT]
        display = w.UINT()
        info = (w.UINT * 6)(24 | 1 << 16)
        if not (call(22079528) or call(513641009, ctypes.pointer(display)) or call(3750746711, display, ctypes.pointer(info))):
            return info[1] & 6 == 6
    except _E_OVTA:
        pass
    return dxgi_vrr_fallback(backend=backend)

def _desc3(ad):
    return d if _com(ad, 18, _cptr(ADAPTER_DESC3))(ad, _byref((d := ADAPTER_DESC3()))) >= 0 else None

class DxgiDisplayBackend:

    def _factory(self):
        fac = _cvp()
        return fac if _api('dxgi', 'CreateDXGIFactory2', _clong, w.UINT, _cptr(GUID), _cptr(_cvp))(0, _byref(_guid(IID_FACTORY6)), _byref(fac)) >= 0 else None

    def _adapters(self):
        if (fac := self._factory()) is None:
            raise HardwareError('DXGI_FACTORY6_UNAVAILABLE')
        enum = _com(fac, 29, w.UINT, _cint, _cptr(GUID), _cptr(_cvp))
        try:
            for i in _icnt():
                ad = _cvp()
                if enum(fac, i, HIGH_PERFORMANCE, _byref(_guid(IID_ADAPTER4)), _byref(ad)) < 0:
                    return
                try:
                    yield (i, ad)
                finally:
                    _release(ad)
        finally:
            _release(fac)

    def enum_high_perf_adapters(self):
        out = []
        for i, ad in self._adapters():
            if (d := _desc3(ad)) is None:
                continue
            umd = ctypes.c_longlong()
            ap_d(out, 'description vendor_id device_id vram_bytes flags luid driver_version order', d.desc, d.vendor, d.device, d.vram, d.flags,
                [d.luid.high, d.luid.low], '.'.join((str(umd.value >> s & 65535) for s in _QT10)) if _com(ad, 9, _cptr(GUID), _cptr(ctypes.c_longlong))(ad,
                _byref(_guid(IID_DXGI_DEVICE)), _byref(umd)) >= 0 else None, i)
        return out

    def query_target_display(self, adapter_luid):
        outs = []
        for _, ad in self._adapters():
            luid = (desc.luid.high, desc.luid.low) if (desc := _desc3(ad)) is not None else None
            for j in _icnt():
                o = _cvp()
                o6 = _cvp()
                if _com(ad, 7, w.UINT, _cptr(_cvp))(ad, j, _byref(o)) < 0:
                    break
                try:
                    d = OUTPUT_DESC1()
                    if _com(o, 0, _cptr(GUID), _cptr(_cvp))(o, _byref(_guid(IID_OUTPUT6)), _byref(o6)) >= 0 and _com(o6, 27, _cptr(OUTPUT_DESC1))(o6,
                        _byref(d)) >= 0 and d.attached:
                        ap(outs, luid, d)
                finally:
                    _release(o6)
                    _release(o)
        if not outs:
            return {}
        luid, d = pick_output(outs, None)
        pw, ph = row[2:4] if lge((row := ccd_row(_ccd(), luid, d.name)), 4) else _QT101
        adv_en, wide_enf = row[4:6] if lge(row, 6) else _QT4043
        hz = row[0]
        if not (pw and ph and hz):
            eds = _enum_disp(d.name) or {}
            pw = pw or g0(eds, 'width')
            ph = ph or g0(eds, 'height')
            hz = hz or g0(eds, 'refresh_hz')
        res = mk('width height refresh_hz color_space max_luminance sdr_white_raw device', pw or d.rect.right - d.rect.left, ph
            or d.rect.bottom - d.rect.top, hz, d.color_space, r1(d.max_lum), row[1], d.name)
        if adv_en is not None:
            upd_k(res, 'advanced_color_enabled wide_color_enforced', bool(adv_en), bool(wide_enf))
        return res

    def supports_tearing(self):
        if (fac := self._factory()) is None:
            return
        allow = w.BOOL()
        try:
            return bool(allow.value) if _com(fac, 28, w.UINT, _cvp, w.UINT)(fac, 0, _byref(allow), _csz(allow)) >= 0 else None
        finally:
            _release(fac)

    def system_memory_bytes(self):
        return gaf(memory_status(), 'total_phys')

    def _storage(self, path, prop):
        drive = _ospath_splitdrive(_op_abs(path))[0]
        create, ioctl, close_h = _apis('kernel32', 'CreateFileW:H S D D V D D H,DeviceIoControl:B H D V D V D P V,CloseHandle:B H')
        if (handle := (create('\\\\.\\' + drive, 0, 3, None, 3, 0, None) if drive else None)) in (None, w.HANDLE(-1).value):
            return b''
        out = _csb(1024)
        n = w.DWORD()
        try:
            ok = ioctl(handle, 2954240, (w.DWORD * 3)(prop, 0, 0), 12, out, 1024, _byref(n), None)
        finally:
            close_h(handle)
        return out.raw[:n.value] if ok else b''

    def storage_is_hdd(self, path):
        return bool(raw[8]) if lge((raw := self._storage(path, 7)), 9) else None

    def drives(self):
        rows = []
        fs = _cub(32)
        volume, dtype = _apis('kernel32', 'GetVolumeInformationW:B S V V V V V W D,GetDriveTypeW:U S')
        for root in (f'{c}:\\' for c in 'CDEFGHIJKLMNOPQRSTUVWXYZAB'):
            if dtype(root) == 3 and volume(root, None, None, None, None, None, fs, 32) and fs.value == 'NTFS' and self._storage(root, 0)[28:29] != b'\x07':
                ap_d(rows, 'drive free_gib hdd', root[:2], shutil.disk_usage(root).free / GIB, self.storage_is_hdd(root))
        return rows

    def autohdr_enabled(self, game_exe=None):
        return read_autohdr(game_exe)

def read_autohdr(game_exe=None, *, values=None):
    if values is None:
        import winreg
        values = {}
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOHDR_KEY) as key:
                for i in _icnt():
                    name, value, _ = winreg.EnumValue(key, i)
                    values[cf(name)] = str(value)
        except OSError:
            pass
    glob_val = values.get(cf(AUTOHDR_GLOBAL))
    m = _AUTOHDR_TOKEN_RE.search((app_val := values.get(cfo(game_exe))) or '') or _AUTOHDR_TOKEN_RE.search(glob_val or '')
    return None if app_val is None and glob_val is None else bool(m and vi(m, 1) & 1)

def auto_hdr_policy(display, *, cs_hdr, autohdr):
    return {'status': 'SDR_DESKTOP', 'action': None} if ng(display, 'hdr_active') else {'status': 'AUTOHDR_UNVERIFIED' if autohdr is None
            else 'CONFLICT' if cs_hdr and autohdr else 'CS_HDR' if cs_hdr else 'AUTOHDR' if autohdr else 'HDR_PASSTHROUGH',
            'action': 'DISABLE_AUTOHDR_FOR_SKYRIMSE' if cs_hdr and (autohdr is None or autohdr) else None}

def pick_output(outs, adapter_luid):
    return min([o for o in outs if adapter_luid is not None and veq(o, 0, tuple(adapter_luid))] or outs, key=lambda o: (o[1].rect.left,
        o[1].rect.top) != _QT101)

def ccd_row(ccd, luid, name):
    return ccd[tuple(luid), name] if luid is not None and (tuple(luid), name) in ccd else next((row for (_, n), row in ccd.items() if n == name), _QT9)

def _ccd(*, sizes=None, query=None, info=None):
    pu = _cptr(w.UINT)
    sizes = sizes or _api('user32', 'GetDisplayConfigBufferSizes', _clong, w.UINT, pu, pu)
    query = query or _api('user32', 'QueryDisplayConfig', _clong, w.UINT, pu, _cptr(PATH_INFO), pu, _cvp, _cvp)
    for _ in range(CCD_ATTEMPTS):
        np = w.UINT()
        nm = w.UINT()
        if sizes(2, _byref(np), _byref(nm)):
            return {}
        paths = (PATH_INFO * np.value)()
        modes = (ctypes.c_ubyte * (64 * nm.value))()
        if (rc := query(2, _byref(np), paths, _byref(nm), modes, None)) != ERROR_INSUFFICIENT_BUFFER:
            break
    if rc:
        return {}
    live_info = info is None
    info = info or _api('user32', 'DisplayConfigGetDeviceInfo', _clong, _cptr(DEVICE_INFO))
    buf = bytes(modes)
    out = {}

    def di(t, sz, l, i):
        return d if not info(_byref((d := DEVICE_INFO(type=t, size=sz, luid=l, id=i)))) else None
    for p in paths[:np.value]:
        if (src := di(1, 84, p.src_luid, p.src_id)) is None:
            continue
        white = u32(sdr.payload) if (sdr := di(11, 24, p.tgt_luid, p.tgt_id)) else 0
        adv_en = wide_enf = None
        if (adv2 := di(15, 36, p.tgt_luid, p.tgt_id)) and (u32(adv2.payload, 8) or (live_info and is_nt())):
            adv_en = (mode := u32(adv2.payload, 12)) in _QT4042
            wide_enf = mode == 1
        elif (adv := di(9, 32, p.tgt_luid, p.tgt_id)):
            adv_en = bool((flags := u32(adv.payload)) & 2)
            wide_enf = bool(flags & 4)
        off = 64 * p.src_mode
        out[(p.src_luid.high, p.src_luid.low), bytes(src.payload).decode('utf-16-le').split('\x00')[0]] = (round(p.hz_num / p.hz_den) if p.hz_den else 0,
                white, u32(buf, off + 16) if (src_mode := (p.src_mode < nm.value and u32(buf, off) == 1)) else 0, u32(buf, off + 20) if src_mode else 0,
                adv_en, wide_enf)
    return out

def probe_dxgi_adapters(*, backend=None):
    return list((backend or DxgiDisplayBackend()).enum_high_perf_adapters())

def pdh_dedicated_vram_bytes(luid=None):
    return __import__('modops_win32').pdh_gpu_vram_used_bytes(luid)

def query_dxgi_vram_usage(*, backend=None):
    if not_nt() and backend is None:
        return
    best = None
    try:
        for _, ad in (backend or DxgiDisplayBackend())._adapters():
            if (d := _desc3(ad)) is None or d.vendor == SOFTWARE_VENDOR or d.flags & FLAG3_SOFTWARE:
                continue
            info = (_cu64 * 4)()
            key = (d.vram, d.vendor, d.device, (d.luid.high, d.luid.low))
            if _com(ad, 14, w.UINT, _cint, _cptr(_cu64 * 4))(ad, 0, 0, _byref(info)) >= 0 and (best is None or key > best[0]):
                best = (key, max(0, d.vram - used) if (used := (pdh_dedicated_vram_bytes([d.luid.high,
                    d.luid.low]) if backend is None else None)) is not None else max(0, info[0] - info[1]), max(d.vram, info[0]))
    except (OSError, ValueError, HardwareError):
        return
    return best and best[1:]

def has_rt_cores(a):
    return (vge(a, 'rt_tier', D3D12_RAYTRACING_TIER_1_0) if gok(a, 'rt_tier')
        else (dev := g0(a, 'device_id')) >= RTX_MIN_DEVICE and nany((lo <= dev <= hi for lo, hi in NON_RT_RANGES))
        and nrx(_QR102, gs(a, 'description')))

def select_primary_gpu(adapters, *, proxy_report=None):
    if not (hw := [a for a in adapters if vne(a, 'vendor_id', SOFTWARE_VENDOR) and (not g0(a, 'flags') & FLAG3_SOFTWARE)]):
        raise HardwareError('DXGI_NO_HARDWARE_ADAPTER')
    a = max(hw, key=lambda a: (a['vram_bytes'], a['vendor_id'], a['device_id'], tuple(gseq(a, 'luid'))))
    family = vendor if (vendor := VENDORS.get(a['vendor_id'], 'generic')) == 'nvidia' and has_rt_cores(a) or vendor == 'amd' or (vendor == 'intel'
            and vram_gib(a['vram_bytes']) >= INTEL_FG_MIN_GIB) else 'generic'
    conflict = bool(a.get('proxy_conflict') or (proxy_report and geq(proxy_report, 'status', 'FAIL')))
    method, fg = UPSCALE[family]
    if family == 'nvidia' and vlt(a, 'device_id', ADA_MIN_DEVICE):
        fg = 'fsr_fg'
    return mku(a, 'vendor upscale_method fg_family fg_supported proxy_conflict', vendor, method, fg, fg != 'none' and (not conflict), conflict)

def classify_aspect_ratio(width, height):
    r = width / height if width and height else 0.0
    low, name, fov_world, fov_1st, safe = next((a for a in ASPECTS if r >= a[0]), _QT8)
    return mk('aspect ratio fov_world fov_1st safe_zone_x ultrawide_patches', name, round(r, 4), fov_world, fov_1st, safe, low >= 2.05)

def probe_hdr_display(adapter_luid=None, *, backend=None):
    width = g0((raw := ((backend or DxgiDisplayBackend()).query_target_display(adapter_luid) or {})), 'width')
    wide_enf = gb(raw, 'wide_color_enforced')
    return {**mk('width height refresh_hz hdr_supported hdr_active hdr10_active advanced_color_enabled wide_color_enforced sdr_white_nits peak_nits', width,
            (height := g0(raw, 'height')), gi0(raw, 'refresh_hz'), (hdr := (bool(adv_en
            and (not wide_enf)) if (adv_en := raw.get('advanced_color_enabled')) is not None else bool(geq(raw, 'color_space',
            HDR10_COLOR_SPACE) and (not wide_enf)))) or gnum(raw, 'max_luminance') >= 400, hdr, hdr, adv_en, wide_enf,
            r1(white / 1000.0 * 80.0) if (white := gnum(raw, 'sdr_white_raw')) else 203.0 if hdr else 80.0, gor(raw, 'max_luminance',
            1000.0) if hdr else 80.0), **classify_aspect_ratio(width, height)}

_GA_RX = _jl(
    '{"nv":["\\\\bRTX\\\\s*50[5-9]\\\\d\\\\b|\\\\bBlackwell\\\\b","\\\\bRTX\\\\s*40[5-9]\\\\d\\\\b|\\\\bAda\\\\b",'
    '"\\\\bRTX\\\\s*(?:30[5-9]\\\\d|A\\\\d{4})\\\\b|\\\\bAmpere\\\\b","\\\\bRTX\\\\s*20[5-8]\\\\d\\\\b|\\\\bQuadro\\\\s+RTX\\\\b|\\\\bTuring\\\\b"],'
    '"amd":["\\\\bRX\\\\s*90\\\\d0\\\\b","\\\\bRX\\\\s*7\\\\d{3}\\\\b","\\\\bRX\\\\s*6\\\\d{3}\\\\b"]}'
)

def gpu_arch(a):
    desc = gs(a, 'description')
    dev = g0(a, 'device_id')
    if (vendor := (a.get('vendor') or VENDORS.get(a.get('vendor_id'), 'generic'))) == 'nvidia':
        rt = has_rt_cores(a)
        return next((q for q, cond, rx in zip((_QT4041, _QT4040, _QT4039, _QT4038),
            (dev >= 11008, dev >= ADA_MIN_DEVICE and rt, 8704 <= dev < ADA_MIN_DEVICE and rt, bool(dev and rt)), _GA_RX['nv'])
            if cond or _rsearch(rx, desc, _RI)), _QT4037)
    if vendor == 'amd':
        return next((q for q, rx in zip((_QT4036, _QT4035, _QT4034), _GA_RX['amd']) if _rsearch(rx, desc, _RI)), _QT4033)
    return (_QT4032 if _rsearch('\\bArc\\b', desc, _RI) or vram_class_gib(g0(a, 'vram_bytes')) >= INTEL_FG_MIN_GIB
            else _QT4031) if vendor == 'intel' else _QT4030

def hardware_policy(report, *, free_gib=None, scale_cfg=None):
    proxy_rep = gmap((rep := as_dict(report)), 'proxy_report') or gmap(rep, 'proxy')
    gpu = (try_or(lambda: select_primary_gpu(rep['adapters'], proxy_report=proxy_rep), None, HardwareError) if gt_l(rep, 'adapters') else None) or gmap(rep,
            'gpu') or rep
    disp = gmap(rep, 'display') or rep
    sys_info = gmap(rep, 'system') or rep
    vram_gb = vram_class_gib(vram_b) if (vram_b := gi0(gpu, 'vram_bytes')) > 0 else 0
    usable_gb = usable_tex_vram_gb(vram_b)
    ram_gb = ram_b / GIB if (ram_b := gi0(sys_info, 'ram_bytes')) > 0 else (gf0(sys_info, 'ram_gib') or gf0(rep, 'ram_gib'))
    vid = gpu.get('vendor_id')
    vendor = cf(gpu.get('vendor') or VENDORS.get(cf(vid) if is_text(vid) else vid, 'generic'))
    arch, arch_rank = gpu_arch({**gpu, 'vendor': vendor})
    proxy_bad = bool(gpu.get('proxy_conflict') or g2(rep, 'gpu', 'proxy_conflict') or rep.get('proxy_conflict') or geq(proxy_rep, 'status', 'FAIL'))
    hz = gi0(disp, 'refresh_hz')
    aspect = classify_aspect_ratio((w := gi0(disp, 'width')), (h := gi0(disp, 'height')))
    wide_enf = gb(disp, 'wide_color_enforced')
    peak_nits, sdr_nits = clamp_edid_luminance(disp.get('peak_nits'), disp.get('sdr_white_nits')) if (hdr10 := (bool(adv_en
            and (not wide_enf)) if (adv_en := disp.get('advanced_color_enabled')) is not None else bool((disp['hdr10_active'] if gok(disp, 'hdr10_active')
            else disp.get('hdr_active')) and (not wide_enf)))) else _QT4029
    trp_ok = bool(vendor == 'nvidia' and arch_rank >= 4 and (vram_gb >= 12) and (not proxy_bad))
    up_id, up_name, fg_fam = (_QT2000 if arch_rank >= 4 else _QT2001) if vendor == 'nvidia' and arch_rank >= 2 else (2, 'fsr',
            'fsr_fg' if vram_gb >= 6 else 'none') if vendor in _QT4028 else (_QT2002 if arch == 'arc' and vram_gb >= 6
            else _QT2003) if vendor == 'intel' else _QT2004
    fg_on = bool(hz >= FG_MIN_HZ and fg_fam != 'none' and (not proxy_bad) and (vram_gb >= 6))
    vrr = bool(disp['vrr']) if gok(disp, 'vrr') else bool(hz >= 120 and gt1(disp, 'tearing'))
    cap = vrr_frame_cap(hz, fg_on) if hz > 1 and vrr else hz // 2 if hz > 1 and fg_on else hz if hz > 1 else None
    uw_4k = bool(w * h >= UW_4K_PIXELS and vram_gb >= UW_4K_VRAM_GIB)
    hc = (True, h >= 2160 or uw_4k or (not h), h >= 2160 or uw_4k, h <= 1440, 0 < h <= 1080)
    rm = {0: True, 32: not ram_gb or ram_gb >= 27.2, 64: not ram_gb or ram_gb >= 54.4}
    tex, pbr, cs, dyn, g_mode, g_den, pg_hi, mcap, dsz = next((r[3:] for r in _HW_POLICY_TIERS if vram_gb >= r[0] and rm[r[1]] and hc[r[2]]))
    sc = as_dict(scale_cfg)
    if 0 < ram_gb <= 16:
        mcap = min(mcap, gi0(sc, 'low_ram_mod_cap') or 2000)
        pg_hi = False
        if dyn == 'High': dyn = 'Medium'
    if gis(sys_info, 'storage_hdd'):
        mcap = min(mcap, gi0(sc, 'hdd_mod_cap') or 2500)
    if (sc_mc := gi0(sc, 'mod_cap')) > 0: mcap = min(mcap, sc_mc)
    if (sc_ds := gi0(sc, 'default_size')) > 0: dsz = min(dsz, sc_ds) if dsz else sc_ds
    if free_gib is not None and free_gib < (gf0(sc, 'min_free_gib') or 150):
        dsz = 0
    low_v = gf0(sc, 'low_vram_gib') or LOW_VRAM_GIB
    return {**mk('schema vendor arch arch_rank vram_gb usable_tex_vram_gb ram_gb upscale_method upscale_name fg_family fg_enabled trp_eligible trp_enabled trp_suppressed trp_neural_rendering cs_upscaler_enabled upscaler_owner texture_tier pbr_tier cs_preset dyndolod_preset grass_lod_mode grass_lod_density pg_high_mem mod_cap default_size needs_low_vram_pass hdr10_active wide_color_enforced peak_nits sdr_white_nits vrr_active frame_cap refresh_hz width height',
            'modops.hardware-policy.v1', vendor, arch, arch_rank, vram_gb, usable_gb, r1(ram_gb), up_id, up_name, fg_fam, fg_on, trp_ok, trp_ok, not trp_ok,
            bool(trp_ok and hz >= 120), bool(not trp_ok and up_id > 0), 'trp' if trp_ok else 'cs' if up_id > 0 else 'none', tex, pbr, cs, dyn, g_mode, g_den,
            pg_hi, mcap, dsz, bool(tex == '1K' and vram_gb <= low_v), hdr10, wide_enf, peak_nits, sdr_nits, vrr, cap, hz, w, h), **aspect}

def policy_for_ctx(ctx, *, hardware=None, free_gib=None, scale_cfg=None):
    if (no_ov := (hardware is None and free_gib is None and (scale_cfg is None))) and is_dict((cached := ga(ctx, '_hw_policy'))):
        return dict(cached)
    rep = hardware if hardware is not None else ((read_json_or(pf(ctx, 'modops-hardware-report.json'), None) if ga(ctx, 'profile_dir') else None)
            or try_or(lambda: build_hardware_report(ctx, write=False), {}, Exception))
    pol = hardware_policy(rep, free_gib=free_gib, scale_cfg=scale_cfg)
    if no_ov and rep and ctx is not None: try_or(lambda: setattr(ctx, '_hw_policy', dict(pol)), None, Exception)
    return dict(pol)

def entry_hardware_eligible(entry, policy):
    return True if not (req := (gmap(entry, 'hardware_requires') or gmap(entry, 'requires_hardware'))) or ndict(policy) else nany((req.get(k) and ng(policy,
            k) for k in ('trp_eligible', 'ultrawide_patches', 'hdr10_active'))) and ((vmin := req.get('vram_min_gib')) is None or gnum(policy,
            'vram_gb') >= vmin)

def recommend_tiers(gpu_info, display_info, ram_bytes, *, scale_cfg, storage_hdd=None):
    tiers = scale_cfg['texture_tiers']
    vram = vram_gib(gpu_info['vram_bytes'])
    pixels = gnum(display_info, 'width') * (height := gnum(display_info, 'height'))

    def fits(t):
        return vram >= sub2(tiers, t, 'min_vram_gib') and (height >= g0(tiers[t], 'min_display_height') or (t == '4K' and pixels >= UW_4K_PIXELS
                and (vram >= UW_4K_VRAM_GIB)))
    texture = '4K' if fits('4K') else '2K' if fits('2K') else '1K'
    caps = [r for r, hit in (('RAM_16GIB_OR_LESS', ram_bytes <= 16 * GIB), ('HDD_STORAGE', storage_hdd is True), ('VRAM_BELOW_8GIB', vram < LOW_VRAM_GIB),
            ('VRAM_BELOW_6GIB', vram < 6)) if hit]
    return mk('texture_tier needs_low_vram_pass recommended_max_tier tier_caps', texture, texture == '1K' and vram <= scale_cfg.get('low_vram_gib',
            LOW_VRAM_GIB), min((TIER_CAPS[r] for r in caps), default=None), caps)

def graphics_preset(vram, display):
    fit = vram * min(1, 8294400 / max(1, gnum(display, 'width') * gnum(display, 'height')))
    return next((name for name, need in _QT7 if fit >= need))

def pc_facts(*, backend=None):
    b = backend or DxgiDisplayBackend()
    gpu = try_or(lambda: select_primary_gpu(probe_dxgi_adapters(backend=b)), None, HardwareError)
    native = _reg_read('HKLM', 'SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment', 'PROCESSOR_ARCHITECTURE')
    return mk('ram_gib gpu cpu_isa display drives build arm64 on_battery audio', b.system_memory_bytes() / GIB, gpu, cpu_isa(),
        probe_hdr_display(gpu['luid'], backend=b) if gpu else {}, b.drives(), sys.getwindowsversion().build, native == 'ARM64', on_battery(),
        try_or(lambda: __import__('modops_audio').probe_default_audio_format()['code'], 'UNKNOWN', Exception))

def best_drive(drives, need=sub2(SIZE_LADDER, 0, 3)):
    return max(drives, key=lambda d: (vge(d, 'free_gib', need), d['hdd'] is not True, d['free_gib']), default=None)

def plan_pc(pc, *, scale_cfg, free_gib=None):
    if pc.get("arm64"): return {"refuse": say("pc", "arm")}
    if (build := pc["build"]) < MIN_WINDOWS_BUILD: return {"refuse": say("pc", "windows", build)}
    if not (gpu := pc.get("gpu")): return {"refuse": say("pc", "vram", sub2(SIZE_LADDER, -1, 2))}
    ram = pc["ram_gib"]
    vram = vram_gib(gpu["vram_bytes"])
    # 0.85: firmware and integrated graphics keep a share of the RAM
    if (size := nx((n for n, r, v, d in SIZE_LADDER if ram >= r * 0.85 and vram >= v and (free_gib is None or free_gib >= d)))) is None:
        _, least_r, least_v, disk = SIZE_LADDER[-1]
        return ({"refuse": say("pc", "ram_short", f"{ram:.0f}", least_r)}) if (ram < least_r * 0.85) else (({"refuse": say("pc", "vram",
                least_v)}) if (vram < least_v) else ({"refuse": say("pc", "disk_short", f"{(free_gib or 0):.0f}", disk)}))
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
    key = 'SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}'
    try:
        subs = ('{}\\{:04d}'.format(key, i) for i in range(16))
        found = next((d for sub in subs if _reg_read('HKLM', sub, 'DriverVersion') == version and (d := _reg_read('HKLM', sub, 'DriverDate'))))
    except (ImportError, OSError, StopIteration):
        return {}
    month, day, year = map(int, found.split('-'))
    return {'date': '{}-{:02d}-{:02d}'.format(year, month, day), 'old': ((today or _date_cls.today()) - _date_cls(year, month, day)).days > 365}

def _game_exe(ctx):
    return ga(ctx, 'game_exe') or (ga(ctx, 'game') and gm(ctx, 'SkyrimSE.exe'))

def build_hardware_report(ctx, *, backend=None, write=True):
    backend = backend or DxgiDisplayBackend()
    gpu = select_primary_gpu((adapters := probe_dxgi_adapters(backend=backend)), proxy_report=ga(ctx, 'proxy_report'))
    display = probe_hdr_display(gpu['luid'], backend=backend)
    disk = ga(ctx, 'mo2') or ga(ctx, 'profile_dir') or ctx.game
    ram = backend.system_memory_bytes()
    free = shutil.disk_usage(disk).free
    hdd = backend.storage_is_hdd(disk) if hasattr(backend, 'storage_is_hdd') else None
    hdr_row = _auto_hdr_row(ctx, _game_exe(ctx), lambda *_: None, display=display, read=getattr(backend, 'autohdr_enabled', lambda _: None))
    gpu = pick_g(gpu, _QT6)
    report = mk('schema fingerprint gpu display system recommendations auto_hdr driver', HARDWARE_SCHEMA, sha256_bytes(_jd([gpu, display],
            sort_keys=True).encode()), gpu, display, mk('ram_bytes nvme_free_bytes storage_hdd hardware_gpus', ram, free, hdd, sum((vin(a, 'vendor_id',
            VENDORS) for a in adapters))), {**recommend_tiers(gpu, display, ram, scale_cfg=read_json(ctx.catalogue)['scale'], storage_hdd=hdd),
            'graphics_preset': graphics_preset(vram_gib(gpu['vram_bytes'] or 0), display)}, {'status': hdr_row['policy'], 'action': hdr_row['action']},
            {'version': gpu['driver_version'], 'url': gmap(read_json_or(REPO_ROOT / 'config/bootstrap-lock.json', {}), 'driver_pages').get(gpu['vendor']),
            **driver_age(gpu['driver_version'])})
    if write:
        write_json(pf(ctx, 'modops-hardware-report.json'), report)
    return report
OS_REGISTRY = {k: tuple(v) for k, v in vit(_HW, 'os_registry')}
OS_REG_WRITABLE = frozenset((OS_REGISTRY[k][:3] for k in _QT2))

def _run(cmd):
    return run_hidden(cmd, timeout=60, text=False)

def _hive(name):
    import winreg
    ban(name not in _QT5, f'unsupported registry hive {name!r}')
    return winreg.HKEY_LOCAL_MACHINE if name == 'HKLM' else winreg.HKEY_CURRENT_USER

def _dword(v):
    return is_int(v) and 0 <= v <= 4294967295

def _reg_read(hive, key, name):
    import winreg
    try:
        with winreg.OpenKey(_hive(hive), key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as h:
            if name is None:
                return [winreg.EnumKey(h, i) for i in range(winreg.QueryInfoKey(h)[0])]
            v, t = winreg.QueryValueEx(h, name)
            return nn(v, b'') if t == winreg.REG_BINARY else v if t in (winreg.REG_DWORD, winreg.REG_SZ) else {'regtype': t}
    except FileNotFoundError:
        return

def _autohdr_writable(hive, key, name):
    return hive == 'HKCU' and key == AUTOHDR_KEY and is_text(name) and lle(name,
        512) and (_AUTOHDR_EXE_RE.fullmatch(name) is not None) and nany((seg in _QT4 for seg in name.split('\\')))

def _sz_ok(v):
    return v is None or (is_text(v) and lle(v, 512) and ('\x00' not in v))

def _merge_tokens(prev, new):
    return ';'.join([*[t for t in (prev or '').split(';') if t.strip() and scf(t.partition('=')[0]) not in map(str.casefold, new)], *(f'{k}={v}' for k,
        v in new.items()), ''])

def _autohdr_off_value(prev):
    return _merge_tokens(prev, {'AutoHDREnable': 2096})

def _reg_write(hive, key, name, value):
    import winreg
    ban(not (sz := (_autohdr_writable(hive, key, name) and _sz_ok(value))) and ((hive, key, name) not in OS_REG_WRITABLE or not (value is None
        or _dword(value))), 'refused registry write {}\\{}\\{}={!r}'.format(hive, key, name, value))
    flags = winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    if value is not None:
        with winreg.CreateKeyEx(_hive(hive), key, 0, flags) as h:
            return winreg.SetValueEx(h, name, 0, winreg.REG_SZ if sz else winreg.REG_DWORD, value)
    try:
        with winreg.OpenKey(_hive(hive), key, 0, flags) as h:
            winreg.DeleteValue(h, name)
    except FileNotFoundError:
        pass

def _out(run, cmd):
    try:
        r = run(cmd)
    except _E_OSUB as exc:
        return (None, str(exc))
    return (r.returncode, j0((v.decode('mbcs' if is_nt() else 'utf-8', 'replace') if is_by(v) else v or '' for v in (r.stdout, r.stderr))))

def _num(rx, text):
    return vi(m, 1) if (m := _rsearch(rx, text)) else None

def _row(current, recommended, ok, **extra):
    return {'current': current, 'recommended': recommended, 'status': 'UNKNOWN' if current is None else 'OPTIMAL' if ok else 'CHANGE', **extra}

def audit_os_optimization(ctx=None, *, runner=None, reg_reader=None, cache_dirs=None, include_mpo=False):
    reg = reg_reader or _reg_read
    checks = {}
    rc, text = _out((run := (runner or _run)), ['fsutil', 'behavior', 'query', 'disablelastaccess'])
    cur = _num('DisableLastAccess\\s*=\\s*(\\d)', text) if not rc else None
    checks['ntfs_last_access'] = _row(cur, 1, cur in _QT104, **{} if cur is not None else {'detail': text.strip()[:200]})
    if (drive := _ospath_splitdrive(text_of(ga(ctx, 'mo2')))[0] or None):
        rc, text = _out(run, ['fsutil', '8dot3name', 'query', drive])
        cur = _num('([01])\\s*[（(]', (text.splitlines() or [''])[0]) if not rc else None
        checks['ntfs_8dot3'] = _row(cur, 1, cur == 1, drive=drive, **{} if cur is not None else {'detail': ('NEEDS_ELEVATION: ' if rc
                else '') + text.strip()[:160]})
    rc, text = _out(run, ['powercfg', '/getactivescheme'])
    cur = (m := (_rsearch(_GUID, text.lower()) if not rc else None)) and m.group()
    schemes = (_out(run, ['powercfg', '/list'])[1] or '').lower()
    checks['power_plan'] = mku(_row(cur, ULTIMATE_PLAN, cur in (ULTIMATE_PLAN, MODOPS_ULTIMATE) or (cur == HIGH_PLAN and ULTIMATE_PLAN not in schemes
            and (MODOPS_ULTIMATE not in schemes))), 'ultimate_upgrade_available modops_scheme_present', cur not in (ULTIMATE_PLAN, MODOPS_ULTIMATE),
            MODOPS_ULTIMATE in schemes)
    if veq(checks['power_plan'], 'status', 'CHANGE') and has_battery():
        upd_k(checks['power_plan'], 'status note', 'ADVISORY', 'laptop: pick High or Ultimate Performance when plugged in')
    for name, (hive, key, value, rec) in OS_REGISTRY.items():
        rec = MPO_OFF if name == 'mpo' and include_mpo else rec
        try:
            cur = reg(hive, key, value)
        except OSError as exc:
            cur = exc
        checks[name] = {'current': None if (bad := (cur is not None and (not _dword(cur)))) else cur, 'recommended': rec,
                'status': 'UNKNOWN' if bad else 'ADVISORY' if rec is None else 'OPTIMAL' if cur == rec else 'CHANGE',
                **({'detail': f'unreadable or not REG_DWORD: {cur}'[:200]} if bad else {})}
    checks['mpo']['note'] = f'OverlayTestMode={MPO_OFF} disables MPO; opt-in (--include-mpo) only when HDR/VRR flicker appears'
    checks['hags']['note'] = 'needed by CS frame generation; turn on Settings > Display > Graphics > Hardware-accelerated GPU scheduling, then reboot'
    rc, text = _out(run, NV_QUERY)
    if llt((cells := ([c.strip() for c in text.splitlines()[0].split(',')] if not rc and text.strip() else [])), 6):
        checks['nvidia'] = {'status': 'ABSENT', 'detail': text.strip()[:200]}
    else:
        cdirs = lflt(isd, ((local := Path(env('LOCALAPPDATA') or Path.home() / 'AppData/Local')) / 'NVIDIA/DXCache',
            local.parent / 'LocalLow/NVIDIA/DXCache', local.parent / 'LocalLow/NVIDIA/PerDriverVersion/DXCache')) if cache_dirs is None else cache_dirs
        total = sum(try_or(lambda q=p: os.path.getsize(q), 0, OSError) for p in __import__('itertools').islice(
            (_op_join(cur, f) for rt in cdirs for cur, _, fs in os.walk(rt) for f in fs), 200000))
        checks['nvidia'] = mk('status gpu driver pstate power_limit_w vram_total_mib vram_used_mib shader_cache_bytes advice', 'ADVISORY', *cells[:3],
            *(float(s) if _QR103.fullmatch(s) else None for s in cells[3:6]), total,
            [f'NVIDIA app: Shader Cache Size {SHADER_CACHE_GIB} GB or Unlimited (2000+ mods, Community Shaders)',
             'Low Latency Mode Off: Community Shaders Reflex handles latency', 'Power management: Prefer maximum performance for SkyrimSE.exe'])
    try:
        devs = [mk('name sample_rate_hz', reg('HKLM', (prop := f'{MMDEV}\\{sub}\\Properties'), PKEY_NAME),
            u32(blob, 12) if is_by((blob := reg('HKLM', prop, PKEY_FORMAT))) and lge(blob, 16) else None)
            for sub in reg('HKLM', MMDEV, None) or () if reg('HKLM', f'{MMDEV}\\{sub}', 'DeviceState') == 1]
        checks['audio'] = mk('status current recommended devices', 'UNKNOWN' if not (rates := [d['sample_rate_hz'] for d in devs if d['sample_rate_hz']])
            else 'OPTIMAL' if max(rates) <= AUDIO_MAX_HZ else 'CHANGE', f'{max(rates)} Hz' if rates else None, f'<= {AUDIO_MAX_HZ} Hz', devs)
    except OSError as exc:
        checks['audio'] = mk('status current recommended detail', 'UNKNOWN', None, f'<= {AUDIO_MAX_HZ} Hz', str(exc)[:200])
    if (exe := _game_exe(ctx)):
        checks['auto_hdr'] = _auto_hdr_row(ctx, exe, reg)
        if gnum(gmap(_saved_report(ctx), 'system'), 'hardware_gpus') > 1:
            checks['gpu_preference'] = _row((cur := (_num('(?i)(?:^|;)\\s*GpuPreference=(\\d+)', sub2(checks, 'auto_hdr', 'value')) or 0)), 2, cur == 2)
    return mk('schema checks summary changes_os', 'modops.os-optimize.v1', checks, dict(Counter((c.get('status') for c in checks.values()))), False)

def _saved_report(ctx):
    return rep if is_dict((rep := read_json_or(Path(ga(ctx, 'profile_dir') or '.', 'modops-hardware-report.json'), {}))) else {}

def _autohdr_vals(reg, exe):
    return {cf(n): v for n in (str(exe), AUTOHDR_GLOBAL) if is_text((v := reg('HKCU', AUTOHDR_KEY, n)))}

def _auto_hdr_row(ctx, exe, reg, *, display=None, read=None):
    values = try_or(lambda: _autohdr_vals(reg, exe), {}, OSError)
    display = display or _saved_report(ctx).get('display')
    on = read(exe) if read else read_autohdr(exe, values=values)
    if (cs_hdr := ga(ctx, 'cs_hdr')) is None:
        cs_hdr = try_or(lambda: sub2(read_json(__import__('modops_stability')._find_config(ctx,
            'SKSE/Plugins/CommunityShaders/SettingsUser.json')), 'HDR Display', 'enableHDR'), True, _E_OVKTA)
    return mk('current recommended status policy action exe value note', on, False, _QT974.get((pol := auto_hdr_policy(display if is_dict(display)
            else {'hdr_active': True}, cs_hdr=bool(cs_hdr), autohdr=on))['status'], 'OPTIMAL'), pol['status'], pol['action'], str(exe), gs(values, cf(exe)),
            'Settings > Display > Graphics > SkyrimSE.exe > Auto HDR off')

def _reg_step(name, hive, key, val, new, prev):
    return mk('name kind hive key value set previous', name, 'reg', hive, key, val, new, prev)

def _run_backup(ctx, backup_dir, steps, run, write):
    write_json((path := Path(backup_dir or ga(ctx, 'profile_dir') or '.', 'os-optimize-backup-{}-{:06d}-{}-{}.json'.format(
        time.strftime('%Y%m%d-%H%M%S'), time.time_ns() // 1000 % 10 ** 6, _getpid(), uuid.uuid4().hex[:8]))),
        (snap := {'schema': 'modops.os-optimize-backup.v1', 'steps': steps}))
    for step in steps:
        step['result'] = _os_step(step, run, write)
    write_json(path, snap)
    return path

def _os_step(step, run, write, *, revert=False):
    try:
        if veq(step, 'kind', 'reg'):
            write(step['hive'], step['key'], step['value'], step['previous' if revert else 'set'])
        for cmd in gt(step, 'revert' if revert else 'apply'):
            if vne((rc := _out(run, cmd)), 0, 0):
                return {'status': 'NEEDS_ELEVATION' if _DENIED.search(rc[1]) else 'FAILED', 'detail': vstrip(rc, 1)[:200]}
    except OSError as exc:
        return {'status': 'NEEDS_ELEVATION' if isinstance(exc, PermissionError) else 'FAILED', 'detail': str(exc)[:200]}
    return {'status': 'RESTORED' if revert else 'APPLIED'}

def apply_os_optimization(ctx, *, dry_run=True, include_mpo=False, fix_autohdr=False, backup_dir=None, runner=None, reg_writer=None, reg_reader=None,
    cache_dirs=None):
    c = (audit := audit_os_optimization(ctx, runner=runner, reg_reader=reg_reader, cache_dirs=cache_dirs, include_mpo=include_mpo))['checks']
    _b0 = (steps := []).append
    def change(n): return geq(gd(c, n), 'status', 'CHANGE')
    def _cmd(n, prev, apply, **kw): _b0(mk('name kind previous apply', n, 'cmd', prev, apply) | kw)
    if change('ntfs_last_access'): _cmd('ntfs_last_access', sub2(c, 'ntfs_last_access', 'current'), [['fsutil', 'behavior', 'set', 'disablelastaccess', '1']])
    if change('ntfs_8dot3'): _cmd('ntfs_8dot3', (d := c['ntfs_8dot3'])['current'], [['fsutil', '8dot3name', 'set', d['drive'], '1']], drive=d['drive'])
    if change('power_plan'):
        _cmd('power_plan', (pw := c['power_plan'])['current'], [['powercfg', '/duplicatescheme', ULTIMATE_PLAN, MODOPS_ULTIMATE]] * (made := nv(pw,
            'modops_scheme_present')) + [['powercfg', '/setactive', MODOPS_ULTIMATE]], made=made)
    for name, want in (_QT105, _QT106, *((('mpo', MPO_OFF),) if include_mpo else ())):
        if vne(c[name], 'status', 'UNKNOWN') and vne(c[name], 'current', want):
            _b0(_reg_step(name, *OS_REGISTRY[name][:3], want, sub2(c, name, 'current')))
    tokens = {'AutoHDREnable': 2096} if fix_autohdr and change('auto_hdr') else {}
    if change('gpu_preference'): tokens['GpuPreference'] = 2
    if tokens and _autohdr_writable('HKCU', AUTOHDR_KEY, (exe := vget(c, 'auto_hdr', 'exe'))):
        if _sz_ok((prev := (reg_reader or _reg_read)('HKCU', AUTOHDR_KEY, exe))) and _sz_ok((new := _merge_tokens(prev, tokens))):
            _b0(_reg_step('auto_hdr' if 'AutoHDREnable' in tokens else 'gpu_preference', 'HKCU', AUTOHDR_KEY, exe, new, prev))
    res = mk('schema dry_run steps audit', 'modops.os-optimize-apply.v1', dry_run, steps, audit)
    if not dry_run: res['backup'] = str(_run_backup(ctx, backup_dir, steps, runner or _run, reg_writer or _reg_write))
    return res

def disable_skyrim_autohdr(ctx, game_exe=None, *, reg_reader=None, reg_writer=None, backup_dir=None):
    exe = str(game_exe or _game_exe(ctx) or '')
    reg = reg_reader or _reg_read
    if exe and _autohdr_writable('HKCU', AUTOHDR_KEY, exe):
        step = None
        try:
            if read_autohdr(exe, values=_autohdr_vals(reg, exe)) is not True: return {'status': 'OPTIMAL'}
            if _sz_ok((prev := reg('HKCU', AUTOHDR_KEY, exe))) and _sz_ok((new := _autohdr_off_value(prev))):
                step = _reg_step('auto_hdr', 'HKCU', AUTOHDR_KEY, exe, new, prev)
        except OSError: pass
        if step is not None:
            bk = str(_run_backup(ctx, backup_dir, [step], None, reg_writer or _reg_write))
            return mku(step['result'], 'backup exe', bk, exe)
    return {'status': 'SKIPPED'}

def os_needs_elevation(audit, *, include_mpo=False):
    return bool(geq(gd((c := gmap(audit, 'checks')), 'ntfs_last_access'), 'status', 'CHANGE') or geq((d83 := gmap(c, 'ntfs_8dot3')), 'status',
            'CHANGE') or gs_o(d83, 'detail').startswith('NEEDS_ELEVATION') or (include_mpo and geq(gd(c, 'mpo'), 'status', 'CHANGE')))

def _revert_plan(backup_path, run):
    ban(ndict((snap := read_json(backup_path))) or gne(snap, 'schema', 'modops.os-optimize-backup.v1') or nlist((raw := snap.get('steps')))
        or nall(map(is_dict, raw)), f'not an OS optimize backup: {backup_path}')
    out = []
    for s in reversed(raw):
        name, prev = gg(s, 'name previous')
        if (name in _QT2 and gg(s, 'hive key value') == OS_REGISTRY[name][:3] and (prev is None or _dword(prev))) or (
            name in _QT1 and _autohdr_writable(*gg(s, 'hive key value')) and _sz_ok(prev)):
            out.append(mk('name kind hive key value previous', name, 'reg', *gv(s, 'hive key value'), prev))
            continue
        cmds = ([['fsutil', 'behavior', 'set', 'disablelastaccess', str(prev)]] if name == 'ntfs_last_access' and is_int(prev) and prev in _QT3
            else [['fsutil', '8dot3name', 'set', d,
                    str(prev)]] if name == 'ntfs_8dot3' and is_int(prev) and prev in _QT975 and is_text((d := s.get('drive'))) and _rfull('[A-Za-z]:', d)
            else [['powercfg', '/setactive', prev]] * (MODOPS_ULTIMATE in (_out(run, ['powercfg', '/getactivescheme'])[1] or '').lower())
                + [['powercfg', '/delete', MODOPS_ULTIMATE]] * made if name == 'power_plan' and is_text(prev) and _rfull(_GUID,
                        prev) and is_bool((made := s.get('made')))
            else None)
        chk(cmds is not None, f'invalid OS optimize backup step: {str(s)[:200]}')
        out.append(mk('name kind revert', name, 'cmd', cmds))
    return out

def restore_needs_elevation(backup_path):
    return any((vin(s, 'name', _QT0) for s in _revert_plan(backup_path, lambda _cmd: SimpleNamespace(returncode=0, stdout=b'', stderr=b''))))

def restore_os_optimization(backup_path, *, runner=None, reg_writer=None):
    plan = _revert_plan(backup_path, (run := (runner or _run)))
    return {'schema': 'modops.os-optimize-restore.v1', 'backup': str(backup_path), 'steps': [{'name': s['name'], **_os_step(s, run, reg_writer
        or _reg_write, revert=True)} for s in plan]}
