"""Pin already-present 1000-tier archives using publisher-confirmed identities only."""
from __future__ import annotations
import collections, hashlib, json, re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote
import modops
from modops_owner_click import ARCHIVE_KINDS, _identity
from modops_shared import hash_file, sha256_bytes
META_ID = re.compile(r"(?m)^(modID|fileID|md5)\s*=\s*(.*?)\s*$")
MD5 = re.compile(r"[0-9a-fA-F]{32}\Z")
SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")
SUFFIXES = frozenset((".zip", ".7z", ".rar"))
BATCH = 12
def metadata(archive: Path):
    sidecar = archive.with_name(archive.name + ".meta")
    if not sidecar.is_file() or sidecar.is_symlink() or sidecar.stat().st_size > 1024 * 1024: return {}
    fields = dict(META_ID.findall(sidecar.read_text(encoding="utf-8-sig", errors="replace")))
    try: modid, fileid = int(fields["modID"]), int(fields["fileID"])
    except (KeyError, ValueError): return {}
    if modid <= 0 or fileid <= 0: return {}
    dig = fields.get("md5", "").lower()
    return {"modid": modid, "fileid": fileid, "md5": dig if MD5.fullmatch(dig) else None, "path": str(sidecar)}
def file_hashes(path: Path):
    if path.is_symlink() or not path.is_file(): raise ValueError("unsafe/non-regular candidate: " + str(path))
    before = path.stat()
    if before.st_size <= 0: raise ValueError("zero-byte candidate: " + str(path))
    s, m = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(2 << 20), b""):
            s.update(chunk)
            m.update(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino): raise ValueError("candidate changed while hashing: " + str(path))
    return {"path": str(path), "name": path.name, "size": before.st_size, "mtime_ns": before.st_mtime_ns, "sha256": s.hexdigest(), "md5": m.hexdigest(), "meta": metadata(path)}
def check_destinations(catalogue, roots, destinations):
    cat, paths = Path(catalogue).resolve(), [Path(x).resolve() for x in destinations if x is not None]
    if len(set(paths)) != len(paths) or cat in paths: raise ValueError("destinations collide with each other or catalogue")
    for root in roots:
        rr = Path(root).resolve()
        if cat == rr or cat.is_relative_to(rr): raise ValueError("catalogue cannot be inside a read-only cache root")
        if any(p == rr or p.is_relative_to(rr) for p in paths): raise ValueError("report/progress overlaps read-only cache root")
def scan_roots(roots, *, progress=None):
    rows, errors = [], []
    for root in roots:
        if not root.is_dir(): continue
        for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
            if path.suffix.lower() not in SUFFIXES or path.is_symlink(): continue
            try: rows.append(file_hashes(path))
            except (OSError, ValueError) as exc: errors.append({"path": str(path), "error": type(exc).__name__, "reason": str(exc)[:180]})
            if progress and (len(rows) + len(errors)) % 25 == 0: modops.write_json(progress, {"stage": "hashing", "files_hashed": len(rows), "scan_errors": errors, "hashes": rows})
    return rows, errors
def nexus_identities(rows, *, lookup=None, progress=None):
    lookup, seen, errors, digests = lookup or modops.nexus_hash_batch, {}, [], sorted({r["md5"] for r in rows})
    for start in range(0, len(digests), BATCH):
        batch = digests[start:start + BATCH]
        try:
            data = lookup(batch)
            if not isinstance(data, dict): raise ValueError("invalid Nexus metadata response")
            for dig in batch:
                matches = data.get(dig, [])
                if not isinstance(matches, list): raise ValueError("invalid Nexus fileHash matches")
                ids = set()
                for obj in matches:
                    if isinstance(obj, dict) and type(obj.get("modId")) is not bool and type(obj.get("fileId")) is not bool:
                        try:
                            mid, fid = int(obj.get("modId")), int(obj.get("fileId"))
                            if mid > 0 and fid > 0: ids.add((mid, fid))
                        except (ValueError, TypeError): pass
                seen[dig] = sorted(ids)
        except (modops.ModopsError, OSError, ValueError) as exc:
            errors.append({"batch_start": start, "count": len(batch), "reason": f"{type(exc).__name__}: {str(exc)[:140]}"})
            for dig in batch: seen[dig] = []
        if progress:
            modops.write_json(progress, {"stage": "nexus-metadata", "metadata_checked": len(seen), "metadata_total": len(digests), "metadata_errors": errors, "identities_by_md5": seen})
    return seen, errors
def github_release(repo, tag, *, request=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo)): raise ValueError("invalid GitHub repository")
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", str(tag)): raise ValueError("invalid GitHub release tag")
    data = (request or modops.request_json)(f"{modops.GITHUB_API}/repos/{repo}/releases/tags/{quote(tag, safe='')}")
    if not isinstance(data, dict) or data.get("tag_name") != tag: raise ValueError("GitHub release tag mismatch")
    return data
def supported_github_candidate(e, record, release):
    assets = [a for a in release.get("assets", []) if isinstance(a, dict) and a.get("name") == e.get("archive") and a.get("name") == record["name"]]
    if len(assets) != 1: return None, "GitHub release asset missing/ambiguous"
    a = assets[0]
    if type(a.get("size")) is not int or a["size"] <= 0 or a["size"] != record["size"]: return None, "GitHub release asset size mismatch"
    if e.get("asset_id") is not None and a.get("id") != e["asset_id"]: return None, "GitHub release asset ID mismatch"
    dig = str(a.get("digest") or "")
    if dig:
        if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", dig): return None, "publisher digest invalid"
        if dig.split(":", 1)[1].lower() != record["sha256"]: return None, "publisher SHA256 mismatch"
        return "github_release_asset_sha256", None
    return "github_release_asset_size_and_name", None
def collect_decisions(entries, hashes, nexus_ids, *, github_request=None):
    groups, indexed, releases, rel_errors = collections.defaultdict(list), collections.defaultdict(list), {}, []
    for e in entries:
        if e.get("kind") in ARCHIVE_KINDS: groups[_identity(e)].append(e)
    for rec in hashes: indexed[rec["name"].casefold()].append(rec)
    for grp in groups.values():
        e = grp[0]
        if e["kind"] == "github" and e.get("archive") and indexed[e["archive"].casefold()]:
            key = (e["repo"], e["tag"])
            if key not in releases:
                try: releases[key] = github_release(*key, request=github_request)
                except (OSError, modops.ModopsError, ValueError) as exc:
                    releases[key] = None
                    rel_errors.append({"repo": key[0], "tag": key[1], "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
    accepted, conflicts, no_cand = [], [], 0
    for key, grp in sorted(groups.items()):
        e, ex_names, pins = grp[0], {g.get("archive") for g in grp if g.get("archive")}, {g["sha256"].lower() for g in grp if g.get("sha256")}
        if len(ex_names) > 1 or len(pins) > 1:
            conflicts.append({"identity": key, "reason": "conflicting catalogue archive/hash"})
            continue
        expected = next(iter(ex_names), None)
        if expected:
            options = list(indexed[expected.casefold()])
            if e["kind"] == "nexus" and type(e.get("modid")) is int and type(e.get("fileid")) is int:
                kids, seen = (e["modid"], e["fileid"]), {r["path"] for r in options}
                options += [r for r in hashes if r["path"] not in seen and kids in {tuple(v) for v in nexus_ids.get(r["md5"], [])}]
        else: options = hashes if e["kind"] == "nexus" else []
        proven, unproven = [], []
        for rec in options:
            method = reason = None
            if e["kind"] == "nexus":
                mid, fid = e.get("modid"), e.get("fileid")
                if type(mid) is not int or type(fid) is not int or mid < 1 or fid < 1: reason = "Nexus catalogue exact file ID unresolved"
                else:
                    official, mo2 = {tuple(v) for v in nexus_ids.get(rec["md5"], [])}, rec.get("meta") or {}
                    if (mid, fid) in official: method = "nexus_official_filehash_md5"
                    elif mo2.get("modid") == mid and mo2.get("fileid") == fid and mo2.get("md5") == rec["md5"] and not official: method = "mo2_meta_ids_md5"
                    else: reason = "Nexus file ID/MD5 mismatch" if official else "Nexus MD5 identity not proven"
            elif e["kind"] == "github":
                rel = releases.get((e["repo"], e["tag"]))
                method, reason = supported_github_candidate(e, rec, rel) if rel is not None else (None, "GitHub pinned release metadata unavailable")
            else: reason = "Direct HTTPS has no publisher archive identity"
            if method: proven.append((rec, method))
            elif expected and rec["name"].casefold() == expected.casefold(): unproven.append({"path": rec["path"], "reason": reason, "md5": rec["md5"], "sha256": rec["sha256"]})
        if unproven: conflicts.append({"identity": key, "reason": "unverified exact filename candidates", "candidates": unproven})
        if not proven:
            no_cand += 1
            continue
        if len({r["sha256"] for r, _ in proven}) != 1:
            conflicts.append({"identity": key, "reason": "multiple proven byte versions", "candidates": [r["path"] for r, _ in proven]})
            continue
        winner, method = sorted(proven, key=lambda x: (bool(expected) and x[0]["name"] != expected, x[0]["path"].casefold()))[0]
        renamed, dig = bool(expected) and expected != winner["name"] and e["kind"] == "nexus" and method == "nexus_official_filehash_md5", winner["sha256"]
        if pins and dig not in pins: conflicts.append({"identity": key, "reason": "existing catalogue SHA256 conflicts", "candidate_path": winner["path"]})
        elif expected and expected != winner["name"] and not renamed: conflicts.append({"identity": key, "reason": "archive filename case differs", "candidate_path": winner["path"]})
        else:
            accepted.append({"identity": key, "kind": e["kind"], "names": [g["name"] for g in grp], "path": winner["path"], "archive": winner["name"], "size": winner["size"], "sha256": dig, "md5": winner["md5"], "identity_source": method, "meta": winner.get("meta") or {}, "modid": e.get("modid"), "fileid": e.get("fileid"), "previously_pinned": bool(pins), "catalogue_archive_before": expected if renamed else None})
    return accepted, conflicts, no_cand, rel_errors, len(groups)
def prepare_updates(catalogue, accepted):
    updates, changed, newly_pinned = {nm: p for p in accepted for nm in p["names"]}, [], []
    for entry in catalogue["entries"]:
        if (pin := updates.get(entry.get("name"))) is None: continue
        if pin["kind"] != entry.get("kind"): raise ValueError("catalogue source kind changed")
        if entry.get("sha256") and entry["sha256"].lower() != pin["sha256"]: raise ValueError("catalogue pin changed during scan")
        new_arch = entry.get("archive") or pin["archive"]
        if pin.get("catalogue_archive_before") and new_arch == pin["catalogue_archive_before"]: new_arch = pin["archive"]
        modops.archive_name(new_arch)
        if new_arch != pin["archive"]: raise ValueError("candidate filename differs from catalogue")
        if entry.get("sha256") != pin["sha256"] or entry.get("archive") != new_arch or entry.get("archive_size_bytes") != pin["size"]:
            if not entry.get("sha256"): newly_pinned.append(entry["name"])
            entry.update(sha256=pin["sha256"], archive_size_bytes=pin["size"], archive=new_arch)
            changed.append(entry["name"])
    return changed, newly_pinned
def execute(catalogue_path, roots, output, *, progress=None, write=False, hash_scanner=None, nexus_lookup=None, github_request=None, entries=None):
    catalogue_path, roots = Path(catalogue_path), [Path(x).resolve() for x in roots]
    if len(set(roots)) != len(roots): raise ValueError("duplicate cache roots")
    check_destinations(catalogue_path, roots, [output, progress])
    original = catalogue_path.read_bytes()
    base_hash, raw = sha256_bytes(original), json.loads(original.decode("utf-8-sig"))
    if entries is None:
        entries = modops.read_catalogue(modops.Context(SimpleNamespace(profile="ModOps-Main", size=1000, command="pin-cache", catalog=str(catalogue_path), mo2=None, game_root=None, ini_dir=None, downloads=None, download_cache="none", backup_dir=None, tools_dir=None, dry_run=True, acquire_only=True, compact=False)))
    hashes, scan_errors = scan_roots(roots, progress=progress) if hash_scanner is None else hash_scanner(roots)
    nexus_ids, meta_errors = nexus_identities(hashes, lookup=nexus_lookup, progress=progress)
    accepted, conflicts, no_cand, rel_errors, identities = collect_decisions(entries, hashes, nexus_ids, github_request=github_request)
    fresh = [x for x in accepted if not x["previously_pinned"]]
    evidence = {"schema": "dbw.pin-cached-archives.v1", "mode": "WRITE" if write else "DRY_RUN", "catalogue_before_sha256": base_hash, "roots": [{"path": str(r), "exists": r.is_dir(), "mode": "READ_ONLY"} for r in roots], "counts": {"archive_uses": sum(e.get("kind") in ARCHIVE_KINDS for e in entries), "unique_identities": identities, "files_hashed": len(hashes), "hashed_bytes": sum(x["size"] for x in hashes), "new_pins_proven": len(fresh),
                           "proven_existing_pins": len(accepted) - len(fresh), "proven_nexus": sum(x["kind"] == "nexus" for x in fresh), "proven_github": sum(x["kind"] == "github" for x in fresh), "unmatched_identities": no_cand, "conflict_rows": len(conflicts), "scan_errors": len(scan_errors), "nexus_metadata_errors": len(meta_errors), "github_metadata_errors": len(rel_errors)}, "accepted": accepted, "conflicts": conflicts, "scan_errors": scan_errors,
                "nexus_metadata_errors": meta_errors, "github_metadata_errors": rel_errors, "guarantees": ["Nexus files matched to exact modID/fileID by official MD5 fileHash or MO2 .meta with matching MD5.", "No Nexus website file download or MO2/game/profile operation.", "All scanned cache roots are read-only.", "GitHub exact pinned release asset requires publisher digest, or name and size when digest unavailable."]}
    if write:
        if hash_file(catalogue_path) != base_hash: raise ValueError("catalogue changed during scan")
        for row in accepted:
            fh = file_hashes(Path(row["path"]))
            if any(fh[k] != row[k] for k in ("size", "md5", "sha256")): raise ValueError("cache bytes changed before write: " + row["path"])
        changed, newly_pinned = prepare_updates(raw, accepted)
        if changed: modops.write_catalogue(catalogue_path, raw)
        evidence["changed_catalogue_rows"], evidence["newly_pinned_names"] = changed, newly_pinned
    evidence["catalogue_after_sha256"] = hash_file(catalogue_path)
    modops.write_json(Path(output), evidence)
    if progress:
        modops.write_json(Path(progress), {"stage": "complete", "counts": evidence["counts"], "report": str(output), "written": bool(write), "catalogue_after_sha256": evidence["catalogue_after_sha256"]})
    return evidence
