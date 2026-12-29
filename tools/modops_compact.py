import os
from pathlib import Path
from modops_shared import (
    atomic_replace_bytes, is_dict, is_text, load_consts, read_json, read_json_or, sha256_bytes as digest, unlink_ok, write_json, cf, gseq, gl, gt, mp,
    exi, extcf, g0, gs, gt1, isd, isf, ncf,
)
load_consts(globals(), "compact_c")
from modops_stability import eligibility, scan_formids
from modops_vfs_engine import (
    CompactSkip, READ_ERRORS, _folded, all_dependents, allocation, archive_receipt, build_reference_index,
    hedr_version, prefer_pluginless_variant, restore_compacted, transform, validate_rewrite, verify_no_high_own_formids,
)
_GEN_MARKERS = _QT100
def external_blocker(ctx, path, provider, active_mods=None):
    if not isd(path.parent): return "NO_PROVIDER"
    if provider.casefold() == "generated" or any(
        exi(p := path.parent / m) or p.is_symlink() for m in _GEN_MARKERS
    ):
        return "GENERATED_OUTPUT"
    return build_reference_index(ctx, [{"plugin": path.name, "mod": provider}], progress_every=0)["hits"].get(
        ncf(path)
    )
def has_cht_translation(ctx, provider):
    try: rows = gt(read_json(ctx.catalogue), "entries")
    except (OSError, ValueError): return True
    key = provider.casefold()
    return any(
        (cf(gs(e, "name")) == key and e.get("cht"))
        or (e.get("category") == "Translation" and key in _folded(str(r) for f in _QT101 for r in gt(e, f)))
        for e in rows if is_dict(e)
    )
def _esp_ok(path): return isf(path) and not path.is_symlink() and extcf(path) == ".esp"
def _check_compactable(ctx, path, provider, dependents, reference_index, *, for_commit=False):
    from modops_vfs_engine import save_blocker
    info = scan_formids(path)
    info["hedr_version"] = hedr_version(path)
    good, reason = eligibility(info)
    if good or reason != "NEW_FORMID_OUT_OF_RANGE": raise CompactSkip("ALREADY_ELIGIBLE" if good else reason)
    if for_commit and info["new_records"] >= 4096: raise CompactSkip("TOO_MANY_NEW_RECORDS")
    if dependents: raise CompactSkip("HAS_ACTIVE_DEPENDENTS", ", ".join(dependents) if for_commit else "")
    if for_commit and g0(info, "flags") & 1: raise CompactSkip("ESM_MASTER")
    if isf(ctx.catalogue) and has_cht_translation(ctx, provider): raise CompactSkip("CHT_TRANSLATION_DEPENDENCY")
    blocked = external_blocker(ctx, path, provider) if reference_index is None else reference_index["hits"].get(ncf(path))
    if blocked: raise CompactSkip(blocked)
    explicit = _folded(map(str, getattr(ctx, "compact_plugins", ())))
    inv = reference_index["saves"] if reference_index else None
    if saved := save_blocker(ctx, path.name, owner_override=ncf(path) in explicit, inventory=inv, all_profiles=True):
        raise CompactSkip(saved)
    return info
def _rewrite(ctx, path, provider, dependents, reference_index, data, *, for_commit=False, verifier=validate_rewrite):
    mapping = allocation(_check_compactable(ctx, path, provider, dependents, reference_index, for_commit=for_commit))
    candidate, stats = transform(data, mapping, light=True)
    verifier(data, candidate, mapping, stats)
    return mapping, candidate, stats
def preview_one(ctx, name, *, provider, dependents=(), reference_index=None):
    path = mp(ctx, provider) / name
    if not _esp_ok(path): return _QT102
    try:
        _rewrite(ctx, path, provider, dependents, reference_index, path.read_bytes())
        return _QT103
    except (CompactSkip, *READ_ERRORS) as exc:
        return False, exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED"
def budget_compaction_projection(ctx, entries):
    if not bool(getattr(ctx, "compact", False)): return []
    try: depends = all_dependents(ctx, entries)
    except CompactSkip: return []
    import modops
    todo = []
    seen = set()
    for row in entries:
        if not is_dict(row) or not gt1(row, "enabled") or not is_text(owner := row.get("name")): continue
        try:
            if modops.requires_install(ctx, row): continue
        except (OSError, ValueError): continue
        for plugin in gl(row, "plugins"):
            if (key := plugin.casefold()) not in seen and key not in depends:
                seen.add(key)
                todo.append((plugin, owner, key))
    if not todo: return []
    ref_idx = build_reference_index(ctx, [{"plugin": p, "mod": o} for p, o, _ in todo], progress_every=0)
    return [
        plugin for plugin, owner, key in todo
        if preview_one(ctx, plugin, provider=owner, dependents=gt(depends, key), reference_index=ref_idx)[0]
    ]
def compact_one(ctx, name, *, provider, dependents=(), allow=True, verifier=validate_rewrite, reference_index=None):
    skip = lambda reason, **extra: {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": reason, **extra}
    path = mp(ctx, provider) / name
    if not allow: return skip("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT")
    if not _esp_ok(path): return skip("NOT_REGULAR_ESP")
    rdir = path.parent / ".modops-compact"
    orig_file = rdir / (name + ".orig")
    receipt = rdir / (name + ".json")
    before_hash = digest(data := path.read_bytes())
    if not exi(receipt) and isf(orig_file) and digest(orig_file.read_bytes()) == before_hash: orig_file.unlink()
    if exi(receipt) or exi(orig_file):
        if is_dict(prev := read_json_or(receipt, {}, encoding="utf-8")) and isf(orig_file):
            orig_hash = digest(orig_file.read_bytes())
            if prev.get("target_sha256") == before_hash and orig_hash == prev.get("source_sha256"):
                return {"plugin": name, "mod": provider, "status": "ALREADY_COMPACTED", "source_sha256": prev["source_sha256"]}
            if prev.get("source_sha256") == before_hash and orig_hash == before_hash: archive_receipt(rdir, name)
        if exi(receipt) or exi(orig_file): return skip("RECEIPT_CONFLICT")
    try:
        mapping, candidate, stats = _rewrite(ctx, path, provider, dependents, reference_index, data, for_commit=True, verifier=verifier)
    except (CompactSkip, *READ_ERRORS) as exc:
        return skip(exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED", detail=str(exc))
    rdir.mkdir(exist_ok=True)
    rec = {
        "schema": "modops.compact.v1", "plugin": name, "provider": provider, "source_sha256": before_hash,
        "target_sha256": digest(candidate), "formids": {f"{k:08X}": f"{v:08X}" for k, v in mapping.items()}, "counts": stats,
    }
    temp = path.with_name(".modops-compact-" + path.name + ".tmp")  # blocker scans skip .modops-*, so a killed run can retry
    try:
        temp.write_bytes(candidate)
        atomic_replace_bytes(orig_file, data, make_parents=True, durable=True)
        write_json(receipt, rec, indent=2, sort_keys=False)
        os.replace(temp, path)  # last: a killed run stays restorable
    except BaseException:
        unlink_ok(orig_file)
        unlink_ok(receipt)
        raise
    finally: unlink_ok(temp)
    return {
        "plugin": name, "mod": provider, "status": "COMPACTED",
        "new_records": len(mapping), "source_sha256": before_hash, "target_sha256": rec["target_sha256"],
    }
def compact_capacity(ctx, candidates, *, allow=False, reference_index=None):
    compacted = []
    skipped = []
    for c in candidates:
        if c.get("reason") != "NEW_FORMID_OUT_OF_RANGE": continue
        res = compact_one(ctx, c["plugin"], provider=c["mod"], dependents=gseq(c, "dependents"), allow=allow, reference_index=reference_index)
        print(f"[compact] {res['plugin']}: {res['status']} {gs(res, 'reason')}")
        (compacted if res["status"] in _QT104 else skipped).append(res)
    return compacted, skipped
def restore_compact_cli(ctx, plugin, *, provider=None):
    from modops import ModopsError, skyrim_running
    from modops_worldqa import mo2_running
    if skyrim_running(): raise ModopsError("SKYRIM_ALREADY_RUNNING: close SkyrimSE.exe before restore-compact")
    if mo2_running(): raise ModopsError("MO2_ALREADY_RUNNING: close ModOrganizer.exe before restore-compact")
    if Path(plugin).name != plugin or not plugin.lower().endswith(".esp"):
        raise ModopsError("restore-compact requires an exact ESP filename")
    root = mp(ctx)
    cands = [
        p for f in (root.iterdir() if isd(root) else ())
        if isd(f) and (provider is None or ncf(f) == provider.casefold())
        for p in f.iterdir() if isf(p) and ncf(p) == plugin.casefold()
    ]
    if len(cands) != 1: raise ModopsError(f"restore-compact: expected one installed {plugin}, found {len(cands)}")
    return restore_compacted(cands[0])
