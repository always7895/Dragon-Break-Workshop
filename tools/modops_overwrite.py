"""Remove stale MO2 overwrite files that shadow generator outputs."""
from __future__ import annotations

import shutil
import time

from modops_shared import hash_file, read_json_or, write_json

QUARANTINE_MOD = "ModOps - Stale Overwrite (Disabled)"
RECEIPT = ".modops-overwrite-quarantine.json"
SCHEMA = "modops.overwrite-quarantine.v1"
RETENTION_DAYS = 30
USER_CONFIG_EXT = (".ini", ".json", ".toml", ".cfg", ".yaml", ".yml")


def _is_link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _is_behavior(low):
    return low.startswith("meshes/actors/") and "/behaviors/" in low and low.endswith(".hkx")


def _sha256(path):
    return hash_file(path)


def scan(ctx, entries):
    """Read-only list of overwrite files that must be quarantined."""
    overwrite = ctx.mo2 / "overwrite"
    if not overwrite.is_dir() or _is_link(overwrite):
        return []
    mods = ctx.mo2 / "mods"
    gens = [mods / e["name"] for e in entries if e.get("kind") == "generated" and (mods / e["name"]).is_dir()]
    pandora = {g for g in gens if "pandora" in g.name.casefold()}
    rows = []
    for path in sorted(overwrite.rglob("*")):
        if _is_link(path) or not path.is_file():
            continue
        rel = path.relative_to(overwrite).as_posix()
        low = rel.casefold()
        if low.startswith("data/"):
            reason, regen = "NESTED_DATA", False
        elif _is_behavior(low):
            reason, regen = "STALE_BEHAVIOR", True
        else:
            hit = next((g for g in gens if (g / rel).is_file()), None)
            reason, regen = (f"SHADOWS_GENERATOR_OUTPUT:{hit.name}", hit in pandora) if hit else (None, False)
        if reason:
            rows.append({"path": rel, "reason": reason, "regenerate": regen})
    return rows


def _is_user_config(low):
    stripped = low[5:] if low.startswith("data/") else low
    return stripped.startswith("skse/plugins/") and stripped.endswith(USER_CONFIG_EXT)


def pending(ctx, entries):
    return bool(scan(ctx, entries))


def _load_receipt(path):
    receipt = read_json_or(path, encoding="utf-8")
    if isinstance(receipt, dict) and receipt.get("schema") == SCHEMA and isinstance(receipt.get("files"), list):
        return receipt
    return {"schema": SCHEMA, "files": []}


def _write_receipt(path, receipt):
    write_json(path, receipt, indent=2, sort_keys=True)


def _owning_mod(ctx, entries, rel):
    """The one installed non-generated mod that already holds the plugin's folder."""
    stripped = rel[5:] if rel.casefold().startswith("data/") else rel
    parent = stripped.rpartition("/")[0]
    generated = {e["name"].casefold() for e in entries if e.get("kind") == "generated"} | {QUARANTINE_MOD.casefold()}
    mods = ctx.mo2 / "mods"
    owners = [
        folder for folder in (sorted(mods.iterdir()) if parent and mods.is_dir() else ())
        if folder.is_dir() and not _is_link(folder) and folder.name.casefold() not in generated
        and folder.joinpath(*parent.split("/")).is_dir()
    ]
    if len(owners) != 1 or owners[0].joinpath(*stripped.split("/")).exists():
        return None, stripped
    return owners[0], stripped


def _prune_empty_dirs(root):
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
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
    overwrite, folder = ctx.mo2 / "overwrite", ctx.mo2 / "mods" / QUARANTINE_MOD
    receipt_path, receipt = folder / RECEIPT, None
    for row in rows:
        source = overwrite.joinpath(*row["path"].split("/"))
        if row["reason"] == "NESTED_DATA" and _is_user_config(row["path"].casefold()):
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
                pass
            else:
                result["deleted"].append(row["path"])
                result["bytes_deleted"] += size
                print(f"[overwrite] deleted {row['path']} ({row['reason']})")
                continue
        if receipt is None:
            folder.mkdir(parents=True, exist_ok=True)
            receipt = _load_receipt(receipt_path)
            if not (folder / "meta.ini").exists():
                (folder / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8", newline="\n")
        dst, idx = folder.joinpath(*row["path"].split("/")), 0
        while dst.exists():
            idx += 1
            dst = dst.with_name(f"{dst.name}.dup{idx}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        digest, size = _sha256(source), source.stat().st_size
        shutil.move(str(source), str(dst))
        receipt["files"].append({"path": row["path"], "stored_as": dst.relative_to(folder).as_posix(),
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
    receipt, kept = _load_receipt(receipt_path), []
    for item in receipt["files"]:
        at = item.get("at")
        if at is None:
            item, at = dict(item, at=stamp), stamp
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
            kept.append(item)
    if dry_run:
        return out
    receipt["files"] = kept
    if kept or any(p.is_file() and p.name not in ("meta.ini", RECEIPT, RECEIPT + ".new") for p in folder.rglob("*")):
        _write_receipt(receipt_path, receipt)
        if kept:
            _prune_empty_dirs(folder)
        return out
    try:
        shutil.rmtree(folder)
        out["mod_removed"] = True
    except OSError:
        pass
    return out
