import os
from modops_vfs_engine import (SAVE_MAGIC, Cursor, SaveFormatError, _linked, collect_save_plugins,
    save_details)
def parse_ess_plugins(path): return (d := save_details(path))["full"] + d["light"], d["verified"]
def save_blocker(ctx, plugin, *, owner_override=False, inventory=None, all_profiles=False):
    plugins, unknown, _ = collect_save_plugins(ctx, all_profiles=all_profiles) if inventory is None else inventory
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if unknown else "SAVE_REFERENCES_PLUGIN" if plugin.casefold() in plugins and not owner_override else None
def newest_save_plugin_sets(ctx): return collect_save_plugins(ctx)[:2]
