"""Provision the qualified Synthesis CLI from pinned source and dependencies."""
from __future__ import annotations
import contextlib, ctypes, errno, json, os, re, shutil, subprocess, sys, urllib.request
from pathlib import Path, PurePosixPath, PureWindowsPath
from xml.sax.saxutils import quoteattr
from modops_shared import hash_file, inherited_temp_dir, read_json
from modops_tool_engine import manifest
_ROOT = Path(__file__).resolve().parent.parent
_MANIFEST, _FEED, _INSTALL_DIR = _ROOT / "config" / "synthesis-cli-lock.json", _ROOT / "config" / "synthesis-feed-lock.json", "synthesis-0.36.6"
_MANIFEST_HASH = "511c4dec40d7df9dde1c9428d970b8485aee8561967d3b3d768152149bb9ca2f"
_FEED_HASH = "a3a391df1f6439043599cf5dcde9719dd63b828f074c3cf4327d70286bfa9e99"
_COMMIT = manifest("synthesis")["source_commit"]
_SOURCE_URL, _SOURCE_HASH = "https://codeload.github.com/Mutagen-Modding/Synthesis/zip/" + _COMMIT, "1d36df454674af33e86937e87fdbbe6ee372b1411b37c87508eb7c614db94729"
_SDK_URL = "https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.403/dotnet-sdk-10.0.403-win-x64.zip"
_SDK_HASH = "7a114c318fa7f1d9822991b534b2814d0e78386ceda816b371f5141acefe741d87ccb606ede06cadac8f9ac5070e32b708a67bbd1619ff5e5a7858a27874ef48"
_hash = hash_file
def _pinned_json(path, digest):
    if _hash(path) != digest: raise ValueError(f"Synthesis provisioning lock mismatch: {path}")
    return read_json(path, encoding="utf-8")
def _download(url, path, digest, algorithm="sha256"):
    if not url.startswith("https://"): raise ValueError("Synthesis downloads require HTTPS")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ModOps-Synthesis-Provisioner"}), timeout=120) as resp:
        if not resp.geturl().startswith("https://"): raise ValueError("Synthesis download redirected to insecure URL")
        with path.open("xb") as out: shutil.copyfileobj(resp, out)
    if _hash(path, algorithm) != digest: raise ValueError(f"Synthesis download hash mismatch: {url}")
def _relative(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name or any(p in ("", ".", "..") or p.rstrip(" .") != p for p in name.split("/")) or PurePosixPath(name).is_absolute(): raise ValueError(f"unsafe Synthesis path: {name!r}")
    return name
def _extract(archive, target):
    import modops
    try: modops.extract(archive, target)
    except modops.ModopsError as exc: raise ValueError(f"unsafe Synthesis source archive: {exc}") from exc
def _tree(root):
    if not root.is_dir() or root.is_symlink() or getattr(root, "is_junction", lambda: False)(): raise ValueError(f"Synthesis bundle is not an ordinary directory: {root}")
    files, seen = {}, set()
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
        for n in dirs + names:
            if (p := Path(folder) / n).is_symlink() or getattr(p, "is_junction", lambda: False)(): raise ValueError(f"linked Synthesis bundle path: {p}")
        for n in names:
            if (rel := _relative((p := Path(folder) / n).relative_to(root).as_posix())).casefold() in seen or not p.is_file(): raise ValueError(f"unsafe Synthesis bundle file: {rel}")
            seen.add(rel.casefold())
            files[rel] = _hash(p)
    return files
def _verify(root, manifest):
    files = manifest.get("files")
    if manifest.get("schema") != "modops.synthesis-bundle.v1" or manifest.get("repo") != "Mutagen-Modding/Synthesis" or manifest.get("commit") != _COMMIT or manifest.get("sdk") != "10.0.403" or manifest.get("self_contained") is not True or not isinstance(files, dict) or not files or manifest.get("entrypoint") != "Synthesis.Bethesda.CLI.exe" or manifest["entrypoint"] not in files: raise ValueError("invalid qualified Synthesis bundle lock")
    if _tree(root) != files: raise ValueError("Synthesis bundle differs from the complete qualified manifest")
def _build(work, output, manifest):
    sdk_zip, source_zip, sdk, source_parent = work / "sdk.zip", work / "source.zip", work / "sdk", work / "source"
    _download(_SDK_URL, sdk_zip, _SDK_HASH, "sha512")
    _download(_SOURCE_URL, source_zip, _SOURCE_HASH)
    _extract(sdk_zip, sdk)
    _extract(source_zip, source_parent)
    if not (source := source_parent / ("Synthesis-" + _COMMIT)).is_dir(): raise ValueError("unexpected Synthesis source archive layout")
    locks = manifest["dependency_locks"]
    for rel, expected in locks.items():
        _relative(rel)
        if not rel.endswith("/packages.lock.json") or rel.count("/") != 1: raise ValueError("invalid source dependency lock path")
        if _hash(pin := _ROOT / "config" / "synthesis-locks" / (rel.split("/")[0] + ".json")) != expected: raise ValueError(f"Synthesis dependency lock mismatch: {pin}")
        shutil.copyfile(pin, source / rel)
    (source / "Directory.Build.targets").write_text("<Project />\n", encoding="utf-8")
    (source / "global.json").write_text(json.dumps({"sdk": {"version": "10.0.403", "rollForward": "disable", "allowPrerelease": False}}), encoding="utf-8")
    (feed := work / "feed").mkdir()
    packages = (feed_lock := _pinned_json(_FEED, _FEED_HASH)).get("packages")
    if feed_lock.get("schema") != 1 or not isinstance(packages, list) or not packages: raise ValueError("invalid Synthesis offline feed lock")
    names = set()
    for pkg in packages:
        ident, version, name, digest = (pkg[k] for k in ("id", "version", "file", "sha256"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", ident) or not re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", version) or name != f"{ident}.{version}.nupkg" or not re.fullmatch(r"[0-9a-f]{64}", digest) or name in names: raise ValueError("invalid Synthesis feed package pin")
        names.add(name)
        _download(f"https://api.nuget.org/v3-flatcontainer/{ident}/{version}/{name}", feed / name, digest)
    (config := work / "NuGet.Config").write_text('<?xml version="1.0" encoding="utf-8"?><configuration><packageSources><clear/><add key="offline" value=' + quoteattr(str(feed)) + '/></packageSources><fallbackPackageFolders><clear/></fallbackPackageFolders><config><add key="auditMode" value="direct"/></config></configuration>', encoding="utf-8")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT") if k in os.environ}
    env["PATH"] = str(Path(env.get("SystemRoot", env.get("WINDIR", "C:\\Windows"))) / "System32")
    for k, p in {"DOTNET_CLI_HOME": work / "home", "NUGET_PACKAGES": work / "packages", "NUGET_HTTP_CACHE_PATH": work / "http-cache", "TEMP": work / "temp", "TMP": work / "temp", "USERPROFILE": work / "user", "HOME": work / "user", "APPDATA": work / "user" / "AppData" / "Roaming", "LOCALAPPDATA": work / "user" / "AppData" / "Local", "ProgramData": work / "programdata", "ProgramFiles": work / "program-files", "ProgramFiles(x86)": work / "program-files-x86", "CommonProgramFiles": work / "common-program-files", "CommonProgramFiles(x86)": work / "common-program-files-x86"}.items():
        p.mkdir(parents=True, exist_ok=True)
        env[k] = str(p)
    env.update(DOTNET_ROOT=str(sdk), DOTNET_MULTILEVEL_LOOKUP="0", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1", DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1", DOTNET_CLI_UI_LANGUAGE="en-US", HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9", ALL_PROXY="http://127.0.0.1:9", NO_PROXY="", MSBUILDDISABLENODEREUSE="1", DOTNET_CLI_USE_MSBUILD_SERVER="0")
    exe, project = str(sdk / "dotnet.exe"), str(source / "Synthesis.Bethesda.CLI" / "Synthesis.Bethesda.CLI.csproj")
    qual = str(PureWindowsPath(manifest["provenance"]["build_evidence"]).parent / "source" / ("Synthesis-" + _COMMIT))
    props = ["--disable-build-servers", "-p:LibraryTargetFrameworks=net10.0", "-p:RestorePackagesWithLockFile=true", "-p:NuGetAudit=false", "-p:GitVersion_AllowShallowEnabled=true", "-p:DisableGitVersionTask=true", "-p:Version=0.36.6", "-p:AssemblyVersion=0.36.6.0", "-p:FileVersion=0.36.6.0", "-p:InformationalVersion=0.36.6+" + _COMMIT, "-p:EnableSourceControlManagerQueries=false", "-p:EnableSourceLink=false", "-p:SelfContained=true", "-p:RuntimeFrameworkVersion=10.0.14", "-p:UseSharedCompilation=false", "-p:UseRazorBuildServer=false", "-nodeReuse:false", f"-p:PathMap={source}={qual}"]
    for cmd in ([exe, "restore", project, "--locked-mode", "--force", "--no-http-cache", "--configfile", str(config), "--packages", env["NUGET_PACKAGES"], "-r", "win-x64"], [exe, "build", project, "--no-restore", "--configuration", "Release", "-r", "win-x64"], [exe, "publish", project, "--no-restore", "--no-build", "--configuration", "Release", "-r", "win-x64", "--self-contained", "true", "--output", str(output)]): subprocess.run(cmd + props, cwd=str(source), env=env, check=True, timeout=3600)
    if any(_hash(source / rel) != expected for rel, expected in locks.items()): raise ValueError("Synthesis restore modified a dependency lock")
    shutil.copyfile(source / "LICENSE.md", output / "LICENSE.md")
def _publish(source, destination):
    if os.name == "nt":
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    fn_name, call = (("renameat2", lambda f: f(-100, os.fsencode(source), -100, os.fsencode(destination), 1)) if sys.platform.startswith("linux") else ("renamex_np", lambda f: f(os.fsencode(source), os.fsencode(destination), 4)) if sys.platform == "darwin" else (None, None))
    if (fn := getattr(libc, fn_name, None) if fn_name else None) is None: raise OSError(errno.ENOTSUP, "atomic no-replace rename unavailable")
    if call(fn): raise OSError(err := ctypes.get_errno(), os.strerror(err), str(destination))
def ensure_synthesis_bundle(ctx):
    manifest, tools = _pinned_json(_MANIFEST, _MANIFEST_HASH), Path(ctx.tools).resolve()
    root, spec = tools / _INSTALL_DIR, {"root": str(tools / _INSTALL_DIR), "manifest": str(_MANIFEST), "sha256": _MANIFEST_HASH}
    if root.exists() or root.is_symlink():
        _verify(root, manifest)
        return spec
    tools.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as stage:
        work = stage.enter_context(inherited_temp_dir(tools, ".synthesis-stage-"))
        output = work / "bundle"
        _build(work, output, manifest)
        _verify(output, manifest)
        if root.exists() or root.is_symlink(): raise FileExistsError(f"Synthesis destination appeared during provisioning: {root}")
        _publish(output, root)
    return spec
