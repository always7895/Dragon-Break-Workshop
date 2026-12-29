from modops_stability import _try
import configparser, os, shutil
from pathlib import Path
from modops_shared import use_shared
use_shared(globals(), 'pandora_c')
PANDORA_BASE_PREFIX = "pandora behaviour engine"
ACTIVE_FILE = Path("Pandora_Engine", "ActiveMods.json")
NON_GRAPH_DIRS = {"animationdatasinglefile", "defaultfemale", "defaultmale", "_1stperson"}
ENGINE_DIRS = _QT100
ENGINE_CODES = {"pandora", "nemesis", "snusnu", "tkds"}  # shipped by Pandora 5.0.0-beta, never stale
WATCH_ROOT = Path("meshes", "actors")
WATCH_SUFFIXES = _QT101
OUTPUT_MOD = "pandora output"
_sha = hash_file
class PandoraPatchMissing(RuntimeError): pass
class PandoraInPlaceError(RuntimeError): pass
def _read_info(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try: parser.read_string("[i]\n" + rtext(path, "utf-8-sig"))
    except configparser.Error: return {}
    return {k.casefold(): v.strip() for k, v in vit(parser, "i")}
def discover_patches(mods_dir, enabled_mods):
    patches = {}
    for mod in enabled_mods:
        for engine in ENGINE_DIRS:
            if nisd(root := Path(mods_dir, mod, engine, "mod")): continue
            for folder in sorted(filter(isd, root.iterdir())):
                code = ncf(folder)
                if (builtin := cf_start(mod, PANDORA_BASE_PREFIX)) and code in patches and not sub2(patches, code, "builtin"): continue
                info = _read_info(folder / "info.ini") if isf(folder / "info.ini") else {}
                patches[code] = mk('code mod name auto hidden builtin graphs folder', code, mod, info.get("name", code), gs(info, "auto"),
                        cfeq(gs(info, "hidden"),
                                "true"), builtin, sorted(ncf(d) for d in folder.iterdir() if isd(d) and ncf(d) not in NON_GRAPH_DIRS), str(folder))
    return patches
def _auto_satisfied(auto, plugins, file_exists):
    return False if not (val := (auto or "").strip()) or cfeq(val, "null") else (cfin(val, plugins) if cf_end(val, _QT102) else bool(file_exists(sl(val))))
def desired_active(patches, spec, plugins, file_exists):
    spec = spec or {}
    activate = smap(cf, gl(spec, "activate"))
    deactivate = smap(cf, gl(spec, "deactivate"))
    plugins = smap(cf, plugins)
    chosen = {}
    for code, p in sitems(patches):
        if code in deactivate or p["hidden"]: continue
        if nv(p, "builtin"): chosen[code] = "shipped by " + p["mod"]
        elif code in activate: chosen[code] = "catalogue pandora_patches.activate"
        elif _auto_satisfied(p["auto"], plugins, file_exists): chosen[code] = "auto condition present: " + p["auto"]
    return chosen, sorted(deactivate)
def check_spec(plan, spec):
    rules = {cf(c): v for c, v in (gmap(spec or {}, "verify")).items()}
    errors = []
    unchecked = []
    for code in plan["active"]:
        if ndict(rule := rules.get(code)):
            unchecked.append(code)
            continue
        wanted = lmap(cf, gl(rule, "graphs"))
        if not (wanted or rule.get("key_strings") or rule.get("no_check")): errors.append(f"{code}: verify rule has no graphs, key_strings or no_check reason")
        if (patch := g2(plan, "patches", code)) is not None: errors.extend('{}: graph {} is not a graph folder of the patch {}'.format(code, g,
                patch['graphs']) for g in wanted if g not in patch["graphs"])
    return errors, unchecked
def adopt_overwrite_outputs(overwrite, output):
    moved = []
    if nisd((root := overwrite / 'meshes/actors')): return moved
    for path in sorted(root.rglob("*.hkx")):
        if nsym(path) and isf(path):
            mkdirp(target := output / (rel := path.relative_to(overwrite)))
            os.replace(path, target)
            moved.append(rel.as_posix())
    for d in sk(lflt(isd, grglob(root)) + [root], lambda p: len(p.parts), rev=True): _try(lambda: d.rmdir(), None, OSError)
    return moved
def merge_active_mods(existing, codes, off=()):
    rows = [dict(r) for r in existing if og(r, "code")]
    seen = {}
    for r in rows: push(seen, cf(r["code"]), r)  # every case variant follows its code
    top = max([p for r in rows if is_int(p := r.get("priority")) and nis(p, bool)] + [0])  # a malformed priority is skipped, not fatal
    for code in suniq(map(cf, codes)):
        if code not in seen:
            top += 1
            rows.append(row := {"code": code, "active": True, "priority": top})
            seen[code] = [row]
        for row in seen[code]: row["active"] = True
    for code in smap(cf, off) & seen.keys():
        for row in seen[code]: row["active"] = False
    return rows
def active_set(rows): return sorted(cf(r["code"]) for r in rows if og(r, "code") and r.get("active"))
def prepare_active_mods(output, mods_dir, enabled_mods, plugins, spec, dry=False):
    patches = discover_patches(mods_dir, enabled_mods)
    chosen, off = desired_active(patches, spec, plugins, lambda rel: any(isf(mods_dir / m / rel) for m in enabled_mods))
    existing = raw if is_list(raw := read_json_or(output / ACTIVE_FILE, [])) else []
    changed = (rows := merge_active_mods(existing, chosen,
        set(off) | {cf(r["code"]) for r in existing if og(r, "code")} - set(patches) - ENGINE_CODES)) != existing
    if changed and not dry: write_json((output / ACTIVE_FILE), rows, indent=2, sort_keys=False)
    return mk('active chosen changed patches', act := active_set(rows), chosen, changed, {c: patches[c] for c in act if c in patches})
_GRAPH_BLOB_MEMO = StatMemo(32, copy_on_return=False)
def verify_output(output, plan, spec):
    spec = spec or {}
    meshes = output / "meshes"
    graphs = {}
    if isd(meshes):
        for p in (x for x in grglob(meshes) if isf(x) and extcf(x) in _QT103): push(graphs, stemcf(p), p)
    rules = {cf(c): v for c, v in (gmap(spec, "verify")).items()}
    missing = []
    if is_list(saved := read_json_or(output / ACTIVE_FILE)):
        now = set(active_set(saved))
        missing.extend(f"{c}: not active in ActiveMods.json after the run" for c in plan["active"] if c not in now)
    blobs = {}
    def blob(p): return blobs[p] if p in blobs else blobs.setdefault(p, _GRAPH_BLOB_MEMO.get_or_compute(p, rbytes))
    for code in plan["active"]:
        if not (rule := rules.get(code)): continue
        missing.extend('{}: graph {} absent from output'.format(code, g) for g in gl(rule, "graphs") if cf(g) not in graphs)
        missing.extend('{}: key string {} not in any output graph'.format(code, text) for text in gl(rule,
                'key_strings') if nany((enc_u(str(text)) in blob(p) for files in graphs.values() for p in files)))
    if missing: raise PandoraPatchMissing("PANDORA_PATCH_MISSING " + "; ".join(missing))
    return sorted(c for c in plan["active"] if c in rules)
_SKIP_ANIM_DIRS = _QF104
def keep_originals(mods_dir, enabled_mods, store):
    for mod in (m for m in enabled_mods if cfne(m, OUTPUT_MOD)):
        if nisd(root := mods_dir / mod / WATCH_ROOT): continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = cf_excl(dirnames, _SKIP_ANIM_DIRS)
            for fn in filenames:
                if not cf_end(fn, WATCH_SUFFIXES): continue
                p = Path(dirpath, fn)
                if nsym(p) and isf(p):
                    mkdirp(dst := store / p.relative_to(mods_dir))
                    shutil.copy2(p, dst)
def _copy_atomic(src, dst): atomic_replace_bytes(dst, rbytes(src), make_parents=True, suffix=".tmp")
def put_originals_back(mods_dir, output, store):
    moved = []
    def info(f): return (fsz(f), fmns(f))
    try:
        for kept in sorted(filter(isf, grglob(store))):
            mod, *parts = kept.relative_to(store).parts
            live = mods_dir.joinpath(mod, *parts)
            receipt = Path(mods_dir, mod, ".modops-install.json")
            if nisf(live) or info(live) == info(kept) or (now := _sha(live)) == (want := _sha(kept)): continue
            if isf(receipt) and fmtime(receipt) > kept.stat().st_ctime: continue  # installed again since: the copy is older
            _copy_atomic(live, output.joinpath(*parts))
            _copy_atomic(kept, live)
            ap_d(moved, 'mod path generated_sha256 restored_sha256', mod, "/".join(parts), now, want)
        if isd(store): shutil.rmtree(store, onerror=lambda fn, target, _e: (os.chmod(target, 0o700), fn(target)))
    except OSError as exc: raise PandoraInPlaceError(f"restore impossible: {exc}") from exc
    return moved
