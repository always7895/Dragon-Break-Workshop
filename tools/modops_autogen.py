"""Unattended LOD (TexGen, xLODGen, DynDOLOD), EasyNPC, HIMBO BodySlide and grass steps.

Owner rule 2026-11-24: no manual work. The only manual step left is the Nexus website
download click (Nexus ToS 11). DynDOLOD Standalone and DynDOLOD Resources are published
only on Nexus (dyndolod.info Downloads links to Nexus), so they are catalogue entries
that reach the click page; xLODGen is a renamed xEdit and is derived from the pinned
official GitHub xEdit release (SHA-256 verified by modops_xedit.ensure_xedit).

Everything runs through seams (modops_gui_run.Hooks) and never starts by itself in a
dry run. The default window names below follow the documented tool workflow and are
overridable per tool in the catalogue block lod_generation.automation; a wrong name
fails closed with evidence instead of guessing.
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess

from modops_gui_run import (AutogenError, Hooks, guard, install_output, read_state,
                            run_gui_tool, sha256_text, write_state)

PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")
OUTPUT_RE = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")
LOD_TOOL_ORDER = ("texgen", "xlodgen", "dyndolod")
DEFAULT_WORLDSPACES = ["Tamriel", "DLC2SolstheimWorld", "DLC01SoulCairn", "DLC2ApocryphaWorld",
                       "DLC01FalmerValley"]
DEFAULT_TOOLS = {
    "texgen": {"exe": "TexGen.exe", "process": "TexGen64", "title_regex": "TexGen",
               "output_mod": "TexGen Output", "log": "Logs/TexGen_SSE_log.txt",
               "success_regex": r"(?m)^.*\bDone\b.*$", "failure_regex": r"(?mi)^.*\bfatal\b.*$",
               "timeout_seconds": 7200},
    "xlodgen": {"exe": "xLODGen.exe", "process": "xLODGen", "title_regex": "LODGen",
                "output_mod": "xLODGen Terrain Output", "log": "xLODGen_log.txt",
                "success_regex": r"(?m)^.*\bDone\b.*$", "failure_regex": r"(?mi)^.*\bfatal\b.*$",
                "timeout_seconds": 7200},
    "dyndolod": {"exe": "DynDOLOD.exe", "process": "DynDOLOD64", "title_regex": "DynDOLOD",
                 "output_mod": "DynDOLOD Output", "log": "Logs/DynDOLOD_SSE_log.txt",
                 "success_regex": r"(?m)^.*\bDone\b.*$", "failure_regex": r"(?mi)^.*\bfatal\b.*$",
                 "timeout_seconds": 10800},
}


def mo2_launcher(ctx):
    """Non-blocking MO2 `run` launcher; the engine owns the returned process."""
    def launch(exe, args):
        command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run",
                   "--arguments", subprocess.list2cmdline(args), str(exe)]
        return subprocess.Popen(command, cwd=ctx.mo2)
    return launch


def default_hooks(ctx):
    from modops_uia import UiaPowerShell
    return Hooks(launch=mo2_launcher(ctx), uia=UiaPowerShell())


def _plugins(folder: Path):
    try:
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES)
    except OSError:
        return []


def enabled_mods(profile_dir: Path):
    path = profile_dir / "modlist.txt"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    return [line[1:] for line in lines if line.startswith("+")]


def plugin_fingerprint(ctx, *, skip=None):
    """Hash of enabled mods in order with their root plugin names and sizes."""
    skip = skip or (lambda name: False)
    rows = []
    for mod in enabled_mods(ctx.profile_dir):
        if skip(mod):
            continue
        for plugin in _plugins(ctx.mo2 / "mods" / mod):
            rows.append([mod, plugin.name, plugin.stat().st_size])
    return sha256_text(rows)


def lod_fingerprint(ctx):
    """LOD-relevant load order: output mods excluded so a finished run stays current."""
    return plugin_fingerprint(ctx, skip=lambda name: bool(OUTPUT_RE.match(name)))


def resolve_output_mod(mods_dir: Path, base: str):
    """Reuse an existing run-suffixed output folder (e.g. "DynDOLOD Output - E115")."""
    try:
        names = sorted(p.name for p in mods_dir.iterdir() if p.is_dir())
    except OSError:
        names = []
    for name in names:
        low = name.casefold()
        if low == base.casefold() or low.startswith(base.casefold() + " - "):
            return name
    return base


def find_tool(mods_dir: Path, exe_name: str, *, max_depth=3):
    """Locate a standalone tool executable in a mod folder (never inside an Output mod)."""
    try:
        mods = sorted(p for p in mods_dir.iterdir() if p.is_dir() and not OUTPUT_RE.match(p.name))
    except OSError:
        return None
    for mod in mods:
        stack = [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                children = sorted(folder.iterdir())
            except OSError:
                continue
            for child in children:
                if child.is_file() and child.name.casefold() == exe_name.casefold():
                    return child
                if child.is_dir() and depth < max_depth:
                    stack.append((child, depth + 1))
    return None


def choose_preset(automation, free_ram_gb):
    """Medium or High per the hardware plan; an explicit catalogue preset wins."""
    forced = automation.get("preset")
    if forced in ("Medium", "High"):
        return forced
    high_ram = float(automation.get("high_min_free_ram_gb", 24))
    return "High" if (free_ram_gb or 0) >= high_ram else "Medium"


def prepare_xlodgen(ctx, ensure_xedit):
    """xLODGen is a renamed xEdit: copy the verified pinned executable under its documented name."""
    xedit = Path(ensure_xedit(ctx))
    target_dir = Path(ctx.tools) / "xlodgen"
    target = target_dir / "xLODGen.exe"
    target_dir.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.stat().st_size != xedit.stat().st_size:
        shutil.copy2(xedit, target)
    return target


def ui_steps(tool, preset, worldspaces):
    """Default UI Automation flow per tool; catalogue ui_* keys override each list."""
    if tool == "dyndolod":
        select = [{"op": "check", "name": w, "state": True, "optional": w != worldspaces[0]}
                  for w in worldspaces]
        return {"setup_steps": select + [{"op": "click", "name": "OK"},
                                         {"op": "select", "name": preset, "optional": True}],
                "start_steps": [{"op": "click", "name": "OK", "optional": True}],
                "finish_steps": [{"op": "click", "name": "Save and Exit"}]}
    if tool == "xlodgen":
        select = [{"op": "check", "name": w, "state": True, "optional": w != worldspaces[0]}
                  for w in worldspaces]
        return {"setup_steps": select, "start_steps": [{"op": "click", "name": "Generate"}],
                "finish_steps": [{"op": "click", "name": "Save and Exit"}]}
    return {"setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
            "finish_steps": [{"op": "click", "name": "Exit"}]}


def build_lod_tools(ctx, automation, paths, work: Path, preset):
    """Ordered tool descriptions for texgen, xlodgen, dyndolod."""
    worldspaces = list(automation.get("worldspaces") or DEFAULT_WORLDSPACES)
    tools = []
    for key in LOD_TOOL_ORDER:
        default = DEFAULT_TOOLS[key]
        override = (automation.get("tools") or {}).get(key, {})
        exe = Path(paths[key])
        out = work / key
        flow = ui_steps(key, preset, worldspaces)
        for name in ("setup_steps", "start_steps", "finish_steps"):
            if isinstance(override.get("ui_" + name), list):
                flow[name] = override["ui_" + name]
        log_rel = override.get("log", default["log"])
        tools.append({
            "key": key, "label": key, "exe": str(exe),
            "args": ["-sse", f'-o:{out}\\', f'-t:{work / "tmp"}\\'],
            "process": override.get("process", default["process"]),
            "title_regex": override.get("title_regex", default["title_regex"]),
            "log_path": str(exe.parent / log_rel),
            "success_regex": override.get("success_regex", default["success_regex"]),
            "failure_regex": override.get("failure_regex", default["failure_regex"]),
            "timeout_seconds": int(override.get("timeout_seconds", default["timeout_seconds"])),
            "idle_wait_seconds": int(automation.get("idle_wait_seconds", 1800)),
            "output_dir": out, "output_mod": override.get("output_mod", default["output_mod"]),
            **flow})
    return tools


def autogen_lod(ctx, spec, hooks: Hooks, *, snapshot, restore, ensure_xedit, free_ram_gb=None,
                execute=True):
    """Generate TexGen, xLODGen and DynDOLOD output unattended. Returns a status dict."""
    automation = (spec or {}).get("automation") or {}
    if not automation.get("enabled"):
        return {"status": "DISABLED"}
    fingerprint = lod_fingerprint(ctx)
    mods = ctx.mo2 / "mods"
    state_path = ctx.profile_dir / "modops-lod-auto.json"
    state = read_state(state_path)
    bases = [t["output_mod"] for t in DEFAULT_TOOLS.values()]
    present = all((mods / resolve_output_mod(mods, b)).is_dir() for b in bases)
    if state.get("input_fingerprint") == fingerprint and present and state.get("status") == "CURRENT":
        return {"status": "CURRENT", "fingerprint": fingerprint}
    standalone_exes = {"texgen": "TexGen.exe", "dyndolod": "DynDOLOD.exe"}
    paths, missing = {}, []
    for key, exe_name in standalone_exes.items():
        found = find_tool(mods, exe_name)
        (paths.__setitem__(key, found) if found else missing.append(exe_name))
    if missing:
        return {"status": "WAITING_FOR_NEXUS_CLICK", "missing": missing,
                "note": "DynDOLOD Standalone and Resources are Nexus-only; the click page lists them"}
    if not execute:
        return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    paths["xlodgen"] = prepare_xlodgen(ctx, ensure_xedit)
    work = ctx.mo2 / "modops" / "autogen" / "lod"
    shutil.rmtree(work, ignore_errors=True)
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    preset = choose_preset(automation, free_ram_gb)
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": {}}
    try:
        for tool in build_lod_tools(ctx, automation, paths, work, preset):
            tool["output_dir"].mkdir(parents=True, exist_ok=True)
            evidence = run_gui_tool(hooks, tool, evidence_path=work / f"{tool['key']}-evidence.json")
            installed = install_output(
                ctx, snapshot, restore, tool["output_dir"],
                resolve_output_mod(mods, tool["output_mod"]),
                schema="modops.lod-auto.v1", fingerprint=fingerprint,
                extra={"tool": tool["key"], "preset": preset})
            result["tools"][tool["key"]] = {"evidence": evidence["status"], **installed}
    except AutogenError as exc:
        result.update(status="FAILED", error=str(exc))
        write_state(state_path, {**result, "input_fingerprint": fingerprint})
        return result
    result["status"] = "CURRENT"
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result


# EasyNPC -----------------------------------------------------------------------------

EASYNPC_DEFAULTS = {
    "exe": "EasyNPC.exe", "process": "EasyNPC", "title_regex": "EasyNPC",
    "output_mod": "EasyNPC Output", "log": "EasyNPC.log",
    "success_regex": r"(?m)^.*\b(Build|Merge) (complete|finished|done)\b.*$",
    "failure_regex": r"(?mi)^.*\b(fatal|unhandled exception)\b.*$", "timeout_seconds": 5400,
    "setup_steps": [{"op": "click", "name": "Load Profile", "optional": True},
                    {"op": "click", "name": "Accept Default Rules", "optional": True}],
    "start_steps": [{"op": "click", "name": "Build"}],
    "finish_steps": [{"op": "click", "name": "Close", "optional": True}, {"op": "close"}],
}


def easynpc_fingerprint(ctx):
    return plugin_fingerprint(ctx, skip=lambda n: bool(OUTPUT_RE.match(n)) or n.casefold().startswith("easynpc"))


def autogen_easynpc(ctx, spec, hooks: Hooks, *, snapshot, restore, execute=True):
    """Regenerate EasyNPC Output only when its inputs changed."""
    spec = spec or {}
    if not spec.get("enabled"):
        return {"status": "DISABLED"}
    mods = ctx.mo2 / "mods"
    fingerprint = easynpc_fingerprint(ctx)
    state_path = ctx.profile_dir / "modops-easynpc-auto.json"
    state = read_state(state_path)
    output_mod = resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"]))
    if state.get("input_fingerprint") == fingerprint and state.get("status") == "CURRENT" \
            and (mods / output_mod).is_dir():
        return {"status": "CURRENT", "fingerprint": fingerprint}
    exe = None
    for root in (ctx.mo2 / "tools", mods):
        exe = find_tool(root, spec.get("exe", EASYNPC_DEFAULTS["exe"])) if root.is_dir() else None
        if exe:
            break
    if exe is None:
        return {"status": "TOOL_MISSING", "note": "EasyNPC executable not found under MO2 tools or mods"}
    if not execute:
        return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    work = ctx.mo2 / "modops" / "autogen" / "easynpc"
    shutil.rmtree(work, ignore_errors=True)
    out = work / "output"
    out.mkdir(parents=True, exist_ok=True)
    cfg = dict(EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS})
    tool = {"label": "easynpc", "exe": str(exe), "args": [f'-o:{out}\\'],
            "process": cfg["process"], "title_regex": cfg["title_regex"],
            "setup_steps": cfg["setup_steps"], "start_steps": cfg["start_steps"],
            "finish_steps": cfg["finish_steps"], "log_path": str(exe.parent / cfg["log"]),
            "success_regex": cfg["success_regex"], "failure_regex": cfg["failure_regex"],
            "timeout_seconds": int(cfg["timeout_seconds"]),
            "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800))}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        evidence = run_gui_tool(hooks, tool, evidence_path=work / "evidence.json")
        installed = install_output(ctx, snapshot, restore, out, output_mod,
                                   schema="modops.easynpc-auto.v1", fingerprint=fingerprint)
        result.update(status="CURRENT", evidence=evidence["status"], **installed)
    except AutogenError as exc:
        result.update(status="FAILED", error=str(exc))
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result


# HIMBO BodySlide ---------------------------------------------------------------------

BODY_PARTS = ("SliderPresets", "SliderGroups")


def _xml_names(folder: Path, tag):
    import xml.etree.ElementTree as ET
    names = []
    if not folder.is_dir():
        return names
    for file in sorted(folder.glob("*.xml")):
        try:
            root = ET.parse(file).getroot()
        except (ET.ParseError, OSError):
            continue
        names += [(file.name, node.attrib["name"]) for node in root.iter()
                  if node.tag == tag and node.attrib.get("name")]
    return names


def resolve_himbo(ctx, body, himbo):
    """Pick the HIMBO preset and the HIMBO/KSA male groups for the missing sets.

    Order: the preset recorded in BodySlide Config.xml or BodySlide.xml (LastPreset),
    then the preset named in a built output's metadata, then the documented default
    preference list. Groups are the SliderGroups whose name mentions himbo or ksa.
    """
    presets, groups = [], []
    for mod in body["source_mods"]:
        root = ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        presets += _xml_names(root / "SliderPresets", "Preset")
        groups += _xml_names(root / "SliderGroups", "Group")
    preset_names = {name for _, name in presets}
    himbo_presets = [n for f, n in presets if "himbo" in f.casefold() or "himbo" in n.casefold()]
    recorded = None
    tool_root = ctx.mo2 / "mods" / body["tool_mod"] / "CalienteTools" / "BodySlide"
    for config in (tool_root / "Config.xml", tool_root / "BodySlide.xml"):
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = re.search(r"<(?:LastPreset|SelectedPreset)>([^<]+)</", text)
        if match and match.group(1).strip() in preset_names and "himbo" in match.group(1).casefold():
            recorded = match.group(1).strip()
            break
    source = "config" if recorded else None
    chosen = recorded
    if not chosen:
        meta = ctx.mo2 / "mods" / body["output_mod"]
        for receipt in sorted(meta.glob(".modops-bodyslide-*.json")):
            try:
                import json
                value = json.loads(receipt.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            name = value.get("preset") if isinstance(value, dict) else None
            if name in himbo_presets:
                chosen, source = name, "output-metadata"
                break
    if not chosen:
        for wanted in himbo.get("preset_preferences", ["HIMBO"]):
            for name in himbo_presets:
                if name.casefold() == str(wanted).casefold():
                    chosen, source = name, "documented-default"
                    break
            if chosen:
                break
    if not chosen and himbo_presets:
        chosen, source = himbo_presets[0], "first-himbo-preset"
    wanted_groups = sorted({n for _, n in groups if re.search(r"(?i)himbo|\bksa\b", n)})
    if not chosen or not wanted_groups:
        return {"status": "UNRESOLVED", "reason": "no HIMBO preset or group in the source mods"}
    return {"status": "OK", "preset": chosen, "groups": wanted_groups, "source": source}


def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    """Build the missing HIMBO groups through the existing merge_missing path."""
    if not isinstance(himbo, dict) or not himbo.get("enabled"):
        return {"status": "DISABLED"}
    picked = resolve_himbo(ctx, body, himbo)
    if picked["status"] != "OK":
        return {"status": "UNVERIFIED", "reason": picked["reason"]}
    config = dict(body, preset=picked["preset"], groups=picked["groups"], merge_missing=True,
                  receipt=himbo.get("receipt", ".modops-bodyslide-additions-himbo.json"))
    try:
        result = run_bodyslide(ctx, config, execute=True, publish=True, runner=runner)
    except ValueError as exc:
        return {"status": "UNVERIFIED", "reason": str(exc)}
    return dict(result, preset=picked["preset"], groups=picked["groups"], source=picked["source"])


# Grass -------------------------------------------------------------------------------

GRASS_READY = ("PASS", "ALREADY_DONE", "PREGENERATED", "CACHE_CLAIMED", "VERIFIED")


def grass_after_verify(ctx, scale, hooks: Hooks, *, grass_precache, fingerprint):
    """Run the grass precache once per input fingerprint after verify passed.

    Never raises: a failure is recorded and play stays possible.
    """
    if not scale.get("grass_precache", False):
        return {"status": "DISABLED"}
    state_path = ctx.profile_dir / "modops-grass-auto.json"
    state = read_state(state_path)
    try:
        current = grass_precache(ctx, execute=False)
    except Exception as exc:  # noqa: BLE001 - evidence only, never blocks play
        return {"status": "SKIPPED", "reason": f"{type(exc).__name__}: {exc}"}
    if current.get("status") in GRASS_READY:
        return {"status": "CURRENT", "cache": current.get("status")}
    if current.get("status") not in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"):
        return {"status": "SKIPPED", "reason": str(current.get("status"))}
    if state.get("fingerprint") == fingerprint and state.get("status") in ("FAILED", "DONE"):
        return {"status": "ALREADY_TRIED", "previous": state.get("status")}
    budget = int(scale.get("grass_timeout_seconds", 10800))
    result = {"fingerprint": fingerprint, "budget_seconds": budget}
    try:
        guard(hooks, "grass precache", idle_wait_seconds=int(scale.get("grass_idle_wait_seconds", 1800)))
        outcome = grass_precache(ctx, execute=True, timeout_seconds=budget)
        result.update(status="DONE", cache=outcome.get("status"))
    except Exception as exc:  # noqa: BLE001
        result.update(status="FAILED", error=f"{type(exc).__name__}: {exc}")
    write_state(state_path, result)
    return result
