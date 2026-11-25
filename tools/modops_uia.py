"""Windows UI Automation seam for unattended GUI generators.

`UiaPowerShell.run(spec)` writes the JSON spec to a temp file and runs
tools/uia/Drive-Window.ps1 under PowerShell 5.1 (System.Windows.Automation,
no third-party modules). Tests replace it with any object that has run(spec).
"""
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
        if step["op"] not in ("wait_window", "close", "dialog") and not (
                step.get("id") or step.get("name") or step.get("ids") or step.get("names")):
            raise ValueError("UI step needs an element name or AutomationId: " + repr(step))
        if "timeout" in step and (type(step["timeout"]) is not int or step["timeout"] <= 0):
            raise ValueError("UI step timeout must be a positive int: " + repr(step))
    if not spec.get("process") and not spec.get("title_regex"):
        raise ValueError("UI spec must name a process or a title pattern; never an arbitrary window")
    return spec



def task_dialog_text(rows):
    """Format the rows of a Win32 TaskDialog (class "#32770") into one line.

    The window title, its MainInstruction text, the content text (links and plain text) and the
    button captions. Returns "" when the rows hold no #32770 window. Pure, so the T41 fixture
    (modops-lod-auto.json ui_tree) can be replayed offline.
    """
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
    out = []
    for item in dialogs:
        text = item["title"] + ": " + item["instruction"]
        if item["content"]:
            text += " | " + " ".join(" ".join(item["content"]).split())
        out.append(text + " [buttons: " + ", ".join(item["buttons"]) + "]")
    return " || ".join(out)

class UiaPowerShell:
    def __init__(self, *, runner=subprocess.run, powershell=POWERSHELL, script=SCRIPT):
        self.runner = runner
        self.powershell = powershell
        self.script = script

    def run(self, spec):
        validate_spec(spec)
        with tempfile.TemporaryDirectory(prefix="modops-uia-") as folder:
            path = Path(folder) / "spec.json"
            path.write_text(json.dumps(spec), encoding="utf-8")
            command = [self.powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(self.script), "-SpecPath", str(path)]
            default = int(spec.get("timeout", 60))
            timeout = sum(int(step.get("timeout", default)) for step in spec["steps"]) + 30
            result = self.runner(command, capture_output=True, text=True, timeout=timeout, check=False)
        text = (result.stdout or "").strip()
        try:
            return json.loads(text.splitlines()[-1]) if text else {"ok": False, "steps": []}
        except (ValueError, IndexError):
            return {"ok": False, "steps": [{"op": "parse", "ok": False, "error": "unreadable UI output"}]}

    def dialog(self, spec):
        """One bounded, read-only scan for a tool message box (never clicks).

        Returns the dialog text, or "" when there is none or the scan itself failed or timed
        out: an advisory probe must never abort a generator that is still working.
        """
        prefix = "tool dialog: "
        try:
            result = self.run(dict(spec, steps=[{"op": "dialog"}], timeout=20))
        except Exception:  # noqa: BLE001 (TimeoutExpired, OSError, unreadable output)
            return ""
        if not isinstance(result, dict) or result.get("ok"):
            return ""
        for step in result.get("steps", []):
            error = str(step.get("error") or "") if isinstance(step, dict) else ""
            if isinstance(step, dict) and step.get("op") == "dialog" and error.startswith(prefix):
                text = task_dialog_text(step.get("dialog_rows"))
                return prefix + text if text else error
        return ""
