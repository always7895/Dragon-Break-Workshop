"""One SHA-256 pin table for every executable tool go runs, plus the .NET each one needs.

A tool executable is accepted only when its SHA-256 is pinned below; an environment override
(MODOPS_7Z, MODOPS_PANDORA_EXE, MODOPS_PGPATCHER_EXE, MODOPS_LOOT_EXE, MODOPS_XEDIT_EXE) is
accepted only when the file it names matches a pin of that tool. A newer tool release therefore
needs a new pin here (version, source and hash), never a silent swap.

The pins are the binaries installed on the reference machine on 2026-11-27, read only:
  7-Zip       C:/Program Files/7-Zip/7z.exe (26.02) and 7za.exe from the pinned 26.06 extra archive
  Pandora     ModOps-Tools/pandora/v5.0.0-beta (from the pinned release asset, modops.PANDORA_SHA256)
  LOOT        ModOps-Tools/loot/loot_0.29.2-0-g0402143_0.29.2 (pinned archive, LOOT_PIN)
  xEdit       ModOps-Tools/xEdit-4.1.5f/SSEEdit64.exe (pinned archive, modops_xedit.PIN); xLODGen is a copy
  TexGen      MO2 mods/DynDOLOD 3 Standalone Alpha-221.1/DynDOLOD/TexGenx64.exe (3.0.0.221)
  DynDOLOD    same folder, DynDOLODx64.exe (3.0.0.221)
  PGPatcher   MO2 mods/PGPatcher 2.4.0/PGPatcher/PGPatcher.exe (2.4.0)
  EasyNPC     MO2 tools/EasyNPC-0.9.6/EasyNPC.exe (0.9.6)
  BodySlide   MO2 mods/BodySlide and Outfit Studio 6.1.0 (also catalogue build_pipeline.bodyslide.tool_sha256)
  FasterNGIO  catalogue grass pin exe_sha256 (1.6, verified after extraction by modops_stability)

.NET (read from each tool's runtimeconfig.json / bundled files):
  Pandora v5.0.0-beta  framework-dependent: Microsoft.NETCore.App 10.0.0 (runtimeconfig "framework")
  PGPatcher 2.4.0      self-contained: dotnetlib/PGMutagen.runtimeconfig.json "includedFrameworks"
                       Microsoft.NETCore.App 8.0.33 with hostfxr.dll/coreclr.dll in dotnetlib
  EasyNPC 0.9.6        self-contained WPF build (coreclr.dll, wpfgfx_cor3.dll beside the exe)
  7-Zip, LOOT, xEdit/xLODGen, TexGen, DynDOLOD, BodySlide, FasterNGIO: native, no .NET.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path


class ToolPinError(ValueError):
    """A tool executable or its runtime does not match the pin table."""


TOOL_PINS = {
    "7zip": {
        "label": "7-Zip", "version": "26.02 x64 (installer) / 26.06 extra 7za.exe",
        "source": "https://www.7-zip.org/a/7z2602-x64.exe; "
                  "https://github.com/ip7z/7zip/releases/download/26.06/7z2606-extra.7z",
        "env": "MODOPS_7Z",
        "sha256": {
            "83967f1b02b43c4efeda302795722c809e0e81b8307de73558d10484d5676a7d": "7z.exe 26.02 x64",
            "dd3757f31c97e33776f2590317d4fb12f2da075db3dbb1e3f94d0f2a01d84ffa": "x64/7za.exe 26.06",
            "5f891b035cc23fa7923c135cf22b6d97464c61858a96a374b9ce365ed2ffb566": "7za.exe 26.06 (x86)",
        },
        "dotnet": None,
    },
    "pandora": {
        "label": "Pandora Behaviour Engine+", "version": "v5.0.0-beta",
        "source": "https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/tag/v5.0.0-beta "
                  "(Pandora_Behaviour_Engine_v5.0.0-beta.zip)",
        "env": "MODOPS_PANDORA_EXE",
        "sha256": {"f086ff045f53a3bdad623dcb4e3a4352adaa9236f78aa66f81ce8aede425f410":
                   "Pandora Behaviour Engine+.exe v5.0.0-beta"},
        "dotnet": {"kind": "framework", "runtimeconfig": "Pandora Behaviour Engine+.runtimeconfig.json"},
    },
    "loot": {
        "label": "LOOT", "version": "0.29.2",
        "source": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z",
        "env": "MODOPS_LOOT_EXE",
        "sha256": {"4487f04ab02fc438efadeb3595979b198272356e9d9f064c52d1b39d9bdcec98": "LOOT.exe 0.29.2"},
        "dotnet": None,
    },
    "xedit": {
        "label": "xEdit (SSEEdit64)", "version": "4.1.5f",
        "source": "https://github.com/TES5Edit/TES5Edit/releases/download/xedit-4.1.5f/xEdit.4.1.5f.7z "
                  "(xTESEdit64.exe renamed)",
        "env": "MODOPS_XEDIT_EXE",
        "sha256": {"659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd":
                   "SSEEdit64.exe 4.1.5f"},
        "dotnet": None,
    },
    "xlodgen": {
        "label": "xLODGen (renamed xEdit)", "version": "xEdit 4.1.5f",
        "source": "copy of the pinned xEdit 4.1.5f executable",
        "sha256": {"659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd":
                   "xLODGen.exe = SSEEdit64.exe 4.1.5f"},
        "dotnet": None,
    },
    "texgen": {
        "label": "TexGen", "version": "DynDOLOD 3 Standalone Alpha-221 (3.0.0.221)",
        "source": "https://www.nexusmods.com/skyrimspecialedition/mods/68518 (DynDOLOD 3 Alpha-221)",
        "sha256": {"072c9d349e4d5517ad0e3c4edae58abed079f3a01ed7e8906576a77d9e726a67":
                   "TexGenx64.exe 3.0.0.221"},
        "dotnet": None,
    },
    "dyndolod": {
        "label": "DynDOLOD", "version": "DynDOLOD 3 Standalone Alpha-221 (3.0.0.221)",
        "source": "https://www.nexusmods.com/skyrimspecialedition/mods/68518 (DynDOLOD 3 Alpha-221)",
        "sha256": {"9f782200dd22ef5a4ebe329fb7d95c7ce97a04125078bdd6fd5c5ef8e40b4dc6":
                   "DynDOLODx64.exe 3.0.0.221"},
        "dotnet": None,
    },
    "pgpatcher": {
        "label": "PGPatcher", "version": "2.4.0",
        "source": "https://github.com/hakasapl/PGPatcher/releases/tag/2.4.0 (PGPatcher-2.4.0.zip, "
                  "catalogue SHA-256 2c3141961e5c7d28367649185a5f48aa9d253f44caff3f9d769c4cd8a1956a58)",
        "env": "MODOPS_PGPATCHER_EXE",
        "sha256": {"d4f48ea66c1b278d152690ff1c2a0ebc22d8f44d686f3dafd686a2d3fead4fdc": "PGPatcher.exe 2.4.0"},
        "dotnet": {"kind": "bundled", "runtimeconfig": "dotnetlib/PGMutagen.runtimeconfig.json",
                   "files": ["dotnetlib/hostfxr.dll", "dotnetlib/coreclr.dll"]},
    },
    "easynpc": {
        "label": "EasyNPC", "version": "0.9.6",
        "source": "EasyNPC 0.9.6 release (Nexus SSE mod 52313), installed as MO2/tools/EasyNPC-0.9.6",
        "sha256": {"561b10004c5d8b04350ab4e805acce490442a9eb0fb7b68aac960452aee112ae": "EasyNPC.exe 0.9.6"},
        "dotnet": {"kind": "bundled", "files": ["coreclr.dll", "wpfgfx_cor3.dll"]},
    },
    "bodyslide": {
        "label": "BodySlide", "version": "6.1.0",
        "source": "BodySlide and Outfit Studio 6.1.0 (Nexus SSE mod 201)",
        "sha256": {"5c19458f3e0f1a9370255178f18b1de563d8a1891c7a375066ca490d5659c4d9": "BodySlide.exe 6.1.0"},
        "dotnet": None,
    },
    "fasterngio": {
        "label": "FasterNGIO", "version": "1.6",
        "source": "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip",
        "sha256": {"e955a84cc48b1d1448adf92c796da896190e40c6ea1ac46d1b83282d3970331c": "FasterNGIO.exe 1.6"},
        "dotnet": None,
    },
}

_DOTNET_WINGET = {"Microsoft.NETCore.App": "Microsoft.DotNet.Runtime",
                  "Microsoft.WindowsDesktop.App": "Microsoft.DotNet.DesktopRuntime",
                  "Microsoft.AspNetCore.App": "Microsoft.DotNet.AspNetCore"}
_DOTNET_PRODUCT = {"Microsoft.NETCore.App": ".NET Runtime",
                   "Microsoft.WindowsDesktop.App": ".NET Desktop Runtime",
                   "Microsoft.AspNetCore.App": "ASP.NET Core Runtime"}


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _pin(name):
    try:
        return TOOL_PINS[name]
    except KeyError:
        raise ToolPinError(f"no tool pin named {name!r}") from None


def is_pinned(name, sha256):
    """The one acceptance rule: this SHA-256 is a pinned build of this tool."""
    return sha256 in _pin(name)["sha256"]


def matches(name, path):
    """True when path is a file whose SHA-256 is pinned for this tool."""
    path = Path(path)
    return path.is_file() and is_pinned(name, file_sha256(path))


def require(name, path, *, origin=None):
    """Return path when its SHA-256 is pinned for this tool; refuse otherwise."""
    pin, path = _pin(name), Path(path)
    where = f" ({origin})" if origin else ""
    if not path.is_file():
        raise ToolPinError(f"{pin['label']}{where}: {path} is not a file; install {pin['label']} "
                           f"{pin['version']} from {pin['source']}")
    actual = file_sha256(path)
    if not is_pinned(name, actual):
        raise ToolPinError(
            f"{pin['label']}{where}: {path} has SHA-256 {actual}, which is not a pinned build; "
            f"expected {pin['label']} {pin['version']} from {pin['source']} "
            f"(SHA-256 {' or '.join(pin['sha256'])})")
    return path


def env_override(name, environ=None):
    """The tool path named by its MODOPS_* variable, accepted only when it matches a pin.

    Returns None when the variable is unset or empty; a set variable never falls back silently."""
    pin = _pin(name)
    variable = pin.get("env")
    value = (environ if environ is not None else os.environ).get(variable or "", "") if variable else ""
    if not value:
        return None
    return require(name, Path(value), origin=f"{variable} override")


def _version_key(text):
    """Sortable .NET version: (major, minor, patch, release flag, prerelease identifiers).

    A release sorts after its prereleases (10.0.0-rc.2 < 10.0.0); prerelease identifiers
    compare numerically when numeric, as SemVer does (rc.2 < rc.10)."""
    core, _, pre = str(text).partition("-")
    parts = [int(p) for p in re.findall(r"\d+", core)[:3]]
    parts += [0] * (3 - len(parts))
    labels = tuple((0, int(i), "") if i.isdigit() else (1, 0, i) for i in pre.split(".")) if pre else ()
    return (*parts, 0 if pre else 1, labels)


def _prerelease(text):
    return "-" in str(text)


ROLL_FORWARD = ("Disable", "LatestPatch", "Minor", "LatestMinor", "Major", "LatestMajor")


def roll_forward_accepts(policy, requested, candidate):
    """True when the .NET host would bind `candidate` for `requested` under `policy`.

    A prerelease runtime is never chosen for a release request (the host's default, without
    DOTNET_ROLL_FORWARD_TO_PRERELEASE); a prerelease request may use either."""
    want, have = _version_key(requested), _version_key(candidate)
    if _prerelease(candidate) and not _prerelease(requested):
        return False
    if have < want:
        return False
    key = policy.casefold()
    if key == "disable":
        return have == want
    if key == "latestpatch":
        return have[:2] == want[:2]
    if key in ("minor", "latestminor"):
        return have[0] == want[0]
    if key in ("major", "latestmajor"):
        return True
    raise ToolPinError(f"unknown rollForward {policy!r}; expected one of {', '.join(ROLL_FORWARD)}")


def registered_install_location():
    """The x64 .NET install folder the installer registers (read only), or None.

    The .NET host reads HKLM\\SOFTWARE\\dotnet\\Setup\\InstalledVersions\\x64\\InstallLocation
    from the 32-bit registry view (WOW6432Node); the 64-bit view is read as a fallback."""
    try:
        import winreg
    except ImportError:
        return None
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\dotnet\Setup\InstalledVersions\x64",
                                0, winreg.KEY_READ | view) as key:
                value, kind = winreg.QueryValueEx(key, "InstallLocation")
        except OSError:
            continue
        if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(value, str) and value.strip():
            return os.path.expandvars(value.strip())
    return None


def dotnet_roots(environ=None):
    """DOTNET_ROOT, then the registered install location, then %ProgramFiles%\\dotnet."""
    environ = environ if environ is not None else os.environ
    roots, seen = [], set()
    for value in (environ.get("DOTNET_ROOT"), registered_install_location(),
                  str(Path(environ.get("ProgramFiles", r"C:\Program Files")) / "dotnet")):
        if not value:
            continue
        key = os.path.normcase(os.path.realpath(value))
        if key not in seen:
            seen.add(key)
            roots.append(Path(value))
    return roots


def installed_frameworks(roots):
    """{framework name: [version strings]} from <root>/shared/<name>/<version>/ folders."""
    found = {}
    for root in roots:
        shared = Path(root) / "shared"
        try:
            names = [p for p in shared.iterdir() if p.is_dir()]
        except OSError:
            continue
        for folder in names:
            try:
                versions = [p.name for p in folder.iterdir() if p.is_dir()]
            except OSError:
                continue
            found.setdefault(folder.name, []).extend(versions)
    return found


def _download_step(framework, version):
    major = _version_key(version)[0]
    product = _DOTNET_PRODUCT.get(framework, framework)
    winget = _DOTNET_WINGET.get(framework)
    step = (f"download the {product} {major}.0 Windows x64 installer from "
            f"https://dotnet.microsoft.com/download/dotnet/{major}.0 and run it")
    if winget:
        step += f" (or: winget install {winget}.{major})"
    return step


def required_frameworks(runtimeconfig):
    """[(name, version, rollForward)] a framework-dependent runtimeconfig.json asks for.

    A framework's own rollForward overrides the runtimeOptions one; the host default is Minor."""
    try:
        options = json.loads(Path(runtimeconfig).read_text(encoding="utf-8-sig"))["runtimeOptions"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ToolPinError(f"{runtimeconfig}: unreadable runtimeconfig.json ({type(exc).__name__})") from None
    rows = list(options.get("frameworks") or [])
    if isinstance(options.get("framework"), dict):
        rows.append(options["framework"])
    default = options.get("rollForward", "Minor")
    out = []
    for row in rows:
        if not (isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("version"), str)):
            raise ToolPinError(f"{runtimeconfig}: malformed framework entry")
        policy = row.get("rollForward", default)
        if not isinstance(policy, str) or policy.casefold() not in {p.casefold() for p in ROLL_FORWARD}:
            raise ToolPinError(f"{runtimeconfig}: unknown rollForward {policy!r}")
        out.append((row["name"], row["version"], policy))
    return out


def _later(policy, version):
    """Human wording of what the policy also accepts."""
    major, minor = _version_key(version)[:2]
    return {"disable": "exactly this version", "latestpatch": f"or a later {major}.{minor}.x",
            "minor": f"or a later {major}.x", "latestminor": f"or a later {major}.x"}.get(
        policy.casefold(), "or any later version")


def check_dotnet(name, exe, *, environ=None):
    """Refuse when the .NET a pinned tool needs is not present; returns the evidence row.

    framework: every framework in the tool's runtimeconfig.json needs an installed version the
    .NET host would bind under its rollForward policy (default Minor; prereleases only for a
    prerelease request), found under DOTNET_ROOT, the registered install location or Program Files.
    bundled: the self-contained runtime files must sit beside the executable."""
    pin, exe = _pin(name), Path(exe)
    need = pin.get("dotnet")
    if not need:
        return {"tool": name, "dotnet": "NOT_REQUIRED"}
    base = exe.parent
    if need["kind"] == "bundled":
        missing = [rel for rel in need.get("files", []) if not (base / rel).is_file()]
        config = need.get("runtimeconfig")
        if config:
            try:
                options = json.loads((base / config).read_text(encoding="utf-8-sig"))["runtimeOptions"]
                if not options.get("includedFrameworks"):
                    missing.append(config + " (not self-contained)")
            except (OSError, ValueError, KeyError, TypeError):
                missing.append(config)
        if missing:
            raise ToolPinError(
                f"{pin['label']} {pin['version']} ships its own .NET runtime, but {', '.join(missing)} "
                f"is missing beside {exe}; reinstall {pin['label']} {pin['version']} from {pin['source']}")
        return {"tool": name, "dotnet": "BUNDLED"}
    if need["kind"] != "framework":
        raise ToolPinError(f"{name}: unknown dotnet kind {need['kind']!r}")
    required = required_frameworks(base / need["runtimeconfig"])
    installed = installed_frameworks(dotnet_roots(environ))
    rows = []
    for framework, version, policy in required:
        fits = sorted((v for v in installed.get(framework, [])
                       if roll_forward_accepts(policy, version, v)), key=_version_key)
        if not fits:
            raise ToolPinError(
                f"{pin['label']} {pin['version']} needs {framework} {version} ({_later(policy, version)}, "
                f"rollForward {policy}), which is not installed; {_download_step(framework, version)}, "
                "then run go again")
        rows.append({"framework": framework, "requested": version, "roll_forward": policy,
                     "found": fits[-1]})
    return {"tool": name, "dotnet": "FRAMEWORK", "frameworks": rows}
