"""Pure, closed-schema source intake. Evidence is a claim, never authority.

No network, files, acquisition, consent writes, or planner admission. Callers retain
and independently verify evidence bytes; digests bind claims, not their truth.
"""
from __future__ import annotations

from datetime import date
import hashlib
import ipaddress
import json
import re
from urllib.parse import urlsplit

SCHEMA = "modops.source-candidate.v1"
REPORT_SCHEMA = "modops.source-intake.v1"
RIGHTS = ("acquire", "modify", "translate", "redistribute")
STATES = ("allowed", "restricted", "unknown")
ROUTES = ("manual", "https", "github-release", "nexus")
# Closed vocabulary from the reviewed rights.spdx policy; recognition alone is
# never a release/file permission. Custom terms need separate retained evidence.
REVIEWED_LICENSES = frozenset({
    "MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "MPL-2.0",
    "GPL-2.0", "GPL-2.0-only", "GPL-2.0-or-later",
    "GPL-3.0", "GPL-3.0-only", "GPL-3.0-or-later",
    "LGPL-2.1", "LGPL-2.1-only", "LGPL-2.1-or-later",
    "LGPL-3.0", "LGPL-3.0-only", "LGPL-3.0-or-later",
    "CC-BY-4.0", "CC-BY-SA-4.0"})
CUSTOM_LICENSE = "reviewed-custom"


class CatalogError(ValueError):
    """Fixed codes only: never reflect untrusted values in diagnostics."""


def _need(condition, code):
    if not condition:
        raise CatalogError(code)


def _object(value, keys):
    _need(type(value) is dict and set(value) == set(keys.split()), "SHAPE_INVALID")


def _match(value, pattern, limit=256):
    return isinstance(value, str) and len(value) <= limit and re.fullmatch(pattern, value) is not None


def _token(value):
    _need(_match(value, r"[A-Za-z0-9][A-Za-z0-9._+-]*", 128), "IDENTITY_INVALID")


def _digest(value):
    return _match(value, r"[0-9a-f]{64}", 64)


def _date(value):
    try:
        _need(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "DATE_INVALID")
    except (ValueError, TypeError):
        raise CatalogError("DATE_INVALID") from None


def public_url(value):
    """Only public HTTPS locators, never query/fragment/userinfo/encoded paths.

    This is report hygiene, not a network/SSRF authorization. No URL is fetched.
    Private pages must not be submitted even if their URL looks public.
    """
    _need(isinstance(value, str) and len(value) <= 2048, "PRIVATE_LOCATOR")
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").removesuffix(".")
        valid = (parts.scheme == "https" and parts.username is None and parts.password is None
                 and parts.port is None and not parts.query and not parts.fragment
                 and not any(c in value for c in ("%", "\\", "?", "#"))
                 and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host) is not None
                 and not host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".invalid"))
                 and re.fullmatch(r"/[A-Za-z0-9._~+/@-]*|", parts.path) is not None
                 and not re.search(r"(?i)(token|secret|password|signature|credential|users|home|private)(?:[=/._-]|$)", parts.path)
                 and not any(p in (".", "..") for p in parts.path.split("/")))
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            valid = False
        _need(valid, "PRIVATE_LOCATOR")
    except ValueError:
        raise CatalogError("PRIVATE_LOCATOR") from None
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _evidence(value):
    _object(value, "url sha256")
    public_url(value["url"])
    _need(_digest(value["sha256"]), "EVIDENCE_INVALID")


def _file(value):
    _token(value)
    _need(value.lower().endswith((".zip", ".7z", ".rar"))
          and not re.match(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])\.", value), "FILE_INVALID")


def validate(candidate):
    """Validate structure; unknown facts are representable but never eligible."""
    c = candidate
    _object(c, "schema author source release file discovery dependencies scan rights")
    _need(c["schema"] == SCHEMA, "SCHEMA_INVALID")
    a, s, r, f = (c[k] for k in ("author", "source", "release", "file"))
    _object(a, "id page")
    # Author labels are opaque source identities, not filenames or release tags.
    _need(_match(a["id"], r"[A-Za-z0-9][A-Za-z0-9._+\[\]-]*", 128), "IDENTITY_INVALID")
    public_url(a["page"])
    _object(s, "community page origin retrieval")
    _token(s["community"])
    public_url(s["page"])
    public_url(s["origin"])
    _object(r, "id version published_on")
    _token(r["id"])
    _token(r["version"])
    _need(any(ch.isdigit() for ch in r["version"]), "VERSION_INVALID")
    _date(r["published_on"])
    _object(f, "id name sha256 hash_basis")
    _token(f["id"])
    _file(f["name"])
    _need(f["sha256"] == "unknown" or _digest(f["sha256"]), "HASH_INVALID")
    _need(f["hash_basis"] in ("publisher-digest", "owner-verified", "unknown"), "HASH_INVALID")
    retrieval = s["retrieval"]
    _need(type(retrieval) is dict and isinstance(retrieval.get("route"), str), "ADAPTER_INVALID")
    route = retrieval["route"]
    if route == "https":
        _object(retrieval, "route url")
        public_url(retrieval["url"])
    elif route == "github-release":
        _object(retrieval, "route repo tag")
        _need(_match(retrieval["repo"], r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", 140), "ADAPTER_INVALID")
        _token(retrieval["tag"])
        _need(retrieval["tag"] == r["id"] and s["origin"] ==
              "https://github.com/" + retrieval["repo"] + "/releases/tag/" + retrieval["tag"], "ADAPTER_IDENTITY_MISMATCH")
    elif route == "nexus":
        _object(retrieval, "route game mod_id file_id")
        _need(_match(retrieval["game"], r"[a-z0-9]+", 64), "ADAPTER_INVALID")
        _need(all(type(retrieval[k]) is int and 1 <= retrieval[k] < 2**31 for k in ("mod_id", "file_id")), "ADAPTER_INVALID")
        _need(str(retrieval["file_id"]) == f["id"] and s["origin"] ==
              f"https://www.nexusmods.com/{retrieval['game']}/mods/{retrieval['mod_id']}", "ADAPTER_IDENTITY_MISMATCH")
    else:
        _object(retrieval, "route")
        _token(route)  # Arbitrary unsupported adapter names produce a handoff, not a fetch.
    d = c["discovery"]
    _object(d, "status checked_on response_sha256")
    _need(d["status"] == "public-metadata", "DISCOVERY_INVALID")
    _date(d["checked_on"])
    _need(d["checked_on"] >= r["published_on"] and _digest(d["response_sha256"]), "DISCOVERY_INVALID")
    deps = c["dependencies"]
    _object(deps, "status release evidence requirements")
    _need(deps["status"] in ("complete", "unknown", "masters-only"), "DEPENDENCIES_INVALID")
    _token(deps["release"])
    _evidence(deps["evidence"])
    _need(type(deps["requirements"]) is list and len(deps["requirements"]) <= 256, "DEPENDENCIES_INVALID")
    for dep in deps["requirements"]:
        _object(dep, "id release version evidence")
        for key in ("id", "release", "version"):
            _token(dep[key])
        _need(any(ch.isdigit() for ch in dep["version"]), "DEPENDENCIES_INVALID")
        _evidence(dep["evidence"])
    scan = c["scan"]
    _object(scan, "status sha256 evidence_sha256 scanned_on")
    _need(scan["status"] in ("clean", "threat", "unknown", "not-performed"), "SCAN_INVALID")
    for key in ("sha256", "evidence_sha256"):
        _need(scan[key] == "unknown" or _digest(scan[key]), "SCAN_INVALID")
    if scan["scanned_on"] != "unknown":
        _date(scan["scanned_on"])
    rights = c["rights"]
    _object(rights, "license license_evidence basis verification_sha256 scope release files evidence acquire modify translate redistribute")
    _token(rights["license"])
    _need(rights["basis"] in ("publisher", "owner-verified", "unknown"), "RIGHTS_INVALID")
    _need(rights["verification_sha256"] == "unknown" or _digest(rights["verification_sha256"]), "RIGHTS_INVALID")
    _need(type(rights["license_evidence"]) is list and len(rights["license_evidence"]) <= 32, "RIGHTS_INVALID")
    for item in rights["license_evidence"]:
        _evidence(item)
    _need(rights["scope"] in ("exact-release-files", "unknown"), "RIGHTS_INVALID")
    _token(rights["release"])
    _need(type(rights["files"]) is list and len(rights["files"]) <= 256, "RIGHTS_INVALID")
    for item in rights["files"]:
        _object(item, "id sha256")
        _token(item["id"])
        _need(_digest(item["sha256"]), "RIGHTS_INVALID")
    _need(type(rights["evidence"]) is list and len(rights["evidence"]) <= 32, "RIGHTS_INVALID")
    for item in rights["evidence"]:
        _evidence(item)
    _need(all(rights[k] in STATES for k in RIGHTS), "RIGHTS_INVALID")
    return c


def identity(candidate):
    """Canonical origin and author distinguish unrelated reuploads of equal bytes."""
    c = validate(candidate)
    return digest([c["author"], c["source"]["origin"], c["release"], c["file"]])


def _publisher(value):
    """Identity on already-validated URLs; shared-host roots prove no publisher."""
    parts = urlsplit(value)
    host = parts.hostname.removesuffix(".")
    path = parts.path.split("/")[1:]
    if host in ("github.com", "www.github.com", "raw.githubusercontent.com"):
        if (len(path) < 2 or not re.fullmatch(r"[A-Za-z0-9-]+", path[0])
                or not re.fullmatch(r"[A-Za-z0-9._-]+", path[1])):
            return None
        return (host, path[0], path[1])
    if host in ("www.nexusmods.com", "nexusmods.com"):
        if (len(path) < 3 or not re.fullmatch(r"[a-z0-9]+", path[0])
                or path[1] != "mods" or not re.fullmatch(r"[1-9][0-9]*", path[2])):
            return None
        return (host, path[0], path[1], path[2])
    return (host,)


def _rights_evidence_bound(value, origin, publishers):
    publisher = _publisher(value)
    if publisher is not None and len(publisher) == 1:
        # Unknown hosting layouts cannot use an author page to widen the origin.
        source, evidence = urlsplit(origin), urlsplit(value)
        prefix = source.path if source.path.endswith("/") else source.path + "/"
        return (publisher[0] == source.hostname.removesuffix(".")
                and (evidence.path == source.path or evidence.path.startswith(prefix)))
    return publisher in publishers


def rights_problem(c):
    rights, release, file = c["rights"], c["release"], c["file"]
    if rights["license"] not in REVIEWED_LICENSES and rights["license"] != CUSTOM_LICENSE:
        return "LICENSE_UNKNOWN"
    if rights["license"] == CUSTOM_LICENSE and not rights["license_evidence"]:
        return "LICENSE_UNKNOWN"
    if rights["scope"] != "exact-release-files" or rights["release"] != release["id"]:
        return "RIGHTS_RELEASE_UNBOUND"
    if rights["files"] != [{"id": file["id"], "sha256": file["sha256"]}]:
        return "RIGHTS_FILES_UNBOUND"
    if not rights["evidence"]:
        return "RIGHTS_EVIDENCE_ABSENT"
    # No retained owner-verification store exists; a supplied digest is no proof.
    if rights["basis"] != "publisher":
        return "RIGHTS_EVIDENCE_UNBOUND"
    publishers = {_publisher(c["source"]["origin"]), _publisher(c["author"]["page"])}
    publishers.discard(None)
    if any(not _rights_evidence_bound(item["url"], c["source"]["origin"], publishers)
           for item in rights["evidence"] + rights["license_evidence"]):
        return "RIGHTS_EVIDENCE_UNBOUND"
    return None


def assess(candidate, operation="acquire"):
    """Eligibility only for this intake stage, never install/runtime/rights proof."""
    c = validate(candidate)
    _need(operation in RIGHTS, "OPERATION_INVALID")
    reasons = []
    problem = rights_problem(c)
    if problem:
        reasons.append(problem)
    if c["rights"][operation] != "allowed":
        reasons.append("RIGHT_NOT_ALLOWED")
    if operation == "redistribute":
        reasons.append("NEVER_REDISTRIBUTE")
    if c["file"]["sha256"] == "unknown" or c["file"]["hash_basis"] == "unknown":
        reasons.append("EXPECTED_HASH_ABSENT")
    deps = c["dependencies"]
    if deps["status"] != "complete" or deps["release"] != c["release"]["id"]:
        reasons.append("DEPENDENCIES_UNBOUND")
    scan = c["scan"]
    if (scan["status"] != "clean" or scan["sha256"] != c["file"]["sha256"]
            or not _digest(scan["evidence_sha256"]) or scan["scanned_on"] == "unknown"
            or scan["scanned_on"] < c["release"]["published_on"] or scan["scanned_on"] > c["discovery"]["checked_on"]):
        reasons.append("SCAN_UNQUALIFIED")
    return {"eligible": not reasons, "reasons": reasons}


def report(candidate, operation="acquire"):
    """Reject before reporting: errors contain fixed codes, never input values."""
    try:
        c = validate(candidate)
        assessment = assess(c, operation)
    except (CatalogError, TypeError, ValueError):
        return {"schema": REPORT_SCHEMA, "status": "EXCLUDE", "reasons": ["CANDIDATE_INVALID"]}
    route = c["source"]["retrieval"]["route"]
    supported = route in ROUTES and route != "manual"
    status = "ELIGIBLE" if assessment["eligible"] else "EXCLUDE"
    if (assessment["eligible"] and not supported) or assessment["reasons"] == ["RIGHTS_EVIDENCE_UNBOUND"]:
        status = "NEEDS_OWNER_ACTION"
    body = {"schema": REPORT_SCHEMA, "status": status, "candidate_sha256": digest(c),
            "identity_sha256": identity(c), "discovery": c["discovery"].copy(),
            "adapter_support": "supported" if supported else "unsupported",
            "rights": {name: c["rights"][name] for name in RIGHTS},
            "rights_basis": c["rights"]["basis"], "rights_verification_sha256": c["rights"]["verification_sha256"],
            "redistribution": "PROHIBITED", "operation": operation,
            "reasons": assessment["reasons"], "authority": "NONE",
            "handoff": {"page": c["source"]["page"], "file": c["file"]["name"],
                        "file_id": c["file"]["id"], "version": c["release"]["version"],
                        "expected_sha256": c["file"]["sha256"], "folder": "user-selected-downloads"}}
    body["sha256"] = digest(body)
    return body


def deduplicate(candidates):
    """Keep all observations. Conflicting evidence excludes the entire identity."""
    _need(type(candidates) is list and len(candidates) <= 5000, "CATALOG_SIZE_INVALID")
    groups = {}
    for c in candidates:
        key = identity(c)
        groups.setdefault(key, []).append(c)
    out = []
    for key, rows in sorted(groups.items()):
        # Mirror locations and retrieval adapters may differ; rights, dependencies
        # and scan claims may not silently override a less permissive observation.
        claims = {digest({k: c[k] for k in ("rights", "dependencies", "scan")}) for c in rows}
        reports = [report(c) for c in sorted(rows, key=digest)]
        conflict = len(claims) != 1
        if conflict:
            for observation in reports:
                observation["status"] = "EXCLUDE"
                observation["reasons"].append("MIRROR_EVIDENCE_CONFLICT")
                observation.pop("sha256", None)
                observation["sha256"] = digest(observation)
        out.append({"identity_sha256": key, "status": "EXCLUDE" if conflict else "DEDUPLICATED",
                    "reasons": ["MIRROR_EVIDENCE_CONFLICT"] if conflict else [],
                    "observations": reports})
    return out
