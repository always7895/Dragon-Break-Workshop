"""Remove stale MO2 overwrite files that shadow generator outputs.

A file left in MO2's overwrite folder wins over every mod, so an old behavior
or generator file there silently replaces the freshly generated one. Such files
are regenerable and are deleted (the pre-install snapshot protects the profile).
Only files the toolkit cannot regenerate are kept: a plugin config the owner may
have edited moves into its owning mod when that mod is identifiable, otherwise
into one disabled quarantine mod with a receipt. A file that cannot be deleted
(locked) falls back to the same quarantine. The quarantine deletes entries older
than the retention and removes itself once empty. The caller regenerates Pandora
when a behavior file was affected.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time

QUARANTINE_MOD = "ModOps - Stale Overwrite (Disabled)"
RECEIPT = ".modops-overwrite-quarantine.json"
SCHEMA = "modops.overwrite-quarantine.v1"
RETENTION_DAYS = 30
USER_CONFIG_EXT = (".ini", ".json", ".toml", ".cfg", ".yaml", ".yml")


def _is_link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _is_behavior(low):
    return (low.startswith("meshes/actors/") and "/behaviors/" in low
            and low.endswith(".hkx"))


def _sha256(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
    return value.hexdigest()


def scan(ctx, entries):
    """Read-only list of overwrite files that must be quarantined."""
    overwrite = ctx.mo2 / "overwrite"
    if not overwrite.is_dir() or _is_link(overwrite):
        return []
    mods = ctx.mo2 / "mods"
    generators = [mods / e["name"] for e in entries
                  if e.get("kind") == "generated" and (mods / e["name"]).is_dir()]
    pandora = [g for g in generators if "pandora" in g.name.casefold()]
    rows = []
    for path in sorted(overwrite.rglob("*")):
        if _is_link(path) or not path.is_file():
            continue
        rel = path.relative_to(overwrite).as_posix()
        low = rel.casefold()
        reason, regenerate = None, False
        if low.startswith("data/"):
            reason = "NESTED_DATA"
        elif _is_behavior(low):
            reason, regenerate = "STALE_BEHAVIOR", True
        else:
            for generator in generators:
                if (generator / rel).is_file():
                    reason = "SHADOWS_GENERATOR_OUTPUT:" + generator.name
                    regenerate = generator in pandora
                    break
        if reason:
            rows.append({"path": rel, "reason": reason, "regenerate": regenerate})
    return rows


def _is_user_config(low):
    stripped = low[5:] if low.startswith("data/") else low
    return stripped.startswith("skse/plugins/") and stripped.endswith(USER_CONFIG_EXT)


def pending(ctx, entries):
    return bool(scan(ctx, entries))


def _load_receipt(path):
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
        if receipt.get("schema") == SCHEMA and isinstance(receipt.get("files"), list):
            return receipt
    except (OSError, ValueError):
        pass
    return {"schema": SCHEMA, "files": []}


def _write_receipt(path, receipt):
    temp = path.with_name(path.name + ".new")
    temp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")
    os.replace(temp, path)


def _owning_mod(ctx, entries, rel):
    """The one installed non-generated mod that already holds the plugin's folder."""
    low = rel.casefold()
    stripped = rel[5:] if low.startswith("data/") else rel
    parent = stripped.rpartition("/")[0]
    generated = {e["name"].casefold() for e in entries if e.get("kind") == "generated"}
    generated.add(QUARANTINE_MOD.casefold())
    mods = ctx.mo2 / "mods"
    owners = []
    if parent and mods.is_dir():
        for folder in sorted(mods.iterdir()):
            if (folder.is_dir() and not _is_link(folder)
                    and folder.name.casefold() not in generated
                    and folder.joinpath(*parent.split("/")).is_dir()):
                owners.append(folder)
    if len(owners) != 1 or owners[0].joinpath(*stripped.split("/")).exists():
        return None, stripped
    return owners[0], stripped


def _prune_empty_dirs(root):
    # Drop only directories the removal emptied; the root itself stays.
    for directory in sorted((p for p in root.rglob("*") if p.is_dir()),
                            key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


def quarantine(ctx, entries, *, dry_run=False, now=None):
    """Delete regenerable stale overwrite files; keep only what cannot be deleted."""
    rows = scan(ctx, entries)
    result = {"moved": [], "deleted": [], "adopted": [], "bytes_deleted": 0,
              "regenerate": any(r["regenerate"] for r in rows), "mod": QUARANTINE_MOD}
    if not rows:
        return result
    if dry_run:
        print(f"[overwrite] DRY-RUN: {len(rows)} stale overwrite file(s) would be removed")
        return result
    stamp = time.time() if now is None else now
    overwrite = ctx.mo2 / "overwrite"
    folder = ctx.mo2 / "mods" / QUARANTINE_MOD
    receipt_path = folder / RECEIPT
    receipt = None
    for row in rows:
        source = overwrite.joinpath(*row["path"].split("/"))
        keep = row["reason"] == "NESTED_DATA" and _is_user_config(row["path"].casefold())
        if keep:
            owner, stripped = _owning_mod(ctx, entries, row["path"])
            if owner is not None:
                try:
                    shutil.move(str(source), str(owner.joinpath(*stripped.split("/"))))
                except OSError:
                    pass
                else:
                    result["adopted"].append(row["path"])
                    print(f"[overwrite] moved {row['path']} into {owner.name}")
                    continue
        else:
            try:
                size = source.stat().st_size
                source.unlink()
            except OSError:
                pass  # locked: fall through to the quarantine copy
            else:
                result["deleted"].append(row["path"])
                result["bytes_deleted"] += size
                print(f"[overwrite] deleted {row['path']} ({row['reason']})")
                continue
        if receipt is None:
            folder.mkdir(parents=True, exist_ok=True)
            receipt = _load_receipt(receipt_path)
            if not (folder / "meta.ini").exists():
                (folder / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8",
                                                 newline="\n")
        destination = folder.joinpath(*row["path"].split("/"))
        index = 0
        while destination.exists():
            index += 1
            destination = destination.with_name(f"{destination.name}.dup{index}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = _sha256(source)
        size = source.stat().st_size
        shutil.move(str(source), str(destination))
        receipt["files"].append({
            "path": row["path"], "stored_as": destination.relative_to(folder).as_posix(),
            "reason": row["reason"], "sha256": digest, "bytes": size, "at": stamp})
        result["moved"].append(row["path"])
        print(f"[overwrite] quarantined {row['path']} ({row['reason']}) -> {QUARANTINE_MOD}")
    if receipt is not None:
        _write_receipt(receipt_path, receipt)
    _prune_empty_dirs(overwrite)
    return result


def cleanup(ctx, *, dry_run=False, now=None, retention_days=RETENTION_DAYS):
    """Delete quarantine entries past the retention; remove the mod once it is empty."""
    folder = ctx.mo2 / "mods" / QUARANTINE_MOD
    out = {"files": 0, "bytes": 0, "mod_removed": False}
    if not folder.is_dir() or _is_link(folder):
        return out
    stamp = time.time() if now is None else now
    receipt_path = folder / RECEIPT
    receipt = _load_receipt(receipt_path)
    kept = []
    for item in receipt["files"]:
        at = item.get("at")
        if at is None:
            item = dict(item, at=stamp)  # legacy entry: retention starts now
            at = stamp
        stored = folder.joinpath(*str(item.get("stored_as", "")).split("/"))
        if not stored.is_file() or _is_link(stored):
            continue
        if stamp - at < retention_days * 86400:
            kept.append(item)
            continue
        try:
            size = stored.stat().st_size
            if not dry_run:
                stored.unlink()
            out["files"] += 1
            out["bytes"] += size
        except OSError:
            kept.append(item)  # locked: keep the entry and retry next run
    if dry_run:
        return out
    receipt["files"] = kept
    if kept:
        _write_receipt(receipt_path, receipt)
        _prune_empty_dirs(folder)
        return out
    leftovers = [p for p in folder.rglob("*")
                 if p.is_file() and p.name not in ("meta.ini", RECEIPT, RECEIPT + ".new")]
    if leftovers:
        _write_receipt(receipt_path, receipt)
        return out
    try:
        shutil.rmtree(folder)
        out["mod_removed"] = True
    except OSError:
        pass
    return out
