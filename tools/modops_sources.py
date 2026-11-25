"""Requirement source adapter boundary (Nexus and GitHub only).

Future adapters implement identify(url), metadata(item), resolve(requirement),
and acquire_plan(item). Unsupported sites resolve to None, never guessed.
Nexus archives always require an owner click; GitHub AUTO requires publisher
SHA256 and the exact tagged release asset URL verified by modops_add.
"""
from __future__ import annotations

import modops_add as add


class RequirementsSchemaError(RuntimeError):
    """GraphQL schema/validation failure: halt the whole batch, never cache."""


def requirement_modid(requirement):
    """Normalize Nexus GraphQL modId (positive int or ASCII decimal string)."""
    if not isinstance(requirement, dict):
        return None
    value = requirement.get("modId", requirement.get("modid"))
    if type(value) is int:
        return value if value > 0 else None
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        parsed = int(value)
        return parsed if parsed > 0 else None
    return None


class NexusGithubAdapter:
    """Only approved public Nexus API metadata and GitHub releases."""

    def __init__(self, *, nexus=None, github=None, contents=None):
        self._nexus = nexus
        self._github = github
        self._contents = contents

    @property
    def requirements_batch_size(self):
        # Injected test adapters make one synthetic call per mod. Production
        # GraphQL uses up to twelve aliases in one network operation.
        return 1 if self._nexus is not None else 12

    def requirements_batch(self, modids):
        """One official Nexus GraphQL requirements-only query (no files/CHT)."""
        if not modids or len(modids) > self.requirements_batch_size or any(
                type(mid) is not int or mid < 1 for mid in modids):
            raise ValueError("invalid requirement batch")
        if self._nexus is not None:
            return {mid: self.metadata({"kind": "nexus", "modid": mid})
                    for mid in modids}
        import modops
        fragments = [
            ('r%d:mod(modId:"%d",gameId:1704){modRequirements'
             '{nexusRequirements(count:40){nodes'
             '{modId modName url externalRequirement}}'
             'dlcRequirements{gameExpansion{name}}}}') % (i, mid)
            for i, mid in enumerate(modids)]
        try:
            result = modops.nexus_query("query { " + " ".join(fragments) + " }", {})
        except modops.ModopsError as exc:
            if "never downloading from website" in str(exc).casefold():
                raise RequirementsSchemaError("Nexus GraphQL validation errors") from exc
            raise
        if not isinstance(result, dict) or result.get("errors"):
            raise RequirementsSchemaError("Nexus GraphQL validation errors")
        mapped = {}
        for i, mid in enumerate(modids):
            info = result.get("r" + str(i))
            data = info.get("modRequirements") if isinstance(info, dict) else None
            if not isinstance(data, dict):
                mapped[mid] = {"requirements_unverified": True, "requirements": []}
                continue
            nexus = data.get("nexusRequirements")
            nodes = nexus.get("nodes") if isinstance(nexus, dict) else None
            dlc = data.get("dlcRequirements")
            if not isinstance(nodes, list) or not isinstance(dlc, list):
                mapped[mid] = {"requirements_unverified": True, "requirements": []}
                continue
            mapped[mid] = {"requirements": nodes + [
                {"name": (row.get("gameExpansion") or {}).get("name") or "DLC",
                 "dlcName": (row.get("gameExpansion") or {}).get("name") or "DLC",
                 "externalRequirement": True}
                for row in dlc if isinstance(row, dict)]}
        return mapped

    def identify(self, url):
        parsed = add.parse_url(url)
        if "verdict" in parsed:
            return None
        if parsed["kind"] in ("nexus", "github"):
            return parsed
        return None

    def metadata(self, item):
        kind = item.get("kind")
        if kind == "nexus":
            fetch = self._nexus or add.nexus_metadata
            info = fetch(item["modid"])
            if not isinstance(info, dict):
                raise ValueError("Nexus metadata must be an object")
            info = dict(info)
            if (info.get("contents") is None and
                    type(item.get("fileid")) is int and item["fileid"] > 0):
                index = (self._contents or add.nexus_file_contents)(
                    item["modid"], item["fileid"])
                if index is not None:
                    info["contents"] = index
            return info
        if kind == "github":
            fetch = self._github or add.github_metadata
            info = fetch(item["repo"], item.get("tag"))
            if not isinstance(info, dict):
                raise ValueError("GitHub metadata must be an object")
            return info
        return None

    def resolve(self, requirement):
        """Return a provider identity, not a permission to auto-install."""
        if not isinstance(requirement, dict):
            return None
        url = requirement.get("url") or requirement.get("source_url")
        if isinstance(url, str) and url:
            # A declared external identity must never silently become a
            # different Nexus source because an unrelated modId was supplied.
            return self.identify(url)
        modid = requirement_modid(requirement)
        if modid is not None and not requirement.get("externalRequirement"):
            return self.identify(
                "https://www.nexusmods.com/skyrimspecialedition/mods/" + str(modid))
        return None

    def acquire_plan(self, item):
        kind = item.get("kind")
        if kind == "nexus":
            return {"mode": "CLICK", "url": add.parse_url(
                "https://www.nexusmods.com/skyrimspecialedition/mods/" +
                str(item["modid"]))["canonical"]}
        if kind == "github":
            source = item.get("entry") if "entry" in item else item
            row = {"entry": source, "url": ("https://github.com/" +
                str(source.get("repo", "")) + "/releases/tag/" +
                str(source.get("tag", "")))}
            try:
                add._selected_entry(row)  # strict tag, asset, repository and digest
            except Exception:
                return {"mode": "NONE", "reason": "GitHub publisher SHA256 or asset unverified"}
            return {"mode": "AUTO", "url": source["url"],
                    "sha256": source["sha256"]}
        return {"mode": "NONE", "reason": "unsupported provider"}
