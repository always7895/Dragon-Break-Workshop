"""One SHA-256 pin table for every executable tool go runs, plus the .NET each one needs."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from modops_shared import hash_file
class ToolPinError(ValueError):
    """A tool executable or its runtime does not match the pin table."""
TOOL_PINS = {"7zip": {"label": "7-Zip", "version": "26.02 x64 (installer) / 26.06 extra 7za.exe", "source": "https://www.7-zip.org/a/7z2602-x64.exe; https://github.com/ip7z/7zip/releases/download/26.06/7z2606-extra.7z", "env": "MODOPS_7Z", "sha256": {"83967f1b02b43c4efeda302795722c809e0e81b8307de73558d10484d5676a7d": "7z.exe 26.02 x64", "dd3757f31c97e33776f2590317d4fb12f2da075db3dbb1e3f94d0f2a01d84ffa": "x64/7za.exe 26.06", "5f891b035cc23fa7923c135cf22b6d97464c61858a96a374b9ce365ed2ffb566": "7za.exe 26.06 (x86)"}, "dotnet": None}, "pandora": {"label": "Pandora Behaviour Engine+", "version": "v5.0.0-beta", "source": "https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/tag/v5.0.0-beta (Pandora_Behaviour_Engine_v5.0.0-beta.zip)", "env": "MODOPS_PANDORA_EXE",
                "sha256": {"f086ff045f53a3bdad623dcb4e3a4352adaa9236f78aa66f81ce8aede425f410": "Pandora Behaviour Engine+.exe v5.0.0-beta"}, "dotnet": {"kind": "framework", "runtimeconfig": "Pandora Behaviour Engine+.runtimeconfig.json"}}, "loot": {"label": "LOOT", "version": "0.29.2", "source": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z", "env": "MODOPS_LOOT_EXE", "sha256": {"4487f04ab02fc438efadeb3595979b198272356e9d9f064c52d1b39d9bdcec98": "LOOT.exe 0.29.2"}, "dotnet": None}, "xedit": {"label": "xEdit (SSEEdit64)", "version": "4.1.5f", "source": "https://github.com/TES5Edit/TES5Edit/releases/download/xedit-4.1.5f/xEdit.4.1.5f.7z (xTESEdit64.exe renamed)", "env": "MODOPS_XEDIT_EXE",
              "sha256": {"659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd": "SSEEdit64.exe 4.1.5f"}, "dotnet": None}, "xlodgen": {"label": "xLODGen (renamed xEdit)", "version": "xEdit 4.1.5f", "source": "copy of the pinned xEdit 4.1.5f executable", "sha256": {"659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd": "xLODGen.exe = SSEEdit64.exe 4.1.5f"}, "dotnet": None}, "texgen": {"label": "TexGen", "version": "DynDOLOD 3 Standalone Alpha-221 (3.0.0.221)", "source": "https://www.nexusmods.com/skyrimspecialedition/mods/68518 (DynDOLOD 3 Alpha-221)", "sha256": {"072c9d349e4d5517ad0e3c4edae58abed079f3a01ed7e8906576a77d9e726a67": "TexGenx64.exe 3.0.0.221"}, "dotnet": None},
    "dyndolod": {"label": "DynDOLOD", "version": "DynDOLOD 3 Standalone Alpha-221 (3.0.0.221)", "source": "https://www.nexusmods.com/skyrimspecialedition/mods/68518 (DynDOLOD 3 Alpha-221)", "sha256": {"9f782200dd22ef5a4ebe329fb7d95c7ce97a04125078bdd6fd5c5ef8e40b4dc6": "DynDOLODx64.exe 3.0.0.221"}, "dotnet": None}, "pgpatcher": {"label": "PGPatcher", "version": "2.4.0", "source": "https://github.com/hakasapl/PGPatcher/releases/tag/2.4.0 (PGPatcher-2.4.0.zip, catalogue SHA-256 2c3141961e5c7d28367649185a5f48aa9d253f44caff3f9d769c4cd8a1956a58)", "env": "MODOPS_PGPATCHER_EXE", "sha256": {"d4f48ea66c1b278d152690ff1c2a0ebc22d8f44d686f3dafd686a2d3fead4fdc": "PGPatcher.exe 2.4.0"}, "dotnet": {"kind": "bundled", "runtimeconfig": "dotnetlib/PGMutagen.runtimeconfig.json", "files": ["dotnetlib/hostfxr.dll", "dotnetlib/coreclr.dll"]}},
    "easynpc": {"label": "EasyNPC", "version": "0.9.6", "source": "EasyNPC 0.9.6 release (Nexus SSE mod 52313), installed as MO2/tools/EasyNPC-0.9.6", "sha256": {"561b10004c5d8b04350ab4e805acce490442a9eb0fb7b68aac960452aee112ae": "EasyNPC.exe 0.9.6"}, "dotnet": {"kind": "bundled", "files": ["coreclr.dll", "wpfgfx_cor3.dll"]}}, "bodyslide": {"label": "BodySlide", "version": "6.1.0", "source": "BodySlide and Outfit Studio 6.1.0 (Nexus SSE mod 201)", "sha256": {"5c19458f3e0f1a9370255178f18b1de563d8a1891c7a375066ca490d5659c4d9": "BodySlide.exe 6.1.0"}, "dotnet": None}, "fasterngio": {"label": "FasterNGIO", "version": "1.6", "source": "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip", "sha256": {"e955a84cc48b1d1448adf92c796da896190e40c6ea1ac46d1b83282d3970331c": "FasterNGIO.exe 1.6"}, "dotnet": None},}
_DOTNET_WINGET = {"Microsoft.NETCore.App": "Microsoft.DotNet.Runtime", "Microsoft.WindowsDesktop.App": "Microsoft.DotNet.DesktopRuntime", "Microsoft.AspNetCore.App": "Microsoft.DotNet.AspNetCore"}
_DOTNET_PRODUCT = {"Microsoft.NETCore.App": ".NET Runtime", "Microsoft.WindowsDesktop.App": ".NET Desktop Runtime", "Microsoft.AspNetCore.App": "ASP.NET Core Runtime"}
ROLL_FORWARD = ("Disable", "LatestPatch", "Minor", "LatestMinor", "Major", "LatestMajor")
def file_sha256(path): return hash_file(path)
def _pin(name):
    try: return TOOL_PINS[name]
    except KeyError: raise ToolPinError(f"no tool pin named {name!r}") from None
def is_pinned(name, sha256): return sha256 in _pin(name)["sha256"]
def matches(name, path):
    p = Path(path)
    return p.is_file() and is_pinned(name, file_sha256(p))
def require(name, path, *, origin=None):
    pin, path, where = _pin(name), Path(path), f" ({origin})" if origin else ""
    if not path.is_file(): raise ToolPinError(f"{pin['label']}{where}: {path} is not a file; install {pin['label']} {pin['version']} from {pin['source']}")
    actual = file_sha256(path)
    if not is_pinned(name, actual):
        raise ToolPinError(f"{pin['label']}{where}: {path} has SHA-256 {actual}, which is not a pinned build; expected {pin['label']} {pin['version']} from {pin['source']} (SHA-256 {' or '.join(pin['sha256'])})")
    return path
def env_override(name, environ=None):
    var = _pin(name).get("env")
    val = (environ if environ is not None else os.environ).get(var or "", "") if var else ""
    return require(name, Path(val), origin=f"{var} override") if val else None
def _version_key(text):
    core, _, pre = str(text).partition("-")
    parts = ([int(p) for p in re.findall(r"\d+", core)[:3]] + [0, 0, 0])[:3]
    labels = tuple((0, int(i), "") if i.isdigit() else (1, 0, i) for i in pre.split(".")) if pre else ()
    return (*parts, 0 if pre else 1, labels)
def _prerelease(text): return "-" in str(text)
def roll_forward_accepts(policy, requested, candidate):
    want, have = _version_key(requested), _version_key(candidate)
    if (_prerelease(candidate) and not _prerelease(requested)) or have < want: return False
    key = policy.casefold()
    if key == "disable": return have == want
    if key == "latestpatch": return have[:2] == want[:2]
    if key in ("minor", "latestminor"): return have[0] == want[0]
    if key in ("major", "latestmajor"): return True
    raise ToolPinError(f"unknown rollForward {policy!r}; expected one of {', '.join(ROLL_FORWARD)}")
def registered_install_location():
    try: import winreg
    except ImportError: return None
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\dotnet\Setup\InstalledVersions\x64", 0, winreg.KEY_READ | view) as key:
                val, kind = winreg.QueryValueEx(key, "InstallLocation")
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(val, str) and val.strip(): return os.path.expandvars(val.strip())
        except OSError: continue
    return None
def dotnet_roots(environ=None):
    environ = environ if environ is not None else os.environ
    roots, seen = [], set()
    for val in (environ.get("DOTNET_ROOT"), registered_install_location(), str(Path(environ.get("ProgramFiles", r"C:\Program Files")) / "dotnet")):
        if val and (k := os.path.normcase(os.path.realpath(val))) not in seen:
            seen.add(k)
            roots.append(Path(val))
    return roots
def installed_frameworks(roots):
    found = {}
    for root in roots:
        try: names = [p for p in (Path(root) / "shared").iterdir() if p.is_dir()]
        except OSError: continue
        for folder in names:
            try: found.setdefault(folder.name, []).extend(p.name for p in folder.iterdir() if p.is_dir())
            except OSError: continue
    return found
def _download_step(framework, version):
    major = _version_key(version)[0]
    step = f"download the {_DOTNET_PRODUCT.get(framework, framework)} {major}.0 Windows x64 installer from https://dotnet.microsoft.com/download/dotnet/{major}.0 and run it"
    return f"{step} (or: winget install {w}.{major})" if (w := _DOTNET_WINGET.get(framework)) else step
def required_frameworks(runtimeconfig):
    try: opts = json.loads(Path(runtimeconfig).read_text(encoding="utf-8-sig"))["runtimeOptions"]
    except (OSError, ValueError, KeyError, TypeError) as exc: raise ToolPinError(f"{runtimeconfig}: unreadable runtimeconfig.json ({type(exc).__name__})") from None
    rows = list(opts.get("frameworks") or []) + ([opts["framework"]] if isinstance(opts.get("framework"), dict) else [])
    default, valid_rf, out = opts.get("rollForward", "Minor"), {p.casefold() for p in ROLL_FORWARD}, []
    for row in rows:
        if not (isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("version"), str)):
            raise ToolPinError(f"{runtimeconfig}: malformed framework entry")
        policy = row.get("rollForward", default)
        if not isinstance(policy, str) or policy.casefold() not in valid_rf: raise ToolPinError(f"{runtimeconfig}: unknown rollForward {policy!r}")
        out.append((row["name"], row["version"], policy))
    return out
def _later(policy, version):
    major, minor = _version_key(version)[:2]
    return {"disable": "exactly this version", "latestpatch": f"or a later {major}.{minor}.x", "minor": f"or a later {major}.x", "latestminor": f"or a later {major}.x"}.get(policy.casefold(), "or any later version")
def check_dotnet(name, exe, *, environ=None):
    pin, exe = _pin(name), Path(exe)
    need = pin.get("dotnet")
    if not need: return {"tool": name, "dotnet": "NOT_REQUIRED"}
    base = exe.parent
    if need["kind"] == "bundled":
        missing = [rel for rel in need.get("files", []) if not (base / rel).is_file()]
        if (cfg := need.get("runtimeconfig")):
            try:
                if not json.loads((base / cfg).read_text(encoding="utf-8-sig"))["runtimeOptions"].get("includedFrameworks"): missing.append(cfg + " (not self-contained)")
            except (OSError, ValueError, KeyError, TypeError): missing.append(cfg)
        if missing:
            raise ToolPinError(f"{pin['label']} {pin['version']} ships its own .NET runtime, but {', '.join(missing)} is missing beside {exe}; reinstall {pin['label']} {pin['version']} from {pin['source']}")
        return {"tool": name, "dotnet": "BUNDLED"}
    if need["kind"] != "framework": raise ToolPinError(f"{name}: unknown dotnet kind {need['kind']!r}")
    installed, rows = installed_frameworks(dotnet_roots(environ)), []
    for fw, ver, policy in required_frameworks(base / need["runtimeconfig"]):
        fits = sorted((v for v in installed.get(fw, []) if roll_forward_accepts(policy, ver, v)), key=_version_key)
        if not fits: raise ToolPinError(f"{pin['label']} {pin['version']} needs {fw} {ver} ({_later(policy, ver)}, rollForward {policy}), which is not installed; {_download_step(fw, ver)}, then run go again")
        rows.append({"framework": fw, "requested": ver, "roll_forward": policy, "found": fits[-1]})
    return {"tool": name, "dotnet": "FRAMEWORK", "frameworks": rows}
