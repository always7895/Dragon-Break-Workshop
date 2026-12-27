"""First run: from a new Windows to a provisioned Mod Organizer 2, before the launcher's normal go command."""
import configparser, ctypes, datetime, html, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, uuid, webbrowser
from pathlib import Path
from types import SimpleNamespace
from modops_shared import _err, atomic_replace_bytes, hash_file, process_start, read_json, read_json_or, owner_texts, say, write_json
from modops_tool_engine import need
SUPPORTED_RUNTIME, STEAM_APP_ID = (1, 7, 104), "489830"
PIN_FILE = Path(__file__).resolve().parents[1] / "config" / "bootstrap-lock.json"
WINDOWS_MAX_PATH, DEEPEST_INSTALLED_MOD_PATH, DEEPEST_MOD_RELATIVE_PATH = 260, 194, 159
INSTALL_STAGING_PREFIX = len(".modops-stage-") + 32 + len("\\unpacked\\")
DOWNLOAD_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com", "www.python.org", "download.visualstudio.microsoft.com", "builds.dotnet.microsoft.com", "download.microsoft.com", "cdn.akamai.steamstatic.com")
REQUIRED_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
VOICES = "Skyrim - Voices_en0.bsa"  # Chinese has no voices of its own; the text of every language is in Skyrim - Interface.bsa whatever Steam is set to
TEXTS, KEPT_GAME = "Skyrim - Interface.bsa", ("SkyrimSE.exe", "steam_api64.dll", "bink2w64.dll")  # what a game update replaces besides Data
SKSE_FILES, GAME_INIS = ("skse64_loader.exe", "skse64_1_7_104.dll"), ("Skyrim.ini", "SkyrimPrefs.ini")
OWNER_WAIT_SECONDS, STATE_SCHEMA = 24 * 3600, "dragonbreak.bootstrap-state.v1"
# Where a person gets what our installer could not put in, for example because another virus scanner replaced Defender.
INSTALL_PAGES = {"vcredist": "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist", "directx": "https://www.microsoft.com/download/details.aspx?id=35", "media_pack": "ms-settings:optionalfeatures"}
STEAM_PAGE, GAME_DIR = "https://store.steampowered.com/about/", Path("steamapps", "common", "Skyrim Special Edition")
GAME_GIB, FULLY_INSTALLED, PLAIN_PATH = 20, 4, 34  # the game with its download; StateFlags bit; longest project folder that still holds MO2
SCAN_SKIP = frozenset(("windows", "windows.old", "programdata", "system volume information", "recovery", "appdata", "node_modules", "steamapps", "mods"))
KEPT_SETTINGS = ("backup_dir", "tools_dir", "downloads_dir", "download_cache_dir", "catalog")  # what an installation needs besides its own folder
# What the first start through Steam would have written. CHT comes from translated plugin strings: modops_translate refuses sLanguage != ENGLISH.
SKYRIM_KEYS = (("General", "sLanguage", "ENGLISH"),)
PREFS_KEYS = (("Interface", "bDialogueSubtitles", "1"), ("Interface", "bGeneralSubtitles", "1"), ("Display", "bFull Screen", "0"), ("Display", "bBorderless", "1"))
PREFS_SOURCES = ("SkyrimPrefs.ini", "Skyrim/SkyrimPrefs.ini", "Medium.ini", "Skyrim/Medium.ini")
class BootstrapError(RuntimeError): pass
def _need(cond, msg): need(cond, msg, BootstrapError)
def _folded(path): return os.path.normcase(os.path.realpath(str(path))).rstrip("\\/")
def is_onedrive_path(path): return bool(path) and any((c := p.strip().casefold()) == "onedrive" or c.startswith("onedrive - ") for p in re.split(r"[\\/]+", str(path)) if p.strip())
def under_any(path, roots):
    target = _folded(path)
    return next((r for r in roots if (b := _folded(r) if r else "") and (target == b or target.startswith(b + os.sep))), None)
def _unsafe_name(name): return name in ("", ".", "..") or bool(re.search(r"[/\\:]", name))
def _read_text(path): return Path(path).read_text(encoding="utf-8-sig", errors="replace") if os.path.isfile(path) else None
def _owner_click(pin): return pin.get("owner_click") or (urllib.parse.urlparse(pin["url"]).hostname or "").endswith("nexusmods.com")
def deepest_mod_path_length(mo2_root): return len(str(Path(mo2_root) / "mods")) + 1 + max(DEEPEST_INSTALLED_MOD_PATH, INSTALL_STAGING_PREFIX + DEEPEST_MOD_RELATIVE_PATH)
def require_short_install_root(mo2_root):
    deepest, limit = deepest_mod_path_length(mo2_root), WINDOWS_MAX_PATH - 1
    _need(deepest <= limit, say("first_run", "path_long", mo2_root, deepest, limit, len(str(Path(mo2_root))) - (deepest - limit)))
def version_tuple(value): return tuple(int(n) for n in re.findall(r"\d+", str(value)))
def _kinds(exc): return {c.__name__ for e in (exc, getattr(exc, "reason", None)) for c in type(e).__mro__}
def offline_reason(exc):
    """Why a download has to wait, or None when waiting cannot help."""
    names = _kinds(exc)
    if "SSLCertVerificationError" in names: return say("first_run", "clock", f"{datetime.datetime.now():%Y-%m-%d %H:%M}")
    if getattr(exc, "code", 500) < 500: return None  # HTTPError: the publisher refused
    if names & {"URLError", "HTTPException", "ConnectionError", "TimeoutError", "SSLError"}: return say("first_run", "offline")
    return say("first_run", "scanner") if "PermissionError" in names else None
class VdfError(ValueError): pass
_TOKEN = re.compile(r'\s+|//[^\n]*|([{}])|"((?:\\.|[^"\\])*)"|\[\$[^\s{}"]*|([^\s{}"]+)', re.S)  # shortcut: platform conditionals ([$WIN32]) dropped
_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}
def _tokens(text):
    pos = 0
    while pos < len(text):
        if (m := _TOKEN.match(text, pos)) is None: raise VdfError("unterminated string")
        pos = m.end()
        if m[1]: yield m[1], m[1]
        elif m[2] is not None: yield "s", re.sub(r"\\(.)", lambda e: _ESCAPES.get(e[1], e[0]), m[2], flags=re.S)
        elif m[3]: yield "s", m[3]
def _object(it, nested):
    out = {}
    for kind, key in it:
        if kind == "}":
            if nested: return out
            raise VdfError("unbalanced '}'")
        if kind != "s": raise VdfError("expected a key")
        kind, value = next(it, ("eof", None))
        if kind not in ("s", "{"): raise VdfError(f"missing value for {key!r}")
        out[key] = _object(it, True) if kind == "{" else value
    if nested: raise VdfError("unclosed '{'")
    return out
def parse_kv(text): return _object(iter(list(_tokens(text.lstrip("\ufeff")))), False)
def kv_get(node, key):
    if not isinstance(node, dict): return None
    return next((v for k, v in node.items() if k.casefold() == key.casefold()), None)
def _vdf(path):  # Steam rewrites these files while it runs: a half-written one counts as absent until the next look
    try: return parse_kv(_read_text(path) or "")
    except (OSError, VdfError): return {}
def libraries(kv): return [p for k, v in (kv_get(kv, "libraryfolders") or {}).items() if k.isdigit() and isinstance(p := v if isinstance(v, str) else kv_get(v, "path"), str) and p.strip()]
def steam_libraries(steam_roots):
    found = []
    for steam in map(Path, steam_roots): found += [steam, *(Path(p) for d in ("steamapps", "config") for p in libraries(_vdf(steam / d / "libraryfolders.vdf")))]
    return list(dict.fromkeys(found))
def _manifest(library): return library / "steamapps" / f"appmanifest_{STEAM_APP_ID}.acf"
def app_state(library): return state if str(kv_get(state := kv_get(_vdf(_manifest(library)), "AppState"), "appid")) == STEAM_APP_ID else {}
def game_ready(game):  # a copy outside Steam has no manifest and counts as complete
    if not (game / "SkyrimSE.exe").is_file(): return False
    state = app_state(game.parents[2]) if len(game.parents) > 2 else {}
    return not state or bool(int(str(kv_get(state, "StateFlags") or FULLY_INSTALLED)) & FULLY_INSTALLED)
def discover_game(steam_roots):
    for library in steam_libraries(steam_roots):
        folder = str(kv_get(app_state(library), "installdir") or "")
        if not _unsafe_name(folder) and game_ready(game := library / "steamapps" / "common" / folder): return game.resolve()
    return None
def click_cost(catalogue, size):
    """(Nexus files, GiB of the downloads whose size is known) of a list; 0 is the small base list."""
    import modops_size as z
    small, policy = z.smoke_names(catalogue), z.size_policy(catalogue)
    rows = [e for e in catalogue["entries"] if e.get("enabled", True) and (z.tier_of(e, policy) <= size if size else e["name"].casefold() in small)]
    return len({(e.get("modid"), e.get("fileid")) for e in rows if e.get("kind") == "nexus"}), sum(e.get("archive_size_bytes") or 0 for e in rows) / 2 ** 30
def scan_drives(roots, profile, *, depth=4):
    """Profiles this toolkit built and complete games on the fixed drives, found by their files, never by folder names. No time limit: half a search would look like "nothing there"."""
    profiles, games, level = [], [], [Path(r) for r in roots]
    for _ in range(depth + 1):
        below = []
        for folder in level:
            try: inside = {e.name.casefold(): e for e in os.scandir(folder)}
            except OSError: continue
            if "modorganizer.exe" in inside:
                if all((at := folder / "profiles" / profile).joinpath(n).is_file() for n in ("modops-size.json", "modlist.txt")): profiles.append(at)
                continue
            if "steamapps" in inside and app_state(folder) and game_ready(game := folder / GAME_DIR): games.append(game)
            below += [Path(e.path) for name, e in inside.items() if name not in SCAN_SKIP and name[0] not in "$." and e.is_dir(follow_symlinks=False) and not e.is_junction()]
        level = below
    return profiles, games
def tested_at(profile_dir):  # newest complete test first, then the newest go
    at = lambda name: p.stat().st_mtime if (p := profile_dir / name).is_file() else 0
    return (read_json_or(profile_dir / "modops-verify.json", {}) or {}).get("result") == "VERIFY_PASS" and at("modops-verify.json"), at("modops-size.json")
def set_ini(text, section, key, value):
    lines, sec, at, end = text.splitlines(), None, None, None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip().casefold()
            if sec == section.casefold(): end = i + 1
        elif sec == section.casefold():
            end = i + 1 if s else end
            if s.partition("=")[0].strip().casefold() == key.casefold(): at = i
    if at is not None: lines[at] = f"{key}={value}"
    elif end is not None: lines.insert(end, f"{key}={value}")
    else: lines += ([""] if lines else []) + [f"[{section}]", f"{key}={value}"]
    return "\r\n".join(lines) + "\r\n"
def known_folder(folder_id, fallback):
    if os.name != "nt": return Path(fallback)
    guid, value = ctypes.create_string_buffer(uuid.UUID(folder_id).bytes_le), ctypes.c_wchar_p()
    _need(not ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(value)), "Windows known-folder lookup failed")
    try: return Path(value.value)
    finally: ctypes.windll.ole32.CoTaskMemFree(value)
def _reg_query(hive, key, name, *, wow64=0):
    import winreg
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | wow64) as h: return winreg.QueryValueEx(h, name)[0]
    except OSError: return None
def _hklm(key, name, view=0x0100):  # KEY_WOW64_64KEY; 0x0200 reads the 32-bit view
    import winreg
    return _reg_query(winreg.HKEY_LOCAL_MACHINE, key, name, wow64=view)
class NativeOps:
    def steam_roots(self):
        import winreg
        roots = [_reg_query(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"), *(_hklm(rf"SOFTWARE\{k}Valve\Steam", "InstallPath", 0) for k in ("", "WOW6432Node\\"))]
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
            Path(folder).mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder): return True
        except OSError: return False
    def steam_user(self):
        """Signed-in account, 0 when nobody is signed in, None when Steam is not running."""
        import winreg
        pid, user = (_reg_query(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess", n) for n in ("pid", "ActiveUser"))
        return (user or 0) if pid and process_start(pid) is not None else None
    def start(self, exe): subprocess.Popen([str(exe)], cwd=exe.parent, close_fds=True)
    def open_uri(self, uri): os.startfile(uri)
    def attended(self): return __import__("modops_elevate").console_interactive()
    def set_clipboard(self, text): subprocess.run(["clip.exe"], input=text, text=True, timeout=30, check=True)
    def provision_host(self, b):
        """The one UAC prompt: everything that needs rights, downloaded first and only when this PC lacks it."""
        import modops_elevate as el
        s = b.settings
        def installers(plan):
            out = {}
            for name in (n for n in el.INSTALLERS if n in plan):
                pin, target = b._pin(name), b.cache / b._pin(name)["filename"]
                try: exe = b.acquire(name)
                except BootstrapError as exc: print(f"[preflight] FAIL {name}: {exc}", flush=True)  # one refused file must not hide the rest
                else:
                    if exe != target: atomic_replace_bytes(target, exe.read_bytes(), make_parents=True)
                    out[name] = {"path": str(target), "sha256": pin["sha256"], "filename": pin["filename"]}
            return out
        res = el.run(ask := SimpleNamespace(project_root=str(b.project), game_root=s["game_root"], mo2_root=s["mo2_root"], cache_root=s.get("download_cache_dir"), backup_dir=s["backup_dir"], steam_dir=b.steam_dir(), installers=installers,
                                     vcredist_ok=lambda: self.vcredist_installed(b._pin("vcredist")["version"])))
        state, wait = res["state"], res.get("reboot_reasons") or []
        for name in owner_texts()["steps"]:
            if state.get(name) in ("MISSING", "SETTLED") and name not in wait and (name, state[name]) != ("defender_exclusions", "SETTLED"): print(f"[preflight] WARN {name}: {say('steps', name)}", flush=True)
        _need("media_pack" not in wait, say("first_run", "reboot"))
        lost = [n for n in INSTALL_PAGES if state.get(n) == "MISSING"]
        _need(not lost or res.get("exit_code") != 22, say("first_run", "components", say("pc", "and").join(lost), res.get("status")))  # 22: nobody said Yes
        for name in lost: self.open_uri(INSTALL_PAGES[name])
        host = el.NativeHost(ask)
        b.wait(lambda: say("first_run", "by_hand", say("pc", "and").join(left)) if (left := [n for n in lost if getattr(host, n)() == "MISSING"]) else None)
        try: ensure_dotnet(b.context, ops=SimpleNamespace(download=b.download, extract=self.extract))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc: print(f"[preflight] FAIL dotnet: {exc}", flush=True)
        return {"elevation": res.get("status"), "state": state, **({} if el.under_test_runner() else self.optimize_host(b))}  # tests never mutate the live OS
    def optimize_host(self, b):  # hardware report, then snapshot-first OS tuning (per-app Auto-HDR off only under HDR)
        s, hw = b.settings, __import__("modops_hardware")
        try:
            hctx = SimpleNamespace(catalogue=str(b.project / "config" / "modlist-catalog.json"), profile_dir=str(Path(s["mo2_root"]) / "profiles" / b.profile), game=Path(s["game_root"]), mo2=Path(s["mo2_root"]), proxy_report=None)
            rep = hw.build_hardware_report(hctx, write=True)
            opt = hw.apply_os_optimization(hctx, dry_run=False, fix_autohdr=bool((rep.get("display") or {}).get("hdr_active")))
            gpu, driver, hags = rep.get("gpu") or {}, rep.get("driver") or {}, ((opt.get("audit") or {}).get("checks") or {}).get("hags") or {}
            if driver.get("old"): print("[preflight] WARN driver: " + say("first_run", "driver_old", driver["date"], driver.get("url") or say("first_run", "driver_site")), flush=True)
            if gpu.get("fg_supported") and hags.get("status") in ("CHANGE", "UNKNOWN"): print(f"[preflight] WARN hags: {say('steps', 'hags')}", flush=True)
            return {"hardware": rep.get("recommendations"), "os_optimization": {"steps": len(opt.get("steps") or ()), "summary": (opt.get("audit") or {}).get("summary")}}
        except Exception as exc: return {"os_optimization": {"error": _err(exc)}}
    def vcredist_installed(self, minimum):
        inst, ver = (_hklm(r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64", n) for n in ("Installed", "Version"))
        return inst == 1 and ver is not None and version_tuple(ver) >= version_tuple(minimum)
    def open_page(self, path, browser=None):
        uri, exe = path.resolve().as_uri(), (Path(str(browser)) if browser else None)
        if exe and exe.is_absolute() and exe.suffix.lower() == ".exe" and exe.is_file():
            try:
                subprocess.Popen([str(browser), uri], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                return
            except OSError: pass
        elif browser: print(f"WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
        webbrowser.open(uri)
def _reparse_tag(path):
    if os.name != "nt": return 0
    k32 = ctypes.windll.kernel32
    find, close = k32.FindFirstFileW, k32.FindClose
    find.argtypes, find.restype = [ctypes.c_wchar_p, ctypes.c_void_p], ctypes.c_void_p
    close.argtypes, close.restype = [ctypes.c_void_p], ctypes.c_int
    class _FindDataW(ctypes.Structure):
        _fields_ = [("dw", ctypes.c_uint32 * 11), ("name", ctypes.c_wchar * 274)]
    data = _FindDataW()
    h = find(str(path).rstrip("\\/"), ctypes.byref(data))
    if h in (None, ctypes.c_void_p(-1).value): return 0
    try: return int(data.dw[9]) if data.dw[0] & 0x400 else 0
    finally: close(h)
def _is_cloud_reparse(part, st):
    if part.is_symlink(): return False
    tag = _reparse_tag(part) or getattr(st, "st_reparse_tag", 0)
    return (tag & 0xFFFF0000) == 0x90000000
def _regular(path, *, allow_cloud_leaf=False):
    for part in (path, *path.parents):
        if part == Path(part.anchor): continue
        if part.is_symlink(): _need(False, f"Link/reparse point refused: {part}")
        if part.exists() and (getattr(st := part.lstat(), "st_file_attributes", 0) & 0x400):
            if not ((part != path or allow_cloud_leaf) and _is_cloud_reparse(part, st)):
                _need(False, f"Link/reparse point refused: {part}")
    return path.is_file()
def _steam_has_login(steam_dir):
    users = kv_get(_vdf(Path(steam_dir) / "config" / "loginusers.vdf"), "users")
    return isinstance(users, dict) and any(isinstance(v, dict) and v for v in users.values())
def _ini_general(text):
    sec, out = None, {}
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"): sec = s[1:-1].strip().casefold()
        elif sec == "general" and "=" in s and not s.startswith((";", "#")):
            k, _, v = s.partition("=")
            out[k.strip().casefold()] = re.split(r"\s*[;#]", v, maxsplit=1)[0].strip().casefold()
    return out
def ensure_dotnet(ctx, *, ops=None, pin=None):  # returns DOTNET_ROOT and exports it to the tools this process starts; never needs UAC
    root, pin = Path(ctx.mo2) / "tools" / "dotnet", pin or read_json(PIN_FILE)["artifacts"]["dotnet"]
    if (found := __import__("modops_elevate").dotnet10_root(root, Path(__file__).with_name("dotnet"))) is None:
        _need(not (_regular(root) or root.exists()), f"{root} exists without a .NET 10 runtime; delete it, then start again")
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".dotnet-", dir=root.parent) as tmp:
            archive, stage = Path(tmp) / pin["filename"], Path(tmp) / "dotnet"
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
        """Until status() has nothing more to say. A new sentence is shown once and restarts the limit, so progress never times out."""
        said, limit = None, 0
        while (now := status()) is not None:
            if now != said:
                said, limit = now, self.clock() + self.wait_seconds
                print(f"[bootstrap] {now}", flush=True)
            _need(self.clock() < limit, say("first_run", "too_long", now))
            self.sleep(every)
    def _pin(self, name):
        pin = self.pins["artifacts"][name]
        parsed = urllib.parse.urlparse(pin["url"])
        _need(parsed.scheme == "https" and not parsed.username and not parsed.password and re.fullmatch(r"[0-9a-f]{64}", pin.get("sha256", "")) and re.fullmatch(r"[A-Za-z0-9_.-]+", pin.get("filename", "")), f"Invalid bootstrap pin: {name}")
        return pin
    def _verified(self, path, pin): return _regular(path, allow_cloud_leaf=True) and hash_file(path) == pin["sha256"]
    def find_archive(self, name):
        pin, seen = self._pin(name), set()
        def _ok(cand, skip):
            try: return self._verified(cand, pin)
            except BootstrapError:
                if not skip: raise
                return False
        for folder, skip_link in ((self.cache, False), (Path(self.settings["downloads_dir"]), False), (Path(self.ops.downloads()), True)):
            if folder in seen: continue
            seen.add(folder)
            if _ok(cand := folder / pin["filename"], skip_link): return cand
            if not folder.is_dir(): continue
            prefixes = tuple(v.casefold() for v in pin.get("filename_prefixes", [Path(pin["filename"]).stem]))
            for cand in folder.iterdir():
                if cand.name.casefold().startswith(prefixes) and _ok(cand, skip_link): return cand
        return None
    def download(self, url, target, sha256=None):
        """Waits for the network, the clock or the virus scanner and then goes on by itself."""
        opened = []
        def status():
            try: self.ops.download(url, target, sha256=sha256)
            except Exception as exc:
                if isinstance(exc, BootstrapError) or (why := offline_reason(exc)) is None: raise
                if "SSLCertVerificationError" in _kinds(exc) and not opened: opened.append(self.ops.open_uri("ms-settings:dateandtime"))
                return why
        self.wait(status, 15)
    def acquire(self, name):
        pin, found = self._pin(name), self.find_archive(name)
        if not found and _owner_click(pin): found = self.await_clicks([name]) or self.find_archive(name)
        if not found:
            host = urllib.parse.urlparse(pin["url"]).hostname or ""
            _need(host in DOWNLOAD_HOSTS, f"Unapproved official download host: {host}")
            _regular(self.cache)
            self.cache.mkdir(parents=True, exist_ok=True)
            tmp = self.cache / f"{pin['filename']}.{uuid.uuid4().hex}.download"
            try:
                self.download(pin["url"], tmp, sha256=pin["sha256"])
                _need(self._verified(tmp, pin), f"SHA-256 mismatch for {pin['filename']}")
                os.replace(tmp, found := self.cache / pin["filename"])
            finally: tmp.unlink(missing_ok=True)
        self.receipt["artifacts"].append({"name": name, "url": pin["url"], "sha256": pin["sha256"], "path": str(found)})
        return found
    def owner_page(self, names):
        rows = [f'<li><a href="{html.escape(pin["url"], quote=True)}">{html.escape(name + " " + pin["version"])}</a><br>{html.escape(pin["filename"])}<br>SHA-256: {pin["sha256"]}</li>' for name in names for pin in (self._pin(name),)]
        page = Path(self.settings["downloads_dir"]) / "modops-bootstrap-downloads.html"  # DragonBreak.exe opens it by this name
        _regular(page)
        page_text = lambda key: say("first_run", "page_" + key)
        content = f"<!doctype html><html lang={page_text('lang')}><meta charset=utf-8><title>{page_text('title')}</title><h1>{page_text('head')}</h1><p>{page_text('text')}</p><ul>" + "".join(rows) + "</ul>"
        atomic_replace_bytes(page, content.encode("utf-8"), make_parents=True)
        return page
    def ask_clicks(self, names):
        """Opens the click page once per start; the launcher button opens it again."""
        if not (missing := [n for n in names if not self.find_archive(n)]): return
        page = str(self.owner_page(missing))
        print(f"[bootstrap] Owner download required: {page}", flush=True)  # DragonBreak.exe reads this line
        if missing != self.asked: self.ops.open_page(Path(page), os.environ.get("MODOPS_BROWSER") or self.settings.get("browser"))
        self.save_state(status="WAITING_OWNER_DOWNLOADS", missing=missing, receipt=self.receipt)
        self.asked = missing
    def await_clicks(self, names):
        self.ask_clicks(names)
        self.wait(lambda: say("first_run", "clicks", ", ".join(left)) if (left := [n for n in names if not self.find_archive(n)]) else None, 1)
    def packages(self): return [("skse", SKSE_FILES)] + [(p["artifact"], p["files"]) for p in self.pins.get("root_packages", [])]
    def clicks(self): return [n for n, files in self.packages() if _owner_click(self._pin(n)) and not self._present(files)]
    def load_settings(self):
        path = self.project / "config" / "local-settings.json"
        _need(not path.exists() or _regular(path), "Unsafe local-settings.json")
        _need(isinstance(settings := (read_json(path) if path.exists() else {}), dict), "local-settings.json must contain an object")
        return path, settings
    def await_drives(self):
        """A folder on a drive that is missing for the moment stays what it is: nothing is chosen, changed or installed until the drive is back."""
        saved = [Path(v) for k, v in self.load_settings()[1].items() if k in ("mo2_root", "game_root", "game_data", *KEPT_SETTINGS) and isinstance(v, str)]
        gone = lambda: sorted({p.drive for p in saved if p.drive and not os.path.exists(p.anchor)})
        self.wait(lambda: say("first_run", "drive_gone", ", ".join(d)) if (d := gone()) else None)
    def take_over(self):
        """A new Windows, or a new or moved program folder: goes on with the installation that is already on a fixed drive."""
        path, settings = self.load_settings()
        if (mo2 := settings.get("mo2_root")) and Path(mo2).parent.is_dir(): return
        profiles, games = scan_drives([d["drive"] + "\\" for d in self.ops.pc()["drives"]], self.profile)
        if games and not discover_game(self.ops.steam_roots()): settings.update(game_root=str(game := max(games, key=lambda g: version_tuple(self.ops.runtime_version(g / "SkyrimSE.exe"))[:3] == SUPPORTED_RUNTIME)), game_data=str(game / "Data"))
        if profiles:
            mo2 = (best := max(profiles, key=tested_at)).parents[1]
            lists = [p for p in (mo2 / "modops").glob("modlist-catalog*.json") if re.fullmatch(r"modlist-catalog(-\d+)?\.json", p.name)]
            snap = (read_json_or(best / "modops-tune.json", {}) or {}).get("snapshot")  # installations older than this record
            known = {"catalog": str(max(lists, key=lambda p: p.stat().st_mtime))} if lists else {}
            known |= ({"backup_dir": str(Path(snap).parent)} if snap else {}) | ((read_json_or(mo2 / "modops" / "bootstrap.json", {}) or {}).get("settings") or {})
            settings = {k: v for k, v in settings.items() if k not in KEPT_SETTINGS or os.path.exists(str(v))}
            settings.update({k: v for k, v in known.items() if k in KEPT_SETTINGS and os.path.exists(str(v))}, mo2_root=str(mo2))
            print("[bootstrap] " + say("first_run", "take_over", mo2), flush=True)
        if games or profiles: write_json(path, settings, indent=2, sort_keys=False)
    def check_pc(self):
        """Refuses, waits or picks the list size before anything is downloaded."""
        import modops_hardware as hw
        for waits, uri, text in ((lambda: self.ops.pc()["gpu"] is None, "ms-settings:windowsupdate", say("steps", "driver")), (self.ops.smart_app_control, "windowsdefender://appbrowser", say("steps", "smart_app_control"))):
            if waits():
                self.ops.open_uri(uri)
                self.wait(lambda: text if waits() else None)
        pc, mo2 = self.ops.pc(), self.load_settings()[1].get("mo2_root")
        row = next((d for d in pc["drives"] if mo2 and d["drive"] == Path(mo2).drive.upper()), None) or hw.best_drive(pc["drives"])
        self.best = row if row and row["free_gib"] >= GAME_GIB else hw.best_drive(pc["drives"])  # the game goes to the drive that is judged here
        judged = row and not any((Path(mo2 or self.project / "MO2") / "mods").glob("*"))  # an installed list already holds its space
        catalogue = read_json(PIN_FILE.with_name("modlist-catalog.json"))
        self.plan = hw.plan_pc(pc, scale_cfg=catalogue["scale"], free_gib=row["free_gib"] - (0 if discover_game(self.ops.steam_roots()) else GAME_GIB) if judged else None)
        _need(not self.plan["refuse"], say("first_run", "nothing_done", self.plan["refuse"]))
        if not judged: return
        print(f"[bootstrap] {self.plan['text']}", flush=True)
        (first, _), (every, gib) = click_cost(catalogue, 0), click_cost(catalogue, self.plan["size"])
        print("[bootstrap] " + say("first_run", "first_step", first + 1) + (say("first_run", "later", every, f"{gib:.0f}") if self.plan["size"] else ""), flush=True)
    def home(self):
        """The unpacked folder, or <largest fast drive>:\\DBW when that folder is elsewhere, long, synced, in the user profile or not writable."""
        at = self.project
        plain = str(at).isascii() and len(str(at)) <= PLAIN_PATH and not is_onedrive_path(at) and not under_any(at, [Path.home()]) and self.ops.writable(at)
        return at if self.best is None or plain and at.drive.upper() == self.best["drive"] else Path(self.best["drive"] + "\\DBW")
    def discover(self, planned=None):
        """Binds game and folders; False while no complete game exists. `planned` names the folder Steam will fill."""
        path, settings = self.load_settings()
        saved = settings.get("game_root") or (str(Path(settings["game_data"]).parent) if settings.get("game_data") else None)
        kept = saved and game_ready(Path(saved).resolve())
        game = Path(saved).resolve() if kept else discover_game(self.ops.steam_roots()) or planned
        if game is None: return False
        if not planned: self.ensure_files(game)
        if not planned and version_tuple(actual := self.ops.runtime_version(game / "SkyrimSE.exe"))[:3] != SUPPORTED_RUNTIME: self.fix_version(game, actual)
        if not kept: settings.update(game_root=str(game), game_data=str(game / "Data"))
        home = self.project if "mo2_root" in settings else self.home()
        defaults = {"game_root": str(game), "game_data": str(game / "Data"), "mo2_root": str(home / "MO2"), "backup_dir": str(home / "Backups"), "ini_dir": settings["ini_dir"] if "ini_dir" in settings else str(Path(self.ops.documents()).resolve() / "My Games" / "Skyrim Special Edition")}
        for k, v in defaults.items(): settings.setdefault(k, v)
        mo2 = Path(settings["mo2_root"]).resolve()
        settings.setdefault("downloads_dir", str(mo2 / "downloads"))
        for k in (*defaults, "downloads_dir"): _need(isinstance(settings[k], str) and settings[k].strip() and Path(settings[k]).is_absolute(), say("first_run", "bad_setting", k))
        require_short_install_root(mo2)
        for folder in (*(() if planned else (game,)), self.project, mo2, Path(settings["downloads_dir"])): _need(self.ops.writable(folder), say("first_run", "not_writable", folder))
        self.settings, self.game = settings, game
        self.context = SimpleNamespace(game=game, mo2=mo2, ini=Path(settings["ini_dir"]).resolve(), backup=Path(settings["backup_dir"]).resolve(), catalogue=Path(__import__("modops").settings_catalog(settings)), profile=self.profile, profile_dir=mo2 / "profiles" / self.profile)
        if not path.exists() or read_json_or(path, encoding="utf-8") != settings: write_json(path, settings, indent=2, sort_keys=False)
        return True
    def steam_dir(self):  # a library that is already there becomes Steam's own folder, so a new Steam knows its games at once
        return str(self.game.parents[2] if len(self.game.parents) > 2 and self.game.parents[1].name.casefold() == "steamapps" else Path((self.best or {"drive": self.project.drive})["drive"] + "\\Steam"))
    def steam(self): return next((s for s in map(Path, self.ops.steam_roots()) if (s / "steam.exe").is_file()), None)
    def add_library(self, steam, library):  # a closed Steam learns a library from its own two lists
        for path in (steam / d / "libraryfolders.vdf" for d in ("config", "steamapps")):
            known = libraries(_vdf(path))
            if library in map(Path, known): continue
            new = [library] if known else [steam, library]
            rows = "".join(f'\t"{i}"\n\t{{\n\t\t"path"\t\t{json.dumps(str(p), ensure_ascii=False)}\n\t}}\n' for i, p in enumerate(new, len(known)))
            text = _read_text(path).rstrip().removesuffix("}") if known else '"libraryfolders"\n{\n'  # the entries Steam wrote stay as they are
            atomic_replace_bytes(path, f"{text}{rows}}}\n".encode("utf-8"), make_parents=True)
    def install_game(self):
        """No game yet: the one permission window comes first, then the game downloads by itself; the owner signs in."""
        steam, drive = self.steam(), self.best["drive"] if self.best else self.project.drive
        _need(not self.best or self.best["free_gib"] >= GAME_GIB, self.best and say("pc", "disk_short", f"{self.best['free_gib']:.0f}", GAME_GIB))
        there = [p for p in steam_libraries([steam]) if under_any(p, [drive + "\\"])] if steam else [Path(drive + "\\Steam")]
        writable_there = [p for p in there if self.ops.writable(p / "steamapps" / "common")]
        fallback = Path(drive + "\\SteamLibrary")
        if writable_there: library = writable_there[0]
        elif steam and self.ops.writable(fallback / "steamapps" / "common"): library = fallback
        else: library = there[0] if there else fallback
        self.discover(planned=library / GAME_DIR)
        self.receipt["host"] = self.ops.provision_host(self)
        self.ask_clicks(self.clicks())  # the owner is here now: all clicks first, the long download afterwards
        idle, opened = 0, set()
        def once(uri): uri in opened or (opened.add(uri), self.ops.open_uri(uri))
        def status():
            nonlocal idle
            if discover_game(self.ops.steam_roots()): return None
            if (exe := self.steam()) is None:
                once(STEAM_PAGE)
                return say("steps", "steam")
            idle, user = idle + 1, self.ops.steam_user()
            if user is None:  # closed: Steam resumes a download that its manifest calls unfinished, without asking
                if steam:
                    try: self.add_library(exe, library)
                    except PermissionError: pass
                try: (library / "steamapps").mkdir(parents=True, exist_ok=True)
                except PermissionError: pass
                if _steam_has_login(exe) and not (acf := _manifest(library)).exists():
                    acf_body = (
                        f'"AppState"\n{{\n\t"appid"\t\t"{STEAM_APP_ID}"\n\t"Universe"\t\t"1"\n\t"StateFlags"\t\t"1026"\n'
                        f'\t"installdir"\t\t"{GAME_DIR.name}"\n\t"AutoUpdateBehavior"\t\t"1"\n'
                        f'\t"UserConfig"\n\t{{\n\t\t"language"\t\t"english"\n\t}}\n}}\n'
                    )
                    atomic_replace_bytes(acf, acf_body.encode(), make_parents=True)
                if idle % 24 == 1: self.ops.start(exe / "steam.exe")
                return say("first_run", "steam_opens")
            if not user: return say("first_run", "steam_login")
            done, total = next(((int(kv_get(s, "BytesDownloaded") or 0), t) for s in map(app_state, steam_libraries([exe])) if (t := int(kv_get(s, "BytesToDownload") or 0))), (0, 0))
            if total: return say("first_run", "steam_loads", done * 100 // total)
            if idle > 12 or not _manifest(library).exists(): once(f"steam://install/{STEAM_APP_ID}")
            return say("first_run", "steam_waits", drive)
        self.wait(status)
        _need(self.discover(), say("steps", "steam"))
    def fix_version(self, game, actual):
        """Our own copy needs nobody. Without one, Steam's signed-in client fetches the old files and the owner pastes one line per part."""
        def aside(name):
            if (old := game / name).is_file(): atomic_replace_bytes(self.project / ".bootstrap" / "game-before" / actual / name, old.read_bytes(), make_parents=True)
        if (kept := self.project / ".bootstrap" / "game-1.7.104").joinpath("SkyrimSE.exe").is_file():
            for p in kept.iterdir():
                aside(p.name)
                atomic_replace_bytes(game / p.name, p.read_bytes())
            return print("[bootstrap] " + say("first_run", "rolled_back", actual), flush=True)
        library, steam, pins = game.parents[2], self.steam(), self.pins.get("game_depots") or {}
        have = kv_get(app_state(library), "InstalledDepots")
        _need(steam and pins and have, say("first_run", "wrong_version", actual, say("steps", "runtime")))
        _need(self.ops.attended(), say("first_run", "updated", actual))
        done = self.load_state().get("depots", [])  # parts that an interrupted repair already put in place
        todo = [(d, p) for d, p in pins.items() if d not in done and str(kv_get(kv_get(have, d), "manifest")) != p["manifest"]] or list(pins.items())
        for i, (depot, pin) in enumerate(todo, 1):
            folder, opened = steam / "steamapps" / "content" / f"app_{STEAM_APP_ID}" / f"depot_{depot}", []
            ready = folder.with_name(folder.name + ".done")
            def status():
                if folder.is_dir() and not ready.exists() and sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) == pin["size"]:
                    try: folder.rename(ready)  # Windows refuses while Steam still holds one of the files
                    except OSError: pass
                if ready.exists(): return None
                if not opened:
                    self.ops.set_clipboard(f"download_depot {STEAM_APP_ID} {depot} {pin['manifest']}")
                    opened.append(self.ops.open_uri("steam://open/console"))
                return say("first_run", "console", actual, i, len(todo))
            self.wait(status)
            files = [p for p in ready.rglob("*") if p.is_file()]
            for p in files:
                if p.parent == ready: aside(p.name)
            for p in files:
                (dest := game / p.relative_to(ready)).parent.mkdir(parents=True, exist_ok=True)
                dest.unlink(missing_ok=True)
                shutil.move(p, dest)
            shutil.rmtree(ready)
            self.save_state(depots=(done := [*done, depot]))
        self.save_state(depots=[])
        _need(version_tuple(now := self.ops.runtime_version(game / "SkyrimSE.exe"))[:3] == SUPPORTED_RUNTIME, say("first_run", "wrong_version", now, say("steps", "runtime")))
    def stop_updates(self):
        """Steam may update the game only when Steam itself starts it; a running Steam would write its own value back."""
        text = _read_text(path := _manifest(self.game.parents[2])) if len(self.game.parents) > 2 else None
        if not text or (new := re.sub(r'("AutoUpdateBehavior"\s+)"[02]"', r'\1"1"', text)) == text: return
        if self.ops.steam_user() is None: atomic_replace_bytes(path, new.encode("utf-8"))
        else: print(f"[preflight] WARN auto_update: {say('steps', 'auto_update')}", flush=True)
    def _present(self, files): return all(_regular(self.game / n) for n in files)
    def ensure_files(self, game):
        """Masters and English voices; Steam fetches what is missing, in English when it was set to a language with other voices."""
        def missing():
            gone = [n for n in (*REQUIRED_MASTERS, VOICES, TEXTS) if not (path := game / "Data" / n).is_file()]
            if TEXTS not in gone:
                with (game / "Data" / TEXTS).open("rb") as f: gone += [] if b"skyrim_chinese.strings" in f.read(1 << 20).lower() else [TEXTS]
            return gone
        state = app_state(library := game.parents[2]) if len(game.parents) > 2 else {}
        if not (gone := missing()) or not state and not set(gone) & set(REQUIRED_MASTERS): return
        _need(state, say("first_run", "masters", game / "Data", ", ".join(gone)))
        foreign, hint = str(kv_get(kv_get(state, "UserConfig"), "language") or "english").casefold() != "english", ""
        if foreign and self.ops.steam_user() is None:
            atomic_replace_bytes(acf := _manifest(library), re.sub(r'(?is)("UserConfig"\s*\{[^}]*?"language"\s+)"[^"]*"', r'\1"english"', _read_text(acf)).encode("utf-8"))
        elif foreign:
            self.ops.open_uri(f"steam://gameproperties/{STEAM_APP_ID}")
            hint = say("first_run", "voices_hint")
        self.ops.open_uri(f"steam://validate/{STEAM_APP_ID}")
        self.wait(lambda: say("first_run", "missing", say("pc", "and").join(m), hint) if (m := missing()) else None)
    def load_state(self):
        if not self.state_path.exists(): return {}
        _need(_regular(self.state_path), "Unsafe bootstrap state file")
        state = read_json_or(self.state_path, {}, encoding="utf-8")
        return state if isinstance(state, dict) and state.get("schema") == STATE_SCHEMA else {}
    def save_state(self, **changes):
        state = {**self.load_state(), **changes, "schema": STATE_SCHEMA}
        _regular(self.state_path)
        write_json(self.state_path, state, indent=2, sort_keys=False)
        return state
    def _step_done(self, name): self.save_state(completed=[s for s in self.load_state().get("completed", []) if s != name] + [name], receipt=self.receipt)
    def extractor(self):
        if self.seven_zip is None: self.seven_zip = self.acquire("sevenzip")
        return self.seven_zip
    def _stage(self, name):
        archive = self.acquire(name)
        _regular(self.staging)
        self.staging.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.staging))
        try:
            self.ops.extract(archive, stage, None if archive.suffix.lower() == ".zip" else self.extractor())
            return stage
        except BaseException:
            self._clean_stage(stage)
            raise
    def _clean_stage(self, stage):
        _need(not stage.is_symlink() and stage.resolve().parent == self.staging.resolve(), "Untrusted bootstrap staging path")
        shutil.rmtree(stage)
    def _snapshot(self, files=()):
        _need(bool(snap := self.ops.snapshot(self.context, list(files))), "Bootstrap snapshot was not confirmed")
        self.receipt["snapshots"].append(str(snap))
        return Path(snap)
    def _ensure_profile_settings(self):
        if not self.context.mo2.is_dir(): return
        path = self.context.profile_dir / "settings.ini"
        if path.exists(): _need(_regular(path), "Unsafe profile settings.ini")
        orig = _read_text(path) or ""
        gen = _ini_general(orig)
        missing = [k for k in ("LocalSettings", "LocalSaves") if gen.get(k.casefold()) != "true"]
        if not missing: return
        text = orig
        for key in missing: text = set_ini(text, "General", key, "true")
        if path.exists(): self._snapshot()
        atomic_replace_bytes(path, text.encode("utf-8"), make_parents=True, durable=True)
    def ensure_inis(self):
        missing = [n for n in GAME_INIS if not _regular(self.context.ini / n, allow_cloud_leaf=True)]
        if missing:
            prefs = next((t for t in (_read_text(self.game / s) for s in PREFS_SOURCES) if t), None)
            texts = {"Skyrim.ini": _read_text(self.game / "Skyrim_Default.ini"), "SkyrimPrefs.ini": prefs}
            for name in missing: _need(texts[name], f"Game-supplied source for {name} is missing")
            self._snapshot()
            screen = self.ops.pc()["display"]
            size = [("Display", k, str(screen[v])) for k, v in (("iSize W", "width"), ("iSize H", "height")) if screen.get(v)]
            for name in missing:
                text = texts[name]
                for section, key, value in SKYRIM_KEYS if name == "Skyrim.ini" else (*PREFS_KEYS, *size):
                    text = set_ini(text, section, key, value)
                atomic_replace_bytes(self.context.ini / name, text.encode("utf-8"), make_parents=True, durable=True)
                self.receipt.setdefault("inis", []).append(str(self.context.ini / name))
        self._ensure_profile_settings()
    def ensure_mo2(self):
        if _regular(self.context.mo2 / "ModOrganizer.exe"): return
        portable = self.context.mo2 / "portable.txt"
        portable_exists = _regular(portable)
        _need(not portable.exists() or portable_exists, "Existing portable.txt is not a regular file")
        stage = self._stage("mo2")
        try:
            _need(len(matches := list(stage.rglob("ModOrganizer.exe"))) == 1, "Portable MO2 archive must contain exactly one ModOrganizer.exe")
            files = {self.context.mo2 / p.relative_to(matches[0].parent): p for p in matches[0].parent.rglob("*") if p.is_file()}
            for dest, path in files.items():
                _need(_regular(path), "MO2 archive contains a symlink")
                _regular(dest)
                if dest != portable or not portable_exists: _need(not dest.exists() or (_regular(dest) and hash_file(dest) == hash_file(path)), f"Existing MO2 file conflicts with portable installation: {dest}")
            self._snapshot()
            for dest, path in files.items():
                if not dest.exists(): atomic_replace_bytes(dest, path.read_bytes(), make_parents=True)
            if not portable.exists(): atomic_replace_bytes(portable, b"", make_parents=True)
        finally: self._clean_stage(stage)
    def configure_mo2(self):
        ini, config = self.context.mo2 / "ModOrganizer.ini", configparser.ConfigParser(interpolation=None, strict=False)
        config.optionxform = str
        if ini.exists():
            _need(_regular(ini), "Unsafe ModOrganizer.ini")
            config.read(ini, encoding="utf-8-sig")
        for s in ("General", "Settings", "customExecutables", "DialogChoices"): config.has_section(s) or config.add_section(s)
        general = config["General"]
        qt_text = lambda v: (v[11:-1] if v.startswith("@ByteArray(") and v.endswith(")") else v).replace("\\\\", "\\").replace("\\", "/").rstrip("/")
        actual = Path(t).resolve().as_posix() if (t := qt_text(general.get("gamePath", ""))) else ""
        if actual and not Path(actual).is_dir():  # a new Windows: the game now lives in another folder
            for k, v in config["customExecutables"].items(): config["customExecutables"][k] = re.sub("(?i)^" + re.escape(actual), lambda _: self.game.as_posix(), v.replace("\\\\", "/"))
            general["gamePath"] = actual = ""
        _need(not actual or actual.casefold() == self.game.as_posix().rstrip("/").casefold(), say("first_run", "other_game"))
        _need(general.get("gameName") in (None, "", "Skyrim Special Edition"), "Existing MO2 instance manages a different game")
        _need(general.get("game_edition", "") in ("", "Steam"), "Existing MO2 instance uses a conflicting game edition; expected Steam")
        setup = {k: v for k, v in (("game_edition", "Steam"), ("first_start", "false"), ("version", self.pins["artifacts"]["mo2"]["version"])) if not general.get(k, "")}
        general.update(setup)
        already_bound = bool(actual) and general.get("gameName") == "Skyrim Special Edition"
        for k, v in (("gameName", "Skyrim Special Edition"), ("gamePath", self.game.as_posix()), ("selected_profile", self.profile)):
            if not qt_text(general.get(k, "")): general[k] = v
        config["Settings"].setdefault("base_directory", self.context.mo2.as_posix())
        exes, loader = config["customExecutables"], (self.game / SKSE_FILES[0]).as_posix()
        size = int(exes.get("size", "0"))
        if (registered := (skse_i := next((i for i in range(1, size + 1) if exes.get(f"{i}\\title") == "SKSE"), None)) is not None):
            binary = qt_text(exes.get(f"{skse_i}\\binary", ""))
            _need(binary and Path(binary).resolve().as_posix().casefold() == loader.casefold(), "Existing SKSE executable points to a different loader")
        else:
            exes["size"] = str(i := size + 1)
            for k, v in (("title", "SKSE"), ("binary", loader), ("workingDirectory", self.game.as_posix()), ("arguments", ""), ("hide", "false"), ("steamAppID", "")): exes[f"{i}\\{k}"] = v
        # MO2 spawn.cpp confirmStartSteam: "steamQuery/<program>", 16384 = QMessageBox::Yes. With Steam closed it starts Steam instead of asking.
        steam_answered = (steam := "steamQuery\\" + SKSE_FILES[0]) in config["DialogChoices"]
        config["DialogChoices"].setdefault(steam, "16384")
        self._ensure_profile_settings()
        if registered and already_bound and not setup and steam_answered: return
        snap = self._snapshot()
        if ini.exists(): atomic_replace_bytes(snap / "bootstrap-ModOrganizer.ini", ini.read_bytes())
        from io import StringIO
        config.write(buf := StringIO(), space_around_delimiters=False)
        atomic_replace_bytes(ini, buf.getvalue().encode("utf-8"), make_parents=True)
    def install_root_archive(self, name, required):
        _need(not any(_unsafe_name(fn or "") for fn in required), "Root archive pin contains an unsafe target name")
        if self._present(required): return
        stage = self._stage(name)
        try:
            files = {}
            for fn in required:
                _need(len(matches := [p for p in stage.rglob(fn) if _regular(p)]) == 1, f"{name} archive must contain exactly one {fn}")
                files[fn] = matches[0]
            if name == "skse":
                scripts = files["skse64_loader.exe"].parent / "Data" / "Scripts"
                for p in scripts.rglob("*.pex"):
                    _need(_regular(p), "Unsafe SKSE script")
                    files[(Path("Data") / "Scripts" / p.relative_to(scripts)).as_posix()] = p
            for fn in files: _need(not (dest := self.game / fn).exists() or _regular(dest), f"Existing root target is not a regular file: {dest}")
            self._snapshot(files)
            for fn, src in files.items(): atomic_replace_bytes(self.game / fn, src.read_bytes(), make_parents=True)
        finally: self._clean_stage(stage)
    def resume_from_state(self):
        state = self.load_state()
        if state.get("status") != "WAITING_OWNER_DOWNLOADS": return
        prev = state.get("receipt") if isinstance(state.get("receipt"), dict) else {}
        self.receipt.update({k: prev[k] for k in ("artifacts", "snapshots", "inis") if isinstance(prev.get(k), list)})
        print("[bootstrap] " + say("first_run", "resume", ", ".join(state.get("missing", [])), ", ".join(state.get("completed", [])) or say("first_run", "none")), flush=True)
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
            if (src := self.game / name).is_file() and not (copy := self.project / ".bootstrap" / "game-1.7.104" / name).is_file(): atomic_replace_bytes(copy, src.read_bytes(), make_parents=True)
        self.receipt.update(status="PROVISIONED", settings={k: self.settings[k] for k in KEPT_SETTINGS if k in self.settings})
        atomic_replace_bytes(self.context.mo2 / "modops" / "bootstrap.json", (json.dumps(self.receipt, indent=2) + "\n").encode(), make_parents=True)
        self.save_state(status="PROVISIONED", missing=[], receipt=self.receipt)
        return self.receipt
    def go_sizes(self):
        """Sizes to run now: a new PC tests the small base list first, then grows to what it can carry; None keeps the saved size."""
        saved = (read_json_or(self.context.profile_dir / "modops-size.json", {}) or {}).get("size")
        if saved is None: self.save_state(grow_to=self.plan["size"])
        grow = self.load_state().get("grow_to")
        return ["smoke"] * (saved is None) + [str(grow)] * bool(grow) if saved in (None, "smoke") and grow is not None else [None]
def repair_game_version(ctx, *, project=PIN_FILE.parents[1], **kw):
    """For go after Steam updated the game: "" when it is 1.7.104 afterwards, else one sentence for the owner. Without an owner it never waits."""
    old_lang = os.environ.get("MODOPS_LANG")
    if lang := getattr(ctx, "lang", None): os.environ["MODOPS_LANG"] = str(lang)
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
    if not args or args[0] != "go" or dangling: return print("Use modops_bootstrap.py go --profile <profile> [go options]", file=sys.stderr) or 2
    profile, cli_lang = args[i + 1] if i is not None else "ModOps-Main", next((a.split("=", 1)[1] for a in args if a.startswith("--lang=")), args[args.index("--lang") + 1] if "--lang" in args and args.index("--lang") + 1 < len(args) else None)
    old_lang = os.environ.get("MODOPS_LANG")
    if cli_lang in ("zh", "en"): os.environ["MODOPS_LANG"] = cli_lang
    if os.name == "nt": ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED until this process ends: no sleep, but the display may turn off
    try:
        (boot := Bootstrap(Path(__file__).resolve().parents[1], profile=profile)).prepare()
        for size in [None] if "--size" in args else boot.go_sizes():
            if code := __import__("modops").main(args + (["--size", size] if size else [])): return code
        return 0
    except (BootstrapError, OSError, ValueError, KeyError) as exc:
        print(f"[bootstrap] {exc}", file=sys.stderr)
        return 2
    finally:
        if cli_lang in ("zh", "en"):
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
