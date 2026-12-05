"""One SHA-256 pin table for every executable tool go runs, plus the .NET each one needs."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from modops_shared import hash_file
from modops_tool_engine import manifest
class ToolPinError(ValueError):
    """A tool executable or its runtime does not match the pin table."""
def _m(name): return manifest(name)["pin"]
TOOL_PINS = {"7zip": {"label": "7-Zip", "version": "26.02 x64 (installer) / 26.06 extra 7za.exe", "source": "https://www.7-zip.org/a/7z2602-x64.exe; https://github.com/ip7z/7zip/releases/download/26.06/7z2606-extra.7z", "env": "MODOPS_7Z", "sha256": {"83967f1b02b43c4efeda302795722c809e0e81b8307de73558d10484d5676a7d": "7z.exe 26.02 x64", "dd3757f31c97e33776f2590317d4fb12f2da075db3dbb1e3f94d0f2a01d84ffa": "x64/7za.exe 26.06", "5f891b035cc23fa7923c135cf22b6d97464c61858a96a374b9ce365ed2ffb566": "7za.exe 26.06 (x86)"}, "dotnet": None}, "pandora": _m("pandora"),
    "loot": {"label": "LOOT", "version": "0.29.2", "source": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z", "env": "MODOPS_LOOT_EXE", "sha256": {"4487f04ab02fc438efadeb3595979b198272356e9d9f064c52d1b39d9bdcec98": "LOOT.exe 0.29.2"}, "dotnet": None}, "xedit": _m("xedit_check"), "xlodgen": _m("xlodgen"), "texgen": _m("texgen"), "dyndolod": _m("dyndolod"),
    "pgpatcher": {"label": "PGPatcher", "version": "2.4.0", "source": "https://github.com/hakasapl/PGPatcher/releases/tag/2.4.0 (PGPatcher-2.4.0.zip, catalogue SHA-256 2c3141961e5c7d28367649185a5f48aa9d253f44caff3f9d769c4cd8a1956a58)", "env": "MODOPS_PGPATCHER_EXE", "sha256": {"d4f48ea66c1b278d152690ff1c2a0ebc22d8f44d686f3dafd686a2d3fead4fdc": "PGPatcher.exe 2.4.0"}, "dotnet": {"kind": "bundled", "runtimeconfig": "dotnetlib/PGMutagen.runtimeconfig.json", "files": ["dotnetlib/hostfxr.dll", "dotnetlib/coreclr.dll"]}}, "easynpc": _m("easynpc"), "bodyslide": _m("bodyslide"), "fasterngio": _m("fasterngio")}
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
