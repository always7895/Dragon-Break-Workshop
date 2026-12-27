"""Does this mod fit the list? Screening shared by add, compatibility patches and requirements."""
import contextlib, datetime as dt, functools, json, os, re, shutil, struct, sys, tempfile, urllib.parse, zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modops_shared import (
    active_plugins_list, atomic_replace_bytes, hash_file, profile_text, read_json, read_json_or, sha256_bytes, write_profile_text,
)
MAIN = {"MAIN", "MAIN FILE", "MAIN FILES", "1"}
OK_RUNTIME = re.compile(r"(?i)(?:\b1\.7\.104\b|\b1\.6\.1170\+?\b|\bNG\b|\bAE\b|anniversary edition)")
BAD_RUNTIME = re.compile(r"(?im)(?:\b1\.5\.97\s+only\b|\bVR\s+only\b|\bSE\s+only\b|^(?!.*\b(?:steam|also|not|no|without|except)\b)(?!.*\b(?:SE|AE|NG|1\.6\.1170|1\.7\.104)\b\s*(?:[,/&+]|\band\b|\bor\b).*\bGOG\b).*\bGOG\b(?!.{0,25}\b(?:SE|AE|steam)\b))")  # a GOG-only build line
CHINESE = re.compile(r"(?i)(?:traditional chinese|chinese traditional|\bzh[-_]tw\b|\bCHT\b|繁體|繁中)")
FOREIGN = re.compile(r"(?i)\b(?:french|fran[cç]aise?|german|deutsch|russian|spanish|espa[nñ]ol|italiano?|polish|polski|portugu[eê]s|japanese|korean|czech|turkish|RU|RUS)\b|[а-яё]{3}")
def foreign(name, english=re.compile(r"(?i)\benglish\b|\bEN\b")): return bool(FOREIGN.search(str(name or "")) and not english.search(str(name)) and not CHINESE.search(str(name)))
_EN_TR = re.compile(r"(?i)(?:\benglish\s+translation\b|\btranslated\s+(?:to|into)\s+english\b|\(\s*english\s*\)|-\s*english\b)")
def foreign_page(info, *texts):  # Nexus tags a translation page "Translation"; Traditional Chinese and English translations pass
    if not any((t.get("name") if isinstance(t, dict) else t) == "Translation" for t in info.get("tags") or ()): return False
    txt = " ".join(map(str, (info.get("name"), info.get("summary"), *texts)))
    return not (CHINESE.search(txt) or (not FOREIGN.search(str(info.get("name") or "")) and _EN_TR.search(txt)))
NEXUS_PATH = re.compile(r"/([a-z0-9_-]+)/mods/([1-9][0-9]*)/?", re.I)
GITHUB_PATH = re.compile(r"/([a-zA-Z0-9_.-]+)/([a-zA-Z0-9_.-]+)(?:/releases/tag/([a-zA-Z0-9._+%-]+))?/?")
CONTENT_EXTENSIONS = (".esp", ".esm", ".esl", ".dll", ".bsa")
_CONTENT_EXTS_ALL = (*CONTENT_EXTENSIONS, *(e.upper() for e in CONTENT_EXTENSIONS))
_ACTIVE_CATS = frozenset(("OPTIONAL", "MISCELLANEOUS", "UPDATE", "2", "3", "4"))
_SEARCH_NOISE = re.compile(r"(?i)\([^)]*\)|\[[^\]]*\]|\b(?:sse|se|ae|ng|esl|espfe|fomod|pbr|[1248]k)\b")
CONTENT_NAMES = ("ModuleConfig.xml", "moduleconfig.xml", "MODULECONFIG.XML")
BASE_DLC = frozenset(("dawnguard", "dragonborn", "hearthfire", "hearthfires"))
ENTRY_FIELDS = frozenset((
    "name", "kind", "modid", "fileid", "version", "file_name", "file_version", "plugins", "light",
    "category", "requires", "patch_for", "after", "overwrites", "cht", "runtime_evidence", "why",
    "sources", "archive", "tier", "repo", "tag", "sha256", "url", "size_bytes", "exclude_files",
    "runtime_incompatible_dlls", "new_game",
))
def _error(message): return __import__("modops").ModopsError(message)
def _unsupported(reason): return {"verdict": "UNSUPPORTED_SOURCE", "reason": reason}
def _table(rules, key, empty): return rules.get(key, empty) if isinstance(rules, dict) else empty
def parse_url(value):
    orig = str(value).strip()
    if m := re.fullmatch(r"archive:([0-9a-f]{64})/([^/\\]+)", orig): return {"kind": "direct", "repo": m[1], "canonical": orig}  # a file on this PC no site knows
    if not orig.startswith("https://") or any(c.isspace() or c in ('"', "'", "\\") or ord(c) < 32 for c in orig) or orig.startswith("-"): return _unsupported("invalid URL argument")
    try:
        url = urllib.parse.urlsplit(orig)
        host = (url.hostname or "").lower()
        if url.scheme != "https" or url.username or url.password or url.port not in (None, 443) or url.fragment: return _unsupported("HTTPS canonical URL required")
    except ValueError: return _unsupported("invalid URL")
    if host in ("nexusmods.com", "www.nexusmods.com"):
        m = NEXUS_PATH.fullmatch(url.path)
        if not m: return _unsupported("Nexus path must be /<game>/mods/<id>")
        if m.group(1).lower() != "skyrimspecialedition": return {"verdict": "REJECT", "reason": "not Special Edition"}
        q = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if len(q.get("file_id", [])) > 1: return _unsupported("repeated file_id not allowed")
        fid = (q.get("file_id") or [None])[0]
        if fid is not None and not (fid.isdecimal() and int(fid) > 0): return _unsupported("invalid file_id")
        return {"kind": "nexus", "modid": int(m.group(2)), "fileid": int(fid) if fid is not None else None, "canonical": f"https://www.nexusmods.com/skyrimspecialedition/mods/{m.group(2)}"}
    if host == "github.com" and not url.query:
        m = GITHUB_PATH.fullmatch(url.path)
        if m:
            owner, repository = m.group(1), m.group(2).removesuffix(".git")
            repo, tag = f"{owner}/{repository}", urllib.parse.unquote(m.group(3)) if m.group(3) else None
            if any(p.startswith(".") or p.endswith(".") or p in (".", "..") for p in (owner, repository) if p) or (tag and (tag.startswith(".") or tag.endswith("."))):
                return _unsupported("noncanonical GitHub owner/repository/tag")
            if tag and not re.fullmatch(r"[a-zA-Z0-9._+-]+", tag): return _unsupported("invalid release tag")
            return {"kind": "github", "repo": repo, "tag": tag, "canonical": f"https://github.com/{repo}" + (f"/releases/tag/{tag}" if tag else "")}
    return _unsupported("only Skyrim SE Nexus and GitHub supported")
def choose_file(files, selected=None):
    files = [r for r in files if isinstance(r, dict) and type(r.get("fileId")) is int and r["fileId"] > 0]
    if selected is not None:
        found = next((f for f in files if f["fileId"] == selected), None)
        return found, [] if found else [f"file ID {selected} is not available"]
    main = [f for f in files if str(f.get("category", f.get("categoryId", ""))).upper() in MAIN]
    if len(main) == 1: return main[0], []
    if not main:
        import modops_sources as src
        active = [f for f in files if str(f.get("category", f.get("categoryId", ""))).upper() in _ACTIVE_CATS
                  and not foreign(f.get("name")) and not src.wrong_build(f)]
        if len(active) == 1: return active[0], []
        non_upd = [f for f in active if str(f.get("category", f.get("categoryId", ""))).upper() not in ("UPDATE", "4")]
        if len(non_upd) == 1: return non_upd[0], []
        prim_act = [f for f in (non_upd or active) if not src._ADDON_MAIN.search(f"{f.get('name') or ''} {f.get('version') or ''}")]
        if len(prim_act) == 1: return prim_act[0], []
        return None, ["no unique MAIN file; choose --file-id"]
    def score(item):
        lbl = " ".join(str(item.get(k) or "") for k in ("name", "description", "version"))
        return (3 if OK_RUNTIME.search(lbl) else 0) - (5 if BAD_RUNTIME.search(lbl) else 0)
    ranks = sorted(main, key=score, reverse=True)
    if score(ranks[0]) > 0 and score(ranks[0]) > score(ranks[1]): return ranks[0], []
    import modops_sources as src
    prim = [f for f in main if not foreign(f.get("name")) and not src.wrong_build(f)
            and not src._ADDON_MAIN.search(f"{f.get('name') or ''} {f.get('version') or ''}")]
    if len(prim) == 1: return prim[0], []
    return None, ["ambiguous MAIN files: " + ", ".join(f"{f['fileId']} ({f.get('name', '')})" for f in main[:12])]
def manifest_paths(paths):
    if not paths: return {"known": False, "plugins": [], "dlls": [], "bsa": [], "scripts": [], "fomod": False}
    found = [n.replace("\\", "/") for i in paths if isinstance((n := (i.get("filePath") or i.get("fileName") or i.get("path") if isinstance(i, dict) else i)), str) and n]
    return {"known": True, "plugins": sorted({Path(p).name for p in found if Path(p).suffix.casefold() in (".esp", ".esm", ".esl")}), "dlls": sorted(p for p in found if p.lower().endswith(".dll")), "bsa": sorted(p for p in found if p.lower().endswith(".bsa")), "scripts": sorted(p for p in found if p.lower().endswith(".pex")), "fomod": any("fomod/moduleconfig.xml" in p.casefold() for p in found)}
def dlc_rows(rows): return [{"name": n, "dlcName": n, "externalRequirement": True} for r in rows or () if isinstance(r, dict) for n in [(r.get("gameExpansion") or {}).get("name") or "DLC"]]
def nexus_metadata(modid):
    import modops
    info = {"files": modops.nexus_files(modid), "name": f"Nexus {modid}", "author": "", "version": "", "updated": None, "adult": None, "description": "", "requirements": [], "contents": None, "metadata_complete": False}
    try: data = modops.nexus_query("query($id:ID!){mod(modId:$id,gameId:1704){name author version updatedAt adultContent description summary tags{name} modCategory{name} modRequirements{nexusRequirements(count:40){nodes{modId modName url notes externalRequirement}}dlcRequirements{gameExpansion{name}}}}}", {"id": str(modid)}).get("mod") or {}
    except (modops.ModopsError, ValueError, TypeError, KeyError): data = {}
    if data.get("name"): info.update(name=data["name"], author=data.get("author") or "", version=data.get("version") or "", updated=data.get("updatedAt"), adult=data.get("adultContent"), description=data.get("description") or "", summary=data.get("summary") or "", tags=data.get("tags") or [], nexus_category=(data.get("modCategory") or {}).get("name") or "", metadata_complete=True)
    if not isinstance(item := data.get("modRequirements"), dict): return {**info, "requirements_unverified": True}
    return {**info, "requirements": ((item.get("nexusRequirements") or {}).get("nodes") or []) + dlc_rows(item.get("dlcRequirements"))}
def nexus_file_contents(modid, fileid, *, page=80, max_pages=25, raise_on_api_error=False):
    import modops
    base = "fileId:[{value:$file}],gameId:[{value:1704}]"
    exts = ",".join(f'{{value:"{e}"}}' for e in _CONTENT_EXTS_ALL)
    names = ",".join(f'{{value:"{n}"}}' for n in CONTENT_NAMES)
    wanted = f"filter:[{{op:OR,fileExtensionExact:[{exts}],fileNameWildcard:[{names}]}}]"
    query = (f"query($file:Int!,$offset:Int!){{all:modFileContents(filter:{{{base}}},count:25){{totalCount nodes{{modId filePath}}}} "
             f"sel:modFileContents(filter:{{op:AND,{base},{wanted}}},count:{int(page)},offset:$offset){{totalCount nodes{{modId filePath}}}}}}")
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
            if offset >= total or not nodes: return (found or sample) if offset >= total else None
    except modops.ModopsError:
        if raise_on_api_error: raise
    except (KeyError, TypeError, ValueError): pass
    return None
def github_metadata(repo, tag):
    import modops
    path = f"/releases/tags/{urllib.parse.quote(tag, safe='')}" if tag else "/releases?per_page=5"
    try: rel = modops.request_json(f"https://api.github.com/repos/{repo}{path}")
    except modops.ModopsError as exc:  # a renamed repository answers with its number
        if not (moved := re.search(r"/repositories/\d+", str((getattr(exc.__cause__, "args", None) or ("",))[-1]))): raise
        rel = modops.request_json(f"https://api.github.com{moved[0]}{path}")
    if isinstance(rel, list): rel = next((r for r in rel if not r.get("prerelease")), rel[0] if rel else {})
    now = re.match(r"https:/+github.com/([\w.-]+/[\w.-]+)/", str(rel.get("html_url")))
    return {"repo": now[1] if now else repo, "name": repo.split("/")[-1], "author": repo.split("/")[0], "version": rel.get("tag_name") or tag or "", "updated": rel.get("published_at"), "adult": False, "description": rel.get("body") or "", "files": [a for a in rel.get("assets") or [] if Path(a.get("name", "")).suffix.lower() in (".7z", ".zip", ".rar")], "contents": None, "metadata_complete": True}
def _existing(catalogue):
    entries = [e for e in catalogue.get("entries", []) if isinstance(e, dict)]
    return entries, {e["modid"]: e for e in entries if type(e.get("modid")) is int and e["modid"] > 0}
def _requirement_unavailable(entry, target_size):
    if entry.get("enabled") is False or entry.get("keep_disabled"): return "disabled"
    tier = entry.get("tier", 1000)
    return "above the selected size" if type(tier) is not int or tier > target_size else None
def _provided_requirement(catalogue, rules, modid, target_size):
    table = _table(rules, "provided_requirements", {})
    prov = table.get(str(modid)) if isinstance(table, dict) else None
    if not isinstance(prov, str) or not prov: return False, None
    if prov in ("bootstrap", "runtime"): return True, None
    match = next((e for e in _existing(catalogue)[0] if str(e.get("name", "")).casefold() == prov.casefold()), None)
    return (False, None) if match is None or _requirement_unavailable(match, target_size) else (True, match["name"])
def _provided_offsite(rules, dependency):
    table = _table(rules, "provided_requirements", {})
    if not isinstance(table, dict) or not dependency.get("externalRequirement"): return False
    try: host = (urllib.parse.urlsplit(str(dependency.get("url") or "")).hostname or "").casefold()
    except ValueError: return False
    return bool(host) and any(isinstance(k, str) and k.startswith("host:") and v == "bootstrap" and (host == k[5:].casefold() or host.endswith("." + k[5:].casefold())) for k, v in table.items())
def selection_key(row):
    fid = row.get("file_id")
    return f"{row.get('url') or ''}#{fid if type(fid) is int else 0}"
def _all_exclusive_groups(rules):
    base = [g for g in _table(rules, "exclusive_groups", []) if isinstance(g, dict)]
    seen = {g.get("group") for g in base if g.get("group")}
    try: extra = __import__("modops_sources")._slots_cfg().get("exclusive_groups") or ()
    except (OSError, ValueError): extra = ()
    return base + [g for g in extra if isinstance(g, dict) and g.get("group") not in seen]
def _exclusive(catalogue, rules, modid, *, name="", category=""):
    groups, (entries, _), excluded = _all_exclusive_groups(rules), _existing(catalogue), re.compile(r"\b(?:patch|refit|addon|skin|integration|compat)\b", re.I)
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
    return any(isinstance(i, dict) and i.get("group") == group and i.get("hard") is True
               and type(modid) is int and modid in i.get("modids", ()) for i in _all_exclusive_groups(rules))
def exclusive_conflicts(rules, rows):
    found = []
    for item in _all_exclusive_groups(rules):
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
def _describe(row, info, fallback): row.update(name=str(info.get("name") or fallback), **{k: info.get(k) for k in ("author", "version", "updated", "adult")})
def _row_from_source(parsed, info, chosen, manifest):
    from modops_sort import entry_category
    name, ver = str(info.get("name") or parsed.get("repo") or ""), str(chosen.get("version") or info.get("version") or "")
    name, plugs = name if not ver or ver in name else f"{name} {ver}", manifest["plugins"]
    row = {"name": name, "kind": parsed["kind"], "version": ver, "file_name": str(chosen.get("name") or ""), "file_version": ver, "plugins": plugs, "light": (True if plugs and all(p.casefold().endswith(".esl") for p in plugs) else False if plugs else None), "category": entry_category({"name": name}), "requires": [], "cht": None, "runtime_evidence": "metadata only; installed headers unverified", "why": "added by owner URL " + dt.date.today().isoformat(), "sources": [parsed["canonical"]], "archive": ""}
    if parsed["kind"] == "nexus":
        row.update(modid=parsed["modid"], fileid=chosen["fileId"], **({"size_bytes": int(size)} if (size := str(chosen.get("sizeInBytes"))).isdecimal() else {}))
        row["sources"].append(f"{parsed['canonical']}?tab=files&file_id={chosen['fileId']}")
    else:
        dig = str(chosen.get("digest") or "")
        if type(chosen.get("size")) is int: row["size_bytes"] = chosen["size"]
        row.update(**({"repo": parsed["repo"], "tag": ver} if parsed["kind"] == "github" else {}), sha256=dig[7:].lower() if re.fullmatch(r"sha256:[a-fA-F0-9]{64}", dig) else "", archive=str(chosen.get("name") or ""), url=str(chosen.get("browser_download_url") or ""))
    return row
def _check_dll_runtime(result, evidence, is_github=False):
    good, bad = bool(OK_RUNTIME.search(evidence)), bool(BAD_RUNTIME.search(evidence))
    if good and bad: _reason(result, "GitHub DLL asset has mixed old/current runtime" if is_github else "selected DLL file mixes old and current runtime", "REVIEW")
    elif bad: _reason(result, "DLL legacy/VR-only" if is_github else "SKSE DLL supports only legacy or VR runtime", "REJECT")
    elif not good: _reason(result, "DLL runtime unverified" if is_github else "DLL runtime not proven; header gate after download", "REVIEW")
def screen_one(url, catalogue, *, nexus=nexus_metadata, github=github_metadata, rules=None, file_id=None, ctx=None, depth=0, visited=None, cache=None, additional_file=False, budget=None):
    import modops
    from modops_size import selected_size, tier_budget_table
    from modops_sources import requirement_modid
    parsed, cache, target_size = parse_url(url), {} if cache is None else cache, selected_size(ctx, catalogue)
    result = {"url": url, "verdict": "ACCEPT", "tier": target_size, "name": "", "author": "", "version": "", "updated": None, "adult": None, "file_id": None, "files": [], "reasons": [], "blocking": [], "requires_modids": [], "also_needed": [], "manifest": None, "entry": None}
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
        _describe(result, info, f"Nexus {modid}")
        files = info.get("files") or []
        result["files"] = [{"file_id": f.get("fileId"), "name": f.get("name"), "category": f.get("category"), "version": f.get("version"), "description": f.get("description")} for f in files if isinstance(f, dict)]
        chosen, notes = choose_file(files, file_id if file_id is not None else parsed["fileid"])
        if chosen is None: return _reason(result, notes[0] if notes else "file choice required", "NEEDS_CHOICE")
        result["file_id"] = chosen["fileId"]
        idx = (info.get("contents_by_file") or {}).get(chosen["fileId"], info.get("contents"))
        if idx is None and nexus is nexus_metadata: idx = nexus_file_contents(modid, chosen["fileId"])
        manifest = manifest_paths(idx)
        entry = {**_row_from_source(parsed, info, chosen, manifest), "tier": target_size}
        __import__("modops_sources").auto_wire_edges(entry, entries, paths=idx, manifest=manifest, wire_requires=False)
        result.update(manifest=manifest, entry=entry)
        if chosen.get("light_flag") is True: result["entry"]["light"] = True
        if not info.get("metadata_complete", False): _reason(result, "mod name, author or metadata not fully verified", "REVIEW")
        if info.get("requirements_unverified"): _reason(result, "requirements metadata unavailable; cannot prove masters", "REVIEW")
        if not manifest["known"]: _reason(result, "archive contents unverified; inspect after owner download", "REVIEW")
        if foreign_page(info, chosen.get("name")): _reason(result, "translation page in another language", "REJECT")
        if info.get("adult") is True: _reason(result, "adult content requires review", "REVIEW")
        fkey = f"{modid}:{chosen['fileId']}"
        locks = _table(rules, "fomod_locks", {})
        if manifest["fomod"] and not (_table(rules, "fomod_choices", {}).get(fkey) or locks.get(fkey) or locks.get(result["entry"].get("name"))):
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
        for opp_grp, _, opp in exclusive_conflicts(rules, [*entries, {"name": "", "modid": modid}]):
            if "" in opp: _reason(result, f"exclusive {opp_grp}: incompatible with {', '.join(filter(None, opp))}", "REJECT")
        owners = {p.casefold(): e["name"] for e in entries for p in e.get("plugins", []) if isinstance(p, str) and e.get("kind") not in ("translation", "generated")}
        collision = [p for p in manifest["plugins"] if p.casefold() in owners]
        if 2 * len(collision) < len(manifest["plugins"]):  # a resource plugin that several mods of one author bring: the installed one stays its owner
            result["entry"]["plugins"] = [p for p in result["entry"]["plugins"] if p not in collision]
            result["entry"]["requires"] += sorted({owners[p.casefold()] for p in collision})
        elif collision: _reason(result, "duplicate plugin " + ", ".join(collision[:4]), "REJECT")
        for dep in () if additional_file else info.get("requirements") or []:  # page requirements belong to the page, not to one extra file
            if not isinstance(dep, dict): continue
            depid = requirement_modid(dep)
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
                    sub = screen_one(f"https://www.nexusmods.com/skyrimspecialedition/mods/{depid}", catalogue, nexus=nexus, github=github, rules=rules, ctx=ctx, depth=depth + 1, visited=visited, cache=cache, budget=budget)
                    result["also_needed"].append(sub)
                    if sub["verdict"] == "ACCEPT" and sub["entry"]: result["entry"]["requires"].append(sub["entry"]["name"])
                    else: _reason(result, f"required Nexus mod {depid} not accepted", "REVIEW")
            elif str(dep.get("dlcName") or "").casefold() in BASE_DLC or _provided_offsite(rules, dep): continue
            else:
                result["also_needed"].append({"name": dep.get("name", "external/DLC"), "verdict": "REVIEW"})
                _reason(result, "off-site or DLC requirement", "REVIEW")
        _reason(result, "CHT by fill pipeline; translation unverified", None)
    else:
        try: info = github(parsed["repo"], parsed.get("tag"))
        except (modops.ModopsError, OSError, ValueError) as exc: return _reason(result, "GitHub metadata unavailable: " + type(exc).__name__, "REVIEW")
        _describe(result, info, parsed["repo"])
        if any(str(e.get("repo") or "").casefold() == parsed["repo"].casefold() for e in entries): return _reason(result, "GitHub repository already installed", "ALREADY_INSTALLED")
        files = [f for f in info.get("files") or [] if isinstance(f, dict) and Path(f.get("name", "")).suffix.lower() in (".zip", ".7z", ".rar")]
        result["files"] = [{"name": f.get("name"), "digest": f.get("digest")} for f in files]
        if len(files) != 1: return _reason(result, "GitHub release needs one unambiguous archive", "NEEDS_CHOICE")
        chosen, manifest = files[0], manifest_paths(info.get("contents"))
        entry = {**_row_from_source(parsed, info, chosen, manifest), "tier": target_size}
        __import__("modops_sources").auto_wire_edges(entry, entries, paths=info.get("contents"), manifest=manifest, wire_requires=False)
        result.update(manifest=manifest, entry=entry)
        if not result["entry"].get("sha256"): _reason(result, "publisher SHA256 missing; cannot be added until the release publishes a SHA256", "REVIEW")
        if not manifest["known"]: _reason(result, "archive contents unverified", "REVIEW")
        if manifest["dlls"]: _check_dll_runtime(result, " ".join(str(chosen.get(k) or "") for k in ("name", "version")) + " " + str(info.get("version") or ""), is_github=True)
    if result["entry"] and result["verdict"] in ("ACCEPT", "REVIEW"):
        known_m = (result.get("manifest") or {}).get("known")
        if not known_m: _reason(result, "plugin count unknown; budget assumes 1 full", "REVIEW")
        table = budget([result["entry"]]) if budget else tier_budget_table({**catalogue, "entries": list(catalogue.get("entries", ())) + [result["entry"]]}, ctx=ctx, max_size=target_size)
        overflow, assumed = next((r for r in table if r["over"]), None), 0 if known_m else 1
        if overflow is None and table and table[-1]["full"] + assumed > table[-1]["full_limit"]: overflow = {**table[-1], "full": table[-1]["full"] + assumed}
        if overflow:
            _reason(result, f"capacity exceeded at selected size {target_size}: full {overflow['full']}/{overflow['full_limit']}, light {overflow['light']}/{overflow['light_limit']}; no higher tier can bypass fixed plugin limits; verify installed headers or select an ESL/pluginless variant", "REJECT")
    return result
def screen_urls(urls, catalogue, **kwargs):
    cache, rows = {}, {}
    for url in urls:
        row = screen_one(url, catalogue, cache=cache, **kwargs)
        if row.get("entry") and row["entry"]["kind"] == "nexus": row["url"] = parse_url(url)["canonical"]
        rows.setdefault(selection_key(row), row)
    return list(rows.values())
def screened_rows(results):  # each mod once, after what it needs
    rows = {}
    def walk(row):
        for dep in row.get("also_needed") or (): walk(dep)
        if row.get("entry") is None or not row.get("url"): return
        row.update(selection_key=selection_key(row), kind=row.get("kind") or "mod", tier=row["entry"].get("tier", row.get("tier")))
        rows.setdefault(row["selection_key"], row)
    for res in results: walk(res)
    return list(rows.values())
def pending_nexus_click_entries(page):  # the state file beside the page is the record
    import modops_owner_click as owner_click
    return [{**e, "pending": True} for e in owner_click.load_state(Path(page).parent).get("required") or () if isinstance(e, dict)] if Path(page).is_file() else []
def _selected_entry(row):
    src = row["entry"]
    entry, parsed = {k: v for k, v in src.items() if k in ENTRY_FIELDS}, parse_url(row.get("url"))
    if "verdict" in parsed or parsed["kind"] != entry.get("kind"): raise _error("report source identity is inconsistent")
    if parsed["kind"] == "nexus":
        if type(fid := entry.get("fileid")) is not int or fid <= 0 or entry.get("modid") != parsed["modid"] or row.get("file_id") not in (None, fid): raise _error("Nexus report file ID/source identity changed")
    elif parsed["kind"] == "github":
        repo, tag, archive = str(entry.get("repo") or ""), entry.get("tag"), entry.get("archive")
        if repo.casefold() != parsed["repo"].casefold(): raise _error("GitHub report repository changed")
        if not isinstance(tag, str) or not tag or not isinstance(archive, str) or not archive or archive in (".", "..") or "/" in archive or "\\" in archive: raise _error("GitHub archive tag/asset unverified")
        if entry.get("url") != f"https://github.com/{repo}/releases/download/{urllib.parse.quote(tag, safe='')}/{urllib.parse.quote(archive, safe='')}" or not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("sha256") or "")): raise _error("GitHub archive host/repo/hash unverified")
    elif not re.fullmatch(r"[a-f0-9]{64}", str(src.get("sha256") or "")) or parsed["canonical"] != f"archive:{src['sha256']}/{src.get('archive')}": raise _error("archive source changed since the check")
    return entry
def apply_selected(ctx, catalogue, results, *, include_review=False, selected_keys=None, budget=None):
    import modops
    from modops_size import selected_size
    target_size = selected_size(ctx, catalogue)
    selected_set = {selection_key(r) for r in results if r.get("entry") and r.get("verdict") == "ACCEPT" and r.get("url")} if selected_keys is None else set(selected_keys)
    if selected_keys is not None and not selected_set: raise _error("add requires unique explicitly selected report rows")
    visible = screened_rows(results)
    if selected_set - {r["selection_key"] for r in visible if r.get("entry") and r.get("selection_key")}: raise _error("selected report row/file ID no longer exists")
    chosen = []
    for row in visible:
        key = row.get("selection_key")
        if not key or key not in selected_set: continue
        if row["verdict"] not in ("ACCEPT", "REVIEW"): raise _error("selected row was not eligible: " + key)
        if row["verdict"] == "REVIEW" and not include_review: raise _error("REVIEW row requires explicit --include-review: " + key)
        chosen.append(row)
    new_entries = [_selected_entry(row) for row in chosen]
    if not new_entries: return {"applied": [], "backup": None, "manual_page": None, "size": target_size}
    cat_entries = [e for e in catalogue.get("entries", ()) if isinstance(e, dict)]
    sel_ids = {r["entry"].get("modid") for r in chosen if type(r["entry"].get("modid")) is int}
    inst_ids, rules = {e["modid"] for e in cat_entries if type(e.get("modid")) is int and e["modid"] > 0 and _requirement_unavailable(e, target_size) is None}, getattr(ctx, "rules", {}) or {}
    table = _table(rules, "provided_requirements", {})
    inst_ids |= {int(k) for k in (table if isinstance(table, dict) else {}) if str(k).isdecimal() and _provided_requirement(catalogue, rules, int(k), target_size)[0]}
    for row, entry in zip(chosen, new_entries):
        missing = [m for m in row.get("requires_modids", ()) if m not in sel_ids | inst_ids]
        if missing: raise _error(f"required Nexus dependency modid {missing} not ticked or enabled at the selected size for {row['entry']['name']}")
        if any("requirements metadata unavailable" in str(r) for r in (row.get("blocking") or []) + (row.get("reasons") or [])): raise _error(f"requirements metadata unavailable for {row['entry']['name']}")
        entry["tier"] = target_size
    try: updated, additions, _, budget = modops.grow_plan(catalogue, {"entries": new_entries}, ctx=ctx, measured=budget and budget(new_entries)[0])
    except modops.ModopsError as exc: raise _error(f"add at size {target_size} failed its fixed budget/dependency gate: {exc}") from exc
    unknown, policy = sum(not (r.get("manifest") or {}).get("known", False) for r in chosen), modops.plugin_budget_policy(catalogue)
    if budget["full"] + unknown > (limit := policy["hard_full"] - policy["reserve_full"]): raise _error(f"add selected size {target_size} exceeds fixed plugin budget: full {budget['full'] + unknown}/{limit} (including {unknown} assumed unknown-manifest full slots)")
    original, page = Path(ctx.catalogue), ctx.downloads / "modops-nexus-click.html"
    backup = original.with_name(f"{original.name}.backup-{modops.now()}-{os.urandom(3).hex()}")
    try: pending = pending_nexus_click_entries(page)
    except (OSError, ValueError) as exc: raise _error("cannot safely merge existing owner-click page") from exc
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
# One question, one answer: does this mod fit my list? Facts first, then System One and Claude for what facts leave open.
REPO_ROOT = Path(__file__).resolve().parents[1]
JUDGE, STATE, ARCHIVES = read_json(REPO_ROOT / "config" / "add-rules.json"), "modops-add.json", (".7z", ".zip", ".rar")
SAY, ADDON = dict(JUDGE["zh"]), re.compile(r"(?i)\b(?:patch(?:es)?|add-?on|refit|compat\w*|tweaks? for|fix(?:es)? for)\b")
DATA_PATH = re.compile(rf"(?:^|/)((?:{JUDGE['folders']})/.+)$", re.I)
def speak(ctx): return SAY.update(JUDGE["en" if getattr(ctx, "lang", "zh") == "en" else "zh"]) or SAY["en"]  # 1: English
def reason(start): return next(r[1 + SAY["en"]] for r in JUDGE["refuse"] if r[0] == start)
def listed(names): return SAY["between"].join(names)
class Verdict(Exception): """(kind, name or reason, sentence): nothing later can change it."""
def file_rows(modid, fileid, *, raise_on_api_error=False):
    """Every file of a Nexus archive with its unpacked size; the API gives 80 a page. None: not indexed."""
    import modops
    part = lambda k: f"p{k}:modFileContents(filter:{{fileId:[{{value:{int(fileid)}}}],gameId:[{{value:1704}}]}},count:80,offset:{80 * k}){{totalCount nodes{{modId filePath fileSize}}}}"
    try:
        first = modops.nexus_query("query{" + part(0) + "}", {})["p0"]
        rows, pages = list(first["nodes"]), -(-first["totalCount"] // 80)
        for i in range(1, min(pages, 41), 10): rows += [n for p in modops.nexus_query("query{" + " ".join(map(part, range(i, min(i + 10, pages)))) + "}", {}).values() for n in p["nodes"]]
        if pages > 41: rows += nexus_file_contents(modid, fileid, raise_on_api_error=raise_on_api_error) or []
    except modops.ModopsError:
        if raise_on_api_error: raise
        return None
    except (KeyError, TypeError, ValueError): return None
    return rows if rows and all(str(r.get("modId")) == str(modid) for r in rows) else None
def archive_rows(ctx, path): return _listing(ctx, path, path.stat().st_mtime_ns)
@functools.lru_cache(256)
def _listing(ctx, path, _changed):
    import modops
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z: return [{"filePath": i.filename, "fileSize": i.file_size} for i in z.infolist() if not i.is_dir()]
    try: text = modops._run_7z(modops.ensure_7zip(ctx), ["l", "-slt", "-ba", "-sccUTF-8", "--", str(path)], path.name, "listing").replace("\r\n", "\n")
    except (modops.ModopsError, UnicodeError): raise Verdict("no", SAY["broken"]) from None
    fields = [dict(line.partition(" = ")[::2] for line in block.splitlines()) for block in text.split("\n\n")]
    return [{"filePath": f["Path"].replace("\\", "/"), "fileSize": f.get("Size")} for f in fields if f.get("Path") and f.get("Folder") != "+" and not f.get("Attributes", "").startswith("D")]
def data_paths(rows): return {(m[1] if (m := DATA_PATH.search(p)) else p.rsplit("/", 1)[-1]).casefold(): int(r.get("fileSize") or 0) for r in rows for p in [str(r.get("filePath") or "").replace("\\", "/")]}
def _unpack(ctx, path, out, *names):
    import modops
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z: z.extractall(out, [i for i in z.infolist() if i.filename.casefold().endswith(names)])
    else: modops._run_7z(modops.ensure_7zip(ctx), ["x", "-aoa", "-y", "-r", f"-o{out}", "--", str(path), *("*" + n for n in names)], path.name, "extraction")
def chosen_plugins(ctx, path, entry, rows, asked=()):
    """{plugin: has the light flag} of what the installation takes: its own FOMOD code on the real plugins and empty stand-ins. asked: questions nobody answers."""
    import modops
    from modops_systemone import decide_fomod_choice
    active, fomod = functools.partial(modops.fomod_file_active, ctx), manifest_paths(rows)["fomod"]
    def decide(row, question):  # an open question counts with its first option
        if got := (getattr(ctx, "_fomod_decider", None) or decide_fomod_choice)(row, question): return got
        asked.append(question["group_name"])
        return [question["candidates"][0]["name"]]
    with tempfile.TemporaryDirectory(prefix="modops-add-") as tmp:
        raw, out = Path(tmp) / "raw", Path(tmp) / "out"
        out.mkdir()
        for p in (modops.safe_target(raw, r["filePath"].replace("\\", "/")) for r in rows):
            p.parent.mkdir(parents=True, exist_ok=True)
            if fomod: p.touch()
        try:
            _unpack(ctx, path, raw, ".esp", ".esm", ".esl", "moduleconfig.xml")
            modops._assemble_decided(raw, out, getattr(ctx, "rules", None) or {}, entry, decide, active_file=active, installed_file=lambda rel: active(rel) or modops.fomod_file_installed(ctx, rel))
            return {p.name: p.suffix.lower() == ".esl" or bool(modops._plugin_header(p)["flags"] & 0x200) for p in out.iterdir() if p.suffix.lower() in (".esp", ".esm", ".esl")}
        except (modops.ModopsError, OSError, ValueError, struct.error): return None
def dlls_run(ctx, path):  # the real headers: False when no SKSE plugin in the archive accepts this game
    from modops_stability import parse_skse_version
    with tempfile.TemporaryDirectory(prefix="modops-add-") as tmp:
        _unpack(ctx, path, tmp, ".dll")
        seen = [r for r in map(parse_skse_version, Path(tmp).rglob("*.dll")) if not r.get("skse_exports_absent")]
    return not seen or any(r["compatible"] for r in seen)
def find_source(ctx, text, search):
    """What the owner gave (link, archive on this PC or name) -> (parsed source, archive path)."""
    import modops
    text = str(text).strip().strip('"')
    if re.match(r"(?i)[a-z]:[\\/]|\\\\|file:", text):
        if text.lower().startswith("file:"):
            u = urllib.parse.urlsplit(text)
            raw_p = urllib.parse.unquote(u.path + (f"#{u.fragment}" if u.fragment else ""))
            path = Path(f"//{u.netloc}{raw_p}") if u.netloc and u.netloc.casefold() != "localhost" else Path(raw_p.lstrip("/") if re.match(r"^/[a-zA-Z]:", raw_p) else raw_p)
        else: path = Path(text)
        if not path.is_file() or path.suffix.lower() not in ARCHIVES: raise Verdict("no", SAY["missing"])
        try: hit = next(iter(modops.nexus_hash_batch([d := hash_file(path, "md5")])[d]), None)
        except modops.ModopsError: raise Verdict("busy", reason("Nexus metadata")) from None
        if hit: return parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{hit['modId']}?file_id={hit['fileId']}"), path
        return parse_url(f"archive:{hash_file(path)}/{path.name}"), path
    if m := re.search(r"(?i)nexusmods\.com/(?:games/)?([a-z0-9]+)/(mods|collections)/(\w+)|nxm://([a-z0-9]+)/(mods)/(\d+)", text):
        game, kind, mid = (m[i] or m[i + 3] for i in (1, 2, 3))
        if kind.lower() == "collections": raise Verdict("no", SAY["collection"])
        if game.lower() not in ("skyrimspecialedition", "skyrimse"): raise Verdict("no", SAY["oldrim" if game.lower() == "skyrim" else "other_game"])
        fid = re.search(r"(?:file_id=|/files/)([1-9]\d*)", text)
        return parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}" + (f"?file_id={fid[1]}" if fid else "")), None
    if m := re.search(r"(?i)github\.com/([\w.-]+)/([\w.-]+)(?:/releases/(?:tag|download)/([^/?#\s]+)(?:/([^/?#\s]+))?)?", text):
        parsed = parse_url(f"https://github.com/{m[1]}/{m[2].removesuffix('.git')}" + (f"/releases/tag/{m[3]}" if m[3] else ""))
        if "verdict" not in parsed: return {**parsed, "asset": urllib.parse.unquote(m[4] or "")}, None
    if "://" in text or re.match(r"(?i)www\.", text): raise Verdict("no", SAY["site"], SAY["site_hint"])
    from modops_size import subject
    from modops_sources import _VER, _norm_title
    from modops_sort import _ADDON
    clean = re.sub(r'[*?"\\]', " ", text).strip()
    normed = re.sub(r"\s+", " ", re.sub(r"[:\u2019'`_-]+", " ", _SEARCH_NOISE.sub(" ", _VER.sub("", clean)))).strip()
    words = [w for w in normed.split() if len(w) >= 3]
    queries = list(dict.fromkeys(q for q in (clean, _VER.sub("", clean).strip(), normed, " ".join(words[:2]) if len(words) >= 3 else "") if len(q) > 2))
    found = []
    try:
        for q in queries:
            if found := search(q): break
    except modops.ModopsError: raise Verdict("busy", reason("Nexus metadata")) from None
    qtoks = set(re.findall(r"[a-z0-9]{2,}", clean.casefold()))
    if qtoks: found = [n for n in found if qtoks & set(re.findall(r"[a-z0-9]{2,}", str(n.get("name") or "").casefold()))] or found
    def _rank(n):
        nm = str(n.get("name") or "")
        ntoks = set(re.findall(r"[a-z0-9]{2,}", nm.casefold()))
        exact = _norm_title(nm) == _norm_title(clean) or (len(qtoks) == 1 and qtoks <= ntoks and not _ADDON.search(nm))
        recall = len(qtoks & ntoks) / max(1, len(qtoks))
        return (exact, recall >= 1.0, not _ADDON.search(nm), n.get("endorsements") or 0, -len(subject(nm) - subject(clean)))
    best = max(found, key=_rank, default=None)
    if best is None: raise Verdict("no", SAY["not_found"], SAY["not_found_hint"])
    return parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{best['modId']}"), None
def overlaps(root, mods, paths):
    """{mod: the paths it also has as loose files}. Walks folders, not files: three seconds for 3,000 mods."""
    tree, hits = {}, {}
    for p in paths:
        *dirs, leaf = p.split("/")
        node = tree
        for d in dirs: node = node.setdefault(d, {})
        node.setdefault("", set()).add(leaf)
    def walk(node, rel, left):
        for m in left if "" in node else ():
            with contextlib.suppress(OSError): (same := node[""] & {n.casefold() for n in os.listdir(os.path.join(root, m, rel))}) and hits.setdefault(m, set()).update(rel + n for n in same)
        for d, sub in node.items():
            if d and (kept := [m for m in left if os.path.isdir(os.path.join(root, m, rel, d))]): walk(sub, f"{rel}{d}/", kept)
    walk(tree, "", list(mods))
    return hits
def _budget(ctx, catalogue, lights):
    """The plugin count of the last run, brought up to date: mods that left, mods taken in since, and the asked ones."""
    import modops
    cap, policy = (read_json_or(Path(ctx.profile_dir) / "modops-capacity.json") or {}).get("budget_measurement"), modops.plugin_budget_policy(catalogue)
    if not isinstance(cap, dict): return None  # nothing measured yet: the list is small and is measured when the mod is taken in
    names = lambda rows: {p.casefold() for e in rows for p in e.get("plugins") or ()}
    rows, new = [e for e in catalogue["entries"] if running(e)], [e for e in catalogue["entries"] if running(e) and not (Path(ctx.mo2) / "mods" / e["name"]).is_dir()]
    gone = names(e for e in catalogue["entries"] if not running(e)) - names(rows)
    lights = {**{p.casefold(): on for job in (read_json_or(Path(ctx.profile_dir) / STATE) or {}).get("pending") or () for p, on in (job.get("lights") or {}).items()}, **{p.casefold(): on for p, on in lights.items()}}
    def table(entries):
        now = {n: False for n in lights if not n.endswith((".esp", ".esm", ".esl"))} | {n: r["light"] for r in cap.get("measured_plugin_classes") or () if (n := r["plugin"].casefold()) not in gone}
        for e in (*new, *entries):
            for p in names([e]): now.setdefault(p, lights.get(p, e.get("light") is True or p.endswith(".esl")))
        light = sum(now.values())
        row = {**cap, "full": len(now) - light + cap.get("recorded_full", 0), "light": light + cap.get("recorded_light", 0), "full_limit": policy["hard_full"] - policy["reserve_full"], "light_limit": policy["light"]}
        return [{**row, "over": row["full"] > row["full_limit"] or row["light"] > row["light_limit"]}]
    return table
def running(e): return e.get("enabled", True) and not e.get("profile_disabled")
def mentions(text, active, modid):
    """({installed mod: the line of the page about it}, the ones the page forbids). A list belongs to the sentence above it."""
    import modops_sources as src
    said, no, above = {}, [], ""
    for raw in re.split(r"\n+|<br\s*/?>|\[\*\]|(?<=[.!?])\s+", str(text or "")):
        line, links = " ".join(re.sub(r"\[[^\]]*\]", "", raw).split()), {int(n) for n in re.findall(r"/mods/(\d+)", raw)} - {modid}
        bad = line if re.search(JUDGE["forbids"], line) and not re.search(JUDGE["allows"], line) else ""
        for e in active:
            name = src._VER.sub("", e["name"])
            if e.get("modid") in links or len(name) > 4 and name in line and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", line):
                said.setdefault(e["name"], f"{above} {line}".strip()[:240])
                if bad or above: no.append(e["name"])
        above = line if bad.endswith(":") else "" if "[/list" in raw else above
    return said, list(dict.fromkeys(no))
def loot_says(ctx, catalogue, plugins):  # (mods it calls incompatible, patches it asks for) with these plugins next to ours
    import modops_bashtags as B, modops_compat_patches as cpp
    try: masters = B.load_masterlist(Path(ctx.tools) / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml")
    except (OSError, ValueError): return [], []
    order, new, owner = [*active_plugins_list(ctx.profile_dir), *plugins], {p.casefold() for p in plugins}, cpp.catalogue_index(catalogue)[0]
    report = cpp.build_report(masters, order, {}, B.ConditionContext(active=order), catalogue)
    about = lambda *names: new & {str(n).casefold() for n in names}
    bad = [n for r in report["rows"] if r.get("both_active") and about(r["plugin"], r["incompatible_with"]) for n in (r["plugin"], r["incompatible_with"]) if n.casefold() not in new]
    return list(dict.fromkeys((owner.get(n.casefold()) or {}).get("name") or n for n in bad)), list(dict.fromkeys(c["file_hint"] for c in report["candidates"] if re.fullmatch(r"[^\\*?|]{3,}\.es[mpl]", str(c["file_hint"])) and about(c["trigger_plugin"], *c["target_plugins"])))
def second_opinion(name, info, near, settled=False, profile_dir=None):
    """System One says whether two mods do the same job; Claude describes the mod in Chinese and judges too.
    Loading System One takes minutes on a busy PC, so a server that is down is only started when Claude does not answer."""
    import modops_models as models
    from modops_systemone import ask
    about = f"{name}: {info.get('summary') or ''}"[:400]
    data = {"name": name, "summary": info.get("summary"), "page": re.sub(r"\[[^\]]*\]|<[^>]*>|\s+", " ", str(info.get("description") or ""))[:1500], "category": info.get("nexus_category"), "installed": near, "mentioned": info.get("mentioned") or {}}
    def local():
        if settled: return {}, False
        said = {n: a["choice"] for n in near[:2] if (a := ask("same_function", {"new": about, "installed": n}))}
        return said, bool(info.get("summary")) and (ask("fits_list", {"new": about}) or {}).get("choice") == "no"
    up = models._port_open(models._nemotron_port())
    with ThreadPoolExecutor(1) as pool:
        text = pool.submit(models.run, "triage", JUDGE["prompt"].replace("LANGUAGE", SAY["language"]) + json.dumps(data, ensure_ascii=False), timeout=90, profile_dir=profile_dir)
        said, doubt = local() if up else ({}, False)
    got = got if isinstance(got := text.result().get("answer"), dict) else {}
    forbids = [n for n in got.pop("forbids", None) or () if n in data["mentioned"]]
    got = {k: str(v).strip()[:120] for k, v in got.items()}
    if not up and not got: said, doubt = local()
    got = {k: v for k, v in got.items() if k not in ("what", "warn") or bool(CJK.search(v)) != bool(SAY["en"]) and v and not (settled and k == "warn")}
    same = next((n for n, c in said.items() if c == "yes"), None) or (got.get("same") if got.get("same") in near and said.get(got["same"]) != "no" else None)
    return {"warn": SAY["doubt"] if doubt else "", **got, "same": same, "forbids": forbids}
CJK = re.compile(r"[\u4e00-\u9fff]")
_ADD_MSG = {
    "pbr_legacy": ("清單已啟用 True PBR 材質，此舊版或低解析度非 PBR 貼圖包會被覆蓋，已拒絕加入",
                   "True PBR textures are active; this legacy or low-res non-PBR texture pack is shadowed and rejected"),
    "old_anim": ("此為舊版或不相容動作模組（FNIS/DAR/MCO/SkySA 等），與清單的 OAR+BFCO+Pandora 動作架構衝突，已拒絕加入",
                 "outdated or incompatible animation mod (FNIS/DAR/MCO/SkySA) clashes with the OAR+BFCO+Pandora stack and is rejected"),
    "modders_res": ("這是模組製作資源，不是玩家可直接使用的模組，已拒絕加入",
                    "this is a modder resource, not a playable mod, and is rejected"),
    "filler": ("這是作弊、擺拍或預設檔等非正式內容，不符合清單品質標準，已拒絕加入",
               "this is cheat, pose, or preset filler noise that does not meet list quality standards and is rejected"),
    "orphan_patch": ("它是缺少主模組的孤兒補丁附加檔，清單中沒有對應的基底模組，已拒絕加入",
                     "this is an orphan patch add-on whose base mod is not in your list and is rejected"),
    "old_dll_rt": ("它的 SKSE 程式檔僅支援舊版 1.5/1.6 執行檔，無法在 1.7.104 執行，已拒絕加入",
                   "its SKSE DLL supports only legacy 1.5/1.6 runtimes and cannot run on 1.7.104"),
    "visual_downgrade": ("這是低畫質／FPS 降質模組，與清單的 4K／True PBR 畫質標準衝突，已拒絕加入",
                         "this potato/FPS visual downgrade conflicts with the 4K/True PBR visual tier and is rejected"),
    "ui_conflict": ("此介面主題／選單替換模組與清單啟用的 Nordic UI 衝突，已拒絕加入",
                    "this UI/menu replacer conflicts with active Nordic UI and is rejected"),
    "replace_cascade": ("同時會停用並清理 {} 個僅依賴它的孤兒補丁／翻譯：「{}」。",
                        "Also disabling and reclaiming {} orphaned patch(es)/translation(s): \"{}\"."),
}
_PATCH_HUB_RX = re.compile(r"(?i)\b(?:patch\s*hub|patch\s*compendium|patches\s+all[- ]in[- ]one)\b")
_QUEST_OVERLAP_CATS = frozenset(("Quests and Adventures", "Dungeons", "Locations - New", "Locations - Vanilla", "Overhauls",
                                 "Cities, Towns, Villages, and Hamlets"))
def _amsg(key): return _ADD_MSG[key][SAY["en"]]
def _is_patch_hub(entry):
    return len(entry.get("patch_for") or ()) > 2 or bool(_PATCH_HUB_RX.search(str(entry.get("name") or "")))
def _replace_cascade(active, roots):
    """Compute orphaned patches, fixes, translations and sole-dependent addons for replaced mod(s)."""
    import modops_sources as src
    root_cf = {str(n).casefold() for n in roots if n}
    if not root_cf: return []
    dead_cf, changed = set(root_cf), True
    while changed:
        changed = False
        dead_mids = {e["modid"] for e in active if e["name"].casefold() in dead_cf and type(e.get("modid")) is int and e["modid"] > 0}
        dead_bases = []
        for e in active:
            if e["name"].casefold() not in dead_cf: continue
            base = src._VER.sub("", e["name"]).strip()
            for cand in (base, base.split(" - ")[0].strip(), re.sub(r"(?i)\s*-?\s*quest expansion\b", " qe", base)):
                if len(cand) >= 10: dead_bases.append(cand.casefold())
        dead_stems = {Path(p).stem.casefold() for e in active if e["name"].casefold() in dead_cf
                      for p in (e.get("plugins") or ()) if len(Path(p).stem) >= 7}
        for e in active:
            nm, nm_cf = e["name"], e["name"].casefold()
            if nm_cf in dead_cf or _is_patch_hub(e): continue
            req_cf = {str(x).casefold() for x in (e.get("requires") or ()) if x}
            pf_cf = {str(x).casefold() for x in (e.get("patch_for") or ()) if x}
            is_addon = bool(ADDON.search(nm) or CHINESE.search(nm) or e.get("kind") == "translation" or pf_cf)
            hit = ((req_cf and req_cf <= dead_cf) or (pf_cf and pf_cf <= dead_cf) or (is_addon and bool((req_cf | pf_cf) & dead_cf)))
            if not hit and not req_cf and not pf_cf and is_addon:
                hit = (type(e.get("modid")) is int and e["modid"] in dead_mids) or any(b in nm_cf for b in dead_bases) or any(s in nm_cf for s in dead_stems)
            if hit:
                dead_cf.add(nm_cf)
                changed = True
    return [e["name"] for e in active if e["name"].casefold() in dead_cf - root_cf]
def _worldspace_conflicts(active, files, hits, nx_cat, entry_cat):
    """Detect quest/worldspace/cell asset overlap (terrain/LOD/dialogueviews/seq/scripts) against active quest/overhaul mods."""
    import modops_sources as src
    is_quest = str(entry_cat).startswith("9 ") or str(nx_cat) in _QUEST_OVERLAP_CATS
    by_name, found = {e["name"]: e for e in active}, []
    for mod, shared in hits.items():
        if mod not in by_name or _is_patch_hub(by_name[mod]) or ADDON.search(mod) or CHINESE.search(mod): continue
        ws_hit = any((m := src._WS_PATH.search(p)) and (m[1] or m[2] or "").casefold() not in src._VANILLA_WS for p in shared)
        dlg_hit = any(p.startswith(("dialogueviews/", "seq/")) for p in shared)
        pex_hit = is_quest and str(by_name[mod].get("category") or "").startswith("9 ") and sum(p.endswith(".pex") for p in shared) >= 3
        if ws_hit or dlg_hit or pex_hit: found.append(mod)
    return list(dict.fromkeys(found))
def check(ctx, catalogue, text, *, replace=False, replace_targets=None, **sources):
    """(card for the window, what accepting it would do)."""
    card = {"kind": "no", "verdict": "", "title": re.sub(r"(?i)^[a-z]:.*[\\/]", "", str(text).strip().strip('"'))[:120], "zh": [], "replaces": [], "adds": [], "clicks": 0, "disk_mb": None, "vram_mb": None, "new_game": False, "minutes": None, "token": None}
    speak(ctx)
    plan = {
        "rows": [], "drop": [], "archive": None, "decision": "REJECT",
        "reason_code": None, "replaces": [], "cascade_disable": [], "allow_replace": bool(replace),
    }
    try: card["kind"], name = _judge(ctx, catalogue, text, card, plan, replace=replace, replace_targets=replace_targets, **sources), ""
    except Verdict as end: card["kind"], name = end.args[0], (card["zh"].extend(end.args[2:]) or end.args[1])
    if card["kind"] in ("busy", "no", "better", "have"): card.update(replaces=[], adds=[], clicks=0, disk_mb=None, vram_mb=None)
    plan["decision"] = "REPLACE" if card["kind"] == "replaces" else "ACCEPT" if card["kind"] in ("fits", "patched") else "REJECT"
    name = ", ".join(card["replaces"]) if card["kind"] == "replaces" else plan.get("patches", "") if card["kind"] == "patched" else name
    card["verdict"] = SAY[card["kind"]].format(name)
    if card["kind"] == "busy": card["kind"] = "no"
    if len(card["zh"]) < 2: card["zh"] = [*(card["zh"] or [SAY["no_what"].format(card["title"])]), SAY["kept"]]
    return card, plan
def _judge(ctx, catalogue, text, card, plan, *, nexus=nexus_metadata, github=github_metadata, contents=file_rows,
           search=None, opinion=second_opinion, replace=False, replace_targets=None):
    import modops, modops_requirements as reqs, modops_size as size, modops_sources as src
    parsed, path = find_source(ctx, text, search or (lambda t: src._gql_category_mods(modops.nexus_query, None, term=t, count=20, include_adult=True)))
    if "verdict" in parsed: raise Verdict("no", SAY["site"], SAY["site_hint"])
    if parsed["kind"] == "github":
        try: found = dict(github(parsed["repo"], parsed.get("tag")))
        except (modops.ModopsError, OSError, ValueError): raise Verdict("busy", reason("GitHub metadata")) from None
        parsed.update(repo=found.get("repo") or parsed["repo"], canonical=parsed["canonical"].replace(parsed["repo"], found.get("repo") or parsed["repo"]))
    nx, (entries, _), zh, plan["archive"], infos = parsed["kind"] == "nexus", _existing(catalogue), card["zh"], str(path) if path else None, {}
    held = [e for e in entries if (parsed["modid"] in (e.get("modid"), *(e.get("nexus_alias_modids") or ())) if nx else str(e.get("repo") or "").casefold() == parsed.get("repo", "").casefold())]
    on, active = [e for e in held if running(e)], [e for e in entries if running(e)]
    root, lights, arcs, questions = Path(ctx.mo2) / "mods", {}, {}, []
    waiting = {e["name"]: e for e in active if e.get("modid") and not (root / e["name"]).is_dir()}
    history = lambda e: next(r for r in JUDGE["excluded"] if re.search(r[0], str(e.get("exclude_reason") or e.get("evicted") or e.get("disabled_reason") or "")))
    alone = [e for e in entries if not running(e) and e.get("modid") and history(e)[1] in ("base", "textures")]  # refused without its partner
    here = src._dl_index(ctx, [parsed.get("modid"), *(e["modid"] for e in (*waiting.values(), *alone))])["by_id"]
    again = [e for e in alone if e["modid"] in {m for m, _ in here}]
    ctx._selected_rows, ctx._fomod_tops = active, None  # a FOMOD sees the list as it will be
    inside = {n: data_paths(archive_rows(ctx, arc)) for n, e in waiting.items() if (arc := here.get((e["modid"], e.get("fileid"))))}
    def share(paths):  # {mod: the paths it has too}, mods that only wait for their installation included
        both = {n: same for n, theirs in inside.items() if (same := set(paths) & set(theirs))}
        return {**overlaps(root, [e["name"] for e in active if e.get("kind") != "generated"], paths), **both}
    tier, known = src._resolve_texture_tier(ctx) or "2K", {k for e in active for k in src._idents(e)}
    only_vr = lambda text: bool(reqs._different_runtime(text)) and not re.search(r"(?i)\b(?:SE|AE|NG|SSE|flat|both|also)\b|support|compatib|(?<![A-Z])SEVR", text)
    def wanted(req):  # what the page really needs and the list does not have under another name
        mid, name = src.requirement_modid(req), str(req.get("modName") or req.get("name") or "")
        met = any(reqs._requirement_in_group(mid, name, g) and any(reqs._declared_group_member(e, g) for e in active) for g in reqs._KNOWN_ALTERNATIVES)
        return not (met or re.search(JUDGE["optional"], str(req.get("notes") or "")) or only_vr(name) or src._idents({"name": name}) & known and mid not in {e.get("modid") for e in active})
    def page(modid):
        info = infos[modid] = dict(nexus(modid))
        fid = parsed["fileid"] if nx and modid == parsed["modid"] else None
        if modid != parsed.get("modid"): here.update(src._dl_index(ctx, [modid])["by_id"])
        ready = [f for f in info.get("files") or () if (modid, f.get("fileId")) in here]
        best = fid or (ready[0] if len(ready) == 1 else src._pick_main(ready or info.get("files"), tier) or {}).get("fileId")
        info["files"] = [{**f, "category": "MAIN" if f.get("fileId") == best else "OPTIONAL" if str(f.get("category")).upper() in MAIN else f.get("category")} for f in info.get("files") or ()]
        info["asked"] = info.get("requirements")
        info["requirements"] = [r for r in info.get("requirements") or () if wanted(r)]
        arc = arcs[modid] = path if fid and path else here.get((modid, best))
        rows = archive_rows(ctx, arc) if arc else contents(modid, best) if best else None
        info["contents_by_file"] = {best: only_chosen(arc, {"name": f"{info.get('name')} {info.get('version')}", "modid": modid, "fileid": best, "tier": size.selected_size(ctx, catalogue)}, rows)}
        return info
    def only_chosen(arc, entry, rows):
        if not arc or not manifest_paths(rows)["plugins"] or (took := chosen_plugins(ctx, arc, entry, rows, questions)) is None: return rows
        lights.update(took)
        return [r for r in rows if not (n := r["filePath"].replace("\\", "/").rsplit("/", 1)[-1]).lower().endswith((".esp", ".esm", ".esl")) or n in took]
    def release(repo, tag):
        if parsed["kind"] == "direct": info = {"name": re.sub(r"(?:[-_ ]+v?\d[\d.]*)+$", "", path.stem), "version": "", "metadata_complete": True, "files": [{"name": path.name, "digest": f"sha256:{repo}"}]}
        else: info = found
        rank = lambda f: (f["name"] == parsed.get("asset"), bool(OK_RUNTIME.search(f["name"].replace("_", " "))), not src._bad_rt(f["name"].replace("_", " ")), not re.search(r"(?i)source|debug|pdb|vr\b", f["name"]), -len(f["name"]))
        info["files"] = sorted((f for f in info.get("files") or () if src._safe_arc(f.get("name"))), key=rank)[-1:]
        for f in info["files"]:
            if not path and str(f.get("digest") or "").startswith("sha256:") and (f.get("size") or 0) < 1 << 30: plan["archive"] = str(modops.download_verified(f["browser_download_url"], Path(ctx.downloads) / f["name"], f["digest"][7:]))
            if plan["archive"]: arcs[None], info["contents"] = Path(plan["archive"]), only_chosen(Path(plan["archive"]), {"name": info["name"], "tier": size.selected_size(ctx, catalogue)}, archive_rows(ctx, Path(plan["archive"])))
        infos[repo] = info
        return info
    extra = nx and bool(on) and parsed["fileid"] not in (None, *(e.get("fileid") for e in on))
    if on and not extra:
        info = {}
        with contextlib.suppress(modops.ModopsError): info = nexus(parsed["modid"]) if nx else {}
        card["title"], newest = info.get("name") or on[0]["name"], (src._pick_main(info.get("files"), tier) or {}).get("fileId", 0)
        zh += [SAY["have_now"].format(on[0]["name"]), SAY["have_new"] if all(e.get("fileid") for e in on) and newest > max(e["fileid"] for e in on) else SAY["kept"]]
        raise Verdict("have", "")
    view = {**catalogue, "entries": [e for e in entries if e not in again and (e not in held or extra)]}
    row = screen_one(parsed["canonical"], view, nexus=page, github=release, rules=getattr(ctx, "rules", None), file_id=parsed.get("fileid"), ctx=ctx, additional_file=extra, budget=lambda _: [])
    info, entry, reasons = infos.get(parsed.get("modid") if nx else parsed["repo"]) or {}, row["entry"], [*row["blocking"], *row["reasons"]]
    name = card["title"] = entry["name"] if entry else row["name"] or card["title"]
    card["title"] += "" if not entry or entry["version"] in name else " " + entry["version"]
    zh.append(SAY["what"].format(kind if SAY["en"] else JUDGE["categories"][kind]) if (kind := " ".join(str(info.get("nexus_category")).split())) in JUDGE["categories"] else SAY["no_what"].format(name))
    if foreign(row["name"]) and (any(r.startswith("duplicate plugin") for r in reasons) or re.search(r"(?i)translat|traduc|перевод|locali[sz]", f"{row['name']} {info.get('summary')}")): raise Verdict("no", reason("translation page"))
    if twin := next((e["name"] for e in active if not (nx and e.get("modid")) and src._idents(e) & src._idents({"name": row["name"]})), None): raise Verdict("have", "", SAY["have_now"].format(twin))
    if info.get("nexus_category") == "VR" or {"name": "Skyrim VR Required"} in (info.get("tags") or ()) or only_vr(f"{name} {info.get('summary') or ''}"): raise Verdict("no", SAY["vr"])
    mine = {p.casefold() for p in (entry or {}).get("plugins") or ()}
    twins = [e for e in view["entries"] if e.get("kind") not in ("translation", "generated") and 2 * len(mine & {str(p).casefold() for p in e.get("plugins") or ()}) >= max(1, len(mine))]  # one shared resource plugin of many is no second copy
    if owner := next((e["name"] for e in twins if running(e)), None): raise Verdict("have", "", SAY["same_plugin"].format(owner))
    for old in held if not on else ():
        why, same_file = str(old.get("exclude_reason") or old.get("evicted") or old.get("disabled_reason") or ""), not nx or old.get("fileid") in (None, row["file_id"])
        _, kind, *said = history(old)
        if kind == "base" and {src.requirement_modid(r) for r in infos[parsed["modid"]].get("asked") or ()} & ({e.get("modid") for e in active} | {m for m, _ in here}) or "缺少" in why and any(f"「{e['name']}" in why for e in active): continue  # its base is here now
        if kind == "textures" and _dependents(active, [old["name"]]): continue
        winner = re.search(r"「([^」]+)」", why) if "取代" in why else None
        if winner or kind == "better": raise Verdict("better", winner[1] if winner else next((s for s in old.get("superseded_by") or () if not str(s).startswith("evicted")), SAY["similar"]))
        if why and (kind in ("no", "base") or same_file): raise Verdict("no", why.split("：")[0].split("。")[0] if CJK.search(why) and not SAY["en"] else said[SAY["en"]])
    for start, *_ in JUDGE["refuse"]:
        if any(r.startswith(start) for r in reasons): raise Verdict("busy" if "metadata" in start else "no", reason(start), *([SAY["site_hint"]] if "SHA256" in start else ()))
    if opp := next((r for r in reasons if r.startswith("exclusive") and "incompatible with" in r), None):
        opp_names = [n.strip() for n in opp.partition("incompatible with ")[2].split(",") if n.strip()]
        if not replace: raise Verdict("better", opp.partition("incompatible with ")[2])
        replace_targets = [*(replace_targets or ()), *opp_names]
    raw_rows = row_files(info, row)
    files = data_paths(raw_rows)
    cand_q = {
        **(entry or {}), "name": row["name"], "summary": info.get("summary") or "", "description": info.get("description") or "",
        "nexus_category": info.get("nexus_category") or "",
        "file_paths": [str(r.get("filePath") or "") for r in raw_rows if isinstance(r, dict)] + list(files),
        "dll_paths": [p for p in files if p.endswith(".dll")], "dlls": bool((row.get("manifest") or {}).get("dlls")),
    }
    gplugs = modops.implicit_game_plugins(ctx) if getattr(ctx, "game", None) and (Path(ctx.game) / "Skyrim.ccc").is_file() else None
    qcode = src.screen_candidate_quality(cand_q, active, texture_tier=tier, game_data_plugins=gplugs)
    if qcode and qcode != "ORPHAN_PATCH":
        plan["reason_code"] = qcode
        qmap = {"MODDERS_RESOURCE": "modders_res", "FILLER_NOISE": "filler", "INCOMPATIBLE_DLL_RUNTIME": "old_dll_rt",
                "INCOMPATIBLE_ANIMATION": "old_anim", "SHADOWED_BY_PBR": "pbr_legacy", "VISUAL_DOWNGRADE": "visual_downgrade",
                "UI_CONFLICT": "ui_conflict", "ORPHAN_CC_CONTENT": "orphan_patch", "STACK_CONFLICT": "ui_conflict"}
        raise Verdict("no", SAY["tool"] if qcode == "NON_MOD" else _amsg(qmap.get(qcode, "filler")))
    if files and not any("/" in f or f.endswith(CONTENT_EXTENSIONS) for f in files): raise Verdict("no", next(r[2 + SAY["en"]] for r in JUDGE["excluded"] if r[0] == "ENB_ONLY") if re.search(r"(?i)\benb\b|reshade", name) else SAY["tool"])
    added = [d for d in screened_rows([row]) if d.get("entry") and d is not row]
    for r in (row, *added):
        old, twin = _dlls(ctx, share, r, infos.get(r["entry"].get("modid")) or info, arcs.get(r["entry"].get("modid")), zh)
        if twin and r is row and not entry["plugins"]: raise Verdict("have", "", SAY["same_dll"].format(twin))
        if old: raise Verdict("no", SAY["bad_dll" if arcs else "old_dll"] if r is row else SAY["needs"].format(r["name"]))
    _needs(row, added, [e for e in entries if e not in again], size, zh, {m for m, _ in here}, {str(src.requirement_modid(r)): r.get("modName") for i in infos.values() for r in i.get("requirements") or ()})
    if qcode == "ORPHAN_PATCH":
        pool = [*active, *(d["entry"] for d in added if d.get("entry"))]
        if src.screen_candidate_quality(cand_q, pool, texture_tier=tier, game_data_plugins=gplugs) == "ORPHAN_PATCH":
            plan["reason_code"] = "ORPHAN_PATCH"
            raise Verdict("no", _amsg("orphan_patch"))
    plugins = entry["plugins"]
    bad, patches = loot_says(ctx, view, plugins) if plugins else ([], [])
    patch_rows = [] if extra or not nx else _page_patches(ctx, view, info, parsed, row, contents)
    patches = list(dict.fromkeys([*(r["entry"]["name"] for r in patch_rows), *(Path(p).stem for p in patches)]))
    hits = share([f for f in files if "/" in f])
    info["mentioned"], no = mentions(info.get("description"), active, parsed.get("modid"))
    same, more = (([], []) if extra or ADDON.search(name) else _rivals(
        ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside, replace=replace, replace_targets=replace_targets))
    no = [n for n in dict.fromkeys([*no, *more]) if n not in entry["requires"]]
    swap = _yielding(active, list(dict.fromkeys([*no, *same])), allow_replace=replace)
    cascade = _replace_cascade(active, swap) if swap else []
    all_off_cf = {n.casefold() for n in (*swap, *cascade)}
    if all_off_cf:
        for k in ("requires", "patch_for", "after", "overwrites"):
            if entry.get(k): entry[k] = [x for x in entry[k] if str(x).casefold() not in all_off_cf]
        rem = [e for e in active if e["name"].casefold() not in all_off_cf]
        src.auto_wire_edges(entry, rem, paths=row_files(info, row), manifest=row.get("manifest"), wire_requires=False)
    swap_cf = {n.casefold() for n in swap}
    card["replaces"] = [e["name"] for e in active if e["name"].casefold() in swap_cf]
    plan["replaces"], plan["cascade_disable"] = list(card["replaces"]), list(cascade)
    shared = sorted(hits, key=lambda m: -len(hits[m]))
    if swap:
        dep_n = len(_dependents(active, swap))
        casc_txt = _amsg("replace_cascade").format(len(cascade), listed(cascade[:3])) if cascade else (SAY["swap_more"].format(dep_n) if dep_n else "")
        others = [n for n in swap if n not in no]
        change = (SAY["forbids"].format(listed(no)) if no else "") + (SAY["swap"].format(listed(others)) if others else "") + casc_txt
    elif patches: change = SAY["patch"].format(listed(patches[:3]))
    else: change = SAY["overlap"].format(listed(shared[:2]), len(set().union(*hits.values()))) if shared else SAY["side"]
    zh.insert(1, change)
    if questions: zh.insert(2, SAY["open"].format(listed(dict.fromkeys(questions))))
    plan.update(rows=[row, *added, *patch_rows], lights=lights, drop=list(dict.fromkeys(e["name"] for e in (*held, *twins, *(a for a in again if a["modid"] in {d["entry"].get("modid") for d in added})) if not running(e))), patches=", ".join(patches[:3]))
    lights.update({r["entry"]["name"]: False for r in plan["rows"] if not (r.get("manifest") or {}).get("known")})  # an archive nobody has seen counts as one full plugin
    if table := _budget(ctx, {**view, "entries": [{**e, "enabled": False} if e["name"].casefold() in all_off_cf else e for e in view["entries"]]}, lights):
        plan["plugins"] = {k: v for k, v in table([r["entry"] for r in plan["rows"]])[0].items() if k in ("full", "light", "full_limit", "light_limit")}
        if plan["plugins"]["full"] > plan["plugins"]["full_limit"] or plan["plugins"]["light"] > plan["plugins"]["light_limit"]: raise Verdict("no", SAY["limit"].format(**plan["plugins"]))
    _cost(ctx, catalogue, card, plan, files, infos, info, here)
    return "replaces" if swap else "patched" if patches else "fits"
def _dlls(ctx, share, row, info, archive, zh):
    """(its own SKSE DLL cannot run here, the mod that has the same DLLs). A DLL the list already runs is left out of the install."""
    native = {p.casefold(): p for r in row_files(info, row) if (m := DATA_PATH.search(str(r.get("filePath")).replace("\\", "/"))) and re.fullmatch(r"(?i)skse/plugins/[^/]+\.dll", p := m[1])}
    there = share(native)
    shared = set().union(*there.values()) & set(native)
    if shared: row["entry"].update(dict.fromkeys(("exclude_files", "runtime_incompatible_dlls"), sorted(native[p] for p in shared)))
    if len(shared) == len(native): return False, next(iter(there), None)
    if archive: return not dlls_run(ctx, archive), None
    chosen = next((f for f in info.get("files") or () if f.get("fileId") == row["file_id"]), {})
    since, text = dt.datetime.fromisoformat(JUDGE["native_dll_since"] + "T00:00:00+00:00").timestamp(), " ".join(str(v) for v in (chosen.get("name"), chosen.get("version"), info.get("summary"), info.get("description")))
    zh.append(SAY["dll_later"])
    return int(chosen.get("date") or since) < since and not re.search(r"1\.7\.(?:99|1\d\d)", text), None
def row_files(info, row): return (info.get("contents_by_file") or {}).get(row["file_id"]) or info.get("contents") or ()
def _dependents(active, names):
    ncf = {str(n).casefold() for n in names}
    return [e["name"] for e in active if e["name"].casefold() not in ncf
            and (ncf & {str(x).casefold() for x in (e.get("requires") or ())})
            and not (ncf & {str(x).casefold() for x in (e.get("patch_for") or ())})]
def _needs(row, added, entries, size, zh, here, titles):
    """Refuse a mod whose base or requirement is missing for good."""
    base = [d["name"] for d in added if ADDON.search(row["name"]) and size.subject(d["name"]) & size.subject(row["name"]) and d["entry"].get("modid") not in here]
    if base: raise Verdict("no", SAY["base"].format(base[0]))
    if rival := next((d["name"] for d in added if any(r.startswith("exclusive") for r in d["reasons"])), None): raise Verdict("no", SAY["clash"].format(rival))
    off = {str(e.get("modid")): e["name"] for e in entries if not e.get("enabled", True)}
    gone = [off.get(m[1], m[1]) for r in row["blocking"] if (m := re.match(r"required Nexus mod (\d+) is in the catalogue but", r))]
    gone += [d.get("name") or titles.get(str(d["url"]).rsplit("/", 1)[-1]) or d["url"] for d in row["also_needed"] if d.get("url") and (d["verdict"] in ("REJECT", "NEEDS_CHOICE") or not d.get("entry"))]
    if gone: raise Verdict("no", SAY["needs"].format(gone[0]))
    if outside := [d["name"] for d in row["also_needed"] if not d.get("url") and d.get("name")]: zh.append(SAY["external"].format(listed(outside[:2])))
def _page_patches(ctx, view, info, parsed, row, contents):
    """Files of the same page made for a mod in the list, matched by exact name."""
    import modops_compat_patches as cpp
    targets, own, out = cpp._hub_targets(active_plugins_list(ctx.profile_dir), cpp.catalogue_index(view)[0]), re.compile(re.escape(str(info.get("name"))), re.I), []
    for f in info.get("files") or ():
        if str(f.get("category")).upper() not in ("OPTIONAL", "MISCELLANEOUS", "UPDATE") or not ADDON.search(str(f.get("name"))) or foreign(f["name"]) or len(out) > 5: continue
        if owners := cpp._hub_owners(own.sub(" ", f["name"]).strip(" -+"), targets):
            more = screen_one(parsed["canonical"], view, nexus=lambda _: {**info, "contents_by_file": {f["fileId"]: contents(parsed["modid"], f["fileId"])}}, rules=getattr(ctx, "rules", None), file_id=f["fileId"], ctx=ctx, additional_file=True, budget=lambda _: [])
            if more["entry"] and more["verdict"] in ("ACCEPT", "REVIEW"):
                more["entry"].update(patch_for=sorted(owners), requires=[row["entry"]["name"]])
                out.append(more)
    return out
def _rivals(ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside, *, replace=False, replace_targets=None):
    """Installed mods that do the same job and give way; raises when the installed one is the better choice."""
    import modops_size as size, modops_sources as src
    name, by_name, root = row["name"], {e["name"]: e for e in active}, Path(ctx.mo2) / "mods"
    assets, plain = [f for f in files if f.startswith(("meshes/", "textures/"))], [f for f in files if re.fullmatch(r"textures/(?!pbr/).*(?<!_[nmsgpe])(?<!_sk)(?<!_msn)\.dds", f)]
    group, there = _exclusive(view, getattr(ctx, "rules", None), row["entry"].get("modid"), name=name, category=info.get("nexus_category") or "")
    there, sure = [n for n in there if n in by_name], re.search(JUDGE["group_category"].get(group, ""), str(info.get("nexus_category")))  # an armour for CBBE is no body
    qconf = src.quest_overhaul_conflicts({**row["entry"], "name": name}, active, paths=files)
    wconf = _worldspace_conflicts(active, files, hits, info.get("nexus_category"), row["entry"].get("category"))
    explicit = []
    for t in (replace_targets or ()):
        if isinstance(t, int): explicit += [e["name"] for e in active if e.get("modid") == t]
        elif isinstance(t, str) and t.strip(): explicit += [e["name"] for e in active if e["name"].casefold() == t.strip().casefold()]
    same = [n for n in [*(there if sure else ()), *bad, *qconf, *wconf, *explicit] if n in by_name]
    job = next((rx for rx in (f"(?i)(?:{r}){JUDGE['title_end']}" for r in JUDGE["jobs"].values()) if re.match(rx, name)), "(?!)")
    same += [n for n in by_name if re.match(job, n) and not CHINESE.search(n)]
    for mod, shared in sorted(hits.items(), key=lambda kv: -len(kv[1]))[:3]:  # both have mostly the same files
        if len(assets) > 2 and len(shared) >= .6 * len(assets) and (len(inside[mod]) if mod in inside else sum(len(fs) for top in ("meshes", "textures") for _, _, fs in os.walk(root / mod / top))) <= 1.7 * len(shared): same.append(mod)
    pbr = share(["textures/pbr/" + f[9:] for f in plain]) if len(plain) > 2 and not any(f.startswith("textures/pbr/") for f in files) else {}
    words = Counter(w for n in by_name for w in size.subject(n))
    about = size._stems(f"{name} {info.get('summary')}")
    near = sorted(by_name, key=lambda n: -sum(1 / words[w] for w in size.subject(n) & about) / (1 + len(size.subject(n)) / 4))
    said = opinion(name, info, same or [*there, *(n for n in near if size.subject(n) & about and not ADDON.search(n))][:12], bool(same), getattr(ctx, "profile_dir", None)) or {}
    if said.get("what"): zh[0] = said["what"]
    if said.get("warn"): zh.append(said["warn"])
    if pbr and len(set().union(*pbr.values())) >= .6 * len(plain): raise Verdict("better", top := max(pbr, key=lambda m: len(pbr[m])), SAY["pbr"].format(top))
    if not same and said.get("same"): same = [said["same"]]
    for old in (same := list(dict.fromkeys(same))[:5]):
        if said.get("better") == "installed" and not (replace or old in explicit): raise Verdict("better", old, SAY["chosen"].format(old))
    return same, said.get("forbids") or []
def _yielding(active, names, *, allow_replace=False):  # raises when the list cannot do without one of them
    if kept := next((n for rx in JUDGE["keep"] for n in names if re.match(rx, n)), None): raise Verdict("better", kept, SAY["foundation"].format(kept))
    if not allow_replace:
        for old in names:
            if (n := len(_dependents(active, [old]))) > 4: raise Verdict("better", old, SAY["needed"].format(n, old))
    return names
def _cost(ctx, catalogue, card, plan, files, infos, info, here):
    import modops_saves, modops_sources as src
    rows, active, mirrors = plan["rows"], {e.get("name"): e for e in catalogue["entries"]}, src.all_direct_mirrors()
    for r in rows:
        e = r["entry"]
        r["requires_modids"] = [m for m in r["requires_modids"] if m in {x["entry"].get("modid") for x in rows}]  # the rest is checked above or belongs to the requirement step of the run
        card["adds"].append({"name": e["name"], "auto": bool(e["kind"] != "nexus" or r is rows[0] and plan["archive"] or (e["modid"], e["fileid"]) in here or src._mirror_for(e, mirrors))})
    card["clicks"], mb = sum(not a["auto"] for a in card["adds"]), lambda n: -(-n // 1_000_000)
    fetch = [int(r["entry"].get("size_bytes") or 0) for r in rows]
    unpacked = [sum(int(f.get("fileSize") or 0) for f in row_files(infos.get(r["entry"].get("modid") or r["entry"].get("repo")) or info, r)) or 2 * n for r, n in zip(rows, fetch)]
    card["disk_mb"], card["vram_mb"] = mb(sum(unpacked)) or None, mb(sum(n for f, n in files.items() if f.endswith(".dds") or f.endswith("textures.bsa"))) if files else None
    if (short := sum(unpacked) * 2 + sum(fetch) - shutil.disk_usage(ctx.mo2).free) > 0: raise Verdict("no", SAY["disk"].format(mb(short)))
    tools = {k for k, r in read_json(REPO_ROOT / "config" / "tool-rules.json")["tools"].items() if k in JUDGE["minutes"] and r.get("files") and any(re.match(r["files"], f) for f in files)} | ({"cht_fill"} if rows[0]["entry"]["plugins"] else set())
    tools |= {"dyndolod"} if "texgen" in tools else set()  # it reads TexGen's output
    base = sum(v for v in (read_json_or(Path(ctx.profile_dir) / "modops-timings.json") or {}).values() if isinstance(v, (int, float))) / 60 or JUDGE["run_minutes"]
    card["minutes"] = round(max(base, JUDGE["run_minutes"] / 2) + sum(JUDGE["minutes"][k] for k in tools))
    off_mods = (*card["replaces"], *(plan.get("cascade_disable") or ()))
    card["new_game"] = any(active[n].get("plugins") for n in off_mods if n in active) or bool(re.search(JUDGE["new_game"], str(info.get("description") or "")))
    if card["new_game"]: rows[0]["entry"]["new_game"] = True
    note = f"{note}{SAY['stop']}" if (note := modops_saves.add_note(ctx, card["new_game"])) else SAY["new_game" if card["new_game"] else "save"]
    size = lambda n: f"{n:,} MB" if n else SAY["size"]
    more = SAY["with"].format(listed(a["name"] for a in card["adds"][1:5])) if len(rows) > 1 else ""
    card["zh"] = [*card["zh"][:3 - bool(more)], *filter(None, [more]), SAY["cost"].format(size(mb(sum(fetch))), size(card["disk_mb"]), SAY["click"].format(card["clicks"]) if card["clicks"] else "", card["minutes"]) + note]
def accept(ctx, token, *, allow_replace=None):
    """Put judged mods into catalogue; snapshot & disable replaced mods + orphan patches, reclaim replaced folders."""
    import modops
    speak(ctx)
    state, path = read_json_or(at := Path(ctx.profile_dir) / STATE) or {}, Path(ctx.catalogue)
    if not token or state.get("token") != token or state.get("catalogue_sha256") != hash_file(path): raise _error("the list changed since the check; check this mod again")
    plan, card, before = state["plan"], state["card"], modops.load_json(path)
    rows, new = plan["rows"], plan["rows"][0]["entry"]["name"]
    if token != _token(plan, card, state["catalogue_sha256"]): raise _error("the check was changed; check this mod again")
    replaces, cascade = list(card.get("replaces") or ()), list(plan.get("cascade_disable") or ())
    if (replaces or plan.get("decision") == "REPLACE") and (allow_replace is False or (allow_replace is None and not plan.get("allow_replace"))):
        raise _error("replacement requires explicit --replace / allow_replace=True confirmation")
    rep_cf, casc_cf = {str(n).casefold() for n in replaces}, {str(n).casefold() for n in cascade}
    drop_cf = {str(n).casefold() for n in (plan.get("drop") or ())}
    all_off_cf = rep_cf | casc_cf
    next_entries, touched = [], []
    for e in before["entries"]:
        en_cf = str(e.get("name") or "").casefold()
        if en_cf in drop_cf:
            touched.append(e)
            continue
        if en_cf in all_off_cf:
            touched.append(e)
            why_off = f"REPLACED_BY:{new}" if en_cf in rep_cf else f"ORPHAN_AFTER_REPLACE:{new}"
            next_entries.append({**e, "enabled": False, "superseded_by": [new], "disabled_reason": why_off})
        elif all_off_cf and (({str(x).casefold() for x in (e.get("requires") or ())} & all_off_cf)
                             or ({str(x).casefold() for x in (e.get("patch_for") or ())} & all_off_cf)):
            touched.append(e)
            upd = dict(e)
            if upd.get("requires"): upd["requires"] = [x for x in upd["requires"] if str(x).casefold() not in all_off_cf]
            if upd.get("patch_for"): upd["patch_for"] = [x for x in upd["patch_for"] if str(x).casefold() not in all_off_cf]
            next_entries.append(upd)
        else:
            next_entries.append(e)
    cat = {**before, "entries": next_entries}
    if plan["archive"] and (src := Path(plan["archive"])).parent.resolve() != Path(ctx.downloads).resolve() and not (dest := Path(ctx.downloads) / src.name).exists(): shutil.copy2(src, dest)
    applied = apply_selected(ctx, cat, rows, include_review=True, selected_keys=[selection_key(r) for r in rows], budget=_budget(ctx, cat, plan["lights"]))
    done = applied["applied"]
    snap_dir, reclaimed, ml_flipped = None, [], []
    save_protected = bool(all_off_cf and card.get("new_game") and not getattr(ctx, "allow_save_loss", False) and __import__("modops_saves").playthrough(ctx))
    if all_off_cf and not save_protected:
        mods_root, ml_path = Path(ctx.mo2) / "mods", Path(ctx.profile_dir) / "modlist.txt"
        snap_root = Path(ctx.profile_dir) / "modops-replace-snapshots" / token[:12]
        for old in [*replaces, *cascade]:
            src_dir = mods_root / old
            if src_dir.is_dir():
                snap_root.mkdir(parents=True, exist_ok=True)
                dst_dir = snap_root / old
                if dst_dir.exists(): shutil.rmtree(dst_dir, ignore_errors=True)
                shutil.move(str(src_dir), str(dst_dir))
                reclaimed.append(old)
        if ml_path.is_file():
            snap_root.mkdir(parents=True, exist_ok=True)
            atomic_replace_bytes(snap_root / "modlist.txt.bak", ml_path.read_bytes(), durable=True)
            lines, out_ml = profile_text(ml_path).splitlines(), []
            for ln in lines:
                if ln.startswith("+") and ln[1:].strip().casefold() in all_off_cf:
                    ml_flipped.append(ln[1:].strip())
                    out_ml.append("-" + ln[1:])
                else:
                    out_ml.append(ln)
            write_profile_text(ml_path, "\n".join(out_ml) + ("\n" if out_ml else ""))
        if snap_root.is_dir(): snap_dir = str(snap_root)
    job = {"names": done, "before": touched, "lights": plan["lights"], "snapshot_dir": snap_dir,
           "reclaimed": reclaimed, "modlist_flipped": ml_flipped}
    modops.write_json(at, {"pending": [*(state.get("pending") or ()), job], "removed": state.get("removed") or []})
    return {
        "accepted": done, "replaced": replaces, "cascade_disabled": cascade, "reclaimed": reclaimed,
        "deferred_for_save": save_protected, "backup": applied["backup"], "clicks": card["clicks"],
        "zh": [SAY["accepted"].format(listed(done)), *([SAY["accepted_click"].format(card["clicks"])] if card["clicks"] else [])],
    }
def settle(ctx, code, why=""):
    """After a run: a new mod that was installed and passed stays; one the run put in quarantine or names as the cause goes out again."""
    import modops
    speak(ctx)
    state = read_json_or(at := Path(ctx.profile_dir) / STATE) or {}
    if not state.get("pending"): return []
    held, cat, left, out = read_json_or(Path(ctx.profile_dir) / "modops-quarantine.json") or {}, modops.load_json(ctx.catalogue), [], []
    for job in state["pending"]:
        mine = [e for e in cat["entries"] if e["name"] in job["names"]]
        hit_why = lambda n: bool(code and code != 3 and why and re.search(rf"(?i)(?<![a-z0-9_]){re.escape(n)}(?![a-z0-9_])", why))
        blamed = [n for e in mine for n in (e["name"], *(e.get("plugins") or ())) if n in held or hit_why(n)]
        if not blamed:
            if code or not all((Path(ctx.mo2) / "mods" / n).is_dir() for n in job["names"]): left.append(job)
            elif (sd := job.get("snapshot_dir")) and Path(sd).is_dir(): shutil.rmtree(sd, ignore_errors=True)
            continue
        old_cf = {str(e.get("name") or "").casefold(): e for e in job["before"]}
        cat["entries"] = [old_cf.pop(str(e.get("name") or "").casefold(), e) for e in cat["entries"] if e not in mine] + list(old_cf.values())
        if (sd := job.get("snapshot_dir")) and Path(sd).is_dir():
            snap_root, mods_root, ml_path = Path(sd), Path(ctx.mo2) / "mods", Path(ctx.profile_dir) / "modlist.txt"
            for rname in job.get("reclaimed") or ():
                if (snap_root / rname).is_dir() and not (mods_root / rname).exists():
                    shutil.move(str(snap_root / rname), str(mods_root / rname))
            flipped_cf = {str(x).casefold() for x in (job.get("modlist_flipped") or ())}
            if flipped_cf and ml_path.is_file():
                lines = profile_text(ml_path).splitlines()
                restored_ml = ["+" + ln[1:] if ln.startswith("-") and ln[1:].strip().casefold() in flipped_cf else ln for ln in lines]
                write_profile_text(ml_path, "\n".join(restored_ml) + ("\n" if restored_ml else ""))
            elif (snap_root / "modlist.txt.bak").is_file():
                atomic_replace_bytes(ml_path, (snap_root / "modlist.txt.bak").read_bytes(), durable=True)
            shutil.rmtree(snap_root, ignore_errors=True)
        why_k = "removed_test" if blamed[0] in held else "removed_run"
        out.append({"name": job["names"][0], "zh": SAY["removed"].format(job["names"][0], SAY[why_k]), "en": JUDGE["en"]["removed"].format(job["names"][0], JUDGE["en"][why_k])})
    if out: modops.write_catalogue(Path(ctx.catalogue), cat)
    modops.write_json(at, {**state, "pending": left, "removed": [*(state.get("removed") or ()), *out][-20:]})
    return out
def _token(plan, card, sha): return sha256_bytes(json.dumps([plan, {**card, "token": None}, sha], sort_keys=True).encode("utf-8"))
def run_add(args):
    import modops
    from modops_size import SMOKE, selected_size
    allow_replace = bool(getattr(args, "replace", False))
    with contextlib.redirect_stdout(sys.stderr):
        ctx = modops.Context(args)
        if args.accept:
            try: card = accept(ctx, args.accept, allow_replace=True if allow_replace else None)
            except modops.ModopsError as exc:
                print(f"ERROR: {exc}")
                return 2
        else:
            catalogue, at = modops.load_json(ctx.catalogue), Path(ctx.profile_dir) / STATE
            if selected_size(ctx, catalogue) == SMOKE: raise _error("the smoke tier is fixed; select a normal size before adding mods")
            card, plan = check(ctx, catalogue, " ".join(args.text), replace=allow_replace)
            if plan["rows"] and card["kind"] in ("fits", "replaces", "patched"):
                sha = hash_file(ctx.catalogue)
                card["token"] = _token(plan := json.loads(json.dumps(plan)), card, sha)
                modops.write_json(at, {**{k: v for k, v in (read_json_or(at) or {}).items() if k in ("pending", "removed")}, "token": card["token"], "catalogue_sha256": sha, "card": card, "plan": plan})
    print(json.dumps(card) if args.json else "\n".join([card.get("verdict", ""), *card["zh"]]))
    return 0
