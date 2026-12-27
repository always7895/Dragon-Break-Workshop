"""Unattended LOD (TexGen, xLODGen, DynDOLOD), EasyNPC, HIMBO BodySlide and grass steps."""
from __future__ import annotations
import ctypes, json, os, re, shutil, subprocess, time, xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from modops_gui_run import COMPLETION_DIALOGS, AutogenError, Hooks, check_terrain, guard, install_output, read_state, run_gui_tool, sha256_text, write_state
from modops_lod import _matches, _os_or, _plugins as _plugin_files, _read_json
from modops_shared import (
    _err, _unverified, active_plugins_list, atomic_replace_bytes, hash_file, read_json,
    read_json_or, run_hidden, write_json, write_profile_text,
)
import modops_hardware, modops_rules, modops_toolpins as toolpins
from modops_stability import prepare_xedit, set_grass_lod_mode, write_ini_values
from modops_tool_engine import PLUGIN_SUFFIXES, load_tool_registry, manifest, modops as _modops
REJECTED_STATES, CRLF, LOD_TOOL_ORDER = ("ROLLED_BACK", "REJECTED"), "\r\n", ("texgen", "xlodgen", "dyndolod")
OUTPUT_RE = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")
DYNDOLOD_STANDALONE_MODID, DYNDOLOD_RESOURCES_MODID = 68518, 52897
TOOL_EXE_CANDIDATES = {t: tuple(manifest(t)["exe_candidates"]) for t in ("texgen", "dyndolod")}
DEFAULT_WORLDSPACES, DYNDOLOD_PLUGINS_DONE = ["Tamriel", "DLC2SolstheimWorld", "DLC01SoulCairn", "DLC2ApocryphaWorld", "DLC01FalmerValley"], r"(?m)^.*DynDOLOD plugins generated successfully.*$"
LOD_SWITCHES = (r"-sse", r"-auto(?:load|exit)", r"-[omdtOMDT]:[^\"]+\\", r"-[pP]:[^\"]+\.txt")
DEFAULT_TOOLS = {t: manifest(t)["defaults"] for t in ("texgen", "xlodgen", "dyndolod")}
TEXGEN_SUCCESS, LOD_LOG_ERRORS = DEFAULT_TOOLS["texgen"]["success_regex"], manifest("dyndolod")["log_errors"]
NATIVE_OUTPUT_DIRS = {"texgen": "TexGen_Output", "dyndolod": "DynDOLOD_Output"}
STAGED_TOOL_DIR, _KEEP_STAGED, PENDING_LOD_FILE = "dyndolod-standalone", (".ini",), "modops-autogen-fresh.json"
LOD_OUTPUT_PLUGIN_NAMES = ("dyndolod.esp", "dyndolod.esm", "occlusion.esp")
MODULE_SELECTION = {"op": "click", "id": "btnOK", "name": "OK", "window": "Module Selection", "optional": True, "timeout": 300, "unless": "(TexGen|DynDOLOD) (Options|Wizard|Advanced)"}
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
    if names: write_profile_text(modlist, text)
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
def quarantine_digest(folder):
    folder = Path(folder)
    if hit := next((hashlib_sha256(r) for name in (".modops-install.json", ".modops-autogen.json") if (r := folder / name).is_file()), ""): return hit
    dlls = sorted((p.relative_to(folder).as_posix().casefold(), hashlib_sha256(p)) for p in folder.rglob("*.dll") if p.is_file()) if folder.is_dir() else []
    return sha256_text(json.dumps(dlls)) if dlls else ""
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
_BSOD_QUERY = ("*[System[Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and (EventID=1001 or EventID=1019)"
    " and TimeCreated[timediff(@SystemTime) <= %d]]]")
_NETWORK_SYS = ("netio.sys", "tcpip.sys", "fwpkclnt.sys", "ndis.sys")
def _wer_events(days):
    """XML of the newest crash records, read in-process: starting a helper program takes seconds on a busy PC."""
    api, handle = ctypes.WinDLL("wevtapi", use_last_error=True), ctypes.c_void_p
    api.EvtQuery.restype = handle
    if not (query := handle(api.EvtQuery(None, "System", _BSOD_QUERY % (days * 86400000), 0x201))): raise ctypes.WinError(ctypes.get_last_error())
    rows, event, size, text = [], handle(), ctypes.c_ulong(), ctypes.create_unicode_buffer(8192)
    try:
        while len(rows) < 40 and api.EvtNext(query, 1, ctypes.byref(event), 1500, 0, ctypes.byref(size)):
            done = api.EvtRender(None, event, 1, ctypes.sizeof(text), text, ctypes.byref(size), ctypes.byref(ctypes.c_ulong()))
            error = ctypes.get_last_error()
            api.EvtClose(event)
            if not done: raise ctypes.WinError(error)
            rows.append(text.value)
        if len(rows) < 40 and (error := ctypes.get_last_error()) != 259: raise ctypes.WinError(error)  # 259: no more items
    finally: api.EvtClose(query)
    return rows
def _bsod_events(rows):
    """[(local time, suspected driver or stop code)], newest first; 1001 is the crash, 1019 the driver Windows blames for it."""
    crashes, blamed = [], {}
    for event in map(ET.fromstring, rows):
        at = datetime.fromisoformat(event.find(".//{*}TimeCreated").get("SystemTime")).astimezone().replace(microsecond=0)
        value = (event.findtext(".//{*}EventData/{*}Data") or "").strip()
        if event.findtext(".//{*}EventID") == "1019": blamed[at] = value
        else: crashes.append((at, value.split(" ")[0]))
    near = lambda at: next((d for t, d in blamed.items() if d and abs((t - at).total_seconds()) <= 5), None)
    return [(at, near(at) or code) for at, code in crashes]
def _wfp_drivers():
    """Third-party network filter drivers that load at start-up."""
    import winreg
    found, root = [], r"SYSTEM\CurrentControlSet\Services"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as services:
        for i in range(winreg.QueryInfoKey(services)[0]):
            try:
                with winreg.OpenKey(services, name := winreg.EnumKey(services, i)) as key:
                    if winreg.QueryValueEx(key, "Type")[0] != 1 or winreg.QueryValueEx(key, "Start")[0] > 2: continue
                    image = winreg.QueryValueEx(key, "ImagePath")[0]
                path = Path(os.environ["SystemRoot"]) / re.sub(r"(?i)^(\\\?\?\\|\\systemroot\\)", "", image)
                if path.stat().st_size > 4 << 20: continue  # shortcut: filter drivers are small, raise it when one is missed
                data = path.read_bytes()
            except OSError: continue
            if (b"fwpkclnt.sys" in data or b"FWPKCLNT.SYS" in data) and "Microsoft".encode("utf-16-le") not in data: found.append(name)
    return found
def bsod_preflight_warning(days=7, *, read=_wer_events, scan=_wfp_drivers):
    """Report blue screens that recur on one driver; read-only, and a failed query is UNVERIFIED, never zero events."""
    try: events = _bsod_events(read(int(days)))
    except (OSError, ValueError, TypeError, AttributeError, ET.ParseError) as exc:
        return _unverified(_err(exc), message="讀不到 Windows 的藍屏紀錄，這次無法判斷是否反覆藍屏；不影響安裝。")
    names = [driver for _, driver in events]
    top = max(dict.fromkeys(names), key=names.count, default=None)
    result = {"status": "OK", "bucket": top, "count": (count := names.count(top)), "wfp_drivers": [], "message": f"最近 {days} 天沒有反覆藍屏。"}
    if count < 2: return result
    try: drivers = scan() if top.casefold() in _NETWORK_SYS else []
    except OSError: drivers = []
    if any(d.casefold().startswith("adgnetworkwfp") for d in drivers):
        cause = "最可能是 AdGuard 的網路驅動 adgnetworkwfpdrv 造成，請在 AdGuard 把網路驅動改成 SockFilter 或解除安裝 AdGuard，再重新開機（只關閉保護沒有用）"
    elif drivers: cause = f"可能與網路過濾驅動 {'、'.join(drivers)} 有關，請更新或解除安裝它所屬的軟體，再重新開機"
    elif top.casefold() in _NETWORK_SYS: cause = "請更新網路卡驅動和 VPN、防毒、防火牆這類網路軟體，再重新開機"
    else: cause = "請更新這個驅動程式所屬的軟體或硬體驅動，再重新開機"
    when = next(at for at, driver in events if driver == top)
    return {**result, "status": "WARN", "wfp_drivers": drivers, "message": f"最近 {days} 天電腦藍屏 {count} 次（最近一次 {when:%m-%d %H:%M}），Windows 記錄的相關驅動或代碼是 {top}；{cause}。"}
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
def lod_fingerprint(ctx, trees=None):
    trees = trees or modops_rules.scan(ctx)
    return sha256_text([modops_rules.digest(modops_rules.inputs(ctx, k, trees)) for k in LOD_TOOL_ORDER])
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
def ensure_xlodgen(ctx):
    """The author's pinned xLODGen; its GitHub release is byte-identical to the MEGA file of the STEP thread."""
    if not getattr(ctx, "seven_zip", None): _modops().ensure_7zip(ctx)
    exe = _modops().ensure_registry_tool(ctx, "xlodgen")
    (Path(ctx.tools) / "xlodgen" / "xLODGen.exe").unlink(missing_ok=True)  # the renamed xEdit of older versions
    return exe
def write_terrain_options(path=None):
    """xLODGen has no switches for terrain LOD: it reads its own section of the settings file it shares with xEdit."""
    path = prepare_xedit(path)
    write_ini_values(path, "SSE LOD Options", {k: v for block in manifest("xlodgen")["options"] for k, v in block["values"].items()})
def grass_lod_plan(ctx, facts=None):
    """The grass LOD tier of this PC, or {}: it needs a complete, enabled grass cache."""
    cache = read_state(ctx.mo2 / "mods" / "Grass Cache" / ".modops-grass.json") if "Grass Cache" in enabled_mods(ctx.profile_dir) else {}
    if cache.get("status") != "COMPLETE": return {}
    facts = facts or modops_hardware.pc_facts()
    vram, ram = modops_hardware.vram_gib((facts["gpu"] or {}).get("vram_bytes", 0)), round(facts["ram_gib"])
    tier = next((t for t in manifest("dyndolod")["grass_lod"]["tiers"] if vram >= t["min_vram_gib"] and ram >= t["min_ram_gib"]), None)
    return {"mode": tier["mode"], "density": tier["density"], "cells": sha256_text((cache.get("completeness") or {}).get("files"))} if tier else {}
def write_grass_options(tool_dir, on):
    for row in manifest("dyndolod")["grass_lod"]["files"]: write_ini_values(Path(tool_dir) / "Edit Scripts" / "DynDOLOD" / row["path"], row["section"], row["on" if on else "off"])
def ui_steps(tool, preset, worldspaces):
    if tool == "xlodgen": return {"setup_steps": [], "start_steps": [], "finish_steps": []}  # settings file, pick_worldspaces and -autoexit
    click = lambda name, **kw: {"op": "click", "name": name, **kw}
    setup, start, finish = [dict(MODULE_SELECTION)], click("Generate"), click("Save and Exit")
    if tool == "dyndolod":
        start = click(preset, id="Button" + preset, window="DynDOLOD Wizard", timeout=600)
        finish["fallbacks"] = ["Save & Exit", "Exit DynDOLOD"]
        win = "DynDOLOD Wizard"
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
        if key == "xlodgen": t.update(worlds=worldspaces, args=[*t["args"], "-autoload", "-autoexit"])
        if key in COMPLETION_DIALOGS: t["completion_dialog"] = COMPLETION_DIALOGS[key]
        tools.append(t)
    return tools
def _tool_due(ctx, key, trees, start="DUE", grass=None):
    """(fingerprint, reason or "") of one LOD tool; DynDOLOD also reads the textures of TexGen and the terrain meshes of xLODGen."""
    mods = ctx.mo2 / "mods"
    receipt = lambda k: read_state(mods / resolve_output_mod(mods, DEFAULT_TOOLS[k]["output_mod"]) / ".modops-autogen.json")
    rec, made = receipt(key), {"options": manifest(key)["options"]} if key == "xlodgen" else {}
    if key == "dyndolod":
        made = {"textures": receipt("texgen").get("files")}
        if ground := {n: h for n, h in (receipt("xlodgen").get("files") or {}).items() if n.casefold().endswith(".btr")}: made["terrain"] = ground
    if grass and key != "xlodgen": made["grass"] = [manifest("dyndolod")["grass_lod"]["files"], grass if key == "dyndolod" else {}]
    return modops_rules.decide(ctx, key, rec.get("tool_inputs"), modops_rules.damaged(mods / resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"]), rec.get("files")), trees=trees, start=start, **made)
def _terrain_kept(tools): return ((tools or {}).get("xlodgen") or {}).get("status") == "KEPT"
def _failure(exc): return {"status": "FAILED", "error": str(exc), **({"ui_tree": exc.ui_tree} if getattr(exc, "ui_tree", None) else {})}
def autogen_lod(ctx, spec, hooks: Hooks, *, snapshot, restore, free_ram_gb=None, execute=True):
    if not (automation := (spec or {}).get("automation") or {}).get("enabled"): return {"status": "DISABLED"}
    grass = grass_lod_plan(ctx)
    fingerprint, mods, state = lod_fingerprint(ctx, trees := modops_rules.scan(ctx)), ctx.mo2 / "mods", read_state(state_path := ctx.profile_dir / "modops-lod-auto.json")
    same, kept, due = state.get("input_fingerprint") == fingerprint, (state.get("tools") or {}).get("xlodgen") or {}, {k: _tool_due(ctx, k, trees, grass=grass) for k in LOD_TOOL_ORDER}
    failed = kept.get("reason") if _terrain_kept(state.get("tools")) and kept.get("tried") == due["xlodgen"][0] else ""  # it ran on these very inputs and failed
    if same and state.get("status") == "CURRENT" and not any(why for k, (_, why) in due.items() if k != "xlodgen" or not failed) and lod_chain_state(ctx)["complete"]:
        return {"status": "CURRENT", "fingerprint": fingerprint, **({"reason": failed} if failed else {})}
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
    try: paths["xlodgen"] = ensure_xlodgen(ctx)
    except (OSError, ValueError, _modops().ModopsError) as exc: paths["xlodgen"], failed = Path(DEFAULT_TOOLS["xlodgen"]["exe"]), failed or f"拿不到 xLODGen（{_err(exc)}）"
    work_base = Path(ctx.tools) if getattr(ctx, "tools", None) else ctx.mo2.parent / "ModOps-Tools"
    outside = work_base if not work_base.resolve().is_relative_to(ctx.mo2.resolve()) else ctx.mo2.parent / "ModOps-LodWork"
    for key in ("texgen", "dyndolod"):
        staged_ctx = ctx if outside == work_base else type("Ctx", (), {"tools": outside})()
        paths[key] = toolpins.require(key, stage_standalone_tool(staged_ctx, paths[key]), origin="staged copy")
    work, preset = outside / "lod-work", choose_preset(automation, free_ram_gb)
    shutil.rmtree(work, ignore_errors=True)
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    write_state(state_path, {**state, "status": "RUNNING", "input_fingerprint": fingerprint})
    write_grass_options(Path(paths["texgen"]).parent, bool(grass))
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": (results := {})}
    installed_snaps, dependents, restamp, later = [], lod_output_dependents(ctx), {}, ["ModOps - CHT Fill", "ModOps - Face Forward"]  # made after LOD: over a renewed mod they put records of another kind, which stops TexGen
    dependents += [p.name for name in later if (mods / name).is_dir() for p in _plugins(mods / name) if p not in dependents]
    try:
        built, skipped = build_lod_tools(ctx, automation, paths, work, preset), {}
        def keep_terrain(why, tried=None):
            old = resolve_output_mod(mods, DEFAULT_TOOLS["xlodgen"]["output_mod"])
            result["reason"] = why + ("" if "地形 LOD 維持原狀" in why else "；遠處地形 LOD 維持原狀，其他 LOD 照常")
            return {"status": "KEPT", "reason": result["reason"], "mod": old if (mods / old).is_dir() else None, "tried": tried}
        if failed and due["xlodgen"][1]: skipped["xlodgen"] = keep_terrain(failed, kept.get("tried"))
        for key, tool in zip(LOD_TOOL_ORDER, built):
            own, why = _tool_due(ctx, key, trees, "RAN", grass) if key not in skipped else (None, "kept")
            if not why:
                skipped[key] = {"evidence": "REUSED_CURRENT", "mod": resolve_output_mod(mods, tool["output_mod"]), "reused": True}
                restamp[key] = mods / skipped[key]["mod"] / ".modops-autogen.json"
            if key in skipped:
                results[key], mod_name = skipped[key], skipped[key]["mod"]
                if _enable_lod_mod(ctx.profile_dir, mod_name) and "reused" in skipped[key]: results[key]["was_disabled"] = True
                if "reused" in skipped[key]:
                    act = {p.casefold() for p in active_plugins_list(ctx.profile_dir)}
                    prev_ok = (state.get("status") == "CURRENT" and state.get("input_fingerprint") == fingerprint
                               and str(((state.get("tools") or {}).get(key) or {}).get("mod") or "").casefold() == str(mod_name or "").casefold())
                    if results[key].get("was_disabled") or not prev_ok or any(p.name.casefold() not in act for p in _plugins(mods / mod_name)):
                        register_fresh_output(ctx, mod_name, "lod", state_path, fingerprint)
                continue
            tool["output_dir"].mkdir(parents=True, exist_ok=True)
            if tool.get("native_output_dir"): shutil.rmtree(tool["native_output_dir"], ignore_errors=True)
            try:  # stale .refcache files raise Unresolved FormID; a locked cache must not fail LOD
                if key == "dyndolod" and (cache := Path(tool["exe"]).parent / "Edit Scripts" / "DynDOLOD" / "Cache").is_dir():
                    print(f"[lod] clearing DynDOLOD cache ({sum(1 for _ in cache.iterdir())} files), it is rebuilt each run")
                    shutil.rmtree(cache, ignore_errors=True)
            except OSError as exc: print(f"[lod] WARNING: DynDOLOD cache not cleared: {exc}")
            if key == "xlodgen": write_terrain_options()
            if key == "dyndolod" and grass:  # it remembers the worlds of its last run, and a tick set twice is none: it opens with an empty list again
                (Path(tool["exe"]).parent / "Edit Scripts/DynDOLOD/Presets/DynDOLOD_SSE_Default.ini").unlink(missing_ok=True)
                tool.update(setup_steps=[dict(MODULE_SELECTION)], start_steps=[], grass={"preset": preset, **grass})
            with LodOutputsHidden(ctx.profile_dir, [*hidden_outputs([t for t in built if t["key"] not in {**skipped, **results}]), *later], dependents) as hidden:
                tool["hidden_outputs"] = list(hidden.hidden)
                try:
                    try: ev = run_gui_tool(hooks, tool, evidence_path=work / f"{key}-evidence.json")
                    except AutogenError as exc:  # grass LOD must not cost the object LOD: once more, as before
                        if not tool.get("grass"): raise
                        result["reason"] = "；".join(filter(None, (result.get("reason"), f"草地遠景沒有做成（{exc}），已改做沒有草地遠景的 LOD")))
                        print("[lod] " + result["reason"])
                        write_grass_options(Path(tool["exe"]).parent, False)
                        shutil.rmtree(tool["output_dir"], ignore_errors=True)
                        tool.update(ui_steps(key, preset, automation.get("worldspaces") or DEFAULT_WORLDSPACES), grass=None)
                        ev, grass = run_gui_tool(hooks, tool, evidence_path=work / f"{key}-evidence.json"), {}
                    if key == "xlodgen": ev["tiles"] = check_terrain(tool["output_dir"], tool["worlds"], Path(tool["exe"]).parent / "Edit Scripts" / "Texconvx64.exe")
                except AutogenError as exc:  # keeps exc.ui_tree
                    exc.args = (name_unresolved_formid(ctx, str(exc)), *exc.args[1:])
                    if key != "xlodgen": raise
                    ev, results[key] = None, keep_terrain(f"xLODGen 沒有完成（{exc}）", None if str(exc).startswith(("GPU_BUSY", "NO_LAUNCHER", "UI_")) else own)
            if ev is None: continue
            ev["hidden_outputs"] = tool["hidden_outputs"]
            inst = install_output(ctx, snapshot, restore, produced_output_dir(tool), resolve_output_mod(mods, tool["output_mod"]), schema="modops.lod-auto.v1", fingerprint=fingerprint, extra={"tool": key, "preset": preset, "tool_inputs": own}, move=True)
            _enable_lod_mod(ctx.profile_dir, inst["mod"])
            if key == "xlodgen": _drop_plugins(ctx, {inst["mod"].casefold() + ".esp"})  # an older output loaded its archives with this plugin
            installed_snaps.append((inst["mod"], inst.get("snapshot")))
            results[key] = {"evidence": ev["status"], **inst}
            register_fresh_output(ctx, inst["mod"], "lod", state_path, fingerprint)
        for path in restamp.values(): write_state(path, {**read_state(path), "input_fingerprint": fingerprint})  # a reused output joins this chain
        if not (chain := lod_chain_state(ctx, _terrain_kept(results)))["complete"]:
            raise AutogenError("LOD_CHAIN_INCOMPLETE: " + ("missing " + ", ".join(chain["missing"]) if chain["missing"] else "outputs do not share one input fingerprint"))
        result["status"] = "CURRENT"
        if "reused" not in results["dyndolod"]: set_grass_lod_mode(ctx, grass.get("mode", 0))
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
def lod_chain_state(ctx, terrain_kept=None):
    mods, present, missing, prints = Path(ctx.mo2) / "mods", [], [], set()
    if terrain_kept is None: terrain_kept = _terrain_kept(read_state(Path(ctx.profile_dir) / "modops-lod-auto.json").get("tools"))
    for key in LOD_TOOL_ORDER:
        name = resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
        if not (found := (mods / name).is_dir()) and key == "xlodgen" and terrain_kept: continue
        (present if found else missing).append(name)
        if not found or (key == "xlodgen" and terrain_kept): continue
        rec = read_state(mods / name / ".modops-autogen.json")
        if rec.get("schema") == "modops.lod-auto.v1": prints.add(rec.get("input_fingerprint"))
    return {"present": present, "missing": missing, "mixed": (mixed := len(prints) > 1), "complete": not missing and not mixed}
def disable_partial_lod_chain(ctx):
    state = lod_chain_state(ctx)
    if not (present := state["present"]) or state["complete"]: return []
    for mod in present: disable_output(ctx, mod)
    _drop_plugins(ctx, {p.name.casefold() for mod in present for p in _plugins(Path(ctx.mo2) / "mods" / mod)})
    quarantine_outputs(ctx, present)
    return present
def _drop_plugins(ctx, plugin_names):
    for fname in ("plugins.txt", "loadorder.txt"):
        target = Path(ctx.profile_dir) / fname
        try: lines = target.read_text(encoding="utf-8-sig").splitlines()
        except OSError: continue
        kept = [l for l in lines if l.lstrip("*").strip().casefold() not in plugin_names]
        if kept != lines: atomic_replace_bytes(target, ("\n".join(kept) + "\n").encode("utf-8"))
def forgive_failures(ctx):
    """A new version of this program tries again what the old one gave up on for the same inputs: the fault may have been its own."""
    folder, now = Path(ctx.profile_dir), modops_rules.program()
    if read_state(folder / "modops-program.json").get("program") == now: return
    for name, inputs in (("easynpc", "input_fingerprint"), ("lod", "input_fingerprint"), ("grass", "fingerprint")):
        state = read_state(path := folder / f"modops-{name}-auto.json")
        terrain = (state.get("tools") or {}).get("xlodgen") if name == "lod" else None
        if state.get("status") in (*REJECTED_STATES, "FAILED"): state.pop(inputs, None)
        elif not (terrain or {}).get("tried"): continue
        if terrain: terrain["tried"] = None
        write_state(path, state)
    write_state(folder / "modops-program.json", {"program": now})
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
def _face_history(app_dir): return _os_or(lambda: (app_dir / "Profile.log").read_text(encoding="utf-8-sig").splitlines(), []) if app_dir else []
def own_faces(app_dir, state):
    """The faces a person picked in EasyNPC. The rest of its history are its own guesses from the day it first saw an NPC; kept, they shut out every face mod installed later."""
    kept = state.get("choices") or {"own": [], "lines": None if state else 0}
    picked = [] if kept["lines"] is None else [l for l in _face_history(app_dir)[kept["lines"]:] if re.search(r'"oldValue":"([^"]*)","newValue":"(?!\1")', l)]
    return [*kept["own"], *picked]
def autogen_easynpc(ctx, spec, hooks: Hooks, *, snapshot, restore, execute=True):
    if not (spec := spec or {}).get("enabled"): return {"status": "DISABLED"}
    mods, state = ctx.mo2 / "mods", read_state(state_path := ctx.profile_dir / "modops-easynpc-auto.json")
    status, output_mod = state.get("status"), resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"]))
    receipt = read_state(mods / output_mod / ".modops-autogen.json")
    good = status == "CURRENT" and (state.get("assessment") or {}).get("complete") is True and state.get("input_fingerprint") == receipt.get("input_fingerprint")
    own = own_faces(app_dir := _easynpc_app_dir(spec.get("local_appdata")), state)
    fingerprint, why = modops_rules.decide(ctx, "easynpc", receipt.get("input_fingerprint") if good else None, modops_rules.damaged(mods / output_mod, receipt.get("files")), start="RAN" if execute else "DUE", choices=own)
    if not why: return {"status": "CURRENT", "fingerprint": fingerprint}
    if fingerprint and state.get("input_fingerprint") == fingerprint and (status in REJECTED_STATES or (status == "FAILED" and modops_rules.BLAMES_INPUTS.search(str(state.get("error"))))):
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
    write_state(state_path, {**state, "choices": {"own": own, "lines": None}})  # None: a run that never ended leaves no choices of a person behind
    if _face_history(app_dir):
        if not state.get("choices"): shutil.copy2(app_dir / "Profile.log", app_dir / "Profile.before-dragonbreak.log")
        atomic_replace_bytes(app_dir / "Profile.log", "".join(l + "\n" for l in own).encode("utf-8"))
    started_wall = time.time()
    log_resolver = _easynpc_log_resolver(exe.parent, cfg["log"], started_wall, app_dir=app_dir)
    tool = {"label": "easynpc", "exe": str(exe), "args": list(cfg["args"]), "log_path": log_resolver, "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800)),
            **{k: cfg[k] for k in ("process", "title_regex", "setup_steps", "start_steps", "finish_steps", "success_regex", "failure_regex")},
            **{k: int(cfg[k]) for k in ("ui_timeout_seconds", "timeout_seconds")}}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        with _modops().lod_outputs_disabled(ctx):
            ev, log_text, context = run_gui_tool(hooks, tool, evidence_path=work / "evidence.json"), hooks.read_text(log_resolver()), _face_context(ctx, output_mod)
        if re.search(cfg["failure_regex"], log_text, re.M): raise AutogenError("GENERATION_FAILURE: easynpc: error or fault recorded in log")
        produced, staged_src = _collect_easynpc_output(_easynpc_mod_roots(mods, app_dir), out, output_mod, started_wall)
        if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")): raise AutogenError("OUTPUT_EMPTY: easynpc produced no fresh output")
        from modops_easynpc_check import assess_and_trim, malformed_sources
        staged = staged_src is not None and staged_src.is_dir()
        result["assessment"] = assessment = assess_and_trim(produced, log_text, context)
        write_state(work / "assessment.json", assessment)
        if not assessment["complete"]:
            if staged: shutil.rmtree(staged_src, ignore_errors=True)
            assessment["malformed_sources"] = {k: [list(v) for v in rows] for k, rows in malformed_sources(mods, assessment.get("failed_plugins", [])).items()}
            write_state(work / "assessment.json", assessment)
            raise AutogenError("OUTPUT_INCOMPLETE: easynpc: " + "; ".join(assessment["problems"]))
        inst = install_output(ctx, snapshot, restore, produced, output_mod, schema="modops.easynpc-auto.v1", fingerprint=fingerprint, extra={"assessment": assessment}, move=True)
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
    write_state(state_path, {**result, "input_fingerprint": fingerprint, "choices": {"own": own, "lines": len(_face_history(app_dir))}})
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
def receipt_files_match(folder, receipt): return isinstance(receipt, dict) and not modops_rules.damaged(folder, receipt.get("files"))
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
    named = {str(n).casefold() for n in himbo.get("groups", ())}
    if himbo.get("ksa_only") and not (wanted_groups := [n for n in wanted_groups if re.search(r"(?i)\bksa\b", n) or n.casefold() in named]): return {"status": "NOT_APPLICABLE", "reason": "HIMBO ships no KSA or named group"}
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
        if not modops_rules.BLAMES_INPUTS.search(res["error"]): return res  # busy GPU, open MO2, locked file: not stored as tried, so the next go tries again
    write_state(state_path, res)
    return res
