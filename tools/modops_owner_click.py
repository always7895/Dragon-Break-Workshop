"""Offline, read-only owner click inventory for the 1000-tier acquisition plan.

This intentionally does not call acquire()/resolve_nexus(): their regular
inventory path writes Nexus progress into the live downloads directory.
It reuses the product's exact Nexus links and pinned SHA256 cache matcher,
but writes only the explicitly requested reports.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import html
import json
from pathlib import Path
import re
from types import SimpleNamespace
from urllib.parse import quote

import modops
from modops_sort import entry_category


ARCHIVE_KINDS = frozenset(("nexus", "github", "https", "direct"))
LOCAL_KINDS = frozenset(("local", "translation"))
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


def _identity(entry):
    kind = entry["kind"]
    if kind == "nexus":
        modid, fileid = entry.get("modid"), entry.get("fileid")
        if type(modid) is not int or modid < 1:
            raise ValueError("Nexus archive lacks modid: " + entry["name"])
        if type(fileid) is int and fileid > 0:
            return f"nexus:{modid}:{fileid}"
        # Keep unresolved catalogue rows visible; never silently substitute a
        # different Nexus version or main file for a missing optional file.
        return f"nexus:{modid}:UNRESOLVED:{entry['name']}"
    if kind == "github":
        repo, tag, archive = (str(entry.get(k) or "") for k in ("repo", "tag", "archive"))
        if not repo or not tag or not archive:
            raise ValueError("GitHub source incomplete: " + entry["name"])
        return "github:" + repo + ":" + tag + ":" + archive
    url = entry.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Direct HTTPS source incomplete: " + entry["name"])
    return kind + ":" + url + ":" + str(entry.get("archive") or "")


def _href(entry):
    kind = entry["kind"]
    if kind == "nexus":
        if type(entry.get("fileid")) is not int or entry["fileid"] <= 0:
            return ("https://www.nexusmods.com/skyrimspecialedition/mods/" +
                    str(entry["modid"]) + "?tab=files")
        return modops.nexus_link(entry)
    if kind == "github":
        repo, tag, archive = entry["repo"], entry["tag"], entry["archive"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError("invalid GitHub repo: " + entry["name"])
        return ("https://github.com/" + repo + "/releases/download/"
                + quote(str(tag), safe="") + "/" + quote(str(archive), safe=""))
    return entry["url"]


def _release_link(entry):
    return ("https://github.com/" + entry["repo"] + "/releases/tag/"
            + quote(str(entry["tag"]), safe=""))


def _catalogue_names(entries):
    return collections.Counter(e["name"] for e in entries)


def _reconcile(entries, report, summary, rows, size=1000):
    archive_entries = [e for e in entries if e.get("kind") in ARCHIVE_KINDS]
    owner_entries = [e for e in entries if e.get("kind") in LOCAL_KINDS]
    m = report["sections"]["masters"]
    f = report["sections"]["fomod"]
    checks = {
        "selected_vs_audit_manifest": _catalogue_names(entries) ==
                                      collections.Counter(e["name"] for e in m["fresh_manifest"]),
        "archives_vs_audit_classification": _catalogue_names(archive_entries) ==
             collections.Counter(e["name"] for e in f["classifications"]),
        "owner_local_vs_audit": collections.Counter(e["name"] for e in owner_entries) ==
                                collections.Counter(m["absent_owner_local_entries"]),
        "selected_total": len(entries) == report["entries"],
        "archive_total": len(archive_entries) == f["archive_entries"] ==
                         m["fresh_downloadable_entries"] == summary["archive_entries"],
        "owner_local_total": len(owner_entries) == report["owner_local_entries"] ==
                             summary["owner_local_entries_absent"],
        "blockers_count": len(rows) == summary["row_count"],
        "blockers_by_group": dict(collections.Counter(r["group"] for r in rows)) ==
                             summary["counts"],
        "tier_matches_size": report["size"] == size,
    }
    if not all(checks.values()):
        raise ValueError("T04 audit/catalogue reconciliation failed: " +
                         ", ".join(k for k, ok in checks.items() if not ok))
    return checks


def _normalized_title(value):
    value = str(value or "").casefold()
    value = re.sub(r"^v\d+\s+t\d+\s*[-:]\s*", "", value)
    value = re.sub(r"[- ]v?\d+(?:[.\-]\d+){1,4}(?:[a-z]\d*)?$", "", value)
    value = re.sub(r"\b(?:sse|se|ae|2k|4k|8k)\b", " ", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _nexus_metadata_candidates(roots):
    """Existing product MD5 metadata may suggest a source, never cached identity."""
    names = collections.defaultdict(set)
    for root in roots:
        path = root / ".modops-nexus-cache.json"
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for record in data.values():
            if not isinstance(record, dict):
                continue
            for hit in record.get("matches") or ():
                if not isinstance(hit, dict):
                    continue
                title = _normalized_title(hit.get("name"))
                mid, fid = hit.get("modId"), hit.get("fileId")
                if len(title) >= 9 and type(mid) is int and mid > 0 and type(fid) is int and fid > 0:
                    names[title].add((mid, fid, hit.get("name")))
    return names


def _local_candidate(entry, explicit, metadata):
    name = entry["name"]
    row = explicit.get(name)
    if row is not None:
        if not isinstance(row, dict) or type(row.get("modid")) is not int or row["modid"] <= 0:
            raise ValueError("invalid explicit local-source metadata: " + name)
        mid, fid = row["modid"], row.get("fileid")
        if fid is not None and (type(fid) is not int or fid <= 0):
            raise ValueError("invalid explicit Nexus file id: " + name)
        url = ("https://www.nexusmods.com/skyrimspecialedition/mods/" + str(mid) +
               ("?tab=files&file_id=" + str(fid) if fid else "?tab=files"))
        return {"status": "NEXUS_CANDIDATE", "url": url, "modid": mid,
                "fileid": fid, "source": str(row.get("source") or "reviewed_metadata"),
                "candidate_name": str(row.get("candidate_name") or name),
                "candidate_version": row.get("version"),
                "catalogue_version": entry.get("version"),
                "note": "Candidate only; version, FOMOD and compatibility must be checked"}
    candidates = metadata.get(_normalized_title(name), set())
    modids = {r[0] for r in candidates}
    if len(modids) == 1:
        mid, fid, title = sorted(candidates)[0]
        return {"status": "NEXUS_CANDIDATE", "modid": mid, "fileid": fid,
                "url": ("https://www.nexusmods.com/skyrimspecialedition/mods/" +
                        str(mid) + "?tab=files&file_id=" + str(fid)),
                "source": "historic_nexus_filehash_metadata",
                "candidate_name": title,
                "note": "Historic metadata match only; owner must recheck current file"}
    return {"status": "NO_PUBLIC_SOURCE", "url": None, "modid": None, "fileid": None,
            "source": "no_exact_public_metadata_match", "candidate_name": None,
            "note": "No confirmed public replacement in available metadata; local asset required"}


def build_inventory(entries, audit_report, audit_summary, blockers, roots, *,
                    candidates=None, size=1000):
    """Plan all archive sources for one tier without touching any cache/profile."""
    checks = _reconcile(entries, audit_report, audit_summary, blockers, size)
    candidates = candidates or {}
    if set(candidates) - {e["name"] for e in entries if e.get("kind") in LOCAL_KINDS}:
        raise ValueError("candidate map has unknown owner-local names")
    distinct = {}
    for entry in entries:
        if entry.get("kind") not in ARCHIVE_KINDS:
            continue
        key = _identity(entry)
        if key in distinct:
            distinct[key]["entries"].append(entry["name"])
            previous = distinct[key]["sha256"]
            current = entry.get("sha256")
            if previous and current and previous != current:
                raise ValueError("conflicting SHA256 for " + key)
            if not previous and current:
                distinct[key]["sha256"] = current
        else:
            distinct[key] = {"key": key, "entries": [entry["name"]],
                             "entry": entry, "sha256": entry.get("sha256")}
    verified = []
    missing = {"nexus": [], "github": [], "direct": []}
    for row in distinct.values():
        e = row["entry"]
        digest = row["sha256"]
        if digest and (not isinstance(digest, str) or not SHA256_RE.fullmatch(digest.lower())):
            raise ValueError("invalid SHA256: " + e["name"])
        digest = digest.lower() if digest else None
        found = None
        if digest and e.get("archive"):
            for root in roots:
                # Product cache-first SHA256 verifier with quarantine forbidden.
                view = SimpleNamespace(download_cache=root, acquire_only=True)
                hit = modops._verified_cache_archive(view, e["archive"], digest)
                if hit is not None:
                    found = hit
                    break
        record = {"key": row["key"], "kind": e["kind"],
                  "entries": row["entries"], "name": e["name"],
                  "archive": e.get("archive") or "", "sha256": digest,
                  "sha256_pin": "PINNED" if digest else "UNPINNED",
                  "cache_status": "SHA256_VERIFIED" if found else
                                  ("NO_EXACT_SHA_PIN" if not digest else "PINNED_BYTES_NOT_FOUND"),
                  "verified_path": str(found) if found else None,
                  "category": entry_category(e), "url": _href(e)}
        if e["kind"] == "nexus":
            record["fileid"] = e.get("fileid")
            record["file_id_status"] = ("EXACT" if type(e.get("fileid")) is int and
                                        e["fileid"] > 0 else "UNRESOLVED")
        if e["kind"] == "github":
            record["release_url"] = _release_link(e)
        if found:
            verified.append(record)
        else:
            missing["nexus" if e["kind"] == "nexus" else
                    "github" if e["kind"] == "github" else "direct"].append(record)
    metadata = _nexus_metadata_candidates(roots)
    owner_local = []
    for e in entries:
        if e.get("kind") not in LOCAL_KINDS:
            continue
        owner_local.append({"name": e["name"], "kind": e["kind"],
                            "candidate": _local_candidate(e, candidates, metadata)})
    count = {
        "audit_blocker_rows": len(blockers),
        "catalogue_tier_entries": len(entries),
        "archive_catalogue_entries": sum(len(x["entries"]) for x in
                                         [*verified, *missing["nexus"],
                                          *missing["github"], *missing["direct"]]),
        "unique_archive_identities": len(distinct),
        "duplicate_archive_uses": sum(len(x["entries"]) - 1 for x in distinct.values()),
        "sha256_verified": len(verified),
        "manual_nexus_clicks": len(missing["nexus"]),
        "nexus_unresolved_file_ids": sum(x.get("file_id_status") == "UNRESOLVED"
                                          for x in missing["nexus"]),
        "github_release_assets": len(missing["github"]),
        "direct_https_links": len(missing["direct"]),
        "archive_rows_to_obtain": sum(map(len, missing.values())),
        "missing_without_sha256_pin": sum(not x["sha256"] for group in missing.values()
                                          for x in group),
        "owner_local_total": len(owner_local),
        "owner_local_nexus_candidates": sum(x["candidate"]["status"] == "NEXUS_CANDIDATE"
                                           for x in owner_local),
        "owner_local_no_public_source": sum(x["candidate"]["status"] == "NO_PUBLIC_SOURCE"
                                            for x in owner_local),
    }
    if (count["archive_catalogue_entries"] != audit_summary["archive_entries"] or
            count["owner_local_total"] != audit_summary["owner_local_entries_absent"] or
            count["unique_archive_identities"] != count["sha256_verified"] +
            count["archive_rows_to_obtain"] or
            count["owner_local_total"] != count["owner_local_nexus_candidates"] +
            count["owner_local_no_public_source"]):
        raise ValueError("owner click list failed cardinality reconciliation")
    return {"schema": "dbw.owner-click-list.v1", "size": size,
            "source_audit": {"row_count": audit_summary["row_count"],
                             "groups": audit_summary["counts"],
                             "reconciliation": checks,
                             "expected_archive_entries": audit_summary["archive_entries"],
                             "expected_owner_local": audit_summary["owner_local_entries_absent"]},
            "cache_roots": [{"path": str(p), "exists": p.is_dir(),
                             "mode": "READ_ONLY"} for p in roots],
            "owner_download_target": str(roots[1] if len(roots) > 1 else roots[0]),
            "counts": count, "verified": verified, "missing": missing,
            "owner_local": owner_local,
            "caveats": [
                "Nexus website downloads are owner-click only; this report performs no HTTP download.",
                "Nexus MD5 identity is not an exact catalogue SHA256 pin; unpinned archives remain listed.",
                "GitHub releases lacking SHA256 cannot be treated as verified offline; pin publisher digest before unattended acquire.",
                "A public candidate is not proof of the same version, FOMOD choices or runtime compatibility.",
                "NO_PUBLIC_SOURCE means no exact source confirmed in the examined metadata, not proof of inexistence.",
            ]}


def _esc(value):
    return html.escape(str(value), quote=True)


def render_html(plan):
    counts = plan["counts"]
    target = plan["owner_download_target"]
    out = ['<!doctype html>', '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<title>Dragon Break Workshop | ' + str(plan["size"]) + '-tier owner click list</title>',
           '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:1080px;margin:2em auto;padding:0 1em;color:#222}'
           'h1,h2{line-height:1.2}li{margin:.35em 0;overflow-wrap:anywhere}'
           'a{color:#155f95}code{background:#f0f0f0;padding:.1em .3em}'
           'details{margin:1em 0;padding:.5em 1em;border:1px solid #ddd;border-radius:5px}'
           '.warn{border-left:3px solid #bc7600;padding-left:1em}'
           'small{color:#555}.stats{font-weight:600}</style></head><body>',
           '<h1>' + str(plan["size"]) + '-tier — owner manual download checklist</h1>',
           '<p class="stats">Audit: ' + str(counts["archive_catalogue_entries"]) +
           ' archive entries / ' + str(counts["unique_archive_identities"]) +
           ' unique files; ' + str(counts["sha256_verified"]) +
           ' exact SHA256-verified; ' + str(counts["archive_rows_to_obtain"]) +
           ' archive links remaining; ' + str(counts["owner_local_total"]) +
           ' additional owner-local entries (' +
           str(counts["owner_local_nexus_candidates"]) + ' Nexus candidates / ' +
           str(counts["owner_local_no_public_source"]) + ' no verified public source).</p>',
           '<p class="warn">This is a <strong>read-only owner click page</strong>. '
           'The owner must click every Nexus Files / Slow Download link; '
           'no Nexus download is automated. A page link alone does not prove installability. '
           'Files without pinned SHA256 remain unverified for the fresh-install audit.</p>',
           '<p>Place completed archives into <code>' + _esc(target) + '</code> '
           '(the product downloads directory), using their original filenames. '
           'If your browser saved to Downloads, move the finished files manually. '
           'Product cache-first acquisition then checks source identities and bytes.</p>']
    by_category = collections.defaultdict(list)
    for record in plan["missing"]["nexus"]:
        by_category[record["category"]].append(record)
    out.append('<h2>Nexus — ' + str(counts["manual_nexus_clicks"]) + ' manual clicks</h2>')
    for category, records in by_category.items():
        out.append('<details open><summary>' + _esc(category) + ' (' +
                   str(len(records)) + ')</summary><ol>')
        for x in records:
            coverage = (" [covers " + str(len(x["entries"])) + " catalogue entries]"
                        if len(x["entries"]) > 1 else "")
            method = ("FILE_ID_UNRESOLVED — select the exact version in Files manually"
                      if x["file_id_status"] == "UNRESOLVED"
                      else "Files / Slow Download")
            out.append('<li><a href="' + _esc(x["url"]) +
                       '" target="_blank" rel="noopener noreferrer">' + _esc(x["name"]) +
                       '</a> — <code>' + _esc(x["archive"]) + '</code>' +
                       _esc(coverage) + '; ' + _esc(method) + '; <small>' +
                       _esc(x["cache_status"]) + '</small></li>')
        out.append('</ol></details>')
    out.append('<h2>GitHub — ' + str(counts["github_release_assets"]) + ' assets</h2><ol>')
    for x in plan["missing"]["github"]:
        out.append('<li><a href="' + _esc(x["url"]) +
                   '" target="_blank" rel="noopener noreferrer">' + _esc(x["name"]) +
                   '</a> — <code>' + _esc(x["archive"]) + '</code>; ' +
                   '<a href="' + _esc(x["release_url"]) +
                   '" target="_blank" rel="noopener noreferrer">release page</a>; <small>' +
                   _esc(x["cache_status"]) + '</small></li>')
    out.append('</ol><h2>Direct HTTPS — ' +
               str(counts["direct_https_links"]) + ' assets</h2><ol>')
    for x in plan["missing"]["direct"]:
        out.append('<li><a href="' + _esc(x["url"]) +
                   '" target="_blank" rel="noopener noreferrer">' + _esc(x["name"]) +
                   '</a> — <code>' + _esc(x["archive"]) + '</code>; <small>' +
                   _esc(x["cache_status"]) + '</small></li>')
    out.append('</ol><h2>Owner-local — ' + str(counts["owner_local_total"]) +
               ' additional entries</h2><p>Public Nexus candidates are metadata only, '
               'not drop-in equivalents. Local overlays, custom patches and generated files '
               'may need their original source folders or regeneration.</p><ol>')
    for x in plan["owner_local"]:
        candidate = x["candidate"]
        if candidate["status"] == "NEXUS_CANDIDATE":
            version = (" · Nexus version " + _esc(candidate["candidate_version"])
                       if candidate.get("candidate_version") else "")
            link = ('<a href="' + _esc(candidate["url"]) +
                    '" target="_blank" rel="noopener noreferrer">candidate: ' +
                    _esc(candidate["candidate_name"]) + '</a> <small>(' +
                    _esc(candidate["source"]) + version + '; verify exact version)</small>')
        else:
            link = '<strong>NO_PUBLIC_SOURCE</strong>'
        out.append('<li>' + _esc(x["name"]) + ' — ' + link + '</li>')
    out.append('</ol><h2>Reconciliation / limitations</h2><p>Source audit: ' +
               str(counts["audit_blocker_rows"]) + ' blocker rows across ' +
               str(len(plan["source_audit"]["groups"])) + ' issue groups. '
               'One shared Nexus source covers two catalogue entries; it is listed once.</p><ul>')
    for note in plan["caveats"]:
        out.append('<li>' + _esc(note) + '</li>')
    out.append('</ul></body></html>')
    return "\n".join(out) + "\n"


def generate(*, catalogue, audit, summary, blockers_csv, roots, output_html,
             output_json, candidate_map=None, mo2_root=None, size=1000):
    roots = [Path(x).resolve() for x in roots]
    if len(set(roots)) != len(roots):
        raise ValueError("duplicate cache roots")
    for report in (Path(output_html), Path(output_json)):
        if any(report.resolve().is_relative_to(root) for root in roots):
            raise ValueError("report destination overlaps a read-only cache")
    with Path(blockers_csv).open("r", encoding="utf-8-sig", newline="") as handle:
        blockers = list(csv.DictReader(handle))
    ctxargs = SimpleNamespace(profile="ModOps-Main", size=size,
                              command="owner-click-list", catalog=str(catalogue),
                              mo2=str(mo2_root) if mo2_root else None,
                              game_root=None, ini_dir=None, downloads=None,
                              download_cache="none", backup_dir=None, tools_dir=None,
                              dry_run=True, acquire_only=True, compact=False)
    ctx = modops.Context(ctxargs)
    entries = modops.read_catalogue(ctx)
    modops.go_texture_tier(ctx, entries)  # same tier and rules as go
    plan = build_inventory(entries, modops.load_json(Path(audit)),
                           modops.load_json(Path(summary)), blockers, roots,
                           candidates=(modops.load_json(Path(candidate_map))
                                       if candidate_map else None), size=size)
    plan["catalogue_sha256"] = hashlib.sha256(Path(catalogue).read_bytes()).hexdigest()
    plan["reports"] = {"html": str(output_html), "json": str(output_json)}
    modops.write_json(Path(output_json), plan)
    modops.write_text(Path(output_html), render_html(plan))
    return plan


# ---------------------------------------------------------------- one owner click page (E8)
#
# One page for every Nexus archive the owner still has to download: the pending acquire list,
# the 4K upgrade list and the compatibility patch candidates. `modops.nexus_click_page` is a thin
# wrapper around write_owner_page, so every writer (acquire, add, compat publish) produces the
# same page. Offline: the only I/O is reading the cache indexes, hashing cached archives and one
# atomic write of the page.

OWNER_CLICK_PAGE = "modops-nexus-click.html"
OWNER_CLICK_LEGACY_PAGES = ("modops-nexus-click-4k.html", "modops-nexus-click-4k-part2.html")
OWNER_CLICK_STATE = ".modops-owner-click-state.json"
OWNER_CLICK_GROUPS = (
    ("required", "Required for go"),
    ("compat", "Compatibility patches"),
    ("4k", "4K texture upgrades"),
)
_GROUP_RANK = {key: rank for rank, (key, _) in enumerate(OWNER_CLICK_GROUPS)}
_VERIFIED = {}  # (path, size, mtime_ns, sha256, md5) -> bool; one hash pass per file state


def _exact_id(value):
    return type(value) is int and value > 0


def _cache_index_map(roots):
    """(modid, fileid) -> [(cached path, index row)] over every readable cache root. Read-only."""
    found = collections.defaultdict(list)
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for filename, row in modops.cache_index(root).items():
            if not isinstance(filename, str) or not isinstance(row, dict) or row.get("kind") != "nexus":
                continue
            try:
                key = (int(row["modid"]), int(row["fileid"]))
            except (KeyError, TypeError, ValueError):
                continue
            found[key].append((root / Path(filename).name, row))
    return found


def _verified_in_cache(index, key):
    """Cached path whose size, SHA256 and MD5 all match the index row; else None. Never quarantines."""
    for path, row in index.get(key, ()):
        try:
            if not path.is_file():
                continue
            info = path.stat()
            if info.st_size != row.get("size"):
                continue
            stamp = (str(path), info.st_size, info.st_mtime_ns, row.get("sha256"), row.get("md5"))
            if stamp not in _VERIFIED:
                _VERIFIED[stamp] = (modops.sha256(path) == row.get("sha256")
                                    and modops.md5(path) == row.get("md5"))
            if _VERIFIED[stamp]:
                return path
        except OSError:
            continue
    return None


def _file_url(modid, fileid):
    return modops.nexus_link({"modid": modid, "fileid": fileid})


def _page_url(modid):
    return f"https://www.nexusmods.com/skyrimspecialedition/mods/{modid}?tab=files"


def compat_download_ok(item):
    """A compatibility candidate is a download only when its file is confirmed: the archive index
    listed the patch plugin (file_check MATCH), screening did not refuse it (patch_check MISMATCH)
    and no unpinned FOMOD stands between it and an unattended install."""
    return (item.get("status") == "PENDING_OWNER_CLICK" and item.get("file_check") == "MATCH"
            and item.get("patch_check") != "MISMATCH" and not item.get("needs_pin")
            and _exact_id(item.get("file_id")) and _exact_id(item.get("nexus_modid")))


def owner_click_plan(*, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(),
                     cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k")):
    """Merge the three owner-download sources into one deduplicated plan.

    required: catalogue entries still missing (kind nexus only; GitHub and direct HTTPS assets
              are fetched unattended and never listed here).
    optional_4k: dicts with name, modid, fileid, archive (the go 4K upgrade list).
    compat_candidates: rows of modops_compat_patches report["candidates"]. Only rows that pass
              compat_download_ok become downloads; MASTERLIST_URL_ONLY, unresolved NEEDS_FILE and
              unconfirmed files (NAME_ONLY, MISMATCH, needs pin) go to the plain-URL section.
    needs_fomod_pin: {modid, fileid, name} rows. Info only, never a download.
    cache_roots: read-only cache folders; a row whose archive is there with verified hashes is
              dropped (only for the groups in cache_groups).
    arrived: (modid, fileid) pairs already in hand during an acquire run; dropped like cached rows.
    """
    rows, url_only = {}, {}
    counts = collections.Counter()
    pin_keys = set()
    for pin in needs_fomod_pin:
        if _exact_id(pin.get("modid")) and _exact_id(pin.get("fileid")):
            pin_keys.add((pin["modid"], pin["fileid"]))

    def add(group, key, mod_name, file_name, reason, patch_for=(), entry=None):
        counts["sources_" + group] += 1
        row = rows.get(key)
        if row is None:
            rows[key] = {"key": key, "modid": key[0], "fileid": key[1], "mod_name": mod_name,
                         "file_name": file_name, "url": _file_url(*key), "reasons": [reason],
                         "groups": {group}, "patch_for": list(patch_for), "entry": entry}
            return
        counts["merged_duplicates"] += 1
        if reason not in row["reasons"]:
            row["reasons"].append(reason)
        row["groups"].add(group)
        if not row["file_name"] and file_name:
            row["file_name"] = file_name
        if row.get("entry") is None and entry is not None:
            row["entry"] = entry
        for name in patch_for:
            if name not in row["patch_for"]:
                row["patch_for"].append(name)

    def add_url_only(group, modid, name, url_text, reason):
        counts["sources_" + group] += 1
        key = (modid, name)
        if key in url_only:
            counts["merged_duplicates"] += 1
            row = url_only[key]
            if reason not in row["reasons"]:
                row["reasons"].append(reason)
            for url in url_text:
                if url not in row["url_text"]:
                    row["url_text"].append(url)
            return
        url_only[key] = {"name": name, "modid": modid, "reasons": [reason],
                         "url_text": list(url_text), "page_url": _page_url(modid)}

    for entry in required:
        if entry.get("kind", "nexus") != "nexus":
            counts["non_nexus_skipped"] += 1
            continue
        name = str(entry.get("name") or "")
        archive = str(entry.get("archive") or entry.get("file_name") or "")
        modid = entry.get("modid")
        if not _exact_id(modid):
            raise ValueError("Nexus owner download lacks modid: " + name)
        if not _exact_id(entry.get("fileid")):
            add_url_only("required", modid, name, [], "required (no exact file id)")
            continue
        add("required", (modid, entry["fileid"]), name, archive, "required", entry=entry)

    for entry in optional_4k:
        name = str(entry.get("name") or "")
        modid = entry.get("modid")
        if not _exact_id(modid):
            raise ValueError("4K upgrade lacks modid: " + name)
        if not _exact_id(entry.get("fileid")):
            add_url_only("4k", modid, name, [], "4K (no exact file id)")
            continue
        add("4k", (modid, entry["fileid"]), name, str(entry.get("archive") or ""), "4K")

    for item in compat_candidates:
        status = item.get("status")
        if status not in ("PENDING_OWNER_CLICK", "NEEDS_FILE", "MASTERLIST_URL_ONLY"):
            counts["compat_not_listed"] += 1
            continue
        patch_for = [str(x) for x in (item.get("patch_for") or ())]
        owner = ", ".join(patch_for) if patch_for else str(item.get("trigger_plugin") or "")
        reason = "compatibility patch for " + owner
        plugins = item.get("patch_plugins") or []
        mod_name = str(plugins[0]) if plugins else str(item.get("trigger_plugin") or "")
        modid = item.get("nexus_modid")
        if compat_download_ok(item):
            add("compat", (modid, item["file_id"]), mod_name,
                str(item.get("file_name") or ""), reason, patch_for)
        elif _exact_id(modid):
            if status == "PENDING_OWNER_CLICK":
                reason += f" (file not confirmed: {item.get('file_check') or 'unchecked'}"
                reason += f"/{item.get('patch_check')})" if item.get("patch_check") else ")"
                counts["compat_unconfirmed"] += 1
            add_url_only("compat", modid, mod_name, list(item.get("url_text") or ()), reason)
        else:
            counts["compat_no_modid"] += 1

    info = {}
    for pin in needs_fomod_pin:
        if not (_exact_id(pin.get("modid")) and _exact_id(pin.get("fileid"))):
            raise ValueError("needs_fomod_pin row lacks exact modid/fileid")
        key = (pin["modid"], pin["fileid"])
        info[key] = {"modid": pin["modid"], "fileid": pin["fileid"],
                     "name": str(pin.get("name") or ""), "url": _file_url(*key)}
    for key in list(rows):
        if key in pin_keys and rows[key]["groups"] == {"compat"}:
            rows.pop(key)
            counts["fomod_pin_info_only"] += 1

    index = _cache_index_map(cache_roots)
    done = set((int(a), int(b)) for a, b in arrived)
    required_total = sum(1 for r in rows.values() if "required" in r["groups"])
    for key in list(rows):
        row = rows[key]
        group = min(row["groups"], key=_GROUP_RANK.__getitem__)
        if key in done or (group in cache_groups and _verified_in_cache(index, key) is not None):
            rows.pop(key)
            counts["cached_removed_" + group] += 1

    downloads = {g: [] for g, _ in OWNER_CLICK_GROUPS}
    for row in rows.values():
        group = min(row["groups"], key=_GROUP_RANK.__getitem__)
        row["group"] = group
        downloads[group].append(row)
    for group in downloads:
        downloads[group].sort(key=lambda r: (int((r.get("entry") or {}).get("priority", 0) or 0),
                                             r["mod_name"].casefold(), r["fileid"]))

    needed_required = len(downloads["required"])
    return {
        "schema": "dbw.owner-download-page.v1",
        "groups": downloads,
        "url_only": sorted(url_only.values(), key=lambda r: (r["name"].casefold(), r["modid"])),
        "needs_fomod_pin": sorted(info.values(), key=lambda r: (r["name"].casefold(), r["modid"])),
        "overall": {"total": required_total, "needed": needed_required,
                    "done": required_total - needed_required},
        "counts": {
            "groups": {g: len(downloads[g]) for g, _ in OWNER_CLICK_GROUPS},
            "download_rows": sum(len(v) for v in downloads.values()),
            "url_only_rows": len(url_only),
            "needs_fomod_pin_info": len(info),
            "sources": {g: counts["sources_" + g] for g, _ in OWNER_CLICK_GROUPS},
            "merged_duplicates": counts["merged_duplicates"],
            "cached_removed": {g: counts["cached_removed_" + g] for g, _ in OWNER_CLICK_GROUPS},
            "fomod_pin_info_only": counts["fomod_pin_info_only"],
            "non_nexus_skipped": counts["non_nexus_skipped"],
            "compat_not_listed": counts["compat_not_listed"],
            "compat_no_modid": counts["compat_no_modid"],
            "compat_unconfirmed": counts["compat_unconfirmed"],
        },
        "caveats": [
            "Nexus website downloads are owner-click only; this page performs no HTTP request.",
            "Rows are removed only when a cached archive matches its index size, SHA256 and MD5.",
            "A compatibility file is listed only after its archive index showed the patch plugin.",
            "FOMOD archives without a pinned option set are information only, never a download.",
        ],
    }


def _item(row, extra=""):
    link = html.escape(row["url"], quote=True)
    name = html.escape(row["mod_name"] + " (" + row["file_name"] + ")", quote=False)
    attr = f' data-group="{row["group"]}"' if row["group"] != "required" else ""
    return (f'<li{attr}><a href="{link}" target="_blank" rel="noopener noreferrer">{name}</a>'
            f' — click Files / Slow Download{extra}</li>')


def render_owner_download_html(plan):
    """The one page. The plain `<li><a href> — click Files / Slow Download</li>` row shape is kept
    for the required list (the add path reads it back); compatibility and 4K rows carry a
    data-group attribute so no reader mistakes them for required downloads."""
    counts, overall = plan["counts"], plan["overall"]
    refresh = max(overall["total"], counts["download_rows"]) > 25
    head = ['<!doctype html>', '<html lang="en"><meta charset="utf-8">']
    if refresh:
        head.append('<meta http-equiv="refresh" content="5">')
    head.append('<title>Dragon Break Workshop — manual Nexus downloads</title>')
    out = head + ['<h1>Download each Nexus archive yourself</h1>',
                  '<p>These are exact file pages. This tool never initiates a Nexus website download.</p>',
                  f'<p>Overall: {overall["done"]}/{overall["total"]} done; {overall["needed"]} needed. '
                  f'{overall["done"]} archive(s) arrived (MD5 verified) from the cache or downloads; '
                  'they need no click.</p>']
    required = plan["groups"]["required"]
    if not required:
        out.append('<p>Nothing to click.</p>')
    elif len(required) <= 25:
        out += ['<ol>'] + [_item(r) for r in required] + ['</ol>']
    else:
        from modops_sort import entry_category
        groups = {}
        for r in required:
            entry = r.get("entry") or {"name": r["mod_name"]}
            try:
                category = entry_category(entry)
            except ValueError:
                category = "Other"
            groups.setdefault(category, []).append(r)
        for category, rows in groups.items():
            out += [f'<h2>{html.escape(category)} — {len(rows)} needed</h2>', '<ol>'] \
                + [_item(r) for r in rows] + ['</ol>']
    compat = plan["groups"]["compat"]
    if compat:
        out += [f'<h2>Compatibility patches — {len(compat)} to download</h2>',
                '<p>Each file was matched to its patch plugin through the Nexus file list and archive index.</p>',
                '<ol>'] + [_item(r, "; " + _esc("; ".join(r["reasons"]))) for r in compat] + ['</ol>']
    optional = plan["groups"]["4k"]
    if optional:
        out += ['<h2>optional 4K upgrades</h2>',
                '<p>Not needed for this run: the installed texture file stays until the higher file arrives.</p>',
                '<ol>'] + [_item(r) for r in optional] + ['</ol>']
    if plan["url_only"]:
        out += [f'<h2>Plain URL only — {len(plan["url_only"])} without a confirmed file</h2>',
                '<p>No exact file is confirmed. Choose the file on the mod page yourself; these are plain text, not checked.</p>',
                '<ul>']
        for row in plan["url_only"]:
            extra = "".join(" · " + _esc(u) for u in row["url_text"])
            out.append('<li>' + _esc(row["name"]) + ' — <code>' + _esc(row["page_url"]) + '</code>; ' +
                       _esc("; ".join(row["reasons"])) + extra + '</li>')
        out.append('</ul>')
    if plan["needs_fomod_pin"]:
        out += [f'<h2>Info only: needs FOMOD pin — {len(plan["needs_fomod_pin"])} (not a download)</h2>',
                '<p>These archives have a FOMOD installer and no pinned option set, so they cannot be installed unattended. Nothing to download yet.</p>',
                '<ul>']
        for row in plan["needs_fomod_pin"]:
            out.append('<li>' + _esc(row["name"]) + ' — <code>' + _esc(row["url"]) + '</code></li>')
        out.append('</ul>')
    for note in plan["caveats"]:
        out.append('<p><small>' + _esc(note) + '</small></p>')
    out.append('</html>')
    return "\n".join(out) + "\n"


def _legacy_redirect(target):
    return ('<!doctype html>\n<html lang="en"><meta charset="utf-8">\n'
            '<title>Moved: manual Nexus downloads</title>\n'
            f'<meta http-equiv="refresh" content="0; url={_esc(target)}">\n'
            f'<p>This list moved to <a href="{_esc(target)}">{_esc(target)}</a>.</p>\n')


def write_owner_page(page, *, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(),
                     cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k"),
                     legacy="existing"):
    """Write the one owner click page atomically to `page`.

    legacy: "existing" rewrites the old 4K page names as redirect stubs only when they exist;
    True always writes them; False leaves them alone. Nothing is downloaded, moved or quarantined.
    Returns the plan dict with plan["page"] and plan["legacy"] paths.
    """
    from modops_shared import atomic_replace_bytes
    page = Path(page)
    plan = owner_click_plan(required=required, optional_4k=optional_4k,
                            compat_candidates=compat_candidates, needs_fomod_pin=needs_fomod_pin,
                            cache_roots=cache_roots, arrived=arrived, cache_groups=cache_groups)
    plan["target"] = str(page.parent)
    atomic_replace_bytes(page, render_owner_download_html(plan).encode("utf-8"), make_parents=True)
    plan["page"] = str(page)
    plan["legacy"] = []
    if legacy and page.name == OWNER_CLICK_PAGE:
        for name in OWNER_CLICK_LEGACY_PAGES:
            stub = page.parent / name
            if legacy is True or stub.is_file():
                atomic_replace_bytes(stub, _legacy_redirect(OWNER_CLICK_PAGE).encode("utf-8"),
                                     make_parents=True)
                plan["legacy"].append(str(stub))
    return plan


def write_owner_download_page(downloads_dir, *, write_legacy=True, **sources):
    return write_owner_page(Path(downloads_dir) / OWNER_CLICK_PAGE, legacy=bool(write_legacy), **sources)


# ---------------------------------------------------------------- state between writers

_COMPAT_KEYS = ("status", "file_check", "patch_check", "needs_pin", "nexus_modid", "file_id",
                "file_name", "patch_plugins", "patch_for", "trigger_plugin", "url_text")


def load_state(downloads):
    path = Path(downloads) / OWNER_CLICK_STATE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(downloads, **changes):
    """Merge the given keys (optional_4k, compat_candidates, needs_fomod_pin) into the saved state."""
    from modops_shared import atomic_replace_bytes
    state = load_state(downloads)
    for key, value in changes.items():
        if value is not None:
            if key == "compat_candidates":
                value = [{k: item.get(k) for k in _COMPAT_KEYS} for item in value]
            state[key] = value
    try:
        atomic_replace_bytes(Path(downloads) / OWNER_CLICK_STATE,
                             (json.dumps(state, indent=1, sort_keys=True) + "\n").encode("utf-8"),
                             make_parents=True)
    except OSError:
        pass
    return state


def write_page_with_state(ctx, required, *, arrived=(), optional=None, compat=None, pins=None):
    """The writer every owner-page caller with a Context uses. `optional`, `compat` and `pins`
    replace the saved 4K, compatibility and FOMOD rows when given (None keeps the saved ones),
    so a writer that knows only the required list never drops the other groups."""
    downloads = Path(ctx.downloads)
    state = save_state(downloads, optional_4k=None if optional is None else list(optional),
                       compat_candidates=compat, needs_fomod_pin=pins)
    roots = [p for p in (getattr(ctx, "download_cache", None), downloads) if p]
    return modops.nexus_click_page(
        list(required), downloads / OWNER_CLICK_PAGE, arrived=arrived,
        optional=state.get("optional_4k") or (), compat_candidates=state.get("compat_candidates") or (),
        needs_fomod_pin=state.get("needs_fomod_pin") or (), cache_roots=roots,
        cache_groups=("compat", "4k"))
