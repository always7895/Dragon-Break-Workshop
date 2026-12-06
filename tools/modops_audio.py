"""WASAPI default render endpoint classifier (W-M2-4 WN-13). Read-only."""
import ctypes, json, sys, uuid
from ctypes import wintypes as w
AUDIO_STATES = ("PASS", "WARN_VIRTUAL_OR_RDP", "FAIL_UNSAFE_SAMPLE_RATE", "FAIL_NO_RENDER_ENDPOINT")
CODES = {"FAIL_UNSAFE_SAMPLE_RATE": "AUDIO_SAMPLE_RATE_ABOVE_48KHZ", "FAIL_NO_RENDER_ENDPOINT": "AUDIO_NO_RENDER_ENDPOINT"}
VIRTUAL = ("remote audio", "cable", "virtual", "vb-audio", "voicemeeter", "steam streaming")
S_OK, S_FALSE, RPC_E_CHANGED_MODE, CLSCTX_ALL, VT_LPWSTR = 0, 1, 0x80010106, 23, 31
# Headless boxes have no default endpoint; a sleeping or unplugged HDMI sink invalidates the one it had.
E_NOTFOUND, AUDCLNT_E_DEVICE_INVALIDATED = 0x80070490, 0x88890004
ENDPOINT_ERRORS = {E_NOTFOUND: "NO_DEFAULT_ENDPOINT", AUDCLNT_E_DEVICE_INVALIDATED: "ENDPOINT_INVALIDATED"}
GUIDS = [uuid.UUID(s).bytes_le for s in ("bcde0395-e52f-467c-8e3d-c4579291692e", "a95664d2-9614-4f35-a746-de8db63617e6", "1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")]
PKEY_FRIENDLY_NAME = uuid.UUID("a45c254e-df1c-4efd-8020-67d146a850e0").bytes_le + (14).to_bytes(4, "little")
def _vt(p, slot, *types): return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][slot])
def _failed(hr, remote): return {"hr": hr, "remote": remote, "endpoint": ENDPOINT_ERRORS.get(hr, "COM_ERROR")}
def _wasapi(*, ole=None, user32=None):
    """Default eRender/eConsole endpoint mix rate and friendly name.

    CoInitializeEx returning S_OK or S_FALSE took a reference, so CoUninitialize is called for both;
    RPC_E_CHANGED_MODE means the caller's STA owns COM and it is never uninitialized here."""
    ole, vp, pp = ole or ctypes.WinDLL("ole32"), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
    for name, args, res in (("CoInitializeEx", [vp, w.DWORD], ctypes.c_long), ("CoCreateInstance", [vp, vp, w.DWORD, vp, pp], ctypes.c_long),
                            ("CoUninitialize", [], None), ("CoTaskMemFree", [vp], None), ("PropVariantClear", [vp], ctypes.c_long)):
        getattr(ole, name).argtypes, getattr(ole, name).restype = args, res
    init, (cls, iid_enum, iid_client), objs, mix, pv = ole.CoInitializeEx(None, 0) & 0xFFFFFFFF, GUIDS, [vp() for _ in range(4)], vp(), (ctypes.c_ubyte * 24)()
    remote = bool((user32 or ctypes.WinDLL("user32")).GetSystemMetrics(0x1000))  # SM_REMOTESESSION
    if init not in (S_OK, S_FALSE, RPC_E_CHANGED_MODE): return {"hr": init, "remote": remote, "endpoint": "COM_UNAVAILABLE"}
    owns_com = init in (S_OK, S_FALSE)
    en, dev, client, store = objs
    try:
        for call in (lambda: ole.CoCreateInstance(cls, None, CLSCTX_ALL, iid_enum, ctypes.byref(en)), lambda: _vt(en, 4, ctypes.c_int, ctypes.c_int, pp)(en, 0, 0, ctypes.byref(dev)),
                     lambda: _vt(dev, 3, vp, w.DWORD, vp, pp)(dev, iid_client, CLSCTX_ALL, None, ctypes.byref(client)), lambda: _vt(client, 8, pp)(client, ctypes.byref(mix))):
            if (hr := call() & 0xFFFFFFFF) >= 0x80000000: return _failed(hr, remote)
        rate, name = ctypes.cast(mix, ctypes.POINTER(w.DWORD))[1], ""
        ole.CoTaskMemFree(mix)
        if _vt(dev, 4, w.DWORD, pp)(dev, 0, ctypes.byref(store)) >= 0 and _vt(store, 5, vp, vp)(store, PKEY_FRIENDLY_NAME, pv) >= 0:
            name = ctypes.wstring_at(vp.from_buffer(pv, 8).value) if int.from_bytes(bytes(pv[:2]), "little") == VT_LPWSTR else ""
            ole.PropVariantClear(pv)
        return {"hr": 0, "rate": rate, "name": name, "remote": remote}
    finally:
        for o in objs: o.value and _vt(o, 2)(o)
        if owns_com: ole.CoUninitialize()
def probe_default_audio_format(*, backend=None, live_launch=False):
    """No endpoint blocks only a live launch (XAudio2 start crash); > 48 kHz always fails."""
    info = (backend or _wasapi)()
    rate, name = info.get("rate"), str(info.get("name") or "").casefold()
    state = ("FAIL_NO_RENDER_ENDPOINT" if live_launch else "WARN_VIRTUAL_OR_RDP") if not rate else "FAIL_UNSAFE_SAMPLE_RATE" if rate > 48000 else \
        "WARN_VIRTUAL_OR_RDP" if info.get("remote") or rate not in (44100, 48000) or any(v in name for v in VIRTUAL) else "PASS"
    return {**info, "state": state, "code": CODES.get(state), "reason": info.get("endpoint") or (ENDPOINT_ERRORS.get(info.get("hr")) if not rate else None)}
def main(argv=None):
    res = probe_default_audio_format(live_launch="--live-launch" in (sys.argv[1:] if argv is None else argv))
    return print(json.dumps(res, indent=2)) or (1 if res["state"].startswith("FAIL") else 0)

if __name__ == "__main__":
    sys.exit(main())
