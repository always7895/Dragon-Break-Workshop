"""One read-only reference index shared across a capacity-fix run."""
from __future__ import annotations
from pathlib import Path
from modops_archive_refs import ArchiveUnverified, bsa_inventory, bsa_member_data
from modops_conflicts import ordered_mods
from modops_saverefs import collect_save_plugins
MEDIA = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png", ".jpg", ".jpeg", ".bmp", ".mp3", ".ogg", ".mp4"}
MAX_CONTENT, STREAM_CHUNK, HARD_CONTENT_CAP = 128 << 20, 8 << 20, 4 << 30
def build_reference_index(ctx, candidates, *, progress_every=5000):
    keys = {str(r.get("plugin", "")).casefold(): {"ascii": str(r.get("plugin", "")).encode("utf-8").lower(), "wide": str(r.get("plugin", "")).encode("utf-16le").lower(), "provider": str(r.get("mod") or "")}
            for r in candidates if str(r.get("plugin", "")).lower().endswith(".esp")}
    hits, symlinks, path_hits, archive_blocks, unreadable_blocks = {k: None for k in keys}, [], [], [], []
    count_files = count_archives = 0
    try: owners = ordered_mods(ctx.profile_dir)
    except (OSError, ValueError): owners = []
    owners = list(dict.fromkeys([v["provider"] for v in keys.values() if v["provider"]] + owners))
    folders = [Path(ctx.mo2) / "mods" / n for n in owners] + [Path(ctx.mo2) / "overwrite"] + ([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else [])
    seen, overlap = set(), max((max(len(v["ascii"]), len(v["wide"])) - 1 for v in keys.values()), default=0)
    def remember(name, reason):
        if hits[name] is None: hits[name] = reason
    def compare_blob(raw, reason):
        low = raw.lower()
        for k, ident in keys.items():
            if hits[k] is None and (ident["ascii"] in low or ident["wide"] in low): hits[k] = reason
    def block_everything(reason):
        for k in keys: remember(k, reason)
    def block_unreadable(path, reason, exc=None):
        unreadable_blocks.append({"path": str(path), "reason": reason if exc is None else f"{reason}: {type(exc).__name__}: {exc}"})
        block_everything("CONFIG_UNREADABLE")
    for folder in folders:
        if folder.is_symlink():
            symlinks.append(str(folder))
            block_everything("EXTERNAL_LINK_UNVERIFIED")
            continue
        if not folder.is_dir(): continue
        try:
            for file in folder.rglob("*"):
                if file.is_symlink():
                    symlinks.append(str(file))
                    block_everything("EXTERNAL_LINK_UNVERIFIED")
                    continue
                if not file.is_file() or (uid := str(file).casefold()) in seen: continue
                seen.add(uid)
                count_files += 1
                if progress_every and count_files % progress_every == 0:
                    try: print(f"[capacity-index] scanned {count_files} files, {count_archives} archives; candidates={len(keys)}", flush=True)
                    except (OSError, ValueError): pass
                rel = file.relative_to(folder).as_posix().casefold()
                if ".modops-compact" in file.parts or file.name.startswith(".modops-"): continue
                sfx = file.suffix.casefold()
                for k in keys:
                    if hits[k] is not None: continue
                    if "facegendata" in rel and k in rel: remember(k, "FACEGEN")
                    elif rel.startswith("sound/voice/") and f"/{k}/" in f"/{rel}/": remember(k, "VOICE_FILES")
                    elif sfx == ".seq" and file.stem.casefold() == Path(k).stem: remember(k, "SEQ_FILE")
                    elif sfx not in MEDIA and k in rel:
                        remember(k, "PATH_FILENAME_REFERENCE")
                        path_hits.append({"plugin": k, "path": str(file)})
                if sfx == ".bsa":
                    count_archives += 1
                    try:
                        inv = bsa_inventory(file)
                        compare_blob(inv.remainder, "ARCHIVE_FILENAME_REFERENCE")
                        with file.open("rb") as handle:
                            total = file.stat().st_size
                            for row in inv:
                                compare_blob(row["name"].encode("utf-8", "replace"), "ARCHIVE_FILENAME_REFERENCE")
                                if row["name"].casefold().endswith((".pex", ".dll")):
                                    try: compare_blob(bsa_member_data(handle, row, total), "ARCHIVE_SCRIPT_DLL_REFERENCE")
                                    except (ArchiveUnverified, OSError, ValueError) as exc:
                                        archive_blocks.append({"path": str(file), "reason": f"unverified script/DLL: {type(exc).__name__}: {exc}"})
                                        block_everything("ARCHIVE_SCRIPT_DLL_REFERENCE")
                    except (ArchiveUnverified, OSError, ValueError) as exc:
                        archive_blocks.append({"path": str(file), "reason": f"{type(exc).__name__}: {exc}"})
                        block_everything("ARCHIVE_UNVERIFIED")
                    continue
                if sfx == ".ba2":
                    archive_blocks.append({"path": str(file), "reason": "BA2 archive unsupported for Skyrim SE"})
                    block_everything("ARCHIVE_UNVERIFIED")
                    continue
                if sfx in MEDIA: continue
                kind = "PEX_GETFORMFROMFILE" if sfx == ".pex" else "DLL_PLUGIN_REFERENCE" if sfx == ".dll" else "CONFIG_FORMID_REFERENCE"
                try:
                    if (before := file.stat()).st_size > HARD_CONTENT_CAP:
                        block_unreadable(file, "FILE_EXCEEDS_4_GIB_HARD_CAP")
                        continue
                    if before.st_size <= MAX_CONTENT: compare_blob(file.read_bytes(), kind)
                    else:
                        prev = b""
                        with file.open("rb") as stream:
                            while (frag := stream.read(STREAM_CHUNK)):
                                chunk = prev + frag
                                compare_blob(chunk, kind)
                                prev = chunk[-overlap:] if overlap else b""
                        after = file.stat()
                        if after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns: block_unreadable(file, "FILE_CHANGED_DURING_SCAN")
                except (OSError, ValueError) as exc: block_unreadable(file, "FILE_READ_FAILED", exc)
        except (OSError, ValueError, UnicodeError) as exc: block_unreadable(folder, "FOLDER_WALK_FAILED", exc)
    return {"hits": hits, "saves": collect_save_plugins(ctx, all_profiles=True), "symlink_blocks": symlinks, "path_name_blocks": path_hits, "archive_blocks": archive_blocks, "unreadable_blocks": unreadable_blocks, "scanned_files": count_files, "scanned_archives": count_archives, "candidate_count": len(keys)}
