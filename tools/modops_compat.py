"""Read-only runtime-fit evidence, with narrowly evidence-backed quarantine."""
from modops_vfs_engine import (_directory_files, _drift, _fixed_file_version,
    _freshness_reference, _implicit_masters, _installed_versions, _inventory,
    _log_path_matches, _markdown, _modops, _normalized_version, _packed,
    _plugin_artifact, _plugin_header, _profile, _read_log, _runtime, _text,
    _unreadable, _winner_unknown, compat, compat_summary as summary,
    dll_file_version, inspect_dlls, profile_mods)
def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    names, enabled = {n.casefold() for n in mods}, [n for n, on in profile_mods(ctx.profile_dir) if on]
    if not (selected := [n for n in enabled if n.casefold() in names]): return None
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, [n for n in enabled if n not in selected])
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)
