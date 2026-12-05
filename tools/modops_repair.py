"""EasyNPC Missing Asset Repair: keep only files no other enabled mod or BSA provides."""
from modops_vfs_engine import (REPAIR_MOD, REPAIR_RECEIPT as RECEIPT,
    REPAIR_SCHEMA as SCHEMA, _SKIP, _active_plugin_stems, _files, _ini_archives,
    _loaded, _move, _same, fingerprint, prune)
def _bsa_paths(path):
    from modops_easynpc_check import bsa_paths
    try: return bsa_paths(path)
    except Exception: return set()
def providers(mods_dir, enabled_lowest_first, keys, profile_dir=None):
    found, packed, wanted = {}, {}, set(keys)
    stems, listed = _active_plugin_stems(profile_dir), _ini_archives(profile_dir)
    for name in enabled_lowest_first:
        folder = mods_dir / name
        if name.casefold() == REPAIR_MOD.casefold() or not folder.is_dir(): continue
        for key, path in _files(folder).items():
            if key in wanted: found[key] = (name, path)
        for bsa in folder.glob("*.bsa"):
            if _loaded(bsa.name, stems, listed):
                for key in _bsa_paths(bsa) & wanted: packed[key] = (name, None)
    for key, value in packed.items(): found.setdefault(key, value)
    return found
def plan(mo2, enabled_lowest_first, profile_dir=None):
    mods_dir = mo2 / "mods"
    repair, store = mods_dir / REPAIR_MOD, mo2 / "modops" / "repair-store"
    live, stored = _files(repair), _files(store)
    found = providers(mods_dir, enabled_lowest_first, set(live) | set(stored), profile_dir)
    drop = [{"path": k, "provider": found[k][0], "same_hash": _same(live[k], found[k][1])}
            for k in sorted(live) if k in found]
    keep = sorted(k for k in live if k not in found)
    restore = sorted(k for k in stored if k not in found and k not in live)
    return {"drop": drop, "keep": keep, "restore": restore, "live": live, "stored": stored,
            "store": store, "repair": repair, "found": found}
