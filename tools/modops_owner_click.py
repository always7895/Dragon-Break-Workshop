"""Offline, read-only owner click inventory for the 1000-tier acquisition plan."""
import collections, csv, html, json, re, time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote
import modops
from modops_shared import atomic_replace_bytes, hash_file, read_json_or
from modops_sort import entry_category
ARCHIVE_KINDS = frozenset(("nexus", "github", "https", "direct"))
LOCAL_KINDS = frozenset(("local", "translation"))
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
OWNER_CLICK_PAGE = "modops-nexus-click.html"
OWNER_CLICK_LEGACY_PAGES = ("modops-nexus-click-4k.html", "modops-nexus-click-4k-part2.html")
OWNER_CLICK_STATE = ".modops-owner-click-state.json"
OWNER_CLICK_GROUPS = (("required", "Required for go"), ("compat", "Compatibility patches"), ("4k", "4K texture upgrades"))
_GROUP_RANK = {k: i for i, (k, _) in enumerate(OWNER_CLICK_GROUPS)}
_VERIFIED = {}
_STYLE = '<style>body{font:15px/1.6 system-ui,"Microsoft JhengHei",sans-serif;max-width:1100px;margin:1.5em auto;padding:0 1.2em;color:#1f2328;background:#fafbfc}ol li{margin:.55em 0;padding:.25em .4em;border-radius:6px}ol a:link,ol a:visited,.todo{display:inline-block;background:#0b57d0;color:#fff;border:2px solid #0b57d0;border-radius:6px;padding:2px 10px;text-decoration:none;font-weight:600}ol li.done a:link,ol li.done a:visited,.done{display:inline-block;background:#e6f4ea;color:#3c4043;border:2px solid #81c995;border-radius:6px;padding:2px 10px;text-decoration:line-through;font-weight:500}ol a:hover{filter:brightness(.93)}.unmark{display:none;margin-left:6px}ol li.done .unmark{display:inline-block}#dbw-bar{position:sticky;top:0;background:#fafbfc;padding:.4em 0}</style>'  # :visited looks unclicked: browser history from older pages must not fake a click
_CLICK_JS = Path(__file__).resolve().parents[1].joinpath("config", "owner-click.js").read_text(encoding="utf-8")
_COMPAT_KEYS = ("status", "file_check", "patch_check", "needs_pin", "nexus_modid", "file_id", "file_name", "patch_plugins", "patch_for", "trigger_plugin", "url_text", "size_bytes", "file_version", "file_category", "checked_at")
OPTIONAL_SECTIONS = ((None, "optional 4K upgrades", "Not needed for this run: the installed texture file stays until the higher file arrives."), ("renewal", "Same-category renewals", "Optional: each file replaces an installed mod after the renewal gates pass."),
                     ("expansion", "Modlist expansion", "Optional: added by tier curation; go lists a file as required once its tier is selected."))
def modid_bad(mid): return mid < 1
def _exact_id(value): return type(value) is int and value > 0
def _file_url(modid, fileid): return modops.nexus_link({"modid": modid, "fileid": fileid})
def _page_url(modid): return f"https://www.nexusmods.com/skyrimspecialedition/mods/{modid}?tab=files"
def _release_link(entry): return f"https://github.com/{entry['repo']}/releases/tag/{quote(str(entry['tag']), safe='')}"
def _catalogue_names(entries): return collections.Counter(e["name"] for e in entries)
def _esc(value): return html.escape(str(value), quote=True)
def _text(value): return html.escape(html.unescape(str(value)), quote=False)  # Nexus names arrive entity-encoded (CC&#39;s)
def _meta(e):
    size = next((v for k in ("size_bytes", "archive_size_bytes") if _exact_id(v := e.get(k))), None)
    return {"kind": e.get("kind") if e.get("kind") in ("renewal", "expansion") else None, "trigger": e.get("trigger_plugin"), "size_bytes": size, "version": e.get("file_version") or e.get("version"), "category": e.get("file_category") or e.get("category"), "checked_at": e.get("checked_at")}
def _details(row):
    meta, notes = row.get("meta") or {}, [r for r in row["reasons"] if r not in ("required", "4K")]
    pairs = [str(p) for p in [*row["patch_for"], meta.get("trigger")] if p and not any(str(p) in n for n in notes)]
    size, at = meta.get("size_bytes"), meta.get("checked_at")
    parts = [*notes, pairs and "pairs with " + ", ".join(pairs), meta.get("version") and f"version {meta['version']}", size and (f"{size / 2**20:,.1f} MB" if size >= 2**20 else f"{size / 1024:,.1f} KB"), meta.get("category"), isinstance(at, (int, float)) and at > 0 and time.strftime("checked %Y-%m-%d %H:%M UTC", time.gmtime(at))]
    return f" <small>{_text('; '.join(str(p) for p in parts if p))}</small>" if any(parts) else ""
def _a(url, text): return f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{_esc(text)}</a>'
def _identity(entry):
    kind = entry["kind"]
    if kind == "nexus":
        mid, fid = entry.get("modid"), entry.get("fileid")
        if type(mid) is not int or modid_bad(mid): raise ValueError("Nexus archive lacks modid: " + entry["name"])
        return f"nexus:{mid}:{fid}" if _exact_id(fid) else f"nexus:{mid}:UNRESOLVED:{entry['name']}"
    if kind == "github":
        repo, tag, arch = (str(entry.get(k) or "") for k in ("repo", "tag", "archive"))
        if not repo or not tag or not arch: raise ValueError("GitHub source incomplete: " + entry["name"])
        return f"github:{repo}:{tag}:{arch}"
    url = entry.get("url")
    if not isinstance(url, str) or not url.startswith("https://"): raise ValueError("Direct HTTPS source incomplete: " + entry["name"])
    return f"{kind}:{url}:{entry.get('archive') or ''}"
def _href(entry):
    kind = entry["kind"]
    if kind == "nexus": return modops.nexus_link(entry) if _exact_id(entry.get("fileid")) else _page_url(entry["modid"])
    if kind == "github":
        repo = entry["repo"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo): raise ValueError("invalid GitHub repo: " + entry["name"])
        return f"https://github.com/{repo}/releases/download/{quote(str(entry['tag']), safe='')}/{quote(str(entry['archive']), safe='')}"
    return entry["url"]
def _reconcile(entries, report, summary, rows, size=1000):
    arch, owner = [e for e in entries if e.get("kind") in ARCHIVE_KINDS], [e for e in entries if e.get("kind") in LOCAL_KINDS]
    m, f = report["sections"]["masters"], report["sections"]["fomod"]
    checks = {"selected_vs_audit_manifest": _catalogue_names(entries) == collections.Counter(e["name"] for e in m["fresh_manifest"]), "archives_vs_audit_classification": _catalogue_names(arch) == collections.Counter(e["name"] for e in f["classifications"]), "owner_local_vs_audit": collections.Counter(e["name"] for e in owner) == collections.Counter(m["absent_owner_local_entries"]), "selected_total": len(entries) == report["entries"],
              "archive_total": len(arch) == f["archive_entries"] == m["fresh_downloadable_entries"] == summary["archive_entries"], "owner_local_total": len(owner) == report["owner_local_entries"] == summary["owner_local_entries_absent"], "blockers_count": len(rows) == summary["row_count"], "blockers_by_group": dict(collections.Counter(r["group"] for r in rows)) == summary["counts"], "tier_matches_size": report["size"] == size}
    if not all(checks.values()): raise ValueError("T04 audit/catalogue reconciliation failed: " + ", ".join(k for k, ok in checks.items() if not ok))
    return checks
def _normalized_title(value):
    val = re.sub(r"^v\d+\s+t\d+\s*[-:]\s*", "", str(value or "").casefold())
    val = re.sub(r"[- ]v?\d+(?:[.\-]\d+){1,4}(?:[a-z]\d*)?$", "", val)
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\b(?:sse|se|ae|2k|4k|8k)\b", " ", val)))
def _nexus_metadata_candidates(roots):
    names = collections.defaultdict(set)
    for root in roots:
        data = read_json_or(root / ".modops-nexus-cache.json", None)
        if not isinstance(data, dict): continue
        for rec in data.values():
            for hit in (rec.get("matches") or () if isinstance(rec, dict) else ()):
                if isinstance(hit, dict):
                    title, mid, fid = _normalized_title(hit.get("name")), hit.get("modId"), hit.get("fileId")
                    if len(title) >= 9 and _exact_id(mid) and _exact_id(fid): names[title].add((mid, fid, hit.get("name")))
    return names
def _local_candidate(entry, explicit, metadata):
    name = entry["name"]
    if (row := explicit.get(name)) is not None:
        if not isinstance(row, dict) or not _exact_id(row.get("modid")): raise ValueError("invalid explicit local-source metadata: " + name)
        mid, fid = row["modid"], row.get("fileid")
        if fid is not None and not _exact_id(fid): raise ValueError("invalid explicit Nexus file id: " + name)
        return {"status": "NEXUS_CANDIDATE", "url": _file_url(mid, fid) if fid else _page_url(mid), "modid": mid, "fileid": fid, "source": str(row.get("source") or "reviewed_metadata"), "candidate_name": str(row.get("candidate_name") or name), "candidate_version": row.get("version"), "catalogue_version": entry.get("version"), "note": "Candidate only; version, FOMOD and compatibility must be checked"}
    cands = metadata.get(_normalized_title(name), set())
    if len({r[0] for r in cands}) == 1:
        mid, fid, title = sorted(cands)[0]
        return {"status": "NEXUS_CANDIDATE", "modid": mid, "fileid": fid, "url": _file_url(mid, fid), "source": "historic_nexus_filehash_metadata", "candidate_name": title, "note": "Historic metadata match only; owner must recheck current file"}
    return {"status": "NO_PUBLIC_SOURCE", "url": None, "modid": None, "fileid": None, "source": "no_exact_public_metadata_match", "candidate_name": None, "note": "No confirmed public replacement in available metadata; local asset required"}
def build_inventory(entries, audit_report, audit_summary, blockers, roots, *, candidates=None, size=1000):
    checks, candidates = _reconcile(entries, audit_report, audit_summary, blockers, size), candidates or {}
    if set(candidates) - {e["name"] for e in entries if e.get("kind") in LOCAL_KINDS}: raise ValueError("candidate map has unknown owner-local names")
    distinct = {}
    for e in entries:
        if e.get("kind") not in ARCHIVE_KINDS: continue
        key = _identity(e)
        if key in distinct:
            distinct[key]["entries"].append(e["name"])
            prev, cur = distinct[key]["sha256"], e.get("sha256")
            if prev and cur and prev != cur: raise ValueError("conflicting SHA256 for " + key)
            distinct[key]["sha256"] = prev or cur
        else: distinct[key] = {"key": key, "entries": [e["name"]], "entry": e, "sha256": e.get("sha256")}
    verified, missing, src = [], {"nexus": [], "github": [], "direct": []}, __import__("modops_sources")
    mirrors = src.all_direct_mirrors()
    for row in distinct.values():
        e, dig = row["entry"], row["sha256"]
        if dig and (not isinstance(dig, str) or not SHA256_RE.fullmatch(dig.lower())): raise ValueError("invalid SHA256: " + e["name"])
        dig = dig.lower() if dig else None
        found = next((hit for root in roots if dig and e.get("archive") and (hit := modops._verified_cache_archive(SimpleNamespace(download_cache=root, acquire_only=True), e["archive"], dig)) is not None), None)
        rec = {"key": row["key"], "kind": e["kind"], "entries": row["entries"], "name": e["name"], "archive": e.get("archive") or "", "sha256": dig, "sha256_pin": "PINNED" if dig else "UNPINNED", "verified_path": str(found) if found else None, "cache_status": "SHA256_VERIFIED" if found else ("NO_EXACT_SHA_PIN" if not dig else "PINNED_BYTES_NOT_FOUND"), "category": entry_category(e), "url": _href(e)}
        if e["kind"] == "nexus": rec.update(fileid=e.get("fileid"), file_id_status="EXACT" if _exact_id(e.get("fileid")) else "UNRESOLVED")
        if e["kind"] == "github": rec["release_url"] = _release_link(e)
        bucket = "nexus" if e["kind"] == "nexus" else "github" if e["kind"] == "github" else "direct"
        if bucket == "nexus" and (mir := src._mirror_for(e, mirrors)): bucket = rec.update(kind="mirror", mirror=mir.get("repo") or mir.get("url")) or ("github" if mir.get("repo") else "direct")  # go fetches it: not an owner click
        (verified if found else missing[bucket]).append(rec)
    metadata = _nexus_metadata_candidates(roots)
    owner_local = [{"name": e["name"], "kind": e["kind"], "candidate": _local_candidate(e, candidates, metadata)} for e in entries if e.get("kind") in LOCAL_KINDS]
    count = {"audit_blocker_rows": len(blockers), "catalogue_tier_entries": len(entries), "archive_catalogue_entries": sum(len(x["entries"]) for x in [*verified, *missing["nexus"], *missing["github"], *missing["direct"]]), "unique_archive_identities": len(distinct), "duplicate_archive_uses": sum(len(x["entries"]) - 1 for x in distinct.values()), "sha256_verified": len(verified), "manual_nexus_clicks": len(missing["nexus"]), "nexus_unresolved_file_ids": sum(x.get("file_id_status") == "UNRESOLVED" for x in missing["nexus"]), "github_release_assets": len(missing["github"]), "direct_https_links": len(missing["direct"]), "archive_rows_to_obtain": sum(map(len, missing.values())), "missing_without_sha256_pin": sum(not x["sha256"] for g in missing.values() for x in g),
             "owner_local_total": len(owner_local), "owner_local_nexus_candidates": sum(x["candidate"]["status"] == "NEXUS_CANDIDATE" for x in owner_local), "owner_local_no_public_source": sum(x["candidate"]["status"] == "NO_PUBLIC_SOURCE" for x in owner_local)}
    if (count["archive_catalogue_entries"] != audit_summary["archive_entries"] or count["owner_local_total"] != audit_summary["owner_local_entries_absent"] or count["unique_archive_identities"] != count["sha256_verified"] + count["archive_rows_to_obtain"] or count["owner_local_total"] != count["owner_local_nexus_candidates"] + count["owner_local_no_public_source"]):
        raise ValueError("owner click list failed cardinality reconciliation")
    return {"schema": "dbw.owner-click-list.v1", "size": size, "source_audit": {"row_count": audit_summary["row_count"], "groups": audit_summary["counts"], "reconciliation": checks, "expected_archive_entries": audit_summary["archive_entries"], "expected_owner_local": audit_summary["owner_local_entries_absent"]}, "cache_roots": [{"path": str(p), "exists": p.is_dir(), "mode": "READ_ONLY"} for p in roots], "owner_download_target": str(roots[1] if len(roots) > 1 else roots[0]), "counts": count, "verified": verified, "missing": missing, "owner_local": owner_local, "caveats": ["Nexus website downloads are owner-click only; this report performs no HTTP download.", "Nexus MD5 identity is not an exact catalogue SHA256 pin; unpinned archives remain listed.",
                        "GitHub releases lacking SHA256 cannot be treated as verified offline; pin publisher digest before unattended acquire.", "A public candidate is not proof of the same version, FOMOD choices or runtime compatibility.", "NO_PUBLIC_SOURCE means no exact source confirmed in the examined metadata, not proof of inexistence."]}
def render_html(plan):
    c, target = plan["counts"], plan["owner_download_target"]
    out = ['<!doctype html>', '<html lang="en"><head><meta charset="utf-8">', '<meta name="viewport" content="width=device-width,initial-scale=1">', f'<title>Dragon Break Workshop | {plan["size"]}-tier owner click list</title>', '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:1080px;margin:2em auto;padding:0 1em;color:#222}h1,h2{line-height:1.2}li{margin:.35em 0;overflow-wrap:anywhere}a{color:#155f95}code{background:#f0f0f0;padding:.1em .3em}details{margin:1em 0;padding:.5em 1em;border:1px solid #ddd;border-radius:5px}.warn{border-left:3px solid #bc7600;padding-left:1em}small{color:#555}.stats{font-weight:600}</style></head><body>', f'<h1>{plan["size"]}-tier — owner manual download checklist</h1>',
           f'<p class="stats">Audit: {c["archive_catalogue_entries"]} archive entries / {c["unique_archive_identities"]} unique files; {c["sha256_verified"]} exact SHA256-verified; {c["archive_rows_to_obtain"]} archive links remaining; {c["owner_local_total"]} additional owner-local entries ({c["owner_local_nexus_candidates"]} Nexus candidates / {c["owner_local_no_public_source"]} no verified public source).</p>', '<p class="warn">This is a <strong>read-only owner click page</strong>. The owner must click every Nexus Files / Slow Download link; no Nexus download is automated. A page link alone does not prove installability. Files without pinned SHA256 remain unverified for the fresh-install audit.</p>',
           f'<p>Place completed archives into <code>{_esc(target)}</code> (the product downloads directory), using their original filenames. If your browser saved to Downloads, move the finished files manually. Product cache-first acquisition then checks source identities and bytes.</p>', f'<h2>Nexus — {c["manual_nexus_clicks"]} manual clicks</h2>']
    by_cat = collections.defaultdict(list)
    for rec in plan["missing"]["nexus"]: by_cat[rec["category"]].append(rec)
    for cat, recs in by_cat.items():
        out.append(f'<details open><summary>{_esc(cat)} ({len(recs)})</summary><ol>')
        for x in recs:
            cov = f" [covers {len(x['entries'])} catalogue entries]" if len(x["entries"]) > 1 else ""
            meth = "FILE_ID_UNRESOLVED — select the exact version in Files manually" if x["file_id_status"] == "UNRESOLVED" else "Files / Slow Download"
            out.append(f'<li>{_a(x["url"], x["name"])} — <code>{_esc(x["archive"])}</code>{_esc(cov)}; {_esc(meth)}; <small>{_esc(x["cache_status"])}</small></li>')
        out.append('</ol></details>')
    out.append(f'<h2>GitHub — {c["github_release_assets"]} assets</h2><ol>')
    out.extend(f'<li>{_a(x["url"], x["name"])} — <code>{_esc(x["archive"])}</code>; {_a(x["release_url"], "release page")}; <small>{_esc(x["cache_status"])}</small></li>' for x in plan["missing"]["github"])
    out.append(f'</ol><h2>Direct HTTPS — {c["direct_https_links"]} assets</h2><ol>')
    out.extend(f'<li>{_a(x["url"], x["name"])} — <code>{_esc(x["archive"])}</code>; <small>{_esc(x["cache_status"])}</small></li>' for x in plan["missing"]["direct"])
    out.append(f'</ol><h2>Owner-local — {c["owner_local_total"]} additional entries</h2><p>Public Nexus candidates are metadata only, not drop-in equivalents. Local overlays, custom patches and generated files may need their original source folders or regeneration.</p><ol>')
    for x in plan["owner_local"]:
        cand = x["candidate"]
        if cand["status"] == "NEXUS_CANDIDATE":
            ver = f" · Nexus version {_esc(cand['candidate_version'])}" if cand.get("candidate_version") else ""
            link = f'{_a(cand["url"], "candidate: " + cand["candidate_name"])} <small>({_esc(cand["source"])}{ver}; verify exact version)</small>'
        else: link = '<strong>NO_PUBLIC_SOURCE</strong>'
        out.append(f'<li>{_esc(x["name"])} — {link}</li>')
    out.append(f'</ol><h2>Reconciliation / limitations</h2><p>Source audit: {c["audit_blocker_rows"]} blocker rows across {len(plan["source_audit"]["groups"])} issue groups. One shared Nexus source covers two catalogue entries; it is listed once.</p><ul>')
    out.extend(f'<li>{_esc(n)}</li>' for n in plan["caveats"])
    out.append('</ul></body></html>')
    return "\n".join(out) + "\n"
def generate(*, catalogue, audit, summary, blockers_csv, roots, output_html, output_json, candidate_map=None, mo2_root=None, size=1000):
    roots = [Path(x).resolve() for x in roots]
    if len(set(roots)) != len(roots): raise ValueError("duplicate cache roots")
    if any(Path(r).resolve().is_relative_to(root) for r in (output_html, output_json) for root in roots): raise ValueError("report destination overlaps a read-only cache")
    with Path(blockers_csv).open("r", encoding="utf-8-sig", newline="") as h: blockers = list(csv.DictReader(h))
    ctx = modops.Context(SimpleNamespace(profile="ModOps-Main", size=size, command="owner-click-list", catalog=str(catalogue), mo2=str(mo2_root) if mo2_root else None, game_root=None, ini_dir=None, downloads=None, download_cache="none", backup_dir=None, tools_dir=None, dry_run=True, acquire_only=True, compact=False))
    entries = modops.read_catalogue(ctx)
    modops.go_texture_tier(ctx, entries)
    plan = build_inventory(entries, modops.load_json(Path(audit)), modops.load_json(Path(summary)), blockers, roots, candidates=modops.load_json(Path(candidate_map)) if candidate_map else None, size=size)
    plan["catalogue_sha256"], plan["reports"] = hash_file(catalogue), {"html": str(output_html), "json": str(output_json)}
    modops.write_json(Path(output_json), plan)
    modops.write_text(Path(output_html), render_html(plan))
    return plan
def _cache_index_map(roots):
    found = collections.defaultdict(list)
    for root in map(Path, roots):
        if not root.is_dir(): continue
        for fn, row in modops.cache_index(root).items():
            if isinstance(fn, str) and isinstance(row, dict) and row.get("kind") == "nexus":
                try: found[(int(row["modid"]), int(row["fileid"]))].append((root / Path(fn).name, row))
                except (KeyError, TypeError, ValueError): continue
    return found
def _verified_in_cache(index, key):
    for path, row in index.get(key, ()):
        try:
            if not path.is_file(): continue
            info = path.stat()
            if info.st_size != row.get("size"): continue
            stamp = (str(path), info.st_size, info.st_mtime_ns, row.get("sha256"), row.get("md5"))
            if stamp not in _VERIFIED: _VERIFIED[stamp] = hash_file(path) == row.get("sha256") and modops.md5(path) == row.get("md5")
            if _VERIFIED[stamp]: return path
        except OSError: continue
    return None
def compat_download_ok(item):
    return isinstance(item, dict) and (item.get("enabled") is not False and item.get("profile_disabled") is not True and item.get("status") == "PENDING_OWNER_CLICK" and item.get("file_check") == "MATCH" and item.get("patch_check") != "MISMATCH" and not item.get("needs_pin") and _exact_id(item.get("file_id")) and _exact_id(item.get("nexus_modid")))
def owner_click_plan(*, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k")):
    rows, url_only, counts, (required, optional_4k, compat_candidates) = {}, {}, collections.Counter(), ([e for e in (s or ()) if isinstance(e, dict) and e.get("enabled") is not False and e.get("profile_disabled") is not True] for s in (required, optional_4k, compat_candidates))
    pin_keys = {(p["modid"], p["fileid"]) for p in needs_fomod_pin if _exact_id(p.get("modid")) and _exact_id(p.get("fileid"))}
    def add(group, key, mod_name, file_name, reason, patch_for=(), entry=None, meta=None):
        counts["sources_" + group] += 1
        if (row := rows.get(key)) is None:
            rows[key] = {"key": key, "modid": key[0], "fileid": key[1], "mod_name": mod_name, "file_name": file_name, "url": _file_url(*key), "reasons": [reason], "groups": {group}, "patch_for": list(patch_for), "entry": entry, "meta": meta or {}}
            return
        counts["merged_duplicates"] += 1
        if reason not in row["reasons"]: row["reasons"].append(reason)
        row["groups"].add(group)
        row["meta"] = {**(meta or {}), **{k: v for k, v in row["meta"].items() if v}}
        row["file_name"], row["entry"] = row["file_name"] or file_name, entry if row.get("entry") is None else row["entry"]
        for nm in patch_for:
            if nm not in row["patch_for"]: row["patch_for"].append(nm)
    def add_url_only(group, modid, name, url_text, reason):
        counts["sources_" + group] += 1
        key = (modid, name)
        if key in url_only:
            counts["merged_duplicates"] += 1
            row = url_only[key]
            if reason not in row["reasons"]: row["reasons"].append(reason)
            for u in url_text:
                if u not in row["url_text"]: row["url_text"].append(u)
            return
        url_only[key] = {"name": name, "modid": modid, "reasons": [reason], "url_text": list(url_text), "page_url": _page_url(modid)}
    for entry in required:
        if entry.get("kind", "nexus") != "nexus":
            counts["non_nexus_skipped"] += 1
            continue
        name, mid = str(entry.get("name") or ""), entry.get("modid")
        if not _exact_id(mid): raise ValueError("Nexus owner download lacks modid: " + name)
        if not _exact_id(entry.get("fileid")): add_url_only("required", mid, name, [], "required (no exact file id)")
        else: add("required", (mid, entry["fileid"]), name, str(entry.get("archive") or entry.get("file_name") or ""), "required", [entry["patch_for"]] if isinstance(entry.get("patch_for"), str) else entry.get("patch_for") or (), entry=entry, meta=_meta(entry))
    for entry in optional_4k:
        name, mid = str(entry.get("name") or ""), entry.get("modid")
        if not _exact_id(mid): raise ValueError("4K upgrade lacks modid: " + name)
        reason = f"{kind}: {entry.get('reason') or 'optional'}" if (kind := (meta := _meta(entry))["kind"]) else "4K"
        if not _exact_id(entry.get("fileid")): add_url_only("4k", mid, name, [], reason + " (no exact file id)")
        else: add("4k", (mid, entry["fileid"]), name, str(entry.get("archive") or ""), reason, entry.get("patch_for") or (), meta=meta)
    for item in compat_candidates:
        st = item.get("status")
        if st not in ("PENDING_OWNER_CLICK", "NEEDS_FILE", "MASTERLIST_URL_ONLY"):
            counts["compat_not_listed"] += 1
            continue
        pfor = [str(x) for x in (item.get("patch_for") or ())]
        reason = "compatibility patch for " + (", ".join(pfor) if pfor else str(item.get("trigger_plugin") or ""))
        plugs = item.get("patch_plugins") or []
        mname, mid = str(plugs[0]) if plugs else str(item.get("trigger_plugin") or ""), item.get("nexus_modid")
        if compat_download_ok(item): add("compat", (mid, item["file_id"]), mname, str(item.get("file_name") or ""), reason, pfor, meta=_meta(item))
        elif _exact_id(mid):
            if st == "PENDING_OWNER_CLICK":
                reason += f" (file not confirmed: {item.get('file_check') or 'unchecked'}" + (f"/{item['patch_check']})" if item.get("patch_check") else ")")
                counts["compat_unconfirmed"] += 1
            add_url_only("compat", mid, mname, list(item.get("url_text") or ()), reason)
        else: counts["compat_no_modid"] += 1
    info = {}
    for pin in needs_fomod_pin:
        if not (_exact_id(pin.get("modid")) and _exact_id(pin.get("fileid"))): raise ValueError("needs_fomod_pin row lacks exact modid/fileid")
        k = (pin["modid"], pin["fileid"])
        info[k] = {"modid": pin["modid"], "fileid": pin["fileid"], "name": str(pin.get("name") or ""), "url": _file_url(*k), "patches": [str(x) for x in pin.get("patches") or ()]}
    for k in list(rows):
        if k in pin_keys and rows[k]["groups"] == {"compat"}:
            rows.pop(k)
            counts["fomod_pin_info_only"] += 1
    index, done, req_total = _cache_index_map(cache_roots), {(int(a), int(b)) for a, b in arrived}, sum("required" in r["groups"] for r in rows.values())
    for k in list(rows):
        grp = min(rows[k]["groups"], key=_GROUP_RANK.__getitem__)
        if k in done or (grp in cache_groups and _verified_in_cache(index, k) is not None):
            rows.pop(k)
            counts["cached_removed_" + grp] += 1
    downloads = {g: [] for g, _ in OWNER_CLICK_GROUPS}
    for row in rows.values():
        row["group"] = min(row["groups"], key=_GROUP_RANK.__getitem__)
        downloads[row["group"]].append(row)
    for g in downloads: downloads[g].sort(key=lambda r: (int((r.get("entry") or {}).get("priority", 0) or 0), r["mod_name"].casefold(), r["fileid"]))
    needed_req = len(downloads["required"])
    return {"schema": "dbw.owner-download-page.v1", "groups": downloads, "url_only": sorted(url_only.values(), key=lambda r: (r["name"].casefold(), r["modid"])), "needs_fomod_pin": sorted(info.values(), key=lambda r: (r["name"].casefold(), r["modid"])), "overall": {"total": req_total, "needed": needed_req, "done": req_total - needed_req}, "counts": {"groups": {g: len(downloads[g]) for g, _ in OWNER_CLICK_GROUPS}, "download_rows": sum(len(v) for v in downloads.values()), "url_only_rows": len(url_only), "needs_fomod_pin_info": len(info), "sources": {g: counts["sources_" + g] for g, _ in OWNER_CLICK_GROUPS}, "merged_duplicates": counts["merged_duplicates"], "cached_removed": {g: counts["cached_removed_" + g] for g, _ in OWNER_CLICK_GROUPS},
                       **{k: counts[k] for k in ("fomod_pin_info_only", "non_nexus_skipped", "compat_not_listed", "compat_no_modid", "compat_unconfirmed")}}, "caveats": ["Nexus website downloads are owner-click only; this page performs no HTTP request.", "Rows are removed only when a cached archive matches its index size, SHA256 and MD5.", "A compatibility file is listed only after its archive index showed the patch plugin.", "FOMOD archives without a pinned option set are information only, never a download."]}
def _item(row):  # modops_add reads required cards back: '<li><a href=' plus 'click Files / Slow Download'; optional cards carry neither
    attr = f' data-group="{row["group"]}"' + (f' data-kind="{kind}"' if (kind := row["meta"].get("kind")) and row["group"] == "4k" else "") if row["group"] != "required" else ""
    name, how = _text(f"{row['mod_name']} ({row['file_name']})" if row["file_name"] or not attr else row["mod_name"]), "Files / Slow Download" if attr else "click Files / Slow Download"
    return f'<li{attr}><a href="{_esc(row["url"])}" target="_blank" rel="noopener noreferrer">{name}</a> — {how}{_details(row)} <button class="unmark" type="button">取消標記</button></li>'
def render_owner_download_html(plan):
    counts, overall = plan["counts"], plan["overall"]
    out = ['<!doctype html>', '<html lang="en"><meta charset="utf-8">']
    if max(overall["total"], counts["download_rows"]) > 25: out.append('<meta http-equiv="refresh" content="30">')
    out += ['<title>Dragon Break Workshop — manual Nexus downloads</title>', _STYLE, '<h1>Download each Nexus archive yourself</h1>', '<p>These are exact file pages. This tool never initiates a Nexus website download.</p>', f'<p>Overall: {overall["done"]}/{overall["total"]} done; {overall["needed"]} needed. {overall["done"]} archive(s) arrived (MD5 verified) from the cache or downloads; they need no click.</p>']
    if counts["download_rows"]: out.append('<div id="dbw-bar"><span id="dbw-prog" role="status"></span> <input id="dbw-q" type="search" placeholder="搜尋模組..." aria-label="搜尋模組"> <label><input id="dbw-hide" type="checkbox"> 隱藏本輪已點選</label> <button id="dbw-reset" type="button">重設全部為未點選</button></div><p class="legend">點擊狀態提示：<span class="todo">深藍實心按鈕 ＝ 尚未點擊</span> <span class="done">淺綠刪除線 ＝ 本輪已點擊（只記錄在本頁的瀏覽器儲存，不看瀏覽紀錄；可按「取消標記」或「重設」）</span> — 下載完成的壓縮包經 MD5 驗證後會自動收入並從清單移除。</p>')
    required = plan["groups"]["required"]
    if not required: out.append('<p>Nothing to click.</p>')
    elif len(required) <= 25: out += ['<ol>'] + [_item(r) for r in required] + ['</ol>']
    else:
        groups = {}
        for r in required:
            try: cat = entry_category(r.get("entry") or {"name": r["mod_name"]})
            except ValueError: cat = "Other"
            groups.setdefault(cat, []).append(r)
        for cat, rows in groups.items(): out += [f'<h2>{html.escape(cat)} — {len(rows)} needed</h2>', '<ol>'] + [_item(r) for r in rows] + ['</ol>']
    if (compat := plan["groups"]["compat"]):
        out += [f'<h2>Compatibility patches — {len(compat)} to download</h2>', '<p>Each file was matched to its patch plugin through the Nexus file list and archive index.</p>', '<ol>'] + [_item(r) for r in compat] + ['</ol>']
    for kind, title, note in OPTIONAL_SECTIONS:
        if (opt := [r for r in plan["groups"]["4k"] if r["meta"].get("kind") == kind]): out += [f'<h2>{title}</h2>', f'<p>{note}</p>', '<ol>'] + [_item(r) for r in opt] + ['</ol>']
    if plan["url_only"]:
        out += [f'<h2>Plain URL only — {len(plan["url_only"])} without a confirmed file</h2>', '<p>No exact file is confirmed. Choose the file on the mod page yourself; these are plain text, not checked.</p>', '<ul>']
        out.extend(f'<li>{_text(r["name"])} — <code>{_esc(r["page_url"])}</code>; {_esc("; ".join(r["reasons"]))}{"".join(" · " + _esc(u) for u in r["url_text"])}</li>' for r in plan["url_only"])
        out.append('</ul>')
    if plan["needs_fomod_pin"]:
        out += [f'<h2>Info only: needs FOMOD pin — {len(plan["needs_fomod_pin"])} (not a download)</h2>', '<p>These archives have a FOMOD installer and no pinned option set, so they cannot be installed unattended. Nothing to download yet.</p>', '<ul>']
        out.extend(f'<li>{_text(r["name"])} — <code>{_esc(r["url"])}</code>{"; matched patches: " * bool(r["patches"])}{_text(", ".join(r["patches"]))}</li>' for r in plan["needs_fomod_pin"])
        out.append('</ul>')
    out.extend(f'<p><small>{_esc(n)}</small></p>' for n in plan["caveats"])
    out.append((f'<script id="dbw-click">{_CLICK_JS}</script>\n' if counts["download_rows"] else "") + '</html>')
    return "\n".join(out) + "\n"
def _legacy_redirect(target):
    return f'<!doctype html>\n<html lang="en"><meta charset="utf-8">\n<title>Moved: manual Nexus downloads</title>\n<meta http-equiv="refresh" content="0; url={_esc(target)}">\n<p>This list moved to <a href="{_esc(target)}">{_esc(target)}</a>.</p>\n'
def write_owner_page(page, *, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k"), legacy="existing"):
    page = Path(page)
    plan = owner_click_plan(required=required, optional_4k=optional_4k, compat_candidates=compat_candidates, needs_fomod_pin=needs_fomod_pin, cache_roots=cache_roots, arrived=arrived, cache_groups=cache_groups)
    plan["target"] = str(page.parent)
    atomic_replace_bytes(page, render_owner_download_html(plan).encode("utf-8"), make_parents=True)
    plan["page"], plan["legacy"] = str(page), []
    if legacy and page.name == OWNER_CLICK_PAGE:
        for name in OWNER_CLICK_LEGACY_PAGES:
            stub = page.parent / name
            if legacy is True or stub.is_file():
                atomic_replace_bytes(stub, _legacy_redirect(OWNER_CLICK_PAGE).encode("utf-8"), make_parents=True)
                plan["legacy"].append(str(stub))
    return plan
def load_state(downloads):
    data = read_json_or(Path(downloads) / OWNER_CLICK_STATE, {})
    return data if isinstance(data, dict) else {}
def save_state(downloads, **changes):
    state = load_state(downloads)
    for k, v in changes.items():
        if v is not None: state[k] = [{ck: i.get(ck) for ck in _COMPAT_KEYS} for i in v if isinstance(i, dict) and i.get("enabled") is not False and i.get("profile_disabled") is not True] if k == "compat_candidates" else v
    try: atomic_replace_bytes(Path(downloads) / OWNER_CLICK_STATE, (json.dumps(state, indent=1, sort_keys=True) + "\n").encode("utf-8"), make_parents=True)
    except OSError: pass
    return state
def save_optional(downloads, group, rows):  # "renewals" / "expansions"; GitHub-only rows have no Nexus card and stay on their own page
    return save_state(downloads, **{group: [{**r, "kind": group[:-1], "checked_at": time.time()} for r in rows if _exact_id(r.get("modid"))]})
def _installed_files(ctx):  # (modid, fileid) of enabled mods: MO2's meta.ini first, else our receipt
    from modops_vfs_engine import ordered_mods
    found, mods = set(), Path(ctx.mo2) / "mods"
    for name in ordered_mods(ctx.profile_dir):
        try: ini = (mods / name / "meta.ini").read_text(encoding="utf-8-sig", errors="replace")
        except OSError: ini = ""
        ids = {**(read_json_or(mods / name / ".modops-install.json", {}) or {}), **{k.lower(): int(v) for k, v in re.findall(r'(?im)^(?:1\\)?(modid|fileid)[ \t]*=[ \t]*"?(\d+)', ini)[::-1] if int(v)}}
        if type(mid := ids.get("modid")) is int and mid > 0 and type(fid := ids.get("fileid")) is int and fid > 0: found.add((mid, fid))
    return found
def write_page_with_state(ctx, required, *, arrived=(), optional=None, compat=None, pins=None):
    from modops_nexus_api import mo2_handler_matches
    state = save_state(downloads := Path(ctx.downloads), optional_4k=None if optional is None else list(optional), compat_candidates=compat, needs_fomod_pin=pins)
    roots = [p for p in (getattr(ctx, "download_cache", None), downloads) if p]
    extra, patches = [e for k in ("optional_4k", "renewals", "expansions") for e in state.get(k) or () if isinstance(e, dict)], state.get("compat_candidates") or ()
    have = _installed_files(ctx) if (extra or patches) and getattr(ctx, "mo2", None) and getattr(ctx, "profile_dir", None) else ()
    extra, patches = [e for e in extra if (e.get("modid"), e.get("fileid")) not in have], [c for c in patches if (c.get("nexus_modid"), c.get("file_id")) not in have]
    before, modops._NMM = modops._NMM, modops._NMM or bool(getattr(ctx, "mo2", None)) and mo2_handler_matches(ctx) is True  # every rewrite keeps &nmm=1, not only modops.write_owner_click_page
    try: return modops.nexus_click_page(list(required), downloads / OWNER_CLICK_PAGE, arrived=arrived, optional=extra, compat_candidates=patches, needs_fomod_pin=state.get("needs_fomod_pin") or (), cache_roots=roots, cache_groups=("compat", "4k"))
    finally: modops._NMM = before
