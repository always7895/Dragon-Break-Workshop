import json, mmap, re, struct, time
from pathlib import Path, PurePosixPath
from modops_shared import (
    _err, _unverified, ap, cf, cfeq, cfin, cfnin, fmns, fsz, ga, geq, glist, gmap, gs, gseq, is_dict, isf, leq,
    load_consts, mk, mkdirs, mp, nany, ng, nsw, qa_table, read_json_or, rtext, sha256_bytes, sub2, unlink_ok, upd_k,
    vapp, veq, vin, vit, vl, vne, vs, vstrip, vt,
)
from json import dumps as _jdumps
from modops_win32 import dll as wdll
load_consts(globals(), "newgame_c")
_NG = qa_table("newgame")
DEFAULTS_MOD, RECEIPT, SCHEMA = _QT100
SAVE_SLOT, AP_PLUGIN, AP_MENU_SCRIPT, AP_TRIGGER_SCRIPT = _QT101
START_MARKERS = vt(_NG, "start_markers")
SCANCODES = {k: tuple(v) for k, v in vit(_NG, "scancodes")}
for _row, _start in _QN102:
    for _i, _c in enumerate(_row): SCANCODES.setdefault(_c, (_start + _i, False))
AP_AUTOSAVE_OFF = {(s, k): v for s, k, v in _NG["ap_autosave_off"]}  # waiting stays on: prove_autosave needs one real autosave
MENU_STEPS = _NG["menu_steps"]
DEFAULT_STEPS = [dict(s) for s in MENU_STEPS]
class NewGameError(RuntimeError): pass
def _must_ng(ok, msg):
    if not ok: raise NewGameError(msg)
def _hook(fn, tag, pid):
    if callable(fn): fn(tag, pid)
def _safe_relative(value):
    s = str(value)
    path = PurePosixPath(s.replace("\\", "/"))
    _must_ng(bool(s) and not path.is_absolute() and ".." not in path.parts and ":" not in s and nany((p in _QT993 for p in path.parts)),
            "unsafe relative path: " + s)
    return path
def render_file(spec):
    if "json" in spec: return (_jdumps(spec["json"], indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if "ini" in spec:
        return ("\n".join([ln for sec, pairs in vit(spec, "ini") for ln in ([f"[{sec}]", *(f"{k}={v}" for k, v in pairs.items()), ""])])).encode("utf-8")
    if "text" in spec: return vs(spec, "text").encode("utf-8")
    raise NewGameError("file spec needs json, ini or text")
def plan(spec, mods_installed):
    files = {_safe_relative(rel).as_posix(): render_file(content) for rel, content in (gmap(spec, "files")).items()}
    classic = []
    has_recorder = any(cf(n).startswith("mcm recorder") for n in mods_installed)
    for item in glist(spec, "classic_mcm"):
        mode = item.get("mode", "defaults")
        row = {"name": gs(item, "name"), "mod": gs(item, "mod"), "mode": mode}
        if (mode == "recording" and has_recorder) or mode == "file":
            rel = item.get("target", "McmRecorder/" + row["name"] + ".json") if mode == "recording" else item["target"]
            files[_safe_relative(rel).as_posix()] = render_file(item)
            row["status"] = "WRITTEN"
        elif mode == "recording": upd_k(row, 'mode status reason', "defaults", "DEFAULTS_INTENDED", "MCM Recorder not installed")
        elif mode == "defaults": row["status"] = "DEFAULTS_INTENDED"
        else: raise NewGameError("unknown classic MCM mode: " + str(mode))
        classic.append(row)
    return {"files": files, "classic": classic, "notes": []}
def apply_defaults(ctx, spec, *, snapshot, restore, installed_names=()):
    resolved = plan(spec, set(installed_names))
    target = mp(ctx, spec.get("defaults_mod", DEFAULTS_MOD))
    _c0 = resolved["files"]
    result = {"status": "CURRENT", "files": len(_c0), "classic": resolved["classic"]}
    if not _c0: return result
    digest = {rel: sha256_bytes(data) for rel, data in sorted(_c0.items())}
    receipt_path = target / RECEIPT
    previous = read_json_or(receipt_path, {}, encoding="utf-8")
    if is_dict(previous) and geq(previous, "files", digest) and all(isf(target / rel) for rel in digest): return result
    snap = snapshot(ctx, mods=[target.name])
    try:
        for rel, data in _c0.items():
            path = target.joinpath(*rel.split("/"))
            mkdirs(path.parent)
            path.write_bytes(data)
        receipt_path.write_text(_jdumps({"schema": SCHEMA, "files": digest}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    except BaseException:
        restore(snap)
        raise
    return dict(result, status="WRITTEN", snapshot=str(snap))
def resolve_saves_dir(ctx):
    profile = ga(ctx, "profile_dir")
    if profile is not None and isf(settings := Path(profile, "settings.ini")):
        if any(_QR104.match(ln) for ln in rtext(settings, "utf-8-sig").splitlines()):
            return Path(profile, "saves")
    return Path(ctx.ini, "Saves")
def saves_exist(saves_dir):
    from modops_worldqa import _try_or
    return bool(_try_or(lambda: any(Path(saves_dir).glob("*.ess")), False))
def resolve_steps(spec, *,
        saves_dir): return [dict(s, repeat=(1 if saves_exist(saves_dir) else 0)) if geq(s, "repeat",
                "saves_exist") else dict(s) for s in (spec.get("steps") or DEFAULT_STEPS)]
class KeySender:
    def __init__(self, hwnd_for_pid, closes=lambda: 0): self.hwnd_for_pid, self.closes = hwnd_for_pid, closes
    def send(self, pid, key):
        import ctypes
        from modops_worldqa import _input_types
        code, extended = SCANCODES[key]
        hwnd = self.hwnd_for_pid(pid)
        user32 = wdll("user32")
        if hwnd and user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
            time.sleep(0.2)
        if hwnd: user32.SetForegroundWindow(hwnd)
        INPUT, KEYBDINPUT, _ = _input_types()
        for up in _QT105:
            event = INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, (0x0008 | (0x0001 if extended else 0) | (0x0002 if up else 0)), 0, 0))
            _must_ng(user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput failed for " + key)
            time.sleep(0.06 if up else 0.08)
def _exec_steps(steps, sender, pid, sleep, *, check_key=False, before_key=None, sent=None, on_hook=None):
    for step in steps:
        if "wait" in step: sleep(float(step["wait"]))
        if "hook" in step: _hook(on_hook, step["hook"], pid)
        if "key" in step:
            key = step["key"]
            _must_ng(not check_key or key in SCANCODES, "unknown key: " + str(key))
            repeats = int(step.get("repeat", 1))
            for idx in range(repeats):
                if before_key: before_key()
                sender.send(pid, key)
                if sent is not None: sent.append(key)
                if step.get("wait_between") and idx + 1 < repeats: sleep(float(step["wait_between"]))
def ini_overrides(): return {"SkyrimPrefs.ini": dict(AP_AUTOSAVE_OFF)}
def type_text(sender, pid, text, *, sleep=time.sleep, _ks=KeySender.send):
    if type(sender) is KeySender and ga(sender.send, "__func__") is _ks: __import__("modops_worldqa").clear_caps_lock(sleep=sleep,
        lease=False)  # CapsLock shifts digits too
    for char in text.lower():
        key = "space" if char == " " else "period" if char == "." else char
        _must_ng((leq(key, 1) or key in _QT106) and key in SCANCODES, "cannot type: " + repr(char))
        sender.send(pid, key)
        sleep(0.05)
def _in_console(sender, pid, sleep, *cmds, hold_s=0.0):
    closes = getattr(sender, "closes", lambda: 0)()
    sender.send(pid, "grave")
    sleep(1.0)
    if getattr(sender, "closes", lambda: 0)() > closes:  # a loading screen reopened the console, so that grave closed it
        sender.send(pid, "grave")
        sleep(1.0)
    for cmd in cmds:
        type_text(sender, pid, cmd, sleep=sleep)
        sender.send(pid, "enter")
        sleep(1.0)
    if hold_s: sleep(hold_s)
    sender.send(pid, "grave")
def _console_slot(sender, pid, verb, slot, sleep, post_s=0.0):
    _must_ng(bool(_QR107.fullmatch(slot)), "unsafe save slot: " + slot)
    _in_console(sender, pid, sleep, f"{verb} {slot}", hold_s=post_s)
def console_save(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep): _console_slot(sender, pid, "save", slot, sleep, 2.0)
def console_load(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep): _console_slot(sender, pid, "load", slot, sleep)
def snapshot_saves(saves_dir):
    from modops_worldqa import _try_or
    return _try_or(lambda: {p.name: (s.st_size, s.st_mtime_ns) for p in Path(saves_dir).iterdir() if isf(p) and (s := p.stat())}, {})
def owner_saves_untouched(before, after, slot=SAVE_SLOT):
    mine = slot.lower() + "."
    return all(geq(after, name, value) for name, value in before.items() if nsw(name.lower(), mine))
def new_cycle_saves(before, after, slot=SAVE_SLOT):
    mine = slot.lower() + "."
    return sorted(name for name in after if name not in before and nsw(name.lower(), mine))
def cosave_status(saves_dir, slot=SAVE_SLOT):
    ess = Path(saves_dir, slot + ".ess")
    skse = Path(saves_dir, slot + ".skse")
    try:
        ess_size = fsz(ess) if isf(ess) else 0
        skse_size = fsz(skse) if isf(skse) else None
    except OSError: return {"status": "FAIL", "reason": "SAVE_UNREADABLE"}
    if not ess_size: return {"status": "FAIL", "reason": "ESS_MISSING_OR_EMPTY"}
    if skse_size is None or skse_size == 0: return {"status": "FAIL", "reason": "COSAVE_MISSING" if skse_size is None else "COSAVE_ZERO_BYTES"}
    return mk('status reason ess_bytes skse_bytes', "PASS", "COSAVE_OK", ess_size, skse_size)
def cosave_log_gate(log_text):
    try: from modops_loggates import skse_cosave_problems
    except ImportError: return _unverified("SKSE_COSAVE_GATE_UNAVAILABLE", problems=[])
    problems = [str(p) for p in skse_cosave_problems(log_text)]
    return {"status": "FAIL" if problems else "PASS", "reason": "COSAVE_LOG", "problems": problems}
def runtime_formid(load_order, plugin, local, is_light=False):
    names = [str(n) for n in load_order]
    folded = [n.casefold() for n in names]
    _must_ng(cfin(plugin, folded), plugin + " is not in the load order")
    light = is_light if callable(is_light) else (lambda _name: bool(is_light))
    prefix = names[:folded.index(plugin.casefold())]
    if light(plugin): return "FE%03X%03X" % (sum(1 for n in prefix if light(n)), local & 0xFFF)
    slot = sum(1 for n in prefix if not light(n))
    _must_ng(slot <= 0xFD, "plugin index out of range")
    return "%02X%06X" % (slot, local & 0xFFFFFF)
def resolve_ap_refs(plugin_path, load_order, *, is_light=False, plugin=AP_PLUGIN):
    from modops_conflicts import COMPRESSED, PluginError, iter_records, iter_subrecords, read_tes4
    from modops_lstring import entry_text, table_entries
    from modops_vfs_engine import _decompress
    (path, wanted), (direct, bases, refrs, cells, cell_name) = (Path(plugin_path), {"menu": AP_MENU_SCRIPT.encode(), "trigger": AP_TRIGGER_SCRIPT.encode()}), ({"menu": set(), "trigger": set()}, {"menu": set(), "trigger": set()}, [], {}, None)
    try:
        size = fsz(path)
        with path.open("rb") as handle:
            header = read_tes4(handle, size)
            own = vl(header, "masters")
            loc = bool(header["flags"] & 0x80)
            strings = {sid: entry_text("strings", raw).decode("utf-8", "replace") for sd in [p for p in (path.parent / "Strings",
                    path.parent / "strings") if p.is_dir()][:1] for sf in sd.iterdir() if sf.is_file() and cfeq(sf.name,
                            f"{path.stem}_english.strings".casefold()) for sid, raw in table_entries(sf.read_bytes(), "strings")} if loc else {}
            with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                    if kind in (b"NAVM", b"NAVI") or formid >> 24 != own: continue
                    (body), (base, vmad, full) = (_decompress(mm[pos + 24:end]) if flags & COMPRESSED else mm[pos + 24:end]), (None, b"", None)
                    for tag, payload in iter_subrecords(body):
                        if tag == b"VMAD": vmad = payload
                        elif tag == b"FULL" and kind == b"CELL": full = (gs(strings, int.from_bytes(payload, "little")) if loc and leq(payload,
                                4) else payload.rstrip(b"\0").decode("utf-8" if loc else "cp1252", "replace"))
                        elif tag == b"NAME" and kind == b"REFR" and leq(payload, 4): base = int.from_bytes(payload, "little")
                    if kind == b"CELL": cell_name = full
                    folded = vmad.lower()
                    for label, needle in wanted.items():
                        if vmad and len(needle).to_bytes(2, "little") + needle.lower() in folded:
                            (direct if kind == b"REFR" else bases)[label].add(formid)
                            if kind == b"REFR": cells[formid] = cell_name
                    if kind == b"REFR" and base is not None:
                        ap(refrs, formid, base)
                        cells.setdefault(formid, cell_name)
    except (OSError, ValueError, PluginError) as exc: raise NewGameError("cannot read the AP plugin: " + type(exc).__name__) from exc
    result = {}
    names = set()
    for label in wanted:
        found = direct[label] | {f for f, base in refrs if base in bases[label]}
        _must_ng(bool(found), f"AP {label} reference not found in the plugin")
        result[label] = [runtime_formid(load_order, plugin, f & 0xFFFFFF, is_light) for f in sorted(found)]
        names |= {cells.get(f) for f in found if cells.get(f)}
    result["start_cells"] = sorted(names)
    return result
def save_header(path):
    from modops_vfs_engine import SAVE_MAGIC, Cursor, SaveFormatError
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        cursor = Cursor(handle.read(struct.unpack("<I", handle.read(4))[0]))
    cursor.number("<I")
    cursor.number("<I")
    return mk('player level location date', cursor.wstring(header=True), cursor.number("<I"), cursor.wstring(header=True), cursor.wstring(header=True))
def landing_from_ess(path, active, *, markers=START_MARKERS, plugin=AP_PLUGIN, exact=()):
    from modops_vfs_engine import save_details
    try: header = save_header(path)
    except (OSError, ValueError, ImportError, struct.error): return _unverified("ESS_UNREADABLE")
    detail = save_details(path)
    if ng(detail, "verified"): return _unverified("ESS_PLUGIN_TABLE_UNREADABLE", **header)
    table = detail["full"] + detail["light"]
    active_folded = {cf(n) for n in active}
    missing = [p for p in table if cfnin(p, active_folded)]
    result = {**header, "plugins": len(table), "missing_masters": missing}
    if missing: return {**result, "status": "FAIL", "reason": "MISSING_MASTERS"}
    if cfnin(plugin, {p.casefold() for p in table}): return {**result, "status": "UNVERIFIED", "reason": "AP_NOT_IN_PLUGIN_TABLE"}
    location = vstrip(header, "location")
    folded = location.casefold()
    if not location or set(location) <= {"?"} or folded in {cf(m) for m in exact} or any(m in folded for m in markers):
        return {**result, "status": "UNVERIFIED", "reason": "STILL_IN_START_CELL"}
    return {**result, "status": "PASS", "reason": "LANDED"}
def prove_landing(sender, pid, *, saves_dir, active, deadline, sleep=time.sleep, now=time.monotonic,
                  slot=SAVE_SLOT, newer_than_ns=0, markers=START_MARKERS, interval=10, exact=()):
    ess = Path(saves_dir, slot + ".ess")
    result = _unverified("NO_SAVE_BEFORE_DEADLINE")
    while True:
        console_save(sender, pid, slot, sleep=sleep)
        sleep(2.0)
        if isf(ess) and fmns(ess) > newer_than_ns:
            result = landing_from_ess(ess, active, markers=markers, exact=exact)
            if vin(result, "status", _QT108): return result
        if now() >= deadline: return result
        sleep(interval)
def drive_ap(sender, pid, refs, *, choice_keys=_QT109, judge=None, sleep=time.sleep, on_hook=None):
    _hook(on_hook, "before_ap_menu", pid)
    _in_console(sender, pid, sleep, "prid " + sub2(refs, "menu", 0), "activate player")
    sleep(3.5)
    _hook(on_hook, "ap_menu", pid)
    _must_ng(judge is None or judge("menu") is not False, "AP menu was not shown")
    for key in choice_keys:
        sender.send(pid, key)
        sleep(1.0)
    sleep(2.5)
    _in_console(sender, pid, sleep, "player.moveto " + sub2(refs, "trigger", 0))
    _hook(on_hook, "after_moveto", pid)
    sleep(5.0)
def prove_autosave(sender, pid, saves_dir, *, sleep=time.sleep, slot=SAVE_SLOT, polls=20):
    start = previous = snapshot_saves(saves_dir)
    for key in _QT110:  # wait menu, wait one hour
        sender.send(pid, key)
        sleep(2.0)
    for _ in range(polls):
        sleep(1.5)
        now = snapshot_saves(saves_dir)
        if (made := [n[:-4] for n in new_cycle_saves(start, now, slot) if n.lower().endswith(".ess")]) and now == previous:
            return {**cosave_status(saves_dir, made[0]), "save": made[0]}
        previous = now
    return _unverified("NO_AUTOSAVE_WRITTEN")
def _unlink_save_pair(saves, stem):
    for suffix in _QT111: unlink_ok(saves / (stem + suffix))
def run_ap_cycle(spec, *, saves_dir, active, refs, launch, close, sender, read_skse_log,
                 judge=None, sleep=time.sleep, now=time.monotonic, slot=SAVE_SLOT, on_hook=None):
    _c0 = spec.get
    markers = tuple(_c0("start_location_markers") or START_MARKERS)
    exact = tuple(gseq(refs, "start_cells"))
    saves = Path(saves_dir)
    budget = int(_c0("timeout_seconds", 900))
    evidence = {"status": "UNVERIFIED", "steps": []}
    _b0 = evidence.update
    open_pids = []
    _unlink_save_pair(saves, slot)
    before = snapshot_saves(saves)
    def start():
        pid = launch()
        open_pids.append(pid)
        return pid
    def shut(pid):
        if pid in open_pids:
            open_pids.remove(pid)
            close(pid)
    try:
        pid = start()
        _hook(on_hook, "main_menu", pid)
        _exec_steps(resolve_steps({"steps": MENU_STEPS}, saves_dir=saves), sender, pid, sleep, on_hook=on_hook)
        sleep(float(_c0("ap_start_wait", 30)))
        drive_ap(sender, pid, refs, judge=judge, sleep=sleep, on_hook=on_hook)
        vapp(evidence, "steps", "ap_driven")
        first = prove_landing(sender, pid, saves_dir=saves, active=active, deadline=now() + budget, sleep=sleep, now=now, slot=slot, markers=markers, exact=exact)
        evidence["landing"], evidence["cosave"] = first, cosave_status(saves, slot)
        shut(pid)
        if vne(first, "status", "PASS") or vne(evidence["cosave"], "status", "PASS"):
            evidence["status"] = "FAIL" if "FAIL" in (first["status"], sub2(evidence, "cosave", "status")) else "UNVERIFIED"
        else:
            stamp = fmns(saves / (slot + ".ess"))
            pid = start()
            sleep(6.0)
            _hook(on_hook, "reload_menu", pid)
            console_load(sender, pid, slot, sleep=sleep)
            sleep(float(_c0("load_wait", 45)))
            _hook(on_hook, "after_load", pid)
            second = prove_landing(
                sender, pid, saves_dir=saves, active=active, deadline=now() + budget,
                sleep=sleep, now=now, slot=slot, newer_than_ns=stamp, markers=markers, exact=exact,
            )
            _b0(
                reload=second, reload_cosave=cosave_status(saves, slot),
                autosave=prove_autosave(sender, pid, saves, sleep=sleep, slot=slot), cosave_log=cosave_log_gate(read_skse_log()),
            )
            shut(pid)
            statuses = (second["status"], sub2(evidence, "reload_cosave", "status"), sub2(evidence, "autosave", "status"),
                    sub2(evidence, "cosave_log", "status"))
            evidence["status"] = "FAIL" if "FAIL" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "PASS")
    except Exception as exc: _b0(status="FAIL", error=_err(exc))
    finally:
        from modops_worldqa import _try_or
        for pid in list(open_pids): _try_or(lambda p=pid: shut(p), None, Exception,
                lambda exc: (evidence.setdefault("close_errors", []).append(_err(exc)), _b0(status="FAIL")))
    after = snapshot_saves(saves)
    untouched = owner_saves_untouched(before, after, slot)
    created = new_cycle_saves(before, after, slot)
    _b0(owner_saves_untouched=untouched, cycle_saves=created)
    for name in (*created, slot + ".ess"): _unlink_save_pair(saves, name.rsplit(".", 1)[0])
    if not untouched: _b0(status="FAIL", **({"reason": "OWNER_SAVES_TOUCHED"} if veq(evidence, "status", "PASS") else {}))
    return evidence
