"""Pinned first-run provisioning before the launcher's normal go command.

No network, registry, installer or game access occurs at import. Tests inject
operations and use only temporary directories. Nexus downloads remain owner clicks.
"""
from __future__ import annotations

import configparser
import ctypes
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path
from types import SimpleNamespace

from modops_shared import atomic_replace_bytes, hash_file

SUPPORTED_RUNTIME = (1, 7, 104)
STEAM_APP_ID = "489830"
PIN_FILE = Path(__file__).resolve().parents[1] / "config" / "bootstrap-lock.json"
# Skyrim, MO2's virtual file system and many mod tools are not long-path aware,
# so Windows MAX_PATH (260 including the terminating NUL) applies even when the
# Windows long-path policy is enabled. Measured on a 1,385-mod install: the
# deepest "<mod folder>\<file>" is 194 characters and the deepest file inside
# one mod is 159. Install staging uses mods\.modops-stage-<32 hex>\unpacked\.
WINDOWS_MAX_PATH = 260
DEEPEST_INSTALLED_MOD_PATH = 194
DEEPEST_MOD_RELATIVE_PATH = 159
INSTALL_STAGING_PREFIX = len(".modops-stage-") + 32 + len("\\unpacked\\")
VC_RUNTIME_PAGE = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"
# The modlist needs the base game, its update and all three official DLC masters.
REQUIRED_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
PAGEFILE_MIN_MB = 20480
OWNER_WAIT_SECONDS = 3600
STATE_SCHEMA = "dragonbreak.bootstrap-state.v1"
PAGEFILE_STEP = (
    "Press Win+R, run sysdm.cpl, open Advanced > Performance Settings > Advanced > Virtual memory > "
    "Change, select the system drive, choose 'System managed size' (or a custom maximum of at least "
    f"{PAGEFILE_MIN_MB} MB), click Set and OK, then restart Windows.")
DEFENDER_STEP = (
    "Open Windows Security > Virus & threat protection > Manage settings > Exclusions > "
    "Add or remove exclusions > Add an exclusion > Folder, and add each folder listed here.")
STEAM_UPDATE_STEP = (
    "In Steam open Library, right-click Skyrim Special Edition > Properties > Updates and set "
    "Automatic Updates to 'Only update this game when I launch it'; always start the game from "
    "Dragon Break Workshop, never with Steam's Play button. A Steam update past 1.7.104 stops every "
    "SKSE plugin and bootstrap refuses to continue until 1.7.104 is restored.")


def pagefile_status(entries):
    """Classify the registry PagingFiles value: (status, detail).

    Entries are "<path> <initial MB> <maximum MB>"; "?:\\pagefile.sys", a bare
    path or sizes "0 0" mean Windows manages the size.
    """
    if entries is None:
        return "UNVERIFIED", "the pagefile setting could not be read"
    managed, maximum = False, 0
    for entry in (str(value).strip() for value in entries):
        if not entry:
            continue
        parts = entry.split()
        sizes = [int(value) for value in parts[1:3] if value.isdigit()]
        if parts[0].startswith("?:") or len(sizes) < 2 or sizes == [0, 0]:
            managed = True
        else:
            maximum += sizes[1]
    if managed:
        return "OK", "system-managed pagefile"
    if maximum >= PAGEFILE_MIN_MB:
        return "OK", f"custom pagefile maximum {maximum} MB"
    if maximum:
        return "WARN", f"custom pagefile maximum is {maximum} MB, below {PAGEFILE_MIN_MB} MB"
    return "WARN", "no pagefile is configured"


def _folded(path):
    """Comparable form: junctions and 8.3 short names resolved, case folded."""
    return os.path.normcase(os.path.realpath(str(path))).rstrip("\\/")


def under_any(path, roots):
    """The first root that is path itself or one of its ancestors, else None."""
    target = _folded(path)
    for root in roots:
        base = _folded(root) if root else ""
        if base and (target == base or target.startswith(base + os.sep)):
            return root
    return None


def defender_uncovered(folders, exclusions):
    """Folders not covered by a plain Defender folder exclusion (wildcards ignored)."""
    plain = [value for value in exclusions if value and not re.search(r"[*?%]", value)]
    return [folder for folder in folders if under_any(folder, plain) is None]


def steam_auto_update(manifest_text):
    """AutoUpdateBehavior of an appmanifest: 0 always, 1 only on launch, 2 high priority."""
    state = parse_vdf(manifest_text).get("AppState", {})
    value = state.get("AutoUpdateBehavior", "0") if isinstance(state, dict) else "0"
    return str(value)


class BootstrapError(RuntimeError):
    pass


def deepest_mod_path_length(mo2_root):
    """Length of the deepest mod file path an install under mo2_root creates."""
    mods = len(str(Path(mo2_root) / "mods"))
    return mods + 1 + max(DEEPEST_INSTALLED_MOD_PATH,
                          INSTALL_STAGING_PREFIX + DEEPEST_MOD_RELATIVE_PATH)


def require_short_install_root(mo2_root):
    """Refuse an MO2 root whose deepest mod path would exceed MAX_PATH."""
    deepest = deepest_mod_path_length(mo2_root)
    limit = WINDOWS_MAX_PATH - 1
    if deepest > limit:
        longest_root = len(str(Path(mo2_root))) - (deepest - limit)
        raise BootstrapError(
            f"Install folder is too long: the deepest mod path under {mo2_root} would be "
            f"{deepest} characters, over the Windows limit of {limit}. Move the Dragon Break "
            f"Workshop folder to a short path such as C:\\DBW, or set mo2_root in "
            f"config/local-settings.json to a folder of at most {longest_root} characters, "
            "then start again. Windows long-path settings are not changed.")


class OwnerDownloadsRequired(BootstrapError):
    def __init__(self, page, missing):
        self.page, self.missing = Path(page), missing
        super().__init__(f"Download the listed official archives: {page}")


def version_tuple(value):
    return tuple(int(n) for n in re.findall(r"\d+", str(value)))


def parse_vdf(text):
    """Steam's quoted key/value and brace format, including legacy library paths."""
    tokens = []
    for match in re.finditer(r'//[^\n]*|"((?:\\.|[^"\\])*)"|([{}])', text):
        if match.group(1) is not None:
            tokens.append(re.sub(r'\\(["\\])', r'\1', match.group(1)))
        elif match.group(2):
            tokens.append(match.group(2))
    pos = 0

    def object_(nested=False):
        nonlocal pos
        result = {}
        while pos < len(tokens):
            key = tokens[pos]
            pos += 1
            if key == "}" and nested:
                return result
            if key in ("{", "}") or pos >= len(tokens):
                raise BootstrapError("Invalid Steam VDF structure")
            value = tokens[pos]
            pos += 1
            result[key] = object_(True) if value == "{" else value
        if nested:
            raise BootstrapError("Unclosed Steam VDF object")
        return result

    return object_()


def discover_game(steam_roots, app_id=STEAM_APP_ID):
    libraries = []
    for steam in map(Path, steam_roots):
        libraries.append(steam)
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            data = parse_vdf(vdf.read_text(encoding="utf-8-sig"))
            entries = data.get("libraryfolders", data.get("LibraryFolders", {}))
            for key, value in entries.items():
                if key.isdigit():
                    path = value.get("path") if isinstance(value, dict) else value
                    if isinstance(path, str):
                        libraries.append(Path(path))
    for library in dict.fromkeys(libraries):
        manifest = library / "steamapps" / f"appmanifest_{app_id}.acf"
        if not manifest.is_file():
            continue
        state = parse_vdf(manifest.read_text(encoding="utf-8-sig")).get("AppState", {})
        if str(state.get("appid")) != app_id:
            continue
        folder = state.get("installdir", "")
        if not folder or folder in (".", "..") or re.search(r"[/\\:]", folder):
            raise BootstrapError("Unsafe Steam installdir")
        game = library / "steamapps" / "common" / folder
        if (game / "SkyrimSE.exe").is_file():
            return game.resolve()
    raise BootstrapError(f"Steam Skyrim SE app {app_id} was not found")


def known_folder(folder_id, fallback):
    if os.name != "nt":
        return Path(fallback)
    guid = ctypes.create_string_buffer(uuid.UUID(folder_id).bytes_le)
    value = ctypes.c_wchar_p()
    result = ctypes.windll.shell32.SHGetKnownFolderPath(
        ctypes.byref(guid), 0, None, ctypes.byref(value))
    if result:
        raise BootstrapError("Windows known-folder lookup failed")
    try:
        return Path(value.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(value)


def _interactive_vcredist_session():
    """Fail closed before opening a modal consent window on unattended runs.

    A Pythonw or scheduled child without stdin cannot prove that anyone is
    attending, even if its window station is visible. It returns an owner
    action instead of a modal prompt. Redirected CLI and CI jobs also refuse.
    DBW_UNATTENDED=1 explicitly prohibits desktop interaction.
    """
    if str(os.environ.get("DBW_UNATTENDED", "")).casefold() in ("1", "yes", "true", "on"):
        return False
    if str(os.environ.get("CI", "")).casefold() not in ("", "0", "false", "no"):
        return False
    if sys.stdin is None:
        return False
    try:
        if not sys.stdin.isatty():
            return False
    except (AttributeError, OSError, ValueError):
        return False
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        class UserObjectFlags(ctypes.Structure):
            _fields_ = [("fInherit", wintypes.BOOL), ("fReserved", wintypes.BOOL),
                        ("dwFlags", wintypes.DWORD)]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetProcessWindowStation.restype = wintypes.HANDLE
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        user32.GetUserObjectInformationW.restype = wintypes.BOOL
        station = user32.GetProcessWindowStation()
        if not station:
            return False
        flags, needed = UserObjectFlags(), wintypes.DWORD()
        if not user32.GetUserObjectInformationW(
                station, 1, ctypes.byref(flags), ctypes.sizeof(flags), ctypes.byref(needed)):
            return False
        return bool(flags.dwFlags & 0x1)  # WSF_VISIBLE
    except (AttributeError, OSError, TypeError, ValueError):
        return False


class NativeOps:
    def steam_roots(self):
        import winreg
        result = []
        for hive, key, name in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    result.append(winreg.QueryValueEx(handle, name)[0])
            except FileNotFoundError:
                pass
        return result

    def documents(self):
        return known_folder("FDD39AD0-238F-46AF-ADB4-6C85480369C7", Path.home() / "Documents")

    def downloads(self):
        return known_folder("374DE290-123F-4565-9164-39C4925E467B", Path.home() / "Downloads")

    def runtime_version(self, exe):
        import modops
        return modops.file_version(exe)

    def download(self, url, target):
        request = urllib.request.Request(url, headers={"User-Agent": "DragonBreak-Workshop"})
        with urllib.request.urlopen(request, timeout=120) as source, target.open("wb") as dest:
            shutil.copyfileobj(source, dest, 1 << 20)

    def extract(self, archive, destination, seven_zip):
        import modops
        modops.extract(archive, destination, seven_zip)

    def snapshot(self, context, game_files):
        import modops
        return modops.snapshot(context, game_files=game_files)

    def vcredist_installed(self, minimum):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
                installed = winreg.QueryValueEx(handle, "Installed")[0]
                version = winreg.QueryValueEx(handle, "Version")[0]
            return installed == 1 and version_tuple(version) >= version_tuple(minimum)
        except FileNotFoundError:
            return False

    def program_files(self):
        return [value for value in dict.fromkeys(
            os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")) if value]

    def game_registry_path(self):
        """Bethesda's 'Installed Path', written when the game first starts from Steam."""
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Bethesda Softworks\Skyrim Special Edition",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as handle:
                value = winreg.QueryValueEx(handle, "Installed Path")[0]
            return value if isinstance(value, str) and value.strip() else None
        except OSError:
            return None

    def pagefile_entries(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
                value = winreg.QueryValueEx(handle, "PagingFiles")[0]
        except OSError:
            return None
        return [value] if isinstance(value, str) else list(value)

    def defender_exclusions(self):
        """Read-only Get-MpPreference; None when Defender or the list is not readable."""
        try:
            checked = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "(Get-MpPreference -ErrorAction Stop).ExclusionPath"],
                capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        lines = [line.strip() for line in checked.stdout.splitlines() if line.strip()]
        # Non-administrators receive "N/A: Must be an administrator to view exclusions".
        if checked.returncode or any(line.startswith("N/A") for line in lines):
            return None
        return lines

    def verify_microsoft_signature(self, exe):
        helper = Path(__file__).with_name("bootstrap-signature.ps1")
        checked = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(helper), "-File", str(exe)], capture_output=True, text=True, timeout=90)
        if checked.returncode:
            raise BootstrapError("VC++ runtime signature is not valid Microsoft Corporation")

    def confirm_vcredist(self, pin):
        """Return None without opening a MessageBox when consent is unavailable."""
        if not _interactive_vcredist_session():
            return None  # Owner action required; never block an unattended run.
        text = ("The Microsoft Visual C++ 2015-2022 Redistributable (x64), version "
                f"{pin['version']} or later, is required by SKSE plugins and is missing.\n\n"
                "Download the free official Microsoft installer and run it now? Windows asks "
                "for administrator approval.\n\nChoose No to stop; you can install it "
                f"yourself from {VC_RUNTIME_PAGE} and start again.")
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MessageBoxW.restype = ctypes.c_int
        # MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2 | MB_SETFOREGROUND | MB_TOPMOST
        answer = user32.MessageBoxW(None, text, "Dragon Break Workshop", 0x4 | 0x20 | 0x100 | 0x10000 | 0x40000)
        return answer == 6  # IDYES

    def install_vcredist(self, exe):
        from ctypes import wintypes

        class ShellInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
                        ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                        ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                        ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                        ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                        ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
                        ("hProcess", wintypes.HANDLE)]

        info = ShellInfo()
        info.cbSize, info.fMask, info.lpVerb = ctypes.sizeof(info), 0x40, "runas"
        info.lpFile, info.lpParameters, info.nShow = str(exe), "/install /quiet /norestart", 0
        shell = ctypes.WinDLL("shell32", use_last_error=True)
        shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellInfo)]
        shell.ShellExecuteExW.restype = wintypes.BOOL
        if not shell.ShellExecuteExW(ctypes.byref(info)):
            raise BootstrapError(f"VC++ runtime installation/UAC was cancelled or failed ({ctypes.get_last_error()})")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        try:
            kernel.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
            code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
                raise BootstrapError("Cannot verify VC++ installer exit status")
            return code.value
        finally:
            kernel.CloseHandle(info.hProcess)

    def open_page(self, path, browser=None):
        uri = path.resolve().as_uri()
        exe = Path(str(browser)) if browser else None
        if exe and exe.is_absolute() and exe.suffix.lower() == ".exe" and exe.is_file():
            try:
                subprocess.Popen([str(browser), uri], shell=False, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                return
            except OSError:
                pass
        elif browser:
            print(f"WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
        webbrowser.open(uri)


def _regular(path):
    for part in (path, *path.parents):
        if part.is_symlink() or (part.exists() and
                getattr(part.lstat(), "st_file_attributes", 0) & 0x400):
            raise BootstrapError(f"Link/reparse point refused: {part}")
    return path.is_file()


class Bootstrap:
    def __init__(self, project, *, ops=None, pins=None, profile="ModOps-Main"):
        self.project = Path(project).resolve()
        self.ops = ops or NativeOps()
        self.pins = pins if pins is not None else json.loads(PIN_FILE.read_text(encoding="utf-8"))
        if not profile or profile in (".", "..") or re.search(r"[/\\:]", profile):
            raise BootstrapError("Invalid bootstrap profile")
        self.profile = profile
        self.cache = self.project / ".bootstrap" / "downloads"
        self.state_path = self.project / ".bootstrap" / "state.json"
        self.receipt = {"schema": "dragonbreak.bootstrap.v1", "artifacts": [], "snapshots": []}
        self.seven_zip = None

    def _pin(self, name):
        pin = self.pins["artifacts"][name]
        parsed = urllib.parse.urlparse(pin["url"])
        if (parsed.scheme != "https" or parsed.username or parsed.password or
                not re.fullmatch(r"[0-9a-f]{64}", pin.get("sha256", "")) or
                not re.fullmatch(r"[A-Za-z0-9_.-]+", pin.get("filename", ""))):
            raise BootstrapError(f"Invalid bootstrap pin: {name}")
        return pin

    def _verified(self, path, pin):
        return _regular(path) and hash_file(path) == pin["sha256"]

    def find_archive(self, name):
        pin = self._pin(name)
        folders = [self.cache, Path(self.settings["downloads_dir"]), Path(self.ops.downloads())]
        for folder in dict.fromkeys(folders):
            candidate = folder / pin["filename"]
            if self._verified(candidate, pin):
                return candidate
            if not folder.is_dir():
                continue
            prefixes = pin.get("filename_prefixes", [Path(pin["filename"]).stem])
            prefixes = tuple(value.casefold() for value in prefixes)
            for candidate in folder.iterdir():
                if candidate.name.casefold().startswith(prefixes) and self._verified(candidate, pin):
                    return candidate
        return None

    def acquire(self, name):
        pin = self._pin(name)
        found = self.find_archive(name)
        if found:
            self.receipt["artifacts"].append({"name": name, "url": pin["url"],
                                               "sha256": pin["sha256"], "path": str(found)})
            return found
        host = urllib.parse.urlparse(pin["url"]).hostname or ""
        if pin.get("owner_click") or host.endswith("nexusmods.com"):
            raise OwnerDownloadsRequired(self.owner_page([name]), [name])
        if host not in ("github.com", "www.python.org", "download.visualstudio.microsoft.com"):
            raise BootstrapError(f"Unapproved official download host: {host}")
        _regular(self.cache)  # Also checks ancestors before any download writes.
        self.cache.mkdir(parents=True, exist_ok=True)
        target = self.cache / pin["filename"]
        temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".download")
        try:
            self.ops.download(pin["url"], temporary)
            if not self._verified(temporary, pin):
                raise BootstrapError(f"SHA-256 mismatch for {pin['filename']}")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        self.receipt["artifacts"].append({"name": name, "url": pin["url"],
                                           "sha256": pin["sha256"], "path": str(target)})
        return target

    def owner_page(self, names):
        rows = []
        for name in names:
            pin = self._pin(name)
            rows.append('<li><a href="' + html.escape(pin["url"], quote=True) + '">' +
                        html.escape(name + " " + pin["version"]) + "</a><br>" +
                        html.escape(pin["filename"]) + "<br>SHA-256: " + pin["sha256"] + "</li>")
        page = Path(self.settings["downloads_dir"]) / "modops-bootstrap-downloads.html"
        _regular(page)
        content = ("<!doctype html><meta charset=utf-8><title>Dragon Break Workshop downloads</title>"
                   "<h1>Required official downloads</h1><p>Click the publisher links, sign in if needed, "
                   "and download the listed versions. Your normal Windows Downloads folder is watched "
                   "as well as this cache. Files are verified before installation.</p><ul>" +
                   "".join(rows) + "</ul>")
        atomic_replace_bytes(page, content.encode("utf-8"), make_parents=True)
        return page

    def discover(self):
        settings_path = self.project / "config" / "local-settings.json"
        if settings_path.exists() and not _regular(settings_path):
            raise BootstrapError("Unsafe local-settings.json")
        settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
        if not isinstance(settings, dict):
            raise BootstrapError("local-settings.json must contain an object")
        game = settings.get("game_root")
        if not game and settings.get("game_data"):
            game = str(Path(settings["game_data"]).parent)
        game = Path(game).resolve() if game else discover_game(self.ops.steam_roots())
        actual = self.ops.runtime_version(game / "SkyrimSE.exe")
        if version_tuple(actual)[:3] != SUPPORTED_RUNTIME:
            raise BootstrapError(f"Unsupported Skyrim runtime {actual}; required 1.7.104")
        defaults = {"game_root": str(game), "game_data": str(game / "Data"),
                    "mo2_root": str(self.project / "MO2"),
                    "backup_dir": str(self.project / "Backups"), "ini_dir": None}
        if "ini_dir" not in settings:
            # Only an unconfigured INI folder consults the Windows Documents folder.
            documents = Path(self.ops.documents()).resolve() / "My Games" / "Skyrim Special Edition"
            defaults["ini_dir"] = str(documents)
        for key, value in defaults.items():
            settings.setdefault(key, value)
        for key in defaults:
            if not isinstance(settings[key], str) or not settings[key].strip():
                raise BootstrapError(f"Existing local setting {key} is empty or invalid; configure it before Start")
            if not Path(settings[key]).is_absolute():
                raise BootstrapError(f"Local setting {key} must be an absolute path")
        settings.setdefault("downloads_dir", str(Path(settings["mo2_root"]).resolve() / "downloads"))
        if not isinstance(settings["downloads_dir"], str) or not settings["downloads_dir"].strip():
            raise BootstrapError("Existing local setting downloads_dir is empty or invalid; configure it before Start")
        if not Path(settings["downloads_dir"]).is_absolute():
            raise BootstrapError("Local setting downloads_dir must be an absolute path")
        self.refuse_program_files(game, settings)
        require_short_install_root(Path(settings["mo2_root"]).resolve())
        self.settings, self.game = settings, game
        self.context = SimpleNamespace(game=game, mo2=Path(settings["mo2_root"]).resolve(),
                                       ini=Path(settings["ini_dir"]).resolve(), backup=Path(settings["backup_dir"]).resolve(),
                                       profile=self.profile)
        self.context.profile_dir = self.context.mo2 / "profiles" / self.profile
        payload = (json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        if not settings_path.exists() or json.loads(settings_path.read_text(encoding="utf-8")) != settings:
            atomic_replace_bytes(settings_path, payload, make_parents=True)

    def tools_dir(self, settings):
        """Same default as modops.Context: <mo2 parent>/ModOps-Tools."""
        value = settings.get("tools_dir")
        if isinstance(value, str) and value.strip() and Path(value).is_absolute():
            return Path(value)
        return Path(settings["mo2_root"]).resolve().parent / "ModOps-Tools"

    def refuse_program_files(self, game, settings):
        """UAC-protected roots break MO2's VFS, SKSE installs and tool writes."""
        protected = self.ops.program_files()
        game_step = ("In Steam open Settings > Storage, add a library folder outside Program Files "
                     "(for example D:\\SteamLibrary), select Skyrim Special Edition and choose Move; "
                     "if config/local-settings.json sets game_root or game_data, update them, then start again.")
        folder_step = ("Move the Dragon Break Workshop folder to a short path outside Program Files such "
                       "as C:\\DBW, or set mo2_root, tools_dir and downloads_dir in config/local-settings.json "
                       "to folders outside Program Files, then start again.")
        for label, path, step in (("Skyrim game folder", game, game_step),
                                  ("Dragon Break Workshop folder", self.project, folder_step),
                                  ("MO2 folder", Path(settings["mo2_root"]), folder_step),
                                  ("Tools folder", self.tools_dir(settings), folder_step),
                                  ("Downloads folder", Path(settings["downloads_dir"]), folder_step)):
            root = under_any(path, protected)
            if root is not None:
                raise BootstrapError(
                    f"{label} is inside {root}: {path}. Windows protects Program Files with UAC, so MO2, "
                    f"SKSE and the mod tools cannot write there reliably. {step}")

    def refuse_unlaunched_game(self):
        """A game never started from Steam lacks its registry install path and INIs."""
        inis = [self.context.ini / name for name in ("Skyrim.ini", "SkyrimPrefs.ini")]
        if any(path.exists() for path in inis) or self.ops.game_registry_path():
            return
        raise BootstrapError(
            "Skyrim Special Edition has never been started on this PC: there are no INIs in "
            f"{self.context.ini} and no Bethesda 'Installed Path' registry entry. Owner step: in Steam set "
            "Skyrim Special Edition > Properties > Updates to 'Only update this game when I launch it' "
            "(cancel any update Steam starts), start it once (Play), wait for the launcher or main menu, "
            "quit, then start again.")

    def refuse_missing_masters(self):
        data = self.game / "Data"
        missing = [name for name in REQUIRED_MASTERS if not (data / name).is_file()]
        if missing:
            raise BootstrapError(
                f"Required game masters are missing from {data}: {', '.join(missing)}. Skyrim Special "
                "Edition always includes Dawnguard, HearthFires and Dragonborn, so the install is damaged "
                "or a tool deleted them. Restore them from a backup of this game version, or run Steam > "
                "Library > right-click Skyrim Special Edition > Properties > Installed Files > Verify "
                "integrity of game files (this downloads Steam's current version: afterwards the game must "
                "still report 1.7.104), then start again.")

    def preflight(self):
        """Advisory WARN/UNVERIFIED rows with exact owner steps; never refuses."""
        rows = []
        status, detail = pagefile_status(self.ops.pagefile_entries())
        rows.append({"check": "pagefile", "status": status, "detail": detail,
                     "owner_step": None if status == "OK" else PAGEFILE_STEP})
        folders = [str(path) for path in dict.fromkeys(
            (self.game, self.context.mo2, self.tools_dir(self.settings), Path(self.settings["downloads_dir"])))]
        exclusions = self.ops.defender_exclusions()
        if exclusions is None:
            rows.append({"check": "defender_exclusions", "status": "UNVERIFIED",
                         "detail": "Windows Defender exclusions are not readable without administrator "
                                   "rights or Defender is not active; check them yourself: " + "; ".join(folders),
                         "owner_step": DEFENDER_STEP})
        else:
            uncovered = defender_uncovered(folders, exclusions)
            rows.append({"check": "defender_exclusions", "status": "WARN" if uncovered else "OK",
                         "detail": ("not excluded from scanning: " + "; ".join(uncovered)) if uncovered
                         else "all game, MO2, tools and downloads folders are excluded",
                         "owner_step": DEFENDER_STEP if uncovered else None})
        manifest = self.game.parent.parent / f"appmanifest_{STEAM_APP_ID}.acf"
        if self.game.parent.name.casefold() == "common" and manifest.is_file():
            behavior = steam_auto_update(manifest.read_text(encoding="utf-8-sig"))
            ok = behavior == "1"
            rows.append({"check": "steam_auto_update", "status": "OK" if ok else "WARN",
                         "detail": f"appmanifest AutoUpdateBehavior={behavior}" +
                                   ("" if ok else " (Steam updates the game automatically)"),
                         "owner_step": None if ok else STEAM_UPDATE_STEP})
        else:
            rows.append({"check": "steam_auto_update", "status": "UNVERIFIED",
                         "detail": f"no Steam appmanifest next to {self.game}", "owner_step": STEAM_UPDATE_STEP})
        for row in rows:
            step = f" Owner step: {row['owner_step']}" if row["owner_step"] else ""
            print(f"[preflight] {row['status']} {row['check']}: {row['detail']}.{step}", flush=True)
        self.receipt["preflight"] = rows
        return rows

    def load_state(self):
        if not self.state_path.exists():
            return {}
        if not _regular(self.state_path):
            raise BootstrapError("Unsafe bootstrap state file")
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except ValueError:
            return {}
        return state if isinstance(state, dict) and state.get("schema") == STATE_SCHEMA else {}

    def save_state(self, **changes):
        state = self.load_state()
        state.update(changes, schema=STATE_SCHEMA)
        _regular(self.state_path)
        atomic_replace_bytes(self.state_path, (json.dumps(state, indent=2) + "\n").encode("utf-8"),
                             make_parents=True)
        return state

    def _step_done(self, name):
        state = self.load_state()
        done = [step for step in state.get("completed", []) if step != name] + [name]
        self.save_state(completed=done, receipt=self.receipt)

    def extractor(self):
        if self.seven_zip is None:
            self.seven_zip = self.acquire("sevenzip")
        return self.seven_zip

    def _stage(self, name):
        archive = self.acquire(name)
        stage_root = self.project / ".bootstrap" / "staging"
        _regular(stage_root)
        stage_root.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=name + "-", dir=stage_root))
        try:
            self.ops.extract(archive, stage, None if archive.suffix.lower() == ".zip" else self.extractor())
            return stage
        except BaseException:
            self._clean_stage(stage)
            raise

    def _clean_stage(self, stage):
        root = (self.project / ".bootstrap" / "staging").resolve()
        if stage.is_symlink() or stage.resolve().parent != root:
            raise BootstrapError("Untrusted bootstrap staging path")
        shutil.rmtree(stage)

    def _snapshot(self, files=()):
        snapshot = self.ops.snapshot(self.context, list(files))
        if not snapshot:
            raise BootstrapError("Bootstrap snapshot was not confirmed")
        self.receipt["snapshots"].append(str(snapshot))
        return Path(snapshot)

    def ensure_runtime(self):
        pin = self._pin("vcredist")
        if self.ops.vcredist_installed(pin["version"]):
            return
        consent = self.ops.confirm_vcredist(pin)
        if consent is not True:
            reason = ("owner action required: no interactive desktop consent is available"
                      if consent is None else "installation was declined")
            raise BootstrapError(
                f"Microsoft Visual C++ x64 runtime {pin['version']} or later is missing; "
                f"{reason}. Install the free official package from "
                f"{VC_RUNTIME_PAGE} (direct download {pin['url']}), then start again.")
        exe = self.acquire("vcredist")
        self.ops.verify_microsoft_signature(exe)
        result = self.ops.install_vcredist(exe)
        if result == 3010:
            raise BootstrapError("VC++ runtime installed; Windows restart is required before continuing")
        if result not in (0, 1638) or not self.ops.vcredist_installed(pin["version"]):
            raise BootstrapError(f"VC++ runtime installation could not be verified (exit {result})")

    def ensure_inis(self):
        wanted = {"Skyrim.ini": [self.game / "Skyrim_Default.ini"],
                  "SkyrimPrefs.ini": [self.game / "SkyrimPrefs.ini", self.game / "Skyrim" / "SkyrimPrefs.ini",
                                      self.game / "Medium.ini", self.game / "Skyrim" / "Medium.ini"]}
        copies = []
        for name, candidates in wanted.items():
            dest = self.context.ini / name
            if dest.exists():
                if not _regular(dest):
                    raise BootstrapError(f"Unsafe INI path: {dest}")
                continue
            source = next((p for p in candidates if _regular(p)), None)
            if source is None:
                raise BootstrapError(f"Game-supplied source for {name} is missing")
            copies.append((source, dest))
        if copies:
            self._snapshot()
            for source, dest in copies:
                atomic_replace_bytes(dest, source.read_bytes(), make_parents=True)
                self.receipt.setdefault("inis", []).append({"source": str(source), "copy": str(dest),
                                                            "sha256": hash_file(source)})

    def ensure_mo2(self):
        exe = self.context.mo2 / "ModOrganizer.exe"
        if _regular(exe):
            return
        portable = self.context.mo2 / "portable.txt"
        portable_exists = _regular(portable)
        if portable.exists() and not portable_exists:
            raise BootstrapError("Existing portable.txt is not a regular file")
        stage = self._stage("mo2")
        try:
            matches = list(stage.rglob("ModOrganizer.exe"))
            if len(matches) != 1:
                raise BootstrapError("Portable MO2 archive must contain exactly one ModOrganizer.exe")
            source = matches[0].parent
            files = [p for p in source.rglob("*") if p.is_file()]
            for path in files:
                if not _regular(path):
                    raise BootstrapError("MO2 archive contains a symlink")
                dest = self.context.mo2 / path.relative_to(source)
                _regular(dest)
                if dest == portable and portable_exists:
                    continue  # Owner marker bytes win, including an archive copy.
                if dest.exists() and (not _regular(dest) or hash_file(dest) != hash_file(path)):
                    raise BootstrapError(f"Existing MO2 file conflicts with portable installation: {dest}")
            self._snapshot()
            for path in files:
                dest = self.context.mo2 / path.relative_to(source)
                if dest == portable and portable_exists:
                    continue
                if not dest.exists():
                    atomic_replace_bytes(dest, path.read_bytes(), make_parents=True)
            if not portable.exists():
                atomic_replace_bytes(portable, b"", make_parents=True)
        finally:
            self._clean_stage(stage)

    def configure_mo2(self):
        ini = self.context.mo2 / "ModOrganizer.ini"
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.optionxform = str
        if ini.exists():
            if not _regular(ini):
                raise BootstrapError("Unsafe ModOrganizer.ini")
            config.read(ini, encoding="utf-8-sig")
        for section in ("General", "Settings", "customExecutables"):
            if not config.has_section(section):
                config.add_section(section)
        general = config["General"]
        def qt_text(value):
            if value.startswith("@ByteArray(") and value.endswith(")"):
                value = value[len("@ByteArray("):-1]
            return value.replace("\\\\", "\\").replace("\\", "/").rstrip("/")

        actual = qt_text(general.get("gamePath", ""))
        if actual:
            actual = Path(actual).resolve().as_posix()
        if actual and actual.casefold() != self.game.as_posix().rstrip("/").casefold():
            raise BootstrapError("Existing MO2 instance is bound to a different game folder")
        if general.get("gameName") not in (None, "", "Skyrim Special Edition"):
            raise BootstrapError("Existing MO2 instance manages a different game")
        # Bootstrap discovers Steam app 489830; configured paths may be isolated
        # copies of that same game. Use MO2's exact persisted variant name.
        edition = general.get("game_edition", "")
        if edition not in ("", "Steam"):
            raise BootstrapError("Existing MO2 instance uses a conflicting game edition; expected Steam")
        setup_changed = False
        # MO2 2.5.2 reads these General keys before starting its UI. Seed the
        # pinned version too, avoiding the old-version category migration dialog
        # when first_start=false on a newly provisioned instance.
        for key, value in (("game_edition", "Steam"), ("first_start", "false"),
                           ("version", self.pins["artifacts"]["mo2"]["version"])):
            if not general.get(key, ""):
                general[key] = value
                setup_changed = True
        already_bound = bool(actual) and general.get("gameName") == "Skyrim Special Edition"
        for key, value in (("gameName", "Skyrim Special Edition"),
                           ("gamePath", self.game.as_posix()), ("selected_profile", self.profile)):
            if not qt_text(general.get(key, "")):
                general[key] = value
        config["Settings"].setdefault("base_directory", self.context.mo2.as_posix())
        executables = config["customExecutables"]
        size = int(executables.get("size", "0"))
        registered = False
        for index in range(1, size + 1):
            if executables.get(f"{index}\\title") == "SKSE":
                expected = (self.game / "skse64_loader.exe").as_posix()
                binary = qt_text(executables.get(f"{index}\\binary", ""))
                if not binary or Path(binary).resolve().as_posix().casefold() != expected.casefold():
                    raise BootstrapError("Existing SKSE executable points to a different loader")
                registered = True
                break
        if not registered:
            index = size + 1
            executables["size"] = str(index)
            executables[f"{index}\\title"] = "SKSE"
            executables[f"{index}\\binary"] = (self.game / "skse64_loader.exe").as_posix()
            executables[f"{index}\\workingDirectory"] = self.game.as_posix()
            executables[f"{index}\\arguments"] = ""
            executables[f"{index}\\hide"] = "false"
            executables[f"{index}\\steamAppID"] = ""
        if registered and already_bound and not setup_changed:
            return  # Preserve the complete owner-managed instance byte-for-byte.
        snapshot = self._snapshot()
        if ini.exists():
            atomic_replace_bytes(snapshot / "bootstrap-ModOrganizer.ini", ini.read_bytes())
        from io import StringIO
        text = StringIO()
        config.write(text, space_around_delimiters=False)
        atomic_replace_bytes(ini, text.getvalue().encode("utf-8"), make_parents=True)

    def install_root_archive(self, name, required):
        if any(not filename or filename in (".", "..") or re.search(r"[/\\:]", filename)
               for filename in required):
            raise BootstrapError("Root archive pin contains an unsafe target name")
        if all(_regular(self.game / filename) for filename in required):
            return
        stage = self._stage(name)
        try:
            files = {}
            for filename in required:
                matches = [p for p in stage.rglob(filename) if _regular(p)]
                if len(matches) != 1:
                    raise BootstrapError(f"{name} archive must contain exactly one {filename}")
                files[filename] = matches[0]
            if name == "skse":
                scripts = files["skse64_loader.exe"].parent / "Data" / "Scripts"
                for path in scripts.rglob("*.pex"):
                    if not _regular(path):
                        raise BootstrapError("Unsafe SKSE script")
                    files[(Path("Data") / "Scripts" / path.relative_to(scripts)).as_posix()] = path
            for filename in files:
                dest = self.game / filename
                if dest.exists() and not _regular(dest):
                    raise BootstrapError(f"Existing root target is not a regular file: {dest}")
                _regular(dest)
            self._snapshot(files)
            for filename, source in files.items():
                dest = self.game / filename
                _regular(dest)  # Refuse symlink ancestors even when the leaf is absent.
                atomic_replace_bytes(dest, source.read_bytes(), make_parents=True)
        finally:
            self._clean_stage(stage)

    def resume_from_state(self):
        """Carry receipts of an interrupted run forward; completed steps re-verify cheaply."""
        state = self.load_state()
        if state.get("status") != "WAITING_OWNER_DOWNLOADS":
            return
        previous = state.get("receipt") if isinstance(state.get("receipt"), dict) else {}
        for key in ("artifacts", "snapshots", "inis"):
            earlier = [item for item in previous.get(key, []) if item not in self.receipt.get(key, [])]
            if earlier:
                self.receipt[key] = earlier + self.receipt.get(key, [])
        done = ", ".join(state.get("completed", [])) or "none"
        print(f"[bootstrap] Resuming the run that stopped while waiting for owner downloads "
              f"({', '.join(state.get('missing', []))}); completed steps: {done}", flush=True)

    def prepare(self):
        self.discover()
        self.refuse_unlaunched_game()
        self.refuse_missing_masters()
        print("[bootstrap] Skyrim 1.7.104 detected; provisioning verified prerequisites")
        if "preflight" not in self.receipt:
            self.preflight()
        needed = []
        if not all(_regular(self.game / name) for name in ("skse64_loader.exe", "skse64_1_7_104.dll")):
            needed.append("skse")
        needed.extend(package["artifact"] for package in self.pins.get("root_packages", [])
                      if not all(_regular(self.game / name) for name in package["files"]))
        missing = [name for name in needed if self.find_archive(name) is None]
        if missing:
            # Root prerequisites always appear on the same owner page. Direct
            # official assets can populate the verified cache automatically;
            # Nexus links require the owner's browser click.
            page = self.owner_page(missing)
            manual = []
            for name in missing:
                pin = self._pin(name)
                host = urllib.parse.urlparse(pin["url"]).hostname or ""
                if pin.get("owner_click") or host.endswith("nexusmods.com"):
                    manual.append(name)
                else:
                    self.acquire(name)
            if manual:
                raise OwnerDownloadsRequired(page, manual)
        self.ensure_runtime()
        self._step_done("runtime")
        self.ensure_inis()
        self._step_done("inis")
        self.ensure_mo2()
        self._step_done("mo2")
        self.install_root_archive("skse", ["skse64_loader.exe", "skse64_1_7_104.dll"])
        self._step_done("skse")
        for package in self.pins.get("root_packages", []):
            self.install_root_archive(package["artifact"], package["files"])
            self._step_done(package["artifact"])
        self.configure_mo2()
        self.receipt["status"] = "PROVISIONED"
        target = self.context.mo2 / "modops" / "bootstrap.json"
        atomic_replace_bytes(target, (json.dumps(self.receipt, indent=2) + "\n").encode(), make_parents=True)
        self.save_state(status="PROVISIONED", missing=[], receipt=self.receipt)
        return self.receipt


def provision(bootstrap, *, clock=time.monotonic, sleep=time.sleep, wait_seconds=OWNER_WAIT_SECONDS):
    """Prepare, waiting up to wait_seconds per run for owner downloads.

    On timeout the state file keeps the pending list and the opened page, so the
    next Start resumes at the owner-download step instead of starting over.
    """
    deadline = clock() + wait_seconds
    state = bootstrap.load_state()
    bootstrap.resume_from_state()
    opened = (state.get("missing") or None, state.get("page")) if state.get("page_opened") else None
    while True:
        try:
            return bootstrap.prepare()
        except OwnerDownloadsRequired as pending:
            print(f"[bootstrap] Owner download required: {pending.page}", flush=True)
            if opened != (pending.missing, str(pending.page)):
                configured = os.environ.get("MODOPS_BROWSER") or (getattr(bootstrap, "settings", None) or {}).get("browser")
                bootstrap.ops.open_page(pending.page, configured if isinstance(configured, str) else None)
                opened = (pending.missing, str(pending.page))
            else:
                print("[bootstrap] The download page was opened by the earlier run; waiting for the files", flush=True)
            previous = bootstrap.load_state()
            since = previous.get("waiting_since") if previous.get("status") == "WAITING_OWNER_DOWNLOADS" else None
            bootstrap.save_state(status="WAITING_OWNER_DOWNLOADS", missing=pending.missing,
                                 page=str(pending.page), page_opened=True,
                                 waiting_since=since or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                 receipt=bootstrap.receipt)
            while clock() < deadline:
                if all(bootstrap.find_archive(name) for name in pending.missing):
                    break
                sleep(1)
            else:
                raise BootstrapError(
                    f"Required owner downloads did not arrive within {wait_seconds // 60} minutes: "
                    f"{', '.join(pending.missing)}. Progress is saved in {bootstrap.state_path}. Download "
                    f"the files from {pending.page}, then press Start again: bootstrap resumes at this "
                    "step and keeps the finished ones.")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "go":
        print("Use modops_bootstrap.py go --profile <profile> [go options]", file=sys.stderr)
        return 2
    profile = "ModOps-Main"
    if "--profile" in args:
        profile = args[args.index("--profile") + 1]
    bootstrap = Bootstrap(Path(__file__).resolve().parents[1], profile=profile)
    try:
        provision(bootstrap)
        import modops
        return modops.main(args)
    except (BootstrapError, OSError, ValueError, KeyError) as exc:
        print(f"[bootstrap] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
