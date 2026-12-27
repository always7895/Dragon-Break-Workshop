"""Health check behind `doctor`, the network closure of the toolkit, and the hash of the installed set."""
import argparse, ast, contextlib, datetime as dt, json, os, re, time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import modops, modops_vfs_engine as v
from modops_shared import _err, enabled_mods, read_json, read_json_or as _read_json, sha256_bytes
_A = read_json(Path(__file__).resolve().parents[1] / "config" / "qa-tables.json")["audit"]
CLOSURE_SCHEMA, GATEWAY = _A["closure_schema"], _A["gateway"]
NET_CALLS, OPEN = set(_A["net_calls"]), set(_A["open_statuses"])
NET_MODULES, CLEAN_RESULTS, HOLISTIC_BLOCKERS = tuple(_A["net_modules"]), tuple(_A["clean_results"]), tuple(_A["holistic_blockers"])
KNOWN_MISSING_PEX, _BASE_OFFICIAL = {tuple(x) for x in _A["known_missing_pex"]}, set(_A["base_official"])
_HW_KEYS, _UI_CODES, _RETIRE_CODES, _CHAR_V = (_A[k] for k in ("hw_keys", "ui_codes", "retire_codes", "char_v_flags"))
_SKIN_PARTS, _FALSY = _A["skin_parts"], _A["falsy"]
URL_RE, HEX64, SHELL_RE = re.compile(_A["regex"]["url"]), re.compile(_A["regex"]["hex64"]), re.compile(_A["regex"]["shell"])
_rx = lambda pat, s: re.search(pat, s, re.I)
_is_str = lambda n: isinstance(n, ast.Constant) and isinstance(n.value, str)
def _child(folder, relative):
    cur = Path(folder)
    for part in relative.replace("\\", "/").split("/"):
        if not cur.is_dir() or cur.is_symlink() or (cur := v._child(cur, part)) is None: return None
    return cur if cur.is_file() and not cur.is_symlink() else None
def mod_order(ctx, rows):
    names = {r["name"].casefold(): r["name"] for r in rows}
    if (Path(ctx.profile_dir) / "modlist.txt").is_file():
        if ordered := [n for n in modops.ordered_mods(ctx.profile_dir) if n.casefold() in names]: return ordered
    return [r["name"] for r in sorted(rows, key=lambda r: r.get("priority", 0))]
def winning_file(ctx, order, relative, *, include_overwrite=True):
    found = None
    for name in order:
        if (p := _child(Path(ctx.mo2) / "mods" / name, relative)) is not None: found = (name, p)
    ow = _child(Path(ctx.mo2) / "overwrite", relative) if include_overwrite else None
    return ("<overwrite>", ow) if ow is not None else found
def load_closure(path):
    data = read_json(path)
    if data.get("schema") != "modops.network-closure.v1": raise ValueError("network-closure.json: wrong schema")
    return data
def host_status(host, closure):
    host = (host or "").casefold().strip("[]")
    if host in closure["hosts"] or any(map(host.endswith, closure["nexus_cdn_suffixes"])): return "STATIC_ALLOWED"
    return "STATIC_OWNER_PAGE" if host in closure["owner_page_hosts"] else "STATIC_UNLISTED"
def url_host(text):
    try: return urlsplit(text).hostname if URL_RE.match(text) else None
    except ValueError: return None
def literal(node, consts):
    if _is_str(node): return node.value
    if isinstance(node, ast.Name): return consts.get(node.id)
    if isinstance(node, ast.JoinedStr) and node.values: return literal(node.values[0], consts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add): return literal(node.left, consts)
    return None
def module_consts(tree):
    out = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign): continue
        t, val = node.targets[0], node.value
        pairs = zip(t.elts, val.elts) if isinstance(t, ast.Tuple) and isinstance(val, ast.Tuple) else ((t, val),)
        out.update({a.id: b.value for a, b in pairs if isinstance(a, ast.Name) and _is_str(b)})
    return out
def call_name(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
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
        hit, status = sorted(set(names) & set(NET_MODULES)), "NET_IMPORT_OUTSIDE_GATEWAY"
        if _is_str(node): hit, status = (["shell"] if SHELL_RE.search(node.value) else []), "NET_SHELL_OUTSIDE_GATEWAY"
        rows.extend({"file": rel, "line": node.lineno, "module": m, "status": status} for m in hit)
    return rows
def scan_source(rel, text, closure):
    tree, gateway = ast.parse(text, filename=rel), Path(rel).stem in (GATEWAY, GATEWAY + "_slice")
    consts, parents, nodes = module_consts(tree), {}, list(ast.walk(tree))
    mods = {(a.asname or a.name).split(".")[0] for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for node in nodes:
        for child in ast.iter_child_nodes(node): parents[child] = node
    req_names = {t.id for n in nodes if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                 and call_name(n.value) == "Request" for t in n.targets if isinstance(t, ast.Name)}
    sites, literals = [], []
    for node in nodes:
        if _is_str(node):
            for url in URL_RE.findall(node.value):
                if host := url_host(url):
                    st = host_status(host, closure)
                    literals.append({"file": rel, "line": node.lineno, "host": host, "status": "OWNER_PAGE_LINK" if st == "STATIC_OWNER_PAGE" else st})
        if gateway or not (isinstance(node, ast.Call) and (name := call_name(node)) in NET_CALLS and node.args): continue
        arg = node.args[0]
        if name == "urlopen" and (isinstance(arg, ast.Call) and call_name(arg) == "Request" or isinstance(arg, ast.Name) and arg.id in req_names):
            continue
        text_arg = literal(arg, consts)
        host = text_arg if name.endswith("Connection") else url_host(text_arg or "")
        scope = node
        while scope in parents and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)): scope = parents[scope]
        st = host_status(host, closure) if host else ("GUARDED" if guarded(scope, consts, closure, arg, mods) else "DYNAMIC_UNGUARDED")
        sites.append({"file": rel, "line": node.lineno, "call": name, "host": host, "status": st})
    return sites, literals, [] if gateway else net_imports(rel, tree)
def audit_pins(rel, data):
    rows = []
    def walk(obj, path, key, pending=False):
        if isinstance(obj, dict):
            for k, val in obj.items(): walk(val, f"{path}/{k}", k, obj.get("pin_status") == "OWNER_PIN_REQUIRED")
        elif isinstance(obj, list):
            for i, val in enumerate(obj): walk(val, f"{path}/{i}", key, pending)
        elif str(key).casefold().replace("-", "_").endswith("sha256"):
            val = str(obj or "")
            st = ("VALID" if HEX64.fullmatch(val) else "PENDING_OWNER_PIN" if "OWNER_PIN_REQUIRED" in val or (pending and not val)
                  else "MISSING_PIN" if obj is None else "INVALID_PIN")
            rows.append({"file": rel, "pointer": path, "status": st})
    walk(data, "", "")
    return rows
def remediate(row, closure):
    plan = closure.get("remediation") or {}
    what = row.get("pointer") or row.get("call") or row.get("module") or row.get("host")
    note = plan.get(f"{row['file']}#{what}") or (None if row["status"] == "DYNAMIC_UNGUARDED" else plan.get(row["status"]))
    if note: row["remediation"] = note
    return bool(note)
def verify(tools_dir, config_dir, closure=None):
    tools_dir, config_dir = Path(tools_dir), Path(config_dir)
    closure = closure or load_closure(config_dir / "network-closure.json")
    pys, jss = sorted(tools_dir.rglob("*.py")), sorted(config_dir.rglob("*.json"))
    if not pys or not jss: raise FileNotFoundError(f"nothing to scan in {tools_dir} / {config_dir}")
    sites, literals, pins, imports = [], [], [], []
    for py in pys:
        s, l, i = scan_source(py.relative_to(tools_dir.parent).as_posix(), py.read_text(encoding="utf-8-sig"), closure)
        sites.extend(s)
        literals.extend(l)
        imports.extend(i)
    for js in jss:
        if js != config_dir / "network-closure.json":
            pins.extend(audit_pins(js.relative_to(config_dir.parent).as_posix(), read_json(js)))
    counts = Counter(r["status"] for r in sites + literals + pins + imports)
    open_lits, open_pins = [r for r in literals if r["status"] in OPEN], [r for r in pins if r["status"] != "VALID"]
    open_rows = [r for r in sites + imports if r["status"] in OPEN] + open_lits + open_pins
    return {
        "schema": CLOSURE_SCHEMA, "verdict": "OPEN" if OPEN & set(counts) else "CLOSED",
        "counts": dict(sorted(counts.items())), "hosts_seen": sorted({r["host"] for r in sites + literals if r["host"]}),
        "call_sites": sites, "open_literals": open_lits, "open_pins": open_pins, "net_imports": imports,
        "undocumented_open": sum(not remediate(r, closure) for r in open_rows), "unresolved_hosts": closure["unresolved_hosts"],
    }
def _safe(fn, err=None):
    try: return fn()
    except Exception as exc: return {"status": "ERROR", "error": _err(exc)} if err is None else err
def _past(val):
    with contextlib.suppress(ValueError, TypeError, OSError):
        t = val if isinstance(val, (int, float)) else dt.datetime.fromisoformat(val or "").timestamp()
        return t if 0 < t <= time.time() else None
def _last_clean_run(ctx):
    prof, out = Path(ctx.profile_dir), []
    for name, key, ok in (("verify", "result", CLEAN_RESULTS), ("done", "status", ("DONE",))):
        doc = _read_json(f := prof / f"modops-{name}.json") or {}
        if t := _past(doc.get("last_clean_verify")): out.append(t)
        if doc.get(key) in ok:
            with contextlib.suppress(OSError): out.append(f.stat().st_mtime)
    return max(out, default=None)
def _vfs_roots(ctx):
    roots = ([("<game Data>", Path(ctx.game) / "Data")] if getattr(ctx, "game", None) else []) + [
        (m, Path(ctx.mo2) / "mods" / m) for m in modops.ordered_mods(ctx.profile_dir)
    ] + [("<overwrite>", Path(ctx.mo2) / "overwrite")]
    return [(m, r) for m, r in roots if r.is_dir() and not r.is_symlink()]
def _dll_removed(ctx, dx, log):
    from modops_autodebug import SYSTEM_DLLS
    name = str(dx.get("module") or "").replace("/", "\\").rsplit("\\", 1)[-1].casefold()
    if dx.get("faulting") != "skse_plugin" or name in SYSTEM_DLLS or not enabled_mods(ctx.profile_dir): return False
    text = Path(log).read_text("utf-8", "replace").casefold()
    if name not in (text.partition("skse plugins")[2] or name): return False
    here = [p for _, r in _vfs_roots(ctx) for p in (r / "SKSE/Plugins").rglob("*.dll")]
    return name not in v._folded(p.name for p in (*here, *Path(ctx.game).glob("*.dll")))
def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_stability import latest_crash
    log = (latest_crash(ctx) or {}).get("log")
    dx = lg.diagnose_crash_log(log, since=_last_clean_run(ctx))
    if dx.get("status") == "DIAGNOSED" and not dx.get("stale") and _dll_removed(ctx, dx, log): dx["status"] = "RESOLVED_BY_CHANGE"
    return dx
def choices(ctx):
    """The language and list size the owner chose, and this PC."""
    import modops_hardware as hw, modops_size, modops_stability as st
    pc, ram = st._try(st._tune_hardware, {}), st._try(lambda: round(hw.memory_status().total_phys / hw.GIB))
    size = st._try(lambda: modops_size.selected_size(ctx, read_json(ctx.catalogue)))
    return {"language": getattr(ctx, "lang", None), "size": size, **{"hardware " + k: pc.get(k) for k in _HW_KEYS}, "hardware ram": ram}
def arrived(ctx, since):
    """(new finished archives of wanted files, mods whose download is missing, still downloading)."""
    size, mods = (_read_json(Path(ctx.profile_dir) / "modops-size.json") or {}).get("size"), Path(ctx.mo2) / "mods"
    rows = [e for e in read_json(ctx.catalogue)["entries"]
            if e.get("kind") == "nexus" and e.get("enabled", True) and not (isinstance(size, int) and isinstance(e.get("tier"), int) and e["tier"] > size)]
    waiting = (_read_json(Path(ctx.profile_dir) / "modops-saves.json") or {}).get("waiting") or {}
    missing, new, now, growing = [e for e in rows if not (mods / e["name"]).is_dir() and e["name"] not in waiting], [], time.time(), False
    for path in (Path(e.path) for folder in modops._watch_folders(ctx) for e in os.scandir(folder) if e.is_file() and e.stat().st_mtime > since):
        if path.name.casefold().endswith((*modops.PARTIAL_SUFFIXES, ".aria2")): growing |= path.stat().st_mtime > now - 600
        elif modops._archive_ext(path) and (missing if not path.suffix else any(
            str(e["modid"]) in re.findall(r"\d+", path.stem)
            and str((_read_json(mods / e["name"] / ".modops-install.json") or {}).get("fileid")) != str(e.get("fileid")) for e in rows
        )): new.append(path)
    return sorted(p.name for p in new), missing, growing or any(p.stat().st_mtime > now - 60 for p in new)
def files_changed(ctx):
    """The first file that differs from the tested install."""
    import modops_fastpath as fastpath
    memo_path, seal = Path(ctx.profile_dir) / "modops-ready-files.json", Path(ctx.profile_dir) / fastpath.RECEIPT
    rows = [seal.stat().st_mtime_ns if seal.is_file() else 0]
    for mod in enabled_mods(ctx.profile_dir):
        with os.scandir(Path(ctx.mo2) / "mods" / mod) as found:
            rows.append([mod, sorted([e.name, e.is_file() and (e.stat().st_size, e.stat().st_mtime_ns)] for e in found if e.name != "meta.ini")])
    top, memo = sha256_bytes(json.dumps(rows).encode()), _read_json(memo_path) or {}
    if memo.get("top") != top or not 0 <= time.time() - memo["at"] < 86400:
        memo = {"top": top, "at": time.time(), "why": fastpath.untested(ctx).rpartition("first: ")[2]}
        modops.write_json(memo_path, memo)
    return memo["why"]
def receipt_state_hash(mo2_root: Path, profile: str) -> str:
    prof, ini = Path(mo2_root) / "profiles" / profile, Path(mo2_root) / "ModOrganizer.ini"
    try:
        (prof / "plugins.txt").stat()
        (prof / "modlist.txt").stat()
        game = re.search(r"(?m)^gamePath=(?:@ByteArray\()?(.+?)\)?\s*$", ini.read_text("utf-8-sig") if ini.is_file() else "")
        base = v._folded(modops.implicit_game_plugins(argparse.Namespace(game=game and Path(game[1]))))
        plugs = [p for p in modops.active_plugins_list(prof) if p.casefold() not in base]
        return sha256_bytes(json.dumps([plugs, enabled_mods(prof)]).encode())
    except (OSError, ValueError): return ""
def run_doctor(ctx):
    """The final gate, the last done report, and the static checks of the installed set."""
    import modops_ready
    qa, play, done = _safe(lambda: holistic_qa(ctx)), modops_ready.gate(ctx), _read_json(Path(ctx.profile_dir) / "modops-done.json") or {}
    seen = {w for d in (qa.get("dimensions") or {}).values() for w in d.get("warnings") or ()}
    blockers = play["blockers"] + [c for c in HOLISTIC_BLOCKERS if c in seen]
    return {
        "schema": "modops.doctor.v2", "profile": ctx.profile,
        "ready_to_play": {**play, "ready": not blockers, "blockers": blockers},
        "done": {k: done.get(k) for k in ("status", "generated_at", "summary_zh")},
        "holistic_qa": qa, "live_counterexamples": _safe(lambda: v.live_counterexamples(ctx)),
    }
def quest_script_audit(ctx):
    from modops_autodebug import vmad_script_names
    from modops_sort import script_conflicts
    loose, bsa, where, win, bad = {}, set(), {}, {}, (*v._READ_Z, KeyError)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):
        if (low := q.name.casefold()) == "scripts" and q.is_dir():
            loose.update({p.stem.casefold(): p for p in q.iterdir() if p.suffix.casefold() == ".pex"})
        elif low.endswith(v.PLUGIN_EXTS) and q.is_file(): where[low] = q
        elif low.endswith(".bsa"):
            bsa.update(n[8:-4] for n in v.bsa_paths(q) if n.startswith("scripts/") and n.endswith(".pex"))
    for name in modops.active_plugins_list(ctx.profile_dir):
        with contextlib.suppress(*bad), v._plugin(where[name.casefold()]) as (f, size, h):
            for pos, _k, flags, fid, end, _d in v.iter_records(f, size, h["start"], top={b"QUST"}):
                win[v.resolve_formid(fid, h["masters"], name)] = (name, fid, flags, v._record_body(f, pos, end, flags))
    deleted, scripts, known, missing, corrupt = [f"{n}:{i:08X}" for n, i, fl, _ in win.values() if fl & 0x20], {}, [], [], []
    for (origin, _o), (_n, _i, _fl, body) in win.items():
        if body is None: continue
        with contextlib.suppress(*bad):
            for n in (n.casefold() for _, vm in v.iter_subrecords(body, wanted={b"VMAD"}) for n in vmad_script_names(vm)):
                scripts.setdefault(n, set()).add(origin)
    for n in sorted(scripts):
        if n not in loose and n not in bsa: (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        with contextlib.suppress(OSError, KeyError), loose[n].open("rb") as f:
            if f.read(4) not in (v.PEX_MAGIC, v.PEX_MAGIC[::-1]): corrupt.append(n)
    older = [f"{r['script']}: {r['winner']} beats {r['expected']} ({r['rule']})"
             for r in script_conflicts(Path(ctx.mo2) / "mods", modops.ordered_mods(ctx.profile_dir)) if r["winner"] != r["expected"]]
    st = "FAIL" if deleted or corrupt else "WARN" if missing or older else "INFO" if known else "PASS"
    return {"status": st, "quests_checked": len(win), "scripts_checked": len(scripts), "deleted_quests": deleted,
            "missing_pex": missing, "known_missing": known, "corrupt_pex": corrupt, "older_scripts": older}
def vfs_pbr_clobbers(ctx, order=None):
    seen, mods_dir = {}, Path(ctx.mo2) / "mods"
    for m in (m for m in order or modops.ordered_mods(ctx.profile_dir) if not _rx(r"output|^modops - ", m)):
        pbr = (root := mods_dir / m).is_dir() and (
            _rx(r"\b(?:true\s*pbr|pbr(?:ed)?)\b", m) or any(q.name.casefold() == "pbrnifpatcher" and q.is_dir() for q in root.iterdir())
        )
        for rel in (f.relative_to(root).as_posix().casefold() for f in (root / "textures").rglob("*.dds")):
            if (pbr or rel in seen) and not rel.startswith(("textures/actors/character/facegendata/", "textures/terrain/")):
                seen[rel] = None if pbr else m
    by = Counter(filter(None, seen.values()))
    return {"clobbered_files": by.total(), "top_clobberers": [m for m, _ in by.most_common(5)]}
def holistic_qa(ctx):
    import modops_sort as so, modops_stability as st_mod
    prof, order, mods_dir = Path(ctx.profile_dir), v.ordered_mods(ctx.profile_dir), Path(ctx.mo2) / "mods"
    def st(bad, warn=False, known=True, info=False, **kw):
        return {"status": "FAIL" if bad else "WARN" if warn else "INFO" if info else "PASS" if known else "UNKNOWN", **kw}
    win, rj = lambda rel: winning_file(ctx, order, rel), lambda name: _read_json(prof / f"modops-{name}.json") or {}
    off = _safe(lambda: so.vfs_ui_map_guard(ctx.mo2, order[::-1])[1], {})
    hit = lambda *codes: sorted(m for m, c in off.items() if c in codes)
    mod = lambda pat: next((mods_dir / m for m in order if _rx(pat, m)), None)
    pick_on = lambda pairs: [k for k, on in pairs if on]
    opt = lambda k, val: {k: val} if val else {}
    dr, c1, tex, vg = (rj(n) for n in ("deleted-records", "c1", "textures", "vfs-guard"))
    ds, udr = dr.get("status"), (dr.get("udr") or {}).get("by_plugin")
    vanilla = ds == "WARN" and udr is not None and v._folded(udr) <= v._folded([*v._implicit(ctx), "ccBGSSSE001-Fish.esm"])
    gfx, trp, pandora, ui = [], mod(r"\btheo.?s render pipeline\b"), mod(r"^pandora output$"), hit(*_UI_CODES)
    if trp:
        ini, usr = (w[1] if (w := win(f"skse/plugins/theosrenderpipeline{x}ini")) else None for x in (".", ".user."))
        low, usr = (so._read_low(f) if f else "" for f in (ini or next(trp.rglob("TheosRenderPipeline.ini"), None), usr))
        sharp = re.search(r"(?m)^\s*sharpening\s*=\s*(?:true|1)\b", usr if re.search(r"(?m)^\s*sharpening\s*=", usr) else low)
        gfx = pick_on((("TRP_DLL", not any(trp.rglob("*.dll"))), ("TRP_INI_NEURAL", "neuralrenderingenabled" not in low),
                       ("TRP_DOUBLE_SHARPENING", bool(sharp)),
                       ("TRP_LANG_ZH_TW", getattr(ctx, "lang", "zh") != "en" and not any(trp.rglob("zh-TW.ini")))))
    act_list = _safe(lambda: modops.active_plugins_list(prof), ())
    cs = _read_json(w[1]) if (w := win("skse/plugins/communityshaders/settingsuser.json")) else None
    if isinstance(cs, dict) and re.match(r"[2-9]|\d\d", str(cs.get("Version"))):
        hdr, en = (rj("hardware-report").get("display") or {}).get("hdr_active"), (cs.get("HDR Display") or {}).get("enableHDR") is True
        act_txt = "\n" + "\n".join(act_list).casefold() + "\n"
        wx = any(_rx(r"^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\.esp)", p) for p in act_list)
        gfx += pick_on((
            ("CS_HDR_DISABLED_ON_HDR_DISPLAY", hdr is True and not en), ("CS_HDR_ENABLED_ON_SDR_DISPLAY", hdr is False and en),
            ("LUX_HDR_ON_SDR_DISPLAY", hdr is False and "\nlux - hdr.esp\n" in act_txt),
            ("CS_PHYSICAL_SKY_WEATHER_CONFLICT", wx and (cs.get("Disable at Boot") or {}).get("PhysicalSky") is not True),
        ))
    wq = rj("world") or rj("worldqa")
    vf = _safe(lambda: next(
        (x for d in (wq.get("evidence") or {}, wq)
         for x in ((d.get("frame_metrics") or {}).get("visual_fidelity"),
                   *((s.get("image") or {}).get("visual_fidelity") for s in reversed(d.get("screenshots") or ()) if isinstance(s, dict)))
         if isinstance(x, dict)), {}), {})
    adv = _safe(lambda: [f for f in wq["advisor"]["summary"]["warnings"] if f in _CHAR_V], [])
    gfx = list(dict.fromkeys([*gfx, *(f for k in ("warnings", "flags") for f in (vf.get(k) or ()) if isinstance(f, str)), *adv]))
    pbr = _safe(lambda: vfs_pbr_clobbers(ctx, order), {"clobbered_files": 0, "top_clobberers": []})
    hair, ca = hit("ORPHAN_HAIR_PATCH"), "meshes/actors/character/character assets/"
    roots = _vfs_roots(ctx)
    bsa_sk = lambda rel: any(rel in v.bsa_paths(q) for _, r in roots for q in r.glob("*.bsa"))
    skel = {n: any(win(r) is not None or bsa_sk(r) for r in (f"{ca}{n}.nif", *((ca[:-1] + " female/skeleton_female.nif",) if n == "skeleton_female" else ())))
            for n in ("skeleton", "skeleton_female")}
    oar_vals = st_mod._tune_values(st_mod._tune_text(w[1])[0]) if (w := win("skse/plugins/openanimationreplacer.ini")) else {}
    oar_pre = (oar_vals.get(("experimental", "bdisablepreloading")) or [""])[-1].strip('"').casefold()
    fsmp_dll = win("skse/plugins/hdtsmp64.dll")
    aw = pick_on((("OAR_PRELOADING_ENABLED", oar_pre in _FALSY),
                  ("SMP_PHYSICS_DLL_MISSING", bool(mod(r"\b(?:vanilla hair remake smp|hdt[\s-]?smp|fsmp)\b") and not fsmp_dll))))
    def wind_bad():
        wd = (_read_json(win("skse/plugins/hdtskinnedmeshconfigs/configs.json")[1]) or {}).get("wind") or {}
        return wd.get("enabled") is True and float(wd.get("windStrength") or 0) > 0.1
    def low_mass():
        dirs = {x.parent.relative_to(r).as_posix() for m, r in roots if "vanilla hair remake" in m.casefold() for x in r.rglob("*.xml")}
        won = {(d, x.name.casefold()): x for d in dirs for _, r in roots for x in (r / d).glob("*.xml")}
        xml = re.sub("(?s)<!--.*?-->", "", "".join(x.read_text("utf-8", "replace") for x in won.values()))
        mass = [float(n) for n in re.findall(r"(?i)<mass>([\s\d.e+-]+)</mass>", xml)]
        return not mass or any(0 < n <= 0.2 for n in mass)
    if mod(r"\bvanilla hair remake\b") and fsmp_dll and _safe(wind_bad, False) and _safe(low_mass, True): aw.append("FSMP_WIND_EXPLOSION")
    fam = lambda m: re.sub(r"(?:[\s_-]+(?:v?\d[\w.]*|update|fix|hotfix|patch|cbbe|3ba|3bbb|bhunp|unp|himbo|sos|tng|rsv|vanilla))+$", "", m.casefold())
    def skin_bad(g):
        h, b, *sk = (win(f"textures/actors/character/{g}/{g}{p}.dds") for p in _SKIN_PARTS)
        return h and b and fam(h[0]) != fam(b[0]) or any(s and s[1].stat().st_size <= 256 for s in sk) and any(x and not _rx("bnp", x[0]) for x in (h, b))
    act, big = v._folded(act_list), lambda w: w and w[1].stat().st_size > 200_000
    tri_hi = lambda w: w and (v._u32(b, 8) > 2000 if len(b := w[1].read_bytes()[:12]) == 12 and b.startswith(b"FRTRI003") else big(w))
    ft, fh = (win(ca + "femalehead." + x) for x in ("tri", "nif"))
    hph = lambda: ft and (tri_hi(ft) or _rx(r"\b(?:for\s+hph|with\s+high\s+poly\s+head)\b", ft[0])) and ("high poly head.esm" not in act and not big(fh))
    want = act - _BASE_OFFICIAL
    pmap = {k: Path(e.path) for _, r in (roots if want else ()) for e in _safe(lambda r=r: list(os.scandir(r)), ())
            if (k := e.name.casefold()) in want and e.is_file(follow_symlinks=False)}
    def npc7(p):
        if (fp := pmap.get(p)) is None: return False
        with v._plugin(fp) as (f, n, h):
            m = h["masters"]
            return any(k == b"NPC_" and (i & 0xFFFFFF) == 7 and (i >> 24) < len(m) and m[i >> 24].casefold() == "skyrim.esm"
                       for _p, k, _f, i, _e, _d in v.iter_records(f, n, h["start"], top={b"NPC_"}))
    cw = pick_on((
        ("SKIN_HEAD_BODY_MISMATCH", any(_safe(lambda g=g: skin_bad(g), False) for g in ("male", "female"))),
        ("ORPHAN_HPH_ASSET", _safe(hph, False)),
        ("PLAYER_NPC_OVERRIDE", any(_safe(lambda p=p: npc7(p), False) for p in sorted(want))),
    )) + [f for f in gfx if f in _CHAR_V]
    rules = lambda j: d if isinstance(d := _safe(lambda: _read_json(j)), list) else ([d] if d else ())
    pw = pick_on((
        ("RFR_LEGACY_BOS_TARGET", bool(win("skse/plugins/po3_baseobjectswapper.dll") and _safe(
            lambda: any(isinstance(t, dict) and re.match(r"(?i)^(?:data[\\/])?[^\\/]+_swap\.ini$", str(t.get("target")))
                        for _, r in roots for d in r.iterdir() if d.is_dir() and d.name.casefold() == "runtimefileresolver"
                        for j in d.glob("*.json") for t in rules(j)), False))),
        ("KNOWN_CTD_DLL_WHEREABOUTS", bool(win("skse/plugins/whereabouts.dll"))),
    ))
    leaks = hit("FEMALE_ANIM_SHARED_LEAK")
    dims = {
        "mods": st(False, retired_duplicates=hit(*_RETIRE_CODES)),
        "conflicts": st(ds == "FAIL", ds not in (None, "PASS") and not vanilla, bool(dr), vanilla),
        "graphics": st(c1.get("status") == "FAIL", bool(gfx), bool(c1 or trp or gfx), missing=gfx, **opt("visual_fidelity", vf)),
        "patches": st(vg.get("status") == "FAIL" or vg.get("ok") is False, vg.get("status") == "WARN" or bool(vg.get("offenders") or pw),
                      bool(vg or pw), **opt("warnings", pw)),
        "animations": st(False, bool(leaks or aw or pandora and not any(pandora.rglob("*.hkx"))), leaks=leaks, **opt("warnings", aw)),
        "textures": st(tex.get("purple_gate") == "FAIL", (n := pbr["clobbered_files"]), n or tex.get("purple_gate") in ("PASS", "FAIL"),
                       pbr_clobbered=n, pbr_clobberers=pbr["top_clobberers"]),
        "characters": st((kn := bool(order or getattr(ctx, "game", None))) and not skel["skeleton"],
                         kn and not skel["skeleton_female"] or hair or bool(cw), kn or any(skel.values()),
                         orphan_hair_patches=hair, high_poly_hair=bool(mod(r"\b(?:vanilla hair remake|high poly vanilla hair)\b")
                         or win(ca + "hair/male/hairmaleimperial1.nif")), **skel, **opt("warnings", cw)),
        "quests": _safe(lambda: quest_script_audit(ctx)),
        "audio_ui": st(bool(hit("CORRUPT_SWF")), bool(ui), mods=ui),
    }
    return {"dimensions": dims}
def static_findings(ctx):
    return _findings(_safe(lambda: holistic_qa(ctx)), _safe(lambda: v.live_counterexamples(ctx)))
def _findings(qa, live):
    dims = qa.get("dimensions") or {}
    out = [f"{k} {d.get('status')}: {', '.join(map(str, d.get('warnings') or d.get('missing') or ())) or 'see --json'}"
           for k, d in dims.items() if d.get("status") in ("WARN", "FAIL", "ERROR")]
    return out + [f"{r['id']} {r['problem']}" for r in live] if isinstance(live, list) else [f"static checks: {live.get('error')}"]
def doctor_lines(rep):
    from modops_ready import gate_lines
    play, found = rep["ready_to_play"], _findings(rep["holistic_qa"], rep["live_counterexamples"])
    head = "YES" if play["ready"] else f"NO {play['blockers']}"
    return [f"[doctor] {line}" for line in (f"ready to play: {head}", *gate_lines(play), *(rep["done"]["summary_zh"] or "").splitlines(), *found)]
