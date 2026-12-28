"""Runtime-fit evidence and evidence-backed quarantine."""
from modops_vfs_engine import _inventory, _markdown, _modops, _plugin_header, _text, compat, compat_summary as summary, dll_file_version, inspect_dlls, profile_mods
def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    names = {n.casefold() for n in mods}
    enabled = [n for n, on in profile_mods(ctx.profile_dir) if on]
    if not (selected := [n for n in enabled if n.casefold() in names]): return None
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, [n for n in enabled if n not in selected])
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)
