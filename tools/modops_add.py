"""Owner-URL suitability screening, offline-testable and fail-closed.

Public Nexus GraphQL metadata is permitted; downloading from the Nexus
website is never automated. Application only updates a catalogue and emits
the existing owner-click HTML page. It never starts a go run.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import urllib.parse
import os
from pathlib import Path

VERDICTS = ("ACCEPT", "REVIEW", "REJECT", "NEEDS_CHOICE",
            "ALREADY_INSTALLED", "UPDATE_AVAILABLE", "UNSUPPORTED_SOURCE")
MAIN = {"MAIN", "MAIN FILE", "MAIN FILES", "1"}
EXCLUSIVE = ("weather", "enb-cs", "skeleton", "body", "ui-skin")
OK_RUNTIME = re.compile(r"(?i)(?:\b1\.7\.104\b|\b1\.6\.1170\+?\b|"
                        r"\bNG\b|\bAE\b|anniversary edition)")
BAD_RUNTIME = re.compile(r"(?i)(?:\b1\.5\.97\s+only\b|\bVR\s+only\b|"
                         r"\bSE\s+only\b)")
CHINESE = re.compile(r"(?i)(?:traditional chinese|chinese traditional|"
                     r"\bzh[-_]tw\b|繁體|繁中)")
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
    if (not original.startswith("https://") or
            any(ch.isspace() or ch in ('"', "'", "\\") or ord(ch) < 32
                for ch in original) or original.startswith("-")):
        return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid URL argument"}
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
        query = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if len(query.get("file_id", [])) > 1:
            return {"verdict": "UNSUPPORTED_SOURCE", "reason": "repeated file_id not allowed"}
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
            owner = match.group(1)
            repository = match.group(2).removesuffix(".git")
            repo = owner + "/" + repository
            tag = urllib.parse.unquote(match.group(3)) if match.group(3) else None
            if any(part.startswith(".") or part.endswith(".") or part in (".", "..")
                   for part in (owner, repository) if part) or (
                    tag and (tag.startswith(".") or tag.endswith("."))):
                return {"verdict": "UNSUPPORTED_SOURCE",
                        "reason": "noncanonical GitHub owner/repository/tag"}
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
    if not paths:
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
            "dlcRequirements{gameExpansion{name}}}}}",
            {"id": str(modid)})
        item = (result.get("mod") or {}).get("modRequirements") or {}
        nexus = item.get("nexusRequirements") or {}
        info["requirements"] = (nexus.get("nodes") or []) if isinstance(nexus, dict) else []
        info["requirements"] += [
            {"name": (d.get("gameExpansion") or {}).get("name") or "DLC",
             "dlcName": (d.get("gameExpansion") or {}).get("name") or "DLC",
             "externalRequirement": True}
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



CONTENT_EXTENSIONS = (".esp", ".esm", ".esl", ".dll", ".bsa")
CONTENT_NAMES = ("ModuleConfig.xml", "moduleconfig.xml", "MODULECONFIG.XML")


def nexus_file_contents(modid, fileid, *, page=80, max_pages=25):
    """Public paged archive index, filtered to plugins, DLLs, BSAs and FOMOD.

    An indexed archive without such files returns one real sample path so
    the manifest is known and pluginless. Unsupported schema, a different
    owner mod or an incomplete page walk => unknown (None).
    """
    import modops
    base = "fileId:[{value:$file}],gameId:[{value:1704}]"
    wanted = ("filter:[{op:OR,fileExtensionExact:[" +
              ",".join('{value:"%s"}' % ext for ext in CONTENT_EXTENSIONS) +
              "],fileNameWildcard:[" +
              ",".join('{value:"%s"}' % name for name in CONTENT_NAMES) + "]}]")
    query = ("query($file:Int!,$offset:Int!){"
             "all:modFileContents(filter:{" + base + "},count:1){totalCount nodes{modId filePath}}"
             " sel:modFileContents(filter:{op:AND," + base + "," + wanted + "},"
             "count:" + str(int(page)) + ",offset:$offset){totalCount nodes{modId filePath}}}")
    try:
        found, sample, offset = [], [], 0
        for _ in range(max_pages):
            result = modops.nexus_query(query, {"file": int(fileid), "offset": offset})
            every, chosen = result.get("all") or {}, result.get("sel") or {}
            nodes = chosen.get("nodes")
            total = chosen.get("totalCount")
            if not isinstance(nodes, list) or type(total) is not int:
                return None
            if offset == 0:
                sample = [n for n in every.get("nodes") or [] if isinstance(n, dict)]
                if not sample or type(every.get("totalCount")) is not int:
                    return None
            for node in nodes + sample[:1]:
                if not isinstance(node, dict) or str(node.get("modId")) != str(modid):
                    return None
            found.extend(nodes)
            offset += len(nodes)
            if offset >= total or not nodes:
                if offset < total:
                    return None
                return found or sample[:1]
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


def _requirement_unavailable(entry, target_size):
    """Return why a catalogue requirement cannot satisfy this profile."""
    if entry.get("enabled") is False or entry.get("keep_disabled"):
        return "disabled"
    tier = entry.get("tier", 1000)
    if type(tier) is not int or tier > target_size:
        return "above the selected size"
    return None


BASE_DLC = frozenset(("dawnguard", "dragonborn", "hearthfire", "hearthfires"))


def _requirement_id(dependency):
    """Nexus GraphQL reports requirement mod IDs as decimal strings."""
    value = dependency.get("modId") or dependency.get("modid")
    if isinstance(value, str) and value.isdecimal() and value[0] != "0":
        value = int(value)
    return value if type(value) is int else None


def _provided_requirement(catalogue, rules, modid, target_size):
    """Return (True, entry name or None) for a rules-mapped requirement.

    config/modops-rules.json provided_requirements maps a Nexus mod ID to
    "bootstrap" (installed outside the catalogue, e.g. SKSE), "runtime"
    (native to runtime 1.7.104, e.g. backported ESL support) or to the exact
    name of an enabled catalogue entry installed from a non-Nexus source.
    """
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    provider = table.get(str(modid)) if isinstance(table, dict) else None
    if not isinstance(provider, str) or not provider:
        return False, None
    if provider in ("bootstrap", "runtime"):
        return True, None  # installed outside the catalogue / native to 1.7.104
    entries, _ = _existing(catalogue)
    match = next((e for e in entries
                  if str(e.get("name", "")).casefold() == provider.casefold()), None)
    if match is None or _requirement_unavailable(match, target_size):
        return False, None
    return True, match["name"]


def _provided_offsite(rules, dependency):
    """An off-site requirement whose host is mapped to "bootstrap"."""
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    if not isinstance(table, dict) or not dependency.get("externalRequirement"):
        return False
    try:
        host = (urllib.parse.urlsplit(str(dependency.get("url") or "")).hostname or "").casefold()
    except ValueError:
        return False
    return bool(host) and any(
        isinstance(key, str) and key.startswith("host:") and value == "bootstrap" and
        (host == key[5:].casefold() or host.endswith("." + key[5:].casefold()))
        for key, value in table.items())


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


def selection_key(row):
    """Stable exact approved source+file identity, not just a mod page URL."""
    file_id = row.get("file_id")
    if type(file_id) is not int:
        file_id = 0  # GitHub releases do not have Nexus file IDs
    return str(row.get("url") or "") + "#" + str(file_id)


def _translation_screen(base_row, info, parent, existing, target_size):
    """The translation is another independently selectable, reviewed row."""
    entry = _translation(info, parent)
    if entry is None:
        return None
    source = next((r for r in info.get("translations") or []
                   if isinstance(r, dict) and
                   (r.get("modId") or r.get("modid")) == entry["modid"] and
                   (r.get("fileId") or r.get("fileid")) == entry["fileid"]), {})
    fileid, modid = entry["fileid"], entry["modid"]
    url = ("https://www.nexusmods.com/skyrimspecialedition/mods/" +
           str(modid) + "?file_id=" + str(fileid))
    content = source.get("contents")
    manifest = manifest_paths(content)
    entry["tier"] = target_size
    if manifest["known"]:
        entry["plugins"] = manifest["plugins"]
    row = {
        "url": url, "verdict": "ACCEPT",
        "name": entry["name"], "author": source.get("author", ""),
        "version": entry.get("version"), "updated": source.get("updated"),
        "adult": source.get("adult"), "file_id": fileid,
        "files": [{"file_id": f.get("fileId"), "name": f.get("name"),
                   "version": f.get("version")}
                  for f in source.get("files") or [] if isinstance(f, dict)] or
                 [{"file_id": fileid, "name": entry.get("file_name"),
                   "version": entry.get("version")}],
        "reasons": [], "blocking": [], "requires_modids": [],
        "also_needed": [], "manifest": manifest, "entry": entry,
        "tier": target_size, "kind": "translation",
        "parent_key": selection_key(base_row),
    }
    if modid in existing:
        _reason(row, "translation Nexus mod ID already installed",
                "ALREADY_INSTALLED")
    # Only a verified exact parent's version or matching parent archive filename
    # is evidence of a compatible translation. 'Mandarin' is not Traditional.
    version = str(source.get("version") or "").casefold()
    parent_version = str(parent.get("file_version") or "").casefold()
    trans_file = str(source.get("file_name") or source.get("name") or "").casefold()
    base_file = str(parent.get("file_name") or "").casefold()
    if not ((version and parent_version and version == parent_version) or
            (base_file and len(base_file) > 5 and base_file in trans_file)):
        _reason(row, "translation version/file does not match selected parent",
                "REVIEW")
    if not manifest["known"]:
        _reason(row, "translation archive file list unverified", "REVIEW")
    if source.get("adult"):
        _reason(row, "translation adult metadata requires review", "REVIEW")
    return row


def _exclusive(catalogue, rules, modid, *, name="", category=""):
    """One functional rule table shared with future choice-groups.

    Members describe installed primary overhauls, not patches, addons or
    integration files. Conflicts can only produce REVIEW, never disable.
    """
    groups = rules.get("exclusive_groups", []) if isinstance(rules, dict) else []
    entries, _ = _existing(catalogue)
    excluded = re.compile(r"\b(?:patch|refit|addon|skin|integration|compat)\b", re.I)
    for item in groups:
        if not isinstance(item, dict):
            continue
        members = {x for x in item.get("modids", ()) if type(x) is int}
        installed_names = {str(x).casefold() for x in item.get("mod_names", ())}
        matches = modid in members
        if not matches and not excluded.search(name):
            pattern = item.get("match_words") or r"(?!)"
            cat_pattern = item.get("category_words") or r"(?!)"
            try:
                matches = bool(re.search(pattern, name, re.I) or
                               re.search(cat_pattern, str(category), re.I))
            except re.error:
                continue
        if not matches:
            continue
        present = [row.get("name") for row in entries
                   if row.get("enabled", True) and
                   (row.get("modid") in members or
                    str(row.get("name", "")).casefold() in installed_names) and
                   row.get("modid") != modid]
        if present:
            return item.get("group", "exclusive"), present[:5]
    return None, []


def _exclusive_hard(rules, group, modid):
    """True when a hard group names this exact Nexus mod (a declared incompatibility)."""
    for item in rules.get("exclusive_groups", []) if isinstance(rules, dict) else []:
        if (isinstance(item, dict) and item.get("group") == group and item.get("hard") is True
                and type(modid) is int and modid in item.get("modids", ())):
            return True
    return False


def hard_opposite(rules, rows, modid):
    """(group, names): enabled rows on a hard side opposite the one holding modid."""
    if type(modid) is not int:
        return None, []
    for item in rules.get("exclusive_groups", []) if isinstance(rules, dict) else []:
        sides = item.get("hard_sides") if isinstance(item, dict) else None
        if not isinstance(sides, list) or item.get("hard") is not True:
            continue
        own = [s for s in sides if isinstance(s, list) and modid in s]
        if not own:
            continue
        other = {x for s in sides if isinstance(s, list) and s is not own[0]
                 for x in s if type(x) is int}
        names = [r.get("name") for r in rows if isinstance(r, dict)
                 and r.get("enabled", True) and r.get("modid") in other]
        if names:
            return item.get("group", "exclusive"), names
    return None, []


def exclusive_conflicts(rules, rows):
    """Hard exclusive groups with enabled rows on two or more declared sides.

    Group item ``hard_sides`` is a list of Nexus mod id lists; one enabled row
    on each of two sides is an incompatible pair. Returns (group, reason, names).
    """
    found = []
    for item in rules.get("exclusive_groups", []) if isinstance(rules, dict) else []:
        if not isinstance(item, dict) or item.get("hard") is not True:
            continue
        sides = item.get("hard_sides")
        if not isinstance(sides, list):
            continue
        hit = []
        for side in sides:
            ids = {x for x in side if type(x) is int} if isinstance(side, list) else set()
            names = [r.get("name") for r in rows
                     if isinstance(r, dict) and r.get("enabled", True) and r.get("modid") in ids]
            if names:
                hit.append(names)
        if len(hit) >= 2:
            found.append((item.get("group", "exclusive"), item.get("reason", ""),
                          [n for names in hit for n in names]))
    return found


def _reason(row, message, verdict=None):
    # Critical requirements are never hidden by the five-reason UI limit.
    blocking = row.setdefault("blocking", [])
    if (message.startswith(("required Nexus mod", "requirement recursion",
                           "off-site or DLC requirement",
                           "requirements metadata unavailable",
                           "plugin count unknown")) and
            message not in blocking):
        blocking.append(message)
    if message not in row["reasons"]:
        if len(row["reasons"]) < 5:
            row["reasons"].append(message)
        elif verdict in ("REJECT", "UNSUPPORTED_SOURCE", "NEEDS_CHOICE"):
            row["reasons"][-1] = message  # never hide the decisive refusal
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
               rules=None, file_id=None, ctx=None, depth=0, visited=None,
               cache=None, additional_file=False):
    """A verdict always contains explicit evidence gaps, never a guessed ACCEPT.

    `additional_file=True` screens one more file of a mod that is already in the catalogue (a
    compatibility patch that lives on the target mod's own page). The file must differ from the
    catalogue's files of that mod; it becomes its own entry with its own name."""
    import modops
    parsed = parse_url(url)
    cache = {} if cache is None else cache
    from modops_size import selected_size
    target_size = selected_size(ctx, catalogue)
    result = {"url": url, "verdict": "ACCEPT", "tier": target_size, "name": "", "author": "",
              "version": "", "updated": None, "adult": None,
              "file_id": None, "files": [], "reasons": [], "blocking": [],
              "requires_modids": [], "also_needed": [],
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
            if ("nexus", modid) not in cache:
                cache[("nexus", modid)] = nexus(modid)
            info = cache[("nexus", modid)]
        except (modops.ModopsError, OSError, ValueError) as exc:
            _reason(result, "Nexus metadata unavailable: " + type(exc).__name__, "REVIEW")
            return result
        result.update(name=str(info.get("name") or f"Nexus {modid}"),
                      author=info.get("author"), version=info.get("version"),
                      updated=info.get("updated"), adult=info.get("adult"))
        files = info.get("files") or []
        result["files"] = [{"file_id": f.get("fileId"), "name": f.get("name"),
                            "category": f.get("category"), "version": f.get("version"),
                            "description": f.get("description")}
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
        result["entry"]["tier"] = target_size  # owner-selected tier, never silent 1500
        if chosen.get("light_flag") is True:
            result["entry"]["light"] = True
        if not info.get("metadata_complete", False):
            _reason(result, "mod name, author or metadata not fully verified", "REVIEW")
        if info.get("requirements_unverified"):
            _reason(result, "requirements metadata unavailable; cannot prove masters", "REVIEW")
        if not manifest["known"]:
            _reason(result, "archive contents unverified; inspect after owner download", "REVIEW")
        if info.get("adult") is True:
            _reason(result, "adult content requires review", "REVIEW")
        if manifest["fomod"]:
            key = f"{modid}:{chosen['fileId']}"
            pins = rules.get("fomod_choices", {}) if isinstance(rules, dict) else {}
            if key not in pins or not pins[key]:
                _reason(result, "FOMOD choices need pinned options before install", "REVIEW")
        # Only chosen MAIN file metadata is runtime evidence. A page-wide
        # requirement on Address Library cannot prove DLL compatibility.
        evidence = " ".join(str(chosen.get(k) or "") for k in
                            ("name", "description", "version"))
        if manifest["dlls"]:
            good, bad = bool(OK_RUNTIME.search(evidence)), bool(BAD_RUNTIME.search(evidence))
            if good and bad:
                _reason(result, "selected DLL file mixes old and current runtime", "REVIEW")
            elif bad:
                _reason(result, "SKSE DLL supports only legacy or VR runtime", "REJECT")
            elif not good:
                _reason(result, "DLL runtime not proven; header gate after download", "REVIEW")
        already = ids.get(modid)
        if additional_file and already is not None:
            if any(e.get("modid") == modid and e.get("fileid") == chosen["fileId"] for e in entries):
                _reason(result, "this Nexus file is already in the catalogue", "ALREADY_INSTALLED")
                return result
            already = None
            _reason(result, "additional file of an installed mod", None)
        if additional_file:
            # a patch file is its own entry: the name carries the file, never the mod alone
            file_label = str(chosen.get("name") or chosen["fileId"])
            taken = {str(e.get("name", "")).casefold() for e in entries}
            name = result["entry"]["name"]
            if file_label.casefold() not in name.casefold():
                name = f"{result['name']} - {file_label} {chosen.get('version') or ''}".strip()
            if name.casefold() in taken:
                name = f"{name} (file {chosen['fileId']})"
            result["entry"]["name"] = name
        if already is not None:
            if type(already.get("fileid")) is int and already["fileid"] < chosen["fileId"]:
                _reason(result, "mod already installed; use update", "UPDATE_AVAILABLE")
            else:
                _reason(result, "Nexus mod ID already in catalogue", "ALREADY_INSTALLED")
            return result
        group, prior = (None, []) if additional_file else _exclusive(
            catalogue, rules, modid, name=result["name"],
            category=info.get("category") or info.get("categories") or "")
        if prior:
            _reason(result, "exclusive " + str(group) + ": replaces " +
                    ", ".join(prior),
                    "REJECT" if _exclusive_hard(rules, group, modid) else "REVIEW")
        opposite_group, opposite = hard_opposite(rules, entries, modid)
        if opposite:
            _reason(result, "exclusive " + str(opposite_group) + ": incompatible with " +
                    ", ".join(opposite[:5]), "REJECT")
        existing_plugins = {p.casefold() for e in entries for p in e.get("plugins", [])
                            if isinstance(p, str)}
        collision = [p for p in manifest["plugins"] if p.casefold() in existing_plugins]
        if collision:
            _reason(result, "duplicate plugin " + ", ".join(collision[:4]), "REJECT")
        for dependency in info.get("requirements") or []:
            if not isinstance(dependency, dict):
                continue
            depid = _requirement_id(dependency)
            if type(depid) is int and depid > 0 and depid not in result["requires_modids"]:
                result["requires_modids"].append(depid)
            if (type(depid) is int and depid > 0 and
                    not dependency.get("externalRequirement")):
                provided, provider = _provided_requirement(
                    catalogue, rules, depid, target_size)
                if provided:
                    if provider:
                        result["entry"]["requires"].append(provider)
                elif depid in ids:
                    unavailable = _requirement_unavailable(ids[depid], target_size)
                    if unavailable:
                        _reason(result, "required Nexus mod " + str(depid) +
                                " is in the catalogue but " + unavailable, "REVIEW")
                    else:
                        result["entry"]["requires"].append(ids[depid]["name"])
                elif depth >= 2:
                    result["also_needed"].append({"modid": depid, "verdict": "REVIEW"})
                    _reason(result, "requirement recursion >2 needs review", "REVIEW")
                else:
                    sub = screen_one(
                        "https://www.nexusmods.com/skyrimspecialedition/mods/" + str(depid),
                        catalogue, nexus=nexus, github=github, rules=rules,
                        ctx=ctx, depth=depth + 1, visited=visited, cache=cache)
                    result["also_needed"].append(sub)
                    if sub["verdict"] == "ACCEPT" and sub["entry"]:
                        result["entry"]["requires"].append(sub["entry"]["name"])
                    else:
                        _reason(result, "required Nexus mod " + str(depid) +
                                " not accepted", "REVIEW")
            elif str(dependency.get("dlcName") or "").casefold() in BASE_DLC:
                continue  # Skyrim Special Edition always ships these masters.
            elif _provided_offsite(rules, dependency):
                continue  # e.g. SKSE from silverlock.org, installed by bootstrap.
            else:
                result["also_needed"].append({"name": dependency.get("name", "external/DLC"),
                                               "verdict": "REVIEW"})
                _reason(result, "off-site or DLC requirement", "REVIEW")
        result["translation_row"] = None if additional_file else _translation_screen(
            result, info, result["entry"], ids, target_size)
        result["translation"] = (result["translation_row"]["entry"]
                                 if result["translation_row"] else None)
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
        result["entry"]["tier"] = target_size
        if not result["entry"].get("sha256"):
            _reason(result, "publisher SHA256 missing; cannot be added until "
                    "the release publishes a SHA256", "REVIEW")
        if not manifest["known"]:
            _reason(result, "archive contents unverified", "REVIEW")
        if manifest["dlls"]:
            evidence = " ".join(str(chosen.get(k) or "") for k in ("name", "version"))
            evidence += " " + str(info.get("version") or "")
            good, bad = bool(OK_RUNTIME.search(evidence)), bool(BAD_RUNTIME.search(evidence))
            if good and bad:
                _reason(result, "GitHub DLL asset has mixed old/current runtime", "REVIEW")
            elif bad:
                _reason(result, "DLL legacy/VR-only", "REJECT")
            elif not good:
                _reason(result, "DLL runtime unverified", "REVIEW")
    if result["entry"] and result["verdict"] in ("ACCEPT", "REVIEW"):
        if not (result.get("manifest") or {}).get("known"):
            _reason(result, "plugin count unknown; budget assumes 1 full", "REVIEW")
        from modops_size import tier_budget_table
        # Header-free budget projection, never a per-dependency grow_plan call.
        projected = dict(catalogue)
        projected["entries"] = list(catalogue.get("entries", ())) + [result["entry"]]
        table = tier_budget_table(projected, ctx=ctx, max_size=target_size)
        overflow = next((r for r in table if r["over"]), None)
        assumed_full = 1 if not (result.get("manifest") or {}).get("known") else 0
        if overflow is None and table and table[-1]["full"] + assumed_full > table[-1]["full_limit"]:
            overflow = dict(table[-1], full=table[-1]["full"] + assumed_full)
        if overflow:
            _reason(result, f"capacity exceeded at selected size {target_size}: "
                    f"full {overflow['full']}/{overflow['full_limit']}, "
                    f"light {overflow['light']}/{overflow['light_limit']}; "
                    "no higher tier can bypass fixed plugin limits; verify installed "
                    "headers or select an ESL/pluginless variant", "REJECT")

    return result


def screen_urls(urls, catalogue, **kwargs):
    """Screen once per real source-file identity and validate one complete batch."""
    import modops
    from modops_size import tier_budget_table, selected_size
    cache, seen, results = {}, set(), []
    for url in urls:
        row = screen_one(url, catalogue, cache=cache, **kwargs)
        entry = row.get("entry")
        if entry and entry.get("kind") == "nexus":
            identity = ("nexus", entry.get("modid"), entry.get("fileid"))
            parsed = parse_url(url)
            if "verdict" not in parsed:
                row["url"] = parsed["canonical"]  # uniform source/file selection key
        elif entry and entry.get("kind") == "github":
            identity = ("github", str(entry.get("repo", "")).casefold(),
                        str(entry.get("archive", "")).casefold())
        else:
            identity = ("url", url)
        if identity in seen:
            continue
        seen.add(identity)
        results.append(row)
    ctx = kwargs.get("ctx")
    if ctx is not None:
        rows = [row for row in screened_rows(results)
                if row.get("entry") and row.get("verdict") in ("ACCEPT", "REVIEW")]
        if rows:
            candidates = [dict(row["entry"]) for row in rows]
            try:
                # Exactly one grow for this complete, deduplicated candidate set.
                planned, _adds, _extra, _budget = modops.grow_plan(
                    catalogue, {"entries": candidates}, ctx=ctx)
                target_size = selected_size(ctx, catalogue)
                table = tier_budget_table(planned, ctx=ctx, max_size=target_size)
                unknown_count = sum(
                    not (row.get("manifest") or {}).get("known", False)
                    for row in rows)
                if table and (table[-1]["full"] + unknown_count >
                              table[-1]["full_limit"]):
                    raise modops.ModopsError(
                        f"unknown archive plugin budget exceeded for "
                        f"{unknown_count} unverified candidates")
            except modops.ModopsError as exc:
                detail = str(exc)
                # Do not poison unrelated candidates with one duplicated row.
                affected = [
                    row for row in rows
                    if (str(row["entry"].get("name", "")).casefold() in detail.casefold()
                        or re.search(r"(?<!\d)" +
                                     re.escape(str(row["entry"].get("modid"))) +
                                     r"(?!\d)", detail))
                ]
                if not affected:
                    raise modops.ModopsError(
                        "batch validation could not identify a failing candidate: "
                        + detail[:180]) from exc
                verdict = "REJECT" if "budget exceeded" in detail else "REVIEW"
                for row in affected:
                    _reason(row, "batch grow validation: " + detail[:180], verdict)
    return results

def screened_rows(results):
    """Every dependency and translation is visible as its own selectable row.

    Parent selections never imply that a dependent requirement or paired
    translation has been approved. External requirements are shown but cannot
    be selected without a valid candidate.
    """
    seen, out = set(), []
    def walk(row, parent=None):
        for dep in row.get("also_needed") or ():
            if isinstance(dep, dict):
                if dep.get("entry") and dep.get("url"):
                    walk(dep, parent=selection_key(row))
                else:
                    out.append({"kind": "external_requirement",
                                "name": dep.get("name", "Unverified requirement"),
                                "url": "", "verdict": "REVIEW",
                                "reasons": ["dependency requires manual verification"],
                                "entry": None, "file_id": None, "selection_key": None})
        entry = row.get("entry")
        if entry is not None and row.get("url"):
            key = selection_key(row)
            if key not in seen:
                seen.add(key)
                child = row  # preserve verdict attribution in original screened tree
                child["selection_key"] = key
                child["kind"] = child.get("kind") or "mod"
                child["tier"] = entry.get("tier", row.get("tier"))
                if parent:
                    child["parent_key"] = parent
                out.append(child)
        elif row.get("url"):
            out.append({**row, "kind": "mod", "selection_key": None})
        translated = row.get("translation_row")
        if isinstance(translated, dict):
            walk(translated, parent=selection_key(row))
    for result in results:
        walk(result)
    return out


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


def pending_nexus_click_entries(page):
    """Preserve previously requested, not-yet-arrived owner-click links."""
    import html
    page = Path(page)
    if not page.is_file():
        return []
    markup = page.read_text(encoding="utf-8-sig")
    entries = []
    for link, title, status in re.findall(
            r'<li><a href="([^"]+)"[^>]*>(.*?)</a>(.*?)</li>',
            markup, flags=re.I | re.S):
        if "click Files / Slow Download" not in html.unescape(status):
            continue
        url = html.unescape(link)
        parsed = urllib.parse.urlsplit(url)
        match = NEXUS_PATH.fullmatch(parsed.path)
        fid = urllib.parse.parse_qs(parsed.query).get("file_id", [])
        if (parsed.hostname not in ("www.nexusmods.com", "nexusmods.com") or
                not match or match.group(1).casefold() != "skyrimspecialedition" or
                len(fid) != 1 or not fid[0].isdecimal()):
            raise ValueError("previous Nexus click page contains an unverified link")
        name = html.unescape(re.sub(r"<[^>]*>", "", title)).split(" (", 1)[0]
        entries.append({"name": name or "Pending Nexus file",
                        "kind": "nexus", "modid": int(match.group(2)),
                        "fileid": int(fid[0]), "archive": ""})
    required_markup = re.sub(
        r'<li\s+data-group="(?:4k|compat)"[^>]*>.*?</li>',
        "", markup, flags=re.I | re.S)
    if "click Files / Slow Download" in required_markup and not entries:
        raise ValueError("existing pending Nexus click page could not be preserved")
    return entries


ENTRY_FIELDS = frozenset((
    "name", "kind", "modid", "fileid", "version", "file_name", "file_version",
    "plugins", "light", "category", "requires", "patch_for", "cht",
    "runtime_evidence", "why", "sources", "archive", "tier",
    "repo", "tag", "sha256", "url",
))


def _screened_sha256(rows):
    serialized = json.dumps(rows, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _selected_entry(row):
    """Whitelist fields; reconstruct source URLs offline from approved identity."""
    import modops
    source = row.get("entry")
    if not isinstance(source, dict):
        raise modops.ModopsError("selected candidate has no entry")
    entry = {key: value for key, value in source.items() if key in ENTRY_FIELDS}
    parsed = parse_url(row.get("url"))
    if "verdict" in parsed or parsed["kind"] != entry.get("kind"):
        raise modops.ModopsError("report source identity is inconsistent")
    if parsed["kind"] == "nexus":
        modid, fileid = entry.get("modid"), entry.get("fileid")
        if (type(modid) is not int or type(fileid) is not int or
                modid != parsed["modid"] or fileid <= 0):
            raise modops.ModopsError("Nexus report file ID/source identity changed")
        if type(row.get("file_id")) is int and row["file_id"] != fileid:
            raise modops.ModopsError("report file ID changed since screening")
        canonical = parsed["canonical"]
        expected = ([canonical + "?tab=files&file_id=" + str(fileid)]
                    if row.get("kind") == "translation" else
                    [canonical, canonical + "?tab=files&file_id=" + str(fileid)])
        if source.get("sources") != expected:
            raise modops.ModopsError("Nexus report sources changed since screening")
        entry["sources"] = expected
    elif parsed["kind"] == "github":
        repo = str(entry.get("repo") or "")
        if repo.casefold() != parsed["repo"].casefold():
            raise modops.ModopsError("GitHub report repository changed")
        if source.get("sources") != [parsed["canonical"]]:
            raise modops.ModopsError("GitHub report sources changed since screening")
        asset = str(source.get("url") or "")
        tag, archive = source.get("tag"), source.get("archive")
        if (not isinstance(tag, str) or not tag or
                not isinstance(archive, str) or not archive or
                archive in (".", "..") or "/" in archive or "\\" in archive):
            raise modops.ModopsError("GitHub archive tag/asset unverified")
        expected_url = ("https://github.com/" + repo + "/releases/download/" +
                        urllib.parse.quote(tag, safe="") + "/" +
                        urllib.parse.quote(archive, safe=""))
        if (asset != expected_url or
                not re.fullmatch(r"[a-f0-9]{64}", str(source.get("sha256") or ""))):
            raise modops.ModopsError("GitHub archive host/repo/hash unverified")
        entry["sources"] = [parsed["canonical"]]
    else:
        raise modops.ModopsError("unsupported selected provider")
    if (not isinstance(entry.get("plugins"), list) or
            any(not isinstance(v, str) for v in entry["plugins"]) or
            not isinstance(entry.get("name"), str) or
            not isinstance(entry.get("requires", []), list)):
        raise modops.ModopsError("invalid selected candidate record fields")
    return entry


def _verify_offline_selection(row):
    """Fail closed on report evidence that independently implies REJECT."""
    import modops
    entry = row["entry"]
    manifest = row.get("manifest")
    if not isinstance(manifest, dict):
        raise modops.ModopsError("selected report has no archive evidence")
    plugins = manifest.get("plugins")
    if (not isinstance(plugins, list) or
            any(not isinstance(name, str) for name in plugins)):
        raise modops.ModopsError("selected archive plugin evidence invalid")
    if manifest.get("known") and (
            sorted(p.casefold() for p in plugins) !=
            sorted(p.casefold() for p in entry.get("plugins", ()))):
        raise modops.ModopsError("selected plugin list differs from archive evidence")
    if not manifest.get("known") and entry.get("plugins"):
        raise modops.ModopsError("unverified archive has invented plugin list")
    if manifest.get("dlls"):
        if entry.get("kind") == "nexus":
            files = [f for f in row.get("files", ())
                     if isinstance(f, dict) and
                     f.get("file_id") == row.get("file_id")]
            if len(files) != 1:
                raise modops.ModopsError("selected DLL file evidence missing")
            evidence = " ".join(str(files[0].get(k) or "") for k in
                                ("name", "description", "version"))
        else:
            evidence = " ".join(str(entry.get(k) or "") for k in
                                ("file_name", "file_version", "version"))
        if BAD_RUNTIME.search(evidence) and not OK_RUNTIME.search(evidence):
            raise modops.ModopsError("legacy-only DLL evidence is REJECT")


def apply_selected(ctx, catalogue, results, *, include_review=False,
                   selected_keys=None, allow_missing_requirements=()):
    """Apply exactly the explicitly selected candidates, never implicit children."""
    import modops
    from modops_size import selected_size
    target_size = selected_size(ctx, catalogue)
    if selected_keys is not None:
        selected = list(selected_keys)
        if not selected or len(set(selected)) != len(selected):
            raise modops.ModopsError("add requires unique explicitly selected report rows")
        selected_set = set(selected)
    else:
        # Direct Python callers without a UI selection get top-level ACCEPT only.
        selected_set = {selection_key(r) for r in results if r.get("entry") and
                        r.get("verdict") == "ACCEPT" and r.get("url")}
    visible = screened_rows(results)
    available = {row["selection_key"]: row for row in visible
                 if row.get("entry") and row.get("selection_key")}
    unknown = selected_set - available.keys()
    if unknown:
        raise modops.ModopsError("selected report row/file ID no longer exists")
    chosen = []
    for row in visible:
        key = row.get("selection_key")
        if not key or key not in selected_set:
            continue
        if row["verdict"] not in ("ACCEPT", "REVIEW"):
            raise modops.ModopsError("selected row was not eligible: " + key)
        if row["verdict"] == "REVIEW" and not include_review:
            raise modops.ModopsError("REVIEW row requires explicit --include-review: " + key)
        if type(row.get("file_id")) is int and row["entry"].get("fileid") != row["file_id"]:
            raise modops.ModopsError("selected report file ID differs from candidate")
        row_tier = row["entry"].get("tier", target_size)
        if row_tier != target_size:
            raise modops.ModopsError(
                f"selected mod requires size {row_tier}, current size {target_size}")
        _verify_offline_selection(row)
        chosen.append(row)
    if len(chosen) != len(selected_set):
        raise modops.ModopsError("selected report rows were not unique")
    new_entries = [_selected_entry(row) for row in chosen]
    if not new_entries:
        return {"applied": [], "backup": None, "manual_page": None, "size": target_size}
    known = {e.get("name", "").casefold() for e in catalogue.get("entries", [])
             if isinstance(e, dict)}
    planned = {e["name"].casefold() for e in new_entries}
    selected_ids = {row["entry"].get("modid") for row in chosen
                    if type(row["entry"].get("modid")) is int}
    installed_ids = {e.get("modid") for e in catalogue.get("entries", [])
                     if isinstance(e, dict) and type(e.get("modid")) is int
                     and e.get("modid") > 0 and
                     _requirement_unavailable(e, target_size) is None}
    rules = getattr(ctx, "rules", {}) or {}
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    installed_ids |= {int(key) for key in (table if isinstance(table, dict) else {})
                      if str(key).isdecimal() and
                      _provided_requirement(catalogue, rules, int(key), target_size)[0]}
    waivers = set(allow_missing_requirements)
    for row in chosen:
        missing = [modid for modid in row.get("requires_modids", ())
                   if modid not in selected_ids | installed_ids | waivers]
        if missing:
            raise modops.ModopsError(
                f"required Nexus dependency modid {missing} not ticked or "
                f"enabled at the selected size for {row['entry']['name']}; "
                "--include-review does not waive requirements")
        if (any("requirements metadata unavailable" in str(reason)
                for reason in (row.get("blocking") or []) + (row.get("reasons") or [])) and
                row["entry"].get("modid") not in waivers):
            raise modops.ModopsError(
                "requirements metadata unavailable for " + row["entry"]["name"] +
                "; --allow-missing-requirement MODID must name this parent")
    # Make explicit owner waivers visible in durable catalogue provenance.
    for row, entry in zip(chosen, new_entries):
        waived = sorted({modid for modid in row.get("requires_modids", ())
                         if type(modid) is int and modid in waivers
                         and modid not in selected_ids | installed_ids})
        notes = ["owner waived requirement " + str(modid) for modid in waived]
        unknown_metadata = any(
            "requirements metadata unavailable" in str(reason)
            for reason in (row.get("blocking") or []) + (row.get("reasons") or []))
        if unknown_metadata and row["entry"].get("modid") in waivers:
            notes.append("owner waived unknown requirements")
        if notes:
            original_why = str(entry.get("why") or "").strip()
            entry["why"] = "; ".join(([original_why] if original_why else []) + notes)
    for entry in new_entries:
        if any(str(req).casefold() not in known | planned
               for req in entry.get("requires", ())):
            raise modops.ModopsError("required dependency was not ticked: " + entry["name"])
        if any(str(req).casefold() not in known | planned
               for req in entry.get("patch_for", ())):
            raise modops.ModopsError("translation parent was not ticked: " + entry["name"])
        entry["tier"] = target_size
    # Explicitly reject duplicate or already-installed identities and plugins.
    existing_ids = {e.get("modid") for e in catalogue.get("entries", ())
                    if isinstance(e, dict) and type(e.get("modid")) is int
                    and e.get("modid") > 0}
    installed_plugins = {str(plugin).casefold()
                         for old in catalogue.get("entries", ())
                         if isinstance(old, dict)
                         for plugin in old.get("plugins", ())
                         if isinstance(plugin, str)}
    staged_ids, staged_pairs = set(), set()
    for entry in new_entries:
        mid = entry.get("modid")
        if type(mid) is int and mid > 0:
            if mid in existing_ids or mid in staged_ids:
                # a patch file of an installed mod page: a different file with a named target
                pair = (mid, entry.get("fileid"))
                if not entry.get("patch_for") or pair in staged_pairs or any(
                        (old.get("modid"), old.get("fileid")) == pair
                        for old in catalogue.get("entries", ()) if isinstance(old, dict)):
                    raise modops.ModopsError("duplicate or already installed Nexus modid")
            staged_pairs.add((mid, entry.get("fileid")))
            staged_ids.add(mid)
        current = {str(name).casefold() for name in entry.get("plugins", ())}
        if current & installed_plugins:
            raise modops.ModopsError("duplicate plugin filename already installed")
        installed_plugins.update(current)
    # Exactly one grow_plan for this accepted/REVIEW selection as a batch.
    try:
        updated, additions, _, _ = modops.grow_plan(
            catalogue, {"entries": new_entries}, ctx=ctx)
    except modops.ModopsError as exc:
        raise modops.ModopsError(
            f"add at size {target_size} failed its fixed budget/dependency gate: {exc}") from exc
    # Archive indexes that cannot be verified are conservatively one full
    # slot each; the ordinary plugin counter sees zero declared plugins.
    from modops_size import tier_budget_table
    table = tier_budget_table(updated, ctx=ctx, max_size=target_size)
    unknown_count = sum(not (row.get("manifest") or {}).get("known", False)
                        for row in chosen)
    if table and (table[-1]["full"] + unknown_count > table[-1]["full_limit"] or
                  table[-1]["light"] > table[-1]["light_limit"]):
        raise modops.ModopsError(
            f"add selected size {target_size} exceeds fixed plugin budget: "
            f"full {table[-1]['full'] + unknown_count}/{table[-1]['full_limit']}"
            f" (including {unknown_count} assumed unknown-manifest full slots)")
    needs_size = max((int(e.get("tier", target_size)) for e in additions),
                     default=target_size)
    if needs_size > target_size:
        raise modops.ModopsError(
            f"selected mods require size {needs_size}; current size {target_size}")
    original = Path(ctx.catalogue)
    backup = original.with_name(original.name + ".backup-" + modops.now() + "-" +
                                os.urandom(3).hex())
    page = ctx.downloads / "modops-nexus-click.html"
    try:
        pending = pending_nexus_click_entries(page)
    except (OSError, ValueError) as exc:
        raise modops.ModopsError("cannot safely merge existing owner-click page") from exc
    shutil.copy2(original, backup)
    old_page = page.read_bytes() if page.is_file() else None
    try:
        modops.write_catalogue(original, updated)
        nexus = [entry for entry in additions if entry.get("kind") == "nexus"]
        if nexus or pending:
            import modops_owner_click as owner_click
            owner_click.write_page_with_state(ctx, pending + nexus)
    except BaseException:
        shutil.copy2(backup, original)
        if old_page is not None:
            modops.atomic_replace_bytes(page, old_page)
        elif page.is_file():
            page.unlink()
        raise
    return {"applied": [e["name"] for e in additions],
            "backup": str(backup),
            "manual_page": str(page) if pending or nexus else None,
            "size": target_size}


def apply_from_report(ctx, catalogue, report_path, selected, *,
                      include_review=False, allow_missing_requirements=(),
                      report_sha256=None):
    """Zero network calls. Re-check catalogue hash, selected key and file ID."""
    import modops
    from modops_size import selected_size
    expected = (Path(ctx.profile_dir) / "modops-add-report.json").resolve()
    path = Path(report_path).resolve()
    if path != expected or not path.is_file():
        raise modops.ModopsError("--from-report must be this profile's review report")
    if (not isinstance(report_sha256, str) or
            not re.fullmatch(r"[a-f0-9]{64}", report_sha256)):
        raise modops.ModopsError("--apply requires the reviewed --report-sha256")
    data = modops.load_json(path)
    if (data.get("schema") != "modops.add-report.v1" or
            data.get("catalogue_sha256") != modops.sha256(ctx.catalogue)):
        raise modops.ModopsError("catalogue changed since screening; recheck URLs")
    if data.get("size") != selected_size(ctx, catalogue):
        raise modops.ModopsError("selected profile size changed since screening")
    screened = data.get("screened", ())
    if not isinstance(screened, list):
        raise modops.ModopsError("invalid screened report rows")
    for row in screened:
        if not isinstance(row, dict) or not row.get("selection_key"):
            continue
        if row["selection_key"] != selection_key(row):
            raise modops.ModopsError("report URL/file ID identity changed")
        entry = row.get("entry")
        if isinstance(entry, dict):
            fid = row.get("file_id")
            if type(fid) is int and entry.get("fileid") != fid:
                raise modops.ModopsError("report file ID changed since screening")
            parsed = parse_url(row.get("url"))
            if ("verdict" in parsed or
                    parsed["kind"] != entry.get("kind") or
                    (parsed["kind"] == "nexus" and parsed["modid"] != entry.get("modid")) or
                    (parsed["kind"] == "github" and parsed["repo"] != entry.get("repo"))):
                raise modops.ModopsError("report source identity is inconsistent")
    actual = _screened_sha256(screened)
    expected_hash = data.get("screened_sha256")
    if (not isinstance(expected_hash, str) or expected_hash != actual or
            report_sha256 != actual):
        raise modops.ModopsError("reviewed report SHA256 changed since Check")
    return apply_selected(ctx, catalogue, screened,
                          include_review=include_review, selected_keys=selected,
                          allow_missing_requirements=allow_missing_requirements)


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
    """Persist the exact candidate/file identity and base catalogue hash."""
    import modops
    from modops_size import selected_size
    current = modops.load_json(ctx.catalogue)
    visible = screened_rows(results)
    document = {"schema": "modops.add-report.v1",
                "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "profile": ctx.profile,
                "size": selected_size(ctx, current),
                "catalogue_sha256": modops.sha256(ctx.catalogue),
                "screened": [
                    {**row, "candidate": row.get("entry")}
                    for row in visible],
                "applied": [] if applied is None else applied["applied"],
                "backup": None if applied is None else applied.get("backup"),
                "manual_page": None if applied is None else applied.get("manual_page")}
    document["screened_sha256"] = _screened_sha256(document["screened"])
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    modops.write_json(ctx.profile_dir / "modops-add-report.json", document)
    for index, row in enumerate(visible, 1):
        verdict = row["verdict"]
        label = ZH.get(verdict, verdict) if lang == "zh" else verdict
        print(f"[add] {index}: {row.get('name') or row.get('url')}: {label}")
        for reason in row.get("reasons", [])[:5]:
            print("[add]   " + (translated_reason(reason) if lang == "zh" else reason))
        if row.get("file_id"):
            print(f"[add]   file ID {row['file_id']}; tier {row.get('tier', '?')}")
    print(f"[add] screened SHA256: {document['screened_sha256']}")
    return document


def run_add(args):
    """Review is read-only; apply requires an unchanged saved review report."""
    import modops
    ctx = modops.Context(args)
    catalogue = modops.load_json(ctx.catalogue)
    from modops_size import selected_size, SMOKE
    if selected_size(ctx, catalogue) == SMOKE:
        raise modops.ModopsError("the smoke tier is fixed; select a normal size before adding mods")
    urls = list(getattr(args, "urls", ()) or ())
    if args.apply and any(str(url).startswith("-") for url in urls):
        raise modops.ModopsError("cannot use option-like positional URLs with --apply")
    if args.file_id is not None and len(urls) != 1:
        raise modops.ModopsError("--file-id requires exactly one URL")
    if args.apply:
        if not getattr(args, "report_sha256", None):
            raise modops.ModopsError("add --apply requires --report-sha256 from Check")
        if urls or not args.from_report or not args.select:
            raise modops.ModopsError(
                "add --apply requires --from-report PATH and explicit --select URL#file_id; "
                "URL arguments are not accepted while applying")
        outcome = apply_from_report(
            ctx, catalogue, args.from_report, args.select,
            include_review=args.include_review,
            allow_missing_requirements=getattr(args, "allow_missing_requirement", ()),
            report_sha256=getattr(args, "report_sha256", None))
        modops.write_json(ctx.profile_dir / "modops-add-apply-result.json", {
            "schema": "modops.add-applied.v1", "applied": outcome["applied"],
            "size": outcome["size"], "manual_page": outcome["manual_page"],
            "source_report": str(args.from_report)})
        print(f"[add] applied {len(outcome['applied'])} explicit rows at size "
              f"{outcome['size']}; run go to install")
        print("[add] Nexus website downloads require owner clicks")
        return 0
    if args.from_report or args.select or not urls:
        raise modops.ModopsError("screening requires one or more explicit URLs, "
                                "without --from-report/--select")
    screened = screen_urls(urls, catalogue, ctx=ctx, rules=ctx.rules,
                           file_id=args.file_id)
    make_report(ctx, screened, lang=args.lang)
    return 0
