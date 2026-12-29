import json, subprocess, tempfile
from pathlib import Path
from modops_tool_engine import ROOT
from modops_shared import (
    gl, gstr, is_dict, is_list, geq, gnin, j1, jc, mk, ng, nany, ndict, nint, nlist, vapp, vnin,
)
SCRIPT = ROOT / 'tools/uia/Drive-Window.ps1'
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
OPS = frozenset(("wait_window", "check", "select", "click", "set_text", "exists", "close", "dialog"))
def validate_spec(spec):
    if ndict(spec) or nlist(spec.get("steps")): raise ValueError("UI spec needs a steps list")
    for step in spec["steps"]:
        if ndict(step) or gnin(step, "op", OPS): raise ValueError("unknown UI op: " + repr(step))
        if vnin(step, "op", ("wait_window", "close", "dialog")) and nany((step.get(k) for k in ("id", "name", "ids", "names"))):
            raise ValueError("UI step needs an element name or AutomationId: " + repr(step))
        if "timeout" in step and (nint(step["timeout"]) or step["timeout"] <= 0): raise ValueError("UI step timeout must be a positive int: " + repr(step))
    if ng(spec, "process") and ng(spec, "title_regex"): raise ValueError("UI spec must name a process or a title pattern; never an arbitrary window")
    return spec
def task_dialog_text(rows):
    dialogs = []
    current = None
    for row in rows or ():
        if ndict(row): continue
        if str(gstr(row, "class")) == "#32770" and "Window" in str(row.get("type") or "Window"):
            current = mk('title instruction content buttons', str(gstr(row, "name")), "", [], [])
            dialogs.append(current)
            continue
        if current is None: continue
        kind = str(gstr(row, "type"))
        ident = str(gstr(row, "id"))
        name = str(gstr(row, "name"))
        if not name or ident == "MainInstructionIcon": continue
        if ident == "MainInstruction": current["instruction"] = name
        elif kind.endswith("Button"): vapp(current, "buttons", name)
        elif kind.endswith(("Text", "Hyperlink")) or ident.startswith("Content"): vapp(current, "content", name)
    return " || ".join(f"{d['title']}: {d['instruction']}" + (f" | {j1(j1(d['content']).split())}" if d["content"]
            else "") + f" [buttons: {jc(d['buttons'])}]" for d in dialogs)
class UiaPowerShell:
    def __init__(self, *, runner=subprocess.run, powershell=POWERSHELL, script=SCRIPT): self.runner, self.powershell, self.script = runner, powershell, script
    def run(self, spec):
        validate_spec(spec)
        with tempfile.TemporaryDirectory(prefix="modops-uia-") as folder:
            path = Path(folder, 'spec.json')
            path.write_text(json.dumps(spec), "utf-8")
            cmd = [self.powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(self.script), "-SpecPath", str(path)]
            default = int(spec.get("timeout", 60))
            timeout = sum(int(step.get("timeout", default)) for step in spec["steps"]) + 30
            result = self.runner(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        text = (result.stdout or "").strip()
        try: return json.loads(text.splitlines()[-1]) if text else {"ok": False, "steps": []}
        except (ValueError, IndexError): return {"ok": False, "steps": [{"op": "parse", "ok": False, "error": "unreadable UI output"}]}
    def dialog(self, spec):
        prefix = "tool dialog: "
        try: result = self.run({**spec, 'steps': [{"op": "dialog"}], 'timeout': 20})
        except Exception:  # noqa: BLE001
            return ""
        if ndict(result) or result.get("ok"): return ""
        for step in gl(result, "steps"):
            error = str(gstr(step, "error")) if is_dict(step) else ""
            if is_dict(step) and geq(step, "op", "dialog") and error.startswith(prefix):
                text = task_dialog_text(step.get("dialog_rows"))
                return prefix + text if text else error
        return ""
