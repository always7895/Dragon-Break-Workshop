"""Pandora patch activation and post-generation verification.

Pandora keeps one flag per behavior patch in Pandora_Engine/ActiveMods.json. The
pinned release has no command-line option to choose patches (only --auto_run,
--auto_close, --output, --tesv and --skyrim_debug64), so the toolkit writes the
file before each run. Patches shipped by an enabled non-Pandora mod are always
active. Patches built into Pandora follow the Nemesis "auto" rule of their
info.ini (activate when that plugin or file is present) or an explicit entry in
the catalogue "pandora_patches" block. After generation every active patch with a
verify rule must leave its mark in the output graphs, otherwise PANDORA_PATCH_MISSING.

Pandora writes only the "character" project to the --output folder. Creature
projects (giant) and the first-person files are written through the MO2 virtual
file system into MO2's overwrite folder, so adopt_overwrite_outputs() moves those
fresh .hkx files into the output mod before verification.
"""
from __future__ import annotations

import configparser
import json
import os
from pathlib import Path

PANDORA_BASE_PREFIX = "pandora behaviour engine"
ACTIVE_FILE = Path("Pandora_Engine") / "ActiveMods.json"
# Folders of a patch that do not name a behavior graph.
NON_GRAPH_DIRS = {"animationdatasinglefile", "defaultfemale", "defaultmale", "_1stperson"}
ENGINE_DIRS = ("Nemesis_Engine", "Pandora_Engine")


class PandoraPatchMissing(RuntimeError):
    """A patch marked active left no trace in the generated graphs."""


def _read_info(path: Path) -> dict:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string("[i]\n" + path.read_text(encoding="utf-8-sig", errors="replace"))
    except configparser.Error:
        return {}
    return {k.casefold(): v.strip() for k, v in parser["i"].items()}


def discover_patches(mods_dir: Path, enabled_mods):
    """Return {code: patch} for every Pandora/Nemesis patch folder of an enabled mod."""
    patches = {}
    for mod in enabled_mods:
        for engine in ENGINE_DIRS:
            root = mods_dir / mod / engine / "mod"
            if not root.is_dir():
                continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                code = folder.name.casefold()
                builtin = mod.casefold().startswith(PANDORA_BASE_PREFIX)
                if builtin and code in patches and not patches[code]["builtin"]:
                    # One code, one patch: a copy shipped by an enabled mod (TK Dodge RE's
                    # tkuc) wins over the same-code Pandora built-in, whatever the mod
                    # order, so the code is active once and never twice.
                    continue
                info = _read_info(folder / "info.ini") if (folder / "info.ini").is_file() else {}
                graphs = sorted(d.name.casefold() for d in folder.iterdir()
                                if d.is_dir() and d.name.casefold() not in NON_GRAPH_DIRS)
                patches[code] = {
                    "code": code, "mod": mod, "name": info.get("name", code),
                    "auto": info.get("auto", ""), "hidden": info.get("hidden", "").casefold() == "true",
                    "builtin": builtin,
                    "graphs": graphs, "folder": str(folder),
                }
    return patches


def _auto_satisfied(auto, plugins, file_exists):
    value = (auto or "").strip()
    if not value or value.casefold() == "null":
        return False
    low = value.casefold()
    if low.endswith((".esp", ".esm", ".esl")):
        return low in plugins
    return bool(file_exists(value.replace("\\", "/")))


def desired_active(patches, spec, plugins, file_exists):
    """Return ({code: reason}, [codes forced off]) for the patches that must be active."""
    spec = spec or {}
    activate = {str(c).casefold() for c in spec.get("activate", [])}
    deactivate = {str(c).casefold() for c in spec.get("deactivate", [])}
    plugins = {str(p).casefold() for p in plugins}
    chosen = {}
    for code, patch in sorted(patches.items()):
        if code in deactivate or patch["hidden"]:
            continue
        if not patch["builtin"]:
            chosen[code] = "shipped by " + patch["mod"]
        elif code in activate:
            chosen[code] = "catalogue pandora_patches.activate"
        elif _auto_satisfied(patch["auto"], plugins, file_exists):
            chosen[code] = "auto condition present: " + patch["auto"]
    return chosen, sorted(deactivate & set(patches))


def check_spec(plan, spec):
    """Offline sanity check of every active patch before Pandora runs.

    Each active patch needs a verify rule or an explicit "no_check" reason. A
    graph named by a rule must be a graph folder of that very patch, so a wrong
    assumption fails here (cheap) and not after a 30 minute generation. Returns
    (errors, unchecked): errors are rules contradicting the patch files,
    unchecked are active patches without any rule (reported, not fatal).
    """
    rules = {str(c).casefold(): v for c, v in ((spec or {}).get("verify") or {}).items()}
    errors, unchecked = [], []
    for code in plan["active"]:
        rule = rules.get(code)
        if not isinstance(rule, dict):
            unchecked.append(code)
            continue
        wanted = [str(g).casefold() for g in rule.get("graphs", [])]
        keys = rule.get("key_strings", [])
        if not (wanted or keys or rule.get("no_check")):
            errors.append(f"{code}: verify rule has no graphs, key_strings or no_check reason")
        patch = (plan.get("patches") or {}).get(code)
        if patch is not None:
            errors += [f"{code}: graph {g} is not a graph folder of the patch {patch['graphs']}"
                       for g in wanted if g not in patch["graphs"]]
    return errors, unchecked


def adopt_overwrite_outputs(overwrite: Path, output: Path):
    """Move the .hkx files Pandora wrote through the MO2 VFS into the output mod.

    Called right after a Pandora run, when stale overwrite behaviors are already
    removed, so every actors .hkx in overwrite belongs to this run.
    """
    moved = []
    root = overwrite / "meshes" / "actors"
    if not root.is_dir():
        return moved
    for path in sorted(root.rglob("*.hkx")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(overwrite)
        target = output / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, target)
        moved.append(rel.as_posix())
    for directory in sorted([p for p in root.rglob("*") if p.is_dir()] + [root],
                            key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass
    return moved


def merge_active_mods(existing, codes, off=()):
    """Merge into an ActiveMods.json list; unknown codes get the next priority."""
    rows = [dict(r) for r in existing if isinstance(r, dict) and "code" in r]
    seen = {r["code"].casefold(): r for r in rows}
    top = max([int(r.get("priority", 0)) for r in rows] + [0])
    for code in sorted(codes):
        row = seen.get(code)
        if row is None:
            top += 1
            row = {"code": code, "active": True, "priority": top}
            rows.append(row)
            seen[code] = row
        row["active"] = True
    for code in off:
        if code in seen:
            seen[code]["active"] = False
    return rows


def active_set(rows):
    return sorted(r["code"].casefold() for r in rows if r.get("active"))


def prepare_active_mods(output: Path, mods_dir: Path, enabled_mods, plugins, spec, dry=False):
    """Write ActiveMods.json for the next run. Return the plan used in the receipt."""
    patches = discover_patches(mods_dir, enabled_mods)

    def file_exists(rel):
        return any((mods_dir / m / rel).is_file() for m in enabled_mods)

    chosen, off = desired_active(patches, spec, plugins, file_exists)
    path = output / ACTIVE_FILE
    try:
        existing = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    except (OSError, ValueError):
        existing = []
    if not isinstance(existing, list):
        existing = []
    rows = merge_active_mods(existing, chosen, off)
    changed = rows != existing
    if changed and not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    return {"active": active_set(rows), "chosen": chosen, "changed": changed,
            "patches": {c: patches[c] for c in active_set(rows) if c in patches}}


def verify_output(output: Path, plan, spec):
    """Raise PandoraPatchMissing unless each verified active patch shows up.

    The catalogue "pandora_patches.verify" block names, per patch code, the
    output graphs that must exist ("graphs", file stem) and strings that must
    occur in at least one output graph ("key_strings"). Only active patches are
    checked; an inactive patch is never claimed.
    """
    spec = spec or {}
    meshes = output / "meshes"
    graphs = {}
    if meshes.is_dir():
        for p in meshes.rglob("*"):
            if p.is_file() and p.suffix.casefold() in (".hkx", ".xml"):
                graphs.setdefault(p.stem.casefold(), []).append(p)
    rules = {str(c).casefold(): v for c, v in (spec.get("verify") or {}).items()}
    missing, blobs = [], {}
    try:
        saved = json.loads((output / ACTIVE_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, list):
        now = set(active_set(saved))
        missing += [f"{c}: not active in ActiveMods.json after the run"
                    for c in plan["active"] if c not in now]

    def blob(path):
        if path not in blobs:
            blobs[path] = path.read_bytes()
        return blobs[path]

    for code in plan["active"]:
        rule = rules.get(code)
        if not rule:
            continue
        for graph in rule.get("graphs", []):
            if str(graph).casefold() not in graphs:
                missing.append(f"{code}: graph {graph} absent from output")
        for text in rule.get("key_strings", []):
            needle = str(text).encode("utf-8")
            if not any(needle in blob(p) for files in graphs.values() for p in files):
                missing.append(f"{code}: key string {text} not in any output graph")
    if missing:
        raise PandoraPatchMissing("PANDORA_PATCH_MISSING " + "; ".join(missing))
    return sorted(c for c in plan["active"] if c in rules)
