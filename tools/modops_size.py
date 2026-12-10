"""Modlist sizes: 1,000 baseline, 500-mod increments, at most 10,000."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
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
