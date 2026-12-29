import marshal
from concurrent.futures import ThreadPoolExecutor, as_completed
from modops_shared import use_shared
use_shared(globals(), 'rules_c')
from modops_vfs_engine import BASE_PLUGINS, PLUGIN_EXTS, PluginError, bsa_inventory, iter_subrecords, ordered_mods, read_tes4
from modops_win32 import mft_change_time_ns
ROOT = REPO_ROOT
SCHEMA = "modops.tool-inputs.v2"
HASH_MAX = 1 << 20
MARKS = "modops-tool-marks.json"
TABLE = read_json(ROOT / 'config/tool-rules.json')
RULES, TEXT, NEVER, RUNTIME, BLAMES_INPUTS = TABLE["tools"], vt(TABLE, "by_content"), *(_rc(TABLE[k]) for k in _QT100)
_MO2_UI = re.compile(rb"^\[(?:Geometry|Widgets|recentDirectories|Servers|DialogChoices)\][^\n]*(?:\n(?!\[)[^\n]*)*\n?", re.M)  # window state and download statistics MO2 rewrites on every close
_LOD_SWAP = _QR4002
_PARSED = {}
_SUMS = {}
_POOL = ThreadPoolExecutor(12)
_DISK_LOADED = set()
_DISK_DIRTY = {}
_CACHE_SIG = sha256_json([SCHEMA, "v3-wrld-land", sorted({t for rule in RULES.values() for t in gt(rule, "types")})])[:12]
def _disk_path(ctx): return m2(ctx, "modops", ('rules-parsed-%s.marshal' % _CACHE_SIG)) if ga(ctx, "mo2") else None
def _disk_save(ctx):
    if gaf(ctx, "dry") or not (p := _disk_path(ctx)) or not _DISK_DIRTY.pop(str(p), False): return
    try: arb_p(p, marshal.dumps(_PARSED))
    except (OSError, ValueError, TypeError): pass
_RACILY_CLEAN_NS = 50_000_000
_WIN_EPOCH_NS = 11644473600_000_000_000
def _racily_clean(mtime, ino=1, change_ns=1):
    if (not change_ns) if is_nt() else ino == 0: return True
    now = time.time_ns()
    cu = change_ns - _WIN_EPOCH_NS if is_nt() and change_ns >= _WIN_EPOCH_NS else change_ns
    return abs(now - mtime) < _RACILY_CLEAN_NS or (is_nt() and mtime >= 10**17 and abs(now - cu) < _RACILY_CLEAN_NS)
def _once(kind, path, size, mtime, parse, ctx=None, ino=0, change_ns=0):
    if size <= 65536 or _racily_clean(mtime, ino, change_ns): return parse(path)
    if ctx is not None and (dp := _disk_path(ctx)) and str(dp) not in _DISK_LOADED:
        _DISK_LOADED.add(str(dp))
        if isf(dp):
            try:
                if is_dict(raw := marshal.loads(dp.read_bytes())): _PARSED.update(raw)
            except (OSError, ValueError, TypeError, EOFError): pass
    if (key := (kind, path, size, mtime, ino, change_ns)) not in _PARSED:
        _PARSED[key] = parse(path)
        if ctx is not None and (p := _disk_path(ctx)): _DISK_DIRTY[str(p)] = True
    return _PARSED[key]
_NEVER_END = _QT101
def _tree(root, overwrite):
    rows = []
    todo = [(str(root), "")]
    never_end = _NEVER_END
    while todo:
        folder, rel = todo.pop()
        try: entries = os.scandir(folder)
        except FileNotFoundError: continue
        with entries:
            for e in entries:
                name = rel + ncf(e)
                if isd_ns(e): ap(todo, e.path, name + "/")
                elif e.is_symlink(): raise OSError(f"linked file or folder cannot be tracked: {e.path}")
                elif name != "meta.ini" and nsw(name, ".modops-") and new(name, never_end):
                    if not (overwrite and RUNTIME.fullmatch(name)):
                        ap(rows, name, e.path, (st := stat_ns(e)).st_size, st.st_mtime_ns, st.st_ino, mft_change_time_ns(e.path) or 0)
    return rows
def _owned(owner, patterns): return any(fnmatch.fnmatchcase(cf(owner), cf(p)) for p in patterns)
_MISSING = object()
@_ctxmgr
def shared_scan(ctx):
    if (prev := getattr(ctx, "_scan_trees", _MISSING)) is _MISSING: ctx._scan_trees = None
    try: yield ctx
    finally:
        if prev is _MISSING:
            if hasattr(ctx, "_scan_trees"): delattr(ctx, "_scan_trees")
        else: ctx._scan_trees = prev
def scan(ctx):
    if ga(ctx, "_scan_trees") is not None: return ctx._scan_trees
    roots = [("<game>", Path(game, "Data"))] if (game := ga(ctx, "game")) else []
    roots += [(n, mp(ctx, n)) for n in ordered_mods(ctx.profile_dir) if not _owned(n, TABLE["ignore"])] + [("<overwrite>", m2(ctx, "overwrite"))]
    res = [(n, rows) for (n, _), rows in zip(roots, _POOL.map(lambda r: _tree(r[1], veq(r, 0, "<overwrite>")), roots))]
    if hasattr(ctx, "_scan_trees"): ctx._scan_trees = res
    return res
def winners(rule, trees):
    bsa = rule.get("bsa")
    ignore = gt(rule, "ignore")
    found = {}
    all_files = (pat := rule.get("files", "(?!)")) == "."
    wanted = None if all_files else _rc(pat).match
    for owner, rows in trees:
        if ignore and _owned(owner, ignore): continue
        found.update((r[0], r[1:]) for r in rows if all_files or wanted(r[0])
                     or "/" not in r[0] and (r[0].endswith(PLUGIN_EXTS) or bsa and r[0].endswith(".bsa")))
    return found
_TYPES = {t for rule in RULES.values() for t in gt(rule, "types")}
def _overrides(data, pos, end, names, *, want_land=False):
    import zlib
    found = set()
    land = set()
    wrld_sigs = {}
    own = len(names) - 1
    while pos < end:
        tag, size, flags, what = _upf("<4sIII", data, pos)  # what: the group's kind or the record's form
        if tag == b"GRUP":
            pos += size if (what in _QT102 if want_land else what in _QT103) and size >= 24 else 24
        else:
            if what >> 24 < own:
                key = '{}:{:x}'.format(names[what >> 24], what & 0xFFFFFF)
                if tag == b"LAND": land.add(key)
                else:
                    found.add(key)
                    if tag == b"WRLD":
                        body = data[pos + 24:pos + 24 + size]
                        try:
                            wrld_sigs[key] = sha256_bytes(b"".join(
                                sub + _spk("<I", len(val)) + bytes(val) for sub, val in iter_subrecords(zlib.decompress(body[4:]) if flags & 0x40000
                                        else body) if sub not in _QT4059))
                        except (_zerr, PluginError, _serr, ValueError): wrld_sigs[key] = sha256_bytes(body)
            pos += 24 + size
    return found, land, wrld_sigs
def _groups(path):
    data = rbytes(path)
    sums = {}
    over = {}
    wrld_sigs = {}
    try:
        pos = (head := read_tes4(io.BytesIO(data), len(data)))["start"]
        names = cfl((*head["masters"], pn_of(path)))
        while lgt(data, pos):
            tag, size, label = _upf("<4sI4s", data, pos)
            ban(tag != b"GRUP" or size < 24 or llt(data, pos + size), "not a top-level group")
            sums[key] = gs(sums, key := dec_l(label)) + sha256_bytes(memoryview(data)[pos + 24:pos + size])
            if head["masters"] and key in _TYPES:
                ov, land, ws = _overrides(data, pos + 24, pos + size, names, want_land=(key == "WRLD" and "LAND" in _TYPES))
                over.setdefault(key, set()).update(ov)
                if land: over.setdefault("LAND", set()).update(land)
                wrld_sigs.update(ws)
            pos += size
        return [head["flags"], head["masters"], sha256_bytes(memoryview(data)[:head["start"]])], sums, over, wrld_sigs
    except _E_VS: return [sha256_bytes(data)], None, {}, {}
def code_files(names):
    seen = {}
    todo = list(names)
    for name in todo:
        if name in seen or nisf(path := Path(ROOT, "tools", name + ".py")): continue
        seen[name] = hash_file(path)
        todo += _QR104.findall((text := rtext(path))) + [m for line in _QR105.findall(text) for m in _QR106.findall(line)]
    return {'~tools/%s.py' % n: seen[n] for n in sorted(seen)}
def program(): return sha256_json(lmap(hash_file, sorted((ROOT / "tools").glob("*.py"))))
def _bsa_for(b, s): return b == s or b == s + " - textures" or b.startswith(s + " - ")
_LOOT_DLL_CACHE = {}
_LOOT_DLL_RE = _rc(r"skse/plugins/([^/'\"\s)]+\.dll)", _RI)
def inputs(ctx, tool, trees=None, **facts):
    _b0 = (rows := {}).update
    _c0 = (rule := tool if is_dict(tool) else RULES[tool]).get
    if _c0("types") or _c0("files"):
        found = winners(rule, trees := trees or scan(ctx))
        names = {}
        implicit = __import__("modops").implicit_game_plugins(ctx) if ga(ctx, "game") else BASE_PLUGINS
        wanted = _rc("(?m)^(?:" + _c0("files", "(?!)") + ")")
        active_set = set((active := uniq((map(cf, (*implicit, *active_plugins_list(ctx.profile_dir)))))))
        def _st(n): return n.rsplit(".", 1)[0]
        active_stems = {_st(n) for n in active if "." in n}
        inactive_stems = {_st(n) for n in found if n.endswith(PLUGIN_EXTS) and n not in active_set and "." in n}
        ini_vals = {}
        extra_bsas = set()
        if _c0("bsa") and gne(rule, "files", "."):
            def _arc_ini(p, dst=None):
                if nisf(p): return
                try:
                    sec = ""
                    for ln in dec_sr(p.read_bytes()).splitlines():
                        if not (s := ln.strip()) or s.startswith(_QT109): continue
                        if s.startswith("[") and "]" in s: sec = scf(s[1:s.index("]")])
                        elif sec == "archive" and "=" in s and (kl := scf((kv := s.split("=", 1))[0])) in _QT110:
                            vs = [scf(x) for x in kv[1].split(",") if x.strip()]
                            if dst is not None: dst[kl] = vs
                            else: extra_bsas.update(vs)
                except OSError: pass
            for p in ([Path(g, "Skyrim_Default.ini")] if (g := ga(ctx, "game")) else []) + [
                    Path(d, fn) for d, fns in ((ga(ctx, "ini"), _QT108), (ga(ctx, "profile_dir"), _QT107)) if d for fn in fns]:
                _arc_ini(p, ini_vals)
            p_inis = {rel[:-4]: Path(path) for _, rws in trees for rel, path, *_ in rws
                      if "/" not in rel and rel.endswith(".ini") and rel[:-4] in active_stems}
            for nm in active:
                if (ip := p_inis.get(_st(nm) if "." in nm else "")) is not None: _arc_ini(ip)
        ini_bsas = {a for items in ini_vals.values() for a in items} | extra_bsas
        has_ini_arc = bool(ini_vals or extra_bsas)
        game_data = cf((gm(ctx, "Data")).resolve()) if ga(ctx, "game") else ""
        touched = {}
        touched_sigs = {}
        whole = geq(rule, "types", ["*"])
        for name in active:
            if name in found and (types := _c0("types")):
                p, sz, mt, ino, *rest = found[name]
                head, sums, over, wsigs = g if leq((g := _once("plugin", p, sz, mt, _groups, ctx, ino, rest[0] if rest else 0)), 4) else (*g, {})
                if types == ["*"] or sums is None or (hits := [sums[t] for t in types if t in sums]): names[name] = 0
                else: continue
                whole |= sums is None
                for key in {k for t in types for k in gt(over, t)}:
                    push(touched, key, name)
                    if key in wsigs: push(touched_sigs, key, wsigs[key])
                rows[name] = sha256_json([head, sitems(sums) if types == ["*"] and sums else hits if sums else ""])
        rows["~plugin order"] = sha256_json(list(names) if whole else [
            (k, v) for k, v in sitems(touched)
            if lgt(v, 1) and not (leq(gt(touched_sigs, k), len(v)) and leq(set(touched_sigs[k]), 1))])  # order matters only when overrides differ
        ml_dlls = None
        if rule is RULES.get("loot") and (mo2 := ga(ctx, "mo2")) and isf(ml := Path(mo2, 'modops/loot-data/Skyrim Special Edition/masterlist.yaml')):
            try:
                if (key := (str(ml), (st := ml.stat()).st_mtime_ns, st.st_size)) not in _LOOT_DLL_CACHE:
                    _LOOT_DLL_CACHE.clear()
                    _LOOT_DLL_CACHE[key] = frozenset(map(cf, _LOOT_DLL_RE.findall(ml.read_text(encoding="utf-8", errors="ignore"))))
                ml_dlls = _LOOT_DLL_CACHE[key]
            except OSError: pass
        for name, (path, size, mtime, ino, *rest) in found.items():
            if name in rows or name.endswith(PLUGIN_EXTS) and nrm(wanted, name): continue
            if ml_dlls is not None and wraps(name, "skse/plugins/", ".dll") and vnin(name.rsplit("/", 1), -1, ml_dlls): continue
            if name.endswith(".bsa"):
                if gne(rule, "files", "."):
                    if (inner := _once("bsa", path, size, mtime, lambda p_: try_or(lambda: jn(sorted(map(cfn, bsa_inventory(p_)))), None, _E_OVS), ctx,
                            ino, rest[0] if rest else 0)) is not None and nrx(wanted, inner): continue
                    b = name[:-4]
                    if (name not in ini_bsas and nany(_bsa_for(b, s) for s in active_stems)
                            and (has_ini_arc or any(_bsa_for(b, s) for s in inactive_stems))
                            and not (inner is None and game_data and cf(Path(path).parent.resolve()) == game_data)): continue
            rows[name] = f"{size}:{mtime}"
        bsa_names = [r[:-4] for r in rows if r.endswith(".bsa")]
        if _c0("bsa"): rows["~archive order"] = sha256_json([n for n in active if (s := _st(n))
                and any(_bsa_for(b, s) for b in bsa_names)])  # an archive loads with its plugin
        read = [n for n in rows if n not in names and n in found and (ng(rule, "by_time") or sub2(found, n, 1) <= HASH_MAX and n.endswith(TEXT))]
        if (store := m2(ctx, 'modops/tool-inputs/content.json')) not in _SUMS: _SUMS[store] = read_json_dict(store)
        known = _SUMS[store]
        norm = [(f[0], f[1], f[2], f[3], f[4] if lgt(f, 4) else 0) for n in read for f in (found[n],)]
        fresh = [r for r in norm if _racily_clean(*r[2:]) or (v := glist(known, r[0]))[:3] != list(r[1:4])
                 or not ((lgt(v, 4) and veq(v, 4, r[4])) or (nv(r, 4) and lge(v, 4)))]
        sums = dict(zip(plk(fresh, 0), _POOL.map(lambda f: hash_file(f[0]), fresh)))
        known.update(settled := {p: [sz, mt, ino, sums[p], chg] for p, sz, mt, ino, chg in fresh if not _racily_clean(mt, ino, chg)})
        if settled and not gaf(ctx, "dry"):
            alive = {row[1] for _, tr_ in trees for row in tr_}
            try: arb_p(store, _jdumps({p: v for p, v in known.items() if p in alive}).encode("utf-8", "surrogatepass"))
            except OSError: pass
        _b0(zip(read, (sums.get(r[0]) or sub2(known, r[0], 3) for r in norm)))
        for name in (n for n in read if n.startswith("seasons/")):  # the game lists records of LOD's own plugins too, once there are some: no reason to make LOD again
            rows[name] = sha256_bytes(b"\n".join(l for l in rbytes(sub2(found, name, 0)).splitlines() if l.strip() and l[:1] != b";" and nrx(_LOD_SWAP, l)))
        for name in (n for n in read if n in _QT111):
            rows[name] = sha256_bytes(rbytes(sub2(found, name, 0)).removeprefix(b"\xef\xbb\xbf"))
        if rule is RULES.get("grass"):
            ig_r = gt(rule, "ignore")
            bh = {r[0]: r[1] for ow, tr_ in trees if not (ig_r and _owned(ow, ig_r)) for r in tr_ if r[0].endswith("_swap.ini")}
            bl = [(rb, sha256_bytes(b"\n".join(kb))) for rb in sorted(bh)
                  if (kb := [ln.strip() for ln in try_or(lambda p=bh[rb]: rbytes(p).splitlines(), (), OSError)
                             if ln.strip() and ln.strip()[:1] != b";" and re.search(rb"(?i)\b(?:GRAS|LTEX)\b|grass|landscape", ln)])]
            if bl: rows["~bos_grass"] = sha256_json(bl)
    for key, folder in (("root", ga(ctx, "game")), ("profile", ctx.profile_dir), ("config", ROOT / "config")):
        if not (pattern := _c0(key)): continue
        for p in [*(sdir(folder) if isd(folder := Path(folder)) else ()), *[m2(ctx, "ModOrganizer.ini")] * (key == "profile")]:
            if isf(p) and _rmatch(pattern,
                    ncf(p)): rows['~{}/{}'.format(key, ncf(p))] = sha256_bytes(_MO2_UI.sub(b"",
                            p.read_bytes())) if p.name == "ModOrganizer.ini" else hash_file(p)
    _b0(code_files(gt(rule, "code")))
    if pins := _c0("pins"): _b0({f"~pin {n}": sha256_json(__import__("modops_toolpins").TOOL_PINS[n]) for n in pins})
    for name, (file, *keys) in gd(rule, "facts").items():  # one value from a receipt in the profile folder
        value = read_json_or(pf(ctx, file), {})
        for k in keys: value = og(value, k)
        rows[f"~{name}"] = sha256_json(value)
    if keys := _c0("catalogue"): _b0({f"~catalogue {k}": sha256_json((read_json_or(ctx.catalogue, {}) if ga(ctx,
        "catalogue") else {}).get(k)) for k in keys})
    if _DISK_DIRTY and not gaf(ctx, "dry"): _disk_save(ctx)
    return {**rows, "~rule": sha256_json([SCHEMA, rule]), **{f"~fact {k}": sha256_json(v) for k, v in facts.items()}}
digest = sha256_json
def changed(was, now):
    return f"{len(keys)} input(s) changed, first: {keys[0].lstrip('~')}" if (keys := sorted(k for k in {**was, **now} if gne(was, k, now.get(k)))) else ""
def damaged(folder, files, *, ctx=None):
    if ndict(files) or not files: return "its receipt lists no files"
    root = Path(folder)
    if (cp := mo2 / 'modops/tool-inputs/stat-hashes.marshal' if (mo2 := m2(ctx) if ctx is not None and ga(ctx, "mo2") else ( root.parent.parent
            if ncf(root.parent) == "mods" else None )) is not None else None) is not None: hash_cache(cp)
    files = {rel: d for rel, d in files.items() if not _rmatch(TABLE["moved_outputs"], cf(rel))}
    stop = threading.Event()
    def bad(rel):
        if stop.is_set(): return ""
        if try_or(lambda: hash_file(root.joinpath(*sp_s(str(rel)))) != cf(files[rel]), True, OSError):
            stop.set()
            return f"output file missing or changed: {rel}"
        return ""
    futs = [_POOL.submit(bad, rel) for rel in files]
    hit_rel = ""
    try:
        for fut in as_completed(futs):
            if msg := fut.result():
                hit_rel = msg
                break
    finally:
        stop.set()
        for fut in futs: fut.cancel()
        _wait_futures(futs)
    if cp is not None and ctx is not None and not gaf(ctx, "dry"): hash_cache(cp, save=True)
    return hit_rel
def _lists(ctx, tool): return m2(ctx, 'modops/tool-inputs', cf(_QR112.sub("-", tool)) + ".json")
def listed(ctx, tool): return k if is_dict(k := read_json_or(_lists(ctx, tool), {})) else {}
def keep_list(ctx, tool, known, stored, rows):  # the list only explains the next start, so a failed write is no failure
    try:
        if (fp := digest(rows)) not in known and not gaf(ctx, "dry"): arb_p(_lists(ctx, tool),
                jdump({**{k: v for k, v in known.items() if stored in (None, k)}, fp: rows}).encode("utf-8", "surrogatepass"))
    except OSError: pass
def why_changed(known, stored, rows, drop="~none"):
    if not stored: return "no receipt"
    if stored == digest(rows): return ""
    return 'receipt from another rule set or toolkit version' if ndict((old := known.get(stored))) else changed({k: v for k,
            v in old.items() if not (k.startswith(drop) and k not in rows)}, {k: v for k, v in rows.items() if not (k.startswith(drop) and k not in old)})
def decide(ctx, tool, stored, output="", *, rule=None, trees=None, start="RAN", **facts):
    label = g2(RULES, tool, "label", tool)
    pre = ga(ctx, "_pre_run_merkle") if rule is None and trees is None and not facts and not output else None
    if stored and is_dict(pre) and geq(pre, tool, stored):
        fp = stored
        why = ""
    else:
        known = listed(ctx, tool)
        try: fp = digest(rows := inputs(ctx, rule or tool, trees, **facts))
        except _E_OVTA as exc:
            fp = None
            why = "inputs unreadable: " + _err(exc)
        else:
            why = output if stored == fp else why_changed(known, stored, rows)
            keep_list(ctx, tool, known, stored, rows)
    status = start if why else "CURRENT"
    reason = why or "inputs and output unchanged"
    if why and start:
        ctx._pre_run_merkle = None
        if ga(ctx, "_scan_trees") is not None: ctx._scan_trees = None
    if start and (status == "RAN" or gg((g2(ga(ctx, "_go_report") or {}, "tools", label) or [{}])[-1], 'decision reason') != (status,
            reason)): __import__("modops").record_tool(ctx, label, status, reason)
    return fp, why
def mark(ctx):
    marks = {}
    trees = scan(ctx)
    for tool in (t for t, rule in RULES.items() if geq(gd(rule, "receipt"), "file", MARKS) and t not in getattr(ctx, "_tools_failed", ())):
        marks[tool] = digest(rows := inputs(ctx, tool, trees))
        keep_list(ctx, tool + "-mark", listed(ctx, tool + "-mark"), None, rows)
    write_json(pf(ctx, MARKS), marks)
def pre_run_merkle_snapshot(ctx, trees=None):
    trees = scan(ctx) if trees is None else trees
    pre = {}
    for t in (t for t, r in RULES.items() if geq(gd(r, "receipt"), "file", MARKS)):
        try: pre[t] = digest(inputs(ctx, t, trees))
        except _E_OVTA: pass
    ctx._pre_run_merkle = pre
    return dict(pre)
def _at(value, keys):
    for key in keys: value = og(value, key)
    return value
def pending(ctx):
    out = {}
    trees = scan(ctx)
    catalogue = read_json(ctx.catalogue)
    enabled = ordered_mods(ctx.profile_dir)
    for tool, rule in RULES.items():
        if not (at := rule.get("receipt")): continue
        mods = [n for n in enabled if _owned(n, [at["mod"]])] if "mod" in at else []
        if not _at(catalogue, gt(at, "enabled")) or "enabled" not in at and "mod" in at and not mods: continue
        receipt = read_json_or((mp(ctx, mods[-1]) if mods else pf(ctx)) / at["file"], {}) if mods or "mod" not in at else {}
        stored = receipt.get(at["field"]) if all(geq(receipt, k, v) for k, v in gd(at, "ok").items()) else None
        rows, (tried, *keys) = inputs(ctx, tool, trees, **({"lang": getattr(ctx, "lang", "zh")} if tool == "final_scan"
            else {"generator": catalogue["grass_generator"]}
            if tool == "grass" and gt_d(catalogue, "grass_generator") else {})), at.get("failed", [""])
        failed = _at(read_json_or(pf(ctx, tried), {}), keys) if tried else None
        if tool == "easynpc" and not mods:
            if g2(read_json_dict(pf(ctx, "modops-autogen.json")), "easynpc", "status") == "DISABLED": continue
            if gin((en_auto := read_json_dict(pf(ctx, "modops-easynpc-auto.json"))), "status",
                    _QT1002) or (geq(en_auto, "status", "FAILED") and BLAMES_INPUTS.search(gs_o(en_auto, "error"))): failed = en_auto.get("input_fingerprint")
        if failed and (failed == digest(rows) or not why_changed(listed(ctx, tool), failed, rows, "~fact ")): continue  # it ran on these very inputs and failed: the report says so, nothing to start
        if stored and stored == digest(rows): continue
        if why := why_changed(listed(ctx, tool + "-mark" * (veq(at, "file", MARKS))), stored, rows, "~fact "): out[tool] = why
    _disk_save(ctx)
    return out
def terrain_lod_stale(ctx, trees=None):
    trees = trees or scan(ctx)
    rule = RULES["xlodgen"]
    if not (times := [row[3] for owner, rows in trees if _owned(owner, [rule["output"]]) for row in rows if row[0].endswith(".dds")]): return ""
    times.extend(fmns(rec) for owner, _ in trees if _owned(owner, [rule["output"]]) and isf(rec := m2(ctx, "mods", owner, ".modops-autogen.json")) and read_json_or(rec, {}).get("tool_inputs"))
    built = max(times)
    ground = {name: max(row[2], os.stat(row[0]).st_ctime_ns) for name, row in winners(rule, trees).items() if "/" in name}  # an archive keeps old file times, so the creation time shows the install
    return 'terrain LOD of {} is older than {} of {} winning landscape textures, first: {}'.format(time.strftime('%Y-%m-%d', time.localtime(built / 1e9)),
            len(newer), len(ground), newer[0]) if (newer := sorted(n for n, at in ground.items() if at > built)) else ""
