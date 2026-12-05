"""Read-only Skyrim Special Edition .ess plugin lists."""
import os
from modops_vfs_engine import (SAVE_CACHE_SCHEMA as CACHE_SCHEMA, MAX_COMPRESSED,
    MAX_HEADER, MAX_LIGHT, MAX_NAME, MAX_PIXELS, MAX_UNCOMPRESSED, SAVE_MAGIC,
    Cursor, SaveFormatError, _cache_digest, _cached_inspect, _from_profile_cache,
    _inspect_save, _linked, _load_profile_cache, _recursive_ini_saves,
    collect_save_plugins, save_details, save_roots)
def parse_ess_plugins(path): return (d := save_details(path))["full"] + d["light"], d["verified"]
def save_blocker(ctx, plugin, *, owner_override=False, inventory=None, all_profiles=False):
    plugins, unknown, _ = collect_save_plugins(ctx, all_profiles=all_profiles) if inventory is None else inventory
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if unknown else ("SAVE_REFERENCES_PLUGIN" if plugin.casefold() in plugins and not owner_override else None)
def newest_save_plugin_sets(ctx): return collect_save_plugins(ctx)[:2]
