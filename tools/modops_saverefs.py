"""Read-only Skyrim Special Edition .ess plugin lists.

The save header is a real TESV_SAVEGAME v12 structure. The plugin list
lives in a zlib/LZ4-compressed body, never in a raw-file regex search.
Unknown or malformed headers are UNVERIFIED and block unsafe compaction
and downsize, including any cached read.
"""
from __future__ import annotations

import struct
import zlib
import json
import hashlib
import os
from pathlib import Path
from functools import lru_cache

from modops_lz4 import _lz4_decode

SAVE_MAGIC = b"TESV_SAVEGAME"
MAX_HEADER = 1 << 20
MAX_PIXELS = 8_388_608
MAX_COMPRESSED = 256 << 20
MAX_UNCOMPRESSED = 512 << 20
MAX_NAME = 4096
MAX_LIGHT = 4096


class SaveFormatError(ValueError):
    pass


def _linked(path):
    """Refuse linked leaves and lstat errors; ancestors are followed on purpose.

    An ancestor may be the owner's relocated My Games or MO2 directory.
    The real save files are read through that path, but a leaf root/child
    symlink or junction is unsafe for the inventory and fails closed.
    """
    path = Path(path)
    try:
        return path.is_symlink() or getattr(path, "is_junction", lambda: False)()
    except OSError:
        return True


class Cursor:
    def __init__(self, buffer):
        self.data, self.pos = buffer, 0

    def take(self, size):
        if size < 0 or self.pos + size > len(self.data):
            raise SaveFormatError("truncated save field")
        piece = self.data[self.pos:self.pos + size]
        self.pos += size
        return piece

    def number(self, fmt):
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.take(size))[0]

    def wstring(self, *, header=False):
        length = self.number("<H")
        if length > MAX_NAME:
            raise SaveFormatError("oversized save wstring")
        raw = self.take(length)
        if not header and (not raw or b"\0" in raw):
            raise SaveFormatError("invalid save plugin/name wstring")
        # Player/race/location fields may contain Unicode bytes outside cp1252;
        # only plugin identifiers must remain strictly decodable.
        return raw.decode("cp1252", "replace" if header else "strict")


def _inspect_save(path):
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC:
            raise SaveFormatError("invalid TESV_SAVEGAME magic")
        header_size_raw = handle.read(4)
        if len(header_size_raw) != 4:
            raise SaveFormatError("truncated save header size")
        header_size = struct.unpack("<I", header_size_raw)[0]
        if not 36 <= header_size <= MAX_HEADER:
            raise SaveFormatError("invalid save header length")
        header = handle.read(header_size)
        if len(header) != header_size:
            raise SaveFormatError("truncated save header")
        h = Cursor(header)
        version = h.number("<I")
        if version != 12:
            raise SaveFormatError("unsupported SSE save version")
        h.number("<I")   # save number
        h.wstring(header=True)      # player
        h.number("<I")   # level
        h.wstring(header=True)      # location
        h.wstring(header=True)      # game date
        h.wstring(header=True)      # race
        h.number("<H")   # sex
        h.number("<f")   # current XP
        h.number("<f")   # level-up XP
        h.number("<Q")   # filetime
        width, height = h.number("<I"), h.number("<I")
        compression = h.number("<H")
        if h.pos != header_size or compression not in (1, 2):
            raise SaveFormatError("unrecognized save header or compression")
        pixels = width * height
        if pixels <= 0 or pixels > MAX_PIXELS:
            raise SaveFormatError("unsafe screenshot dimensions")
        screenshot_bytes = pixels * 4
        handle.seek(screenshot_bytes, 1)
        if len(handle.read(8)) != 8:
            raise SaveFormatError("truncated compressed-body sizes")
        handle.seek(-8, 1)
        unpacked_len, packed_len = struct.unpack("<II", handle.read(8))
        if not 5 < unpacked_len <= MAX_UNCOMPRESSED or not 1 <= packed_len <= MAX_COMPRESSED:
            raise SaveFormatError("unreasonable save body lengths")
        packed = handle.read(packed_len)
        if len(packed) != packed_len:
            raise SaveFormatError("truncated compressed save body")
        if compression == 2:
            body = _lz4_decode(packed, unpacked_len)
        else:
            z = zlib.decompressobj()
            body = z.decompress(packed, unpacked_len + 1)
            body += z.flush()
            if not z.eof or z.unused_data or z.unconsumed_tail:
                raise SaveFormatError("zlib save body is not complete")
        if len(body) != unpacked_len:
            raise SaveFormatError("uncompressed save length mismatch")
        cursor = Cursor(body)
        form_version = cursor.number("<B")
        if not 70 <= form_version <= 100:
            raise SaveFormatError("unknown SSE save form version")
        plugin_size = cursor.number("<I")
        if plugin_size > len(body) - cursor.pos or plugin_size < 1:
            raise SaveFormatError("invalid plugin info size")
        start = cursor.pos
        count_full = cursor.number("<B")
        if count_full > 255:
            raise SaveFormatError("invalid full plugin count")
        full = [cursor.wstring() for _ in range(count_full)]
        light = []
        if form_version >= 78:
            count_light = cursor.number("<H")
            if count_light > MAX_LIGHT:
                raise SaveFormatError("too many light plugins")
            light = [cursor.wstring() for _ in range(count_light)]
        if cursor.pos - start != plugin_size:
            raise SaveFormatError("pluginInfoSize does not match consumed bytes")
        if len({p.casefold() for p in full + light}) != len(full) + len(light):
            raise SaveFormatError("duplicate plugin names")
        return {"verified": True, "full": full, "light": light,
                "version": version, "form_version": form_version,
                "compression": compression}


@lru_cache(maxsize=4096)
def _cached_inspect(path, mtime_ns, size, ctime_ns):
    try:
        return _inspect_save(path)
    except (OSError, ValueError, struct.error, zlib.error):
        return {"verified": False, "full": [], "light": []}


def save_details(path):
    path = Path(path)
    try:
        stat = path.stat()
        return _cached_inspect(str(path.resolve()), stat.st_mtime_ns,
                               stat.st_size, stat.st_ctime_ns)
    except (OSError, ValueError):
        return {"verified": False, "full": [], "light": []}


def parse_ess_plugins(path):
    """Compatibility API: (all save plugins, verified), unknown fails closed."""
    detail = save_details(path)
    return detail["full"] + detail["light"], detail["verified"]


def save_roots(ctx, *, all_profiles=False):
    """Size checks use only this profile; compaction guards shared MO2 mods."""
    roots = [Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves"]
    if _linked(Path(ctx.profile_dir)):
        raise OSError("MO2 profile directory linked; save inventory unverified")
    if all_profiles:
        profiles = Path(ctx.mo2) / "profiles"
        if not profiles.is_dir() or _linked(profiles):
            raise OSError("MO2 profiles inventory missing or unsafe")
        for profile in sorted(profiles.iterdir()):
            if _linked(profile):
                raise OSError("MO2 profile symlink inventory is unverified")
            if profile.is_dir():
                roots.append(profile / "saves")
    # Shared profile roots may refer to the same path; scan each once.
    seen, unique = set(), []
    for root in roots:
        key = str(root.absolute()).casefold()
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


CACHE_SCHEMA = "modops.save-cache.v1"


def _cache_digest(full, light):
    payload = json.dumps([full, light], ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _load_profile_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if (isinstance(data, dict) and data.get("schema") == CACHE_SCHEMA
                and isinstance(data.get("entries"), dict)):
            return data["entries"]
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _from_profile_cache(entry, stat):
    """Trust only verified, self-consistent lists with unchanged stat keys."""
    if (not isinstance(entry, dict) or entry.get("verified") is not True or
            type(entry.get("mtime_ns")) is not int or
            type(entry.get("ctime_ns")) is not int or
            type(entry.get("size")) is not int or
            entry["mtime_ns"] != stat.st_mtime_ns or
            entry["ctime_ns"] != stat.st_ctime_ns or
            entry["size"] != stat.st_size):
        return None
    full, light = entry.get("full"), entry.get("light")
    if (not isinstance(full, list) or not isinstance(light, list) or
            len(full) > 255 or len(light) > 4096 or
            any(not isinstance(name, str) or not name or "\0" in name or
                not name.casefold().endswith((".esm", ".esp", ".esl"))
                for name in full + light) or
            len(set(name.casefold() for name in full + light)) !=
            len(full) + len(light) or
            entry.get("names_sha256") != _cache_digest(full, light)):
        return None
    return {"verified": True, "full": list(full), "light": list(light)}


def _recursive_ini_saves(root):
    """Walk INI Saves subdirectories, never traverse symlinks or junctions."""
    files, unknown = [], []

    def unreadable(exc):
        unknown.append("SAVE_DIRECTORY_UNVERIFIED: " +
                       str(exc.filename or root) + " (" + type(exc).__name__ + ")")

    for current, dirs, filenames in os.walk(
            root, topdown=True, followlinks=False, onerror=unreadable):
        for name in list(dirs):
            child = Path(current) / name
            if _linked(child):
                unknown.append("SAVE_DIRECTORY_UNVERIFIED: " + str(child))
                dirs.remove(name)
        files.extend(Path(current) / name for name in filenames
                     if name.casefold().endswith(".ess"))
    return sorted(files), unknown


def collect_save_plugins(ctx, *, all_profiles=False):
    """Read all applicable saves; compaction includes every shared MO2 profile.

    A missing or unreadable profile inventory blocks compaction. Size checks
    retain the original current-profile-only behavior.
    """
    cache_path = Path(ctx.profile_dir) / "modops-save-cache.json"
    previous = _load_profile_cache(cache_path)
    plugins, unknown, reports = set(), [], []
    parsed_saves = 0
    try:
        roots = save_roots(ctx, all_profiles=all_profiles)
    except (OSError, ValueError) as exc:
        return set(), ["MO2_PROFILE_INVENTORY_UNVERIFIED: " + type(exc).__name__], []
    # Keep verified cache data for other save roots; only scanned roots are
    # rebuilt. Removed files are evicted even if outside the current scope.
    active_roots = [root.resolve() for root in roots]
    latest = {}
    for name, cached in previous.items():
        try:
            file = Path(name)
            if (file.is_file() and
                    not any(file.is_relative_to(root) for root in active_roots)):
                latest[name] = cached
        except (OSError, ValueError):
            continue
    for index, root in enumerate(roots):
        if _linked(root):
            unknown.append("SAVE_DIRECTORY_UNVERIFIED: " + str(root))
            continue
        if not root.is_dir():
            continue
        try:
            if index == 0:  # only the INI Saves folder has custom subpaths
                files, unsafe = _recursive_ini_saves(root)
                unknown.extend(unsafe)
            else:
                files = sorted(root.glob("*.ess"))
        except OSError:
            unknown.append("SAVE_DIRECTORY_UNVERIFIED: " + str(root))
            continue
        for file in files:
            if _linked(file):
                unknown.append("SAVE_PATH_UNVERIFIED: " + str(file))
                reports.append({"path": file, "verified": False,
                                "full": 0, "light": 0})
                continue
            try:
                stat = file.stat()
                identity = str(file.resolve())
            except (OSError, ValueError):
                unknown.append(str(file))
                reports.append({"path": file, "verified": False,
                                "full": 0, "light": 0})
                continue
            detail = _from_profile_cache(previous.get(identity), stat)
            if detail is None:
                detail = save_details(file)
                parsed_saves += 1
                if parsed_saves % 25 == 0:
                    try:
                        print(f"[saves] scanned {parsed_saves} save headers "
                              "(cold parse; cache hits omitted)", flush=True)
                    except OSError:
                        pass
                try:
                    after = file.stat()
                    if (after.st_mtime_ns != stat.st_mtime_ns or
                            after.st_ctime_ns != stat.st_ctime_ns or
                            after.st_size != stat.st_size):
                        detail = {"verified": False, "full": [], "light": []}
                except OSError:
                    detail = {"verified": False, "full": [], "light": []}
            reports.append({"path": file, "verified": detail["verified"],
                            "full": len(detail["full"]), "light": len(detail["light"])})
            if not detail["verified"]:
                unknown.append(str(file))
                continue
            latest[identity] = {
                "verified": True, "mtime_ns": stat.st_mtime_ns,
                "ctime_ns": stat.st_ctime_ns,
                "size": stat.st_size, "full": detail["full"],
                "light": detail["light"],
                "names_sha256": _cache_digest(detail["full"], detail["light"])}
            plugins.update(name.casefold() for name in detail["full"] + detail["light"])
    # Derived cache must not mutate a read-only probe when unchanged.
    # Never cache unverifiable saves; a failed write cannot weaken the guard.
    if latest != previous:
        try:
            from modops_shared import atomic_replace_bytes
            cache_data = json.dumps({"schema": CACHE_SCHEMA, "entries": latest},
                                    ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
            atomic_replace_bytes(cache_path, cache_data, make_parents=True,
                                 durable=True)
        except OSError:
            pass
    return plugins, unknown, reports


def save_blocker(ctx, plugin, *, owner_override=False, inventory=None,
                 all_profiles=False):
    """Unknown/locked saves block even an explicit named override.

    Callers changing shared ESP FormIDs must set all_profiles=True; profile
    resize calls retain False.
    """
    if inventory is None:
        inventory = collect_save_plugins(ctx, all_profiles=all_profiles)
    plugins, unknown, _reports = inventory
    if unknown:
        return "SAVE_PLUGIN_LIST_UNVERIFIED"
    if plugin.casefold() in plugins and not owner_override:
        return "SAVE_REFERENCES_PLUGIN"
    return None


def newest_save_plugin_sets(ctx):
    """Old API now intentionally scans every save in both roots, not newest."""
    used, unknown, _reports = collect_save_plugins(ctx)
    return used, unknown
