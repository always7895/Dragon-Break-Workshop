"""Shared engine for unattended GUI generators (DynDOLOD, TexGen, xLODGen, EasyNPC).

Every side effect sits behind a seam (`Hooks`), so tests run without a GUI, MO2,
ComfyUI or the network. The engine never starts anything on its own: callers pass
a launch function. It fails closed with an evidence file when the desktop lease
is lost, ComfyUI stays busy, the time budget runs out, the log shows a failure
or a UI step cannot be applied.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.request


class AutogenError(RuntimeError):
    """A fail-closed automation stop; the message is the evidence summary.

    `ui_tree` optionally carries the UI Automation window tree captured at a failed UI step.
    """
    ui_tree = None


COMFY_QUEUE_URL = "http://127.0.0.1:8188/queue"


def default_fetch_json(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 (localhost only)
        return json.loads(response.read().decode("utf-8"))


class Hooks:
    """Injectable side effects. Defaults are the real implementations."""

    def __init__(self, *, now=time.monotonic, sleep=time.sleep, fetch_json=default_fetch_json,
                 lease=None, launch=None, uia=None, terminate=None, read_text=None):
        self.now = now
        self.sleep = sleep
        self.fetch_json = fetch_json
        self.lease = lease or _default_lease
        self.launch = launch
        self.uia = uia
        self.terminate = terminate or _default_terminate
        self.read_text = read_text or _default_read_text


def _default_lease(context):
    from modops_shared import require_desktop_lease
    return require_desktop_lease(context)


def _default_terminate(pid):
    from modops_shared import terminate_tree
    terminate_tree(pid, runner=subprocess.run)


def _default_read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def sha256_text(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()


def comfy_idle(fetch_json, url=COMFY_QUEUE_URL):
    """(idle, reason). An unreachable ComfyUI means no queue, so the GPU is free."""
    try:
        queue = fetch_json(url)
    except (OSError, ValueError):
        return True, "ComfyUI not reachable"
    if not isinstance(queue, dict):
        return False, "ComfyUI queue unreadable"
    running = queue.get("queue_running") or []
    pending = queue.get("queue_pending") or []
    if running or pending:
        return False, f"ComfyUI busy: {len(running)} running, {len(pending)} pending"
    return True, "ComfyUI queue empty"


def guard(hooks, label, *, idle_wait_seconds=0, poll_seconds=15):
    """Hold the Studio/Herdr desktop lease and wait (bounded) for an idle ComfyUI queue."""
    hooks.lease(label)
    deadline = hooks.now() + max(0, idle_wait_seconds)
    while True:
        idle, reason = comfy_idle(hooks.fetch_json)
        if idle:
            return reason
        if hooks.now() >= deadline:
            raise AutogenError(f"GPU_BUSY: {label}: {reason}")
        hooks.sleep(poll_seconds)
        hooks.lease(label)


def _read_log_candidate(hooks, log_path):
    target = log_path() if callable(log_path) else log_path
    if not target:
        return ""
    if isinstance(target, (list, tuple)):
        return "\n".join(hooks.read_text(p) for p in target if p)
    return hooks.read_text(target)


DIALOG_POLL_SECONDS = 15


def wait_for_log(hooks, log_path, success, failure, deadline, *, poll_seconds=5, process=None,
                 dialog=None):
    """Poll a log file (or resolver callable).

    Returns "SUCCESS", "FAILURE", "DIALOG" (dialog() returned text), "EXITED" or "TIMEOUT".
    """
    ok = re.compile(success, re.M) if success else None
    bad = re.compile(failure, re.M) if failure else None
    next_dialog = hooks.now()
    while True:
        text = _read_log_candidate(hooks, log_path)
        if bad is not None and bad.search(text):
            return "FAILURE"
        if ok is not None and ok.search(text):
            return "SUCCESS"
        if process is not None and process.poll() is not None:
            return "EXITED"
        if dialog is not None and hooks.now() >= next_dialog:
            next_dialog = hooks.now() + DIALOG_POLL_SECONDS
            if dialog():
                return "DIALOG"
        if hooks.now() >= deadline:
            return "TIMEOUT"
        hooks.sleep(poll_seconds)


# Completion prompts (T43). TexGen and DynDOLOD end with a TaskDialog "Exit <tool>, zip and exit,
# check log or restart?" (strings read from the installed executables). It is the success prompt:
# the one safe answer is the plain exit button. The Zip buttons permanently delete the output
# folder, Check log and Restart keep the tool open, so none of those is ever clicked.
COMPLETION_DIALOGS = {
    "texgen": {"instruction_regex": r"Exit TexGen(?:, zip and exit)?, check log or restart\?",
               "buttons": ("Exit TexGen",)},
    "dyndolod": {"instruction_regex": (
                     r"(?:Exit DynDOLOD(?:, zip and exit)?, check log or restart\?|"
                     r"Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log\?)"
                 ),
                 "buttons": ("Save and Exit", "Save & Exit", "Exit DynDOLOD"),
                 # DynDOLOD writes its log file only on save, so this end-of-generation prompt
                 # (live run 35: no log yet at 13:42) is itself the proof of completion.
                 "proof_regex": r"Save DynDOLOD plugins, save plugins and zip output"}}
_UNSAFE_BUTTON = re.compile(r"(?i)zip|check log|restart|ignore|cancel|close")


def completion_button(tool, text):
    """Button to click for a tool's completion prompt, or "" for any other dialog text.

    `text` is the UIA probe text: "tool dialog: <title>: <instruction> | <content> [buttons: a, b]".
    The instruction must match the tool's completion prompt and the safe button must be present.
    """
    spec = tool.get("completion_dialog")
    if not spec or not text:
        return ""
    head, _, tail = str(text).partition(" [buttons: ")
    if not tail.endswith("]") or not re.search(spec["instruction_regex"], head.split(" | ")[0]):
        return ""
    present = {name.strip().casefold(): name.strip() for name in tail[:-1].split(", ")}
    for wanted in spec["buttons"]:
        if _UNSAFE_BUTTON.search(wanted):
            continue
        if wanted.casefold() in present:
            return present[wanted.casefold()]
    return ""


def log_confirms_completion(hooks, tool, *, attempts=3, pause=2, prompt=""):
    """True when the tool log shows success and no failure. A tool that wrote no log at all is
    confirmed by `completion_ready()` (its output folder holds files); a failure line never is."""
    ok = re.compile(tool["success_regex"], re.M) if tool.get("success_regex") else None
    bad = re.compile(tool["failure_regex"], re.M) if tool.get("failure_regex") else None
    for index in range(attempts):
        text = _read_log_candidate(hooks, tool["log_path"])
        if bad is not None and bad.search(text):
            return False
        if ok is not None and ok.search(text):
            return True
        if not text.strip():
            proof = (tool.get("completion_dialog") or {}).get("proof_regex")
            if proof and re.search(proof, str(prompt)):
                return True  # no log yet (DynDOLOD writes it on save): the end prompt is the proof
            ready = tool.get("completion_ready")
            if callable(ready) and ready():
                return True
        if index + 1 < attempts:
            hooks.sleep(pause)
    return False


def run_ui(hooks, spec, label):
    result = hooks.uia.run(spec)
    if not isinstance(result, dict) or not result.get("ok"):
        failed = [s for s in (result or {}).get("steps", []) if not s.get("ok")]
        detail = failed[0].get("error") if failed else "no result"
        error = AutogenError(f"UI_STEP_FAILED: {label}: {detail}")
        error.ui_tree = normalize_ui_tree((result or {}).get("tree"))
        raise error
    return result


def normalize_ui_tree(tree, limit=500):
    """Flat list of dict rows (names, AutomationIds, control types) from a UIA tree dump."""
    rows = []
    stack = [tree]
    while stack:
        item = stack.pop(0)
        if isinstance(item, (list, tuple)):
            stack = list(item) + stack
        elif isinstance(item, dict):
            rows.append({str(k): v for k, v in item.items()})
        if len(rows) >= limit:
            break
    return rows


def _wait_process_exit(proc, timeout_seconds):
    """Wait up to timeout_seconds for a Popen-like process to exit. Returns True when exited."""
    if proc is None:
        return True
    if proc.poll() is not None:
        return True
    wait_fn = getattr(proc, "wait", None)
    if not callable(wait_fn):
        return False
    try:
        wait_fn(timeout=max(1, int(timeout_seconds)))
    except subprocess.TimeoutExpired:
        return proc.poll() is not None
    return proc.poll() is not None


def set_aside_old_log(log_path):
    """Move a previous session's log (plain path only) to `<stem>.prev<ext>`, failing closed.

    Only the newest aside log is kept (older `<stem>.prev*<ext>` files are deleted first, so
    names never collide or pile up). If the old log still exists after a failed rename it could
    confirm this run, so LOG_NOT_SET_ASIDE is raised. Returns the aside path or "".
    """
    if not isinstance(log_path, (str, os.PathLike)) or not str(log_path):
        return ""
    path = Path(log_path)
    if not path.is_file():
        return ""
    aside = path.with_name(f"{path.stem}.prev{path.suffix}")
    for old in path.parent.glob(f"{path.stem}.prev*{path.suffix}"):
        if old != aside:
            try:
                old.unlink()
            except OSError:
                pass  # a locked older aside log must not block this run
    try:
        os.replace(path, aside)
        return str(aside)
    except OSError as exc:
        if path.exists():
            raise AutogenError(f"LOG_NOT_SET_ASIDE: {path}: {type(exc).__name__}") from exc
        return ""


def check_switches(tool):
    """Raise UNSUPPORTED_SWITCH for an argument no `allowed_switches` regex fully matches."""
    allowed = tool.get("allowed_switches")
    if allowed is None:
        return
    for arg in tool.get("args", []):
        if not any(re.fullmatch(pattern, str(arg)) for pattern in allowed):
            raise AutogenError(f"UNSUPPORTED_SWITCH: {tool['label']}: {arg}")


def check_final_log(hooks, tool, *, attempts=3, pause=2):
    """After the tool exited: no `final_log["errors"]` line and every `final_log["required"]` line.

    DynDOLOD and TexGen write their log when they close (Messages help page), so this read, not the
    polling during the run, is the evidence. Returns the matched required lines."""
    spec = tool.get("final_log")
    if not spec:
        return []
    bad = re.compile(spec["errors"], re.M) if spec.get("errors") else None
    # A log written only on save was never polled: the run's own failure lines count here too.
    fail = re.compile(tool["failure_regex"], re.M) if tool.get("failure_regex") else None
    missing = list(spec.get("required", ()))
    for index in range(attempts):
        text = _read_log_candidate(hooks, tool["log_path"])
        hit = (bad.search(text) if bad is not None else None) or (fail.search(text) if fail is not None else None)
        if hit:
            raise AutogenError(f"LOG_ERROR: {tool['label']}: {hit.group(0).strip()[:300]}")
        missing = [p for p in spec.get("required", ()) if not re.search(p, text, re.M)]
        if not missing:
            return list(spec.get("required", ()))
        if index + 1 < attempts:
            hooks.sleep(pause)
    raise AutogenError(f"LOG_INCOMPLETE: {tool['label']}: missing {missing[0]}")


def run_gui_tool(hooks, tool, *, evidence_path):
    """Run one GUI generator end to end.

    tool keys: label, exe, args, process, title_regex, setup_steps, start_steps,
    finish_steps, log_path, success_regex, failure_regex, timeout_seconds,
    idle_wait_seconds, optional allowed_switches and final_log (checked before launch and after
    exit). Returns the evidence dict (status SUCCESS).
    """
    label = tool["label"]
    started = hooks.now()
    deadline = started + int(tool.get("timeout_seconds", 3600))
    exit_wait = int(tool.get("exit_wait_seconds", 60))
    evidence = {"tool": label, "status": "RUNNING", "args": list(tool.get("args", []))}
    proc = None
    try:
        check_switches(tool)
        evidence["guard"] = guard(hooks, label, idle_wait_seconds=int(tool.get("idle_wait_seconds", 0)))
        if hooks.launch is None:
            raise AutogenError(f"NO_LAUNCHER: {label}")
        evidence["old_log"] = set_aside_old_log(tool.get("log_path"))
        proc = hooks.launch(tool["exe"], list(tool.get("args", [])))
        base = {"process": tool.get("process", ""), "title_regex": tool.get("title_regex", ""),
                "timeout": int(tool.get("ui_timeout_seconds", 120))}
        if tool.get("error_pane"):
            base["error_pane"] = tool["error_pane"]  # modal error box: the driver fails within seconds
        launched_pid = getattr(proc, "pid", None)
        if isinstance(launched_pid, int) and launched_pid > 0:
            base["root_pid"] = launched_pid  # the window may belong to a child of the launcher
        steps = ([{"op": "wait_window"}] + list(tool.get("setup_steps", []))
                 + list(tool.get("start_steps", [])))
        run_ui(hooks, dict(base, steps=steps), label + " start")
        seen = []
        probe = getattr(hooks.uia, "dialog", None)

        def dialog():
            try:
                text = probe(dict(base)) if callable(probe) else ""
            except Exception:  # noqa: BLE001 (a failed advisory scan never aborts the run)
                text = ""
            if text:
                seen.append(text)
            return text

        outcome = wait_for_log(hooks, tool["log_path"], tool.get("success_regex"),
                               tool.get("failure_regex"), deadline, process=proc,
                               poll_seconds=int(tool.get("poll_seconds", 5)),
                               dialog=dialog if callable(probe) else None)
        evidence["log_outcome"] = outcome
        clicked = ""

        def answer_completion(text):
            """Click the safe exit button of the tool's own completion prompt; "" for anything else."""
            button = completion_button(tool, text)
            instruction = str(text).partition(" [buttons: ")[0].split(" | ")[0]
            if not button or not log_confirms_completion(hooks, tool, prompt=instruction):
                return ""
            evidence["completion_dialog"] = {"text": text, "clicked": button}
            hooks.lease(label + " completion")
            # Strip error_pane: the completion prompt shares the dialog pane with Exit, so
            # Drive-Window.ps1 would abort on it when clicking another button such as Save and Exit.
            click_base = {k: v for k, v in base.items() if k != "error_pane"}
            run_ui(hooks, dict(click_base, steps=[{"op": "click", "name": button, "timeout": 30}]),
                   label + " completion")
            return button

        if outcome == "DIALOG":
            # Only the tool's own success prompt is answered, and only its plain exit button; any
            # other message box is evidence, never answered (Ignore is not ours to press).
            clicked = answer_completion(seen[-1])
            if not clicked:
                evidence["dialog"] = seen[-1]
                raise AutogenError(f"TOOL_DIALOG: {label}: {seen[-1]}")
        elif outcome != "SUCCESS":
            raise AutogenError(f"GENERATION_{outcome}: {label}")
        elif callable(probe):
            # The log can show completion before the first dialog poll: answer the prompt if it is up.
            try:
                late = probe(dict(base)) or ""
            except Exception:  # noqa: BLE001
                late = ""
            clicked = answer_completion(late) if late else ""
        if not clicked:
            hooks.lease(label + " finish")
            run_ui(hooks, dict(base, steps=list(tool.get("finish_steps", []))), label + " finish")
        if callable(getattr(proc, "wait", None)) and not _wait_process_exit(proc, exit_wait):
            hooks.terminate(proc.pid)
            _wait_process_exit(proc, min(15, exit_wait))
            raise AutogenError(f"EXIT_TIMEOUT: {label}: process did not exit after finish")
        # `proc` is the launcher: for the MO2 `ModOrganizer.exe run` hooks it is MO2's own result, not
        # TexGen's or DynDOLOD's exit code, and no MO2 interface exposes the tool's code [INFERENCE:
        # MO2 source not on this machine]. The tool's log (check_final_log) carries the real gate; a
        # direct launch still returns the tool's own exit code.
        code = proc.poll() if proc is not None else None
        evidence["exit_code"] = code
        if isinstance(code, int) and code != 0:
            raise AutogenError(f"TOOL_EXIT_CODE: {label}: {code}")
        evidence["final_log"] = check_final_log(hooks, tool)
        evidence["status"] = "SUCCESS"
        return evidence
    except AutogenError as exc:
        evidence["status"] = "FAILED"
        evidence["error"] = str(exc)
        if getattr(exc, "ui_tree", None):
            evidence["ui_tree"] = exc.ui_tree
        raise
    finally:
        if proc is not None and proc.poll() is None and evidence["status"] != "SUCCESS":
            hooks.terminate(proc.pid)  # only a process this run launched
            _wait_process_exit(proc, exit_wait)
        evidence["seconds"] = round(hooks.now() - started, 1)
        try:
            evidence_path = Path(evidence_path)
            evidence_path.parent.mkdir(parents=True, exist_ok=True)
            evidence_path.write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n",
                                     encoding="utf-8", newline="\n")
        except OSError:
            pass


def _tree_hashes(root: Path):
    rows = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows[path.relative_to(root).as_posix()] = digest
    return rows


def install_output(ctx, snapshot, restore, produced: Path, mod_name: str, *,
                   schema: str, fingerprint: str, extra=None, receipt_name=".modops-autogen.json"):
    """Replace mods/<mod_name> by `produced` through a snapshot and a hashed receipt.

    snapshot/restore are modops.snapshot and modops.restore (passed in to avoid a
    circular import). A failure restores the snapshot and re-raises.
    """
    if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")):
        raise AutogenError(f"OUTPUT_EMPTY: {mod_name}")
    files = _tree_hashes(produced)
    target = ctx.mo2 / "mods" / mod_name
    if target.is_symlink():
        raise AutogenError(f"OUTPUT_TARGET_IS_LINK: {mod_name}")
    snap = snapshot(ctx, mods=[mod_name])
    stage = target.with_name(target.name + ".modops-new")
    from modops_shared import aside_owner
    with aside_owner(target):  # another process's recovery leaves the asides alone
        try:
            if stage.exists():
                shutil.rmtree(stage)
            shutil.copytree(produced, stage)
            receipt = {"schema": schema, "input_fingerprint": fingerprint, "files": files}
            receipt.update(extra or {})
            (stage / receipt_name).write_text(json.dumps(receipt, indent=1, sort_keys=True) + "\n",
                                              encoding="utf-8", newline="\n")
            if target.exists():
                old = target.with_name(target.name + ".modops-old")
                if old.exists():
                    shutil.rmtree(old)
                os.replace(target, old)
                try:
                    os.replace(stage, target)
                except OSError:
                    os.replace(old, target)
                    raise
                shutil.rmtree(old, ignore_errors=True)
            else:
                os.replace(stage, target)
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            restore(snap)
            raise
    return {"mod": mod_name, "files": len(files), "snapshot": str(snap)}


def read_state(path: Path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_state(path: Path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
