"""Mod sources: community policy, mirrors, tier curation and renewal discovery."""
import json, os, re, time
from collections import Counter
from functools import lru_cache
from itertools import chain
from pathlib import Path
from urllib.parse import quote, urlsplit
import modops_add as add
from modops_shared import load_consts, qa_table, read_json, read_json_or, try_or, write_json
load_consts(globals(), "sources_rx")
COMMUNITY_SOURCES = Path(__file__).resolve().parents[1] / "config" / "community-sources.json"
class SourceRefused(RuntimeError): code = property(lambda self: self.args[0])
def _oc(): return __import__("modops_owner_click")
def _typed(path, kind):
    if (data := read_json(path)).get("schema") != f"modops.{kind}.v1": raise ValueError(f"{kind}.json: wrong schema")
    return data
def community_policy(path=COMMUNITY_SOURCES): return _typed(path, "community-sources")
def classify_community_url(url, closure=None, *, policy=None):
    import modops_net
    c = closure or read_json(COMMUNITY_SOURCES.with_name("network-closure.json"))
    pol = policy or community_policy()
    try: u = modops_net.check_url(url, (*c["hosts"], *c["owner_page_hosts"]), host_suffixes=c["nexus_cdn_suffixes"])
    except modops_net.NetRefused as exc: return "refused", str(exc.args[-1]), "unlisted"
    host = u.hostname.casefold()
    if not host or host.startswith(".") or ".." in host: return "refused", host, "unlisted"
    if pol.get("allow_nsfw") is not True and (any(host in {h.casefold() for h in t.get("nsfw_hosts", ())} for t in pol.get("tiers", ())) or _NSFW_PATH.search(u.path or "")): return "refused", host, "nsfw_disabled"
    plat = next((p for k, p in PLATFORM_KEYS if k in host), "other")
    return ("nexus_api_or_click" if plat == "nexus" else "auto_direct" if host in {h.casefold() for h in c["hosts"]} else "community_click_card"), host, plat
def _auto(url): return classify_community_url(url)[0] == "auto_direct"
class RequirementsSchemaError(RuntimeError): pass
class BatchItemError(RuntimeError): pass
_SCHEMA_ERR_TERMS = ("undefinedfield", "cannot query field", "syntax error", "validation", "unknown argument", "unknown type")
def _is_gql_schema_err(errs):
    txt = " ".join(
        f"{e.get('message', '')} {(e.get('extensions') or {}).get('code', '')}"
        for e in (errs if isinstance(errs, list) else ()) if isinstance(e, dict)
    ).casefold()
    return any(t in txt for t in _SCHEMA_ERR_TERMS)
def requirement_modid(requirement):
    if not isinstance(requirement, dict): return None
    val = requirement.get("modId", requirement.get("modid"))
    if type(val) is int: return val if val > 0 else None
    if isinstance(val, str) and val.isascii() and val.isdecimal():
        parsed = int(val)
        return parsed if parsed > 0 else None
    return None
class NexusGithubAdapter:
    def __init__(self, *, nexus=None, github=None, contents=None): self._nexus, self._github, self._contents = nexus, github, contents
    @property
    def requirements_batch_size(self): return 1 if self._nexus is not None else 25
    def requirements_batch(self, modids):
        if not modids or len(modids) > self.requirements_batch_size or any(type(m) is not int or m < 1 for m in modids):
            raise ValueError("invalid requirement batch")
        if self._nexus is not None: return {m: self.metadata({"kind": "nexus", "modid": m}) for m in modids}
        import modops
        req_sel = (
            "modRequirements{nexusRequirements(count:40){nodes{modId modName url notes externalRequirement}}"
            "dlcRequirements{gameExpansion{name}}}"
        )
        frags = [f'r{i}:mod(modId:"{m}",gameId:1704){{{req_sel}}}' for i, m in enumerate(modids)]
        try: res = modops.nexus_query("query { " + " ".join(frags) + " }", {})
        except modops.ModopsError as exc:
            low = str(exc).casefold()
            if "batch item error" in low: raise BatchItemError(str(exc)) from exc
            if "never downloading from website" in low: raise RequirementsSchemaError("Nexus GraphQL validation errors") from exc
            raise
        if not isinstance(res, dict): raise RequirementsSchemaError("Nexus GraphQL validation errors")
        if errs := res.get("errors"):
            if _is_gql_schema_err(errs): raise RequirementsSchemaError("Nexus GraphQL validation errors")
            raise BatchItemError("Nexus GraphQL batch item error")
        mapped = {}
        for i, mid in enumerate(modids):
            info = res.get(f"r{i}")
            data = info.get("modRequirements") if isinstance(info, dict) else None
            nexus = data.get("nexusRequirements") if isinstance(data, dict) else None
            dlc = data.get("dlcRequirements") if isinstance(data, dict) else None
            nodes = nexus.get("nodes") if isinstance(nexus, dict) else None
            dlc_list = dlc if isinstance(dlc, list) else None
            if not isinstance(nodes, list) or dlc_list is None: mapped[mid] = {"requirements_unverified": True, "requirements": []}
            else:
                reqs = [n for n in nodes if not re.search(add.JUDGE["optional"], str((n or {}).get("notes") or ""))]
                mapped[mid] = {"requirements": reqs + add.dlc_rows(dlc_list)}
        return mapped
    def metadata_batch(self, modids, *, step=20):
        mids = [m for m in dict.fromkeys(modids) if type(m) is int and m > 0]
        if not mids or self._nexus is not None: return {}
        import modops
        m_sel = (
            "name author version updatedAt adultContent description summary tags{name} modCategory{name} "
            "modRequirements{nexusRequirements(count:40){nodes{modId modName url notes externalRequirement}}"
            "dlcRequirements{gameExpansion{name}}}"
        )
        f_sel = "fileId name version category categoryId date sizeInBytes description"
        frag = lambda j, m: f'm{j}:mod(modId:"{m}",gameId:1704){{{m_sel}}} f{j}:modFiles(modId:"{m}",gameId:1704){{{f_sel}}}'
        def pick(res, j):
            mid = chunk_ids[j]
            data = res.get(f"m{j}") or {}
            files = [_sized(f) for f in res.get(f"f{j}") or []]
            info = {
                "files": files, "name": f"Nexus {mid}", "author": "", "version": "", "updated": None,
                "adult": None, "description": "", "requirements": [], "contents": None, "metadata_complete": False,
            }
            if isinstance(data, dict) and data.get("name"):
                info.update(
                    name=data["name"], author=data.get("author") or "", version=data.get("version") or "",
                    updated=data.get("updatedAt"), adult=data.get("adultContent"),
                    description=data.get("description") or "", summary=data.get("summary") or "",
                    tags=data.get("tags") or [], nexus_category=(data.get("modCategory") or {}).get("name") or "",
                    metadata_complete=True,
                )
            item = data.get("modRequirements") if isinstance(data, dict) else None
            if not isinstance(item, dict): return {**info, "requirements_unverified": True}
            reqs = ((item.get("nexusRequirements") or {}).get("nodes") or []) + add.dlc_rows(item.get("dlcRequirements"))
            return {**info, "requirements": reqs}
        out = {}
        calls = [0]
        for i in range(0, len(mids), step):
            chunk_ids = mids[i:i + step]
            _batched(chunk_ids, None, frag, pick, key=lambda m: m, query_fn=modops.nexus_query, calls=calls, cap=len(mids), sink=out, step=step)
        return out
    def file_contents(self, modid, fileid):
        return (self._contents or add.nexus_file_contents)(modid, fileid)
    def identify(self, url):
        parsed = add.parse_url(url)
        return parsed if "verdict" not in parsed and parsed["kind"] in _QT25 else None
    def metadata(self, item):
        kind = item.get("kind")
        if kind == "nexus":
            info = (self._nexus or add.nexus_metadata)(item["modid"])
            if not isinstance(info, dict): raise ValueError("Nexus metadata must be an object")
            info = dict(info)
            if info.get("contents") is None and type(item.get("fileid")) is int and item["fileid"] > 0:
                if (idx := self.file_contents(item["modid"], item["fileid"])) is not None: info["contents"] = idx
            return info
        if kind == "github":
            info = (self._github or add.github_metadata)(item["repo"], item.get("tag"))
            if not isinstance(info, dict): raise ValueError("GitHub metadata must be an object")
            return info
        return None
    def resolve(self, requirement):
        if not isinstance(requirement, dict): return None
        url = requirement.get("url") or requirement.get("source_url")
        if isinstance(url, str) and url: return self.identify(url)
        mid = requirement_modid(requirement)
        return self.identify(f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}") if mid is not None and not requirement.get("externalRequirement") else None
RENEWAL_SLOTS_FILE, TIER_1_CALL_CAP = COMMUNITY_SOURCES.with_name("renewal-slots.json"), 60
def _has_ok17_dll(txt):
    s = str(txt or "")
    return any(not _NEG_17_DLL.search(s[max(0, m.start() - 50):m.start()])
               and not _POST_NEG_17_DLL.search(s[m.end():m.end() + 40]) for m in _OK17_DLL.finditer(s))
def _hard_bad_dll(modid, dll_paths, text):
    return modid in _BAD_DLL_IDS or any(Path(p).name.casefold() in _BAD_DLL_NAMES for p in dll_paths) or bool(re.search(r"(?i)\bsevr\b", text))
def _bad_rt(txt, name=None): return bool(add.BAD_RUNTIME.search(txt) and not add.OK_RUNTIME.search(txt if name is None else name))
def wrong_build(f):
    name = f"{f.get('name')} {f.get('version')}"
    text = _TAG_HTML_RX.sub(" ", f"{f.get('name')} {f.get('description') or ''}")
    if _bad_rt(name, str(f.get("name") or "")) or _bad_rt(text): return True
    builds = _BUILD.findall(text)
    onward = re.search(r"(?i)(?:1\.(?:5|6|7)\.\d+\W*(?:and|or) (?:above|higher|newer|later|up)\b|>=\s*1\.(?:5|6|7)\.\d+)", text)
    if any(b.startswith("7.") for b, _ in builds) or onward or any(plus for _, plus in builds): return False
    return bool(builds or re.search(r"(?i)\d\W*(?:and|or) (?:below|lower|older|earlier)\b", text))
def _nx_files(mid, fid=None): return f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?tab=files" + (f"&file_id={fid}" if fid else "")
def _norm_title(val): return re.sub(r"[^a-z0-9]+", " ", str(val or "").casefold()).strip()
_nk = lambda v: _norm_title(v).replace(" ", "")
_spaced = lambda v: re.sub(r"(?<=[a-z])(?=[A-Z])|[_.-]+", " ", v)  # OneClickPowerAttack -> One Click Power Attack
def _idents(e):  # version-free keys: name with and without its acronym, repo slug, release archive
    nm = _VER.sub("", str(e.get("name") or ""))
    repo = str(e.get("repo") or "")
    out = [nm, repo.split("/")[-1], _VER.sub("", str(e.get("archive") or "")) if repo else ""]
    m = re.fullmatch(r"([A-Z]{2,6}) - (.+)|(.+?) \(([A-Z]{2,6})\)", nm)  # FSMP - Faster HDT-SMP
    if m and re.match(".*".join(m[1] or m[4]), m[2] or m[3], re.I): out.append(m[2] or m[3])
    return {k for v in out if (k := _nk(v))}
def _is_light(r):  # an unmarked .esp stays Full; install measures the real header
    pl = r.get("plugins") or ()
    txt = f"{r.get('name')} {r.get('summary')}"
    return (all(p.casefold().endswith(".esl") for p in pl) or True in (r.get("esl"), r.get("light"))
            or bool(_LIGHT.search(r.get("file_name") or "") or len(pl) == 1 and _LIGHT_SUM.search(txt)))
def _safe_name(raw, mid, seen):
    plain = lambda s: re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", str(s))).strip(" .")
    mid, n = plain(mid), 1
    clean = out = plain(raw or "")[:155].strip(" .") or f"Nexus {mid}"
    if _WIN_DEV_RX.fullmatch(clean): clean = out = f"Mod {clean} {mid}"
    while out.casefold() in seen: out, n = f"{clean[:140].strip(' .')} ({mid}{f'-{n}' if n > 1 else ''})", n + 1
    seen.add(out.casefold())
    return out
def _slots_cfg(path=None): return _typed(path or RENEWAL_SLOTS_FILE, "renewal-slots")
def blocked_fn(cfg=None):
    cfg = cfg or _slots_cfg()
    key = lambda v: _nk(v) or str(v or "").casefold()
    ids, names = {str(i) for i in cfg.get("blocked_modids") or () if i}, {key(n) for n in cfg.get("blocked_names") or () if n}
    return lambda e: str(e.get("modid")) in ids or key(e.get("name")) in names or key(e.get("repo")) in names
def _dl_index(ctx, want=(), *, online=True):
    import modops
    idx = {"by_id": _oc().arrived(ctx, want, online=online), "by_mod": {}, "by_name": {}}
    for (m, _), p in idx["by_id"].items(): idx["by_mod"].setdefault(m, p)
    xd = (getattr(ctx, "local_settings", None) or {}).get("extra_download_dirs")
    for root in (getattr(ctx, "downloads", None), getattr(ctx, "download_cache", None), *(xd if isinstance(xd, list) else ())):
        if not root or not Path(root).is_dir(): continue
        rows = modops.cache_index(Path(root))  # cached archives carry no MO2 .meta
        for p in sorted(Path(root).iterdir(), key=lambda q: (q.stat().st_mtime_ns, q.name), reverse=True):
            if not p.is_file() or p.suffix.lower() not in _QT9: continue
            idx["by_name"].setdefault(p.name.casefold(), p)
            mt = meta.read_text(encoding="utf-8-sig", errors="replace") if (meta := p.with_name(p.name + ".meta")).is_file() else ""
            mid, fid = (int(m.group(1)) if (m := re.search(rf"^{k}=(\d+)", mt, re.M)) else 0 for k in _QT24)
            if not (mid and fid) and isinstance(row := rows.get(p.name), dict) and row.get("size", size := p.stat().st_size) == size:
                mid, fid = (v if type(v := row.get(k)) is int else old for k, old in (("modid", mid), ("fileid", fid)))
            if mid > 0:
                idx["by_mod"].setdefault(mid, p)
                if fid > 0: idx["by_id"].setdefault((mid, fid), p)
    return idx
def _published(nodes, *, allow_adult=False):
    return [n for n in nodes if isinstance(n, dict) and (allow_adult or n.get("adultContent") is not True)
            and str(n.get("status", "published")).casefold() == "published" and not add.foreign_page(n)]
def _mods_frag(category, term=None, count=40, offset=0, *, include_adult=False):
    flt = ['gameId: [{ value: "1704", op: EQUALS }]'] + ([] if include_adult else ['adultContent: [{ value: false, op: EQUALS }]']) + (
        [f'categoryName: [{{ value: {json.dumps(category)}, op: EQUALS }}]'] if category else []) + ([f'name: [{{ value: {json.dumps(term)}, op: WILDCARD }}]'] if term else [])
    return ("mods(filter: { " + ", ".join(flt) + f" }}, count: {int(count)}"
         + (f", offset: {int(offset)}" if offset and int(offset) > 0 else "") + ", sort: [{ endorsements: { direction: DESC } }]) "
         + "{ nodes { modId name version updatedAt endorsements downloads status adultContent modCategory { name } summary tags { name } } }")
def _gql_category_mods(query_fn, category, *, term=None, count=40, calls=None, cap=TIER_1_CALL_CAP, offset=0, raw=False, include_adult=False):
    if calls is not None and calls[0] >= cap: return []
    if calls is not None: calls[0] += 1
    nodes = ((query_fn("query { " + _mods_frag(category, term, count, offset, include_adult=include_adult) + " }", {}) or {}).get("mods") or {}).get("nodes") or []
    return (lambda ns: ns if raw else _published(ns, allow_adult=include_adult))(nodes if isinstance(nodes, list) else [])
def _batched(keys, single, frag, pick, *, key, query_fn, calls, cap, sink=None, step=35):
    out, step = (sink if sink is not None else {}), 1 if single is not None else step
    for i in range(0, len(keys), step):
        if calls[0] >= cap: break
        calls[0], chunk = calls[0] + 1, keys[i:i + step]
        res = None if single is not None else query_fn("query { " + " ".join(frag(j, k) for j, k in enumerate(chunk)) + " }", {}) or {}
        out.update({key(k): single(k) if res is None else pick(res, j) for j, k in enumerate(chunk)})
    return out
def _sized(f, k="sizeInBytes"):  # GraphQL sends a string
    return {**f, k: int(v) if (v := str(f.get(k))).isdecimal() else None}
def _batch_mod_files(mids, *, query_fn, files_fn, calls, cap, sink=None):
    return _batched(mids, files_fn and (lambda m: files_fn(m) or []), lambda j, m: f'm{j}:modFiles(modId:"{m}",gameId:1704){{fileId name version category categoryId date sizeInBytes description}}',
                    lambda res, j: [_sized(f) for f in res.get(f"m{j}") or []], key=lambda m: m, query_fn=query_fn, calls=calls, cap=cap, sink=sink)
# top-level value lists are ANDed (live: 0 hits): the extensions go in an OR group (_ORS loaded from qa-tables.json)
def _batch_mod_contents(pairs, *, query_fn, contents_fn, calls, cap, sink=None, sample=0):  # None: unknown; sample: other files too
    frag = lambda j, p: f'a{j}:modFileContents(filter:{{fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}]}},count:{sample or 1}){{totalCount nodes{{filePath}}}} c{j}:modFileContents(filter:{{op:AND,fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}],filter:{_ORS}}},count:60){{nodes{{modId filePath}}}}'
    return _batched(pairs, contents_fn and (lambda p: contents_fn(*p)), frag, lambda res, j: ((res.get(f"c{j}") or {}).get("nodes") or []) + (a.get("nodes") or [])[:sample] if (a := res.get(f"a{j}") or {}).get("totalCount") else None,
                    key=lambda p: p[1], query_fn=query_fn, calls=calls, cap=cap, sink=sink, step=20)
def _tex_key(f, tier):
    nm = str(f.get("name") or "").casefold()
    nv = f"{nm} {f.get('version') or ''}".casefold()
    hit = lambda rx, s=nm: bool(re.search(rf"(?<![a-z0-9])(?:{rx})(?![a-z0-9])", s))
    t = ((2 if tier == "4K" and hit("pbr") else 1 if tier == "2K" and hit("pbr") else 0)
         + (-4 if tier in _QT23 and hit("8k", nv) else
            -3 if tier == "1K" and hit("4k", nv) else
            -2 if tier == "2K" and hit("4k", nv) else
            -2 if tier == "4K" and hit("8k", nv) else
            -4 if tier == "4K" and hit("1k|x1024|512|performance|lite|reduced|low[ _-]?res|mid[ _-]?quality|downscale|fps[ _-]?boost") and not hit("4k|cubemaps?") else
            3 if tier == "4K" and hit("4k") and not hit("1k|2k") else
            2 if tier == "4K" and hit("4k") else
            3 if tier == "2K" and hit("2k") and not hit("1k|4k") else
            3 if tier == "1K" and hit("1k|performance|lite") and not hit("2k") else
            -2 if tier == "4K" and hit("1k|512|performance|lite") and not hit("4k|2k") else
            -1 if tier == "4K" and hit("2k") and not hit("4k") else
            1 if tier in _QT23 and hit("2k") else 0))
    p = (2 if hit("no[ _-]?esps?|pluginless", nv) else 0) + (1 if hit("esl|espfe", nv) else 0)
    return t, p
def _union_rx(pats):
    parts = [f"(?i:{p[4:]})" if p.startswith("(?i)") else f"(?:{p})" for p in pats]
    return re.compile("|".join(parts)) if parts else None
_BASE_SLOTS = _typed(RENEWAL_SLOTS_FILE, "renewal-slots")
_TRAPS, _rc = _BASE_SLOTS.get("curation_traps") or {}, re.compile
PLATFORM_KEYS = tuple(map(tuple, _BASE_SLOTS.get("platform_keys", ())))
_OVERHAUL_DEPS = tuple((_rc(m), _rc(b)) for m, b in _BASE_SLOTS.get("overhaul_deps", ()))
_OVERHAUL_ANY = _union_rx([m for m, _ in _BASE_SLOTS.get("overhaul_deps", ())])
_FREE_CC = frozenset(map(str.casefold, _BASE_SLOTS.get("free_cc", ())))
_PAID_CC_PACKS = tuple((_rc(p), tuple(map(str.casefold, cs))) for p, cs in _BASE_SLOTS.get("paid_cc_packs", ()))
_PAID_CC_ANY = _union_rx([p for p, _ in _BASE_SLOTS.get("paid_cc_packs", ())])
_BAD_DLL_IDS = frozenset(_TRAPS.get("bad_dll_modids", ()))
_BAD_DLL_NAMES = frozenset(map(str.casefold, _TRAPS.get("bad_dll_names", ())))
_STACK_CONFLICTS = tuple((r["reason"], _rc(r["cand"]), _rc(r["active"])) for r in _TRAPS.get("stack_conflicts", ()))
_STACK_ANY = _union_rx([r["cand"] for r in _TRAPS.get("stack_conflicts", ())])
_MTD_ACT, _MTD_CAND = (_rc(v) if (v := _TRAPS.get(k)) else None for k in _QT22)
_VIS_DOWN_ANY = _union_rx([_VISUAL_DOWNGRADE.pattern, *filter(None, (_TRAPS.get("visual_downgrade_extra"),))])
_BASE_BLOCKED = blocked_fn(_BASE_SLOTS)
_BASE_EXCL = tuple(_rc(p, re.I) for p in _BASE_SLOTS.get("exclude_patterns", ()))
def _is_vr_only(nm, fn="", summ="", nxcat="", tags=()):
    if str(nxcat or "").casefold() == "vr": return True
    if any(str(t.get("name") if isinstance(t, dict) else t).casefold() == "skyrim vr required" for t in (tags or ())): return True
    if fn and (_VR_ONLY_RX.search(fn) or _VR_TOK.search(fn)) and not _SE_AE_TOK.search(fn) and not _VR_MULTI_RX.search(fn): return True
    full = f"{nm} {fn} {summ}"
    return not _VR_MULTI_RX.search(full) and bool((_VR_ONLY_RX.search(full) or _VR_TOK.search(nm)) and not _SE_AE_TOK.search(full))
def _is_foreign_translation(cand, nm, fn, summ, file_paths=()):
    if add.foreign_page(cand): return True
    nf = f"{nm} {fn}"
    full = f"{nm} {fn} {summ}"
    if add.CHINESE.search(full) or add._EN_TR.search(full): return False
    if _FOREIGN_STRONG_RX.search(nf) or (add.foreign(nm) or add.foreign(fn)) and (_FOREIGN_TRANS_KW.search(full) or _FOREIGN_TAG_RX.search(nf)): return True
    if file_paths and not cand.get("file_paths_truncated"):
        tr = [p.casefold() for p in file_paths if "/interface/translations/" in f"/{p.casefold()}" and p.casefold().endswith(".txt")]
        if tr and not any(p.endswith(_QT21) for p in tr): return True
    return False
_SRC_T = qa_table("sources")
_FW_RULES = tuple(tuple(r) for r in _SRC_T["fw_rules"])
_CAT_ANCHORS = {k: tuple(v) for k, v in _SRC_T["cat_anchors"].items()}
def _pick_main(files, texture_tier=None, mod_name=""):
    norm = [{**f, "fileId": f.get("fileId", f.get("file_id"))} for f in (files or ()) if isinstance(f, dict) and not _STALE.search(str(f.get("name") or ""))]
    is_main = lambda f: str(f.get("category", f.get("categoryId", ""))).upper() in add.MAIN
    if any(is_main(f) and not add.foreign(f.get("name")) for f in norm): norm = [f for f in norm if not add.foreign(f.get("name"))]
    mains = [f for f in norm if is_main(f) and type(f.get("fileId")) is int and f["fileId"] > 0]
    if not mains:
        active = [f for f in norm if str(f.get("category", f.get("categoryId", ""))).upper() in add._ACTIVE_CATS
                  and type(f.get("fileId")) is int and f["fileId"] > 0 and not wrong_build(f) and not _NON_MOD.search(str(f.get("name") or ""))]
        if len(active) == 1: return active[0]
    ok = [f for f in mains if not wrong_build(f)]
    if ok: norm = [f for f in norm if f not in mains or f in ok]
    strip = lambda s: re.sub(re.escape(mod_name), " ", s, flags=re.I) if mod_name else s
    prim = lambda f: not _ADDON_MAIN.search(strip(f"{f.get('name') or ''} {f.get('version') or ''}"))
    if texture_tier in TEX_TIERS and ok and len({_tex_key(f, texture_tier) for f in ok}) > 1:
        return max(ok, key=lambda f: (prim(f), *_tex_key(f, texture_tier), f["fileId"]))
    prim_ok = [f for f in ok if prim(f)]
    if prim_ok and len(prim_ok) < len(ok): norm = [f for f in norm if f not in ok or f in prim_ok]
    if (ch := add.choose_file(norm)[0]): return ch
    return max(ok or mains, key=lambda f: (prim(f), f["fileId"]), default=None)
@lru_cache(maxsize=4096)
def _patch_base_info(en):
    import modops_size as size
    if not en or _PATCH_TITLE.search(en): return None
    base = _VER.sub("", en).strip()
    head = _DASH_SPLIT.split(base, maxsplit=1)[0].strip() if "-" in base else ""
    if not (" " in head and len(head) >= 8 and len(size._stems(head) - size._GENERIC) >= 1): head = ""
    sb = size.subject(base)
    return base.casefold() if len(base) >= 5 else "", head.casefold(), sb if len(sb) >= 2 else None
def _on_rows(existing): return [e for e in existing if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")]
def _active_tuple(existing): return tuple(str(e.get("name") or "") for e in _on_rows(existing))
@lru_cache(maxsize=32)
def _patch_base_rows(names):
    rows = []
    for en in names:
        if en and (info := _patch_base_info(en)) is not None:
            rows.append((en, en.casefold(), *info))
    return tuple(rows)
@lru_cache(maxsize=256)
def _overhaul_present(names, idx):
    brx = _OVERHAUL_DEPS[idx][1]
    return any(brx.fullmatch(_clean_base(n)) for n in names)
@lru_cache(maxsize=32)
def _has_nordic_ui(names): return any(_NORDIC_UI_BASE.search(n) for n in names)
def _match_patch_bases(name, existing, *, first_only=False):
    import modops_size as size
    low_nm = str(name or "").casefold()
    subj = size.subject(name)
    out = []
    for en, en_cf, base_cf, head_cf, sb in _patch_base_rows(_active_tuple(existing)):
        if en_cf == low_nm: continue
        if (base_cf and base_cf in low_nm) or (head_cf and head_cf in low_nm
                and re.search(rf"(?i)(?<![a-z0-9]){re.escape(head_cf)}(?![a-z0-9])", low_nm)) or (subj and sb and sb <= subj):
            out.append(en)
            if first_only: return out
    return list(dict.fromkeys(out))
@lru_cache(maxsize=4096)
def _clean_base(name): return _ED_TAIL.sub("", _VER.sub("", str(name or "")).strip()).strip(" -_:")
def _overhaul_dep_state(nm, existing, fn="", summ=""):
    nm_low = nm.casefold()
    stripped = " ".join(_OPT_DEP_CLAUSE.sub(" ", nm).split()) if ("(" in nm or "compatible" in nm_low or "vanilla" in nm_low) else nm
    req_s = " ".join(_REQ_RX.findall(summ)) if summ and "requir" in summ.casefold() else ""
    probe = f"{stripped} {fn} {req_s}".strip() if (fn or req_s) else stripped
    if not _OVERHAUL_ANY or not _OVERHAUL_ANY.search(probe): return None
    hits = []
    cn = None
    act = None
    for idx, (mrx, brx) in enumerate(_OVERHAUL_DEPS):
        m = mrx.search(probe)
        if not m or re.match(r"(?i)\s+friendly\b", probe[m.end():]): continue
        if fn and re.search(r"(?i)\bvanilla\b", fn) and not mrx.search(fn): continue
        if cn is None: cn = _clean_base(nm)
        if brx.fullmatch(cn): continue
        if act is None: act = _active_tuple(existing)
        hits.append((mrx, _overhaul_present(act, idx)))
    if not hits: return None
    if fn and any(ok and mrx.search(fn) for mrx, ok in hits):
        hits = [(mrx, ok) for mrx, ok in hits if ok or mrx.search(fn)]
    return "MISSING" if any(not ok for _, ok in hits) else "PRESENT"
def _cc_orphan(cand, nm, fn, file_paths, have_cc):
    for gf in cand.get("game_files") or ():
        if (g := str(gf).casefold()).startswith("cc") and g not in have_cc: return True
    if file_paths:
        joined = " ".join(file_paths)
        for code in _CC_DIR_RX.findall(joined):
            if not any(p.startswith(f"cc{code.casefold()}-") for p in have_cc): return True
        for m in _CC_PLG_RX.findall(f"{nm} {fn} {joined}"):
            if m.casefold() not in have_cc: return True
    elif "cc" in f"{nm} {fn}".casefold():
        for m in _CC_PLG_RX.findall(f"{nm} {fn}"):
            if m.casefold() not in have_cc: return True
    fn_cc = (" - ".join(s for s in _DASH_SPLIT.split(fn) if not _COMPAT_RX.search(s))
             if fn and "compat" in fn.casefold() else fn)
    hay = f"{nm} {fn_cc}".strip() if fn_cc else nm
    if _PAID_CC_ANY and _PAID_CC_ANY.search(hay):
        if not (_CC_VANILLA_MULTI.search(nm) and not _CC_EXPLICIT_TAG.search(nm)):
            if any(prx.search(hay) and not any(c in have_cc for c in req_ccs) for prx, req_ccs in _PAID_CC_PACKS):
                return True
    if have_cc <= _FREE_CC and "creation club" in hay.casefold() and not _CC_FREE_WORDS.search(hay) and not _CC_MENU_RM.search(hay):
        if not (_CC_VANILLA_MULTI.search(nm) and not _CC_EXPLICIT_TAG.search(nm)):
            return True
    return False
def _ui_conflicts_nordic(nm, fn, existing, cat="", nxcat=""):
    if cat.startswith("10 ") or nxcat == "Audio" or not _UI_CONFLICT_RX.search(nm) or _NORDIC_UI_RX.search(f"{nm} {fn}"): return False
    return _has_nordic_ui(_active_tuple(existing))
def _is_legacy_anim(cand, existing, has_modern_anim_stack=None):
    nm = str(cand.get("name") or "")
    fn = str(cand.get("file_name") or "")
    summ = str(cand.get("summary") or cand.get("description") or cand.get("why") or "")
    raw_p = (*(cand.get("file_paths") or ()), *(cand.get("dll_paths") or ()))
    paths = [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/") for p in raw_p] if raw_p else ()
    both = f"{nm} {fn}" if fn else nm
    if fn and _MCO_TOK.search(fn) and not (_BFCO_RX.search(fn) or _OAR_TOK.search(fn) or _NEG_FNIS.search(fn)):
        if any(_BFCO_RX.search(n) for n in _active_tuple(existing)): return True
    if _BFCO_RX.search(both) or (paths and any(_BFCO_RX.search(p) for p in paths)): return False
    if paths and any(_OLD_ANIM_PATH.search(p) for p in paths): return True
    if _OLD_ANIM_FW.search(nm) and not _NEG_FNIS.search(nm): return True
    if _OLD_ANIM_MOVESET.search(both) and not _NEG_FNIS.search(both): return True
    if summ and ("requir" in (sl := summ.casefold()) or "only" in sl):
        if _LEGACY_SUMM_RX.search(summ) and not _BFCO_RX.search(summ) and not _NEG_FNIS.search(summ):
            modern = has_modern_anim_stack if has_modern_anim_stack is not None else any(
                _MODERN_ANIM_RX.search(str(e.get("name") or "")) for e in existing if isinstance(e, dict) and e.get("enabled", True))
            if modern: return True
    return False
def quest_overhaul_conflicts(cand, active, *, paths=(), cfg=None):
    nm = str(cand.get("name") or "")
    if not nm or _PATCH_TITLE.search(nm) or add.ADDON.search(nm) or add.CHINESE.search(nm): return []
    mid = cand.get("modid")
    plugs = {str(p).casefold() for p in (cand.get("plugins") or ())}
    ws = {w.casefold() for p in (paths or ()) for m in [_WS_PATH.search(str(p).replace("\\", "/"))]
          if m for w in [(m[1] or m[2] or "").casefold()] if w and w not in _VANILLA_WS}
    hits = []
    for slot in (cfg or _slots_cfg()).get("quest_overhaul_conflicts") or ():
        if not isinstance(slot, dict): continue
        sids = {x for x in slot.get("modids") or () if type(x) is int}
        splugs = {str(p).casefold() for p in slot.get("plugins") or ()}
        sws = {str(w).casefold() for w in slot.get("worldspaces") or ()}
        rx = slot.get("match_words") or r"(?!)"
        try: matched = (mid in sids) or bool(plugs & splugs) or bool(ws & sws) or bool(re.search(rx, nm, re.I))
        except re.error: continue
        if not matched: continue
        for e in active:
            en = str(e.get("name") or "")
            if not en or en.casefold() == nm.casefold() or (type(mid) is int and e.get("modid") == mid): continue
            if _PATCH_TITLE.search(en) or add.ADDON.search(en) or add.CHINESE.search(en) or e.get("patch_for"): continue
            eplugs = {str(p).casefold() for p in (e.get("plugins") or ())}
            if e.get("modid") in sids or (eplugs & splugs) or re.search(rx, en, re.I): hits.append(en)
    return list(dict.fromkeys(hits))
def screen_candidate_quality(cand, existing, *, texture_tier=None, has_pbr_stack=None, has_modern_anim_stack=None,
                             game_data_plugins=None, installed_cc=None, allow_foreign_body=False):
    import modops_size as size
    g = lambda k: str(cand.get(k) or "")
    nm, fn, summ, nxcat, cat = g("name"), g("file_name"), g("summary") or g("why"), g("nexus_category"), g("category")
    if _STALE.search(f"{nm} {fn}" if fn else nm): return "OBSOLETE_OR_EXCLUDED"
    if nxcat == "Modders Resources" or ("modder" in nm.casefold() and _MODDER_RES_RX.search(nm)): return "MODDERS_RESOURCE"
    if _NON_MOD.search(f"{nm}\n{fn}" if fn and fn != nm else nm): return "NON_MOD"
    if _FILLER_RX.search(nm): return "FILLER_NOISE"
    dll_paths = [str(p) for p in (cand.get("dll_paths") or ())]
    if bool(cand.get("dlls")) or any(_SKSE_DLL.search(p) or p.lower().endswith(".dll") for p in dll_paths):
        txt = f"{nm} {fn} {summ} {g('file_description')} {' '.join(dll_paths)}"
        vr_only = bool(fn and _VR_TOK.search(fn) and not _SE_AE_TOK.search(fn))
        tfv = f"{txt} {g('file_version')}"
        if _hard_bad_dll(cand.get("modid"), dll_paths, tfv) or _bad_rt(tfv, fn) or vr_only or (_PRE17_DLL.search(txt) and not _has_ok17_dll(txt)):
            return "INCOMPATIBLE_DLL_RUNTIME"
    if _is_vr_only(nm, fn, summ, nxcat, cand.get("tags") or ()): return "VR_ONLY"
    if _BASE_BLOCKED(cand): return "BLOCKED_MOD"
    file_paths = [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/") for p in (cand.get("file_paths") or ())]
    if _is_foreign_translation(cand, nm, fn, summ, file_paths): return "FOREIGN_TRANSLATION"
    if _is_legacy_anim(cand, existing, has_modern_anim_stack=has_modern_anim_stack): return "INCOMPATIBLE_ANIMATION"
    body_txt = f"{nm} {fn}" if fn else nm
    if not allow_foreign_body and _FOREIGN_BODY_RX.search(body_txt) and not _OUR_BODY_RX.search(f"{body_txt} {summ}"):
        return "INCOMPATIBLE_BODY"
    if not add.CHINESE.search(f"{nm} {fn} {summ}") and any(_FONT_PATH_RX.search(p) for p in file_paths): return "FONT_FILE"
    if file_paths and any(_BAT_PATH_RX.search(p) for p in file_paths) and not any(p.casefold().endswith(_GAME_EXTS) for p in file_paths):
        return "CHEAT_BAT_FILE"
    cc_src = game_data_plugins if game_data_plugins is not None else installed_cc
    have_cc = {str(p).casefold() for p in cc_src} if cc_src is not None else _FREE_CC
    if _cc_orphan(cand, nm, fn, file_paths, have_cc): return "ORPHAN_CC_CONTENT"
    if _overhaul_dep_state(nm, existing, fn, summ) == "MISSING": return "ORPHAN_PATCH"
    on = _on_rows(existing)
    act = [str(e.get("name") or "") for e in on]
    pbr = has_pbr_stack if has_pbr_stack is not None else any(_PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}") for e in on)
    if _PATCH_TITLE.search(nm) and not cand.get("patch_for"):
        reqs = [str(r).casefold() for r in (cand.get("requires") or ()) if str(r).strip()]
        if not (reqs and all(r in {n.casefold() for n in act} for r in reqs)) and not _match_patch_bases(nm, existing, first_only=True):
            return "ORPHAN_PATCH"
    if _VIS_DOWN_ANY and _VIS_DOWN_ANY.search(body_txt) and not _VIS_UPGRADE_CTX.search(nm) and (texture_tier == "4K" or pbr):
        return "VISUAL_DOWNGRADE"
    if _ui_conflicts_nordic(nm, fn, existing, cat, nxcat): return "UI_CONFLICT"
    if ((any(_SKYHUD_PATH_RX.search(p) for p in file_paths) or _SKYHUD_NM_RX.search(nm))
            and not _NORDIC_UI_RX.search(f"{nm} {fn}") and any(_NORDIC_TRUEHUD_RX.search(n) for n in act)):
        return "UI_CONFLICT"
    if file_paths and any(_VANILLA_FACEGEOM_RX.search(p) for p in file_paths) and not _CURATED_NPC_OVH.search(nm):
        if any(_EASYNPC_RX.search(n) for n in act): return "STANDALONE_FACEGEOM"
    if _STACK_ANY and _STACK_ANY.search(nm) and not _PATCH_TITLE.search(nm):
        for rsn, crx, arx in _STACK_CONFLICTS:
            if crx.search(nm) and not arx.search(nm) and any(arx.search(en) for en in act): return rsn
    if _MTD_ACT and _MTD_CAND and _MTD_CAND.search(nm) and not _PATCH_TITLE.search(nm) and any(_MTD_ACT.search(en) for en in act):
        if not _MTD_TXT_RX.search(f"{nm} {fn} {summ} {' '.join(file_paths)}"):
            cand_plgs = {Path(str(p)).name.casefold() for p in (*(cand.get("plugins") or ()), *file_paths)
                         if str(p).casefold().endswith(_QT20)}
            mtd_plgs = {str(p).casefold() for e in on if _MTD_ACT.search(str(e.get("name") or "")) for p in (e.get("plugins") or ())}
            if cand_plgs and not (cand_plgs <= mtd_plgs): return "STACK_CONFLICT"
    is_tex = (cat == "3 Textures: landscape, architecture, clutter"
              or (nxcat in _TEX_NX_CATS and not cat.startswith(_QT19)))
    old_aio = bool(_OLD_TEX_AIO.search(nm))
    if old_aio or is_tex:
        low_hit = is_tex and bool(_LOW_RES_TEX_RX.search(body_txt))
        arch_hit = is_tex and bool(_ARCH_TEX_RX.search(nm) and _TEX_OVERHAUL_RX.search(body_txt) and not _ARCH_PROP_EXCL.search(nm))
        if (old_aio or low_hit or arch_hit) and not _PBR_RX.search(f"{body_txt} {nxcat} {summ}") and pbr:
            if old_aio or (arch_hit and has_pbr_stack is True): return "SHADOWED_BY_PBR"
            ns = size.subject(nm)
            pbr_rows = [e for e in on if _PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}")]
            hit_p = lambda e: size.same_subject(e["name"], nm, summ) or (ns and ns <= size.subject(e["name"]))
            if low_hit and any(hit_p(e) for e in pbr_rows): return "SHADOWED_BY_PBR"
            if arch_hit and any(_BASE_AIO_RX.search(str(e.get("name") or "")) or hit_p(e) for e in pbr_rows): return "SHADOWED_BY_PBR"
    ex_full = f"{body_txt} {summ}" if summ else body_txt
    skip_vis = texture_tier == "1K" and not pbr
    if any(
        p.search(ex_full if p.pattern.startswith("(?s:^") else body_txt) for p in _BASE_EXCL
        if not (skip_vis and _VIS_EXCL_HINT.search(p.pattern)) and not (allow_foreign_body and "BHUNP|UUNP" in p.pattern)
    ):
        return "OBSOLETE_OR_EXCLUDED"
    return None
def score_candidate_quality(cand, existing, *, texture_tier=None, balance=None, cfg=None):
    import modops_size as size
    nm = str(cand.get("name") or "")
    fn = str(cand.get("file_name") or "")
    txt = f"{nm} {fn} {cand.get('summary') or cand.get('why') or ''}"
    pts = 0.0
    if _PBR_RX.search(txt): pts += 35.0
    if texture_tier == "4K" and re.search(r"(?i)(?<![a-z0-9])4k(?![a-z0-9])", txt): pts += 20.0
    elif texture_tier == "2K" and re.search(r"(?i)(?<![a-z0-9])2k(?![a-z0-9])", txt): pts += 15.0
    if _has_ok17_dll(txt): pts += 15.0
    if _MODERN_TAG_RX.search(txt): pts += 15.0
    plugs = cand.get("plugins") or ()
    pts += 15.0 if not plugs or _is_light(cand) else -25.0 * len(plugs)
    bal = balance or size.audit_taxonomy_balance(existing, cfg)
    cat, sid = size.classify_subcategory(cand, cfg)
    if sid in bal.get("missing_subcategories", ()): pts += 40.0
    elif sid in bal.get("thin_subcategories", ()): pts += 25.0
    if cat in bal.get("underweight_categories", {}): pts += 15.0
    if cat in bal.get("overweight_categories", {}): pts -= 40.0
    return pts
def auto_wire_edges(entry, existing, *, paths=None, manifest=None, wire_requires=True):
    nm = str(entry.get("name") or "")
    etier = entry.get("tier") or 1000
    avail = [e for e in existing if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")
             and e.get("name") and e["name"].casefold() != nm.casefold() and (e.get("tier") or 1000) <= etier]
    if not avail: return entry
    add_uniq = lambda dst, vals: dst.extend(v for v in vals if v and v.casefold() not in {x.casefold() for x in dst})
    req = list(entry.get("requires") or ())
    pfor = list(entry.get("patch_for") or ())
    after = list(entry.get("after") or ())
    over = list(entry.get("overwrites") or ())
    txt = f"{nm} {entry.get('file_name') or ''} {entry.get('why') or ''}"
    pstr = " ".join(str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/") for p in (paths or ()))
    both = f"{txt} {pstr}"
    _is_sub = lambda n: bool(_PATCH_TITLE.search(n) or add.ADDON.search(n) or re.search(r"(?i)\b(?:for npcs|plugin|settings|config|fix)\b", n))
    def anchor(rx):
        hits = [e["name"] for e in avail if re.search(rx, e["name"], re.I)]
        return min(hits, key=lambda n: (_is_sub(n), len(n), n.casefold()), default=None)
    if _PATCH_TITLE.search(nm) or add.ADDON.search(nm):
        if bases := _match_patch_bases(nm, avail):
            add_uniq(pfor, bases)
            add_uniq(after, bases)
            if wire_requires: add_uniq(req, bases)
    for trig_rx, anc_rx in _FW_RULES:
        if re.search(trig_rx, both) and (a := anchor(anc_rx)) and a.casefold() != nm.casefold():
            add_uniq(after, [a])
            if wire_requires: add_uniq(req, [a])
    if manifest and any(_SKSE_DLL.search(str(d)) for d in manifest.get("dlls") or ()):
        if a := anchor(r"^address library\b"):
            add_uniq(after, [a])
            if wire_requires: add_uniq(req, [a])
    if not _BASE_AIO_RX.search(nm) and (entry.get("category") == "3 Textures: landscape, architecture, clutter" or _PBR_RX.search(txt)):
        aios = [e["name"] for e in avail if _BASE_AIO_RX.search(e["name"]) and not _is_sub(e["name"])]
        add_uniq(after, aios)
        add_uniq(over, aios)
    if not (req or pfor or after or over):
        for anc_rx in (*_CAT_ANCHORS.get(entry.get("category"), ()), r"^unofficial skyrim special edition patch\b"):
            if a := anchor(anc_rx):
                add_uniq(after, [a])
                break
    entry["requires"] = req
    if pfor: entry["patch_for"] = pfor
    if after: entry["after"] = after
    if over: entry["overwrites"] = over
    return entry
def _hw_recs(ctx):
    try: rec = read_json(Path(ctx.profile_dir) / "modops-hardware-report.json").get("recommendations")
    except (OSError, ValueError, TypeError, AttributeError): return {}
    return rec if isinstance(rec, dict) else {}
def _resolve_texture_tier(ctx, override=None):
    if override is not None: return override if override in TEX_TIERS else None
    return t if (t := _hw_recs(ctx).get("texture_tier")) in TEX_TIERS else None
def _c1_fps(ctx):  # worst-vista median fps of the C1 winner
    try:
        c = read_json(Path(ctx.profile_dir) / "modops-c1.json")
        if not (w := (c.get("winner") or {}).get("name")): return None
        f = [m for p in c.get("presets", ()) if p.get("name") == w and p.get("status") == "PASS"
             for v in p.get("vistas", ()) if (m := (v.get("frame_time") or {}).get("median_fps")) is not None]
    except (OSError, ValueError, TypeError, KeyError, AttributeError): return None
    return min(f) if f and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in f) else None
def _qf_bump(txt, pol, fps=None, tex=None):
    if not pol.get("quality_first"): return 0
    hit = lambda rx: re.search(rf"(?i)(?<![a-z0-9])(?:{rx})(?![a-z0-9])", txt)
    if (hi := QF_RX.search(txt)) and fps is not None and fps < float(pol.get("min_fps_floor", 30)): return -1
    if tex == "1K": return -bool(hit("4k|8k") and not hit("1k"))
    return int(bool(hit("2k") if tex == "2K" else hi))
def _peer_tier(endorsements, txt, pol, fps=None, tex=None, nd={}):
    e = max(int(endorsements or 0), int(nd.get("downloads") or 0) // 200)
    up = str(nd.get("updatedAt") or "")[:4]
    age = time.gmtime().tm_year - int(up) if up.isdigit() else 3
    return max(1, 1 + (e >= 2_000) + (e >= 10_000) + _qf_bump(txt, pol, fps, tex) + (e >= 500 and age < 2) - (age > 5))
def is_stale_mod(entry, now=None, months=18, mo2=None, undated=0):  # runtime-pinned DLL frameworks never age out
    ts = int(entry.get("file_date_epoch") or undated)
    core = entry.get("dlls") or entry.get("dll") or entry.get("core") or mo2 and any(Path(mo2, "mods", entry["folder"], "SKSE/Plugins").glob("*.dll"))
    return ts > 0 and not core and (time.time() if now is None else now) - ts > months * 30.44 * 86400
def _excl(cfg, existing):
    from modops_sort import _ADDON, _UI_CHT  # as vfs_ui_map_guard: addons/CHT prove no successor
    names = "\n".join(n for e in existing if e.get("enabled", True) and not (_ADDON.search(n := str(e.get("name", ""))) or _UI_CHT.search(n)))
    return [re.compile(p, re.I) for p in cfg.get("exclude_patterns", ())] + [
        re.compile(c["legacy"], re.I) for c in cfg.get("upgrade_chains", ()) if re.search(c["successor"], names, re.I | re.M)]
def _cache_row_ok(r):  # a resumed row needs every field, typed
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return (isinstance(r, dict) and num(r.get("rank"))
            and all(isinstance(r.get(k), str) for k in _QT18)
            and (r.get("fileid") is None or type(r["fileid"]) is int and r["fileid"] > 0 and isinstance(r.get("file_name"), str))
            and (not r.get("has_contents") or isinstance(r.get("plugins"), list)
                 and all(isinstance(x, str) for x in r["plugins"])))
def _src(p, *more): return {k: p[k] for k in ("repo", "tag", "archive", "url", "sha256", *more) if p.get(k) is not None}
def _pin_ok(p):  # only a hashed auto_direct asset installs unattended
    if not (isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in _QT17)): return False
    if not (_SHA.fullmatch(p["sha256"]) and _auto(p["url"])): return False
    if not _safe_arc(p["archive"]): return False
    if p.get("kind", "github") == "github":
        return _valid_gh_repo(p.get("repo")) and p["url"].casefold().startswith(f"https://github.com/{p['repo']}/releases/download/".casefold())
    return True
GLOBAL_SOURCES = COMMUNITY_SOURCES.with_name("global-sources.json")
def load_global_sources(path=None): return _typed(path or GLOBAL_SOURCES, "global-sources")
def _gm_ok(k, v):
    if k.startswith("author:"): return isinstance(v, list) and all(_valid_gh_repo(x) for x in v)
    return v is False or _pin_ok(v)
def _gh_author_repos(author):  # "topic:<t>": community pulse, >= 25 stars and pushed within ~6 months
    import modops
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 185 * 86400))
    path = f"search/repositories?q=topic:{author[6:]}+stars:>=25+pushed:>{since}&sort=updated&" if author.startswith("topic:") else f"users/{author}/repos?sort=updated&"
    try: return (r := modops.request_json(f"{modops.GITHUB_API}/{path}per_page=50")) and (r.get("items") if isinstance(r, dict) else r)
    except modops.ModopsError: return None  # transient (offline, 403): not cached, retried next run
def _author_rows(gcfg, gm, g_excl, calls, cap, author_repos_fn):
    for author in (*gcfg.get("trusted_github_authors", ()), *("topic:" + t for t in gcfg.get("github_topics", {}))):
        if not re.fullmatch(r"(?:topic:)?[A-Za-z0-9](?:-?[A-Za-z0-9]){0,38}", str(author)): continue
        if not isinstance(names := gm.get(key := f"author:{author.casefold()}:{time.strftime('%G-%V')}"), list):
            if calls[0] >= cap: return
            calls[0] += 1
            if not isinstance(raw := (author_repos_fn or _gh_author_repos)(author), list): continue
            names = gm[key] = [
                fn for r in raw
                if isinstance(r, dict) and not r.get("fork") and not r.get("archived") and r.get("language") not in _TOOL_LANGS
                and _valid_gh_repo(fn := str(r.get("full_name") or ""))
                and (author.startswith("topic:") or fn.split("/")[0].casefold() == author.casefold())
                and not _bad_rt(t := f"{fn} {r.get('description') or ''}")
                and not any(p.search(t) for p in g_excl)]
        for fn in names:  # untrusted topic repos: advisory unless github_topics_auto_adopt
            if author.startswith("topic:") and not gcfg.get("github_topics_auto_adopt"): print(f"[pulse] advisory {fn} (topic {author[6:]}): not auto-adopted")
            else: yield {"name": fn.split("/")[1], "kind": "github", "platform": "github", "repo": fn, "category": author.startswith("topic:") and gcfg.get("github_topics", {}).get(author[6:]) or "1 Fixes, engine and SKSE frameworks", "plugins": [], "discovered": author}
def _curate_global_first(ctx, catalogue, rules, existing, target_tier, target_count, *,
                         global_sources_path, excl_pats, used_ids, used_names, used_plugs, calls, cap,
                         github_fn=None, cache=None, author_repos_fn=None,
                         max_non_esl=None, light_left=None, slots_used=None, inspect_plugins_fn=None, cfg=None):
    used = slots_used if slots_used is not None else [0, 0]
    if not global_sources_path or not Path(global_sources_path).is_file(): return [], {}
    gcfg = load_global_sources(global_sources_path)
    gm = cache.setdefault("global_mods", {}) if cache is not None else {}
    g_excl = excl_pats + [re.compile(p, re.I) for p in gcfg.get("non_mod_exclude_patterns", ())] + [_STALE, _NON_MOD]
    blocked = blocked_fn(cfg)
    seen = {str(e["repo"]).casefold() for e in existing if e.get("repo")}
    mirrors = load_direct_mirrors()  # mirror repos and names are taken
    seen |= {m["repo"].casefold() for m in mirrors if m.get("repo")}
    norms = set().union(*map(_idents, (*existing, *mirrors)))
    out = []
    by_cat = {}
    have = Counter(e.get("category") for e in existing if e.get("enabled", True))
    down = []  # transient misses: never cached, and three of them stop this wave's API lookups
    def gh(repo):
        if not (got := (github_fn or _gh_latest)(repo)) and github_fn is None: down.append(repo)
        return got
    rows = sorted((r for r in gcfg.get("curated_entries", ()) if isinstance(r, dict)), key=lambda r: have[r.get("category")])
    for row in chain(rows, _author_rows(gcfg, gm, g_excl, calls, cap, author_repos_fn)):
        if len(out) >= target_count: break
        repo, raw_nm = str(row.get("repo") or ""), str(row.get("name") or "")
        if not raw_nm or (repo and repo.casefold() in seen) or raw_nm.casefold() in used_names: continue
        if repo: seen.add(repo.casefold())
        if not norms.isdisjoint(_idents(row)) or _NON_MOD.search(repo) or _bad_rt(raw_nm) or blocked(row): continue
        if any(p.search(t) for p in g_excl for t in {raw_nm, _spaced(raw_nm)}): continue
        if row.get("modid") in used_ids or add._exclusive(
                catalogue, rules, row.get("modid"), name=raw_nm, category=row.get("category"))[1]: continue
        needs_api = not (row.get("url") and _SHA.fullmatch(str(row.get("sha256") or "").lower()))
        key = f"repo:{repo.casefold()}"
        pref = gm.get(key) if needs_api and repo else None
        if pref is False: continue  # a cached miss: delete the --cache file to retry
        if not (_pin_ok(pref) and str(pref.get("repo") or "").casefold() == repo.casefold()):
            if needs_api:
                if len(down) > 2: continue
                if calls[0] >= cap: break
                calls[0] += 1
            pref = resolve_preferred_source(row, mirrors=[], github_fn=gh)
            if needs_api and repo and repo not in down: gm[key] = pref if _pin_ok(pref) else False
        if not _pin_ok(pref) or _bad_rt(f"{pref['tag']} {pref['archive']}"): continue
        got = inspect_plugins_fn(row, pref) if inspect_plugins_fn else None
        scanned = isinstance(got, list) or row.get("plugins_verified") is True
        plugs = [p for p in (got if isinstance(got, list) else row.get("plugins") or ()) if isinstance(p, str)]
        known = {p.casefold() for p in (row.get("plugins") or ()) if isinstance(p, str)}
        esl = (all(p.casefold().endswith(".esl") for p in plugs)
               or (True in (row.get("esl"), row.get("light")) and row.get("plugins_verified") is True
                   and bool(plugs) and {p.casefold() for p in plugs} <= known))
        if any(p.casefold() in used_plugs for p in plugs): continue
        if not esl and max_non_esl is not None and used[0] + len(plugs) > max_non_esl: continue
        if esl and plugs and light_left is not None and used[1] + len(plugs) > light_left: continue
        used[0 if not esl else 1] += len(plugs)
        name = _safe_name(raw_nm, row.get("modid") or (repo or raw_nm), used_names)
        if type(row.get("modid")) is int and row["modid"] > 0: used_ids.add(row["modid"])
        norms |= _idents({"name": name})
        used_plugs.update(p.casefold() for p in plugs)
        plat = pref.get("platform") or row.get("platform") or pref["kind"]
        out.append({"name": name, "kind": pref["kind"], "preferred_source": PREFERRED, "auto_download": True,
                    "platform": plat, "version": pref["tag"], "file_name": pref["archive"], "file_version": pref["tag"],
                    "plugins": plugs, "light": esl if plugs else None,
                    **({} if scanned else {"plugins_unscanned": True}),
                    "category": row.get("category") or "1 Fixes, engine and SKSE frameworks", "tier": target_tier,
                    "requires": [], "cht": None, "runtime_evidence": f"Global auto-direct community ({plat}, SHA-256)",
                    "why": f"tier-{target_tier} global-first ({plat})", "sources": [pref["url"]],
                    **_src(pref)})
        by_cat[f"global:{plat}"] = by_cat.get(f"global:{plat}", 0) + 1
        if len(out) >= target_count: break
    return out, by_cat
def _rate_limited(exc):  # a rate limit keeps what discovery has
    if "rate limited" not in str(exc).casefold(): raise exc
    return str(exc)
def _tier_policy(catalogue, target_tier):
    import modops_size as size
    pol = size.size_policy(catalogue)
    lo = size.VERIFIED_MAX + pol["size_unit"]
    unit = pol["size_unit"]
    top = pol["size_max"]
    if type(target_tier) is not int or not lo <= target_tier <= top or (target_tier - pol["size_base"]) % unit:
        raise ValueError(f"target_tier must be a multiple of {unit} from {lo} to {top}")
    return pol
def curate_tier_batch(ctx, target_tier=2000, *, target_count=500, discover=True, max_calls=50,
                      output_path=None, click_output=None, apply=False, query_fn=None,
                      files_fn=None, contents_fn=None, slots_path=None, github_fn=None,
                      cache_path=None, global_first=True, global_sources_path=None,
                      author_repos_fn=None, inspect_plugins_fn=None, texture_tier=None, zero_full_slots=False):
    import modops, modops_size as size
    from modops_shared import atomic_replace_bytes
    cat_path = Path(ctx.catalogue)
    catalogue = json.loads(cat_path.read_bytes().decode("utf-8-sig"))
    _tier_policy(catalogue, target_tier)
    if texture_tier not in (None, *TEX_TIERS): raise ValueError(f"texture_tier must be one of {TEX_TIERS}")
    texture_tier = _resolve_texture_tier(ctx, texture_tier)
    if community_policy().get("allow_nsfw") is True: raise SourceRefused("NSFW_POLICY_NOT_ALLOWED")
    cfg, rules = _slots_cfg(slots_path), getattr(ctx, "rules", None) or {}
    existing = [e for e in catalogue.get("entries", ()) if isinstance(e, dict)]
    used_ids = {e["modid"] for e in existing if type(e.get("modid")) is int}
    used_names = {str(e.get("name", "")).casefold() for e in existing}
    used_plugs = {str(p).casefold() for e in existing for p in e.get("plugins", ()) if isinstance(p, str)}
    qfn = query_fn or modops.nexus_query
    calls = [0]
    mirrors = all_direct_mirrors()
    mir_ids = {m.get("modid") for m in mirrors}  # mirrors rank before click cards
    if not 1 <= (cap := int(max_calls)) <= CURATE_CALL_MAX: raise ValueError(f"max_calls must be 1..{CURATE_CALL_MAX}")
    excl_pats, blocked, taken = _excl(cfg, existing), blocked_fn(cfg), set().union(*map(_idents, existing))
    used_ids |= {m["modid"] for m in mirrors if m.get("modid") and not taken.isdisjoint(_idents(m))}
    base_bud = modops.plugin_budget([e for e in existing if e.get("enabled", True) and e.get("tier", 1000) <= target_tier], ctx)
    full_cap = 204 if target_tier >= 2500 else 244
    max_non_esl = 0 if zero_full_slots else min(max(0, full_cap - base_bud["full"]), target_count // 10)
    light_left = max(0, 3800 - base_bud["light"])
    mo2 = getattr(ctx, "mo2", None)
    out_file = Path(output_path) if output_path else (Path(mo2) / "modops" / f"tier-{target_tier}-batch.json" if mo2 and apply else None)
    cache_file = Path(cache_path) if cache_path else out_file and out_file.with_name(out_file.stem + ".cache.json")
    old = read_json_or(cache_file) if cache_file else None
    if not (isinstance(old, dict) and old.get("schema") == CURATE_CACHE
            and isinstance(old.get("mods"), dict) and isinstance(old.get("offsets"), dict)):
        old = {}
    cache = {"schema": CURATE_CACHE, "texture_tier": old.get("texture_tier"),
             "mods": {k: r for k, r in (old.get("mods") or {}).items()
                      if re.fullmatch(r"[1-9][0-9]{0,9}", k) and _cache_row_ok(r)},
             "offsets": {k: v for k, v in (old.get("offsets") or {}).items() if type(v) is int and v >= 0},
             "exhausted": [k for k in old["exhausted"] if isinstance(k, str)]
             if isinstance(old.get("exhausted"), list) else [],
             "global_mods": {k: v for k, v in gmo.items() if isinstance(k, str) and _gm_ok(k, v)}
             if isinstance(gmo := old.get("global_mods"), dict) else {}}
    pool, now_ts = cache["mods"], int(time.time())
    for r in pool.values():
        if r.get("rejected_reason") == "CONTENTS_UNAVAILABLE" and (r.get("contents_unavailable_fid") != r.get("fileid") or now_ts - int(r.get("contents_unavailable_at") or 0) > 7 * 86400):
            for k in _QT16: r.pop(k, None)
    if cache.get("texture_tier") != texture_tier:  # tier changed: re-pick files
        for r in pool.values():
            for k in _QT15: r.pop(k, None)
        cache["texture_tier"] = texture_tier
    bal = size.audit_taxonomy_balance(existing, cfg)
    has_pbr = any(_PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}") for e in existing if e.get("enabled", True))
    gplugs = modops.implicit_game_plugins(ctx) if getattr(ctx, "game", None) and (Path(ctx.game) / "Skyrim.ccc").is_file() else None
    cat3 = "3 Textures: landscape, architecture, clutter"
    cat3_cap = float(((cfg.get("category_quotas") or {}).get(cat3) or {}).get("max_share", 0.22))
    def eligible(mid, r):
        name = r["name"]
        txt = f"{name} {r['summary']}"
        spaced = f"{_spaced(name)} {r['summary']}"
        if mid in used_ids or r.get("rejected_reason") or blocked({"modid": mid, "name": name}) or _bad_rt(txt): return False
        if _STALE.search(name) or _NON_MOD.search(name) or not taken.isdisjoint(_idents({"name": name})): return False
        if screen_candidate_quality({**r, "modid": mid}, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs): return False
        if any(p.search(t) for p in excl_pats for t in {txt, spaced}): return False
        return not add._exclusive(catalogue, rules, mid, name=name, category=r["nexus_category"])[1]
    dl_idx = _dl_index(ctx, want=tuple(int(k) for k in pool), online=False)  # on-disk archives need no click
    qscore = lambda r: score_candidate_quality(r, existing, texture_tier=texture_tier, balance=bal, cfg=cfg) / 200.0
    ranked = lambda: sorted((m for k, r in pool.items() if eligible(m := int(k), r)),
                            key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"], pool[str(m)]["rank"], m))
    def _ready_count():
        ok = 0
        ne = 0
        for m in ranked():
            r = pool[str(m)]
            if not (r.get("fileid") and r.get("has_contents")): continue
            if _is_light(r): ok += 1
            elif ne + (n := len(r["plugins"])) <= max_non_esl: ok, ne = ok + 1, ne + n
        return ok
    g_path = global_sources_path if global_sources_path is not None else GLOBAL_SOURCES if global_first and slots_path is None and query_fn is None else None
    g_entries, by_cat = _curate_global_first(ctx, catalogue, rules, existing, target_tier, target_count, global_sources_path=g_path if global_first else None,
        excl_pats=excl_pats, used_ids=used_ids, used_names=used_names, used_plugs=used_plugs, calls=calls, cap=cap, github_fn=github_fn,
        cache=cache, author_repos_fn=author_repos_fn, max_non_esl=max_non_esl, light_left=light_left, slots_used=(g_used := [0, 0]), inspect_plugins_fn=inspect_plugins_fn, cfg=cfg)
    taken.update(*map(_idents, g_entries))
    nx_target = max(0, target_count - len(g_entries))
    rate_limited = None
    reserve = 0 if nx_target == 0 else (-(-(nx_target + 120) // 35) - (-(nx_target + 40) // 35))
    key_of = lambda r: r.get("nexus_category") or f"term:{r.get('term')}"
    try:
        if discover and nx_target > 0 and _ready_count() < nx_target:
            quota_of = lambda r: max(1, int(r.get("quota", 1)))
            cats = [r for r in cfg.get("tier_expansion_categories", ()) if key_of(r) not in cache["exhausted"]]
            have = Counter(e.get("category") for e in existing if e.get("enabled", True))
            cats.sort(key=lambda r: (have[r.get("category")] / quota_of(r), cache["offsets"].get(key_of(r), 0) / quota_of(r)))
            qsum = sum(map(quota_of, cats)) or 1
            explore = cap - reserve if cap > reserve else max(1, cap // 2)  # a short budget splits
            for row in cats:
                if calls[0] >= explore or sum(eligible(int(k), r) and "has_contents" not in r for k, r in pool.items()) >= nx_target * 2: break
                key, quota, made = key_of(row), quota_of(row), calls[0]
                n, off = max(1, min(50, round(2 * nx_target * quota / qsum))), cache["offsets"].get(key, 0)
                raw = _gql_category_mods(qfn, row.get("nexus_category"), term=row.get("term"), count=n,
                                         calls=calls, cap=cap, offset=off, raw=True)
                if calls[0] > made and not raw: cache["exhausted"].append(key)
                elif calls[0] > made: cache["offsets"][key] = off + n  # the next run pages on
                for i, nd in enumerate(_published(raw)):
                    if (nd.get("modCategory") or {}).get("name") == "Modders Resources": continue
                    if type(mid := nd.get("modId")) is int and mid > 0 and str(mid) not in pool:
                        pool[str(mid)] = {"name": str(nd.get("name") or ""), "summary": str(nd.get("summary") or ""), "version": nd.get("version"),
                            "category": row["category"], "nexus_category": row.get("nexus_category") or row.get("term"), "rank": (off + i + 0.5) / quota}
        order = ranked() if nx_target > 0 else []
        if (rem := nx_target - _ready_count()) > 0:
            f_need = [m for m in order if "fileid" not in pool[str(m)]][:max(rem * 2, rem + 120)]
            c_res = max(1, -(-min(rem + 40, len(order)) // 35))
            f_cap = max(calls[0], cap - c_res) if cap - calls[0] > c_res else calls[0] + max(1, (cap - calls[0]) // 2)
            fm = {}
            try: _batch_mod_files(f_need, query_fn=qfn, files_fn=files_fn, calls=calls, cap=f_cap, sink=fm)
            except modops.ModopsError as exc: rate_limited = _rate_limited(exc)
            for m in (m for m in f_need if m in fm):
                cn = str((ch := _pick_main(fm[m], texture_tier, pool[str(m)]["name"]) or {}).get("name") or "")
                if not ch or _NON_MOD.search(cn) or texture_tier == "4K" and _LOW_4K.search(f"{pool[str(m)]['name']} {cn}") and not re.search(r"(?i)4k|cubemap", cn):
                    pool[str(m)].update(fileid=None, rejected_reason="NON_MOD" if ch and _NON_MOD.search(cn) else ("LOW_RES_FOR_4K" if ch else "NO_MAIN_FILE"))
                else:
                    pool[str(m)].update(fileid=ch["fileId"], file_name=cn, file_version=ch.get("version"),
                                        size_bytes=ch.get("sizeInBytes"), file_description=str(ch.get("description") or "")[:500])
        picked = [m for m in order if pool[str(m)].get("fileid")] if nx_target > 0 else []
        if not rate_limited:
            need = [] if (rem2 := nx_target - _ready_count()) <= 0 else [(m, pool[str(m)]["fileid"]) for m in picked if "has_contents" not in pool[str(m)]][:max(rem2 * 2, rem2 + 40)]
            cm = {}
            try: _batch_mod_contents(need, query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap, sink=cm, sample=40)
            except modops.ModopsError as exc: rate_limited = _rate_limited(exc)
            useful = __import__("modops_compat_patches").adds_files(ctx, cm)
            for m, fid in (p for p in need if p[1] in cm):
                r, paths = pool[str(m)], cm[fid]
                if paths is None:
                    r.update(rejected_reason="CONTENTS_UNAVAILABLE", contents_unavailable_fid=fid, contents_unavailable_at=int(time.time()))
                    continue
                man = add.manifest_paths(paths) if paths else {"plugins": [], "dlls": []}
                skse_dlls = [d for d in man["dlls"] if _SKSE_DLL.search(d)]
                r.update(has_contents=True, plugins=man["plugins"], dlls=bool(skse_dlls))
                qcand = {**r, "modid": m, "dll_paths": man["dlls"], "file_paths": paths, "file_paths_truncated": len(paths) >= 60}
                if (qbad := screen_candidate_quality(qcand, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs)):
                    r["rejected_reason"] = qbad
                elif not (man["plugins"] or r["dlls"] or fid in useful):
                    r["rejected_reason"] = "ADDS_NOTHING"
    except modops.ModopsError as exc:
        rate_limited, order = _rate_limited(exc), ranked() if nx_target > 0 else []
        picked = [m for m in order if pool[str(m)].get("fileid")] if nx_target > 0 else []
    finally:
        if cache_file: write_json(cache_file, cache)
    if picked: dl_idx = _dl_index(ctx, want=tuple(picked), online=(discover and query_fn is None))
    batch_entries = [auto_wire_edges(e, existing) for e in g_entries]
    click_rows = []
    mir_auto = 0
    non_esl_used, light_used = g_used  # global-first plugins already spent part of both budgets
    cat3_on = bal["categories"].get(cat3, 0) + sum(1 for e in batch_entries if e.get("category") == cat3)
    tot_on = bal["total"] + len(batch_entries)
    has_other_cats = any(pool[str(m)]["category"] != cat3 and not pool[str(m)].get("rejected_reason") and pool[str(m)].get("has_contents") for m in picked)
    picked.sort(key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"], pool[str(m)]["rank"] - qscore(pool[str(m)]), m))
    for mid in picked:
        if len(batch_entries) >= target_count: break
        if (r := pool[str(mid)]).get("rejected_reason") or not r.get("has_contents"): continue
        if r["category"] == cat3 and has_other_cats and tot_on >= 20 and (cat3_on + 1) / (tot_on + 1) > cat3_cap: continue
        fid = r["fileid"]
        plugs = [p for p in r["plugins"] if p.casefold() not in used_plugs]
        if len(plugs) != len(r["plugins"]): continue
        if add.exclusive_conflicts(getattr(ctx, "rules", None), [*existing, *batch_entries, {"name": r["name"], "modid": mid}]):
            r["rejected_reason"] = "EXCLUSIVE_CONFLICT"
            continue
        new = {"new": f"{r['name']}: {r['summary']}"[:400]}
        near = [e["name"] for e in existing if e.get("enabled", True) and e.get("category") == r["category"] and size.same_subject(e["name"], r["name"], r["summary"])]
        if r["summary"] and _says("fits_list", new) == "no" or any(_says("same_function", {**new, "installed": n}) == "yes" for n in near[:3]):
            r["rejected_reason"] = "SYSTEM_ONE_DOUBT"
            continue
        is_esl = _is_light(r)
        if (not is_esl and non_esl_used + len(plugs) > max_non_esl) or (is_esl and plugs and light_used + len(plugs) > light_left): continue
        used_plugs.update(p.casefold() for p in plugs)
        if not is_esl: non_esl_used += len(plugs)
        elif plugs: light_used += len(plugs)
        name = _safe_name(r["name"], mid, used_names)
        ver = str(r.get("file_version") or r.get("version") or "1.0")
        cached = dl_idx["by_id"].get((mid, fid)) if isinstance(fid, int) and fid > 0 else dl_idx["by_mod"].get(mid)
        url = _nx_files(mid, fid)
        entry = {
            "name": name, "kind": "nexus", "modid": mid, "fileid": fid, "version": ver,
            "file_name": r["file_name"], "file_version": ver, "plugins": plugs,
            "light": True if (plugs and is_esl) else (False if plugs else None),
            "category": r["category"], "tier": target_tier, "requires": [], "cht": None,
            "archive": cached.name if cached else "", "runtime_evidence": "Tier-1 GraphQL v2 metadata curated",
            "why": r["summary"][:300] or f"tier-{target_tier} curation ({r['nexus_category']})", "sources": [url],
        }
        auto_wire_edges(entry, existing + batch_entries)
        if not _pin_ok(pref := r.get("preferred_source")):  # only verified pins are cached
            r.pop("preferred_source", None)
            if _pin_ok(pref := resolve_preferred_source(entry, mirrors=mirrors, github_fn=github_fn)): r["preferred_source"] = pref
        if _pin_ok(pref) and not modops.version_newer(ver, pref["tag"]):
            mir_auto += 1
            entry.update(kind=pref["kind"], preferred_source=PREFERRED, auto_download=True, version=pref["tag"],
                         **_src(pref, "platform"))
        batch_entries.append(entry)
        tot_on += 1
        if r["category"] == cat3: cat3_on += 1
        by_cat[r["nexus_category"]] = by_cat.get(r["nexus_category"], 0) + 1
        if not cached and entry["kind"] == "nexus":
            click_rows.append({"modid": mid, "fileid": fid, "name": name, "category": r["nexus_category"],
                               "size_bytes": r.get("size_bytes"), "url": url, "reason": "CLICK_REQUIRED"})
    grown = None
    grow_ok = False
    grow_err = None
    if batch_entries:
        try: grown, grow_ok = modops.grow_plan(catalogue, {"entries": batch_entries}, ctx=ctx)[0], True
        except modops.ModopsError as exc: grow_err = str(exc)
    te = size.tier_expansion_readiness(grown or {**catalogue, "entries": list(existing) + batch_entries}, target_tier, ctx=ctx)
    final_bal = size.audit_taxonomy_balance((grown or {}).get("entries") or (list(existing) + batch_entries), cfg)
    batch_doc = {
        "schema": "modops.tier-batch.v1", "target_tier": target_tier, "count": len(batch_entries),
        "api_calls": calls[0], "effective_max_calls": cap,
        "call_budget": "OK" if nx_target == 0 or cap > reserve or not discover else "INSUFFICIENT_CALL_BUDGET",
        "esl_bias_pct": te.get("esl_bias_pct"), "auto_direct": len(g_entries) + mir_auto,
        "source_breakdown": {"global_auto_direct": len(g_entries), "nexus_mirror_auto_direct": mir_auto, "nexus_fallback_click": len(click_rows)},
        "by_category": by_cat, "grow_ok": grow_ok, "grow_error": grow_err, "rate_limited": rate_limited,
        "more_categories": bool(discover and any(key_of(r) not in cache["exhausted"] for r in cfg.get("tier_expansion_categories", ()))),
        "taxonomy_balance": final_bal, "readiness": te, "entries": batch_entries,
    }
    if out_file: atomic_replace_bytes(out_file, (json.dumps(batch_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), make_parents=True)
    if cache_file: write_json(cache_file, cache)
    applied = bool(apply and grow_ok and batch_entries)
    if applied: modops._backup_write_catalogue(cat_path, grown)
    click_written = None if click_output is False else _oc().publish_optional(ctx, "expansions", click_rows, click_output, applied)
    return {**batch_doc, "applied": applied, "batch_file": str(out_file) if out_file else None,
            "cache_file": str(cache_file) if cache_file else None, "cached_mods": len(pool),
            "click_page": click_written, "click_count": len(click_rows), "click_rows": click_rows}
def curate_to_tier(ctx, target_tier=4000, *, step_budget=None, max_calls_per_wave=120, discover=True,
                   click_output=None, apply=False, include_4k_upgrades=False, cache_dir=None, include_tier_upgrades=False,
                   texture_tier=None, zero_full_slots=False, **batch_kw):
    import copy, shutil, tempfile, modops, modops_size as size
    from modops_shared import atomic_replace_bytes
    cat_path = Path(ctx.catalogue)
    unit = _tier_policy(json.loads(cat_path.read_bytes().decode("utf-8-sig")), target_tier)["size_unit"]
    if texture_tier not in (None, *TEX_TIERS): raise ValueError(f"texture_tier must be one of {TEX_TIERS}")
    eff_tier = "4K" if include_4k_upgrades and texture_tier is None else _resolve_texture_tier(ctx, texture_tier)
    rec_max = _hw_recs(ctx).get("recommended_max_tier")
    advisory = (f"tier {target_tier} exceeds the hardware recommended max tier {rec_max}"
                if type(rec_max) is int and target_tier > rec_max else None)
    mo2, waves, clicks, keys, staged, rate_limited = getattr(ctx, "mo2", None), [], [], set(), [], None
    shared_cache = Path(cache_dir) / f"curate-{eff_tier or 'auto'}-shared.cache.json" if cache_dir else None
    def add_click(r):
        if (k := (r.get("modid"), r.get("fileid")) if r.get("modid") else r.get("url")) not in keys:
            keys.add(k)
            clicks.append(r)
    with tempfile.TemporaryDirectory(prefix="modops-waves-") as tmp:
        scratch, wctx = Path(tmp) / cat_path.name, copy.copy(ctx)
        shutil.copyfile(cat_path, scratch)
        wctx.catalogue = scratch
        load = lambda: json.loads(scratch.read_bytes().decode("utf-8-sig"))
        cnt = lambda t: sum(n for k, n in size.counts(load()).items() if int(k) <= t)
        for t in range(size.VERIFIED_MAX + unit, target_tier + 1, unit):
            if (have := cnt(t)) >= t:
                waves.append({"tier": t, "skipped": "ALREADY_FILLED", "have": have})
                continue
            max_waves = max(6, -(-(t - have) // unit) + 1)  # retired rows or thin batches: >1 wave
            for w in range(max_waves):
                sfx = f"-w{w + 1}" if w else ""
                out = Path(tmp) / f"tier-{t}{sfx}.json"
                rep = curate_tier_batch(wctx, t, target_count=min(step_budget or unit, t - have), discover=discover,
                                        max_calls=max_calls_per_wave, output_path=out, click_output=False,
                                        apply=True, cache_path=shared_cache or Path(tmp) / f"tier-{t}.cache.json",
                                        texture_tier=eff_tier, zero_full_slots=zero_full_slots, **batch_kw)
                # an empty wave is no failure while categories remain: the next one pages on
                ok = rep["grow_ok"] or not (rep["count"] or rep["grow_error"]) and bool(rep.get("more_categories"))
                waves.append({"tier": t, "global_auto_direct": rep["source_breakdown"]["global_auto_direct"],
                              **{k: rep.get(k) for k in _QT14}, "grow_ok": ok})
                if rep["grow_ok"]:
                    for r in rep["click_rows"]: add_click(r)
                    staged.append((f"{t}{sfx}", out))
                if rep.get("rate_limited"):
                    rate_limited = rep["rate_limited"]
                    break
                old, have = have, cnt(t)
                if not ok or step_budget or have >= t or rep["grow_ok"] and have <= old: break
            if rate_limited or not ok: break  # failed wave never leaks into click page or totals
        if include_4k_upgrades or include_tier_upgrades:
            up = eff_tier or "2K"
            rows = {e["name"]: e for e in load()["entries"] if isinstance(e, dict) and e.get("enabled", True)
                    and e.get("tier", 1000) <= target_tier and e.get("variants") and type(e.get("modid")) is int}
            got = _dl_index(ctx, want=tuple(e["modid"] for e in rows.values()), online=(discover and batch_kw.get("query_fn") is None))["by_id"]
            for ch in modops.texture_variants(list(rows.values()), up)[0]:
                if (mid := rows[ch["name"]]["modid"], fid := ch["planned_fileid"]) not in got:
                    add_click({"modid": mid, "fileid": fid, "name": ch["name"], "url": _nx_files(mid, fid),
                               "category": str(rows[ch["name"]].get("category") or ""), "reason": f"{up}_TEXTURE_UPGRADE"})
        ran = [w for w in waves if "skipped" not in w]
        grown = [w for w in ran if w["grow_ok"] and w["count"]]
        applied = bool(apply and grown)  # commit only waves that passed grow_plan
        if applied:
            modops._backup_write_catalogue(cat_path, load())
            if mo2:
                for t, out in staged:
                    atomic_replace_bytes(Path(mo2) / "modops" / f"tier-{t}-batch.json", out.read_bytes(), make_parents=True)
    all_ok = all(w["grow_ok"] for w in ran) and bool(grown or not ran) and not rate_limited
    page = _oc().publish_optional(ctx, "expansions", clicks, click_output, bool(clicks and apply and (applied or all_ok)))
    total = lambda k: sum(w.get(k, 0) for w in grown)
    return {"schema": "modops.multiwave-curation.v1", "target_tier": target_tier, "waves": waves,
            "total_curated": total("count"), "total_auto_direct": total("auto_direct"), "global_auto_direct": total("global_auto_direct"),
            "click_count": len(clicks), "click_rows": clicks, "click_page": {"path": page, "count": len(clicks)},
            "applied": applied, "all_grow_ok": all_ok, "rate_limited": rate_limited, "texture_tier": eff_tier, "hardware_advisory": advisory}
def _cand_from_entry(e, cid, *, quality_tier=1, supersedes=(), save_safe=True, pin_verified=True):
    plugs = [p for p in e.get("plugins", ()) if isinstance(p, str)]
    esl = not plugs or e.get("light") is True or e.get("esl") is True or all(p.casefold().endswith(".esl") for p in plugs)
    dll = bool(e.get("dlls") or e.get("dll"))
    rts = list(e.get("supported_runtimes") or e.get("runtimes") or (["1.7.104"] if dll else []))
    extras = {k: e[k] for k in _QT13
              if e.get(k) is not None}
    if isinstance(e.get("md5"), str) and e["md5"]: extras["md5"] = e["md5"]
    if e.get("folder") and e.get("name") and e["folder"] != e["name"]: extras["catalogue_name"] = e["name"]
    return {"id": cid, "name": e.get("folder") or e.get("name", cid), **extras, "quality_tier": quality_tier,
            "cht_coverage": 1.0 if e.get("cht") else 0.0, "esl": esl, "supersedes": list(supersedes),
            "known_defects": int(e.get("known_defects", 0)), "full_slots": 0 if esl else len(plugs),
            "plugins": plugs, "dll": dll, "runtimes": rts, "save_safe": bool(save_safe), "pin_verified": pin_verified}
def _valid_gh_repo(repo):
    return bool(_GH_REPO_RX.fullmatch(str(repo))) and str(repo).split("/")[1] not in _QT7
def _gh_latest(repo):
    import modops
    if not _valid_gh_repo(repo): return {}
    try: return modops.request_json(f"{modops.GITHUB_API}/repos/{repo}/releases/latest")
    except modops.ModopsError as exc: return {"message": "Not Found"} if getattr(exc.__cause__, "code", None) == 404 else {}
DIRECT_MIRRORS, PREFERRED = COMMUNITY_SOURCES.with_name("direct-mirrors.json"), "non_nexus_preferred"
def _forge_ok(kind, url):
    return kind not in _FORGES or classify_community_url(url)[:2] == ("auto_direct", _FORGES[kind])
def _safe_arc(a): return bool(a) and Path(a).name == a and a not in _QT7 and not any(c in a for c in "\\:")
def _rx(pat):  # a bad asset_regex refuses the source instead of crashing the batch
    try: return re.compile(pat or ".*", re.I)
    except (re.error, TypeError): return None
def _mirror_ok(m):
    k = m.get("kind")
    if k == "github": return _valid_gh_repo(m.get("repo"))
    url = m.get("url") or ""
    return k in ("direct", *_FORGES) and _auto(url) and _forge_ok(k, url)
def load_direct_mirrors(path=None):
    return [m for m in _typed(path or DIRECT_MIRRORS, "direct-mirrors").get("mirrors", ()) if isinstance(m, dict) and _mirror_ok(m)]
def global_direct_mirrors(path=None):  # global-sources rows naming a Nexus modid
    keep = _QT12
    return [{k: e[k] for k in keep if e.get(k) is not None} for e in load_global_sources(path).get("curated_entries", ())
            if isinstance(e, dict) and type(e.get("modid")) is int and e["modid"] > 0 and _mirror_ok(e)]
def all_direct_mirrors(direct_path=None, global_path=None):
    seen = set()
    out = []
    for m in (*load_direct_mirrors(direct_path), *global_direct_mirrors(global_path)):
        if (mid := m.get("modid")) is None or (mid not in seen and not seen.add(mid)): out.append(m)
    return out
def _mirror_for(entry, mirrors):  # the modid, else the name plus version tokens
    mid = entry.get("modid")
    nm = str(entry.get("name") or "").strip()
    if type(mid) is int and mid > 0: return next((m for m in mirrors if m.get("modid") == mid), None)
    tail = r"(?:\s+v?\d+(?:\.\d+)*\+?)*"
    return next((m for m in mirrors if (n := m.get("name") or "") and re.fullmatch(re.escape(n) + tail, nm, re.I)), None)
def resolve_preferred_source(entry, *, mirrors=None, github_fn=None, prefer_non_nexus=True, prefer_fresh=False):
    keep = {k: entry[k] for k in _QT11 if entry.get(k) is not None}
    fb = {"source_policy": "nexus_fallback", "kind": "nexus", **keep}
    url = entry.get("url")
    sha = str(entry.get("sha256") or "").lower()
    if not prefer_non_nexus: return fb
    pin = lambda kind, plat, tag, arc, link, dig, **kw: {**keep, "source_policy": PREFERRED, "kind": kind, "platform": plat, **kw, "tag": tag, "archive": arc, "url": link, "sha256": dig}
    ek = entry.get("kind")
    repo = entry.get("repo") if ek != "nexus" and _valid_gh_repo(entry.get("repo")) else None
    rel_url = lambda u, r: bool(r and u.casefold().startswith(f"https://github.com/{r}/releases/download/".casefold()))
    gh_ok = lambda u, r: (h := urlsplit(u).hostname or "") not in _GH_HOSTS or h == "github.com" and rel_url(u, r)  # no branch/raw/codeload
    if not prefer_fresh and isinstance(url, str) and _SHA.fullmatch(sha) and _auto(url) and gh_ok(url, repo):
        arc, tag = str(entry.get("archive") or Path(urlsplit(url).path).name), str(entry.get("tag") or entry.get("version") or "1.0")
        if _forge_ok(ek, url) and _safe_arc(arc) and not _bad_rt(f"{tag} {arc}"):
            plat = entry.get("platform") or classify_community_url(url)[2]
            return pin("github" if repo and ek == "github" else "direct", plat, tag, arc, url, sha, **({"repo": repo} if repo else {}))
    if ek in _FORGES: return {**fb, "reason": "UNPINNED_DIRECT_MIRROR"}
    mir = _mirror_for(entry, all_direct_mirrors() if mirrors is None else mirrors) or {}
    mk = mir.get("kind") or (ek if ek in _QT10 else None)
    if mk in ("direct", *_FORGES) and isinstance(murl := mir.get("url"), str):
        msha = str(mir.get("sha256") or "").lower()
        marc = str(mir.get("archive") or Path(urlsplit(murl).path).name)
        mtag = str(mir.get("tag") or mir.get("version") or "1.0")
        if _SHA.fullmatch(msha) and _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and _auto(murl) and _forge_ok(mk, murl):
            return pin("direct", mir.get("platform") or classify_community_url(murl)[2], mtag, marc, murl, msha)
        return {**fb, "reason": "UNPINNED_DIRECT_MIRROR"}
    if not (repo := mir.get("repo") or repo): return fb
    if (rx := _rx(mir.get("asset_regex") or entry.get("asset_regex"))) is None: return {**fb, "repo": repo, "reason": "BAD_ASSET_REGEX"}
    rel_dl = f"https://github.com/{repo}/releases/download/".casefold()
    pin_fb = None
    if not prefer_fresh and isinstance(murl := mir.get("url"), str) and _SHA.fullmatch(msha := str(mir.get("sha256") or "").lower()):
        marc = str(mir.get("archive") or Path(urlsplit(murl).path).name)
        mtag = str(mir.get("tag") or "1.0")
        if _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and murl.casefold().startswith(rel_dl) and _auto(murl):
            pin_fb = pin("github", "github", mtag, marc, murl, msha, repo=repo)
    if pin_fb and not __import__("modops").version_newer(str(entry.get("version") or ""), pin_fb["tag"]): return pin_fb  # updates look for a newer one
    rel = (github_fn or _gh_latest)(repo)
    rel = rel if isinstance(rel, dict) else {}
    arc = lambda n: n.casefold().endswith(_QT9) and rx.fullmatch(n)
    assets = [a for a in rel.get("assets") or () if arc(str(a.get("name", "")))]
    if len(assets) != 1: return pin_fb or {**fb, "repo": repo, "reason": "NO_SINGLE_RELEASE_ARCHIVE"}
    name, tag = str(assets[0]["name"]), str(rel.get("tag_name") or "")
    dl, dig = str(assets[0].get("browser_download_url") or ""), str(assets[0].get("digest") or "")
    if not _safe_arc(name) or _bad_rt(f"{tag} {name}"): return {**fb, "repo": repo, "reason": "UNSAFE_RELEASE_ASSET"}
    if not (re.fullmatch(r"sha256:[0-9a-fA-F]{64}", dig) and dl.casefold().startswith(rel_dl) and _auto(dl)):
        return pin_fb if pin_fb and (not tag or tag == pin_fb["tag"]) else {**fb, "repo": repo, "tag": tag, "archive": name, "reason": "UNPINNED_RELEASE_ASSET"}
    return pin("github", "github", tag, name, dl, dig[7:].lower(), repo=repo)
def check_mirror_updates(entries, *, mirrors=None, github_fn=None, ctx=None):
    import modops, modops_nexus_api as nx
    mirrors, out = all_direct_mirrors() if mirrors is None else mirrors, []
    rows = [e for e in entries if isinstance(e, dict) and e.get("kind") in _QT8
        and _mirror_for(e, mirrors)]
    look = lambda e: resolve_preferred_source(e, mirrors=mirrors, github_fn=github_fn, prefer_fresh=True)
    for e, f in zip(rows, nx.pooled(look, rows, ctx and nx.update_cache(ctx))):
        inst = str(e.get("version") or e.get("file_version") or "")
        pref = f.result()
        if _pin_ok(pref) and modops.version_newer(pref["tag"], inst):  # no downgrade
            out.append({"name": e.get("name"), "source": pref["kind"], "installed": inst, "available": pref["tag"],
                        "tag": pref["tag"], "mirror": pref, "entry": e})
    return out
def _says(topic, state, **kw): return (__import__("modops_systemone").ask(topic, state, **kw) or {}).get("choice")
def _arbitrate_renewal_ties(clean_slots, *, soft_refs=None):  # shortcut: +0.05 CHT breaks an exact tie; a winner at 1.0 keeps id order
    import modops_size as size
    for sid, sl in list(clean_slots.items()):
        cur = next((c for c in sl["candidates"] if c["id"] == sl["current"]), None)
        sc = lambda c: size.rank(c, sl["current"])
        elig = [c for c in sl["candidates"] if c["id"] != sl["current"] and c.get("pin_verified") is True and c.get("known_defects", 0) == 0
                and (not sl.get("save_locked") or c.get("save_safe") is True) and c.get("quality_tier", 1) > (cur or {}).get("quality_tier", 1)]
        if not 2 <= len(tied := [c for c in elig if sc(c) == max(map(sc, elig))]) <= 8: continue
        crit = {c["id"]: f"{c.get('name', c['id'])} (esl={c.get('esl')})" for c in tied}
        if not (ch := _says("renewal_tie", {"slot": str(sid), "current": str((cur or {}).get("name", ""))}, choices=crit)): continue
        new = {**sl, "candidates": [{**c, "cht_coverage": min(1.0, float(c.get("cht_coverage", 0.0)) + 0.05)} if c["id"] == ch else c for c in sl["candidates"]]}
        if size.plan_slot_renewals({sid: new}, soft_refs=soft_refs)[sid]["id"] == ch: clean_slots[sid] = new
def _chain_match(cur_name, cand_name, chains):
    cn = str(cur_name or "")
    nn = str(cand_name or "")
    return any(re.search(c["legacy"], cn, re.I) and re.search(c["successor"], nn, re.I) for c in chains)
def _norm_asset(path):
    s = str(path).replace("\\", "/").casefold().lstrip("/")
    if s.startswith(_ASSET_PREFIXES): return s
    hits = [i + 1 for pfx in _ASSET_PREFIXES if (i := s.find("/" + pfx)) >= 0]
    return s[min(hits):] if hits else ""
def _safe_mod_dir(mo2, name, folder=None):
    if not mo2 or (mods_root := try_or(lambda: (Path(mo2) / "mods").resolve(), None, OSError)) is None: return None
    seen = set()
    for is_f, raw in ((True, folder), (False, name)):
        if not isinstance(raw, str) or not raw: continue
        raw_ok = ".." not in raw and "/" not in raw and "\\" not in raw and ":" not in raw and raw != "." and not Path(raw).is_absolute()
        if is_f and not raw_ok: continue
        clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", raw).strip(" .")
        for c in (raw if raw_ok else "", clean, re.sub(r"\s+", " ", clean)):
            if not c or c in _QT7 or ".." in Path(c).parts or c in seen: continue
            seen.add(c)
            cand = try_or(lambda r=c: (mods_root / r).resolve(), None, OSError)
            if cand is not None and cand.parent == mods_root and cand.is_relative_to(mods_root) and cand.is_dir(): return cand
    return None
def _scan_inst_mod(safe_dir, cache=None):
    key = str(safe_dir)
    if cache is not None and key in cache: return cache[key]
    inst_files = [p.relative_to(safe_dir).as_posix().casefold() for p in safe_dir.rglob("*") if p.is_file()]
    res = (
        {Path(r).stem for r in inst_files if "/" not in r and r.endswith(_QT6)},
        {Path(r).stem for r in inst_files if r.startswith("skse/plugins/") and r.endswith(".dll")},
        {r for r in inst_files if r.startswith(_ASSET_PREFIXES)},
        any("/" not in r and r.endswith(_QT5) for r in inst_files),
    )
    if cache is not None: cache[key] = res
    return res
def _det_replacement_ok(cur_name, cand_name, cand_summary, norm_paths, man, mo2, chains, size_mod, *, folder=None, cache=None):
    if _chain_match(cur_name, cand_name, chains): return True
    if not (mo2 and cur_name and size_mod.same_subject(cur_name, cand_name, cand_summary)): return False
    if not (safe_dir := _safe_mod_dir(mo2, cur_name, folder)): return False
    inst_plgs, inst_dlls, inst_assets, inst_bsa = _scan_inst_mod(safe_dir, cache)
    if not (inst_plgs or inst_dlls or inst_assets or inst_bsa): return False
    cand_plgs = {Path(str(p)).stem.casefold() for p in man.get("plugins") or ()}
    cand_dlls = {Path(str(p)).stem.casefold() for p in man.get("dlls") or ()}
    if (inst_plgs and not (inst_plgs <= cand_plgs)) or (inst_dlls and not (inst_dlls <= cand_dlls)): return False
    cand_assets = {a for p in norm_paths if (a := _norm_asset(p))}
    cand_bsa = any(p.endswith(_QT5) for p in norm_paths)
    if (inst_assets or inst_bsa) and not (cand_assets or cand_bsa): return False
    if inst_plgs or inst_dlls: return True
    return bool(inst_assets) and len(inst_assets & cand_assets) >= max(1, (len(inst_assets) + 1) // 2)
def discover_renewal_spec(ctx, *, discover=False, save_mode="active_save", slots_path=None,
                          max_calls=40, click_output=None, query_fn=None, files_fn=None,
                          contents_fn=None, github_fn=None, write=False):
    import modops, modops_size as size
    import modops_requirements as rq
    from modops_vfs_engine import ordered_mods
    if save_mode not in size.SAVE_MODES: raise ValueError(f"invalid save_mode: {save_mode}")
    cfg = _slots_cfg(slots_path)
    catalogue = json.loads(Path(ctx.catalogue).read_bytes().decode("utf-8-sig"))
    rules = getattr(ctx, "rules", None) or {}
    prof = getattr(ctx, "profile_dir", None)
    on = {m.casefold() for m in ordered_mods(prof)} if prof and (Path(prof) / "modlist.txt").is_file() else None
    mo2, rows = getattr(ctx, "mo2", None) and Path(ctx.mo2), [e for e in catalogue.get("entries", ()) if isinstance(e, dict)]
    reg = [r for r in rq.build_installed_registry(mo2, prof, rows, write=write)["mods"] if r["enabled"] is not False] if mo2 and prof else []
    fids = {e.get("name"): e.get("fileid") for e in rows}
    real = {r["catalogue_name"]: r["folder"] for r in sorted(
        (r for r in reg if r["catalogue_name"]), key=lambda r: (
            r["fileid"] is not None and r["fileid"] == fids.get(r["catalogue_name"]),
            r["folder"].casefold() == r["catalogue_name"].casefold()))}
    existing = [{**e, "folder": f} for e in rows if e.get("enabled", True) and (n := e.get("name")) and (f := real.get(n, n)) and (on is None or f.casefold() in on)]
    by_modid = {m: e for e in existing for m in (*e.get("nexus_alias_modids", ()), e.get("modid")) if type(m) is int}
    by_repo = {str(e["repo"]).casefold(): e for e in existing if e.get("repo")}
    by_norm = {_norm_title(re.sub(rx, "", e["name"])): e for rx in _QT4 for e in existing}
    want_mids = tuple({m for sl in cfg.get("slots", ()) for kc in sl.get("known_candidates", ()) if type(m := kc.get("modid")) is int and m > 0})
    dl_idx, reg = _dl_index(ctx, want=want_mids, online=(discover and query_fn is None)), {"mods": [r for r in reg if not r["catalogue_name"]]}
    cached = lambda mid, fid: (dl_idx["by_id"].get((mid, fid)) if fid else dl_idx["by_mod"].get(mid)) if mid else None
    def is_pinned(c):
        nm = c.get("name")
        if mo2 and nm and size.dir_matches_cand(mo2 / "mods" / str(nm), c): return True
        if (c.get("sha256") and c.get("url")) or cached(c.get("modid"), c.get("fileid")): return True
        return bool(c.get("archive") and str(c["archive"]).casefold() in dl_idx["by_name"])
    calls, cap, qfn, peers, mirrors, tex = [0], min(int(max_calls), TIER_1_CALL_CAP), query_fn or modops.nexus_query, {}, all_direct_mirrors(), _resolve_texture_tier(ctx)
    match = lambda kc: by_modid.get(kc.get("modid")) or by_repo.get(str(kc.get("repo") or "").casefold()) or rq.match_installed_mod(reg, **kc) or by_norm.get(_norm_title(kc.get("name")))
    live = [sl for sl in cfg.get("slots", ()) if not sl.get("complementary") and any(map(match, sl.get("known_candidates", ())))]
    info = {}
    files = lambda mids, lim: _batch_mod_files(mids, query_fn=qfn, files_fn=files_fn, calls=calls, cap=lim)
    def resolve(mids, lim):
        picks = {m: ch for m, f in files(mids, lim).items() if (ch := _pick_main(f, tex))}
        return picks, _batch_mod_contents([(m, ch["fileId"]) for m, ch in picks.items()], query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap, sample=25)
    if discover:  # resolve successors' fileid and plugins for the download index
        mids = sorted({m for sl in live for kc in sl["known_candidates"] if not match(kc) and type(m := kc.get("modid")) is int and m > 0})
        picks, cm = resolve(mids, cap)
        info = {m: {"fileid": ch["fileId"], "size_bytes": ch.get("sizeInBytes"), "md5": ch.get("md5")} | ({"plugins": add.manifest_paths(cm[ch["fileId"]])["plugins"]} if cm.get(ch["fileId"]) is not None else {}) for m, ch in picks.items()}
    slots, progress, stop, mk_slot = {}, None, None, lambda cur, nx, terms, cat, cands: {"current": cur, "save_locked": save_mode == "active_save",
        "nexus_category": nx, "search_terms": terms, "category": cat, "candidates": cands}
    for sl in live:
        sid, cands, cur_id = sl["slot_id"], [], None
        for kc in sl.get("known_candidates", ()):
            cid = kc["id"]
            ssafe = kc.get("save_safe", sl.get("save_safe_default", False))
            if m_ent := match(kc):
                cur_id = cid
                cands.append(_cand_from_entry(m_ent, cid, quality_tier=kc.get("quality_tier", 1),
                             supersedes=kc.get("supersedes", ()), save_safe=ssafe, pin_verified=True))
            else:
                item = {**info.get(kc.get("modid"), {}), **kc, "category": sl.get("category", "Core")}
                if hit := cached(item.get("modid"), item.get("fileid")): item.setdefault("archive", hit.name)
                if discover and (pref := resolve_preferred_source(item, mirrors=mirrors, github_fn=github_fn)).get("sha256"):  # pinned only: auto
                    item.update(_src(pref), preferred_source=PREFERRED)
                elif discover and pref.get("archive") and not item.get("modid"):
                    item.update({k: pref[k] for k in _QT3 if pref.get(k) is not None})
                cands.append(_cand_from_entry(item, cid, quality_tier=kc.get("quality_tier", 2),
                             supersedes=kc.get("supersedes", ()), save_safe=ssafe, pin_verified=is_pinned(item)))
        if cur_id:
            slots[sid] = mk_slot(cur_id, sl.get("nexus_category"), sl.get("search_terms", ()), sl.get("category"), cands)
    cat_to_nx = {c["category"]: c["nexus_category"] for c in sorted((c for c in cfg.get("tier_expansion_categories", ()) if c.get("category")
                 and c.get("nexus_category")), key=lambda c: c.get("quota") or 0)}
    for c, nx in _QT2: cat_to_nx.setdefault(c, nx)
    kq = {kc["modid"]: kc.get("quality_tier", 1) for sl in cfg.get("slots", ())
          for kc in sl.get("known_candidates", ()) if type(kc.get("modid")) is int}
    qt = lambda e: kq.get(e.get("modid")) or e.get("quality_tier") or 1
    for eg in rules.get("exclusive_groups", ()):
        if (gid := f"exclusive-{eg.get('group', 'group')}") in slots: continue
        mids, mnames = set(eg.get("modids", ())), {str(n).casefold() for n in eg.get("mod_names", ())}
        if matched := [e for e in existing if e.get("modid") in mids or str(e.get("name", "")).casefold() in mnames]:
            cur, cmid, cname = matched[0], matched[0].get("modid"), matched[0]["folder"].casefold()
            seen = any((cmid is not None and m.get("modid") == cmid) or str(m.get("name", "")).casefold() == cname
                       for sl in slots.values() for m in sl["candidates"])
            if not seen:
                c_cat = cur.get("category") or "Core"
                cid = f"inst-{cmid or _norm_title(cur['name']).replace(' ', '-')}"
                grp = [e for e in rows if (e.get("name") or cur["name"]) != cur["name"]
                       and not e.get("superseded_by") and not _STALE.search(str(e["name"])) and (e.get("modid") in mids or str(e["name"]).casefold() in mnames)]
                ups = {}  # one candidate per higher-tier peer
                cur_lbl_eg = f"{cur.get('name') or ''} {cur.get('file_name') or ''}"
                cur_pbr_eg = bool(_PBR_RX.search(cur_lbl_eg))
                for e in (e for e in grp if qt(e) > qt(cur)):
                    cand_lbl_eg = f"{e.get('name') or ''} {e.get('file_name') or ''}"
                    if cur_pbr_eg and not _PBR_RX.search(cand_lbl_eg): continue
                    if not size.res_fits(tex, cur_lbl_eg, cand_lbl_eg): continue
                    eid = f"cat-{e.get('modid') or _norm_title(e['name']).replace(' ', '-')}"
                    if eid != cid: ups.setdefault(eid, _cand_from_entry(e, eid, quality_tier=qt(e), pin_verified=is_pinned(e)))
                own = _cand_from_entry(cur, cid, quality_tier=qt(cur), pin_verified=True)
                slots[gid] = mk_slot(cid, cat_to_nx.get(c_cat), [], c_cat, [own, *ups.values()])
    if discover:
        from modops_sort import entry_category
        seen_names = {str(m.get("name", "")).casefold() for sl in slots.values() for m in sl["candidates"]}
        stale = []
        seen_names |= {str(r).casefold() for x in existing for r in x.get("requires", ())}
        for e in existing:
            if e.get("patch_for") or type(e.get("modid")) is not int or e["modid"] < 1 or seen_names & {e["name"].casefold(), e["folder"].casefold()}: continue
            try:
                if (ec := entry_category(e)) in cat_to_nx: stale.append((int(e.get("file_date_epoch") or 0), e, ec))
            except ValueError: continue
        pol, chains = cfg.get("policy") or {}, cfg.get("upgrade_chains") or ()
        months = pol.get("staleness_months", 18) if pol.get("auto_replace_stale_same_category") else None
        chain_leg = lambda e: not e.get("core") and any(re.search(c["legacy"], str(e.get("name") or ""), re.I) for c in chains)
        plain_old = lambda e, u=1: months and is_stale_mod(e, months=months, mo2=mo2, undated=u)
        old = lambda e, u=1: plain_old(e, u) or bool(months and chain_leg(e))
        rr = size.stale_round(stale, old, mo2 and mo2 / "modops" / "renewal-scan-state.json")
        olds, seen_ids, stop, hits, picks, cmap = {str(e["modid"]) for _, e, _ in stale if old(e)}, (read_json_or(mo2 / "modops" / "renewal-scan-state.json") or {}).get("checked", {}) if mo2 else {}, None, {}, {}, {}
        try: dates = files([e["modid"] for ts, e, _ in rr if not ts and old(e)], cap // 4)
        except modops.ModopsError as exc: dates, stop = {}, _rate_limited(exc)
        for _, e, ec in rr:
            e.update({"file_date_epoch": f.get("date") for f in dates.get(e["modid"], ()) if f.get("fileId", f.get("file_id")) == e.get("fileid")})
            cid = f"inst-{e['modid']}"
            term = max(size.subject(e["name"]), key=lambda w: (len(w), w), default="")
            slots[f"stale-{e['modid']}"] = mk_slot(cid, cat_to_nx[ec], [term], ec, [_cand_from_entry(e, cid, quality_tier=1, pin_verified=True)])
        cur_rows = [*((f"stale-{e['modid']}", e) for _, e, _ in rr),
                    *((sid, {**c, "folder": c["name"]}) for sid, sl in slots.items() if not sid.startswith("stale-")
                      and (c := next((x for x in sl["candidates"] if x["id"] == sl["current"]), None)))]
        plain_aged, aged = {s for s, e in cur_rows if plain_old(e, 0)}, {s for s, e in cur_rows if old(e, 0)}
        cur_folders = {s: e.get("folder") for s, e in cur_rows}
        excl_pats, found, fps, blocked, inst_cache = _excl(cfg, existing), [], _c1_fps(ctx), blocked_fn(cfg), {}
        def _gd_scan(gd):
            if not gd.is_dir(): return None
            return tuple(p.name for p in gd.iterdir() if try_or(p.is_file, False, OSError)
                         and ((nl := p.name.casefold()) in _OFFICIAL_GD or (nl.startswith("cc") and nl.endswith(_QT1))))
        gd = Path(ctx.game) / "Data" if getattr(ctx, "game", None) else None
        game_data_plugins = try_or(lambda: _gd_scan(gd), None, OSError) if gd else None
        asks = [(sid, sl.get("nexus_category"), (sl.get("search_terms") or (None,))[0]) for sid, sl in sorted(slots.items(), key=lambda kv: (kv[0] not in aged, kv[0].startswith("stale-")))]
        try: stop or _batched([a for a in asks if a[1] or a[2]], None, lambda j, a: f"s{j}:" + _mods_frag(a[1], a[2], 8), lambda res, j: _published((res.get(f"s{j}") or {}).get("nodes") or ()),
                                   key=lambda a: a[0], query_fn=qfn, calls=calls, cap=cap - cap // 2, sink=hits)  # half is for contents
        except modops.ModopsError as exc: stop = _rate_limited(exc)
        for sid, nodes in hits.items():
            sl, cur = slots[sid], next((c for c in slots[sid]["candidates"] if sid.startswith("stale-")), None)
            seen_mids = {c.get("modid") for c in sl["candidates"]}
            for nd in nodes:
                mid, txt = nd.get("modId"), (nm := str(nd.get("name") or "")) + f" {nd.get('summary') or ''}"
                if (type(mid) is int and mid > 0 and mid not in seen_mids and not match(kc := {"modid": mid, "name": nm}) and not blocked(kc)
                        and (nd.get("modCategory") or {}).get("name") != "Modders Resources"
                        and not any(p.search(txt) for p in excl_pats) and not _bad_rt(txt) and not _STALE.search(nm) and not _NON_MOD.search(nm)
                        and (cur is None or _chain_match(cur["name"], nm, chains) or size.same_subject(cur["name"], nm, nd.get("summary")))):
                    found.append((sid, nd, txt))
        try: picks, cmap = ({}, {}) if stop else resolve([*dict.fromkeys(nd["modId"] for _, nd, _ in found)], (calls[0] + cap + 1) // 2)
        except modops.ModopsError as exc: stop = _rate_limited(exc)
        seen_ids = {**seen_ids, **{s[6:]: int(time.time()) for s in hits if s.startswith("stale-") and not (stop and any(s == f[0] for f in found))}}
        progress = {"checked": len(olds & set(seen_ids)), "old": len(olds), "stopped": stop}
        for sid, nd, txt in found:
            cs = slots[sid]["candidates"]
            if not (ch := picks.get(mid := nd["modId"])) or any(c["id"] == f"nx-{mid}" for c in cs + peers.get(sid, [])): continue
            raw_paths = cmap.get(fid := ch["fileId"])
            man = add.manifest_paths(raw_paths)
            known = raw_paths is not None
            norm_paths = [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/").casefold() for p in (raw_paths or ())]
            has_data = bool(man["plugins"] or any(_SKSE_DLL.search(p) for p in man["dlls"]) or any(add.DATA_PATH.search(p) or p.endswith(".bsa") for p in norm_paths) or not norm_paths)
            has_exe = any(p.endswith(".exe") for p in norm_paths)
            if _NON_MOD.search(str(ch.get("name") or "")) or (known and (has_exe and not has_data or not has_data)): continue
            nm, fn, fd = str(nd.get("name") or ""), str(ch.get("name") or ""), str(ch.get("description") or "")
            ch_txt = f"{fn} {fd}"
            cand_q = {"name": nm, "modid": mid, "file_name": fn,
                      "file_version": str(ch.get("version") or ""), "file_description": fd,
                      "summary": str(nd.get("summary") or ""),
                      "nexus_category": str((nd.get("modCategory") or {}).get("name") or ""), "category": slots[sid]["category"],
                      "file_paths": raw_paths or (), "file_paths_truncated": len(raw_paths or ()) >= 60, "dll_paths": man["dlls"],
                      "dlls": bool(man["dlls"]), "plugins": man["plugins"], "tags": nd.get("tags") or ()}
            q_rej = screen_candidate_quality(cand_q, existing, texture_tier=tex, game_data_plugins=game_data_plugins)
            if (q_rej == "INCOMPATIBLE_DLL_RUNTIME" and not sid.startswith("stale-") and not wrong_build(ch)
                    and not _hard_bad_dll(mid, man["dlls"], f"{txt} {ch_txt}") and _has_ok17_dll(ch_txt)
                    and not _is_vr_only(nm, fn, str(nd.get("summary") or ""), cand_q["nexus_category"], nd.get("tags") or ())):
                q_rej = None
            if q_rej: continue
            dll_ok = (not man["dlls"]) or (not wrong_build(ch) and _has_ok17_dll(f"{txt} {ch_txt}"))
            if man["dlls"] and not dll_ok: continue
            plugs = man["plugins"]
            esl = known and all(p.casefold().endswith(".esl") for p in plugs)
            qt = _peer_tier(nd.get("endorsements"), txt, pol, fps, tex, nd) + (sid in aged)
            peer_name = _safe_name(nm or f"nx-{mid}", mid, set())  # it becomes the mod folder
            pin = is_pinned({"id": f"nx-{mid}", "modid": mid, "fileid": fid, "name": peer_name, "archive": ch.get("name")})
            pref = resolve_preferred_source({"kind": "nexus", "modid": mid, "fileid": fid}, mirrors=mirrors, github_fn=github_fn) if _mirror_for({"modid": mid}, mirrors) else {}
            auto = _src(pref) | {"preferred_source": PREFERRED} if _pin_ok(pref) else {}
            peer = {  # advisory: same-category peers prove no supersession
                "id": f"nx-{mid}", "name": peer_name, "modid": mid, "fileid": fid, "version": ch.get("version"), "size_bytes": ch.get("sizeInBytes"), "category": slots[sid]["category"], "quality_tier": qt,
                "cht_coverage": 0.0, "esl": esl, "supersedes": [], "known_defects": 0, "full_slots": 0 if esl else len(plugs), "plugins": plugs, "dll": bool(man["dlls"]),
                "runtimes": ["1.7.104"] if man["dlls"] else [],
                "save_safe": known and not plugs, "contents_known": known, "md5": ch.get("md5"),
                "pin_verified": pin or bool(auto), "archive": fn, "url": _nx_files(mid, fid), **auto}
            peers.setdefault(sid, []).append(peer)
            if sid not in aged or not cs: continue
            cur_c = next((c for c in cs if c["id"] == slots[sid]["current"]), cs[0])
            cn = cur_c["name"]
            cur_ts = int(cur_c.get("file_date_epoch") or 0)
            cand_ts = int(ch.get("date") or 0)
            up_yr = int(u) if (u := str(nd.get("updatedAt") or "")[:4]).isdigit() else 0
            cur_yr = time.gmtime(cur_ts).tm_year if cur_ts > 0 else 0
            older_id_gap = 180 * 86400 if mid < int(cur_c.get("modid") or 0) else 0
            newer_ok = not (cur_ts > 0 and cand_ts > 0 and cand_ts <= cur_ts + older_id_gap) and not (cur_yr > 0 and up_yr > 0 and up_yr < cur_yr)
            if cur_ts > 0 and cand_ts <= 0 and up_yr <= cur_yr and mid < int(cur_c.get("modid") or 0): newer_ok = False
            cur_lbl = f"{cn} {cur_c.get('file_name') or ''}"
            cand_lbl = f"{nm} {fn}"
            cur_fld = cur_folders.get(sid)
            cur_dir = _safe_mod_dir(mo2, cn, cur_fld)
            cur_pbr = bool(_PBR_RX.search(cur_lbl)) or bool(
                cur_dir and any((cur_dir / sub).is_dir() for sub in _QT0))
            pbr_ok = not (cur_pbr and not _PBR_RX.search(cand_lbl))
            res_ok = size.res_fits(tex, cur_lbl, cand_lbl) and not (tex == "4K" and _HI_RES_RX.search(cur_lbl) and not _HI_RES_RX.search(cand_lbl))
            chain_hit = _chain_match(cn, nm, chains)
            subj_ok = chain_hit if sid not in plain_aged else (chain_hit or size.same_subject(cn, nm, nd.get("summary")))
            if known and dll_ok and newer_ok and pbr_ok and res_ok and qt - cur_c["quality_tier"] > 2 and subj_ok:
                if chain_hit or (verdict := _says("same_function", {"new": txt[:400], "installed": cn})) == "yes" or (
                        verdict is None and _det_replacement_ok(cn, nm, nd.get("summary"), norm_paths, man, mo2, chains, size, folder=cur_fld, cache=inst_cache)):
                    cs.append(peer)  # hysteresis: 2+ tiers up
        try: stop or size.pin_nexus_md5(slots, cached, query_fn=qfn, calls=calls, cap=cap)
        except modops.ModopsError as exc: stop = progress["stopped"] = _rate_limited(exc)
    has_prof = mo2 and prof and Path(prof).is_dir()
    clean_slots = {k: {"current": v["current"], "save_locked": v["save_locked"],
                       "candidates": v["candidates"]} for k, v in slots.items()}
    swaps = has_prof and any(r["decision"] == "UPGRADE_REPLACE" for r in size.plan_slot_renewals(clean_slots).values())
    soft_refs, soft_warn = size.scan_profile_soft_refs(ctx) if swaps else ({}, [])  # reads every script of the profile: only for a real swap
    _arbitrate_renewal_ties(clean_slots, soft_refs=soft_refs)
    plan = size.plan_slot_renewals(clean_slots, soft_refs=soft_refs)
    clicks = []
    for sid, rw in plan.items():
        if rw["decision"] == "BLOCKED_UNVERIFIED_SOURCE" and rw.get("id"):
            c = next((x for x in clean_slots[sid]["candidates"] if x["id"] == rw["id"]), {})
            if (mid := c.get("modid")) or _valid_gh_repo(c.get("repo")):
                fid, page = c.get("fileid"), f"https://github.com/{c.get('repo')}/releases/latest"
                cur = next((x for x in clean_slots[sid]["candidates"] if x["id"] == rw["current"]), {})
                clicks.append({"slot": sid, "replaces": cur.get("name"), "version": c.get("version"), "modid": mid, "fileid": fid, "size_bytes": c.get("size_bytes"), "name": c.get("name") or rw["id"], "url": c.get("url") or (_nx_files(mid, fid) if mid else page),
                               "reason": f"replaces {rw.get('current')} (tier/score {rw.get('score')})"})
    if write and discover and mo2:  # asked again every run until replaced: a download may have arrived
        doc = read_json_or(path := mo2 / "modops" / "renewal-scan-state.json") or {}
        found = [clean_slots[s]["candidates"][0]["modid"] for s, r in plan.items() if s.startswith("stale-") and r["id"] != r["current"]] + (doc.get("found", []) if stop else [])
        write_json(path, {**doc, "schema": "modops.renewal-scan-state.v1", "checked": seen_ids, "found": found})
    page = _oc().publish_optional(ctx, "renewals", clicks, click_output, bool(write and not stop and (discover or clicks)))  # cut off: the page keeps its list
    return {"schema": "modops.renewal-spec.v1",
            "tier": size.profile_size(ctx) or catalogue.get("scale", {}).get("size", 1000), "save_mode": save_mode,
            "slots": clean_slots, "soft_refs": soft_refs, "soft_warnings": soft_warn, "plan": plan, "owner_click_needed": clicks, "peers": peers,
            "click_page": page, "progress": progress, "api_calls": calls[0]}
