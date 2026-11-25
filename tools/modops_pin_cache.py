"""Pin already-present 1000-tier archives using publisher-confirmed identities only.

Read-only archive roots; this command never downloads or installs.  --write is
required to atomically update the explicitly supplied catalogue.  All network
activity is metadata-only through the product's existing Nexus/GitHub clients.
"""
from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace

import modops
from modops_owner_click import ARCHIVE_KINDS, _identity

META_ID = re.compile(r"(?m)^(modID|fileID|md5)\s*=\s*(.*?)\s*$")
MD5 = re.compile(r"[0-9a-fA-F]{32}\Z")
SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")
SUFFIXES = frozenset((".zip", ".7z", ".rar"))
BATCH = 12


def metadata(archive: Path):
    """MO2 sidecar identity; do not read/report signed CDN URLs or user data."""
    sidecar = archive.with_name(archive.name + ".meta")
    if not sidecar.is_file() or sidecar.is_symlink():
        return {}
    if sidecar.stat().st_size > 1024 * 1024:
        return {}
    data = sidecar.read_text(encoding="utf-8-sig", errors="replace")
    fields = dict(META_ID.findall(data))
    try:
        modid, fileid = int(fields["modID"]), int(fields["fileID"])
    except (KeyError, ValueError):
        return {}
    if modid <= 0 or fileid <= 0:
        return {}
    digest = fields.get("md5", "").lower()
    return {"modid": modid, "fileid": fileid,
            "md5": digest if MD5.fullmatch(digest) else None,
            "path": str(sidecar)}


def file_hashes(path: Path):
    """Hash without modifying or following links; reject a changing file."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("unsafe/non-regular candidate: " + str(path))
    before = path.stat()
    if before.st_size <= 0:
        raise ValueError("zero-byte candidate: " + str(path))
    s, m = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(2 << 20), b""):
            s.update(chunk)
            m.update(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
            after.st_size, after.st_mtime_ns, after.st_ino):
        raise ValueError("candidate changed while hashing: " + str(path))
    return {"path": str(path), "name": path.name, "size": before.st_size,
            "mtime_ns": before.st_mtime_ns, "sha256": s.hexdigest(),
            "md5": m.hexdigest(), "meta": metadata(path)}


def check_destinations(catalogue, roots, destinations):
    cat = Path(catalogue).resolve()
    paths = [Path(x).resolve() for x in destinations if x is not None]
    if len(set(paths)) != len(paths) or cat in paths:
        raise ValueError("destinations collide with each other or catalogue")
    for root in roots:
        rr = Path(root).resolve()
        if cat == rr or cat.is_relative_to(rr):
            raise ValueError("catalogue cannot be inside a read-only cache root")
        if any(p == rr or p.is_relative_to(rr) for p in paths):
            raise ValueError("report/progress overlaps read-only cache root")


def scan_roots(roots, *, progress=None):
    rows, errors = [], []
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
            if path.suffix.lower() not in SUFFIXES or path.is_symlink():
                continue
            try:
                rows.append(file_hashes(path))
            except (OSError, ValueError) as exc:
                errors.append({"path": str(path), "error": type(exc).__name__,
                               "reason": str(exc)[:180]})
            if progress and (len(rows) + len(errors)) % 25 == 0:
                modops.write_json(progress, {"stage": "hashing",
                    "files_hashed": len(rows), "scan_errors": errors,
                    "hashes": rows})
    return rows, errors


def nexus_identities(rows, *, lookup=None, progress=None):
    """Official SkyrimSE Nexus MD5 fileHash, batches of at most 12."""
    lookup = lookup or modops.nexus_hash_batch
    seen = {}
    errors = []
    digests = sorted({r["md5"] for r in rows})
    for start in range(0, len(digests), BATCH):
        batch = digests[start:start+BATCH]
        try:
            data = lookup(batch)
            if not isinstance(data, dict):
                raise ValueError("invalid Nexus metadata response")
            for digest in batch:
                matches = data.get(digest, [])
                if not isinstance(matches, list):
                    raise ValueError("invalid Nexus fileHash matches")
                ids = set()
                for obj in matches:
                    if not isinstance(obj, dict):
                        continue
                    mid, fid = obj.get("modId"), obj.get("fileId")
                    try:
                        if type(mid) is bool or type(fid) is bool:
                            continue
                        mid, fid = int(mid), int(fid)
                    except (ValueError, TypeError):
                        continue
                    if mid > 0 and fid > 0:
                        ids.add((mid, fid))
                seen[digest] = sorted(ids)
        except (modops.ModopsError, OSError, ValueError) as exc:
            # Never promote an unqueried digest to publisher-confirmed identity.
            errors.append({"batch_start": start, "count": len(batch),
                           "reason": type(exc).__name__ + ": " + str(exc)[:140]})
            for digest in batch:
                seen[digest] = []
        if progress:
            modops.write_json(progress, {"stage": "nexus-metadata",
                "metadata_checked": len(seen), "metadata_total": len(digests),
                "metadata_errors": errors, "identities_by_md5": seen})
    return seen, errors


def github_release(repo, tag, *, request=None):
    request = request or modops.request_json
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo)):
        raise ValueError("invalid GitHub repository")
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", str(tag)):
        raise ValueError("invalid GitHub release tag")
    url = (modops.GITHUB_API + "/repos/" + repo + "/releases/tags/" +
           __import__("urllib.parse", fromlist=["quote"]).quote(tag, safe=""))
    data = request(url)
    if not isinstance(data, dict) or data.get("tag_name") != tag:
        raise ValueError("GitHub release tag mismatch")
    return data


def supported_github_candidate(e, record, release):
    """Require the exact pinned tag/asset, and publisher digest or size+name."""
    assets = [a for a in release.get("assets", []) if isinstance(a, dict) and
              a.get("name") == e.get("archive") and
              a.get("name") == record["name"]]
    if len(assets) != 1:
        return None, "GitHub release asset missing/ambiguous"
    a = assets[0]
    if type(a.get("size")) is not int or a["size"] <= 0 or a["size"] != record["size"]:
        return None, "GitHub release asset size mismatch"
    if e.get("asset_id") is not None and a.get("id") != e["asset_id"]:
        return None, "GitHub release asset ID mismatch"
    digest = str(a.get("digest") or "")
    if digest:
        if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
            return None, "publisher digest invalid"
        if digest.split(":", 1)[1].lower() != record["sha256"]:
            return None, "publisher SHA256 mismatch"
        return "github_release_asset_sha256", None
    return "github_release_asset_size_and_name", None


def collect_decisions(entries, hashes, nexus_ids, *, github_request=None):
    groups = collections.defaultdict(list)
    for e in entries:
        if e.get("kind") in ARCHIVE_KINDS:
            groups[_identity(e)].append(e)

    indexed = collections.defaultdict(list)
    for record in hashes:
        indexed[record["name"].casefold()].append(record)
    releases, release_errors = {}, []
    for group in groups.values():
        e = group[0]
        if e["kind"] != "github" or not e.get("archive"):
            continue
        if not indexed[e["archive"].casefold()]:
            continue
        key = (e["repo"], e["tag"])
        if key not in releases:
            try:
                releases[key] = github_release(*key, request=github_request)
            except (OSError, modops.ModopsError, ValueError) as exc:
                releases[key] = None
                release_errors.append({"repo": key[0], "tag": key[1],
                                       "error": type(exc).__name__ + ": " + str(exc)[:160]})

    accepted, conflicts, no_candidate = [], [], 0
    for key, group in sorted(groups.items()):
        e = group[0]
        existing_names = {g.get("archive") for g in group if g.get("archive")}
        pins = {g["sha256"].lower() for g in group if g.get("sha256")}
        if len(existing_names) > 1 or len(pins) > 1:
            conflicts.append({"identity": key, "reason": "conflicting catalogue archive/hash"})
            continue
        expected = next(iter(existing_names)) if existing_names else None
        if expected:
            options = list(indexed[expected.casefold()])
            if e["kind"] == "nexus" and type(e.get("modid")) is int and type(e.get("fileid")) is int:
                # The publisher MD5 proves identity, so a differently named file
                # of the exact mod and file id is also a candidate.
                key_ids = (e["modid"], e["fileid"])
                seen = {r["path"] for r in options}
                options += [r for r in hashes if r["path"] not in seen
                            and key_ids in {tuple(v) for v in nexus_ids.get(r["md5"], [])}]
        elif e["kind"] == "nexus":
            # Missing filename: official MD5 may identify an existing cache file.
            options = hashes
        else:
            options = []
        proven, unproven = [], []
        for record in options:
            path = Path(record["path"])
            method = None
            reason = None
            if e["kind"] == "nexus":
                mid, fid = e.get("modid"), e.get("fileid")
                if type(mid) is not int or type(fid) is not int or mid < 1 or fid < 1:
                    reason = "Nexus catalogue exact file ID unresolved"
                else:
                    official = {tuple(v) for v in nexus_ids.get(record["md5"], [])}
                    mo2 = record.get("meta") or {}
                    mo2_proof = (mo2.get("modid") == mid and mo2.get("fileid") == fid and
                                 mo2.get("md5") == record["md5"])
                    if (mid, fid) in official:
                        method = "nexus_official_filehash_md5"
                    elif mo2_proof and not official:
                        method = "mo2_meta_ids_md5"
                    else:
                        reason = ("Nexus file ID/MD5 mismatch" if official else
                                  "Nexus MD5 identity not proven")
                # Only report unproven same-filename records. Blank-filename
                # catalogue rows could otherwise generate 900x675 noise.
            elif e["kind"] == "github":
                release = releases.get((e["repo"], e["tag"]))
                if release is not None:
                    method, reason = supported_github_candidate(e, record, release)
                else:
                    reason = "GitHub pinned release metadata unavailable"
            else:
                reason = "Direct HTTPS has no publisher archive identity"
            if method:
                proven.append((record, method))
            elif expected and record["name"].casefold() == expected.casefold():
                unproven.append({"path": record["path"], "reason": reason,
                                 "md5": record["md5"], "sha256": record["sha256"]})
        if unproven:
            conflicts.append({"identity": key, "reason": "unverified exact filename candidates",
                              "candidates": unproven})
        if not proven:
            no_candidate += 1
            continue
        values = {r["sha256"] for r, _ in proven}
        if len(values) != 1:
            conflicts.append({"identity": key, "reason": "multiple proven byte versions",
                              "candidates": [r["path"] for r, _ in proven]})
            continue
        winner, method = sorted(proven, key=lambda x: (
            bool(expected) and x[0]["name"] != expected, x[0]["path"].casefold()))[0]
        renamed = (bool(expected) and expected != winner["name"]
                   and e["kind"] == "nexus" and method == "nexus_official_filehash_md5")
        digest = winner["sha256"]
        if pins and digest not in pins:
            conflicts.append({"identity": key, "reason": "existing catalogue SHA256 conflicts",
                              "candidate_path": winner["path"]})
            continue
        if expected and expected != winner["name"] and not renamed:
            # Windows names may compare case-insensitively, but the actual
            # bytes are found by cache matcher only with the literal filename.
            conflicts.append({"identity": key, "reason": "archive filename case differs",
                              "candidate_path": winner["path"]})
            continue
        accepted.append({"identity": key, "kind": e["kind"],
                         "names": [g["name"] for g in group],
                         "path": winner["path"], "archive": winner["name"],
                         "size": winner["size"], "sha256": digest,
                         "md5": winner["md5"], "identity_source": method,
                         "meta": winner.get("meta") or {},
                         "modid": e.get("modid"), "fileid": e.get("fileid"),
                         "previously_pinned": bool(pins),
                         "catalogue_archive_before": expected if renamed else None})
    return accepted, conflicts, no_candidate, release_errors, len(groups)


def prepare_updates(catalogue, accepted):
    """Only alter selected named source rows; never overwrite an existing pin."""
    updates = {name: pin for pin in accepted for name in pin["names"]}
    changed, newly_pinned = [], []
    for entry in catalogue["entries"]:
        pin = updates.get(entry.get("name"))
        if pin is None:
            continue
        if pin["kind"] != entry.get("kind"):
            raise ValueError("catalogue source kind changed")
        if entry.get("sha256") and entry["sha256"].lower() != pin["sha256"]:
            raise ValueError("catalogue pin changed during scan")
        new_archive = entry.get("archive") or pin["archive"]
        if pin.get("catalogue_archive_before") and new_archive == pin["catalogue_archive_before"]:
            # Publisher-MD5-proven file under another name: record the real
            # filename so cache lookups by name find the verified bytes.
            new_archive = pin["archive"]
        modops.archive_name(new_archive)
        if new_archive != pin["archive"]:
            raise ValueError("candidate filename differs from catalogue")
        updates_needed = (entry.get("sha256") != pin["sha256"] or
                          entry.get("archive") != new_archive or
                          entry.get("archive_size_bytes") != pin["size"])
        if updates_needed:
            if not entry.get("sha256"):
                newly_pinned.append(entry["name"])
            entry["sha256"] = pin["sha256"]
            entry["archive_size_bytes"] = pin["size"]
            entry["archive"] = new_archive
            changed.append(entry["name"])
    return changed, newly_pinned


def execute(catalogue_path, roots, output, *, progress=None, write=False,
            hash_scanner=None, nexus_lookup=None, github_request=None, entries=None):
    catalogue_path = Path(catalogue_path)
    roots = [Path(x).resolve() for x in roots]
    if len(set(roots)) != len(roots):
        raise ValueError("duplicate cache roots")
    check_destinations(catalogue_path, roots, [output, progress])
    original = catalogue_path.read_bytes()
    base_hash = hashlib.sha256(original).hexdigest()
    raw = json.loads(original.decode("utf-8-sig"))
    if entries is None:
        ctx = modops.Context(SimpleNamespace(
            profile="ModOps-Main", size=1000, command="pin-cache",
            catalog=str(catalogue_path), mo2=None, game_root=None,
            ini_dir=None, downloads=None, download_cache="none",
            backup_dir=None, tools_dir=None, dry_run=True,
            acquire_only=True, compact=False))
        entries = modops.read_catalogue(ctx)
    if hash_scanner is None:
        hashes, scan_errors = scan_roots(roots, progress=progress)
    else:
        hashes, scan_errors = hash_scanner(roots)
    nexus_ids, metadata_errors = nexus_identities(
        hashes, lookup=nexus_lookup, progress=progress)
    accepted, conflicts, no_candidate, release_errors, identities = collect_decisions(
        entries, hashes, nexus_ids, github_request=github_request)
    fresh = [x for x in accepted if not x["previously_pinned"]]
    evidence = {
        "schema": "dbw.pin-cached-archives.v1",
        "mode": "WRITE" if write else "DRY_RUN",
        "catalogue_before_sha256": base_hash,
        "roots": [{"path": str(r), "exists": r.is_dir(), "mode": "READ_ONLY"} for r in roots],
        "counts": {"archive_uses": sum(e.get("kind") in ARCHIVE_KINDS for e in entries),
                   "unique_identities": identities,
                   "files_hashed": len(hashes), "hashed_bytes": sum(x["size"] for x in hashes),
                   "new_pins_proven": len(fresh), "proven_existing_pins": len(accepted) - len(fresh),
                   "proven_nexus": sum(x["kind"] == "nexus" for x in fresh),
                   "proven_github": sum(x["kind"] == "github" for x in fresh),
                   "unmatched_identities": no_candidate,
                   "conflict_rows": len(conflicts), "scan_errors": len(scan_errors),
                   "nexus_metadata_errors": len(metadata_errors),
                   "github_metadata_errors": len(release_errors)},
        "accepted": accepted, "conflicts": conflicts,
        "scan_errors": scan_errors, "nexus_metadata_errors": metadata_errors,
        "github_metadata_errors": release_errors,
        "guarantees": ["Nexus files matched to exact modID/fileID by official MD5 fileHash or MO2 .meta with matching MD5.",
                       "No Nexus website file download or MO2/game/profile operation.",
                       "All scanned cache roots are read-only.",
                       "GitHub exact pinned release asset requires publisher digest, or name and size when digest unavailable."]
    }
    if write:
        if hashlib.sha256(catalogue_path.read_bytes()).hexdigest() != base_hash:
            raise ValueError("catalogue changed during scan")
        # Rehash *every* promoted file just before the atomic catalogue write.
        for row in accepted:
            fresh_hash = file_hashes(Path(row["path"]))
            if any(fresh_hash[k] != row[k] for k in ("size", "md5", "sha256")):
                raise ValueError("cache bytes changed before write: " + row["path"])
        changed, newly_pinned = prepare_updates(raw, accepted)
        if changed:
            modops.write_catalogue(catalogue_path, raw)
        evidence["changed_catalogue_rows"] = changed
        evidence["newly_pinned_names"] = newly_pinned
    evidence["catalogue_after_sha256"] = hashlib.sha256(catalogue_path.read_bytes()).hexdigest()
    modops.write_json(Path(output), evidence)
    if progress:
        modops.write_json(Path(progress), {"stage": "complete", "counts": evidence["counts"],
                                          "report": str(output), "written": bool(write),
                                          "catalogue_after_sha256": evidence["catalogue_after_sha256"]})
    return evidence
