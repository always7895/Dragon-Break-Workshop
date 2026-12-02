#!/usr/bin/env python3
"""Skyrim SE 1.7.104 / MO2 installer (Python standard library only).

go stages: tools, plan, disk-preflight, acquire, install, sort, capacity,
tune, skse-scan, loot, conflicts, generate, grass, localize, cht,
synthesis, xedit-check, baseline, verify (one game launch), then prune
only after a deterministic startup/world/cleanup VERIFY_PASS.
update reports versions and optionally applies changes; restore undoes a snapshot.
Nexus website downloads always require manual owner clicks.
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
import ntpath
import re
import shutil
import stat
import struct
import subprocess
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # console children never open a window
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from modops_shared import (
    OWNER_SUFFIX,
    DesktopLeaseError,
    aside_owner,
    atomic_replace_bytes,
    backup_completion_identity,
    backup_directory_identity,
    direct_backup_manifests,
    game_launch_env,
    folder_digest,
    xedit_skip_developer_message,
    hash_file,
    inherited_temp_dir,
    owner_gone,
    owner_record,
    pre_prune_barrier_script,
    process_start,
    read_json,
    require_desktop_lease,
    run_pre_prune_barrier,
    terminate_tree,
)
from modops_synthesis import run_synthesis
from modops_synthesis_install import ensure_synthesis_bundle
import modops_toolpins as toolpins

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
         "generate", "grass", "localize", "cht", "synthesis", "xedit-check", "baseline", "verify")
DOWNLOAD_SUFFIXES = {".zip", ".7z", ".rar"}
# Archive cache kept on a non-system drive so a Windows reinstall needs no
# repeat Nexus clicks: <drive of the MO2 root>\DBW-Cache unless local-settings
# download_cache_dir says otherwise. "off" disables it; existing cache files are never edited.
DOWNLOAD_CACHE_NAME = "DBW-Cache"
CACHE_DISABLED = frozenset(("off", "none", "false", "0", "disabled"))
CACHE_INDEX = "dbw-cache-index.json"
QUARANTINE_DIR = ".dbw-quarantine"
CACHE_RESERVE_BYTES = 2 << 30
PARTIAL_SUFFIXES = (".crdownload", ".part", ".partial", ".download", ".unfinished",
                    ".tmp", ".dbw-tmp")
PARTIAL_STALE_SECONDS = 1800
BASE_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
MAX_JSON = 8 * 1024 * 1024


class ModopsError(Exception):
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256(path: Path):
    return hash_file(path)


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
    atomic_replace_bytes(path, contents.encode("utf-8"), make_parents=True)


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def record_tool(ctx, tool, status, reason=""):
    """One go-log line and one go-report entry per tool decision: CURRENT, or RAN plus why."""
    print(f"[tool] {tool} {status}" + (f" ({reason})" if reason else ""))
    report = getattr(ctx, "_go_report", None)
    if isinstance(report, dict):
        report.setdefault("tools", {}).setdefault(tool, []).append({"decision": status, "reason": reason})


def changed_inputs(receipt, current):
    """Why a receipt no longer matches: the input classes whose value differs, or "no receipt"."""
    if not isinstance(receipt, dict) or not any(key in receipt for key in current):
        return "no receipt"
    return "changed: " + ", ".join(key for key, value in current.items() if receipt.get(key) != value)


def write_catalogue(path: Path, catalogue):
    """One catalogue writer for grow, plan and update: preserve source key order."""
    write_text(path, json.dumps(catalogue, indent=1, ensure_ascii=False) + "\n")


def load_json(path: Path):
    return read_json(path)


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


# Adapted from MO2 ApI Bridge archives.py, commit
# d4e5bb0cdf7a799e591cc8628561ef0601abc467; see tools/MO2-API-BRIDGE-LICENSE.txt.
_ARCHIVE_RESERVED_NAMES = frozenset({"CON", "PRN", "AUX", "NUL"} | {
    prefix + str(n) for prefix in ("COM", "LPT") for n in (*range(1, 10), "¹", "²", "³")})


def archive_member(value):
    """Return an unambiguous relative Windows archive path."""
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ModopsError("unsafe archive entry")
    parts = value.replace("\\", "/").split("/")
    if ntpath.isabs(value) or any(
            p in ("", ".", "..") or p != p.rstrip(" .") or
            any(c in p for c in ':<>"|?*') or
            any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in p) or
            p.split(".")[0].rstrip(" ").upper() in _ARCHIVE_RESERVED_NAMES for p in parts):
        raise ModopsError(f"unsafe archive entry: {value!r}")
    return "/".join(parts)


def _strip_dot_prefix(name):
    """Drop leading "./" parts (tar-style zips); None for the bare root record."""
    if not isinstance(name, str):
        return name
    name = name.replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    return None if name in ("", ".") else name


def _is_link(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def safe_target(base: Path, relative: str, *, source=False, case_cache=None):
    """Check live links, with an optional case index owned by one traversal pass.

    Reserve missing names before callers create them, so the index includes new
    files and implicit parents without re-enumerating growing directories. Start
    a fresh index for each preflight/write pass; never cache link or resolve checks.
    """
    parts = archive_member(relative).split("/")
    base = Path(base)
    if _is_link(base):
        raise ModopsError("archive target is a link")
    current = base
    for part in parts:
        if case_cache is None:
            children = {}
            if current.is_dir():
                for child in current.iterdir():
                    children.setdefault(child.name.casefold(), []).append(child)
        else:
            if current not in case_cache:
                children = {}
                if current.is_dir():
                    for child in current.iterdir():
                        children.setdefault(child.name.casefold(), []).append(child)
                case_cache[current] = children
            children = case_cache[current]
        key = part.casefold()
        matches = children.get(key, ())
        if len(matches) > 1 or (matches and matches[0].name != part and not source):
            raise ModopsError("archive path conflicts with existing case")
        current = matches[0] if source and matches else current / part
        if case_cache is not None and not matches:
            children[key] = [current]
        if _is_link(current):
            raise ModopsError("archive path contains a link")
    if not current.resolve().is_relative_to(base.resolve()):
        raise ModopsError("archive path escapes its root")
    return current


def runtime_tuple(s: str):
    return tuple(int(x) for x in re.findall(r"\d+", str(s))[:4])


def version_newer(candidate, previous):
    # Compare numeric versions without permitting a lexical 9>10 mistake.
    a, b = runtime_tuple(candidate), runtime_tuple(previous)
    return bool(a) and bool(b) and a > b


def config_value(key, envname, settings, default=None):
    return os.environ.get(envname) or settings.get(key) or default


def check_download_cache_paths(ctx):
    """Never let a read-only cache overlap any writable ModOps root."""
    cache = getattr(ctx, "download_cache", None)
    if cache is None:
        return
    cache_root = cache.resolve()
    for label, writable in (("downloads_dir", ctx.downloads), ("mo2_root", ctx.mo2),
                            ("backup_dir", ctx.backup), ("tools_dir", ctx.tools),
                            ("game_root", ctx.game), ("ini_dir", ctx.ini)):
        if writable is None:
            continue
        writable_root = writable.resolve()
        if (cache_root == writable_root or cache_root.is_relative_to(writable_root)
                or writable_root.is_relative_to(cache_root)):
            raise ModopsError("download_cache_dir overlaps writable " + label)


def default_mo2_root():
    """The portable MO2 that bootstrap installs beside the toolkit (modops_bootstrap discover)."""
    return ROOT / "MO2"


def read_local_settings():
    """config/local-settings.json (or MODOPS_LOCAL_SETTINGS) as a dict; {} when absent."""
    path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS", ROOT / "config" / "local-settings.json"))
    return load_json(path) if path.is_file() else {}


def default_download_cache(mo2):
    """<drive of mo2>\\DBW-Cache when that drive exists and is not the Windows system drive."""
    if os.name != "nt":
        return None
    drive = Path(os.path.abspath(mo2)).drive
    system = (os.environ.get("SystemDrive") or "C:").rstrip("\\/")
    if (not drive or drive.startswith("\\\\") or drive.casefold() == system.casefold()
            or not Path(drive + "\\").is_dir()):
        return None
    return Path(drive + "\\") / DOWNLOAD_CACHE_NAME


class Context:
    def __init__(self, args):
        settings = read_local_settings()
        self.local_settings = settings  # Shared with go's optional save/reload check.
        self.browser = config_value("browser", "MODOPS_BROWSER", settings)
        self.mo2 = Path(args.mo2 or config_value("mo2_root", "MODOPS_MO2_ROOT", settings,
                                                 str(default_mo2_root())))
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
        cache_dir = getattr(args, "download_cache", None) or config_value(
            "download_cache_dir", "MODOPS_DOWNLOAD_CACHE", settings)
        if cache_dir and str(cache_dir).strip().casefold() in CACHE_DISABLED:
            self.download_cache = None
        elif cache_dir:
            self.download_cache = Path(cache_dir)
        else:
            self.download_cache = default_download_cache(self.mo2)
            try:
                check_download_cache_paths(self)
            except ModopsError:
                self.download_cache = None  # an unsafe default is simply unused
        check_download_cache_paths(self)
        self.profile = simple_name(getattr(args, "profile", "") or "")
        self.profile_dir = self.mo2 / "profiles" / self.profile
        self.catalogue = Path(getattr(args, "catalog", "") or ROOT / "config" / "modlist-catalog.json")
        self.rules_file = Path(os.environ.get("MODOPS_RULES", ROOT / "config" / "modops-rules.json"))
        self.rules = load_json(self.rules_file) if self.rules_file.is_file() else {}
        self.dry = bool(getattr(args, "dry_run", False))
        self.acquire_only = bool(getattr(args, "acquire_only", False))
        self.size = getattr(args, "size", None)
        self.command = getattr(args, "command", None)
        self.compact = bool(getattr(args, "compact", False))
        self.compact_plugins = tuple(getattr(args, "compact_plugin", ()) or ())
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




def read_catalogue(ctx: Context):
    """Select compatible entries and cascade-skip missing requires/patch targets."""
    raw_catalogue = ctx.catalogue.read_bytes()
    value = json.loads(raw_catalogue.decode("utf-8-sig"))
    ctx._selected_catalogue_hash = hashlib.sha256(raw_catalogue).hexdigest()
    if not isinstance(value, dict) or not isinstance(value.get("entries"), list):
        raise ModopsError(f"invalid catalogue {ctx.catalogue}")
    from modops_size import size_policy, selected_size, tier_of, smoke_names, SMOKE
    policy = size_policy(value)
    chosen = selected_size(ctx, value)
    smoke = smoke_names(value) if chosen == SMOKE else None
    ctx._size_selected = chosen
    ctx._size_higher_count = sum(
        isinstance(e, dict) and e.get("enabled", True)
        and (e.get("name", "").casefold() not in smoke if smoke is not None
             else tier_of(e, policy) > chosen) for e in value["entries"])
    rows = []
    seen = set()
    for original in value["entries"]:
        if (original.get("name", "").casefold() not in smoke if smoke is not None
                else tier_of(original, policy) > chosen):
            continue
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
    if smoke is not None:
        missing = smoke - {e["name"].casefold() for e in rows}
        if missing:
            raise ModopsError("smoke tier contains incompatible or disabled entries: " +
                              ", ".join(sorted(missing)))
    # Dependencies must survive runtime and policy filters, including cascades.
    while True:
        enabled = {e["name"].casefold() for e in rows}
        skipped = [e for e in rows if any(
            name.casefold() not in enabled
            for key in ("requires", "patch_for") for name in e.get(key, []))]
        if not skipped:
            break
        if smoke is not None:
            raise ModopsError("smoke tier has missing dependencies: " +
                              ", ".join(e["name"] for e in skipped))
        for entry in skipped:
            if any(name.casefold() not in enabled for name in entry.get("patch_for", [])):
                print(f"[plan] skipping patch {entry['name']}: target not enabled")
            else:
                print(f"[plan] skipping mod {entry['name']}: requirement not enabled")
        skipped_names = {e["name"].casefold() for e in skipped}
        rows = [e for e in rows if e["name"].casefold() not in skipped_names]
    import modops_add as _add
    for group, why, names in _add.exclusive_conflicts(ctx.rules, rows):
        raise ModopsError("exclusive group " + group + ": " + ", ".join(names) +
                          " are enabled together; " + why)
    rows.sort(key=lambda e: (int(e.get("priority", 0)), e["name"].casefold()))
    if getattr(ctx, "_texture_tier", None):
        apply_texture_variants(ctx, rows)  # go only; in memory, never written
    return rows


def request_json(url, *, payload=None, headers=None):
    if not url.startswith("https://"):
        raise ModopsError("only HTTPS metadata requests allowed")
    raw = json.dumps(payload).encode() if payload is not None else None
    h = {"User-Agent": "dragon-break-workshop/1", "Accept": "application/vnd.github+json"}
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
        req = urllib.request.Request(url, headers={"User-Agent": "dragon-break-workshop/1"})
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
        headers={"User-Agent":"dragon-break-workshop/1",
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




def pinned_tool(name, path, origin=None):
    """path when its SHA-256 is in the modops_toolpins table for this tool, else ModopsError."""
    try:
        return toolpins.require(name, path, origin=origin)
    except toolpins.ToolPinError as exc:
        raise ModopsError(str(exc)) from None


def pinned_override(name):
    """The tool's MODOPS_* override, accepted only when its SHA-256 matches a pin; None when unset."""
    try:
        return toolpins.env_override(name)
    except toolpins.ToolPinError as exc:
        raise ModopsError(str(exc)) from None


def require_tool_dotnet(name, exe):
    """Refuse a tool whose .NET runtime is missing, naming the exact download step."""
    try:
        return toolpins.check_dotnet(name, exe)
    except toolpins.ToolPinError as exc:
        raise ModopsError(str(exc)) from None


def require_pinned_rules(ctx: Context):
    """go/update apply config/modops-rules.json; a MODOPS_RULES override must be byte-identical."""
    pinned = ROOT / "config" / "modops-rules.json"
    if ctx.rules_file.resolve() == pinned.resolve():
        return
    expected = sha256(pinned) if pinned.is_file() else None
    actual = sha256(ctx.rules_file) if ctx.rules_file.is_file() else None
    if actual is None or actual != expected:
        raise ModopsError(f"MODOPS_RULES override {ctx.rules_file} "
                          + (f"has SHA-256 {actual}" if actual else "does not exist")
                          + f", not the pinned config/modops-rules.json ({expected}); unset MODOPS_RULES "
                          "or commit the rules change to config/modops-rules.json")


def ensure_7zip(ctx: Context):
    specified = pinned_override("7zip")
    if specified:
        ctx.seven_zip = specified
        return specified
    candidates = [
        ctx.tools / "7zip" / "7za.exe",
        ctx.tools / "7zip" / "x64" / "7za.exe",
        ctx.tools / "7zip" / "7z.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe",
    ]
    command = shutil.which("7z") or shutil.which("7za")
    if command:
        candidates.append(Path(command))
    unpinned = []
    for candidate in candidates:
        if candidate.is_file():
            actual = toolpins.file_sha256(candidate)
            if toolpins.is_pinned("7zip", actual):
                if unpinned:
                    print(f"[tools] local 7-Zip {', '.join(unpinned)} is unpinned; "
                          f"using the pinned 7-Zip {candidate}")
                ctx.seven_zip = candidate
                return candidate
            unpinned.append(f"{candidate} (SHA-256 {actual})")
    out = ctx.tools / "7zip"
    archive = ctx.tools / "downloads" / "7z2606-extra.7z"
    if unpinned:
        print(f"[tools] local 7-Zip {', '.join(unpinned)} is unpinned (not in modops_toolpins); "
              f"using the pinned 7-Zip {SEVEN_ZIP['version']} archive {archive} "
              f"(SHA-256 {SEVEN_ZIP['sha256']}, downloaded from {SEVEN_ZIP['url']} when absent)")
    download_verified(SEVEN_ZIP["url"], archive, SEVEN_ZIP["sha256"])
    out.mkdir(parents=True, exist_ok=True)
    # Windows 11's bsdtar/libarchive can extract 7z without installing anything.
    result = subprocess.run(["tar", "-xf", str(archive), "-C", str(out)],
                            capture_output=True, text=True, timeout=120, check=False, creationflags=NO_WINDOW)
    if result.returncode:
        raise ModopsError("portable 7-Zip extraction failed; install 7-Zip 26.02 and set MODOPS_7Z")
    for name in ("7za.exe", "7z.exe"):
        for path in out.rglob(name):
            if toolpins.matches("7zip", path):
                ctx.seven_zip = path
                return path
    raise ModopsError("pinned 7-Zip archive did not contain a pinned executable")


def ensure_pandora(ctx: Context):
    specified = pinned_override("pandora")
    if specified:
        require_tool_dotnet("pandora", specified)
        ctx.pandora = specified
        return ctx.pandora
    # One folder per pinned tag, so changing the pin provisions the new release.
    out = ctx.tools / "pandora" / PANDORA_TAG
    if out.is_dir():
        for name in PANDORA_EXES:
            for p in out.rglob(name):
                ctx.pandora = pinned_tool("pandora", p)
                require_tool_dotnet("pandora", p)
                return p
    release = github_asset(PANDORA_REPO, PANDORA_TAG, PANDORA_ASSET)
    if release["sha256"] != PANDORA_SHA256:
        raise ModopsError("Pandora release SHA256 changed; refusing unverified asset")
    archive = ctx.tools / "downloads" / release["name"]
    download_verified(release["url"], archive, release["sha256"])
    extract(archive, out, ctx.seven_zip)
    for name in PANDORA_EXES:
        for p in out.rglob(name):
            ctx.pandora = pinned_tool("pandora", p)
            require_tool_dotnet("pandora", p)
            return p
    raise ModopsError(f"Pandora {PANDORA_TAG} downloaded but executable not found")


def _preflight_paths(base, entries, *, overwrite=False):
    """Validate every path and its implicit parents before any payload write."""
    seen = {}
    explicit = set()
    case_cache = {}
    for name, directory in entries:
        name = archive_member(name)
        parts = name.split("/")
        for index in range(len(parts)):
            path = "/".join(parts[:index + 1])
            key = path.casefold()
            is_dir = index < len(parts) - 1 or directory
            previous = seen.get(key)
            if previous and (previous != (path, is_dir)):
                raise ModopsError("archive path case alias or file/directory collision")
            if index == len(parts) - 1:
                if key in explicit and (not overwrite or is_dir is False and previous[1]):
                    raise ModopsError("duplicate archive path")
                explicit.add(key)
            seen[key] = (path, is_dir)
            target = safe_target(base, path, case_cache=case_cache)
            if target.exists() and target.is_dir() != is_dir:
                raise ModopsError("archive path conflicts with existing file or directory")


def _canonical_entries(entries):
    """Reuse the first spelling of every directory part, as mod managers do.

    File names keep their own spelling, so a file/directory collision or two
    files differing only in case still fail in _preflight_paths."""
    spelling, aligned, unique, dirs = {}, [], [], set()
    for name, directory in entries:
        parts = archive_member(name).split("/")
        out = []
        for index, part in enumerate(parts):
            if index < len(parts) - 1 or directory:
                key = "/".join(out + [part]).casefold()
                out.append(spelling.setdefault(key, part))
            else:
                out.append(part)
        name = "/".join(out)
        aligned.append((name, directory))
        if directory:
            if name.casefold() in dirs:
                continue
            dirs.add(name.casefold())
        unique.append((name, directory))
    return aligned, unique


# Adapted under MIT from Vhodnoylogin/MO2-ApI-Bridge,
# src/main/plugin_mo2aibridge/archives.py at commit
# d4e5bb0cdf7a799e591cc8628561ef0601abc467.
# Full notice: tools/MO2-API-BRIDGE-LICENSE.txt.
def _seven_zip_members(listing):
    # Technical listings are security input: reject ambiguous or unsupported records.
    listing = listing.replace("\r\n", "\n")
    preamble, marker, members = listing.partition("\n----------\n")
    if not marker or "\n----------\n" in members:
        raise ModopsError("invalid 7-Zip technical listing")
    _, sep, properties = preamble.partition("\n--\n")
    if not sep:
        raise ModopsError("invalid 7-Zip technical listing")
    props = {}
    for line in properties.splitlines():
        if not line:
            continue
        if re.fullmatch(r"Open WARNING: Cannot open the file as \[[A-Za-z0-9]+\] archive", line):
            continue
        key, sep, value = line.partition(" = ")
        if not sep or not key:
            raise ModopsError("invalid 7-Zip archive properties")
        if key in ("Type", "Multivolume", "Volumes", "Encrypted", "Tail Size"):
            if key in props:
                raise ModopsError("ambiguous archive properties")
            props[key] = value
    rar = props.get("Type") in ("Rar", "Rar5")
    if ((rar and props.get("Multivolume") != "-") or
            props.get("Multivolume") == "+" or props.get("Volumes", "1") != "1" or
            props.get("Encrypted") == "+" or props.get("Tail Size", "0") != "0"):
        raise ModopsError("unsupported archive")
    result = []
    fields = {}
    trailer = False
    for line in members.splitlines() + [""]:
        # Only a known diagnostic terminates records. Never ignore arbitrary
        # non-record text or a Path/property record after the diagnostic trailer.
        if re.fullmatch(r"Warnings: [0-9]+", line):
            if trailer:
                raise ModopsError("ambiguous 7-Zip warning trailer")
            trailer = True
            line = ""
        elif line and trailer:
            raise ModopsError("data after 7-Zip warning trailer")
        if line:
            key, sep, value = line.partition(" = ")
            if not sep or not key or key in fields or (not fields and key != "Path"):
                raise ModopsError("invalid 7-Zip member listing")
            fields[key] = value
            continue
        if not fields:
            continue
        # Windows attribute letters come in any order ("D", "RD", "DAs"); a Unix
        # mode may follow ("RD dr-xr-xr-x"). Lowercase letters are device/sparse bits.
        tokens = fields.get("Attributes", "").split()
        unix = tokens[-1] if tokens and re.fullmatch(r"[-dlbcps][-rwxsStT]{9}", tokens[-1]) else None
        windows = tokens[0] if tokens and tokens[0] != unix and not tokens[0].startswith("0x") else ""
        directory = "D" in windows or (unix or "")[:1] == "d"
        folder = fields.get("Folder")
        if folder in ("+", "-"):
            if tokens and (folder == "+") != directory:
                raise ModopsError("ambiguous 7-Zip directory flag")
            directory = folder == "+"
        name = fields.get("Path")
        if directory and isinstance(name, str) and name.endswith(("/", "\\")):
            name = name[:-1]
        name = _strip_dot_prefix(name)
        if name is None:
            fields = {}
            continue
        name = archive_member(name)
        if (any(fields.get(key) == "+" for key in
                ("Encrypted", "Split Before", "Split After", "Alternate Stream")) or
                (rar and fields.get("Volume Index", "") != "") or
                any(fields.get(key, "") for key in ("Symbolic Link", "Hard Link", "Copy Link")) or
                fields.get("Attributes", "").split(" ")[-1][:1].lower() == "l"):
            raise ModopsError("unsupported archive member")
        result.append((name, directory))
        fields = {}
    return result


def _zip_methods_supported(archive: Path) -> bool:
    """False when Python's zipfile cannot decompress some member (e.g. Deflate64)."""
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            try:
                z.open(info).close()
            except NotImplementedError:
                return False
    return True


def extract(archive: Path, out: Path, seven_zip=None):
    if archive.suffix.lower() == ".zip" and _zip_methods_supported(archive):
        with zipfile.ZipFile(archive) as z:
            entries, infos = [], []
            for info in z.infolist():
                original = info.orig_filename
                directory = original.endswith(("/", "\\"))
                name = original[:-1] if directory else original
                mode = (info.external_attr >> 16) & 0o170000
                if mode not in (0, 0o100000, 0o040000):
                    raise ModopsError("archive link or special file not supported")
                name = _strip_dot_prefix(name)
                if name is None:
                    if not directory:
                        raise ModopsError("unsafe archive entry: '.'")
                    continue
                entries.append((archive_member(name), directory))
                infos.append(info)
            aligned, unique = _canonical_entries(entries)
            _preflight_paths(out, unique)
            entries = aligned
            out.mkdir(parents=True, exist_ok=True)
            case_cache = {}
            for info, (name, directory) in zip(infos, entries):
                p = safe_target(out, name, case_cache=case_cache)
                if directory:
                    p.mkdir(parents=True, exist_ok=True)
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as source, p.open("wb") as dest:
                        shutil.copyfileobj(source, dest)
        return
    if not seven_zip or not Path(seven_zip).is_file():
        raise ModopsError("7-Zip is required to extract 7z/rar archives and zips with unsupported compression")
    listing = subprocess.run([str(seven_zip), "l", "-slt", "-sccUTF-8", "--", str(archive)],
                             capture_output=True, encoding="utf-8", errors="strict", timeout=600, creationflags=NO_WINDOW)
    # Windows communicate may lose a decoding error in its reader thread,
    # returning None. Missing decoded streams must never permit publication.
    if listing.stdout is None or listing.stderr is None:
        raise ModopsError("7-Zip listing output is not valid UTF-8")
    if listing.returncode:
        raise ModopsError(f"7-Zip listing failed for {archive.name}: {listing.stderr[-400:]}")
    entries = _seven_zip_members(listing.stdout)
    entries = _canonical_entries(entries)[1]
    _preflight_paths(out, entries)
    with tempfile.TemporaryDirectory(prefix="modops-archive-") as temp:
        stage = Path(temp)
        result = subprocess.run([str(seven_zip), "x", "-y", "-sccUTF-8", f"-o{stage}", "--", str(archive)],
                                capture_output=True, encoding="utf-8", errors="strict", timeout=600, creationflags=NO_WINDOW)
        if result.stdout is None or result.stderr is None:
            raise ModopsError("7-Zip extraction output is not valid UTF-8")
        if result.returncode:
            raise ModopsError(f"7-Zip failed for {archive.name}: {result.stderr[-400:]}")
        actual = []
        for p in stage.rglob("*"):
            if _is_link(p) or not p.resolve().is_relative_to(stage.resolve()):
                raise ModopsError("archive extracted outside its staging directory")
            actual.append((p.relative_to(stage).as_posix(), p.is_dir()))
        actual = _canonical_entries(actual)[1]
        _preflight_paths(stage, actual)
        # On-disk spelling may differ from the listing (Windows merges directories).
        expected_files = {name.casefold() for name, directory in entries if not directory}
        if {name.casefold() for name, directory in actual if not directory} != expected_files:
            raise ModopsError("7-Zip output does not match its listing")
        _copy_payloads([(p, out / p.name) for p in stage.iterdir()], out)


def _copy_payloads(mappings, base):
    entries, files, spelling = [], [], {}
    for src, dst in mappings:
        if _is_link(src) or not src.exists():
            raise ModopsError(f"FOMOD references missing or linked payload {src.name}")
        if not dst.is_relative_to(base):
            raise ModopsError("FOMOD destination escapes its root")
        items = [src] + (list(src.rglob("*")) if src.is_dir() else [])
        for item in items:
            if _is_link(item) or not item.resolve().is_relative_to(src.resolve() if src.is_dir() else src.parent.resolve()):
                raise ModopsError("FOMOD payload contains a link")
            destination = dst / item.relative_to(src) if item != src else dst
            if destination == base:
                if not item.is_dir():
                    raise ModopsError("FOMOD file destination is a directory")
                continue
            # FOMOD options merge on a case-insensitive file system: reuse the
            # first spelling of every path part, as mod managers do.
            parts = []
            for part in destination.relative_to(base).parts:
                key = "/".join(parts + [part]).casefold()
                parts.append(spelling.setdefault(key, part))
            name = "/".join(parts)
            entries.append((name, item.is_dir()))
            files.append((item, name, item.is_dir()))
    _preflight_paths(base, entries, overwrite=True)
    case_cache = {}
    for item, name, directory in files:
        dest = safe_target(base, name, case_cache=case_cache)
        if directory:
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)


def copy_payload(src: Path, dst: Path):
    _copy_payloads([(src, dst)], dst.parent)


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


def _fomod_path(value):
    """A FOMOD source or destination as Windows resolves it: either slash,
    no leading or trailing slash, no trailing spaces or dots on a part.
    "" is the root. ".." and other unsafe parts stay for archive_member to reject."""
    parts = [part if part in (".", "..") else part.rstrip(" .")
             for part in (value or "").replace("\\", "/").split("/")]
    return "/".join(part for part in parts if part)


def _source_mappings(element, root, target):
    mappings = []
    for node in list(element):
        kind = node.tag.lower()
        if kind not in ("folder", "file"):
            continue
        raw = node.get("source", "")
        raw_destination = node.get("destination")
        if raw_destination is None:
            raw_destination = raw if kind == "file" else ""
        source = _fomod_path(raw)
        destination = _fomod_path(raw_destination)
        if not source and not (kind == "folder" and raw.strip()):
            continue
        src = safe_target(root, source, source=True) if source else root
        # A FOMOD <file> destination ending in a separator names a directory,
        # not a file. Preserve its original trailing-separator semantics here;
        # _fomod_path intentionally strips that separator for other callers.
        if kind == "file" and not src.is_dir() and (
                not destination or raw_destination.rstrip().endswith(("/", "\\"))):
            destination = f"{destination}/{src.name}" if destination else src.name
        dst = safe_target(target, destination) if destination else target
        mappings.append((src, dst))
    return mappings


def install_sources(element, root, target):
    _copy_payloads(_source_mappings(element, root, target), target)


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


def _fomod_deps(node, flags, active_file, installed_file=None):
    installed_file = installed_file or active_file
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
            rel = child.get("file", "")
            state = child.get("state", "Active")
            if state == "Active":
                results.append(bool(active_file(rel)))
            elif state == "Inactive":  # installed but not active
                results.append(bool(installed_file(rel)) and not active_file(rel))
            elif state == "Missing":  # not installed at all
                results.append(not installed_file(rel))
            else:
                results.append(False)
        elif tag == "gameDependency":
            results.append(GAME_VERSION >= _version_tuple(child.get("version")))
        elif tag in ("foseDependency", "skseDependency", "scriptExtenderDependency"):
            results.append(SKSE_VERSION >= _version_tuple(child.get("version")))
        elif tag == "fommDependency":
            results.append(True)
        elif tag == "dependencies":
            results.append(_fomod_deps(child, flags, active_file, installed_file))
    if not results:
        return True
    return any(results) if node.get("operator", "And") == "Or" else all(results)


def _fomod_type(plugin, flags, active_file, installed_file=None):
    descriptor = plugin.find("typeDescriptor")
    if descriptor is None:
        return "Optional"
    fixed = descriptor.find("type")
    if fixed is not None:
        return fixed.get("name", "Optional")
    dependency = descriptor.find("dependencyType")
    if dependency is not None:
        for pattern in dependency.findall("patterns/pattern"):
            if _fomod_deps(pattern.find("dependencies"), flags, active_file, installed_file):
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
            source = _fomod_path(node.get("source", ""))
            if not source:
                continue
            path = safe_target(root, source, source=True)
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
    rel = _fomod_path(rel)
    if not rel:
        return False
    rel = archive_member(rel)
    if ctx.game and (ctx.game / "Data" / rel).exists():
        return True
    modlist = ctx.profile_dir / "modlist.txt"
    if not modlist.is_file():
        return False
    for line in modlist.read_text(encoding="utf-8-sig").splitlines():
        if line[:1] == "+" and (ctx.mo2 / "mods" / line[1:] / rel).exists():
            return True
    return False


def fomod_file_installed(ctx: Context, rel: str):
    """A FOMOD fileDependency: the file is in game Data or in ANY mod folder, enabled or not."""
    rel = _fomod_path(rel)
    if not rel:
        return False
    rel = archive_member(rel)
    if ctx.game and (ctx.game / "Data" / rel).exists():
        return True
    mods = ctx.mo2 / "mods"
    if not mods.is_dir():
        return False
    return any((folder / rel).exists() for folder in mods.iterdir() if folder.is_dir())


def install_rule_inputs(rules: dict, entry: dict):
    """Snapshot only rule inputs that can change this entry's install bytes.

    A receipt created before this feature has no snapshot. Such a receipt
    triggers a one-time reinstall only if rules currently apply to the entry.
    """
    key = f"{entry.get('modid')}:{entry.get('fileid')}"
    pins = rules.get("fomod_choices", {})
    selected = pins.get(key)
    fallback = entry.get("fomod_choice_fileid")
    if selected is None and type(fallback) is int:
        selected = pins.get(f"{entry.get('modid')}:{fallback}")
    result = {}
    if selected is not None:
        result["fomod_choices"] = list(selected)
    preferences = [
        {"group": pref.get("group"), "option_substring": pref["option_substring"]}
        for pref in rules.get("fomod_preferences", [])
        if fnmatch.fnmatch(entry["name"].lower(), pref.get("mod_glob", "").lower())
        and pref.get("option_substring")]
    if preferences:
        result["fomod_preferences"] = preferences
    for rule in ("variant_subdir", "clear_esl_flags"):
        configured = rules.get(rule, {})
        if key in configured:
            result[rule] = configured[key]
    # Patch hubs: choose FOMOD options (or root plugins of a plain archive) by the plugin
    # file names the entry needs. Keyed by entry name, so entries sharing one archive
    # can take different subsets.
    wanted_plugins = rules.get("fomod_plugins", {}).get(entry["name"])
    if wanted_plugins:
        result["fomod_plugins"] = list(wanted_plugins)
    return result


def _choice_provides(choice, root, wanted):
    """True when a FOMOD option installs one of the wanted plugin file names."""
    for node in choice.findall("files/*"):
        kind = node.tag.lower()
        if kind not in ("file", "folder"):
            continue
        for raw in (node.get("source", ""), node.get("destination") or ""):
            if _fomod_path(raw).rsplit("/", 1)[-1].casefold() in wanted:
                return True
        if kind == "folder":
            try:
                base = safe_target(root, _fomod_path(node.get("source", "")), source=True)
            except ModopsError:
                continue
            if base.is_dir() and any(p.name.casefold() in wanted
                                     for p in base.rglob("*") if p.is_file()):
                return True
    return False


_XML_DECL = re.compile(r"^\s*<\?xml[^>]*?\?>", re.I)
_XML_DECL_ENC = re.compile(r"""\s+encoding\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def read_fomod_xml(path: Path):
    """Parse FOMOD XML by its real encoding; mod managers ignore a wrong declaration."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        text = raw[3:].decode("utf-8", "replace")
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", "replace")
    elif b"\x00" in raw[:256]:
        text = raw.decode("utf-16-le" if raw[1:2] == b"\x00" else "utf-16-be", "replace")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            head = _XML_DECL.match(raw[:512].decode("ascii", "ignore"))
            declared = _XML_DECL_ENC.search(head.group(0)) if head else None
            name = (declared.group(1) or declared.group(2)) if declared else ""
            try:
                text = raw.decode(name or "cp1252")
            except (LookupError, UnicodeDecodeError):
                text = raw.decode("cp1252", "replace")
    text = text.lstrip("\ufeff")
    head = _XML_DECL.match(text)
    if head:
        text = _XML_DECL_ENC.sub("", head.group(0)) + text[head.end():]
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ModopsError(f"{Path(path).name}: invalid FOMOD XML: {exc}") from exc


def assemble_fomod(extracted: Path, target: Path, rules: dict, entry: dict, active_file=None,
                   installed_file=None):
    root = normalize_root(extracted)
    configs = [p for p in root.rglob("ModuleConfig.xml")
               if p.parent.name.lower() == "fomod"]
    mappings = []
    inputs = install_rule_inputs(rules, entry)
    variant = inputs.get("variant_subdir")
    plugin_wanted = {str(n).casefold() for n in inputs.get("fomod_plugins", [])}
    if variant is not None and configs:
        raise ModopsError(f"{entry['name']}: variant_subdir is only for non-FOMOD archives")
    if not configs:
        data = next((p for p in root.iterdir() if p.is_dir() and p.name.lower() == "data"), root)
        if variant is not None:
            if not isinstance(variant, str) or not variant.strip() or any(
                    sep in variant for sep in ("/", "\\")) or variant in (".", ".."):
                raise ModopsError(f"{entry['name']}: invalid variant_subdir rule")
            wanted = unicodedata.normalize("NFC", variant).casefold()
            matches = [p for p in root.iterdir() if p.is_dir() and
                       unicodedata.normalize("NFC", p.name).casefold() == wanted]
            if len(matches) != 1:
                raise ModopsError(f"{entry['name']}: variant_subdir {variant!r} " +
                                  f"must match exactly one archive root folder (found {len(matches)})")
            data = matches[0]
        for src in data.iterdir():
            if src.name.lower() == "fomod":
                continue
            if (plugin_wanted and src.is_file()
                    and src.suffix.casefold() in (".esp", ".esm", ".esl")
                    and src.name.casefold() not in plugin_wanted):
                continue  # plugin outside the entry's subset
            mappings.append((src, target / src.name))
        if data != root:
            # Some releases place a declared plugin beside Data, not inside it.
            installed = {src.name.casefold() for src, _ in mappings if src.is_file()}
            wanted = {name.casefold() for name in entry.get("plugins", [])} - installed
            for src in root.iterdir():
                if src.is_file() and src.name.casefold() in wanted:
                    mappings.append((src, target / src.name))
        _copy_payloads(mappings, target)
        return []
    if len(configs) != 1:
        raise ModopsError("multiple FOMOD manifests; cannot choose automatically")
    doc = read_fomod_xml(configs[0])
    root = configs[0].parent.parent
    answers = []
    # Same effective choices/preferences are saved in the install receipt;
    # the next go can detect their changes before deciding to reuse the mod.
    prefs = [(None, p) for p in inputs.get("fomod_choices", []) if p]
    prefs += [(p.get("group"), p["option_substring"])
              for p in inputs.get("fomod_preferences", [])]
    flags = {}
    active_file = active_file or (lambda rel: False)
    installed_file = installed_file or active_file
    if not _fomod_deps(doc.find("moduleDependencies"), flags, active_file, installed_file):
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
        raw = _fomod_path(node.get("source", ""))
        if raw:
            all_sources.add(archive_member(raw).split("/", 1)[0].lower())
    # Unconditional root assets; exclude FOMOD option payload directories.
    for src in root.iterdir():
        if src.name.lower() not in all_sources and src.name.lower() != "fomod":
            if src.name.lower() == "data":
                for child in src.iterdir():
                    mappings.append((child, target / child.name))
            elif (plugin_wanted and src.is_file()
                  and src.suffix.casefold() in (".esp", ".esm", ".esl")
                  and src.name.casefold() not in plugin_wanted):
                continue  # stray root plugin outside the entry's subset (not a FOMOD option)
            else:
                mappings.append((src, target / src.name))
    queue_files(doc.find("requiredInstallFiles"))
    option_types = {}
    steps_node = doc.find("installSteps")
    steps = _fomod_ordered(steps_node, "installStep") if steps_node is not None else []
    for step in steps:
        visible = step.find("visible")
        if visible is not None and not _fomod_deps(visible, flags, active_file, installed_file):
            continue
        step_name = step.get("name", "")
        groups_node = step.find("optionalFileGroups")
        for group in (_fomod_ordered(groups_node, "group") if groups_node is not None else []):
            plugins_node = group.find("plugins")
            choices = _fomod_ordered(plugins_node, "plugin") if plugins_node is not None else []
            kind = group.get("type", "SelectExactlyOne")
            group_name = group.get("name", "")
            types = {id(c): _fomod_type(c, flags, active_file, installed_file) for c in choices}
            option_types.update(types)
            usable = [c for c in choices if types[id(c)] != "NotUsable"]
            required = [c for c in usable if types[id(c)] == "Required"]
            recommended = [c for c in usable if types[id(c)] == "Recommended"]
            preferred = [c for c in usable if any(
                (g is None or g.casefold() == group_name.casefold())
                and p.lower() in f"{step_name} / {group_name} / {c.get('name', '')}".lower()
                for g, p in prefs)]
            if plugin_wanted:
                preferred += [c for c in usable if c not in preferred
                              and _choice_provides(c, root, plugin_wanted)]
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
            if _fomod_deps(pattern.find("dependencies"), flags, active_file, installed_file):
                queue_files(pattern.find("files"))
    for choice in doc.findall(".//optionalFileGroups/group/plugins/plugin"):
        choice_type = option_types.get(id(choice))
        if choice_type is None:
            choice_type = _fomod_type(choice, flags, active_file, installed_file)
        for node in choice.findall("files/*"):
            always = node.get("alwaysInstall", "false").casefold() == "true"
            if always or (choice_type != "NotUsable" and
                          node.get("installIfUsable", "false").casefold() == "true"):
                queue_files([node])
    for _, _, node in sorted(pending.values(), key=lambda item: (item[0], item[1])):
        mappings.extend(_source_mappings([node], root, target))
    _copy_payloads(mappings, target)
    if not any(p.is_file() for p in target.rglob("*")):
        raise ModopsError(f"{entry['name']}: FOMOD yielded no files")
    if plugin_wanted:
        have = {p.name.casefold() for p in target.rglob("*") if p.is_file()}
        absent = sorted(plugin_wanted - have)
        if absent:
            print("[install] " + entry["name"] + ": FOMOD options did not provide " + ", ".join(absent))
    return answers


def normalized_exclusions(entry):
    """Validate Data-relative, post-FOMOD loose-asset exclusions.

    Paths refer to the staged Data root after FOMOD/variant selections,
    not to paths inside an unexpanded archive. No plugins, required payloads,
    executable/script binaries or archive containers may be excluded.
    """
    raw = entry.get("exclude_files", [])
    if not isinstance(raw, list):
        raise ModopsError("INVALID_EXCLUDE_FILES: expected a list")
    declared = {archive_member(name).casefold()
                for key in ("plugins", "required_files")
                for name in entry.get(key, ())}
    forbidden = {".esp", ".esm", ".esl", ".bsa", ".ba2", ".dll", ".pex"}
    paths, seen = [], set()
    for item in raw:
        if not isinstance(item, str) or "\\" in item:
            raise ModopsError("INVALID_EXCLUDE_FILES: forward-slash relative paths only")
        try:
            normalized = archive_member(item)
        except ModopsError as exc:
            raise ModopsError("INVALID_EXCLUDE_FILES: " + str(exc)) from exc
        incompatible = {archive_member(n).casefold()
                        for n in entry.get("runtime_incompatible_dlls", ())
                        if isinstance(n, str)}
        if normalized.casefold() in incompatible and normalized.casefold() not in declared:
            pass  # catalogue-declared runtime-incompatible DLL may be dropped
        elif (normalized.casefold() in declared or
                Path(normalized).suffix.casefold() in forbidden):
            raise ModopsError("INVALID_EXCLUDE_FILES: required or executable path " +
                              normalized)
        if normalized.casefold() in seen:
            raise ModopsError("INVALID_EXCLUDE_FILES: duplicate path " + normalized)
        seen.add(normalized.casefold())
        paths.append(normalized)
    return paths


def _remove_excluded_files(staged: Path, entry: dict):
    """Delete only existing, fully validated staged files before publication."""
    exclusions = normalized_exclusions(entry)
    if not exclusions:
        return []  # no new staged payload walk for ordinary installs
    files = {}
    for file in staged.rglob("*"):
        if _is_link(file):
            raise ModopsError("EXCLUDE_UNVERIFIED: staged payload contains a link")
        if file.is_file():
            files[file.relative_to(staged).as_posix().casefold()] = file
    selected = []
    for name in exclusions:
        path = files.get(name.casefold())
        if path is None:
            # The new archive no longer ships the undesired asset. Keeping
            # its exclusion in the receipt avoids a perpetual reinstall.
            print("[install] EXCLUDE_FILE_NOT_IN_ARCHIVE: " + name +
                  " (already absent; skip)")
            continue
        selected.append(path)
    for path in selected:
        path.unlink()
    return exclusions


def _excluded_payload_reappeared(folder: Path, entry: dict):
    """Case-insensitive read-only presence test; errors fail closed to reinstall."""
    for relative in normalized_exclusions(entry):
        path = folder
        try:
            for part in relative.split("/"):
                if _is_link(path):
                    return True
                if not path.is_dir():
                    path = None
                    break
                path = next((child for child in path.iterdir()
                             if child.name.casefold() == part.casefold()), None)
                if path is None:
                    break
            if path is not None and (path.exists() or _is_link(path)):
                return True
        except (OSError, ValueError) as exc:
            print(f"[install] {entry['name']}: excluded path unverifiable "
                  f"({type(exc).__name__}: {exc}); reinstalling")
            return True
    return False


def install_transform_plan(entry):
    """Validated (source, destination) pairs of a required catalogue install_transform.

    source_path is archive-relative (it may carry the archive root folder and a
    Data folder); destination_path is Data-relative. Returns [] when absent.
    """
    spec = entry.get("install_transform")
    if not isinstance(spec, dict) or not spec.get("required"):
        return []
    rows = spec.get("file_mappings")
    if not isinstance(rows, list) or not rows:
        raise ModopsError("INVALID_INSTALL_TRANSFORM: required transform needs file_mappings")
    pairs, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ModopsError("INVALID_INSTALL_TRANSFORM: mapping must be an object")
        try:
            source = archive_member(row.get("source_path"))
            destination = archive_member(row.get("destination_path"))
        except ModopsError as exc:
            raise ModopsError("INVALID_INSTALL_TRANSFORM: " + str(exc)) from exc
        if Path(destination).suffix.casefold() in {".esp", ".esm", ".esl", ".dll", ".exe"}:
            raise ModopsError("INVALID_INSTALL_TRANSFORM: executable or plugin destination " +
                              destination)
        if destination.casefold() in seen:
            raise ModopsError("INVALID_INSTALL_TRANSFORM: duplicate destination " + destination)
        seen.add(destination.casefold())
        pairs.append((source, destination))
    return pairs


def install_transform_digest(entry):
    """Receipt value that changes when the routed destinations change; None without one."""
    pairs = install_transform_plan(entry)
    if not pairs:
        return None
    text = "\n".join(sorted(f"{s.casefold()}>{d.casefold()}" for s, d in pairs))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _staged_form(source):
    """Data-relative form of an archive path: from the first real Data subfolder on."""
    parts = source.split("/")
    for index, part in enumerate(parts[:-1]):
        if part.casefold() in DATA_FOLDERS and part.casefold() not in ("data", "fomod"):
            return "/".join(parts[index:])
    return source


def _apply_install_transform(staged: Path, entry: dict):
    """Route the catalogue file_mappings inside the staged tree before publication.

    Moves each source into its destination (e.g. an OAR/CATA folder) and drops
    any other loose hkx left beside the moved sources, so no global replacement
    copy survives. Fails closed when a source is missing and not yet routed.
    """
    pairs = install_transform_plan(entry)
    if not pairs:
        return []
    files = {}
    for file in staged.rglob("*"):
        if _is_link(file):
            raise ModopsError("INSTALL_TRANSFORM_UNVERIFIED: staged payload contains a link")
        if file.is_file():
            files[file.relative_to(staged).as_posix().casefold()] = file
    records, vacated = [], set()
    for source, destination in pairs:
        parts = source.split("/")
        found = None
        for index in range(len(parts)):
            found = files.get("/".join(parts[index:]).casefold())
            if found is not None:
                break
        if found is None:
            if destination.casefold() in files:
                records.append({"destination": destination, "source": None})
                continue
            raise ModopsError(f"INSTALL_TRANSFORM_SOURCE_MISSING: {entry['name']}: {source}")
        target = staged.joinpath(*destination.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        vacated.add(found.parent)
        os.replace(found, target)
        files.pop(found.relative_to(staged).as_posix().casefold(), None)
        files[destination.casefold()] = target
        records.append({"destination": destination,
                        "source": found.relative_to(staged).as_posix()})
    moved = {destination.casefold() for _, destination in pairs}
    for folder in sorted(vacated, key=lambda p: len(p.parts), reverse=True):
        if not folder.is_dir():
            continue
        for leftover in list(folder.iterdir()):
            relative = leftover.relative_to(staged).as_posix()
            if (leftover.is_file() and leftover.suffix.casefold() == ".hkx"
                    and relative.casefold() not in moved):
                leftover.unlink()
                print(f"[install] {entry['name']}: dropped unrouted global copy {relative}")
        if not any(folder.iterdir()):
            folder.rmdir()
    return records


def _install_transform_wrong(folder: Path, entry: dict):
    """True when the installed folder lacks a routed destination or still holds a global copy."""
    pairs = install_transform_plan(entry)
    if not pairs:
        return False
    for source, destination in pairs:
        if _installed_file(folder, destination) is None:
            return True
        staged_form = _staged_form(source)
        if (staged_form.casefold() != destination.casefold()
                and _installed_file(folder, staged_form) is not None):
            return True
    return False


def _installed_file(folder: Path, relative: str):
    """Case-insensitive file lookup below folder; None when missing or unreadable."""
    path = folder
    try:
        for part in relative.split("/"):
            if _is_link(path) or not path.is_dir():
                return None
            path = next((child for child in path.iterdir()
                         if child.name.casefold() == part.casefold()), None)
            if path is None:
                return None
        return path if path.is_file() else None
    except OSError:
        return None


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
    normalized_exclusions(entry)  # validate even without requested omissions
    seen = set()
    for relative in paths:
        parts = archive_member(relative).split("/")
        if relative in entry.get("plugins", []) and len(parts) != 1:
            raise ModopsError(f"{entry['name']}: plugin must be at the mod root: {relative}")
        key = "/".join(parts).casefold()
        if key in seen:
            continue
        seen.add(key)
        current = folder
        if _is_link(current):
            raise ModopsError("payload root is a link")
        for part in parts:
            if not current.is_dir():
                current = None
                break
            current = next((p for p in current.iterdir() if p.name.casefold() == part.casefold()), None)
            if current is None:
                break
            if _is_link(current) or not current.resolve().is_relative_to(folder.resolve()):
                raise ModopsError("payload path contains a link or escapes its root")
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
    receipt = folder / ".modops-install.json"
    if receipt.is_file():
        meta = installed_meta(ctx, entry)
        current_rules = install_rule_inputs(ctx.rules, entry)
        rule_changed = meta.get("install_rule_inputs", {}) != current_rules
        if rule_changed:
            if entry.get("kind") == "nexus":
                archive_names = {name.casefold() for name in (
                    meta.get("archive"), entry.get("archive")) if isinstance(name, str) and name}
                if not any(path.is_file() and path.suffix.lower() in DOWNLOAD_SUFFIXES
                           and path.name.casefold() in archive_names
                           for path in _nexus_watch_files(ctx)):
                    print(f"[install] {entry['name']}: rule change pending archive")
                    rule_changed = False
            if rule_changed:
                # requires_install runs many times per go: report each mod once per run.
                notified = getattr(ctx, "_rules_reinstall_notified", None)
                if notified is None:
                    notified = set()
                    ctx._rules_reinstall_notified = notified
                if entry["name"].casefold() not in notified:
                    print(f"[install] {entry['name']}: install selection rules changed; reinstalling")
                    notified.add(entry["name"].casefold())
                return True
    if entry.get("kind") in ("nexus", "github", "https", "direct"):
        if missing_payload(folder, entry):
            return True
        meta = installed_meta(ctx, entry)
        if sorted(p.casefold() for p in meta.get("excluded", [])) != sorted(
                p.casefold() for p in normalized_exclusions(entry)):
            return True
        if (install_transform_digest(entry) != meta.get("install_transform")
                or _install_transform_wrong(folder, entry)):
            print(f"[install] {entry['name']}: install_transform not applied; "
                  "reinstalling through the CATA routing")
            return True
        if _excluded_payload_reappeared(folder, entry):
            notified = getattr(ctx, "_exclusion_reinstall_notified", None)
            if notified is None:
                notified = set()
                ctx._exclusion_reinstall_notified = notified
            if entry["name"].casefold() not in notified:
                print(f"[install] {entry['name']}: excluded loose asset returned; reinstalling")
                notified.add(entry["name"].casefold())
            return True
        if "reinstall" in entry and meta.get("reinstall") != entry["reinstall"]:
            return True
        if (entry.get("kind") == "nexus" and meta.get("fileid") is not None
                and entry.get("fileid") is not None
                and str(meta["fileid"]) != str(entry["fileid"])):
            return True
    if entry.get("kind") == "github" and not github_folder_intact(folder, entry):
        return True  # emptied or replaced folder; the release downloads without a click
    if entry.get("kind") in ("nexus", "github", "https", "direct"):
        if not getattr(ctx, "acquire_only", False) and repair_flattened_skse(folder):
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
def staging_dir(parent: Path, prefix: str, *, owner=False):
    """Create a unique staging directory that inherits its parent's ACL.

    owner=True records this process (pid and start time) in the directory, so a later go can
    tell a staging directory abandoned by a killed process from one still in use."""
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
        if owner:
            write_json(path / OWNER_SUFFIX, owner_record())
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
                                    capture_output=True, text=True, errors="replace", check=False, creationflags=NO_WINDOW)
            codes[root.name] = result.returncode
        except OSError as exc:
            print(f"[acl] warning: reset failed for {root}: {exc}")
            return
    if any(codes.values()):
        print(f"[acl] warning: reset failed with exit codes {codes}; retry on next elevated go")
        return
    write_json(receipt, {"schema": "modops.acl-reset.v1", "date": now(), "exit_codes": codes})
    print("[acl] reset inheritance under mods (one time)")


def apply_declared_esl_flag_clears(staged: Path, rules: dict, entry: dict):
    """Clear only a declared TES4 light flag in an unpublished install copy."""
    from modops_compat import _plugin_header

    key = f"{entry.get('modid')}:{entry.get('fileid')}"
    names = rules.get("clear_esl_flags", {}).get(key, [])
    if not isinstance(names, list) or any(
            not isinstance(name, str) or name != Path(name).name or
            not name.casefold().endswith(".esp") or "/" in name or "\\" in name
            for name in names):
        raise ModopsError(f"{entry['name']}: invalid clear_esl_flags rule")
    changed = []
    for name in names:
        path = safe_target(staged, name, source=True)
        if not path.is_file():
            raise ModopsError(f"{entry['name']}: declared ESL flag target missing: {name}")
        before = path.read_bytes()
        try:
            info = _plugin_header(path)
        except (OSError, ValueError, struct.error) as exc:
            raise ModopsError(f"{entry['name']}: invalid TES4 for {name}: {exc}") from exc
        original = info["flags"]
        after_flags = original & ~0x200
        if after_flags != original:
            after = bytearray(before)
            struct.pack_into("<I", after, 8, after_flags)
            atomic_replace_bytes(path, bytes(after), make_parents=False, durable=True)
        verified = path.read_bytes()
        if (_plugin_header(path)["flags"] != after_flags or
                verified[:8] != before[:8] or verified[12:] != before[12:]):
            raise ModopsError(f"{entry['name']}: TES4 ESL flag verification failed for {name}")
        changed.append({"plugin": path.name, "before_sha256": hashlib.sha256(before).hexdigest(),
                        "after_sha256": hashlib.sha256(verified).hexdigest(),
                        "before_flags": original, "after_flags": after_flags,
                        "changed": bool(original & 0x200)})
    return changed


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
    with staging_dir(ctx.mo2 / "mods", ".modops-stage-", owner=True) as temp:
        unpacked, staged = temp / "unpacked", temp / "staged"
        extract(archive, unpacked, ctx.seven_zip)
        staged.mkdir()
        choices = assemble_fomod(unpacked, staged, ctx.rules, entry,
                                 active_file=lambda rel: fomod_file_active(ctx, rel),
                                 installed_file=lambda rel: fomod_file_installed(ctx, rel))
        excluded = _remove_excluded_files(staged, entry)
        transformed = _apply_install_transform(staged, entry)
        esl_clears = apply_declared_esl_flag_clears(staged, ctx.rules, entry)
        if choices:
            print(f"  {name}: FOMOD " + "; ".join(choices))
        if not any(p.is_file() for p in staged.rglob("*")):
            raise ModopsError(f"{name}: empty install")
        write_json(staged / ".modops-install.json", {
            "name": name, "kind": entry.get("kind"), "modid": entry.get("modid"),
            "fileid": entry.get("fileid"), "version": entry.get("version"),
            "archive": archive.name, "sha256": digest, "fomod": choices,
            "reinstall": entry.get("reinstall"), "excluded": excluded,
            "install_transform": install_transform_digest(entry),
            "transformed": transformed,
            "esl_flag_clears": esl_clears,
            "install_rule_inputs": install_rule_inputs(ctx.rules, entry),
        })
        # The old folder moves aside into the staging directory instead of being deleted in
        # place: a kill can then never leave a half-deleted folder that still holds its receipt.
        previous = temp / "previous"
        if target.exists():
            os.replace(target, previous)
        try:
            os.replace(staged, target)
        except BaseException:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise
    # Small atomic receipt per mod allows 3000+ installs to resume.
    identity = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:20]
    state = ctx.mo2 / "modops" / "states" / (identity + ".json")
    write_json(state, {"schema": "modops.install-state.v1", "status": "COMPLETE",
                       "name": name, "version": entry.get("version", ""),
                       "archive_sha256": digest})
    print(f"[install] {name}: SHA256 {digest[:12]}...")
    retain_in_cache(ctx, entry, archive, digest)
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


def nexus_click_page(entries, output: Path, *, arrived=(), optional=(), compat_candidates=(),
                     needs_fomod_pin=(), cache_roots=(), cache_groups=("required", "compat", "4k")):
    """The one owner click page: archives still missing (each once), compatibility patches and
    optional 4K upgrades, written by modops_owner_click.write_owner_page. Every writer
    (acquire, add, compatibility publish) comes through here."""
    import modops_owner_click as owner_click
    try:
        owner_click.write_owner_page(
            output, required=list(entries), optional_4k=list(optional),
            compat_candidates=list(compat_candidates), needs_fomod_pin=list(needs_fomod_pin),
            cache_roots=list(cache_roots), arrived=set(arrived), cache_groups=cache_groups)
    except ValueError as exc:
        raise ModopsError(str(exc)) from exc
    return output


def write_owner_click_page(ctx, entries, arrived=()):
    """acquire's page writer: required rows from `entries`, the 4K list of this run, and the
    compatibility rows the go stage saved."""
    import modops_owner_click as owner_click
    return owner_click.write_page_with_state(
        ctx, entries, arrived=arrived, optional=getattr(ctx, "_texture_optional", None))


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
    """Use LOOT only on proven success; otherwise retain deterministic order."""
    from modops_stability import LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN, loot_remember, loot_reuse
    try:  # a missing, unreadable or partial receipt is simply a LOOT run
        reused, state = loot_reuse(ctx)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        reused, state = None, {"reason": "receipt unusable: " + type(exc).__name__}
    if reused is not None:
        record_tool(ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged")
        return reused
    try:
        result = loot_sort(ctx)
    except (ValueError, ModopsError, OSError) as exc:
        # LootCleanupError deliberately propagates: owned process cleanup is a hard gate.
        result = {"status": "FALLBACK", "reason": str(exc)}
    if result.get("status") == "PASS":
        record_tool(ctx, "LOOT", "RAN", state["reason"])
        if "fingerprint" in state:
            loot_remember(ctx, state, result)
        return result
    record_tool(ctx, "LOOT", "RAN", state["reason"] + "; no PASS, no receipt")
    result = dict(result)
    result["status"] = "FALLBACK"
    result.setdefault("reason", "LOOT sort completion not verified")
    result.setdefault("windows", [])
    result.setdefault("log_errors", [])
    result.setdefault("log_tail", [])
    result.setdefault("masterlist", {
        "commit": LOOT_MASTERLIST_PIN["commit"], "sha256": LOOT_MASTERLIST_PIN["sha256"]})
    result.setdefault("prelude", {
        "commit": LOOT_PRELUDE_PIN["commit"], "sha256": LOOT_PRELUDE_PIN["sha256"]})
    note = ("load order unchanged; LOOT completion unverified"
            if result.get("reason_code") == "UNCHANGED_UNVERIFIED"
            else "deterministic load order kept (not LOOT-sorted)")
    print(f"[loot] FALLBACK: {result['reason']}; {note}")
    return result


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
                          "(error 5); run go from a normal terminal or double-click DragonBreak.exe")


def _nexus_watch_files(ctx: Context, *, include_browser=True):
    """Writable downloads, optional read-only cache, then browser Downloads."""
    folders = [ctx.downloads]
    cache = getattr(ctx, "download_cache", None)
    if cache is not None:
        folders.append(cache)
    if include_browser:
        browser = Path(os.environ.get("MODOPS_BROWSER_DOWNLOADS") or Path.home() / "Downloads")
        if browser.is_dir():
            folders.append(browser)
    seen = set()
    for folder in folders:
        if folder.is_dir() and folder.resolve() not in seen:
            seen.add(folder.resolve())
            yield from folder.iterdir()


def _in_download_cache(ctx: Context, path: Path):
    cache = getattr(ctx, "download_cache", None)
    if cache is None:
        return False
    root = cache.resolve()
    return path.parent.resolve().is_relative_to(root) or path.resolve().is_relative_to(root)


def _verified_cache_archive(ctx: Context, filename: str, expected: str):
    """Return a source only after its pinned SHA256 matches, without modifying it."""
    cache = getattr(ctx, "download_cache", None)
    if cache is None or not expected:
        return None
    path = cache / archive_name(filename)
    if path.is_file():
        try:
            check_hash(path, expected)
            return path
        except (ModopsError, OSError):
            row = cache_index(cache).get(path.name)
            # Only a file ModOps itself kept may move; owner files stay as they are.
            if (isinstance(row, dict) and row.get("sha256")
                    and not getattr(ctx, "acquire_only", False)):
                _quarantine_cache_row(cache, path, "SHA256 differs from cache index")
    return None


def scheduled_provider_names(ctx: Context, entries):
    """Names of entries still to install whose verified archive is already in the cache.

    Read-only; used so providers installed later in the same go run do not look
    absent to the pre-install requirement closure.
    """
    names = set()
    cache = getattr(ctx, "download_cache", None)
    if cache is None:
        return names
    rows = cache_index(cache)
    for e in entries:
        try:
            if not requires_install(ctx, e):
                continue
            kind = e.get("kind")
            if kind == "nexus":
                key = (int(e["modid"]), int(e["fileid"]))
                for filename, row in rows.items():
                    if (not isinstance(row, dict) or row.get("kind") != "nexus"
                            or (int(row.get("modid", -1)), int(row.get("fileid", -1))) != key):
                        continue
                    path = cache / Path(filename).name
                    if (path.is_file() and path.stat().st_size == row.get("size")
                            and sha256(path) == row.get("sha256")
                            and md5(path) == row.get("md5")):
                        names.add(e["name"].casefold())
                        break
            elif kind in ("github", "https", "direct") and e.get("sha256"):
                if _verified_cache_archive(ctx, e["archive"], e["sha256"]) is not None:
                    names.add(e["name"].casefold())
        except (ModopsError, OSError, KeyError, TypeError, ValueError):
            continue
    return names


def cache_index(cache: Path):
    """Archives ModOps kept in the cache: name -> size, hashes and Nexus IDs."""
    path = cache / CACHE_INDEX
    try:
        data = load_json(path) if path.is_file() else {}
    except (OSError, ValueError):
        data = {}
    rows = data.get("archives") if isinstance(data, dict) else None
    return dict(rows) if isinstance(rows, dict) else {}


def _write_cache_index(cache: Path, rows):
    write_json(cache / CACHE_INDEX, {"schema": "dbw.archive-cache.v1", "archives": rows})


def quarantine_file(path: Path, root: Path, reason: str):
    """Move a bad or stale download aside under <root>/.dbw-quarantine; never delete it."""
    folder = root / QUARANTINE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    target, index = folder / path.name, 0
    while target.exists():
        index += 1
        target = folder / f"{path.stem}-{index}{path.suffix}"
    os.replace(path, target)
    log = folder / "quarantine.json"
    try:
        rows = load_json(log) if log.is_file() else []
    except (OSError, ValueError):
        rows = []
    rows = rows if isinstance(rows, list) else []
    rows.append({"file": target.name, "from": str(path), "reason": reason,
                 "time": dt.datetime.now().astimezone().isoformat(timespec="seconds")})
    write_json(log, rows)
    print(f"[cache] quarantined {path.name}: {reason}")
    return target


def _quarantine_cache_row(cache: Path, path: Path, reason: str):
    try:
        quarantine_file(path, cache, reason)
    except OSError as exc:
        print(f"[cache] WARNING: could not quarantine {path.name}: {type(exc).__name__}")
        return
    rows = cache_index(cache)
    if rows.pop(path.name, None) is not None:
        _write_cache_index(cache, rows)


def sweep_partial_downloads(ctx: Context, now=None):
    """Quarantine stale partial downloads in ModOps folders; only count browser ones."""
    now = time.time() if now is None else now
    roots = [ctx.downloads]
    if getattr(ctx, "download_cache", None) is not None:
        roots.append(ctx.download_cache)
    moved = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir()):
            if not path.is_file() or not path.name.lower().endswith(PARTIAL_SUFFIXES):
                continue
            try:
                if now - path.stat().st_mtime < PARTIAL_STALE_SECONDS:
                    continue  # may still be downloading
                moved.append(quarantine_file(path, root, "stale partial download"))
            except OSError:
                continue
    browser = Path(os.environ.get("MODOPS_BROWSER_DOWNLOADS") or Path.home() / "Downloads")
    if browser.is_dir():
        partial = sum(1 for p in browser.iterdir()
                      if p.is_file() and p.name.lower().endswith(PARTIAL_SUFFIXES))
        if partial:
            print(f"[acquire] ignoring {partial} unfinished browser download(s)")
    return moved


def _quarantine_bad_download(path: Path, expected: str):
    """A writable download with the pinned name but wrong bytes is moved aside."""
    if (not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected.lower())
            or not path.is_file()):
        return
    try:
        check_hash(path, expected)
    except ModopsError:
        quarantine_file(path, path.parent, "SHA256 mismatch")


def retain_in_cache(ctx: Context, entry: dict, archive: Path, digest: str):
    """Keep a verified, installed archive in the cache: hardlink, else checked copy."""
    cache = getattr(ctx, "download_cache", None)
    if (cache is None or getattr(ctx, "acquire_only", False)
            or getattr(ctx, "dry", False)):
        return None
    source_in_cache = _in_download_cache(ctx, archive)
    nexus = entry.get("kind") == "nexus"
    try:
        size = archive.stat().st_size
        # Owner-populated cache files must be indexed after a verified install,
        # but must never be copied, relinked, renamed or replaced in place.
        if source_in_cache and (archive.parent.resolve() != cache.resolve()
                                or sha256(archive) != digest):
            print(f"[cache] WARNING: refusing unverified cache source {archive.name}")
            return None
        cache.mkdir(parents=True, exist_ok=True)
        target = cache / archive.name
        if target.exists() and nexus and not (
                target.is_file() and target.stat().st_size == size and sha256(target) == digest):
            target = cache / f"{archive.stem}-{digest[:12]}{archive.suffix}"
        if target.exists():
            if not (target.is_file() and target.stat().st_size == size
                    and sha256(target) == digest):
                print(f"[cache] WARNING: {target.name} differs in cache; not replaced")
                return None
            method = "already cached"
        else:
            temp = target.with_name(target.name + ".dbw-tmp")
            temp.unlink(missing_ok=True)
            try:
                os.link(archive, temp)
                method = "hardlink"
            except OSError:
                if shutil.disk_usage(cache).free < size + CACHE_RESERVE_BYTES:
                    print(f"[cache] WARNING: not enough free space to keep {archive.name}")
                    return None
                shutil.copyfile(archive, temp)
                method = "copy"
                if sha256(temp) != digest:
                    temp.unlink(missing_ok=True)
                    raise ModopsError("cache copy SHA256 mismatch")
            os.replace(temp, target)
        row = {"name": entry["name"], "kind": entry.get("kind"), "size": size, "sha256": digest}
        if nexus:
            row.update(md5=getattr(ctx, "verified_nexus_md5", {}).get(entry["name"]) or md5(target),
                       modid=int(entry["modid"]), fileid=int(entry["fileid"]))
        rows = cache_index(cache)
        if rows.get(target.name) != row:
            rows[target.name] = row
            _write_cache_index(cache, rows)
        print(f"[cache] kept {target.name} ({method})")
        return target
    except (OSError, ModopsError, ValueError) as exc:
        print(f"[cache] WARNING: could not keep {archive.name}: {type(exc).__name__}")
        return None


def open_click_page(page, browser=None):
    """Open the Nexus click page on the owner's desktop; True once it has been tried."""
    opener = getattr(os, "startfile", None)
    if opener is None or os.environ.get("DBW_NO_OPEN_PAGES") == "1":
        return False
    print(f"[acquire] opening {page}; click each file, go continues automatically")
    if browser:
        exe = Path(str(browser))
        if exe.is_absolute() and exe.suffix.lower() == ".exe" and exe.is_file():
            with contextlib.suppress(OSError):
                subprocess.Popen([str(browser), Path(page).resolve().as_uri()], shell=False,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True, creationflags=NO_WINDOW)
                return True
        else:
            print(f"[acquire] WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
    with contextlib.suppress(OSError):
        opener(str(page))
    return True

def resolve_nexus(ctx: Context, entries, wait_seconds=None, excluded=(), *,
                  on_ready=None, inventory_only=False, write_page=True):
    """Watch MD5-verified Nexus archives; inventory mode returns partial matches."""
    if inventory_only and on_ready is not None:
        raise ModopsError("acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    pending = {}
    for entry in entries:
        pending.setdefault((int(entry["modid"]), int(entry["fileid"])), []).append(entry)
    if not pending:
        return {}
    resolved = {}
    verified = {}
    ctx.verified_nexus_md5 = {}
    excluded = {str(Path(x).resolve()).casefold() for x in excluded}
    cache_path=ctx.downloads/".modops-nexus-cache.json"
    try:
        cache=load_json(cache_path) if cache_path.is_file() else {}
        if not isinstance(cache,dict):cache={}
    except (OSError,ValueError):cache={}
    print(f"[acquire] {len(entries)} Nexus files; manual download only")
    if not inventory_only:
        sweep_partial_downloads(ctx)
    store = getattr(ctx, "download_cache", None)
    store_rows = cache_index(store) if store is not None else {}
    # Resolve indexed Nexus hits before scanning unrelated downloads or requesting
    # fileHash metadata. Both hashes and size must match the previously verified row.
    for filename, row in store_rows.items():
        if (not isinstance(filename, str) or Path(filename).name != filename
                or "/" in filename or "\\" in filename or not isinstance(row, dict)
                or row.get("kind") != "nexus"):
            continue
        try:
            key = (int(row["modid"]), int(row["fileid"]))
        except (KeyError, TypeError, ValueError):
            continue
        if key not in pending or key in resolved:
            continue
        expected_sha, expected_md5 = row.get("sha256"), row.get("md5")
        if (not isinstance(expected_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
                or not isinstance(expected_md5, str)
                or not re.fullmatch(r"[0-9a-f]{32}", expected_md5)):
            continue
        path = store / filename
        if not path.is_file() or str(path.resolve()).casefold() in excluded:
            continue
        try:
            if (path.stat().st_size != row.get("size")
                    or sha256(path) != expected_sha or md5(path) != expected_md5):
                if not inventory_only:
                    _quarantine_cache_row(store, path, "hash or size differs from cache index")
                continue
        except OSError:
            continue
        resolved[key], verified[key] = path, expected_md5
        for entry in pending[key]:
            ctx.verified_nexus_md5[entry["name"]] = expected_md5
            if on_ready is not None:
                on_ready(entry, path)
    if len(resolved) == len(pending):
        if write_page:
            write_owner_click_page(ctx, entries, resolved)
        for key, path in resolved.items():
            if md5(path) != verified[key]:
                raise ModopsError(f"{path.name}: MD5 changed during download monitoring")
        return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows}
    # Refresh rows after any quarantine or install callback changed the index.
    store_rows = cache_index(store) if store is not None else {}
    # MD5 -> exact Nexus IDs recorded when ModOps kept the archive, so a reinstall
    # from the cache needs neither a click nor a metadata request.
    known_md5 = {}
    for row in store_rows.values():
        if (isinstance(row, dict) and row.get("kind") == "nexus"
                and isinstance(row.get("md5"), str)
                and re.fullmatch(r"[0-9a-f]{32}", row["md5"])):
            with contextlib.suppress(KeyError, TypeError, ValueError):
                known_md5.setdefault(row["md5"], []).append(
                    {"modId": int(row["modid"]), "fileId": int(row["fileid"])})
    pending_names = {str(e.get("archive") or "").casefold()
                     for rows in pending.values() for e in rows} - {""}
    deadline=(time.monotonic()+wait_seconds) if wait_seconds is not None else None
    last_missing=None
    last_page_missing=None
    opened=False
    while len(resolved)<len(pending):
        archive_by_digest={}
        changed=False
        sources = (_nexus_watch_files(ctx, include_browser=False)
                   if inventory_only else _nexus_watch_files(ctx))
        for path in sources:
            if (path.suffix.lower() not in DOWNLOAD_SUFFIXES
                    or str(path.resolve()).casefold() in excluded
                    or not path.is_file()):continue
            cache_row = store_rows.get(path.name) if _in_download_cache(ctx, path) else None
            if isinstance(cache_row, dict) and cache_row.get("kind") not in (None, "nexus"):
                continue  # Direct-source cache archives are not Nexus candidates.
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
            row=cache_row
            if (isinstance(row,dict) and row.get("md5") and row["md5"]!=record["md5"]
                    and not inventory_only):
                _quarantine_cache_row(store,path,"MD5 differs from cache index")
                continue
            if record.get("matches") is None and record["md5"] in known_md5:
                record["matches"]=known_md5[record["md5"]]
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
                if (not inventory_only and cache[identity].get("matches") == []
                        and archive.name.casefold() in pending_names
                        and archive.parent.resolve() == ctx.downloads.resolve()):
                    # The catalogue's exact file name, but bytes Nexus does not know.
                    with contextlib.suppress(OSError):
                        quarantine_file(archive, ctx.downloads, "MD5 unknown to Nexus")
                    continue
                keys = []
                for match in cache[identity].get("matches") or []:
                    key = (int(match.get("modId",-1)), int(match.get("fileId",-1)))
                    if key in pending and key not in resolved and key not in keys:
                        keys.append(key)
                if not keys:
                    continue
                # Cached metadata is only a hint: verify the bytes before handoff.
                if md5(archive) != digest:
                    raise ModopsError(f"{archive.name}: MD5 changed during download monitoring")
                if (not inventory_only and archive.parent.resolve() != ctx.downloads.resolve()
                        and not _in_download_cache(ctx, archive)):
                    target = ctx.downloads / archive.name
                    if target.exists():
                        index = 0
                        while target.exists():
                            index += 1
                            target = ctx.downloads / f"{archive.stem}-{digest[:12]}-{index}{archive.suffix}"
                    shutil.move(str(archive), str(target))
                    archive = target
                    if md5(archive) != digest:
                        raise ModopsError(f"{archive.name}: MD5 changed during download monitoring")
                for key in keys:
                    resolved[key] = archive
                    verified[key] = digest
                    for entry in pending[key]:
                        ctx.verified_nexus_md5[entry["name"]] = digest
                        if on_ready is not None:
                            on_ready(entry, archive)
        if changed:
            # Simple bounded cache: obsolete keys are discarded at the next write.
            active={ident for paths in archive_by_digest.values() for _,ident in paths}
            write_json(cache_path,{k:v for k,v in cache.items() if k in active})
        missing=set(pending)-set(resolved)
        if missing != last_missing:
            print(f"[acquire] identified {len(resolved)}/{len(pending)} Nexus archives by MD5")
            last_missing=missing
        page=ctx.downloads/"modops-nexus-click.html"
        if last_page_missing is None or missing != last_page_missing:
            # Full-page progress includes verified and still-missing entries,
            # including the final MD5-verified arrival.
            if write_page:
                write_owner_click_page(ctx, entries, resolved)
            last_page_missing = set(missing)
        if not missing:
            # Recheck the final handoff as well as install_one's pre-extraction check.
            for key, archive in resolved.items():
                if md5(archive) != verified[key]:
                    raise ModopsError(f"{archive.name}: MD5 changed during download monitoring")
            return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows}
        if not opened:
            # Every wait that needs owner clicks (GUI, service, acquire-only) shows the page once.
            opened = write_page and open_click_page(page, getattr(ctx, "browser", None))
        if deadline is not None and time.monotonic()>=deadline:
            if inventory_only:
                return {entry["name"]: resolved[key]
                        for key, rows in pending.items() for entry in rows if key in resolved}
            raise ModopsError(f"waiting for {len(missing)} manually clicked Nexus downloads; open {page} and rerun")
        time.sleep(min(5, max(0, deadline - time.monotonic()))
                   if inventory_only and deadline is not None else 5)
    return {}

def acquire(ctx: Context, entries, *, wait_seconds=None, force=False, on_ready=None,
            inventory_only=False):
    """Acquire archives, or inspect existing verified sources without installing."""
    if inventory_only and on_ready is not None:
        raise ModopsError("acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    ctx.downloads.mkdir(parents=True, exist_ok=True)
    acquired, nexus = {}, []
    for e in entries:
        if not force and not requires_install(ctx, e):
            continue
        kind = e.get("kind")
        if kind == "nexus":
            nexus.append(exact_nexus_file(e))
        elif inventory_only and kind in ("github", "https", "direct"):
            # Unattended sources are fetched into the writable downloads folder
            # (never installed) and accepted only after the pinned SHA256 matches.
            try:
                expected = e.get("sha256")
                asset = None
                if kind == "github" and not expected:
                    asset = github_asset(e["repo"], e["tag"], e["archive"])
                    expected = asset["sha256"]
                if not expected:
                    raise ModopsError(f"{e['name']}: direct source requires pinned SHA256")
                cached = _verified_cache_archive(ctx, e["archive"], expected)
                path = ctx.downloads / archive_name(e["archive"])
                if cached is not None:
                    acquired[e["name"]] = cached
                    continue
                if path.is_file():
                    try:
                        check_hash(path, expected)
                    except (ModopsError, OSError):
                        pass
                    else:
                        acquired[e["name"]] = path
                        continue
                if kind == "github":
                    asset = asset or github_asset(e["repo"], e["tag"], e["archive"])
                    url = asset["url"]
                else:
                    url = e["url"]
                acquired[e["name"]] = download_verified(url, path, expected)
            except (ModopsError, OSError, KeyError) as exc:
                print(f"[acquire-only] FETCH-FAILED entry={e['name']} kind={kind} "
                      f"reason={type(exc).__name__}: {exc}")
        elif kind == "github":
            expected = e.get("sha256")
            cached = _verified_cache_archive(ctx, e["archive"], expected)
            if cached is not None:
                acquired[e["name"]] = cached
                continue
            asset = github_asset(e["repo"], e["tag"], e["archive"])
            expected = expected or asset["sha256"]
            cached = _verified_cache_archive(ctx, e["archive"], expected)
            path = ctx.downloads / archive_name(e["archive"])
            if cached is None:
                _quarantine_bad_download(path, expected)
            acquired[e["name"]] = cached or download_verified(asset["url"], path, expected)
        elif kind in ("https", "direct"):
            expected = e.get("sha256")
            if not expected:
                raise ModopsError(f"{e['name']}: direct source requires pinned SHA256")
            cached = _verified_cache_archive(ctx, e["archive"], expected)
            path = ctx.downloads / archive_name(e["archive"])
            if cached is None:
                _quarantine_bad_download(path, expected)
            acquired[e["name"]] = cached or download_verified(e["url"], path, expected)
        elif kind in ("local", "translation", "generated"):
            print(f"[acquire] {kind} entry supplied locally or generated: {e['name']}")
        else:
            raise ModopsError(f"{e['name']}: unsupported source kind {kind}")
    if inventory_only:
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds,
                                      excluded=set(acquired.values()), inventory_only=True))
        return acquired
    if on_ready is not None:
        for entry in entries:
            if entry["name"] in acquired:
                on_ready(entry, acquired[entry["name"]])
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds,
                                     excluded=set(acquired.values()), on_ready=on_ready))
    else:
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds,
                                     excluded=set(acquired.values())))
    return acquired




def _record_backup_completion(ctx: Context, backup: Path, lease, created_identity):
    if lease is None:
        return
    current = require_desktop_lease("backup_completion")
    if current is None or any(current[key] != lease[key] for key in
                              ("run_id", "attempt_id", "session_id", "pid", "start_filetime")):
        raise RuntimeError("Desktop lease changed while creating a backup")
    completed = backup_completion_identity(backup)
    if any(completed[key] != value for key, value in created_identity.items()):
        raise RuntimeError(f"Backup identity changed after creation: {backup}")
    if not hasattr(ctx, "_backup_completions"):
        ctx._backup_completions = {}
    ctx._backup_completions[backup.name] = {
        **completed,
        "run_id": lease["run_id"],
        "attempt_id": lease["attempt_id"],
        "product_sha256": sha256(Path(__file__)),
    }


def snapshot(ctx: Context, mods=(), game_files=(), mod_files=(), include_profile=True):
    """Only affected profile, INIs, root files and modified mod folders/files."""
    lease = require_desktop_lease("snapshot_start")
    stamp = now()
    target = ctx.backup / f"snapshot-{stamp}-{os.urandom(3).hex()}"
    target.mkdir(parents=True, exist_ok=False)
    created_identity = backup_directory_identity(target) if lease is not None else None
    roots = {"profile": str(ctx.mo2 / "profiles"),
             "ini": str(ctx.ini), "game": str(ctx.game or ""),
             "mods": str(ctx.mo2 / "mods"), "states": str(ctx.mo2 / "modops" / "states")}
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
        identity = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:20]
        take("states", identity + ".json")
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
    _record_backup_completion(ctx, target, lease, created_identity)
    print(f"[snapshot] {target} ({len(records)} paths)")
    return target


def restore(snapshot_dir: Path, keep=None):
    """Full restore of a snapshot. keep(record, dest, payload) is used only by the go-failure
    path: records it accepts are left as they are (completed installs from the failed run)."""
    import modops_worldqa
    manifest = load_json(snapshot_dir / "manifest.json")
    if manifest.get("schema") != "modops.minimal-snapshot.v1":
        raise ModopsError("not a minimal snapshot")
    items = []
    roots = manifest["roots"]
    for i, rec in enumerate(manifest["records"]):
        if rec["root"] not in ("profile", "ini", "game", "mods", "states"):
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
        if keep is not None and keep(rec, dest, payload):
            continue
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
    kept = sum(1 for rec, dest, payload in items if keep is not None and keep(rec, dest, payload))
    safe_go_failure_notice(f"[restore] {len(items) - kept} paths from {snapshot_dir}")
    return len(items) - kept


def backup_saves(ctx: Context):
    lease = require_desktop_lease("save_backup_start")
    backup = ctx.backup / f"saves-{now()}-{os.urandom(3).hex()}"
    backup.mkdir(parents=True, exist_ok=False)
    created_identity = backup_directory_identity(backup) if lease is not None else None
    sources = (ctx.ini / "Saves", ctx.profile_dir / "saves")
    count = 0
    for index, folder in enumerate(sources):
        if folder.is_dir():
            dst = backup / ("formal" if index == 0 else "profile")
            shutil.copytree(folder, dst)
            count += sum(p.is_file() for p in dst.rglob("*"))
    write_json(backup / "manifest.json",
               {"schema": "modops.minimal-save-backup.v1", "count": count,
                "sources": [str(p) for p in sources if p.is_dir()]})
    _record_backup_completion(ctx, backup, lease, created_identity)
    print(f"[saves] backed up {count} files to {backup}")
    return backup


class WerCloneObserved(ModopsError):
    """A Windows Error Reporting dump clone of the game is alive: crash evidence.

    Raised by GameLaunchBudget.observe so every caller fails closed; world QA's
    check() catches it and ends the run as a crash."""
    def __init__(self, records):
        self.records = list(records)
        super().__init__("WER dump clone of the game observed (game crashed): "
                         + json.dumps(self.records, ensure_ascii=True, default=str))


def _process_creation_time(value):
    """Datetime from a CIM CreationDate ('/Date(ms)/' or ISO text); None if unknown."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d+)?\)/", value.strip())
    if m:
        return int(m.group(1)) / 1000.0
    try:
        return dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
    except (ValueError, OSError, OverflowError):
        return None


class GameLaunchBudget:
    """One SKSE launch request and one new Skyrim PID per live go invocation."""
    def __init__(self):
        self.launch_attempts = 0
        self.game_pids = set()
        self.backup = None
        self.wer_clones = []     # crash evidence: Windows Error Reporting dump clones
        self.details_fn = None   # injectable process-details lookup (tests)
        self._live_clones = set()  # clone PIDs seen in the latest observation

    def _wer_clone_records(self, fresh):
        """Records for `fresh` PIDs if every one is a WER dump clone of an authorized game PID.

        A clone is a SkyrimSE.exe whose parent is an already authorized game PID and
        whose ExecutablePath is null. Returns None (stay strict) when any PID is not
        provably a clone or the lookup fails."""
        try:
            fn = self.details_fn
            if fn is None:
                from modops_stability import skyrim_process_details as fn
            rows = fn(set(fresh) | set(self.game_pids))
        except Exception:
            return None
        found = {}
        for row in rows if isinstance(rows, (list, tuple)) else []:
            if isinstance(row, dict) and type(row.get("ProcessId")) is int:
                found[row["ProcessId"]] = row
        records = []
        for pid in sorted(fresh):
            row = found.get(pid)
            if (row is None or "detail" in row or type(row.get("ParentProcessId")) is not int
                    or row["ParentProcessId"] not in self.game_pids
                    or row.get("ExecutablePath") not in (None, "")
                    or row.get("CommandLine") not in (None, "")):
                return None
            born = _process_creation_time(row.get("CreationDate"))
            parent_born = _process_creation_time(
                (found.get(row["ParentProcessId"]) or {}).get("CreationDate"))
            if born is not None and parent_born is not None and born <= parent_born:
                return None
            records.append({"pid": pid, "parent": row["ParentProcessId"],
                            "creation": row.get("CreationDate")})
        return records

    def claim(self):
        if self.launch_attempts:
            raise ModopsError("single-launch budget exhausted: second SKSE launch refused")
        if self.backup is None or not (Path(self.backup) / "manifest.json").is_file():
            raise ModopsError("single-launch backup receipt missing before SKSE launch")
        self.launch_attempts = 1

    def observe(self, pids):
        for pid in pids:
            if type(pid) is not int or pid <= 0:
                raise ModopsError("invalid Skyrim PID in single-launch receipt")
        seen = set(pids)
        self._live_clones &= seen  # a clone that is gone loses its exemption
        fresh = seen - self.game_pids - self._live_clones
        if fresh and self.game_pids:
            clones = self._wer_clone_records(fresh)
            if clones is not None:
                self.wer_clones.extend(clones)
                self._live_clones |= {c["pid"] for c in clones}
                fresh = set()
        self.game_pids.update(fresh)
        if len(self.game_pids) > 1:
            detail = ""
            try:
                from modops_stability import skyrim_process_details
                detail = " details=" + json.dumps(
                    skyrim_process_details(self.game_pids), ensure_ascii=True, default=str)
            except Exception as exc:  # evidence only; the guard itself stays strict
                detail = f" details=UNAVAILABLE({type(exc).__name__})"
            raise ModopsError("single-launch budget violated: multiple Skyrim PIDs "
                              + str(sorted(self.game_pids)) + detail)
        if self.game_pids and not self.launch_attempts:
            raise ModopsError("Skyrim observed without SKSE launch authorization")
        if self._live_clones:
            raise WerCloneObserved([c for c in self.wer_clones if c["pid"] in self._live_clones])

    def record(self):
        return {"launch_attempts": self.launch_attempts,
                "game_pids": sorted(self.game_pids),
                "wer_clones": list(self.wer_clones)}


def game_save_backup(ctx):
    """One verified backup before the game Popen; standalone commands unchanged."""
    budget = getattr(ctx, "_go_launch_budget", None)
    if budget is None:
        return backup_saves(ctx)
    if budget.backup is None:
        path = backup_saves(ctx)
        if not (Path(path) / "manifest.json").is_file():
            raise ModopsError("game backup manifest missing; refusing SKSE launch")
        budget.backup = Path(path)
    return budget.backup


def game_launch_claim(ctx):
    import modops_hostlock
    try:
        modops_hostlock.guard_game_launch()
    except modops_hostlock.HostLockError as exc:
        raise ModopsError(str(exc)) from None
    budget = getattr(ctx, "_go_launch_budget", None)
    if budget is not None:
        budget.claim()


def game_pid_observed(ctx, pids):
    budget = getattr(ctx, "_go_launch_budget", None)
    if budget is not None:
        budget.observe(pids)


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
    selected = {name.casefold(): name for name in mods}
    dependencies = {e["name"]: list(dict.fromkeys(
        selected[d.casefold()]
        for key in ("dependencies", "requires", "patch_for") for d in e.get(key, [])
        if d.casefold() in selected)) for e in entries}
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


def sort_plugins(ctx: Context, entries, mod_order=None, previous=None):
    """Sort plugin masters from the winning copies under highest-first mod priority.

    `previous` (an existing load order, earliest first) keeps every listed plugin in that
    relative order wherever its masters allow; unlisted plugins follow in the computed order.
    """
    by_name = {entry["name"].casefold(): entry for entry in entries}
    fallback = sort_mods(entries)
    selected = [by_name[name.casefold()]["name"] for name in (mod_order or ())
                if name.casefold() in by_name]
    present = {name.casefold() for name in selected}
    sorted_mod_names = selected + [name for name in fallback if name.casefold() not in present]
    priority = {name: i for i, name in enumerate(sorted_mod_names)}
    low_first = [by_name[name.casefold()] for name in reversed(sorted_mod_names)]
    rows = observed_plugins(ctx, low_first)
    masters = {}
    for key, (name, file, index) in rows.items():
        masters[key] = [m.casefold() for m in plugin_masters(file)
                        if m.casefold() in rows]
    rank = {}
    master_flags = {}
    previous_pos = {}
    for name in previous or ():
        previous_pos.setdefault(name.casefold(), len(previous_pos))
    from modops_conflicts import hoisted_plugins, is_master_plugin
    hoisted = hoisted_plugins([name for name, _, _ in rows.values()],
                              {key: {"path": file} for key, (_, file, _) in rows.items()}, master_flags)
    for key, (name, file, index) in rows.items():
        # ESMs before ordinary plugins while retaining TES4 MAST dependencies.
        cls = (0 if name in BASE_MASTERS else
               1 if key in hoisted or is_master_plugin(name, file, master_flags) else 2)
        rank[key] = (cls, previous_pos.get(key, len(previous_pos)),
                     priority.get(low_first[index]["name"], index) if index >= 0 else -1,
                     name.casefold())
    from modops_sort import sort_plugin_order
    try:
        order = sort_plugin_order(list(rows), masters, rank=rank)
    except ValueError as exc:
        raise ModopsError(f"plugin master sort failed: {exc}") from exc
    return [rows[key][0] for key in order]


def implicit_game_plugins(ctx):
    """Bethesda base masters and installed creations in Skyrim.ccc load order."""
    names = list(BASE_MASTERS)
    if not ctx.game:
        return names
    data = ctx.game / "Data"
    ccc = ctx.game / "Skyrim.ccc"
    if not data.is_dir() or not ccc.is_file():
        return names
    installed = {p.name.casefold(): p.name for p in data.iterdir()
                 if p.is_file() and p.suffix.casefold() in (".esm", ".esp", ".esl")}
    seen = {p.casefold() for p in names}
    for line in ccc.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        name = line.strip()
        key = name.casefold()
        if not name or name.startswith(("#", ";")) or key not in installed or key in seen:
            continue
        names.append(installed[key])
        seen.add(key)
    return names


def _generated_mods(ctx: Context):
    """Names of catalogue entries of kind "generated" (they own the generator plugins they hold)."""
    try:
        return [e["name"] for e in load_json(ctx.catalogue).get("entries", [])
                if e.get("kind") == "generated"]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def hide_stale_generator_copies(ctx: Context):
    """Hide generator output plugins that a non-generator mod provides (MO2 .mohidden rename).

    NPC Appearances Merged.esp and the other generator outputs belong to their generator's mod
    (the folder with its receipt). A copy in any other enabled mod is stale and would shadow the
    fresh output. exclude_files cannot drop plugins, so the copy is renamed to <name>.mohidden
    after a snapshot; nothing is deleted. Returns the hidden rows.
    """
    import modops_conflicts as conflicts
    if getattr(ctx, "dry", False):
        return []
    mods_dir = ctx.mo2 / "mods"
    enabled = conflicts.ordered_mods(ctx.profile_dir)
    keys = {m.casefold() for m in enabled}
    owners = {k: v for k, v in conflicts.generator_owners(
                  mods_dir, generated=_generated_mods(ctx)).items()
              if any(m.casefold() in keys for m in v)}
    targets = []
    for mod in enabled:
        folder = mods_dir / mod
        if not folder.is_dir():
            continue
        for child in sorted(folder.iterdir()):
            if (child.is_file() and child.suffix.casefold() in (".esp", ".esm", ".esl")
                    and child.name.casefold() in owners
                    and conflicts.is_foreign_generator_output(child.name, mod, owners)):
                targets.append((mod, child))
    if not targets:
        return []
    snapshot(ctx, mod_files=[child for _, child in targets])
    rows = []
    for mod, child in targets:
        hidden = child.with_name(child.name + ".mohidden")
        os.replace(child, hidden)
        rows.append({"mod": mod, "plugin": child.name,
                     "owner": sorted(owners[child.name.casefold()])})
        print(f"[generators] hid stale {child.name} in {mod} (owner: "
              f"{', '.join(sorted(owners[child.name.casefold()]))})")
    write_json(ctx.profile_dir / "modops-generator-hidden.json",
               {"schema": "modops.generator-hidden.v1", "hidden": rows})
    return rows


def hidden_local_files(ctx: Context, entries):
    """Sorted "mod/path" of catalogue-excluded local files currently hidden as .mohidden."""
    rows = []
    for entry in entries:
        if (isinstance(entry, dict) and entry.get("kind") == "local"
                and entry.get("exclude_files") and entry.get("enabled", True) is not False):
            folder = ctx.mo2 / "mods" / entry["name"]
            for relative in normalized_exclusions(entry):
                hidden = folder.joinpath(*relative.split("/"))
                if hidden.with_name(hidden.name + ".mohidden").is_file():
                    rows.append(entry["name"] + "/" + relative)
    return sorted(rows)


def hide_excluded_local_files(ctx: Context, entries):
    """Hide catalogue exclude_files of kind "local" entries (MO2 .mohidden rename).

    Local mods have no installer to drop the files, so each present file is renamed to
    <name>.mohidden after a snapshot. Reversible; nothing is deleted. Returns the hidden paths.
    """
    if getattr(ctx, "dry", False):
        return []
    targets = []
    for entry in entries:
        if (not isinstance(entry, dict) or entry.get("kind") != "local"
                or not entry.get("exclude_files") or entry.get("enabled", True) is False):
            continue
        folder = ctx.mo2 / "mods" / entry["name"]
        for relative in normalized_exclusions(entry):
            path = folder.joinpath(*relative.split("/"))
            if path.is_file() and not path.is_symlink():
                old = path.with_name(path.name + ".mohidden")
                if old.is_file():
                    # Replaced by os.replace below, so it joins the snapshot first.
                    print(f"[exclude] {path.name} in {entry['name']}: .mohidden already "
                          "exists; snapshotted, then replaced")
                    targets.append(old)
                targets.append(path)
    if not targets:
        return []
    snapshot(ctx, mod_files=targets)
    hidden = [path for path in targets if path.suffix.casefold() != ".mohidden"]
    for path in hidden:
        os.replace(path, path.with_name(path.name + ".mohidden"))
        print(f"[exclude] hid {path.name} in {path.relative_to(ctx.mo2 / 'mods').parts[0]}")
    return [str(path) for path in hidden]


def require_generator_ownership(ctx: Context):
    """Fail go when a generator output is won by a mod other than its generator, or by a file
    whose hash differs from the generator's receipt. Writes modops-generator-ownership.json (F2:
    the done row "generators" reads it)."""
    import modops_conflicts as conflicts
    problems = conflicts.generator_ownership_problems(
        ctx.mo2, conflicts.ordered_mods(ctx.profile_dir), generated=_generated_mods(ctx))
    write_json(ctx.profile_dir / "modops-generator-ownership.json",
               {"schema": "modops.generator-ownership.v1", "problems": problems})
    if problems:
        raise ModopsError("generator output ownership violated: " + "; ".join(problems[:8]) +
                          (f" (+{len(problems) - 8} more)" if len(problems) > 8 else ""))


def require_valid_load_order(ctx: Context):
    """Hard validator: master-flagged plugins first in plugins.txt, and no enabled plugin loads
    before one of its masters in the engine's effective order."""
    import modops_conflicts as conflicts
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
    problems = conflicts.load_order_problems(ctx.profile_dir, visible, implicit_game_plugins(ctx))
    write_json(ctx.profile_dir / "modops-load-order.json",
               {"schema": "modops.load-order.v1", "valid": not problems, "problems": problems})
    if problems:
        raise ModopsError("invalid load order (" + str(len(problems)) + " problem(s)): " +
                          "; ".join(problems[:6]) + (" ..." if len(problems) > 6 else ""))


def repair_active_masters(ctx: Context):
    """Deactivate active plugins with absent, inactive or later TES4 masters.

    modops-masters.json also lists missing_masters (F2 gate): every plugin this process deactivated
    for an absent master that is still listed, visible, inactive and missing a master now."""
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
    listed = {line.lstrip("*").strip().casefold() for line in lines
              if line.strip() and not line.lstrip().startswith("#")}
    implicit = ({name.casefold() for name in implicit_game_plugins(ctx)} & visible.keys()) - listed
    deactivated = []
    while True:
        active = {line[1:].strip().casefold() for line in lines if line.startswith("*")} | implicit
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
                    elif ref not in implicit and positions.get(ref, len(names)) >= positions.get(key, len(names)):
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
    lost = getattr(ctx, "_missing_master_plugins", None)
    if lost is None:
        lost = {}
        ctx._missing_master_plugins = lost
    for item in deactivated:
        if any(str(m).endswith(" (missing)") for m in item["masters"]):
            lost[item["plugin"].casefold()] = item["plugin"]
    final_active = {line[1:].strip().casefold() for line in lines if line.startswith("*")}
    missing_masters = []
    for key, name in sorted(lost.items()):
        item = visible.get(key)
        if key in final_active or item is None or key not in listed:
            continue
        absent = [m for m in plugin_masters(item["path"]) if m.casefold() not in visible]
        if absent:
            missing_masters.append({"plugin": name, "missing": absent})
    write_json(ctx.profile_dir / "modops-masters.json",
               {"schema": "modops.masters.v1", "deactivated": deactivated,
                "missing_masters": missing_masters})
    return deactivated


def _separator_managed(folder):
    """Recognize only plain separator folders, never links or owner content."""
    if (not folder.name.casefold().endswith("_separator") or folder.is_symlink()
            or getattr(folder, "is_junction", lambda: False)() or not folder.is_dir()):
        return False
    marker = folder / ".modops-separator"
    if marker.is_symlink() or not marker.is_file():
        return False
    for child in folder.iterdir():
        if (child.name not in {".modops-separator", "meta.ini"} or child.is_symlink()
                or getattr(child, "is_junction", lambda: False)() or not child.is_file()):
            return False
    return True


def _configured_grass_output(ctx):
    catalogue = getattr(ctx, "catalogue", None)
    if not catalogue or not catalogue.is_file():
        return None
    generator = load_json(catalogue).get("grass_generator", {})
    if isinstance(generator, dict) and generator.get("output_mod") == "Grass Cache":
        return generator["output_mod"]
    return None


def _configured_synthesis_output(ctx):
    catalogue = getattr(ctx, "catalogue", None)
    if not catalogue or not catalogue.is_file():
        return None
    config = load_json(catalogue).get("synthesis")
    if not isinstance(config, dict):
        return None
    return simple_name(config.get("output_mod", "Synthesis Output"))


def _retained_synthesis(ctx):
    """Admit only receipt-verified output to profile reconstruction."""
    from modops_synthesis import RECEIPT, _tree
    name = _configured_synthesis_output(ctx)
    if not name:
        return None
    folder = ctx.mo2 / "mods" / name
    try:
        receipt = load_json(folder / RECEIPT)
        plugins = receipt["plugins"]
        if (receipt.get("schema") != "modops.synthesis-receipt.v1"
                or not isinstance(plugins, list) or not plugins
                or any(not isinstance(p, str) or simple_name(p) != p
                       or Path(p).suffix.casefold() not in (".esp", ".esm", ".esl") for p in plugins)
                or len({p.casefold() for p in plugins}) != len(plugins)
                or _tree(folder, exclude=(RECEIPT,)) != receipt["files"]):
            return None
        return {"name": name, "kind": "generated", "plugins": plugins}
    except (ModopsError, OSError, ValueError, KeyError, TypeError):
        return None


def _synthesis_configured(config):
    if not isinstance(config, dict) or not config.get("enabled", False):
        return False
    patchers = config.get("patchers", {})
    if not isinstance(patchers, dict):
        raise ModopsError("Synthesis patchers must be a pinned mapping")
    return bool(patchers)


def _separator_inputs(ctx, entries):
    """Include real names that later go phases may add, even if not installed yet."""
    prospective = {e["name"].casefold(): e for e in entries}
    prospective.setdefault("skse scripts", {"name": "SKSE Scripts"})
    grass_output = _configured_grass_output(ctx)
    if grass_output:
        prospective.setdefault(grass_output.casefold(), {"name": grass_output, "kind": "generated"})
    catalogue = getattr(ctx, "catalogue", None)
    if catalogue and catalogue.is_file():
        raw = load_json(catalogue)
        for rule in raw.get("patches", []):
            if not isinstance(rule, dict):
                continue
            patch = rule.get("patch", rule.get("source"))
            if isinstance(patch, dict) and isinstance(patch.get("name"), str):
                row = dict(patch)
                row.setdefault("kind", row.get("source"))
                prospective.setdefault(row["name"].casefold(), row)
        name = _configured_synthesis_output(ctx)
        if name:
            prospective.setdefault(name.casefold(), {"name": name, "kind": "generated"})
    return prospective


def _separator_name(category, number):
    label = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c
                    for c in category).rstrip(" .")
    return f"ModOps {label} {number:03d}_separator"


def _separator_snapshot_names(ctx, entries):
    """Capture existing managed folders; creations are tracked separately."""
    reserved = set(_separator_inputs(ctx, entries))
    mods_dir = ctx.mo2 / "mods"
    if not mods_dir.is_dir():
        return set()
    return {folder.name for folder in mods_dir.iterdir()
            if folder.name.casefold() not in reserved and _separator_managed(folder)}


def write_profile(ctx: Context, entries, *, keep_plugin_order=False):
    """Write MO2 modlist highest-first; retain quarantines and owned output state.

    `keep_plugin_order` keeps the current plugins.txt order (LOOT's final order and the CHT
    fill order it was generated against) for every plugin it lists, for registering an
    output that is generated after the final LOOT run.
    """
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    if not (ctx.profile_dir / "settings.ini").exists():
        write_text(ctx.profile_dir / "settings.ini",
                   "[General]\nLocalSettings=true\nLocalSaves=true\n")
    names = sort_mods(entries)
    available = [n for n in names if (ctx.mo2 / "mods" / n).is_dir()]
    from modops_fonts import FONT_MOD, owned_fonts
    if owned_fonts(ctx.mo2 / "mods" / FONT_MOD):
        # Fallback fonts stay below every owner overlay; retain explicit off.
        if FONT_MOD in available:
            available.remove(FONT_MOD)
        available.append(FONT_MOD)
    # An MCM settings overlay must be enabled for its read-back to be the
    # effective MO2 value; install it at high priority, not merely on disk.
    mcm_folder = ctx.mo2 / "mods" / "ModOps - MCM Presets"
    if (mcm_folder.is_dir() and not mcm_folder.is_symlink() and
            not getattr(mcm_folder, "is_junction", lambda: False)() and
            "modops - mcm presets" not in {name.casefold() for name in available}):
        available.insert(0, "ModOps - MCM Presets")
    # Normal GO/PLAY uses this pinned, source-verified SKSE component, never
    # the disposable QA-only COC handler.
    first_run_folder = ctx.mo2 / "mods" / "ModOps - First Run"
    if (first_run_folder.is_dir() and not first_run_folder.is_symlink() and
            not getattr(first_run_folder, "is_junction", lambda: False)() and
            "modops - first run" not in {name.casefold() for name in available}):
        position = 1 if available and available[0] == "ModOps - MCM Presets" else 0
        available.insert(position, "ModOps - First Run")
    if (clean_masters_owned(ctx.mo2 / "mods" / CLEAN_MASTERS_MOD)
            and CLEAN_MASTERS_MOD.casefold() not in {name.casefold() for name in available}):
        available.insert(0, CLEAN_MASTERS_MOD)
    if (ctx.mo2 / "mods" / "SKSE Scripts").is_dir() and "SKSE Scripts" not in available:
        available.append("SKSE Scripts")
    from modops_overwrite import QUARANTINE_MOD as stale_overwrite_mod
    if ((ctx.mo2 / "mods" / stale_overwrite_mod).is_dir()
            and stale_overwrite_mod.casefold() not in {n.casefold() for n in available}):
        available.append(stale_overwrite_mod)
    grass_output = _configured_grass_output(ctx)
    if (grass_output and (ctx.mo2 / "mods" / grass_output).is_dir()
            and grass_output.casefold() not in {name.casefold() for name in available}):
        available.append(grass_output)
    synthesis_entry = _retained_synthesis(ctx)
    synthesis_name = synthesis_entry["name"] if synthesis_entry else None
    if synthesis_name and synthesis_name.casefold() not in {name.casefold() for name in available}:
        available.append(synthesis_name)
    from modops_translate import FILL_MOD
    fill_folder = ctx.mo2 / "mods" / FILL_MOD
    fill_receipt = {}
    if (fill_folder.is_dir() and not fill_folder.is_symlink()
            and not getattr(fill_folder, "is_junction", lambda: False)()):
        try:
            fill_receipt = load_json(fill_folder / ".modops-cht-fill.json")
        except (OSError, ValueError):
            pass
    fill_owned = (isinstance(fill_receipt, dict)
                  and fill_receipt.get("schema") == "modops.cht-fill-receipt.v1"
                  and fill_receipt.get("mod") == FILL_MOD
                  and isinstance(fill_receipt.get("plugins"), list))
    if fill_owned and FILL_MOD.casefold() not in {name.casefold() for name in available}:
        available.append(FILL_MOD)
    # Face Forward (T4): the generated face override that loads after the CHT fill.
    import modops_faceforward as _ff
    ff_owned = _ff.owned(ctx.mo2 / "mods" / _ff.MOD)
    if ff_owned and _ff.MOD.casefold() not in {name.casefold() for name in available}:
        available.append(_ff.MOD)
    grass_enabled = False
    modlist = ctx.profile_dir / "modlist.txt"
    old_rows = ([line for line in modlist.read_text(encoding="utf-8-sig").splitlines()
                 if line.startswith(("+", "-"))] if modlist.is_file() else [])
    # The generated lstring repair overlay must stay above the malformed CHT plugins it replaces.
    import modops_lstring as _lstring
    repair_name = _lstring.OVERLAY_MOD
    repair_enabled = True
    if _lstring_overlay_owned(ctx.mo2 / "mods" / repair_name):
        repair_enabled = next((line.startswith("+") for line in old_rows
                               if line[1:].strip().casefold() == repair_name.casefold()), True)
        available = [n for n in available if n.casefold() != repair_name.casefold()]
        available.insert(0, repair_name)
    old_plugins = ctx.profile_dir / "plugins.txt"
    old_plugin_rows = (old_plugins.read_text(encoding="utf-8-sig").splitlines()
                       if old_plugins.is_file() else [])
    if grass_output:
        for index, line in enumerate(old_rows):
            if line[1:].strip().casefold() == grass_output.casefold():
                grass_enabled = line.startswith("+")
                grass_name = next((name for name in available
                                   if name.casefold() == grass_output.casefold()), None)
                if grass_name:
                    available.remove(grass_name)
                    before = {row[1:].strip().casefold() for row in old_rows[:index]}
                    position = sum(name.casefold() in before for name in available)
                    available.insert(position, grass_name)
                break
    quarantine_file = ctx.profile_dir / "modops-quarantine.json"
    quarantine = load_json(quarantine_file) if quarantine_file.is_file() else {}
    if not isinstance(quarantine, dict):
        raise ModopsError("invalid startup-dialog quarantine")
    # Catalogue keeps selected resources installed but hides profile-disabled
    # mods from MO2's VFS (and therefore from LOOT), using the existing -Name path.
    forced_off = {e["name"].casefold() for e in entries
                  if e.get("profile_disabled") is True}
    disabled = {name for name in available if name.casefold() in forced_off}
    import modops_autogen as _autogen
    extra_resources = _autogen._dyndolod_resources_folders(ctx.mo2 / "mods", entries)
    if len(extra_resources) > 1:
        keep_res = _autogen._canonical_resources_folder(ctx, entries, extra_resources)
        active_res = _autogen._active_entry_names(entries)
        extra_res_keys = {f.name.casefold() for f in extra_resources
                          if f != keep_res and f.name.casefold() not in active_res}
        disabled.update(name for name in available if name.casefold() in extra_res_keys)
    if any(row[1:].strip().casefold() == FONT_MOD.casefold() and row.startswith("-")
           for row in old_rows):
        disabled.add(FONT_MOD)
    disabled.update(name for name in available
                    if name.casefold() == stale_overwrite_mod.casefold())
    if grass_output and not grass_enabled:
        disabled.update(name for name in available if name.casefold() == grass_output.casefold())
    if synthesis_name and not any(line.startswith("+") and
                                  line[1:].strip().casefold() == synthesis_name.casefold()
                                  for line in old_rows):
        disabled.add(synthesis_name)
    if not repair_enabled:
        disabled.add(repair_name)
    fill_name = next((name for name in available if name.casefold() == FILL_MOD.casefold()), None)
    if fill_owned and fill_name:
        fill_enabled = next((line.startswith("+") for line in old_rows
                             if line[1:].strip().casefold() == FILL_MOD.casefold()), False)
        if fill_enabled:
            available.remove(fill_name)
            available.insert(0, fill_name)
        else:
            disabled.add(fill_name)
    ff_name = next((name for name in available if name.casefold() == _ff.MOD.casefold()), None)
    if ff_owned and ff_name:
        ff_row = next((line for line in old_rows if line[1:].strip().casefold() == _ff.MOD.casefold()), None)
        if ff_row is not None and ff_row.startswith("-"):
            disabled.add(ff_name)
        else:
            available.remove(ff_name)
            available.insert(0, ff_name)
    changed = False
    for name in available:
        if name not in quarantine:
            continue
        digest = _autogen.quarantine_digest(ctx.mo2 / "mods" / name)
        if quarantine[name] == digest:
            disabled.add(name)
            print(f"[quarantine] keeping {name} disabled (startup dialog)")
        else:
            del quarantine[name]
            changed = True
    from modops_sort import (cht_new_unsafe_winners, cht_safe_priority,
                             pgpatcher_priority)
    available = pgpatcher_priority(available)
    try:
        available, fit_rows = cht_safe_priority(ctx, available, entries, disabled)
        if fill_owned and fill_name and fill_name not in disabled:
            available.remove(fill_name)
            available.insert(0, fill_name)
        if ff_owned and ff_name and ff_name not in disabled:
            available.remove(ff_name)
            available.insert(0, ff_name)
        # A stale translated plugin copy must not override its newer original.
        # Unattended: move that translation mod just below the original (the
        # original plugin wins, its text stays untranslated there); disable it
        # when no enabled original sits below it. Anything else still stops.
        stale = {}
        for _ in range(len(available) + 1):
            unsafe = cht_new_unsafe_winners(ctx, available, disabled, fit_rows)
            moved = False
            for row in unsafe:
                wanted = str(row.get("translation_mod") or "").casefold()
                name = next((n for n in available if n.casefold() == wanted and n not in disabled), None)
                if name is None:
                    continue
                base_key = str(row.get("base_mod") or "").casefold()
                base = next((n for n in available if n.casefold() == base_key and n not in disabled), None)
                if base and base != name and available.index(base) > available.index(name):
                    available.remove(name)
                    available.insert(available.index(base) + 1, name)
                    action = "below " + base
                else:
                    disabled.add(name)
                    action = "disabled"
                stale.setdefault(name, {"action": action, "plugins": []})
                stale[name]["action"] = action
                stale[name]["plugins"].append({"plugin": row["plugin"], "fit": row["fit"],
                                               "reasons": row["reasons"]})
                moved = True
            if not moved:
                break
        for name, row in sorted(stale.items()):
            print(f"[cht] stale translation {name}: {row['action']} "
                  f"({', '.join(sorted({p['plugin'] for p in row['plugins']}))})")
        write_json(ctx.profile_dir / "modops-cht-stale.json",
                   {"schema": "modops.cht-stale.v1", "mods": stale})
    except Exception as exc:
        raise ModopsError(f"translation priority analysis failed: {exc}") from exc
    if unsafe:
        details = "; ".join(f"{row['plugin']}: {row['old_provider'] or 'absent'} -> "
                            f"{row['new_provider']} ({row['fit']}: {', '.join(row['reasons'])})"
                            for row in unsafe)
        raise ModopsError("refusing newly winning stale or unreadable translations: " + details)
    # The missing-asset repair ranks below every mod and keeps only files nobody else ships.
    import modops_repair
    from modops_sort import repair_lowest_priority
    available = repair_lowest_priority(available)
    if not getattr(ctx, "dry", False):
        modops_repair.prune(ctx.mo2, [n for n in reversed(available) if n not in disabled],
                            profile_dir=ctx.profile_dir)
    enabled_names = {name.casefold() for name in available if name not in disabled}
    actual_entries = [e for e in entries if e["name"].casefold() in enabled_names]
    if synthesis_name and synthesis_name.casefold() in enabled_names and not any(
            e["name"].casefold() == synthesis_name.casefold() for e in actual_entries):
        actual_entries.append(synthesis_entry)
    off = {p.casefold() for e in actual_entries for p in e.get("disabled_plugins", [])}
    synthesis_keys = ({p.casefold() for p in synthesis_entry["plugins"]} if synthesis_entry else set())
    for line in old_plugin_rows:
        item = line.strip()
        if item and not item.startswith(("#", "*")) and item.casefold() in synthesis_keys:
            off.add(item.casefold())
    if synthesis_name and synthesis_name in disabled:
        off.update(synthesis_keys)
    ff_keys = set()
    if ff_owned and ff_name and ff_name.casefold() in enabled_names:
        if not any(e["name"].casefold() == ff_name.casefold() for e in actual_entries):
            actual_entries.append({"name": ff_name, "kind": "generated"})
        try:
            ff_keys = {str(p).casefold()
                       for p in load_json(ctx.mo2 / "mods" / ff_name / _ff.RECEIPT).get("plugins", [])}
        except (OSError, ValueError):
            ff_keys = set()
    if fill_owned and fill_name and fill_name.casefold() in enabled_names:
        if not any(e["name"].casefold() == fill_name.casefold() for e in actual_entries):
            actual_entries.append({"name": fill_name, "kind": "generated"})
        fill_plugins = fill_receipt["plugins"]
        if any(not isinstance(p, str) or Path(p).name != p or
               Path(p).suffix.casefold() not in (".esp", ".esm", ".esl") for p in fill_plugins):
            raise ModopsError("invalid owned CHT fill plugin receipt")
        fill_keys = {p.casefold() for p in fill_plugins}
        by_mod = {entry["name"].casefold(): entry for entry in actual_entries}
        winners = observed_plugins(ctx, [by_mod[name.casefold()] for name in reversed(available)
                                          if name.casefold() in by_mod])
        for key, (plugin, path, _) in winners.items():
            if key not in fill_keys and key not in ff_keys and key not in synthesis_keys and key not in off and any(
                    master.casefold() in fill_keys for master in plugin_masters(path)):
                raise ModopsError(f"plugin depends on the last-loading CHT fill: {plugin}")
    else:
        fill_keys = set()
    plugins = sort_plugins(ctx, actual_entries, available, previous=(
        [line.strip().lstrip("*").strip() for line in old_plugin_rows
         if line.strip() and not line.lstrip().startswith("#")] if keep_plugin_order else None))
    plugins = ([p for p in plugins if p.casefold() not in fill_keys | ff_keys | synthesis_keys] +
               [p for p in plugins if p.casefold() in fill_keys] +
               [p for p in plugins if p.casefold() in ff_keys] +
               [p for p in plugins if p.casefold() in synthesis_keys])
    present = {p.casefold() for p in plugins}
    for line in old_plugin_rows:
        item = line.strip().lstrip("*")
        if item.casefold() in synthesis_keys and item.casefold() not in present:
            plugins.append(item)
            present.add(item.casefold())
    import modops_lod
    if any(p.casefold() in modops_lod.LOD_PLUGIN_KEYS for p in plugins):
        # F5: the LOD plugins keep their documented places whatever the sort did.
        is_master, _, masters_of = _lod_order_inputs(ctx)
        plugins = modops_lod.place_lod_plugins(plugins, is_master, tail=synthesis_keys,
                                               masters_of=masters_of)
    if changed:
        write_json(quarantine_file, quarantine)
    write_json(ctx.profile_dir / "modops-cht-priority.json",
               {"schema": "modops.cht-priority.v1", "pairs": fit_rows})
    promoted = sum(row["status"] == "promoted" for row in fit_rows)
    blocked = sum(row["status"] == "blocked" for row in fit_rows)
    print(f"[cht] {promoted} matching translation(s) promoted; {blocked} blocked; "
          "see modops-cht-priority.json")
    missing_local = [e["name"] for e in entries
                     if e.get("kind") in ("local","translation")
                     and e["name"] not in available]
    if missing_local:
        print(f"[sort] {len(missing_local)} owner-local mods absent")
    from modops_sort import category_counts, entry_category
    by_name = {e["name"].casefold(): e for e in entries}
    if synthesis_entry:
        by_name.setdefault(synthesis_name.casefold(), synthesis_entry)
    if grass_output:
        by_name.setdefault(grass_output.casefold(), {"name": grass_output, "kind": "generated"})
    if fill_owned and fill_name:
        by_name.setdefault(fill_name.casefold(), {"name": fill_name, "kind": "generated"})
    if ff_owned and ff_name:
        by_name.setdefault(ff_name.casefold(), {"name": ff_name, "kind": "generated"})
    mods_dir = ctx.mo2 / "mods"
    existing = ({p.name.casefold(): p for p in mods_dir.iterdir()}
                if mods_dir.is_dir() else {})
    reserved = set(_separator_inputs(ctx, entries)) | {name.casefold() for name in available}
    segments = {}
    used = set()
    separator_categories = {}
    previous = None
    lines = []

    def finish_run(category):
        number = segments.get(category, 0)
        while True:
            number += 1
            separator = _separator_name(category, number)
            key = separator.casefold()
            folder = existing.get(key)
            if key not in reserved and key not in used and (
                    folder is None or _separator_managed(folder)):
                break
        segments[category] = number
        if folder is None:
            folder = mods_dir / separator
            folder.mkdir()
            created = getattr(ctx, "_modops_created_separators", None)
            if created is not None:
                created.add(folder)
            try:
                write_text(folder / ".modops-separator", "Skyrim-ModOps separator\n")
                write_text(folder / "meta.ini", "[General]\ncategory=0\n")
            except BaseException:
                shutil.rmtree(folder)
                raise
            existing[key] = folder
        elif not (folder / "meta.ini").exists():
            write_text(folder / "meta.ini", "[General]\ncategory=0\n")
        used.add(key)
        lines.append("-" + folder.name + "\n")
        separator_categories[folder.name.casefold()] = category

    for name in available:
        category = entry_category(by_name.get(name.casefold(), {"name": name}))
        if previous is not None and category != previous:
            finish_run(previous)
        lines.append(("-" if name in disabled else "+") + name + "\n")
        previous = category
    if previous is not None:
        finish_run(previous)
    # Future tiers remain installed but disabled. Keep those -Name rows just
    # before the managed separator of their own category when one exists.
    if ctx.catalogue.is_file():
        from modops_size import future_size_entries
        catalog = load_json(ctx.catalogue)
        present = {name.casefold() for name in available}
        future_by_category = {}
        for entry in [*future_size_entries(ctx, catalog), *_kept_disabled_entries(ctx)]:
            name = entry["name"]
            if (name.casefold() not in present and
                    (ctx.mo2 / "mods" / name).is_dir()):
                future_by_category.setdefault(entry_category(entry), []).append(name)
                present.add(name.casefold())
        grouped = []
        for line in lines:
            key = line[1:].strip().casefold() if line.startswith("-") else ""
            category = separator_categories.get(key)
            if category in future_by_category:
                grouped.extend("-" + name + "\n" for name in future_by_category.pop(category))
            grouped.append(line)
        lines = grouped
        for category, extra in future_by_category.items():
            lines.extend("-" + name + "\n" for name in extra)
            finish_run(category)  # managed separator for an otherwise empty category
    text = "# Generated by Dragon Break Workshop\n" + "".join(lines)
    write_text(ctx.profile_dir / "modlist.txt", text)
    for key, folder in existing.items():
        if key not in used and key not in reserved and _separator_managed(folder):
            _rmtree(folder)
    # Plugins whose requirement cannot exist on this runtime stay inactive.
    write_text(ctx.profile_dir / "plugins.txt",
               "# Generated by Dragon Break Workshop\n" +
               "".join(("" if p.casefold() in off else "*") + p + "\n" for p in plugins))
    write_text(ctx.profile_dir / "loadorder.txt", "".join(p + "\n" for p in plugins))
    write_json(ctx.profile_dir / ".modops-minimal-profile.json",
               {"schema": "modops.minimal-profile.v1", "profile": ctx.profile})
    repair_active_masters(ctx)
    print(f"[sort] {len(available)} mods ({len(enabled_names)} active), {len(plugins)} plugins")
    print(f"[sort] {len(used)} separators; catalogue categories: " + "; ".join(
        f"{category}: {count}" for category, count in category_counts(entries).items()))
    return available, plugins


def needs_pandora(entries):
    return any("pandora" in e["name"].lower() for e in entries)


def run_mo2_generator(ctx: Context, exe: Path, arguments: list[str], label: str,
                      done_file: Path | None = None, *, timeout=1200, check=True):
    """Run a generator through MO2 with an owned process-tree deadline.

    check=False returns the exit code and preserves TimeoutExpired. A done_file
    identifies a completed generator whose remaining dialog must be closed.
    """
    if "edit" in Path(exe).stem.casefold():
        xedit_skip_developer_message()
    command_args = subprocess.list2cmdline(arguments)
    cmd = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile,
           "run", "--arguments", command_args, str(exe)]
    print(f"[generate] {label} via MO2 run")
    require_desktop_lease("mo2_generator_launch")
    if done_file is None:
        proc = subprocess.Popen(cmd, cwd=ctx.mo2)
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            terminate_tree(proc.pid)
            proc.wait(timeout=60)
            if not check:
                raise
            raise ModopsError(f"{label} timed out") from None
        if returncode and check:
            raise ModopsError(f"{label} via MO2 failed: {returncode}")
        return returncode if not check else None
    proc = subprocess.Popen(cmd, cwd=ctx.mo2)
    deadline, last, stable = time.monotonic() + timeout, None, 0
    while proc.poll() is None:
        if time.monotonic() > deadline:
            terminate_tree(proc.pid, runner=subprocess.run)
            proc.wait(timeout=60)
            if not check:
                raise subprocess.TimeoutExpired(cmd, timeout)
            raise ModopsError(f"{label} timed out")
        # Signature of the whole output folder, so nothing is still being written.
        size = (sum(f.stat().st_size for f in done_file.parent.rglob("*") if f.is_file())
                if done_file.is_file() else None)
        stable = stable + 1 if size is not None and size == last else 0
        last = size
        if stable >= 5:  # 10 s without change: output written, dialog waiting
            terminate_tree(proc.pid, runner=subprocess.run)
            proc.wait(timeout=60)
            print(f"[generate] {label} finished; closed its completion dialog")
            return proc.returncode if not check else None
        time.sleep(2)
    if proc.returncode and check:
        raise ModopsError(f"{label} via MO2 failed: {proc.returncode}")
    return proc.returncode if not check else None


def find_pgpatcher(ctx: Context):
    """The pinned PGPatcher executable (or None when none is installed); an installed but
    unpinned build, or a MODOPS_PGPATCHER_EXE override that is not pinned, is refused."""
    configured = pinned_override("pgpatcher")
    if configured:
        require_tool_dotnet("pgpatcher", configured)
        return configured
    mods = ctx.mo2 / "mods"
    found = []
    if mods.is_dir():
        # Newest versioned folder first; an older one may remain until prune.
        for folder in sorted(mods.glob("PGPatcher*"), reverse=True):
            found += folder.rglob("PGPatcher.exe")
    for exe in found:
        if toolpins.matches("pgpatcher", exe):
            require_tool_dotnet("pgpatcher", exe)
            return exe
    return pinned_tool("pgpatcher", found[0]) if found else None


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


def advise_owner_run(ctx: Context, entries, ordered_mods):
    """Report generators with no unattended mode (EasyNPC, LOD tools); never runs them."""
    mods = ctx.mo2 / "mods"
    for entry in entries:
        policy = entry.get("generation_policy")
        if (isinstance(policy, dict) and policy.get("mode") == "owner-run"
                and (mods / entry["name"]).is_dir()):
            print(f"[generate] {entry['name']}: owner-run only ({policy.get('decision', 'kept')}); "
                  + str(policy.get("regenerate", "")))
    spec = load_json(ctx.catalogue).get("lod_generation") if ctx.catalogue.is_file() else None
    if isinstance(spec, dict):
        import modops_lod
        status = modops_lod.lod_status(
            mods, [line[1:] for line in ordered_mods if line.startswith("+")], spec)
        automated = bool((spec.get("automation") or {}).get("enabled") or spec.get("mode") == "automated")
        suffix = ("; unattended LOD automation enabled" if automated
                  else "; DynDOLOD, TexGen and xLODGen have no unattended mode (owner-run)")
        print(f"[generate] LOD outputs {status['status']}"
              + (f": {len(status['newer'])} mods with newer plugins" if status["newer"] else "")
              + suffix)
        if status["status"] != "CURRENT" and not ctx.dry and ctx.profile_dir.is_dir():
            write_json(ctx.profile_dir / "modops-lod.json", status)
    return None


def run_himbo_early(ctx: Context):
    """Run the HIMBO BodySlide merge once, before PGPatcher; returns its report or None.

    Never raises for tool failures (same contract as run_autogen).
    """
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir():
        return None
    build = load_json(ctx.catalogue).get("build_pipeline") or {}
    himbo = build.get("himbo")
    if not (isinstance(himbo, dict) and himbo.get("enabled")
            and isinstance(build.get("bodyslide"), dict)):
        return None
    import modops_autogen as autogen
    from modops_build_pipeline import run_bodyslide
    try:
        return autogen.run_himbo(ctx, build["bodyslide"], himbo, run_bodyslide=run_bodyslide)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return {"status": "UNVERIFIED", "reason": type(exc).__name__ + ": " + str(exc)}


def body_receipt_fingerprints(ctx: Context, catalogue):
    """input_fingerprint of every BodySlide and HIMBO receipt on disk (E11 gate for PGPatcher)."""
    build = (catalogue.get("build_pipeline") or {}) if isinstance(catalogue, dict) else {}
    body = build.get("bodyslide")
    if not isinstance(body, dict) or not body.get("enabled") or not body.get("output_mod"):
        return {}
    himbo = build.get("himbo")
    names = {".modops-bodyslide.json", body.get("receipt", ".modops-bodyslide-additions.json")}
    if isinstance(himbo, dict) and himbo.get("enabled"):
        names.add(himbo.get("receipt", ".modops-bodyslide-additions-himbo.json"))
    out = {}
    for name in sorted(names):
        path = ctx.mo2 / "mods" / body["output_mod"] / name
        if path.is_file():
            try:
                value = load_json(path).get("input_fingerprint")
            except (OSError, ValueError):
                value = None
            if value:
                out[name] = value
    return out


def run_autogen(ctx: Context, entries, ordered_mods, himbo_report=None):
    """Unattended HIMBO BodySlide, LOD and EasyNPC generation (owner rule 2026-11-24).

    Returns True when an output changed. Tool, UI, budget and GPU failures are recorded
    as evidence and never fail go; only a lost desktop lease propagates.
    """
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir():
        return False
    catalogue = load_json(ctx.catalogue)
    import modops_autogen as autogen
    from modops_gui_run import AutogenError
    import modops_worldqa
    # A killed LOD run may have left old outputs hidden in modlist.txt; repair before generating.
    report = {}
    try:
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:  # autogen never fails go; the next go retries the repair
        report["stale_restore_error"] = str(exc)
        print(f"[autogen] WARNING: stale profile override not restored: {exc}")
    touched = False
    hooks = autogen.default_hooks(ctx)
    build = catalogue.get("build_pipeline") or {}
    himbo = build.get("himbo")
    if himbo_report is not None:  # already run before PGPatcher by generate (E11)
        report["himbo"] = himbo_report
    elif isinstance(himbo, dict) and himbo.get("enabled") and isinstance(build.get("bodyslide"), dict):
        from modops_build_pipeline import run_bodyslide
        try:
            report["himbo"] = autogen.run_himbo(ctx, build["bodyslide"], himbo,
                                                run_bodyslide=run_bodyslide)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            report["himbo"] = {"status": "UNVERIFIED", "reason": type(exc).__name__ + ": " + str(exc)}
    if "himbo" in report:
        touched = touched or report["himbo"].get("status") == "GENERATED"
    # LOD (TexGen, xLODGen, DynDOLOD) never runs here: it is post-verify and best effort
    # (run_lod_chain), so a long or failing LOD run can never block the go and verify gate.
    easynpc_spec = catalogue.get("easynpc_generation")
    try:
        if isinstance(easynpc_spec, dict) and easynpc_spec.get("enabled"):
            report["easynpc"] = autogen.autogen_easynpc(ctx, easynpc_spec, hooks, snapshot=snapshot,
                                                        restore=restore)
            touched = touched or (report["easynpc"].get("status") == "CURRENT"
                                  and "evidence" in report["easynpc"])                 or bool(report["easynpc"].get("disabled"))
    except AutogenError as exc:
        report["error"] = str(exc)
    except (OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc:
        report["error"] = type(exc).__name__ + ": " + str(exc)
    for name, row in report.items():
        if isinstance(row, dict):
            print(f"[autogen] {name}: {row.get('status')}" +
                  (f" ({row.get('reason') or row.get('note') or row.get('error')})"
                   if (row.get('reason') or row.get('note') or row.get('error')) else ""))
        else:
            print(f"[autogen] {name}: {row}")
    new_game = catalogue.get("new_game")
    if isinstance(new_game, dict) and new_game.get("enabled"):
        import modops_newgame
        try:
            report["new_game_defaults"] = modops_newgame.apply_defaults(
                ctx, new_game, snapshot=snapshot, restore=restore,
                installed_names=autogen.enabled_mods(ctx.profile_dir))
            report["classic_mcm"] = {"status": "OK", "steps": report["new_game_defaults"]["classic"]}
        except (OSError, ValueError, modops_newgame.NewGameError) as exc:
            report["new_game_defaults"] = {"status": "UNVERIFIED",
                                           "reason": type(exc).__name__ + ": " + str(exc)}
    write_json(ctx.profile_dir / "modops-autogen.json", report)
    return touched


def run_lod_chain(ctx, entries):
    """Generate TexGen, xLODGen and DynDOLOD output and enable it only as a complete chain.

    Called post-verify and by the standalone `lod` command, never by go's verify path. A partial
    chain is rolled back by autogen_lod and any leftover partial set is disabled, so the load
    order is valid with or without LOD output. Returns a status dict; tool, UI and budget
    failures are recorded in it and do not raise.
    """
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir():
        return {"status": "SKIPPED", "reason": "dry run or no profile"}
    spec = load_json(ctx.catalogue).get("lod_generation")
    if not (isinstance(spec, dict) and (spec.get("automation") or {}).get("enabled")):
        return {"status": "DISABLED"}
    import modops_autogen as autogen
    from modops_gui_run import AutogenError
    import modops_worldqa
    try:
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:
        print(f"[lod] WARNING: stale profile override not restored: {exc}")
    # Standalone `lod` skips go's hide: a stale DynDOLOD.esp/Occlusion.esp copy in another mod
    # would make DynDOLOD stop with "DynDOLOD.esp already exists".
    hide_stale_generator_copies(ctx)
    try:
        from modops_stability import hardware_report
        ram = hardware_report(ctx).get("free_ram_gb")
    except Exception:  # noqa: BLE001 - hardware facts only choose Medium or High
        ram = None
    try:
        from modops_xedit import ensure_xedit
        result = autogen.autogen_lod(ctx, spec, autogen.default_hooks(ctx), snapshot=snapshot,
                                     restore=restore, ensure_xedit=ensure_xedit, free_ram_gb=ram)
    except (AutogenError, OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc:
        result = {"status": "FAILED", "error": type(exc).__name__ + ": " + str(exc)}
    chain = autogen.lod_chain_state(ctx)
    if result.get("status") == "CURRENT" and chain["complete"]:
        if result.get("tools"):
            # Generated or reused in this run: a complete, consistent chain leaves quarantine.
            autogen.unquarantine_outputs(ctx, chain["present"])
        # Only outputs installed by this run are pending; an early CURRENT return installs none.
        installed = {str(row.get("mod", "")).casefold() for row in (result.get("tools") or {}).values()
                     if isinstance(row, dict) and row.get("mod") and not row.get("reused")
                     and row.get("status") != "PRESERVED_PREBUILT"}
        fresh = [r for r in (getattr(ctx, "_autogen_fresh", None) or [])
                 if r.get("kind") == "lod" and str(r.get("mod", "")).casefold() in installed]
        if fresh:
            # A new chain is never enabled in the run that generated it. The next go enables it
            # before verify and attributes a crash or failed save-check to it (rollback).
            autogen.write_pending_lod(ctx, fresh)
            result["pending"] = [r["mod"] for r in fresh]
    else:
        disabled = autogen.disable_partial_lod_chain(ctx)
        if disabled:
            result["partial_chain_disabled"] = disabled
            if result.get("status") == "CURRENT":
                result["status"] = "PARTIAL_DISABLED"
                result["reason"] = "LOD_CHAIN_INCOMPLETE"
            _lod_profile_gate(ctx)
    write_json(ctx.profile_dir / "modops-lod-run.json", result)
    for key, row in sorted((result.get("tools") or {}).items()):
        if isinstance(row, dict) and row.get("status") == "PRESERVED_PREBUILT":
            print(f"[lod] {key}: PRESERVED_PREBUILT ({row.get('reason')}); prebuilt terrain output "
                  f"{row.get('mod') or 'MISSING'} kept, xLODGen not run")
    print(f"[lod] {result.get('status')}"
          + (f" ({result.get('reason') or result.get('error')})"
             if (result.get('reason') or result.get('error')) else ""))
    return result


def _lod_profile_gate(ctx):
    """After any LOD profile rewrite, run go's plugin gate and master repair; never raises."""
    try:
        from modops_plugincheck import gate as plugin_gate
        plugin_gate(ctx, fix=True)
        repair_active_masters(ctx)
    except Exception as exc:  # noqa: BLE001 - LOD never fails go; the next go repeats both steps
        print("[lod] WARNING: plugin gate after LOD rewrite failed: " + type(exc).__name__)


_LOD_PASS = ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS")


def _english_only_ui(ui):
    """True when ui_qa failed only because checks showed English text on an otherwise right screen.

    Decided per entry of ui["checks"] (attempts and navigation are ignored): PASS passes; FAIL passes only
    with verdict screen PASS and language FAIL answering some_english; anything else blocks. The names
    in ui["missing"] must equal the accepted English checks and the phase must be "all"."""
    if not isinstance(ui, dict) or ui.get("phase") != "all" or not isinstance(ui.get("checks"), list):
        return False
    english = set()
    for check in ui["checks"]:
        if not isinstance(check, dict):
            return False
        if check.get("status") == "PASS":
            continue
        parts = ((check.get("verdict") or {}).get("parts") or {})
        language = parts.get("language") or {}
        if not (check.get("status") == "FAIL" and (check.get("verdict") or {}).get("status") == "FAIL"
                and (parts.get("screen") or {}).get("status") == "PASS"
                and language.get("status") == "FAIL"
                and (language.get("answer") or {}).get("choice") == "some_english"):
            return False
        english.add(check.get("name"))
    return bool(english) and set(ui.get("missing") or ()) == english


def _lod_world_verdict(world, smoke=False):
    """(ok, reason) from modops-world.json fields: launch, save, action groups and no crash must pass.

    A UI check failing only on English text, and UNVERIFIED perf or log gates, do not block LOD."""
    if not isinstance(world, dict):
        return False, "modops-world.json missing or unreadable"
    if world.get("status") == "CRASH" or world.get("crashed") or world.get("crash"):
        return False, "game crashed"
    if (world.get("startup") or {}).get("status") != "PASS":
        return False, "startup did not pass"
    if (world.get("save_check") or {}).get("status") != "PASS":
        return False, "save_check did not pass"
    if world.get("game_closed") is not True or world.get("profile_restored") is not True:
        return False, "game not proven closed or profile not restored"
    if (world.get("actions") or {}).get("status") != "PASS":
        return False, "action group did not pass"
    if (world.get("extra_actions") or {}).get("status") not in _LOD_PASS:
        return False, "extra action group did not pass"
    combat = world.get("combat_qa", world.get("combat"))
    if combat is None and smoke:
        pass  # the smoke profile skips the combat group
    elif isinstance(combat, dict) and combat.get("status") == "SKIPPED_SMOKE":
        pass  # worldqa's own record that the smoke profile skipped it
    elif not isinstance(combat, dict) or combat.get("status") not in _LOD_PASS:
        return False, "combat group missing or did not pass"
    from modops_uiqa import camera_gate
    if camera_gate(world.get("camera_qa"))[0]:
        return False, "camera_qa gating group did not pass"
    for restore in ("qa_player_restore", "qa_equipment_restore"):
        if restore in world and (world[restore] or {}).get("status") != "VERIFIED":
            return False, restore + " not VERIFIED"
    ui = world.get("ui_qa") or {}
    if ui.get("status") not in _LOD_PASS and not _english_only_ui(ui):
        return False, "ui_qa failed on more than English text"
    return True, "launch, save and action groups passed; no crash"


def _lod_world(ctx):
    try:
        path = Path(ctx.profile_dir) / "modops-world.json"
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else None
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def _lod_decision(ctx, outcome):
    """(due, reason). Outcome 0 keeps the old rule; otherwise modops-world.json decides."""
    report = getattr(ctx, "_go_report", None) or {}
    if (getattr(ctx, "local_settings", None) or {}).get("lod_after_verify") is False:
        return False, "local-settings lod_after_verify is false (remove it or set true to run LOD after verify)"
    if report.get("mode") != "VERIFY":
        return False, "needs a passed VERIFY (mode " + str(report.get("mode")) + ", outcome " + str(outcome) + ")"
    if report.get("game_closed") is not True:
        return False, "game not proven closed (game_closed " + str(report.get("game_closed")) + ")"
    if outcome == 0:
        return True, "VERIFY passed"
    try:
        from modops_size import profile_size, SMOKE
        smoke = (ctx.size == SMOKE if getattr(ctx, "size", None) is not None else profile_size(ctx) == SMOKE)
    except Exception:  # noqa: BLE001 - unknown profile size is treated as a full profile
        smoke = False
    ok, why = _lod_world_verdict(_lod_world(ctx), smoke=smoke)
    if ok:
        return True, "VERIFY outcome " + str(outcome) + " but " + why
    return False, "needs a passed VERIFY (mode VERIFY, outcome " + str(outcome) + "): " + why


def _lod_after_verify_due(ctx, outcome):
    """True when the game ran clean enough (see `_lod_decision`) and local-settings allows LOD."""
    return _lod_decision(ctx, outcome)[0]


def _lod_skip_reason(ctx, outcome):
    """Why `_lod_after_verify_due` is False (go prints it, so a skipped LOD run is never silent)."""
    return _lod_decision(ctx, outcome)[1]


def _post_verify_lod(ctx, entries):
    """Best-effort LOD after a passing verify; never raises, never changes go's outcome."""
    try:
        return run_lod_chain(ctx, entries)
    except BaseException as exc:  # noqa: BLE001 - go already passed; keyboard interrupts re-raise
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        print("[lod] post-verify LOD skipped: " + type(exc).__name__ + ": " + str(exc))
        return {"status": "SKIPPED", "error": type(exc).__name__ + ": " + str(exc)}


def lod_guard(ctx):
    """Refuse standalone LOD while Skyrim or MO2 runs (go's checks) or another go holds the profile."""
    from modops_worldqa import mo2_running
    if skyrim_running() or mo2_running():
        raise ModopsError("[lod] close Skyrim and MO2 first: the LOD run rewrites the profile")


def lod_exit_code(result):
    """Only a complete chain (CURRENT) or disabled automation exits 0."""
    return 0 if result.get("status") in ("CURRENT", "DISABLED") else 1


def run_lod_command(ctx):
    """`modops lod`: guarded standalone LOD run under go's profile lock."""
    lod_guard(ctx)
    with _translate_profile_lock(ctx) as free:
        if not free:
            raise ModopsError("[lod] another go is running for profile " + ctx.profile)
        return run_lod_chain(ctx, read_catalogue(ctx))


def _post_verify_grass(ctx, scale, grass_precache):
    """Generate the grass cache once after verify passed; failure never blocks play."""
    import modops_autogen as autogen
    try:
        import modops_ngio
        fingerprint = modops_ngio.fingerprint(ctx)
    except Exception:  # noqa: BLE001
        fingerprint = ""
    result = autogen.grass_after_verify(ctx, scale, autogen.default_hooks(ctx),
                                        grass_precache=grass_precache, fingerprint=fingerprint)
    print(f"[grass] post-verify: {result.get('status')}")
    return result


# ---- H1: end-to-end hooks (E5, E6a, E12, E1, E3) ----------------------------------------

def go_e5_report(ctx):
    """E5 after generate: SliderSets coverage plus skeleton and behaviour winners.

    Writes modops-e5.json. Only a FAIL stops go; UNVERIFIED and report errors are reported."""
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir():
        return None
    build = load_json(ctx.catalogue).get("build_pipeline") or {}
    body = build.get("bodyslide") if isinstance(build, dict) else None
    if not isinstance(body, dict):
        return None
    try:
        from modops_build_pipeline import e5_report
        report = e5_report(ctx, body, himbo=build.get("himbo"),
                           merge_status=getattr(ctx, "_bodyslide_status", None))
    except Exception as exc:  # noqa: BLE001 - a broken check is UNVERIFIED, never a hidden PASS
        report = {"schema": "modops.e5-build-winners.v1", "status": "UNVERIFIED",
                  "error": f"{type(exc).__name__}: {exc}"}
    write_json(ctx.profile_dir / "modops-e5.json", report)
    print(f"[e5] {report['status']}: see modops-e5.json")
    if report["status"] == "FAIL":
        raise ModopsError("E5 build winners FAIL; see modops-e5.json")
    return report


def go_mcm_verify(ctx, presets, applied=None):
    """E6a right after the MCM apply: the winning MCM files must carry every preset value.

    The apply just rewrote the overlay in this run, so a FAIL here is real and fails go."""
    import modops_mcm
    try:
        report = modops_mcm.verify_applied(ctx, presets)
    except Exception as exc:  # noqa: BLE001
        print(f"[mcm] verify UNVERIFIED: {type(exc).__name__}: {exc}")
        return {"status": "UNVERIFIED", "error": f"{type(exc).__name__}: {exc}"}
    if report.get("differences") == ["no applicable preset to verify"]:
        # Nothing to compare is UNVERIFIED, unless apply just wrote a preset: then the two
        # readers disagree about the mods or the modlist, which is a real failure.
        wrote = [pid for pid, row in ((applied or {}).get("presets") or {}).items()
                 if isinstance(row, dict) and row.get("outcome") == "APPLIED"]
        if not wrote:
            report = dict(report, status="UNVERIFIED")
        else:
            report = dict(report, reader_mismatch=wrote)
    if isinstance(getattr(ctx, "_go_report", None), dict):
        ctx._go_report["mcm_verify"] = report.get("status")
    write_json(ctx.profile_dir / "modops-mcm-verify.json", report)
    print(f"[mcm] verify {report.get('status')}: {len(report.get('differences', []))} difference(s)")
    if report.get("status") == "FAIL":
        raise ModopsError("[mcm] applied settings differ from the presets; see modops-mcm-verify.json: "
                          + json.dumps(report.get("differences", [])[:3], default=str))
    return report


def go_readback(ctx):
    """After the game exits (VERIFY, and a C1 preset's exit): every toolkit-set value must still be
    in its effective file. A FAIL names each key, expected and actual value; the caller fails the run."""
    import modops_stability
    report = modops_stability.readback(ctx, load_json(ROOT/"config"/"mcm-presets.json"))
    write_json(ctx.profile_dir / "modops-readback.json", report)
    print(f"[readback] {report['status']}: {len(report['differences'])} difference(s)")
    return report


def go_c1(ctx):
    """tune --c1: quality ladder (config/c1-presets.json), one fresh launch per trial; keeps the best passing
    preset applied (profile modops-c1.json), then reads it back. Never run inside go's single launch."""
    import modops_c1, modops_worldqa
    from modops_stability import tune
    report = modops_c1.run_ladder(
        modops_c1.load_config(),
        run=lambda: modops_worldqa.world_qa(ctx, review=False, save_check=False, visual_checks=False, c1=True),
        apply=lambda preset: tune(ctx, preset=preset),
        save=lambda data: write_json(ctx.profile_dir / "modops-c1.json", data),
        readback=lambda: go_readback(ctx))
    print(f"[c1] {report['status']} ({report['reason']}): winner "
          f"{(report['winner'] or {}).get('name')}, fg_ab {(report['fg_ab'] or {}).get('status')}")
    return report


def go_refcount_report(ctx):
    """E12 after the order is final. F2: the done row "refcount" gates on this report."""
    try:
        import modops_refcount
        game = getattr(ctx, "game", None)
        report = modops_refcount.count_refs(ctx.mo2, ctx.profile_dir,
                                            (Path(game) / "Data") if game else None)
    except Exception as exc:  # noqa: BLE001 - a FAIL report with the cause (the refcount row reads it)
        print(f"[refcount] report unavailable: {type(exc).__name__}: {exc}")
        report = {"schema": "modops.refcount.v1", "status": "FAIL", "spec_count": None,
                  "error": f"{type(exc).__name__}: {exc}"}
    write_json(ctx.profile_dir / "modops-refcount.json", report)
    print(f"[refcount] {report.get('status')}: spec_count {report.get('spec_count')}, "
          f"total {report.get('total')}")
    return report


def go_deleted_records_gate(ctx):
    """F11 after the order is final, before the final seal (and again after a post-LOD rebuild):
    deleted NAVM/REFR/ACHR/PGRE of the active load order
    (modops_deleted_records, cached by plugin and load-order hash).

    Writes modops-deleted-records.json. Only a FAIL (a winning deleted navmesh outside the
    official game plugins) stops go; WARN is reported; UNVERIFIED is reported and refuses the
    fastpath seal (modops_fastpath.final_seal)."""
    if ctx.dry or not ctx.profile_dir.is_dir():
        return None
    import modops_deleted_records
    try:
        report = modops_deleted_records.run(ctx)
    except Exception as exc:  # noqa: BLE001 - a broken check is UNVERIFIED, never a hidden PASS
        report = {"schema": modops_deleted_records.SCHEMA, "status": "UNVERIFIED",
                  "error": f"{type(exc).__name__}: {exc}"}
        write_json(ctx.profile_dir / modops_deleted_records.REPORT, report)
        print(f"[deleted] UNVERIFIED: {report['error']}")
    else:
        print(modops_deleted_records.summary(report))
    if isinstance(getattr(ctx, "_go_report", None), dict):
        ctx._go_report["deleted_records"] = report["status"]
    if report["status"] == "FAIL":
        rows = report["navmesh"]["winning_deleted"]
        raise ModopsError("winning deleted navmesh: " + "; ".join(
            f"{r['plugin']} {r['form_id']}" for r in rows[:5]) + " (see modops-deleted-records.json)")
    return report


def pagefile_report():
    """Commit limit and free commit from GlobalMemoryStatusEx. Read only; go never changes it."""
    if os.name != "nt":
        return {"status": "UNVERIFIED", "reason": "NOT_WINDOWS"}

    class _Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    ("total_physical", ctypes.c_ulonglong), ("avail_physical", ctypes.c_ulonglong),
                    ("total_pagefile", ctypes.c_ulonglong), ("avail_pagefile", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                    ("avail_extended_virtual", ctypes.c_ulonglong)]
    status = _Memory()
    status.length = ctypes.sizeof(status)
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return {"status": "UNVERIFIED", "reason": "QUERY_FAILED"}
    except (AttributeError, OSError):
        return {"status": "UNVERIFIED", "reason": "QUERY_FAILED"}
    return {"status": "REPORTED", "commit_limit_gb": round(status.total_pagefile / 2**30, 1),
            "commit_free_gb": round(status.avail_pagefile / 2**30, 1),
            "physical_gb": round(status.total_physical / 2**30, 1)}


def post_verify_failed(ctx, why):
    """A failure after the VERIFY pass: the persisted go result must stop saying VERIFY_PASS."""
    report = ctx._go_report
    report["post_verify_failure"] = why
    report["result"] = "POST_VERIFY_FAILED"


LOD_FAILED_STATUSES = ("FAILED", "REJECTED", "PARTIAL_DISABLED")


def lod_grass_failure(lod, grass):
    """Name of a LOD or grass failure that fails go, else None."""
    if isinstance(lod, dict) and (lod.get("status") in LOD_FAILED_STATUSES
                                  or (lod.get("status") == "SKIPPED" and lod.get("error"))):
        return "LOD_" + str(lod.get("status"))
    if isinstance(grass, dict) and (
            grass.get("status") == "FAILED"
            or (grass.get("status") == "ALREADY_TRIED" and grass.get("previous") == "FAILED")):
        return "GRASS_FAILED"
    if isinstance(grass, dict) and grass.get("status") == "ALREADY_TRIED":
        return "GRASS_NOT_READY"  # a DONE receipt whose cache is no longer ready or loaded
    if isinstance(grass, dict) and grass.get("status") == "SKIPPED" and grass.get("error"):
        return "GRASS_SKIPPED"
    return None


def lod_generated(lod):
    """True when this run produced a new LOD chain (a reused CURRENT chain has no pending rows)."""
    return isinstance(lod, dict) and lod.get("status") == "CURRENT" and bool(lod.get("pending"))


LOD_HOLDERS = ("dyndolod.esp", "occlusion.esp")


def lod_holders_need_fill(ctx):
    """The CHT fill must cover the LOD holders when one is active and the fill is enabled."""
    from modops_conflicts import read_plugin_list
    active = {name.casefold() for name in read_plugin_list(ctx.profile_dir / "plugins.txt",
                                                           active_only=True)}
    return bool(active & set(LOD_HOLDERS)) and bool(cht_fill_enabled(ctx.profile_dir))


def _lod_order_inputs(ctx):
    """(is_master, tail, masters_of) for modops_lod placement: the engine master test on the winning
    file, the retained Synthesis plugins, which write_profile keeps after the CHT fills, and the
    TES4 master names of a plugin (empty when it is not visible)."""
    import modops_conflicts as conflicts
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
    cache = {}

    def is_master(name):
        item = visible.get(str(name).casefold())
        return conflicts.is_master_plugin(name, item["path"] if item else None, cache)
    synthesis = _retained_synthesis(ctx) or {}
    masters_cache = {}

    def masters_of(name):
        key = str(name).casefold()
        if key not in masters_cache:
            item = visible.get(key)
            masters_cache[key] = [str(m) for m in plugin_masters(item["path"])] if item else []
        return masters_cache[key]
    return is_master, [p.casefold() for p in synthesis.get("plugins", [])], masters_of


def lock_lod_order(ctx):
    """F5: DynDOLOD.esm, DynDOLOD.esp and Occlusion.esp where DynDOLOD documents them, after any
    reorder (LOOT). Returns the rewritten profile files."""
    import modops_lod
    path = ctx.profile_dir / "plugins.txt"
    text = path.read_text(encoding="utf-8-sig").casefold() if path.is_file() else ""
    if not any(name in text for name in modops_lod.LOD_PLUGIN_KEYS):
        return []
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    changed = modops_lod.lock_lod_order(ctx.profile_dir, is_master, write_text, tail, masters_of)
    if changed:
        print("[lod] DynDOLOD.esm/DynDOLOD.esp/Occlusion.esp placed per the DynDOLOD load order rules")
    return changed


def _post_lod_gates(ctx, capacity_fn):
    """Capacity (read only), the F5 LOD gates and the load-order validator (modops-lod-gates.json is
    the done report's evidence), then the F2 critical rows over evidence taken now: generator
    ownership and the reference count are rewritten with DynDOLOD.esp and Occlusion.esp active
    (masters are rewritten by the caller); each raises ModopsError on failure."""
    import modops_autogen as autogen
    import modops_lod
    import modops_refcount
    result = capacity_fn(ctx, fix=False)
    write_json(ctx.profile_dir / "modops-capacity-post-lod.json", result)
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    is_light, where = _esl_lookup(ctx)
    implicit = [n for n in implicit_game_plugins(ctx) if n.casefold() in where]
    report = modops_lod.post_lod_report(
        ctx, result, implicit=implicit, is_master=is_master, is_light=is_light, tail=tail,
        masters_of=masters_of, fingerprint_now=autogen.lod_fingerprint(ctx),
        count_refs=modops_refcount.count_refs)
    # The persisted verdict must equal the exception: the capacity flag and the load-order validator
    # count as gate problems before modops-lod-gates.json is written.
    if result.get("over_capacity"):
        report["problems"].append("PLUGIN_CAPACITY: post-LOD plugin capacity exceeded "
                                  "(modops-capacity-post-lod.json)")
    try:
        require_valid_load_order(ctx)
    except ModopsError as exc:
        report["problems"].append("LOAD_ORDER: " + str(exc))
    if report["problems"]:
        report["status"] = "FAIL"
    write_json(ctx.profile_dir / modops_lod.GATES_FILE, report)
    if report["status"] != "PASS":
        raise ModopsError("post-LOD gate FAIL (" + modops_lod.GATES_FILE + "): "
                          + "; ".join(report["problems"][:4]))
    # F2: the critical rows over evidence taken now (DynDOLOD.esp/Occlusion.esp active); a failure
    # rewrites the gates file as FAIL so it matches the exception.
    try:
        require_generator_ownership(ctx)
        go_refcount_report(ctx)
        require_critical_gates(ctx)
    except ModopsError as exc:
        fail_lod_gates(ctx, "CRITICAL: " + str(exc))
        raise


def fail_lod_gates(ctx, why):
    """Rewrite modops-lod-gates.json as FAIL (a later step invalidated the LOD it vouched for)."""
    import modops_lod
    path = ctx.profile_dir / modops_lod.GATES_FILE
    try:
        report = load_json(path)
    except (OSError, ValueError):
        report = {}
    if not isinstance(report, dict):
        report = {}
    report.setdefault("schema", modops_lod.GATES_SCHEMA)
    report["status"] = "FAIL"
    report["problems"] = list(report.get("problems") or []) + [why]
    write_json(path, report)


def post_lod_final_verify(ctx, args, entries, capacity_fn):
    """E1: a LOD chain generated in this run is enabled, re-gated and verified by a final launch."""
    import modops_autogen as autogen
    report = ctx._go_report
    verify_budget = ctx._go_launch_budget
    report["first_verify_launch"] = verify_budget.record()  # kept: the final launch replaces the live record
    report["first_verify_outcome"] = report.get("result")
    report["pagefile"] = pagefile_report()
    print("[pagefile] " + json.dumps(report["pagefile"], sort_keys=True) + " (read only)")
    try:
        write_profile(ctx, entries)  # the new chain is enabled here so the verify covers it
        ctx._lod_pending_rows = [r["mod"] for r in autogen.load_pending_lod(ctx)]
        # The gates the next go would run after enabling the chain.
        from modops_plugincheck import gate as plugin_gate
        plugin_gate(ctx, fix=True)
        repair_active_masters(ctx)
        _post_lod_gates(ctx, capacity_fn)  # includes the generator ownership and refcount rewrite
        # The conflict patch takes DynDOLOD.esp and Occlusion.esp as bases and loads after them:
        # rebuild the generated tail in order (its fingerprint detects the change; no LOD rerun).
        print("[lod] post-LOD generated tail: conflict patch, CHT fills, Face Forward")
        go_conflict_patch(ctx, entries)
        go_cht_fill(ctx)
        go_face_forward(ctx, entries)
        go_texture_refresh(ctx, entries)  # the purple gate judges the report taken after this tail
        _post_lod_gates(ctx, capacity_fn)
        # F11: the final plugin set (LOD chain and rebuilt tail) is scanned before the final seal.
        go_deleted_records_gate(ctx)
    except ModopsError as exc:
        print("[lod] post-LOD gate failed: " + str(exc))
        post_verify_failed(ctx, "POST_LOD_GATE")
        return 1
    ctx._go_launch_budget = GameLaunchBudget()  # a second, separate launch for the final verify
    print("[lod] LOD generated in this run: final VERIFY launch")
    outcome = run_one_game_stage(ctx, args, entries)
    report.update(ctx._go_launch_budget.record())  # the final launch's pids, not the pre-LOD copy
    if go_readback_failed(ctx, outcome):
        outcome = 1  # post_verify_failed already marked the report; the gates receipt fails below
    if outcome != 0:
        # A failed or rolled-back final VERIFY leaves no PASS gates receipt and no CURRENT chain.
        try:
            fail_lod_gates(ctx, "FINAL_VERIFY_FAILED: the final VERIFY launch did not pass "
                                f"(result {report.get('result')})")
        except (OSError, ValueError, TypeError) as exc:
            print("[lod] could not mark the gates FAIL: " + type(exc).__name__)
    if outcome == 0:
        autogen.clear_pending_lod(ctx)  # the fastpath seal follows the done report (go_final_seal)
    return outcome


def finish_after_lod(ctx, args, entries, outcome, lod, grass, capacity_fn):
    """E1 tail of a VERIFY go: LOD or grass failure fails go; a LOD chain generated in this run
    gets the final VERIFY launch; a CURRENT chain does not, but it passes the same post-LOD gates."""
    failed = lod_grass_failure(lod, grass)
    if failed:
        print("[lod] " + failed + " fails go")
        if outcome == 0:
            post_verify_failed(ctx, failed)
        return outcome or 1
    if lod_generated(lod):
        return post_lod_final_verify(ctx, args, entries, capacity_fn)
    if isinstance(lod, dict) and lod.get("status") == "CURRENT":
        try:
            _post_lod_gates(ctx, capacity_fn)
        except ModopsError as exc:
            print("[lod] post-LOD gate failed: " + str(exc))
            if outcome == 0:
                post_verify_failed(ctx, "POST_LOD_GATE")
            return outcome or 1
    return outcome


def _esl_lookup(ctx):
    """(is_light, locations): is_light reads the real ESL flag (or .esl suffix) of each plugin."""
    from modops_conflicts import read_tes4
    from modops_refcount import _index_locations
    game = getattr(ctx, "game", None)
    where = _index_locations(ctx.mo2, ctx.profile_dir, (Path(game) / "Data") if game else None)
    cache = {}

    def is_light(name):
        key = str(name).casefold()
        if key not in cache:
            hit = where.get(key)
            light = False
            if hit is not None:
                path = hit[0]
                if path.suffix.lower() == ".esl":
                    light = True
                else:
                    try:
                        with path.open("rb") as handle:
                            light = bool(read_tes4(handle, path.stat().st_size)["flags"] & 0x200)
                    except (OSError, ValueError):
                        light = False
            cache[key] = light
        return cache[key]
    return is_light, where


def go_ap_cycle(ctx, *, cycle=None, spec=None):
    """E3, the last VERIFY step: new game through Alternate Perspective, save, quit, reload.

    Runs only in VERIFY and only when the catalogue new_game spec enables it. Autosaves are
    switched off through the profile INI snapshot for these launches and restored. Evidence goes
    to modops-newgame-e3.json. Returns the evidence, or None when it does not apply."""
    if (getattr(ctx, "_go_report", None) or {}).get("mode") != "VERIFY" or ctx.dry:
        return None
    if spec is None:
        spec = load_json(ctx.catalogue).get("new_game") if ctx.catalogue.is_file() else None
    if not (isinstance(spec, dict) and spec.get("enabled") and spec.get("ap_cycle", True) is not False):
        return None
    import modops_newgame
    import modops_worldqa
    from modops_conflicts import read_plugin_list
    from modops_stability import _skyrim_hwnd, stop_owned_skyrim
    evidence_path = ctx.profile_dir / "modops-newgame-e3.json"
    try:
        is_light, where = _esl_lookup(ctx)
        base = {name.casefold() for name in BASE_MASTERS}
        active = list(BASE_MASTERS) + [name for name in read_plugin_list(
            ctx.profile_dir / "plugins.txt", active_only=True) if name.casefold() not in base]
        hit = where.get(modops_newgame.AP_PLUGIN.casefold())
        if hit is None:
            raise modops_newgame.NewGameError(modops_newgame.AP_PLUGIN + " is not installed")
        refs = modops_newgame.resolve_ap_refs(hit[0], active, is_light=is_light)
    except (OSError, ValueError, modops_newgame.NewGameError) as exc:
        evidence = {"status": "UNVERIFIED", "reason": type(exc).__name__ + ": " + str(exc)}
        write_json(evidence_path, evidence)
        print("[newgame] E3 UNVERIFIED: " + evidence["reason"])
        return evidence

    def do_launch():
        ctx._go_launch_budget = GameLaunchBudget()
        launch(ctx, timeout=int(spec.get("launch_timeout", 180)), keep_open=True,
               keep_profile_overrides=True)
        info = ctx._last_game_launch
        if not (info.get("booted") and info.get("game_pids")):
            raise ModopsError("[newgame] game did not boot")
        return info["game_pids"][0]

    def do_close(_pid):
        stop_owned_skyrim(set())

    def skse_log():
        return (Path(ctx.ini) / "SKSE" / "skse64.log").read_text(encoding="utf-8", errors="replace")

    run = cycle or modops_newgame.run_ap_cycle
    sender = modops_newgame.KeySender(_skyrim_hwnd)
    verify_budget = ctx._go_launch_budget  # the VERIFY launch record must survive the E3 launches
    try:
        with contextlib.ExitStack() as stack:
            for name, settings in modops_newgame.ini_overrides().items():
                stack.enter_context(modops_worldqa.ProfileIni(ctx.profile_dir / name, settings))
            evidence = run(spec, saves_dir=Path(ctx.ini) / "Saves", active=active, refs=refs,
                           launch=do_launch, close=do_close, sender=sender, read_skse_log=skse_log)
    finally:
        ctx._go_report["new_game_e3_launch"] = ctx._go_launch_budget.record()
        ctx._go_launch_budget = verify_budget
    write_json(evidence_path, evidence)
    print(f"[newgame] E3 {evidence.get('status')}: see modops-newgame-e3.json")
    return evidence


def e3_last_step(ctx, outcome, *, cycle=None):
    """Run E3 after a passed VERIFY (and after the final post-LOD verify). FAIL fails go."""
    if outcome != 0 or (getattr(ctx, "_go_report", None) or {}).get("mode") != "VERIFY":
        return outcome
    evidence = go_ap_cycle(ctx, cycle=cycle)
    if isinstance(evidence, dict):
        ctx._go_report["new_game_e3"] = evidence.get("status")
        if evidence.get("status") == "FAIL":
            post_verify_failed(ctx, "E3_FAIL")
            return 1
    return outcome


def _start_new_game_driver(ctx, pid):
    """go --play: send the automatic new-game key sequence on a daemon thread."""
    try:
        spec = load_json(ctx.catalogue).get("new_game") if ctx.catalogue.is_file() else None
        if not (isinstance(spec, dict) and spec.get("enabled")):
            return None
        import modops_newgame
        if modops_newgame.saves_exist(ctx.ini / "Saves") and not spec.get("always"):
            print("[newgame] saves exist; Continue is left to the owner (set new_game.always to override)")
            return None
        from modops_stability import _skyrim_hwnd
        sender = modops_newgame.KeySender(_skyrim_hwnd)
        print("[newgame] automatic new game started; landing stays UNVERIFIED until a ready signal")
        return modops_newgame.start_in_background(
            ctx, spec, pid, sender=sender, saves_dir=ctx.ini / "Saves",
            evidence_path=ctx.profile_dir / "modops-newgame.json")
    except Exception as exc:  # noqa: BLE001 - the owner's game must never be blocked
        print("[newgame] not started: " + type(exc).__name__)
        return None


_POST_GENERATE_MODS = frozenset((
    "modops - face forward",
    "modops - cht fill",
    "modops - conflict patch",
    "dyndolod output - e115",
    "texgen output - e114",
    "xlodgen terrain output - e113",
    "grass cache",
    "modops - grass cache",
))


def _generate_fingerprint_mods(ordered_mods):
    """Filter out MO2 separators and post-generate outputs from Pandora/PGPatcher input hashes."""
    return [line for line in ordered_mods
            if not line.endswith("_separator")
            and line[1:].casefold() not in _POST_GENERATE_MODS]


def generate(ctx: Context, entries):
    # Stable across the first generation creating its own output directories.
    manifest = [(e["name"], installed_meta(ctx, e).get("sha256") or e.get("version") or "")
                for e in entries]
    plan_hash = hashlib.sha256(json.dumps(manifest, ensure_ascii=False).encode("utf-8")).hexdigest()
    modlist = ctx.profile_dir / "modlist.txt"
    ordered_mods = ([line for line in modlist.read_text(encoding="utf-8-sig").splitlines()
                     if line.startswith(("+", "-"))] if modlist.is_file() else [])
    fp_mods = _generate_fingerprint_mods(ordered_mods)

    def input_fingerprint(tool):
        data = {"modlist": fp_mods, "tool": tool}
        return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    touched = False
    import modops_overwrite
    stale_overwrite = modops_overwrite.quarantine(ctx, entries, dry_run=ctx.dry)
    if stale_overwrite["moved"] or stale_overwrite["deleted"] or stale_overwrite["adopted"]:
        touched = True
    if needs_pandora(entries):
        output = ctx.mo2 / "mods" / "Pandora Output"
        output.mkdir(parents=True, exist_ok=True)
        state = output / ".modops-generate.json"
        if stale_overwrite["regenerate"]:
            print("[generate] stale overwrite behavior files moved; regenerating Pandora")
        import modops_pandora
        patch_spec = (load_json(ctx.catalogue).get("pandora_patches", {})
                      if ctx.catalogue.is_file() else {})
        enabled_names = [line[1:] for line in ordered_mods if line.startswith("+")]
        plugin_file = ctx.profile_dir / "plugins.txt"
        enabled_plugins = ({line[1:].strip().casefold() for line in
                            plugin_file.read_text(encoding="utf-8-sig").splitlines()
                            if line.startswith("*")} if plugin_file.is_file() else set())
        plan = modops_pandora.prepare_active_mods(
            output, ctx.mo2 / "mods", enabled_names, enabled_plugins, patch_spec, dry=ctx.dry)
        pandora_inputs = input_fingerprint({"tag": PANDORA_TAG, "active": plan["active"]})
        previous = load_json(state) if state.is_file() else {}
        mods_dir = ctx.mo2 / "mods"
        orig = modops_pandora.ArchiveOriginals(ctx, sys.modules[__name__],
                                               {e["name"]: e for e in entries})

        def in_place_guard(fn, *a, **k):  # wraps only the three E13 calls
            try:
                return fn(*a, **k)
            except (modops_pandora.PandoraInPlaceError, OSError) as exc:
                raise ModopsError("PANDORA_IN_PLACE " + str(exc)) from exc
        try:
            # E13: files a previous Pandora run wrote into a mod folder move into Pandora Output on
            # every generate, before the "already current" skip.
            leaked = in_place_guard(modops_pandora.find_leaked, mods_dir, enabled_names, output, orig)
            moved_pre = in_place_guard(modops_pandora.recover_leaked, leaked, mods_dir, output, orig,
                                       dry=ctx.dry)
            pandora_state = {"modlist_sha256": plan_hash, "input_fingerprint": pandora_inputs,
                             "active_patches": plan["active"], "pandora_tag": PANDORA_TAG,
                             "output_sha256": folder_digest(output)}
            if not stale_overwrite["regenerate"] and all(
                    previous.get(key) == value for key, value in pandora_state.items()):
                print("[generate] Pandora output already current")
                record_tool(ctx, "Pandora", "CURRENT", "inputs and output files unchanged")
            else:
                record_tool(ctx, "Pandora", "RAN", "stale overwrite behavior files moved"
                            if stale_overwrite["regenerate"] else changed_inputs(previous, pandora_state))
                print("[generate] Pandora active patches: " + ", ".join(plan["active"]))
                spec_errors, unchecked = modops_pandora.check_spec(plan, patch_spec)
                if spec_errors:
                    raise ModopsError("PANDORA_SPEC_INVALID " + "; ".join(spec_errors))
                if unchecked:
                    print("[generate] Pandora patches without a verify rule: " + ", ".join(unchecked))
                exe = ctx.pandora or ensure_pandora(ctx)
                snap = in_place_guard(modops_pandora.snapshot_meshes, mods_dir, enabled_names)
                # Pandora writes into the output folder itself: drop the receipt first so a kill
                # or failure mid-run leaves no "already current" claim on a partial output.
                state.unlink(missing_ok=True)
                gen_error = None
                try:
                    run_mo2_generator(ctx, exe, ["--auto_run", "--auto_close", "-o", str(output)], "Pandora")
                except BaseException as exc:  # keep the timeout or exit cause visible
                    gen_error = exc
                    raise
                finally:  # also after a timeout or a non-zero exit
                    try:
                        in_place = in_place_guard(modops_pandora.relocate_in_place, snap, mods_dir,
                                                  output, orig)
                    except ModopsError:
                        if gen_error is not None:
                            print(f"[generate] Pandora run failed first: {gen_error}")
                        raise
                adopted = modops_pandora.adopt_overwrite_outputs(ctx.mo2 / "overwrite", output)
                if adopted:
                    print(f"[generate] Pandora VFS outputs moved from overwrite: {len(adopted)} file(s)")
                try:
                    modops_pandora.verify_output(output, plan, patch_spec)
                except modops_pandora.PandoraPatchMissing as exc:
                    raise ModopsError(str(exc)) from exc
                write_json(state, {**pandora_state, "output_sha256": folder_digest(output),
                                   "in_place_moved": list(moved_pre) + list(in_place)})
                touched = True
        finally:
            orig.close()
    else:
        print("[generate] no Pandora target; skip")
    build_spec = (load_json(ctx.catalogue).get("build_pipeline", {})
                  if ctx.catalogue.is_file() else {})
    if isinstance(build_spec, dict) and isinstance(build_spec.get("bodyslide"), dict) and build_spec["bodyslide"].get("enabled"):
        from modops_build_pipeline import run_bodyslide
        try:
            body = run_bodyslide(ctx, build_spec["bodyslide"], execute=True, publish=True)
        except ValueError as exc:
            if not build_spec["bodyslide"].get("merge_missing"):
                raise
            # Additive KSA/extra-set builds are advisory: report, never fail go.
            body = {"status": "UNVERIFIED", "reason": str(exc)}
        ctx._bodyslide_status = body.get("status")  # read by the E5 report
        record_tool(ctx, "BodySlide", "CURRENT" if body.get("status") == "CURRENT" else "RAN",
                    body.get("reason", ""))
        print(f"[generate] BodySlide {body['status']}: {body.get('mesh_count', 0)} meshes"
              + (f"; {body['added_count']} added" if "added_count" in body else "")
              + (f" ({body['reason']})" if body.get("reason") else ""))
        if body["status"] == "GENERATED":
            touched = True
    himbo_report = run_himbo_early(ctx)
    if himbo_report is not None:
        record_tool(ctx, "HIMBO", "CURRENT" if himbo_report.get("status") == "CURRENT" else "RAN",
                    himbo_report.get("reason", ""))
        print(f"[generate] HIMBO {himbo_report.get('status')}"
              + (f" ({himbo_report['reason']})" if himbo_report.get("reason") else ""))
        if himbo_report.get("status") == "GENERATED":
            touched = True
    body_inputs = (body_receipt_fingerprints(ctx, load_json(ctx.catalogue))
                   if ctx.catalogue.is_file() else {})
    pg_needed = any("pgpatcher output" in e["name"].casefold()
                    for e in entries if e.get("enabled", True))
    if pg_needed:
        output = ctx.mo2 / "mods" / "PGPatcher Output"
        for action in ([] if getattr(ctx, "dry", False)
                       else recover_interrupted_output(output)):  # a killed run left a partial output
            print("[recover] " + action)
        state = output / ".modops-generate.json"
        exe = find_pgpatcher(ctx)
        pg_tools = [(e["name"], e.get("version"), e.get("tag")) for e in entries
                    if "pgpatcher" in e["name"].casefold() and e.get("kind") != "generated"]
        receipt = load_json(state) if state.is_file() else {}
        from modops_textures import pgpatcher_purple_signature
        purple_signature = pgpatcher_purple_signature(ctx.profile_dir)
        texture_rerun = (purple_signature is not None
                         and receipt.get("texture_purple_sha256") != purple_signature)
        if texture_rerun:
            print("[generate] PGPatcher output rows still point to missing textures; "
                  "re-running PGPatcher once")
        exe_hash = sha256(exe) if exe else receipt.get("exe_sha256")
        pg_payload = {"versions": pg_tools, "exe_sha256": exe_hash}
        # Bulk textures and meshes are identified by path and size; the plugin by content.
        out_digest = folder_digest(output, (".esp",)) if state.is_file() else None
        hidden_local = hidden_local_files(ctx, entries)
        if hidden_local:
            pg_payload["hidden_local_files"] = hidden_local
        pg_inputs = input_fingerprint(pg_payload)
        # Receipts from before LOD outputs were hidden may record a run that
        # PGPatcher aborted; only trust receipts written with lod_hidden.
        if (exe_hash and state.is_file()
                and receipt.get("modlist_sha256") == plan_hash
                and receipt.get("input_fingerprint") == pg_inputs
                and receipt.get("body_inputs", {}) == body_inputs
                and (exe is None or receipt.get("output_sha256") == out_digest)
                and not (texture_rerun and exe is not None)
                and receipt.get("lod_hidden") and (output / "PGPatcher.esp").is_file()):
            if exe is None:
                print("[generate] retaining current PGPatcher output; executable not configured")
            else:
                print("[generate] PGPatcher output already current")
                record_tool(ctx, "PGPatcher", "CURRENT", "inputs, upstream receipts and output files unchanged")
        else:
            record_tool(ctx, "PGPatcher", "RAN", "purple texture rows re-run" if texture_rerun else changed_inputs(
                receipt, {"modlist_sha256": plan_hash, "input_fingerprint": pg_inputs,
                          "body_inputs": body_inputs, "output_sha256": out_digest}))
            if exe is None:
                raise ModopsError("PGPatcher output is not current: install PGPatcher or set MODOPS_PGPATCHER_EXE")
            else:
                carry_pgpatcher_settings(ctx, exe)
                previous = output.with_name(output.name + ".modops-prev")
                with aside_owner(output):  # another process's recovery leaves .modops-prev alone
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
                                           "body_inputs": body_inputs,
                                           "output_sha256": folder_digest(output, (".esp",)),
                                           "lod_hidden": True,
                                           "texture_purple_sha256": purple_signature})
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
                        and not any(x in e["name"].casefold() for x in ("pandora", "pgpatcher", "leveled list merge", "conflict patch"))
                        and not (ctx.mo2 / "mods" / e["name"]).is_dir()]
    if missing_prebuilt:
        print("[generate] prebuilt external outputs not present: " + ", ".join(missing_prebuilt))
    if run_autogen(ctx, entries, ordered_mods, himbo_report=himbo_report):
        touched = True
    advise_owner_run(ctx, entries, ordered_mods)
    if touched:
        # Outputs may have been created after the initial profile generation.
        write_profile(ctx, entries)
    return touched


def localize(ctx: Context, entries):
    """Provision official fresh CHT fonts and retain owner translation overlays."""
    from modops_fonts import ensure_fonts
    try:
        if ensure_fonts(ctx, snapshot, write_json):
            write_profile(ctx, entries)
    except (OSError, ValueError) as exc:
        raise ModopsError(f"CHT font provisioning failed: {exc}") from exc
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
                            capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
    return "skyrimse.exe" in result.stdout.lower()


def launch(ctx: Context, timeout=180, keep_open=False, *, play_session=False,
           keep_profile_overrides=False):
    """One plain-profile MO2/SKSE boot, optionally watched until play exits.

    go --play explicitly enables the PID-bound focus guardian and local IME
    guard. Standalone launch() retains its legacy keep_open=True behavior.
    """
    from modops_stability import (
        ManagedSkyrimProcess, skyrim_pids, skyrim_dll_dialog, stop_owned_skyrim, _skyrim_hwnd,
    )
    if play_session and not keep_open:
        raise ModopsError("play guardian requires keep_open=True")
    ctx._last_game_launch = {"booted": False, "game_closed": False,
                             "ime": {"status": "IME_UNVERIFIED", "error": "NOT_RUN"},
                             "focus_incidents": [], "game_pids": [],
                             "extra_game_pids": [], "crash": None,
                             "play_supervision": {"status": "NOT_STARTED",
                                                  "errors": [], "consecutive_errors": 0}}
    # Plain PLAY/BOOT_ONLY never enables QA-only DLLs or their INI; a stale
    # crash-time QA modlist is snapshotted and disabled before any launch.
    import modops_worldqa
    if not keep_profile_overrides:  # the E3 cycle applies its own ini overrides before launch
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    ctx._last_game_launch["qa_safety"] = modops_worldqa.prepare_plain_launch_qa(ctx)
    # An existing game must not be adopted as a new go launch.
    for _ in range(15):
        if not (skyrim_running() or skyrim_pids()):
            break
        time.sleep(2)
    else:
        raise ModopsError("[launch] SkyrimSE.exe already running; refusing second launch")
    game_save_backup(ctx)  # required before claiming the sole SKSE Popen
    cmd = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    print("[launch] " + subprocess.list2cmdline(cmd))
    launched_mono = time.monotonic() if play_session else None
    launched_wall = time.time() if play_session else None
    ctx._last_game_launch["launched_at"] = launched_wall
    managed = require_desktop_lease("modops_launch") is not None
    game_launch_claim(ctx)
    mo2 = subprocess.Popen(cmd, cwd=ctx.mo2, env=game_launch_env())
    ctx._last_game_launch["mo2_pid"] = mo2.pid
    guardian = ime_guard = owned_game = None

    def check_boot_lease(boundary):
        require_desktop_lease(boundary)
        if guardian is not None and guardian.lease_lost is True:
            raise DesktopLeaseError("PLAY focus guardian lost its desktop lease before handoff")

    def record_play_lease_loss(exc):
        info = ctx._last_game_launch
        supervision = info["play_supervision"]
        supervision["status"] = "DETACHED_LEASE_LOST"
        supervision["errors"].append(str(exc))
        info["game_closed"] = None
        recovery = {"handoff_delivered": info["booted"], "requires_drain": True,
                    "mo2": {"pid": mo2.pid}, "game": None}
        if owned_game is not None:
            try:
                recovery.update(owned_game.launch_identities())
            except OSError as error:
                recovery["identity_error"] = str(error)
        supervision["recovery"] = recovery

    try:
        if managed:
            owned_game = ManagedSkyrimProcess(mo2, ctx.game)
        deadline = time.monotonic() + timeout
        started = set()
        while time.monotonic() < deadline:
            require_desktop_lease("modops_wait_for_game")
            current = skyrim_pids()
            if owned_game is not None and current:
                owned_game.observe(current)
                if current != {owned_game.pid}:
                    ctx._last_game_launch["recovery_required_pids"] = sorted(current - {owned_game.pid})
                    raise ModopsError("[launch] Skyrim process ownership is unverified")
            game_pid_observed(ctx, current)
            started = current
            if started:
                break
            time.sleep(0.25 if managed else 2)
        if not started:
            raise ModopsError("[launch] SkyrimSE.exe not observed; crash: " + newest_crash(ctx))
        if len(started) != 1:
            raise ModopsError("[launch] expected exactly one new Skyrim PID")
        pid = next(iter(started))
        ctx._last_game_launch["game_pids"] = [pid]
        if owned_game is not None:  # lineage from the MO2 Popen was verified above
            ctx._last_game_launch["owned_game_pids"] = [pid]
        if play_session:
            from modops_stability import PlayFocusGuardian
            from modops_ime import GameImeGuard
            guardian = PlayFocusGuardian(
                pid, stamp=lambda: round(time.monotonic() - launched_mono, 2)).start()
            ime_guard = GameImeGuard(pid)
        boot_deadline = time.monotonic() + 60
        while time.monotonic() < boot_deadline:
            dialog = skyrim_dll_dialog()
            if dialog:
                raise ModopsError(f"[launch] DLL dialog: {dialog}")
            current = skyrim_pids()
            game_pid_observed(ctx, current)
            if not (current & started):
                raise ModopsError("[launch] SkyrimSE.exe exited during 60 s boot check: " + newest_crash(ctx))
            check_boot_lease("modops_boot_observe")
            if ime_guard is not None:
                ctx._last_game_launch["ime"] = ime_guard.ensure()
            time.sleep(2)
        check_boot_lease("modops_boot_complete")
        ctx._last_game_launch["booted"] = True
        print("[launch] BOOTED")
        if play_session:
            # PLAY belongs to the owner once BOOTED. A transient tasklist/IME
            # failure may detach supervision, but must NEVER kill their game.
            info = ctx._last_game_launch
            supervision = info["play_supervision"]
            supervision["status"] = "ACTIVE"
            consecutive_errors = 0
            _start_new_game_driver(ctx, pid)
            while True:
                try:
                    require_desktop_lease("play_observe")
                    if guardian.lease_lost is True:
                        raise DesktopLeaseError("PLAY focus guardian lost its desktop lease")
                    current = skyrim_pids()
                    extra = current - {pid}
                    if extra:
                        seen = set(info["extra_game_pids"])
                        newly_seen = extra - seen
                        info["extra_game_pids"] = sorted(seen | extra)
                        if newly_seen:
                            print("[play] additional Skyrim PID(s) observed; leaving games untouched: " +
                                  repr(sorted(newly_seen)))
                    consecutive_errors = 0
                    supervision["consecutive_errors"] = 0
                    if pid not in current:
                        require_desktop_lease("play_complete")
                        info["game_closed"] = not current
                        supervision["status"] = ("GAME_EXITED" if not current else
                                                 "DETACHED_OTHER_PIDS")
                        break
                    require_desktop_lease("play_ime")
                    if guardian.lease_lost is True:
                        raise DesktopLeaseError("PLAY focus guardian lost its desktop lease")
                    info["ime"] = ime_guard.ensure(hwnd=_skyrim_hwnd(pid))
                except DesktopLeaseError as exc:
                    record_play_lease_loss(exc)
                    return False
                except Exception as exc:
                    consecutive_errors += 1
                    supervision["consecutive_errors"] = consecutive_errors
                    message = f"{type(exc).__name__}: {exc}"
                    supervision["errors"].append(message)
                    supervision["errors"] = supervision["errors"][-5:]
                    print(f"[play] supervision warning {consecutive_errors}/5: {message}")
                    if consecutive_errors >= 5:
                        supervision["status"] = "DETACHED_AFTER_ERRORS"
                        info["game_closed"] = None  # no proof of exit
                        print("[play] supervision detached after 5 errors; owner's game left running")
                        break
                time.sleep(2)
        elif not keep_open:
            if owned_game is None:
                stop_owned_skyrim(set())
            else:
                owned_game.stop()
            if getattr(ctx, "_go_launch_budget", None) is not None:
                ctx._last_game_launch["game_closed"] = not skyrim_pids()
                if not ctx._last_game_launch["game_closed"]:
                    raise ModopsError("[launch] Skyrim did not close after boot check")
            try:
                mo2.wait(timeout=30)
            except subprocess.TimeoutExpired:
                mo2.terminate()
            print("[launch] game closed after the boot check (--play keeps it open)")
        return True
    except BaseException as exc:
        if play_session and isinstance(exc, DesktopLeaseError):
            record_play_lease_loss(exc)
            return False
        # Before BOOTED, an incomplete go launch is still ours to clean up.
        # After BOOTED in PLAY, the owner controls Skyrim: NEVER kill it here.
        if (getattr(ctx, "_go_launch_budget", None) is not None and
                not (play_session and ctx._last_game_launch["booted"])):
            if owned_game is not None:
                owned_game.stop()
            elif not managed:
                stop_owned_skyrim(set())
        raise
    finally:
        if guardian is not None:
            try:
                ctx._last_game_launch["focus_incidents"] = guardian.stop()
            except Exception as exc:
                # Guardian cleanup failure cannot terminate an owned PLAY game.
                ctx._last_game_launch["play_supervision"]["guardian_stop_error"] = (
                    f"{type(exc).__name__}: {exc}")
            if play_session:
                try:
                    guardian_evidence = guardian.evidence()
                    if isinstance(guardian_evidence, dict):
                        if (guardian_evidence.get("status") == "STOPPED_BY_CALLER" and
                                ctx._last_game_launch["play_supervision"]["status"] == "GAME_EXITED"):
                            guardian_evidence["status"] = "RUNNING_UNTIL_GAME_EXIT"
                        supervision = ctx._last_game_launch["play_supervision"]
                        supervision["guardian"] = guardian_evidence
                        if (guardian_evidence.get("status") == "STOPPED_LEASE_LOST"
                                and "recovery" not in supervision):
                            record_play_lease_loss(DesktopLeaseError(
                                "PLAY focus guardian lost its desktop lease during supervisor shutdown"))
                except Exception as exc:
                    ctx._last_game_launch["play_supervision"]["guardian_evidence_error"] = (
                        f"{type(exc).__name__}: {exc}")
        if owned_game is not None:
            owned_game.close()
        if play_session and ime_guard is not None:
            try:
                ctx._last_game_launch["ime"] = dict(ime_guard.last)
            except Exception as exc:
                ctx._last_game_launch["play_supervision"]["ime_evidence_error"] = (
                    f"{type(exc).__name__}: {exc}")
        if play_session and ctx._last_game_launch["booted"]:
            # Evidence since this one launch, including crashes while playing.
            # A log-reading failure must not become a reason to kill the game.
            try:
                from modops_stability import latest_crash
                ctx._last_game_launch["crash"] = latest_crash(ctx, after=launched_wall)
            except Exception as exc:
                ctx._last_game_launch["crash_check_error"] = (
                    f"{type(exc).__name__}: {exc}")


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
                if title and e.get("patch_for"):
                    # A patch (or translation) file is its own line: never fall back to the
                    # page's main files, whatever the category of the patch file is.
                    options = [f for f in candidates
                               if str(f.get("category", "")).upper() not in ("ARCHIVED", "OLD_VERSION", "REMOVED", "DELETED")
                               and str(f.get("name", "")).casefold().startswith(title.casefold())]
                elif title:
                    matching = [f for f in options if str(f.get("name", "")).casefold().startswith(title.casefold())]
                    if matching:
                        options = matching
                options = [f for f in options if version_newer(f.get("version", ""), current)]
                if options:
                    best = max(options, key=lambda x: runtime_tuple(x.get("version")))
                    rows.append({"name": e["name"], "source": "nexus", "installed": current,
                                 "available": best["version"], "modid": e["modid"],
                                 "fileid": int(best["fileId"]), "entry": e,
                                 "file_name": str(best.get("name") or ""),
                                 "file_version": str(best.get("version") or "")})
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


def initialize_go_profile_marker(ctx: Context):
    """Claim a fresh go profile before audits can leave unowned output behind."""
    if ctx.dry:
        return
    marker = ctx.profile_dir / ".modops-minimal-profile.json"
    ownership = {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    try:
        ctx.profile_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        # Only exact audit leftovers can be adopted. An empty or foreign
        # directory is not evidence that ModOps created the profile.
        folder = ctx.profile_dir
        if (not folder.is_dir() or folder.is_symlink() or folder.is_junction()
                or marker.exists() or marker.is_symlink()):
            return
        leftovers = list(folder.iterdir())
        permitted = {"modops-requirements.json", "modops-requirements-cache.json"}
        if (leftovers and all(
                path.name in permitted and path.is_file()
                and not path.is_symlink() for path in leftovers)):
            write_json(marker, ownership)
            print(f"[profile] adopted aborted go leftovers in {ctx.profile}")
        return
    write_json(marker, ownership)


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


def build_identity():
    """Commit and worktree state, so a run log binds to one revision."""
    def git(*cmd):
        try:
            done = subprocess.run(["git", "-C", str(ROOT), *cmd], capture_output=True,
                                  text=True, timeout=20, creationflags=NO_WINDOW)
            return done.stdout.strip() if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    head = git("rev-parse", "HEAD")
    if head is None:
        return "commit unknown (no git)"
    dirty = git("status", "--porcelain", "--untracked-files=no")
    return f"commit {head}" + (" dirty" if dirty else " clean")


def xedit_executable(ctx: Context):
    explicit = pinned_override("xedit")
    if explicit:
        return explicit
    candidates = [ctx.tools / "xEdit" / "SSEEdit.exe", ctx.mo2 / "tools" / "SSEEdit.exe"]
    # Versioned installs such as MO2/tools/xEdit-4.1.5f/SSEEdit64.exe, newest name last.
    for base in (ctx.tools, ctx.mo2 / "tools"):
        if base.is_dir():
            for folder in sorted(base.glob("xEdit*"), reverse=True):
                candidates += [folder / "SSEEdit64.exe", folder / "SSEEdit.exe"]
    present = [path for path in candidates if path.is_file()]
    for path in present:
        if toolpins.matches("xedit", path):
            return path
    return pinned_tool("xedit", present[0]) if present else None


def run_quick_auto_clean(ctx: Context, dirty, active, *, allowlist=None):
    """xEdit Quick Auto Clean for allowlisted dirty plugins only (official DLC masters plus
    config/quick-auto-clean.json; modops_deleted_records.qac_allowlist). The plugin must come from
    an MO2 mod with an install receipt: the cleaned SHA-256 is recorded there (quick_auto_clean),
    so a later go skips a plugin that is still that file and a reinstall cleans it again."""
    from modops_conflicts import plugin_paths
    from modops_deleted_records import qac_allowlist
    allowed = qac_allowlist() if allowlist is None else {str(p).casefold() for p in allowlist}
    paths = plugin_paths(ctx.mo2, ctx.game, active)
    exe = xedit_executable(ctx)
    outcome = []
    for plugin in dirty:
        if not isinstance(plugin, str) or not plugin.lower().endswith((".esp", ".esm", ".esl")):
            raise ModopsError("dirty_plugins must name ESP/ESM/ESL files")
        target = paths.get(plugin.casefold())
        if plugin.casefold() not in allowed:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "NOT_ALLOWLISTED"})
            continue
        if not target or not target["provider"]:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "NOT_AN_INSTALLED_MO2_PLUGIN"})
            continue
        receipt_path = ctx.mo2 / "mods" / target["provider"] / ".modops-install.json"
        try:
            receipt = load_json(receipt_path) if receipt_path.is_file() else None
        except (OSError, ValueError):
            receipt = None
        if not isinstance(receipt, dict):
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "NO_INSTALL_RECEIPT"})
            continue
        before = sha256(target["path"])
        cleaned = receipt.get("quick_auto_clean") if isinstance(receipt.get("quick_auto_clean"), dict) else {}
        record = cleaned.get(plugin.casefold())
        if isinstance(record, dict) and record.get("after_sha256") == before:
            outcome.append({"plugin": plugin, "status": "CURRENT", "sha256": before})
        elif (isinstance(record, dict) and record.get("output") == "OUTPUT_IN_OVERWRITE"
              and record.get("before_sha256") == before):
            # This exact mod file was already cleaned into overwrite: report it, never rerun xEdit.
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "OUTPUT_IN_OVERWRITE",
                            "sha256": before})
        elif exe is None:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "XEDIT_NOT_INSTALLED"})
        elif ctx.game is None or not (ctx.ini / "Skyrim.ini").is_file():
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "GAME_DATA_OR_INI_NOT_CONFIGURED"})
        else:
            args = ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"),
                    "-I:" + str(ctx.ini / "Skyrim.ini"), plugin]
            run_mo2_generator(ctx, exe, args, "xEdit Quick Auto Clean")
            overwrite = ctx.mo2 / "overwrite" / target["name"]
            if overwrite.is_file():
                # The cleaned copy is not the receipt's file: record that this mod file was
                # cleaned into overwrite (keyed to its SHA-256) so the next go does not redo it.
                record = {"before_sha256": before, "after_sha256": None, "output": "OUTPUT_IN_OVERWRITE",
                          "overwrite_sha256": sha256(overwrite), "cleaned_at": now()}
                write_json(receipt_path, dict(receipt, quick_auto_clean=dict(cleaned, **{plugin.casefold(): record})))
                outcome.append({"plugin": plugin, "status": "UNVERIFIED", "reason": "OUTPUT_IN_OVERWRITE",
                                **record})
                continue
            after = sha256(target["path"])
            record = {"before_sha256": before, "after_sha256": after, "changed": before != after,
                      "cleaned_at": now()}
            write_json(receipt_path, dict(receipt, quick_auto_clean=dict(cleaned, **{plugin.casefold(): record})))
            outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome


CLEAN_MASTERS_MOD = "ModOps - Cleaned Vanilla Masters"
CLEAN_MASTERS_RECEIPT = ".modops-clean-masters.json"


def clean_masters_owned(folder: Path) -> bool:
    return (folder.is_dir() and not folder.is_symlink() and (folder / CLEAN_MASTERS_RECEIPT).is_file())


def clean_official_masters(ctx: Context):
    """DynDOLOD/STEP way: xEdit Quick Auto Clean on copies of the official masters, kept in a
    generated MO2 mod that overrides the game Data files (never modified). The receipt keys each
    copy to the source SHA-256, so xEdit reruns only after a game update. Skyrim.esm is never cleaned."""
    from modops_deleted_records import OFFICIAL_CLEAN_MASTERS
    mod = ctx.mo2 / "mods" / CLEAN_MASTERS_MOD
    receipt_path = mod / CLEAN_MASTERS_RECEIPT
    if mod.exists() and not clean_masters_owned(mod):
        raise ModopsError(f"{CLEAN_MASTERS_MOD}: refusing to use a non-owned folder")
    try:
        receipt = load_json(receipt_path) if receipt_path.is_file() else {}
    except (OSError, ValueError):
        receipt = {}
    masters = receipt.get("masters") if isinstance(receipt.get("masters"), dict) else {}
    exe = xedit_executable(ctx)
    outcome, enabled = [], False
    for plugin in OFFICIAL_CLEAN_MASTERS:
        source = ctx.game / "Data" / plugin if ctx.game else None
        if source is None or not source.is_file():
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "NOT_IN_GAME_DATA"})
            continue
        before, copy = sha256(source), mod / plugin
        record = masters.get(plugin.casefold())
        if (isinstance(record, dict) and record.get("source_sha256") == before and copy.is_file()
                and sha256(copy) == record.get("cleaned_sha256")):
            outcome.append({"plugin": plugin, "status": "CURRENT", "sha256": before})
            continue
        if exe is None:
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "XEDIT_NOT_INSTALLED"})
            continue
        if not (ctx.ini / "Skyrim.ini").is_file():
            outcome.append({"plugin": plugin, "status": "SKIP", "reason": "GAME_DATA_OR_INI_NOT_CONFIGURED"})
            continue
        mod.mkdir(parents=True, exist_ok=True)
        if not (mod / "meta.ini").exists():
            write_text(mod / "meta.ini", "[General]\ncategory=0\n")
        masters.pop(plugin.casefold(), None)
        write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD,
                                  "masters": masters})  # unfinished copy stays unkeyed
        shutil.copy2(source, copy)
        if not enabled:
            _enable_mod_top(ctx, CLEAN_MASTERS_MOD)  # xEdit must see the copy through the VFS
            enabled = True
        run_mo2_generator(ctx, exe, ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"),
                                     "-I:" + str(ctx.ini / "Skyrim.ini"), plugin],
                          "xEdit Quick Auto Clean (vanilla master)")
        overwrite = ctx.mo2 / "overwrite" / plugin
        if overwrite.is_file():  # the VFS redirects xEdit's save of the copy into overwrite
            os.replace(overwrite, copy)
        after = sha256(copy)
        record = {"source_sha256": before, "cleaned_sha256": after, "changed": before != after,
                  "cleaned_at": now()}
        masters[plugin.casefold()] = record
        write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD,
                                  "masters": masters})
        outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome


def _enable_mod_top(ctx: Context, name: str):
    """Make sure modlist.txt has an enabled row for name (new rows go to the top = highest priority)."""
    modlist = ctx.profile_dir / "modlist.txt"
    rows = modlist.read_text(encoding="utf-8-sig").splitlines()
    for i, row in enumerate(rows):
        if row[:1] in ("+", "-") and row[1:].strip().casefold() == name.casefold():
            rows[i] = "+" + row[1:]
            break
    else:
        top = next((i for i, row in enumerate(rows) if not row.startswith("#")), len(rows))
        rows.insert(top, "+" + name)
    write_text(modlist, "\n".join(rows) + "\n")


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
        contents = "# Generated by Dragon Break Workshop" + chr(10) + "".join(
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


def apply_synthesis(ctx, entries, config):
    """Run the locked pipeline and preserve every existing profile activation."""
    if not _synthesis_configured(config):
        return entries, {"status": "NOT_CONFIGURED"}
    name = simple_name(config.get("output_mod", "Synthesis Output"))
    locked = dict(config)
    locked["cli"] = ensure_synthesis_bundle(ctx)
    saved = snapshot(ctx, mods=[name])
    try:
        result = run_synthesis(ctx, locked)
        if result.get("status") not in ("GENERATED", "CURRENT"):
            raise ModopsError("configured Synthesis did not produce a verified output")
        plugins = result.get("plugins")
        if (result.get("output_mod") != name or not isinstance(plugins, list) or not plugins
                or plugins != config.get("outputs")):
            raise ModopsError("Synthesis returned an unexpected output contract")
        modlist = ctx.profile_dir / "modlist.txt"
        plugin_file = ctx.profile_dir / "plugins.txt"
        order_file = ctx.profile_dir / "loadorder.txt"
        mods = modlist.read_text(encoding="utf-8-sig").splitlines()
        plugin_rows = plugin_file.read_text(encoding="utf-8-sig").splitlines()
        order = order_file.read_text(encoding="utf-8-sig").splitlines() if order_file.is_file() else []
        matching = [line for line in mods if line.startswith(("+", "-"))
                    and line[1:].strip().casefold() == name.casefold()]
        if len(matching) > 1:
            raise ModopsError("duplicate Synthesis output mod rows")
        if not matching:
            mods.append("+" + name)
        enabled = not matching or matching[0].startswith("+")
        ordered_output_rows = []
        for plugin in plugins:
            indices = [i for i, line in enumerate(plugin_rows)
                       if line.strip() and not line.lstrip().startswith("#")
                       and line.strip().lstrip("*").casefold() == plugin.casefold()]
            if len(indices) > 1:
                raise ModopsError(f"duplicate Synthesis output plugin row: {plugin}")
            if indices:
                row = plugin_rows.pop(indices[0])
                if not enabled and row.startswith("*"):
                    row = row[1:]
            else:
                row = ("*" if enabled else "") + plugin
            ordered_output_rows.append(row)
        output_keys = {p.casefold() for p in plugins}
        order = [line for line in order if line.strip().lstrip("*").casefold() not in output_keys]
        order_keys = {line.strip().lstrip("*").casefold() for line in order}
        for line in plugin_rows:
            item = line.strip().lstrip("*")
            if item and not item.startswith("#") and item.casefold() not in order_keys:
                order.append(item)
                order_keys.add(item.casefold())
        plugin_rows.extend(ordered_output_rows)
        order.extend(plugins)
        write_text(modlist, "\n".join(mods) + "\n")
        write_text(plugin_file, "\n".join(plugin_rows) + "\n")
        write_text(order_file, "\n".join(order) + "\n")
        repair_active_masters(ctx)
        from modops_stability import capacity
        if capacity(ctx, fix=False)["over_capacity"]:
            raise ModopsError("Synthesis output exceeds plugin capacity")
        # Activation/repair can change inputs. Only the runner can certify the
        # complete winning inputs, configuration and tool closure.
        checked = run_synthesis(ctx, locked)
        if (checked.get("status") not in ("GENERATED", "CURRENT")
                or checked.get("output_mod") != name or checked.get("plugins") != plugins):
            raise ModopsError("Synthesis output changed during post-activation validation")
        if checked["status"] == "GENERATED":
            result = checked
        updated = list(entries)
        if not any(row["name"].casefold() == name.casefold() for row in updated):
            updated.append({"name": name, "kind": "generated", "priority": 999999,
                            "enabled": True, "plugins": plugins,
                            "after": [row["name"] for row in entries]})
        print(f"[synthesis] {result['status']}: {name}" +
              (" (left disabled)" if not enabled else ""))
        return updated, result
    except BaseException:
        restore(saved)
        raise


def run_conflicts(ctx: Context, entries, *, fix=False, wait_seconds=None, synthesis=True):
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
    if synthesis and _synthesis_configured(synthesis_config):
        touched.append(simple_name(synthesis_config.get("output_mod", "Synthesis Output")))
    touched.append(CLEAN_MASTERS_MOD)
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
        output["synthesis"] = {"status": "DEFERRED"} if not synthesis else {"status": "NOT_CONFIGURED"}
        active = ordered_mods(profile)
        output["clean_masters"] = clean_official_masters(ctx)
        from modops_deleted_records import OFFICIAL_CLEAN_MASTERS
        official = {name.casefold() for name in OFFICIAL_CLEAN_MASTERS}
        output["xedit"] = run_quick_auto_clean(
            ctx, [p for p in dirty if str(p).casefold() not in official], ordered_mods(profile))
        if synthesis:
            all_entries, output["synthesis"] = apply_synthesis(ctx, all_entries, synthesis_config)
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


def _grass_safety_failure(error):
    """Do not downgrade a backup/rollback failure masked by cleanup errors."""
    from modops_stability import GrassSafetyError
    pending, seen = [error], set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, GrassSafetyError):
            return True
        pending.extend(cause for cause in (current.__cause__, current.__context__) if cause)
    return False


def run_scale_command(args):
    from modops_stability import (
        baseline_status,capacity,tune,skse_scan,loot_sort,soak,
        hardware_report,disk_preflight,grass_precache,crash_capture_preflight)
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
        from modops_plugincheck import gate as plugin_gate
        plugin_gate(ctx, fix=False)  # compat never deactivates plugins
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
        result=go_c1(ctx) if getattr(args, "c1", False) else go_readback(ctx) if getattr(args, "readback", False) else tune(ctx,fps=args.fps,vrr=args.vrr,dry_run=args.dry_run)
    elif command=="skse-scan":
        result=skse_scan(ctx,fix=args.fix)
    elif command=="loot":
        result=loot_sort(ctx,provision=not args.no_provision)
        lock_lod_order(ctx)
        write_json(ctx.profile_dir/"modops-loot.json",result)
    elif command=="soak":
        result=soak(ctx,minutes=args.minutes,qa_save=args.qa_save)
    elif command=="grass" and getattr(args,"runtime",False):
        import modops_ngio
        scale=load_json(ctx.catalogue).get("scale", {})
        result=modops_ngio.ngio_runtime(
            ctx,execute=args.execute,only_worlds=(args.worlds.split(";") if args.worlds else None),
            budget_seconds=(args.budget_minutes*60 if args.budget_minutes else scale.get("ngio_budget_seconds")),
            max_restarts=args.max_restarts)
        write_json(ctx.profile_dir/"modops-grass-status.json",result)
        print(f"[grass] NGIO runtime {result['state']}: {result['status']}")
    elif command=="grass":
        from modops_stability import GrassSafetyError
        write_json(ctx.profile_dir/"modops-grass-status.json",
                   {"status": "SKIPPED", "reason": "grass evidence refresh in progress",
                    "runtime_evidence": "UNVERIFIED"})
        try:
            scale=load_json(ctx.catalogue).get("scale", {})
            result=grass_precache(ctx,execute=args.execute,
                                  timeout_seconds=int(scale.get("grass_timeout_seconds", 10800)))
        except GrassSafetyError:
            raise
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            if _grass_safety_failure(exc):
                raise
            result={"status": "SKIPPED", "reason": str(exc)}
        result["runtime_evidence"] = "UNVERIFIED"
        write_json(ctx.profile_dir/"modops-grass-status.json",result)
        print("[grass] offline FasterNGIO cache evidence only; runtime UNVERIFIED")
        if args.execute and result.get("status") in ("SKIPPED", "FAILED"):
            print(json.dumps(result,ensure_ascii=False,indent=2,default=str))
            return 1
    elif command=="baseline":
        result=baseline_status(ctx,read_catalogue(ctx))
    elif command=="preflight":
        result={"hardware":hardware_report(ctx),
                "disk":disk_preflight(ctx,read_catalogue(ctx)),
                "crash_capture":crash_capture_preflight(ctx)}
    else:
        raise ModopsError("unknown stability command")
    print(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    if command=="capacity" and result.get("over_capacity"):
        return 1
    if command=="baseline" and not result["ready"]:
        return 1
    if command=="soak" and result.get("status")!="PASS":
        return 1
    if command=="tune" and getattr(args, "readback", False) and result["status"]=="FAIL":
        return 1
    if command=="tune" and getattr(args, "c1", False) and result["status"]!="PASS":
        return 1
    return 0


_PATCH_TAIL_PREFIXES = ("modops - cht fill", "modops - face forward")


def _conflict_patch_rows(ctx, plugins):
    """Make the profile rows of the conflict patch match `plugins` (its part plugin names): the mod
    row at the top of modlist.txt and the plugins last in plugins.txt/loadorder.txt, or all of them
    removed. A mod row the owner disabled stays disabled and then carries no plugin rows."""
    import modops_conflict_patch as cp
    name = cp.MOD_NAME.casefold()
    profile = ctx.profile_dir
    modlist = profile / "modlist.txt"
    rows = modlist.read_text(encoding="utf-8-sig").splitlines() if modlist.is_file() else []
    is_mine = lambda line: line[:1] in "+-" and line[1:].strip().casefold() == name
    mine = [line for line in rows if is_mine(line)]
    mod_rows = [line for line in rows if not is_mine(line)]
    enabled = bool(plugins) and (not mine or mine[0].startswith("+"))
    if plugins:
        top = next((i for i, line in enumerate(mod_rows) if not line.startswith("#")), len(mod_rows))
        mod_rows.insert(top, mine[0] if mine else "+" + cp.MOD_NAME)
    updates = {"modlist.txt": mod_rows}
    ours = {p.casefold() for p in plugins} | {cp.part_name(n).casefold() for n in range(1, 33)}
    for filename, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
        path = profile / filename
        lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
        kept = [line for line in lines
                if not (line.strip() and not line.lstrip().startswith("#")
                        and line.strip().lstrip("*").strip().casefold() in ours)]
        if enabled:
            # After the last ordinary plugin row (T12b-5): the fills and Face Forward read the patch
            # as an input, so they load after it, and a fill that LOOT moved ahead of ordinary
            # plugins must not pull the patch forward. Without ordinary rows it goes before the
            # first fill or Face Forward row, else last.
            def tail_row(line):
                return line.strip().lstrip("*").strip().casefold().startswith(_PATCH_TAIL_PREFIXES)
            rows = [i for i, line in enumerate(kept)
                    if line.strip() and not line.lstrip().startswith("#")]
            normal = [i for i in rows if not tail_row(kept[i])]
            tail = (normal[-1] + 1 if normal
                    else next((i for i in rows if tail_row(kept[i])), len(kept)))
            kept[tail:tail] = [star + p for p in plugins]
        updates[filename] = kept
    for filename, lines in updates.items():
        text = "\n".join(lines) + "\n"
        path = profile / filename
        if not path.is_file() or path.read_text(encoding="utf-8-sig") != text:
            write_text(path, text)
    return enabled


def retire_leveled_merge(ctx):
    """Migration: the old "ModOps - Leveled List Merge" mod and plugin are replaced by the conflict
    patch. Its owned folder is removed through a snapshot and its profile rows dropped; a folder
    without the old receipt is left alone."""
    import modops_leveled as lv
    folder = ctx.mo2 / "mods" / lv.MOD_NAME
    plugin = lv.OUTPUT_NAME.casefold()
    profile = ctx.profile_dir
    rows_present = False
    for filename in ("modlist.txt", "plugins.txt", "loadorder.txt"):
        path = profile / filename
        if path.is_file() and any(
                line.strip().lstrip("+-*").strip().casefold() in (lv.MOD_NAME.casefold(), plugin)
                for line in path.read_text(encoding="utf-8-sig").splitlines()):
            rows_present = True
    owned = False
    if folder.is_dir() and not folder.is_symlink():
        try:
            receipt = load_json(folder / lv.RECEIPT_NAME)
            owned = receipt.get("schema") == lv.RECEIPT_SCHEMA and receipt.get("mod") == lv.MOD_NAME
        except (OSError, ValueError, AttributeError):
            owned = False
        if not owned:
            print(f"[conflict-patch] {lv.MOD_NAME} is not an owned folder; left in place")
    if not owned and not rows_present:
        return False
    if owned:
        snapshot(ctx, mods=[lv.MOD_NAME])
        _rmtree(folder)
    for filename in ("modlist.txt", "plugins.txt", "loadorder.txt"):
        path = profile / filename
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        target = lv.MOD_NAME.casefold() if filename == "modlist.txt" else plugin
        kept = [line for line in lines
                if not (line.strip() and not line.lstrip().startswith("#")
                        and line.strip().lstrip("+-*").strip().casefold() == target)]
        if kept != lines:
            write_text(path, "\n".join(kept) + "\n")
    for stale in ("modops-leveled-hashes.json", "modops-leveled-merge.json"):
        try:
            (profile / stale).unlink()
        except OSError:
            pass
    print(f"[conflict-patch] retired the old {lv.MOD_NAME} mod and plugin")
    return True


def generate_conflict_patch(ctx, entries=None):
    """Write "ModOps - Conflict Patch.esp" (numbered parts when it outgrows one plugin).

    Runs in go after the final LOOT and before the CHT fill. It forwards what Bash Tags, rule (a) and
    pure additions say should survive a conflict and merges leveled lists. The plugin is rebuilt only
    when the fingerprint (masterlist sha256, active plugins and string tables with sha256, rules and
    vmad-fixes version, scale switch, exclusion set, Bash Tags)
    changes; the mod folder is generator-owned (receipt .modops-generate.json).
    scale.conflict_patch in the catalogue turns it off.
    """
    import modops_bashtags as bt
    import modops_conflict_patch as cp
    import modops_conflicts as conflicts
    import modops_translate as tr
    catalogue = load_json(ctx.catalogue) if getattr(ctx, "catalogue", None) and ctx.catalogue.is_file() else {}
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    switch = scale.get("conflict_patch", True) if isinstance(scale, dict) else True
    output = ctx.mo2 / "mods" / cp.MOD_NAME
    receipt = {}
    if output.exists() or output.is_symlink():
        if output.is_symlink() or not output.is_dir():
            raise ModopsError(f"{cp.MOD_NAME}: output is not an owned directory")
        try:
            receipt = load_json(output / cp.RECEIPT_NAME)
        except (OSError, ValueError):
            raise ModopsError(f"{cp.MOD_NAME}: refusing to overwrite a non-owned folder")
        if receipt.get("schema") != cp.RECEIPT_SCHEMA or receipt.get("mod") != cp.MOD_NAME:
            raise ModopsError(f"{cp.MOD_NAME}: refusing to overwrite a non-owned folder")
    if getattr(ctx, "dry", False):
        print("[conflict-patch] dry run; skipped")
        return {"status": "DRY_RUN"}
    retire_leveled_merge(ctx)
    if switch is False:
        if output.is_dir():
            _rmtree(output)
        _conflict_patch_rows(ctx, [])
        print("[conflict-patch] disabled by scale.conflict_patch")
        return {"status": "DISABLED"}
    enabled = [m for m in conflicts.ordered_mods(ctx.profile_dir) if m.casefold() != cp.MOD_NAME.casefold()]
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
    ours = {cp.part_name(n).casefold() for n in range(1, 33)}
    active = [p for p in tr.active_plugins(ctx.profile_dir) if p.casefold() not in ours]
    names, seen = [], set()
    for plugin in [*BASE_MASTERS, *active]:
        if plugin.casefold() not in seen:
            seen.add(plugin.casefold())
            names.append(plugin)
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx))
             if p.casefold() in visible and p.casefold() not in ours]
    masterlist, masterlist_sha = None, None
    try:
        from modops_stability import LOOT_MASTERLIST_PIN
        path = ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml"
        if path.is_file():
            masterlist = bt.load_masterlist(path, LOOT_MASTERLIST_PIN["sha256"])
            masterlist_sha = masterlist.sha256
    except (bt.MasterlistError, OSError, ValueError, KeyError) as exc:
        print(f"[conflict-patch] masterlist not used: {type(exc).__name__}: {exc}")
    pin_info = {}
    if masterlist_sha:
        from modops_stability import LOOT_MASTERLIST_PIN
        pin_info = cp.masterlist_pin_info(LOOT_MASTERLIST_PIN)
        if pin_info.get("stale"):
            print(f"[conflict-patch] warning: masterlist pin is {pin_info['age_days']} day(s) old")
    cache_file = ctx.profile_dir / "modops-conflict-patch-hashes.json"
    try:
        hashes = load_json(cache_file) if cache_file.is_file() else {}
    except (OSError, ValueError):
        hashes = {}
    if not isinstance(hashes, dict):
        hashes = {}
    before = json.dumps(hashes, sort_keys=True)
    # The exclusion set and the Bash Tags are inputs too: they change without any plugin byte changing.
    generated = set(conflicts.generator_owners(ctx.mo2 / "mods", mods=enabled)) | set(conflicts.GENERATOR_PLUGIN_NAMES)
    generated |= {p.casefold() for p in order if p.casefold().startswith("modops - ")}
    roots = [Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else []
    roots += [ctx.mo2 / "mods" / m for m in enabled]
    tagger = cp.Tagger(order, visible, masterlist, cp.FileFacts(roots, getattr(ctx, "game", None)))
    # "ModOps - *" outputs come and go after the patch (fills, Face Forward); they never stale it.
    excluded = {g for g in generated if not g.startswith("modops - ")}
    fingerprint = cp.fingerprint(order, visible, masterlist_sha, switch is not False, cache=hashes,
                                 exclusions=excluded, tags=tagger.tags)
    # E2: LOD staleness uses the patch inputs without the LOD outputs (a copy keeps the cache whole).
    lod_fp = cp.lod_input_fingerprint(order, visible, masterlist_sha, switch is not False, cache=dict(hashes),
                                      exclusions=excluded, tags=tagger.tags)
    if json.dumps(hashes, sort_keys=True) != before:
        write_json(cache_file, hashes)
    listed = [p for p in receipt.get("plugins", []) if isinstance(p, str)]
    if receipt.get("fingerprint") == fingerprint:
        if (receipt.get("lod_fingerprint") != lod_fp or receipt.get("masterlist") != pin_info) and output.is_dir():
            receipt["lod_fingerprint"] = lod_fp
            receipt["masterlist"] = pin_info
            write_json(output / cp.RECEIPT_NAME, receipt)
        # a plugin in the folder that the receipt does not list is stale output (an old part)
        stray = [p.name for p in output.iterdir()
                 if p.is_file() and p.suffix.casefold() in (".esp", ".esm", ".esl") and p.name not in listed]
        files = receipt.get("files", {})
        if not stray and listed and all((output / p).is_file() and sha256(output / p) == files.get(p) for p in listed):
            _conflict_patch_rows(ctx, listed)
            print(f"[conflict-patch] current: {receipt.get('records', 0)} record(s) in {len(listed)} plugin(s)")
            record_tool(ctx, "conflict-patch", "CURRENT", "inputs and plugin hashes unchanged")
            return {"status": "CURRENT", "records": receipt.get("records", 0), "masterlist": pin_info}
        if not stray and receipt.get("plugins") == []:
            _conflict_patch_rows(ctx, [])
            print("[conflict-patch] current: nothing to patch")
            record_tool(ctx, "conflict-patch", "CURRENT", "inputs unchanged; nothing to patch")
            return {"status": "CURRENT", "records": 0, "masterlist": pin_info}
    record_tool(ctx, "conflict-patch", "RAN", "no receipt" if not receipt else
                "plugin, rule or Bash Tag inputs changed" if receipt.get("fingerprint") != fingerprint
                else "output missing or changed")
    result = cp.run(order, visible, generated, tagger.tags)
    summary = cp.summarize(result)
    fix_rows = result.get("vmad_fixes", [])
    fix_skipped = [r for r in fix_rows if r.get("status") == cp.FIX_SKIPPED]
    summary["vmad_fix"] = {"configured": len(fix_rows), "skipped": len(fix_skipped),
                           "invariant": not fix_skipped}  # E9 reads this from the receipt
    summary["masterlist"] = pin_info
    owner_type = cp.type_lookup(result["analysis"]["meta"])
    data_parts = []
    for number, items in enumerate(result["parts"], 1):
        data, info = cp.build_plugin(items, order, visible, number)
        data_parts.append((info["name"], data, info))
    summary["masters"] = {name: len(info["masters"]) for name, _d, info in data_parts}
    if not data_parts:
        if output.is_dir():
            _rmtree(output)
        output.mkdir(parents=True)
        write_json(output / cp.RECEIPT_NAME, {"schema": cp.RECEIPT_SCHEMA, "mod": cp.MOD_NAME,
                                              "fingerprint": fingerprint, "lod_fingerprint": lod_fp,
                                              "masterlist": pin_info, "plugins": [], "files": {},
                                              "records": 0, "summary": summary})
        write_json(ctx.profile_dir / "modops-conflict-patch.json", summary)
        _conflict_patch_rows(ctx, [])
        print("[conflict-patch] nothing to patch; no plugin")
        return {"status": "EMPTY", "records": 0, "masterlist": pin_info}
    with inherited_temp_dir(ctx.mo2, ".modops-cpatch-") as temp:
        for name, data, info in data_parts:
            staged = Path(temp) / name
            staged.write_bytes(data)
            cp.validate_plugin(staged, info, order, visible, owner_type)
        if output.is_dir():
            _rmtree(output)
        output.mkdir(parents=True)
        for name, _data, _info in data_parts:
            shutil.copy2(Path(temp) / name, output / name)
    names_out = [name for name, _d, _i in data_parts]
    records = sum(info["records"] for _n, _d, info in data_parts)
    write_json(output / cp.RECEIPT_NAME, {"schema": cp.RECEIPT_SCHEMA, "mod": cp.MOD_NAME,
                                          "fingerprint": fingerprint, "lod_fingerprint": lod_fp,
                                          "masterlist": pin_info, "plugins": names_out,
                                          "files": {n: sha256(output / n) for n in names_out},
                                          "records": records, "summary": summary})
    _conflict_patch_rows(ctx, names_out)
    write_json(ctx.profile_dir / "modops-conflict-patch.json", summary)
    print(f"[conflict-patch] generated: {records} record(s), {len(names_out)} plugin(s); "
          f"{summary['skipped']} skipped"
          + (f"; masterlist pin {pin_info['age_days']} day(s) old" if pin_info.get("age_days") is not None else ""))
    return {"status": "GENERATED", "records": records, "masterlist": pin_info}


def go_conflict_patch(ctx, entries=None):
    """go step: a failure warns and deactivates the patch plugins (like Face Forward); go goes on.
    The outcome and the receipt fingerprint go into the go report for the done report (E9)."""
    result = _go_conflict_patch(ctx, entries)
    report = getattr(ctx, "_go_report", None)
    if isinstance(report, dict) and isinstance(result, dict):
        info = {"status": result.get("status")}
        try:
            import modops_conflict_patch as cp
            receipt = load_json(ctx.mo2 / "mods" / cp.MOD_NAME / cp.RECEIPT_NAME)
            info["fingerprint"] = receipt.get("fingerprint")
        except (OSError, ValueError, TypeError, AttributeError):
            info["fingerprint"] = None
        report["conflict_patch"] = info
    return result


def _go_conflict_patch(ctx, entries=None):
    try:
        return generate_conflict_patch(ctx, entries)
    except Exception as exc:
        print(f"[conflict-patch] warning: patch failed: {type(exc).__name__}: {exc}")
        try:
            import modops_conflict_patch as cp
            ours = {cp.part_name(n).casefold() for n in range(1, 33)}
            plugins = ctx.profile_dir / "plugins.txt"
            lines = plugins.read_text(encoding="utf-8-sig").splitlines() if plugins.is_file() else []
            kept = [line.lstrip("*") if line.strip().lstrip("*").strip().casefold() in ours else line
                    for line in lines]
            if kept != lines:
                write_text(plugins, "\n".join(kept) + "\n")
                print("[conflict-patch] deactivated the conflict patch plugin(s) after the failure")
        except Exception as err:
            print(f"[conflict-patch] warning: could not deactivate the plugin(s): {err}")
        return {"status": "FAILED", "reason": str(exc)}


CHT_FILL_RECEIPT = ".modops-cht-fill.json"
CHT_FILL_REPORTS = ("cht-fit.json", "cht-dictionary-harvested.json", "cht-fill-summary.json",
                    "cht-todo.json")
CHT_FILL_PARK = "parked-cht-fill"


def _cht_fill_park(ctx):
    backup = getattr(ctx, "backup", None)
    return Path(backup) / CHT_FILL_PARK if backup else None


def park_rebuilt_cht_fill(ctx, snap):
    """A failed go restores a CHT fill it rebuilt, because the rebuild was made against the load
    order the restore takes back. The rebuilt fill and its reports are copied under the backup
    root first; the next fill run republishes them, instead of rebuilding, when its input
    fingerprint equals theirs. Returns the park folder or None."""
    import modops_translate as tr
    park = _cht_fill_park(ctx)
    manifest = load_json(Path(snap) / "manifest.json")
    rec = next((r for r in manifest.get("records", []) if r.get("root") == "mods"
                and str(r.get("rel", "")).casefold() == tr.FILL_MOD.casefold()), None)
    folder = ctx.mo2 / "mods" / tr.FILL_MOD
    if park is None or rec is None or not rec["exists"] or not _generator_output_current(folder):
        return None
    receipt = load_json(folder / CHT_FILL_RECEIPT)
    reports = receipt.get("report_outputs")
    reports_dir = ctx.profile_dir / "modops-translate"
    if (not receipt.get("fingerprint") or not isinstance(reports, dict)
            or set(reports) != set(CHT_FILL_REPORTS)
            or any(not (reports_dir / n).is_file() or sha256(reports_dir / n) != d
                   for n, d in reports.items())):
        return None
    stage = park.with_name(park.name + ".tmp")
    for path in (stage, park):
        if path.exists():
            _rmtree(path)
    (stage / "reports").mkdir(parents=True)
    for report in CHT_FILL_REPORTS:
        shutil.copy2(reports_dir / report, stage / "reports" / report)
    shutil.copytree(folder, stage / "output")
    os.replace(stage, park)
    return park


def _parked_cht_fill(ctx, name, schema, fingerprint):
    """Receipt of the parked fill when it was built from exactly these inputs and is intact."""
    park = _cht_fill_park(ctx)
    if park is None or not park.is_dir():
        return None
    out = park / "output"
    try:
        receipt = load_json(out / CHT_FILL_RECEIPT)
        reports = receipt.get("report_outputs")
        if (receipt.get("schema") != schema or receipt.get("mod") != name
                or receipt.get("fingerprint") != fingerprint
                or not isinstance(receipt.get("plugins"), list)
                or not isinstance(reports, dict) or set(reports) != set(CHT_FILL_REPORTS)):
            return None
        entries = list(out.rglob("*"))
        if any(p.is_symlink() for p in entries):
            return None
        actual = {p.relative_to(out).as_posix(): sha256(p) for p in entries
                  if p.is_file() and p.relative_to(out).as_posix() != CHT_FILL_RECEIPT}
        if (actual != receipt.get("outputs")
                or any(sha256(park / "reports" / n) != d for n, d in reports.items())):
            return None
    except (OSError, ValueError, AttributeError):
        return None
    return receipt


def generate_cht_fill(ctx):
    """Build an owned translation overlay from a fill-free temporary profile view."""
    import copy
    import tempfile
    import modops_translate as tr
    import modops_conflicts as conflicts
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT

    name = tr.FILL_MOD
    output = ctx.mo2 / "mods" / name
    receipt_name = CHT_FILL_RECEIPT
    schema = "modops.cht-fill-receipt.v1"
    reports_dir = ctx.profile_dir / "modops-translate"
    report_names = CHT_FILL_REPORTS
    if reports_dir.is_symlink() or getattr(reports_dir, "is_junction", lambda: False)():
        raise ModopsError("CHT report directory must not be a link")
    if reports_dir.exists() and not reports_dir.is_dir():
        raise ModopsError("CHT report path is not a directory")
    for report in report_names:
        path = reports_dir / report
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ModopsError(f"unsafe CHT report path: {path}")
    receipt = {}
    if output.exists() or output.is_symlink() or getattr(output, "is_junction", lambda: False)():
        if output.is_symlink() or getattr(output, "is_junction", lambda: False)() or not output.is_dir():
            raise ModopsError(f"{name}: output is not an owned directory")
        try:
            receipt = load_json(output / receipt_name)
        except (OSError, ValueError):
            raise ModopsError(f"{name}: refusing to overwrite a non-owned folder")
        if receipt.get("schema") != schema or receipt.get("mod") != name:
            raise ModopsError(f"{name}: refusing to overwrite a non-owned folder")

    profile_files = ("modlist.txt", "plugins.txt", "loadorder.txt")
    originals = {n: (ctx.profile_dir / n).read_bytes() if (ctx.profile_dir / n).is_file() else None
                 for n in profile_files}
    old_names = {p.name.casefold() for p in output.iterdir()
                 if p.is_file() and p.suffix.casefold() in (".esp", ".esm", ".esl")} if output.is_dir() else set()
    old_names.update(str(p).casefold() for p in receipt.get("plugins", []) if isinstance(p, str))

    def lines(n):
        data = originals[n]
        return data.decode("utf-8-sig").splitlines() if data is not None else []

    def without_fill(rows, modlist=False):
        result = []
        for line in rows:
            item = line.strip()
            if modlist:
                remove = item[:1] in "+-" and item[1:].strip().casefold() == name.casefold()
            else:
                remove = bool(item and not item.startswith("#") and item.lstrip("*").strip().casefold() in old_names)
            if not remove:
                result.append(line)
        return result

    mod_lines = without_fill(lines("modlist.txt"), True)
    plugin_lines = without_fill(lines("plugins.txt"))
    load_lines = without_fill(lines("loadorder.txt"))
    with inherited_temp_dir(ctx.mo2, ".modops-cht-") as temp:
        temp = Path(temp)
        view = copy.copy(ctx)
        view.profile_dir = temp / "profile"
        view.profile_dir.mkdir()
        # Synthesis consumes this fill, so its previous output must not become a
        # fill input or master. Keep the real profile rows for publication.
        retained = _retained_synthesis(ctx)
        catalogue = getattr(ctx, "catalogue", None)
        synthesis = load_json(catalogue).get("synthesis", {}) if catalogue and catalogue.is_file() else {}
        configured = _synthesis_configured(synthesis)
        synth_name = (_configured_synthesis_output(ctx) if configured
                      else retained["name"] if retained else None)
        synth_plugins = list(retained["plugins"]) if retained else []
        if configured:
            outputs = synthesis.get("outputs", [])
            if not isinstance(outputs, list) or any(
                    not isinstance(p, str) or simple_name(p) != p
                    or Path(p).suffix.casefold() not in (".esp", ".esm", ".esl") for p in outputs):
                raise ModopsError("invalid configured Synthesis outputs")
            synth_plugins.extend(outputs)
            if not synth_plugins:
                raise ModopsError("configured Synthesis requires explicit output plugins")
        # Face Forward (T4) also consumes this fill (it masters a fill plugin), so its owned mod and
        # plugin rows are dropped from the fill-free view exactly like Synthesis.
        import modops_faceforward as _ff
        view_drop = [synth_name] if synth_name else []
        view_drop_plugins = list(synth_plugins) if synth_name else []
        if _ff.owned(ctx.mo2 / "mods" / _ff.MOD):
            view_drop.append(_ff.MOD)
            try:
                view_drop_plugins.extend(
                    str(p) for p in load_json(ctx.mo2 / "mods" / _ff.MOD / _ff.RECEIPT).get("plugins", []))
            except (OSError, ValueError):
                view_drop_plugins.append(_ff.PLUGIN)
        view_mods = mod_lines
        if view_drop:
            drop_keys = {name.casefold() for name in view_drop}
            view_mods = [line for line in mod_lines
                         if not (line.strip()[:1] in "+-" and
                                 line.strip()[1:].strip().casefold() in drop_keys)]
        write_text(view.profile_dir / "modlist.txt", "\n".join(view_mods) + "\n")
        synth_only = set()
        if view_drop:
            remaining = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(view.profile_dir))
            synth_only = {p.casefold() for p in view_drop_plugins} - set(remaining)
        def view_rows(rows):
            return [line for line in rows if not (
                line.strip() and not line.lstrip().startswith("#")
                and line.strip().lstrip("*").casefold() in synth_only)]
        view_plugins, view_load = view_rows(plugin_lines), view_rows(load_lines)
        for filename, rows in (("plugins.txt", view_plugins), ("loadorder.txt", view_load)):
            write_text(view.profile_dir / filename, "\n".join(rows) + "\n")
        # The disposable view must retain the runtime configuration used by the scanner.
        for filename in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini", tr.STALE_RECEIPT):
            source = ctx.profile_dir / filename
            if source.is_file():
                shutil.copy2(source, view.profile_dir / filename)


        enabled = conflicts.ordered_mods(view.profile_dir)
        active = tr.active_plugins(view.profile_dir)
        visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
        official = implicit_game_plugins(ctx)
        listed = {line.strip().lstrip("*").strip().casefold() for line in view_plugins
                  if line.strip() and not line.lstrip().startswith("#")}
        implicit = {p.casefold() for p in official if p.casefold() not in listed and p.casefold() in visible}
        # The scanner already prepends the five base masters, but not Skyrim.ccc.
        # Expose omitted creations only in the disposable profile view.
        extras = [p for p in official if p.casefold() in implicit
                  and p.casefold() not in {m.casefold() for m in BASE_MASTERS}]
        if extras:
            write_text(view.profile_dir / "plugins.txt",
                       "\n".join([*("*" + p for p in extras), *view_plugins]) + "\n")
        paths = {}

        def add(label, path):
            paths[label] = sha256(path) if path.is_file() else None

        # The scanner reads all copies, not just winners, for fit and harvesting.
        folders = [("Data", ctx.game / "Data")] if ctx.game else []
        folders.extend(("mods/" + mod, ctx.mo2 / "mods" / mod) for mod in enabled)
        for label, folder in folders:
            if folder.is_dir():
                for path in sorted(folder.iterdir()):
                    if path.is_file() and path.suffix.casefold() in (".esp", ".esm", ".esl"):
                        add(label + "/" + path.name, path)
        for chain in tr.resource_providers(ctx.mo2, enabled).values():
            for mod, path in chain:
                add("mods/" + mod + "/" + path.relative_to(ctx.mo2 / "mods" / mod).as_posix(), path)
        # Generate a profile-local, evidence-checked model dictionary
        # before computing the fill fingerprint. The model is optional:
        # a missing/unsafe/over-quota backend leaves the existing fill intact.
        import modops_model_translate as model_translate
        # Explicitly authorized by a validated, non-dry-run go only. Direct
        # fill previews and offline smoke fixtures never invoke a cloud model.
        if getattr(ctx, "_model_translation_authorized", False):
            model_translate.go_model_translation(view, state_dir=ctx.profile_dir)
        else:
            # Offline and model-free: hand-dictionary additions (for example the skill names an
            # overhaul stores as inline English) must reach the profile dictionary even when
            # translation itself is deferred. A failure leaves the existing dictionary in use.
            try:
                model_translate.sync_hand_dictionary(
                    ctx, ctx.profile_dir, ROOT / "config" / "cht-dictionary.json")
            except Exception as exc:
                print("[cht] hand dictionary sync skipped: " + type(exc).__name__)
        learned = ctx.profile_dir / model_translate.LEARNED_FILE
        dictionary = (learned if learned.is_file() else
                      ROOT / "config" / "cht-dictionary.json")
        add("dictionary", dictionary)
        # The disposable view profile holds no official-name cache: hand the real one to the
        # validator that vets reused text (`tr._t6a_problem` reads `ctx.official_cache`).
        view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE
        if ctx.game:
            add("game/Skyrim.ccc", ctx.game / "Skyrim.ccc")
        import modops_closure
        import modops_owner_terms
        for module in (tr, conflicts, model_translate, modops_closure, modops_owner_terms,
                       sys.modules[__name__]):
            add("implementation/" + Path(module.__file__).name, Path(module.__file__))
        add("config/cht-japanese-source.json", tr.JAPANESE_SOURCE_PATH)
        # The validator that vets reused text reads the profile's official-name cache.
        add("profile/" + model_translate.OFFICIAL_FILE, ctx.profile_dir / model_translate.OFFICIAL_FILE)
        pipeline_inputs = tr.cht_pipeline_inputs(view, dictionary_path=dictionary)
        ini_inputs = pipeline_inputs["runtime"]["ini_inputs"]
        for filename in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini"):
            temporary = str(view.profile_dir / filename)
            if temporary in ini_inputs:
                ini_inputs[str(ctx.profile_dir / filename)] = ini_inputs.pop(temporary)
        inputs = {"profile": ctx.profile, "output_path": str(output.resolve()),
                  "enabled_low_first": enabled, "active_plugins": active,
                  "implicit_game_plugins": [p for p in official if p.casefold() in implicit],
                  "files": paths, "pipeline": pipeline_inputs,
                  "conflict_patch": tr.conflict_patch_inputs(visible, active)}
        fingerprint = hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

        def intact():
            expected = receipt.get("outputs")
            reports_expected = receipt.get("report_outputs")
            if (not isinstance(expected, dict) or not isinstance(receipt.get("plugins"), list)
                    or not isinstance(reports_expected, dict) or set(reports_expected) != set(report_names)):
                return False
            entries = list(output.rglob("*"))
            if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in entries):
                return False
            actual = {p.relative_to(output).as_posix(): sha256(p) for p in entries
                      if p.is_file() and p.relative_to(output).as_posix() != receipt_name}
            return (actual == expected and all(p in actual for p in receipt["plugins"])
                    and all((reports_dir / p).is_file() and sha256(reports_dir / p) == digest
                            for p, digest in reports_expected.items()))

        cached = receipt.get("fingerprint") == fingerprint and intact()
        record_tool(ctx, "CHT fill", "CURRENT" if cached else "RAN", "inputs and output files unchanged" if cached
                    else "no receipt" if not receipt.get("fingerprint") else "input fingerprint changed"
                    if receipt.get("fingerprint") != fingerprint else "output missing or changed")
        parked = None if cached else _parked_cht_fill(ctx, name, schema, fingerprint)
        package = temp / "package"
        if cached:
            plugins = receipt["plugins"]
            candidate = output
        elif parked is not None:
            # A failed go rebuilt this fill from these same inputs, then restored the old one.
            park = _cht_fill_park(ctx)
            shutil.copytree(park / "output", package,
                            ignore=lambda folder, names: [receipt_name]
                            if Path(folder) == park / "output" else [])
            reports = temp / "reports"
            shutil.copytree(park / "reports", reports)
            plugins = list(parked["plugins"])
            candidate = package
        else:
            work = temp / "pipeline"
            result = tr.cht_pipeline(view, out_dir=work, dictionary_path=dictionary)
            package.mkdir()
            plugins, destinations = [], set()
            fill_root = work / "fill"

            def copy_fill(source_path, relative):
                # Paths are portable MO2 paths: reject traversal, Windows alternate streams,
                # case-insensitive duplicates and links in every source component.
                if (not isinstance(relative, str) or not relative or "\\" in relative
                        or any(not part or part in (".", "..") or part[-1] in " ."
                               or any(c in '<>:"|?*' or ord(c) < 32 for c in part)
                               for part in relative.split("/"))):
                    raise ModopsError("CHT pipeline returned an unsafe fill path")
                parts = relative.split("/")
                key = relative.casefold()
                if (key == receipt_name.casefold() or key.startswith(receipt_name.casefold() + "/")
                        or any(key == other or key.startswith(other + "/") or other.startswith(key + "/")
                               for other in destinations)):
                    raise ModopsError("CHT pipeline returned duplicate fill paths")
                source = fill_root.joinpath(*parts)
                if Path(source_path) != source:
                    raise ModopsError("CHT pipeline returned an unsafe fill path")
                if work.is_symlink() or getattr(work, "is_junction", lambda: False)():
                    raise ModopsError("CHT pipeline returned a linked fill path")
                current = fill_root
                for part in ("", *parts):
                    if part:
                        current = current / part
                    if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
                        raise ModopsError("CHT pipeline returned a linked fill path")
                if not source.is_file():
                    raise ModopsError("CHT pipeline returned a missing fill file")
                target = package.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                destinations.add(key)
                return target

            for row in result["fill"]["files"]:
                source = Path(row["path"])
                if source.parent != fill_root or source.suffix.casefold() != ".esp":
                    raise ModopsError("CHT pipeline returned an unsafe fill path")
                copy_fill(row["path"], source.name)
                plugins.append(source.name)
            for row in result["fill"]["resource_files"]:
                copied = copy_fill(row["path"], row["relative"])
                if sha256(copied) != row["sha256"]:
                    raise ModopsError("CHT pipeline returned a damaged resource")
            if (fill_root / tr.SOURCE_RECEIPT_NAME).is_file():
                copy_fill(fill_root / tr.SOURCE_RECEIPT_NAME, tr.SOURCE_RECEIPT_NAME)
            reports = temp / "reports"
            reports.mkdir()
            for report in report_names:
                shutil.copy2(work / report, reports / report)
            summary_path = reports / "cht-fill-summary.json"
            summary = load_json(summary_path)
            for kind in ("files", "resource_files"):
                rows = summary["fill"][kind]
                expected_rows = result["fill"][kind]
                if len(rows) != len(expected_rows):
                    raise ModopsError("CHT pipeline report does not match its output")
                for row, expected in zip(rows, expected_rows):
                    if row["path"] != expected["path"] or (kind == "resource_files"
                            and row["relative"] != expected["relative"]):
                        raise ModopsError("CHT pipeline report does not match its output")
                    relative = Path(row["path"]).name if kind == "files" else row["relative"]
                    row["path"] = str(output / relative)
            write_json(summary_path, summary)
            candidate = package

        # Reject missing/invalid active headers, broken master order, collisions, and
        # capacity uncertainty instead of modifying or disabling somebody else's plugin.
        positions = {line.strip().lstrip("*").casefold(): i for i, line in enumerate(load_lines)
                     if line.strip() and not line.lstrip().startswith("#")}
        active_keys = [p.casefold() for p in active]
        if (len(set(active_keys)) != len(active_keys)
                or any(key not in positions for key in active_keys)
                or [positions[key] for key in active_keys] != sorted(positions[key] for key in active_keys)):
            raise ModopsError("active plugins and loadorder disagree")
        seen, full, light = set(), 0, 0
        base_keys = {p.casefold() for p in official}
        base = [p for p in official if p.casefold() in implicit or p.casefold() in active_keys]
        active_positions = {p: i for i, p in enumerate(active_keys)}
        for plugin in [*base, *(p for p in active if p.casefold() not in base_keys)]:
            key = plugin.casefold()
            item = visible.get(key)
            if item is None:
                raise ModopsError(f"active plugin not found: {plugin}")
            header = tr.plugin_header(item["path"])
            if any(master.casefold() not in seen or
                   (key in active_positions and master.casefold() in active_positions and
                    active_positions[master.casefold()] >= active_positions[key])
                   for master in header["masters"]):
                raise ModopsError(f"active master order invalid: {plugin}")
            seen.add(key)
            if item["path"].suffix.casefold() == ".esl" or header["esl"]:
                light += 1
            else:
                full += 1
        for plugin in plugins:
            if Path(plugin).name != plugin or plugin.casefold() in visible:
                raise ModopsError(f"fill plugin collides with an existing plugin: {plugin}")
            header = tr.plugin_header(candidate / plugin)
            if not header["esl"] or any(master.casefold() not in seen for master in header["masters"]):
                raise ModopsError(f"fill plugin has invalid flags or inactive masters: {plugin}")
            seen.add(plugin.casefold())
            light += 1
        if full > FULL_LIMIT or light > LIGHT_LIMIT:
            raise ModopsError(f"CHT fill exceeds plugin capacity: full={full}, light={light}")

        if not cached:
            outputs = {p.relative_to(package).as_posix(): sha256(p) for p in package.rglob("*") if p.is_file()}
            report_outputs = {p: sha256(reports / p) for p in report_names}
            write_json(package / receipt_name, {"schema": schema, "mod": name, "fingerprint": fingerprint,
                                               "inputs": inputs, "plugins": plugins, "outputs": outputs,
                                               "report_outputs": report_outputs})
        # A separator follows its run. Only join an existing Generated run if it
        # is already the highest run; otherwise add a separate highest run.
        first_separator = next((line.strip()[1:] for line in mod_lines
                                if line.strip()[:1] in "+-"
                                and line.strip()[1:].strip().casefold().endswith("_separator")), None)
        join_first = (first_separator is not None
                      and re.fullmatch(r"ModOps Generated \d+_separator", first_separator, re.I)
                      and _separator_managed(ctx.mo2 / "mods" / first_separator))
        new_separator = None
        updated_mods = list(mod_lines)
        if join_first:
            updated_mods.insert(0, "+" + name)
        else:
            mods_dir = ctx.mo2 / "mods"
            existing = {p.name.casefold() for p in mods_dir.iterdir()}
            existing.update(line.strip()[1:].strip().casefold() for line in mod_lines
                            if line.strip()[:1] in "+-")
            number = 1
            while _separator_name("Generated", number).casefold() in existing:
                number += 1
            new_separator = mods_dir / _separator_name("Generated", number)
            updated_mods[0:0] = ["+" + name, "-" + new_separator.name]
        profile_updates = {
            "modlist.txt": "\n".join(updated_mods) + "\n",
            "plugins.txt": "\n".join([*plugin_lines, *("*" + p for p in plugins)]) + "\n",
            "loadorder.txt": "\n".join([*load_lines, *plugins]) + "\n",
        }
        report_originals = {p: (reports_dir / p).read_bytes() if (reports_dir / p).is_file() else None
                            for p in report_names} if not cached else {}
        reports_existed = reports_dir.is_dir()
        previous = temp / "previous"
        moved = published = separator_created = False
        swap_mode = None
        try:
            if new_separator is not None:
                new_separator.mkdir()
                separator_created = True
                write_text(new_separator / ".modops-separator", "Skyrim-ModOps separator\n")
                write_text(new_separator / "meta.ini", "[General]\ncategory=0\n")
            if not cached:
                if output.exists():
                    swap_mode = _swap_fill_dir(output, package, previous)
                    moved = swap_mode == "swap"
                else:
                    swap_mode = "swap"
                if swap_mode == "swap":
                    package.rename(output)
                published = True
                reports_dir.mkdir(parents=True, exist_ok=True)
                for report in report_names:
                    write_text(reports_dir / report, (reports / report).read_text(encoding="utf-8"))
                check_cht_fill_receipt(output, "after-update")
            for filename, text in profile_updates.items():
                write_text(ctx.profile_dir / filename, text)
            if separator_created:
                created = getattr(ctx, "_modops_created_separators", None)
                if created is not None:
                    created.add(new_separator)
        except BaseException:
            if separator_created:
                _rmtree(new_separator)
            for report, data in report_originals.items():
                path = reports_dir / report
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            if not reports_existed and reports_dir.is_dir() and not any(reports_dir.iterdir()):
                reports_dir.rmdir()
            if published and swap_mode == "inplace":
                _sync_fill_dir(previous, output)
            elif published:
                _rmtree(output)
            if moved:
                previous.rename(output)
            for filename, data in originals.items():
                path = ctx.profile_dir / filename
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(data)
            raise
        park = _cht_fill_park(ctx)
        if park is not None and park.exists():
            _rmtree(park)  # republished, or made stale by the fill now in place
        print("[cht] " + ("current" if cached else "reused parked" if parked is not None
                          else "generated") + f": {len(plugins)} fill plugin(s)")
        return {"cached": cached, "plugins": plugins}


_WINDOWS_DEVICE_NAMES = frozenset(["con", "prn", "aux", "nul", "conin$", "conout$"]
                                  + [f"com{n}" for n in range(1, 10)] + [f"lpt{n}" for n in range(1, 10)])


def _is_windows_device_segment(part):
    stem = part.split(".", 1)[0].rstrip(" .").casefold()
    return stem in _WINDOWS_DEVICE_NAMES


def _fill_output_unsafe(output, rel):
    """Reason string when the output path is a link, escapes the fill root or is not a regular file."""
    current = output
    for part in rel.split("/"):
        current = current / part
        try:
            info = os.lstat(current)
        except OSError:
            return None  # absent: reported as MISSING by the hash pass
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return "link or reparse point in path"
    if not stat.S_ISREG(info.st_mode):
        return "not a regular file"
    try:
        Path(os.path.realpath(current)).relative_to(os.path.realpath(output))
    except ValueError:
        return "resolves outside the fill folder"
    return None


def cht_fill_receipt_mismatches(output, outputs=None, phase=None):
    """Receipt-listed output files whose bytes on disk differ from the receipt hash.

    Returns [] when the fill folder or its receipt is absent (nothing owned to check).
    A caller that already validated the receipt passes its outputs so the file is read once.
    """
    output = Path(output)
    if outputs is None:
        try:
            receipt = load_json(output / ".modops-cht-fill.json")
        except (OSError, ValueError):
            return []
        outputs = receipt.get("outputs") if isinstance(receipt, dict) else None
        if not isinstance(outputs, dict):
            return []
    bad = []
    for rel, expected in sorted(outputs.items()):
        path = output / rel
        if phase is not None:
            try:
                reason = _fill_output_unsafe(output, rel)
            except (OSError, ValueError) as exc:
                reason = f"path check failed ({type(exc).__name__})"
            if reason:
                raise ModopsError(f"CHT_FILL_RECEIPT_INVALID[{phase}]: {rel}: {reason}")
        try:
            actual = sha256(path)
            info = path.stat()
            detail = f"size={info.st_size} mtime={dt.datetime.fromtimestamp(info.st_mtime).isoformat(timespec='seconds')} nlink={info.st_nlink}"
        except OSError as exc:
            actual, detail = "MISSING", type(exc).__name__
        if actual != expected:
            bad.append({"path": rel, "expected": expected, "actual": actual, "detail": detail})
    return bad


def cht_fill_enabled(profile_dir):
    """True when the profile modlist enables the CHT fill mod."""
    try:
        rows = (Path(profile_dir) / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as exc:
        raise ModopsError(f"CHT_FILL_RECEIPT_INVALID: modlist.txt unreadable, fill enabled state unknown ({type(exc).__name__})")
    return any(row.strip()[:1] == "+" and row.strip()[1:].strip().casefold() == "modops - cht fill"
               for row in rows)


def check_cht_fill_receipt(output, phase, enabled=False):
    """Fail closed when disk and receipt disagree.

    A fill folder that exists, or a fill enabled in the profile, must carry a valid owned
    receipt with a non-empty output list (CHT_FILL_RECEIPT_INVALID). Otherwise nothing is checked.
    """
    output = Path(output)
    outputs = None
    if enabled or output.exists():
        try:
            receipt = load_json(output / ".modops-cht-fill.json")
        except (OSError, ValueError) as exc:
            raise ModopsError(f"CHT_FILL_RECEIPT_INVALID[{phase}]: receipt missing or unreadable ({type(exc).__name__})")
        outputs = receipt.get("outputs") if isinstance(receipt, dict) else None
        if (not isinstance(receipt, dict) or receipt.get("schema") != "modops.cht-fill-receipt.v1"
                or receipt.get("mod") != "ModOps - CHT Fill" or not isinstance(outputs, dict) or not outputs):
            raise ModopsError(f"CHT_FILL_RECEIPT_INVALID[{phase}]: receipt is malformed, not owned or lists no files")
        for rel, digest in outputs.items():
            parts = rel.replace("\\", "/").split("/") if isinstance(rel, str) else []
            if (not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel
                    or any(ord(ch) < 32 for ch in rel) or rel.startswith("/")
                    or any(part in ("", ".", "..") or _is_windows_device_segment(part) for part in parts)
                    or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ModopsError(f"CHT_FILL_RECEIPT_INVALID[{phase}]: unsafe or malformed receipt entry")
    bad = cht_fill_receipt_mismatches(output, outputs, phase if outputs is not None else None)
    if bad:
        shown = "; ".join(f"{row['path']} expected={row['expected'][:12]} actual={row['actual'][:12]} "
                          f"({row['detail']})" for row in bad[:5])
        raise ModopsError(f"CHT_FILL_RECEIPT_MISMATCH[{phase}]: {len(bad)} file(s) differ from the receipt: {shown}")


FILL_LOCK_RETRIES = 4
FILL_LOCK_DELAY = 0.5


class FillLockedError(ModopsError):
    """The enabled fill folder is locked and could not be updated in place."""


def _is_lock_error(exc):
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32)


def _find_lock_holders(folder):
    """Best-effort Restart Manager query; returns ["name pid=N", ...] or []."""
    if os.name != "nt":
        return []
    try:
        from ctypes import wintypes

        class UNIQUE(ctypes.Structure):
            _fields_ = [("pid", wintypes.DWORD), ("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

        class INFO(ctypes.Structure):
            _fields_ = [("proc", UNIQUE), ("app", wintypes.WCHAR * 256),
                        ("svc", wintypes.WCHAR * 64), ("kind", wintypes.DWORD),
                        ("status", wintypes.ULONG), ("session", wintypes.DWORD),
                        ("restartable", wintypes.BOOL)]

        rm = ctypes.WinDLL("rstrtmgr")
        handle = wintypes.DWORD()
        key = ctypes.create_unicode_buffer(33)
        if rm.RmStartSession(ctypes.byref(handle), 0, key):
            return []
        try:
            paths = [str(folder)] + [str(p) for p in sorted(p for p in Path(folder).rglob("*") if p.is_file())[:2000]]
            array = (wintypes.LPCWSTR * len(paths))(*paths)
            if rm.RmRegisterResources(handle, len(paths), array, 0, None, 0, None):
                return []
            needed, count, reasons = wintypes.UINT(), wintypes.UINT(8), wintypes.DWORD()
            infos = (INFO * 8)()
            status = rm.RmGetList(handle, ctypes.byref(needed), ctypes.byref(count), infos,
                                  ctypes.byref(reasons))
            if status not in (0, 234):
                return []
            return [f"{infos[i].app} pid={infos[i].proc.pid}"
                    for i in range(min(count.value, needed.value, 8)) if infos[i].proc.pid]
        finally:
            rm.RmEndSession(handle)
    except Exception:
        return []


def _retry_locked(action):
    """Run action(); retry a bounded number of times on a transient sharing lock."""
    for attempt in range(FILL_LOCK_RETRIES * 2):
        try:
            return action()
        except OSError as exc:
            if not _is_lock_error(exc) or attempt == FILL_LOCK_RETRIES * 2 - 1:
                raise
            time.sleep(FILL_LOCK_DELAY)


def _put_file(source, dest):
    temp = dest.with_name(dest.name + ".modops-new")
    try:
        shutil.copyfile(source, temp)
        try:
            _retry_locked(lambda: os.replace(temp, dest))
        except OSError as exc:
            if not _is_lock_error(exc):
                raise
            # Replace needs delete access; a holder that shares only read/write
            # still allows overwriting the bytes in place.
            _retry_locked(lambda: shutil.copyfile(source, dest))
    finally:
        with contextlib.suppress(OSError):
            temp.unlink()


def _sync_fill_dir(source, target):
    """Make target hold exactly source's files (hash-verified), in place."""
    wanted = {p.relative_to(source).as_posix(): p for p in Path(source).rglob("*") if p.is_file()}
    target = Path(target)
    for rel, path in wanted.items():
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        _put_file(path, dest)
    for path in sorted((p for p in target.rglob("*") if p.is_file()), reverse=True):
        if path.relative_to(target).as_posix() not in wanted:
            _retry_locked(path.unlink)
    for path in sorted((p for p in target.rglob("*") if p.is_dir()), reverse=True):
        if not any(path.iterdir()):
            with contextlib.suppress(OSError):
                path.rmdir()
    found = {p.relative_to(target).as_posix(): p for p in target.rglob("*") if p.is_file()}
    if set(found) != set(wanted) or any(sha256(found[k]) != sha256(wanted[k]) for k in wanted):
        raise ModopsError("in-place fill update failed hash verification")


def _swap_fill_dir(output, package, previous):
    """Replace the fill folder; survive a locked folder. Returns "swap" or "inplace"."""
    last = None
    for attempt in range(FILL_LOCK_RETRIES):
        try:
            output.rename(previous)
            return "swap"
        except OSError as exc:
            if not _is_lock_error(exc):
                raise
            last = exc
            time.sleep(FILL_LOCK_DELAY)
    holders = _find_lock_holders(output)
    print("[cht] warning: fill folder locked (" + (", ".join(holders) or "holder unknown")
          + "); updating in place")
    try:
        shutil.copytree(output, previous)
        _sync_fill_dir(package, output)
    except Exception as exc:
        with contextlib.suppress(Exception):
            if previous.is_dir():
                _sync_fill_dir(previous, output)
        raise FillLockedError(
            "CHT_FILL_STALE_LOCKED: previous fill kept; lock holder "
            + (", ".join(holders) or "unknown") + f"; {last}; in-place: {exc}") from exc
    print("[cht] CHT_FILL_INPLACE_LOCKED: fill updated in place, holder "
          + (", ".join(holders) or "unknown"))
    return "inplace"


def deactivate_stale_cht_fill(ctx):
    """Disable only receipt-owned fill rows, without moving any profile entries."""
    import modops_translate as tr

    output = ctx.mo2 / "mods" / tr.FILL_MOD
    marker = output / ".modops-cht-fill.json"
    if (output.is_symlink() or getattr(output, "is_junction", lambda: False)()
            or not output.is_dir() or marker.is_symlink() or not marker.is_file()):
        return None
    try:
        receipt = load_json(marker)
    except (OSError, ValueError):
        return None
    if (not isinstance(receipt, dict) or receipt.get("schema") != "modops.cht-fill-receipt.v1"
            or receipt.get("mod") != tr.FILL_MOD or not isinstance(receipt.get("plugins"), list)):
        return None
    names = set()
    for name in receipt["plugins"]:
        if (not isinstance(name, str) or Path(name).name != name or "\\" in name
                or Path(name).suffix.casefold() not in (".esp", ".esm", ".esl")):
            return None
        names.add(name.casefold())

    # Inspect even disabled providers: deactivating their shared filename would
    # change an unrelated plugin's state now or on a later profile edit.
    other = set()
    folders = [p for p in (ctx.mo2 / "mods").iterdir()
               if p.is_dir() and p.name.casefold() != tr.FILL_MOD.casefold()]
    if ctx.game:
        folders.append(ctx.game / "Data")
    for folder in folders:
        if folder.is_dir():
            other.update(p.name.casefold() for p in folder.iterdir()
                         if p.is_file() and p.suffix.casefold() in (".esp", ".esm", ".esl"))
    exclusive = names - other
    originals, updates = {}, {}
    for filename in ("modlist.txt", "plugins.txt"):
        path = ctx.profile_dir / filename
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8")
        originals[filename] = text
        rows = text.splitlines(keepends=True)
        for i, line in enumerate(rows):
            prefix = "\ufeff" if line.startswith("\ufeff") else ""
            item = line[len(prefix):]
            if filename == "modlist.txt" and item.startswith("+") and item[1:].strip().casefold() == tr.FILL_MOD.casefold():
                rows[i] = prefix + "-" + item[1:]
            elif filename == "plugins.txt" and item.startswith("*") and item[1:].strip().casefold() in exclusive:
                rows[i] = prefix + item[1:]
        updates[filename] = "".join(rows)
    changed = [n for n in updates if updates[n] != originals[n]]
    applied = []
    try:
        for filename in changed:
            write_text(ctx.profile_dir / filename, updates[filename])
            applied.append(filename)
    except Exception as exc:
        failures = []
        for filename in reversed(applied):
            try:
                write_text(ctx.profile_dir / filename, originals[filename])
            except Exception as rollback_error:
                failures.append(f"{filename}: {rollback_error}")
        if failures:
            raise ModopsError(f"deactivation failed: {exc}; rollback failed: {'; '.join(failures)}") from exc
        raise ModopsError(f"deactivation failed; profile restored: {exc}") from exc
    return {"changed": changed, "collisions": sorted(names & other)}


def _cht_acl_is_protected(folder):
    """Query SE_DACL_PROTECTED rather than infer inheritance from ACL text."""
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    security = ctypes.c_void_p()
    get_info = advapi.GetNamedSecurityInfoW
    get_info.argtypes = (wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    get_info.restype = wintypes.DWORD
    status = get_info(str(folder), 1, 4, None, None, None, None,
                      ctypes.byref(security))
    if status:
        raise OSError(status, "GetNamedSecurityInfoW failed")
    try:
        control = wintypes.WORD()
        revision = wintypes.DWORD()
        get_control = advapi.GetSecurityDescriptorControl
        get_control.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.WORD),
                                ctypes.POINTER(wintypes.DWORD))
        get_control.restype = wintypes.BOOL
        if not get_control(security, ctypes.byref(control), ctypes.byref(revision)):
            raise ctypes.WinError()
        return bool(control.value & 0x1000)
    finally:
        local_free = kernel.LocalFree
        local_free.argtypes = (ctypes.c_void_p,)
        local_free.restype = ctypes.c_void_p
        local_free(security)


def repair_cht_fill_private_acl(ctx, *, runner=None, detector=None,
                                windows=None, icacls=None):
    """One-time advisory repair of an old, privately staged CHT output tree."""
    folder = ctx.mo2 / "mods" / "ModOps - CHT Fill"
    if windows is None:
        windows = os.name == "nt"
    if not windows or not folder.is_dir():
        return False
    executable = Path(icacls) if icacls is not None else (
        Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "icacls.exe")
    if not executable.is_file():
        return False
    try:
        if not (detector or _cht_acl_is_protected)(folder):
            return False
        result = (runner or subprocess.run)(
            [str(executable), str(folder), "/reset", "/T", "/Q"],
            capture_output=True, text=True, timeout=60, check=False, creationflags=NO_WINDOW)
        if result.returncode:
            raise OSError(f"icacls exit {result.returncode}: {result.stderr[-300:]}")
    except Exception as exc:
        print(f"[cht] warning: private ACL reset failed: {type(exc).__name__}: {exc}")
        return False
    print("[cht] reset private ACL on ModOps - CHT Fill")
    return True


def localize_compare_equipment(ctx):
    """Translate the overwrite copy of Compare Equipment NG's text file (a fill mod cannot)."""
    import modops_translate as tr
    try:
        count = tr.localize_compare_equipment_ini(
            ctx.mo2, ctx.profile_dir / "modops-translate")
    except OSError as exc:
        print("[cht] warning: Compare Equipment text not localised: " + type(exc).__name__)
        return 0
    if count:
        print(f"[cht] Compare Equipment NG text localised: {count} value(s)")
    return count


def _lstring_overlay_owned(folder):
    """Receipt of the generated lstring repair overlay, or {} when the folder is not ours."""
    import modops_lstring as ls
    if (not folder.is_dir() or folder.is_symlink()
            or getattr(folder, "is_junction", lambda: False)()):
        return {}
    try:
        receipt = load_json(folder / ls.RECEIPT_NAME)
    except (OSError, ValueError):
        return {}
    ok = (isinstance(receipt, dict) and receipt.get("schema") == ls.SCHEMA
          and receipt.get("mod") == ls.OVERLAY_MOD and isinstance(receipt.get("outputs"), dict))
    return receipt if ok else {}


_LSTRING_SCAN = {}  # (path, size, mtime_ns) -> scan; one go runs the repair three times


def repair_lstring_defects(ctx):
    """Detect localized-flag plugins with inline lstrings in CHT mods and repair them in an overlay.

    The malformed winners (for example in the FastLean CHT overlay) are never edited. A repaired
    copy (flag cleared, or inline text moved into new STRINGS/DLSTRINGS/ILSTRINGS IDs) is written
    to the generated mod "ModOps - CHT Lstring Repair" at the top of the modlist, after a snapshot,
    with a receipt of every output hash. The repair is rebuilt from the sources on every run.
    """
    import modops_conflicts as conflicts
    import modops_lstring as ls
    name = ls.OVERLAY_MOD
    output = ctx.mo2 / "mods" / name
    if output.exists() and not _lstring_overlay_owned(output):
        raise ModopsError(f"{name}: refusing to overwrite a non-owned folder")
    old = _lstring_overlay_owned(output)
    enabled = conflicts.ordered_mods(ctx.profile_dir)
    defects = ls.find_defects(ctx.mo2, enabled, cache=_LSTRING_SCAN)
    report = {"schema": "modops.lstring-scan.v1", "defects": [], "repaired": [], "failed": []}
    files, repaired = {}, []
    for row in defects:
        item = {k: row[k] for k in ("plugin", "mod", "class", "inline", "ids", "bad_ids")}
        report["defects"].append(item)
        try:
            files.update(ls.repair_row(ctx.mo2, enabled, row))
            repaired.append(row["plugin"])
        except (ls.Unrepairable, OSError, ValueError, conflicts.PluginError) as exc:
            report["failed"].append({**item, "reason": str(exc)[:300]})
            print(f"[lstring] cannot repair {row['plugin']} ({row['mod']}): {exc}")
    report["repaired"] = repaired
    write_json(ctx.profile_dir / "modops-lstring.json", report)
    if defects:
        print(f"[lstring] {len(defects)} malformed plugin(s) detected, {len(repaired)} repairable")
    digests = {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}
    modlist = ctx.profile_dir / "modlist.txt"
    rows = modlist.read_text(encoding="utf-8-sig").splitlines() if modlist.is_file() else []
    listed = [i for i, line in enumerate(rows)
              if line[:1] in "+-" and line[1:].strip().casefold() == name.casefold()]
    if not files:
        if old:
            snapshot(ctx, mods=[name])
            _rmtree(output)
            if listed:
                write_text(modlist, "\n".join(r for i, r in enumerate(rows) if i not in listed) + "\n")
            print(f"[lstring] no defects remain; removed {name}")
            record_tool(ctx, "lstring", "RAN", "defects gone; overlay removed")
        else:
            record_tool(ctx, "lstring", "CURRENT", "no malformed CHT plugin")
        return report
    intact = (old.get("outputs") == digests and all(
        (output / rel).is_file() and sha256(output / rel) == digest for rel, digest in digests.items())
        and {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file()}
        == set(digests) | {ls.RECEIPT_NAME, "meta.ini"})
    record_tool(ctx, "lstring", "CURRENT" if intact else "RAN",
                "overlay output hashes unchanged" if intact else "overlay missing or its repaired plugins changed")
    if not intact:
        snapshot(ctx, mods=[name])
        if output.exists():
            _rmtree(output)
        output.mkdir(parents=True)
        for rel, data in files.items():
            target = output / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        write_json(output / ls.RECEIPT_NAME, {"schema": ls.SCHEMA, "mod": name, "plugins": repaired,
                                              "outputs": digests})
        write_text(output / "meta.ini", "[General]\ncategory=0\n")
        print(f"[lstring] wrote {name}: {', '.join(repaired)}")
    if not listed or listed[0] != 0 or rows[0][:1] != "+":
        kept = [r for i, r in enumerate(rows) if i not in listed]
        was_off = bool(listed) and rows[listed[0]][:1] == "-"
        write_text(modlist, "\n".join([("-" if was_off else "+") + name, *kept]) + "\n")
    return report


def go_lstring_repair(ctx):
    try:
        return repair_lstring_defects(ctx)
    except Exception as exc:
        print(f"[lstring] warning: repair failed: {type(exc).__name__}: {exc}")
        return None


def go_face_forward(ctx, entries):
    """Generate or refresh the Face Forward override after the CHT fill (scale.face_forward, default on).

    Detection, the facegen model and the plugin build live in modops_faceforward; this only gathers the
    load order, calls it and re-registers the profile when the mod appeared, changed or was removed.
    A failure is reported and never stops go: without the plugin the faces simply stay as they are.
    """
    import modops_faceforward as faceforward
    from modops_conflicts import ordered_mods, read_plugin_list
    try:
        scale = load_json(ctx.catalogue).get("scale", {}) if ctx.catalogue and ctx.catalogue.is_file() else {}
        enabled = bool(scale.get("face_forward", True)) if isinstance(scale, dict) else True
        game = getattr(ctx, "game", None)
        load_order = {"mods_dir": ctx.mo2 / "mods", "mods_lowest_first": ordered_mods(ctx.profile_dir),
                      "game_data": (Path(game) / "Data") if game else None,
                      "plugin_names": read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True) or None,
                      "implicit_plugins": implicit_game_plugins(ctx) if game else None}
        if getattr(ctx, "dry", False):
            print("[face-forward] dry run: not generated")
            return {"status": "DRY_RUN", "changed": False}
        result = faceforward.run(load_order, ctx.mo2, ctx.profile_dir / faceforward.STATE, enabled=enabled)
    except Exception as exc:
        print(f"[face-forward] warning: {type(exc).__name__}: {exc}")
        # A refreshed CHT fill can leave the old plugin ahead of its master; deactivate it so the
        # load order stays valid until the next go rebuilds it.
        plugins = ctx.profile_dir / "plugins.txt"
        try:
            lines = plugins.read_text(encoding="utf-8-sig").splitlines() if plugins.is_file() else []
            name = faceforward.PLUGIN.casefold()
            kept = [line.lstrip("*") if line.strip().lstrip("*").strip().casefold() == name else line
                    for line in lines]
            if kept != lines:
                write_text(plugins, "\n".join(kept) + "\n")
                print(f"[face-forward] deactivated {faceforward.PLUGIN} after the failure")
        except OSError as err:
            print(f"[face-forward] warning: could not deactivate the plugin: {err}")
        _report_face_forward_leftovers(ctx, None)
        return None
    print(f"[face-forward] {result['status']}: {len(result.get('npcs', []))} NPC(s)"
          + (f"; unfixed {len(result['unfixed'])}" if result.get("unfixed") else ""))
    if result.get("changed"):
        # Face Forward is generated after the final LOOT run and the CHT fill: a fresh
        # sort here would replace LOOT's order, change record winners and strand the fill.
        write_profile(ctx, entries, keep_plugin_order=True)
    _report_face_forward_leftovers(ctx, result)
    return result


def _report_face_forward_leftovers(ctx, result):
    """Report the NPCs the EasyNPC face gate left to Face Forward that this run did not repair.

    The gate (modops_easynpc_check.face_coverage `left_to_face_forward`) accepts a build whose new
    face mismatches Face Forward repairs; when Face Forward failed (`result` None), is disabled or
    leaves any of them unfixed, they are a face regression of this run, printed and recorded as
    `easynpc_face_regression` in the Face Forward state file. Returns the forms.
    """
    import modops_faceforward as faceforward
    try:
        state = json.loads((ctx.profile_dir / "modops-easynpc-auto.json").read_text(encoding="utf-8-sig"))
        cover = state["assessment"]["face_coverage"] if state.get("status") == "CURRENT" else {}
        left = [row["form"] for row in cover.get("left_to_face_forward") or ()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        left = []
    fixed = set((result or {}).get("npcs") or ())
    missing = [form for form in left if form not in fixed]
    state_path = ctx.profile_dir / faceforward.STATE
    try:
        ff_state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
    except (OSError, ValueError):
        ff_state = {}
    if not isinstance(ff_state, dict):
        ff_state = {}
    if missing or ff_state.get("easynpc_face_regression"):
        ff_state["easynpc_face_regression"] = missing
        try:
            write_text(state_path, json.dumps(ff_state, indent=1, sort_keys=True) + "\n")
        except OSError as err:
            print(f"[face-forward] warning: face regression not recorded: {err}")
    if missing:
        print(f"[face-forward] FACE_REGRESSION: {len(missing)} NPC(s) the EasyNPC gate left to Face Forward "
              "are not repaired: " + ", ".join(missing[:10]) + (", ..." if len(missing) > 10 else ""))
    return missing


def go_cht_fill(ctx):
    localize_compare_equipment(ctx)
    go_lstring_repair(ctx)
    try:
        return generate_cht_fill(ctx)
    except Exception as exc:
        print(f"[cht] warning: fill generation failed: {exc}")
        if isinstance(exc, FillLockedError) or _is_lock_error(exc):
            print("[cht] warning: CHT_FILL_STALE_LOCKED: previous fill kept enabled")
            return None
        try:
            disabled = deactivate_stale_cht_fill(ctx)
            if disabled is None:
                print("[cht] warning: no receipt-verified owned fill to deactivate")
            else:
                print("[cht] warning: owned fill deactivated" if disabled["changed"]
                      else "[cht] warning: owned fill already inactive")
                if disabled["collisions"]:
                    print("[cht] warning: shared plugin names left unchanged: " + ", ".join(disabled["collisions"]))
        except Exception as fallback_error:
            print(f"[cht] warning: {fallback_error}")
        return None


def run_xedit_checks(ctx):
    """Check generated winners; disable proven target-only invalid references."""
    from modops_xedit import check_generated_plugin, generated_targets

    report = {"schema": "modops.xedit-check.v1", "status": "INCOMPLETE",
              "targets": [], "disabled": [], "dependents_disabled": []}

    def publish():
        try:
            write_json(ctx.profile_dir / "modops-xedit-check.json", report)
        except (OSError, ValueError) as exc:
            print(f"[xedit] INCOMPLETE: cannot write check report: {exc}")
        return report

    try:
        config = load_json(ctx.catalogue).get("xedit", {})
        if not isinstance(config, dict):
            raise ModopsError("catalogue xedit must be an object")
        if not config.get("enabled", False):
            report["status"] = "NOT_CONFIGURED"
            return publish()
        targets = generated_targets(ctx)
    except Exception as exc:
        report["reason"] = f"{type(exc).__name__}: {exc}"
        print(f"[xedit] INCOMPLETE: {report['reason']}")
        return publish()
    if not targets:
        report["status"] = "NO_TARGETS"
        print("[xedit] NO_TARGETS: no visible generated plugins")
        return publish()

    print("[xedit] pinned generated-plugin checks through MO2; native runtime UNVERIFIED")
    invalid = []
    for target in targets:
        plugin = target["plugin"]
        try:
            result = check_generated_plugin(ctx, plugin)
            if not isinstance(result, dict) or result.get("status") not in ("PASS", "FAIL", "INCOMPLETE"):
                raise ModopsError("checker returned an invalid result")
            result = dict(result)
        except Exception as exc:
            result = {"status": "INCOMPLETE", "reason": f"{type(exc).__name__}: {exc}"}
        result.update(plugin=plugin, provider=target["provider"], kind=target["kind"])
        report["targets"].append(result)
        check = result.get("check")
        details = check.get("details", []) if isinstance(check, dict) else []
        # Native FormID errors, not unresolved localized lstring IDs (BSAs are not loaded).
        reference_error = re.compile(r"\[[0-9a-f]{8}\] <Error: Could not be resolved>", re.I)
        found = any(isinstance(detail, str) and " -> " in detail
                    and reference_error.fullmatch(detail.rpartition(" -> ")[2].strip())
                    for detail in details)
        if (result["status"] == "FAIL" and isinstance(check, dict)
                and check.get("status") == "FAIL" and check.get("marker_found") is True
                and check.get("scope") == "target"
                and isinstance(check.get("plugin"), str)
                and check["plugin"].casefold() == plugin.casefold()
                and type(check.get("errors")) is int and check["errors"] > 0 and found):
            invalid.append((target, result))
        elif result["status"] != "PASS":
            print(f"[xedit] {result['status']}: {plugin}; no proven target invalid reference")
        else:
            print(f"[xedit] PASS: {plugin} target-only check")

    if invalid:
        try:
            current = {row["plugin"].casefold(): row for row in generated_targets(ctx)}
        except Exception as exc:
            current = {}
            print(f"[xedit] INCOMPLETE: cannot recheck target ownership: {exc}")
        verified = []
        for target, result in invalid:
            winner = current.get(target["plugin"].casefold())
            try:
                unchanged = (winner is not None and winner["provider"] == target["provider"]
                             and winner["path"].resolve() == target["path"].resolve()
                             and result.get("input_sha256") == result.get("output_sha256")
                             and result.get("input_sha256") == sha256(target["path"]))
            except OSError:
                unchanged = False
            if unchanged:
                verified.append(target["plugin"])
            else:
                result["status"] = "INCOMPLETE"
                result["reason"] = "generated target changed or is no longer the winning provider"
                print(f"[xedit] INCOMPLETE: {target['plugin']} changed before deactivation")
        if verified:
            path = ctx.profile_dir / "plugins.txt"
            lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True) if path.is_file() else []
            keys = {name.casefold() for name in verified}
            for index, line in enumerate(lines):
                if line.startswith("*") and line[1:].strip().casefold() in keys:
                    name = line[1:].strip()
                    lines[index] = line[1:]
                    report["disabled"].append(name)
            if report["disabled"]:
                # Failure to deactivate proven-invalid output must abort, not silently launch.
                write_text(path, "".join(lines))
                report["dependents_disabled"] = repair_active_masters(ctx)
                for name in report["disabled"]:
                    print(f"[xedit] disabled generated plugin {name}: invalid reference")
            for name in verified:
                if name.casefold() not in {p.casefold() for p in report["disabled"]}:
                    print(f"[xedit] {name}: invalid reference; plugin already inactive")

    states = {row["status"] for row in report["targets"]}
    report["status"] = "FAIL" if "FAIL" in states else "INCOMPLETE" if "INCOMPLETE" in states else "PASS"
    return publish()


def safe_go_failure_notice(message):
    """A broken stdout must not prevent snapshot restore."""
    try:
        print(message, flush=True)
    except (OSError, ValueError):
        pass


def _receipt_ok(folder: Path):
    """The mod folder is a completed toolkit install: install_one writes the receipt into the
    staged tree and publishes it with one os.replace, so a valid receipt means a whole install."""
    if folder.is_symlink() or not folder.is_dir():
        return None
    try:
        meta = load_json(folder / ".modops-install.json")
    except (ValueError, OSError):
        return None
    if not isinstance(meta, dict) or not meta.get("name") or not meta.get("sha256"):
        return None
    return meta


def _generator_receipt_hashes(folder: Path):
    """(receipt name, {relative path casefolded: sha256}) of the generator receipt in folder.

    The autogen/generate receipts list their files under "files", the CHT fill receipt under
    "outputs". The first receipt present decides: (name, None) when it is unreadable or lists no
    hash map, (None, None) when the folder holds no such receipt."""
    import modops_conflicts
    for name, key in ([(n, "files") for n in modops_conflicts.GENERATOR_RECEIPTS]
                      + [(".modops-cht-fill.json", "outputs")]):
        receipt_path = folder / name
        if not receipt_path.is_file():
            continue
        try:
            files = json.loads(receipt_path.read_text(encoding="utf-8-sig")).get(key)
            return name, {str(k).casefold(): v for k, v in files.items()}
        except (OSError, ValueError, AttributeError):
            return name, None
    return None, None


def _generator_output_current(folder: Path):
    """True when folder holds exactly the files its generator receipt lists, byte for byte
    (MO2's meta.ini aside). A partial, mixed or edited output is never current."""
    if folder.is_symlink() or not folder.is_dir():
        return False
    name, hashes = _generator_receipt_hashes(folder)
    if not hashes:
        return False
    skip = {name.casefold(), "meta.ini"}
    try:
        on_disk = {p.relative_to(folder).as_posix().casefold(): p
                   for p in folder.rglob("*") if p.is_file()}
        on_disk = {k: p for k, p in on_disk.items() if k not in skip}
        wanted = {k: v for k, v in hashes.items() if k not in skip}
        return (set(on_disk) == set(wanted) and
                all(isinstance(v, str) and sha256(on_disk[k]).casefold() == v.casefold()
                    for k, v in wanted.items()))
    except OSError:
        return False


def go_failure_keep_predicate(snap: Path):
    """Keep predicate for restore(): completed installs (valid receipt) of folders that did not
    exist before the run, under the mods root, with their state files, and new generator output
    folders whose files match their receipt exactly. Neither is in the restored profile, so both
    stay off. A rebuilt output is restored: it was made against the inputs the restore takes back
    (park_rebuilt_cht_fill keeps a reusable copy of the CHT fill). Returns (predicate,
    kept_names, kept_outputs)."""
    manifest = load_json(Path(snap) / "manifest.json")
    kept = {}
    outputs = {}
    for i, rec in enumerate(manifest.get("records", [])):
        if rec.get("root") != "mods" or "/" in rec["rel"]:
            continue
        if rec["exists"]:
            continue  # replaced install or rebuilt output: the restored profile still enables it
        folder = Path(manifest["roots"]["mods"]) / rec["rel"]
        if _generator_output_current(folder):
            outputs[rec["rel"].casefold()] = rec["rel"]
        elif _receipt_ok(folder) is not None:
            kept[rec["rel"].casefold()] = rec["rel"]
    identities = {hashlib.sha256(k.encode("utf-8")).hexdigest()[:20] + ".json" for k in kept}

    def keep(rec, dest, payload):
        rel = rec["rel"]
        if rec["root"] == "states":
            return rel in identities
        if rec["root"] != "mods":
            return False
        top = rel.split("/", 1)[0].casefold()
        return top in kept or top in outputs
    return keep, sorted(kept.values()), sorted(outputs.values())


STALE_STAGING_SECONDS = 3600


def _owner_abandoned(marker: Path, fallback: Path):
    """The owner process recorded in marker is gone (or its pid names another process now).
    Without a readable record (older builds, a kill while writing it) the owner counts as gone
    once fallback has not changed for STALE_STAGING_SECONDS."""
    try:
        record = load_json(marker)
    except (OSError, ValueError):
        record = None
    if not isinstance(record, dict):
        try:
            return time.time() - fallback.stat().st_mtime > STALE_STAGING_SECONDS
        except OSError:
            return False
    return owner_gone(record)


def _staging_abandoned(folder: Path):
    """An install staging directory whose owner process is gone."""
    return _owner_abandoned(folder / OWNER_SUFFIX, folder)


def _return_parked_install(mods: Path, staging: Path):
    """install_one parks the old folder as <staging>/previous before it publishes the new one.
    A kill in between leaves the target missing: the old install goes back, so the profile
    keeps an intact mod until the next go reinstalls it."""
    meta = _receipt_ok(staging / "previous")
    if meta is None:
        return []
    try:
        name = simple_name(meta["name"])
    except ModopsError:
        return []
    target = mods / name
    if target.exists() or target.is_symlink():
        return []
    os.replace(staging / "previous", target)
    return [f"{name}: interrupted reinstall; previous install put back"]


def recover_interrupted_output(target: Path):
    """Make a generator output whole again after its replacement was killed.

    install_output copies the new output to <name>.modops-new and parks the previous one as
    <name>.modops-old; PGPatcher parks it as <name>.modops-prev and runs into <name>. Neither
    aside name is ever enabled. A target that carries its generator receipt was published; the
    parked copy is leftover. Otherwise the target is partial or missing: the parked previous
    output (with its own receipt) goes back, and the generator decides afresh whether to run."""
    import modops_conflicts
    marker = target.with_name(target.name + OWNER_SUFFIX)
    if marker.is_file():
        if not _owner_abandoned(marker, marker):
            return []  # its replacement is still running in another process
        marker.unlink(missing_ok=True)
    actions = []
    fresh = target.with_name(target.name + ".modops-new")
    if fresh.is_dir() and not fresh.is_symlink():
        _rmtree(fresh)
        actions.append(f"{target.name}: removed unpublished output copy")
    for suffix in (".modops-old", ".modops-prev"):
        aside = target.with_name(target.name + suffix)
        if not aside.is_dir() or aside.is_symlink():
            continue
        if target.is_dir() and any((target / name).is_file()
                                   for name in modops_conflicts.GENERATOR_RECEIPTS):
            _rmtree(aside)
            actions.append(f"{target.name}: removed leftover previous output")
            continue
        if target.is_symlink():
            continue  # never follow or delete through a link
        if target.exists():
            _rmtree(target)
        os.replace(aside, target)
        actions.append(f"{target.name}: interrupted output dropped; previous output restored")
    return actions


def recover_interrupted_go(ctx):
    """Start of go: undo what a killed go left half done, so only the interrupted stage reruns.

    Abandoned install staging (mods/.modops-stage-*) is removed; an interrupted install left its
    target either untouched or missing, so requires_install redoes that mod alone. Interrupted
    generator replacements are made whole by recover_interrupted_output, unless another live
    process still owns them."""
    mods = ctx.mo2 / "mods"
    if not mods.is_dir():
        return []
    actions, bases = [], set()
    for folder in sorted(mods.iterdir()):
        name = folder.name
        if folder.is_symlink():
            continue
        if folder.is_file() and name.endswith(OWNER_SUFFIX) and len(name) > len(OWNER_SUFFIX):
            bases.add(name[:-len(OWNER_SUFFIX)])  # a killed run's marker without asides
        if not folder.is_dir():
            continue
        if name.startswith(".modops-stage-"):
            if _staging_abandoned(folder):
                actions += _return_parked_install(mods, folder)
                _rmtree(folder)
                actions.append(f"removed abandoned install staging {name}")
            continue
        for suffix in (".modops-new", ".modops-old", ".modops-prev"):
            if name.endswith(suffix) and len(name) > len(suffix):
                bases.add(name[:-len(suffix)])
    for base in sorted(bases):
        actions += recover_interrupted_output(mods / base)
    for action in actions:
        print("[recover] " + action)
    return actions


def keep_generator_rewrites(rec, dest, payload):
    """Keep predicate for the go-failure restore of per-file snapshots (capacity, compaction).

    A generator output folder is replaced as a whole (its own snapshot is not rolled back on a go
    failure). A per-file snapshot taken before that rewrite would put back one stale file next to
    the new receipt, so the output would match neither build (run 2026-11-26: the older
    NPC Appearances Merged.esp next to the receipt of the new build). Such a file is kept when its
    current bytes match the generator receipt and the snapshot copy does not; any other file,
    including a foreign edit that differs from the receipt, is restored as usual.
    """
    parts = rec["rel"].split("/")
    if rec["root"] != "mods" or rec.get("directory") or len(parts) < 2:
        return False
    folder = dest.parents[len(parts) - 2]
    _, hashes = _generator_receipt_hashes(folder)
    if hashes is None:
        return False
    expected = hashes.get("/".join(parts[1:]).casefold())
    if not isinstance(expected, str) or expected.casefold() == str(rec.get("sha256")).casefold():
        return False
    try:
        return dest.is_file() and sha256(dest).casefold() == expected.casefold()
    except OSError:
        return False


def restore_go_failure(ctx, tuning, snap):
    safe_go_failure_notice("[go] failure; restoring tune and pre-install snapshots")
    try:
        for extra in reversed(getattr(ctx, "_extra_snapshots", ())):
            restore(Path(extra), keep=keep_generator_rewrites)
        if tuning and tuning.get("snapshot"):
            restore(Path(tuning["snapshot"]))
    finally:
        try:
            for folder in getattr(ctx, '_modops_created_separators', ()):
                if _separator_managed(folder):
                    _rmtree(folder)
        finally:
            try:
                try:
                    keep, kept_names, kept_outputs = go_failure_keep_predicate(snap)
                except Exception:
                    keep, kept_names, kept_outputs = None, [], []  # unreadable manifest: restore() reports it
                try:
                    if park_rebuilt_cht_fill(ctx, snap):
                        safe_go_failure_notice("[restore] parked the rebuilt CHT fill; the next go "
                                               "reuses it if its inputs are unchanged")
                except Exception as exc:
                    safe_go_failure_notice(f"[restore] CHT fill not parked: {type(exc).__name__}")
                restore(snap, keep=keep)
                if kept_names:
                    safe_go_failure_notice(f"[restore] kept {len(kept_names)} completed new mod installs "
                                           "(not enabled); next go continues from them")
                if kept_outputs:
                    safe_go_failure_notice(f"[restore] kept {len(kept_outputs)} generator outputs that "
                                           "match their receipts: " + ", ".join(kept_outputs))
            finally:
                # MCM adoption stores the former overwrite INI inside the
                # same go snapshot; restore it after ordinary mod rollback.
                from modops_mcm import restore_overwrite_adoptions
                restored = restore_overwrite_adoptions(snap, ctx.mo2)
                if restored:
                    print("[mcm] restored adopted overwrite: " +
                          ", ".join(restored))


def annotate_plugin_light_mismatches(ctx, report, entries=None):
    """Report cached capacity/header differences; never gate a successful install."""
    from modops_stability import load_plugin_light_table, plugin_light_mismatches
    try:
        if "budget_measurement_error" in report:
            error = str(report["budget_measurement_error"]).partition(":")[0]
            print("[capacity] plugin-light mismatch check skipped: " +
                  (error if error in ("OSError", "ValueError") else "ValueError"))
            return report
        if "budget_measurement" not in report:
            if not load_plugin_light_table():
                return report
            raise ValueError("plugin budget measurement unavailable")
        rows = plugin_light_mismatches(report["budget_measurement"])
        if rows:
            report["plugin_light_mismatches"] = rows
            for row in rows:
                print(f"[capacity] plugin-light mismatch: {row['plugin']} "
                      f"recorded {row['recorded']} measured {row['measured']}")
    except Exception as exc:
        print(f"[capacity] plugin-light mismatch check skipped: {type(exc).__name__}")
    return report


def post_cht_capacity_gate(ctx, capacity_fn, entries=None):
    """Read-only final capacity check after a translator can change winners."""
    result = capacity_fn(ctx, fix=False)
    annotate_plugin_light_mismatches(ctx, result, entries)
    write_json(ctx.profile_dir / "modops-capacity-post-cht.json", result)
    if result.get("over_capacity"):
        raise ModopsError("post-CHT plugin capacity exceeded; see modops-capacity-post-cht.json")
    return result


def run_texture_qa(ctx, entries, *, changed_mods=()):
    """Best-effort advisory: never let texture QA interrupt a go."""
    try:
        from modops_textures import (texture_qa, summary as textures_summary,
                                     purple_gate, gate_line)
        texture_report = texture_qa(
            ctx, entries, changed_mods=changed_mods,
            cache_path=None if getattr(ctx, "dry", False) else ctx.profile_dir / "modops-textures-cache.json")
        gate = purple_gate(texture_report)
        texture_report["purple_gate"] = gate["status"]
        texture_report["purple_outside_allowlist"] = gate["purple_outside_allowlist"]
        texture_report["purple_pgpatcher"] = gate["pgpatcher_purple"]
        write_json(ctx.profile_dir / "modops-textures.json", texture_report)
        print(textures_summary(texture_report))
        print(gate_line(gate))
        misses = texture_report.get("cache_misses")
        record_tool(ctx, "textures", "CURRENT" if misses == 0 else "RAN",
                    f"{misses} of {texture_report.get('scanned_meshes')} winning meshes re-read; "
                    "the purple gate covers every winner")
        return texture_report
    except Exception as exc:
        print(f"[textures] QA skipped: {type(exc).__name__}: {exc}")
        report = {"schema": "modops.textures.v2", "status": "ERROR",
                  "error_type": type(exc).__name__, "reason": str(exc),
                  "rows": [], "purple_count": 0, "purple_gate": "UNVERIFIED",
                  "purple_outside_allowlist": None,
                  "degraded_count": 0, "unreachable_count": 0}
        try:
            write_json(ctx.profile_dir / "modops-textures.json", report)
        except Exception:
            pass
        return report


def go_texture_refresh(ctx, entries):
    """F2: material QA again over the final generated outputs. The purple gate never reads the
    report taken before this go's PGPatcher run (or any later generator or LOD output)."""
    if ctx.dry:
        return None
    generated = [e["name"] for e in entries if isinstance(e, dict) and e.get("kind") == "generated"]
    generated += ["ModOps - Conflict Patch", "ModOps - CHT Fill"]
    print("[textures] material QA again over this go's generated outputs (purple gate)")
    return run_texture_qa(ctx, entries, changed_mods=generated)


def _go_lock_paths(ctx):
    """Stable OS-lock path, outside the profile snapshot/restore boundary."""
    stem = hashlib.sha256(ctx.profile.casefold().encode("utf-8")).hexdigest()[:20]
    folder = ctx.mo2 / "modops" / "locks"
    return folder / (stem + ".lock"), folder / (stem + ".json")


def _exclusive_go_profile(run):
    """OS-held one-byte profile lock; never unlink or PID-reclaim the lock."""
    from functools import wraps

    @wraps(run)
    def locked(args):
        context = Context(args)
        if context.dry:
            return run(args)  # dry-run is read-only
        lock, info = _go_lock_paths(context)
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock), os.O_RDWR | os.O_CREAT |
                     getattr(os, "O_BINARY", 0), 0o600)
        held = False
        try:
            # The OS kernel, not a JSON PID record, owns the critical section.
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except OSError as exc:
                try:
                    record = load_json(info)
                    pid = record.get("pid") if isinstance(record, dict) else None
                except (OSError, ValueError, TypeError):
                    pid = None
                label = str(pid) if type(pid) is int and pid > 0 else "unknown"
                message = ("[go] another go is running for profile " +
                           context.profile + " (pid " + label + ")")
                safe_go_failure_notice(message)
                raise ModopsError(message) from exc
            # Diagnostic record only; invalid, partial, stale, or inaccessible
            # .json is NEVER lock evidence and never prevents a future go.
            try:
                write_json(info, {
                    "pid": os.getpid(),
                    "process_start": process_start(os.getpid()),
                    "started_utc": now()})
            except (OSError, ValueError, TypeError):
                safe_go_failure_notice("[go] warning: optional lock metadata unavailable")
            return run(args)
        finally:
            try:
                if held:
                    os.lseek(fd, 0, os.SEEK_SET)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)  # process death also releases the byte lock

    return locked


def _go_verify_record(args):
    mode = "PLAY" if getattr(args, "play", False) else (
        "BOOT_ONLY" if getattr(args, "no_world_qa", False) else "VERIFY")
    return {"schema": "modops.verify.v1", "mode": mode,
            "launch_attempts": 0, "game_pids": [], "backup": None,
            "startup": {"status": "STARTUP_UNVERIFIED", "reason": "NOT_RUN"},
            "world_status": "NOT_RUN", "menu_only_soak": "NOT_RUN_SINGLE_LAUNCH",
            "plain_profile_boot": "NOT_RUN_IN_VERIFY" if mode == "VERIFY" else "NOT_RUN",
            "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED", "error": "NOT_RUN"},
            "advisor_enabled": False, "profile_restored": None,
            "game_closed": None, "crash": None, "extra_game_pids": [],
            "play_supervision": None, "result": "PRELAUNCH",
            "prune": {"ran": False, "reason": "NOT_VERIFY_PASS"}}


def _record_go_verification(run):
    """Persist the one-run receipt, including preflight refusals after ownership."""
    from functools import wraps

    @wraps(run)
    def tracked(args):
        args._go_receipt_context = None
        error = None
        try:
            return run(args)
        except BaseException as exc:
            error = exc
            ctx = getattr(args, "_go_receipt_context", None)
            if ctx is not None:
                report = ctx._go_report
                report["result"] = "FAILED"
                report["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            ctx = getattr(args, "_go_receipt_context", None)
            if ctx is not None and getattr(ctx, "_go_report_writable", False):
                try:
                    _persist_go_report(ctx, error)
                except (OSError, ValueError, TypeError) as write_error:
                    if error is None:
                        raise
                    safe_go_failure_notice("[verify] report write failed: " +
                                           type(write_error).__name__)
            if (ctx is not None and not getattr(ctx, "_done_written", False)
                    and getattr(ctx, "_go_report_writable", False)
                    and not getattr(ctx, "acquire_only", False)
                    and isinstance(getattr(ctx, "_go_report", None), dict)
                    and ctx._go_report.get("mode") == "VERIFY"):
                try:  # R2-2: a failed or early-return go never leaves an old DONE; never masks the error
                    go_done_report(ctx)
                except Exception as done_error:  # noqa: BLE001
                    safe_go_failure_notice("[done] failure-path report failed: " + type(done_error).__name__)
    return tracked


def _persist_go_report(ctx, error=None):
    """Write modops-verify.json with the launch budget and backup receipt."""
    report = ctx._go_report
    budget = ctx._go_launch_budget
    report.update(budget.record())
    if budget.backup is not None:
        manifest = Path(budget.backup) / "manifest.json"
        if manifest.is_file():
            receipt = load_json(manifest)
            report["backup"] = {"path": str(budget.backup),
                                "manifest": str(manifest),
                                "count": receipt.get("count")}
    if report["result"] == "PRELAUNCH":
        report["result"] = "FAILED" if error else "INCOMPLETE"
    write_json(ctx.profile_dir / "modops-verify.json", report)


def _announce_final_verify(ctx):
    """Print and persist go's final verify result before any post-verify LOD starts."""
    print("[go] final result: " + str(ctx._go_report.get("result")) + " (verify passed); "
          "post-verify LOD, if any, can still add the final verify or a failure")
    try:
        sys.stdout.flush()
    except (OSError, ValueError):
        pass
    if getattr(ctx, "_go_report_writable", False):
        try:
            _persist_go_report(ctx)
        except (OSError, ValueError, TypeError) as exc:
            print("[verify] early report write failed: " + type(exc).__name__)


def rollback_fresh_autogen(ctx, report, world):
    """A crash or failed save load right after generating an output blames that output first.

    The crash log names the victim (a HUD or framework DLL), not the generated plugin, so
    outputs generated in this go are disabled, quarantined and marked ROLLED_BACK; the next
    go keeps them off until their inputs change.
    """
    import modops_autogen
    fresh = list(getattr(ctx, "_autogen_fresh", None) or [])
    if not fresh:
        return []
    save = report.get("save_check") or {}
    reason = ("VERIFY_" + str(world.get("status")) + ":" + str(world.get("reason") or "")
              + ("; save-check " + str(save.get("reason")) if save.get("status") == "FAIL" else ""))
    rows = modops_autogen.rollback_fresh_outputs(ctx, reason)
    report["autogen_rollback"] = rows
    for row in rows:
        print(f"[autogen] rolled back {row['mod']} ({row['kind']}): {row['reason']}; "
              "quarantined until its inputs change")
    return rows


def run_one_game_stage(ctx, args, entries):
    """One mutually exclusive VERIFY, PLAY or BOOT_ONLY game session."""
    import modops_worldqa
    report = ctx._go_report
    budget = ctx._go_launch_budget
    if report["mode"] in ("PLAY", "BOOT_ONLY"):
        play = report["mode"] == "PLAY"
        print("[launch] single plain-profile " + ("PLAY" if play else "BOOT_ONLY"))
        success = launch(ctx, timeout=args.launch_timeout, keep_open=play,
                         play_session=play)
        info = getattr(ctx, "_last_game_launch", {})
        report["plain_profile_boot"] = "PASS" if info.get("booted") else "UNVERIFIED"
        report["startup"] = {"status": "PASS" if info.get("booted") else "STARTUP_UNVERIFIED",
                             "reason": "PLAIN_PROFILE_BOOT" if info.get("booted") else "BOOT_FAILED"}
        report["game_closed"] = info.get("game_closed")
        report["profile_restored"] = True  # no temporary QA-only overrides
        report["qa_safety"] = info.get("qa_safety")
        report["ime"] = info.get("ime") or report["ime"]
        report["focus_incidents"] = info.get("focus_incidents") or []
        if play:
            report["play_supervision"] = info.get("play_supervision")
            report["extra_game_pids"] = info.get("extra_game_pids", [])
            report["crash"] = info.get("crash")  # new crash log since this PLAY launch
            if info.get("crash"):
                import modops_autodebug
                mapped = modops_worldqa.crash_mod_report(ctx, info["crash"])
                # Preserve the raw crash receipt byte-for-byte in its JSON shape;
                # enrichment belongs in play_crash_repair, never mutate crash.
                try:
                    triage = modops_autodebug.collect(
                        ctx, info.get("launched_at") or time.time(), crash_mapping=mapped)
                except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
                    triage = {"probable_mod": "unknown", "error": f"{type(exc).__name__}: {exc}"}
                culprit = triage.get("probable_mod") or "unknown"
                report["play_crash_repair"] = modops_autodebug.play_crash_advice(
                    ctx, culprit, snapshot=getattr(ctx, "_go_rollback_snapshot", None),
                    triage=triage)
            if info.get("crash_check_error"):
                report["crash_check_error"] = info["crash_check_error"]
        if play and (report["play_supervision"] or {}).get("status") == "DETACHED_LEASE_LOST":
            report["result"] = "PLAY_UNVERIFIED"
            return 1
        if not (success and info.get("booted") and
                (play or info.get("game_closed")) and
                budget.launch_attempts == 1 and len(budget.game_pids) == 1 and
                not budget.wer_clones):
            report["result"] = "BOOT_UNVERIFIED"
            return 1
        report["result"] = "PLAY_COMPLETE" if play else "BOOT_ONLY_PASS"
        report["prune"]["reason"] = "PLAY_MODE" if play else "BOOT_ONLY_MODE"
        return 0

    review = modops_worldqa.advisor_wanted(ctx, args)
    report["advisor_enabled"] = review
    print(f"[verify] one game: kDataLoaded -> COC Riverwood -> walk {modops_worldqa.WALK_SECONDS} s -> stability {modops_worldqa.IDLE_SECONDS} s, full UI+camera QA, then Whiterun and dungeon visits")
    l3 = bool(getattr(args, "l3", False))   # L3 stability pass instead of the visual QA (needs the save-check)
    check_requested = bool(getattr(args, "save_check", False) or getattr(args, "_smoke", False) or l3)
    world = modops_worldqa.world_qa(ctx, review=review, save_check=check_requested, visual_checks=not l3, l3=l3)
    if l3:
        report["l3"] = world.get("l3") or {"status": "UNVERIFIED", "reason": "NO_L3_EVIDENCE"}
        print(f"[l3] {report['l3'].get('status')} ({report['l3'].get('reason')}): cells "
              f"{report['l3'].get('cell_asserts', 0)}/{len(modops_worldqa.modops_l3.CHAIN)}, grid changes "
              f"{report['l3'].get('grid_changes', 0)}, reloads {report['l3'].get('reloads', 0)}/{modops_worldqa.modops_l3.CYCLES}")
    if check_requested:
        save = world.get("save_check") or {
            "status": "UNVERIFIED", "reason": "NO_SAVE_CHECK_EVIDENCE"}
        report["save_check"] = save
        if save.get("status") == "PASS":
            print(f"[save-check] PASS (save {save.get('size', 0) / (1024 * 1024):.1f} MB, "
                  f"reload {save.get('timings', {}).get('reload_s', 0):g} s)")
        else:
            print(f"[save-check] {save.get('status', 'UNVERIFIED')} "
                  f"({save.get('reason', 'NO_SAVE_CHECK_EVIDENCE')})")
    report["startup"] = world.get("startup") or report["startup"]
    report["world_status"] = world.get("status", "UNVERIFIED")
    report["focus_incidents"] = (world.get("evidence") or {}).get("focus_incidents") or []
    report["ime"] = world.get("ime") or report["ime"]
    ime = report["ime"]
    print(f"[ime] {ime.get('status', 'IME_UNVERIFIED')} "
          f"(method={ime.get('method') or 'none'}, "
          f"attempts={ime.get('attempt_count', len(ime.get('attempts') or []))}, "
          f"readback={ime.get('after')}, error={ime.get('error') or 'none'})")
    # IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto:
    # Win32/TSF may refuse cross-process IMM32 even with no visible indicator.
    report["profile_restored"] = world.get("profile_restored") is True
    report["game_closed"] = world.get("game_closed") is True
    report["plain_profile_boot"] = "NOT_RUN_IN_VERIFY"
    print(f"[world] {report['world_status']} ({world.get('reason')}; "
          f"attempts {modops_worldqa.attempt_chain(world)}): "
          "in-world stability " +
          ("verified" if world.get("status") == "PASS" else "not proven") +
          "; see modops-world.json")
    resend = (world.get("evidence") or {}).get("coc_resend")
    if resend is not None:
        report["coc_resend"] = resend
    if (world.get("status") == "PASS" and isinstance(resend, dict)
            and (resend.get("result") or {}).get("status") == "SENT"):
        print("[world] PASS WORLD_PASS "
              "(coc resend: menu stall classified as QA trigger artifact)")
    if world.get("status") == "UNVERIFIED" and world.get("reason") in ("MENU_HUNG", "LOADING_STALL"):
        print(f"[world] UNVERIFIED {world['reason']}: "
              "menu responsiveness or loading stall; no coc resend")
    advisor_line = modops_worldqa.advisor_line(world)
    if advisor_line:
        print(advisor_line)
    gate = (world.get("status") == "PASS" and
            (not check_requested or report["save_check"].get("status") == "PASS") and
            (not l3 or report["l3"].get("status") == "PASS") and
            report["startup"].get("status") == "PASS" and
            world.get("profile_restored") is True and
            world.get("game_closed") is True and
            not world.get("aborted") and
            not (world.get("evidence") or {}).get("cleanup_error") and
            budget.launch_attempts == 1 and len(budget.game_pids) == 1 and
                not budget.wer_clones)
    if not gate:
        report["result"] = "VERIFY_UNVERIFIED"
        report["prune"]["reason"] = "STARTUP_WORLD_OR_CLEANUP_NOT_PASS"
        if world.get("status") == "CRASH" or (
                check_requested and report["save_check"].get("status") == "FAIL"):
            rollback_fresh_autogen(ctx, report, world)
        if (getattr(ctx, "_lod_pending_rows", None) and world.get("status") != "CRASH"
                and (ctx.profile_dir / "modops-autogen-fresh.json").is_file()):
            print("[lod] verify did not pass with the pending LOD chain enabled ("
                  + ", ".join(ctx._lod_pending_rows) + "); it stays pending, check it first")
        if world.get("status") == "CRASH":
            raise ModopsError(modops_worldqa.crash_message(world))
        return 1
    report["result"] = "VERIFY_UNVERIFIED"
    # D2: prune has no independent pass path. Never prune after UNVERIFIED,
    # PASS_UNATTENDED, CRASH, an unclosed game or unrestored QA profile.
    print("[prune] VERIFY_PASS: remove obsolete mods, archives and old backups")
    report["prune"] = {"ran": True, "reason": "PRUNE_UNVERIFIED"}
    try:
        prune(ctx, entries, archives=True)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        report["prune"]["error"] = str(exc)
        if isinstance(exc, RuntimeError) and not isinstance(exc, DesktopLeaseError):
            raise ModopsError(f"prune refused: {exc}") from exc
        raise
    report["result"] = "VERIFY_PASS"
    report["prune"]["reason"] = "VERIFY_PASS"
    # The unchanged launcher accepts exit=0 only with a [launch] BOOTED tag.
    # Emit exactly once, only after the complete VERIFY_PASS and prune.
    print("[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)")
    return 0


def run_acquire_only_inventory(ctx, entries, *, wait_seconds=None):
    """Inventory archives without publishing any mod, profile or game payload."""
    wait = 0 if wait_seconds is None else wait_seconds
    if wait < 0:
        raise ModopsError("--acquire-only --wait-seconds must be nonnegative")
    requested = []
    for entry in entries:
        if entry.get("kind") not in ("nexus", "github", "https", "direct"):
            continue
        if requires_install(ctx, entry):
            requested.append(exact_nexus_file(entry) if entry["kind"] == "nexus" else entry)
    print(f"[acquire-only] inspecting {len(requested)} required archive(s); "
          f"wait up to {wait}s; no installation")
    found = acquire(ctx, requested, wait_seconds=wait, force=True,
                    on_ready=None, inventory_only=True)
    for entry in requested:
        name = entry["name"]
        archive = entry.get("archive") or ""
        if name in found:
            path = found[name]
            source = "cache" if _in_download_cache(ctx, path) else "downloads"
            print(f"[acquire-only] FOUND entry={name} archive={archive} "
                  f"source={source} path={path}")
        else:
            file_id = (f"{entry['modid']}:{entry['fileid']}"
                       if entry["kind"] == "nexus" else "-:-")
            filename = entry.get("file_name") or archive
            print(f"[acquire-only] MISSING {file_id} file={filename} "
                  f"archive={archive} entry={name}")
    missing = len(requested) - len(found)
    print(f"[acquire-only] found {len(found)}, missing {missing}; "
          f"exit {3 if missing else 0} (3=missing archives)")
    return 3 if missing else 0


def _go_save_check_enabled(args, settings):
    """Resolve CLI and persistent opt-in before any go installation stages."""
    configured = settings.get("save_check", False)
    smoke = bool(getattr(args, "_smoke", False))
    if type(configured) is not bool:
        raise ModopsError("local-settings save_check must be boolean (true or false)")
    explicit = bool(getattr(args, "save_check", False))
    if smoke and getattr(args, "no_save_check", False):
        raise ModopsError("smoke requires save-check; --no-save-check is unavailable")
    if getattr(args, "no_save_check", False) or not (explicit or configured or smoke):
        return False
    if getattr(args, "play", False) or getattr(args, "no_world_qa", False):
        print("[save-check] ignored outside VERIFY (--play or --no-world-qa)")
        return False
    print("[save-check] enabled by " + ("--save-check" if explicit else "smoke" if smoke else "local-settings"))
    return True


def _require_smoke_plan(ctx, entries):
    if getattr(ctx, "_size_selected", None) != 0:
        return
    from modops_size import smoke_names
    expected = smoke_names(load_json(ctx.catalogue))
    actual = {entry["name"].casefold() for entry in entries}
    if actual != expected:
        raise ModopsError("smoke plan changed or incomplete: missing=" +
                          ", ".join(sorted(expected - actual)) +
                          "; unexpected=" + ", ".join(sorted(actual - expected)))


def go_compat_patches(ctx, entries):
    """go stage "compat patches": masterlist messages for the active set, exact patch files from
    the official Nexus file list, accepted rows into the catalogue (patch_for) and the owner page.

    Runs before acquire, on the profile and masterlist of the previous go, so the next acquire
    lists new patches as missing. Offline, without the API or on any refusal it reports
    UNVERIFIED and goes on; it never fails go. Read-only runs (dry, acquire-only) skip it."""
    if ctx.dry or ctx.acquire_only:
        return {"status": "SKIPPED"}
    import modops_compat_patches as compat_patches
    try:
        summary = compat_patches.go_stage(ctx, entries)
    except Exception as exc:  # an optional stage: any failure is a report line, never a failed go
        summary = {"status": "UNVERIFIED", "reason": f"{type(exc).__name__}: {exc}"}
    print("[compat-patches] " + compat_patches.summary_line(summary))
    return summary


@_exclusive_go_profile
@_record_go_verification
def run_go(args):
    from modops_stability import (
        baseline_status, capacity, tune, skse_scan, loot_sort, LOOT_PIN,
        grass_precache, GrassSafetyError, soak, hardware_report, disk_preflight,
        _sync_active_plugins_after_isolation)
    if getattr(args, "qa_save", None) is not None:
        raise ModopsError("go --qa-save is obsolete; use standalone soak")
    ctx = Context(args)
    require_pinned_rules(ctx)
    ctx._go_started = time.time()  # E9: start of this go (wall clock epoch)
    from modops_size import profile_size, SMOKE
    smoke = (ctx.size == SMOKE if ctx.size is not None else profile_size(ctx) == SMOKE)
    if smoke and (getattr(args, "play", False) or getattr(args, "no_world_qa", False)):
        raise ModopsError("smoke requires world QA; --play and --no-world-qa are unavailable")
    args._smoke = smoke
    args.save_check = _go_save_check_enabled(args, ctx.local_settings)
    entries = read_catalogue(ctx)
    print("[build] " + build_identity())
    if ctx.dry:
        # Only recorded metadata may be consulted on an offline dry run.
        requirement_cache = ctx.profile_dir / "modops-requirements-cache.json"
        if requirement_cache.is_file():
            try:
                from modops_requirements import audit as requirements_audit, print_summary
                _, requirement_preview = requirements_audit(
                    ctx, offline=True, persist=False)
                print(print_summary(requirement_preview))
            except Exception as exc:
                print("[requirements] audit unavailable: " + type(exc).__name__)
        print(f"DRY-RUN: {len(entries)} enabled entries for Skyrim {RUNTIME}; nothing written")
        for index,phase in enumerate(STEPS,1):
            print(f"{index}. {phase}")
        kinds={}
        for e in entries:
            kinds[e.get("kind","?")]=kinds.get(e.get("kind","?"),0)+1
        print("Sources:",json.dumps(kinds,sort_keys=True))
        print("Nexus is manual-click only; no website download automation")
        return 0

    ctx._go_launch_budget = GameLaunchBudget()
    import modops_lean
    modops_lean.run(ctx, entries=entries)  # redundancy check before any other stage
    ctx._go_report = _go_verify_record(args)
    ctx._go_report_writable = False
    args._go_receipt_context = ctx
    go_texture_tier(ctx, entries)  # in memory only; also applied by read_catalogue below
    from modops_size import describe_go_resize
    describe_go_resize(ctx, load_json(ctx.catalogue), entries,
                       allow_save_loss=bool(getattr(args, "allow_save_loss", False)))
    enforce_install_budget(ctx, entries)  # fail before snapshots/acquisition/profile writes
    initialize_go_profile_marker(ctx)
    require_owned_profile(ctx)
    recover_interrupted_go(ctx)  # a killed go: only its interrupted stage runs again
    ctx._go_report_writable = not ctx.acquire_only
    if not ctx.acquire_only:
        require_job_breakaway()
    print("[tools] verify game 1.7.104, prepare pinned 7-Zip/Pandora")
    ctx.validate_live()
    import modops_worldqa
    observed=file_version(ctx.game/"SkyrimSE.exe")
    if not (observed==RUNTIME or observed.startswith(RUNTIME+".")):
        raise ModopsError(f"game runtime {observed} is not {RUNTIME}")
    # Permit bounded model translation only after real go's live safety gates.
    # An archive inventory is never authorization for generation or model calls.
    # VERIFY measures a game launch, not the potentially minutes-long optional
    # subscription translation queue. Translation remains an explicit job;
    # existing profile dictionary and CHT fill are still used unchanged.
    ctx._model_translation_authorized = (not ctx.acquire_only and
                                         ctx._go_report["mode"] != "VERIFY")
    if ctx._go_report["mode"] == "VERIFY":
        print("[models-translate] DEFERRED: VERIFY does not run model translation inline")
    # One bounded line (no subprocess, HTTP or server start); models stay optional.
    import modops_models
    print(modops_models.go_status_line(ctx.profile_dir))
    go_compat_patches(ctx, entries)  # patch candidates reach the catalogue before acquire reads it
    from modops_requirements import curated_only
    requirements_report = {"summary": {"satisfied": 0, "auto_added": 0,
                           "waiting_for_download": 0, "blocked": 0},
                           "parents": [], "fallback": True}
    try:
        from modops_requirements import audit as requirements_audit, print_summary
        audited, requirements_report = requirements_audit(ctx)
        entries = audited
        if ctx._texture_tier:
            apply_texture_variants(ctx, entries)
        print(print_summary(requirements_report))
    except Exception as exc:
        print("[requirements] audit unavailable: " + type(exc).__name__)
        entries = curated_only(ctx, read_catalogue(ctx))
    _require_smoke_plan(ctx, entries)
    # A capacity failure is a safety gate, never an optional audit failure.
    # Recheck both audited candidates and any curated fallback, including
    # candidates published before a failed audit.
    enforce_install_budget(ctx, entries)
    if ctx.acquire_only:
        return run_acquire_only_inventory(ctx, entries, wait_seconds=args.wait_seconds)
    from modops_fastpath import current as fastpath_current
    # A LOD chain generated after the previous verify is enabled by this go's profile write and
    # loaded into ctx._autogen_fresh, so a crash or failed save-check rolls it back. It always
    # takes the full path: the fast path never rewrites the profile.
    import modops_autogen as _pending_autogen
    pending_lod = []
    if not ctx.dry:
        _pending_autogen.recover_killed_lod(ctx)
        pending_lod = _pending_autogen.load_pending_lod(ctx)
    ctx._lod_pending_rows = [r["mod"] for r in pending_lod]
    if (ctx._go_report["mode"] == "VERIFY" and not pending_lod and
            fastpath_current(ctx, entries, requires_install=requires_install)):
        from modops_compat import compat
        from modops_plugincheck import gate as plugin_gate
        from modops_fastpath import stored_pipeline_started
        cap = capacity(ctx, fix=False)
        baseline = baseline_status(ctx, entries)
        plug = plugin_gate(ctx, fix=False, output=False)
        dlls = compat(ctx, entries=entries)
        pipeline_started = stored_pipeline_started(ctx)
        open_gates = critical_gate_failures(ctx, pipeline_started=pipeline_started)
        if (not cap.get("over_capacity") and baseline.get("ready") is True and
                not plug.get("malformed") and not plug.get("blocked") and not open_gates):
            require_compatible_plugins(dlls)
            print("[fastpath] SHA-256 receipt current: unchanged install, sort,"
                  " LOOT, generators, translation skipped; safety gates verified")
            from modops_fastpath import compared_summary
            compared = compared_summary(ctx)
            outcome = run_one_game_stage(ctx, args, entries)
            if go_readback_failed(ctx, outcome):
                return 1
            outcome = e3_last_step(ctx, outcome)
            final_english_report(ctx)  # E7
            go_second_go_marker(ctx, compared, rebuilt=[], outcome=outcome)
            done = go_done_report(ctx, pipeline_started=pipeline_started)
            outcome = critical_outcome(done, outcome)
            go_final_seal(ctx, entries, outcome, done)  # F13: the refresh keeps the stored start
            return outcome
        if open_gates:
            print("[fastpath] critical gate open (" + ", ".join(r["id"] for r in open_gates) +
                  "): full prelaunch pipeline required")
        else:
            print("[fastpath] safety gate changed: full prelaunch pipeline required")
    skylink_found=modops_worldqa.skylink_profile_warning(ctx)
    if skylink_found:
        print("[warning] SkyLink plugin active outside the QA launch ("+", ".join(skylink_found)+"): disable it; it is QA-only.")
    ctx.seven_zip=ensure_7zip(ctx)
    if needs_pandora(entries):
        ctx.pandora=ensure_pandora(ctx)
    print(f"[plan] {len(entries)} selected catalogue entries")
    print(f"[plan] size {ctx._size_selected}: {len(entries)} selected catalogue entries "
          f"({ctx._size_higher_count} entries belong to larger sizes)")
    from modops_size import size_label
    if size_label(ctx._size_selected) == "UNVERIFIED":
        print(f"[size] {ctx._size_selected} UNVERIFIED: sizes above 1000 have no static unattended-install audit")
    hardware=hardware_report(ctx)
    disk=disk_preflight(ctx,entries)
    if disk["warnings"]:
        print("[disk-preflight] "+"; ".join(disk["warnings"]))
    print_incomplete_payload(payload_report(ctx, entries))
    print("[acquire] verified direct HTTPS/GitHub; manual Nexus HTML")
    root_files=check_skse_sources(ctx)
    root_files=sorted(set(root_files+[p.name for p in ctx.game.glob("skse64_*.dll")]
                          + ["skse64_loader.exe","d3dx9_42.dll"]))
    # Flattened folders can be repaired during selection: snapshot those before
    # calling requires_install, which otherwise is read-only here.
    touched=[e["name"] for e in entries
             if e.get("kind") in ("nexus", "github", "https", "direct")
             and (flattened_install(ctx.mo2/"mods"/e["name"]) or requires_install(ctx,e))]
    touched.append("ModOps - MCM Presets")
    touched.append("ModOps - First Run")
    touched.append("ModOps - CHT Fill")
    touched.append("ModOps - CHT Lstring Repair")
    if os.environ.get("MODOPS_SKSE_ARCHIVE"):
        touched.append("SKSE Scripts")
    synthesis = load_json(ctx.catalogue).get("synthesis", {})
    if _synthesis_configured(synthesis):
        touched.append(simple_name(synthesis.get("output_mod", "Synthesis Output")))
    # Include stale managed folders and prospective run names before profile writes.
    touched.extend(_separator_snapshot_names(ctx, entries))
    import modops_autogen as _autogen
    stale_owned = stale_owned_mods(ctx, entries)
    extra_res = _autogen.stale_dyndolod_resources(ctx, entries)
    seen_stale = {p.name.casefold() for p in stale_owned}
    stale_owned.extend(p for p in extra_res if p.name.casefold() not in seen_stale)
    touched.extend(p.name for p in stale_owned)  # the snapshot holds them before deletion
    ctx._modops_created_separators = set()
    snap=snapshot(ctx,mods=touched,game_files=root_files)
    ctx._go_rollback_snapshot = snap
    retire_stale_owned_mods(ctx, stale_owned)
    if not ctx.dry:
        _autogen.disable_extra_dyndolod_resources(ctx, entries)
    tuning = None
    scale = load_json(ctx.catalogue).get("scale", {})
    grass_generation_error = None

    def refresh_grass(*, generate=False):
        """Report current offline evidence; only the final decision may generate."""
        nonlocal grass_generation_error
        write_json(ctx.profile_dir / "modops-grass-status.json",
                   {"status": "SKIPPED", "reason": "grass evidence refresh in progress",
                    "runtime_evidence": "UNVERIFIED"})
        try:
            grass = grass_precache(ctx, execute=False)
            if (generate and scale.get("grass_precache", False)
                    and ctx._go_report.get("mode") == "VERIFY"
                    and grass["status"] == "NEEDS_PRECACHE"):
                # VERIFY never starts the offline grass helper: only a cache that is
                # already ready is consumed, so no helper can overlap the one game launch.
                print("[grass] SKIPPED in VERIFY: cache not ready; no helper process started")
                grass = {"status": "SKIPPED",
                         "reason": "VERIFY does not generate the grass cache"}
                grass_generation_error = grass["reason"]
            elif (generate and scale.get("grass_precache", False)
                    and grass["status"] in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG")
                    and grass_generation_error is None):
                if grass["status"] == "NEEDS_CONSUMER_CONFIG":
                    print("[grass] enabling FasterNGIO cache consumption")
                else:
                    print("[grass] running pinned FasterNGIO 1.6 offline via MO2")
                try:
                    grass = grass_precache(ctx, execute=True,
                                           timeout_seconds=int(scale.get("grass_timeout_seconds", 10800)))
                except GrassSafetyError:
                    raise
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    if _grass_safety_failure(exc):
                        raise
                    grass_generation_error = str(exc)
                    grass = {"status": "SKIPPED", "reason": grass_generation_error}
                if grass.get("status") == "SKIPPED":
                    grass_generation_error = grass.get("reason", "offline grass generation failed")
        except GrassSafetyError:
            raise
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            if _grass_safety_failure(exc):
                raise
            grass = {"status": "SKIPPED", "reason": str(exc)}
        if grass_generation_error is not None and grass["status"] in (
                "NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG", "SKIPPED"):
            grass = {"status": "SKIPPED", "reason": grass_generation_error}
        grass["runtime_evidence"] = "UNVERIFIED"
        if not ctx.dry:
            from modops_stability import grass_apply_policy
            grass["policy"] = grass_apply_policy(ctx, grass)
        write_json(ctx.profile_dir / "modops-grass-status.json", grass)
        print(f"[grass] {grass['status']}: offline cache evidence only; runtime UNVERIFIED")
        if generate and scale.get("grass_precache", False) and grass["status"] not in (
                "PASS", "ALREADY_DONE", "PREGENERATED"):
            print("[grass] WARNING: offline grass cache is not ready to consume; "
                  "use grass --execute to generate it or enable its consumer configuration")
        return grass

    waiting_parents = []
    waiting_refusal = None
    refused_names = set()
    try:
        print("[install] import verified arrivals into original MO2/new owned profile")
        if not requirements_report.get("fallback"):
            from modops_requirements import deactivate_waiting_parents
            try:
                waiting_parents = deactivate_waiting_parents(
                    ctx, entries, pending_providers=scheduled_provider_names(ctx, entries))
            except ModopsError as exc:
                # Do not touch the active profile, but do not strand a newly
                # accepted Nexus prerequisite without its manual click page.
                waiting_refusal = str(exc)
                refused_names = set(getattr(exc, "affected", ()))
                print("[requirements] REFUSED unsafe deactivation: " +
                      waiting_refusal + "; offering required Nexus downloads")
        if waiting_refusal is not None:
            # H1: refusing a dangerous *deactivation* is not refusing go.
            # Keep the installed parent/CHT owners as-is and let the normal
            # verified on_ready installer receive new dependencies.
            print("[requirements] WARNING: unsafe deactivation skipped; " +
                  "parents kept as they were: " + waiting_refusal)
        (ctx.mo2/"mods").mkdir(parents=True,exist_ok=True)
        ensure_skse(ctx)
        ensure_engine_part2(ctx)
        # Install the pinned native first-run component before profile writes
        # and before the one allowed GO/PLAY game stage.
        from modops_first_run import install as install_first_run, FirstRunError
        try:
            first_run = install_first_run(ctx)
        except FirstRunError as exc:
            raise ModopsError(f"[first-run] prelaunch component FAILED: {exc}") from exc
        print("[first-run] " + first_run["status"] + " " + first_run["sha256"])

        waiting_arrivals = {}
        installed_arrivals = set()
        # A stale directory is not proof of a verified prerequisite. Build the
        # readiness set from existing receipts; mark each arrival ready only
        # after install_one succeeds and validates its archive.
        ready_mods = {row["name"].casefold() for row in entries
                      if not requires_install(ctx, row)}
        def install_arrival(entry, archive):
            waiting_arrivals[entry["name"]] = (entry, archive)
            # Do not install a parent while any selected requirement is awaiting
            # its verified archive. The normal Nexus click page is unchanged.
            changed = True
            while changed:
                changed = False
                for name, (candidate, payload_archive) in list(waiting_arrivals.items()):
                    if not all(str(required).casefold() in ready_mods
                               for required in candidate.get("requires", ())):
                        continue
                    install_one(ctx, candidate, payload_archive,
                                replace=(ctx.mo2 / "mods" / candidate["name"]).is_dir())
                    ready_mods.add(name.casefold())
                    installed_arrivals.add(name)
                    del waiting_arrivals[name]
                    changed = True

        try:
            incoming=acquire(
                ctx, entries,
                wait_seconds=args.wait_seconds,
                on_ready=install_arrival)
        except ModopsError as exc:
            if (waiting_refusal is None or
                    not str(exc).startswith("waiting for ") or
                    "manually clicked Nexus downloads" not in str(exc)):
                raise
            # Swallow only when every unresolved exact Nexus archive is a
            # newly auto-added prerequisite of the specifically refused
            # parent(s). Unrelated downloads keep normal timeout/rollback.
            verified = getattr(ctx, "verified_nexus_md5", {})
            outstanding = [e for e in entries
                           if e.get("kind") == "nexus" and
                           e["name"] not in verified and
                           requires_install(ctx, e)]
            safe_only = bool(outstanding and refused_names) and all(
                e.get("auto_requirement_of") and
                all(str(parent).casefold() in refused_names
                    for parent in e["auto_requirement_of"])
                for e in outstanding)
            if not safe_only:
                raise
            incoming = {}
            print("[requirements] WARNING: " + str(exc))
        if waiting_arrivals:
            if waiting_refusal is None:
                raise ModopsError(
                    "downloaded parent(s) waiting for required installed mods: " +
                    ", ".join(sorted(waiting_arrivals)))
            print("[requirements] WARNING: downloaded mods held for dependencies: " +
                  ", ".join(sorted(waiting_arrivals)))
        if waiting_refusal is not None:
            missing_requirements = [
                e["name"] for e in entries
                if e.get("auto_requirement_of") and
                not (ctx.mo2/"mods"/e["name"]).is_dir()]
            print("[requirements] waiting for " + str(len(missing_requirements)) +
                  " new requirement(s): " +
                  (", ".join(sorted(missing_requirements)) or "none") +
                  " (parents kept as they were)")
            if missing_requirements:
                print("[requirements] WARNING: manual Nexus files outstanding; " +
                      "review modops-nexus-click.html")
        if not requirements_report.get("fallback"):
            try:
                from modops_requirements import audit_installed_masters, print_summary
                entries = audit_installed_masters(ctx, entries, requirements_report)
                print(print_summary(requirements_report))
            except Exception as exc:
                print("[requirements] audit unavailable: " + type(exc).__name__)
                entries = curated_only(ctx, entries)
        _require_smoke_plan(ctx, entries)
        to_install=[e for e in entries
                    if e["name"] in incoming or e["name"] in installed_arrivals]
        payload = payload_report(ctx, entries, (e["name"] for e in to_install))
        print_incomplete_payload([row for row in payload if row.get("reason")])
        repair_mod_acls(ctx)
        try:
            (ctx.mo2/"mods"/"ModOps - MCM Presets").mkdir(parents=True,exist_ok=True)
        except Exception as exc:
            print(f"[mcm] warning: cannot create preset overlay: {exc}")
        # A stale copy of a generator output must be hidden before the sort so the order is
        # computed from the masters of the plugin that will actually win.
        hide_stale_generator_copies(ctx)
        hide_excluded_local_files(ctx, entries)
        print("[sort] deterministic fallback order")
        write_profile(ctx,entries)
        from modops_size import commit_go_size
        commit_go_size(ctx, load_json(ctx.catalogue))  # same snapshot as profile
        # Advisory only: errors are reported, never fail installation.
        run_texture_qa(ctx, entries, changed_mods=touched)
        refresh_grass()
        print("[capacity] 254 full / 4096 light; flag only safe ESPs")
        cap=capacity(ctx,fix=True)
        refresh_grass()
        annotate_plugin_light_mismatches(ctx, cap, entries)
        write_json(ctx.profile_dir/"modops-capacity.json",cap)
        if cap["over_capacity"]:
            raise ModopsError("plugin capacity exceeded; see modops-capacity.json")
        from modops_plugincheck import gate as plugin_gate
        plugin_gate(ctx, fix=True)
        print("[tune] EngineFixes, Display Tweaks, local profile INIs")
        tuning=tune(ctx,fps=load_json(ctx.catalogue).get("scale",{}).get("frame_limit","auto"))
        refresh_grass()
        try:
            import modops_mcm
            mcm_presets = load_json(ROOT/"config"/"mcm-presets.json")
            mcm_report = modops_mcm.apply(
                ctx.mo2, ctx.profile_dir, mcm_presets, dry_run=False,
                snapshot_dir=snap)
            require_mcm_presets(mcm_report)
            go_mcm_verify(ctx, mcm_presets, mcm_report)  # E6a: the apply just ran, so a FAIL is real
        except ModopsError:
            raise
        except Exception as exc:
            raise ModopsError(f"[mcm] preset application FAILED: {exc}") from exc
        refresh_grass()
        # Header evidence is advisory; only a current matching-runtime log can
        # establish that a winning DLL was loaded or rejected.
        print("[skse-scan] report SKSE DLL header and latest-launch evidence")
        core=[x["name"] for x in load_json(ctx.catalogue).get("stability_baseline",[])]
        dlls=skse_scan(ctx,fix=False,exempt_mods=core)
        if dlls.get("would_disable"):
            print(f"[skse-scan] {len(dlls['would_disable'])} mods rejected in the latest matching-runtime log")
        write_json(ctx.profile_dir/"modops-skse-scan.json",dlls)
        _sync_active_plugins_after_isolation(ctx)
        refresh_grass()
        print(f"[loot] LOOT {LOOT_PIN['tag']} on a plugin-only view outside MO2 (pinned hash)")
        loot=go_loot(ctx,loot_sort)
        lock_lod_order(ctx)  # F5: LOOT never moves the LOD plugins
        refresh_grass()
        write_json(ctx.profile_dir/"modops-loot.json",loot)
        loot_plugins_hash=sha256(ctx.profile_dir/"plugins.txt")
        catalogue=load_json(ctx.catalogue)
        synthesis=catalogue.get("synthesis", {})
        if (catalogue.get("patches") or catalogue.get("dirty_plugins") or
                _synthesis_configured(synthesis)):
            print("[conflicts] priorities, record diagnostics, known patches and xEdit")
            entries,_=run_conflicts(ctx,entries,fix=True,wait_seconds=args.wait_seconds, synthesis=False)
            refresh_grass()
        else:
            print("[conflicts] skipped (no patches, dirty plugins or Synthesis configured)")
            # DynDOLOD refuses deleted large references in the official masters (L1 run 23/24).
            print(f"[clean-masters] {json.dumps(clean_official_masters(ctx))}")
        print("[lstring] repair malformed CHT plugins before the generators (EasyNPC input)")
        go_lstring_repair(ctx)
        refresh_grass()
        print("[generate] Pandora, PGPatcher, prebuilt LOD outputs")
        generated_changed=generate(ctx,entries)
        refresh_grass()
        if hide_stale_generator_copies(ctx):
            # A fresh generator output became the winner: its masters may differ from the copy
            # the order was computed for. Re-sort; the changed plugins.txt hash reruns LOOT below.
            write_profile(ctx,entries)
            refresh_grass()
        go_e5_report(ctx)  # E5: a FAIL stops go after generate
        if (generated_changed or sha256(ctx.profile_dir/"plugins.txt")!=loot_plugins_hash):
            # Generators or Synthesis may add new plugins; keep LOOT's final order
            # and reapply the same capacity/ABI gates before any launch.
            print("[loot] generated plugins changed; rerun capacity, SKSE gate and LOOT")
            new_cap=capacity(ctx,fix=True)
            refresh_grass()
            annotate_plugin_light_mismatches(ctx, new_cap, entries)
            write_json(ctx.profile_dir/"modops-capacity.json",new_cap)
            if new_cap["over_capacity"]:
                raise ModopsError("generated plugins exceed the plugin capacity")
            plugin_gate(ctx, fix=True)
            new_dlls=skse_scan(ctx,fix=False,exempt_mods=core)
            write_json(ctx.profile_dir/"modops-skse-scan.json",new_dlls)
            _sync_active_plugins_after_isolation(ctx)
            refresh_grass()
            loot=go_loot(ctx,loot_sort)
            lock_lod_order(ctx)
            refresh_grass()
            write_json(ctx.profile_dir/"modops-loot.json",loot)
        require_generator_ownership(ctx)
        require_valid_load_order(ctx)
        print("[conflict-patch] forward tagged and carried conflict winners after final LOOT")
        go_conflict_patch(ctx,entries)
        refresh_grass()
        print("[localize] existing zh-TW and font overlays")
        localize(ctx,entries)
        refresh_grass()
        print("[cht] generate Traditional Chinese fill after final LOOT")
        repair_cht_fill_private_acl(ctx)
        go_cht_fill(ctx)
        refresh_grass()
        print("[face-forward] repair winning NPCs whose head parts no longer exist")
        go_face_forward(ctx, entries)
        refresh_grass()
        print("[capacity] post-translation read-only winner count")
        post_cht_capacity_gate(ctx, capacity, entries)
        entries, synthesis_result = apply_synthesis(ctx, entries, synthesis)
        check_cht_fill_receipt(ctx.mo2 / "mods" / "ModOps - CHT Fill", "after-synthesis",
                               cht_fill_enabled(ctx.profile_dir))
        if _synthesis_configured(synthesis):
            write_json(ctx.profile_dir / "modops-synthesis-status.json", synthesis_result)
            refresh_grass()
        # xEdit can deactivate an input of the generated patch. Rebuild against
        # that activation state and recheck generated plugins before proceeding.
        checked_disabled, xedit_passes = set(), []
        while True:
            xedit_report = run_xedit_checks(ctx)
            xedit_passes.append(xedit_report)
            if not xedit_report["disabled"]:
                break
            refresh_grass()
            disabled_keys = {p.casefold() for p in xedit_report["disabled"]}
            if checked_disabled & disabled_keys:
                raise ModopsError("generated-plugin checks repeated a deactivation")
            checked_disabled.update(disabled_keys)
            outputs = {p.casefold() for p in synthesis_result.get("plugins", [])}
            if not _synthesis_configured(synthesis) or all(
                    p.casefold() in outputs for p in xedit_report["disabled"]):
                break
            entries, synthesis_result = apply_synthesis(ctx, entries, synthesis)
            write_json(ctx.profile_dir / "modops-synthesis-status.json", synthesis_result)
        if len(xedit_passes) > 1:
            xedit_report["previous_passes"] = xedit_passes[:-1]
            write_json(ctx.profile_dir / "modops-xedit-check.json", xedit_report)
        synthesis_order_hash = (sha256(ctx.profile_dir / "plugins.txt")
                                if _synthesis_configured(synthesis) else None)
        try:
            from modops_compat import compat, summary
            compat_report = compat(ctx, entries=entries, payload=payload)
            print(summary(compat_report))
            require_compatible_plugins(compat_report)
        except ModopsError:
            raise
        except Exception as exc:
            raise ModopsError(
                f"[compat] compat check unavailable: {type(exc).__name__}: {exc}") from exc
    except BaseException:
        # A refused deactivation now continues into the ordinary go path;
        # a later real install failure still needs the normal snapshot restore.
        restore_go_failure(ctx, tuning, snap)
        if waiting_parents:
            try:
                from modops_requirements import deactivate_waiting_parents
                deactivate_waiting_parents(ctx, entries)
            except Exception as exc:
                print("[requirements] waiting parent re-deactivation failed: " +
                      type(exc).__name__)
        raise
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
    plugin_gate(ctx, fix=True)  # includes post-Synthesis/CHT winners
    repair_active_masters(ctx)
    require_generator_ownership(ctx)
    require_valid_load_order(ctx)
    go_refcount_report(ctx)  # E12, order is final here (F2: a critical row)
    go_deleted_records_gate(ctx)  # F11: a winning deleted navmesh fails go before the seal
    if synthesis_order_hash and sha256(ctx.profile_dir / "plugins.txt") != synthesis_order_hash:
        raise ModopsError("plugin activation changed after Synthesis; rerun go to rebuild before QA")
    go_texture_refresh(ctx, entries)  # F2: the purple gate judges the report after the generators
    # F2: after the last report a critical row reads, before grass and the game. Outside the restore block: finished work stays for the next go.
    require_critical_gates(ctx)
    refresh_grass(generate=True)
    # F13: no prelaunch seal; go_final_seal writes the only receipt, after the post-LOD checks,
    # the final VERIFY and the done report. This receipt never asserts a save PASS and is only
    # re-used after fresh hash and safety gates in the next go.
    # Single SKSE request in all go modes. Once QA starts, no regeneration,
    # soak, recovery retry or plain-profile final boot can change the inputs.
    fill_folder = ctx.mo2 / "mods" / "ModOps - CHT Fill"
    check_cht_fill_receipt(fill_folder, "before-launch", cht_fill_enabled(ctx.profile_dir))
    outcome = run_one_game_stage(ctx, args, entries)
    try:
        check_cht_fill_receipt(fill_folder, "after-game", cht_fill_enabled(ctx.profile_dir))
    except ModopsError as exc:
        print("[cht] " + str(exc))
        if ctx._go_report.get("result") == "VERIFY_PASS":
            post_verify_failed(ctx, "CHT_FILL_RECEIPT")
        return 1
    if go_readback_failed(ctx, outcome):
        return 1
    lod_result = grass_result = None
    if outcome == 0 and ctx._go_report["mode"] == "VERIFY":
        grass_result = _post_verify_grass(ctx, scale, grass_precache)
        if grass_result.get("status") in ("DONE", "FAILED"):
            refresh_grass()
        # A pending LOD chain from an earlier go passed this verify: it is accepted.
        import modops_autogen as _lod_autogen
        _lod_autogen.clear_pending_lod(ctx)
        due, why = _lod_decision(ctx, outcome)
        if due:
            print("[lod] post-verify LOD starts: " + why)
            _announce_final_verify(ctx)
            lod_result = _post_verify_lod(ctx, entries)
        else:
            print("[lod] post-verify LOD not started: " + why)
    elif ctx._go_report["mode"] == "VERIFY":
        # An English-only UI failure must not block grass and LOD: both run once at the end
        # for the final plugin set, grass precache first because DynDOLOD grass LOD uses it.
        due, why = _lod_decision(ctx, outcome)
        if due:
            print("[lod] post-verify LOD starts: " + why)
            grass_result = _post_verify_grass(ctx, scale, grass_precache)
            if grass_result.get("status") in ("DONE", "FAILED"):
                refresh_grass()
            _announce_final_verify(ctx)
            lod_result = _post_verify_lod(ctx, entries)
        else:
            print("[lod] post-verify LOD not started: " + why)
    if ctx._go_report["mode"] == "VERIFY":
        # E1: LOD or grass failure fails go; a LOD chain generated now gets the final VERIFY.
        outcome = finish_after_lod(ctx, args, entries, outcome, lod_result, grass_result, capacity)
        outcome = e3_last_step(ctx, outcome)  # E3: the last VERIFY step
        final_english_report(ctx)  # E7: report only; the done report gates on it
        done = go_done_report(ctx)
        outcome = critical_outcome(done, outcome)  # E9 + F2
        go_final_seal(ctx, entries, outcome, done, source="go-prelaunch-and-world-verified",
                      pipeline_started=getattr(ctx, "_go_started", None))  # F13: the very last step
    return outcome


def critical_gate_failures(ctx, *, pipeline_started=None, warn=False):
    """F2: the critical done rows (modops_done.CRITICAL_ROWS) that are not DONE now. A DONE row
    may carry a non-blocking "warning" (EasyNPC REJECTED); warn=True prints it."""
    if ctx.dry:
        return []
    import modops_done
    rows = modops_done.critical_rows(ctx, go_started=getattr(ctx, "_go_started", None),
                                     pipeline_started=pipeline_started)
    if warn:
        for row in rows:
            if row.get("warning"):
                print(f"[critical] WARN {row['id']}: {row['warning']}")
    return [r for r in rows if r["status"] != modops_done.DONE]


def _critical_text(rows):
    return "; ".join(f"{r['id']} {r['status']}: {r['reason']}" for r in rows)


def require_critical_gates(ctx, *, pipeline_started=None):
    """F2: stop go before the game stage while a critical row is open. The failure path of
    _record_go_verification then writes modops-done.json with that row NOT_DONE; go exits 1."""
    failures = critical_gate_failures(ctx, pipeline_started=pipeline_started, warn=True)
    if failures:
        raise ModopsError("critical gate FAIL, game not launched: " + _critical_text(failures))


def go_final_seal(ctx, entries, outcome, done, **kwargs):
    """F13: the fastpath seal of a VERIFY go, after the done report and every post-LOD check and the
    final VERIFY (modops_fastpath.final_blockers); a refused seal never fails go."""
    if ctx.dry:
        return None
    from modops_fastpath import final_seal
    try:
        return final_seal(ctx, entries, outcome, done, **kwargs)
    except (OSError, ValueError, TypeError) as exc:
        print("[fastpath] final seal refused: " + type(exc).__name__)
        return None


def critical_outcome(report, outcome):
    """F2: a done report with an open critical row makes go exit 1 (never turns a failure into 0)."""
    import modops_done
    failures = modops_done.critical_open(report)
    if outcome == 0 and failures:
        safe_go_failure_notice("[done] critical row NOT_DONE, exit 1: " + _critical_text(failures))
        return 1
    return outcome


def go_readback_failed(ctx, outcome):
    """After a passing VERIFY game stage: run the readback; True when it failed the go."""
    if outcome != 0 or ctx._go_report["mode"] != "VERIFY":
        return False
    readback = go_readback(ctx)
    if readback["status"] != "FAIL":
        return False
    post_verify_failed(ctx, "READBACK: " + "; ".join(readback["differences"][:5]))
    return True


def go_second_go_marker(ctx, compared, rebuilt, outcome=0):
    """E9: record what the fastpath decision compared and rebuilt (nothing, on the fastpath).
    PASS only when the go itself passed (outcome 0) and nothing was rebuilt."""
    if ctx.dry:
        return None
    status = "REBUILT" if rebuilt else ("PASS" if outcome == 0 else "FAIL")
    marker = {"schema": "modops.second-go.v1", "status": status, "outcome": outcome,
              "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "compared": compared or "", "rebuilt": list(rebuilt)}
    try:
        write_json(ctx.profile_dir / "modops-second-go.json", marker)
    except (OSError, ValueError, TypeError) as exc:
        print("[done] second-go marker write failed: " + type(exc).__name__)
    return marker


def go_done_report(ctx, *, pipeline_started=None):
    """E9: write modops-done.json and print the overall status. Returns the report (None on a
    report failure); run_go passes it to critical_outcome for the exit code (F2)."""
    if ctx.dry:
        return None
    ctx._done_written = True  # the failure path in _record_go_verification skips a second write
    try:
        report = getattr(ctx, "_go_report", None)
        budget = getattr(ctx, "_go_launch_budget", None)
        if isinstance(report, dict) and budget is not None:
            report.update(budget.record())  # the live launch record, as _persist_go_report would
        import modops_done
        report = modops_done.done_report(ctx, getattr(ctx, "_go_report", None),
                                         go_started=getattr(ctx, "_go_started", None),
                                         pipeline_started=pipeline_started, from_go=True)
    except Exception as exc:  # noqa: BLE001 - a report failure must not fail go
        safe_go_failure_notice("[done] report unavailable: " + type(exc).__name__ + ": " + str(exc)[:200])
        return None
    open_rows = [r["id"] for r in report["rows"] if r["status"] != "DONE"]
    safe_go_failure_notice("[done] " + report["status"] + (": " + ", ".join(open_rows) if open_rows else ""))
    return report


def final_english_report(ctx):
    """E7: scan the final winners after the last fill and write modops-finalscan.json.
    The result never changes the go outcome; the done report (E9) reads it."""
    if ctx.dry:
        return None
    try:
        import modops_finalscan
        report = modops_finalscan.verify_final_winners(ctx)
    except (OSError, ValueError, KeyError, TypeError, ModopsError) as exc:
        report = {"schema": "modops.finalscan.v1", "ok": False,
                  "error": type(exc).__name__ + ": " + str(exc)[:300]}
    write_json(ctx.profile_dir / "modops-finalscan.json", report)
    counts = report.get("counts") or {}
    print("[english] final winners: " + ("PASS" if report.get("ok") else "FAIL")
          + "; english_left=" + str(counts.get("english_left"))
          + " japanese_left=" + str(counts.get("japanese_left"))
          + " raw_keys=" + str(counts.get("raw_keys"))
          + " translation_file_problems=" + str(counts.get("translation_file_problems")))
    if isinstance(getattr(ctx, "_go_report", None), dict):
        ctx._go_report["final_english"] = "PASS" if report.get("ok") else "FAIL"
    return report


def require_mcm_presets(report):
    """A required MCM preset must resolve to the expected effective value."""
    blockers = report.get("blockers", [])
    if blockers:
        details = "; ".join(
            f"{item['preset']} ({item['file']}): {item['reason']}"
            for item in blockers[:12])
        raise ModopsError(f"[mcm] required preset FAILED: {details}")
    return True


def require_compatible_plugins(report):
    """Stop go before its game stage when a winning plugin is PLUGIN_BAD."""
    blockers = report.get("launch_blockers", [])
    if blockers:
        names = ", ".join(f"{row['mod']}: {row['plugin']}" for row in blockers[:12])
        raise ModopsError(f"PLUGIN_BAD launch blocked: {names}; see modops-compat.json")
    return True


KEEP_BACKUPS = 3


def _rmtree(path: Path):
    def unlock(func, target, _exc):
        os.chmod(target, 0o700)
        func(target)
    shutil.rmtree(path, onerror=unlock)


def stale_owned_mods(ctx, entries):
    """Installed mod folders the toolkit owns (they carry a .modops-install.json receipt) that
    the current catalogue selection no longer lists. A folder without a receipt is never owned,
    so it is never returned (QA, separator, generated-output and unknown mods stay)."""
    _keep, _archives, victims = _prune_plan(ctx, entries, False)
    return [Path(p) for p in victims["mods"]
            if (Path(p) / ".modops-install.json").is_file() and not Path(p).is_symlink()]


def drop_modlist_entries(ctx, names):
    """Remove the listed mod names from the profile modlist.txt (+ and - rows). Returns count."""
    modlist = ctx.profile_dir / "modlist.txt"
    drop = {str(n).casefold() for n in names}
    if not drop or not modlist.is_file():
        return 0
    lines = modlist.read_text(encoding="utf-8-sig").splitlines()
    kept = [line for line in lines if not (line[:1] in "+-" and line[1:].strip().casefold() in drop)]
    if len(kept) == len(lines):
        return 0
    tmp = modlist.with_name(modlist.name + ".tmp")
    tmp.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, modlist)
    return len(lines) - len(kept)


def retire_stale_owned_mods(ctx, victims):
    """Delete receipt-owned mods outside the selection and drop them from modlist.txt.

    Call only after the pre-install snapshot that already holds these folders."""
    names = []
    for folder in victims:
        if ctx.dry:
            print(f"[retire] would remove stale owned mod {folder.name}")
            continue
        require_desktop_lease("prune_delete")
        _rmtree(folder)
        names.append(folder.name)
    dropped = drop_modlist_entries(ctx, names)
    if names:
        print(f"[retire] removed {len(names)} stale owned mod folder(s), "
              f"{dropped} modlist row(s): " + ", ".join(names))
    return names


def _kept_disabled_entries(ctx):
    """Catalogue rows the owner disabled but asked to keep installed (keep_installed).

    Such a mod stays on disk, is listed disabled in modlist.txt and contributes no
    plugin to plugins.txt. A plain enabled=false row keeps the original prune."""
    try:
        catalog = load_json(ctx.catalogue) if ctx.catalogue.is_file() else {}
    except (OSError, ValueError):
        return []
    return [e for e in catalog.get("entries", [])
            if isinstance(e, dict) and e.get("enabled", True) is False
            and e.get("keep_installed") is True and isinstance(e.get("name"), str)]


def _prune_plan(ctx, entries, archives):
    import modops_worldqa
    from modops_translate import FILL_MOD
    from modops_fonts import FONT_MOD
    from modops_lstring import OVERLAY_MOD as _REPAIR_MOD
    from modops_first_run import MOD_NAME as _FIRST_RUN_MOD
    # First Run is a persistent launch-time SKSE component, not a one-time setup:
    # keep it so the exact receipt is reused instead of recreated on every go.
    keep = {e["name"].casefold() for e in entries} | {
        "skse scripts", FILL_MOD.casefold(), FONT_MOD.casefold(), _REPAIR_MOD.casefold(),
        CLEAN_MASTERS_MOD.casefold(),
        _FIRST_RUN_MOD.casefold(), "modops - face forward", "modops - conflict patch"}
    # Preserve only compatible enabled future-tier mods and their owner-clicked
    # Nexus archives; disabled or runtime-filtered entries keep original prune semantics.
    if ctx.catalogue.is_file():
        from modops_size import future_size_entries
        future = future_size_entries(ctx, load_json(ctx.catalogue))
        keep.update(e["name"].casefold() for e in future)
        all_catalogue_entries = list(entries) + future + _kept_disabled_entries(ctx)
    else:
        all_catalogue_entries = entries
    keep.update(e["name"].casefold() for e in _kept_disabled_entries(ctx))
    grass_output = _configured_grass_output(ctx)
    if grass_output:
        keep.add(grass_output.casefold())
    synthesis_output = _configured_synthesis_output(ctx)
    if synthesis_output:
        keep.add(synthesis_output.casefold())
    mod_victims = []
    mods = ctx.mo2 / "mods"
    if mods.is_dir():
        for folder in sorted(mods.iterdir()):
            # QA-only mods (the world-QA entry plugin) are not catalogue entries and are never enabled
            # outside the QA launch; they stay so the next run needs no download.
            if (folder.is_dir() and folder.name.casefold() not in keep
                    and not folder.name.startswith(modops_worldqa.QA_MOD_PREFIX)
                    and not (folder.name.endswith("_separator")
                             and (folder / ".modops-separator").is_file())):
                mod_victims.append(folder)
    state_victims = []
    states = ctx.mo2 / "modops" / "states"
    if states.is_dir():
        for state in sorted(states.glob("*.json")):
            try:
                name = load_json(state).get("name", "")
            except (OSError, ValueError):
                name = ""
            if name.casefold() not in keep:
                state_victims.append(state)
    keep_archives = set()
    archive_victims = []
    if archives and ctx.downloads.is_dir():
        # Keep the Nexus archives of catalogue mods: a later reinstall or repair
        # then needs no owner click. GitHub/HTTPS archives download again unattended.
        for e in all_catalogue_entries:
            if e.get("kind") == "nexus":
                meta = installed_meta(ctx, e)
                if meta.get("archive"):
                    keep_archives.add(str(meta["archive"]).casefold())
        pinned = modops_worldqa.skylink_pinned_archive(ctx)
        if pinned:
            keep_archives.add(pinned.casefold())
        for archive in sorted(ctx.downloads.iterdir()):
            if archive.name.casefold() in keep_archives:
                continue
            if archive.is_file() and archive.suffix.lower() in DOWNLOAD_SUFFIXES:
                meta = archive.with_name(archive.name + ".meta")
                archive_victims.append((archive, meta if meta.is_file() else None))
    backup_victims = []
    if ctx.backup.is_dir():
        import modops_lean
        backup_victims.extend(modops_lean.backup_victims(ctx)[0])

    victims = {
        "mods": mod_victims,
        "states": state_victims,
        "archives": [path for pair in archive_victims for path in pair if path is not None],
        "backups": backup_victims,
    }
    return keep, keep_archives, victims


def _prune_identity(path):
    info = path.lstat()
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns), info.st_ctime_ns)


def _prune_victim_identity(path, *, preserve_links=False):
    """Detect changes anywhere below a directory authorized for deletion."""
    entries = []

    def add(node):
        info = node.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise RuntimeError(f"Reparse point in prune target: {node}")
        is_dir = stat.S_ISDIR(info.st_mode)
        if not is_dir and not stat.S_ISREG(info.st_mode):
            raise RuntimeError(f"Unsupported file type in prune target: {node}")
        # The preservation script creates links to backup payloads; POSIX
        # changes their ctime for the link itself without changing the bytes.
        change_time = None if preserve_links and not is_dir else info.st_ctime_ns
        digest = None if is_dir else hash_file(node)
        after = node.lstat()
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise RuntimeError(f"Prune target changed during enumeration: {node}")
        entries.append((node.relative_to(path), info.st_dev, info.st_ino, info.st_mode,
                        info.st_size, info.st_mtime_ns, change_time, digest))
        if is_dir:
            for child in sorted(node.iterdir()):
                add(child)

    add(path)
    return entries


def _prune_kernel():
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.DuplicateHandle.argtypes = (wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                       ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                                       wintypes.BOOL, wintypes.DWORD)
    kernel.DuplicateHandle.restype = wintypes.BOOL
    kernel.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                  wintypes.DWORD)
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL
    return kernel


class _PruneHandle:
    """An open Windows object whose writers and rename operations are excluded."""

    def __init__(self, kernel, path, *, directory=False, protect=False):
        self.kernel = kernel
        name = str(path)
        slash = chr(92)
        prefix = slash * 2 + "?" + slash
        native_name = prefix + ("UNC" + slash + name[2:] if name.startswith(slash * 2) else name)
        access = 0x80000000 if protect else 0x80010000  # READ, or READ | DELETE
        open_object = 0x02200000  # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT
        self.handle = kernel.CreateFileW(native_name, access, 1 if directory or protect else 0,
                                         None, 3, open_object, None)  # OPEN_EXISTING
        if self.handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())

    @contextmanager
    def reader(self):
        """Use a transient CRT descriptor without relinquishing the original pin."""
        import msvcrt
        from ctypes import wintypes

        current = self.kernel.GetCurrentProcess()
        duplicate = wintypes.HANDLE()
        if not self.kernel.DuplicateHandle(current, self.handle, current, ctypes.byref(duplicate),
                                           0, False, 2):  # DUPLICATE_SAME_ACCESS
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            fd = msvcrt.open_osfhandle(duplicate.value, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            self.kernel.CloseHandle(duplicate)
            raise
        try:
            yield fd
        finally:
            os.close(fd)

    def close(self):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            self.kernel.CloseHandle(handle)

    def remove(self):
        flags = ctypes.c_ulong(0x11)  # DELETE | IGNORE_READONLY_ATTRIBUTE
        disposition_ex = 21
        if not self.kernel.SetFileInformationByHandle(self.handle, disposition_ex,
                                                       ctypes.byref(flags), ctypes.sizeof(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.close()


def _open_approved_prune_target(kernel, root, row):
    relative, dev, ino, mode, size, mtime, _, digest = row
    node = root / relative
    directory = stat.S_ISDIR(mode)
    target = _PruneHandle(kernel, node, directory=directory)
    try:
        with target.reader() as fd:
            info = os.fstat(fd)
            # Path stat adds execute bits for recognized filename extensions.
            if ((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
                    != (dev, ino, size, mtime)
                    or stat.S_IFMT(info.st_mode) != stat.S_IFMT(mode)
                    or (info.st_mode & stat.S_IWRITE) != (mode & stat.S_IWRITE)
                    or getattr(info, "st_file_attributes", 0) & 0x400):
                raise RuntimeError(f"Pinned prune path changed: {node}")
            if not directory:
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        raise RuntimeError(f"Pinned prune file changed: {node}")
        return target
    except BaseException:
        target.close()
        raise


@contextmanager
def _pinned_prune_targets(root, expected):
    """Verify every path, keeping directories and non-aliased files pinned."""
    kernel = _prune_kernel()
    aliases = Counter((dev, ino) for _, dev, ino, mode, *_ in expected if stat.S_ISREG(mode))
    handles = []
    try:
        for row in expected:
            _, dev, ino, mode, *_ = row
            target = _open_approved_prune_target(kernel, root, row)
            if stat.S_ISREG(mode) and aliases[dev, ino] > 1:
                # Exclusive NTFS handles conflict across links to the same file.
                # Each link is opened and verified again just before disposition.
                target.close()
                target = None
            handles.append((row, target))
        yield kernel, handles
    finally:
        for _, target in reversed(handles):
            if target is not None:
                target.close()


@contextmanager
def _pin_prune_controls(inputs):
    """Pin control files and their pathname components through each disposition."""
    kernel = _prune_kernel()
    paths = {Path(os.path.abspath(path)) for path in inputs}
    directories = {parent for path in paths for parent in path.parents}
    handles = []
    try:
        for directory in sorted(directories, key=lambda path: len(path.parts)):
            target = _PruneHandle(kernel, directory, directory=True, protect=True)
            handles.append(target)
            with target.reader() as fd:
                info = os.fstat(fd)
                if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    raise RuntimeError(f"Invalid prune control directory: {directory}")
        for path in sorted(paths):
            target = _PruneHandle(kernel, path, protect=True)
            handles.append(target)
            with target.reader() as fd:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    raise RuntimeError(f"Invalid prune control file: {path}")
        yield
    finally:
        for target in reversed(handles):
            target.close()


def _remove_preserved_prune_target(path, expected, *, inputs, check_inputs):
    """Delete verified members by handle and let NTFS reject nonempty directories."""
    if os.name != "nt":
        raise RuntimeError("Preserved prune requires Windows file disposition support")
    path = path.absolute()
    if path.resolve(strict=True).parent != path.parent.resolve(strict=True):
        raise RuntimeError(f"Prune target escaped its parent: {path}")
    with _pin_prune_controls(inputs), _pinned_prune_targets(path, expected) as (kernel, handles):
        check_inputs()
        require_desktop_lease("prune_pinned_delete")
        members = {relative for relative, *_ in expected}
        for relative, _, _, mode, *_ in expected:
            if stat.S_ISDIR(mode):
                node = path / relative
                if any(child.relative_to(path) not in members for child in node.iterdir()):
                    raise RuntimeError(f"Unpreserved file found in pinned prune directory: {node}")
        for row, target in reversed(handles):
            current = target if target is not None else _open_approved_prune_target(kernel, path, row)
            try:
                require_desktop_lease("prune_disposition")
                current.remove()
            finally:
                current.close()


def _prune_input_files(ctx):
    return [path for path in (
        ctx.catalogue, getattr(ctx, "rules_file", None), ctx.profile_dir / "modops-size.json",
    ) if path is not None]


def _prune_optional_identity(path):
    try:
        before = _prune_identity(path)
    except FileNotFoundError:
        return None
    digest = hash_file(path)
    if _prune_identity(path) != before:
        raise RuntimeError(f"Prune control file changed while being read: {path}")
    return before, digest


def prune(ctx: Context, entries, archives=True):
    """Runs only after a passing soak: the kept set is known to boot."""
    check_download_cache_paths(ctx)
    entries = list(entries)
    script = pre_prune_barrier_script()
    require_desktop_lease("prune_start")
    inputs = {}
    if script is not None:
        inputs = {path: _prune_optional_identity(path) for path in _prune_input_files(ctx)}
        for path, identity in inputs.items():
            if identity is None:
                raise RuntimeError(f"Cannot pin missing preserved-prune control: {path}")
        selected_hash = getattr(ctx, "_selected_catalogue_hash", None)
        if selected_hash is not None and (inputs[ctx.catalogue] is None or inputs[ctx.catalogue][1] != selected_hash):
            raise RuntimeError("Selected catalogue changed before prune")
        rules_file = getattr(ctx, "rules_file", None)
        if rules_file is not None:
            current_rules = load_json(rules_file) if inputs[rules_file] is not None else {}
            if current_rules != ctx.rules:
                raise RuntimeError("Catalogue rules changed before prune")
    keep, keep_archives, victims = _prune_plan(ctx, entries, archives)
    identities = {}
    if script is not None:
        identities = {path: _prune_victim_identity(path, preserve_links=kind == "backups")
                      for kind, paths in victims.items() for path in paths}
        run_pre_prune_barrier(
            ctx,
            script_bytes=script,
            keep_mod_names=sorted(keep),
            keep_archive_names=sorted(keep_archives),
            archives=bool(archives),
            direct_backups=direct_backup_manifests(ctx.backup),
            victims={kind: [path.name for path in paths] for kind, paths in victims.items()},
        )
        check_download_cache_paths(ctx)
        if (any(_prune_optional_identity(path) != identity for path, identity in inputs.items())
                or _prune_plan(ctx, entries, archives) != (keep, keep_archives, victims)
                or any(_prune_victim_identity(path, preserve_links=kind == "backups") != identities[path]
                       for kind, paths in victims.items() for path in paths)):
            raise RuntimeError("Prune plan changed during pre-prune preservation")

    def check_inputs():
        if any(_prune_optional_identity(p) != identity for p, identity in inputs.items()):
            raise RuntimeError("Prune control inputs changed before deletion")

    report = {"schema": "modops.prune.v1", "mods": [], "states": [], "archives": [], "backups": []}
    for kind, paths in victims.items():
        for path in paths:
            if script is not None:
                check_inputs()
                require_desktop_lease("prune_delete")
                _remove_preserved_prune_target(path, identities[path], inputs=inputs,
                                               check_inputs=check_inputs)
            else:
                require_desktop_lease("prune_delete")
                if kind in ("mods", "backups"):
                    _rmtree(path)
                elif kind != "archives" or not path.name.endswith(".meta") or path.is_file():
                    path.unlink()
            if kind != "archives" or not path.name.endswith(".meta"):
                report[kind].append(path.name)
    drop_modlist_entries(ctx, report["mods"])
    write_json(ctx.profile_dir / "modops-prune.json", report)
    print(f"[prune] removed {len(report['mods'])} mod folders, {len(report['archives'])} archives, "
          f"{len(report['backups'])} old backups")
    return report


def run_update(args):
    ctx = Context(args)
    require_pinned_rules(ctx)
    entries = read_catalogue(ctx)
    import modops_lean
    modops_lean.run(ctx, entries=entries)  # redundancy check before any other stage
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
            e["file_name"] = change.get("file_name", "")
            e["file_version"] = change.get("file_version", change["available"])
        else:
            e["tag"] = change["tag"]
            # Existing asset name may be version-specific; discover one for the pinned tag.
            e["archive"] = github_asset(e["repo"], e["tag"],
                                          previous=change["entry"]["archive"])["name"]
        updated.append(e)
    synthesis = load_json(ctx.catalogue).get("synthesis", {})
    touched = [e["name"] for e in updated]
    if _synthesis_configured(synthesis):
        touched.extend([simple_name(synthesis.get("output_mod", "Synthesis Output")), "ModOps - CHT Fill"])
    snap = snapshot(ctx, mods=touched)
    try:
        incoming = acquire(ctx, updated, wait_seconds=args.wait_seconds, force=True)
        for e in updated:
            install_one(ctx, e, incoming[e["name"]], replace=True)
        write_profile(ctx, entries)
        entries, _ = run_conflicts(ctx, entries, fix=True, wait_seconds=args.wait_seconds, synthesis=False)
        generate(ctx, entries)
        localize(ctx, entries)
        if _synthesis_configured(synthesis):
            go_cht_fill(ctx)
            entries, synthesis_result = apply_synthesis(ctx, entries, synthesis)
            write_json(ctx.profile_dir / "modops-synthesis-status.json", synthesis_result)
        write_json(ctx.mo2 / "modops" / "update-state.json",
                   {"applied": now(), "mods": [{k: e.get(k) for k in ("name", "version", "fileid", "tag")}
                                             for e in updated]})
        # Persist the successfully installed versions only after all stages succeeded.
        raw = load_json(ctx.catalogue)
        replacements = {e["name"].casefold(): e for e in updated}
        raw["entries"] = [replacements.get(e["name"].casefold(), e) for e in raw["entries"]]
        backup = ctx.catalogue.with_name(ctx.catalogue.name + ".backup-" + now() + "-"
                                         + os.urandom(3).hex())
        shutil.copy2(ctx.catalogue, backup)
        write_catalogue(ctx.catalogue, raw)
    except Exception:
        print("[update] failure; rolling back snapshot")
        restore(snap)
        raise
    print(f"[update] applied {len(updated)} changes; snapshot: {snap}")
    return 0


def plugin_budget(entries, ctx=None):
    """Count the profile's winning TES4 headers; assume only unavailable candidates."""
    from modops_stability import measure_plugin_budget
    return measure_plugin_budget(ctx, entries)


def plugin_budget_policy(catalogue):
    """Resolve and validate the planning limits, never exceeding engine capacity."""
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    if not isinstance(scale, dict) or not isinstance(scale.get("plugin_budget", {}), dict):
        raise ModopsError("scale.plugin_budget must be an object")
    configured = scale.get("plugin_budget", {})
    policy = {"soft_full": 200, "hard_full": 254, "reserve_full": 10, "light": 3800}
    for key, default in policy.items():
        value = configured.get(key, default)
        maximum = 254 if key != "light" else 4096
        if type(value) is not int or not 0 <= value <= maximum:
            raise ModopsError(f"scale.plugin_budget.{key} must be an integer from 0 to {maximum}")
        policy[key] = value
    if policy["reserve_full"] > policy["hard_full"]:
        raise ModopsError("scale.plugin_budget.reserve_full cannot exceed hard_full")
    if policy["soft_full"] > policy["hard_full"] - policy["reserve_full"]:
        raise ModopsError("scale.plugin_budget.soft_full cannot exceed the effective full limit")
    return policy


def print_plugin_budget(prefix, budget, policy=None):
    policy = policy if policy is not None else plugin_budget_policy({})
    full_limit = policy["hard_full"] - policy["reserve_full"]
    light_limit = policy["light"]
    print(f"[{prefix}] Plugin budget: full {budget['full']}/{full_limit}, light {budget['light']}/{light_limit}; "
          f"soft full {policy['soft_full']}, hard full {policy['hard_full']}, reserve {policy['reserve_full']}; "
          f"measured {budget['measured']}, assumed {budget['assumed']}, "
          f"unreadable {budget['unreadable']}; "
          f"recorded {budget.get('recorded', 0)} "
          f"(full {budget.get('recorded_full', 0)}, light {budget.get('recorded_light', 0)})")
    if budget["full"] >= policy["soft_full"]:
        print(f"[{prefix}] WARNING: full plugin budget reached soft threshold {policy['soft_full']}")
    for name in budget.get("provisional_plugins", []):
        print(f"[{prefix}] PROVISIONAL: {name}")
    print(f"[{prefix}] Safe ESL candidates: {budget['safe_esl_candidates']}; "
          f"after flagging: full {budget['projected_full']}/{full_limit}, "
          f"light {budget['projected_light']}/{light_limit} (not applied)")
    print(f"[{prefix}] Plugin slots remaining: full {full_limit - budget['full']}, "
          f"light {light_limit - budget['light']}; after flagging: "
          f"full {full_limit - budget['projected_full']}, light {light_limit - budget['projected_light']}")
    if budget.get("scan_failures"):
        print(f"[{prefix}] ESL eligibility unreadable: {len(budget['scan_failures'])}")


def enforce_install_budget(ctx, entries):
    """Reject an over-capacity live go before installation or profile mutations."""
    policy = plugin_budget_policy(load_json(ctx.catalogue))
    budget = plugin_budget(entries, ctx)
    full_limit = policy["hard_full"] - policy["reserve_full"]
    light_limit = policy["light"]
    from modops_size import selected_size, tier_budget_table
    catalogue = load_json(ctx.catalogue)
    chosen_size = selected_size(ctx, catalogue)
    table = tier_budget_table(catalogue, ctx=ctx, reporter=print,
                              max_size=chosen_size)
    row = table[-1] if table else None
    if row is not None and row["over"]:
        from modops_compact import budget_compaction_projection
        certified = budget_compaction_projection(ctx, entries)
        print(f"[size] {chosen_size}: full {row['full']}/{row['full_limit']}, "
              f"light {row['light']}/{row['light_limit']}; "
              f"verified compactable={len(certified)}, "
              f"projection full={row['full']-len(certified)}")
        if (not getattr(ctx, "compact", False) or
                row["full"] - len(certified) > row["full_limit"] or
                row["light"] + len(certified) > row["light_limit"]):
            raise ModopsError(f"size {chosen_size} plugin budget exceeded: "
                              f"full {row['full']}/{row['full_limit']}, "
                              f"light {row['light']}/{row['light_limit']}; "
                              f"compaction projection {len(certified)}")
    print(f"[capacity-preflight] full {budget['full']}/{full_limit}, "
          f"light {budget['light']}/{light_limit} "
          f"(measured {budget.get('measured', 0)}: "
          f"full {budget.get('measured_full', 0)}, "
          f"light {budget.get('measured_light', 0)}; "
          f"assumed {budget.get('assumed', 0)}: "
          f"full {budget.get('assumed_full', 0)}, "
          f"light {budget.get('assumed_light', 0)}; "
          f"unreadable {budget.get('unreadable', 0)}) "
          f"(recorded {budget.get('recorded', 0)}: "
          f"full {budget.get('recorded_full', 0)}, "
          f"light {budget.get('recorded_light', 0)})")
    if budget["full"] > full_limit or budget["light"] > light_limit:
        from modops_compact import budget_compaction_projection
        certified = budget_compaction_projection(ctx, entries)
        budget["proven_compaction"] = certified
        budget["projected_compacted_full"] = budget["full"] - len(certified)
        print(f"[capacity-preflight] read-only verified compactable plugins: "
              f"{len(certified)}; projected full {budget['projected_compacted_full']}/{full_limit}")
        if budget["projected_compacted_full"] > full_limit or budget["light"] + len(certified) > light_limit:
            raise ModopsError(
                f"unsafe go: plugin budget exceeded before installation; "
                f"full {budget['full']}/{full_limit}, light {budget['light']}/{light_limit}; "
                f"verified compaction={len(certified)}")
    remaining = full_limit - budget.get("projected_compacted_full", budget["full"])
    if remaining <= 4:
        print(f"[capacity-preflight] WARNING: only {remaining} reserved full-plugin slot(s) remain; "
              "check future additions and generated outputs")
    return budget


def grow_plan(catalogue, batch, *, ctx=None):
    """Validate an approved batch and return a deterministic catalogue proposal."""
    from modops_sort import CATEGORIES, entry_category
    from modops_size import size_policy, tier_of, assign_tier, tier_budget_table, assign_batch_tiers
    errors = []
    size_settings = size_policy(catalogue)
    try:
        policy_catalogue = load_json(ctx.catalogue) if ctx is not None else catalogue
        policy = plugin_budget_policy(policy_catalogue)
    except ModopsError as exc:
        errors.append(str(exc))
        policy = plugin_budget_policy({})
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("entries"), list):
        errors.append("invalid catalogue: entries must be a list")
        existing = []
    else:
        existing = catalogue["entries"]
    if not isinstance(batch, dict) or not isinstance(batch.get("entries"), list) or not batch["entries"]:
        errors.append("candidate batch must contain entries")
        batch = {"entries": []}
    names, pairs, additions, untranslated = {}, {}, [], []
    owners = {}

    def validate_row(row, label, candidate):
        name = row.get("name")
        try:
            simple_name(name)
        except ModopsError as exc:
            errors.append(f"{label}: {exc}")
            name = None
        if name:
            key = name.casefold()
            if key in names:
                errors.append(f"{label}: duplicate mod name: {name}")
            else:
                names[key] = row
        if candidate and row.get("kind") not in ("nexus", "github"):
            errors.append(f"{label}: candidate kind must be nexus or github")
        if row.get("kind") == "nexus":
            modid, fileid = row.get("modid"), row.get("fileid")
            valid = type(modid) is int and modid > 0 and type(fileid) is int and fileid > 0
            if candidate and not valid:
                errors.append(f"{label}: exact Nexus modid and fileid required")
            if valid:
                pair = (modid, fileid)
                if pair in pairs:
                    if candidate:
                        errors.append(f"{label}: duplicate Nexus modid/fileid {modid}/{fileid}")
                else:
                    pairs[pair] = label
        elif candidate and row.get("kind") == "github":
            for key in ("repo", "tag", "archive"):
                if not isinstance(row.get(key), str) or not row[key]:
                    errors.append(f"{label}: GitHub {key} required")
            if isinstance(row.get("archive"), str) and row["archive"]:
                try:
                    archive_name(row["archive"])
                except ModopsError as exc:
                    errors.append(f"{label}: {exc}")
        for key in ("plugins", "requires", "patch_for", "dependencies"):
            value = row.get(key, [])
            if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
                errors.append(f"{label}: {key} must be a list of names")
                row[key] = [v for v in value if isinstance(v, str) and v] if isinstance(value, list) else []
        if candidate and row.get("light") is not None and type(row["light"]) is not bool:
            errors.append(f"{label}: light must be true, false or null")
        seen_plugins = set()
        for plugin in row.get("plugins", []):
            try:
                simple_name(plugin)
                if Path(plugin).suffix.casefold() not in (".esp", ".esm", ".esl"):
                    raise ModopsError(f"invalid plugin name {plugin}")
            except ModopsError as exc:
                errors.append(f"{label}: {exc}")
                continue
            key = plugin.casefold()
            if key in seen_plugins:
                errors.append(f"{label}: duplicate plugin {plugin}")
            else:
                owners.setdefault(key, []).append((row, label, candidate, plugin))
                seen_plugins.add(key)
        try:
            category = entry_category(row)
            if candidate:
                row["category"] = category
        except ValueError as exc:
            errors.append(f"{label}: {exc}")
        if not candidate:
            try:
                int(row.get("priority", 0))
            except (TypeError, ValueError, OverflowError):
                errors.append(f"{label}: invalid priority")

    # Work only on copies: invalid input must never be normalized in place.
    clean_existing = []
    for index, raw in enumerate(existing, 1):
        if not isinstance(raw, dict):
            errors.append(f"catalogue entry {index}: entry must be an object")
            continue
        row = dict(raw)
        clean_existing.append(row)
        validate_row(row, f"catalogue entry {index} ({row.get('name', '?')})", False)
    existing = clean_existing
    for original in existing:
        try:
            tier_of(original, size_settings)
        except ModopsError as exc:
            errors.append(str(exc))
    planned_tiers = {}
    if not errors:
        try:
            planned_tiers = assign_batch_tiers(
                existing, batch, size_settings,
                baseline=catalogue.get("stability_baseline", []), reporter=print)
        except ModopsError as exc:
            errors.append(str(exc))

    def add(row, label):
        validate_row(row, label, True)
        row["enabled"] = True
        row.setdefault("archive", "")
        row.setdefault("plugins", [])
        row.setdefault("requires", [])
        additions.append(row)

    for index, raw in enumerate(batch["entries"], 1):
        if not isinstance(raw, dict):
            errors.append(f"candidate entry {index}: entry must be an object")
            continue
        row = dict(raw)
        from modops_compact import prefer_pluginless_variant
        row, pluginless = prefer_pluginless_variant(row)
        if pluginless:
            print(f"[grow] pluginless variant chosen: {row.get('name')} "
                  f"(file ID {row['fileid']})")
        label = f"candidate entry {index} ({row.get('name', '?')})"
        row.setdefault("category", batch.get("category"))
        try:
            if index - 1 in planned_tiers:
                row["tier"] = planned_tiers[index - 1]
            else:
                row["tier"] = assign_tier(existing, additions, row, batch, size_settings)
        except ModopsError as exc:
            errors.append(str(exc))
        if row["category"] is None:
            errors.append(f"{label}: category required")
        for field in ("version", "file_name", "file_version", "runtime_evidence", "why"):
            if not isinstance(row.get(field), str):
                errors.append(f"{label}: {field} must be a string")
        if any(field not in row for field in ("light", "plugins", "requires", "cht")):
            errors.append(f"{label}: missing PLAN fields")
        cht, fileid = row.get("cht"), row.get("cht_fileid")
        valid_cht = cht is None or (type(cht) is int and cht > 0)
        valid_fileid = fileid is None or (cht is not None and type(fileid) is int and fileid > 0)
        if not valid_cht:
            errors.append(f"{label}: cht must be a modid or null")
        if not valid_fileid:
            errors.append(f"{label}: invalid cht_fileid")
        add(row, label)
        if valid_cht and valid_fileid and cht is not None and isinstance(row.get("name"), str):
            if fileid is None:
                untranslated.append((row["name"], cht))
            else:
                add({"name": row["name"] + " - Traditional Chinese",
                     "kind": "nexus", "modid": cht, "fileid": fileid,
                     "version": "", "file_version": "", "file_name": "",
                     "category": "Translation", "plugins": [], "light": None,
                     "requires": [row["name"]], "dependencies": [row["name"]],
                     "archive": ""}, label + " translation")

    # Each pair involving a new owner needs an explicit patch relationship.
    # The patch's ordering dependency then places it above its target.
    for group in owners.values():
        for i, (left, left_label, left_new, plugin) in enumerate(group):
            for right, right_label, right_new, _ in group[i + 1:]:
                if not (left_new or right_new):
                    continue
                left_refs = {v.casefold() for v in left.get("patch_for", [])}
                right_refs = {v.casefold() for v in right.get("patch_for", [])}
                left_name, right_name = left.get("name"), right.get("name")
                left_patches = left_new and isinstance(right_name, str) and right_name.casefold() in left_refs
                right_patches = right_new and isinstance(left_name, str) and left_name.casefold() in right_refs
                if not (left_patches or right_patches):
                    errors.append(f"duplicate plugin {plugin}: {left_label} and {right_label} "
                                  "need a patch_for relationship")

    for row in additions:
        label = str(row.get("name", "candidate"))
        for key in ("requires", "patch_for", "dependencies"):
            refs = row.get(key, [])
            for ref in refs:
                if ref.casefold() not in names:
                    errors.append(f"{label}: missing {key} target {ref}")
            row[key] = [names[ref.casefold()]["name"] if ref.casefold() in names else ref
                        for ref in refs]
        refs = row.get("requires", []) + row.get("patch_for", [])
        if refs:
            row["dependencies"] = list(dict.fromkeys(row.get("dependencies", []) + refs))

    # Detect cycles even when unrelated rows or references are invalid.
    graph = {}
    for row in additions:
        name = row.get("name")
        if isinstance(name, str) and name:
            graph.setdefault(name.casefold(), set()).update(
                ref.casefold() for key in ("requires", "patch_for", "dependencies")
                for ref in row.get(key, []))
    pending = {name: refs & graph.keys() for name, refs in graph.items()}
    while pending:
        ready = {name for name, refs in pending.items() if not refs}
        if not ready:
            errors.append("cyclic dependencies or dependents: " + ", ".join(sorted(pending)))
            break
        pending = {name: refs - ready for name, refs in pending.items() if name not in ready}
    budget = None
    if errors:
        # Count only usable plugin names when malformed rows prevent a complete
        # proposal. Preserve the normal runtime/profile selection when possible.
        try:
            selected = read_catalogue(ctx) if ctx is not None else existing
            partial_rows = []
            for row in selected + additions:
                if not isinstance(row, dict):
                    continue
                plugins = row.get("plugins", [])
                if not isinstance(plugins, list):
                    plugins = []
                partial_rows.append(dict(row, plugins=[p for p in plugins
                                                       if isinstance(p, str) and p]))
            budget = plugin_budget(partial_rows, ctx)
        except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
    else:
        budget = plugin_budget((read_catalogue(ctx) if ctx is not None else existing) + additions, ctx)
    if budget is not None:
        full, light = budget["full"], budget["light"]
        full_limit = policy["hard_full"] - policy["reserve_full"]
        light_limit = policy["light"]
        if full > full_limit or light > light_limit:
            qualifier = " (partial invalid input)" if errors else ""
            errors.append(f"plugin budget exceeded{qualifier}: full {full}/{full_limit}, light {light}/{light_limit} "
                          f"(soft full {policy['soft_full']}, hard full {policy['hard_full']}, "
                          f"reserve {policy['reserve_full']}; measured {budget['measured']}, "
                          f"assumed {budget['assumed']}, unreadable {budget['unreadable']}); "
                          f"safe ESL candidates {budget['safe_esl_candidates']}, "
                          f"projected full {budget['projected_full']}/{full_limit}, "
                          f"light {budget['projected_light']}/{light_limit} (not applied)")
    if errors:
        raise ModopsError("grow validation failed:\n- " + "\n- ".join(errors))

    # Existing relative priority is immutable; category bands only place additions.
    ordered = sorted(existing, key=lambda e: (int(e.get("priority", 0)), e["name"].casefold()))
    def targets(row):
        return list(dict.fromkeys(
            ref for key in ("requires", "patch_for", "dependencies")
            for ref in row.get(key, [])))

    anchored = [e for e in additions if targets(e)]
    regular = [e for e in additions if not targets(e)]
    regular.sort(key=lambda e: (-CATEGORIES.index(e["category"]), e["name"].casefold()))
    existing_names = {e["name"].casefold() for e in existing}
    for row in regular:
        category = row["category"]
        matching = [i for i, e in enumerate(ordered)
                    if e["name"].casefold() in existing_names and entry_category(e) == category]
        if matching:
            position = matching[0]
        else:
            rank = CATEGORIES.index(category)
            position = next((i for i, e in enumerate(ordered)
                             if CATEGORIES.index(entry_category(e)) < rank), len(ordered))
        ordered.insert(position, row)
    while anchored:
        progressed = False
        for row in anchored[:]:
            refs = targets(row)
            positions = {e["name"].casefold(): index for index, e in enumerate(ordered)}
            if all(name.casefold() in positions for name in refs):
                ordered.insert(min(positions[name.casefold()] for name in refs), row)
                anchored.remove(row)
                progressed = True
        if not progressed:
            raise ModopsError("cyclic or missing patch/translation dependencies")
    result = dict(catalogue)
    result["entries"] = [dict(row, priority=i) for i, row in enumerate(ordered)]
    tier_table = tier_budget_table(result, ctx=ctx, reporter=print)
    overflow = next((row for row in tier_table if row["over"]), None)
    if overflow:
        raise ModopsError(f"grow size {overflow['size']} plugin budget exceeded: "
                          f"full {overflow['full']}/{overflow['full_limit']}, "
                          f"light {overflow['light']}/{overflow['light_limit']}")
    return result, additions, untranslated, budget


def run_grow(args):
    path = Path(args.catalog)
    catalogue = load_json(path)
    batch = load_json(Path(args.add))
    from modops_sort import entry_category
    try:
        policy = plugin_budget_policy(catalogue)
    except ModopsError:
        policy = plugin_budget_policy({})
    ctx = Context(args)
    try:
        result, additions, untranslated, budget = grow_plan(catalogue, batch, ctx=ctx)
    except ModopsError:
        rows = []
        for source in (catalogue, batch):
            if isinstance(source, dict) and isinstance(source.get("entries"), list):
                rows.extend(row for row in source["entries"] if isinstance(row, dict))
        counts = {}
        for row in rows:
            try:
                category = entry_category(row)
            except ValueError:
                continue
            counts[category] = counts.get(category, 0) + 1
        print("[grow] Partial category counts (valid object entries): " +
              (", ".join(f"{name}: {count}" for name, count in sorted(counts.items())) or "none"))
        usable = [row for row in rows if isinstance(row.get("plugins", []), list)
                  and all(isinstance(p, str) and p for p in row.get("plugins", []))]
        try:
            partial = plugin_budget(usable, ctx)
        except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError):
            print("[grow] Plugin budget unavailable for invalid input")
        else:
            print("[grow] Partial plugin budget (unvalidated catalogue and candidates; not a proposal):")
            print_plugin_budget("grow", partial, policy)
        if args.dry_run:
            print("[grow] dry-run: nothing written")
        raise
    print(f"[grow] +{len(additions)} entries")
    counts = {}
    for entry in additions:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    print("[grow] Added categories: " +
          ", ".join(f"{name}: {count}" for name, count in sorted(counts.items())))
    print_plugin_budget("grow", budget, policy)
    for entry in additions:
        print(f"+ {entry['name']} [{entry['category']}]")
    for name, modid in untranslated:
        print(f"[grow] translation file ID needed: {name} (Nexus mod {modid})")
    print("[grow] priorities normalized; existing mod order preserved")
    if args.dry_run:
        print("[grow] dry-run: nothing written")
        return 0
    backup = path.with_name(path.name + ".backup-" + now() + "-" + os.urandom(3).hex())
    shutil.copy2(path, backup)
    write_catalogue(path, result)
    print(f"[grow] catalogue updated; backup: {backup}")
    return 0


TEXTURE_TIERS = ("1K", "2K", "4K")


def texture_tier(hardware, scale, override=None):
    """Choose only from observed total VRAM and display facts."""
    if override:
        return override
    vram = hardware.get("vram_bytes")
    if vram is None:
        return None
    policy = scale.get("texture_tiers", {})
    if not isinstance(policy, dict):
        raise ModopsError("scale.texture_tiers must be an object")
    four = policy.get("4K", {})
    two = policy.get("2K", {})
    if not isinstance(four, dict) or not isinstance(two, dict):
        raise ModopsError("texture tier thresholds must be objects")
    four_vram = four.get("min_vram_gib", 20)
    four_height = four.get("min_display_height", 2160)
    two_vram = two.get("min_vram_gib", 10)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
           for v in (four_vram, four_height, two_vram)):
        raise ModopsError("texture tier thresholds must be nonnegative numbers")
    height = hardware.get("display_height")
    if vram >= four_vram * 2**30 and height is not None and height >= four_height:
        return "4K"
    if vram >= two_vram * 2**30:
        return "2K"
    return "1K"


def texture_variants(entries, tier):
    """Plan exact IDs with a lower-or-equal fallback; never choose a higher tier."""
    changes, unavailable = [], []
    if tier is None:
        return changes, unavailable
    allowed = TEXTURE_TIERS[:TEXTURE_TIERS.index(tier) + 1]
    for entry in entries:
        variants = entry.get("variants") or {}
        if not variants:
            continue
        if not isinstance(variants, dict):
            raise ModopsError(f"{entry['name']}: variants must be an object")
        normalized = {str(key).upper(): value for key, value in variants.items()}
        choice = next((name for name in reversed(allowed) if name in normalized), None)
        if choice is None:
            unavailable.append(entry["name"])
            continue
        value = normalized[choice]
        variant = value if isinstance(value, dict) else {"fileid": value}
        fileid = variant.get("fileid")
        if type(fileid) is not int or fileid <= 0:
            raise ModopsError(f"{entry['name']}: invalid {choice} variant fileid")
        if fileid != entry.get("fileid"):
            metadata = {key: variant[key] for key in ("file_name", "file_version", "version", "archive")
                        if isinstance(variant.get(key), str) and variant[key]}
            changes.append({"name": entry["name"], "current_fileid": entry.get("fileid"),
                            "planned_fileid": fileid, "variant_tier": choice,
                            "metadata": metadata})
    return changes, unavailable


KEEP_INSTALLED = "KEEP_INSTALLED"


def _variant_fileid(value):
    return value.get("fileid") if isinstance(value, dict) else value


def _variant_rank(variants, fileid):
    """Tier index of a fileid inside a variants map, or None when unranked."""
    for key, value in (variants or {}).items():
        if _variant_fileid(value) == fileid:
            key = str(key).upper()
            return TEXTURE_TIERS.index(key) if key in TEXTURE_TIERS else None
    return None


def _receipt_fileid(ctx, entry):
    """Installed fileid: ModOps receipt, else meta.ini [General] fileid, else None."""
    mo2 = getattr(ctx, "mo2", None)
    folder = mo2 / "mods" / entry["name"] if mo2 is not None else None
    if folder is None or not folder.is_dir():
        return None, False
    value = installed_meta(ctx, entry).get("fileid")
    if value is None:
        try:
            text = (folder / "meta.ini").read_text(encoding="utf-8", errors="replace")
            found = re.search(r"(?mi)^fileid\s*=\s*(\d+)\s*$", text)
            value = found.group(1) if found else None
        except OSError:
            value = None
    try:
        return (int(value) if value is not None else None), True
    except (TypeError, ValueError):
        return None, True


def apply_texture_variants(ctx, entries):
    """Set each variant entry's fileid and metadata in memory, as plan --apply would.

    An installed entry whose receipt holds a lower variant keeps it until the higher
    archive is already present and MD5-verified; the higher file is then only listed
    as an optional upgrade. go never waits on it. A cold install takes the tier.
    """
    tier = getattr(ctx, "_texture_tier", None)
    with_variants = [e for e in entries if e.get("variants")]
    forced, _ = texture_variants([dict(e, fileid=-1) for e in with_variants], tier)
    planned = {row["name"].casefold(): row for row in forced}
    originals = {e.get("name", "").casefold(): e for e in entries}
    decided = getattr(ctx, "_texture_decided", None)
    if decided is None:
        decided = ctx._texture_decided = {}
    stale = set(getattr(ctx, "_texture_stale", ()))
    optional = {o["name"]: o for o in getattr(ctx, "_texture_optional", ())}
    candidates = []
    for key, change in planned.items():
        entry = originals[key]
        if key in decided:
            continue
        variants = entry.get("variants") or {}
        wanted = change["planned_fileid"]
        if entry.get("fileid") not in {_variant_fileid(v) for v in variants.values()}:
            stale.add(entry["name"])
            decided[key] = None  # stale variant map: leave the entry unchanged
            continue
        receipt, installed = _receipt_fileid(ctx, entry)
        rank_receipt = _variant_rank(variants, receipt) if receipt is not None else None
        rank_wanted = _variant_rank(variants, wanted)
        if (installed and entry.get("kind") == "nexus" and rank_wanted is not None
                and receipt != wanted):
            if rank_receipt is not None and rank_receipt < rank_wanted:
                candidates.append((entry, change, receipt))
                continue
            if receipt is None or receipt not in {_variant_fileid(v) for v in variants.values()}:
                # Installed without any fileid evidence: below the tier, keep as is.
                candidates.append((entry, change, KEEP_INSTALLED))
                continue
        decided[key] = wanted
    if candidates:
        present = set()
        saved_md5 = getattr(ctx, "verified_nexus_md5", None)
        try:
            probe = [dict(e, fileid=c["planned_fileid"]) for e, c, _ in candidates]
            present = set(resolve_nexus(ctx, probe, wait_seconds=0, inventory_only=True,
                                        write_page=False))
        except Exception as exc:  # never block or fail go for an optional upgrade
            print("[plan] optional texture upgrade check unavailable: " + type(exc).__name__)
        finally:
            if saved_md5 is not None:
                ctx.verified_nexus_md5 = saved_md5
        for entry, change, receipt in candidates:
            key = entry["name"].casefold()
            if entry["name"] in present:
                decided[key] = change["planned_fileid"]
            else:
                decided[key] = receipt
                optional[entry["name"]] = {
                    "name": entry["name"], "modid": entry.get("modid"),
                    "fileid": change["planned_fileid"],
                    "archive": change["metadata"].get("archive", "")}
    ctx._texture_stale = sorted(stale)
    ctx._texture_optional = sorted(optional.values(), key=lambda o: o["name"].casefold())
    choices = ctx.rules.get("fomod_choices", {}) if isinstance(ctx.rules, dict) else {}
    changes = []
    for key, change in planned.items():
        target = decided.get(key)
        row = originals[key]
        if target == KEEP_INSTALLED:
            row.pop("reinstall", None)  # the installed lower file needs no reinstall
            continue
        if target is None:
            continue
        if target != change["planned_fileid"]:
            row.pop("reinstall", None)  # kept at the installed lower variant
        if target == row.get("fileid"):
            continue
        if target == change["planned_fileid"]:
            metadata = change["metadata"]
        else:
            variant = next(({"fileid": target, **v} if isinstance(v, dict) else {"fileid": v}
                            for v in row["variants"].values() if _variant_fileid(v) == target), {})
            metadata = {k: variant[k] for k in ("file_name", "file_version", "version", "archive")
                        if isinstance(variant.get(k), str) and variant[k]}
        old = row.get("fileid")
        changes.append({"name": row["name"], "current_fileid": old, "planned_fileid": target})
        row["fileid"] = target
        for field in ("file_name", "file_version", "version", "archive"):
            row[field] = metadata.get(field, "")
        row.pop("archive_size_bytes", None)
        old_pin = row.get("fomod_choice_fileid", old)
        if (isinstance(choices, dict) and type(old_pin) is int
                and f"{row.get('modid')}:{old_pin}" in choices):
            row["fomod_choice_fileid"] = old_pin
    unavailable = [e["name"] for e in with_variants if e["name"].casefold() not in planned]
    return changes, unavailable


def go_texture_tier(ctx, entries):
    """Pick the hardware texture tier for go; unknown hardware or any error changes nothing."""
    try:
        return _go_texture_tier(ctx, entries)
    except Exception as exc:  # texture choice must never fail go
        ctx._texture_tier = None
        print("[plan] texture tier unavailable (" + type(exc).__name__ + "); no automatic changes")
        return None


def _go_texture_tier(ctx, entries):
    from modops_stability import planning_hardware
    hardware = planning_hardware(ctx)
    scale = load_json(ctx.catalogue).get("scale", {})
    tier = texture_tier(hardware, scale)
    ctx._texture_tier = tier
    if tier is None:
        line = "[plan] texture tier unknown (no automatic changes)"
        changes, unavailable, stale = [], [], []
    else:
        changes, unavailable = apply_texture_variants(ctx, entries)
        stale = list(getattr(ctx, "_texture_stale", ()))
        with_variants = sum(1 for e in entries if e.get("variants"))
        gib = round(hardware["vram_bytes"] / 2**30)
        height = hardware.get("display_height")
        line = (f"[plan] texture tier {tier} (VRAM {gib} GiB, "
                f"{'unknown' if height is None else str(height) + 'p'}): "
                f"{with_variants - len(unavailable)} entries use {tier} or lower variants "
                f"({len(changes)} changed), {len(unavailable)} unavailable, "
                f"{len(stale)} stale_variant_map, "
                f"{len(getattr(ctx, '_texture_optional', ()))} optional upgrades")
    print(line)
    report = getattr(ctx, "_go_report", None)
    if isinstance(report, dict):
        report["texture_tier"] = {"tier": tier, "changed": [c["name"] for c in changes],
                                  "unavailable": list(unavailable),
                                  "stale_variant_map": stale,
                                  "optional_upgrades": list(getattr(ctx, "_texture_optional", ()))}
    return tier


def run_plan(args):
    from modops_stability import disk_preflight, planning_hardware

    from modops_size import sizes_json, selected_size, tier_budget_table
    if getattr(args, "sizes_json", False):
        # Machine-readable, no profile or MO2 access.
        data = load_json(Path(args.catalog))
        print(json.dumps(sizes_json(data, getattr(args, "size", None)),
                         ensure_ascii=False, separators=(",", ":")))
        return 0
    if getattr(args, "static_audit", False):
        # Read-only: the live MO2 instance is evidence only; output goes to --output.
        from modops_audit import static_audit, print_summary
        report = static_audit(Context(args))
        print_summary(report)
        if args.output:
            write_json(Path(args.output), report)
            print(f"[audit] Report: {args.output}")
        return 0 if report["result"] in ("PASS", "UNVERIFIED") else 1
    ctx = Context(args)
    catalogue = load_json(ctx.catalogue)
    entries = read_catalogue(ctx)
    hardware = planning_hardware(ctx)
    scale = catalogue.get("scale", {})
    policy = plugin_budget_policy(catalogue)
    tier = texture_tier(hardware, scale, args.tier)
    changes, unavailable = texture_variants(entries, tier)
    changes_by_name = {row["name"].casefold(): row for row in changes}
    # Old archive sizes do not establish the size of a different variant.
    disk_entries = []
    installed_replacements = 0
    for entry in entries:
        row = dict(entry)
        if row["name"].casefold() in changes_by_name:
            row.pop("archive_size_bytes", None)
            if (ctx.mo2 / "mods" / row["name"]).is_dir():
                installed_replacements += 1
        disk_entries.append(row)
    disk = disk_preflight(ctx, disk_entries)
    disk["unknown_variant_replacements"] = installed_replacements
    budget = plugin_budget(entries, ctx)
    report = {"schema": "modops.plan.v1", "hardware": hardware, "tier": tier,
              "tier_override": args.tier, "changes": changes, "unavailable": unavailable,
              "plugin_budget": {**budget, **policy,
                                "full_limit": policy["hard_full"] - policy["reserve_full"],
                                "light_limit": policy["light"]},
              "disk_preflight": disk}
    def shown(value):
        return "unknown" if value is None else str(value)
    print(f"[plan] CPU: {shown(hardware['cpu_name'])}; physical cores: {shown(hardware['cpu_cores'])}")
    print(f"[plan] RAM total: {shown(hardware['ram_bytes'])} bytes")
    print(f"[plan] GPU: {shown(hardware['gpu_name'])}; VRAM total: {shown(hardware['vram_bytes'])} bytes")
    print(f"[plan] Display: {shown(hardware['display_width'])} x {shown(hardware['display_height'])}, "
          f"{shown(hardware['refresh_hz'])} Hz")
    print(f"[plan] Texture tier: {tier or 'unknown (no automatic changes)'}"
          + (" (override)" if args.tier else ""))
    for row in changes:
        print(f"[plan] {row['name']}: fileid {row['current_fileid']} -> "
              f"{row['planned_fileid']} ({row['variant_tier']})")
    for name in unavailable:
        print(f"[plan] {name}: no variant at or below {tier}; unchanged")
    print_plugin_budget("plan", budget, policy)
    tier_budget_table(catalogue, ctx=ctx, reporter=print)
    print(f"[plan] Disk known minimum: {disk['required_free_bytes_at_2_5x']} bytes; "
          f"free: {shown(disk['free_bytes'])} bytes; unknown archives: {disk['unknown_archives']}; "
          f"unknown installed variant replacements: {installed_replacements}")
    if disk["warnings"]:
        print("[plan] Disk warnings: " + "; ".join(disk["warnings"]))
    output = Path(args.output) if args.output else ctx.profile_dir / "modops-plan.json"
    if output.resolve() == ctx.catalogue.resolve():
        raise ModopsError("plan output must not overwrite the catalogue")
    if args.apply and changes:
        updated = dict(catalogue)
        updated["entries"] = []
        for entry in catalogue["entries"]:
            row = dict(entry)
            change = changes_by_name.get(row.get("name", "").casefold())
            if change:
                row["fileid"] = change["planned_fileid"]
                # The previous archive filename and version belong to the old file ID.
                for field in ("file_name", "file_version", "version", "archive"):
                    row[field] = change["metadata"].get(field, "")
                row.pop("archive_size_bytes", None)
                old_pin = row.get("fomod_choice_fileid", change["current_fileid"])
                choices = ctx.rules.get("fomod_choices", {})
                if (isinstance(choices, dict) and type(old_pin) is int
                        and f"{row.get('modid')}:{old_pin}" in choices):
                    row["fomod_choice_fileid"] = old_pin
            updated["entries"].append(row)
        backup = ctx.catalogue.with_name(ctx.catalogue.name + ".backup-" + now() + "-" + os.urandom(3).hex())
        shutil.copy2(ctx.catalogue, backup)
        write_catalogue(ctx.catalogue, updated)
        print(f"[plan] Catalogue updated atomically; backup: {backup}")
    elif args.apply:
        print("[plan] Catalogue unchanged")
    write_json(output, report)
    print(f"[plan] Report: {output}")
    return 0


def run_requirements_dry_run(args, *, adapter=None):
    """Live-metadata audit preview; only its requirements cache may be saved."""
    if not getattr(args, "dry_run", False):
        raise ModopsError("requirements command requires --dry-run")
    from modops_requirements import (
        audit as requirements_audit, deactivate_waiting_parents)
    ctx = Context(args)
    entries, report = requirements_audit(
        ctx, adapter=adapter, persist=False, cache_only=True,
        full=bool(getattr(args, "full", False)))
    print("[requirements] DRY-RUN: catalogue/profile unchanged; cache only" +
          (" (full coverage until quota)" if getattr(args, "full", False) else ""))
    for item in report["auto_added"]:
        print("[requirements] would add " + item["name"] +
              " for " + item["required_by"])
    classes = {"keep": 0, "hold": 0, "skip": 0, "warn": 0,
               "add": len(report["auto_added"])}
    for item in report["parents"]:
        state, action, name = item["state"], item.get("action"), item["name"]
        if state == "BLOCKED":
            classes["skip"] += 1
            reasons = item.get("blocking") or [
                r.get("reason") for r in item.get("requirements", ())
                if r.get("state") == "UNRESOLVABLE"]
            print("[requirements] would skip (blocked: " +
                  (str(reasons[0]) if reasons else "unverified dependency") +
                  ") " + name)
        elif action == "KEEP_LAST_GOOD":
            classes["keep"] += 1
            print("[requirements] would keep (metadata unavailable) " + name)
        elif state == "REVIEW":
            classes["warn"] += 1
            first = next((r.get("reason") for r in item.get("requirements", ())
                          if r.get("state") == "REVIEW"), "unverified metadata")
            print("[requirements] would warn " + name + " (" + str(first) + ")")
        elif action == "SKIP_THIS_RUN":
            classes["hold"] += 1
            print("[requirements] would hold " + name +
                  " (" + state + ")")
    mapping = {"keep": "keep_last_good", "hold": "unverified_this_run",
               "skip": "blocked", "warn": "warned", "add": "auto_added"}
    for kind, field in mapping.items():
        if classes[kind] != report["summary"].get(field, classes[kind]):
            raise ModopsError("requirements dry-run class/summary mismatch: " + field)
    print("[requirements] dry-run classes: would keep " +
          str(classes["keep"]) + ", would hold " +
          str(classes["hold"]) + ", would skip " + str(classes["skip"]) +
          ", would warn " + str(classes["warn"]) + ", would add " +
          str(classes["add"]))
    try:
        names = deactivate_waiting_parents(ctx, entries, dry_run=True)
    except ModopsError as exc:
        print("[requirements] would refuse deactivation: " + str(exc))
    else:
        for name in names:
            print("[requirements] would deactivate " + name)
    print("[requirements] DRY-RUN summary: " +
          ", ".join(k + "=" + str(v)
                    for k, v in sorted(report["summary"].items())))
    return 0


def run_models_command(args):
    """Model discovery and optional one tiny test for each *free* safe backend."""
    import modops_models as models
    profile = Path(args.profile_dir) if args.profile_dir else None
    if args.agy_canary:
        result = models.agy_isolation_canary(profile)
        print("[models-canary] recorded for profile_dir=" +
              (str(profile) if profile is not None else "<default cache>") +
              "; go reads this record from the MO2 profile_dir; " +
              "use --profile-dir <MO2 profile path> for go")
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0 if result.get("status") == "PASS" else 1
    listing = models.detect(profile_dir=profile)
    if not args.test:
        if args.json:
            print(json.dumps(listing, ensure_ascii=False, indent=2))
        else:
            models._table(listing)
        return 0
    statuses = []
    for entry in listing.get("backends", []):
        if entry["status"] != "AVAILABLE":
            continue
        name = entry["name"]
        # No arbitrary configured commands or metered API provider can be
        # tested implicitly. A user may test those outside the toolkit.
        if name not in ("claude-cli", "agy", "omp", "systemone"):
            continue
        if name == "omp":
            eligible = [r for r in entry["models"]
                        if r.get("status") == "AVAILABLE" and
                        (r.get("provider") == "openai-codex" or
                         r.get("provider", "").endswith("-local"))]
            if not eligible:
                continue
            model = eligible[0]["id"]
        elif name == "agy":
            if not entry["models"]:
                continue
            model = entry["models"][0]
        elif name == "systemone":
            model = models.SYSTEMONE_MODEL
        else:
            model = next(
                (item.get("model") for item in listing.get("jobs", {}).get(
                    "translate", ()) if item.get("backend") == "claude-cli"
                 and item.get("model")),
                "claude-sonnet-5-5")
        job = "choice" if name == "systemone" else "translate"
        result = models.run(
            job, '{"ok":true}', backend=name, model=model, listing=listing,
            profile_dir=profile, timeout=15)
        statuses.append({"backend": name, "model": model,
                         "status": result["status"], "seconds": result.get("seconds"),
                         "reason": result.get("error")})
    if args.json:
        print(json.dumps({"tests": statuses}, ensure_ascii=False, indent=2))
    else:
        for row in statuses:
            print("[models-test] " + row["backend"] + ": " + row["status"] +
                  " (" + str(row["reason"] or "OK") + ")")
        if not statuses:
            print("[models-test] No verified free backend is available")
    return 0 if all(row["status"] == "OK" for row in statuses) else 1


@contextlib.contextmanager
def _translate_profile_lock(ctx):
    """Use go's exact kernel-held byte lock; never wait or reclaim by PID."""
    lock, _info = _go_lock_paths(ctx)
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT |
                 getattr(os, "O_BINARY", 0), 0o600)
    held = False
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
        except OSError:
            yield False
        else:
            yield True
    finally:
        try:
            if held:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def run_translate_model_command(args):
    """Explicit locked model job, offline queue export or verified answer import."""
    from modops_model_translate import (
        translate_profile, export_translation_queue, import_translation_answers)
    if args.model_run and not 1 <= args.minutes <= 1440:
        raise ModopsError("translate --minutes must be 1..1440")
    ctx = Context(args)
    if not ctx.profile_dir.is_dir():
        raise ModopsError("model translation requires an existing MO2 profile")
    with _translate_profile_lock(ctx) as acquired:
        if not acquired:
            print("[models-translate] OFF: PROFILE_BUSY (go or another "
                  "translation job holds the profile lock)")
            return 1
        if args.export_queue is not None:
            export_translation_queue(ctx, args.export_queue)
            return 0
        if args.import_answers is not None:
            result = import_translation_answers(ctx, args.import_answers)
            return 0 if result["status"] == "COMPLETE" else 1
        result = translate_profile(ctx, max_batches=100000,
                                   wall_budget=args.minutes * 60,
                                   progress_every=10)
        print("[models-translate] standalone: " + result["status"] +
              ", remaining=" + str(result.get("remaining_strings", "?")) +
              ", calls=" + str(result.get("calls", 0)))
        return 1 if result["status"] == "OFF" else 0


def run_plugin_light_command(args):
    """Inspect installed catalogue plugins without writing unless --write is explicit."""
    from modops_stability import plugin_light_inventory, plugin_light_path
    ctx = Context(args)
    catalogue = load_json(ctx.catalogue)
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("entries"), list):
        raise ModopsError("plugin-light requires a catalogue entries list")
    if any(not isinstance(row, dict) for row in catalogue["entries"]):
        raise ModopsError("plugin-light catalogue contains a non-object entry")
    entries = [row for row in catalogue["entries"] if row.get("enabled", True)]
    table, counts = plugin_light_inventory(ctx, entries)
    print(f"[plugin-light] light {counts['light']}, full {counts['full']}, "
          f"not found {counts['not_found']}, unreadable {counts['unreadable']}, "
          f"left out {counts['left_out']}")
    if args.write:
        target = plugin_light_path()
        write_json(target, table)
        print(f"[plugin-light] wrote {target}")
    return 0


def run_build_pipeline_command(args):
    """Offline BodySlide/Synthesis CLI, read-only probes and guarded root restore."""
    from modops_build_pipeline import build_pipeline_status, deploy_root, restore_root_verified
    if args.verify_live and not args.execute:
        raise ModopsError("--verify-live requires --execute (nonpublishing isolated run)")
    if args.evidence and not (args.verify_live and args.execute):
        raise ModopsError("--evidence requires --execute --verify-live")
    ctx = Context(args)
    if args.root_restore:
        if args.execute or args.root_manifest or args.verify_live:
            raise ModopsError("--root-restore cannot be combined with execution")
        report = restore_root_verified(ctx, Path(args.root_restore))
    elif args.root_manifest:
        if not args.execute or args.verify_live:
            raise ModopsError("--root-manifest needs --execute and forbids --verify-live")
        spec = load_json(Path(args.root_manifest))
        if (spec.get("schema") != "modops.root-deployment-spec.v1"
                or not isinstance(spec.get("files"), dict)):
            raise ModopsError("root deployment manifest is missing a file map")
        report = deploy_root(ctx, spec["files"])
    else:
        if args.config:
            path = Path(args.config)
            config = load_json(path) if path.is_file() else {}
            if config and config.get("schema") != "modops.build-pipeline.config.v1":
                raise ModopsError("unrecognized build-pipeline config schema")
        else:
            # Default: the catalogue's build_pipeline, the same spec go uses.
            spec = load_json(ctx.catalogue).get("build_pipeline", {}) if ctx.catalogue.is_file() else {}
            config = dict(spec, schema="modops.build-pipeline.config.v1") if isinstance(spec, dict) and spec else {}
        report = build_pipeline_status(ctx, config, execute=args.execute,
                                       publish=not args.verify_live,
                                       evidence_path=args.evidence)
        raw = load_json(ctx.catalogue)
        synthesis = raw.get("synthesis", {})
        if args.execute and not args.verify_live and _synthesis_configured(synthesis):
            entries = read_catalogue(ctx)
            _, result = apply_synthesis(ctx, entries, synthesis)
            report["synthesis"] = result
        if args.strict:
            checks = (report["root"]["status"] == "PRESENT_ON_DISK",
                      report["engine_fixes"]["status"] == "ENABLED_8192_EXPECTED",
                      report["address_library"]["status"] == "PRESENT",
                      report["bodyslide"].get("mesh_count", 0) > 0,
                      report["synthesis"].get("status") in ("GENERATED", "CURRENT"))
            if not all(checks):
                print(json.dumps(report, ensure_ascii=False, indent=2))
                raise ModopsError("build-pipeline strict gates incomplete; see stage statuses")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    size_parent = argparse.ArgumentParser(add_help=False)
    from modops_size import parse_size
    size_parent.add_argument("--size", type=parse_size, default=None,
                             help="smoke or modlist size 1000..10000 in 500-mod steps")
    subs = parser.add_subparsers(dest="command", required=True)
    pipeline = subs.add_parser(
        "build-pipeline", help="offline pinned BodySlide/Synthesis, root DLL 0-diff and read-only probes")
    pipeline.add_argument("--profile", default="ModOps-Main")
    pipeline.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    pipeline.add_argument("--config", default=None,
                          help="build-pipeline config JSON; default: the catalogue's build_pipeline")
    for option in ("mo2", "game-root", "ini-dir", "downloads",
                   "download-cache", "backup-dir", "tools-dir"):
        pipeline.add_argument("--" + option)
    pipeline.add_argument("--execute", action="store_true",
                          help="run configured offline CLI generators, never launch game/MO2")
    pipeline.add_argument("--verify-live", action="store_true",
                          help="execute BodySlide in isolation without publishing over owner meshes")
    pipeline.add_argument("--evidence", help="write nonpublishing BodySlide evidence JSON")
    pipeline.add_argument("--root-manifest", help="explicit SHA256-pinned game-root file map")
    pipeline.add_argument("--root-restore", help="restore and prove 0-diff from deployment snapshot")
    pipeline.add_argument("--strict", action="store_true",
                          help="reject missing BodySlide/Synthesis or host prerequisite gates")
    model_cli = subs.add_parser("models", help="safe model catalogue and tiny test")
    model_cli.add_argument("--json", action="store_true")
    model_cli.add_argument("--test", action="store_true")
    model_cli.add_argument("--agy-canary", action="store_true",
                           help="explicit subscription isolation test (not automatic)")
    model_cli.add_argument("--profile-dir",
                           help="owned directory for isolated agy canary evidence")
    translate_cli = subs.add_parser(
        "translate", help="explicit bounded resumable model-assisted CHT job")
    mode = translate_cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model-run", action="store_true")
    mode.add_argument("--export-queue", type=Path, metavar="DIR",
                      help="export queue; synchronizes profile authority/state under go lock, no model call")
    mode.add_argument("--import-answers", type=Path, metavar="DIR",
                      help="validate and import external JSON answers; no model call")
    translate_cli.add_argument("--minutes", type=int, default=60)
    translate_cli.add_argument("--profile", default="ModOps-Main")
    translate_cli.add_argument("--catalog",
                               default=str(ROOT / "config" / "modlist-catalog.json"))
    for option in ("mo2", "game-root", "ini-dir", "downloads",
                   "download-cache", "backup-dir", "tools-dir"):
        translate_cli.add_argument("--" + option)
    click_list = subs.add_parser("owner-click-list",
        help="read-only archive inventory and grouped owner click page for one tier")
    click_list.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    click_list.add_argument("--size", type=int, default=1000)
    click_list.add_argument("--audit", required=True)
    click_list.add_argument("--audit-summary", required=True)
    click_list.add_argument("--audit-csv", required=True)
    click_list.add_argument("--cache-root", action="append", required=True,
                            help="read-only archive location (repeat for all roots)")
    click_list.add_argument("--candidate-map",
                            help="reviewed public Nexus metadata for owner-local sources")
    click_list.add_argument("--mo2", help="MO2 root for read-only catalogue selection")
    click_list.add_argument("--output", required=True)
    click_list.add_argument("--json-output", required=True)
    pin_cache = subs.add_parser("pin-cache",
        help="prove existing 1000-tier archive identities; dry-run unless --write")
    pin_cache.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    pin_cache.add_argument("--cache-root", action="append", required=True,
                           help="read-only archive root; repeat to inspect multiple")
    pin_cache.add_argument("--output", required=True, help="pin evidence JSON outside cache roots")
    pin_cache.add_argument("--progress", help="incremental on-disk scan progress outside caches")
    pin_cache.add_argument("--write", action="store_true",
                           help="atomically pin publisher-proven archives in catalogue")
    plugin_light = subs.add_parser("plugin-light",
                                   help="read installed plugin classes; --write records a bound table")
    plugin_light.add_argument("--write", action="store_true")
    plugin_light.add_argument("--profile", default="ModOps-Main")
    plugin_light.add_argument("--catalog",
                              default=str(ROOT / "config" / "modlist-catalog.json"))
    for option in ("mo2", "game-root", "ini-dir", "downloads",
                   "download-cache", "backup-dir", "tools-dir"):
        plugin_light.add_argument("--" + option)
    stability = {"capacity", "tune", "skse-scan", "loot", "soak",
                 "grass", "baseline", "preflight", "compat"}
    for command in ("go", "update", "conflicts", "xedit-check", "lod", *sorted(stability)):
        sub = subs.add_parser(command, parents=[size_parent])
        sub.add_argument("--profile", required=True)
        sub.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
        sub.add_argument("--mo2")
        sub.add_argument("--game-root")
        sub.add_argument("--ini-dir")
        sub.add_argument("--downloads")
        sub.add_argument("--download-cache")
        sub.add_argument("--backup-dir")
        sub.add_argument("--tools-dir")
        sub.add_argument("--wait-seconds", type=int, default=None,
                         help="manual Nexus wait timeout; default: until every required file arrives")
        if command in ("go", "capacity"):
            sub.add_argument("--compact", action="store_true",
                             help="explicitly allow verified FormID compaction")
            sub.add_argument("--compact-plugin", action="append", default=[],
                             help="exact plugin name exempt from save-file blocker (requires --compact)")
        if command == "go":
            sub.add_argument("--dry-run", action="store_true")
            sub.add_argument("--acquire-only", action="store_true",
                             help="inventory verified archives without installing; exit 3 if missing")
            sub.add_argument("--allow-save-loss", action="store_true",
                             help="acknowledge missing save plugins when downsizing")
            sub.add_argument("--launch-timeout", type=int, default=180)
            sub.add_argument("--qa-save", help="obsolete for go; use standalone soak instead")
            sub.add_argument("--soak-minutes", type=int, default=None,
                             help="obsolete for go; use standalone soak --minutes")
            sub.add_argument("--no-world-qa", action="store_true", help="skip the in-world QA stage")
            sub.add_argument("--l3", action="store_true",
                             help="run the L3 stability pass (8 cells, 60 s flight, 8 reloads) instead of the visual QA")
            save_check_mode = sub.add_mutually_exclusive_group()
            save_check_mode.add_argument("--save-check", action="store_true",
                                         help="opt in to save/reload verification after the Riverwood walk and idle")
            save_check_mode.add_argument("--no-save-check", action="store_true",
                                         help="disable local-settings save_check for this run")
            sub.add_argument("--play", action="store_true", help="leave the game running after the final boot check")
            sub.add_argument("--world-review", action="store_true",
                             help="run the System One live advisor during the in-world QA even when the "
                                  "catalogue world_qa.advisor is off (CPU-heavy, advisory only)")
            sub.add_argument("--no-world-review", action="store_true",
                             help="switch the System One live advisor off (overrides the catalogue and --world-review)")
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
            sub.add_argument("--c1", action="store_true",
                             help="C1 quality ladder: fresh launch per preset, keep the best passing one, FG A/B, readback")
            sub.add_argument("--readback", action="store_true",
                             help="after the game exits: FAIL if any value tune or the MCM presets set was overwritten")
        elif command == "loot":
            sub.add_argument("--no-provision", action="store_true")
        elif command == "soak":
            sub.add_argument("--minutes", type=int, default=6)
            sub.add_argument("--qa-save", help="optional existing disposable profile/saves/*.ess; omitted: coc from main menu")
        elif command == "grass":
            sub.add_argument("--execute", action="store_true")
            sub.add_argument("--runtime", action="store_true",
                             help="NGIO state machine: claim cached .cgid, else bounded real generation, else live-grass fallback")
            sub.add_argument("--worlds", help="with --runtime: ';'-separated worldspace editor IDs to generate")
            sub.add_argument("--budget-minutes", type=int, help="with --runtime: generation budget")
            sub.add_argument("--max-restarts", type=int, help="with --runtime: automatic restart limit")
        elif command == "xedit-check":
            sub.add_argument("--plugin", required=True)
    grow = subs.add_parser("grow", parents=[size_parent])
    grow.add_argument("--add", required=True)
    grow.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    grow.add_argument("--dry-run", action="store_true")
    grow.add_argument("--profile", default="ModOps-Main")
    grow.add_argument("--mo2")
    grow.add_argument("--game-root")
    grow.add_argument("--ini-dir")
    grow.add_argument("--downloads")
    grow.add_argument("--download-cache")
    grow.add_argument("--backup-dir")
    grow.add_argument("--tools-dir")
    plan = subs.add_parser("plan", parents=[size_parent])
    plan.add_argument("--sizes-json", action="store_true",
                      help="print available size tiers without contacting MO2")
    plan.add_argument("--static-audit", action="store_true",
                      help="read-only unattended-install audit: FOMOD rules, slots, masters, first-run prompts")
    plan.add_argument("--profile", default="ModOps-Main")
    plan.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    plan.add_argument("--mo2")
    plan.add_argument("--game-root")
    plan.add_argument("--ini-dir")
    plan.add_argument("--downloads")
    plan.add_argument("--download-cache")
    plan.add_argument("--backup-dir")
    plan.add_argument("--tools-dir")
    plan.add_argument("--tier", choices=TEXTURE_TIERS)
    plan.add_argument("--apply", action="store_true")
    plan.add_argument("--output", help="write report to this file instead of the profile")
    sort = subs.add_parser("sort", parents=[size_parent])
    sort.add_argument("--profile", default="ModOps-Main")
    sort.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    sort.add_argument("--mo2")
    sort.add_argument("--game-root")
    sort.add_argument("--ini-dir")
    sort.add_argument("--downloads")
    sort.add_argument("--download-cache")
    sort.add_argument("--backup-dir")
    sort.add_argument("--tools-dir")
    requirements = subs.add_parser(
        "requirements", parents=[size_parent],
        help="budgeted metadata audit preview; never applies profile or catalogue edits")
    requirements.add_argument("--dry-run", action="store_true", required=False)
    requirements.add_argument("--full", action="store_true",
                              help="audit all metadata beyond the normal per-run window; "
                                   "separate full cursor, still stops on Nexus quota")
    requirements.add_argument("--profile", default="ModOps-Main")
    requirements.add_argument("--catalog",
                              default=str(ROOT / "config" / "modlist-catalog.json"))
    for setting in ("mo2", "game-root", "ini-dir", "downloads",
                    "download-cache", "backup-dir", "tools-dir"):
        requirements.add_argument("--" + setting)
    add = subs.add_parser("add", parents=[size_parent],
                          help="screen owner-pasted mod URLs; --apply writes only vetted entries")
    add.add_argument("urls", nargs="*", help="Nexus Skyrim SE or GitHub release URLs")
    add.add_argument("--file-id", type=int, default=None)
    add.add_argument("--apply", action="store_true")
    add.add_argument("--from-report", type=Path,
                     help="previous reviewed profile modops-add-report.json")
    add.add_argument("--select", action="append", default=[],
                     help="exact owner-ticked URL#file_id from review report")
    add.add_argument("--include-review", action="store_true")
    add.add_argument("--report-sha256", help="SHA256 of the reviewed screened rows; launcher passes exact value")
    add.add_argument("--allow-missing-requirement", type=int, action="append", default=[],
                     help="explicit owner waiver for exact Nexus requirement modid; launcher never uses")
    add.add_argument("--lang", choices=("en", "zh"), default="en")
    add.add_argument("--profile", default="ModOps-Main")
    add.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    for setting in ("mo2", "game-root", "ini-dir", "downloads", "download-cache", "backup-dir", "tools-dir"):
        add.add_argument("--" + setting)
    compact_restore = subs.add_parser("restore-compact",
                                      help="restore one compacted ESP and archive its receipt")
    compact_restore.add_argument("plugin")
    compact_restore.add_argument("--mod", dest="provider", default=None)
    compact_restore.add_argument("--profile", default="ModOps-Main")
    compact_restore.add_argument("--catalog", default=str(ROOT / "config" / "modlist-catalog.json"))
    for setting in ("mo2", "game-root", "ini-dir", "downloads", "download-cache", "backup-dir", "tools-dir"):
        compact_restore.add_argument("--" + setting)
    rest = subs.add_parser("restore")
    rest.add_argument("--snapshot", required=True, type=Path)
    args = parser.parse_args(argv)
    if (args.command == "go" and args.acquire_only and
            (args.dry_run or args.play or args.compact)):
        parser.error("go --acquire-only cannot be combined with --dry-run, --play or --compact")
    try:
        if args.command == "build-pipeline":
            return run_build_pipeline_command(args)
        if args.command == "models":
            return run_models_command(args)
        if args.command == "translate":
            return run_translate_model_command(args)
        if args.command == "owner-click-list":
            from modops_owner_click import generate
            plan = generate(catalogue=args.catalog, audit=args.audit,
                            summary=args.audit_summary, blockers_csv=args.audit_csv,
                            roots=args.cache_root, output_html=args.output,
                            output_json=args.json_output, candidate_map=args.candidate_map,
                            mo2_root=args.mo2, size=args.size)
            print("[owner-click-list] " + json.dumps(plan["counts"], sort_keys=True))
            return 0
        if args.command == "pin-cache":
            from modops_pin_cache import execute
            evidence = execute(args.catalog, args.cache_root, args.output,
                               progress=args.progress, write=args.write)
            print("[pin-cache] " + json.dumps(evidence["counts"], sort_keys=True))
            return 0
        if args.command == "plan":
            return run_plan(args)
        if args.command == "sort":
            ctx = Context(args)
            for name in sort_mods(read_catalogue(ctx)):
                print(name)
            return 0
        if args.command == "grow":
            return run_grow(args)
        if args.command == "add":
            from modops_add import run_add
            return run_add(args)
        if args.command == "requirements":
            return run_requirements_dry_run(args)
        if args.command == "plugin-light":
            return run_plugin_light_command(args)
        if args.command == "restore-compact":
            from modops_compact import restore_compact_cli
            print(json.dumps(restore_compact_cli(Context(args), args.plugin,
                                                 provider=args.provider)))
            return 0
        if args.command == "go":
            # Obsolete two-/three-launch QA flags are rejected before even
            # constructing a live Context or running install/generator stages.
            if args.qa_save is not None:
                raise ModopsError("go --qa-save is obsolete; use standalone soak")
            if args.soak_minutes is not None:
                raise ModopsError("go --soak-minutes is obsolete; use standalone soak --minutes")
            return run_go(args)
        if args.command == "update":
            return run_update(args)
        if args.command == "conflicts":
            return run_conflicts_command(args)
        if args.command == "xedit-check":
            from modops_xedit import check_generated_plugin
            result = check_generated_plugin(Context(args), args.plugin)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "PASS" else 1
        if args.command == "lod":
            ctx = Context(args)
            if not ctx.profile_dir.is_dir():
                raise ModopsError("MO2 profile does not exist")
            require_owned_profile(ctx)
            result = run_lod_command(ctx)
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
            return lod_exit_code(result)
        if args.command in stability:
            return run_scale_command(args)
        restore(args.snapshot)
        return 0
    except (ModopsError, DesktopLeaseError, OSError, ValueError, subprocess.SubprocessError, ET.ParseError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    import modops_hostlock
    try:  # every command holds the host lock: generators and game launches run inside it
        with modops_hostlock.held("modops " + " ".join(sys.argv[1:2])):
            code = main()
    except modops_hostlock.HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        code = 3
    raise SystemExit(code)
