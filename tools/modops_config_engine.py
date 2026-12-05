"""Shared Pillar-3 settings tables: config/settings-surface manifests read by the INI, MCM and Community Shaders writers."""
from __future__ import annotations
from modops_tool_engine import manifest, rows
def surface(name): return manifest(name, "settings-surface")
def surface_rows(name, key): return rows(surface(name)[key])
