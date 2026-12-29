import hashlib, json, os, re, struct, time, zlib
from pathlib import Path
from modops_shared import (
    ap, atomic_replace_bytes, cf, cf_end, cfeq, cfin, cfnin, enc_u, extcf, ga, gcf, geq, gl, gmap, gs, gseq,
    hash_file, is_dict, is_int, isd, isf, j0, jn, leq, lge, lgt, lle, llt, lne, load_consts, lz4_decompress_block,
    mk, mkdirs, ncf, ndict, nisd, nisf, nrm, nrx, nsw, nv, nx, read_json, read_json_dict, relp, rm_tree, scf, sk,
    strip_s, text_of, unlink_ok, vnin, write_json,
)
load_consts(globals(), "adopt_c")
class AdoptError(RuntimeError):
    def __init__(self, code, message="", detail=None):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.detail = code, detail or {}
def _abs(p): return Path(os.path.abspath(str(p)))
def _unescape_qsettings(val):
    s = strip_s(val)
    if m := _BYTEARRAY_RE.match(s): s = _HEX_ESC_RE.sub(lambda x: chr(int(x[1], 16)), m[1])
    return s.strip('"').replace("\\\\", "\\")
def parse_mo2_ini(ini_path):
    p, out, sec = _abs(ini_path), {}, ""
    if nisf(p): return out
    for ln in p.read_bytes().decode("utf-8-sig", "replace").splitlines():
        s = ln.strip()
        if not s or s.startswith(("#", ";")): continue
        if s.startswith("[") and s.endswith("]"): sec = scf(s[1:-1])
        elif "=" in s:
            k, _, v = s.partition("=")
            out.setdefault(sec, {})[scf(k)] = _unescape_qsettings(v)
    return out
def _resolve_mo2_dir(val, base_dir, default_sub):
    if not val: return _abs(base_dir / default_sub)
    raw = val.replace("%BASE_DIR%", str(base_dir)).replace("/", os.sep)
    return _abs(raw) if os.path.isabs(raw) else _abs(base_dir / raw)
def _inspect_mo2_dir(inst_dir, mode="portable"):
    root = _abs(inst_dir)
    ini = parse_mo2_ini(root / "ModOrganizer.ini")
    st, gen = gmap(ini, "settings"), gmap(ini, "general")
    raw_base = st.get("base_directory") or ""
    base = _abs(raw_base.replace("/", os.sep)) if raw_base else root
    mods, profs = _resolve_mo2_dir(st.get("mod_directory"), base, "mods"), _resolve_mo2_dir(st.get("profiles_directory"), base, "profiles")
    over, dls = _resolve_mo2_dir(st.get("overwrite_directory"), base, "overwrite"), _resolve_mo2_dir(st.get("download_directory"), base, "downloads")
    names = sorted(p.name for p in profs.iterdir() if isd(p) and not p.is_symlink()) if isd(profs) else []
    sel = gen.get("selected_profile") or st.get("selected_profile") or (names[0] if names else "")
    return mk('mo2_root base_dir mods_dir profiles_dir overwrite_dir downloads_dir selected_profile profiles game_path mode',
              str(root), str(base), str(mods), str(profs), str(over), str(dls), sel, names, gen.get("gamepath") or st.get("gamepath") or "", mode)
def discover_existing_mo2(*, mo2_path=None, candidates=None, local_appdata=None):
    if mo2_path:
        p = _abs(mo2_path)
        if not isf(p / "ModOrganizer.ini") and not isf(p / "ModOrganizer.exe"): raise AdoptError("MO2_NOT_FOUND", str(p))
        return _inspect_mo2_dir(p, mode="explicit")
    found, seen = [], set()
    def add(d, mode):
        ad = _abs(d)
        k = cf(ad)
        if k not in seen and isd(ad) and (isf(ad / "ModOrganizer.ini") or isf(ad / "ModOrganizer.exe")):
            seen.add(k)
            found.append(_inspect_mo2_dir(ad, mode=mode))
    for c in (candidates or ()): add(c, "portable")
    la = Path(local_appdata) if local_appdata is not None else Path(os.environ.get("LOCALAPPDATA") or "")
    if str(la) and isd(groot := la / "ModOrganizer"):
        for ch in sorted(groot.iterdir()):
            if isd(ch): add(ch, "global")
    if not found: raise AdoptError("NO_MO2_INSTANCE_FOUND", "no ModOrganizer.ini found; pass --mo2")
    if lgt(found, 1):
        raise AdoptError("MULTIPLE_MO2_INSTANCES", "multiple MO2 instances found; pass --mo2 explicitly", {"instances": [f["mo2_root"] for f in found]})
    return found[0]
def _fsync_copy_verified(src, dst):
    src, dst, h = _abs(src), _abs(dst), hashlib.sha256()
    mkdirs(dst.parent)
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    try:
        with open(src, "rb") as rf, open(tmp, "wb") as wf:
            while chunk := rf.read(1 << 20):
                h.update(chunk)
                wf.write(chunk)
            wf.flush()
            os.fsync(wf.fileno())
        os.replace(tmp, dst)
    except BaseException:
        unlink_ok(tmp)
        raise
    sha = h.hexdigest()
    if hash_file(dst) != sha: raise AdoptError("COPY_VERIFY_FAILED", f"SHA-256 mismatch copying {src} -> {dst}")
    return sha
def _xvol_move(src, dst):
    sha = _fsync_copy_verified(src, dst)
    os.unlink(src)
    return sha
def _read_wstr(buf, pos, end):
    if pos + 2 > end: raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated wstring length")
    ln = struct.unpack_from("<H", buf, pos)[0]
    pos += 2
    if pos + ln > end: raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated wstring payload")
    return buf[pos:pos + ln].decode("utf-8", "replace"), pos + ln
def parse_ess_masters(path_or_bytes):
    data = bytes(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray, memoryview)) else Path(path_or_bytes).read_bytes()
    if llt(data, 27) or data[:13] != b"TESV_SAVEGAME": raise AdoptError("ESS_MASTER_PARSE_FAILED", "missing TESV_SAVEGAME magic")
    header_size = struct.unpack_from("<I", data, 13)[0]
    header_end = 17 + header_size
    if header_size < 14 or header_end > len(data): raise AdoptError("ESS_MASTER_PARSE_FAILED", "invalid headerSize")
    save_ver = struct.unpack_from("<I", data, 17)[0]
    shot_w, shot_h, comp = struct.unpack_from("<IIH", data, header_end - 10)
    pos = header_end + (4 if save_ver >= 12 else 3) * shot_w * shot_h
    if shot_w > 16384 or shot_h > 16384 or pos > len(data): raise AdoptError("ESS_MASTER_PARSE_FAILED", "screenshot dimensions exceed file length")
    if comp == 0: body = data[pos:]
    elif comp in (1, 2):
        if pos + 8 > len(data): raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated compressed header")
        uncomp_len, comp_len = struct.unpack_from("<II", data, pos)
        payload = data[pos + 8:pos + 8 + comp_len]
        if comp_len == 0 or lne(payload, comp_len) or uncomp_len < 5: raise AdoptError("ESS_MASTER_PARSE_FAILED", "corrupt compressed block lengths")
        try:
            if comp == 1: body = zlib.decompress(payload)
            else:
                probe = lz4_decompress_block(payload, min(uncomp_len, 65536), exact=False)
                if llt(probe, 5): raise ValueError("truncated LZ4 plugin header")
                need_len = 5 + struct.unpack_from("<I", probe, 1)[0]
                body = probe if lge(probe, need_len) else lz4_decompress_block(payload, min(uncomp_len, need_len), exact=False)
        except Exception as exc: raise AdoptError("ESS_MASTER_PARSE_FAILED", f"decompression failed: {exc}") from None
    else: raise AdoptError("ESS_MASTER_PARSE_FAILED", f"unsupported compression type {comp}")
    if llt(body, 6): raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated plugin info header")
    form_ver, pinfo_end = body[0], 5 + struct.unpack_from("<I", body, 1)[0]
    if pinfo_end > len(body): raise AdoptError("ESS_MASTER_PARSE_FAILED", "pluginInfoSize exceeds decompressed buffer")
    cur, regular, light = 6, [], []
    for _ in range(body[5]):
        nm, cur = _read_wstr(body, cur, pinfo_end)
        regular.append(nm)
    if form_ver >= 78 and cur + 2 <= pinfo_end:
        lcount = struct.unpack_from("<H", body, cur)[0]
        cur += 2
        for _ in range(lcount):
            nm, cur = _read_wstr(body, cur, pinfo_end)
            light.append(nm)
    return mk('version form_version compression regular_masters light_masters all_masters', save_ver, form_ver, comp, regular, light, [*regular, *light])
def read_modlist_entries(modlist_path):
    p, headers, rows = _abs(modlist_path), [], []
    if nisf(p): return headers, rows
    for ln in p.read_bytes().decode("utf-8-sig", "replace").splitlines():
        if ln.startswith("#") or not ln.strip() or vnin(ln, 0, ("+", "-", "*")): headers.append(ln)
        else: ap(rows, ln[0], ln[1:])
    return headers, rows
def _read_plugins_txt(path):
    p, active, inactive = _abs(path), [], set()
    if nisf(p): return active, inactive
    for ln in p.read_bytes().decode("utf-8-sig", "replace").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"): continue
        if s.startswith("*"): active.append(s[1:].strip())
        else: inactive.add(s.casefold())
    return active, inactive
def _parse_meta_aliases(mod_dir):
    ini = parse_mo2_ini(Path(mod_dir, "meta.ini"))
    gen, inst = gmap(ini, "general"), gmap(ini, "installedfiles")
    mid = int(gen["modid"]) if str(gs(gen, "modid")).isdigit() and int(gen["modid"]) > 0 else None
    fid = int(gen["fileid"]) if str(gs(gen, "fileid")).isdigit() and int(gen["fileid"]) > 0 else None
    ifiles = sorted({(int(v), int(f)) for k, v in inst.items() if k.endswith("\\modid") and str(v).isdigit()
                     if str(f := gs(inst, f"{k.split('\\', 1)[0]}\\fileid")).isdigit()})
    if mid and fid and (mid, fid) not in ifiles: ifiles.insert(0, (mid, fid))
    return mk('modid fileid installed_files version', mid, fid, [list(x) for x in ifiles], gs(gen, "version"))
def _mod_plugins(mod_dir):
    d = _abs(mod_dir)
    return sorted(p.name for p in d.iterdir() if isf(p) and extcf(p) in _PLUGIN_EXTS) if isd(d) else []
def _is_esl_file(path):
    p = _abs(path)
    if cf_end(p.name, ".esl"): return True
    try:
        with open(p, "rb") as fh: hdr = fh.read(12)
        return leq(hdr, 12) and hdr[:4] == b"TES4" and bool(struct.unpack_from("<I", hdr, 8)[0] & 0x200)
    except OSError: return False
def check_plugin_slot_gate(active_plugins, plugin_paths=None, *, reserve_full=THEME14_RESERVE_FULL):
    pmap, full, light = {k.casefold(): Path(v) for k, v in (plugin_paths or {}).items()}, [], []
    for nm in dict.fromkeys(active_plugins):
        path = pmap.get(nm.casefold())
        (light if (cf_end(nm, ".esl") or (path is not None and _is_esl_file(path))) else full).append(nm)
    flim = max(0, FULL_SLOT_HARD - int(reserve_full))
    ok = lle(full, flim) and lle(light, LIGHT_SLOT_HARD)
    code = "OK" if ok else ("FULL_SLOT_LIMIT_EXCEEDED" if lgt(full, flim) else "LIGHT_SLOT_LIMIT_EXCEEDED")
    return mk('ok full full_limit full_hard reserve_full light light_limit code',
              ok, len(full), flim, FULL_SLOT_HARD, int(reserve_full), len(light), LIGHT_SLOT_HARD, code)
def _is_gen_overwrite(rel):
    low = rel.replace("\\", "/").casefold()
    return (low in GEN_OVERWRITE_FILES or bool(_NEMESIS_PEX_RE.match(low))
            or any(low.startswith(p) or os.path.basename(low).startswith(p) for p in GEN_OVERWRITE_PREFIXES))
def _is_ephemeral_overwrite(rel):
    low = rel.replace("\\", "/").casefold()
    return low.startswith("shadercache/") or low.endswith(".log")
def split_overwrite_for_adoption(mo2_base, target_profile_name, backup_root, *, ts=None):
    base, bdir, ts = _abs(mo2_base), _abs(backup_root), ts or time.strftime("%Y%m%d-%H%M%S")
    over, mods, profs = base / "overwrite", base / "mods", base / "profiles"
    user_mod, gen_mod, cache_dir = f"Adopted_Overwrite_User_{ts}", f"Adopted_Overwrite_Gen_{ts}", bdir / f"overwrite-cache-{ts}"
    moved_cache, moved_user, moved_gen, snap_modlists = [], [], [], []
    if isd(over):
        for dp, _, fns in os.walk(over):
            for fn in sorted(fns):
                src, rel = Path(dp, fn), relp(Path(dp, fn), over)
                dst, bucket = ((cache_dir / rel, moved_cache) if _is_ephemeral_overwrite(rel)
                               else (mods / gen_mod / rel, moved_gen) if _is_gen_overwrite(rel) else (mods / user_mod / rel, moved_user))
                bucket.append(mk('rel orig dest sha256', rel, str(src), str(dst), _xvol_move(src, dst)))
        for dp, dns, fns in os.walk(over, topdown=False):
            if Path(dp) != over and not dns and not fns:
                try: os.rmdir(dp)
                except OSError: pass
    if (moved_user or moved_gen) and isd(profs):
        snap_dir = bdir / f"adopt-modlists-{ts}"
        for pdir in sorted(profs.iterdir()):
            if nisd(pdir) or cfeq(pdir.name, cf(target_profile_name)) or nisf(ml := pdir / "modlist.txt"): continue
            bak = snap_dir / f"{pdir.name}.modlist.txt"
            snap_modlists.append(mk('profile orig backup sha256', pdir.name, str(ml), str(bak), _fsync_copy_verified(ml, bak)))
            raw = ml.read_bytes().decode("utf-8-sig", "replace")
            lines, nl = raw.splitlines(keepends=True), ("\r\n" if "\r\n" in raw else "\n")
            ins = ([f"+{gen_mod}{nl}"] if moved_gen else []) + ([f"+{user_mod}{nl}"] if moved_user else [])
            idx = 1 if lines and lines[0].startswith("#") else 0
            atomic_replace_bytes(ml, enc_u(j0([*lines[:idx], *ins, *lines[idx:]])))
    return mk('ts user_mod gen_mod cache_dir moved_cache moved_user moved_gen snapshotted_modlists',
              ts, user_mod if moved_user else None, gen_mod if moved_gen else None, str(cache_dir) if moved_cache else None,
              moved_cache, moved_user, moved_gen, snap_modlists)
def _read_profile_settings(profile_dir):
    ini = parse_mo2_ini(Path(profile_dir, "settings.ini"))
    st = gmap(ini, "settings") or gmap(ini, "general") or (next(iter(ini.values())) if ini else {})
    return mk('local_saves local_settings', cf(st.get("local_saves") or st.get("localsaves") or "false") == "true",
              cf(st.get("local_settings") or st.get("localsettings") or "false") == "true")
def _s_local_save_path(ini_dir):
    for name in ("SkyrimCustom.ini", "Skyrim.ini"):
        if val := gmap(parse_mo2_ini(Path(ini_dir, name)), "general").get("slocalsavepath"): return val.strip("\\/")
    return "Saves"
def _detect_root_enb(game_root, mods_dir=None, enabled_mods=()):
    root, enb_set = _abs(game_root), {x.casefold() for x in ENB_ROOT_NAMES}
    hits = [root / e.name for e in root.iterdir() if ncf(e) in enb_set] if isd(root) else []
    rb_hits = [rdir / e.name for m in (enabled_mods if mods_dir and isd(mods_dir) else ())
               if isd(rdir := _abs(mods_dir) / m / "root") for e in rdir.iterdir() if ncf(e) in enb_set]
    return sk(hits, str), sk(rb_hits, str)
def _stray_data_diff(game_root):
    data_dir = _abs(game_root) / "Data"
    if nisd(data_dir): return []
    vanilla = {x.casefold() for x in VANILLA_DATA_FILES}
    return [ch.name for ch in sk(data_dir.iterdir(), lambda p: ncf(p)) if ncf(ch) not in vanilla and nrm(_VANILLA_BSA_RE, ch.name)]
def run_four_point_gate(game_root, mods_dir, enabled_mods, *, save_pinned=(), active_plugins=(),
                        quarantine_root_enb=False, allow_dll_strip_clone=False, backup_root=None,
                        version_fn=None, skse_parser=None, ts=None):
    import modops_stability as st
    root, mdir, ts = _abs(game_root), _abs(mods_dir), ts or time.strftime("%Y%m%d-%H%M%S")
    exe = root / "SkyrimSE.exe"
    ver = (version_fn or __import__("modops").file_version)(exe) if isf(exe) or version_fn else "missing"
    if nsw(str(ver), "1.7.104"): raise AdoptError("RUNTIME_VERSION_MISMATCH", f"SkyrimSE.exe version {ver!r} != 1.7.104")
    root_enb, rb_enb = _detect_root_enb(root, mdir, enabled_mods)
    quarantined_enb, warnings = [], []
    if root_enb:
        if not quarantine_root_enb:
            raise AdoptError("ROOT_ENB_DETECTED", "ENB/injector files in game root; re-run with --quarantine-root-enb", {"files": [str(p) for p in root_enb]})
        qdir = _abs(backup_root or (mdir.parent / "Backups")) / f"adopt-root-enb-{ts}"
        files = [q for p in root_enb for q in ([p] if isf(p) else sorted(x for x in p.rglob("*") if isf(x)))]
        for f in files:
            rel = relp(f, root)
            quarantined_enb.append(mk('rel orig backup sha256', rel, str(f), str(dst := qdir / rel), _xvol_move(f, dst)))
        for p in root_enb:
            if isd(p): rm_tree(p)
        warnings.append("Original profile will run without ENB until `adopt --rollback` is executed.")
    parse_fn = skse_parser or st.parse_skse_version
    pinned_cf, blocklist = {cf(x) for x in save_pinned} | {cf(x) for x in active_plugins}, {x.casefold() for x in SKSE_BLOCKLIST}
    auto_disabled, hybrid_conflicts, stripped_clones, dll_rows = [], [], [], []
    for mod in enabled_mods:
        folder = mdir / mod
        if nisd(pdir := folder / "SKSE" / "Plugins"): continue
        bad_dlls = []
        for dll in sorted(pdir.glob("*.dll")):
            info = parse_fn(dll, runtime=(1, 7, 104, 0))
            blocked = cfin(dll.stem, blocklist)
            compat = (not blocked) and (info.get("compatible") is True or info.get("skse_exports_absent") is True)
            dll_rows.append(mk('mod dll status compatible reason', mod, dll.name, "BLOCKLISTED" if blocked else info.get("status", "UNKNOWN"),
                               compat, "blocklisted" if blocked else gs(info, "reason")))
            if not compat: bad_dlls.append(dll)
        if not bad_dlls: continue
        plugs = _mod_plugins(folder)
        pinned_hit = [p for p in plugs if cf(p) in pinned_cf]
        if not plugs or not pinned_hit: auto_disabled.append(mk('mod dlls', mod, [d.name for d in bad_dlls]))
        elif allow_dll_strip_clone:
            clone_name, clone_dir = f"DBW_NoDLL_{mod}", mdir / f"DBW_NoDLL_{mod}"
            rm_tree(clone_dir)
            bad_rels = {relp(d, folder).casefold() for d in bad_dlls}
            for dp, _, fns in os.walk(folder):
                for fn in fns:
                    if cfnin(rel := relp(src := Path(dp, fn), folder), bad_rels): _fsync_copy_verified(src, clone_dir / rel)
            stripped_clones.append(mk('orig_mod clone_mod stripped_dlls', mod, clone_name, [d.name for d in bad_dlls]))
        else: hybrid_conflicts.append(mk('mod dlls plugins', mod, [d.name for d in bad_dlls], pinned_hit))
    if hybrid_conflicts:
        raise AdoptError("HYBRID_DLL_PLUGIN_CONFLICT", "incompatible SKSE DLL bundled with active/save-pinned plugins; pass --allow-dll-strip-clone",
                         {"conflicts": hybrid_conflicts})
    return mk('runtime_version root_enb_quarantined root_builder_enb stray_data_files auto_disabled_dll_mods stripped_clones dll_audit warnings',
              str(ver), quarantined_enb, [str(p) for p in rb_enb], _stray_data_diff(root), auto_disabled, stripped_clones, dll_rows, warnings)
def effective_entries(ctx, catalogue_entries, *, original_profile_dir=None, mods_dir=None):
    orig = _abs(original_profile_dir) if original_profile_dir else None
    if orig is None and ga(ctx, "profile_dir"):
        doc = read_json_dict(Path(ctx.profile_dir, "modops-adopted.json"))
        if doc.get("source_profile_dir"): orig = _abs(doc["source_profile_dir"])
    if orig is None or nisf(orig / "modlist.txt"): return list(catalogue_entries)
    _, rows = read_modlist_entries(orig / "modlist.txt")
    disabled_set = {cf(nm) for pfx, nm in rows if pfx == "-"}
    _, inactive_plugins = _read_plugins_txt(orig / "plugins.txt")
    mdir = _abs(mods_dir or (Path(ctx.mo2, "mods") if ga(ctx, "mo2") else orig.parents[1] / "mods"))
    alias_by_id, folder_by_cf = {}, {}
    for pfx, nm in rows:
        if pfx != "+": continue
        folder_by_cf[cf(nm)] = nm
        meta = _parse_meta_aliases(mdir / nm)
        for pair in meta["installed_files"]: alias_by_id[tuple(pair)] = nm
        if meta["modid"] and meta["fileid"]: alias_by_id[(meta["modid"], meta["fileid"])] = nm
    out, matched = [], set()
    for e in catalogue_entries:
        if not is_dict(e): continue
        nm_cf = gcf(e, "name")
        pair = (e.get("modid"), e.get("fileid")) if is_int(e.get("modid")) and is_int(e.get("fileid")) else None
        if hit := folder_by_cf.get(nm_cf) or (alias_by_id.get(pair) if pair else None):
            matched.add(cf(hit))
            dp = sorted({*gl(e, "disabled_plugins"), *(p for p in gl(e, "plugins") if cf(p) in inactive_plugins)})
            out.append({**e, "adopted_immutable": True, "adopted_folder": hit, "disabled_plugins": dp})
        elif nm_cf in disabled_set: continue
    for pfx, nm in rows:
        if pfx == "+" and cf(nm) not in matched and isd(mdir / nm):
            plugs, meta = _mod_plugins(mdir / nm), _parse_meta_aliases(mdir / nm)
            out.append(mk('name kind enabled adopted_immutable adopted_folder plugins disabled_plugins modid fileid',
                          nm, "adopted", True, True, nm, plugs, [p for p in plugs if cf(p) in inactive_plugins], meta["modid"], meta["fileid"]))
    return out
def is_adopted_immutable(entry_or_name, ctx=None):
    if is_dict(entry_or_name):
        if entry_or_name.get("adopted_immutable") or geq(entry_or_name, "kind", "adopted"): return True
        name = text_of(entry_or_name.get("adopted_folder") or entry_or_name.get("name"))
    else: name = text_of(entry_or_name)
    if not name or ctx is None or not ga(ctx, "profile_dir"): return False
    return cfin(name, {cf(x) for x in gseq(read_json_dict(Path(ctx.profile_dir, "modops-adopted.json")), "immutable_mods")})
def route_adopted_tweak(ctx, rel_path, content):
    dst = _abs(Path(ctx.mo2, "mods", OVERLAY_MOD, rel_path))
    atomic_replace_bytes(dst, bytes(content) if isinstance(content, (bytes, bytearray)) else enc_u(str(content)), make_parents=True)
    return dst
def adopt_existing_mo2(*, mo2_path=None, source_profile=None, game_root=None, backup_root=None,
                       quarantine_root_enb=False, allow_dll_strip_clone=False, dry_run=False,
                       candidates=None, local_appdata=None, documents_dir=None, version_fn=None,
                       skse_parser=None, hydrate_fn=None, ts=None):
    import modops_bootstrap as boot
    ts = ts or time.strftime("%Y%m%d-%H%M%S")
    inst = discover_existing_mo2(mo2_path=mo2_path, candidates=candidates, local_appdata=local_appdata)
    base, mods_dir, profs_dir = _abs(inst["base_dir"]), _abs(inst["mods_dir"]), _abs(inst["profiles_dir"])
    src_name = source_profile or inst["selected_profile"]
    if not src_name or nisd(src_prof := profs_dir / src_name): raise AdoptError("PROFILE_NOT_FOUND", f"source profile {src_name!r} not found")
    dst_name, dst_prof = f"{src_name}-DBW", profs_dir / f"{src_name}-DBW"
    if nisd(groot := _abs(game_root or inst["game_path"])): raise AdoptError("GAME_ROOT_NOT_FOUND", str(groot))
    bdir = _abs(backup_root or (base.parent / "ModOps-Backups"))
    docs = Path(documents_dir) if documents_dir is not None else __import__("modops_win32").known_folder_documents()
    doc_ini_dir = docs / "My Games" / "Skyrim Special Edition"
    headers, mod_rows = read_modlist_entries(src_prof / "modlist.txt")
    enabled_mods = [nm for pfx, nm in mod_rows if pfx == "+"]
    active_plugins, inactive_plugins = _read_plugins_txt(src_prof / "plugins.txt")
    psets = _read_profile_settings(src_prof)
    src_saves = (src_prof / "saves") if psets["local_saves"] else (doc_ini_dir / _s_local_save_path(src_prof if psets["local_settings"] else doc_ini_dir))
    ess_files = sorted(src_saves.glob("*.ess")) if isd(src_saves) else []
    save_pinned, ess_reports, has_cloud = set(), [], any(boot.is_onedrive_cloud_placeholder(p) for p in ess_files)
    if not has_cloud:
        for ef in ess_files:
            parsed = parse_ess_masters(ef)
            save_pinned.update(parsed["all_masters"])
            ess_reports.append(mk('file masters compression', ef.name, len(parsed["all_masters"]), parsed["compression"]))
    plugin_paths = {p.casefold(): mods_dir / m / p for m in reversed(enabled_mods) for p in _mod_plugins(mods_dir / m)}
    if isd(groot / "Data"):
        for p in _mod_plugins(groot / "Data"): plugin_paths.setdefault(p.casefold(), groot / "Data" / p)
    slot_gate = check_plugin_slot_gate(active_plugins, plugin_paths)
    if nv(slot_gate, "ok"):
        msg = f"full {slot_gate['full']}/{slot_gate['full_limit']} light {slot_gate['light']}/{slot_gate['light_limit']}"
        raise AdoptError(slot_gate["code"], msg, slot_gate)
    if dry_run:
        return mk('schema dry_run source_profile target_profile instance enabled_count slot_gate save_pinned local_saves',
                  ADOPT_SCHEMA, True, src_name, dst_name, inst, len(enabled_mods), slot_gate, sorted(save_pinned), psets["local_saves"] or has_cloud)
    mkdirs(dst_prof)
    created_dirs, save_backup_dir, target_local_saves, hydration = [str(dst_prof)], bdir / f"adopt-saves-{ts}", psets["local_saves"], None
    if has_cloud:
        hydration, target_local_saves = boot.hydrate_onedrive_saves(src_saves, dst_prof / "saves", hydrate_fn=hydrate_fn), True
        for ef in sorted((dst_prof / "saves").glob("*.ess")):
            parsed = parse_ess_masters(ef)
            save_pinned.update(parsed["all_masters"])
            ess_reports.append(mk('file masters compression', ef.name, len(parsed["all_masters"]), parsed["compression"]))
    elif isd(src_saves):
        for sf in sorted(src_saves.iterdir()):
            if isf(sf) and extcf(sf) in (".ess", ".skse"):
                if psets["local_saves"]: _fsync_copy_verified(sf, dst_prof / "saves" / sf.name)
                _fsync_copy_verified(sf, save_backup_dir / sf.name)
    gate = run_four_point_gate(
        groot, mods_dir, enabled_mods, save_pinned=save_pinned, active_plugins=active_plugins,
        quarantine_root_enb=quarantine_root_enb, allow_dll_strip_clone=allow_dll_strip_clone,
        backup_root=bdir, version_fn=version_fn, skse_parser=skse_parser, ts=ts,
    )
    created_dirs += [str(mods_dir / cl["clone_mod"]) for cl in gate["stripped_clones"]]
    ov = split_overwrite_for_adoption(base, dst_name, bdir, ts=ts)
    created_dirs += [str(mods_dir / m) for m in (ov["user_mod"], ov["gen_mod"]) if m]
    ini_src = src_prof if psets["local_settings"] else doc_ini_dir
    for ini_name in ("skyrim.ini", "skyrimprefs.ini", "skyrimcustom.ini"):
        if cand := nx((p for p in (ini_src.iterdir() if isd(ini_src) else ()) if ncf(p) == ini_name and isf(p))):
            _fsync_copy_verified(cand, dst_prof / cand.name)
    atomic_replace_bytes(dst_prof / "settings.ini", enc_u(f"[Settings]\nlocal_saves={'true' if target_local_saves else 'false'}\nlocal_settings=true\n"))
    for fn in ("plugins.txt", "loadorder.txt"):
        if isf(src_prof / fn): _fsync_copy_verified(src_prof / fn, dst_prof / fn)
    dis_dlls = {cf(r["mod"]) for r in gate["auto_disabled_dll_mods"]}
    clone_map, dbw_rows = {cf(r["orig_mod"]): r["clone_mod"] for r in gate["stripped_clones"]}, []
    for pfx, nm in mod_rows:
        k = cf(nm)
        if pfx == "+" and k in dis_dlls: dbw_rows.append(f"-{nm}")
        elif pfx == "+" and k in clone_map: dbw_rows.extend((f"+{clone_map[k]}", f"-{nm}"))
        else: dbw_rows.append(f"{pfx}{nm}")
    if ov["user_mod"]:
        pos = next((i for i, r in enumerate(dbw_rows) if nrx(_T12_14_RE, r[1:])), len(dbw_rows))
        dbw_rows.insert(pos, f"+{ov['user_mod']}")
    if ov["gen_mod"]: dbw_rows.append(f"-{ov['gen_mod']}")
    atomic_replace_bytes(dst_prof / "modlist.txt", enc_u(jn([*(headers or ["# Generated by Dragon Break Workshop (adopted clone)"]), *dbw_rows]) + "\n"))
    aliases = {nm: _parse_meta_aliases(mods_dir / nm) for nm in enabled_mods if isd(mods_dir / nm)}
    rb_path = bdir / f"adopt-rollback-{ts}.json"
    write_json(rb_path, mk('schema ts source_profile target_profile mo2_base game_root snapshotted_modlists overwrite_moved root_enb_quarantined created_dirs',
                           ROLLBACK_SCHEMA, ts, src_name, dst_name, str(base), str(groot), ov["snapshotted_modlists"],
                           [*ov["moved_cache"], *ov["moved_user"], *ov["moved_gen"]], gate["root_enb_quarantined"], created_dirs), durable=True)
    write_json(dst_prof / ".modops-minimal-profile.json", mk('schema profile mode', "modops.minimal-profile.v1", dst_name, "adopted"), durable=True)
    adopted = mk('schema ts source_profile source_profile_dir target_profile target_profile_dir overlay_mod immutable_mods aliases '
                 'save_pinned inactive_plugins local_saves hydration ess_reports gate overwrite slot_gate rollback_manifest',
                 ADOPT_SCHEMA, ts, src_name, str(src_prof), dst_name, str(dst_prof), OVERLAY_MOD, sorted(enabled_mods), aliases,
                 sorted(save_pinned), sorted(inactive_plugins), target_local_saves, hydration, ess_reports, gate, ov, slot_gate, str(rb_path))
    write_json(dst_prof / "modops-adopted.json", adopted, durable=True)
    return adopted
def rollback_adoption(manifest_path):
    doc = read_json(mp := _abs(manifest_path))
    if ndict(doc) or geq(doc, "schema", ROLLBACK_SCHEMA) is False: raise AdoptError("INVALID_ROLLBACK_MANIFEST", str(mp))
    for k, fk in (("snapshotted_modlists", "backup"), ("overwrite_moved", "dest"), ("root_enb_quarantined", "backup")):
        for rec in gseq(doc, k):
            if hash_file(Path(rec[fk])) != rec["sha256"]: raise AdoptError("ROLLBACK_BACKUP_CORRUPT", rec[fk])
    r_ml, r_ov, r_enb, rm_d = [], [], [], []
    for k, fk, mv, out in (("snapshotted_modlists", "backup", False, r_ml),
                           ("overwrite_moved", "dest", True, r_ov), ("root_enb_quarantined", "backup", True, r_enb)):
        for rec in gseq(doc, k):
            if (_xvol_move if mv else _fsync_copy_verified)(rec[fk], rec["orig"]) != rec["sha256"]: raise AdoptError("ROLLBACK_VERIFY_FAILED", rec["orig"])
            out.append(rec["orig"])
    for d in gseq(doc, "created_dirs"):
        if isd(p := _abs(d)):
            rm_tree(p)
            rm_d.append(str(p))
    return mk('schema status restored_modlists restored_overwrite restored_enb removed_dirs',
              "modops.adopt-rollback-result.v1", "RESTORED", r_ml, r_ov, r_enb, rm_d)
def run_adopt_command(args):
    res = rollback_adoption(args.rollback) if ga(args, "rollback") else adopt_existing_mo2(
        mo2_path=ga(args, "mo2"), source_profile=ga(args, "source_profile"), game_root=ga(args, "game_root"),
        backup_root=ga(args, "backup_dir"), quarantine_root_enb=bool(ga(args, "quarantine_root_enb")),
        allow_dll_strip_clone=bool(ga(args, "allow_dll_strip_clone")), dry_run=bool(ga(args, "dry_run")),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    return 0
