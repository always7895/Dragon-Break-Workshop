"""One read-only reference index shared across a capacity-fix run.

For candidate ESP names, scan each selected loose file and BSA archive
just once. Indexed hits are conservative: unreadable/symlink/opaque
archive contents block compaction, even when no filename is identified.
"""
from __future__ import annotations

from pathlib import Path

from modops_archive_refs import ArchiveUnverified, _member, bsa_inventory
from modops_conflicts import ordered_mods
from modops_saverefs import collect_save_plugins

MEDIA = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav",
         ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png",
         ".jpg", ".jpeg", ".bmp", ".mp3", ".ogg", ".mp4"}
MAX_CONTENT = 128 << 20
STREAM_CHUNK = 8 << 20
HARD_CONTENT_CAP = 4 << 30


def build_reference_index(ctx, candidates, *, progress_every=5000):
    """Return hit reasons, cached saves, and auditable path/symlink metadata."""
    keys = {}
    for row in candidates:
        name = str(row.get("plugin", ""))
        if name.lower().endswith(".esp"):
            keys[name.casefold()] = {
                "ascii": name.encode("utf-8").lower(),
                "wide": name.encode("utf-16le").lower(),
                "provider": str(row.get("mod") or ""),
            }
    hits = {key: None for key in keys}
    symlinks, path_hits, archive_blocks, unreadable_blocks = [], [], [], []
    count_files = count_archives = 0
    try:
        owners = ordered_mods(ctx.profile_dir)
    except (OSError, ValueError):
        owners = []
    owners = list(dict.fromkeys(
        [v["provider"] for v in keys.values() if v["provider"]] + owners))
    folders = [Path(ctx.mo2) / "mods" / name for name in owners]
    folders.append(Path(ctx.mo2) / "overwrite")
    if getattr(ctx, "game", None):
        folders.append(Path(ctx.game) / "Data")
    seen = set()

    def remember(name, reason):
        if hits[name] is None:
            hits[name] = reason

    def compare_blob(raw, reason):
        low = raw.lower()
        for key, identity in keys.items():
            if hits[key] is None and (identity["ascii"] in low or identity["wide"] in low):
                remember(key, reason)

    def block_everything(reason):
        for key in keys:
            remember(key, reason)

    def block_unreadable(path, reason, exc=None):
        unreadable_blocks.append({
            "path": str(path),
            "reason": reason if exc is None else
                      f"{reason}: {type(exc).__name__}: {exc}"})
        block_everything("CONFIG_UNREADABLE")

    # Track the longest candidate representation for boundary-spanning
    # case-insensitive ASCII and UTF-16LE substring matches.
    overlap = max((max(len(info["ascii"]), len(info["wide"])) - 1
                   for info in keys.values()), default=0)

    for folder in folders:
        if folder.is_symlink():
            symlinks.append(str(folder))
            block_everything("EXTERNAL_LINK_UNVERIFIED")
            continue
        if not folder.is_dir():
            continue
        try:
            items = folder.rglob("*")
            for file in items:
                if file.is_symlink():
                    symlinks.append(str(file))
                    block_everything("EXTERNAL_LINK_UNVERIFIED")
                    continue
                if not file.is_file():
                    continue
                unique = str(file).casefold()
                if unique in seen:
                    continue
                seen.add(unique)
                count_files += 1
                if progress_every and count_files % progress_every == 0:
                    try:
                        print(f"[capacity-index] scanned {count_files} files, "
                              f"{count_archives} archives; candidates={len(keys)}",
                              flush=True)
                    except (OSError, ValueError):
                        pass  # stdout closure must not weaken the scan
                rel = file.relative_to(folder).as_posix().casefold()
                if ".modops-compact" in file.parts or file.name.startswith(".modops-"):
                    continue
                for key in keys:
                    if hits[key] is not None:
                        continue
                    if "facegendata" in rel and key in rel:
                        remember(key, "FACEGEN")
                    elif rel.startswith("sound/voice/") and "/" + key + "/" in "/" + rel + "/":
                        remember(key, "VOICE_FILES")
                    elif file.suffix.casefold() == ".seq" and file.stem.casefold() == Path(key).stem:
                        remember(key, "SEQ_FILE")
                    elif file.suffix.casefold() not in MEDIA and key in rel:
                        remember(key, "PATH_FILENAME_REFERENCE")
                        path_hits.append({"plugin": key, "path": str(file)})
                if file.suffix.casefold() == ".bsa":
                    count_archives += 1
                    try:
                        inventory = bsa_inventory(file)
                        # R1: residual bytes after counted names can contain
                        # stale references; never silently ignore them.
                        compare_blob(inventory.remainder, "ARCHIVE_FILENAME_REFERENCE")
                        with file.open("rb") as handle:
                            total = file.stat().st_size
                            for row in inventory:
                                compare_blob(row["name"].encode("utf-8", "replace"),
                                             "ARCHIVE_FILENAME_REFERENCE")
                                if not row["name"].casefold().endswith((".pex", ".dll")):
                                    continue
                                packed = row["length"]
                                try:
                                    raw = _member(
                                        handle, row["offset"], packed & 0x3fffffff,
                                        total, bool(row["flags"] & 4) ^
                                        bool(packed & 0x40000000),
                                        bsa=True, embedded=bool(row["flags"] & 0x100),
                                        version=row["version"])
                                    compare_blob(raw, "ARCHIVE_SCRIPT_DLL_REFERENCE")
                                except (ArchiveUnverified, OSError, ValueError) as exc:
                                    archive_blocks.append({
                                        "path": str(file),
                                        "reason": f"unverified script/DLL: {type(exc).__name__}: {exc}"})
                                    block_everything("ARCHIVE_SCRIPT_DLL_REFERENCE")
                    except (ArchiveUnverified, OSError, ValueError) as exc:
                        archive_blocks.append({
                            "path": str(file),
                            "reason": f"{type(exc).__name__}: {exc}"})
                        block_everything("ARCHIVE_UNVERIFIED")
                    continue
                if file.suffix.casefold() == ".ba2":
                    # R3: Fallout BA2 is not validated as an SSE loadable file.
                    archive_blocks.append({
                        "path": str(file), "reason": "BA2 archive unsupported for Skyrim SE"})
                    block_everything("ARCHIVE_UNVERIFIED")
                    continue
                if file.suffix.casefold() in MEDIA:
                    continue
                suffix = file.suffix.casefold()
                kind = ("PEX_GETFORMFROMFILE" if suffix == ".pex" else
                        "DLL_PLUGIN_REFERENCE" if suffix == ".dll" else
                        "CONFIG_FORMID_REFERENCE")
                try:
                    before = file.stat()
                    if before.st_size > HARD_CONTENT_CAP:
                        block_unreadable(file, "FILE_EXCEEDS_4_GIB_HARD_CAP")
                        continue
                    if before.st_size <= MAX_CONTENT:
                        compare_blob(file.read_bytes(), kind)
                    else:
                        previous = b""
                        with file.open("rb") as stream:
                            while True:
                                fragment = stream.read(STREAM_CHUNK)
                                if not fragment:
                                    break
                                chunk = previous + fragment
                                compare_blob(chunk, kind)
                                previous = chunk[-overlap:] if overlap else b""
                        after = file.stat()
                        if (after.st_size != before.st_size or
                                after.st_mtime_ns != before.st_mtime_ns):
                            block_unreadable(file, "FILE_CHANGED_DURING_SCAN")
                except (OSError, ValueError) as exc:
                    block_unreadable(file, "FILE_READ_FAILED", exc)
        except (OSError, ValueError, UnicodeError) as exc:
            block_unreadable(folder, "FOLDER_WALK_FAILED", exc)

    # Shared MO2 mod folders can be active in ANY profile. Do not limit
    # compaction protection to the currently selected profile.
    saves = collect_save_plugins(ctx, all_profiles=True)  # exactly once
    return {
        "hits": hits,
        "saves": saves,
        "symlink_blocks": symlinks,
        "path_name_blocks": path_hits,
        "archive_blocks": archive_blocks,
        "unreadable_blocks": unreadable_blocks,
        "scanned_files": count_files,
        "scanned_archives": count_archives,
        "candidate_count": len(keys),
    }
