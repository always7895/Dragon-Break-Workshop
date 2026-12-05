"""Shared Pillar-2 tool helpers: config/tools manifests, the lazy modops import, guards and the offline idle check."""
from __future__ import annotations
import functools, json, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")
@functools.lru_cache(maxsize=None)
def manifest(name, kind="tools"): return json.loads((ROOT / "config" / kind / f"{name}.json").read_text(encoding="utf-8"))
def rows(items): return tuple(tuple(r) for r in items)
def modops(): return __import__("modops")
def need(cond, msg, exc=ValueError):
    if not cond: raise exc(msg)
def require_idle(task):
    from modops_worldqa import mo2_running
    need(not (mo2_running() or modops().skyrim_running()), f"close MO2 and Skyrim before {task}")
