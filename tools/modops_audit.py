"""Health check behind `doctor`, the network closure of the toolkit, and the hash of the installed set."""
import argparse, ast, contextlib, datetime as dt, json, os, re, struct, time, zlib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import modops, modops_toolpins as toolpins
from modops_shared import _err, enabled_mods, read_json, read_json_or, sha256_bytes
from modops_size import effective_verified_max
_PLUG_EXTS = (".esp", ".esm", ".esl")
_read_json = read_json_or
def _ini_value_text(text, section, key):
    cur, found, sec_cf, key_cf = None, None, section.casefold(), key.casefold()
    for line in map(str.strip, text.splitlines()):
        if line.startswith("[") and line.endswith("]"): cur = line[1:-1].strip().casefold()
        elif "=" in line and not line.startswith((";", "#")) and cur == sec_cf:
            name, val = line.split("=", 1)
            if name.strip().casefold() == key_cf: found = val.split(";", 1)[0].strip().strip('"')
    return found
def _ini_value(path, section, key):
    try: return _ini_value_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"), section, key)
    except OSError: return None
def _child(folder, relative):
    cur = Path(folder)
    for part in relative.replace("\\", "/").split("/"):
        if not cur.is_dir() or cur.is_symlink(): return None
        try: cur = next((p for p in cur.iterdir() if p.name.casefold() == part.casefold()), None)
        except OSError: return None
        if cur is None: return None
    return cur if cur.is_file() and not cur.is_symlink() else None
def mod_order(ctx, rows):
    names = {r["name"].casefold(): r["name"] for r in rows}
    if (Path(ctx.profile_dir) / "modlist.txt").is_file():
        ordered = [n for n in modops.ordered_mods(ctx.profile_dir) if n.casefold() in names]
        if ordered: return ordered
    return [r["name"] for r in sorted(rows, key=lambda r: r.get("priority", 0))]
def winning_file(ctx, order, relative, *, include_overwrite=True):
    found = None
    for name in order:
        p = _child(Path(ctx.mo2) / "mods" / name, relative)
        if p is not None: found = (name, p)
    ow = _child(Path(ctx.mo2) / "overwrite", relative) if include_overwrite else None
    return ("<overwrite>", ow) if ow is not None else found
CLOSURE_SCHEMA = "modops.network-closure-report.v1"
NET_CALLS = {"urlopen", "Request", "HTTPConnection", "HTTPSConnection"}
URL_RE = re.compile(r"https?://[^\s\"'<>{}]+")
HEX64 = re.compile(r"[0-9a-fA-F]{64}")
OPEN = {"STATIC_UNLISTED", "STATIC_OWNER_PAGE", "DYNAMIC_UNGUARDED", "MISSING_PIN",
    "INVALID_PIN", "PENDING_OWNER_PIN", "NET_IMPORT_OUTSIDE_GATEWAY", "NET_SHELL_OUTSIDE_GATEWAY"}
NET_MODULES = ("urllib.request", "http.client", "socket")
GATEWAY = "modops_net"
SHELL_RE = re.compile("(?i)" + "|".join((r"\bcu" + r"rl(\.exe)?\b", "invoke-" + "webrequest", "invoke-" + "restmethod", r"\bi" + r"wr\b")))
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
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.Name): return consts.get(node.id)
    if isinstance(node, ast.JoinedStr) and node.values: return literal(node.values[0], consts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add): return literal(node.left, consts)
    return None
def module_consts(tree):
    out = {}
    for node in (n for n in tree.body if isinstance(n, ast.Assign)):
        t, v = node.targets[0], node.value
        tup = isinstance(t, ast.Tuple) and isinstance(v, ast.Tuple)
        out.update({a.id: b.value for a, b in (zip(t.elts, v.elts) if tup else [(t, v)])
            if isinstance(a, ast.Name) and isinstance(b, ast.Constant)
            and isinstance(b.value, str)})
    return out
def call_name(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
def _reads(node, mods): return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} - mods
def guarded(scope, consts, closure, arg, mods=frozenset()):
    names = _reads(arg, mods)
    for node in ast.walk(scope):
        if (isinstance(node, ast.Call) and call_name(node) == "startswith" and node.args
            and isinstance(node.func, ast.Attribute) and _reads(node.func.value, mods) & names):
            if host_status(url_host(literal(node.args[0], consts) or ""),
                closure) == "STATIC_ALLOWED":
                return True
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            vals = [v for s in sides for v in getattr(s, "elts", [s])]
            if any(_reads(s, mods) & names for s in sides) and any(
                isinstance(v, ast.Constant) and v.value in closure["hosts"] for v in vals):
                return True
    return False
def net_imports(rel, tree):
    rows = []
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
        if isinstance(node, ast.ImportFrom) and not node.level: names = [f"{node.module}.{a.name}" for a in node.names] + [node.module or ""]
        hit = sorted(set(names) & set(NET_MODULES))
        status = "NET_IMPORT_OUTSIDE_GATEWAY"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            hit = ["shell"] if SHELL_RE.search(node.value) else []
            status = "NET_SHELL_OUTSIDE_GATEWAY"
        rows += [{"file": rel, "line": node.lineno, "module": m, "status": status} for m in hit]
    return rows
def scan_source(rel, text, closure):
    tree = ast.parse(text, filename=rel)
    gateway = Path(rel).stem in (GATEWAY, GATEWAY + "_slice")
    consts, parents = module_consts(tree), {}
    mods = {(a.asname or a.name).split(".")[0] for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node): parents[child] = node
    req_names = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(
        n.value, ast.Call) and call_name(n.value) == "Request" for t in n.targets
        if isinstance(t, ast.Name)}
    sites, literals = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for url in URL_RE.findall(node.value):
                if host := url_host(url):
                    status = host_status(host, closure)
                    status = "OWNER_PAGE_LINK" if status == "STATIC_OWNER_PAGE" else status
                    literals.append({"file": rel, "line": node.lineno, "host": host,
                        "status": status})
        if gateway or not (isinstance(node, ast.Call) and call_name(node) in NET_CALLS
            and node.args):
            continue
        arg, name = node.args[0], call_name(node)
        if name == "urlopen" and (isinstance(arg, ast.Call) and call_name(arg) == "Request"
            or isinstance(arg, ast.Name) and arg.id in req_names):
            continue
        text_arg = literal(arg, consts)
        host = text_arg if name.endswith("Connection") else url_host(text_arg or "")
        scope = node
        while scope in parents and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)): scope = parents[scope]
        status = host_status(host, closure) if host else (
            "GUARDED" if guarded(scope, consts, closure, arg, mods) else "DYNAMIC_UNGUARDED")
        sites.append({"file": rel, "line": node.lineno, "call": name, "host": host,
            "status": status})
    return sites, literals, [] if gateway else net_imports(rel, tree)
def audit_pins(rel, data):
    rows = []
    def walk(obj, path, key, pending=False):
        if isinstance(obj, dict):
            for k, v in obj.items(): walk(v, f"{path}/{k}", k, obj.get("pin_status") == "OWNER_PIN_REQUIRED")
        elif isinstance(obj, list):
            for i, v in enumerate(obj): walk(v, f"{path}/{i}", key, pending)
        elif str(key).casefold().replace("-", "_").endswith("sha256"):
            value = str(obj or "")
            status = ("VALID" if HEX64.fullmatch(value) else "PENDING_OWNER_PIN"
                if "OWNER_PIN_REQUIRED" in value or (pending and not value) else
                "MISSING_PIN" if obj is None else "INVALID_PIN")
            rows.append({"file": rel, "pointer": path, "status": status})
    walk(data, "", "")
    return rows
def verify(tools_dir, config_dir, closure=None):
    tools_dir, config_dir = Path(tools_dir), Path(config_dir)
    closure = closure or load_closure(config_dir / "network-closure.json")
    sites, literals, pins, imports = [], [], [], []
    if not any(tools_dir.rglob("*.py")) or not any(config_dir.rglob("*.json")):
        raise FileNotFoundError(f"nothing to scan in {tools_dir} / {config_dir}")
    for py in sorted(tools_dir.rglob("*.py")):
        found = scan_source(py.relative_to(tools_dir.parent).as_posix(),
            py.read_text(encoding="utf-8-sig"), closure)
        sites, literals, imports = sites + found[0], literals + found[1], imports + found[2]
    for js in sorted(config_dir.rglob("*.json")):
        if js == config_dir / "network-closure.json": continue
        data = read_json(js)
        pins += audit_pins(js.relative_to(config_dir.parent).as_posix(), data)
    counts = Counter(row["status"] for row in sites + literals + pins + imports)
    hosts = sorted({r["host"] for r in sites + literals if r["host"]})
    open_rows = [r for r in sites + literals + imports if r["status"] in OPEN]
    open_rows += [r for r in pins if r["status"] != "VALID"]
    undocumented = sum(not remediate(r, closure) for r in open_rows)
    return {"schema": CLOSURE_SCHEMA, "verdict": "OPEN" if OPEN & set(counts) else "CLOSED",
        "counts": dict(sorted(counts.items())), "hosts_seen": hosts,
        "call_sites": sites, "open_literals": [r for r in literals if r["status"] in OPEN],
        "open_pins": [r for r in pins if r["status"] != "VALID"],
        "net_imports": imports, "undocumented_open": undocumented,
        "unresolved_hosts": closure["unresolved_hosts"]}
def remediate(row, closure):
    plan = closure.get("remediation") or {}
    what = row.get("pointer") or row.get("call") or row.get("module") or row.get("host")
    note = plan.get(f"{row['file']}#{what}")
    if not note and row["status"] != "DYNAMIC_UNGUARDED":
        note = plan.get(row["status"])
    if note: row["remediation"] = note
    return bool(note)
def _safe(fn, err=None):
    try: return fn()
    except Exception as exc: return {"status": "ERROR", "error": _err(exc)} if err is None else err
def _past(v):  # epoch or ISO; a future time proves nothing
    with contextlib.suppress(ValueError, TypeError, OSError):
        t = v if isinstance(v, (int, float)) else dt.datetime.fromisoformat(v or "").timestamp()
        return t if 0 < t <= time.time() else None
CLEAN_RESULTS = ("VERIFY_PASS", "BOOT_ONLY_PASS")
def _last_clean_run(ctx):
    prof, out = Path(ctx.profile_dir), []
    for name, key, ok in (("verify", "result", CLEAN_RESULTS), ("done", "status", ("DONE",))):
        doc = _read_json(f := prof / f"modops-{name}.json") or {}
        if t := _past(doc.get("last_clean_verify")): out.append(t)
        if doc.get(key) in ok:
            with contextlib.suppress(OSError): out.append(f.stat().st_mtime)
    return max(out, default=None)
def _dll_removed(ctx, dx, log):
    from modops_autodebug import SYSTEM_DLLS
    name = str(dx.get("module") or "").replace("/", "\\").rsplit("\\", 1)[-1].casefold()
    if dx.get("faulting") != "skse_plugin" or name in SYSTEM_DLLS or not enabled_mods(ctx.profile_dir): return False
    text = Path(log).read_text("utf-8", "replace").casefold()
    if name not in (text.partition("skse plugins")[2] or name): return False  # injected
    here = [p for _, r in _vfs_roots(ctx) for p in (r / "SKSE/Plugins").rglob("*.dll")]
    return name not in {p.name.casefold() for p in here + [*Path(ctx.game).glob("*.dll")]}
def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_stability import latest_crash
    log = (latest_crash(ctx) or {}).get("log")
    dx = lg.diagnose_crash_log(log, since=_last_clean_run(ctx))
    if dx.get("status") == "DIAGNOSED" and not dx.get("stale") and _dll_removed(ctx, dx, log):
        dx["status"] = "RESOLVED_BY_CHANGE"
    return dx
HOLISTIC_BLOCKERS = ("KNOWN_CTD_DLL_WHEREABOUTS", "SMP_PHYSICS_DLL_MISSING", "SKIN_HEAD_BODY_MISMATCH", "PLAYER_NPC_OVERRIDE")
def choices(ctx):
    """The language and list size the owner chose, and this PC. None: not known now (a sleeping screen)."""
    import modops_hardware as hw, modops_size, modops_stability as st
    pc, ram = st._try(st._tune_hardware, {}), st._try(lambda: round(hw.memory_status().total_phys / hw.GIB))
    size = st._try(lambda: modops_size.selected_size(ctx, read_json(ctx.catalogue)))
    return {"language": getattr(ctx, "lang", None), "size": size, **{"hardware " + k: pc.get(k) for k in ("gpu", "vram_mib", "width", "height", "refresh_hz")}, "hardware ram": ram}
def arrived(ctx, since):
    """(new finished archives of wanted files, mods whose download is missing, still downloading)."""
    size, mods = (_read_json(Path(ctx.profile_dir) / "modops-size.json") or {}).get("size"), Path(ctx.mo2) / "mods"
    rows = [e for e in read_json(ctx.catalogue)["entries"] if e.get("kind") == "nexus" and e.get("enabled", True) and not (isinstance(size, int) and isinstance(e.get("tier"), int) and e["tier"] > size)]
    waiting = (_read_json(Path(ctx.profile_dir) / "modops-saves.json") or {}).get("waiting") or {}
    missing, new, now, growing = [e for e in rows if not (mods / e["name"]).is_dir() and e["name"] not in waiting], [], time.time(), False
    for path in (Path(e.path) for folder in modops._watch_folders(ctx) for e in os.scandir(folder) if e.is_file() and e.stat().st_mtime > since):
        if path.name.casefold().endswith((*modops.PARTIAL_SUFFIXES, ".aria2")): growing |= path.stat().st_mtime > now - 600  # older: stalled, never wait for it
        elif modops._archive_ext(path) and (missing if not path.suffix else any(str(e["modid"]) in re.findall(r"\d+", path.stem) and str((_read_json(mods / e["name"] / ".modops-install.json") or {}).get("fileid")) != str(e.get("fileid")) for e in rows)): new.append(path)
    return sorted(p.name for p in new), missing, growing or any(p.stat().st_mtime > now - 60 for p in new)
def files_changed(ctx):
    """The first file that differs from the tested install. The full scan runs when a mod's top folder changed, else once a day."""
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
        (prof / "plugins.txt").stat(), (prof / "modlist.txt").stat()  # both must exist
        text = ini.read_text("utf-8-sig") if ini.is_file() else ""
        game = re.search(r"(?m)^gamePath=(?:@ByteArray\()?(.+?)\)?\s*$", text)
        ctx = argparse.Namespace(game=game and Path(game[1]))
        base = {n.casefold() for n in modops.implicit_game_plugins(ctx)}
        plugs = [p for p in modops.active_plugins_list(prof) if p.casefold() not in base]
        return sha256_bytes(json.dumps([plugs, enabled_mods(prof)]).encode())
    except (OSError, ValueError): return ""
def run_doctor(ctx):
    """The final gate, the last done report, and the static checks of the installed set that only this command runs."""
    import modops_ready, modops_vfs_engine as vfs
    qa, play, done = _safe(lambda: holistic_qa(ctx)), modops_ready.gate(ctx), _read_json(Path(ctx.profile_dir) / "modops-done.json") or {}
    seen = {w for d in (qa.get("dimensions") or {}).values() for w in d.get("warnings") or ()}
    blockers = play["blockers"] + [c for c in HOLISTIC_BLOCKERS if c in seen]
    return {"schema": "modops.doctor.v2", "profile": ctx.profile, "ready_to_play": {**play, "ready": not blockers, "blockers": blockers},
        "done": {k: done.get(k) for k in ("status", "generated_at", "summary_zh")}, "holistic_qa": qa, "live_counterexamples": _safe(lambda: vfs.live_counterexamples(ctx))}
def _vfs_roots(ctx):
    roots = ([("<game Data>", Path(ctx.game) / "Data")] if getattr(ctx, "game", None) else []) + [(m, Path(ctx.mo2) / "mods" / m) for m in modops.ordered_mods(ctx.profile_dir)]
    return [(m, r) for m, r in roots + [("<overwrite>", Path(ctx.mo2) / "overwrite")] if r.is_dir() and not r.is_symlink()]
# missing from the authors' own releases
KNOWN_MISSING_PEX = {("journeyman.esp", "mag_journeymandistribution_script"), ("seeking out sneaks.esp", "qf_rel_searchquest_01000d62"),
    ("ssgwaltmerfollower.esp", "qf_ssgwamoreisland02_05cf6c6e"), ("ssgwaltmerfollower.esp", "qf_ssgwanebdrunk01_05cb3028")}
def quest_script_audit(ctx):
    from modops_autodebug import vmad_script_names
    import modops_vfs_engine as v
    loose, bsa, where, win, bad = {}, set(), {}, {}, (OSError, ValueError, KeyError, struct.error, zlib.error)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):  # shortcut: every BSA counts as active
        if (low := q.name.casefold()) == "scripts" and q.is_dir(): loose.update({p.stem.casefold(): p for p in q.iterdir() if p.suffix.casefold() == ".pex"})
        elif low.endswith(_PLUG_EXTS) and q.is_file(): where[low] = q
        elif low.endswith(".bsa"):
            with contextlib.suppress(*bad): bsa.update(n[8:-4] for e in v.bsa_inventory(q) if (n := e["name"].casefold()).startswith("scripts/") and n.endswith(".pex"))
    for name in modops.active_plugins_list(ctx.profile_dir):
        with contextlib.suppress(*bad):
            size = (p := where[name.casefold()]).stat().st_size
            with p.open("rb") as f:
                h = v.read_tes4(f, size)
                for pos, _k, flags, fid, end, _d in v.iter_records(f, size, h["start"], top={b"QUST"}):
                    f.seek(pos + 24)
                    win[v.resolve_formid(fid, h["masters"], name)] = (name, fid, flags, f.read(end - pos - 24))
    deleted, scripts, known, missing, corrupt = [f"{n}:{i:08X}" for n, i, fl, _ in win.values() if fl & 0x20], {}, [], [], []
    for (origin, _o), (_n, _i, flags, body) in win.items():
        with contextlib.suppress(*bad):
            subs = v.iter_subrecords(v.decompress_record(body) if flags & v.COMPRESSED else body, wanted={b"VMAD"})
            for n in (n.casefold() for _, vm in subs for n in vmad_script_names(vm)):
                scripts.setdefault(n, set()).add(origin)
    for n in sorted(scripts):
        if n not in loose and n not in bsa: (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        with contextlib.suppress(OSError, KeyError), loose[n].open("rb") as f:
            if f.read(4) not in (b"\xfa\x57\xc0\xde", b"\xde\xc0\x57\xfa"): corrupt.append(n)
    from modops_sort import script_conflicts
    older = [f"{r['script']}: {r['winner']} beats {r['expected']} ({r['rule']})" for r in script_conflicts(Path(ctx.mo2) / "mods", modops.ordered_mods(ctx.profile_dir)) if r["winner"] != r["expected"]]
    return {"status": "FAIL" if deleted or corrupt else "WARN" if missing or older else "INFO" if known else "PASS",
        "quests_checked": len(win), "scripts_checked": len(scripts),
        "deleted_quests": deleted, "missing_pex": missing, "known_missing": known, "corrupt_pex": corrupt, "older_scripts": older}
def vfs_pbr_clobbers(ctx, order=None):
    seen = {}
    for m in (m for m in order or modops.ordered_mods(ctx.profile_dir) if not re.search(r"output|^modops - ", m, re.I)):
        pbr = (root := Path(ctx.mo2) / "mods" / m).is_dir() and (re.search(r"\b(?:true\s*pbr|pbr(?:ed)?)\b", m, re.I) or any(q.name.casefold() == "pbrnifpatcher" and q.is_dir() for q in root.iterdir()))
        for rel in (f.relative_to(root).as_posix().casefold() for f in (root / "textures").rglob("*.dds")):
            if (pbr or rel in seen) and not rel.startswith(("textures/actors/character/facegendata/", "textures/terrain/")): seen[rel] = None if pbr else m
    by = Counter(filter(None, seen.values()))
    return {"clobbered_files": by.total(), "top_clobberers": [m for m, _ in by.most_common(5)]}
def holistic_qa(ctx):
    import modops_sort as so, modops_vfs_engine as v
    prof, order = Path(ctx.profile_dir), v.ordered_mods(ctx.profile_dir)
    st = lambda bad, warn=False, known=True, info=False, **kw: {"status": "FAIL" if bad else "WARN" if warn else "INFO" if info else "PASS" if known else "UNKNOWN", **kw}
    off = _safe(lambda: so.vfs_ui_map_guard(ctx.mo2, order[::-1])[1], {})
    hit = lambda *codes: sorted(m for m, c in off.items() if c in codes)
    mod = lambda pat: next((Path(ctx.mo2) / "mods" / m for m in order if re.search(pat, m, re.I)), None)
    dr, c1, tex, vg = (_read_json(prof / f"modops-{n}.json") or {} for n in ("deleted-records", "c1", "textures", "vfs-guard"))
    ds, udr = dr.get("status"), (dr.get("udr") or {}).get("by_plugin")
    vanilla = ds == "WARN" and udr is not None and v._folded(udr) <= v._folded([*v._implicit(ctx), "ccBGSSSE001-Fish.esm"])
    gfx, trp, pandora, ui = [], mod(r"\btheo.?s render pipeline\b"), mod(r"^pandora output$"), hit("CORRUPT_SWF", "VANILLA_SWF_REGRESSION", "ORPHAN_PAPER_MAP")
    if trp:
        ini, usr = (w[1] if (w := winning_file(ctx, order, f"skse/plugins/theosrenderpipeline{x}ini")) else None for x in (".", ".user."))
        low, usr = (so._read_low(f) if f else "" for f in (ini or next(trp.rglob("TheosRenderPipeline.ini"), None), usr))
        sharp = re.search(r"(?m)^\s*sharpening\s*=\s*(?:true|1)\b", usr if re.search(r"(?m)^\s*sharpening\s*=", usr) else low)
        checks = (("TRP_DLL", any(trp.rglob("*.dll"))), ("TRP_INI_NEURAL", "neuralrenderingenabled" in low), ("TRP_DOUBLE_SHARPENING", not sharp))
        gfx = [k for k, ok in (*checks, *(("TRP_LANG_ZH_TW", any(trp.rglob("zh-TW.ini"))),) * (getattr(ctx, "lang", "zh") != "en")) if not ok]
    cs = _read_json(w[1]) if (w := winning_file(ctx, order, "skse/plugins/communityshaders/settingsuser.json")) else None
    if isinstance(cs, dict) and re.match(r"[2-9]|\d\d", str(cs.get("Version"))):
        hdr, en = ((_read_json(prof / "modops-hardware-report.json") or {}).get("display") or {}).get("hdr_active"), (cs.get("HDR Display") or {}).get("enableHDR") is True
        act = "\n" + "\n".join(pl := _safe(lambda: modops.active_plugins_list(prof), ())).casefold() + "\n"
        wx = any(re.search(r"^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\.esp)", p, re.I) for p in pl)
        gfx += [k for k, on in (("CS_HDR_DISABLED_ON_HDR_DISPLAY", hdr is True and not en), ("CS_HDR_ENABLED_ON_SDR_DISPLAY", hdr is False and en),
            ("LUX_HDR_ON_SDR_DISPLAY", hdr is False and "\nlux - hdr.esp\n" in act),
            ("CS_PHYSICAL_SKY_WEATHER_CONFLICT", wx and (cs.get("Disable at Boot") or {}).get("PhysicalSky") is not True)) if on]
    wq = _read_json(prof / "modops-world.json") or _read_json(prof / "modops-worldqa.json") or {}
    vf = _safe(lambda: next((x for d in (wq.get("evidence") or {}, wq) for x in ((d.get("frame_metrics") or {}).get("visual_fidelity"), *((s.get("image") or {}).get("visual_fidelity") for s in reversed(d.get("screenshots") or ()) if isinstance(s, dict))) if isinstance(x, dict)), {}), {})
    chv = ("CHARACTER_NECK_SEAM_OR_GREY_FACE", "HAIR_FLOATING_EXPLODED")
    adv = _safe(lambda: [f for f in wq["advisor"]["summary"]["warnings"] if f in chv], [])
    gfx = list(dict.fromkeys([*gfx, *(f for k in ("warnings", "flags") for f in (vf.get(k) or ()) if isinstance(f, str)), *adv]))
    pbr, hair = _safe(lambda: vfs_pbr_clobbers(ctx, order), {"clobbered_files": 0, "top_clobberers": []}), hit("ORPHAN_HAIR_PATCH")
    ca = "meshes/actors/character/character assets/"
    bsa_sk = lambda rel: any(rel in {e["name"].casefold() for e in _safe(lambda q=q: v.bsa_inventory(q), ())}
        for _, r in _vfs_roots(ctx) for q in r.glob("*.bsa"))
    skel = {n: any(winning_file(ctx, order, r) is not None or bsa_sk(r) for r in (f"{ca}{n}.nif", *((ca[:-1] + " female/skeleton_female.nif",) if n == "skeleton_female" else ())))
        for n in ("skeleton", "skeleton_female")}
    aw = list(filter(None, ("OAR_PRELOADING_ENABLED" if (w := winning_file(ctx, order, "skse/plugins/openanimationreplacer.ini")) and (
        _ini_value(w[1], "Experimental", "bDisablePreloading") or "").casefold() in ("false", "0", "no", "off") else "",
        "SMP_PHYSICS_DLL_MISSING" if mod(r"\b(?:vanilla hair remake smp|hdt[\s-]?smp|fsmp)\b")
        and not winning_file(ctx, order, "skse/plugins/hdtsmp64.dll") else "")))
    def wind_bad():
        fc = _read_json(winning_file(ctx, order, "skse/plugins/hdtskinnedmeshconfigs/configs.json")[1])
        wd = fc.get("wind") or {}
        return wd.get("enabled") is True and float(wd.get("windStrength") or 0) > 0.1
    def low_mass():  # no <mass>: assume low
        roots = _vfs_roots(ctx)
        dirs = {x.parent.relative_to(r).as_posix() for m, r in roots if "vanilla hair remake" in m.casefold() for x in r.rglob("*.xml")}
        won = {(d, x.name.casefold()): x for d in dirs for _, r in roots for x in (r / d).glob("*.xml")}
        xml = "".join(x.read_text("utf-8", "replace") for x in won.values())
        mass = [float(n) for n in re.findall(r"(?i)<mass>([\s\d.e+-]+)</mass>", re.sub("(?s)<!--.*?-->", "", xml))]
        return not mass or any(0 < n <= 0.2 for n in mass)
    if mod(r"\bvanilla hair remake\b") and winning_file(ctx, order, "skse/plugins/hdtsmp64.dll"):
        aw += ["FSMP_WIND_EXPLOSION"] if _safe(wind_bad, False) and _safe(low_mass, True) else []
    fam = lambda m: re.sub(r"(?:[\s_-]+(?:v?\d[\w.]*|update|fix|hotfix|patch|cbbe|3ba|3bbb|bhunp|unp|himbo|sos|tng|rsv|vanilla))+$", "", m.casefold())
    def skin_bad(g):
        h, b, *sk = (winning_file(ctx, order, f"textures/actors/character/{g}/{g}{p}.dds")
          for p in ("head", "body_1", "head_sk", "body_1_sk"))
        dummy = any(s and s[1].stat().st_size <= 256 for s in sk)
        return h and b and fam(h[0]) != fam(b[0]) or dummy and any(x and not re.search("bnp", x[0], re.I) for x in (h, b))
    act = {p.casefold() for p in _safe(lambda: modops.active_plugins_list(prof), ())}
    big = lambda w: w and w[1].stat().st_size > 200_000
    tri_hi = lambda w: w and (struct.unpack_from("<I", b, 8)[0] > 2000 if len(b := w[1].read_bytes()[:12]) == 12 and b.startswith(b"FRTRI003") else big(w))
    ft, fh = (winning_file(ctx, order, ca + "femalehead." + x) for x in ("tri", "nif"))
    hph = lambda: ft and (tri_hi(ft) or re.search(r"\b(?:for\s+hph|with\s+high\s+poly\s+head)\b", ft[0], re.I)) and ("high poly head.esm" not in act and not big(fh))
    want = act - {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}
    pmap = {k: Path(e.path) for _, r in (_vfs_roots(ctx) if want else ()) for e in _safe(lambda r=r: list(os.scandir(r)), ())
      if (k := e.name.casefold()) in want and e.is_file(follow_symlinks=False)}
    def npc7(p):
        if (fp := pmap.get(p)) is None: return False
        with fp.open("rb") as f:
            m = (h := v.read_tes4(f, n := fp.stat().st_size))["masters"]
            return any(k == b"NPC_" and (i & 0xFFFFFF) == 7 and (i >> 24) < len(m) and m[i >> 24].casefold() == "skyrim.esm"
              for _p, k, _f, i, _e, _d in v.iter_records(f, n, h["start"], top={b"NPC_"}))
    cw = [c for c, on in (("SKIN_HEAD_BODY_MISMATCH", any(_safe(lambda g=g: skin_bad(g), False) for g in ("male", "female"))),
      ("ORPHAN_HPH_ASSET", _safe(hph, False)), ("PLAYER_NPC_OVERRIDE", any(_safe(lambda p=p: npc7(p), False) for p in sorted(want)))) if on]
    cw += [f for f in gfx if f in chv]
    rx = r"(?i)^(?:data[\\/])?[^\\/]+_swap\.ini$"
    rules = lambda j: d if isinstance(d := _safe(lambda: _read_json(j)), list) else ([d] if d else ())
    pw = ["RFR_LEGACY_BOS_TARGET"] if winning_file(ctx, order, "skse/plugins/po3_baseobjectswapper.dll") and _safe(
      lambda: any(isinstance(t, dict) and re.match(rx, str(t.get("target"))) for _, r in _vfs_roots(ctx)
      for d in r.iterdir() if d.is_dir() and d.name.casefold() == "runtimefileresolver"
      for j in d.glob("*.json") for t in rules(j)), False) else []
    if winning_file(ctx, order, "skse/plugins/whereabouts.dll"):
        pw += ["KNOWN_CTD_DLL_WHEREABOUTS"]
    dims = {"mods": st(False, retired_duplicates=hit("LOWER_RES_DUPLICATE", "OBSOLETE_DOWNSCALE_PACK", "SUPERSEDED_BY_UPGRADE_CHAIN")),
        "conflicts": st(ds == "FAIL", ds not in (None, "PASS") and not vanilla, bool(dr), vanilla),
        "graphics": st(c1.get("status") == "FAIL", bool(gfx), bool(c1 or trp or gfx), missing=gfx, **({"visual_fidelity": vf} if vf else {})),
        "patches": st(vg.get("status") == "FAIL" or vg.get("ok") is False,
            vg.get("status") == "WARN" or bool(vg.get("offenders") or pw), bool(vg or pw),
            **({"warnings": pw} if pw else {})),
        "animations": st(False, bool(hit("FEMALE_ANIM_SHARED_LEAK") or aw or pandora and not any(pandora.rglob("*.hkx"))), leaks=hit("FEMALE_ANIM_SHARED_LEAK"),
            **({"warnings": aw} if aw else {})),
        "textures": st(tex.get("purple_gate") == "FAIL", (n := pbr["clobbered_files"]), n or tex.get("purple_gate") in ("PASS", "FAIL"),
            pbr_clobbered=n, pbr_clobberers=pbr["top_clobberers"]),
        "characters": st((kn := bool(order or getattr(ctx, "game", None))) and not skel["skeleton"], kn and not skel["skeleton_female"] or hair or bool(cw), kn or any(skel.values()),
            orphan_hair_patches=hair, high_poly_hair=bool(mod(r"\b(?:vanilla hair remake|high poly vanilla hair)\b")
            or winning_file(ctx, order, ca + "hair/male/hairmaleimperial1.nif")), **skel, **({"warnings": cw} if cw else {})),
        "quests": _safe(lambda: quest_script_audit(ctx)), "audio_ui": st(bool(hit("CORRUPT_SWF")), bool(ui), mods=ui)}
    return {"dimensions": dims}
def static_findings(ctx):
    import modops_vfs_engine as vfs
    return _findings(_safe(lambda: holistic_qa(ctx)), _safe(lambda: vfs.live_counterexamples(ctx)))
def _findings(qa, live):
    dims = qa.get("dimensions") or {}
    out = [f"{k} {d.get('status')}: {', '.join(map(str, d.get('warnings') or d.get('missing') or ())) or 'see --json'}" for k, d in dims.items() if d.get("status") in ("WARN", "FAIL", "ERROR")]
    return out + [f"{r['id']} {r['problem']}" for r in live] if isinstance(live, list) else [f"static checks: {live.get('error')}"]
def doctor_lines(rep):
    from modops_ready import gate_lines
    play, found = rep["ready_to_play"], _findings(rep["holistic_qa"], rep["live_counterexamples"])
    head = "YES" if play["ready"] else f"NO {play['blockers']}"  # the launcher reads this line
    return [f"[doctor] {line}" for line in (f"ready to play: {head}", *gate_lines(play), *(rep["done"]["summary_zh"] or "").splitlines(), *found)]
