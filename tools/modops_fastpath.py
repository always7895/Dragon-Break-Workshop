"""Conservative content-hash receipt for the unmodified GO prelaunch pipeline."""
import json
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, sha256_bytes
from modops_vfs_engine import CONFIG_FILES, OUTPUT_FILES, dag_hashes, should_skip_stage, stage_hash, watched
# fastpath-core: byte-identical in T2 and T3 from here (verify_T2/T3). Composite key: one disjoint Merkle leaf group per KEY_FIELDS.
SCHEMA, RECEIPT, DELETED_RECORDS_REPORT = "modops.go-fastpath.v2", "modops-go-fastpath.json", "modops-deleted-records.json"
KEY_FIELDS = ("vfs_merkle_root", "load_order_sha256", "config_watch_sha256", "ini_bundle_sha256")
CONFIG_GLOBS, DATA_GLOBS = ("tools/*.json", "settings-surface/*.json"), ("SKSE/Plugins/**/*", "MCM/**/*", "McmRecorder/*.json", "McmRecorder/*/*.json")
RUNTIME_EXTS = (".log", ".dmp", ".tmp")  # written in-game (SKSE logs, dumps): never part of the L2 key
RUNTIME_SUFFIXES = RUNTIME_EXTS + ("_questcache.json", ".decomp", ".decomp.lock", "/fasterfilecopy_cache/warm_priority.txt", "/logwatcher/watch/watchreport.csv", "/recast/state/applied.bin", "/recast/state/patch-cache.bin", "/wearablelanternsdata/startup_test_file.json")  # SKSE plugin caches and state rewritten in-game
def digest(path): return hash_file(path)
def _safe_file(path):
    p = Path(path)
    return p.is_file() and not p.is_symlink() and not any(parent.is_symlink() or getattr(parent, "is_junction", lambda: False)() for parent in p.parents)
def config_watch(ctx):
    out = {f"ini/{p.name}": p for p in sorted(ctx.profile_dir.glob("*.ini")) if p.is_file()}
    for label, base in (("config", Path(__file__).resolve().parents[1] / "config"), ("data", ctx.game / "Data"), ("overwrite", ctx.mo2 / "overwrite")):
        out.update((f"watch/{label}/{rel}", p) for g in (CONFIG_GLOBS if label == "config" else DATA_GLOBS) for p in sorted(base.glob(g)) if p.is_file() and not ("/" + (rel := p.relative_to(base).as_posix())).casefold().endswith(RUNTIME_SUFFIXES))
    return out
def _field(name):
    if name in ("profile/modlist.txt", "profile/plugins.txt"): return "load_order_sha256"
    return "ini_bundle_sha256" if name.startswith("ini/") or name.startswith("profile/") and name.endswith(".ini") else "config_watch_sha256" if name.startswith("watch/") else "vfs_merkle_root"
def composite_key(metadata, digests):
    rows = sorted({**digests, "metadata": sha256_bytes(json.dumps(metadata, sort_keys=True).encode("utf-8"))}.items())
    return {f: sha256_bytes(json.dumps([r for r in rows if _field(r[0]) == f], separators=(",", ":")).encode("utf-8")) for f in KEY_FIELDS}
def manifest(ctx, entries):
    metadata, files = watched(ctx, entries)
    files.update(config_watch(ctx))
    if any(not _safe_file(p) for p in files.values()): raise OSError("watched file is missing or linked")
    digests = {name: digest(p) for name, p in files.items()}
    return {"metadata": metadata, "files": digests, "key": composite_key(metadata, digests)}
def _receipt(ctx): return ctx.profile_dir / RECEIPT
def current(ctx, entries, *, requires_install):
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
    except (OSError, ValueError, TypeError, KeyError, AttributeError): return False
def stored_pipeline_started(ctx):
    proof = read_json_or(_receipt(ctx), encoding="utf-8")
    value = proof.get("pipeline_started") if isinstance(proof, dict) else None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
def receipt_digest(ctx):
    try: return digest(_receipt(ctx))
    except OSError: return None
def compared_summary(ctx):
    try:
        proof = json.loads(_receipt(ctx).read_text(encoding="utf-8"))
        data = proof.get("manifest") or {}
        canonical = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return {"receipt_sha256": receipt_digest(ctx), "manifest_sha256": sha256_bytes(canonical), "watched_files": len(data.get("files") or {}), "source": proof.get("source")}
    except (OSError, ValueError, TypeError, AttributeError): return None
def seal(ctx, entries, *, source="go-prelaunch", evidence_hashes=None, pipeline_started=None):
    path = _receipt(ctx)
    proof = {"schema": SCHEMA, "prelaunch_complete": True, "source": source, "manifest": manifest(ctx, entries)}
    started = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    if started is not None: proof["pipeline_started"] = float(started)
    if evidence_hashes is not None:
        if not isinstance(evidence_hashes, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in evidence_hashes.items()): raise ValueError("PRELAUNCH_EVIDENCE_INVALID")
        proof["evidence_hashes"] = evidence_hashes
    raw = json.dumps(proof, separators=(",", ":"), sort_keys=True).encode("utf-8")
    atomic_replace_bytes(path, raw, suffix=".new")
    return path
def _report_status(ctx, name):
    data = read_json_or(ctx.profile_dir / name, encoding="utf-8")
    return data.get("status") if isinstance(data, dict) else None
def final_blockers(ctx, outcome, done):
    from modops_done import critical_open
    why = []
    result = (getattr(ctx, "_go_report", None) or {}).get("result")
    if outcome != 0 or result != "VERIFY_PASS": why.append(f"VERIFY outcome {outcome}, result {result}")
    if not isinstance(done, dict) or not done.get("rows"): why.append("done report missing")
    else:
        why += [f"critical row {r.get('id')} {r.get('status')}" for r in critical_open(done)]
        lod = [r.get("status") for r in done["rows"] if r.get("id") == "lod"]
        if lod != ["DONE"]: why.append(f"lod row {lod[0] if lod else 'missing'}")
    status = _report_status(ctx, DELETED_RECORDS_REPORT)
    if status not in ("PASS", "WARN"): why.append(f"{DELETED_RECORDS_REPORT} {status or 'missing'}")
    return why
def final_seal(ctx, entries, outcome, done, **kwargs):
    why = final_blockers(ctx, outcome, done)
    if why:
        _receipt(ctx).unlink(missing_ok=True)
        print("[fastpath] no seal: " + "; ".join(why))
        return None
    return seal(ctx, entries, **kwargs)
