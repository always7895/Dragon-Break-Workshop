"""Modlist sizes: 1,000 baseline, 500-mod increments, at most 10,000."""
from __future__ import annotations
import datetime as dt, hashlib, json, math, os, re, shutil, stat, struct, zipfile
from collections import Counter
from functools import lru_cache
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or
SMOKE = 0
VERIFIED_MAX = 1500
SMOKE_FILE = Path(__file__).resolve().parents[1] / "config" / "smoke-tier.json"
TIER_STATES = ("VERIFIED", "UNVERIFIED")
@lru_cache(maxsize=4)
def _smoke_file(path, mtime_ns, size):
    names = json.loads(path.read_text(encoding="utf-8-sig"))["entries"]
    if not isinstance(names, list) or not names or any(not isinstance(n, str) or not n for n in names) or len({n.casefold() for n in names}) != len(names):
        raise ValueError("invalid names")
    return frozenset(n.casefold() for n in names)
def smoke_names(catalogue=None):
    try:
        info = SMOKE_FILE.stat()
        names = _smoke_file(SMOKE_FILE, info.st_mtime_ns, info.st_size)
        if catalogue is not None and not names <= {r.get("name", "").casefold() for r in catalogue["entries"] if isinstance(r, dict) and r.get("enabled", True)}:
            raise ValueError("missing or disabled smoke entry")
        return names
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc: _error(f"invalid smoke tier: {exc}")
def selected_entry(entry, catalogue, size):
    return str(entry.get("name", "")).casefold() in smoke_names() if size == SMOKE else tier_of(entry, size_policy(catalogue)) <= size
def size_label(size): return "UNVERIFIED" if type(size) is int and size > VERIFIED_MAX else "AUDITED"
def parse_size(value):
    if str(value).casefold() == "smoke": return SMOKE
    try:
        parsed = int(value)
        if parsed == SMOKE: raise ValueError("use smoke rather than 0")
        return parsed
    except (ValueError, TypeError): raise ValueError("size must be smoke or an integer")
def _error(message):
    from modops import ModopsError
    raise ModopsError(message)
def size_policy(catalogue):
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    if not isinstance(scale, dict): _error("catalogue scale must be an object")
    policy = {k: scale.get(k, d) for k, d in (("size_unit", 500), ("size_base", 1000), ("size_max", 10000), ("size", 1000))}
    for f, v in policy.items():
        if type(v) is not int: _error(f"scale.{f} must be an integer")
    unit, base, maximum, size = policy["size_unit"], policy["size_base"], policy["size_max"], policy["size"]
    if unit != 500 or base != 1000 or maximum > 10000 or maximum < base or (maximum - base) % unit: _error("scale size policy requires base 1000, unit 500, maximum <= 10000")
    if not base <= size <= maximum or (size - base) % unit: _error(f"scale.size must be a multiple of {unit} between {base} and {maximum}")
    return policy
def validate_tier(tier, policy, *, label="tier"):
    if type(tier) is not int or not (policy["size_base"] <= tier <= policy["size_max"]) or (tier - policy["size_base"]) % policy["size_unit"]:
        _error(f"{label} must be one of {policy['size_base']}, {policy['size_base'] + policy['size_unit']}, ... {policy['size_max']}")
    return tier
def profile_size(ctx, policy=None):
    directory = getattr(ctx, "profile_dir", None)
    if directory is None or not (path := Path(directory) / "modops-size.json").is_file(): return None
    try: data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc: _error(f"invalid profile size state {path}: {type(exc).__name__}")
    if not isinstance(data, dict) or data.get("schema") != "modops.size.v1": _error(f"invalid profile size state {path}: schema")
    return SMOKE if data.get("size") == "smoke" else validate_tier(data.get("size"), policy or size_policy({}), label="saved profile size")
def selected_size(ctx_or_args, catalogue):
    policy, saved, override = size_policy(catalogue), profile_size(ctx_or_args, size_policy(catalogue)), getattr(ctx_or_args, "size", None)
    if override is not None:
        chosen = SMOKE if type(override) is int and override == SMOKE else validate_tier(override, policy, label="--size")
        cmd, base = getattr(ctx_or_args, "command", None), saved if saved is not None else policy["size"]
        if cmd in ("update", "compat", "conflicts", "capacity", "generate", "skse-scan", "grass", "tune") and chosen != base:
            _error(f"{cmd} cannot change modlist size from {base} to {chosen}; use go --size {chosen}")
        return chosen
    return saved if saved is not None else policy["size"]
def commit_go_size(ctx, catalogue, *, clock=None):
    from modops import write_json
    size, path = selected_size(ctx, catalogue), Path(ctx.profile_dir) / "modops-size.json"
    write_json(path, {"schema": "modops.size.v1", "size": "smoke" if size == SMOKE else size, "changed_at": (clock or (lambda: dt.datetime.now(dt.timezone.utc)))().isoformat()})
    return path
def describe_go_resize(ctx, catalogue, selected_rows, *, allow_save_loss=False):
    from modops import read_catalogue
    from modops_saverefs import newest_save_plugin_sets
    policy, saved, after = size_policy(catalogue), profile_size(ctx, size_policy(catalogue)), selected_size(ctx, catalogue)
    has_profile = getattr(ctx, "profile_dir", None) is not None and (Path(ctx.profile_dir) / "modlist.txt").is_file()
    before = saved if saved is not None else (policy["size"] if has_profile else after)
    if before == after: return {"previous": before, "new": after, "enabled": [], "disabled": []}
    orig, prev_sel, prev_high = getattr(ctx, "size", None), getattr(ctx, "_size_selected", None), getattr(ctx, "_size_higher_count", None)
    try:
        ctx.size = before
        old_rows = read_catalogue(ctx)
    finally:
        ctx.size = orig
        if prev_sel is not None: ctx._size_selected = prev_sel
        if prev_high is not None: ctx._size_higher_count = prev_high
    older, current = {r["name"].casefold(): r for r in old_rows}, {r["name"].casefold(): r for r in selected_rows}
    enabled, disabled = [r["name"] for k, r in current.items() if k not in older], [r["name"] for k, r in older.items() if k not in current]
    print(f"[size] explicit resize: {before} -> {after}" + (f" (UNVERIFIED: above the audited {VERIFIED_MAX} tier)" if size_label(after) == "UNVERIFIED" else ""))
    for n in sorted(enabled, key=str.casefold): print("[size] enable " + n)
    for n in sorted(disabled, key=str.casefold): print("[size] disable " + n)
    if disabled and not allow_save_loss and (lock := resize_save_lock(old_rows, selected_rows, *newest_save_plugin_sets(ctx))):
        _error(f"size {after} would disable save plugins: {lock.partition(': ')[2] or 'unverified save headers'}; use go --size {after} --allow-save-loss to proceed")
    return {"previous": before, "new": after, "enabled": enabled, "disabled": disabled}
def resize_save_lock(old_rows, new_rows, save_plugins, uncertain=(), *, allow_save_loss=False, has_saves=True):
    """C-5: any resize direction (upward, same-tier renewal, downward) that drops a save's plugin is locked."""
    current = {r["name"].casefold() for r in new_rows}
    gone = [r for r in old_rows if r["name"].casefold() not in current]
    if not gone or allow_save_loss or not has_saves: return None
    lost = {p.casefold() for r in gone for p in r.get("plugins", [])}
    if (affected := sorted(lost & {p.casefold() for p in save_plugins})): return "QUARANTINED_SAVE_LOCK: " + ", ".join(affected)
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if uncertain else None
def load_order_master_digest(masters):
    return hashlib.sha256("\n".join(m.casefold() for m in masters).encode("utf-8")).hexdigest()
def tier_of(row, policy): return validate_tier(row.get("tier", policy["size_base"]), policy, label=f"{row.get('name', 'entry')}.tier")
def counts(catalogue):
    policy, res = size_policy(catalogue), {}
    for row in catalogue.get("entries", []):
        if isinstance(row, dict) and row.get("enabled", True):
            k = str(tier_of(row, policy))
            res[k] = res.get(k, 0) + 1
    return dict(sorted(res.items(), key=lambda i: int(i[0])))
def sizes_json(catalogue, override=None):
    policy = size_policy(catalogue)
    size = "smoke" if type(override) is int and override == SMOKE else validate_tier(override, policy, label="--size") if override is not None else policy["size"]
    tiers = counts(catalogue)
    res = {"size": size, "unit": policy["size_unit"], "max": policy["size_max"], "tiers": tiers, "verified_max": VERIFIED_MAX, "unverified": [int(t) for t in tiers if size_label(int(t)) == "UNVERIFIED"]}
    if (st := tier_status(catalogue)): res["status"] = st
    return res
def tier_status(catalogue):
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    raw = scale.get("tier_status", {}) if isinstance(scale, dict) else {}
    if not isinstance(raw, dict): _error("scale.tier_status must be an object")
    policy, res = size_policy(catalogue), {}
    for key, val in raw.items():
        if not (isinstance(key, str) and key.isdecimal()) or val not in TIER_STATES: _error(f"scale.tier_status.{key} must be VERIFIED or UNVERIFIED")
        validate_tier(int(key), policy, label=f"scale.tier_status.{key}")
        res[str(int(key))] = val
    return dict(sorted(res.items(), key=lambda i: int(i[0])))
def assign_tier(existing, additions, row, batch, policy):
    if (direct := row.get("tier", batch.get("tier"))) is not None: return validate_tier(direct, policy, label=f"{row.get('name', 'entry')}.tier")
    enabled = [e for e in existing + additions if e.get("enabled", True)]
    highest = max((tier_of(e, policy) for e in enabled), default=policy["size_base"])
    count = sum(1 for e in enabled if tier_of(e, policy) <= highest)
    return validate_tier(highest if count < highest else highest + policy["size_unit"], policy, label=f"{row.get('name', 'entry')}.tier")
def assign_batch_tiers(existing, batch, policy, *, baseline=(), reporter=print):
    rows = batch.get("entries", ())
    names = {r["name"].casefold(): i for i, r in enumerate(rows) if isinstance(r, dict) and isinstance(r.get("name"), str)}
    existing_by_name = {r["name"].casefold(): r for r in existing if isinstance(r, dict) and isinstance(r.get("name"), str)}
    forced_base = {str(ref).casefold() for e in existing if isinstance(e, dict) and tier_of(e, policy) == policy["size_base"] for k in ("requires", "patch_for") for ref in e.get(k, ())}
    baseline_names, order, states = {(str(i.get("name", "")) if isinstance(i, dict) else str(i)).casefold() for i in baseline}, [], {}
    def visit(i):
        if states.get(i) == 2: return
        if states.get(i) == 1: _error("cyclic batch dependencies prevent safe tier assignment")
        states[i] = 1
        if isinstance((row := rows[i]), dict):
            for k in ("requires", "patch_for"):
                for nm in row.get(k, ()):
                    if (ch := names.get(str(nm).casefold())) is not None and ch != i: visit(ch)
        states[i] = 2
        order.append(i)
    for idx in range(len(rows)): visit(idx)
    virtual, assigned, explicit_high = [], {}, policy["size_base"]
    for i in order:
        row = rows[i]
        if not isinstance(row, dict) or not isinstance(row.get("name"), str): continue
        name, direct, natural = row["name"], row.get("tier", batch.get("tier")), assign_tier(existing, virtual, row, batch, policy)
        needed = [assigned[names[k]] if (k := str(ref).casefold()) in names and names[k] in assigned else tier_of(existing_by_name[k], policy) for f in ("requires", "patch_for") for ref in row.get(f, ()) if (k := str(ref).casefold()) in names and names[k] in assigned or k in existing_by_name]
        adjusted = validate_tier(max([natural] + needed), policy, label=name + ".tier")
        if adjusted > natural and reporter: reporter(f"[grow] raised tier for {name}: {natural} -> {adjusted} (requires/patch target must exist at the same size)")
        if direct is not None and adjusted > explicit_high: explicit_high = adjusted
        elif direct is None and natural >= explicit_high and explicit_high > policy["size_base"] and reporter:
            reporter(f"[grow] auto tier for {name} follows prior explicit higher tier {explicit_high}")
        if (name.casefold() in baseline_names or name.casefold() in forced_base) and adjusted != policy["size_base"]:
            _error(f"baseline/size-1000 dependency {name} cannot be at tier {adjusted}")
        assigned[i] = adjusted
        virtual.append({"name": name, "tier": adjusted, "enabled": True})
    return assigned
def future_size_entries(ctx, catalogue):
    import fnmatch
    import modops
    size_policy(catalogue)
    chosen, kd, rt, out = selected_size(ctx, catalogue), (getattr(ctx, "rules", {}) or {}).get("keep_disabled", []), modops.runtime_tuple(modops.RUNTIME), []
    for row in catalogue.get("entries", []):
        if not isinstance(row, dict) or not row.get("enabled", True) or selected_entry(row, catalogue, chosen): continue
        name = row.get("name")
        if not isinstance(name, str) or (row.get("supported_runtimes") is not None and modops.RUNTIME not in row["supported_runtimes"]): continue
        if (row.get("min_runtime") and rt < modops.runtime_tuple(row["min_runtime"])) or (row.get("max_runtime") and rt > modops.runtime_tuple(row["max_runtime"])): continue
        if any(isinstance(x, dict) and "mod_glob" in x and fnmatch.fnmatch(name.casefold(), x["mod_glob"].casefold()) for x in kd): continue
        out.append(row)
    return out
def cumulative_rows(catalogue, size):
    size_policy(catalogue)
    return [r for r in catalogue.get("entries", []) if isinstance(r, dict) and r.get("enabled", True) and selected_entry(r, catalogue, size)]
def tier_budget_table(catalogue, *, ctx=None, reporter=None, max_size=None, prepare=None):
    from modops import plugin_budget, plugin_budget_policy
    size_policy(catalogue)
    bp = plugin_budget_policy(catalogue)
    full_lim, light_lim = bp["hard_full"] - bp["reserve_full"], bp["light"]
    tiers = [SMOKE] if max_size == SMOKE else sorted({int(t) for t in counts(catalogue) if max_size is None or int(t) <= max_size} | ({max_size} if max_size not in (None, SMOKE) else set()))
    result = []
    for sz in tiers:
        rows = prepare(cumulative_rows(catalogue, sz)) if prepare is not None else cumulative_rows(catalogue, sz)
        b = plugin_budget(rows, ctx)
        row = {"size": sz, "entries": len(rows), "full": b["full"], "light": b["light"], "full_limit": full_lim, "light_limit": light_lim, "provisional": len(b.get("provisional_plugins", []))}
        row["over"] = row["full"] > full_lim or row["light"] > light_lim
        result.append(row)
        if reporter is not None:
            reporter(f"[size] {sz}: {row['entries']} entries; full {row['full']}/{full_lim}, light {row['light']}/{light_lim}" + (" OVER_CAPACITY" if row["over"] else "") + (" UNVERIFIED" if size_label(sz) == "UNVERIFIED" else ""))
    return result
def enforce_tier_budgets(catalogue, *, ctx=None, reporter=None):
    table = tier_budget_table(catalogue, ctx=ctx, reporter=reporter)
    if (bad := [r for r in table if r["over"]]):
        f = bad[0]
        _error(f"size {f['size']} plugin budget exceeded: full {f['full']}/{f['full_limit']}, light {f['light']}/{f['light_limit']}")
    return table
TIER_EXPANSION_FILE = Path(__file__).resolve().parents[1] / "config" / "tier-expansion.json"
def tier_expansion_readiness(catalogue, target_tier, *, policy_path=None, evidence=None, ctx=None):
    """M4 Phase D: BLOCKED on static failures, UNVERIFIED while live gates are open, READY only when all pass."""
    policy = size_policy(catalogue)
    validate_tier(target_tier, policy, label="target_tier")
    path = Path(policy_path or TIER_EXPANSION_FILE)
    try:
        if not isinstance(cfg := json.loads(path.read_text(encoding="utf-8-sig")), dict): raise ValueError("policy must be an object")
        step, raw_ver, raw_st, raw_gates = cfg["max_tier_step"], cfg["verified_tiers"], cfg["staged_targets"], cfg["required_live_gates"]
        full_cap, light_cap, ref_cap, raw_esl = cfg["max_full_plugins"], cfg["max_light_plugins"], cfg["max_ref_handles"], cfg["esl_bias_min_pct"]
        if (cfg["schema"] != "modops.tier-expansion.v1" or any(type(v) is not int or v < 1 for v in (step, full_cap, light_cap, ref_cap))
                or any(type(ls) is not list or any(type(v) is not int or v < 1 for v in ls) for ls in (raw_ver, raw_st)) or not raw_st
                or type(raw_gates) is not list or not raw_gates or any(type(g) is not str or not g.strip() for g in raw_gates)
                or type(raw_esl) not in (int, float) or not math.isfinite(esl_min := float(raw_esl)) or not (0.0 <= esl_min <= 100.0)):
            raise ValueError("schema, types or limits")
        verified, gates = set(raw_ver), list(raw_gates)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc: _error(f"invalid tier expansion policy {path}: {exc}")
    if not isinstance(ev := {} if evidence is None else evidence, dict): _error("tier expansion evidence must be an object")
    rows = cumulative_rows(catalogue, target_tier)
    delta, names = [r for r in rows if tier_of(r, policy) == target_tier], {str(r.get("name", "")).casefold() for r in rows}
    missing = sorted({f"{r.get('name')} -> {t}" for r in rows for k in ("requires", "patch_for") for t in (r.get(k) or ()) if str(t).casefold() not in names}, key=str.casefold)
    esl = round(100.0 * sum(1 for r in delta if not (ps := r.get("plugins") or ()) or r.get("light") is True or (r.get("light") is not False and all(str(p).casefold().endswith(".esl") for p in ps))) / len(delta), 2) if delta else None
    budget, st_map, refs = tier_budget_table(catalogue, ctx=ctx, max_size=target_tier)[-1], tier_status(catalogue), ev.get("ref_handles")
    checks = (("plugin_budget", budget["over"] or budget["full"] > full_cap or budget["light"] > light_cap), ("missing_dependencies", bool(missing)),
              ("esl_bias", esl is not None and esl < esl_min), ("ref_handles", refs is not None and (type(refs) is not int or refs < 0 or refs >= ref_cap)),
              ("staging", target_tier > VERIFIED_MAX and (step != policy["size_unit"] or target_tier not in raw_st or any(t not in verified and st_map.get(str(t)) != "VERIFIED" for t in range(VERIFIED_MAX, target_tier, step)))))
    blockers, open_gates = [n for n, bad in checks if bad], [g for g in gates if ev.get(g) != "PASS"]
    return {"schema": "modops.tier-readiness.v1", "target_tier": target_tier, "status": "BLOCKED" if blockers else "UNVERIFIED" if open_gates else "READY",
            "esl_bias_pct": esl, "missing_dependencies": missing, "open_gates": open_gates, "blockers": blockers, "budget": budget, "caps": {"full": full_cap, "light": light_cap}}
# M4 renewal (Stage 7, WH-12): wave quarantine R0..R8 in a sandbox, Rule-03 promotion receipts, best-in-slot scoring and host tuning.
RENEWAL_SCHEMA, JOURNAL_SCHEMA, QUARANTINE_SCHEMA, QUARANTINE_FILE = "modops.renewal-unit.v1", "modops.renewal-journal.v1", "modops.renewal-quarantine.v1", "modops-renewal-quarantine.json"
STAGES, RETRYABLE, MAX_WAVES_PER_TIER, MAX_WAVE_RETRIES, TIER_STEP = tuple(f"R{i}" for i in range(9)), frozenset(("R2", "R3", "R4", "R5", "R6")), 6, 1, 500
UNIT_KEYS = ("schema", "unit_id", "tier", "wave_index", "replaces_mods", "adds_entries", "save_safe", "rollback_snapshot_required")
_UNIT_ID, _HEX64 = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"), re.compile(r"[0-9a-f]{64}")
MAX_ARCHIVE_BYTES, MAX_ARCHIVE_FILES, ESL_FLAG = 8 << 30, 200_000, 0x0200
SNAPSHOT_FILES, SAVE_MODES = ("modlist.txt", "plugins.txt", "loadorder.txt"), ("active_save", "clean_save", "new_game")
def _journal(path, obj): atomic_replace_bytes(path, json.dumps(obj, sort_keys=True, indent=1).encode("utf-8"), make_parents=True, durable=True)
def validate_unit(u):
    """modops.renewal-unit.v1 check; returns the violations (empty list = valid)."""
    if not isinstance(u, dict): return ["SCHEMA_INVALID:unit"]
    names = lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    ok = {"schema": u.get("schema") == RENEWAL_SCHEMA, "unit_id": isinstance(u.get("unit_id"), str) and bool(_UNIT_ID.fullmatch(u["unit_id"])),
          "tier": type(u.get("tier")) is int and u["tier"] >= 1000 and u["tier"] % TIER_STEP == 0, "wave_index": type(u.get("wave_index")) is int and 1 <= u["wave_index"] <= MAX_WAVES_PER_TIER,
          "replaces_mods": names(u.get("replaces_mods")), "adds_entries": isinstance(u.get("adds_entries"), list), "save_safe": type(u.get("save_safe")) is bool,
          "rollback_snapshot_required": u.get("rollback_snapshot_required") is True}
    return [f"SCHEMA_INVALID:{k}" for k in UNIT_KEYS if not ok[k]] + [f"SCHEMA_UNKNOWN_KEY:{k}" for k in sorted(set(u) - set(UNIT_KEYS))]
def validate_waves(units):
    """Every unit valid, unique unit_id, and one unit per (tier, wave 1..6): at most 6 waves per tier."""
    errors, good = [f"{u.get('unit_id', '?') if isinstance(u, dict) else '?'}:{e}" for u in units for e in validate_unit(u)], [u for u in units if not validate_unit(u)]
    ids, waves = Counter(u["unit_id"] for u in good), Counter((u["tier"], u["wave_index"]) for u in good)
    return errors + [f"DUPLICATE_UNIT:{k}" for k, n in ids.items() if n > 1] + [f"DUPLICATE_WAVE:{t}:{w}" for (t, w), n in waves.items() if n > 1]
def tree_digest(root):
    """sha256 over sorted (posix relpath, file sha256); links, junctions and NTFS hardlinks are refused."""
    root, h = Path(root), hashlib.sha256()
    for p in sorted(root.rglob("*"), key=lambda q: q.relative_to(root).as_posix()):
        if p.is_symlink() or p.is_junction(): raise ValueError(f"STORE_LINK_REFUSED: {p}")
        if p.is_file() and p.stat().st_nlink > 1: raise ValueError(f"STORE_HARDLINK_REFUSED: {p}")
        if p.is_file(): h.update(p.relative_to(root).as_posix().encode("utf-8") + b"\0" + bytes.fromhex(hash_file(p)))
    return h.hexdigest()
def safe_extract(archive, dest, *, max_bytes=MAX_ARCHIVE_BYTES, max_files=MAX_ARCHIVE_FILES):
    """Unzip into a fresh dest: zip-slip/ADS/link members refused, file count and uncompressed bytes capped
    (zipfile never yields more than a member's declared size and CRC-checks it); any refusal removes dest."""
    (dest := Path(dest)).mkdir(parents=True)
    root = dest.resolve()
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if len(infos) > max_files or (written := sum(i.file_size for i in infos)) > max_bytes: raise ValueError("ARCHIVE_CAP_EXCEEDED")
            for info in infos:
                parts = [x for x in info.filename.replace("\\", "/").split("/") if x not in ("", ".")]
                out = root.joinpath(*parts).resolve()
                if info.filename[:1] in "/\\" or any(":" in x for x in parts) or not parts or stat.S_ISLNK(info.external_attr >> 16) or not out.is_relative_to(root):
                    raise ValueError(f"ARCHIVE_MEMBER_REFUSED: {info.filename!r}")
                if info.is_dir(): out.mkdir(parents=True, exist_ok=True)
                else:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as src, open(out, "xb") as dst: shutil.copyfileobj(src, dst)  # "x": a duplicate member never overwrites
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return {"files": len(infos), "bytes": written}
def store_put(store, src):
    """Copy a staged mod once into mods_store/<sha256>/; an existing entry must re-hash to its own name."""
    if ":" in os.path.splitdrive(str(src))[1]: raise ValueError(f"STORE_ADS_REFUSED: {src}")
    store, digest = Path(store), tree_digest(src)
    if not (dest := store / digest).is_dir():
        shutil.rmtree(tmp := store / f".incoming-{digest}", ignore_errors=True)
        shutil.copytree(src, tmp)
        os.replace(tmp, dest)
    if tree_digest(dest) != digest: raise ValueError(f"STORE_DIGEST_MISMATCH: {dest}")
    return digest
def save_lock_check(save_masters, new_plugins, *, allow_save_loss=False):
    """.ess lock: every master baked into the newest save must survive the plugin swap unless save loss is allowed."""
    if save_masters is None: return {"status": "SAVE_PLUGIN_LIST_UNVERIFIED", "missing": None, "load_order_master_digest": None}
    keep = {p.casefold() for p in new_plugins}
    missing = [p for p in save_masters if p.casefold() not in keep]
    return {"status": "QUARANTINED_SAVE_LOCK" if missing and not allow_save_loss else "PASS", "missing": missing, "load_order_master_digest": load_order_master_digest(save_masters)}
def plugin_facts(data):
    """(ESL flag, frozenset of record FormIDs) of a TES4 plugin; GRUP bodies are contiguous, so one linear walk."""
    try:
        if data[:4] != b"TES4": raise ValueError("PLUGIN_NOT_TES4")
        flags, pos, ids = struct.unpack_from("<I", data, 8)[0], 24 + struct.unpack_from("<I", data, 4)[0], set()
        while pos < len(data):
            size = struct.unpack_from("<I", data, pos + 4)[0]
            if data[pos:pos + 4] == b"GRUP": pos += 24
            else:
                ids.add(struct.unpack_from("<I", data, pos + 12)[0])
                pos += 24 + size
    except struct.error: raise ValueError("PLUGIN_TRUNCATED") from None
    if pos != len(data): raise ValueError("PLUGIN_TRUNCATED")
    return bool(flags & ESL_FLAG), frozenset(ids)
def plugin_invariance_gate(before, after, *, save_mode):
    """{plugin: bytes} before/after a wave. A changed ESL flag or FormID set, or a removed (merged) plugin, needs a clean save
    or a new game; FormID-changing compaction or merging on an active save is blocked."""
    if save_mode not in SAVE_MODES: return {"status": "SAVE_MODE_INVALID", "changed": None}
    old, new = ({k.casefold(): v for k, v in d.items()} for d in (before, after))
    try: changed = sorted(n for n in old if n not in new or plugin_facts(old[n]) != plugin_facts(new[n]))
    except ValueError as exc: return {"status": "PLUGIN_UNREADABLE", "changed": None, "reason": str(exc)}
    if changed and save_mode == "active_save": return {"status": "BLOCKED_ACTIVE_SAVE", "changed": changed}
    return {"status": "PASS", "changed": changed, "requires": save_mode if changed else None}
def snapshot_profile(profile_dir, overwrite_dir, snap_root, unit_id):
    """Pre-wave snapshot of modlist/plugins/loadorder and overwrite/, built aside then renamed into place."""
    final, tmp, manifest = Path(snap_root) / unit_id, Path(snap_root) / f".incoming-{unit_id}", {}
    if final.exists(): raise FileExistsError(f"SNAPSHOT_EXISTS: {final}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name in SNAPSHOT_FILES:
        if (src := Path(profile_dir) / name).is_file(): shutil.copy2(src, tmp / name)
        manifest[name] = hash_file(tmp / name) if src.is_file() else None
    if Path(overwrite_dir).is_dir(): shutil.copytree(overwrite_dir, tmp / "overwrite", symlinks=True)
    manifest["overwrite"] = tree_digest(tmp / "overwrite") if (tmp / "overwrite").is_dir() else None
    _journal(tmp / "manifest.json", {"schema": "modops.renewal-snapshot.v1", "files": manifest})
    os.replace(tmp, final)
    return str(final)
def restore_profile_snapshot(snapshot, profile_dir, overwrite_dir):
    """Verify every snapshot hash first, then put the files and overwrite/ back."""
    snap = Path(snapshot)
    files = (read_json_or(snap / "manifest.json") or {}).get("files")
    if not isinstance(files, dict) or any(files.get(n) and hash_file(snap / n) != files[n] for n in SNAPSHOT_FILES) or (files.get("overwrite") and tree_digest(snap / "overwrite") != files["overwrite"]):
        raise RuntimeError(f"SNAPSHOT_CORRUPT: {snap}")
    for name in SNAPSHOT_FILES:
        dest = Path(profile_dir) / name
        if files.get(name):
            shutil.copy2(snap / name, dest.with_name(name + ".restore"))
            os.replace(dest.with_name(name + ".restore"), dest)
        else: dest.unlink(missing_ok=True)
    shutil.rmtree(overwrite_dir, ignore_errors=True)
    if files.get("overwrite"): shutil.copytree(snap / "overwrite", overwrite_dir)
def _quarantine(state_dir, rec, reason):
    path = Path(state_dir) / QUARANTINE_FILE
    doc = read_json_or(path) if path.exists() else {"schema": QUARANTINE_SCHEMA, "units": []}
    if not isinstance(doc, dict) or doc.get("schema") != QUARANTINE_SCHEMA: raise RuntimeError(f"QUARANTINE_FILE_CORRUPT: {path}")
    doc["units"].append({k: rec.get(k) for k in ("unit_id", "tier", "wave_index", "stage", "attempt")} | {"reason": reason})
    _journal(path, doc)
    return {"status": "QUARANTINED", "reason": reason, "unit_id": rec.get("unit_id")}
def run_renewal_unit(unit, stages, state_dir, *, save_masters, new_plugins, snapshot, invariance, allow_save_loss=False):
    """R0..R8 in a sandbox; ModOps-Main changes only at R7 after R0..R6 pass. stages: "R0".."R8"/"rollback" callables.
    snapshot() takes the pre-wave profile snapshot (its token rides in the journal for rollback); invariance()
    returns plugin_invariance_gate's verdict and is asked again right before R7 promotes."""
    if errors := validate_unit(unit): return {"status": "SCHEMA_INVALID", "errors": errors}
    if (journal := Path(state_dir) / f"renewal-{unit['unit_id']}.journal.json").exists(): raise RuntimeError(f"RENEWAL_JOURNAL_PENDING: {journal}")
    rec = {"schema": JOURNAL_SCHEMA, "stage": "R0", "attempt": 0, "done": []} | {k: unit[k] for k in ("unit_id", "tier", "wave_index")}
    if (lock := save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss))["status"] != "PASS": return _quarantine(state_dir, rec, lock["status"])
    try: rec["snapshot"] = snapshot()
    except (OSError, ValueError) as exc: return _quarantine(state_dir, rec, f"SNAPSHOT_FAILED:{type(exc).__name__}")
    rec["lock"], i = lock["load_order_master_digest"], 0
    while i < len(STAGES):
        stage = rec["stage"] = STAGES[i]
        _journal(journal, rec)
        block = None
        if stage == "R7" and save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss)["load_order_master_digest"] != rec["lock"]: block = "SAVE_LOCK_DRIFT"
        elif stage == "R7" and (inv := invariance() or {}).get("status") != "PASS": block = f"PLUGIN_INVARIANCE_{inv.get('status')}"
        if not block and stages[stage]() is True:
            rec["done"].append(stage)
            i += 1
        elif not block and stage in RETRYABLE and rec["attempt"] < MAX_WAVE_RETRIES: rec["attempt"], rec["done"], i = rec["attempt"] + 1, rec["done"][:2], 2
        else:
            stages["rollback"](dict(rec))
            journal.unlink()
            return _quarantine(state_dir, rec, block or f"{stage}_FAILED")
    journal.unlink()
    return {"status": "PROMOTED", "unit_id": unit["unit_id"], "attempts": rec["attempt"] + 1}
def reconcile_renewal_journals(state_dir, rollback):
    """Startup: any journal left behind is an interrupted unit; roll it back deterministically and quarantine it."""
    out = []
    for journal in sorted(Path(state_dir).glob("renewal-*.journal.json")):
        if not isinstance(rec := read_json_or(journal), dict) or rec.get("schema") != JOURNAL_SCHEMA: raise RuntimeError(f"RENEWAL_JOURNAL_CORRUPT: {journal}")
        rollback(rec)
        out.append(_quarantine(state_dir, rec, f"INTERRUPTED_AT_{rec.get('stage')}"))
        journal.unlink()
    return out
def _num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)
def _eq(r, **want): return all(type(r.get(k)) is type(v) and r.get(k) == v for k, v in want.items())
def _le(r, **cap): return all(_num(r.get(k)) and r[k] <= v for k, v in cap.items())
def _ge(r, **floor): return all(_num(r.get(k)) and r[k] >= v for k, v in floor.items())
def _l3(r): return _eq(r, schema="modops.l3.v1", status="PASS", crash=False, cell_asserts=8, reloads=8) and _ge(r, grid_changes=6)  # = modops_l3.CYCLES, MIN_GRID_CHANGES
def _cap_ok(r, rd):
    prov = r["provisional"] if "provisional" in r else len(r["budget_measurement"]["provisional_plugins"])
    handles = r["reference_handles"] if "reference_handles" in r else rd("modops-refcount.json").get("spec_count")
    return _eq(r, schema="modops.capacity.v1", over_capacity=False) and prov == 0 and _le(r.get("counts", r), full=244, light=3800) and _le({"h": handles}, h=799_999)
def _plugins_ok(r, rd):
    if "deleted_records" in r: return _eq(r, unresolved_formids=0, deleted_records="GATE_OK") and r.get("status") in ("PASS", "WATCH")
    dr = rd("modops-deleted-records.json")
    return r.get("status") in ("PASS", "WATCH") and dr.get("status") in ("PASS", "WARN") and dr.get("unresolved_form_ids") == {}
RECEIPT_GATES = (  # gate(receipt, rd): rd(name) reads a sibling receipt ({} if absent); real receipts nest counts and keep facts in sibling files
    ("P-1", "modops-capacity.json", _cap_ok),
    ("P-1", "modops-plugincheck.json", _plugins_ok),
    ("P-2", "modops-verify.json", lambda r, rd: r.get("schema") in ("modops.verify.v1", "modops.verify.v2")
     and _eq(r, result="VERIFY_PASS", launch_attempts=1, game_closed=True, profile_restored=True)),
    ("P-2", "modops-done.json", lambda r, rd: _eq(r, schema="modops.done.v1", status="DONE")
     and (r["open_rows"] if "open_rows" in r else [x for x in r["rows"] if x["status"] != "DONE"]) == [] and rd("modops-finalscan.json").get("ok") is True),
    ("P-3", "modops-c1.json", lambda r, rd: _eq(r, schema="modops.c1.v1") and r.get("status", "PASS") == "PASS" and (r.get("fg_ab") is None or _eq(r, fg_rollback=True, selected_fg=False) or _le(r["fg_ab"], worst=1.25))
     and all(_ge(r["vistas"][v], median_fps=60.0, p1_low_fps=45.0) for v in ("whiterun", "riften", "windhelm"))),  # a C1 FG rollback passes on its FG-off winner
    ("P-3", "modops-readback.json", lambda r, rd: _eq(r, status="PASS") and r.get("differences", r.get("unexpected_overwrite")) == []),
    ("P-4", "modops-world.json", lambda r, rd: _l3(r) or (_eq(r, schema="modops.worldqa.v5", status="PASS", crashed=False)
     and _eq(r["save_check"], status="PASS") and ("l3" not in r or _l3(r["l3"])))),
    ("P-5", "modops-second-go.json", lambda r, rd: _eq(r, schema="modops.second-go.v1", status="PASS", outcome=0, rebuilt=[])))
def verify_tier_promotion_receipts(profile_dir, target_tier, *, verified_max, catalogue_sha256):
    """Rule-03: VERIFIED_MAX moves exactly +500, only with every P-1..P-5 receipt for this size and catalogue.
    A receipt without size uses modops-size.json; catalogue_sha256 is checked where a receipt records it."""
    failed = [] if type(target_tier) is int and type(verified_max) is int and target_tier == verified_max + TIER_STEP else ["TIER_STEP"]
    failed += [] if isinstance(catalogue_sha256, str) and _HEX64.fullmatch(catalogue_sha256) else ["CATALOGUE_SHA256"]
    def rd(name): return x if isinstance(x := read_json_or(Path(profile_dir) / name), dict) else {}
    for pid, name, ok in RECEIPT_GATES:
        r = read_json_or(Path(profile_dir) / name)
        try: good = (isinstance(r, dict) and (r["size"] if "size" in r else rd("modops-size.json").get("size")) == target_tier
                     and r.get("catalogue_sha256", catalogue_sha256) == catalogue_sha256 and ok(r, rd) is True)
        except (AttributeError, KeyError, TypeError): good = False
        failed += [] if good else [f"{pid}:{name}"]
    return {"status": "FAIL" if failed else "PASS", "failed": failed, "verified_max": verified_max if failed else target_tier}
RUNTIME, TIERS, PRE_WAVE_INVALIDATE = "1.7.104", ("ultra", "high", "medium", "low"), ("pandora_output", "oar_cache", "community_shaders_cache")
DECISIONS = ("UPGRADE_REPLACE", "KEEP_CURRENT", "BLOCKED_SAVE_LOCK", "BLOCKED_RUNTIME_INCOMPAT", "BLOCKED_UNVERIFIED_SOURCE", "RENEWAL_REQUIRES_NEW_GAME", "SUPERSESSION_ORPHANED_PATCHES")
PLUGIN_NAME, FLOOR_FPS, CEIL_MS, MAX_FG_DELTA_MS, FAST_SKIP = re.compile(rb"[\w .'()+&!-]{1,120}\.es[mpl]\b", re.I), 60.0, 25.0, 4.0, 0.65
# points: quality tier 0..3, CHT coverage 0..1, ESL, supersedes current, per defect, per full (non-ESL) plugin slot
W_QUALITY, W_CHT, W_ESL, W_SUPERSEDE, W_DEFECT, W_SLOT = 20, 20, 10, 25, -15, -3
UPSCALER, IO_THREADS = {"nvidia": "DLSS", "amd": "FSR", "intel": "XeSS"}, {"nvme": 16, "ssd": 8, "hdd": 2}
def gate(cand, runtime=RUNTIME):
    if cand.get("dll") and runtime not in cand.get("runtimes", ()): return "BLOCKED_RUNTIME_INCOMPAT"
    return None if cand.get("pin_verified") is True else "BLOCKED_UNVERIFIED_SOURCE"
def score(cand, current_id=None):
    quality, cht = min(3, max(0, int(cand.get("quality_tier", 0)))), min(1.0, max(0.0, float(cand.get("cht_coverage", 0.0))))
    return (W_QUALITY * quality + round(W_CHT * cht) + W_ESL * bool(cand.get("esl")) + W_SUPERSEDE * (current_id in cand.get("supersedes", ()))
            + W_DEFECT * int(cand.get("known_defects", 0)) + W_SLOT * int(cand.get("full_slots", 0)))
def score_slot_candidates(slot, runtime=RUNTIME):
    """Ranked rows {id, score, gate} for slot {current, candidates}; ties break on id."""
    rows = [{"id": c["id"], "score": score(c, slot.get("current")), "gate": gate(c, runtime), "save_safe": c.get("save_safe") is True} for c in slot["candidates"]]
    if len({r["id"] for r in rows}) != len(rows): raise ValueError("duplicate candidate id in slot")
    return sorted(rows, key=lambda r: (-r["score"], r["id"]))
def soft_dependencies(files):
    """{plugin casefold: [paths]} for GetFormFromFile .pex and SKSE/Plugins soft references."""
    from modops_vfs_engine import pex_strings
    refs = {}
    for path, data in sorted(files.items()):
        if (key := str(path).replace("\\", "/").casefold()).endswith(".pex"):
            strings = pex_strings(data)
            names = [x for x in strings if PLUGIN_NAME.fullmatch(x.encode("cp1252", "replace"))] if any(x.casefold() == "getformfromfile" for x in strings) else []
        elif key.startswith("skse/plugins/"): names = [m.decode("cp1252") for m in PLUGIN_NAME.findall(data)]
        else: continue
        for name in {n.strip().casefold() for n in names}: refs.setdefault(name, []).append(str(path))
    return refs
def _swap_blocker(slot, cur, best, cands, soft_refs):
    """Orphaned soft patches first, then the new-game rule, then the asset save lock."""
    old, new = {p.casefold() for p in cands.get(cur and cur["id"], {}).get("plugins", ())}, {p.casefold() for p in cands[best["id"]].get("plugins", ())}
    if any((soft_refs or {}).get(p) for p in old - new): return "SUPERSESSION_ORPHANED_PATCHES"
    if (locked := slot.get("save_locked", True) and cur is not None) and (old or new): return "RENEWAL_REQUIRES_NEW_GAME"
    return "BLOCKED_SAVE_LOCK" if locked and not best["save_safe"] else None
def plan_slot_renewals(slots, runtime=RUNTIME, soft_refs=None):
    """slot -> {decision, id, score, current}; soft_refs from soft_dependencies() over every other mod. A slot is save-locked unless it says not."""
    plan = {}
    for name in sorted(slots):
        slot, ranked = slots[name], score_slot_candidates(slots[name], runtime)
        cur = next((r for r in ranked if r["id"] == slot.get("current")), None)
        bar, top = cur["score"] if cur and cur["gate"] is None else -math.inf, next((r for r in ranked if r is not cur), None)
        if (best := next((r for r in ranked if r is not cur and r["gate"] is None), None)) and best["score"] > bar:
            decision, pick = _swap_blocker(slot, cur, best, {c["id"]: c for c in slot["candidates"]}, soft_refs) or "UPGRADE_REPLACE", best
        elif top and top["gate"] and top["score"] > bar: decision, pick = top["gate"], top
        elif cur and cur["gate"]: decision, pick = cur["gate"], cur
        else: decision, pick = "KEEP_CURRENT", cur
        plan[name] = {"decision": decision, "id": pick and pick["id"], "score": pick and pick["score"], "current": slot.get("current")}
        if decision == "UPGRADE_REPLACE": plan[name]["invalidate_before_wave"] = list(PRE_WAVE_INVALIDATE)
    return plan
def maximize_host_plan(host):
    from modops_hardware import TUNE_FG_MIN_HZ, UW_4K_PIXELS, UW_4K_VRAM_GIB, vrr_frame_cap
    need = ("vendor", "vram_gib", "ram_gib", "cpu_cores", "phys_w", "phys_h", "refresh_hz")
    if (missing := [k for k in need if k not in host]): raise ValueError(f"host telemetry missing {missing}")
    if any(not _num(host[k]) or host[k] <= 0 for k in need[1:]): raise ValueError("host telemetry numbers must be positive")
    if (storage := host.get("storage_kind", "ssd")) not in IO_THREADS: raise ValueError("storage_kind must be nvme, ssd or hdd")
    vram, cores, ratio, vendor = host["vram_gib"], int(host["cpu_cores"]), host["phys_w"] / host["phys_h"], str(host["vendor"]).casefold()
    start = max(0 if vram >= 16 else 1 if vram >= 10 else 2 if vram >= 6 else 3, 2 if host["ram_gib"] < 16 else 0)
    texture = "4K" if vram >= UW_4K_VRAM_GIB and host["phys_w"] * host["phys_h"] >= UW_4K_PIXELS else "2K" if vram >= 8 else "1K"
    vfov, fg = 2 * math.atan(math.tan(math.radians(85 / 2)) / (16 / 9)), host["refresh_hz"] >= TUNE_FG_MIN_HZ and vendor in UPSCALER
    return {"preset_ladder": list(TIERS[start:]), "texture_tier": texture, "vramr_pass": vram < 8, "aspect_patch": "32:9" if ratio >= 3.2 else "21:9" if ratio >= 2.3 else None,
            "fov_hor": round(math.degrees(2 * math.atan(math.tan(vfov / 2) * ratio)), 1), "compiler_threads": max(1, cores - 2), "io_threads": max(1, min(cores, IO_THREADS[storage])),
            "bsa_pack": storage == "hdd" or texture == "4K", "upscaler": UPSCALER.get(vendor, "FSR"), "frame_gen": fg, "fps_cap": vrr_frame_cap(int(host["refresh_hz"]), fg) if host.get("vrr") else None,
            "hdr": bool(host.get("hdr")), "fps_floor": float(host.get("fps_floor", 60.0))}
def frame_cap_guard(caps, fg, floor_fps=FLOOR_FPS):
    """One limiter only. With FG a DisplayTweaks base cap must stay within tune()'s VRR half-refresh cap (caps["refresh_hz"]; unknown fails)."""
    from modops_hardware import vrr_frame_cap
    caps, hz = caps or {}, (caps or {}).get("refresh_hz")
    active = [k for k in ("driver_cap", "display_tweaks_cap") if caps.get(k)]
    over = fg and caps.get("display_tweaks_cap") and not (_num(hz) and hz > 1 and caps["display_tweaks_cap"] <= vrr_frame_cap(int(hz), True))
    return ["FRAME_CAP_STACKED"] * (len(active) > 1) + ["FRAME_CAP_ABOVE_FG_HALF_REFRESH"] * bool(over) + ["FRAME_CAP_BELOW_FLOOR"] * any(caps[k] < floor_fps for k in active)
def _trial_gate(trial, fg, floor_fps, ceil_ms):
    """Reasons one launch fails: base rate, p99 frame time, FG latency delta, cap stacking."""
    if trial is None: return ["NOT_LAUNCHED"]
    base, p99, delta = vals = [trial.get("base_fps_avg"), trial.get("p99_ms"), trial.get("delta_internal_ms", 0.0)]
    if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in vals): return ["TELEMETRY_INVALID"]
    return ["BASE_BELOW_FLOOR"] * (base < floor_fps) + ["P99_ABOVE_CEIL"] * (p99 > ceil_ms) + ["FG_DELTA_ABOVE_LIMIT"] * bool(fg and delta > MAX_FG_DELTA_MS) + frame_cap_guard(trial.get("caps"), fg, floor_fps)
def evaluate_c1_quality_first(trials, floor_fps=FLOOR_FPS, ceil_ms=CEIL_MS):
    """First passing launch in [ultra..low] x [fg_on, fg_off]. fg_off is skipped when the FG base rate is below 0.65 x floor;
    between that and the floor it is the lossless FG_FALLBACK_SAME_PRESET. Ultra with FG on at launch 1 is QUALITY_MAX."""
    walk = []
    for tier in TIERS:
        on, off = (next((t for t in trials if t.get("tier") == tier and bool(t.get("fg")) is fg), None) for fg in (True, False))
        why = _trial_gate(on, True, floor_fps, ceil_ms)
        walk.append((tier, "fg_on", ",".join(why) or "PASS"))
        if not why: return {"verdict": "PASS", "tier": tier, "fg": True, "walk": walk, "reason": "QUALITY_MAX" if tier == TIERS[0] else "FG_ON"}
        if (base := on.get("base_fps_avg") if on and why != ["TELEMETRY_INVALID"] else None) is not None and base < FAST_SKIP * floor_fps:
            walk.append((tier, "fg_off", "FAST_SKIP"))
            continue
        why = _trial_gate(off, False, floor_fps, ceil_ms)
        walk.append((tier, "fg_off", ",".join(why) or "PASS"))
        if not why: return {"verdict": "PASS", "tier": tier, "fg": False, "walk": walk, "reason": "FG_FALLBACK_SAME_PRESET" if base is not None and base < floor_fps else "FG_OFF"}
    return {"verdict": "FAIL", "tier": None, "fg": None, "reason": "NO_TIER_HOLDS", "walk": walk}
