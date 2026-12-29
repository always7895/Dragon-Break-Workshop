import ctypes, json, os, re, shutil, subprocess, time, xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from modops_gui_run import COMPLETION_DIALOGS, AutogenError, Hooks, check_terrain, guard, install_output, read_state, run_gui_tool, sha256_text, write_state
from modops_lod import _matches, _os_or, _plugins as _plugin_files, _read_json
from modops_shared import (
    _err, _unverified, active_plugins_list, atomic_replace_bytes, hash_file, cf, is_list, text_of, is_dict, is_text, mkdirs, read_json, read_json_or,
    rtext, run_hidden, unlink_ok, write_json, write_profile_text, cfo, ga, gmap, glist, pf, env, load_consts, gd, gl, gt, isd, isf, m2, scf, cf_end,
    cf_start, exi, extcf, g0, gs, gt1, ncf, relp, fmtime, fsz, g2, gaf, stemcf, strip_s,
)
import modops_hardware, modops_rules, modops_toolpins as toolpins
from modops_stability import prepare_xedit, set_grass_lod_mode, write_ini_values
from modops_tool_engine import PLUGIN_SUFFIXES, load_tool_registry, manifest, modops as _modops
from ctypes import byref as _byr
from modops_win32 import dll as wdll
load_consts(globals(), "autogen_c")
TOOL_EXE_CANDIDATES = {t: tuple(manifest(t)["exe_candidates"]) for t in _QT8}
DEFAULT_TOOLS = {t: manifest(t)["defaults"] for t in _QT19}
TEXGEN_SUCCESS, LOD_LOG_ERRORS = DEFAULT_TOOLS["texgen"]["success_regex"], manifest("dyndolod")["log_errors"]
EASYNPC_DEFAULTS = {**manifest("easynpc")["defaults"], **{k: manifest("easynpc")[k] for k in _QT18}}
BODY_PARTS, BODYSLIDE_TREE_PARTS = _QT17, tuple(manifest("bodyslide")["tree_parts"])
def _ensure_dyndolod_wizard_ini(staged_dir):
    ini = Path(staged_dir, 'Edit Scripts/DynDOLOD/DynDOLOD_SSE.ini')
    text = _os_or(lambda: rtext(ini), "")
    fixes = _QT16
    fixed = "".join(next((new for old, new in fixes if re.match(old, line.strip())), line) for line in text.splitlines(keepends=True))
    if fixed != text: ini.write_text(fixed, encoding="utf-8", newline="")
def stage_standalone_tool(ctx, exe):
    source = Path(exe).parent
    target = Path(ctx.tools, STAGED_TOOL_DIR)
    for src in sorted(p for p in source.rglob("*") if isf(p)):
        rel = src.relative_to(source)
        old = src.stat()
        if rel.parts[0].casefold() in _QT15: continue
        if (dst := target / rel).exists() and (dst.suffix.casefold() in _KEEP_STAGED or ((new := dst.stat()).st_size == old.st_size and int(new.st_mtime) >= int(old.st_mtime))): continue
        mkdirs(dst.parent)
        shutil.copy2(src, dst)
    _ensure_dyndolod_wizard_ini(target)
    return target / Path(exe).name
def name_unresolved_formid(ctx, message):
    if not (m := _QR100.search(message)): return message
    try:
        from modops_translate import _implicit_plugins
        from modops_vfs_engine import _index_locations, _plugin_header, active_plugins, effective_load_order
        where, implicit, names, seen = _index_locations(ctx.mo2, ctx.profile_dir, Path(g, "Data") if (g := ga(ctx,
            "game")) else None), _implicit_plugins(ctx), [], set()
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
def hidden_outputs(tools): return [t["output_mod"] if is_dict(t) else DEFAULT_TOOLS[t]["output_mod"] for t in tools]
def _flip_rows(text, old, new, match):  # -> (new text, names of the flipped rows)
    flipped = []
    out = []
    for line in text.splitlines(keepends=True):
        if line.startswith(old) and match(name := line[1:].rstrip(CRLF)):
            line = new + line[1:]
            flipped.append(name)
        out.append(line)
    return "".join(out), flipped
def _disable_rows(modlist, text, keys):
    text, names = _flip_rows(text, "+", "-", lambda n: scf(n) in keys)
    if names: write_profile_text(modlist, text)
    return [n.strip() for n in names]
def _enable_lod_mod(profile_dir, mod_name):
    path = Path(profile_dir, "modlist.txt")
    if not mod_name or not isf(path): return False
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text, names = _flip_rows(raw[len(bom):].decode("utf-8"), "-", "+", lambda n: n.casefold() == mod_name.casefold())
    if names: atomic_replace_bytes(path, bom + text.encode("utf-8"))
    return bool(names)
class LodOutputsHidden:
    def __init__(self, profile_dir, bases, deactivate=()):
        self.profile_dir, self.bases = Path(profile_dir), list(bases)
        self.deactivate, self._plugin_files = {ncf(Path(str(n))) for n in deactivate}, [Path(n) for n in deactivate if isf(str(n))]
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
        self._files = [cls(pf(self, name)) for cls, name in ((_ModList, "modlist.txt"), (_Plugins, "plugins.txt"), (wq.ProfileFile, "loadorder.txt"))]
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
            left = [str(f.path) for f in self._files if any(exi(s) for s in _sidecars(f.path))]
            print(f"[autogen] WARNING: modlist restore failed ({err}); backup sidecar left for {', '.join(left or ['the profile'])}; the next go restores it")
            raise err
        return False
def _plugins(folder): return sorted(_plugin_files(folder))
def lod_output_dependents(ctx):
    from modops_conflicts import _plugin_masters
    found = []
    def depends(name,
        path): return name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES and any(cf(m) in LOD_OUTPUT_PLUGIN_NAMES for m in _plugin_masters({"path": path}))
    for mod in enabled_mods(ctx.profile_dir):
        folder = m2(ctx, "mods") / mod
        for stale in (folder.glob("*.mohidden") if isd(folder) else ()):
            orig = stale.with_name(stale.name[:-len(".mohidden")])
            if extcf(orig) in PLUGIN_SUFFIXES and not exi(orig) and depends(orig.name, stale): os.replace(stale, orig)
        found += [p for p in _plugins(folder) if depends(p.name, p)]
    return found
def enabled_mods(profile_dir): return _os_or(lambda: [l[1:] for l in (profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if l.startswith("+")], [])
def register_fresh_output(ctx, mod, kind, state_path, fingerprint):
    if (rows := ga(ctx, "_autogen_fresh")) is None:
        rows = []
        try: ctx._autogen_fresh = rows
        except AttributeError: return
    rows[:] = [r for r in rows if cf(gs(r, "mod")) != cf(mod)]
    rows.append({"mod": mod, "kind": kind, "state_path": str(state_path), "fingerprint": fingerprint})
def disable_output(ctx, mod):
    text = _os_or(lambda: (pf(ctx, "modlist.txt")).read_text("utf-8-sig"), "")
    return bool(_disable_rows(pf(ctx, "modlist.txt"), text, {cf(mod)}))
def quarantine_digest(folder):
    folder = Path(folder)
    if hit := next((hashlib_sha256(r) for name in _QT14 if isf(r := folder / name)), ""): return hit
    dlls = sorted((relp(p, folder).casefold(), hashlib_sha256(p)) for p in folder.rglob("*.dll") if isf(p)) if isd(folder) else []
    return sha256_text(json.dumps(dlls)) if dlls else ""
def hashlib_sha256(path): return hash_file(path)
def update_quarantine_file(path, mutator):
    try: data = read_json(path)
    except FileNotFoundError: data = {}
    if not is_dict(data): raise ValueError(f"quarantine file is not a JSON object: {path}")
    before = dict(data)
    mutator(data)
    if data != before: write_json(path, data, durable=True)
    return data
def quarantine_outputs(ctx, mods):
    digests = {mod: quarantine_digest(m2(ctx, "mods", mod)) for mod in mods}
    update_quarantine_file(pf(ctx, "modops-quarantine.json"), lambda data: data.update(digests))
def unquarantine_outputs(ctx, mods):
    keys = {cf(m) for m in mods}
    def drop(data):
        for key in [k for k in data if cf(k) in keys]: del data[key]
    update_quarantine_file(pf(ctx, "modops-quarantine.json"), drop)
_BSOD_QUERY = ("*[System[Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and (EventID=1001 or EventID=1019)"
    " and TimeCreated[timediff(@SystemTime) <= %d]]]")
def _wer_events(days):
    api = wdll("wevtapi")
    handle = ctypes.c_void_p
    api.EvtQuery.restype = handle
    if not (query := handle(api.EvtQuery(None, "System", _BSOD_QUERY % (days * 86400000), 0x201))): raise ctypes.WinError(ctypes.get_last_error())
    rows, event, size, text = [], handle(), ctypes.c_ulong(), ctypes.create_unicode_buffer(8192)
    try:
        while len(rows) < 40 and api.EvtNext(query, 1, _byr(event), 1500, 0, _byr(size)):
            done = api.EvtRender(None, event, 1, ctypes.sizeof(text), text, _byr(size), _byr(ctypes.c_ulong()))
            error = ctypes.get_last_error()
            api.EvtClose(event)
            if not done: raise ctypes.WinError(error)
            rows.append(text.value)
        if len(rows) < 40 and (error := ctypes.get_last_error()) != 259: raise ctypes.WinError(error)  # 259: no more items
    finally: api.EvtClose(query)
    return rows
def _bsod_events(rows):
    crashes, blamed = [], {}
    for event in map(ET.fromstring, rows):
        at = datetime.fromisoformat(event.find(".//{*}TimeCreated").get("SystemTime")).astimezone().replace(microsecond=0)
        value = (event.findtext(".//{*}EventData/{*}Data") or "").strip()
        if event.findtext(".//{*}EventID") == "1019": blamed[at] = value
        else: crashes.append((at, value.split(" ")[0]))
    near = lambda at: next((d for t, d in blamed.items() if d and abs((t - at).total_seconds()) <= 5), None)
    return [(at, near(at) or code) for at, code in crashes]
def _wfp_drivers():
    import winreg
    found = []
    root = r"SYSTEM\CurrentControlSet\Services"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as services:
        for i in range(winreg.QueryInfoKey(services)[0]):
            try:
                with winreg.OpenKey(services, name := winreg.EnumKey(services, i)) as key:
                    if winreg.QueryValueEx(key, "Type")[0] != 1 or winreg.QueryValueEx(key, "Start")[0] > 2: continue
                    image = winreg.QueryValueEx(key, "ImagePath")[0]
                path = Path(os.environ["SystemRoot"], _QR101.sub("", image))
                if fsz(path) > 4 << 20: continue  # shortcut: filter drivers are small, raise it when one is missed
                data = path.read_bytes()
            except OSError: continue
            if (b"fwpkclnt.sys" in data or b"FWPKCLNT.SYS" in data) and "Microsoft".encode("utf-16-le") not in data: found.append(name)
    return found
def bsod_preflight_warning(days=7, *, read=_wer_events, scan=_wfp_drivers):
    try: events = _bsod_events(read(int(days)))
    except (OSError, ValueError, TypeError, AttributeError, ET.ParseError) as exc:
        return _unverified(_err(exc), message="讀不到 Windows 的藍屏紀錄，這次無法判斷是否反覆藍屏；不影響安裝。")
    names = [driver for _, driver in events]
    top = max(dict.fromkeys(names), key=names.count, default=None)
    result = {"status": "OK", "bucket": top, "count": (count := names.count(top)), "wfp_drivers": [], "message": f"最近 {days} 天沒有反覆藍屏。"}
    if count < 2: return result
    try: drivers = scan() if top.casefold() in _NETWORK_SYS else []
    except OSError: drivers = []
    if any(cf_start(d, "adgnetworkwfp") for d in drivers):
        cause = "最可能是 AdGuard 的網路驅動 adgnetworkwfpdrv 造成，請在 AdGuard 把網路驅動改成 SockFilter 或解除安裝 AdGuard，再重新開機（只關閉保護沒有用）"
    elif drivers: cause = f"可能與網路過濾驅動 {'、'.join(drivers)} 有關，請更新或解除安裝它所屬的軟體，再重新開機"
    else:
        cause = ("請更新網路卡驅動和 VPN、防毒、防火牆這類網路軟體，再重新開機"
                 if top.casefold() in _NETWORK_SYS else "請更新這個驅動程式所屬的軟體或硬體驅動，再重新開機")
    when = next(at for at, driver in events if driver == top)
    return {**result, "status": "WARN", "wfp_drivers": drivers, "message": f"最近 {days} 天電腦藍屏 {count} 次（最近一次 {when:%m-%d %H:%M}），Windows 記錄的相關驅動或代碼是 {top}；{cause}。"}
def write_pending_lod(ctx, rows): write_state(pf(ctx, PENDING_LOD_FILE), {"schema": "modops.autogen-fresh.v1", "rows": [dict(r) for r in rows]})
def clear_pending_lod(ctx):
    _os_or(lambda: unlink_ok(pf(ctx, PENDING_LOD_FILE)), None)
    if (rows := ga(ctx, "_autogen_fresh")) is not None: rows[:] = [r for r in rows if r.get("kind") != "lod"]
def recover_killed_lod(ctx):
    if (state := read_state(path := pf(ctx, "modops-lod-auto.json"))).get("status") != "RUNNING": return []
    disabled = disable_partial_lod_chain(ctx)
    write_state(path, {**state, "status": "INTERRUPTED"})
    return disabled
def load_pending_lod(ctx):
    rows = [r for r in (glist(read_state(pf(ctx, PENDING_LOD_FILE)), "rows")) if is_dict(r) and r.get("mod")]
    if rows and not lod_chain_state(ctx)["complete"]:
        disable_partial_lod_chain(ctx)
        clear_pending_lod(ctx)
        return []
    for r in rows: register_fresh_output(ctx, r["mod"], r.get("kind", "lod"), gs(r, "state_path"), r.get("fingerprint"))
    return rows
def rollback_fresh_outputs(ctx, reason, *, keep=()):
    rows = list(ga(ctx, "_autogen_fresh") or [])
    done = []
    kept = {cf(m) for m in (keep or ()) if strip_s(m)}
    bad = [r for r in rows if cf(r["mod"]) not in kept]
    for row in bad: disable_output(ctx, row["mod"])  # first, so a failed quarantine write still leaves every bad output off
    if bad: quarantine_outputs(ctx, [r["mod"] for r in bad])
    for row in bad:
        mod = row["mod"]
        sp = Path(row["state_path"])
        st = read_state(sp)
        write_state(sp, {**st, "status": "ROLLED_BACK", "reason": reason, "input_fingerprint": row.get("fingerprint") or st.get("input_fingerprint")})
        done.append({"mod": mod, "kind": row.get("kind"), "status": "ROLLED_BACK", "reason": reason})
    if rows: ctx._autogen_fresh = [r for r in rows if cf(r["mod"]) in kept]
    if any(r.get("kind") == "lod" for r in done): clear_pending_lod(ctx)
    return done
def lod_fingerprint(ctx, trees=None):
    trees = trees or modops_rules.scan(ctx)
    return sha256_text([modops_rules.digest(modops_rules.inputs(ctx, k, trees)) for k in LOD_TOOL_ORDER])
def resolve_output_mod(mods_dir, base):
    names = _os_or(lambda: sorted(p.name for p in mods_dir.iterdir() if isd(p)), [])
    return next((n for n in names if output_row_matches(n, base)), base)
def _read_install_receipt(folder): return _read_json(folder / ".modops-install.json")
def _catalogue_entries(ctx):
    entries = _read_json(cat).get("entries") if (cat := ga(ctx, "catalogue")) else None
    return entries if is_list(entries) else []
def _entry_name(entry): return cf(gs(entry, "name"))
def _entry_version(entry): return _version_key(gs(entry, "version"), gs(entry, "name"))
def _entry_on(entry): return gt1(entry, "enabled") is not False and not entry.get("profile_disabled")
def _resource_entries(entries): return sorted((e for e in entries if _entry_on(e) and _is_dyndolod_resources_entry(e)), key=_entry_version, reverse=True)
def _owns_resources(folder): return _read_install_receipt(folder).get("modid") == DYNDOLOD_RESOURCES_MODID
def _mod_dirs(mods_dir): return [p for p in mods_dir.iterdir() if isd(p) and not p.is_symlink() and not OUTPUT_RE.match(p.name)]
def _is_dyndolod_standalone_entry(entry): return entry.get("modid") == DYNDOLOD_STANDALONE_MODID or all(w in _entry_name(entry) for w in _QT13)
def _is_dyndolod_resources_entry(entry): return entry.get("modid") == DYNDOLOD_RESOURCES_MODID or "dyndolod resources" in _entry_name(entry)
def _version_key(version_str, name_str=""):
    text = text_of(version_str)
    name = text_of(name_str)
    if not text: text = m[1] if (m := _QR102.search(name.strip())) else name
    rank = lambda s: (1, int(s), "") if s.isdigit() else (-1 if s in _QT12 else 0, 0, s)
    key = tuple(map(rank, _QR103.findall(text.casefold())))
    return key and (*key, _QT11)  # the end marker ranks 3.0-alpha < 3.0 < 3.0a
def _match_mod_folders(mods_dir, entries, *, modid=None, name_pred=None):
    versions = {_entry_name(e): _entry_version(e) for e in entries if e.get("name") and ((modid is not None and e.get("modid") == modid) or (name_pred and name_pred(e)))}
    cands = []
    for folder in _os_or(lambda: _mod_dirs(mods_dir), []):
        folded = ncf(folder)
        rec = _read_install_receipt(folder)
        if folded in versions: cands.append((versions[folded] or _version_key(gs(rec, "version"), folder.name), 1, folder))
        elif (modid is not None and rec.get("modid") == modid) or _entry_name(rec) in versions: cands.append((_version_key(rec.get("version", ""), rec.get("name") or folder.name), 0, folder))
    return [f for _, _, f in sorted(cands, key=lambda i: (i[0], i[1], ncf(i[2])), reverse=True)]
def find_tool(mods_dir, exe_name, *, max_depth=3, preferred_mods=(), strict=False):
    cands = [c.casefold() for c in ([exe_name] if is_text(exe_name) else exe_name) if c]
    ordered = [Path(p) for p in preferred_mods if isd(p)]
    if not strict:
        try: all_mods = sorted(p for p in mods_dir.iterdir() if isd(p) and not OUTPUT_RE.match(p.name))
        except OSError: return
        ordered += [p for p in all_mods if ncf(p) not in {ncf(q) for q in ordered}]
    for mod in ordered:
        found = {}
        stack = [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            for ch in _os_or(lambda: sorted(folder.iterdir()), []):
                if isf(ch) and ncf(ch) in cands: found.setdefault(ncf(ch), ch)
                elif isd(ch) and depth < max_depth: stack.append((ch, depth + 1))
        if hit := next((found[w] for w in cands if w in found), None): return hit
    return
def _active_entry_names(entries): return {_entry_name(e) for e in entries if _entry_on(e)}
def _dyndolod_resources_folders(mods_dir, entries=()):
    if not isd(mods_dir): return []
    named = lambda f: "dyndolod resources" in ncf(f) and ncf(f) not in _active_entry_names(entries)
    return [f for f in sorted(_mod_dirs(mods_dir)) if (_owns_resources(f) if isf(f / ".modops-install.json") else named(f))]
def _canonical_resources_folder(ctx, entries, folders):
    if not folders: return
    by_name = {ncf(f): f for f in folders}
    if picked := next((by_name[n] for e in _resource_entries(entries) if (n := _entry_name(e)) in by_name), None): return picked
    owned = [f for f in folders if _owns_resources(f)]
    return max(owned or folders, key=lambda f: _version_key(gs(_read_install_receipt(f), "version") if owned else "", f.name))
def _extra_resources(ctx, entries):
    folders = _dyndolod_resources_folders(m2(ctx, "mods"), entries)
    keep = _canonical_resources_folder(ctx, entries, folders)
    active = _active_entry_names(entries)
    return [f for f in folders if f != keep and ncf(f) not in active]
def stale_dyndolod_resources(ctx, entries): return [f for f in _extra_resources(ctx, entries) if _owns_resources(f)]
def disable_extra_dyndolod_resources(ctx, entries):
    if gaf(ctx, "dry"): return []
    extra = {ncf(f) for f in _extra_resources(ctx, entries) if not isf(f / ".modops-install.json")}
    modlist = pf(ctx, "modlist.txt")
    return _disable_rows(modlist, modlist.read_text("utf-8-sig"), extra) if extra and isf(modlist) else []
def choose_preset(automation, free_ram_gb): return preset if (preset := automation.get("preset")) in ("Medium", "High") else "High" if (free_ram_gb or 0) >= float(automation.get("high_min_free_ram_gb", 24)) else "Medium"
def ensure_xlodgen(ctx):
    if not ga(ctx, "seven_zip"): _modops().ensure_7zip(ctx)
    exe = _modops().ensure_registry_tool(ctx, "xlodgen")
    unlink_ok(Path(ctx.tools, 'xlodgen/xLODGen.exe'))  # the renamed xEdit of older versions
    return exe
def write_terrain_options(path=None):
    path = prepare_xedit(path)
    write_ini_values(path, "SSE LOD Options", {k: v for block in manifest("xlodgen")["options"] for k, v in block["values"].items()})
def grass_lod_plan(ctx, facts=None):
    cache = read_state(m2(ctx, 'mods/Grass Cache/.modops-grass.json')) if "Grass Cache" in enabled_mods(ctx.profile_dir) else {}
    if cache.get("status") != "COMPLETE": return {}
    facts = facts or modops_hardware.pc_facts()
    vram = modops_hardware.vram_gib(g0(facts["gpu"] or {}, "vram_bytes"))
    ram = round(facts["ram_gib"])
    tier = next((t for t in manifest("dyndolod")["grass_lod"]["tiers"] if vram >= t["min_vram_gib"] and ram >= t["min_ram_gib"]), None)
    return {"mode": tier["mode"], "density": tier["density"], "cells": sha256_text(g2(cache, "completeness", "files"))} if tier else {}
def write_grass_options(tool_dir, on):
    for row in manifest("dyndolod")["grass_lod"]["files"]: write_ini_values(Path(tool_dir, 'Edit Scripts/DynDOLOD', row["path"]), row["section"],
        row["on" if on else "off"])
def ui_steps(tool, preset, worldspaces):
    if tool == "xlodgen": return {"setup_steps": [], "start_steps": [], "finish_steps": []}  # settings file, pick_worldspaces and -autoexit
    click = lambda name, **kw: {"op": "click", "name": name, **kw}
    setup = [dict(MODULE_SELECTION)]
    start = click("Generate")
    finish = click("Save and Exit")
    if tool == "dyndolod":
        start = click(preset, id="Button" + preset, window="DynDOLOD Wizard", timeout=600)
        finish["fallbacks"] = ["Save & Exit", "Exit DynDOLOD"]
        win = "DynDOLOD Wizard"
        setup += [{"op": "check", "name": w, "state": True, "window": win, "optional": w != worldspaces[0], "timeout": 1800 if w == worldspaces[0] else 10} for w in worldspaces]
    else: start, finish = click("Start", id="Start", fallbacks=["&Start"], window="TexGen Options", timeout=1800), click("Exit")
    return {"setup_steps": setup, "start_steps": [start], "finish_steps": [finish]}
def _has_files(folder): return _os_or(lambda: isd(folder) and any(isf(p) for p in Path(folder).rglob("*")), False)
def produced_output_dir(tool):
    out = Path(tool["output_dir"])
    native = tool.get("native_output_dir")
    return Path(native) if not _has_files(out) and native and _has_files(native) else out
def build_lod_tools(ctx, automation, paths, work, preset):
    worldspaces = list(automation.get("worldspaces") or DEFAULT_WORLDSPACES)
    tools = []
    required = {"texgen": [TEXGEN_SUCCESS], "dyndolod": [DYNDOLOD_PLUGINS_DONE, *(rf"(?mi)^.*\bLODGen\S* generated object LOD for {re.escape(w)} successfully.*$" for w in worldspaces)]}
    for key in LOD_TOOL_ORDER:
        exe, out, flow = Path(paths[key]), work / key, ui_steps(key, preset, worldspaces)
        default = DEFAULT_TOOLS[key]
        ov = gd(gmap(automation, "tools"), key)
        cfg = {"error_pane": "", "exit_wait_seconds": 60, **default, "ui_timeout_seconds": 600, **ov}
        for name in flow:
            if is_list(ov.get("ui_" + name)): flow[name] = ov["ui_" + name]
        proc = ov.get("process") or (f"{exe.stem}|{default['process']}" if stemcf(exe) != default["process"].casefold() else default["process"])
        t = {"key": key, "label": key, "exe": str(exe), "args": ["-sse", f"-o:{out}\\", f'-t:{work / "tmp"}\\'], "process": proc, "log_path": str(exe.parent / cfg["log"]),
             **{k: cfg[k] for k in _QT10},
             **{k: int(cfg[k]) for k in _QT9},
             "idle_wait_seconds": int(automation.get("idle_wait_seconds", 1800)), "output_dir": out, "allowed_switches": LOD_SWITCHES,
             "final_log": {"required": gl(required, key), "errors": LOD_LOG_ERRORS}, **flow}
        if key in NATIVE_OUTPUT_DIRS:
            nd = exe.parent / NATIVE_OUTPUT_DIRS[key]
            t["native_output_dir"], t["completion_ready"] = nd, (lambda d=nd, o=out: _has_files(d) or _has_files(o))
        if key == "xlodgen": t.update(worlds=worldspaces, args=[*t["args"], "-autoload", "-autoexit"])
        if key in COMPLETION_DIALOGS: t["completion_dialog"] = COMPLETION_DIALOGS[key]
        tools.append(t)
    return tools
def _tool_due(ctx, key, trees, start="DUE", grass=None):
    mods = m2(ctx, "mods")
    receipt = lambda k: read_state(mods / resolve_output_mod(mods, DEFAULT_TOOLS[k]["output_mod"]) / ".modops-autogen.json")
    rec = receipt(key)
    made = {"options": manifest(key)["options"]} if key == "xlodgen" else {}
    if key == "dyndolod":
        made = {"textures": receipt("texgen").get("files")}
        if ground := {n: h for n, h in (gmap(receipt("xlodgen"), "files")).items() if cf_end(n, ".btr")}: made["terrain"] = ground
    if grass and key != "xlodgen": made["grass"] = [manifest("dyndolod")["grass_lod"]["files"], grass if key == "dyndolod" else {}]
    out_dir = mods / resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
    return modops_rules.decide(
        ctx, key, rec.get("tool_inputs"),
        modops_rules.damaged(out_dir, rec.get("files"), ctx=ctx),
        trees=trees, start=start, **made,
    )
def _terrain_kept(tools): return g2(tools or {}, "xlodgen", "status") == "KEPT"
def _failure(exc): return {"status": "FAILED", "error": str(exc), **({"ui_tree": exc.ui_tree} if ga(exc, "ui_tree") else {})}
def autogen_lod(ctx, spec, hooks, *, snapshot, restore, free_ram_gb=None, execute=True):
    if not (automation := gmap(spec or {}, "automation")).get("enabled"): return {"status": "DISABLED"}
    grass = grass_lod_plan(ctx)
    fingerprint, mods, state = lod_fingerprint(ctx, trees := modops_rules.scan(ctx)), m2(ctx, "mods"), read_state(state_path := pf(ctx,
        "modops-lod-auto.json"))
    same = state.get("input_fingerprint") == fingerprint
    kept = gmap(gmap(state, "tools"), "xlodgen")
    due = {k: _tool_due(ctx, k, trees, grass=grass) for k in LOD_TOOL_ORDER}
    failed = kept.get("reason") if _terrain_kept(state.get("tools")) and kept.get("tried") == due["xlodgen"][0] else ""  # it ran on these very inputs and failed
    if same and state.get("status") == "CURRENT" and not any(why for k, (_, why) in due.items() if k != "xlodgen" or not failed) and lod_chain_state(ctx)["complete"]:
        return {"status": "CURRENT", "fingerprint": fingerprint, **({"reason": failed} if failed else {})}
    if same and state.get("status") in REJECTED_STATES: return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason")}
    all_entries = _catalogue_entries(ctx)
    pref_standalone = _match_mod_folders(mods, [e for e in all_entries if _entry_on(e)], modid=DYNDOLOD_STANDALONE_MODID, name_pred=_is_dyndolod_standalone_entry)
    forced_mod, tool_ov, paths, missing = automation.get("standalone_mod"), gmap(automation, "tools"), {}, []
    if forced_mod and isd(mods / forced_mod): pref_standalone = [mods / forced_mod] + [p for p in pref_standalone if ncf(p) != cf(forced_mod)]
    for key in _QT8:
        ov_exe = g2(tool_ov, key, "exe")
        if (found := find_tool(mods, (ov_exe,) if ov_exe else TOOL_EXE_CANDIDATES[key], preferred_mods=pref_standalone, strict=bool(all_entries or forced_mod))): paths[key] = toolpins.require(key, found)
        else: missing.append(ov_exe or DEFAULT_TOOLS[key]["exe"])
    if res_entries := _resource_entries(all_entries):
        res_folders = _match_mod_folders(mods, res_entries, modid=DYNDOLOD_RESOURCES_MODID, name_pred=_is_dyndolod_resources_entry)
        on = {m.casefold() for m in enabled_mods(ctx.profile_dir)} if isf(pf(ctx, "modlist.txt")) else None
        if not any(on is None or ncf(f) in on for f in res_folders): missing.append(res_entries[0].get("name", "DynDOLOD Resources"))
    if missing: return {"status": "WAITING_FOR_NEXUS_CLICK", "missing": missing, "note": "DynDOLOD Standalone and Resources are Nexus-only; the click page lists them"}
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    try: paths["xlodgen"] = ensure_xlodgen(ctx)
    except (OSError, ValueError, _modops().ModopsError) as exc: paths["xlodgen"], failed = Path(DEFAULT_TOOLS["xlodgen"]["exe"]), failed or f"拿不到 xLODGen（{_err(exc)}）"
    work_base = Path(ctx.tools) if ga(ctx, "tools") else ctx.mo2.parent / "ModOps-Tools"
    outside = work_base if not work_base.resolve().is_relative_to(ctx.mo2.resolve()) else ctx.mo2.parent / "ModOps-LodWork"
    for key in _QT8:
        staged_ctx = ctx if outside == work_base else type("Ctx", (), {"tools": outside})()
        paths[key] = toolpins.require(key, stage_standalone_tool(staged_ctx, paths[key]), origin="staged copy")
    work = outside / "lod-work"
    preset = choose_preset(automation, free_ram_gb)
    shutil.rmtree(work, ignore_errors=True)
    mkdirs(work / "tmp")
    write_state(state_path, {**state, "status": "RUNNING", "input_fingerprint": fingerprint})
    write_grass_options(Path(paths["texgen"]).parent, bool(grass))
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": (results := {})}
    installed_snaps, dependents, restamp, later = [], lod_output_dependents(ctx), {}, ["ModOps - CHT Fill", "ModOps - Face Forward"]  # made after LOD: over a renewed mod they put records of another kind, which stops TexGen
    dependents += [p.name for name in later if isd(mods / name) for p in _plugins(mods / name) if p not in dependents]
    try:
        built, skipped = build_lod_tools(ctx, automation, paths, work, preset), {}
        def keep_terrain(why, tried=None):
            old = resolve_output_mod(mods, DEFAULT_TOOLS["xlodgen"]["output_mod"])
            result["reason"] = why + ("" if "地形 LOD 維持原狀" in why else "；遠處地形 LOD 維持原狀，其他 LOD 照常")
            return {"status": "KEPT", "reason": result["reason"], "mod": old if isd(mods / old) else None, "tried": tried}
        if failed and due["xlodgen"][1]: skipped["xlodgen"] = keep_terrain(failed, kept.get("tried"))
        for key, tool in zip(LOD_TOOL_ORDER, built):
            own, why = _tool_due(ctx, key, trees, "RAN", grass) if key not in skipped else _QT105
            if not why:
                skipped[key] = {"evidence": "REUSED_CURRENT", "mod": resolve_output_mod(mods, tool["output_mod"]), "reused": True}
                restamp[key] = mods / skipped[key]["mod"] / ".modops-autogen.json"
            if key in skipped:
                results[key], mod_name = skipped[key], skipped[key]["mod"]
                if _enable_lod_mod(ctx.profile_dir, mod_name) and "reused" in skipped[key]: results[key]["was_disabled"] = True
                if "reused" in skipped[key]:
                    act = {p.casefold() for p in active_plugins_list(ctx.profile_dir)}
                    prev_ok = (state.get("status") == "CURRENT" and state.get("input_fingerprint") == fingerprint
                               and cfo(g2(gmap(state, "tools"), key, "mod")) == cf(mod_name or ""))
                    if results[key].get("was_disabled") or not prev_ok or any(ncf(p) not in act for p in _plugins(mods / mod_name)):
                        register_fresh_output(ctx, mod_name, "lod", state_path, fingerprint)
                continue
            mkdirs(tool["output_dir"])
            if tool.get("native_output_dir"): shutil.rmtree(tool["native_output_dir"], ignore_errors=True)
            try:  # stale .refcache files raise Unresolved FormID; a locked cache must not fail LOD
                if key == "dyndolod" and isd(cache := Path(tool["exe"]).parent / 'Edit Scripts/DynDOLOD/Cache'):
                    print(f"[lod] clearing DynDOLOD cache ({sum(1 for _ in cache.iterdir())} files), it is rebuilt each run")
                    shutil.rmtree(cache, ignore_errors=True)
            except OSError as exc: print(f"[lod] WARNING: DynDOLOD cache not cleared: {exc}")
            if key == "xlodgen": write_terrain_options()
            if key == "dyndolod" and grass:  # it remembers the worlds of its last run, and a tick set twice is none: it opens with an empty list again
                unlink_ok(Path(tool["exe"]).parent / "Edit Scripts/DynDOLOD/Presets/DynDOLOD_SSE_Default.ini")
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
                    if key == "xlodgen": ev["tiles"] = check_terrain(tool["output_dir"], tool["worlds"],
                        Path(tool["exe"]).parent / 'Edit Scripts/Texconvx64.exe')
                except AutogenError as exc:  # keeps exc.ui_tree
                    exc.args = (name_unresolved_formid(ctx, str(exc)), *exc.args[1:])
                    if key != "xlodgen": raise
                    ev, results[key] = None, keep_terrain(f"xLODGen 沒有完成（{exc}）", None if str(exc).startswith(_QT7) else own)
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
        if "reused" not in results["dyndolod"]: set_grass_lod_mode(ctx, g0(grass, "mode"))
    except (AutogenError, OSError) as exc:
        result.update(_failure(exc), **rollback_lod_chain(ctx, restore, installed_snaps))
    except BaseException:
        rollback_lod_chain(ctx, restore, installed_snaps)
        write_state(state_path, state)
        raise
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result
def rollback_lod_chain(ctx, restore, installed_snapshots):
    done = []
    error = None
    for mod, snap in reversed(installed_snapshots):
        try:
            if snap: restore(Path(snap))
            done.append(mod)
        except Exception as exc:  # noqa: BLE001
            error = error or _err(exc)
            print(f"[autogen] WARNING: LOD rollback of {mod} failed: {exc}")
    if (rows := ga(ctx, "_autogen_fresh")) is not None: rows[:] = [r for r in rows if cf(gs(r, "mod")) not in {m.casefold() for m in done}]
    return {"rolled_back": done[::-1], **({"rollback_error": error} if error else {})}
def lod_chain_state(ctx, terrain_kept=None):
    mods, present, missing, prints = m2(ctx, "mods"), [], [], set()
    if terrain_kept is None: terrain_kept = _terrain_kept(read_state(pf(ctx, "modops-lod-auto.json")).get("tools"))
    for key in LOD_TOOL_ORDER:
        name = resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
        if not (found := isd(mods / name)) and key == "xlodgen" and terrain_kept: continue
        (present if found else missing).append(name)
        if not found or (key == "xlodgen" and terrain_kept): continue
        rec = read_state(mods / name / ".modops-autogen.json")
        if rec.get("schema") == "modops.lod-auto.v1": prints.add(rec.get("input_fingerprint"))
    return {"present": present, "missing": missing, "mixed": (mixed := len(prints) > 1), "complete": not missing and not mixed}
def disable_partial_lod_chain(ctx):
    state = lod_chain_state(ctx)
    if not (present := state["present"]) or state["complete"]: return []
    for mod in present: disable_output(ctx, mod)
    _drop_plugins(ctx, {ncf(p) for mod in present for p in _plugins(m2(ctx, "mods", mod))})
    quarantine_outputs(ctx, present)
    return present
def _drop_plugins(ctx, plugin_names):
    for fname in _QT6:
        target = pf(ctx, fname)
        try: lines = target.read_text("utf-8-sig").splitlines()
        except OSError: continue
        kept = [l for l in lines if scf(l.lstrip("*")) not in plugin_names]
        if kept != lines: atomic_replace_bytes(target, ("\n".join(kept) + "\n").encode("utf-8"))
def forgive_failures(ctx):
    folder = Path(ctx.profile_dir)
    now = modops_rules.program()
    if read_state(folder / "modops-program.json").get("program") == now: return
    for name, inputs in _QT5:
        state = read_state(path := folder / f"modops-{name}-auto.json")
        terrain = g2(state, "tools", "xlodgen") if name == "lod" else None
        if state.get("status") in (*REJECTED_STATES, "FAILED"): state.pop(inputs, None)
        elif not (terrain or {}).get("tried"): continue
        if terrain: terrain["tried"] = None
        write_state(path, state)
    write_state(folder / "modops-program.json", {"program": now})
def _easynpc_app_dir(local_appdata=None):
    if local_appdata is None: return (Path(e, "EasyNPC")) if (e := env("LOCALAPPDATA")) else None
    base = Path(local_appdata)
    return base if ncf(base) == "easynpc" or isf(base / "Settings.json") else base / "EasyNPC"
def _easynpc_mod_roots(mods_dir, app_dir):
    roots = [mods_dir] if isd(mods_dir) else []
    custom = _read_json(app_dir / "Settings.json").get("modRootDirectory") if app_dir is not None else None
    if isinstance(custom, str) and custom.strip() and (cp := Path(custom.strip())).is_dir() and str(cp.resolve()).casefold() not in {str(p.resolve()).casefold() for p in roots}: roots.append(cp)
    return roots
def _easynpc_log_resolver(exe_dir, cfg_log, started_wall, app_dir=None):
    direct = exe_dir / cfg_log
    def resolve():
        if isf(direct) or app_dir is None or not isd(app_dir): return direct
        cands = sorted((p for p in app_dir.glob("Log_*.txt") if isf(p) and fmtime(p) >= started_wall - 2), key=lambda p: fmtime(p))
        return cands[-1] if cands else direct
    return resolve
def _collect_easynpc_output(roots, out_dir, output_mod, started_wall):
    if isd(out_dir) and any(isf(p) for p in out_dir.rglob("*")): return out_dir, None
    cands = []
    since = started_wall - 2
    for f in (f for root in roots if isd(root) for f in root.iterdir()):
        if not isd(f) or f.is_symlink() or ncf(f) == output_mod.casefold(): continue
        info = f / "build_info.json"
        esp = f / "NPC Appearances Merged.esp"
        marker = info if isf(info) else esp
        if not isf(marker) or (marker is esp and not cf_start(f.name, "npc merge ")): continue
        if fmtime(marker) < since and fmtime(f) < since: continue
        fresh = [m for p in f.rglob("*") if isf(p) and (m := fmtime(p)) >= since]
        if fresh: cands.append((max(fresh), f))
    if not cands: return out_dir, None
    src = max(cands, key=lambda i: i[0])[1]
    shutil.rmtree(out_dir, ignore_errors=True)
    shutil.copytree(src, out_dir)
    return out_dir, src
def _face_history(app_dir): return _os_or(lambda: (app_dir / "Profile.log").read_text("utf-8-sig").splitlines(), []) if app_dir else []
def own_faces(app_dir, state):
    kept = state.get("choices") or {"own": [], "lines": None if state else 0}
    picked = [] if kept["lines"] is None else [l for l in _face_history(app_dir)[kept["lines"]:] if _QR106.search(l)]
    return [*kept["own"], *picked]
def autogen_easynpc(ctx, spec, hooks, *, snapshot, restore, execute=True):
    if not (spec := spec or {}).get("enabled"): return {"status": "DISABLED"}
    mods = m2(ctx, "mods")
    state = read_state(state_path := pf(ctx, "modops-easynpc-auto.json"))
    status = state.get("status")
    output_mod = resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"]))
    receipt = read_state(mods / output_mod / ".modops-autogen.json")
    good = status == "CURRENT" and g2(state, "assessment", "complete") is True and state.get("input_fingerprint") == receipt.get("input_fingerprint")
    own = own_faces(app_dir := _easynpc_app_dir(spec.get("local_appdata")), state)
    dmg = modops_rules.damaged(mods / output_mod, receipt.get("files"), ctx=ctx)
    fingerprint, why = modops_rules.decide(
        ctx, "easynpc", receipt.get("input_fingerprint") if good else None, dmg,
        start="RAN" if execute else "DUE", choices=own,
    )
    if not why: return {"status": "CURRENT", "fingerprint": fingerprint}
    if fingerprint and state.get("input_fingerprint") == fingerprint and (status in REJECTED_STATES or (status == "FAILED" and modops_rules.BLAMES_INPUTS.search(str(state.get("error"))))):
        return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason") or state.get("error"), "disabled": _disable_installed_output(ctx, mods, output_mod)}
    exe = next((e for root in (m2(ctx, "tools"), mods) if isd(root) and (e := find_tool(root, spec.get("exe", EASYNPC_DEFAULTS["exe"])))), None)
    note = "EasyNPC executable not found under MO2 tools or mods"
    if exe is None and execute and ga(ctx, "seven_zip"):  # the pinned archive is a .7z
        try: exe = _modops().ensure_registry_tool(ctx, "easynpc", load_tool_registry()["easynpc"])
        except (_modops().ModopsError, OSError, ValueError) as exc: note += f"; automatic download failed: {exc}"
    if exe is None: return {"status": "TOOL_MISSING", "note": note, "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    toolpins.require("easynpc", exe)
    toolpins.check_dotnet("easynpc", exe)
    if not execute: return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint, "disabled": _disable_mismatched_output(ctx, mods, output_mod)}
    work = m2(ctx, 'modops/autogen/easynpc')
    cfg = {**EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS}}
    shutil.rmtree(work, ignore_errors=True)
    mkdirs(out := work / "output")
    write_state(state_path, {**state, "choices": {"own": own, "lines": None}})  # None: a run that never ended leaves no choices of a person behind
    if _face_history(app_dir):
        if not state.get("choices"): shutil.copy2(app_dir / "Profile.log", app_dir / "Profile.before-dragonbreak.log")
        atomic_replace_bytes(app_dir / "Profile.log", "".join(l + "\n" for l in own).encode("utf-8"))
    started_wall = time.time()
    log_resolver = _easynpc_log_resolver(exe.parent, cfg["log"], started_wall, app_dir=app_dir)
    tool = {"label": "easynpc", "exe": str(exe), "args": list(cfg["args"]), "log_path": log_resolver, "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800)),
            **{k: cfg[k] for k in _QT4},
            **{k: int(cfg[k]) for k in _QT3}}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        with _modops().lod_outputs_disabled(ctx):
            ev, log_text, context = run_gui_tool(hooks, tool, evidence_path=work / "evidence.json"), hooks.read_text(log_resolver()), _face_context(ctx, output_mod)
        if re.search(cfg["failure_regex"], log_text, re.M): raise AutogenError("GENERATION_FAILURE: easynpc: error or fault recorded in log")
        produced, staged_src = _collect_easynpc_output(_easynpc_mod_roots(mods, app_dir), out, output_mod, started_wall)
        if not isd(produced) or not any(isf(p) for p in produced.rglob("*")): raise AutogenError("OUTPUT_EMPTY: easynpc produced no fresh output")
        from modops_vfs_engine import assess_and_trim, malformed_sources
        staged = staged_src is not None and isd(staged_src)
        result["assessment"] = assessment = assess_and_trim(produced, log_text, context)
        write_state(work / "assessment.json", assessment)
        if not assessment["complete"]:
            if staged: shutil.rmtree(staged_src, ignore_errors=True)
            assessment["malformed_sources"] = {k: [list(v) for v in rows] for k, rows in malformed_sources(mods, gl(assessment, "failed_plugins")).items()}
            write_state(work / "assessment.json", assessment)
            raise AutogenError("OUTPUT_INCOMPLETE: easynpc: " + "; ".join(assessment["problems"]))
        inst = install_output(ctx, snapshot, restore, produced, output_mod, schema="modops.easynpc-auto.v1", fingerprint=fingerprint, extra={"assessment": assessment}, move=True)
        unquarantine_outputs(ctx, [output_mod])
        register_fresh_output(ctx, output_mod, "easynpc", state_path, fingerprint)
        if staged and isd(mods) and staged_src.parent.resolve() == mods.resolve():
            snapshot(ctx, mods=[staged_src.name])
            shutil.rmtree(staged_src, ignore_errors=True)
        elif staged and ga(ctx, "backup"):
            dest = Path(ctx.backup, f"easynpc-staged-{int(started_wall)}", staged_src.name)
            mkdirs(dest.parent)
            shutil.move(str(staged_src), str(dest))
        result.update(status="CURRENT", evidence=ev["status"], **inst)
    except AutogenError as exc:
        result.update(_failure(exc), disabled=_disable_installed_output(ctx, mods, output_mod))
    write_state(state_path, {**result, "input_fingerprint": fingerprint, "choices": {"own": own, "lines": len(_face_history(app_dir))}})
    return result
def _face_context(ctx, output_mod):
    if not isf(pf(ctx, "modlist.txt")): return
    from modops_conflicts import ordered_mods, read_plugin_list
    game = ga(ctx, "game")
    return {"mods_dir": m2(ctx, "mods"), "mods_lowest_first": ordered_mods(ctx.profile_dir), "game_data": (Path(game, "Data")) if game else None,
        "plugin_names": read_plugin_list(pf(ctx, "plugins.txt"),
        active_only=True) or None, "output_mod": output_mod, "implicit_plugins": implicit_plugins(ctx)}
def implicit_plugins(ctx):
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return list(BASE_PLUGINS)
def _disable_installed_output(ctx, mods, output_mod, *, require_complete=True):
    if not isd(folder := mods / output_mod) or gaf(ctx, "dry"): return False
    rec = (_read_install_receipt(folder) if require_complete else None) or read_state(folder / ".modops-autogen.json")
    if (not require_complete or g2(rec, "assessment", "complete") is True) and receipt_files_match(folder, rec): return False
    disabled = disable_output(ctx, output_mod)
    quarantine_outputs(ctx, [output_mod])
    return disabled
def _disable_mismatched_output(ctx, mods, output_mod): return _disable_installed_output(ctx, mods, output_mod, require_complete=False)
def receipt_files_match(folder, receipt): return is_dict(receipt) and not modops_rules.damaged(folder, receipt.get("files"))
def _xml_names(folder, tag, *, pattern="*.xml"):
    names = []
    for f in sorted(folder.glob(pattern)) if isd(folder) else ():
        try: names.extend((f.name, n.attrib["name"]) for n in ET.parse(f).getroot().iter() if n.tag == tag and n.attrib.get("name"))
        except (ET.ParseError, OSError): continue
    return names
def _bodyslide_dir(ctx, mod): return m2(ctx, "mods") / mod / 'CalienteTools/BodySlide'
def _himbo_candidate_mods(ctx, body):
    mods_dir = m2(ctx, "mods")
    sources = list(gt(body, "source_mods"))
    cands = {}
    if isf(pf(ctx, "modlist.txt")):
        from modops_conflicts import ordered_mods
        ordered = ordered_mods(ctx.profile_dir)
        sources = [n for n in sources if cf(n) not in {m.casefold() for m in ordered}]
    else: ordered = [p.name for p in sorted(p for p in mods_dir.iterdir() if isd(p) and not p.is_symlink())] if isd(mods_dir) else []
    skip = ("", cf(gs(body, "output_mod")))
    for name in sources + [n for n in ordered if isd(_bodyslide_dir(ctx, n))]:
        if (key := cf(name)) not in skip and not OUTPUT_RE.match(name) and isd(mods_dir / name): cands.setdefault(key, name)
    return list(cands.values())
def resolve_himbo(ctx, body, himbo):
    presets, groups, discovered, base_keys = [], [], [], {cf(s) for s in gt(body, "source_mods")}
    is_himbo = lambda *names: any("himbo" in n.casefold() for n in names)
    for mod in _himbo_candidate_mods(ctx, body):
        root = _bodyslide_dir(ctx, mod)
        mp = _xml_names(root / "SliderPresets", "Preset")
        mg = _xml_names(root / "SliderGroups", "Group")
        ms = _xml_names(root / "SliderSets", "SliderSet", pattern="*.osp")
        presets, groups = presets + mp, groups + mg
        has_himbo = is_himbo(mod, *(s for pair in mp + mg + ms for s in pair))
        if mod.casefold() in base_keys or (has_himbo and any((root / part).is_dir() and any((root / part).iterdir()) for part in BODYSLIDE_TREE_PARTS)): discovered.append(mod)
    for name in gt(body, "source_mods"):
        if name.casefold() not in {s.casefold() for s in discovered}: discovered.insert(0, name)
    pnames, h_presets = {n for _, n in presets}, [n for f, n in presets if is_himbo(f, n)]
    def choices():  # (preset, source), best first
        for cfg in _QT2:
            m = _QR107.search(_os_or(lambda: (_bodyslide_dir(ctx, body["tool_mod"]) / cfg).read_text("utf-8", "replace"), ""))
            if m and m[1].strip() in pnames and is_himbo(m[1]): yield m[1].strip(), "config"
        for rec in sorted((m2(ctx, "mods") / body["output_mod"]).glob(".modops-bodyslide-*.json")):
            if is_dict(val := read_json_or(rec, None)) and val.get("preset") in h_presets: yield val["preset"], "output-metadata"
        for wanted in himbo.get("preset_preferences", ["HIMBO"]):
            yield from ((n, "documented-default") for n in h_presets if n.casefold() == cf(wanted))
        yield from ((n, "first-himbo-preset") for n in h_presets)
    chosen, source = next(choices(), _QT108)
    wanted_groups = sorted({n for _, n in groups if is_himbo(n)})
    named = {cf(n) for n in gt(himbo, "groups")}
    if himbo.get("ksa_only") and not (wanted_groups := [n for n in wanted_groups if re.search(r"(?i)\bksa\b", n) or n.casefold() in named]): return {"status": "NOT_APPLICABLE", "reason": "HIMBO ships no KSA or named group"}
    return {"status": "UNRESOLVED", "reason": "no HIMBO preset or group in the source mods"} if not chosen or not wanted_groups else {"status": "OK",
        "preset": chosen, "groups": wanted_groups, "source": source, "source_mods": discovered}
def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    if not is_dict(himbo) or not himbo.get("enabled"): return {"status": "DISABLED"}
    picked = resolve_himbo(ctx, body, himbo)
    if picked["status"] != "OK": return {"status": "NOT_APPLICABLE" if picked["status"] == "NOT_APPLICABLE" else "UNVERIFIED", "reason": picked["reason"]}
    chosen = {k: picked[k] for k in _QT1}
    cfg = {**body, **chosen, "source_mods": picked["source_mods"], "merge_missing": True, "receipt": himbo.get("receipt", ".modops-bodyslide-additions-himbo.json")}
    try: res = run_bodyslide(ctx, cfg, execute=True, publish=True, runner=runner)
    except ValueError as exc: return _unverified(str(exc))
    return {**res, **chosen, "source": picked["source"]}
def grass_after_verify(ctx, scale, hooks, *, grass_precache, fingerprint):
    if not scale.get("grass_precache", False): return {"status": "DISABLED"}
    state = read_state(state_path := pf(ctx, "modops-grass-auto.json"))
    try: cur = grass_precache(ctx, execute=False).get("status")
    except Exception as exc:  # noqa: BLE001
        msg = _err(exc)
        return {"status": "SKIPPED", "reason": msg, "error": msg}
    if cur in GRASS_READY: return {"status": "CURRENT", "cache": cur}
    if cur not in _QT0: return {"status": "SKIPPED", "reason": str(cur)}
    budget = int(scale.get("grass_timeout_seconds", 10800))
    previous = state.get("status") if state.get("fingerprint") == fingerprint else None
    if previous == "FAILED" and int(g0(state, "budget_seconds")) >= budget: return {"status": "ALREADY_TRIED", "previous": "FAILED"}
    res = {"fingerprint": fingerprint, "budget_seconds": budget, **({"retry_of_done": cur} if previous == "DONE" else {})}
    try:
        guard(hooks, "grass precache", idle_wait_seconds=int(scale.get("grass_idle_wait_seconds", 1800)))
        res.update(status="DONE", cache=grass_precache(ctx, execute=True, timeout_seconds=budget).get("status"))
    except Exception as exc:  # noqa: BLE001
        res.update(status="FAILED", error=_err(exc))
        if not modops_rules.BLAMES_INPUTS.search(res["error"]): return res  # busy GPU, open MO2, locked file: not stored as tried, so the next go tries again
    write_state(state_path, res)
    return res
