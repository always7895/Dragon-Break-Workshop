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


def build_reference_index(ctx, candidates):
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
    symlinks, path_hits, archive_blocks = [], [], []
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
                if file.stat().st_size > MAX_CONTENT:
                    block_everything("CONFIG_UNREADABLE")
                    continue
                try:
                    data = file.read_bytes()
                except OSError:
                    block_everything("CONFIG_UNREADABLE")
                    continue
                suffix = file.suffix.casefold()
                kind = ("PEX_GETFORMFROMFILE" if suffix == ".pex" else
                        "DLL_PLUGIN_REFERENCE" if suffix == ".dll" else
                        "CONFIG_FORMID_REFERENCE")
                compare_blob(data, kind)
        except (OSError, ValueError, UnicodeError):
            block_everything("CONFIG_UNREADABLE")

    saves = collect_save_plugins(ctx)  # exactly once for all candidates
    return {
        "hits": hits,
        "saves": saves,
        "symlink_blocks": symlinks,
        "path_name_blocks": path_hits,
        "archive_blocks": archive_blocks,
        "scanned_files": count_files,
        "scanned_archives": count_archives,
        "candidate_count": len(keys),
    }
