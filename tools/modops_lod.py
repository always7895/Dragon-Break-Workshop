"""LOD output status for the owner-run DynDOLOD, TexGen and xLODGen stage.

The official command-line page lists only game mode and path switches for
these tools, so no unattended generation exists. go therefore never starts
them. It reports whether the existing outputs predate the current plugins and
prints the owner steps from the catalogue "lod_generation" block.
"""
from __future__ import annotations

from pathlib import Path

PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")


def _plugins(folder: Path):
    try:
        return [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES]
    except OSError:
        return []


def _matches(name: str, base: str) -> bool:
    """Output mods carry a run suffix, e.g. "DynDOLOD Output - E115"."""
    low, base = name.casefold(), base.casefold()
    return low == base or low.startswith(base + " - ")


def _stamp(folder: Path):
    """Plugin mtimes; outputs without a plugin (TexGen) use their newest file."""
    stamps = [p.stat().st_mtime for p in _plugins(folder)]
    if stamps:
        return stamps
    try:
        files = [p.stat().st_mtime for p in folder.rglob("*") if p.is_file()]
    except OSError:
        files = []
    return [max(files)] if files else []


def lod_status(mods_dir: Path, enabled_mods, spec):
    """Return {status, newer, steps}. STALE means plugins newer than the oldest LOD output."""
    spec = spec or {}
    bases = [str(n) for n in spec.get("outputs", [])]
    try:
        folders = [p.name for p in mods_dir.iterdir() if p.is_dir()]
    except OSError:
        folders = []
    present = sorted(n for n in folders if any(_matches(n, b) for b in bases))
    skip = {n.casefold() for n in present} | {b.casefold() for b in bases}
    result = {"mode": spec.get("mode", "owner-run"), "outputs": present, "newer": [],
              "steps": list(spec.get("steps", []))}
    stamps = []
    for name in present:
        stamps += _stamp(mods_dir / name)
    if not present or not stamps:
        result["status"] = "MISSING"
        return result
    oldest = min(stamps)
    for mod in enabled_mods:
        if mod.casefold() in skip:
            continue
        for plugin in _plugins(mods_dir / mod):
            if plugin.stat().st_mtime > oldest:
                result["newer"].append(mod)
                break
    result["status"] = "STALE" if result["newer"] else "CURRENT"
    return result
