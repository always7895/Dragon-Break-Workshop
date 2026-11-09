"""Provision the qualified Synthesis CLI from pinned source and dependencies.

The upstream release contains the GUI, not the locally qualified CLI bundle.
Nothing is downloaded, built or executed until ensure_synthesis_bundle is called.
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from xml.sax.saxutils import quoteattr

_ROOT = Path(__file__).resolve().parent.parent
_MANIFEST = _ROOT / "config" / "synthesis-cli-lock.json"
_FEED = _ROOT / "config" / "synthesis-feed-lock.json"
_INSTALL_DIR = "synthesis-0.36.6"
_MANIFEST_HASH = "511c4dec40d7df9dde1c9428d970b8485aee8561967d3b3d768152149bb9ca2f"
_FEED_HASH = "a3a391df1f6439043599cf5dcde9719dd63b828f074c3cf4327d70286bfa9e99"
_COMMIT = "d8150fb29d544216081e37e2704e56e3b48460f7"
_SOURCE_URL = "https://codeload.github.com/Mutagen-Modding/Synthesis/zip/" + _COMMIT
_SOURCE_HASH = "1d36df454674af33e86937e87fdbbe6ee372b1411b37c87508eb7c614db94729"
_SDK_URL = "https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.403/dotnet-sdk-10.0.403-win-x64.zip"
_SDK_HASH = "7a114c318fa7f1d9822991b534b2814d0e78386ceda816b371f5141acefe741d87ccb606ede06cadac8f9ac5070e32b708a67bbd1619ff5e5a7858a27874ef48"


def _hash(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _pinned_json(path, digest):
    if _hash(path) != digest:
        raise ValueError(f"Synthesis provisioning lock mismatch: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _download(url, path, digest, algorithm="sha256"):
    if not url.startswith("https://"):
        raise ValueError("Synthesis downloads require HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": "ModOps-Synthesis-Provisioner"})
    with urllib.request.urlopen(request, timeout=120) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Synthesis download redirected to insecure URL")
        with path.open("xb") as output:
            shutil.copyfileobj(response, output)
    if _hash(path, algorithm) != digest:
        raise ValueError(f"Synthesis download hash mismatch: {url}")


def _relative(name):
    if (not isinstance(name, str) or not name or "\\" in name or ":" in name
            or any(p in ("", ".", "..") or p.rstrip(" .") != p for p in name.split("/"))
            or PurePosixPath(name).is_absolute()):
        raise ValueError(f"unsafe Synthesis path: {name!r}")
    return name


def _extract(archive, target):
    # Reuse the installer's Windows collision, device, traversal and link preflight.
    import modops
    try:
        modops.extract(archive, target)
    except modops.ModopsError as exc:
        raise ValueError(f"unsafe Synthesis source archive: {exc}") from exc


def _tree(root):
    if not root.is_dir() or root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError(f"Synthesis bundle is not an ordinary directory: {root}")
    files, seen = {}, set()
    def fail(error):
        raise error
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=fail):
        for name in dirs + names:
            path = Path(folder) / name
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise ValueError(f"linked Synthesis bundle path: {path}")
        for name in names:
            path = Path(folder) / name
            rel = _relative(path.relative_to(root).as_posix())
            if rel.casefold() in seen or not path.is_file():
                raise ValueError(f"unsafe Synthesis bundle file: {rel}")
            seen.add(rel.casefold())
            files[rel] = _hash(path)
    return files


def _verify(root, manifest):
    files = manifest.get("files")
    if (manifest.get("schema") != "modops.synthesis-bundle.v1"
            or manifest.get("repo") != "Mutagen-Modding/Synthesis"
            or manifest.get("commit") != _COMMIT or manifest.get("sdk") != "10.0.403"
            or manifest.get("self_contained") is not True or not isinstance(files, dict)
            or not files or manifest.get("entrypoint") != "Synthesis.Bethesda.CLI.exe"
            or manifest["entrypoint"] not in files):
        raise ValueError("invalid qualified Synthesis bundle lock")
    if _tree(root) != files:
        raise ValueError("Synthesis bundle differs from the complete qualified manifest")


def _build(work, output, manifest):
    sdk_zip, source_zip = work / "sdk.zip", work / "source.zip"
    _download(_SDK_URL, sdk_zip, _SDK_HASH, "sha512")
    _download(_SOURCE_URL, source_zip, _SOURCE_HASH)
    sdk, source_parent = work / "sdk", work / "source"
    _extract(sdk_zip, sdk)
    _extract(source_zip, source_parent)
    source = source_parent / ("Synthesis-" + _COMMIT)
    if not source.is_dir():
        raise ValueError("unexpected Synthesis source archive layout")
    locks = manifest["dependency_locks"]
    for rel, expected in locks.items():
        _relative(rel)
        if not rel.endswith("/packages.lock.json") or rel.count("/") != 1:
            raise ValueError("invalid source dependency lock path")
        pin = _ROOT / "config" / "synthesis-locks" / (rel.split("/")[0] + ".json")
        if _hash(pin) != expected:
            raise ValueError(f"Synthesis dependency lock mismatch: {pin}")
        shutil.copyfile(pin, source / rel)
    # The upstream PreBuild target recursively deletes user NuGet packages.
    (source / "Directory.Build.targets").write_text("<Project />\n", encoding="utf-8")
    (source / "global.json").write_text(json.dumps({"sdk": {"version": "10.0.403", "rollForward": "disable", "allowPrerelease": False}}), encoding="utf-8")
    feed = work / "feed"
    feed.mkdir()
    feed_lock = _pinned_json(_FEED, _FEED_HASH)
    packages = feed_lock.get("packages")
    if feed_lock.get("schema") != 1 or not isinstance(packages, list) or not packages:
        raise ValueError("invalid Synthesis offline feed lock")
    names = set()
    for package in packages:
        ident, version, name, digest = (package[k] for k in ("id", "version", "file", "sha256"))
        if (not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", ident)
                or not re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", version)
                or name != ident + "." + version + ".nupkg"
                or not re.fullmatch(r"[0-9a-f]{64}", digest) or name in names):
            raise ValueError("invalid Synthesis feed package pin")
        names.add(name)
        _download(f"https://api.nuget.org/v3-flatcontainer/{ident}/{version}/{name}", feed / name, digest)
    config = work / "NuGet.Config"
    config.write_text('<?xml version="1.0" encoding="utf-8"?><configuration><packageSources><clear/><add key="offline" value=' + quoteattr(str(feed)) + '/></packageSources><fallbackPackageFolders><clear/></fallbackPackageFolders><config><add key="auditMode" value="direct"/></config></configuration>', encoding="utf-8")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT") if k in os.environ}
    system_root = env.get("SystemRoot", env.get("WINDIR", "C:\\Windows"))
    env["PATH"] = str(Path(system_root) / "System32")
    for key, path in {"DOTNET_CLI_HOME": work / "home", "NUGET_PACKAGES": work / "packages", "NUGET_HTTP_CACHE_PATH": work / "http-cache", "TEMP": work / "temp", "TMP": work / "temp", "USERPROFILE": work / "user", "HOME": work / "user", "APPDATA": work / "user" / "AppData" / "Roaming", "LOCALAPPDATA": work / "user" / "AppData" / "Local"}.items():
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    # NuGet consults these Windows-wide locations even with an explicit config.
    # Point them into the isolated workspace instead of inheriting machine feeds.
    for key, part in (("ProgramData", "programdata"), ("ProgramFiles", "program-files"),
                      ("ProgramFiles(x86)", "program-files-x86"),
                      ("CommonProgramFiles", "common-program-files"),
                      ("CommonProgramFiles(x86)", "common-program-files-x86")):
        folder = work / part
        folder.mkdir()
        env[key] = str(folder)
    env.update({"DOTNET_ROOT": str(sdk), "DOTNET_MULTILEVEL_LOOKUP": "0", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE": "1", "DOTNET_CLI_UI_LANGUAGE": "en-US", "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""})
    env.update(MSBUILDDISABLENODEREUSE="1", DOTNET_CLI_USE_MSBUILD_SERVER="0")
    exe = str(sdk / "dotnet.exe")
    project = str(source / "Synthesis.Bethesda.CLI" / "Synthesis.Bethesda.CLI.csproj")
    props = ["-p:LibraryTargetFrameworks=net10.0", "-p:RestorePackagesWithLockFile=true", "-p:NuGetAudit=false", "-p:GitVersion_AllowShallowEnabled=true", "-p:DisableGitVersionTask=true", "-p:Version=0.36.6", "-p:AssemblyVersion=0.36.6.0", "-p:FileVersion=0.36.6.0", "-p:InformationalVersion=0.36.6+" + _COMMIT, "-p:EnableSourceControlManagerQueries=false", "-p:EnableSourceLink=false", "-p:SelfContained=true", "-p:RuntimeFrameworkVersion=10.0.14"]
    props.extend(["-p:UseSharedCompilation=false", "-p:UseRazorBuildServer=false",
                  "-nodeReuse:false"])
    # Qualified PDBs contain absolute source paths. Map the isolated source
    # root to that recorded virtual path; the old directory is never accessed.
    qualified_source = (r"D:\AI\temp\claude\0b0bf3c45979ac06"
                        r"\6b9cca7f-abc3-4dc7-a836-b295af0bcd0f\scratchpad"
                        r"\synthesis-cli-build-ocmc8bi8\source\Synthesis-" + _COMMIT)
    props.append("-p:PathMap=" + str(source) + "=" + qualified_source)
    commands = [[exe, "restore", project, "--locked-mode", "--force", "--no-http-cache", "--configfile", str(config), "--packages", env["NUGET_PACKAGES"], "-r", "win-x64"], [exe, "build", project, "--no-restore", "--configuration", "Release", "-r", "win-x64"], [exe, "publish", project, "--no-restore", "--no-build", "--configuration", "Release", "-r", "win-x64", "--self-contained", "true", "--output", str(output)]]
    for command in commands:
        subprocess.run(command + ["--disable-build-servers"] + props,
                       cwd=str(source), env=env, check=True, timeout=3600)
    for rel, expected in locks.items():
        if _hash(source / rel) != expected:
            raise ValueError("Synthesis restore modified a dependency lock")
    shutil.copyfile(source / "LICENSE.md", output / "LICENSE.md")


def _publish(source, destination):
    """Atomically publish without replacing a competing destination."""
    if os.name == "nt":
        os.rename(source, destination)
        return
    # POSIX rename may replace an empty directory; require an atomic no-replace
    # primitive rather than relying on a separate existence check.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise OSError(errno.ENOTSUP, "atomic no-replace rename unavailable")
        result = rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    elif sys.platform == "darwin":
        rename = getattr(libc, "renamex_np", None)
        if rename is None:
            raise OSError(errno.ENOTSUP, "atomic no-replace rename unavailable")
        result = rename(os.fsencode(source), os.fsencode(destination), 4)
    else:
        raise OSError(errno.ENOTSUP, "atomic no-replace rename unavailable")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))


def ensure_synthesis_bundle(ctx):
    """Return the locked runner's CLI spec, provisioning only on explicit call.

    Existing invalid destinations are left untouched. A newly built tree is
    published only after exact whole-manifest verification; failures fail closed.
    """
    manifest = _pinned_json(_MANIFEST, _MANIFEST_HASH)
    tools = Path(ctx.tools).resolve()
    root = tools / _INSTALL_DIR
    spec = {"root": str(root), "manifest": str(_MANIFEST), "sha256": _MANIFEST_HASH}
    if root.exists() or root.is_symlink():
        _verify(root, manifest)
        return spec
    tools.mkdir(parents=True, exist_ok=True)
    stage = tempfile.TemporaryDirectory(prefix=".synthesis-stage-", dir=str(tools))
    published = False
    try:
        work = Path(stage.name)
        output = work / "bundle"
        _build(work, output, manifest)
        _verify(output, manifest)
        if root.exists() or root.is_symlink():
            raise FileExistsError(f"Synthesis destination appeared during provisioning: {root}")
        _publish(output, root)
        published = True
    finally:
        failure = sys.exc_info()[1]
        try:
            try:
                stage.cleanup()
            except OSError:
                # A transient file lock can disappear before the second attempt.
                stage.cleanup()
        except OSError as cleanup_error:
            if failure is not None:
                failure.add_note(f"Could not clean Synthesis staging directory {stage.name}: {cleanup_error}")
            else:
                state = "published bundle remains at " + str(root) if published else "bundle was not published"
                print(f"[synthesis] warning: could not clean staging directory {stage.name}; {state}: {cleanup_error}",
                      file=sys.stderr)
    return spec
