"""Unattended LOD (TexGen, xLODGen, DynDOLOD), EasyNPC, HIMBO BodySlide and grass steps."""
from __future__ import annotations
import os, re, shutil, subprocess, time, xml.etree.ElementTree as ET
from pathlib import Path
from modops_gui_run import COMPLETION_DIALOGS, AutogenError, Hooks, guard, install_output, read_state, run_gui_tool, sha256_text, write_state
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, sha256_bytes
import modops_toolpins as toolpins
from modops_tool_engine import PLUGIN_SUFFIXES, manifest
(REJECTED_STATES), (OUTPUT_RE), (CRLF), (LOD_TOOL_ORDER) = (("ROLLED_BACK", "REJECTED")), (re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")), (chr(13) + chr(10)), (("texgen", "xlodgen", "dyndolod"))
DYNDOLOD_STANDALONE_MODID, DYNDOLOD_RESOURCES_MODID = 68518, 52897
TOOL_EXE_CANDIDATES = {t: tuple(manifest(t)["exe_candidates"]) for t in ("texgen", "dyndolod")}
DEFAULT_WORLDSPACES = ["Tamriel", "DLC2SolstheimWorld", "DLC01SoulCairn", "DLC2ApocryphaWorld", "DLC01FalmerValley"]
DYNDOLOD_PLUGINS_DONE = r"(?m)^.*DynDOLOD plugins generated successfully.*$"
LOD_SWITCHES = (r"-sse", r"-[omdtOMDT]:[^\"]+\\", r"-[pP]:[^\"]+\.txt")
DEFAULT_TOOLS = {t: manifest(t)["defaults"] for t in ("texgen", "xlodgen", "dyndolod")}
TEXGEN_SUCCESS, DYNDOLOD_SUCCESS, LOD_FAILURE_REGEX, LOD_LOG_ERRORS = DEFAULT_TOOLS["texgen"]["success_regex"], DEFAULT_TOOLS["dyndolod"]["success_regex"], DEFAULT_TOOLS["texgen"]["failure_regex"], manifest("dyndolod")["log_errors"]
NATIVE_OUTPUT_DIRS = {"texgen": "TexGen_Output", "dyndolod": "DynDOLOD_Output"}
STAGED_TOOL_DIR, _KEEP_STAGED, PENDING_LOD_FILE = "dyndolod-standalone", (".ini",), "modops-autogen-fresh.json"
(LOD_STRING_ONLY_RE), (LOD_TAIL_SKIP_RE) = (re.compile(r"(?i)^modops - cht (fill|lstring repair)")), (re.compile(r"(?i)^modops - (face forward|classic mcm globals)"))
_LOD_SHA_CACHE, CONFLICT_PATCH_MOD = {}, "ModOps - Conflict Patch"
LOD_OUTPUT_PLUGIN_NAMES = ("dyndolod.esp", "dyndolod.esm", "occlusion.esp")
MODULE_SELECTION = {"op": "click", "id": "btnOK", "name": "OK", "window": "Module Selection", "optional": True, "timeout": 300}
EASYNPC_DEFAULTS = {**manifest("easynpc")["defaults"], **{k: manifest("easynpc")[k] for k in ("setup_steps", "start_steps", "finish_steps")}}
BODY_PARTS = ("SliderPresets", "SliderGroups", "SliderSets")
BODYSLIDE_TREE_PARTS = tuple(manifest("bodyslide")["tree_parts"])
GRASS_READY = ("PASS", "ALREADY_DONE", "PREGENERATED", "CACHE_CLAIMED", "VERIFIED")
def _ensure_dyndolod_wizard_ini(staged_dir: Path):
    ini = Path(staged_dir) / "Edit Scripts" / "DynDOLOD" / "DynDOLOD_SSE.ini"
    if not ini.is_file(): return
    try: text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError: return
    nl, updated, changed = "\r\n" if "\r\n" in text else "\n", [], False
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if re.match(r"(?i)^Wizard\s*=\s*0\b", s): line, changed = "Wizard=1" + nl, True
        elif re.match(r"(?i)^Expert\s*=\s*1\b", s): line, changed = "Expert=0" + nl, True
        updated.append(line)
    if changed: ini.write_text("".join(updated), encoding="utf-8", newline="")
def stage_standalone_tool(ctx, exe):
    source, target = Path(exe).parent, Path(ctx.tools) / STAGED_TOOL_DIR
    target.mkdir(parents=True, exist_ok=True)
    for src in sorted(p for p in source.rglob("*") if p.is_file()):
        rel = src.relative_to(source)
        if rel.parts and rel.parts[0].casefold() in ("logs", "docs"): continue
        dst = target / rel
        if dst.exists() and (dst.suffix.casefold() in _KEEP_STAGED or (dst.stat().st_size == src.stat().st_size and int(dst.stat().st_mtime) >= int(src.stat().st_mtime))): continue
        (dst.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(src, dst))
    _ensure_dyndolod_wizard_ini(target)
    return target / Path(exe).name
def name_unresolved_formid(ctx, message):
    """Append the plugin owning an `Unresolved FormID [FExxxyyy]` light slot (effective load order) so the broken pair is visible. Never raises."""
    if not (m := re.search(r"Unresolved FormID \[FE([0-9A-F]{3})([0-9A-F]{3})\]", message)): return message
    try:
        from modops_translate import _implicit_plugins
        from modops_vfs_engine import _index_locations, _plugin_header, active_plugins, effective_load_order
        where, implicit, names, seen = _index_locations(ctx.mo2, ctx.profile_dir, Path(g) / "Data" if (g := getattr(ctx, "game", None)) else None), _implicit_plugins(ctx), [], set()
        for name in [*implicit, *(active_plugins(ctx.profile_dir) or [])]:
            if name.casefold() in where and name.casefold() not in seen: names.append(name) or seen.add(name.casefold())
        light = [n for n in effective_load_order(names, {k: {"path": v[0]} for k, v in where.items()}, implicit=implicit) if n.lower().endswith(".esl") or _plugin_header(where[n.casefold()][0])["flags"] & 0x200]
        return f"{message} (slot 0x{int(m[1], 16):X} = {light[int(m[1], 16)]!r}, record 0x{m[2]})"
    except Exception: return message  # diagnostics must never mask the tool failure
def mo2_launcher(ctx): return lambda exe, args: subprocess.Popen([str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline(args), str(exe)], cwd=ctx.mo2)
def default_hooks(ctx):
    from modops_uia import UiaPowerShell
    return Hooks(launch=mo2_launcher(ctx), uia=UiaPowerShell())
def output_row_matches(name, base):
    low, key = str(name).casefold(), base.casefold()
    return low == key or low.startswith(key + " - ")
def hidden_outputs(tools): return [t["output_mod"] if isinstance(t, dict) else DEFAULT_TOOLS[t]["output_mod"] for t in tools]
def _enable_lod_mod(profile_dir: Path, mod_name: str):
    path = Path(profile_dir) / "modlist.txt"
    if not mod_name or not path.is_file(): return False
    raw, key, changed, out = path.read_bytes(), mod_name.casefold(), False, []
    text, bom = (raw[3:].decode("utf-8"), b"\xef\xbb\xbf") if raw.startswith(b"\xef\xbb\xbf") else (raw.decode("utf-8"), b"")
    for line in text.splitlines(keepends=True):
        if line.rstrip(CRLF).startswith("-") and line.rstrip(CRLF)[1:].casefold() == key: line, changed = "+" + line[1:], True
        out.append(line)
    if changed: atomic_replace_bytes(path, bom + "".join(out).encode("utf-8"))
    return changed
def _worldqa_sidecars(path):
    import modops_worldqa as wq
    return wq._sidecars(Path(path))
class LodOutputsHidden:
    def __init__(self, profile_dir, bases, deactivate=()):
        self.profile_dir, self.bases = Path(profile_dir), list(bases)
        ((lambda __modops_v_91: setattr((self), 'deactivate', __modops_v_91))({Path(str(n)).name.casefold() for n in deactivate}), (lambda __modops_v_92: setattr((self), '_plugin_files', __modops_v_92))([Path(n) for n in deactivate if Path(str(n)).is_file()]))
        self._renamed, self.hidden, self._files = [], [], []
    def _unhide(self):
        err = None
        while self._renamed:
            p = self._renamed.pop()
            try: os.replace(p.with_name(p.name + ".mohidden"), p)
            except OSError as exc: err = err or exc
        if err is not None: raise err
    def _render(self, text):
        out = []
        for line in text.splitlines(keepends=True):
            body = line.rstrip(CRLF)
            if body.startswith("+") and any(output_row_matches(body[1:], b) for b in self.bases):
                (self.hidden.append(body[1:]), line := ("-" + line[1:]))
            out.append(line)
        return "".join(out).encode("utf-8")
    def __enter__(self):
        import modops_worldqa as wq
        owner = self
        class _ModList(wq.ProfileFile):
            def render(self, text): return owner._render(text)
        class _Plugins(wq.ProfileFile):
            def render(self, text): return None if not owner.deactivate else "".join(line[1:] if line.startswith("*") and line.strip()[1:].casefold() in owner.deactivate else line for line in text.splitlines(keepends=True)).encode("utf-8")
        ((lambda __modops_v_118: setattr((self), '_files', __modops_v_118))([_ModList(self.profile_dir / "modlist.txt"), _Plugins(self.profile_dir / "plugins.txt"), wq.ProfileFile(self.profile_dir / "loadorder.txt")]), entered := ([]))
        try:
            for item in self._files:
                (item.__enter__(), entered.append(item))
            for p in self._plugin_files:
                (os.replace(p, p.with_name(p.name + ".mohidden")), self._renamed.append(p))
        except BaseException:
            try: self._unhide()
            finally:
                for item in reversed(entered): item.__exit__(None, None, None)
            raise
        return self
    def __exit__(self, *exc):
        err = None
        try: self._unhide()
        except OSError as e: err = e
        for item in reversed(self._files):
            try: item.__exit__(*exc)
            except OSError as e: err = err or e
        if err is not None:
            (left := ([str(f.path) for f in self._files if any(s.exists() for s in _worldqa_sidecars(f.path))]), print(f"[autogen] WARNING: modlist restore failed ({err}); backup sidecar left for {', '.join(left or ['the profile'])}; the next go restores it"))
            raise err
        return False
def _plugins(folder: Path):
    try: return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES)
    except OSError: return []
def lod_output_dependents(ctx):
    from modops_conflicts import _plugin_masters
    found = []
    for mod in enabled_mods(ctx.profile_dir):
        folder = ctx.mo2 / "mods" / mod
        for stale in (folder.glob("*.mohidden") if folder.is_dir() else ()):
            orig = stale.with_name(stale.name[:-len(".mohidden")])
            if orig.suffix.casefold() in PLUGIN_SUFFIXES and not orig.exists() and orig.name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES and any(str(m).casefold() in LOD_OUTPUT_PLUGIN_NAMES for m in _plugin_masters({"path": stale})): os.replace(stale, orig)
        for p in _plugins(folder):
            if p.name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES and any(str(m).casefold() in LOD_OUTPUT_PLUGIN_NAMES for m in _plugin_masters({"path": p})): found.append(p)
    return found
def enabled_mods(profile_dir: Path):
    try: return [l[1:] for l in (profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if l.startswith("+")]
    except OSError: return []
def plugin_fingerprint(ctx, *, skip=None):
    skip = skip or (lambda _n: False)
    return sha256_text([[m, p.name, p.stat().st_size] for m in enabled_mods(ctx.profile_dir) if not skip(m) for p in _plugins(ctx.mo2 / "mods" / m)])
def register_fresh_output(ctx, mod, kind, state_path, fingerprint):
    if (rows := getattr(ctx, "_autogen_fresh", None)) is None:
        rows = []
        try: ctx._autogen_fresh = rows
        except AttributeError: return
    rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() != str(mod).casefold()]
    rows.append({"mod": mod, "kind": kind, "state_path": str(state_path), "fingerprint": fingerprint})
def disable_output(ctx, mod):
    modlist = Path(ctx.profile_dir) / "modlist.txt"
    try: lines = modlist.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    except OSError: return False
    changed, key, out = False, str(mod).casefold(), []
    for line in lines:
        if line.startswith("+") and line[1:].strip().casefold() == key: line, changed = "-" + line[1:], True
        out.append(line)
    if changed: atomic_replace_bytes(modlist, "".join(out).encode("utf-8"))
    return changed
def quarantine_digest(folder):
    for name in (".modops-install.json", ".modops-autogen.json"):
        if (r := Path(folder) / name).is_file(): return hashlib_sha256(r)
    return ""
def hashlib_sha256(path): return hash_file(path)
def quarantine_outputs(ctx, mods):
    data = read_state(path := Path(ctx.profile_dir) / "modops-quarantine.json")
    for mod in mods: data[mod] = quarantine_digest(Path(ctx.mo2) / "mods" / mod)
    write_state(path, data)
def unquarantine_outputs(ctx, mods):
    data, keys = read_state(path := Path(ctx.profile_dir) / "modops-quarantine.json"), {str(m).casefold() for m in mods}
    kept = {k: v for k, v in data.items() if str(k).casefold() not in keys}
    if kept != data: write_state(path, kept)
def write_pending_lod(ctx, rows): write_state(Path(ctx.profile_dir) / PENDING_LOD_FILE, {"schema": "modops.autogen-fresh.v1", "rows": [dict(r) for r in rows]})
def clear_pending_lod(ctx):
    try: (Path(ctx.profile_dir) / PENDING_LOD_FILE).unlink(missing_ok=True)
    except OSError: pass
    if (rows := getattr(ctx, "_autogen_fresh", None)) is not None: rows[:] = [r for r in rows if r.get("kind") != "lod"]
def recover_killed_lod(ctx):
    if (state := read_state(path := Path(ctx.profile_dir) / "modops-lod-auto.json")).get("status") != "RUNNING": return []
    (disabled := (disable_partial_lod_chain(ctx)), write_state(path, {**state, "status": "INTERRUPTED"}))
    return disabled
def load_pending_lod(ctx):
    if not (rows := [r for r in (read_state(Path(ctx.profile_dir) / PENDING_LOD_FILE).get("rows") or []) if isinstance(r, dict) and r.get("mod")]): return []
    if not lod_chain_state(ctx)["complete"]:
        (disable_partial_lod_chain(ctx), clear_pending_lod(ctx))
        return []
    for r in rows: register_fresh_output(ctx, r["mod"], r.get("kind", "lod"), r.get("state_path", ""), r.get("fingerprint"))
    return rows
def rollback_fresh_outputs(ctx, reason, *, keep=()):
    (rows, done), (kept) = (list(getattr(ctx, "_autogen_fresh", None) or []), []), ({str(m).casefold() for m in (keep or ()) if str(m).strip()})
    for row in (r for r in rows if str(r["mod"]).casefold() not in kept):
        mod, sp = row["mod"], Path(row["state_path"])
        quarantine_outputs(ctx, [mod])
        disable_output(ctx, mod)
        st = read_state(sp)
        st.update(status="ROLLED_BACK", reason=reason, input_fingerprint=row.get("fingerprint") or st.get("input_fingerprint"))
        write_state(sp, st)
        done.append({"mod": mod, "kind": row.get("kind"), "status": "ROLLED_BACK", "reason": reason})
    if rows: ctx._autogen_fresh = [r for r in rows if str(r["mod"]).casefold() in kept]
    if any(r.get("kind") == "lod" for r in done): clear_pending_lod(ctx)
    return done
def _cached_sha(path, cache):
    st = os.stat(path)
    if (row := cache.get(str(path))) and row[0] == st.st_size and row[1] == st.st_mtime_ns: return row[2]
    cache[str(path)] = [st.st_size, st.st_mtime_ns, digest := sha256_bytes(Path(path).read_bytes())]
    return digest
def lod_skipped(name): return bool(OUTPUT_RE.match(name)) or bool(LOD_STRING_ONLY_RE.match(name)) or bool(LOD_TAIL_SKIP_RE.match(name))
def _patch_rows(ctx, mod, plugins, cache):
    rec = read_state(ctx.mo2 / "mods" / mod / ".modops-generate.json")
    if isinstance((val := rec.get("lod_fingerprint") if isinstance(rec, dict) else None), str) and val: return [[mod, "patch-inputs", val]]
    return [[mod, p.name, _safe_cached_sha(p, cache)] for p in plugins]
def _safe_cached_sha(p, cache):
    try: return _cached_sha(p, cache)
    except OSError: return "unreadable"
def _active_plugin_rows(ctx, output_plugins):
    try:
        from modops import implicit_game_plugins
        from modops_conflicts import read_plugin_list
        names = read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True)
        if getattr(ctx, "game", None): names = [n for n in implicit_game_plugins(ctx) if n.casefold() not in {x.casefold() for x in names}] + names
    except (OSError, ValueError, ImportError): return []
    return [n for n in names if n.casefold() not in output_plugins and not LOD_STRING_ONLY_RE.match(n) and not LOD_TAIL_SKIP_RE.match(n) and n.casefold() not in LOD_OUTPUT_PLUGIN_NAMES]
def lod_fingerprint(ctx, cache=None):
    (cache), (rows, out_plugs) = (_LOD_SHA_CACHE if cache is None else cache), ([], set())
    for mod in enabled_mods(ctx.profile_dir):
        plugs = _plugins(ctx.mo2 / "mods" / mod)
        if lod_skipped(mod):
            if OUTPUT_RE.match(mod): out_plugs.update(p.name.casefold() for p in plugs)
        elif mod.casefold().startswith(CONFLICT_PATCH_MOD.casefold()): rows.extend(_patch_rows(ctx, mod, plugs, cache))
        else: rows.extend([mod, p.name, _safe_cached_sha(p, cache)] for p in plugs)
    rows.append(["plugins.txt", _active_plugin_rows(ctx, out_plugs)])
    return sha256_text(rows)
def resolve_output_mod(mods_dir: Path, base: str):
    try: names = sorted(p.name for p in mods_dir.iterdir() if p.is_dir())
    except OSError: names = []
    key = base.casefold()
    return next((n for n in names if n.casefold() == key or n.casefold().startswith(key + " - ")), base)
def _read_install_receipt(folder: Path):
    data = read_json_or(folder / ".modops-install.json", {})
    return data if isinstance(data, dict) else {}
def _catalogue_entries(ctx):
    (data := (read_json_or(cat, {}) if (cat := getattr(ctx, "catalogue", None)) else {}), entries := (data.get("entries") if isinstance(data, dict) else None))
    return entries if isinstance(entries, list) else []
def _is_dyndolod_standalone_entry(entry): return entry.get("modid") == DYNDOLOD_STANDALONE_MODID or ("dyndolod" in str(entry.get("name", "")).casefold() and "standalone" in str(entry.get("name", "")).casefold())
def _is_dyndolod_resources_entry(entry): return entry.get("modid") == DYNDOLOD_RESOURCES_MODID or "dyndolod resources" in str(entry.get("name", "")).casefold()
def _version_key(version_str, name_str=""):
    text = str(version_str or "").strip()
    if not text:
        (m := (re.search(r"(?i)((?:alpha|beta|rc|v)?\d+(?:[.\-_]\d+)*)$", str(name_str or "").strip())), text := (m.group(1) if m else str(name_str or "")))
    return tuple((1, int(s), "") if s.isdigit() else (0, 0, s.casefold()) for tok in re.split(r"[^A-Za-z0-9]+", text) if tok for s in re.findall(r"\d+|[A-Za-z]+", tok))
def _match_mod_folders(mods_dir: Path, entries, *, modid=None, name_pred=None):
    if not mods_dir.is_dir(): return []
    entry_vers = {str(e.get("name", "")).casefold(): _version_key(e.get("version", ""), str(e.get("name", ""))) for e in entries if e.get("name") and ((modid is not None and e.get("modid") == modid) or (name_pred and name_pred(e)))}
    try: folders = [p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink() and not OUTPUT_RE.match(p.name)]
    except OSError: return []
    cands = []
    for folder in folders:
        folded, rec = folder.name.casefold(), _read_install_receipt(folder)
        if folded in entry_vers: cands.append((entry_vers[folded] or _version_key(rec.get("version", ""), folder.name), 1, folder))
        elif (modid is not None and rec.get("modid") == modid) or str(rec.get("name", "")).casefold() in entry_vers: cands.append((_version_key(rec.get("version", ""), rec.get("name") or folder.name), 0, folder))
    cands.sort(key=lambda i: (i[0], i[1], i[2].name.casefold()), reverse=True)
    return [f for _, _, f in cands]
def find_tool(mods_dir: Path, exe_name, *, max_depth=3, preferred_mods=(), strict=False):
    (cands), (pref) = ([c.casefold() for c in ([exe_name] if isinstance(exe_name, str) else exe_name) if c]), ([Path(p) for p in preferred_mods if Path(p).is_dir()])
    if strict: ordered = pref
    else:
        try: all_mods = sorted(p for p in mods_dir.iterdir() if p.is_dir() and not OUTPUT_RE.match(p.name))
        except OSError: return None
        (pkeys := ({p.name.casefold() for p in pref}), ordered := (pref + [p for p in all_mods if p.name.casefold() not in pkeys]))
    for mod in ordered:
        found, stack = {}, [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            try: children = sorted(folder.iterdir())
            except OSError: continue
            for ch in children:
                if ch.is_file() and ch.name.casefold() in cands: found.setdefault(ch.name.casefold(), ch)
                elif ch.is_dir() and depth < max_depth: stack.append((ch, depth + 1))
        for w in cands:
            if w in found: return found[w]
    return None
def _active_entry_names(entries): return {str(e.get("name", "")).casefold() for e in entries if e.get("enabled", True) is not False and not e.get("profile_disabled")}
def _dyndolod_resources_folders(mods_dir: Path, entries=()):
    if not mods_dir.is_dir(): return []
    active, folders = _active_entry_names(entries), []
    for f in sorted(p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink() and not OUTPUT_RE.match(p.name)):
        if (f / ".modops-install.json").is_file():
            if _read_install_receipt(f).get("modid") == DYNDOLOD_RESOURCES_MODID: folders.append(f)
        elif "dyndolod resources" in f.name.casefold() and f.name.casefold() not in active: folders.append(f)
    return folders
def _canonical_resources_folder(ctx, entries, folders):
    if not folders: return None
    (sel), (by_f) = (sorted([e for e in entries if e.get("enabled", True) is not False and not e.get("profile_disabled") and _is_dyndolod_resources_entry(e)], key=lambda e: _version_key(e.get("version", ""), e.get("name", "")), reverse=True)), ({f.name.casefold(): f for f in folders})
    for e in sel:
        if (f := by_f.get(str(e.get("name", "")).casefold())) is not None: return f
    owned = [f for f in folders if _read_install_receipt(f).get("modid") == DYNDOLOD_RESOURCES_MODID]
    return max(owned, key=lambda f: _version_key(_read_install_receipt(f).get("version", ""), f.name)) if owned else max(folders, key=lambda f: _version_key("", f.name))
def stale_dyndolod_resources(ctx, entries):
    folders = _dyndolod_resources_folders(ctx.mo2 / "mods", entries)
    if len(folders) <= 1: return []
    keep, active = _canonical_resources_folder(ctx, entries, folders), _active_entry_names(entries)
    return [f for f in folders if f != keep and f.name.casefold() not in active and (f / ".modops-install.json").is_file() and _read_install_receipt(f).get("modid") == DYNDOLOD_RESOURCES_MODID]
def disable_extra_dyndolod_resources(ctx, entries):
    if getattr(ctx, "dry", False) or len(folders := _dyndolod_resources_folders(ctx.mo2 / "mods", entries)) <= 1: return []
    keep, active = _canonical_resources_folder(ctx, entries, folders), _active_entry_names(entries)
    (extra), (modlist) = ({f.name.casefold() for f in folders if f != keep and f.name.casefold() not in active and not (f / ".modops-install.json").is_file()}), (ctx.profile_dir / "modlist.txt")
    if not extra or not modlist.is_file(): return []
    disabled, out = [], []
    for line in modlist.read_text(encoding="utf-8-sig").splitlines(keepends=True):
        if line.startswith("+") and (nm := line[1:].strip()).casefold() in extra:
            (line := ("-" + line[1:]), disabled.append(nm))
        out.append(line)
    if disabled: atomic_replace_bytes(modlist, "".join(out).encode("utf-8"))
    return disabled
def choose_preset(automation, free_ram_gb):
    if automation.get("preset") in ("Medium", "High"): return automation["preset"]
    return "High" if (free_ram_gb or 0) >= float(automation.get("high_min_free_ram_gb", 24)) else "Medium"
def xlodgen_supports_terrain(exe_path):
    try: data = Path(exe_path).read_bytes()
    except OSError: return False
    return (b"TfrmLODGen" not in data and b"cbObjectsLOD" not in data) or b"cbTerrain" in data or b"Terrain LOD" in data
def prepare_xlodgen(ctx, ensure_xedit):
    (target := (Path(ctx.tools) / "xlodgen" / "xLODGen.exe"), target.parent.mkdir(parents=True, exist_ok=True))
    if not toolpins.matches("xlodgen", target): shutil.copy2(Path(ensure_xedit(ctx)), target)
    return toolpins.require("xlodgen", target)
def ui_steps(tool, preset, worldspaces):
    if tool in ("dyndolod", "xlodgen"):
        win = "DynDOLOD Wizard" if tool == "dyndolod" else "LODGen Options"
        select = [{"op": "check", "name": w, "state": True, "window": win, "optional": w != worldspaces[0], "timeout": 1800 if w == worldspaces[0] else 10} for w in worldspaces]
        start = [{"op": "click", "id": "Button" + preset, "name": preset, "window": win, "timeout": 600}] if tool == "dyndolod" else [{"op": "click", "name": "Generate"}]
        fin = [{"op": "click", "name": "Save and Exit", "fallbacks": ["Save & Exit", "Exit DynDOLOD"]}] if tool == "dyndolod" else [{"op": "click", "name": "Save and Exit"}]
        return {"setup_steps": [dict(MODULE_SELECTION)] + select, "start_steps": start, "finish_steps": fin}
    return {"setup_steps": [dict(MODULE_SELECTION)], "start_steps": [{"op": "click", "id": "Start", "name": "Start", "fallbacks": ["&Start"], "window": "TexGen Options", "timeout": 1800}], "finish_steps": [{"op": "click", "name": "Exit"}]}
def _has_files(folder):
    try: return Path(folder).is_dir() and any(p.is_file() for p in Path(folder).rglob("*"))
    except OSError: return False
def produced_output_dir(tool):
    out, native = Path(tool["output_dir"]), tool.get("native_output_dir")
    return Path(native) if not _has_files(out) and native and _has_files(native) else out
def build_lod_tools(ctx, automation, paths, work: Path, preset):
    worldspaces, tools = list(automation.get("worldspaces") or DEFAULT_WORLDSPACES), []
    for key in LOD_TOOL_ORDER:
        (default, ov), (exe, out), (flow) = (DEFAULT_TOOLS[key], (automation.get("tools") or {}).get(key, {})), (Path(paths[key]), work / key), (ui_steps(key, preset, worldspaces))
        for name in ("setup_steps", "start_steps", "finish_steps"):
            if isinstance(ov.get("ui_" + name), list): flow[name] = ov["ui_" + name]
        proc = ov.get("process") or (f"{exe.stem}|{default['process']}" if exe.stem.casefold() != default["process"].casefold() else default["process"])
        t = {"key": key, "label": key, "exe": str(exe), "args": ["-sse", f"-o:{out}\\", f'-t:{work / "tmp"}\\'], "process": proc, "title_regex": ov.get("title_regex", default["title_regex"]), "error_pane": ov.get("error_pane", default.get("error_pane", "")), "log_path": str(exe.parent / ov.get("log", default["log"])), "success_regex": ov.get("success_regex", default["success_regex"]), "failure_regex": ov.get("failure_regex", default["failure_regex"]),
            "timeout_seconds": int(ov.get("timeout_seconds", default["timeout_seconds"])), "exit_wait_seconds": int(ov.get("exit_wait_seconds", default.get("exit_wait_seconds", 60))), "idle_wait_seconds": int(automation.get("idle_wait_seconds", 1800)), "ui_timeout_seconds": int(ov.get("ui_timeout_seconds", 600)), "output_dir": out, "output_mod": ov.get("output_mod", default["output_mod"]), "allowed_switches": LOD_SWITCHES, "final_log": {"required": {"texgen": [TEXGEN_SUCCESS], "dyndolod": [DYNDOLOD_PLUGINS_DONE] + [rf"(?mi)^.*\bLODGen\S* generated object LOD for {re.escape(w)} successfully.*$" for w in worldspaces]}.get(key, []), "errors": LOD_LOG_ERRORS}, **flow,}
        if key in NATIVE_OUTPUT_DIRS:
            nd = exe.parent / NATIVE_OUTPUT_DIRS[key]
            t["native_output_dir"], t["completion_ready"] = nd, (lambda d=nd, o=out: _has_files(d) or _has_files(o))
        if key in COMPLETION_DIALOGS: t["completion_dialog"] = COMPLETION_DIALOGS[key]
        tools.append(t)
    return tools
def _reusable_tool_output(mods: Path, tool, fingerprint: str):
    folder = mods / (mod_name := resolve_output_mod(mods, tool["output_mod"]))
    if not folder.is_dir() or not (rpath := folder / ".modops-autogen.json").is_file(): return None
    rec = read_state(rpath)
    if rec.get("schema") != "modops.lod-auto.v1" or rec.get("input_fingerprint") != fingerprint or rec.get("tool") != tool["key"]: return None
    try: return mod_name if any(p.is_file() and p.name != ".modops-autogen.json" for p in folder.rglob("*")) else None
    except OSError: return None
def autogen_lod(ctx, spec, hooks: Hooks, *, snapshot, restore, ensure_xedit, free_ram_gb=None, execute=True):
    automation = (spec or {}).get("automation") or {}
    if not automation.get("enabled"): return {"status": "DISABLED"}
    fingerprint, mods, state_path = lod_fingerprint(ctx), ctx.mo2 / "mods", ctx.profile_dir / "modops-lod-auto.json"
    state = read_state(state_path)
    xlod_st = (state.get("tools") or {}).get("xlodgen") or {}
    xlod_pres = xlod_st.get("status") == "PRESERVED_PREBUILT"
    present = all((mods / resolve_output_mod(mods, DEFAULT_TOOLS[k]["output_mod"])).is_dir() for k in LOD_TOOL_ORDER if not (k == "xlodgen" and xlod_pres))
    if xlod_pres: present = present and bool(xlod_st.get("mod")) and (mods / xlod_st["mod"]).is_dir()
    if state.get("input_fingerprint") == fingerprint and present and state.get("status") == "CURRENT" and lod_chain_state(ctx, prebuilt_xlodgen=xlod_pres)["complete"]: return {"status": "CURRENT", "fingerprint": fingerprint}
    if state.get("input_fingerprint") == fingerprint and state.get("status") in REJECTED_STATES: return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason")}
    all_entries = _catalogue_entries(ctx)
    entries = [e for e in all_entries if e.get("enabled", True) is not False and not e.get("profile_disabled")]
    pref_standalone = _match_mod_folders(mods, entries, modid=DYNDOLOD_STANDALONE_MODID, name_pred=_is_dyndolod_standalone_entry)
    forced_mod = automation.get("standalone_mod")
    if forced_mod and (mods / forced_mod).is_dir(): pref_standalone = [mods / forced_mod] + [p for p in pref_standalone if p.name.casefold() != str(forced_mod).casefold()]
    strict, tool_ov, paths, missing = bool(all_entries or forced_mod), automation.get("tools") or {}, {}, []
    for key in ("texgen", "dyndolod"):
        ov_exe = (tool_ov.get(key) or {}).get("exe")
        if (found := find_tool(mods, (ov_exe,) if ov_exe else TOOL_EXE_CANDIDATES[key], preferred_mods=pref_standalone, strict=strict)): paths[key] = toolpins.require(key, found)
        else: missing.append(ov_exe or DEFAULT_TOOLS[key]["exe"])
    if (res_entries := sorted([e for e in entries if _is_dyndolod_resources_entry(e)], key=lambda e: _version_key(e.get("version", ""), e.get("name", "")), reverse=True)):
        (res_folders), (en_set) = (_match_mod_folders(mods, res_entries, modid=DYNDOLOD_RESOURCES_MODID, name_pred=_is_dyndolod_resources_entry)), ({m.casefold() for m in enabled_mods(ctx.profile_dir)} if (ctx.profile_dir / "modlist.txt").is_file() else None)
        if not ([f for f in res_folders if f.name.casefold() in en_set] if en_set is not None else res_folders): missing.append(res_entries[0].get("name", "DynDOLOD Resources"))
    if missing: return {"status": "WAITING_FOR_NEXUS_CLICK", "missing": missing, "note": "DynDOLOD Standalone and Resources are Nexus-only; the click page lists them"}
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    paths["xlodgen"] = prepare_xlodgen(ctx, ensure_xedit)
    for key in ("texgen", "dyndolod"): paths[key] = toolpins.require(key, stage_standalone_tool(ctx, paths[key]), origin="staged copy")
    work = ctx.mo2 / "modops" / "autogen" / "lod"
    shutil.rmtree(work, ignore_errors=True)
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    preset = choose_preset(automation, free_ram_gb)
    write_state(state_path, {**state, "status": "RUNNING", "input_fingerprint": fingerprint})
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": {}}
    installed_snaps, dependents = [], lod_output_dependents(ctx)
    try:
        built, skip_reasons = build_lod_tools(ctx, automation, paths, work, preset), {}
        for tool in built:
            key = tool["key"]
            if key == "xlodgen" and not xlodgen_supports_terrain(tool["exe"]):
                (em := (resolve_output_mod(mods, tool["output_mod"])), (lambda __modops_v_443: (skip_reasons).__setitem__(key, __modops_v_443))(("PRESERVED_PREBUILT", em if (mods / em).is_dir() else None)))
            elif (rm := _reusable_tool_output(mods, tool, fingerprint)) is not None: skip_reasons[key] = ("REUSED_CURRENT", rm)
        for idx, tool in enumerate(built):
            key = tool["key"]
            if key in skip_reasons:
                kind, mod_name = skip_reasons[key]
                if kind == "PRESERVED_PREBUILT": result["tools"][key] = {"status": "PRESERVED_PREBUILT", "reason": "XEDIT_NO_TERRAIN_LOD", "mod": mod_name}
                else:
                    (register_fresh_output(ctx, mod_name, "lod", state_path, fingerprint), (lambda __modops_v_452: (result["tools"]).__setitem__(key, __modops_v_452))({"evidence": "REUSED_CURRENT", "mod": mod_name, "reused": True}))
                if mod_name: _enable_lod_mod(ctx.profile_dir, mod_name)
                continue
            tool["output_dir"].mkdir(parents=True, exist_ok=True)
            if tool.get("native_output_dir"): shutil.rmtree(tool["native_output_dir"], ignore_errors=True)
            try:  # stale .refcache files from an older load order raised Unresolved FormID; a locked cache must not fail LOD
                if key == "dyndolod" and (cache := Path(tool["exe"]).parent / "Edit Scripts" / "DynDOLOD" / "Cache").is_dir(): shutil.rmtree(cache, ignore_errors=print(f"[lod] clearing DynDOLOD cache ({sum(1 for _ in cache.iterdir())} files), it is rebuilt each run") or True)
            except OSError as exc: print(f"[lod] WARNING: DynDOLOD cache not cleared: {exc}")
            pending = [t for t in built[idx:] if t["key"] not in skip_reasons]
            with LodOutputsHidden(ctx.profile_dir, hidden_outputs(pending), dependents) as hidden:
                tool["hidden_outputs"] = list(hidden.hidden)
                try: ev = run_gui_tool(hooks, tool, evidence_path=work / f"{key}-evidence.json")
                except AutogenError as exc:  # keep the exception (and its ui_tree) and only extend the message
                    exc.args = (name_unresolved_formid(ctx, str(exc)), *exc.args[1:])
                    raise
            ev["hidden_outputs"] = tool["hidden_outputs"]
            inst = install_output(ctx, snapshot, restore, produced_output_dir(tool), resolve_output_mod(mods, tool["output_mod"]), schema="modops.lod-auto.v1", fingerprint=fingerprint, extra={"tool": key, "preset": preset})
            _enable_lod_mod(ctx.profile_dir, inst["mod"])
            installed_snaps.append((inst["mod"], inst.get("snapshot")))
            result["tools"][key] = {"evidence": ev["status"], **inst}
            register_fresh_output(ctx, inst["mod"], "lod", state_path, fingerprint)
        absent = [k for k in LOD_TOOL_ORDER if k not in result["tools"]] + [k for k, r in result["tools"].items() if r.get("status") == "PRESERVED_PREBUILT" and not r.get("mod")]
        if absent: raise AutogenError("LOD_CHAIN_INCOMPLETE: missing " + ", ".join(sorted(set(absent))))
        if not lod_chain_state(ctx, prebuilt_xlodgen=(result["tools"].get("xlodgen") or {}).get("status") == "PRESERVED_PREBUILT")["complete"]: raise AutogenError("LOD_CHAIN_INCOMPLETE: outputs do not share one input fingerprint")
    except (AutogenError, OSError) as exc:
        result.update(status="FAILED", error=str(exc), **rollback_lod_chain(ctx, restore, installed_snaps))
        if getattr(exc, "ui_tree", None): result["ui_tree"] = exc.ui_tree
        write_state(state_path, {**result, "input_fingerprint": fingerprint})
        return result
    except BaseException:
        (rollback_lod_chain(ctx, restore, installed_snaps), write_state(state_path, state))
        raise
    ((lambda __modops_v_487: (result).__setitem__("status", __modops_v_487))("CURRENT"), write_state(state_path, {**result, "input_fingerprint": fingerprint}))
    return result
def rollback_lod_chain(ctx, restore, installed_snapshots):
    done, error = [], None
    for mod, snap in reversed(installed_snapshots):
        try:
            if snap: restore(Path(snap))
            done.append(mod)
        except Exception as exc:  # noqa: BLE001
            (error := (error or f"{type(exc).__name__}: {exc}"), print(f"[autogen] WARNING: LOD rollback of {mod} failed: {exc}"))
    if (rows := getattr(ctx, "_autogen_fresh", None)) is not None:
        gone = {m.casefold() for m in done}
        rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() not in gone]
    return {"rolled_back": list(reversed(done)), **({"rollback_error": error} if error else {})}
def lod_chain_state(ctx, prebuilt_xlodgen=None):
    mods = Path(ctx.mo2) / "mods"
    if prebuilt_xlodgen is None: prebuilt_xlodgen = ((read_state(Path(ctx.profile_dir) / "modops-lod-auto.json").get("tools") or {}).get("xlodgen") or {}).get("status") == "PRESERVED_PREBUILT"
    present, missing, prints = [], [], []
    for key in LOD_TOOL_ORDER:
        name = resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
        if not (folder := mods / name).is_dir():
            missing.append(name)
            continue
        (present.append(name), rec := (read_state(folder / ".modops-autogen.json")))
        if key == "xlodgen" and (prebuilt_xlodgen or not rec): continue
        if rec.get("schema") == "modops.lod-auto.v1": prints.append(rec.get("input_fingerprint"))
    mixed = len(set(prints)) > 1
    return {"present": present, "missing": missing, "mixed": mixed, "complete": not missing and not mixed}
def disable_partial_lod_chain(ctx):
    state = lod_chain_state(ctx)
    if not state["present"] or state["complete"]: return []
    mods, plugin_names = Path(ctx.mo2) / "mods", set()
    for mod in state["present"]:
        (disable_output(ctx, mod), plugin_names.update(p.name.casefold() for p in _plugins(mods / mod)))
    quarantine_outputs(ctx, state["present"])
    for fname in ("plugins.txt", "loadorder.txt"):
        target = Path(ctx.profile_dir) / fname
        try: lines = target.read_text(encoding="utf-8-sig").splitlines()
        except OSError: continue
        kept = [l for l in lines if l.lstrip("*").strip().casefold() not in plugin_names]
        if kept != lines: atomic_replace_bytes(target, ("\n".join(kept) + "\n").encode("utf-8"))
    return list(state["present"])
def lstring_repair_rows(ctx):
    from modops_lstring import OVERLAY_MOD
    if OVERLAY_MOD.casefold() not in {m.casefold() for m in enabled_mods(ctx.profile_dir)}: return []
    return [[p.name, _safe_sha_bytes(p)] for p in _plugins(ctx.mo2 / "mods" / OVERLAY_MOD)]
def _safe_sha_bytes(p):
    try: return sha256_bytes(p.read_bytes())
    except OSError: return "unreadable"
def easynpc_fingerprint(ctx):
    base = plugin_fingerprint(ctx, skip=lambda n: bool(OUTPUT_RE.match(n)) or n.casefold().startswith(("easynpc", "modops - cht fill", "modops - conflict patch", "modops - face forward", "modops - classic mcm globals")))
    return sha256_text([base, repair]) if (repair := lstring_repair_rows(ctx)) else base
def _easynpc_app_dir(local_appdata=None):
    if local_appdata is not None:
        base = Path(local_appdata)
        return base if base.name.casefold() == "easynpc" or (base / "Settings.json").is_file() else base / "EasyNPC"
    return (Path(e) / "EasyNPC") if (e := os.environ.get("LOCALAPPDATA")) else None
def _easynpc_mod_roots(mods_dir: Path, app_dir):
    (roots := ([mods_dir] if mods_dir.is_dir() else []), seen := ({str(p.resolve()).casefold() for p in roots}))
    if app_dir is not None and (app_dir / "Settings.json").is_file():
        (settings := (read_json_or(app_dir / "Settings.json", {})), custom := (settings.get("modRootDirectory") if isinstance(settings, dict) else None))
        if isinstance(custom, str) and custom.strip() and (cp := Path(custom.strip())).is_dir() and str(cp.resolve()).casefold() not in seen: roots.append(cp)
    return roots
def _easynpc_log_resolver(exe_dir: Path, cfg_log: str, started_wall: float, app_dir=None):
    direct = exe_dir / cfg_log
    def resolve():
        if direct.is_file(): return direct
        if app_dir is not None and app_dir.is_dir():
            cands = sorted((p for p in app_dir.glob("Log_*.txt") if p.is_file() and p.stat().st_mtime >= started_wall - 2), key=lambda p: p.stat().st_mtime)
            if cands: return cands[-1]
        return direct
    return resolve
def _collect_easynpc_output(roots, out_dir: Path, output_mod: str, started_wall: float):
    if out_dir.is_dir() and any(p.is_file() for p in out_dir.rglob("*")): return out_dir, None
    cands = []
    for root in roots:
        if not root.is_dir(): continue
        for f in root.iterdir():
            if not f.is_dir() or f.is_symlink() or f.name.casefold() == output_mod.casefold(): continue
            info, esp = f / "build_info.json", f / "NPC Appearances Merged.esp"
            if not (info.is_file() or esp.is_file()) or (not f.name.casefold().startswith("npc merge ") and not info.is_file()): continue
            marker = info if info.is_file() else esp
            if marker.stat().st_mtime < started_wall - 2 and f.stat().st_mtime < started_wall - 2: continue
            if (fresh := [p for p in f.rglob("*") if p.is_file() and p.stat().st_mtime >= started_wall - 2]): cands.append((max(p.stat().st_mtime for p in fresh), f))
    if not cands: return out_dir, None
    _, src = max(cands, key=lambda i: i[0])
    (shutil.rmtree(out_dir, ignore_errors=True), shutil.copytree(src, out_dir))
    return out_dir, src
def autogen_easynpc(ctx, spec, hooks: Hooks, *, snapshot, restore, execute=True):
    spec = spec or {}
    if not spec.get("enabled"): return {"status": "DISABLED"}
    mods, fingerprint, state_path = ctx.mo2 / "mods", easynpc_fingerprint(ctx), ctx.profile_dir / "modops-easynpc-auto.json"
    (state), (output_mod) = (read_state(state_path)), (resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"])))
    if (state.get("input_fingerprint") == fingerprint and state.get("status") == "CURRENT" and (mods / output_mod).is_dir() and (state.get("assessment") or {}).get("complete") is True and read_state(mods / output_mod / ".modops-autogen.json").get("input_fingerprint") == fingerprint):
        return {"status": "CURRENT", "fingerprint": fingerprint}
    if state.get("input_fingerprint") == fingerprint and (state.get("status") in REJECTED_STATES or (state.get("status") == "FAILED" and str(state.get("error", "")).startswith("OUTPUT_INCOMPLETE"))):
        return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason") or state.get("error"), "disabled": _disable_installed_output(ctx, mods, output_mod)}
    exe = next((e for root in (ctx.mo2 / "tools", mods) if root.is_dir() and (e := find_tool(root, spec.get("exe", EASYNPC_DEFAULTS["exe"])))), None)
    if exe is None: return {"status": "TOOL_MISSING", "note": "EasyNPC executable not found under MO2 tools or mods", "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    (toolpins.require("easynpc", exe), toolpins.check_dotnet("easynpc", exe))
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint, "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    (work := (ctx.mo2 / "modops" / "autogen" / "easynpc"), shutil.rmtree(work, ignore_errors=True), out := (work / "output"), out.mkdir(parents=True, exist_ok=True), cfg := ({**EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS}}))
    started_wall, app_dir = time.time(), _easynpc_app_dir(spec.get("local_appdata"))
    log_resolver = _easynpc_log_resolver(exe.parent, cfg["log"], started_wall, app_dir=app_dir)
    tool = {"label": "easynpc", "exe": str(exe), "args": list(cfg.get("args", [])), "process": cfg["process"], "title_regex": cfg["title_regex"], "ui_timeout_seconds": int(cfg.get("ui_timeout_seconds", 300)), "setup_steps": cfg["setup_steps"], "start_steps": cfg["start_steps"], "finish_steps": cfg["finish_steps"], "log_path": log_resolver, "success_regex": cfg["success_regex"], "failure_regex": cfg["failure_regex"], "timeout_seconds": int(cfg["timeout_seconds"]), "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800)),}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        (ev), (log_text) = (run_gui_tool(hooks, tool, evidence_path=work / "evidence.json")), (hooks.read_text(log_resolver()))
        if re.search(cfg["failure_regex"], log_text, re.M): raise AutogenError("GENERATION_FAILURE: easynpc: error or fault recorded in log")
        produced, staged_src = _collect_easynpc_output(_easynpc_mod_roots(mods, app_dir), out, output_mod, started_wall)
        if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")): raise AutogenError("OUTPUT_EMPTY: easynpc produced no fresh output")
        from modops_easynpc_check import assess_output, malformed_sources
        (assessment := (assess_output(produced, log_text, context=_face_context(ctx, output_mod))), write_state(work / "assessment.json", assessment), (lambda __modops_v_615: (result).__setitem__("assessment", __modops_v_615))(assessment))
        if not assessment["complete"]:
            if staged_src is not None and staged_src.is_dir(): shutil.rmtree(staged_src, ignore_errors=True)
            ((lambda __modops_v_618: (assessment).__setitem__("malformed_sources", __modops_v_618))({k: [list(v) for v in rows] for k, rows in malformed_sources(mods, assessment.get("failed_plugins", [])).items()}), write_state(work / "assessment.json", assessment))
            raise AutogenError("OUTPUT_INCOMPLETE: easynpc: " + "; ".join(assessment["problems"]))
        (inst := (install_output(ctx, snapshot, restore, produced, output_mod, schema="modops.easynpc-auto.v1", fingerprint=fingerprint, extra={"assessment": assessment})), unquarantine_outputs(ctx, [output_mod]), register_fresh_output(ctx, output_mod, "easynpc", state_path, fingerprint))
        if staged_src is not None and staged_src.is_dir():
            if mods.is_dir() and staged_src.parent.resolve() == mods.resolve():
                (snapshot(ctx, mods=[staged_src.name]), shutil.rmtree(staged_src, ignore_errors=True))
            elif getattr(ctx, "backup", None):
                (dest := (Path(ctx.backup) / f"easynpc-staged-{int(started_wall)}" / staged_src.name), dest.parent.mkdir(parents=True, exist_ok=True), shutil.move(str(staged_src), str(dest)))
        result.update(status="CURRENT", evidence=ev["status"], **inst)
    except AutogenError as exc:
        result.update(status="FAILED", error=str(exc))
        if getattr(exc, "ui_tree", None): result["ui_tree"] = exc.ui_tree
        result["disabled"] = _disable_installed_output(ctx, mods, output_mod)
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result
def _face_context(ctx, output_mod):
    if not (Path(ctx.profile_dir) / "modlist.txt").is_file(): return None
    from modops_conflicts import ordered_mods, read_plugin_list
    game = getattr(ctx, "game", None)
    return {"mods_dir": ctx.mo2 / "mods", "mods_lowest_first": ordered_mods(ctx.profile_dir), "game_data": (Path(game) / "Data") if game else None, "plugin_names": read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True) or None, "output_mod": output_mod, "implicit_plugins": implicit_plugins(ctx)}
def implicit_plugins(ctx):
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return list(BASE_PLUGINS)
def _disable_installed_output(ctx, mods, output_mod, *, require_complete=True):
    folder = mods / output_mod
    if not folder.is_dir() or getattr(ctx, "dry", False): return False
    (rec := ((_read_install_receipt(folder) or read_state(folder / ".modops-autogen.json")) if require_complete else read_state(folder / ".modops-autogen.json")), ok := (((rec.get("assessment") or {}).get("complete") is True) if require_complete else bool(rec.get("files"))))
    if ok and receipt_files_match(folder, rec): return False
    quarantine_outputs(ctx, [output_mod])
    return disable_output(ctx, output_mod)
def _disable_mismatched_output(ctx, mods, output_mod): return _disable_installed_output(ctx, mods, output_mod, require_complete=False)
def receipt_files_match(folder, receipt):
    files = receipt.get("files") if isinstance(receipt, dict) else None
    if not isinstance(files, dict) or not files: return False
    for rel, digest in files.items():
        p = Path(folder).joinpath(*str(rel).split("/"))
        try:
            if not p.is_file() or hashlib_sha256(p) != str(digest).casefold(): return False
        except OSError: return False
    return True
def _xml_names(folder: Path, tag, *, pattern="*.xml"):
    names = []
    if not folder.is_dir(): return names
    for f in sorted(folder.glob(pattern)):
        try: names.extend((f.name, n.attrib["name"]) for n in ET.parse(f).getroot().iter() if n.tag == tag and n.attrib.get("name"))
        except (ET.ParseError, OSError): continue
    return names
def _himbo_candidate_mods(ctx, body):
    mods_dir, output_mod, cands, seen = ctx.mo2 / "mods", str(body.get("output_mod", "")).casefold(), [], set()
    def add(name):
        k = str(name).casefold()
        if k and k != output_mod and not OUTPUT_RE.match(name) and k not in seen and (mods_dir / name).is_dir():
            (seen.add(k), cands.append(name))
    if (ctx.profile_dir / "modlist.txt").is_file():
        from modops_conflicts import ordered_mods
        (ordered := (ordered_mods(ctx.profile_dir)), okeys := ({m.casefold() for m in ordered}))
        for name in body.get("source_mods", ()):
            if str(name).casefold() not in okeys: add(name)
        for name in ordered:
            if (mods_dir / name / "CalienteTools" / "BodySlide").is_dir(): add(name)
    else:
        for name in body.get("source_mods", ()): add(name)
        if mods_dir.is_dir():
            for f in sorted(p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink()):
                if (f / "CalienteTools" / "BodySlide").is_dir(): add(f.name)
    return cands
def resolve_himbo(ctx, body, himbo):
    (presets, groups, sets, discovered), (base_keys) = ([], [], [], []), ({str(s).casefold() for s in body.get("source_mods", ())})
    for mod in _himbo_candidate_mods(ctx, body):
        root = ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        mp, mg, ms = _xml_names(root / "SliderPresets", "Preset"), _xml_names(root / "SliderGroups", "Group"), _xml_names(root / "SliderSets", "SliderSet", pattern="*.osp")
        presets += mp
        groups += mg
        sets += ms
        has_himbo = "himbo" in mod.casefold() or any("himbo" in f.casefold() or "himbo" in n.casefold() for f, n in mp + mg + ms)
        if mod.casefold() in base_keys or (has_himbo and any((root / part).is_dir() and any((root / part).iterdir()) for part in BODYSLIDE_TREE_PARTS)): discovered.append(mod)
    for name in body.get("source_mods", ()):
        if name.casefold() not in {s.casefold() for s in discovered}: discovered.insert(0, name)
    (pnames, h_presets, chosen, source), (troot) = ({n for _, n in presets}, [n for f, n in presets if "himbo" in f.casefold() or "himbo" in n.casefold()], None, None), (ctx.mo2 / "mods" / body["tool_mod"] / "CalienteTools" / "BodySlide")
    for cfg in (troot / "Config.xml", troot / "BodySlide.xml"):
        try:
            m = re.search(r"<(?:LastPreset|SelectedPreset)>([^<]+)</", cfg.read_text(encoding="utf-8", errors="replace"))
            if m and m.group(1).strip() in pnames and "himbo" in m.group(1).casefold():
                chosen, source = m.group(1).strip(), "config"
                break
        except OSError: continue
    if not chosen:
        for rec in sorted((ctx.mo2 / "mods" / body["output_mod"]).glob(".modops-bodyslide-*.json")):
            if isinstance((val := read_json_or(rec, None)), dict) and val.get("preset") in h_presets:
                chosen, source = val["preset"], "output-metadata"
                break
    if not chosen:
        for wanted in himbo.get("preset_preferences", ["HIMBO"]):
            if (hit := next((n for n in h_presets if n.casefold() == str(wanted).casefold()), None)):
                chosen, source = hit, "documented-default"
                break
    if not chosen and h_presets: chosen, source = h_presets[0], "first-himbo-preset"
    (h_groups := (sorted({n for _, n in groups if re.search(r"(?i)himbo", n)})), ksa_groups := (sorted({n for n in h_groups if re.search(r"(?i)\bksa\b", n)})))
    if himbo.get("ksa_only") and not ksa_groups: return {"status": "NOT_APPLICABLE", "reason": "HIMBO ships no KSA groups"}
    wanted_groups = ksa_groups if himbo.get("ksa_only") else h_groups
    if not chosen or not wanted_groups: return {"status": "UNRESOLVED", "reason": "no HIMBO preset or group in the source mods"}
    return {"status": "OK", "preset": chosen, "groups": wanted_groups, "source": source, "source_mods": discovered}
def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    if not isinstance(himbo, dict) or not himbo.get("enabled"): return {"status": "DISABLED"}
    picked = resolve_himbo(ctx, body, himbo)
    if picked["status"] != "OK": return {"status": "NOT_APPLICABLE" if picked["status"] == "NOT_APPLICABLE" else "UNVERIFIED", "reason": picked["reason"]}
    cfg = {**body, "source_mods": picked.get("source_mods", body["source_mods"]), "preset": picked["preset"], "groups": picked["groups"], "merge_missing": True, "receipt": himbo.get("receipt", ".modops-bodyslide-additions-himbo.json")}
    try: res = run_bodyslide(ctx, cfg, execute=True, publish=True, runner=runner)
    except ValueError as exc: return {"status": "UNVERIFIED", "reason": str(exc)}
    return {**res, "preset": picked["preset"], "groups": picked["groups"], "source": picked["source"]}
def grass_after_verify(ctx, scale, hooks: Hooks, *, grass_precache, fingerprint):
    if not scale.get("grass_precache", False): return {"status": "DISABLED"}
    (state_path := (ctx.profile_dir / "modops-grass-auto.json"), state := (read_state(state_path)))
    try: cur = grass_precache(ctx, execute=False)
    except Exception as exc:  # noqa: BLE001
        msg = f"{type(exc).__name__}: {exc}"
        return {"status": "SKIPPED", "reason": msg, "error": msg}
    if cur.get("status") in GRASS_READY: return {"status": "CURRENT", "cache": cur.get("status")}
    if cur.get("status") not in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"): return {"status": "SKIPPED", "reason": str(cur.get("status"))}
    budget = int(scale.get("grass_timeout_seconds", 10800))
    if state.get("fingerprint") == fingerprint and state.get("status") == "FAILED" and int(state.get("budget_seconds", 0)) >= budget: return {"status": "ALREADY_TRIED", "previous": "FAILED"}  # a larger budget retries a timeout
    res = {"fingerprint": fingerprint, "budget_seconds": budget}
    if state.get("fingerprint") == fingerprint and state.get("status") == "DONE": res["retry_of_done"] = str(cur.get("status"))
    try:
        (guard(hooks, "grass precache", idle_wait_seconds=int(scale.get("grass_idle_wait_seconds", 1800))), res.update(status="DONE", cache=grass_precache(ctx, execute=True, timeout_seconds=budget).get("status")))
    except Exception as exc:  # noqa: BLE001
        res.update(status="FAILED", error=f"{type(exc).__name__}: {exc}")
    write_state(state_path, res)
    return res
