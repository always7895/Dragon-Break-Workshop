from os.path import abspath as _op_abspath, basename as _op_basename
import codecs, hashlib, json, os, re, stat, time, zlib
from pathlib import Path
from struct import unpack_from as _upf
from modops_shared import (
    _win_long_path, ap, ap_d, atomic_replace_bytes, cf, cf_end, cfeq, cfin, cfnin, enc_u, env, extcf, ga, gcf, geq,
    gis, gl, gmap, gne, gs, gseq, gv, hash_file, is_dict, is_int, is_unsafe_reparse, isd, isf, j0, jdump, jn, leq,
    lge, lgt, lle, llt, lne, load_consts, lz4_decompress_block, mk, mkdirs, ncf, ndict, new, nisd, nisf, nrm, nrx,
    nsw, nv, nx, read_json, read_json_dict, relp, rm_tree, scf, sk, sl, strip_s, sub2, text_of, u16, u32, unlink_ok,
    veq, vin, vnin, wraps, write_json,
)
load_consts(globals(), "adopt_c")
class AdoptError(RuntimeError):
    def __init__(self, code, message="", detail=None):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.detail = code, detail or {}
def _abs(p): return Path(_op_abspath(str(p)))
def _io_path(p): return str(_win_long_path(p))
def _is_link_or_junction(p): return Path(p).is_symlink() or is_unsafe_reparse(p)
def _retry_io(fn, target):
    for i in range(5):
        if os.path.lexists(target):
            try: os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            except OSError: pass
        try: return fn()
        except FileNotFoundError: return
        except OSError as exc:
            if i == 4 or (not isinstance(exc, PermissionError) and ga(exc, "winerror") not in (5, 32)): raise
            time.sleep(0.05 * (i + 1))
def _unlink_win32(p): _retry_io(lambda: os.unlink(lp), lp := _io_path(p))
def _try_restore(recs):
    for rec in recs:
        try: _fsync_copy_verified(rec["backup"], rec["orig"])
        except BaseException: pass
def _unescape_qsettings(val):
    s = strip_s(val)
    if m := _BYTEARRAY_RE.match(s): return codecs.escape_decode(m[1].encode("utf-8"))[0].decode("utf-8", "replace")
    if lge(s, 2) and veq(s, 0, '"') and veq(s, -1, '"'): return s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s.replace("\\\\", "\\")
def _read_lines(p): return p.read_bytes().decode("utf-8-sig", "replace").splitlines()
def _pos_int(v): return int(v) if str(v).isdigit() and int(v) > 0 else None
def parse_mo2_ini(ini_path):
    p = _abs(ini_path)
    out = {}
    sec = ""
    if nisf(p): return out
    for ln in _read_lines(p):
        s = ln.strip()
        if not s or s.startswith(("#", ";")): continue
        if wraps(s, "[", "]"): sec = scf(s[1:-1])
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
    st = gmap(ini, "settings")
    gen = gmap(ini, "general")
    raw_base = st.get("base_directory") or ""
    base = _resolve_mo2_dir(raw_base, root, ".") if raw_base else root
    mods, profs, over, dls = (_resolve_mo2_dir(st.get(k), base, sub) for k, sub in _ADOPT_DIRS)
    names = sorted(p.name for p in profs.iterdir() if isd(p) and not _is_link_or_junction(p)) if isd(profs) else []
    sel = gen.get("selected_profile") or st.get("selected_profile") or (names[0] if names else "")
    return mk('mo2_root base_dir mods_dir profiles_dir overwrite_dir downloads_dir selected_profile profiles game_path mode',
              *(str(x) for x in (root, base, mods, profs, over, dls)), sel, names, gen.get("gamepath") or st.get("gamepath") or "", mode)
def discover_existing_mo2(*, mo2_path=None, candidates=None, local_appdata=None):
    if mo2_path:
        p = _abs(mo2_path)
        if not isf(p / "ModOrganizer.ini") and not isf(p / "ModOrganizer.exe"): raise AdoptError("MO2_NOT_FOUND", str(p))
        return _inspect_mo2_dir(p, mode="explicit")
    found = []
    seen = set()
    def add(d, mode):
        ad = _abs(d)
        k = cf(ad)
        if k not in seen and isd(ad) and (isf(ad / "ModOrganizer.ini") or isf(ad / "ModOrganizer.exe")):
            seen.add(k)
            found.append(_inspect_mo2_dir(ad, mode=mode))
    for c in (candidates or ()): add(c, "portable")
    raw_la = local_appdata if local_appdata is not None else env("LOCALAPPDATA")
    if (la_s := str(raw_la or "").strip()) and isd(groot := Path(la_s, "ModOrganizer")):
        for ch in sorted(groot.iterdir()):
            if isd(ch) and not _is_link_or_junction(ch): add(ch, "global")
    if with_ini := [f for f in found if isf(Path(f["mo2_root"], "ModOrganizer.ini"))]: found = with_ini
    if not found: raise AdoptError("NO_MO2_INSTANCE_FOUND", "no ModOrganizer.ini found; pass --mo2")
    if lgt(found, 1):
        raise AdoptError("MULTIPLE_MO2_INSTANCES", "multiple MO2 instances found; pass --mo2 explicitly", {"instances": [f["mo2_root"] for f in found]})
    return found[0]
def _fsync_copy_verified(src, dst):
    src_p, dst_p = _abs(src), _abs(dst)
    h = hashlib.sha256()
    mkdirs(Path(_io_path(dst_p.parent)))
    tmp = dst_p.with_name(f".{dst_p.name}.{os.getpid()}.tmp")
    lp_src, lp_dst, lp_tmp = map(_io_path, (src_p, dst_p, tmp))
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
    if hash_file(lp_dst) != sha: raise AdoptError("COPY_VERIFY_FAILED", f"SHA-256 mismatch copying {src_p} -> {dst_p}")
    return sha
def _xvol_move(src, dst):
    sha = _fsync_copy_verified(src, dst)
    try: _unlink_win32(src)
    except BaseException:
        unlink_ok(Path(_io_path(dst)))
        raise
    return sha
def _walk_safe(root):
    base_p = _abs(root)
    if nisd(Path(_io_path(base_p))) or _is_link_or_junction(_io_path(base_p)): return
    stk = [base_p]
    while stk:
        cur = stk.pop()
        dirs, files = [], []
        with os.scandir(_io_path(cur)) as it: ents = sorted(it, key=lambda e: e.name)
        for e in ents:
            p = cur / e.name
            if _is_link_or_junction(_io_path(p)): continue
            if e.is_dir(follow_symlinks=False): dirs.append(p)
            elif e.is_file(follow_symlinks=False): files.append(p)
        yield from files
        stk.extend(reversed(dirs))
def _rmdir_tree(root, *, remove_files=True, remove_root=True):
    base_p = _abs(root)
    if not os.path.lexists(blp := _io_path(base_p)): return
    if _is_link_or_junction(blp):
        if remove_root:
            try: os.rmdir(blp)
            except OSError: _unlink_win32(base_p)
        return
    if nisd(Path(blp)): return
    stk, post = [base_p], []
    while stk:
        cur = stk.pop()
        if remove_root or cur != base_p: post.append(cur)
        with os.scandir(_io_path(cur)) as it:
            for e in it:
                p = cur / e.name
                lp = _io_path(p)
                if _is_link_or_junction(lp):
                    if remove_files:
                        try: os.rmdir(lp)
                        except OSError: _unlink_win32(p)
                elif e.is_dir(follow_symlinks=False): stk.append(p)
                elif remove_files: _unlink_win32(p)
    for d in reversed(post):
        try: os.rmdir(_io_path(d))
        except OSError: pass
def _rm_dirs(dirs):
    for d in dirs: _rmdir_tree(d)
def _scan_ess(files, pinned, reports):
    for ef in files:
        if extcf(ef) != ".ess": continue
        parsed = parse_ess_masters(ef)
        pinned.update(parsed["all_masters"])
        ap_d(reports, 'file masters compression', ef.name, len(parsed["all_masters"]), parsed["compression"])
def _read_wstrs(buf, cur, end, cnt):
    out = []
    for _ in range(cnt):
        if cur + 2 > end: raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated wstring length")
        ln = u16(buf, cur)
        cur += 2
        if cur + ln > end: raise AdoptError("ESS_MASTER_PARSE_FAILED", "truncated wstring payload")
        out.append(buf[cur:cur + ln].decode("utf-8", "replace"))
        cur += ln
    return out, cur
def parse_ess_masters(path_or_bytes):
    fail = lambda msg: AdoptError("ESS_MASTER_PARSE_FAILED", msg)
    data = bytes(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray, memoryview)) else Path(path_or_bytes).read_bytes()
    if llt(data, 25) or data[:13] != b"TESV_SAVEGAME": raise fail("missing TESV_SAVEGAME magic")
    header_size = u32(data, 13)
    header_end = 17 + header_size
    if header_size < 12 or header_end > len(data): raise fail("invalid headerSize")
    save_ver = u32(data, 17)
    if save_ver >= 12:
        if header_size < 14: raise fail("invalid v12 headerSize")
        shot_w, shot_h, comp = _upf("<IIH", data, header_end - 10)
    else:
        shot_w, shot_h = _upf("<II", data, header_end - 8)
        comp = 0
    pos = header_end + (4 if save_ver >= 12 else 3) * shot_w * shot_h
    if shot_w > 16384 or shot_h > 16384 or pos > len(data): raise fail("screenshot dimensions exceed file length")
    if comp == 0: body = data[pos:]
    elif comp in (1, 2):
        if pos + 8 > len(data): raise fail("truncated compressed header")
        uncomp_len, comp_len = _upf("<II", data, pos)
        payload = data[pos + 8:pos + 8 + comp_len]
        if not comp_len or lne(payload, comp_len) or uncomp_len < 5: raise fail("corrupt compressed block lengths")
        try:
            dec = zlib.decompressobj() if comp == 1 else None
            probe = dec.decompress(payload, min(uncomp_len, 65536)) if dec else lz4_decompress_block(payload, min(uncomp_len, 65536), exact=False)
            if llt(probe, 5): raise ValueError("truncated plugin header")
            need_len = 5 + u32(probe, 1)
            if need_len > uncomp_len or need_len > _MAX_PINFO: raise ValueError("pluginInfoSize exceeds bounds")
            body = (probe if lge(probe, need_len)
                    else (probe + dec.decompress(dec.unconsumed_tail, need_len - len(probe))) if dec
                    else lz4_decompress_block(payload, need_len, exact=False))
        except Exception as exc: raise fail(f"decompression failed: {exc}") from None
    else: raise fail(f"unsupported compression type {comp}")
    if llt(body, 6): raise fail("truncated plugin info header")
    form_ver = body[0]
    pinfo_end = 5 + u32(body, 1)
    if pinfo_end > len(body): raise fail("pluginInfoSize exceeds decompressed buffer")
    regular, cur = _read_wstrs(body, 6, pinfo_end, body[5])
    light = []
    if form_ver >= 78:
        if cur + 2 > pinfo_end: raise fail("truncated light master count")
        light, cur = _read_wstrs(body, cur + 2, pinfo_end, u16(body, cur))
    return mk('version form_version compression regular_masters light_masters all_masters', save_ver, form_ver, comp, regular, light, [*regular, *light])
def read_modlist_entries(modlist_path):
    p = _abs(modlist_path)
    headers = []
    rows = []
    if nisf(p): return headers, rows
    for ln in _read_lines(p):
        if ln.startswith("#") or not ln.strip() or vnin(ln, 0, _QT2000): headers.append(ln)
        else: ap(rows, ln[0], ln[1:])
    return headers, rows
def _read_plugins_txt(path):
    p = _abs(path)
    active = []
    inactive = set()
    if nisf(p): return active, inactive
    for ln in _read_lines(p):
        s = ln.strip()
        if not s or s.startswith("#"): continue
        if s.startswith("*"):
            if nm := s[1:].strip(): active.append(nm)
        else: inactive.add(s.casefold())
    return active, inactive
def _parse_meta_aliases(mod_dir):
    ini = parse_mo2_ini(Path(mod_dir, "meta.ini"))
    gen = gmap(ini, "general")
    inst = gmap(ini, "installedfiles")
    mid = _pos_int(gs(gen, "modid"))
    fid = _pos_int(gs(gen, "fileid"))
    ifiles = sorted({(mv, fv) for k, v in inst.items() if k.endswith("\\modid") and (mv := _pos_int(v))
                     and (fv := _pos_int(gs(inst, f"{k.split('\\', 1)[0]}\\fileid")))})
    if mid and not fid and ifiles and veq(ifiles[0], 0, mid): fid = sub2(ifiles, 0, 1)
    if mid and fid and (mid, fid) not in ifiles: ifiles.insert(0, (mid, fid))
    return mk('modid fileid installed_files version', mid, fid, [list(x) for x in ifiles], gs(gen, "version"))
def _mod_plugins(mod_dir):
    d = _abs(mod_dir)
    return sorted(p.name for p in d.iterdir() if isf(p) and extcf(p) in _PLUGIN_EXTS) if isd(d) else []
def _is_esl_file(path):
    p = _abs(path)
    if cf_end(p.name, ".esl"): return True
    try:
        with open(_io_path(p), "rb") as fh: hdr = fh.read(12)
        return leq(hdr, 12) and hdr[:4] == b"TES4" and bool(u32(hdr, 8) & 0x200)
    except OSError: return False
def check_plugin_slot_gate(active_plugins, plugin_paths=None, *, reserve_full=THEME14_RESERVE_FULL):
    pmap = {k.casefold(): Path(v) for k, v in (plugin_paths or {}).items()}
    full = []
    light = []
    seen_cf = set()
    for raw in active_plugins:
        nm = strip_s(raw)
        if not nm or (k := nm.casefold()) in seen_cf: continue
        seen_cf.add(k)
        path = pmap.get(k)
        (light if (cf_end(nm, ".esl") or (path is not None and _is_esl_file(path))) else full).append(nm)
    flim = max(0, FULL_SLOT_HARD - int(reserve_full))
    ok = lle(full, flim) and lle(light, LIGHT_SLOT_HARD)
    code = "OK" if ok else ("FULL_SLOT_LIMIT_EXCEEDED" if lgt(full, flim) else "LIGHT_SLOT_LIMIT_EXCEEDED")
    return mk('ok full full_limit full_hard reserve_full light light_limit code',
              ok, len(full), flim, FULL_SLOT_HARD, int(reserve_full), len(light), LIGHT_SLOT_HARD, code)
def _is_gen_overwrite(rel):
    low = sl(rel).casefold()
    return (low in GEN_OVERWRITE_FILES or bool(_NEMESIS_PEX_RE.match(low))
            or any(low.startswith(p) or _op_basename(low).startswith(p) for p in GEN_OVERWRITE_PREFIXES))
def _is_ephemeral_overwrite(rel):
    low = sl(rel).casefold()
    return low.startswith("shadercache/") or low.endswith(".log")
def split_overwrite_for_adoption(mo2_base, target_profile_name, backup_root, *, ts=None,
                                 overwrite_dir=None, mods_dir=None, profiles_dir=None, pinned_plugins=None):
    base = _abs(mo2_base)
    bdir = _abs(backup_root)
    ts = ts or time.strftime("%Y%m%d-%H%M%S")
    inst = _inspect_mo2_dir(base) if None in (overwrite_dir, mods_dir, profiles_dir) and isf(base / "ModOrganizer.ini") else {}
    pick = lambda v, k, sub: _abs(v or inst.get(k) or base / sub)
    over = pick(overwrite_dir, "overwrite_dir", "overwrite")
    mods = pick(mods_dir, "mods_dir", "mods")
    profs = pick(profiles_dir, "profiles_dir", "profiles")
    user_mod = f"Adopted_Overwrite_User_{ts}"
    gen_mod = f"Adopted_Overwrite_Gen_{ts}"
    cache_dir = bdir / f"overwrite-cache-{ts}"
    ov_bak = bdir / f"adopt-overwrite-{ts}"
    pinned_cf = {cf(p) for p in (pinned_plugins or ()) if p}
    moved_cache = []
    moved_user = []
    moved_gen = []
    snap_modlists = []
    srcs = []
    unlinked = []
    snap_dir = bdir / f"adopt-modlists-{ts}"
    try:
        if isd(over) and not _is_link_or_junction(over):
            for src in _walk_safe(over):
                rel = relp(src, over)
                is_gen = _is_gen_overwrite(rel) and cf(_op_basename(rel)) not in pinned_cf
                dst, bucket = ((cache_dir / rel, moved_cache) if _is_ephemeral_overwrite(rel)
                               else (mods / gen_mod / rel, moved_gen) if is_gen else (mods / user_mod / rel, moved_user))
                bak_f = ov_bak / rel
                sha = _fsync_copy_verified(src, dst)
                if _fsync_copy_verified(src, bak_f) != sha: raise AdoptError("COPY_VERIFY_FAILED", str(bak_f))
                ap_d(bucket, 'rel orig dest backup sha256', rel, str(src), str(dst), str(bak_f), sha)
                srcs.append((src, bak_f, sha))
        if (moved_user or moved_gen) and isd(profs):
            for pdir in sorted(profs.iterdir()):
                if nisd(pdir) or _is_link_or_junction(pdir) or cfeq(pdir.name, cf(target_profile_name)) or nisf(ml := pdir / "modlist.txt"): continue
                bak = snap_dir / f"{pdir.name}.modlist.txt"
                ap_d(snap_modlists, 'profile orig backup sha256', pdir.name, str(ml), str(bak), _fsync_copy_verified(ml, bak))
                raw = ml.read_bytes().decode("utf-8-sig", "replace")
                lines = raw.splitlines(keepends=True)
                nl = "\r\n" if "\r\n" in raw else "\n"
                ins = ([f"+{gen_mod}{nl}"] if moved_gen else []) + ([f"+{user_mod}{nl}"] if moved_user else [])
                idx = 1 if lines and lines[0].startswith("#") else 0
                if idx and new(lines[idx - 1], ("\n", "\r")): lines[idx - 1] += nl
                atomic_replace_bytes(ml, enc_u(j0([*lines[:idx], *ins, *lines[idx:]])))
        for src, bak_f, sha in srcs:
            _unlink_win32(src)
            ap_d(unlinked, 'orig backup sha256', str(src), str(bak_f), sha)
    except BaseException:
        _try_restore(unlinked)
        _try_restore(snap_modlists)
        if all(isf(Path(lp := _io_path(r["orig"]))) and hash_file(lp) == r["sha256"] for r in (*unlinked, *snap_modlists)):
            _rm_dirs((mods / user_mod, mods / gen_mod, cache_dir, ov_bak, snap_dir))
        raise
    _rmdir_tree(over, remove_files=False, remove_root=False)
    return mk('ts user_mod gen_mod cache_dir moved_cache moved_user moved_gen snapshotted_modlists',
              ts, user_mod if moved_user else None, gen_mod if moved_gen else None, str(cache_dir) if moved_cache else None,
              moved_cache, moved_user, moved_gen, snap_modlists)
def _read_profile_settings(profile_dir):
    ini = parse_mo2_ini(Path(profile_dir, "settings.ini"))
    st = {**(next(iter(ini.values())) if ini else {}), **gmap(ini, "settings"), **gmap(ini, "general")}
    fg = lambda a, b: cf(st.get(a) or st.get(b) or "false") == "true"
    return mk('local_saves local_settings', fg("local_saves", "localsaves"), fg("local_settings", "localsettings"))
def _write_profile_settings(src_ini, dst_ini, local_saves):
    lines = _read_lines(src_ini) if isf(src_ini) else []
    out = []
    sec = ""
    seen = set()
    has_sec = False
    req = (("local_saves", "true" if local_saves else "false"), ("local_settings", "true"), ("AutomaticArchiveInvalidation", "true"))
    def _flush(): out.extend(f"{k}={v}" for k, v in req if k.casefold() not in seen)
    for ln in lines:
        s = ln.strip()
        if wraps(s, "[", "]"):
            if sec in _ADOPT_SET_SECS: _flush()
            sec = scf(s[1:-1])
            if sec in _ADOPT_SET_SECS:
                has_sec = True
                seen = set()
        elif sec in _ADOPT_SET_SECS and "=" in s and nsw(s, ("#", ";")):
            if (idx := _ADOPT_SET_KEYS.get(scf(s.partition("=")[0]))) is not None:
                hit = req[idx]
                if hit[0].casefold() in seen: continue
                seen.add(hit[0].casefold())
                ln = f"{hit[0]}={hit[1]}"
        out.append(ln)
    if sec in _ADOPT_SET_SECS: _flush()
    elif not has_sec: out.extend(["[General]", *(f"{k}={v}" for k, v in req)])
    atomic_replace_bytes(dst_ini, enc_u(jn(out) + "\n"))
def _s_local_save_path(ini_dir):
    for name in ("SkyrimCustom.ini", "Skyrim.ini"):
        if val := gmap(parse_mo2_ini(Path(ini_dir, name)), "general").get("slocalsavepath"): return val.strip("\\/")
    return "Saves"
def _detect_root_enb(game_root, mods_dir=None, enabled_mods=()):
    root = _abs(game_root)
    enb_set = {x.casefold() for x in ENB_ROOT_NAMES}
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
                        version_fn=None, skse_parser=None, ts=None, dry_run=False, clone_prefix=None):
    import modops_stability as st
    root, mdir, ts = _abs(game_root), _abs(mods_dir), ts or time.strftime("%Y%m%d-%H%M%S")
    exe = root / "SkyrimSE.exe"
    ver = (version_fn or __import__("modops").file_version)(exe) if isf(exe) or version_fn else "missing"
    if nsw(str(ver), "1.7.104"): raise AdoptError("RUNTIME_VERSION_MISMATCH", f"SkyrimSE.exe version {ver!r} != 1.7.104")
    root_enb, rb_enb = _detect_root_enb(root, mdir, enabled_mods)
    if root_enb:
        if not quarantine_root_enb:
            raise AdoptError("ROOT_ENB_DETECTED", "ENB/injector files in game root; re-run with --quarantine-root-enb", {"files": [str(p) for p in root_enb]})
        for p in root_enb:
            if _is_link_or_junction(p): raise AdoptError("ROOT_ENB_JUNCTION_UNSUPPORTED", str(p))
            if isd(p):
                for dp, dns, fns in os.walk(p):
                    if bad := nx((q for nm in (*dns, *fns) if _is_link_or_junction(q := Path(dp, nm)))):
                        raise AdoptError("ROOT_ENB_JUNCTION_UNSUPPORTED", str(bad))
    parse_fn = skse_parser or st.parse_skse_version
    pinned_cf = {cf(x) for x in (*save_pinned, *active_plugins)}
    blocklist = {x.casefold() for x in SKSE_BLOCKLIST}
    auto_disabled = []
    hybrid_conflicts = []
    clone_plan = []
    dll_rows = []
    winning_compat = set()
    cpfx = clone_prefix if clone_prefix is not None else "DBW_NoDLL_"
    for mod in enabled_mods:
        folder = mdir / mod
        if nisd(pdir := folder / 'SKSE/Plugins'): continue
        bad_dlls = []
        good_dlls = []
        for dll in sorted(pdir.glob("*.dll")):
            dk = dll.name.casefold()
            if dk in winning_compat:
                ap_d(dll_rows, 'mod dll status compatible reason', mod, dll.name, "SHADOWED_COMPAT", True, "shadowed by higher-priority 1.7.104 DLL")
                continue
            info = parse_fn(dll, runtime=(1, 7, 104, 0))
            blocked = cfin(dll.stem, blocklist)
            compat = (not blocked) and (gis(info, "compatible") or gis(info, "skse_exports_absent"))
            ap_d(dll_rows, 'mod dll status compatible reason', mod, dll.name, "BLOCKLISTED" if blocked else info.get("status", "UNKNOWN"),
                 compat, "blocklisted" if blocked else gs(info, "reason"))
            if compat: good_dlls.append(dk)
            else: bad_dlls.append(dll)
        if not bad_dlls:
            winning_compat.update(good_dlls)
            continue
        plugs = _mod_plugins(folder)
        pinned_hit = [p for p in plugs if cf(p) in pinned_cf]
        if not plugs or not pinned_hit: ap_d(auto_disabled, 'mod dlls', mod, [d.name for d in bad_dlls])
        elif allow_dll_strip_clone:
            winning_compat.update(good_dlls)
            clone_name = f"{cpfx}{mod}"
            clone_dir = mdir / clone_name
            bad_rels = {relp(d, folder).casefold() for d in bad_dlls}
            files_to_copy = []
            for src in _walk_safe(folder):
                if cfnin(rel := relp(src, folder), bad_rels):
                    dst = clone_dir / rel
                    if lgt(str(dst), 255) or lgt(str(dst.parent), 247): raise AdoptError("CLONE_PATH_TOO_LONG", str(dst))
                    ap(files_to_copy, src, dst)
            ap(clone_plan, mod, clone_name, clone_dir, bad_dlls, files_to_copy)
        else: ap_d(hybrid_conflicts, 'mod dlls plugins', mod, [d.name for d in bad_dlls], pinned_hit)
    if hybrid_conflicts:
        raise AdoptError("HYBRID_DLL_PLUGIN_CONFLICT", "incompatible SKSE DLL bundled with active/save-pinned plugins; pass --allow-dll-strip-clone",
                         {"conflicts": hybrid_conflicts})
    quarantined_enb = []
    stripped_clones = []
    warnings = []
    if not dry_run:
        created_clones = []
        try:
            if root_enb:
                qdir = _abs(backup_root or (mdir.parent / "Backups")) / f"adopt-root-enb-{ts}"
                files = [q for p in root_enb for q in ([p] if isf(p) else sorted(x for x in p.rglob("*") if isf(x)))]
                for f in files:
                    rel = relp(f, root)
                    ap_d(quarantined_enb, 'rel orig backup sha256', rel, str(f), str(dst := qdir / rel), _xvol_move(f, dst))
                _rm_dirs(root_enb)
                warnings.append("Original profile will run without ENB until `adopt --rollback` is executed.")
            for mod, clone_name, clone_dir, bad_dlls, files_to_copy in clone_plan:
                rm_tree(clone_dir)
                created_clones.append(clone_dir)
                for src, dst in files_to_copy: _fsync_copy_verified(src, dst)
                ap_d(stripped_clones, 'orig_mod clone_mod stripped_dlls', mod, clone_name, [d.name for d in bad_dlls])
        except BaseException:
            _try_restore(quarantined_enb)
            _rm_dirs(created_clones)
            raise
    return mk('runtime_version root_enb_quarantined root_builder_enb stray_data_files auto_disabled_dll_mods stripped_clones dll_audit warnings',
              str(ver), quarantined_enb, [str(p) for p in rb_enb], _stray_data_diff(root), auto_disabled, stripped_clones, dll_rows, warnings)
def _valid_pair(mid, fid):
    return (mid, fid) if is_int(mid) and is_int(fid) and mid > 0 and fid > 0 else None
def _index_pairs(mdir, folder_name, target, val=None):
    if not isd(mdir / folder_name): return
    meta = _parse_meta_aliases(mdir / folder_name)
    pairs = ([q for x in meta["installed_files"] if len(x) == 2 and (q := _valid_pair(x[0], x[1]))]
             + ([q] if (q := _valid_pair(meta["modid"], meta["fileid"])) else []))
    for pair in pairs:
        if isinstance(target, set): target.add(pair)
        else: target[pair] = val or folder_name
def effective_entries(ctx, catalogue_entries, *, original_profile_dir=None, mods_dir=None):
    doc = read_json_dict(Path(ctx.profile_dir, "modops-adopted.json")) if ga(ctx, "profile_dir") else {}
    orig = _abs(original_profile_dir) if original_profile_dir else (_abs(doc["source_profile_dir"]) if doc.get("source_profile_dir") else None)
    if orig is None or nisf(orig / "modlist.txt"): return list(catalogue_entries)
    pdir = Path(ctx.profile_dir) if doc and ga(ctx, "profile_dir") else None
    pick_f = lambda fn: pdir / fn if pdir and isf(pdir / fn) else orig / fn
    mdir = _abs(mods_dir or doc.get("mods_dir") or (Path(ctx.mo2, "mods") if ga(ctx, "mo2") else orig.parents[1] / "mods"))
    _, orig_rows = read_modlist_entries(orig / "modlist.txt")
    gate = gmap(doc, "gate")
    auto_dis = {cf(x["mod"]) for x in gseq(gate, "auto_disabled_dll_mods") if is_dict(x) and x.get("mod")}
    clones = {cf(c["orig_mod"]): (c["orig_mod"], c["clone_mod"]) for c in gseq(gate, "stripped_clones")
              if is_dict(c) and c.get("orig_mod") and c.get("clone_mod") and isd(mdir / c["clone_mod"])}
    imm_cf = ({cf(x) for x in gseq(doc, "immutable_mods") if x} if doc and "immutable_mods" in doc
              else {cf(nm) for pfx, nm in orig_rows if pfx == "+"} | {cf(cm) for _, cm in clones.values()})
    scope = {cf(nm) for pfx, nm in orig_rows if pfx in ("+", "-")} | {cf(cm) for _, cm in clones.values()} | imm_cf
    if pdir and isf(pdir / "modlist.txt"):
        rows = [(pfx, nm) for pfx, nm in read_modlist_entries(pdir / "modlist.txt")[1] if cf(nm) in scope]
    else:
        rows = []
        for pfx, nm in orig_rows:
            k = cf(nm)
            if pfx == "+" and k in auto_dis: rows.append(("-", nm))
            elif pfx == "+" and k in clones: rows.extend([("+", clones[k][1]), ("-", nm)])
            else: rows.append((pfx, nm))
    active_plugs, inactive_plugins = _read_plugins_txt(pick_f("plugins.txt"))
    active_cf = {cf(p) for p in active_plugs}
    alias_by_id = {}
    folder_by_cf = {}
    disabled_set = set()
    disabled_pairs = set()
    for pfx, nm in rows:
        k = cf(nm)
        if pfx == "-" and k not in auto_dis and k not in clones:
            disabled_set.add(k)
            _index_pairs(mdir, nm, disabled_pairs)
        elif pfx == "+" and isd(mdir / nm) and k in imm_cf:
            folder_by_cf[k] = nm
            _index_pairs(mdir, nm, alias_by_id)
    for orig_k, (orig_nm, cl_nm) in clones.items():
        if cf(cl_nm) in folder_by_cf:
            folder_by_cf[orig_k] = cl_nm
            _index_pairs(mdir, orig_nm, alias_by_id, cl_nm)
    out = []
    matched = set()
    for e in catalogue_entries:
        if not is_dict(e): continue
        nm_cf = gcf(e, "name")
        pair = _valid_pair(e.get("modid"), e.get("fileid"))
        if hit := folder_by_cf.get(nm_cf) or (alias_by_id.get(pair) if pair else None):
            matched.add(cf(hit))
            pmap = {cf(p): p for p in gl(e, "plugins")}
            pmap.update({cf(p): p for p in _mod_plugins(mdir / hit)})
            plugs = sorted(pmap.values())
            dp_cf = ({cf(p) for p in gl(e, "disabled_plugins")} - active_cf) | inactive_plugins
            dp = [p for p in plugs if cf(p) in dp_cf]
            out.append({**e, "adopted_immutable": True, "adopted_folder": hit, "plugins": plugs, "disabled_plugins": dp})
        elif nm_cf in disabled_set or (pair and pair in disabled_pairs): continue
        else: out.append(e)
    for pfx, nm in rows:
        if pfx == "+" and cf(nm) in imm_cf and cf(nm) not in matched and isd(mdir / nm) and not cfeq(nm, OVERLAY_MOD) and nsw(cf(nm), "dbw_vram_optimized_"):
            plugs = _mod_plugins(mdir / nm)
            meta = _parse_meta_aliases(mdir / nm)
            ap_d(out, 'name kind enabled adopted_immutable adopted_folder plugins disabled_plugins modid fileid',
                 nm, "adopted", True, True, nm, plugs, [p for p in plugs if cf(p) in inactive_plugins], meta["modid"], meta["fileid"])
    return out
def is_adopted_immutable(entry_or_name, ctx=None):
    pair = None
    if is_dict(entry_or_name):
        if entry_or_name.get("adopted_immutable") or geq(entry_or_name, "kind", "adopted"): return True
        name = text_of(entry_or_name.get("adopted_folder") or entry_or_name.get("name"))
        pair = _valid_pair(entry_or_name.get("modid"), entry_or_name.get("fileid"))
    else: name = text_of(entry_or_name)
    if (not name and not pair) or ctx is None or not ga(ctx, "profile_dir"): return False
    doc = read_json_dict(Path(ctx.profile_dir, "modops-adopted.json"))
    if name and cfin(name, {cf(x) for x in gseq(doc, "immutable_mods")}): return True
    if pair:
        for meta in gmap(doc, "aliases").values():
            if is_dict(meta) and ((meta.get("modid"), meta.get("fileid")) == pair or any(tuple(x) == pair for x in gseq(meta, "installed_files"))):
                return True
    return False
def route_adopted_tweak(ctx, rel_path, content):
    rel = Path(rel_path)
    if rel.is_absolute(): raise AdoptError("INVALID_OVERLAY_PATH", str(rel_path))
    doc = read_json_dict(Path(ctx.profile_dir, "modops-adopted.json")) if ga(ctx, "profile_dir") else {}
    ov_root = _abs(_abs(doc.get("mods_dir") or Path(ctx.mo2, "mods")) / OVERLAY_MOD)
    dst = _abs(ov_root / rel)
    if ov_root not in dst.parents: raise AdoptError("INVALID_OVERLAY_PATH", str(rel_path))
    atomic_replace_bytes(dst, bytes(content) if isinstance(content, (bytes, bytearray)) else enc_u(str(content)), make_parents=True)
    return dst
def adopt_existing_mo2(*, mo2_path=None, source_profile=None, game_root=None, backup_root=None,
                       quarantine_root_enb=False, allow_dll_strip_clone=False, dry_run=False,
                       candidates=None, local_appdata=None, documents_dir=None, ini_dir=None,
                       version_fn=None, skse_parser=None, hydrate_fn=None, ts=None):
    import modops_bootstrap as boot
    ts = ts or time.strftime("%Y%m%d-%H%M%S")
    inst = discover_existing_mo2(mo2_path=mo2_path, candidates=candidates, local_appdata=local_appdata)
    base, mods_dir, profs_dir, over_dir = map(_abs, gv(inst, 'base_dir mods_dir profiles_dir overwrite_dir'))
    src_name = source_profile or inst["selected_profile"]
    if not src_name or nisd(src_prof := profs_dir / src_name): raise AdoptError("PROFILE_NOT_FOUND", f"source profile {src_name!r} not found")
    if src_name.casefold().endswith("-dbw") or isf(src_prof / "modops-adopted.json"): raise AdoptError("ALREADY_ADOPTED_PROFILE", src_name)
    dst_name = f"{src_name}-DBW"
    dst_prof = profs_dir / dst_name
    if isd(dst_prof): raise AdoptError("TARGET_PROFILE_EXISTS", dst_name)
    raw_groot = game_root or inst.get("game_path")
    if not raw_groot or nisd(groot := _abs(raw_groot)): raise AdoptError("GAME_ROOT_NOT_FOUND", str(raw_groot or ""))
    bdir = _abs(backup_root or (base.parent / "ModOps-Backups"))
    docs = Path(documents_dir) if documents_dir is not None else __import__("modops_win32").known_folder_documents()
    doc_ini_dir = Path(ini_dir or env("MODOPS_INI_DIR") or (docs / 'My Games/Skyrim Special Edition'))
    headers, mod_rows = read_modlist_entries(src_prof / "modlist.txt")
    enabled_mods = [nm for pfx, nm in mod_rows if pfx == "+"]
    active_plugins, inactive_plugins = _read_plugins_txt(src_prof / "plugins.txt")
    psets = _read_profile_settings(src_prof)
    src_saves = (src_prof / "saves") if psets["local_saves"] else (doc_ini_dir / _s_local_save_path(src_prof if psets["local_settings"] else doc_ini_dir))
    save_files = [p for p in sorted(src_saves.iterdir()) if isf(p) and extcf(p) in _ADOPT_SAVE_EXTS] if isd(src_saves) else []
    save_pinned = set()
    ess_reports = []
    has_cloud = any(boot.is_onedrive_cloud_placeholder(p) for p in save_files)
    if not has_cloud: _scan_ess(save_files, save_pinned, ess_reports)
    plugin_paths = {p.casefold(): mods_dir / m / p for m in reversed(enabled_mods) for p in _mod_plugins(mods_dir / m)}
    plugin_paths.update({p.casefold(): over_dir / p for p in _mod_plugins(over_dir)})
    for p in _mod_plugins(groot / "Data"): plugin_paths.setdefault(p.casefold(), groot / "Data" / p)
    slot_gate = check_plugin_slot_gate(active_plugins, plugin_paths)
    if nv(slot_gate, "ok"):
        raise AdoptError(slot_gate["code"], f"full {slot_gate['full']}/{slot_gate['full_limit']} light {slot_gate['light']}/{slot_gate['light_limit']}", slot_gate)
    run_gate = lambda dry: run_four_point_gate(
        groot, mods_dir, enabled_mods, save_pinned=save_pinned, active_plugins=active_plugins,
        quarantine_root_enb=quarantine_root_enb, allow_dll_strip_clone=allow_dll_strip_clone, backup_root=bdir,
        version_fn=version_fn, skse_parser=skse_parser, ts=ts, dry_run=dry, clone_prefix=f"DBW_NoDLL_{dst_name}_",
    )
    pre_gate = run_gate(True)
    if dry_run:
        return mk('schema dry_run source_profile target_profile instance enabled_count slot_gate save_pinned local_saves gate',
                  ADOPT_SCHEMA, True, src_name, dst_name, inst, len(enabled_mods), slot_gate, sorted(save_pinned), psets["local_saves"] or has_cloud, pre_gate)
    created_dirs = []
    save_backup_dir = bdir / f"adopt-saves-{ts}"
    target_local_saves = psets["local_saves"]
    hydration = None
    gate = ov = None
    ov_all = []
    try:
        mkdirs(dst_prof)
        created_dirs.append(str(dst_prof))
        if has_cloud:
            hydration = boot.hydrate_onedrive_saves(src_saves, dst_prof / "saves", hydrate_fn=hydrate_fn)
            if gne(hydration, "status", "OK"): raise AdoptError("SAVE_HYDRATION_FAILED", f"OneDrive save hydration {hydration['status']}", hydration)
            target_local_saves = True
            hyd_files = [sf for sf in sorted((dst_prof / "saves").iterdir()) if isf(sf) and extcf(sf) in _ADOPT_SAVE_EXTS]
            for sf in hyd_files: _fsync_copy_verified(sf, save_backup_dir / sf.name)
            _scan_ess(hyd_files, save_pinned, ess_reports)
            run_gate(True)
        else:
            for sf in save_files:
                if psets["local_saves"]: _fsync_copy_verified(sf, dst_prof / "saves" / sf.name)
                _fsync_copy_verified(sf, save_backup_dir / sf.name)
        gate = run_gate(False)
        created_dirs += [str(mods_dir / cl["clone_mod"]) for cl in gate["stripped_clones"]]
        ov = split_overwrite_for_adoption(base, dst_name, bdir, ts=ts, overwrite_dir=over_dir, mods_dir=mods_dir,
                                          profiles_dir=profs_dir, pinned_plugins=save_pinned)
        ov_all = [x for k in _ADOPT_OV_BUCKETS for x in ov[k]]
        created_dirs += [str(mods_dir / m) for m in (ov["user_mod"], ov["gen_mod"]) if m]
        if nisd(ov_mod_dir := mods_dir / OVERLAY_MOD):
            mkdirs(ov_mod_dir)
            created_dirs.append(str(ov_mod_dir))
        ini_src = src_prof if psets["local_settings"] else doc_ini_dir
        ini_map = {ncf(p): p for p in ini_src.iterdir() if isf(p)} if isd(ini_src) else {}
        for ini_name in _ADOPT_INI_NAMES:
            if ini_name in ini_map: _fsync_copy_verified(ini_map[ini_name], dst_prof / ini_map[ini_name].name)
        _write_profile_settings(src_prof / "settings.ini", dst_prof / "settings.ini", target_local_saves)
        for fn in _ADOPT_PROF_FILES:
            if isf(src_prof / fn): _fsync_copy_verified(src_prof / fn, dst_prof / fn)
        if ov["gen_mod"] and isf(dst_pl := dst_prof / "plugins.txt"):
            if (gen_pl := {cf(p) for p in _mod_plugins(mods_dir / ov["gen_mod"]) if cf(p) not in {cf(x) for x in save_pinned}}):
                atomic_replace_bytes(dst_pl, enc_u(jn([ln[1:] if ln.startswith("*") and cf(ln[1:].strip()) in gen_pl else ln for ln in _read_lines(dst_pl)]) + "\n"))
        dis_dlls = {cf(r["mod"]) for r in gate["auto_disabled_dll_mods"]}
        clone_map = {cf(r["orig_mod"]): r["clone_mod"] for r in gate["stripped_clones"]}
        dbw_rows = []
        for pfx, nm in mod_rows:
            if cfeq(nm, OVERLAY_MOD): continue
            k = cf(nm)
            if pfx == "+" and k in dis_dlls: dbw_rows.append(f"-{nm}")
            elif pfx == "+" and k in clone_map: dbw_rows.extend((f"+{clone_map[k]}", f"-{nm}"))
            else: dbw_rows.append(f"{pfx}{nm}")
        ins_after = lambda pred, item: dbw_rows.insert(
            max((i + 1 for i, r in enumerate(dbw_rows) if r.startswith("+") and pred(r[1:])), default=0), item
        )
        if ov["user_mod"]: ins_after(lambda s: not nrx(_T12_14_RE, s), f"+{ov['user_mod']}")
        if ov["gen_mod"]: dbw_rows.append(f"-{ov['gen_mod']}")
        ins_after(lambda s: cf(s).startswith("dbw_vram_optimized_"), f"+{OVERLAY_MOD}")
        atomic_replace_bytes(dst_prof / "modlist.txt", enc_u(jn([*(headers or ["# Generated by Dragon Break Workshop (adopted clone)"]), *dbw_rows]) + "\n"))
        imm_mods = [clone_map.get(cf(nm), nm) for nm in enabled_mods if cf(nm) not in dis_dlls and not cfeq(nm, OVERLAY_MOD)]
        imm_mods += [m for m in (ov["user_mod"], ov["gen_mod"]) if m and not cfin(m, {cf(x) for x in imm_mods})]
        aliases = {clone_map.get(cf(nm), nm): _parse_meta_aliases(mods_dir / nm) for nm in enabled_mods
                   if cf(nm) not in dis_dlls and not cfeq(nm, OVERLAY_MOD) and isd(mods_dir / nm)}
        rb_path = bdir / f"adopt-rollback-{ts}.json"
        write_json(rb_path, mk('schema ts source_profile target_profile mo2_base game_root snapshotted_modlists overwrite_moved root_enb_quarantined created_dirs',
                               ROLLBACK_SCHEMA, ts, src_name, dst_name, str(base), str(groot), ov["snapshotted_modlists"],
                               ov_all, gate["root_enb_quarantined"], created_dirs), durable=True)
        write_json(dst_prof / ".modops-minimal-profile.json", mk('schema profile mode', "modops.minimal-profile.v1", dst_name, "adopted"), durable=True)
        adopted = mk('schema ts source_profile source_profile_dir target_profile target_profile_dir mods_dir overlay_mod immutable_mods aliases '
                     'save_pinned inactive_plugins local_saves hydration ess_reports gate overwrite slot_gate rollback_manifest',
                     ADOPT_SCHEMA, ts, src_name, str(src_prof), dst_name, str(dst_prof), str(mods_dir), OVERLAY_MOD, sorted(imm_mods), aliases,
                     sorted(save_pinned), sorted(inactive_plugins), target_local_saves, hydration, ess_reports, gate, ov, slot_gate, str(rb_path))
        write_json(dst_prof / "modops-adopted.json", adopted, durable=True)
        return adopted
    except BaseException:
        if ov: _try_restore([*ov["snapshotted_modlists"], *ov_all])
        if gate: _try_restore(gate["root_enb_quarantined"])
        _rm_dirs(reversed(created_dirs))
        raise
def rollback_adoption(manifest_path):
    doc = read_json(mp := _abs(manifest_path))
    if ndict(doc) or geq(doc, "schema", ROLLBACK_SCHEMA) is False: raise AdoptError("INVALID_ROLLBACK_MANIFEST", str(mp))
    bf = lambda r: r.get("backup") or r.get("dest")
    for k in _ADOPT_RB_GROUPS:
        for rec in gseq(doc, k):
            if not (src_f := bf(rec)) or not isf(src_f) or hash_file(_io_path(src_f)) != rec["sha256"]: raise AdoptError("ROLLBACK_BACKUP_CORRUPT", str(src_f))
    res = {k: [] for k in _ADOPT_RB_GROUPS}
    for k, out in res.items():
        for rec in gseq(doc, k):
            if _fsync_copy_verified(bf(rec), rec["orig"]) != rec["sha256"]: raise AdoptError("ROLLBACK_VERIFY_FAILED", rec["orig"])
            out.append(rec["orig"])
    rm_d = []
    for d in gseq(doc, "created_dirs"):
        if isd(p := _abs(d)):
            rm_tree(p)
            rm_d.append(str(p))
    return mk('schema status restored_modlists restored_overwrite restored_enb removed_dirs',
              "modops.adopt-rollback-result.v1", "RESTORED", *(res[k] for k in _ADOPT_RB_GROUPS), rm_d)
def run_adopt_command(args):
    g = lambda k: ga(args, k)
    res = rollback_adoption(args.rollback) if g("rollback") else adopt_existing_mo2(
        **{k: g(v) for k, v in _ADOPT_CLI_MAP}, **{k: bool(g(k)) for k in _ADOPT_CLI_BOOL},
    )
    print(jdump(res, indent=2, default=str))
    return 0
