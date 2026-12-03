"""Read-only, time-bounded missing-texture QA of winning SSE game meshes.

The parser uses plausible BSShaderTextureSet NiString slot tables where present,
otherwise bounded literal DDS paths and a suffix heuristic; dynamic shader paths
and actual runtime reachability remain unverified. Opaque BSA/BA2 and linked
paths produce UNVERIFIED, not a false missing-texture conclusion. The game,
MO2 files and archives are never modified by this module.
"""
from __future__ import annotations

import json
import os
import re
import struct
import time
from pathlib import Path

from modops_archive_refs import ArchiveUnverified, bsa_inventory

# No full-file DDS-path regex: binary NIF data makes nested path regex
# quadratic and may truncate legitimate !/#/non-ASCII author strings.
MAX_NIF_SIZE = 32 << 20
PARSER_VERSION = 4
CACHE_SCHEMA = "modops.textures-cache.v1"
DEFAULT_BUDGET_SECONDS = 300
SEVERITY_ORDER = {"PURPLE": 0, "DEGRADED": 1,
                  "UNREACHABLE": 2, "UNVERIFIED": 3, "ALLOWED": 4}
# Bump to make go re-run PGPatcher once even when the purple mesh set is unchanged.
PGPATCHER_RERUN_TOKEN = "2026-11-25-texture-triage"
DEGRADED_SUFFIXES = (
    "_n", "_msn", "_e", "_em", "_m", "_p", "_g", "_s", "_b",
    "_sk", "_h", "_r", "_parallax", "_env", "_spec", "_glow")


def _allowed_texture_references():
    """Only the exact data-reviewed mod + mesh + texture triples are exempt."""
    source = Path(__file__).resolve().parents[1] / "config" / "texture-qa-allowlist.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema") != "modops.texture-allowlist.v1"
            or not isinstance(data.get("entries"), list)):
        raise ValueError("invalid texture QA allowlist schema")
    allowed = {}
    for item in data["entries"]:
        if (not isinstance(item, dict) or
                set(item) != {"mod", "mesh", "texture", "reason"} or
                any(not isinstance(item[k], str) or not item[k].strip()
                    for k in ("mod", "mesh", "texture", "reason"))):
            raise ValueError("invalid texture QA allowlist record")
        key = tuple(item[k].replace("\\", "/").casefold()
                    for k in ("mod", "mesh", "texture"))
        if (not key[1].startswith("meshes/") or not key[1].endswith(".nif") or
                not key[2].startswith("textures/") or not key[2].endswith(".dds") or
                any(part in ("", ".", "..") for rel in key[1:] for part in rel.split("/")) or
                key in allowed):
            raise ValueError("unsafe or duplicate texture QA allowlist entry")
        allowed[key] = item["reason"]
    return allowed


def _texture_info(value):
    """Canonical Data-relative DDS path, plus author-absolute provenance.

    Bethesda accepts paths with a workstation root such as C:/Steam/.../Data/
    textures/ and also the malformed prefix textures/D:/.../Data/textures/.
    Use the last Data/textures tail, otherwise the last inner textures segment.
    """
    if isinstance(value, bytes):
        value = value.decode("cp1252", "replace")
    raw = str(value).strip().strip("\x00").replace("\\", "/").casefold()
    if not raw.endswith(".dds") or "\x00" in raw or len(raw) > 1024:
        return None
    parts = raw.split("/")
    tails = [i + 1 for i, part in enumerate(parts[:-1])
             if part == "data" and parts[i + 1] == "textures"]
    textures = [i for i, part in enumerate(parts) if part == "textures"]
    absolute = bool(re.match(r"^[a-z]:/", raw) or
                    any(re.fullmatch(r"[a-z]:", part) for part in parts) or
                    tails or (textures and textures[-1] != 0))
    if tails:
        path = "/".join(parts[tails[-1]:])
    elif textures:
        path = "/".join(parts[textures[-1]:])
    elif re.match(r"^[a-z]:/", raw):
        return None  # absolute path with no identifiable Data/textures tail
    else:
        path = "textures/" + raw.lstrip("/")
    components = path.split("/")
    if (len(path) > 512 or len(components) < 2 or components[0] != "textures" or
            any(part in ("", ".", "..") for part in components) or
            any(ord(ch) < 32 or ch == "\ufffd" for ch in path)):
        return None
    return path, absolute


def _normalize_texture(value):
    result = _texture_info(value)
    return result[0] if result is not None else None


def _source_has(folder, rel, texture):
    """Re-read a loose source mesh now: does it still carry this texture path?"""
    try:
        mesh = folder / rel
        if mesh.stat().st_size > MAX_NIF_SIZE:
            return False
        return any(item["path"] == texture for item in texture_slots(mesh.read_bytes()))
    except (OSError, ValueError):
        return False


def _is_diffuse(path):
    stem = path.rsplit("/", 1)[-1][:-4]
    return not stem.endswith(DEGRADED_SUFFIXES)


def _length_prefixed_dds(raw):
    """Yield verified uint32-length-prefixed DDS NiStrings and effect strings.

    Locate the .dds suffix in linear time first. Search only its preceding
    bounded window for a matching little-endian byte length. This prevents
    paths with characters like ! from turning into a plausible false suffix,
    and prevents the expensive binary-wide nested regex backtracking.
    """
    folded = raw.lower()
    end = 0
    while True:
        dot = folded.find(b".dds", end)
        if dot < 0:
            break
        end = dot + 4
        max_length = min(1024, end - 4)
        terminated = end < len(raw) and raw[end] == 0
        for length in range(max_length, 3, -1):
            start = end - length
            try:
                declared = struct.unpack_from("<I", raw, start - 4)[0]
            except struct.error:
                continue
            if declared != length and not (terminated and declared == length + 1):
                continue
            candidate = raw[start:end]
            # The NIF header's length-prefixed string table also contains
            # node names like "book01paper.dds"; without a directory these
            # are not DDS texture paths. Valid shader slots still come from
            # NISTRING, even when their own raw name is bare.
            if (b"/" not in candidate and b"\\" not in candidate):
                continue
            if any(ch < 32 or ch == 127 for ch in candidate):
                continue
            info = _texture_info(candidate)
            if info is None:
                continue
            path, absolute = info
            yield {"path": path, "slot": None,
                   "method": "LENGTH_PREFIXED", "absolute": absolute}
            break


def texture_slots(raw):
    """Union every plausible BSShaderTextureSet with length-prefixed paths.

    A NIF may contain separate texture sets for body, trim, helmets and
    buildings. Returning after the first valid table silently hides the
    remainder. Keep the strongest slot evidence for each canonical path,
    including later slot-0 diffuse references.
    """
    found = {}
    if b"BSShaderTextureSet" in raw:
        table_no = 0
        for match in re.finditer(rb"[\x01-\x10]\x00\x00\x00", raw):
            count = raw[match.start()]
            offset = match.end()
            slots = []
            valid = True
            for index in range(count):
                if offset + 4 > len(raw):
                    valid = False
                    break
                length = struct.unpack_from("<I", raw, offset)[0]
                offset += 4
                if length > 512 or offset + length > len(raw):
                    valid = False
                    break
                value = raw[offset:offset + length]
                offset += length
                if length:
                    info = _texture_info(value.rstrip(b"\x00"))
                    if info is None:
                        valid = False
                        break
                    path, absolute = info
                    slots.append({"path": path, "slot": index,
                                  "method": "NISTRING",
                                  "texture_set": table_no,
                                  "absolute": absolute})
            if not valid or not slots:
                continue
            for item in slots:
                previous = found.get(item["path"])
                if previous is None or (item["slot"] == 0 and previous["slot"] != 0):
                    found[item["path"]] = item
            table_no += 1
    # EffectShaderProperty DDS paths and additional NiString fields are
    # length-prefixed. Never add a truncated suffix or downgrade slot evidence.
    for item in _length_prefixed_dds(raw):
        path = item["path"]
        if path not in found:
            found[path] = item
        elif item["absolute"]:
            found[path]["absolute"] = True
    return [found[key] for key in sorted(found)]


def texture_strings(raw):
    """Compatibility API, including relative NIF strings and ANSI names."""
    return sorted({row["path"] for row in texture_slots(raw)})


def _unreachable(mesh, enabled_plugins):
    rel = mesh.casefold().replace("\\", "/")
    if not rel.startswith("meshes/"):
        return "OUTSIDE_GAME_MESHES"
    if "calientetools/bodyslide/shapedata/" in rel:
        return "BODYSLIDE_SHAPE_DATA"
    if "_pgpatcher_dups/" in rel:
        return "PGPATCHER_DUPLICATE"
    if rel.startswith("meshes/shadertests/"):
        return "SHADER_TEST"
    if (rel.startswith("meshes/dyndolod/") or rel.startswith("meshes/lod/") or
            "/lod/" in rel):
        return "LOD_RESOURCE"
    match = re.search(r"(?:^|/)creationclub/([^/]+)/", rel)
    if match:
        cc = match.group(1)
        prefix = cc if cc.startswith("cc") else "cc" + cc
        if not any(plugin.casefold().startswith(prefix)
                   for plugin in enabled_plugins):
            return "CREATION_CLUB_NOT_ACTIVE"
    return None


FACEGEOM_FOLDER_RE = re.compile(
    r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")


def _facegen_not_loaded(mesh, owner_dir, memo):
    """FACEGEN_NOT_LOADED when a facegeom mesh sits in a plugin folder that has no NPC_ record of its own
    with that id. The engine reads facegen only from the folder of the NPC's origin plugin, so such a
    mesh (an override's copy, for example OBIS SE over a vanilla NPC) is never drawn."""
    match = FACEGEOM_FOLDER_RE.match(mesh.casefold().replace("\\", "/"))
    if not match:
        return None
    plugin = match.group(1)
    memo_key = (str(owner_dir), plugin)
    if memo_key not in memo:
        memo[memo_key] = None
        try:
            found = next((e for e in owner_dir.iterdir() if e.is_file() and e.name.casefold() == plugin), None)
            if found is not None:
                from modops_easynpc_check import npc_records
                memo[memo_key] = {ident for origin, ident in npc_records(found) if origin == plugin}
        except (OSError, ValueError, struct.error, ImportError):
            memo[memo_key] = None
    ids = memo[memo_key]
    if ids is None or match.group(2) in ids:
        return None
    return "FACEGEN_NOT_LOADED"


def _budget(ctx, explicit):
    if explicit is not None:
        value = explicit
    else:
        value = getattr(ctx, "textures_budget_seconds", None)
        if value is None:
            try:
                import modops
                settings = modops.load_json(Path(os.environ.get(
                    "MODOPS_LOCAL_SETTINGS",
                    modops.ROOT / "config" / "local-settings.json")))
                value = settings.get("textures_budget_seconds",
                                     DEFAULT_BUDGET_SECONDS)
            except (OSError, ValueError, TypeError):
                value = DEFAULT_BUDGET_SECONDS
    if type(value) not in (int, float) or not 0 <= value <= 3600:
        raise ValueError("textures_budget_seconds must be within 0..3600")
    return float(value)


def _walk_files(folder, *, clock, deadline):
    """Read-only inventory with an index-time deadline and link uncertainty."""
    paths, uncertain = [], []
    timed_out = False
    if folder.is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction()):
        return paths, [{"path": str(folder), "reason": "LINK_UNVERIFIED"}], False
    if not folder.is_dir():
        return paths, uncertain, False
    def failed(exc):
        uncertain.append({"path": str(exc.filename or folder),
                          "reason": "DIRECTORY_UNREADABLE"})
    for where, dirs, files in os.walk(folder, topdown=True, followlinks=False, onerror=failed):
        if clock() >= deadline:
            return paths, uncertain, True
        dirs.sort(key=str.casefold)
        files.sort(key=str.casefold)
        for name in list(dirs):
            path = Path(where) / name
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                dirs.remove(name)
                uncertain.append({"path": str(path), "reason": "LINK_UNVERIFIED"})
        for name in files:
            if clock() >= deadline:
                return paths, uncertain, True
            file = Path(where) / name
            if file.is_symlink():
                uncertain.append({"path": str(file), "reason": "LINK_UNVERIFIED"})
                continue
            rel = file.relative_to(folder).as_posix().casefold()
            paths.append((rel, file))
    return paths, uncertain, False


def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(),
               progress_every=5000, clock=None, cache_path=None):
    """Scan winning game meshes under a bounded wall-clock budget.

    Winners are indexed first: overwrite > highest-enabled MO2 mod > game
    loose. Only game-mesh paths under meshes/ are parsed. Changed mods go
    first, then descending MO2 priority. The budget also covers inventory
    and BSA indexing; a truncated index produces no ungrounded missing rows.
    """
    from modops_conflicts import profile_mods

    allowed_refs = _allowed_texture_references()
    now = clock or time.monotonic
    start_time = now()
    budget = _budget(ctx, budget_seconds)
    deadline = start_time + budget
    if getattr(ctx, "game", None) is None:
        raise ValueError("game root unavailable for texture QA")

    selected = {str(e["name"]).casefold(): e for e in entries
                if isinstance(e, dict) and e.get("enabled", True)}
    profile = Path(ctx.profile_dir)
    rows = profile_mods(profile)
    if rows:
        order = [selected[name.casefold()]["name"] for name, enabled in rows
                 if enabled and name.casefold() in selected]
        seen = {name.casefold() for name in order}
        order.extend(e["name"] for e in entries if isinstance(e, dict)
                     and e.get("enabled", True)
                     and e["name"].casefold() not in seen)
    else:
        order = [e["name"] for e in sorted(
            selected.values(), key=lambda x: (-int(x.get("priority", 0)),
                                               str(x["name"]).casefold()))]
    # Reject duplicate modlist names before indexing (no priority guesses).
    if len({name.casefold() for name in order}) != len(order):
        raise ValueError("duplicate active mesh provider")
    priority = {name.casefold(): i for i, name in enumerate(order)}
    changed = {str(name).casefold() for name in changed_mods}
    enabled_plugins = set()
    plugins = profile / "plugins.txt"
    if plugins.is_file():
        try:
            enabled_plugins = {line[1:].strip().casefold() for line in
                plugins.read_text(encoding="utf-8-sig").splitlines()
                if line.startswith("*") and line[1:].strip()}
        except (OSError, UnicodeError) as exc:
            raise ValueError("active plugin list unreadable: " +
                             type(exc).__name__) from exc
    else:
        enabled_plugins = {str(plugin).casefold() for entry in entries
                           if isinstance(entry, dict) and entry.get("enabled", True)
                           for plugin in entry.get("plugins", ())}

    # The actual modops.Context (normal go) persists the profile cache.
    # Standalone read-only probes use a SimpleNamespace and never write E:;
    # they may opt into two-run TEMP caching with an explicit cache_path.
    if cache_path is None:
        import modops
        if isinstance(ctx, modops.Context) and not getattr(ctx, "dry", False):
            cache_path = profile / "modops-textures-cache.json"
    cache_file = (Path(cache_path) if cache_path is not None else
                  profile / "modops-textures-cache.json")
    cached = {}
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        if (isinstance(payload, dict) and
                payload.get("schema") == CACHE_SCHEMA and
                payload.get("parser_version") == PARSER_VERSION and
                isinstance(payload.get("items"), dict)):
            cached = payload["items"]
    except (OSError, UnicodeError, ValueError, TypeError):
        pass  # corrupt or absent cache never turns into a false texture result
    updated_cache = dict(cached)
    used_cache_keys = set()
    cache_dirty = False
    face_ids = {}

    result = {
        "schema": "modops.textures.v2", "status": "COMPLETE",
        "limit_seconds": budget, "scanned_meshes": 0,
        "winner_count": 0, "loser_count": 0,
        "cache_hits": 0, "cache_misses": 0,
        "missing_count": 0, "unverified_count": 0, "allowed_count": 0,
        "purple_count": 0, "degraded_count": 0, "unreachable_count": 0,
        "mods_not_reached": [], "rows": [], "archive_unverified": [],
        "detection_limit": ("BSShaderTextureSet NiString slots when validated; "
                            "otherwise validated uint32-length-prefixed DDS strings; "
                            "no runtime reachability proof"),
    }
    mod_root = Path(ctx.mo2) / "mods"
    sources = ([("GAME_DATA", Path(ctx.game) / "Data")] +
               [(name, mod_root / name) for name in reversed(order)] +
               [("OVERWRITE", Path(ctx.mo2) / "overwrite")])
    loose = {}
    vanilla = set()
    winners = {}
    source_meshes = {}
    archives, uncertain = [], []
    for label, folder in sources:
        if now() >= deadline:
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["mods_not_reached"] = list(order)
            result["elapsed_seconds"] = round(now() - start_time, 3)
            return result
        items, errors, timed_out = _walk_files(folder, clock=now,
                                                deadline=deadline)
        uncertain.extend(errors)
        for rel, file in items:
            if rel.endswith((".bsa", ".ba2")):
                archives.append((label, file))
            if rel.endswith((".dds", ".nif")):
                loose[rel] = label
                if label == "GAME_DATA":
                    vanilla.add(rel)
            if rel.startswith("meshes/") and rel.endswith(".nif") and label != "GAME_DATA":
                source_meshes.setdefault(rel, []).append(label)
                if rel in winners:
                    result["loser_count"] += 1
                winners[rel] = (label, file)
        if timed_out:
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["mods_not_reached"] = list(order)
            result["elapsed_seconds"] = round(now() - start_time, 3)
            return result
    result["winner_count"] = len(winners)

    archive_resources, vanilla_archives, archive_problems = set(), set(), []
    archive_owner = {}  # mesh -> mod whose BSA ships it (a mod BSA beats GAME_DATA)

    def archive_rank(name):  # highest-priority mod wins; GAME_DATA loses to any mod
        return 1 << 31 if name == "GAME_DATA" else priority.get(name.casefold(), 1 << 30)

    for label, archive in sorted(set(archives), key=lambda item: str(item[1]).casefold()):
        if now() >= deadline:
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["archive_unverified"] = archive_problems
            result["mods_not_reached"] = list(order)
            result["elapsed_seconds"] = round(now() - start_time, 3)
            return result
        if archive.suffix.casefold() == ".ba2":
            archive_problems.append({"path": str(archive), "reason": "BA2_UNVERIFIED"})
            continue
        if label != "GAME_DATA":
            stem = archive.stem.casefold()
            if not any(stem == Path(p).stem.casefold() or
                       stem.startswith(Path(p).stem.casefold() + " - ")
                       for p in enabled_plugins):
                continue
        try:
            for member in bsa_inventory(archive):
                if now() >= deadline:
                    result["status"] = "PARTIAL_TIME_LIMIT"
                    result["archive_unverified"] = archive_problems
                    result["mods_not_reached"] = list(order)
                    result["elapsed_seconds"] = round(now() - start_time, 3)
                    return result
                rel = member["name"].replace("\\", "/").casefold().lstrip("/")
                if rel.endswith((".dds", ".nif")):
                    archive_resources.add(rel)
                    if rel.endswith(".nif") and (rel not in archive_owner or
                                                 archive_rank(label) < archive_rank(archive_owner[rel])):
                        archive_owner[rel] = label
                    if label == "GAME_DATA":
                        vanilla_archives.add(rel)
        except (ArchiveUnverified, OSError, ValueError) as exc:
            archive_problems.append({"path": str(archive),
                                     "reason": type(exc).__name__ + ": " + str(exc)})
    archive_problems.extend(uncertain)
    result["archive_unverified"] = archive_problems
    # Exclude generated-output owners from evidence that another active mod
    # provides an armour/refit texture folder.
    def generated_owner(name):
        entry = selected.get(name.casefold())
        if entry is not None and "generated_output" in entry:
            # An explicit false must override a source mod whose name happens
            # to contain "Refits". Legacy catalogue entries retain fallback.
            return entry["generated_output"] is True
        label = name.casefold()
        return any(part in label for part in
                   ("bodyslide output", "outfit studio output", "generated refit",
                    "bodyslide - output", "himbo refit", "refits"))

    external_texture_folders = {
        rel.rsplit("/", 1)[0] for rel, name in loose.items()
        if rel.endswith(".dds") and not generated_owner(name)}
    external_texture_folders.update(
        rel.rsplit("/", 1)[0] for rel in archive_resources if rel.endswith(".dds"))

    def priority_key(item):
        rel, (owner, _path) = item
        return (0 if owner.casefold() in changed else 1,
                -1 if owner == "OVERWRITE" else priority.get(owner.casefold(), 1 << 30),
                rel)

    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            st = file.stat()
            if st.st_size > MAX_NIF_SIZE:
                return mesh, owner, None, None, ValueError("NIF_EXCEEDS_32_MIB")
            cache_key = json.dumps([
                PARSER_VERSION, mesh, owner.casefold(),
                st.st_size, st.st_mtime_ns], separators=(",", ":"))
            value = cached.get(cache_key)
            if (isinstance(value, list) and all(
                    isinstance(row, dict) and
                    isinstance(row.get("path"), str) and
                    row.get("method") in ("NISTRING", "LENGTH_PREFIXED")
                    for row in value)):
                return mesh, owner, cache_key, (value, True), None
            return mesh, owner, cache_key, (texture_slots(file.read_bytes()), False), None
        except (OSError, ValueError) as exc:
            return mesh, owner, None, None, exc

    ordered = sorted(winners.items(), key=priority_key)
    def _iter_scanned():
        if clock is None and len(ordered) > 64:
            import concurrent.futures
            chunk_size = 512
            workers = min(16, (os.cpu_count() or 4) * 2)
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, len(ordered), chunk_size):
                    if now() >= deadline:
                        yield ("_TIMEOUT_", start)
                        return
                    for res in pool.map(_scan_nif, ordered[start:start + chunk_size]):
                        yield res
        else:
            for item in ordered:
                if now() >= deadline:
                    yield ("_TIMEOUT_", None)
                    return
                yield _scan_nif(item)

    for index, entry in enumerate(_iter_scanned()):
        if entry[0] == "_TIMEOUT_":
            timeout_idx = entry[1] if entry[1] is not None else index
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["mods_not_reached"] = sorted({name for _, (name, _) in ordered[timeout_idx:]
                                                   if name != "OVERWRITE"})
            break
        mesh, owner, cache_key, payload, exc = entry
        result["scanned_meshes"] += 1
        if progress_every and result["scanned_meshes"] % progress_every == 0:
            try:
                print(f"[textures] scanned {result['scanned_meshes']} winning meshes",
                      flush=True)
            except OSError:
                pass
        is_vanilla = mesh in vanilla or mesh in vanilla_archives
        origin_chain = source_meshes.get(mesh, ())
        upstream = None
        upstream_loose = len(origin_chain) > 1  # shortcut: archive-only sources trust the curated row, no re-read
        if "pgpatcher" in owner.casefold():
            upstream = origin_chain[-2] if upstream_loose else archive_owner.get(mesh)
        if exc is not None:
            result["rows"].append({
                "status": "UNVERIFIED", "severity": "UNVERIFIED",
                "mesh": mesh, "mod": owner, "source_mod": upstream,
                "textures": [], "vanilla_mesh": mesh if is_vanilla else None,
                "reason": type(exc).__name__ + ": " + str(exc)})
            result["unverified_count"] += 1
            continue
        details, is_hit = payload
        used_cache_keys.add(cache_key)
        if is_hit:
            result["cache_hits"] += 1
        else:
            result["cache_misses"] += 1
            updated_cache[cache_key] = details
            cache_dirty = True
        missing = [item for item in details if item["path"] not in loose
                   and item["path"] not in archive_resources]
        still_missing = []
        for item in missing:
            # PGPatcher only re-emits the source mod's mesh: its allowlist entry applies while
            # that loose source mesh still carries the same missing path.
            reason = next((allowed_refs[key] for who in (owner, upstream) if who
                           for key in [(who.casefold(), mesh.casefold(), item["path"].casefold())]
                           if key in allowed_refs and (who == owner or not upstream_loose or
                                                       _source_has(mod_root / who, mesh, item["path"]))), None)
            if reason is None:
                still_missing.append(item)
                continue
            result["rows"].append({
                "status": "ALLOWED", "severity": "ALLOWED",
                "mesh": mesh, "mod": owner, "source_mod": upstream,
                "textures": [item["path"]], "reason": reason,
                "vanilla_mesh": mesh if is_vanilla else None})
            result["allowed_count"] += 1
        missing = still_missing
        if not missing:
            continue
        if archive_problems:
            result["rows"].append({
                "status": "UNVERIFIED", "severity": "UNVERIFIED",
                "mesh": mesh, "mod": owner, "source_mod": upstream,
                "textures": sorted({item["path"] for item in missing}),
                "vanilla_mesh": mesh if is_vanilla else None,
                "reason": "ARCHIVE_OR_PATH_UNVERIFIED"})
            result["unverified_count"] += 1
            continue
        unreachable_reason = _unreachable(mesh, enabled_plugins)
        if not unreachable_reason:
            unreachable_reason = _facegen_not_loaded(mesh, mod_root / owner, face_ids)
        if not unreachable_reason and generated_owner(owner):
            providers = source_meshes.get(mesh, ())
            other_mesh_provider = (
                mesh in vanilla or mesh in vanilla_archives or
                mesh in archive_resources or any(
                    source.casefold() != owner.casefold() and
                    not generated_owner(source) for source in providers))
            other_texture_folder = any(
                item["path"].rsplit("/", 1)[0] in external_texture_folders
                for item in missing)
            # Both mesh and texture provenance must be absent. A vanilla/BSA
            # mesh with even one known loaded folder is not an orphan.
            if not other_mesh_provider and not other_texture_folder:
                unreachable_reason = "GENERATED_REFIT_ORPHAN"
        diffuse = any(item["slot"] == 0 if item["slot"] is not None
                      else _is_diffuse(item["path"]) for item in missing)
        severity = ("UNREACHABLE" if unreachable_reason
                    else "PURPLE" if diffuse else "DEGRADED")
        row = {
            "status": "UNREACHABLE" if unreachable_reason else "MISSING_TEXTURE",
            "severity": severity, "mesh": mesh, "mod": owner,
            "source_mod": upstream,
            "textures": sorted({item["path"] for item in missing}),
            "texture_details": missing,
            "method": ("NISTRING" if any(item["method"] == "NISTRING"
                                        for item in missing) else "LENGTH_PREFIXED"),
            "vanilla_mesh": mesh if is_vanilla else None,
        }
        if unreachable_reason:
            row["unreachable_reason"] = unreachable_reason
        if any(item.get("absolute") for item in missing):
            row["note"] = "PATH_ABSOLUTE: author path normalized to Data/textures tail"
        if severity == "PURPLE" and is_vanilla and owner in (
                entry["name"] for entry in entries if isinstance(entry, dict)):
            row["suggestion"] = "exclude_files: " + mesh
        source = selected.get(owner.casefold())
        if source and mesh.casefold() in {
                str(path).casefold() for path in source.get("exclude_files", ())}:
            existing_note = row.get("note", "")
            row["note"] = ((existing_note + "; ") if existing_note else "") + (
                "catalogue exclusion awaits a verified reinstall")
        result["rows"].append(row)
        result["missing_count"] += 1
        counter = {"PURPLE": "purple_count", "DEGRADED": "degraded_count",
                   "UNREACHABLE": "unreachable_count"}[severity]
        result[counter] += 1
    result["rows"].sort(key=lambda row:
                        (SEVERITY_ORDER.get(row["severity"], 99),
                         row["mod"].casefold(), row["mesh"]))
    if cache_path is not None:
        # Cold parser entries are persisted once, never one write per mesh.
        # On a complete scan prune stale size/mtime/provider keys; a partial
        # scan retains unvisited items for a safe next-run resume.
        items = (updated_cache if result["status"] != "COMPLETE"
                 else {key: updated_cache[key] for key in used_cache_keys})
        if cache_dirty or len(items) != len(cached):
            try:
                import modops
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                modops.write_json(cache_file, {
                    "schema": CACHE_SCHEMA, "parser_version": PARSER_VERSION,
                    "items": items})
                result["cache_status"] = "UPDATED"
            except (OSError, ValueError, TypeError) as exc:
                result["cache_status"] = "WRITE_UNVERIFIED"
                result["cache_error"] = type(exc).__name__ + ": " + str(exc)
        else:
            result["cache_status"] = "UNCHANGED"
    else:
        result["cache_status"] = "READ_ONLY"
    result["elapsed_seconds"] = round(now() - start_time, 3)
    return result


def summary(report):
    return ("[textures] purple {purple_count}, degraded {degraded_count}, "
            "unreachable {unreachable_count} (report modops-textures.json); "
            "{status}; scanned {scanned_meshes} winners").format(**report)


def purple_gate(report):
    """Go-visible gate on PURPLE rows outside the allowlist; never raises.

    Allowed rows are ALLOWED, so every PURPLE row is outside the allowlist.
    PGPatcher Output rows are counted separately because the go re-runs
    PGPatcher for them. Degraded and unreachable rows stay report-only.
    """
    rows = report.get("rows") if isinstance(report, dict) else None
    if (not isinstance(rows, list) or not isinstance(report, dict)
            or report.get("status") != "COMPLETE"):
        return {"status": "UNVERIFIED", "purple_outside_allowlist": None,
                "pgpatcher_purple": None, "mods": {}}
    if report.get("archive_unverified") or any(
            isinstance(row, dict) and row.get("reason") == "ARCHIVE_OR_PATH_UNVERIFIED"
            for row in rows):
        return {"status": "UNVERIFIED", "purple_outside_allowlist": None,
                "pgpatcher_purple": None, "mods": {}}
    mods = {}
    for row in rows:
        if isinstance(row, dict) and row.get("severity") == "PURPLE":
            mods[str(row.get("mod", ""))] = mods.get(str(row.get("mod", "")), 0) + 1
    total = sum(mods.values())
    pg = sum(n for mod, n in mods.items() if "pgpatcher" in mod.casefold())
    return {"status": "PASS" if total == 0 else "FAIL",
            "purple_outside_allowlist": total, "pgpatcher_purple": pg,
            "mods": dict(sorted(mods.items()))}


def gate_line(gate):
    if gate["status"] == "UNVERIFIED":
        return "[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)"
    if gate["status"] == "PASS":
        return "[textures] GATE purple outside allowlist 0 PASS"
    top = ", ".join("{} {}".format(m, n) for m, n in sorted(
        gate["mods"].items(), key=lambda kv: (-kv[1], kv[0]))[:5])
    return ("[textures] GATE purple outside allowlist {} FAIL "
            "(PGPatcher Output {}; top: {}); review before sign-off").format(
                gate["purple_outside_allowlist"], gate["pgpatcher_purple"], top)


def pgpatcher_purple_signature(profile_dir):
    """Digest of PURPLE rows owned by the PGPatcher output; None when there are none.

    A change from the signature recorded in the PGPatcher receipt means the
    generated meshes or textures still disagree, so go re-runs PGPatcher once.
    """
    import hashlib
    import json
    try:
        report = json.loads((Path(profile_dir) / "modops-textures.json")
                            .read_text(encoding="utf-8"))
        rows = report["rows"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(rows, list) or report.get("status") != "COMPLETE":
        return None
    meshes = sorted(str(row.get("mesh", "")).casefold() for row in rows
                    if isinstance(row, dict) and row.get("severity") == "PURPLE"
                    and "pgpatcher" in str(row.get("mod", "")).casefold())
    if not meshes:
        return None
    return hashlib.sha256("\n".join(meshes + [PGPATCHER_RERUN_TOKEN])
                          .encode("utf-8")).hexdigest()
