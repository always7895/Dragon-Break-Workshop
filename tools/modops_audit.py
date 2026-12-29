import argparse, ast, contextlib, datetime as dt, json, os, re, time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import modops, modops_vfs_engine as v
from modops_shared import (
    _E_OV, _err, add_s, ap_d, cf, cf_end, cfeq, cfin, cfk, cfnin, enabled_mods, extcf, fmns, fmtime, fsz, g0, g2, ga,
    geq, gfl, gin, gis, gmap, gne, gnum, gs_s, gseq, gt1, gv, is_dict, is_list, is_num, is_text, isd, isf, j0, jc,
    jn, leq, load_consts, m2, mk, mp, nany, ncf, ng, nis, nisd, nsw, nsym, nv, nx, og, pf, qa_table, read_json,
    read_json_or as _read_json, relp, rtext, sha256_bytes, sl, stemcf, sub2, text_of, uniq, veq, vgt, vin, vne, vnin,
    vs, vt,
)
from json import dumps as _jdumps
from re import compile as _rcomp, search as _rsearch
from contextlib import suppress as _sup
load_consts(globals(), "audit_c")
_A = qa_table("audit")
CLOSURE_SCHEMA, GATEWAY = gv(_A, 'closure_schema gateway')
NET_CALLS = set(_A["net_calls"])
OPEN = set(_A["open_statuses"])
NET_MODULES = vt(_A, "net_modules")
CLEAN_RESULTS = vt(_A, "clean_results")
HOLISTIC_BLOCKERS = vt(_A, "holistic_blockers")
KNOWN_MISSING_PEX = {tuple(x) for x in _A["known_missing_pex"]}
_BASE_OFFICIAL = set(_A["base_official"])
_HW_KEYS, _UI_CODES, _RETIRE_CODES, _CHAR_V = (_A[k] for k in _QT100)
_SKIN_PARTS, _FALSY = gv(_A, 'skin_parts falsy')
URL_RE = _rcomp(sub2(_A, "regex", "url"))
HEX64 = _rcomp(sub2(_A, "regex", "hex64"))
SHELL_RE = _rcomp(sub2(_A, "regex", "shell"))
def _rx(pat, s): return _rsearch(pat, s, re.I)
def _is_str(n): return isinstance(n, ast.Constant) and is_text(n.value)
def _child(folder, relative):
    cur = Path(folder)
    for part in sl(relative).split("/"):
        if nisd(cur) or cur.is_symlink() or (cur := v._child(cur, part)) is None: return
    return cur if isf(cur) and nsym(cur) else None
def mod_order(ctx, rows):
    names = {cfk(r, "name"): r["name"] for r in rows}
    if isf(pf(ctx, "modlist.txt")):
        if ordered := [n for n in modops.ordered_mods(ctx.profile_dir) if cfin(n, names)]: return ordered
    return [r["name"] for r in sorted(rows, key=lambda r: g0(r, "priority"))]
def winning_file(ctx, order, relative, *, include_overwrite=True):
    found = None
    for name in order:
        if (p := _child(mp(ctx, name), relative)) is not None: found = (name, p)
    ow = _child(m2(ctx, "overwrite"), relative) if include_overwrite else None
    return ("<overwrite>", ow) if ow is not None else found
def load_closure(path):
    data = read_json(path)
    if gne(data, "schema", "modops.network-closure.v1"): raise ValueError("network-closure.json: wrong schema")
    return data
def host_status(host, closure):
    host = (host or "").casefold().strip("[]")
    return "STATIC_ALLOWED" if host in closure["hosts"] or any(map(host.endswith,
        closure["nexus_cdn_suffixes"])) else ("STATIC_OWNER_PAGE" if host in closure["owner_page_hosts"] else "STATIC_UNLISTED")
def url_host(text):
    try: return urlsplit(text).hostname if URL_RE.match(text) else None
    except ValueError: return
def literal(node, consts):
    if _is_str(node): return node.value
    if isinstance(node, ast.Name): return consts.get(node.id)
    return literal(node.values[0], consts) if isinstance(node, ast.JoinedStr) and node.values else (literal(node.left, consts) if isinstance(node,
        ast.BinOp) and isinstance(node.op, ast.Add) else None)
def module_consts(tree):
    out = {}
    for node in tree.body:
        if nis(node, ast.Assign): continue
        t = node.targets[0]
        val = node.value
        pairs = zip(t.elts, val.elts) if isinstance(t, ast.Tuple) and isinstance(val, ast.Tuple) else ((t, val),)
        out.update({a.id: b.value for a, b in pairs if isinstance(a, ast.Name) and _is_str(b)})
    return out
def call_name(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else ga(f, "id")
def _reads(node, mods): return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} - mods
def guarded(scope, consts, closure, arg, mods=frozenset()):
    names = _reads(arg, mods)
    for node in ast.walk(scope):
        if (isinstance(node, ast.Call) and call_name(node) == "startswith" and node.args
                and isinstance(node.func, ast.Attribute) and _reads(node.func.value, mods) & names
                and host_status(url_host(literal(node.args[0], consts) or ""), closure) == "STATIC_ALLOWED"):
            return True
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            vals = [x for s in sides for x in getattr(s, "elts", (s,))]
            if any(_reads(s, mods) & names for s in sides) and any(isinstance(x, ast.Constant) and x.value in closure["hosts"] for x in vals):
                return True
    return False
def net_imports(rel, tree):
    rows = []
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
            [f"{node.module}.{a.name}" for a in node.names] + [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
        )
        hit = sorted(set(names) & set(NET_MODULES))
        status = "NET_IMPORT_OUTSIDE_GATEWAY"
        if _is_str(node): hit, status = (["shell"] if SHELL_RE.search(node.value) else []), "NET_SHELL_OUTSIDE_GATEWAY"
        rows.extend(mk('file line module status', rel, node.lineno, m, status) for m in hit)
    return rows
def scan_source(rel, text, closure):
    tree = ast.parse(text, filename=rel)
    gateway = Path(rel).stem in (GATEWAY, GATEWAY + "_slice")
    consts = module_consts(tree)
    parents = {}
    nodes = list(ast.walk(tree))
    mods = {(a.asname or a.name).split(".")[0] for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for node in nodes:
        for child in ast.iter_child_nodes(node): parents[child] = node
    req_names = {t.id for n in nodes if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                 and call_name(n.value) == "Request" for t in n.targets if isinstance(t, ast.Name)}
    sites = []
    literals = []
    for node in nodes:
        if _is_str(node):
            for url in URL_RE.findall(node.value):
                if host := url_host(url):
                    st = host_status(host, closure)
                    literals.append(mk('file line host status', rel, node.lineno, host, "OWNER_PAGE_LINK" if st == "STATIC_OWNER_PAGE" else st))
        if gateway or not (isinstance(node, ast.Call) and (name := call_name(node)) in NET_CALLS and node.args): continue
        arg = node.args[0]
        if name == "urlopen" and (isinstance(arg, ast.Call) and call_name(arg) == "Request" or isinstance(arg, ast.Name) and arg.id in req_names):
            continue
        text_arg = literal(arg, consts)
        host = text_arg if name.endswith("Connection") else url_host(text_arg or "")
        scope = node
        while scope in parents and nis(scope, (ast.FunctionDef, ast.AsyncFunctionDef)): scope = parents[scope]
        st = host_status(host, closure) if host else ("GUARDED" if guarded(scope, consts, closure, arg, mods) else "DYNAMIC_UNGUARDED")
        sites.append(mk('file line call host status', rel, node.lineno, name, host, st))
    return sites, literals, [] if gateway else net_imports(rel, tree)
def audit_pins(rel, data):
    rows = []
    def walk(obj, path, key, pending=False):
        if is_dict(obj):
            for k, val in obj.items(): walk(val, f"{path}/{k}", k, geq(obj, "pin_status", "OWNER_PIN_REQUIRED"))
        elif is_list(obj):
            for i, val in enumerate(obj): walk(val, f"{path}/{i}", key, pending)
        elif cf(key).replace("-", "_").endswith("sha256"):
            val = text_of(obj)
            st = ("VALID" if HEX64.fullmatch(val) else "PENDING_OWNER_PIN" if "OWNER_PIN_REQUIRED" in val or (pending and not val)
                  else "MISSING_PIN" if obj is None else "INVALID_PIN")
            ap_d(rows, 'file pointer status', rel, path, st)
    walk(data, "", "")
    return rows
def remediate(row, closure):
    plan = gmap(closure, "remediation")
    _c0 = row.get
    what = _c0("pointer") or _c0("call") or _c0("module") or _c0("host")
    note = plan.get(f"{row['file']}#{what}") or (None if veq(row, "status", "DYNAMIC_UNGUARDED") else plan.get(row["status"]))
    if note: row["remediation"] = note
    return bool(note)
def verify(tools_dir, config_dir, closure=None):
    tools_dir, config_dir = Path(tools_dir), Path(config_dir)
    closure = closure or load_closure(config_dir / "network-closure.json")
    pys = sorted(tools_dir.rglob("*.py"))
    jss = sorted(config_dir.rglob("*.json"))
    if not pys or not jss: raise FileNotFoundError('nothing to scan in {} / {}'.format(tools_dir, config_dir))
    sites = []
    literals = []
    pins = []
    imports = []
    for py in pys:
        s, l, i = scan_source(relp(py, tools_dir.parent), py.read_text("utf-8-sig"), closure)
        sites.extend(s)
        literals.extend(l)
        imports.extend(i)
    for js in jss:
        if js != config_dir / "network-closure.json":
            pins.extend(audit_pins(relp(js, config_dir.parent), read_json(js)))
    counts = Counter(r["status"] for r in sites + literals + pins + imports)
    open_lits = [r for r in literals if vin(r, "status", OPEN)]
    open_pins = [r for r in pins if vne(r, "status", "VALID")]
    open_rows = [r for r in sites + imports if vin(r, "status", OPEN)] + open_lits + open_pins
    return mk('schema verdict counts hosts_seen call_sites open_literals open_pins net_imports undocumented_open unresolved_hosts',
        CLOSURE_SCHEMA, "OPEN" if OPEN & set(counts) else "CLOSED", dict(sorted(counts.items())),
        sorted({r["host"] for r in sites + literals if r["host"]}), sites, open_lits, open_pins, imports,
        sum(not remediate(r, closure) for r in open_rows), closure["unresolved_hosts"],
    )
def _safe(fn, err=None):
    try: return fn()
    except Exception as exc: return {"status": "ERROR", "error": _err(exc)} if err is None else err
def _past(val):
    with _sup(ValueError, TypeError, OSError):
        t = val if is_num(val) else dt.datetime.fromisoformat(val or "").timestamp()
        return t if 0 < t <= time.time() else None
def _last_clean_run(ctx):
    prof = Path(ctx.profile_dir)
    out = []
    for name, key, ok in (("verify", "result", CLEAN_RESULTS), _QN101):
        doc = _read_json(f := prof / f"modops-{name}.json") or {}
        if t := _past(doc.get("last_clean_verify")): out.append(t)
        if gin(doc, key, ok):
            with _sup(OSError): out.append(fmtime(f))
    return max(out, default=None)
def _vfs_roots(ctx):
    roots = ([("<game Data>", Path(ctx.game, "Data"))] if ga(ctx, "game") else []) + [
        (m, mp(ctx, m)) for m in modops.ordered_mods(ctx.profile_dir)
    ] + [("<overwrite>", m2(ctx, "overwrite"))]
    return [(m, r) for m, r in roots if isd(r) and nsym(r)]
def _dll_removed(ctx, dx, log):
    from modops_autodebug import SYSTEM_DLLS
    name = text_of(dx.get("module")).replace("/", "\\").rsplit("\\", 1)[-1].casefold()
    if gne(dx, "faulting", "skse_plugin") or name in SYSTEM_DLLS or not enabled_mods(ctx.profile_dir): return False
    if name not in (rtext(Path(log)).casefold().partition("skse plugins")[2] or name): return False
    here = [p for _, r in _vfs_roots(ctx) for p in (r / "SKSE/Plugins").rglob("*.dll")]
    return name not in v._folded(p.name for p in (*here, *Path(ctx.game).glob("*.dll")))
def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_stability import latest_crash
    log = og(latest_crash(ctx), "log")
    dx = lg.diagnose_crash_log(log, since=_last_clean_run(ctx))
    if geq(dx, "status", "DIAGNOSED") and ng(dx, "stale") and _dll_removed(ctx, dx, log): dx["status"] = "RESOLVED_BY_CHANGE"
    return dx
def choices(ctx):
    import modops_hardware as hw, modops_size, modops_stability as st
    pc = st._try(st._tune_hardware, {})
    ram = st._try(lambda: round(hw.memory_status().total_phys / hw.GIB))
    size = st._try(lambda: modops_size.selected_size(ctx, read_json(ctx.catalogue)))
    return {"language": ga(ctx, "lang"), "size": size, **{"hardware " + k: pc.get(k) for k in _HW_KEYS}, "hardware ram": ram}
def arrived(ctx, since):
    size = og(_read_json(pf(ctx, "modops-size.json")), "size")
    mods = mp(ctx)
    rows = [e for e in read_json(ctx.catalogue)["entries"]
            if geq(e, "kind", "nexus") and gt1(e, "enabled") and not (isinstance(size, int) and isinstance(e.get("tier"), int) and vgt(e, "tier", size))]
    waiting = gmap(_read_json(pf(ctx, "modops-saves.json")) or {}, "waiting")
    missing = [e for e in rows if nisd(mods / e["name"]) and vnin(e, "name", waiting)]
    new = []
    now = time.time()
    growing = False
    for path in (Path(e.path) for folder in modops._watch_folders(ctx) for e in os.scandir(folder) if isf(e) and fmtime(e) > since):
        if cf_end(path.name, (*modops.PARTIAL_SUFFIXES, ".aria2")): growing |= fmtime(path) > now - 600
        elif modops._archive_ext(path) and (missing if not path.suffix else any(
            vs(e, "modid") in _QR102.findall(path.stem)
            and gs_s(_read_json(mods / e["name"] / ".modops-install.json") or {}, "fileid") != gs_s(e, "fileid") for e in rows
        )): new.append(path)
    return sorted(p.name for p in new), missing, growing or any(fmtime(p) > now - 60 for p in new)
def files_changed(ctx):
    import modops_fastpath as fastpath
    memo_path = pf(ctx, "modops-ready-files.json")
    seal = pf(ctx, fastpath.RECEIPT)
    rows = [fmns(seal) if isf(seal) else 0]
    for mod in enabled_mods(ctx.profile_dir):
        with os.scandir(mp(ctx, mod)) as found:
            rows.append([mod, sorted([e.name, isf(e) and (fsz(e), fmns(e))] for e in found if e.name != "meta.ini")])
    top = sha256_bytes(_jdumps(rows).encode())
    memo = _read_json(memo_path) or {}
    if gne(memo, "top", top) or not 0 <= time.time() - memo["at"] < 86400:
        memo = {"top": top, "at": time.time(), "why": fastpath.untested(ctx).rpartition("first: ")[2]}
        modops.write_json(memo_path, memo)
    return memo["why"]
def receipt_state_hash(mo2_root, profile):
    prof = Path(mo2_root, "profiles", profile)
    ini = Path(mo2_root, "ModOrganizer.ini")
    try:
        (prof / "plugins.txt").stat()
        (prof / "modlist.txt").stat()
        game = _QR103.search(ini.read_text("utf-8-sig") if isf(ini) else "")
        base = v._folded(modops.implicit_game_plugins(argparse.Namespace(game=game and Path(game[1]))))
        return sha256_bytes(_jdumps([[p for p in modops.active_plugins_list(prof) if cfnin(p, base)], enabled_mods(prof)]).encode())
    except _E_OV: return ""
def run_doctor(ctx):
    import modops_ready
    qa = _safe(lambda: holistic_qa(ctx))
    play = modops_ready.gate(ctx)
    done = _read_json(pf(ctx, "modops-done.json")) or {}
    seen = {w for d in (gmap(qa, "dimensions")).values() for w in gseq(d, "warnings")}
    blockers = play["blockers"] + [c for c in HOLISTIC_BLOCKERS if c in seen]
    return mk('schema profile ready_to_play done holistic_qa live_counterexamples',
        "modops.doctor.v2", ctx.profile, {**play, "ready": not blockers, "blockers": blockers}, {k: done.get(k) for k in _QT104}, qa,
        _safe(lambda: v.live_counterexamples(ctx)),
    )
def quest_script_audit(ctx):
    from modops_autodebug import vmad_script_names
    from modops_sort import script_conflicts
    loose, bsa, where, win, bad = {}, set(), {}, {}, (*v._READ_Z, KeyError)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):
        if (low := ncf(q)) == "scripts" and isd(q):
            loose.update({stemcf(p): p for p in q.iterdir() if extcf(p) == ".pex"})
        elif low.endswith(v.PLUGIN_EXTS) and isf(q): where[low] = q
        elif low.endswith(".bsa"):
            bsa.update(n[8:-4] for n in v.bsa_paths(q) if n.startswith("scripts/") and n.endswith(".pex"))
    for name in modops.active_plugins_list(ctx.profile_dir):
        with _sup(*bad), v._plugin(where[name.casefold()]) as (f, size, h):
            for pos, _k, flags, fid, end, _d in v.iter_records(f, size, h["start"], top={b"QUST"}):
                win[v.resolve_formid(fid, h["masters"], name)] = (name, fid, flags, v._record_body(f, pos, end, flags))
    deleted, scripts, known, missing, corrupt = ['{}:{:08X}'.format(n, i) for n, i, fl, _ in win.values() if fl & 0x20], {}, [], [], []
    for (origin, _o), (_n, _i, _fl, body) in win.items():
        if body is None: continue
        with _sup(*bad):
            for n in (n.casefold() for _, vm in v.iter_subrecords(body, wanted={b"VMAD"}) for n in vmad_script_names(vm)):
                add_s(scripts, n, origin)
    for n in sorted(scripts):
        if n not in loose and n not in bsa: (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        with _sup(OSError, KeyError), loose[n].open("rb") as f:
            if f.read(4) not in (v.PEX_MAGIC, v.PEX_MAGIC[::-1]): corrupt.append(n)
    older = ['{}: {} beats {} ({})'.format(r['script'], r['winner'], r['expected'], r['rule'])
             for r in script_conflicts(mp(ctx), modops.ordered_mods(ctx.profile_dir)) if vne(r, "winner", r["expected"])]
    st = "FAIL" if deleted or corrupt else "WARN" if missing or older else "INFO" if known else "PASS"
    return mk('status quests_checked scripts_checked deleted_quests missing_pex known_missing corrupt_pex older_scripts',
        st, len(win), len(scripts), deleted, missing, known, corrupt, older,
    )
def vfs_pbr_clobbers(ctx, order=None):
    seen = {}
    mods_dir = mp(ctx)
    for m in (m for m in order or modops.ordered_mods(ctx.profile_dir) if not _rx(r"output|^modops - ", m)):
        pbr = isd(root := mods_dir / m) and (
            _rx(r"\b(?:true\s*pbr|pbr(?:ed)?)\b", m) or any(ncf(q) == "pbrnifpatcher" and isd(q) for q in root.iterdir())
        )
        for rel in (relp(f, root).casefold() for f in (root / "textures").rglob("*.dds")):
            if (pbr or rel in seen) and nsw(rel, _QT105):
                seen[rel] = None if pbr else m
    by = Counter(filter(None, seen.values()))
    return {"clobbered_files": by.total(), "top_clobberers": [m for m, _ in by.most_common(5)]}
def holistic_qa(ctx):
    import modops_sort as so, modops_stability as st_mod
    prof = Path(ctx.profile_dir)
    order = v.ordered_mods(ctx.profile_dir)
    mods_dir = mp(ctx)
    def st(bad, warn=False, known=True, info=False, **kw):
        return {"status": "FAIL" if bad else "WARN" if warn else "INFO" if info else "PASS" if known else "UNKNOWN", **kw}
    win = lambda rel: winning_file(ctx, order, rel)
    rj = lambda name: _read_json(prof / f"modops-{name}.json") or {}
    off = _safe(lambda: so.vfs_ui_map_guard(ctx.mo2, order[::-1])[1], {})
    def hit(*codes): return sorted(m for m, c in off.items() if c in codes)
    def mod(pat): return nx((mods_dir / m for m in order if _rx(pat, m)))
    def pick_on(pairs): return [k for k, on in pairs if on]
    def opt(k, val): return {k: val} if val else {}
    dr, c1, tex, vg = (rj(n) for n in _QT106)
    ds = dr.get("status")
    udr = g2(dr, "udr", "by_plugin")
    vanilla = ds == "WARN" and udr is not None and v._folded(udr) <= v._folded([*v._implicit(ctx), "ccBGSSSE001-Fish.esm"])
    gfx = []
    trp = mod(r"\btheo.?s render pipeline\b")
    pandora = mod(r"^pandora output$")
    ui = hit(*_UI_CODES)
    if trp:
        ini, usr = (w[1] if (w := win(f"skse/plugins/theosrenderpipeline{x}ini")) else None for x in _QT107)
        low, usr = (so._read_low(f) if f else "" for f in (ini or nx(trp.rglob("TheosRenderPipeline.ini")), usr))
        sharp = _QR108.search(usr if _rsearch(r"(?m)^\s*sharpening\s*=", usr) else low)
        gfx = pick_on((("TRP_DLL", nany(trp.rglob("*.dll"))), ("TRP_INI_NEURAL", "neuralrenderingenabled" not in low),
                       ("TRP_DOUBLE_SHARPENING", bool(sharp)),
                       ("TRP_LANG_ZH_TW", getattr(ctx, "lang", "zh") != "en" and nany(trp.rglob("zh-TW.ini")))))
    act_list = _safe(lambda: modops.active_plugins_list(prof), ())
    cs = _read_json(w[1]) if (w := win("skse/plugins/communityshaders/settingsuser.json")) else None
    if is_dict(cs) and _QR109.match(gs_s(cs, "Version")):
        hdr = g2(rj("hardware-report"), "display", "hdr_active")
        en = g2(cs, "HDR Display", "enableHDR") is True
        act_txt = "\n" + jn(act_list).casefold() + "\n"
        wx = any(_rx(r"^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\.esp)", p) for p in act_list)
        gfx += pick_on((
            ("CS_HDR_DISABLED_ON_HDR_DISPLAY", hdr is True and not en), ("CS_HDR_ENABLED_ON_SDR_DISPLAY", hdr is False and en),
            ("LUX_HDR_ON_SDR_DISPLAY", hdr is False and "\nlux - hdr.esp\n" in act_txt),
            ("CS_PHYSICAL_SKY_WEATHER_CONFLICT", wx and g2(cs, "Disable at Boot", "PhysicalSky") is not True),
        ))
    wq = rj("world") or rj("worldqa")
    vf = _safe(lambda: next(
        (x for d in (gmap(wq, "evidence"), wq)
         for x in (g2(d, "frame_metrics", "visual_fidelity"),
                   *(g2(s, "image", "visual_fidelity") for s in reversed(gseq(d, "screenshots")) if is_dict(s)))
         if is_dict(x)), {}), {})
    adv = _safe(lambda: [f for f in sub2(wq["advisor"], "summary", "warnings") if f in _CHAR_V], [])
    gfx = uniq([*gfx, *(f for k in _QT110 for f in (gseq(vf, k)) if is_text(f)), *adv])
    pbr = _safe(lambda: vfs_pbr_clobbers(ctx, order), {"clobbered_files": 0, "top_clobberers": []})
    hair = hit("ORPHAN_HAIR_PATCH")
    ca = "meshes/actors/character/character assets/"
    roots = _vfs_roots(ctx)
    def bsa_sk(rel): return any(rel in v.bsa_paths(q) for _, r in roots for q in r.glob("*.bsa"))
    skel = {n: any(win(r) is not None or bsa_sk(r) for r in (f"{ca}{n}.nif", *((ca[:-1] + " female/skeleton_female.nif",) if n == "skeleton_female" else ())))
            for n in _QT111}
    oar_vals = st_mod._tune_values(st_mod._tune_text(w[1])[0]) if (w := win("skse/plugins/openanimationreplacer.ini")) else {}
    fsmp_dll = win("skse/plugins/hdtsmp64.dll")
    aw = pick_on((("OAR_PRELOADING_ENABLED", cfin((oar_vals.get(_QT112) or [""])[-1].strip('"'), _FALSY)),
                  ("SMP_PHYSICS_DLL_MISSING", bool(mod(r"\b(?:vanilla hair remake smp|hdt[\s-]?smp|fsmp)\b") and not fsmp_dll))))
    def wind_bad():
        wd = gmap(_read_json(win("skse/plugins/hdtskinnedmeshconfigs/configs.json")[1]) or {}, "wind")
        return gis(wd, "enabled") and float(gnum(wd, "windStrength")) > 0.1
    def low_mass():
        dirs = {relp(x.parent, r) for m, r in roots if "vanilla hair remake" in m.casefold() for x in r.rglob("*.xml")}
        won = {(d, ncf(x)): x for d in dirs for _, r in roots for x in (r / d).glob("*.xml")}
        xml = _QR113.sub("", j0((rtext(x) for x in won.values())))
        mass = [float(n) for n in _QR114.findall(xml)]
        return not mass or any(0 < n <= 0.2 for n in mass)
    if mod(r"\bvanilla hair remake\b") and fsmp_dll and _safe(wind_bad, False) and _safe(low_mass, True): aw.append("FSMP_WIND_EXPLOSION")
    def fam(m): return _QR115.sub("", m.casefold())
    def skin_bad(g):
        h, b, *sk = (win('textures/actors/character/{}/{}{}.dds'.format(g, g, p)) for p in _SKIN_PARTS)
        return h and b and fam(h[0]) != fam(b[0]) or any(s and fsz(s[1]) <= 256 for s in sk) and any(x and not _rx("bnp", x[0]) for x in (h, b))
    act = v._folded(act_list)
    big = lambda w: w and fsz(w[1]) > 200_000
    def tri_hi(w): return w and (v._u32(b, 8) > 2000 if leq(b := w[1].read_bytes()[:12], 12) and b.startswith(b"FRTRI003") else big(w))
    ft, fh = (win(ca + "femalehead." + x) for x in _QT116)
    def hph(): return ft and (tri_hi(ft) or _rx(r"\b(?:for\s+hph|with\s+high\s+poly\s+head)\b", ft[0])) and ("high poly head.esm" not in act and not big(fh))
    want = act - _BASE_OFFICIAL
    pmap = {k: Path(e.path) for _, r in (roots if want else ()) for e in _safe(lambda r=r: list(os.scandir(r)), ())
            if (k := ncf(e)) in want and e.is_file(follow_symlinks=False)}
    def npc7(p):
        if (fp := pmap.get(p)) is None: return False
        with v._plugin(fp) as (f, n, h):
            m = h["masters"]
            return any(k == b"NPC_" and (i & 0xFFFFFF) == 7 and (i >> 24) < len(m) and cfeq(m[i >> 24], "skyrim.esm")
                       for _p, k, _f, i, _e, _d in v.iter_records(f, n, h["start"], top={b"NPC_"}))
    cw = pick_on((
        ("SKIN_HEAD_BODY_MISMATCH", any(_safe(lambda g=g: skin_bad(g), False) for g in _QT117)),
        ("ORPHAN_HPH_ASSET", _safe(hph, False)),
        ("PLAYER_NPC_OVERRIDE", any(_safe(lambda p=p: npc7(p), False) for p in sorted(want))),
    )) + [f for f in gfx if f in _CHAR_V]
    def rules(j): return d if is_list(d := _safe(lambda: _read_json(j))) else ([d] if d else ())
    pw = pick_on((
        ("RFR_LEGACY_BOS_TARGET", bool(win("skse/plugins/po3_baseobjectswapper.dll") and _safe(
            lambda: any(is_dict(t) and _QR118.match(gs_s(t, "target"))
                        for _, r in roots for d in r.iterdir() if isd(d) and ncf(d) == "runtimefileresolver"
                        for j in d.glob("*.json") for t in rules(j)), False))),
        ("KNOWN_CTD_DLL_WHEREABOUTS", bool(win("skse/plugins/whereabouts.dll"))),
    ))
    leaks = hit("FEMALE_ANIM_SHARED_LEAK")
    dims = mk('mods conflicts graphics patches animations textures characters quests audio_ui',
        st(False, retired_duplicates=hit(*_RETIRE_CODES)), st(ds == "FAIL", ds not in _QT119 and not vanilla, bool(dr), vanilla),
        st(geq(c1, "status", "FAIL"), bool(gfx), bool(c1 or trp or gfx), missing=gfx, **opt("visual_fidelity", vf)),
        st(geq(vg, "status", "FAIL") or gfl(vg, "ok"), geq(vg, "status", "WARN") or bool(vg.get("offenders") or pw),
                      bool(vg or pw), **opt("warnings", pw)),
        st(False, bool(leaks or aw or pandora and nany(pandora.rglob("*.hkx"))), leaks=leaks, **opt("warnings", aw)),
        st(geq(tex, "purple_gate", "FAIL"), (n := pbr["clobbered_files"]), n or gin(tex, "purple_gate", _QT120),
                       pbr_clobbered=n, pbr_clobberers=pbr["top_clobberers"]),
        st((kn := bool(order or ga(ctx, "game"))) and nv(skel, "skeleton"),
                         kn and nv(skel, "skeleton_female") or hair or bool(cw), kn or any(skel.values()),
                         orphan_hair_patches=hair, high_poly_hair=bool(mod(r"\b(?:vanilla hair remake|high poly vanilla hair)\b")
                         or win(ca + "hair/male/hairmaleimperial1.nif")), **skel, **opt("warnings", cw)),
        _safe(lambda: quest_script_audit(ctx)), st(bool(hit("CORRUPT_SWF")), bool(ui), mods=ui),
    )
    return {"dimensions": dims}
def static_findings(ctx):
    return _findings(_safe(lambda: holistic_qa(ctx)), _safe(lambda: v.live_counterexamples(ctx)))
def _findings(qa, live):
    dims = gmap(qa, "dimensions")
    out = ['{} {}: {}'.format(k, d.get('status'), jc(map(str, d.get('warnings') or d.get('missing') or ())) or 'see --json')
           for k, d in dims.items() if gin(d, "status", _QT121)]
    return out + [f"{r['id']} {r['problem']}" for r in live] if is_list(live) else [f"static checks: {live.get('error')}"]
def doctor_lines(rep):
    from modops_ready import gate_lines
    play = rep["ready_to_play"]
    found = _findings(rep["holistic_qa"], rep["live_counterexamples"])
    head = "YES" if play["ready"] else f"NO {play['blockers']}"
    return [f"[doctor] {line}" for line in (f"ready to play: {head}", *gate_lines(play), *(sub2(rep, "done", "summary_zh") or "").splitlines(), *found)]
