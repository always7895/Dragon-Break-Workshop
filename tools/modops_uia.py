"""Windows UI Automation seam for unattended GUI generators."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "uia" / "Drive-Window.ps1"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
OPS = frozenset(("wait_window", "check", "select", "click", "set_text", "exists", "close", "dialog"))


def validate_spec(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list):
        raise ValueError("UI spec needs a steps list")
    for step in spec["steps"]:
        if not isinstance(step, dict) or step.get("op") not in OPS:
            raise ValueError("unknown UI op: " + repr(step))
        if step["op"] not in ("wait_window", "close", "dialog") and not any(
                step.get(k) for k in ("id", "name", "ids", "names")):
            raise ValueError("UI step needs an element name or AutomationId: " + repr(step))
        if "timeout" in step and (type(step["timeout"]) is not int or step["timeout"] <= 0):
            raise ValueError("UI step timeout must be a positive int: " + repr(step))
    if not spec.get("process") and not spec.get("title_regex"):
        raise ValueError("UI spec must name a process or a title pattern; never an arbitrary window")
    return spec


def task_dialog_text(rows):
    """Format Win32 TaskDialog (class '#32770') rows into one line, or '' when absent."""
    dialogs, current = [], None
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        if str(row.get("class") or "") == "#32770" and "Window" in str(row.get("type") or "Window"):
            current = {"title": str(row.get("name") or ""), "instruction": "", "content": [], "buttons": []}
            dialogs.append(current)
            continue
        if current is None:
            continue
        kind, ident, name = str(row.get("type") or ""), str(row.get("id") or ""), str(row.get("name") or "")
        if not name or ident == "MainInstructionIcon":
            continue
        if ident == "MainInstruction":
            current["instruction"] = name
        elif kind.endswith("Button"):
            current["buttons"].append(name)
        elif kind.endswith(("Text", "Hyperlink")) or ident.startswith("Content"):
            current["content"].append(name)
    return " || ".join(
        f"{d['title']}: {d['instruction']}"
        + (f" | {' '.join(' '.join(d['content']).split())}" if d["content"] else "")
        + f" [buttons: {', '.join(d['buttons'])}]"
        for d in dialogs
    )


class UiaPowerShell:
    def __init__(self, *, runner=subprocess.run, powershell=POWERSHELL, script=SCRIPT):
        self.runner, self.powershell, self.script = runner, powershell, script

    def run(self, spec):
        validate_spec(spec)
        with tempfile.TemporaryDirectory(prefix="modops-uia-") as folder:
            path = Path(folder) / "spec.json"
            path.write_text(json.dumps(spec), encoding="utf-8")
            cmd = [self.powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-File", str(self.script), "-SpecPath", str(path)]
            default = int(spec.get("timeout", 60))
            timeout = sum(int(step.get("timeout", default)) for step in spec["steps"]) + 30
            result = self.runner(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        text = (result.stdout or "").strip()
        try:
            return json.loads(text.splitlines()[-1]) if text else {"ok": False, "steps": []}
        except (ValueError, IndexError):
            return {"ok": False, "steps": [{"op": "parse", "ok": False, "error": "unreadable UI output"}]}

    def dialog(self, spec):
        """One bounded, read-only scan for a tool message box (never clicks)."""
        prefix = "tool dialog: "
        try:
            result = self.run(dict(spec, steps=[{"op": "dialog"}], timeout=20))
        except Exception:  # noqa: BLE001
            return ""
        if not isinstance(result, dict) or result.get("ok"):
            return ""
        for step in result.get("steps", []):
            error = str(step.get("error") or "") if isinstance(step, dict) else ""
            if isinstance(step, dict) and step.get("op") == "dialog" and error.startswith(prefix):
                text = task_dialog_text(step.get("dialog_rows"))
                return prefix + text if text else error
        return ""
