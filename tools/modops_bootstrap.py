from re import compile as _re_compile
from os.path import abspath as _op_abspath, join as _op_join, normcase as _op_normcase, splitdrive as _op_splitdrive
import configparser, ctypes, datetime, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, uuid, webbrowser
from pathlib import Path
from types import SimpleNamespace
from modops_shared import (
    REPO_ROOT, _err, ap_d, arb_p, atomic_replace_bytes, cf, cf_end, cf_start, cfeq, cfin, cfne, enc_u, env, exi,
    extl, fmns, fmtime, fsz, g2, ga, geq, gin, gl, glist, gmap, gne, gnum, gs, gseq, gt1, hash_file,
    is_cloud_reparse, is_dict, is_list, is_text, isd, isd_ns, isf, j0, jc, leq, lg, lgt, lle, load_consts, m2, mk,
    mkdirs, nany, ncf, ndict, nexi, ng, nisd, nisf, nsw, nsym, nv, nx, owner_texts, pf, process_start, push,
    read_json, read_json_dict, read_json_or, rtext, say, scf, sfx_p, sl, sub2, text_of, uniq, unlink_ok, vapp, veq,
    vge, vget, vi, vit, vne, vnin, vno, vok, vp, vs, vstrip, wraps, write_json,
)
from json import dumps as _jdumps
from os.path import exists as _pexi
from re import escape as _resc, fullmatch as _rfull, split as _rsplit
from urllib.parse import urlparse as _urlp
from modops_tool_engine import need
_BS = load_consts(globals(), "bootstrap")
PIN_FILE = REPO_ROOT / 'config/bootstrap-lock.json'
GAME_DIR = Path("steamapps", "common", "Skyrim Special Edition")
SKYRIM_KEYS = tuple(tuple(r) for r in _BS["skyrim_keys"])
PREFS_KEYS = tuple(tuple(r) for r in _BS["prefs_keys"])
class BootstrapError(RuntimeError): pass
def _need(cond, msg): need(cond, msg, BootstrapError)
def _folded(path): return _op_normcase(os.path.realpath(str(path))).rstrip("\\/")
def is_onedrive_path(path):
    if not path: return False
    if any((c := scf(p)) == "onedrive" or c.startswith("onedrive - ") for p in _rsplit(r"[\\/]+", str(path)) if p.strip()): return True
    norm = _op_normcase(_op_abspath(str(path))).rstrip("\\/")
    for k in _ONEDRIVE_ENV_KEYS:
        if (root := env(k)) and (b := _op_normcase(_op_abspath(root)).rstrip("\\/")) and (norm == b or norm.startswith(b + os.sep)):
            return True
    return False
def under_any(path, roots):
    target = _folded(path)
    return nx((r for r in roots if (b := _folded(r) if r else "") and (target == b or target.startswith(b + os.sep))))
def _unsafe_name(name): return name in _QT15 or bool(_QR101.search(name))
def _read_text(path): return rtext(Path(path), "utf-8-sig") if os.path.isfile(path) else None
def _owner_click(pin): return pin.get("owner_click") or (_urlp(pin["url"]).hostname or "").endswith("nexusmods.com")
def deepest_mod_path_length(mo2_root): return len(str(Path(mo2_root, "mods"))) + 1 + max(DEEPEST_INSTALLED_MOD_PATH,
    INSTALL_STAGING_PREFIX + DEEPEST_MOD_RELATIVE_PATH)
def require_short_install_root(mo2_root):
    deepest = deepest_mod_path_length(mo2_root)
    limit = WINDOWS_MAX_PATH - 1
    _need(deepest <= limit, say("first_run", "path_long", mo2_root, deepest, limit, len(str(Path(mo2_root))) - (deepest - limit)))
def check_install_path_budget(mo2_root, entries=None):
    base = _op_abspath(str(mo2_root))
    mods_prefix = len(_op_join(base, "mods")) + 1
    file_rel = 212
    dir_rel = 195
    for e in (entries or ()):
        if is_dict(e):
            file_rel = max(file_rel, int(gnum(e, "max_relpath")))
            dir_rel = max(dir_rel, int(gnum(e, "max_dir_relpath")))
    mods_dir = Path(base, "mods")
    if isd(mods_dir):
        for dp, _, fns in os.walk(mods_dir):
            rel_d = os.path.relpath(dp, mods_dir)
            if rel_d != ".": dir_rel = max(dir_rel, len(rel_d))
            for fn in fns: file_rel = max(file_rel, len(_op_join(rel_d, fn)) if rel_d != "." else len(fn))
    max_file = mods_prefix + file_rel
    max_dir = mods_prefix + dir_rel
    drv = (_op_splitdrive(base)[0] or "C:").rstrip("\\/")
    return mk('ok mo2_root max_file_path max_parent_dir_path file_limit dir_limit recommended_junction',
              max_file <= 255 and max_dir <= 247, base, max_file, max_dir, 255, 247, f"{drv}\\DBW_MO2")
def _strip_nt_prefix(s):
    return ("\\\\" + s[8:]) if (s.startswith("\\\\?\\UNC\\")) else (s[4:] if s.startswith("\\\\?\\") else s)
def create_short_mo2_junction(mo2_root, *, target_drive=None, create_junction_fn=None):
    base = _op_abspath(_strip_nt_prefix(str(mo2_root)))
    drv = (target_drive or _op_splitdrive(base)[0] or "C:").rstrip("\\/").upper()
    _need(bool(_rfull(r"[A-Za-z]:", drv)), f"Invalid junction target drive: {drv!r}")
    junc = f"{drv}\\DBW_MO2"
    if scf(base) == scf(junc):
        return mk('status junction target ini_backup rewritten_keys', "OK", junc, base, None, [])
    if create_junction_fn is not None: create_junction_fn(junc, base)
    else:
        need_mk = True
        if os.path.lexists(junc):
            try: tgt = _op_abspath(_strip_nt_prefix(os.readlink(junc)))
            except OSError: tgt = None
            if tgt is not None and scf(tgt) == scf(base) and isd(junc): need_mk = False
            elif tgt is not None and nexi(junc):
                try: os.rmdir(junc)
                except OSError as exc: _need(False, f"Dangling MO2 junction cleanup failed: {exc}")
            else: _need(False, f"MO2 junction path already occupied by a different target: {junc}")
        if need_mk:
            try: __import__("_winapi").CreateJunction(base, junc)
            except (ImportError, OSError) as exc: _need(False, f"MO2 junction creation failed: {exc}")
    ini = Path(base, "ModOrganizer.ini")
    bak = None
    rewritten = []
    if isf(ini):
        raw = ini.read_bytes()
        try: text = raw.decode("utf-8-sig")
        except UnicodeDecodeError: text = raw.decode("mbcs" if os.name == "nt" else "latin-1")
        new_dbl = junc.replace("\\", "\\\\")
        new_fwd = sl(junc)
        tail = r'(?=$|[\\/"\'\s,;)])'
        pat_dbl = _re_compile(_resc(base.replace("\\", "\\\\")) + tail, re.I)
        pat_one = _re_compile(f"(?:{_resc(sl(base))}|{_resc(base)}){tail}", re.I)
        sec = ""
        out = []
        has_base_dir = False
        settings_idx = None
        for ln in text.splitlines(keepends=True):
            s = ln.strip()
            if wraps(s, "[", "]"):
                sec = scf(s[1:-1])
                if sec == "settings": settings_idx = len(out) + 1
            elif "=" in ln:
                k, eq, v = ln.partition("=")
                kl = scf(k)
                if sec == "settings" and kl == "base_directory": has_base_dir = True
                if sec == "customexecutables" or kl in _MO2_INI_KEYS:
                    if (nv := pat_one.sub(lambda _: new_fwd, pat_dbl.sub(lambda _: new_dbl, v))) != v:
                        rewritten.append(f"{sec}.{k.strip()}" if sec else k.strip())
                        ln = k + eq + nv
            out.append(ln)
        if not has_base_dir:
            nl = "\r\n" if "\r\n" in text else "\n"
            if settings_idx is not None: out.insert(settings_idx, f"base_directory={new_fwd}{nl}")
            else: out.extend(([nl] if out and not out[-1].endswith(("\n", "\r")) else []) + [f"[Settings]{nl}", f"base_directory={new_fwd}{nl}"])
            rewritten.append("settings.base_directory")
        if rewritten:
            bak = Path(base, f"ModOrganizer.ini.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            arb_p(bak, raw)
            arb_p(ini, enc_u(j0(out)))
    return mk('status junction target ini_backup rewritten_keys', "OK", junc, base, str(bak) if bak else None, rewritten)
def version_tuple(value): return tuple(int(n) for n in _QR102.findall(str(value)))
def _kinds(exc): return {c.__name__ for e in (exc, ga(exc, "reason")) for c in type(e).__mro__}
def offline_reason(exc):
    names = _kinds(exc)
    if "SSLCertVerificationError" in names: return say("first_run", "clock", f"{datetime.datetime.now():%Y-%m-%d %H:%M}")
    if getattr(exc, "code", 500) < 500: return  # HTTPError: the publisher refused
    return say("first_run", "offline") if names & _QT14 else (say("first_run", "scanner") if "PermissionError" in names else None)
class VdfError(ValueError): pass
def _tokens(text):
    pos = 0
    while pos < len(text):
        if (m := _TOKEN.match(text, pos)) is None: raise VdfError("unterminated string")
        pos = m.end()
        if (_c0 := m[1]): yield _c0, _c0
        elif vok(m, 2): yield "s", _QR103.sub(lambda e: _ESCAPES.get(e[1], e[0]), m[2])
        elif m[3]: yield "s", m[3]
def _object(it, nested):
    out = {}
    for kind, key in it:
        if kind == "}":
            if nested: return out
            raise VdfError("unbalanced '}'")
        if kind != "s": raise VdfError("expected a key")
        kind, value = next(it, _QT104)
        if kind not in _QT13: raise VdfError(f"missing value for {key!r}")
        out[key] = _object(it, True) if kind == "{" else value
    if nested: raise VdfError("unclosed '{'")
    return out
def parse_kv(text): return _object(iter(list(_tokens(text.lstrip("\ufeff")))), False)
def kv_get(node, key):
    return None if ndict(node) else nx((v for k, v in node.items() if cfeq(k, key.casefold())))
def _vdf(path):  # Steam rewrites these files while it runs: a half-written one counts as absent until the next look
    try: return parse_kv(_read_text(path) or "")
    except (OSError, VdfError): return {}
def libraries(kv): return [p for k, v in (kv_get(kv, "libraryfolders") or {}).items() if k.isdigit() and is_text(p := v if is_text(v) else kv_get(v,
    "path")) and p.strip()]
def steam_libraries(steam_roots):
    found = []
    for steam in map(Path, steam_roots): found += [steam, *(Path(p) for d in _QT12 for p in libraries(_vdf(steam / d / "libraryfolders.vdf")))]
    return uniq(found)
def _manifest(library): return library / "steamapps" / f"appmanifest_{STEAM_APP_ID}.acf"
def app_state(library): return state if str(kv_get(state := kv_get(_vdf(_manifest(library)), "AppState"), "appid")) == STEAM_APP_ID else {}
def game_ready(game):  # a copy outside Steam has no manifest and counts as complete
    if nisf(game / "SkyrimSE.exe"): return False
    state = app_state(game.parents[2]) if lgt(game.parents, 2) else {}
    return not state or bool(int(str(kv_get(state, "StateFlags") or FULLY_INSTALLED)) & FULLY_INSTALLED)
def discover_game(steam_roots):
    for library in steam_libraries(steam_roots):
        folder = text_of(kv_get(app_state(library), "installdir"))
        if not _unsafe_name(folder) and game_ready(game := library / 'steamapps/common' / folder): return game.resolve()
    return
def click_cost(catalogue, size):
    import modops_size as z
    small = z.smoke_names(catalogue)
    policy = z.size_policy(catalogue)
    rows = [e for e in catalogue["entries"] if gt1(e, "enabled") and (z.tier_of(e, policy) <= size if size else cfin(e["name"], small))]
    return len({(e.get("modid"), e.get("fileid")) for e in rows if geq(e, "kind", "nexus")}), sum(gnum(e, "archive_size_bytes") for e in rows) / 2 ** 30
def scan_drives(roots, profile, *, depth=4):
    profiles = []
    games = []
    level = [Path(r) for r in roots]
    for _ in range(depth + 1):
        below = []
        for folder in level:
            try: inside = {ncf(e): e for e in os.scandir(folder)}
            except OSError: continue
            if "modorganizer.exe" in inside:
                if all(isf((at := folder / "profiles" / profile).joinpath(n)) for n in _QT11): profiles.append(at)
                continue
            if "steamapps" in inside and app_state(folder) and game_ready(game := folder / GAME_DIR): games.append(game)
            below += [Path(e.path) for name, e in inside.items() if name not in SCAN_SKIP and vnin(name, 0, "$.") and isd_ns(e) and not e.is_junction()]
        level = below
    return profiles, games
def tested_at(profile_dir):  # newest complete test first, then the newest go
    def at(name): return fmtime(p) if isf(p := profile_dir / name) else 0
    return geq(read_json_dict(profile_dir / "modops-verify.json"), "result", "VERIFY_PASS") and at("modops-verify.json"), at("modops-size.json")
def set_ini(text, section, key, value):
    lines = text.splitlines()
    sec = None
    at = None
    end = None
    for i, line in enumerate(lines):
        s = line.strip()
        if wraps(s, "[", "]"):
            sec = scf(s[1:-1])
            if sec == section.casefold(): end = i + 1
        elif sec == section.casefold():
            end = i + 1 if s else end
            if scf(s.partition("=")[0]) == key.casefold(): at = i
    if at is not None: lines[at] = f"{key}={value}"
    elif end is not None: lines.insert(end, f"{key}={value}")
    else: lines += ([""] if lines else []) + [f"[{section}]", f"{key}={value}"]
    return "\r\n".join(lines) + "\r\n"
def known_folder(folder_id, fallback):
    if os.name != "nt": return Path(fallback)
    got = __import__("modops_win32").known_folder(folder_id)
    _need(got is not None, "Windows known-folder lookup failed")
    return got
def _reg_query(hive, key, name, *, wow64=0):
    import winreg
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | wow64) as h: return winreg.QueryValueEx(h, name)[0]
    except OSError: return
def _hklm(key, name, view=0x0100):  # KEY_WOW64_64KEY; 0x0200 reads the 32-bit view
    import winreg
    return _reg_query(winreg.HKEY_LOCAL_MACHINE, key, name, wow64=view)
class NativeOps:
    def steam_roots(self):
        import winreg
        roots = [_reg_query(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                *(_hklm(rf"SOFTWARE\{k}Valve\Steam", "InstallPath", 0) for k in _QT950)]
        return [r for r in roots if r is not None]
    def documents(self): return known_folder("FDD39AD0-238F-46AF-ADB4-6C85480369C7", Path.home() / "Documents")
    def downloads(self): return known_folder("374DE290-123F-4565-9164-39C4925E467B", Path.home() / "Downloads")
    def runtime_version(self, exe): return __import__("modops").file_version(exe)
    def extract(self, archive, destination, seven_zip): __import__("modops").extract(archive, destination, seven_zip)
    def snapshot(self, context, game_files): return __import__("modops").snapshot(context, game_files=game_files)
    def download(self, url, target, sha256=None):
        import modops_net  # S-1: pinned, proxy-free, redirect-revalidated gateway
        try: modops_net.fetch_to_file(url, str(target), sha256=sha256, hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "DragonBreak-Workshop"}, timeout=120)
        except modops_net.NetRefused as exc: raise BootstrapError(f"download refused: {exc}") from None
    def pc(self): return __import__("modops_hardware").pc_facts()
    def smart_app_control(self): return _hklm(r"SYSTEM\CurrentControlSet\Control\CI\Policy", "VerifiedAndReputablePolicyState") == 1  # 1: on, 2: still evaluating
    def writable(self, folder):
        try:
            mkdirs(Path(folder))
            with tempfile.TemporaryFile(dir=folder): return True
        except OSError: return False
    def steam_user(self):
        import winreg
        pid, user = (_reg_query(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess", n) for n in _QT10)
        return (user or 0) if pid and process_start(pid) is not None else None
    def start(self, exe): subprocess.Popen([str(exe)], cwd=exe.parent, close_fds=True)
    def open_uri(self, uri): os.startfile(uri)
    def attended(self): return __import__("modops_elevate").console_interactive()
    def set_clipboard(self, text): subprocess.run(["clip.exe"], input=text, text=True, timeout=30, check=True)
    def provision_host(self, b):
        import modops_elevate as el
        s = b.settings
        def installers(plan):
            out = {}
            for name in (n for n in el.INSTALLERS if n in plan):
                pin = b._pin(name)
                target = b.cache / b._pin(name)["filename"]
                try: exe = b.acquire(name)
                except BootstrapError as exc: print('[preflight] FAIL {}: {}'.format(name, exc), flush=True)  # one refused file must not hide the rest
                else:
                    if exe != target: arb_p(target, exe.read_bytes())
                    out[name] = {"path": str(target), "sha256": pin["sha256"], "filename": pin["filename"]}
            return out
        res = el.run(ask := SimpleNamespace(project_root=str(b.project), game_root=s["game_root"], mo2_root=s["mo2_root"], cache_root=s.get("download_cache_dir"), backup_dir=s["backup_dir"], steam_dir=b.steam_dir(), installers=installers,
                                     vcredist_ok=lambda: self.vcredist_installed(b._pin("vcredist")["version"])))
        state = res["state"]
        wait = glist(res, "reboot_reasons")
        for name in owner_texts()["steps"]:
            if gin(state, name, _QT951) and name not in wait and (name,
                    state[name]) != _QT952: print('[preflight] WARN {}: {}'.format(name, say('steps', name)), flush=True)
        _need("media_pack" not in wait, say("first_run", "reboot"))
        lost = [n for n in INSTALL_PAGES if geq(state, n, "MISSING")]
        _need(not lost or gne(res, "exit_code", 22), say("first_run", "components", say("pc", "and").join(lost), res.get("status")))  # 22: nobody said Yes
        for name in lost: self.open_uri(INSTALL_PAGES[name])
        host = el.NativeHost(ask)
        b.wait(lambda: say("first_run", "by_hand", say("pc", "and").join(left)) if (left := [n for n in lost if getattr(host, n)() == "MISSING"]) else None)
        try: ensure_dotnet(b.context, ops=SimpleNamespace(download=b.download, extract=self.extract))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc: print(f"[preflight] FAIL dotnet: {exc}", flush=True)
        return {"elevation": res.get("status"), "state": state, **({} if el.under_test_runner() else self.optimize_host(b))}  # tests never mutate the live OS
    def optimize_host(self, b):  # hardware report, then snapshot-first OS tuning (per-app Auto-HDR off only under HDR)
        s = b.settings
        hw = __import__("modops_hardware")
        try:
            hctx = SimpleNamespace(catalogue=str(b.project / 'config/modlist-catalog.json'), profile_dir=str(Path(s["mo2_root"], "profiles", b.profile)),
                game=vp(s, "game_root"), mo2=vp(s, "mo2_root"), proxy_report=None)
            rep = hw.build_hardware_report(hctx, write=True)
            opt = hw.apply_os_optimization(hctx, dry_run=False, fix_autohdr=bool(g2(rep, "display", "hdr_active")))
            driver = gmap(rep, "driver")
            hags = gmap(gmap(gmap(opt, "audit"), "checks"), "hags")
            if driver.get("old"): print("[preflight] WARN driver: " + say("first_run", "driver_old", driver["date"], driver.get("url") or say("first_run", "driver_site")), flush=True)
            if g2(rep, "gpu", "fg_supported") and gin(hags, "status", _QT9): print(f"[preflight] WARN hags: {say('steps', 'hags')}", flush=True)
            return {"hardware": rep.get("recommendations"), "os_optimization": {"steps": lg(opt, "steps"), "summary": g2(opt, "audit", "summary")}}
        except Exception as exc: return {"os_optimization": {"error": _err(exc)}}
    def vcredist_installed(self, minimum):
        inst, ver = (_hklm(r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64", n) for n in _QT8)
        return inst == 1 and ver is not None and version_tuple(ver) >= version_tuple(minimum)
    def open_page(self, path, browser=None):
        uri = path.resolve().as_uri()
        exe = Path(str(browser)) if browser else None
        if exe and exe.is_absolute() and extl(exe) == ".exe" and isf(exe):
            try:
                subprocess.Popen([str(browser), uri], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                return
            except OSError: pass
        elif browser: print(f"WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
        webbrowser.open(uri)
_CLOUD_ATTR_MASK = 0x00441000  # RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN | OFFLINE
def _reparse_tag(path): return __import__("modops_win32").reparse_tag(path)
def is_onedrive_cloud_placeholder(path):
    p = Path(path)
    try: st = os.lstat(p)
    except OSError: return False
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & _CLOUD_ATTR_MASK: return True
    if not is_cloud_reparse(p, st): return False
    tag = getattr(st, "st_reparse_tag", 0) or _reparse_tag(p)
    part = __import__("modops_win32").cf_placeholder_partial(attrs, tag)
    return bool(part) if part is not None else False
def hydrate_onedrive_saves(saves_dir, dest_saves_dir, *, timeout_s=30.0, hydrate_fn=None):
    src_root = Path(saves_dir)
    dst_root = Path(dest_saves_dir)
    hyd = hydrate_fn or __import__("modops_win32").cf_hydrate_placeholder
    hydrated = []
    copied = []
    failed = []
    hashes = {}
    add_fail = lambda nm, code, err, we=None: ap_d(failed, 'file code error winerror', nm, code, err, we)
    if nisd(src_root): return mk('status local_saves hydrated copied failed hashes', "OK", True, hydrated, copied, failed, hashes)
    mkdirs(dst_root)
    for p in (x for x in sorted(src_root.iterdir()) if isf(x) and extl(x) in (".ess", ".skse")):
        if is_onedrive_cloud_placeholder(p):
            try:
                res = hyd(p, timeout_s=timeout_s)
                if res is False or (is_dict(res) and ng(res, "ok")):
                    add_fail(p.name, "HYDRATION_FAILED", gs(res, "error") if is_dict(res) else "hydrate returned False",
                             res.get("winerror") if is_dict(res) else None)
                    continue
                hydrated.append(p.name)
            except OSError as exc:
                add_fail(p.name, "HYDRATION_FAILED", str(exc), ga(exc, "winerror"))
                continue
        try:
            data = p.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            arb_p(dst := dst_root / p.name, data)
            if hash_file(dst) != sha:
                unlink_ok(dst)
                add_fail(p.name, "COPY_VERIFY_FAILED", f"Save copy SHA-256 mismatch: {p.name}")
                continue
            copied.append(p.name)
            hashes[p.name] = sha
        except OSError as exc: add_fail(p.name, "COPY_FAILED", str(exc), ga(exc, "winerror"))
    fail_stems = {vp(f, "file").stem.casefold() for f in failed}
    for nm in list(copied):
        if cfin(Path(nm).stem, fail_stems):
            unlink_ok(dst_root / nm)
            copied.remove(nm)
            hashes.pop(nm, None)
            add_fail(nm, "PAIR_INCOMPLETE", f"Companion save failed for {nm}")
    st = "OK" if not failed else ("PARTIAL" if copied else "FAILED")
    return mk('status local_saves hydrated copied failed hashes', st, st == "OK", hydrated, copied, failed, hashes)
def _is_dbw_junction(part, st):
    tag = getattr(st, "st_reparse_tag", 0) or _reparse_tag(part)
    return tag == 0xA0000003 and part.parent == Path(part.anchor) and scf(part.name) == "dbw_mo2"
def _regular(path, *, allow_cloud_leaf=False):
    for part in (path, *path.parents):
        if part == Path(part.anchor): continue
        if part.is_symlink(): _need(False, f"Link/reparse point refused: {part}")
        if os.path.lexists(part) and (getattr(st := part.lstat(), "st_file_attributes", 0) & 0x400):
            if not (((part != path or allow_cloud_leaf) and is_cloud_reparse(part, st)) or (part != path and _is_dbw_junction(part, st))):
                _need(False, f"Link/reparse point refused: {part}")
    return isf(path)
def isolated_dotnet_env(tools_dir, major, base_env=None):
    root = Path(tools_dir, f"dotnet{int(major)}")
    src = os.environ if base_env is None else base_env
    cur_p = nx((v for k, v in src.items() if scf(k) == "path" and v)) or ""
    env_d = {k: v for k, v in src.items() if scf(k) not in _DOTNET_ENV_SCRUB}
    env_d["PATH"] = f"{root}{os.pathsep}{cur_p}" if cur_p else str(root)
    env_d.update(DOTNET_ROOT=str(root), DOTNET_MULTILEVEL_LOOKUP="0")
    return env_d
def ensure_isolated_dotnet(ctx, major=10, *, ops=None, pin=None, desktop=True):
    el = __import__("modops_elevate")
    tools_dir = Path(ga(ctx, "tools") or m2(ctx, "tools"))
    root = tools_dir / f"dotnet{int(major)}"
    found = el.dotnet_root_for(major, root, desktop=desktop, allow_system=False)
    if found is None:
        if pin is None:
            arts = gmap(read_json(PIN_FILE), "artifacts")
            pin = arts.get(f"dotnet{major}_desktop") or arts.get(f"dotnet{major}") or (arts.get("dotnet") if int(major) == 10 and not desktop else None)
        _need(is_dict(pin), f"No verified pin for isolated .NET {major} runtime at {root}")
        can_upgrade = desktop and el.dotnet_root_for(major, root, desktop=False, allow_system=False) == root
        _need(can_upgrade or not (_regular(root) or exi(root)), f"{root} exists without a .NET {major} runtime; delete it, then retry")
        mkdirs(root.parent)
        with tempfile.TemporaryDirectory(prefix=f".dotnet{major}-", dir=root.parent) as tmp:
            archive = Path(tmp, pin["filename"])
            stage = Path(tmp, "dotnet")
            (ops := ops or NativeOps()).download(pin["url"], archive, sha256=pin["sha256"])
            ops.extract(archive, stage, None)
            rt_dir = "Microsoft.WindowsDesktop.App" if desktop else "Microsoft.NETCore.App"
            _need(isf(stage / "dotnet.exe") and any((stage / "shared" / rt_dir).glob(f"{int(major)}.*")),
                  f"Unexpected .NET {major} runtime archive layout")
            if can_upgrade:
                prev_dir = Path(tmp, "prev")
                os.replace(root, prev_dir)
                try: os.replace(stage, found := root)
                except OSError:
                    os.replace(prev_dir, root)
                    raise
            else: os.replace(stage, found := root)
    return found, isolated_dotnet_env(tools_dir, major)
def _steam_has_login(steam_dir):
    users = kv_get(_vdf(Path(steam_dir, 'config/loginusers.vdf')), "users")
    return is_dict(users) and any(is_dict(v) and v for v in users.values())
def _ini_general(text):
    sec = None
    out = {}
    for raw in text.splitlines():
        s = raw.strip()
        if wraps(s, "[", "]"): sec = scf(s[1:-1])
        elif sec == "general" and "=" in s and nsw(s, _QT108):
            k, _, v = s.partition("=")
            out[scf(k)] = scf(_rsplit(r"\s*[;#]", v, maxsplit=1)[0])
    return out
def ensure_dotnet(ctx, *, ops=None, pin=None):  # returns DOTNET_ROOT and exports it to the tools this process starts; never needs UAC
    root, pin = m2(ctx, 'tools/dotnet'), pin or sub2(read_json(PIN_FILE), "artifacts", "dotnet")
    if (found := __import__("modops_elevate").dotnet10_root(root, Path(__file__).with_name("dotnet"))) is None:
        _need(not (_regular(root) or exi(root)), f"{root} exists without a .NET 10 runtime; delete it, then start again")
        mkdirs(root.parent)
        with tempfile.TemporaryDirectory(prefix=".dotnet-", dir=root.parent) as tmp:
            archive = Path(tmp, pin["filename"])
            stage = Path(tmp, "dotnet")
            (ops := ops or NativeOps()).download(pin["url"], archive, sha256=pin["sha256"])
            ops.extract(archive, stage, None)  # refuses links and path traversal
            _need(all((stage / p).is_file() for p in ("dotnet.exe", f"shared/Microsoft.NETCore.App/{pin['version']}/coreclr.dll")), "Unexpected .NET runtime archive layout")
            os.replace(stage, found := root)
    os.environ["DOTNET_ROOT"] = str(found)
    return found
class Bootstrap:
    def __init__(self, project, *, ops=None, pins=None, profile="ModOps-Main", clock=time.monotonic, sleep=time.sleep, wait_seconds=OWNER_WAIT_SECONDS):
        self.project, self.ops = Path(project).resolve(), ops or NativeOps()
        self.pins = pins if pins is not None else read_json(PIN_FILE)
        _need(not _unsafe_name(profile or ""), "Invalid bootstrap profile")
        work = self.project / ".bootstrap"
        self.profile, self.cache, self.state_path, self.staging = profile, work / "downloads", work / "state.json", work / "staging"
        self.clock, self.sleep, self.wait_seconds, self.best, self.plan, self.asked = clock, sleep, wait_seconds, None, None, None
        self.receipt, self.seven_zip = {"schema": "dragonbreak.bootstrap.v1", "artifacts": [], "snapshots": []}, None
    def wait(self, status, every=5):
        said = None
        limit = 0
        while (now := status()) is not None:
            if now != said:
                said = now
                limit = self.clock() + self.wait_seconds
                print(f"[bootstrap] {now}", flush=True)
            _need(self.clock() < limit, say("first_run", "too_long", now))
            self.sleep(every)
    def _pin(self, name):
        pin = sub2(self.pins, "artifacts", name)
        parsed = _urlp(pin["url"])
        _need(parsed.scheme == "https" and not parsed.username and not parsed.password and _rfull(r"[0-9a-f]{64}", gs(pin,
                "sha256")) and _rfull(r"[A-Za-z0-9_.-]+", gs(pin, "filename")), f"Invalid bootstrap pin: {name}")
        return pin
    def _verified(self, path, pin): return _regular(path, allow_cloud_leaf=True) and hash_file(path) == pin["sha256"]
    def find_archive(self, name):
        pin = self._pin(name)
        seen = set()
        modid = (m[1] if (m := _QR111.search(gs(pin, "url"))) else None)
        partials = _QT7
        def _ok(cand, skip):
            try: return self._verified(cand, pin)
            except (BootstrapError, OSError) as exc:
                if not skip and isinstance(exc, BootstrapError): raise
                return False
        extra = []
        try:
            if dl_s := self.settings.get("downloads_dir"):
                ns = SimpleNamespace(downloads=Path(dl_s), mo2=Path(m) if (m := self.settings.get("mo2_root")) else None)
                extra = [(p, True) for p in __import__("modops")._browser_download_dirs(ns)]
        except (ImportError, OSError, AttributeError): pass
        folders = [(self.cache, False), (Path(self.settings["downloads_dir"]), False), (Path(self.ops.downloads()), True), *extra]
        prefixes = tuple(v.casefold() for v in pin.get("filename_prefixes", [vp(pin, "filename").stem]))
        mid_rx = _re_compile(rf"-{_resc(modid)}-(?:[0-9a-z._]+-)+\d{{8,12}}\.(?:7z|zip|rar)$") if modid else None
        for folder, skip_link in folders:
            if folder in seen: continue
            seen.add(folder)
            if _ok(cand := folder / pin["filename"], skip_link): return cand
            try:
                entries = sorted(
                    (p for p in (folder.iterdir() if isd(folder) else ()) if not cf_end(p.name, partials)),
                    key=lambda p: fmns(p) if exi(p) else 0, reverse=True,
                )
            except OSError: continue
            for cand in entries:
                if cf_start(cand.name, prefixes) and _ok(cand, skip_link): return cand
            for cand in entries if mid_rx else ():
                if mid_rx.search(ncf(cand)) and _ok(cand, True): return cand
        return
    def download(self, url, target, sha256=None):
        opened = []
        def status():
            try: self.ops.download(url, target, sha256=sha256)
            except Exception as exc:
                if isinstance(exc, BootstrapError) or (why := offline_reason(exc)) is None: raise
                if "SSLCertVerificationError" in _kinds(exc) and not opened: opened.append(self.ops.open_uri("ms-settings:dateandtime"))
                return why
        self.wait(status, 15)
    def acquire(self, name):
        pin = self._pin(name)
        found = self.find_archive(name)
        if not found and _owner_click(pin): found = self.await_clicks([name]) or self.find_archive(name)
        if not found:
            host = _urlp(pin["url"]).hostname or ""
            _need(host in DOWNLOAD_HOSTS, f"Unapproved official download host: {host}")
            _regular(self.cache)
            mkdirs(self.cache)
            _c0 = pin['filename']
            tmp = self.cache / '{}.{}.download'.format(_c0, uuid.uuid4().hex)
            try:
                self.download(pin["url"], tmp, sha256=pin["sha256"])
                _need(self._verified(tmp, pin), f"SHA-256 mismatch for {_c0}")
                os.replace(tmp, found := self.cache / _c0)
            finally: unlink_ok(tmp)
        vapp(self.receipt, "artifacts", mk('name url sha256 path', name, pin["url"], pin["sha256"], str(found)))
        return found
    def owner_page(self, names):
        rows = ['<li><a href="{}">{}</a><br>{}<br>SHA-256: {}</li>'.format(html.escape(pin["url"], quote=True),
                html.escape(name + " " + pin["version"]), html.escape(pin["filename"]), pin["sha256"]) for name in names for pin in (self._pin(name),)]
        page = Path(self.settings["downloads_dir"], "modops-bootstrap-downloads.html")  # DragonBreak.exe opens it by this name
        _regular(page)
        def page_text(key): return say("first_run", "page_" + key)
        content = '<!doctype html><html lang={}><meta charset=utf-8><title>{}</title><h1>{}</h1><p>{}</p><ul>'.format(page_text('lang'),
                page_text('title'), page_text('head'), page_text('text')) + j0(rows) + "</ul>"
        arb_p(page, enc_u(content))
        return page
    def ask_clicks(self, names):
        if not (missing := [n for n in names if not self.find_archive(n)]): return
        page = str(self.owner_page(missing))
        print(f"[bootstrap] Owner download required: {page}", flush=True)  # DragonBreak.exe reads this line
        if missing != self.asked: self.ops.open_page(Path(page), env("MODOPS_BROWSER") or self.settings.get("browser"))
        self.save_state(status="WAITING_OWNER_DOWNLOADS", missing=missing, receipt=self.receipt)
        self.asked = missing
    def await_clicks(self, names):
        self.ask_clicks(names)
        self.wait(lambda: say("first_run", "clicks", jc(left)) if (left := [n for n in names if not self.find_archive(n)]) else None, 1)
    def packages(self): return [("skse", SKSE_FILES)] + [(p["artifact"], p["files"]) for p in gl(self.pins, "root_packages")]
    def clicks(self): return [n for n, files in self.packages() if _owner_click(self._pin(n)) and not self._present(files)]
    def load_settings(self):
        path = self.project / 'config/local-settings.json'
        _need(nexi(path) or _regular(path), "Unsafe local-settings.json")
        _need(is_dict(settings := (read_json(path) if exi(path) else {})), "local-settings.json must contain an object")
        return path, settings
    def await_drives(self):
        saved = [Path(v) for k, v in vit(self.load_settings(), 1) if k in ("mo2_root", "game_root", "game_data", *KEPT_SETTINGS) and is_text(v)]
        def gone(): return sorted({p.drive for p in saved if p.drive and not _pexi(p.anchor)})
        self.wait(lambda: say("first_run", "drive_gone", jc(d)) if (d := gone()) else None)
    def take_over(self):
        path, settings = self.load_settings()
        if (mo2 := settings.get("mo2_root")) and isd(Path(mo2).parent): return
        profiles, games = scan_drives([d["drive"] + "\\" for d in self.ops.pc()["drives"]], self.profile)
        if games and not discover_game(self.ops.steam_roots()): settings.update(game_root=str(game := max(games, key=lambda g: version_tuple(self.ops.runtime_version(g / "SkyrimSE.exe"))[:3] == SUPPORTED_RUNTIME)), game_data=str(game / "Data"))
        if profiles:
            mo2 = (best := max(profiles, key=tested_at)).parents[1]
            lists = [p for p in (mo2 / "modops").glob("modlist-catalog*.json") if _QR112.fullmatch(p.name)]
            snap = (read_json_dict(best / "modops-tune.json")).get("snapshot")  # installations older than this record
            known = {"catalog": str(max(lists, key=lambda p: fmtime(p)))} if lists else {}
            known |= ({"backup_dir": str(Path(snap).parent)} if snap else {}) | (gmap(read_json_dict(mo2 / 'modops/bootstrap.json'), "settings"))
            settings = {k: v for k, v in settings.items() if k not in KEPT_SETTINGS or _pexi(str(v))}
            settings.update({k: v for k, v in known.items() if k in KEPT_SETTINGS and _pexi(str(v))}, mo2_root=str(mo2))
            print("[bootstrap] " + say("first_run", "take_over", mo2), flush=True)
        if games or profiles: write_json(path, settings, indent=2, sort_keys=False)
    def check_pc(self):
        import modops_hardware as hw
        for waits, uri, text in ((lambda: vno(self.ops.pc(), "gpu"), "ms-settings:windowsupdate", say("steps", "driver")),
                (self.ops.smart_app_control, "windowsdefender://appbrowser", say("steps", "smart_app_control"))):
            if waits():
                self.ops.open_uri(uri)
                self.wait(lambda: text if waits() else None)
        pc = self.ops.pc()
        mo2 = vget(self.load_settings(), 1, "mo2_root")
        row = nx((d for d in pc["drives"] if mo2 and veq(d, "drive", Path(mo2).drive.upper()))) or hw.best_drive(pc["drives"])
        self.best = row if row and vge(row, "free_gib", GAME_GIB) else hw.best_drive(pc["drives"])  # the game goes to the drive that is judged here
        judged = row and nany((Path(mo2 or self.project / "MO2", "mods")).glob("*"))  # an installed list already holds its space
        catalogue = read_json(PIN_FILE.with_name("modlist-catalog.json"))
        self.plan = hw.plan_pc(pc, scale_cfg=catalogue["scale"], free_gib=row["free_gib"] - (0 if discover_game(self.ops.steam_roots()) else GAME_GIB) if judged else None)
        _need(nv(self.plan, "refuse"), say("first_run", "nothing_done", self.plan["refuse"]))
        if not judged: return
        print(f"[bootstrap] {self.plan['text']}", flush=True)
        (first, _), (every, gib) = click_cost(catalogue, 0), click_cost(catalogue, self.plan["size"])
        print("[bootstrap] " + say("first_run", "first_step", first + 1) + (say("first_run", "later", every, f"{gib:.0f}") if self.plan["size"] else ""), flush=True)
    def home(self):
        at = self.project
        plain = str(at).isascii() and lle(str(at), PLAIN_PATH) and not is_onedrive_path(at) and not under_any(at, [Path.home()]) and self.ops.writable(at)
        return at if self.best is None or plain and at.drive.upper() == self.best["drive"] else Path(self.best["drive"] + "\\DBW")
    def discover(self, planned=None):
        path, settings = self.load_settings()
        saved = settings.get("game_root") or (str(vp(settings, "game_data").parent) if settings.get("game_data") else None)
        kept = saved and game_ready(Path(saved).resolve())
        game = Path(saved).resolve() if kept else discover_game(self.ops.steam_roots()) or planned
        if game is None: return False
        if not planned: self.ensure_files(game)
        if not planned and version_tuple(actual := self.ops.runtime_version(game / "SkyrimSE.exe"))[:3] != SUPPORTED_RUNTIME: self.fix_version(game, actual)
        if not kept: settings.update(game_root=str(game), game_data=str(game / "Data"))
        home = self.project if "mo2_root" in settings else self.home()
        defaults = mk('game_root game_data mo2_root backup_dir ini_dir', str(game), str(game / "Data"), str(home / "MO2"), str(home / "Backups"),
                settings["ini_dir"] if "ini_dir" in settings else str(Path(self.ops.documents()).resolve() / 'My Games/Skyrim Special Edition'))
        for k, v in defaults.items(): settings.setdefault(k, v)
        mo2 = Path(_op_abspath(settings["mo2_root"]))
        settings.setdefault("downloads_dir", str(mo2 / "downloads"))
        for k in (*defaults, "downloads_dir"): _need(is_text(settings[k]) and vstrip(settings, k) and Path(settings[k]).is_absolute(), say("first_run",
            "bad_setting", k))
        require_short_install_root(mo2)
        for folder in (*(() if planned else (game,)), self.project, mo2, vp(settings, "downloads_dir")): _need(self.ops.writable(folder), say("first_run", "not_writable", folder))
        self.settings, self.game = settings, game
        self.context = SimpleNamespace(game=game, mo2=mo2, ini=vp(settings, "ini_dir").resolve(), backup=vp(settings, "backup_dir").resolve(), catalogue=Path(__import__("modops").settings_catalog(settings)), profile=self.profile, profile_dir=mo2 / "profiles" / self.profile)
        if nexi(path) or read_json_or(path, encoding="utf-8") != settings: write_json(path, settings, indent=2, sort_keys=False)
        return True
    def steam_dir(self):  # a library that is already there becomes Steam's own folder, so a new Steam knows its games at once
        return str(self.game.parents[2] if lgt(self.game.parents, 2) and cfeq(self.game.parents[1].name,
                "steamapps") else Path((self.best or {"drive": self.project.drive})["drive"] + "\\Steam"))
    def steam(self): return nx((s for s in map(Path, self.ops.steam_roots()) if isf(s / "steam.exe")))
    def add_library(self, steam, library):  # a closed Steam learns a library from its own two lists
        for path in (steam / d / "libraryfolders.vdf" for d in _QT6):
            known = libraries(_vdf(path))
            if library in map(Path, known): continue
            new = [library] if known else [steam, library]
            rows = j0(('\t"{}"\n\t{{\n\t\t"path"\t\t{}\n\t}}\n'.format(i, _jdumps(str(p), ensure_ascii=False)) for i, p in enumerate(new, len(known))))
            text = _read_text(path).rstrip().removesuffix("}") if known else '"libraryfolders"\n{\n'  # the entries Steam wrote stay as they are
            arb_p(path, enc_u(f"{text}{rows}}}\n"))
    def install_game(self):
        steam = self.steam()
        drive = self.best["drive"] if self.best else self.project.drive
        _need(not self.best or vge(self.best, "free_gib", GAME_GIB), self.best and say("pc", "disk_short", f"{self.best['free_gib']:.0f}", GAME_GIB))
        there = [p for p in steam_libraries([steam]) if under_any(p, [drive + "\\"])] if steam else [Path(drive + "\\Steam")]
        writable_there = [p for p in there if self.ops.writable(p / 'steamapps/common')]
        fallback = Path(drive + "\\SteamLibrary")
        if writable_there: library = writable_there[0]
        else: library = fallback if steam and self.ops.writable(fallback / 'steamapps/common') else (there[0] if there else fallback)
        planned = library / GAME_DIR
        self.discover(planned=planned)
        self.receipt["host"] = self.ops.provision_host(self)
        self.ask_clicks(self.clicks())  # the owner is here now: all clicks first, the long download afterwards
        idle = 0
        opened = set()
        def once(uri): uri in opened or (opened.add(uri), self.ops.open_uri(uri))
        def status():
            nonlocal idle
            if discover_game(self.ops.steam_roots()): return
            if (exe := self.steam()) is None:
                once(STEAM_PAGE)
                return say("steps", "steam")
            idle, user = idle + 1, self.ops.steam_user()
            if user is None:  # closed: Steam resumes a download that its manifest calls unfinished, without asking
                if steam:
                    try: self.add_library(exe, library)
                    except PermissionError: pass
                try: mkdirs(library / "steamapps")
                except PermissionError: pass
                if _steam_has_login(exe) and nexi(acf := _manifest(library)):
                    acf_body = (
                        f'"AppState"\n{{\n\t"appid"\t\t"{STEAM_APP_ID}"\n\t"Universe"\t\t"1"\n\t"StateFlags"\t\t"1026"\n'
                        f'\t"installdir"\t\t"{GAME_DIR.name}"\n\t"AutoUpdateBehavior"\t\t"1"\n'
                        f'\t"UserConfig"\n\t{{\n\t\t"language"\t\t"english"\n\t}}\n}}\n'
                    )
                    arb_p(acf, acf_body.encode())
                if idle % 24 == 1: self.ops.start(exe / "steam.exe")
                return say("first_run", "steam_opens")
            if not user: return say("first_run", "steam_login")
            done, total = next(((int(kv_get(s, "BytesDownloaded") or 0), t) for s in map(app_state, steam_libraries([exe])) if (t := int(kv_get(s,
                    "BytesToDownload") or 0))), _QT953)
            if total: return say("first_run", "steam_loads", done * 100 // total)
            if idle >= 2 or nexi(_manifest(library)): once(f"steam://install/{STEAM_APP_ID}")
            return say("first_run", "steam_waits", drive)
        self.wait(status)
        _need(self.discover(), say("steps", "steam"))
        if self.game.resolve() != planned.resolve(): self.receipt["host"] = self.ops.provision_host(self)
    def fix_version(self, game, actual):
        def aside(name):
            if isf(old := game / name): arb_p(self.project / '.bootstrap/game-before' / actual / name, old.read_bytes())
        if isf((kept := self.project / '.bootstrap/game-1.7.104').joinpath("SkyrimSE.exe")):
            for p in kept.iterdir():
                aside(p.name)
                atomic_replace_bytes(game / p.name, p.read_bytes())
            return print("[bootstrap] " + say("first_run", "rolled_back", actual), flush=True)
        steam = self.steam()
        pins = gmap(self.pins, "game_depots")
        have = kv_get(app_state(game.parents[2]), "InstalledDepots")
        _need(steam and pins and have, say("first_run", "wrong_version", actual, say("steps", "runtime")))
        _need(self.ops.attended(), say("first_run", "updated", actual))
        done = gl(self.load_state(), "depots")  # parts that an interrupted repair already put in place
        todo = [(d, p) for d, p in pins.items() if d not in done and str(kv_get(kv_get(have, d), "manifest")) != p["manifest"]] or list(pins.items())
        for i, (depot, pin) in enumerate(todo, 1):
            folder = steam / 'steamapps/content' / f"app_{STEAM_APP_ID}" / f"depot_{depot}"
            opened = []
            ready = sfx_p(folder, ".done")
            def status():
                if isd(folder) and nexi(ready) and sum(fsz(p) for p in folder.rglob("*") if isf(p)) == pin["size"]:
                    try: folder.rename(ready)  # Windows refuses while Steam still holds one of the files
                    except OSError: pass
                if exi(ready): return
                if not opened:
                    self.ops.set_clipboard('download_depot {} {} {}'.format(STEAM_APP_ID, depot, pin['manifest']))
                    opened.append(self.ops.open_uri("steam://open/console"))
                return say("first_run", "console", actual, i, len(todo))
            self.wait(status)
            files = [p for p in ready.rglob("*") if isf(p)]
            for p in files:
                if p.parent == ready: aside(p.name)
            for p in files:
                mkdirs((dest := game / p.relative_to(ready)).parent)
                unlink_ok(dest)
                shutil.move(p, dest)
            shutil.rmtree(ready)
            self.save_state(depots=(done := [*done, depot]))
        self.save_state(depots=[])
        _need(version_tuple(now := self.ops.runtime_version(game / "SkyrimSE.exe"))[:3] == SUPPORTED_RUNTIME, say("first_run", "wrong_version", now, say("steps", "runtime")))
    def stop_updates(self):
        text = _read_text(path := _manifest(self.game.parents[2])) if lgt(self.game.parents, 2) else None
        if not text or (new := _QR114.sub(r'\1"1"', text)) == text: return
        if self.ops.steam_user() is None: atomic_replace_bytes(path, enc_u(new))
        else: print(f"[preflight] WARN auto_update: {say('steps', 'auto_update')}", flush=True)
    def _present(self, files): return all(_regular(self.game / n) for n in files)
    def ensure_files(self, game):
        def missing():
            gone = [n for n in (*REQUIRED_MASTERS, VOICES, TEXTS) if nisf(path := game / "Data" / n)]
            if TEXTS not in gone and cfne(env("MODOPS_LANG", ""), "en"):
                p = game / "Data" / TEXTS
                try:
                    if paths := __import__("modops_vfs_engine").bsa_paths(p):
                        has_zh = any(cf_end(n, "skyrim_chinese.strings") for n in paths)
                    else:
                        with p.open("rb") as f: has_zh = b"skyrim_chinese.strings" in f.read(1 << 20).lower()
                except Exception: has_zh = False
                if not has_zh: gone.append(TEXTS)
            return gone
        state = app_state(library := game.parents[2]) if lgt(game.parents, 2) else {}
        if not (gone := missing()) or not state and not set(gone) & set(REQUIRED_MASTERS): return
        _need(state, say("first_run", "masters", game / "Data", jc(gone)))
        foreign = cf(kv_get(kv_get(state, "UserConfig"), "language") or "english") != "english"
        hint = ""
        if foreign and self.ops.steam_user() is None:
            atomic_replace_bytes(acf := _manifest(library), enc_u(_QR115.sub(r'\1"english"', _read_text(acf))))
        elif foreign:
            self.ops.open_uri(f"steam://gameproperties/{STEAM_APP_ID}")
            hint = say("first_run", "voices_hint")
        self.ops.open_uri(f"steam://validate/{STEAM_APP_ID}")
        self.wait(lambda: say("first_run", "missing", say("pc", "and").join(m), hint) if (m := missing()) else None)
    def load_state(self):
        if nexi(self.state_path): return {}
        _need(_regular(self.state_path), "Unsafe bootstrap state file")
        state = read_json_or(self.state_path, {}, encoding="utf-8")
        return state if is_dict(state) and geq(state, "schema", STATE_SCHEMA) else {}
    def save_state(self, **changes):
        state = {**self.load_state(), **changes, "schema": STATE_SCHEMA}
        _regular(self.state_path)
        write_json(self.state_path, state, indent=2, sort_keys=False)
        return state
    def _step_done(self, name): self.save_state(completed=[s for s in gl(self.load_state(), "completed") if s != name] + [name], receipt=self.receipt)
    def extractor(self):
        if self.seven_zip is None: self.seven_zip = self.acquire("sevenzip")
        return self.seven_zip
    def _stage(self, name):
        archive = self.acquire(name)
        _regular(self.staging)
        mkdirs(self.staging)
        stage = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.staging))
        try:
            self.ops.extract(archive, stage, None if extl(archive) == ".zip" else self.extractor())
            return stage
        except BaseException:
            self._clean_stage(stage)
            raise
    def _clean_stage(self, stage):
        _need(nsym(stage) and stage.resolve().parent == self.staging.resolve(), "Untrusted bootstrap staging path")
        shutil.rmtree(stage)
    def _snapshot(self, files=()):
        _need(bool(snap := self.ops.snapshot(self.context, list(files))), "Bootstrap snapshot was not confirmed")
        vapp(self.receipt, "snapshots", str(snap))
        return Path(snap)
    def _ensure_profile_settings(self):
        if nisd(self.context.mo2): return
        path = pf(self.context, "settings.ini")
        if exi(path): _need(_regular(path), "Unsafe profile settings.ini")
        orig = _read_text(path) or ""
        gen = _ini_general(orig)
        if not (missing := [k for k in _QT5 if gne(gen, k.casefold(), "true")]): return
        text = orig
        for key in missing: text = set_ini(text, "General", key, "true")
        if exi(path): self._snapshot()
        atomic_replace_bytes(path, enc_u(text), make_parents=True, durable=True)
    def ensure_inis(self):
        if (missing := [n for n in GAME_INIS if not _regular(self.context.ini / n, allow_cloud_leaf=True)]):
            prefs = nx((t for t in (_read_text(self.game / s) for s in PREFS_SOURCES) if t))
            texts = {"Skyrim.ini": _read_text(self.game / "Skyrim_Default.ini"), "SkyrimPrefs.ini": prefs}
            for name in missing: _need(texts[name], f"Game-supplied source for {name} is missing")
            self._snapshot()
            screen = self.ops.pc()["display"]
            size = [("Display", k, vs(screen, v)) for k, v in _QT4 if screen.get(v)]
            for name in missing:
                text = texts[name]
                for section, key, value in SKYRIM_KEYS if name == "Skyrim.ini" else (*PREFS_KEYS, *size):
                    text = set_ini(text, section, key, value)
                atomic_replace_bytes(self.context.ini / name, enc_u(text), make_parents=True, durable=True)
                push(self.receipt, "inis", str(self.context.ini / name))
        self._ensure_profile_settings()
    def ensure_mo2(self):
        if _regular(m2(self.context, "ModOrganizer.exe")): return
        portable = m2(self.context, "portable.txt")
        portable_exists = _regular(portable)
        _need(nexi(portable) or portable_exists, "Existing portable.txt is not a regular file")
        stage = self._stage("mo2")
        try:
            _need(leq(matches := list(stage.rglob("ModOrganizer.exe")), 1), "Portable MO2 archive must contain exactly one ModOrganizer.exe")
            files = {m2(self.context, p.relative_to(matches[0].parent)): p for p in matches[0].parent.rglob("*") if isf(p)}
            for dest, path in files.items():
                _need(_regular(path), "MO2 archive contains a symlink")
                _regular(dest)
                if dest != portable or not portable_exists: _need(nexi(dest) or (_regular(dest) and hash_file(dest) == hash_file(path)),
                        f"Existing MO2 file conflicts with portable installation: {dest}")
            self._snapshot()
            for dest, path in files.items():
                if nexi(dest): arb_p(dest, path.read_bytes())
            if nexi(portable): arb_p(portable, b"")
        finally: self._clean_stage(stage)
    def configure_mo2(self):
        ini = m2(self.context, "ModOrganizer.ini")
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.optionxform = str
        if exi(ini):
            _need(_regular(ini), "Unsafe ModOrganizer.ini")
            config.read(ini, encoding="utf-8-sig")
        for s in _QT3: config.has_section(s) or config.add_section(s)
        general = config["General"]
        def qt_text(v): return sl((v[11:-1] if v.startswith("@ByteArray(") and v.endswith(")") else v).replace("\\\\", "\\")).rstrip("/")
        actual = Path(t).resolve().as_posix() if (t := qt_text(gs(general, "gamePath"))) else ""
        if actual and nisd(actual):  # a new Windows: the game now lives in another folder
            for k, v in vit(config, "customExecutables"): config["customExecutables"][k] = re.sub("(?i)^" + _resc(actual),
                    lambda _: self.game.as_posix(), v.replace("\\\\", "/"))
            general["gamePath"] = actual = ""
        _need(not actual or cfeq(actual, self.game.as_posix().rstrip("/").casefold()), say("first_run", "other_game"))
        _need(gin(general, "gameName", _QT2), "Existing MO2 instance manages a different game")
        _need(gs(general, "game_edition") in _QT954, "Existing MO2 instance uses a conflicting game edition; expected Steam")
        setup = {k: v for k, v in (_QT117, _QT118, ("version", sub2(self.pins["artifacts"], "mo2", "version"))) if not gs(general, k)}
        general.update(setup)
        already_bound = bool(actual) and geq(general, "gameName", "Skyrim Special Edition")
        for k, v in (_QT119, ("gamePath", self.game.as_posix()), ("selected_profile", self.profile)):
            if not qt_text(gs(general, k)): general[k] = v
        config["Settings"].setdefault("base_directory", self.context.mo2.as_posix())
        exes = config["customExecutables"]
        loader = (self.game / SKSE_FILES[0]).as_posix()
        size = int(exes.get("size", "0"))
        if (registered := (skse_i := nx((i for i in range(1, size + 1) if geq(exes, f"{i}\\title", "SKSE")))) is not None):
            binary = qt_text(gs(exes, f"{skse_i}\\binary"))
            _need(binary and cfeq(Path(binary).resolve().as_posix(), loader.casefold()), "Existing SKSE executable points to a different loader")
        else:
            exes["size"] = str(i := size + 1)
            for k, v in (_QT120, ("binary", loader), ("workingDirectory", self.game.as_posix()), _QT121, _QT122, _QT123): exes[f"{i}\\{k}"] = v
        # MO2 spawn.cpp confirmStartSteam: "steamQuery/<program>", 16384 = QMessageBox::Yes. With Steam closed it starts Steam instead of asking.
        steam_answered = (steam := "steamQuery\\" + SKSE_FILES[0]) in config["DialogChoices"]
        config["DialogChoices"].setdefault(steam, "16384")
        self._ensure_profile_settings()
        if registered and already_bound and not setup and steam_answered: return
        snap = self._snapshot()
        if exi(ini): atomic_replace_bytes(snap / "bootstrap-ModOrganizer.ini", ini.read_bytes())
        from io import StringIO
        config.write(buf := StringIO(), space_around_delimiters=False)
        arb_p(ini, enc_u(buf.getvalue()))
    def install_root_archive(self, name, required):
        _need(nany((_unsafe_name(fn or "") for fn in required)), "Root archive pin contains an unsafe target name")
        if self._present(required): return
        stage = self._stage(name)
        try:
            files = {}
            for fn in required:
                _need(leq(matches := [p for p in stage.rglob(fn) if _regular(p)], 1), f"{name} archive must contain exactly one {fn}")
                files[fn] = matches[0]
            if name == "skse":
                scripts = files["skse64_loader.exe"].parent / 'Data/Scripts'
                for p in scripts.rglob("*.pex"):
                    _need(_regular(p), "Unsafe SKSE script")
                    files[(Path("Data", "Scripts", p.relative_to(scripts))).as_posix()] = p
            for fn in files: _need(nexi(dest := self.game / fn) or _regular(dest), f"Existing root target is not a regular file: {dest}")
            self._snapshot(files)
            for fn, src in files.items(): arb_p(self.game / fn, src.read_bytes())
        finally: self._clean_stage(stage)
    def resume_from_state(self):
        state = self.load_state()
        if gne(state, "status", "WAITING_OWNER_DOWNLOADS"): return
        prev = state.get("receipt") if is_dict(state.get("receipt")) else {}
        self.receipt.update({k: prev[k] for k in _QT1 if is_list(prev.get(k))})
        print("[bootstrap] " + say("first_run", "resume", jc(gl(state, "missing")), jc(gl(state, "completed")) or say("first_run", "none")), flush=True)
    def prepare(self):
        self.resume_from_state()
        self.await_drives()
        self.take_over()
        self.check_pc()
        if not self.discover(): self.install_game()
        self.stop_updates()
        print("[bootstrap] " + say("first_run", "found_game"), flush=True)
        if "host" not in self.receipt: self.receipt["host"] = self.ops.provision_host(self)
        self.await_clicks(self.clicks())
        for step, fn in (("inis", self.ensure_inis), ("mo2", self.ensure_mo2)):
            fn()
            self._step_done(step)
        for pkg, files in self.packages():
            self.install_root_archive(pkg, files)
            self._step_done(pkg)
        self.configure_mo2()
        for name in KEPT_GAME:
            if isf(src := self.game / name) and nisf(copy := self.project / '.bootstrap/game-1.7.104' / name): arb_p(copy, src.read_bytes())
        self.receipt.update(status="PROVISIONED", settings={k: self.settings[k] for k in KEPT_SETTINGS if k in self.settings})
        arb_p(m2(self.context, 'modops/bootstrap.json'), (_jdumps(self.receipt, indent=2) + "\n").encode())
        self.save_state(status="PROVISIONED", missing=[], receipt=self.receipt)
        return self.receipt
    def go_sizes(self):
        saved = (read_json_dict(pf(self.context, "modops-size.json"))).get("size")
        if saved is None: self.save_state(grow_to=self.plan["size"])
        grow = self.load_state().get("grow_to")
        return ["smoke"] * (saved is None) + [str(grow)] * bool(grow) if saved in _QT124 and grow is not None else [None]
def repair_game_version(ctx, *, project=PIN_FILE.parents[1], **kw):
    old_lang = env("MODOPS_LANG")
    if lang := ga(ctx, "lang"): os.environ["MODOPS_LANG"] = str(lang)
    try:
        boot = Bootstrap(project, profile=ctx.profile, **kw)
        if version_tuple(actual := boot.ops.runtime_version(ctx.game / "SkyrimSE.exe"))[:3] != SUPPORTED_RUNTIME: boot.fix_version(ctx.game, actual)
    except (BootstrapError, OSError) as exc: return str(exc)
    finally:
        if old_lang is None: os.environ.pop("MODOPS_LANG", None)
        else: os.environ["MODOPS_LANG"] = old_lang
    return ""
def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    i = args.index("--profile") if "--profile" in args else None
    dangling = i is not None and (i + 1 >= len(args) or args[i + 1].startswith("-"))  # go --profile --size 1000
    if not args or vne(args, 0, "go") or dangling: return print("Use modops_bootstrap.py go --profile <profile> [go options]", file=sys.stderr) or 2
    profile, cli_lang = args[i + 1] if i is not None else "ModOps-Main", next((a.split("=", 1)[1] for a in args if a.startswith("--lang=")), args[args.index("--lang") + 1] if "--lang" in args and args.index("--lang") + 1 < len(args) else None)
    old_lang = env("MODOPS_LANG")
    if cli_lang in _QT0: os.environ["MODOPS_LANG"] = cli_lang
    if os.name == "nt": __import__("modops_win32").dll("kernel32").SetThreadExecutionState(0x80000001)
    try:
        (boot := Bootstrap(REPO_ROOT, profile=profile)).prepare()
        for size in [None] if "--size" in args else boot.go_sizes():
            if code := __import__("modops").main(args + (["--size", size] if size else [])): return code
        return 0
    except (BootstrapError, OSError, ValueError, KeyError) as exc:
        print(f"[bootstrap] {exc}", file=sys.stderr)
        return 2
    finally:
        if cli_lang in _QT0:
            if old_lang is None: os.environ.pop("MODOPS_LANG", None)
            else: os.environ["MODOPS_LANG"] = old_lang
if __name__ == "__main__":
    import modops_hostlock  # GUI go: provision + modops.main() must not overlap a runner or CLI go/restore/update
    if sys.argv[1:2] != ["go"] or {"-h", "--help"} & set(sys.argv): raise SystemExit(main())
    try:
        with modops_hostlock.held("bootstrap go"): code = main()
    except modops_hostlock.HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        code = 3
    raise SystemExit(code)
