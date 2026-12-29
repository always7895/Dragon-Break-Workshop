import contextlib, datetime as dt, functools, json, os, re, shutil, struct, sys, tempfile, urllib.parse, zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modops_shared import (
    _E_KTV, _E_OV, active_plugins_list, add_s, ap, ap_d, atomic_replace_bytes, cf, cf_end, cfeq, cfin, cfk, cfne,
    cfnin, cfo, enc_u, exi, extl, fmns, g0, g2, ga, gaf, gb, gcf, geq, gf, gfl, gg, gin, gis, gl, glist, gmap, gne,
    gnin, gno, gnum, gs, gs_s, gseq, gstr, gt, gt1, gv, hash_file, is_dict, is_int, is_list, is_num, is_text, isd,
    isf, j1, jc, jn, leq, lge, lgt, llt, lne, load_consts, mk, mkdirs, mku, mp, nall, nany, ndict, nexi, nfm, ng,
    nint, nisd, nisf, nlist, nrx, nsw, ntext, nv, og, pf, profile_text, qa_table, read_json, read_json_or, rm_tree,
    scf, sha256_bytes, sk, sl, stemcf, strip_s, sub2, text_of, uniq, upd_k, vapp, veq, vge, vget, vgt, vi, vin, vit,
    vl, vlt, vne, vnin, vs, vstrip, vupd, write_profile_text,
)
from os.path import join as _pjoin
from re import I as _RI, compile as _rcomp, escape as _resc, fullmatch as _rfull, search as _rsearch
from urllib.parse import quote as _uquote, unquote as _unq
from json import dumps as _jd
from re import fullmatch as _rfm, match as _rm, search as _rs, sub as _rsub
load_consts(globals(), "add_rx")
_CONTENT_EXTS_ALL = (*CONTENT_EXTENSIONS, *(e.upper() for e in CONTENT_EXTENSIONS))
def foreign(name, english=_EN_RE): return bool(FOREIGN.search(text_of(name)) and nrx(english, str(name)) and nrx(CHINESE, str(name)))
def foreign_page(info, *texts):  # Nexus tags a translation page "Translation"; Traditional Chinese and English translations pass
    if nany(((t.get("name") if is_dict(t) else t) == "Translation" for t in gseq(info, "tags"))): return False
    txt = j1(map(str, (info.get("name"), info.get("summary"), *texts)))
    return not (CHINESE.search(txt) or (nrx(FOREIGN, text_of(info.get("name"))) and _EN_TR.search(txt)))
def _error(message): return __import__("modops").ModopsError(message)
def _unsupported(reason): return {"verdict": "UNSUPPORTED_SOURCE", "reason": reason}
def _table(rules, key, empty): return rules.get(key, empty) if is_dict(rules) else empty
def parse_url(value):
    orig = strip_s(value)
    if m := _QR100.fullmatch(orig): return {"kind": "direct", "repo": m[1], "canonical": orig}  # a file on this PC no site knows
    if nsw(orig, "https://") or any(c.isspace() or c in _QT937 or ord(c) < 32
            for c in orig) or orig.startswith("-"): return _unsupported("invalid URL argument")
    try:
        url = urllib.parse.urlsplit(orig)
        host = (url.hostname or "").lower()
        if url.scheme != "https" or url.username or url.password or url.port not in _QT102 or url.fragment: return _unsupported("HTTPS canonical URL required")
    except ValueError: return _unsupported("invalid URL")
    if host in _QT24:
        m = NEXUS_PATH.fullmatch(url.path)
        if not m: return _unsupported("Nexus path must be /<game>/mods/<id>")
        if m[1].lower() != "skyrimspecialedition": return {"verdict": "REJECT", "reason": "not Special Edition"}
        q = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if lgt(gl(q, "file_id"), 1): return _unsupported("repeated file_id not allowed")
        fid = (q.get("file_id") or [None])[0]
        return _unsupported("invalid file_id") if fid is not None and not (fid.isdecimal() and int(fid) > 0) else mk('kind modid fileid canonical',
            "nexus", vi(m, 2), int(fid) if fid is not None else None, f"https://www.nexusmods.com/skyrimspecialedition/mods/{m[2]}",
        )
    if host == "github.com" and not url.query:
        m = GITHUB_PATH.fullmatch(url.path)
        if m:
            owner = m[1]
            repository = m[2].removesuffix(".git")
            repo = f"{owner}/{repository}"
            tag = _unq(m[3]) if m[3] else None
            if any(p.startswith(".") or p.endswith(".") or p in _QT938 for p in (owner,
                    repository) if p) or (tag and (tag.startswith(".") or tag.endswith("."))):
                return _unsupported("noncanonical GitHub owner/repository/tag")
            return _unsupported("invalid release tag") if tag and nfm(_QR104, tag) else mk('kind repo tag canonical',
                "github", repo, tag, f"https://github.com/{repo}" + (f"/releases/tag/{tag}" if tag else ""),
            )
    return _unsupported("only Skyrim SE Nexus and GitHub supported")
def choose_file(files, selected=None):
    files = [r for r in files if is_dict(r) and is_int(r.get("fileId")) and vgt(r, "fileId", 0)]
    if selected is not None:
        found = next((f for f in files if veq(f, "fileId", selected)), None)
        return found, [] if found else [f"file ID {selected} is not available"]
    def cat_u(f): return str(f.get("category", gs(f, "categoryId"))).upper()
    main = [f for f in files if cat_u(f) in MAIN]
    if leq(main, 1): return main[0], []
    if not main:
        import modops_sources as src
        active = [f for f in files if cat_u(f) in _ACTIVE_CATS and not foreign(f.get("name")) and not src.wrong_build(f)]
        if leq(active, 1): return active[0], []
        non_upd = [f for f in active if cat_u(f) not in _QT23]
        if leq(non_upd, 1): return non_upd[0], []
        prim_act = [f for f in (non_upd or active) if nrx(src._ADDON_MAIN, f"{gstr(f, 'name')} {gstr(f, 'version')}")]
        return (prim_act[0], []) if leq(prim_act, 1) else (None, ["no unique MAIN file; choose --file-id"])
    def score(item):
        lbl = j1((text_of(item.get(k)) for k in _QT17))
        return (3 if OK_RUNTIME.search(lbl) else 0) - (5 if BAD_RUNTIME.search(lbl) else 0)
    ranks = sorted(main, key=score, reverse=True)
    _c0 = ranks[0]
    if score(_c0) > 0 and score(_c0) > score(ranks[1]): return _c0, []
    import modops_sources as src
    prim = [f for f in main if not foreign(f.get("name")) and not src.wrong_build(f)
            and nrx(src._ADDON_MAIN, f"{gstr(f, 'name')} {gstr(f, 'version')}")]
    return (prim[0], []) if leq(prim, 1) else (None, ["ambiguous MAIN files: " + jc(('{} ({})'.format(f['fileId'], gs(f, 'name')) for f in main[:12]))])
def manifest_paths(paths):
    if not paths: return mk('known plugins dlls bsa scripts fomod', False, [], [], [], [], False)
    found = [sl(n) for i in paths if is_text(n := (i.get("filePath") or i.get("fileName") or i.get("path") if is_dict(i) else i)) and n]
    return mk('known plugins dlls bsa scripts fomod', True, sorted({Path(p).name for p in found if cfin(Path(p).suffix, _QT939)}),
            sorted(p for p in found if p.lower().endswith(".dll")), sorted(p for p in found if p.lower().endswith(".bsa")), sorted(p for p in found
                    if p.lower().endswith(".pex")), any("fomod/moduleconfig.xml" in p.casefold() for p in found))
def dlc_rows(rows): return [{"name": n, "dlcName": n, "externalRequirement": True} for r in rows or () if is_dict(r) for n in [(gmap(r,
    "gameExpansion")).get("name") or "DLC"]]
def nexus_metadata(modid):
    import modops
    info = mk('files name author version updated adult description requirements contents metadata_complete', modops.nexus_files(modid),
            f"Nexus {modid}", "", "", None, None, "", [], None, False)
    try: data = gmap(
            modops.nexus_query(
                    "query($id:ID!){mod(modId:$id,gameId:1704){name author version updatedAt adultContent description summary tags{name} "
                        "modCategory{name} modRequirements{nexusRequirements(count:40){nodes{modId modName url notes "
                        "externalRequirement}}dlcRequirements{gameExpansion{name}}}}}", {"id": str(modid)}), "mod")
    except (modops.ModopsError, ValueError, TypeError, KeyError): data = {}
    _c0 = data.get
    if _c0("name"): upd_k(info, 'name author version updated adult description summary tags nexus_category metadata_complete', data["name"], gstr(
        data, "author"), gstr(data, "version"), _c0("updatedAt"), _c0("adultContent"), gstr(data, "description"), gstr(data,
        "summary"), glist(data, "tags"), gstr(gmap(data, "modCategory"), "name"), True)
    if ndict(item := _c0("modRequirements")): return {**info, "requirements_unverified": True}
    return {**info, "requirements": (glist(gmap(item, "nexusRequirements"), "nodes")) + dlc_rows(item.get("dlcRequirements"))}
def nexus_file_contents(modid, fileid, *, page=80, max_pages=25, raise_on_api_error=False):
    import modops
    base = "fileId:[{value:$file}],gameId:[{value:1704}]"
    exts = ",".join(f'{{value:"{e}"}}' for e in _CONTENT_EXTS_ALL)
    wanted = 'filter:[{{op:OR,fileExtensionExact:[{}],fileNameWildcard:[{}]}}]'.format(exts, ",".join(f'{{value:"{n}"}}' for n in CONTENT_NAMES))
    query = (f"query($file:Int!,$offset:Int!){{all:modFileContents(filter:{{{base}}},count:25){{totalCount nodes{{modId filePath}}}} "
             f"sel:modFileContents(filter:{{op:AND,{base},{wanted}}},count:{int(page)},offset:$offset){{totalCount nodes{{modId filePath}}}}}}")
    try:
        found = []
        sample = []
        offset = 0
        for _ in range(max_pages):
            res = modops.nexus_query(query, {"file": int(fileid), "offset": offset})
            every = gmap(res, "all")
            nodes, total = gg(gmap(res, "sel"), 'nodes totalCount')
            if nlist(nodes) or nint(total): return
            if offset == 0:
                sample = [n for n in glist(every, "nodes") if is_dict(n)]
                if not sample or nint(every.get("totalCount")): return
            if any(ndict(n) or gs_s(n, "modId") != str(modid) for n in nodes + sample[:1]): return
            found.extend(nodes)
            offset += len(nodes)
            if offset >= total or not nodes: return (found or sample) if offset >= total else None
    except modops.ModopsError:
        if raise_on_api_error: raise
    except _E_KTV: pass
    return
def github_metadata(repo, tag):
    import modops
    path = f"/releases/tags/{_uquote(tag, safe='')}" if tag else "/releases?per_page=5"
    try: rel = modops.request_json(f"https://api.github.com/repos/{repo}{path}")
    except modops.ModopsError as exc:  # a renamed repository answers with its number
        if not (moved := _QR105.search(vs(ga(exc.__cause__, "args") or ("",), -1))): raise
        rel = modops.request_json(f"https://api.github.com{moved[0]}{path}")
    if is_list(rel): rel = next((r for r in rel if ng(r, "prerelease")), rel[0] if rel else {})
    now = _QR106.match(gs_s(rel, "html_url"))
    return mk('repo name author version updated adult description files contents metadata_complete',
        now[1] if now else repo, repo.split("/")[-1], repo.split("/")[0], rel.get("tag_name") or tag or "", rel.get("published_at"), False,
        gstr(rel,
        "body"),
        [a for a in glist(rel, "assets") if extl(Path(gs(a, "name"))) in _QT940],
        None, True,
    )
def _existing(catalogue):
    entries = [e for e in gl(catalogue, "entries") if is_dict(e)]
    return entries, {e["modid"]: e for e in entries if is_int(e.get("modid")) and vgt(e, "modid", 0)}
def _requirement_unavailable(entry, target_size):
    if gfl(entry, "enabled") or entry.get("keep_disabled"): return "disabled"
    tier = entry.get("tier", 1000)
    return "above the selected size" if nint(tier) or tier > target_size else None
def _provided_requirement(catalogue, rules, modid, target_size):
    table = _table(rules, "provided_requirements", {})
    prov = table.get(str(modid)) if is_dict(table) else None
    if ntext(prov) or not prov: return _QT107
    if prov in _QT22: return _QT108
    match = next((e for e in _existing(catalogue)[0] if gcf(e, "name") == prov.casefold()), None)
    return _QT107 if match is None or _requirement_unavailable(match, target_size) else (True, match["name"])
def _provided_offsite(rules, dependency):
    table = _table(rules, "provided_requirements", {})
    if ndict(table) or ng(dependency, "externalRequirement"): return False
    try: host = (urllib.parse.urlsplit(text_of(dependency.get("url"))).hostname or "").casefold()
    except ValueError: return False
    return bool(host) and any(is_text(k) and k.startswith("host:") and v == "bootstrap"
            and (host == k[5:].casefold() or host.endswith("." + k[5:].casefold())) for k, v in table.items())
def selection_key(row):
    fid = row.get("file_id")
    return f"{gstr(row, 'url')}#{fid if is_int(fid) else 0}"
def _all_exclusive_groups(rules):
    base = [g for g in _table(rules, "exclusive_groups", []) if is_dict(g)]
    seen = {g.get("group") for g in base if g.get("group")}
    try: extra = gseq(__import__("modops_sources")._slots_ro(), "exclusive_groups")
    except _E_OV: extra = ()
    return base + [g for g in extra if is_dict(g) and gnin(g, "group", seen)]
def _exclusive(catalogue, rules, modid, *, name="", category=""):
    groups, (entries, _), excluded = _all_exclusive_groups(rules), _existing(catalogue), _QT21
    for item in groups:
        if ndict(item): continue
        members = {x for x in gt(item, "modids") if is_int(x)}
        inst_names = {cf(x) for x in gt(item, "mod_names")}
        matches = modid in members
        if not matches and nrx(excluded, name):
            try: matches = bool(_rs(item.get("match_words") or r"(?!)", name, _RI) or _rs(item.get("category_words") or r"(?!)", str(category), _RI))
            except re.error: continue
        if not matches: continue
        present = [r.get("name") for r in entries if gt1(r, "enabled") and (gin(r, "modid", members) or cf(gs(r, "name")) in inst_names) and gne(r,
                "modid", modid)]
        if present: return item.get("group", "exclusive"), present[:5]
    return None, []
def _exclusive_hard(rules, group, modid):
    return any(is_dict(i) and geq(i, "group", group) and gis(i, "hard")
               and is_int(modid) and modid in gt(i, "modids") for i in _all_exclusive_groups(rules))
def exclusive_conflicts(rules, rows):
    found = []
    for item in _all_exclusive_groups(rules):
        sides = item.get("hard_sides") if is_dict(item) and gis(item, "hard") else None
        if nlist(sides): continue
        hit = [names for side in sides for ids in [{x for x in side if is_int(x)} if is_list(side) else set()]
                for names in [[r.get("name") for r in rows if is_dict(r) and gt1(r, "enabled") and gin(r, "modid", ids)]] if names]
        if lge(hit, 2): ap(found, item.get("group", "exclusive"), gs(item, "reason"), [n for ns in hit for n in ns])
    return found
def _reason(row, message, verdict=None):
    blocking = row.setdefault("blocking", [])
    if message.startswith(_QT20) and message not in blocking:
        blocking.append(message)
    if message not in row["reasons"]:
        if llt(row["reasons"], 5): vapp(row, "reasons", message)
        elif verdict in _QT19: row["reasons"][-1] = message
    order = mk('ACCEPT REVIEW NEEDS_CHOICE UPDATE_AVAILABLE ALREADY_INSTALLED REJECT UNSUPPORTED_SOURCE', 0, 1, 2, 3, 3, 4, 4)
    if verdict and vge(order, verdict, order[row["verdict"]]): row["verdict"] = verdict
    return row
def _describe(row, info, fallback): row.update(name=str(info.get("name") or fallback), **{k: info.get(k) for k in _QT18})
def _row_from_source(parsed, info, chosen, manifest):
    from modops_sort import entry_category
    name = str(info.get("name") or parsed.get("repo") or "")
    _c0 = chosen.get
    ver = str(_c0("version") or info.get("version") or "")
    name, plugs = name if not ver or ver in name else f"{name} {ver}", manifest["plugins"]
    row = mk('name kind version file_name file_version plugins light category requires cht runtime_evidence why sources archive', name, parsed["kind"],
            ver, str(gstr(chosen, "name")), ver, plugs, True if plugs and all(cf_end(p,
                    ".esl") for p in plugs) else False if plugs else None, entry_category({"name": name}), [
                            ], None, "metadata only; installed headers unverified", "added by owner URL " + dt.date.today().isoformat(), [
                                    parsed["canonical"]], "")
    if veq(parsed, "kind", "nexus"):
        row.update(modid=parsed["modid"], fileid=chosen["fileId"], **({"size_bytes": int(size)} if (size := gs_s(chosen, "sizeInBytes")).isdecimal() else {}))
        vapp(row, "sources", f"{parsed['canonical']}?tab=files&file_id={chosen['fileId']}")
    else:
        dig = text_of(_c0("digest"))
        if is_int(_c0("size")): row["size_bytes"] = chosen["size"]
        row.update(**({"repo": parsed["repo"], "tag": ver} if veq(parsed, "kind", "github") else {}),
            sha256=dig[7:].lower() if _rfm(r"sha256:[a-fA-F0-9]{64}",
            dig) else "", archive=text_of(_c0("name")), url=text_of(_c0("browser_download_url")))
    return row
def _check_dll_runtime(result, evidence, is_github=False):
    good = bool(OK_RUNTIME.search(evidence))
    bad = bool(BAD_RUNTIME.search(evidence))
    if good and bad: _reason(result, "GitHub DLL asset has mixed old/current runtime" if is_github else "selected DLL file mixes old and current runtime", "REVIEW")
    elif bad: _reason(result, "DLL legacy/VR-only" if is_github else "SKSE DLL supports only legacy or VR runtime", "REJECT")
    elif not good: _reason(result, "DLL runtime unverified" if is_github else "DLL runtime not proven; header gate after download", "REVIEW")
def screen_one(url, catalogue, *, nexus=nexus_metadata, github=github_metadata, rules=None, file_id=None, ctx=None, depth=0, visited=None, cache=None, additional_file=False, budget=None):
    import modops
    from modops_size import selected_size, tier_budget_table
    from modops_sources import requirement_modid
    parsed, cache, target_size = parse_url(url), {} if cache is None else cache, selected_size(ctx, catalogue)
    result = mk('url verdict tier name author version updated adult file_id files reasons blocking requires_modids also_needed manifest entry', url,
            "ACCEPT", target_size, "", "", "", None, None, None, [], [], [], [], [], None, None)
    if "verdict" in parsed: return _reason(result, parsed["reason"], parsed["verdict"])
    entries, ids = _existing(catalogue)
    if veq(parsed, "kind", "nexus"):
        modid, visited = parsed["modid"], set() if visited is None else set(visited)
        if modid in visited: return _reason(result, "cyclic requirement", "REVIEW")
        visited.add(modid)
        try:
            if ("nexus", modid) not in cache: cache[("nexus", modid)] = nexus(modid)
            info = cache[("nexus", modid)]
        except (modops.ModopsError, OSError, ValueError) as exc: return _reason(result, "Nexus metadata unavailable: " + type(exc).__name__, "REVIEW")
        _describe(result, info, f"Nexus {modid}")
        files = glist(info, "files")
        result["files"] = [mk('file_id name category version description',
            f.get("fileId"), f.get("name"), f.get("category"), f.get("version"), f.get("description"),
        ) for f in files if is_dict(f)]
        chosen, notes = choose_file(files, file_id if file_id is not None else parsed["fileid"])
        if chosen is None: return _reason(result, notes[0] if notes else "file choice required", "NEEDS_CHOICE")
        _k0 = chosen["fileId"]
        result["file_id"] = _k0
        _c0 = info.get
        idx = g2(info, "contents_by_file", _k0, _c0("contents"))
        if idx is None and nexus is nexus_metadata: idx = nexus_file_contents(modid, _k0)
        manifest = manifest_paths(idx)
        entry = {**_row_from_source(parsed, info, chosen, manifest), "tier": target_size}
        __import__("modops_sources").auto_wire_edges(entry, entries, paths=idx, manifest=manifest, wire_requires=False)
        result.update(manifest=manifest, entry=entry)
        if gis(chosen, "light_flag"): result["entry"]["light"] = True
        if not gf(info, "metadata_complete"): _reason(result, "mod name, author or metadata not fully verified", "REVIEW")
        if _c0("requirements_unverified"): _reason(result, "requirements metadata unavailable; cannot prove masters", "REVIEW")
        if nv(manifest, "known"): _reason(result, "archive contents unverified; inspect after owner download", "REVIEW")
        if foreign_page(info, chosen.get("name")): _reason(result, "translation page in another language", "REJECT")
        if gis(info, "adult"): _reason(result, "adult content requires review", "REVIEW")
        fkey = f"{modid}:{_k0}"
        locks = _table(rules, "fomod_locks", {})
        if manifest["fomod"] and not (_table(rules, "fomod_choices", {}).get(fkey) or locks.get(fkey) or locks.get(vget(result, "entry", "name"))):
            _reason(result, "FOMOD choices need pinned options before install", "REVIEW")
        if manifest["dlls"]: _check_dll_runtime(result, j1((text_of(chosen.get(k)) for k in _QT17)))
        already = ids.get(modid)
        if additional_file and already is not None:
            if any(geq(e, "modid", modid) and geq(e, "fileid", _k0) for e in entries): return _reason(result,
                    "this Nexus file is already in the catalogue", "ALREADY_INSTALLED")
            already = None
            _reason(result, "additional file of an installed mod", None)
        if additional_file:
            flbl = str(chosen.get("name") or _k0)
            taken = {gcf(e, "name") for e in entries}
            nm = sub2(result, "entry", "name")
            if cfnin(flbl, nm.casefold()): nm = '{} - {} {}'.format(result['name'], flbl, gstr(chosen, 'version')).strip()
            result["entry"]["name"] = '{} (file {})'.format(nm, _k0) if cfin(nm, taken) else nm
        if already is not None:
            verdict = "UPDATE_AVAILABLE" if is_int(already.get("fileid")) and vlt(already, "fileid", _k0) else "ALREADY_INSTALLED"
            return _reason(result, "mod already installed; use update" if verdict == "UPDATE_AVAILABLE" else "Nexus mod ID already in catalogue", verdict)
        group, prior = (None, []) if additional_file else _exclusive(catalogue, rules, modid, name=result["name"],
                category=_c0("category") or _c0("categories") or "")
        if prior: _reason(result, 'exclusive {}: replaces {}'.format(group, jc(prior)), "REJECT" if _exclusive_hard(rules, group, modid) else "REVIEW")
        for opp_grp, _, opp in exclusive_conflicts(rules, [*entries, {"name": "", "modid": modid}]):
            if "" in opp: _reason(result, 'exclusive {}: incompatible with {}'.format(opp_grp, jc(filter(None, opp))), "REJECT")
        owners = {p.casefold(): e["name"] for e in entries for p in gl(e, "plugins") if is_text(p) and gnin(e, "kind", _QT16)}
        collision = [p for p in manifest["plugins"] if cfin(p, owners)]
        if 2 * len(collision) < vl(manifest, "plugins"):  # a resource plugin that several mods of one author bring: the installed one stays its owner
            result["entry"]["plugins"] = [p for p in sub2(result, "entry", "plugins") if p not in collision]
            result["entry"]["requires"] += sorted({owners[p.casefold()] for p in collision})
        elif collision: _reason(result, "duplicate plugin " + jc(collision[:4]), "REJECT")
        for dep in () if additional_file else glist(info, "requirements"):  # page requirements belong to the page, not to one extra file
            if ndict(dep): continue
            depid = requirement_modid(dep)
            if is_int(depid) and depid > 0 and depid not in result["requires_modids"]: vapp(result, "requires_modids", depid)
            if is_int(depid) and depid > 0 and ng(dep, "externalRequirement"):
                provided, provider = _provided_requirement(catalogue, rules, depid, target_size)
                if provided:
                    if provider: sub2(result, "entry", "requires").append(provider)
                elif depid in ids:
                    unavail = _requirement_unavailable(ids[depid], target_size)
                    if unavail: _reason(result, 'required Nexus mod {} is in the catalogue but {}'.format(depid, unavail), "REVIEW")
                    else: sub2(result, "entry", "requires").append(sub2(ids, depid, "name"))
                elif depth >= 2:
                    vapp(result, "also_needed", {"modid": depid, "verdict": "REVIEW"})
                    _reason(result, "requirement recursion >2 needs review", "REVIEW")
                else:
                    sub = screen_one(f"https://www.nexusmods.com/skyrimspecialedition/mods/{depid}", catalogue, nexus=nexus, github=github, rules=rules, ctx=ctx, depth=depth + 1, visited=visited, cache=cache, budget=budget)
                    vapp(result, "also_needed", sub)
                    if veq(sub, "verdict", "ACCEPT") and sub["entry"]: sub2(result, "entry", "requires").append(sub2(sub, "entry", "name"))
                    else: _reason(result, f"required Nexus mod {depid} not accepted", "REVIEW")
            elif gcf(dep, "dlcName") in BASE_DLC or _provided_offsite(rules, dep): continue
            else:
                vapp(result, "also_needed", {"name": dep.get("name", "external/DLC"), "verdict": "REVIEW"})
                _reason(result, "off-site or DLC requirement", "REVIEW")
        _reason(result, "CHT by fill pipeline; translation unverified", None)
    else:
        try: info = github(parsed["repo"], parsed.get("tag"))
        except (modops.ModopsError, OSError, ValueError) as exc: return _reason(result, "GitHub metadata unavailable: " + type(exc).__name__, "REVIEW")
        _describe(result, info, parsed["repo"])
        if any(gcf(e, "repo") == cfk(parsed, "repo") for e in entries): return _reason(result, "GitHub repository already installed",
            "ALREADY_INSTALLED")
        files = [f for f in glist(info, "files") if is_dict(f) and extl(Path(gs(f, "name"))) in _QT15]
        result["files"] = [{"name": f.get("name"), "digest": f.get("digest")} for f in files]
        if lne(files, 1): return _reason(result, "GitHub release needs one unambiguous archive", "NEEDS_CHOICE")
        chosen = files[0]
        manifest = manifest_paths(info.get("contents"))
        entry = {**_row_from_source(parsed, info, chosen, manifest), "tier": target_size}
        __import__("modops_sources").auto_wire_edges(entry, entries, paths=info.get("contents"), manifest=manifest, wire_requires=False)
        result.update(manifest=manifest, entry=entry)
        if ng(result["entry"], "sha256"): _reason(result, "publisher SHA256 missing; cannot be added until the release publishes a SHA256", "REVIEW")
        if nv(manifest, "known"): _reason(result, "archive contents unverified", "REVIEW")
        if manifest["dlls"]: _check_dll_runtime(result, j1((text_of(chosen.get(k)) for k in _QT941)) + " " + text_of(info.get("version")),
            is_github=True)
    if result["entry"] and vin(result, "verdict", _QT1):
        if not (known_m := g2(result, "manifest", "known")): _reason(result, "plugin count unknown; budget assumes 1 full", "REVIEW")
        table = budget([result["entry"]]) if budget else tier_budget_table({**catalogue, "entries": list(gt(catalogue, "entries")) + [result["entry"]]},
                ctx=ctx, max_size=target_size)
        overflow = next((r for r in table if r["over"]), None)
        assumed = 0 if known_m else 1
        if overflow is None and table and sub2(table, -1, "full") + assumed > sub2(table, -1, "full_limit"): overflow = {**table[-1],
                "full": sub2(table, -1, "full") + assumed}
        if overflow:
            _reason(result,
                    'capacity exceeded at selected size {}: full {}/{}, light {}/{}; no higher tier can bypass fixed plugin limits; verify '
                        'installed headers or select an ESL/pluginless variant'.format(target_size, overflow['full'], overflow['full_limit'],
                        overflow['light'], overflow['light_limit']), "REJECT")
    return result
def screen_urls(urls, catalogue, **kwargs):
    cache = {}
    rows = {}
    for url in urls:
        row = screen_one(url, catalogue, cache=cache, **kwargs)
        if row.get("entry") and veq(row["entry"], "kind", "nexus"): row["url"] = parse_url(url)["canonical"]
        rows.setdefault(selection_key(row), row)
    return list(rows.values())
def screened_rows(results):  # each mod once, after what it needs
    rows = {}
    def walk(row):
        for dep in gseq(row, "also_needed"): walk(dep)
        if gno(row, "entry") or ng(row, "url"): return
        upd_k(row, 'selection_key kind tier', selection_key(row), row.get("kind") or "mod", vget(row, "entry", "tier", row.get("tier")))
        rows.setdefault(row["selection_key"], row)
    for res in results: walk(res)
    return list(rows.values())
def pending_nexus_click_entries(page):  # the state file beside the page is the record
    import modops_owner_click as owner_click
    return [{**e, "pending": True} for e in gseq(owner_click.load_state(Path(page).parent), "required") if is_dict(e)] if isf(page) else []
def _selected_entry(row):
    src = row["entry"]
    entry = {k: v for k, v in src.items() if k in ENTRY_FIELDS}
    parsed = parse_url(row.get("url"))
    if "verdict" in parsed or vne(parsed, "kind", entry.get("kind")): raise _error("report source identity is inconsistent")
    if veq(parsed, "kind", "nexus"):
        if nint(fid := entry.get("fileid")) or fid <= 0 or gne(entry, "modid", parsed["modid"]) or gnin(row, "file_id",
                (None, fid)): raise _error("Nexus report file ID/source identity changed")
    elif veq(parsed, "kind", "github"):
        repo = text_of(entry.get("repo"))
        tag, archive = gg(entry, 'tag archive')
        if cfne(repo, cfk(parsed, "repo")): raise _error("GitHub report repository changed")
        if ntext(tag) or not tag or ntext(archive) or not archive or archive in _QT938 or "/" in archive or "\\" in archive: raise _error(
                "GitHub archive tag/asset unverified")
        if gne(entry, "url",
                'https://github.com/{}/releases/download/{}/{}'.format(repo, _uquote(tag, safe=''),
                        _uquote(archive, safe=''))) or not _rfull(r"[a-f0-9]{64}",
                                str(gstr(entry, "sha256"))): raise _error("GitHub archive host/repo/hash unverified")
    elif not _rfull(r"[a-f0-9]{64}", str(gstr(src, "sha256"))) or vne(parsed, "canonical",
            'archive:{}/{}'.format(src['sha256'], src.get('archive'))): raise _error("archive source changed since the check")
    return entry
def apply_selected(ctx, catalogue, results, *, include_review=False, selected_keys=None, budget=None):
    import modops
    from modops_size import selected_size
    target_size = selected_size(ctx, catalogue)
    selected_set = {selection_key(r) for r in results if r.get("entry") and geq(r, "verdict",
            "ACCEPT") and r.get("url")} if selected_keys is None else set(selected_keys)
    if selected_keys is not None and not selected_set: raise _error("add requires unique explicitly selected report rows")
    visible = screened_rows(results)
    if selected_set - {r["selection_key"] for r in visible if r.get("entry") and r.get("selection_key")}: raise _error("selected report row/file ID no longer exists")
    chosen = []
    for row in visible:
        key = row.get("selection_key")
        if not key or key not in selected_set: continue
        if vnin(row, "verdict", _QT1): raise _error("selected row was not eligible: " + key)
        if veq(row, "verdict", "REVIEW") and not include_review: raise _error("REVIEW row requires explicit --include-review: " + key)
        chosen.append(row)
    if not (new_entries := [_selected_entry(row) for row in chosen]): return mk('applied backup manual_page size', [], None, None, target_size)
    cat_entries = [e for e in gt(catalogue, "entries") if is_dict(e)]
    sel_ids = {vget(r, "entry", "modid") for r in chosen if is_int(vget(r, "entry", "modid"))}
    inst_ids = {e["modid"] for e in cat_entries if is_int(e.get("modid")) and vgt(e, "modid", 0) and _requirement_unavailable(e, target_size) is None}
    rules = getattr(ctx, "rules", {}) or {}
    table = _table(rules, "provided_requirements", {})
    inst_ids |= {int(k) for k in (table if is_dict(table) else {}) if str(k).isdecimal() and _provided_requirement(catalogue, rules, int(k), target_size)[0]}
    for row, entry in zip(chosen, new_entries):
        missing = [m for m in gt(row, "requires_modids") if m not in sel_ids | inst_ids]
        if missing: raise _error('required Nexus dependency modid {} not ticked or enabled at the selected size for {}'.format(missing, sub2(row,
                'entry', 'name')))
        if any("requirements metadata unavailable" in str(r) for r in (glist(row, "blocking")) + (glist(row,
            "reasons"))): raise _error(f"requirements metadata unavailable for {sub2(row, 'entry', 'name')}")
        entry["tier"] = target_size
    try: updated, additions, _, budget = modops.grow_plan(catalogue, {"entries": new_entries}, ctx=ctx, measured=budget and budget(new_entries)[0])
    except modops.ModopsError as exc: raise _error('add at size {} failed its fixed budget/dependency gate: {}'.format(target_size, exc)) from exc
    unknown = sum(not g2(r, "manifest", "known", False) for r in chosen)
    policy = modops.plugin_budget_policy(catalogue)
    if budget["full"] + unknown > (limit := policy["hard_full"] - policy["reserve_full"]): raise _error(
            'add selected size {} exceeds fixed plugin budget: full {}/{} (including {} assumed unknown-manifest full slots)'.format(target_size,
                    budget['full'] + unknown, limit, unknown))
    original = Path(ctx.catalogue)
    page = ctx.downloads / "modops-nexus-click.html"
    backup = original.with_name('{}.backup-{}-{}'.format(original.name, modops.now(), os.urandom(3).hex()))
    try: pending = pending_nexus_click_entries(page)
    except _E_OV as exc: raise _error("cannot safely merge existing owner-click page") from exc
    shutil.copy2(original, backup)
    old_page = page.read_bytes() if isf(page) else None
    nexus = [e for e in additions if geq(e, "kind", "nexus")]
    try:
        modops.write_catalogue(original, updated)
        if nexus or pending:
            import modops_owner_click as owner_click
            owner_click.write_page_with_state(ctx, pending + nexus)
    except BaseException:
        shutil.copy2(backup, original)
        if old_page is not None: modops.atomic_replace_bytes(page, old_page)
        elif isf(page): page.unlink()
        raise
    return mk('applied backup manual_page size', [e["name"] for e in additions], str(backup), str(page) if pending or nexus else None, target_size)
# One question, one answer: does this mod fit my list? Facts first, then System One and Claude for what facts leave open.
REPO_ROOT = Path(__file__).resolve().parents[1]
JUDGE = read_json(REPO_ROOT / 'config/add-rules.json')
ARCHIVES = _QT14
SAY = dict(JUDGE["zh"])
DATA_PATH = _rcomp(rf"(?:^|/)((?:{JUDGE['folders']})/.+)$", _RI)
def speak(ctx): return SAY.update(JUDGE["en" if getattr(ctx, "lang", "zh") == "en" else "zh"]) or SAY["en"]  # 1: English
def reason(start): return next(r[1 + SAY["en"]] for r in JUDGE["refuse"] if veq(r, 0, start))
def listed(names): return SAY["between"].join(names)
class Verdict(Exception): """(kind, name or reason, sentence): nothing later can change it."""
def file_rows(modid, fileid, *, raise_on_api_error=False):
    import modops
    part = (
        lambda k: 'p{}:modFileContents(filter:{{fileId:[{{value:{}}}],gameId:[{{value:1704}}]}},count:80,offset:{}){{totalCount '
            'nodes{{modId filePath fileSize}}}}'.format(k, int(fileid), 80 * k)
    )
    try:
        first = modops.nexus_query("query{" + part(0) + "}", {})["p0"]
        rows = list(first["nodes"])
        pages = -(-first["totalCount"] // 80)
        for i in range(1, min(pages, 41),
                10): rows += [n for p in modops.nexus_query("query{" + j1(map(part, range(i, min(i + 10, pages)))) + "}", {}).values() for n in p["nodes"]]
        if pages > 41: rows += nexus_file_contents(modid, fileid, raise_on_api_error=raise_on_api_error) or []
    except modops.ModopsError:
        if raise_on_api_error: raise
        return
    except _E_KTV: return
    return rows if rows and all(gs_s(r, "modId") == str(modid) for r in rows) else None
def archive_rows(ctx, path): return _listing(ctx, path, fmns(path))
@functools.lru_cache(256)
def _listing(ctx, path, _changed):
    import modops
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z: return [{"filePath": i.filename, "fileSize": i.file_size} for i in z.infolist() if nisd(i)]
    try: text = modops._run_7z(modops.ensure_7zip(ctx), ["l", "-slt", "-ba", "-sccUTF-8", "--", str(path)], path.name, "listing").replace("\r\n", "\n")
    except (modops.ModopsError, UnicodeError): raise Verdict("no", SAY["broken"]) from None
    fields = [dict(line.partition(" = ")[::2] for line in block.splitlines()) for block in text.split("\n\n")]
    return [{"filePath": sl(f["Path"]), "fileSize": f.get("Size")} for f in fields if f.get("Path") and gne(f, "Folder", "+") and nsw(gs(f, "Attributes"), "D")]
def data_paths(rows): return {(m[1] if (m := DATA_PATH.search(p)) else p.rsplit("/",
    1)[-1]).casefold(): int(gnum(r, "fileSize")) for r in rows for p in [sl(text_of(r.get("filePath")))]}
def _unpack(ctx, path, out, *names):
    import modops
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z: z.extractall(out, [i for i in z.infolist() if cf_end(i.filename, names)])
    else: modops._run_7z(modops.ensure_7zip(ctx), ["x", "-aoa", "-y", "-r", f"-o{out}", "--", str(path), *("*" + n for n in names)], path.name, "extraction")
def chosen_plugins(ctx, path, entry, rows, asked=()):
    import modops
    from modops_systemone import decide_fomod_choice
    active, fomod = functools.partial(modops.fomod_file_active, ctx), manifest_paths(rows)["fomod"]
    def decide(row, question):  # an open question counts with its first option
        if got := (ga(ctx, "_fomod_decider") or decide_fomod_choice)(row, question): return got
        asked.append(question["group_name"])
        return [sub2(question["candidates"], 0, "name")]
    with tempfile.TemporaryDirectory(prefix="modops-add-") as tmp:
        raw = Path(tmp, "raw")
        out = Path(tmp, "out")
        out.mkdir()
        for p in (modops.safe_target(raw, sl(r["filePath"])) for r in rows):
            mkdirs(p.parent)
            if fomod: p.touch()
        try:
            _unpack(ctx, path, raw, ".esp", ".esm", ".esl", "moduleconfig.xml")
            modops._assemble_decided(raw, out, ga(ctx, "rules") or {}, entry, decide, active_file=active,
                installed_file=lambda rel: active(rel) or modops.fomod_file_installed(ctx, rel))
            return {p.name: extl(p) == ".esl" or bool(modops._plugin_header(p)["flags"] & 0x200) for p in out.iterdir() if extl(p) in _QT6}
        except (modops.ModopsError, OSError, ValueError, struct.error): return
def dlls_run(ctx, path):  # the real headers: False when no SKSE plugin in the archive accepts this game
    from modops_stability import parse_skse_version
    with tempfile.TemporaryDirectory(prefix="modops-add-") as tmp:
        _unpack(ctx, path, tmp, ".dll")
        seen = [r for r in map(parse_skse_version, Path(tmp).rglob("*.dll")) if ng(r, "skse_exports_absent")]
    return not seen or any(r["compatible"] for r in seen)
def find_source(ctx, text, search):
    import modops
    text = strip_s(text).strip('"')
    if _QR112.match(text):
        if text.lower().startswith("file:"):
            u = urllib.parse.urlsplit(text)
            raw_p = _unq(u.path + (f"#{u.fragment}" if u.fragment else ""))
            path = Path(f"//{u.netloc}{raw_p}") if u.netloc and cfne(u.netloc,
                    "localhost") else Path(raw_p.lstrip("/") if re.match(r"^/[a-zA-Z]:", raw_p) else raw_p)
        else: path = Path(text)
        if nisf(path) or extl(path) not in ARCHIVES: raise Verdict("no", SAY["missing"])
        try: hit = next(iter(modops.nexus_hash_batch([d := hash_file(path, "md5")])[d]), None)
        except modops.ModopsError: raise Verdict("busy", reason("Nexus metadata")) from None
        if hit: return parse_url('https://www.nexusmods.com/skyrimspecialedition/mods/{}?file_id={}'.format(hit['modId'], hit['fileId'])), path
        return parse_url('archive:{}/{}'.format(hash_file(path), path.name)), path
    if m := _QR114.search(text):
        game, kind, mid = (m[i] or m[i + 3] for i in _QT13)
        if kind.lower() == "collections": raise Verdict("no", SAY["collection"])
        if game.lower() not in _QT12: raise Verdict("no", SAY["oldrim" if game.lower() == "skyrim" else "other_game"])
        fid = _QR115.search(text)
        return parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}" + (f"?file_id={fid[1]}" if fid else "")), None
    if m := _QR116.search(text):
        parsed = parse_url('https://github.com/{}/{}'.format(m[1], m[2].removesuffix('.git')) + (f"/releases/tag/{m[3]}" if m[3] else ""))
        if "verdict" not in parsed: return {**parsed, "asset": _unq(m[4] or "")}, None
    if "://" in text or _QR117.match(text): raise Verdict("no", SAY["site"], SAY["site_hint"])
    from modops_size import subject
    from modops_sources import _VER, _norm_title
    from modops_sort import _ADDON
    clean = _QR118.sub(" ", text).strip()
    normed = _QR119.sub(" ", _rsub(r"[:\u2019'`_-]+", " ", _SEARCH_NOISE.sub(" ", _VER.sub("", clean)))).strip()
    words = [w for w in normed.split() if lge(w, 3)]
    queries = uniq((q for q in (clean, _VER.sub("", clean).strip(), normed, j1(words[:2]) if lge(words, 3) else "") if lgt(q, 2)))
    found = []
    try:
        for q in queries:
            if found := search(q): break
    except modops.ModopsError: raise Verdict("busy", reason("Nexus metadata")) from None
    if (qtoks := set(_QR120.findall(clean.casefold()))): found = [n for n in found if qtoks & set(_QR120.findall(gcf(n, "name")))] or found
    def _rank(n):
        nm = text_of(n.get("name"))
        ntoks = set(_QR120.findall(nm.casefold()))
        exact = _norm_title(nm) == _norm_title(clean) or (leq(qtoks, 1) and qtoks <= ntoks and nrx(_ADDON, nm))
        return (exact, (len(qtoks & ntoks) / max(1, len(qtoks))) >= 1.0, nrx(_ADDON, nm), gnum(n, "endorsements"), -len(subject(nm) - subject(clean)))
    best = max(found, key=_rank, default=None)
    if best is None: raise Verdict("no", SAY["not_found"], SAY["not_found_hint"])
    return parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{best['modId']}"), None
def overlaps(root, mods, paths):
    tree = {}
    hits = {}
    for p in paths:
        *dirs, leaf = p.split("/")
        node = tree
        for d in dirs: node = node.setdefault(d, {})
        add_s(node, "", leaf)
    def walk(node, rel, left):
        for m in left if "" in node else ():
            with contextlib.suppress(OSError): (same := node[""] & {n.casefold() for n in os.listdir(_pjoin(root, m, rel))}) and hits.setdefault(m,
                    set()).update(rel + n for n in same)
        for d, sub in node.items():
            if d and (kept := [m for m in left if os.path.isdir(_pjoin(root, m, rel, d))]): walk(sub, f"{rel}{d}/", kept)
    walk(tree, "", list(mods))
    return hits
def _budget(ctx, catalogue, lights):
    import modops
    cap = og(read_json_or(pf(ctx, "modops-capacity.json")), "budget_measurement")
    policy = modops.plugin_budget_policy(catalogue)
    if ndict(cap): return  # nothing measured yet: the list is small and is measured when the mod is taken in
    def names(rows): return {p.casefold() for e in rows for p in gseq(e, "plugins")}
    rows, new = [e for e in catalogue["entries"] if running(e)], [e for e in catalogue["entries"] if running(e) and nisd(mp(ctx, e["name"]))]
    gone = names(e for e in catalogue["entries"] if not running(e)) - names(rows)
    lights = {**{p.casefold(): on for job in gseq(read_json_or(pf(ctx, STATE)) or {}, "pending") for p, on in (gmap(job, "lights")).items()},
        **{p.casefold(): on for p, on in lights.items()}}
    def table(entries):
        now = {n: False for n in lights if not n.endswith(_QT939)} | {n: r["light"] for r in gseq(cap,
            "measured_plugin_classes") if (n := cfk(r, "plugin")) not in gone}
        for e in (*new, *entries):
            for p in names([e]): now.setdefault(p, lights.get(p, gis(e, "light") or p.endswith(".esl")))
        light = sum(now.values())
        row = mku(cap, 'full light full_limit light_limit', len(now) - light + g0(cap, "recorded_full"), light + g0(cap, "recorded_light"),
                policy["hard_full"] - policy["reserve_full"], policy["light"])
        return [{**row, "over": vgt(row, "full", row["full_limit"]) or vgt(row, "light", row["light_limit"])}]
    return table
def running(e): return gt1(e, "enabled") and ng(e, "profile_disabled")
def mentions(text, active, modid):
    import modops_sources as src
    said = {}
    no = []
    above = ""
    for raw in _QR121.split(text_of(text)):
        line = j1(_QR122.sub("", raw).split())
        links = {int(n) for n in _QR123.findall(raw)} - {modid}
        bad = line if _rs(JUDGE["forbids"], line) and not _rs(JUDGE["allows"], line) else ""
        for e in active:
            _c0 = e["name"]
            name = src._VER.sub("", _c0)
            if gin(e, "modid", links) or lgt(name, 4) and name in line and _rs(rf"(?<!\w){_resc(name)}(?!\w)", line):
                said.setdefault(_c0, f"{above} {line}".strip()[:240])
                if bad or above: no.append(_c0)
        above = line if bad.endswith(":") else "" if "[/list" in raw else above
    return said, uniq(no)
def loot_says(ctx, catalogue, plugins):  # (mods it calls incompatible, patches it asks for) with these plugins next to ours
    import modops_bashtags as B, modops_compat_patches as cpp
    try: masters = B.load_masterlist(Path(ctx.tools, 'loot-data/games/Skyrim Special Edition/masterlist.yaml'))
    except _E_OV: return [], []
    order, new, owner = [*active_plugins_list(ctx.profile_dir), *plugins], {p.casefold() for p in plugins}, cpp.catalogue_index(catalogue)[0]
    report = cpp.build_report(masters, order, {}, B.ConditionContext(active=order), catalogue)
    def about(*names): return new & {cf(n) for n in names}
    bad = [n for r in report["rows"] if r.get("both_active") and about(r["plugin"], r["incompatible_with"]) for n in (r["plugin"],
            r["incompatible_with"]) if cfnin(n, new)]
    return uniq((g2(owner, n.casefold(),
            "name") or n for n in bad)), uniq((c["file_hint"] for c in report["candidates"] if _rfull(r"[^\\*?|]{3,}\.es[mpl]", vs(c,
                    "file_hint")) and about(c["trigger_plugin"], *c["target_plugins"])))
def second_opinion(name, info, near, settled=False, profile_dir=None):
    import modops_models as models
    from modops_systemone import ask
    about = f"{name}: {gstr(info, 'summary')}"[:400]
    data = mk('name summary page category installed mentioned',
        name, info.get("summary"), _rsub(r"\[[^\]]*\]|<[^>]*>|\s+", " ", text_of(info.get("description")))[:1500], info.get("nexus_category"), near,
        gmap(info, "mentioned"),
    )
    def local():
        if settled: return {}, False
        said = {n: a["choice"] for n in near[:2] if (a := ask("same_function", {"new": about, "installed": n}))}
        return said, gb(info, "summary") and geq(ask("fits_list", {"new": about}) or {}, "choice", "no")
    up = models._port_open(models._nemotron_port())
    with ThreadPoolExecutor(1) as pool:
        text = pool.submit(models.run, "triage", JUDGE["prompt"].replace("LANGUAGE", SAY["language"]) + json.dumps(data, ensure_ascii=False), timeout=90, profile_dir=profile_dir)
        said, doubt = local() if up else ({}, False)
    got = got if is_dict(got := text.result().get("answer")) else {}
    forbids = [n for n in got.pop("forbids", None) or () if n in data["mentioned"]]
    got = {k: strip_s(v)[:120] for k, v in got.items()}
    if not up and not got: said, doubt = local()
    got = {k: v for k, v in got.items() if k not in _QT11 or bool(CJK.search(v)) != bool(SAY["en"]) and v and not (settled and k == "warn")}
    same = next((n for n, c in said.items() if c == "yes"), None) or (got.get("same") if gin(got, "same", near) and gne(said, got["same"], "no") else None)
    return {"warn": SAY["doubt"] if doubt else "", **got, "same": same, "forbids": forbids}
_AM = qa_table("add_msg")
_ADD_MSG = {k: tuple(v) for k, v in vit(_AM, "messages")}
_QUEST_OVERLAP_CATS = frozenset(_AM["quest_overlap_cats"])
def _amsg(key): return sub2(_ADD_MSG, key, SAY["en"])
def _is_patch_hub(entry):
    return lgt(gseq(entry, "patch_for"), 2) or bool(_PATCH_HUB_RX.search(text_of(entry.get("name"))))
def _replace_cascade(active, roots):
    import modops_sources as src
    if not (root_cf := {cf(n) for n in roots if n}): return []
    dead_cf = set(root_cf)
    changed = True
    while changed:
        changed = False
        dead_mids = {e["modid"] for e in active if cfin(e["name"], dead_cf) and is_int(e.get("modid")) and vgt(e, "modid", 0)}
        dead_bases = []
        for e in active:
            if cfnin(e["name"], dead_cf): continue
            base = src._VER.sub("", e["name"]).strip()
            for cand in (base, vstrip(base.split(" - "), 0), _QR126.sub(" qe", base)):
                if lge(cand, 10): dead_bases.append(cand.casefold())
        dead_stems = {stemcf(Path(p)) for e in active if cfin(e["name"], dead_cf)
                      for p in (gseq(e, "plugins")) if lge(Path(p).stem, 7)}
        for e in active:
            nm = e["name"]
            nm_cf = cfk(e, "name")
            if nm_cf in dead_cf or _is_patch_hub(e): continue
            req_cf = {cf(x) for x in (gseq(e, "requires")) if x}
            pf_cf = {cf(x) for x in (gseq(e, "patch_for")) if x}
            is_addon = bool(ADDON.search(nm) or CHINESE.search(nm) or geq(e, "kind", "translation") or pf_cf)
            hit = ((req_cf and req_cf <= dead_cf) or (pf_cf and pf_cf <= dead_cf) or (is_addon and bool((req_cf | pf_cf) & dead_cf)))
            if not hit and not req_cf and not pf_cf and is_addon:
                hit = (is_int(e.get("modid")) and vin(e, "modid", dead_mids)) or any(b in nm_cf for b in dead_bases) or any(s in nm_cf for s in dead_stems)
            if hit:
                dead_cf.add(nm_cf)
                changed = True
    return [e["name"] for e in active if cfin(e["name"], dead_cf - root_cf)]
def _worldspace_conflicts(active, files, hits, nx_cat, entry_cat):
    import modops_sources as src
    is_quest = str(entry_cat).startswith("9 ") or str(nx_cat) in _QUEST_OVERLAP_CATS
    by_name = {e["name"]: e for e in active}
    found = []
    for mod, shared in hits.items():
        if mod not in by_name or _is_patch_hub(by_name[mod]) or ADDON.search(mod) or CHINESE.search(mod): continue
        ws_hit = any((m := src._WS_PATH.search(p)) and cfnin(m[1] or m[2] or "", src._VANILLA_WS) for p in shared)
        dlg_hit = any(p.startswith(_QT10) for p in shared)
        pex_hit = is_quest and text_of(vget(by_name, mod, "category")).startswith("9 ") and sum(p.endswith(".pex") for p in shared) >= 3
        if ws_hit or dlg_hit or pex_hit: found.append(mod)
    return uniq(found)
def check(ctx, catalogue, text, *, replace=False, replace_targets=None, **sources):
    card = mk('kind verdict title zh replaces adds clicks disk_mb vram_mb new_game minutes token', "no", "",
            re.sub(r"(?i)^[a-z]:.*[\\/]", "", strip_s(text).strip('"'))[:120], [], [], [], 0, None, None, False, None, None)
    speak(ctx)
    plan = mk('rows drop archive decision reason_code replaces cascade_disable allow_replace',
        [], [], None, "REJECT", None, [], [], bool(replace),
    )
    try: card["kind"], name = _judge(ctx, catalogue, text, card, plan, replace=replace, replace_targets=replace_targets, **sources), ""
    except Verdict as end: card["kind"], name = end.args[0], (card["zh"].extend(end.args[2:]) or end.args[1])
    if vin(card, "kind", _QT9): upd_k(card, 'replaces adds clicks disk_mb vram_mb', [], [], 0, None, None)
    plan["decision"] = "REPLACE" if veq(card, "kind", "replaces") else "ACCEPT" if vin(card, "kind", _QT8) else "REJECT"
    name = jc(card["replaces"]) if veq(card, "kind", "replaces") else gs(plan, "patches") if veq(card, "kind", "patched") else name
    card["verdict"] = SAY[card["kind"]].format(name)
    if veq(card, "kind", "busy"): card["kind"] = "no"
    if llt(card["zh"], 2): card["zh"] = [*(card["zh"] or [SAY["no_what"].format(card["title"])]), SAY["kept"]]
    return card, plan
def _judge(ctx, catalogue, text, card, plan, *, nexus=nexus_metadata, github=github_metadata, contents=file_rows,
           search=None, opinion=second_opinion, replace=False, replace_targets=None):
    import modops, modops_requirements as reqs, modops_size as size, modops_sources as src
    parsed, path = find_source(ctx, text, search or (lambda t: src._gql_category_mods(modops.nexus_query, None, term=t, count=20, include_adult=True)))
    if "verdict" in parsed: raise Verdict("no", SAY["site"], SAY["site_hint"])
    if veq(parsed, "kind", "github"):
        try: found = dict(github(parsed["repo"], parsed.get("tag")))
        except (modops.ModopsError, OSError, ValueError): raise Verdict("busy", reason("GitHub metadata")) from None
        parsed.update(repo=found.get("repo") or parsed["repo"], canonical=parsed["canonical"].replace(parsed["repo"], found.get("repo") or parsed["repo"]))
    nx, (entries, _), zh, plan["archive"], infos = veq(parsed, "kind", "nexus"), _existing(catalogue), card["zh"], str(path) if path else None, {}
    held = [e for e in entries if (vin(parsed, "modid", (e.get("modid"), *(gseq(e, "nexus_alias_modids")))) if nx else gcf(e, "repo") == gs(parsed,
            "repo").casefold())]
    on, active = [e for e in held if running(e)], [e for e in entries if running(e)]
    root = mp(ctx)
    lights = {}
    arcs = {}
    questions = []
    waiting = {e["name"]: e for e in active if e.get("modid") and nisd(root / e["name"])}
    def history(e): return next(r for r in JUDGE["excluded"] if _rs(r[0], str(e.get("exclude_reason") or e.get("evicted") or e.get("disabled_reason") or "")))
    alone = [e for e in entries if not running(e) and e.get("modid") and vin(history(e), 1, _QT7)]  # refused without its partner
    _k0 = parsed.get("modid")
    here = src._dl_index(ctx, [_k0, *(e["modid"] for e in (*waiting.values(), *alone))])["by_id"]
    again = [e for e in alone if vin(e, "modid", {m for m, _ in here})]
    ctx._selected_rows, ctx._fomod_tops = active, None  # a FOMOD sees the list as it will be
    inside = {n: data_paths(archive_rows(ctx, arc)) for n, e in waiting.items() if (arc := here.get((e["modid"], e.get("fileid"))))}
    def share(paths):  # {mod: the paths it has too}, mods that only wait for their installation included
        both = {n: same for n, theirs in inside.items() if (same := set(paths) & set(theirs))}
        return {**overlaps(root, [e["name"] for e in active if gne(e, "kind", "generated")], paths), **both}
    tier, known = src._resolve_texture_tier(ctx) or "2K", {k for e in active for k in src._idents(e)}
    def only_vr(text): return bool(reqs._different_runtime(text)) and nrx(_QR128, text)
    def wanted(req):  # what the page really needs and the list does not have under another name
        mid = src.requirement_modid(req)
        name = str(req.get("modName") or req.get("name") or "")
        met = any(reqs._requirement_in_group(mid, name, g) and any(reqs._declared_group_member(e, g) for e in active) for g in reqs._KNOWN_ALTERNATIVES)
        return not (met or _rs(JUDGE["optional"],
            text_of(req.get("notes"))) or only_vr(name) or src._idents({"name": name}) & known and mid not in {e.get("modid") for e in active})
    def page(modid):
        info = infos[modid] = dict(nexus(modid))
        fid = parsed["fileid"] if nx and modid == parsed["modid"] else None
        if modid != parsed.get("modid"): here.update(src._dl_index(ctx, [modid])["by_id"])
        ready = [f for f in gseq(info, "files") if (modid, f.get("fileId")) in here]
        best = fid or (ready[0] if leq(ready, 1) else src._pick_main(ready or info.get("files"), tier) or {}).get("fileId")
        info["files"] = [{**f, "category": "MAIN" if geq(f, "fileId", best) else "OPTIONAL" if gs_s(f,
                "category").upper() in MAIN else f.get("category")} for f in gseq(info, "files")]
        info["asked"] = info.get("requirements")
        info["requirements"] = [r for r in gseq(info, "requirements") if wanted(r)]
        arc = arcs[modid] = path if fid and path else here.get((modid, best))
        rows = archive_rows(ctx, arc) if arc else contents(modid, best) if best else None
        info["contents_by_file"] = {best: only_chosen(arc, mk('name modid fileid tier', f"{info.get('name')} {info.get('version')}", modid, best,
                size.selected_size(ctx, catalogue)), rows)}
        return info
    def only_chosen(arc, entry, rows):
        if not arc or nv(manifest_paths(rows), "plugins") or (took := chosen_plugins(ctx, arc, entry, rows, questions)) is None: return rows
        lights.update(took)
        return [r for r in rows if not (n := sl(r["filePath"]).rsplit("/", 1)[-1]).lower().endswith(_QT6) or n in took]
    def release(repo, tag):
        info = mk('name version metadata_complete files',
            _rsub(r"(?:[-_ ]+v?\d[\d.]*)+$", "", path.stem), "", True,
            [{"name": path.name,
            "digest": f"sha256:{repo}"}],
        ) if veq(parsed, "kind", "direct") else found
        rank = lambda f: (veq(f, "name", parsed.get("asset")), bool(OK_RUNTIME.search(f["name"].replace("_", " "))),
                not src._bad_rt(f["name"].replace("_", " ")), not _rsearch(r"(?i)source|debug|pdb|vr\b", f["name"]), -vl(f, "name"))
        info["files"] = sk((f for f in gseq(info, "files") if src._safe_arc(f.get("name"))), rank)[-1:]
        for f in info["files"]:
            if not path and str(gstr(f, "digest")).startswith("sha256:") and (gnum(f,
                    "size")) < 1 << 30: plan["archive"] = str(modops.download_verified(f["browser_download_url"], Path(ctx.downloads) / f["name"],
                            f["digest"][7:]))
            _c0 = plan["archive"]
            if _c0: arcs[None], info["contents"] = Path(_c0), only_chosen(Path(_c0), {"name": info["name"], "tier": size.selected_size(ctx, catalogue)},
                    archive_rows(ctx, Path(_c0)))
        infos[repo] = info
        return info
    extra = nx and bool(on) and vnin(parsed, "fileid", (None, *(e.get("fileid") for e in on)))
    if on and not extra:
        info = {}
        with contextlib.suppress(modops.ModopsError): info = nexus(parsed["modid"]) if nx else {}
        card["title"], newest = info.get("name") or sub2(on, 0, "name"), g0(src._pick_main(info.get("files"), tier) or {}, "fileId")
        zh += [SAY["have_now"].format(sub2(on, 0, "name")),
                SAY["have_new"] if all(e.get("fileid") for e in on) and newest > max(e["fileid"] for e in on) else SAY["kept"]]
        raise Verdict("have", "")
    view = {**catalogue, "entries": [e for e in entries if e not in again and (e not in held or extra)]}
    row = screen_one(parsed["canonical"], view, nexus=page, github=release, rules=ga(ctx, "rules"), file_id=parsed.get("fileid"), ctx=ctx,
        additional_file=extra, budget=lambda _: [])
    info = gmap(infos, _k0 if nx else parsed["repo"])
    entry = row["entry"]
    reasons = [*row["blocking"], *row["reasons"]]
    name = card["title"] = entry["name"] if entry else row["name"] or card["title"]
    card["title"] += "" if not entry or vin(entry, "version", name) else " " + entry["version"]
    zh.append(SAY["what"].format(kind if SAY["en"] else sub2(JUDGE, "categories", kind)) if (kind := j1(gs_s(info,
            "nexus_category").split())) in JUDGE["categories"] else SAY["no_what"].format(name))
    if foreign(row["name"]) and (any(r.startswith("duplicate plugin") for r in reasons) or _rsearch(r"(?i)translat|traduc|перевод|locali[sz]",
            f"{row['name']} {info.get('summary')}")): raise Verdict("no", reason("translation page"))
    if twin := next((e["name"] for e in active if not (nx and e.get("modid")) and src._idents(e) & src._idents({"name": row["name"]})), None): raise Verdict("have", "", SAY["have_now"].format(twin))
    if geq(info, "nexus_category", "VR") or {"name": "Skyrim VR Required"} in (gseq(info,
        "tags")) or only_vr(f"{name} {gstr(info, 'summary')}"): raise Verdict("no", SAY["vr"])
    mine = {p.casefold() for p in gseq(entry or {}, "plugins")}
    twins = [e for e in view["entries"] if gnin(e, "kind", _QT942) and 2 * len(mine & {cf(p) for p in gseq(e, "plugins")}) >= max(1,
        len(mine))]  # one shared resource plugin of many is no second copy
    if owner := next((e["name"] for e in twins if running(e)), None): raise Verdict("have", "", SAY["same_plugin"].format(owner))
    for old in held if not on else ():
        why = str(old.get("exclude_reason") or old.get("evicted") or old.get("disabled_reason") or "")
        same_file = not nx or gin(old, "fileid", (None, row["file_id"]))
        _, kind, *said = history(old)
        if kind == "base" and {src.requirement_modid(r) for r in gseq(infos[parsed["modid"]], "asked")} & ({e.get("modid") for e in active} | {m for m,
            _ in here}) or "缺少" in why and any(f"「{e['name']}" in why for e in active): continue  # its base is here now
        if kind == "textures" and _dependents(active, [old["name"]]): continue
        winner = _QR132.search(why) if "取代" in why else None
        if winner or kind == "better": raise Verdict("better", winner[1] if winner else next((s for s in gseq(old,
            "superseded_by") if nsw(str(s), "evicted")), SAY["similar"]))
        if why and (kind in _QT5 or same_file): raise Verdict("no", why.split("：")[0].split("。")[0] if CJK.search(why) and nv(SAY, "en") else said[SAY["en"]])
    for start, *_ in JUDGE["refuse"]:
        if any(r.startswith(start) for r in reasons): raise Verdict("busy" if "metadata" in start else "no", reason(start), *([SAY["site_hint"]] if "SHA256" in start else ()))
    if opp := next((r for r in reasons if r.startswith("exclusive") and "incompatible with" in r), None):
        opp_names = [n.strip() for n in opp.partition("incompatible with ")[2].split(",") if n.strip()]
        if not replace: raise Verdict("better", opp.partition("incompatible with ")[2])
        replace_targets = [*(replace_targets or ()), *opp_names]
    raw_rows = row_files(info, row)
    files = data_paths(raw_rows)
    cand_q = mku(entry or {}, 'name summary description nexus_category tags file_paths dll_paths dlls',
        row["name"], gstr(info, "summary"), gstr(info, "description"), gstr(info, "nexus_category"), gseq(info, "tags"),
        [text_of(r.get("filePath")) for r in raw_rows if is_dict(r)] + list(files), [p for p in files if p.endswith(".dll")],
        bool(g2(row, "manifest", "dlls")),
    )
    gplugs = modops.implicit_game_plugins(ctx) if ga(ctx, "game") and isf(Path(ctx.game, "Skyrim.ccc")) else None
    has_excl_rep = any(r.startswith("exclusive") and ": replaces " in r for r in reasons)
    qcode = src.screen_candidate_quality(cand_q, active, texture_tier=tier, game_data_plugins=gplugs, allow_foreign_body=has_excl_rep)
    if qcode and qcode != "ORPHAN_PATCH":
        plan["reason_code"] = qcode
        raise Verdict("no", SAY["tool"] if qcode == "NON_MOD" else _amsg(_QMAP.get(qcode, "filler")))
    if files and nany(("/" in f or f.endswith(CONTENT_EXTENSIONS) for f in files)): raise Verdict("no",
            next(r[2 + SAY["en"]] for r in JUDGE["excluded"] if veq(r, 0, "ENB_ONLY")) if _rsearch(r"(?i)\benb\b|reshade", name) else SAY["tool"])
    added = [d for d in screened_rows([row]) if d.get("entry") and d is not row]
    for r in (row, *added):
        old, twin = _dlls(ctx, share, r, infos.get(vget(r, "entry", "modid")) or info, arcs.get(vget(r, "entry", "modid")), zh)
        if twin and r is row and nv(entry, "plugins"): raise Verdict("have", "", SAY["same_dll"].format(twin))
        if old: raise Verdict("no", SAY["bad_dll" if arcs else "old_dll"] if r is row else SAY["needs"].format(r["name"]))
    _needs(row, added, [e for e in entries if e not in again], size, zh, {m for m, _ in here},
        {str(src.requirement_modid(r)): r.get("modName") for i in infos.values() for r in gseq(i, "requirements")})
    if qcode == "ORPHAN_PATCH":
        pool = [*active, *(d["entry"] for d in added if d.get("entry"))]
        if src.screen_candidate_quality(cand_q, pool, texture_tier=tier, game_data_plugins=gplugs, allow_foreign_body=has_excl_rep) == "ORPHAN_PATCH":
            plan["reason_code"] = "ORPHAN_PATCH"
            raise Verdict("no", _amsg("orphan_patch"))
    plugins = entry["plugins"]
    bad, patches = loot_says(ctx, view, plugins) if plugins else ([], [])
    patch_rows = [] if extra or not nx else _page_patches(ctx, view, info, parsed, row, contents)
    patches = uniq([*(sub2(r, "entry", "name") for r in patch_rows), *(Path(p).stem for p in patches)])
    hits = share([f for f in files if "/" in f])
    info["mentioned"], no = mentions(info.get("description"), active, _k0)
    same, more = (([], []) if extra or ADDON.search(name) else _rivals(
        ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside, replace=replace, replace_targets=replace_targets))
    no = [n for n in dict.fromkeys([*no, *more]) if n not in entry["requires"]]
    swap = _yielding(active, uniq([*no, *same]), allow_replace=replace)
    cascade = _replace_cascade(active, swap) if swap else []
    if (all_off_cf := {n.casefold() for n in (*swap, *cascade)}):
        for k in _QT4:
            if entry.get(k): entry[k] = [x for x in entry[k] if cf(x) not in all_off_cf]
        rem = [e for e in active if cfnin(e["name"], all_off_cf)]
        src.auto_wire_edges(entry, rem, paths=row_files(info, row), manifest=row.get("manifest"), wire_requires=False)
    swap_cf = {n.casefold() for n in swap}
    card["replaces"] = [e["name"] for e in active if cfin(e["name"], swap_cf)]
    plan["replaces"], plan["cascade_disable"] = list(card["replaces"]), list(cascade)
    shared = sk(hits, lambda m: -vl(hits, m))
    if swap:
        dep_n = len(_dependents(active, swap))
        casc_txt = _amsg("replace_cascade").format(len(cascade), listed(cascade[:3])) if cascade else (SAY["swap_more"].format(dep_n) if dep_n else "")
        others = [n for n in swap if n not in no]
        change = (SAY["forbids"].format(listed(no)) if no else "") + (SAY["swap"].format(listed(others)) if others else "") + casc_txt
    else:
        change = SAY["patch"].format(listed(patches[:3])) if patches else (
            SAY["overlap"].format(listed(shared[:2]), len(set().union(*hits.values()))) if shared else SAY["side"])
    zh.insert(1, change)
    if questions: zh.insert(2, SAY["open"].format(listed(dict.fromkeys(questions))))
    upd_k(plan, 'rows lights drop patches', [row, *added, *patch_rows], lights, uniq((e["name"] for e in (*held, *twins,
        *(a for a in again if vin(a, "modid", {vget(d, "entry", "modid") for d in added}))) if not running(e))), jc(patches[:3]))
    lights.update({sub2(r, "entry", "name"): False for r in plan["rows"] if not g2(r, "manifest",
            "known")})  # an archive nobody has seen counts as one full plugin
    if table := _budget(ctx, {**view, "entries": [{**e, "enabled": False} if cfin(e["name"], all_off_cf) else e for e in view["entries"]]}, lights):
        plan["plugins"] = {k: v for k, v in vit(table([r["entry"] for r in plan["rows"]]), 0) if k in _QT3}
        if sub2(plan, "plugins", "full") > sub2(plan, "plugins", "full_limit") or sub2(plan, "plugins", "light") > sub2(plan, "plugins",
                "light_limit"): raise Verdict("no", SAY["limit"].format(**plan["plugins"]))
    _cost(ctx, catalogue, card, plan, files, infos, info, here)
    return "replaces" if swap else "patched" if patches else "fits"
def _dlls(ctx, share, row, info, archive, zh):
    native = {p.casefold(): p for r in row_files(info, row) if (m := DATA_PATH.search(sl(gs_s(r,
            "filePath")))) and _rfull(r"(?i)skse/plugins/[^/]+\.dll", p := m[1])}
    there = share(native)
    if (shared := set().union(*there.values()) & set(native)): vupd(row, "entry", dict.fromkeys(_QT135, sorted(native[p] for p in shared)))
    if leq(shared, len(native)): return False, next(iter(there), None)
    if archive: return not dlls_run(ctx, archive), None
    chosen = next((f for f in gseq(info, "files") if geq(f, "fileId", row["file_id"])), {})
    since = dt.datetime.fromisoformat(JUDGE["native_dll_since"] + "T00:00:00+00:00").timestamp()
    text = j1((str(v) for v in (chosen.get("name"), chosen.get("version"), info.get("summary"), info.get("description"))))
    zh.append(SAY["dll_later"])
    return int(chosen.get("date") or since) < since and nrx(_QR136, text), None
def row_files(info, row): return g2(info, "contents_by_file", row["file_id"]) or info.get("contents") or ()
def _dependents(active, names):
    ncf = {cf(n) for n in names}
    return [e["name"] for e in active if cfnin(e["name"], ncf)
            and (ncf & {cf(x) for x in (gseq(e, "requires"))})
            and not (ncf & {cf(x) for x in (gseq(e, "patch_for"))})]
def _needs(row, added, entries, size, zh, here, titles):
    base = [d["name"] for d in added if ADDON.search(row["name"]) and size.subject(d["name"]) & size.subject(row["name"]) and gnin(d["entry"], "modid", here)]
    if base: raise Verdict("no", SAY["base"].format(base[0]))
    if rival := next((d["name"] for d in added if any(r.startswith("exclusive") for r in d["reasons"])), None): raise Verdict("no", SAY["clash"].format(rival))
    off = {gs_s(e, "modid"): e["name"] for e in entries if not gt1(e, "enabled")}
    gone = [off.get(m[1], m[1]) for r in row["blocking"] if (m := _QR137.match(r))]
    gone += [d.get("name") or titles.get(vs(d, "url").rsplit("/", 1)[-1]) or d["url"] for d in row["also_needed"] if d.get("url") and (vin(d, "verdict",
            _QT943) or ng(d, "entry"))]
    if gone: raise Verdict("no", SAY["needs"].format(gone[0]))
    if outside := [d["name"] for d in row["also_needed"] if ng(d, "url") and d.get("name")]: zh.append(SAY["external"].format(listed(outside[:2])))
def _page_patches(ctx, view, info, parsed, row, contents):
    import modops_compat_patches as cpp
    targets = cpp._hub_targets(active_plugins_list(ctx.profile_dir), cpp.catalogue_index(view)[0])
    own = _rcomp(_resc(gs_s(info, "name")), _RI)
    out = []
    for f in gseq(info, "files"):
        if gs_s(f, "category").upper() not in _QT2 or nrx(ADDON, gs_s(f, "name")) or foreign(f["name"]) or lgt(out, 5): continue
        if owners := cpp._hub_owners(own.sub(" ", f["name"]).strip(" -+"), targets):
            _c0 = f["fileId"]
            more = screen_one(parsed["canonical"], view, nexus=lambda _: {**info, "contents_by_file": {_c0: contents(parsed["modid"], _c0)}},
                rules=ga(ctx, "rules"), file_id=_c0, ctx=ctx, additional_file=True, budget=lambda _: [])
            if more["entry"] and vin(more, "verdict", _QT1):
                more["entry"].update(patch_for=sorted(owners), requires=[sub2(row, "entry", "name")])
                out.append(more)
    return out
def _rivals(ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside, *, replace=False, replace_targets=None):
    import modops_size as size, modops_sources as src
    name = row["name"]
    by_name = {e["name"]: e for e in active}
    root = mp(ctx)
    assets = [f for f in files if f.startswith(_QT139)]
    plain = [f for f in files if _QR140.fullmatch(f)]
    _c0 = row["entry"]
    group, there = _exclusive(view, ga(ctx, "rules"), _c0.get("modid"), name=name, category=gstr(info, "nexus_category"))
    there, sure = [n for n in there if n in by_name], _rsearch(gs(JUDGE["group_category"], group),
            gs_s(info, "nexus_category"))  # an armour for CBBE is no body
    qconf = src.quest_overhaul_conflicts({**_c0, "name": name}, active, paths=files)
    wconf = _worldspace_conflicts(active, files, hits, info.get("nexus_category"), _c0.get("category"))
    explicit = []
    for t in (replace_targets or ()):
        if is_int(t): explicit += [e["name"] for e in active if geq(e, "modid", t)]
        elif is_text(t) and t.strip(): explicit += [e["name"] for e in active if cfeq(e["name"], scf(t))]
    same = [n for n in [*(there if sure else ()), *bad, *qconf, *wconf, *explicit] if n in by_name]
    job = next((rx for rx in ('(?i)(?:{}){}'.format(r, JUDGE['title_end']) for r in JUDGE["jobs"].values()) if _rm(rx, name)), "(?!)")
    same += [n for n in by_name if _rm(job, n) and nrx(CHINESE, n)]
    for mod, shared in sk(hits.items(), lambda kv: -vl(kv, 1))[:3]:  # both have mostly the same files
        if lgt(assets, 2) and lge(shared,
                .6 * len(assets)) and (vl(inside, mod) if mod in inside else sum(len(fs) for top in _QT944 for _, _,
                        fs in os.walk(root / mod / top))) <= 1.7 * len(shared): same.append(mod)
    pbr = share(["textures/pbr/" + f[9:] for f in plain]) if lgt(plain, 2) and nany((f.startswith("textures/pbr/") for f in files)) else {}
    words = Counter(w for n in by_name for w in size.subject(n))
    about = size._stems(f"{name} {info.get('summary')}")
    near = sk(by_name, lambda n: -sum(1 / words[w] for w in size.subject(n) & about) / (1 + len(size.subject(n)) / 4))
    said = opinion(name, info, same or [*there, *(n for n in near if size.subject(n) & about and nrx(ADDON, n))][:12], bool(same), ga(ctx,
        "profile_dir")) or {}
    if said.get("what"): zh[0] = said["what"]
    if said.get("warn"): zh.append(said["warn"])
    if pbr and lge(set().union(*pbr.values()), .6 * len(plain)): raise Verdict("better", top := max(pbr, key=lambda m: vl(pbr, m)), SAY["pbr"].format(top))
    if not same and said.get("same"): same = [said["same"]]
    for old in (same := uniq(same)[:5]):
        if geq(said, "better", "installed") and not (replace or old in explicit): raise Verdict("better", old, SAY["chosen"].format(old))
    return same, glist(said, "forbids")
def _yielding(active, names, *, allow_replace=False):  # raises when the list cannot do without one of them
    if kept := next((n for rx in JUDGE["keep"] for n in names if _rm(rx, n)), None): raise Verdict("better", kept, SAY["foundation"].format(kept))
    if not allow_replace:
        for old in names:
            if (n := len(_dependents(active, [old]))) > 4: raise Verdict("better", old, SAY["needed"].format(n, old))
    return names
def _cost(ctx, catalogue, card, plan, files, infos, info, here):
    import modops_saves, modops_sources as src
    rows = plan["rows"]
    active = {e.get("name"): e for e in catalogue["entries"]}
    mirrors = src.all_direct_mirrors()
    for r in rows:
        e = r["entry"]
        r["requires_modids"] = [m for m in r["requires_modids"] if m in {vget(x, "entry",
                "modid") for x in rows}]  # the rest is checked above or belongs to the requirement step of the run
        vapp(card, "adds",
                {"name": e["name"],
                        "auto": bool(vne(e, "kind", "nexus") or r is rows[0] and plan["archive"] or (e["modid"],
                                e["fileid"]) in here or src._mirror_for(e, mirrors))})
    card["clicks"], mb = sum(nv(a, "auto") for a in card["adds"]), lambda n: -(-n // 1_000_000)
    fetch = [int(gnum(r["entry"], "size_bytes")) for r in rows]
    unpacked = [sum(int(gnum(f, "fileSize")) for f in row_files(infos.get(vget(r, "entry", "modid") or vget(r, "entry", "repo")) or info,
            r)) or 2 * n for r, n in zip(rows, fetch)]
    card["disk_mb"], card["vram_mb"] = mb(sum(unpacked)) or None, mb(sum(n for f, n in files.items() if f.endswith(".dds") or f.endswith("textures.bsa"))) if files else None
    if (short := sum(unpacked) * 2 + sum(fetch) - shutil.disk_usage(ctx.mo2).free) > 0: raise Verdict("no", SAY["disk"].format(mb(short)))
    tools = {k for k,
        r in vit(read_json(REPO_ROOT / 'config/tool-rules.json'), "tools") if k in JUDGE["minutes"] and r.get("files") and any(_rm(r["files"],
        f) for f in files)} | ({"cht_fill"} if sub2(rows[0], "entry", "plugins") else set())
    tools |= {"dyndolod"} if "texgen" in tools else set()  # it reads TexGen's output
    base = sum(v for v in (read_json_or(pf(ctx, "modops-timings.json")) or {}).values() if is_num(v)) / 60 or JUDGE["run_minutes"]
    card["minutes"] = round(max(base, JUDGE["run_minutes"] / 2) + sum(sub2(JUDGE, "minutes", k) for k in tools))
    off_mods = (*card["replaces"], *(gseq(plan, "cascade_disable")))
    card["new_game"] = any(vget(active, n, "plugins") for n in off_mods if n in active) or bool(_rs(JUDGE["new_game"], text_of(info.get("description"))))
    _c0 = card["new_game"]
    if _c0: sub2(rows, 0, "entry")["new_game"] = True
    note = f"{note}{SAY['stop']}" if (note := modops_saves.add_note(ctx, _c0)) else SAY["new_game" if _c0 else "save"]
    def size(n): return '{:,} MB'.format(n) if n else SAY["size"]
    more = SAY["with"].format(listed(a["name"] for a in card["adds"][1:5])) if lgt(rows, 1) else ""
    card["zh"] = [*card["zh"][:3 - bool(more)], *filter(None, [more]), SAY["cost"].format(size(mb(sum(fetch))), size(card["disk_mb"]), SAY["click"].format(card["clicks"]) if card["clicks"] else "", card["minutes"]) + note]
def accept(ctx, token, *, allow_replace=None):
    import modops
    speak(ctx)
    state = read_json_or(at := pf(ctx, STATE)) or {}
    path = Path(ctx.catalogue)
    if not token or gne(state, "token", token) or gne(state, "catalogue_sha256",
            hash_file(path)): raise _error("the list changed since the check; check this mod again")
    plan, card = gv(state, 'plan card')
    before = modops.load_json(path)
    rows = plan["rows"]
    new = sub2(sub2(plan, "rows", 0), "entry", "name")
    if token != _token(plan, card, state["catalogue_sha256"]): raise _error("the check was changed; check this mod again")
    replaces = list(gseq(card, "replaces"))
    cascade = list(gseq(plan, "cascade_disable"))
    if (replaces or geq(plan, "decision", "REPLACE")) and (allow_replace is False or (allow_replace is None and ng(plan, "allow_replace"))):
        raise _error("replacement requires explicit --replace / allow_replace=True confirmation")
    rep_cf = {cf(n) for n in replaces}
    casc_cf = {cf(n) for n in cascade}
    drop_cf = {cf(n) for n in (gseq(plan, "drop"))}
    all_off_cf = rep_cf | casc_cf
    next_entries = []
    touched = []
    for e in before["entries"]:
        en_cf = gcf(e, "name")
        if en_cf in drop_cf:
            touched.append(e)
            continue
        if en_cf in all_off_cf:
            touched.append(e)
            why_off = f"REPLACED_BY:{new}" if en_cf in rep_cf else f"ORPHAN_AFTER_REPLACE:{new}"
            next_entries.append({**e, "enabled": False, "superseded_by": [new], "disabled_reason": why_off})
        elif all_off_cf and (({cf(x) for x in (gseq(e, "requires"))} & all_off_cf)
                             or ({cf(x) for x in (gseq(e, "patch_for"))} & all_off_cf)):
            touched.append(e)
            upd = dict(e)
            if upd.get("requires"): upd["requires"] = [x for x in upd["requires"] if cf(x) not in all_off_cf]
            if upd.get("patch_for"): upd["patch_for"] = [x for x in upd["patch_for"] if cf(x) not in all_off_cf]
            next_entries.append(upd)
        else:
            next_entries.append(e)
    cat = {**before, "entries": next_entries}
    if plan["archive"] and (src := Path(plan["archive"])).parent.resolve() != Path(ctx.downloads).resolve() and nexi(dest := Path(ctx.downloads,
        src.name)): shutil.copy2(src, dest)
    applied = apply_selected(ctx, cat, rows, include_review=True, selected_keys=[selection_key(r) for r in rows], budget=_budget(ctx, cat, plan["lights"]))
    done = applied["applied"]
    snap_dir = None
    reclaimed = []
    ml_flipped = []
    save_protected = bool(all_off_cf and card.get("new_game") and not gaf(ctx, "allow_save_loss") and __import__("modops_saves").playthrough(ctx))
    if all_off_cf and not save_protected:
        mods_root = mp(ctx)
        ml_path = pf(ctx, "modlist.txt")
        snap_root = pf(ctx, "modops-replace-snapshots", token[:12])
        for old in [*replaces, *cascade]:
            src_dir = mods_root / old
            if isd(src_dir):
                mkdirs(snap_root)
                dst_dir = snap_root / old
                if exi(dst_dir): rm_tree(dst_dir)
                shutil.move(str(src_dir), str(dst_dir))
                reclaimed.append(old)
        if isf(ml_path):
            mkdirs(snap_root)
            atomic_replace_bytes(snap_root / "modlist.txt.bak", ml_path.read_bytes(), durable=True)
            lines = profile_text(ml_path).splitlines()
            out_ml = []
            for ln in lines:
                if ln.startswith("+") and scf(ln[1:]) in all_off_cf:
                    ml_flipped.append(ln[1:].strip())
                    out_ml.append("-" + ln[1:])
                else:
                    out_ml.append(ln)
            write_profile_text(ml_path, jn(out_ml) + ("\n" if out_ml else ""))
        if isd(snap_root): snap_dir = str(snap_root)
    job = mk('names before lights snapshot_dir reclaimed modlist_flipped',
        done, touched, plan["lights"], snap_dir, reclaimed, ml_flipped,
    )
    modops.write_json(at, {"pending": [*(gseq(state, "pending")), job], "removed": glist(state, "removed")})
    _c0 = card["clicks"]
    return mk('accepted replaced cascade_disabled reclaimed deferred_for_save backup clicks zh',
        done, replaces, cascade, reclaimed, save_protected, applied["backup"], _c0,
        [SAY["accepted"].format(listed(done)), *([SAY["accepted_click"].format(_c0)] if _c0 else [])],
    )
def settle(ctx, code, why=""):
    import modops
    speak(ctx)
    state = read_json_or(at := pf(ctx, STATE)) or {}
    if ng(state, "pending"): return []
    held = read_json_or(pf(ctx, "modops-quarantine.json")) or {}
    cat = modops.load_json(ctx.catalogue)
    left = []
    out = []
    for job in state["pending"]:
        mine = [e for e in cat["entries"] if vin(e, "name", job["names"])]
        def hit_why(n): return bool(code and code != 3 and why and _rs(rf"(?i)(?<![a-z0-9_]){_resc(n)}(?![a-z0-9_])", why))
        if not (blamed := [n for e in mine for n in (e["name"], *(gseq(e, "plugins"))) if n in held or hit_why(n)]):
            if code or nall((isd(mp(ctx, n)) for n in job["names"])): left.append(job)
            elif (sd := job.get("snapshot_dir")) and isd(sd): rm_tree(sd)
            continue
        old_cf = {gcf(e, "name"): e for e in job["before"]}
        cat["entries"] = [old_cf.pop(gcf(e, "name"), e) for e in cat["entries"] if e not in mine] + list(old_cf.values())
        if (sd := job.get("snapshot_dir")) and isd(sd):
            snap_root = Path(sd)
            mods_root = mp(ctx)
            ml_path = pf(ctx, "modlist.txt")
            for rname in gseq(job, "reclaimed"):
                if isd(snap_root / rname) and nexi(mods_root / rname):
                    shutil.move(str(snap_root / rname), str(mods_root / rname))
            flipped_cf = {cf(x) for x in (gseq(job, "modlist_flipped"))}
            if flipped_cf and isf(ml_path):
                lines = profile_text(ml_path).splitlines()
                restored_ml = ["+" + ln[1:] if ln.startswith("-") and scf(ln[1:]) in flipped_cf else ln for ln in lines]
                write_profile_text(ml_path, jn(restored_ml) + ("\n" if restored_ml else ""))
            elif isf(snap_root / "modlist.txt.bak"):
                atomic_replace_bytes(ml_path, (snap_root / "modlist.txt.bak").read_bytes(), durable=True)
            rm_tree(snap_root)
        why_k = "removed_test" if vin(blamed, 0, held) else "removed_run"
        _c0 = sub2(job, "names", 0)
        ap_d(out, 'name zh en', _c0, SAY["removed"].format(_c0, SAY[why_k]), sub2(JUDGE, "en", "removed").format(_c0, sub2(JUDGE, "en", why_k)))
    if out: modops.write_catalogue(Path(ctx.catalogue), cat)
    modops.write_json(at, {**state, "pending": left, "removed": [*(gseq(state, "removed")), *out][-20:]})
    return out
def _token(plan, card, sha): return sha256_bytes(enc_u(_jd([plan, {**card, "token": None}, sha], sort_keys=True)))
def run_add(args):
    import modops
    from modops_size import SMOKE, selected_size
    allow_replace = bool(gaf(args, "replace"))
    with contextlib.redirect_stdout(sys.stderr):
        ctx = modops.Context(args)
        if args.accept:
            try: card = accept(ctx, args.accept, allow_replace=True if allow_replace else None)
            except modops.ModopsError as exc:
                print(f"ERROR: {exc}")
                return 2
        else:
            catalogue = modops.load_json(ctx.catalogue)
            at = pf(ctx, STATE)
            if selected_size(ctx, catalogue) == SMOKE: raise _error("the smoke tier is fixed; select a normal size before adding mods")
            card, plan = check(ctx, catalogue, j1(args.text), replace=allow_replace)
            if plan["rows"] and vin(card, "kind", _QT0):
                sha = hash_file(ctx.catalogue)
                card["token"] = _token(plan := json.loads(_jd(plan)), card, sha)
                modops.write_json(at,
                        mku({k: v for k, v in (read_json_or(at) or {}).items() if k in _QT945}, 'token catalogue_sha256 card plan', card["token"], sha,
                                card, plan))
    print(_jd(card) if args.json else jn([gs(card, "verdict"), *card["zh"]]))
    return 0
