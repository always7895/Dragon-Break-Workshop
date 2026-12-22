"""Requirement source adapter boundary (Nexus and GitHub only)."""
import html, json, os, re, time
from collections import Counter
from itertools import chain
from pathlib import Path
from urllib.parse import quote, urlsplit
import modops_add as add
from modops_shared import read_json
COMMUNITY_SOURCES = Path(__file__).resolve().parents[1] / "config" / "community-sources.json"
class SourceRefused(RuntimeError): code = property(lambda self: self.args[0])
def community_policy(path=COMMUNITY_SOURCES):
    data = read_json(path)
    if data.get("schema") != "modops.community-sources.v1": raise ValueError("community-sources.json: wrong schema")
    return data
PLATFORM_KEYS = (("nexus", "nexus"), ("github", "github"), ("gitlab", "gitlab"), ("codeberg", "codeberg"), ("sourceforge", "sourceforge"), ("moddb", "moddb"), ("huggingface", "huggingface"), ("hf.co", "huggingface"),
    ("forgecdn", "curseforge"), ("patreon", "patreon"), ("discord", "discord"), ("google", "google_drive"), ("afkmods", "afkmods"), ("loverslab", "loverslab"), ("reddit", "reddit"), ("9damao", "9dm"), ("9dmods", "9dm"),
    ("bilibili", "bilibili"), ("gamer.com.tw", "bahamut"), ("arca.live", "arca"), ("mega.nz", "mega"), ("mediafire", "mediafire"),
    ("confrerie-des-traducteurs.fr", "confrerie"), ("elderscrollsportal.de", "elderscrollsportal"), ("scharesoft.de", "scharesoft"), ("tesall.", "tesall"),
    ("gamer-mods.ru", "gamermods"), ("2game.info", "skyrim2game"), ("3dmgame.com", "3dm"))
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
        frags = [f'r{i}:mod(modId:"{m}",gameId:1704){{modRequirements{{nexusRequirements(count:40){{nodes{{modId modName url externalRequirement}}}}dlcRequirements{{gameExpansion{{name}}}}}}}}' for i, m in enumerate(modids)]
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
            else: mapped[mid] = {"requirements": nodes + [{"name": (r.get("gameExpansion") or {}).get("name") or "DLC", "dlcName": (r.get("gameExpansion") or {}).get("name") or "DLC", "externalRequirement": True} for r in dlc_list if isinstance(r, dict)]}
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
    def acquire_plan(self, item):
        kind = item.get("kind")
        if kind == "nexus": return {"mode": "CLICK", "url": add.parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{item['modid']}")["canonical"]}
        if kind == "github":
            src = item.get("entry") if "entry" in item else item
            try: add._selected_entry({"entry": src, "url": f"https://github.com/{src.get('repo', '')}/releases/tag/{src.get('tag', '')}"})
            except Exception: return {"mode": "NONE", "reason": "GitHub publisher SHA256 or asset unverified"}
            return {"mode": "AUTO", "url": src["url"], "sha256": src["sha256"]}
        return {"mode": "NONE", "reason": "unsupported provider"}
RENEWAL_SLOTS_FILE, TIER_1_CALL_CAP = COMMUNITY_SOURCES.with_name("renewal-slots.json"), 60
def _bad_rt(txt, name=None): return bool(add.BAD_RUNTIME.search(txt) and not add.OK_RUNTIME.search(txt if name is None else name))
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
_NON_MOD = re.compile(  # MO2 plugins, build tooling and unrelated apps ship no Skyrim data
    r"(?i)openshield|wireclaw|(?<![a-z0-9])(?:mo2|mod ?organizer(?: ?2)?)[ _-]?(?:plugin|extension|dependency)"
    r"|modorganizer-|cmake|hlslkit|\bworkflows\b|(?:skse|plugin)[ _-]template")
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
    mid, n = plain(mid), 1  # a repo id holds a slash
    clean = out = plain(raw or "")[:155].strip(" .") or f"Nexus {mid}"
    if re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", clean, re.I): clean = out = f"{clean} {mid}"
    while out.casefold() in seen: out, n = f"{clean[:140].strip(' .')} ({mid}{f'-{n}' if n > 1 else ''})", n + 1
    seen.add(out.casefold())
    return out
def _slots_cfg(path=None):
    data = read_json(path or RENEWAL_SLOTS_FILE)
    if data.get("schema") != "modops.renewal-slots.v1": raise ValueError("invalid renewal-slots schema")
    return data
def blocked_fn(cfg=None):  # GAP-10 offenders stay out
    cfg = cfg or _slots_cfg()
    key = lambda v: _nk(v) or str(v or "").casefold()  # spaces and punctuation never hide a blocked name
    ids, names = {str(i) for i in cfg.get("blocked_modids") or () if i}, {key(n) for n in cfg.get("blocked_names") or () if n}
    return lambda e: str(e.get("modid")) in ids or key(e.get("name")) in names or key(e.get("repo")) in names
def _dl_index(ctx):
    import modops
    idx = {"by_id": {}, "by_mod": {}, "by_name": {}}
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
_CLICK_UI = """<style>body{font:15px system-ui,sans-serif;margin:1.5em;max-width:62em}
#bar>*{margin:0 .6em .6em 0}li.done>a{color:#777;text-decoration:line-through}</style>
<div id="bar"><input id="q" type="search" placeholder="Search" aria-label="Search">
<select id="cat" aria-label="Category"><option value="">All categories</option></select>
<label><input id="hide" type="checkbox"> Hide clicked</label> <span id="prog" role="status"></span></div>"""
_CLICK_JS = """<script>
(function () {
  var C = %s, K = "dbw-click:" + location.pathname, d = Object.create(null), $ = document.getElementById.bind(document)
  var L = [].slice.call(document.querySelectorAll("ol>li")), q = $("q"), s = $("cat"), h = $("hide")
  try { var x = JSON.parse(localStorage.getItem(K) || "{}"); if (x && typeof x === "object" && !Array.isArray(x)) Object.assign(d, x) } catch (e) {}
  Array.from(new Set(C)).filter(Boolean).sort().forEach(function (c) {
    var o = document.createElement("option"); o.value = o.textContent = c; s.appendChild(o) })
  function draw() {
    var n = 0, t = q.value.toLowerCase()
    L.forEach(function (li, i) {
      var on = !!d[li.firstChild.href]; n += on; li.classList.toggle("done", on)
      li.hidden = (t && li.textContent.toLowerCase().indexOf(t) < 0) || (s.value && C[i] !== s.value) || (h.checked && on) })
    $("prog").textContent = n + "/" + L.length + " clicked" }
  function mark(a) { d[a.href] = 1; try { localStorage.setItem(K, JSON.stringify(d)) } catch (e) {} draw() }
  L.forEach(function (li) { var a = li.firstChild
    a.addEventListener("click", function () { mark(a) })
    a.addEventListener("auxclick", function (e) { if (e.button === 1) mark(a) }) })
  ;[q, s, h].forEach(function (e) { e.addEventListener("input", draw); e.addEventListener("change", draw) }); draw()
})()
</script>"""
def write_click_list_html(path, title, rows):
    """Write an owner-click HTML page + sidecar JSON; performs zero downloads (Nexus ToS 11)."""
    from modops_shared import atomic_replace_bytes
    out, items = Path(path), []
    for r in rows:
        mid, fid, raw_url = r.get("modid"), r.get("fileid"), str(r.get("url") or "")
        url = raw_url if raw_url.startswith("https://") else _nx_files(mid, fid)
        note = html.escape(str(r.get("reason") or r.get("category") or ""), quote=False)
        items.append(f'<li><a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(str(r.get("name") or url), quote=False)}</a>' + (f" ({note})" if note else "") + "</li>")
    cats = json.dumps([str(r.get("category") or "") for r in rows], ensure_ascii=False).replace("<", "\\u003c")
    body = ["<!doctype html>", '<html lang="en"><meta charset="utf-8">', f"<title>{html.escape(title, quote=False)}</title>",
            f"<h1>{html.escape(title, quote=False)}</h1>", "<p>Owner clicks only: open each file link on Nexus Mods to download into MO2.</p>",
            f"<p>Total items: {len(items)}</p>", *((_CLICK_UI, "<ol>\n" + "\n".join(items) + "\n</ol>", _CLICK_JS % cats)
                                                   if items else ("<p>No pending owner clicks.</p>",)), "</html>"]
    atomic_replace_bytes(out, ("\n".join(body) + "\n").encode("utf-8"), make_parents=True)
    side = out.with_name(out.stem + ".sidecar.json") if out.suffix.casefold() == ".json" else out.with_suffix(".json")
    atomic_replace_bytes(side, (json.dumps({"title": title, "count": len(rows), "rows": rows}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return str(out)
def _published(nodes):
    return [n for n in nodes if isinstance(n, dict) and n.get("adultContent") is not True
            and str(n.get("status", "published")).casefold() == "published"]
def _gql_category_mods(query_fn, category, *, term=None, count=40, calls=None, cap=TIER_1_CALL_CAP, offset=0, raw=False):
    if calls is not None and calls[0] >= cap: return []
    flt = ['gameId: [{ value: "1704", op: EQUALS }]', 'adultContent: [{ value: false, op: EQUALS }]'] + (
        [f'categoryName: [{{ value: {json.dumps(category)}, op: EQUALS }}]'] if category else []) + ([f'name: [{{ value: {json.dumps(term)}, op: WILDCARD }}]'] if term else [])
    q = ("query { mods(filter: { " + ", ".join(flt) + f" }}, count: {int(count)}"
         + (f", offset: {int(offset)}" if offset and int(offset) > 0 else "") + ", sort: [{ endorsements: { direction: DESC } }]) "
         + "{ nodes { modId name version updatedAt endorsements downloads status adultContent modCategory { name } summary } } }")
    if calls is not None: calls[0] += 1
    nodes = ((query_fn(q, {}) or {}).get("mods") or {}).get("nodes") or []
    return (lambda ns: ns if raw else _published(ns))(nodes if isinstance(nodes, list) else [])
def _batched(keys, single, frag, pick, *, key, query_fn, calls, cap, sink=None):
    """One call per key through single, else 35 aliased GraphQL fragments per call, up to the call cap."""
    out, step = (sink if sink is not None else {}), 1 if single is not None else 35
    for i in range(0, len(keys), step):
        if calls[0] >= cap: break
        calls[0], chunk = calls[0] + 1, keys[i:i + step]
        res = None if single is not None else query_fn("query { " + " ".join(frag(j, k) for j, k in enumerate(chunk)) + " }", {}) or {}
        out.update({key(k): single(k) if res is None else pick(res, j) for j, k in enumerate(chunk)})
    return out
def _batch_mod_files(mids, *, query_fn, files_fn, calls, cap, sink=None):
    return _batched(mids, files_fn and (lambda m: files_fn(m) or []), lambda j, m: f'm{j}:modFiles(modId:"{m}",gameId:1704){{fileId name version category categoryId date}}',
                    lambda res, j: res.get(f"m{j}") or [], key=lambda m: m, query_fn=query_fn, calls=calls, cap=cap, sink=sink)
# top-level value lists are ANDed (live: 0 hits): the extensions go in an OR group
_ORS = '[{op:OR,fileExtensionExact:[{value:".esp"},{value:".esm"},{value:".esl"},{value:".dll"}]}]'
def _batch_mod_contents(pairs, *, query_fn, contents_fn, calls, cap, sink=None):  # None: plugin set unknown
    frag = lambda j, p: f'a{j}:modFileContents(filter:{{fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}]}},count:1){{totalCount}} c{j}:modFileContents(filter:{{op:AND,fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}],filter:{_ORS}}},count:60){{nodes{{modId filePath}}}}'
    return _batched(pairs, contents_fn and (lambda p: contents_fn(*p)), frag, lambda res, j: ((res.get(f"c{j}") or {}).get("nodes") or []) if (res.get(f"a{j}") or {}).get("totalCount") else None,
                    key=lambda p: p[1], query_fn=query_fn, calls=calls, cap=cap, sink=sink)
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
            3 if tier == "2K" and hit("2k") and not hit("1k|4k") else
            3 if tier == "1K" and hit("1k|performance|lite") and not hit("2k") else
            1 if hit("2k") else 0))
    p = (2 if hit("no[ _-]?esps?|pluginless", nv) else 0) + (1 if hit("esl|espfe", nv) else 0)
    return t, p
_LOW_4K = re.compile(r"(?i)(?<![a-z0-9])(?:with[-_ ]low[-_ ]res|low[-_ ]res[-_ ]textures?|mid[-_ ]quality[-_ ]pack|fps[-_ ]?boost|x1024|512)(?![a-z0-9])")
_ADDON_MAIN = re.compile(  # supplements lose to the base main file
    r"(?i)\b(?:update|hotfix|fix(?:es)?|patch(?:es)?|add-?on|part\s*(?:[2-9]|\d{2,}|ii+|two|three|four)|after\s+main|meshes?\s+only|resources?|optional)\b")
def _pick_main(files, texture_tier=None):
    """The main file; a texture_tier (1K/2K/4K) prefers the hardware's variant, then ESL or pluginless builds."""
    norm = [{**f, "fileId": f.get("fileId", f.get("file_id"))} for f in (files or ()) if isinstance(f, dict) and not _STALE.search(str(f.get("name") or ""))]
    mains = [f for f in norm if str(f.get("category", f.get("categoryId", ""))).upper() in add.MAIN and type(f.get("fileId")) is int and f["fileId"] > 0]
    ok = [f for f in mains if not _bad_rt(" ".join(str(f.get(k) or "") for k in ("name", "version")), str(f.get("name") or ""))]
    prim = lambda f: not _ADDON_MAIN.search(f"{f.get('name') or ''} {f.get('version') or ''}")
    if texture_tier in TEX_TIERS and ok and len({_tex_key(f, texture_tier) for f in ok}) > 1:
        return max(ok, key=lambda f: (*_tex_key(f, texture_tier), prim(f), f["fileId"]))
    if (ch := add.choose_file(norm)[0]): return ch
    return max(ok or mains, key=lambda f: (prim(f), f["fileId"]), default=None)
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
CURATE_CALL_MAX, CURATE_CACHE = 600, "modops.curation-cache.v1"
def _cache_row_ok(r):  # a resumed row needs every field, typed
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return (isinstance(r, dict) and num(r.get("rank"))
            and all(isinstance(r.get(k), str) for k in ("name", "summary", "category", "nexus_category"))
            and (r.get("fileid") is None or type(r["fileid"]) is int and r["fileid"] > 0 and isinstance(r.get("file_name"), str))
            and (not r.get("has_contents") or isinstance(r.get("plugins"), list)
                 and all(isinstance(x, str) for x in r["plugins"])))
def _pin_ok(p):  # only an HTTPS auto_direct release asset installs unattended
    if not (isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in ("tag", "archive", "url", "sha256"))): return False
    if not (_SHA.fullmatch(p["sha256"]) and _auto(p["url"])): return False
    if not _safe_arc(p["archive"]): return False
    if p.get("kind", "github") == "github":
        return _valid_gh_repo(p.get("repo")) and p["url"].casefold().startswith(f"https://github.com/{p['repo']}/releases/download/".casefold())
    return True
GLOBAL_SOURCES = COMMUNITY_SOURCES.with_name("global-sources.json")
def load_global_sources(path=None):
    data = read_json(path or GLOBAL_SOURCES)
    if data.get("schema") != "modops.global-sources.v1": raise ValueError("global-sources.json: wrong schema")
    return data
def _gm_ok(k, v):
    if k.startswith("author:"): return isinstance(v, list) and all(_valid_gh_repo(x) for x in v)
    return v is False or _pin_ok(v)
def _gh_author_repos(author):  # "topic:<t>": community pulse, >= 25 stars and pushed within ~6 months
    import modops
    try: return (r := modops.request_json(f"{modops.GITHUB_API}/search/repositories?q=topic:{author[6:]}+stars:>=25+pushed:>{time.strftime('%Y-%m-%d', time.gmtime(time.time() - 185 * 86400))}&sort=updated&per_page=50" if author.startswith("topic:") else f"{modops.GITHUB_API}/users/{author}/repos?per_page=50&sort=updated")) and (r.get("items") if isinstance(r, dict) else r)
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
                         github_fn=None, http_json=None, cache=None, author_repos_fn=None,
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
            pref = resolve_preferred_source(row, mirrors=[], github_fn=gh, http_json=http_json)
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
                    **{k: pref[k] for k in ("repo", "tag", "archive", "url", "sha256") if pref.get(k) is not None}})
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
                      cache_path=None, global_first=True, global_sources_path=None, http_json=None,
                      author_repos_fn=None, inspect_plugins_fn=None, texture_tier=None, zero_full_slots=False):
    """An ESL-biased +500 tier batch: global auto-download sources, then Nexus; zero_full_slots admits no Full plugin."""
    import modops, modops_size as size
    from modops_shared import atomic_replace_bytes, read_json_or, write_json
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
    def eligible(mid, r):
        txt, spaced = r["name"] + " " + r["summary"], _spaced(r["name"]) + " " + r["summary"]
        return (mid not in used_ids and not blocked({"modid": mid, "name": r["name"]}) and not r.get("rejected_reason") and not _bad_rt(txt) and not _STALE.search(r["name"])
                and not _NON_MOD.search(r["name"]) and taken.isdisjoint(_idents({"name": r["name"]})) and not any(p.search(t) for p in excl_pats for t in {txt, spaced})
                and not add._exclusive(catalogue, rules, mid, name=r["name"], category=r["nexus_category"])[1])
    dl_idx = _dl_index(ctx)  # on-disk archives need no click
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
        excl_pats=excl_pats, used_ids=used_ids, used_names=used_names, used_plugs=used_plugs, calls=calls, cap=cap, github_fn=github_fn, http_json=http_json,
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
                cn = str((ch := _pick_main(fm[m], texture_tier) or {}).get("name") or "")
                if not ch or texture_tier == "4K" and _LOW_4K.search(f"{pool[str(m)]['name']} {cn}") and not re.search(r"(?i)4k|cubemap", cn):
                    pool[str(m)].update(fileid=None, rejected_reason="LOW_RES_FOR_4K" if ch else "NO_MAIN_FILE")
                else: pool[str(m)].update(fileid=ch["fileId"], file_name=cn, file_version=ch.get("version"))
        picked = [m for m in order if pool[str(m)].get("fileid")] if nx_target > 0 else []
        if not rate_limited:
            need = [] if (rem2 := nx_target - _ready_count()) <= 0 else [(m, pool[str(m)]["fileid"]) for m in picked if "has_contents" not in pool[str(m)]][:max(rem2 * 2, rem2 + 40)]
            cm = {}
            try: _batch_mod_contents(need, query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap, sink=cm)
            except modops.ModopsError as exc: rate_limited = _rate_limited(exc)
            for m, fid in (p for p in need if p[1] in cm):
                r, paths = pool[str(m)], cm[fid]
                if paths is None:
                    r.update(rejected_reason="CONTENTS_UNAVAILABLE", contents_unavailable_fid=fid, contents_unavailable_at=int(time.time()))
                    continue
                man = add.manifest_paths(paths) if paths else {"plugins": [], "dlls": []}
                r.update(has_contents=True, plugins=man["plugins"], dlls=bool(man["dlls"]))
                if r["dlls"] and _bad_rt(f"{r['file_name']} {r.get('file_version') or ''} {r['summary']}", r["file_name"]): r["rejected_reason"] = "BAD_RUNTIME"
    except modops.ModopsError as exc:
        rate_limited, order = _rate_limited(exc), ranked() if nx_target > 0 else []
        picked = [m for m in order if pool[str(m)].get("fileid")] if nx_target > 0 else []
    finally:
        if cache_file: write_json(cache_file, cache)
    batch_entries, click_rows, mir_auto = list(g_entries), [], 0
    non_esl_used, light_used = g_used  # global-first plugins already spent part of both budgets
    for mid in picked:
        if len(batch_entries) >= target_count: break
        if (r := pool[str(mid)]).get("rejected_reason") or not r.get("has_contents"): continue
        fid, plugs = r["fileid"], [p for p in r["plugins"] if p.casefold() not in used_plugs]
        if len(plugs) != len(r["plugins"]): continue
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
            "why": f"tier-{target_tier} curation ({r['nexus_category']})", "sources": [url],
        }
        if not _pin_ok(pref := r.get("preferred_source")):  # only verified pins are cached
            r.pop("preferred_source", None)
            if _pin_ok(pref := resolve_preferred_source(entry, mirrors=mirrors, github_fn=github_fn, http_json=http_json)): r["preferred_source"] = pref
        if _pin_ok(pref) and not modops.version_newer(ver, pref["tag"]):
            mir_auto += 1
            entry.update(kind=pref["kind"], preferred_source=PREFERRED, auto_download=True, version=pref["tag"],
                         **{k: pref[k] for k in ("repo", "tag", "archive", "url", "sha256", "platform") if pref.get(k) is not None})
        batch_entries.append(entry)
        by_cat[r["nexus_category"]] = by_cat.get(r["nexus_category"], 0) + 1
        if not cached and entry["kind"] == "nexus":
            click_rows.append({"modid": mid, "fileid": fid, "name": name, "category": r["nexus_category"],
                               "url": url, "reason": "CLICK_REQUIRED"})
    grown, grow_ok, grow_err = None, False, None
    if batch_entries:
        try: grown, grow_ok = modops.grow_plan(catalogue, {"entries": batch_entries}, ctx=ctx)[0], True
        except modops.ModopsError as exc: grow_err = str(exc)
    te = size.tier_expansion_readiness(grown or {**catalogue, "entries": list(existing) + batch_entries}, target_tier, ctx=ctx)
    batch_doc = {
        "schema": "modops.tier-batch.v1", "target_tier": target_tier, "count": len(batch_entries),
        "api_calls": calls[0], "effective_max_calls": cap,
        "call_budget": "OK" if nx_target == 0 or cap > reserve or not discover else "INSUFFICIENT_CALL_BUDGET",
        "esl_bias_pct": te.get("esl_bias_pct"), "auto_direct": len(g_entries) + mir_auto,
        "source_breakdown": {"global_auto_direct": len(g_entries), "nexus_mirror_auto_direct": mir_auto, "nexus_fallback_click": len(click_rows)},
        "by_category": by_cat, "grow_ok": grow_ok, "grow_error": grow_err, "rate_limited": rate_limited,
        "more_categories": bool(discover and any(key_of(r) not in cache["exhausted"] for r in cfg.get("tier_expansion_categories", ()))),
        "readiness": te, "entries": batch_entries,
    }
    if out_file: atomic_replace_bytes(out_file, (json.dumps(batch_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), make_parents=True)
    if cache_file: write_json(cache_file, cache)
    click_file = Path(click_output) if click_output else (Path(mo2) / "modops" / f"modops-nexus-click-tier{target_tier}.html" if mo2 and apply else None)
    click_written = write_click_list_html(click_file, f"Dragon Break Workshop — Tier {target_tier} Nexus downloads", click_rows) if click_file else None
    applied = bool(apply and grow_ok and batch_entries)
    if applied: modops._backup_write_catalogue(cat_path, grown)
    return {**batch_doc, "applied": applied, "batch_file": str(out_file) if out_file else None,
            "cache_file": str(cache_file) if cache_file else None, "cached_mods": len(pool),
            "click_page": click_written, "click_count": len(click_rows)}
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
                                        max_calls=max_calls_per_wave, output_path=out, click_output=Path(tmp) / f"click-{t}{sfx}.html",
                                        apply=True, cache_path=shared_cache or Path(tmp) / f"tier-{t}.cache.json",
                                        texture_tier=eff_tier, zero_full_slots=zero_full_slots, **batch_kw)
                # an empty wave is no failure while categories remain: the next one pages on
                ok = rep["grow_ok"] or not (rep["count"] or rep["grow_error"]) and bool(rep.get("more_categories"))
                waves.append({"tier": t, "global_auto_direct": rep["source_breakdown"]["global_auto_direct"],
                              **{k: rep.get(k) for k in ("count", "auto_direct", "click_count", "grow_ok", "grow_error", "api_calls", "call_budget", "rate_limited")}, "grow_ok": ok})
                if rep["grow_ok"]:
                    for r in read_json(Path(tmp) / f"click-{t}{sfx}.json")["rows"]: add_click(r)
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
    page = Path(click_output) if click_output else (Path(mo2) / "downloads" / f"modops-nexus-click-{target_tier}.html" if (applied or (apply and all_ok and clicks)) and mo2 else None)
    if page: write_click_list_html(page, f"Dragon Break Workshop — Tier {target_tier} Nexus downloads (all waves)", clicks)
    total = lambda k: sum(w.get(k, 0) for w in grown)
    return {"schema": "modops.multiwave-curation.v1", "target_tier": target_tier, "waves": waves,
            "total_curated": total("count"), "total_auto_direct": total("auto_direct"), "global_auto_direct": total("global_auto_direct"),
            "click_count": len(clicks), "click_page": {"path": str(page) if page else None, "count": len(clicks)},
            "applied": applied, "all_grow_ok": all_ok, "rate_limited": rate_limited, "texture_tier": eff_tier, "hardware_advisory": advisory}
def _cand_from_entry(e, cid, *, quality_tier=1, supersedes=(), save_safe=True, pin_verified=True):
    plugs = [p for p in e.get("plugins", ()) if isinstance(p, str)]
    esl = not plugs or e.get("light") is True or e.get("esl") is True or all(p.casefold().endswith(".esl") for p in plugs)
    dll = bool(e.get("dlls") or e.get("dll"))
    rts = list(e.get("supported_runtimes") or e.get("runtimes") or (["1.7.104"] if dll else []))
    extras = {k: e[k] for k in ("modid", "fileid", "repo", "tag", "archive", "sha256", "url", "category", "preferred_source", "catalogue_name")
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
def _hf_latest(repo, *, repo_type="models", http_json=None):
    import modops
    if not _valid_gh_repo(repo) or repo_type not in ("models", "datasets"): return {}
    url = f"https://huggingface.co/api/{repo_type}/{repo}?blobs=true"
    get = http_json or (lambda u: modops.request_json(u, hosts=("huggingface.co",), headers={"Accept": "application/json"}))
    try: return get(url) or {}
    except modops.ModopsError: return {}
def _mirror_ok(m):
    k = m.get("kind")
    if k in ("github", "huggingface"): return _valid_gh_repo(m.get("repo"))
    url = m.get("url") or ""
    return k in ("direct", *_FORGES) and _auto(url) and _forge_ok(k, url)
def load_direct_mirrors(path=None):
    data = read_json(path or DIRECT_MIRRORS)
    if data.get("schema") != "modops.direct-mirrors.v1": raise ValueError("direct-mirrors.json: wrong schema")
    return [m for m in data.get("mirrors", ()) if isinstance(m, dict) and _mirror_ok(m)]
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
def resolve_preferred_source(entry, *, mirrors=None, github_fn=None, prefer_non_nexus=True, http_json=None, prefer_fresh=False):
    """A verified auto_direct GitHub/HuggingFace/direct source, else the Nexus card; prefer_fresh skips the entry's pin."""
    keep = {k: entry[k] for k in ("modid", "fileid") if entry.get(k) is not None}
    fb, url, sha = {"source_policy": "nexus_fallback", "kind": "nexus", **keep}, entry.get("url"), str(entry.get("sha256") or "").lower()
    if not prefer_non_nexus: return fb
    ek = entry.get("kind")
    repo = entry.get("repo") if ek != "nexus" and _valid_gh_repo(entry.get("repo")) else None
    rel_url = lambda u, r: bool(r and u.casefold().startswith(f"https://github.com/{r}/releases/download/".casefold()))
    gh_ok = lambda u, r: (h := urlsplit(u).hostname or "") not in _GH_HOSTS or h == "github.com" and rel_url(u, r)  # no branch/raw/codeload
    if not prefer_fresh and isinstance(url, str) and _SHA.fullmatch(sha) and _auto(url) and gh_ok(url, repo):
        arc, tag = str(entry.get("archive") or Path(urlsplit(url).path).name), str(entry.get("tag") or entry.get("version") or "1.0")
        if _forge_ok(ek, url) and _safe_arc(arc) and not _bad_rt(f"{tag} {arc}"):
            return {**keep, "source_policy": PREFERRED, "kind": "github" if repo and ek == "github" else "direct",
                    "platform": entry.get("platform") or classify_community_url(url)[2],
                    **({"repo": repo} if repo else {}), "tag": tag, "archive": arc, "url": url, "sha256": sha}
    if ek in _FORGES: return {**fb, "reason": "UNPINNED_DIRECT_MIRROR"}
    mir = _mirror_for(entry, all_direct_mirrors() if mirrors is None else mirrors) or {}
    hf = "huggingface" if entry.get("platform") == "huggingface" else None
    mk = mir.get("kind") or hf or (ek if ek in ("github", "huggingface", "direct") else None)
    if mk in ("direct", *_FORGES) and isinstance(murl := mir.get("url"), str):
        msha, marc = str(mir.get("sha256") or "").lower(), str(mir.get("archive") or Path(urlsplit(murl).path).name)
        mtag = str(mir.get("tag") or mir.get("version") or "1.0")
        if _SHA.fullmatch(msha) and _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and _auto(murl) and _forge_ok(mk, murl):
            return {**keep, "source_policy": PREFERRED, "kind": "direct", "platform": mir.get("platform") or classify_community_url(murl)[2],
                    "tag": mtag, "archive": marc, "url": murl, "sha256": msha}
        return {**fb, "reason": "UNPINNED_DIRECT_MIRROR"}
    if mk == "huggingface" and (hrepo := mir.get("repo") or repo):
        rtype = mir.get("repo_type") or entry.get("repo_type") or "models"
        if (rx := _rx(mir.get("asset_regex") or entry.get("asset_regex"))) is None: return {**fb, "repo": hrepo, "reason": "BAD_ASSET_REGEX"}
        info = _hf_latest(hrepo, repo_type=rtype, http_json=http_json)
        info = info if isinstance(info, dict) else {}
        sibs = [s for s in info.get("siblings") or () if isinstance(s, dict) and str(s.get("rfilename", "")).casefold().endswith((".7z", ".zip", ".rar")) and rx.fullmatch(Path(str(s["rfilename"])).name)]
        if len(sibs) != 1: return {**fb, "repo": hrepo, "reason": "NO_SINGLE_RELEASE_ARCHIVE"}
        rf, oid = str(sibs[0]["rfilename"]), str(((sibs[0].get("lfs") or {}).get("oid")) or "").lower()
        name, rev = Path(rf).name, str(info.get("sha") or "")
        tag = rev[:12] or "main"
        if rf.startswith("/") or ".." in Path(rf).parts or not re.fullmatch(r"[0-9a-f]{40}", rev):
            return {**fb, "repo": hrepo, "reason": "UNPINNED_RELEASE_ASSET"}
        pfx = "datasets/" if rtype == "datasets" else ""
        dl = f"https://huggingface.co/{pfx}{hrepo}/resolve/{rev}/{quote(rf, safe='/')}"
        if not (_SHA.fullmatch(oid) and not _bad_rt(f"{tag} {name}") and _auto(dl)):
            return {**fb, "repo": hrepo, "reason": "UNPINNED_RELEASE_ASSET"}
        return {**keep, "source_policy": PREFERRED, "kind": "direct", "platform": "huggingface", "repo": hrepo, "tag": tag, "archive": name, "url": dl, "sha256": oid}
    if not (repo := mir.get("repo") or repo): return fb
    if (rx := _rx(mir.get("asset_regex") or entry.get("asset_regex"))) is None: return {**fb, "repo": repo, "reason": "BAD_ASSET_REGEX"}
    rel_dl, pin_fb = f"https://github.com/{repo}/releases/download/".casefold(), None
    if not prefer_fresh and isinstance(murl := mir.get("url"), str) and _SHA.fullmatch(msha := str(mir.get("sha256") or "").lower()):
        marc, mtag = str(mir.get("archive") or Path(urlsplit(murl).path).name), str(mir.get("tag") or "1.0")
        if _safe_arc(marc) and not _bad_rt(f"{mtag} {marc}") and murl.casefold().startswith(rel_dl) and _auto(murl):
            pin_fb = {**keep, "source_policy": PREFERRED, "kind": "github", "platform": "github", "repo": repo, "tag": mtag, "archive": marc, "url": murl, "sha256": msha}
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
    return {**keep, "source_policy": PREFERRED, "kind": "github", "platform": "github", "repo": repo, "tag": tag, "archive": name, "url": dl, "sha256": dig[7:].lower()}
def check_mirror_updates(entries, *, mirrors=None, github_fn=None, http_json=None, ctx=None):
    """run_update observations: mirrors with a newer SHA-256-pinned release, without Nexus calls."""
    import modops, modops_nexus_api as nx
    mirrors, out = load_direct_mirrors() if mirrors is None else mirrors, []
    rows = [e for e in entries if isinstance(e, dict) and e.get("kind") in ("nexus", "direct")
        and (_mirror_for(e, mirrors) or e.get("platform") == "huggingface")]
    look = lambda e: resolve_preferred_source(e, mirrors=mirrors, github_fn=github_fn, http_json=http_json, prefer_fresh=True)
    for e, f in zip(rows, nx.pooled(look, rows, ctx and nx.update_cache(ctx))):
        inst, pref = str(e.get("version") or e.get("file_version") or ""), f.result()
        hf = pref.get("platform") == "huggingface"  # an HF tag is the head commit
        if _pin_ok(pref) and (pref["tag"] != inst if hf else modops.version_newer(pref["tag"], inst)):  # no downgrade
            out.append({"name": e.get("name"), "source": pref["kind"], "installed": inst, "available": pref["tag"],
                        "tag": pref["tag"], "mirror": pref, "entry": e})
    return out
def _arbitrate_renewal_ties(clean_slots, *, soft_refs=None, decide_fn=None):  # shortcut: +0.05 CHT breaks an exact tie; a winner at 1.0 keeps id order
    if decide_fn is None and os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1": return
    import modops_size as size
    fn = decide_fn or (lambda st, q: __import__("modops_models").decide(st, q, auto_start=False, prefer="nemotron-decision", timeout=2.5))
    for sid, sl in list(clean_slots.items()):
        cur, sc = next((c for c in sl["candidates"] if c["id"] == sl["current"]), None), lambda c: size.rank(c, sl["current"])
        elig = [c for c in sl["candidates"] if c["id"] != sl["current"] and c.get("pin_verified") is True and c.get("known_defects", 0) == 0
                and (not sl.get("save_locked") or c.get("save_safe") is True) and c.get("quality_tier", 1) > (cur or {}).get("quality_tier", 1)]
        if not 2 <= len(tied := [c for c in elig if sc(c) == max(map(sc, elig))]) <= 8: continue
        crit = {c["id"]: f"{c.get('name', c['id'])} (esl={c.get('esl')})"[:80] for c in tied}
        try: ans = (r := fn({"slot": str(sid)[:60], "current": str((cur or {}).get("name", ""))[:80], "target": "Skyrim SE 1.7.104 Community Shaders 2.0 TruePBR HDR10 maximum quality"},
            {"winner": {"type": "choice", "instructions": "Pick the highest-fidelity compatible successor.", "criteria": crit}})).get("ok") and (r.get("answers") or {}).get("winner")
        except Exception: continue
        if not (isinstance(ans, dict) and isinstance(ch := ans.get("choice"), str) and ch in crit and type(cf := ans.get("confidence")) in (int, float) and 0.70 <= cf <= 1): continue
        new = {**sl, "candidates": [{**c, "cht_coverage": min(1.0, float(c.get("cht_coverage", 0.0)) + 0.05)} if c["id"] == ch else c for c in sl["candidates"]]}
        if size.plan_slot_renewals({sid: new}, soft_refs=soft_refs)[sid]["id"] == ch: clean_slots[sid] = new
def discover_renewal_spec(ctx, *, discover=False, save_mode="active_save", slots_path=None,
                          max_calls=40, click_output=None, query_fn=None, files_fn=None,
                          contents_fn=None, github_fn=None, write=False, decide_fn=None):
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
        return picks, _batch_mod_contents([(m, ch["fileId"]) for m, ch in picks.items()], query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap)
    if discover:  # resolve successors' fileid and plugins for the download index
        mids = sorted({m for sl in live for kc in sl["known_candidates"] if not match(kc) and type(m := kc.get("modid")) is int and m > 0})
        picks, cm = resolve(mids, cap)
        info = {m: {"fileid": ch["fileId"], "md5": ch.get("md5")} | ({"plugins": add.manifest_paths(cm[ch["fileId"]])["plugins"]} if cm.get(ch["fileId"]) is not None else {}) for m, ch in picks.items()}
    slots, mk_slot = {}, lambda cur, nx, terms, cat, cands: {"current": cur, "save_locked": save_mode == "active_save",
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
                    item.update({k: pref[k] for k in ("repo", "tag", "archive", "url", "sha256") if pref.get(k) is not None}, preferred_source=PREFERRED)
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
                for e in (e for e in grp if qt(e) > qt(cur)):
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
        rr = size.stale_round(stale, old, mo2 and mo2 / "modops" / "renewal-scan-state.json", write)
        dates = files([e["modid"] for ts, e, _ in rr if not ts and old(e)], cap // 4)
        for _, e, ec in rr:
            e.update({"file_date_epoch": f.get("date") for f in dates.get(e["modid"], ()) if f.get("fileId", f.get("file_id")) == e.get("fileid")})
            cid, term = f"inst-{e['modid']}", max(size.subject(e["name"]), key=lambda w: (len(w), w), default="")
            slots[f"stale-{e['modid']}"] = mk_slot(cid, cat_to_nx[ec], [term], ec, [_cand_from_entry(e, cid, quality_tier=1, pin_verified=True)])
        aged = {f"stale-{e['modid']}" for _, e, _ in rr if old(e, 0)}
        excl_pats, found, fps, blocked = _excl(cfg, existing), [], _c1_fps(ctx), blocked_fn(cfg)
        for sid, sl in sorted(slots.items(), key=lambda kv: (kv[0] not in aged, kv[0].startswith("stale-"))):
            if calls[0] >= cap - cap // 2: break  # half is for contents
            term = (sl.get("search_terms") or (None,))[0]
            if not (sl.get("nexus_category") or term): continue
            seen_mids = {c.get("modid") for c in sl["candidates"]}
            for nd in _gql_category_mods(qfn, sl.get("nexus_category"), term=term, count=8, calls=calls, cap=cap):
                mid, txt = nd.get("modId"), (nm := str(nd.get("name") or "")) + f" {nd.get('summary') or ''}"
                if (type(mid) is int and mid > 0 and mid not in seen_mids and not match(kc := {"modid": mid, "name": nm}) and not blocked(kc)
                        and not any(p.search(txt) for p in excl_pats) and not _bad_rt(txt) and not _STALE.search(nm)):
                    found.append((sid, nd, txt))
        picks, cmap = resolve([*dict.fromkeys(nd["modId"] for _, nd, _ in found)], (calls[0] + cap + 1) // 2)
        for sid, nd, txt in found:
            cs = slots[sid]["candidates"]
            if not (ch := picks.get(mid := nd["modId"])) or any(c["id"] == f"nx-{mid}" for c in cs + peers.get(sid, [])): continue
            man, known = add.manifest_paths(cmap.get(fid := ch["fileId"])), cmap.get(fid) is not None
            plugs = man["plugins"]
            esl = known and all(p.casefold().endswith(".esl") for p in plugs)
            qt = _peer_tier(nd.get("endorsements"), txt, pol, fps, tex, nd) + (sid in aged)
            peer_name = _safe_name(nd.get("name") or f"nx-{mid}", mid, set())  # it becomes the mod folder
            pin = is_pinned({"id": f"nx-{mid}", "modid": mid, "fileid": fid, "name": peer_name, "archive": ch.get("name")})
            pref = resolve_preferred_source({"kind": "nexus", "modid": mid, "fileid": fid}, mirrors=mirrors, github_fn=github_fn) if _mirror_for({"modid": mid}, mirrors) else {}
            auto = {k: pref[k] for k in ("repo", "tag", "archive", "url", "sha256") if pref.get(k)} | {"preferred_source": PREFERRED} if _pin_ok(pref) else {}
            peers.setdefault(sid, []).append({  # advisory: same-category peers prove no supersession
                "id": f"nx-{mid}", "name": peer_name, "modid": mid, "fileid": fid, "category": slots[sid]["category"], "quality_tier": qt,
                "cht_coverage": 0.0, "esl": esl, "supersedes": [], "known_defects": 0, "full_slots": 0 if esl else len(plugs), "plugins": plugs, "dll": bool(man["dlls"]),
                "runtimes": ["1.7.104"] if man["dlls"] else [], "save_safe": known and not plugs, "contents_known": known, "md5": ch.get("md5"), "pin_verified": pin or bool(auto), "archive": str(ch.get("name") or ""), "url": _nx_files(mid, fid), **auto})
            if (sid in aged and known and not man["dlls"] and qt - cs[0]["quality_tier"] > 2
                    and size.res_fits(tex, cs[0]["name"], f"{nd.get('name') or ''} {ch.get('name') or ''}")
                    and size.same_subject(cs[0]["name"], nd.get("name"), nd.get("summary"))):
                cs.append(peers[sid][-1])  # hysteresis: 2+ tiers up
        size.pin_nexus_md5(slots, cached, query_fn=qfn, calls=calls, cap=cap)
    has_prof = mo2 and prof and Path(prof).is_dir()
    soft_refs, soft_warn = size.scan_profile_soft_refs(ctx) if has_prof else ({}, [])
    clean_slots = {k: {"current": v["current"], "save_locked": v["save_locked"],
                       "candidates": v["candidates"]} for k, v in slots.items()}
    _arbitrate_renewal_ties(clean_slots, soft_refs=soft_refs, decide_fn=decide_fn)
    plan, clicks = size.plan_slot_renewals(clean_slots, soft_refs=soft_refs), []
    for sid, rw in plan.items():
        if rw["decision"] == "BLOCKED_UNVERIFIED_SOURCE" and rw.get("id"):
            c = next((x for x in clean_slots[sid]["candidates"] if x["id"] == rw["id"]), {})
            if (mid := c.get("modid")) or _valid_gh_repo(c.get("repo")):
                fid, page = c.get("fileid"), f"https://github.com/{c.get('repo')}/releases/latest"
                clicks.append({"slot": sid, "modid": mid, "fileid": fid, "name": c.get("name") or rw["id"], "url": c.get("url") or (_nx_files(mid, fid) if mid else page),
                               "reason": f"replaces {rw.get('current')} (tier/score {rw.get('score')})"})
    cpath = Path(click_output) if click_output else (mo2 / "modops" / "modops-nexus-click-renew.html" if write and mo2 and clicks else None)
    from modops_sort import CATEGORIES
    cov = {c: {"slots": sorted(s["slot_id"] for s in cfg.get("slots", ()) if s.get("category") == c),
               "stale_capable": c in cat_to_nx,
               "pipeline_auto_renew": c in ("Translation", "Generated", "Patches")} for c in CATEGORIES}
    return {"category_coverage": cov, "schema": "modops.renewal-spec.v1",
            "tier": size.profile_size(ctx) or catalogue.get("scale", {}).get("size", 1000), "save_mode": save_mode,
            "slots": clean_slots, "soft_refs": soft_refs, "soft_warnings": soft_warn, "plan": plan, "owner_click_needed": clicks, "peers": peers,
            "click_page": write_click_list_html(cpath, "Dragon Break Workshop — Cross-Mod Renewal downloads", clicks) if cpath else None, "api_calls": calls[0]}
