"""Pandora patch activation and post-generation verification."""
from modops_stability import _try
import configparser, os, shutil
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, write_json
PANDORA_BASE_PREFIX, ACTIVE_FILE = "pandora behaviour engine", Path("Pandora_Engine") / "ActiveMods.json"
NON_GRAPH_DIRS, ENGINE_DIRS = {"animationdatasinglefile", "defaultfemale", "defaultmale", "_1stperson"}, ("Nemesis_Engine", "Pandora_Engine")
ENGINE_CODES = {"pandora", "nemesis", "snusnu", "tkds"}  # shipped by Pandora 5.0.0-beta, never stale
WATCH_ROOT, WATCH_SUFFIXES, OUTPUT_MOD = Path("meshes") / "actors", (".hkx", ".hkt"), "pandora output"
_sha = hash_file
class PandoraPatchMissing(RuntimeError): pass
class PandoraInPlaceError(RuntimeError): pass
def _read_info(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try: parser.read_string("[i]\n" + path.read_text(encoding="utf-8-sig", errors="replace"))
    except configparser.Error: return {}
    return {k.casefold(): v.strip() for k, v in parser["i"].items()}
def discover_patches(mods_dir, enabled_mods):
    patches = {}
    for mod in enabled_mods:
        for engine in ENGINE_DIRS:
            if not (root := mods_dir / mod / engine / "mod").is_dir(): continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                code = folder.name.casefold()
                builtin = mod.casefold().startswith(PANDORA_BASE_PREFIX)
                if builtin and code in patches and not patches[code]["builtin"]: continue
                info = _read_info(folder / "info.ini") if (folder / "info.ini").is_file() else {}
                graphs = sorted(d.name.casefold() for d in folder.iterdir() if d.is_dir() and d.name.casefold() not in NON_GRAPH_DIRS)
                patches[code] = {"code": code, "mod": mod, "name": info.get("name", code), "auto": info.get("auto", ""), "hidden": info.get("hidden", "").casefold() == "true", "builtin": builtin, "graphs": graphs, "folder": str(folder)}
    return patches
def _auto_satisfied(auto, plugins, file_exists):
    if not (val := (auto or "").strip()) or val.casefold() == "null": return False
    return val.casefold() in plugins if val.casefold().endswith((".esp", ".esm", ".esl")) else bool(file_exists(val.replace("\\", "/")))
def desired_active(patches, spec, plugins, file_exists):
    spec = spec or {}
    activate = {str(c).casefold() for c in spec.get("activate", [])}
    deactivate = {str(c).casefold() for c in spec.get("deactivate", [])}
    plugins, chosen = {str(p).casefold() for p in plugins}, {}
    for code, p in sorted(patches.items()):
        if code in deactivate or p["hidden"]: continue
        if not p["builtin"]: chosen[code] = "shipped by " + p["mod"]
        elif code in activate: chosen[code] = "catalogue pandora_patches.activate"
        elif _auto_satisfied(p["auto"], plugins, file_exists): chosen[code] = "auto condition present: " + p["auto"]
    return chosen, sorted(deactivate)
def check_spec(plan, spec):
    rules = {str(c).casefold(): v for c, v in ((spec or {}).get("verify") or {}).items()}
    errors = []
    unchecked = []
    for code in plan["active"]:
        if not isinstance(rule := rules.get(code), dict):
            unchecked.append(code)
            continue
        wanted = [str(g).casefold() for g in rule.get("graphs", [])]
        if not (wanted or rule.get("key_strings") or rule.get("no_check")): errors.append(f"{code}: verify rule has no graphs, key_strings or no_check reason")
        if (patch := (plan.get("patches") or {}).get(code)) is not None: errors.extend(f"{code}: graph {g} is not a graph folder of the patch {patch['graphs']}" for g in wanted if g not in patch["graphs"])
    return errors, unchecked
def adopt_overwrite_outputs(overwrite, output):
    moved = []
    root = overwrite / "meshes" / "actors"
    if not root.is_dir(): return moved
    for path in sorted(root.rglob("*.hkx")):
        if not path.is_symlink() and path.is_file():
            (target := output / (rel := path.relative_to(overwrite))).parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            moved.append(rel.as_posix())
    for d in sorted([p for p in root.rglob("*") if p.is_dir()] + [root], key=lambda p: len(p.parts), reverse=True): _try(lambda: d.rmdir(), None, OSError)
    return moved
def merge_active_mods(existing, codes, off=()):
    rows = [dict(r) for r in existing if isinstance(r, dict) and r.get("code")]
    seen = {}
    for r in rows: seen.setdefault(str(r["code"]).casefold(), []).append(r)  # every case variant follows its code
    top = max([p for r in rows if isinstance(p := r.get("priority"), int) and not isinstance(p, bool)] + [0])  # a malformed priority is skipped, not fatal
    for code in sorted({str(c).casefold() for c in codes}):
        if code not in seen:
            top += 1
            rows.append(row := {"code": code, "active": True, "priority": top})
            seen[code] = [row]
        for row in seen[code]: row["active"] = True
    for code in {str(c).casefold() for c in off} & seen.keys():
        for row in seen[code]: row["active"] = False
    return rows
def active_set(rows): return sorted(str(r["code"]).casefold() for r in rows if isinstance(r, dict) and r.get("code") and r.get("active"))
def prepare_active_mods(output, mods_dir, enabled_mods, plugins, spec, dry=False):
    patches = discover_patches(mods_dir, enabled_mods)
    chosen, off = desired_active(patches, spec, plugins, lambda rel: any((mods_dir / m / rel).is_file() for m in enabled_mods))
    path = output / ACTIVE_FILE
    existing = raw if isinstance(raw := read_json_or(output / ACTIVE_FILE, []), list) else []
    changed = (rows := merge_active_mods(existing, chosen, set(off) | {str(r["code"]).casefold() for r in existing if isinstance(r, dict) and r.get("code")} - set(patches) - ENGINE_CODES)) != existing
    if changed and not dry: write_json(path, rows, indent=2, sort_keys=False)
    return {"active": (act := active_set(rows)), "chosen": chosen, "changed": changed, "patches": {c: patches[c] for c in act if c in patches}}
def verify_output(output, plan, spec):
    spec, meshes, graphs = spec or {}, output / "meshes", {}
    if meshes.is_dir():
        for p in (x for x in meshes.rglob("*") if x.is_file() and x.suffix.casefold() in (".hkx", ".xml")): graphs.setdefault(p.stem.casefold(), []).append(p)
    rules, missing, blobs = {str(c).casefold(): v for c, v in (spec.get("verify") or {}).items()}, [], {}
    if isinstance(saved := read_json_or(output / ACTIVE_FILE), list):
        now = set(active_set(saved))
        missing.extend(f"{c}: not active in ActiveMods.json after the run" for c in plan["active"] if c not in now)
    blob = lambda p: blobs.setdefault(p, p.read_bytes())
    for code in plan["active"]:
        if not (rule := rules.get(code)): continue
        missing.extend(f"{code}: graph {g} absent from output" for g in rule.get("graphs", []) if str(g).casefold() not in graphs)
        missing.extend(f'{code}: key string {text} not in any output graph' for text in rule.get('key_strings', []) if not any((str(text).encode('utf-8') in blob(p) for files in graphs.values() for p in files)))
    if missing: raise PandoraPatchMissing("PANDORA_PATCH_MISSING " + "; ".join(missing))
    return sorted(c for c in plan["active"] if c in rules)
_SKIP_ANIM_DIRS = frozenset(("openanimationreplacer", "dynamicanimationreplacer"))
def keep_originals(mods_dir, enabled_mods, store):
    for mod in (m for m in enabled_mods if m.casefold() != OUTPUT_MOD):
        if not (root := mods_dir / mod / WATCH_ROOT).is_dir(): continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.casefold() not in _SKIP_ANIM_DIRS]
            for fn in filenames:
                if not fn.casefold().endswith(WATCH_SUFFIXES): continue
                p = Path(dirpath) / fn
                if not p.is_symlink() and p.is_file():
                    (dst := store / p.relative_to(mods_dir)).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
def _copy_atomic(src, dst): atomic_replace_bytes(dst, Path(src).read_bytes(), make_parents=True, suffix=".tmp")
def put_originals_back(mods_dir, output, store):
    moved = []
    info = lambda f: (f.stat().st_size, f.stat().st_mtime_ns)
    try:
        for kept in sorted(p for p in store.rglob("*") if p.is_file()):
            mod, *parts = kept.relative_to(store).parts
            live, receipt = mods_dir.joinpath(mod, *parts), mods_dir / mod / ".modops-install.json"
            if not live.is_file() or info(live) == info(kept) or (now := _sha(live)) == (want := _sha(kept)): continue
            if receipt.is_file() and receipt.stat().st_mtime > kept.stat().st_ctime: continue  # installed again since: the copy is older
            _copy_atomic(live, output.joinpath(*parts))
            _copy_atomic(kept, live)
            moved.append({"mod": mod, "path": "/".join(parts), "generated_sha256": now, "restored_sha256": want})
        if store.is_dir(): shutil.rmtree(store, onerror=lambda fn, target, _e: (os.chmod(target, 0o700), fn(target)))
    except OSError as exc: raise PandoraInPlaceError(f"restore impossible: {exc}") from exc
    return moved
