"""Conservative content-hash receipt for the unmodified GO prelaunch pipeline."""
from __future__ import annotations

import json
from pathlib import Path

from modops_shared import atomic_replace_bytes, hash_file, read_json_or, sha256_bytes

SCHEMA = "modops.go-fastpath.v2"
RECEIPT = "modops-go-fastpath.json"
OUTPUT_FILES = (
    "modlist.txt", "plugins.txt", "Skyrim.ini", "SkyrimPrefs.ini",
    "modops-loot.json", "modops-capacity.json", "modops-baseline.json",
    "modops-compat.json", "modops-skse-scan.json", "modops-cht-priority.json",
    "modops-lod-auto.json", "modops-lod-gates.json", "modops-grass-auto.json",
)
CONFIG_FILES = (
    "modlist-catalog.json", "modops-rules.json", "cht-dictionary.json",
    "mcm-presets.json", "local-settings.json", "cht-owner-terms.json",
    "cht-japanese-source.json", "cht-glossary-overrides.json",
    "cht-taiwan-terms.json", "cht-s2t-ambiguous.json",
)
DELETED_RECORDS_REPORT = "modops-deleted-records.json"


def digest(path):
    return hash_file(path)


def _safe_file(path):
    p = Path(path)
    return (p.is_file() and not p.is_symlink() and not any(
        parent.is_symlink() or getattr(parent, "is_junction", lambda: False)() for parent in p.parents))


def watched(ctx, entries):
    """Watch inputs, output certificates, installed receipts and mod membership."""
    root = Path(__file__).resolve().parents[1]
    files, config = {}, root / "config"
    names = set(CONFIG_FILES) | ({p.name for p in config.glob("*.json")} if config.is_dir() else set())
    for name in sorted(names):
        if (p := config / name).is_file():
            files["config/" + name] = p
    for p in sorted((root / "tools").glob("*.py")):
        files["tools/" + p.name] = p
    for name in ("ModOpsQACoc.cpp", "dist/ModOpsQACoc.dll"):
        if (p := root / "tools/qa_coc" / name).exists():
            files["qa_coc/" + name] = p
    for name in OUTPUT_FILES:
        if (p := ctx.profile_dir / name).exists():
            files["profile/" + name] = p
    mod_dir = ctx.mo2 / "mods"
    from modops_done import _grass_cache_status
    metadata = {
        "selected": sorted({e["name"].casefold() for e in entries}),
        "members": sorted(p.name.casefold() for p in mod_dir.iterdir() if p.is_dir()),
        "game_runtime": str(ctx.game / "SkyrimSE.exe"),
        "profile": str(ctx.profile_dir),
        "grass_cache": _grass_cache_status(ctx),
    }
    for e in entries:
        folder = mod_dir / e["name"]
        if not folder.is_dir() or folder.is_symlink():
            raise OSError("missing or linked managed mod: " + e["name"])
        if (receipt := folder / ".modops-install.json").is_file():
            files["receipt/" + e["name"]] = receipt
    states = ctx.mo2 / "modops" / "states"
    if states.is_dir():
        for p in sorted(states.glob("*.json")):
            files["state/" + p.name] = p
    if (exe := ctx.game / "SkyrimSE.exe").is_file():
        files["engine"] = exe
    for mod in ("ModOps - CHT Fill", "ModOps - MCM Presets"):
        if (folder := mod_dir / mod).is_dir():
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    files[f"overlay/{mod}/{p.relative_to(folder).as_posix()}"] = p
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
    try:
        proof = json.loads(_receipt(ctx).read_text(encoding="utf-8"))
        before = proof.get("manifest")
        if (proof.get("schema") != SCHEMA or proof.get("prelaunch_complete") is not True
                or not isinstance(before, dict) or not before.get("files")
                or manifest(ctx, entries) != before
                or any(requires_install(ctx, e) for e in entries)):
            return False
        from modops_overwrite import pending
        return not pending(ctx, entries)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def stored_pipeline_started(ctx):
    """Epoch start of the full go that sealed the current receipt, or None."""
    proof = read_json_or(_receipt(ctx), encoding="utf-8")
    value = proof.get("pipeline_started") if isinstance(proof, dict) else None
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
        data = proof.get("manifest") or {}
        canonical = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return {"receipt_sha256": receipt_digest(ctx), "manifest_sha256": sha256_bytes(canonical),
                "watched_files": len(data.get("files") or {}), "source": proof.get("source")}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def seal(ctx, entries, *, source="go-prelaunch", evidence_hashes=None, pipeline_started=None):
    """Certify only successful prelaunch invariants, NEVER world QA or save PASS."""
    path = _receipt(ctx)
    proof = {"schema": SCHEMA, "prelaunch_complete": True, "source": source, "manifest": manifest(ctx, entries)}
    started = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    if started is not None:
        proof["pipeline_started"] = float(started)
    if evidence_hashes is not None:
        if not isinstance(evidence_hashes, dict) or any(
                not isinstance(k, str) or not isinstance(v, str) for k, v in evidence_hashes.items()):
            raise ValueError("PRELAUNCH_EVIDENCE_INVALID")
        proof["evidence_hashes"] = evidence_hashes
    raw = json.dumps(proof, separators=(",", ":"), sort_keys=True).encode("utf-8")
    atomic_replace_bytes(path, raw, suffix=".new")
    return path


def _report_status(ctx, name):
    data = read_json_or(ctx.profile_dir / name, encoding="utf-8")
    return data.get("status") if isinstance(data, dict) else None


def final_blockers(ctx, outcome, done):
    """F13: why the final seal must not be written."""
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
    """F13: the only seal of a VERIFY go; any blocker removes a stale seal."""
    why = final_blockers(ctx, outcome, done)
    if why:
        _receipt(ctx).unlink(missing_ok=True)
        print("[fastpath] no seal: " + "; ".join(why))
        return None
    return seal(ctx, entries, **kwargs)
