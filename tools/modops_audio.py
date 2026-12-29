import ctypes, uuid
from ctypes import wintypes as w
from modops_shared import (
    load_consts, cfo, gcf, mk,
)
from ctypes import c_int as _cint, c_void_p as _cvp
from ctypes import POINTER as _cptr, byref as _byr
from modops_win32 import _com as _vt, apis as _apis, dll as wdll
load_consts(globals(), "audio_c")
# Headless boxes have no default endpoint; a sleeping or unplugged HDMI sink invalidates the one it had.
ENDPOINT_ERRORS = {E_NOTFOUND: "NO_DEFAULT_ENDPOINT", AUDCLNT_E_DEVICE_INVALIDATED: "ENDPOINT_INVALIDATED"}
GUIDS = [uuid.UUID(s).bytes_le for s in _QT0]
PKEY_FRIENDLY_NAME = uuid.UUID("a45c254e-df1c-4efd-8020-67d146a850e0").bytes_le + (14).to_bytes(4, "little")
def _failed(hr, remote): return {"hr": hr, "remote": remote, "endpoint": ENDPOINT_ERRORS.get(hr, "COM_ERROR")}
def _wasapi(*, ole=None, user32=None):
    ole, vp, pp = ole or wdll("ole32"), _cvp, _cptr(_cvp)
    co_i, co_c, co_u, co_f, pv_c = _apis(
        ole, "CoInitializeEx:L V D,CoCreateInstance:L V V D V PV,CoUninitialize:N,CoTaskMemFree:N V,PropVariantClear:L V",
    )
    init, (cls, iid_enum, iid_client), objs, mix, pv = co_i(None, 0) & 0xFFFFFFFF, GUIDS, [vp() for _ in range(4)], vp(), (ctypes.c_ubyte * 24)()
    remote = bool((user32 or wdll("user32")).GetSystemMetrics(0x1000))  # SM_REMOTESESSION
    if init not in (S_OK, S_FALSE, RPC_E_CHANGED_MODE): return {"hr": init, "remote": remote, "endpoint": "COM_UNAVAILABLE"}
    owns_com = init in (S_OK, S_FALSE)
    en, dev, client, store = objs
    try:
        for call in (
            lambda: co_c(cls, None, CLSCTX_ALL, iid_enum, _byr(en)),
            lambda: _vt(en, 4, _cint, _cint, pp)(en, 0, 0, _byr(dev)),
            lambda: _vt(dev, 3, vp, w.DWORD, vp, pp)(dev, iid_client, CLSCTX_ALL, None, _byr(client)),
            lambda: _vt(client, 8, pp)(client, _byr(mix)),
        ):
            if (hr := call() & 0xFFFFFFFF) >= 0x80000000: return _failed(hr, remote)
        rate = ctypes.cast(mix, _cptr(w.DWORD))[1]
        name = ""
        co_f(mix)
        if _vt(dev, 4, w.DWORD, pp)(dev, 0, _byr(store)) >= 0 and _vt(store, 5, vp, vp)(store, PKEY_FRIENDLY_NAME, pv) >= 0:
            name = ctypes.wstring_at(vp.from_buffer(pv, 8).value) if int.from_bytes(bytes(pv[:2]), "little") == VT_LPWSTR else ""
            pv_c(pv)
        return mk('hr rate name remote', 0, rate, name, remote)
    finally:
        for o in objs: o.value and _vt(o, 2)(o)
        if owns_com: co_u()
def probe_default_audio_format(*, backend=None, live_launch=False):
    info = (backend or _wasapi)()
    _c0 = info.get
    rate = _c0("rate")
    name = gcf(info, "name")
    state = ("FAIL_NO_RENDER_ENDPOINT" if live_launch else "WARN_VIRTUAL_OR_RDP") if not rate else "FAIL_UNSAFE_SAMPLE_RATE" if rate > 48000 else \
        "WARN_VIRTUAL_OR_RDP" if _c0("remote") or rate not in _QT100 or any(v in name for v in VIRTUAL) else "PASS"
    return {**info, "state": state, "code": CODES.get(state), "reason": _c0("endpoint") or (ENDPOINT_ERRORS.get(_c0("hr")) if not rate else None)}
