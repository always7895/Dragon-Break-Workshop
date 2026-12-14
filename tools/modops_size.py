"""Modlist sizes: 1,000 baseline, 500-mod increments, at most 10,000."""
from __future__ import annotations
import datetime as dt, hashlib, json, math, os, re, shutil, stat, struct, subprocess, tempfile, zipfile
from urllib.parse import urlsplit
from collections import Counter
from functools import lru_cache
from pathlib import Path
from modops_shared import atomic_replace_bytes, enable_plugin_lines, hash_file, read_json_or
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
def _tier_memo(saved=None):
    """S4: cumulative tiers re-read the same headers, mod scan and install state; memoise them for one table, then restore."""
    import modops, modops_stability as st
    if saved is not None:
        for mod, name, fn in saved: setattr(mod, name, fn)
        return None
    saved = [(st, "_read_header", st._read_header), (st, "plugin_paths", st.plugin_paths), (modops, "requires_install", modops.requires_install)]
    keys = (lambda p: str(p), lambda m, g, mods: (str(m), str(g), tuple(mods)), lambda c, r: (id(c), str(r.get("name"))))
    for (mod, name, fn), key in zip(saved, keys):
        def once(*a, _fn=fn, _key=key, _memo={}, **kw):
            if (k := (_key(*a), tuple(sorted(kw.items())))) not in _memo: _memo[k] = _fn(*a, **kw)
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
     and _eq(r, result="VERIFY_PASS", game_closed=True, profile_restored=True) and (_eq(r, launch_attempts=1) or _eq(r, launch_attempts=2) and (r.get("retry") or {}).get("reason") == "KDATALOADED_STALL")),
    ("P-2", "modops-done.json", lambda r, rd: _eq(r, schema="modops.done.v1", status="DONE")
     and (r["open_rows"] if "open_rows" in r else [x for x in r["rows"] if x["status"] != "DONE"]) == [] and rd("modops-finalscan.json").get("ok") is True),
    ("P-3", "modops-c1.json", lambda r, rd: _eq(r, schema="modops.c1.v1") and r.get("status", "PASS") == "PASS" and (r.get("fg_ab") is None or _eq(r, fg_rollback=True, selected_fg=False) or _le(r["fg_ab"], worst=1.25))
     and all(_ge(r["vistas"][v], median_fps=60.0, p1_low_fps=45.0) for v in ("whiterun", "riften", "windhelm"))),  # a C1 FG rollback passes on its FG-off winner
    ("P-3", "modops-readback.json", lambda r, rd: _eq(r, status="PASS") and r.get("differences", r.get("unexpected_overwrite")) == []),
    ("P-4", "modops-world.json", lambda r, rd: _l3(r) or (_eq(r, schema="modops.worldqa.v5", status="PASS", crashed=False)
     and _eq(r["save_check"], status="PASS") and ("l3" not in r or _l3(r["l3"])))),
    ("P-5", "modops-second-go.json", lambda r, rd: _eq(r, schema="modops.second-go.v1", status="PASS", outcome=0, rebuilt=[])))
def verify_tier_promotion_receipts(profile_dir, target_tier, *, verified_max, catalogue_sha256):
    """Rule-03: VERIFIED_MAX moves up in whole +500 steps, only with every P-1..P-5 receipt for this size and catalogue.
    A receipt without size uses modops-size.json; catalogue_sha256 is checked where a receipt records it."""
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
RUNTIME, TIERS, PRE_WAVE_INVALIDATE = "1.7.104", ("ultra", "high", "medium", "low"), ("pandora_output", "oar_cache", "community_shaders_cache")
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
def _tier_policy(policy_path=None):
    try: return d if isinstance(d := json.loads(Path(policy_path or TIER_EXPANSION_FILE).read_text(encoding="utf-8-sig")), dict) else {}
    except (OSError, ValueError): return {}
def effective_verified_max(policy_path=None):
    """Return max verified tier from config/tier-expansion.json, else VERIFIED_MAX."""
    vt = _tier_policy(policy_path).get("verified_tiers")
    return max((v for v in (vt if isinstance(vt, list) else ()) if type(v) is int), default=VERIFIED_MAX)
def scale_ceiling_report(ctx, catalogue=None, *, policy_path=None, compact_audit=None, live_capacity=None):
    """Engine-ceiling auto-scale: the largest +500 tier that full/light slots, RefHandles and hardware still allow.
    A +500 step costs the list's current plugins per mod; full plugins at most (100 - esl_bias)% of the step.
    live_capacity ({full, light, ref_handles}; default modops-capacity.json counts) wins over a smaller static count."""
    cat = catalogue if catalogue is not None else json.loads(Path(ctx.catalogue).read_bytes().decode("utf-8-sig"))
    pol, tp, prof = size_policy(cat), _tier_policy(policy_path), getattr(ctx, "profile_dir", None)
    unit, base, top = pol["size_unit"], pol["size_base"], pol["size_max"]
    cur = profile_size(ctx, pol) or pol["size"]
    b = tier_budget_table(cat, ctx=ctx, max_size=cur)[-1]
    lim = lambda k, d: v if type(v := tp.get(k)) is int and v > 0 else d
    full_cap, light_cap = lim("max_full_plugins", 244), lim("max_light_plugins", 3800)
    ref_cap, mods = lim("max_ref_handles", 800_000), max(1, b["entries"])
    esl = float(tp.get("esl_bias_min_pct", 90.0)) if type(tp.get("esl_bias_min_pct")) in (int, float) else 90.0
    lc = live_capacity if live_capacity is not None else read_json_or(Path(prof) / "modops-capacity.json") if prof else None
    lc = lc.get("counts") if live_capacity is None and isinstance(lc, dict) else lc
    live = lambda k, v: max(v or 0, x) if isinstance(lc, dict) and type(x := lc.get(k)) is int and x > 0 else v
    full, light = live("full", b["full"]), live("light", b["light"])
    raw = (compact_audit or {}).get("potential_slots_freed")
    freed = raw if type(raw) is int and raw > 0 else 0  # compacting moves a full plugin into a light slot
    full_free, light_free = full_cap - full + freed, light_cap - light - freed
    rc = read_json_or(Path(prof) / "modops-refcount.json") if prof else None
    refs = rc.get("spec_count") if isinstance(rc, dict) else None
    refs = live("ref_handles", refs if type(refs) is int and refs > 0 else None)
    rpm = refs / mods if refs else None
    ref_max = int((ref_cap - 1) / rpm) if rpm else None  # strictly below the RefHandle cap
    hw = read_json_or(Path(prof) / "modops-hardware-report.json") if prof else None
    hcap = ((hw or {}).get("recommendations") or {}).get("recommended_max_tier") if isinstance(hw, dict) else None
    hcap = hcap if type(hcap) is int and hcap > 0 else None  # a cap below the base still binds
    hist, cap_step = math.ceil(unit * full / mods), math.ceil(unit * max(0.0, 100.0 - esl) / 100.0)
    full_step = min(hist, cap_step) or (max(1, round(unit * (1.0 - esl / 100.0))) if esl < 100.0 else 0)
    light_step = math.ceil(unit * light / mods) + max(0, hist - cap_step)  # full plugins past the cap must go light
    per = lambda free, step: -1 if free < 0 else free // step if step else None
    steps = {"size_max": (top - cur) // unit, "full_plugins": per(full_free, full_step),
             "light_plugins": per(light_free, light_step),
             "ref_handles": (ref_max - max(cur, mods)) // unit if ref_max is not None else None,
             "hardware": (hcap - cur) // unit if hcap is not None else None}
    binding = min((k for k, v in steps.items() if v is not None), key=lambda k: steps[k])
    safe = min(top, max(base, cur + unit * steps[binding]))  # negative steps: the list is already past that ceiling
    safe = min(safe, hcap) if hcap is not None else safe
    return {"schema": "modops.scale-ceiling.v1", "current_tier": cur, "effective_verified_max": effective_verified_max(policy_path),
            "next_tier": cur + unit if cur < top else None, "size_max": top, "entries": b["entries"],
            "full": full, "full_cap": full_cap, "full_headroom": full_cap - full,
            "light": light, "light_cap": light_cap, "light_headroom": light_cap - light,
            "compactable_full_slots_freed": freed, "ref_handles": refs, "ref_handles_cap": ref_cap,
            "ref_handles_headroom": ref_cap - refs if refs else None,
            "refs_per_mod": round(rpm, 2) if rpm else None, "ref_handle_max_mods": ref_max,
            "hardware_recommended_max_tier": hcap, "steps_left": steps, "binding_limit": binding,
            "safe_auto_max_tier": safe}
def collect_tier_live_evidence(ctx, target_tier, *, policy_path=None):
    """Auto-collect M4 live gate evidence from profile receipts; fail closed on a stale size, a profile below the
    tier's enabled-mod floor, a receipt older than modops-size.json or one recording another catalogue hash."""
    from modops_vfs_engine import ordered_mods
    gates = ("ref_handles_lt_800k", "xedit_masters_dll_audit", "papyrus_zero_dumps", "vram_ram_leak_check", "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake")
    prof = getattr(ctx, "profile_dir", None)
    if prof is None or not Path(prof).is_dir():
        return {"ref_handles": None, **{g: "OPEN" for g in gates}, "_sources": {}}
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
        st = "OPEN" if sz is None else "STALE_SIZE" if sz != target_tier else "BELOW_TIER_FLOOR"
        return {"ref_handles": None, **{g: st for g in gates}, "_sources": {"size": sz, "enabled_mods": enabled}}
    rc, pc, sk = rd("modops-refcount.json"), rd("modops-plugincheck.json"), rd("modops-skse-scan.json")
    wq, vf, c1 = rd("modops-world.json"), rd("modops-verify.json"), rd("modops-c1.json")
    rb, fs, dn = rd("modops-readback.json"), rd("modops-finalscan.json"), rd("modops-done.json")
    refs = rc.get("spec_count") if type(rc.get("spec_count")) is int else None
    vistas = c1.get("vistas") if isinstance(c1.get("vistas"), dict) else {}
    v_ok = all(_ge(vistas.get(v) or {}, median_fps=60.0, p1_low_fps=45.0) for v in ("whiterun", "riften", "windhelm"))
    fg_ok = c1.get("fg_ab") is None or _eq(c1, fg_rollback=True, selected_fg=False) or _le(c1["fg_ab"], worst=1.25)
    fg_ok = fg_ok and (c1.get("selected_fg") is not True or _eq(c1.get("fg_ab") or {}, status="PASS"))
    c1_ok = _eq(c1, schema="modops.c1.v1", status="PASS") and fg_ok and v_ok
    sk_ok = (_eq(sk, schema="modops.skse-scan.v1", unreadable_count=0) and not sk.get("incompatible") and not sk.get("unreadable") and (sk.get("counts") or {}).get("UNVERIFIED_UNREADABLE", 0) == 0)
    dn_open = dn["open_rows"] if "open_rows" in dn else [x for x in dn.get("rows", ()) if x.get("status") != "DONE"]
    w_ok = _l3(wq) or (_eq(wq, schema="modops.worldqa.v5", status="PASS", crashed=False) and _eq(wq.get("save_check") or {}, status="PASS"))
    rb_ok = rb.get("status") == "PASS" and rb.get("differences") == [] and not rb.get("unexpected_overwrite")
    papyrus = ((wq.get("log_gates") or {}).get("e4") or {}).get("papyrus") or {}
    cht_ok = fs.get("ok") is True and all((fs.get("counts") or {}).get(k) == 0 for k in ("english_left", "japanese_left", "mojibake_left", "raw_keys"))
    ok = {"ref_handles_lt_800k": refs is not None and 0 < refs < _tier_policy(policy_path).get("max_ref_handles", 800_000),
          "xedit_masters_dll_audit": bool(pc) and _plugins_ok(pc, rd) and sk_ok,
          "papyrus_zero_dumps": w_ok and vf.get("result") == "VERIFY_PASS" and vf.get("crash") is None and _eq(papyrus, status="PASS"),
          "vram_ram_leak_check": c1_ok and _eq(wq, status="PASS", crashed=False) and _eq(wq.get("perf") or {}, status="PASS"),
          "crowded_city_ui_stress": c1_ok and rb_ok and _eq(wq.get("ui_qa") or {}, status="PASS"),
          "cht_zero_gaps_and_mojibake": cht_ok and dn.get("status") == "DONE" and dn_open == []}
    return {"ref_handles": refs, **{g: "PASS" if ok[g] and dn.get("status") == "DONE" else "OPEN" for g in gates}, "_sources": {"size": sz, "ref_handles": refs, "enabled_mods": enabled, "stale": stale}}
def promote_tier(ctx, target_tier, *, execute=False, policy_path=None, evidence=None):
    """Promote VERIFIED_MAX in +500 steps only after readiness and P-1..P-5 receipts pass; execute always collects live evidence."""
    from modops import _backup_write_catalogue
    pol_path, cat_path = Path(policy_path or TIER_EXPANSION_FILE), Path(ctx.catalogue)
    catalogue = json.loads(cat_path.read_bytes().decode("utf-8-sig"))
    cur_max, cat_sha = effective_verified_max(pol_path), hash_file(cat_path)
    ev = dict(evidence) if evidence is not None and not execute else collect_tier_live_evidence(ctx, target_tier, policy_path=pol_path)
    rec = verify_tier_promotion_receipts(ctx.profile_dir, target_tier, verified_max=cur_max, catalogue_sha256=cat_sha)
    te = tier_expansion_readiness(catalogue, target_tier, policy_path=pol_path, evidence=ev, ctx=ctx)
    can, promoted = rec["status"] == "PASS" and (te["status"] == "READY" or te["blockers"] == ["staging"] and not te["open_gates"]), False  # GAP-7: receipts at the target size replace skipped stages
    if execute and can:
        pol = json.loads(pol_path.read_text(encoding="utf-8-sig"))  # validated by readiness; read before the catalogue changes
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
    """Aggregate soft_dependencies across enabled mods safely without failing on bad files."""
    from modops_vfs_engine import ordered_mods
    skip, refs, warn = {m.casefold() for m in exclude_mods}, {}, []
    exts = (".pex", ".ini", ".toml", ".json", ".yaml", ".yml", ".txt", ".dll")
    link = lambda p: p.is_symlink() or p.is_junction()
    for mod in ordered_mods(ctx.profile_dir):
        if mod.casefold() in skip or not (root := Path(ctx.mo2) / "mods" / mod).is_dir() or link(root):
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not link(Path(dp, d))]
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
    """Named archive in downloads/cache, else the MO2 .meta modID/fileID index; sha256 checked when the candidate pins one."""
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
        if bad := [n for n in dns + fns if Path(dp, n).is_symlink() or Path(dp, n).is_junction()]: raise ValueError(f"ARCHIVE_LINK_REFUSED: {Path(dp, bad[0])}")
    if len(top := list(dest.iterdir())) == 1 and top[0].is_dir() and top[0].name.casefold() == "data":
        tmp = top[0].rename(dest / ".data-strip")  # a child named data/ would collide with Data/ on case-insensitive NTFS
        for child in list(tmp.iterdir()): shutil.move(str(child), str(dest / child.name))
        tmp.rmdir()
    top = {p.name.casefold(): p for p in dest.iterdir()}
    if "fomod" in top and not any(n in DATA_FOLDERS - {"data", "fomod"} or n.endswith((".esp", ".esm", ".esl", ".bsa")) for n in top):
        raise ValueError(f"FOMOD_ONLY_ARCHIVE: {src.name} needs FOMOD rules, not a flat unpack")
def _promote_profile_files(prof, old_mods, new_mods, old_plugs, new_plugs):
    ml = Path(prof) / "modlist.txt"
    old_k, new_k = {m.casefold() for m in old_mods}, {m.casefold() for m in new_mods}
    raw_ml = ml.read_text(encoding="utf-8-sig").splitlines() if ml.is_file() else []
    out = [f"-{ln[1:]}" if ln[:1] == "+" and ln[1:].strip().casefold() in old_k else "+" + ln[1:] if ln[:1] == "-" and ln[1:].strip().casefold() in new_k else ln for ln in raw_ml]
    seen = {ln[1:].strip().casefold() for ln in out if ln[:1] in ("+", "-")}
    pos = next((i for i, ln in enumerate(out) if ln[1:].strip().casefold() in old_k), 0)
    out[pos:pos] = [f"+{m}" for m in new_mods if m.casefold() not in seen]
    atomic_replace_bytes(ml, ("\n".join(out) + "\n").encode("utf-8"), make_parents=True)
    enable_plugin_lines(prof, new_plugs, drop=old_plugs)
def execute_renewal(ctx, spec, *, save_mode="active_save", execute=False, state_dir=None,
                    snap_root=None, store_root=None, stage_hooks=None):
    """Plan or execute cross-mod same-category renewal waves with R0..R8 quarantine and rollback."""
    if save_mode not in SAVE_MODES: raise ValueError(f"invalid save_mode: {save_mode}")
    from modops_build_pipeline import plan_incremental_tools, STAGES as DAG_STAGES
    from modops_shared import active_plugins_list
    from modops_tool_engine import require_idle
    from modops_vfs_engine import ordered_mods, save_details
    mo2, prof, cat_path = Path(ctx.mo2), Path(ctx.profile_dir), getattr(ctx, "catalogue", None)
    bak_root = Path(getattr(ctx, "backup", mo2.parent / "ModOps-Backups"))
    sdir = Path(state_dir or mo2 / "modops" / "renewal-state")
    snaps = Path(snap_root or bak_root / "renewal-snapshots")
    store = Path(store_root or mo2 / "modops" / "mods_store")
    rb_fn, pending = lambda rec: _renew_rollback(sdir, prof, mo2 / "overwrite", cat_path, rec), sorted(p.name for p in sdir.glob("renewal-*.journal.json"))
    if execute and stage_hooks is None: require_idle("cross-mod renewal")
    if execute: sdir.mkdir(parents=True, exist_ok=True)
    reconciled = reconcile_renewal_journals(sdir, rb_fn) if execute else []  # a dry run only lists pending journals
    slots = {k: {**v, "save_locked": save_mode == "active_save"} for k, v in (spec.get("slots") or {}).items()}
    plan = plan_slot_renewals(slots, soft_refs=spec.get("soft_refs"))
    tier = validate_tier(spec.get("tier") or profile_size(ctx) or 1000, size_policy({}), label="renewal tier")
    ups = [(s, r) for s, r in sorted(plan.items()) if r["decision"] == "UPGRADE_REPLACE"]
    groups = [[g] for g in ups] if len(ups) <= MAX_WAVES_PER_TIER else [ups[i::MAX_WAVES_PER_TIER] for i in range(MAX_WAVES_PER_TIER)]
    waves = []
    for i, g in enumerate(groups, 1):
        uid_pfx = "-".join(re.sub(r"[^A-Za-z0-9_.-]+", "-", sl) for sl, _ in g)[:48]
        c_by = lambda sl: {c["id"]: c for c in slots[sl]["candidates"]}
        waves.append({"schema": RENEWAL_SCHEMA, "unit_id": f"{uid_pfx}-w{i}", "tier": tier, "wave_index": i, "rollback_snapshot_required": True,
            "replaces_mods": [c_by(sl).get(rw.get("current"), {}).get("name") or rw.get("current") or sl for sl, rw in g],
            "adds_entries": [{**c_by(sl)[rw["id"]], "slot": sl, "replaces_plugins": list(c_by(sl).get(rw.get("current"), {}).get("plugins", ()))} for sl, rw in g],
            "save_safe": all(bool(c_by(sl)[rw["id"]].get("save_safe")) for sl, rw in g)})
    if waves and (werrs := validate_waves(waves)): raise ValueError("invalid renewal waves: " + "; ".join(werrs))
    plugins = active_plugins_list(prof)
    now_set, after_plugs = {p.casefold() for p in plugins}, list(plugins)
    for sl, rw in ups:
        cands = {c["id"]: c for c in slots[sl]["candidates"]}
        gone = {p.casefold() for p in cands.get(rw.get("current"), {}).get("plugins", ())}
        keep = [p for p in after_plugs if p.casefold() not in gone]
        add_p = [p for p in cands[rw["id"]].get("plugins", ()) if p.casefold() not in now_set or p.casefold() in gone]
        after_plugs = keep + add_p
    sdir_ess = prof / "saves"
    ess = max((p for p in sdir_ess.glob("*.ess") if p.is_file()), key=lambda p: (p.stat().st_mtime_ns, p.name), default=None) if sdir_ess.is_dir() else None
    sd = save_details(ess) if ess else {"verified": True, "full": [], "light": []}
    masters = sd["full"] + sd["light"] if sd["verified"] else None
    act_masters = masters and [m for m in masters if m.casefold() in now_set]
    slock = save_lock_check(act_masters, after_plugs, allow_save_loss=(save_mode == "new_game"))
    rep = {"schema": "modops.renew-exec.v1", "executed": False, "save_mode": save_mode,
           "save": ess and ess.name, "save_lock": slock, "reconciled": reconciled, "pending_journals": pending, "plan": plan,
           "waves": [w["unit_id"] for w in waves], "owner_click_needed": spec.get("owner_click_needed", []), "results": []}
    if not execute: return rep
    if waves and slock["status"] != "PASS": return {**rep, "blocked": slock["status"]}
    gdata = Path(ctx.game) / "Data" if getattr(ctx, "game", None) else None
    tid = {"tool_binary_sha256": "0" * 64, "cli_args_hash": "0" * 64, "engine_schema_version": 1}
    tools, cur_plugs = {k: tid for k in DAG_STAGES}, list(plugins)
    for unit in waves:
        uid, old_mods, new_ents = unit["unit_id"], unit["replaces_mods"], unit["adds_entries"]
        old_plugs = [p for e in new_ents for p in e.get("replaces_plugins", ())]
        new_plugs = [p for e in new_ents for p in e.get("plugins", ())]
        gone_k, cur_set = {p.casefold() for p in old_plugs}, {x.casefold() for x in cur_plugs}
        wave_plugs = [p for p in cur_plugs if p.casefold() not in gone_k] + [p for p in new_plugs if not (p.casefold() in cur_set and p.casefold() not in gone_k)]
        meta_file = sdir / f".rollback-{uid}.json"
        pre_dirs = [mo2 / "overwrite"] + [mo2 / "mods" / m for m in reversed(ordered_mods(prof)) if (mo2 / "mods" / m).is_dir()]
        def read_plugs(names, dirs): return {pn: fp.read_bytes() for pn in names if (fp := next((q for d in dirs if (q := Path(d) / pn).is_file()), None))}
        ctx_run = {"staged": {}, "deltas": {}, "before": read_plugs(cur_plugs, pre_dirs), "after": {}, "impact": None}
        def r0():
            for e in new_ents:
                nm = e.get("name") or e["id"]
                if not _bare(nm) or not ((mo2 / "mods" / nm).is_dir() or _locate_archive(e, ctx) or (e.get("url") and e.get("sha256"))):
                    return False
            return True
        def r1():
            ctx_run["work"] = tmp = Path(tempfile.mkdtemp(prefix=f"renew-{uid}-", dir=sdir))
            for e in new_ents:
                if not (ex := mo2 / "mods" / (nm := e.get("name") or e["id"])).is_dir():
                    _unpack_candidate(e, ex := tmp / re.sub(r"[^A-Za-z0-9_-]+", "-", e["id"]), ctx)  # no dots: never . or ..
                    store_put(store, ex)
                ctx_run["staged"][nm] = (ex, ex.parent == tmp)  # a reused mod dir still feeds R2 its deltas
                ctx_run["deltas"][nm] = [{"path": p.relative_to(ex).as_posix(), "hash": hash_file(p)} for p in sorted(ex.rglob("*")) if p.is_file()]
                have = {x.casefold() for x in wave_plugs}  # undeclared unpacked plugins still face R5 caps and R7 activation
                extra = [q.name for q in sorted(ex.iterdir()) if q.is_file() and q.suffix.casefold() in (".esp", ".esm", ".esl") and q.name.casefold() not in have]
                e["plugins"] = [*e.get("plugins", ()), *extra]
                for lst in (new_plugs, wave_plugs): lst.extend(extra)
            return True
        def r2():
            ctx_run["impact"] = plan_incremental_tools(None, ctx_run["deltas"], tools=tools, prev_tools=tools)
            return True
        def r3():
            for nm, (src_d, is_new) in ctx_run["staged"].items():
                dest, meta = mo2 / "mods" / nm, read_json_or(meta_file) or {}
                if not is_new or (dest.exists() and str(dest) not in meta.get("staged_dirs", ())): continue
                _rmtree(dest)  # our partial copy from a failed attempt
                _journal(meta_file, {**meta, "staged_dirs": sorted({*meta.get("staged_dirs", ()), str(dest)})})  # write-ahead: a crash mid-copy still rolls back
                shutil.copytree(src_d, dest)
            return True
        def r5():
            old_k = {m.casefold() for m in old_mods}  # R7 disables these: their plugins must not stand in for the new ones
            ctx_run["after"] = after = read_plugs(wave_plugs, [d for d, _ in ctx_run["staged"].values()] + [d for d in pre_dirs if d.name.casefold() not in old_k])
            need = {p.casefold() for p in (*new_plugs, *ctx_run["before"])}  # this wave's plugins and those it could orphan, not older ghosts
            if miss := [p for p in wave_plugs if p.casefold() in need and p not in after and not (gdata and (gdata / p).is_file())]: raise ValueError(f"RENEWAL_PLUGIN_MISSING: {miss[:5]}")
            cset, soft = {p.casefold() for p in wave_plugs}, spec.get("soft_refs") or {}
            light = {k for p in wave_plugs if (k := p.casefold()).endswith(".esl") or (plugin_facts(after[p])[0] if p in after else gdata and _esl_header(gdata / p))}
            gone = {p.casefold() for p in old_plugs} - {p.casefold() for p in new_plugs}
            return len(cset - light) <= 244 and len(light) <= 3800 and not any(soft.get(p) for p in gone)
        def r7():
            _promote_profile_files(prof, old_mods, [e.get("name") or e["id"] for e in new_ents], old_plugs, new_plugs)
            if cat_path and Path(cat_path).is_file():
                from modops import _backup_write_catalogue
                cat_obj = json.loads(Path(cat_path).read_bytes().decode("utf-8-sig"))
                old_k, rep_map = {m.casefold() for m in old_mods}, {e.get("name") or e["id"]: e for e in new_ents}
                new_k = {nm.casefold() for nm in rep_map}
                kept = [{**r, "enabled": False, "superseded_by": list(rep_map)} if isinstance(r, dict) and (k := str(r.get("name", "")).casefold()) in old_k
                        else {**r, "enabled": True} if isinstance(r, dict) and k in new_k else r for r in cat_obj.get("entries", ())]
                for nm, ent in rep_map.items():
                    if not any(isinstance(r, dict) and str(r.get("name", "")).casefold() == nm.casefold() for r in kept):
                        extra = {k: ent[k] for k in ("modid", "fileid", "repo", "tag", "archive", "sha256", "url") if k in ent}
                        kept.append({"name": nm, "kind": "github" if ent.get("repo") else "nexus", "tier": tier,
                                     "enabled": True, "plugins": list(ent.get("plugins", ())),
                                     "category": ent.get("category") or "Core", **extra})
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
        stages = {"R0": r0, "R1": r1, "R2": r2, "R3": r3, "R4": lambda: True, "R5": r5, "R6": lambda: True, "R7": r7, "R8": r8, "rollback": rb_fn}
        if isinstance(stage_hooks, dict): stages.update(stage_hooks)
        def _snap():
            _journal(meta_file, {"staged_dirs": [], "cat_backup": None})
            return snapshot_profile(prof, mo2 / "overwrite", snaps, uid)
        res = run_renewal_unit(
            unit, stages, sdir,
            save_masters=lambda: None if masters is None else [m for m in masters if m.casefold() in now_set],
            new_plugins=wave_plugs, snapshot=_snap,
            invariance=lambda: plugin_invariance_gate(ctx_run["before"], ctx_run["after"], save_mode=save_mode),
            allow_save_loss=(save_mode == "new_game"),
        )
        if res.get("status") == "PROMOTED":
            res["impact_run"] = (ctx_run.get("impact") or {}).get("run", [])
            cur_plugs = wave_plugs
        rep["results"].append(res)
    rep["executed"] = True
    atomic_replace_bytes(prof / "modops-renew-receipt.json", (json.dumps(rep, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), make_parents=True)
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
def _meta_archive(d):  # MO2 meta.ini installationFile basename; Qt quotes values holding spaces or commas
    if not (q := d / "meta.ini").is_file() or _reparse(q): return ""
    m = re.search(r"^installationFile=(.+)$", q.read_text(encoding="utf-8-sig", errors="replace"), re.M)
    return Path(m.group(1).strip().strip('"').replace("\\", "/")).name if m else ""
def reclaim_retired_mods(ctx, retired_names, *, dry_run=True, snapshot_fn=None):
    """Free disk held by retired mods: a plain MO2/mods folder no profile enables and no live catalogue entry names, plus its
    download archive when no live entry or other installed mod uses it. dry_run (the default) only reports; a real run snapshots first."""
    mods = (Path(ctx.mo2) / "mods").resolve()
    lists = [q for q in (Path(ctx.profile_dir) / "modlist.txt", *(Path(ctx.mo2) / "profiles").glob("*/modlist.txt")) if q.is_file()]
    on = {ln[1:].strip().casefold() for q in lists for ln in q.read_text(encoding="utf-8-sig").splitlines() if ln.startswith("+")}
    cat = [e for e in json.loads(Path(ctx.catalogue).read_bytes().decode("utf-8-sig")).get("entries", ())
           if isinstance(e, dict) and (e.get("enabled", True) or not e.get("superseded_by"))]  # retired rows alone are fair game
    ref_names, ref_arcs = {str(e.get("name", "")).casefold() for e in cat}, {str(e.get(k) or "").casefold() for e in cat for k in ("archive", "file_name")}
    dl, rows, refused, arcs = Path(getattr(ctx, "downloads", None) or Path(ctx.mo2) / "downloads"), [], [], set()
    for name in dict.fromkeys(map(str, retired_names)):
        d = mods / name
        why = ("UNSAFE_NAME" if not _bare(name) else "ENABLED_IN_MODLIST" if name.casefold() in on else "REFERENCED_BY_CATALOGUE" if name.casefold() in ref_names
               else "NOT_A_PLAIN_DIR" if not d.is_dir() or _reparse(d) or d.resolve().parent != mods else "CONTAINS_REPARSE_POINT" if _nested_reparse(d) else None)
        if why: refused.append({"mod": name, "reason": why})
        else: rows.append({"mod": name, "path": str(d), "bytes": sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(d) for f in fs)})
    cands = {r["mod"].casefold() for r in rows}  # a FOMOD archive shared with a mod that stays keeps its download
    ref_arcs |= {_meta_archive(q).casefold() for q in mods.iterdir() if q.name.casefold() not in cands and q.is_dir()}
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
