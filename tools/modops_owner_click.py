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


def _reconcile(entries, report, summary, rows):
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
        "tier_is_1000": report["size"] == 1000,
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
                    candidates=None):
    """Plan all 1000-tier archive sources without touching any cache/profile."""
    checks = _reconcile(entries, audit_report, audit_summary, blockers)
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
    return {"schema": "dbw.owner-click-list.v1", "size": 1000,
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
           '<title>Dragon Break Workshop | 1000-tier owner click list</title>',
           '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:1080px;margin:2em auto;padding:0 1em;color:#222}'
           'h1,h2{line-height:1.2}li{margin:.35em 0;overflow-wrap:anywhere}'
           'a{color:#155f95}code{background:#f0f0f0;padding:.1em .3em}'
           'details{margin:1em 0;padding:.5em 1em;border:1px solid #ddd;border-radius:5px}'
           '.warn{border-left:3px solid #bc7600;padding-left:1em}'
           'small{color:#555}.stats{font-weight:600}</style></head><body>',
           '<h1>1000-tier — owner manual download checklist</h1>',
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
             output_json, candidate_map=None, mo2_root=None):
    roots = [Path(x).resolve() for x in roots]
    if len(set(roots)) != len(roots):
        raise ValueError("duplicate cache roots")
    for report in (Path(output_html), Path(output_json)):
        if any(report.resolve().is_relative_to(root) for root in roots):
            raise ValueError("report destination overlaps a read-only cache")
    with Path(blockers_csv).open("r", encoding="utf-8-sig", newline="") as handle:
        blockers = list(csv.DictReader(handle))
    ctxargs = SimpleNamespace(profile="ModOps-Main", size=1000,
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
                                       if candidate_map else None))
    plan["catalogue_sha256"] = hashlib.sha256(Path(catalogue).read_bytes()).hexdigest()
    plan["reports"] = {"html": str(output_html), "json": str(output_json)}
    modops.write_json(Path(output_json), plan)
    modops.write_text(Path(output_html), render_html(plan))
    return plan
