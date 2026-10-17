"""Send a short key sequence to Skyrim and save one screenshot, for step-by-step manual QA.

    python scripts/runtime/qa_keys.py --pid <game PID> --hwnd <game HWND> --creation-filetime <exact process creation FILETIME integer> --out shot.png I wait:2 Esc "W:1500" click:left
Tokens: key names from qa_pilot.SCAN (optionally NAME:hold_ms), wait:<seconds>, click:left|right[:hold_ms],
mouse:<dx>,<dy>, console (toggle the ~ console), "type:<text>" (letters, digits, space, dot, underscore).
Example for disposable QA saves only: console "type:coc riverwood" Enter wait:20 console Runs with the toolkit's Python (standard library only; the frame comes from qa_pilot).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_pilot as qp  # noqa: E402


type_text = qp.type_text  # typing console commands, e.g. type:coc riverwood


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("tokens", nargs="*")
    ap.add_argument("--out")
    ap.add_argument("--pid", type=int, required=True, help="game PID supplied by the observed launcher")
    ap.add_argument("--hwnd", type=lambda value: int(value, 0), required=True, help="game HWND supplied by the observed launcher")
    ap.add_argument("--creation-filetime", type=int, required=True, help="exact Windows process creation FILETIME integer supplied by the observed launcher")
    args = ap.parse_args()
    if not qp.bind_target(args.pid, args.hwnd, args.creation_filetime):
        sys.exit("TARGET_UNAVAILABLE: supplied PID/HWND/creation FILETIME do not identify the observed live game")
    import atexit
    atexit.register(qp.close_target)
    if not qp.focus_game():
        sys.exit("Skyrim window not found")
    time.sleep(0.3)
    for tok in args.tokens:
        name, _, arg = tok.partition(":")
        if name != "wait":
            try:
                qp.require_game_focus()  # never type into another window
            except qp.FocusLost:
                sys.exit("FOCUS_LOST: Skyrim is not the foreground window; stopped before sending " + tok)
        if name == "wait":
            time.sleep(float(arg))
        elif name == "type":
            type_text(arg)
        elif name == "console":  # the ~ key toggles the console
            qp.key("Console")
        elif name == "click":
            button, _, hold = arg.partition(":")
            qp.click(button, int(hold or 80))
        elif name == "mouse":
            dx, dy = (int(v) for v in arg.split(","))
            qp.mouse(dx, dy)
        else:
            qp.key(name, int(arg or 80))
        time.sleep(0.25)
    if args.out:
        try:
            qp.require_game_focus()
        except qp.FocusLost:
            sys.exit("FOCUS_LOST: not saving a screenshot of another window")
        try:
            frame = qp.capture_target()
        except qp.FocusLost as exc:
            sys.exit("TARGET_CAPTURE_FAILED: " + str(exc))
        if frame is None:
            sys.exit("TARGET_CAPTURE_NOT_READY: renderer returned a blank frame; no screenshot published")
        frame.resize((1280, round(frame.height * 1280 / frame.width))).save(args.out)
        print(args.out)


if __name__ == "__main__":
    main()
