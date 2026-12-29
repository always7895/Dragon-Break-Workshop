from modops_vfs_engine import REPAIR_MOD, _active_plugin_stems, _files, _ini_archives, _loaded, _same, fingerprint, prune
from modops_shared import (
    isd, cfeq, mk, sub2, nisd,
)
def _bsa_paths(path):
    from modops_vfs_engine import bsa_paths
    try: return bsa_paths(path)
    except Exception: return set()
def providers(mods_dir, enabled_lowest_first, keys, profile_dir=None):
    found = {}
    packed = {}
    wanted = set(keys)
    stems = _active_plugin_stems(profile_dir)
    listed = _ini_archives(profile_dir)
    for name in enabled_lowest_first:
        folder = mods_dir / name
        if cfeq(name, REPAIR_MOD.casefold()) or nisd(folder): continue
        for key, path in _files(folder).items():
            if key in wanted: found[key] = (name, path)
        for bsa in folder.glob("*.bsa"):
            if _loaded(bsa.name, stems, listed):
                for key in _bsa_paths(bsa) & wanted: packed[key] = (name, None)
    for key, value in packed.items(): found.setdefault(key, value)
    return found
def plan(mo2, enabled_lowest_first, profile_dir=None):
    mods_dir = mo2 / "mods"
    repair = mods_dir / REPAIR_MOD
    store = mo2 / 'modops/repair-store'
    live = _files(repair)
    stored = _files(store)
    found = providers(mods_dir, enabled_lowest_first, set(live) | set(stored), profile_dir)
    drop = [{"path": k, "provider": sub2(found, k, 0), "same_hash": _same(live[k], sub2(found, k, 1))} for k in sorted(live) if k in found]
    keep = sorted(k for k in live if k not in found)
    restore = sorted(k for k in stored if k not in found and k not in live)
    return mk('drop keep restore live stored store repair found', drop, keep, restore, live, stored, store, repair, found)
