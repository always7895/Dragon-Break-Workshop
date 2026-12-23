"""Unattended LOD (TexGen, xLODGen, DynDOLOD), EasyNPC, HIMBO BodySlide and grass steps."""
from __future__ import annotations
import json, os, re, shutil, subprocess, time, xml.etree.ElementTree as ET
from pathlib import Path
from modops_gui_run import COMPLETION_DIALOGS, AutogenError, Hooks, guard, install_output, read_state, run_gui_tool, sha256_text, write_state
from modops_lod import _matches, _os_or, _plugins as _plugin_files, _read_json
from modops_shared import _err, _unverified, atomic_replace_bytes, hash_file, read_json, read_json_or, run_hidden, sha256_bytes, write_json
import modops_toolpins as toolpins
from modops_tool_engine import PLUGIN_SUFFIXES, load_tool_registry, manifest, modops as _modops
REJECTED_STATES, CRLF, LOD_TOOL_ORDER = ("ROLLED_BACK", "REJECTED"), "\r\n", ("texgen", "xlodgen", "dyndolod")
OUTPUT_RE = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")
DYNDOLOD_STANDALONE_MODID, DYNDOLOD_RESOURCES_MODID = 68518, 52897
TOOL_EXE_CANDIDATES = {t: tuple(manifest(t)["exe_candidates"]) for t in ("texgen", "dyndolod")}
DEFAULT_WORLDSPACES, DYNDOLOD_PLUGINS_DONE = ["Tamriel", "DLC2SolstheimWorld", "DLC01SoulCairn", "DLC2ApocryphaWorld", "DLC01FalmerValley"], r"(?m)^.*DynDOLOD plugins generated successfully.*$"
LOD_SWITCHES = (r"-sse", r"-[omdtOMDT]:[^\"]+\\", r"-[pP]:[^\"]+\.txt")
DEFAULT_TOOLS = {t: manifest(t)["defaults"] for t in ("texgen", "xlodgen", "dyndolod")}
TEXGEN_SUCCESS, LOD_LOG_ERRORS = DEFAULT_TOOLS["texgen"]["success_regex"], manifest("dyndolod")["log_errors"]
NATIVE_OUTPUT_DIRS = {"texgen": "TexGen_Output", "dyndolod": "DynDOLOD_Output"}
STAGED_TOOL_DIR, _KEEP_STAGED, PENDING_LOD_FILE = "dyndolod-standalone", (".ini",), "modops-autogen-fresh.json"
LOD_STRING_ONLY_RE, LOD_TAIL_SKIP_RE = re.compile(r"(?i)^modops - cht (fill|lstring repair)"), re.compile(r"(?i)^modops - (face forward|classic mcm globals)")
_LOD_SHA_CACHE, CONFLICT_PATCH_MOD, LOD_OUTPUT_PLUGIN_NAMES = {}, "ModOps - Conflict Patch", ("dyndolod.esp", "dyndolod.esm", "occlusion.esp")
MODULE_SELECTION = {"op": "click", "id": "btnOK", "name": "OK", "window": "Module Selection", "optional": True, "timeout": 300}
EASYNPC_DEFAULTS = {**manifest("easynpc")["defaults"], **{k: manifest("easynpc")[k] for k in ("setup_steps", "start_steps", "finish_steps")}}
BODY_PARTS, BODYSLIDE_TREE_PARTS = ("SliderPresets", "SliderGroups", "SliderSets"), tuple(manifest("bodyslide")["tree_parts"])
GRASS_READY = ("PASS", "ALREADY_DONE", "PREGENERATED", "CACHE_CLAIMED", "VERIFIED")
def _ensure_dyndolod_wizard_ini(staged_dir: Path):
    ini = Path(staged_dir) / "Edit Scripts" / "DynDOLOD" / "DynDOLOD_SSE.ini"
    text, fixes = _os_or(lambda: ini.read_text(encoding="utf-8", errors="replace"), ""), ((r"(?i)Wizard\s*=\s*0\b", "Wizard=1\n"), (r"(?i)Expert\s*=\s*1\b", "Expert=0\n"))
    fixed = "".join(next((new for old, new in fixes if re.match(old, line.strip())), line) for line in text.splitlines(keepends=True))
    if fixed != text: ini.write_text(fixed, encoding="utf-8", newline="")
def stage_standalone_tool(ctx, exe):
    source, target = Path(exe).parent, Path(ctx.tools) / STAGED_TOOL_DIR
    for src in sorted(p for p in source.rglob("*") if p.is_file()):
        rel, old = src.relative_to(source), src.stat()
        if rel.parts[0].casefold() in ("logs", "docs"): continue
        if (dst := target / rel).exists() and (dst.suffix.casefold() in _KEEP_STAGED or ((new := dst.stat()).st_size == old.st_size and int(new.st_mtime) >= int(old.st_mtime))): continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    _ensure_dyndolod_wizard_ini(target)
    return target / Path(exe).name
def name_unresolved_formid(ctx, message):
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
def output_row_matches(name, base): return _matches(str(name), base)
def hidden_outputs(tools): return [t["output_mod"] if isinstance(t, dict) else DEFAULT_TOOLS[t]["output_mod"] for t in tools]
def _flip_rows(text, old, new, match):  # -> (new text, names of the flipped rows)
    flipped, out = [], []
    for line in text.splitlines(keepends=True):
        if line.startswith(old) and match(name := line[1:].rstrip(CRLF)):
            line = new + line[1:]
            flipped.append(name)
        out.append(line)
    return "".join(out), flipped
def _disable_rows(modlist, text, keys):
    text, names = _flip_rows(text, "+", "-", lambda n: n.strip().casefold() in keys)
    if names: atomic_replace_bytes(modlist, text.encode("utf-8"))
    return [n.strip() for n in names]
def _enable_lod_mod(profile_dir: Path, mod_name: str):
    path = Path(profile_dir) / "modlist.txt"
    if not mod_name or not path.is_file(): return False
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text, names = _flip_rows(raw[len(bom):].decode("utf-8"), "-", "+", lambda n: n.casefold() == mod_name.casefold())
    if names: atomic_replace_bytes(path, bom + text.encode("utf-8"))
    return bool(names)
class LodOutputsHidden:
    def __init__(self, profile_dir, bases, deactivate=()):
        self.profile_dir, self.bases = Path(profile_dir), list(bases)
        self.deactivate, self._plugin_files = {Path(str(n)).name.casefold() for n in deactivate}, [Path(n) for n in deactivate if Path(str(n)).is_file()]
        self._renamed, self.hidden, self._files = [], [], []
    def _unhide(self):
        err = None
        while self._renamed:
            p = self._renamed.pop()
            try: os.replace(p.with_name(p.name + ".mohidden"), p)
            except OSError as exc: err = err or exc
        if err is not None: raise err
    def __enter__(self):
        import modops_worldqa as wq
        owner, entered = self, []
        class _ModList(wq.ProfileFile):
            def render(self, text):
                text, names = _flip_rows(text, "+", "-", lambda n: any(output_row_matches(n, b) for b in owner.bases))
                owner.hidden += names
                return text.encode("utf-8")
        class _Plugins(wq.ProfileFile):
            def render(self, text): return _flip_rows(text, "*", "", lambda n: n.rstrip().casefold() in owner.deactivate)[0].encode("utf-8") if owner.deactivate else None
        self._files = [cls(self.profile_dir / name) for cls, name in ((_ModList, "modlist.txt"), (_Plugins, "plugins.txt"), (wq.ProfileFile, "loadorder.txt"))]
        try:
            for item in self._files:
                item.__enter__()
                entered.append(item)
            for p in self._plugin_files:
                os.replace(p, p.with_name(p.name + ".mohidden"))
                self._renamed.append(p)
        except BaseException:
            try: self._unhide()
            finally:
                for item in reversed(entered): item.__exit__(None, None, None)
            raise
        return self
    def __exit__(self, *exc):
        err = None
        for undo in (self._unhide, *(lambda item=item: item.__exit__(*exc) for item in reversed(self._files))):
            try: undo()
            except OSError as e: err = err or e
        if err is not None:
            from modops_worldqa import _sidecars
            left = [str(f.path) for f in self._files if any(s.exists() for s in _sidecars(f.path))]
            print(f"[autogen] WARNING: modlist restore failed ({err}); backup sidecar left for {', '.join(left or ['the profile'])}; the next go restores it")
            raise err
        return False
def _plugins(folder: Path): return sorted(_plugin_files(folder))
def lod_output_dependents(ctx):
    from modops_conflicts import _plugin_masters
    found = []
    def depends(name, path): return name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES and any(str(m).casefold() in LOD_OUTPUT_PLUGIN_NAMES for m in _plugin_masters({"path": path}))
    for mod in enabled_mods(ctx.profile_dir):
        folder = ctx.mo2 / "mods" / mod
        for stale in (folder.glob("*.mohidden") if folder.is_dir() else ()):
            orig = stale.with_name(stale.name[:-len(".mohidden")])
            if orig.suffix.casefold() in PLUGIN_SUFFIXES and not orig.exists() and depends(orig.name, stale): os.replace(stale, orig)
        found += [p for p in _plugins(folder) if depends(p.name, p)]
    return found
def enabled_mods(profile_dir: Path): return _os_or(lambda: [l[1:] for l in (profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if l.startswith("+")], [])
def plugin_fingerprint(ctx, *, skip=None): return sha256_text([[m, p.name, p.stat().st_size] for m in enabled_mods(ctx.profile_dir) if not (skip and skip(m)) for p in _plugins(ctx.mo2 / "mods" / m)])
def register_fresh_output(ctx, mod, kind, state_path, fingerprint):
    if (rows := getattr(ctx, "_autogen_fresh", None)) is None:
        rows = []
        try: ctx._autogen_fresh = rows
        except AttributeError: return
    rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() != str(mod).casefold()]
    rows.append({"mod": mod, "kind": kind, "state_path": str(state_path), "fingerprint": fingerprint})
def disable_output(ctx, mod):
    text = _os_or(lambda: (Path(ctx.profile_dir) / "modlist.txt").read_text(encoding="utf-8-sig"), "")
    return bool(_disable_rows(Path(ctx.profile_dir) / "modlist.txt", text, {str(mod).casefold()}))
def quarantine_digest(folder): return next((hashlib_sha256(r) for name in (".modops-install.json", ".modops-autogen.json") if (r := Path(folder) / name).is_file()), "")
def hashlib_sha256(path): return hash_file(path)
def update_quarantine_file(path, mutator):
    """Edit modops-quarantine.json in place; an unreadable or corrupt file raises, because an empty one would re-enable crashing mods."""
    try: data = read_json(path)
    except FileNotFoundError: data = {}
    if not isinstance(data, dict): raise ValueError(f"quarantine file is not a JSON object: {path}")
    before = dict(data)
    mutator(data)
    if data != before: write_json(path, data, durable=True)
    return data
def quarantine_outputs(ctx, mods):
    digests = {mod: quarantine_digest(Path(ctx.mo2) / "mods" / mod) for mod in mods}
    update_quarantine_file(Path(ctx.profile_dir) / "modops-quarantine.json", lambda data: data.update(digests))
def unquarantine_outputs(ctx, mods):
    keys = {str(m).casefold() for m in mods}
    def drop(data):
        for key in [k for k in data if str(k).casefold() in keys]: del data[key]
    update_quarantine_file(Path(ctx.profile_dir) / "modops-quarantine.json", drop)
_BSOD_PS = """$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
try { $e=@(Get-WinEvent -FilterHashtable @{LogName='Application';Id=1001;ProviderName='Windows Error Reporting';StartTime=(Get-Date).AddDays(-%d)}) }
catch { if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }; $e=@() }
$b=@($e | Where-Object { $_.Properties.Count -gt 2 -and $_.Properties[2].Value -eq 'BlueScreen' } | ForEach-Object { [string]$_.Properties[0].Value })
ConvertTo-Json -Compress -InputObject $b"""
_WFP_PS = r"""$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$d=@(Get-CimInstance Win32_SystemDriver -Filter "State='Running'" | ForEach-Object { try {
$p=$_.PathName -replace '^\\\?\?\\','' -replace '^\\?SystemRoot',$env:SystemRoot
if ((Get-Item -LiteralPath $p).VersionInfo.CompanyName -notmatch 'Microsoft' -and [IO.File]::ReadAllText($p,[Text.Encoding]::GetEncoding(28591)).IndexOf('fwpkclnt.sys',[StringComparison]::OrdinalIgnoreCase) -ge 0) { [string]$_.Name } } catch {} })
ConvertTo-Json -Compress -InputObject $d"""
def _ps_list(script, runner):
    done = (runner or run_hidden)(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout=60)
    if done.returncode: raise OSError(f"PowerShell exit {done.returncode}: {(done.stderr or '').strip()[:200]}")
    if not isinstance(rows := json.loads(done.stdout), list): raise ValueError("PowerShell returned no list")
    return [str(r).strip() for r in rows if str(r or "").strip()]  # Windows logs each crash twice, once with a blank bucket
def bsod_preflight_warning(days=7, *, runner=None):
    """Report a blue screen bucket that recurs; read-only, and a failed query is UNVERIFIED, never zero events."""
    try: buckets = _ps_list(_BSOD_PS % int(days), runner)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc: return _unverified(_err(exc), message="Windows blue screen history could not be read")
    top, count = max(((b, buckets.count(b)) for b in dict.fromkeys(buckets)), key=lambda r: r[1], default=(None, 0))
    if count < 2: return {"status": "OK", "bucket": top, "count": count, "wfp_drivers": [], "message": f"no recurring blue screen in {days} day(s)"}
    try: drivers, note = _ps_list(_WFP_PS, runner), "no running third-party WFP driver found"
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc: drivers, note = [], f"driver scan UNVERIFIED: {_err(exc)}"
    if drivers: note = f"possibly associated third-party WFP network drivers (correlation only, cause not proven): {', '.join(drivers)}"
    return {"status": "WARN", "bucket": top, "count": count, "wfp_drivers": drivers, "message": f"blue screen {top} occurred {count} times in {days} day(s); {note}"}
def write_pending_lod(ctx, rows): write_state(Path(ctx.profile_dir) / PENDING_LOD_FILE, {"schema": "modops.autogen-fresh.v1", "rows": [dict(r) for r in rows]})
def clear_pending_lod(ctx):
    _os_or(lambda: (Path(ctx.profile_dir) / PENDING_LOD_FILE).unlink(missing_ok=True), None)
    if (rows := getattr(ctx, "_autogen_fresh", None)) is not None: rows[:] = [r for r in rows if r.get("kind") != "lod"]
def recover_killed_lod(ctx):
    if (state := read_state(path := Path(ctx.profile_dir) / "modops-lod-auto.json")).get("status") != "RUNNING": return []
    disabled = disable_partial_lod_chain(ctx)
    write_state(path, {**state, "status": "INTERRUPTED"})
    return disabled
def load_pending_lod(ctx):
    rows = [r for r in (read_state(Path(ctx.profile_dir) / PENDING_LOD_FILE).get("rows") or []) if isinstance(r, dict) and r.get("mod")]
    if rows and not lod_chain_state(ctx)["complete"]:
        disable_partial_lod_chain(ctx)
        clear_pending_lod(ctx)
        return []
    for r in rows: register_fresh_output(ctx, r["mod"], r.get("kind", "lod"), r.get("state_path", ""), r.get("fingerprint"))
    return rows
def rollback_fresh_outputs(ctx, reason, *, keep=()):
    rows, done, kept = list(getattr(ctx, "_autogen_fresh", None) or []), [], {str(m).casefold() for m in (keep or ()) if str(m).strip()}
    bad = [r for r in rows if str(r["mod"]).casefold() not in kept]
    for row in bad: disable_output(ctx, row["mod"])  # first, so a failed quarantine write still leaves every bad output off
    if bad: quarantine_outputs(ctx, [r["mod"] for r in bad])
    for row in bad:
        mod, sp = row["mod"], Path(row["state_path"])
        st = read_state(sp)
        write_state(sp, {**st, "status": "ROLLED_BACK", "reason": reason, "input_fingerprint": row.get("fingerprint") or st.get("input_fingerprint")})
        done.append({"mod": mod, "kind": row.get("kind"), "status": "ROLLED_BACK", "reason": reason})
    if rows: ctx._autogen_fresh = [r for r in rows if str(r["mod"]).casefold() in kept]
    if any(r.get("kind") == "lod" for r in done): clear_pending_lod(ctx)
    return done
def _cached_sha(path, cache):
    st = os.stat(path)
    if (row := cache.get(str(path))) and row[0] == st.st_size and row[1] == st.st_mtime_ns: return row[2]
    cache[str(path)] = [st.st_size, st.st_mtime_ns, digest := sha256_bytes(Path(path).read_bytes())]
    return digest
def lod_skipped(name): return any(rx.match(name) for rx in (OUTPUT_RE, LOD_STRING_ONLY_RE, LOD_TAIL_SKIP_RE))
def _patch_rows(ctx, mod, plugins, cache):
    if isinstance(val := read_state(ctx.mo2 / "mods" / mod / ".modops-generate.json").get("lod_fingerprint"), str) and val: return [[mod, "patch-inputs", val]]
    return [[mod, p.name, _safe_cached_sha(p, cache)] for p in plugins]
def _safe_cached_sha(p, cache): return _os_or(lambda: _cached_sha(p, cache), "unreadable")
def _active_plugin_rows(ctx, output_plugins):
    try:
        from modops import implicit_game_plugins
        from modops_conflicts import read_plugin_list
        names = read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True)
        if getattr(ctx, "game", None): names = [n for n in implicit_game_plugins(ctx) if n.casefold() not in {x.casefold() for x in names}] + names
    except (OSError, ValueError, ImportError): return []
    return [n for n in names if n.casefold() not in {*output_plugins, *LOD_OUTPUT_PLUGIN_NAMES} and not LOD_STRING_ONLY_RE.match(n) and not LOD_TAIL_SKIP_RE.match(n)]
def lod_fingerprint(ctx, cache=None):
    cache, rows, out_plugs = _LOD_SHA_CACHE if cache is None else cache, [], set()
    for mod in enabled_mods(ctx.profile_dir):
        plugs = _plugins(ctx.mo2 / "mods" / mod)
        if lod_skipped(mod):
            if OUTPUT_RE.match(mod): out_plugs.update(p.name.casefold() for p in plugs)
        elif mod.casefold().startswith(CONFLICT_PATCH_MOD.casefold()): rows.extend(_patch_rows(ctx, mod, plugs, cache))
        else: rows.extend([mod, p.name, _safe_cached_sha(p, cache)] for p in plugs)
    rows.append(["plugins.txt", _active_plugin_rows(ctx, out_plugs)])
    return sha256_text(rows)
def resolve_output_mod(mods_dir: Path, base: str):
    names = _os_or(lambda: sorted(p.name for p in mods_dir.iterdir() if p.is_dir()), [])
    return next((n for n in names if output_row_matches(n, base)), base)
def _read_install_receipt(folder: Path): return _read_json(folder / ".modops-install.json")
def _catalogue_entries(ctx):
    entries = _read_json(cat).get("entries") if (cat := getattr(ctx, "catalogue", None)) else None
    return entries if isinstance(entries, list) else []
def _entry_name(entry): return str(entry.get("name", "")).casefold()
def _entry_version(entry): return _version_key(entry.get("version", ""), entry.get("name", ""))
def _entry_on(entry): return entry.get("enabled", True) is not False and not entry.get("profile_disabled")
def _resource_entries(entries): return sorted((e for e in entries if _entry_on(e) and _is_dyndolod_resources_entry(e)), key=_entry_version, reverse=True)
def _owns_resources(folder): return _read_install_receipt(folder).get("modid") == DYNDOLOD_RESOURCES_MODID
def _mod_dirs(mods_dir): return [p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink() and not OUTPUT_RE.match(p.name)]
def _is_dyndolod_standalone_entry(entry): return entry.get("modid") == DYNDOLOD_STANDALONE_MODID or all(w in _entry_name(entry) for w in ("dyndolod", "standalone"))
def _is_dyndolod_resources_entry(entry): return entry.get("modid") == DYNDOLOD_RESOURCES_MODID or "dyndolod resources" in _entry_name(entry)
def _version_key(version_str, name_str=""):
    text, name = str(version_str or "").strip(), str(name_str or "")
    if not text: text = m[1] if (m := re.search(r"(?i)((?:alpha|beta|rc|v)?\d+(?:[.\-_]\d+)*)$", name.strip())) else name
    rank = lambda s: (1, int(s), "") if s.isdigit() else (-1 if s in ("alpha", "beta", "pre", "rc") else 0, 0, s)
    key = tuple(map(rank, re.findall(r"[0-9]+|[a-z]+", text.casefold())))
    return key and (*key, (0, -1, ""))  # the end marker ranks 3.0-alpha < 3.0 < 3.0a
def _match_mod_folders(mods_dir: Path, entries, *, modid=None, name_pred=None):
    versions = {_entry_name(e): _entry_version(e) for e in entries if e.get("name") and ((modid is not None and e.get("modid") == modid) or (name_pred and name_pred(e)))}
    cands = []
    for folder in _os_or(lambda: _mod_dirs(mods_dir), []):
        folded, rec = folder.name.casefold(), _read_install_receipt(folder)
        if folded in versions: cands.append((versions[folded] or _version_key(rec.get("version", ""), folder.name), 1, folder))
        elif (modid is not None and rec.get("modid") == modid) or _entry_name(rec) in versions: cands.append((_version_key(rec.get("version", ""), rec.get("name") or folder.name), 0, folder))
    return [f for _, _, f in sorted(cands, key=lambda i: (i[0], i[1], i[2].name.casefold()), reverse=True)]
def find_tool(mods_dir: Path, exe_name, *, max_depth=3, preferred_mods=(), strict=False):
    cands, ordered = [c.casefold() for c in ([exe_name] if isinstance(exe_name, str) else exe_name) if c], [Path(p) for p in preferred_mods if Path(p).is_dir()]
    if not strict:
        try: all_mods = sorted(p for p in mods_dir.iterdir() if p.is_dir() and not OUTPUT_RE.match(p.name))
        except OSError: return None
        ordered += [p for p in all_mods if p.name.casefold() not in {q.name.casefold() for q in ordered}]
    for mod in ordered:
        found, stack = {}, [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            for ch in _os_or(lambda: sorted(folder.iterdir()), []):
                if ch.is_file() and ch.name.casefold() in cands: found.setdefault(ch.name.casefold(), ch)
                elif ch.is_dir() and depth < max_depth: stack.append((ch, depth + 1))
        if hit := next((found[w] for w in cands if w in found), None): return hit
    return None
def _active_entry_names(entries): return {_entry_name(e) for e in entries if _entry_on(e)}
def _dyndolod_resources_folders(mods_dir: Path, entries=()):
    if not mods_dir.is_dir(): return []
    named = lambda f: "dyndolod resources" in f.name.casefold() and f.name.casefold() not in _active_entry_names(entries)
    return [f for f in sorted(_mod_dirs(mods_dir)) if (_owns_resources(f) if (f / ".modops-install.json").is_file() else named(f))]
def _canonical_resources_folder(ctx, entries, folders):
    if not folders: return None
    by_name = {f.name.casefold(): f for f in folders}
    if picked := next((by_name[n] for e in _resource_entries(entries) if (n := _entry_name(e)) in by_name), None): return picked
    owned = [f for f in folders if _owns_resources(f)]
    return max(owned or folders, key=lambda f: _version_key(_read_install_receipt(f).get("version", "") if owned else "", f.name))
def _extra_resources(ctx, entries):
    folders = _dyndolod_resources_folders(ctx.mo2 / "mods", entries)
    keep, active = _canonical_resources_folder(ctx, entries, folders), _active_entry_names(entries)
    return [f for f in folders if f != keep and f.name.casefold() not in active]
def stale_dyndolod_resources(ctx, entries): return [f for f in _extra_resources(ctx, entries) if _owns_resources(f)]
def disable_extra_dyndolod_resources(ctx, entries):
    if getattr(ctx, "dry", False): return []
    extra, modlist = {f.name.casefold() for f in _extra_resources(ctx, entries) if not (f / ".modops-install.json").is_file()}, ctx.profile_dir / "modlist.txt"
    return _disable_rows(modlist, modlist.read_text(encoding="utf-8-sig"), extra) if extra and modlist.is_file() else []
def choose_preset(automation, free_ram_gb): return preset if (preset := automation.get("preset")) in ("Medium", "High") else "High" if (free_ram_gb or 0) >= float(automation.get("high_min_free_ram_gb", 24)) else "Medium"
def xlodgen_supports_terrain(exe_path):
    data = _os_or(lambda: Path(exe_path).read_bytes(), None)
    return data is not None and ((b"TfrmLODGen" not in data and b"cbObjectsLOD" not in data) or b"cbTerrain" in data or b"Terrain LOD" in data)
def prepare_xlodgen(ctx, ensure_xedit):
    target = Path(ctx.tools) / "xlodgen" / "xLODGen.exe"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not toolpins.matches("xlodgen", target): shutil.copy2(Path(ensure_xedit(ctx)), target)
    return toolpins.require("xlodgen", target)
def ui_steps(tool, preset, worldspaces):
    click = lambda name, **kw: {"op": "click", "name": name, **kw}
    setup, start, finish = [dict(MODULE_SELECTION)], click("Generate"), click("Save and Exit")
    if tool == "dyndolod":
        start = click(preset, id="Button" + preset, window="DynDOLOD Wizard", timeout=600)
        finish["fallbacks"] = ["Save & Exit", "Exit DynDOLOD"]
    if tool in ("dyndolod", "xlodgen"):
        win = "DynDOLOD Wizard" if tool == "dyndolod" else "LODGen Options"
        setup += [{"op": "check", "name": w, "state": True, "window": win, "optional": w != worldspaces[0], "timeout": 1800 if w == worldspaces[0] else 10} for w in worldspaces]
    else: start, finish = click("Start", id="Start", fallbacks=["&Start"], window="TexGen Options", timeout=1800), click("Exit")
    return {"setup_steps": setup, "start_steps": [start], "finish_steps": [finish]}
def _has_files(folder): return _os_or(lambda: Path(folder).is_dir() and any(p.is_file() for p in Path(folder).rglob("*")), False)
def produced_output_dir(tool):
    out, native = Path(tool["output_dir"]), tool.get("native_output_dir")
    return Path(native) if not _has_files(out) and native and _has_files(native) else out
def build_lod_tools(ctx, automation, paths, work: Path, preset):
    worldspaces, tools = list(automation.get("worldspaces") or DEFAULT_WORLDSPACES), []
    required = {"texgen": [TEXGEN_SUCCESS], "dyndolod": [DYNDOLOD_PLUGINS_DONE, *(rf"(?mi)^.*\bLODGen\S* generated object LOD for {re.escape(w)} successfully.*$" for w in worldspaces)]}
    for key in LOD_TOOL_ORDER:
        exe, out, flow = Path(paths[key]), work / key, ui_steps(key, preset, worldspaces)
        default, ov = DEFAULT_TOOLS[key], (automation.get("tools") or {}).get(key, {})
        cfg = {"error_pane": "", "exit_wait_seconds": 60, **default, "ui_timeout_seconds": 600, **ov}
        for name in flow:
            if isinstance(ov.get("ui_" + name), list): flow[name] = ov["ui_" + name]
        proc = ov.get("process") or (f"{exe.stem}|{default['process']}" if exe.stem.casefold() != default["process"].casefold() else default["process"])
        t = {"key": key, "label": key, "exe": str(exe), "args": ["-sse", f"-o:{out}\\", f'-t:{work / "tmp"}\\'], "process": proc, "log_path": str(exe.parent / cfg["log"]),
             **{k: cfg[k] for k in ("title_regex", "error_pane", "success_regex", "failure_regex", "output_mod")},
             **{k: int(cfg[k]) for k in ("timeout_seconds", "exit_wait_seconds", "ui_timeout_seconds")},
             "idle_wait_seconds": int(automation.get("idle_wait_seconds", 1800)), "output_dir": out, "allowed_switches": LOD_SWITCHES,
             "final_log": {"required": required.get(key, []), "errors": LOD_LOG_ERRORS}, **flow}
        if key in NATIVE_OUTPUT_DIRS:
            nd = exe.parent / NATIVE_OUTPUT_DIRS[key]
            t["native_output_dir"], t["completion_ready"] = nd, (lambda d=nd, o=out: _has_files(d) or _has_files(o))
        if key in COMPLETION_DIALOGS: t["completion_dialog"] = COMPLETION_DIALOGS[key]
        tools.append(t)
    return tools
def _reusable_tool_output(mods: Path, tool, fingerprint: str):
    folder = mods / (mod_name := resolve_output_mod(mods, tool["output_mod"]))
    rec = read_state(folder / ".modops-autogen.json")
    if (rec.get("schema"), rec.get("input_fingerprint"), rec.get("tool")) != ("modops.lod-auto.v1", fingerprint, tool["key"]): return None
    return mod_name if _os_or(lambda: any(p.is_file() and p.name != ".modops-autogen.json" for p in folder.rglob("*")), False) else None
NO_TERRAIN = "XLODGEN_TERRAIN_UNSUPPORTED"
def _prebuilt(tools): return s if (s := ((tools or {}).get("xlodgen") or {}).get("status")) in ("PRESERVED_PREBUILT", NO_TERRAIN) else ""
def _failure(exc): return {"status": "FAILED", "error": str(exc), **({"ui_tree": exc.ui_tree} if getattr(exc, "ui_tree", None) else {})}
def autogen_lod(ctx, spec, hooks: Hooks, *, snapshot, restore, ensure_xedit, free_ram_gb=None, execute=True):
    if not (automation := (spec or {}).get("automation") or {}).get("enabled"): return {"status": "DISABLED"}
    fingerprint, mods, state = lod_fingerprint(ctx), ctx.mo2 / "mods", read_state(state_path := ctx.profile_dir / "modops-lod-auto.json")
    same, xlod_pres = state.get("input_fingerprint") == fingerprint, _prebuilt(state.get("tools"))
    present = all((mods / resolve_output_mod(mods, DEFAULT_TOOLS[k]["output_mod"])).is_dir() for k in LOD_TOOL_ORDER if not (k == "xlodgen" and xlod_pres))
    if xlod_pres == "PRESERVED_PREBUILT": present = present and bool(xlod_mod := state["tools"]["xlodgen"].get("mod")) and (mods / xlod_mod).is_dir()
    if same and present and state.get("status") == "CURRENT" and lod_chain_state(ctx, prebuilt_xlodgen=xlod_pres)["complete"]:
        return {"status": "CURRENT", "fingerprint": fingerprint, **({"reason": state.get("reason")} if xlod_pres == NO_TERRAIN else {})}
    if same and state.get("status") in REJECTED_STATES: return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason")}
    all_entries = _catalogue_entries(ctx)
    pref_standalone = _match_mod_folders(mods, [e for e in all_entries if _entry_on(e)], modid=DYNDOLOD_STANDALONE_MODID, name_pred=_is_dyndolod_standalone_entry)
    forced_mod, tool_ov, paths, missing = automation.get("standalone_mod"), automation.get("tools") or {}, {}, []
    if forced_mod and (mods / forced_mod).is_dir(): pref_standalone = [mods / forced_mod] + [p for p in pref_standalone if p.name.casefold() != str(forced_mod).casefold()]
    for key in ("texgen", "dyndolod"):
        ov_exe = (tool_ov.get(key) or {}).get("exe")
        if (found := find_tool(mods, (ov_exe,) if ov_exe else TOOL_EXE_CANDIDATES[key], preferred_mods=pref_standalone, strict=bool(all_entries or forced_mod))): paths[key] = toolpins.require(key, found)
        else: missing.append(ov_exe or DEFAULT_TOOLS[key]["exe"])
    if res_entries := _resource_entries(all_entries):
        res_folders = _match_mod_folders(mods, res_entries, modid=DYNDOLOD_RESOURCES_MODID, name_pred=_is_dyndolod_resources_entry)
        on = {m.casefold() for m in enabled_mods(ctx.profile_dir)} if (ctx.profile_dir / "modlist.txt").is_file() else None
        if not any(on is None or f.name.casefold() in on for f in res_folders): missing.append(res_entries[0].get("name", "DynDOLOD Resources"))
    if missing: return {"status": "WAITING_FOR_NEXUS_CLICK", "missing": missing, "note": "DynDOLOD Standalone and Resources are Nexus-only; the click page lists them"}
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    paths["xlodgen"] = prepare_xlodgen(ctx, ensure_xedit)
    for key in ("texgen", "dyndolod"): paths[key] = toolpins.require(key, stage_standalone_tool(ctx, paths[key]), origin="staged copy")
    work, preset = ctx.mo2 / "modops" / "autogen" / "lod", choose_preset(automation, free_ram_gb)
    shutil.rmtree(work, ignore_errors=True)
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    write_state(state_path, {**state, "status": "RUNNING", "input_fingerprint": fingerprint})
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": (results := {})}
    installed_snaps, dependents = [], lod_output_dependents(ctx)
    try:
        built, skipped = build_lod_tools(ctx, automation, paths, work, preset), {}
        for key, tool in zip(LOD_TOOL_ORDER, built):
            if key == "xlodgen" and not xlodgen_supports_terrain(tool["exe"]):
                found = (mods / (existing := resolve_output_mod(mods, tool["output_mod"]))).is_dir()
                skipped[key] = {"status": "PRESERVED_PREBUILT" if found else NO_TERRAIN, "reason": "XEDIT_NO_TERRAIN_LOD", "mod": existing if found else None}
            elif (reused := _reusable_tool_output(mods, tool, fingerprint)) is not None: skipped[key] = {"evidence": "REUSED_CURRENT", "mod": reused, "reused": True}
        for key, tool in zip(LOD_TOOL_ORDER, built):
            if key in skipped:
                results[key], mod_name = skipped[key], skipped[key]["mod"]
                if _enable_lod_mod(ctx.profile_dir, mod_name) and "reused" in skipped[key]: results[key]["was_disabled"] = True
                if "reused" in skipped[key]: register_fresh_output(ctx, mod_name, "lod", state_path, fingerprint)
                continue
            tool["output_dir"].mkdir(parents=True, exist_ok=True)
            if tool.get("native_output_dir"): shutil.rmtree(tool["native_output_dir"], ignore_errors=True)
            try:  # stale .refcache files raise Unresolved FormID; a locked cache must not fail LOD
                if key == "dyndolod" and (cache := Path(tool["exe"]).parent / "Edit Scripts" / "DynDOLOD" / "Cache").is_dir():
                    print(f"[lod] clearing DynDOLOD cache ({sum(1 for _ in cache.iterdir())} files), it is rebuilt each run")
                    shutil.rmtree(cache, ignore_errors=True)
            except OSError as exc: print(f"[lod] WARNING: DynDOLOD cache not cleared: {exc}")
            with LodOutputsHidden(ctx.profile_dir, hidden_outputs([t for t in built if t["key"] not in {**skipped, **results}]), dependents) as hidden:
                tool["hidden_outputs"] = list(hidden.hidden)
                try: ev = run_gui_tool(hooks, tool, evidence_path=work / f"{key}-evidence.json")
                except AutogenError as exc:  # keeps exc.ui_tree
                    exc.args = (name_unresolved_formid(ctx, str(exc)), *exc.args[1:])
                    raise
            ev["hidden_outputs"] = tool["hidden_outputs"]
            inst = install_output(ctx, snapshot, restore, produced_output_dir(tool), resolve_output_mod(mods, tool["output_mod"]), schema="modops.lod-auto.v1", fingerprint=fingerprint, extra={"tool": key, "preset": preset})
            _enable_lod_mod(ctx.profile_dir, inst["mod"])
            installed_snaps.append((inst["mod"], inst.get("snapshot")))
            results[key] = {"evidence": ev["status"], **inst}
            register_fresh_output(ctx, inst["mod"], "lod", state_path, fingerprint)
        if not (chain := lod_chain_state(ctx, prebuilt_xlodgen=_prebuilt(results)))["complete"]:
            raise AutogenError("LOD_CHAIN_INCOMPLETE: " + ("missing " + ", ".join(chain["missing"]) if chain["missing"] else "outputs do not share one input fingerprint"))
        result["status"] = "CURRENT"
        if _prebuilt(results) == NO_TERRAIN: result["reason"] = NO_TERRAIN + ": TexGen and DynDOLOD kept, terrain LOD stays vanilla"
    except (AutogenError, OSError) as exc:
        result.update(_failure(exc), **rollback_lod_chain(ctx, restore, installed_snaps))
    except BaseException:
        rollback_lod_chain(ctx, restore, installed_snaps)
        write_state(state_path, state)
        raise
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result
def rollback_lod_chain(ctx, restore, installed_snapshots):
    done, error = [], None
    for mod, snap in reversed(installed_snapshots):
        try:
            if snap: restore(Path(snap))
            done.append(mod)
        except Exception as exc:  # noqa: BLE001
            error = error or _err(exc)
            print(f"[autogen] WARNING: LOD rollback of {mod} failed: {exc}")
    if (rows := getattr(ctx, "_autogen_fresh", None)) is not None: rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() not in {m.casefold() for m in done}]
    return {"rolled_back": done[::-1], **({"rollback_error": error} if error else {})}
def lod_chain_state(ctx, prebuilt_xlodgen=None):
    mods, present, missing, prints = Path(ctx.mo2) / "mods", [], [], set()
    if prebuilt_xlodgen is None: prebuilt_xlodgen = _prebuilt(read_state(Path(ctx.profile_dir) / "modops-lod-auto.json").get("tools"))
    for key in LOD_TOOL_ORDER:
        name = resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
        if not (found := (mods / name).is_dir()) and key == "xlodgen" and prebuilt_xlodgen == NO_TERRAIN: continue
        (present if found else missing).append(name)
        if not found or (key == "xlodgen" and prebuilt_xlodgen): continue
        rec = read_state(mods / name / ".modops-autogen.json")
        if rec.get("schema") == "modops.lod-auto.v1": prints.add(rec.get("input_fingerprint"))
    return {"present": present, "missing": missing, "mixed": (mixed := len(prints) > 1), "complete": not missing and not mixed}
def disable_partial_lod_chain(ctx):
    state = lod_chain_state(ctx)
    if not (present := state["present"]) or state["complete"]: return []
    for mod in present: disable_output(ctx, mod)
    plugin_names = {p.name.casefold() for mod in present for p in _plugins(Path(ctx.mo2) / "mods" / mod)}
    quarantine_outputs(ctx, present)
    for fname in ("plugins.txt", "loadorder.txt"):
        target = Path(ctx.profile_dir) / fname
        try: lines = target.read_text(encoding="utf-8-sig").splitlines()
        except OSError: continue
        kept = [l for l in lines if l.lstrip("*").strip().casefold() not in plugin_names]
        if kept != lines: atomic_replace_bytes(target, ("\n".join(kept) + "\n").encode("utf-8"))
    return present
def lstring_repair_rows(ctx):
    from modops_lstring import OVERLAY_MOD
    if OVERLAY_MOD.casefold() not in {m.casefold() for m in enabled_mods(ctx.profile_dir)}: return []
    return [[p.name, _os_or(lambda: sha256_bytes(p.read_bytes()), "unreadable")] for p in _plugins(ctx.mo2 / "mods" / OVERLAY_MOD)]
def easynpc_fingerprint(ctx):
    base = plugin_fingerprint(ctx, skip=lambda n: bool(OUTPUT_RE.match(n)) or n.casefold().startswith(("easynpc", "modops - cht fill", "modops - conflict patch", "modops - face forward", "modops - classic mcm globals")))
    return sha256_text([base, repair]) if (repair := lstring_repair_rows(ctx)) else base
def _easynpc_app_dir(local_appdata=None):
    if local_appdata is None: return (Path(e) / "EasyNPC") if (e := os.environ.get("LOCALAPPDATA")) else None
    base = Path(local_appdata)
    return base if base.name.casefold() == "easynpc" or (base / "Settings.json").is_file() else base / "EasyNPC"
def _easynpc_mod_roots(mods_dir: Path, app_dir):
    roots, custom = ([mods_dir] if mods_dir.is_dir() else []), (_read_json(app_dir / "Settings.json").get("modRootDirectory") if app_dir is not None else None)
    if isinstance(custom, str) and custom.strip() and (cp := Path(custom.strip())).is_dir() and str(cp.resolve()).casefold() not in {str(p.resolve()).casefold() for p in roots}: roots.append(cp)
    return roots
def _easynpc_log_resolver(exe_dir: Path, cfg_log: str, started_wall: float, app_dir=None):
    direct = exe_dir / cfg_log
    def resolve():
        if direct.is_file() or app_dir is None or not app_dir.is_dir(): return direct
        cands = sorted((p for p in app_dir.glob("Log_*.txt") if p.is_file() and p.stat().st_mtime >= started_wall - 2), key=lambda p: p.stat().st_mtime)
        return cands[-1] if cands else direct
    return resolve
def _collect_easynpc_output(roots, out_dir: Path, output_mod: str, started_wall: float):
    if out_dir.is_dir() and any(p.is_file() for p in out_dir.rglob("*")): return out_dir, None
    cands, since = [], started_wall - 2
    for f in (f for root in roots if root.is_dir() for f in root.iterdir()):
        if not f.is_dir() or f.is_symlink() or f.name.casefold() == output_mod.casefold(): continue
        info, esp = f / "build_info.json", f / "NPC Appearances Merged.esp"
        marker = info if info.is_file() else esp
        if not marker.is_file() or (marker is esp and not f.name.casefold().startswith("npc merge ")): continue
        if marker.stat().st_mtime < since and f.stat().st_mtime < since: continue
        fresh = [m for p in f.rglob("*") if p.is_file() and (m := p.stat().st_mtime) >= since]
        if fresh: cands.append((max(fresh), f))
    if not cands: return out_dir, None
    src = max(cands, key=lambda i: i[0])[1]
    shutil.rmtree(out_dir, ignore_errors=True)
    shutil.copytree(src, out_dir)
    return out_dir, src
def autogen_easynpc(ctx, spec, hooks: Hooks, *, snapshot, restore, execute=True):
    if not (spec := spec or {}).get("enabled"): return {"status": "DISABLED"}
    mods, fingerprint, state_path = ctx.mo2 / "mods", easynpc_fingerprint(ctx), ctx.profile_dir / "modops-easynpc-auto.json"
    state, output_mod = read_state(state_path), resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"]))
    same, status = state.get("input_fingerprint") == fingerprint, state.get("status")
    if (same and status == "CURRENT" and (mods / output_mod).is_dir() and (state.get("assessment") or {}).get("complete") is True
            and read_state(mods / output_mod / ".modops-autogen.json").get("input_fingerprint") == fingerprint): return {"status": "CURRENT", "fingerprint": fingerprint}
    if same and (status in REJECTED_STATES or (status == "FAILED" and str(state.get("error", "")).startswith("OUTPUT_INCOMPLETE"))):
        return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason") or state.get("error"), "disabled": _disable_installed_output(ctx, mods, output_mod)}
    exe = next((e for root in (ctx.mo2 / "tools", mods) if root.is_dir() and (e := find_tool(root, spec.get("exe", EASYNPC_DEFAULTS["exe"])))), None)
    note = "EasyNPC executable not found under MO2 tools or mods"
    if exe is None and execute and getattr(ctx, "seven_zip", None):  # the pinned archive is a .7z
        try: exe = _modops().ensure_registry_tool(ctx, "easynpc", load_tool_registry()["easynpc"])
        except (_modops().ModopsError, OSError, ValueError) as exc: note += f"; automatic download failed: {exc}"
    if exe is None: return {"status": "TOOL_MISSING", "note": note, "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    toolpins.require("easynpc", exe)
    toolpins.check_dotnet("easynpc", exe)
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint, "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    work, cfg = ctx.mo2 / "modops" / "autogen" / "easynpc", {**EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS}}
    shutil.rmtree(work, ignore_errors=True)
    (out := work / "output").mkdir(parents=True, exist_ok=True)
    started_wall, app_dir = time.time(), _easynpc_app_dir(spec.get("local_appdata"))
    log_resolver = _easynpc_log_resolver(exe.parent, cfg["log"], started_wall, app_dir=app_dir)
    tool = {"label": "easynpc", "exe": str(exe), "args": list(cfg["args"]), "log_path": log_resolver, "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800)),
            **{k: cfg[k] for k in ("process", "title_regex", "setup_steps", "start_steps", "finish_steps", "success_regex", "failure_regex")},
            **{k: int(cfg[k]) for k in ("ui_timeout_seconds", "timeout_seconds")}}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        ev, log_text = run_gui_tool(hooks, tool, evidence_path=work / "evidence.json"), hooks.read_text(log_resolver())
        if re.search(cfg["failure_regex"], log_text, re.M): raise AutogenError("GENERATION_FAILURE: easynpc: error or fault recorded in log")
        produced, staged_src = _collect_easynpc_output(_easynpc_mod_roots(mods, app_dir), out, output_mod, started_wall)
        if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")): raise AutogenError("OUTPUT_EMPTY: easynpc produced no fresh output")
        from modops_easynpc_check import assess_output, malformed_sources
        staged = staged_src is not None and staged_src.is_dir()
        result["assessment"] = assessment = assess_output(produced, log_text, context=_face_context(ctx, output_mod))
        write_state(work / "assessment.json", assessment)
        if not assessment["complete"]:
            if staged: shutil.rmtree(staged_src, ignore_errors=True)
            assessment["malformed_sources"] = {k: [list(v) for v in rows] for k, rows in malformed_sources(mods, assessment.get("failed_plugins", [])).items()}
            write_state(work / "assessment.json", assessment)
            raise AutogenError("OUTPUT_INCOMPLETE: easynpc: " + "; ".join(assessment["problems"]))
        inst = install_output(ctx, snapshot, restore, produced, output_mod, schema="modops.easynpc-auto.v1", fingerprint=fingerprint, extra={"assessment": assessment})
        unquarantine_outputs(ctx, [output_mod])
        register_fresh_output(ctx, output_mod, "easynpc", state_path, fingerprint)
        if staged and mods.is_dir() and staged_src.parent.resolve() == mods.resolve():
            snapshot(ctx, mods=[staged_src.name])
            shutil.rmtree(staged_src, ignore_errors=True)
        elif staged and getattr(ctx, "backup", None):
            dest = Path(ctx.backup) / f"easynpc-staged-{int(started_wall)}" / staged_src.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staged_src), str(dest))
        result.update(status="CURRENT", evidence=ev["status"], **inst)
    except AutogenError as exc:
        result.update(_failure(exc), disabled=_disable_installed_output(ctx, mods, output_mod))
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
    if not (folder := mods / output_mod).is_dir() or getattr(ctx, "dry", False): return False
    rec = (_read_install_receipt(folder) if require_complete else None) or read_state(folder / ".modops-autogen.json")
    if (not require_complete or (rec.get("assessment") or {}).get("complete") is True) and receipt_files_match(folder, rec): return False
    disabled = disable_output(ctx, output_mod)
    quarantine_outputs(ctx, [output_mod])
    return disabled
def _disable_mismatched_output(ctx, mods, output_mod): return _disable_installed_output(ctx, mods, output_mod, require_complete=False)
def receipt_files_match(folder, receipt):
    files = receipt.get("files") if isinstance(receipt, dict) else None
    if not isinstance(files, dict) or not files: return False
    return _os_or(lambda: all((p := Path(folder).joinpath(*str(rel).split("/"))).is_file() and hashlib_sha256(p) == str(digest).casefold() for rel, digest in files.items()), False)
def _xml_names(folder: Path, tag, *, pattern="*.xml"):
    names = []
    for f in sorted(folder.glob(pattern)) if folder.is_dir() else ():
        try: names.extend((f.name, n.attrib["name"]) for n in ET.parse(f).getroot().iter() if n.tag == tag and n.attrib.get("name"))
        except (ET.ParseError, OSError): continue
    return names
def _bodyslide_dir(ctx, mod): return ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
def _himbo_candidate_mods(ctx, body):
    mods_dir, sources, cands = ctx.mo2 / "mods", list(body.get("source_mods", ())), {}
    if (ctx.profile_dir / "modlist.txt").is_file():
        from modops_conflicts import ordered_mods
        ordered = ordered_mods(ctx.profile_dir)
        sources = [n for n in sources if str(n).casefold() not in {m.casefold() for m in ordered}]
    else: ordered = [p.name for p in sorted(p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink())] if mods_dir.is_dir() else []
    skip = ("", str(body.get("output_mod", "")).casefold())
    for name in sources + [n for n in ordered if _bodyslide_dir(ctx, n).is_dir()]:
        if (key := str(name).casefold()) not in skip and not OUTPUT_RE.match(name) and (mods_dir / name).is_dir(): cands.setdefault(key, name)
    return list(cands.values())
def resolve_himbo(ctx, body, himbo):
    presets, groups, discovered, base_keys = [], [], [], {str(s).casefold() for s in body.get("source_mods", ())}
    is_himbo = lambda *names: any("himbo" in n.casefold() for n in names)
    for mod in _himbo_candidate_mods(ctx, body):
        root = _bodyslide_dir(ctx, mod)
        mp, mg, ms = _xml_names(root / "SliderPresets", "Preset"), _xml_names(root / "SliderGroups", "Group"), _xml_names(root / "SliderSets", "SliderSet", pattern="*.osp")
        presets, groups = presets + mp, groups + mg
        has_himbo = is_himbo(mod, *(s for pair in mp + mg + ms for s in pair))
        if mod.casefold() in base_keys or (has_himbo and any((root / part).is_dir() and any((root / part).iterdir()) for part in BODYSLIDE_TREE_PARTS)): discovered.append(mod)
    for name in body.get("source_mods", ()):
        if name.casefold() not in {s.casefold() for s in discovered}: discovered.insert(0, name)
    pnames, h_presets = {n for _, n in presets}, [n for f, n in presets if is_himbo(f, n)]
    def choices():  # (preset, source), best first
        for cfg in ("Config.xml", "BodySlide.xml"):
            m = re.search(r"<(?:LastPreset|SelectedPreset)>([^<]+)</", _os_or(lambda: (_bodyslide_dir(ctx, body["tool_mod"]) / cfg).read_text(encoding="utf-8", errors="replace"), ""))
            if m and m[1].strip() in pnames and is_himbo(m[1]): yield m[1].strip(), "config"
        for rec in sorted((ctx.mo2 / "mods" / body["output_mod"]).glob(".modops-bodyslide-*.json")):
            if isinstance(val := read_json_or(rec, None), dict) and val.get("preset") in h_presets: yield val["preset"], "output-metadata"
        for wanted in himbo.get("preset_preferences", ["HIMBO"]):
            yield from ((n, "documented-default") for n in h_presets if n.casefold() == str(wanted).casefold())
        yield from ((n, "first-himbo-preset") for n in h_presets)
    chosen, source = next(choices(), (None, None))
    wanted_groups = sorted({n for _, n in groups if is_himbo(n)})
    if himbo.get("ksa_only") and not (wanted_groups := [n for n in wanted_groups if re.search(r"(?i)\bksa\b", n)]): return {"status": "NOT_APPLICABLE", "reason": "HIMBO ships no KSA groups"}
    if not chosen or not wanted_groups: return {"status": "UNRESOLVED", "reason": "no HIMBO preset or group in the source mods"}
    return {"status": "OK", "preset": chosen, "groups": wanted_groups, "source": source, "source_mods": discovered}
def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    if not isinstance(himbo, dict) or not himbo.get("enabled"): return {"status": "DISABLED"}
    picked = resolve_himbo(ctx, body, himbo)
    if picked["status"] != "OK": return {"status": "NOT_APPLICABLE" if picked["status"] == "NOT_APPLICABLE" else "UNVERIFIED", "reason": picked["reason"]}
    chosen = {k: picked[k] for k in ("preset", "groups")}
    cfg = {**body, **chosen, "source_mods": picked["source_mods"], "merge_missing": True, "receipt": himbo.get("receipt", ".modops-bodyslide-additions-himbo.json")}
    try: res = run_bodyslide(ctx, cfg, execute=True, publish=True, runner=runner)
    except ValueError as exc: return _unverified(str(exc))
    return {**res, **chosen, "source": picked["source"]}
def grass_after_verify(ctx, scale, hooks: Hooks, *, grass_precache, fingerprint):
    if not scale.get("grass_precache", False): return {"status": "DISABLED"}
    state = read_state(state_path := ctx.profile_dir / "modops-grass-auto.json")
    try: cur = grass_precache(ctx, execute=False).get("status")
    except Exception as exc:  # noqa: BLE001
        msg = _err(exc)
        return {"status": "SKIPPED", "reason": msg, "error": msg}
    if cur in GRASS_READY: return {"status": "CURRENT", "cache": cur}
    if cur not in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"): return {"status": "SKIPPED", "reason": str(cur)}
    budget, previous = int(scale.get("grass_timeout_seconds", 10800)), state.get("status") if state.get("fingerprint") == fingerprint else None
    if previous == "FAILED" and int(state.get("budget_seconds", 0)) >= budget: return {"status": "ALREADY_TRIED", "previous": "FAILED"}
    res = {"fingerprint": fingerprint, "budget_seconds": budget, **({"retry_of_done": cur} if previous == "DONE" else {})}
    try:
        guard(hooks, "grass precache", idle_wait_seconds=int(scale.get("grass_idle_wait_seconds", 1800)))
        res.update(status="DONE", cache=grass_precache(ctx, execute=True, timeout_seconds=budget).get("status"))
    except Exception as exc:  # noqa: BLE001
        res.update(status="FAILED", error=_err(exc))
    write_state(state_path, res)
    return res
