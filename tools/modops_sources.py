"""Requirement source adapter boundary (Nexus and GitHub only) and the M3 4-tier community gate."""
import json, re
from pathlib import Path
from urllib.parse import urlsplit
import modops_add as add
COMMUNITY_SOURCES = Path(__file__).resolve().parents[1] / "config" / "community-sources.json"
class SourceRefused(RuntimeError): code = property(lambda self: self.args[0])
def community_policy(path=COMMUNITY_SOURCES):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "modops.community-sources.v1": raise ValueError("community-sources.json: wrong schema")
    return data
def check_community_source(url, files=(), *, name=None, sha256=None, advisory=False, policy=None, scanner=None):
    """Tier (0-3) a community source may be used at, or SourceRefused(code). Fail-closed: Class B files need a sha256 pin, Class C binaries need Tier 0/2 plus a CLEAN D-9 scan of local paths."""
    pol = policy or community_policy()
    if advisory and not pol["advisory_registries"]["keys"]: raise SourceRefused("NO_TRUSTED_KEYS_REFUSE_ALL")
    if name and any(s["name"].casefold() == str(name).casefold() and s["status"] == "UNRESOLVED_REFUSED" for s in pol["site_classification"]): raise SourceRefused("UNRESOLVED_REFUSED", name)
    try: port = (u := urlsplit(str(url))).port
    except ValueError: raise SourceRefused("URL_MALFORMED") from None
    host = (u.hostname or "").casefold()
    if u.scheme != "https" or "@" in u.netloc or port not in (None, pol["https_port"]): raise SourceRefused("HTTPS_REQUIRED", host)
    if pol["allow_nsfw"] is not True and any(host in t.get("nsfw_hosts", ()) for t in pol["tiers"]): raise SourceRefused("NSFW_SOURCE_REFUSED", host)
    pinned = isinstance(sha256, str) and re.fullmatch(pol["sha256_pattern"], sha256) is not None
    tier = min((t["tier"] for t in pol["tiers"] if host in t["hosts"] and (pinned or not t["sha256_required"])), default=None)
    if tier is None: raise SourceRefused("SOURCE_NOT_IN_TIERS", host)
    classes = [next((c for c, exts in pol["risk_classes"].items() if Path(str(f)).suffix.casefold() in exts), None) for f in files]
    if "B" in classes and not pinned: raise SourceRefused(pol["refusal_codes"]["B"], host)
    if (binaries := [f for f, c in zip(files, classes) if c == "C"]):
        import modops_elevate  # D-9 hook: without a scanner every binary is NOT_CLEAN
        if tier not in (0, 2) or modops_elevate.scan_files(binaries, scanner=scanner)["status"] != "CLEAN": raise SourceRefused(pol["refusal_codes"]["C"], host)
    return tier
PLATFORM_KEYS = (("nexus", "nexus"), ("github", "github"), ("gitlab", "gitlab"), ("codeberg", "codeberg"), ("sourceforge", "sourceforge"), ("moddb", "moddb"), ("huggingface", "huggingface"), ("hf.co", "huggingface"),
    ("forgecdn", "curseforge"), ("patreon", "patreon"), ("discord", "discord"), ("google", "google_drive"), ("afkmods", "afkmods"), ("loverslab", "loverslab"), ("reddit", "reddit"), ("9damao", "9dm"), ("9dmods", "9dm"),
    ("bilibili", "bilibili"), ("gamer.com.tw", "bahamut"), ("arca.live", "arca"), ("mega.nz", "mega"), ("mediafire", "mediafire"))
def classify_community_url(url, closure=None, *, policy=None):
    """(auto_direct | nexus_api_or_click | community_click_card | refused, host, platform) from config/network-closure.json; enforces HTTPS/443/no-IP/no-empty-label and community-sources allow_nsfw."""
    import modops_net
    c, pol = closure or json.loads(COMMUNITY_SOURCES.with_name("network-closure.json").read_text(encoding="utf-8")), policy or community_policy()
    try: host = modops_net.check_url(url, (*c["hosts"], *c["owner_page_hosts"]), host_suffixes=c["nexus_cdn_suffixes"]).hostname.casefold()
    except modops_net.NetRefused as exc: return "refused", str(exc.args[-1]), "unlisted"
    if not host or host.startswith(".") or ".." in host: return "refused", host, "unlisted"
    if pol.get("allow_nsfw") is not True and any(host in {h.casefold() for h in t.get("nsfw_hosts", ())} for t in pol.get("tiers", ())): return "refused", host, "nsfw_disabled"
    plat = next((p for k, p in PLATFORM_KEYS if k in host), "other")
    return ("nexus_api_or_click" if plat == "nexus" else "auto_direct" if host in {h.casefold() for h in c["hosts"]} else "community_click_card"), host, plat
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
