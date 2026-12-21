"""Fully automatic new game for go --play, plus first-load defaults and classic MCM steps."""
from __future__ import annotations
import json, mmap, re, struct, threading, time
from pathlib import Path, PurePosixPath
from modops_shared import read_json_or, sha256_bytes
DEFAULTS_MOD, RECEIPT, SCHEMA = "ModOps - New Game Defaults", ".modops-newgame-defaults.json", "modops.newgame-defaults.v1"
SAVE_SLOT, AP_PLUGIN, AP_MENU_SCRIPT, AP_TRIGGER_SCRIPT = "modopsng", "AlternatePerspective.esp", "APOpenStartMenu", "APEnterGameTrigger"
START_MARKERS = ("alternate perspective", "ap start", "apstart", "start cell")
SCANCODES = {"enter": (0x1C, False), "escape": (0x01, False), "space": (0x39, False), "up": (0x48, True), "down": (0x50, True), "left": (0x4B, True), "right": (0x4D, True), "y": (0x15, False),
             "n": (0x31, False), "e": (0x12, False), "tab": (0x0F, False), "grave": (0x29, False), "period": (0x34, False)}
for _row, _start in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C), ("1234567890", 0x02)):
    for _i, _c in enumerate(_row): SCANCODES.setdefault(_c, (_start + _i, False))
AP_AUTOSAVE_OFF = {("MAIN", "bSaveOnPause"): "0", ("MAIN", "bSaveOnTravel"): "0", ("MAIN", "bSaveOnWait"): "0", ("MAIN", "bSaveOnRest"): "0", ("SaveGame", "fAutosaveEveryXMins"): "9999"}
MENU_STEPS = [{"wait": 3}, {"key": "up", "repeat": 10}, {"key": "down", "repeat": "saves_exist"}, {"key": "enter"}, {"wait": 2}, {"key": "enter"}, {"wait": 65}, {"hook": "before_chargen"}, {"key": "r"}, {"wait": 2}, {"key": "left"}, {"wait": 0.5}, {"key": "enter"}, {"wait": 2}, {"key": "p"}, {"wait": 0.5}, {"key": "enter"}, {"wait": 2}, {"key": "left"}, {"wait": 0.5}, {"key": "enter"}, {"wait": 2}, {"hook": "after_chargen"}]
DEFAULT_STEPS = [dict(s) for s in MENU_STEPS]
_sha = sha256_bytes
class NewGameError(RuntimeError): pass
def _must_ng(ok, msg):
    if not ok: raise NewGameError(msg)
def _safe_relative(value):
    (path := (PurePosixPath(str(value).replace("\\", "/"))), _must_ng(bool(str(value)) and not path.is_absolute() and ".." not in path.parts and ":" not in str(value) and not any(p in ("", ".") for p in path.parts), "unsafe relative path: " + str(value)))
    return path
def render_file(spec):
    if "json" in spec: return (json.dumps(spec["json"], indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if "ini" in spec:
        lines = [ln for sec, pairs in spec["ini"].items() for ln in ([f"[{sec}]", *(f"{k}={v}" for k, v in pairs.items()), ""])]
        return ("\n".join(lines)).encode("utf-8")
    if "text" in spec: return str(spec["text"]).encode("utf-8")
    raise NewGameError("file spec needs json, ini or text")
def plan(spec, mods_installed):
    (files), (classic, has_recorder) = ({_safe_relative(rel).as_posix(): render_file(content) for rel, content in (spec.get("files") or {}).items()}), ([], any(str(n).casefold().startswith("mcm recorder") for n in mods_installed))
    for item in spec.get("classic_mcm") or []:
        (mode := (item.get("mode", "defaults")), row := ({"name": item.get("name", ""), "mod": item.get("mod", ""), "mode": mode}))
        if mode == "recording" and has_recorder:
            ((lambda __modops_v_38: (files).__setitem__(_safe_relative(item.get("target", "McmRecorder/" + row["name"] + ".json")).as_posix(), __modops_v_38))(render_file(item)), (lambda __modops_v_39: (row).__setitem__("status", __modops_v_39))("WRITTEN"))
        elif mode == "recording": row.update(mode="defaults", status="DEFAULTS_INTENDED", reason="MCM Recorder not installed")
        elif mode == "file":
            ((lambda __modops_v_42: (files).__setitem__(_safe_relative(item["target"]).as_posix(), __modops_v_42))(render_file(item)), (lambda __modops_v_43: (row).__setitem__("status", __modops_v_43))("WRITTEN"))
        elif mode == "defaults": row["status"] = "DEFAULTS_INTENDED"
        else: raise NewGameError("unknown classic MCM mode: " + str(mode))
        classic.append(row)
    return {"files": files, "classic": classic, "notes": []}
def apply_defaults(ctx, spec, *, snapshot, restore, installed_names=()):
    (resolved := (plan(spec, set(installed_names))), target := (ctx.mo2 / "mods" / spec.get("defaults_mod", DEFAULTS_MOD)), result := ({"status": "CURRENT", "files": len(resolved["files"]), "classic": resolved["classic"]}))
    if not resolved["files"]: return result
    digest, receipt_path = {rel: _sha(data) for rel, data in sorted(resolved["files"].items())}, target / RECEIPT
    previous = read_json_or(receipt_path, {}, encoding="utf-8")
    if isinstance(previous, dict) and previous.get("files") == digest and all((target / rel).is_file() for rel in digest): return result
    snap = snapshot(ctx, mods=[target.name])
    try:
        for rel, data in resolved["files"].items():
            (path := (target.joinpath(*rel.split("/"))), path.parent.mkdir(parents=True, exist_ok=True), path.write_bytes(data))
        receipt_path.write_text(json.dumps({"schema": SCHEMA, "files": digest}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    except BaseException:
        restore(snap)
        raise
    return dict(result, status="WRITTEN", snapshot=str(snap))
def resolve_saves_dir(ctx):
    profile = getattr(ctx, "profile_dir", None)
    if profile is not None and (settings := Path(profile) / "settings.ini").is_file():
        if any(re.match(r"^\s*local_?saves\s*=\s*(?:true|1)\s*(?:[#;].*)?$", ln, re.I) for ln in settings.read_text(encoding="utf-8-sig", errors="replace").splitlines()):
            return Path(profile) / "saves"
    return Path(ctx.ini) / "Saves"
def saves_exist(saves_dir):
    from modops_worldqa import _try_or
    return bool(_try_or(lambda: any(Path(saves_dir).glob("*.ess")), False))
def resolve_steps(spec, *, saves_dir): return [dict(s, repeat=(1 if saves_exist(saves_dir) else 0)) if s.get("repeat") == "saves_exist" else dict(s) for s in (spec.get("steps") or DEFAULT_STEPS)]
class KeySender:
    def __init__(self, hwnd_for_pid, closes=lambda: 0): self.hwnd_for_pid, self.closes = hwnd_for_pid, closes
    def send(self, pid, key):
        import ctypes
        from modops_worldqa import _input_types
        (code, extended), (hwnd, user32) = (SCANCODES[key]), (self.hwnd_for_pid(pid), ctypes.WinDLL("user32", use_last_error=True))
        if hwnd and user32.IsIconic(hwnd): (user32.ShowWindow(hwnd, 9), time.sleep(0.2))
        if hwnd: user32.SetForegroundWindow(hwnd)
        INPUT, KEYBDINPUT, _ = _input_types()
        for up in (False, True):
            (event := (INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x0008 | (0x0001 if extended else 0) | (0x0002 if up else 0), 0, 0))), _must_ng(user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput failed for " + key), time.sleep(0.06 if up else 0.08))
def _exec_steps(steps, sender, pid, sleep, *, check_key=False, before_key=None, sent=None, on_hook=None):
    for step in steps:
        if "wait" in step: sleep(float(step["wait"]))
        if "hook" in step and callable(on_hook): on_hook(step["hook"], pid)
        if "key" in step:
            (key := (step["key"]), _must_ng(not check_key or key in SCANCODES, "unknown key: " + str(key)), repeats := (int(step.get("repeat", 1))))
            for idx in range(repeats):
                if before_key: before_key()
                sender.send(pid, key)
                if sent is not None: sent.append(key)
                if step.get("wait_between") and idx + 1 < repeats: sleep(float(step["wait_between"]))
def drive_new_game(ctx, spec, pid, *, sender, sleep=time.sleep, now=time.monotonic, read_text=None, saves_dir=None, evidence_path=None):
    (read_text), (evidence, deadline) = (read_text or (lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))), ({"status": "STARTED", "landed": "UNVERIFIED", "sent": []}, now() + int(spec.get("timeout_seconds", 900)))
    try:
        _exec_steps(resolve_steps(spec, saves_dir=saves_dir), sender, pid, sleep, check_key=True, before_key=lambda: _must_ng(now() < deadline, "time budget exhausted"), sent=evidence["sent"])
        evidence["status"] = "SENT"
        ready = spec.get("ready_log") or {}
        if ready.get("file") and ready.get("pattern"):
            pattern = re.compile(ready["pattern"], re.M)
            while now() < deadline:
                if pattern.search(read_text(ready["file"])):
                    evidence["landed"] = "CONFIRMED"
                    break
                sleep(5)
            else: evidence["note"] = "ready log pattern not seen before the time budget"
    except (NewGameError, OSError) as exc: evidence.update(status="FAILED", error=str(exc))
    if evidence_path is not None:
        from modops_worldqa import _try_or
        _try_or(lambda: Path(evidence_path).write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"))
    return evidence
def start_in_background(ctx, spec, pid, *, sender, saves_dir, evidence_path):
    (thread := (threading.Thread(target=drive_new_game, args=(ctx, spec, pid), kwargs={"sender": sender, "saves_dir": saves_dir, "evidence_path": evidence_path}, name="modops-newgame", daemon=True)), thread.start())
    return thread
def ini_overrides(): return {"SkyrimPrefs.ini": dict(AP_AUTOSAVE_OFF)}
def type_text(sender, pid, text, *, sleep=time.sleep, _ks=KeySender.send):
    if type(sender) is KeySender and getattr(sender.send, "__func__", None) is _ks: __import__("modops_worldqa").clear_caps_lock(sleep=sleep, lease=False)  # CapsLock shifts digits too
    for char in text.lower():
        (key := ("space" if char == " " else "period" if char == "." else char), _must_ng((len(key) == 1 or key in ("space", "period")) and key in SCANCODES, "cannot type: " + repr(char)), sender.send(pid, key), sleep(0.05))
def console_command(sender, pid, text, *, sleep=time.sleep):
    (type_text(sender, pid, text, sleep=sleep), sender.send(pid, "enter"), sleep(1.0))
def _in_console(sender, pid, sleep, *cmds, hold_s=0.0):
    (closes := (getattr(sender, "closes", lambda: 0)()), sender.send(pid, "grave"), sleep(1.0))
    if getattr(sender, "closes", lambda: 0)() > closes: (sender.send(pid, "grave"), sleep(1.0))  # a loading screen reopened the console, so that grave closed it
    for cmd in cmds: console_command(sender, pid, cmd, sleep=sleep)
    if hold_s: sleep(hold_s)
    sender.send(pid, "grave")
def _console_slot(sender, pid, verb, slot, sleep, post_s=0.0):
    (_must_ng(bool(re.fullmatch(r"[a-z0-9]+", slot)), "unsafe save slot: " + slot), _in_console(sender, pid, sleep, f"{verb} {slot}", hold_s=post_s))
def console_save(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep): _console_slot(sender, pid, "save", slot, sleep, 2.0)
def console_load(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep): _console_slot(sender, pid, "load", slot, sleep)
def snapshot_saves(saves_dir):
    from modops_worldqa import _try_or
    return _try_or(lambda: {p.name: (s.st_size, s.st_mtime_ns) for p in Path(saves_dir).iterdir() if p.is_file() and (s := p.stat())}, {})
def owner_saves_untouched(before, after, slot=SAVE_SLOT):
    mine = slot.lower() + "."
    return all(after.get(name) == value for name, value in before.items() if not name.lower().startswith(mine))
def new_cycle_saves(before, after, slot=SAVE_SLOT):
    mine = slot.lower() + "."
    return sorted(name for name in after if name not in before and not name.lower().startswith(mine))
def cosave_status(saves_dir, slot=SAVE_SLOT):
    ess, skse = Path(saves_dir) / (slot + ".ess"), Path(saves_dir) / (slot + ".skse")
    try:
        (ess_size), (skse_size) = (ess.stat().st_size if ess.is_file() else 0), (skse.stat().st_size if skse.is_file() else None)
    except OSError: return {"status": "FAIL", "reason": "SAVE_UNREADABLE"}
    if not ess_size: return {"status": "FAIL", "reason": "ESS_MISSING_OR_EMPTY"}
    if skse_size is None or skse_size == 0: return {"status": "FAIL", "reason": "COSAVE_MISSING" if skse_size is None else "COSAVE_ZERO_BYTES"}
    return {"status": "PASS", "reason": "COSAVE_OK", "ess_bytes": ess_size, "skse_bytes": skse_size}
def cosave_log_gate(log_text):
    try: from modops_loggates import skse_cosave_problems
    except ImportError: return {"status": "UNVERIFIED", "reason": "SKSE_COSAVE_GATE_UNAVAILABLE", "problems": []}
    problems = [str(p) for p in skse_cosave_problems(log_text)]
    return {"status": "FAIL" if problems else "PASS", "reason": "COSAVE_LOG", "problems": problems}
def runtime_formid(load_order, plugin, local, is_light=False):
    names = [str(n) for n in load_order]
    folded = [n.casefold() for n in names]
    _must_ng(plugin.casefold() in folded, plugin + " is not in the load order")
    light = is_light if callable(is_light) else (lambda _name: bool(is_light))
    prefix = names[:folded.index(plugin.casefold())]
    if light(plugin): return "FE%03X%03X" % (sum(1 for n in prefix if light(n)), local & 0xFFF)
    (slot := (sum(1 for n in prefix if not light(n))), _must_ng(slot <= 0xFD, "plugin index out of range"))
    return "%02X%06X" % (slot, local & 0xFFFFFF)
def resolve_ap_refs(plugin_path, load_order, *, is_light=False, plugin=AP_PLUGIN):
    from modops_conflicts import COMPRESSED, PluginError, iter_records, iter_subrecords, read_tes4
    from modops_lstring import entry_text, table_entries
    from modops_plugincheck import _decompress
    (path, wanted), (direct, bases, refrs, cells, cell_name) = (Path(plugin_path), {"menu": AP_MENU_SCRIPT.encode(), "trigger": AP_TRIGGER_SCRIPT.encode()}), ({"menu": set(), "trigger": set()}, {"menu": set(), "trigger": set()}, [], {}, None)
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            header = read_tes4(handle, size)
            own, loc = len(header["masters"]), bool(header["flags"] & 0x80)
            strings = {sid: entry_text("strings", raw).decode("utf-8", "replace") for sd in [p for p in (path.parent / "Strings", path.parent / "strings") if p.is_dir()][:1] for sf in sd.iterdir() if sf.is_file() and sf.name.casefold() == f"{path.stem}_english.strings".casefold() for sid, raw in table_entries(sf.read_bytes(), "strings")} if loc else {}
            with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                    if kind in (b"NAVM", b"NAVI") or formid >> 24 != own: continue
                    (body), (base, vmad, full) = (_decompress(mm[pos + 24:end]) if flags & COMPRESSED else mm[pos + 24:end]), (None, b"", None)
                    for tag, payload in iter_subrecords(body):
                        if tag == b"VMAD": vmad = payload
                        elif tag == b"FULL" and kind == b"CELL": full = (strings.get(int.from_bytes(payload, "little"), "") if loc and len(payload) == 4 else payload.rstrip(b"\0").decode("utf-8" if loc else "cp1252", "replace"))
                        elif tag == b"NAME" and kind == b"REFR" and len(payload) == 4: base = int.from_bytes(payload, "little")
                    if kind == b"CELL": cell_name = full
                    folded = vmad.lower()
                    for label, needle in wanted.items():
                        if vmad and len(needle).to_bytes(2, "little") + needle.lower() in folded:
                            (direct if kind == b"REFR" else bases)[label].add(formid)
                            if kind == b"REFR": cells[formid] = cell_name
                    if kind == b"REFR" and base is not None:
                        (refrs.append((formid, base)), cells.setdefault(formid, cell_name))
    except (OSError, ValueError, PluginError) as exc: raise NewGameError("cannot read the AP plugin: " + type(exc).__name__) from exc
    result, names = {}, set()
    for label in wanted:
        found = direct[label] | {f for f, base in refrs if base in bases[label]}
        _must_ng(bool(found), f"AP {label} reference not found in the plugin")
        result[label] = [runtime_formid(load_order, plugin, f & 0xFFFFFF, is_light) for f in sorted(found)]
        names |= {cells.get(f) for f in found if cells.get(f)}
    result["start_cells"] = sorted(names)
    return result
def save_header(path):
    from modops_saverefs import SAVE_MAGIC, Cursor, SaveFormatError
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        cursor = Cursor(handle.read(struct.unpack("<I", handle.read(4))[0]))
    (cursor.number("<I"), cursor.number("<I"))
    return {"player": cursor.wstring(header=True), "level": cursor.number("<I"), "location": cursor.wstring(header=True), "date": cursor.wstring(header=True)}
def landing_from_ess(path, active, *, markers=START_MARKERS, plugin=AP_PLUGIN, exact=()):
    from modops_saverefs import save_details
    try: header = save_header(path)
    except (OSError, ValueError, ImportError, struct.error): return {"status": "UNVERIFIED", "reason": "ESS_UNREADABLE"}
    detail = save_details(path)
    if not detail.get("verified"): return {"status": "UNVERIFIED", "reason": "ESS_PLUGIN_TABLE_UNREADABLE", **header}
    table, active_folded = detail["full"] + detail["light"], {str(n).casefold() for n in active}
    (missing := ([p for p in table if p.casefold() not in active_folded]), result := ({**header, "plugins": len(table), "missing_masters": missing}))
    if missing: return {**result, "status": "FAIL", "reason": "MISSING_MASTERS"}
    if plugin.casefold() not in {p.casefold() for p in table}: return {**result, "status": "UNVERIFIED", "reason": "AP_NOT_IN_PLUGIN_TABLE"}
    (location := (header["location"].strip()), folded := (location.casefold()))
    if not location or set(location) <= {"?"} or folded in {str(m).casefold() for m in exact} or any(m in folded for m in markers): return {**result, "status": "UNVERIFIED", "reason": "STILL_IN_START_CELL"}
    return {**result, "status": "PASS", "reason": "LANDED"}
def prove_landing(sender, pid, *, saves_dir, active, deadline, sleep=time.sleep, now=time.monotonic, slot=SAVE_SLOT, newer_than_ns=0, markers=START_MARKERS, interval=10, exact=()):
    ess, result = Path(saves_dir) / (slot + ".ess"), {"status": "UNVERIFIED", "reason": "NO_SAVE_BEFORE_DEADLINE"}
    while True:
        (console_save(sender, pid, slot, sleep=sleep), sleep(2.0))
        if ess.is_file() and ess.stat().st_mtime_ns > newer_than_ns:
            result = landing_from_ess(ess, active, markers=markers, exact=exact)
            if result["status"] in ("PASS", "FAIL"): return result
        if now() >= deadline: return result
        sleep(interval)
def drive_ap(sender, pid, refs, *, choice_keys=("down", "enter"), judge=None, sleep=time.sleep, on_hook=None):
    if callable(on_hook): on_hook("before_ap_menu", pid)
    (_in_console(sender, pid, sleep, "prid " + refs["menu"][0], "activate player"), sleep(3.5))
    if callable(on_hook): on_hook("ap_menu", pid)
    _must_ng(judge is None or judge("menu") is not False, "AP menu was not shown")
    for key in choice_keys:
        (sender.send(pid, key), sleep(1.0))
    (sleep(2.5), _in_console(sender, pid, sleep, "player.moveto " + refs["trigger"][0]))
    if callable(on_hook): on_hook("after_moveto", pid)
    sleep(5.0)
def _unlink_save_pair(saves: Path, stem: str):
    for suffix in (".ess", ".skse"): (saves / (stem + suffix)).unlink(missing_ok=True)
def run_ap_cycle(spec, *, saves_dir, active, refs, launch, close, sender, read_skse_log, judge=None, sleep=time.sleep, now=time.monotonic, slot=SAVE_SLOT, on_hook=None):
    markers = tuple(spec.get("start_location_markers") or START_MARKERS)
    exact, saves, budget = tuple(refs.get("start_cells") or ()), Path(saves_dir), int(spec.get("timeout_seconds", 900))
    evidence, open_pids = {"status": "UNVERIFIED", "steps": []}, []
    (_unlink_save_pair(saves, slot), before := (snapshot_saves(saves)))
    def start():
        (pid := (launch()), open_pids.append(pid))
        return pid
    def shut(pid):
        if pid in open_pids:
            (open_pids.remove(pid), close(pid))
    try:
        pid = start()
        if callable(on_hook): on_hook("main_menu", pid)
        _exec_steps(resolve_steps({"steps": MENU_STEPS}, saves_dir=saves), sender, pid, sleep, on_hook=on_hook)
        sleep(float(spec.get("ap_start_wait", 30)))
        drive_ap(sender, pid, refs, judge=judge, sleep=sleep, on_hook=on_hook)
        evidence["steps"].append("ap_driven")
        first = prove_landing(sender, pid, saves_dir=saves, active=active, deadline=now() + budget, sleep=sleep, now=now, slot=slot, markers=markers, exact=exact)
        evidence["landing"], evidence["cosave"] = first, cosave_status(saves, slot)
        shut(pid)
        if first["status"] != "PASS" or evidence["cosave"]["status"] != "PASS": evidence["status"] = "FAIL" if "FAIL" in (first["status"], evidence["cosave"]["status"]) else "UNVERIFIED"
        else:
            (stamp := ((saves / (slot + ".ess")).stat().st_mtime_ns), pid := (start()), sleep(6.0))
            if callable(on_hook): on_hook("reload_menu", pid)
            (console_load(sender, pid, slot, sleep=sleep), sleep(float(spec.get("load_wait", 45))))
            if callable(on_hook): on_hook("after_load", pid)
            second = prove_landing(sender, pid, saves_dir=saves, active=active, deadline=now() + budget, sleep=sleep, now=now, slot=slot, newer_than_ns=stamp, markers=markers, exact=exact)
            evidence.update(reload=second, reload_cosave=cosave_status(saves, slot), cosave_log=cosave_log_gate(read_skse_log()))
            shut(pid)
            statuses = (second["status"], evidence["reload_cosave"]["status"], evidence["cosave_log"]["status"])
            evidence["status"] = "FAIL" if "FAIL" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "PASS")
    except Exception as exc: evidence.update(status="FAIL", error=f"{type(exc).__name__}: {exc}")
    finally:
        from modops_worldqa import _try_or
        for pid in list(open_pids): _try_or(lambda p=pid: shut(p), None, Exception, lambda exc: (evidence.setdefault("close_errors", []).append(f"{type(exc).__name__}: {exc}"), evidence.update(status="FAIL")))
    after = snapshot_saves(saves)
    untouched, created = owner_saves_untouched(before, after, slot), new_cycle_saves(before, after, slot)
    evidence.update(owner_saves_untouched=untouched, cycle_saves=created)
    for name in created: _unlink_save_pair(saves, name.rsplit(".", 1)[0])
    if not untouched: evidence["status"] = "FAIL"
    return evidence
