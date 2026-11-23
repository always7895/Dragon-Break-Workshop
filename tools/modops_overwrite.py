"""Quarantine stale MO2 overwrite files that shadow generator outputs.

A file left in MO2's overwrite folder wins over every mod, so an old behavior
or generator file there silently replaces the freshly generated one. Such files
are moved (never deleted) into one named, disabled mod with a receipt, and the
caller regenerates Pandora when a behavior file was affected.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil

QUARANTINE_MOD = "ModOps - Stale Overwrite (Disabled)"
RECEIPT = ".modops-overwrite-quarantine.json"
SCHEMA = "modops.overwrite-quarantine.v1"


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


def pending(ctx, entries):
    return bool(scan(ctx, entries))


def quarantine(ctx, entries, *, dry_run=False):
    """Move flagged overwrite files into the disabled quarantine mod."""
    rows = scan(ctx, entries)
    result = {"moved": [], "regenerate": any(r["regenerate"] for r in rows),
              "mod": QUARANTINE_MOD}
    if not rows:
        return result
    if dry_run:
        print(f"[overwrite] DRY-RUN: {len(rows)} stale overwrite file(s) would move to "
              f"{QUARANTINE_MOD}")
        return result
    overwrite = ctx.mo2 / "overwrite"
    folder = ctx.mo2 / "mods" / QUARANTINE_MOD
    folder.mkdir(parents=True, exist_ok=True)
    receipt_path = folder / RECEIPT
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("schema") != SCHEMA or not isinstance(receipt.get("files"), list):
            receipt = {"schema": SCHEMA, "files": []}
    except (OSError, ValueError):
        receipt = {"schema": SCHEMA, "files": []}
    if not (folder / "meta.ini").exists():
        (folder / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8",
                                         newline="\n")
    for row in rows:
        source = overwrite.joinpath(*row["path"].split("/"))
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
            "reason": row["reason"], "sha256": digest, "bytes": size})
        result["moved"].append(row["path"])
        print(f"[overwrite] quarantined {row['path']} ({row['reason']}) -> {QUARANTINE_MOD}")
    temp = receipt_path.with_name(receipt_path.name + ".new")
    temp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")
    os.replace(temp, receipt_path)
    # Drop only directories the move emptied; overwrite itself stays.
    for directory in sorted((p for p in overwrite.rglob("*") if p.is_dir()),
                            key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass
    return result
