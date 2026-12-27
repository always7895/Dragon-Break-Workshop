"""In-world QA: enter a disposable world, walk, idle, and name the mod behind a crash."""
from __future__ import annotations
import base64, contextlib, copy, ctypes, datetime as dt, json, math, os, re, shutil, stat, statistics, struct, subprocess, sys, threading, time, uuid, zipfile, zlib
from ctypes import wintypes
from pathlib import Path
import modops_visits
from modops_shared import (_err, _unverified, atomic_replace_bytes, checked_win32, DesktopLeaseError, game_launch_env, hash_file, read_json, read_json_or, require_desktop_lease,
    run_hidden, wapi, write_json)
from modops_size import SMOKE
SCENARIO_CELL, WORLD_SIGNAL_CALIBRATED = "riverwood", False
WORLD_TIMEOUT, MENU_STALL_SAMPLE_EVERY, MENU_COC_RESEND_AT, WORLD_SETTLE = 300, 30, 120, 4
WALK_SECONDS, IDLE_SECONDS, CHECK_EVERY, SAMPLE_EVERY, DUMP_WAIT, HOLD_SLICE_MS = 5, 5, 3, 15, 20, 100
NATIVE_REQUEST_TIMEOUT_S, AUTOSAVE_TIMER_WARN_S, PERF_EXTENSION_MAX_S = 6.0, 540, 40
NATIVE_RERUN_ERRORS = ("NATIVE_REPLY_TIMEOUT", "NATIVE_REQUEST_PUBLISH_TIMEOUT")
ATTACK_LATCH_S, ATTACK_EVENT_QUIET_MS = 2.5, 800
NATIVE_CONTROLS_WAIT_S, NATIVE_READY_WAIT_S, ACTION_QA_BUDGET_S = 20.0, 5.0, 300.0
CAMERA_JUDGED_GROUPS = ("third_person", "jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames")
CAMERA_RECHECK_GROUPS, CAMERA_ONLY_REASONS = CAMERA_JUDGED_GROUPS, ("QA_SPOT_UNVERIFIED", "QA_SPOT_REFUSED", "CAMERA_FRAME_UNVERIFIED")
QA_SPOT = {"x": 18450.0, "y": -47085.0, "z": -100.0, "yaw": 1.5707964}
QA_SPOT_XY_TOLERANCE, QA_SPOT_Z_TOLERANCE, QA_SPOT_YAW_TOLERANCE = 150.0, 200.0, 0.35
THIRD_PERSON_ZOOM_DETENTS, CAMERA_FRAME_ZOOM_MIN, CAMERA_ZOOM_SETTLE_EPS = 12, 0.95, 0.02
CAMERA_FRAME_PITCH_MIN, CAMERA_FRAME_PITCH_MAX = -0.10, 0.35
SPRINT_OBSERVE_S, SPRINT_RETAP_S, SPRINT_MAX_RETAPS = 9.5, 1.5, 3
CRASH_REASONS = {"PROCESS_EXIT", "NEW_CRASH_LOG", "DLL_DIALOG", "GAME_CRASH_WER_CLONE"}
SAVE_CHECK_CYCLES_MAX, FREEZING, THAWING = 32, b"VM is freezing...", b"VM is thawing..."
DRIVER_ERRORS = (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired)
BACKUP_SUFFIX, ABSENT_SUFFIX = ".modops-worldqa", ".modops-worldqa-absent"
PROFILE_INIS, PROFILE_LISTS = ("Skyrim.ini", "SkyrimPrefs.ini"), ("modlist.txt", "plugins.txt")
QA_MOD_PREFIX, COC_TOOL = "ModOps QA - ", "modops_qa_coc"
COC_MOD, COC_DLL, COC_LOG = QA_MOD_PREFIX + "ModOpsQACoc", "SKSE/Plugins/ModOpsQACoc.dll", "ModOpsQACoc.log"
MAIN_MENU_SETTLE_S, MAIN_MENU_SIGNAL_WAIT_S = 1.0, 20.0
PERF_RESUME_SETTLE_S = 0.4  # drains DWM frames before the walk sample
QA_COC_ROOT = Path(__file__).resolve().parent / "qa_coc"
QA_COC_SOURCE, QA_COC_BUILT_DLL = QA_COC_ROOT / "ModOpsQACoc.cpp", QA_COC_ROOT / "dist" / "ModOpsQACoc.dll"
LEGACY_COC_MOD, LEGACY_COC_DLL, LEGACY_COC_INI = QA_MOD_PREFIX + "COC On Load", "SKSE/Plugins/CocOnLoad.dll", "SKSE/Plugins/CocOnLoad.ini"
QA_COC_UPSTREAM_COMMIT, QA_COC_COMMONLIB_COMMIT = "7b27b1c44659d5e67e94e733d0800eda02b6ac49", "786b514953853a9a75bd8fe990d1e6b977d7809d"
_COC_REJECTED = re.compile(r"(?i)disabled|incompatible|could(?:n't| not) load|failed to load|must be recompiled|no version data|not a valid plugin|crashed during")
AUTOSAVE_OFF = {("MAIN", "bSaveOnPause"): "0", ("MAIN", "bSaveOnTravel"): "0", ("MAIN", "bSaveOnWait"): "0", ("MAIN", "bSaveOnRest"): "0", ("SaveGame", "fAutosaveEveryXMins"): "9999"}
SCAN = {"W": 0x11, "S": 0x1F, "LShift": 0x2A, "LCtrl": 0x1D, "F12": 0x58, "Enter": 0x1C, "Grave": 0x29, "C": 0x2E, "O": 0x18, "Space": 0x39, "R": 0x13, "I": 0x17, "V": 0x2F, "CapsLock": 0x3A, "E": 0x12, "D": 0x20, "A": 0x1E, "M": 0x32, "P": 0x19,
        "Q": 0x10, "H": 0x23, "K": 0x25, "L": 0x26, "F": 0x21, "LAlt": 0x38, "Escape": 0x01, "Minus": 0x0C, "J": 0x24, "B": 0x30, "Z": 0x2C, "Tab": 0x0F, "Up": 0xC8, "Down": 0xD0, "Left": 0xCB, "Right": 0xCD, "T": 0x14, "U": 0x16, "G": 0x22, "N": 0x31, "X": 0x2D,
        "Y": 0x15, "Period": 0x34, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06, "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B}
QA_SAVE_NAME = "modopsqasavecheck"
SAVE_CHECK_SAVE_TIMEOUT, SAVE_CHECK_LOAD_TIMEOUT, SAVE_CHECK_STABLE_SECONDS, SAVE_CHECK_POST_SECONDS = 90.0, 180.0, 2.0, 8.0
VISION_MAX_W, VISION_MAX_B = 1280, 2_500_000  # Chinese HUD text is unreadable below 1280x720
SAVE_CHECK_GATE_SAVE_S, SAVE_CHECK_GATE_LOAD_S = 30.0, 60.0
CONSOLE_STILL_GRID_NOISE, CONSOLE_CLOSED_MATCH_MIN_CORR = 0.48, 0.85
CONSOLE_REQUIRED_WALK_CHECKS, _INPUT_TYPES = ("walk_completed", "walk_grid_changed", "walk_shape_changed", "foreground_entire_walk"), None
def _fnum(v): return type(v) is int or (type(v) is float and math.isfinite(v))
def _try_or(fn, default=None, exc=(OSError, ValueError), on_err=None):
    try: return fn()
    except exc as err: return on_err(err) if on_err else default
def _must(ok, err, cls=None, status=None):
    if not ok: raise (cls(err) if cls else (ActionQAError(err, status) if status else ActionQAError(err)))
def _pearson(xs, ys):
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    vx, vy = sum((x - mx) ** 2 for x in xs), sum((y - my) ** 2 for y in ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy) if vx >= 1e-8 and vy >= 1e-8 else None
def _qa_step_guard(sender, started, budget_s, focus_wait_s, health_check, window_state, clock, sleep, budget_exc):
    if clock() - started > budget_s: raise budget_exc()
    waited = clock()
    while True:
        try:
            sender.guard()
            break
        except Exception as exc:
            if type(exc).__name__ != "ForegroundLost" or clock() - waited > focus_wait_s: raise
            if health_check(): raise RuntimeError("GAME_HEALTH_FAILED")
            sleep(0.5)
    if health_check(): raise RuntimeError("GAME_HEALTH_FAILED")
    if window_state().get("hung") is not False: raise RuntimeError("GAME_WINDOW_HUNG")
def run_save_check_cycles(one_check, cycles, *, clock=time.monotonic):
    outcome, records = None, []
    for number in range(1, max(1, cycles) + 1):
        started, outcome = clock(), one_check(number)
        records.append({"cycle": number, "status": outcome.get("status"), "reason": outcome.get("reason"), "timings": outcome.get("timings"), "elapsed_s": round(clock() - started, 2)})
        if outcome.get("status") != "PASS": break
    return outcome, records
def diagnostic_knobs(ctx):
    raw = getattr(ctx, "local_settings", None)
    settings = raw if isinstance(raw, dict) else {}
    cycles, skip = settings.get("save_check_cycles", 1), settings.get("skip_ui_menus", False)
    _must(type(cycles) is int and 1 <= cycles <= SAVE_CHECK_CYCLES_MAX, f"local-settings save_check_cycles must be an integer 1..{SAVE_CHECK_CYCLES_MAX}", ValueError)
    _must(type(skip) is bool, "local-settings skip_ui_menus must be boolean (true or false)", ValueError)
    return cycles, skip
def main_menu_frame_when_rendered(log_lines, capture, *, settle_s, sleep=time.sleep):
    if not any("event=QA_MAIN_MENU_READY" in line for line in log_lines): return None
    sleep(settle_s)
    return capture()
def _sidecars(path: Path): return Path(f"{path}{BACKUP_SUFFIX}"), Path(f"{path}{ABSENT_SUFFIX}")
def restore_stale(path):
    path = Path(path)
    backup, absent = _sidecars(path)
    if backup.is_file(): return (path.write_bytes(backup.read_bytes()), backup.unlink(), True)[-1]
    if absent.is_file(): return (path.unlink(missing_ok=True), absent.unlink(), True)[-1]
    return False
def restore_stale_overrides(profile_dir): return [n for n in PROFILE_INIS + PROFILE_LISTS + ("loadorder.txt", "SkyrimCustom.ini") if restore_stale(Path(profile_dir) / n)]
class RestoreFailed(OSError): pass
QA_CONSOLE = re.compile(rb"(?i)coc riverwood|(?:save|load) modops\w+|prid [0-9a-f]+|activate player|player\.moveto [0-9a-f]+")
class ProfileFile:
    def __init__(self, path: Path): self.path, self.original, self.applied = Path(path), None, False
    def render(self, text): return None
    def _restore_or_fail(self, label, unlink=None):
        try:
            if unlink is not None: unlink.unlink(missing_ok=True)
            restore_stale(self.path)
        except OSError as exc: raise RestoreFailed(f"{self.path}: {label}: {exc}") from exc
    def __enter__(self):
        self._restore_or_fail("stale override not restored")
        self.original = self.path.read_bytes() if self.path.is_file() else None
        text = self.original.decode("utf-8-sig") if self.original is not None and type(self).render is not ProfileFile.render else ""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        backup, absent = _sidecars(self.path)
        staging = Path(f"{backup}.tmp")
        try:
            if self.original is None: absent.write_bytes(b"")
            else:
                staging.write_bytes(self.original)
                os.replace(staging, backup)
            self.applied = True
            if (rendered := self.render(text)) is not None: self.path.write_bytes(rendered)
        except BaseException:
            self.applied = False
            self._restore_or_fail("rollback failed", staging)
            raise
        return self
    def __exit__(self, *_exc):
        if self.applied:
            self._restore_or_fail("restore failed")
            self.applied = False
        return False
class ProfileIni(ProfileFile):
    def __init__(self, path: Path, settings: dict):
        super().__init__(path)
        self.settings = settings
    def render(self, text):
        from modops_stability import _section_values
        return _section_values(text, self.settings).encode("utf-8")
class QaModList(ProfileFile):
    def __init__(self, path, mods=(COC_MOD,), disable=()):
        super().__init__(path)
        self.mods, self.disable = tuple(mods), {name.casefold() for name in disable}
    def render(self, text):
        _must(self.original is not None, f"{self.path}: no modlist to enable the QA mods in", FileNotFoundError)
        newline, names = ("\r\n" if "\r\n" in text else "\n"), {mod.casefold() for mod in self.mods}
        lines = [("-" + ln[1:]) if ln[:1] == "+" and ln.strip()[1:].casefold() in self.disable else ln for ln in text.splitlines(keepends=True) if not (ln[:1] in ("+", "-") and ln.strip()[1:].casefold() in names)]
        if (top := next((i for i, ln in enumerate(lines) if not ln.startswith("#")), len(lines))) and not lines[top - 1].endswith("\n"): lines[top - 1] += newline
        for mod in reversed(self.mods): lines.insert(top, f"+{mod}{newline}")
        return "".join(lines).encode("utf-8")
class ConsoleHistory(ProfileFile):
    """Restores the newest history minus the QA commands, so lines typed after a killed run survive."""
    def _restore_or_fail(self, label, unlink=None):
        backup, absent = _sidecars(self.path)
        if self.path.is_file() and (backup.is_file() or absent.is_file()):
            old, now = (p.read_bytes().splitlines(keepends=True) if p.is_file() else [] for p in (backup, self.path))
            seen = next(k for k in range(min(len(old), len(now)), -1, -1) if old[len(old) - k:] == now[:k])
            if new := [ln for ln in now[seen:] if not QA_CONSOLE.fullmatch(ln.strip()) and ln.strip().decode("utf-8", "replace") not in _visit_commands()]: (backup.write_bytes(b"".join((old + new)[-50:])), absent.unlink(missing_ok=True))
        super()._restore_or_fail(label, unlink)
class SessionSaves:
    """Around every QA session: the saves it made go, changed or missing ones come back from the backup made before the launch."""
    def __init__(self, ctx, note):
        self.backups, self.note, self.folders = getattr(ctx, "backup", None), note, {"formal": Path(ctx.ini) / "Saves", "profile": Path(ctx.profile_dir) / "saves"}
    stamp = staticmethod(lambda path: (s.st_size, round(s.st_mtime, 2)) if path.is_file() and (s := path.stat()) else None)
    def look(self): return {(label, p.name): stamp for label, folder in self.folders.items() if folder.is_dir() for p in folder.iterdir() if (stamp := self.stamp(p))}
    def __enter__(self): self.before = self.look()
    def __exit__(self, *_exc):
        if _try_or(_stability().skyrim_pids, True, Exception): return self.note.update(session_saves={"skipped": "SKYRIM_RUNNING"})
        now, done = self.look(), {"removed": [], "restored": [], "lost": []}
        for key in sorted({*now, *self.before}):
            if now.get(key) == (want := self.before.get(key)): continue
            target, kept = self.folders[key[0]] / key[1], [b for b in Path(self.backups or ".").glob("saves-*/" + key[0]) if want and self.stamp(b / key[1]) == want]
            act = target.unlink if want is None else (lambda k=kept, t=target: (t.parent.mkdir(exist_ok=True), shutil.copy2(k[0] / t.name, t))) if kept else None
            done["lost" if act is None or _try_or(lambda: (act(), True)[1], False) is False else "removed" if want is None else "restored"].append(key[1])
        self.note["session_saves"] = done
        if any(done.values()): print(f"[saves] 測試存檔已移除 {len(done['removed'])} 個，原有存檔已還原 {len(done['restored'])} 個" + ("；無法處理：" + "、".join(done["lost"]) if done["lost"] else ""))
def ini_overrides(): return {"Skyrim.ini": {("Papyrus", "bEnableLogging"): "1", ("Interface", "bShowTutorials"): "0"}, "SkyrimPrefs.ini": AUTOSAVE_OFF}
class QaToolError(Exception): pass
def qa_tool(ctx):
    import modops
    try:
        b = modops.load_json(ctx.catalogue)["qa_tools"][COC_TOOL]
        up, cl, d_sha, s_sha = b["upstream_commit"], b["commonlib_commit"], b["dll_sha256"], b["source_sha256"]
        _must(up == QA_COC_UPSTREAM_COMMIT and cl == QA_COC_COMMONLIB_COMMIT and all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in (d_sha, s_sha)), "invalid local DLL/source SHA256 or source commit pin", ValueError)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc: raise QaToolError(f"catalogue qa_tools.{COC_TOOL} is unusable: {type(exc).__name__}: {exc}") from exc
    return {"commit": up, "commonlib_commit": cl, "dll_sha256": d_sha, "source_sha256": s_sha}
def _write_atomic(path: Path, data: bytes): atomic_replace_bytes(path, data)
def _skse_header_summary(dll_path):
    info = _stability().parse_skse_version(dll_path)
    header = {k: info.get(k) for k in ("status", "reason", "address_library_independent", "signature_independent", "exact_runtime_match")}
    header["runtime_versions"] = sorted(set(info.get("runtime_versions") or []))
    return info, header
def ensure_qa_mod(ctx):
    import modops
    tool = qa_tool(ctx)
    for path, digest in ((QA_COC_SOURCE, tool["source_sha256"]), (QA_COC_BUILT_DLL, tool["dll_sha256"])):
        _must(path.is_file(), f"pinned local QA file is missing: {path}", QaToolError)
        _must(modops.sha256(path) == digest, f"SHA256 mismatch for pinned local QA file: {path}", QaToolError)
    info, header = _skse_header_summary(QA_COC_BUILT_DLL)
    _must(info.get("status") == "HEADER_OK" and info.get("compatible"), f"{COC_DLL}: SKSE header does not declare this runtime ({info.get('status')}: {info.get('reason')})", QaToolError)
    target = Path(ctx.mo2) / "mods" / COC_MOD
    dll = target / COC_DLL
    if target.is_dir():
        unexpected = [p for p in target.rglob("*") if p.is_file() and p != dll]
        _must(not unexpected, "unexpected file inside owned QA mod: " + (str(unexpected[0]) if unexpected else ""), QaToolError)
    if not dll.is_file() or modops.sha256(dll) != tool["dll_sha256"]: (dll.parent.mkdir(parents=True, exist_ok=True), _write_atomic(dll, QA_COC_BUILT_DLL.read_bytes()))
    return {"mod": COC_MOD, "commit": tool["commit"], "commonlib_commit": tool["commonlib_commit"], "sha256": tool["dll_sha256"], "header": header}
def prepare_plain_launch_qa(ctx):
    import modops
    rels = (COC_DLL, LEGACY_COC_DLL, LEGACY_COC_INI)
    _must(getattr(ctx, "game", None) is not None, "plain-profile QA safety requires a verified game root", modops.ModopsError)
    loose = [str(root / rel) for root in (Path(ctx.mo2) / "overwrite", Path(ctx.game) / "Data") for rel in rels if (root / rel).is_file()]
    _must(not loose, f"plain-profile QA files outside owned QA mods: {', '.join(loose)}; remove or isolate them before launch", modops.ModopsError)
    if not (modlist := Path(ctx.profile_dir) / "modlist.txt").is_file(): return {"disabled": [], "snapshot": None, "restore_command": None}
    before = modlist.read_bytes()
    bom, modified, disabled = b"\xef\xbb\xbf" if before.startswith(b"\xef\xbb\xbf") else b"", [], []
    for line in before[len(bom):].splitlines(keepends=True):
        if not line.startswith(b"+"):
            modified.append(line)
            continue
        name = line[1:].strip().decode("utf-8-sig", "replace")
        owned, contents = name.casefold().startswith(QA_MOD_PREFIX.casefold()), [rel for rel in rels if (Path(ctx.mo2) / "mods" / name / rel).is_file()]
        _must(not (contents and not owned), f"QA payload in non-QA mod {name}: {', '.join(contents)}; refusing to disable a possibly save-critical mod automatically", modops.ModopsError)
        modified.append((b"-" + line[1:]) if owned else line)
        if owned: disabled.append(name)
    if not disabled: return {"disabled": [], "snapshot": None, "restore_command": None}
    snap = modops.snapshot(ctx)
    atomic_replace_bytes(modlist, bom + b"".join(modified), durable=True)
    command = f'python -B "{Path(modops.__file__)}" restore --snapshot "{snap}"'
    print(f"[launch] disabled QA-only mods: {', '.join(disabled)}; snapshot: {snap}; restore: {command}")
    return {"disabled": disabled, "snapshot": str(snap), "restore_command": command}
class ForegroundLost(Exception):
    def __init__(self, message, *, owner_input_at_loss=False):
        super().__init__(message)
        self.owner_input_at_loss = owner_input_at_loss
def _foreground_pid():
    if os.name != "nt": return None
    u = ctypes.WinDLL("user32", use_last_error=True)
    if not (hwnd := wapi(u, "GetForegroundWindow", wintypes.HWND)()): return None
    owner = wintypes.DWORD()
    wapi(u, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))(hwnd, ctypes.byref(owner))
    return owner.value or None
def _input_types():
    global _INPUT_TYPES
    if _INPUT_TYPES is None:
        class KEYBDINPUT(ctypes.Structure): _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
        class INPUT(ctypes.Structure):
            class _U(ctypes.Union): _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]
            _anonymous_, _fields_ = ("u",), [("type", wintypes.DWORD), ("u", _U)]
        _INPUT_TYPES = (INPUT, KEYBDINPUT, MOUSEINPUT)
    return _INPUT_TYPES
class InputNotSent(OSError): pass
def _send_input(inp, msg): _must(ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp)) == 1, msg, InputNotSent)
def _send_scan(code, up):
    INPUT, KEYBDINPUT, _ = _input_types()
    _send_input(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x8 | (0x1 if code > 0x7F else 0) | (0x2 if up else 0), 0, 0)), "SendInput scan code failed")
def _send_caps_vk(up):
    INPUT, KEYBDINPUT, _ = _input_types()
    _send_input(INPUT(type=1, ki=KEYBDINPUT(0x14, 0x3A, 0x2 if up else 0, 0, 0)), "SendInput VK_CAPITAL failed")
def clear_caps_lock(*, sleep=time.sleep, lease=True, get_state=None, send_vk=None, on_emit=None):
    """Toggle CapsLock off: the game treats it as Shift for every scan code."""
    if os.name != "nt" and (get_state is None or send_vk is None): return False
    read = get_state or (lambda: ctypes.WinDLL("user32", use_last_error=True).GetKeyState(0x14))
    if not (int(read()) & 1): return False
    if lease: require_desktop_lease("worldqa_caps_lock")
    (emit := send_vk or _send_caps_vk)(False)
    try: sleep(0.06)
    finally: (emit(True), on_emit and on_emit())  # never leave VK_CAPITAL held down
    sleep(0.04)
    return not (int(read()) & 1)
def _send_mouse(dx, dy):
    INPUT, _, MOUSEINPUT = _input_types()
    _send_input(INPUT(type=0, mi=MOUSEINPUT(dx, dy, 0, 0x1, 0, 0)), "SendInput mouse movement failed")
def _send_button(name, up):
    INPUT, _, MOUSEINPUT = _input_types()
    _send_input(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[name][bool(up)], 0, 0)), "SendInput mouse button failed")
def _send_wheel_raw(delta):
    INPUT, _, MOUSEINPUT = _input_types()
    _send_input(INPUT(type=0, mi=MOUSEINPUT(0, 0, delta & 0xFFFFFFFF, 0x0800, 0, 0)), "SendInput mouse wheel failed")
class InputSender:
    def __init__(self, pid, *, foreground_pid=None, foreground_hwnd=None, main_hwnd=None, last_input=None, send_scan=None, send_mouse=None, send_button=None, send_wheel=None, sleep=None, clock=None, epoch=None):
        self.pid = pid
        self._foreground_pid, self._foreground_hwnd, self._main_hwnd = foreground_pid or _foreground_pid, foreground_hwnd or _foreground_hwnd, main_hwnd or _skyrim_hwnd
        self._strict_hwnd = foreground_pid is None or foreground_hwnd is not None or main_hwnd is not None
        self._last_input, self._last_injected_tick = last_input or _stability()._last_input_tick, None
        self._send_scan, self._send_mouse, self._send_button, self._send_wheel = send_scan or _send_scan, send_mouse or _send_mouse, send_button or _send_button, send_wheel or _send_wheel_raw
        self._sleep, self._clock, self._epoch = sleep or time.sleep, clock or time.monotonic, epoch or time.time
        self.key_events, self.key_events_dropped, self.refused, self.sent = [], 0, 0, 0
    def guard(self):
        target = self._main_hwnd(self.pid) if self._strict_hwnd else None
        if self._foreground_pid() != self.pid or (self._strict_hwnd and (not target or self._foreground_hwnd() != target)):
            self.refused += 1
            last = self._last_input() if self._strict_hwnd else None
            raise ForegroundLost(f"foreground is not the main HWND of Skyrim PID {self.pid}", owner_input_at_loss=bool(last is not None and self._last_injected_tick is not None and last != self._last_injected_tick))
    def _mark_sent(self):
        if self._strict_hwnd: self._last_injected_tick = self._last_input()
    def _trace_scan(self, code, up):
        attempted, result = self._clock(), "SENT"
        try: self._send_scan(code, up)
        except BaseException:
            result = "ERROR"
            raise
        finally:
            rec = {"scan": code, "direction": "up" if up else "down", "result": result, "attempted_monotonic_s": attempted, "monotonic_s": self._clock(), "epoch_s": self._epoch()}
            if len(self.key_events) < 1024: self.key_events.append(rec)
            else: self.key_events_dropped += 1
    def _hold(self, ms):
        left = ms
        while left > 0:
            step = min(HOLD_SLICE_MS, left)
            self._sleep(step / 1000)
            left -= step
            self.guard()
    def _emit(self, lease, act, *, post_guard=True):
        require_desktop_lease(lease)
        self.guard()
        act()
        self.sent += 1
        self._mark_sent()
        if post_guard and self._strict_hwnd: self.guard()
    def _hold_during(self, hold_ms, during, first_cap, deduct=False):
        first = min(first_cap, hold_ms) if during else hold_ms
        self._hold(first)
        if during:
            t0 = self._clock()
            during()
            self._hold(max(0, hold_ms - first - (max(0, int((self._clock() - t0) * 1000)) if deduct else 0)))
    def _press(self, codes, hold_ms, during=None, lead_ms=0, until=None):
        pressed = []
        try:
            for index, code in enumerate(codes):
                require_desktop_lease("worldqa_scan_down")
                self.guard()
                _must(until is None or self._clock() + (lead_ms / 1000 if index == 0 else 0) < until, "SPRINT_OBSERVATION_DEADLINE")
                pressed.append(code)
                try: self._trace_scan(code, False)
                except InputNotSent:
                    pressed.pop()
                    raise
                self.sent += 1
                self._mark_sent()
                if self._strict_hwnd: self.guard()
                if index == 0 and lead_ms: self._hold(lead_ms)
            self._hold_during(hold_ms, during, 200, deduct=True)
        finally:
            error = None
            for code in reversed(pressed):
                try:
                    self._trace_scan(code, True)
                    self._mark_sent()
                except BaseException as exc: error = error or exc
            if error: raise error
    def key(self, name, hold_ms=80, *, during=None): self._press([SCAN[name]], hold_ms, during)
    def chord(self, names, hold_ms, *, during=None): self._press([SCAN[n] for n in names], hold_ms, during)
    def sprint(self, sprint_scan, hold_ms, *, during=None, until=None):
        _must(type(sprint_scan) is int and 1 <= sprint_scan < 0xFF and sprint_scan != SCAN["W"], "invalid sprint scan code", ValueError)
        self._press([SCAN["W"], sprint_scan], hold_ms, during, lead_ms=300, until=until)
    def retap(self, code, gap_ms=120):
        _must(type(code) is int and 1 <= code < 0xFF, "invalid scan code", ValueError)
        require_desktop_lease("worldqa_scan_retap")
        self.guard()
        self._trace_scan(code, True)
        self._mark_sent()
        self._hold(gap_ms)
        self._trace_scan(code, False)
        self.sent += 1
        self._mark_sent()
    def button(self, name, hold_ms=80, *, during=None, first_ms=600):
        pressed = False
        try:
            require_desktop_lease("worldqa_button_down")
            self.guard()
            pressed = True
            try: self._send_button(name, False)
            except InputNotSent:
                pressed = False
                raise
            self.sent += 1
            self._mark_sent()
            self.guard()
            self._hold_during(hold_ms, during, first_ms)
        finally:
            if pressed:
                self._send_button(name, True)
                self._mark_sent()
    def wheel(self, detents):
        _must(type(detents) is int and -6 <= detents <= 6 and detents != 0, "bounded nonzero wheel detents required", ValueError)
        for _ in range(abs(detents)): self._emit("worldqa_mouse_wheel", lambda: self._send_wheel(-120 if detents < 0 else 120))
    def mouse(self, dx, dy, steps=10):
        for _ in range(steps):
            self._emit("worldqa_mouse", lambda: self._send_mouse(dx // steps, dy // steps))
            self._sleep(0.01)
def _type_console_chars(sender, command, sleep, *, guard_each=False):
    fast = callable(getattr(type(raw := getattr(sender, "_sender", sender)), "_press", None))
    if getattr(raw, "_send_scan", None) is _send_scan: (sender.guard(), clear_caps_lock(sleep=sleep, on_emit=getattr(raw, "_mark_sent", None)))
    for i, char in enumerate(command):
        if guard_each: sender.guard()
        code = "Space" if char == " " else char.upper()
        sender.key(code, 20) if fast else sender.key(code)
        if i + 1 < len(command): (sleep(0.04), sender.guard())
def _record_shot(target, key, raw):
    frame = raw if isinstance(raw, dict) else {"error": "CAPTURE_UNAVAILABLE"}
    target["screenshots"][key] = frame.get("path")
    if frame.get("error"): target.setdefault("screenshot_errors", {})[key] = frame["error"]
    return frame
def resend_coc_from_menu(sender, *, menu_frame=None, capture=None, sleep=None):
    command, pre_sent = "coc riverwood", sender.sent
    ev = {"command": command, "screenshots": {}, "menu_visual": menu_stall_visual_proof(menu_frame), "console_open_proof": None, "typed_console_proof": None, "news_overlay_checks": {}, "keys": 0, "command_at": None}
    def finish(status, reason, **details):
        ev.update(status=status, reason=reason, keys=sender.sent - pre_sent, partial=sender.sent > pre_sent, **details)
        return ev
    if ev["menu_visual"]["state"] != "MAIN_MENU" or capture is None: return finish("REFUSED", "MAIN_MENU_NOT_PROVEN")
    if not ev["menu_visual"]["unobscured"]: return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
    sleep = sleep or time.sleep
    def shot(label, check_news=False):
        frame = _record_shot(ev, label, capture("menu-resend-" + label))
        if not check_news: return frame, False
        news = ev["news_overlay_checks"][label] = menu_stall_news_overlay_proof(frame)
        return frame, news["matched"]
    def guard_key(k, wait_s=0.0):
        sender.guard()
        sender.key(k)
        if wait_s: (sleep(wait_s), sender.guard())
    try:
        sender.guard()
        orig, _ = shot("before")
        ready = ev["fresh_menu_visual"] = menu_stall_visual_proof(orig)
        if ready["state"] != "MAIN_MENU" or not ready["unobscured"]: return finish("REFUSED", "MAIN_MENU_NOT_PROVEN" if ready["state"] != "MAIN_MENU" else "MAIN_MENU_NEWS_BLOCKING")
        guard_key("Grave", 0.6)
        opened, blocked = shot("open", True)
        if blocked: return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        sleep(1.5)
        sender.guard()
        paused, blocked = shot("open-paused", True)
        if blocked: return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        proof = ev["console_open_proof"] = _console_open_proof(orig, opened, paused, {"verified": True, "source": "unobscured_main_menu"})
        if proof["reason"] != "OPEN_PROOF": return finish("REFUSED", "MAIN_MENU_CONSOLE_NOT_PROVEN")
        _type_console_chars(sender, command, sleep, guard_each=True)
        sender.guard()
        typed, blocked = shot("typed", True)
        if blocked: return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        typed_proof = ev["typed_console_proof"] = _console_panel_state(orig["image"], opened["image"], typed, want_open=True)
        if not typed_proof["open"]: return finish("REFUSED", "MAIN_MENU_CONSOLE_NOT_PROVEN")
        sender.guard()
        sent_at = time.time()
        sender.key("Enter")
    except ForegroundLost as exc: return finish("REFUSED_FOREGROUND", "FOREGROUND_LOST", error=str(exc))
    except (OSError, ValueError, KeyError, TypeError) as exc: return finish("SEND_ERROR", "CONSOLE_SEND_ERROR", error=_err(exc))
    return finish("SENT", "COC_SUBMITTED", command_at=sent_at)
def _qa_save_paths(ctx): return tuple((f / (QA_SAVE_NAME + ".ess"), f / (QA_SAVE_NAME + ".skse")) for f in (Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves"))
def _console_closed_reference_proof(reference, before, sender):
    proof = {"verified": False, "grid_delta": None, "grid_correlation": None, "min_correlation": CONSOLE_CLOSED_MATCH_MIN_CORR, "reason": "CONSOLE_STATE_UNCERTAIN", "source": reference.get("source") if isinstance(reference, dict) else None}
    if not isinstance(reference, dict): return proof
    checks = reference.get("walk_checks")
    required = proof["walk_checks"] = {n: isinstance(checks, dict) and checks.get(n) is True for n in CONSOLE_REQUIRED_WALK_CHECKS}
    if (not (reference.get("world_qa_passed") is True and all(required.values())) or reference.get("source") not in ("world_qa_final", "pre_load_closed") or reference.get("pid") != getattr(sender, "pid", None)
            or type(reference.get("sent_at_checkpoint")) is not int or reference["sent_at_checkpoint"] != sender.sent or (reference["source"] == "pre_load_closed" and reference.get("save_close_verified") is not True)):
        return proof
    trusted = reference.get("frame")
    if not (_save_check_world_frame(trusted) and _save_check_world_frame(before)): return proof
    try: delta, correlation = grid_luminance_difference(trusted["image"], before["image"]), grid_shape_correlation(trusted["image"], before["image"])
    except (ValueError, TypeError, KeyError, AttributeError): return proof
    proof.update(grid_delta=delta, grid_correlation=correlation, verified=correlation >= CONSOLE_CLOSED_MATCH_MIN_CORR)
    if not proof["verified"] and _postload_console_panel_proof(before)["closed"]:
        nw = reference.get("native_world")
        proof.update(panel_absent=True, native_world_observed=bool(callable(nw) and nw() is True), frame_not_black=before["image"]["mean_luma"] >= CONSOLE_FALLBACK_MIN_LUMA)
        proof["verified"] = proof["native_world_observed"] and proof["frame_not_black"]
    if proof["verified"]: proof["reason"] = "CLOSED_WORLD_REFERENCE_MATCH"
    return proof
def _console_open_proof(before, after, paused, world_closed):
    info = {"direction": "unverified", "grid_delta": None, "signed_grid_delta": None, "threshold": None, "paused_grid_delta": None, "pause_limit": round(3 * CONSOLE_STILL_GRID_NOISE, 3), "world_reference": world_closed, "reason": "CONSOLE_STATE_UNCERTAIN"}
    if not world_closed.get("verified"): return info
    if not (_save_check_world_frame(before) and _save_check_world_frame(after)): return dict(info, reason="CONSOLE_NOT_OPEN")
    if not _save_check_world_frame(paused): return info
    try:
        base, shown = _paired_grids(before["image"], after["image"])
        raw_delta, signed_delta = grid_luminance_difference(before["image"], after["image"]), round(sum(b - a for a, b in zip(base, shown)) / len(base), 3)
        paused_delta, threshold = grid_luminance_difference(after["image"], paused["image"]), round(max(1.5, min(8.0, 0.12 * before["image"]["mean_luma"])), 3)
    except (KeyError, ValueError, TypeError, AttributeError): return info
    direction, pp = "darkening" if signed_delta < -threshold else ("brightening" if signed_delta > threshold else "mixed"), _postload_console_panel_proof(after)
    top_shift, bot_drop = sum(abs(b - a) for a, b in zip(base[:64], shown[:64])) / 64, sum(a - b for a, b in zip(base[96:], shown[96:])) / 48
    dark_band = direction == "darkening" and pp.get("bottom_to_top_ratio", 1.0) <= 0.78 and ((pp.get("separator_step", 0.0) >= 3.0 and pp.get("separator_band_ratio", 1.0) <= 0.93) or (bot_drop >= 12.0 and bot_drop >= 3.0 * max(top_shift, 1.0)))
    paused_bot = sum(abs(b - a) for a, b in zip(shown[96:], paused["image"]["grid"][96:])) / 48  # CS auto-exposure drifts the sky; the console band stays still
    paused_ok = paused_delta <= info["pause_limit"] or ((pp.get("panel_detected") or dark_band) and paused_bot <= info["pause_limit"] and paused_delta <= 4.0)
    reason = "CONSOLE_STATE_UNCERTAIN" if not paused_ok or (raw_delta > threshold and (direction == "brightening" or world_closed.get("source") != "unobscured_main_menu") and not (pp.get("panel_detected") or dark_band)) else ("CONSOLE_NOT_OPEN" if raw_delta <= threshold else "OPEN_PROOF")  # in-world shift, no panel: closing console or shadow
    info.update(grid_delta=raw_delta, signed_grid_delta=signed_delta, paused_grid_delta=paused_delta, direction=direction, threshold=threshold, noise_floor=CONSOLE_STILL_GRID_NOISE, reason=reason)
    return info
def _console_panel_state(before_image, open_image, frame, *, want_open):
    if (err := None if _save_check_world_frame(frame) else "FRAME_UNVERIFIED") is None:
        try:
            baseline, opened = _paired_grids(before_image, open_image)
            _, current = _paired_grids(before_image, frame["image"])
            if len(cells := [i for i, (a, b) in enumerate(zip(baseline, opened)) if abs(a - b) > 3 * CONSOLE_STILL_GRID_NOISE]) < 12: err = "INSUFFICIENT_PANEL_CELLS"
            else:
                n = len(cells)
                contrast, open_err, base_err = (sum(abs(x[i] - y[i]) for i in cells) / n for x, y in ((opened, baseline), (current, opened), (current, baseline)))
        except (KeyError, TypeError, ValueError, AttributeError): err = "INVALID_FRAME_GRID"
    if err is not None: return ({"open": False, "reason": "CONSOLE_STATE_UNCERTAIN"} if want_open else {"closed": False, "reason": "CONSOLE_LEFT_OPEN", "detail": "CLOSED_FRAME_UNVERIFIED" if err == "FRAME_UNVERIFIED" else err})
    if want_open:
        ok = open_err < base_err and open_err <= contrast * 0.5
        return {"open": ok, "reason": "OPEN_PROOF" if ok else "CONSOLE_STATE_UNCERTAIN", "panel_cells": n, "open_error": round(open_err, 3), "baseline_error": round(base_err, 3), "panel_contrast": round(contrast, 3)}
    req = max(3 * CONSOLE_STILL_GRID_NOISE, contrast * 0.5)
    closed = open_err >= req and base_err < open_err and base_err <= contrast * 0.5
    return {"closed": bool(closed), "reason": "CLOSED_VERIFIED" if closed else "CONSOLE_LEFT_OPEN", "panel_cells": n, "panel_contrast": round(contrast, 3), "rebound": round(open_err, 3), "required_rebound": round(req, 3), "baseline_error": round(base_err, 3), "open_error": round(open_err, 3)}
def _postload_console_panel_proof(frame):
    verdict = {"closed": False, "reason": "CONSOLE_LEFT_OPEN", "method": "current_frame_panel_region"}
    if not _save_check_world_frame(frame): return dict(verdict, detail="POSTLOAD_FRAME_UNVERIFIED")
    try:
        cells, _ = _paired_grids(frame["image"], frame["image"])
        rows = [sum(cells[i:i + 16]) / 16 for i in range(0, 144, 16)]
        upper, lower = sum(rows[:4]) / 4, sum(rows[6:]) / 3
        if upper <= 0 or rows[4] <= 0: return dict(verdict, detail="INVALID_PANEL_REFERENCE")
        band_ratio, lower_ratio, separator = rows[5] / rows[4], lower / upper, rows[4] - rows[5]
        lower_range, flat_limit = max(rows[6:]) - min(rows[6:]), max(2.5, lower * 0.2)
        panel = (abs(separator) >= 3.0 and lower_range <= flat_limit and ((band_ratio <= 0.72 and lower_ratio <= 0.78) or (band_ratio <= 0.93 and lower_ratio <= 0.93) or (band_ratio >= 1.3 and lower_ratio >= 1.3)))
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError): return dict(verdict, detail="INVALID_PANEL_GRID")
    return {"closed": not panel, "reason": "CONSOLE_LEFT_OPEN" if panel else "CLOSED_VERIFIED", "method": "current_frame_panel_region", "separator_step": round(separator, 3), "separator_band_ratio": round(band_ratio, 3), "bottom_to_top_ratio": round(lower_ratio, 3), "bottom_row_range": round(lower_range, 3), "bottom_flat_limit": round(flat_limit, 3), "panel_detected": bool(panel)}
def _postload_console_proof(frame, pid, read_state, guard, sleep=time.sleep):
    panel = _postload_console_panel_proof(frame)
    if read_state is None: return panel
    proof = {"closed": False, "reason": "POSTLOAD_NATIVE_STATE_UNVERIFIED", "method": "native_world_state", "panel_diagnostic": panel}
    def poll():
        for attempt in range(16):  # the load fade keeps menu_blocked True briefly: retry up to 3 s
            st_p = read_state()
            require_desktop_lease("worldqa_postload_state")
            guard()
            if qa_native_world_observed(st_p, pid): return dict(proof, native_state=st_p, closed=True, reason="CLOSED_VERIFIED")
            if attempt == 15 or not (isinstance(st_p, dict) and st_p.get("menu_blocked") is True): return dict(proof, native_state=st_p)
            sleep(0.2)
    return _try_or(poll, None, (NativeQAError, ForegroundLost, OSError, ValueError), lambda exc: dict(proof, error=str(exc)))
_QA_MODAL_ANCHOR = base64.b64decode(
    "CQcEAwIDAwMEBwYEBAMEBAUFBgYEAwQEHgYFAwECAgMFCAo8Ojk6BAQEBQUEBAQFBgUGBAICBAMDBgRENGcDAwMDBAQEAwQGKk9PTk5OTk5OTk5OT05OT05OTk9OTk8qBgUEAztBBD5CLgQFBIEGQkJ4gQUEAwYGBoIEYgIDwEJCgHqBVL2BBQSB/wpDGgYFBAUEAwICAgICAgQEAwIEBAMCAgQGBAQFAgPAgQK5wEJ4gUQj/4IDBAMDBQYFBAQGAQExAQEBAgIDBAQEFwUEBAMCAwQDBAQFAgIBAQECAgICAgMEBAQEBAQDBAYEBAQEAwICAgICAgICAgICAgIDAgIDAwUEAwQGAgICAgICAgICAgICAgICAgICAwQEBAMCAgICAgECAgICAgICAgIDAwICAwQDAgMEISk3OzIiHiI5PCgYLT86MBsfIz89IBgaAAAAAAAAAAAAAAAAAAAAAAAAAhIHAQMGAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM")
_QA_SAVE_REFUSAL_ANCHOR = base64.b64decode("PG2Wqq+xsLCtqqinopyWkpScoKChoaCfnpydnJydm5iXmIR8c2xcODFeiJDC2MKgq7qgubG0jIWWk52go6KgoJ2eoKChn5yam5aSjHRQJCAuSLCWmlLIiYWBMo+4cDhyoHuMnqKioqCeoKKjpJ2VnJmVl3RGHRkZLzys1Jahc6ublIysZHJoWqB9iJugoqKgoKOjpKKUjJiOhmw6HRgUEj02ZHeToIGgr6WkpKSjnJmSlJaZnqOjoaKkoqKbiISKdFQuGxgXFBNBPml5mKZ8mrKqp6ampqSinJaVlpyjpaSop6OhkH50Zj4lGhYWFxQR")
def save_refusal_proof(frame):
    frame = frame if isinstance(frame, dict) else {}
    image = frame.get("image") if isinstance(frame.get("image"), dict) else {}
    regions = image.get("qa_menu_regions") if isinstance(image.get("qa_menu_regions"), dict) else {}
    nums = lambda vals, n: isinstance(vals, list) and len(vals) == n and all(_fnum(v) and 0 <= v <= 255 for v in vals)
    available = (nums(regions.get("modal"), 384) and nums(regions.get("notification"), 240) and all(_fnum(regions.get(k)) for k in ("modal_dark_fraction", "modal_light_fraction", "modal_contrast")))
    if not available: regions = {}
    def match(name, anchor):
        vals = regions.get(name)
        r = _pearson(anchor, vals) if nums(vals, len(anchor)) else None
        return bool(r is not None and r >= 0.95 and statistics.mean(abs(x - y) for x, y in zip(anchor, vals)) <= 6)
    known, notification = match("modal", _QA_MODAL_ANCHOR), match("notification", _QA_SAVE_REFUSAL_ANCHOR)
    modal = known or (regions.get("modal_dark_fraction", 0) >= 0.70 and regions.get("modal_light_fraction", 0) >= 0.02 and regions.get("modal_contrast", 0) >= 10)
    return {"blocked": bool(modal or notification), "modal": bool(modal), "known_modal": known, "cannot_save_notification": notification, "regions_available": bool(available), "screenshot": frame.get("path"), "source": "run24_after_enter_regions"}
class NativeQAError(RuntimeError): pass
def _read_native_reply(path):
    if os.name != "nt":
        with path.open("rb") as stream: data = stream.read(16385)
    else:
        import msvcrt
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = wapi(k, "CreateFileW", ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p)(str(path), 0x80000000, 0x7, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
        try: fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            wapi(k, "CloseHandle", wintypes.BOOL, ctypes.c_void_p)(ctypes.c_void_p(handle))
            raise
        with os.fdopen(fd, "rb") as stream: data = stream.read(16385)
    _must(len(data) <= 16384, "NATIVE_REPLY_OVERSIZED", NativeQAError)
    return data.decode("utf-8")
def _native_poll_guard(guard):
    guarded = lambda: guard()
    guarded.native_poll_guard = guarded
    return guarded
class NativeQAControl:
    COMMANDS = {"prepare", "state", "flames", "draw", "bow", "healing", "book", "open_book", "shout", "equip", "activate", "equipment_restore", "restore", "combat_quiet", "spot", "camera_frame", "camera_unframe", "camera_los", "yaw_step",
                "combat_spawn", "combat_engage", "combat_heal", "combat_hp1", "combat_remove", "combat_horse", "combat_mount", "combat_dodge", "combat_weapon_1h", "combat_weapon_2h", "combat_weapon_unarmed",
                "combat_killmove_prep", "combat_killmove_restore", "face_dummy", "face_alvor", "face_sigrid", "face_khajiit", "face_end", "talk", "craft", "perf_start", "perf_stop", "perf_sample", "perf_reset", "vista_lock", "vista_night", "vista_release", "l3_fly_on", "l3_fly_off", "survey", "menus_close", "camera_first", "camera_third"}
    TOUR = re.compile(r"tour [\w .@/-]{1,85}", re.ASCII)  # one console line of modops_tour.py
    def __init__(self, ctx, pid, *, clock=None, sleep=None, launched_at=None):
        self.pid, self.launched_at = pid, launched_at
        self.request_path = Path(ctx.ini) / "SKSE" / f"ModOpsQACoc-{pid}.request"
        self.reply_path, self.log_path = self.request_path.with_suffix(".reply"), Path(ctx.ini) / "SKSE" / COC_LOG
        self.clock, self.sleep = clock or time.monotonic, sleep or time.sleep
        self.started, self.ids, self.receipts, self.latencies_s, self.stage_timings, self.reply_timeouts = False, set(), [], [], [], 0
    def session_expiry_restore(self): return None if self.launched_at is None else _try_or(lambda: None if self.log_path.stat().st_mtime < self.launched_at else native_session_expiry_restore(self.log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()))
    def reply_for(self, ident): return self.reply_path.with_name(self.reply_path.name + "." + ident)
    def request(self, command, *, guard=None, timeout=NATIVE_REQUEST_TIMEOUT_S):
        start = self.clock()
        timings = {"command": command, "preflight_s": None, "write_s": 0.0, "first_read_s": None, "reply_read_s": 0.0, "reply_observed_s": None, "guard_total_s": 0.0, "guard_calls": 0, "guard_samples_s": [], "result": "ERROR", "started_monotonic_s": start}
        try:
            _must(command in self.COMMANDS or self.TOUR.fullmatch(command), "NATIVE_COMMAND_REFUSED", NativeQAError)
            for path in (self.request_path, self.reply_path): _no_symlinks(path)
            _must(self.started or not any(p.exists() for p in (self.request_path, self.reply_path)), "NATIVE_CHANNEL_ALREADY_EXISTS", NativeQAError)
            self.started = True
            ident = timings["request_id"] = uuid.uuid4().hex
            reply_path = self.reply_for(ident)
            _no_symlinks(reply_path)
            _must(not reply_path.exists(), "NATIVE_REPLY_ALREADY_EXISTS", NativeQAError)
            self.ids.add(ident)
            timings["preflight_s"], next_guard = max(0.0, self.clock() - start), self.clock()
            def check_guard(cb):
                nonlocal next_guard
                if cb and self.clock() >= next_guard:
                    gs = self.clock()
                    try: cb()
                    finally:
                        el = max(0.0, self.clock() - gs)
                        timings["guard_total_s"] += el
                        timings["guard_samples_s"].append(round(el, 3))
                        timings["guard_calls"] += 1
                        next_guard = self.clock() + 1.0
            check_guard(guard)
            deadline = self.clock() + timeout
            while True:
                check_guard(guard)
                ws = self.clock()
                try:
                    if require_desktop_lease("worldqa_native_request") is not None: check_guard(guard)
                    try: atomic_replace_bytes(self.request_path, f"{ident} {command}\n".encode("ascii"), make_parents=True)
                    finally: timings["write_s"] += max(0.0, self.clock() - ws)
                    written_at = self.clock()
                    break
                except OSError as exc:
                    if getattr(exc, "winerror", None) not in (5, 32, 33): raise
                    if self.clock() >= deadline: raise NativeQAError("NATIVE_REQUEST_PUBLISH_TIMEOUT") from exc
                    self.sleep(min(0.015, max(0, deadline - self.clock())))
            poll_guard, final_read = getattr(guard, "native_poll_guard", None), False
            while True:
                rs = self.clock()
                if timings["first_read_s"] is None: timings["first_read_s"] = max(0.0, rs - written_at)
                try: reply = json.loads(_read_native_reply(reply_path))
                except (FileNotFoundError, json.JSONDecodeError): reply = {}
                finally: timings["reply_read_s"] += max(0.0, self.clock() - rs)
                _must(isinstance(reply, dict), "NATIVE_REPLY_MALFORMED", NativeQAError)
                if reply.get("request_id") == ident:
                    _must(reply.get("schema") == "modops.qa-control.v1" and reply.get("pid") == self.pid and reply.get("command") == command.split(" ")[0] and type(reply.get("ok")) is bool, "NATIVE_REPLY_IDENTITY_UNVERIFIED", NativeQAError)
                    self.receipts.append(reply)
                    timings["reply_observed_s"] = max(0.0, self.clock() - written_at)
                    self.latencies_s.append(timings["reply_observed_s"])
                    timings["result"] = "REPLY"
                    return reply
                if self.clock() >= deadline:
                    if not final_read:
                        final_read = True
                        continue
                    self.reply_timeouts += 1
                    timings["result"] = "TIMEOUT"
                    raise NativeQAError("NATIVE_REPLY_TIMEOUT")
                if poll_guard and self.clock() >= next_guard:
                    check_guard(poll_guard)
                    continue
                self.sleep(min(0.015, max(0, deadline - self.clock())))
        except (NativeQAError, OSError, ValueError) as exc:
            timings["error"] = str(exc)
            raise
        finally:
            timings["elapsed_s"] = round(max(0.0, self.clock() - start), 3)
            for key in ("preflight_s", "write_s", "first_read_s", "reply_read_s", "reply_observed_s", "guard_total_s"):
                if timings[key] is not None: timings[key] = round(timings[key], 3)
            self.stage_timings.append(timings)
    def await_state(self, reply, predicate, *, guard=None, timeout=12, retry_timeouts=False):
        deadline = self.clock() + timeout
        while not predicate(reply):
            _must(self.clock() < deadline, "NATIVE_STATE_UNVERIFIED", NativeQAError)
            self.sleep(0.1)
            try: reply = self.request("state", guard=guard, timeout=min(NATIVE_REQUEST_TIMEOUT_S, max(0.05, deadline - self.clock())))
            except NativeQAError as exc:
                if not retry_timeouts or str(exc) not in NATIVE_RERUN_ERRORS: raise
        return reply
    def restore(self, *, alive):
        if not self.started: return {"status": "NOT_REQUIRED"}
        if not alive(): return {"status": "PROCESS_GONE", "memory_state": "discarded_with_owned_process"}
        if (expired := self.session_expiry_restore()) is not None: return {"status": "VERIFIED", "source": "NATIVE_SESSION_EXPIRY_RESTORE", "evidence": expired}
        try:
            reply = self.await_state(self.request("restore"), lambda s: (s.get("ok") is True and s.get("restored") is True and s.get("equipment_restored") is True and type(s.get("original_protected")) is bool and type(s.get("original_tutorials")) is bool and s.get("protected") == s["original_protected"] and s.get("tutorials_disabled") == (not s["original_tutorials"])))
            return {"status": "VERIFIED", "state": reply}
        except (NativeQAError, OSError, ValueError) as exc:
            expired = self.session_expiry_restore()
            return ({"status": "VERIFIED", "source": "NATIVE_SESSION_EXPIRY_RESTORE", "error": str(exc), "evidence": expired} if expired is not None else {"status": "UNVERIFIED", "error": str(exc)})
    def cleanup(self):
        errors, replies = [], [self.reply_for(ident) for ident in self.ids]
        for stale in self.request_path.parent.glob("ModOpsQACoc-*.re*"):  # channel files of killed runs
            if not stale.name.startswith(self.request_path.stem + "."): _try_or(stale.unlink)
        for path in [self.request_path, self.reply_path, *replies, *(p.with_name(p.name + ".tmp") for p in replies)]:
            for attempt in range(6):
                try:
                    _no_symlinks(path)
                    if path.is_file(): _must((path.read_text(encoding="utf-8").split(" ", 1)[0] if path == self.request_path else read_json(path).get("request_id")) in self.ids, "foreign control file preserved", ValueError)
                    path.unlink(missing_ok=True)
                except (OSError, ValueError) as exc:
                    if isinstance(exc, PermissionError) and attempt < 5: self.sleep(0.15)
                    elif errors.append(f"{path}: {exc}") is None: break
                else: break
        return errors
def save_native_state_with_focus_recovery(sender, native, recovery, health_check, stamp):
    try: sender.guard()
    except ForegroundLost as lost:
        if recovery is None or lost.owner_input_at_loss: raise
        restored = recovery.wait(check=health_check, limit_s=FOCUS_RETURN_S, stamp=stamp, phase="save_check", owner_input_at_loss=lost.owner_input_at_loss, injected_tick=getattr(sender, "_last_injected_tick", None))
        if restored.get("back") is not True or restored.get("failure"): raise
        sender.guard()
    return native.request("state", guard=_native_poll_guard(sender.guard))
def qa_native_ready(state, *, allow_combat=False): return (all(state.get(k) is True for k in ("ok", "ready", "protected", "tutorials_disabled", "bindings_standard")) and (allow_combat or state.get("in_combat") is False) and state.get("menu_blocked") is False)
def qa_attack_events_live(state): return type(state.get("attack_events")) is int and state["attack_events"] > 0
def qa_attack_evidence(power, base, state):
    key = "power_attack_events" if power else "attack_events"
    count = state.get(key)
    return (True if type(count) is int and count > (base.get(key) if type(base.get(key)) is int else 0) else base.get("attack_state") == 0 and type(state.get("attack_state")) is int and state["attack_state"] > 0)
def qa_controls_on(state): return all(state.get(k) is not False for k in ("jump_input_enabled", "ready_weapon_input_enabled", "sprint_input_enabled"))
def qa_input_ready(state, *, allow_latched=False):
    attack, age = state.get("attack_state"), state.get("attack_event_age_ms")
    return False if type(age) is int and 0 <= age < ATTACK_EVENT_QUIET_MS else (attack == 0 or ((allow_latched or qa_attack_events_live(state)) and type(attack) is int and attack > 0)) and state.get("staggered") is False and state.get("menu_blocked") is False and not any(v for k, v in state.items() if k.endswith("_menu_open"))
def qa_native_world_observed(state, pid):
    if not isinstance(state, dict) or type(pid) is not int or pid <= 0: return False
    first, third = state.get("first_person"), state.get("third_person")
    return (type(state.get("pid")) is int and state["pid"] == pid and state.get("schema") == "modops.qa-control.v1" and state.get("command") == "state" and isinstance(state.get("request_id"), str) and re.fullmatch(r"[0-9a-f]{32}", state["request_id"]) is not None and all(state.get(k) is True for k in ("ok", "ready", "control_map_present", "movement_controls_enabled")) and state.get("menu_blocked") is False and type(first) is bool and type(third) is bool and first != third)
def qa_native_restored_ready(state):
    return (all(state.get(k) is True for k in ("ok", "ready", "restored", "equipment_restored", "bindings_standard")) and all(type(state.get(k)) is bool for k in ("original_protected", "original_tutorials", "protected", "tutorials_disabled")) and state.get("protected") == state["original_protected"] and state.get("tutorials_disabled") == (not state["original_tutorials"]) and state.get("in_combat") is False and state.get("menu_blocked") is False)
def protect_qa_player(sender, arrival, capture, *, native=None):
    result = {"status": "REFUSED", "command": "prepare", "claim": "qa_state_isolation_only"}
    if native is None or not _save_check_world_frame(arrival): return dict(result, reason="NATIVE_SETUP_UNAVAILABLE")
    def prep():
        sender.guard()
        fg = _native_poll_guard(sender.guard)
        reply, pause, boxes = native.request("prepare", guard=fg), getattr(native, "sleep", time.sleep), 0
        for _ in range(30):  # the load fade blocks for up to 3 s
            if reply.get("menu_blocked") is not True: break
            pause(0.1)
            reply = native.request("state", guard=fg)
        while reply.get("menu_blocked") is True and boxes < 5:  # still there: a message box of a mod. Its picture is evidence, its first button lets the test go on
            boxes += 1
            if capture: capture(f"message-box-{boxes}")
            sender.key("Enter")
            pause(1.0)
            reply = native.request("state", guard=fg)
        if boxes: print(f"[world] {boxes} 個訊息視窗擋住畫面，已截圖並按掉（message-box-*.png）")
        reply = native.await_state(reply, lambda s: qa_native_ready(s, allow_combat=True) and s.get("sword_right") is True and s.get("left_empty") is True, guard=fg)
        return dict(result, message_boxes=boxes, status="SENT", state=reply, reason="NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING" if reply.get("in_combat") is True else "NATIVE_STATE_VERIFIED")
    return _try_or(prep, None, (NativeQAError, ForegroundLost, OSError), lambda exc: dict(result, reason="NATIVE_STATE_UNVERIFIED", error=str(exc)))
def qa_camera_zoom_framed(state):
    if not isinstance(state, dict) or state.get("zoom_valid") is not True or state.get("zoom_framed_by_qa") is not True: return False
    target, current = state.get("zoom_target"), state.get("zoom_current")
    return _fnum(target) and _fnum(current) and target >= CAMERA_FRAME_ZOOM_MIN and abs(current - target) <= CAMERA_ZOOM_SETTLE_EPS
def qa_camera_framed(state): return qa_camera_zoom_framed(state) and state.get("third_person") is True and _fnum(state.get("pitch")) and CAMERA_FRAME_PITCH_MIN <= state["pitch"] <= CAMERA_FRAME_PITCH_MAX
def qa_at_spot(state, *, check_yaw=True):
    return (isinstance(state, dict) and all(_fnum(state.get(k)) for k in ("pos_x", "pos_y", "pos_z", "yaw")) and not (math.hypot(state["pos_x"] - QA_SPOT["x"], state["pos_y"] - QA_SPOT["y"]) > QA_SPOT_XY_TOLERANCE or abs(state["pos_z"] - QA_SPOT["z"]) > QA_SPOT_Z_TOLERANCE)
            and (not check_yaw or abs((state["yaw"] - QA_SPOT["yaw"] + math.pi) % (2 * math.pi) - math.pi) <= QA_SPOT_YAW_TOLERANCE))
class ActionQAError(RuntimeError):
    def __init__(self, reason, status="UNVERIFIED"):
        super().__init__(reason)
        self.status = status
def action_log_baseline(ctx):
    result = {}
    for name in ("skse64.log", COC_LOG, "OpenAnimationReplacer.log"):
        path = Path(ctx.ini) / "SKSE" / name
        try:
            data = path.read_bytes()
            result[name] = data if len(data) <= 8_000_000 else None
        except FileNotFoundError: result[name] = b""
        except OSError as exc: result[name] = {"path": str(path), "error": str(exc), "type": type(exc).__name__}
    return result
def _apply_log_gates(ctx, res, launched_at, finish):
    if not launched_at or res.get("game_closed") is False:
        res["log_gates"] = {"status": "N/A", "reason": "GAME_CLOSE_UNVERIFIED", "blockers": []}
        return
    import modops_loggates
    gates = _try_or(lambda: modops_loggates.evaluate_run(ctx, launched_at), None, Exception, lambda exc: _unverified("LOG_GATES_UNVERIFIED", blockers=["LOG_GATES_UNVERIFIED"], error=_err(exc)))
    _try_or(lambda: modops_loggates.merge_e4(gates, modops_loggates.evaluate_e4(ctx, launched_at)), None, Exception, lambda exc: gates.update(e4_error=_err(exc), e4_unverified=["E4_ERROR"]))
    if triage := getattr(modops_loggates, "triage_rule_logs", None): gates["rule_triage"] = _try_or(lambda: triage(ctx.mo2, ctx.profile_dir, Path(ctx.ini) / "SKSE"), None, Exception, lambda exc: _unverified("RULE_TRIAGE_ERROR", error=_err(exc)))  # report-only
    res["log_gates"] = gates
    for line in modops_loggates.summary_lines(gates): print(line)
    if gates.get("blockers") and res.get("status") == "PASS": finish(gates["reason"], status="UNVERIFIED")
def action_runtime_logs(ctx, launched_at, baseline):
    from modops_conflicts import profile_mods
    plugins = {p.name.casefold() for name, enabled in profile_mods(ctx.profile_dir) if enabled for p in (Path(ctx.mo2) / "mods" / name / "SKSE" / "Plugins").glob("*.dll")}
    plugins.update(p.name.casefold() for p in (Path(ctx.game) / "Data" / "SKSE" / "Plugins").glob("*.dll"))
    required, result = {"SKSE": "skse64.log", "ModOpsQACoc": COC_LOG, **({"OpenAnimationReplacer": "OpenAnimationReplacer.log"} if "openanimationreplacer.dll" in plugins else {})}, {"components": {}, "errors": [], "warnings": [], "missing": [], "generators": {"status": "N/A", "reason": "generation_phase_evidence"}}
    if "OpenAnimationReplacer" not in required:
        oar = {"status": "N/A", "reason": "not_enabled"}
        if isinstance(baseline.get("OpenAnimationReplacer.log"), dict): oar["baseline_error"] = baseline["OpenAnimationReplacer.log"]
        result["components"]["OpenAnimationReplacer"] = oar
    for component, filename in required.items():
        path = Path(ctx.ini) / "SKSE" / filename
        row, old = {"path": str(path), "status": "UNVERIFIED", "errors": [], "warnings": []}, baseline.get(filename)
        if isinstance(old, dict): row["baseline_error"] = old
        try:
            info = path.stat()
            _must(info.st_mtime >= launched_at and info.st_size <= 8_000_000, "STALE_LOG" if info.st_mtime < launched_at else "LOG_EXCEEDS_REVIEW_BOUND", ValueError)
            data = path.read_bytes()
            _must(old is not None and not isinstance(old, dict), "LOG_BASELINE_UNVERIFIED", ValueError)
            full_text = data.decode("utf-8-sig", errors="replace")
            _must(component != "SKSE" or "SKSE64 runtime: initialize" in full_text, "CURRENT_LAUNCH_MARKER_MISSING", ValueError)
            _must(bool(full_text.strip()) and data.startswith(old), "EMPTY_LOG" if not full_text.strip() else "ACTION_LOG_CHANGED_SINCE_BASELINE", ValueError)
            appended, boundary = data[len(old):], (old.rsplit(b"\n", 1)[-1] if old and not old.endswith(b"\n") else b"")
            _must(not (boundary and not appended), "ACTION_LOG_BASELINE_LINE_INCOMPLETE", ValueError)
            for line in (boundary + appended).decode("utf-8-sig", errors="replace").splitlines():
                lvl = re.search(r"\[(trace|debug|info|warn(?:ing)?|error|critical|fatal|[TDIWECF])\]", line, re.I)
                if (sev := lvl.group(1).lower() if lvl else None) in ("w", "warn", "warning"): row["warnings"].append(line[:500])
                elif sev in ("e", "c", "f", "error", "critical", "fatal") or (sev is None and re.search(r"\b(error|fatal|exception|failed)\b", line, re.I)): row["errors"].append(line[:500])
            row["errors"], row["warnings"] = row["errors"][:30], row["warnings"][:30]
            if boundary and b"\n" not in appended and not row["errors"]:
                row["error"] = "ACTION_LOG_BASELINE_LINE_INCOMPLETE"
                result["missing"].append(component)
            else: row["status"] = "FAIL" if row["errors"] else "PASS"
            result["errors"].extend({"component": component, "line": ln} for ln in row["errors"])
            result["warnings"].extend({"component": component, "line": ln} for ln in row["warnings"])
        except (OSError, ValueError) as exc:
            row["error"] = str(exc)
            result["missing"].append(component)
        result["components"][component] = row
    result["status"] = "FAIL" if result["errors"] else ("UNVERIFIED" if result["missing"] else "PASS")
    return result
def classify_exit(code, *, crash=None, hung=False):
    if crash or (code is not None and (code in (3, 0x80000003) or code >= 0xC0000000) and code != 0xC000013A): return "crash"  # 3: CRT abort, 0xC000013A: Ctrl+C
    return "hang" if hung else "external_close" if code in (0, 1, 0x40010004, 0xC000013A) else "unknown"  # 1: Task Manager or taskkill
class ExitWatch:
    """A process handle opened while the game is alive, so its exit code stays readable after it ends."""
    def __init__(self, pid):
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.handle = wapi(self.k, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)(0x101000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    def report(self, crash, hung):
        """None while the game runs normally; read it before the automation stops the game itself."""
        code, wait_fn = wintypes.DWORD(), wapi(self.k, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        exited = bool(self.handle) and wait_fn(self.handle, 0) == 0
        value = code.value if exited and wapi(self.k, "GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))(self.handle, ctypes.byref(code)) else None
        stuck = not exited and bool(self.handle) and hung()
        return {"exit_code": value, "exited": exited, "classification": classify_exit(value, crash=crash, hung=stuck)} if exited or stuck or crash or not self.handle else None
    def close(self):
        if self.handle: wapi(self.k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(self.handle)
        self.handle = None
def _skyrim_pid_alive(pid, enumerate_pids):
    if os.name != "nt": return pid in enumerate_pids()
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        if not (handle := wapi(k, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)(0x101000, False, pid)): return pid in enumerate_pids()
        wait_fn = wapi(k, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        query_fn = wapi(k, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
        try:
            if (st1 := wait_fn(handle, 0)) != 0x102: return False if st1 == 0 else (pid in enumerate_pids())
            size, buf = wintypes.DWORD(32768), ctypes.create_unicode_buffer(32768)
            if not query_fn(handle, 0, buf, ctypes.byref(size)): return pid in enumerate_pids()
            st2 = wait_fn(handle, 0)
            return False if st2 == 0 else (Path(buf.value).name.casefold() == "skyrimse.exe" if st2 == 0x102 else pid in enumerate_pids())
        finally: wapi(k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(handle)
    except (OSError, AttributeError, ValueError): return pid in enumerate_pids()
def _adjust_camera_pitch(target_pitch, read_state, move_mouse, *, tolerance=0.13, limit=32, current=None, err_cls=ActionQAError, bad_target="CAMERA_PITCH_TARGET_UNVERIFIED", bad_pitch="CAMERA_PITCH_UNVERIFIED", bad_reset="CAMERA_RESET_UNVERIFIED", check_after=True):
    current = current or read_state()
    _must(_fnum(target_pitch), bad_target, err_cls)
    pixels = 1500
    for _ in range(limit):
        val = current.get("pitch")
        _must(_fnum(val), bad_pitch, err_cls)
        if abs(err := target_pitch - val) <= tolerance: return current
        step = pixels if err > 0 else -pixels
        move_mouse(step)
        updated = read_state()
        new_p = updated.get("pitch")
        _must(_fnum(new_p), bad_pitch, err_cls)
        if abs(target_pitch - new_p) >= abs(err):
            move_mouse(-2 * step)
            updated = read_state()
            new_p = updated.get("pitch")
            _must(not check_after or _fnum(new_p), bad_pitch, err_cls)
        if abs(target_pitch - new_p) >= abs(err): pixels = max(2, pixels // 2)
        current = updated
    raise err_cls(bad_reset)
_ACTION_SAMPLE_FIELDS = ("request_id", "sprinting", "running", "sprint_scan", "moving_forward", "walking", "sneaking", "swimming", "sitting", "staggered", "control_map_present", "movement_controls_enabled", "jump_input_enabled", "sprint_input_enabled", "stamina_valid", "stamina_current", "stamina_max", "first_person", "third_person", "weapon_drawn", "ready_weapon_input_enabled", "camera", "airborne", "position")
_ACTION_NULL_FIELDS = ("sprinting", "airborne", "position", "running", "sprint_scan", "first_person", "third_person", "camera")
def run_action_qa(sender, native, *, capture, health_check, process_alive, window_state, logs, clock=None, sleep=None, health_and_process=None, defer_equipment_restore=False, place_spot=False, pin_camera=False):
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    calm_seen, attack_seen, stale, spot_out, started = [], [None, None], [False], [False], clock()
    result = {"status": "UNVERIFIED", "claim": "exercised_actions_observed_stability", "animation_review": "REVIEW_REQUIRED", "balance_review": "N/A_QA_PROTECTION", "groups": [], "frame_sequence": [], "limit_s": ACTION_QA_BUDGET_S}
    row = pending = previous = heavy_t = None
    latency_start, timeouts_start, stages_start = len(getattr(native, "latencies_s", ())), getattr(native, "reply_timeouts", 0), len(getattr(native, "stage_timings", ()))
    guard_timings = {}
    def latched(s):
        if type(val := s.get("attack_state")) is not int or val <= 0:
            attack_seen[:] = [None, None]
            return False
        if attack_seen[0] != val: attack_seen[:] = [val, clock()]
        return clock() - attack_seen[1] >= ATTACK_LATCH_S
    def act_ready(s):
        if qa_native_ready(s):
            calm_seen.append(True)
            return True
        return bool(calm_seen) and qa_native_ready(s, allow_combat=True)
    def timed(name, fn):
        t0 = clock()
        try: return fn()
        finally:
            el, item = max(0.0, clock() - t0), guard_timings.setdefault(name, {"count": 0, "total_s": 0.0, "max_s": 0.0, "samples_s": []})
            item["count"], item["total_s"], item["max_s"] = item["count"] + 1, item["total_s"] + el, max(item["max_s"], el)
            item["samples_s"].append(round(el, 3))
    def check_health_pair(skip_alive_on_fail=False):
        if health_and_process is not None: return timed("health_and_process", health_and_process)
        if skip_alive_on_fail:
            failed = timed("health_check", health_check)
            return failed, not failed and timed("process_alive", process_alive)
        alive = timed("process_alive", process_alive)
        return timed("health_check", health_check), alive
    def focus_guard():
        _must(clock() - started < ACTION_QA_BUDGET_S, "ACTION_TIME_BUDGET")
        timed("focus_guard", sender.guard)
    cam_guard, nguard = focus_guard, _native_poll_guard(focus_guard)
    def heavy_check(*, strict_window):
        nonlocal heavy_t
        _must(clock() - started < ACTION_QA_BUDGET_S, "ACTION_TIME_BUDGET")
        if strict_window or heavy_t is None or clock() - heavy_t >= 1.0:
            failed, alive = check_health_pair(skip_alive_on_fail=not strict_window)
            _must(strict_window or (not failed and alive), "GAME_HEALTH_FAILED", status="FAIL")
            window = timed("window_state", window_state)
            _must(window.get("hung") is not True, "ACTION_WINDOW_HUNG", status="FAIL")
            if strict_window:
                _must(window.get("window_found") is True and window.get("hung") is False, "ACTION_RESPONSIVENESS_UNVERIFIED")
                _must(alive and not failed, "GAME_HEALTH_FAILED", status="FAIL")
            heavy_t = clock()
        timed("focus_guard", sender.guard)
        return {"process_alive": alive, "no_new_crash": not failed, "window": window} if strict_window else None
    guard, end_safety = (lambda: timed("guard", lambda: heavy_check(strict_window=False))), (lambda: heavy_check(strict_window=True))
    def state(command="state", predicate=None, *, observe_timeout=12, retry_timeouts=False, request_guard=None, criterion=None, until=None):
        (request_guard or guard)()
        deadline = min(started + ACTION_QA_BUDGET_S, clock() + observe_timeout) if predicate else None
        if until is not None:
            deadline = min(deadline, until)
            _must(clock() < deadline, "ACTION_OBSERVATION_DEADLINE")
        stage_index, observed_ids = len(getattr(native, "stage_timings", ())), set()
        def observe(reply):
            latched(reply)
            if reply.get("weapon_drawn") is True and not qa_controls_on(reply): stale[0] = True
            ident = reply.get("request_id")
            if row is not None and reply and (not ident or ident not in observed_ids):
                mc_en, st_cur = reply.get("movement_controls_enabled"), reply.get("stamina_current")
                row["state_samples"].append({"t_s": round(clock() - started, 3), **{k: reply.get(k) for k in _ACTION_SAMPLE_FIELDS}, "movement_controls_disabled": (not mc_en if reply.get("control_map_present") is True and type(mc_en) is bool else None), "stamina_depleted": (st_cur <= 0 if reply.get("stamina_valid") is True and _fnum(st_cur) else None), "command": reply.get("command", command), "result": "REPLY"})
                if ident: observed_ids.add(ident)
            return predicate(reply) if predicate else True
        try:
            try: reply = native.request(command, guard=nguard, timeout=min(NATIVE_REQUEST_TIMEOUT_S, max(0.05, (deadline or started + ACTION_QA_BUDGET_S) - clock())))
            except NativeQAError as exc:
                if not retry_timeouts or str(exc) not in NATIVE_RERUN_ERRORS: raise
                reply = {}
            if predicate: reply = native.await_state(reply, observe, guard=nguard, timeout=max(0, deadline - clock()), retry_timeouts=retry_timeouts)
            else:
                observe(reply)
                if not act_ready(reply):
                    try: reply = native.await_state(reply, lambda r: observe(r) and act_ready(r), guard=nguard, timeout=NATIVE_READY_WAIT_S, retry_timeouts=True)
                    except NativeQAError as exc:
                        if str(exc) != "NATIVE_STATE_UNVERIFIED": raise
            if not act_ready(reply):
                if row is not None: row["failing_criterion"] = "native_ready"
                raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED")
            return reply
        except (NativeQAError, ActionQAError):
            if row is not None: row.setdefault("failing_criterion", criterion or ("state_predicate" if predicate else "native_ready"))
            raise
        finally:
            if row is not None:
                for stg in list(getattr(native, "stage_timings", ()))[stage_index:]:
                    if stg.get("result") != "REPLY": row["state_samples"].append({"t_s": round(stg.get("started_monotonic_s", clock()) + stg.get("elapsed_s", 0) - started, 3), "request_id": stg.get("request_id"), **{k: None for k in _ACTION_NULL_FIELDS}, "command": stg.get("command"), "result": stg.get("result"), "error": stg.get("error")})
                row["state_samples"].sort(key=lambda s: s["t_s"])
    def start_capture(label):
        box = {}
        thread = threading.Thread(target=lambda: box.update(frame=_try_or(lambda: capture("action-" + label), None, Exception, lambda exc: {"error": str(exc)})), daemon=True)
        thread.start()
        return thread, box
    def get_capture(job):
        (thread, box), dl = job, min(started + ACTION_QA_BUDGET_S, clock() + 3.5)
        while thread.is_alive() and clock() < dl:
            guard()
            thread.join(0.05)
            if thread.is_alive(): sleep(0.01)
        _must(not thread.is_alive(), "ACTION_CAPTURE_TIMEOUT")
        frame = box.get("frame")
        _must(_save_check_world_frame(frame) and not frame.get("error"), "ACTION_SCREENSHOT_UNREADABLE")
        return frame
    def join_pending():
        nonlocal pending
        if pending is not None and pending[0].is_alive(): pending[0].join(3)
        pending = None
    def held():
        nonlocal pending
        is_sprint = row["name"] == "jump_sprint"
        sprint_end, active_guard = (deadline if is_sprint else None), (focus_guard if is_sprint else guard)
        active_guard()
        tap = {"at": clock(), "count": 0}
        def active(s):
            if (name := row["name"]) == "jump_sprint":
                _must(not s or act_ready(s), "NATIVE_ACTION_STATE_UNVERIFIED")
                _must(not (s.get("sprinting") is True and clock() > sprint_end), "SPRINT_OBSERVATION_DEADLINE")
                if s.get("sprinting") is not True:
                    retap, scan = getattr(sender, "retap", None), (row["input"][-1].get("sprint_scan") if row["input"] else None)
                    if (callable(retap) and type(scan) is int and s.get("moving_forward") is True and tap["count"] < SPRINT_MAX_RETAPS and clock() - tap["at"] >= SPRINT_RETAP_S and clock() < sprint_end - 0.3):
                        active_guard()
                        retap(scan)
                        tap["at"], tap["count"] = clock(), tap["count"] + 1
                        row["sprint_retaps"] = tap["count"]
                return s.get("sprinting") is True
            return s.get("blocking" if name == "block" else "casting_flames") is True if name in ("block", "flames") else qa_attack_evidence(name == "power_attack", row.get("attack_base") or {}, s)
        row["during"] = state(predicate=active, observe_timeout=NATIVE_REQUEST_TIMEOUT_S if row["name"] in ("power_attack", "block", "flames") else 12, until=sprint_end, retry_timeouts=is_sprint, request_guard=active_guard, criterion="sprinting_true" if is_sprint else row["name"] + "_active")
        if pending is None: pending = start_capture(row["name"])
    level_camera = lambda target_pitch, *, tolerance=0.13, current=None: _adjust_camera_pitch(target_pitch, state, lambda step: (guard(), sender.mouse(0, step, steps=2)), tolerance=tolerance, current=current, check_after=False)
    def aim_safely():
        if (first := state()).get("aim_known") is True and first.get("aim_actor") is False and _fnum(first.get("pitch")):
            row["aim_mode"] = "level_clear"
            return first
        row["aim_mode"], dy, prev = "look_away", -1600, None
        for moves in range(5):
            cur = state()
            pitch = cur.get("pitch")
            if not _fnum(pitch): break
            if pitch <= -1.1 and cur.get("aim_known") is True and cur.get("aim_actor") is False: return cur
            if moves == 4: break
            if prev is not None and pitch >= prev: dy = -dy
            prev = pitch
            guard()
            sender.mouse(0, dy, steps=8)
        raise ActionQAError("AIM_AWAY_FROM_NPCS_UNVERIFIED")
    def loco_ok(flag, dl, current=None):
        dl = min(dl, clock() + SPRINT_OBSERVE_S)
        def enabled(sample):
            _must(act_ready(sample), "NATIVE_ACTION_STATE_UNVERIFIED")
            return sample.get(flag) is True and qa_input_ready(sample, allow_latched=latched(sample))
        if current is None or not enabled(current): current = state(predicate=enabled, until=dl, criterion=flag, request_guard=cam_guard)
        _must(clock() < dl, "ACTION_OBSERVATION_DEADLINE")
        return current
    def state_or(err_reason, *a, **kw):
        try: return state(*a, **kw)
        except NativeQAError as exc:
            if str(exc) != "NATIVE_STATE_UNVERIFIED": raise
            raise ActionQAError(err_reason) from exc
    def input_ok(until=None):
        outage = {"seen": False}
        def is_ready(s):
            if not qa_controls_on(s):
                outage["seen"] = True
                return False
            return act_ready(s) and qa_input_ready(s, allow_latched=latched(s))
        rep = state_or("NATIVE_ACTION_STATE_UNVERIFIED", predicate=is_ready, observe_timeout=NATIVE_CONTROLS_WAIT_S, retry_timeouts=True, criterion="input_ready", until=until)
        if outage["seen"]:
            spot_out[0] = True
            if (wait_s := min(1.2, max(0.0, until - clock() - 0.5)) if until is not None else 1.2) > 0: sleep(wait_s)
        return rep
    def key(name, ms=80, during=False, *, until=None, ready=True):
        if ready:
            try: input_ok(until)
            except ActionQAError as exc:
                if str(exc) == "ACTION_OBSERVATION_DEADLINE" and name == "R": raise ActionQAError("WEAPON_TRANSITION_DEADLINE") from exc
                raise
        guard()
        _must(until is None or clock() + ms / 1000 < until, "WEAPON_TRANSITION_DEADLINE" if name == "R" else "ACTION_OBSERVATION_DEADLINE")
        row["input"].append({"key": name, "hold_ms": ms})
        sender.key(name, ms, during=held if during else None)
    def toggle_r(want, check, crit=None, *, until=None, timeout=12, force_retry=False):
        attempt = 0
        while True:
            key("R", until=until)
            tries, win = 3 if (force_retry or spot_out[0]) else 1, 3.5 if row["name"] == "flames" else min(NATIVE_REQUEST_TIMEOUT_S, max(3.5, 1 + max(getattr(native, "latencies_s", None) or [0])))
            try:
                obs = {"observe_timeout": (min(win, max(0.5, until - clock())) if until is not None else win) if attempt + 1 < tries else timeout}
                res_s = state(predicate=lambda s: check(s) is want, until=until, criterion=crit, **obs)
                if until is not None: _must(clock() <= until, "WEAPON_TRANSITION_DEADLINE")
                return res_s
            except NativeQAError as exc:
                attempt += 1
                if attempt >= tries or str(exc) != "NATIVE_STATE_UNVERIFIED" or (until is not None and clock() >= until - 0.5): raise
                row.pop("failing_criterion", None)
    def recycle_stance():
        had = stale[0] or spot_out[0]
        stale[0], cur = False, state()
        if had: sleep(1.2)
        for want in ((False, True) if cur.get("weapon_drawn") is True else (True,)): toggle_r(want, lambda s: s.get("weapon_drawn"), timeout=NATIVE_REQUEST_TIMEOUT_S, force_retry=had)
        stale[0] = spot_out[0] = False
    def button(name, ms, during=True):
        idle = input_ok()
        if stale[0]:
            recycle_stance()
            idle = input_ok()
        if row["name"] in ("light_attacks", "power_attack") and not any("button" in i for i in row["input"]):
            row["attack_base"] = idle
            _must(idle.get("attack_state") == 0 or qa_attack_events_live(idle), "ATTACK_STATE_STUCK")
        row["input"].append({"button": name, "hold_ms": ms})
        guard()
        sender.button(name, ms, during=held if during else None)
    def wait_drawn(cmd="state"):  # finish the native draw (~4.8 s) before any R
        try: return state(cmd, lambda s: s.get("weapon_drawn") is True, observe_timeout=6.0 if cmd == "draw" else 3.5, until=started + ACTION_QA_BUDGET_S)
        except (NativeQAError, ActionQAError): return (row.pop("failing_criterion", None), state())[1]
    def set_drawn(current, *, drawn, force_retry=False):
        dl, pre = min(started + ACTION_QA_BUDGET_S, clock() + 12), {}
        def check_w(s):
            _must(act_ready(s), "NATIVE_ACTION_STATE_UNVERIFIED")
            _must(s.get("sword_right") is True and ((s.get("left_empty") is True or s.get("flames_left") is True) if drawn else s.get("flames_left") is True), "WEAPON_EQUIPMENT_UNVERIFIED")
            _must(type(s.get("weapon_drawn")) is bool, "WEAPON_DRAW_STATE_UNVERIFIED")
            return s["weapon_drawn"]
        def can_toggle(s):
            if check_w(s) is drawn:
                if drawn and not row["input"] and "predrawn" not in row and not pre:
                    pre["sample"] = s
                    return True
                raise ActionQAError("WEAPON_TOGGLE_SOURCE_UNVERIFIED")
            return s.get("ready_weapon_input_enabled") is True
        def press_r_to(want, crit):
            try: return toggle_r(want, check_w, crit, until=dl, force_retry=force_retry)
            finally: spot_out[0] = False
        if not can_toggle(current): state(predicate=can_toggle, until=dl, criterion="ready_weapon_input_enabled")
        if pre:
            ident = pre["sample"].get("request_id")
            row["predrawn"] = {"t_s": next((x["t_s"] for x in reversed(row["state_samples"]) if ident and x.get("request_id") == ident), round(clock() - started, 3)), "request_id": ident}
            state(predicate=lambda s: check_w(s) is True and s.get("ready_weapon_input_enabled") is True, until=dl, criterion="ready_weapon_input_enabled")
            current = press_r_to(False, "weapon_sheathed_before_draw")
            if not can_toggle(current): state(predicate=can_toggle, until=dl, criterion="ready_weapon_input_enabled")
        return press_r_to(drawn, "weapon_drawn" if drawn else "weapon_sheathed")
    camera_is = lambda val, *, first: val.get("first_person") is first and val.get("third_person") is (not first)
    def set_camera(current, *, first):
        criterion = "first_person_true" if first else "third_person_true"
        def at_target(s):
            _must(camera_is(s, first=first) or camera_is(s, first=not first), "CAMERA_STATE_UNVERIFIED")
            return camera_is(s, first=first)
        if not at_target(current):
            current = input_ok()
            at_target(current)
        dl, attempts = min(started + ACTION_QA_BUDGET_S, clock() + 12), 0
        while clock() < dl:
            if not at_target(current):
                _must(attempts < 2, "NATIVE_STATE_UNVERIFIED", NativeQAError)
                try:
                    current = input_ok(dl)
                    if not at_target(current):
                        key("F", until=dl, ready=False)
                        attempts += 1
                except ActionQAError as exc:
                    if str(exc) not in ("NATIVE_ACTION_STATE_UNVERIFIED", "ACTION_OBSERVATION_DEADLINE"): raise
                    break
            if (rem := dl - clock()) <= 0: break
            try:
                reply = state(predicate=lambda s: camera_is(s, first=first), observe_timeout=min(5.0, rem), retry_timeouts=(attempts != 1), request_guard=cam_guard, criterion=criterion)
                row.pop("failing_criterion", None)
                return reply
            except NativeQAError as exc:
                if str(exc) not in ("NATIVE_STATE_UNVERIFIED", *NATIVE_RERUN_ERRORS) or clock() >= dl: raise
                current = state(predicate=act_ready, observe_timeout=dl - clock(), retry_timeouts=True, request_guard=cam_guard, criterion=criterion)
        row["failing_criterion"] = criterion
        raise NativeQAError("NATIVE_STATE_UNVERIFIED")
    def place_at_spot(require_controls=True):
        spot_out[0] = False
        for attempt in range(2):
            timed("focus_guard", sender.guard)
            _must(native.request("spot", guard=nguard).get("ok") is True, "QA_SPOT_REFUSED")
            outage, heights = {"seen": False}, [None]
            def at_spot_ready(s):
                if require_controls and not qa_controls_on(s):
                    outage["seen"] = True
                    return False
                heights.append(s.get("pos_z"))  # the spot lies about 78 units above the road: no input while the player falls
                return act_ready(s) and qa_at_spot(s) and heights[-2] is not None and abs(heights[-1] - heights[-2]) < 0.5
            try:
                placed = state(predicate=at_spot_ready, observe_timeout=8, retry_timeouts=True, request_guard=cam_guard, criterion="at_qa_spot")
                if outage["seen"]:
                    spot_out[0] = True
                    sleep(1.2)
                break
            except NativeQAError as exc:
                if str(exc) != "NATIVE_STATE_UNVERIFIED": raise
                if attempt == 0 and outage["seen"]:
                    row.pop("failing_criterion", None)
                    try: input_ok()
                    except ActionQAError as wait_exc:
                        if str(wait_exc) != "NATIVE_ACTION_STATE_UNVERIFIED": raise
                        row["failing_criterion"] = "at_qa_spot"
                        raise ActionQAError("QA_SPOT_UNVERIFIED") from wait_exc
                    if not spot_out[0]:
                        spot_out[0] = True
                        sleep(1.2)
                    continue
                raise ActionQAError("QA_SPOT_UNVERIFIED") from exc
        row.pop("failing_criterion", None)
        row["qa_spot"] = {k: placed.get(k) for k in ("pos_x", "pos_y", "pos_z", "yaw")}
        return placed
    def frame_camera():
        timed("focus_guard", sender.guard)
        framed = state_or("CAMERA_FRAME_UNVERIFIED", "camera_frame", predicate=qa_camera_framed, observe_timeout=8, retry_timeouts=True, request_guard=cam_guard, criterion="camera_framed")
        row.pop("failing_criterion", None)
        zoom["framed"], row["camera_frame"] = True, {k: framed[k] for k in ("zoom_target", "zoom_current", "pitch", "third_person")}
        return framed
    def clear_view(tag):
        if not (place_spot and pin_camera): return None
        timed("focus_guard", sender.guard)
        try: reply = native.request("camera_los", guard=nguard)
        except NativeQAError as exc:
            if str(exc) not in NATIVE_RERUN_ERRORS: raise
            rec = {"attempts": [], "clear": False, "steps": 0, "unavailable": True, "error": str(exc)}
            row.setdefault("camera_clear", {})[tag] = rec
            return rec
        los = {k: reply.get(k) for k in ("camera_x", "camera_y", "camera_z", "los_checked", "los_head_clear", "los_feet_clear", "yaw")}
        rec = {"attempts": [los], "clear": False, "steps": 0, "chosen_yaw": los.get("yaw")}
        if reply.get("los_checked") is not True: rec["unavailable"] = True
        else:
            cx, cy = los.get("camera_x"), los.get("camera_y")
            if _fnum(cx) and _fnum(cy) and cx < QA_SPOT["x"] - 650.0 and abs(cy - QA_SPOT["y"]) < 80.0: los["foliage_fringe"] = True
            rec["clear"] = bool(los["los_head_clear"] is True and los["los_feet_clear"] is True and not los.get("foliage_fringe"))
        row.setdefault("camera_clear", {})[tag] = rec
        return rec
    def soft_camera(step, fn, *args):
        try: return fn(*args)
        except (ActionQAError, NativeQAError) as exc:
            allowed = CAMERA_ONLY_REASONS if isinstance(exc, ActionQAError) else ("NATIVE_STATE_UNVERIFIED",)
            if str(exc) not in allowed: raise
            row.pop("failing_criterion", None)
            row.setdefault("camera_report", {})[step] = _unverified(str(exc))
            return None
    def unframe_camera():
        timed("focus_guard", sender.guard)
        _must(native.request("camera_unframe", guard=nguard).get("ok") is True, "CAMERA_UNFRAME_REFUSED")
        after_z = state(predicate=lambda s: s.get("zoom_valid") is True and s.get("zoom_framed_by_qa") is False, observe_timeout=8, retry_timeouts=True, request_guard=cam_guard, criterion="camera_unframed")
        zoom["framed"], row["camera_unframed"] = False, {"zoom_target": after_z.get("zoom_target"), "zoom_current": after_z.get("zoom_current")}
        return after_z
    def wheel_steps(step, total):
        for _ in range(total // 6):
            guard()
            sender.wheel(step)
            sleep(0.1)
    def record_trace(limit=None):
        events = getattr(sender, "key_events", ())[key_trace_start:]
        return [dict(ev, t_s=round(ev["monotonic_s"] - started, 3)) for ev in (events[-limit:] if limit else events)]
    group_names = ("third_person", "jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames", "sheathe_first_person")
    regain_focus, focus_reruns, native_reruns, start_at, initial = getattr(sender, "regain_focus", None), {}, {}, 0, None
    zoom = {"detents": 0, "framed": False}
    result["focus_reruns"], result["native_reruns"] = [], []
    pre_sent, key_trace_start, trace_lost, flames_at = 0, 0, 0, [-9.0]
    settle_flames = lambda: sleep(min(w, max(0.0, started + ACTION_QA_BUDGET_S - clock()))) if (w := flames_at[0] + 3.2 - clock()) > 0 else None
    try:
        while True:
            try:
                if initial is None:
                    initial = state()
                    _must((camera_is(initial, first=True) or camera_is(initial, first=False)) and initial.get("weapon_drawn") is False, "INITIAL_CAMERA_OR_SHEATH_UNVERIFIED")
                    previous = get_capture(start_capture("baseline"))
                    result["frame_sequence"].append(previous["path"])
                for name in group_names[start_at:]:
                    row = {"name": name, "status": "UNVERIFIED", "input": [], "state_samples": [], "started_s": round(clock() - started, 3)}
                    if name in native_reruns: row.update(attempt=2, rerun_reason=native_reruns[name]["reason"])
                    result["groups"].append(row)
                    pending, pre_sent = None, sender.sent
                    key_trace_start, trace_lost = len(getattr(sender, "key_events", ())), getattr(sender, "key_events_dropped", 0)
                    soft, shot_ok, pitch_stale = pin_camera and name in CAMERA_JUDGED_GROUPS and name != "third_person", True, False
                    def soft_fail(rkey, reason):
                        nonlocal shot_ok
                        if not soft: raise ActionQAError(reason)
                        row.setdefault("camera_report", {})[rkey], shot_ok = _unverified(reason), False
                    if place_spot:
                        if (placed := soft_camera("place_at_spot", place_at_spot) if soft else place_at_spot()) is None: shot_ok, pitch_stale = False, True
                        else: initial = dict(initial, pitch=placed.get("pitch"))
                    current = state(predicate=act_ready, retry_timeouts=True, request_guard=cam_guard, criterion="native_ready") if name == "third_person" else state()
                    if soft:
                        if (framed := soft_camera("frame_camera", frame_camera)) is None: shot_ok = False
                        else: current = framed
                    if name == "third_person":
                        current = set_camera(current, first=False)
                        if place_spot and not qa_at_spot(current):
                            placed = place_at_spot()
                            initial, current = dict(initial, pitch=placed.get("pitch")), placed
                        if pin_camera: frame_camera()
                        if callable(getattr(sender, "wheel", None)):
                            wheel_steps(-6, THIRD_PERSON_ZOOM_DETENTS)
                            current = state()
                            row["zoom_out_detents"] = zoom["detents"] = THIRD_PERSON_ZOOM_DETENTS
                            if pin_camera: current = frame_camera()
                    elif name == "jump_sprint":
                        deadline = min(started + ACTION_QA_BUDGET_S, clock() + SPRINT_OBSERVE_S)
                        loco_ok("jump_input_enabled", deadline, current)
                        jumps = current.get("jump_events") or 0
                        for row["jump_presses"] in (1, 2, 3):
                            key("Space", 150, until=min(started + ACTION_QA_BUDGET_S, deadline + 0.15), ready=False)
                            land_at, deadline = clock() + 1, min(started + ACTION_QA_BUDGET_S, deadline + 1.15)
                            binding = loco_ok("sprint_input_enabled", deadline)
                            if clock() < land_at:
                                sleep(land_at - clock())
                                binding = loco_ok("sprint_input_enabled", deadline)
                            if (binding.get("jump_events") or 0) > jumps: break
                        else: raise ActionQAError("JUMP_NOT_OBSERVED")
                        sprint_scan = binding.get("sprint_scan")
                        _must(type(sprint_scan) is int and 1 <= sprint_scan < 0xFF and sprint_scan not in (SCAN["W"], SCAN["Space"], SCAN["R"], SCAN["F"]), "SPRINT_BINDING_UNVERIFIED")
                        guard()
                        sprint_observe_s = deadline - clock()
                        _must(sprint_observe_s > 0, "ACTION_OBSERVATION_DEADLINE")
                        row["input"].append({"forward_scan": SCAN["W"], "sprint_scan": sprint_scan, "forward_lead_ms": 300, "hold_ms": 2000, "observe_limit_ms": int(1000 * sprint_observe_s)})
                        sender.sprint(sprint_scan, 2000, during=held, until=deadline)
                        end_safety()
                        _must((row.get("during") or {}).get("sprinting") is True, "SPRINT_STATE_UNVERIFIED")
                    elif name == "draw_sword": current = set_drawn(current, drawn=True)
                    elif name in ("light_attacks", "power_attack", "block", "flames"):
                        if pin_camera and name in CAMERA_JUDGED_GROUPS: clear_view(name)
                        row["aim"] = aim_safely()
                        left_ready = current.get("left_empty") is True or (name == "flames" and (name in focus_reruns or name in native_reruns) and current.get("flames_left") is True)
                        _must(current.get("sword_right") is True and left_ready, "SWORD_BLOCK_SETUP_UNVERIFIED")
                        if name == "flames":
                            try:
                                reply, flames_at[0] = state("flames"), clock()
                                refused = reply.get("flames_left") is not True and reply.get("in_combat") is True
                            except ActionQAError as exc:
                                if str(exc) != "NATIVE_ACTION_STATE_UNVERIFIED": raise
                                refused, flames_at[0] = True, clock()
                            if refused:
                                row.pop("failing_criterion", None)
                                state("combat_quiet")
                                state(predicate=lambda s: s.get("in_combat") is False)
                                state("flames")
                                flames_at[0] = clock()
                            equipped = lambda s: s.get("flames_left") is True and s.get("sword_right") is True
                            current = row["equipment"] = state(predicate=equipped)
                            sleep(0.8 if current.get("last_graph_event") == "SBF_ReadyStart" else 0.4)  # let SBF / 0.3 s EquipSpell sheathe settle
                            current = state(predicate=equipped)
                            if current.get("weapon_drawn") is False and (current := wait_drawn()).get("weapon_drawn") is False:
                                stale[0] = False
                                for retry in (0, 1):  # R is ignored until equip/sheathe settles
                                    try:
                                        settle_flames()
                                        current = set_drawn(state(predicate=lambda s: s.get("attack_state") == 0 and s.get("ready_weapon_input_enabled") is True, until=started + ACTION_QA_BUDGET_S, criterion="ready_weapon_input_enabled"), drawn=True, force_retry=True)
                                    except NativeQAError as exc:
                                        if retry or str(exc) != "NATIVE_STATE_UNVERIFIED": raise
                                        row.pop("failing_criterion", None)
                                        state("flames")
                                        flames_at[0] = clock()
                                        if wait_drawn().get("weapon_drawn") is True: break
                                    else: break
                                sleep(0.5)
                        if name == "light_attacks":
                            button("left", 80, during=False)
                            sleep(0.35)
                            button("left", 100)
                        else:
                            btn, ms = ("left", 1400) if name == "power_attack" else ("right", 1800 if name == "flames" else 1000)
                            for attempt in range(2):
                                try:
                                    button(btn, ms)
                                    break
                                except NativeQAError as exc:
                                    if attempt or str(exc) != "NATIVE_STATE_UNVERIFIED": raise
                                    row.pop("failing_criterion", None)
                                    recycle_stance()
                                    sleep(0.35)
                        during = row.get("during") or {}
                        _must(name not in ("light_attacks", "power_attack") or qa_attack_evidence(name == "power_attack", row.get("attack_base") or {}, during), "ATTACK_STATE_UNVERIFIED")
                        _must(name != "block" or during.get("blocking") is True, "BLOCK_STATE_UNVERIFIED")
                        _must(name != "flames" or during.get("casting_flames") is True, "CAST_STATE_UNVERIFIED")
                        if name == "flames": settle_flames()
                        dp = during.get("pitch")
                        row["camera_during"] = {"pitch": dp, "target_pitch": initial.get("pitch"), "third_person": during.get("third_person"), "aim_mode": row.get("aim_mode")}
                        if row.get("aim_mode") == "level_clear" and not (soft and pitch_stale) and (during.get("third_person") is not True or not _fnum(dp) or abs(dp - initial["pitch"]) > 0.35): soft_fail("level_during_action", "CAMERA_NOT_LEVEL_DURING_ACTION")
                    else:
                        if current.get("weapon_drawn") is False:
                            row["weapon_state_at_start"] = "sheathed"
                            if (current := (sleep(0.6), wait_drawn("draw"))[1]).get("weapon_drawn") is False: current = set_drawn(current, drawn=True, force_retry=True)
                            sleep(2.0)  # R 1.3 s after the drawn flag was swallowed
                        current = set_drawn(current, drawn=False, force_retry=True)
                        if zoom["detents"] and callable(getattr(sender, "wheel", None)):
                            wheel_steps(6, zoom["detents"])
                            row["zoom_restored_detents"], zoom["detents"] = zoom["detents"], 0
                            current = state()
                        if zoom["framed"]: current = unframe_camera()
                        current = set_camera(current, first=True)
                        row["aim_restored"] = level_camera(initial.get("pitch"), tolerance=0.12)
                    if name != "sheathe_first_person":
                        if soft and pitch_stale: row.setdefault("camera_report", {})["level"] = {"status": "SKIPPED", "reason": "PITCH_AT_SPOT_UNKNOWN"}
                        else:
                            level = level_camera(initial.get("pitch"), current=row.get("during") or current)
                            if level.get("third_person") is not True or abs(level["pitch"] - initial["pitch"]) > 0.13: soft_fail("level", "THIRD_PERSON_LEVEL_UNVERIFIED")
                            else: row["camera_level"] = {"third_person": level["third_person"], "pitch": level["pitch"], "target_pitch": initial["pitch"]}
                    if name != "sheathe_first_person" and callable(getattr(sender, "wheel", None)): sleep(0.08)
                    if pin_camera and name in CAMERA_JUDGED_GROUPS and pending is None: clear_view(name)
                    if pin_camera and name in CAMERA_JUDGED_GROUPS and shot_ok:
                        if pending is None:
                            read_shot = lambda: state(predicate=qa_camera_framed, observe_timeout=6, retry_timeouts=True, request_guard=cam_guard, criterion="camera_framed_at_shot")
                            if (ensure := soft_camera("camera_framed_at_shot", read_shot) if soft else read_shot()) is None: shot_ok = False
                            else: row["camera_frame_at_shot"] = {k: ensure[k] for k in ("zoom_target", "zoom_current", "pitch")}
                        elif row.get("during") and not qa_camera_zoom_framed(row["during"]): soft_fail("camera_frame_lost_during_action", "CAMERA_FRAME_LOST_DURING_ACTION")
                    if shot_ok:
                        frame = row["screenshot"] = get_capture(pending or start_capture(name))
                        result["frame_sequence"].append(frame["path"])
                        row["frame_delta"], previous = grid_luminance_difference(previous["image"], frame["image"]), frame
                    else:
                        join_pending()
                        row.setdefault("camera_report", {})["shot"] = {"status": "SKIPPED", "reason": "CAMERA_FRAMING_NOT_VERIFIED"}
                    guard()
                    if name in ("light_attacks", "power_attack"):
                        row["after"] = state_or("ATTACK_STATE_STUCK", predicate=lambda s: s.get("attack_state") == 0 or latched(s) or (qa_attack_events_live(s) and qa_input_ready(s, allow_latched=True)), observe_timeout=NATIVE_READY_WAIT_S + ATTACK_LATCH_S, retry_timeouts=True, criterion="attack_state_idle")
                        row["attack_state_latched"] = row["after"].get("attack_state") != 0
                    else: row["after"] = state()
                    row.update(runtime_logs=logs(), inputs_sent=sender.sent - pre_sent, key_events=record_trace(), key_events_dropped=getattr(sender, "key_events_dropped", 0) - trace_lost)
                    _must(row["runtime_logs"]["status"] == "PASS", "ACTION_RUNTIME_LOGS_" + row["runtime_logs"]["status"], status=row["runtime_logs"]["status"])
                    if shot_ok and row["frame_delta"] <= 0: soft_fail("frame_delta", "ACTION_FRAME_UNCHANGED")
                    row.update(end_safety())
                    if name in CAMERA_RECHECK_GROUPS and shot_ok:
                        try:
                            guard()
                            if place_spot and pin_camera:
                                place_at_spot(require_controls=False)
                                frame_camera()
                                clear_view(name + "-recheck")
                            level_camera(initial.get("pitch"), tolerance=0.12)
                            sleep(0.08)
                            row["camera_extra_screenshot"] = get_capture(start_capture(name + "-recheck"))
                        except (ActionQAError, NativeQAError, OSError, ValueError) as extra_exc: row["camera_extra_error"] = str(extra_exc)
                    row.update(status="PASS", reason="EXERCISED_OBSERVED_STABILITY", ended_s=round(clock() - started, 3))
                result.update(equipment_restore=({"status": "DEFERRED_TO_FULL_QA"} if defer_equipment_restore else state("equipment_restore", lambda s: s.get("equipment_restored") is True)), completion_safety=end_safety(), status="PASS", reason="EXERCISED_OBSERVED_STABILITY")
                break
            except (ActionQAError, NativeQAError, ForegroundLost, OSError, ValueError, TypeError) as exc:
                if isinstance(exc, ForegroundLost) and row is not None and row["name"] not in focus_reruns and callable(regain_focus):
                    name_lost, regained = row["name"], bool(_try_or(regain_focus, False, Exception))
                    note = {"group": name_lost, "reason": str(exc), "regained": regained, "inputs_sent": sender.sent - pre_sent, "at_s": round(clock() - started, 3), "key_events": record_trace(limit=12)}
                    focus_reruns[name_lost] = note
                    result["focus_reruns"].append(note)
                    if regained:
                        join_pending()
                        result["groups"].pop()
                        start_at = group_names.index(name_lost)
                        continue
                if isinstance(exc, NativeQAError) and str(exc) in NATIVE_RERUN_ERRORS and row is not None and row["name"] not in native_reruns and row["name"] in group_names:
                    name_lost = row["name"]
                    attempt = {k: row.get(k) for k in ("name", "status", "input", "started_s", "failing_criterion", "aim_mode")}
                    attempt.update(reason=str(exc), ended_s=round(clock() - started, 3), state_samples=len(row.get("state_samples") or ()), last_samples=list((row.get("state_samples") or ())[-3:]), inputs_sent=sender.sent - pre_sent)
                    note = {"group": name_lost, "reason": str(exc), "first_attempt": attempt, "resync": {"command": "state", "ok": False}}
                    native_reruns[name_lost] = note
                    result["native_reruns"].append(note)
                    try:
                        join_pending()
                        sync = native.request("state", guard=nguard, timeout=NATIVE_REQUEST_TIMEOUT_S)
                        note["resync"] = {"command": "state", "ok": bool(act_ready(sync)), "request_id": sync.get("request_id"), "at_s": round(clock() - started, 3)}
                    except (NativeQAError, ActionQAError, ForegroundLost, OSError, ValueError) as sync_exc: note["resync"] = {"command": "state", "ok": False, "error": str(sync_exc)}
                    if note["resync"]["ok"]:
                        result["groups"].pop()
                        start_at = group_names.index(name_lost)
                        continue
                status = exc.status if isinstance(exc, ActionQAError) else "UNVERIFIED"
                if row is not None:
                    row.update(status=status, reason=str(exc), ended_s=round(clock() - started, 3), key_events=record_trace(), key_events_dropped=getattr(sender, "key_events_dropped", 0) - trace_lost)
                    for k, v in (("failing_criterion", str(exc)), ("inputs_sent", sender.sent - pre_sent), ("process_alive", timed("process_alive", process_alive)), ("no_new_crash", not timed("health_check", health_check)), ("window", timed("window_state", window_state)), ("runtime_logs", logs())): row.setdefault(k, v)
                    if pending and not pending[0].is_alive():
                        frame = pending[1].get("frame")
                        row.setdefault("screenshot", frame)
                        if isinstance(frame, dict) and frame.get("path"): result["frame_sequence"].append(frame["path"])
                result.update(status=status, reason=str(exc), failed_group=row["name"] if row else "setup")
                break
    finally:
        result["elapsed_s"] = round(clock() - started, 3)
        lags, all_stages = list(getattr(native, "latencies_s", ()))[latency_start:], list(getattr(native, "stage_timings", ()))
        result["native_latency"] = {"count": len(lags), "max_s": round(max(lags), 3) if lags else None, "p50_s": round(statistics.median(lags), 3) if lags else None, "reply_timeouts": getattr(native, "reply_timeouts", 0) - timeouts_start, "stages": all_stages[stages_start:], "setup_stages": all_stages[:stages_start], "guard_components": {nm: {k: round(v, 3) if k in ("total_s", "max_s") else v for k, v in it.items()} for nm, it in guard_timings.items()}}
        result["within_budget"] = result["elapsed_s"] < ACTION_QA_BUDGET_S
        if not result["within_budget"]: result.update(status="UNVERIFIED", reason="ACTION_TIME_BUDGET")
    return result
def visits_due(visual_checks, smoke, screenshots, gated): return bool(visual_checks and not smoke and screenshots and gated)
# Bare-PC VERIFY: passes when every vision backend is absent and all native gates pass.
VISION_ABSENT_REASONS = frozenset(("NOT_INSTALLED", "LOCAL_PORT_CLOSED", "LOCAL_CPU_SERVICE_DOWN"))
def _shot_on_disk(path): return isinstance(path, str) and bool(path) and Path(path).is_file()
def _no_backend_verdict(verdict):
    if not isinstance(verdict, dict) or verdict.get("status") != "UNVERIFIED" or "recheck" in verdict or not str(verdict.get("reason") or "").startswith("VISION_NO_VERIFIED_BACKEND:"): return False
    leaves, stack = [], [verdict]
    while stack:
        if not isinstance((item := stack.pop()), dict) or not isinstance(item.get("parts") or {}, dict): return False
        if "attempts" in item: leaves.append(item)
        stack.extend((item.get("parts") or {}).values())
    return bool(leaves) and all(str(v.get("reason") or "").startswith("VISION_NO_VERIFIED_BACKEND:") and v.get("answer") is None and isinstance(v["attempts"], list) and v["attempts"] and all(isinstance(a, dict) and a.get("status") == "UNAVAILABLE" and not a.get("reason") for a in v["attempts"]) for v in leaves)
def _ui_no_backend_ok(ui):
    import modops_uiqa as uq
    if not isinstance(ui, dict) or ui.get("phase") != "all" or ui.get("reason") not in ("UI_SCREEN_OR_NATIVE_UNVERIFIED", "ALL_UI_AND_CLOSURES_JUDGED", "DOCUMENTED_NATIVE_LIMITATIONS"): return False
    checks, nav = ui.get("checks"), [n for n in (ui.get("navigation") or ()) if isinstance(n, dict) and n.get("verdict") is not None]
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks) or not all(_no_backend_verdict(n["verdict"]) for n in nav): return False
    closes = [c for c in checks if str(c.get("name")).endswith("_closed")]
    if not closes or any(c.get("status") != "PASS" or c.get("name") == "cleanup_closed" for c in closes) or not (uq.MENU_PHASE_REQUIRED | uq.MCM_PHASE_REQUIRED) <= {c.get("name") for c in checks}: return False
    mcm_nav = any(isinstance(n.get("step"), int) for n in nav)
    for c in (c for c in checks if not str(c.get("name")).endswith("_closed") and c.get("status") not in ("PASS", "NATIVE_UNAVAILABLE") and not (c.get("name") in uq.MENU_OPTIONAL and c.get("verdict") is None)):
        if not ((_no_backend_verdict(c["verdict"]) and _shot_on_disk(c.get("screenshot"))) if c.get("verdict") is not None else (mcm_nav and c.get("name") in uq.MCM_PHASE_REQUIRED and c.get("reason") == "MCM_NAVIGATION_UNVERIFIED")): return False
    return True
def deterministic_vision_fallback(res, listing, *, smoke=False):
    import modops_uiqa as uq
    if smoke or not isinstance(res, dict) or not isinstance(listing, dict) or listing.get("error"): return None
    rows, order = {r.get("name"): r for r in (listing.get("backends") or ()) if isinstance(r, dict)}, []
    for entry in ((listing.get("jobs") or {}).get("vision") or ()):
        if (name := entry.get("backend") if isinstance(entry, dict) else entry) == "none": break
        order.append(name)
    if not order or any((rows.get(b) or {}).get("status") != "UNAVAILABLE" or rows[b].get("reason") not in VISION_ABSENT_REASONS for b in order): return None
    st = lambda key: res[key].get("status") if isinstance(res.get(key), dict) else None
    if (st("actions"), st("combat_qa"), st("perf"), st("face_discoloration_fix")) != ("PASS",) * 4 or st("extra_actions") not in ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS") or (res.get("save_check") and st("save_check") != "PASS"): return None
    for v in (res.get("main_menu_qa"), (res.get("camera_qa") or {}).get(uq.CAMERA_GATING_GROUP)):
        if not ((v or {}).get("status") == "PASS" or (_no_backend_verdict(v) and _shot_on_disk(v.get("screenshot")))): return None
    return "DETERMINISTIC_NO_BACKEND" if _ui_no_backend_ok(res.get("ui_qa")) else None
def native_world_sample(native):
    reply = _try_or(lambda: native.request("state", timeout=1.0), None, (NativeQAError, OSError, ValueError), lambda exc: "native " + str(exc)[:80])
    if isinstance(reply, str): return {"loaded": False, "reason": reply}
    cell_id, world_id = reply.get("cell_form_id"), reply.get("worldspace_form_id")
    if reply.get("ready") is not True or type(cell_id) is not int or cell_id == 0 or type(world_id) is not int or type(reply.get("cell_exterior")) is not bool: return {"loaded": False, "reason": "NATIVE_NOT_READY"}
    if (cell := {"formId": f"{cell_id:08X}", "name": None, "isExterior": reply["cell_exterior"]})["isExterior"]: cell["worldspaceFormId"] = f"{world_id:08X}"
    return {"loaded": True, "cell": cell, "position": {axis: reply.get("pos_" + axis) for axis in ("x", "y", "z")}}
def _safe_sample(sample): return _try_or(sample, None, Exception, lambda exc: {"loaded": False, "reason": f"sampler raised {type(exc).__name__}"})
def _console_visit_hop(spec, prefix, sender, capture, sample, tick, alive, crash_probe, clock, **kw):
    return modops_visits.run_visit(spec, send=lambda b: send_guarded_console_command(sender, spec["command"], capture=lambda lbl: capture(f"{prefix}-{spec['key']}-{lbl}"), visit_world_closed={"verified": b.get("loaded") is True}), sample=sample, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, **kw)
def run_visits_stage(res, evidence, *, sender, capture, wait, sample, alive, crash_probe, finish, mark, since_launch, latest_crash, recover_focus=None, clock=time.monotonic, visit_fits=None, coc_retry_s=13.0):
    import modops_visits as vm
    mark("visits_start")
    safe, pending, retries, frames = lambda: _safe_sample(sample), {}, {}, {}
    def send_for(command, before):
        pending.clear()
        spec = next(s for s in vm.VISITS if s["command"] == command)
        world_closed = {"verified": isinstance(before, dict) and before.get("loaded") is True}
        def keep_first(shot):
            frames.setdefault(spec["key"], shot)
            return shot
        once = lambda tag="": send_guarded_console_command(sender, command, capture=lambda lbl: keep_first(capture(f"visit-{spec['key']}{tag}-{lbl}")), visit_world_closed=world_closed)
        if isinstance((outcome := once()), dict) and outcome.get("status") == "REFUSED_FOREGROUND" and outcome.get("keys") == 0 and recover_focus and recover_focus():
            if visit_fits is not None and not visit_fits(spec): return {"status": "REFUSED", "reason": vm.BUDGET_REASON, "keys": 0, "focus_retry": False}
            fresh = safe()
            world_closed["verified"], before = isinstance(fresh, dict) and fresh.get("loaded") is True, vm.observe(fresh)
            outcome = dict(once(), focus_retry=True) if world_closed["verified"] else dict(outcome, focus_retry=True, world_after_focus=fresh)
        if isinstance(outcome, dict) and outcome.get("status") == "SENT" and world_closed["verified"]: pending.update(spec=spec, at=clock(), cell=before.get("cell_form_id"), once=once, ref=outcome.get("console_reference"))
        return outcome
    def tick(seconds):  # a missed console toggle: resend once after coc_retry_s, never into an open console
        if pending and clock() - pending["at"] >= coc_retry_s:
            row, now = dict(pending), vm.observe(safe())
            pending.clear()
            if now.get("loaded") is True and row["cell"] is not None and now.get("cell_form_id") == row["cell"] and not vm.cell_matches(row["spec"], now):
                ref, key = row["ref"], row["spec"]["key"]
                probe = _console_panel_state(ref.get("before"), ref.get("open"), capture(f"visit-{key}-retry-probe"), want_open=False) if isinstance(ref, dict) else {"closed": False, "reason": "CONSOLE_STATE_UNCERTAIN"}
                retry = row["once"]("-retry") if probe["closed"] else {"status": "REFUSED", "reason": probe["reason"], "keys": 0}
                retries[key] = dict({k: v for k, v in retry.items() if k in ("status", "reason", "keys", "command_at")} if isinstance(retry, dict) else {"status": "SEND_ERROR"}, console_probe=probe)
        return wait(seconds)
    visits, failure, aborted = vm.run_visits(send_for=send_for, sample=safe, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, fits=visit_fits)
    res["visits"], evidence["visits_stage"] = {k: dict(v, coc_retry=retries[k]) if k in retries else v for k, v in visits.items()}, {"stage_s": round(since_launch(), 1)}
    if not failure and not aborted:  # the frame before the dungeon command already shows Whiterun
        res["visits"]["whiterun"]["lighting"] = vm.lighting_report([frames.get("dungeon")])
        pair = [capture("visit-dungeon-arrival")]  # at most 9.5 s, inside NATIVE_RESERVE_S
        if wait(SAME_SCENE_GAP_S): return True
        light = res["visits"]["dungeon"]["lighting"] = vm.lighting_report([*pair, capture("visit-dungeon-arrival-2")])
        if light["status"] == "FAIL":
            res["visits"]["dungeon"].update(status="FAIL", reason=light["reason"])
            failure = ("dungeon", light["reason"])
    mark("visits_end")
    if aborted: return True
    if failure:
        if failure[1] == vm.BUDGET_REASON: finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED")
        elif failure[1] in ("NEW_CRASH_LOG", "PROCESS_EXIT"): finish(failure[1], crash=latest_crash())
        else: finish(vm.failure_reason(failure), status="UNVERIFIED")
        return True
    return False
def run_c1_stage(res, evidence, *, cfg, fg, sender, perf_request, capture, wait, sample, alive, crash_probe,
                 budget, finish, mark, latest_crash, clock=time.monotonic, native=None):
    import modops_c1
    mark("c1_start")
    def hop(spec):
        if native is not None and getattr(native, "TOUR", None) and native.TOUR.fullmatch("tour " + spec["command"]):
            def send(_b):
                ok = native.request("tour " + spec["command"]).get("ok") is True
                return {"status": "SENT"} if ok else {"status": "REFUSED", "reason": "NATIVE_TOUR_REFUSED"}
            return modops_visits.run_visit(spec, send=send, sample=sample, tick=wait, alive=alive, crash_probe=crash_probe, clock=clock, stable_s=2.0)
        return _console_visit_hop(spec, "c1", sender, capture, sample, wait, alive, crash_probe, clock)
    vista_fn = lambda: run_vista_perf(perf_request, wait, budget, True)
    rows = modops_c1.run_stage(cfg["specs"], hop=hop, warmup_s=cfg["warmup_s"], wait=wait, fg=fg, vista=vista_fn)
    res["c1"] = {"fg": fg, "vistas": rows or []}
    mark("c1_end")
    return True if rows is None else finish("NEW_CRASH_LOG" if crash_probe() else "PROCESS_EXIT", crash=latest_crash()) if (crash_probe() or not alive()) else False
def _visit_commands(): return modops_visits.VISIT_COMMANDS + __import__("modops_c1").COMMANDS
def send_guarded_console_command(sender, command, *, capture=None, epoch=None, clock=None, sleep=None, closed_world_reference=None, visit_world_closed=None):
    visit = visit_world_closed is not None and command in _visit_commands()
    _must(isinstance(command, str) and bool(command) and not any(c != " " and not ("a" <= c <= "z" or (visit and "0" <= c <= "9")) for c in command), "QA console command has modifier-required or unsupported characters", ValueError)
    _must(visit or command in ("save " + QA_SAVE_NAME, "load " + QA_SAVE_NAME), "only the fixed QA save/load commands are allowed", ValueError)
    epoch, clock, sleep = epoch or time.time, clock or time.monotonic, sleep or time.sleep
    kind, pre_sent, start, phase = command.split(" ", 1)[0], sender.sent, clock(), "pre_open"
    outcome = {"status": "REFUSED", "reason": "NOT_STARTED", "command": command, "command_at": None, "keys": 0, "partial": False, "screenshots": {}, "timings": {}, "open_grid_delta": None, "open_signed_grid_delta": None, "console_open_proof": None, "console_close_proof": None, "close_strategy": None, "enter_attempted": False, "enter_sent": False, "enter_clock": None}
    def snapshot(step):
        began, frame = clock(), _record_shot(outcome, step, capture(f"save-check-{kind}-console-{step.replace('_', '-')}") if capture else None)
        outcome["timings"][step + "_capture_s"] = round(clock() - began, 3)
        return frame
    def timed_do(tkey, fn):
        t0 = clock()
        fn()
        outcome["timings"][tkey] = round(clock() - t0, 3)
    def result(status, reason):
        outcome.update(status=status, reason=reason, keys=sender.sent - pre_sent, partial=sender.sent > pre_sent, phase=phase)
        outcome["timings"]["total_s"] = round(clock() - start, 3)
        return outcome
    try:
        sender.guard()
        phase, orig = "proving_closed_world", snapshot("before")
        if (menu := save_refusal_proof(orig))["blocked"]:
            outcome.update(save_refusal=menu, refusal_frame=orig)
            return result("REFUSED", "SAVE_REFUSED_BY_GAME" if kind == "save" else "QA_MENU_BLOCKING")
        closed = ({"verified": visit_world_closed.get("verified") is True and _save_check_world_frame(orig), "source": "native_loaded_world", "reason": "NATIVE_LOADED_WORLD"} if visit else _console_closed_reference_proof(closed_world_reference, orig, sender))
        outcome["before_world_proof"] = outcome["before_closed_world_proof"] = closed
        if not closed["verified"]: return result("REFUSED", "CONSOLE_STATE_UNCERTAIN")
        phase, _ = "opening", sender.guard()
        timed_do("open_key_s", lambda: sender.key("Grave"))
        timed_do("open_settle_s", lambda: (sleep(0.6), sender.guard()))
        opened = snapshot("open")
        timed_do("console_pause_sample_s", lambda: (sleep(0.8), sender.guard()))
        paused = snapshot("open_paused")
        proof = _console_open_proof(orig, opened, paused, closed)
        outcome.update(console_open_proof=proof, open_grid_delta=proof["grid_delta"], open_signed_grid_delta=proof["signed_grid_delta"])
        if proof["reason"] != "OPEN_PROOF": return result("REFUSED", proof["reason"])
        outcome["console_reference"] = {"before": orig["image"], "open": opened["image"]}
        phase, _ = "typing", timed_do("typing_s", lambda: _type_console_chars(sender, command, sleep))
        phase, _ = "typed_frame", sender.guard()
        if not _save_check_world_frame(snapshot("typed")): return result("REFUSED", "CONSOLE_TYPED_EVIDENCE_MISSING")
        phase, _ = "submitting", sender.guard()
        outcome["command_at"], sent_at = epoch(), clock()
        outcome.update(enter_clock=sent_at, enter_attempted=True)
        sender.key("Enter")
        outcome["enter_sent"], outcome["timings"]["enter_key_s"] = True, round(clock() - sent_at, 3)
        phase, _ = "after_enter", timed_do("after_enter_settle_s", lambda: (sleep(1.0), sender.guard()))
        entered = snapshot("after_enter")
        if kind == "save":
            after_proof = outcome["after_enter_console_proof"] = _console_panel_state(orig["image"], opened["image"], entered, want_open=True)
            if (refusal := save_refusal_proof(entered))["blocked"]:
                outcome.update(save_refusal=refusal, refusal_frame=entered)
                return result("REFUSED", "SAVE_REFUSED_BY_GAME")
            if not after_proof["open"]: return result("REFUSED", "CONSOLE_LEFT_OPEN")
            phase, _ = "closing", sender.guard()
            timed_do("close_key_s", lambda: sender.key("Grave"))
            timed_do("close_settle_s", lambda: (sleep(0.6), sender.guard()))
            shut = snapshot("closed")
            verification = _console_panel_state(orig["image"], opened["image"], shut, want_open=False)
            if not (v := verification)["closed"] and "rebound" in v and v["rebound"] >= v["required_rebound"] and v["baseline_error"] < v["open_error"]:
                outcome["console_close_first_proof"] = v  # NPC or cloud drift: one more sample, no key
                timed_do("close_recheck_settle_s", lambda: (sleep(1.0), sender.guard()))
                shut = snapshot("closed_recheck")
                verification = _console_panel_state(orig["image"], opened["image"], shut, want_open=False)
            if _save_check_world_frame(shut): outcome["console_reference"]["closed"] = shut
            outcome.update(console_close_proof=verification, close_strategy="guarded_grave_verified")
            if not verification["closed"]: return result("REFUSED", "CONSOLE_LEFT_OPEN")
            outcome["sent_at_verified_close"] = sender.sent
        else:
            for n in range(1, 3 if kind == "load" else 1):
                if not _console_panel_state(orig["image"], opened["image"], entered, want_open=True)["open"] or sum(abs(a - b) for a, b in zip(paused["image"]["grid"][:64], entered["image"]["grid"][:64])) / 64 > 3 * CONSOLE_STILL_GRID_NOISE: break  # still the paused scene, not a fade
                outcome["enter_retries"] = outcome.get("enter_retries", 0) + 1
                sender.guard(), sender.key("Enter"), sleep(1.0), sender.guard()
                outcome["final_enter_step"] = f"after_enter_retry_{n}"  # run_save_load_check reads the final step
                entered = snapshot(outcome["final_enter_step"])
            outcome.update(close_strategy="load_auto_close_verify_after_world", console_close_proof={"closed": None, "reason": "AWAIT_POSTLOAD"})
            if _is_black_frame(entered): outcome["after_enter_loading_frame"] = entered
    except ForegroundLost as exc:
        outcome["error"] = str(exc)
        return result("REFUSED_FOREGROUND", "FOREGROUND_LOST")
    except (OSError, ValueError, KeyError) as exc:
        outcome["error"] = _err(exc)
        return result("SEND_ERROR", "CONSOLE_SEND_ERROR")
    return result("SENT", "COMMAND_SUBMITTED")
def _frame_luma_check(frame, *, reject_err=False):
    if not isinstance(frame, dict) or (reject_err and frame.get("error")) or not isinstance(frame.get("path"), str) or not frame["path"]: return None
    image = frame.get("image") or {}
    try:
        _paired_grids(image, image)
        mean, spread = image["mean_luma"], image["spread_luma"]
        return (mean, spread) if _fnum(mean) and _fnum(spread) else None
    except (KeyError, TypeError, ValueError, AttributeError): return None
def _save_check_world_frame(frame):
    ms = _frame_luma_check(frame)
    return ms is not None and WORLD_BLACK_FLOOR_LUMA <= ms[0] <= 255 and WORLD_BLACK_FLOOR_SPREAD <= ms[1] <= 128
def _await_arrival_world_frame(arrival, capture, wait_fn, *, polls=60, interval=2.0):
    for _ in range(0 if _save_check_world_frame(arrival) else polls):
        if wait_fn(interval): return arrival, True
        if _save_check_world_frame(arrival := capture("arrival-settle") or arrival): return arrival, False
    return arrival, False
def _is_black_frame(frame):
    ms = _frame_luma_check(frame, reject_err=True)
    return ms is not None and 0 <= ms[0] < WORLD_BLACK_FLOOR_LUMA and 0 <= ms[1] < WORLD_BLACK_FLOOR_SPREAD
def _no_symlinks(path):
    for part in (path, *path.parents): _must(not part.is_symlink(), f"symlink preserved: {part}", OSError)
def _reg_file_stat(path):
    _no_symlinks(path)
    info = path.lstat()
    _must(stat.S_ISREG(info.st_mode), f"not a regular file: {path}", OSError)
    return info
_fstamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
def _copy_evidence(source, directory, *, expected=None, newer_than=None, settle=None):
    target = directory / source.name
    record = {"source": str(source), "copy": str(target), "size": None, "mtime": None, "mtime_ns": None, "source_sha256": None, "copy_sha256": None, "verified": False}
    try:
        before = _reg_file_stat(source)
        record.update(size=before.st_size, mtime=before.st_mtime, mtime_ns=before.st_mtime_ns)
        _must(newer_than is None or before.st_mtime > newer_than, "source is not newly owned by this save check", OSError)
        _must(expected is None or (before.st_size, before.st_mtime_ns) == expected, "source changed since its stable observation", OSError)
        if settle is not None:
            settle(SAVE_CHECK_STABLE_SECONDS)
            _must(_fstamp(before) == _fstamp(_reg_file_stat(source)), "source changed since its stable observation", OSError)
        _no_symlinks(target)
        directory.mkdir(parents=True, exist_ok=True)
        record["source_sha256"] = hash_file(source)
        with source.open("rb") as src, target.open("xb") as dst: shutil.copyfileobj(src, dst, 1 << 20)
        record["copy_sha256"] = hash_file(target)
        _must(_fstamp(before) == _fstamp(_reg_file_stat(source)) and hash_file(source) == record["source_sha256"], "source changed while copying evidence", OSError)
        _must(record["source_sha256"] == record["copy_sha256"], "evidence SHA-256 mismatch", OSError)
        record["verified"] = True
    except (OSError, ValueError) as exc: record["error"] = _err(exc)
    return record
def _qa_history_file(path):
    for part in (path, *path.parents):
        info = _try_or(part.lstat, None, FileNotFoundError)
        if info is not None and (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400): raise OSError(f"reparse path preserved: {part}")
    if (before := _try_or(lambda: _reg_file_stat(path), None, FileNotFoundError)) is None: return None
    with path.open("rb") as stream: data, after = stream.read(), os.fstat(stream.fileno())
    _must(_fstamp(before) == _fstamp(after), f"QA history changed during observation: {path}", OSError)
    return data, _fstamp(before)
def _qa_history_snapshot(ctx):
    paths = dict.fromkeys(ess.parent / kind / (QA_SAVE_NAME + ".json") for ess, _ in _qa_save_paths(ctx) for kind in ("ConversationHistory", "DialogueHistory"))
    return {path: _qa_history_file(path) for path in paths}
@contextlib.contextmanager
def _locked_qa_history(path, *, delete):
    _must(os.name == "nt", "Exclusive QA history restoration is Windows-only", OSError)
    import msvcrt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = wapi(k, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    close = wapi(k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    info = wapi(k, "GetFileInformationByHandleEx", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    set_info = wapi(k, "SetFileInformationByHandle", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    def open_verified(target, access, share, flags, *, directory):
        if (h := create(str(target), access, share, None, 3, flags | 0x00200000, None)) in (None, ctypes.c_void_p(-1).value): raise ctypes.WinError(ctypes.get_last_error())
        attrs = (wintypes.DWORD * 2)()
        try:
            checked_win32(info(h, 9, attrs, ctypes.sizeof(attrs)))
            _must(not (attrs[0] & 0x400 or bool(attrs[0] & 0x10) != directory), "Reparse point or unexpected type in QA history path", OSError)
        except BaseException:
            close(h)
            raise
        return h
    with contextlib.ExitStack() as stack:
        for folder in reversed(path.absolute().parents): stack.callback(close, open_verified(folder, 0x81, 0x3, 0x02000000, directory=True))
        handle = open_verified(path, 0x80000000 | (0x10000 if delete else 0x40000000), 0, 0, directory=False)
        try: fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDONLY if delete else os.O_RDWR))
        except BaseException:
            close(handle)
            raise
        with os.fdopen(fd, "rb" if delete else "r+b") as stream: yield stream, lambda: checked_win32(set_info(handle, 4, ctypes.byref(ctypes.c_ubyte(1)), 1))
def _rewrite_qa_history(stream, data):
    stream.seek(0)
    stream.write(data)
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())
    stream.seek(0)
    _must(stream.read() == data, "Could not verify the QA history bytes after writing", OSError)
def _restore_qa_history(before, checkpoint, *, game_closed, save_command, run_dir):
    contents, current = (lambda snap: snap[0] if snap is not None else None), {path: _qa_history_file(path) for path in before}
    if not (changed := [path for path in before if contents(before[path]) != contents(current[path])]): return {"status": "UNCHANGED", "paths": [], "preserved": []}
    submitted = save_command.get("command_at")
    _must(game_closed is True and save_command.get("enter_sent") is True and save_command.get("command") == "save " + QA_SAVE_NAME and _fnum(submitted) and submitted > 0, "QA history differs without a proven save and game exit", OSError)
    _must(all(path in checkpoint and checkpoint[path] == current[path] for path in changed), "QA history differs from the owned save checkpoint", OSError)
    submitted_ns, preserved = round(submitted * 1_000_000_000), []
    for index, path in enumerate(changed, 1):
        seen = current[path]
        _must(seen is not None and seen[1][3] >= submitted_ns, f"{'Missing QA history has no observed mutation time' if seen is None else 'Changed QA history predates submission'}: {path}", OSError)
        copied = _copy_evidence(path, run_dir / "save-check-history" / f"{index}-{path.parent.name}", expected=(seen[1][2], seen[1][3]))
        _must(copied["verified"] and _qa_history_file(path) == seen, f"Cannot verify preserved QA history: {path}", OSError)
        preserved.append(copied)
    for path in changed:
        orig = contents(before[path])
        with _locked_qa_history(path, delete=orig is None) as (stream, delete_exact_file):
            require_desktop_lease("save_check_history_restore")
            info = os.fstat(stream.fileno())
            _must(info.st_nlink == 1 and (stream.read(), _fstamp(info)) == current[path], f"QA history changed before exclusive restoration: {path}", OSError)
            if orig is None: delete_exact_file()
            else:
                try: _rewrite_qa_history(stream, orig)
                except OSError:
                    _rewrite_qa_history(stream, current[path][0])
                    raise
        _must(contents(_qa_history_file(path)) == orig, f"QA history restoration differs: {path}", OSError)
    return {"status": "RESTORED", "paths": [str(p) for p in changed], "preserved": preserved}
def _crash_evidence(ctx, run_dir, observed, started_at, launched_at, sleep):
    directory = run_dir / "save-check-crash"
    ev, ess = {"directory": str(directory), "files": [], "errors": [], "crash_log": None}, Path(observed["path"])
    for path in (ess, ess.with_suffix(".skse")):
        expected, settle = (observed["size"], observed["mtime_ns"]), None
        if path.suffix == ".skse":
            if not path.exists() and not path.is_symlink():
                ev["missing_cosave"] = str(path)
                continue
            expected, settle = None, sleep
        ev["files"].append(_copy_evidence(path, directory, expected=expected, newer_than=started_at, settle=settle))
    roots, logs = ([Path(os.environ["MODOPS_CRASH_DIR"])] if os.environ.get("MODOPS_CRASH_DIR") else []) + [Path(ctx.ini) / "SKSE", Path(ctx.mo2) / "overwrite" / "SKSE"], []
    for root in roots:
        try:
            _no_symlinks(root)
            for path in root.glob("crash-*.log"):
                if not path.is_symlink():
                    if (info := _reg_file_stat(path)).st_mtime >= launched_at: logs.append((info.st_mtime_ns, path, info.st_size))
        except OSError as exc: ev["errors"].append(f"{root}: {type(exc).__name__}: {exc}")
    if logs:
        mtime_ns, path, size = max(logs, key=lambda item: item[0])
        copied = _copy_evidence(path, directory, expected=(size, mtime_ns))
        ev["files"].append(copied)
        ev["crash_log"] = copied["copy"]
    ev["status"] = "VERIFIED" if not ev["errors"] and all(i["verified"] for i in ev["files"]) else "UNCERTAIN"
    return ev
def dismiss_save_refusal(sender, command, capture, sleep, reference=None):
    ev = {"closed": False, "screenshots": [], "keys": [], "reason": "DISMISSAL_UNVERIFIED"}
    if not (command.get("save_refusal") or {}).get("known_modal"): return ev
    orig = (command.get("console_reference") or {}).get("before") or (command.get("refusal_frame") or {}).get("image")
    def clear_world(frame):
        if not (menu := save_refusal_proof(frame))["regions_available"] or menu["blocked"] or not _save_check_world_frame(frame): return False
        a, b = _paired_grids(orig, frame["image"])
        idxs = [i for i in range(144) if not (3 <= i // 16 <= 5 and 5 <= i % 16 <= 10) and not (i // 16 == 0 and i % 16 <= 4)]
        r = _pearson([a[i] for i in idxs], [b[i] for i in idxs])
        return bool(r is not None and r >= CONSOLE_CLOSED_MATCH_MIN_CORR)
    try:
        def shot(label):
            sender.guard()
            frame = capture("save-refusal-" + label)
            ev["screenshots"].append(frame)
            return frame
        def tap_key(k, wait_s):
            sender.guard()
            sender.key(k)
            ev["keys"].append(k)
            sleep(wait_s)
        pair = command.get("console_reference") or {}
        if command.get("enter_sent"):
            if not (command.get("after_enter_console_proof") or {}).get("open"): return ev
            cur = shot("before-console-close")
            fresh = ev["console_open_before_escape"] = _console_panel_state(pair["before"], pair["open"], cur, want_open=True)
            if not fresh["open"] or not save_refusal_proof(cur)["known_modal"]: return ev
            tap_key("Escape", 0.6)
        frame = shot("before-dismiss")
        closed = (_console_panel_state(pair["before"], pair["open"], frame, want_open=False) if command.get("enter_sent") else dict(c := _console_closed_reference_proof(reference, frame, sender), closed=c["verified"]))
        ev["console_closed_before_dismissal"] = closed
        if not closed["closed"]: return ev
        if (menu := save_refusal_proof(frame))["known_modal"]: tap_key("Enter", 1)
        elif menu["blocked"]: return ev
        for index in range(4):
            if clear_world(shot(f"closed-{index}")):
                sleep(0.5)
                if clear_world(second := shot("closed-confirmed")):
                    ev.update(closed=True, frame=second, reason="MODAL_CLOSED_VERIFIED", console_strategy="proven_closed_then_only_modal_enter", console_diagnostic=_postload_console_panel_proof(second))
                    return ev
            sleep(1)
    except (ForegroundLost, OSError, ValueError, KeyError) as exc: ev["error"] = _err(exc)
    return ev
def run_save_load_check(ctx, sender, pid, *, health_check, process_alive, window_state, capture, cpu_seconds, load_frame=None, load_signal=None, clock=None, sleep=None, epoch=None, save_timeout=SAVE_CHECK_SAVE_TIMEOUT, load_timeout=SAVE_CHECK_LOAD_TIMEOUT, post_seconds=SAVE_CHECK_POST_SECONDS, closed_world_reference=None, run_dir=None, launched_at=None, pre_save_state=None, pre_save_restored=False, post_load_state=None, history_checkpoint=None, second_attempt_fits=None):
    clock, sleep, epoch = clock or time.monotonic, sleep or time.sleep, epoch or time.time
    load_signal = load_signal or (lambda at: papyrus_activity_signal(ctx, at, coc_at=at))
    if history_checkpoint is not None: history_checkpoint.clear()
    result = _unverified("NOT_STARTED", save_path=None, size=0, timings={}, screenshot_after_load=None, commands={}, load_signal=None, cleanup={"removed": [], "errors": []})
    cands = _qa_save_paths(ctx)
    paths, started_at = [p for pair in cands for p in pair], epoch()
    preexisting = [str(p) for p in paths if p.exists() or p.is_symlink()]
    def stop(status, reason, **details):
        result.update(status=status, reason=reason, **details)
        return result
    def wait_save(deadline, submitted_at, *, check_health=False):
        fingerprint = candidate = unchanged_since = None
        while True:
            if check_health and (health_check() or not process_alive()): return {"status": "HEALTH_FAILED"}
            for ess, _ in cands:
                if ess.is_symlink(): return {"status": "SYMLINK", "path": str(ess)}
                try: info = ess.stat()
                except FileNotFoundError: continue
                if info.st_size <= 0 or info.st_mtime <= submitted_at: continue
                if (cur := ((str(ess), info.st_size, info.st_mtime_ns))) != fingerprint: fingerprint, candidate, unchanged_since = cur, ess, clock()
                if clock() - unchanged_since >= SAVE_CHECK_STABLE_SECONDS: return {"status": "STABLE", "path": str(ess), "size": info.st_size, "mtime_ns": info.st_mtime_ns}
            if clock() >= deadline: return {"status": "NOT_STABLE" if candidate is not None else "NOT_WRITTEN", "path": str(candidate) if candidate else None}
            sleep(min(0.25, max(0.0, deadline - clock())))
    if preexisting: return stop("UNVERIFIED", "SAVE_NAME_ALREADY_EXISTS", existing=preexisting)
    try:
        reference = closed_world_reference
        for attempt in range(2):
            if pre_save_state is not None:
                st_pre = pre_save_state()
                result.setdefault("pre_save_states", []).append(st_pre)
                if not (qa_native_restored_ready(st_pre) if pre_save_restored else qa_native_ready(st_pre) and st_pre.get("equipment_restored") is True): return stop("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED")
            command = result["commands"]["save"] = send_guarded_console_command(sender, "save " + QA_SAVE_NAME, capture=capture if attempt == 0 else (lambda lbl: capture("retry-" + lbl)), epoch=epoch, clock=clock, sleep=sleep, closed_world_reference=reference)
            result["commands"].setdefault("save_attempts", []).append(command)
            if command.get("reason") == "SAVE_REFUSED_BY_GAME":
                result.setdefault("save_refusals", []).append(command["save_refusal"])
                prior = command.get("before_closed_world_proof") or _console_closed_reference_proof(reference, command["refusal_frame"], sender)
                if attempt or not prior.get("verified"): return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if command.get("enter_attempted"):
                    settled = result["cleanup"]["save_observation"] = wait_save(command["enter_clock"] + save_timeout, command["command_at"], check_health=True)
                    if settled["status"] != "NOT_WRITTEN": return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if any(p.exists() or p.is_symlink() for p in paths) or health_check() or not process_alive(): return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                dismissal = result["save_refusal_dismissal"] = dismiss_save_refusal(sender, command, capture, sleep, reference)
                if not dismissal["closed"]: return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if second_attempt_fits is not None and not second_attempt_fits(): return stop("UNVERIFIED", NATIVE_SESSION_BUDGET)
                reference = dict(closed_world_reference or {}, frame=dismissal["frame"], sent_at_checkpoint=sender.sent)
                continue
            if command["status"] != "SENT": return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME" if result.get("save_refusals") else "SAVE_INPUT_" + (command.get("reason") if command["status"] == "REFUSED" else command["status"]))
            break
        save_started = clock()
        if health_check() or not process_alive(): return stop("FAIL", "GAME_HEALTH_FAILED_DURING_SAVE")
        seen = result["cleanup"]["save_observation"] = wait_save(command["enter_clock"] + save_timeout, command["command_at"], check_health=True)
        if seen["status"] in ("HEALTH_FAILED", "SYMLINK"): return stop("FAIL", "GAME_HEALTH_FAILED_DURING_SAVE" if seen["status"] == "HEALTH_FAILED" else "SAVE_FILE_IS_SYMLINK")
        if seen["status"] != "STABLE":
            if result.get("save_refusals"): return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
            return stop("FAIL", "SAVE_NOT_WRITTEN_CONSOLE_TYPED_EVIDENCE_MISSING" if not screens.get("typed") else "SAVE_NOT_WRITTEN_CONSOLE_AFTER_ENTER_EVIDENCE_MISSING") if not (screens := command.get("screenshots") or {}).get("typed") or not screens.get("after_enter") else stop("FAIL", "SAVE_FILE_NOT_STABLE_AFTER_CONSOLE_TYPED" if seen["status"] == "NOT_STABLE" else "SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED")
        result["save_path"], result["size"] = seen["path"], seen["size"]
        if history_checkpoint is not None:
            for snap in (False, True):
                sender.guard()
                if not process_alive(): return stop("FAIL", "GAME_HEALTH_FAILED_AT_SAVE_CHECKPOINT")
                if not snap: snapshot = _qa_history_snapshot(ctx)
            history_checkpoint.update(snapshot)
        result["timings"]["save_s"] = round(clock() - save_started, 2)
        from modops_newgame import cosave_status
        if (cosave := result.setdefault("cosave", cosave_status(Path(seen["path"]).parent, QA_SAVE_NAME)))["status"] != "PASS": return stop("FAIL", cosave["reason"])
        if not _save_check_world_frame(before := capture("save-check-before-load")): return stop("FAIL", "PRELOAD_WORLD_FRAME_UNVERIFIED")
        def preload_native_world(): return False if post_load_state is None else _try_or(lambda: qa_native_world_observed(result.setdefault("preload_native_state", post_load_state()), pid), False, (NativeQAError, ForegroundLost, OSError, ValueError), lambda exc: (result.update(preload_native_state={"error": str(exc)}), False)[1])
        save_command = result["commands"]["save"]
        load_reference = {"source": "pre_load_closed", "frame": (save_command.get("console_reference") or {}).get("closed"), "pid": pid, "sent_at_checkpoint": sender.sent, "world_qa_passed": (closed_world_reference or {}).get("world_qa_passed"), "walk_checks": (closed_world_reference or {}).get("walk_checks"), "save_close_verified": (save_command.get("console_close_proof") or {}).get("closed") is True and save_command.get("sent_at_verified_close") == sender.sent, "native_world": preload_native_world}
        preload_proof = result["preload_closed_world_proof"] = _console_closed_reference_proof(load_reference, before, sender)
        if not preload_proof["verified"]: return stop("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN")
        load_reference.update(frame=before, sent_at_checkpoint=sender.sent)
        command = result["commands"]["load"] = send_guarded_console_command(sender, "load " + QA_SAVE_NAME, capture=capture, epoch=epoch, clock=clock, sleep=sleep, closed_world_reference=load_reference)
        if command["status"] != "SENT": return stop("UNVERIFIED", "LOAD_INPUT_" + (command.get("reason") if command["status"] == "REFUSED" else command["status"]))
        started, deadline, samples = clock(), clock() + load_timeout, []
        final = command.get("final_enter_step", "after_enter")
        ae_err, ae_path, ae_frame = (command.get("screenshot_errors") or {}).get(final), command["screenshots"].get(final), command.get("after_enter_loading_frame")
        if command.get("enter_sent") is True:
            if ae_err == "SCREENSHOT_BLANK" and ae_path is None: samples.append({"t": 0.0, "source": "commands.load.screenshot_errors.after_enter", "pid": pid, "visible": False, "path": None, "error": ae_err})
            elif not ae_err and _is_black_frame(ae_frame) and ae_path == ae_frame["path"]: samples.append({"t": 0.0, "source": "commands.load.after_enter_loading_frame", "pid": pid, "visible": False, "path": ae_path, "error": None})
        result["loading_samples"], loading_seen, last_frame_at = samples, bool(samples), float("-inf")
        while clock() < deadline:
            if health_check() or not process_alive(): return stop("FAIL", "GAME_HEALTH_FAILED_DURING_LOAD")
            if signal := load_signal(command["command_at"]):
                result["load_signal"] = {"source": "papyrus_activity", "evidence": signal}
                break
            if load_frame is not None and clock() - last_frame_at >= 1.5:
                last_frame_at, frame = clock(), load_frame()
                if not (visible := _save_check_world_frame(frame)) and (frame.get("error") == "SCREENSHOT_BLANK" or ("path" in frame and "image" in frame)): loading_seen = True
                samples.append({"t": round(clock() - started, 2), "visible": visible, "path": frame.get("path"), "error": frame.get("error")})
                if loading_seen and visible:
                    result["load_signal"] = {"source": "loading_then_world_frames"}
                    break
            sleep(min(0.8, max(0.0, deadline - clock())))
        if result["load_signal"] is None: return stop("FAIL", "LOAD_WORLD_TIMEOUT")
        result["timings"]["reload_s"] = round(clock() - started, 2)
        def verify_postload(cap_name, res_key, scr_key, proof_key):
            shot = result[res_key] = capture(cap_name)
            if not _save_check_world_frame(shot): return None, "POSTLOAD_WORLD_FRAME_UNVERIFIED"
            proof = _postload_console_proof(shot, pid, post_load_state, sender.guard, sleep)
            command["screenshots"][scr_key] = shot.get("path")
            command.setdefault("console_close_proof", {})[proof_key] = proof
            return (shot, None) if proof["closed"] else (None, proof["reason"])
        command["console_close_proof"] = {}
        first, err_reason = verify_postload("save-check-after-load", "screenshot_after_load", "post_load_closed", "after_load")
        if err_reason: return stop("FAIL", err_reason)
        if (first_cpu := cpu_seconds()) is None: return stop("FAIL", "POSTLOAD_CPU_UNVERIFIED")
        def check_post_alive():
            if health_check() or not process_alive(): return None, ("FAIL", "GAME_HEALTH_FAILED_AFTER_LOAD", {})
            win = window_state()
            return (win, None) if win.get("window_found") is True and win.get("hung") is False else (None, ("FAIL", "POSTLOAD_WINDOW_UNRESPONSIVE", {"window": win}))
        post_started = clock()
        while clock() - post_started < post_seconds:
            _, err = check_post_alive()
            if err: return stop(err[0], err[1], **err[2])
            sleep(min(2.0, max(0.0, post_seconds - (clock() - post_started))))
        window, err = check_post_alive()
        if err: return stop(err[0], err[1], **err[2])
        last, err_reason = verify_postload("save-check-post-20s", "post_load_screenshot", "post_20s_closed", "post_20s")
        if err_reason: return stop("FAIL", err_reason)
        last_cpu, wall = cpu_seconds(), clock() - post_started
        delta, frame_change = ((last_cpu - first_cpu) if last_cpu is not None else None), _try_or(lambda: grid_luminance_difference(first["image"], last["image"]), None, (ValueError, TypeError, KeyError))
        result["timings"]["post_load_s"] = round(wall, 2)
        result["post_load_checks"] = {"frame_grid_delta": frame_change, "cpu_delta_s": delta, "window": window, "process_alive": True}
        return stop("FAIL", "POSTLOAD_WORLD_NOT_STABLE") if delta is None or wall < post_seconds or delta / wall < WORLD_MIN_IDLE_CPU_PER_WALL or frame_change is None or frame_change <= WORLD_MIN_IDLE_FRAME_CHANGE else stop("PASS", "SAVE_RELOAD_VERIFIED")
    except (NativeQAError, ForegroundLost) as exc: return stop("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED", error=str(exc))
    except (OSError, ValueError, TypeError, AttributeError) as exc: return stop("FAIL", "SAVE_CHECK_DRIVER_ERROR", error=_err(exc))
    finally:
        cleanup, saved = result["cleanup"], result["commands"].get("save") or {}
        entered, seen, unsettled, missing = saved.get("enter_attempted", False), cleanup.get("save_observation") or {}, False, False
        if entered and seen.get("status") != "STABLE":
            waited_at = clock()
            seen = _try_or(lambda: wait_save(saved["enter_clock"] + save_timeout, saved["command_at"]), None, (OSError, ValueError, TypeError), lambda exc: {"status": "CHECK_ERROR", "error": _err(exc)})
            cleanup.update(settle_wait_s=round(clock() - waited_at, 2), save_observation=seen)
            if seen["status"] == "STABLE": cleanup["late_save_stable"], result["save_path"], result["size"] = seen["path"], seen["path"], seen["size"]
            else:
                missing = bool(_try_or(lambda: seen["status"] == "NOT_WRITTEN" and not any(p.exists() or p.is_symlink() for p in paths), False))
                unsettled, cleanup["absence_verified"] = not missing, missing
        failed_load, crash_ev = (result["commands"].get("load") or {}).get("enter_attempted") and result["status"] != "PASS" and seen.get("status") == "STABLE", None
        if failed_load:
            run_dir = run_dir or (Path(ctx.profile_dir) / "modops-worldqa" / dt.datetime.fromtimestamp(started_at).strftime("%Y%m%d-%H%M%S"))
            try:
                run_dir = Path(run_dir)
                _must(run_dir.parent == Path(ctx.profile_dir) / "modops-worldqa", "crash evidence must stay in this profile's world QA run", ValueError)
                crash_ev = _crash_evidence(ctx, run_dir, seen, started_at, started_at if launched_at is None else launched_at, sleep)
            except (OSError, ValueError, TypeError, AttributeError) as exc: crash_ev = {"status": "UNCERTAIN", "files": [], "errors": [_err(exc)]}
            result["crash_evidence"] = crash_ev
            unsettled = unsettled or crash_ev["status"] != "VERIFIED"
        for path in paths:
            try:
                if failed_load and (path.exists() or path.is_symlink()):
                    copied = next((item for item in crash_ev["files"] if item["source"] == str(path)), None)
                    if crash_ev["status"] == "VERIFIED" and copied:
                        try:
                            info = _reg_file_stat(path)
                            _must((info.st_size, info.st_mtime_ns) == (copied["size"], copied["mtime_ns"]) and hash_file(path) == copied["source_sha256"], "source changed before cleanup", OSError)
                        except OSError as exc:
                            copied.update(verified=False, error=_err(exc))
                            crash_ev["status"] = "UNCERTAIN"
                    if crash_ev["status"] != "VERIFIED" or not copied:
                        unsettled = True
                        cleanup.setdefault("preserved_evidence", []).append(str(path))
                        continue
                if path.is_symlink(): cleanup["errors"].append(f"symlink preserved: {path}")
                elif path.is_file():
                    info = path.stat()
                    unstable_ess = entered and path.suffix.casefold() == ".ess" and seen.get("status") == "STABLE" and str(path) == seen["path"] and (info.st_size, info.st_mtime_ns) != (seen["size"], seen["mtime_ns"])
                    if unsettled or missing or unstable_ess:
                        unsettled, missing = True, False
                        cleanup.setdefault("preserved_unstable", []).append(str(path))
                    elif info.st_mtime <= started_at: cleanup["errors"].append(f"older file preserved: {path}")
                    else:
                        path.unlink()
                        cleanup["removed"].append(str(path))
            except OSError as exc: cleanup["errors"].append(f"{path}: {type(exc).__name__}: {exc}")
        if cleanup["errors"]: cleanup["status"], result["status"], result["reason"] = "FAILED", "FAIL", "QA_SAVE_CLEANUP_FAILED"
        elif unsettled or missing:
            cleanup["status"], cleanup["prior_status"], cleanup["prior_reason"] = ("UNCERTAIN" if unsettled else "NOT_CREATED"), result["status"], result["reason"]
            result["status"] = "UNVERIFIED"
            result["reason"] = "QA_SAVE_CLEANUP_UNCERTAIN" if unsettled else ("SAVE_REFUSED_BY_GAME" if result.get("save_refusals") else "SAVE_FILE_NOT_CREATED")
        else: cleanup["status"] = "VERIFIED" if entered else "NOT_REQUIRED"
    return result
_HEADING, _FRAME = re.compile(r"^\S.*:\s*$"), re.compile(r"^\s*\[\s*\d+\s*\](?:\[([PS?])\])?\s+(?:0x[0-9A-Fa-f]+\s+)?(.*)$")
_STACK_MODULE = re.compile(r"([A-Za-z0-9_.\-]+\.(?:dll|exe))\+", re.I)
_PLUGIN_LIGHT = re.compile(r"^\s*\[\s*FE\s*:?\s*([0-9A-Fa-f]{1,3})\s*\]\s+(.+?\.(?:esp|esm|esl))\b", re.I)
_PLUGIN_FULL = re.compile(r"^\s*\[\s*([0-9A-Fa-f]{1,2})\s*\]\s+(.+?\.(?:esp|esm|esl))\b", re.I)
_OBJECT_HEADER = re.compile(r'\[0x([0-9A-Fa-f]{1,8})\]\s+\("([^"]+\.(?:esp|esm|esl))"\)', re.I)
_FILE_FIELD, _FORMID = re.compile(r'\bFile:\s*"([^"\n]+?\.(?:esp|esm|esl))"', re.I), re.compile(r"\bForm ?ID:?\s*0x([0-9A-Fa-f]{1,8})\b", re.I)
_TABLES = {"PLUGINS", "MODULES", "SKSE PLUGINS", "SYSTEM SPECS"}
def parse_crash_log(text):
    sections = []
    for line in text.splitlines():
        if _HEADING.match(line): sections.append((line.strip().rstrip(":").strip(), []))
        elif sections: sections[-1][1].append(line)
    sources, full, light, plugins, formids = {}, {}, {}, [], []
    for name, rows in sections:
        up = name.upper()
        if "CALL STACK" in up:
            default = "S" if "RECONSTRUCTED" in up else "P"
            for row in rows:
                fr = _FRAME.match(row)
                if mod := _STACK_MODULE.search(fr.group(2)) if fr else None:
                    key = next((k for k in sources if k.casefold() == mod.group(1).casefold()), mod.group(1))
                    if sources.get(key) != "P": sources[key] = "S" if (fr.group(1) or default) != "P" else "P"
        elif up == "PLUGINS":
            for row in rows:
                if (m := _PLUGIN_LIGHT.match(row)): light[int(m.group(1), 16)] = m.group(2).strip()
                elif (m := _PLUGIN_FULL.match(row)): full[int(m.group(1), 16)] = m.group(2).strip()
    order = {name: i for i, name in enumerate(sources)}
    stack_modules = sorted(sources, key=lambda n: (sources[n] != "P", order[n]))
    def add_plugin(name):
        if name.casefold() not in {p.casefold() for p in plugins}: plugins.append(name)
    def add_formid(val, plug):
        if (entry := {"formid": f"{val:08X}", "plugin": plug}) not in formids: formids.append(entry)
        if plug: add_plugin(plug)
    for name, rows in sections:
        if name.upper() not in _TABLES and "CALL STACK" not in name.upper():
            for row in rows:
                for raw, plug in _OBJECT_HEADER.findall(row): add_formid(int(raw, 16), plug.strip())
                for plug in _FILE_FIELD.findall(row): add_plugin(plug.strip())
                for raw in _FORMID.findall(row):
                    val = int(raw, 16)
                    add_formid(val, light.get((val >> 12) & 0xFFF) if val >> 24 == 0xFE else full.get(val >> 24))
    return {"stack_modules": stack_modules, "stack_sources": sources, "plugins": plugins, "formids": formids}
class ModIndex:
    def __init__(self, ctx):
        from modops_conflicts import profile_mods
        self.ctx, self._files = ctx, {}
        self.order = ["overwrite", *(n for n, enabled in profile_mods(ctx.profile_dir) if enabled)]
    def _listing(self, folder, suffixes): return _try_or(lambda: {p.name.casefold() for p in Path(folder).iterdir() if p.is_file() and p.name.casefold().endswith(suffixes)}, set())
    def winner(self, filename, *, base=False):
        key, hits = filename.casefold(), []
        for mod in self.order:
            if mod not in self._files:
                folder = Path(self.ctx.mo2) / ("overwrite" if mod == "overwrite" else Path("mods") / mod)
                self._files[mod] = (self._listing(folder / "SKSE" / "Plugins", (".dll",)), self._listing(folder, (".esp", ".esm", ".esl", ".exe")))
            dlls, root = self._files[mod]
            if key in (dlls if key.endswith(".dll") else root):
                if not base: return mod
                hits.append(mod)
        if not hits: return None
        is_cht = lambda m: re.search(r"(?<![a-z0-9])(?:cht|traditional chinese)(?![a-z0-9])|繁體|繁中|漢化|中文|^zz\s*[-_]", m, re.I)
        real = [m for m in hits if not _SKIP_CRASH_OWNERS.match(m) and not is_cht(m)]
        return real[0] if real else next((m for m in hits if not _SKIP_CRASH_OWNERS.match(m)), None)
    def asset_winner(self, rel):
        norm = rel.replace("\\", "/")
        if re.match(r"(?i)^/?data/", norm): norm = re.sub(r"(?i)^/?data/", "", norm)
        elif re.match(r"(?i)^(?:[a-z]:|/)", norm): norm = re.sub(r"(?i)^(?:[a-z]:)?(?:/.*?)?/data/", "", norm)
        norm = norm.lstrip("/")
        low = norm.lower()
        if low.endswith((".nif", ".hkx")) and not low.startswith("meshes/"): norm = "meshes/" + norm
        elif low.endswith(".dds") and not low.startswith("textures/"): norm = "textures/" + norm
        if ":" in norm or ".." in norm.split("/") or norm.casefold() in _CORE_CRASH_ASSETS: return None
        for mod in self.order:
            if _SKIP_CRASH_OWNERS.match(mod): continue
            folder = (Path(self.ctx.mo2) / "mods" / mod).resolve()
            cand = (folder / norm).resolve()
            if cand.is_relative_to(folder) and cand.is_file(): return mod
        return None
_SKIP_CRASH_OWNERS = re.compile(r"^(?:overwrite|modops - |(?:pgpatcher|bodyslide|pandora|easynpc|dyndolod|texgen|xlodgen).*output)", re.I)
_CORE_CRASH_ASSETS = frozenset(("meshes/actors/character/character assets/skeleton.nif", "meshes/actors/character/character assets female/skeleton_female.nif", "meshes/actors/character/behaviors/0_master.hkx", "meshes/actors/character/characters/defaultmale.hkx", "meshes/actors/character/characters female/defaultfemale.hkx"))
_CORE_HOOK_DLLS, _CRASH_ASSET_RE = frozenset(("crashlogger.dll", "enginefixes.dll", "tbbmalloc.dll", "skse64_1_7_104.dll", "usvfs_x64.dll", "bink2w64.dll")), re.compile(r"([\"'`])((?:(?!\1)[^\r\n])+?\.(?:nif|dds|hkx))\1", re.I)
def map_crash_to_mods(ctx, text):
    import modops_loggates as lg
    parsed, index = parse_crash_log(text), ModIndex(ctx)
    modules, plugins = {d: index.winner(d) for d in parsed["stack_modules"]}, {p: index.winner(p, base=True) for p in parsed["plugins"]}
    is_hook = lambda d: d.casefold() in _CORE_HOOK_DLLS
    fault = re.search(r"(?m)^Unhandled exception\b.* at 0x[0-9A-Fa-f]+ ([^+\r\n]+\.dll)\+", text)  # the log can end before its call stack; the failing instruction itself still names its DLL
    if fault and not is_hook(fault[1].strip()) and (mod := index.winner(fault[1].strip())): return {"probable_mod": mod, "via": f"fault:{fault[1].strip()}", "stack_source": "P", "modules": modules, "plugins": plugins, "formids": parsed["formids"]}
    probable, via, source = next(((m, f"dll:{d}", parsed["stack_sources"][d]) for d, m in modules.items() if m and not is_hook(d)), (None, None, None))
    if probable is None: probable, via = next(((plugins[e["plugin"]], f"formid:{e['formid']}:{e['plugin']}") for e in parsed["formids"] if e["plugin"] and plugins.get(e["plugin"])), (None, None))
    if probable is None: probable, via = next(((m, f"plugin:{p}") for p, m in plugins.items() if m), (None, None))
    if probable is None: probable, via = next(((m, f"asset:{a}") for _, a in dict.fromkeys(_CRASH_ASSET_RE.findall(lg._crash_focus(text))) if (m := index.asset_winner(a))), (None, None))
    return {"probable_mod": probable, "via": via, "stack_source": source, "modules": modules, "plugins": plugins, "formids": parsed["formids"]}
def crash_mod_report(ctx, crash): return crash if not crash or "mapping" in crash else _try_or(lambda: dict(crash, mapping=map_crash_to_mods(ctx, Path(crash["log"]).read_text(encoding="utf-8", errors="replace"))), None, (OSError, ValueError), lambda exc: dict(crash, mapping={"error": str(exc), "probable_mod": None}))
_PAPYRUS_STAMP = re.compile(rb"^\[(\d{2}/\d{2}/\d{4} - \d{2}:\d{2}:\d{2}[AP]M)\]")
def _line_epoch(raw):
    m = _PAPYRUS_STAMP.match(raw.lstrip())
    return _try_or(lambda: dt.datetime.strptime(m.group(1).decode("ascii"), "%m/%d/%Y - %I:%M:%S%p").timestamp()) if m else None
class SignalWatch:
    EVENT_CAP = 40
    def __init__(self, ctx, since):
        self.log, self.since = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log", since
        self.offset, self.pending, self.frozen, self.done, self.mtime, self.events = 0, b"", False, False, None, []
    def poll(self):
        try:
            if (st := self.log.stat()).st_mtime < self.since: return False
            self.mtime = st.st_mtime
            if st.st_size < self.offset: self.offset, self.pending, self.frozen = 0, b"", False
            with self.log.open("rb") as f:
                f.seek(self.offset)
                data = f.read()
        except OSError: return self.done
        self.offset += len(data)
        *lines, self.pending = (self.pending + data).split(b"\n")
        for raw in lines:
            if FREEZING in raw: kind, self.frozen = "freezing", True
            elif THAWING in raw: kind, self.done = "thawing", self.done or self.frozen
            else: continue
            if len(self.events) < self.EVENT_CAP:
                stamp = _line_epoch(raw)
                self.events.append({"t": round(time.time() - self.since, 1), "marker": kind, "line_t": None if stamp is None else round(stamp - self.since, 1), "line": raw.decode("utf-8", "replace").strip()})
        return self.done
    def evidence(self): return {"log": str(self.log), "done": self.done, "bytes_read": self.offset, "events": self.events, "log_mtime_t": None if self.mtime is None else round(self.mtime - self.since, 1)}
_COC_STAMP, _COC_EVENT_TID = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})"), re.compile(r"\bevent=(QA_[A-Z_]+)\b.*?\btid=(\d+)\b")
_COC_STAMP_MS = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})\]")
def _coc_datetime(line, *, ms=False):
    m = (_COC_STAMP_MS if ms else _COC_STAMP).match(line)
    return _try_or(lambda: dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f" if ms else "%Y-%m-%d %H:%M:%S"), None, (ValueError, OverflowError, OSError)) if m else None
def native_session_expiry_restore(lines):
    events = [(m.group(1), m.group(2), ln.strip()) for ln in lines if (m := _COC_EVENT_TID.search(ln))]
    if len(expiry := [i for i, (ev, _, _) in enumerate(events) if ev == "QA_NATIVE_SESSION_EXPIRED"]) != 1: return None
    tid = events[expiry[0]][1]
    before = [r for r in events[:expiry[0]] if r[1] == tid][-2:]
    if [r[0] for r in before] != ["QA_EQUIPMENT_RESTORED_VERIFIED", "QA_NATIVE_STATE_RESTORED_VERIFIED"] or any(ev == "QA_PREPARE_VERIFIED" for ev, _, _ in events[expiry[0] + 1:]): return None
    proof = [r[2] for r in before] + [events[expiry[0]][2]]
    stamps = [_coc_datetime(ln, ms=True) for ln in proof]
    return proof if all(stamps) and dt.timedelta(0) <= stamps[2] - stamps[0] <= dt.timedelta(seconds=1) else None
NATIVE_SESSION_S, NATIVE_STATE_WAIT_S, NATIVE_RESERVE_S, NATIVE_MCM_MIN_S = 900.0, 12.0, 20.0, 60.0
NATIVE_OCCLUSION_RECOVERY_S = 4 * (0.8 + 0.5)
CAPTURE_TIMEOUT_S, ARRIVAL_CAPTURE_TIMEOUT_S, FOCUS_RETURN_S, SAME_SCENE_GAP_S = 4.0, 10, 8.0, 1.5
CONSOLE_OPEN_S, CONSOLE_PAUSE_S, CONSOLE_ENTER_S, CONSOLE_CLOSE_S, CONSOLE_KEY_GAP_S = 0.6, 1.5, 1.0, 0.6, 0.04
LOAD_POLL_OVERSHOOT_S, NATIVE_SESSION_BUDGET = 5.0, "NATIVE_SESSION_BUDGET"
NATIVE_RESTORE_S = NATIVE_REQUEST_TIMEOUT_S + NATIVE_STATE_WAIT_S
NATIVE_TAIL_S, VISION_RESULT_TIMEOUT_S = NATIVE_RESTORE_S + NATIVE_RESERVE_S, 360.0
MENUS_LATER_STEPS = ("menu_close", "equipment_restore", "walk_perf", "idle")
def console_cost_s(command, *, save=False): return CONSOLE_OPEN_S + CONSOLE_PAUSE_S + CONSOLE_ENTER_S + (CONSOLE_CLOSE_S if save else 0.0) + CONSOLE_KEY_GAP_S * (len(command) - 1) + (6 if save else 5) * CAPTURE_TIMEOUT_S
def native_step_cost_s(step):
    import modops_combat_qa, modops_uiqa
    visit, walk_post = max(console_cost_s(c) for c in modops_visits.VISIT_COMMANDS) + FOCUS_RETURN_S + modops_visits.ARRIVAL_TIMEOUT_S + modops_visits.STABLE_S + modops_visits.POLL_S + 1.0, NATIVE_REQUEST_TIMEOUT_S + NATIVE_OCCLUSION_RECOVERY_S + 5 * CAPTURE_TIMEOUT_S
    state_reads = 4 * (NATIVE_REQUEST_TIMEOUT_S + FOCUS_RETURN_S) + NATIVE_REQUEST_TIMEOUT_S + 1.0
    return {"equipment_restore": NATIVE_REQUEST_TIMEOUT_S + NATIVE_STATE_WAIT_S, "walk_post": walk_post, "perf_yaw": NATIVE_REQUEST_TIMEOUT_S + 2.0, "vista_perf": 6 * NATIVE_REQUEST_TIMEOUT_S + CAPTURE_TIMEOUT_S + 2 * modops_combat_qa.PERF_VISTA_SETTLE_S + modops_combat_qa.PERF_VISTA_SECONDS,
        "walk_perf": WALK_SECONDS + WALK_MAX_INTERRUPTIONS * WALK_FOREGROUND_RETURN_S + 2 * NATIVE_REQUEST_TIMEOUT_S + PERF_EXTENSION_MAX_S + walk_post, "idle": IDLE_SECONDS + WALK_FOREGROUND_RETURN_S + CAPTURE_TIMEOUT_S,
        "save_check": (state_reads + console_cost_s("save " + QA_SAVE_NAME, save=True) + min(SAVE_CHECK_SAVE_TIMEOUT, SAVE_CHECK_GATE_SAVE_S) + CAPTURE_TIMEOUT_S
                       + console_cost_s("load " + QA_SAVE_NAME) + min(SAVE_CHECK_LOAD_TIMEOUT, SAVE_CHECK_GATE_LOAD_S) + LOAD_POLL_OVERSHOOT_S + CAPTURE_TIMEOUT_S + SAVE_CHECK_POST_SECONDS + 2.0 + CAPTURE_TIMEOUT_S),
        "menu_close": 4 * (0.2 + modops_uiqa.CLOSE_POLLS * 0.25 + (1 + modops_uiqa.CLOSE_POLLS) * modops_uiqa.CLOSE_READ_TIMEOUT_S) + modops_uiqa.CLOSE_READ_TIMEOUT_S,
        "mcm_min": NATIVE_MCM_MIN_S, "visit": visit, "visits": len(modops_visits.VISITS) * visit, "restore": NATIVE_RESTORE_S, "reserve": NATIVE_RESERVE_S,}[step]
def native_now(): return time.time()
class NativeSessionBudget:
    def __init__(self, end, clock=None): self.end, self.clock, self.skipped = end, clock or native_now, []
    def session_left(self, now=None): return self.end - (self.clock() if now is None else now)
    def fits(self, step, *, extra=0.0):
        left, need = self.session_left(), native_step_cost_s(step) + extra + NATIVE_TAIL_S
        if left >= need: return True
        self.skipped.append({"step": step, "left_s": round(left, 1), "need_s": round(need, 1)})
        return False
    def deadline_before(self, *later): return self.end - sum(native_step_cost_s(s) for s in later) - NATIVE_TAIL_S
def run_vista_perf(request, wait, budget, frame_generation, night=None):
    import modops_combat_qa as qa
    if budget is not None and not budget.fits("vista_perf", extra=native_step_cost_s("walk_post") + native_step_cost_s("idle")): return _unverified("PERF_VISTA_" + NATIVE_SESSION_BUDGET)
    if night is not None and isinstance(dark := request("vista_night"), dict) and dark.get("ok") is True and (wait(qa.PERF_VISTA_SETTLE_S) or night()): return None
    locked, frames = request("vista_lock"), None  # noon again
    try:
        if isinstance(locked, dict) and locked.get("vista_locked") is True:
            if wait(qa.PERF_VISTA_SETTLE_S): return None
            request("perf_reset")
            request("perf_start")
            if wait(qa.PERF_VISTA_SECONDS): return None
            frames = qa.native_perf(request("perf_stop"))
    finally: request("vista_release")
    return qa.evaluate_vista_perf(frames, locked, frame_generation)
DWM_THROTTLE_HZ, DWM_AWAKE_HZ, DWM_WAKE_MAX_S = 45.0, 60.0, 30.0
def dwm_flush_hz(*, samples=5, dwm=None, clock=time.perf_counter):
    if type(samples) is not int or samples < 1 or (os.name != "nt" and dwm is None): return None
    try:
        fn = (dwm if dwm is not None else ctypes.WinDLL("dwmapi")).DwmFlush
        if int(fn()) != 0: return None  # warmup: drop the partial interval
        t0 = clock()
        for _ in range(samples):
            if int(fn()) != 0: return None
        dt_s = clock() - t0
        return round(samples / dt_s, 2) if _fnum(dt_s) and dt_s > 1e-4 else None
    except (OSError, AttributeError, TypeError, ValueError): return None
_REAL_POPEN = subprocess.Popen
def wake_display_if_standby(hz_fn=None, send_fn=None, *, sleep=time.sleep):
    """DPMS standby caps DWM near 32 Hz and fails perf gates: a 0-pixel move wakes the monitor. Never raises."""
    hz = lambda: _try_or(lambda: (hz_fn or (lambda n: dwm_flush_hz(samples=n)))(6), None, Exception)  # noqa: E731
    out = {"woken": False, "before_hz": round(before, 2) if _fnum(before := hz()) else None}
    if not (_fnum(before) and 0 < before < DWM_THROTTLE_HZ): return out
    try: (send_fn or (lambda: _send_mouse(0, 0)))()  # MOUSEEVENTF_MOVE, dx = dy = 0
    except Exception as exc: return dict(out, error=_err(exc))
    sleep(0.25)
    return dict(out, woken=True, after_hz=round(after if _fnum(after := hz()) else before, 2))
def prepare_walk_perf(refresh_hz, combat_dwm_hz, *, perf_request, sender, wait, budget, evidence, dwm_fn=dwm_flush_hz):
    if not _fnum(refresh_hz) or refresh_hz < 90: return False
    import modops_combat_qa as qa
    throttled, awake = (lambda v: _fnum(v) and 0 < v < DWM_THROTTLE_HZ), (lambda v: _fnum(v) and v >= DWM_AWAKE_HZ)
    hz0 = hz = dwm_fn()
    if throttled(hz0):
        waited, need_s = 0.0, sum(map(native_step_cost_s, ("walk_perf", "vista_perf", "idle"))) + NATIVE_TAIL_S + 2.5
        _try_or(lambda: sender.mouse(0, 0, steps=1), None, (OSError, ValueError, DesktopLeaseError, ForegroundLost))
        while waited + 2.0 <= DWM_WAKE_MAX_S and (budget is None or budget.session_left() >= need_s):  # not fits(): it records a skip
            if wait(2.0): return True
            waited, hz = waited + 2.0, dwm_fn()
            if hz is None or awake(hz): break
        evidence["dwm_vblank_recovery"] = {"refresh_hz": refresh_hz, "combat_hz": list(combat_dwm_hz), "before_hz": hz0, "after_hz": hz, "waited_s": round(waited, 1)}
    if awake(hz) and any(map(throttled, (*combat_dwm_hz, hz0))):
        prev = qa.native_perf(perf_request("perf_sample")) or {}
        med, p1, max_ms = (prev.get(k) for k in ("median_fps", "p1_low_fps", "max_frame_ms"))
        if throttled(med) and _fnum(p1) and _fnum(max_ms) and p1 >= med * 0.85 and max_ms <= qa.PERF_HITCH_MAX_MS:  # flat cap only: GPU stalls and hitches stay
            perf_request("perf_reset")
            evidence["perf_reset_after_dwm_throttle"] = {"combat_median_fps": med, "combat_p1_low_fps": p1, "combat_max_frame_ms": max_ms, "dwm_hz": hz}
    return False
def before_native_deadline(deadline, fn, *args, clock=time.time): return _unverified("JUDGE_NATIVE_SESSION_DEADLINE") if clock() >= deadline else fn(*args)
def native_session_deadline(lines, launched): return native_session_end(lines, launched) - NATIVE_TAIL_S
def native_session_end(lines, launched):
    base = launched
    for line in lines:
        if (found := _COC_EVENT_TID.search(line)) and found.group(1) in ("QA_CLOCK_POSTER_STARTED", "QA_DATA_LOADED_ARMED"):  # poster starts after kDataLoaded
            if (parsed := _coc_datetime(line, ms=True)) is not None:
                try: armed = parsed.timestamp()
                except OverflowError: break
                if armed >= launched:
                    base = armed
                    if found.group(1) == "QA_CLOCK_POSTER_STARTED": break
    return base + NATIVE_SESSION_S
def settle_vision_jobs(jobs, deadline, *, clock=time.time, cap_s=VISION_RESULT_TIMEOUT_S):
    out, late = dict.fromkeys(jobs), []
    for last, row in ((False, list(jobs.items())), (True, late)):  # who still waits in the queue is asked again once the others are through
        for what, job in row:
            if isinstance(job, dict):
                out[what] = job
                continue
            rem = deadline - clock()
            try: out[what] = job.result(timeout=max(0.0, min(cap_s, rem)))
            except TimeoutError:
                if not last: late.append((what, job))
                else: job.cancel()
                out[what] = _unverified(("JUDGE_NATIVE_SESSION_DEADLINE:" if rem <= cap_s else "JUDGE_TimeoutError:") + what)
            except Exception as exc: out[what] = _unverified(f"JUDGE_{type(exc).__name__}:{what}")
    return out
def coc_command_time(ctx, since): return next((c["at"] for c in reversed(coc_command_rows(ctx, since)) if c["at"] is not None), None)
def papyrus_activity_signal(ctx, since, *, coc_at=None, threshold=25, include_coc_second=False, allow_pending_followup=False):
    if (coc_at := coc_at if coc_at is not None else coc_command_time(ctx, since)) is None: return None
    path = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"
    if (raw_lines := _try_or(lambda: path.read_bytes().splitlines() if path.stat().st_mtime >= since else None, None, OSError)) is None: return None
    seconds = [inst for raw in raw_lines if (inst := _line_epoch(raw)) is not None and (inst > coc_at or (include_coc_second and inst == coc_at))]
    if len(seconds) < (threshold if allow_pending_followup else threshold + 1): return None
    pending = None
    for i, stamp in enumerate(seconds):
        if stamp - coc_at > 120: break
        j = i
        while j < len(seconds) and seconds[j] - stamp <= 8: j += 1
        if j - i >= threshold:
            late = next((val for val in seconds[j:] if val >= stamp + 20), None)
            burst = {"signal": "papyrus_activity", "coc_at": coc_at, "burst_at": stamp, "burst_lines": j - i, "followup_at": late, "followup_delay": None if late is None else round(late - stamp, 2), "verified": False}
            if late is not None: return burst
            if allow_pending_followup and pending is None: pending = burst
    return pending
def _single_executed_coc(commands):
    if not isinstance(commands, list) or len(commands) != 1 or not isinstance(commands[0], dict): return None
    line, at = commands[0].get("line"), commands[0].get("at")
    if not isinstance(line, str) or not _fnum(at): return None
    parsed = _coc_datetime(line)
    if parsed is None or not re.search(r"^\[[^\]]+\](?:[ \t]+\[[^\]]+\])*[ \t]+event=COC_SUBMITTED[ \t]+command\[coc riverwood\][ \t]+execute\[true\](?:[ \t]+tid=\d+)?[ \t]*$", line, re.I): return None
    try: return at if at == parsed.timestamp() else None
    except (OverflowError, OSError): return None
def _smoke_papyrus_followup(ctx, since, read_state, guard, pid):
    if (command_at := _single_executed_coc(coc_command_rows(ctx, since))) is None or command_at + 1.5 < since: return None
    burst = papyrus_activity_signal(ctx, since, coc_at=command_at, include_coc_second=True, allow_pending_followup=True)
    if burst is None or burst["followup_at"] is not None: return burst
    try:
        guard()
        if (started := time.time()) - burst["burst_at"] < 20: return None
        require_desktop_lease("worldqa_smoke_followup")
        reply = read_state()
        require_desktop_lease("worldqa_smoke_followup")
        guard()
    except (NativeQAError, ForegroundLost, OSError, ValueError): return None
    followed = time.time()
    return None if not qa_native_world_observed(reply, pid) or not 0 <= followed - started <= 3 else dict(burst, followup_at=followed, followup_delay=round(followed - burst["burst_at"], 2), followup_source="native_state", native_followup_started_at=started, native_followup_state=reply)
def calibration_sample(ctx, st, pid, launched): return {"t": round(time.time() - launched, 1), "cpu_s": st._process_cpu_seconds(pid), "skse_log_bytes": _try_or(lambda: (Path(ctx.ini) / "SKSE" / "skse64.log").stat().st_size)}
def skse_plugin_loaded(ctx, since, marker):
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    out = {"loaded": False, "line": None, "rejected_lines": [], "log": str(log)}
    if (text := _try_or(lambda: log.read_text(encoding="utf-8-sig", errors="replace") if log.stat().st_mtime >= since else None, None, OSError)) is None: return out
    starts = [m.start() for m in re.finditer(r"(?im)^SKSE64 runtime: initialize", text)]
    for line in (text[starts[-1]:] if starts else text).splitlines():
        if marker in line.casefold():
            if _COC_REJECTED.search(line): out["rejected_lines"].append(line.strip())
            elif re.match(r"(?i)^plugin\s", line) and "loaded correctly" in line.casefold(): out["line"] = line.strip()
    out["loaded"] = out["line"] is not None and not out["rejected_lines"]
    return out
def coc_plugin_evidence(ctx, since): return skse_plugin_loaded(ctx, since, "modopsqacoc.dll")
def _coc_log_lines(ctx, since):
    log = Path(ctx.ini) / "SKSE" / COC_LOG
    return _try_or(lambda: log.read_text(encoding="utf-8-sig", errors="replace").splitlines() if log.stat().st_mtime >= since else [], [])
def coc_log_tail(ctx, since, lines=12): return _coc_log_lines(ctx, since)[-lines:]
def message_box_menu_evidence(ctx, since):
    latest = None
    for line in _coc_log_lines(ctx, since):
        ev = re.search(r"\bevent=QA_MESSAGE_BOX_(OPEN|CLOSE)_EVENT\b", line)
        if ev: latest = {"open": ev.group(1) == "OPEN", "line": line.strip(), "source": "MessageBoxMenu_open_close_event"}
    return latest if latest and latest["open"] else None
def qa_coc_events(ctx, since):
    events = []
    for line in _coc_log_lines(ctx, since):
        ev, parsed = re.search(r"\bevent=(QA_[A-Z_]+|COC_SUBMITTED)\b", line), _coc_datetime(line)
        if ev and parsed is not None:
            try: at = parsed.timestamp()
            except OverflowError: continue
            tid = re.search(r"\btid=(\d+)\b", line)
            events.append({"event": ev.group(1), "at": at, "thread_id": int(tid.group(1)) if tid else None, "line": line})
            if len(events) >= 256: break
    return events
def qa_input_trace(ctx, since):
    lines = [ln for ln in _coc_log_lines(ctx, since) if "event=QA_INPUT_" in ln or "event=QA_SPRINT_TRACE" in ln]
    trace_log = Path(ctx.ini) / "SKSE" / "ModOpsQACoc.trace.log"
    try:
        if trace_log.stat().st_mtime >= since: lines.extend(trace_log.read_text(encoding="utf-8-sig", errors="replace").splitlines())
    except OSError: pass
    return {"lines": lines[:520], "truncated": len(lines) > 520 or any("event=QA_INPUT_TRACE_LIMIT_REACHED" in ln or "event=QA_INPUT_TRACE_OVERFLOW" in ln for ln in lines)}
def coc_command_rows(ctx, since): return [{"line": ln, "at": p.timestamp() if (p := _coc_datetime(ln)) is not None else None} for ln in _coc_log_lines(ctx, since) if "event=COC_SUBMITTED" in ln and "command[coc riverwood]" in ln.casefold()]
def _papyrus_marker(ctx, since):
    path = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"
    return _try_or(lambda: (info.st_size, info.st_mtime_ns) if (info := path.stat()).st_mtime >= since else None)
_MENU_STALL_BG = {"grid_size": [16, 9], "grid": list(base64.b64decode("iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxhEDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgxCAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC"))}
_MENU_STALL_NEWS_OVERLAY = {"grid_size": [16, 9], "grid": list(base64.b64decode("b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhYETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIcAQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA"))}
def _grid_pair_stats(frame, ref):
    if not _save_check_world_frame(frame): return None, None
    try: return grid_shape_correlation(ref, frame["image"]), grid_luminance_difference(ref, frame["image"])
    except (KeyError, TypeError, ValueError, AttributeError): return None, None
def menu_stall_news_overlay_proof(frame):
    corr, delta = _grid_pair_stats(frame, _MENU_STALL_NEWS_OVERLAY)
    return {"matched": bool(corr is not None and corr >= 0.98 and delta <= 3.0), "correlation": corr, "grid_delta": delta, "min_correlation": 0.98, "max_grid_delta": 3.0, "source": "pinned_20261116_menu_news_300"}
def menu_stall_visual_proof(frame):
    corr, delta = _grid_pair_stats(frame, _MENU_STALL_BG)
    out = {"state": "UNKNOWN", "correlation": corr, "grid_delta": delta, "unobscured": False, "overlay_blocking": False, "source": "pinned_20261116_menu_background"}
    if corr is not None and corr >= 0.94: out.update(state="MAIN_MENU", unobscured=delta <= 0.9, overlay_blocking=delta > 0.9)
    return out
def classify_menu_stall(ctx, since, menu_papyrus, window, frame=None):
    if window.get("hung") is True: return "MENU_HUNG"
    if window.get("window_found") is not True or window.get("hung") is not False: return "UNKNOWN"
    if menu_stall_visual_proof(frame)["state"] == "MAIN_MENU": return "MAIN_MENU"
    papyrus = _papyrus_marker(ctx, since)
    return "LOADING_SCREEN" if (coc_command_rows(ctx, since) or (papyrus is not None and papyrus != menu_papyrus)) else "UNKNOWN"
_COC_FAILURE = re.compile(r"QA_MENU_NOT_READY|QA_CONSOLE_NOT_READY|QA_PLUGIN_INIT_FAILED")
def coc_command_failure(ctx, since): return next((ln.strip() for ln in _coc_log_lines(ctx, since) if _COC_FAILURE.search(ln)), None)
def encode_png(width, height, rgb):
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b"")
def _skyrim_hwnd(pid): return _stability()._skyrim_hwnd(pid)
def _foreground_hwnd(): return _stability()._foreground_hwnd()
def owned_skyrim_window_hung(pid):
    result = {"source": "IsHungAppWindow", "window_found": False, "hung": None}
    if os.name != "nt": return dict(result, error="WINDOWS_ONLY")
    try: return dict(result, error="SKYRIM_HWND_NOT_FOUND") if not (hwnd := _skyrim_hwnd(pid)) else {"source": "IsHungAppWindow", "window_found": True, "hung": bool(wapi("user32", "IsHungAppWindow", wintypes.BOOL, wintypes.HWND)(hwnd))}
    except (AttributeError, OSError, ValueError, TypeError) as exc: return dict(result, error=type(exc).__name__)
def _thread_dpi_aware(): _try_or(lambda: wapi("user32", "SetThreadDpiAwarenessContext", ctypes.c_void_p, ctypes.c_void_p)(ctypes.c_void_p(-4)), None, (AttributeError, OSError))
def _print_window(hwnd):
    class Header(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD), ("image_bytes", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG), ("used", wintypes.DWORD), ("important", wintypes.DWORD)]
    class Info(ctypes.Structure): _fields_ = [("header", Header), ("colors", wintypes.DWORD * 3)]
    u, gdi, rect = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True), wintypes.RECT()
    _must(bool(wapi(u, "GetWindowRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))(hwnd, ctypes.byref(rect))), "window rectangle unavailable", OSError)
    width, height = rect.right - rect.left, rect.bottom - rect.top
    size = width * height * 4
    _must(width > 0 and height > 0 and size <= 256 * 1024 * 1024, "invalid or oversized window dimensions", OSError)
    info = Info(header=Header(size=ctypes.sizeof(Header), width=width, height=-height, planes=1, bits=32, compression=0, image_bytes=size))
    dc, select_obj = wapi(gdi, "CreateCompatibleDC", wintypes.HDC, wintypes.HDC)(None), wapi(gdi, "SelectObject", wintypes.HANDLE, wintypes.HDC, wintypes.HANDLE)
    bitmap = old = None
    try:
        bits = ctypes.c_void_p()
        bitmap = wapi(gdi, "CreateDIBSection", wintypes.HBITMAP, wintypes.HDC, ctypes.POINTER(Info), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD)(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        _must(bool(dc and bitmap and bits.value), "no memory DIB", OSError)
        old = select_obj(dc, bitmap)
        ctypes.memset(bits, 0, size)
        _must(bool(wapi(u, "PrintWindow", wintypes.BOOL, wintypes.HWND, wintypes.HDC, wintypes.UINT)(hwnd, dc, 2)), "PrintWindow failed", OSError)
        bgrx = ctypes.string_at(bits, size)
    finally:
        if old: select_obj(dc, old)
        if bitmap: wapi(gdi, "DeleteObject", wintypes.BOOL, wintypes.HANDLE)(bitmap)
        if dc: wapi(gdi, "DeleteDC", wintypes.BOOL, wintypes.HDC)(dc)
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
    return width, height, bytes(rgb)
def _decimate(width, height, rgb, max_width):
    """Box average. The step * step tables of a block sum to its mean (exact when flat), so the big-integer adds never carry."""
    step = -(-width // max_width)
    out_w, out_h, row_len, n, sums = -(-width // step), -(-height // step), width * 3, step * step, [0, 0, 0]
    for k in range(n):
        dy, dx, table = k // step, k % step * 3, bytes((v + k) // n for v in range(256))
        if not dx: rows = b"".join((row := rgb[(o := min(height - 1, y + dy) * row_len):o + row_len]) + row[-3:] * (out_w * step - width) for y in range(0, height, step))
        for c in range(3): sums[c] += int.from_bytes(rows[dx + c::step * 3].translate(table), "little")
    out = bytearray(out_w * out_h * 3)
    for c in range(3): out[c::3] = sums[c].to_bytes(out_w * out_h, "little")
    return out_w, out_h, bytes(out)
_rgb_luma = lambda rgb, p: (77 * rgb[p] + 150 * rgb[p + 1] + 29 * rgb[p + 2] + 128) // 256
def frame_metrics(width, height, rgb):
    _must(type(width) is int and type(height) is int and width >= 1 and height >= 1 and len(rgb) == width * height * 3, "invalid RGB frame for calibration", ValueError)
    cells, samples = [], []
    for gy in range(9):
        for gx in range(16):
            vals = [_rgb_luma(rgb, (min(height - 1, ((gy * 4 + sy) * 2 + 1) * height // 72) * width + min(width - 1, ((gx * 4 + sx) * 2 + 1) * width // 128)) * 3) for sy in range(4) for sx in range(4)]
            cells.append(round(sum(vals) / 16, 2))
            samples.extend(vals)
    step = 3 * max(1, width * height // 20000)
    purple = sum(r > 110 and b > 110 and g * 2 < min(r, b) for r, g, b in zip(rgb[0::step], rgb[1::step], rgb[2::step]))  # the colour of a missing texture
    return {"purple_share": round(purple / len(rgb[0::step]), 4), "mean_luma": round(statistics.mean(samples), 2), "spread_luma": round(statistics.pstdev(samples), 2), "grid_size": [16, 9], "grid": cells, "sample_count": len(samples), "qa_menu_regions": qa_menu_regions(width, height, rgb),
        "visual_fidelity": visual_fidelity_metrics(width, height, rgb)}
def visual_fidelity_metrics(width, height, rgb):  # strided <=32x24 grid (<1 ms at 4K)
    step, ds, sky, crush, lums, edges, halos = 3 * -(-width // 32), (0, 3, 6) if width >= 3 else (0, 0, 0), [], [], [], 0, 0
    for y in range(0, height, -(-height // 24)):
        o, end = y * width * 3, (y * width + max(1, width - 2)) * 3  # each sample x keeps x + 2 inside the row
        px = lambda d: zip(rgb[o + d:end + d:step], rgb[o + d + 1:end + d + 1:step], rgb[o + d + 2:end + d + 2:step])
        (sky if y < height // 4 else crush).extend(min(t) >= 250 if y < height // 4 else max(t) <= 2 for t in px(0))
        l0, l1, l2 = ([0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px(d)] for d in ds)
        lums += l0
        for a, b, c in zip(l0, l1, l2):
            if abs(c - a) >= 24: edges, halos = edges + 1, halos + (b > max(a, c) + 18 or b < min(a, c) - 18)  # ringing over- or undershoot
    q = lambda f, s=sorted(lums): s[min(len(s) - 1, int(f * len(s)))]
    m = {"sky_clip_fraction": round(sum(sky) / len(sky), 4) if sky else 0.0, "black_crush_fraction": round(sum(crush) / len(crush), 4) if crush else 0.0, "dynamic_range_p95_p05": round(q(0.95) - q(0.05), 2), "halo_overshoot_ratio": round(halos / edges, 4) if edges else 0.0}
    m["warnings"] = [w for w, on in (("SKY_WHITE_CLIPPED", m["sky_clip_fraction"] >= 0.45), ("SEVERE_HALO_RINGING", m["halo_overshoot_ratio"] >= 0.35), ("FLAT_DYNAMIC_RANGE", m["dynamic_range_p95_p05"] < 18.0)) if on]
    return m
def qa_menu_regions(width, height, rgb):
    def patch(rect, cols, rows):
        x0, y0, x1, y1 = rect
        return [round(statistics.mean(_rgb_luma(rgb, (min(height - 1, int((y0 + (y + dy) / rows * (y1 - y0)) * height)) * width + min(width - 1, int((x0 + (x + dx) / cols * (x1 - x0)) * width))) * 3) for dy in (0.25, 0.75) for dx in (0.25, 0.75)), 2) for y in range(rows) for x in range(cols)]
    modal, surround = patch((0.345, 0.345, 0.655, 0.655), 24, 16), patch((0.31, 0.30, 0.69, 0.34), 24, 2)
    return {"modal": modal, "notification": patch((0, 0.015, 0.22, 0.065), 40, 6), "modal_dark_fraction": sum(v <= 20 for v in modal) / len(modal), "modal_light_fraction": sum(v >= 50 for v in modal) / len(modal), "modal_contrast": statistics.mean(surround) - statistics.mean(modal)}
def _paired_grids(first, second):
    a, b = first.get("grid"), second.get("grid")
    _must(isinstance(a, list) and isinstance(b, list) and len(a) == 144 and len(b) == 144 and all(_fnum(v) for v in a + b) and first.get("grid_size") == [16, 9] and second.get("grid_size") == [16, 9], "missing or incompatible screenshot luminance grids", ValueError)
    return a, b
def grid_luminance_difference(first, second):
    a, b = _paired_grids(first, second)
    return round(sum(abs(x - y) for x, y in zip(a, b)) / 144, 3)
def grid_shape_correlation(first, second):
    r = _pearson(*_paired_grids(first, second))
    _must(r is not None, "uniform grid cannot prove shape change", ValueError)
    return round(max(-1.0, min(1.0, r)), 6)
WORLD_MIN_LUMA, WORLD_MIN_SPREAD = 15.0, 12.0
WORLD_BLACK_FLOOR_LUMA, WORLD_BLACK_FLOOR_SPREAD, CONSOLE_FALLBACK_MIN_LUMA = 3.0, 3.0, 8.0
WORLD_MIN_GRID_CHANGE, WORLD_MIN_RELATIVE_GRID_CHANGE, WORLD_MAX_WALK_SHAPE_CORR = 12.0, 0.40, 0.6
WORLD_MIN_IDLE_FRAME_CHANGE, WORLD_MIN_IDLE_CPU_PER_WALL = 0.0, 0.5
def evaluate_world_calibration(world, *, archival_replay=False):
    ev = world.get("evidence") or {}
    timeline, activity, coc = ev.get("timeline") or [], ev.get("papyrus_activity") or {}, ev.get("coc_on_load") or {}
    checks = {}
    check = lambda name, good, actual, req: checks.__setitem__(name, {"passed": bool(good), "actual": actual, "required": req})
    num = lambda val: float(val) if type(val) in (int, float) and val == val else None
    moment = lambda name: entries[0] if len(entries := [num(e.get("t")) for e in timeline if isinstance(e, dict) and e.get("event") == name]) == 1 else None
    launched = _try_or(lambda: dt.datetime.fromisoformat(ev["launched_at"]).timestamp(), None, (KeyError, TypeError, ValueError, OverflowError))
    data_t, signal_t, start_t, end_t = moment("data_loaded"), moment("world_signal"), moment("walk_start"), moment("walk_end")
    idle_t0, idle_t, command = moment("idle_start") if moment("idle_start") is not None else end_t, moment("idle_end"), num(coc.get("command_at"))
    if command is None:
        for line in reversed(coc.get("log_tail") or []):
            if isinstance(line, str) and "event=COC_SUBMITTED" in line and "command[coc riverwood]" in line.casefold():
                if (parsed := _coc_datetime(line)) is not None: command = _try_or(parsed.timestamp, None, OverflowError)
                break
    from_activity, resend = num(activity.get("coc_at")), ev.get("coc_resend") or {}
    manual, manual_t, settled_t = resend.get("result") or {}, num(resend.get("t")), moment("menu_settled")
    auth_resend = (manual.get("status") == "SENT" and manual.get("command") == "coc riverwood" and manual.get("keys") == len("coc riverwood") + 2 and resend.get("reason") == "STILL_AT_MENU after 120 s" and manual_t is not None and settled_t is not None
        and manual_t - settled_t >= MENU_COC_RESEND_AT - CHECK_EVERY and any(isinstance(r, dict) and r.get("screen_state") == "MAIN_MENU" and (r.get("window") or {}).get("window_found") is True
                and (r.get("window") or {}).get("hung") is False and num(r.get("t")) is not None and abs(num(r["t"]) - manual_t) <= 4 for r in (ev.get("menu_stall_samples") or [])))
    man_cmd = num(resend.get("command_at")) if auth_resend else None
    source = "foreground_guarded_console" if man_cmd is not None else COC_LOG
    if man_cmd is not None: command = man_cmd
    source_time_ok = from_activity is not None and (source == "foreground_guarded_console" or (command is not None and abs(command - from_activity) <= 1.5))
    fresh = (ev.get("data_loaded") is True and coc.get("loaded") is True and launched is not None and command is not None and source_time_ok and launched <= command and signal_t is not None and 0 <= command - launched <= signal_t + 1.5)
    check("coc_current_launch", fresh, {"command_epoch": command, "activity_epoch": from_activity, "launch_epoch": launched, "command_source": source, "resend_authenticated": auth_resend}, "fresh CocOnLoad.log command agrees with Papyrus coc_at; on guarded resend the timestamp is the Enter press, and a >=25-line Papyrus burst after the press with a >=20s follow-up is required below")
    resend_sent, idle_log = manual.get("status") == "SENT", resend.get("coc_log_at_idle_end") or {}
    rows, idle_at = idle_log.get("commands"), (launched + idle_t if launched is not None and idle_t is not None else None)
    late_line = unparseable = None
    if isinstance(rows, list):
        for r in rows:
            at, ln = (num(r.get("at")), r.get("line")) if isinstance(r, dict) else (None, None)
            if at is None or not isinstance(ln, str):
                unparseable = ln if isinstance(ln, str) else repr(r)
                break
            if man_cmd is not None and idle_at is not None and man_cmd + 1.5 < at <= idle_at:
                late_line = ln
                break
    if resend_sent:
        check("no_second_coc", idle_log.get("checked") is True and isinstance(rows, list) and man_cmd is not None and idle_at is not None and late_line is None and unparseable is None, {"idle_log_checked": idle_log.get("checked") is True, "late_command_line": late_line, "unparseable_command_line": unparseable, "command_epoch": man_cmd, "idle_epoch": idle_at}, "after SENT resend, an idle_end CocOnLoad.log re-read must show no second coc riverwood command stamped > press+1.5s and <= idle_end")
    check("coc_after_data_loaded", fresh and data_t is not None and command >= launched + data_t - 1.5, {"command_t": None if launched is None or command is None else round(command - launched, 2), "data_loaded_t": data_t}, "command at or after this launch's data_loaded (-1.5s timestamp precision)")
    chronology = all(t is not None for t in (data_t, signal_t, start_t, end_t, idle_t)) and 0 <= data_t < signal_t < start_t < end_t <= idle_t0 < idle_t
    check("timeline_order", chronology, {"data_loaded": data_t, "world_signal": signal_t, "walk_start": start_t, "walk_end": end_t, "idle_end": idle_t}, "data_loaded < signal < walk_start < walk_end < idle_end")
    burst_at, followup, lines, pid = num(activity.get("burst_at")), num(activity.get("followup_at")), activity.get("burst_lines"), (world.get("startup") or {}).get("pid")
    same_second = source == COC_LOG and burst_at == command and qa_native_world_observed(activity.get("native_state"), pid)
    followup_source, native_started, prof_size = activity.get("followup_source", "papyrus"), num(activity.get("native_followup_started_at")), ev.get("profile_size")
    smoke_native_ok = (followup_source == "native_state" and type(prof_size) is int and prof_size == SMOKE and source == COC_LOG and not resend_sent and burst_at is not None and command is not None and burst_at >= command and _single_executed_coc(activity.get("native_coc_commands_at_idle")) == command and followup is not None and native_started is not None and native_started - burst_at >= 20 and 0 <= followup - native_started <= 3 and qa_native_world_observed(activity.get("native_followup_state"), pid))
    native_followup_ok = (followup_source == "papyrus" and {"native_followup_state", "native_followup_started_at", "native_coc_commands_at_idle"}.isdisjoint(activity)) or smoke_native_ok
    papyrus_ok = (activity.get("signal") == "papyrus_activity" and fresh and native_followup_ok and type(lines) is int and lines >= 25 and burst_at is not None and followup is not None and (burst_at > command or same_second or smoke_native_ok) and followup - burst_at >= 20 and launched is not None and signal_t is not None and followup <= launched + signal_t + 1.5)
    check("papyrus_burst_followup", papyrus_ok, {"burst_lines": lines, "burst_at": burst_at, "followup_at": followup, "same_second_native_observation": same_second, "followup_source": followup_source, "delay_s": None if burst_at is None or followup is None else round(followup - burst_at, 2)}, ">=25 lines after COC, or within its second with native in-world proof; a script line or guarded smoke native-world observation >=20s later by world_signal")
    walk = world.get("walk") or {}
    check("walk_completed", walk.get("status") == "DONE" and walk.get("refused") is False and type(walk.get("actions")) is int and walk["actions"] > 0 and start_t is not None and end_t is not None and end_t - start_t >= 5, {"status": walk.get("status"), "refused": walk.get("refused"), "actions": walk.get("actions")}, "DONE, refused=false, actions>0, duration>=5s")
    events = sorted((t, e["skyrim"]) for e in (ev.get("foreground") or []) if isinstance(e, dict) and type(e.get("skyrim")) is bool and (t := num(e.get("t"))) is not None)
    before, lost = ([val for t, val in events if start_t is not None and t <= start_t]), ([t for t, val in events if start_t is not None and end_t is not None and start_t <= t <= end_t and val is False])
    pauses, raw_pauses = [], walk.get("interruptions")
    pauses_ok = raw_pauses is None or (isinstance(raw_pauses, list) and len(raw_pauses) <= WALK_MAX_INTERRUPTIONS)
    for r in raw_pauses if isinstance(raw_pauses, list) else []:
        lt, bt = (num(r.get("lost_t")), num(r.get("back_t"))) if isinstance(r, dict) else (None, None)
        if lt is None or bt is None or bt < lt or bt - lt > WALK_FOREGROUND_RETURN_S + 2.0 or r.get("action") not in ("recaptured", "natural"): pauses_ok = False
        else: pauses.append((lt, bt))
    unexcused, final_on = [t for t in lost if not any(a - 1.5 <= t <= b + 1.5 for a, b in pauses)], [val for t, val in events if end_t is not None and t <= end_t]
    check("foreground_entire_walk", bool(before) and before[-1] is True and not unexcused and pauses_ok and (not lost or (final_on and final_on[-1] is True)) and chronology,
          {"at_start": before[-1] if before else None, "lost_t": lost, "excused_pauses": [[a, b] for a, b in pauses], "unexcused_lost_t": unexcused, "pauses_valid": pauses_ok},
          f"Skyrim foreground at walk_start; every false transition through walk_end lies in a recorded pause of <= {WALK_FOREGROUND_RETURN_S:g}s that ended with Skyrim in front (at most {WALK_MAX_INTERRUPTIONS})")
    images = {r.get("label"): r.get("image") for r in (world.get("screenshots") or []) if isinstance(r, dict) and "path" in r and isinstance(r.get("image"), dict)}
    def visible(label):
        fr = images.get(label) or {}
        mean, spread = num(fr.get("mean_luma")), num(fr.get("spread_luma"))
        min_m, min_s = (WORLD_MIN_LUMA, WORLD_MIN_SPREAD) if label == "arrival" else (WORLD_BLACK_FLOOR_LUMA, WORLD_BLACK_FLOOR_SPREAD)
        gv = bool(_try_or(lambda: _paired_grids(fr, fr), None, (ValueError, TypeError, AttributeError)))
        ok = mean is not None and spread is not None and min_m <= mean <= 255 and min_s <= spread <= 128 and gv
        check(label.replace("-", "_") + "_visible", ok, {"mean_luma": mean, "spread_luma": spread, "grid_valid": gv}, f"mean>={min_m} and spread>={min_s} (0-255)")
        return ok
    arrival_ok, after_ok, final_ok = visible("arrival"), visible("after-walk"), visible("final")
    change, corr = (_try_or(lambda: (grid_luminance_difference(images["arrival"], images["after-walk"]), grid_shape_correlation(images["arrival"], images["after-walk"])), (None, None), (TypeError, ValueError)) if arrival_ok and after_ok else (None, None))
    mean_luma = rel_delta = None
    shape_ok, abs_ok = corr is not None and corr <= WORLD_MAX_WALK_SHAPE_CORR, change is not None and change >= WORLD_MIN_GRID_CHANGE
    if change is not None and arrival_ok and after_ok:
        mean_luma = (num(images["arrival"]["mean_luma"]) + num(images["after-walk"]["mean_luma"])) / 2
        rel_delta = change / max(mean_luma, 1.0)
    rel_ok = rel_delta is not None and rel_delta >= WORLD_MIN_RELATIVE_GRID_CHANGE and arrival_ok and after_ok and shape_ok
    check("walk_grid_changed", abs_ok or rel_ok, {"mean_absolute_grid_delta": change, "relative_delta": None if rel_delta is None else round(rel_delta, 4), "mean_luma": None if mean_luma is None else round(mean_luma, 3), "rule": "absolute" if abs_ok else ("relative" if rel_ok else None)}, f"absolute 16x9 grid delta>={WORLD_MIN_GRID_CHANGE}, or visible arrival and after-walk with relative delta>={WORLD_MIN_RELATIVE_GRID_CHANGE} and shape correlation<={WORLD_MAX_WALK_SHAPE_CORR}")
    check("walk_shape_changed", shape_ok, {"normalized_grid_correlation": corr}, f"normalized 16x9 grid correlation<={WORLD_MAX_WALK_SHAPE_CORR}")
    idle_change = _try_or(lambda: grid_luminance_difference(images["after-walk"], images["final"]), None, (TypeError, ValueError)) if after_ok and final_ok else None
    check("idle_frame_changed", idle_change is not None and idle_change > WORLD_MIN_IDLE_FRAME_CHANGE, {"mean_absolute_grid_delta": idle_change, "after_walk": {k: images["after-walk"].get(k) for k in ("mean_luma", "spread_luma")} if after_ok else None, "final": {k: images["final"].get(k) for k in ("mean_luma", "spread_luma")} if final_ok else None}, "final frame grid must differ from after-walk (>0 raw delta)")
    idles = sorted((t, c) for s in ((ev.get("calibration") or {}).get("samples") or []) if isinstance(s, dict) and (t := num(s.get("t"))) is not None and (c := num(s.get("cpu_s"))) is not None and idle_t0 is not None and idle_t is not None and idle_t0 <= t <= idle_t + 1.5)
    idle_wall = round(idle_t - idle_t0, 3) if idle_t is not None and idle_t0 is not None and idle_t > idle_t0 else None
    cpu_delta = round(idles[-1][1] - idles[0][1], 3) if len(idles) >= 2 else None
    cpu_rate = round(cpu_delta / idle_wall, 4) if cpu_delta is not None and idle_wall else None
    bounded = (len(idles) >= 2 and idle_wall is not None and idles[0][0] - idle_t0 <= min(20, idle_wall) and abs(idles[-1][0] - idle_t) <= 3 and all(b[0] > a[0] and b[1] >= a[1] for a, b in zip(idles, idles[1:])))
    check("idle_cpu_advanced", bounded and cpu_rate is not None and cpu_rate >= WORLD_MIN_IDLE_CPU_PER_WALL, {"cpu_delta_s": cpu_delta, "wall_s": idle_wall, "cpu_per_wall_s": cpu_rate, "first_sample_t": idles[0][0] if idles else None, "last_sample_t": idles[-1][0] if idles else None, "samples": len(idles)}, f">={WORLD_MIN_IDLE_CPU_PER_WALL} core seconds per wall second across idle, first sample <=20s after idle_start (legacy walk_end), last <=3s from idle_end")
    win = (ev.get("calibration") or {}).get("window") or {}
    measured, hist_missing = win.get("source") == "IsHungAppWindow" and win.get("window_found") is True and win.get("hung") is False, archival_replay and not win
    check("idle_window_responsive", measured or hist_missing, {"hung": win.get("hung"), "window_found": win.get("window_found"), "source": win.get("source"), "historical_replay_exception": hist_missing}, "owned Skyrim window IsHungAppWindow=false at idle_end; explicit archived-run replay exception only")
    check("process_alive_at_idle_end", world.get("process_alive") is True and idle_t is not None, {"process_alive": world.get("process_alive"), "idle_end": idle_t}, "same launched process alive at idle_end")
    no_crash = world.get("crashed") is False and not world.get("crash") and not world.get("dialog") and not world.get("dlls")
    check("no_new_crash_or_dialog", no_crash, {"crashed": world.get("crashed"), "crash": bool(world.get("crash")), "dialog": bool(world.get("dialog")), "dlls": bool(world.get("dlls"))}, "no new crash log and no DLL dialog")
    return {"status": "PASS", "reason": "WORLD_PASS", "checks": checks} if not (failed := [name for name, item in checks.items() if not item["passed"]]) else {"status": "PASS_UNATTENDED" if all(n in ("walk_completed", "foreground_entire_walk") for n in failed) else "UNVERIFIED", "reason": "WORLD_CHECK_" + failed[0].upper(), "checks": checks}
def capture_window(pid, path, *, timeout=10, max_width=None, max_bytes=None, advisor_path=None):
    if os.name != "nt": return {"error": "screenshot requires Windows"}
    box, lock, abandoned = {}, threading.Lock(), []
    def work():
        png = apng = None
        try:
            _thread_dpi_aware()
            if not (hwnd := _skyrim_hwnd(pid)): outcome = {"error": "no visible Skyrim window"}
            else:
                width, height, rgb = _print_window(hwnd)
                if all(rgb[c::3].count(rgb[c]) == width * height for c in range(3)): outcome = {"error": "SCREENSHOT_BLANK"}
                else:
                    try:
                        w0, h0, rgb0 = width, height, rgb
                        if (step := -(-w0 // max_width) if max_width and w0 > max_width else 1) > 1: width, height, rgb = _decimate(w0, h0, rgb0, max_width)
                        image, png = frame_metrics(width, height, rgb), encode_png(width, height, rgb)
                        while max_bytes and len(png) > max_bytes and w0 > 240 and -(-w0 // (step + 1)) >= 240:
                            step += 1
                            width, height, rgb = _decimate(w0, h0, rgb0, -(-w0 // step))
                            image, png = frame_metrics(width, height, rgb), encode_png(width, height, rgb)
                        if advisor_path is not None and w0 > ADVISOR_MAX_WIDTH: apng = encode_png(*_decimate(w0, h0, rgb0, ADVISOR_MAX_WIDTH))
                    except Exception as exc: outcome = {"error": f"SCREENSHOT_PREPARE_FAILED: {type(exc).__name__}: {exc}"}
                    else: outcome = {"error": "SCREENSHOT_TOO_LARGE", "bytes": len(png)} if max_bytes and len(png) > max_bytes else {"path": str(path), "size": [width, height], "image": image, **({"advisor_path": str(advisor_path)} if apng else {})}
        except Exception as exc: outcome, png = {"error": f"capture failed: {exc}"}, None
        with lock:
            if not abandoned:
                if "path" in outcome:
                    Path(path).parent.mkdir(parents=True, exist_ok=True)
                    Path(path).write_bytes(png)
                    if apng: Path(advisor_path).write_bytes(apng)
                box.update(outcome)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout)
    with lock:
        if not box:
            abandoned.append(True)
            return {"error": "capture timed out"}
        return dict(box)
def menu_stall_sample(ctx, st, pid, since, menu_papyrus, run_dir, elapsed, previous_cpu=None):
    window, cpu, tail = owned_skyrim_window_hung(pid), st._process_cpu_seconds(pid), coc_log_tail(ctx, since, lines=1)
    picture = capture_window(pid, run_dir / f"menu-stall-{int(elapsed):03d}.png", timeout=3, max_width=640, max_bytes=1_000_000)
    return {"since_menu_s": round(elapsed, 1), "window": window, "cpu_s": cpu, "cpu_delta_s": round(cpu - previous_cpu, 3) if cpu is not None and previous_cpu is not None else None, "coc_last_line": tail[-1] if tail else None, "papyrus_changed": _papyrus_marker(ctx, since) not in (None, menu_papyrus), "screen_state": classify_menu_stall(ctx, since, menu_papyrus, window, frame=picture), "menu_visual": menu_stall_visual_proof(picture), "screenshot": picture}
ADVISOR_MAX_CALLS, ADVISOR_EVERY, ADVISOR_JOIN = 40, 15, 10
ADVISOR_ACT_P, ADVISOR_MAX_ACTIONS, ADVISOR_ACT_MAX_AGE = 0.80, 3, 10
ADVISOR_ENTER_STAGES = ("world_settle", "walk", "idle")
ADVISOR_MAX_WIDTH, ADVISOR_MAX_BYTES, ADVISOR_FLAG_P, ADVISOR_TIMEOUT_S = 448, 16 * 1024 * 1024, 0.6, 115.0
ADVISOR_FLAG_SCREENS, ADVISOR_IN_WORLD = ("message_box", "black_or_frozen", "other_window"), ("world_signal", "walk_start", "walk_end", "idle_end")
ENTER_ACTION = "press_enter_to_dismiss_message"
ADVISOR_QUESTIONS = read_json(Path(__file__).resolve().parents[1] / "config" / "advisor-questions.json")
CHARACTER_QUESTIONS = {  # asked on in-world frames only, beside ADVISOR_QUESTIONS
    "neck_seam_or_grey_face": {"type": "noul", "instructions": "Does a character show a sharp grey or dark discolored head or neck seam mismatched against the body skin?"},
    "floating_or_exploded_hair": {"type": "noul", "instructions": "Is a character's hair floating detached above the scalp or splayed horizontally outward like stiff wings?"}}
CHARACTER_FLAGS, CHARACTER_FLAG_P = {"neck_seam_or_grey_face": "CHARACTER_NECK_SEAM_OR_GREY_FACE", "floating_or_exploded_hair": "HAIR_FLOATING_EXPLODED"}, 0.65
HEALTH_DEFECTS = {"visual_artifact": "RENDER_ARTIFACT", "english_or_rawkey": "ENGLISH_LEAK", "ui_overlap_or_broken": "HUD_OVERLAP", "tofu_glyph": "TOFU_GLYPH", "unknown_spam": "NOTIFICATION_SPAM"}
DEFECT_REPAIR = {**dict.fromkeys(CHARACTER_FLAGS.values(), "faceforward"), "RENDER_ARTIFACT": "texture_qa", "ENGLISH_LEAK": "cht", "HUD_OVERLAP": "hud_layout", "TOFU_GLYPH": "fonts", "NOTIFICATION_SPAM": "mod_settings"}
HEALTH_PAIRS = {"after-walk": "final", "action-activate": "action-activate-2", "visit-dungeon": "visit-dungeon-2"}  # two frames of one scene
def mark_transient(health):  # a defect the second frame of the same scene does not show is a glitch: reported, never a PASS
    for first, second in HEALTH_PAIRS.items():
        if (health.get(first) or {}).get("status") == "FAIL" and (health.get(second) or {}).get("status") == "PASS":
            health[first] = dict(health[first], status="TRANSIENT", raw_status="FAIL")
            print(f"[world] TRANSIENT visual defect in {first}: {health[first].get('choice')} (absent in {second})")
def second_look(health, judge, profile_dir):  # a doubted error notice: once more in the next frame
    for i, key, row in [(i, *pair) for i, pair in enumerate(health.items()) if pair[1].get("status") == "UNVERIFIED" and pair[1].get("choice") == "error_notification"]:
        again = (path := Path(row["screenshot"])).with_name(path.stem + "-recheck.png")
        later = [str(again)] * again.is_file() + [v["screenshot"] for v in list(health.values())[i + 1:] if v.get("screenshot")]
        if later: health[key + "-next"] = __import__("modops_uiqa").mod_health_verdict({"path": later[0]}, context="play_text", judge=judge, profile_dir=profile_dir)
def screen_notices(health):
    """(seen, doubted) error notices: a clear verdict, or two frames in doubt with about the same words."""
    rows = [(key, v["status"], t) for key, v in health.items() if v.get("choice") == "error_notification" for t in v.get("english_text") or ()]
    seen = [t for key, status, t in rows if status == "FAIL" or any(k != key and __import__("difflib").SequenceMatcher(None, t, u).ratio() >= 0.6 for k, _, u in rows)]
    return list(dict.fromkeys(seen)), list(dict.fromkeys(t for _, _, t in rows if t not in seen))
def judge_face_frames(paths, judge, profile_dir):
    seen, spy = [], lambda path, *a, **kw: seen.append((str(path), v := judge(path, *a, **kw))) or v
    out = __import__("modops_combat_qa").judge_face(paths, spy, profile_dir)
    return {**out, "dark_frames": [p for p, v in seen if isinstance(v, dict) and v.get("status") == "FAIL" and (v.get("answer") or {}).get("choice") == "dark"]}
def visual_blocking_defects(res, *, gate_language=True):  # one capture can be a misread: two confirm
    hits, rows = {}, [("CHARACTER_NECK_SEAM_OR_GREY_FACE", p) for k, v in (res.get("combat_vision") or {}).items() if k.startswith("face-") and v.get("status") == "FAIL" for p in v.get("dark_frames") or ()]
    rows += [(HEALTH_DEFECTS.get(v.get("choice")), k) for k, v in res.get("mod_health", {}).items() if v.get("status") == "FAIL"]
    rows += [(code, c.get("screenshot")) for c in (res.get("advisor") or {}).get("calls") or () for q, code in CHARACTER_FLAGS.items() if ((c.get("answers") or {}).get(q) or 0) >= ADVISOR_ACT_P]
    for code, shot in rows: hits.setdefault(code, set()).add(str(shot))
    return [{"code": c, "repair": r, "captures": sorted(hits[c])} for c, r in DEFECT_REPAIR.items() if len(hits.get(c, ())) >= 2 and (gate_language or r != "cht")]
def advisor_default(ctx):
    import modops
    if (block := modops.load_json(ctx.catalogue).get("world_qa")) is None: return False
    _must(isinstance(block, dict) and isinstance(block.get("advisor", False), bool), "catalogue world_qa must be an object with a boolean advisor", modops.ModopsError)
    return block.get("advisor", False)
def advisor_wanted(ctx, args, *, nodes_fn=None):
    if getattr(args, "no_world_review", False): return False
    if getattr(args, "world_review", False) or advisor_default(ctx): return True
    return os.environ.get("MODOPS_NO_MODEL_CONFIG") != "1" and any(n.get("supports_vision") and n.get("ready") for n in _try_or(nodes_fn or __import__("modops_systemone").discover_systemone_nodes, ()))
def studio_root():
    import modops
    configured = os.environ.get("MODOPS_STUDIO_ROOT") or modops.read_local_settings().get("studio_root")
    return Path(configured) if isinstance(configured, str) and configured.strip() else None
def _studio_client():
    if (root := studio_root()) is not None:
        if str(root) not in sys.path: sys.path.insert(0, str(root))
        with contextlib.suppress(Exception):
            if (c := __import__("studio.systemone", fromlist=["SystemOneClient"]).SystemOneClient()).state() == "ready": return c
    return __import__("modops_systemone").systemone_client(require_vision=True, auto_start=True)
def _parse_answers(answers):
    summary = {}
    for key in ("screen", "action"):
        choice, probs = answers[key]["choice"], answers[key]["probabilities"]
        _must(choice in probs, f"{key}: chosen key absent", ValueError)
        summary[key] = {"choice": choice, "probabilities": {k: round(float(v), 4) for k, v in probs.items()}}
    for key in ("render_defect", "error_text"): summary[key] = round(float(answers[key]["noul"]), 4)
    summary.update({k: round(float(answers[k]["noul"]), 4) for k in CHARACTER_QUESTIONS if k in answers})
    sc, ac = answers["screen"], answers["action"]
    wants = ac["choice"] == ENTER_ACTION and ac["probabilities"][ENTER_ACTION] >= ADVISOR_ACT_P and sc["choice"] == "message_box" and sc["probabilities"]["message_box"] >= ADVISOR_ACT_P
    return summary, wants
class LiveAdvisor:
    def __init__(self, client=None, *, clock=time.perf_counter):
        self._client, self._clock, self._cv = client, clock, threading.Condition()
        self._thread = self._slot = self._down_record = self._pending = self._inflight = None
        self._stop = self._down = self._sealed = False
        self._issued = self._dropped = self._actions = 0
        self._records, self._frame_failures = [], {}
        self._open = lambda: not (self._stop or self._down or self._sealed)
    def start(self):
        self._thread = threading.Thread(target=self._work, name="LiveAdvisor", daemon=True)
        self._thread.start()
    @property
    def running(self):
        with self._cv: return self._thread is not None and self._open()
    def accepting(self):
        with self._cv: return self._open() and self._issued < ADVISOR_MAX_CALLS
    def wants_frame(self):
        with self._cv: return self._slot is None and self._open() and self._issued < ADVISOR_MAX_CALLS
    @property
    def completed(self):
        with self._cv: return len(self._records)
    @property
    def in_flight(self):
        with self._cv: return self._inflight is not None
    def frame_failed(self, reason):
        with self._cv: self._frame_failures[reason] = self._frame_failures.get(reason, 0) + 1
    def submit(self, path, state, *, scratch=False, media_path=None):
        with self._cv:
            if not self._open() or self._issued >= ADVISOR_MAX_CALLS:
                for f in filter(None, (path if scratch else None, media_path)): Path(f).unlink(missing_ok=True)
                return False
            if self._slot is not None:
                self._dropped += 1
                self._discard_slot()
            self._slot = (str(path), dict(state), time.monotonic(), scratch, str(media_path) if media_path else None)
            self._cv.notify_all()
            return True
    def _discard_slot(self):
        for f in filter(None, (s[0] if s[3] else None, s[4]) if (s := self._slot) else ()): Path(f).unlink(missing_ok=True)
        self._slot = None
    def stop(self):
        with self._cv:
            self._stop, self._pending = True, None
            self._discard_slot()
            self._cv.notify_all()
    def join(self, timeout):
        if self._thread is not None: self._thread.join(timeout)
    def claim_enter(self):
        with self._cv:
            pending, self._pending = self._pending, None
            if pending is None or self._stop or self._sealed or self._actions >= ADVISOR_MAX_ACTIONS: return None
            record, sent_at = pending
            if time.monotonic() - sent_at > ADVISOR_ACT_MAX_AGE:
                record["action_taken"] = "STALE_NOT_SENT"
                return None
            return record
    def confirm_action(self, record, outcome):
        with self._cv:
            record["action_taken"] = outcome
            if outcome in ("ENTER_SENT", "ENTER_INTERRUPTED"): self._actions += 1
    def _go_down(self, reason):
        with self._cv:
            self._down, self._pending, self._down_record = True, None, {"label": "SYSTEMONE_UNVERIFIED", "reason": reason}
            self._discard_slot()
    def _work(self):
        try:
            client = self._client or _studio_client()
            status = client.state()
        except Exception as exc: return self._go_down(_err(exc))
        if status != "ready": return self._go_down(f"System One is {status}")
        while True:
            with self._cv:
                while self._slot is None and not self._stop: self._cv.wait()
                if self._stop: return
                path, state, sent_at, _, mp = self._slot
                self._slot, self._issued = None, self._issued + 1
                base = {"t": state.get("seconds_since_launch"), "stage": state.get("stage"), "controller_signal": state.get("controller_signal"), "screenshot": path}
                self._inflight = dict(base, started=time.monotonic())
            record, started, error, answers, wants_enter = dict(base, latency_s=None, answers=None, action_taken=None), self._clock(), None, None, False
            try:
                qs = {**ADVISOR_QUESTIONS, **CHARACTER_QUESTIONS} if state.get("controller_signal") in ADVISOR_IN_WORLD else ADVISOR_QUESTIONS
                if not (answers := client.evaluate(state, qs, [mp or path], **({} if self._client else {"timeout": ADVISOR_TIMEOUT_S}))): error = "no verified answer"
            except Exception as exc: error = _err(exc)
            finally: Path(mp).unlink(missing_ok=True) if mp else None
            record["latency_s"] = round(self._clock() - started, 2)
            if answers:
                try: record["answers"], wants_enter = _parse_answers(answers)
                except (KeyError, TypeError, ValueError) as exc: error = f"unusable answers: {type(exc).__name__}: {exc}"
            if error: record.update(label="SYSTEMONE_UNVERIFIED", reason=error)
            with self._cv:
                self._inflight = None
                if self._sealed: return
                self._records.append(record)
                self._pending = (record, sent_at) if (wants_enter and state.get("stage") in ADVISOR_ENTER_STAGES and not self._stop) else None
                if error and len(self._records) > 1 and self._records[-2].get("label"):  # two in a row: spare the server's single lock
                    record["reason"] += "; advisor disabled for the rest of the run"
                    self.stop()
    def evidence(self):
        if self._thread is None: self._go_down("never started: the run ended before the menu settled")
        with self._cv:
            self._sealed = True
            if self._inflight is not None:
                started = self._inflight.pop("started")
                self._records.append(dict(self._inflight, label="SYSTEMONE_UNVERIFIED", reason="no answer before the join timeout", answers=None, action_taken=None, latency_s=round(time.monotonic() - started, 2)))
                self._inflight = None
            calls = [dict(self._down_record)] if self._down else copy.deepcopy(self._records)
            lags = [c["latency_s"] for c in calls if c.get("latency_s") is not None]
            flagged = [{"index": idx, "t": call["t"], "stage": call["stage"], "screenshot": call["screenshot"], "reasons": reasons} for idx, call in enumerate(calls) if (ans := call.get("answers")) and (reasons := [k for k in ("render_defect", "error_text") if ans[k] >= ADVISOR_FLAG_P] + (["screen:" + ans["screen"]["choice"]] if ans["screen"]["choice"] in ADVISOR_FLAG_SCREENS and call["controller_signal"] in ADVISOR_IN_WORLD else []))]
            cw = [c for k, c in CHARACTER_FLAGS.items() if any((call.get("answers") or {}).get(k, 0) >= CHARACTER_FLAG_P for call in calls)]
            return {"calls": calls, "summary": {**({"warnings": cw} if cw else {}), "available": not self._down, "calls": 0 if self._down else len(calls), "unverified": 0 if self._down else sum(1 for c in calls if c.get("label")), "median_latency_s": round(statistics.median(lags), 2) if lags else None,
                "max_latency_s": max(lags) if lags else None, "actions_taken": self._actions, "frames_dropped": self._dropped, "frame_failures": dict(self._frame_failures), "flagged": flagged,
                "worker_still_running": self._thread is not None and self._thread.is_alive()}}
def advisor_line(world):
    if not (advisor := world.get("advisor")): return None
    return "[world] System One advisor unavailable (SYSTEMONE_UNVERIFIED): the stage ran without it" if not (s := advisor["summary"])["available"] else f"[world] System One advisor: {s['calls']} calls ({s['unverified']} unverified), median {s['median_latency_s']} s, " f"max {s['max_latency_s']} s, {len(s['flagged'])} flagged, {s['actions_taken']} Enter taps; advisory only, the controller decides"
def _stability():
    import modops_stability
    return modops_stability
WALK_PLAN = [("forward", lambda s: s.key("W", 2500), 2.5), ("turn-right", lambda s: s.mouse(400, 0), 0.1), ("forward-short", lambda s: s.key("W", 1500), 1.5), ("turn-left", lambda s: s.mouse(-250, 0), 0.1), ("forward", lambda s: s.key("W", 2000), 2.0), ("turn-right-wide", lambda s: s.mouse(900, 0), 0.1)]
WALK_FOREGROUND_RETURN_S, WALK_MAX_INTERRUPTIONS = 10.0, 3
def _await_foreground(sender, check, limit_s, poll_s=0.25, *, recovery=None, stamp=None, owner_input_at_loss=False):
    if recovery is not None:
        out = recovery.wait(check=check, limit_s=limit_s, stamp=stamp, phase="walk", owner_input_at_loss=owner_input_at_loss, injected_tick=sender._last_injected_tick)
        return out["back"], out["failure"], out["event"]
    thief, waited = sender._foreground_pid(), 0.0
    while waited < limit_s:
        if failure := check(): return False, failure, thief
        if sender._foreground_pid() == sender.pid: return True, None, thief
        sender._sleep(poll_s)
        waited += poll_s
    return sender._foreground_pid() == sender.pid, None, thief
def walk_phase(sender, seconds, check, *, stamp=None, on_action=None, recovery=None):
    result, elapsed = {"seconds": 0.0, "actions": 0, "refused": False, "failure": None, "status": "DONE", "log": [], "interruptions": []}, 0.0
    while elapsed < seconds and not (result["refused"] or result["failure"]):
        for name, act, cost in WALK_PLAN:
            if elapsed >= seconds: break
            entry = {"t": stamp() if stamp else None, "action": name}
            if on_action: on_action(name)
            try: act(sender)
            except ForegroundLost as loss:
                lost_t = stamp() if stamp else None
                if len(result["interruptions"]) < WALK_MAX_INTERRUPTIONS:
                    back, failure, detail = _await_foreground(sender, check, WALK_FOREGROUND_RETURN_S, recovery=recovery, stamp=stamp, owner_input_at_loss=loss.owner_input_at_loss)
                    if failure:
                        result["failure"] = failure
                        break
                    if back:
                        pause = dict(detail, lost_t=lost_t, walk_action=name) if isinstance(detail, dict) else {"lost_t": lost_t, "back_t": stamp() if stamp else None, "action": "natural", "walk_action": name, "thief_pid": detail}
                        result["interruptions"].append(pause)
                        result["log"].append(dict(entry, interrupted=True))
                        continue
                result["refused"] = True
                result["log"].append(dict(entry, refused=True))
                break
            elapsed, result["actions"] = elapsed + cost, result["actions"] + 1
            result["log"].append(entry)
            result["failure"] = check()
            if result["failure"]: break
    result["seconds"] = round(elapsed, 1)
    if result["refused"] or result["failure"]: result["status"] = "NOT_FOREGROUND" if result["refused"] else "FAILED"
    return result
def after_walk_occluded(capture):
    ms = _frame_luma_check(capture)
    return ms is None or ms[0] < 2 * WORLD_BLACK_FLOOR_LUMA or ms[1] < 2 * WORLD_BLACK_FLOOR_SPREAD
def recover_after_walk_occlusion(sender, first, capture, health_check, settle):
    result = {"triggered": False, "attempts": 0, "frames": [], "recovered": False}
    if first is None: return result, False
    captured, failed, result["triggered"] = [first], False, after_walk_occluded(first)
    if result["triggered"]:
        first["label"] = "after-walk-occluded-1"
        for attempt in range(1, 5):
            if health_check():
                failed = True
                break
            try:
                sender.key("S", 800)
                if health_check():
                    failed = True
                    break
                sender.mouse(600, 0)
            except ForegroundLost:
                result["foreground_lost"] = True
                break
            if health_check() or settle(0.5):
                failed = True
                break
            result["attempts"] = attempt
            if (frame := capture(f"after-walk-recovery-{attempt}")) is None: break
            frame["label"] = f"after-walk-occluded-{attempt + 1}"
            captured.append(frame)
            if not after_walk_occluded(frame):
                result["recovered"] = True
                break
        captured[-1]["label"] = "after-walk"
    result["frames"] = [{"label": r.get("label"), "mean_luma": (r.get("image") or {}).get("mean_luma"), "spread_luma": (r.get("image") or {}).get("spread_luma")} for r in captured]
    return result, failed
def stall_evidence(ctx, st, pid, since, *, sender=None):
    skse_dir, errors, before = Path(ctx.ini) / "SKSE", [], st._process_cpu_seconds(pid)
    time.sleep(10)
    after = st._process_cpu_seconds(pid)
    if (cpu := round(after - before, 2) if before is not None and after is not None else None) is None: errors.append(f"CPU sample unavailable for PID {pid}")
    sender = sender or InputSender(pid)
    sent, broken, dump, skipped, downs = False, False, None, None, sender.sent
    try:
        sender.guard()
        existing, sent_at = st._thread_dump_files(ctx), time.time()
        sender.chord(["LCtrl", "LShift", "F12"], 100)
        sent = True
    except ForegroundLost as exc:
        broken = sender.sent > downs
        skipped = f"thread dump hotkey {'interrupted' if broken else 'skipped'}: {exc}"
    if sent or broken:
        deadline = time.monotonic() + DUMP_WAIT
        while dump is None:
            if new := [p for p in st._thread_dump_files(ctx) - existing if p.stat().st_mtime > sent_at]: dump = str(max(new, key=lambda p: p.stat().st_mtime))
            elif time.monotonic() >= deadline:
                errors.append(f"no new Crash Logger thread dump within {DUMP_WAIT} seconds")
                break
            else: time.sleep(min(1, max(0, deadline - time.monotonic())))
    log = skse_dir / "skse64.log"
    tail = _try_or(lambda: log.read_text(encoding="utf-8", errors="replace").splitlines()[-4:] if log.stat().st_mtime >= since else [], [])
    return {"cpu_seconds_in_10s": {str(pid): cpu} if cpu is not None else {}, "thread_dump_sent": sent, "thread_dump_interrupted": broken, "thread_dumps": [dump] if dump else [], "thread_dump_skipped": skipped, "errors": errors, "minidump": None if dump else st._write_minidump(ctx, pid), "skse_tail": tail, "recent_logs": st._recent_skse_logs(skse_dir, since)}
def _base_result():
    return {"schema": "modops.worldqa.v5", "status": "UNVERIFIED", "crashed": False, "verified": False, "process_alive": False, "reason": None, "stage": "loading", "cell": SCENARIO_CELL, "mode": COC_TOOL, "evidence": {}, "screenshots": [], "crash": None, "startup": {"status": "STARTUP_UNVERIFIED", "reason": "NOT_REACHED"}, "profile_restored": False, "game_closed": False, "ime": {"hwnd": None, "pid": None, "before": None, "after": None, "method": None, "status": "IME_UNVERIFIED", "error": "NOT_LAUNCHED"}}
def await_go_skyrim_close(ctx, st, original_pids, launched_pid=None, *, clock=None, sleep=None, timeout_s=90.0, poll_s=0.5, managed=False):
    import modops
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    orig, known, late_seen, errors, polls = set(original_pids), ({launched_pid} if launched_pid is not None else set()), set(), [], 0
    started, deadline = clock(), clock() + max(0.0, timeout_s)
    while True:
        left, polls = set(st.skyrim_pids()) - orig, polls + 1
        if new_late := left - known - late_seen:
            late_seen.update(new_late)
            try: modops.game_pid_observed(ctx, new_late)
            except modops.ModopsError as exc: errors.append(f"late PID budget violation: {exc}")
            if managed: errors.append(f"Unattributed Skyrim PID(s) left running: {sorted(new_late)}")
            else:
                try: st.stop_owned_skyrim(orig)
                except DRIVER_ERRORS as exc: errors.append(f"late Skyrim cleanup: {type(exc).__name__}: {exc}")
            left, polls = set(st.skyrim_pids()) - orig, polls + 1
        now = clock()
        if not left or now >= deadline: break
        sleep(min(poll_s, max(0.0, deadline - now)))
    return {"game_closed": not left, "remaining_pids": sorted(left), "late_game_pids": sorted(late_seen), "polls": polls, "wait_seconds": round(max(0.0, clock() - started), 2), "errors": errors}
MO2_OPEN = "MO2 正在執行，這次沒有啟動遊戲。請關閉 MO2，再按「重試」。"
def mo2_running():
    if os.name != "nt": return False
    from modops_stability import _toolhelp_processes
    return any(exe.casefold() == "modorganizer.exe" for _, exe in _toolhelp_processes(strict=True).values())
def _run(ctx, st, res, *, walk_seconds, idle_seconds, screenshots, run_dir, advisor=None, save_check=False, history_checkpoint=None, visual_checks=False, save_check_cycles=1, skip_ui_menus=False, c1=False, tour=None, menu_only=False, focus_only=0, leave_qa=lambda: None, new_game=None, unified=False, auto_repair=False):
    from modops import skyrim_running
    import modops_combat_qa as combat_qa
    evidence, gate_reasons = res["evidence"], []
    def finish(reason, status=None, **extra):
        status = status or ("CRASH" if reason in CRASH_REASONS else "UNVERIFIED")
        if gate_reasons:  # visits ran after a failed gate: a crash outranks it, any other reason ranks below it
            if extra.get("crash"): reason, status = reason if status == "CRASH" else "NEW_CRASH_LOG", "CRASH"
            res["secondary_reasons"] = list(dict.fromkeys([*res.get("secondary_reasons", ()), gate_reasons.pop() if status == "CRASH" else reason]))
            if status != "CRASH": return True
        if res["startup"]["status"] != "PASS": res["startup"]["reason"] = reason
        res.update(status=status, crashed=status == "CRASH", verified=status == "PASS", reason=reason, **extra)
        return True
    stop_run = lambda reason, status=None, **extra: (finish(reason, status=status, **extra), None)[1]
    try: orig_pids = st.skyrim_pids()
    except DRIVER_ERRORS as exc: return stop_run("QA_DRIVER_UNVERIFIED", error=_err(exc))
    if orig_pids: return stop_run("SKYRIM_ALREADY_RUNNING")
    vram = combat_qa.VramMonitor()
    if visual_checks: vram.take_baseline()
    perf_running = managed = prepared = native_restored = visits_failed = gated = False
    base_mtime = baseline["mtime"] + 0.0001 if (baseline := st.latest_crash(ctx)) else time.time()
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    (mo2, owned_game, focus, ime_guard, native, budget), vision_jobs = (None,) * 6, {}
    state = {"pid": None, "launched": 0.0, "watch": None, "sampled": 0.0, "foreground": None, "phase": "launch", "signal": None, "walk_action": None, "advised": float("-inf"), "advice_n": 0, "idle_loss_handled": False}
    since, pid_alive = (lambda: round(time.time() - state["launched"], 1)), (lambda: state["pid"] in st.skyrim_pids())
    win_hung, crash_now = (lambda: owned_skyrim_window_hung(state["pid"])), (lambda: st.latest_crash(ctx, after=base_mtime))
    def perf_request(cmd): return None if native is None else _try_or(lambda: native.request(cmd, guard=_native_poll_guard(ui_sender.guard)), None, (NativeQAError, OSError, ValueError, DesktopLeaseError, ForegroundLost), lambda exc: (evidence.setdefault("perf_errors", []).append({"command": cmd, "error": str(exc)}), None)[1])
    def budget_skip(step, *, extra=0.0, **details):
        if budget is None or budget.fits(step, extra=extra): return False
        evidence["native_session_budget"] = list(budget.skipped)
        if res["status"] == "PASS" or res["reason"] is None: finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED", **details)
        return True
    def settle_vision():
        if not vision_jobs: return
        import modops_uiqa
        pool, deadline = vision_jobs["pool"], vision_jobs["deadline"]
        try:
            vision_jobs["submit"]()
            res.setdefault("camera_qa", {}).update(settle_vision_jobs(vision_jobs["camera"], deadline))
            res.setdefault("combat_vision", {}).update(settle_vision_jobs(vision_jobs["combat"], deadline))
            if vision_jobs.get("menu") is not None:
                res["main_menu_qa"] = settle_vision_jobs({"main_menu": vision_jobs.pop("menu")}, deadline)["main_menu"]
                modops_uiqa.log_english_text("main_menu", res["main_menu_qa"])
            for row, fut in vision_jobs.pop("menu_ui", ()): modops_uiqa.apply_ui_verdict(row, settle_vision_jobs({row["name"]: fut}, deadline)[row["name"]])
            if hj := vision_jobs.pop("health", None):
                (health := res.setdefault("mod_health", {})).update(settle_vision_jobs(hj, deadline))
                second_look(health, bg_judge, ctx.profile_dir)
                for key, verdict in health.items(): modops_uiqa.log_english_text(key, verdict)
                mark_transient(health)
            if isinstance(res.get("ui_qa"), dict) and res["ui_qa"].get("status") == "DEFERRED": modops_uiqa.finalize_ui_result(res["ui_qa"], mcm_gating=vision_jobs.get("mcm_gating", True))
        finally: (vision_jobs.clear(), pool.shutdown(wait=False, cancel_futures=True))
    def prove(part=""):
        import modops
        if not smoke and (carried := _try_or(lambda: carry_proofs(ctx.profile_dir, modops.list_key(ctx), res, part), [], (OSError, ValueError, AttributeError, TypeError))): print("[world] proven earlier with this list, in doubt today: " + ", ".join(carried))
    def visual_gate():  # its place in the report stays above a later visit or restore failure and below a crash
        import modops_uiqa
        prove()
        reason, smoke_ro = None, [{"name": "main_menu." + str(i.get("part")), "status": i.get("status"), "reason": i.get("reason")} for i in ((res.get("main_menu_qa") or {}).get("report_only") or []) if i.get("status") != "PASS"] + [w for w in (res.get("ui_qa") or {}).get("report_only") or [] if w.get("status") != "PASS"]
        if smoke and smoke_ro:
            res["smoke_ui_report_only"] = smoke_ro
            print("[world] WARNING: report-only smoke UI verdicts: " + ", ".join(f"{w['name']}={w['status']}" for w in smoke_ro))
        visual, ui, ok = (res.get("main_menu_qa"), (res.get("camera_qa") or {}).get(modops_uiqa.CAMERA_GATING_GROUP)), res.get("ui_qa") or {}, ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS")
        if any((r or {}).get("status") != "PASS" for r in visual) or ui.get("status") not in ok or ui.get("phase") == "menus" or (res.get("extra_actions") or {}).get("status") not in ok:
            if vision_mode := deterministic_vision_fallback(res, getattr(judge_frame, "keywords", {}).get("listing"), smoke=smoke):
                res.update(vision_mode=vision_mode) or print("[world] 畫面沒有經過判讀：沒有可用的 AI，這次只確認了量得到的項目")
            else: reason = "VISUAL_OR_ACTION_QA_UNVERIFIED"
        if not (reason := reason or (None if smoke else combat_qa.world_gate(res))) or reason == res["reason"]: return
        if res["status"] == "PASS": return finish(reason, status="UNVERIFIED")
        first, later = (res["reason"], reason) if res["status"] == "CRASH" else (reason, res["reason"])
        res.update(reason=first, secondary_reasons=list(dict.fromkeys([*([] if later in first else [later]), *res.get("secondary_reasons", ())])))
    def health_job(key, frame, context="world_hud"):
        if vision_jobs and (frame or {}).get("path"): vision_jobs.setdefault("health", {})[key] = vision_jobs["pool"].submit(before_native_deadline, vision_jobs["deadline"], functools.partial(modops_uiqa.mod_health_verdict, frame, context=context, judge=bg_judge, profile_dir=ctx.profile_dir))
    def mark(event):
        state["signal"] = event
        evidence.setdefault("timeline", []).append({"t": since(), "event": event})
    def track_foreground():
        main = _skyrim_hwnd(state["pid"]) if state["pid"] else None
        if (on := bool(main and _foreground_pid() == state["pid"] and _foreground_hwnd() == main)) != state["foreground"]:
            state["foreground"] = on
            entry, info_fn = {"t": since(), "skyrim": on}, getattr(st, "_foreground_window_info", None) if not on else None
            info = _try_or(info_fn, None, DRIVER_ERRORS) if callable(info_fn) else None
            if isinstance(info, dict): entry["owner"] = {k: info.get(k) for k in ("title", "pid", "exe", "class", "hwnd")}
            evidence.setdefault("foreground", []).append(entry)
        return main
    def check(current_pids=None):
        require_desktop_lease("worldqa_observe")
        if (pid := state["pid"]) is not None:
            current_pids = st.skyrim_pids() if current_pids is None else current_pids
            if getattr(ctx, "_go_launch_budget", None) is not None:
                import modops
                try: modops.game_pid_observed(ctx, current_pids - orig_pids)
                except modops.WerCloneObserved as exc:
                    res["wer_clone"] = exc.records
                    return finish("GAME_CRASH_WER_CLONE", wer_clone=exc.records, crash=crash_now())
            if pid not in current_pids: return finish("PROCESS_EXIT", crash=crash_now())
        if dialog := st.skyrim_dll_dialog():
            body = _try_or(st.skyrim_dll_dialog_text, "", Exception)
            btxt = body if isinstance(body, str) else ""
            try: dlls = st._dialog_dlls(ctx, dialog, btxt)
            except TypeError: dlls = st._dialog_dlls(ctx, dialog)
            return finish("DLL_DIALOG", dlls=dlls, dialog=dialog, dialog_text=btxt)
        if crash := crash_now(): return finish("NEW_CRASH_LOG", crash=crash)
        if pid is not None:
            if message_box := message_box_menu_evidence(ctx, state["launched"]):
                if "in_game_message_box" not in evidence:
                    frame = _try_or(lambda: capture_window(pid, run_dir / "in-game-message-box.png"), None, DRIVER_ERRORS, lambda exc: {"error": _err(exc)})
                    frame.update(label="in-game-message-box", t=since())
                    res["screenshots"].append(frame)
                    evidence["in_game_message_box"] = {**message_box, "phase": state["phase"], "screenshot": frame}
                return finish("IN_GAME_MESSAGE_BOX", status="UNVERIFIED")
            main_hwnd = track_foreground()
            if ime_guard is not None: res["ime"] = _try_or(lambda: ime_guard.ensure(hwnd=main_hwnd), None, (OSError, ValueError, AttributeError, TypeError), lambda exc: {"pid": pid, "hwnd": None, "before": None, "after": None, "method": None, "status": "IME_UNVERIFIED", "error": _err(exc)})
        return False
    def fail_if_live(reason, status=None):
        if not check(): finish(reason, status=status)
    def retry_ime(phase):
        if ime_guard is None or state["pid"] is None or (res.get("ime") or {}).get("status") == "IME_CLOSED": return
        try:
            resp = win_hung()
            evidence.setdefault("ime_responsiveness", []).append(dict(resp, phase=phase, t=since()))
            if resp.get("window_found") and resp.get("hung") is False:
                require_desktop_lease("worldqa_ime_retry")
                res["ime"] = ime_guard.ensure(hwnd=_skyrim_hwnd(state["pid"]), retry=True, phase=phase)
        except (OSError, ValueError, AttributeError, TypeError) as exc: evidence.setdefault("ime_retry_errors", []).append({"phase": phase, "error": _err(exc)})
    def sample(label):
        evidence.setdefault("calibration", {}).setdefault("samples", []).append(dict(calibration_sample(ctx, st, state["pid"], state["launched"]), label=label, advisor_in_flight=advisor.in_flight if advisor is not None else None))
        state["sampled"] = time.monotonic()
    def record_coc():
        activity = evidence.get("papyrus_activity") or {}
        if activity.get("followup_source") == "native_state": activity["native_coc_commands_at_idle"] = coc_command_rows(ctx, state["launched"])
        if ((resend := evidence.get("coc_resend") or {}).get("result") or {}).get("status") != "SENT": return
        commands, pressed, idle_at = coc_command_rows(ctx, state["launched"]), resend.get("command_at"), state["launched"] + evidence["timeline"][-1]["t"]
        late = next((r for r in commands if isinstance(r["at"], (int, float)) and isinstance(pressed, (int, float)) and pressed + 1.5 < r["at"] <= idle_at), None)
        resend["coc_log_at_idle_end"] = {"checked": True, "commands": commands, "idle_epoch": idle_at, "late_line": late["line"] if late else None}
        if late: resend["late_command_line"] = late["line"]
    def finish_papyrus(*, no_foreground=False):
        require_desktop_lease("worldqa_result")
        decision = evaluate_world_calibration(res)
        evidence.setdefault("calibration", {}).update(checks=decision["checks"], thresholds={"arrival_mean_luma": WORLD_MIN_LUMA, "arrival_spread_luma": WORLD_MIN_SPREAD, "post_arrival_black_mean": WORLD_BLACK_FLOOR_LUMA, "post_arrival_black_spread": WORLD_BLACK_FLOOR_SPREAD, "walk_raw_grid_delta": WORLD_MIN_GRID_CHANGE, "walk_shape_correlation_max": WORLD_MAX_WALK_SHAPE_CORR, "idle_frame_raw_delta_min_exclusive": WORLD_MIN_IDLE_FRAME_CHANGE, "idle_cpu_per_wall_s": WORLD_MIN_IDLE_CPU_PER_WALL})
        evidence["papyrus_activity"]["verified"] = decision["status"] == "PASS"
        if no_foreground: return finish("FULL_QA_NOT_RUN_FOREGROUND_DENIED", status="UNVERIFIED") if visual_checks else finish("WORLD_CHECK_FOREGROUND_ENTIRE_WALK", status="PASS_UNATTENDED")
        return finish(decision["reason"] if decision["status"] != "PASS" else "FULL_QA_ROWS_NOT_RUN", status="UNVERIFIED") if visual_checks and (decision["status"] == "PASS_UNATTENDED" or (decision["status"] == "PASS" and "actions" not in res)) else finish(decision["reason"], status=decision["status"])
    def wait(seconds, until=None, on_tick=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(min(CHECK_EVERY, max(0, end - time.monotonic())))
            if check(): return True
            if state["phase"] == "idle" and focus is not None:
                if focus.is_front(): state["idle_loss_handled"] = False
                elif not state["idle_loss_handled"]:
                    state["idle_loss_handled"] = True
                    if focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S, stamp=since, phase="idle")["failure"]: return True
            if state["watch"]: state["watch"].poll()
            if time.monotonic() - state["sampled"] >= SAMPLE_EVERY: sample("wait")
            advise()
            if until and until(): break
            if on_tick: on_tick()
        return False
    frame_state = lambda: {"stage": state["phase"], "seconds_since_launch": since(), "controller_signal": state["signal"], "walk_action": state["walk_action"]}
    def shot(label, timeout=CAPTURE_TIMEOUT_S, *, max_w=VISION_MAX_W, max_b=VISION_MAX_B):
        if not screenshots or state["pid"] is None: return
        ap = run_dir / f"s1-{label}.png" if advisor is not None and advisor.accepting() else None
        started, out = time.monotonic(), capture_window(state["pid"], run_dir / f"{label}.png", timeout=timeout, max_width=max_w, max_bytes=max_b, advisor_path=ap)
        out.update(capture_s=round(time.monotonic() - started, 3), label=label, t=since())
        res["screenshots"].append(out)
        if advisor is not None and "path" in out: advisor.submit(out["path"], frame_state(), media_path=out.get("advisor_path"))
        return out
    def advise():
        if advisor is None or not advisor.running: return
        if (now := time.monotonic()) - state["advised"] >= ADVISOR_EVERY and advisor.wants_frame() and _foreground_pid() == state["pid"]:
            state["advised"], state["advice_n"] = now, state["advice_n"] + 1
            out = capture_window(state["pid"], run_dir / f"advisor-{state['advice_n']:03d}.png", max_width=ADVISOR_MAX_WIDTH, max_bytes=ADVISOR_MAX_BYTES)
            advisor.submit(out["path"], frame_state(), scratch=True) if "path" in out else advisor.frame_failed(out["error"])
        if (request := advisor.claim_enter()) is not None:
            sent_before = sender.sent
            try:
                sender.key("Enter")
                advisor.confirm_action(request, "ENTER_SENT")
                evidence.setdefault("advisor_input", []).append({"t": since(), "key": "Enter"})
            except ForegroundLost:
                broken = sender.sent > sent_before
                advisor.confirm_action(request, "ENTER_INTERRUPTED" if broken else "REFUSED_NOT_FOREGROUND")
                if broken: evidence.setdefault("advisor_input", []).append({"t": since(), "key": "Enter", "interrupted": True})
    def walk_check():
        if not (failure := check()): advise()
        return failure
    _awake = contextlib.ExitStack()
    try:
        if os.name == "nt" and subprocess.Popen is _REAL_POPEN: evidence["display_wake"] = wake_display_if_standby()  # fake-clock tests patch Popen
        state["launched"] = time.time()
        state["sampled"] = time.monotonic()
        evidence["launched_at"] = dt.datetime.fromtimestamp(state["launched"], dt.timezone.utc).isoformat()
        evidence["launched_at_local"] = dt.datetime.fromtimestamp(state["launched"]).astimezone().isoformat()
        if callable(awake_fn := getattr(st, "display_awake", None)) and hasattr(cm := awake_fn(), "__enter__") and hasattr(cm, "__exit__"): evidence["display_awake"] = bool(_awake.enter_context(cm))
        if callable(desk_fn := getattr(st, "desktop_isolation_status", None)) and isinstance(desk := desk_fn(), dict): evidence["desktop"] = desk
        import modops
        managed = require_desktop_lease("worldqa_launch") is not None
        if os.name == "nt" and subprocess.Popen is _REAL_POPEN: evidence["caps_lock_cleared"] = clear_caps_lock()
        modops.game_launch_claim(ctx)
        if mo2_running(): return stop_run("MO2_ALREADY_RUNNING", error=MO2_OPEN)
        mo2 = subprocess.Popen(command, cwd=ctx.mo2, env=game_launch_env() | {"DBW_QA": "1", **({"DBW_QA_S": str(tour["session_s"])} if tour else {})})  # MO2 and skse64_loader pass their environment on; the QA plugin does nothing without it
        if callable(dg := getattr(st, "mo2_dialog_guard", None)) and hasattr(cm := dg(mo2), "__enter__"): _awake.enter_context(cm)
        deadline = time.monotonic() + 90
        if managed:
            owned_game = st.ManagedSkyrimProcess(mo2, ctx.game)
            while time.monotonic() < deadline:
                require_desktop_lease("worldqa_wait_for_game")
                current = st.skyrim_pids() - orig_pids
                owned_game.observe(current)
                if current:
                    if current != {owned_game.pid}:
                        evidence["recovery_required_pids"] = sorted(current - {owned_game.pid})
                        return stop_run("SKYRIM_OWNERSHIP_UNVERIFIED")
                    break
                time.sleep(0.25)
            owned = [owned_game.pid] if owned_game.pid is not None else []
        else:
            while time.monotonic() < deadline and not skyrim_running(): time.sleep(2)
            owned = sorted(st.skyrim_pids() - orig_pids) if skyrim_running() else []
        if not owned: return stop_run("GAME_NOT_LAUNCHED", crash=crash_now())
        modops.game_pid_observed(ctx, owned)
        state["pid"] = owned[0]
        if state["pid"] is None: return stop_run("QA_DRIVER_UNVERIFIED", error="no new SkyrimSE.exe PID after launch")
        if os.name == "nt" and subprocess.Popen is _REAL_POPEN: state["exit_watch"] = _try_or(lambda: ExitWatch(state["pid"]), None, Exception)
        mark("skyrim_started")
        from modops_ime import GameImeGuard
        ime_guard, focus = GameImeGuard(state["pid"]), st.FocusRecovery(state["pid"])
        if not isinstance(getattr(focus, "events", None), list): focus = None
        res["ime"], state["watch"] = dict(ime_guard.last), SignalWatch(ctx, state["launched"])
        raw_sender = InputSender(state["pid"])
        import modops_refocus
        res["focus_events"] = focus_events = []
        sender = ui_sender = modops_refocus.RefocusSender(raw_sender, modops_refocus.make_refocus(state["pid"], st, sender=raw_sender, events=focus_events))
        state["phase"], loaded, menu_end = "main_menu_wait", False, time.monotonic() + st.MENU_TIMEOUT
        initial_menu_frame, menu_settled = None, False
        res["main_menu_signal"] = menu_signal = {"status": "NOT_SEEN"}
        ui_cap = lambda label, *, max_w=VISION_MAX_W, max_b=VISION_MAX_B: capture_window(state["pid"], run_dir / f"{label}.png", timeout=3, max_width=max_w, max_bytes=max_b)
        def capture_menu():
            nonlocal initial_menu_frame, menu_settled
            if not visual_checks or initial_menu_frame is not None: return
            frame = main_menu_frame_when_rendered(_coc_log_lines(ctx, state["launched"]), lambda: dict(capture_window(state["pid"], run_dir / "ui-main-menu.png", timeout=3, max_width=1280, max_bytes=3_000_000), label="ui-main-menu", t=since()), settle_s=0.0 if menu_settled else MAIN_MENU_SETTLE_S)
            if frame is None: return
            menu_settled = True
            if isinstance(frame, dict) and frame.get("path"):
                res["screenshots"].append(frame)
                initial_menu_frame = frame
                menu_signal.update(status="RENDERED_MENU_EVENT_THEN_SETTLE", settle_s=MAIN_MENU_SETTLE_S, t=since())
            else: menu_signal.update(status="CAPTURE_RETRYING", last_error=frame.get("error") if isinstance(frame, dict) else "no_path", attempts=menu_signal.get("attempts", 0) + 1)
        def _stall_check():
            if hasattr(st, "_skse_pre_menu_stall"):
                try: return st._skse_pre_menu_stall(ctx, state["launched"])
                except TypeError: pass
            log = Path(ctx.ini) / "SKSE" / "skse64.log"
            return log.stat().st_mtime >= state["launched"] and st._data_loaded_stall(log.read_text(encoding="utf-8", errors="replace"))
        step, every, tick = (0.25, 8, 0) if visual_checks else (2.0, 1, 0)
        menu_wait_started = last_skse_change = time.monotonic()
        last_skse_mtime = None
        while time.monotonic() < menu_end:
            time.sleep(step)
            tick += 1
            capture_menu()
            if tick % every: continue
            if check(): return
            state["watch"].poll()
            advise()
            if st._data_loaded(ctx, state["launched"]):
                loaded = True
                break
            if (now_m := time.monotonic()) - menu_wait_started >= 60.0:
                skse_m = st._try(lambda: (Path(ctx.ini) / "SKSE" / "skse64.log").stat().st_mtime, None, OSError)
                if skse_m != last_skse_mtime: last_skse_mtime, last_skse_change = skse_m, now_m
                if (now_m - last_skse_change >= 60.0 and (early_k := st._try(_stall_check, None, OSError))
                        and _early_menu_stall_actionable(ctx, early_k)):
                    return stop_run("KDATALOADED_STALL", stall=early_k, keys_sent=sender.sent, crash=crash_now())
        if not loaded and (k := st._try(_stall_check, None, OSError)):
            return stop_run("KDATALOADED_STALL", stall=k, keys_sent=sender.sent, crash=crash_now())
        if not loaded: return stop_run("MAIN_MENU_TIMEOUT", stall=stall_evidence(ctx, st, state["pid"], state["launched"]), crash=crash_now())
        evidence["data_loaded"] = True
        mark("data_loaded")
        if visual_checks and initial_menu_frame is None:
            until = time.monotonic() + MAIN_MENU_SIGNAL_WAIT_S
            while initial_menu_frame is None and time.monotonic() < until:
                capture_menu()
                if initial_menu_frame is None: time.sleep(0.1)
            if initial_menu_frame is None: menu_signal.update(status="MAIN_MENU_SIGNAL_MISSING")
        coc = coc_plugin_evidence(ctx, state["launched"])
        evidence.setdefault("coc_on_load", {}).update(coc)
        if not coc["loaded"]:
            res.update(process_alive=True)
            return stop_run("COC_PLUGIN_NOT_LOADED")
        mark("coc_plugin_loaded")
        state["phase"] = "menu_settle"
        if wait(st.MENU_SETTLE): return
        sample("menu")
        mark("menu_settled")
        if menu_only: return stop_run("MENU_REACHED")
        retry_ime("menu_settled")
        res["startup"] = {"status": "PASS", "reason": "STARTUP_PASS", "pid": state["pid"], "data_loaded": True, "settle_seconds": st.MENU_SETTLE}
        if advisor is not None: advisor.start()
        res["stage"], state["phase"], watch = "world", "world_wait", state["watch"]
        prof_size = getattr(ctx, "_size_selected", None)
        if smoke := type(prof_size) is int and prof_size == SMOKE: evidence["profile_size"] = prof_size
        activity, act_check = None, float("-inf")
        def world_activity():
            nonlocal activity, act_check, native
            if activity is not None: return True
            if time.monotonic() - act_check >= 1:
                act_check, resend = time.monotonic(), evidence.get("coc_resend") or {}
                manual_at = resend.get("command_at") if (resend.get("result") or {}).get("status") == "SENT" else None
                if (observed := papyrus_activity_signal(ctx, state["launched"], coc_at=manual_at)) is None and manual_at is None:
                    if (observed := papyrus_activity_signal(ctx, state["launched"], include_coc_second=True)) is not None:
                        native = native or NativeQAControl(ctx, state["pid"], launched_at=state["launched"])
                        try: reply = native.request("state", timeout=1.0)
                        except (NativeQAError, OSError, ValueError): return False
                        if not qa_native_world_observed(reply, state["pid"]): return False
                        observed["native_state"] = reply
                if observed is None and manual_at is None and smoke:
                    native = native or NativeQAControl(ctx, state["pid"], launched_at=state["launched"])
                    observed = _smoke_papyrus_followup(ctx, state["launched"], lambda: native.request("state", timeout=1.0, guard=_native_poll_guard(sender.guard)), sender.guard, state["pid"])
                activity = observed
            return activity is not None
        menu_start, menu_papyrus = time.monotonic(), _papyrus_marker(ctx, state["launched"])
        menu_cpu = st._process_cpu_seconds(state["pid"]) if WORLD_TIMEOUT >= MENU_STALL_SAMPLE_EVERY else None
        next_menu, resend_decided, blocked_why = MENU_STALL_SAMPLE_EVERY, False, None
        def menu_tick():
            nonlocal menu_cpu, next_menu, resend_decided, blocked_why
            if (elapsed := time.monotonic() - menu_start) < next_menu: return
            row = menu_stall_sample(ctx, st, state["pid"], state["launched"], menu_papyrus, run_dir, elapsed, menu_cpu)
            row["t"], menu_cpu, next_menu = since(), row["cpu_s"], next_menu + MENU_STALL_SAMPLE_EVERY
            evidence.setdefault("menu_stall_samples", []).append(row)
            if not resend_decided and elapsed >= MENU_COC_RESEND_AT:
                if coc_command_failure(ctx, state["launched"]) is None:
                    row["resend_deferred"] = "QA_COC_STILL_ARMED"
                    return
                if any("event=QA_COMMAND_SET" in ln or "event=COC_SUBMITTED" in ln for ln in _coc_log_lines(ctx, state["launched"])):
                    resend_decided, blocked_why = True, "QA_COMMAND_MAY_HAVE_EXECUTED"
                    return
                resend_decided = True
                if row["screen_state"] == "MAIN_MENU":
                    outcome = resend_coc_from_menu(sender, menu_frame=row["screenshot"], capture=lambda lbl: ui_cap(lbl, max_w=640, max_b=1_000_000))
                    evidence["coc_resend"] = {"t": row["t"], "finished_at": since(), "reason": "STILL_AT_MENU after 120 s", "result": outcome}
                    if outcome.get("status") == "SENT": evidence["coc_resend"]["command_at"] = outcome["command_at"]
                    else: blocked_why = outcome.get("reason", "MAIN_MENU_NOT_PROVEN")
                else: row["resend_skipped"] = row["screen_state"]
        if wait(WORLD_TIMEOUT, until=lambda: watch.done or world_activity() or bool(blocked_why), on_tick=menu_tick): return
        if blocked_why:
            evidence["menu_stall_final"] = {"t": since(), "screen_state": "MAIN_MENU", "reason": blocked_why}
            return stop_run(blocked_why)
        if failure_line := None if (watch.done or activity) else coc_command_failure(ctx, state["launched"]):
            evidence["coc_on_load"]["failure_line"] = failure_line
            res.update(process_alive=True)
            return stop_run("COC_COMMAND_NOT_DELIVERED")
        if not (watch.done or activity or watch.poll()):
            window, rows = win_hung(), evidence.get("menu_stall_samples") or []
            frame = rows[-1].get("screenshot") if rows else None
            stage, visual = classify_menu_stall(ctx, state["launched"], menu_papyrus, window, frame=frame), menu_stall_visual_proof(frame)
            evidence["menu_stall_final"] = {"t": since(), "screen_state": stage, "menu_visual": visual, "window": window}
            return stop_run("MENU_HUNG" if stage == "MENU_HUNG" else "LOADING_STALL" if stage == "LOADING_SCREEN" else "MAIN_MENU_NEWS_BLOCKING" if stage == "MAIN_MENU" and visual["overlay_blocking"] else "MAIN_MENU_STALL" if stage == "MAIN_MENU" else "WORLD_TIMEOUT", crash=crash_now())
        act_mode = activity is not None and not watch.done
        evidence["world_signal"] = "papyrus_activity" if act_mode else "papyrus VM freezing/thawing"
        if act_mode:
            evidence["papyrus_activity"], evidence["coc_on_load"]["command_at"] = activity, coc_command_time(ctx, state["launched"])
            res["signal"] = "papyrus_activity"
        mark("world_signal")
        sample("signal")
        state["phase"], cpu_before = "world_settle", (st._process_cpu_seconds(state["pid"]) if act_mode else None)
        if wait(WORLD_SETTLE): return
        if act_mode:
            cpu_after = st._process_cpu_seconds(state["pid"])
            evidence["papyrus_activity"].update(cpu_before=cpu_before, cpu_after=cpu_after)
            if cpu_before is None or cpu_after is None or cpu_after <= cpu_before or not pid_alive(): return stop_run("WORLD_ACTIVITY_CPU_NOT_ADVANCING")
            if focus is None or not focus.is_front():
                recovery = (focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S, stamp=since, phase="prewalk", injected_tick=sender._last_injected_tick) if focus is not None else {"back": False, "failure": None, "event": {"action": "refused", "reason": "NO_FOCUS_CONTROLLER"}})
                evidence["foreground_attempt"] = {"focused": recovery["back"], "event": recovery["event"]}
                if recovery["failure"]: return
                if not recovery["back"]:
                    res["walk"], evidence["walk_skipped"], state["phase"] = {"seconds": 0.0, "actions": 0, "refused": True, "status": "NOT_FOREGROUND", "log": []}, "owner window retained focus", "idle"
                    if wait(idle_seconds) or check(): return
                    sample("final")
                    mark("idle_end")
                    record_coc()
                    res.update(process_alive=True)
                    finish_papyrus(no_foreground=True)
                    return
        arrival = shot("arrival", ARRIVAL_CAPTURE_TIMEOUT_S)
        retry_ime("arrival")
        protected_capture = (lambda lbl: shot(lbl, ARRIVAL_CAPTURE_TIMEOUT_S)) if screenshots else (lambda lbl: ui_cap(lbl))
        arrival = arrival or protected_capture("arrival-protection")
        if subprocess.Popen is _REAL_POPEN and not _save_check_world_frame(arrival):
            arrival, stopped = _await_arrival_world_frame(arrival, ui_cap, wait)
            if stopped: return
            if _save_check_world_frame(arrival) and screenshots and _save_check_world_frame(fresh := shot("arrival", ARRIVAL_CAPTURE_TIMEOUT_S)): arrival = fresh
        native, prepared = native or NativeQAControl(ctx, state["pid"], launched_at=state["launched"]), True
        protection = res["qa_player_protection"] = protect_qa_player(ui_sender, arrival, protected_capture, native=native)
        if protection["status"] != "SENT": return fail_if_live("QA_PLAYER_PROTECTION_UNVERIFIED", status="UNVERIFIED")
        if focus_only:
            res["focus_qa"] = focus_qa(native, state["pid"], st, check=check, cycles=focus_only)
            return stop_run(res["focus_qa"]["reason"])
        from modops_worldqa_startup import await_action_startup_quiet
        last_invalid, papyrus_startup_stamp = {}, (lambda: (m[1], m[0]) if (m := _papyrus_marker(ctx, state["launched"])) else None)
        def ready_for_action_qa(reply):
            ok = (isinstance(reply, dict) and qa_native_ready(reply) and all(reply.get(k) is True for k in ("control_map_present", "movement_controls_enabled", "jump_input_enabled", "sprint_input_enabled", "stamina_valid")) and type(reply.get("first_person")) is bool and type(reply.get("third_person")) is bool and reply["first_person"] != reply["third_person"])
            if not ok and isinstance(reply, dict):
                last_invalid.clear()
                last_invalid.update({k: reply.get(k) for k in ("ok", "ready", "protected", "tutorials_disabled", "bindings_standard", "in_combat", "menu_blocked", "control_map_present", "movement_controls_enabled", "jump_input_enabled", "sprint_input_enabled", "stamina_valid", "first_person", "third_person", "weapon_drawn", "sneaking", "swimming", "staggered", "sitting")})
            return ok
        state["phase"] = "action_startup_quiet"
        res["action_startup_quiet"] = await_action_startup_quiet(read_log_stamp=papyrus_startup_stamp, probe_state=lambda: native.request("state", guard=_native_poll_guard(ui_sender.guard)), valid_state=ready_for_action_qa, guard=ui_sender.guard, health_check=check, passive_focus_return_s=6.0, min_settle_s=4.0, quiet_s=2.0, recover_combat=lambda: native.request("combat_quiet", guard=_native_poll_guard(ui_sender.guard)))
        if last_invalid: res["action_startup_quiet"]["last_invalid_state"] = dict(last_invalid)
        if res["action_startup_quiet"]["status"] != "PASS": return fail_if_live("ACTION_STARTUP_NOT_QUIET", status="UNVERIFIED")
        state["phase"], log_baseline = "actions", action_log_baseline(ctx)
        if baseline_errors := {k: v for k, v in log_baseline.items() if isinstance(v, dict)}: evidence["action_log_baseline_errors"] = baseline_errors
        mark("actions_start")
        actions = {"status": "SKIPPED", "reason": "C1_MODE", "groups": []} if (c1 or tour) and not unified else run_action_qa(ui_sender, native, capture=ui_cap, health_check=check, process_alive=pid_alive, health_and_process=lambda: (check(current_pids=st.skyrim_pids()), _skyrim_pid_alive(state["pid"], st.skyrim_pids)), window_state=win_hung, logs=lambda: action_runtime_logs(ctx, state["launched"], log_baseline), defer_equipment_restore=visual_checks, place_spot=True, pin_camera=True)
        res["actions"] = actions
        mark("actions_end")
        if actions["status"] not in ("PASS", "SKIPPED"): return fail_if_live("ACTION_QA_" + actions["reason"], status="UNVERIFIED")
        if visual_checks:
            import concurrent.futures, functools, modops_actions_extra, modops_models, modops_uiqa, modops_vision
            from modops_uiqa import camera_group_verdict, ui_verdict
            container = []
            def extra_cap(label):
                frame = ui_cap(label)
                if label == "action-activate":  # the container menu stays open for a second frame
                    time.sleep(SAME_SCENE_GAP_S)
                    container[:] = [("action-activate", frame), ("action-activate-2", ui_cap(label + "-2"))]
                return frame
            res["extra_actions"] = modops_actions_extra.run_extra(ui_sender, native, capture=extra_cap, health_check=check, window_state=win_hung)
            if res["reason"] is not None or check(): return
            res["face_discoloration_fix"] = combat_qa.face_fix_check(ctx.profile_dir)
            tune_hz, combat_dwm_hz = (read_json_or(ctx.profile_dir / "modops-tune.json", {}).get("hardware") or {}).get("refresh_hz"), []
            dwm_probe = _fnum(tune_hz) and tune_hz >= 90
            if smoke: res["combat_qa"] = {"status": "SKIPPED_SMOKE", "reason": "SMOKE_PROFILE"}
            else:
                state["phase"] = "combat_qa"
                mark("combat_start")
                if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())
                perf_request("perf_start")
                perf_running = True
                vram.start()
                @contextlib.contextmanager
                def pause_perf():
                    nonlocal perf_running
                    if not perf_running:
                        yield
                        return
                    perf_request("perf_stop")
                    perf_running, body_err = False, None
                    try: yield
                    except BaseException as exc:
                        body_err = exc
                        raise
                    finally:  # the native sampler drops the first 0.4 s after a resume
                        try: perf_request("perf_start")
                        except Exception:
                            if body_err is None: raise
                        finally: perf_running = True
                def combat_cap(label):
                    with pause_perf(): return ui_cap(label)
                res["combat_qa"], perf_running = combat_qa.run_combat(ui_sender, native, capture=combat_cap, health_check=check, window_state=win_hung, perf_pause=pause_perf), False
                mark("combat_end")
                if res["reason"] is not None or check(): return  # already failed
                perf_request("perf_stop")
                if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())
                evidence["world_run_s_at_combat_end"] = round(since(), 1)
                if since() > AUTOSAVE_TIMER_WARN_S: evidence["autosave_timer_warning"] = "world ran past %d s before the walk" % AUTOSAVE_TIMER_WARN_S
            judge_frame = functools.partial(modops_vision.judge, listing=modops_models.detect(profile_dir=ctx.profile_dir))
            cam_groups, bg_sem = {g.get("name"): g for g in actions.get("groups", [])}, threading.Semaphore(5)
            def bg_judge(*a, **kw):
                with bg_sem: return judge_frame(*a, **kw)
            smoke_menu_report_only = ("language",) if smoke or getattr(ctx, "lang", "zh") == "en" else ()  # en: an English menu is the goal
            smoke_ui_flags = {"language_gating": not smoke_menu_report_only, "mcm_gating": not smoke}
            vision_pool = concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix="vision-judge")
            coc_lines = _coc_log_lines(ctx, state["launched"])
            session_end, budget = native_session_deadline(coc_lines, state["launched"]), NativeSessionBudget(native_session_end(coc_lines, state["launched"]))
            menus_deadline = budget.deadline_before(*MENUS_LATER_STEPS)
            evidence.update(native_session_deadline_t=round(session_end - state["launched"], 1), native_session_end_t=round(budget.end - state["launched"], 1), native_menus_deadline_t=round(menus_deadline - state["launched"], 1))
            session_end += VISION_RESULT_TIMEOUT_S  # the game is closed by then: a slow judge costs no session time
            camera_jobs, combat_jobs, menu_vision_queue, menu_jobs, mcm_gating_flag = {}, {}, [], [], not smoke
            submit = lambda fn, *a, **kw: vision_pool.submit(before_native_deadline, session_end, functools.partial(fn, *a, **kw))
            def submit_menu(row, frame, extra, name, ro):
                menu_jobs.append((row, vision_pool.submit(modops_uiqa._recheck_verdict, frame, extra, lambda f: ui_verdict(f, name, judge=bg_judge, profile_dir=ctx.profile_dir, report_only=ro), time_left=lambda: session_end - time.time(), deadline_reason="JUDGE_UI_BUDGET_EXCEEDED", first_key="first_verdict", distinct_extra=True, null_model=True, next_page=row.get("next_page_screenshot"), report_only=ro)))
            def submit_pending_vision():
                if "vision_jobs_submitted" in evidence: return
                vision_jobs["menu"] = submit(ui_verdict, initial_menu_frame, "main_menu", judge=bg_judge, profile_dir=ctx.profile_dir, report_only=smoke_menu_report_only)
                for item in menu_vision_queue: submit_menu(*item)
                combat_res = res.get("combat_qa") if isinstance(res.get("combat_qa"), dict) else {}
                combat_jobs.update({"tpose-" + lbl: submit(combat_qa.judge_tpose, paths, bg_judge, ctx.profile_dir, lbl) for lbl, paths in combat_qa.tpose_frames(combat_res.get("frames")).items()})
                camera_jobs.update({lbl: vision_pool.submit(camera_group_verdict, cam_groups.get(lbl) or {}, judge=bg_judge, profile_dir=ctx.profile_dir, gating=(lbl == modops_uiqa.CAMERA_GATING_GROUP), time_left=lambda: session_end - time.time()) for lbl in sorted(CAMERA_JUDGED_GROUPS, key=lambda l: l != modops_uiqa.CAMERA_GATING_GROUP)})
                combat_jobs.update({"face-" + i["subject"]: submit(judge_face_frames, i.get("paths") or i["path"], bg_judge, ctx.profile_dir) for i in (combat_res.get("faces") or [])})
                combat_jobs.update({"facedetail-" + i["subject"]: submit(combat_qa.judge_face_detail, i["path"], bg_judge, ctx.profile_dir) for i in (combat_res.get("faces") or [])})
                for key, frame in container: health_job(key, frame, "container_loot_hover")
                for i in ({"path": ((cam_groups.get("third_person") or {}).get("screenshot") or {}).get("path")}, *(f for f in combat_res.get("frames") or () if f["label"] == "midswing")): health_job("text-" + Path(i["path"] or "").stem, i, "play_text")
                evidence["vision_jobs_submitted"] = len(camera_jobs) + len(combat_jobs) + len(menu_jobs) + 1
            vision_jobs.update(pool=vision_pool, deadline=session_end, camera=camera_jobs, combat=combat_jobs, menu=None, menu_ui=menu_jobs, mcm_gating=mcm_gating_flag, submit=submit_pending_vision)
            res["ui_qa"] = ({"status": "SKIPPED_DIAGNOSTIC"} if skip_ui_menus else modops_uiqa.run_ui_checks(ui_sender, native, capture=ui_cap, profile_dir=ctx.profile_dir, health_check=check, judge=judge_frame, phase="menus", deadline_s=menus_deadline - budget.clock(), deferred_checks=menu_vision_queue, **smoke_ui_flags))
            if "CLOSE_UNVERIFIED" in res["ui_qa"].get("reason", ""): return fail_if_live("UI_MENU_CLOSE_UNVERIFIED")
        if visual_checks or actions["status"] == "SKIPPED":
            try:
                fg = _native_poll_guard(ui_sender.guard)
                equipment = native.await_state(native.request("equipment_restore", guard=fg), lambda s: s.get("ok") is True and s.get("equipment_restored") is True, guard=fg)
                res["qa_equipment_restore"] = {"status": "VERIFIED", "state": equipment}
            except (NativeQAError, OSError, ValueError) as exc:
                res["qa_equipment_restore"] = {"status": "UNVERIFIED", "error": str(exc)}
                if check(): return
                if (expired := getattr(native, "session_expiry_restore", lambda: None)()) is not None:
                    res["qa_equipment_restore"]["native_session_expired"] = expired
                    return stop_run("QA_NATIVE_SESSION_EXPIRED", status="UNVERIFIED")
                return stop_run("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
        if budget_skip("walk_perf", extra=native_step_cost_s("idle")): return
        mark("walk_start")
        state["phase"] = "walk"
        if visual_checks and not smoke and isinstance(res.get("combat_qa"), dict) and res["combat_qa"].get("groups"):
            if prepare_walk_perf(tune_hz, combat_dwm_hz, perf_request=perf_request, sender=sender, wait=wait, budget=budget, evidence=evidence): return
            if PERF_RESUME_SETTLE_S > 0: time.sleep(PERF_RESUME_SETTLE_S * (3 if subprocess.Popen is _REAL_POPEN else 1))
            perf_request("perf_start")
            perf_running = True
        walk = walk_phase(sender, walk_seconds, walk_check, stamp=since, on_action=lambda name: state.update(walk_action=name), recovery=focus)
        state["walk_action"] = None
        mark("walk_end")
        if perf_running:
            seen = combat_qa.native_perf(perf_request("perf_sample")) or {}
            if (extra := min(PERF_EXTENSION_MAX_S, combat_qa.PERF_MIN_SECONDS + 2 - (seen.get("seconds") or 0))) > 0:
                evidence["perf_extension_s"], spent = round(extra, 1), 0.0
                while spent < extra:
                    if budget is not None and not budget.fits("perf_yaw", extra=native_step_cost_s("walk_post") + native_step_cost_s("idle")):
                        evidence.update(perf_extension_cut_s=round(spent, 1), native_session_budget=list(budget.skipped))
                        break
                    perf_request("yaw_step")
                    if wait(step_s := min(2.0, extra - spent)): return
                    spent += step_s
            perf_final, perf_running = perf_request("perf_stop"), False
            vram.stop()
            import modops_loggates
            fg = modops_loggates.frame_generation_enabled(ctx, state["launched"])
            vram_tot = _try_or(lambda: (__import__("modops_hardware").select_primary_gpu(__import__("modops_hardware").probe_dxgi_adapters()).get("vram_bytes") or 0) >> 20, None, Exception)
            res["perf"] = combat_qa.evaluate_perf(combat_qa.native_perf(perf_final), vram, active=seen or None, frame_generation=fg, vram_total_mib=vram_tot)
            if (vista := run_vista_perf(perf_request, wait, budget, fg, night=lambda: health_job("night", shot("night"), "night_world_hud"))) is None: return
            combat_qa.merge_vista(res["perf"], vista)
            mark("perf_end")
        if vision_jobs: vision_jobs["submit"]()
        res["walk"] = {k: walk[k] for k in ("seconds", "actions", "refused", "status", "log", "interruptions")}
        if walk["failure"]: return
        after_walk = shot("after-walk")
        if screenshots:
            recovery, recovery_failed = recover_after_walk_occlusion(sender, after_walk, shot, walk_check, wait)
            res["walk"]["occlusion_recovery"] = recovery
            if recovery.get("foreground_lost"): res["walk"].update(refused=True, status="NOT_FOREGROUND")
            if recovery_failed: return
        labelled = lambda label: next((s for s in reversed(res["screenshots"]) if s.get("label") == label and s.get("path")), None)
        health_job("after-walk", labelled("after-walk"))
        mark("idle_start")
        sample("idle_start")
        state["phase"] = "idle"
        if wait(idle_seconds): return
        final_world_frame, final_sender_sent = shot("final"), sender.sent
        health_job("final", final_world_frame)
        sample("final")
        mark("idle_end")
        record_coc()
        if act_mode: evidence.setdefault("calibration", {})["window"] = win_hung()
        if (crash := crash_now()) or not pid_alive(): return stop_run("NEW_CRASH_LOG", crash=crash) if crash else stop_run("PROCESS_EXIT")
        res.update(process_alive=True)
        if act_mode: finish_papyrus()
        elif walk["refused"]: finish("NOT_FOREGROUND", error="the walk was skipped: the foreground window was not Skyrim")
        elif WORLD_SIGNAL_CALIBRATED: finish("ALIVE", status="PASS")
        else: finish("WORLD_UNCALIBRATED")
        def stage_common():
            return {"sender": sender, "capture": shot, "wait": wait, "sample": lambda: native_world_sample(native), "alive": pid_alive, "crash_probe": lambda: (crash_now() or {}).get("log"), "finish": finish, "mark": mark, "latest_crash": crash_now}
        if save_check and res["status"] == "PASS" and budget_skip("save_check"): res["save_check"] = dict(res.get("save_check") or {}, status="UNVERIFIED", reason=NATIVE_SESSION_BUDGET)
        if save_check and res["status"] == "PASS":
            state["phase"], res["stage"], load_sample_n = "save_check", "save_check", 0
            def loading_sample():
                nonlocal load_sample_n
                load_sample_n += 1
                return ui_cap(f"save-check-loading-{load_sample_n:02d}", max_w=640, max_b=1_000_000)
            read_save_check_state = lambda: save_native_state_with_focus_recovery(sender, native, focus, check, since)
            def read_pre_save_state():
                fighting = lambda s: isinstance(s, dict) and s.get("in_combat") is True
                def quiet_combat(first):
                    quiet = res["save_check_combat_quiet"] = {"before": first}
                    try: quiet["reply"] = native.request("combat_quiet", guard=_native_poll_guard(ui_sender.guard))
                    except (NativeQAError, OSError, ValueError) as exc:
                        quiet["error"] = str(exc)
                        return first
                    for _ in range(3):
                        time.sleep(1.0)
                        after = read_save_check_state()
                        if not fighting(after): break
                    quiet["after_in_combat"] = after.get("in_combat") if isinstance(after, dict) else None
                    return after
                quieted = fighting(first := read_save_check_state())
                after = quiet_combat(first) if quieted else first
                if quieted and after is first: return first  # combat_quiet failed
                if isinstance(after, dict) and after.get("equipment_restored") is not True:
                    eq = res["save_check_equipment_restore"] = {"before_drawn": after.get("weapon_drawn")}
                    try: after = eq["state"] = native.await_state(native.request("equipment_restore", guard=(fg := _native_poll_guard(ui_sender.guard))), lambda s: s.get("ok") is True and s.get("equipment_restored") is True, guard=fg)
                    except (NativeQAError, OSError, ValueError) as exc: _, after = eq.setdefault("error", str(exc)), read_save_check_state()
                return quiet_combat(after) if fighting(after) and not quieted else after
            _native_world_now = lambda: bool(_try_or(lambda: qa_native_world_observed(read_save_check_state(), state["pid"]), False, (NativeQAError, ForegroundLost, OSError, ValueError)))
            checks = (evidence.get("calibration") or {}).get("checks") or {}
            closed_world_reference = {"source": "world_qa_final", "pid": state["pid"], "frame": final_world_frame, "sent_at_checkpoint": final_sender_sent, "world_qa_passed": res["status"] == "PASS", "walk_checks": {k: (checks.get(k) or {}).get("passed") for k in CONSOLE_REQUIRED_WALK_CHECKS}, "native_world": _native_world_now}
            def one_save_check(cycle_no=1):
                if cycle_no > 1 and budget is not None and not budget.fits("save_check", extra=CAPTURE_TIMEOUT_S): return _unverified(NATIVE_SESSION_BUDGET, timings={})
                ref, ckpt = closed_world_reference if cycle_no == 1 else dict(closed_world_reference, frame=shot(f"save-check-cycle-{cycle_no}-world"), sent_at_checkpoint=sender.sent), history_checkpoint if cycle_no == 1 else ({} if history_checkpoint is not None else None)
                outcome = run_save_load_check(ctx, sender, state["pid"], health_check=check, process_alive=pid_alive, window_state=win_hung, capture=shot, cpu_seconds=lambda: st._process_cpu_seconds(state["pid"]), load_frame=loading_sample,
                    closed_world_reference=ref, run_dir=run_dir, launched_at=state["launched"], pre_save_state=read_pre_save_state, pre_save_restored=False,
                    post_load_state=read_save_check_state, history_checkpoint=ckpt, second_attempt_fits=None if budget is None else (lambda: budget.fits("save_check")))
                if save_check_cycles > 1 and history_checkpoint is not None and ckpt:
                    if ckpt is not history_checkpoint:
                        history_checkpoint.clear()
                        history_checkpoint.update(ckpt)
                    res["save_check_history_command"] = (outcome.get("commands") or {}).get("save") or {}
                return outcome
            outcome, cycle_records = run_save_check_cycles(one_save_check, save_check_cycles)
            if save_check_cycles > 1: res["save_check_cycles"] = cycle_records
            res["save_check"] = outcome
            if outcome["status"] != "PASS" and res["status"] != "CRASH":
                if outcome["reason"] == NATIVE_SESSION_BUDGET:
                    evidence["native_session_budget"] = list(budget.skipped)
                    finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED")
                else: finish("SAVE_CHECK_" + outcome["reason"], status="UNVERIFIED")
        if c1 and res["status"] == "PASS":
            import modops_c1, modops_loggates
            state["phase"] = "c1"
            if run_c1_stage(res, evidence, cfg=modops_c1.load_config(), fg=modops_loggates.frame_generation_enabled(ctx, state["launched"]), perf_request=perf_request, budget=budget, native=native if unified else None, **stage_common()): return
            if isinstance(res.get("c1"), dict) and not res["c1"].get("fg") and modops_loggates.frame_generation_enabled(ctx, state["launched"]): res["c1"]["fg"] = True
        if tour and res["status"] in ("PASS", "PASS_UNATTENDED"):
            state["phase"] = "tour"
            if __import__("modops_tour").run_stage(tour, native=native, view=ui_cap, stability=st, **stage_common()): return check()
        if visual_checks and res["status"] == "PASS" and isinstance(res.get("ui_qa"), dict) and res["ui_qa"].get("phase") == "menus":
            if budget_skip("mcm_min", extra=native_step_cost_s("visits") + native_step_cost_s("menu_close")): res["mcm_skipped"] = _unverified(NATIVE_SESSION_BUDGET)
            else:
                state["phase"] = "mcm_ui"
                refused = [row["name"] for row, fut in menu_jobs if row["name"] in (*modops_uiqa.DIRECT, "crafting") and fut.done() and not fut.exception() and fut.result().get("status") != "PASS"]
                mcm_ui = modops_uiqa.run_ui_checks(ui_sender, native, capture=ui_cap, profile_dir=ctx.profile_dir, health_check=check, judge=judge_frame, phase="mcm", deadline_s=budget.deadline_before("visits", "menu_close") - budget.clock(), deferred_checks=(mcm_queue := []), again=refused, **smoke_ui_flags)
                for item in mcm_queue: submit_menu(*item)  # submit_pending_vision already ran
                res["ui_qa"] = modops_uiqa.merge_ui_results(res["ui_qa"], mcm_ui)
                if "CLOSE_UNVERIFIED" in mcm_ui.get("reason", ""): return fail_if_live("UI_MENU_CLOSE_UNVERIFIED")
        health_job("text-after-load", labelled("save-check-after-load"), "play_text")
        if visual_checks: prove("combat_qa.")  # the pictures are judged later, the fights are over
        if (gated := visual_checks and res["status"] == "PASS") and not smoke and (gate_reason := combat_qa.world_gate(res)): finish(gate_reason, status="UNVERIFIED")
        if visits_due(visual_checks, smoke, screenshots, gated):  # a failed world gate still gets its visits
            state["phase"] = "visits"
            if res["status"] != "PASS": gate_reasons.append(res["reason"])
            def visit_recover():
                if focus is None: return False
                back = focus.wait(check=check, limit_s=FOCUS_RETURN_S, stamp=since, phase="visits")
                return back.get("back") is True and not back.get("failure")
            if run_visits_stage(res, evidence, since_launch=since, recover_focus=visit_recover, visit_fits=None if budget is None else (lambda _spec: budget.fits("visit")), **stage_common()):
                if budget is not None and budget.skipped: evidence["native_session_budget"] = list(budget.skipped)
                visits_failed = NATIVE_SESSION_BUDGET not in (res.get("reason"), *res.get("secondary_reasons", ()))
                return
            health_job("visit-whiterun", labelled("visit-dungeon-save-check-coc-console-before"), "city_world_hud")
            for key in ("visit-dungeon", "visit-dungeon-2"): health_job(key, labelled(key.replace("dungeon", "dungeon-arrival")), "dungeon_world_hud")
        if visual_checks and screenshots and not smoke:
            state["phase"] = "focus"
            res["focus_qa"] = focus_qa(native, state["pid"], st, check=check)
            if res["focus_qa"]["status"] == "FAIL": return fail_if_live(res["focus_qa"]["reason"])
        # Full native restore after the save-check and the MCM pages (T22).
        do_restore = lambda extra=(): _try_or(lambda: native.restore(alive=pid_alive), None, (NativeQAError, OSError, ValueError, *extra), lambda exc: {"status": "UNVERIFIED", "error": str(exc)})
        restored = do_restore()
        res["qa_player_restore"], native_restored = restored, True
        if restored["status"] != "VERIFIED": return fail_if_live("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
        if new_game and res["status"] in ("PASS", "PASS_UNATTENDED") and pid_alive():
            state["phase"] = "main_menu_return"
            mark("main_menu_return_start")
            menu_sig = lambda: sum("event=QA_MENU_OPEN_EVENT" in ln for ln in _coc_log_lines(ctx, state["launched"]))
            menu_ret = lambda: return_to_main_menu(
                ui_sender, native, pid=state["pid"], process_alive=pid_alive,
                health_check=check, capture=ui_cap, menu_signal=menu_sig)
            mm = res["main_menu_return"] = menu_ret()
            mark("main_menu_return_end")
            if mm["status"] != "PASS":
                return fail_if_live("MAIN_MENU_RETURN_" + str(mm.get("reason") or "FAILED"), status="UNVERIFIED")
            state["phase"] = "new_game"
            mark("new_game_start")
            ng_cfg = dict(new_game) if isinstance(new_game, dict) else {}
            ng = res["new_game_e3"] = run_new_game_stage(
                ng_cfg.get("spec") or ng_cfg, pid=state["pid"],
                saves_dir=ng_cfg.get("saves_dir") or __import__("modops_newgame").resolve_saves_dir(ctx),
                active=ng_cfg.get("active") or (), refs=ng_cfg.get("refs") or {},
                sender=ng_cfg.get("sender") or ui_sender, native=native,
                process_alive=pid_alive, health_check=check, capture=ui_cap, return_to_menu=menu_ret,
                read_skse_log=ng_cfg.get("read_skse_log") or (
                    lambda: (Path(ctx.ini) / "SKSE" / "skse64.log").read_text(encoding="utf-8", errors="replace")),
                judge=ng_cfg.get("judge"), on_hook=ng_cfg.get("on_hook"))
            mark("new_game_end")
            if ng.get("status") != "PASS":
                return fail_if_live("NEW_GAME_" + str(ng.get("reason") or ng.get("status")), status="UNVERIFIED")
        if unified or new_game:
            res["single_launch"] = {
                "schema": "modops.single-launch.v1", "pid": state["pid"], "launch_count": 1,
                "relaunches": 0, "in_process_menu_return": bool(res.get("main_menu_return")),
                "stages": [k for k in ("actions", "combat_qa", "ui_qa", "perf", "save_check", "c1", "visits", "new_game_e3") if k in res],
            }
        require_desktop_lease("worldqa_complete")
    except DesktopLeaseError as exc: finish("DESKTOP_LEASE_LOST", error=str(exc))
    except DRIVER_ERRORS as exc: finish("QA_DRIVER_UNVERIFIED", error=_err(exc), crash=crash_now())
    finally:
        if native is not None:
            if prepared and not native_restored: res["qa_player_restore"] = _try_or(lambda: native.restore(alive=pid_alive), None, (NativeQAError, DesktopLeaseError, OSError, ValueError), lambda exc: {"status": "UNVERIFIED", "error": str(exc)})
            if isinstance(getattr(native, "receipts", None), list): evidence["qa_native_control"] = list(native.receipts)
            if prepared and res["status"] != "CRASH" and native.reply_timeouts and pid_alive() and _try_or(lambda: native.request("state", timeout=10.0), None, (NativeQAError, DesktopLeaseError, OSError, ValueError)) is None and pid_alive():
                evidence["freeze"] = _try_or(lambda: stall_evidence(ctx, st, state["pid"], state["launched"]), None, DRIVER_ERRORS)  # the plugin's own thread still answers, the game's does not
                culprit = _try_or(lambda: freeze_culprit(ctx, evidence["freeze"]), None, Exception)
                finish("GAME_FROZEN", **({"status": "CRASH", "dlls": [culprit[0]], "frozen_mod": culprit[1]} if culprit else {}))
            if (prepared and res["qa_player_restore"]["status"] == "UNVERIFIED" and res["status"] != "CRASH" and res["reason"] not in ("IN_GAME_MESSAGE_BOX", "DESKTOP_LEASE_LOST") and not visits_failed):
                if res["status"] != "PASS" and res["reason"] not in (None, NATIVE_SESSION_BUDGET): res["secondary_reasons"] = [*res.get("secondary_reasons", []), "QA_PLAYER_RESTORE_UNVERIFIED"]
                else: finish("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
        if watch_exit := state.get("exit_watch"):
            res["process_exit"] = _try_or(lambda: watch_exit.report(res.get("crash") or crash_now(), lambda: win_hung().get("hung") is True), None, Exception)
            _try_or(watch_exit.close, None, Exception)
        with contextlib.suppress(Exception): vram.stop()
        evidence["focus_incidents"] = list(focus.events) if focus is not None else []
        if advisor is not None: advisor.stop()
        if state["watch"]: evidence["papyrus"] = state["watch"].evidence()
        if "coc_on_load" in evidence: evidence["coc_on_load"].update(log_tail=coc_log_tail(ctx, state["launched"]), qa_events=qa_coc_events(ctx, state["launched"]), input_trace=qa_input_trace(ctx, state["launched"]))
        try:
            try:
                if owned_game is not None: owned_game.stop()
                elif mo2 is not None and not managed: st.stop_owned_skyrim(orig_pids)
            except DRIVER_ERRORS as exc: evidence["cleanup_error"] = f"stop_owned_skyrim: {type(exc).__name__}: {exc}"
            finally:
                if owned_game is not None: owned_game.close()
                if mo2 is not None and mo2.poll() is None:
                    mo2.terminate()
                    _try_or(lambda: mo2.wait(timeout=10), None, subprocess.TimeoutExpired, lambda _: mo2.kill())
            if mo2 is not None and (managed or getattr(ctx, "_go_launch_budget", None) is not None):
                try:
                    closure = await_go_skyrim_close(ctx, st, orig_pids, launched_pid=state["pid"], **({"managed": True} if managed else {}))
                    res["game_closed"], evidence["cleanup_wait"] = closure["game_closed"], {"polls": closure["polls"], "seconds": closure["wait_seconds"]}
                    if closure["late_game_pids"]: evidence["late_game_pids"] = closure["late_game_pids"]
                    for err in closure["errors"]: evidence.setdefault("cleanup_error", err)
                    if not closure["game_closed"]:
                        if managed:
                            evidence["recovery_required_pids"] = closure["remaining_pids"]
                            if res["status"] != "CRASH": finish("QA_CLEANUP_UNVERIFIED")
                        evidence.setdefault("cleanup_error", "Skyrim still running: " + repr(closure["remaining_pids"]))
                except DRIVER_ERRORS as exc:
                    res["game_closed"] = False
                    evidence.setdefault("cleanup_error", "game closure unverified: " + type(exc).__name__)
            if native is not None and (errors := native.cleanup()):
                evidence["native_cleanup_errors"] = errors
                if res["status"] != "CRASH": finish("QA_NATIVE_CLEANUP_UNVERIFIED", status="UNVERIFIED")
        finally:  # the game is closed: judging the last screenshots costs no idle game time
            leave_qa()  # judging takes minutes, and the owner may open MO2 meanwhile
            def _resume_vram():
                import modops_hostlock as _hl
                if not _hl._under_test() and _hl.basalt_resume_path().is_file() and not _hl.skyrim_live():
                    return _hl.resume_llm_servers(timeout=45)
                return None
            if (vram_res := _try_or(_resume_vram, None, Exception, lambda exc: {"ok": False, "reason": _err(exc)})) is not None:
                evidence["vram_handoff_resume"] = vram_res
            _try_or(settle_vision, None, Exception, lambda exc: evidence.update(vision_settle_error=_err(exc)))
            if gated: visual_gate()
            if advisor is not None:
                advisor.join(ADVISOR_JOIN)
                res["advisor"] = advisor.evidence()
        if weak := [f"{k}={v.get('status')}" for k, v in (res.get("combat_vision") or {}).items() if v.get("status") != "PASS"] + [f"{r['name']}=DRAW_RECOVERED" for r in (res.get("combat_qa") or {}).get("groups") or () if r.get("draw_recovered")]: print("[world] WARNING: combat and face checks without a clean PASS: " + ", ".join(weak))
        if visual_checks and native_restored:
            camera_warnings = modops_uiqa.camera_gate(res.get("camera_qa"))[1]
            if not res.get("camera_qa") or any(_no_backend_verdict(v) for v in res["camera_qa"].values()): camera_warnings.insert(0, _unverified("VISION_BACKEND_UNAVAILABLE", group="camera_coverage"))
            if camera_warnings:
                res["camera_warnings"] = camera_warnings
                print("[world] WARNING: report-only camera verdicts: " + ", ".join(f"{w['group']}={w['status']}" for w in camera_warnings))
        with contextlib.suppress(Exception): _awake.close()
        if blocking := visual_blocking_defects(res, gate_language="profile_size" not in evidence and getattr(ctx, "lang", "zh") != "en"):
            res["blocking_defects"], codes = blocking, ", ".join(f"{b['code']} -> {b['repair']}" for b in blocking)
            print("[world] visual defects: " + codes)
            if res["status"] == "PASS": finish("VISUAL_DEFECT_CONFIRMED", status="UNVERIFIED", error=codes)
        notices, doubted = res["screen_notices"], res["doubted_notices"] = screen_notices(res.get("mod_health") or {})
        if doubted: print("[world] 畫面上可能有錯誤訊息，看不清楚：" + " | ".join(doubted))
        if notices: print("[world] 遊戲畫面出現錯誤訊息：" + " | ".join(notices))
        if notices and res["status"] == "PASS": finish("ERROR_NOTICE_ON_SCREEN", status="UNVERIFIED", error=" | ".join(notices))
        _apply_log_gates(ctx, res, state["launched"], finish)
def live_world_probe(ctx, *, walk_seconds=WALK_SECONDS, idle_seconds=IDLE_SECONDS, screenshots=True, review=False, advisor_client=None, holder=None, save_check=False, visual_checks=False, c1=False, tour=None, menu_only=False, focus_only=0, new_game=None, unified=False, auto_repair=False):
    import modops, modops_audit
    try: cycles, skip_menus = diagnostic_knobs(ctx)
    except ValueError as exc: return dict(_base_result(), reason="QA_DIAGNOSTIC_SETTING_INVALID", stage="setup", error=str(exc))
    if diagnostic := cycles != 1 or skip_menus: print(f"[world] DIAGNOSTIC run: save_check_cycles={cycles} skip_ui_menus={skip_menus}")
    st, profile = _stability(), Path(ctx.profile_dir)
    run_dir, res = profile / "modops-worldqa" / dt.datetime.now().strftime("%Y%m%d-%H%M%S"), _base_result()
    if save_check: res["save_check"] = _unverified("WORLD_QA_NOT_YET_PASS", save_path=None, size=0, timings={}, screenshot_after_load=None)
    if holder is not None: holder["res"] = res
    res["evidence_dir"] = str(run_dir)
    mo2_look = lambda: _try_or(lambda: ("MO2_ALREADY_RUNNING", MO2_OPEN) if mo2_running() else None, None, DRIVER_ERRORS, lambda exc: ("QA_DRIVER_UNVERIFIED", _err(exc)))
    if not (mo2_err := mo2_look()): (modops.game_launch_claim(None), mo2_err := mo2_look())  # waits, maybe for hours, for the GPU before the profile enters its QA state; claims no launch
    if mo2_err: return dict(res, reason=mo2_err[0], stage="setup", error=mo2_err[1])
    restore_stale_overrides(profile)
    res["state_hash"] = modops_audit.receipt_state_hash(profile.parents[1], profile.name)  # the installed set this run tests
    original_profile = {name: (profile / name).read_bytes() if (profile / name).is_file() else None for name in PROFILE_INIS + PROFILE_LISTS}
    def restored(): return all(((profile / name).read_bytes() if (profile / name).is_file() else None) == orig and not any(_sidecars(profile / name)[i].exists() for i in (0, 1)) for name, orig in original_profile.items())
    try:
        with contextlib.ExitStack() as stack:
            def leave_qa():
                res["crash"] = crash_mod_report(ctx, res.get("crash"))  # while the QA mod is still in the list
                stack.close()
                res["profile_restored"] = _try_or(restored, False)
            try:
                stack.callback(close_empty_terminals, empty_terminals())
                stack.enter_context(SessionSaves(ctx, res["evidence"]))
                for name, settings in ini_overrides().items():
                    if new_game and name == "SkyrimPrefs.ini":
                        settings = {**settings, **__import__("modops_newgame").ini_overrides().get("SkyrimPrefs.ini", {})}
                    stack.enter_context(ProfileIni(profile / name, settings))
                res["evidence"]["coc_on_load"] = ensure_qa_mod(ctx)
                for item in (ProfileFile(profile / "plugins.txt"), ConsoleHistory(Path(ctx.ini) / "SkyrimConsoleHistory.txt")): stack.enter_context(item)
                stack.enter_context(QaModList(profile / "modlist.txt", [COC_MOD], disable=(LEGACY_COC_MOD,)))
            except RestoreFailed: raise
            except QaToolError as exc: res.update(reason="QA_TOOL_REFUSED", stage="setup", error=str(exc))
            except DRIVER_ERRORS as exc: res.update(reason="QA_DRIVER_UNVERIFIED", stage="setup", error=_err(exc))
            else:
                try: history = _qa_history_snapshot(ctx) if save_check else None
                except OSError as exc:
                    res.update(reason="QA_SAVE_HISTORY_UNVERIFIED", stage="setup", error=str(exc))
                    return res
                observed_history, launch_before_run = {}, time.time()
                _run(ctx, st, res, walk_seconds=walk_seconds, idle_seconds=idle_seconds, screenshots=screenshots, run_dir=run_dir, advisor=LiveAdvisor(advisor_client) if review and screenshots else None, save_check=save_check, history_checkpoint=observed_history if save_check else None, visual_checks=visual_checks, save_check_cycles=cycles, skip_ui_menus=skip_menus, leave_qa=leave_qa, c1=c1, tour=tour, menu_only=menu_only, focus_only=focus_only, new_game=new_game, unified=unified, auto_repair=auto_repair)
                if history is not None:
                    cmd = res.get("save_check_history_command") or res.get("save_check", {}).get("commands", {}).get("save") or {}
                    try: res["evidence"]["save_history"] = _restore_qa_history(history, observed_history, game_closed=res["game_closed"], save_command=cmd, run_dir=run_dir)
                    except (DesktopLeaseError, OSError) as exc:
                        res["evidence"]["save_history"] = {"status": "UNVERIFIED", "error": str(exc)}
                        if res["status"] == "PASS": res.update(status="UNVERIFIED", reason="QA_SAVE_HISTORY_UNVERIFIED", verified=False)
                if diagnostic:
                    res["diagnostic"] = {"save_check_cycles": cycles, "skip_ui_menus": skip_menus, "original_status": res.get("status"), "original_reason": res.get("reason")}
                    if res.get("status") == "PASS": res.update(status="UNVERIFIED", reason="DIAGNOSTIC_RUN", verified=False)
                if res.get("status") == "CRASH" or res.get("reason") in ("KDATALOADED_STALL", "SKSE_MESSAGE_STALL", "MAIN_MENU_TIMEOUT"):
                    import modops_autodebug
                    start = res.get("evidence", {}).get("launched_at")
                    ts = dt.datetime.fromisoformat(start).timestamp() if start else launch_before_run
                    stall = res.get("stall")
                    s_dll = stall.get("plugin") or stall.get("dll") if isinstance(stall, dict) else (
                        stall if isinstance(stall, str) and stall.lower().endswith(".dll") else None)
                    d_dlls = list(dict.fromkeys([*(res.get("dlls") or ()), *([s_dll] if s_dll else ())]))
                    kw = {"crash_mapping": res.get("crash")}
                    if d_dlls: kw["dialog_dlls"] = d_dlls
                    if res.get("dialog_text"): kw["dialog_text"] = res["dialog_text"]
                    try: res["triage"] = modops_autodebug.collect(ctx, ts, **kw)
                    except TypeError: res["triage"] = modops_autodebug.collect(ctx, ts, **{k: v for k, v in kw.items() if k != "dialog_text"})
                    res["probable_mod"] = res.get("frozen_mod") or res["triage"]["probable_mod"]
    finally:
        res["profile_restored"] = res["profile_restored"] or _try_or(restored, False, OSError, lambda exc: res["evidence"].update(restore_verification_error=str(exc)) or False)  # proven when the game closed; later writes are the owner's
        if res["status"] == "PASS" and res["evidence"].get("session_saves", {}).get("lost"): res.update(status="UNVERIFIED", reason="OWNER_SAVE_NOT_RESTORED", verified=False)
        res["crash"] = crash_mod_report(ctx, res.get("crash"))
        if (res.get("crash") or {}).get("log"): res["crash_diagnosis"] = __import__("modops_loggates").diagnose_crash_log(res["crash"]["log"])
        if (unified or auto_repair) and res.get("stage") != "setup":
            do_apply = bool(auto_repair) and res.get("status") not in ("PASS", "PASS_UNATTENDED")
            rep = dispatch_auto_repairs(ctx, res, tour_receipt=_tour_receipt_for_diag(ctx, tour), apply=do_apply)
            res["diagnosis"], res["auto_repair"] = rep["diagnosis"], rep
    return res
def attempt_chain(result): return ", ".join(f"{a['mode']}: {a['reason']}" for a in result.get("attempts", []))
def crash_message(world):
    mapping = (world.get("crash") or {}).get("mapping") or {}
    mod = mapping.get("probable_mod") or world.get("probable_mod")
    culprit, parts = "unknown" if not mod or mod == "unknown" else mod + (" (stack-scan frame)" if mapping.get("stack_source") == "S" else ""), [f"in-world QA crashed ({world['reason']})"]
    if world.get("dlls"): parts.append("error dialog names " + ", ".join(world["dlls"]))
    if world.get("dialog_text"): parts.append("dialog text: " + str(world["dialog_text"]).replace("\n", " | ")[:300])
    parts.append(f"probable mod: {culprit}")
    return "; ".join(parts) + "; see modops-world.json and modops-worldqa/"
def prune_runs(profile_dir, keep):
    import modops_lean
    victims, _ = modops_lean.qa_run_victims(Path(profile_dir) / "modops-worldqa", keep)
    for old in victims: shutil.rmtree(old, ignore_errors=True)
    return [p.name for p in victims]
PROVEN = "modops-world-proven.json"
def judged_rows(res):
    """(name, row) of everything a session judges one by one."""
    yield from ((f"{key}.{name}", row) for key in ("camera_qa", "combat_vision", "mod_health") for name, row in (res.get(key) or {}).items())
    yield from (("ui_qa." + str(c.get("name")), c) for c in (res.get("ui_qa") or {}).get("checks") or ())
    yield from (("combat_qa." + g["name"], g) for g in (res.get("combat_qa") or {}).get("groups") or ())
    yield from ((key, res[key]) for key in ("main_menu_qa", "focus_qa") if isinstance(res.get(key), dict))
def carry_proofs(profile_dir, key, res, part=""):
    """What passed with this very list stays proven until the list changes, so a doubt of today does not undo it. A FAIL is never covered: it takes the proof away."""
    import modops_combat_qa, modops_uiqa
    old = read_json_or(path := Path(profile_dir) / PROVEN, {})
    known, carried = dict(old["rows"]) if old.get("list") == key and isinstance(old.get("rows"), dict) else {}, []
    for name, row in judged_rows(res):
        if not isinstance(row, dict) or not name.startswith(part) or row.get("reason") == "PROVEN_EARLIER": continue
        if row.get("status") == "PASS": known[name] = time.time()
        elif row.get("status") == "FAIL": known.pop(name, None)
        elif row.get("status") == "UNVERIFIED" and name in known: carried.append(name), row.update(status="PASS", doubt=row.get("reason") or (row.get("verdict") or {}).get("reason"), reason="PROVEN_EARLIER", proven_at=known[name])
    write_json(path, {"list": key, "rows": known})
    if any(n.startswith("ui_qa.") for n in carried): modops_uiqa.finalize_ui_result(res["ui_qa"])
    if any(n.startswith("combat_qa.") for n in carried): modops_combat_qa.add_up(res["combat_qa"])
    return carried
TOOL_FLAKES = re.compile(r"ACTION_QA_(?:NATIVE_\w+|JUMP_NOT_OBSERVED)|SAVE_CHECK_(?:(?:SAVE|LOAD)_INPUT_CONSOLE|PRE_SAVE_STATE)_\w+|QA_PLAYER_RESTORE_UNVERIFIED|COMBAT_QA_COMBAT_ROW_(?:\w+NativeQAError:NATIVE_\w+|SHOUT_CAST_SHOUT_NOT_CAST_NO_EVIDENCE)")
def seen_defects(res):
    """What the session saw go wrong in the game, whatever ended it: a second run must never cover this up."""
    rows = [(f"{key}.{name}", row) for key in ("camera_qa", "combat_vision", "mod_health") for name, row in (res.get(key) or {}).items()] + [(key, res.get(key)) for key in ("main_menu_qa", "perf")]
    rows += [("ui_qa." + str(c.get("name")), c) for c in (res.get("ui_qa") or {}).get("checks") or ()] + [("combat_qa." + g["name"], g) for g in (res.get("combat_qa") or {}).get("groups") or () if not TOOL_FLAKES.fullmatch(f"COMBAT_QA_COMBAT_ROW_{g['name'].upper()}_{g.get('reason')}")]
    return [name for name, row in rows if (row or {}).get("status") == "FAIL"] + [str(b) for b in (res.get("log_gates") or {}).get("blockers") or ()] + list(res.get("screen_notices") or ()) + [b["code"] for b in res.get("blocking_defects") or ()] + ["game_" + c for c in ("hang", "crash") if (res.get("process_exit") or {}).get("classification") == c]
def freeze_culprit(ctx, freeze):
    """(DLL, mod) of the one plugin whose log ends with an error of the moment the game froze, or None."""
    import modops_autodebug
    owners = modops_autodebug._providers(ctx)
    named = {(dll, owners[dll]) for row in (freeze or {}).get("recent_logs") or () if re.search(r"(?i)\[(?:e|error|critical|fatal)\]", str(row.get("last_line"))) and (dll := Path(row["name"]).stem.casefold() + ".dll") in owners}
    return named.pop() if len(named) == 1 else None
def empty_terminals():
    """Windows Terminal keeps an empty window, named after itself, of every console program that ends at once, the loader of SKSE too."""
    st, found = _stability(), set()
    st._enum_windows(lambda u, hwnd: st._hwnd_text(u, hwnd, "GetClassNameW", 64) == "CASCADIA_HOSTING_WINDOW_CLASS" and st._hwnd_text(u, hwnd, "GetWindowTextW", 64) == "Terminal" and found.add(hwnd) or None)  # False would end the search
    return found
def close_empty_terminals(known):
    for hwnd in empty_terminals() - known: wapi(_stability()._u32(), "PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)(hwnd, 0x10, 0, 0)
def taskbar_front(st, pid, sleep=time.sleep):
    """The taskbar takes the focus from the game, as the window of a scheduled task does. (A console would do too, but Windows Terminal keeps an empty window of each one that ends quickly.)"""
    st.require_desktop_lease("focus_test")
    u = st._u32()
    for _ in range(4):
        for flags in (0, 2): u.keybd_event(0x12, 0, flags, 0)  # a tap on Alt lets this process change the front window
        u.SetForegroundWindow(u.FindWindowW("Shell_TrayWnd", None))
        if any(st._window_pid(st._foreground_hwnd()) != pid or sleep(0.05) for _ in range(10)): return True
    return False
def focus_qa(native, pid, st, *, check, cycles=6, away_s=(0.5, 0.1, 2.0), back_s=1.5, steal=taskbar_front, sleep=time.sleep):
    """Another window takes the focus and gives it back: a frame generation mod once never showed a picture again after half a second."""
    moved, seen = 0, []
    for n in range(cycles):
        if failure := check(): return _unverified("GAME_HEALTH", failure=str(failure), cycle=n)
        took = steal(st, pid)
        sleep(away_s[n % len(away_s)])
        back, why = st._foreground_skyrim(pid, allow_alt=True)
        seen.append([bool(took), bool(back), why])
        sleep(back_s)
        try: native.request("state", timeout=12.0)
        except (NativeQAError, OSError, ValueError) as exc: return {"status": "FAIL", "reason": "FOCUS_LOSS_FREEZES_THE_GAME", "error": str(exc), "cycle": n + 1}
        moved += took and back
        if not moved and not back and why and any(k in str(why).lower() for k in ("refusing", "lease", "changed")): break
    return {"status": "PASS", "reason": "FOCUS_LOSS_SURVIVED", "cycles": moved, "took_and_back": seen} if moved else _unverified("FOCUS_NOT_MOVED", took_and_back=seen)
def _early_menu_stall_actionable(ctx, stall, *, now_wall=None):
    """Allow 60s pre-menu fast-break only for pre-kDataLoaded hangs (types 0..7 or SkyLine) when CommunityShaders.log is idle."""
    if not isinstance(stall, dict): return False
    mtype = stall.get("message_type")
    pre_data = (isinstance(mtype, int) and not isinstance(mtype, bool) and 0 <= mtype < 8) or (
        stall.get("source") == "SkyLine.log" and mtype != 8)
    if not pre_data: return False
    cs_log = Path(ctx.ini) / "SKSE" / "CommunityShaders.log"
    try: cs_m = cs_log.stat().st_mtime
    except OSError: cs_m = None
    return cs_m is None or (time.time() if now_wall is None else now_wall) - cs_m >= 60.0
def relaunch_reason(res):
    """The QA tool failed, not the game: no crash, no visual or world defect, game closed."""
    s = res.get("stall")
    det_stall = isinstance(s, dict) and (s.get("message_type") in range(0, 8) or s.get("source") == "SkyLine.log")
    reasons = [str(res.get("reason")), *res.get("secondary_reasons", ())]
    stall = res.get("reason") == "KDATALOADED_STALL" and res.get("keys_sent") == 0 and not det_stall
    flaky = res.get("status") == "UNVERIFIED" and all(TOOL_FLAKES.fullmatch(r) for r in reasons)
    if (tool := (stall or flaky) and not res.get("crash") and res.get("game_closed") is True) and (defects := seen_defects(res)): print("[world] 不重試：這次已經看到問題：" + "、".join(defects[:6]))
    return reasons[0] if tool and not defects else None
def world_qa(ctx, **kwargs):
    import modops
    prune_runs(ctx.profile_dir, modops.KEEP_BACKUPS)
    attempts, aborted, res, probe = [], None, None, {}
    try:
        modops.game_save_backup(ctx)
        res = live_world_probe(ctx, holder=probe, **kwargs)
        attempts.append({"mode": COC_TOOL, **{k: res[k] for k in ("status", "reason", "evidence")}})
        budget = getattr(ctx, "_go_launch_budget", None)
        if budget and (why := relaunch_reason(res)) and _try_or(lambda: (budget.allow_retry(why, res.get("stall")), True)[1], False, modops.ModopsError):
            attempts[-1] = {"mode": COC_TOOL, **res}  # everything the first session saw stays in the receipt
            print(f"[world] {why}{' at ' + str(res['stall'].get('plugin')) if res.get('stall') else ''}: no crash; one relaunch")
            res, probe = None, {}
            res = live_world_probe(ctx, holder=probe, **kwargs)
            attempts.append({"mode": COC_TOOL, **{k: res[k] for k in ("status", "reason", "evidence")}})
            if res["status"] == "PASS": res["retried"] = f"重試後通過（第一次：{why}）"
            print("[world] " + res.get("retried", "重試後仍未通過：" + str(res["reason"])))
    except BaseException as exc:
        aborted = _err(exc)
        raise
    finally:
        out = res if res is not None else (probe["res"] if "res" in probe else _base_result())
        out["attempts"] = attempts
        __import__("modops_mcm").note_menus(ctx, ended=True)
        if aborted: out.update(run_status=out["status"], status="UNVERIFIED", aborted=aborted)
        try:
            path = Path(ctx.profile_dir) / "modops-world.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
            if run_ref := out.get("evidence_dir"):
                run_dir, expected_root = Path(run_ref), Path(ctx.profile_dir) / "modops-worldqa"
                _must(run_dir.parent.resolve() == expected_root.resolve() and bool(re.fullmatch(r"\d{8}-\d{6}", run_dir.name)) and not run_dir.is_symlink(), "untrusted world-QA run report directory", OSError)
                run_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, run_dir / "modops-world.json")
        except OSError:
            if not aborted: raise
    return out
SESSION_STATES = (
    "INIT", "BOOTING", "MAIN_MENU", "IN_WORLD", "RETURNING_TO_MENU", "NEW_GAME",
    "RELOAD_VERIFY", "CLOSING", "DIAGNOSING", "DONE", "CRASHED", "RECOVERED", "FAILED",
)
_NG_KEY_MAP = {"enter": "Enter", "escape": "Escape", "space": "Space", "up": "Up", "down": "Down",
    "left": "Left", "right": "Right", "tab": "Tab", "grave": "Grave", "period": "Period"}
_TRANSITION_MENUS = frozenset(("Loading Menu", "Fader Menu", "RaceSex Menu", "Journal Menu", "MessageBoxMenu", "Console"))
class _NewGameSenderAdapter:
    def __init__(self, sender): self._s, self.closes = sender, getattr(sender, "closes", lambda: 0)
    def send(self, pid, key):
        return self._s.send(pid, key) if callable(getattr(self._s, "send", None)) else self._s.key(_NG_KEY_MAP.get(key.lower(), key.upper()))
def _tour_receipt_for_diag(ctx, tour):
    if not isinstance(tour, dict): return None
    if isinstance(tour.get("stops"), dict): return tour
    import modops_tour as mt
    raw_set = tour.get("settings")
    return {"stops": tour["rows"] if isinstance(tour.get("rows"), dict) else {},
        "settings": mt.settings(ctx, raw_set) if isinstance(raw_set, dict) else (raw_set if isinstance(raw_set, list) else []),
        "endurance": mt.endurance(tour["laps"]) if len(tour.get("laps") or ()) > 1 else (tour.get("endurance") or {})}
def _is_main_menu_state(reply, frame=None, *, menu_opened=False):
    if isinstance(reply, dict):
        menus = set(reply.get("open_menus") or ())
        if reply.get("main_menu_open") is True or "Main Menu" in menus: return True
        if reply.get("ready") is True or (menus & _TRANSITION_MENUS): return False
        if menu_opened and reply.get("ready") is False and not reply.get("cell_form_id") and not reply.get("journal_menu_open"): return True
    return frame is not None and menu_stall_visual_proof(frame)["state"] == "MAIN_MENU"
def return_to_main_menu(sender, native, *, pid, process_alive, health_check, capture=None,
                        sleep=time.sleep, clock=time.monotonic, timeout_s=30.0, menu_signal=None):
    started, steps, method = clock(), [], "none"
    out = lambda s, r, m=None, **kw: {"status": s, "reason": r, "method": m or method, "pid": pid,
        "relaunched": False, "elapsed_s": round(max(0.0, clock() - started), 2), "steps": steps, **kw}
    if not process_alive(): return out("FAIL", "PROCESS_NOT_ALIVE")
    if health_check(): return out("FAIL", "HEALTH_CHECK_FAILED")
    req = lambda c, t=2.0: _try_or(lambda: native.request(c, timeout=t), None, (NativeQAError, OSError, ValueError)) if native else None
    def probe():
        rep = req("state")
        frm = _try_or(lambda: capture("main-menu-return"), None, Exception) if capture and not (isinstance(rep, dict) and rep.get("main_menu_open")) else None
        return rep, frm
    rep, frm = probe()
    if _is_main_menu_state(rep, frm): return out("PASS", "ALREADY_AT_MAIN_MENU", "already")
    if native is not None:
        req("menus_close")
        steps.append("menus_close")
        if getattr(native, "started", False) and isinstance(rep, dict) and rep.get("restored") is False:
            _try_or(lambda: native.restore(alive=process_alive), None, Exception)
            steps.append("native_restore")
    ev0 = menu_signal() if callable(menu_signal) else None
    try:
        if native is not None and "main_menu" in getattr(native, "COMMANDS", ()):
            method, ans = "native_main_menu", native.request("main_menu", timeout=3.0)
            steps.append("native:main_menu")
            if ans.get("ok") is not True: return out("UNVERIFIED", "NATIVE_MAIN_MENU_REFUSED")
        else:
            method = "journal_quit_to_main_menu"
            def tap(k, w):
                if callable(getattr(sender, "guard", None)): sender.guard()
                sender.key(k) if callable(getattr(sender, "key", None)) else sender.send(pid, k.lower())
                steps.append("key:" + k)
                if w: sleep(w)
            tap("Escape", 0.6)
            jst = req("state") or {}
            if native and jst.get("journal_menu_open") is not True and "Journal Menu" not in (jst.get("open_menus") or ()):
                if getattr(native, "TOUR", None) and native.TOUR.fullmatch("tour menu Journal Menu"):
                    req("tour menu Journal Menu")
                    steps.append("tour:Journal Menu")
                    sleep(0.6)
            for _ in range(10): tap("Down", 0.08)
            for k, w in (("Enter", 0.6), ("Down", 0.2), ("Up", 0.2), ("Enter", 0.7)): tap(k, w)
            if capture: _try_or(lambda: capture("main-menu-confirm"), None, Exception)
            tap("Enter", 0.6)
    except (ForegroundLost, NativeQAError, OSError, ValueError) as exc:
        return out("UNVERIFIED", "MENU_RETURN_INPUT_ERROR", error=_err(exc))
    deadline = clock() + max(0.5, float(timeout_s))
    while True:
        if not process_alive(): return out("FAIL", "PROCESS_EXITED_DURING_MENU_RETURN")
        if health_check(): return out("FAIL", "HEALTH_FAILED_DURING_MENU_RETURN")
        opened = bool(ev0 is not None and menu_signal() > ev0)
        if _is_main_menu_state(*probe(), menu_opened=opened):
            if opened: sleep(1.5)
            return out("PASS", "MAIN_MENU_REACHED")
        if clock() >= deadline: return out("UNVERIFIED", "MAIN_MENU_RETURN_TIMEOUT")
        sleep(min(0.25, max(0.0, deadline - clock())))
def _await_event_or_sleep(seconds, pred, *, sleep, clock, step=0.5):
    dl = clock() + max(0.0, float(seconds))
    while clock() < dl:
        if pred(): return True
        sleep(min(step, max(0.0, dl - clock())))
    return bool(pred())
def run_new_game_stage(spec, *, pid, saves_dir, active, refs, sender, native=None,
                       process_alive=lambda: True, health_check=lambda: False, read_skse_log=lambda: "",
                       capture=None, judge=None, return_to_menu=None, sleep=time.sleep,
                       now=time.monotonic, slot=None, on_hook=None):
    import modops_newgame as ng
    spec, slot = spec if isinstance(spec, dict) else {}, slot or ng.SAVE_SLOT
    markers, exact = tuple(spec.get("start_location_markers") or ng.START_MARKERS), tuple((refs or {}).get("start_cells") or ())
    saves, budget, ng_sender = Path(saves_dir), int(spec.get("timeout_seconds", 900)), _NewGameSenderAdapter(sender)
    menu_fn = return_to_menu or (lambda: return_to_main_menu(
        sender, native, pid=pid, process_alive=process_alive, health_check=health_check, capture=capture, sleep=sleep, clock=now))
    ev = {"status": "UNVERIFIED", "single_launch": True, "pid": pid, "relaunches": 0, "steps": [], "main_menu_transitions": []}
    ng._unlink_save_pair(saves, slot)
    before = ng.snapshot_saves(saves)
    auto_bak = {n: ((saves / n).read_bytes(), (saves / n).stat()) for n in before if n.lower().startswith("autosave")}
    def alive_ok():
        _must(process_alive(), "PROCESS_EXITED_IN_NEW_GAME", RuntimeError)
        _must(not health_check(), "HEALTH_FAILED_IN_NEW_GAME", RuntimeError)
    def nstate():
        alive_ok()
        return _try_or(lambda: native.request("state", timeout=1.5), {}, (NativeQAError, OSError, ValueError)) if native else {}
    race_open = lambda: (r := nstate()) and ("RaceSex Menu" in (r.get("open_menus") or ()) or r.get("race_menu_open") is True)
    world_ok = lambda: (r := nstate()) and r.get("ready") is True and r.get("menu_blocked") is False
    try:
        alive_ok()
        if callable(on_hook): on_hook("main_menu", pid)
        for step in ng.resolve_steps({"steps": spec.get("steps") or ng.MENU_STEPS}, saves_dir=saves):
            alive_ok()
            if "wait" in step and float(step["wait"]) >= 20.0 and native is not None:
                _await_event_or_sleep(float(step["wait"]), race_open, sleep=sleep, clock=now)
            else: ng._exec_steps([step], ng_sender, pid, sleep, on_hook=on_hook)
        _await_event_or_sleep(float(spec.get("ap_start_wait", 30)), world_ok, sleep=sleep, clock=now)
        ng.drive_ap(ng_sender, pid, refs, judge=judge, sleep=sleep, on_hook=on_hook)
        ev["steps"].append("ap_driven")
        first = ng.prove_landing(ng_sender, pid, saves_dir=saves, active=active, deadline=now() + budget,
            sleep=sleep, now=now, slot=slot, markers=markers, exact=exact)
        ev["landing"], ev["cosave"] = first, ng.cosave_status(saves, slot)
        if first["status"] != "PASS" or ev["cosave"]["status"] != "PASS":
            ev.update(status="FAIL" if "FAIL" in (first["status"], ev["cosave"]["status"]) else "UNVERIFIED",
                reason=first.get("reason") if first["status"] != "PASS" else ev["cosave"].get("reason"))
        else:
            stamp, mm = (saves / (slot + ".ess")).stat().st_mtime_ns, menu_fn()
            ev["main_menu_transitions"].append(mm)
            if mm.get("status") != "PASS":
                ev.update(status="FAIL" if mm.get("status") == "FAIL" else "UNVERIFIED",
                    reason="RELOAD_MENU_RETURN_" + str(mm.get("reason") or "FAILED"))
            else:
                alive_ok()
                if callable(on_hook): on_hook("reload_menu", pid)
                ng.console_load(ng_sender, pid, slot, sleep=sleep)
                _await_event_or_sleep(float(spec.get("load_wait", 45)), world_ok, sleep=sleep, clock=now)
                if callable(on_hook): on_hook("after_load", pid)
                second = ng.prove_landing(ng_sender, pid, saves_dir=saves, active=active, deadline=now() + budget,
                    sleep=sleep, now=now, slot=slot, newer_than_ns=stamp, markers=markers, exact=exact)
                ev.update(reload=second, reload_cosave=ng.cosave_status(saves, slot),
                    autosave=ng.prove_autosave(ng_sender, pid, saves, sleep=sleep, slot=slot),
                    cosave_log=ng.cosave_log_gate(read_skse_log()))
                ev["steps"].append("in_process_reload_verified")
                sts = (second["status"], ev["reload_cosave"]["status"], ev["autosave"]["status"], ev["cosave_log"]["status"])
                ev["status"] = "FAIL" if "FAIL" in sts else ("UNVERIFIED" if "UNVERIFIED" in sts else "PASS")
                ev["reason"] = "NEW_GAME_SINGLE_LAUNCH_PASS" if ev["status"] == "PASS" else "NEW_GAME_RELOAD_" + ev["status"]
    except Exception as exc: ev.update(status="FAIL", reason="NEW_GAME_STAGE_ERROR", error=_err(exc))
    after = ng.snapshot_saves(saves)
    created = ng.new_cycle_saves(before, after, slot)
    for name in (*created, slot + ".ess"): ng._unlink_save_pair(saves, name.rsplit(".", 1)[0])
    for n, (blob, st) in auto_bak.items():
        if not (p := saves / n).is_file() or (p.stat().st_size, p.stat().st_mtime_ns) != (st.st_size, st.st_mtime_ns):
            p.write_bytes(blob)
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    untouched = ng.owner_saves_untouched(before, ng.snapshot_saves(saves), slot)
    ev.update(owner_saves_untouched=untouched, cycle_saves=created)
    if not untouched: ev.update(status="FAIL", **({"reason": "OWNER_SAVES_TOUCHED"} if ev["status"] == "PASS" else {}))
    return ev
def dispatch_auto_repairs(ctx, res, *, tour_receipt=None, apply=True, c1_apply=None):
    import modops_autodebug, modops_c1, modops_loggates, modops_tour
    diag, actions, seen = modops_loggates.classify_live_failures(res, tour_receipt=tour_receipt), [], set()
    e4 = (res.get("log_gates") or {}).get("e4") or {}
    if isinstance(cs := e4.get("community_shaders"), dict) and cs.get("status") not in ("PASS", "N/A", None):
        provs = modops_autodebug._providers(ctx)
        by_stem = {modops_autodebug._NORM_STEM.sub("", k[:-4]): m for k, m in provs.items() if k not in modops_autodebug.SYSTEM_DLLS}
        by_mod = {modops_autodebug._NORM_STEM.sub("", m.casefold()): m for m in provs.values()}
        for dll in modops_autodebug._cs_incompat_dlls(ctx, 0):
            if mod := modops_autodebug._match_provider(dll, provs, by_stem, by_mod):
                diag["findings"].append({"failure_class": "cs_incompatible_dll", "tool": None,
                                         "action": "skse_dll_quarantine", "culprit": mod, "reason": "CS_INCOMPATIBLE_DLL"})
    for f in diag["findings"]:
        key = (f["failure_class"], f["tool"] or "", f["action"], f["culprit"] or "")
        if key in seen: continue
        seen.add(key)
        row = {**f, "executed": False, "outcome": "PLANNED"}
        if apply:
            act, tool, culp = f["action"], f["tool"], f["culprit"]
            if act in ("crash_quarantine", "skse_dll_quarantine") and culp:
                q = _try_or(lambda c=culp: modops_autodebug.quarantine(ctx, c, modops_autodebug.catalogue_for_quarantine(ctx)),
                    {"status": "ERROR"}, Exception, lambda exc: {"status": "ERROR", "error": _err(exc)})
                row.update(executed=q.get("status") == "QUARANTINED", outcome=q.get("status") or "ERROR", detail=q)
            elif tool:
                ok = _try_or(lambda t=tool: modops_tour.stale(ctx, t), False, Exception)
                row.update(executed=bool(ok), outcome="STALE_MARKED" if ok else "QUEUED")
            elif act == "c1_demote" and callable(c1_apply):
                fb = _try_or(lambda: modops_c1.demote(ctx.profile_dir, res, c1_apply), None, Exception)
                row.update(executed=bool(fb), outcome="DEMOTED" if fb else "QUEUED", detail=fb)
            else: row["outcome"] = "QUEUED"
        actions.append(row)
    ap = sum(a["executed"] for a in actions)
    rf = sum(a["outcome"] in ("REFUSED", "ERROR") for a in actions)
    return {"schema": "modops.auto-repair.v1",
        "status": "CLEAN" if not actions else ("PLANNED" if not apply else ("REPAIRED" if ap and not rf else "PARTIAL")),
        "diagnosis": diag, "actions": actions, "applied_count": ap, "refused_count": rf,
        "queued_count": sum(a["outcome"] in ("QUEUED", "PLANNED") for a in actions)}
class SingleLaunchSession:
    def __init__(self, *, clock=time.monotonic):
        self.clock, self.started, self.state, self.pid, self.launch_count = clock, clock(), "INIT", None, 0
        self.observed_pids, self.transitions, self.stages, self.crash_events, self.fallback_used = [], [], {}, [], False
    def transition(self, to_state, detail=""):
        _must(to_state in SESSION_STATES, "invalid session state: " + str(to_state), ValueError)
        self.transitions.append({"from": self.state, "to": to_state, "t": round(max(0.0, self.clock() - self.started), 3), "detail": detail})
        self.state = to_state
    def record_launch(self, pid):
        self.launch_count, self.pid = self.launch_count + 1, pid
        if pid not in self.observed_pids: self.observed_pids.append(pid)
    def assert_same_pid(self, pid): _must(self.pid is not None and pid == self.pid, f"PID changed from {self.pid} to {pid} without fallback", RuntimeError)
    def summary(self):
        return {"schema": "modops.single-launch.v1", "state": self.state, "pid": self.pid, "launch_count": self.launch_count,
            "relaunches": max(0, self.launch_count - 1), "observed_pids": list(self.observed_pids), "fallback_used": self.fallback_used,
            "single_launch_verified": self.launch_count == 1 and len(self.observed_pids) == 1,
            "stages": dict(self.stages), "transitions": list(self.transitions), "crash_events": list(self.crash_events)}
def run_unified_qa_session(ctx, *, boot, world_stage=None, c1_stage=None, tour_stage=None, new_game_stage=None,
                           return_to_menu=None, close=None, diagnose=None, repair=None,
                           order="world_first", allow_fallback_relaunch=False, clock=time.monotonic):
    _must(order in ("world_first", "new_game_first"), "order must be world_first or new_game_first", ValueError)
    sess, wplan = SingleLaunchSession(clock=clock), [(n, fn) for n, fn in (("world", world_stage), ("c1", c1_stage), ("tour", tour_stage)) if fn]
    groups = [("in_world", wplan), ("new_game", [("new_game", new_game_stage)])]
    groups = [(g, it) for g, it in (groups if order == "world_first" else reversed(groups)) if any(fn for _, fn in it)]
    pid, agg, crashed = None, {"status": "PASS", "reason": "UNIFIED_QA_PASS"}, False
    crash_why = ("PROCESS_EXITED_DURING_MENU_RETURN", "PROCESS_EXIT", "NEW_CRASH_LOG")
    is_crash = lambda r: isinstance(r, dict) and (r.get("status") == "CRASH" or r.get("reason") in crash_why)
    def do_boot(tag="initial"):
        nonlocal pid
        sess.transition("BOOTING", tag)
        b = boot()
        p = b.get("pid") if isinstance(b, dict) else b
        if not p or (isinstance(b, dict) and b.get("status") not in (None, "PASS")):
            sess.stages["boot"] = b if isinstance(b, dict) else {"status": "FAIL", "reason": "BOOT_FAILED"}
            sess.transition("FAILED", "boot_failed")
            return None
        sess.record_launch(p)
        pid, sess.stages["boot"] = p, (b if isinstance(b, dict) else {"status": "PASS", "pid": p})
        sess.transition("MAIN_MENU", f"pid={p}")
        return p
    def run_group(gname, items, need_menu):
        nonlocal crashed
        if need_menu:
            sess.transition("RETURNING_TO_MENU", gname)
            mm = return_to_menu(pid) if return_to_menu else {"status": "FAIL", "reason": "NO_MENU_RETURN_HANDLER"}
            sess.stages["menu_return_" + gname] = mm
            if mm.get("status") != "PASS":
                if is_crash(mm):
                    crashed = True
                    sess.crash_events.append({"stage": "menu_return_" + gname, "result": mm})
                    sess.transition("CRASHED", str(mm.get("reason")))
                else:
                    agg.update(status="UNVERIFIED", reason="MENU_RETURN_" + str(mm.get("reason") or "FAILED"))
                    sess.transition("FAILED", str(mm.get("reason")))
                return False
            sess.assert_same_pid(mm.get("pid", pid))
            sess.transition("MAIN_MENU", "in_process_return")
        sess.transition("IN_WORLD" if gname == "in_world" else "NEW_GAME", gname)
        for name, fn in items:
            try: row = fn(pid)
            except Exception as exc: row = {"status": "CRASH", "reason": type(exc).__name__, "error": _err(exc)}
            sess.stages[name] = row
            if isinstance(row, dict) and row.get("pid") is not None: sess.assert_same_pid(row["pid"])
            if is_crash(row):
                crashed = True
                sess.crash_events.append({"stage": name, "result": row})
                sess.transition("CRASHED", str(row.get("reason")))
                return False
            if isinstance(row, dict) and row.get("status") not in (None, "PASS", "SKIPPED") and agg["status"] == "PASS":
                agg.update(status=row.get("status") or "UNVERIFIED", reason=f"{name.upper()}_{row.get('reason') or 'FAILED'}")
        return True
    try:
        if do_boot() is None: agg.update(status="FAIL", reason="BOOT_FAILED")
        else:
            idx = 0
            while idx < len(groups):
                gname, items = groups[idx]
                if run_group(gname, items, idx > 0 and sess.state != "MAIN_MENU"):
                    idx += 1
                    continue
                if crashed and allow_fallback_relaunch and sess.launch_count < 2:
                    ev_c = sess.crash_events[-1] if sess.crash_events else {}
                    stg, why_c = str(ev_c.get("stage") or gname), str((ev_c.get("result") or {}).get("reason") or "CRASH")
                    menu_c = stg.startswith("menu_return_")
                    if not menu_c: agg.update(status="CRASH", reason=f"{stg.upper()}_{why_c}")
                    elif agg["status"] == "PASS": agg.update(status="UNVERIFIED", reason="FALLBACK_RECOVERED")
                    if (nxt := idx if menu_c else idx + 1) < len(groups):
                        if close: _try_or(lambda: close(pid), None, Exception)
                        sess.fallback_used, crashed = True, False
                        sess.transition("RECOVERED", "fallback_after_" + gname)
                        if do_boot("crash_fallback") is None:
                            agg.update(status="CRASH", reason="FALLBACK_BOOT_FAILED")
                            break
                        idx = nxt
                        continue
                if crashed: agg.update(status="CRASH", reason=str((sess.crash_events[-1]["result"] or {}).get("reason") or "CRASH"))
                break
    finally:
        if pid is not None and close is not None:
            sess.transition("CLOSING", f"pid={pid}")
            sess.stages["close"] = _try_or(lambda: close(pid), {"status": "ERROR"}, Exception, lambda exc: {"status": "ERROR", "error": _err(exc)})
        sess.transition("DIAGNOSING", "post_session")
        merged = {**agg, "stages": sess.stages, "single_launch": sess.summary()}
        for k in ("log_gates", "crash", "crash_diagnosis", "triage", "dlls", "probable_mod",
                  "blocking_defects", "screenshots", "ui_qa", "combat_vision", "perf", "focus_qa"):
            for st_r in sess.stages.values():
                if isinstance(st_r, dict) and k in st_r and k not in merged: merged[k] = st_r[k]
        trec = _tour_receipt_for_diag(ctx, sess.stages.get("tour"))
        if diagnose: merged["diagnosis"] = diagnose(merged)
        merged["auto_repair"] = repair(ctx, merged, trec) if repair else dispatch_auto_repairs(ctx, merged, tour_receipt=trec, apply=False)
        merged.setdefault("diagnosis", merged["auto_repair"]["diagnosis"])
        sess.transition("CRASHED" if (crashed or agg["status"] == "CRASH") else ("FAILED" if agg["status"] == "FAIL" else "DONE"), agg["reason"])
    return {**merged, "single_launch": sess.summary()}
