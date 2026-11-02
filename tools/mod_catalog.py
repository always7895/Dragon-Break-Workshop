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
OWNER_SCHEMA = "modops.source-candidate.v2"
OWNER_SOURCE_SCHEMA = "modops.owner-supplied-source.v1"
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


def validate_owner_source(value):
    """Closed claims only; filesystem consumers must revalidate every binding."""
    v = value
    _object(v, "schema handoff previous current local_candidate_id expectation file quarantine scan rights")
    _need(v["schema"] == OWNER_SOURCE_SCHEMA and len(canonical(v)) <= 65536, "OWNER_SOURCE_INVALID")
    for key in ("previous", "current"):
        _object(v[key], "run_id trial_id")
        _need(_match(v[key]["run_id"], r"run-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}", 128), "OWNER_RUN_INVALID")
        _need(_match(v[key]["trial_id"], r"[A-Za-z0-9][A-Za-z0-9 _.-]*", 128), "OWNER_TRIAL_INVALID")
    _need(all(v["previous"][k] != v["current"][k] for k in ("run_id", "trial_id")), "OWNER_RUN_REUSED")
    h = v["handoff"]
    _object(h, "run_id path sha256")
    _need(h["run_id"] == v["previous"]["run_id"] and _digest(h["sha256"])
          and h["path"] == "cache/handoffs/external-file-handoff-" + h["sha256"] + ".json", "OWNER_HANDOFF_INVALID")
    e = v["expectation"]
    _object(e, "request_sha256 variant_sha256 facts quarantine")
    _need(_digest(e["request_sha256"]) and _digest(e["variant_sha256"]), "OWNER_EXPECTATION_INVALID")
    for key in ("facts", "quarantine"):
        ref = e[key]
        _object(ref, "path sha256")
        _need(_digest(ref["sha256"]) and isinstance(ref["path"], str) and len(ref["path"]) <= 1024
              and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", p) and p not in (".", "..")
                      for p in ref["path"].split("/")), "OWNER_REFERENCE_INVALID")
    f = v["file"]
    _object(f, "id name expected_bytes observed_bytes expected expected_sha256 observed_sha256 observed_md5")
    _token(f["id"])
    _file(f["name"])
    _need(type(f["expected_bytes"]) is int and 1 <= f["expected_bytes"] <= 8192 << 20
          and type(f["observed_bytes"]) is int and f["observed_bytes"] == f["expected_bytes"],
          "OWNER_SIZE_INVALID")
    _need(_digest(f["expected_sha256"]) and f["expected_sha256"] == f["observed_sha256"]
          and _match(f["observed_md5"], r"[0-9a-f]{32}", 32), "OWNER_HASH_INVALID")
    _object(f["expected"], "type value")
    kind = f["expected"]["type"]
    _need(kind in ("SHA256", "PUBLISHER_DIGEST", "NEXUS_MD5")
          and f["expected"]["value"] == (f["observed_md5"] if kind == "NEXUS_MD5" else f["expected_sha256"]),
          "OWNER_IDENTITY_INVALID")
    _need(v["local_candidate_id"] == "owner." + f["observed_sha256"][:16], "OWNER_LOCAL_ID_INVALID")
    _object(v["quarantine"], "path sha256")
    _need(v["quarantine"] == {"path": "q/" + f["observed_sha256"] + "/" + f["name"],
                             "sha256": f["observed_sha256"]}, "OWNER_QUARANTINE_INVALID")
    _object(v["scan"], "status scanned_on evidence_sha256")
    _date(v["scan"]["scanned_on"])
    _need(v["scan"]["status"] == "PASS" and _digest(v["scan"]["evidence_sha256"]), "OWNER_SCAN_INVALID")
    _object(v["rights"], "retrieval install other")
    _need(v["rights"]["retrieval"] == v["rights"]["install"] == "allowed"
          and isinstance(v["rights"]["other"], str) and 1 <= len(v["rights"]["other"]) <= 256, "OWNER_RIGHTS_INVALID")
    return v


def validate(candidate):
    """Validate structure; unknown facts are representable but never eligible."""
    c = candidate
    owner = isinstance(c, dict) and c.get("schema") == OWNER_SCHEMA
    _object(c, "schema author source release file discovery dependencies scan rights" + (" owner_source" if owner else ""))
    _need(c["schema"] in (SCHEMA, OWNER_SCHEMA), "SCHEMA_INVALID")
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
    _object(f, "id name sha256 hash_basis" + (" size_bytes" if owner else ""))
    _token(f["id"])
    _file(f["name"])
    _need(f["sha256"] == "unknown" or _digest(f["sha256"]), "HASH_INVALID")
    _need(f["hash_basis"] in ("publisher-digest", "owner-verified", "unknown"), "HASH_INVALID")
    if owner:
        record = validate_owner_source(c["owner_source"])
        _need(type(f["size_bytes"]) is int and f["size_bytes"] == record["file"]["expected_bytes"]
              and f["sha256"] == record["file"]["expected_sha256"] and f["id"] == record["file"]["id"]
              and f["name"] == record["file"]["name"] and s["retrieval"] == {"route": "owner_supplied"},
              "OWNER_SOURCE_MISMATCH")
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
    return digest([c["author"], c["source"]["origin"], c["release"], c["file"]]
                  + ([c["owner_source"]] if c["schema"] == OWNER_SCHEMA else []))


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
            or scan["scanned_on"] < c["release"]["published_on"]
            or c["schema"] == SCHEMA and scan["scanned_on"] > c["discovery"]["checked_on"]):
        reasons.append("SCAN_UNQUALIFIED")
    if c["schema"] == OWNER_SCHEMA:
        owned_scan = c["owner_source"]["scan"]
        if (scan["evidence_sha256"] != owned_scan["evidence_sha256"]
                or scan["scanned_on"] != owned_scan["scanned_on"]):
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
    supported = route in ROUTES and route != "manual" or c["schema"] == OWNER_SCHEMA and route == "owner_supplied"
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


# S4 is a separate, pure proposal contract. It never converts intake eligibility
# into permission, and it never produces an installable/sealed plan.
SELECTION_SCHEMA = "modops.selection.v1"
POLICY_ORDER = ("quality", "stability", "compatibility", "performance", "maintenance",
                "patch_complexity", "zh_tw", "coherence")
PEAK_KINDS = ("partial_downloads", "quarantine", "extraction", "tool_install",
              "mo2_mods", "generated_outputs", "snapshots", "rollback")
SELECTION_RIGHTS = ("retrieve", "install", "modify", "translate", "patch",
                    "generate", "repack", "redistribute")


def _selection_number(value):
    return type(value) in (int, float) and 0 <= value <= 2**50


def _selection_resources(value, volumes):
    _object(value, "frame_ms ram_bytes vram_bytes pagefile_bytes volumes")
    _need(type(value["volumes"]) is dict, "RESOURCE_VOLUMES_SHAPE_INVALID")
    _need(all(_selection_number(value[k]) for k in
              ("frame_ms", "ram_bytes", "vram_bytes", "pagefile_bytes")), "RESOURCE_UNKNOWN")
    _need(set(value["volumes"]) == set(volumes),
          "VOLUME_COST_UNKNOWN")
    for costs in value["volumes"].values():
        _object(costs, " ".join(PEAK_KINDS))
        _need(all(type(n) is int and 0 <= n <= 2**50 for n in costs.values()),
              "PEAK_COST_UNKNOWN")


def _selection_inventory_shape(inventory):
    """Check containers before S1/S1b helpers call .get or index nested fields."""
    fields = {
        "objective": "status owner_pin_ms",
        "memory": "ram_bytes",
        "storage": "free_bytes_min",
        "primary_gpu": "name vram_bytes driver_version",
        "primary_display": "width height refresh_hz",
        "cpu": "name logical_cores",
        "fingerprint": "complete sha256",
        "tier": "value",
    }
    _need(type(inventory) is dict and set(fields) <= inventory.keys(), "INVENTORY_SHAPE_INVALID")
    for name, required in fields.items():
        value = inventory[name]
        _need(type(value) is dict and set(required.split()) <= value.keys(), "INVENTORY_SHAPE_INVALID")


def _selection_context(api, request):
    _object(request, "schema inventory supported matrix baseline variants categories pins search_limit")
    _need(request["schema"] == "modops.selection-request.v1", "SELECTION_SCHEMA_INVALID")
    inventory, supported, matrix = (request[k] for k in ("inventory", "supported", "matrix"))
    _selection_inventory_shape(inventory)
    hw = api.toolkit_sibling("hardware_inventory")
    _need(type(supported) is dict, "SUPPORTED_SHAPE_INVALID")
    _need(hw.valid_binding(supported), "MACHINE_NOT_QUALIFIED")
    binding = supported["binding"]
    try:
        hw.validate_matrix(matrix)
    except (ValueError, TypeError):
        raise CatalogError("MATRIX_SHAPE_INVALID") from None
    _need(hw.digest(matrix) == binding["matrix_sha256"], "MACHINE_BINDING_MISMATCH")
    qualified = hw.qualify(binding["runtime"], matrix)
    _need(qualified["status"] != "NOT_QUALIFIED", "RUNTIME_NOT_QUALIFIED")
    _need(supported["status"] == "QUALIFIED", "MACHINE_NOT_QUALIFIED")
    gpu, display, cpu = (inventory[k] for k in ("primary_gpu", "primary_display", "cpu"))
    fingerprint = api.machine_fingerprint({
        "gpu_name": gpu["name"], "gpu_vram_bytes": gpu["vram_bytes"], "gpu_driver_version": gpu["driver_version"],
        "ram_bytes": inventory["memory"]["ram_bytes"], "cpu_name": cpu["name"], "cpu_logical_cores": cpu["logical_cores"],
        "display_width": display["width"], "display_height": display["height"], "display_refresh_hz": display["refresh_hz"]})
    _need(fingerprint["complete"] and fingerprint == inventory["fingerprint"], "FINGERPRINT_MISMATCH")
    _need(hw.supported_inventory(inventory, binding["runtime"], matrix) == supported,
          "MACHINE_BINDING_MISMATCH")
    expected = api.default_objective(display["refresh_hz"], gpu["vram_bytes"], inventory["memory"]["ram_bytes"],
                                     inventory["storage"]["free_bytes_min"], inventory["tier"]["value"],
                                     inventory["objective"]["owner_pin_ms"])
    _need(expected["status"] == "DERIVED" and expected == inventory["objective"], "OBJECTIVE_MISMATCH")
    row = next(row for row in matrix["games"] if row["id"] == qualified["row"])
    baseline = request["baseline"]
    _object(baseline, "machine_sha256 runtime_row_sha256 evidence_sha256 status resources volumes pagefile")
    _need(type(baseline["volumes"]) is dict, "BASELINE_VOLUMES_SHAPE_INVALID")
    _need(baseline["status"] == "measured" and _digest(baseline["evidence_sha256"])
          and baseline["machine_sha256"] == fingerprint["sha256"]
          and baseline["runtime_row_sha256"] == digest(row), "BASELINE_UNBOUND")
    _need(1 <= len(baseline["volumes"]) <= 16, "VOLUMES_UNKNOWN")
    for volume, facts in baseline["volumes"].items():
        _need(_digest(volume), "VOLUME_ID_INVALID")
        _object(facts, "free_bytes evidence_sha256")
        _need(type(facts["free_bytes"]) is int and 0 <= facts["free_bytes"] <= 2**50
              and _digest(facts["evidence_sha256"]), "VOLUME_FREE_UNKNOWN")
    page = baseline["pagefile"]
    _object(page, "configuration_sha256 available_bytes evidence_sha256")
    _need(page["configuration_sha256"] == digest(binding["runtime"]["pagefile"])
          and type(page["available_bytes"]) is int and 0 <= page["available_bytes"] <= 2**50
          and _digest(page["evidence_sha256"]), "PAGEFILE_UNKNOWN")
    _selection_resources(baseline["resources"], baseline["volumes"])
    categories, pins = request["categories"], request["pins"]
    _need(type(categories) is list and 1 <= len(categories) <= 32
          and all(_match(c, r"[a-z0-9][a-z0-9._-]*", 64) for c in categories)
          and len(set(categories)) == len(categories), "CATEGORIES_INVALID")
    _need(type(pins) is dict, "SHAPE_INVALID")
    _need(set(pins) <= set(categories)
          and all(_digest(v) for v in pins.values()), "PINS_INVALID")
    _need(type(request["search_limit"]) is int and 1 <= request["search_limit"] <= 100000,
          "SEARCH_LIMIT_INVALID")
    _need(type(request["variants"]) is list and len(request["variants"]) <= 5000, "VARIANTS_INVALID")
    return row, baseline, expected


def _selection_variant(value, row, baseline):
    _object(value, "source category family options compatibility rights operations safety ranking costs dependencies conflicts sha256")
    body = {k: v for k, v in value.items() if k != "sha256"}
    _need(_digest(value["sha256"]) and digest(body) == value["sha256"], "VARIANT_HASH_MISMATCH")
    source = validate(value["source"])
    _need(report(source)["status"] == "ELIGIBLE", "SOURCE_NOT_ELIGIBLE")
    for key in ("category", "family"):
        _need(_match(value[key], r"[a-z0-9][a-z0-9._-]*", 64), "VARIANT_ID_INVALID")
    options = value["options"]
    _object(options, "texture language animation physics configuration_sha256 content_sha256")
    _need(type(options["texture"]) is int and options["texture"] in (0, 1024, 2048, 4096, 8192)
          and all(_match(options[k], r"[a-z0-9][a-z0-9._-]*", 64) for k in ("language", "animation", "physics"))
          and all(_digest(options[k]) for k in ("configuration_sha256", "content_sha256")), "OPTIONS_UNKNOWN")
    compat = value["compatibility"]
    _object(compat, "status basis runtime_row_sha256 evidence_sha256 native_mappings")
    _need(compat["status"] == "qualified" and compat["basis"] in ("publisher", "measured")
          and compat["runtime_row_sha256"] == digest(row) and _digest(compat["evidence_sha256"]),
          "COMPATIBILITY_UNKNOWN")
    _need(type(compat["native_mappings"]) is list and len(compat["native_mappings"]) <= 256,
          "NATIVE_MAPPING_UNKNOWN")
    mappings = [row["skse"], row["crash_logger"], *(row["required_plugin_abis"] or [])]
    _need(all(_digest(h) and h in {digest(m) for m in mappings if m is not None}
              for h in compat["native_mappings"]), "NATIVE_MAPPING_UNQUALIFIED")
    rights = value["rights"]
    _object(rights, "source_sha256 evidence decisions")
    _object(rights["decisions"], " ".join(SELECTION_RIGHTS))
    _evidence(rights["evidence"])
    publishers = {_publisher(source["source"]["origin"]), _publisher(source["author"]["page"])} - {None}
    _need(rights["source_sha256"] == digest(source)
          and _rights_evidence_bound(rights["evidence"]["url"], source["source"]["origin"], publishers),
          "OPERATION_RIGHTS_UNBOUND")
    operations = value["operations"]
    _need(type(operations) is list and set(operations) <= set(SELECTION_RIGHTS)
          and {"retrieve", "install"} <= set(operations) and len(set(operations)) == len(operations)
          and "redistribute" not in operations
          and all(v in STATES for v in rights["decisions"].values())
          and all(rights["decisions"][op] == "allowed" for op in operations), "OPERATION_RIGHT_NOT_ALLOWED")
    for op in ("modify", "translate"):
        _need(op not in operations or source["rights"][op] == "allowed", "SOURCE_OPERATION_NOT_ALLOWED")
    safety = value["safety"]
    _object(safety, "status evidence_sha256 cost")
    _need(safety["status"] == "qualified" and _digest(safety["evidence_sha256"])
          and safety["cost"] == "free", "INSTALLATION_UNSAFE")
    ranking = value["ranking"]
    _object(ranking, "scores reviewed_on evidence_sha256")
    _object(ranking["scores"], " ".join(POLICY_ORDER))
    _date(ranking["reviewed_on"])
    _need(_digest(ranking["evidence_sha256"])
          and all(type(n) is int and 0 <= n <= 100 for n in ranking["scores"].values()), "RANKING_UNKNOWN")
    costs = value["costs"]
    _need(type(costs) is list and 1 <= len(costs) <= 64, "COST_UNKNOWN")
    seen, matching = set(), []
    for cost in costs:
        _object(cost, "machine_sha256 runtime_row_sha256 options_sha256 baseline_sha256 evidence_sha256 status resources")
        _need(_digest(cost["machine_sha256"]) and cost["machine_sha256"] not in seen, "COST_IDENTITY_INVALID")
        seen.add(cost["machine_sha256"])
        if cost["machine_sha256"] == baseline["machine_sha256"]:
            matching.append(cost)
    _need(len(matching) == 1, "COST_UNKNOWN")
    cost = matching[0]
    _need(cost["status"] == "measured" and _digest(cost["evidence_sha256"])
          and cost["runtime_row_sha256"] == digest(row) and cost["options_sha256"] == digest(options)
          and cost["baseline_sha256"] == digest(baseline), "COST_UNBOUND")
    _selection_resources(cost["resources"], baseline["volumes"])
    deps = value["dependencies"]
    _need(type(deps) is list and len(deps) <= 256, "DEPENDENCY_UNKNOWN")
    for dep in deps:
        _object(dep, "requirement variant_sha256")
        _need(_digest(dep["variant_sha256"]) and dep["requirement"] in source["dependencies"]["requirements"],
              "DEPENDENCY_UNBOUND")
    _need(sorted((canonical(d["requirement"]) for d in deps)) ==
          sorted(canonical(d) for d in source["dependencies"]["requirements"]), "DEPENDENCY_UNMATCHED")
    conflicts = value["conflicts"]
    _need(type(conflicts) is list and len(conflicts) <= 5000
          and all(_digest(h) for h in conflicts), "CONFLICTS_UNKNOWN")
    return cost["resources"]


def _selection_projection(baseline, selected, costs):
    total = {k: baseline["resources"][k] for k in ("frame_ms", "ram_bytes", "vram_bytes", "pagefile_bytes")}
    volumes = {v: dict(c) for v, c in baseline["resources"]["volumes"].items()}
    for key in sorted(selected):
        for name in total:
            total[name] += costs[key][name]
        for volume in volumes:
            for kind in PEAK_KINDS:
                volumes[volume][kind] += costs[key]["volumes"][volume][kind]
    total["volumes"] = {v: {"components": c, "peak_bytes": sum(c.values())} for v, c in sorted(volumes.items())}
    return total


def _selection_fits(projection, baseline, objective):
    return (projection["frame_ms"] <= objective["effective_budget_ms"]
            and projection["ram_bytes"] <= objective["limits"]["ram_mib"] * 2**20
            and projection["vram_bytes"] <= objective["limits"]["vram_mib"] * 2**20
            and projection["pagefile_bytes"] <= baseline["pagefile"]["available_bytes"]
            and all(p["peak_bytes"] <= baseline["volumes"][v]["free_bytes"]
                    for v, p in projection["volumes"].items()))


def _selection_closure(key, variants, cache, visiting):
    """Memoize shared subgraphs; a diamond must not cause exponential traversal."""
    _need(key not in visiting, "DEPENDENCY_CYCLE")
    if key in cache:
        return cache[key]
    chosen = {key}
    for dep in variants[key]["dependencies"]:
        target = variants.get(dep["variant_sha256"])
        requirement = dep["requirement"]
        _need(target is not None and target["source"]["file"]["id"] == requirement["id"]
              and target["source"]["release"]["id"] == requirement["release"]
              and target["source"]["release"]["version"] == requirement["version"], "DEPENDENCY_UNMATCHED")
        chosen.update(_selection_closure(dep["variant_sha256"], variants, cache, visiting | {key}))
    cache[key] = chosen
    return chosen


def select(api, request):
    """Deterministic bounded search over explicit, evidence-bound S3 variants.

    Scores sum across the required categories in policy order, never weighted by
    popularity. Costs are conservative additive peaks above a measured baseline.
    All evidence is a retained claim, not runtime acceptance or verified rights.
    """
    result = {"schema": SELECTION_SCHEMA, "status": "UNKNOWN", "reasons": [], "selected": [],
              "excluded": [], "alternatives": [], "projection": None, "authority": "NONE",
              "runtime_accepted": False, "tool_manifests_bound": False}
    try:
        row, baseline, objective = _selection_context(api, request)
        variants, costs, rejected, sources = {}, {}, {}, []
        for value in request["variants"]:
            key = digest(value)
            try:
                sources.append(validate(value["source"]))
            except (CatalogError, ValueError, TypeError, KeyError):
                pass
            try:
                resources = _selection_variant(value, row, baseline)
                key = value["sha256"]
                variants[key], costs[key] = value, resources
            except CatalogError as exc:
                if str(exc) in {"SHAPE_INVALID", "RESOURCE_VOLUMES_SHAPE_INVALID"}:
                    raise
                # Source handoffs are exclusions, not implicit adapter admission.
                rejected[key] = "SOURCE_NOT_ELIGIBLE" if str(exc) == "SOURCE_NOT_ELIGIBLE" else "VARIANT_INELIGIBLE"
        groups = deduplicate(sources)
        bad_sources = {g["identity_sha256"] for g in groups if g["status"] == "EXCLUDE"}
        for key, value in list(variants.items()):
            if identity(value["source"]) in bad_sources:
                rejected[key] = "MIRROR_EVIDENCE_CONFLICT"
                del variants[key]
        # A dependency must match the exact S3 file/release/version and explicit
        # variant, not another release with the same label. Cycles exclude callers.
        closures, cache = {}, {}
        for key in sorted(variants):
            try:
                closures[key] = _selection_closure(key, variants, cache, set())
            except CatalogError:
                rejected[key] = "DEPENDENCY_CYCLE_OR_UNMATCHED"
        eligible = set(variants) - set(rejected)
        categories = sorted(request["categories"])
        _need(all(pin in eligible and variants[pin]["category"] == category
                  and _selection_fits(_selection_projection(baseline, closures[pin], costs), baseline, objective)
                  for category, pin in request["pins"].items()), "PIN_INELIGIBLE")
        options = [[request["pins"][c]] if c in request["pins"] else
                   sorted(k for k in eligible if variants[k]["category"] == c) for c in categories]
        result["excluded"] = [{"sha256": k, "reason": v} for k, v in sorted(rejected.items())]
        result["binding"] = {"supported_sha256": request["supported"]["binding_sha256"],
                             "runtime_row_sha256": digest(row), "baseline_sha256": digest(baseline),
                             "objective_sha256": objective["objective_sha256"],
                             "variants_sha256": digest(sorted(digest(v) for v in request["variants"])),
                             "categories": categories, "pins": request["pins"], "search_limit": request["search_limit"]}
        best, best_score, ties, attempts = None, None, set(), 0
        def search(index, chosen):
            nonlocal best, best_score, ties, attempts
            attempts += 1
            _need(attempts <= request["search_limit"], "SEARCH_LIMIT_EXCEEDED")
            if index < len(categories):
                for key in options[index]:
                    expanded = chosen | closures[key]
                    values = [variants[k] for k in expanded]
                    if (len({v["family"] for v in values}) != len(values)
                            or len({v["category"] for v in values}) != len(values)
                            or any(set(v["conflicts"]) & expanded for v in values)):
                        continue
                    if not _selection_fits(_selection_projection(baseline, expanded, costs), baseline, objective):
                        continue
                    search(index + 1, expanded)
                return
            if any(variants[k]["category"] not in categories for k in chosen):
                return
            score = tuple(sum(variants[k]["ranking"]["scores"][name] for k in chosen) for name in POLICY_ORDER)
            frozen = tuple(sorted(chosen))
            if best_score is None or score > best_score:
                best, best_score, ties = frozen, score, set()
            elif score == best_score and frozen != best:
                ties.update(set(frozen) ^ set(best))
        search(0, set())
        _need(best is not None, "NO_FEASIBLE_SELECTION")
        if ties:
            result["excluded"].extend({"sha256": k, "reason": "EXACT_TIE_REQUIRES_PIN"} for k in sorted(ties))
        _need(not ties, "EXACT_TIE_REQUIRES_PIN")
        result["selected"] = list(best)
        result["projection"] = _selection_projection(baseline, best, costs)
        result["alternatives"] = [{"sha256": k, "scores": variants[k]["ranking"]["scores"],
                                   "resources": costs[k], "reason": "NOT_IN_HIGHEST_FEASIBLE_SET"}
                                  for k in sorted(eligible - set(best))]
        result["status"] = "SELECTED_UNSEALED"
    except CatalogError as exc:
        if str(exc) in {"SHAPE_INVALID", "INVENTORY_SHAPE_INVALID", "SELECTION_SCHEMA_INVALID",
                        "SUPPORTED_SHAPE_INVALID", "MATRIX_SHAPE_INVALID",
                        "BASELINE_VOLUMES_SHAPE_INVALID", "RESOURCE_VOLUMES_SHAPE_INVALID",
                        "CATEGORIES_INVALID", "SEARCH_LIMIT_INVALID", "VARIANTS_INVALID", "VOLUME_ID_INVALID"}:
            raise
        result["reasons"] = [str(exc)]
        result["status"] = "NOT_QUALIFIED" if str(exc) == "RUNTIME_NOT_QUALIFIED" else "UNKNOWN"
    except (KeyError, TypeError, ValueError, RecursionError, api.ModopsError):
        raise CatalogError("SELECTION_INPUT_INVALID") from None
    result["sha256"] = digest(result)
    return result
