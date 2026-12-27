"""Modlist sizes: 1,000 baseline, 500-mod increments, at most 5,000: near there the plugin slots of the engine and the disk of most PCs end."""
import datetime as dt, hashlib, html, io, json, math, os, re, shutil, stat, struct, subprocess, tempfile, time, zipfile
from urllib.parse import urlsplit
from collections import Counter
from functools import lru_cache
from pathlib import Path
from modops_shared import atomic_replace_bytes, enable_plugin_lines, hash_file, read_json, read_json_or, write_json
SMOKE = 0
VERIFIED_MAX, SIZE_MAX = 1500, 5000
SMOKE_FILE = Path(__file__).resolve().parents[1] / "config" / "smoke-tier.json"
TIER_STATES = ("VERIFIED", "UNVERIFIED")
def _cf(names): return {n.casefold() for n in names}
def _linked(p): return p.is_symlink() or p.is_junction()
def _enabled_rows(catalogue): return [r for r in catalogue.get("entries", []) if isinstance(r, dict) and r.get("enabled", True)]
@lru_cache(maxsize=4)
def _smoke_file(path, mtime_ns, size):
    names = read_json(path)["entries"]
    if not isinstance(names, list) or not names or any(not isinstance(n, str) or not n for n in names) or len(_cf(names)) != len(names): raise ValueError("invalid names")
    return frozenset(_cf(names))
def smoke_names(catalogue=None):
    try:
        info = SMOKE_FILE.stat()
        names = _smoke_file(SMOKE_FILE, info.st_mtime_ns, info.st_size)
        if catalogue is not None and not names <= {r.get("name", "").casefold() for r in catalogue["entries"] if isinstance(r, dict) and r.get("enabled", True)}: raise ValueError("missing or disabled smoke entry")
        return names
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc: _error(f"invalid smoke tier: {exc}")
def selected_entry(entry, catalogue, size):
    return str(entry.get("name", "")).casefold() in smoke_names() if size == SMOKE else tier_of(entry, size_policy(catalogue)) <= size
def size_label(size): return "UNVERIFIED" if type(size) is int and size > effective_verified_max() else "AUDITED"
def parse_size(value):
    if str(value).casefold() == "smoke": return SMOKE
    try: parsed = int(value)
    except (ValueError, TypeError): parsed = SMOKE
    if parsed == SMOKE: raise ValueError("size must be smoke or an integer")
    return parsed
def _error(message):
    from modops import ModopsError
    raise ModopsError(message)
def size_policy(catalogue):
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    if not isinstance(scale, dict): _error("catalogue scale must be an object")
    policy = {k: scale.get(k, d) for k, d in (("size_unit", 500), ("size_base", 1000), ("size_max", SIZE_MAX), ("size", 1000))}
    for f, v in policy.items():
        if type(v) is not int: _error(f"scale.{f} must be an integer")
    unit, base, maximum, size = policy.values()
    if unit != 500 or base != 1000 or maximum < base or (maximum - base) % unit: _error("scale size policy requires base 1000, unit 500 and a maximum on that ladder")
    policy.update(size_max=(maximum := min(maximum, SIZE_MAX)), size=(size := min(size, maximum)))  # lists of older versions went up to 10,000
    if not base <= size <= maximum or (size - base) % unit: _error(f"scale.size must be a multiple of {unit} between {base} and {maximum}")
    return policy
def validate_tier(tier, policy, *, label="tier"):
    if type(tier) is not int or not (policy["size_base"] <= tier <= policy["size_max"]) or (tier - policy["size_base"]) % policy["size_unit"]: _error(f"{label} must be one of {policy['size_base']}, {policy['size_base'] + policy['size_unit']}, ... {policy['size_max']}")
    return tier
def profile_size(ctx, policy=None):
    directory = getattr(ctx, "profile_dir", None)
    if directory is None or not (path := Path(directory) / "modops-size.json").is_file(): return None
    try: data = read_json(path)
    except (OSError, ValueError) as exc: _error(f"invalid profile size state {path}: {type(exc).__name__}")
    if not isinstance(data, dict) or data.get("schema") != "modops.size.v1": _error(f"invalid profile size state {path}: schema")
    return SMOKE if data.get("size") == "smoke" else validate_tier(data.get("size"), policy or size_policy({}), label="saved profile size")
def _override(value, policy): return SMOKE if type(value) is int and value == SMOKE else validate_tier(value, policy, label="--size")
def selected_size(ctx_or_args, catalogue):
    policy = size_policy(catalogue)
    saved, override, cmd = profile_size(ctx_or_args, policy), getattr(ctx_or_args, "size", None), getattr(ctx_or_args, "command", None)
    base = policy["size"] if saved is None else saved
    if override is None: return base
    chosen = _override(override, policy)
    if cmd in ("update", "compat", "conflicts", "capacity", "generate", "skse-scan", "grass", "tune") and chosen != base: _error(f"{cmd} cannot change modlist size from {base} to {chosen}; use go --size {chosen}")
    return chosen
def commit_go_size(ctx, catalogue, *, clock=None):
    size, path = selected_size(ctx, catalogue), Path(ctx.profile_dir) / "modops-size.json"
    write_json(path, {"schema": "modops.size.v1", "size": "smoke" if size == SMOKE else size, "changed_at": (clock or (lambda: dt.datetime.now(dt.timezone.utc)))().isoformat()})
    return path
def describe_go_resize(ctx, catalogue, selected_rows, *, allow_save_loss=False):
    from modops import read_catalogue
    import modops_saves
    from modops_saverefs import newest_save_plugin_sets
    policy, saved, after = size_policy(catalogue), profile_size(ctx, size_policy(catalogue)), selected_size(ctx, catalogue)
    has_profile = getattr(ctx, "profile_dir", None) is not None and (Path(ctx.profile_dir) / "modlist.txt").is_file()
    before = saved if saved is not None else (policy["size"] if has_profile else after)
    if before == after: return {"previous": before, "new": after, "enabled": [], "disabled": []}
    orig, memo = getattr(ctx, "size", None), {k: getattr(ctx, k, None) for k in ("_size_selected", "_size_higher_count")}
    try:
        ctx.size = before
        old_rows = read_catalogue(ctx)
    finally:
        ctx.size = orig
        for k, v in memo.items():
            if v is not None: setattr(ctx, k, v)
    older, current = {r["name"].casefold(): r for r in old_rows}, {r["name"].casefold(): r for r in selected_rows}
    enabled, disabled = [r["name"] for k, r in current.items() if k not in older], [r["name"] for k, r in older.items() if k not in current]
    print(f"[size] explicit resize: {before} -> {after}" + (f" (UNVERIFIED: above the audited {effective_verified_max()} tier)" if size_label(after) == "UNVERIFIED" else ""))
    for n in sorted(enabled, key=str.casefold): print("[size] enable " + n)
    for n in sorted(disabled, key=str.casefold): print("[size] disable " + n)
    if disabled and not allow_save_loss and modops_saves.playthrough(ctx) and (lock := resize_save_lock(old_rows, selected_rows, *newest_save_plugin_sets(ctx))): _error(f"size {after} would disable save plugins: {lock.partition(': ')[2] or 'unverified save headers'}; use go --size {after} --allow-save-loss to proceed")
    return {"previous": before, "new": after, "enabled": enabled, "disabled": disabled}
def resize_save_lock(old_rows, new_rows, save_plugins, uncertain=(), *, allow_save_loss=False, has_saves=True):
    current = _cf(r["name"] for r in new_rows)
    gone = [r for r in old_rows if r["name"].casefold() not in current]
    if not gone or allow_save_loss or not has_saves: return None
    lost = _cf(p for r in gone for p in r.get("plugins", []))
    if (affected := sorted(lost & _cf(save_plugins))): return "QUARANTINED_SAVE_LOCK: " + ", ".join(affected)
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if uncertain else None
def load_order_master_digest(masters):
    return hashlib.sha256("\n".join(m.casefold() for m in masters).encode("utf-8")).hexdigest()
def tier_of(row, policy): return validate_tier(row.get("tier", policy["size_base"]), policy, label=f"{row.get('name', 'entry')}.tier")
def counts(catalogue):
    policy = size_policy(catalogue)
    return {str(tier): n for tier, n in sorted(Counter(tier_of(r, policy) for r in _enabled_rows(catalogue)).items())}
def sizes_json(catalogue, override=None):
    policy = size_policy(catalogue)
    size = policy["size"] if override is None else _override(override, policy) or "smoke"
    tiers = counts(catalogue)
    status = {"status": st} if (st := tier_status(catalogue)) else {}
    return {"size": size, "unit": policy["size_unit"], "max": policy["size_max"], "tiers": tiers, "verified_max": effective_verified_max(), "unverified": [int(t) for t in tiers if size_label(int(t)) == "UNVERIFIED"], **status}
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
    rows, base = batch.get("entries", ()), policy["size_base"]
    refs = lambda row: [str(ref).casefold() for k in ("requires", "patch_for") for ref in row.get(k, ())]
    names = {r["name"].casefold(): i for i, r in enumerate(rows) if isinstance(r, dict) and isinstance(r.get("name"), str)}
    existing_by_name = {r["name"].casefold(): r for r in existing if isinstance(r, dict) and isinstance(r.get("name"), str)}
    pinned = {ref for e in existing if isinstance(e, dict) and tier_of(e, policy) == base for ref in refs(e)}
    pinned |= _cf(str(i.get("name", "")) if isinstance(i, dict) else str(i) for i in baseline)
    order, states = [], {}
    def visit(i):
        if states.get(i) == 2: return
        if states.get(i) == 1: _error("cyclic batch dependencies prevent safe tier assignment")
        states[i] = 1
        for ref in refs(rows[i]) if isinstance(rows[i], dict) else ():
            if (ch := names.get(ref)) is not None and ch != i: visit(ch)
        states[i] = 2
        order.append(i)
    for idx in range(len(rows)): visit(idx)
    virtual, assigned, explicit_high = [], {}, base
    for i in order:
        row = rows[i]
        if not isinstance(row, dict) or not isinstance(row.get("name"), str): continue
        name, direct, natural = row["name"], row.get("tier", batch.get("tier")), assign_tier(existing, virtual, row, batch, policy)
        needed = [assigned[names[k]] if names.get(k) in assigned else tier_of(existing_by_name[k], policy) for k in refs(row) if names.get(k) in assigned or k in existing_by_name]
        adjusted = validate_tier(max([natural] + needed), policy, label=name + ".tier")
        if adjusted > natural and reporter: reporter(f"[grow] raised tier for {name}: {natural} -> {adjusted} (requires/patch target must exist at the same size)")
        if direct is not None and adjusted > explicit_high: explicit_high = adjusted
        elif direct is None and natural >= explicit_high and explicit_high > base and reporter: reporter(f"[grow] auto tier for {name} follows prior explicit higher tier {explicit_high}")
        if name.casefold() in pinned and adjusted != base: _error(f"baseline/size-1000 dependency {name} cannot be at tier {adjusted}")
        assigned[i] = adjusted
        virtual.append({"name": name, "tier": adjusted, "enabled": True})
    return assigned
def future_size_entries(ctx, catalogue):
    import fnmatch
    import modops
    size_policy(catalogue)
    chosen, kd, rt, out = selected_size(ctx, catalogue), (getattr(ctx, "rules", {}) or {}).get("keep_disabled", []), modops.runtime_tuple(modops.RUNTIME), []
    for row in _enabled_rows(catalogue):
        if selected_entry(row, catalogue, chosen): continue
        name = row.get("name")
        if not isinstance(name, str) or (row.get("supported_runtimes") is not None and modops.RUNTIME not in row["supported_runtimes"]): continue
        if (row.get("min_runtime") and rt < modops.runtime_tuple(row["min_runtime"])) or (row.get("max_runtime") and rt > modops.runtime_tuple(row["max_runtime"])): continue
        if any(isinstance(x, dict) and "mod_glob" in x and fnmatch.fnmatch(name.casefold(), x["mod_glob"].casefold()) for x in kd): continue
        out.append(row)
    return out
def cumulative_rows(catalogue, size):
    size_policy(catalogue)
    return [r for r in _enabled_rows(catalogue) if selected_entry(r, catalogue, size)]
def _tier_memo(saved=None):
    import modops, modops_stability as st
    if saved is not None:
        for mod, name, fn in saved: setattr(mod, name, fn)
        return None
    saved = [(st, n, getattr(st, n)) for n in ("_read_header", "scan_formids", "_mod_plugin_files", "load_plugin_light_table", "plugin_paths")] + [(modops, "requires_install", modops.requires_install)]
    pk = lambda p=None, **kw: str(p if p is not None else next(iter(kw.values()), None))
    keys = (pk, pk, pk, pk, lambda m, g, mods: (str(m), str(g), tuple(mods)), lambda c, r, **_: (id(c), str(r.get("name"))))
    for (mod, name, fn), key in zip(saved, keys):
        def once(*a, _fn=fn, _key=key, _memo={}, **kw):
            if (k := (_key(*a, **kw), tuple(sorted((x, str(y)) for x, y in kw.items())))) not in _memo: _memo[k] = _fn(*a, **kw)
            return dict(_memo[k]) if isinstance(_memo[k], dict) else _memo[k]  # plugin_paths callers mutate the dict they get
        setattr(mod, name, once)
    return saved
def tier_budget_table(catalogue, *, ctx=None, reporter=None, max_size=None, prepare=None):
    from modops import plugin_budget, plugin_budget_policy
    size_policy(catalogue)
    bp = plugin_budget_policy(catalogue)
    full_lim, light_lim = bp["hard_full"] - bp["reserve_full"], bp["light"]
    tiers = [SMOKE] if max_size == SMOKE else sorted({int(t) for t in counts(catalogue) if max_size is None or int(t) <= max_size} | ({max_size} if max_size not in (None, SMOKE) else set()))
    result, saved = [], _tier_memo()
    try: budgets = [(sz, rows := prepare(cumulative_rows(catalogue, sz)) if prepare is not None else cumulative_rows(catalogue, sz), plugin_budget(rows, ctx)) for sz in tiers]
    finally: _tier_memo(saved)
    for sz, rows, b in budgets:
        row = {"size": sz, "entries": len(rows), "full": b["full"], "light": b["light"], "full_limit": full_lim, "light_limit": light_lim, "provisional": len(b.get("provisional_plugins", [])),
               "plugins_unscanned": sum(bool(r.get("plugins_unscanned")) for r in rows)}
        row["over"] = row["full"] > full_lim or row["light"] > light_lim
        result.append(row)
        if reporter is not None: reporter(f"[size] {sz}: {row['entries']} entries; full {row['full']}/{full_lim}, light {row['light']}/{light_lim}" + (" OVER_CAPACITY" if row["over"] else "") + (" UNVERIFIED" if size_label(sz) == "UNVERIFIED" else ""))
    return result
TIER_EXPANSION_FILE = Path(__file__).resolve().parents[1] / "config" / "tier-expansion.json"
def tier_expansion_readiness(catalogue, target_tier, *, policy_path=None, evidence=None, ctx=None, budget_row=None):
    policy = size_policy(catalogue)
    validate_tier(target_tier, policy, label="target_tier")
    path = Path(policy_path or TIER_EXPANSION_FILE)
    try:
        if not isinstance(cfg := read_json(path), dict): raise ValueError("policy must be an object")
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
    delta, names = [r for r in rows if tier_of(r, policy) == target_tier], _cf(str(r.get("name", "")) for r in rows)
    missing = sorted({f"{r.get('name')} -> {t}" for r in rows for k in ("requires", "patch_for") for t in (r.get(k) or ()) if str(t).casefold() not in names}, key=str.casefold)
    esl = round(100.0 * sum(1 for r in delta if not (ps := r.get("plugins") or ()) or r.get("light") is True or (r.get("light") is not False and all(str(p).casefold().endswith(".esl") for p in ps))) / len(delta), 2) if delta else None
    budget, st_map, refs = budget_row if budget_row is not None else tier_budget_table(catalogue, ctx=ctx, max_size=target_tier)[-1], tier_status(catalogue), ev.get("ref_handles")
    checks = (("plugin_budget", budget["over"] or budget["full"] > full_cap or budget["light"] > light_cap), ("missing_dependencies", bool(missing)),
              ("esl_bias", esl is not None and esl < esl_min), ("ref_handles", refs is not None and (type(refs) is not int or refs < 0 or refs >= ref_cap)),
              ("staging", target_tier > VERIFIED_MAX and (step != policy["size_unit"] or target_tier not in raw_st or any(t not in verified and st_map.get(str(t)) != "VERIFIED" for t in range(VERIFIED_MAX, target_tier, step)))))
    blockers, open_gates = [n for n, bad in checks if bad], [g for g in gates if ev.get(g) != "PASS"]
    return {"schema": "modops.tier-readiness.v1", "target_tier": target_tier, "status": "BLOCKED" if blockers else "UNVERIFIED" if open_gates else "READY",
            "esl_bias_pct": esl, "missing_dependencies": missing, "open_gates": open_gates, "blockers": blockers, "budget": budget, "caps": {"full": full_cap, "light": light_cap}}
# Renewal: waves R0..R8, promotion receipts, scoring.
RENEWAL_SCHEMA, JOURNAL_SCHEMA, QUARANTINE_SCHEMA, QUARANTINE_FILE = "modops.renewal-unit.v1", "modops.renewal-journal.v1", "modops.renewal-quarantine.v1", "modops-renewal-quarantine.json"
STAGES, RETRYABLE, MAX_WAVES_PER_TIER, MAX_WAVE_RETRIES, TIER_STEP = tuple(f"R{i}" for i in range(9)), frozenset(("R2", "R3", "R4", "R5", "R6")), 6, 1, 500
UNIT_KEYS = ("schema", "unit_id", "tier", "wave_index", "replaces_mods", "adds_entries", "save_safe", "rollback_snapshot_required")
_UNIT_ID, _HEX64 = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"), re.compile(r"[0-9a-f]{64}")
MAX_ARCHIVE_BYTES, MAX_ARCHIVE_FILES, ESL_FLAG = 8 << 30, 200_000, 0x0200
SNAPSHOT_FILES, SAVE_MODES = ("modlist.txt", "plugins.txt", "loadorder.txt"), ("active_save", "clean_save", "new_game")
def _journal(path, obj): atomic_replace_bytes(path, json.dumps(obj, sort_keys=True, indent=1).encode("utf-8"), make_parents=True, durable=True)
def validate_unit(u):
    if not isinstance(u, dict): return ["SCHEMA_INVALID:unit"]
    names = lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    ok = {"schema": u.get("schema") == RENEWAL_SCHEMA, "unit_id": isinstance(u.get("unit_id"), str) and bool(_UNIT_ID.fullmatch(u["unit_id"])),
          "tier": type(u.get("tier")) is int and u["tier"] >= 1000 and u["tier"] % TIER_STEP == 0, "wave_index": type(u.get("wave_index")) is int and 1 <= u["wave_index"] <= MAX_WAVES_PER_TIER,
          "replaces_mods": names(u.get("replaces_mods")), "adds_entries": isinstance(u.get("adds_entries"), list), "save_safe": type(u.get("save_safe")) is bool,
          "rollback_snapshot_required": u.get("rollback_snapshot_required") is True}
    return [f"SCHEMA_INVALID:{k}" for k in UNIT_KEYS if not ok[k]] + [f"SCHEMA_UNKNOWN_KEY:{k}" for k in sorted(set(u) - set(UNIT_KEYS))]
def validate_waves(units):
    errors, good = [f"{u.get('unit_id', '?') if isinstance(u, dict) else '?'}:{e}" for u in units for e in validate_unit(u)], [u for u in units if not validate_unit(u)]
    ids, waves = Counter(u["unit_id"] for u in good), Counter((u["tier"], u["wave_index"]) for u in good)
    return errors + [f"DUPLICATE_UNIT:{k}" for k, n in ids.items() if n > 1] + [f"DUPLICATE_WAVE:{t}:{w}" for (t, w), n in waves.items() if n > 1]
def tree_digest(root):
    root, h = Path(root), hashlib.sha256()
    for p in sorted(root.rglob("*"), key=lambda q: q.relative_to(root).as_posix()):
        if _linked(p): raise ValueError(f"STORE_LINK_REFUSED: {p}")
        if p.is_file() and p.stat().st_nlink > 1: raise ValueError(f"STORE_HARDLINK_REFUSED: {p}")
        if p.is_file(): h.update(p.relative_to(root).as_posix().encode("utf-8") + b"\0" + bytes.fromhex(hash_file(p)))
    return h.hexdigest()
def safe_extract(archive, dest, *, max_bytes=MAX_ARCHIVE_BYTES, max_files=MAX_ARCHIVE_FILES):
    (dest := Path(dest)).mkdir(parents=True)
    root = dest.resolve()
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if len(infos) > max_files or (written := sum(i.file_size for i in infos)) > max_bytes: raise ValueError("ARCHIVE_CAP_EXCEEDED")
            for info in infos:
                parts = [x for x in info.filename.replace("\\", "/").split("/") if x not in ("", ".")]
                out = root.joinpath(*parts).resolve()
                if info.filename[:1] in "/\\" or any(":" in x for x in parts) or not parts or stat.S_ISLNK(info.external_attr >> 16) or not out.is_relative_to(root): raise ValueError(f"ARCHIVE_MEMBER_REFUSED: {info.filename!r}")
                if info.is_dir(): out.mkdir(parents=True, exist_ok=True)
                else:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as src, open(out, "xb") as dst: shutil.copyfileobj(src, dst)  # "x": a duplicate member never overwrites
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return {"files": len(infos), "bytes": written}
def save_lock_check(save_masters, new_plugins, *, allow_save_loss=False):
    if save_masters is None: return {"status": "SAVE_PLUGIN_LIST_UNVERIFIED", "missing": None, "load_order_master_digest": None}
    keep = _cf(new_plugins)
    missing = [p for p in save_masters if p.casefold() not in keep]
    return {"status": "QUARANTINED_SAVE_LOCK" if missing and not allow_save_loss else "PASS", "missing": missing, "load_order_master_digest": load_order_master_digest(save_masters)}
def plugin_facts(data):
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
def own_records(data):
    """(light, ids of the records this plugin adds): what a save can hold of it; a changed or dropped override loses nothing."""
    from modops_vfs_engine import read_tes4
    light, ids = plugin_facts(data)
    masters = len(read_tes4(io.BytesIO(data), len(data))["masters"])
    return light, frozenset(i & 0xFFFFFF for i in ids if i >> 24 >= masters)
def plugin_invariance_gate(before, after, *, save_mode):
    if save_mode not in SAVE_MODES: return {"status": "SAVE_MODE_INVALID", "changed": None}
    old, new = ({k.casefold(): v for k, v in d.items()} for d in (before, after))
    kept = lambda was, now: was[0] == now[0] and was[1] <= now[1]
    try: changed = sorted(n for n in old if n not in new or old[n] != new[n] and not kept(own_records(old[n]), own_records(new[n])))
    except ValueError as exc: return {"status": "PLUGIN_UNREADABLE", "changed": None, "reason": str(exc)}
    if changed and save_mode == "active_save": return {"status": "BLOCKED_ACTIVE_SAVE", "changed": changed}
    return {"status": "PASS", "changed": changed, "requires": save_mode if changed else None}
def snapshot_profile(profile_dir, overwrite_dir, snap_root, unit_id):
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
    snap = Path(snapshot)
    files = doc.get("files") if isinstance(doc := read_json_or(snap / "manifest.json"), dict) else None
    real = {n: hash_file(snap / n) if (snap / n).is_file() else None for n in SNAPSHOT_FILES}
    real["overwrite"] = tree_digest(snap / "overwrite") if (snap / "overwrite").is_dir() else None
    if files != real: raise RuntimeError(f"SNAPSHOT_CORRUPT: {snap}")  # a missing key must never read as "delete it"
    stage = overwrite_dir and Path(overwrite_dir).with_name(Path(overwrite_dir).name + ".restore")  # None: newer files in overwrite stay
    if stage: _rmtree(stage)
    if stage and real["overwrite"]: shutil.copytree(snap / "overwrite", stage)  # staged first
    for name in SNAPSHOT_FILES:
        dest, tmp = Path(profile_dir) / name, Path(profile_dir) / (name + ".restore")
        for p in (q for q in (dest, tmp) if q.exists()): p.chmod(0o666)  # Windows never replaces a read-only file
        if real[name]:
            shutil.copy2(snap / name, tmp)
            os.replace(tmp, dest)
        else: dest.unlink(missing_ok=True)
    if stage: _rmtree(overwrite_dir)
    if stage and real["overwrite"]: os.replace(stage, overwrite_dir)
def _quarantine(state_dir, rec, reason):
    path = Path(state_dir) / QUARANTINE_FILE
    doc = read_json_or(path) if path.exists() else {"schema": QUARANTINE_SCHEMA, "units": []}
    if not isinstance(doc, dict) or doc.get("schema") != QUARANTINE_SCHEMA: raise RuntimeError(f"QUARANTINE_FILE_CORRUPT: {path}")
    doc["units"].append({k: rec.get(k) for k in ("unit_id", "tier", "wave_index", "stage", "attempt")} | {"reason": reason})
    _journal(path, doc)
    return {"status": "QUARANTINED", "reason": reason, "unit_id": rec.get("unit_id")}
def run_renewal_unit(unit, stages, state_dir, *, save_masters, new_plugins, snapshot, invariance, allow_save_loss=False):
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
        try: ok, err = not block and stages[stage]() is True, ""
        except Exception as exc: ok, err = False, f":{type(exc).__name__}: {exc}"  # any stage error rolls the unit back
        if ok:
            rec["done"].append(stage)
            i += 1
        elif not block and stage in RETRYABLE and rec["attempt"] < MAX_WAVE_RETRIES: rec["attempt"], rec["done"], i = rec["attempt"] + 1, rec["done"][:2], 2
        else:
            stages["rollback"](dict(rec))
            journal.unlink()
            return _quarantine(state_dir, rec, block or f"{stage}_FAILED{err}")
    journal.unlink()
    return {"status": "PROMOTED", "unit_id": unit["unit_id"], "attempts": rec["attempt"] + 1}
def reconcile_renewal_journals(state_dir, rollback):
    out = []
    for journal in sorted(Path(state_dir).glob("renewal-*.journal.json")):
        if not isinstance(rec := read_json_or(journal), dict) or rec.get("schema") != JOURNAL_SCHEMA: raise RuntimeError(f"RENEWAL_JOURNAL_CORRUPT: {journal}")
        if "R7" in rec.get("done", ()):  # promoted: only its working files were left
            for p in (*Path(state_dir).glob(f"renew-{rec['unit_id']}-*"), *(Path(state_dir) / f".{k}-{rec['unit_id']}.json" for k in ("catalog", "rollback"))): _rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
            out.append({"status": "PROMOTED", "unit_id": rec["unit_id"]})
        else:
            rollback(rec)
            out.append(_quarantine(state_dir, rec, f"INTERRUPTED_AT_{rec.get('stage')}"))
        journal.unlink()
    return out
def _num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)
def _eq(r, **want): return all(type(r.get(k)) is type(v) and r.get(k) == v for k, v in want.items())
def _le(r, **cap): return all(_num(r.get(k)) and r[k] <= v for k, v in cap.items())
def _ge(r, **floor): return all(_num(r.get(k)) and r[k] >= v for k, v in floor.items())
def _world_ok(r): return _eq(r, schema="modops.worldqa.v5", status="PASS", crashed=False) and _eq(r.get("save_check") or {}, status="PASS")
def _c1_ok(r):  # a C1 FG rollback passes on its FG-off winner
    fg_ok = r.get("fg_ab") is None or _eq(r, fg_rollback=True, selected_fg=False) or _le(r["fg_ab"], worst=1.25)
    vistas = r["vistas"] if isinstance(r.get("vistas"), dict) else {}
    return _eq(r, schema="modops.c1.v1") and fg_ok and all(_ge(vistas.get(v) or {}, median_fps=30.0, p1_low_fps=30.0) for v in ("whiterun", "riften", "windhelm"))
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
     and _eq(r, result="VERIFY_PASS", game_closed=True, profile_restored=True) and (_eq(r, launch_attempts=1) or _eq(r, launch_attempts=2) and (r.get("retry") or {}).get("reason") == "KDATALOADED_STALL")),
    ("P-2", "modops-done.json", lambda r, rd: _eq(r, schema="modops.done.v1", status="DONE")
     and (r["open_rows"] if "open_rows" in r else [x for x in r["rows"] if x["status"] != "DONE"]) == [] and rd("modops-finalscan.json").get("ok") is True),
    ("P-3", "modops-c1.json", lambda r, rd: _c1_ok(r) and r.get("status", "PASS") == "PASS"),
    ("P-3", "modops-readback.json", lambda r, rd: _eq(r, status="PASS") and r.get("differences", r.get("unexpected_overwrite")) == []),
    ("P-4", "modops-world.json", lambda r, rd: _world_ok(r)))
def verify_tier_promotion_receipts(profile_dir, target_tier, *, verified_max, catalogue_sha256):
    failed = [] if type(target_tier) is int and type(verified_max) is int and target_tier > verified_max and (target_tier - verified_max) % TIER_STEP == 0 else ["TIER_STEP"]  # receipts at size == target_tier: one cycle at the real size promotes directly
    failed += [] if isinstance(catalogue_sha256, str) and _HEX64.fullmatch(catalogue_sha256) else ["CATALOGUE_SHA256"]
    def rd(name): return x if isinstance(x := read_json_or(Path(profile_dir) / name), dict) else {}
    for pid, name, ok in RECEIPT_GATES:
        r = read_json_or(Path(profile_dir) / name)
        try: good = (isinstance(r, dict) and (r["size"] if "size" in r else rd("modops-size.json").get("size")) == target_tier
                     and r.get("catalogue_sha256", catalogue_sha256) == catalogue_sha256 and ok(r, rd) is True)
        except (AttributeError, KeyError, TypeError): good = False
        failed += [] if good else [f"{pid}:{name}"]
    return {"status": "FAIL" if failed else "PASS", "failed": failed, "verified_max": verified_max if failed else target_tier}
RUNTIME, PRE_WAVE_INVALIDATE = "1.7.104", ("pandora_output", "oar_cache", "community_shaders_cache")
PLUGIN_NAME = re.compile(rb"[\w .'()+&!-]{1,120}\.es[mpl]\b", re.I)
# points: quality tier 0..3, CHT coverage 0..1, ESL, supersedes current, per defect, per full (non-ESL) plugin slot
W_QUALITY, W_CHT, W_ESL, W_SUPERSEDE, W_DEFECT, W_SLOT = 20, 20, 10, 25, -15, -3
def gate(cand, runtime=RUNTIME):
    if cand.get("dll") and runtime not in cand.get("runtimes", ()): return "BLOCKED_RUNTIME_INCOMPAT"
    return None if cand.get("pin_verified") is True and cand.get("contents_known") is not False else "BLOCKED_UNVERIFIED_SOURCE"
def score(cand, current_id=None):
    quality, cht = min(3, max(0, int(cand.get("quality_tier", 0)))), min(1.0, max(0.0, float(cand.get("cht_coverage", 0.0))))
    return (W_QUALITY * quality + round(W_CHT * cht) + W_ESL * bool(cand.get("esl")) + W_SUPERSEDE * (current_id in cand.get("supersedes", ()))
            + W_DEFECT * int(cand.get("known_defects", 0)) + W_SLOT * int(cand.get("full_slots", 0)))
def rank(cand, current_id=None): return score(cand, current_id), max(3, int(cand.get("quality_tier") or 0))  # tiers above the score cap break ties
_GENERIC = frozenset("""the and for with from all one new old better best improved enhanced realistic immersive authentic redone remake reworked remastered simple simply high quality ultra texture retexture mesh model replacer overhaul complex material parallax pbr enb community shader skyrim special edition vanilla mod pack update performance""".split())
@lru_cache(maxsize=4096)
def _stems(text): return frozenset(w.rstrip("s") for w in re.findall(r"[a-z]{3,}", str(text or "").casefold()))
@lru_cache(maxsize=4096)
def subject(name): return (toks := _stems(name)) - _GENERIC or toks - {"old", "new"}  # an all-generic name keeps its own words
_CLASS = re.compile(r"\b(?:(?:fe)?males?|(?:wo)?m[ae]n|child(?:ren)?|el(?:f|ves|ven)|altmer|bosmer|dunmer|orcs?|orsimer|khajiit|argonians?|vampires?|nords?|bretons?|redguards?|imperials?|cbbe|3bb?a|3bbb|bhunp|u?unp|ube|himbo|sos|sam|tng)\b", re.I)
def content_class(name): return {w.casefold().rstrip("s") for w in _CLASS.findall(str(name or ""))}  # sex, race and body
def same_subject(old, name, summary=""):  # bidirectional subject overlap; an add-on succeeds nothing
    addon = re.search(r"\b(patch(?:es)?|add-?on|compat\w*|fix(?:es)? for)\b", f"{old} {name} {summary}", re.I)
    o, n, ns = subject(old), _stems(name), subject(name)
    return bool(not addon and content_class(old) == content_class(name) and o & n and 2 * len(o & (n | _stems(summary))) > len(o) and (o <= _GENERIC or 2 * len(o & ns) > len(ns)))
_RES = re.compile(r"(?i)(?<!\d)(?:(16|[1248])k(?:(?-i:(?![a-z]))|(?=tex|parallax|pbr))|(?<!\d\.)(1024|2048|4096|8192|16384)(?!\d))")
def res_fits(tex, old_name, new_text):  # never above the host's tier, nor below what it already holds
    tier = lambda s: max((int(k or int(px) // 1024) for k, px in _RES.findall(str(s or ""))), default=0)
    cap, cur, nxt = {"1K": 1, "2K": 2, "16K": 16}.get(tex, 8), tier(old_name), tier(new_text)
    return (not nxt or nxt <= cap) and not (cur <= cap and 0 < nxt < cur)
_EDITION = frozenset("english en version versions gog steam or and lower higher older newer above below".split())
def repick(entries, files, contents, tier):
    """Better files on installed pages. files {modid: rows}; contents(pairs) -> {fileid: paths} proves the same plugins; None there: not indexed yet."""
    from modops_add import FOREIGN, MAIN, foreign, manifest_paths
    from modops_sources import _ADDON_MAIN, wrong_build
    entries = [e for e in entries if e.get("kind", "nexus") == "nexus"]
    cap, picks, taken = {"1K": 1, "2K": 2}.get(tier, 4), {}, {(e.get("modid"), e.get("fileid")) for e in entries}
    single = {m for m, n in Counter(e.get("modid") for e in entries).items() if n == 1}
    def parse(f):  # (resolution, words with SE/AE and part)
        name = html.unescape(str(f.get("name") or ""))
        words = re.findall(r"[^\W_]+", re.sub(r"(?i)\bv?\d+(?:[._]\d+)+\w*", " ", _RES.sub(" ", name)).casefold())
        return max((int(k or int(px) // 1024) for k, px in _RES.findall(name)), default=0), {*words} - _EDITION
    plain = lambda f: {w for w in parse(f)[1] if not FOREIGN.fullmatch(w)}
    is_main, is_part = lambda f: str(f.get("category")).upper() in MAIN, lambda f: re.search(r"(?i)\bpart\s*\d", str(f.get("name")))
    def add(e, f, code, purpose, gain):
        new = {"fileid": f["fileId"], "file_name": f["name"], "file_version": f.get("version"), "size_bytes": f.get("sizeInBytes")}
        picks.setdefault((e["modid"], f["fileId"]), {"name": e["name"], "modid": e["modid"], "old_fileid": e["fileid"], **new, "code": code, "kind": "repick" if code == "LOWRES" else "fix", "purpose": purpose, "gain": gain})
    for e in entries:
        cur = next((f for f in files.get(e.get("modid")) or () if f.get("fileId") == e.get("fileid")), None)
        if cur is None: continue
        (res, words), name, old = parse(cur), str(cur.get("name")), str(cur.get("category")).upper() in ("OLD_VERSION", "ARCHIVED")
        mains = [f for f in files[e["modid"]] if is_main(f) and (e["modid"], f["fileId"]) not in taken and foreign(f.get("name")) <= foreign(name) and wrong_build(f) <= wrong_build(cur)]  # what every file says tells nothing
        same = [(r, int(f.get("date") or 0), f) for f in mains for r, w in [parse(f)] if w == words and res <= r <= max(cap, res)]
        top = [t for t in same if (t[1] > int(cur.get("date") or 0) if old else t[0] > res > 0) and (not res or t[0] == max(t[0] for t in same))]
        if len(top) > 1: top = [t for t in top if _RES.findall(str(t[2].get("name"))) == _RES.findall(name)]
        twin = [f for f in mains if plain(f) == plain(cur) and (foreign(f.get("name")) < foreign(name) or wrong_build(f) < wrong_build(cur))]
        if len(twin) == 1: add(e, twin[0], *(("FOREIGN", f"取代外語版檔案「{name}」", 80) if foreign(name) else ("WRONG_BUILD", f"目前的「{name}」是給其他遊戲版本用的", 95)))
        elif len(top) == 1:  # two are a choice
            if old: add(e, top[0][2], "OUTDATED", f"目前的檔案 {cur.get('version') or ''} 已被作者標示為舊版", 10)
            elif not e.get("variants"): add(e, top[0][2], "LOWRES", f"提高材質解析度：{res}K → {top[0][0]}K", top[0][0] / res)  # variants: the texture tier's own step
        elif e["modid"] in single and _ADDON_MAIN.search(name) and not re.search(r"(?i)\bno\b", name) and not _ADDON_MAIN.search(e["name"]):
            whole = [f for f in mains if is_part(f)] if is_part(cur) else [f for f in mains if not _ADDON_MAIN.search(str(f.get("name")))]
            for f in whole if is_part(cur) or len(whole) == 1 else (): add(e, f, "ADDON_ONLY", f"目前只裝了附加檔「{name}」，缺少這個主檔", 90)
    known = contents([(p["modid"], fid) for p in picks.values() for fid in dict.fromkeys((p["old_fileid"], p["fileid"]))]) if picks else {}
    plugins = {fid: paths and manifest_paths(paths)["plugins"] for fid, paths in known.items()}  # []: a file without plugins
    def fits(p):  # a page not asked to the end comes back next time
        old, new = (plugins.get(p[k], "?") for k in ("old_fileid", "fileid"))
        return "?" not in (old, new) and (p["code"] == "ADDON_ONLY" or None in (old, new) or _cf(old) == _cf(new) or p["code"] == "OUTDATED" and _cf(old) < _cf(new))
    for p in (out := [p for p in picks.values() if fits(p)]):
        old, new = plugins[p["old_fileid"]], plugins[p["fileid"]]
        p.update(plugins=new if p["code"] == "ADDON_ONLY" or old is not None else None, added=[n for n in new or () if n.casefold() not in _cf(new if old is None else old)])
    return out
def classify_unavailable(entry):
    keys = {str(k): v.get("fileid") if isinstance(v, dict) else v for k, v in (entry.get("variants") or {}).items()}
    tags = [tuple(_RES.findall(k)) for k in keys]
    if len(set(keys.values())) < 2: return "SINGLE_FILE"
    if any(tags): return "CONTENT_CHOICE" if len(set(tags)) < len(tags) else "UNKNOWN_RESOLUTION"
    return "UNKNOWN_RESOLUTION" if re.search(r"(?i)resolution|quality|sized|performance|\b\d{3,4}\b", " ".join(keys)) else "CONTENT_CHOICE"
def dir_matches_cand(d, c):  # an nx-* peer reuses a folder only with the same Nexus id
    if not d.is_dir(): return False
    if not str(c.get("id") or "").startswith("nx-") or type(mid := c.get("modid")) is not int: return True
    meta, rec = meta_ids(d), read_json_or(d / ".modops-install.json") or {}
    rm, rf = (rec.get(k) or meta.get(k) for k in ("modid", "fileid"))
    return rm == mid and (not (fid := c.get("fileid")) or rf == fid)
STALE_PER_RUN, PAGE_FRESH = 175, 7 * 86400  # five batched searches; a page is asked again after a week
def stale_round(rows, old, path):  # earlier finds first, then every category in turn, longest unchecked first
    doc, seen, now = path and read_json_or(path) or {}, Counter(), int(time.time())
    scan, found = doc.get("checked", {}), doc.get("found", ())
    order = sorted((t for t in rows if t[1]["modid"] in found or now - scan.get(str(t[1]["modid"]), 0) > PAGE_FRESH), key=lambda t: (not old(t[1]), scan.get(str(t[1]["modid"]), 0), t[0]))
    out = [t for _, t in sorted(((t[1]["modid"] not in found and (seen.update([t[2]]) or seen[t[2]]), t) for t in order), key=lambda r: r[0])][:STALE_PER_RUN]
    return out
def pin_nexus_md5(slots, cached, **net):  # Nexus must map the md5 to the same file: a .meta proves nothing
    from modops_sources import _batched
    todo = [(c, hash_file(p, "md5")) for s in slots.values() for c in s["candidates"] if c["id"] != s["current"] and c.get("fileid") and not (c.get("sha256") or c.get("md5")) and (p := cached(c.get("modid"), c["fileid"]))]
    hits = _batched([*{d for _, d in todo}], None, lambda j, d: f'h{j}:fileHash(md5:"{d}"){{gameId modFile{{modId fileId}}}}', lambda res, j: res.get(f"h{j}") or [], key=str, **net)
    for c, d in todo:
        if any((str(h.get("gameId")), str(f.get("modId")), str(f.get("fileId"))) == ("1704", str(c["modid"]), str(c["fileid"])) for h in hits.get(d, ()) if (f := h.get("modFile"))): c["md5"] = d
def score_slot_candidates(slot, runtime=RUNTIME):
    rows = [{"id": c["id"], "score": score(c, slot.get("current")), "rank": rank(c, slot.get("current")), "gate": gate(c, runtime), "save_safe": c.get("save_safe") is True} for c in slot["candidates"]]
    if len({r["id"] for r in rows}) != len(rows): raise ValueError("duplicate candidate id in slot")
    return sorted(rows, key=lambda r: (*(-x for x in r["rank"]), r["id"]))
def soft_dependencies(files):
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
    plugs = lambda cid: _cf(cands.get(cid, {}).get("plugins", ()))
    old, new = plugs(cur and cur["id"]), plugs(best["id"])
    if any((soft_refs or {}).get(p) for p in old - new): return "SUPERSESSION_ORPHANED_PATCHES"
    if old and old == new: return None  # drop-in: no master leaves the save, and R7 still compares the FormIDs
    if (locked := slot.get("save_locked", True) and cur is not None) and (old or new): return "RENEWAL_REQUIRES_NEW_GAME"
    return "BLOCKED_SAVE_LOCK" if locked and not best["save_safe"] else None
def plan_slot_renewals(slots, runtime=RUNTIME, soft_refs=None):
    def keys(slot, cid):
        c = next((c for c in slot["candidates"] if c["id"] == cid), {})
        return {cid, f"m:{c.get('modid') or cid}", f"r:{str(c.get('repo') or cid).casefold()}"}
    plan, held = {}, {n: keys(s, s.get("current")) for n, s in slots.items()}  # each slot's current mod, then also its pick
    for name in sorted(slots):
        slot, ranked = slots[name], score_slot_candidates(slots[name], runtime)
        cmap = {c["id"]: c for c in slot["candidates"]}
        cur = next((r for r in ranked if r["id"] == slot.get("current")), None)
        bar, top = cur["rank"] if cur and cur["gate"] is None else (-math.inf,), next((r for r in ranked if r is not cur), None)
        taken = set().union(*(k for n, k in held.items() if n != name))
        free = [r for r in ranked if r is not cur and not keys(slot, r["id"]) & taken]
        if (best := next((r for r in free if r["gate"] is None), None)) and best["rank"] > bar:
            decision, pick = _swap_blocker(slot, cur, best, cmap, soft_refs) or "UPGRADE_REPLACE", best
        elif top and top["gate"] and top["rank"] > bar and top in free: decision, pick = top["gate"], top
        elif cur and cur["gate"]: decision, pick = cur["gate"], cur
        else: decision, pick = "KEEP_CURRENT", cur
        plan[name] = {"decision": decision, "id": pick and pick["id"], "score": pick and pick["score"], "current": slot.get("current")}
        if decision == "UPGRADE_REPLACE":
            held[name] |= keys(slot, pick["id"])
            plan[name]["invalidate_before_wave"] = list(PRE_WAVE_INVALIDATE)
    return plan
def _tier_policy(policy_path=None):
    return d if isinstance(d := read_json_or(Path(policy_path or TIER_EXPANSION_FILE)), dict) else {}
def effective_verified_max(policy_path=None):
    vt = _tier_policy(policy_path).get("verified_tiers")
    return max((v for v in (vt if isinstance(vt, list) else ()) if type(v) is int), default=VERIFIED_MAX)
def scale_ceiling_report(ctx, catalogue=None, *, policy_path=None, compact_audit=None, live_capacity=None):
    cat, prof = catalogue if catalogue is not None else read_json(ctx.catalogue), getattr(ctx, "profile_dir", None)
    pol, tp = size_policy(cat), _tier_policy(policy_path)
    pos = lambda v: v if type(v) is int and v > 0 else None
    as_dict = lambda v: v if isinstance(v, dict) else {}
    rd = lambda name: as_dict(read_json_or(Path(prof) / name)) if prof else {}
    unit, base, top = pol["size_unit"], pol["size_base"], pol["size_max"]
    cur = profile_size(ctx, pol) or pol["size"]
    b = tier_budget_table(cat, ctx=ctx, max_size=cur)[-1]
    full_cap, light_cap, ref_cap = (pos(tp.get(k)) or d for k, d in (("max_full_plugins", 244), ("max_light_plugins", 3800), ("max_ref_handles", 800_000)))
    mods, esl = max(1, b["entries"]), float(v) if type(v := tp.get("esl_bias_min_pct")) in (int, float) else 90.0
    lc = as_dict(live_capacity if live_capacity is not None else rd("modops-capacity.json").get("counts"))
    live = lambda k, v: max(v or 0, x) if (x := pos(lc.get(k))) else v
    full, light = live("full", b["full"]), live("light", b["light"])
    freed = pos((compact_audit or {}).get("potential_slots_freed")) or 0  # compacting moves a full plugin into a light slot
    full_free, light_free = full_cap - full + freed, light_cap - light - freed
    refs = live("ref_handles", pos(rd("modops-refcount.json").get("spec_count")))
    rpm = refs / mods if refs else None
    ref_max = int((ref_cap - 1) / rpm) if rpm else None  # strictly below the RefHandle cap
    hcap = pos((rd("modops-hardware-report.json").get("recommendations") or {}).get("recommended_max_tier"))  # a cap below the base still binds
    hist, cap_step = math.ceil(unit * full / mods), math.ceil(unit * max(0.0, 100.0 - esl) / 100.0)
    full_step = min(hist, cap_step) or (max(1, round(unit * (1.0 - esl / 100.0))) if esl < 100.0 else 0)
    light_step = math.ceil(unit * light / mods) + max(0, hist - cap_step)  # full plugins past the cap must go light
    per = lambda free, step: -1 if free < 0 else free // step if step else None
    steps = {"size_max": (top - cur) // unit, "full_plugins": per(full_free, full_step), "light_plugins": per(light_free, light_step),
             "ref_handles": (ref_max - max(cur, mods)) // unit if ref_max is not None else None,
             "hardware": (hcap - cur) // unit if hcap is not None else None}
    binding = min((k for k, v in steps.items() if v is not None), key=lambda k: steps[k])
    safe = min(top, max(base, cur + unit * steps[binding]))  # negative steps: the list is already past that ceiling
    safe = min(safe, hcap) if hcap is not None else safe
    hrep = rd("modops-hardware-report.json")
    hw_ceil = hardware_ceiling_check(hrep, current_mods=mods, target_mods=cur, full_plugins=full, light_plugins=light, ref_handles=refs,
                                     full_cap=full_cap, light_cap=light_cap, ref_cap=ref_cap) if hrep else None
    return {"schema": "modops.scale-ceiling.v1", "current_tier": cur, "effective_verified_max": effective_verified_max(policy_path),
            "next_tier": cur + unit if cur < top else None, "size_max": top, "entries": b["entries"],
            "full": full, "full_cap": full_cap, "full_headroom": full_cap - full, "light": light, "light_cap": light_cap, "light_headroom": light_cap - light,
            "compactable_full_slots_freed": freed, "ref_handles": refs, "ref_handles_cap": ref_cap, "ref_handles_headroom": ref_cap - refs if refs else None,
            "refs_per_mod": round(rpm, 2) if rpm else None, "ref_handle_max_mods": ref_max,
            "hardware_recommended_max_tier": hcap, "hardware_ceiling": hw_ceil, "steps_left": steps, "binding_limit": binding, "safe_auto_max_tier": safe}
def _taxonomy_rules(cfg=None):
    from modops_sources import _slots_cfg
    doc = cfg if isinstance(cfg, dict) and cfg.get("subcategory_taxonomy") else _slots_cfg()
    return doc.get("subcategory_taxonomy") or (), doc.get("category_quotas") or {}
def classify_subcategory(entry, cfg=None):
    """MECE 11-category and 55-subcategory assignment for an entry."""
    from modops_sort import entry_category
    subs, _ = _taxonomy_rules(cfg)
    if not subs: return None, None
    try: raw_cat = entry_category(entry)
    except ValueError: raw_cat = "Core"
    text = f"{entry.get('name') or ''} {entry.get('file_name') or ''} {entry.get('why') or ''} {entry.get('summary') or ''}"
    in_cat = [s for s in subs if s["category"] == raw_cat]
    for s in in_cat:
        if re.search(s["pattern"], text, re.I): return raw_cat, s["id"]
    if in_cat: return raw_cat, in_cat[0]["id"]
    if raw_cat in ("Patches", "Translation", "Generated"): return "1 Fixes, engine and SKSE frameworks", "1.3"
    for s in subs:
        if re.search(s["pattern"], text, re.I): return s["category"], s["id"]
    return "1 Fixes, engine and SKSE frameworks", "1.1"
def audit_taxonomy_balance(entries, cfg=None):
    """MECE 11-category share audit and 55-subcategory coverage/gap report."""
    subs, quotas = _taxonomy_rules(cfg)
    on = [e for e in entries if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")]
    cats = dict.fromkeys(quotas, 0)
    sc = {s["id"]: 0 for s in subs}
    for e in on:
        c, sid = classify_subcategory(e, cfg)
        if c: cats[c] = cats.get(c, 0) + 1
        if sid: sc[sid] = sc.get(sid, 0) + 1
    tot = len(on) or 1
    shares = {c: round(n / tot, 4) for c, n in cats.items()}
    over = {c: {"share": shares[c], "max_share": q["max_share"]} for c, q in quotas.items() if shares.get(c, 0) > q["max_share"]}
    under = {c: {"share": shares.get(c, 0), "min_share": q["min_share"]} for c, q in quotas.items() if shares.get(c, 0) < q["min_share"]}
    missing = [s["id"] for s in subs if sc.get(s["id"], 0) == 0]
    thin = [s["id"] for s in subs if 0 < sc.get(s["id"], 0) < int(s.get("min_target", 5))]
    return {"schema": "modops.taxonomy-balance.v1", "total": len(on), "categories": cats, "category_shares": shares,
            "overweight_categories": over, "underweight_categories": under, "subcategories": sc,
            "missing_subcategories": missing, "thin_subcategories": thin}
def hardware_ceiling_check(hardware, *, current_mods=1000, target_mods=None, full_plugins=0, light_plugins=0,
                           ref_handles=None, peak_vram_mib=None, added_vram_mib=0, full_cap=244, light_cap=3800, ref_cap=800_000):
    """Hardware-adaptive texture tier, VRAM, plugin-slot, and RefHandle ceiling check for any PC."""
    hw = hardware if isinstance(hardware, dict) else {}
    gpu, disp, sysinfo = hw.get("gpu") or {}, hw.get("display") or {}, hw.get("system") or {}
    vram_b = int(gpu.get("vram_bytes") or 0)
    ram_b = int(sysinfo.get("ram_bytes") or 0)
    height = int(disp.get("height") or 0)
    vram_gib = round(vram_b / 2**30, 2) if vram_b > 0 else 0.0
    vram_mib = vram_b // 2**20 if vram_b > 0 else 0
    ram_gib = round(ram_b / 2**30, 1) if ram_b > 0 else 0.0
    tex = "4K" if vram_gib >= 20.0 and (height == 0 or height >= 2160) else ("2K" if vram_gib >= 10.0 else "1K")
    rec_max = 5000 if vram_gib >= 28.0 and (ram_gib == 0.0 or ram_gib >= 64.0) else (
        4500 if vram_gib >= 20.0 else 4000 if vram_gib >= 16.0 else 3000 if vram_gib >= 10.0 else 2000)
    os_res = 4096 if vram_mib >= 24576 else 1536 if vram_mib >= 8192 else 1024
    vram_qa_cap = max(0, min(int(vram_mib * 0.86), vram_mib - os_res)) if vram_mib > 0 else 0
    proj_vram = (int(peak_vram_mib) + int(added_vram_mib)) if peak_vram_mib is not None else None
    blockers = []
    if full_plugins > full_cap: blockers.append(f"FULL_SLOTS:{full_plugins}/{full_cap}")
    if light_plugins > light_cap: blockers.append(f"LIGHT_SLOTS:{light_plugins}/{light_cap}")
    if ref_handles is not None and ref_handles >= ref_cap: blockers.append(f"REF_HANDLES:{ref_handles}/{ref_cap}")
    if proj_vram is not None and vram_qa_cap > 0 and proj_vram > vram_qa_cap: blockers.append(f"VRAM_CEILING:{proj_vram}/{vram_qa_cap}")
    if target_mods is not None and vram_gib > 0 and target_mods > rec_max: blockers.append(f"HARDWARE_TIER:{target_mods}>{rec_max}")
    head = {"full": full_cap - full_plugins, "light": light_cap - light_plugins,
            "ref_handles": (ref_cap - ref_handles) if ref_handles is not None else None,
            "vram_mib": (vram_qa_cap - proj_vram) if (proj_vram is not None and vram_qa_cap > 0) else None}
    ratios = {"full": full_plugins / max(1, full_cap), "light": light_plugins / max(1, light_cap)}
    if ref_handles is not None: ratios["ref_handles"] = ref_handles / max(1, ref_cap)
    if proj_vram is not None and vram_qa_cap > 0: ratios["vram"] = proj_vram / vram_qa_cap
    binding = max(ratios, key=ratios.get)
    return {"schema": "modops.hardware-ceiling.v1", "ok": not blockers, "texture_tier": tex, "vram_gib": vram_gib,
            "ram_gib": ram_gib, "display_height": height, "vram_qa_ceiling_mib": vram_qa_cap, "projected_vram_mib": proj_vram,
            "recommended_max_tier": rec_max, "target_mods": target_mods or current_mods, "headroom": head,
            "binding_limit": binding, "blockers": blockers}
def collect_tier_live_evidence(ctx, target_tier, *, policy_path=None):
    from modops_vfs_engine import ordered_mods
    gates = ("ref_handles_lt_800k", "xedit_masters_dll_audit", "papyrus_zero_dumps", "vram_ram_leak_check", "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake")
    prof = getattr(ctx, "profile_dir", None)
    unproven = lambda status, sources: {"ref_handles": None, **dict.fromkeys(gates, status), "_sources": sources}
    if prof is None or not Path(prof).is_dir(): return unproven("OPEN", {})
    since = sp.stat().st_mtime_ns if (sp := Path(prof) / "modops-size.json").is_file() else 0
    cat_sha, stale = hash_file(ctx.catalogue) if Path(getattr(ctx, "catalogue", "") or "").is_file() else None, []
    def rd(n):
        if not isinstance(r := read_json_or(p := Path(prof) / n), dict): return {}
        # C1 is a per-host tune receipt that a same-size go does not redo; this run's world perf gate covers it
        if ((n != "modops-c1.json" and p.stat().st_mtime_ns < since) or r.get("catalogue_sha256", cat_sha) != cat_sha
                or (n != "modops-size.json" and r.get("size", target_tier) != target_tier)): return stale.append(n) or {}
        return r
    sz, enabled = rd("modops-size.json").get("size"), len(ordered_mods(prof))
    if sz != target_tier or enabled < target_tier:
        return unproven("OPEN" if sz is None else "STALE_SIZE" if sz != target_tier else "BELOW_TIER_FLOOR", {"size": sz, "enabled_mods": enabled})
    rc, pc, sk = rd("modops-refcount.json"), rd("modops-plugincheck.json"), rd("modops-skse-scan.json")
    wq, vf, c1 = rd("modops-world.json"), rd("modops-verify.json"), rd("modops-c1.json")
    rb, fs, dn = rd("modops-readback.json"), rd("modops-finalscan.json"), rd("modops-done.json")
    refs = rc.get("spec_count") if type(rc.get("spec_count")) is int else None
    c1_ok = _c1_ok(c1) and c1.get("status") == "PASS" and (c1.get("selected_fg") is not True or _eq(c1.get("fg_ab") or {}, status="PASS"))
    sk_ok = (_eq(sk, schema="modops.skse-scan.v1", unreadable_count=0) and not sk.get("incompatible") and not sk.get("unreadable") and (sk.get("counts") or {}).get("UNVERIFIED_UNREADABLE", 0) == 0)
    dn_open = dn["open_rows"] if "open_rows" in dn else [x for x in dn.get("rows", ()) if x.get("status") != "DONE"]
    rb_ok = rb.get("status") == "PASS" and rb.get("differences") == [] and not rb.get("unexpected_overwrite")
    papyrus = ((wq.get("log_gates") or {}).get("e4") or {}).get("papyrus") or {}
    cht_ok = fs.get("ok") is True and all((fs.get("counts") or {}).get(k) == 0 for k in ("english_left", "japanese_left", "mojibake_left", "raw_keys"))
    ok = {"ref_handles_lt_800k": refs is not None and 0 < refs < _tier_policy(policy_path).get("max_ref_handles", 800_000),
          "xedit_masters_dll_audit": bool(pc) and _plugins_ok(pc, rd) and sk_ok,
          "papyrus_zero_dumps": _world_ok(wq) and vf.get("result") == "VERIFY_PASS" and vf.get("crash") is None and _eq(papyrus, status="PASS"),
          "vram_ram_leak_check": c1_ok and _eq(wq, status="PASS", crashed=False) and _eq(wq.get("perf") or {}, status="PASS"),
          "crowded_city_ui_stress": c1_ok and rb_ok and _eq(wq.get("ui_qa") or {}, status="PASS"),
          "cht_zero_gaps_and_mojibake": cht_ok and dn.get("status") == "DONE" and dn_open == []}
    return {"ref_handles": refs, **{g: "PASS" if ok[g] and dn.get("status") == "DONE" else "OPEN" for g in gates}, "_sources": {"size": sz, "ref_handles": refs, "enabled_mods": enabled, "stale": stale}}
def promote_tier(ctx, target_tier, *, execute=False, policy_path=None, evidence=None):
    from modops import _backup_write_catalogue
    pol_path, cat_path = Path(policy_path or TIER_EXPANSION_FILE), Path(ctx.catalogue)
    catalogue = read_json(cat_path)
    cur_max, cat_sha = effective_verified_max(pol_path), hash_file(cat_path)
    ev = dict(evidence) if evidence is not None and not execute else collect_tier_live_evidence(ctx, target_tier, policy_path=pol_path)
    rec = verify_tier_promotion_receipts(ctx.profile_dir, target_tier, verified_max=cur_max, catalogue_sha256=cat_sha)
    te = tier_expansion_readiness(catalogue, target_tier, policy_path=pol_path, evidence=ev, ctx=ctx)
    can, promoted = rec["status"] == "PASS" and (te["status"] == "READY" or te["blockers"] == ["staging"] and not te["open_gates"]), False  # GAP-7: receipts at the target size replace skipped stages
    if execute and can:
        pol = read_json(pol_path)  # validated by readiness; read before the catalogue changes
        pol["verified_tiers"] = sorted({*pol["verified_tiers"], target_tier})
        catalogue.setdefault("scale", {}).setdefault("tier_status", {})[str(target_tier)] = "VERIFIED"
        bak = _backup_write_catalogue(cat_path, catalogue)
        try: atomic_replace_bytes(pol_path, (json.dumps(pol, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        except OSError:
            atomic_replace_bytes(cat_path, bak.read_bytes())
            raise
        promoted = True
    st = "PROMOTED" if promoted else ("READY" if can else ("BLOCKED" if execute or te["status"] == "BLOCKED" else "UNVERIFIED"))
    return {"schema": "modops.tier-promotion.v1", "status": st, "promoted": promoted, "target_tier": target_tier,
            "verified_max": target_tier if promoted else cur_max, "readiness": te, "receipts": rec, "evidence": ev}
def scan_profile_soft_refs(ctx, *, exclude_mods=(), max_bytes=16 << 20):
    from modops_vfs_engine import ordered_mods
    skip, refs, warn = _cf(exclude_mods), {}, []
    exts = (".pex", ".ini", ".toml", ".json", ".yaml", ".yml", ".txt", ".dll")
    for mod in ordered_mods(ctx.profile_dir):
        if mod.casefold() in skip or not (root := Path(ctx.mo2) / "mods" / mod).is_dir() or _linked(root): continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not _linked(Path(dp, d))]
            for sub in (Path(dp, f) for f in fns):
                low = (rel := sub.relative_to(root).as_posix()).casefold()
                if sub.is_symlink() or not sub.is_file() or not (low.endswith(".pex") or (low.startswith("skse/plugins/") and low.endswith(exts))): continue
                try:
                    if sub.stat().st_size > max_bytes: warn.append(f"{mod}/{rel}: skipped > {max_bytes}B")
                    else:
                        for plug, paths in soft_dependencies({rel: sub.read_bytes()}).items(): refs.setdefault(plug, []).extend(f"{mod}/{p}" for p in paths)
                except (OSError, ValueError) as exc: warn.append(f"{mod}/{rel}: {type(exc).__name__}: {exc}")
    return {k: sorted(set(v)) for k, v in refs.items()}, warn
def _renew_rollback(state_dir, prof, ow_dir, cat_path, rec):
    if snap := rec.get("snapshot"): restore_profile_snapshot(snap, prof, ow_dir)
    meta_path = Path(state_dir) / f".rollback-{rec['unit_id']}.json"
    meta = read_json_or(meta_path) or {}
    if (bak := meta.get("cat_backup")) and cat_path and Path(bak).is_file():
        atomic_replace_bytes(Path(cat_path), Path(bak).read_bytes())
        Path(bak).unlink(missing_ok=True)
    for d in list(meta.get("staged_dirs", ())) + [str(p) for p in Path(state_dir).glob(f"renew-{rec['unit_id']}-*")]: _rmtree(d)
    meta_path.unlink(missing_ok=True)
def reconcile_renewal(ctx, sdir=None):  # first step of a run: no stage writes overwrite, so what the player put there since stays
    sdir = sdir or Path(ctx.mo2) / "modops" / "renewal-state"
    return reconcile_renewal_journals(sdir, lambda rec: _renew_rollback(sdir, ctx.profile_dir, None, getattr(ctx, "catalogue", None), rec))
def _rmtree(path):  # clears read-only attributes and rides out AV scan locks
    from modops import _retry_locked
    if Path(path).is_dir(): _retry_locked(lambda: shutil.rmtree(path, onerror=lambda fn, q, _e: (os.chmod(q, 0o700), fn(q))))
def _esl_header(path):
    try:
        with open(path, "rb") as fh: h = fh.read(12)
    except OSError: return False  # an unlocated plugin counts as full
    return len(h) == 12 and h[:4] == b"TES4" and bool(struct.unpack_from("<I", h, 8)[0] & ESL_FLAG)
def _bare(name):
    s = str(name or "")
    return bool(re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]+', s)) and s.strip(" .") == s and not re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?", s, re.I)
def _locate_archive(cand, ctx):
    from modops_sources import _dl_index
    if (ap := cand.get("archive_path")) and Path(ap).is_file(): return Path(ap)
    roots = [Path(r) for r in (getattr(ctx, "downloads", None), getattr(ctx, "download_cache", None)) if r]
    hits = [r / str(fn) for fn in (cand.get("archive"), cand.get("file_name")) if _bare(fn) for r in roots]
    if type(mid := cand.get("modid")) is int:
        idx = _dl_index(ctx)
        hits.append(idx["by_id"].get((mid, cand["fileid"])) if cand.get("fileid") else idx["by_mod"].get(mid))
    return next((p for p in hits if p and p.is_file() and (not cand.get("sha256") or hash_file(p) == str(cand["sha256"]).lower())), None)
def _unpack_candidate(cand, dest, ctx):
    from modops import DATA_FOLDERS, download_verified, ensure_7zip
    src = _locate_archive(cand, ctx)
    if src is None and (url := cand.get("url")) and cand.get("sha256"):
        if ("." + (urlsplit(url).hostname or "").rstrip(".")).endswith(".nexusmods.com"): raise ValueError("NEXUS_DOWNLOAD_REFUSED: Nexus ToS 11, owner clicks only")
        if not _bare(fn := cand.get("archive") or Path(urlsplit(url).path).name): raise ValueError(f"UNSAFE_ARCHIVE_NAME: {fn!r}")
        src = download_verified(url, Path(getattr(ctx, "downloads", None) or Path(ctx.mo2) / "downloads") / fn, cand["sha256"])
    if src is None: raise FileNotFoundError(f"missing verified archive for {cand.get('id')}")
    sha, md5 = (str(cand.get(k) or "").lower() for k in ("sha256", "md5"))
    if not (sha or md5) or (sha and hash_file(src) != sha) or (md5 and hash_file(src, "md5") != md5):  # INV3: every present pin must match
        raise ValueError(f"UNVERIFIED_ARCHIVE_REFUSED: {src} fails its sha256 or Nexus md5 pin")
    if src.suffix.casefold() == ".zip": safe_extract(src, dest)
    else:
        from modops_shared import run_hidden
        dest.mkdir(parents=True)
        res = run_hidden([str(ensure_7zip(ctx)), "x", "-y", "-snl", f"-o{dest}", str(src)], timeout=600)
        if res.returncode != 0: raise RuntimeError(f"7z failed: {res.returncode}")
    for dp, dns, fns in os.walk(dest):
        if bad := [n for n in dns + fns if _linked(Path(dp, n))]: raise ValueError(f"ARCHIVE_LINK_REFUSED: {Path(dp, bad[0])}")
    if len(top := list(dest.iterdir())) == 1 and top[0].is_dir() and top[0].name.casefold() == "data":
        tmp = top[0].rename(dest / ".data-strip")  # a child named data/ would collide with Data/ on case-insensitive NTFS
        for child in list(tmp.iterdir()): shutil.move(str(child), str(dest / child.name))
        tmp.rmdir()
    top = {p.name.casefold(): p for p in dest.iterdir()}
    if "fomod" in top and not any(n in DATA_FOLDERS - {"data", "fomod"} or n.endswith((".esp", ".esm", ".esl", ".bsa")) for n in top): raise ValueError(f"FOMOD_ONLY_ARCHIVE: {src.name} needs FOMOD rules, not a flat unpack")
def _promote_profile_files(prof, old_mods, new_mods, old_plugs, new_plugs):
    ml, key = Path(prof) / "modlist.txt", lambda ln: ln[1:].strip().casefold()
    old_k, new_k = _cf(old_mods) - _cf(new_mods), _cf(new_mods)  # a reused folder stays enabled
    raw_ml = ml.read_text(encoding="utf-8-sig").splitlines() if ml.is_file() else []
    out = [f"-{ln[1:]}" if ln[:1] == "+" and key(ln) in old_k else "+" + ln[1:] if ln[:1] == "-" and key(ln) in new_k else ln for ln in raw_ml]
    seen = {key(ln) for ln in out if ln[:1] in ("+", "-")}
    pos = next((i for i, ln in enumerate(out) if key(ln) in old_k), 0)
    out[pos:pos] = [f"+{m}" for m in new_mods if m.casefold() not in seen]
    atomic_replace_bytes(ml, ("\n".join(out) + "\n").encode("utf-8"), make_parents=True)
    for path, pfx in ((ml.with_name("plugins.txt"), "*"), (ml.with_name("loadorder.txt"), "")):  # new masters go before the first .esp
        rows = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
        at, have = next((i for i, ln in enumerate(rows) if ln.strip().casefold().endswith(".esp")), len(rows)), _cf(ln.lstrip("*").strip() for ln in rows)
        atomic_replace_bytes(path, "".join(f"{ln}\n" for ln in rows[:at] + [pfx + n for n in new_plugs if n.casefold().endswith((".esm", ".esl")) and n.casefold() not in have] + rows[at:]).encode("utf-8"))
    enable_plugin_lines(prof, new_plugs, drop=_cf(old_plugs) - _cf(new_plugs))  # a kept name keeps its slot
def _mod_name(cand): return cand.get("name") or cand["id"]
def _swap_plugins(active, old, new):  # drop the replaced plugins, append the new names; a kept name keeps its slot
    gone, have = _cf(old) - _cf(new), _cf(active)
    return [p for p in active if p.casefold() not in gone] + [p for p in new if p.casefold() not in have]
def execute_renewal(ctx, spec, *, save_mode=None, execute=False, state_dir=None,
                    snap_root=None, stage_hooks=None):
    import modops_saves
    if (save_mode := save_mode or modops_saves.mode(ctx)) not in SAVE_MODES: raise ValueError(f"invalid save_mode: {save_mode}")
    from modops_build_pipeline import plan_incremental_tools
    from modops_shared import active_plugins_list
    from modops_tool_engine import require_idle
    from modops_vfs_engine import ordered_mods
    mo2, prof, cat_path = Path(ctx.mo2), Path(ctx.profile_dir), getattr(ctx, "catalogue", None)
    bak_root = Path(getattr(ctx, "backup", mo2.parent / "ModOps-Backups"))
    sdir = Path(state_dir or mo2 / "modops" / "renewal-state")
    snaps = Path(snap_root or bak_root / "renewal-snapshots")
    rb_fn, pending = lambda rec: _renew_rollback(sdir, prof, mo2 / "overwrite", cat_path, rec), sorted(p.name for p in sdir.glob("renewal-*.journal.json"))
    if execute and stage_hooks is None: require_idle("cross-mod renewal")
    if execute: sdir.mkdir(parents=True, exist_ok=True)
    reconciled = reconcile_renewal(ctx, sdir) if execute else []  # a dry run only lists pending journals
    slots = {k: {**v, "save_locked": save_mode == "active_save"} for k, v in (spec.get("slots") or {}).items()}
    plan = plan_slot_renewals(slots, soft_refs=spec.get("soft_refs"))
    tier = validate_tier(spec.get("tier") or profile_size(ctx) or 1000, size_policy({}), label="renewal tier")
    ups = [(s, r) for s, r in sorted(plan.items()) if r["decision"] == "UPGRADE_REPLACE"]
    groups = [[g] for g in ups] if len(ups) <= MAX_WAVES_PER_TIER else [ups[i::MAX_WAVES_PER_TIER] for i in range(MAX_WAVES_PER_TIER)]
    cands = {sl: {c["id"]: c for c in v["candidates"]} for sl, v in slots.items()}
    plugs_of = lambda sl, cid: list(cands[sl].get(cid, {}).get("plugins", ()))
    waves = []
    for i, g in enumerate(groups, 1):
        uid_pfx = "-".join(re.sub(r"[^A-Za-z0-9_.-]+", "-", sl) for sl, _ in g)[:48]
        picks = [(sl, rw.get("current"), cands[sl][rw["id"]]) for sl, rw in g]
        waves.append({"schema": RENEWAL_SCHEMA, "unit_id": f"{uid_pfx}-w{i}", "tier": tier, "wave_index": i, "rollback_snapshot_required": True,
            "replaces_mods": [cands[sl].get(cur, {}).get("name") or cur or sl for sl, cur, _ in picks],
            "adds_entries": [{**new, "slot": sl, "replaces_plugins": plugs_of(sl, cur),
                              "replaces_catalogue_name": cands[sl].get(cur, {}).get("catalogue_name")} for sl, cur, new in picks],
            "save_safe": all(bool(new.get("save_safe")) for _, _, new in picks)})
    if waves and (werrs := validate_waves(waves)): raise ValueError("invalid renewal waves: " + "; ".join(werrs))
    plugins = active_plugins_list(prof)
    now_set, after_plugs = _cf(plugins), list(plugins)
    for sl, rw in ups: after_plugs = _swap_plugins(after_plugs, plugs_of(sl, rw.get("current")), plugs_of(sl, rw["id"]))
    save = modops_saves.playthrough(ctx)
    act_masters = sorted(save["plugins"] & now_set) if save else []
    slock = save_lock_check(act_masters, after_plugs, allow_save_loss=(save_mode == "new_game"))
    rep = {"schema": "modops.renew-exec.v1", "executed": False, "save_mode": save_mode,
           "save": save and save["path"].name, "save_lock": slock, "reconciled": reconciled, "pending_journals": pending, "plan": plan,
           "waves": [w["unit_id"] for w in waves], "owner_click_needed": spec.get("owner_click_needed", []), "results": []}
    if not execute: return rep
    if waves and slock["status"] != "PASS": return {**rep, "blocked": slock["status"]}
    gdata = Path(ctx.game) / "Data" if getattr(ctx, "game", None) else None
    cur_plugs = list(plugins)
    for unit in waves:
        uid, old_mods, new_ents = unit["unit_id"], unit["replaces_mods"], unit["adds_entries"]
        old_plugs = [p for e in new_ents for p in e.get("replaces_plugins", ())]
        new_plugs = [p for e in new_ents for p in e.get("plugins", ())]
        wave_plugs = _swap_plugins(cur_plugs, old_plugs, new_plugs)
        meta_file = sdir / f".rollback-{uid}.json"
        pre_dirs = [mo2 / "overwrite"] + [mo2 / "mods" / m for m in reversed(ordered_mods(prof)) if (mo2 / "mods" / m).is_dir()]
        def read_plugs(names, dirs): return {pn: fp.read_bytes() for pn in names if (fp := next((q for d in dirs if (q := Path(d) / pn).is_file()), None))}
        ctx_run = {"staged": {}, "deltas": {}, "before": read_plugs(cur_plugs, pre_dirs), "after": {}, "impact": None}
        def r0():
            return all(_bare(nm := _mod_name(e)) and bool(dir_matches_cand(mo2 / "mods" / nm, e) or _locate_archive(e, ctx) or (e.get("url") and e.get("sha256"))) for e in new_ents)
        def r1():
            ctx_run["work"] = tmp = Path(tempfile.mkdtemp(prefix=f"renew-{uid}-", dir=sdir))
            for e in new_ents:
                if not dir_matches_cand(ex := mo2 / "mods" / (nm := _mod_name(e)), e):
                    _unpack_candidate(e, ex := tmp / re.sub(r"[^A-Za-z0-9_-]+", "-", e["id"]), ctx)  # no dots: never . or ..
                ctx_run["staged"][nm] = (ex, ex.parent == tmp)  # a reused mod dir still feeds R2 its deltas
                ctx_run["deltas"][nm] = [{"path": p.relative_to(ex).as_posix(), "hash": hash_file(p)} for p in sorted(ex.rglob("*")) if p.is_file()]
                have = _cf(wave_plugs)  # undeclared unpacked plugins still face R5 caps and R7 activation
                extra = [q.name for q in sorted(ex.iterdir()) if q.is_file() and q.suffix.casefold() in (".esp", ".esm", ".esl") and q.name.casefold() not in have]
                e["plugins"] = [*e.get("plugins", ()), *extra]
                for lst in (new_plugs, wave_plugs): lst.extend(extra)
            return True
        def r2():
            ctx_run["impact"] = plan_incremental_tools(None, ctx_run["deltas"])
            return True
        def r3():
            for nm, (src_d, is_new) in ctx_run["staged"].items():
                dest, meta = mo2 / "mods" / nm, read_json_or(meta_file) or {}
                if not is_new: continue
                if dest.exists() and str(dest) not in meta.get("staged_dirs", ()): raise ValueError(f"FOREIGN_MOD_DIR_COLLISION: {nm}")
                _rmtree(dest)  # our partial copy from a failed attempt
                _journal(meta_file, {**meta, "staged_dirs": sorted({*meta.get("staged_dirs", ()), str(dest)})})  # write-ahead: a crash mid-copy still rolls back
                shutil.copytree(src_d, dest)
            return True
        def r5():
            old_k = _cf(old_mods)  # R7 disables these: their plugins must not stand in for the new ones
            ctx_run["after"] = after = read_plugs(wave_plugs, [d for d, _ in ctx_run["staged"].values()] + [d for d in pre_dirs if d.name.casefold() not in old_k])
            need = _cf((*new_plugs, *ctx_run["before"]))  # this wave's plugins and those it could orphan, not older ghosts
            if miss := [p for p in wave_plugs if p.casefold() in need and p not in after and not (gdata and (gdata / p).is_file())]: raise ValueError(f"RENEWAL_PLUGIN_MISSING: {miss[:5]}")
            cset, soft = _cf(wave_plugs), spec.get("soft_refs") or {}
            light = {k for p in wave_plugs if (k := p.casefold()).endswith(".esl") or (plugin_facts(after[p])[0] if p in after else gdata and _esl_header(gdata / p))}
            return len(cset - light) <= 244 and len(light) <= 3800 and not any(soft.get(p) for p in _cf(old_plugs) - _cf(new_plugs))
        def r7():
            rep_map = {_mod_name(e): e for e in new_ents}
            _promote_profile_files(prof, old_mods, [_mod_name(e) for e in new_ents], old_plugs, new_plugs)
            if cat_path and Path(cat_path).is_file():
                from modops import _backup_write_catalogue
                cat_old = [e["replaces_catalogue_name"] for e in new_ents if e.get("replaces_catalogue_name")]
                cat_new = [e["catalogue_name"] for e in new_ents if e.get("catalogue_name")]
                cat_obj, new_k = read_json(cat_path), _cf((*rep_map, *cat_new))
                old_k = _cf((*old_mods, *cat_old)) - new_k
                id_of = lambda r: (r["modid"], r["fileid"]) if type(r.get("modid")) is int and type(r.get("fileid")) is int else None
                new_ids = {k for e in new_ents if (k := id_of(e))}
                row_key = lambda r: str(r.get("name", "")).casefold() if isinstance(r, dict) else None
                kept = [{**r, "enabled": False, "superseded_by": list(rep_map)} if row_key(r) in old_k
                        else {**r, "enabled": True} if row_key(r) in new_k or id_of(r) in new_ids else r for r in cat_obj.get("entries", ())]
                seen_rows, seen_ids = set(map(row_key, kept)), {k for r in kept if isinstance(r, dict) and (k := id_of(r))}
                for nm, ent in rep_map.items():
                    if not (_cf((nm, ent.get("catalogue_name") or nm)) & seen_rows) and id_of(ent) not in seen_ids:
                        extra = {k: ent[k] for k in ("modid", "fileid", "repo", "tag", "archive", "sha256", "url") if k in ent}
                        kept.append({"name": nm, "kind": "github" if ent.get("repo") else "nexus", "tier": tier, "enabled": True,
                                     "plugins": list(ent.get("plugins", ())), "category": ent.get("category") or "Core", **extra})
                cat_obj["entries"] = kept
                shutil.copy2(cat_path, bak := sdir / f".catalog-{uid}.json")  # journaled before the catalogue changes
                _journal(meta_file, {**(read_json_or(meta_file) or {}), "cat_backup": str(bak)})
                _backup_write_catalogue(Path(cat_path), cat_obj)
            return True
        def r8():
            if (wk := ctx_run.get("work")) and Path(wk).is_dir(): _rmtree(wk)
            (sdir / f".catalog-{uid}.json").unlink(missing_ok=True)
            meta_file.unlink(missing_ok=True)
            return True
        stages = {"R0": r0, "R1": r1, "R2": r2, "R3": r3, "R4": lambda: True, "R5": r5, "R6": lambda: True, "R7": r7, "R8": r8, "rollback": rb_fn, **(stage_hooks if isinstance(stage_hooks, dict) else {})}
        def _snap():
            _journal(meta_file, {"staged_dirs": [], "cat_backup": None})
            return snapshot_profile(prof, mo2 / "overwrite", snaps, f"{uid}-{int(time.time())}-{time.perf_counter_ns() % 10**9:09d}")
        res = run_renewal_unit(unit, stages, sdir, save_masters=lambda: act_masters, new_plugins=wave_plugs, snapshot=_snap,
            invariance=lambda: modops_saves.renewal_loss(ctx, old_mods, ctx_run["staged"], save_mode) or plugin_invariance_gate(ctx_run["before"], ctx_run["after"], save_mode=save_mode), allow_save_loss=(save_mode == "new_game"))
        if res.get("status") == "PROMOTED":
            res["impact_run"] = (ctx_run.get("impact") or {}).get("run", [])
            cur_plugs = wave_plugs
        rep["results"].append(res)
    rep["executed"] = True
    write_json(prof / "modops-renew-receipt.json", rep, sort_keys=False)
    return rep
def _reparse(p): return p.is_symlink() or bool(getattr(os.lstat(p), "st_file_attributes", 0) & 0x400)  # 0x400: junction or other reparse point
def _nested_reparse(root):
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as it:
            for e in it:
                if e.is_symlink() or getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400: return True
                if e.is_dir(follow_symlinks=False): stack.append(e.path)
    return False
def _meta_archive(d):  # MO2 meta.ini installationFile or .modops-install.json archive basename
    if (q := d / "meta.ini").is_file() and not _reparse(q):
        if m := re.search(r"^installationFile=(.+)$", q.read_text(encoding="utf-8-sig", errors="replace"), re.M):
            if nm := Path(m.group(1).strip().strip('"').replace("\\", "/")).name: return nm
    if (j := d / ".modops-install.json").is_file() and not _reparse(j):
        if isinstance(doc := read_json_or(j, {}), dict) and isinstance(arc := doc.get("archive"), str) and arc:
            return Path(arc.replace("\\", "/")).name
    return ""
def meta_ids(d):  # the Nexus file Mod Organizer recorded for a mod folder; {} without a Skyrim SE mod id
    if not (q := d / "meta.ini").is_file() or _reparse(q): return {}
    found = re.findall(r'(?im)^(?:1\\)?(gamename|modid|fileid|version)[ \t]*=[ \t]*"?([^"\r\n]*)', q.read_text(encoding="utf-8-sig", errors="replace"))
    ids = {k: v.strip() for k, v in ((k.lower(), v) for k, v in reversed(found))}  # the first line wins
    if ids.pop("gamename", "").casefold() not in ("", "skyrimse"): return {}
    ids = {k: v if k == "version" else int(v) for k, v in ids.items() if v and (k == "version" or v.isdecimal() and int(v))}
    return ids if ids.get("modid") else {}
def reclaim_retired_mods(ctx, retired_names, *, dry_run=True, snapshot_fn=None):
    mods = (Path(ctx.mo2) / "mods").resolve()
    lists = [q for q in (Path(ctx.profile_dir) / "modlist.txt", *(Path(ctx.mo2) / "profiles").glob("*/modlist.txt")) if q.is_file()]
    on = {ln[1:].strip().casefold() for q in lists for ln in q.read_text(encoding="utf-8-sig").splitlines() if ln.startswith("+")}
    cat = [e for e in read_json(ctx.catalogue).get("entries", ())
           if isinstance(e, dict) and (e.get("enabled", True) or not e.get("superseded_by"))]  # retired rows alone are fair game
    ref_names, ref_arcs = _cf(str(e.get("name", "")) for e in cat), _cf(str(e.get(k) or "") for e in cat for k in ("archive", "file_name"))
    dl, rows, refused, arcs = Path(getattr(ctx, "downloads", None) or Path(ctx.mo2) / "downloads"), [], [], set()
    for name in dict.fromkeys(map(str, retired_names)):
        d = mods / name
        why = ("UNSAFE_NAME" if not _bare(name) else "ENABLED_IN_MODLIST" if name.casefold() in on else "REFERENCED_BY_CATALOGUE" if name.casefold() in ref_names
               else "NOT_A_PLAIN_DIR" if not d.is_dir() or _reparse(d) or d.resolve().parent != mods else "CONTAINS_REPARSE_POINT" if _nested_reparse(d) else None)
        if why: refused.append({"mod": name, "reason": why})
        else: rows.append({"mod": name, "path": str(d), "bytes": sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(d) for f in fs)})
    cands = _cf(r["mod"] for r in rows)  # a FOMOD archive shared with a mod that stays keeps its download
    ref_arcs |= _cf(_meta_archive(q) for q in mods.iterdir() if q.name.casefold() not in cands and q.is_dir())
    for r in rows:
        an = _meta_archive(Path(r["path"]))
        ok = _bare(an) and an.casefold() not in ref_arcs | arcs and (q := dl / an).is_file() and not _reparse(q) and q.resolve().parent == dl.resolve()
        if ok: arcs.add(an.casefold())
        r.update(archive=str(dl / an) if ok else None, archive_bytes=(dl / an).stat().st_size if ok else 0)
    rep = {"dry_run": bool(dry_run), "candidates": rows, "refused": refused, "reclaimable_mb": round(sum(r["bytes"] + r["archive_bytes"] for r in rows) / 2**20, 1),
           "reclaimed_mods": [], "reclaimed_archives": [], "freed_bytes": 0, "snapshot": None}
    if dry_run or not rows: return rep
    import modops
    from modops_tool_engine import require_idle
    modops.require_owned_profile(ctx)
    require_idle("retired-mod reclaim")  # a USVFS or game lock mid-loop would leave a half-deleted set
    rep["snapshot"] = str((snapshot_fn or (lambda: modops.snapshot(ctx)))())
    for r in rows:
        _rmtree(r["path"])
        rep["reclaimed_mods"].append(r["mod"])
        rep["freed_bytes"] += r["bytes"]
        if r["archive"]:
            for q in (Path(r["archive"]), Path(r["archive"] + ".meta")): q.unlink(missing_ok=True)
            rep["reclaimed_archives"].append(Path(r["archive"]).name)
            rep["freed_bytes"] += r["archive_bytes"]
    return rep
