"""Modlist sizes: 1,000 baseline, 500-mod increments, at most 10,000.

All operations are deterministic and read-only unless the caller explicitly
writes the returned catalogue. The engine's ESP/ESL limits never grow.
"""
from __future__ import annotations

import json
import datetime as dt
from functools import lru_cache
from pathlib import Path

SMOKE = 0
# Sizes through 1000 are the audit scope, not a PASS claim; read the report result.
VERIFIED_MAX = 1500
SMOKE_FILE = Path(__file__).resolve().parents[1] / "config" / "smoke-tier.json"


@lru_cache(maxsize=4)
def _smoke_file(path, mtime_ns, size):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    names = data["entries"]
    if (not isinstance(names, list) or not names or
            any(not isinstance(n, str) or not n for n in names) or
            len({n.casefold() for n in names}) != len(names)):
        raise ValueError("invalid names")
    return frozenset(n.casefold() for n in names)


def smoke_names(catalogue=None):
    try:
        info = SMOKE_FILE.stat()
        names = _smoke_file(SMOKE_FILE, info.st_mtime_ns, info.st_size)
        if catalogue is None:
            return names
        available = {r.get("name", "").casefold() for r in catalogue["entries"]
                     if isinstance(r, dict) and r.get("enabled", True)}
        if not names <= available:
            raise ValueError("missing or disabled smoke entry")
        return names
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        _error(f"invalid smoke tier: {exc}")


def selected_entry(entry, catalogue, size):
    if size == SMOKE:
        return str(entry.get("name", "")).casefold() in smoke_names()
    return tier_of(entry, size_policy(catalogue)) <= size


def size_label(size):
    """UNVERIFIED for any size above the statically audited baseline."""
    return "UNVERIFIED" if type(size) is int and size > VERIFIED_MAX else "AUDITED"


def parse_size(value):
    if str(value).casefold() == "smoke":
        return SMOKE
    try:
        parsed = int(value)
        if parsed == SMOKE:
            raise ValueError("use smoke rather than 0")
        return parsed
    except (ValueError, TypeError):
        raise ValueError("size must be smoke or an integer")


def _error(message):
    from modops import ModopsError
    raise ModopsError(message)


def size_policy(catalogue):
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    if not isinstance(scale, dict):
        _error("catalogue scale must be an object")
    policy = {
        "size_unit": scale.get("size_unit", 500),
        "size_base": scale.get("size_base", 1000),
        "size_max": scale.get("size_max", 10000),
        "size": scale.get("size", 1000),
    }
    for field in ("size_unit", "size_base", "size_max", "size"):
        if type(policy[field]) is not int:
            _error(f"scale.{field} must be an integer")
    unit, base, maximum, size = (policy[f] for f in
                                 ("size_unit", "size_base", "size_max", "size"))
    if unit != 500 or base != 1000 or maximum > 10000 or maximum < base or (
            maximum - base) % unit:
        _error("scale size policy requires base 1000, unit 500, maximum <= 10000")
    if not base <= size <= maximum or (size - base) % unit:
        _error(f"scale.size must be a multiple of {unit} between {base} and {maximum}")
    return policy


def validate_tier(tier, policy, *, label="tier"):
    if type(tier) is not int or not (policy["size_base"] <= tier <= policy["size_max"]) or (
            tier - policy["size_base"]) % policy["size_unit"]:
        _error(f"{label} must be one of {policy['size_base']}, "
               f"{policy['size_base'] + policy['size_unit']}, ... {policy['size_max']}")
    return tier


def profile_size(ctx, policy=None):
    """Return the committed per-profile selection, or None when absent."""
    directory = getattr(ctx, "profile_dir", None)
    if directory is None:
        return None
    path = Path(directory) / "modops-size.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        _error(f"invalid profile size state {path}: {type(exc).__name__}")
    if not isinstance(data, dict) or data.get("schema") != "modops.size.v1":
        _error(f"invalid profile size state {path}: schema")
    if data.get("size") == "smoke":
        return SMOKE
    return validate_tier(data.get("size"), policy or size_policy({}),
                         label="saved profile size")


def selected_size(ctx_or_args, catalogue):
    """Explicit CLI, then committed profile state, then scale.size."""
    policy = size_policy(catalogue)
    saved = profile_size(ctx_or_args, policy)
    override = getattr(ctx_or_args, "size", None)
    if override is not None:
        chosen = SMOKE if type(override) is int and override == SMOKE else validate_tier(override, policy, label="--size")
        command = getattr(ctx_or_args, "command", None)
        if (command in ("update", "compat", "conflicts", "capacity", "generate",
                        "skse-scan", "grass", "tune") and
                chosen != (saved if saved is not None else policy["size"])):
            _error(f"{command} cannot change modlist size from "
                   f"{saved if saved is not None else policy['size']} to {chosen}; "
                   f"use go --size {chosen}")
        return chosen
    return saved if saved is not None else policy["size"]


def commit_go_size(ctx, catalogue, *, clock=None):
    """Only the go path may write this atomic profile-sized state."""
    from modops import write_json
    size = selected_size(ctx, catalogue)
    stamp = (clock or (lambda: dt.datetime.now(dt.timezone.utc)))().isoformat()
    path = Path(ctx.profile_dir) / "modops-size.json"
    write_json(path, {"schema": "modops.size.v1", "size": "smoke" if size == SMOKE else size,
                      "changed_at": stamp})
    return path


def describe_go_resize(ctx, catalogue, selected_rows, *, allow_save_loss=False):
    """Report exact changes, fail closed on incompatible saves before profile writes."""
    from modops import read_catalogue
    from modops_saverefs import newest_save_plugin_sets
    policy = size_policy(catalogue)
    before = profile_size(ctx, policy)
    if before is None:
        before = policy["size"]
    after = selected_size(ctx, catalogue)
    if before == after:
        return {"previous": before, "new": after, "enabled": [], "disabled": []}
    original = getattr(ctx, "size", None)
    previous_selected = getattr(ctx, "_size_selected", None)
    previous_higher = getattr(ctx, "_size_higher_count", None)
    try:
        ctx.size = before
        old_rows = read_catalogue(ctx)
    finally:
        ctx.size = original
        if previous_selected is not None:
            ctx._size_selected = previous_selected
        if previous_higher is not None:
            ctx._size_higher_count = previous_higher
    older = {r["name"].casefold(): r for r in old_rows}
    current = {r["name"].casefold(): r for r in selected_rows}
    enabled = [r["name"] for key, r in current.items() if key not in older]
    disabled = [r["name"] for key, r in older.items() if key not in current]
    print(f"[size] explicit resize: {before} -> {after}"
          + (" (UNVERIFIED: above the audited 1000 tier)" if size_label(after) == "UNVERIFIED" else ""))
    for name in sorted(enabled, key=str.casefold):
        print("[size] enable " + name)
    for name in sorted(disabled, key=str.casefold):
        print("[size] disable " + name)
    if after < before and disabled and not allow_save_loss:
        lost = {p.casefold() for name in disabled
                for p in older[name.casefold()].get("plugins", [])}
        used, uncertain = newest_save_plugin_sets(ctx)
        affected = sorted(lost & used)
        if affected or uncertain:
            _error(f"size {after} would disable save plugins: "
                   f"{', '.join(affected) if affected else 'unverified save headers'}; "
                   f"use go --size {after} --allow-save-loss to proceed")
    return {"previous": before, "new": after,
            "enabled": enabled, "disabled": disabled}


def tier_of(row, policy):
    return validate_tier(row.get("tier", policy["size_base"]), policy,
                         label=f"{row.get('name','entry')}.tier")


def counts(catalogue):
    policy = size_policy(catalogue)
    result = {}
    for row in catalogue.get("entries", []):
        if isinstance(row, dict) and row.get("enabled", True):
            tier = tier_of(row, policy)
            result[str(tier)] = result.get(str(tier), 0) + 1
    return dict(sorted(result.items(), key=lambda item: int(item[0])))


def sizes_json(catalogue, override=None):
    policy = size_policy(catalogue)
    size = ("smoke" if type(override) is int and override == SMOKE else
            validate_tier(override, policy, label="--size") if override is not None else policy["size"])
    tiers = counts(catalogue)
    result = {"size": size, "unit": policy["size_unit"], "max": policy["size_max"],
              "tiers": tiers, "verified_max": VERIFIED_MAX,
              "unverified": [int(t) for t in tiers if size_label(int(t)) == "UNVERIFIED"]}
    status = tier_status(catalogue)
    if status:
        result["status"] = status
    return result


TIER_STATES = ("VERIFIED", "UNVERIFIED")


def tier_status(catalogue):
    """scale.tier_status labels a tier UNVERIFIED until installed and verified."""
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    raw = scale.get("tier_status", {}) if isinstance(scale, dict) else {}
    if not isinstance(raw, dict):
        _error("scale.tier_status must be an object")
    policy = size_policy(catalogue)
    result = {}
    for key, value in raw.items():
        if not (isinstance(key, str) and key.isdecimal()) or value not in TIER_STATES:
            _error(f"scale.tier_status.{key} must be VERIFIED or UNVERIFIED")
        validate_tier(int(key), policy, label=f"scale.tier_status.{key}")
        result[str(int(key))] = value
    return dict(sorted(result.items(), key=lambda item: int(item[0])))


def assign_tier(existing, additions, row, batch, policy):
    """Fill the current unit first, then move to the next 500-mod unit.

    Legacy 1,057 base entries remain tier 1000 unchanged; the next
    automatically added entry begins tier 1500.
    """
    direct = row.get("tier", batch.get("tier"))
    if direct is not None:
        return validate_tier(direct, policy, label=f"{row.get('name','entry')}.tier")
    enabled = [entry for entry in existing + additions if entry.get("enabled", True)]
    highest = max((tier_of(entry, policy) for entry in enabled),
                  default=policy["size_base"])
    count = sum(1 for entry in enabled if tier_of(entry, policy) <= highest)
    chosen = highest if count < highest else highest + policy["size_unit"]
    return validate_tier(chosen, policy, label=f"{row.get('name','entry')}.tier")


def assign_batch_tiers(existing, batch, policy, *, baseline=(), reporter=print):
    """SU4: dependencies first, but return index-keyed results in original order."""
    rows = batch.get("entries", ())
    names = {row["name"].casefold(): i for i, row in enumerate(rows)
             if isinstance(row, dict) and isinstance(row.get("name"), str)}
    existing_by_name = {r["name"].casefold(): r for r in existing
                        if isinstance(r, dict) and isinstance(r.get("name"), str)}
    forced_base = {
        str(ref).casefold()
        for entry in existing if isinstance(entry, dict) and
        tier_of(entry, policy) == policy["size_base"]
        for key in ("requires", "patch_for")
        for ref in entry.get(key, ())
    }
    baseline_names = {
        (str(item.get("name", "")) if isinstance(item, dict) else str(item)).casefold()
        for item in baseline
    }
    order, states = [], {}
    def visit(i):
        if states.get(i) == 2:
            return
        if states.get(i) == 1:
            _error("cyclic batch dependencies prevent safe tier assignment")
        states[i] = 1
        row = rows[i]
        if isinstance(row, dict):
            for key in ("requires", "patch_for"):
                for name in row.get(key, ()):
                    child = names.get(str(name).casefold())
                    if child is not None and child != i:
                        visit(child)
        states[i] = 2
        order.append(i)
    for index in range(len(rows)):
        visit(index)
    virtual, assigned = [], {}
    explicit_high = policy["size_base"]
    for i in order:
        row = rows[i]
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        name = row["name"]
        direct = row.get("tier", batch.get("tier"))
        natural = assign_tier(existing, virtual, row, batch, policy)
        needed = []
        for field in ("requires", "patch_for"):
            for ref in row.get(field, ()):
                key = str(ref).casefold()
                if key in names and names[key] in assigned:
                    needed.append(assigned[names[key]])
                elif key in existing_by_name:
                    needed.append(tier_of(existing_by_name[key], policy))
        adjusted = max([natural] + needed)
        adjusted = validate_tier(adjusted, policy, label=name + ".tier")
        if adjusted > natural and reporter:
            reporter(f"[grow] raised tier for {name}: {natural} -> {adjusted} "
                     "(requires/patch target must exist at the same size)")
        if direct is not None and adjusted > explicit_high:
            explicit_high = adjusted
        elif direct is None and natural >= explicit_high and explicit_high > policy["size_base"]:
            if reporter:
                reporter(f"[grow] auto tier for {name} follows prior explicit "
                         f"higher tier {explicit_high}")
        if (name.casefold() in baseline_names or name.casefold() in forced_base):
            if adjusted != policy["size_base"]:
                _error(f"baseline/size-1000 dependency {name} cannot be at tier {adjusted}")
        assigned[i] = adjusted
        virtual.append({"name": name, "tier": adjusted, "enabled": True})
    return assigned


def future_size_entries(ctx, catalogue):
    """Preserve only valid, enabled higher-tier entries for later go resize."""
    import fnmatch
    import modops
    policy = size_policy(catalogue)
    chosen = selected_size(ctx, catalogue)
    keep_disabled = (getattr(ctx, "rules", {}) or {}).get("keep_disabled", [])
    future = []
    for row in catalogue.get("entries", []):
        if not isinstance(row, dict) or not row.get("enabled", True):
            continue
        if selected_entry(row, catalogue, chosen):
            continue
        name = row.get("name")
        if not isinstance(name, str):
            continue
        supported = row.get("supported_runtimes")
        if supported is not None and modops.RUNTIME not in supported:
            continue
        if row.get("min_runtime") and (
                modops.runtime_tuple(modops.RUNTIME) <
                modops.runtime_tuple(row["min_runtime"])):
            continue
        if row.get("max_runtime") and (
                modops.runtime_tuple(modops.RUNTIME) >
                modops.runtime_tuple(row["max_runtime"])):
            continue
        if any(isinstance(x, dict) and "mod_glob" in x and
               fnmatch.fnmatch(name.casefold(), x["mod_glob"].casefold())
               for x in keep_disabled):
            continue
        future.append(row)
    return future


def cumulative_rows(catalogue, size):
    policy = size_policy(catalogue)
    return [row for row in catalogue.get("entries", [])
            if isinstance(row, dict) and row.get("enabled", True)
            and selected_entry(row, catalogue, size)]


def tier_budget_table(catalogue, *, ctx=None, reporter=None, max_size=None, prepare=None):
    """Budget only requested cumulative sizes; engine limits do not scale.

    `prepare` maps each size's rows before measuring (the static audit applies go's
    in-memory texture step so requires_install sees what go sees)."""
    from modops import plugin_budget, plugin_budget_policy
    policy = size_policy(catalogue)
    budget_policy = plugin_budget_policy(catalogue)
    full_limit = budget_policy["hard_full"] - budget_policy["reserve_full"]
    light_limit = budget_policy["light"]
    tiers = sorted({int(tier) for tier in counts(catalogue)
                    if max_size is None or int(tier) <= max_size}
                   | ({max_size} if max_size not in (None, SMOKE) else set()))
    if max_size == SMOKE:
        tiers = [SMOKE]
    result = []
    for size in tiers:
        rows = cumulative_rows(catalogue, size)
        if prepare is not None:
            rows = prepare(rows)
        budget = plugin_budget(rows, ctx)
        row = {"size": size, "entries": len(rows),
               "full": budget["full"], "light": budget["light"],
               "full_limit": full_limit, "light_limit": light_limit,
               "provisional": len(budget.get("provisional_plugins", []))}
        row["over"] = row["full"] > full_limit or row["light"] > light_limit
        result.append(row)
        if reporter is not None:
            reporter(f"[size] {size}: {row['entries']} entries; "
                     f"full {row['full']}/{full_limit}, light {row['light']}/{light_limit}"
                     + (" OVER_CAPACITY" if row["over"] else "")
                     + (" UNVERIFIED" if size_label(size) == "UNVERIFIED" else ""))
    return result


def enforce_tier_budgets(catalogue, *, ctx=None, reporter=None):
    table = tier_budget_table(catalogue, ctx=ctx, reporter=reporter)
    bad = [r for r in table if r["over"]]
    if bad:
        first = bad[0]
        _error(f"size {first['size']} plugin budget exceeded: "
               f"full {first['full']}/{first['full_limit']}, "
               f"light {first['light']}/{first['light_limit']}")
    return table
