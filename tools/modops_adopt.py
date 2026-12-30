import codecs
from modops_shared import use_shared, parse_ess_masters as _parse_ess_masters
use_shared(globals(), 'adopt_c')
class AdoptError(RuntimeError):
    def __init__(self, code, message="", detail=None):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.detail = detail or {}
def _abs(p): return Path(_op_abspath(str(p)))
def _io_path(p): return str(_win_long_path(p))
def _is_link_or_junction(p): return Path(p).is_symlink() or is_unsafe_reparse(p)
def _retry_io(fn, target):
    for i in range(5):
        if os.path.lexists(target):
            try:
                _chmod(target, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
        try:
            return fn()
        except FileNotFoundError:
            return
        except OSError as exc:
            if i == 4 or (nis(exc, PermissionError) and _X152(exc) not in _QT3003):
                raise
            time.sleep(0.05 * (i + 1))
def _unlink_win32(p): _retry_io(lambda: os.unlink(lp), lp := _io_path(p))
def _try_restore(recs):
    for rec in recs:
        try:
            _fsync_copy_verified(rec["backup"], rec["orig"])
        except BaseException:
            pass
def _unescape_qsettings(val):
    return dec_r(codecs.escape_decode(enc_u(m[1]))[0]) if (m := _BYTEARRAY_RE.match((s := strip_s(val)))) else _X534(s[1:-1].replace('\\"', '"')) if _X99(s) and _X533(s) and veq(s, -1, '"') else _X534(s)
def _read_lines(p): return dec_sr(p.read_bytes()).splitlines()
def _pos_int(v): return int(v) if str(v).isdigit() and int(v) > 0 else None
def parse_mo2_ini(ini_path):
    p = _abs(ini_path)
    out = {}
    sec = ""
    if nisf(p):
        return out
    for ln in _read_lines(p):
        if not (s := ln.strip()) or s.startswith(_QT3001):
            continue
        if _X535(s):
            sec = scf(s[1:-1])
        elif "=" in s:
            k, _, v = _X2(s)
            sdd(out, sec)[scf(k)] = _unescape_qsettings(v)
    return out
def _resolve_mo2_dir(val, base_dir, default_sub):
    return _abs(base_dir / default_sub) if not val else _abs(raw) if _op_isabs((raw := val.replace("%BASE_DIR%", str(base_dir)).replace("/",
        os.sep))) else _abs(base_dir / raw)
def _inspect_mo2_dir(inst_dir, mode='portable'):
    ini = parse_mo2_ini((root := _abs(inst_dir)) / 'ModOrganizer.ini')
    base = _resolve_mo2_dir(raw_base, root, '.') if (raw_base := gstr((st := _X536(ini)), 'base_directory')) else root
    mods, profs, over, dls = (_resolve_mo2_dir(st.get(k), base, sub) for k, sub in _ADOPT_DIRS)
    names = sorted((p.name for p in profs.iterdir() if isd(p) and (not _is_link_or_junction(p)))) if isd(profs) else []
    sel = _X537(gen := _X538(ini)) or _X537(st) or (names[0] if names else '')
    return mk('mo2_root base_dir mods_dir profiles_dir overwrite_dir downloads_dir selected_profile profiles game_path mode',
        *map(str, (root, base, mods, profs, over, dls)), sel, names, _X539(gen) or _X539(st) or '', mode)
def discover_existing_mo2(*, mo2_path=None, candidates=None, local_appdata=None):
    if mo2_path:
        _aerr(nisf((p := _abs(mo2_path)) / "ModOrganizer.ini") and nisf(p / "ModOrganizer.exe"), "MO2_NOT_FOUND", str(p))
        return _inspect_mo2_dir(p, mode="explicit")
    found = []
    seen = set()

    def add(d, mode):
        ad = _abs(d)
        if (k := cf(ad)) not in seen and isd(ad) and (isf(ad / "ModOrganizer.ini") or isf(ad / "ModOrganizer.exe")):
            seen.add(k)
            ap(found, _inspect_mo2_dir(ad, mode=mode))
    for c in candidates or ():
        add(c, "portable")
    if (la_s := strip_s((local_appdata if local_appdata is not None else env("LOCALAPPDATA")) or "")) and isd((groot := Path(la_s, "ModOrganizer"))):
        for ch in sdir(groot):
            if isd(ch) and (not _is_link_or_junction(ch)):
                add(ch, "global")
    if (with_ini := [f for f in found if isf(_X540(f["mo2_root"]))]):
        found = with_ini
    _aerr(not found, "NO_MO2_INSTANCE_FOUND", "no ModOrganizer.ini found; pass --mo2")
    _aerr(_X145(found), "MULTIPLE_MO2_INSTANCES", "multiple MO2 instances found; pass --mo2 explicitly", {"instances": plk(found, "mo2_root")})
    return found[0]
def _fsync_copy_verified(src, dst):
    src_p = _abs(src)
    dst_p = _abs(dst)
    h = _h256()
    mkdirs(Path(_io_path(dst_p.parent)))
    lp_src, lp_dst, lp_tmp = map(_io_path, (src_p, dst_p, dst_p.with_name('.{}.{}.tmp'.format(dst_p.name, _getpid()))))
    try:
        with open(lp_src, "rb") as rf, open(lp_tmp, "wb") as wf:
            while chunk := rf.read(1 << 20):
                h.update(chunk)
                wf.write(chunk)
            wf.flush()
            os.fsync(wf.fileno())
        _retry_io(lambda: os.replace(lp_tmp, lp_dst), lp_dst)
    except BaseException:
        unlink_ok(Path(lp_tmp))
        raise
    sha = h.hexdigest()
    _aerr(hash_file(lp_dst) != sha, "COPY_VERIFY_FAILED", 'SHA-256 mismatch copying {} -> {}'.format(src_p, dst_p))
    return sha
def _xvol_move(src, dst):
    sha = _fsync_copy_verified(src, dst)
    try: _unlink_win32(src)
    except BaseException:
        unlink_ok(Path(_io_path(dst)))
        raise
    return sha
def _walk_safe(root):
    if nisd(Path(_io_path((base_p := _abs(root))))) or _is_link_or_junction(_io_path(base_p)):
        return
    stk = [base_p]
    while stk:
        cur = stk.pop()
        dirs = []
        files = []
        with os.scandir(_io_path(cur)) as it:
            ents = sk(it, ag("name"))
        for e in ents:
            if _is_link_or_junction(_io_path((p := (cur / e.name)))):
                continue
            if isd_ns(e):
                ap(dirs, p)
            elif isf_ns(e):
                ap(files, p)
        yield from files
        stk.extend(reversed(dirs))
def _rmdir_tree(root, *, remove_files=True, remove_root=True):
    if not os.path.lexists((blp := _io_path((base_p := _abs(root))))):
        return
    if _is_link_or_junction(blp):
        if remove_root:
            try:
                os.rmdir(blp)
            except OSError:
                _unlink_win32(base_p)
        return
    if nisd(Path(blp)):
        return
    stk = [base_p]
    post = []
    while stk:
        cur = stk.pop()
        if remove_root or cur != base_p:
            ap(post, cur)
        with os.scandir(_io_path(cur)) as it:
            for e in it:
                if _is_link_or_junction((lp := _io_path((p := (cur / e.name))))):
                    if remove_files:
                        try:
                            os.rmdir(lp)
                        except OSError:
                            _unlink_win32(p)
                elif isd_ns(e):
                    ap(stk, p)
                elif remove_files:
                    _unlink_win32(p)
    for d in reversed(post):
        try:
            os.rmdir(_io_path(d))
        except OSError:
            pass
def _rm_dirs(dirs):
    for d in dirs: _rmdir_tree(d)
def _scan_ess(files, pinned, reports):
    for ef in files:
        if extcf(ef) != ".ess":
            continue
        pinned.update((parsed := parse_ess_masters(ef))["all_masters"])
        ap_d(reports, "file masters compression", ef.name, vl(parsed, "all_masters"), parsed["compression"])
def parse_ess_masters(path_or_bytes):
    try: r = _parse_ess_masters(path_or_bytes, strict_v12=False)
    except _E_OVSZ as exc: raise AdoptError("ESS_MASTER_PARSE_FAILED", str(exc)) from None
    return mk("version form_version compression regular_masters light_masters all_masters",
              r["version"], r["form_version"], r["compression"], r["regular_masters"], r["light_masters"], r["all_masters"])
def read_modlist_entries(modlist_path):
    p = _abs(modlist_path)
    headers = []
    rows = []
    if nisf(p): return headers, rows
    for ln in _read_lines(p):
        if _X488(ln) or not ln.strip() or _X524(ln, _QT2000): ap(headers, ln)
        else: ap(rows, ln[0], ln[1:])
    return headers, rows
def _read_plugins_txt(path):
    p = _abs(path)
    active = []
    inactive = set()
    if nisf(p):
        return (active, inactive)
    for ln in _read_lines(p):
        if not (s := ln.strip()) or _X488(s):
            continue
        if _X23(s):
            if (nm := s[1:].strip()):
                ap(active, nm)
        else:
            inactive.add(s.casefold())
    return (active, inactive)
def _parse_meta_aliases(mod_dir):
    gen = _X538(ini := parse_mo2_ini(Path(mod_dir, "meta.ini")))
    inst = gmap(ini, "installedfiles")
    mid = _pos_int(gs(gen, "modid"))
    fid = _pos_int(gs(gen, "fileid"))
    ifiles = sorted({(mv, fv) for k, v in inst.items() if k.endswith("\\modid") and (mv := _pos_int(v))
        and (fv := _pos_int(gs(inst, f"{k.split('\\', 1)[0]}\\fileid")))})
    if mid and (not fid) and ifiles and _X149(ifiles[0], mid):
        fid = _X164(ifiles)
    if mid and fid and ((mid, fid) not in ifiles):
        ifiles.insert(0, (mid, fid))
    return mk("modid fileid installed_files version", mid, fid, lmap(list, ifiles), _X129(gen))
def _mod_plugins(mod_dir):
    return sorted((p.name for p in d.iterdir() if isf(p) and extcf(p) in _PLUGIN_EXTS)) if isd((d := _abs(mod_dir))) else []
def _is_esl_file(path):
    if _X541((p := _abs(path)).name):
        return True
    try:
        with open(_io_path(p), 'rb') as fh:
            hdr = fh.read(12)
        return _X542(hdr) and hdr.startswith(b'TES4') and bool(_X508(hdr) & 512)
    except OSError:
        return False
def check_plugin_slot_gate(active_plugins, plugin_paths=None, *, reserve_full=THEME14_RESERVE_FULL):
    pmap = {k.casefold(): Path(v) for k, v in (plugin_paths or {}).items()}
    full = []
    light = []
    seen_cf = set()
    for raw in active_plugins:
        if not (nm := strip_s(raw)) or (k := nm.casefold()) in seen_cf:
            continue
        seen_cf.add(k)
        path = pmap.get(k)
        ap(light if _X541(nm) or (path is not None and _is_esl_file(path)) else full, nm)
    return mk('ok full full_limit full_hard reserve_full light light_limit code',
        (ok := (lle(full, (flim := max(0, FULL_SLOT_HARD - int(reserve_full)))) and lle(light, LIGHT_SLOT_HARD))), len(full), flim, FULL_SLOT_HARD,
        int(reserve_full), len(light), LIGHT_SLOT_HARD, 'OK' if ok else 'FULL_SLOT_LIMIT_EXCEEDED' if lgt(full, flim) else 'LIGHT_SLOT_LIMIT_EXCEEDED')
def _is_gen_overwrite(rel):
    return (low := sl(rel).casefold()) in GEN_OVERWRITE_FILES or bool(_NEMESIS_PEX_RE.match(low)) or any((low.startswith(p)
        or _op_basename(low).startswith(p) for p in GEN_OVERWRITE_PREFIXES))
def _is_ephemeral_overwrite(rel):
    return (low := sl(rel).casefold()).startswith("shadercache/") or low.endswith(".log")
def split_overwrite_for_adoption(mo2_base, target_profile_name, backup_root, *, ts=None, overwrite_dir=None, mods_dir=None, profiles_dir=None,
    pinned_plugins=None):
    base = _abs(mo2_base)
    bdir = _abs(backup_root)
    ts = ts or time.strftime('%Y%m%d-%H%M%S')
    inst = _inspect_mo2_dir(base) if None in (overwrite_dir, mods_dir, profiles_dir) and isf(base / 'ModOrganizer.ini') else {}

    def pick(v, k, sub):
        return _abs(v or inst.get(k) or base / sub)
    over = pick(overwrite_dir, 'overwrite_dir', 'overwrite')
    mods = pick(mods_dir, 'mods_dir', 'mods')
    profs = pick(profiles_dir, 'profiles_dir', 'profiles')
    user_mod = f'Adopted_Overwrite_User_{ts}'
    gen_mod = f'Adopted_Overwrite_Gen_{ts}'
    cache_dir = bdir / f'overwrite-cache-{ts}'
    ov_bak = bdir / f'adopt-overwrite-{ts}'
    pinned_cf = {cf(p) for p in pinned_plugins or () if p}
    moved_cache = []
    moved_user = []
    moved_gen = []
    snap_modlists = []
    srcs = []
    unlinked = []
    snap_dir = bdir / f'adopt-modlists-{ts}'
    try:
        if isd(over) and (not _is_link_or_junction(over)):
            for src in _walk_safe(over):
                is_gen = _is_gen_overwrite((rel := relp(src, over))) and cfnin(_op_basename(rel), pinned_cf)
                dst, bucket = (cache_dir / rel, moved_cache) if _is_ephemeral_overwrite(rel) else (mods / gen_mod / rel,
    moved_gen) if is_gen else (mods / user_mod / rel, moved_user)
                bak_f = ov_bak / rel
                sha = _fsync_copy_verified(src, dst)
                _aerr(_fsync_copy_verified(src, bak_f) != sha, 'COPY_VERIFY_FAILED', str(bak_f))
                ap_d(bucket, 'rel orig dest backup sha256', rel, str(src), str(dst), str(bak_f), sha)
                ap(srcs, src, bak_f, sha)
        if (moved_user or moved_gen) and isd(profs):
            for pdir in sdir(profs):
                if nisd(pdir) or _is_link_or_junction(pdir) or cfeq(pdir.name, target_profile_name) or nisf((ml := (pdir / 'modlist.txt'))):
                    continue
                ap_d(snap_modlists, 'profile orig backup sha256', pdir.name, str(ml), str((bak := (snap_dir / f'{pdir.name}.modlist.txt'))),
    _fsync_copy_verified(ml, bak))
                lines = slines((raw := dec_sr(ml.read_bytes())))
                nl = '\r\n' if '\r\n' in raw else '\n'
                if (idx := (1 if lines and _X488(lines[0]) else 0)) and new(lines[idx - 1], _QT4012):
                    lines[idx - 1] += nl
                atomic_replace_bytes(ml, enc_u(j0([*lines[:idx], *(['+{}{}'.format(gen_mod, nl)] if moved_gen else []) + (['+{}{}'.format(user_mod, nl)]
    if moved_user else []), *lines[idx:]])))
        for src, bak_f, sha in srcs:
            _unlink_win32(src)
            ap_d(unlinked, 'orig backup sha256', str(src), str(bak_f), sha)
    except BaseException:
        _try_restore(unlinked)
        _try_restore(snap_modlists)
        if all((isf(Path((lp := _io_path(r['orig'])))) and hash_file(lp) == r['sha256'] for r in (*unlinked, *snap_modlists))):
            _rm_dirs((mods / user_mod, mods / gen_mod, cache_dir, ov_bak, snap_dir))
        raise
    _rmdir_tree(over, remove_files=False, remove_root=False)
    return mk('ts user_mod gen_mod cache_dir moved_cache moved_user moved_gen snapshotted_modlists', ts, user_mod if moved_user else None, gen_mod
    if moved_gen else None, str(cache_dir) if moved_cache else None, moved_cache, moved_user, moved_gen, snap_modlists)
def _read_profile_settings(profile_dir):
    st = {**(next(iter(ini.values())) if (ini := parse_mo2_ini(Path(profile_dir, "settings.ini"))) else {}), **_X536(ini),
        **_X538(ini)}

    def fg(a, b):
        return cf(gor2(st, a, b) or "false") == "true"
    return {"local_saves": fg("local_saves", "localsaves"), "local_settings": fg("local_settings", "localsettings")}
def _write_profile_settings(src_ini, dst_ini, local_saves):
    lines = _read_lines(src_ini) if isf(src_ini) else []
    out = []
    sec = ''
    seen = set()
    has_sec = False
    req = (('local_saves', 'true' if local_saves else 'false'), _QT4011, _QT4010)

    def _flush():
        out.extend(('{}={}'.format(k, v) for k, v in req if cfnin(k, seen)))
    for ln in lines:
        if _X535(s := ln.strip()):
            if sec in _ADOPT_SET_SECS:
                _flush()
            if (sec := scf(s[1:-1])) in _ADOPT_SET_SECS:
                has_sec = True
                seen = set()
        elif sec in _ADOPT_SET_SECS and '=' in s and nsw(s, _QT4009) and ((idx := _ADOPT_SET_KEYS.get(scf(_X2(s)[0]))) is not None):
            if cfin((hit := req[idx])[0], seen):
                continue
            seen.add(_X84(hit))
            ln = '{}={}'.format(hit[0], hit[1])
        ap(out, ln)
    if sec in _ADOPT_SET_SECS:
        _flush()
    elif not has_sec:
        out.extend(['[General]', *('{}={}'.format(k, v) for k, v in req)])
    atomic_replace_bytes(dst_ini, enc_u(jnl(out)))
def _s_local_save_path(ini_dir):
    for name in _QT4008:
        if val := g2(parse_mo2_ini(Path(ini_dir, name)), "general", "slocalsavepath"): return val.strip("\\/")
    return "Saves"
def _detect_root_enb(game_root, mods_dir=None, enabled_mods=()):
    root = _abs(game_root)
    enb_set = cfs(ENB_ROOT_NAMES)
    hits = [root / e.name for e in root.iterdir() if ncf(e) in enb_set] if isd(root) else []
    rb_hits = [rdir / e.name for m in (enabled_mods if mods_dir and isd(mods_dir) else ())
               if isd(rdir := Path(_abs(mods_dir), m, "root")) for e in rdir.iterdir() if ncf(e) in enb_set]
    return sk(hits, str), sk(rb_hits, str)
def _stray_data_diff(game_root):
    if nisd((data_dir := _abs(game_root) / "Data")): return []
    vanilla = cfs(VANILLA_DATA_FILES)
    return [ch.name for ch in sk(data_dir.iterdir(), lambda p: ncf(p)) if ncf(ch) not in vanilla and nrm(_VANILLA_BSA_RE, ch.name)]
def run_four_point_gate(game_root, mods_dir, enabled_mods, *, save_pinned=(), active_plugins=(), quarantine_root_enb=False, allow_dll_strip_clone=False,
    backup_root=None, version_fn=None, skse_parser=None, ts=None, dry_run=False, clone_prefix=None):
    import modops_stability as st
    root = _abs(game_root)
    mdir = _abs(mods_dir)
    ts = ts or time.strftime('%Y%m%d-%H%M%S')
    _aerr(nsw(str((ver := ((version_fn or __import__('modops').file_version)(exe) if isf((exe := (root / 'SkyrimSE.exe'))) or version_fn else 'missing'))),
    '1.7.104'), 'RUNTIME_VERSION_MISMATCH', f'SkyrimSE.exe version {ver!r} != 1.7.104')
    root_enb, rb_enb = _detect_root_enb(root, mdir, enabled_mods)
    if root_enb:
        _aerr(not quarantine_root_enb, 'ROOT_ENB_DETECTED', 'ENB/injector files in game root; re-run with --quarantine-root-enb', {'files': lmap(str, root_enb)})
        for p in root_enb:
            _aerr(_is_link_or_junction(p), 'ROOT_ENB_JUNCTION_UNSUPPORTED', str(p))
            if isd(p):
                for dp, dns, fns in os.walk(p):
                    if (bad := nx((q for nm in (*dns, *fns) if _is_link_or_junction((q := Path(dp, nm)))))):
                        raise AdoptError('ROOT_ENB_JUNCTION_UNSUPPORTED', str(bad))
    parse_fn = skse_parser or st.parse_skse_version
    pinned_cf = smap(cf, (*save_pinned, *active_plugins))
    blocklist = cfs(SKSE_BLOCKLIST)
    auto_disabled = []
    hybrid_conflicts = []
    clone_plan = []
    dll_rows = []
    winning_compat = set()
    cpfx = nn(clone_prefix, 'DBW_NoDLL_')
    for mod in enabled_mods:
        if nisd((pdir := ((folder := (mdir / mod)) / 'SKSE/Plugins'))):
            continue
        bad_dlls = []
        good_dlls = []
        for dll in sorted(_X353(pdir)):
            if (dk := ncf(dll)) in winning_compat:
                ap_d(dll_rows, 'mod dll status compatible reason', mod, dll.name, 'SHADOWED_COMPAT', True, 'shadowed by higher-priority 1.7.104 DLL')
                continue
            info = parse_fn(dll, runtime=_QT2001)
            compat = not (blocked := cfin(dll.stem, blocklist)) and (gis(info, 'compatible') or gis(info, 'skse_exports_absent'))
            ap_d(dll_rows, 'mod dll status compatible reason', mod, dll.name, 'BLOCKLISTED' if blocked else info.get('status', 'UNKNOWN'), compat,
    'blocklisted' if blocked else _X543(info))
            if compat:
                ap(good_dlls, dk)
            else:
                ap(bad_dlls, dll)
        if not bad_dlls:
            winning_compat.update(good_dlls)
            continue
        pinned_hit = cf_keep((plugs := _mod_plugins(folder)), pinned_cf)
        if not (plugs and pinned_hit):
            ap_d(auto_disabled, 'mod dlls', mod, names(bad_dlls))
        elif allow_dll_strip_clone:
            winning_compat.update(good_dlls)
            clone_name = '{}{}'.format(cpfx, mod)
            clone_dir = mdir / clone_name
            bad_rels = {relp(d, folder).casefold() for d in bad_dlls}
            files_to_copy = []
            for src in _walk_safe(folder):
                if cfnin((rel := relp(src, folder)), bad_rels):
                    dst = clone_dir / rel
                    _aerr(_X528(str(dst)) or lgt(str(dst.parent), 247), 'CLONE_PATH_TOO_LONG', str(dst))
                    ap(files_to_copy, src, dst)
            ap(clone_plan, mod, clone_name, clone_dir, bad_dlls, files_to_copy)
        else:
            ap_d(hybrid_conflicts, 'mod dlls plugins', mod, names(bad_dlls), pinned_hit)
    _aerr(hybrid_conflicts, 'HYBRID_DLL_PLUGIN_CONFLICT', 'incompatible SKSE DLL bundled with active/save-pinned plugins; pass --allow-dll-strip-clone', {'conflicts': hybrid_conflicts})
    quarantined_enb = []
    stripped_clones = []
    warnings = []
    if not dry_run:
        created_clones = []
        try:
            if root_enb:
                qdir = _abs(backup_root or mdir.with_name('Backups')) / f'adopt-root-enb-{ts}'
                for f in [q for p in root_enb for q in ([p] if isf(p) else sorted(filter(isf, grglob(p))))]:
                    rel = relp(f, root)
                    ap_d(quarantined_enb, 'rel orig backup sha256', rel, str(f), str((dst := (qdir / rel))), _xvol_move(f, dst))
                _rm_dirs(root_enb)
                ap(warnings, 'Original profile will run without ENB until `adopt --rollback` is executed.')
            for mod, clone_name, clone_dir, bad_dlls, files_to_copy in clone_plan:
                rm_tree(clone_dir)
                ap(created_clones, clone_dir)
                for src, dst in files_to_copy:
                    _fsync_copy_verified(src, dst)
                ap_d(stripped_clones, 'orig_mod clone_mod stripped_dlls', mod, clone_name, names(bad_dlls))
        except BaseException:
            _try_restore(quarantined_enb)
            _rm_dirs(created_clones)
            raise
    return mk('runtime_version root_enb_quarantined root_builder_enb stray_data_files auto_disabled_dll_mods stripped_clones dll_audit warnings', str(ver),
    quarantined_enb, lmap(str, rb_enb), _stray_data_diff(root), auto_disabled, stripped_clones, dll_rows, warnings)
def _valid_pair(mid, fid):
    return (mid, fid) if is_int(mid) and is_int(fid) and mid > 0 and fid > 0 else None
def _index_pairs(mdir, folder_name, target, val=None):
    if nisd(mdir / folder_name): return
    meta = _parse_meta_aliases(mdir / folder_name)
    for pair in ([q for x in meta["installed_files"] if _X286(x) and (q := _valid_pair(x[0], x[1]))]
             + ([q] if (q := _valid_pair(meta['modid'], meta["fileid"])) else [])):
        if isinstance(target, set): target.add(pair)
        else: target[pair] = val or folder_name
def effective_entries(ctx, catalogue_entries, *, original_profile_dir=None, mods_dir=None):
    doc = read_json_dict(_X461(ctx)) if _X52(ctx) else {}
    if (orig := (_abs(original_profile_dir) if original_profile_dir else _abs(doc['source_profile_dir']) if _X544(doc) else None)) is None or nisf(orig / 'modlist.txt'):
        return list(catalogue_entries)
    pdir = pf(ctx) if doc and _X52(ctx) else None

    def pick_f(fn):
        return pdir / fn if pdir and isf(pdir / fn) else orig / fn
    mdir = _abs(mods_dir or _X545(doc) or (_X432(ctx) if _X134(ctx) else orig.parents[1] / 'mods'))
    _, orig_rows = read_modlist_entries(orig / 'modlist.txt')
    gate = gmap(doc, 'gate')
    auto_dis = {cf(x['mod']) for x in gseq(gate, 'auto_disabled_dll_mods') if _X245(x)}
    clones = {cf(c['orig_mod']): gv(c, 'orig_mod clone_mod') for c in gseq(gate, 'stripped_clones') if og(c, 'orig_mod') and c.get('clone_mod')
        and isd(mdir / c['clone_mod'])}
    imm_cf = ({cf(x) for x in _X546(doc) if x} if doc and 'immutable_mods' in doc else {cf(nm) for pfx,
        nm in orig_rows if pfx == '+'}) | {cf(cm) for _, cm in clones.values()}
    scope = {cf(nm) for pfx, nm in orig_rows if pfx in _QT3002} | {cf(cm) for _, cm in clones.values()} | imm_cf
    if pdir and isf(pdir / 'modlist.txt'):
        rows = [(pfx, nm) for pfx, nm in read_modlist_entries(pdir / 'modlist.txt')[1] if cfin(nm, scope)]
    else:
        rows = []
        for pfx, nm in orig_rows:
            k = cf(nm)
            if pfx == '+' and k in auto_dis:
                ap(rows, '-', nm)
            elif pfx == '+' and k in clones:
                rows.extend([('+', sub2(clones, k, 1)), ('-', nm)])
            else:
                ap(rows, pfx, nm)
    active_plugs, inactive_plugins = _read_plugins_txt(pick_f('plugins.txt'))
    active_cf = smap(cf, active_plugs)
    act_rank = {cf(p): i for i, p in enumerate(active_plugs)}

    def _ord_plugs(disk_plugs, pref=(), mod_dir=None):
        dmap = {cf(p): p for p in disk_plugs}
        if not disk_plugs and mod_dir is not None and not any(mod_dir.iterdir()):
            for p in pref: dmap.setdefault(cf(p), p)
        pr = {cf(p): i for i, p in enumerate(pref)}
        return sorted(dmap.values(), key=lambda p: (act_rank.get(cf(p), 10 ** 9),
            0 if cf_end(p, '.esm') else 1 if _X541(p) else 2, pr.get(cf(p), 10 ** 9), cf(p)))
    alias_by_id = {}
    folder_by_cf = {}
    disabled_set = set()
    disabled_pairs = set()
    for pfx, nm in rows:
        k = cf(nm)
        if pfx == '-' and k not in auto_dis and (k not in clones):
            disabled_set.add(k)
            _index_pairs(mdir, nm, disabled_pairs)
        elif pfx == '+' and isd(mdir / nm) and (k in imm_cf):
            folder_by_cf[k] = nm
            _index_pairs(mdir, nm, alias_by_id)
    for orig_k, (orig_nm, cl_nm) in clones.items():
        if cfin(cl_nm, folder_by_cf):
            folder_by_cf[orig_k] = cl_nm
            _index_pairs(mdir, orig_nm, alias_by_id, cl_nm)
    out = []
    matched = set()
    direct_cf = {_X45(e) for e in catalogue_entries if is_dict(e) and _X45(e) in folder_by_cf}
    for e in catalogue_entries:
        if ndict(e):
            continue
        nm_cf = _X45(e)
        pair = _valid_pair(gmid(e), gfid(e))
        alias_hit = alias_by_id.get(pair) if pair else None
        if (hit := folder_by_cf.get(nm_cf) or (alias_hit if alias_hit and cfnin(alias_hit, matched | direct_cf) else None)):
            matched.add(cf(hit))
            plugs = _ord_plugs(_mod_plugins(mdir / hit), (pref_l := _X101(e)), mdir / hit)
            pref_cf, cat_dp_cf = smap(cf, pref_l), smap(cf, gl(e, 'disabled_plugins'))
            dp_cf = ({cf(p) for p in plugs if cfnin(p, active_cf) and (cfin(p, inactive_plugins) or cfin(p, cat_dp_cf) or cfnin(p, pref_cf))}
                if active_cf else cat_dp_cf | inactive_plugins)
            ap(out, mku(e, 'enabled adopted_immutable adopted_folder plugins disabled_plugins', True, True, hit, plugs, cf_keep(plugs, dp_cf)))
        elif nm_cf in disabled_set or (pair and pair in disabled_pairs):
            continue
        else:
            ap(out, e)
    for pfx, nm in rows:
        if pfx == '+' and cfin(nm, imm_cf) and cfnin(nm, matched) and isd(mdir / nm) and (not cfeq(nm, OVERLAY_MOD)) and nsw(cf(nm), 'dbw_vram_optimized_'):
            plugs = _ord_plugs(_mod_plugins(mdir / nm))
            meta = _parse_meta_aliases(mdir / nm)
            dp_cf = {cf(p) for p in plugs if cfnin(p, active_cf)} if active_cf else inactive_plugins
            ap_d(out, 'name kind enabled adopted_immutable adopted_folder plugins disabled_plugins modid fileid', nm, 'adopted', True, True, nm, plugs,
                cf_keep(plugs, dp_cf), meta['modid'], meta['fileid'])
    return out
def is_adopted_immutable(entry_or_name, ctx=None):
    pair = None
    if is_dict(entry_or_name):
        if gor(entry_or_name, 'adopted_immutable', geq(entry_or_name, 'kind', 'adopted')):
            return True
        name = text_of(gor2(entry_or_name, 'adopted_folder', 'name'))
        pair = _valid_pair(gmid(entry_or_name), gfid(entry_or_name))
    else:
        name = text_of(entry_or_name)
    if not (name or pair) or ctx is None or (not _X52(ctx)):
        return False
    doc = read_json_dict(_X461(ctx))
    if name and cfin(name, smap(cf, _X546(doc))):
        return True
    if pair:
        for meta in gmap(doc, 'aliases').values():
            if is_dict(meta) and ((gmid(meta), gfid(meta)) == pair or any((tuple(x) == pair for x in gseq(meta, 'installed_files')))):
                return True
    return False
def _aerr(cond, code, msg, detail=None):
    if cond: raise AdoptError(code, msg, detail)
def _ts(ts): return ts or time.strftime('%Y%m%d-%H%M%S')
def _mods_roots(ctx):
    out, doc = [], read_json_dict(_X461(ctx)) if _X52(ctx) else {}
    for cand in (_X545(doc), (Path(s).parents[1] / 'mods') if (s := _X544(doc)) else None, _X432(ctx) if _X134(ctx) else None):
        if cand:
            for p in (_abs(cand), Path(os.path.realpath(str(cand)))):
                if all(scf(str(p)) != scf(str(x)) for x in out): ap(out, p)
    return out
def _mods_p(ctx): return rs[0] if (rs := _mods_roots(ctx)) else _abs(_X432(ctx))
def _to_b(content): return bytes(content) if isinstance(content, _T_BA) else enc_u(str(content))
def _ensure_overlay_enabled(ctx):
    if not _X52(ctx) or nisf((ml := _X293(ctx))): return
    lines, tgt = _read_lines(ml), cf(OVERLAY_MOD)
    _top = lambda ls: next((i for i, ln in enumerate(ls) if ln.strip() and _X292(ln)), len(ls))
    if (hits := [i for i, ln in enumerate(lines) if ln[:1] in '+-' and cf(ln[1:]) == tgt]) == [(t0 := _top(lines))] and _X268(lines[t0]): return
    if hits:
        lines = [ln for i, ln in enumerate(lines) if i not in set(hits)]
        t0 = _top(lines)
    lines.insert(t0, '+' + OVERLAY_MOD)
    atomic_replace_bytes(ml, enc_u(jnl(lines)))
def mod_rel_of(ctx, target_path):
    if not target_path: return (None, None)
    tp_cands, fb = (Path(os.path.realpath(str(target_path))), _abs(target_path)), None
    for root in _mods_roots(ctx):
        for tp in tp_cands:
            if _X99(parts := try_or(lambda r=root, t=tp: t.relative_to(r).parts, (), ValueError)):
                hit = (parts[0], '/'.join(parts[1:]))
                if is_adopted_immutable(parts[0], ctx): return hit
                if fb is None: fb = hit
    return fb or (None, None)
def _imm_rel(ctx, target_path, mod_name=None):
    disk_mod, rel = mod_rel_of(ctx, target_path) if target_path else (None, None)
    if not ((disk_mod and is_adopted_immutable(disk_mod, ctx)) or (mod_name and is_adopted_immutable(mod_name, ctx))):
        return None
    if rel is None and mod_name and target_path:
        parts = try_or(lambda: _abs(target_path).relative_to(_abs(_mods_p(ctx) / mod_name)).parts, (), ValueError)
        rel = '/'.join(parts) if parts else None
    _aerr(not rel or rel in ('', '.') or '..' in Path(rel).parts, 'INVALID_OVERLAY_PATH', str(rel or target_path))
    return rel
def resolve_write_target(ctx, target_path, mod_name=None):
    return (_abs(_mods_p(ctx) / OVERLAY_MOD / rel), True) if (rel := _imm_rel(ctx, target_path, mod_name)) is not None else (Path(target_path), False)
def snap_targets(ctx, paths):
    rows = [resolve_write_target(ctx, p) for p in paths]
    snap_t = _X522(rows) + ([_X293(ctx)] if any(plki(rows, 1)) and isf(_X293(ctx)) else [])
    return (snap_t, {str(p): exi(p) for p in snap_t})
def cleanup_new(existed):
    for p_s, ex0 in existed.items():
        if not ex0: unlink_ok(Path(p_s))
def route_adopted_tweak(ctx, rel_path, content):
    rel = Path((raw_s := sl(str(rel_path)).strip()))
    _aerr(not raw_s or rel.is_absolute() or bool(rel.drive) or '..' in rel.parts or cfeq(_X547(raw_s), 'meta.ini')
          or cf_start(_X547(raw_s), '.modops-') or (ov_root := _abs(_mods_p(ctx) / OVERLAY_MOD)) not in (dst := _abs(ov_root / rel)).parents,
          "INVALID_OVERLAY_PATH", str(rel_path))
    arb_p(dst, _to_b(content))
    _ensure_overlay_enabled(ctx)
    return dst
def write_or_route(ctx, mod_name, target_path, content):
    if (rel := _imm_rel(ctx, target_path, mod_name)) is not None:
        return route_adopted_tweak(ctx, rel, content)
    arb_p(target_path, _to_b(content))
    return Path(target_path)
def adopt_existing_mo2(*, mo2_path=None, source_profile=None, game_root=None, backup_root=None, quarantine_root_enb=False, allow_dll_strip_clone=False,
    dry_run=False, candidates=None, local_appdata=None, documents_dir=None, ini_dir=None, version_fn=None, skse_parser=None, hydrate_fn=None, ts=None):
    import modops_bootstrap as boot
    ts = _ts(ts)
    base, mods_dir, profs_dir, over_dir = map(_abs, gv((inst := discover_existing_mo2(mo2_path=mo2_path, candidates=candidates,
        local_appdata=local_appdata)), 'base_dir mods_dir profiles_dir overwrite_dir'))
    _aerr(not (src_name := source_profile or inst['selected_profile']) or nisd(src_prof := profs_dir / src_name),
          'PROFILE_NOT_FOUND', f'source profile {src_name!r} not found')
    _aerr(cf_end(src_name, '-dbw') or isf(src_prof / 'modops-adopted.json'), 'ALREADY_ADOPTED_PROFILE', src_name)
    _aerr(isd(dst_prof := profs_dir / (dst_name := f'{src_name}-DBW')), 'TARGET_PROFILE_EXISTS', dst_name)
    _aerr(not (raw_groot := game_root or inst.get('game_path')) or nisd(groot := _abs(raw_groot)), 'GAME_ROOT_NOT_FOUND', text_of(raw_groot))
    bdir = _abs(backup_root or _X36(base))
    docs = Path(documents_dir) if documents_dir is not None else __import__('modops_win32').known_folder_documents()
    doc_ini_dir = Path(ini_dir or env('MODOPS_INI_DIR') or docs / 'My Games/Skyrim Special Edition')
    headers, mod_rows = read_modlist_entries(src_prof / 'modlist.txt')
    enabled_mods = [nm for pfx, nm in mod_rows if pfx == '+']
    active_plugins, inactive_plugins = _read_plugins_txt(src_prof / 'plugins.txt')
    def _saves(d): return [p for p in sdir(d) if isf(p) and extcf(p) in _ADOPT_SAVE_EXTS] if isd(d) else []
    src_saves = src_prof / 'saves' if (_v1 := (psets := _read_profile_settings(src_prof))['local_saves']) else doc_ini_dir / _s_local_save_path(
        src_prof if psets['local_settings'] else doc_ini_dir)
    save_files = _saves(src_saves)
    save_pinned = set()
    ess_reports = []
    if not (has_cloud := amap(boot.is_onedrive_cloud_placeholder, save_files)): _scan_ess(save_files, save_pinned, ess_reports)
    (plugin_paths := {p.casefold(): mods_dir / m / p for m in reversed(enabled_mods) for p in _mod_plugins(mods_dir / m)}).update(
        {p.casefold(): over_dir / p for p in _mod_plugins(over_dir)})
    for p in _mod_plugins(groot / 'Data'): plugin_paths.setdefault(p.casefold(), _X548(groot, p))
    _aerr(nv((slot_gate := check_plugin_slot_gate(active_plugins, plugin_paths)), 'ok'), slot_gate['code'], 'full {}/{} light {}/{}'.format(*gv(slot_gate, 'full full_limit light light_limit')), slot_gate)
    def run_gate(dry):
        return run_four_point_gate(groot, mods_dir, enabled_mods, save_pinned=save_pinned, active_plugins=active_plugins,
            quarantine_root_enb=quarantine_root_enb, allow_dll_strip_clone=allow_dll_strip_clone, backup_root=bdir,
            version_fn=version_fn, skse_parser=skse_parser, ts=ts, dry_run=dry, clone_prefix=f'DBW_NoDLL_{dst_name}_')
    pre_gate = run_gate(True)
    if dry_run:
        return mk('schema dry_run source_profile target_profile instance enabled_count slot_gate save_pinned local_saves gate', ADOPT_SCHEMA, True,
            src_name, dst_name, inst, len(enabled_mods), slot_gate, sorted(save_pinned), _v1 or has_cloud, pre_gate)
    created_dirs, save_backup_dir, target_local_saves, hydration, gate, ov, ov_all = [], bdir / f'adopt-saves-{ts}', _v1, None, None, None, []
    try:
        mkdirs(dst_prof)
        ap(created_dirs, str(dst_prof))
        if has_cloud:
            _aerr(_X356(hydration := boot.hydrate_onedrive_saves(src_saves, dst_prof / 'saves', hydrate_fn=hydrate_fn)),
                  'SAVE_HYDRATION_FAILED', f"OneDrive save hydration {hydration['status']}", hydration)
            target_local_saves = True
            for sf in (hyd_files := _saves(dst_prof / 'saves')): _fsync_copy_verified(sf, save_backup_dir / sf.name)
            _scan_ess(hyd_files, save_pinned, ess_reports)
            run_gate(True)
        else:
            for sf in save_files:
                if _v1: _fsync_copy_verified(sf, _X196(dst_prof, sf.name))
                _fsync_copy_verified(sf, save_backup_dir / sf.name)
        gate = run_gate(False)
        created_dirs += [str(mods_dir / cl['clone_mod']) for cl in gate['stripped_clones']]
        ov = split_overwrite_for_adoption(base, dst_name, bdir, ts=ts, overwrite_dir=over_dir, mods_dir=mods_dir,
                                          profiles_dir=profs_dir, pinned_plugins=save_pinned)
        ov_all = [x for k in _ADOPT_OV_BUCKETS for x in ov[k]]
        created_dirs += [str(mods_dir / m) for m in _X549(ov) if m]
        if nisd(ov_mod_dir := mods_dir / OVERLAY_MOD):
            mkdirs(ov_mod_dir)
            ap(created_dirs, str(ov_mod_dir))
        ini_map = {ncf(p): p for p in ini_src.iterdir() if isf(p)} if isd(ini_src := src_prof if psets['local_settings'] else doc_ini_dir) else {}
        for ini_name in _ADOPT_INI_NAMES:
            if ini_name in ini_map: _fsync_copy_verified(ini_map[ini_name], dst_prof / ini_map[ini_name].name)
        _write_profile_settings(src_prof / 'settings.ini', dst_prof / 'settings.ini', target_local_saves)
        for fn in _ADOPT_PROF_FILES:
            if isf(src_prof / fn): _fsync_copy_verified(src_prof / fn, dst_prof / fn)
        if ov['gen_mod'] and isf(dst_pl := dst_prof / 'plugins.txt') and (
                gen_pl := {cf(p) for p in _mod_plugins(mods_dir / ov['gen_mod']) if cfnin(p, cfs(save_pinned))}):
            atomic_replace_bytes(dst_pl, enc_u(jn(
                [ln[1:] if _X23(ln) and scf(ln[1:]) in gen_pl else ln for ln in _read_lines(dst_pl)]) + '\n'))
        dis_dlls = {cf(r['mod']) for r in gate['auto_disabled_dll_mods']}
        clone_map = {cf(r['orig_mod']): r['clone_mod'] for r in gate['stripped_clones']}
        dbw_rows = []
        for pfx, nm in mod_rows:
            if cfeq(nm, OVERLAY_MOD): continue
            k = cf(nm)
            if pfx == '+' and k in dis_dlls: ap(dbw_rows, f'-{nm}')
            elif pfx == '+' and k in clone_map: dbw_rows.extend((f'+{clone_map[k]}', f'-{nm}'))
            else: ap(dbw_rows, f'{pfx}{nm}')
        def ins_after(pred, item):
            dbw_rows.insert(max((i + 1 for i, r in enumerate(dbw_rows) if _X268(r) and pred(r[1:])), default=0), item)
        if ov['user_mod']: ins_after(lambda s: not nrx(_T12_14_RE, s), f"+{ov['user_mod']}")
        if ov['gen_mod']: ap(dbw_rows, f"-{ov['gen_mod']}")
        ins_after(lambda s: cf(s).startswith('dbw_vram_optimized_'), f'+{OVERLAY_MOD}')
        atomic_replace_bytes(dst_prof / 'modlist.txt', enc_u(jn((headers or ['# Generated by Dragon Break Workshop (adopted clone)']) + dbw_rows) + '\n'))
        kept_en = [nm for nm in enabled_mods if cf(nm) not in dis_dlls and not cfeq(nm, OVERLAY_MOD)]
        imm_mods = [clone_map.get(cf(nm), nm) for nm in kept_en]
        imm_mods += [m for m in _X549(ov) if m and cfnin(m, cfs(imm_mods))]
        aliases = {clone_map.get(cf(nm), nm): _parse_meta_aliases(mods_dir / nm) for nm in kept_en if isd(mods_dir / nm)}
        write_json((rb_path := bdir / f'adopt-rollback-{ts}.json'),
            mk('schema ts source_profile target_profile mo2_base game_root snapshotted_modlists overwrite_moved root_enb_quarantined created_dirs',
            ROLLBACK_SCHEMA, ts, src_name, dst_name, str(base), str(groot), ov['snapshotted_modlists'], ov_all, gate['root_enb_quarantined'], created_dirs),
            durable=True)
        write_json(dst_prof / '.modops-minimal-profile.json', mk('schema profile mode', 'modops.minimal-profile.v1', dst_name, 'adopted'), durable=True)
        adopted = mk('schema ts source_profile source_profile_dir target_profile target_profile_dir mods_dir overlay_mod immutable_mods aliases save_pinned '
            'inactive_plugins local_saves hydration ess_reports gate overwrite slot_gate rollback_manifest', ADOPT_SCHEMA, ts, src_name, str(src_prof),
            dst_name, str(dst_prof), str(mods_dir), OVERLAY_MOD, sorted(imm_mods), aliases, sorted(save_pinned), sorted(inactive_plugins),
            target_local_saves, hydration, ess_reports, gate, ov, slot_gate, str(rb_path))
        write_json(dst_prof / 'modops-adopted.json', adopted, durable=True)
        return adopted
    except BaseException:
        if ov: _try_restore(ov['snapshotted_modlists'] + ov_all)
        if gate: _try_restore(gate['root_enb_quarantined'])
        _rm_dirs(reversed(created_dirs))
        raise
def rollback_adoption(manifest_path):
    _aerr(ndict(doc := read_json(mp := _abs(manifest_path))) or _X504(doc, ROLLBACK_SCHEMA), 'INVALID_ROLLBACK_MANIFEST', str(mp))
    def bf(r): return gor2(r, 'backup', 'dest')
    for k in _ADOPT_RB_GROUPS:
        for rec in gseq(doc, k):
            _aerr(not (src_f := bf(rec)) or nisf(src_f) or hash_file(_io_path(src_f)) != rec['sha256'], 'ROLLBACK_BACKUP_CORRUPT', str(src_f))
    for k, out in (res := {k: [] for k in _ADOPT_RB_GROUPS}).items():
        for rec in gseq(doc, k):
            _aerr(_fsync_copy_verified(bf(rec), _l0 := rec['orig']) != rec['sha256'], 'ROLLBACK_VERIFY_FAILED', _l0)
            ap(out, _l0)
    rm_d = [d for d in gseq(doc, 'created_dirs') if isd(p := _abs(d)) and (rm_tree(p) or True)]
    return mk('schema status restored_modlists restored_overwrite restored_enb removed_dirs', 'modops.adopt-rollback-result.v1', 'RESTORED',
              *(res[k] for k in _ADOPT_RB_GROUPS), rm_d)
def run_adopt_command(args):

    def g(k):
        return ga(args, k)
    print(jdump(rollback_adoption(args.rollback) if g("rollback") else adopt_existing_mo2(**{k: g(v) for k, v in _ADOPT_CLI_MAP},
        **{k: bool(g(k)) for k in _ADOPT_CLI_BOOL}), indent=2, default=str))
    return 0
