import json, subprocess, tempfile
from pathlib import Path
from modops_tool_engine import ROOT
from modops_shared import use_shared
use_shared(globals())
SCRIPT = ROOT / 'tools/uia/Drive-Window.ps1'
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
load_consts(globals(), "uiqa")
def validate_spec(spec):
    ban(ndict(spec) or nlist(spec.get("steps")), "UI spec needs a steps list")
    for step in spec["steps"]:
        ban(ndict(step) or gnin(step, "op", OPS), "unknown UI op: " + repr(step))
        if vnin(step, "op", _UIA_NO_ID_OPS) and nany(map(step.get, _UIA_ID_KEYS)):
            raise ValueError("UI step needs an element name or AutomationId: " + repr(step))
        ban("timeout" in step and (nint(step["timeout"]) or vle(step, "timeout", 0)), "UI step timeout must be a positive int: " + repr(step))
    ban(ng(spec, "process") and ng(spec, "title_regex"), "UI spec must name a process or a title pattern; never an arbitrary window")
    return spec
def task_dialog_text(rows):
    dialogs = []
    current = None
    for row in rows or ():
        if ndict(row): continue
        if gs_o(row, "class") == "#32770" and "Window" in str(gor(row, "type", "Window")):
            current = mk('title instruction content buttons', gs_o(row, "name"), "", [], [])
            dialogs.append(current)
            continue
        if current is None: continue
        kind = gs_o(row, "type")
        ident = gs_o(row, "id")
        if not (name := gs_o(row, "name")) or ident == "MainInstructionIcon": continue
        if ident == "MainInstruction": current["instruction"] = name
        elif kind.endswith("Button"): vapp(current, "buttons", name)
        elif kind.endswith(_QT3011) or ident.startswith("Content"): vapp(current, "content", name)
    return " || ".join(f"{d['title']}: {d['instruction']}" + (f" | {j1(j1(d['content']).split())}" if d["content"]
            else "") + ' [buttons: %s]' % jc(d['buttons']) for d in dialogs)
class UiaPowerShell:
    def __init__(self, *, runner=subprocess.run, powershell=POWERSHELL, script=SCRIPT): self.runner, self.powershell, self.script = runner, powershell, script
    def run(self, spec):
        validate_spec(spec)
        with tempfile.TemporaryDirectory(prefix="modops-uia-") as folder:
            path = Path(folder, 'spec.json')
            path.write_text(json.dumps(spec), "utf-8")
            cmd = [self.powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(self.script), "-SpecPath", str(path)]
            default = gi(spec, "timeout", 60)
            timeout = sum(int(step.get("timeout", default)) for step in spec["steps"]) + 30
            result = self.runner(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        text = (result.stdout or "").strip()
        try: return json.loads(text.splitlines()[-1]) if text else {"ok": False, "steps": []}
        except (ValueError, IndexError): return _UIA_PARSE_ERR
    def dialog(self, spec):
        prefix = "tool dialog: "
        try: result = self.run(mku(spec, 'steps timeout', [{"op": "dialog"}], 20))
        except Exception:  # noqa: BLE001
            return ""
        if ndict(result) or result.get("ok"): return ""
        for step in gl(result, "steps"):
            error = gs_o(step, "error") if is_dict(step) else ""
            if is_dict(step) and geq(step, "op", "dialog") and error.startswith(prefix):
                text = task_dialog_text(step.get("dialog_rows"))
                return prefix + text if text else error
        return ""
