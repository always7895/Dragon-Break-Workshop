"""Requirement source adapter boundary (Nexus and GitHub only)."""
from __future__ import annotations
import modops_add as add
class RequirementsSchemaError(RuntimeError):
    """GraphQL schema/validation failure: halt the whole batch, never cache."""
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
