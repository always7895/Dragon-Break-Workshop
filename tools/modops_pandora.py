"""Pandora patch activation and post-generation verification."""
from __future__ import annotations
from modops_stability import _try
import configparser, copy, os, shutil, tempfile
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, write_json
PANDORA_BASE_PREFIX, ACTIVE_FILE = "pandora behaviour engine", Path("Pandora_Engine") / "ActiveMods.json"
NON_GRAPH_DIRS, ENGINE_DIRS = {"animationdatasinglefile", "defaultfemale", "defaultmale", "_1stperson"}, ("Nemesis_Engine", "Pandora_Engine")
ENGINE_CODES = {"pandora", "nemesis", "snusnu", "tkds"}  # shipped by Pandora 5.0.0-beta, never stale
WATCH_ROOT, WATCH_SUFFIXES, OUTPUT_MOD = Path("meshes") / "actors", (".hkx", ".hkt"), "pandora output"
RECEIPT_KEYS, _sha = ("sha256", "fomod", "excluded", "transformed", "install_transform", "install_rule_inputs", "esl_flag_clears"), hash_file
class PandoraPatchMissing(RuntimeError): pass
class PandoraInPlaceError(RuntimeError): pass
def _read_info(path: Path) -> dict:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try: parser.read_string("[i]\n" + path.read_text(encoding="utf-8-sig", errors="replace"))
    except configparser.Error: return {}
    return {k.casefold(): v.strip() for k, v in parser["i"].items()}
def discover_patches(mods_dir: Path, enabled_mods):
    patches = {}
    for mod in enabled_mods:
        for engine in ENGINE_DIRS:
            if not (root := mods_dir / mod / engine / "mod").is_dir(): continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                code, builtin = folder.name.casefold(), mod.casefold().startswith(PANDORA_BASE_PREFIX)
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
    rules, errors, unchecked = {str(c).casefold(): v for c, v in ((spec or {}).get("verify") or {}).items()}, [], []
    for code in plan["active"]:
        if not isinstance(rule := rules.get(code), dict):
            unchecked.append(code)
            continue
        wanted = [str(g).casefold() for g in rule.get("graphs", [])]
        if not (wanted or rule.get("key_strings") or rule.get("no_check")): errors.append(f"{code}: verify rule has no graphs, key_strings or no_check reason")
        if (patch := (plan.get("patches") or {}).get(code)) is not None: errors.extend(f"{code}: graph {g} is not a graph folder of the patch {patch['graphs']}" for g in wanted if g not in patch["graphs"])
    return errors, unchecked
def adopt_overwrite_outputs(overwrite: Path, output: Path):
    moved, root = [], overwrite / "meshes" / "actors"
    if not root.is_dir(): return moved
    for path in sorted(root.rglob("*.hkx")):
        if not path.is_symlink() and path.is_file():
            (target := output / (rel := path.relative_to(overwrite))).parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            moved.append(rel.as_posix())
    for d in sorted([p for p in root.rglob("*") if p.is_dir()] + [root], key=lambda p: len(p.parts), reverse=True): _try(lambda: d.rmdir(), None, OSError)
    return moved
def merge_active_mods(existing, codes, off=()):
    rows, seen = [dict(r) for r in existing if isinstance(r, dict) and r.get("code")], {}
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
def prepare_active_mods(output: Path, mods_dir: Path, enabled_mods, plugins, spec, dry=False):
    patches = discover_patches(mods_dir, enabled_mods)
    chosen, off = desired_active(patches, spec, plugins, lambda rel: any((mods_dir / m / rel).is_file() for m in enabled_mods))
    path, existing = output / ACTIVE_FILE, (raw if isinstance(raw := read_json_or(output / ACTIVE_FILE, []), list) else [])
    changed = (rows := merge_active_mods(existing, chosen, set(off) | {str(r["code"]).casefold() for r in existing if isinstance(r, dict) and r.get("code")} - set(patches) - ENGINE_CODES)) != existing
    if changed and not dry: write_json(path, rows, indent=2, sort_keys=False)
    return {"active": (act := active_set(rows)), "chosen": chosen, "changed": changed, "patches": {c: patches[c] for c in act if c in patches}}
def verify_output(output: Path, plan, spec):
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
def _md5(path: Path) -> str: return hash_file(path, "md5")
def snapshot_meshes(mods_dir: Path, enabled_mods):
    snap = {}
    for mod in enabled_mods:
        if mod.casefold() == OUTPUT_MOD or not (root := mods_dir / mod / WATCH_ROOT).is_dir(): continue
        for p in root.rglob("*"):
            if p.suffix.casefold() in WATCH_SUFFIXES and not p.is_symlink() and p.is_file():
                st = p.stat()
                snap[(mod, p.relative_to(mods_dir / mod).as_posix())] = (st.st_size, st.st_mtime_ns, _sha(p))
    return snap
def changed_in_place(snap, mods_dir: Path):
    out = []
    for (mod, rel), (size, mtime, digest) in sorted(snap.items()):
        path = mods_dir / mod / rel
        if (st := _try(lambda p=path: p.stat(), None, OSError)) is None: continue
        if (st.st_size != size or st.st_mtime_ns != mtime) and (now := _sha(path)) != digest: out.append((mod, rel, digest, now))
    return out
def _copy_atomic(src: Path, dst: Path): atomic_replace_bytes(dst, Path(src).read_bytes(), make_parents=True, suffix=".tmp")
def _move_out_and_restore(items, mods_dir: Path, output: Path, originals):
    by_mod, staged = {}, {}
    for mod, rel, _w, _n in items: by_mod.setdefault(mod, []).append(rel)
    try:
        for mod, rels in by_mod.items():
            got = originals(mod, rels)
            for rel in rels:
                if (src := (got or {}).get(rel)) is None or not Path(src).is_file(): raise PandoraInPlaceError(f"{mod}: no archive original for {rel}")
                staged[(mod, rel)] = Path(src)
        for mod, rel, want, _n in items:
            if _sha(staged[(mod, rel)]) != want: raise PandoraInPlaceError(f"{mod}: archive original of {rel} is not the expected {want[:12]}")
    except PandoraInPlaceError: raise
    except Exception as exc: raise PandoraInPlaceError(f"restore impossible: {exc}") from exc
    moved = []
    for mod, rel, want, now in items:
        live = mods_dir / mod / rel
        try:
            if _sha(live) != now: raise PandoraInPlaceError(f"{mod}: {rel} changed again while moving")
            _copy_atomic(live, output / rel)
            _copy_atomic(staged[(mod, rel)], live)
        except OSError as exc: raise PandoraInPlaceError(f"{mod}: {rel} move failed: {exc}") from exc
        moved.append({"mod": mod, "path": rel, "generated_sha256": now, "restored_sha256": want})
    return moved
def relocate_in_place(snap, mods_dir: Path, output: Path, originals): return _move_out_and_restore(items, mods_dir, output, originals) if (items := changed_in_place(snap, mods_dir)) else []
def previous_output_paths(output: Path):
    path = output / "Pandora_Engine" / "PreviousOutput.txt"
    return [] if not path.is_file() else [s[m + 5:] for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if (m := (s := line.strip().replace("\\", "/")).casefold().rfind("data/meshes/")) >= 0]
def ships_watched(mods_dir: Path, mod, wanted): return any((mods_dir / mod / r).is_file() for r in wanted) or any(f.suffix.casefold() in WATCH_SUFFIXES for f in (mods_dir / mod / WATCH_ROOT).rglob("*"))
def find_leaked(mods_dir: Path, enabled_mods, output: Path, originals):
    wanted, leaked, unknown, by_mod = previous_output_paths(output), [], [], {}
    for mod in enabled_mods:
        if mod.casefold() == OUTPUT_MOD or not (hits := [rel for rel in wanted if (mods_dir / mod / rel).is_file()]): continue
        stamp = _try(lambda: (mods_dir / mod / '.modops-install.json').stat().st_mtime_ns, -1, OSError)
        if any((mods_dir / mod / r).stat().st_mtime_ns > stamp for r in hits): by_mod[mod] = (hits, stamp)
    for mod, (rels, stamp) in by_mod.items():
        try: got = originals(mod, rels)
        except Exception as exc:
            unknown.extend((mod, r, str(exc)) for r in rels)
            continue
        for rel in rels:
            if (src := (got or {}).get(rel)) is None or not Path(src).is_file():
                unknown.append((mod, rel, "file absent from the archive reinstall"))
                continue
            want, now = _sha(Path(src)), _sha(mods_dir / mod / rel)
            if want != now: (leaked if (mods_dir / mod / rel).stat().st_mtime_ns > stamp else unknown).append((mod, rel, want, now) if (mods_dir / mod / rel).stat().st_mtime_ns > stamp else (mod, rel, "differs from archive but predates the install receipt"))
    return {"leaked": leaked, "unknown": unknown}
def recover_leaked(report, mods_dir: Path, output: Path, originals, dry=True):
    items = report["leaked"]
    if report["unknown"] and not dry: raise PandoraInPlaceError("unknown originals: " + "; ".join(f"{m}/{r}: {why}" for m, r, why in report["unknown"]))
    return [{'mod': m, 'path': r, 'generated_sha256': n, 'restored_sha256': w} for m, r, w, n in items] if dry or not items else _move_out_and_restore(items, mods_dir, output, originals)
class ArchiveOriginals:
    def __init__(self, ctx, modops, entries=None): self.ctx, self.modops, self.entries, self.tmp, self.done = ctx, modops, entries or {}, Path(tempfile.mkdtemp(prefix="pandora-orig-")), {}
    def __call__(self, mod, rels):
        if mod not in self.done: self.done[mod] = self._install(mod)
        return {rel: self.done[mod] / rel for rel in rels}
    def _install(self, mod):
        ctx, m, meta = self.ctx, self.modops, self.ctx.mo2 / "mods" / mod / ".modops-install.json"
        if not meta.is_file(): raise PandoraInPlaceError(f"{mod}: no install receipt")
        receipt = m.load_json(meta)
        entry = dict(self.entries.get(mod) or {}) or {k: receipt.get(k) for k in ("name", "kind", "modid", "fileid", "version")}
        cache = getattr(ctx, "download_cache", None)
        archive = (cache / receipt["archive"]) if cache and receipt.get("archive") else None
        if archive is None or not archive.is_file(): raise PandoraInPlaceError(f"{mod}: archive {receipt.get('archive')} not in cache")
        if not receipt.get("sha256"): raise PandoraInPlaceError(f"{mod}: install receipt has no sha256")
        sandbox = Path(tempfile.mkdtemp(dir=self.tmp))
        (sandbox / "mods").mkdir()
        c2 = copy.copy(ctx)
        c2.mo2, c2.dry, c2.acquire_only, c2.download_cache = sandbox, True, False, None
        if entry.get("kind") == "nexus": c2.verified_nexus_md5 = {mod: (getattr(ctx, "verified_nexus_md5", {}) or {}).get(mod) or _md5(archive)}
        try: m.install_one(c2, entry, archive, expected_sha256=receipt.get("sha256"))
        except Exception as exc: raise PandoraInPlaceError(f"{mod}: archive reinstall failed: {exc}") from exc
        got = sandbox / "mods" / mod
        fresh = m.load_json(got / ".modops-install.json")
        if (diff := [k for k in RECEIPT_KEYS if fresh.get(k) != receipt.get(k)]): raise PandoraInPlaceError(f"{mod}: reinstall differs from the live install receipt ({', '.join(diff)})")
        return got
    def close(self): shutil.rmtree(self.tmp, ignore_errors=True)
