#!/usr/bin/env python3
"""Small Skyrim SE 1.7.104 / MO2 command-line installer.

go = tools -> plan -> acquire -> install -> sort -> generate -> localize -> launch.
update = report versions, optionally apply with rollback. restore = undo a snapshot.
Python standard library; Nexus website downloads are ALWAYS manual.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import datetime as dt
import fnmatch
import hashlib
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "1.7.104"
NEXUS_GAME = 1704
NEXUS_API = "https://api.nexusmods.com/v2/graphql"
GITHUB_API = "https://api.github.com"
SEVEN_ZIP = {
    "version": "26.06",
    "url": "https://github.com/ip7z/7zip/releases/download/26.06/7z2606-extra.7z",
    "sha256": "396c180f12d2247c24b0b1fcd482c6fc2a2700f61211ffede1061dd971f5e104",
}
PANDORA_REPO = "Monitor221hz/Pandora-Behaviour-Engine-Plus"
PANDORA_TAG = "v5.0.0-beta"
PANDORA_ASSET = "Pandora_Behaviour_Engine_v5.0.0-beta.zip"
PANDORA_EXES = ("Pandora Behaviour Engine+.exe", "Pandora Behaviour Engine.exe", "Pandora.exe")
PANDORA_SHA256 = "44e295ff246ae1f8f61918828a1114c0a477ccd926cfdd0d5ca10c1ab15b91e3"
STEPS = ("tools", "plan", "disk-preflight", "acquire", "install", "sort",
         "capacity", "tune", "skse-scan", "loot", "conflicts",
         "generate", "grass", "localize", "baseline", "soak", "launch")
DOWNLOAD_SUFFIXES = {".zip", ".7z", ".rar"}
BASE_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
MAX_JSON = 8 * 1024 * 1024


class ModopsError(Exception):
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md5(path: Path):
    h = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_hash(path: Path, expected: str, algorithm="sha256"):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}" if algorithm == "sha256" else r"[0-9a-f]{32}", expected.lower()):
        raise ModopsError(f"missing/invalid expected {algorithm.upper()} for {path.name}")
    actual = sha256(path) if algorithm == "sha256" else md5(path)
    if actual.lower() != expected.lower():
        raise ModopsError(f"{path.name}: {algorithm.upper()} mismatch")
    return actual


def write_text(path: Path, contents: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".modops-tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as f:
            f.write(contents)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def load_json(path: Path):
    with path.open(encoding="utf-8-sig") as f:
        return json.load(f)


def simple_name(value: str):
    if not isinstance(value, str) or not value or len(value) > 180 or value.strip(" .") != value:
        raise ModopsError("invalid mod/profile name")
    if value in {".", ".."} or re.search(r'[\\/:*?"<>|\x00-\x1f]', value):
        raise ModopsError(f"invalid name: {value!r}")
    if re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I):
        raise ModopsError(f"reserved name: {value!r}")
    return value


def archive_name(value: str):
    if not isinstance(value, str) or Path(value).name != value or "\\" in value:
        raise ModopsError("unsafe archive name")
    if Path(value).suffix.lower() not in DOWNLOAD_SUFFIXES:
        raise ModopsError("archive must be .zip, .7z or .rar")
    return simple_name(value)


def safe_target(base: Path, relative: str):
    rel = relative.replace("\\", "/")
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        raise ModopsError("unsafe archive entry")
    parts = rel.split("/")
    if any(p in ("", ".", "..") or ":" in p for p in parts):
        raise ModopsError("unsafe archive entry")
    return base.joinpath(*parts)


def runtime_tuple(s: str):
    return tuple(int(x) for x in re.findall(r"\d+", str(s))[:4])


def version_newer(candidate, previous):
    # Compare numeric versions without permitting a lexical 9>10 mistake.
    a, b = runtime_tuple(candidate), runtime_tuple(previous)
    return bool(a) and bool(b) and a > b


def config_value(key, envname, settings, default=None):
    return os.environ.get(envname) or settings.get(key) or default


class Context:
    def __init__(self, args):
        settings_path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS", ROOT / "config" / "local-settings.json"))
        settings = load_json(settings_path) if settings_path.is_file() else {}
        self.mo2 = Path(args.mo2 or config_value("mo2_root", "MODOPS_MO2_ROOT", settings, r"E:\Modding\Skyrim\MO2"))
        game_data = config_value("game_data", "MODOPS_GAME_DATA", settings)
        game_root = args.game_root or config_value("game_root", "MODOPS_GAME_ROOT", settings)
        self.game = Path(game_root) if game_root else (Path(game_data).parent if game_data else None)
        self.ini = Path(args.ini_dir or config_value("ini_dir", "MODOPS_INI_DIR", settings,
            str(Path.home() / "Documents" / "My Games" / "Skyrim Special Edition")))
        self.backup = Path(args.backup_dir or config_value("backup_dir", "MODOPS_BACKUP_DIR", settings,
            str(self.mo2.parent / "ModOps-Backups")))
        self.tools = Path(args.tools_dir or config_value("tools_dir", "MODOPS_TOOLS_DIR", settings,
            str(self.mo2.parent / "ModOps-Tools")))
        self.downloads = Path(args.downloads or config_value("downloads_dir", "MODOPS_DOWNLOADS", settings,
            str(self.mo2 / "downloads")))
        self.profile = simple_name(getattr(args, "profile", "") or "")
        self.profile_dir = self.mo2 / "profiles" / self.profile
        self.catalogue = Path(getattr(args, "catalog", "") or ROOT / "config" / "modlist-catalog.json")
        self.rules_file = Path(os.environ.get("MODOPS_RULES", ROOT / "config" / "modops-rules.json"))
        self.rules = load_json(self.rules_file) if self.rules_file.is_file() else {}
        self.dry = bool(getattr(args, "dry_run", False))
        self.seven_zip = None
        self.pandora = None

    def validate_live(self):
        if not (self.mo2 / "ModOrganizer.exe").is_file():
            raise ModopsError(f"MO2 not found: {self.mo2 / 'ModOrganizer.exe'}")
        if not self.game or not (self.game / "SkyrimSE.exe").is_file():
            raise ModopsError("SkyrimSE.exe missing: configure MODOPS_GAME_ROOT or game_root")


def file_version(exe: Path):
    if os.name == "nt":
        try:
            from ctypes import wintypes
            version = ctypes.windll.version
            size = version.GetFileVersionInfoSizeW(str(exe), None)
            if size:
                buf = ctypes.create_string_buffer(size)
                if version.GetFileVersionInfoW(str(exe), 0, size, buf):
                    val, length = ctypes.c_void_p(), wintypes.UINT()
                    if version.VerQueryValueW(buf, "\\", ctypes.byref(val), ctypes.byref(length)):
                        # VS_FIXEDFILEINFO dwFileVersionMS/dwFileVersionLS: offset 8,12.
                        import struct
                        hi, lo = struct.unpack_from("<II", ctypes.string_at(val, length.value), 8)
                        return f"{hi >> 16}.{hi & 65535}.{lo >> 16}.{lo & 65535}"
        except (OSError, AttributeError, ValueError):
            pass
    marker = exe.parent / "runtime.version"  # synthetic offline fixture fallback
    return marker.read_text(encoding="utf-8").strip() if marker.is_file() else "unknown"


def check_runtime(ctx: Context):
    ctx.validate_live()
    observed = file_version(ctx.game / "SkyrimSE.exe")
    if not (observed == RUNTIME or observed.startswith(RUNTIME + ".")):
        raise ModopsError(f"Skyrim runtime {observed}, expected {RUNTIME}; do not silently change game versions")
    skse_files = list(ctx.game.glob("skse64_*.dll"))
    if not skse_files:
        raise ModopsError("SKSE DLL missing beside skse64_loader.exe")
    print(f"Runtime {observed}; SKSE loader + {len(skse_files)} DLL(s) present")
    return observed


def read_catalogue(ctx: Context):
    value = load_json(ctx.catalogue)
    if not isinstance(value, dict) or not isinstance(value.get("entries"), list):
        raise ModopsError(f"invalid catalogue {ctx.catalogue}")
    rows = []
    seen = set()
    for original in value["entries"]:
        if not original.get("enabled", True):
            continue
        name = simple_name(original.get("name"))
        if name.casefold() in seen:
            raise ModopsError("duplicate mod: " + name)
        seen.add(name.casefold())
        runtime = original.get("supported_runtimes")
        if runtime is not None and RUNTIME not in runtime:
            continue
        if original.get("min_runtime") and runtime_tuple(RUNTIME) < runtime_tuple(original["min_runtime"]):
            continue
        if original.get("max_runtime") and runtime_tuple(RUNTIME) > runtime_tuple(original["max_runtime"]):
            continue
        # The existing enabled catalogue is the curated 1.7.104 baseline.
        incompatible = ctx.rules.get("keep_disabled", [])
        if any("mod_glob" in x and fnmatch.fnmatch(name.casefold(), x["mod_glob"].casefold())
               for x in incompatible):
            continue
        e = dict(original)
        if e.get("archive") and e.get("kind") in ("github", "https", "direct"):
            archive_name(e["archive"])
        rows.append(e)
    rows.sort(key=lambda e: (int(e.get("priority", 0)), e["name"].casefold()))
    return rows


def request_json(url, *, payload=None, headers=None):
    if not url.startswith("https://"):
        raise ModopsError("only HTTPS metadata requests allowed")
    raw = json.dumps(payload).encode() if payload is not None else None
    h = {"User-Agent": "Skyrim-ModOps-Minimal/1", "Accept": "application/vnd.github+json"}
    if raw is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=raw, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read(MAX_JSON + 1)
            if len(data) > MAX_JSON:
                raise ModopsError("metadata response too large")
            return json.loads(data)
    except (OSError, ValueError) as exc:
        raise ModopsError(f"metadata unavailable for {urllib.parse.urlsplit(url).hostname}: {type(exc).__name__}") from exc


def github_asset(repo, tag, asset_name=None, previous=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo)):
        raise ModopsError("invalid GitHub repository")
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", str(tag)):
        raise ModopsError("invalid pinned release tag")
    data = request_json(f"{GITHUB_API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}")
    assets = data.get("assets") or []
    if asset_name:
        matched = [a for a in assets if a.get("name") == asset_name]
    else:
        matched = [a for a in assets if Path(a.get("name", "")).suffix.lower() in DOWNLOAD_SUFFIXES]
        if previous:
            def versionless(value):
                return re.sub(r"(?i)v?\d+(?:[._-]\d+){1,5}(?:[-_](?:alpha|beta|rc)\d*)?", "",
                              value).lower().replace("-", "").replace("_", "")
            matched = [a for a in matched if versionless(a.get("name", "")) == versionless(previous)]
    if len(matched) != 1:
        raise ModopsError(f"{repo}@{tag}: expected one release asset; got {len(matched)}")
    asset = matched[0]
    url, digest = asset.get("browser_download_url", ""), asset.get("digest", "")
    if not (url.startswith(f"https://github.com/{repo}/releases/download/{tag}/")
            and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
        raise ModopsError(f"{repo}@{tag}: missing publisher SHA256; cannot download")
    return {"url": url, "sha256": digest.split(":", 1)[1].lower(), "name": asset["name"], "version": data.get("tag_name", tag)}


def download_verified(url: str, path: Path, expected: str):
    if not url.startswith("https://"):
        raise ModopsError("downloads must be HTTPS")
    if path.is_file():
        check_hash(path, expected)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    h = hashlib.sha256()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Skyrim-ModOps-Minimal/1"})
        with urllib.request.urlopen(req, timeout=90) as response, partial.open("wb") as dst:
            while chunk := response.read(1 << 20):
                dst.write(chunk)
                h.update(chunk)
        if h.hexdigest() != expected.lower():
            raise ModopsError(f"downloaded {path.name}: SHA256 mismatch")
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
    return path


_nexus_next_call = 0.0


def nexus_query(query, variables):
    """Nexus metadata only: bounded 429 backoff and daily/hourly limit handling."""
    import urllib.error
    global _nexus_next_call
    payload = json.dumps({"query":query,"variables":variables}).encode("utf-8")
    req = urllib.request.Request(
        NEXUS_API, data=payload,
        headers={"User-Agent":"Skyrim-ModOps-Minimal/1",
                 "Content-Type":"application/json",
                 "Accept":"application/json"})
    for attempt in range(5):
        wait = max(0.0, _nexus_next_call - time.monotonic())
        if wait:
            time.sleep(min(wait, 120))
        try:
            with urllib.request.urlopen(req,timeout=40) as response:
                raw=response.read(MAX_JSON+1)
                if len(raw)>MAX_JSON:
                    raise ModopsError("Nexus metadata response exceeds size limit")
                headers=response.headers
                def remaining(*names):
                    for name in names:
                        value=headers.get(name)
                        if value is not None and value.strip().isdigit():
                            return int(value)
                    return None
                daily=remaining("X-RL-Daily-Remaining","X-RateLimit-Daily-Remaining")
                hourly=remaining("X-RL-Hourly-Remaining","X-RateLimit-Remaining")
                if daily==0:
                    raise ModopsError("Nexus daily API quota exhausted; retry after quota reset")
                if hourly is not None and hourly<=1:
                    reset=headers.get("Retry-After") or headers.get("X-RateLimit-Reset") or "60"
                    try: delay=float(reset)
                    except (ValueError,TypeError): delay=60
                    _nexus_next_call=time.monotonic()+min(120,max(5,delay))
                else:
                    _nexus_next_call=time.monotonic()+0.3
                obj=json.loads(raw)
                if obj.get("errors") or not isinstance(obj.get("data"),dict):
                    raise ModopsError("Nexus GraphQL metadata error; never downloading from website")
                return obj["data"]
        except urllib.error.HTTPError as exc:
            if exc.code!=429:
                raise ModopsError(f"Nexus metadata HTTP {exc.code}") from None
            if attempt==4:
                raise ModopsError("Nexus metadata API rate limited after bounded retries") from None
            retry=exc.headers.get("Retry-After","") if exc.headers else ""
            try: delay=float(retry)
            except (TypeError,ValueError): delay=2**attempt
            delay=min(120,max(2,delay))
            _nexus_next_call=time.monotonic()+delay
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if attempt==4:
                raise ModopsError("Nexus metadata unavailable: "+type(exc).__name__) from None
            _nexus_next_call=time.monotonic()+min(16,2**attempt)
    raise ModopsError("Nexus metadata retries exhausted")


def nexus_hash_batch(digests):
    """Use up to 12 Nexus fileHash GraphQL aliases per throttled request."""
    if not digests: return {}
    if len(digests)>12 or any(not re.fullmatch(r"[0-9a-f]{32}",d) for d in digests):
        raise ModopsError("invalid Nexus metadata batch")
    parts=[f'h{i}:fileHash(md5:"{digest}"){{gameId modFile{{modId fileId name version}}}}'
           for i,digest in enumerate(digests)]
    data=nexus_query("query { "+" ".join(parts)+" }",{})
    return {digest:[x["modFile"] for x in data.get(f"h{i}") or []
                    if str(x.get("gameId"))==str(NEXUS_GAME)
                    and isinstance(x.get("modFile"),dict)]
            for i,digest in enumerate(digests)}

def nexus_file_hash(digest):
    if not re.fullmatch(r"[0-9a-f]{32}", digest):
        raise ModopsError("invalid Nexus MD5")
    data = nexus_query(
        "query($md5:String!){fileHash(md5:$md5){gameId modFile{modId fileId name version}}}",
        {"md5": digest})
    return [x["modFile"] for x in data.get("fileHash") or []
            if str(x.get("gameId")) == str(NEXUS_GAME) and isinstance(x.get("modFile"), dict)]


def nexus_files(modid):
    data = nexus_query(
        "query($id:ID!){modFiles(modId:$id,gameId:1704){fileId name version category date}}",
        {"id": str(modid)})
    return data.get("modFiles") or []


def github_latest(repo):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ModopsError("invalid GitHub repository")
    data = request_json(f"{GITHUB_API}/repos/{repo}/releases/latest")
    return data.get("tag_name", "")




def ensure_7zip(ctx: Context):
    specified = os.environ.get("MODOPS_7Z")
    candidates = [Path(specified)] if specified else [
        ctx.tools / "7zip" / "7za.exe",
        ctx.tools / "7zip" / "7z.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe",
    ]
    command = shutil.which("7z") or shutil.which("7za")
    if command:
        candidates.append(Path(command))
    for candidate in candidates:
        if candidate.is_file():
            ctx.seven_zip = candidate
            return candidate
    out = ctx.tools / "7zip"
    archive = ctx.tools / "downloads" / "7z2606-extra.7z"
    download_verified(SEVEN_ZIP["url"], archive, SEVEN_ZIP["sha256"])
    out.mkdir(parents=True, exist_ok=True)
    # Windows 11's bsdtar/libarchive can extract 7z without installing anything.
    result = subprocess.run(["tar", "-xf", str(archive), "-C", str(out)],
                            capture_output=True, text=True, timeout=120, check=False)
    if result.returncode:
        raise ModopsError("portable 7-Zip extraction failed; install 7-Zip and set MODOPS_7Z")
    for name in ("7za.exe", "7z.exe"):
        for path in out.rglob(name):
            ctx.seven_zip = path
            return path
    raise ModopsError("pinned 7-Zip archive did not contain the expected executable")


def ensure_pandora(ctx: Context):
    specified = os.environ.get("MODOPS_PANDORA_EXE")
    if specified and Path(specified).is_file():
        ctx.pandora = Path(specified)
        return ctx.pandora
    # One folder per pinned tag, so changing the pin provisions the new release.
    out = ctx.tools / "pandora" / PANDORA_TAG
    if out.is_dir():
        for name in PANDORA_EXES:
            for p in out.rglob(name):
                ctx.pandora = p
                return p
    release = github_asset(PANDORA_REPO, PANDORA_TAG, PANDORA_ASSET)
    if release["sha256"] != PANDORA_SHA256:
        raise ModopsError("Pandora release SHA256 changed; refusing unverified asset")
    archive = ctx.tools / "downloads" / release["name"]
    download_verified(release["url"], archive, release["sha256"])
    extract(archive, out, ctx.seven_zip)
    for name in PANDORA_EXES:
        for p in out.rglob(name):
            ctx.pandora = p
            return p
    raise ModopsError(f"Pandora {PANDORA_TAG} downloaded but executable not found")


def extract(archive: Path, out: Path, seven_zip=None):
    out.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                p = safe_target(out, info.filename.rstrip("/"))
                # No symlinks from archives into the MO2 directory.
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ModopsError("archive symlink not supported")
                if info.is_dir():
                    p.mkdir(parents=True, exist_ok=True)
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as source, p.open("wb") as dest:
                        shutil.copyfileobj(source, dest)
        return
    if not seven_zip or not Path(seven_zip).is_file():
        raise ModopsError("7-Zip is required to extract 7z/rar archives")
    result = subprocess.run([str(seven_zip), "x", "-y", f"-o{out}", str(archive)],
                            capture_output=True, text=True, timeout=600)
    if result.returncode:
        raise ModopsError(f"7-Zip failed for {archive.name}: {result.stderr[-400:]}")
    for p in out.rglob("*"):
        if p.is_symlink() or not p.resolve().is_relative_to(out.resolve()):
            raise ModopsError("archive extracted outside its staging directory")


def copy_payload(src: Path, dst: Path):
    if not src.exists():
        raise ModopsError(f"FOMOD references missing payload {src.name}")
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


DATA_FOLDERS = {"data", "fomod", "skse", "meshes", "textures", "interface", "scripts",
                "sound", "music", "seq", "strings", "shadersfx", "lodsettings", "grass",
                "video", "source", "netscriptframework", "calientetools", "nemesis_engine",
                "pandora_engine", "facegen", "dyndolod", "terrain", "materials", "lightplacer"}


def normalize_root(extracted: Path):
    """Descend only through wrapper folders, never into a Data subfolder
    (an archive holding just SKSE/Plugins must keep that path)."""
    cur = extracted
    for _ in range(3):
        top = list(cur.iterdir())
        if len(top) == 1 and top[0].is_dir() and top[0].name.lower() not in DATA_FOLDERS:
            cur = top[0]
        else:
            break
    return cur


def install_sources(element, root, target):
    for node in list(element):
        if node.tag.lower() not in ("folder", "file"):
            continue
        source = node.get("source", "").replace("\\", "/").strip("/")
        destination = node.get("destination", "").replace("\\", "/").strip("/")
        if not source:
            continue
        src, dst = safe_target(root, source), target if not destination else safe_target(target, destination)
        copy_payload(src, dst)


GAME_VERSION = (1, 7, 104, 0)
SKSE_VERSION = (2, 3, 1)


def _version_tuple(text):
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4])


def _fomod_ordered(parent, tag):
    """FOMOD lists default to Ascending (alphabetical) order, as MO2 shows them."""
    items = parent.findall(tag)
    order = parent.get("order", "Ascending")
    if order == "Explicit":
        return items
    return sorted(items, key=lambda n: n.get("name", "").casefold(), reverse=(order == "Descending"))


def _fomod_deps(node, flags, active_file):
    if node is None:
        return True
    if node.tag != "dependencies":
        inner = node.find("dependencies")
        node = inner if inner is not None else node
    results = []
    for child in node:
        tag = child.tag
        if tag == "flagDependency":
            results.append(flags.get(child.get("flag", ""), "") == (child.get("value") or ""))
        elif tag == "fileDependency":
            present = bool(active_file(child.get("file", "")))
            state = child.get("state", "Active")
            results.append(present if state == "Active" else (not present if state in ("Missing", "Inactive") else False))
        elif tag == "gameDependency":
            results.append(GAME_VERSION >= _version_tuple(child.get("version")))
        elif tag in ("foseDependency", "skseDependency", "scriptExtenderDependency"):
            results.append(SKSE_VERSION >= _version_tuple(child.get("version")))
        elif tag == "fommDependency":
            results.append(True)
        elif tag == "dependencies":
            results.append(_fomod_deps(child, flags, active_file))
    if not results:
        return True
    return any(results) if node.get("operator", "And") == "Or" else all(results)


def _fomod_type(plugin, flags, active_file):
    descriptor = plugin.find("typeDescriptor")
    if descriptor is None:
        return "Optional"
    fixed = descriptor.find("type")
    if fixed is not None:
        return fixed.get("name", "Optional")
    dependency = descriptor.find("dependencyType")
    if dependency is not None:
        for pattern in dependency.findall("patterns/pattern"):
            if _fomod_deps(pattern.find("dependencies"), flags, active_file):
                kind = pattern.find("type")
                return kind.get("name", "Optional") if kind is not None else "Optional"
        default = dependency.find("defaultType")
        if default is not None:
            return default.get("name", "Optional")
    return "Optional"


def _fomod_runtime_choice(choices, root):
    """Options whose SKSE DLLs the header check accepts for 1.7.104. Used only
    when a single-choice group carries no rule and no Recommended option, so a
    runtime picker does not fall back to the first (often older) build."""
    from modops_stability import parse_skse_version
    verdicts = []
    for choice in choices:
        dlls = []
        for node in choice.findall("files/*"):
            source = node.get("source", "").replace("\\", "/").strip("/")
            if not source:
                continue
            path = root / source
            dlls += [path] if path.is_file() and path.suffix.lower() == ".dll" else sorted(path.rglob("*.dll")) if path.is_dir() else []
        ok = []
        for dll in dlls:
            try:
                compatible = parse_skse_version(dll)["compatible"]
                if compatible is not None:
                    ok.append(compatible)
            except (OSError, ValueError, struct.error):
                pass
        verdicts.append((choice, ok))
    if not any(ok for _, ok in verdicts):
        return []
    return [c for c, ok in verdicts if ok and all(ok)]


def fomod_file_active(ctx: Context, rel: str):
    """A FOMOD fileDependency: the file is in the game Data folder or an enabled mod."""
    rel = rel.replace("\\", "/").strip("/")
    if not rel:
        return False
    if ctx.game and (ctx.game / "Data" / rel).exists():
        return True
    modlist = ctx.profile_dir / "modlist.txt"
    if not modlist.is_file():
        return False
    for line in modlist.read_text(encoding="utf-8-sig").splitlines():
        if line[:1] == "+" and (ctx.mo2 / "mods" / line[1:] / rel).exists():
            return True
    return False


def assemble_fomod(extracted: Path, target: Path, rules: dict, entry: dict, active_file=None):
    root = normalize_root(extracted)
    configs = [p for p in root.rglob("ModuleConfig.xml")
               if p.parent.name.lower() == "fomod"]
    if not configs:
        data = next((p for p in root.iterdir() if p.is_dir() and p.name.lower() == "data"), root)
        for src in data.iterdir():
            if src.name.lower() == "fomod":
                continue
            copy_payload(src, target / src.name)
        if data != root:
            # Some releases place a declared plugin beside Data, not inside it.
            installed = {p.name.casefold() for p in target.iterdir() if p.is_file()}
            wanted = {name.casefold() for name in entry.get("plugins", [])} - installed
            for src in root.iterdir():
                if src.is_file() and src.name.casefold() in wanted:
                    copy_payload(src, target / src.name)
        return []
    if len(configs) != 1:
        raise ModopsError("multiple FOMOD manifests; cannot choose automatically")
    doc = ET.parse(configs[0]).getroot()
    root = configs[0].parent.parent
    answers = []
    pref_key = f"{entry.get('modid')}:{entry.get('fileid')}"
    # (group or None, substring of "step / group / option")
    prefs = [(None, p) for p in rules.get("fomod_choices", {}).get(pref_key, []) if p]
    prefs += [(p.get("group"), p["option_substring"]) for p in rules.get("fomod_preferences", [])
              if fnmatch.fnmatch(entry["name"].lower(), p.get("mod_glob", "").lower()) and p.get("option_substring")]
    flags = {}
    active_file = active_file or (lambda rel: False)
    if not _fomod_deps(doc.find("moduleDependencies"), flags, active_file):
        raise ModopsError(f"{entry['name']}: FOMOD moduleDependencies not met")
    sequence = {id(node): index for index, node in enumerate(doc.iter())}
    pending = {}
    def queue_files(element):
        if element is not None:
            for node in element:
                if node.tag.lower() in ("file", "folder"):
                    pending.setdefault(id(node), (int(node.get("priority", "0")),
                                                  sequence[id(node)], node))
    all_sources = set()
    for node in doc.findall(".//folder") + doc.findall(".//file"):
        raw = node.get("source", "").replace("\\", "/").strip("/")
        if raw:
            all_sources.add(raw.split("/", 1)[0].lower())
    # Unconditional root assets; exclude FOMOD option payload directories.
    for src in root.iterdir():
        if src.name.lower() not in all_sources and src.name.lower() != "fomod":
            if src.name.lower() == "data":
                for child in src.iterdir():
                    copy_payload(child, target / child.name)
            else:
                copy_payload(src, target / src.name)
    queue_files(doc.find("requiredInstallFiles"))
    option_types = {}
    steps_node = doc.find("installSteps")
    steps = _fomod_ordered(steps_node, "installStep") if steps_node is not None else []
    for step in steps:
        visible = step.find("visible")
        if visible is not None and not _fomod_deps(visible, flags, active_file):
            continue
        step_name = step.get("name", "")
        groups_node = step.find("optionalFileGroups")
        for group in (_fomod_ordered(groups_node, "group") if groups_node is not None else []):
            plugins_node = group.find("plugins")
            choices = _fomod_ordered(plugins_node, "plugin") if plugins_node is not None else []
            kind = group.get("type", "SelectExactlyOne")
            group_name = group.get("name", "")
            types = {id(c): _fomod_type(c, flags, active_file) for c in choices}
            option_types.update(types)
            usable = [c for c in choices if types[id(c)] != "NotUsable"]
            required = [c for c in usable if types[id(c)] == "Required"]
            recommended = [c for c in usable if types[id(c)] == "Recommended"]
            preferred = [c for c in usable if any(
                (g is None or g.casefold() == group_name.casefold())
                and p.lower() in f"{step_name} / {group_name} / {c.get('name', '')}".lower()
                for g, p in prefs)]
            if kind == "SelectAll":
                selected = usable
            elif preferred:
                selected = preferred
            elif kind in ("SelectExactlyOne", "SelectAtMostOne"):
                compatible = _fomod_runtime_choice(usable, root)
                selected = (compatible[:1] or recommended[:1]
                            or (usable[:1] if kind == "SelectExactlyOne" else []))
            elif kind == "SelectAtLeastOne":
                selected = recommended or usable[:1]
            else:  # SelectAny
                selected = recommended
            if kind in ("SelectExactlyOne", "SelectAtMostOne"):
                selected = (required or selected)[:1]
            else:
                selected = list(dict.fromkeys(required + selected))
            for choice in selected:
                answers.append(group_name + " / " + choice.get("name", ""))
                for flag in choice.findall("conditionFlags/flag"):
                    flags[flag.get("name", "")] = (flag.text or "")
                queue_files(choice.find("files"))
    conditional = doc.find("conditionalFileInstalls")
    if conditional is not None:
        for pattern in conditional.findall("patterns/pattern"):
            if _fomod_deps(pattern.find("dependencies"), flags, active_file):
                queue_files(pattern.find("files"))
    for choice in doc.findall(".//optionalFileGroups/group/plugins/plugin"):
        choice_type = option_types.get(id(choice))
        if choice_type is None:
            choice_type = _fomod_type(choice, flags, active_file)
        for node in choice.findall("files/*"):
            always = node.get("alwaysInstall", "false").casefold() == "true"
            if always or (choice_type != "NotUsable" and
                          node.get("installIfUsable", "false").casefold() == "true"):
                queue_files([node])
    for _, _, node in sorted(pending.values(), key=lambda item: (item[0], item[1])):
        install_sources([node], root, target)
    if not any(p.is_file() for p in target.rglob("*")):
        raise ModopsError(f"{entry['name']}: FOMOD yielded no files")
    return answers


def installed_meta(ctx: Context, entry: dict):
    folder = ctx.mo2 / "mods" / entry["name"]
    meta = folder / ".modops-install.json"
    if meta.is_file():
        try:
            return load_json(meta)
        except (ValueError, OSError):
            return {}
    return {}


def missing_payload(folder: Path, entry: dict):
    """Check this mod's own root plugins and declared paths, case-insensitively."""
    missing = []
    paths = list(entry.get("plugins", [])) + list(entry.get("required_files", []))
    seen = set()
    for relative in paths:
        safe_target(folder, relative)
        parts = relative.replace("\\", "/").split("/")
        if relative in entry.get("plugins", []) and len(parts) != 1:
            raise ModopsError(f"{entry['name']}: plugin must be at the mod root: {relative}")
        key = "/".join(parts).casefold()
        if key in seen:
            continue
        seen.add(key)
        current = folder
        for part in parts:
            if not current.is_dir():
                current = None
                break
            current = next((p for p in current.iterdir() if p.name.casefold() == part.casefold()), None)
            if current is None:
                break
        if current is None or not current.is_file():
            missing.append(relative)
    return missing


def payload_report(ctx: Context, entries, reinstalled=()):
    reinstalled = set(reinstalled)
    rows = []
    for entry in entries:
        folder = ctx.mo2 / "mods" / entry["name"]
        if not entry.get("enabled", True) or not folder.is_dir():
            continue
        missing = missing_payload(folder, entry)
        row = {"name": entry["name"], "status": "INCOMPLETE" if missing else "COMPLETE",
               "missing_paths": missing}
        if missing and entry["name"] in reinstalled:
            row.update(status="UNVERIFIED", reason="PAYLOAD_INCOMPLETE_AFTER_REINSTALL")
        rows.append(row)
    return rows


def print_incomplete_payload(rows):
    for row in rows:
        if row["missing_paths"]:
            detail = f" ({row['reason']})" if row.get("reason") else ""
            print(f"[install] INCOMPLETE {row['name']}{detail}: {', '.join(row['missing_paths'])}")


def requires_install(ctx: Context, entry: dict, *, update=False):
    folder = ctx.mo2 / "mods" / entry["name"]
    if not folder.is_dir():
        return True
    if update:
        return True
    if entry.get("kind") in ("nexus", "github", "https", "direct"):
        if missing_payload(folder, entry):
            return True
        if "reinstall" in entry and installed_meta(ctx, entry).get("reinstall") != entry["reinstall"]:
            return True
    if entry.get("kind") == "github" and not github_folder_intact(folder, entry):
        return True  # emptied or replaced folder; the release downloads without a click
    if entry.get("kind") in ("nexus", "github", "https", "direct"):
        if repair_flattened_skse(folder):
            print(f"[install] {entry['name']}: moved root SKSE plugin files back into SKSE/Plugins")
        if flattened_install(folder):
            print(f"[install] {entry['name']}: files sit outside their Data folders; reinstalling")
            return True
    identity = hashlib.sha256(entry["name"].casefold().encode("utf-8")).hexdigest()[:20]
    state = ctx.mo2 / "modops" / "states" / (identity + ".json")
    if state.is_file():
        try:
            record = load_json(state)
            if (record.get("status") == "COMPLETE" and
                    record.get("name") == entry["name"] and
                    record.get("version", "") == entry.get("version", "")):
                return False
        except (OSError, ValueError):
            pass
    # Preserve preexisting owner-installed mods, except outdated ones that are
    # fetched automatically from a pinned GitHub release (no owner click).
    if entry.get("kind") == "github":
        from modops_stability import _installed_version
        observed = _installed_version(folder)
        if observed and observed != str(entry.get("version", "")):
            return True
    return False


LOOSE_DATA_SUFFIXES = {".dll", ".pex", ".nif", ".dds", ".swf", ".hkx", ".xwm", ".fuz"}


def flattened_install(folder: Path) -> bool:
    """A mod whose DLLs, scripts, meshes or textures sit in its root folder was
    installed with its only Data subfolder stripped; the game ignores them."""
    try:
        files = [p for p in folder.iterdir() if p.is_file()]
    except OSError:
        return False
    if any(p.suffix.lower() == ".exe" for p in files):
        return False  # a program shipped as a mod (Pandora) keeps its DLLs beside it
    return any(p.suffix.lower() in LOOSE_DATA_SUFFIXES for p in files)


def repair_flattened_skse(folder: Path) -> bool:
    """Undo the old SKSE-only flattening in place: an archive that held only
    SKSE/Plugins was installed into the mod root. With DLLs in the root and no
    other Data content, everything but MO2/go metadata belongs in SKSE/Plugins."""
    try:
        items = list(folder.iterdir())
    except OSError:
        return False
    keep = {"meta.ini", ".modops-install.json"}
    payload = [p for p in items if p.name.casefold() not in keep]
    if not any(p.is_file() and p.suffix.lower() == ".dll" for p in payload):
        return False
    if any(p.is_file() and p.suffix.lower() == ".exe" for p in payload):
        return False  # program folder, not a stripped SKSE plugin
    if any(p.is_dir() and p.name.casefold() in DATA_FOLDERS for p in payload):
        return False  # mixed layout: leave it to a reinstall
    if any(p.is_file() and p.suffix.lower() in (LOOSE_DATA_SUFFIXES - {".dll"}) |
           {".esp", ".esm", ".esl", ".bsa"} for p in payload):
        return False
    plugins = folder / "SKSE" / "Plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    for p in payload:
        os.replace(p, plugins / p.name)
    return True


def github_folder_intact(folder: Path, entry: dict) -> bool:
    """A GitHub mod folder holds content from the pinned archive: its receipt
    names that archive's SHA256 and at least one installed file remains."""
    receipt = folder / ".modops-install.json"
    if receipt.is_file():
        # A folder installed by go must still match its pinned archive.
        try:
            record = load_json(receipt)
        except (OSError, ValueError):
            return False
        expected = str(entry.get("sha256") or "").casefold()
        if expected and str(record.get("sha256", "")).casefold() != expected:
            return False
    # Older installs have no receipt; keep them unless they hold no payload,
    # since a stale catalogue archive name would otherwise fail the run.
    return any(p.is_file() and p.name not in (".modops-install.json", "meta.ini")
               for p in folder.rglob("*"))


@contextlib.contextmanager
def staging_dir(parent: Path, prefix: str):
    """Create a unique staging directory that inherits its parent's ACL."""
    for _ in range(100):
        path = parent / (prefix + os.urandom(16).hex())
        try:
            os.mkdir(path)
            break
        except FileExistsError:
            continue
    else:
        raise ModopsError(f"cannot create staging directory under {parent}")
    try:
        yield path
    finally:
        _rmtree(path)


def _acl_reparse_point(path: Path):
    return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400) or path.is_symlink()


def _acl_check_tree(ctx: Context, folder: Path):
    """Refuse recursive ACL operations outside the two MO2 roots."""
    mo2 = ctx.mo2.resolve()
    folder = Path(folder)
    if (folder not in (ctx.mo2 / "mods", ctx.mo2 / "overwrite")
            or folder.resolve() != mo2 / folder.name
            or _acl_reparse_point(folder)):
        raise ModopsError(f"refusing ACL repair outside MO2 roots: {folder}")
    # /T must not traverse junctions or symlinks outside the allowed tree.
    pending = [folder]
    while pending:
        parent = pending.pop()
        with os.scandir(parent) as children:
            for child in children:
                path = Path(child.path)
                if _acl_reparse_point(path):
                    raise ModopsError(f"refusing recursive ACL repair across reparse point: {path}")
                if child.is_dir(follow_symlinks=False):
                    pending.append(path)


def repair_mod_acls(ctx: Context):
    if sys.platform != "win32":
        return
    mods = ctx.mo2 / "mods"
    overwrite = ctx.mo2 / "overwrite"
    if not ctypes.windll.shell32.IsUserAnAdmin():
        folders = [p for p in mods.iterdir() if p.is_dir()] if mods.is_dir() else []
        if overwrite.is_dir():
            folders.append(overwrite)
        unreadable = 0
        for folder in folders:
            try:
                with os.scandir(folder) as children:
                    next(children, None)
            except PermissionError:
                unreadable += 1
        if unreadable:
            print(f"[acl] {unreadable} folders unreadable; rerun go elevated to repair")
        return
    receipt = ctx.mo2 / "modops" / "acl-reset.json"
    if receipt.exists():
        return
    roots = [mods] + ([overwrite] if overwrite.is_dir() else [])
    try:
        for root in roots:
            _acl_check_tree(ctx, root)
    except (OSError, ModopsError) as exc:
        print(f"[acl] warning: repair not attempted: {exc}")
        return
    codes = {}
    for root in roots:
        try:
            result = subprocess.run(["icacls", str(root), "/reset", "/T", "/C", "/Q"],
                                    capture_output=True, text=True, errors="replace", check=False)
            codes[root.name] = result.returncode
        except OSError as exc:
            print(f"[acl] warning: reset failed for {root}: {exc}")
            return
    if any(codes.values()):
        print(f"[acl] warning: reset failed with exit codes {codes}; retry on next elevated go")
        return
    write_json(receipt, {"schema": "modops.acl-reset.v1", "date": now(), "exit_codes": codes})
    print("[acl] reset inheritance under mods (one time)")


def install_one(ctx: Context, entry: dict, archive: Path, *, expected_sha256=None, replace=False):
    name = entry["name"]
    target = ctx.mo2 / "mods" / name
    if target.exists() and not replace:
        print(f"[install] existing {name}")
        return False
    if not archive.is_file():
        raise ModopsError(f"archive missing: {archive}")
    if entry.get("kind") == "nexus":
        expected_md5 = getattr(ctx, "verified_nexus_md5", {}).get(name)
        if not expected_md5:
            raise ModopsError(f"{name}: Nexus archive not independently identified through public MD5 metadata")
        check_hash(archive, expected_md5, algorithm="md5")
    digest = sha256(archive)
    if expected_sha256:
        check_hash(archive, expected_sha256)
    with staging_dir(ctx.mo2 / "mods", ".modops-stage-") as temp:
        unpacked, staged = temp / "unpacked", temp / "staged"
        extract(archive, unpacked, ctx.seven_zip)
        staged.mkdir()
        choices = assemble_fomod(unpacked, staged, ctx.rules, entry,
                                 active_file=lambda rel: fomod_file_active(ctx, rel))
        if choices:
            print(f"  {name}: FOMOD " + "; ".join(choices))
        if not any(p.is_file() for p in staged.rglob("*")):
            raise ModopsError(f"{name}: empty install")
        write_json(staged / ".modops-install.json", {
            "name": name, "kind": entry.get("kind"), "modid": entry.get("modid"),
            "fileid": entry.get("fileid"), "version": entry.get("version"),
            "archive": archive.name, "sha256": digest, "fomod": choices,
            "reinstall": entry.get("reinstall"),
        })
        if target.exists():
            shutil.rmtree(target)
        os.replace(staged, target)
    # Small atomic receipt per mod allows 3000+ installs to resume.
    identity = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:20]
    state = ctx.mo2 / "modops" / "states" / (identity + ".json")
    write_json(state, {"schema": "modops.install-state.v1", "status": "COMPLETE",
                       "name": name, "version": entry.get("version", ""),
                       "archive_sha256": digest})
    print(f"[install] {name}: SHA256 {digest[:12]}...")
    return True


def exact_nexus_file(entry, lookup=None):
    """Resolve a missing file ID only when Nexus metadata is unambiguous."""
    if entry.get("fileid"):
        return entry
    lookup = lookup or nexus_files
    candidates = lookup(int(entry["modid"]))
    expected = entry.get("file_version") or entry.get("version")
    title = (entry.get("file_name") or "").casefold()
    rows = [row for row in candidates if isinstance(row.get("fileId"), int)]
    labels = " ".join(str(entry.get(k) or "") for k in ("archive", "name")).casefold()
    if "source" not in labels:
        rows = [r for r in rows if "source" not in str(r.get("name", "")).casefold()]
    rname = lambda r: str(r.get("name", "")).casefold()
    if title:
        named = [r for r in rows if rname(r) == title] or [r for r in rows if title in rname(r)]
    else:
        named = [r for r in rows if rname(r) and rname(r) in labels]
    pool = named or rows
    want = str(expected or "").casefold()
    choices = [r for r in pool if not want or str(r.get("version", "")).casefold() == want]
    if not choices and want:
        choices = [r for r in pool if str(r.get("version", "")).casefold()
                   and want.startswith(str(r.get("version", "")).casefold())]
    if len(choices) != 1 and named:
        # Name identifies the file; take its newest current upload (version moved on).
        current = [r for r in named if str(r.get("category", "")).upper() not in ("ARCHIVED", "OLD_VERSION")] or named
        newest = max(current, key=lambda r: int(r.get("date") or 0))
        if len(choices) > 1 and sum(1 for r in choices if int(r.get("date") or 0) == int(newest.get("date") or 0)) > 1:
            choices = []
        else:
            choices = [newest]
            print(f"[acquire] {entry['name']}: using newest '{newest.get('name')}' "
                  f"{newest.get('version')} (catalogue version {expected})")
    if len(choices) != 1:
        raise ModopsError(
            f"{entry['name']}: exact Nexus file ID unresolved ({len(choices)} metadata candidates). "
            f"Check https://www.nexusmods.com/skyrimspecialedition/mods/{entry['modid']} "
            "and set fileid in config/modlist-catalog.json")
    resolved = dict(entry)
    resolved["fileid"] = int(choices[0]["fileId"])
    print(f"[acquire] {entry['name']}: resolved exact Nexus file #{resolved['fileid']}")
    return resolved


def nexus_link(e):
    return f"https://www.nexusmods.com/skyrimspecialedition/mods/{int(e['modid'])}?tab=files&file_id={int(e['fileid'])}"


def nexus_click_page(entries, output: Path):
    items = []
    for e in entries:
        if not isinstance(e.get("modid"), int) or not isinstance(e.get("fileid"), int):
            raise ModopsError("Nexus entry lacks exact modid/fileid: " + e["name"])
        link = html.escape(nexus_link(e), quote=True)
        name = html.escape(e["name"] + " (" + e.get("archive", "") + ")", quote=False)
        items.append(f'<li><a href="{link}" target="_blank" rel="noopener noreferrer">{name}</a> — click Files / Slow Download</li>')
    doc = ('<!doctype html>\n<html lang="en"><meta charset="utf-8">\n'
           '<title>Skyrim ModOps — manual Nexus downloads</title>\n'
           '<h1>Download each Nexus archive yourself</h1>\n'
           '<p>These are exact file pages. This tool never initiates a Nexus website download.</p>\n'
           '<ol>\n' + "\n".join(items) + '\n</ol>\n</html>\n')
    write_text(output, doc)
    return output


def identify_nexus_downloads(entries, folder: Path, hash_lookup=None):
    """Map existing stable local archives to exact Nexus mod/file IDs via MD5 metadata.

    hash_lookup injectable so the entire smoke suite is offline.
    """
    hash_lookup = hash_lookup or nexus_file_hash
    pending = {(int(e["modid"]), int(e["fileid"])): e for e in entries}
    resolved = {}
    if not folder.exists():
        return resolved
    for archive in sorted(folder.iterdir()):
        if not archive.is_file() or archive.suffix.lower() not in DOWNLOAD_SUFFIXES:
            continue
        if archive.name.lower().endswith((".part", ".tmp")):
            continue
        fingerprint = md5(archive)
        for found in hash_lookup(fingerprint):
            key = (int(found.get("modId", -1)), int(found.get("fileId", -1)))
            if key in pending:
                resolved[key] = archive
    return resolved


def go_loot(ctx: Context, loot_sort):
    """LOOT improves order but must not block an unattended run: when its
    auto-sort is cancelled, keep the master-respecting deterministic order."""
    try:
        return loot_sort(ctx)
    except (ValueError, ModopsError) as exc:
        # loot_sort owns and cleans up its MO2 process; never kill other sessions.
        print(f"[loot] WARNING: {exc}; keeping deterministic load order")
        return {"status": "SKIPPED", "reason": str(exc)}


def require_job_breakaway():
    """MO2 starts every tool with CREATE_BREAKAWAY_FROM_JOB. Inside a Windows
    job object that forbids breakaway (agent shells, some CI), each launch
    fails with error 5 behind a modal dialog, so stop before installing."""
    if os.name != "nt" or os.environ.get("MODOPS_SKIP_JOB_CHECK"):
        return
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    in_job = ctypes.c_int(0)
    if not k32.IsProcessInJob(ctypes.c_void_p(k32.GetCurrentProcess()), None, ctypes.byref(in_job)) or not in_job.value:
        return
    info = ctypes.create_string_buffer(144)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (x64)
    if not k32.QueryInformationJobObject(None, 9, info, 144, None):
        return
    flags = int.from_bytes(info.raw[16:20], "little")
    if not flags & 0x0800:  # JOB_OBJECT_LIMIT_BREAKAWAY_OK
        raise ModopsError("this shell runs inside a Windows job that blocks MO2 launches "
                          "(error 5); run go from a normal terminal or double-click go.cmd")


def _nexus_watch_files(ctx: Context):
    """Files in MO2 downloads plus the browser's default Downloads folder."""
    folders = [ctx.downloads]
    browser = Path(os.environ.get("MODOPS_BROWSER_DOWNLOADS") or Path.home() / "Downloads")
    if browser.is_dir() and browser.resolve() != ctx.downloads.resolve():
        folders.append(browser)
    for folder in folders:
        if folder.is_dir():
            yield from folder.iterdir()


def resolve_nexus(ctx: Context, entries, wait_seconds=None, excluded=()):
    """Bounded, cached watcher for thousands of local archives.

    Cache keys use observed name, size, and mtime; no Nexus website downloads.
    """
    pending={(int(e["modid"]),int(e["fileid"])):e for e in entries}
    if not pending:return {}
    resolved={}
    cache_path=ctx.downloads/".modops-nexus-cache.json"
    try:
        cache=load_json(cache_path) if cache_path.is_file() else {}
        if not isinstance(cache,dict):cache={}
    except (OSError,ValueError):cache={}
    print(f"[acquire] {len(entries)} Nexus files; manual download only")
    deadline=(time.monotonic()+wait_seconds) if wait_seconds is not None else None
    last_missing=None
    opened=False
    excluded={str(Path(x).resolve()).casefold() for x in excluded}
    while len(resolved)<len(pending):
        archive_by_digest={}
        changed=False
        for path in _nexus_watch_files(ctx):
            if (path.suffix.lower() not in DOWNLOAD_SUFFIXES
                    or str(path.resolve()).casefold() in excluded
                    or not path.is_file()):continue
            info=path.stat()
            if not info.st_size:continue
            identity=f"{path}|{info.st_size}|{info.st_mtime_ns}"
            record=cache.get(identity)
            if record is None:
                before=(info.st_size,info.st_mtime_ns)
                digest=md5(path)
                after=path.stat()
                if before!=(after.st_size,after.st_mtime_ns):continue
                record={"md5":digest,"matches":None}
                cache[identity]=record
                changed=True
            archive_by_digest.setdefault(record["md5"],[]).append((path,identity))
        unknown=[digest for digest,paths in archive_by_digest.items()
                 if cache[paths[0][1]].get("matches") is None]
        for i in range(0,len(unknown),12):
            matches=nexus_hash_batch(unknown[i:i+12])
            for digest,rows in matches.items():
                for path,identity in archive_by_digest.get(digest,[]):
                    cache[identity]["matches"]=rows
                    changed=True
        for digest,paths in archive_by_digest.items():
            for archive,identity in paths:
                for match in cache[identity].get("matches") or []:
                    key=(int(match.get("modId",-1)),int(match.get("fileId",-1)))
                    if key in pending: resolved[key]=archive
        if changed:
            # Simple bounded cache: obsolete keys are discarded at the next write.
            active={ident for paths in archive_by_digest.values() for _,ident in paths}
            write_json(cache_path,{k:v for k,v in cache.items() if k in active})
        missing=set(pending)-set(resolved)
        if missing != last_missing:
            print(f"[acquire] identified {len(resolved)}/{len(pending)} Nexus archives by MD5")
            last_missing=missing
        if not missing:
            # The cache is only a performance hint. Rehash every selected
            # archive at the final handoff and again before extraction.
            ctx.verified_nexus_md5 = {}
            for key, archive in list(resolved.items()):
                st = archive.stat()
                expected = cache.get(f"{archive}|{st.st_size}|{st.st_mtime_ns}", {}).get("md5")
                if archive.parent.resolve() != ctx.downloads.resolve():
                    target = ctx.downloads / archive.name
                    shutil.move(str(archive), str(target))
                    archive = resolved[key] = target
                digest = md5(archive)
                if digest != expected:
                    raise ModopsError(f"{archive.name}: MD5 changed during download monitoring")
                ctx.verified_nexus_md5[pending[key]["name"]] = digest
            return {pending[key]["name"]:archive for key,archive in resolved.items()}
        page=ctx.downloads/"modops-nexus-click.html"
        nexus_click_page([pending[k] for k in sorted(missing)],page)
        if not opened and deadline is None and hasattr(os, "startfile"):
            # Interactive wait: show the owner what to click.
            print(f"[acquire] opening {page}; click each file, go continues automatically")
            with contextlib.suppress(OSError):
                os.startfile(str(page))
            opened = True
        if deadline is not None and time.monotonic()>=deadline:
            raise ModopsError(f"waiting for {len(missing)} manually clicked Nexus downloads; open {page} and rerun")
        time.sleep(5)
    return {}

def acquire(ctx: Context, entries, *, wait_seconds=None, force=False):
    ctx.downloads.mkdir(parents=True, exist_ok=True)
    acquired, nexus = {}, []
    for e in entries:
        if not force and not requires_install(ctx, e):
            continue
        kind = e.get("kind")
        if kind == "nexus":
            nexus.append(exact_nexus_file(e))
        elif kind == "github":
            asset = github_asset(e["repo"], e["tag"], e["archive"])
            expected = e.get("sha256") or asset["sha256"]
            path = ctx.downloads / archive_name(e["archive"])
            acquired[e["name"]] = download_verified(asset["url"], path, expected)
        elif kind in ("https", "direct"):
            expected = e.get("sha256")
            if not expected:
                raise ModopsError(f"{e['name']}: direct source requires pinned SHA256")
            acquired[e["name"]] = download_verified(e["url"], ctx.downloads / archive_name(e["archive"]), expected)
        elif kind in ("local", "translation", "generated"):
            print(f"[acquire] {kind} entry supplied locally or generated: {e['name']}")
        else:
            raise ModopsError(f"{e['name']}: unsupported source kind {kind}")
    acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds,
                                 excluded=set(acquired.values())))
    return acquired




def snapshot(ctx: Context, mods=(), game_files=(), mod_files=(), include_profile=True):
    """Only affected profile, INIs, root files and modified mod folders/files."""
    stamp = now()
    target = ctx.backup / f"snapshot-{stamp}-{os.urandom(3).hex()}"
    target.mkdir(parents=True, exist_ok=False)
    roots = {"profile": str(ctx.mo2 / "profiles"),
             "ini": str(ctx.ini), "game": str(ctx.game or ""),
             "mods": str(ctx.mo2 / "mods")}
    records = []

    def take(kind, rel):
        base = Path(roots[kind])
        path = base / rel
        record = {"root": kind, "rel": rel.replace("\\", "/"),
                  "exists": path.exists(), "directory": path.is_dir()}
        payload = target / "payload" / str(len(records))
        if path.is_file():
            payload.parent.mkdir(exist_ok=True)
            shutil.copy2(path, payload)
            record["sha256"] = sha256(payload)
        elif path.is_dir():
            shutil.copytree(path, payload)
        records.append(record)

    if include_profile:
        take("profile", ctx.profile)
    for name in sorted(set(["Skyrim.ini", "SkyrimPrefs.ini"] + [p.name for p in ctx.ini.glob("*.ini")])):
        take("ini", name)
    for name in sorted(set(game_files)):
        take("game", name)
    for name in sorted(set(mods)):
        take("mods", simple_name(name))
    root = (ctx.mo2 / "mods").resolve()
    for item in sorted(set(Path(p) for p in mod_files)):
        file = item.resolve()
        if not file.is_relative_to(root):
            raise ModopsError("snapshot mod_files must be under MO2 mods")
        relative = file.relative_to(root).as_posix()
        if any(relative == name or relative.startswith(simple_name(name) + "/") for name in mods):
            continue
        take("mods", relative)
    write_json(target / "manifest.json", {
        "schema": "modops.minimal-snapshot.v1", "created": stamp,
        "roots": roots, "records": records})
    print(f"[snapshot] {target} ({len(records)} paths)")
    return target


def restore(snapshot_dir: Path):
    import modops_worldqa
    manifest = load_json(snapshot_dir / "manifest.json")
    if manifest.get("schema") != "modops.minimal-snapshot.v1":
        raise ModopsError("not a minimal snapshot")
    items = []
    roots = manifest["roots"]
    for i, rec in enumerate(manifest["records"]):
        if rec["root"] not in ("profile", "ini", "game", "mods"):
            raise ModopsError("unknown snapshot root")
        base = Path(roots[rec["root"]])
        dest = safe_target(base, rec["rel"])
        payload = snapshot_dir / "payload" / str(i)
        if rec["exists"]:
            if not payload.exists():
                raise ModopsError(f"snapshot payload {i} missing")
            if not rec["directory"]:
                check_hash(payload, rec["sha256"])
        items.append((rec, dest, payload))
    for rec, dest, payload in items:
        if dest.is_dir():
            shutil.rmtree(dest)
        elif dest.exists():
            dest.unlink()
        if rec["exists"]:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rec["directory"]:
                shutil.copytree(payload, dest)
            else:
                shutil.copy2(payload, dest)
        if rec["root"] in ("profile", "ini") and not rec["directory"]:
            # The snapshot wins over a stale in-world-QA override sidecar of this ini.
            for suffix in (modops_worldqa.BACKUP_SUFFIX, modops_worldqa.ABSENT_SUFFIX,
                           modops_worldqa.BACKUP_SUFFIX + ".tmp"):
                Path(f"{dest}{suffix}").unlink(missing_ok=True)
    print(f"[restore] {len(items)} paths from {snapshot_dir}")
    return len(items)


def backup_saves(ctx: Context):
    backup = ctx.backup / f"saves-{now()}-{os.urandom(3).hex()}"
    sources = (ctx.ini / "Saves", ctx.profile_dir / "saves")
    count = 0
    for index, folder in enumerate(sources):
        if folder.is_dir():
            dst = backup / ("formal" if index == 0 else "profile")
            shutil.copytree(folder, dst)
            count += sum(p.is_file() for p in dst.rglob("*"))
    backup.mkdir(parents=True, exist_ok=True)
    write_json(backup / "manifest.json",
               {"schema": "modops.minimal-save-backup.v1", "count": count,
                "sources": [str(p) for p in sources if p.is_dir()]})
    print(f"[saves] backed up {count} files to {backup}")
    return backup


def check_skse_sources(ctx: Context):
    """Return root SKSE files that will be replaced if a manual official archive is supplied."""
    archive = os.environ.get("MODOPS_SKSE_ARCHIVE")
    if not archive:
        return []
    p = Path(archive)
    if not p.is_file():
        raise ModopsError("MODOPS_SKSE_ARCHIVE not found")
    check_hash(p, os.environ.get("MODOPS_SKSE_SHA256", ""))
    # SKSE root replacement list is known from the matching loader version; no
    # temporary extraction is needed before the snapshot.
    return ["skse64_loader.exe", "skse64_1_7_104.dll"]


def ensure_skse(ctx: Context):
    if ((ctx.game / "skse64_loader.exe").is_file()
            and (ctx.game / "skse64_1_7_104.dll").is_file()):
        return False
    archive = os.environ.get("MODOPS_SKSE_ARCHIVE")
    if not archive:
        raise ModopsError("SKSE is missing. Download the official SKSE archive, set MODOPS_SKSE_ARCHIVE and MODOPS_SKSE_SHA256")
    source = Path(archive)
    check_hash(source, os.environ.get("MODOPS_SKSE_SHA256", ""))
    with staging_dir(ctx.game, ".modops-skse-") as base:
        extract(source, base, ctx.seven_zip)
        loader = next(base.rglob("skse64_loader.exe"), None)
        if not loader:
            raise ModopsError("SKSE archive has no skse64_loader.exe")
        dlls = list(loader.parent.glob("skse64_*.dll"))
        if not dlls:
            raise ModopsError("SKSE archive missing its loader DLL")
        for source_file in [loader, *dlls]:
            shutil.copy2(source_file, ctx.game / source_file.name)
        scripts = loader.parent / "Data" / "Scripts"
        if scripts.is_dir():
            mod = ctx.mo2 / "mods" / "SKSE Scripts"
            for script in scripts.rglob("*.pex"):
                dest = mod / "Scripts" / script.relative_to(scripts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(script, dest)
    print("[skse] official loader and scripts copied (snapshot covers root replacements)")
    return True


def sort_mods(entries):
    from modops_sort import sort_mod_priority
    mods = [x["name"] for x in entries]
    selected = set(mods)
    dependencies = {e["name"]: [d for d in e.get("dependencies", []) if d in selected] for e in entries}
    highest_first = sort_mod_priority(mods, dependencies, [], sealed_rules=[], name_key=str.casefold)
    return highest_first


def plugin_masters(path: Path):
    """Read TES4 MAST subrecords without parsing game content or loading plugins."""
    try:
        with path.open("rb") as f:
            header = f.read(24)
            if header[:4] != b"TES4":
                return []
            size = int.from_bytes(header[4:8], "little")
            data = f.read(min(size, 8 * 1024 * 1024))
        masters, at = [], 0
        while at + 6 <= len(data):
            tag, count = data[at:at + 4], int.from_bytes(data[at + 4:at + 6], "little")
            at += 6
            if tag == b"XXXX":
                if count != 4 or at + 4 > len(data):
                    break
                count = int.from_bytes(data[at:at + 4], "little")
                at += 4
                # Next subrecord header follows (the XXXX marker carries extended size).
                if at + 6 > len(data):
                    break
                tag = data[at:at + 4]
                at += 6
            if at + count > len(data):
                break
            if tag == b"MAST":
                masters.append(data[at:at + count].rstrip(b"\0").decode("cp1252", "replace"))
            at += count
        return masters
    except (OSError, ValueError):
        return []


def observed_plugins(ctx: Context, entries):
    results = {}
    for rank, e in enumerate(entries):
        directory = ctx.mo2 / "mods" / e["name"]
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                results[path.name.casefold()] = (path.name, path, rank)
    if ctx.game:
        data = ctx.game / "Data"
        for path in data.glob("*.es?") if data.is_dir() else ():
            if path.suffix.lower() in (".esp", ".esm", ".esl"):
                results.setdefault(path.name.casefold(), (path.name, path, -1))
    return results


def sort_plugins(ctx: Context, entries):
    """Topological TES4 master order; deterministic priority and ESM/ESL grouping."""
    from modops_sort import sort_mod_priority
    # sorted mods originate from the preserved deterministic sorter.
    sorted_mod_names = sort_mod_priority(
        [e["name"] for e in entries],
        {e["name"]: [d for d in e.get("dependencies", []) if d in
                     {x["name"] for x in entries}] for e in entries},
        [], sealed_rules=[], name_key=str.casefold)
    priority = {name: i for i, name in enumerate(sorted_mod_names)}
    rows = observed_plugins(ctx, entries)
    masters = {}
    for key, (name, file, index) in rows.items():
        masters[key] = [m.casefold() for m in plugin_masters(file)
                        if m.casefold() in rows]
    rank = {}
    for key, (name, file, index) in rows.items():
        # ESMs before ordinary plugins while retaining TES4 MAST dependencies.
        cls = 0 if name in BASE_MASTERS else 1 if name.lower().endswith(".esm") else 2
        rank[key] = (cls, priority.get(entries[index]["name"], index) if index >= 0 else -1,
                     name.casefold())
    from modops_sort import sort_plugin_order
    try:
        order = sort_plugin_order(list(rows), masters, rank=rank)
    except ValueError as exc:
        raise ModopsError(f"plugin master sort failed: {exc}") from exc
    return [rows[key][0] for key in order]


def repair_active_masters(ctx: Context):
    """Deactivate active plugins with absent, inactive or later TES4 masters."""
    from modops_conflicts import ordered_mods, plugin_paths
    path = ctx.profile_dir / "plugins.txt"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    loadorder = ctx.profile_dir / "loadorder.txt"
    names = (loadorder.read_text(encoding="utf-8-sig").splitlines()
             if loadorder.is_file() else [])
    names = [x.strip().lstrip("*") for x in names if x.strip() and not x.startswith("#")]
    names += [x.lstrip("*") for x in lines if x and not x.startswith("#")
              and x.lstrip("*").casefold() not in {n.casefold() for n in names}]
    positions = {name.casefold(): i for i, name in enumerate(names)}
    protected = {name.casefold() for name in BASE_MASTERS}
    deactivated = []
    while True:
        active = {line[1:].strip().casefold() for line in lines if line.startswith("*")}
        found = []
        for index, line in enumerate(lines):
            if not line.startswith("*"):
                continue
            name = line[1:].strip()
            key = name.casefold()
            if key in protected:
                continue
            item = visible.get(key)
            bad = [] if item else ["plugin not visible"]
            if item:
                for master in plugin_masters(item["path"]):
                    ref = master.casefold()
                    if ref not in visible:
                        bad.append(master + " (missing)")
                    elif ref not in active:
                        bad.append(master + " (inactive)")
                    elif positions.get(ref, len(names)) >= positions.get(key, len(names)):
                        bad.append(master + " (loads after)")
            if bad:
                found.append((index, name, bad))
        if not found:
            break
        for index, name, bad in found:
            lines[index] = lines[index][1:]
            deactivated.append({"plugin": name, "masters": bad})
    if deactivated:
        write_text(path, "\n".join(lines) + "\n")
        print("[masters] deactivated " + str(len(deactivated)) +
              " plugins with missing masters: " +
              ", ".join(item["plugin"] for item in deactivated))
    write_json(ctx.profile_dir / "modops-masters.json",
               {"schema": "modops.masters.v1", "deactivated": deactivated})
    return deactivated


def write_profile(ctx: Context, entries):
    """Write MO2 modlist highest-first; retain startup-dialog quarantines."""
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    names = sort_mods(entries)
    available = [n for n in names if (ctx.mo2 / "mods" / n).is_dir()]
    if (ctx.mo2 / "mods" / "SKSE Scripts").is_dir() and "SKSE Scripts" not in available:
        available.append("SKSE Scripts")
    quarantine_file = ctx.profile_dir / "modops-quarantine.json"
    quarantine = load_json(quarantine_file) if quarantine_file.is_file() else {}
    if not isinstance(quarantine, dict):
        raise ModopsError("invalid startup-dialog quarantine")
    disabled = set()
    changed = False
    for name in available:
        if name not in quarantine:
            continue
        receipt = ctx.mo2 / "mods" / name / ".modops-install.json"
        digest = sha256(receipt) if receipt.is_file() else ""
        if quarantine[name] == digest:
            disabled.add(name)
            print(f"[quarantine] keeping {name} disabled (startup dialog)")
        else:
            del quarantine[name]
            changed = True
    if changed:
        write_json(quarantine_file, quarantine)
    missing_local = [e["name"] for e in entries
                     if e.get("kind") in ("local","translation")
                     and e["name"] not in available]
    if missing_local:
        print(f"[sort] {len(missing_local)} owner-local mods absent")
    text = "# Generated by Skyrim-ModOps Minimal\n" + "".join(
        ("-" if name in disabled else "+") + name + "\n" for name in available)
    write_text(ctx.profile_dir / "modlist.txt", text)
    enabled_names = {name.casefold() for name in available if name not in disabled}
    actual_entries = [e for e in entries if e["name"].casefold() in enabled_names]
    plugins = sort_plugins(ctx, actual_entries)
    # Plugins whose requirement cannot exist on this runtime stay inactive.
    off = {p.casefold() for e in actual_entries for p in e.get("disabled_plugins", [])}
    write_text(ctx.profile_dir / "plugins.txt",
               "# Generated by Skyrim-ModOps Minimal\n" +
               "".join(("" if p.casefold() in off else "*") + p + "\n" for p in plugins))
    write_text(ctx.profile_dir / "loadorder.txt", "".join(p + "\n" for p in plugins))
    write_json(ctx.profile_dir / ".modops-minimal-profile.json",
               {"schema": "modops.minimal-profile.v1", "profile": ctx.profile})
    repair_active_masters(ctx)
    print(f"[sort] {len(available)} mods ({len(enabled_names)} active), {len(plugins)} plugins")
    return available, plugins


def needs_pandora(entries):
    return any("pandora" in e["name"].lower() for e in entries)


def run_mo2_generator(ctx: Context, exe: Path, arguments: list[str], label: str,
                      done_file: Path | None = None):
    """Run a generator through MO2. When done_file is given, the generator
    leaves a completion dialog open: once done_file exists and stops growing,
    close the generator so MO2 returns without an owner click."""
    command_args = subprocess.list2cmdline(arguments)
    cmd = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile,
           "run", "--arguments", command_args, str(exe)]
    print(f"[generate] {label} via MO2 run")
    if done_file is None:
        result = subprocess.run(cmd, cwd=ctx.mo2, timeout=1200, check=False)
        if result.returncode:
            raise ModopsError(f"{label} via MO2 failed: {result.returncode}")
        return
    proc = subprocess.Popen(cmd, cwd=ctx.mo2)
    deadline, last, stable = time.monotonic() + 1200, None, 0
    while proc.poll() is None:
        if time.monotonic() > deadline:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
            proc.wait(timeout=60)
            raise ModopsError(f"{label} timed out")
        # Signature of the whole output folder, so nothing is still being written.
        size = (sum(f.stat().st_size for f in done_file.parent.rglob("*") if f.is_file())
                if done_file.is_file() else None)
        stable = stable + 1 if size is not None and size == last else 0
        last = size
        if stable >= 5:  # 10 s without change: output written, dialog waiting
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
            proc.wait(timeout=60)
            print(f"[generate] {label} finished; closed its completion dialog")
            return
        time.sleep(2)
    if proc.returncode:
        raise ModopsError(f"{label} via MO2 failed: {proc.returncode}")


def find_pgpatcher(ctx: Context):
    configured = os.environ.get("MODOPS_PGPATCHER_EXE")
    if configured and Path(configured).is_file():
        return Path(configured)
    mods = ctx.mo2 / "mods"
    if mods.is_dir():
        # Newest versioned folder first; an older one may remain until prune.
        for folder in sorted(mods.glob("PGPatcher*"), reverse=True):
            for exe in folder.rglob("PGPatcher.exe"):
                return exe
    return None


def carry_pgpatcher_settings(ctx: Context, exe: Path):
    """PGPatcher keeps its settings beside the exe; a fresh version without
    them opens the first-run dialog and --autostart stops. Reuse the last
    known settings, and keep a copy that survives prune."""
    target = exe.parent / "cfg" / "settings.json"
    saved = ctx.mo2 / "modops" / "pgpatcher-settings.json"
    if not target.is_file():
        sources = [p for p in (ctx.mo2 / "mods").glob("PGPatcher*/**/cfg/settings.json") if p != target]
        source = max(sources, key=lambda p: p.stat().st_mtime) if sources else saved
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            print(f"[generate] PGPatcher settings carried over from {source}")
    if target.is_file():
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, saved)


LOD_OUTPUT = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")


@contextlib.contextmanager
def lod_outputs_disabled(ctx: Context):
    """PGPatcher refuses to run while DynDOLOD/TexGen/xLODGen outputs are
    active; hide those mods and their plugins, then restore both lists."""
    modlist, plugins = ctx.profile_dir / "modlist.txt", ctx.profile_dir / "plugins.txt"
    saved = {p: p.read_bytes() for p in (modlist, plugins) if p.is_file()}
    hidden = []
    if modlist in saved:
        lines = saved[modlist].decode("utf-8-sig").splitlines()
        out = []
        for line in lines:
            if line[:1] == "+" and LOD_OUTPUT.match(line[1:]):
                hidden.append(line[1:])
                line = "-" + line[1:]
            out.append(line)
        write_text(modlist, "\n".join(out) + "\n")
    if hidden and plugins in saved:
        names = {f.name.casefold() for m in hidden for f in (ctx.mo2 / "mods" / m).glob("*.es[pml]")}
        lines = saved[plugins].decode("utf-8-sig").splitlines()
        write_text(plugins, "\n".join(l[1:] if l[:1] == "*" and l[1:].casefold() in names else l
                                      for l in lines) + "\n")
    if hidden:
        print("[generate] LOD outputs hidden for PGPatcher: " + ", ".join(hidden))
    try:
        yield
    finally:
        for path, data in saved.items():
            path.write_bytes(data)


def generate(ctx: Context, entries):
    # Stable across the first generation creating its own output directories.
    manifest = [(e["name"], installed_meta(ctx, e).get("sha256") or e.get("version") or "")
                for e in entries]
    plan_hash = hashlib.sha256(json.dumps(manifest, ensure_ascii=False).encode("utf-8")).hexdigest()
    modlist = ctx.profile_dir / "modlist.txt"
    ordered_mods = ([line for line in modlist.read_text(encoding="utf-8-sig").splitlines()
                     if line.startswith(("+", "-"))] if modlist.is_file() else [])

    def input_fingerprint(tool):
        data = {"modlist": ordered_mods, "tool": tool}
        return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    pandora_inputs = input_fingerprint({"tag": PANDORA_TAG})
    touched = False
    if needs_pandora(entries):
        output = ctx.mo2 / "mods" / "Pandora Output"
        output.mkdir(parents=True, exist_ok=True)
        state = output / ".modops-generate.json"
        if (state.is_file() and load_json(state).get("modlist_sha256") == plan_hash
                and load_json(state).get("input_fingerprint") == pandora_inputs
                and load_json(state).get("pandora_tag") == PANDORA_TAG):
            print("[generate] Pandora output already current")
        else:
            exe = ctx.pandora or ensure_pandora(ctx)
            run_mo2_generator(ctx, exe, ["--auto_run", "--auto_close", "-o", str(output)], "Pandora")
            write_json(state, {"modlist_sha256": plan_hash, "pandora_tag": PANDORA_TAG,
                               "input_fingerprint": pandora_inputs})
            touched = True
    else:
        print("[generate] no Pandora target; skip")
    pg_needed = any("pgpatcher output" in e["name"].casefold()
                    for e in entries if e.get("enabled", True))
    if pg_needed:
        output = ctx.mo2 / "mods" / "PGPatcher Output"
        state = output / ".modops-generate.json"
        exe = find_pgpatcher(ctx)
        pg_tools = [(e["name"], e.get("version"), e.get("tag")) for e in entries
                    if "pgpatcher" in e["name"].casefold() and e.get("kind") != "generated"]
        receipt = load_json(state) if state.is_file() else {}
        exe_hash = sha256(exe) if exe else receipt.get("exe_sha256")
        pg_inputs = input_fingerprint({"versions": pg_tools, "exe_sha256": exe_hash})
        # Receipts from before LOD outputs were hidden may record a run that
        # PGPatcher aborted; only trust receipts written with lod_hidden.
        if (exe_hash and state.is_file()
                and receipt.get("modlist_sha256") == plan_hash
                and receipt.get("input_fingerprint") == pg_inputs
                and receipt.get("lod_hidden") and (output / "PGPatcher.esp").is_file()):
            if exe is None:
                print("[generate] retaining current PGPatcher output; executable not configured")
            else:
                print("[generate] PGPatcher output already current")
        else:
            if exe is None:
                raise ModopsError("PGPatcher output is not current: install PGPatcher or set MODOPS_PGPATCHER_EXE")
            else:
                carry_pgpatcher_settings(ctx, exe)
                previous = output.with_name(output.name + ".modops-prev")
                if previous.exists():
                    shutil.rmtree(previous)
                had_output = output.is_dir()
                if had_output:
                    output.rename(previous)
                output.mkdir(parents=True, exist_ok=True)
                try:
                    with lod_outputs_disabled(ctx):
                        run_mo2_generator(ctx, exe, ["--autostart"], "PGPatcher",
                                          done_file=output / "PGPatcher.esp")
                    if not (output / "PGPatcher.esp").is_file():
                        raise ModopsError("PGPatcher finished without PGPatcher.esp; it likely stopped on an error dialog")
                    write_json(state, {"modlist_sha256": plan_hash, "generator": "PGPatcher",
                                       "input_fingerprint": pg_inputs, "exe_sha256": exe_hash,
                                       "lod_hidden": True})
                except Exception:
                    shutil.rmtree(output)
                    if had_output:
                        previous.rename(output)
                    raise
                if had_output:
                    shutil.rmtree(previous)
                touched = True
    missing_prebuilt = [e["name"] for e in entries
                        if e.get("kind") == "generated"
                        and not any(x in e["name"].casefold() for x in ("pandora", "pgpatcher"))
                        and not (ctx.mo2 / "mods" / e["name"]).is_dir()]
    if missing_prebuilt:
        print("[generate] prebuilt external outputs not present: " + ", ".join(missing_prebuilt))
    if touched:
        # Outputs may have been created after the initial profile generation.
        write_profile(ctx, entries)
    return touched


def localize(ctx: Context, entries):
    """Activate existing zh-TW/font overlay mods in the plan (MO2 VFS manages their files)."""
    chosen = [e for e in entries if e.get("kind") == "translation"]
    missing = [e["name"] for e in chosen if not (ctx.mo2 / "mods" / e["name"]).is_dir()]
    if missing:
        print(f"[localize] {len(missing)} owner-supplied zh-TW overlays absent (not fabricated)")
    else:
        print(f"[localize] {len(chosen)} zh-TW overlays included in MO2 profile")
    # When the catalogue contains explicit translation files, stage the file unchanged.
    for e in chosen:
        for row in e.get("localization_files", []):
            source = Path(row["source"])
            base = ctx.mo2 / "mods" / e["name"]
            destination = safe_target(base, row["destination"])
            if not source.is_file():
                raise ModopsError("missing localization file: " + str(source))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    return len(chosen) - len(missing)


def newest_crash(ctx: Context):
    roots = [ctx.ini / "SKSE", ctx.mo2 / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    matches = [p for root in roots if root.is_dir() for p in root.rglob("crash-*.log")]
    if not matches:
        return "no crash log found"
    latest = max(matches, key=lambda p: p.stat().st_mtime)
    lines = latest.read_text(encoding="utf-8", errors="replace").splitlines()
    suspect = next((line.strip()[:220] for line in lines[:220]
                    if re.search(r"(?i)\.dll|\.exe", line)
                    and not re.search(r"(?i)ntdll\.dll|kernel32\.dll|skyrimse\.exe", line)), None)
    return f"{latest}: {suspect or (lines[0][:150] if lines else 'empty')}"


def skyrim_running():
    if os.name != "nt":
        return False
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SkyrimSE.exe", "/NH"],
                            capture_output=True, text=True, timeout=15)
    return "skyrimse.exe" in result.stdout.lower()


def launch(ctx: Context, timeout=180, keep_open=False):
    """Boot check of the final profile. The game is closed after it boots
    unless keep_open (owner 2026-11-09: close the game after testing)."""
    from modops_stability import skyrim_pids, skyrim_dll_dialog, stop_owned_skyrim
    # The soak's QA session was just force-stopped; give it time to exit.
    for _ in range(15):
        if not (skyrim_running() or skyrim_pids()):
            break
        time.sleep(2)
    else:
        raise ModopsError("[launch] SkyrimSE.exe already running; refusing second launch")
    backup_saves(ctx)  # mandatory immediately before EVERY launch
    cmd = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    print("[launch] " + subprocess.list2cmdline(cmd))
    mo2 = subprocess.Popen(cmd, cwd=ctx.mo2)
    deadline = time.monotonic() + timeout
    started = set()
    while time.monotonic() < deadline:
        started = skyrim_pids()
        if started:
            break
        time.sleep(2)
    if not started:
        raise ModopsError("[launch] SkyrimSE.exe not observed; crash: " + newest_crash(ctx))
    boot_deadline = time.monotonic() + 60
    while time.monotonic() < boot_deadline:
        dialog = skyrim_dll_dialog()
        if dialog:
            raise ModopsError(f"[launch] DLL dialog: {dialog}")
        if not (skyrim_pids() & started):
            raise ModopsError("[launch] SkyrimSE.exe exited during 60 s boot check: " + newest_crash(ctx))
        time.sleep(2)
    print("[launch] BOOTED")
    if not keep_open:
        stop_owned_skyrim(set())  # launch refuses to start while any Skyrim runs
        try:
            mo2.wait(timeout=30)
        except subprocess.TimeoutExpired:
            mo2.terminate()
        print("[launch] game closed after the boot check (--play keeps it open)")
    return True


def installed_versions(ctx: Context, entries):
    return {e["name"]: (installed_meta(ctx, e).get("version") or e.get("version", ""))
            for e in entries}


def detect_updates(ctx: Context, entries, *, nexus_lookup=None, github_lookup=None):
    nexus_lookup = nexus_lookup or nexus_files
    github_lookup = github_lookup or github_latest
    rows = []
    versions = installed_versions(ctx, entries)
    for e in entries:
        kind = e.get("kind")
        try:
            if kind == "nexus" and e.get("modid"):
                candidates = nexus_lookup(int(e["modid"]))
                # Restrict to the same file line when the file title is recorded.
                title = e.get("file_name")
                current = versions[e["name"]]
                options = [f for f in candidates if f.get("category") in ("MAIN", "UPDATE", 1, 4)
                           or str(f.get("category", "")).lower() in ("main", "update")]
                if title:
                    matching = [f for f in options if str(f.get("name", "")).casefold().startswith(title.casefold())]
                    if matching:
                        options = matching
                options = [f for f in options if version_newer(f.get("version", ""), current)]
                if options:
                    best = max(options, key=lambda x: runtime_tuple(x.get("version")))
                    rows.append({"name": e["name"], "source": "nexus", "installed": current,
                                 "available": best["version"], "modid": e["modid"],
                                 "fileid": int(best["fileId"]), "entry": e})
            elif kind == "github" and e.get("repo"):
                latest = github_lookup(e["repo"])
                if version_newer(latest, versions[e["name"]]):
                    rows.append({"name": e["name"], "source": "github",
                                 "installed": versions[e["name"]], "available": latest,
                                 "tag": latest, "entry": e})
        except (ModopsError, KeyError, TypeError, ValueError) as exc:
            print(f"[update] {e['name']}: metadata unavailable ({type(exc).__name__})")
    # Tools: report the available versions without auto-changing the pinned executable.
    for label, repo, installed in [
        ("7-Zip", "ip7z/7zip", SEVEN_ZIP["version"]),
        ("Pandora", PANDORA_REPO, PANDORA_TAG),
        ("MO2", "ModOrganizer2/modorganizer", "installed"),
        ("SKSE", "ianpatt/skse64", "2.3.1"),
    ]:
        try:
            latest = github_lookup(repo)
            rows.append({"name": label, "source": "tool", "installed": installed,
                         "available": latest, "update": version_newer(latest, installed)})
        except (ModopsError, TypeError) as exc:
            rows.append({"name": label, "source": "tool", "installed": installed, "available": "unknown"})
    # Address Library is a Nexus entry, included in the per-mod loop above.
    return rows


def require_owned_profile(ctx: Context):
    marker = ctx.profile_dir / ".modops-minimal-profile.json"
    if ctx.profile_dir.exists():
        if not marker.is_file() or load_json(marker) != {
                "schema": "modops.minimal-profile.v1", "profile": ctx.profile}:
            raise ModopsError("existing MO2 profile is not a minimal-owned profile; choose a new --profile")
    if not ctx.dry:
        # Every profile-writing command passes here: a hard-killed in-world QA run leaves its modlist.txt,
        # plugins.txt and ini overrides behind, and nothing may build on or later undo them.
        import modops_worldqa
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)



# ------------------------------- conflicts and catalogue patches

SYNTHESIS_RELEASE = "0.36.6"
SYNTHESIS_REPO = "Mutagen-Modding/Synthesis"


def patch_entries(ctx: Context, installed):
    """Select only declared compatibility patches whose every prerequisite exists."""
    catalog = load_json(ctx.catalogue)
    rules = catalog.get("patches", [])
    if not isinstance(rules, list):
        raise ModopsError("catalogue patches must be a list")
    installed = {str(n).casefold() for n in installed}
    chosen, skipped = [], []
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise ModopsError("patch entry must be an object")
        requires = rule.get("requires-all", rule.get("requires_all"))
        if not isinstance(requires, list) or len(requires) < 2 or not all(isinstance(x, str) and x for x in requires):
            raise ModopsError(f"patch rule {i}: requires-all must name two or more mods")
        patch = rule.get("patch", rule.get("source"))
        if not isinstance(patch, dict):
            raise ModopsError(f"patch rule {i}: missing patch archive source")
        row = dict(patch)
        row["name"] = simple_name(row.get("name"))
        row["kind"] = row.get("kind", row.get("source"))
        row.setdefault("enabled", True)
        row.setdefault("priority", 99999 + i)
        follows = row.get("after", [])
        if not isinstance(follows, list) or not all(isinstance(x, str) for x in follows):
            raise ModopsError(f"{row['name']}: patch after must be an array of mod names")
        row["after"] = list(dict.fromkeys([*requires, *follows]))
        row.setdefault("plugins", [])
        if row["kind"] not in ("nexus", "github", "https", "direct"):
            raise ModopsError(f"{row['name']}: patch needs Nexus, GitHub or verified HTTPS archive")
        if row["kind"] in ("https", "direct") and not row.get("sha256"):
            raise ModopsError(f"{row['name']}: missing pinned patch SHA256")
        if set(x.casefold() for x in requires) <= installed:
            chosen.append(row)
        else:
            skipped.append({"name": row["name"], "requires_all": requires, "reason": "PREREQUISITE_MISSING"})
    if len(set(p["name"].casefold() for p in chosen)) != len(chosen):
        raise ModopsError("duplicate selected patch names")
    return chosen, skipped


def synthesis_cli(ctx: Context):
    """Obtain verified CLI from the pinned official GitHub release if shipped.

    Upstream 0.36.6 publishes GUI-only Synthesis.zip; an owner-built CLI from
    the same release source can be provided via MODOPS_SYNTHESIS_CLI.
    """
    override = os.environ.get("MODOPS_SYNTHESIS_CLI")
    if override:
        cli = Path(override)
        if not cli.is_file():
            raise ModopsError("MODOPS_SYNTHESIS_CLI does not point to an existing CLI executable")
        return cli
    out = ctx.tools / "synthesis"
    for name in ("Synthesis.CLI.exe", "Synthesis.Bethesda.CLI.exe"):
        for cli in out.rglob(name) if out.is_dir() else ():
            return cli
    release = request_json(f"{GITHUB_API}/repos/{SYNTHESIS_REPO}/releases/tags/{SYNTHESIS_RELEASE}")
    assets = [a for a in release.get("assets", []) if
              re.search(r"(?i)(?:Synthesis(?:\.Bethesda)?[._-]?CLI).*\.(?:exe|zip|7z)$",
                        a.get("name", ""))]
    if len(assets) != 1:
        raise ModopsError(
            f"GitHub Synthesis {SYNTHESIS_RELEASE} release has no unique CLI asset "
            "(current upstream release ships GUI only). Build the CLI from "
            "official release source with .NET SDK and set MODOPS_SYNTHESIS_CLI.")
    asset = assets[0]
    url, digest = asset.get("browser_download_url", ""), asset.get("digest", "")
    if not url.startswith(f"https://github.com/{SYNTHESIS_REPO}/releases/download/{SYNTHESIS_RELEASE}/"):
        raise ModopsError("Synthesis CLI asset is not hosted at the pinned official GitHub release")
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise ModopsError("Synthesis CLI GitHub asset has no publisher SHA256")
    name = simple_name(asset["name"])
    archive = ctx.tools / "downloads" / name
    download_verified(url, archive, digest.split(":", 1)[1])
    out.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".exe":
        cli = out / name
        if not cli.exists():
            shutil.copy2(archive, cli)
        check_hash(cli, digest.split(":", 1)[1])
        return cli
    extract(archive, out, ctx.seven_zip)
    for name in ("Synthesis.CLI.exe", "Synthesis.Bethesda.CLI.exe"):
        for cli in out.rglob(name):
            return cli
    raise ModopsError("verified Synthesis release asset contains no CLI executable")


def dotnet_check(required_major=10, runner=None):
    """Check runtime AND SDK needed by Synthesis CLI and its compiled patchers."""
    runner = runner or subprocess.run
    observed = {}
    for option in ("--list-sdks", "--list-runtimes"):
        try:
            proc = runner(["dotnet", option], capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ModopsError("Synthesis requires the .NET SDK and runtime: " + type(exc).__name__) from exc
        if proc.returncode:
            raise ModopsError("dotnet " + option + " failed")
        observed[option] = proc.stdout
    sdks = [int(m.group(1)) for m in re.finditer(r"(?m)^\s*(\d+)\.", observed["--list-sdks"])]
    runtimes = [int(m.group(1)) for m in re.finditer(
        r"(?m)^Microsoft\.NETCore\.App\s+(\d+)\.", observed["--list-runtimes"])]
    if required_major not in sdks or required_major not in runtimes:
        raise ModopsError(f"Synthesis requires .NET {required_major} SDK and Microsoft.NETCore.App {required_major} runtime")
    return {"sdk": required_major, "runtime": required_major}


def run_synthesis(ctx: Context, config):
    if not isinstance(config, dict) or not config.get("enabled", False):
        return {"status": "NOT_CONFIGURED"}
    path = Path(config.get("pipeline", ""))
    if not path.is_absolute():
        path = ROOT / path
    if not path.is_file():
        raise ModopsError(f"Synthesis PipelineSettings.json missing: {path}")
    output_name = simple_name(config.get("output_mod", "Synthesis Output"))
    cli = synthesis_cli(ctx)
    dotnet_check(int(config.get("dotnet_major", 10)))
    output = ctx.mo2 / "mods" / output_name
    output.mkdir(parents=True, exist_ok=True)
    args = ["run-pipeline", "--OutputDirectory", str(output),
            "--PipelineSettingsPath", str(path),
            "--ProfileIdentifier", str(config.get("profile_identifier") or ctx.profile),
            "--LoadOrderFilePath", str(ctx.profile_dir / "plugins.txt")]
    run_mo2_generator(ctx, cli, args, "Synthesis")
    produced = [x.name for x in output.glob("*.esp")]
    if not produced:
        raise ModopsError("Synthesis pipeline returned without producing an ESP output")
    return {"status": "GENERATED", "output_mod": output_name,
            "plugins": produced, "release": SYNTHESIS_RELEASE}


def build_identity():
    """Commit and worktree state, so a run log binds to one revision."""
    def git(*cmd):
        try:
            done = subprocess.run(["git", "-C", str(ROOT), *cmd], capture_output=True,
                                  text=True, timeout=20)
            return done.stdout.strip() if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    head = git("rev-parse", "HEAD")
    if head is None:
        return "commit unknown (no git)"
    dirty = git("status", "--porcelain", "--untracked-files=no")
    return f"commit {head}" + (" dirty" if dirty else " clean")


def xedit_executable(ctx: Context):
    explicit = os.environ.get("MODOPS_XEDIT_EXE")
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    candidates = [ctx.tools / "xEdit" / "SSEEdit.exe", ctx.mo2 / "tools" / "SSEEdit.exe"]
    # Versioned installs such as MO2/tools/xEdit-4.1.5f/SSEEdit64.exe, newest name last.
    for base in (ctx.tools, ctx.mo2 / "tools"):
        if base.is_dir():
            for folder in sorted(base.glob("xEdit*"), reverse=True):
                candidates += [folder / "SSEEdit64.exe", folder / "SSEEdit.exe"]
    for path in candidates:
        if path.is_file():
            return path
    return None


def run_quick_auto_clean(ctx: Context, dirty, active):
    """Use xEdit only for explicitly declared dirty, non-vanilla MO2 plugins."""
    from modops_conflicts import plugin_paths
    paths = plugin_paths(ctx.mo2, ctx.game, active)
    exe = xedit_executable(ctx)
    outcome = []
    for plugin in dirty:
        if not isinstance(plugin, str) or not plugin.lower().endswith((".esp", ".esm", ".esl")):
            raise ModopsError("dirty_plugins must name ESP/ESM/ESL files")
        target = paths.get(plugin.casefold())
        if not target or not target["provider"]:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "NOT_AN_INSTALLED_MO2_PLUGIN"})
        elif exe is None:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "XEDIT_NOT_INSTALLED"})
        elif ctx.game is None or not (ctx.ini / "Skyrim.ini").is_file():
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "GAME_DATA_OR_INI_NOT_CONFIGURED"})
        else:
            args = ["-quickautoclean", "-autoexit", "-D:" + str(ctx.game / "Data"),
                    "-I:" + str(ctx.ini / "Skyrim.ini"), plugin]
            run_mo2_generator(ctx, exe, args, "xEdit Quick Auto Clean")
            outcome.append({"plugin": plugin, "status": "RAN"})
    return outcome


def reapply_priority(ctx: Context, all_entries, fix):
    """Apply low-to-high rules and write the resulting highest-first file."""
    from modops_conflicts import profile_mods, priority_order
    present = profile_mods(ctx.profile_dir)
    original = [name for name, _ in present]
    low_first, skipped = priority_order(reversed(original), all_entries)
    ordered = list(reversed(low_first))
    changed = original != ordered
    if fix and changed:
        states = {name.casefold(): enabled for name, enabled in present}
        contents = "# Generated by Skyrim-ModOps Minimal" + chr(10) + "".join(
            ("+" if states[name.casefold()] else "-") + name + chr(10) for name in ordered)
        write_text(ctx.profile_dir / "modlist.txt", contents)
    return changed, skipped


def conflicts_report(ctx: Context, entries, *, fixed, patches=None, skipped_patches=None, generators=None):
    from modops_conflicts import ordered_mods, scan_files, scan_plugins, priority_order
    catalog = load_json(ctx.catalogue)
    active = ordered_mods(ctx.profile_dir)
    file_overrides = scan_files(ctx.mo2 / "mods", active, catalog.get("file_winners", {}))
    plugin_result = scan_plugins(ctx.mo2, ctx.game, ctx.profile_dir, active)
    proposed, skipped_priority = priority_order(active, entries)
    return {
        "schema": "modops.minimal-conflicts.v1", "profile": ctx.profile,
        "generated_at": now(), "fixed": bool(fixed), "mod_order": active,
        "proposed_mod_order": proposed, "skipped_priority": skipped_priority,
        "file_overrides": file_overrides,
        "unexpected_file_wins": sum(bool(x["unexpected"]) for x in file_overrides),
        "plugin_issues": plugin_result["issues"],
        "record_conflicts": plugin_result["record_conflicts"],
        "record_counts": plugin_result["record_counts"],
        "selected_patches": [p["name"] for p in patches or []],
        "skipped_patches": skipped_patches or [],
        "generators": generators or {},
    }


def run_conflicts(ctx: Context, entries, *, fix=False, wait_seconds=None):
    """Report-only by default; --fix snapshots, applies patches, order and generators."""
    from modops_conflicts import ordered_mods, plugin_paths
    profile = ctx.profile_dir
    if not profile.is_dir() or not (profile / "modlist.txt").is_file():
        raise ModopsError("MO2 profile/modlist not found")
    installed = [e["name"] for e in entries if (ctx.mo2 / "mods" / e["name"]).is_dir()]
    patches, skipped = patch_entries(ctx, installed)
    all_entries = list(entries)
    existing = {e["name"].casefold() for e in entries}
    all_entries.extend(p for p in patches if p["name"].casefold() not in existing)
    if not fix:
        report = conflicts_report(ctx, all_entries, fixed=False, patches=patches,
                                  skipped_patches=skipped)
        write_json(profile / "modops-conflicts.json", report)
        print(f"[conflicts] {len(report['file_overrides'])} file overrides, "
              f"{len(report['record_conflicts'])} record conflicts (report only)")
        return all_entries, report

    require_owned_profile(ctx)
    raw = load_json(ctx.catalogue)
    dirty = raw.get("dirty_plugins", [])
    if not isinstance(dirty, list):
        raise ModopsError("catalogue dirty_plugins must be a list")
    loot_file = ctx.profile_dir / "modops-loot.json"
    if loot_file.is_file():
        try:
            loot_dirties = load_json(loot_file).get("dirty_plugins", [])
            if isinstance(loot_dirties,list):
                dirty = list(dict.fromkeys([*dirty,*loot_dirties]))
        except (OSError,ValueError):
            pass
    active = ordered_mods(profile)
    locations = plugin_paths(ctx.mo2, ctx.game, active)
    touched = [p["name"] for p in patches if not (ctx.mo2 / "mods" / p["name"]).is_dir()]
    for name in dirty:
        provider = locations.get(str(name).casefold(), {}).get("provider")
        if provider:
            touched.append(provider)
    synthesis_config = raw.get("synthesis", {})
    if isinstance(synthesis_config, dict) and synthesis_config.get("enabled", False):
        touched.append(simple_name(synthesis_config.get("output_mod", "Synthesis Output")))
    snap = snapshot(ctx, mods=sorted(set(touched)))
    try:
        missing = [p for p in patches if not (ctx.mo2 / "mods" / p["name"]).is_dir()]
        if missing:
            verified = acquire(ctx, missing, wait_seconds=wait_seconds)
            for row in missing:
                install_one(ctx, row, verified[row["name"]])
            write_profile(ctx, all_entries)
        changed, skipped_priority = reapply_priority(ctx, all_entries, fix=True)
        output = {"priority_reordered": changed}
        output["synthesis"] = run_synthesis(ctx, synthesis_config)
        active = ordered_mods(profile)
        output["xedit"] = run_quick_auto_clean(ctx, dirty, active)
        if output["synthesis"].get("status") == "GENERATED":
            generated = output["synthesis"]
            name = generated["output_mod"]
            if name.casefold() not in {e["name"].casefold() for e in all_entries}:
                all_entries.append({"name": name, "kind": "generated", "priority": 999999,
                                    "enabled": True, "plugins": generated["plugins"],
                                    "after": [e["name"] for e in entries]})
            write_profile(ctx, all_entries)
            reapply_priority(ctx, all_entries, fix=True)
        report = conflicts_report(ctx, all_entries, fixed=True, patches=patches,
                                  skipped_patches=skipped, generators=output)
        write_json(profile / "modops-conflicts.json", report)
        print(f"[conflicts] {len(report['file_overrides'])} file overrides, "
              f"{len(report['record_conflicts'])} record conflicts; "
              f"{len(patches)} selected catalogue patches")
        return all_entries, report
    except Exception:
        restore(snap)
        raise


def run_conflicts_command(args):
    ctx = Context(args)
    entries = read_catalogue(ctx)
    run_conflicts(ctx, entries, fix=args.fix, wait_seconds=args.wait_seconds)
    return 0


def ensure_engine_part2(ctx):
    """Author-supplied Engine Fixes preloader, hash checked and root-only staged."""
    if ctx.game and (ctx.game / "d3dx9_42.dll").is_file():
        return False
    archive = os.environ.get("MODOPS_ENGINE_PART2_ARCHIVE")
    if not archive:
        print("[baseline] Engine Fixes Part 2 preloader absent; supply MODOPS_ENGINE_PART2_ARCHIVE and SHA256")
        return False
    source=Path(archive)
    check_hash(source,os.environ.get("MODOPS_ENGINE_PART2_SHA256",""))
    with staging_dir(ctx.game, ".modops-engine-part2-") as out:
        extract(source,out,ctx.seven_zip)
        matches=list(out.rglob("d3dx9_42.dll"))
        if len(matches)!=1:
            raise ModopsError("Engine Fixes Part 2 archive must contain exactly one d3dx9_42.dll")
        shutil.copy2(matches[0],ctx.game/"d3dx9_42.dll")
    print("[baseline] installed verified Engine Fixes preloader in game root")
    return True


def run_scale_command(args):
    from modops_stability import (
        baseline_status,capacity,tune,skse_scan,loot_sort,soak,
        hardware_report,disk_preflight,grass_precache)
    ctx=Context(args)
    command=args.command
    if command in ("capacity","tune","skse-scan","compat","loot","soak","grass","baseline") and not ctx.profile_dir.is_dir():
        raise ModopsError("MO2 profile does not exist")
    if command in ("tune","soak") or (command in ("capacity","skse-scan","compat") and args.fix):
        require_owned_profile(ctx)
    if command=="loot":  # loot writes the profile but is not gated on the owned-profile marker
        import modops_worldqa
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    if command=="compat":
        from modops_compat import compat, summary
        result=compat(ctx,fix=args.fix)
        print(summary(result))
        for row in result["mods"]:
            if row["verdict"]=="DOES_NOT_FIT":
                print(f"  DOES_NOT_FIT: {row['name']}: {row['reason']}")
        if args.fix:
            print("[compat] quarantined: "+(", ".join(result["disabled"]) or "none"))
        if result.get("report_write_errors"):
            return 1
        print(f"[compat] reports: {ctx.profile_dir/'modops-compat.json'}; {ctx.profile_dir/'modops-compat.md'}")
        return 0
    if command=="capacity":
        result=capacity(ctx,fix=args.fix)
    elif command=="tune":
        result=tune(ctx,fps=args.fps,vrr=args.vrr,dry_run=args.dry_run)
    elif command=="skse-scan":
        result=skse_scan(ctx,fix=args.fix)
    elif command=="loot":
        result=loot_sort(ctx,provision=not args.no_provision)
        write_json(ctx.profile_dir/"modops-loot.json",result)
    elif command=="soak":
        result=soak(ctx,minutes=args.minutes,qa_save=args.qa_save)
    elif command=="grass":
        result=grass_precache(ctx,execute=args.execute)
    elif command=="baseline":
        result=baseline_status(ctx,read_catalogue(ctx))
    elif command=="preflight":
        result={"hardware":hardware_report(ctx),
                "disk":disk_preflight(ctx,read_catalogue(ctx))}
    else:
        raise ModopsError("unknown stability command")
    print(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    if command=="capacity" and result.get("over_capacity"):
        return 1
    if command=="baseline" and not result["ready"]:
        return 1
    if command=="soak" and result.get("status")!="PASS":
        return 1
    return 0


def run_go(args):
    from modops_stability import (
        baseline_status, capacity, tune, skse_scan, loot_sort,
        grass_precache, soak, hardware_report, disk_preflight,
        _sync_active_plugins_after_isolation)
    ctx = Context(args)
    entries = read_catalogue(ctx)
    print("[build] " + build_identity())
    if ctx.dry:
        print(f"DRY-RUN: {len(entries)} enabled entries for Skyrim {RUNTIME}; nothing written")
        for index,phase in enumerate(STEPS,1):
            print(f"{index}. {phase}")
        kinds={}
        for e in entries:
            kinds[e.get("kind","?")]=kinds.get(e.get("kind","?"),0)+1
        print("Sources:",json.dumps(kinds,sort_keys=True))
        print("Nexus is manual-click only; no website download automation")
        return 0

    require_owned_profile(ctx)
    require_job_breakaway()
    print("[tools] verify game 1.7.104, prepare pinned 7-Zip/Pandora")
    ctx.validate_live()
    import modops_worldqa
    observed=file_version(ctx.game/"SkyrimSE.exe")
    if not (observed==RUNTIME or observed.startswith(RUNTIME+".")):
        raise ModopsError(f"game runtime {observed} is not {RUNTIME}")
    ctx.seven_zip=ensure_7zip(ctx)
    if needs_pandora(entries):
        ctx.pandora=ensure_pandora(ctx)
    print(f"[plan] {len(entries)} selected catalogue entries")
    hardware=hardware_report(ctx)
    disk=disk_preflight(ctx,entries)
    if disk["warnings"]:
        print("[disk-preflight] "+"; ".join(disk["warnings"]))
    print_incomplete_payload(payload_report(ctx, entries))
    print("[acquire] verified direct HTTPS/GitHub; manual Nexus HTML")
    incoming=acquire(ctx,entries,wait_seconds=args.wait_seconds)
    to_install=[e for e in entries if e["name"] in incoming]
    root_files=check_skse_sources(ctx)
    root_files=sorted(set(root_files+[p.name for p in ctx.game.glob("skse64_*.dll")]
                          + ["skse64_loader.exe","d3dx9_42.dll"]))
    touched=[e["name"] for e in to_install]
    if os.environ.get("MODOPS_SKSE_ARCHIVE"):
        touched.append("SKSE Scripts")
    snap=snapshot(ctx,mods=touched,game_files=root_files)
    tuning = None
    try:
        print("[install] batch archive imports into original MO2/new owned profile")
        (ctx.mo2/"mods").mkdir(parents=True,exist_ok=True)
        ensure_skse(ctx)
        ensure_engine_part2(ctx)
        for e in to_install:
            install_one(ctx,e,incoming[e["name"]],
                        replace=(ctx.mo2/"mods"/e["name"]).is_dir())
        payload = payload_report(ctx, entries, (e["name"] for e in to_install))
        print_incomplete_payload([row for row in payload if row.get("reason")])
        repair_mod_acls(ctx)
        print("[sort] deterministic fallback order")
        write_profile(ctx,entries)
        print("[capacity] 254 full / 4096 light; flag only safe ESPs")
        cap=capacity(ctx,fix=True)
        write_json(ctx.profile_dir/"modops-capacity.json",cap)
        if cap["over_capacity"]:
            raise ModopsError("plugin capacity exceeded; see modops-capacity.json")
        print("[tune] EngineFixes, Display Tweaks, local profile INIs")
        tuning=tune(ctx,fps=load_json(ctx.catalogue).get("scale",{}).get("frame_limit","auto"))
        # Header evidence is advisory; only a current matching-runtime log can
        # establish that a winning DLL was loaded or rejected.
        print("[skse-scan] report SKSE DLL header and latest-launch evidence")
        core=[x["name"] for x in load_json(ctx.catalogue).get("stability_baseline",[])]
        dlls=skse_scan(ctx,fix=False,exempt_mods=core)
        if dlls.get("would_disable"):
            print(f"[skse-scan] {len(dlls['would_disable'])} mods rejected in the latest matching-runtime log")
        write_json(ctx.profile_dir/"modops-skse-scan.json",dlls)
        _sync_active_plugins_after_isolation(ctx)
        print("[loot] LOOT 0.29.2 through MO2 (pinned hash)")
        loot=go_loot(ctx,loot_sort)
        write_json(ctx.profile_dir/"modops-loot.json",loot)
        loot_plugins_hash=sha256(ctx.profile_dir/"plugins.txt")
        catalogue=load_json(ctx.catalogue)
        synthesis=catalogue.get("synthesis", {})
        if (catalogue.get("patches") or catalogue.get("dirty_plugins") or
                (isinstance(synthesis, dict) and synthesis.get("enabled"))):
            print("[conflicts] priorities, record diagnostics, known patches and xEdit")
            entries,_=run_conflicts(ctx,entries,fix=True,wait_seconds=args.wait_seconds)
        else:
            print("[conflicts] skipped (no patches, dirty plugins or Synthesis configured)")
        print("[generate] Pandora, PGPatcher, prebuilt LOD outputs")
        generated_changed=generate(ctx,entries)
        if (generated_changed or sha256(ctx.profile_dir/"plugins.txt")!=loot_plugins_hash):
            # Generators or Synthesis may add new plugins; keep LOOT's final order
            # and reapply the same capacity/ABI gates before any launch.
            print("[loot] generated plugins changed; rerun capacity, SKSE gate and LOOT")
            new_cap=capacity(ctx,fix=True)
            write_json(ctx.profile_dir/"modops-capacity.json",new_cap)
            if new_cap["over_capacity"]:
                raise ModopsError("generated plugins exceed the plugin capacity")
            new_dlls=skse_scan(ctx,fix=False,exempt_mods=core)
            write_json(ctx.profile_dir/"modops-skse-scan.json",new_dlls)
            _sync_active_plugins_after_isolation(ctx)
            loot=go_loot(ctx,loot_sort)
            write_json(ctx.profile_dir/"modops-loot.json",loot)
        print("[grass] NGIO precache status (once; existing cache preferred)")
        grass=grass_precache(ctx,execute=False)
        write_json(ctx.profile_dir/"modops-grass-status.json",grass)
        if grass["status"]=="NEEDS_PRECACHE":
            print("[grass] NGIO precache not validated; use documented MO2 Precache Grass helper")
        print("[localize] existing zh-TW and font overlays")
        localize(ctx,entries)
        try:
            from modops_compat import compat, summary
            print(summary(compat(ctx, entries=entries, payload=payload)))
        except Exception as exc:
            print(f"[compat] warning: report failed: {exc}")
    except Exception:
        print("[go] failure; restoring tune and pre-install snapshots")
        try:
            if tuning and tuning.get("snapshot"):
                restore(Path(tuning["snapshot"]))
        finally:
            restore(snap)
        raise
    scale = load_json(ctx.catalogue).get("scale", {})
    if scale.get("grass_precache", False) and grass["status"] == "NEEDS_PRECACHE":
        print("[grass] invoking documented unattended grass precache helper (owner-supplied)")
        try:
            grass = grass_precache(ctx, execute=True,
                      timeout_seconds=int(scale.get("grass_timeout_seconds", 10800)))
        except ValueError as exc:
            # A missing cache only means less grass, never a crash; do not block launch.
            grass = {"status": "SKIPPED", "reason": str(exc)}
        write_json(ctx.profile_dir/"modops-grass-status.json",grass)
    if scale.get("grass_precache", False) and grass["status"] not in (
            "PASS","ALREADY_DONE","PREGENERATED"):
        print("[grass] WARNING: no grass cache yet; grass stays sparse until it is precached "
              "(MO2 Precache Grass or MODOPS_GRASS_PRECACHE_EXE)")
    print("[baseline] every listed stability component must be installed/enabled")
    baseline=baseline_status(ctx,entries)
    write_json(ctx.profile_dir/"modops-baseline.json",baseline)
    if not baseline["ready"]:
        raise ModopsError("stability baseline missing/outdated: "+", ".join(
            x["name"] for x in baseline["blockers"][:12])+
            " (see modops-baseline.json). Installation retained for resumability.")
    if baseline["unverified"]:
        print("[baseline] UNVERIFIED publisher/runtime or installed versions: "+
              ", ".join(baseline["unverified"][:14]))
    repair_active_masters(ctx)
    print(f"[soak] main menu plus alive window, no keyboard, at most {sys.modules['modops_stability'].MAX_LAUNCHES} launches")
    result=soak(ctx,minutes=args.soak_minutes,qa_save=args.qa_save)
    if result["status"] not in ("PASS", "BOOTED"):
        raise ModopsError(f"QA soak did not pass ({result['status']}); see modops-soak.json")
    if result["status"] == "BOOTED":
        print("[soak] BOOTED (console commands not delivered; gameplay not verified)")
    for mod in result.get("dll_dialog_disabled") or []:
        print(f"[soak] WARNING: disabled {mod}; it raised an error dialog at startup")
    # Soak may disable a crash culprit: never launch if it was a required
    # baseline component, even when the prior baseline had passed.
    post_soak=baseline_status(ctx,entries)
    if not post_soak["ready"]:
        write_json(ctx.profile_dir/"modops-baseline.json",post_soak)
        raise ModopsError("QA isolation disabled a mandatory stability component; see modops-baseline.json")
    repair_active_masters(ctx)
    world_status="SKIPPED"
    if not args.no_world_qa:
        print("[world] in-world QA: Riverwood, walk 120 s, idle 60 s (saves backed up and none loaded, engine autosave off)")
        world=modops_worldqa.world_qa(ctx,review=args.world_review)
        world_status=world["status"]
        if world_status=="CRASH":
            raise ModopsError(modops_worldqa.crash_message(world))
        print(f"[world] {world_status} ({world['reason']}; attempts {modops_worldqa.attempt_chain(world)}): "
              "in-world stability "+("verified" if world_status=="PASS" else "not proven")+"; see modops-world.json")
        for item in world.get("advisory") or []:
            print(f"[world] System One advisory ({item['label']}): human review required")
    print("[launch] formal-save backup and MO2/SKSE startup")
    if not launch(ctx,timeout=args.launch_timeout,keep_open=getattr(args,"play",False)):
        return 1
    # Prune only after the final launch booted, so rollback sources survive a
    # failed launch.
    print("[prune] delete mods, archives and old backups the catalogue no longer needs")
    # Archives are the only way to reinstall without new Nexus clicks: drop them only once the soak
    # passed with nothing quarantined and the in-world stage did not crash (UNVERIFIED in-world is allowed).
    prune(ctx,entries,archives=result["status"]=="PASS" and world_status!="CRASH"
          and not result.get("dll_dialog_disabled"))
    return 0


KEEP_BACKUPS = 3


def _rmtree(path: Path):
    def unlock(func, target, _exc):
        os.chmod(target, 0o700)
        func(target)
    shutil.rmtree(path, onerror=unlock)


def prune(ctx: Context, entries, archives=True):
    """Runs only after a passing soak: the kept set is known to boot."""
    import modops_worldqa
    keep = {e["name"].casefold() for e in entries} | {"skse scripts"}
    report = {"schema": "modops.prune.v1", "mods": [], "states": [], "archives": [], "backups": []}
    mods = ctx.mo2 / "mods"
    if mods.is_dir():
        for folder in sorted(mods.iterdir()):
            # QA-only mods (the world-QA entry plugin) are not catalogue entries and are never enabled
            # outside the QA launch; they stay so the next run needs no download.
            if (folder.is_dir() and folder.name.casefold() not in keep
                    and not folder.name.startswith(modops_worldqa.QA_MOD_PREFIX)):
                _rmtree(folder)
                report["mods"].append(folder.name)
    states = ctx.mo2 / "modops" / "states"
    if states.is_dir():
        for state in sorted(states.glob("*.json")):
            try:
                name = load_json(state).get("name", "")
            except (OSError, ValueError):
                name = ""
            if name.casefold() not in keep:
                state.unlink()
                report["states"].append(state.name)
    if archives and ctx.downloads.is_dir():
        # Keep the Nexus archives of catalogue mods: a later reinstall or repair
        # then needs no owner click. GitHub/HTTPS archives download again unattended.
        keep_archives = set()
        for e in entries:
            if e.get("kind") == "nexus":
                meta = installed_meta(ctx, e)
                if meta.get("archive"):
                    keep_archives.add(str(meta["archive"]).casefold())
        for archive in sorted(ctx.downloads.iterdir()):
            if archive.name.casefold() in keep_archives:
                continue
            if archive.is_file() and archive.suffix.lower() in DOWNLOAD_SUFFIXES:
                archive.unlink()
                meta = archive.with_name(archive.name + ".meta")
                if meta.is_file():
                    meta.unlink()
                report["archives"].append(archive.name)
    if ctx.backup.is_dir():
        for prefix in ("snapshot-", "saves-"):
            old = sorted((p for p in ctx.backup.iterdir()
                          if p.is_dir() and p.name.startswith(prefix)), reverse=True)[KEEP_BACKUPS:]
            for folder in old:
                _rmtree(folder)
                report["backups"].append(folder.name)
    write_json(ctx.profile_dir / "modops-prune.json", report)
    print(f"[prune] removed {len(report['mods'])} mod folders, {len(report['archives'])} archives, "
          f"{len(report['backups'])} old backups")
    return report


def run_update(args):
    ctx = Context(args)
    entries = read_catalogue(ctx)
    observations = detect_updates(ctx, entries)
    for item in observations:
        suffix = " (new)" if item.get("update", item["source"] != "tool") else ""
        print(f"{item['name']}: {item['installed']} -> {item['available']}{suffix}")
    changes = [x for x in observations if x["source"] in ("github", "nexus")]
    if not args.apply:
        print(f"{len(changes)} mod updates; use --apply to install verified updates")
        return 0
    if not changes:
        print("Nothing to apply")
        return 0
    require_owned_profile(ctx)
    ctx.validate_live()
    observed = file_version(ctx.game / "SkyrimSE.exe")
    if not (observed == RUNTIME or observed.startswith(RUNTIME + ".")):
        raise ModopsError(f"game runtime {observed} is not {RUNTIME}")
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries):
        ctx.pandora = ensure_pandora(ctx)
    updated = []
    for change in changes:
        e = dict(change["entry"])
        e["version"] = change["available"]
        if change["source"] == "nexus":
            e["fileid"] = change["fileid"]
            e["archive"] = ""
        else:
            e["tag"] = change["tag"]
            # Existing asset name may be version-specific; discover one for the pinned tag.
            e["archive"] = github_asset(e["repo"], e["tag"],
                                          previous=change["entry"]["archive"])["name"]
        updated.append(e)
    snap = snapshot(ctx, mods=[e["name"] for e in updated])
    try:
        incoming = acquire(ctx, updated, wait_seconds=args.wait_seconds, force=True)
        for e in updated:
            install_one(ctx, e, incoming[e["name"]], replace=True)
        write_profile(ctx, entries)
        entries, _ = run_conflicts(ctx, entries, fix=True, wait_seconds=args.wait_seconds)
        generate(ctx, entries)
        localize(ctx, entries)
        write_json(ctx.mo2 / "modops" / "update-state.json",
                   {"applied": now(), "mods": [{k: e.get(k) for k in ("name", "version", "fileid", "tag")}
                                             for e in updated]})
    except Exception:
        print("[update] failure; rolling back snapshot")
        restore(snap)
        raise
    print(f"[update] applied {len(updated)} changes; snapshot: {snap}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    stability = {"capacity", "tune", "skse-scan", "loot", "soak",
                 "grass", "baseline", "preflight", "compat"}
    for command in ("go", "update", "conflicts", *sorted(stability)):
        sub = subs.add_parser(command)
        sub.add_argument("--profile", required=True)
        sub.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
        sub.add_argument("--mo2")
        sub.add_argument("--game-root")
        sub.add_argument("--ini-dir")
        sub.add_argument("--downloads")
        sub.add_argument("--backup-dir")
        sub.add_argument("--tools-dir")
        sub.add_argument("--wait-seconds", type=int, default=None,
                         help="manual Nexus wait timeout; default: until every required file arrives")
        if command == "go":
            sub.add_argument("--dry-run", action="store_true")
            sub.add_argument("--launch-timeout", type=int, default=180)
            sub.add_argument("--qa-save", help="existing disposable MO2 profile-local .ess for soak")
            sub.add_argument("--soak-minutes", type=int, default=6)
            sub.add_argument("--no-world-qa", action="store_true", help="skip the in-world QA stage")
            sub.add_argument("--play", action="store_true", help="leave the game running after the final boot check")
            sub.add_argument("--world-review", action="store_true",
                             help="System One advisory on the in-world screenshots (CPU-heavy, advisory only)")
        elif command == "update":
            sub.add_argument("--apply", action="store_true")
        elif command in ("conflicts", "capacity", "skse-scan", "compat"):
            sub.add_argument("--fix", action="store_true")
        elif command == "tune":
            sub.add_argument("--fps", type=int, default=None,
                             help="override real-frame render cap; FG may generate additional frames")
            sub.add_argument("--vrr", choices=("on", "off", "unknown"),
                             help="override catalogue/probed VRR state")
            sub.add_argument("--dry-run", action="store_true")
        elif command == "loot":
            sub.add_argument("--no-provision", action="store_true")
        elif command == "soak":
            sub.add_argument("--minutes", type=int, default=6)
            sub.add_argument("--qa-save", help="optional existing disposable profile/saves/*.ess; omitted: coc from main menu")
        elif command == "grass":
            sub.add_argument("--execute", action="store_true")
    rest = subs.add_parser("restore")
    rest.add_argument("--snapshot", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "go":
            return run_go(args)
        if args.command == "update":
            return run_update(args)
        if args.command == "conflicts":
            return run_conflicts_command(args)
        if args.command in stability:
            return run_scale_command(args)
        restore(args.snapshot)
        return 0
    except (ModopsError, OSError, ValueError, subprocess.SubprocessError, ET.ParseError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
