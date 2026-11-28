"""Conservative content-hash receipt for the unmodified GO prelaunch pipeline.

Only an exact previously certified prelaunch installation can fast-path.
A missing, extra, changed, unhashable or symlinked watched input is a cache miss.
This is not a substitute for runtime process/crash, compatibility or save gates.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

SCHEMA = "modops.go-fastpath.v2"
RECEIPT = "modops-go-fastpath.json"
OUTPUT_FILES = ("modlist.txt", "plugins.txt", "Skyrim.ini", "SkyrimPrefs.ini",
                "modops-loot.json", "modops-capacity.json", "modops-baseline.json",
                "modops-compat.json", "modops-skse-scan.json", "modops-cht-priority.json",
                # F13: LOD and grass receipts; a regenerated chain or changed gates is a cache miss
                "modops-lod-auto.json", "modops-lod-gates.json", "modops-grass-auto.json")
CONFIG_FILES = ("modlist-catalog.json", "modops-rules.json",
                "cht-dictionary.json", "mcm-presets.json", "local-settings.json",
                "cht-owner-terms.json", "cht-japanese-source.json", "cht-glossary-overrides.json",
                "cht-taiwan-terms.json", "cht-s2t-ambiguous.json")


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
    return value.hexdigest()


def _safe_file(path):
    p = Path(path)
    if not p.is_file() or p.is_symlink():
        return False
    return not any(parent.is_symlink() or getattr(parent, "is_junction", lambda: False)()
                   for parent in p.parents)


def watched(ctx, entries):
    """Watch inputs, output certificates, installed receipts and mod membership.

    File contents are SHA-256; mod folder identities and install receipts must
    also agree. External edits to unlisted loose files are not silently
    certified; a caller must run normal requires_install and payload checks.
    """
    root = Path(__file__).resolve().parents[1]
    files = {}
    # Every top-level config JSON can change a generated output; tools/*.py below covers every
    # translation module (modops_closure.py, modops_owner_terms.py, ...).
    config = root / "config"
    names = set(CONFIG_FILES) | ({p.name for p in config.glob("*.json")} if config.is_dir() else set())
    for name in sorted(names):
        p = config / name
        if p.is_file(): files["config/" + name] = p
    for p in sorted((root / "tools").glob("*.py")):
        files["tools/" + p.name] = p
    for name in ("ModOpsQACoc.cpp", "dist/ModOpsQACoc.dll"):
        p = root / "tools/qa_coc" / name
        if p.exists(): files["qa_coc/" + name] = p
    for name in OUTPUT_FILES:
        p = ctx.profile_dir / name
        if p.exists(): files["profile/" + name] = p
    mod_dir = ctx.mo2 / "mods"
    selected = {e["name"].casefold() for e in entries}
    members = sorted(p.name.casefold() for p in mod_dir.iterdir() if p.is_dir())
    from modops_done import _grass_cache_status  # F13: live grass cache status is a seal input
    metadata = {"selected": sorted(selected), "members": members,
                "game_runtime": str(ctx.game / "SkyrimSE.exe"),
                "profile": str(ctx.profile_dir), "grass_cache": _grass_cache_status(ctx)}
    for e in entries:
        folder = mod_dir / e["name"]
        if not folder.is_dir() or folder.is_symlink():
            raise OSError("missing or linked managed mod: " + e["name"])
        receipt = folder / ".modops-install.json"
        if receipt.is_file(): files["receipt/" + e["name"]] = receipt
    # Include every state receipt; an added or removed state changes the listing.
    states = ctx.mo2 / "modops" / "states"
    if states.is_dir():
        for p in sorted(states.glob("*.json")):
            files["state/" + p.name] = p
    # Hash engine binary and generated overlay manifests; not whole game assets.
    exe = ctx.game / "SkyrimSE.exe"
    if exe.is_file(): files["engine"] = exe
    for mod in ("ModOps - CHT Fill", "ModOps - MCM Presets"):
        folder = mod_dir / mod
        if folder.is_dir():
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    files["overlay/" + mod + "/" + p.relative_to(folder).as_posix()] = p
    return metadata, files


def manifest(ctx, entries):
    metadata, files = watched(ctx, entries)
    if any(not _safe_file(p) for p in files.values()):
        raise OSError("watched file is missing or linked")
    return {"metadata": metadata, "files": {name: digest(p) for name, p in files.items()}}


def _receipt(ctx):
    return ctx.profile_dir / RECEIPT


def current(ctx, entries, *, requires_install):
    """Return a PRELAUNCH cache hit; live world is ALWAYS reverified."""
    path = _receipt(ctx)
    try:
        proof = json.loads(path.read_text(encoding="utf-8"))
        if proof.get("schema") != SCHEMA or proof.get("prelaunch_complete") is not True:
            return False
        before = proof.get("manifest")
        if not isinstance(before, dict) or not before.get("files"):
            return False
        current_manifest = manifest(ctx, entries)
        if current_manifest != before:
            return False
        if any(requires_install(ctx, e) for e in entries):
            return False
        from modops_overwrite import pending
        if pending(ctx, entries):
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def stored_pipeline_started(ctx):
    """Epoch start of the full go that sealed the current receipt, or None when not recorded."""
    try:
        value = json.loads(_receipt(ctx).read_text(encoding="utf-8")).get("pipeline_started")
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def receipt_digest(ctx):
    """SHA-256 of the current receipt file, or None."""
    try:
        return digest(_receipt(ctx))
    except OSError:
        return None


def compared_summary(ctx):
    """What a fastpath decision compared: receipt hash, canonical manifest digest and watched file count."""
    try:
        proof = json.loads(_receipt(ctx).read_text(encoding="utf-8"))
        manifest_data = proof.get("manifest") or {}
        canonical = json.dumps(manifest_data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return {"receipt_sha256": receipt_digest(ctx), "manifest_sha256": hashlib.sha256(canonical).hexdigest(),
                "watched_files": len(manifest_data.get("files") or {}), "source": proof.get("source")}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


DELETED_RECORDS_REPORT = "modops-deleted-records.json"  # modops_deleted_records.REPORT (F11)


def seal(ctx, entries, *, source="go-prelaunch", evidence_hashes=None, pipeline_started=None):
    """Certify only successful prelaunch invariants, NEVER world QA or save PASS.

    A live game failure never invalidates a hash-proven completed install.
    Subsequent go MUST rerun its process/crash/dialog/world/save gates.
    """
    path = _receipt(ctx)
    proof = {"schema": SCHEMA, "prelaunch_complete": True,
             "source": source, "manifest": manifest(ctx, entries)}
    # Start of the full go that ran the pipeline; a fastpath refresh keeps the stored value.
    started = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    if started is not None:
        proof["pipeline_started"] = float(started)
    if evidence_hashes is not None:
        if not isinstance(evidence_hashes, dict) or any(
                not isinstance(k, str) or not isinstance(v, str)
                for k,v in evidence_hashes.items()):
            raise ValueError("PRELAUNCH_EVIDENCE_INVALID")
        proof["evidence_hashes"] = evidence_hashes
    temp = path.with_name(path.name + ".new")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(proof, stream, separators=(",", ":"), sort_keys=True)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def _report_status(ctx, name):
    try:
        data = json.loads((ctx.profile_dir / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("status") if isinstance(data, dict) else None


def final_blockers(ctx, outcome, done):
    """F13: why the final seal must not be written. Reuses the existing verdicts: the done report's
    F2 critical rows and its `lod` row (chain, fingerprint and post-LOD gates), the F11 report and
    the VERIFY result."""
    from modops_done import critical_open
    why = []
    result = (getattr(ctx, "_go_report", None) or {}).get("result")
    if outcome != 0 or result != "VERIFY_PASS":
        why.append(f"VERIFY outcome {outcome}, result {result}")
    if not isinstance(done, dict) or not done.get("rows"):
        why.append("done report missing")
    else:
        why += [f"critical row {r.get('id')} {r.get('status')}" for r in critical_open(done)]
        lod = [r.get("status") for r in done["rows"] if r.get("id") == "lod"]
        if lod != ["DONE"]:
            why.append(f"lod row {lod[0] if lod else 'missing'}")
    status = _report_status(ctx, DELETED_RECORDS_REPORT)
    if status not in ("PASS", "WARN"):
        why.append(f"{DELETED_RECORDS_REPORT} {status or 'missing'}")
    return why


def final_seal(ctx, entries, outcome, done, **kwargs):
    """F13: the only seal of a VERIFY go, called after the done report. Any blocker leaves no seal
    and removes a stale one, so the next go reruns the full pipeline."""
    why = final_blockers(ctx, outcome, done)
    if why:
        _receipt(ctx).unlink(missing_ok=True)
        print("[fastpath] no seal: " + "; ".join(why))
        return None
    return seal(ctx, entries, **kwargs)
