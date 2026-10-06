"""Original managed-host contracts. No builder, downloader or approval option.

The registry is deliberately EMPTY. Source design is not an admitted deployment.
All schemas are distinct from desktop preparation/execution/package schemas.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import time
from types import MappingProxyType
import xml.etree.ElementTree as ET

RECIPE = "pandora-4.4.0-beta-modops-host-v1"
CONTEXT = "modops.generation-host-context.v1"
EXECUTION = "modops.generation-host-execution.v1"
PACKAGE = "modops.native-host-generation-artifact.v1"
MANIFEST = "modops.engine-host-admission.v1"
REQUEST = "modops.engine-host-request.v1"
OUTCOME = "modops.engine-host-outcome.v1"
NATIVE_REQUEST = "modops.generation-host-native-request.v1"
STATE = "HOST_SEQUENCE_COMPLETE_OUTPUT_UNQUALIFIED"
ENGINE_COMMIT = "8a5a2018188f1b2776ba5434dfe9bc50e1f51d6a"
API_COMMIT = "09fb502677e35daba2faaa86959c5c801d1e7184"
SOURCES = ("tools/generation_host.py", "tools/GenerationHost/GenerationHost.csproj", "tools/GenerationHost/Program.cs",
           "tools/GenerationHost/Protocol.cs", "tools/GenerationHost/EngineSession.cs", "tools/GenerationHost/OwnedPaths.cs")
# Later population is a separate exact-byte supply-chain/loader/code review.
# No runtime configuration, manifest flag, environment variable or old admission
# can add an entry. Values are reserved for exact immutable qualification facts.
REGISTERED_ADMISSIONS = MappingProxyType({})
FILE_MAX = 1 << 30
TOTAL_MAX = 2 << 30
ENTRIES_MAX = 4096
REQUEST_MAX = 8 << 20
EVIDENCE_MAX = 10 << 20
HEX = re.compile(r"[0-9a-f]{64}")
HOST_PATH_KEYS = ("engine_host_root", "engine_host_admission")
GROUPS = (("asset-nemesis", "app/Nemesis_Engine/mod"), ("asset-pandora", "app/Pandora_Engine/mod"),
          ("data-nemesis", "game/Data/Nemesis_Engine/mod"), ("data-pandora", "game/Data/Pandora_Engine/mod"))
OUTCOME_FILES = {"stages.jsonl", "diagnostics.bin", "outcome.json"}
RETAINED_FILES = OUTCOME_FILES | {"outcome.partial"}
GAPS = ["ORIGINAL_HOST_NOT_OFFICIAL_DESKTOP_COMPLETION", "LOWER_LEVEL_PARTIAL_SKIPS_NOT_EXCLUDED",
        "SOURCE_BUILD_RUNTIME_LOADER_AND_RIGHTS_REQUIRE_SEPARATE_QUALIFICATION"]


def fail(api, code, text, status="FAIL"):
    raise api.ModopsError("GENERATION_HOST_" + code, text, status)


def paired(api, args):
    values = [getattr(args, key, None) for key in HOST_PATH_KEYS]
    supplied = [value is not None for value in values]
    if supplied[0] != supplied[1]:
        fail(api, "PAIR", "--engine-host-root and --engine-host-admission must be supplied together")
    if not supplied[0]:
        return False
    if any(not isinstance(value, str) or not value for value in values):
        fail(api, "PAIR", "supplied host inputs must be nonempty strings")
    return True


def guard_paths(api, args):
    if not paired(api, args):
        return []
    paths = [Path(getattr(args, key)) for key in HOST_PATH_KEYS]
    api.ni_named_roots([(key, str(path)) for key, path in zip(HOST_PATH_KEYS, paths)])
    if any(not path.is_absolute() for path in paths):
        fail(api, "PATH", "host inputs must be explicit absolute canonical local paths")
    protected = [path for _, path in api.audit_protected_roots(Path(args.target_mo2), [8 << 20])]
    protected += [Path(args.target_mo2), Path(args.materialized_root), api.pandora_root(args.pandora_root)]
    protected += [Path(getattr(args, key)) for key in ("gen_root", "execution_root", "package_root", "formal_baseline", "receipt",
                                                      "plan", "candidates", "admission", "execution_review", "report") if getattr(args, key, None)]
    for path in paths:
        api.tm_plain_chain(path.parent)
        for root in protected:
            if api.tm_contains(root, path) or api.tm_contains(path, root):
                fail(api, "OVERLAP", "host input overlaps an output, source, protected root or report")
    if api.tm_contains(paths[0], paths[1]) or api.tm_contains(paths[1], paths[0]):
        fail(api, "OVERLAP", "admission document must be separate from the immutable deployment tree")
    return paths


def decode(api, raw):
    return api.toolkit_sibling("generation_execution").decode_transport(api, raw, object_only=False)


def source_bytes(api, budget):
    toolkit = Path(api.__file__).resolve().parent.parent
    result = {}
    for rel in SOURCES:
        raw, _ = api.tm_plain_file(toolkit / rel, REQUEST_MAX, "host contract producer", budget)
        result[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return result


def select(api, args, reader=None):
    if not paired(api, args):
        return None
    root, path = guard_paths(api, args)
    budget = getattr(args, "audit_hash_budget", None)
    if budget is None:
        budget = [args.max_hash_mib << 20]
        args.audit_hash_budget = budget
    raw = reader.read(path) if reader is not None else api.tm_plain_file(path, 2 << 20, "host admission", budget)[0]
    sha = hashlib.sha256(raw).hexdigest()
    if sha not in REGISTERED_ADMISSIONS:
        fail(api, "UNAVAILABLE", "original host admission is unregistered/unavailable; no build, clone, intent or native launch is authorized", "NEEDS_HUMAN")
    doc = decode(api, raw)
    keys = {"schema", "recipe", "engine_commit", "api_commit", "entry", "managed_entry", "inventory", "build", "runtime", "loader", "producer", "sources"}
    if not isinstance(doc, dict) or set(doc) != keys or doc["schema"] != MANIFEST or doc["recipe"] != RECIPE:
        fail(api, "MANIFEST", "host admission has a different exact schema or recipe")
    if (doc["engine_commit"] != ENGINE_COMMIT or doc["api_commit"] != API_COMMIT
            or doc["entry"] != "Modops.GenerationHost.exe" or doc["managed_entry"] != "Modops.GenerationHost.dll"
            or doc["runtime"] != {"tfm": "net10.0", "rid": "win-x64", "deployment": "self-contained-non-single-file"}):
        fail(api, "IDENTITY", "host is not the distinct original pinned-v4 source-build deployment")
    build_keys = {"source_sha256", "sdk_sha256", "package_lock_sha256", "runtime_pack_sha256", "recipe_sha256"}
    if (not isinstance(doc["build"], dict) or set(doc["build"]) != build_keys
            or any(not isinstance(v, str) or not HEX.fullmatch(v) for v in doc["build"].values())
            or not isinstance(doc["producer"], dict) or set(doc["producer"]) != {"host", "engine", "api"}
            or any(not isinstance(v, str) or not 1 <= len(v.encode("utf-8")) <= 4096 for v in doc["producer"].values())):
        fail(api, "PROVENANCE", "exact build and separate host/engine/API identities are required")
    inv = doc["inventory"]
    if not isinstance(inv, dict) or not 1 <= len(inv) <= ENTRIES_MAX:
        fail(api, "INVENTORY", "finite host deployment inventory required")
    total, seen = 0, set()
    for rel, pair in inv.items():
        api.ni_member(rel, "host deployment")
        if (rel.casefold() in seen or not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int
                or not 0 < pair[0] <= FILE_MAX or not isinstance(pair[1], str) or not HEX.fullmatch(pair[1])):
            fail(api, "INVENTORY", "host deployment has ambiguous paths or invalid file bounds")
        seen.add(rel.casefold())
        total += pair[0]
    required = {doc["entry"], doc["managed_entry"], "Modops.GenerationHost.runtimeconfig.json", "Modops.GenerationHost.deps.json",
                "hostfxr.dll", "hostpolicy.dll", "coreclr.dll", "System.Private.CoreLib.dll"}
    loader = doc["loader"]
    if (total > TOTAL_MAX or not required <= set(inv) or not isinstance(loader, dict)
            or set(loader) != {"members", "windows_system_boundary", "qualification_sha256"}
            or loader["members"] != sorted(inv) or loader["windows_system_boundary"] != "qualified-windows-system32-only"
            or not isinstance(loader["qualification_sha256"], str) or not HEX.fullmatch(loader["qualification_sha256"])):
        fail(api, "LOADER", "complete pre-entry/managed/native resolution closure has not been qualified")
    sources = source_bytes(api, budget)
    # The registry-containing coordinator is bound in preparation/reviews, not
    # recursively embedded in the manifest whose digest the registry stores.
    if not api.tm_strict_equal(doc["sources"], {rel: row for rel, row in sources.items() if rel != "tools/generation_host.py"}):
        fail(api, "SOURCES", "admitted deployment was built for different original host source bytes")
    host = {"root": str(root), "admission": str(path), "sha256": sha, "manifest": doc, "sources": sources,
            "_raw": raw, "_budget": budget, "bytes": total}
    recheck(api, host)
    return host


def recheck(api, host):
    if host is None:
        return
    if host["sha256"] not in REGISTERED_ADMISSIONS:
        fail(api, "UNAVAILABLE", "original host admission is no longer registered", "NEEDS_HUMAN")
    raw, _ = api.tm_plain_file(Path(host["admission"]), 2 << 20, "host admission recheck", host["_budget"])
    if raw != host["_raw"] or source_bytes(api, host["_budget"]) != host["sources"]:
        fail(api, "DRIFT", "host admission or producer source changed")
    api.tm_plain_chain(Path(host["root"]))
    api.tm_verify_tree(Path(host["root"]), host["manifest"]["inventory"], host["_budget"],
                       max_entries=ENTRIES_MAX * 8, deadline=time.monotonic() + api.GX_VERIFY_DEADLINE_S)


def reference(api, host):
    doc = host["manifest"]
    return {"recipe": RECIPE, "root": host["root"], "admission": host["admission"], "admission_sha256": host["sha256"],
            "inventory_sha256": api.tm_inventory_sha(doc["inventory"]), "entry": doc["entry"], "managed_entry": doc["managed_entry"],
            "build": doc["build"], "runtime": doc["runtime"], "loader": doc["loader"], "producer": doc["producer"], "sources": host["sources"],
            "deployment_staging": "FRESH_EXECUTION_ONLY"}


def recipe_doc(api, asset_doc, host):
    return {"schema": "modops.generation-host-recipe.v1", "id": RECIPE, "asset_recipe": asset_doc,
            "host": reference(api, host), "argv": argv_contract(api), "environment": env_contract(api),
            "selection": "builtin-then-data-canonical-order-all-active", "outcome": OUTCOME,
            "deployment_staging": "FRESH_EXECUTION_ONLY"}


def argv_contract(api):
    tokens = ["{run}/host/Modops.GenerationHost.exe", "--request", "{attempt}/engine-request.json", "--sha256", "{request_sha256}"]
    return {"kind": "SNAPSHOT_NOT_EXECUTED", "tokens": tokens, "sha256": api.tm_inventory_sha(tokens)}


def env_contract(api):
    doc = {"kind": "SNAPSHOT_NOT_APPLIED", "system_keys": ["SystemRoot", "windir", "SystemDrive", "OS", "PROCESSOR_ARCHITECTURE", "PATH"],
           "path_value": "<WindowsSystemDirectory>;<WindowsDirectory>", "run_owned": dict(sorted(api.GX_ENV_RUN.items())),
           "constants": {"DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_MULTILEVEL_LOOKUP": "0",
                         "DOTNET_ROLL_FORWARD": "Disable", "DOTNET_EnableDiagnostics": "0"}, "other_keys": "DROPPED"}
    return doc | {"sha256": api.tm_inventory_sha(doc)}


def execution_paths(paths):
    return {**paths, "host_deployment": paths["run"] / "host", "outcome": paths["attempt"] / "engine-outcome",
            "engine_request": paths["attempt"] / "engine-request.json"}


def stage(api, host, paths, ledger, pins, deadline, copy_budget, min_free):
    recheck(api, host)
    root = paths["host_deployment"]
    api.gx_mkdir_owned(root, pins, ledger)
    inv = host["manifest"]["inventory"]
    for rel in sorted(api.tm_output_dirs(inv), key=lambda s: (s.count("/"), s)):
        api.gx_mkdir_owned(root.joinpath(*rel.split("/")), pins, ledger)
    for rel, (size, sha) in sorted(inv.items()):
        api.gx_copy_bounded(Path(host["root"]).joinpath(*rel.split("/")), root.joinpath(*rel.split("/")), size, sha,
                            host["_budget"], copy_budget, ledger, pins, deadline, min_free)
    api.tm_verify_tree(root, inv, host["_budget"], max_entries=ENTRIES_MAX * 8, deadline=deadline)
    api.gx_mkdir_owned(paths["outcome"], pins, ledger)


def catalogue(api, cin, paths, budget, deadline):
    result = []
    for group, prefix in GROUPS:
        inventory = cin["recipe"]["inventory_map"] if group.startswith("asset") else cin["source"]["inventory"]
        base = "app/" if group.startswith("asset") else "game/Data/"
        kind = "Nemesis" if group.endswith("nemesis") else "Pandora"
        suffix = "/info.ini" if kind == "Nemesis" else "/info.xml"
        local = prefix[len(base):] + "/"
        for rel, pair in sorted(inventory.items()):
            if not rel.casefold().startswith(local.casefold()) or not rel.casefold().endswith(suffix) or len(rel.split("/")) != 4:
                continue
            if not rel.startswith(local) or not rel.endswith(suffix):
                fail(api, "CATALOGUE_SPELLING", "host metadata roots must have the exact canonical spelling; nothing is silently skipped")
            api.tm_deadline_check(deadline)
            metadata = base + rel
            path = paths["run"].joinpath(*metadata.split("/"))
            raw = api.gx_info_bytes(path, pair[0], pair[1], budget)
            if kind == "Nemesis":
                props = api.gx_ini_parse(raw)
                if not {"name", "author", "site"} <= set(props):
                    fail(api, "CATALOGUE", "metadata lacks the exact Nemesis identity fields")
                code, name = rel.split("/")[2], props["name"]
            else:
                code = api.gx_pandora_xml_code(raw)
                name = ET.fromstring(raw).findtext("name")
            api.gx_code_ascii(code, "host catalogue code")
            if not isinstance(name, str) or not 1 <= len(name) <= api.GX_NAME_MAX or re.search(r"[\x00-\x1f\x7f]", name):
                fail(api, "CATALOGUE", "metadata display name is missing, unbounded or unsupported")
            result.append({"group": group, "folder": metadata.rsplit("/", 1)[0], "metadata": metadata,
                           "bytes": pair[0], "sha256": pair[1], "code": code, "name": name, "format": kind,
                           "active": True, "priority": len(result)})
    if (len(result) != len(cin["builtin"]) + len(cin["plan"]["info"])
            or not 1 <= len(result) <= api.GX_EXPECTED_MAX + api.GX_BUILTIN_FILES_MAX
            or len({r["code"].lower() for r in result}) != len(result)):
        fail(api, "CATALOGUE", "catalogue is empty, oversized or contains duplicate code identities")
    return result


def request(api, cin, paths, nonce, budget, deadline):
    rows = catalogue(api, cin, paths, budget, deadline)
    text = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    roots = {}
    for group, prefix in GROUPS:
        base = "app/" if group.startswith("asset") else "game/Data/"
        dirs = cin["recipe"]["dirs"] if group.startswith("asset") else cin["plan"]["dirs"]
        roots[group] = prefix[len(base):] in dirs
    doc = {"schema": REQUEST, "nonce": nonce, "gid": cin["gid"], "admission_sha256": cin["host"]["sha256"],
           "catalogue_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "catalogue_json": text, "provider_roots": roots,
           "run_root": str(paths["run"]), "outcome_root": str(paths["outcome"]), "producer": cin["host"]["manifest"]["producer"]}
    if len(api.plan_json_bytes(doc)) > REQUEST_MAX:
        fail(api, "REQUEST_LIMIT", "bound host request exceeds its separate limit")
    return doc


def native_request(api, host, paths, engine_binding, timeout):
    return {"schema": NATIVE_REQUEST, "recipe": RECIPE, "run_root": str(paths["run"]),
            "timeout_seconds": timeout, "max_output_bytes": 1 << 20,
            "engine_request": {"path": str(paths["engine_request"]), "bytes": engine_binding["bytes"], "sha256": engine_binding["sha256"]},
            "admission": {"path": host["admission"], "bytes": len(host["_raw"]), "sha256": host["sha256"]}}


def validate_native_request(api, doc, run, host, timeout):
    keys = {"schema", "recipe", "run_root", "timeout_seconds", "max_output_bytes", "engine_request", "admission"}
    if (not isinstance(doc, dict) or set(doc) != keys or doc["schema"] != NATIVE_REQUEST or doc["recipe"] != RECIPE
            or doc["run_root"] != str(run) or type(doc["timeout_seconds"]) is not int or doc["timeout_seconds"] != timeout
            or type(doc["max_output_bytes"]) is not int or doc["max_output_bytes"] != 1 << 20
            or not api.tm_strict_equal(doc["admission"], {"path": host["admission"], "bytes": len(host["_raw"]), "sha256": host["sha256"]})):
        fail(api, "NATIVE_REQUEST", "native transport request does not bind the distinct host admission")
    row = doc["engine_request"]
    if (not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}
            or row["path"] != str(Path(run).parent / "engine-request.json") or type(row["bytes"]) is not int
            or not 2 <= row["bytes"] <= REQUEST_MAX or not isinstance(row["sha256"], str) or not HEX.fullmatch(row["sha256"])):
        fail(api, "NATIVE_REQUEST", "engine request path/size/digest is not exact")


def validate_engine_request(api, cin, paths, doc, raw, budget, deadline):
    if not isinstance(doc, dict) or not isinstance(doc.get("nonce"), str) or not re.fullmatch(r"[0-9a-f]{32}", doc["nonce"]):
        fail(api, "REQUEST", "host request nonce is missing or malformed")
    expected = request(api, cin, paths, doc["nonce"], budget, deadline)
    if doc != expected or api.plan_json_bytes(expected) != raw:
        fail(api, "REQUEST", "host request differs from the freshly rederived catalogue, paths or producer")


def staged_members(api, host, paths):
    root = paths["host_deployment"]
    files = {root.joinpath(*rel.split("/")) for rel in host["manifest"]["inventory"]}
    dirs = {root, paths["outcome"]} | {root.joinpath(*rel.split("/")) for rel in api.tm_output_dirs(host["manifest"]["inventory"])}
    return files, dirs


def verify_staged(api, host, paths, ledger, deadline):
    inv = host["manifest"]["inventory"]
    proof = api.tm_verify_tree(paths["host_deployment"], inv, host["_budget"], max_entries=ENTRIES_MAX * 8, deadline=deadline)
    for rel, identity in proof["identities"].items():
        if tuple(identity) != tuple(ledger[str(paths["host_deployment"].joinpath(*rel.split("/")))]):
            fail(api, "STAGED_IDENTITY", "staged producer identity changed", "ROLLBACK_FAILED")
    for path in (paths["host_deployment"], paths["outcome"]):
        if api.gx_plain_entry(path, "dir") != tuple(ledger[str(path)]):
            fail(api, "STAGED_IDENTITY", "staged producer/evidence root identity changed", "ROLLBACK_FAILED")


def retain_outcome(api, paths, budget, deadline):
    """Keep native-authored bytes in place before any terminal parsing/assertion."""
    names = api.tm_list_names(paths["outcome"], len(RETAINED_FILES) + 1)
    if not set(names) <= RETAINED_FILES:
        fail(api, "EVIDENCE_MEMBERS", "unexpected host evidence retained", "ROLLBACK_FAILED")
    result = {}
    for name in sorted(names):
        api.tm_deadline_check(deadline)
        cap = REQUEST_MAX if name.startswith("outcome.") else (1 << 20)
        raw, _ = api.tm_plain_file(paths["outcome"] / name, cap, "raw retained host outcome", budget)
        result[name] = [len(raw), hashlib.sha256(raw).hexdigest()]
    return result


def complete(api, cin, paths, request_doc, request_sha, evidence, outer, transport, protection_ok, budget, deadline):
    """ONE mandatory predicate for fresh commit, completed inspection and packages.

    Evidence bytes and independent cleanup/protection must exist first. No log,
    exit code, nonce, host module report or caller PASS label replaces these facts.
    """
    if protection_ok is not True or not isinstance(evidence, dict) or set(evidence) != OUTCOME_FILES:
        fail(api, "INCOMPLETE", "host outcome/protection evidence is missing or partial", "ROLLBACK_FAILED")
    if (outer.get("reason") != "HOST_COMPLETE" or type(outer.get("exit_code")) is not int or outer["exit_code"] != 0
            or any(outer.get(k) is not True for k in ("natural_tree_exit", "process_tree_clean", "stdout_complete", "stderr_complete"))):
        fail(api, "TRANSPORT", "independent natural exit and cleanup are unproven", "ROLLBACK_FAILED")
    # Transport is separately validated by generation_output.transport_complete.
    if not isinstance(transport, dict) or transport.get("state") != "TRANSPORT_COMPLETE_UNVERIFIED":
        fail(api, "TRANSPORT", "strict inner transport was not completed", "ROLLBACK_FAILED")
    raws = {}
    for name, pair in evidence.items():
        api.tm_deadline_check(deadline)
        cap = REQUEST_MAX if name == "outcome.json" else (1 << 20)
        if (not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int or not 0 <= pair[0] <= cap
                or not isinstance(pair[1], str) or not HEX.fullmatch(pair[1])):
            fail(api, "EVIDENCE_TYPE", "host evidence sizes/digests have invalid types or bounds", "ROLLBACK_FAILED")
        raw, _ = api.tm_plain_file(paths["outcome"] / name, pair[0], "host outcome predicate", budget)
        if [len(raw), hashlib.sha256(raw).hexdigest()] != pair:
            fail(api, "DRIFT", "retained host outcome bytes changed", "ROLLBACK_FAILED")
        raws[name] = raw
    doc = decode(api, raws["outcome.json"])
    keys = {"schema", "terminal", "request_sha256", "nonce", "gid", "admission_sha256", "catalogue_sha256", "producer", "culture",
            "discovery_complete", "preload_complete", "run_returned", "engine_success", "duration_ticks", "message", "selected",
            "finalization_complete", "diagnostics_complete", "exception_type", "generation_ready", "runtime_ready", "accepted"}
    if not isinstance(doc, dict) or set(doc) != keys:
        fail(api, "OUTCOME", "host terminal keys differ", "ROLLBACK_FAILED")
    expected = {"schema": OUTCOME, "request_sha256": request_sha, "nonce": request_doc["nonce"], "gid": cin["gid"],
                "admission_sha256": cin["host"]["sha256"], "catalogue_sha256": request_doc["catalogue_sha256"],
                "producer": cin["host"]["manifest"]["producer"], "culture": "invariant", "exception_type": None}
    if (any(doc[k] != v for k, v in expected.items())
            or any(doc[k] is not True for k in ("terminal", "discovery_complete", "preload_complete", "run_returned", "engine_success",
                                               "finalization_complete", "diagnostics_complete"))
            or any(doc[k] is not False for k in ("generation_ready", "runtime_ready", "accepted"))
            or type(doc["duration_ticks"]) is not int or not -(1 << 63) <= doc["duration_ticks"] < (1 << 63)
            or (doc["message"] is not None and (not isinstance(doc["message"], str) or len(doc["message"].encode("utf-8")) > 65536))):
        fail(api, "OUTCOME", "typed runner result/finalization or terminal binding failed", "ROLLBACK_FAILED")
    rows = json.loads(request_doc["catalogue_json"])
    selected = doc["selected"]
    projection = ("group", "folder", "code", "name", "format", "active", "priority")
    if not isinstance(selected, list) or len(selected) != len(rows):
        fail(api, "SELECTED", "actual typed-call selection is incomplete", "ROLLBACK_FAILED")
    for actual, expected_row in zip(selected, rows):
        if (not isinstance(actual, dict) or set(actual) != set(projection) | {"author", "url", "version"}
                or any(type(actual[k]) is not type(expected_row[k]) or actual[k] != expected_row[k] for k in projection)
                or any(not isinstance(actual[k], str) or len(actual[k].encode("utf-8")) > 4096 for k in ("author", "url", "version"))):
            fail(api, "SELECTED", "actual typed-call selection differs", "ROLLBACK_FAILED")
    raw_stages = raws["stages.jsonl"]
    if not raw_stages.endswith(b"\n"):
        fail(api, "STAGES", "host stage record is torn", "ROLLBACK_FAILED")
    stages = [decode(api, raw) for raw in raw_stages.splitlines()]
    expected_stages = [{"stage": name} for name in ("request_validated", "discovery_complete", "preload_complete", "run_returned", "finalization_complete")]
    if stages != expected_stages:
        fail(api, "STAGES", "host stages are missing, duplicated or contradictory", "ROLLBACK_FAILED")
    return {"state": STATE, "request_sha256": request_sha, "catalogue_sha256": request_doc["catalogue_sha256"],
            "outcome_sha256": evidence["outcome.json"][1], "generation_ready": False, "runtime_ready": False, "accepted": False}
