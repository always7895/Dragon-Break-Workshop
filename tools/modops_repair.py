"""EasyNPC Missing Asset Repair: keep only files no other enabled mod or BSA provides.

Overlapping files move to modops/repair-store and return when their provider goes away.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from modops_shared import atomic_replace_bytes

REPAIR_MOD = "EasyNPC Missing Asset Repair"
RECEIPT = ".modops-repair.json"
SCHEMA = "modops.repair-receipt.v1"
_SKIP = re.compile(r"(?:^\.modops|^meta\.ini\Z|\.mohidden\Z)", re.I)


def _files(root: Path):
    """{lowercase posix rel: Path} of real files under root, receipts and hidden files excluded."""
    out = {}
    if not root.is_dir():
        return out
    for base, _dirs, names in os.walk(root):
        for name in names:
            if _SKIP.search(name):
                continue
            path = Path(base) / name
            out[path.relative_to(root).as_posix().lower()] = path
    return out


def _bsa_paths(path):
    from modops_easynpc_check import bsa_paths
    try:
        return bsa_paths(path)
    except Exception:
        return set()


def _ini_archives(profile_dir):
    """Casefolded archive names listed in sResourceArchiveList/2 of the profile INIs."""
    names = set()
    if profile_dir is None:
        return names
    for ini in ("Skyrim.ini", "SkyrimCustom.ini"):
        try:
            text = (Path(profile_dir) / ini).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() in ("sresourcearchivelist", "sresourcearchivelist2"):
                names.update(v.strip().casefold() for v in value.split(",") if v.strip())
    return names


def _active_plugin_stems(profile_dir):
    """Casefolded stems of plugins marked active in the profile plugins.txt."""
    stems = set()
    if profile_dir is None:
        return stems
    try:
        text = (Path(profile_dir) / "plugins.txt").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return stems
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("*"):
            stems.add(Path(line[1:]).stem.casefold())
    return stems


def _loaded(bsa_name, stems, listed):
    """True when an active plugin loads the BSA (same stem, or 'stem - suffix') or an INI lists it."""
    name = bsa_name.casefold()
    if name in listed:
        return True
    return any(name == stem + ".bsa" or name.startswith(stem + " - ") for stem in stems)


def providers(mods_dir: Path, enabled_lowest_first, keys, profile_dir=None):
    """{key: (provider mod, Path or None for a BSA)} for the keys another enabled mod ships.

    The highest-priority loose provider is reported; a BSA only counts when an active plugin
    or the INI archive list loads it, and only when no loose file provides the key."""
    found, packed = {}, {}
    wanted = set(keys)
    stems, listed = _active_plugin_stems(profile_dir), _ini_archives(profile_dir)
    for name in enabled_lowest_first:
        if name.casefold() == REPAIR_MOD.casefold():
            continue
        folder = mods_dir / name
        if not folder.is_dir():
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
    """Hash of every (path, provider) the other mods supply for repair files, so a provider
    gaining or losing a deep file changes it."""
    digest = hashlib.sha256()
    for key in sorted(found):
        digest.update(json.dumps([key, found[key][0]]).encode("utf-8") + b"\n")
    return digest.hexdigest()


def _same(a: Path, b: Path):
    if b is None:
        return False
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        digests = []
        for path in (a, b):
            digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
        return digests[0] == digests[1]
    except OSError:
        return False


def plan(mo2: Path, enabled_lowest_first, profile_dir=None):
    """Read-only plan: files to drop (with provider and hash match) and files to keep."""
    mods_dir = mo2 / "mods"
    repair = mods_dir / REPAIR_MOD
    store = mo2 / "modops" / "repair-store"
    live, stored = _files(repair), _files(store)
    keys = set(live) | set(stored)
    found = providers(mods_dir, enabled_lowest_first, keys, profile_dir)
    drop = [{"path": key, "provider": found[key][0], "same_hash": _same(live[key], found[key][1])}
            for key in sorted(live) if key in found]
    keep = sorted(key for key in live if key not in found)
    restore = sorted(key for key in stored if key not in found and key not in live)
    return {"drop": drop, "keep": keep, "restore": restore, "live": live, "stored": stored,
            "store": store, "repair": repair, "found": found}


def _move(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def prune(mo2: Path, enabled_lowest_first, *, dry=False, profile_dir=None):
    """Drop overlapping repair files, restore ones whose provider left; only while the repair
    mod itself is enabled. The receipt holds the provider fingerprint of the last run."""
    mods_dir = mo2 / "mods"
    repair = mods_dir / REPAIR_MOD
    if not repair.is_dir() or repair.is_symlink():
        return {"status": "ABSENT"}
    if REPAIR_MOD.casefold() not in {n.casefold() for n in enabled_lowest_first}:
        return {"status": "DISABLED"}
    work = plan(mo2, enabled_lowest_first, profile_dir)
    fp = fingerprint(work["found"])
    receipt = repair / RECEIPT
    try:
        old = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    if (isinstance(old, dict) and old.get("schema") == SCHEMA and old.get("fingerprint") == fp
            and not work["drop"] and not work["restore"]):
        return {"status": "CURRENT"}
    if dry:
        return {"status": "DRY", "dropped": len(work["drop"]), "restored": len(work["restore"]),
                "kept": len(work["keep"])}
    for row in work["drop"]:
        src = work["live"][row["path"]]
        _move(src, work["store"] / src.relative_to(repair))
    for key in work["restore"]:
        src = work["stored"][key]
        _move(src, repair / src.relative_to(work["store"]))
    for base, dirs, files in os.walk(repair, topdown=False):
        if base != str(repair) and not dirs and not files:
            os.rmdir(base)
    data = json.dumps({"schema": SCHEMA, "fingerprint": fp, "kept": len(work["keep"]) +
                       len(work["restore"]), "dropped": len(work["drop"])}, indent=1)
    atomic_replace_bytes(receipt, data.encode("utf-8"))
    return {"status": "PRUNED", "dropped": len(work["drop"]), "restored": len(work["restore"]),
            "kept": len(work["keep"]) + len(work["restore"])}
