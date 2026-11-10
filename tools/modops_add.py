"""Owner-URL suitability screening, offline-testable and fail-closed.

Public Nexus GraphQL metadata is permitted; downloading from the Nexus
website is never automated. Application only updates a catalogue and emits
the existing owner-click HTML page. It never starts a go run.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import urllib.parse
import os
from pathlib import Path

VERDICTS = ("ACCEPT", "REVIEW", "REJECT", "NEEDS_CHOICE",
            "ALREADY_INSTALLED", "UPDATE_AVAILABLE", "UNSUPPORTED_SOURCE")
MAIN = {"MAIN", "MAIN FILE", "MAIN FILES", "1"}
EXCLUSIVE = ("weather", "enb-cs", "skeleton", "body", "ui-skin")
OK_RUNTIME = re.compile(r"(?i)(?:1\.7\.104|1\.6\.1170\+?|address library|"
                        r"commonlibsse[-_ ]?ng|\bng\b|\bae\b|anniversary edition)")
BAD_RUNTIME = re.compile(r"(?i)(?:1\.5\.97(?:\s+only)?|vr only|"
                         r"special edition only|se only)")
CHINESE = re.compile(r"(?i)(?:traditional chinese|chinese traditional|"
                     r"\bzh[-_]tw\b|\bmandarin\b|繁體|繁中)")
NEXUS_PATH = re.compile(r"/([a-z0-9_-]+)/mods/([1-9][0-9]*)/?", re.I)
GITHUB_PATH = re.compile(r"/([a-zA-Z0-9_.-]+)/([a-zA-Z0-9_.-]+)"
                         r"(?:/releases/tag/([a-zA-Z0-9._+%-]+))?/?")
ZH = {
    "ACCEPT": "可加入", "REVIEW": "需要審查", "REJECT": "不適合",
    "NEEDS_CHOICE": "需要選擇檔案", "ALREADY_INSTALLED": "已存在",
    "UPDATE_AVAILABLE": "有更新，請用 update",
    "UNSUPPORTED_SOURCE": "不支援來源"
}


def parse_url(value):
    """Parse only canonical safe HTTPS paths; unsupported site is a verdict."""
    original = str(value).strip()
    try:
        url = urllib.parse.urlsplit(original)
        host = (url.hostname or "").lower()
        if (url.scheme != "https" or url.username or url.password or
                url.port not in (None, 443) or url.fragment):
            return {"verdict": "UNSUPPORTED_SOURCE", "reason": "HTTPS canonical URL required"}
    except ValueError:
        return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid URL"}
    if host in ("nexusmods.com", "www.nexusmods.com"):
        match = NEXUS_PATH.fullmatch(url.path)
        if not match:
            return {"verdict": "UNSUPPORTED_SOURCE", "reason": "Nexus path must be /<game>/mods/<id>"}
        if match.group(1).lower() != "skyrimspecialedition":
            return {"verdict": "REJECT", "reason": "not Special Edition"}
        query = urllib.parse.parse_qs(url.query)
        fileid = (query.get("file_id") or [None])[0]
        if fileid is not None and not (fileid.isdecimal() and int(fileid) > 0):
            return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid file_id"}
        return {"kind": "nexus", "modid": int(match.group(2)),
                "fileid": int(fileid) if fileid is not None else None,
                "canonical": "https://www.nexusmods.com/skyrimspecialedition/mods/" +
                             match.group(2)}
    if host == "github.com" and not url.query:
        match = GITHUB_PATH.fullmatch(url.path)
        if match:
            repo = match.group(1) + "/" + match.group(2).removesuffix(".git")
            tag = urllib.parse.unquote(match.group(3)) if match.group(3) else None
            if tag and not re.fullmatch(r"[a-zA-Z0-9._+-]+", tag):
                return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid release tag"}
            return {"kind": "github", "repo": repo, "tag": tag,
                    "canonical": "https://github.com/" + repo +
                                 ("/releases/tag/" + tag if tag else "")}
    return {"verdict": "UNSUPPORTED_SOURCE", "reason": "only Skyrim SE Nexus and GitHub supported"}


def choose_file(files, selected=None):
    """Return (file, reason). Never guess between MAIN files of equal rank."""
    files = [row for row in files if isinstance(row, dict) and
             type(row.get("fileId")) is int and row["fileId"] > 0]
    if selected is not None:
        found = next((f for f in files if f["fileId"] == selected), None)
        return found, [] if found else [f"file ID {selected} is not available"]
    main = [f for f in files if str(f.get("category", f.get("categoryId", ""))).upper()
            in MAIN]
    if len(main) == 1:
        return main[0], []
    if not main:
        return None, ["no unique MAIN file; choose --file-id"]
    def score(item):
        label = " ".join(str(item.get(k) or "") for k in
                         ("name", "description", "version"))
        return (3 if OK_RUNTIME.search(label) else 0) - (
            5 if BAD_RUNTIME.search(label) else 0)
    rankings = sorted(main, key=score, reverse=True)
    if score(rankings[0]) > 0 and score(rankings[0]) > score(rankings[1]):
        return rankings[0], []
    return None, ["ambiguous MAIN files: " + ", ".join(
        f"{f['fileId']} ({f.get('name','')})" for f in main[:12])]


def manifest_paths(paths):
    """Archive content index, never inferred from a description."""
    if paths is None:
        return {"known": False, "plugins": [], "dlls": [], "bsa": [],
                "scripts": [], "fomod": False}
    found = []
    for item in paths:
        name = (item.get("filePath") or item.get("fileName") or item.get("path")
                if isinstance(item, dict) else item)
        if isinstance(name, str) and name:
            found.append(name.replace("\\", "/"))
    return {
        "known": True,
        "plugins": sorted({Path(p).name for p in found
                           if Path(p).suffix.casefold() in (".esp", ".esm", ".esl")}),
        "dlls": sorted(p for p in found if p.lower().endswith(".dll")),
        "bsa": sorted(p for p in found if p.lower().endswith(".bsa")),
        "scripts": sorted(p for p in found if p.lower().endswith(".pex")),
        "fomod": any("fomod/moduleconfig.xml" in p.casefold() for p in found),
    }


def nexus_metadata(modid):
    """Use existing public API helpers; optional fields may be unavailable.

    GraphQL schema availability varies; unknown metadata yields REVIEW, not
    invented identity, binary headers, requirements or translation evidence.
    """
    import modops
    info = {"files": modops.nexus_files(modid), "name": f"Nexus {modid}",
            "author": "", "version": "", "updated": None, "adult": None,
            "description": "", "requirements": [], "translations": [],
            "contents": None, "metadata_complete": False}
    try:
        result = modops.nexus_query(
            "query($id:ID!){mod(modId:$id,gameId:1704)"
            "{name author version updatedAt adultContent description}}",
            {"id": str(modid)})
        data = result.get("mod") or {}
        if isinstance(data, dict) and data.get("name"):
            info.update(name=data["name"], author=data.get("author") or "",
                        version=data.get("version") or "",
                        updated=data.get("updatedAt"),
                        adult=data.get("adultContent"),
                        description=data.get("description") or "",
                        metadata_complete=True)
    except (modops.ModopsError, ValueError, TypeError, KeyError):
        pass
    try:
        result = modops.nexus_query(
            "query($id:ID!){mod(modId:$id,gameId:1704)"
            "{modRequirements{nexusRequirements(count:40)"
            "{nodes{modId modName url externalRequirement}}"
            "dlcRequirements{dlcName}}}}",
            {"id": str(modid)})
        item = (result.get("mod") or {}).get("modRequirements") or {}
        nexus = item.get("nexusRequirements") or {}
        info["requirements"] = (nexus.get("nodes") or []) if isinstance(nexus, dict) else []
        info["requirements"] += [
            {"name": d.get("dlcName", "DLC"), "externalRequirement": True}
            for d in item.get("dlcRequirements") or [] if isinstance(d, dict)]
    except (modops.ModopsError, ValueError, TypeError, KeyError):
        info["requirements_unverified"] = True
    # Content index and translation metadata are optional public GraphQL.
    # Missing/unsupported schema remains an explicitly uncertain verdict.
    try:
        result = modops.nexus_query(
            "query($id:ID!){mod(modId:$id,gameId:1704){translations"
            "{modId fileId name language}}}", {"id": str(modid)})
        info["translations"] = (result.get("mod") or {}).get("translations") or []
    except (modops.ModopsError, ValueError, TypeError, KeyError):
        info["translations_unverified"] = True
    return info



def nexus_file_contents(modid, fileid):
    """Public metadata only; an unsupported GraphQL schema => unknown."""
    import modops
    try:
        result = modops.nexus_query(
            "query($mod:ID!,$file:ID!){modFileContents(modId:$mod,"
            "fileId:$file,gameId:1704){filePath}}",
            {"mod": str(modid), "file": str(fileid)})
        content = result.get("modFileContents")
        if isinstance(content, list):
            return content
    except (modops.ModopsError, KeyError, TypeError, ValueError):
        pass
    return None


def github_metadata(repo, tag):
    import modops
    url = "https://api.github.com/repos/" + repo + "/releases/" + (
        "tags/" + urllib.parse.quote(tag, safe="") if tag else "latest")
    release = modops.request_json(url)
    return {"name": repo.split("/")[-1], "author": repo.split("/")[0],
            "version": release.get("tag_name") or tag or "",
            "updated": release.get("published_at"), "adult": False,
            "description": release.get("body") or "", "files": [
                a for a in release.get("assets") or [] if
                Path(a.get("name", "")).suffix.lower() in (".7z", ".zip", ".rar")],
            "contents": None, "metadata_complete": True}


def _existing(catalogue):
    entries = [e for e in catalogue.get("entries", []) if isinstance(e, dict)]
    return entries, {e["modid"]: e for e in entries
                     if type(e.get("modid")) is int and e["modid"] > 0}


def _translation(info, parent):
    for trans in info.get("translations") or []:
        if not isinstance(trans, dict):
            continue
        language = " ".join(str(trans.get(k) or "") for k in
                            ("language", "name", "description"))
        mid = trans.get("modId") or trans.get("modid")
        fid = trans.get("fileId") or trans.get("fileid")
        if (CHINESE.search(language) and type(mid) is int and mid > 0 and
                type(fid) is int and fid > 0):
            return {"name": parent["name"] + " - Traditional Chinese",
                    "kind": "nexus", "modid": mid, "fileid": fid,
                    "version": str(trans.get("version") or ""),
                    "file_name": str(trans.get("name") or ""),
                    "file_version": str(trans.get("version") or ""),
                    "plugins": [], "light": None, "category": "Translation",
                    "requires": [parent["name"]], "patch_for": [parent["name"]],
                    "cht": None, "runtime_evidence": "translation metadata only",
                    "why": "added by owner URL " + dt.date.today().isoformat(),
                    "sources": ["https://www.nexusmods.com/skyrimspecialedition/mods/" +
                                str(mid) + "?tab=files&file_id=" + str(fid)]}
    return None


def _exclusive(catalogue, rules, modid):
    group = rules.get("exclusive_groups", []) if isinstance(rules, dict) else []
    entries, _ = _existing(catalogue)
    for item in group:
        if not isinstance(item, dict):
            continue
        mods = {m for m in item.get("modids", []) if type(m) is int}
        if modid in mods:
            other = [e["name"] for e in entries if e.get("enabled", True)
                     and e.get("modid") in mods and e.get("modid") != modid]
            if other:
                return item.get("group", "exclusive"), other[:5]
    return None, []


def _reason(row, message, verdict=None):
    if message not in row["reasons"] and len(row["reasons"]) < 5:
        row["reasons"].append(message)
    order = {"ACCEPT": 0, "REVIEW": 1, "NEEDS_CHOICE": 2,
             "UPDATE_AVAILABLE": 3, "ALREADY_INSTALLED": 3, "REJECT": 4,
             "UNSUPPORTED_SOURCE": 4}
    if verdict and order[verdict] >= order[row["verdict"]]:
        row["verdict"] = verdict


def _row_from_source(parsed, info, chosen, manifest):
    from modops_sort import entry_category
    name = str(info.get("name") or parsed.get("repo") or "")
    version = str(chosen.get("version") or info.get("version") or "")
    name = name if not version or version in name else name + " " + version
    row = {"name": name, "kind": parsed["kind"], "version": version,
           "file_name": str(chosen.get("name") or ""), "file_version": version,
           "plugins": manifest["plugins"],
           "light": (True if manifest["plugins"] and all(
               p.casefold().endswith(".esl") for p in manifest["plugins"])
               else False if manifest["plugins"] else None),
           "category": entry_category({"name": name}),
           "requires": [], "cht": None,
           "runtime_evidence": "metadata only; installed headers unverified",
           "why": "added by owner URL " + dt.date.today().isoformat(),
           "sources": [parsed["canonical"]], "archive": ""}
    if parsed["kind"] == "nexus":
        row.update(modid=parsed["modid"], fileid=chosen["fileId"])
        row["sources"].append(parsed["canonical"] + "?tab=files&file_id=" +
                              str(chosen["fileId"]))
    else:
        digest = str(chosen.get("digest") or "")
        row.update(repo=parsed["repo"], tag=version,
                   sha256=digest[7:].lower() if re.fullmatch(
                       r"sha256:[a-fA-F0-9]{64}", digest) else "",
                   archive=str(chosen.get("name") or ""),
                   url=str(chosen.get("browser_download_url") or ""))
    return row


def screen_one(url, catalogue, *, nexus=nexus_metadata, github=github_metadata,
               rules=None, file_id=None, ctx=None, depth=0, visited=None):
    """A verdict always contains explicit evidence gaps, never a guessed ACCEPT."""
    import modops
    parsed = parse_url(url)
    result = {"url": url, "verdict": "ACCEPT", "name": "", "author": "",
              "version": "", "updated": None, "adult": None,
              "file_id": None, "files": [], "reasons": [], "also_needed": [],
              "manifest": None, "translation": None, "entry": None}
    if "verdict" in parsed:
        _reason(result, parsed["reason"], parsed["verdict"])
        return result
    entries, ids = _existing(catalogue)
    if parsed["kind"] == "nexus":
        modid = parsed["modid"]
        visited = set() if visited is None else set(visited)
        if modid in visited:
            _reason(result, "cyclic requirement", "REVIEW")
            return result
        visited.add(modid)
        try:
            info = nexus(modid)
        except (modops.ModopsError, OSError, ValueError) as exc:
            _reason(result, "Nexus metadata unavailable: " + type(exc).__name__, "REVIEW")
            return result
        result.update(name=str(info.get("name") or f"Nexus {modid}"),
                      author=info.get("author"), version=info.get("version"),
                      updated=info.get("updated"), adult=info.get("adult"))
        files = info.get("files") or []
        result["files"] = [{"file_id": f.get("fileId"), "name": f.get("name"),
                            "category": f.get("category"), "version": f.get("version")}
                           for f in files if isinstance(f, dict)]
        requested = file_id if file_id is not None else parsed["fileid"]
        chosen, notes = choose_file(files, requested)
        if chosen is None:
            _reason(result, notes[0] if notes else "file choice required", "NEEDS_CHOICE")
            return result
        result["file_id"] = chosen["fileId"]
        index = (info.get("contents_by_file") or {}).get(chosen["fileId"], info.get("contents"))
        if index is None and nexus is nexus_metadata:
            index = nexus_file_contents(modid, chosen["fileId"])
        manifest = manifest_paths(index)
        result["manifest"] = manifest
        result["entry"] = _row_from_source(parsed, info, chosen, manifest)
        if chosen.get("light_flag") is True:
            result["entry"]["light"] = True
        if not info.get("metadata_complete", False):
            _reason(result, "mod name, author or metadata not fully verified", "REVIEW")
        if not manifest["known"]:
            _reason(result, "archive contents unverified; inspect after owner download", "REVIEW")
        if info.get("adult") is True:
            _reason(result, "adult content requires review", "REVIEW")
        evidence = " ".join(str(x or "") for x in (
            info.get("name"), info.get("description"), chosen.get("name"),
            chosen.get("description"), info.get("requirements")))
        if manifest["dlls"]:
            if BAD_RUNTIME.search(evidence):
                _reason(result, "SKSE DLL supports only legacy or VR runtime", "REJECT")
            elif not OK_RUNTIME.search(evidence):
                _reason(result, "DLL runtime not proven; header gate after download", "REVIEW")
        already = ids.get(modid)
        if already is not None:
            if type(already.get("fileid")) is int and already["fileid"] < chosen["fileId"]:
                _reason(result, "mod already installed; use update", "UPDATE_AVAILABLE")
            else:
                _reason(result, "Nexus mod ID already in catalogue", "ALREADY_INSTALLED")
            return result
        group, prior = _exclusive(catalogue, rules, modid)
        if not prior:
            patterns = {
                "weather": r"(?i)(?:weather|weathers|climate)",
                "enb-cs": r"(?i)(?:enb|community shaders)",
                "skeleton": r"(?i)(?:skeleton|xpmsse|xp32)",
                "body": r"(?i)(?:cbbe|himbo|bhunp|body replacer)",
                "ui-skin": r"(?i)(?:nordic ui|infinity ui|dear diary|"
                           r"interface overhaul|ui skin)"}
            if not re.search(r"(?i)(?:patch|compat|refit|integration)", result["name"]):
                for group_name, pattern in patterns.items():
                    if re.search(pattern, result["name"]):
                        installed = [e["name"] for e in entries
                                     if e.get("enabled", True) and
                                     e.get("kind") not in ("translation", "generated") and
                                     re.search(pattern, e.get("name", ""))]
                        if installed:
                            group, prior = group_name, installed[:5]
                            break
        if prior:
            _reason(result, "exclusive " + str(group) + ": replaces " +
                    ", ".join(prior), "REVIEW")
        existing_plugins = {p.casefold() for e in entries for p in e.get("plugins", [])
                            if isinstance(p, str)}
        collision = [p for p in manifest["plugins"] if p.casefold() in existing_plugins]
        if collision:
            _reason(result, "duplicate plugin " + ", ".join(collision[:4]), "REJECT")
        for dependency in info.get("requirements") or []:
            if not isinstance(dependency, dict):
                continue
            depid = dependency.get("modId") or dependency.get("modid")
            if (type(depid) is int and depid > 0 and
                    not dependency.get("externalRequirement")):
                if depid in ids:
                    result["entry"]["requires"].append(ids[depid]["name"])
                elif depth >= 2:
                    result["also_needed"].append({"modid": depid, "verdict": "REVIEW"})
                    _reason(result, "requirement recursion >2 needs review", "REVIEW")
                else:
                    sub = screen_one(
                        "https://www.nexusmods.com/skyrimspecialedition/mods/" + str(depid),
                        catalogue, nexus=nexus, github=github, rules=rules,
                        ctx=ctx, depth=depth + 1, visited=visited)
                    result["also_needed"].append(sub)
                    if sub["verdict"] == "ACCEPT" and sub["entry"]:
                        result["entry"]["requires"].append(sub["entry"]["name"])
                    else:
                        _reason(result, "required Nexus mod " + str(depid) +
                                " not accepted", "REVIEW")
            else:
                result["also_needed"].append({"name": dependency.get("name", "external/DLC"),
                                               "verdict": "REVIEW"})
                _reason(result, "off-site or DLC requirement", "REVIEW")
        result["translation"] = _translation(info, result["entry"])
        if result["translation"] is None:
            _reason(result, "CHT by fill pipeline; translation unverified", None)
    else:
        try:
            info = github(parsed["repo"], parsed.get("tag"))
        except (modops.ModopsError, OSError, ValueError) as exc:
            _reason(result, "GitHub metadata unavailable: " + type(exc).__name__, "REVIEW")
            return result
        result.update(name=str(info.get("name") or parsed["repo"]),
                      author=info.get("author"), version=info.get("version"),
                      updated=info.get("updated"), adult=info.get("adult"))
        if any(e.get("repo", "").casefold() == parsed["repo"].casefold() for e in entries):
            _reason(result, "GitHub repository already installed", "ALREADY_INSTALLED")
            return result
        files = [f for f in info.get("files") or [] if isinstance(f, dict)
                 and Path(f.get("name", "")).suffix.lower() in (".zip", ".7z", ".rar")]
        result["files"] = [{"name": f.get("name"), "digest": f.get("digest")}
                           for f in files]
        if len(files) != 1:
            _reason(result, "GitHub release needs one unambiguous archive", "NEEDS_CHOICE")
            return result
        chosen = files[0]
        manifest = manifest_paths(info.get("contents"))
        result["manifest"] = manifest
        result["entry"] = _row_from_source(parsed, info, chosen, manifest)
        if not result["entry"].get("sha256"):
            _reason(result, "publisher SHA256 missing", "REVIEW")
        if not manifest["known"]:
            _reason(result, "archive contents unverified", "REVIEW")
        if manifest["dlls"]:
            evidence = str(info.get("description") or "") + result["name"]
            if BAD_RUNTIME.search(evidence):
                _reason(result, "DLL legacy/VR-only", "REJECT")
            elif not OK_RUNTIME.search(evidence):
                _reason(result, "DLL runtime unverified", "REVIEW")
    if result["entry"] and result["verdict"] in ("ACCEPT", "REVIEW"):
        try:
            modops.grow_plan(catalogue, {"entries": [result["entry"]]}, ctx=ctx)
        except modops.ModopsError as exc:
            message = str(exc)
            if "budget exceeded" in message:
                _reason(result, "capacity exceeded: " + message[-160:], "REJECT")
            elif "duplicate plugin" in message:
                _reason(result, "duplicate plugin " + message[-100:], "REJECT")
            elif "missing" in message and result["also_needed"]:
                # Report child candidates; the batch is validated together at apply.
                pass
            else:
                _reason(result, "grow validation: " + message[-160:], "REVIEW")
    return result


def screen_urls(urls, catalogue, **kwargs):
    return [screen_one(url, catalogue, **kwargs) for url in urls]


def _all_candidates(rows):
    """Dependency-first unique accepted candidates, then paired translations."""
    done, output = set(), []
    def visit(row):
        for item in row.get("also_needed", []):
            if isinstance(item, dict) and item.get("entry"):
                visit(item)
        name = ((row.get("entry") or {}).get("name") or "").casefold()
        if name and name not in done:
            done.add(name)
            output.append(row)
    for result in rows:
        visit(result)
    return output


def apply_selected(ctx, catalogue, results, *, include_review=False):
    """Only caller-approved rows are written; never start a game process."""
    import modops
    allowed = {"ACCEPT", "REVIEW"} if include_review else {"ACCEPT"}
    chosen = [row for row in _all_candidates(results)
              if row.get("entry") and row["verdict"] in allowed]
    new_entries = [dict(item["entry"]) for item in chosen]
    for row in chosen:
        if row.get("translation") is not None:
            new_entries.append(dict(row["translation"]))
    if not new_entries:
        return {"applied": [], "backup": None, "manual_page": None}
    known = {e.get("name", "").casefold() for e in catalogue.get("entries", [])}
    planned = {e["name"].casefold() for e in new_entries}
    for item in new_entries:
        if any(req.casefold() not in known | planned for req in item.get("requires", [])):
            raise modops.ModopsError("dependency not selected for " + item["name"])
    updated, additions, _, _ = modops.grow_plan(catalogue, {"entries": new_entries}, ctx=ctx)
    original = Path(ctx.catalogue)
    backup = original.with_name(original.name + ".backup-" + modops.now() + "-" +
                                os.urandom(3).hex())
    shutil.copy2(original, backup)
    modops.write_catalogue(original, updated)
    click = None
    nexus = [e for e in additions if e.get("kind") == "nexus"]
    if nexus:
        click = modops.nexus_click_page(nexus, ctx.downloads / "modops-nexus-click.html")
    return {"applied": [e["name"] for e in additions],
            "backup": str(backup), "manual_page": str(click) if click else None}


def translated_reason(reason):
    """Machine JSON remains English; console is bilingual on request."""
    hints = (
        ("archive contents unverified", "封存檔內容尚未驗證，下載後須檢查"),
        ("CHT by fill pipeline", "尚無已驗證繁中翻譯，由 CHT 流程處理"),
        ("Nexus mod ID already", "此 Nexus 模組已在清單中"),
        ("mod already installed", "模組已存在，更新請使用 update"),
        ("duplicate plugin", "發現重複外掛"),
        ("capacity exceeded", "外掛容量超出固定上限"),
        ("SKSE DLL", "SKSE DLL 版本證據不足或不支援"),
        ("DLL runtime", "DLL 執行環境尚未驗證"),
        ("exclusive ", "與已安裝互斥模組衝突"),
        ("required Nexus mod", "相依 Nexus 模組尚未核可"),
        ("off-site or DLC", "外部或 DLC 相依需要審查"),
        ("metadata unavailable", "無法取得公開中繼資料"),
    )
    return next((zh + "（" + reason + "）" for en, zh in hints
                 if en.casefold() in reason.casefold()), reason)


def make_report(ctx, results, *, applied=None, lang="en"):
    import modops
    document = {"schema": "modops.add-report.v1",
                "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "profile": ctx.profile, "size": getattr(ctx, "size", None),
                "screened": [{**row, "candidate": row["entry"]} for row in results],
                "applied": [] if applied is None else applied["applied"],
                "backup": None if applied is None else applied.get("backup"),
                "manual_page": None if applied is None else applied.get("manual_page")}
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    modops.write_json(ctx.profile_dir / "modops-add-report.json", document)
    for index, row in enumerate(results, 1):
        verdict = row["verdict"]
        label = ZH.get(verdict, verdict) if lang == "zh" else verdict
        print(f"[add] {index}: {row['name'] or row['url']}: {label}")
        for reason in row["reasons"][:5]:
            print("[add]   " + (translated_reason(reason) if lang == "zh" else reason))
        if row.get("file_id"):
            print(f"[add]   file ID {row['file_id']}")
    return document


def run_add(args):
    import modops
    ctx = modops.Context(args)
    catalogue = modops.load_json(ctx.catalogue)
    screened = screen_urls(args.urls, catalogue, ctx=ctx, rules=ctx.rules,
                           file_id=args.file_id)
    applied = (apply_selected(ctx, catalogue, screened,
                              include_review=args.include_review)
               if args.apply else None)
    make_report(ctx, screened, applied=applied, lang=args.lang)
    if args.apply:
        print("[add] run go to install; Nexus website downloads require owner clicks")
    return 0
