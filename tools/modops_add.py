"""Owner-URL suitability screening, offline-testable and fail-closed."""
from __future__ import annotations
import datetime as dt
import html, json, os, re, shutil, urllib.parse
from pathlib import Path
from modops_shared import hash_file, sha256_bytes
VERDICTS = ("ACCEPT", "REVIEW", "REJECT", "NEEDS_CHOICE", "ALREADY_INSTALLED", "UPDATE_AVAILABLE", "UNSUPPORTED_SOURCE")
MAIN = {"MAIN", "MAIN FILE", "MAIN FILES", "1"}
EXCLUSIVE = ("weather", "enb-cs", "skeleton", "body", "ui-skin")
OK_RUNTIME = re.compile(r"(?i)(?:\b1\.7\.104\b|\b1\.6\.1170\+?\b|\bNG\b|\bAE\b|anniversary edition)")
BAD_RUNTIME = re.compile(r"(?i)(?:\b1\.5\.97\s+only\b|\bVR\s+only\b|\bSE\s+only\b)")
CHINESE = re.compile(r"(?i)(?:traditional chinese|chinese traditional|\bzh[-_]tw\b|繁體|繁中)")
NEXUS_PATH = re.compile(r"/([a-z0-9_-]+)/mods/([1-9][0-9]*)/?", re.I)
GITHUB_PATH = re.compile(r"/([a-zA-Z0-9_.-]+)/([a-zA-Z0-9_.-]+)(?:/releases/tag/([a-zA-Z0-9._+%-]+))?/?")
ZH = {"ACCEPT": "可加入", "REVIEW": "需要審查", "REJECT": "不適合", "NEEDS_CHOICE": "需要選擇檔案", "ALREADY_INSTALLED": "已存在", "UPDATE_AVAILABLE": "有更新，請用 update", "UNSUPPORTED_SOURCE": "不支援來源"}
CONTENT_EXTENSIONS = (".esp", ".esm", ".esl", ".dll", ".bsa")
CONTENT_NAMES = ("ModuleConfig.xml", "moduleconfig.xml", "MODULECONFIG.XML")
BASE_DLC = frozenset(("dawnguard", "dragonborn", "hearthfire", "hearthfires"))
ENTRY_FIELDS = frozenset(("name", "kind", "modid", "fileid", "version", "file_name", "file_version", "plugins", "light", "category", "requires", "patch_for", "cht", "runtime_evidence", "why", "sources", "archive", "tier", "repo", "tag", "sha256", "url"))
def parse_url(value):
    orig = str(value).strip()
    if not orig.startswith("https://") or any(c.isspace() or c in ('"', "'", "\\") or ord(c) < 32 for c in orig) or orig.startswith("-"):
        return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid URL argument"}
    try:
        url = urllib.parse.urlsplit(orig)
        host = (url.hostname or "").lower()
        if url.scheme != "https" or url.username or url.password or url.port not in (None, 443) or url.fragment:
            return {"verdict": "UNSUPPORTED_SOURCE", "reason": "HTTPS canonical URL required"}
    except ValueError: return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid URL"}
    if host in ("nexusmods.com", "www.nexusmods.com"):
        m = NEXUS_PATH.fullmatch(url.path)
        if not m: return {"verdict": "UNSUPPORTED_SOURCE", "reason": "Nexus path must be /<game>/mods/<id>"}
        if m.group(1).lower() != "skyrimspecialedition": return {"verdict": "REJECT", "reason": "not Special Edition"}
        q = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if len(q.get("file_id", [])) > 1: return {"verdict": "UNSUPPORTED_SOURCE", "reason": "repeated file_id not allowed"}
        fid = (q.get("file_id") or [None])[0]
        if fid is not None and not (fid.isdecimal() and int(fid) > 0): return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid file_id"}
        return {"kind": "nexus", "modid": int(m.group(2)), "fileid": int(fid) if fid is not None else None, "canonical": f"https://www.nexusmods.com/skyrimspecialedition/mods/{m.group(2)}"}
    if host == "github.com" and not url.query:
        m = GITHUB_PATH.fullmatch(url.path)
        if m:
            owner, repository = m.group(1), m.group(2).removesuffix(".git")
            repo, tag = f"{owner}/{repository}", urllib.parse.unquote(m.group(3)) if m.group(3) else None
            if any(p.startswith(".") or p.endswith(".") or p in (".", "..") for p in (owner, repository) if p) or (tag and (tag.startswith(".") or tag.endswith("."))):
                return {"verdict": "UNSUPPORTED_SOURCE", "reason": "noncanonical GitHub owner/repository/tag"}
            if tag and not re.fullmatch(r"[a-zA-Z0-9._+-]+", tag): return {"verdict": "UNSUPPORTED_SOURCE", "reason": "invalid release tag"}
            return {"kind": "github", "repo": repo, "tag": tag, "canonical": f"https://github.com/{repo}" + (f"/releases/tag/{tag}" if tag else "")}
    return {"verdict": "UNSUPPORTED_SOURCE", "reason": "only Skyrim SE Nexus and GitHub supported"}
def choose_file(files, selected=None):
    files = [r for r in files if isinstance(r, dict) and type(r.get("fileId")) is int and r["fileId"] > 0]
    if selected is not None:
        found = next((f for f in files if f["fileId"] == selected), None)
        return found, [] if found else [f"file ID {selected} is not available"]
    main = [f for f in files if str(f.get("category", f.get("categoryId", ""))).upper() in MAIN]
    if len(main) == 1: return main[0], []
    if not main: return None, ["no unique MAIN file; choose --file-id"]
    def score(item):
        lbl = " ".join(str(item.get(k) or "") for k in ("name", "description", "version"))
        return (3 if OK_RUNTIME.search(lbl) else 0) - (5 if BAD_RUNTIME.search(lbl) else 0)
    ranks = sorted(main, key=score, reverse=True)
    if score(ranks[0]) > 0 and score(ranks[0]) > score(ranks[1]): return ranks[0], []
    return None, ["ambiguous MAIN files: " + ", ".join(f"{f['fileId']} ({f.get('name', '')})" for f in main[:12])]
def manifest_paths(paths):
    if not paths: return {"known": False, "plugins": [], "dlls": [], "bsa": [], "scripts": [], "fomod": False}
    found = [n.replace("\\", "/") for i in paths if isinstance((n := (i.get("filePath") or i.get("fileName") or i.get("path") if isinstance(i, dict) else i)), str) and n]
    return {"known": True, "plugins": sorted({Path(p).name for p in found if Path(p).suffix.casefold() in (".esp", ".esm", ".esl")}), "dlls": sorted(p for p in found if p.lower().endswith(".dll")), "bsa": sorted(p for p in found if p.lower().endswith(".bsa")), "scripts": sorted(p for p in found if p.lower().endswith(".pex")), "fomod": any("fomod/moduleconfig.xml" in p.casefold() for p in found)}
def nexus_metadata(modid):
    import modops
    info = {"files": modops.nexus_files(modid), "name": f"Nexus {modid}", "author": "", "version": "", "updated": None, "adult": None, "description": "", "requirements": [], "translations": [], "contents": None, "metadata_complete": False}
    qvars = {"id": str(modid)}
    try:
        data = (modops.nexus_query("query($id:ID!){mod(modId:$id,gameId:1704){name author version updatedAt adultContent description}}", qvars).get("mod") or {})
        if isinstance(data, dict) and data.get("name"):
            info.update(name=data["name"], author=data.get("author") or "", version=data.get("version") or "", updated=data.get("updatedAt"), adult=data.get("adultContent"), description=data.get("description") or "", metadata_complete=True)
    except (modops.ModopsError, ValueError, TypeError, KeyError): pass
    try:
        item = (modops.nexus_query("query($id:ID!){mod(modId:$id,gameId:1704){modRequirements{nexusRequirements(count:40){nodes{modId modName url externalRequirement}}dlcRequirements{gameExpansion{name}}}}}", qvars).get("mod") or {}).get("modRequirements") or {}
        nx = item.get("nexusRequirements") or {}
        info["requirements"] = ((nx.get("nodes") or []) if isinstance(nx, dict) else []) + [{"name": (d.get("gameExpansion") or {}).get("name") or "DLC", "dlcName": (d.get("gameExpansion") or {}).get("name") or "DLC", "externalRequirement": True} for d in item.get("dlcRequirements") or [] if isinstance(d, dict)]
    except (modops.ModopsError, ValueError, TypeError, KeyError): info["requirements_unverified"] = True
    try: info["translations"] = (modops.nexus_query("query($id:ID!){mod(modId:$id,gameId:1704){translations{modId fileId name language}}}", qvars).get("mod") or {}).get("translations") or []
    except (modops.ModopsError, ValueError, TypeError, KeyError): info["translations_unverified"] = True
    return info
def nexus_file_contents(modid, fileid, *, page=80, max_pages=25):
    import modops
    base = "fileId:[{value:$file}],gameId:[{value:1704}]"
    wanted = ("filter:[{op:OR,fileExtensionExact:[" + ",".join(f'{{value:"{e}"}}' for e in CONTENT_EXTENSIONS) + "],fileNameWildcard:[" + ",".join(f'{{value:"{n}"}}' for n in CONTENT_NAMES) + "]}]")
    query = f"query($file:Int!,$offset:Int!){{all:modFileContents(filter:{{{base}}},count:1){{totalCount nodes{{modId filePath}}}} sel:modFileContents(filter:{{op:AND,{base},{wanted}}},count:{int(page)},offset:$offset){{totalCount nodes{{modId filePath}}}}}}"
    try:
        found, sample, offset = [], [], 0
        for _ in range(max_pages):
            res = modops.nexus_query(query, {"file": int(fileid), "offset": offset})
            every, chosen = res.get("all") or {}, res.get("sel") or {}
            nodes, total = chosen.get("nodes"), chosen.get("totalCount")
            if not isinstance(nodes, list) or type(total) is not int: return None
            if offset == 0:
                sample = [n for n in every.get("nodes") or [] if isinstance(n, dict)]
                if not sample or type(every.get("totalCount")) is not int: return None
            if any(not isinstance(n, dict) or str(n.get("modId")) != str(modid) for n in nodes + sample[:1]): return None
            found.extend(nodes)
            offset += len(nodes)
            if offset >= total or not nodes: return (found or sample[:1]) if offset >= total else None
    except (modops.ModopsError, KeyError, TypeError, ValueError): pass
    return None
def github_metadata(repo, tag):
    import modops
    rel = modops.request_json(f"https://api.github.com/repos/{repo}/releases/" + (f"tags/{urllib.parse.quote(tag, safe='')}" if tag else "latest"))
    return {"name": repo.split("/")[-1], "author": repo.split("/")[0], "version": rel.get("tag_name") or tag or "", "updated": rel.get("published_at"), "adult": False, "description": rel.get("body") or "", "files": [a for a in rel.get("assets") or [] if Path(a.get("name", "")).suffix.lower() in (".7z", ".zip", ".rar")], "contents": None, "metadata_complete": True}
def _existing(catalogue):
    entries = [e for e in catalogue.get("entries", []) if isinstance(e, dict)]
    return entries, {e["modid"]: e for e in entries if type(e.get("modid")) is int and e["modid"] > 0}
def _requirement_unavailable(entry, target_size):
    if entry.get("enabled") is False or entry.get("keep_disabled"): return "disabled"
    tier = entry.get("tier", 1000)
    return "above the selected size" if type(tier) is not int or tier > target_size else None
def _requirement_id(dependency):
    v = dependency.get("modId") or dependency.get("modid")
    if isinstance(v, str) and v.isdecimal() and v[0] != "0": v = int(v)
    return v if type(v) is int else None
def _provided_requirement(catalogue, rules, modid, target_size):
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    prov = table.get(str(modid)) if isinstance(table, dict) else None
    if not isinstance(prov, str) or not prov: return False, None
    if prov in ("bootstrap", "runtime"): return True, None
    match = next((e for e in _existing(catalogue)[0] if str(e.get("name", "")).casefold() == prov.casefold()), None)
    return (False, None) if match is None or _requirement_unavailable(match, target_size) else (True, match["name"])
def _provided_offsite(rules, dependency):
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    if not isinstance(table, dict) or not dependency.get("externalRequirement"): return False
    try: host = (urllib.parse.urlsplit(str(dependency.get("url") or "")).hostname or "").casefold()
    except ValueError: return False
    return bool(host) and any(isinstance(k, str) and k.startswith("host:") and v == "bootstrap" and (host == k[5:].casefold() or host.endswith("." + k[5:].casefold())) for k, v in table.items())
def _translation(info, parent):
    for tr in info.get("translations") or []:
        if not isinstance(tr, dict): continue
        lang = " ".join(str(tr.get(k) or "") for k in ("language", "name", "description"))
        mid, fid = tr.get("modId") or tr.get("modid"), tr.get("fileId") or tr.get("fileid")
        if CHINESE.search(lang) and type(mid) is int and mid > 0 and type(fid) is int and fid > 0:
            return {"name": parent["name"] + " - Traditional Chinese", "kind": "nexus", "modid": mid, "fileid": fid, "version": str(tr.get("version") or ""), "file_name": str(tr.get("name") or ""), "file_version": str(tr.get("version") or ""), "plugins": [], "light": None, "category": "Translation", "requires": [parent["name"]], "patch_for": [parent["name"]], "cht": None, "runtime_evidence": "translation metadata only", "why": "added by owner URL " + dt.date.today().isoformat(), "sources": [f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?tab=files&file_id={fid}"]}
    return None
def selection_key(row):
    fid = row.get("file_id")
    return f"{row.get('url') or ''}#{fid if type(fid) is int else 0}"
def _translation_screen(base_row, info, parent, existing, target_size):
    entry = _translation(info, parent)
    if entry is None: return None
    src = next((r for r in info.get("translations") or [] if isinstance(r, dict) and (r.get("modId") or r.get("modid")) == entry["modid"] and (r.get("fileId") or r.get("fileid")) == entry["fileid"]), {})
    fid, mid, manifest = entry["fileid"], entry["modid"], manifest_paths(src.get("contents"))
    entry["tier"] = target_size
    if manifest["known"]: entry["plugins"] = manifest["plugins"]
    row = {"url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?file_id={fid}", "verdict": "ACCEPT", "name": entry["name"], "author": src.get("author", ""), "version": entry.get("version"), "updated": src.get("updated"), "adult": src.get("adult"), "file_id": fid, "files": [{"file_id": f.get("fileId"), "name": f.get("name"), "version": f.get("version")} for f in src.get("files") or [] if isinstance(f, dict)] or [{"file_id": fid, "name": entry.get("file_name"), "version": entry.get("version")}], "reasons": [], "blocking": [], "requires_modids": [], "also_needed": [], "manifest": manifest, "entry": entry, "tier": target_size, "kind": "translation", "parent_key": selection_key(base_row)}
    if mid in existing: _reason(row, "translation Nexus mod ID already installed", "ALREADY_INSTALLED")
    ver, pver = str(src.get("version") or "").casefold(), str(parent.get("file_version") or "").casefold()
    tf, bf = str(src.get("file_name") or src.get("name") or "").casefold(), str(parent.get("file_name") or "").casefold()
    if not ((ver and pver and ver == pver) or (bf and len(bf) > 5 and bf in tf)): _reason(row, "translation version/file does not match selected parent", "REVIEW")
    if not manifest["known"]: _reason(row, "translation archive file list unverified", "REVIEW")
    if src.get("adult"): _reason(row, "translation adult metadata requires review", "REVIEW")
    return row
def _exclusive(catalogue, rules, modid, *, name="", category=""):
    groups, (entries, _), excluded = rules.get("exclusive_groups", []) if isinstance(rules, dict) else [], _existing(catalogue), re.compile(r"\b(?:patch|refit|addon|skin|integration|compat)\b", re.I)
    for item in groups:
        if not isinstance(item, dict): continue
        members, inst_names = {x for x in item.get("modids", ()) if type(x) is int}, {str(x).casefold() for x in item.get("mod_names", ())}
        matches = modid in members
        if not matches and not excluded.search(name):
            try: matches = bool(re.search(item.get("match_words") or r"(?!)", name, re.I) or re.search(item.get("category_words") or r"(?!)", str(category), re.I))
            except re.error: continue
        if not matches: continue
        present = [r.get("name") for r in entries if r.get("enabled", True) and (r.get("modid") in members or str(r.get("name", "")).casefold() in inst_names) and r.get("modid") != modid]
        if present: return item.get("group", "exclusive"), present[:5]
    return None, []
def _exclusive_hard(rules, group, modid):
    return any(isinstance(i, dict) and i.get("group") == group and i.get("hard") is True and type(modid) is int and modid in i.get("modids", ()) for i in (rules.get("exclusive_groups", []) if isinstance(rules, dict) else []))
def hard_opposite(rules, rows, modid):
    if type(modid) is not int: return None, []
    for item in rules.get("exclusive_groups", []) if isinstance(rules, dict) else []:
        sides = item.get("hard_sides") if isinstance(item, dict) else None
        if not isinstance(sides, list) or item.get("hard") is not True: continue
        own = [s for s in sides if isinstance(s, list) and modid in s]
        if not own: continue
        other = {x for s in sides if isinstance(s, list) and s is not own[0] for x in s if type(x) is int}
        names = [r.get("name") for r in rows if isinstance(r, dict) and r.get("enabled", True) and r.get("modid") in other]
        if names: return item.get("group", "exclusive"), names
    return None, []
def exclusive_conflicts(rules, rows):
    found = []
    for item in rules.get("exclusive_groups", []) if isinstance(rules, dict) else []:
        sides = item.get("hard_sides") if isinstance(item, dict) and item.get("hard") is True else None
        if not isinstance(sides, list): continue
        hit = [names for side in sides for ids in [{x for x in side if type(x) is int} if isinstance(side, list) else set()] for names in [[r.get("name") for r in rows if isinstance(r, dict) and r.get("enabled", True) and r.get("modid") in ids]] if names]
        if len(hit) >= 2: found.append((item.get("group", "exclusive"), item.get("reason", ""), [n for ns in hit for n in ns]))
    return found
def _reason(row, message, verdict=None):
    blocking = row.setdefault("blocking", [])
    if message.startswith(("required Nexus mod", "requirement recursion", "off-site or DLC requirement", "requirements metadata unavailable", "plugin count unknown")) and message not in blocking:
        blocking.append(message)
    if message not in row["reasons"]:
        if len(row["reasons"]) < 5: row["reasons"].append(message)
        elif verdict in ("REJECT", "UNSUPPORTED_SOURCE", "NEEDS_CHOICE"): row["reasons"][-1] = message
    order = {"ACCEPT": 0, "REVIEW": 1, "NEEDS_CHOICE": 2, "UPDATE_AVAILABLE": 3, "ALREADY_INSTALLED": 3, "REJECT": 4, "UNSUPPORTED_SOURCE": 4}
    if verdict and order[verdict] >= order[row["verdict"]]: row["verdict"] = verdict
    return row
def _row_from_source(parsed, info, chosen, manifest):
    from modops_sort import entry_category
    name, ver = str(info.get("name") or parsed.get("repo") or ""), str(chosen.get("version") or info.get("version") or "")
    name = name if not ver or ver in name else f"{name} {ver}"
    plugs = manifest["plugins"]
    row = {"name": name, "kind": parsed["kind"], "version": ver, "file_name": str(chosen.get("name") or ""), "file_version": ver, "plugins": plugs, "light": (True if plugs and all(p.casefold().endswith(".esl") for p in plugs) else False if plugs else None), "category": entry_category({"name": name}), "requires": [], "cht": None, "runtime_evidence": "metadata only; installed headers unverified", "why": "added by owner URL " + dt.date.today().isoformat(), "sources": [parsed["canonical"]], "archive": ""}
    if parsed["kind"] == "nexus":
        row.update(modid=parsed["modid"], fileid=chosen["fileId"])
        row["sources"].append(f"{parsed['canonical']}?tab=files&file_id={chosen['fileId']}")
    else:
        dig = str(chosen.get("digest") or "")
        row.update(repo=parsed["repo"], tag=ver, sha256=dig[7:].lower() if re.fullmatch(r"sha256:[a-fA-F0-9]{64}", dig) else "", archive=str(chosen.get("name") or ""), url=str(chosen.get("browser_download_url") or ""))
    return row
def _check_dll_runtime(result, evidence, is_github=False):
    good, bad = bool(OK_RUNTIME.search(evidence)), bool(BAD_RUNTIME.search(evidence))
    if good and bad: _reason(result, "GitHub DLL asset has mixed old/current runtime" if is_github else "selected DLL file mixes old and current runtime", "REVIEW")
    elif bad: _reason(result, "DLL legacy/VR-only" if is_github else "SKSE DLL supports only legacy or VR runtime", "REJECT")
    elif not good: _reason(result, "DLL runtime unverified" if is_github else "DLL runtime not proven; header gate after download", "REVIEW")
def screen_one(url, catalogue, *, nexus=nexus_metadata, github=github_metadata, rules=None, file_id=None, ctx=None, depth=0, visited=None, cache=None, additional_file=False):
    import modops
    from modops_size import selected_size, tier_budget_table
    parsed, cache, target_size = parse_url(url), {} if cache is None else cache, selected_size(ctx, catalogue)
    result = {"url": url, "verdict": "ACCEPT", "tier": target_size, "name": "", "author": "", "version": "", "updated": None, "adult": None, "file_id": None, "files": [], "reasons": [], "blocking": [], "requires_modids": [], "also_needed": [], "manifest": None, "translation": None, "entry": None}
    if "verdict" in parsed: return _reason(result, parsed["reason"], parsed["verdict"])
    entries, ids = _existing(catalogue)
    if parsed["kind"] == "nexus":
        modid, visited = parsed["modid"], set() if visited is None else set(visited)
        if modid in visited: return _reason(result, "cyclic requirement", "REVIEW")
        visited.add(modid)
        try:
            if ("nexus", modid) not in cache: cache[("nexus", modid)] = nexus(modid)
            info = cache[("nexus", modid)]
        except (modops.ModopsError, OSError, ValueError) as exc: return _reason(result, "Nexus metadata unavailable: " + type(exc).__name__, "REVIEW")
        result.update(name=str(info.get("name") or f"Nexus {modid}"), author=info.get("author"), version=info.get("version"), updated=info.get("updated"), adult=info.get("adult"))
        files = info.get("files") or []
        result["files"] = [{"file_id": f.get("fileId"), "name": f.get("name"), "category": f.get("category"), "version": f.get("version"), "description": f.get("description")} for f in files if isinstance(f, dict)]
        chosen, notes = choose_file(files, file_id if file_id is not None else parsed["fileid"])
        if chosen is None: return _reason(result, notes[0] if notes else "file choice required", "NEEDS_CHOICE")
        result["file_id"] = chosen["fileId"]
        idx = (info.get("contents_by_file") or {}).get(chosen["fileId"], info.get("contents"))
        if idx is None and nexus is nexus_metadata: idx = nexus_file_contents(modid, chosen["fileId"])
        manifest = manifest_paths(idx)
        result["manifest"], result["entry"] = manifest, _row_from_source(parsed, info, chosen, manifest)
        result["entry"]["tier"] = target_size
        if chosen.get("light_flag") is True: result["entry"]["light"] = True
        if not info.get("metadata_complete", False): _reason(result, "mod name, author or metadata not fully verified", "REVIEW")
        if info.get("requirements_unverified"): _reason(result, "requirements metadata unavailable; cannot prove masters", "REVIEW")
        if not manifest["known"]: _reason(result, "archive contents unverified; inspect after owner download", "REVIEW")
        if info.get("adult") is True: _reason(result, "adult content requires review", "REVIEW")
        if manifest["fomod"] and not (rules.get("fomod_choices", {}) if isinstance(rules, dict) else {}).get(f"{modid}:{chosen['fileId']}"):
            _reason(result, "FOMOD choices need pinned options before install", "REVIEW")
        if manifest["dlls"]: _check_dll_runtime(result, " ".join(str(chosen.get(k) or "") for k in ("name", "description", "version")))
        already = ids.get(modid)
        if additional_file and already is not None:
            if any(e.get("modid") == modid and e.get("fileid") == chosen["fileId"] for e in entries): return _reason(result, "this Nexus file is already in the catalogue", "ALREADY_INSTALLED")
            already = None
            _reason(result, "additional file of an installed mod", None)
        if additional_file:
            flbl, taken, nm = str(chosen.get("name") or chosen["fileId"]), {str(e.get("name", "")).casefold() for e in entries}, result["entry"]["name"]
            if flbl.casefold() not in nm.casefold(): nm = f"{result['name']} - {flbl} {chosen.get('version') or ''}".strip()
            result["entry"]["name"] = f"{nm} (file {chosen['fileId']})" if nm.casefold() in taken else nm
        if already is not None:
            verdict = "UPDATE_AVAILABLE" if type(already.get("fileid")) is int and already["fileid"] < chosen["fileId"] else "ALREADY_INSTALLED"
            return _reason(result, "mod already installed; use update" if verdict == "UPDATE_AVAILABLE" else "Nexus mod ID already in catalogue", verdict)
        group, prior = (None, []) if additional_file else _exclusive(catalogue, rules, modid, name=result["name"], category=info.get("category") or info.get("categories") or "")
        if prior: _reason(result, f"exclusive {group}: replaces {', '.join(prior)}", "REJECT" if _exclusive_hard(rules, group, modid) else "REVIEW")
        opp_grp, opp = hard_opposite(rules, entries, modid)
        if opp: _reason(result, f"exclusive {opp_grp}: incompatible with {', '.join(opp[:5])}", "REJECT")
        existing_plugins = {p.casefold() for e in entries for p in e.get("plugins", []) if isinstance(p, str)}
        collision = [p for p in manifest["plugins"] if p.casefold() in existing_plugins]
        if collision: _reason(result, "duplicate plugin " + ", ".join(collision[:4]), "REJECT")
        for dep in info.get("requirements") or []:
            if not isinstance(dep, dict): continue
            depid = _requirement_id(dep)
            if type(depid) is int and depid > 0 and depid not in result["requires_modids"]: result["requires_modids"].append(depid)
            if type(depid) is int and depid > 0 and not dep.get("externalRequirement"):
                provided, provider = _provided_requirement(catalogue, rules, depid, target_size)
                if provided:
                    if provider: result["entry"]["requires"].append(provider)
                elif depid in ids:
                    unavail = _requirement_unavailable(ids[depid], target_size)
                    if unavail: _reason(result, f"required Nexus mod {depid} is in the catalogue but {unavail}", "REVIEW")
                    else: result["entry"]["requires"].append(ids[depid]["name"])
                elif depth >= 2:
                    result["also_needed"].append({"modid": depid, "verdict": "REVIEW"})
                    _reason(result, "requirement recursion >2 needs review", "REVIEW")
                else:
                    sub = screen_one(f"https://www.nexusmods.com/skyrimspecialedition/mods/{depid}", catalogue, nexus=nexus, github=github, rules=rules, ctx=ctx, depth=depth + 1, visited=visited, cache=cache)
                    result["also_needed"].append(sub)
                    if sub["verdict"] == "ACCEPT" and sub["entry"]: result["entry"]["requires"].append(sub["entry"]["name"])
                    else: _reason(result, f"required Nexus mod {depid} not accepted", "REVIEW")
            elif str(dep.get("dlcName") or "").casefold() in BASE_DLC or _provided_offsite(rules, dep): continue
            else:
                result["also_needed"].append({"name": dep.get("name", "external/DLC"), "verdict": "REVIEW"})
                _reason(result, "off-site or DLC requirement", "REVIEW")
        result["translation_row"] = None if additional_file else _translation_screen(result, info, result["entry"], ids, target_size)
        result["translation"] = result["translation_row"]["entry"] if result["translation_row"] else None
        if result["translation"] is None: _reason(result, "CHT by fill pipeline; translation unverified", None)
    else:
        try: info = github(parsed["repo"], parsed.get("tag"))
        except (modops.ModopsError, OSError, ValueError) as exc: return _reason(result, "GitHub metadata unavailable: " + type(exc).__name__, "REVIEW")
        result.update(name=str(info.get("name") or parsed["repo"]), author=info.get("author"), version=info.get("version"), updated=info.get("updated"), adult=info.get("adult"))
        if any(e.get("repo", "").casefold() == parsed["repo"].casefold() for e in entries): return _reason(result, "GitHub repository already installed", "ALREADY_INSTALLED")
        files = [f for f in info.get("files") or [] if isinstance(f, dict) and Path(f.get("name", "")).suffix.lower() in (".zip", ".7z", ".rar")]
        result["files"] = [{"name": f.get("name"), "digest": f.get("digest")} for f in files]
        if len(files) != 1: return _reason(result, "GitHub release needs one unambiguous archive", "NEEDS_CHOICE")
        chosen, manifest = files[0], manifest_paths(info.get("contents"))
        result["manifest"], result["entry"] = manifest, _row_from_source(parsed, info, chosen, manifest)
        result["entry"]["tier"] = target_size
        if not result["entry"].get("sha256"): _reason(result, "publisher SHA256 missing; cannot be added until the release publishes a SHA256", "REVIEW")
        if not manifest["known"]: _reason(result, "archive contents unverified", "REVIEW")
        if manifest["dlls"]: _check_dll_runtime(result, " ".join(str(chosen.get(k) or "") for k in ("name", "version")) + " " + str(info.get("version") or ""), is_github=True)
    if result["entry"] and result["verdict"] in ("ACCEPT", "REVIEW"):
        known_m = (result.get("manifest") or {}).get("known")
        if not known_m: _reason(result, "plugin count unknown; budget assumes 1 full", "REVIEW")
        table = tier_budget_table({**catalogue, "entries": list(catalogue.get("entries", ())) + [result["entry"]]}, ctx=ctx, max_size=target_size)
        overflow, assumed = next((r for r in table if r["over"]), None), 0 if known_m else 1
        if overflow is None and table and table[-1]["full"] + assumed > table[-1]["full_limit"]: overflow = {**table[-1], "full": table[-1]["full"] + assumed}
        if overflow:
            _reason(result, f"capacity exceeded at selected size {target_size}: full {overflow['full']}/{overflow['full_limit']}, light {overflow['light']}/{overflow['light_limit']}; no higher tier can bypass fixed plugin limits; verify installed headers or select an ESL/pluginless variant", "REJECT")
    return result
def screen_urls(urls, catalogue, **kwargs):
    import modops
    from modops_size import selected_size, tier_budget_table
    cache, seen, results = {}, set(), []
    for url in urls:
        row = screen_one(url, catalogue, cache=cache, **kwargs)
        entry = row.get("entry")
        if entry and entry.get("kind") == "nexus":
            ident, parsed = ("nexus", entry.get("modid"), entry.get("fileid")), parse_url(url)
            if "verdict" not in parsed: row["url"] = parsed["canonical"]
        elif entry and entry.get("kind") == "github": ident = ("github", str(entry.get("repo", "")).casefold(), str(entry.get("archive", "")).casefold())
        else: ident = ("url", url)
        if ident not in seen:
            seen.add(ident)
            results.append(row)
    ctx = kwargs.get("ctx")
    if ctx is not None:
        rows = [r for r in screened_rows(results) if r.get("entry") and r.get("verdict") in ("ACCEPT", "REVIEW")]
        if rows:
            try:
                planned, _, _, _ = modops.grow_plan(catalogue, {"entries": [dict(r["entry"]) for r in rows]}, ctx=ctx)
                table, unk = tier_budget_table(planned, ctx=ctx, max_size=selected_size(ctx, catalogue)), sum(not (r.get("manifest") or {}).get("known", False) for r in rows)
                if table and table[-1]["full"] + unk > table[-1]["full_limit"]: raise modops.ModopsError(f"unknown archive plugin budget exceeded for {unk} unverified candidates")
            except modops.ModopsError as exc:
                detail = str(exc)
                affected = [r for r in rows if str(r["entry"].get("name", "")).casefold() in detail.casefold() or re.search(r"(?<!\d)" + re.escape(str(r["entry"].get("modid"))) + r"(?!\d)", detail)]
                if not affected: raise modops.ModopsError("batch validation could not identify a failing candidate: " + detail[:180]) from exc
                verdict = "REJECT" if "budget exceeded" in detail else "REVIEW"
                for r in affected: _reason(r, "batch grow validation: " + detail[:180], verdict)
    return results
def screened_rows(results):
    seen, out = set(), []
    def walk(row, parent=None):
        for dep in row.get("also_needed") or ():
            if isinstance(dep, dict):
                if dep.get("entry") and dep.get("url"): walk(dep, parent=selection_key(row))
                else: out.append({"kind": "external_requirement", "name": dep.get("name", "Unverified requirement"), "url": "", "verdict": "REVIEW", "reasons": ["dependency requires manual verification"], "entry": None, "file_id": None, "selection_key": None})
        entry = row.get("entry")
        if entry is not None and row.get("url"):
            key = selection_key(row)
            if key not in seen:
                seen.add(key)
                row["selection_key"], row["kind"], row["tier"] = key, row.get("kind") or "mod", entry.get("tier", row.get("tier"))
                if parent: row["parent_key"] = parent
                out.append(row)
        elif row.get("url"): out.append({**row, "kind": "mod", "selection_key": None})
        if isinstance(row.get("translation_row"), dict): walk(row["translation_row"], parent=selection_key(row))
    for res in results: walk(res)
    return out
def _all_candidates(rows):
    done, out = set(), []
    def visit(row):
        for item in row.get("also_needed", []):
            if isinstance(item, dict) and item.get("entry"): visit(item)
        name = ((row.get("entry") or {}).get("name") or "").casefold()
        if name and name not in done:
            done.add(name)
            out.append(row)
    for res in rows: visit(res)
    return out
def pending_nexus_click_entries(page):
    page = Path(page)
    if not page.is_file(): return []
    markup, entries = page.read_text(encoding="utf-8-sig"), []
    for link, title, status in re.findall(r'<li><a href="([^"]+)"[^>]*>(.*?)</a>(.*?)</li>', markup, flags=re.I | re.S):
        if "click Files / Slow Download" not in html.unescape(status): continue
        parsed = urllib.parse.urlsplit(html.unescape(link))
        match, fid = NEXUS_PATH.fullmatch(parsed.path), urllib.parse.parse_qs(parsed.query).get("file_id", [])
        if parsed.hostname not in ("www.nexusmods.com", "nexusmods.com") or not match or match.group(1).casefold() != "skyrimspecialedition" or len(fid) != 1 or not fid[0].isdecimal():
            raise ValueError("previous Nexus click page contains an unverified link")
        name = html.unescape(re.sub(r"<[^>]*>", "", title)).split(" (", 1)[0]
        entries.append({"name": name or "Pending Nexus file", "kind": "nexus", "modid": int(match.group(2)), "fileid": int(fid[0]), "archive": ""})
    required_markup = re.sub(r'<li\s+data-group="(?:4k|compat)"[^>]*>.*?</li>', "", markup, flags=re.I | re.S)
    if "click Files / Slow Download" in required_markup and not entries: raise ValueError("existing pending Nexus click page could not be preserved")
    return entries
def _screened_sha256(rows): return sha256_bytes(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))
def _selected_entry(row):
    import modops
    src = row.get("entry")
    if not isinstance(src, dict): raise modops.ModopsError("selected candidate has no entry")
    entry, parsed = {k: v for k, v in src.items() if k in ENTRY_FIELDS}, parse_url(row.get("url"))
    if "verdict" in parsed or parsed["kind"] != entry.get("kind"): raise modops.ModopsError("report source identity is inconsistent")
    if parsed["kind"] == "nexus":
        mid, fid = entry.get("modid"), entry.get("fileid")
        if type(mid) is not int or type(fid) is not int or mid != parsed["modid"] or fid <= 0: raise modops.ModopsError("Nexus report file ID/source identity changed")
        if type(row.get("file_id")) is int and row["file_id"] != fid: raise modops.ModopsError("report file ID changed since screening")
        can = parsed["canonical"]
        expected = [f"{can}?tab=files&file_id={fid}"] if row.get("kind") == "translation" else [can, f"{can}?tab=files&file_id={fid}"]
        if src.get("sources") != expected: raise modops.ModopsError("Nexus report sources changed since screening")
        entry["sources"] = expected
    elif parsed["kind"] == "github":
        repo = str(entry.get("repo") or "")
        if repo.casefold() != parsed["repo"].casefold(): raise modops.ModopsError("GitHub report repository changed")
        if src.get("sources") != [parsed["canonical"]]: raise modops.ModopsError("GitHub report sources changed since screening")
        asset, tag, archive = str(src.get("url") or ""), src.get("tag"), src.get("archive")
        if not isinstance(tag, str) or not tag or not isinstance(archive, str) or not archive or archive in (".", "..") or "/" in archive or "\\" in archive:
            raise modops.ModopsError("GitHub archive tag/asset unverified")
        expected_url = f"https://github.com/{repo}/releases/download/{urllib.parse.quote(tag, safe='')}/{urllib.parse.quote(archive, safe='')}"
        if asset != expected_url or not re.fullmatch(r"[a-f0-9]{64}", str(src.get("sha256") or "")): raise modops.ModopsError("GitHub archive host/repo/hash unverified")
        entry["sources"] = [parsed["canonical"]]
    else: raise modops.ModopsError("unsupported selected provider")
    if not isinstance(entry.get("plugins"), list) or any(not isinstance(v, str) for v in entry["plugins"]) or not isinstance(entry.get("name"), str) or not isinstance(entry.get("requires", []), list):
        raise modops.ModopsError("invalid selected candidate record fields")
    return entry
def _verify_offline_selection(row):
    import modops
    entry, manifest = row["entry"], row.get("manifest")
    if not isinstance(manifest, dict): raise modops.ModopsError("selected report has no archive evidence")
    plugins = manifest.get("plugins")
    if not isinstance(plugins, list) or any(not isinstance(n, str) for n in plugins): raise modops.ModopsError("selected archive plugin evidence invalid")
    if manifest.get("known") and sorted(p.casefold() for p in plugins) != sorted(p.casefold() for p in entry.get("plugins", ())):
        raise modops.ModopsError("selected plugin list differs from archive evidence")
    if not manifest.get("known") and entry.get("plugins"): raise modops.ModopsError("unverified archive has invented plugin list")
    if manifest.get("dlls"):
        if entry.get("kind") == "nexus":
            files = [f for f in row.get("files", ()) if isinstance(f, dict) and f.get("file_id") == row.get("file_id")]
            if len(files) != 1: raise modops.ModopsError("selected DLL file evidence missing")
            ev = " ".join(str(files[0].get(k) or "") for k in ("name", "description", "version"))
        else: ev = " ".join(str(entry.get(k) or "") for k in ("file_name", "file_version", "version"))
        if BAD_RUNTIME.search(ev) and not OK_RUNTIME.search(ev): raise modops.ModopsError("legacy-only DLL evidence is REJECT")
def apply_selected(ctx, catalogue, results, *, include_review=False, selected_keys=None, allow_missing_requirements=()):
    import modops
    from modops_size import selected_size, tier_budget_table
    target_size = selected_size(ctx, catalogue)
    if selected_keys is not None:
        sel = list(selected_keys)
        if not sel or len(set(sel)) != len(sel): raise modops.ModopsError("add requires unique explicitly selected report rows")
        selected_set = set(sel)
    else: selected_set = {selection_key(r) for r in results if r.get("entry") and r.get("verdict") == "ACCEPT" and r.get("url")}
    visible = screened_rows(results)
    if selected_set - {r["selection_key"] for r in visible if r.get("entry") and r.get("selection_key")}: raise modops.ModopsError("selected report row/file ID no longer exists")
    chosen = []
    for row in visible:
        key = row.get("selection_key")
        if not key or key not in selected_set: continue
        if row["verdict"] not in ("ACCEPT", "REVIEW"): raise modops.ModopsError("selected row was not eligible: " + key)
        if row["verdict"] == "REVIEW" and not include_review: raise modops.ModopsError("REVIEW row requires explicit --include-review: " + key)
        if type(row.get("file_id")) is int and row["entry"].get("fileid") != row["file_id"]: raise modops.ModopsError("selected report file ID differs from candidate")
        if row["entry"].get("tier", target_size) != target_size: raise modops.ModopsError(f"selected mod requires size {row['entry'].get('tier', target_size)}, current size {target_size}")
        _verify_offline_selection(row)
        chosen.append(row)
    if len(chosen) != len(selected_set): raise modops.ModopsError("selected report rows were not unique")
    new_entries = [_selected_entry(row) for row in chosen]
    if not new_entries: return {"applied": [], "backup": None, "manual_page": None, "size": target_size}
    cat_entries = [e for e in catalogue.get("entries", ()) if isinstance(e, dict)]
    known, planned = {e.get("name", "").casefold() for e in cat_entries}, {e["name"].casefold() for e in new_entries}
    sel_ids = {r["entry"].get("modid") for r in chosen if type(r["entry"].get("modid")) is int}
    inst_ids = {e["modid"] for e in cat_entries if type(e.get("modid")) is int and e["modid"] > 0 and _requirement_unavailable(e, target_size) is None}
    rules = getattr(ctx, "rules", {}) or {}
    table = rules.get("provided_requirements", {}) if isinstance(rules, dict) else {}
    inst_ids |= {int(k) for k in (table if isinstance(table, dict) else {}) if str(k).isdecimal() and _provided_requirement(catalogue, rules, int(k), target_size)[0]}
    waivers = set(allow_missing_requirements)
    for row, entry in zip(chosen, new_entries):
        missing = [m for m in row.get("requires_modids", ()) if m not in sel_ids | inst_ids | waivers]
        if missing: raise modops.ModopsError(f"required Nexus dependency modid {missing} not ticked or enabled at the selected size for {row['entry']['name']}; --include-review does not waive requirements")
        unk_meta = any("requirements metadata unavailable" in str(r) for r in (row.get("blocking") or []) + (row.get("reasons") or []))
        if unk_meta and row["entry"].get("modid") not in waivers:
            raise modops.ModopsError(f"requirements metadata unavailable for {row['entry']['name']}; --allow-missing-requirement MODID must name this parent")
        waived = sorted({m for m in row.get("requires_modids", ()) if type(m) is int and m in waivers and m not in sel_ids | inst_ids})
        notes = [f"owner waived requirement {m}" for m in waived] + (["owner waived unknown requirements"] if unk_meta and row["entry"].get("modid") in waivers else [])
        if notes: entry["why"] = "; ".join(([str(entry.get("why") or "").strip()] if str(entry.get("why") or "").strip() else []) + notes)
        if any(str(q).casefold() not in known | planned for q in entry.get("requires", ())): raise modops.ModopsError("required dependency was not ticked: " + entry["name"])
        if any(str(q).casefold() not in known | planned for q in entry.get("patch_for", ())): raise modops.ModopsError("translation parent was not ticked: " + entry["name"])
        entry["tier"] = target_size
    existing_ids = {e["modid"] for e in cat_entries if type(e.get("modid")) is int and e["modid"] > 0}
    inst_plugins = {str(p).casefold() for o in cat_entries for p in o.get("plugins", ()) if isinstance(p, str)}
    staged_ids, staged_pairs = set(), set()
    for entry in new_entries:
        mid = entry.get("modid")
        if type(mid) is int and mid > 0:
            pair = (mid, entry.get("fileid"))
            if (mid in existing_ids or mid in staged_ids) and (not entry.get("patch_for") or pair in staged_pairs or any((o.get("modid"), o.get("fileid")) == pair for o in cat_entries)):
                raise modops.ModopsError("duplicate or already installed Nexus modid")
            staged_pairs.add(pair)
            staged_ids.add(mid)
        cur_p = {str(n).casefold() for n in entry.get("plugins", ())}
        if cur_p & inst_plugins: raise modops.ModopsError("duplicate plugin filename already installed")
        inst_plugins.update(cur_p)
    try: updated, additions, _, _ = modops.grow_plan(catalogue, {"entries": new_entries}, ctx=ctx)
    except modops.ModopsError as exc: raise modops.ModopsError(f"add at size {target_size} failed its fixed budget/dependency gate: {exc}") from exc
    btable, unk_cnt = tier_budget_table(updated, ctx=ctx, max_size=target_size), sum(not (r.get("manifest") or {}).get("known", False) for r in chosen)
    if btable and (btable[-1]["full"] + unk_cnt > btable[-1]["full_limit"] or btable[-1]["light"] > btable[-1]["light_limit"]):
        raise modops.ModopsError(f"add selected size {target_size} exceeds fixed plugin budget: full {btable[-1]['full'] + unk_cnt}/{btable[-1]['full_limit']} (including {unk_cnt} assumed unknown-manifest full slots)")
    needs_size = max((int(e.get("tier", target_size)) for e in additions), default=target_size)
    if needs_size > target_size: raise modops.ModopsError(f"selected mods require size {needs_size}; current size {target_size}")
    original, page = Path(ctx.catalogue), ctx.downloads / "modops-nexus-click.html"
    backup = original.with_name(f"{original.name}.backup-{modops.now()}-{os.urandom(3).hex()}")
    try: pending = pending_nexus_click_entries(page)
    except (OSError, ValueError) as exc: raise modops.ModopsError("cannot safely merge existing owner-click page") from exc
    shutil.copy2(original, backup)
    old_page, nexus = page.read_bytes() if page.is_file() else None, [e for e in additions if e.get("kind") == "nexus"]
    try:
        modops.write_catalogue(original, updated)
        if nexus or pending:
            import modops_owner_click as owner_click
            owner_click.write_page_with_state(ctx, pending + nexus)
    except BaseException:
        shutil.copy2(backup, original)
        if old_page is not None: modops.atomic_replace_bytes(page, old_page)
        elif page.is_file(): page.unlink()
        raise
    return {"applied": [e["name"] for e in additions], "backup": str(backup), "manual_page": str(page) if pending or nexus else None, "size": target_size}
def apply_from_report(ctx, catalogue, report_path, selected, *, include_review=False, allow_missing_requirements=(), report_sha256=None):
    import modops
    from modops_size import selected_size
    path = Path(report_path).resolve()
    if path != (Path(ctx.profile_dir) / "modops-add-report.json").resolve() or not path.is_file(): raise modops.ModopsError("--from-report must be this profile's review report")
    if not isinstance(report_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", report_sha256): raise modops.ModopsError("--apply requires the reviewed --report-sha256")
    data = modops.load_json(path)
    if data.get("schema") != "modops.add-report.v1" or data.get("catalogue_sha256") != hash_file(ctx.catalogue):
        raise modops.ModopsError("catalogue changed since screening; recheck URLs")
    if data.get("size") != selected_size(ctx, catalogue): raise modops.ModopsError("selected profile size changed since screening")
    screened = data.get("screened", ())
    if not isinstance(screened, list): raise modops.ModopsError("invalid screened report rows")
    for row in screened:
        if not isinstance(row, dict) or not row.get("selection_key"): continue
        if row["selection_key"] != selection_key(row): raise modops.ModopsError("report URL/file ID identity changed")
        entry = row.get("entry")
        if isinstance(entry, dict):
            if type(row.get("file_id")) is int and entry.get("fileid") != row["file_id"]: raise modops.ModopsError("report file ID changed since screening")
            parsed = parse_url(row.get("url"))
            if ("verdict" in parsed or parsed["kind"] != entry.get("kind") or (parsed["kind"] == "nexus" and parsed["modid"] != entry.get("modid")) or (parsed["kind"] == "github" and parsed["repo"] != entry.get("repo"))):
                raise modops.ModopsError("report source identity is inconsistent")
    actual = _screened_sha256(screened)
    if data.get("screened_sha256") != actual or report_sha256 != actual: raise modops.ModopsError("reviewed report SHA256 changed since Check")
    return apply_selected(ctx, catalogue, screened, include_review=include_review, selected_keys=selected, allow_missing_requirements=allow_missing_requirements)
def translated_reason(reason):
    hints = (("archive contents unverified", "封存檔內容尚未驗證，下載後須檢查"), ("CHT by fill pipeline", "尚無已驗證繁中翻譯，由 CHT 流程處理"), ("Nexus mod ID already", "此 Nexus 模組已在清單中"), ("mod already installed", "模組已存在，更新請使用 update"), ("duplicate plugin", "發現重複外掛"), ("capacity exceeded", "外掛容量超出固定上限"), ("SKSE DLL", "SKSE DLL 版本證據不足或不支援"), ("DLL runtime", "DLL 執行環境尚未驗證"), ("exclusive ", "與已安裝互斥模組衝突"), ("required Nexus mod", "相依 Nexus 模組尚未核可"), ("off-site or DLC", "外部或 DLC 相依需要審查"), ("metadata unavailable", "無法取得公開中繼資料"))
    return next((f"{zh}（{reason}）" for en, zh in hints if en.casefold() in reason.casefold()), reason)
def make_report(ctx, results, *, applied=None, lang="en"):
    import modops
    from modops_size import selected_size
    visible = screened_rows(results)
    doc = {"schema": "modops.add-report.v1", "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "profile": ctx.profile, "size": selected_size(ctx, modops.load_json(ctx.catalogue)), "catalogue_sha256": hash_file(ctx.catalogue), "screened": [{**r, "candidate": r.get("entry")} for r in visible], "applied": [] if applied is None else applied["applied"], "backup": None if applied is None else applied.get("backup"), "manual_page": None if applied is None else applied.get("manual_page")}
    doc["screened_sha256"] = _screened_sha256(doc["screened"])
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    modops.write_json(ctx.profile_dir / "modops-add-report.json", doc)
    for idx, row in enumerate(visible, 1):
        v = row["verdict"]
        print(f"[add] {idx}: {row.get('name') or row.get('url')}: {ZH.get(v, v) if lang == 'zh' else v}")
        for r in row.get("reasons", [])[:5]: print("[add]   " + (translated_reason(r) if lang == "zh" else r))
        if row.get("file_id"): print(f"[add]   file ID {row['file_id']}; tier {row.get('tier', '?')}")
    print(f"[add] screened SHA256: {doc['screened_sha256']}")
    return doc
def run_add(args):
    import modops
    from modops_size import SMOKE, selected_size
    ctx = modops.Context(args)
    catalogue = modops.load_json(ctx.catalogue)
    if selected_size(ctx, catalogue) == SMOKE: raise modops.ModopsError("the smoke tier is fixed; select a normal size before adding mods")
    urls = list(getattr(args, "urls", ()) or ())
    if args.apply and any(str(u).startswith("-") for u in urls): raise modops.ModopsError("cannot use option-like positional URLs with --apply")
    if args.file_id is not None and len(urls) != 1: raise modops.ModopsError("--file-id requires exactly one URL")
    if args.apply:
        if not getattr(args, "report_sha256", None): raise modops.ModopsError("add --apply requires --report-sha256 from Check")
        if urls or not args.from_report or not args.select:
            raise modops.ModopsError("add --apply requires --from-report PATH and explicit --select URL#file_id; URL arguments are not accepted while applying")
        out = apply_from_report(ctx, catalogue, args.from_report, args.select, include_review=args.include_review, allow_missing_requirements=getattr(args, "allow_missing_requirement", ()), report_sha256=getattr(args, "report_sha256", None))
        modops.write_json(ctx.profile_dir / "modops-add-apply-result.json", {"schema": "modops.add-applied.v1", "applied": out["applied"], "size": out["size"], "manual_page": out["manual_page"], "source_report": str(args.from_report)})
        print(f"[add] applied {len(out['applied'])} explicit rows at size {out['size']}; run go to install")
        print("[add] Nexus website downloads require owner clicks")
        return 0
    if args.from_report or args.select or not urls: raise modops.ModopsError("screening requires one or more explicit URLs, without --from-report/--select")
    make_report(ctx, screen_urls(urls, catalogue, ctx=ctx, rules=ctx.rules, file_id=args.file_id), lang=args.lang)
    return 0
