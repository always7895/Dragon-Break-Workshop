"""Fail-closed offline TES4/VMAD checks for the active MO2 winning plugins."""
import time
from pathlib import Path
from modops_vfs_engine import (COMPRESSED, MAX_ARRAY, MAX_PROPERTIES,
    MAX_SCRIPT_COUNT, MAX_UNPACKED, PLUGIN_EXTS, VMADReader, VmadError, _decompress,
    _deactivatable, _proven_vmad, gate, ordered_mods, parse_vmad, plugin_paths,
    read_plugin_list, vmad_scan_plugin as scan_plugin)
def profile_winners(ctx): return read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True), plugin_paths(Path(ctx.mo2), Path(ctx.game) if ctx.game else None, ordered_mods(Path(ctx.profile_dir)))
