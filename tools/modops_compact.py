from modops_shared import use_shared, sha256_bytes as digest
use_shared(globals(), 'compact_c')
from modops_stability import eligibility, scan_formids
from modops_vfs_engine import (
    CompactSkip, READ_ERRORS, _folded, all_dependents, all_form_version_44, allocation, archive_receipt,
    build_reference_index, hedr_version, partition_dependents, prefer_pluginless_variant, restore_compacted,
    transform, validate_rewrite, verify_no_high_own_formids,
)
_GEN_MARKERS = _QT100
def external_blocker(ctx, path, provider, active_mods=None):
    return "NO_PROVIDER" if nisd(path.parent) else "GENERATED_OUTPUT" if cfeq(provider, "generated") or any(
        exi(p := path.parent / m) or p.is_symlink() for m in _GEN_MARKERS
    ) else vget(build_reference_index(ctx, [{"plugin": path.name, "mod": provider}], progress_every=0), "hits", ncf(path))
def has_cht_translation(ctx, provider):
    try: rows = gt(read_json(ctx.catalogue), "entries")
    except _E_OV: return True
    key = provider.casefold()
    return any(
        (gcf(e, "name") == key and e.get("cht"))
        or (geq(e, "category", "Translation") and key in _folded(str(r) for f in _QT101 for r in gt(e, f)))
        for e in rows if is_dict(e)
    )
def _esp_ok(path):
    return isf(path) and nsym(path) and extcf_eq(path, '.esp')
def _check_compactable(ctx, path, provider, dependents, reference_index, *, for_commit=False, data=None):
    from modops_vfs_engine import save_blocker
    info = scan_formids(path)
    info["hedr_version"] = hedr_version(path)
    if data is not None:
        info["all_form_version_44"] = all_form_version_44(data)
    good, reason = eligibility(info)
    if good or reason != "NEW_FORMID_OUT_OF_RANGE":
        raise CompactSkip("ALREADY_ELIGIBLE" if good else reason)
    if for_commit and vge(info, "new_records", 4096):
        raise CompactSkip("TOO_MANY_NEW_RECORDS")
    real_deps, regen_deps = partition_dependents(dependents)
    if real_deps:
        raise CompactSkip("HAS_ACTIVE_DEPENDENTS", jc(real_deps) if for_commit else "")
    info["_regen_deps"] = regen_deps
    if for_commit and g0(info, "flags") & 1:
        raise CompactSkip("ESM_MASTER")
    if isf(ctx.catalogue) and has_cht_translation(ctx, provider):
        raise CompactSkip("CHT_TRANSLATION_DEPENDENCY")
    if (blocked := (external_blocker(ctx, path, provider) if reference_index is None else vget(reference_index, "hits", ncf(path)))):
        raise CompactSkip(blocked)
    explicit = _folded(map(str, getattr(ctx, "compact_plugins", ())))
    if (saved := save_blocker(ctx, path.name, owner_override=ncf(path) in explicit, inventory=reference_index["saves"] if reference_index else None,
        all_profiles=True)):
        raise CompactSkip(saved)
    return info
def _rewrite(ctx, path, provider, dependents, reference_index, data, *, for_commit=False, verifier=validate_rewrite, allow_hedr_upgrade=False):
    candidate, stats = transform(data, (mapping := allocation((info := _check_compactable(ctx, path, provider, dependents, reference_index,
        for_commit=for_commit, data=data)), allow_hedr_upgrade=allow_hedr_upgrade)), light=True, upgrade_hedr=(hedr_up := gb(info, '_hedr_upgrade')))
    if hedr_up:
        verifier(data, candidate, mapping, stats, upgrade_hedr=True)
    else:
        verifier(data, candidate, mapping, stats)
    return (mapping, candidate, stats, hedr_up, tuple(gt(info, '_regen_deps')))
def preview_one(ctx, name, *, provider, dependents=(), reference_index=None, allow_hedr_upgrade=False):
    if not _esp_ok((path := mp(ctx, provider, name))): return _QT102
    try:
        _rewrite(ctx, path, provider, dependents, reference_index, path.read_bytes(), allow_hedr_upgrade=allow_hedr_upgrade)
        return _QT103
    except (CompactSkip, *READ_ERRORS) as exc:
        return False, exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED"
def budget_compaction_projection(ctx, entries):
    if ngaf(ctx, 'compact'):
        return []
    try:
        depends = all_dependents(ctx, entries)
    except CompactSkip:
        return []
    import modops
    todo = []
    seen = set()
    for row in entries:
        if ndict(row) or not gt1(row, 'enabled') or ntext((owner := gnm(row))):
            continue
        try:
            if modops.requires_install(ctx, row):
                continue
        except _E_OV:
            continue
        for plugin in gl(row, 'plugins'):
            if (key := plugin.casefold()) not in seen and key not in depends:
                seen.add(key)
                ap(todo, plugin, owner, key)
    if not todo:
        return []
    ref_idx = build_reference_index(ctx, [{'plugin': p, 'mod': o} for p, o, _ in todo], progress_every=0)
    return [plugin for plugin, owner, key in todo if preview_one(ctx, plugin, provider=owner, dependents=gt(depends, key), reference_index=ref_idx)[0]]
def _rel_mod(ctx): return __import__("modops_relief") if ga(ctx, "profile_dir") and isd(ctx.profile_dir) else None
def _has_tx(ctx, rel, name, min_l, exact=False):
    return any((veq(t, "layer", min_l) if exact else vgt(t, "layer", min_l))
               and any(cfk(r, "plugin") == cf(name) and ng(r, "restored_at") for r in gseq(t, "receipts")) for t in rel._act_txs(ctx))
def compact_one(ctx, name, *, provider, dependents=(), allow=True, verifier=validate_rewrite, reference_index=None, allow_hedr_upgrade=False):

    def skip(reason, **extra):
        return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": reason, **extra}
    if not allow:
        return skip("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT")
    if ga(ctx, "profile_dir") and isf(pf(ctx, "modops-adopted.json")) and __import__("modops_adopt").is_adopted_immutable(provider, ctx):
        return skip("ADOPTED_IMMUTABLE")
    if not _esp_ok((path := mp(ctx, provider, name))):
        return skip("NOT_REGULAR_ESP")
    orig_file = (rdir := path.with_name(".modops-compact")) / (name + ".orig")
    before_hash = digest((data := path.read_bytes()))
    if nexi((receipt := (rdir / (name + ".json")))) and isf(orig_file) and (digest(orig_file.read_bytes()) == before_hash):
        orig_file.unlink()
    if exi(receipt) or exi(orig_file):
        if is_dict((prev := read_json_or(receipt, {}, encoding="utf-8"))) and isf(orig_file):
            orig_hash = digest(orig_file.read_bytes())
            if geq(prev, "target_sha256", before_hash) and orig_hash == prev.get("source_sha256"):
                if (rel := _rel_mod(ctx)) and (not _has_tx(ctx, rel, name, 2, exact=True)):
                    rel.sync_l2_receipt(ctx, provider, name, orig_file.read_bytes(), data, {i16(k): i16(v) for k, v in gmit(prev, "formids")},
                        hedr_upgraded=gb(prev, "hedr_upgraded"), invalidated=gseq(prev, "invalidated_generators"))
                return mk("plugin mod status source_sha256", name, provider, "ALREADY_COMPACTED", prev["source_sha256"])
            if geq(prev, "source_sha256", before_hash) and orig_hash == before_hash:
                archive_receipt(rdir, name)
        if exi(receipt) or exi(orig_file):
            return skip("RECEIPT_CONFLICT")
    try:
        mapping, candidate, stats, hedr_up, regen_deps = _rewrite(ctx, path, provider, dependents, reference_index, data, for_commit=True,
            verifier=verifier, allow_hedr_upgrade=allow_hedr_upgrade)
    except (CompactSkip, *READ_ERRORS) as exc:
        return skip(exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED", detail=str(exc))
    rdir.mkdir(exist_ok=True)
    rec = mk("schema plugin provider source_sha256 target_sha256 formids counts hedr_upgraded invalidated_generators", "modops.compact.v1", name, provider,
        before_hash, digest(candidate), {f'{k:08X}': f'{v:08X}' for k, v in mapping.items()}, stats, hedr_up, list(regen_deps))
    temp = path.with_name(".modops-compact-" + path.name + ".tmp")
    try:
        temp.write_bytes(candidate)
        arb_d(orig_file, data)
        write_json(receipt, rec, indent=2, sort_keys=False)
        os.replace(temp, path)
    except BaseException:
        unlink_ok(orig_file)
        unlink_ok(receipt)
        raise
    finally:
        unlink_ok(temp)
    if (rel := _rel_mod(ctx)):
        rel.sync_l2_receipt(ctx, provider, name, data, candidate, mapping, hedr_upgraded=hedr_up, invalidated=regen_deps)
    return mk("plugin mod status new_records source_sha256 target_sha256 hedr_upgraded invalidated_generators", name, provider, "COMPACTED", len(mapping),
        before_hash, rec["target_sha256"], hedr_up, list(regen_deps))
def compact_capacity(ctx, candidates, *, allow=False, reference_index=None, allow_hedr_upgrade=False):
    compacted = []
    skipped = []
    for c in candidates:
        if gne(c, "reason", "NEW_FORMID_OUT_OF_RANGE"):
            continue
        pfm("[compact] {}: {} {}", (res := compact_one(ctx, c["plugin"], provider=c["mod"], dependents=gseq(c, "dependents"), allow=allow,
            reference_index=reference_index, allow_hedr_upgrade=allow_hedr_upgrade))["plugin"], res["status"], gs(res, "reason"))
        (compacted if vin(res, "status", _QT104) else skipped).append(res)
    return (compacted, skipped)
def restore_compact_cli(ctx, plugin, *, provider=None):
    from modops import ModopsError, skyrim_running
    from modops_worldqa import mo2_running
    if skyrim_running():
        raise ModopsError("SKYRIM_ALREADY_RUNNING: close SkyrimSE.exe before restore-compact")
    if mo2_running():
        raise ModopsError("MO2_ALREADY_RUNNING: close ModOrganizer.exe before restore-compact")
    if pn_of(plugin) != plugin or new(plugin.lower(), ".esp"):
        raise ModopsError("restore-compact requires an exact ESP filename")
    root = mp(ctx)
    if lne((cands := [p for f in (root.iterdir() if isd(root) else ()) if isd(f)
        and (provider is None or ncf(f) == provider.casefold()) for p in f.iterdir() if isf(p) and ncf(p) == plugin.casefold()]), 1):
        raise ModopsError("restore-compact: expected one installed {}, found {}".format(plugin, len(cands)))
    if (rel := _rel_mod(ctx)) and _has_tx(ctx, rel, plugin, 2):
        raise ModopsError("RELIEF_HIGHER_LAYER_ACTIVE: run restore-relief before restore-compact for " + plugin)
    inv = set(gseq(prev_rec,
        "invalidated_generators")) if is_dict((prev_rec := read_json_or(cands[0].with_name(".modops-compact") / (cands[0].name + ".json"), None,
        encoding="utf-8"))) else set()
    out = restore_compacted(cands[0])
    if rel:
        inv.update(rel.mark_plugin_restored(ctx, plugin, layer=2))
        if inv:
            rel.invalidate_step6_receipts(ctx, sorted(inv))
    return out
