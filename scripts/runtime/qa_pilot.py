"""Drive Skyrim quickly with a System-One vision model and a pre-authored scenario.

    <decider_dir>/.venv/Scripts/python.exe scripts/runtime/qa_pilot.py \\
        scripts/runtime/scenarios/continue-walk-save.json --out <evidence dir>

The scenario is a small state machine written in advance. Each tick the pilot grabs one frame, asks every question of
the current state in a single forward pass, and runs the action of the first rule answered with enough confidence:
  {"ask": "<yes/no question>", "yes": <action>, "no": <action>}  fires on a confident "yes" (or "no", when given)
  {"choose": "<question>", "options": {"<option>": <action>}}    runs the chosen option's action
An action may hold: "keys" (names, or [name, hold_ms]), "chord" [[names], hold_ms], "click" (["left"|"right"|"middle", hold_ms]),
"console" [commands] (opens the ~ console, types and enters each command, closes it; disposable QA saves only),
"mouse" [dx, dy], "wait_s", "record" [count, every_ms] (frames captured while the action runs), "goto" <state>, "done" <result>, "after" N: fire only once the rule has given that same
confident answer N ticks in a row in this state (a less confident tick breaks the streak; until then the next rules
are tried), and "min_p": the confidence this answer needs, in place of the scenario's min_confidence. Tutorial boxes and menus hide the HUD, so "the HUD is confidently gone for N ticks -> Tab" closes them
without ever firing on a frame where the model merely was unsure.
Nothing confident -> the state's "otherwise" action (default: wait 1 s). A state may cap its ticks (whatever fires) with "max_ticks" and
"on_max". The whole run stops at "timeout_s" with result TIMEOUT. Every decision is logged with its probabilities.
The model only picks among these pre-written options; pass/fail still comes from SKSE logs, crash logs and save hashes.

The pilot takes the foreground only when the owner has not touched keyboard or mouse for MODOPS_QA_IDLE_S seconds
(default 600, checked once before starting); otherwise it writes pilot.json with result OWNER_ACTIVE and exits 4.
"""
import argparse
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_vision import configure_cpu_kernels, decider_model  # noqa: E402  (standard library only at import time)
SCAN = {"Esc": 0x01, "Enter": 0x1C, "Tab": 0x0F, "Space": 0x39, "W": 0x11, "A": 0x1E, "S": 0x1F, "D": 0x20,
        "E": 0x12, "R": 0x13, "I": 0x17, "J": 0x24, "M": 0x32, "F5": 0x3F, "F9": 0x43, "Up": 0xC8, "Down": 0xD0,
        "Left": 0xCB, "Right": 0xCD, "LShift": 0x2A, "LAlt": 0x38, "LCtrl": 0x1D, "CapsLock": 0x3A, "C": 0x2E,
        "Q": 0x10, "Z": 0x2C, "1": 0x02, "2": 0x03, "F": 0x21, "G": 0x22, "Console": 0x29}
# US-layout scan codes for typing console commands, e.g. "coc riverwood"
TYPE_SCAN = {**{c: s for c, s in zip("1234567890", range(0x02, 0x0C))},
             **{c: s for c, s in zip("qwertyuiop", range(0x10, 0x1A))},
             **{c: s for c, s in zip("asdfghjkl", range(0x1E, 0x27))},
             **{c: s for c, s in zip("zxcvbnm", range(0x2C, 0x33))}, " ": 0x39, ".": 0x34, "_": 0x0C}
BUTTONS = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}  # MOUSEEVENTF down/up flags
IDLE_S = float(os.environ.get("MODOPS_QA_IDLE_S", "600"))

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32")
kernel32.GetTickCount.restype = wintypes.DWORD


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def owner_idle_seconds():
    """Seconds since the last keyboard or mouse input in this session (GetLastInputInfo); 0 when it cannot be read."""
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def start_gate(idle_fn=None, threshold=None):
    """(may start, idle seconds): the pilot pulls the game to the front only when the owner has been away long enough."""
    idle = (idle_fn or owner_idle_seconds)()
    return idle >= (IDLE_S if threshold is None else threshold), idle


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def send(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def key(name, hold_ms=80):
    # Skyrim reads DirectInput, so send hardware scan codes; codes above 0x7F are extended keys.
    code = SCAN[name]
    ext = 0x1 if code > 0x7F else 0
    for up in (0, 0x2):
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x8 | ext | up, 0, 0)))
        if not up:
            time.sleep(hold_ms / 1000)


def type_text(text):
    codes = [TYPE_SCAN[ch] for ch in text.lower()]  # an untypeable character fails before any key is sent
    for code in codes:
        for up in (0, 0x2):
            send(INPUT(type=1, ki=KEYBDINPUT(0, code, 0x8 | up, 0, 0)))
            time.sleep(0.03)


def console(commands):
    """Run commands in the ~ console and close it again, e.g. ["set gamehour to 12", "coc riverwood"]."""
    key("Console")
    time.sleep(0.5)
    for command in commands:
        require_game_focus()
        type_text(command)
        time.sleep(0.1)
        key("Enter")
        time.sleep(0.6)
    require_game_focus()
    key("Console")


def mouse(dx, dy, steps=10):
    for _ in range(steps):
        send(INPUT(type=0, mi=MOUSEINPUT(dx // steps, dy // steps, 0, 0x1, 0, 0)))
        time.sleep(0.01)


def click(button="left", hold_ms=80):
    down, up = BUTTONS[button]
    send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, down, 0, 0)))
    time.sleep(hold_ms / 1000)
    send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, up, 0, 0)))


def chord(keys, hold_ms):
    """Hold several keys together, e.g. ["W", "LAlt"] to sprint forward."""
    for name in keys:
        code = SCAN[name]
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x8 | (0x1 if code > 0x7F else 0), 0, 0)))
    time.sleep(hold_ms / 1000)
    for name in reversed(keys):
        code = SCAN[name]
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0xA | (0x1 if code > 0x7F else 0), 0, 0)))


def focus_game():
    hwnd = user32.FindWindowW(None, "Skyrim Special Edition")
    if not hwnd:
        return False
    user32.keybd_event(0x12, 0, 0, 0); user32.keybd_event(0x12, 0, 2, 0)  # Alt tap lets SetForegroundWindow succeed
    user32.SetForegroundWindow(hwnd)
    return True


class FocusLost(Exception):
    pass


def require_game_focus():
    """Never inject input into another window: the owner may be using the desktop while a test runs."""
    hwnd = user32.FindWindowW(None, "Skyrim Special Edition")
    if not hwnd or user32.GetForegroundWindow() != hwnd:
        raise FocusLost()


def pick_action(rules, answers, threshold, streak):
    """The action of the first rule whose confident answer has an action that is due, or None.

    answers holds (option, probability) per rule. An action's own "min_p" replaces the scenario threshold for that
    answer: a recovery that needs many ticks in a row can accept a dimmer frame. streak maps (rule index, option) to
    how many ticks in a row that answer has come back confidently; it lives as long as the state and is updated here."""
    def action_for(rule, option):
        return rule.get(option) if "ask" in rule else rule["options"].get(option)

    confident = {(i, option) for i, (option, p) in enumerate(answers)
                 if p >= (action_for(rules[i], option) or {}).get("min_p", threshold)}
    for k in [k for k in streak if k not in confident]:
        del streak[k]
    for k in confident:
        streak[k] = streak.get(k, 0) + 1
    for i, (rule, (option, p)) in enumerate(zip(rules, answers)):
        action = action_for(rule, option)
        if (i, option) in confident and action is not None and streak[(i, option)] >= action.get("after", 1):
            return action
    return None


def run_action(action, log, record=None):
    """record(count, every_ms) captures frames on a side thread while the action runs: "record": [count, every_ms]
    in an action keeps evidence of a short move (a dodge roll ends between two ticks, review 2026-09-27)."""
    if any(k in action for k in ("keys", "chord", "click", "mouse", "console")):
        require_game_focus()
    recorder = None
    if record and "record" in action:
        import threading
        recorder = threading.Thread(target=record, args=tuple(action["record"]), daemon=True)
        recorder.start()
    for k in action.get("keys", []):
        require_game_focus()
        name, hold = (k, 80) if isinstance(k, str) else k
        key(name, hold)
        time.sleep(0.15)
    if "console" in action:
        console(action["console"])
    if "chord" in action:
        chord(action["chord"][0], action["chord"][1])
    for c in action.get("click", []):
        require_game_focus()
        button, hold = (c, 80) if isinstance(c, str) else c
        click(button, hold)
        time.sleep(0.3)
    if "mouse" in action:
        mouse(*action["mouse"])
    time.sleep(action.get("wait_s", 0))
    if recorder:
        recorder.join(timeout=action["record"][0] * action["record"][1] / 1000 + 5)
    log["action"] = {k: v for k, v in action.items()}


def main(argv=None, idle_fn=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", help="model folder (default MODOPS_DECIDER_VISION or <decider_dir>/model)")
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--save-frames", action="store_true", help="keep every frame, not only the ones where an action fired")
    ap.add_argument("--duration", type=float, help="override the scenario's duration_s")
    args = ap.parse_args(argv)
    sc = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    may_start, idle = start_gate(idle_fn)
    if not may_start:
        summary = {"scenario": sc["name"], "model": "Mapika/decider-2b-vision", "result": "OWNER_ACTIVE", "idle_s": round(idle, 1),
                   "required_idle_s": IDLE_S, "seconds": 0, "decisions": []}
        (out / "pilot.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"RESULT OWNER_ACTIVE: last input {idle:.0f} s ago, {IDLE_S:.0f} s needed; the game was not touched")
        sys.exit(4)
    user32.SetProcessDPIAware()  # capture the whole 4K screen, not the scaled 2560x1440 corner

    import torch
    from PIL import ImageGrab
    args.model = args.model or decider_model()
    device = "cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 5 * 2**30 else "cpu"
    configure_cpu_kernels(device)
    sys.path.insert(0, args.model)
    from decider.infer import Example, Q
    from decider.vision import VisionDecisionModel

    if args.duration:
        sc["duration_s"] = args.duration
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from qa_vision import speed_up
    model = speed_up(VisionDecisionModel(args.model, grad_ckpt=False).to(device).eval())
    context = sc.get("context", "This is a screenshot from the video game The Elder Scrolls V: Skyrim Special Edition.")
    threshold = sc.get("min_confidence", 0.75)
    state, ticks, result, decisions, streak = sc["start"], 0, "TIMEOUT", [], {}
    started = time.time()
    if not focus_game():
        sys.exit("Skyrim window not found")
    in_world_since = None
    while time.time() - started < sc.get("timeout_s", 300):
        st = sc["states"][state]
        # "duration_s": once the scenario has spent this long in states marked "timed", run "on_duration" and stop.
        if st.get("timed"):
            in_world_since = in_world_since or time.time()
            if time.time() - in_world_since >= sc.get("duration_s", 600):
                log = {"t": round(time.time() - started, 1), "state": state, "infer_ms": 0, "answers": []}
                try:
                    run_action(sc.get("on_duration", {}), log)
                except FocusLost:
                    result = "FOCUS_LOST"
                    break
                decisions.append(log)
                state = sc.get("on_duration", {}).get("goto", state)
                streak.clear()
                in_world_since = None
                sc["duration_s"] = float("inf")
                continue
        ticks += 1
        t0 = time.time()
        try:
            require_game_focus()  # also keeps screenshots from capturing the owner's desktop
        except FocusLost:
            result = "FOCUS_LOST"
            break
        frame = ImageGrab.grab()
        small = frame.resize((args.width, round(frame.height * args.width / frame.width)))
        qs = [Q(r["ask"], ["no", "yes"], 0) if "ask" in r else Q(r["choose"], list(r["options"]), 0) for r in st["rules"]]
        with torch.no_grad():
            logits = model.slot_logits(model.prepare([(small, Example(st.get("context", context), qs))]))
        log = {"t": round(time.time() - started, 1), "state": state, "infer_ms": int((time.time() - t0) * 1000), "answers": []}
        answers = []
        for q, lg in zip(qs, logits):
            probs = torch.softmax(lg, -1)[:len(q.options)].tolist()
            best = max(range(len(probs)), key=probs.__getitem__)
            log["answers"].append({"q": q.text, "answer": q.options[best], "p": round(probs[best], 3)})
            answers.append((q.options[best], probs[best]))
        chosen = pick_action(st["rules"], answers, threshold, streak)
        if chosen and "after" in chosen:
            streak.clear()  # a streak action needs a fresh streak before it may fire again
        # max_ticks caps the state even while a rule keeps firing: continue-walk-save's world state walked confidently
        # every tick on 2026-09-26 and never reached its quicksave
        if st.get("max_ticks") and ticks >= st["max_ticks"]:
            chosen = st.get("on_max", {"done": "STUCK"})
        action = chosen or st.get("otherwise", {"wait_s": 1})
        if chosen or args.save_frames:
            frame.resize((1280, round(frame.height * 1280 / frame.width))).save(out / f"pilot-{len(decisions):03d}-{state}.png")

        def record(count, every_ms, index=len(decisions), where=state):
            saved = []
            for k in range(count):
                hwnd = user32.FindWindowW(None, "Skyrim Special Edition")
                if hwnd and user32.GetForegroundWindow() == hwnd:  # never capture the owner's desktop
                    shot = ImageGrab.grab()
                    name = f"pilot-{index:03d}-{where}-rec{k:02d}.png"
                    shot.resize((1280, round(shot.height * 1280 / shot.width))).save(out / name)
                    saved.append(name)
                time.sleep(every_ms / 1000)
            log["recorded"] = saved
        try:
            run_action(action, log, record)
        except FocusLost:
            result = "FOCUS_LOST"
            break
        decisions.append(log)
        print(json.dumps(log, ensure_ascii=False), flush=True)
        if "goto" in action:
            state, ticks = action["goto"], 0
            streak.clear()
        if "done" in action:
            result = action["done"]
            break
    summary = {"scenario": sc["name"], "model": "Mapika/decider-2b-vision", "device": device, "result": result,
               "seconds": round(time.time() - started, 1), "decisions": decisions}
    (out / "pilot.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"RESULT {result} in {summary['seconds']} s, {len(decisions)} ticks on {device}")
    sys.exit(0 if result == "PASS" else 1)


if __name__ == "__main__":
    main()
