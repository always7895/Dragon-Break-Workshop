"""Pinned first-run provisioning before the launcher's normal go command."""
from __future__ import annotations
import configparser, ctypes, html, json, ntpath, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, uuid, webbrowser
from pathlib import Path
from types import SimpleNamespace
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, wapi, write_json
from modops_tool_engine import need
SUPPORTED_RUNTIME, STEAM_APP_ID = (1, 7, 104), "489830"
PIN_FILE = Path(__file__).resolve().parents[1] / "config" / "bootstrap-lock.json"
WINDOWS_MAX_PATH, DEEPEST_INSTALLED_MOD_PATH, DEEPEST_MOD_RELATIVE_PATH = 260, 194, 159
INSTALL_STAGING_PREFIX = len(".modops-stage-") + 32 + len("\\unpacked\\")
DOWNLOAD_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com", "www.python.org", "download.visualstudio.microsoft.com")
VC_RUNTIME_PAGE = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"
REQUIRED_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
PAGEFILE_MIN_MB, OWNER_WAIT_SECONDS, STATE_SCHEMA = 20480, 3600, "dragonbreak.bootstrap-state.v1"
PAGEFILE_STEP = f"Press Win+R, run sysdm.cpl, open Advanced > Performance Settings > Advanced > Virtual memory > Change, select the system drive, choose 'System managed size' (or a custom maximum of at least {PAGEFILE_MIN_MB} MB), click Set and OK, then restart Windows."
DEFENDER_STEP = "Open Windows Security > Virus & threat protection > Manage settings > Exclusions > Add or remove exclusions > Add an exclusion > Folder, and add each folder listed here."
STEAM_UPDATE_STEP = "In Steam open Library, right-click Skyrim Special Edition > Properties > Updates and set Automatic Updates to 'Only update this game when I launch it'; always start the game from Dragon Break Workshop, never with Steam's Play button. A Steam update past 1.7.104 stops every SKSE plugin and bootstrap refuses to continue until 1.7.104 is restored."
ONEDRIVE_STEP = "Set ini_dir in config/local-settings.json to an absolute folder outside OneDrive (for example C:\\DBW\\INIs) or turn off OneDrive Documents backup in OneDrive Settings > Sync and backup > Manage backup, and keep portable MO2 (portable.txt) with profile-local INIs and saves enabled (LocalSettings=true, LocalSaves=true / local_ini=true, local_saves=true in profiles/<profile>/settings.ini) so OneDrive cannot lock or overwrite INIs and saves."
def pagefile_status(entries):
    """Classify the registry PagingFiles value: (status, detail)."""
    if entries is None: return "UNVERIFIED", "the pagefile setting could not be read"
    managed, maximum = False, 0
    for entry in (str(v).strip() for v in entries if str(v).strip()):
        parts = entry.split()
        sizes = [int(v) for v in parts[1:3] if v.isdigit()]
        if parts[0].startswith("?:") or len(sizes) < 2 or sizes == [0, 0]: managed = True
        else: maximum += sizes[1]
    if managed: return "OK", "system-managed pagefile"
    return ('OK', f'custom pagefile maximum {maximum} MB') if maximum >= PAGEFILE_MIN_MB else ('WARN', f'custom pagefile maximum is {maximum} MB, below {PAGEFILE_MIN_MB} MB') if maximum else ('WARN', 'no pagefile is configured')
def flags_from_elevate(state, *, pagefile_min_mb=None):
    """modops_elevate.probe() states -> preflight flags; UNVERIFIED stays None. The state is injected, so neither module imports the other."""
    ok = lambda name: None if state.get(name, "UNVERIFIED") == "UNVERIFIED" else state[name] in ("COMPLIANT", "SETTLED", "NOT_APPLICABLE")
    page, floor = ok("pagefile"), PAGEFILE_MIN_MB if pagefile_min_mb is None else pagefile_min_mb
    return {"long_paths_enabled": ok("long_paths"), "vcredist_ok": ok("vcredist"), "dotnet_desktop_ok": ok("dotnet_desktop"), "pagefile_commit_gb": None if page is None else floor // 1024 if page else 0}
def _folded(path): return os.path.normcase(os.path.realpath(str(path))).rstrip("\\/")
def is_onedrive_path(path):
    return bool(path) and any((c := p.strip().casefold()) == "onedrive" or c.startswith("onedrive - ") for p in re.split(r"[\\/]+", str(path)) if p.strip())
def under_any(path, roots):
    target = _folded(path)
    return next((r for r in roots if (b := _folded(r) if r else "") and (target == b or target.startswith(b + os.sep))), None)
def defender_uncovered(folders, exclusions):
    plain = [v for v in exclusions if v and not re.search(r"[*?%]", v)]
    return [f for f in folders if under_any(f, plain) is None]
def steam_auto_update(manifest_text):
    state = parse_vdf(manifest_text).get("AppState", {})
    return str(state.get("AutoUpdateBehavior", "0") if isinstance(state, dict) else "0")
class BootstrapError(RuntimeError):
    pass
def _need(cond, msg): need(cond, msg, BootstrapError)
def deepest_mod_path_length(mo2_root): return len(str(Path(mo2_root) / "mods")) + 1 + max(DEEPEST_INSTALLED_MOD_PATH, INSTALL_STAGING_PREFIX + DEEPEST_MOD_RELATIVE_PATH)
def require_short_install_root(mo2_root):
    deepest, limit = deepest_mod_path_length(mo2_root), WINDOWS_MAX_PATH - 1
    _need(deepest <= limit, f"Install folder is too long: the deepest mod path under {mo2_root} would be {deepest} characters, over the Windows limit of {limit}. Move the Dragon Break Workshop folder to a short path such as C:\\DBW, or set mo2_root in config/local-settings.json to a folder of at most {len(str(Path(mo2_root))) - (deepest - limit)} characters, then start again. Windows long-path settings are not changed.")
class OwnerDownloadsRequired(BootstrapError):
    def __init__(self, page, missing):
        self.page, self.missing = Path(page), missing
        super().__init__(f"Download the listed official archives: {page}")
def version_tuple(value): return tuple(int(n) for n in re.findall(r"\d+", str(value)))
def parse_vdf(text):
    """Steam's quoted key/value and brace format, including legacy library paths."""
    tokens, pos = [re.sub(r'\\(["\\])', r'\1', m.group(1)) if m.group(1) is not None else m.group(2) for m in re.finditer(r'//[^\n]*|"((?:\\.|[^"\\])*)"|([{}])', text) if m.group(1) is not None or m.group(2)], 0
    def object_(nested=False):
        nonlocal pos
        result = {}
        while pos < len(tokens):
            key = tokens[pos]
            pos += 1
            if key == "}" and nested: return result
            _need(key not in ("{", "}") and pos < len(tokens), "Invalid Steam VDF structure")
            value = tokens[pos]
            pos += 1
            result[key] = object_(True) if value == "{" else value
        _need(not nested, "Unclosed Steam VDF object")
        return result
    return object_()
def discover_game(steam_roots, app_id=STEAM_APP_ID):
    libraries = []
    for steam in map(Path, steam_roots):
        libraries.append(steam)
        if (vdf := steam / "steamapps" / "libraryfolders.vdf").is_file():
            data = parse_vdf(vdf.read_text(encoding="utf-8-sig"))
            libraries.extend(Path(p) for k, v in data.get("libraryfolders", data.get("LibraryFolders", {})).items() if k.isdigit() and isinstance(p := v.get("path") if isinstance(v, dict) else v, str))
    for library in dict.fromkeys(libraries):
        if not (manifest := library / "steamapps" / f"appmanifest_{app_id}.acf").is_file(): continue
        state = parse_vdf(manifest.read_text(encoding="utf-8-sig")).get("AppState", {})
        if str(state.get("appid")) != app_id: continue
        _need((folder := state.get("installdir", "")) and folder not in (".", "..") and not re.search(r"[/\\:]", folder), "Unsafe Steam installdir")
        if ((game := library / "steamapps" / "common" / folder) / "SkyrimSE.exe").is_file(): return game.resolve()
    raise BootstrapError(f"Steam Skyrim SE app {app_id} was not found")
def known_folder(folder_id, fallback):
    if os.name != "nt": return Path(fallback)
    guid, value = ctypes.create_string_buffer(uuid.UUID(folder_id).bytes_le), ctypes.c_wchar_p()
    _need(not ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(value)), "Windows known-folder lookup failed")
    try: return Path(value.value)
    finally: ctypes.windll.ole32.CoTaskMemFree(value)
def _interactive_vcredist_session():
    if str(os.environ.get("DBW_UNATTENDED", "")).casefold() in ("1", "yes", "true", "on") or str(os.environ.get("CI", "")).casefold() not in ("", "0", "false", "no") or sys.stdin is None or os.name != "nt": return False
    try:
        if not sys.stdin.isatty(): return False
        from ctypes import wintypes
        class UOF(ctypes.Structure): _fields_ = [("fInherit", wintypes.BOOL), ("fReserved", wintypes.BOOL), ("dwFlags", wintypes.DWORD)]
        u = ctypes.WinDLL("user32", use_last_error=True)
        if not (station := wapi(u, "GetProcessWindowStation", wintypes.HANDLE)()): return False
        flags, needed = UOF(), wintypes.DWORD()
        return bool(wapi(u, "GetUserObjectInformationW", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))(station, 1, ctypes.byref(flags), ctypes.sizeof(flags), ctypes.byref(needed)) and (flags.dwFlags & 0x1))
    except (AttributeError, OSError, TypeError, ValueError): return False
def _reg_query(hive, key, name, *, wow64=0, default=None):
    import winreg
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | wow64) as h: return winreg.QueryValueEx(h, name)[0]
    except OSError: return default
class NativeOps:
    def steam_roots(self):
        import winreg
        return [r for r in (_reg_query(h, k, n) for h, k, n in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"))) if r is not None]
    def documents(self): return known_folder("FDD39AD0-238F-46AF-ADB4-6C85480369C7", Path.home() / "Documents")
    def downloads(self): return known_folder("374DE290-123F-4565-9164-39C4925E467B", Path.home() / "Downloads")
    def runtime_version(self, exe): return __import__("modops").file_version(exe)
    def extract(self, archive, destination, seven_zip): __import__("modops").extract(archive, destination, seven_zip)
    def snapshot(self, context, game_files): return __import__("modops").snapshot(context, game_files=game_files)
    def program_files(self): return [v for v in dict.fromkeys(os.environ.get(n) for n in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")) if v]
    def download(self, url, target, sha256=None):
        import modops_net  # S-1: pinned, proxy-free, redirect-revalidated gateway
        try: modops_net.fetch_to_file(url, str(target), sha256=sha256, hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "DragonBreak-Workshop"}, timeout=120)
        except modops_net.NetRefused as exc: raise BootstrapError(f"download refused: {exc}") from None
    def seed_first_launch(self, **kw): return seed_first_launch(registry=BethesdaRegistry(), **kw)
    def provision_host(self, b):
        """M2 seams on a real host: one UAC prompt (modops_elevate), the host preflight verdict and the audio probe; recorded, never fatal."""
        import modops_audio, modops_elevate
        s, out = b.settings, {}
        try:
            el = modops_elevate.run(SimpleNamespace(project_root=str(b.project), game_root=s["game_root"], mo2_root=s["mo2_root"], cache_root=s.get("download_cache_dir"), backup_dir=s["backup_dir"], installers={}))
            out["elevation"] = el.get("status")
            read = lambda f: Path(f).read_text(encoding="utf-8-sig", errors="replace") if os.path.isfile(f) else None
            free = lambda d: shutil.disk_usage(d + "\\").free / 2 ** 30 if os.path.isdir(d + "\\") else None
            host = preflight(steam_roots=[str(r) for r in self.steam_roots()], mo2_root=s["mo2_root"], tier=s.get("size") if s.get("size") in TIER_GB else 1000, flags=flags_from_elevate(el.get("state") or {}),
                             read_text=read, is_file=os.path.isfile, file_version=lambda f: self.runtime_version(Path(f)), free_gb=free)
            out.update(preflight=host["status"], checks=host["checks"], audio=modops_audio.probe_default_audio_format())
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc: out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    def vcredist_installed(self, minimum):
        import winreg
        k = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
        inst, ver = _reg_query(winreg.HKEY_LOCAL_MACHINE, k, "Installed", wow64=winreg.KEY_WOW64_64KEY), _reg_query(winreg.HKEY_LOCAL_MACHINE, k, "Version", wow64=winreg.KEY_WOW64_64KEY)
        return inst == 1 and ver is not None and version_tuple(ver) >= version_tuple(minimum)
    def game_registry_path(self):
        import winreg
        val = _reg_query(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Bethesda Softworks\Skyrim Special Edition", "Installed Path", wow64=winreg.KEY_WOW64_32KEY)
        return val if isinstance(val, str) and val.strip() else None
    def pagefile_entries(self):
        import winreg
        val = _reg_query(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", "PagingFiles", wow64=winreg.KEY_WOW64_64KEY)
        return None if val is None else ([val] if isinstance(val, str) else list(val))
    def defender_exclusions(self):
        try: checked = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "(Get-MpPreference -ErrorAction Stop).ExclusionPath"], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError): return None
        lines = [l.strip() for l in checked.stdout.splitlines() if l.strip()]
        return None if (checked.returncode or any(l.startswith("N/A") for l in lines)) else lines
    def verify_microsoft_signature(self, exe): _need(subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("bootstrap-signature.ps1")), "-File", str(exe)], capture_output=True, text=True, timeout=90).returncode == 0, "VC++ runtime signature is not valid Microsoft Corporation")
    def confirm_vcredist(self, pin):
        if not _interactive_vcredist_session(): return None
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.MessageBoxW.restype = ctypes.c_int
        return u.MessageBoxW(None, f"The Microsoft Visual C++ 2015-2022 Redistributable (x64), version {pin['version']} or later, is required by SKSE plugins and is missing.\n\nDownload the free official Microsoft installer and run it now? Windows asks for administrator approval.\n\nChoose No to stop; you can install it yourself from {VC_RUNTIME_PAGE} and start again.", "Dragon Break Workshop", 0x50124) == 6
    def install_vcredist(self, exe):
        from ctypes import wintypes
        class SI(ctypes.Structure): _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
        info = SI(cbSize=ctypes.sizeof(SI), fMask=0x40, lpVerb="runas", lpFile=str(exe), lpParameters="/install /quiet /norestart", nShow=0)
        _need(wapi(ctypes.WinDLL("shell32", use_last_error=True), "ShellExecuteExW", wintypes.BOOL, ctypes.POINTER(SI))(ctypes.byref(info)), f"VC++ runtime installation/UAC was cancelled or failed ({ctypes.get_last_error()})")
        k, code = ctypes.WinDLL("kernel32", use_last_error=True), wintypes.DWORD()
        try:
            wapi(k, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)(info.hProcess, 0xFFFFFFFF)
            _need(wapi(k, "GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))(info.hProcess, ctypes.byref(code)), "Cannot verify VC++ installer exit status")
            return code.value
        finally: wapi(k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(info.hProcess)
    def open_page(self, path, browser=None):
        uri, exe = path.resolve().as_uri(), (Path(str(browser)) if browser else None)
        if exe and exe.is_absolute() and exe.suffix.lower() == ".exe" and exe.is_file():
            try:
                subprocess.Popen([str(browser), uri], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                return
            except OSError: pass
        elif browser: print(f"WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
        webbrowser.open(uri)
def _regular(path):
    for part in (path, *path.parents): _need(not (part.is_symlink() or (part.exists() and getattr(part.lstat(), "st_file_attributes", 0) & 0x400)), f"Link/reparse point refused: {part}")
    return path.is_file()
class Bootstrap:
    def __init__(self, project, *, ops=None, pins=None, profile="ModOps-Main"):
        self.project, self.ops = Path(project).resolve(), ops or NativeOps()
        self.pins = pins if pins is not None else json.loads(PIN_FILE.read_text(encoding="utf-8"))
        _need(bool(profile) and profile not in (".", "..") and not re.search(r"[/\\:]", profile), "Invalid bootstrap profile")
        self.profile, self.cache, self.state_path = profile, self.project / ".bootstrap" / "downloads", self.project / ".bootstrap" / "state.json"
        self.receipt, self.seven_zip = {"schema": "dragonbreak.bootstrap.v1", "artifacts": [], "snapshots": []}, None
    def _pin(self, name):
        pin = self.pins["artifacts"][name]
        parsed = urllib.parse.urlparse(pin["url"])
        _need(parsed.scheme == "https" and not parsed.username and not parsed.password and re.fullmatch(r"[0-9a-f]{64}", pin.get("sha256", "")) and re.fullmatch(r"[A-Za-z0-9_.-]+", pin.get("filename", "")), f"Invalid bootstrap pin: {name}")
        return pin
    def _verified(self, path, pin): return _regular(path) and hash_file(path) == pin["sha256"]
    def find_archive(self, name):
        pin = self._pin(name)
        for folder in dict.fromkeys((self.cache, Path(self.settings["downloads_dir"]), Path(self.ops.downloads()))):
            if self._verified(cand := folder / pin["filename"], pin): return cand
            if not folder.is_dir(): continue
            prefixes = tuple(v.casefold() for v in pin.get("filename_prefixes", [Path(pin["filename"]).stem]))
            for cand in folder.iterdir():
                if cand.name.casefold().startswith(prefixes) and self._verified(cand, pin): return cand
        return None
    def acquire(self, name):
        pin = self._pin(name)
        if (found := self.find_archive(name)):
            self.receipt["artifacts"].append({"name": name, "url": pin["url"], "sha256": pin["sha256"], "path": str(found)})
            return found
        host = urllib.parse.urlparse(pin["url"]).hostname or ""
        if pin.get("owner_click") or host.endswith("nexusmods.com"): raise OwnerDownloadsRequired(self.owner_page([name]), [name])
        _need(host in ("github.com", "www.python.org", "download.visualstudio.microsoft.com"), f"Unapproved official download host: {host}")
        _regular(self.cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        target, tmp = self.cache / pin["filename"], (self.cache / pin["filename"]).with_name(pin["filename"] + "." + uuid.uuid4().hex + ".download")
        try:
            self.ops.download(pin["url"], tmp, sha256=pin["sha256"])
            _need(self._verified(tmp, pin), f"SHA-256 mismatch for {pin['filename']}")
            os.replace(tmp, target)
        finally: tmp.unlink(missing_ok=True)
        self.receipt["artifacts"].append({"name": name, "url": pin["url"], "sha256": pin["sha256"], "path": str(target)})
        return target
    def owner_page(self, names):
        rows = [f'<li><a href="{html.escape(pin["url"], quote=True)}">{html.escape(name + " " + pin["version"])}</a><br>{html.escape(pin["filename"])}<br>SHA-256: {pin["sha256"]}</li>' for name in names for pin in (self._pin(name),)]
        page = Path(self.settings["downloads_dir"]) / "modops-bootstrap-downloads.html"
        _regular(page)
        content = "<!doctype html><meta charset=utf-8><title>Dragon Break Workshop downloads</title><h1>Required official downloads</h1><p>Click the publisher links, sign in if needed, and download the listed versions. Your normal Windows Downloads folder is watched as well as this cache. Files are verified before installation.</p><ul>" + "".join(rows) + "</ul>"
        atomic_replace_bytes(page, content.encode("utf-8"), make_parents=True)
        return page
    def discover(self):
        sp = self.project / "config" / "local-settings.json"
        _need(not sp.exists() or _regular(sp), "Unsafe local-settings.json")
        _need(isinstance(settings := (json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}), dict), "local-settings.json must contain an object")
        game = settings.get("game_root") or (str(Path(settings["game_data"]).parent) if settings.get("game_data") else None)
        game = Path(game).resolve() if game else discover_game(self.ops.steam_roots())
        _need(version_tuple(actual := self.ops.runtime_version(game / "SkyrimSE.exe"))[:3] == SUPPORTED_RUNTIME, f"Unsupported Skyrim runtime {actual}; required 1.7.104")
        self._ini_overridden = "ini_dir" in settings
        defaults = {"game_root": str(game), "game_data": str(game / "Data"), "mo2_root": str(self.project / "MO2"), "backup_dir": str(self.project / "Backups"), "ini_dir": None if self._ini_overridden else str(Path(self.ops.documents()).resolve() / "My Games" / "Skyrim Special Edition")}
        for k, v in defaults.items(): settings.setdefault(k, v)
        settings.setdefault("downloads_dir", str(Path(settings["mo2_root"]).resolve() / "downloads"))
        for k in (*defaults, "downloads_dir"): _need(isinstance(settings[k], str) and settings[k].strip() and Path(settings[k]).is_absolute(), f"Existing local setting {k} is empty or invalid (must be absolute)")
        self.refuse_program_files(game, settings)
        require_short_install_root(Path(settings["mo2_root"]).resolve())
        self.settings, self.game = settings, game
        self.context = SimpleNamespace(game=game, mo2=Path(settings["mo2_root"]).resolve(), ini=Path(settings["ini_dir"]).resolve(), backup=Path(settings["backup_dir"]).resolve(), profile=self.profile, profile_dir=Path(settings["mo2_root"]).resolve() / "profiles" / self.profile)
        if not sp.exists() or read_json_or(sp, encoding="utf-8") != settings: write_json(sp, settings, indent=2, sort_keys=False)
    def tools_dir(self, settings):
        v = settings.get("tools_dir")
        return Path(v) if isinstance(v, str) and v.strip() and Path(v).is_absolute() else Path(settings["mo2_root"]).resolve().parent / "ModOps-Tools"
    def refuse_program_files(self, game, settings):
        protected = self.ops.program_files()
        game_step = "In Steam open Settings > Storage, add a library folder outside Program Files (for example D:\\SteamLibrary), select Skyrim Special Edition and choose Move; if config/local-settings.json sets game_root or game_data, update them, then start again."
        folder_step = "Move the Dragon Break Workshop folder to a short path outside Program Files such as C:\\DBW, or set mo2_root, tools_dir and downloads_dir in config/local-settings.json to folders outside Program Files, then start again."
        for label, path, step in (("Skyrim game folder", game, game_step), ("Dragon Break Workshop folder", self.project, folder_step), ("MO2 folder", Path(settings["mo2_root"]), folder_step), ("Tools folder", self.tools_dir(settings), folder_step), ("Downloads folder", Path(settings["downloads_dir"]), folder_step)): _need((root := under_any(path, protected)) is None, f"{label} is inside {root}: {path}. Windows protects Program Files with UAC, so MO2, SKSE and the mod tools cannot write there reliably. {step}")
    def refuse_unlaunched_game(self):
        _need(any((self.context.ini / n).exists() for n in ("Skyrim.ini", "SkyrimPrefs.ini")) or self.ops.game_registry_path(), f"Skyrim Special Edition has never been started on this PC: there are no INIs in {self.context.ini} and no Bethesda 'Installed Path' registry entry. Owner step: in Steam set Skyrim Special Edition > Properties > Updates to 'Only update this game when I launch it' (cancel any update Steam starts), start it once (Play), wait for the launcher or main menu, quit, then start again.")
    def refuse_missing_masters(self):
        _need(not (missing := [n for n in REQUIRED_MASTERS if not (self.game / "Data" / n).is_file()]), f"Required game masters are missing from {self.game / 'Data'}: {', '.join(missing)}. Skyrim Special Edition always includes Dawnguard, HearthFires and Dragonborn, so the install is damaged or a tool deleted them. Restore them from a backup of this game version, or run Steam > Library > right-click Skyrim Special Edition > Properties > Installed Files > Verify integrity of game files (this downloads Steam's current version: afterwards the game must still report 1.7.104), then start again.")
    def _onedrive_preflight(self):
        try: docs = self.ops.documents()
        except (BootstrapError, OSError): docs = None
        ini_od, docs_od = is_onedrive_path(self.context.ini), is_onedrive_path(docs)
        portable = "portable.txt present" if (self.context.mo2 / "portable.txt").is_file() else "portable.txt provisioned by bootstrap"
        sp = self.context.profile_dir / "settings.ini"
        stxt = sp.read_text(encoding="utf-8-sig", errors="replace") if sp.is_file() else ""
        local_off = bool(re.search(r"(?im)^\s*(?:LocalSettings|local_ini|LocalSaves|local_saves)\s*=\s*(?:false|0)\s*$", stxt))
        local_note = "profile-local INIs/saves disabled in settings.ini" if local_off else ("profile LocalSettings=true, LocalSaves=true" if sp.is_file() else "profile-local INIs/saves set on profile write")
        isolated_override = not ini_od and docs is not None and under_any(self.context.ini, [docs]) is None and getattr(self, "_ini_overridden", False)
        if ini_od or (docs_od and (not isolated_override or local_off)):
            why = f"Skyrim INI folder is under OneDrive: {self.context.ini}" if ini_od else f"Windows Documents resolves to OneDrive ({docs}) without isolated non-OneDrive ini_dir/profile-local settings (ini_dir={self.context.ini})"
            return {"check": "onedrive_documents", "status": "WARN", "detail": f"{why} ({portable}; {local_note})", "owner_step": ONEDRIVE_STEP}
        if docs is None and not getattr(self, "_ini_overridden", False):
            return {"check": "onedrive_documents", "status": "UNVERIFIED", "detail": f"Windows Documents folder could not be resolved; ini_dir={self.context.ini}", "owner_step": ONEDRIVE_STEP}
        detail = f"Documents is under OneDrive ({docs}), isolated via ini_dir={self.context.ini} ({portable}; {local_note})" if docs_od else f"Documents and ini_dir are outside OneDrive ({self.context.ini})"
        return {"check": "onedrive_documents", "status": "OK", "detail": detail, "owner_step": None}
    def preflight(self):
        status, detail = pagefile_status(self.ops.pagefile_entries())
        folders = [str(p) for p in dict.fromkeys((self.game, self.context.mo2, self.tools_dir(self.settings), Path(self.settings["downloads_dir"])))]
        exclusions = self.ops.defender_exclusions()
        uncovered = [] if exclusions is None else defender_uncovered(folders, exclusions)
        manifest = self.game.parent.parent / f"appmanifest_{STEAM_APP_ID}.acf"
        beh = steam_auto_update(manifest.read_text(encoding="utf-8-sig")) if self.game.parent.name.casefold() == "common" and manifest.is_file() else None
        rows = [
            {"check": "pagefile", "status": status, "detail": detail, "owner_step": None if status == "OK" else PAGEFILE_STEP},
            {"check": "defender_exclusions", "status": "UNVERIFIED", "detail": "Windows Defender exclusions are not readable without administrator rights or Defender is not active; check them yourself: " + "; ".join(folders), "owner_step": DEFENDER_STEP} if exclusions is None else {"check": "defender_exclusions", "status": "WARN" if uncovered else "OK", "detail": ("not excluded from scanning: " + "; ".join(uncovered)) if uncovered else "all game, MO2, tools and downloads folders are excluded", "owner_step": DEFENDER_STEP if uncovered else None},
            {"check": "steam_auto_update", "status": "UNVERIFIED", "detail": f"no Steam appmanifest next to {self.game}", "owner_step": STEAM_UPDATE_STEP} if beh is None else {"check": "steam_auto_update", "status": "OK" if beh == "1" else "WARN", "detail": f"appmanifest AutoUpdateBehavior={beh}" + ("" if beh == "1" else " (Steam updates the game automatically)"), "owner_step": None if beh == "1" else STEAM_UPDATE_STEP},
            self._onedrive_preflight(),
        ]
        for r in rows: print(f"[preflight] {r['status']} {r['check']}: {r['detail']}." + (f" Owner step: {r['owner_step']}" if r["owner_step"] else ""), flush=True)
        self.receipt["preflight"] = rows
        return rows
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
        archive, sr = self.acquire(name), self.project / ".bootstrap" / "staging"
        _regular(sr)
        sr.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=name + "-", dir=sr))
        try:
            self.ops.extract(archive, stage, None if archive.suffix.lower() == ".zip" else self.extractor())
            return stage
        except BaseException:
            self._clean_stage(stage)
            raise
    def _clean_stage(self, stage):
        _need(not stage.is_symlink() and stage.resolve().parent == (self.project / ".bootstrap" / "staging").resolve(), "Untrusted bootstrap staging path")
        shutil.rmtree(stage)
    def _snapshot(self, files=()):
        _need(bool(snap := self.ops.snapshot(self.context, list(files))), "Bootstrap snapshot was not confirmed")
        self.receipt["snapshots"].append(str(snap))
        return Path(snap)
    def ensure_runtime(self):
        if self.ops.vcredist_installed((pin := self._pin("vcredist"))["version"]): return
        if (consent := self.ops.confirm_vcredist(pin)) is not True: raise BootstrapError(f"Microsoft Visual C++ x64 runtime {pin['version']} or later is missing; {'owner action required: no interactive desktop consent is available' if consent is None else 'installation was declined'}. Install the free official package from {VC_RUNTIME_PAGE} (direct download {pin['url']}), then start again.")
        self.ops.verify_microsoft_signature(exe := self.acquire("vcredist"))
        _need((res := self.ops.install_vcredist(exe)) != 3010, "VC++ runtime installed; Windows restart is required before continuing")
        _need(res in (0, 1638) and self.ops.vcredist_installed(pin["version"]), f"VC++ runtime installation could not be verified (exit {res})")
    def ensure_inis(self):
        wanted = {"Skyrim.ini": [self.game / "Skyrim_Default.ini"], "SkyrimPrefs.ini": [self.game / "SkyrimPrefs.ini", self.game / "Skyrim" / "SkyrimPrefs.ini", self.game / "Medium.ini", self.game / "Skyrim" / "Medium.ini"]}
        copies = []
        for name, candidates in wanted.items():
            dest = self.context.ini / name
            if dest.exists():
                _need(_regular(dest), f"Unsafe INI path: {dest}")
                continue
            _need((source := next((p for p in candidates if _regular(p)), None)) is not None, f"Game-supplied source for {name} is missing")
            copies.append((source, dest))
        if copies:
            self._snapshot()
            for src, dest in copies:
                atomic_replace_bytes(dest, src.read_bytes(), make_parents=True)
                self.receipt.setdefault("inis", []).append({"source": str(src), "copy": str(dest), "sha256": hash_file(src)})
    def ensure_mo2(self):
        if _regular(self.context.mo2 / "ModOrganizer.exe"): return
        portable = self.context.mo2 / "portable.txt"
        portable_exists = _regular(portable)
        _need(not portable.exists() or portable_exists, "Existing portable.txt is not a regular file")
        stage = self._stage("mo2")
        try:
            _need(len(matches := list(stage.rglob("ModOrganizer.exe"))) == 1, "Portable MO2 archive must contain exactly one ModOrganizer.exe")
            source, files = matches[0].parent, [p for p in matches[0].parent.rglob("*") if p.is_file()]
            for path in files:
                _need(_regular(path), "MO2 archive contains a symlink")
                _regular(dest := self.context.mo2 / path.relative_to(source))
                if dest != portable or not portable_exists: _need(not dest.exists() or (_regular(dest) and hash_file(dest) == hash_file(path)), f"Existing MO2 file conflicts with portable installation: {dest}")
            self._snapshot()
            for path in files:
                if not ((dest := self.context.mo2 / path.relative_to(source)) == portable and portable_exists) and not dest.exists(): atomic_replace_bytes(dest, path.read_bytes(), make_parents=True)
            if not portable.exists(): atomic_replace_bytes(portable, b"", make_parents=True)
        finally: self._clean_stage(stage)
    def configure_mo2(self):
        ini, config = self.context.mo2 / "ModOrganizer.ini", configparser.ConfigParser(interpolation=None, strict=False)
        config.optionxform = str
        if ini.exists():
            _need(_regular(ini), "Unsafe ModOrganizer.ini")
            config.read(ini, encoding="utf-8-sig")
        for s in ("General", "Settings", "customExecutables"): config.has_section(s) or config.add_section(s)
        general = config["General"]
        qt_text = lambda v: (v[11:-1] if v.startswith("@ByteArray(") and v.endswith(")") else v).replace("\\\\", "\\").replace("\\", "/").rstrip("/")
        actual = Path(t).resolve().as_posix() if (t := qt_text(general.get("gamePath", ""))) else ""
        _need(not actual or actual.casefold() == self.game.as_posix().rstrip("/").casefold(), "Existing MO2 instance is bound to a different game folder")
        _need(general.get("gameName") in (None, "", "Skyrim Special Edition"), "Existing MO2 instance manages a different game")
        _need(general.get("game_edition", "") in ("", "Steam"), "Existing MO2 instance uses a conflicting game edition; expected Steam")
        setup_changed = False
        for k, v in (("game_edition", "Steam"), ("first_start", "false"), ("version", self.pins["artifacts"]["mo2"]["version"])):
            if not general.get(k, ""):
                general[k] = v
                setup_changed = True
        already_bound = bool(actual) and general.get("gameName") == "Skyrim Special Edition"
        for k, v in (("gameName", "Skyrim Special Edition"), ("gamePath", self.game.as_posix()), ("selected_profile", self.profile)):
            if not qt_text(general.get(k, "")): general[k] = v
        config["Settings"].setdefault("base_directory", self.context.mo2.as_posix())
        exes, size = config["customExecutables"], int(config["customExecutables"].get("size", "0"))
        if (registered := (skse_i := next((i for i in range(1, size + 1) if exes.get(f"{i}\\title") == "SKSE"), None)) is not None):
            expected, binary = (self.game / "skse64_loader.exe").as_posix(), qt_text(exes.get(f"{skse_i}\\binary", ""))
            _need(binary and Path(binary).resolve().as_posix().casefold() == expected.casefold(), "Existing SKSE executable points to a different loader")
        else:
            exes["size"] = str(i := size + 1)
            for k, v in (("title", "SKSE"), ("binary", (self.game / "skse64_loader.exe").as_posix()), ("workingDirectory", self.game.as_posix()), ("arguments", ""), ("hide", "false"), ("steamAppID", "")): exes[f"{i}\\{k}"] = v
        if registered and already_bound and not setup_changed: return
        snap = self._snapshot()
        if ini.exists(): atomic_replace_bytes(snap / "bootstrap-ModOrganizer.ini", ini.read_bytes())
        from io import StringIO
        config.write(buf := StringIO(), space_around_delimiters=False)
        atomic_replace_bytes(ini, buf.getvalue().encode("utf-8"), make_parents=True)
    def install_root_archive(self, name, required):
        _need(not any(not fn or fn in (".", "..") or re.search(r"[/\\:]", fn) for fn in required), "Root archive pin contains an unsafe target name")
        if all(_regular(self.game / fn) for fn in required): return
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
        for k in ("artifacts", "snapshots", "inis"):
            if (earlier := [x for x in prev.get(k, []) if x not in self.receipt.get(k, [])]): self.receipt[k] = earlier + self.receipt.get(k, [])
        print(f"[bootstrap] Resuming the run that stopped while waiting for owner downloads ({', '.join(state.get('missing', []))}); completed steps: {', '.join(state.get('completed', [])) or 'none'}", flush=True)
    def prepare(self):
        self.discover()
        launched = any((self.context.ini / n).exists() for n in ("Skyrim.ini", "SkyrimPrefs.ini")) or self.ops.game_registry_path()
        if not launched and (seed := getattr(self.ops, "seed_first_launch", None)):  # B-1: a bare PC gets INIs + Installed Path seeded
            read = lambda f: Path(f).read_text(encoding="utf-8-sig", errors="replace") if os.path.isfile(f) else None
            self.receipt["first_launch"] = seed(library=str(self.game.parents[min(2, len(self.game.parents) - 1)]), ini_dir=str(self.context.ini), read_text=read, is_file=os.path.isfile)
        self.refuse_unlaunched_game()
        self.refuse_missing_masters()
        print("[bootstrap] Skyrim 1.7.104 detected; provisioning verified prerequisites")
        if "preflight" not in self.receipt: self.preflight()
        if "host" not in self.receipt and (host := getattr(self.ops, "provision_host", None)): self.receipt["host"] = host(self)
        needed = (["skse"] if not all(_regular(self.game / n) for n in ("skse64_loader.exe", "skse64_1_7_104.dll")) else []) + [pkg["artifact"] for pkg in self.pins.get("root_packages", []) if not all(_regular(self.game / n) for n in pkg["files"])]
        if (missing := [n for n in needed if self.find_archive(n) is None]):
            page = self.owner_page(missing)
            manual = [n for n in missing if self._pin(n).get("owner_click") or (urllib.parse.urlparse(self._pin(n)["url"]).hostname or "").endswith("nexusmods.com")]
            for n in [n for n in missing if n not in manual]: self.acquire(n)
            if manual: raise OwnerDownloadsRequired(page, manual)
        for step, fn in (("runtime", self.ensure_runtime), ("inis", self.ensure_inis), ("mo2", self.ensure_mo2)):
            fn()
            self._step_done(step)
        for pkg, files in [("skse", ["skse64_loader.exe", "skse64_1_7_104.dll"])] + [(p["artifact"], p["files"]) for p in self.pins.get("root_packages", [])]:
            self.install_root_archive(pkg, files)
            self._step_done(pkg)
        self.configure_mo2()
        self.receipt["status"] = "PROVISIONED"
        atomic_replace_bytes(self.context.mo2 / "modops" / "bootstrap.json", (json.dumps(self.receipt, indent=2) + "\n").encode(), make_parents=True)
        self.save_state(status="PROVISIONED", missing=[], receipt=self.receipt)
        return self.receipt
def provision(bootstrap, *, clock=time.monotonic, sleep=time.sleep, wait_seconds=OWNER_WAIT_SECONDS):
    deadline, state = clock() + wait_seconds, bootstrap.load_state()
    bootstrap.resume_from_state()
    opened = (state.get("missing") or None, state.get("page")) if state.get("page_opened") else None
    while True:
        try: return bootstrap.prepare()
        except OwnerDownloadsRequired as pending:
            print(f"[bootstrap] Owner download required: {pending.page}", flush=True)
            if opened != (pending.missing, str(pending.page)):
                cfg = os.environ.get("MODOPS_BROWSER") or (getattr(bootstrap, "settings", None) or {}).get("browser")
                bootstrap.ops.open_page(pending.page, cfg if isinstance(cfg, str) else None)
                opened = (pending.missing, str(pending.page))
            else: print("[bootstrap] The download page was opened by the earlier run; waiting for the files", flush=True)
            prev = bootstrap.load_state()
            since = prev.get("waiting_since") if prev.get("status") == "WAITING_OWNER_DOWNLOADS" else None
            bootstrap.save_state(status="WAITING_OWNER_DOWNLOADS", missing=pending.missing, page=str(pending.page), page_opened=True, waiting_since=since or time.strftime("%Y-%m-%dT%H:%M:%S%z"), receipt=bootstrap.receipt)
            while clock() < deadline:
                if all(bootstrap.find_archive(n) for n in pending.missing): break
                sleep(1)
            else: raise BootstrapError(f"Required owner downloads did not arrive within {wait_seconds // 60} minutes: {', '.join(pending.missing)}. Progress is saved in {bootstrap.state_path}. Download the files from {pending.page}, then press Start again: bootstrap resumes at this step and keeps the finished ones.")
APP_ID, TARGET = "489830", (1, 7, 104)
# shortcut: 1500 = modops_hardware.SIZE_RULES 220 GiB, +80/500 extrapolated; recalibrate per tier
TIER_GB = {1000: 150, 1500: 220, 2000: 300, 2500: 380, 3000: 460}
GAME_DRIVE_GB, PAGEFILE_MIN_GB = 5, 20  # SKSE/root files + logs; = PAGEFILE_MIN_MB 20480
ORDER = ("steam", "runtime", "auto_update", "space", "long_paths", "pagefile", "vcredist", "dotnet",
         "controlled_folder_access", "onedrive_kfm")
REG_STEAM = (("HKCU", r"Software\Valve\Steam", "SteamPath"),
             ("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
             ("HKLM", r"SOFTWARE\Valve\Steam", "InstallPath"))
AUTO_UPDATE_ON_LAUNCH = "1"  # appmanifest AutoUpdateBehavior: 0 always, 1 only on launch, 2 high
STEPS = {
    "steam": "Install Steam and Skyrim Special Edition (app 489830), start it once, then rerun.",
    "runtime": "Restore runtime 1.7.104 (Steam depot or downgrade patcher); keep auto-update "
               "on 'only on launch'.",
    "auto_update": "Steam > Skyrim SE > Properties > Updates: 'Only update this game when I "
                   "launch it', so 1.7.104 is never patched behind the toolkit.",
    "controlled_folder_access": "Allow SkyrimSE.exe, skse64_loader.exe and ModOrganizer.exe in "
                                "Defender Controlled Folder Access, or the saves cannot be written.",
    "onedrive_kfm": "Move Documents (and mo2_root) out of OneDrive Known Folder Move; synced "
                    "saves and INIs lock and roll back.",
    "space": "Free disk space on the listed drives or set mo2_root to a larger drive.",
    "long_paths": "Accept the one UAC prompt: modops_elevate sets LongPathsEnabled=1.",
    "pagefile": "Accept the one UAC prompt: modops_elevate sets a system-managed pagefile "
                "(>= 20 GB commit).",
    "vcredist": "Accept the VC++ 2015-2022 x64 install offered by bootstrap.ensure_runtime.",
    "dotnet": "Accept the .NET Desktop Runtime install offered by the elevation helper.",
}
class VdfError(ValueError):
    pass
def _tokens(text):
    """Valve KeyValues tokens: quoted strings (with escapes), bare words, braces."""
    i, n, esc = 0, len(text), {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c in "{}":
            yield c, c
            i += 1
        elif c == '"':
            out, i = [], i + 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    out.append(esc.get(text[i + 1], "\\" + text[i + 1]))
                    i += 2
                else:
                    out.append(text[i])
                    i += 1
            if i >= n:
                raise VdfError("unterminated string")
            yield "s", "".join(out)
            i += 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '{}"':
                j += 1
            if not text.startswith("[$", i):  # shortcut: platform conditionals dropped
                yield "s", text[i:j]
            i = j
def _object(it, nested):
    out = {}
    for kind, key in it:
        if kind == "}":
            if nested:
                return out
            raise VdfError("unbalanced '}'")
        if kind != "s":
            raise VdfError("expected a key")
        kind, value = next(it, ("eof", None))
        if kind not in ("s", "{"):
            raise VdfError(f"missing value for {key!r}")
        out[key] = _object(it, True) if kind == "{" else value
    if nested:
        raise VdfError("unclosed '{'")
    return out
def parse_kv(text):
    return _object(iter(list(_tokens(text.lstrip("\ufeff")))), False)
def kv_get(node, key):
    if not isinstance(node, dict):
        return None
    return next((v for k, v in node.items() if k.casefold() == key.casefold()), None)
def libraries(kv):
    """[(path, app ids or None)] from legacy ("1" "D:\\Lib") or modern ("path"/"apps")."""
    out = []
    for key, val in (kv_get(kv, "libraryfolders") or {}).items():
        path = val if isinstance(val, str) else kv_get(val, "path")
        apps = kv_get(val, "apps")
        if key.isdigit() and isinstance(path, str) and path.strip():
            out.append((path, frozenset(apps) if isinstance(apps, dict) else None))
    return out
def steam_roots_from_registry(read_reg):
    """Steam roots from HKCU SteamPath, then the 32- and 64-bit HKLM InstallPath, deduplicated."""
    out, seen = [], set()
    for hive, key, value in REG_STEAM:
        raw = read_reg(hive, key, value)
        if isinstance(raw, str) and raw.strip():
            root = ntpath.normpath(raw.strip().replace("/", "\\"))
            if ntpath.normcase(root) not in seen:
                seen.add(ntpath.normcase(root))
                out.append(root)
    return out
def discover_skyrim(steam_roots, *, read_text, is_file, app_id=APP_ID, mounted=None, notes=None):
    """First fully installed (StateFlags 4) copy; `notes` collects why other libraries failed."""
    notes = [] if notes is None else notes
    for root in steam_roots:
        text = read_text(ntpath.join(root, "steamapps", "libraryfolders.vdf"))
        libs, seen = [(root, None)] + (libraries(parse_kv(text)) if text else []), set()
        for lib, apps in sorted(libs, key=lambda la: la[1] is None or app_id not in la[1]):
            if (fold := ntpath.normcase(ntpath.normpath(lib))) in seen:
                continue
            seen.add(fold)
            if mounted and not mounted(_drive(lib)):
                notes.append(f"library on unmounted drive {_drive(lib)}")
                continue
            acf = read_text(ntpath.join(lib, "steamapps", f"appmanifest_{app_id}.acf"))
            state = kv_get(parse_kv(acf), "AppState") if acf else None
            folder = str(kv_get(state, "installdir") or "")
            if str(kv_get(state, "appid")) != app_id or folder in ("", ".", "..") or any(
                    c in folder for c in "/\\:"):
                continue
            if str(kv_get(state, "StateFlags")) != "4":  # 4 = fully installed, no pending update
                notes.append(f"{lib}: StateFlags {kv_get(state, 'StateFlags')} (not fully installed)")
                continue
            game = ntpath.join(lib, "steamapps", "common", folder)
            if is_file(ntpath.join(game, "SkyrimSE.exe")):
                return {"steam_root": root, "library": lib, "game_root": game,
                        "auto_update": str(kv_get(state, "AutoUpdateBehavior"))}
    return None
def _drive(path): return ntpath.splitdrive(str(path))[0].upper() or "?"
def preflight(*, steam_roots, mo2_root, tier, flags, read_text, is_file, file_version,
              free_gb, target=TARGET, mounted=None):
    """Deterministic verdict + ordered remediation; settings replaces hand-edited JSON."""
    if tier not in TIER_GB:
        raise ValueError(f"unknown tier {tier}")
    rows, notes = {}, []
    try:
        found = discover_skyrim(steam_roots, read_text=read_text, is_file=is_file,
                                mounted=mounted, notes=notes)
        why = "; ".join(["Skyrim SE not found"] + notes)
    except VdfError as exc:
        found, why = None, f"malformed Steam VDF: {exc}"
    rows["steam"] = ("PASS", found["game_root"]) if found else ("FAIL", why)
    if found:
        ver = file_version(ntpath.join(found["game_root"], "SkyrimSE.exe"))
        rows["runtime"] = ("UNVERIFIED", "FileVersion unreadable") if not ver else (
            "PASS" if version_tuple(ver)[:3] == target else "FAIL", f"FileVersion {ver}")
        rows["auto_update"] = ("PASS" if found["auto_update"] == AUTO_UPDATE_ON_LAUNCH else "FAIL",
                               f"AutoUpdateBehavior {found['auto_update']}")
    need = {_drive(mo2_root): TIER_GB[tier]}
    if found:
        need[_drive(found["game_root"])] = need.get(_drive(found["game_root"]), 0) + GAME_DRIVE_GB
    short = {d: (free_gb(d), gb) for d, gb in sorted(need.items())}
    unknown = sorted(d for d, (have, _) in short.items() if have is None)
    low = [f"{d} {have:.0f}/{gb} GB" for d, (have, gb) in short.items() if have is not None
           and have < gb]
    rows["space"] = ("FAIL", "; ".join(low)) if low else (
        ("UNVERIFIED", "unreadable " + ",".join(unknown)) if unknown else ("PASS", str(need)))
    commit = flags.get("pagefile_commit_gb")
    for name, ok in (("long_paths", flags.get("long_paths_enabled")),
                     ("pagefile", None if commit is None else commit >= PAGEFILE_MIN_GB),
                     ("vcredist", flags.get("vcredist_ok")),
                     ("dotnet", flags.get("dotnet_desktop_ok"))):
        rows[name] = ("UNVERIFIED", "not probed") if ok is None else (
            ("PASS", "ok") if ok else ("FAIL", f"{name} not ready"))
    cfa = flags.get("controlled_folder_access")  # Get-MpPreference: 0 off, 1 block, 2 audit
    rows["controlled_folder_access"] = ("UNVERIFIED", "not probed") if cfa is None else (
        ("FAIL", "CFA blocks unlisted writers") if cfa == 1 and not flags.get("cfa_apps_allowed")
        else ("PASS", f"CFA mode {cfa}"))
    docs = flags.get("documents_path")
    synced = [p for p in (docs, mo2_root) if is_onedrive_path(p)]  # B-6: a path component, never a substring (C:\Games\NotOneDrive)
    rows["onedrive_kfm"] = ("UNVERIFIED", "not probed") if docs is None else (
        ("FAIL", "OneDrive: " + ", ".join(synced)) if synced else ("PASS", "ok"))
    checks = [{"check": k, "status": rows[k][0], "detail": rows[k][1]} for k in ORDER if k in rows]
    states = {c["status"] for c in checks}
    status = "BLOCKED" if "FAIL" in states else "UNVERIFIED" if "UNVERIFIED" in states else "READY"
    settings = {"game_root": found["game_root"], "game_data": ntpath.join(found["game_root"],
                "Data")} if found else {}
    return {"schema": "dbw.host-preflight.v1", "tier": tier, "status": status, "checks": checks,
            "remediation": [STEPS[c["check"]] for c in checks if c["status"] != "PASS"],
            "settings": settings}
FULLY_INSTALLED = 4  # StateFlags bit 2 = StateFullyInstalled
DEFAULT_RES = (1920, 1080)
# CHT comes from translated plugin strings: modops_translate refuses sLanguage != ENGLISH.
SKYRIM_KEYS = (("General", "sLanguage", "ENGLISH"),)
PREFS_KEYS = (("Interface", "bDialogueSubtitles", "1"),
              ("Interface", "bGeneralSubtitles", "1"),
              ("Display", "bFull Screen", "0"), ("Display", "bBorderless", "1"))
PREFS_SOURCES = ("SkyrimPrefs.ini", "Skyrim\\SkyrimPrefs.ini", "Medium.ini",
                 "Skyrim\\Medium.ini")
def verify_install(library, *, read_text, is_file):
    """Return (game_root, None) when the manifest proves a full install, else (None, why)."""
    acf = read_text(ntpath.join(library, "steamapps", f"appmanifest_{APP_ID}.acf"))
    if not acf:
        return None, "appmanifest_489830.acf missing"
    try:
        state = kv_get(parse_kv(acf), "AppState")
    except VdfError as exc:
        return None, f"appmanifest unreadable: {exc}"
    if str(kv_get(state, "appid")) != APP_ID:
        return None, "appmanifest appid is not 489830"
    flags = str(kv_get(state, "StateFlags") or "")
    if not flags.isdigit() or not int(flags) & FULLY_INSTALLED:
        return None, f"StateFlags {flags or 'absent'} lacks fully-installed bit 4"
    folder = str(kv_get(state, "installdir") or "")
    if folder.strip() in ("", ".", "..") or any(c in folder for c in "/\\:"):
        return None, f"unsafe installdir {folder!r}"
    game = ntpath.join(library, "steamapps", "common", folder)
    if not is_file(ntpath.join(game, "SkyrimSE.exe")):
        return None, "SkyrimSE.exe missing"
    return game, None
def set_ini(text, section, key, value):
    """Set one key, keeping every other line. Section/key match ignores case like the game."""
    lines, sec, at, end = text.splitlines(), None, None, None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip().casefold()
            if sec == section.casefold():
                end = i + 1
        elif sec == section.casefold():
            end = i + 1 if s else end
            if s.partition("=")[0].strip().casefold() == key.casefold():
                at = i
    if at is not None:
        lines[at] = f"{key}={value}"
    elif end is not None:
        lines.insert(end, f"{key}={value}")
    else:
        lines += ([""] if lines else []) + [f"[{section}]", f"{key}={value}"]
    return "\r\n".join(lines) + "\r\n"
def resolution(hardware):
    """(width, height) from modops_hardware, or 1920x1080 when absent or implausible."""
    try:
        w, h = int((hardware or {})["width"]), int((hardware or {})["height"])
    except (KeyError, TypeError, ValueError):
        return DEFAULT_RES
    return (w, h) if 640 <= w <= 16384 and 480 <= h <= 16384 else DEFAULT_RES
def write_atomic(path, text):
    folder = ntpath.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".seed-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(text.encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
def is_readonly(path):
    return os.path.exists(path) and not os.access(path, os.W_OK)
def onedrive_roots(env=None):
    """OneDrive sync roots; Known Folder Move puts Documents inside one of them."""
    env = os.environ if env is None else env
    return [env[k] for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if env.get(k)]
def _under(path, root):
    p, r = (ntpath.normcase(ntpath.normpath(x)).rstrip("\\") for x in (path, root))
    return p == r or p.startswith(r + "\\")
class BethesdaRegistry:
    """HKLM\\SOFTWARE\\WOW6432Node\\Bethesda Softworks\\Skyrim Special Edition, value Installed Path."""
    KEY, NAME = r"SOFTWARE\Bethesda Softworks\Skyrim Special Edition", "Installed Path"
    def get(self):
        import winreg
        try:
            with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, self.KEY, 0,
                                  0x20019 | winreg.KEY_WOW64_32KEY) as key:
                return winreg.QueryValueEx(key, self.NAME)[0]
        except OSError:
            return None
    def set(self, value):
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, self.KEY, 0,
                                0x20006 | winreg.KEY_WOW64_32KEY) as key:
            winreg.SetValueEx(key, self.NAME, 0, winreg.REG_SZ, value)
def seed_environment(game, *, registry, local_appdata, make_dir=os.makedirs):
    """Installed Path registry value and %LOCALAPPDATA%\\Skyrim Special Edition (plugins.txt)."""
    want, have = game.rstrip("\\") + "\\", registry.get()
    status = "PRESENT"
    if not isinstance(have, str) or ntpath.normcase(have.rstrip("\\")) != ntpath.normcase(game.rstrip("\\")):
        try:
            registry.set(want)
            status = "SEEDED" if registry.get() == want else "VERIFY_FAILED"
        except PermissionError:
            status = "ELEVATION_REQUIRED"
    if not local_appdata:
        return {"registry": status, "appdata": "LOCALAPPDATA_UNSET"}
    make_dir(ntpath.join(local_appdata, "Skyrim Special Edition"), exist_ok=True)
    return {"registry": status, "appdata": "ENSURED"}
def _blocked(verdict, reason):
    return {"verdict": verdict, "seeded": [], "reason": reason}
def seed_first_launch(*, library, ini_dir, hardware=None, read_text, is_file,
                      write=write_atomic, profile_dir=None, cloud_roots=None,
                      readonly=is_readonly, registry=None, local_appdata=None,
                      make_dir=os.makedirs):
    """SEEDED / ALREADY_PRESENT / BLOCKED_*; idempotent, never overwrites an owner INI.

    With profile_dir (MO2 LocalSettings) the profile's Skyrim.ini / SkyrimPrefs.ini are
    seeded too, so the game sees the same keys with and without the MO2 VFS."""
    dirs = {"": ini_dir, **({"profile/": profile_dir} if profile_dir else {})}
    roots = onedrive_roots() if cloud_roots is None else cloud_roots
    cloud = [d for d in dirs.values() if any(_under(d, r) for r in roots)]
    if cloud:
        return _blocked("BLOCKED_ONEDRIVE", f"INI folder inside OneDrive: {cloud[0]}")
    targets = {p + n: ntpath.join(d, n) for p, d in dirs.items()
               for n in ("Skyrim.ini", "SkyrimPrefs.ini")}
    locked = [t for t, p in targets.items() if is_file(p) and readonly(p)]
    if locked:
        return _blocked("BLOCKED_READ_ONLY_INI", "read-only INI: " + ", ".join(locked))
    missing = [t for t, p in targets.items() if not is_file(p)]
    local = None
    if profile_dir:
        text = (read_text(ntpath.join(profile_dir, "settings.ini")) or "").casefold()
        local = "localsettings=true" in text.replace(" ", "")
    if not missing:
        return {"verdict": "ALREADY_PRESENT", "seeded": [], "reason": None,
                "local_settings": local}
    game, why = verify_install(library, read_text=read_text, is_file=is_file)
    base = read_text(ntpath.join(game, "Skyrim_Default.ini")) if game else None
    if not base:
        return _blocked("BLOCKED_UNINSTALLED", why or "Skyrim_Default.ini missing")
    w, h = resolution(hardware)
    prefs = next((t for t in (read_text(ntpath.join(game, s)) for s in PREFS_SOURCES)
                  if t), "")
    texts = {"Skyrim.ini": (base, SKYRIM_KEYS),
             "SkyrimPrefs.ini": (prefs, PREFS_KEYS + (("Display", "iSize W", str(w)),
                                                      ("Display", "iSize H", str(h))))}
    for name in missing:
        text, keys = texts[ntpath.basename(targets[name])]
        for section, key, value in keys:
            text = set_ini(text.lstrip("\ufeff"), section, key, value)
        write(targets[name], text)
    env = seed_environment(game, registry=registry or BethesdaRegistry(), make_dir=make_dir,
                           local_appdata=os.environ.get("LOCALAPPDATA") if local_appdata is None
                           else local_appdata)
    return {"verdict": "SEEDED", "seeded": missing, "game_root": game,
            "resolution": f"{w}x{h}", "reason": None, "local_settings": local, **env}
def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "go": return print("Use modops_bootstrap.py go --profile <profile> [go options]", file=sys.stderr) or 2
    profile = args[args.index("--profile") + 1] if "--profile" in args else "ModOps-Main"
    try:
        provision(Bootstrap(Path(__file__).resolve().parents[1], profile=profile))
        return __import__("modops").main(args)
    except (BootstrapError, OSError, ValueError, KeyError) as exc:
        print(f"[bootstrap] {exc}", file=sys.stderr)
        return 2
if __name__ == "__main__": raise SystemExit(main())
