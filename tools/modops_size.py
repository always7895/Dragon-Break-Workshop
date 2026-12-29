from os.path import abspath as _op_abspath
import datetime as dt, hashlib, html, io, json, math, os, re, shutil, stat, struct, subprocess, tempfile, time, zipfile
from urllib.parse import urlsplit
from collections import Counter
from functools import lru_cache
from pathlib import Path
from modops_shared import (
    REPO_ROOT, StatMemo, _E_OSUB, _E_OV, _E_OVKTA, _E_TV, ap_d, arb_p, as_dict, atomic_replace_bytes, cf, cf_end,
    cfeq, cfin, cfk, cfnin, cfo, enable_plugin_lines, ename, enc_u, exi, extcf, fmns, fsz, g0, g2, ga, gb, gcf, gd,
    geq, gin, gis, gl, glist, gmap, gne, gno, gnum, gok, gs, gs_s, gseq, gstr, gt, gt1, gv, hash_file, ig, is_bool,
    is_dict, is_int, is_list, is_num, is_text, isd, isd_ns, isf, j0, j1, jc, jn, leq, lg, lgt, lle, llt, lne,
    load_consts, m2, mk, mkdirs, mp, nany, ncf, ndict, nfm, ng, nint, nis, nisd, nisf, nlist, nrx, nsw, ntext, nv,
    nx, og, pf, push, rbytes, read_json, read_json_dict, read_json_or, relp, rm_tree, scf, sitems, slcf, sub2, suniq,
    text_of, u32, unlink_ok, vapp, veq, vge, vget, vgt, vi, vin, vit, vl, vle, vlt, vne, vnin, vno, vp, vs, vstrip,
    wraps, write_json,
)
from hashlib import sha256 as _sha256
from json import dumps as _jdumps
from struct import unpack_from as _upf
load_consts(globals(), "size_c")
SMOKE = 0
SMOKE_FILE = REPO_ROOT / 'config/smoke-tier.json'
def _cf(names): return {n.casefold() for n in names}
def _linked(p): return p.is_symlink() or p.is_junction()
def _enabled_rows(catalogue): return [r for r in gl(catalogue, "entries") if is_dict(r) and gt1(r, "enabled")]
@lru_cache(maxsize=4)
def _smoke_file(path, mtime_ns, size):
    names = read_json(path)["entries"]
    if nlist(names) or not names or any(ntext(n) or not n for n in names) or lne(_cf(names), len(names)): raise ValueError("invalid names")
    return frozenset(_cf(names))
def smoke_names(catalogue=None):
    try:
        info = SMOKE_FILE.stat()
        names = _smoke_file(SMOKE_FILE, info.st_mtime_ns, info.st_size)
        if catalogue is not None and not names <= {gs(r, "name").casefold() for r in catalogue["entries"] if is_dict(r) and r.get("enabled",
            True)}: raise ValueError("missing or disabled smoke entry")
        return names
    except _E_OVKTA as exc: _error(f"invalid smoke tier: {exc}")
def selected_entry(entry, catalogue, size):
    return gcf(entry, "name") in smoke_names() if size == SMOKE else tier_of(entry, size_policy(catalogue)) <= size
def size_label(size): return "UNVERIFIED" if is_int(size) and size > effective_verified_max() else "AUDITED"
def parse_size(value):
    if cf(value) == "smoke": return SMOKE
    try: parsed = int(value)
    except _E_TV: parsed = SMOKE
    if parsed == SMOKE: raise ValueError("size must be smoke or an integer")
    return parsed
def _error(message):
    from modops import ModopsError
    raise ModopsError(message)
def size_policy(catalogue):
    scale = gd(as_dict(catalogue), "scale")
    if ndict(scale): _error("catalogue scale must be an object")
    policy = {k: scale.get(k, d) for k, d in (_QT100, _QT101, ("size_max", SIZE_MAX), _QT102)}
    for f, v in policy.items():
        if nint(v): _error(f"scale.{f} must be an integer")
    unit, base, maximum, size = policy.values()
    if unit != 500 or base != 1000 or maximum < base or (maximum - base) % unit: _error("scale size policy requires base 1000, unit 500 and a maximum on that ladder")
    policy.update(size_max=(maximum := min(maximum, SIZE_MAX)), size=(size := min(size, maximum)))  # lists of older versions went up to 10,000
    if not base <= size <= maximum or (size - base) % unit: _error('scale.size must be a multiple of {} between {} and {}'.format(unit, base, maximum))
    return policy
def validate_tier(tier, policy, *, label="tier"):
    if nint(tier) or not (policy["size_base"] <= tier <= policy["size_max"]) or (tier - policy["size_base"]) % policy["size_unit"]: _error(
            '{} must be one of {}, {}, ... {}'.format(label, policy['size_base'], policy['size_base'] + policy['size_unit'], policy['size_max']))
    return tier
def profile_size(ctx, policy=None):
    directory = ga(ctx, "profile_dir")
    if directory is None or nisf(path := Path(directory, "modops-size.json")): return
    try: data = read_json(path)
    except _E_OV as exc: _error('invalid profile size state {}: {}'.format(path, ename(exc)))
    if ndict(data) or gne(data, "schema", "modops.size.v1"): _error(f"invalid profile size state {path}: schema")
    return SMOKE if geq(data, "size", "smoke") else validate_tier(data.get("size"), policy or size_policy({}), label="saved profile size")
def _override(value, policy): return SMOKE if is_int(value) and value == SMOKE else validate_tier(value, policy, label="--size")
def selected_size(ctx_or_args, catalogue):
    policy = size_policy(catalogue)
    saved = profile_size(ctx_or_args, policy)
    override = ga(ctx_or_args, "size")
    cmd = ga(ctx_or_args, "command")
    base = policy["size"] if saved is None else saved
    if override is None: return base
    chosen = _override(override, policy)
    if cmd in _QT300 and chosen != base: _error('{} cannot change modlist size from {} to {}; use go --size {}'.format(cmd, base, chosen, chosen))
    return chosen
def commit_go_size(ctx, catalogue, *, clock=None):
    size = selected_size(ctx, catalogue)
    path = pf(ctx, "modops-size.json")
    write_json(path, {"schema": "modops.size.v1", "size": "smoke" if size == SMOKE else size, "changed_at": (clock or (lambda: dt.datetime.now(dt.timezone.utc)))().isoformat()})
    return path
def describe_go_resize(ctx, catalogue, selected_rows, *, allow_save_loss=False):
    from modops import read_catalogue
    import modops_saves
    from modops_vfs_engine import newest_save_plugin_sets
    policy = size_policy(catalogue)
    saved = profile_size(ctx, size_policy(catalogue))
    after = selected_size(ctx, catalogue)
    has_profile = ga(ctx, "profile_dir") is not None and isf(pf(ctx, "modlist.txt"))
    before = saved if saved is not None else (policy["size"] if has_profile else after)
    if before == after: return mk('previous new enabled disabled', before, after, [], [])
    orig = ga(ctx, "size")
    memo = {k: ga(ctx, k) for k in _QT23}
    try:
        ctx.size = before
        old_rows = read_catalogue(ctx)
    finally:
        ctx.size = orig
        for k, v in memo.items():
            if v is not None: setattr(ctx, k, v)
    older = {cfk(r, "name"): r for r in old_rows}
    current = {cfk(r, "name"): r for r in selected_rows}
    enabled = [r["name"] for k, r in current.items() if k not in older]
    disabled = [r["name"] for k, r in older.items() if k not in current]
    print('[size] explicit resize: {} -> {}'.format(before,
            after) + (f" (UNVERIFIED: above the audited {effective_verified_max()} tier)" if size_label(after) == "UNVERIFIED" else ""))
    for n in sorted(enabled, key=str.casefold): print("[size] enable " + n)
    for n in sorted(disabled, key=str.casefold): print("[size] disable " + n)
    if disabled and not allow_save_loss and modops_saves.playthrough(ctx) and (lock := resize_save_lock(old_rows, selected_rows,
            *newest_save_plugin_sets(ctx))): _error(
                    'size {} would disable save plugins: {}; use go --size {} --allow-save-loss to proceed'.format(after,
                            lock.partition(': ')[2] or 'unverified save headers', after))
    return mk('previous new enabled disabled', before, after, enabled, disabled)
def resize_save_lock(old_rows, new_rows, save_plugins, uncertain=(), *, allow_save_loss=False, has_saves=True):
    current = _cf(r["name"] for r in new_rows)
    gone = [r for r in old_rows if cfnin(r["name"], current)]
    if not gone or allow_save_loss or not has_saves: return
    lost = _cf(p for r in gone for p in gl(r, "plugins"))
    return ("QUARANTINED_SAVE_LOCK: " + jc(affected)) if (affected := sorted(lost & _cf(save_plugins))) else ("SAVE_PLUGIN_LIST_UNVERIFIED" if uncertain else None)
def load_order_master_digest(masters):
    return _sha256(enc_u(jn((m.casefold() for m in masters)))).hexdigest()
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
    raw = gd(as_dict(gd(as_dict(catalogue), "scale")), "tier_status")
    if ndict(raw): _error("scale.tier_status must be an object")
    policy = size_policy(catalogue)
    res = {}
    for key, val in raw.items():
        if not (is_text(key) and key.isdecimal()) or val not in TIER_STATES: _error(f"scale.tier_status.{key} must be VERIFIED or UNVERIFIED")
        validate_tier(int(key), policy, label=f"scale.tier_status.{key}")
        res[str(int(key))] = val
    return dict(sorted(res.items(), key=lambda i: vi(i, 0)))
def assign_tier(existing, additions, row, batch, policy):
    if (direct := row.get("tier", batch.get("tier"))) is not None: return validate_tier(direct, policy, label=f"{row.get('name', 'entry')}.tier")
    enabled = [e for e in existing + additions if gt1(e, "enabled")]
    highest = max((tier_of(e, policy) for e in enabled), default=policy["size_base"])
    count = sum(1 for e in enabled if tier_of(e, policy) <= highest)
    return validate_tier(highest if count < highest else highest + policy["size_unit"], policy, label=f"{row.get('name', 'entry')}.tier")
def assign_batch_tiers(existing, batch, policy, *, baseline=(), reporter=print):
    rows = gt(batch, "entries")
    base = policy["size_base"]
    def refs(row): return [cf(ref) for k in _QT21 for ref in gt(row, k)]
    names = {cfk(r, "name"): i for i, r in enumerate(rows) if is_dict(r) and is_text(r.get("name"))}
    existing_by_name = {cfk(r, "name"): r for r in existing if is_dict(r) and is_text(r.get("name"))}
    pinned = {ref for e in existing if is_dict(e) and tier_of(e, policy) == base for ref in refs(e)}
    pinned |= _cf(str(gs(i, "name")) if is_dict(i) else str(i) for i in baseline)
    order = []
    states = {}
    def visit(i):
        if geq(states, i, 2): return
        if geq(states, i, 1): _error("cyclic batch dependencies prevent safe tier assignment")
        states[i] = 1
        for ref in refs(rows[i]) if is_dict(rows[i]) else ():
            if (ch := names.get(ref)) is not None and ch != i: visit(ch)
        states[i] = 2
        order.append(i)
    for idx in range(len(rows)): visit(idx)
    virtual = []
    assigned = {}
    explicit_high = base
    for i in order:
        row = rows[i]
        if ndict(row) or ntext(row.get("name")): continue
        name = row["name"]
        direct = row.get("tier", batch.get("tier"))
        natural = assign_tier(existing, virtual, row, batch, policy)
        needed = [assigned[names[k]] if gin(names, k, assigned) else tier_of(existing_by_name[k], policy) for k in refs(row) if gin(names, k,
                assigned) or k in existing_by_name]
        adjusted = validate_tier(max([natural] + needed), policy, label=name + ".tier")
        if adjusted > natural and reporter: reporter(
                '[grow] raised tier for {}: {} -> {} (requires/patch target must exist at the same size)'.format(name, natural, adjusted))
        if direct is not None and adjusted > explicit_high: explicit_high = adjusted
        elif direct is None and natural >= explicit_high and explicit_high > base and reporter: reporter(
                '[grow] auto tier for {} follows prior explicit higher tier {}'.format(name, explicit_high))
        if cfin(name, pinned) and adjusted != base: _error('baseline/size-1000 dependency {} cannot be at tier {}'.format(name, adjusted))
        assigned[i] = adjusted
        ap_d(virtual, 'name tier enabled', name, adjusted, True)
    return assigned
def future_size_entries(ctx, catalogue):
    import fnmatch
    import modops
    size_policy(catalogue)
    chosen = selected_size(ctx, catalogue)
    kd = gl(getattr(ctx, "rules", {}) or {}, "keep_disabled")
    rt = modops.runtime_tuple(modops.RUNTIME)
    out = []
    for row in _enabled_rows(catalogue):
        if selected_entry(row, catalogue, chosen): continue
        name = row.get("name")
        if ntext(name) or (gok(row, "supported_runtimes") and modops.RUNTIME not in row["supported_runtimes"]): continue
        if (row.get("min_runtime") and rt < modops.runtime_tuple(row["min_runtime"])) or (row.get("max_runtime") and rt > modops.runtime_tuple(row["max_runtime"])): continue
        if any(is_dict(x) and "mod_glob" in x and fnmatch.fnmatch(name.casefold(), cfk(x, "mod_glob")) for x in kd): continue
        out.append(row)
    return out
def cumulative_rows(catalogue, size):
    if size == SMOKE:
        sn = smoke_names()
        return [r for r in _enabled_rows(catalogue) if gcf(r, "name") in sn]
    pol = size_policy(catalogue)
    return [r for r in _enabled_rows(catalogue) if tier_of(r, pol) <= size]
def _tier_memo(saved=None):
    import modops, modops_stability as st
    if saved is not None:
        for mod, name, fn in saved: setattr(mod, name, fn)
        return
    saved = [(st, n, getattr(st, n)) for n in _QT22] + [(modops, "requires_install", modops.requires_install)]
    def pk(p=None, **kw): return str(p if p is not None else nx(iter(kw.values())))
    for (mod, name, fn), key in zip(saved, ((pk, pk, pk, pk, lambda m, g, mods: (str(m), str(g), tuple(mods)), lambda c, r, **_: (id(c), gs_s(r, "name"))))):
        def once(*a, _fn=fn, _key=key, _memo={}, **kw):
            if (k := (_key(*a, **kw), tuple(sorted((x, str(y)) for x, y in kw.items())))) not in _memo: _memo[k] = _fn(*a, **kw)
            _c0 = _memo[k]
            return dict(_c0) if is_dict(_c0) else _c0  # plugin_paths callers mutate the dict they get
        setattr(mod, name, once)
    return saved
def tier_budget_table(catalogue, *, ctx=None, reporter=None, max_size=None, prepare=None):
    from modops import plugin_budget, plugin_budget_policy
    size_policy(catalogue)
    bp = plugin_budget_policy(catalogue)
    full_lim = bp["hard_full"] - bp["reserve_full"]
    light_lim = bp["light"]
    tiers = [SMOKE] if max_size == SMOKE else sorted({int(t) for t in counts(catalogue) if max_size is None or int(t) <= max_size} | ({max_size} if max_size not in (None, SMOKE) else set()))
    result = []
    saved = _tier_memo()
    try: budgets = [(sz, rows := prepare(cumulative_rows(catalogue, sz)) if prepare is not None else cumulative_rows(catalogue, sz), plugin_budget(rows, ctx)) for sz in tiers]
    finally: _tier_memo(saved)
    for sz, rows, b in budgets:
        row = mk('size entries full light full_limit light_limit provisional plugins_unscanned',
            sz, len(rows), b["full"], b["light"], full_lim, light_lim, lg(b, "provisional_plugins"),
            sum(gb(r, "plugins_unscanned") for r in rows),
        )
        row["over"] = vgt(row, "full", full_lim) or vgt(row, "light", light_lim)
        result.append(row)
        if reporter is not None: reporter('[size] {}: {} entries; full {}/{}, light {}/{}'.format(sz, row['entries'], row['full'], full_lim,
                row['light'], light_lim) + (" OVER_CAPACITY" if row["over"] else "") + (" UNVERIFIED" if size_label(sz) == "UNVERIFIED" else ""))
    return result
TIER_EXPANSION_FILE = REPO_ROOT / 'config/tier-expansion.json'
def tier_expansion_readiness(catalogue, target_tier, *, policy_path=None, evidence=None, ctx=None, budget_row=None):
    policy = size_policy(catalogue)
    validate_tier(target_tier, policy, label="target_tier")
    path = Path(policy_path or TIER_EXPANSION_FILE)
    try:
        if ndict(cfg := read_json(path)): raise ValueError("policy must be an object")
        step, raw_ver, raw_st = gv(cfg, 'max_tier_step verified_tiers staged_targets')
        raw_gates, full_cap, light_cap, ref_cap, raw_esl = gv(cfg, 'required_live_gates max_full_plugins max_light_plugins max_ref_handles esl_bias_min_pct')
        if (vne(cfg, "schema", "modops.tier-expansion.v1") or any(nint(v) or v < 1 for v in (step, full_cap, light_cap, ref_cap))
                or any(type(ls) is not list or any(nint(v) or v < 1 for v in ls) for ls in (raw_ver, raw_st)) or not raw_st
                or type(raw_gates) is not list or not raw_gates or any(type(g) is not str or not g.strip() for g in raw_gates)
                or type(raw_esl) not in (int, float) or not math.isfinite(esl_min := float(raw_esl)) or not (0.0 <= esl_min <= 100.0)):
            raise ValueError("schema, types or limits")
        verified = set(raw_ver)
        gates = list(raw_gates)
    except _E_OVKTA as exc: _error('invalid tier expansion policy {}: {}'.format(path, exc))
    if ndict(ev := {} if evidence is None else evidence): _error("tier expansion evidence must be an object")
    rows = cumulative_rows(catalogue, target_tier)
    delta = [r for r in rows if tier_of(r, policy) == target_tier]
    names = _cf(str(gs(r, "name")) for r in rows)
    missing = sorted({f"{r.get('name')} -> {t}" for r in rows for k in _QT21 for t in (gseq(r, k)) if cf(t) not in names}, key=str.casefold)
    esl = round(100.0 * sum(1 for r in delta if not (ps := gseq(r, "plugins")) or gis(r, "light") or (r.get("light") is not False and all(cf_end(str(p),
            ".esl") for p in ps))) / len(delta), 2) if delta else None
    budget = budget_row if budget_row is not None else tier_budget_table(catalogue, ctx=ctx, max_size=target_tier)[-1]
    st_map = tier_status(catalogue)
    refs = ev.get("ref_handles")
    checks = (("plugin_budget", budget["over"] or vgt(budget, "full", full_cap) or vgt(budget, "light", light_cap)), ("missing_dependencies", bool(missing)),
              ("esl_bias", esl is not None and esl < esl_min), ("ref_handles", refs is not None and (nint(refs) or refs < 0 or refs >= ref_cap)),
              ("staging", target_tier > VERIFIED_MAX
                      and (step != policy["size_unit"] or target_tier not in raw_st or any(t not in verified and gne(st_map, str(t),
                              "VERIFIED") for t in range(VERIFIED_MAX, target_tier, step)))))
    blockers = [n for n, bad in checks if bad]
    open_gates = [g for g in gates if gne(ev, g, "PASS")]
    return mk('schema target_tier status esl_bias_pct missing_dependencies open_gates blockers budget caps',
        "modops.tier-readiness.v1", target_tier, "BLOCKED" if blockers else "UNVERIFIED" if open_gates else "READY", esl, missing, open_gates,
        blockers, budget, {"full": full_cap, "light": light_cap},
    )
# Renewal: waves R0..R8, promotion receipts, scoring (constants loaded from qa-tables.json size_c).
def _journal(path, obj): atomic_replace_bytes(path, enc_u(_jdumps(obj, sort_keys=True, indent=1)), make_parents=True, durable=True)
def validate_unit(u):
    if ndict(u): return ["SCHEMA_INVALID:unit"]
    def names(v): return is_list(v) and all(is_text(x) and x for x in v)
    _c0 = u.get
    ok = mk('schema unit_id tier wave_index replaces_mods adds_entries save_safe rollback_snapshot_required',
        geq(u, "schema", RENEWAL_SCHEMA), is_text(_c0("unit_id")) and bool(_UNIT_ID.fullmatch(u["unit_id"])),
        is_int(_c0("tier")) and vge(u, "tier", 1000) and u["tier"] % TIER_STEP == 0,
        is_int(_c0("wave_index")) and 1 <= u["wave_index"] <= MAX_WAVES_PER_TIER, names(_c0("replaces_mods")), is_list(_c0("adds_entries")),
        is_bool(_c0("save_safe")), gis(u, "rollback_snapshot_required"),
    )
    return [f"SCHEMA_INVALID:{k}" for k in UNIT_KEYS if nv(ok, k)] + [f"SCHEMA_UNKNOWN_KEY:{k}" for k in sorted(set(u) - set(UNIT_KEYS))]
def validate_waves(units):
    errors = [f"{u.get('unit_id', '?') if is_dict(u) else '?'}:{e}" for u in units for e in validate_unit(u)]
    good = [u for u in units if not validate_unit(u)]
    ids = Counter(u["unit_id"] for u in good)
    waves = Counter((u["tier"], u["wave_index"]) for u in good)
    return errors + [f"DUPLICATE_UNIT:{k}" for k, n in ids.items() if n > 1] + ['DUPLICATE_WAVE:{}:{}'.format(t, w) for (t, w), n in waves.items() if n > 1]
def tree_digest(root):
    root, h = Path(root), _sha256()
    for p in sorted(root.rglob("*"), key=lambda q: relp(q, root)):
        if _linked(p): raise ValueError(f"STORE_LINK_REFUSED: {p}")
        if isf(p) and p.stat().st_nlink > 1: raise ValueError(f"STORE_HARDLINK_REFUSED: {p}")
        if isf(p): h.update(enc_u(relp(p, root)) + b"\0" + bytes.fromhex(hash_file(p)))
    return h.hexdigest()
def safe_extract(archive, dest, *, max_bytes=MAX_ARCHIVE_BYTES, max_files=MAX_ARCHIVE_FILES):
    (dest := Path(dest)).mkdir(parents=True)
    root = dest.resolve()
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if lgt(infos, max_files) or (written := sum(i.file_size for i in infos)) > max_bytes: raise ValueError("ARCHIVE_CAP_EXCEEDED")
            for info in infos:
                parts = [x for x in info.filename.replace("\\", "/").split("/") if x not in _QT20]
                out = root.joinpath(*parts).resolve()
                if info.filename[:1] in "/\\" or any(":" in x for x in parts) or not parts or stat.S_ISLNK(info.external_attr >> 16) or not out.is_relative_to(root): raise ValueError(f"ARCHIVE_MEMBER_REFUSED: {info.filename!r}")
                if isd(info): mkdirs(out)
                else:
                    mkdirs(out.parent)
                    with zf.open(info) as src, open(out, "xb") as dst: shutil.copyfileobj(src, dst)  # "x": a duplicate member never overwrites
    except BaseException:
        rm_tree(dest)
        raise
    return {"files": len(infos), "bytes": written}
def save_lock_check(save_masters, new_plugins, *, allow_save_loss=False):
    if save_masters is None: return {"status": "SAVE_PLUGIN_LIST_UNVERIFIED", "missing": None, "load_order_master_digest": None}
    keep = _cf(new_plugins)
    missing = [p for p in save_masters if cfnin(p, keep)]
    return {"status": "QUARANTINED_SAVE_LOCK" if missing and not allow_save_loss else "PASS", "missing": missing, "load_order_master_digest": load_order_master_digest(save_masters)}
def plugin_facts(data):
    try:
        if data[:4] != b"TES4": raise ValueError("PLUGIN_NOT_TES4")
        flags = u32(data, 8)
        pos = 24 + u32(data, 4)
        ids = set()
        while pos < len(data):
            size = u32(data, pos + 4)
            if data[pos:pos + 4] == b"GRUP": pos += 24
            else:
                ids.add(u32(data, pos + 12))
                pos += 24 + size
    except struct.error: raise ValueError("PLUGIN_TRUNCATED") from None
    if pos != len(data): raise ValueError("PLUGIN_TRUNCATED")
    return bool(flags & ESL_FLAG), frozenset(ids)
def own_records(data):
    from modops_vfs_engine import read_tes4
    light, ids = plugin_facts(data)
    masters = vl(read_tes4(io.BytesIO(data), len(data)), "masters")
    return light, frozenset(i & 0xFFFFFF for i in ids if i >> 24 >= masters)
def plugin_invariance_gate(before, after, *, save_mode):
    if save_mode not in SAVE_MODES: return {"status": "SAVE_MODE_INVALID", "changed": None}
    old, new = ({k.casefold(): v for k, v in d.items()} for d in (before, after))
    def kept(was, now): return veq(was, 0, now[0]) and vle(was, 1, now[1])
    try: changed = sorted(n for n in old if n not in new or vne(old, n, new[n]) and not kept(own_records(old[n]), own_records(new[n])))
    except ValueError as exc: return {"status": "PLUGIN_UNREADABLE", "changed": None, "reason": str(exc)}
    return {"status": "BLOCKED_ACTIVE_SAVE", "changed": changed} if changed and save_mode == "active_save" else {"status": "PASS", "changed": changed,
        "requires": save_mode if changed else None}
def snapshot_profile(profile_dir, overwrite_dir, snap_root, unit_id):
    final = Path(snap_root, unit_id)
    tmp = Path(snap_root, f".incoming-{unit_id}")
    manifest = {}
    if exi(final): raise FileExistsError(f"SNAPSHOT_EXISTS: {final}")
    rm_tree(tmp)
    tmp.mkdir(parents=True)
    for name in SNAPSHOT_FILES:
        if isf(src := Path(profile_dir, name)): shutil.copy2(src, tmp / name)
        manifest[name] = hash_file(tmp / name) if isf(src) else None
    if isd(overwrite_dir): shutil.copytree(overwrite_dir, tmp / "overwrite", symlinks=True)
    manifest["overwrite"] = tree_digest(tmp / "overwrite") if isd(tmp / "overwrite") else None
    _journal(tmp / "manifest.json", {"schema": "modops.renewal-snapshot.v1", "files": manifest})
    os.replace(tmp, final)
    return str(final)
def restore_profile_snapshot(snapshot, profile_dir, overwrite_dir):
    snap = Path(snapshot)
    files = doc.get("files") if is_dict(doc := read_json_or(snap / "manifest.json")) else None
    real = {n: hash_file(snap / n) if isf(snap / n) else None for n in SNAPSHOT_FILES}
    _c0 = snap / "overwrite"
    real["overwrite"] = tree_digest(_c0) if isd(_c0) else None
    if files != real: raise RuntimeError(f"SNAPSHOT_CORRUPT: {snap}")  # a missing key must never read as "delete it"
    stage = overwrite_dir and Path(overwrite_dir).with_name(Path(overwrite_dir).name + ".restore")  # None: newer files in overwrite stay
    if stage: _rmtree(stage)
    if stage and real["overwrite"]: shutil.copytree(_c0, stage)  # staged first
    for name in SNAPSHOT_FILES:
        dest = Path(profile_dir, name)
        tmp = Path(profile_dir, name + ".restore")
        for p in (q for q in (dest, tmp) if exi(q)): p.chmod(0o666)  # Windows never replaces a read-only file
        if real[name]:
            shutil.copy2(snap / name, tmp)
            os.replace(tmp, dest)
        else: unlink_ok(dest)
    if stage: _rmtree(overwrite_dir)
    if stage and real["overwrite"]: os.replace(stage, overwrite_dir)
def _quarantine(state_dir, rec, reason):
    path = Path(state_dir, QUARANTINE_FILE)
    doc = read_json_or(path) if exi(path) else {"schema": QUARANTINE_SCHEMA, "units": []}
    if ndict(doc) or gne(doc, "schema", QUARANTINE_SCHEMA): raise RuntimeError(f"QUARANTINE_FILE_CORRUPT: {path}")
    vapp(doc, "units", {k: rec.get(k) for k in _QT19} | {"reason": reason})
    _journal(path, doc)
    return {"status": "QUARANTINED", "reason": reason, "unit_id": rec.get("unit_id")}
def run_renewal_unit(unit, stages, state_dir, *, save_masters, new_plugins, snapshot, invariance, allow_save_loss=False):
    if errors := validate_unit(unit): return {"status": "SCHEMA_INVALID", "errors": errors}
    if exi(journal := Path(state_dir, f"renewal-{unit['unit_id']}.journal.json")): raise RuntimeError(f"RENEWAL_JOURNAL_PENDING: {journal}")
    rec = mk('schema stage attempt done', JOURNAL_SCHEMA, "R0", 0, []) | {k: unit[k] for k in _QT18}
    if vne(lock := save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss), "status", "PASS"): return _quarantine(state_dir, rec,
            lock["status"])
    try: rec["snapshot"] = snapshot()
    except _E_OV as exc: return _quarantine(state_dir, rec, f"SNAPSHOT_FAILED:{ename(exc)}")
    rec["lock"], i = lock["load_order_master_digest"], 0
    while i < len(STAGES):
        stage = rec["stage"] = STAGES[i]
        _journal(journal, rec)
        block = None
        if stage == "R7" and vne(save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss), "load_order_master_digest",
                rec["lock"]): block = "SAVE_LOCK_DRIFT"
        elif stage == "R7" and gne(inv := invariance() or {}, "status", "PASS"): block = f"PLUGIN_INVARIANCE_{inv.get('status')}"
        try: ok, err = not block and stages[stage]() is True, ""
        except Exception as exc: ok, err = False, ':{}: {}'.format(ename(exc), exc)  # any stage error rolls the unit back
        if ok:
            vapp(rec, "done", stage)
            i += 1
        elif not block and stage in RETRYABLE and vlt(rec, "attempt", MAX_WAVE_RETRIES): rec["attempt"], rec["done"], i = rec["attempt"] + 1, rec["done"][:2], 2
        else:
            stages["rollback"](dict(rec))
            journal.unlink()
            return _quarantine(state_dir, rec, block or f"{stage}_FAILED{err}")
    journal.unlink()
    return {"status": "PROMOTED", "unit_id": unit["unit_id"], "attempts": rec["attempt"] + 1}
def reconcile_renewal_journals(state_dir, rollback):
    out = []
    for journal in sorted(Path(state_dir).glob("renewal-*.journal.json")):
        if ndict(rec := read_json_or(journal)) or gne(rec, "schema", JOURNAL_SCHEMA): raise RuntimeError(f"RENEWAL_JOURNAL_CORRUPT: {journal}")
        if "R7" in gt(rec, "done"):  # promoted: only its working files were left
            _c0 = rec['unit_id']
            for p in (*Path(state_dir).glob(f"renew-{_c0}-*"),
                    *(Path(state_dir, '.{}-{}.json'.format(k, _c0)) for k in _QT1003)): _rmtree(p) if isd(p) else unlink_ok(p)
            out.append({"status": "PROMOTED", "unit_id": _c0})
        else:
            rollback(rec)
            out.append(_quarantine(state_dir, rec, f"INTERRUPTED_AT_{rec.get('stage')}"))
        journal.unlink()
    return out
def _num(v): return is_num(v) and nis(v, bool)
def _eq(r, **want): return all(type(r.get(k)) is type(v) and geq(r, k, v) for k, v in want.items())
def _le(r, **cap): return all(_num(r.get(k)) and vle(r, k, v) for k, v in cap.items())
def _ge(r, **floor): return all(_num(r.get(k)) and vge(r, k, v) for k, v in floor.items())
def _world_ok(r): return _eq(r, schema="modops.worldqa.v5", status="PASS", crashed=False) and _eq(gmap(r, "save_check"), status="PASS")
def _c1_ok(r):  # a C1 FG rollback passes on its FG-off winner
    fg_ok = gno(r, "fg_ab") or _eq(r, fg_rollback=True, selected_fg=False) or _le(r["fg_ab"], worst=1.25)
    vistas = as_dict(r.get("vistas"))
    return _eq(r, schema="modops.c1.v1") and fg_ok and all(_ge(gmap(vistas, v), median_fps=30.0, p1_low_fps=30.0) for v in _QT17)
def _cap_ok(r, rd):
    prov = r["provisional"] if "provisional" in r else len(sub2(r, "budget_measurement", "provisional_plugins"))
    handles = r["reference_handles"] if "reference_handles" in r else rd("modops-refcount.json").get("spec_count")
    return _eq(r, schema="modops.capacity.v1", over_capacity=False) and prov == 0 and _le(r.get("counts", r), full=244, light=3800) and _le({"h": handles}, h=799_999)
def _plugins_ok(r, rd):
    if "deleted_records" in r: return _eq(r, unresolved_formids=0, deleted_records="GATE_OK") and gin(r, "status", _QT16)
    dr = rd("modops-deleted-records.json")
    return gin(r, "status", _QT16) and gin(dr, "status", _QT15) and geq(dr, "unresolved_form_ids", {})
RECEIPT_GATES = (  # gate(receipt, rd): rd(name) reads a sibling receipt ({} if absent); real receipts nest counts and keep facts in sibling files
    ("P-1", "modops-capacity.json", _cap_ok),
    ("P-1", "modops-plugincheck.json", _plugins_ok),
    ("P-2", "modops-verify.json", lambda r, rd: gin(r, "schema", _QT14)
     and _eq(r, result="VERIFY_PASS", game_closed=True, profile_restored=True) and (_eq(r, launch_attempts=1) or _eq(r, launch_attempts=2) and geq(gmap(r,
         "retry"), "reason", "KDATALOADED_STALL"))),
    ("P-2", "modops-done.json", lambda r, rd: _eq(r, schema="modops.done.v1", status="DONE")
     and (r["open_rows"] if "open_rows" in r else [x for x in r["rows"] if vne(x, "status", "DONE")]) == [] and gis(rd("modops-finalscan.json"), "ok")),
    ("P-3", "modops-c1.json", lambda r, rd: _c1_ok(r) and r.get("status", "PASS") == "PASS"),
    ("P-3", "modops-readback.json", lambda r, rd: _eq(r, status="PASS") and r.get("differences", r.get("unexpected_overwrite")) == []),
    ("P-4", "modops-world.json", lambda r, rd: _world_ok(r)))
def verify_tier_promotion_receipts(profile_dir, target_tier, *, verified_max, catalogue_sha256):
    failed = [] if is_int(target_tier) and is_int(verified_max) and target_tier > verified_max and (
            target_tier - verified_max) % TIER_STEP == 0 else ["TIER_STEP"]  # receipts at size == target_tier: one cycle at the real size promotes directly
    failed += [] if is_text(catalogue_sha256) and _HEX64.fullmatch(catalogue_sha256) else ["CATALOGUE_SHA256"]
    def rd(name): return read_json_dict(Path(profile_dir, name))
    for pid, name, ok in RECEIPT_GATES:
        r = read_json_or(Path(profile_dir, name))
        try: good = (is_dict(r) and (r["size"] if "size" in r else rd("modops-size.json").get("size")) == target_tier
                     and r.get("catalogue_sha256", catalogue_sha256) == catalogue_sha256 and ok(r, rd) is True)
        except (AttributeError, KeyError, TypeError): good = False
        failed += [] if good else [f"{pid}:{name}"]
    return {"status": "FAIL" if failed else "PASS", "failed": failed, "verified_max": verified_max if failed else target_tier}
# points: quality tier 0..3, CHT coverage 0..1, ESL, supersedes current, per defect, per full (non-ESL) plugin slot
def gate(cand, runtime=RUNTIME):
    return "BLOCKED_RUNTIME_INCOMPAT" if cand.get("dll") and runtime not in gt(cand,
            "runtimes") else (None if gis(cand, "pin_verified") and cand.get("contents_known") is not False else "BLOCKED_UNVERIFIED_SOURCE")
def score(cand, current_id=None):
    quality = min(3, max(0, int(g0(cand, "quality_tier"))))
    cht = min(1.0, max(0.0, float(cand.get("cht_coverage", 0.0))))
    return (W_QUALITY * quality + round(W_CHT * cht) + W_ESL * gb(cand, "esl") + W_SUPERSEDE * (current_id in gt(cand, "supersedes"))
            + W_DEFECT * int(g0(cand, "known_defects")) + W_SLOT * int(g0(cand, "full_slots")))
def rank(cand, current_id=None): return score(cand, current_id), max(3, int(gnum(cand, "quality_tier")))  # tiers above the score cap break ties
@lru_cache(maxsize=4096)
def _stems(text): return frozenset(w.rstrip("s") for w in _QR105.findall(cfo(text)))
@lru_cache(maxsize=4096)
def subject(name): return (toks := _stems(name)) - _GENERIC or toks - {"old", "new"}  # an all-generic name keeps its own words
def content_class(name): return {w.casefold().rstrip("s") for w in _CLASS.findall(text_of(name))}  # sex, race and body
def same_subject(old, name, summary=""):  # bidirectional subject overlap; an add-on succeeds nothing
    addon = _QR106.search('{} {} {}'.format(old, name, summary))
    o = subject(old)
    n = _stems(name)
    ns = subject(name)
    return bool(not addon and content_class(old) == content_class(name) and o & n and 2 * len(o & (n | _stems(summary))) > len(o) and (o <= _GENERIC or 2 * len(o & ns) > len(ns)))
def res_fits(tex, old_name, new_text):  # never above the host's tier, nor below what it already holds
    def tier(s): return max((int(k or int(px) // 1024) for k, px in _RES.findall(text_of(s))), default=0)
    cap = _QT1004.get(tex, 8)
    cur = tier(old_name)
    nxt = tier(new_text)
    return (not nxt or nxt <= cap) and not (cur <= cap and 0 < nxt < cur)
def repick(entries, files, contents, tier):
    from modops_add import FOREIGN, MAIN, foreign, manifest_paths
    from modops_sources import _ADDON_MAIN, wrong_build
    entries = [e for e in entries if e.get("kind", "nexus") == "nexus"]
    cap = _QT1005.get(tier, 4)
    picks = {}
    taken = {(e.get("modid"), e.get("fileid")) for e in entries}
    single = {m for m, n in Counter(e.get("modid") for e in entries).items() if n == 1}
    def parse(f):  # (resolution, words with SE/AE and part)
        name = html.unescape(text_of(f.get("name")))
        words = _QR107.findall(re.sub(r"(?i)\bv?\d+(?:[._]\d+)+\w*", " ", _RES.sub(" ", name)).casefold())
        return max((int(k or int(px) // 1024) for k, px in _RES.findall(name)), default=0), {*words} - _EDITION
    def plain(f): return {w for w in parse(f)[1] if nfm(FOREIGN, w)}
    def is_main(f): return gs_s(f, "category").upper() in MAIN
    def is_part(f): return _QR108.search(gs_s(f, "name"))
    def add(e, f, code, purpose, gain):
        picks.setdefault((e["modid"], f["fileId"]),
                {"name": e["name"], "modid": e["modid"], "old_fileid": e["fileid"],
                        **mk('fileid file_name file_version size_bytes', f["fileId"], f["name"], f.get("version"),
                                f.get("sizeInBytes")), "code": code, "kind": "repick" if code == "LOWRES" else "fix", "purpose": purpose, "gain": gain})
    for e in entries:
        cur = nx((f for f in gseq(files, e.get("modid")) if geq(f, "fileId", e.get("fileid"))))
        if cur is None: continue
        (res, words), name, old = parse(cur), gs_s(cur, "name"), gs_s(cur, "category").upper() in _QT13
        mains = [f for f in files[e["modid"]] if is_main(f) and (e["modid"], f["fileId"]) not in taken and foreign(f.get("name")) <= foreign(name) and wrong_build(f) <= wrong_build(cur)]  # what every file says tells nothing
        cur_sz = int(cur.get("sizeInBytes") or e.get("size_bytes") or 0)
        eff_r = lambda f, r: (
            3 if tier == "4K" and res in _QT109 and r == 0
            and cur_sz > 0 and int(gnum(f, "sizeInBytes")) >= 1.25 * cur_sz else r
        )
        same = [(er, int(gnum(f, "date")), f) for f in mains for r, w in [parse(f)] for er in [eff_r(f, r)] if w == words and res <= er <= max(cap, res)]
        top = [t for t in same if (vgt(t, 1, int(gnum(cur, "date"))) if old else t[0] > res > 0) and (not res or veq(t, 0, max(t[0] for t in same)))]
        if lgt(top, 1): top = [t for t in top if _RES.findall(gs_s(t[2], "name")) == _RES.findall(name)]
        twin = [f for f in mains if plain(f) == plain(cur) and (foreign(f.get("name")) < foreign(name) or wrong_build(f) < wrong_build(cur))]
        if leq(twin, 1): add(e, twin[0], *(("FOREIGN", f"取代外語版檔案「{name}」", 80) if foreign(name) else ("WRONG_BUILD", f"目前的「{name}」是給其他遊戲版本用的", 95)))
        elif leq(top, 1):  # two are a choice
            if old: add(e, sub2(top, 0, 2), "OUTDATED", f"目前的檔案 {gstr(cur, 'version')} 已被作者標示為舊版", 10)
            elif ng(e, "variants"):
                top_k = 4 if sub2(top, 0, 0) == 3 else sub2(top, 0, 0)
                add(e, sub2(top, 0, 2), "LOWRES", '提高材質解析度：{}K → {}K'.format(res, top_k), top_k / res)
        elif vin(e, "modid", single) and _ADDON_MAIN.search(name) and nrx(_QR110, name) and nrx(_ADDON_MAIN, e["name"]):
            whole = [f for f in mains if is_part(f)] if is_part(cur) else [f for f in mains if nrx(_ADDON_MAIN, gs_s(f, "name"))]
            for f in whole if is_part(cur) or leq(whole, 1) else (): add(e, f, "ADDON_ONLY", f"目前只裝了附加檔「{name}」，缺少這個主檔", 90)
    known = contents([(p["modid"], fid) for p in picks.values() for fid in dict.fromkeys((p["old_fileid"], p["fileid"]))]) if picks else {}
    plugins = {fid: paths and manifest_paths(paths)["plugins"] for fid, paths in known.items()}  # []: a file without plugins
    def fits(p):  # a page not asked to the end comes back next time
        old, new = (plugins.get(p[k], "?") for k in _QT12)
        return "?" not in (old,
                new) and (veq(p, "code", "ADDON_ONLY") or None in (old, new) or _cf(old) == _cf(new) or veq(p, "code", "OUTDATED") and _cf(old) < _cf(new))
    for p in (out := [p for p in picks.values() if fits(p)]):
        old = plugins[p["old_fileid"]]
        new = plugins[p["fileid"]]
        p.update(plugins=new if veq(p, "code", "ADDON_ONLY") or old is not None else None,
                added=[n for n in new or () if cfnin(n, _cf(new if old is None else old))])
    return out
def classify_unavailable(entry):
    keys = {str(k): v.get("fileid") if is_dict(v) else v for k, v in (gmap(entry, "variants")).items()}
    tags = [tuple(_RES.findall(k)) for k in keys]
    if llt(set(keys.values()), 2): return "SINGLE_FILE"
    return ("CONTENT_CHOICE" if llt(set(tags), len(tags)) else "UNKNOWN_RESOLUTION") if (any(tags)) else ("UNKNOWN_RESOLUTION" if _QR111.search(j1(keys)) else "CONTENT_CHOICE")
def dir_matches_cand(d, c):  # an nx-* peer reuses a folder only with the same Nexus id
    if nisd(d): return False
    if nsw(text_of(c.get("id")), "nx-") or nint(mid := c.get("modid")): return True
    meta = meta_ids(d)
    rec = read_json_or(d / ".modops-install.json") or {}
    rm, rf = (rec.get(k) or meta.get(k) for k in _QT11)
    return rm == mid and (not (fid := c.get("fileid")) or rf == fid)
def stale_round(rows, old, path):  # earlier finds first, then every category in turn, longest unchecked first
    doc = path and read_json_or(path) or {}
    seen = Counter()
    now = int(time.time())
    scan = gd(doc, "checked")
    found = gt(doc, "found")
    order = sorted((t for t in rows if vin(t[1], "modid", found) or now - g0(scan, str(sub2(t, 1, "modid"))) > PAGE_FRESH),
            key=lambda t: (not old(t[1]), g0(scan, str(sub2(t, 1, "modid"))), t[0]))
    return [t for _, t in sorted(((vnin(t[1], "modid", found) and (seen.update([t[2]]) or seen[t[2]]), t) for t in order), key=ig(0))][:STALE_PER_RUN]
def pin_nexus_md5(slots, cached, **net):  # Nexus must map the md5 to the same file: a .meta proves nothing
    from modops_sources import _batched
    todo = [(c, hash_file(p, "md5")) for s in slots.values() for c in s["candidates"] if vne(c, "id",
            s["current"]) and c.get("fileid") and not (c.get("sha256") or c.get("md5")) and (p := cached(c.get("modid"), c["fileid"]))]
    hits = _batched([*{d for _, d in todo}], None, lambda j, d: f'h{j}:fileHash(md5:"{d}"){{gameId modFile{{modId fileId}}}}', lambda res, j: glist(res,
        f"h{j}"), key=str, **net)
    for c, d in todo:
        if any((gs_s(h, "gameId"), gs_s(f, "modId"), gs_s(f, "fileId")) == ("1704", vs(c, "modid"), vs(c, "fileid")) for h in gt(hits,
                d) if (f := h.get("modFile"))): c["md5"] = d
def score_slot_candidates(slot, runtime=RUNTIME):
    rows = [mk('id score rank gate save_safe', c["id"], score(c, slot.get("current")), rank(c, slot.get("current")), gate(c, runtime), gis(c,
            "save_safe")) for c in slot["candidates"]]
    if lne({r["id"] for r in rows}, len(rows)): raise ValueError("duplicate candidate id in slot")
    return sorted(rows, key=lambda r: (*(-x for x in r["rank"]), r["id"]))
def soft_dependencies(files):
    from modops_vfs_engine import pex_strings
    refs = {}
    for path, data in sitems(files):
        if (key := slcf(str(path))).endswith(".pex"):
            strings = pex_strings(data)
            names = [x for x in strings if PLUGIN_NAME.fullmatch(x.encode("cp1252", "replace"))] if any(cfeq(x, "getformfromfile") for x in strings) else []
        elif key.startswith("skse/plugins/"): names = [m.decode("cp1252") for m in PLUGIN_NAME.findall(data)]
        else: continue
        for name in {scf(n) for n in names}: push(refs, name, str(path))
    return refs
def _swap_blocker(slot, cur, best, cands, soft_refs):
    def plugs(cid): return _cf(gt(gd(cands, cid), "plugins"))
    old = plugs(cur and cur["id"])
    new = plugs(best["id"])
    if any(og(soft_refs, p) for p in old - new): return "SUPERSESSION_ORPHANED_PATCHES"
    if old and old == new: return  # drop-in: no master leaves the save, and R7 still compares the FormIDs
    return ("RENEWAL_REQUIRES_NEW_GAME") if ((locked := gt1(slot, "save_locked") and cur is not None) and (old or new)) else ("BLOCKED_SAVE_LOCK" if locked and nv(best, "save_safe") else None)
def plan_slot_renewals(slots, runtime=RUNTIME, soft_refs=None):
    def keys(slot, cid):
        c = next((c for c in slot["candidates"] if veq(c, "id", cid)), {})
        return {cid, f"m:{c.get('modid') or cid}", f"r:{cf(c.get('repo') or cid)}"}
    plan, held = {}, {n: keys(s, s.get("current")) for n, s in slots.items()}  # each slot's current mod, then also its pick
    for name in sorted(slots):
        slot = slots[name]
        ranked = score_slot_candidates(slots[name], runtime)
        cmap = {c["id"]: c for c in slot["candidates"]}
        cur = nx((r for r in ranked if veq(r, "id", slot.get("current"))))
        bar = cur["rank"] if cur and vno(cur, "gate") else (-math.inf,)
        top = nx((r for r in ranked if r is not cur))
        taken = set().union(*(k for n, k in held.items() if n != name))
        free = [r for r in ranked if r is not cur and not keys(slot, r["id"]) & taken]
        if (best := nx((r for r in free if vno(r, "gate")))) and vgt(best, "rank", bar):
            decision = _swap_blocker(slot, cur, best, cmap, soft_refs) or "UPGRADE_REPLACE"
            pick = best
        elif top and top["gate"] and vgt(top, "rank", bar) and top in free: decision, pick = top["gate"], top
        elif cur and cur["gate"]: decision, pick = cur["gate"], cur
        else: decision, pick = "KEEP_CURRENT", cur
        plan[name] = mk('decision id score current', decision, pick and pick["id"], pick and pick["score"], slot.get("current"))
        if decision == "UPGRADE_REPLACE":
            held[name] |= keys(slot, pick["id"])
            plan[name]["invalidate_before_wave"] = list(PRE_WAVE_INVALIDATE)
    return plan
def _tier_policy(policy_path=None):
    return read_json_dict(Path(policy_path or TIER_EXPANSION_FILE))
def effective_verified_max(policy_path=None):
    vt = _tier_policy(policy_path).get("verified_tiers")
    return max((v for v in (vt if is_list(vt) else ()) if is_int(v)), default=VERIFIED_MAX)
def scale_ceiling_report(ctx, catalogue=None, *, policy_path=None, compact_audit=None, live_capacity=None):
    cat = catalogue if catalogue is not None else read_json(ctx.catalogue)
    prof = ga(ctx, "profile_dir")
    pol = size_policy(cat)
    tp = _tier_policy(policy_path)
    def pos(v): return v if is_int(v) and v > 0 else None
    def as_dict(v): return v if is_dict(v) else {}
    def rd(name): return as_dict(read_json_or(Path(prof, name))) if prof else {}
    unit, base, top = gv(pol, 'size_unit size_base size_max')
    cur = profile_size(ctx, pol) or pol["size"]
    b = tier_budget_table(cat, ctx=ctx, max_size=cur)[-1]
    full_cap, light_cap, ref_cap = (pos(tp.get(k)) or d for k, d in _QT10)
    mods = max(1, b["entries"])
    esl = float(v) if type(v := tp.get("esl_bias_min_pct")) in (int, float) else 90.0
    lc = as_dict(live_capacity if live_capacity is not None else rd("modops-capacity.json").get("counts"))
    def live(k, v): return max(v or 0, x) if (x := pos(lc.get(k))) else v
    full = live("full", b["full"])
    light = live("light", b["light"])
    freed = pos(og(compact_audit, "potential_slots_freed")) or 0  # compacting moves a full plugin into a light slot
    refs = live("ref_handles", pos(rd("modops-refcount.json").get("spec_count")))
    rpm = refs / mods if refs else None
    ref_max = int((ref_cap - 1) / rpm) if rpm else None  # strictly below the RefHandle cap
    hcap = pos(g2(rd("modops-hardware-report.json"), "recommendations", "recommended_max_tier"))  # a cap below the base still binds
    hist = math.ceil(unit * full / mods)
    cap_step = math.ceil(unit * max(0.0, 100.0 - esl) / 100.0)
    full_step = min(hist, cap_step) or (max(1, round(unit * (1.0 - esl / 100.0))) if esl < 100.0 else 0)
    light_step = math.ceil(unit * light / mods) + max(0, hist - cap_step)  # full plugins past the cap must go light
    def per(free, step): return -1 if free < 0 else free // step if step else None
    steps = mk('size_max full_plugins light_plugins ref_handles hardware',
        (top - cur) // unit, per((full_cap - full + freed), full_step), per((light_cap - light - freed), light_step),
        (ref_max - max(cur, mods)) // unit if ref_max is not None else None, (hcap - cur) // unit if hcap is not None else None,
    )
    binding = min((k for k, v in steps.items() if v is not None), key=lambda k: steps[k])
    safe = min(top, max(base, cur + unit * steps[binding]))  # negative steps: the list is already past that ceiling
    safe = min(safe, hcap) if hcap is not None else safe
    hrep = rd("modops-hardware-report.json")
    hw_ceil = hardware_ceiling_check(hrep, current_mods=mods, target_mods=cur, full_plugins=full, light_plugins=light, ref_handles=refs,
                                     full_cap=full_cap, light_cap=light_cap, ref_cap=ref_cap) if hrep else None
    return (
        mk('schema current_tier effective_verified_max next_tier size_max entries full full_cap full_headroom light light_cap '
            'light_headroom compactable_full_slots_freed ref_handles ref_handles_cap ref_handles_headroom refs_per_mod ref_handle_max_mods '
                'hardware_recommended_max_tier hardware_ceiling steps_left binding_limit safe_auto_max_tier', "modops.scale-ceiling.v1", cur,
                    effective_verified_max(policy_path), cur + unit if cur < top else None, top, b["entries"], full, full_cap, full_cap - full, light,
                        light_cap, light_cap - light, freed, refs, ref_cap, ref_cap - refs if refs else None, round(rpm, 2) if rpm else None, ref_max,
                        hcap, hw_ceil, steps, binding, safe)
    )
_TAX_MEMO = StatMemo(16, copy_on_return=False)
def _compile_tax(doc):
    subs = tuple((s["category"], s["id"], re.compile(s["pattern"], re.I), int(s.get("min_target", 5))) for s in gseq(doc, "subcategory_taxonomy"))
    by_cat = {}
    for row in subs: push(by_cat, row[0], row)
    return subs, by_cat, gmap(doc, "category_quotas")
def _taxonomy_compiled(cfg=None):
    if is_dict(cfg) and cfg.get("subcategory_taxonomy"): return _compile_tax(cfg)
    from modops_sources import RENEWAL_SLOTS_FILE, _slots_cfg
    return _TAX_MEMO.get_or_compute(Path(RENEWAL_SLOTS_FILE), lambda p: _compile_tax(_slots_cfg(p)))
def _classify_sub(entry, subs, by_cat, entry_category):
    if not subs: return _QT112
    try: raw_cat = entry_category(entry)
    except ValueError: raw_cat = "Core"
    text = '{} {} {} {}'.format(gstr(entry, 'name'), gstr(entry, 'file_name'), gstr(entry, 'why'), gstr(entry, 'summary'))
    if in_cat := by_cat.get(raw_cat):
        for _, sid, pat, _ in in_cat:
            if pat.search(text): return raw_cat, sid
        pfx = raw_cat.split(" ", 1)[0]
        return raw_cat, f"{pfx}.other" if pfx.isdigit() else "core.other"
    if raw_cat in _QT9: return _QT113
    for cat, sid, pat, _ in subs:
        if pat.search(text): return cat, sid
    return _QT114
def classify_subcategory(entry, cfg=None):
    from modops_sort import entry_category
    subs, by_cat, _ = _taxonomy_compiled(cfg)
    return _classify_sub(entry, subs, by_cat, entry_category)
def audit_taxonomy_balance(entries, cfg=None):
    from modops_sort import entry_category
    subs, by_cat, quotas = _taxonomy_compiled(cfg)
    on = [e for e in entries if is_dict(e) and gt1(e, "enabled") and ng(e, "profile_disabled")]
    cats = dict.fromkeys(quotas, 0)
    sc = {row[1]: 0 for row in subs}
    for e in on:
        c, sid = _classify_sub(e, subs, by_cat, entry_category)
        if c: cats[c] = g0(cats, c) + 1
        if sid: sc[sid] = g0(sc, sid) + 1
    tot = len(on) or 1
    shares = {c: round(n / tot, 4) for c, n in cats.items()}
    over = {c: {"share": shares[c], "max_share": q["max_share"]} for c, q in quotas.items() if g0(shares, c) > q["max_share"]}
    under = {c: {"share": g0(shares, c), "min_share": q["min_share"]} for c, q in quotas.items() if g0(shares, c) < q["min_share"]}
    missing = [row[1] for row in subs if g0(sc, row[1]) == 0]
    return mk('schema total categories category_shares overweight_categories underweight_categories subcategories missing_subcategories thin_subcategories',
        "modops.taxonomy-balance.v1", len(on), cats, shares, over, under, sc, missing, [row[1] for row in subs if 0 < g0(sc, row[1]) < row[3]],
    )
def hardware_ceiling_check(hardware, *, current_mods=1000, target_mods=None, full_plugins=0, light_plugins=0,
                           ref_handles=None, peak_vram_mib=None, added_vram_mib=0, full_cap=244, light_cap=3800, ref_cap=800_000):
    import modops_hardware as _hw
    hw = as_dict(hardware)
    disp = gmap(hw, "display")
    vram_b = int(gnum(gmap(hw, "gpu"), "vram_bytes"))
    ram_b = int(gnum(gmap(hw, "system"), "ram_bytes"))
    height = int(gnum(disp, "height"))
    vram_g = _hw.vram_gib(vram_b) if vram_b > 0 else 0
    vram_gib = round(vram_b / 2**30, 2) if vram_b > 0 else 0.0
    vram_mib = vram_b // 2**20 if vram_b > 0 else 0
    ram_gib = round(ram_b / 2**30, 1) if ram_b > 0 else 0.0
    uw_4k = int(gnum(disp, "width")) * height >= _hw.UW_4K_PIXELS and vram_g >= _hw.UW_4K_VRAM_GIB
    tex = "4K" if (vram_g >= 20 and (height == 0 or height >= 2160)) or uw_4k else ("2K" if vram_g >= 10 else "1K")
    rec_max = 5000 if vram_g >= 28 and (ram_gib == 0.0 or ram_gib >= 64.0) else (
        4500 if vram_g >= 20 else 4000 if vram_g >= 16 else 3000 if vram_g >= 10 else 2000)
    os_res = 4096 if vram_g >= 24 else 1536 if vram_g >= 8 else 1024
    vram_qa_cap = max(0, min(int(vram_mib * 0.86), vram_mib - os_res)) if vram_mib > 0 else 0
    proj_vram = (int(peak_vram_mib) + int(added_vram_mib)) if peak_vram_mib is not None else None
    blockers = []
    _b0 = blockers.append
    if full_plugins > full_cap: _b0('FULL_SLOTS:{}/{}'.format(full_plugins, full_cap))
    if light_plugins > light_cap: _b0('LIGHT_SLOTS:{}/{}'.format(light_plugins, light_cap))
    if ref_handles is not None and ref_handles >= ref_cap: _b0('REF_HANDLES:{}/{}'.format(ref_handles, ref_cap))
    if proj_vram is not None and vram_qa_cap > 0 and proj_vram > vram_qa_cap: _b0('VRAM_CEILING:{}/{}'.format(proj_vram, vram_qa_cap))
    if target_mods is not None and vram_gib > 0 and target_mods > rec_max: _b0('HARDWARE_TIER:{}>{}'.format(target_mods, rec_max))
    head = mk('full light ref_handles vram_mib',
        full_cap - full_plugins, light_cap - light_plugins, (ref_cap - ref_handles) if ref_handles is not None else None,
        (vram_qa_cap - proj_vram) if (proj_vram is not None and vram_qa_cap > 0) else None,
    )
    ratios = {"full": full_plugins / max(1, full_cap), "light": light_plugins / max(1, light_cap)}
    if ref_handles is not None: ratios["ref_handles"] = ref_handles / max(1, ref_cap)
    if proj_vram is not None and vram_qa_cap > 0: ratios["vram"] = proj_vram / vram_qa_cap
    return (
        mk('schema ok texture_tier vram_gib ram_gib display_height vram_qa_ceiling_mib projected_vram_mib recommended_max_tier target_mods '
            'headroom binding_limit blockers', "modops.hardware-ceiling.v1", not blockers, tex, vram_gib, ram_gib, height, vram_qa_cap, proj_vram,
                rec_max, target_mods or current_mods, head, max(ratios, key=ratios.get), blockers)
    )
def collect_tier_live_evidence(ctx, target_tier, *, policy_path=None):
    from modops_vfs_engine import ordered_mods
    gates = _QT8
    prof = ga(ctx, "profile_dir")
    def unproven(status, sources): return {"ref_handles": None, **dict.fromkeys(gates, status), "_sources": sources}
    if prof is None or nisd(prof): return unproven("OPEN", {})
    since = fmns(sp) if isf(sp := Path(prof, "modops-size.json")) else 0
    cat_sha = hash_file(ctx.catalogue) if isf(getattr(ctx, "catalogue", "") or "") else None
    stale = []
    def rd(n):
        if ndict(r := read_json_or(p := Path(prof, n))): return {}
        # C1 is a per-host tune receipt that a same-size go does not redo; this run's world perf gate covers it
        if ((n != "modops-c1.json" and fmns(p) < since) or r.get("catalogue_sha256", cat_sha) != cat_sha
                or (n != "modops-size.json" and r.get("size", target_tier) != target_tier)): return stale.append(n) or {}
        return r
    sz = rd("modops-size.json").get("size")
    enabled = len(ordered_mods(prof))
    if sz != target_tier or enabled < target_tier:
        return unproven("OPEN" if sz is None else "STALE_SIZE" if sz != target_tier else "BELOW_TIER_FLOOR", {"size": sz, "enabled_mods": enabled})
    rc = rd("modops-refcount.json")
    pc = rd("modops-plugincheck.json")
    sk = rd("modops-skse-scan.json")
    wq = rd("modops-world.json")
    vf = rd("modops-verify.json")
    c1 = rd("modops-c1.json")
    rb = rd("modops-readback.json")
    fs = rd("modops-finalscan.json")
    dn = rd("modops-done.json")
    refs = rc.get("spec_count") if is_int(rc.get("spec_count")) else None
    c1_ok = _c1_ok(c1) and geq(c1, "status", "PASS") and (c1.get("selected_fg") is not True or _eq(gmap(c1, "fg_ab"), status="PASS"))
    sk_ok = (_eq(sk, schema="modops.skse-scan.v1", unreadable_count=0) and ng(sk, "incompatible") and ng(sk, "unreadable") and g0(gmap(sk,
        "counts"), "UNVERIFIED_UNREADABLE") == 0)
    dn_open = dn["open_rows"] if "open_rows" in dn else [x for x in gt(dn, "rows") if gne(x, "status", "DONE")]
    rb_ok = geq(rb, "status", "PASS") and geq(rb, "differences", []) and ng(rb, "unexpected_overwrite")
    papyrus = gmap(gmap(gmap(wq, "log_gates"), "e4"), "papyrus")
    cht_ok = gis(fs, "ok") and all(g2(fs, "counts", k) == 0 for k in _QT7)
    ok = mk('ref_handles_lt_800k xedit_masters_dll_audit papyrus_zero_dumps vram_ram_leak_check crowded_city_ui_stress cht_zero_gaps_and_mojibake',
        refs is not None and 0 < refs < _tier_policy(policy_path).get("max_ref_handles", 800_000), bool(pc) and _plugins_ok(pc, rd) and sk_ok,
        _world_ok(wq) and geq(vf, "result", "VERIFY_PASS") and gno(vf, "crash") and _eq(papyrus, status="PASS"),
        c1_ok and _eq(wq, status="PASS", crashed=False) and _eq(gmap(wq, "perf"), status="PASS"),
        c1_ok and rb_ok and _eq(gmap(wq, "ui_qa"), status="PASS"), cht_ok and geq(dn, "status", "DONE") and dn_open == [],
    )
    return {"ref_handles": refs, **{g: "PASS" if ok[g] and geq(dn, "status", "DONE") else "OPEN" for g in gates},
            "_sources": mk('size ref_handles enabled_mods stale', sz, refs, enabled, stale)}
def promote_tier(ctx, target_tier, *, execute=False, policy_path=None, evidence=None):
    from modops import _backup_write_catalogue
    pol_path = Path(policy_path or TIER_EXPANSION_FILE)
    cat_path = Path(ctx.catalogue)
    catalogue = read_json(cat_path)
    cur_max = effective_verified_max(pol_path)
    ev = dict(evidence) if evidence is not None and not execute else collect_tier_live_evidence(ctx, target_tier, policy_path=pol_path)
    rec = verify_tier_promotion_receipts(ctx.profile_dir, target_tier, verified_max=cur_max, catalogue_sha256=hash_file(cat_path))
    te = tier_expansion_readiness(catalogue, target_tier, policy_path=pol_path, evidence=ev, ctx=ctx)
    can, promoted = veq(rec, "status",
            "PASS") and (veq(te, "status", "READY") or veq(te, "blockers", ["staging"]) and nv(te,
                    "open_gates")), False  # GAP-7: receipts at the target size replace skipped stages
    if execute and can:
        pol = read_json(pol_path)  # validated by readiness; read before the catalogue changes
        pol["verified_tiers"] = sorted({*pol["verified_tiers"], target_tier})
        catalogue.setdefault("scale", {}).setdefault("tier_status", {})[str(target_tier)] = "VERIFIED"
        bak = _backup_write_catalogue(cat_path, catalogue)
        try: atomic_replace_bytes(pol_path, enc_u(_jdumps(pol, ensure_ascii=False, indent=2) + "\n"))
        except OSError:
            atomic_replace_bytes(cat_path, bak.read_bytes())
            raise
        promoted = True
    st = "PROMOTED" if promoted else ("READY" if can else ("BLOCKED" if execute or veq(te, "status", "BLOCKED") else "UNVERIFIED"))
    return mk('schema status promoted target_tier verified_max readiness receipts evidence',
        "modops.tier-promotion.v1", st, promoted, target_tier, target_tier if promoted else cur_max, te, rec, ev,
    )
def scan_profile_soft_refs(ctx, *, exclude_mods=(), max_bytes=16 << 20):
    from modops_vfs_engine import ordered_mods
    skip = _cf(exclude_mods)
    refs = {}
    warn = []
    exts = _QT6
    for mod in ordered_mods(ctx.profile_dir):
        if cfin(mod, skip) or nisd(root := mp(ctx, mod)) or _linked(root): continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not _linked(Path(dp, d))]
            for sub in (Path(dp, f) for f in fns):
                low = (rel := relp(sub, root)).casefold()
                if sub.is_symlink() or nisf(sub) or not (low.endswith(".pex") or (wraps(low, "skse/plugins/", exts))): continue
                try:
                    if fsz(sub) > max_bytes: warn.append('{}/{}: skipped > {}B'.format(mod, rel, max_bytes))
                    else:
                        for plug, paths in soft_dependencies({rel: sub.read_bytes()}).items(): refs.setdefault(plug, []).extend(f"{mod}/{p}" for p in paths)
                except _E_OV as exc: warn.append('{}/{}: {}: {}'.format(mod, rel, ename(exc), exc))
    return {k: suniq(v) for k, v in refs.items()}, warn
def _renew_rollback(state_dir, prof, ow_dir, cat_path, rec):
    if snap := rec.get("snapshot"): restore_profile_snapshot(snap, prof, ow_dir)
    meta_path = Path(state_dir, f".rollback-{rec['unit_id']}.json")
    meta = read_json_or(meta_path) or {}
    if (bak := meta.get("cat_backup")) and cat_path and isf(bak):
        atomic_replace_bytes(Path(cat_path), rbytes(bak))
        unlink_ok(Path(bak))
    for d in list(gt(meta, "staged_dirs")) + [str(p) for p in Path(state_dir).glob(f"renew-{rec['unit_id']}-*")]: _rmtree(d)
    unlink_ok(meta_path)
def reconcile_renewal(ctx, sdir=None):  # first step of a run: no stage writes overwrite, so what the player put there since stays
    sdir = sdir or m2(ctx, 'modops/renewal-state')
    return reconcile_renewal_journals(sdir, lambda rec: _renew_rollback(sdir, ctx.profile_dir, None, ga(ctx, "catalogue"), rec))
def _rmtree(path):  # clears read-only attributes and rides out AV scan locks
    from modops import _retry_locked
    if isd(path): _retry_locked(lambda: shutil.rmtree(path, onerror=lambda fn, q, _e: (os.chmod(q, 0o700), fn(q))))
def _esl_header(path):
    try:
        with open(path, "rb") as fh: h = fh.read(12)
    except OSError: return False  # an unlocated plugin counts as full
    return leq(h, 12) and h[:4] == b"TES4" and bool(u32(h, 8) & ESL_FLAG)
def _bare(name):
    s = text_of(name)
    return bool(_QR115.fullmatch(s)) and s.strip(" .") == s and nfm(_QR116, s)
def _locate_archive(cand, ctx):
    from modops_sources import _dl_index
    _c0 = cand.get
    if (ap := _c0("archive_path")) and isf(ap): return Path(ap)
    roots = [Path(r) for r in (ga(ctx, "downloads"), ga(ctx, "download_cache")) if r]
    hits = [r / str(fn) for fn in (_c0("archive"), _c0("file_name")) if _bare(fn) for r in roots]
    if is_int(mid := _c0("modid")):
        idx = _dl_index(ctx, want=(mid,))
        hits.append(vget(idx, "by_id", (mid, cand["fileid"])) if _c0("fileid") else vget(idx, "by_mod", mid))
    return nx((p for p in hits if p and isf(p) and (ng(cand, "sha256") or hash_file(p) == vs(cand, "sha256").lower())))
def _unpack_candidate(cand, dest, ctx):
    from modops import DATA_FOLDERS, download_verified, ensure_7zip
    src = _locate_archive(cand, ctx)
    if src is None and (url := cand.get("url")) and cand.get("sha256"):
        if ("." + (urlsplit(url).hostname or "").rstrip(".")).endswith(".nexusmods.com"): raise ValueError("NEXUS_DOWNLOAD_REFUSED: Nexus ToS 11, owner clicks only")
        if not _bare(fn := cand.get("archive") or Path(urlsplit(url).path).name): raise ValueError(f"UNSAFE_ARCHIVE_NAME: {fn!r}")
        src = download_verified(url, Path(ga(ctx, "downloads") or m2(ctx, "downloads"), fn), cand["sha256"])
    if src is None: raise FileNotFoundError(f"missing verified archive for {cand.get('id')}")
    sha, md5 = (text_of(cand.get(k)).lower() for k in _QT5)
    if not (sha or md5) or (sha and hash_file(src) != sha) or (md5 and hash_file(src, "md5") != md5):  # INV3: every present pin must match
        raise ValueError(f"UNVERIFIED_ARCHIVE_REFUSED: {src} fails its sha256 or Nexus md5 pin")
    if extcf(src) == ".zip": safe_extract(src, dest)
    else:
        from modops_shared import run_hidden
        dest.mkdir(parents=True)
        res = run_hidden([str(ensure_7zip(ctx)), "x", "-y", "-snl", f"-o{dest}", str(src)], timeout=600)
        if res.returncode != 0: raise RuntimeError(f"7z failed: {res.returncode}")
    for dp, dns, fns in os.walk(dest):
        if bad := [n for n in dns + fns if _linked(Path(dp, n))]: raise ValueError(f"ARCHIVE_LINK_REFUSED: {Path(dp, bad[0])}")
    if leq(top := list(dest.iterdir()), 1) and isd(top[0]) and ncf(top[0]) == "data":
        tmp = top[0].rename(dest / ".data-strip")  # a child named data/ would collide with Data/ on case-insensitive NTFS
        for child in list(tmp.iterdir()): shutil.move(str(child), str(dest / child.name))
        tmp.rmdir()
    top = {ncf(p): p for p in dest.iterdir()}
    if "fomod" in top and nany((n in DATA_FOLDERS - {"data",
        "fomod"} or n.endswith(_QT301) for n in top)): raise ValueError(f"FOMOD_ONLY_ARCHIVE: {src.name} needs FOMOD rules, not a flat unpack")
def _promote_profile_files(prof, old_mods, new_mods, old_plugs, new_plugs):
    ml = Path(prof, "modlist.txt")
    def key(ln): return scf(ln[1:])
    old_k, new_k = _cf(old_mods) - _cf(new_mods), _cf(new_mods)  # a reused folder stays enabled
    raw_ml = ml.read_text("utf-8-sig").splitlines() if isf(ml) else []
    out = [f"-{ln[1:]}" if ln[:1] == "+" and key(ln) in old_k else "+" + ln[1:] if ln[:1] == "-" and key(ln) in new_k else ln for ln in raw_ml]
    seen = {key(ln) for ln in out if ln[:1] in _QT4}
    pos = next((i for i, ln in enumerate(out) if key(ln) in old_k), 0)
    out[pos:pos] = [f"+{m}" for m in new_mods if cfnin(m, seen)]
    arb_p(ml, enc_u(jn(out) + "\n"))
    for path, pfx in ((ml.with_name("plugins.txt"), "*"), (ml.with_name("loadorder.txt"), "")):  # new masters go before the first .esp
        rows = path.read_text("utf-8-sig").splitlines() if isf(path) else []
        at = next((i for i, ln in enumerate(rows) if scf(ln).endswith(".esp")), len(rows))
        have = _cf(ln.lstrip("*").strip() for ln in rows)
        atomic_replace_bytes(path,
                enc_u(j0((f"{ln}\n" for ln in rows[:at] + [pfx + n for n in new_plugs if cf_end(n, _QT1006) and cfnin(n, have)] + rows[at:]))))
    enable_plugin_lines(prof, new_plugs, drop=_cf(old_plugs) - _cf(new_plugs))  # a kept name keeps its slot
def _mod_name(cand): return cand.get("name") or cand["id"]
def _swap_plugins(active, old, new):  # drop the replaced plugins, append the new names; a kept name keeps its slot
    gone = _cf(old) - _cf(new)
    have = _cf(active)
    return [p for p in active if cfnin(p, gone)] + [p for p in new if cfnin(p, have)]
def execute_renewal(ctx, spec, *, save_mode=None, execute=False, state_dir=None,
                    snap_root=None, stage_hooks=None):
    import modops_saves
    if (save_mode := save_mode or modops_saves.mode(ctx)) not in SAVE_MODES: raise ValueError(f"invalid save_mode: {save_mode}")
    from modops_build_pipeline import plan_incremental_tools
    from modops_shared import active_plugins_list
    from modops_tool_engine import require_idle
    from modops_vfs_engine import ordered_mods
    mo2 = Path(ctx.mo2)
    prof = Path(ctx.profile_dir)
    cat_path = ga(ctx, "catalogue")
    bak_root = Path(getattr(ctx, "backup", mo2.parent / "ModOps-Backups"))
    sdir = Path(state_dir or mo2 / 'modops/renewal-state')
    snaps = Path(snap_root or bak_root / "renewal-snapshots")
    def rb_fn(rec): return _renew_rollback(sdir, prof, mo2 / "overwrite", cat_path, rec)
    pending = sorted(p.name for p in sdir.glob("renewal-*.journal.json"))
    if execute and stage_hooks is None: require_idle("cross-mod renewal")
    if execute: mkdirs(sdir)
    reconciled = reconcile_renewal(ctx, sdir) if execute else []  # a dry run only lists pending journals
    slots = {k: {**v, "save_locked": save_mode == "active_save"} for k, v in (gmap(spec, "slots")).items()}
    plan = plan_slot_renewals(slots, soft_refs=spec.get("soft_refs"))
    tier = validate_tier(spec.get("tier") or profile_size(ctx) or 1000, size_policy({}), label="renewal tier")
    ups = [(s, r) for s, r in sitems(plan) if veq(r, "decision", "UPGRADE_REPLACE")]
    groups = [[g] for g in ups] if lle(ups, MAX_WAVES_PER_TIER) else [ups[i::MAX_WAVES_PER_TIER] for i in range(MAX_WAVES_PER_TIER)]
    cands = {sl: {c["id"]: c for c in v["candidates"]} for sl, v in slots.items()}
    def plugs_of(sl, cid): return list(gt(gd(cands[sl], cid), "plugins"))
    waves = []
    for i, g in enumerate(groups, 1):
        uid_pfx = "-".join(_QR119.sub("-", sl) for sl, _ in g)[:48]
        picks = [(sl, rw.get("current"), sub2(cands, sl, rw["id"])) for sl, rw in g]
        waves.append(mk('schema unit_id tier wave_index rollback_snapshot_required replaces_mods adds_entries save_safe',
            RENEWAL_SCHEMA, f"{uid_pfx}-w{i}", tier, i, True, [g2(cands[sl], cur, "name") or cur or sl for sl, cur, _ in picks],
            [{**new, "slot": sl, "replaces_plugins": plugs_of(sl, cur),
                              "replaces_catalogue_name": g2(cands[sl], cur, "catalogue_name")} for sl, cur, new in picks],
            all(gb(new, "save_safe") for _, _, new in picks),
        ))
    if waves and (werrs := validate_waves(waves)): raise ValueError("invalid renewal waves: " + "; ".join(werrs))
    plugins = active_plugins_list(prof)
    now_set = _cf(plugins)
    after_plugs = list(plugins)
    for sl, rw in ups: after_plugs = _swap_plugins(after_plugs, plugs_of(sl, rw.get("current")), plugs_of(sl, rw["id"]))
    save = modops_saves.playthrough(ctx)
    act_masters = sorted(save["plugins"] & now_set) if save else []
    slock = save_lock_check(act_masters, after_plugs, allow_save_loss=(save_mode == "new_game"))
    rep = mk('schema executed save_mode save save_lock reconciled pending_journals plan waves owner_click_needed results',
        "modops.renew-exec.v1", False, save_mode, save and save["path"].name, slock, reconciled, pending, plan, [w["unit_id"] for w in waves],
        gl(spec, "owner_click_needed"), [],
    )
    if not execute: return rep
    if waves and vne(slock, "status", "PASS"): return {**rep, "blocked": slock["status"]}
    gdata = Path(ctx.game, "Data") if ga(ctx, "game") else None
    cur_plugs = list(plugins)
    for unit in waves:
        uid, old_mods, new_ents = gv(unit, 'unit_id replaces_mods adds_entries')
        old_plugs = [p for e in new_ents for p in gt(e, "replaces_plugins")]
        new_plugs = [p for e in new_ents for p in gt(e, "plugins")]
        wave_plugs = _swap_plugins(cur_plugs, old_plugs, new_plugs)
        meta_file = sdir / f".rollback-{uid}.json"
        pre_dirs = [mo2 / "overwrite"] + [mo2 / "mods" / m for m in reversed(ordered_mods(prof)) if isd(mo2 / "mods" / m)]
        def read_plugs(names, dirs): return {pn: fp.read_bytes() for pn in names if (fp := nx((q for d in dirs if isf(q := Path(d, pn)))))}
        ctx_run = mk('staged deltas before after impact', {}, {}, read_plugs(cur_plugs, pre_dirs), {}, None)
        def r0():
            return all(_bare(nm := _mod_name(e)) and bool(dir_matches_cand(mo2 / "mods" / nm, e) or _locate_archive(e, ctx) or (e.get("url") and e.get("sha256"))) for e in new_ents)
        def r1():
            ctx_run["work"] = tmp = Path(tempfile.mkdtemp(prefix=f"renew-{uid}-", dir=sdir))
            for e in new_ents:
                if not dir_matches_cand(ex := mo2 / "mods" / (nm := _mod_name(e)), e):
                    _unpack_candidate(e, ex := tmp / _QR120.sub("-", e["id"]), ctx)  # no dots: never . or ..
                ctx_run["staged"][nm] = (ex, ex.parent == tmp)  # a reused mod dir still feeds R2 its deltas
                ctx_run["deltas"][nm] = [{"path": relp(p, ex), "hash": hash_file(p)} for p in sorted(ex.rglob("*")) if isf(p)]
                have = _cf(wave_plugs)  # undeclared unpacked plugins still face R5 caps and R7 activation
                extra = [q.name for q in sorted(ex.iterdir()) if isf(q) and extcf(q) in _QT3 and ncf(q) not in have]
                e["plugins"] = [*gt(e, "plugins"), *extra]
                for lst in (new_plugs, wave_plugs): lst.extend(extra)
            return True
        def r2():
            ctx_run["impact"] = plan_incremental_tools(None, ctx_run["deltas"])
            return True
        def r3():
            for nm, (src_d, is_new) in vit(ctx_run, "staged"):
                dest = mo2 / "mods" / nm
                meta = read_json_or(meta_file) or {}
                if not is_new: continue
                if exi(dest) and str(dest) not in gt(meta, "staged_dirs"): raise ValueError(f"FOREIGN_MOD_DIR_COLLISION: {nm}")
                _rmtree(dest)  # our partial copy from a failed attempt
                _journal(meta_file, {**meta, "staged_dirs": sorted({*gt(meta, "staged_dirs"), str(dest)})})  # write-ahead: a crash mid-copy still rolls back
                shutil.copytree(src_d, dest)
            return True
        def r5():
            old_k = _cf(old_mods)  # R7 disables these: their plugins must not stand in for the new ones
            ctx_run["after"] = after = read_plugs(wave_plugs, [d for d, _ in ctx_run["staged"].values()] + [d for d in pre_dirs if ncf(d) not in old_k])
            need = _cf((*new_plugs, *ctx_run["before"]))  # this wave's plugins and those it could orphan, not older ghosts
            if miss := [p for p in wave_plugs if cfin(p,
                    need) and p not in after and not (gdata and (gdata / p).is_file())]: raise ValueError(f"RENEWAL_PLUGIN_MISSING: {miss[:5]}")
            cset = _cf(wave_plugs)
            soft = gmap(spec, "soft_refs")
            light = {k for p in wave_plugs if (k := p.casefold()).endswith(".esl") or (plugin_facts(after[p])[0] if p in after else gdata and _esl_header(gdata / p))}
            return lle(cset - light, 244) and lle(light, 3800) and nany((soft.get(p) for p in _cf(old_plugs) - _cf(new_plugs)))
        def r7():
            rep_map = {_mod_name(e): e for e in new_ents}
            _promote_profile_files(prof, old_mods, [_mod_name(e) for e in new_ents], old_plugs, new_plugs)
            if cat_path and isf(cat_path):
                from modops import _backup_write_catalogue
                cat_old = [e["replaces_catalogue_name"] for e in new_ents if e.get("replaces_catalogue_name")]
                cat_new = [e["catalogue_name"] for e in new_ents if e.get("catalogue_name")]
                cat_obj = read_json(cat_path)
                new_k = _cf((*rep_map, *cat_new))
                old_k = _cf((*old_mods, *cat_old)) - new_k
                def id_of(r): return (r["modid"], r["fileid"]) if is_int(r.get("modid")) and is_int(r.get("fileid")) else None
                new_ids = {k for e in new_ents if (k := id_of(e))}
                def row_key(r): return gcf(r, "name") if is_dict(r) else None
                kept = [{**r, "enabled": False, "superseded_by": list(rep_map)} if row_key(r) in old_k
                        else {**r, "enabled": True} if row_key(r) in new_k or id_of(r) in new_ids else r for r in gt(cat_obj, "entries")]
                seen_rows = set(map(row_key, kept))
                seen_ids = {k for r in kept if is_dict(r) and (k := id_of(r))}
                for nm, ent in rep_map.items():
                    if not (_cf((nm, ent.get("catalogue_name") or nm)) & seen_rows) and id_of(ent) not in seen_ids:
                        extra = {k: ent[k] for k in _QT2 if k in ent}
                        kept.append({"name": nm, "kind": "github" if ent.get("repo") else "nexus", "tier": tier, "enabled": True,
                                     "plugins": list(gt(ent, "plugins")), "category": ent.get("category") or "Core", **extra})
                cat_obj["entries"] = kept
                shutil.copy2(cat_path, bak := sdir / f".catalog-{uid}.json")  # journaled before the catalogue changes
                _journal(meta_file, {**(read_json_or(meta_file) or {}), "cat_backup": str(bak)})
                _backup_write_catalogue(Path(cat_path), cat_obj)
            return True
        def r8():
            if (wk := ctx_run.get("work")) and isd(wk): _rmtree(wk)
            unlink_ok(sdir / f".catalog-{uid}.json")
            unlink_ok(meta_file)
            return True
        stages = {"R0": r0, "R1": r1, "R2": r2, "R3": r3, "R4": lambda: True, "R5": r5, "R6": lambda: True, "R7": r7, "R8": r8, "rollback": rb_fn, **as_dict(stage_hooks)}
        def _snap():
            _journal(meta_file, {"staged_dirs": [], "cat_backup": None})
            return snapshot_profile(prof, mo2 / "overwrite", snaps, '{}-{}-{:09d}'.format(uid, int(time.time()), time.perf_counter_ns() % 10**9))
        res = run_renewal_unit(unit, stages, sdir, save_masters=lambda: act_masters, new_plugins=wave_plugs, snapshot=_snap,
            invariance=lambda: modops_saves.renewal_loss(ctx, old_mods, ctx_run["staged"], save_mode) or plugin_invariance_gate(ctx_run["before"], ctx_run["after"], save_mode=save_mode), allow_save_loss=(save_mode == "new_game"))
        if geq(res, "status", "PROMOTED"):
            res["impact_run"] = gl(gmap(ctx_run, "impact"), "run")
            cur_plugs = wave_plugs
        vapp(rep, "results", res)
    rep["executed"] = True
    write_json(prof / "modops-renew-receipt.json", rep, sort_keys=False)
    return rep
def _reparse(p): return __import__("modops_shared").is_unsafe_reparse(p)
def _nested_reparse(root):
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as it:
            for e in it:
                if e.is_symlink() or getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400: return True
                if isd_ns(e): stack.append(e.path)
    return False
def _meta_archive(d):  # MO2 meta.ini installationFile or .modops-install.json archive basename
    if isf(q := d / "meta.ini") and not _reparse(q):
        if m := _QR121.search(q.read_text("utf-8-sig", "replace")):
            if nm := Path(vstrip(m, 1).strip('"').replace("\\", "/")).name: return nm
    if isf(j := d / ".modops-install.json") and not _reparse(j):
        if is_dict(doc := read_json_or(j, {})) and is_text(arc := doc.get("archive")) and arc:
            return Path(arc.replace("\\", "/")).name
    return ""
def meta_ids(d):  # the Nexus file Mod Organizer recorded for a mod folder; {} without a Skyrim SE mod id
    if nisf(q := d / "meta.ini") or _reparse(q): return {}
    found = _QR122.findall(q.read_text("utf-8-sig", "replace"))
    ids = {k: v.strip() for k, v in ((k.lower(), v) for k, v in reversed(found))}  # the first line wins
    if cfnin(ids.pop("gamename", ""), _QT1): return {}
    ids = {k: v if k == "version" else int(v) for k, v in ids.items() if v and (k == "version" or v.isdecimal() and int(v))}
    return ids if ids.get("modid") else {}
def reclaim_retired_mods(ctx, retired_names, *, dry_run=True, snapshot_fn=None):
    mods = (mp(ctx)).resolve()
    lists = [q for q in (pf(ctx, "modlist.txt"), *(m2(ctx, "profiles")).glob("*/modlist.txt")) if isf(q)]
    on = {scf(ln[1:]) for q in lists for ln in q.read_text("utf-8-sig").splitlines() if ln.startswith("+")}
    cat = [e for e in gt(read_json(ctx.catalogue), "entries")
           if is_dict(e) and (gt1(e, "enabled") or ng(e, "superseded_by"))]  # retired rows alone are fair game
    ref_names = _cf(str(gs(e, "name")) for e in cat)
    ref_arcs = _cf(text_of(e.get(k)) for e in cat for k in _QT0)
    dl = Path(ga(ctx, "downloads") or m2(ctx, "downloads"))
    rows = []
    refused = []
    arcs = set()
    for name in dict.fromkeys(map(str, retired_names)):
        d = mods / name
        why = ("UNSAFE_NAME" if not _bare(name) else "ADOPTED_IMMUTABLE" if __import__("modops_adopt").is_adopted_immutable(name, ctx)
               else "ENABLED_IN_MODLIST" if cfin(name, on) else "REFERENCED_BY_CATALOGUE" if cfin(name, ref_names)
               else "NOT_A_PLAIN_DIR" if nisd(d) or _reparse(d) or d.resolve().parent != mods else "CONTAINS_REPARSE_POINT" if _nested_reparse(d) else None)
        if why: refused.append({"mod": name, "reason": why})
        else: ap_d(rows, 'mod path bytes', name, str(d), sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(d) for f in fs))
    cands = _cf(r["mod"] for r in rows)  # a FOMOD archive shared with a mod that stays keeps its download
    ref_arcs |= _cf(_meta_archive(q) for q in mods.iterdir() if ncf(q) not in cands and isd(q))
    for r in rows:
        an = _meta_archive(vp(r, "path"))
        if (ok := _bare(an) and cfnin(an, ref_arcs | arcs) and isf(q := dl / an) and not _reparse(q) and q.resolve().parent == dl.resolve()): arcs.add(an.casefold())
        r.update(archive=str(dl / an) if ok else None, archive_bytes=fsz(dl / an) if ok else 0)
    rep = mk('dry_run candidates refused reclaimable_mb reclaimed_mods reclaimed_archives freed_bytes snapshot',
        bool(dry_run), rows, refused, round(sum(r["bytes"] + r["archive_bytes"] for r in rows) / 2**20, 1), [], [], 0, None,
    )
    if dry_run or not rows: return rep
    import modops
    from modops_tool_engine import require_idle
    modops.require_owned_profile(ctx)
    require_idle("retired-mod reclaim")  # a USVFS or game lock mid-loop would leave a half-deleted set
    rep["snapshot"] = str((snapshot_fn or (lambda: modops.snapshot(ctx)))())
    for r in rows:
        _rmtree(r["path"])
        vapp(rep, "reclaimed_mods", r["mod"])
        rep["freed_bytes"] += r["bytes"]
        if (_c0 := r["archive"]):
            for q in (Path(_c0), Path(_c0 + ".meta")): unlink_ok(q)
            vapp(rep, "reclaimed_archives", Path(_c0).name)
            rep["freed_bytes"] += r["archive_bytes"]
    return rep
def parse_dds_header(path_or_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray, memoryview)): raw = bytes(path_or_bytes[:148])
    else:
        with open(path_or_bytes, "rb") as fh: raw = fh.read(148)
    if llt(raw, 128) or raw[:4] != b"DDS " or vne(_upf("<I", raw, 4), 0, 124): raise ValueError("INVALID_DDS_HEADER")
    height = u32(raw, 12)
    width = u32(raw, 16)
    mipmaps = u32(raw, 28)
    if not width or not height: raise ValueError("INVALID_DDS_DIMENSIONS")
    pf_flags = u32(raw, 80)
    fourcc = raw[84:88]
    caps2 = u32(raw, 112)
    dxgi_fmt = 0
    res_dim = 3
    misc_flag = 0
    array_size = 1
    misc_flags2 = 0
    fc_s = fourcc.decode("ascii", "replace")
    fmt_name = "UNKNOWN"
    is_srgb = False
    if (pf_flags & 4) and fourcc == b"DX10":
        if llt(raw, 148): raise ValueError("TRUNCATED_DX10_HEADER")
        dxgi_fmt, res_dim, misc_flag, array_size, misc_flags2 = _upf("<IIIII", raw, 128)
        if not array_size: raise ValueError("INVALID_DDS_ARRAY_SIZE")
        fmt_name, is_srgb = _DXGI_FORMATS_S.get(str(dxgi_fmt), (f"DXGI_{dxgi_fmt}", False))
    elif pf_flags & 4:
        fmt_name, dxgi_fmt = _FOURCC_MAP_S.get(fc_s) or _LEGACY_FLOAT_FOURCC_S.get(str(u32(fourcc, 0)), ("UNKNOWN", 0))
    else:
        bits, *masks = _upf("<IIIII", raw, 88)
        if pf_flags & 0x20000: fmt_name = "R8_UNORM" if bits == 8 else ("R8G8_UNORM" if bits == 16 and (pf_flags & 1) else "UNKNOWN")
        elif pf_flags & 2: fmt_name = "A8_UNORM" if bits == 8 else "UNKNOWN"
        elif (pf_flags & 0x40) and bits == 32: fmt_name = _RGB32_MASKS_S.get(",".join(map(str, masks)), "UNKNOWN")
    return mk('width height mipmaps fourcc dxgi_format format_name resource_dimension misc_flag array_size misc_flags2 is_cubemap is_volume is_srgb',
              width, height, mipmaps, fc_s, dxgi_fmt, fmt_name, res_dim, misc_flag, array_size, misc_flags2,
              bool(misc_flag & 4) or bool(caps2 & 0x200), res_dim == 4 or bool(caps2 & 0x200000), is_srgb)
def classify_dds_target(rel_path, dds_info, tier):
    tier_u = str(tier).upper()
    if tier_u not in _VRAM_TIER_CAPS: raise ValueError(f"INVALID_VRAM_TIER: {tier}")
    rel = rel_path.replace("\\", "/")
    w = int(dds_info["width"])
    h = int(dds_info["height"])
    fmt = str(dds_info["format_name"])
    ret = lambda a, r, f=fmt, tw=w, th=h, sr=False: mk('action reason format target_w target_h srgb_retag', a, r, f, tw, th, sr)
    skip_why = (
        "SKIP_PATH" if _TEX_SKIP_RE.search(rel) else
        "CUBEMAP_OR_VOLUME" if dds_info.get("is_cubemap") or dds_info.get("is_volume") else
        "UNSUPPORTED_DIMENSION_OR_ARRAY" if int(dds_info.get("resource_dimension", 3)) != 3 or int(dds_info.get("array_size", 1)) > 1 else
        "PREMULTIPLIED_ALPHA" if (int(g0(dds_info, "misc_flags2")) & 7) == 2 else
        "UNSUPPORTED_FORMAT" if fmt == "UNKNOWN" or fmt.startswith("DXGI_") else
        "BELOW_2K" if max(w, h) < 2048 else None
    )
    if skip_why: return ret("SKIP", skip_why)
    cap = max(_VRAM_TIER_CAPS[tier_u], 2048 if _SKIN_FACE_RE.search(rel) else 0)
    lin_srgb = bool(_LINEAR_TEX_RE.search(rel) and fmt.endswith("_SRGB"))
    srgb_retag = bool(lin_srgb and dds_info.get("is_srgb"))
    if lin_srgb: fmt = fmt[:-5]
    if max(w, h) <= cap: return ret("SKIP", "WITHIN_CAP", fmt, w, h, srgb_retag)
    sc = cap / max(w, h)
    dim = (lambda v: max(4, (int(round(v * sc)) // 4) * 4)) if fmt.startswith("BC") else (lambda v: max(1, int(round(v * sc))))
    return ret("CONVERT", "EXCEEDS_CAP", fmt, dim(w), dim(h), srgb_retag)
def resolve_vfs_loose_texture_winners(mods_dir, active_mods_low_to_high):
    mdir = Path(_op_abspath(str(mods_dir)))
    winners = {}
    for mod in active_mods_low_to_high:
        if cf(mod).startswith("dbw_vram_optimized_"): continue
        mod_root = mdir / mod
        try:
            with os.scandir(mod_root) as it: tdir = nx((Path(e.path) for e in it if ncf(e) == "textures" and isd_ns(e)))
        except OSError: continue
        if tdir is None: continue
        for dp, _, fns in os.walk(tdir):
            for fn in fns:
                if not fn.casefold().endswith(".dds"): continue
                p = Path(dp, fn)
                try: st = p.stat()
                except OSError: continue
                rel = relp(p, mod_root)
                winners[rel.casefold()] = mk('relpath winner_mod src_path mtime_ns size', rel, mod, str(p), st.st_mtime_ns, st.st_size)
    return winners
def build_vram_texture_overlay(ctx, *, tier, texconv_exe=None, run=None, active_mods_low_to_high=None, pinned_sha256=None):
    from modops_shared import run_hidden, wtext
    from modops_vfs_engine import ordered_mods
    tier_u = str(tier).upper()
    if tier_u not in _VRAM_TIER_CAPS: raise ValueError(f"INVALID_VRAM_TIER: {tier}")
    overlay_mod = f"DBW_VRAM_Optimized_{tier_u}"
    mdir = Path(_op_abspath(str(m2(ctx, "mods"))))
    out_root = mdir / overlay_mod
    man_path = pf(ctx, f"modops-vram-overlay-{tier_u.lower()}.json")
    old_entries = gmap(read_json_dict(man_path), "entries")
    active = list(active_mods_low_to_high) if active_mods_low_to_high is not None else ordered_mods(ctx.profile_dir)
    winners = resolve_vfs_loose_texture_winners(mdir, active)
    if pinned_sha256 and texconv_exe and hash_file(Path(texconv_exe)) != pinned_sha256.lower(): raise ValueError("TEXCONV_PIN_MISMATCH")
    run_fn = run or run_hidden
    new_entries = {}
    live_entries = dict(old_entries)
    completed = False
    converted = []
    reused = []
    skipped = []
    pruned = []
    skip_add = lambda r, why: ap_d(skipped, 'relpath reason', r, why)
    root_len = len(str(out_root))
    try:
        for k, win in sitems(winners):
            rel = win["relpath"]
            try: info = parse_dds_header(win["src_path"])
            except _E_OV:
                skip_add(rel, "UNREADABLE_DDS")
                continue
            plan = classify_dds_target(rel, info, tier_u)
            if vne(plan, "action", "CONVERT"):
                skip_add(rel, plan["reason"])
                continue
            dst = out_root / rel
            prev = gmap(old_entries, k)
            rec = mk('relpath winner_mod mtime_ns size format target_w target_h',
                     rel, win["winner_mod"], win["mtime_ns"], win["size"], plan["format"], plan["target_w"], plan["target_h"])
            if isf(dst) and all(geq(prev, f, v) for f, v in rec.items()):
                new_entries[k] = live_entries[k] = prev
                reused.append(rel)
                continue
            if (lgt(str(dst), 255) or lgt(str(dst.parent), 247) or lgt(str(win["src_path"]), 255)
                    or root_len + 13 > 247 or root_len + 14 + len(dst.name) > 255):
                skip_add(rel, "MAX_PATH_EXCEEDED")
                continue
            if not texconv_exe: raise ValueError("TEXCONV_MISSING")
            if prev.get("relpath") and vne(prev, "relpath", rel) and isf(old_f := out_root / prev["relpath"]):
                unlink_ok(old_f)
                live_entries.pop(k, None)
            mkdirs(dst.parent)
            cmd = [str(texconv_exe), "-w", str(plan["target_w"]), "-h", str(plan["target_h"]), "-f", plan["format"],
                   "-sepalpha", *(["-srgbo"] if plan.get("srgb_retag") else []), "-m", "0", "-y"]
            with tempfile.TemporaryDirectory(prefix=".tc-", dir=out_root, ignore_cleanup_errors=True) as tdir:
                exec_cmd = [*cmd, "-o", tdir, str(win["src_path"])]
                try: res = run_fn(exec_cmd, timeout=300)
                except _E_OSUB as exc:
                    if isf(dst): unlink_ok(dst)
                    live_entries.pop(k, None)
                    skip_add(rel, f"TEXCONV_ERROR:{ename(exc)}")
                    continue
                produced = nx((Path(tdir, f) for f in sorted(os.listdir(tdir)) if f.casefold().endswith(".dds"))) if res.returncode == 0 else None
                if res.returncode != 0 or produced is None or fsz(produced) <= 0:
                    if isf(dst): unlink_ok(dst)
                    live_entries.pop(k, None)
                    skip_add(rel, f"TEXCONV_FAILED_{res.returncode}")
                    continue
                os.replace(produced, dst)
            new_entries[k] = live_entries[k] = rec
            converted.append(rel)
        completed = True
    finally:
        write_man = lambda ents: write_json(man_path, mk('schema tier overlay_mod entries', "modops.vram-overlay.v1", tier_u, overlay_mod, ents), durable=True)
        ensure_meta = lambda: nisf(out_root / "meta.ini") and wtext(out_root / "meta.ini", "[General]\nnotes=Generated by Dragon Break Workshop\n")
        if completed:
            for k, prev in sitems(old_entries):
                if k not in new_entries:
                    if isf(stale := out_root / prev.get("relpath", k)): unlink_ok(stale)
                    pruned.append(prev.get("relpath", k))
            if isd(out_root):
                with os.scandir(out_root) as it:
                    for e in it:
                        if e.name.startswith(".tc-") and isd_ns(e): rm_tree(Path(e.path))
                for dp, _, fns in os.walk(out_root, topdown=False):
                    for fn in fns:
                        if fn.casefold().endswith(".dds") and cfnin(relp(fp := Path(dp, fn), out_root), new_entries):
                            unlink_ok(fp)
                            if (rp := relp(fp, out_root)) not in pruned: pruned.append(rp)
                    if Path(dp) != out_root:
                        try: os.rmdir(dp)
                        except OSError: pass
                if new_entries: ensure_meta()
                else: rm_tree(out_root)
            write_man(new_entries)
        elif live_entries != old_entries:
            if isd(out_root) and live_entries: ensure_meta()
            write_man(live_entries)
        __import__("modops_sort")._pbr_size.cache_clear()
    return mk('schema tier overlay_mod converted reused pruned skipped manifest_path',
              "modops.vram-overlay-result.v1", tier_u, overlay_mod, converted, reused, pruned, skipped, str(man_path))
