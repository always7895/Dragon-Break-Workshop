"""Conservative, reversible ESL FormID compaction for supported TES4 layouts."""
import os, struct
from pathlib import Path
from modops_shared import atomic_replace_bytes, read_json_or, sha256_bytes as digest, write_json
from modops_stability import eligibility, scan_formids
from modops_vfs_engine import (COMPRESSED, FORMS_IN_GROUP_LABEL, LAYOUTS,
    MAX_RECORD, MEDIA as MEDIA_SUFFIXES, PLUGIN_EXTS, SUPPORTED_RECORDS,
    TEXT_SUFFIXES, CompactSkip, _subrecords, all_dependents, allocation,
    archive_receipt, archive_reference, hedr_version, logical_structure,
    ordered_mods, prefer_pluginless_variant, read_tes4, restore_compacted,
    transform, validate_rewrite, verify_no_high_own_formids)
PLUGIN_SUFFIXES = set(PLUGIN_EXTS)
def external_blocker(ctx, path, provider, active_mods=None):
    target = path.name.casefold()
    if not path.parent.is_dir(): return "NO_PROVIDER"
    if provider.casefold() == "generated" or any((path.parent / m).exists() or (path.parent / m).is_symlink() for m in (".modops-synthesis.json", ".modops-cht-fill.json", ".modops-generate.json", ".modops-grass.json", ".modops-autogen.json")): return "GENERATED_OUTPUT"
    active_mods = ordered_mods(ctx.profile_dir) if active_mods is None else active_mods
    folders = [Path(ctx.mo2) / "mods" / provider] + [Path(ctx.mo2) / "mods" / m for m in active_mods if m.casefold() != provider.casefold()] + [Path(ctx.mo2) / "overwrite"] + ([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else [])
    excluded = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png"}
    needle, wide, seen = target.encode("utf-8"), target.encode("utf-16le"), set()
    for root in folders:
        if not root.is_dir(): continue
        try:
            for file in root.rglob("*"):
                if file.is_symlink(): return "EXTERNAL_LINK_UNVERIFIED"
                if not file.is_file() or file == path or (canon := str(file).casefold()) in seen: continue
                seen.add(canon)
                rel, sfx = file.relative_to(root).as_posix().casefold(), file.suffix.casefold()
                if "facegendata" in rel and target in rel: return "FACEGEN"
                if rel.startswith("sound/voice/") and f"/{target}/" in f"/{rel}/": return "VOICE_FILES"
                if sfx == ".seq" and file.stem.casefold() == path.stem.casefold(): return "SEQ_FILE"
                if sfx in (".bsa", ".ba2"):
                    if (reason := archive_reference(file, target)): return reason
                    continue
                if sfx in excluded or file.name.startswith(".modops-") or ".modops-compact" in file.parts: continue
                if target in rel: return "PATH_FILENAME_REFERENCE"
                if file.stat().st_size > MAX_RECORD: return "CONFIG_UNREADABLE"
                low = file.read_bytes().lower()
                if needle in low or wide in low: return "PEX_GETFORMFROMFILE" if sfx == ".pex" else "DLL_PLUGIN_REFERENCE" if sfx == ".dll" else "CONFIG_FORMID_REFERENCE"
        except (OSError, ValueError, UnicodeError): return "CONFIG_UNREADABLE"
    return None
def has_cht_translation(ctx, provider):
    import modops
    try: rows = modops.load_json(ctx.catalogue).get("entries", ())
    except (OSError, ValueError): return True
    key = provider.casefold()
    return any((str(e.get("name", "")).casefold() == key and e.get("cht")) or (e.get("category") == "Translation" and any(str(r).casefold() == key for f in ("requires", "patch_for") for r in e.get(f, ()))) for e in rows if isinstance(e, dict))
def _check_compactable(ctx, path, provider, dependents, reference_index, *, for_commit=False):
    from modops_saverefs import save_blocker
    info = scan_formids(path)
    info["hedr_version"] = hedr_version(path)
    good, reason = eligibility(info)
    if good or reason != "NEW_FORMID_OUT_OF_RANGE": raise CompactSkip("ALREADY_ELIGIBLE" if good else reason)
    if for_commit and info["new_records"] >= 4096: raise CompactSkip("TOO_MANY_NEW_RECORDS")
    if dependents: raise CompactSkip("HAS_ACTIVE_DEPENDENTS", ", ".join(dependents) if for_commit else "")
    if for_commit and info.get("flags", 0) & 1: raise CompactSkip("ESM_MASTER")
    if ctx.catalogue.is_file() and has_cht_translation(ctx, provider): raise CompactSkip("CHT_TRANSLATION_DEPENDENCY")
    if (blocked := (external_blocker(ctx, path, provider) if reference_index is None else reference_index["hits"].get(path.name.casefold()))): raise CompactSkip(blocked)
    explicit = {str(v).casefold() for v in getattr(ctx, "compact_plugins", ())}
    if (saved := save_blocker(ctx, path.name, owner_override=path.name.casefold() in explicit, inventory=reference_index["saves"] if reference_index else None, all_profiles=True)): raise CompactSkip(saved)
    return info
def preview_one(ctx, name, *, provider, dependents=(), reference_index=None):
    path = ctx.mo2 / "mods" / provider / name
    if not path.is_file() or path.is_symlink() or path.suffix.casefold() != ".esp": return False, "NOT_REGULAR_ESP"
    try:
        info = _check_compactable(ctx, path, provider, dependents, reference_index)
        original = path.read_bytes()
        mapping = allocation(info)
        proposed, stats = transform(original, mapping, light=True)
        validate_rewrite(original, proposed, mapping, stats)
        return True, "PROVEN_COMPACTABLE"
    except (CompactSkip, OSError, ValueError, struct.error) as exc: return False, exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED"
def budget_compaction_projection(ctx, entries):
    if not bool(getattr(ctx, "compact", False)): return []
    try: depends = all_dependents(ctx, entries)
    except CompactSkip: return []
    import modops
    candidates, seen = [], set()
    for row in entries:
        if not isinstance(row, dict) or not row.get("enabled", True) or not isinstance((owner := row.get("name")), str): continue
        try:
            if modops.requires_install(ctx, row): continue
        except (OSError, ValueError): continue
        for plugin in row.get("plugins", []):
            if (key := plugin.casefold()) not in seen and key not in depends:
                seen.add(key)
                if preview_one(ctx, plugin, provider=owner, dependents=depends.get(key, ()))[0]: candidates.append(plugin)
    return candidates
def compact_one(ctx, name, *, provider, dependents=(), allow=True, verifier=validate_rewrite, reference_index=None):
    path = ctx.mo2 / "mods" / provider / name
    if not allow: return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"}
    if path.suffix.lower() != ".esp" or not path.is_file() or path.is_symlink(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "NOT_REGULAR_ESP"}
    rdir = path.parent / ".modops-compact"
    orig_file, receipt, before_hash = rdir / (name + ".orig"), rdir / (name + ".json"), digest(data := path.read_bytes())
    if receipt.exists() or orig_file.exists():
        if isinstance(prev := read_json_or(receipt, {}, encoding="utf-8"), dict) and orig_file.is_file():
            orig_hash = digest(orig_file.read_bytes())
            if prev.get("target_sha256") == before_hash and orig_hash == prev.get("source_sha256"): return {"plugin": name, "mod": provider, "status": "ALREADY_COMPACTED", "source_sha256": prev["source_sha256"]}
            if prev.get("source_sha256") == before_hash and orig_hash == before_hash: archive_receipt(rdir, name)
        if receipt.exists() or orig_file.exists(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "RECEIPT_CONFLICT"}
    try:
        mapping = allocation(_check_compactable(ctx, path, provider, dependents, reference_index, for_commit=True))
        candidate, stats = transform(data, mapping, light=True)
        verifier(data, candidate, mapping, stats)
    except (CompactSkip, OSError, ValueError, struct.error) as exc: return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED", "detail": str(exc)}
    rdir.mkdir(exist_ok=True)
    rec = {"schema": "modops.compact.v1", "plugin": name, "provider": provider, "source_sha256": before_hash, "target_sha256": digest(candidate), "formids": {f"{k:08X}": f"{v:08X}" for k, v in mapping.items()}, "counts": stats}
    if (temp := path.with_name(path.name + ".modops-compact-tmp")).exists(): return {"plugin": name, "mod": provider, "status": "SKIPPED", "reason": "TEMP_FILE_EXISTS"}
    installed = False
    try:
        temp.write_bytes(candidate)
        atomic_replace_bytes(orig_file, data, make_parents=True)
        os.replace(temp, path)
        installed = True
        write_json(receipt, rec, indent=2, sort_keys=False)
    except BaseException:
        if installed: atomic_replace_bytes(path, data, make_parents=False)
        orig_file.unlink(missing_ok=True)
        receipt.unlink(missing_ok=True)
        raise
    finally: temp.unlink(missing_ok=True)
    return {"plugin": name, "mod": provider, "status": "COMPACTED", "new_records": len(mapping), "source_sha256": before_hash, "target_sha256": rec["target_sha256"]}
def compact_capacity(ctx, candidates, *, allow=False, reference_index=None):
    compacted, skipped = [], []
    for c in candidates:
        if c.get("reason") != "NEW_FORMID_OUT_OF_RANGE": continue
        res = compact_one(ctx, c["plugin"], provider=c["mod"], dependents=c.get("dependents") or (), allow=allow, reference_index=reference_index)
        print(f"[compact] {res['plugin']}: {res['status']} {res.get('reason', '')}")
        (compacted if res["status"] in ("COMPACTED", "ALREADY_COMPACTED") else skipped).append(res)
    return compacted, skipped
def restore_compact_cli(ctx, plugin, *, provider=None):
    from modops import ModopsError
    if Path(plugin).name != plugin or not plugin.lower().endswith(".esp"): raise ModopsError("restore-compact requires an exact ESP filename")
    root = Path(ctx.mo2) / "mods"
    cands = [p for f in (root.iterdir() if root.is_dir() else ()) if f.is_dir() and (provider is None or f.name.casefold() == provider.casefold()) for p in f.iterdir() if p.is_file() and p.name.casefold() == plugin.casefold()]
    if len(cands) != 1: raise ModopsError(f"restore-compact: expected one installed {plugin}, found {len(cands)}")
    return restore_compacted(cands[0])
FORMID_OPS = frozenset(("compact", "merge", "esl_flag"))  # each re-homes refs a save holds
def formid_change_save_lock(plugins, op, save_plugins, *, uncertain=(), allow_save_loss=False, has_saves=True):
    """C-5: block FormID-changing ESL compaction, merging or ESL flagging of a plugin an active save uses."""
    if op not in FORMID_OPS: raise ValueError(f"FORMID_OP_UNKNOWN: {op}")
    if allow_save_loss or not has_saves: return None
    if (hit := sorted({p.casefold() for p in plugins} & {p.casefold() for p in save_plugins})):
        return f"QUARANTINED_SAVE_LOCK: FORMID_{op.upper()} " + ", ".join(hit)
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if uncertain else None
