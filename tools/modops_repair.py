"""EasyNPC Missing Asset Repair: keep only files no other enabled mod or BSA provides."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from modops_shared import atomic_replace_bytes, hash_file, read_json_or

REPAIR_MOD = "EasyNPC Missing Asset Repair"
RECEIPT = ".modops-repair.json"
SCHEMA = "modops.repair-receipt.v1"
_SKIP = re.compile(r"(?:^\.modops|^meta\.ini\Z|\.mohidden\Z)", re.I)


def _files(root: Path):
    """{lowercase posix rel: Path} of real files under root, receipts and hidden files excluded."""
    if not root.is_dir():
        return {}
    return {
        (Path(base) / name).relative_to(root).as_posix().lower(): Path(base) / name
        for base, _dirs, names in os.walk(root) for name in names if not _SKIP.search(name)
    }


def _bsa_paths(path):
    from modops_easynpc_check import bsa_paths
    try:
        return bsa_paths(path)
    except Exception:
        return set()


def _ini_archives(profile_dir):
    """Casefolded archive names listed in sResourceArchiveList/2 of the profile INIs."""
    names = set()
    for ini in ("Skyrim.ini", "SkyrimCustom.ini") if profile_dir is not None else ():
        try:
            text = (Path(profile_dir) / ini).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            key, _, val = line.partition("=")
            if key.strip().lower() in ("sresourcearchivelist", "sresourcearchivelist2"):
                names.update(v.strip().casefold() for v in val.split(",") if v.strip())
    return names


def _active_plugin_stems(profile_dir):
    """Casefolded stems of plugins marked active in the profile plugins.txt."""
    if profile_dir is None:
        return set()
    try:
        lines = (Path(profile_dir) / "plugins.txt").read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return set()
    return {Path(s[1:]).stem.casefold() for raw in lines if (s := raw.strip()).startswith("*")}


def _loaded(bsa_name, stems, listed):
    """True when an active plugin loads the BSA (same stem, or 'stem - suffix') or an INI lists it."""
    name = bsa_name.casefold()
    return name in listed or any(name == s + ".bsa" or name.startswith(s + " - ") for s in stems)


def providers(mods_dir: Path, enabled_lowest_first, keys, profile_dir=None):
    """{key: (provider mod, Path or None for a BSA)} for the keys another enabled mod ships."""
    found, packed, wanted = {}, {}, set(keys)
    stems, listed = _active_plugin_stems(profile_dir), _ini_archives(profile_dir)
    for name in enabled_lowest_first:
        folder = mods_dir / name
        if name.casefold() == REPAIR_MOD.casefold() or not folder.is_dir():
            continue
        for key, path in _files(folder).items():
            if key in wanted:
                found[key] = (name, path)
        for bsa in folder.glob("*.bsa"):
            if _loaded(bsa.name, stems, listed):
                for key in _bsa_paths(bsa) & wanted:
                    packed[key] = (name, None)
    for key, value in packed.items():
        found.setdefault(key, value)
    return found


def fingerprint(found):
    """Hash of every (path, provider) the other mods supply for repair files."""
    digest = hashlib.sha256()
    for key in sorted(found):
        digest.update(json.dumps([key, found[key][0]]).encode("utf-8") + b"\n")
    return digest.hexdigest()


def _same(a: Path, b: Path):
    if b is None:
        return False
    try:
        return a.stat().st_size == b.stat().st_size and hash_file(a) == hash_file(b)
    except OSError:
        return False


def plan(mo2: Path, enabled_lowest_first, profile_dir=None):
    """Read-only plan: files to drop (with provider and hash match) and files to keep."""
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


def _move(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def prune(mo2: Path, enabled_lowest_first, *, dry=False, profile_dir=None):
    """Drop overlapping repair files, restore ones whose provider left."""
    repair = mo2 / "mods" / REPAIR_MOD
    if not repair.is_dir() or repair.is_symlink():
        return {"status": "ABSENT"}
    if REPAIR_MOD.casefold() not in {n.casefold() for n in enabled_lowest_first}:
        return {"status": "DISABLED"}
    work = plan(mo2, enabled_lowest_first, profile_dir)
    fp, receipt = fingerprint(work["found"]), repair / RECEIPT
    old = read_json_or(receipt, {}, encoding="utf-8")
    if (isinstance(old, dict) and old.get("schema") == SCHEMA and old.get("fingerprint") == fp
            and not work["drop"] and not work["restore"]):
        return {"status": "CURRENT"}
    counts = {"dropped": len(work["drop"]), "restored": len(work["restore"]), "kept": len(work["keep"])}
    if dry:
        return {"status": "DRY", **counts}
    for row in work["drop"]:
        src = work["live"][row["path"]]
        _move(src, work["store"] / src.relative_to(repair))
    for key in work["restore"]:
        src = work["stored"][key]
        _move(src, repair / src.relative_to(work["store"]))
    for base, dirs, files in os.walk(repair, topdown=False):
        if base != str(repair) and not dirs and not files:
            os.rmdir(base)
    kept_total = counts["kept"] + counts["restored"]
    data = json.dumps({"schema": SCHEMA, "fingerprint": fp, "kept": kept_total, "dropped": counts["dropped"]}, indent=1)
    atomic_replace_bytes(receipt, data.encode("utf-8"))
    return {"status": "PRUNED", "dropped": counts["dropped"], "restored": counts["restored"], "kept": kept_total}
