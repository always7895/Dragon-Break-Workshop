"""Mod sources: community policy, mirrors, tier curation and renewal discovery."""
import json, os, re, time
from collections import Counter
from functools import lru_cache
from itertools import chain
from pathlib import Path
from urllib.parse import quote, urlsplit
import modops_add as add
from modops_shared import read_json, read_json_or, write_json
COMMUNITY_SOURCES = Path(__file__).resolve().parents[1] / "config" / "community-sources.json"
class SourceRefused(RuntimeError): code = property(lambda self: self.args[0])
def _oc(): return __import__("modops_owner_click")
def _typed(path, kind):
    if (data := read_json(path)).get("schema") != f"modops.{kind}.v1": raise ValueError(f"{kind}.json: wrong schema")
    return data
def community_policy(path=COMMUNITY_SOURCES): return _typed(path, "community-sources")
_NSFW_PATH = re.compile(r"/(?:18\+|nsfw|adult|ljubov_18|sexlab|ostim)(?:/|$)", re.I)
def classify_community_url(url, closure=None, *, policy=None):
    """(auto_direct | nexus_api_or_click | community_click_card | refused, host, platform) per network-closure.json and allow_nsfw."""
    import modops_net
    c, pol = closure or read_json(COMMUNITY_SOURCES.with_name("network-closure.json")), policy or community_policy()
    try: u = modops_net.check_url(url, (*c["hosts"], *c["owner_page_hosts"]), host_suffixes=c["nexus_cdn_suffixes"])
    except modops_net.NetRefused as exc: return "refused", str(exc.args[-1]), "unlisted"
    host = u.hostname.casefold()
    if not host or host.startswith(".") or ".." in host: return "refused", host, "unlisted"
    if pol.get("allow_nsfw") is not True and (any(host in {h.casefold() for h in t.get("nsfw_hosts", ())} for t in pol.get("tiers", ())) or _NSFW_PATH.search(u.path or "")): return "refused", host, "nsfw_disabled"
    plat = next((p for k, p in PLATFORM_KEYS if k in host), "other")
    return ("nexus_api_or_click" if plat == "nexus" else "auto_direct" if host in {h.casefold() for h in c["hosts"]} else "community_click_card"), host, plat
def _auto(url): return classify_community_url(url)[0] == "auto_direct"
_SHA = re.compile(r"[0-9a-f]{64}")
class RequirementsSchemaError(RuntimeError): """GraphQL schema/validation failure: halt the whole batch, never cache."""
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
    def requirements_batch_size(self): return 1 if self._nexus is not None else 12
    def requirements_batch(self, modids):
        if not modids or len(modids) > self.requirements_batch_size or any(type(m) is not int or m < 1 for m in modids): raise ValueError("invalid requirement batch")
        if self._nexus is not None: return {m: self.metadata({"kind": "nexus", "modid": m}) for m in modids}
        import modops
        frags = [f'r{i}:mod(modId:"{m}",gameId:1704){{modRequirements{{nexusRequirements(count:40){{nodes{{modId modName url notes externalRequirement}}}}dlcRequirements{{gameExpansion{{name}}}}}}}}' for i, m in enumerate(modids)]
        try: res = modops.nexus_query("query { " + " ".join(frags) + " }", {})
        except modops.ModopsError as exc:
            if "never downloading from website" in str(exc).casefold(): raise RequirementsSchemaError("Nexus GraphQL validation errors") from exc
            raise
        if not isinstance(res, dict) or res.get("errors"): raise RequirementsSchemaError("Nexus GraphQL validation errors")
        mapped = {}
        for i, mid in enumerate(modids):
            info = res.get(f"r{i}")
            data = info.get("modRequirements") if isinstance(info, dict) else None
            nexus, dlc = data.get("nexusRequirements") if isinstance(data, dict) else None, data.get("dlcRequirements") if isinstance(data, dict) else None
            nodes, dlc_list = nexus.get("nodes") if isinstance(nexus, dict) else None, dlc if isinstance(dlc, list) else None
            if not isinstance(nodes, list) or dlc_list is None: mapped[mid] = {"requirements_unverified": True, "requirements": []}
            else: mapped[mid] = {"requirements": [n for n in nodes if not re.search(add.JUDGE["optional"], str((n or {}).get("notes") or ""))] + add.dlc_rows(dlc_list)}  # "only for the patch" is no requirement
        return mapped
    def identify(self, url):
        parsed = add.parse_url(url)
        return parsed if "verdict" not in parsed and parsed["kind"] in ("nexus", "github") else None
    def metadata(self, item):
        kind = item.get("kind")
        if kind == "nexus":
            info = (self._nexus or add.nexus_metadata)(item["modid"])
            if not isinstance(info, dict): raise ValueError("Nexus metadata must be an object")
            info = dict(info)
            if info.get("contents") is None and type(item.get("fileid")) is int and item["fileid"] > 0:
                if (idx := (self._contents or add.nexus_file_contents)(item["modid"], item["fileid"])) is not None: info["contents"] = idx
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
def _bad_rt(txt, name=None): return bool(add.BAD_RUNTIME.search(txt) and not add.OK_RUNTIME.search(txt if name is None else name))
_BUILD = re.compile(r"(?<![\d.])1\.(5\.(?:39|53|62|73|80|97)|6\.\d{3,4}|7\.\d{2,3})(?!\d)(\s*\+)?")
def wrong_build(f):
    """True when the file's name or description says it is made for another game build (1.5.97, 1.6.x, GOG, VR) or an older framework."""
    name = f"{f.get('name')} {f.get('version')}"
    text = re.sub(r"<[^>]*>|\[/?\w[^\]]*\]", " ", f"{f.get('name')} {f.get('description') or ''}")
    if _bad_rt(name, str(f.get("name") or "")) or _bad_rt(text): return True
    builds = _BUILD.findall(text)
    onward = re.search(r"(?i)(?:1\.(?:5|6|7)\.\d+\W*(?:and|or) (?:above|higher|newer|later|up)\b|>=\s*1\.(?:5|6|7)\.\d+)", text)
    if any(b.startswith("7.") for b, _ in builds) or onward or any(plus for _, plus in builds): return False
    return bool(builds or re.search(r"(?i)\d\W*(?:and|or) (?:below|lower|older|earlier)\b", text))
def _nx_files(mid, fid=None): return f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?tab=files" + (f"&file_id={fid}" if fid else "")
def _norm_title(val): return re.sub(r"[^a-z0-9]+", " ", str(val or "").casefold()).strip()
_nk = lambda v: _norm_title(v).replace(" ", "")
_spaced = lambda v: re.sub(r"(?<=[a-z])(?=[A-Z])|[_.-]+", " ", v)  # OneClickPowerAttack -> One Click Power Attack
_VER = re.compile(r"(?i)(?:[\s._-]+v?\d+\.[\w.+-]*)+$|\.FOMOD\b.*$|\.(?:7z|zip|rar)$")
def _idents(e):  # version-free keys: name with and without its acronym, repo slug, release archive
    nm, repo = _VER.sub("", str(e.get("name") or "")), str(e.get("repo") or "")
    out = [nm, repo.split("/")[-1], _VER.sub("", str(e.get("archive") or "")) if repo else ""]
    m = re.fullmatch(r"([A-Z]{2,6}) - (.+)|(.+?) \(([A-Z]{2,6})\)", nm)  # FSMP - Faster HDT-SMP
    if m and re.match(".*".join(m[1] or m[4]), m[2] or m[3], re.I): out.append(m[2] or m[3])
    return {k for v in out if (k := _nk(v))}
_NON_MOD = re.compile(  # MO2 plugins, standalone tools, AI trainers and modder resources ship no Skyrim mod
    r"(?i)openshield|wireclaw|(?<![a-z0-9])(?:mo2|mod ?organizer(?: ?2)?)[ _-]?(?:plugin|extension|dependency)"
    r"|modorganizer-|cmake|hlslkit|\bworkflows\b|(?:skse|plugin)[ _-]template"
    r"|\bxvatrainer\b|\bxvasynth\b(?!\s+(?:voiced|cleanup|voice|pack|patch|lines?)\b)|\bvoice ?(?:trainer|synth)\b|\bmodder'?s? ?resource\b"
    r"|\b(?:outfit ?studio|xlodgen|sseedit|wrye ?bash|nifskope|creation ?kit|cathedral ?assets ?optimizer"
    r"|vramr|pgpatcher|parallaxgen|easynpc|synthesis|zedit|mator ?smash|bethini|champollion|caprica|pynifly|hkxcmd)\b")
_SKSE_DLL = re.compile(r"(?i)(?:^|/)skse/plugins/[^/]+\.dll$")
_PBR_RX = re.compile(r"(?i)(?<!non[ -])(?<!not )(?<!no )(?<![a-z0-9])(?:true\s*pbr|pbr(?:ed)?|complex materials?)(?![a-z0-9])")
_TOOL_LANGS = {"Python", "Go", "Shell", "PowerShell", "C#", "Java", "CMake"}
_NO = r"(?i)(?<!non[ -])(?<!not )(?<!no )(?<![a-z0-9])"
_LIGHT = re.compile(_NO + r"(?:esp-?fe|esl(?:[ -]?(?:flag(?:ged)?|i?fied))?)(?![a-z0-9])")
_LIGHT_SUM = re.compile(  # a plain statement, not "an ESL version is available"
    _NO + r"(?:esp-?fe|esl[ -]?(?:flagged|i?fied)|(?:flagged|marked) (?:as )?(?:an )?esl)\b(?! +(?:version|option|patch))")
def _is_light(r):  # an unmarked .esp stays Full; install measures the real header
    pl, txt = r.get("plugins") or (), f"{r.get('name')} {r.get('summary')}"
    return (all(p.casefold().endswith(".esl") for p in pl) or True in (r.get("esl"), r.get("light"))
            or bool(_LIGHT.search(r.get("file_name") or "") or len(pl) == 1 and _LIGHT_SUM.search(txt)))
_STALE = re.compile(r"\(\s*super[sc]eded\s*\)|\b(?:obsolete|deprecated)\b", re.I)
def _safe_name(raw, mid, seen):
    plain = lambda s: re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", str(s))).strip(" .")
    mid, n = plain(mid), 1
    clean = out = plain(raw or "")[:155].strip(" .") or f"Nexus {mid}"
    if re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", clean, re.I): clean = out = f"Mod {clean} {mid}"
    while out.casefold() in seen: out, n = f"{clean[:140].strip(' .')} ({mid}{f'-{n}' if n > 1 else ''})", n + 1
    seen.add(out.casefold())
    return out
def _slots_cfg(path=None): return _typed(path or RENEWAL_SLOTS_FILE, "renewal-slots")
def blocked_fn(cfg=None):
    cfg = cfg or _slots_cfg()
    key = lambda v: _nk(v) or str(v or "").casefold()
    ids, names = {str(i) for i in cfg.get("blocked_modids") or () if i}, {key(n) for n in cfg.get("blocked_names") or () if n}
    return lambda e: str(e.get("modid")) in ids or key(e.get("name")) in names or key(e.get("repo")) in names
def _dl_index(ctx, want=()):
    import modops
    idx = {"by_id": _oc().arrived(ctx, want), "by_mod": {}, "by_name": {}}
    xd = (getattr(ctx, "local_settings", None) or {}).get("extra_download_dirs")
    for root in (getattr(ctx, "downloads", None), getattr(ctx, "download_cache", None), *(xd if isinstance(xd, list) else ())):
        if not root or not Path(root).is_dir(): continue
        rows = modops.cache_index(Path(root))  # cached archives carry no MO2 .meta
        for p in sorted(Path(root).iterdir(), key=lambda q: (q.stat().st_mtime_ns, q.name), reverse=True):
            if not p.is_file() or p.suffix.lower() not in (".7z", ".zip", ".rar"): continue
            idx["by_name"].setdefault(p.name.casefold(), p)
            mt = meta.read_text(encoding="utf-8-sig", errors="replace") if (meta := p.with_name(p.name + ".meta")).is_file() else ""
            mid, fid = (int(m.group(1)) if (m := re.search(rf"^{k}=(\d+)", mt, re.M)) else 0 for k in ("modID", "fileID"))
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
    """One call per key through single, else `step` aliased GraphQL fragments per call, up to the call cap."""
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
# top-level value lists are ANDed (live: 0 hits): the extensions go in an OR group
_ORS = '[{op:OR,fileExtensionExact:[{value:".esp"},{value:".esm"},{value:".esl"},{value:".dll"}]}]'
def _batch_mod_contents(pairs, *, query_fn, contents_fn, calls, cap, sink=None, sample=0):  # None: unknown; sample: other files too
    frag = lambda j, p: f'a{j}:modFileContents(filter:{{fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}]}},count:{sample or 1}){{totalCount nodes{{filePath}}}} c{j}:modFileContents(filter:{{op:AND,fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}],filter:{_ORS}}},count:60){{nodes{{modId filePath}}}}'
    return _batched(pairs, contents_fn and (lambda p: contents_fn(*p)), frag, lambda res, j: ((res.get(f"c{j}") or {}).get("nodes") or []) + (a.get("nodes") or [])[:sample] if (a := res.get(f"a{j}") or {}).get("totalCount") else None,
                    key=lambda p: p[1], query_fn=query_fn, calls=calls, cap=cap, sink=sink, step=20)
TEX_TIERS = ("1K", "2K", "4K")
def _tex_key(f, tier):
    nm = str(f.get("name") or "").casefold()
    nv = f"{nm} {f.get('version') or ''}".casefold()
    hit = lambda rx, s=nm: bool(re.search(rf"(?<![a-z0-9])(?:{rx})(?![a-z0-9])", s))
    t = ((2 if tier == "4K" and hit("pbr") else 1 if tier == "2K" and hit("pbr") else 0)
         + (-4 if tier in ("1K", "2K") and hit("8k", nv) else
            -3 if tier == "1K" and hit("4k", nv) else
            -2 if tier == "2K" and hit("4k", nv) else
            -2 if tier == "4K" and hit("8k", nv) else
            -4 if tier == "4K" and hit("1k|x1024|512|performance|lite|reduced|low[ _-]?res|mid[ _-]?quality|downscale|fps[ _-]?boost") and not hit("4k|cubemaps?") else
            3 if tier == "4K" and hit("4k") and not hit("1k|2k") else
            2 if tier == "4K" and hit("4k") else
            3 if tier == "2K" and hit("2k") and not hit("1k|4k") else
            3 if tier == "1K" and hit("1k|performance|lite") and not hit("2k") else
            1 if hit("2k") else 0))
    p = (2 if hit("no[ _-]?esps?|pluginless", nv) else 0) + (1 if hit("esl|espfe", nv) else 0)
    return t, p
_LOW_4K = re.compile(r"(?i)(?<![a-z0-9])(?:with[-_ ]low[-_ ]res|low[-_ ]res[-_ ]textures?|mid[-_ ]quality[-_ ]pack|fps[-_ ]?boost|x1024|512)(?![a-z0-9])")
_ADDON_MAIN = re.compile(  # supplements lose to the base main file
    r"(?i)\b(?:update|hotfix|fix(?:es)?|patch(?:es)?|add-?on|part\s*(?:[2-9]|\d{2,}|ii+|two|three|four)|after\s+main|meshes?\s+only|resources?|optional)\b")
_FILLER_RX = re.compile(
    r"(?i)\b(?:cheat room|god mode|pose pack|screenshot studio|t-?pose|"
    r"racemenu preset|bodyslide preset|cbbe preset|character preset|savegame|joke mod|meme mod)\b")
_PATCH_TITLE = re.compile(
    r"(?i)\b(?:compatibility patch|consistency patch(?:es)?|patch compendium|patch hub|patch for|patches for|refit for|addon for|add-?on for)\b"
    r"|(?:\s+-\s+.+\b(?:patch|refit|add-?on)\b)$")
_OLD_TEX_AIO = re.compile(
    r"(?i)\b(?:skyrim\s*20[12][0-9x]|skyrim\s*hd(?:[\s_-]+(?:se|2k))?|skyland|noble skyrim|osmodius|"
    r"clevercharff|project clarity|vivid landscapes|tamrielic textures|septentrional landscapes|"
    r"mystiriousdawn|optimized\s+sse\s+textures|tamriel\s+retextured|pfuscher'?s?\s+mods|"
    r"riton(?:'?s)?\s+(?:solitude|whiterun|windhelm|riften|markarth|farmhouse|fort|aio|skyrim|architecture|retexture|imperial|nordic|all)|"
    r"ancient\s+af|stony\s+af|tomato'?s|illustrious\s+whiterun|atlantean\s+landscape|cathedral\s+landscapes|"
    r"majestic\s+(?:landscapes|mountains)|mrf'?s\s+(?:solitude|riften|markarth|whiterun|windhelm|castle|white))\b")
_ARCH_TEX_RX = re.compile(
    r"(?i)\b(?:landscapes?|architecture|whiterun|solitude|windhelm|riften|markarth|"
    r"farmhouses?|nordic\s+ruins|dwemer\s+ruins|imperial\s+forts?|high\s+hrothgar|"
    r"castle\s+volkihar|sovngarde|mountains?(?!\s+flowers?\b)|roads?(?!\s+signs?\b)|caves?|mines?|wood)\b")
_ARCH_PROP_EXCL = re.compile(
    r"(?i)\b(?:doors?|gates?|bench(?:es)?|braziers?|bridges?|leaves|flowers?|flora|plants?|shrubs?|grass|bookstores?|snazzy)\b")
_TEX_OVERHAUL_RX = re.compile(
    r"(?i)(?<![a-z0-9])(?:aio|overhaul|retexture|remake|remastered|512|1k|2k|4k|8k|1024|2048|low[-_ ]?res|downscale)(?![a-z0-9])")
_LOW_RES_TEX_RX = re.compile(r"(?i)(?<![a-z0-9])(?:512|1k|2k|1024|2048|low[-_ ]?res|downscale)(?![a-z0-9])")
_VISUAL_DOWNGRADE = re.compile(
    r"(?i)\b(?:the\s+fps\s+mod|fps\s+boost(?:er)?|insignificant\s+object\s+remover|"
    r"shadow\s+remover|remove\s+(?:all\s+)?shadows?|(?<!cast\s)no\s+shadows?|"
    r"no\s+grass(?!\s+in\s+objects\b)|potato\s+(?:mode|textures?|skyrim|graphics)|"
    r"ultra[- ]?performance|(?:performance|lite|low[- ]?res)\s+downscal\w*|"
    r"texture\s+downscal\w*|downscaled?\s+textures?)\b")
_VIS_UPGRADE_CTX = re.compile(r"(?i)\b(?:footprints|wearable\s+lanterns?|inverse\s+square\s+lighting)\b")
_NORDIC_UI_BASE = re.compile(
    r"(?i)^nordic\s+ui\b(?!.*\b(?:patch|preset|bar|widget|markers?|quickloot|console|wait\s+menu|keyword|tutorial|active\s+effects)\b)")
_UI_CONFLICT_RX = re.compile(
    r"(?i)(?:\bdear\s+diary\b(?!.*\bkeywords?\b)|\b(?:untarnished|edge)\s+ui\b|"
    r"\b(?:main\s+)?menu\s+replacers?\b|(?<![a-z0-9-])(?:skyui|ui)\s+(?:theme|skin|reskin|replacer|overhaul)\b|\binterface\s+overhaul\b)")
_MCO_TOK = re.compile(r"(?i)(?<![a-z0-9])(?:mco|adxp|skysa|dmco)(?![a-z0-9])")
_OAR_TOK = re.compile(r"(?i)(?<![a-z0-9])oar(?![a-z0-9])")
_ED_TAIL = re.compile(
    r"(?i)(?:[\s._-]+(?:sse|se|ae|le|final|lite|special edition|anniversary edition|official)"
    r"|\s*\((?:rwt|rw2|rdo|lotd|caco|3dnpc|sse|se|ae)\))+$")
_OPT_DEP_CLAUSE = re.compile(
    r"(?i)\((?:compatible\s+with|with\s+[^)]*\bsupport|plus\s+[^)]*\bpatch|for\s+vanilla\s+and\b)[^)]*\)"
    r"|\b(?:vanilla\s+and\s+|compatible\s+with\s+).*$")
def _union_rx(pats):
    parts = [f"(?i:{p[4:]})" if p.startswith("(?i)") else f"(?:{p})" for p in pats]
    return re.compile("|".join(parts)) if parts else None
_BASE_SLOTS = _typed(RENEWAL_SLOTS_FILE, "renewal-slots")
PLATFORM_KEYS = tuple(tuple(p) for p in _BASE_SLOTS.get("platform_keys", ()))
_OVERHAUL_DEPS = tuple((re.compile(m), re.compile(b)) for m, b in _BASE_SLOTS.get("overhaul_deps", ()))
_OVERHAUL_ANY = _union_rx([m for m, _ in _BASE_SLOTS.get("overhaul_deps", ())])
_FREE_CC = frozenset(p.casefold() for p in _BASE_SLOTS.get("free_cc", ()))
_PAID_CC_PACKS = tuple((re.compile(p), tuple(c.casefold() for c in cs)) for p, cs in _BASE_SLOTS.get("paid_cc_packs", ()))
_PAID_CC_ANY = _union_rx([p for p, _ in _BASE_SLOTS.get("paid_cc_packs", ())])
_CC_VANILLA_MULTI = re.compile(r"(?i)\b(?:blackreach|oblivion\s+gates?|there\s+is\s+no\s+umbra)\b")
_CC_EXPLICIT_TAG = re.compile(r"(?i)\(\s*cc\s*\)")
_CC_FREE_WORDS = re.compile(r"(?i)\b(?:fishing|saints|seducers|rare\s+curios|survival)\b")
_CC_MENU_RM = re.compile(r"(?i)\b(?:no\s+(?:more\s+)?creation\s+club|(?:remove|hide|disable)\s+[^\n]{0,30}\bcreation\s+club)\b")
_TRAPS = _BASE_SLOTS.get("curation_traps") or {}
_BAD_DLL_IDS = frozenset(_TRAPS.get("bad_dll_modids", ()))
_BAD_DLL_NAMES = frozenset(n.casefold() for n in _TRAPS.get("bad_dll_names", ()))
_STACK_CONFLICTS = tuple((r["reason"], re.compile(r["cand"]), re.compile(r["active"])) for r in _TRAPS.get("stack_conflicts", ()))
_STACK_ANY = _union_rx([r["cand"] for r in _TRAPS.get("stack_conflicts", ())])
_MTD_ACT = re.compile(_TRAPS["music_non_mtd_active"]) if _TRAPS.get("music_non_mtd_active") else None
_MTD_CAND = re.compile(_TRAPS["music_non_mtd_cand"]) if _TRAPS.get("music_non_mtd_cand") else None
_CC_PLG_RX = re.compile(r"(?i)\bcc[a-z]{6}\d{3}-[a-z0-9_-]+\.es[ml]\b")
_CC_DIR_RX = re.compile(r"(?i)(?:^|/)creationclub/([a-z]{6}\d{3})/")
_OLD_ANIM_FW = re.compile(
    r"(?i)(?:^|\b)(?:fores new idles|fnis(?:\s+(?:se|behavior|creature|pcea2?))?|nemesis unlimited behaviou?r|"
    r"dynamic animation replacer|attack\s*-\s*mco|adxp\s*\|\s*mco|modern combat overhaul|"
    r"dodge\s*-\s*mco|\bdmco\b|\bskysa\b|attack behavior revamped|combat gameplay overhaul|"
    r"for honor power attacks?|one click power attacks?|simple power attacks?)\b")
_OLD_ANIM_MOVESET = re.compile(r"(?i)\b(?:mco|adxp|skysa|dmco|fnis\s+only|dar\s+only|not\s+compatible\s+with\s+oar)\b")
_OLD_ANIM_PATH = re.compile(
    r"(?i)(?:^|/)(?:tools/generatefnis_for_users/|meshes/actors/character/behaviors/fnis_|"
    r"skse/plugins/dynamicanimationreplacer\.dll|nemesis_engine/mod/(?:mco|dmco|skysa|adxp)/)")
_NEG_FNIS = re.compile(r"(?i)\b(?:no|without|does not require|doesn'?t require|replaces?|supersedes?)\s+(?:fnis|dar|nemesis|mco|skysa)\b")
_BFCO_RX = re.compile(r"(?i)\bbfco\b")
_MODERN_ANIM_RX = re.compile(r"(?i)(?:^open animation replacer\b|^bfco\b|^pandora behaviou?r)")
_TEX_NX_CATS = frozenset(("Models and Textures", "Landscape Changes", "Environmental"))
_WS_PATH = re.compile(r"(?i)(?:^|/)(?:(?:meshes|textures)/terrain/([^/]+)/|lodsettings/([^/.]+)\.lod$)")
_VANILLA_WS = frozenset(("tamriel", "solstheim", "dlc2solstheimworld", "dlc01falmervalley", "dlc01soulcairn",
                         "dlc2apocryphaworld", "sovngarde", "blackreach", "skuldafnworld"))
_PRE17_DLL = re.compile(
    r"(?i)(?:(?<![\d.v])1\.5\.(?:39|53|62|73|80|97)(?!\d)|(?<![\d.v])1\.6\.(?:353|640|659|1130)(?!\d)"
    r"|\b(?:for\s+(?:skyrim\s+)?)?1\.6\.1170(?:\s+only)?\b(?!\+)|\b1170\b(?!\+)|\bpre[- ]?1\.7\b)")
_OK17_DLL = re.compile(
    r"(?i)(?:(?<![\d.])1\.7\.(?:99|1\d\d)\+?|\b1\.6\.\d+\+|\bcommonlibsse[- ]?ng\b|\bng\b"
    r"|\b1\.6\.\d+\s*(?:onward|(?:and|or)\s+(?:above|newer|higher|later|up)))")
_REQ_RX = re.compile(r"(?i)\brequires?\s+([^.;!\n]{3,80})")
_LEGACY_SUMM_RX = re.compile(r"(?i)\b(?:requires?\s+(?:fnis|dar|mco|skysa|dmco|nemesis)\b|fnis\s+only|dar\s+only|mco\s+only)")
_DASH_SPLIT = re.compile(r"\s*-\s+")
_COMPAT_RX = re.compile(r"(?i)\bcompat(?:ibility)?\b")
_VR_TOK = re.compile(r"(?i)\bvr\b")
_SE_AE_TOK = re.compile(r"(?i)\b(?:se|sse|ae|ng|1\.6|1\.7)\b")
_MODDER_RES_RX = re.compile(r"(?i)\bmodder'?s? resources?\b")
_VIS_DOWN_ANY = _union_rx([_VISUAL_DOWNGRADE.pattern, *([_TRAPS["visual_downgrade_extra"]] if _TRAPS.get("visual_downgrade_extra") else ())])
_BASE_AIO_RX = re.compile(r"(?i)(?:\bsmim\b|static mesh improvement|vanilla pbr aio|skurkbro'?s retexture project|vanaheimr\s*-\s*landscapes\s*-\s*aio)")
_FW_RULES = (
    (r"(?i)\boar\b|open animation replacer|openanimationreplacer/", r"^open animation replacer\b"),
    (r"(?i)\bbfco\b", r"^bfco\b"),
    (r"(?i)\bspid\b|_distr\.ini", r"spell perk item distributor|\bspid\b"),
    (r"(?i)\bkid\b|keyword item distributor|_kid\.ini", r"keyword item distributor|\bkid\b"),
    (r"(?i)\bbos\b|base object swapper|_swap\.ini", r"base object swapper|\bbos\b"),
    (r"(?i)\bskypatcher\b|skypatcher/", r"^skypatcher\b"),
    (r"(?i)model swapper|_ms\.json", r"^model swapper\b"),
    (r"(?i)light placer|cs light|lightplacer/", r"^light placer\b"),
    (r"(?i)mcm/config/|\bmcm helper\b", r"^mcm helper\b"),
    (r"(?i)sound record distributor|_srd\b", r"sound record distributor"),
    (r"(?i)\badamant\b", r"^adamant\b"),
    (r"(?i)\bmysticism\b", r"^mysticism\b"),
    (r"(?i)\bapothecary\b", r"^apothecary\b"),
    (r"(?i)\bstarfrost\b", r"^starfrost\b"),
)
_CAT_ANCHORS = {
    "1 Fixes, engine and SKSE frameworks": (r"^unofficial skyrim special edition patch\b", r"^address library\b", r"^sse engine fixes\b"),
    "2 UI, HUD, QoL": (r"^nordic ui\b", r"^skyui\b"),
    "3 Textures: landscape, architecture, clutter": (r"^vanilla pbr aio\b", r"\bsmim\b|static mesh improvement"),
    "4 Lighting, weather, water, sky": (r"^community shaders\b", r"^lux\b", r"^azurite weathers\b"),
    "5 Flora, trees, grass": (r"^nature of the wild lands\b", r"^freak'?s floral fields\b", r"^happy little trees\b"),
    "6 NPC and creature appearance, AI, behaviour": (r"^ai overhaul\b", r"^cbbe 3ba\b", r"^xp32\b"),
    "7 Animation, combat, movement (OAR/BFCO-compatible)": (r"^open animation replacer\b", r"^bfco\b", r"^precision\b"),
    "8 Gameplay: perks, magic, economy, survival, alchemy, smithing": (r"^adamant\b", r"^mysticism\b", r"^unofficial skyrim special edition patch\b"),
    "9 Quests, new lands, dungeons, followers": (r"^unofficial skyrim special edition patch\b",),
    "10 Audio, music, immersion": (r"^audio overhaul for skyrim\b", r"sound record distributor"),
    "11 Armour, weapons, items (distributed by SPID/KID)": (r"spell perk item distributor|\bspid\b", r"^unofficial skyrim special edition patch\b"),
}
def _pick_main(files, texture_tier=None, mod_name=""):
    """The main file; a texture_tier (1K/2K/4K) prefers the hardware's variant, then ESL or pluginless builds."""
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
def _active_tuple(existing):
    return tuple(str(e.get("name") or "") for e in existing
                 if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled"))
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
    low_nm, subj = str(name or "").casefold(), size.subject(name)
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
    hits, cn, act = [], None, None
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
    if cat.startswith("10 ") or nxcat == "Audio": return False
    if not _UI_CONFLICT_RX.search(nm) or re.search(r"(?i)\bnordic[\s-]*ui\b", f"{nm} {fn}"): return False
    return _has_nordic_ui(_active_tuple(existing))
def _is_legacy_anim(cand, existing, has_modern_anim_stack=None):
    nm, fn = str(cand.get("name") or ""), str(cand.get("file_name") or "")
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
    """Detect installed quest/worldspace/overhaul mods that conflict with cand via renewal-slots.json."""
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
                             game_data_plugins=None, installed_cc=None):
    """Strict anti-filler gate: rejects orphan patches, CC orphans, non-mods, 1.5/1.6 DLLs, legacy animations, and PBR-shadowed packs."""
    import modops_size as size
    nm, fn = str(cand.get("name") or ""), str(cand.get("file_name") or "")
    summ, nxcat = str(cand.get("summary") or cand.get("why") or ""), str(cand.get("nexus_category") or "")
    cat = str(cand.get("category") or "")
    if nxcat == "Modders Resources" or ("modder" in nm.casefold() and _MODDER_RES_RX.search(nm)): return "MODDERS_RESOURCE"
    if _NON_MOD.search(f"{nm}\n{fn}" if fn and fn != nm else nm): return "NON_MOD"
    if _FILLER_RX.search(nm): return "FILLER_NOISE"
    dll_paths = [str(p) for p in (cand.get("dll_paths") or ())]
    has_dll = bool(cand.get("dlls")) or any(_SKSE_DLL.search(p) or p.lower().endswith(".dll") for p in dll_paths)
    if has_dll:
        fv = str(cand.get("file_version") or "")
        txt = f"{nm} {fn} {summ} {' '.join(dll_paths)}"
        vr_only = bool(fn and _VR_TOK.search(fn) and not _SE_AE_TOK.search(fn))
        bad_dll = (cand.get("modid") in _BAD_DLL_IDS or any(Path(p).name.casefold() in _BAD_DLL_NAMES for p in dll_paths)
                   or bool(re.search(r"(?i)\bsevr\b", f"{txt} {fv}")) or vr_only)
        if _bad_rt(f"{txt} {fv}", fn) or vr_only or ((_PRE17_DLL.search(txt) or bad_dll) and not _OK17_DLL.search(f"{txt} {fv}")):
            return "INCOMPATIBLE_DLL_RUNTIME"
    if _is_legacy_anim(cand, existing, has_modern_anim_stack=has_modern_anim_stack): return "INCOMPATIBLE_ANIMATION"
    file_paths = [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/") for p in (cand.get("file_paths") or ())]
    cc_src = game_data_plugins if game_data_plugins is not None else installed_cc
    have_cc = {str(p).casefold() for p in cc_src} if cc_src is not None else _FREE_CC
    if _cc_orphan(cand, nm, fn, file_paths, have_cc): return "ORPHAN_CC_CONTENT"
    if _overhaul_dep_state(nm, existing, fn, summ) == "MISSING": return "ORPHAN_PATCH"
    _act, _pbr = None, has_pbr_stack
    def _active_names():
        nonlocal _act
        if _act is None:
            _act = [str(e.get("name") or "") for e in existing
                    if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")]
        return _act
    def _pbr_on():
        nonlocal _pbr
        if _pbr is None:
            _pbr = any(_PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}") for e in existing
                       if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled"))
        return _pbr
    if _PATCH_TITLE.search(nm) and not cand.get("patch_for"):
        reqs = [str(r).casefold() for r in (cand.get("requires") or ()) if str(r).strip()]
        if not (reqs and all(r in {n.casefold() for n in _active_names()} for r in reqs)) and not _match_patch_bases(nm, existing, first_only=True):
            return "ORPHAN_PATCH"
    if (_VIS_DOWN_ANY and _VIS_DOWN_ANY.search(f"{nm} {fn}" if fn else nm)
            and not _VIS_UPGRADE_CTX.search(nm) and (texture_tier == "4K" or _pbr_on())):
        return "VISUAL_DOWNGRADE"
    if _ui_conflicts_nordic(nm, fn, existing, cat, nxcat): return "UI_CONFLICT"
    if _STACK_ANY and _STACK_ANY.search(nm) and not _PATCH_TITLE.search(nm):
        an = _active_names()
        for rsn, crx, arx in _STACK_CONFLICTS:
            if crx.search(nm) and not arx.search(nm) and any(arx.search(en) for en in an):
                return rsn
    if _MTD_ACT and _MTD_CAND and _MTD_CAND.search(nm) and not _PATCH_TITLE.search(nm) and any(_MTD_ACT.search(en) for en in _active_names()):
        if not re.search(r"(?i)(?:music\s*type\s*distributor|\bmtd\b)", f"{nm} {fn} {summ} {' '.join(file_paths)}"):
            cand_plgs = {Path(str(p)).name.casefold() for p in (*(cand.get("plugins") or ()), *file_paths)
                         if str(p).casefold().endswith((".esp", ".esl"))}
            mtd_plgs = {str(p).casefold() for e in existing if isinstance(e, dict) and e.get("enabled", True)
                        and not e.get("profile_disabled") and _MTD_ACT.search(str(e.get("name") or ""))
                        for p in (e.get("plugins") or ())}
            if cand_plgs and not (cand_plgs <= mtd_plgs):
                return "STACK_CONFLICT"
    is_tex = (cat == "3 Textures: landscape, architecture, clutter"
              or (nxcat in _TEX_NX_CATS and not cat.startswith(("6 ", "7 ", "8 ", "9 ", "10 ", "11 "))))
    old_aio = bool(_OLD_TEX_AIO.search(nm))
    if old_aio or is_tex:
        nm_fn = f"{nm} {fn}" if fn else nm
        low_hit = is_tex and bool(_LOW_RES_TEX_RX.search(nm_fn))
        arch_hit = is_tex and bool(_ARCH_TEX_RX.search(nm) and _TEX_OVERHAUL_RX.search(nm_fn) and not _ARCH_PROP_EXCL.search(nm))
        if (old_aio or low_hit or arch_hit) and not _PBR_RX.search(f"{nm_fn} {nxcat} {summ}") and _pbr_on():
            if old_aio or (arch_hit and has_pbr_stack is True): return "SHADOWED_BY_PBR"
            ns = size.subject(nm)
            pbr_rows = [e for e in existing if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")
                        and _PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}")]
            if low_hit and any(size.same_subject(e["name"], nm, summ) or (ns and ns <= size.subject(e["name"])) for e in pbr_rows):
                return "SHADOWED_BY_PBR"
            if arch_hit and any(_BASE_AIO_RX.search(str(e.get("name") or "")) or size.same_subject(e["name"], nm, summ)
                                or (ns and ns <= size.subject(e["name"])) for e in pbr_rows):
                return "SHADOWED_BY_PBR"
    return None
def score_candidate_quality(cand, existing, *, texture_tier=None, balance=None, cfg=None):
    """High-signal curation priority: boosts 1.7.104, True PBR/4K, ESL/SPID/OAR/BFCO, and thin/missing subcategories."""
    import modops_size as size
    nm, fn = str(cand.get("name") or ""), str(cand.get("file_name") or "")
    txt = f"{nm} {fn} {cand.get('summary') or cand.get('why') or ''}"
    pts = 0.0
    if _PBR_RX.search(txt): pts += 35.0
    if texture_tier == "4K" and re.search(r"(?i)(?<![a-z0-9])4k(?![a-z0-9])", txt): pts += 20.0
    elif texture_tier == "2K" and re.search(r"(?i)(?<![a-z0-9])2k(?![a-z0-9])", txt): pts += 15.0
    if _OK17_DLL.search(txt): pts += 15.0
    if re.search(r"(?i)\b(?:spid|kid|bos|skypatcher|oar|bfco|light placer|model swapper)\b", txt): pts += 15.0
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
    """Auto-wire tier-safe, cycle-free requires/patch_for/after/overwrites edges so curated entries never land edgeless."""
    nm = str(entry.get("name") or "")
    etier = entry.get("tier") or 1000
    avail = [e for e in existing if isinstance(e, dict) and e.get("enabled", True) and not e.get("profile_disabled")
             and e.get("name") and e["name"].casefold() != nm.casefold() and (e.get("tier") or 1000) <= etier]
    if not avail: return entry
    add_uniq = lambda dst, vals: dst.extend(v for v in vals if v and v.casefold() not in {x.casefold() for x in dst})
    req, pfor = list(entry.get("requires") or ()), list(entry.get("patch_for") or ())
    after, over = list(entry.get("after") or ()), list(entry.get("overwrites") or ())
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
QF_RX = re.compile(r"(?<![a-z0-9])(?:8k|4k|pbr|truepbr|complex (?:material|parallax)|parallax|community shaders|202[5-9])(?![a-z0-9])", re.I)
def _qf_bump(txt, pol, fps=None, tex=None):
    """+1 for textures the hardware can show, -1 for hi-res below min_fps_floor or on a 1K host."""
    if not pol.get("quality_first"): return 0
    hit = lambda rx: re.search(rf"(?i)(?<![a-z0-9])(?:{rx})(?![a-z0-9])", txt)
    if (hi := QF_RX.search(txt)) and fps is not None and fps < float(pol.get("min_fps_floor", 30)): return -1
    if tex == "1K": return -bool(hit("4k|8k") and not hit("1k"))
    return int(bool(hit("2k") if tex == "2K" else hi))
def _peer_tier(endorsements, txt, pol, fps=None, tex=None, nd={}):
    e, up = max(int(endorsements or 0), int(nd.get("downloads") or 0) // 200), str(nd.get("updatedAt") or "")[:4]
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
CURATE_CALL_MAX, CURATE_CACHE = 600, "modops.curation-cache.v2"
def _cache_row_ok(r):  # a resumed row needs every field, typed
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return (isinstance(r, dict) and num(r.get("rank"))
            and all(isinstance(r.get(k), str) for k in ("name", "summary", "category", "nexus_category"))
            and (r.get("fileid") is None or type(r["fileid"]) is int and r["fileid"] > 0 and isinstance(r.get("file_name"), str))
            and (not r.get("has_contents") or isinstance(r.get("plugins"), list)
                 and all(isinstance(x, str) for x in r["plugins"])))
def _src(p, *more): return {k: p[k] for k in ("repo", "tag", "archive", "url", "sha256", *more) if p.get(k) is not None}
def _pin_ok(p):  # only a hashed auto_direct asset installs unattended
    if not (isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in ("tag", "archive", "url", "sha256"))): return False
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
    """Repos of trusted authors and topics, one call per key, cached for an ISO week."""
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
    """Global auto-direct entries under the Nexus plugin and budget checks; slots_used ([full, light]) updates in place."""
    used = slots_used if slots_used is not None else [0, 0]
    if not global_sources_path or not Path(global_sources_path).is_file(): return [], {}
    gcfg = load_global_sources(global_sources_path)
    gm = cache.setdefault("global_mods", {}) if cache is not None else {}
    g_excl, blocked = excl_pats + [re.compile(p, re.I) for p in gcfg.get("non_mod_exclude_patterns", ())] + [_STALE, _NON_MOD], blocked_fn(cfg)
    seen = {str(e["repo"]).casefold() for e in existing if e.get("repo")}
    mirrors = load_direct_mirrors()  # mirror repos and names are taken
    seen |= {m["repo"].casefold() for m in mirrors if m.get("repo")}
    norms, out, by_cat = set().union(*map(_idents, (*existing, *mirrors))), [], {}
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
    lo, unit, top = size.VERIFIED_MAX + pol["size_unit"], pol["size_unit"], pol["size_max"]
    if type(target_tier) is not int or not lo <= target_tier <= top or (target_tier - pol["size_base"]) % unit:
        raise ValueError(f"target_tier must be a multiple of {unit} from {lo} to {top}")
    return pol
def curate_tier_batch(ctx, target_tier=2000, *, target_count=500, discover=True, max_calls=50,
                      output_path=None, click_output=None, apply=False, query_fn=None,
                      files_fn=None, contents_fn=None, slots_path=None, github_fn=None,
                      cache_path=None, global_first=True, global_sources_path=None,
                      author_repos_fn=None, inspect_plugins_fn=None, texture_tier=None, zero_full_slots=False):
    """An ESL-biased +500 tier batch: automatic sources, then Nexus; zero_full_slots admits no Full plugin."""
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
    qfn, calls, mirrors = (query_fn or modops.nexus_query), [0], all_direct_mirrors()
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
            for k in ("rejected_reason", "contents_unavailable_fid", "contents_unavailable_at"): r.pop(k, None)
    if cache.get("texture_tier") != texture_tier:  # tier changed: re-pick files
        for r in pool.values():
            for k in ("fileid", "file_name", "file_version", "has_contents", "plugins", "dlls", "rejected_reason", "contents_unavailable_fid", "contents_unavailable_at"): r.pop(k, None)
        cache["texture_tier"] = texture_tier
    bal = size.audit_taxonomy_balance(existing, cfg)
    has_pbr = any(_PBR_RX.search(f"{e.get('name') or ''} {e.get('file_name') or ''}") for e in existing if e.get("enabled", True))
    gplugs = modops.implicit_game_plugins(ctx) if getattr(ctx, "game", None) and (Path(ctx.game) / "Skyrim.ccc").is_file() else None
    cat3 = "3 Textures: landscape, architecture, clutter"
    cat3_cap = float(((cfg.get("category_quotas") or {}).get(cat3) or {}).get("max_share", 0.22))
    def eligible(mid, r):
        name = r["name"]
        txt, spaced = f"{name} {r['summary']}", f"{_spaced(name)} {r['summary']}"
        if mid in used_ids or r.get("rejected_reason") or blocked({"modid": mid, "name": name}) or _bad_rt(txt): return False
        if _STALE.search(name) or _NON_MOD.search(name) or not taken.isdisjoint(_idents({"name": name})): return False
        if screen_candidate_quality(r, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs): return False
        if any(p.search(t) for p in excl_pats for t in {txt, spaced}): return False
        return not add._exclusive(catalogue, rules, mid, name=name, category=r["nexus_category"])[1]
    dl_idx = _dl_index(ctx)  # on-disk archives need no click
    qscore = lambda r: score_candidate_quality(r, existing, texture_tier=texture_tier, balance=bal, cfg=cfg) / 200.0
    ranked = lambda: sorted((m for k, r in pool.items() if eligible(m := int(k), r)),
                            key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"], pool[str(m)]["rank"], m))
    def _ready_count():
        ok, ne = 0, 0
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
    nx_target, rate_limited = max(0, target_count - len(g_entries)), None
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
                else: pool[str(m)].update(fileid=ch["fileId"], file_name=cn, file_version=ch.get("version"), size_bytes=ch.get("sizeInBytes"))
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
                if (qbad := screen_candidate_quality(r, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs)):
                    r["rejected_reason"] = qbad
                elif not (man["plugins"] or r["dlls"] or fid in useful):
                    r["rejected_reason"] = "ADDS_NOTHING"
    except modops.ModopsError as exc:
        rate_limited, order = _rate_limited(exc), ranked() if nx_target > 0 else []
        picked = [m for m in order if pool[str(m)].get("fileid")] if nx_target > 0 else []
    finally:
        if cache_file: write_json(cache_file, cache)
    batch_entries, click_rows, mir_auto = [auto_wire_edges(e, existing) for e in g_entries], [], 0
    non_esl_used, light_used = g_used  # global-first plugins already spent part of both budgets
    cat3_on = bal["categories"].get(cat3, 0) + sum(1 for e in batch_entries if e.get("category") == cat3)
    tot_on = bal["total"] + len(batch_entries)
    has_other_cats = any(pool[str(m)]["category"] != cat3 and not pool[str(m)].get("rejected_reason") and pool[str(m)].get("has_contents") for m in picked)
    picked.sort(key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"], pool[str(m)]["rank"] - qscore(pool[str(m)]), m))
    for mid in picked:
        if len(batch_entries) >= target_count: break
        if (r := pool[str(mid)]).get("rejected_reason") or not r.get("has_contents"): continue
        if r["category"] == cat3 and has_other_cats and tot_on >= 20 and (cat3_on + 1) / (tot_on + 1) > cat3_cap: continue
        fid, plugs = r["fileid"], [p for p in r["plugins"] if p.casefold() not in used_plugs]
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
    grown, grow_ok, grow_err = None, False, None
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
    """curate_tier_batch per wave on a scratch copy, one click page; apply writes once. batch_kw goes to every wave.
    The texture tier is texture_tier, else 4K with include_4k_upgrades, else the hardware report's."""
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
                              **{k: rep.get(k) for k in ("count", "auto_direct", "click_count", "grow_ok", "grow_error", "api_calls", "call_budget", "rate_limited")}, "grow_ok": ok})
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
            got = _dl_index(ctx)["by_id"]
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
    extras = {k: e[k] for k in ("modid", "fileid", "file_name", "file_date_epoch", "repo", "tag", "archive", "sha256", "url", "category", "preferred_source", "catalogue_name", "size_bytes")
              if e.get(k) is not None}
    if isinstance(e.get("md5"), str) and e["md5"]: extras["md5"] = e["md5"]
    if e.get("folder") and e.get("name") and e["folder"] != e["name"]: extras["catalogue_name"] = e["name"]
    return {"id": cid, "name": e.get("folder") or e.get("name", cid), **extras, "quality_tier": quality_tier,
            "cht_coverage": 1.0 if e.get("cht") else 0.0, "esl": esl, "supersedes": list(supersedes),
            "known_defects": int(e.get("known_defects", 0)), "full_slots": 0 if esl else len(plugs),
            "plugins": plugs, "dll": dll, "runtimes": rts, "save_safe": bool(save_safe), "pin_verified": pin_verified}
def _valid_gh_repo(repo):
    """owner/name only: no '.'/'..' segment, owner without leading, trailing or doubled dots."""
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*/[A-Za-z0-9_.-]+", str(repo))) and str(repo).split("/")[1] not in (".", "..")
def _gh_latest(repo):
    """Latest GitHub release; {} when offline or refused, GitHub's own message on a 404."""
    import modops
    if not _valid_gh_repo(repo): return {}
    try: return modops.request_json(f"{modops.GITHUB_API}/repos/{repo}/releases/latest")
    except modops.ModopsError as exc: return {"message": "Not Found"} if getattr(exc.__cause__, "code", None) == 404 else {}
DIRECT_MIRRORS, PREFERRED = COMMUNITY_SOURCES.with_name("direct-mirrors.json"), "non_nexus_preferred"
_FORGES = {"gitlab": "gitlab.com", "codeberg": "codeberg.org"}
_GH_HOSTS = ("github.com", "codeload.github.com", "raw.githubusercontent.com", "objects.githubusercontent.com")
def _forge_ok(kind, url):
    return kind not in _FORGES or classify_community_url(url)[:2] == ("auto_direct", _FORGES[kind])
def _safe_arc(a): return bool(a) and Path(a).name == a and a not in (".", "..") and not any(c in a for c in "\\:")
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
    keep = ("name", "modid", "kind", "repo", "asset_regex", "url", "sha256", "tag")
    return [{k: e[k] for k in keep if e.get(k) is not None} for e in load_global_sources(path).get("curated_entries", ())
            if isinstance(e, dict) and type(e.get("modid")) is int and e["modid"] > 0 and _mirror_ok(e)]
def all_direct_mirrors(direct_path=None, global_path=None):
    seen, out = set(), []
    for m in (*load_direct_mirrors(direct_path), *global_direct_mirrors(global_path)):
        if (mid := m.get("modid")) is None or (mid not in seen and not seen.add(mid)): out.append(m)
    return out
def _mirror_for(entry, mirrors):  # the modid, else the name plus version tokens
    mid, nm = entry.get("modid"), str(entry.get("name") or "").strip()
    if type(mid) is int and mid > 0: return next((m for m in mirrors if m.get("modid") == mid), None)
    tail = r"(?:\s+v?\d+(?:\.\d+)*\+?)*"
    return next((m for m in mirrors if (n := m.get("name") or "") and re.fullmatch(re.escape(n) + tail, nm, re.I)), None)
def resolve_preferred_source(entry, *, mirrors=None, github_fn=None, prefer_non_nexus=True, prefer_fresh=False):
    """A verified auto_direct GitHub/direct source, else the Nexus card; prefer_fresh skips the entry's pin."""
    keep = {k: entry[k] for k in ("modid", "fileid") if entry.get(k) is not None}
    fb, url, sha = {"source_policy": "nexus_fallback", "kind": "nexus", **keep}, entry.get("url"), str(entry.get("sha256") or "").lower()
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
    mk = mir.get("kind") or (ek if ek in ("github", "direct") else None)
    if mk in ("direct", *_FORGES) and isinstance(murl := mir.get("url"), str):
        msha, marc = str(mir.get("sha256") or "").lower(), str(mir.get("archive") or Path(urlsplit(murl).path).name)
        mtag = str(mir.get("tag") or mir.get("version") or "1.0")
        if _SHA.fullmatch(msha) and _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and _auto(murl) and _forge_ok(mk, murl):
            return pin("direct", mir.get("platform") or classify_community_url(murl)[2], mtag, marc, murl, msha)
        return {**fb, "reason": "UNPINNED_DIRECT_MIRROR"}
    if not (repo := mir.get("repo") or repo): return fb
    if (rx := _rx(mir.get("asset_regex") or entry.get("asset_regex"))) is None: return {**fb, "repo": repo, "reason": "BAD_ASSET_REGEX"}
    rel_dl, pin_fb = f"https://github.com/{repo}/releases/download/".casefold(), None
    if not prefer_fresh and isinstance(murl := mir.get("url"), str) and _SHA.fullmatch(msha := str(mir.get("sha256") or "").lower()):
        marc, mtag = str(mir.get("archive") or Path(urlsplit(murl).path).name), str(mir.get("tag") or "1.0")
        if _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and murl.casefold().startswith(rel_dl) and _auto(murl):
            pin_fb = pin("github", "github", mtag, marc, murl, msha, repo=repo)
    if pin_fb and not __import__("modops").version_newer(str(entry.get("version") or ""), pin_fb["tag"]): return pin_fb  # updates look for a newer one
    rel = (github_fn or _gh_latest)(repo)
    rel = rel if isinstance(rel, dict) else {}
    arc = lambda n: n.casefold().endswith((".7z", ".zip", ".rar")) and rx.fullmatch(n)
    assets = [a for a in rel.get("assets") or () if arc(str(a.get("name", "")))]
    if len(assets) != 1: return pin_fb or {**fb, "repo": repo, "reason": "NO_SINGLE_RELEASE_ARCHIVE"}
    name, tag = str(assets[0]["name"]), str(rel.get("tag_name") or "")
    dl, dig = str(assets[0].get("browser_download_url") or ""), str(assets[0].get("digest") or "")
    if not _safe_arc(name) or _bad_rt(f"{tag} {name}"): return {**fb, "repo": repo, "reason": "UNSAFE_RELEASE_ASSET"}
    if not (re.fullmatch(r"sha256:[0-9a-fA-F]{64}", dig) and dl.casefold().startswith(rel_dl) and _auto(dl)):
        return pin_fb if pin_fb and (not tag or tag == pin_fb["tag"]) else {**fb, "repo": repo, "tag": tag, "archive": name, "reason": "UNPINNED_RELEASE_ASSET"}
    return pin("github", "github", tag, name, dl, dig[7:].lower(), repo=repo)
def check_mirror_updates(entries, *, mirrors=None, github_fn=None, ctx=None):
    """run_update observations: mirrors with a newer SHA-256-pinned release, without Nexus calls."""
    import modops, modops_nexus_api as nx
    mirrors, out = all_direct_mirrors() if mirrors is None else mirrors, []
    rows = [e for e in entries if isinstance(e, dict) and e.get("kind") in ("nexus", "direct")
        and _mirror_for(e, mirrors)]
    look = lambda e: resolve_preferred_source(e, mirrors=mirrors, github_fn=github_fn, prefer_fresh=True)
    for e, f in zip(rows, nx.pooled(look, rows, ctx and nx.update_cache(ctx))):
        inst, pref = str(e.get("version") or e.get("file_version") or ""), f.result()
        if _pin_ok(pref) and modops.version_newer(pref["tag"], inst):  # no downgrade
            out.append({"name": e.get("name"), "source": pref["kind"], "installed": inst, "available": pref["tag"],
                        "tag": pref["tag"], "mirror": pref, "entry": e})
    return out
def _says(topic, state, **kw): return (__import__("modops_systemone").ask(topic, state, **kw) or {}).get("choice")
def _arbitrate_renewal_ties(clean_slots, *, soft_refs=None):  # shortcut: +0.05 CHT breaks an exact tie; a winner at 1.0 keeps id order
    import modops_size as size
    for sid, sl in list(clean_slots.items()):
        cur, sc = next((c for c in sl["candidates"] if c["id"] == sl["current"]), None), lambda c: size.rank(c, sl["current"])
        elig = [c for c in sl["candidates"] if c["id"] != sl["current"] and c.get("pin_verified") is True and c.get("known_defects", 0) == 0
                and (not sl.get("save_locked") or c.get("save_safe") is True) and c.get("quality_tier", 1) > (cur or {}).get("quality_tier", 1)]
        if not 2 <= len(tied := [c for c in elig if sc(c) == max(map(sc, elig))]) <= 8: continue
        crit = {c["id"]: f"{c.get('name', c['id'])} (esl={c.get('esl')})" for c in tied}
        if not (ch := _says("renewal_tie", {"slot": str(sid), "current": str((cur or {}).get("name", ""))}, choices=crit)): continue
        new = {**sl, "candidates": [{**c, "cht_coverage": min(1.0, float(c.get("cht_coverage", 0.0)) + 0.05)} if c["id"] == ch else c for c in sl["candidates"]]}
        if size.plan_slot_renewals({sid: new}, soft_refs=soft_refs)[sid]["id"] == ch: clean_slots[sid] = new
def discover_renewal_spec(ctx, *, discover=False, save_mode="active_save", slots_path=None,
                          max_calls=40, click_output=None, query_fn=None, files_fn=None,
                          contents_fn=None, github_fn=None, write=False):
    """modops.renewal-spec.v1 from slots and Nexus peers; the default click page needs write=True."""
    import modops, modops_size as size
    import modops_requirements as rq
    from modops_vfs_engine import ordered_mods
    if save_mode not in size.SAVE_MODES: raise ValueError(f"invalid save_mode: {save_mode}")
    cfg, catalogue = _slots_cfg(slots_path), json.loads(Path(ctx.catalogue).read_bytes().decode("utf-8-sig"))
    rules, prof = getattr(ctx, "rules", None) or {}, getattr(ctx, "profile_dir", None)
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
    by_norm = {_norm_title(re.sub(rx, "", e["name"])): e for rx in (r"(\s+v?\d+\.[\w.+]*)+$", "^$") for e in existing}
    dl_idx, reg = _dl_index(ctx), {"mods": [r for r in reg if not r["catalogue_name"]]}
    cached = lambda mid, fid: (dl_idx["by_id"].get((mid, fid)) if fid else dl_idx["by_mod"].get(mid)) if mid else None
    def is_pinned(c):
        nm = c.get("name")
        if mo2 and nm and size.dir_matches_cand(mo2 / "mods" / str(nm), c): return True
        if (c.get("sha256") and c.get("url")) or cached(c.get("modid"), c.get("fileid")): return True
        return bool(c.get("archive") and str(c["archive"]).casefold() in dl_idx["by_name"])
    calls, cap, qfn, peers, mirrors, tex = [0], min(int(max_calls), TIER_1_CALL_CAP), query_fn or modops.nexus_query, {}, all_direct_mirrors(), _resolve_texture_tier(ctx)
    match = lambda kc: by_modid.get(kc.get("modid")) or by_repo.get(str(kc.get("repo") or "").casefold()) or rq.match_installed_mod(reg, **kc) or by_norm.get(_norm_title(kc.get("name")))
    live, info = [sl for sl in cfg.get("slots", ()) if not sl.get("complementary") and any(map(match, sl.get("known_candidates", ())))], {}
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
            cid, ssafe = kc["id"], kc.get("save_safe", sl.get("save_safe_default", False))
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
                    item.update({k: pref[k] for k in ("tag", "archive") if pref.get(k) is not None})
                cands.append(_cand_from_entry(item, cid, quality_tier=kc.get("quality_tier", 2),
                             supersedes=kc.get("supersedes", ()), save_safe=ssafe, pin_verified=is_pinned(item)))
        if cur_id:
            slots[sid] = mk_slot(cur_id, sl.get("nexus_category"), sl.get("search_terms", ()), sl.get("category"), cands)
    cat_to_nx = {c["category"]: c["nexus_category"] for c in sorted((c for c in cfg.get("tier_expansion_categories", ()) if c.get("category")
                 and c.get("nexus_category")), key=lambda c: c.get("quota") or 0)}
    for c, nx in (("Core", "Bug Fixes"), ("Patches", "Patches"), ("Translation", "User Interface")): cat_to_nx.setdefault(c, nx)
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
        seen_names, stale = {str(m.get("name", "")).casefold() for sl in slots.values() for m in sl["candidates"]}, []
        seen_names |= {str(r).casefold() for x in existing for r in x.get("requires", ())}
        for e in existing:
            if e.get("patch_for") or type(e.get("modid")) is not int or e["modid"] < 1 or seen_names & {e["name"].casefold(), e["folder"].casefold()}: continue
            try:
                if (ec := entry_category(e)) in cat_to_nx: stale.append((int(e.get("file_date_epoch") or 0), e, ec))
            except ValueError: continue
        pol = cfg.get("policy") or {}
        months = pol.get("staleness_months", 18) if pol.get("auto_replace_stale_same_category") else None
        old = lambda e, u=1: months and is_stale_mod(e, months=months, mo2=mo2, undated=u)
        rr = size.stale_round(stale, old, mo2 and mo2 / "modops" / "renewal-scan-state.json")
        olds, seen_ids, stop, hits, picks, cmap = {str(e["modid"]) for _, e, _ in stale if old(e)}, (read_json_or(mo2 / "modops" / "renewal-scan-state.json") or {}).get("checked", {}) if mo2 else {}, None, {}, {}, {}
        try: dates = files([e["modid"] for ts, e, _ in rr if not ts and old(e)], cap // 4)
        except modops.ModopsError as exc: dates, stop = {}, _rate_limited(exc)
        for _, e, ec in rr:
            e.update({"file_date_epoch": f.get("date") for f in dates.get(e["modid"], ()) if f.get("fileId", f.get("file_id")) == e.get("fileid")})
            cid, term = f"inst-{e['modid']}", max(size.subject(e["name"]), key=lambda w: (len(w), w), default="")
            slots[f"stale-{e['modid']}"] = mk_slot(cid, cat_to_nx[ec], [term], ec, [_cand_from_entry(e, cid, quality_tier=1, pin_verified=True)])
        aged = {f"stale-{e['modid']}" for _, e, _ in rr if old(e, 0)}
        excl_pats, found, fps, blocked = _excl(cfg, existing), [], _c1_fps(ctx), blocked_fn(cfg)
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
                        and (cur is None or size.same_subject(cur["name"], nm, nd.get("summary")))):
                    found.append((sid, nd, txt))
        try: picks, cmap = ({}, {}) if stop else resolve([*dict.fromkeys(nd["modId"] for _, nd, _ in found)], (calls[0] + cap + 1) // 2)
        except modops.ModopsError as exc: stop = _rate_limited(exc)
        seen_ids = {**seen_ids, **{s[6:]: int(time.time()) for s in hits if s.startswith("stale-") and not (stop and any(s == f[0] for f in found))}}
        progress = {"checked": len(olds & set(seen_ids)), "old": len(olds), "stopped": stop}
        for sid, nd, txt in found:
            cs = slots[sid]["candidates"]
            if not (ch := picks.get(mid := nd["modId"])) or any(c["id"] == f"nx-{mid}" for c in cs + peers.get(sid, [])): continue
            raw_paths = cmap.get(fid := ch["fileId"])
            man, known = add.manifest_paths(raw_paths), raw_paths is not None
            norm_paths = [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/").casefold() for p in (raw_paths or ())]
            has_data = bool(man["plugins"] or any(_SKSE_DLL.search(p) for p in man["dlls"]) or any(add.DATA_PATH.search(p) or p.endswith(".bsa") for p in norm_paths) or not norm_paths)
            has_exe = any(p.endswith(".exe") for p in norm_paths)
            if _NON_MOD.search(str(ch.get("name") or "")) or (known and (has_exe and not has_data or not has_data)): continue
            plugs = man["plugins"]
            esl = known and all(p.casefold().endswith(".esl") for p in plugs)
            qt = _peer_tier(nd.get("endorsements"), txt, pol, fps, tex, nd) + (sid in aged)
            peer_name = _safe_name(nd.get("name") or f"nx-{mid}", mid, set())  # it becomes the mod folder
            pin = is_pinned({"id": f"nx-{mid}", "modid": mid, "fileid": fid, "name": peer_name, "archive": ch.get("name")})
            pref = resolve_preferred_source({"kind": "nexus", "modid": mid, "fileid": fid}, mirrors=mirrors, github_fn=github_fn) if _mirror_for({"modid": mid}, mirrors) else {}
            auto = _src(pref) | {"preferred_source": PREFERRED} if _pin_ok(pref) else {}
            peers.setdefault(sid, []).append({  # advisory: same-category peers prove no supersession
                "id": f"nx-{mid}", "name": peer_name, "modid": mid, "fileid": fid, "version": ch.get("version"), "size_bytes": ch.get("sizeInBytes"), "category": slots[sid]["category"], "quality_tier": qt,
                "cht_coverage": 0.0, "esl": esl, "supersedes": [], "known_defects": 0, "full_slots": 0 if esl else len(plugs), "plugins": plugs, "dll": bool(man["dlls"]),
                "runtimes": ["1.7.104"] if man["dlls"] else [], "save_safe": known and not plugs, "contents_known": known, "md5": ch.get("md5"), "pin_verified": pin or bool(auto), "archive": str(ch.get("name") or ""), "url": _nx_files(mid, fid), **auto})
            cur_ts, cand_ts = int(cs[0].get("file_date_epoch") or 0), int(ch.get("date") or 0)
            up_yr = int(u) if (u := str(nd.get("updatedAt") or "")[:4]).isdigit() else 0
            cur_yr = time.gmtime(cur_ts).tm_year if cur_ts > 0 else 0
            older_id_gap = 180 * 86400 if mid < int(cs[0].get("modid") or 0) else 0
            newer_ok = not (cur_ts > 0 and cand_ts > 0 and cand_ts <= cur_ts + older_id_gap) and not (cur_yr > 0 and up_yr > 0 and up_yr < cur_yr)
            if cur_ts > 0 and cand_ts <= 0 and up_yr <= cur_yr and mid < int(cs[0].get("modid") or 0): newer_ok = False
            cur_lbl = f"{cs[0]['name']} {cs[0].get('file_name') or ''}"
            cand_lbl = f"{nd.get('name') or ''} {ch.get('name') or ''}"
            cur_pbr = bool(_PBR_RX.search(cur_lbl)) or bool(mo2 and any((mo2 / "mods" / cs[0]["name"] / sub).is_dir() for sub in ("textures/pbr", "PBRNifPatcher", "PBRTextureSets")))
            pbr_ok = not (cur_pbr and not _PBR_RX.search(cand_lbl))
            cur_4k = bool(re.search(r"(?i)(?<!\d)(?:4k|8k|4096|8192)(?![a-z0-9])", cur_lbl))
            cand_res = bool(re.search(r"(?i)(?<!\d)(?:4k|8k|4096|8192)(?![a-z0-9])", cand_lbl))
            res_ok = size.res_fits(tex, cur_lbl, cand_lbl) and not (tex == "4K" and cur_4k and not cand_res)
            if (sid in aged and known and not man["dlls"] and newer_ok and pbr_ok and res_ok and qt - cs[0]["quality_tier"] > 2
                    and size.same_subject(cs[0]["name"], nd.get("name"), nd.get("summary"))
                    and _says("same_function", {"new": txt[:400], "installed": cs[0]["name"]}) == "yes"):
                cs.append(peers[sid][-1])  # hysteresis: 2+ tiers up
        try: stop or size.pin_nexus_md5(slots, cached, query_fn=qfn, calls=calls, cap=cap)
        except modops.ModopsError as exc: stop = progress["stopped"] = _rate_limited(exc)
    has_prof = mo2 and prof and Path(prof).is_dir()
    clean_slots = {k: {"current": v["current"], "save_locked": v["save_locked"],
                       "candidates": v["candidates"]} for k, v in slots.items()}
    swaps = has_prof and any(r["decision"] == "UPGRADE_REPLACE" for r in size.plan_slot_renewals(clean_slots).values())
    soft_refs, soft_warn = size.scan_profile_soft_refs(ctx) if swaps else ({}, [])  # reads every script of the profile: only for a real swap
    _arbitrate_renewal_ties(clean_slots, soft_refs=soft_refs)
    plan, clicks = size.plan_slot_renewals(clean_slots, soft_refs=soft_refs), []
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
