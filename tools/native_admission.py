"""Native-package adapter for separate-trial admission; never execute a generator.

The native archive verifier has its own streaming bounds. Legacy small-artifact
Reader limits and translation-table intent semantics are deliberately unchanged.

A native archive above the ordinary package bound may be carried into a successor admission's bundle only through
carry_descriptor: its type authority is the native source that recheck_bindings fully validated in the same audit (never a
`native` label in a document), and the descriptor is the only thing the carry copy, its proofs and its manifest rows are built
from. This is a bounded streamed exact copy of one existing package, not evidence migration, not a generator, not a rights
grant and not a native format or runtime verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time

SCHEMA = "modops.native-generation-artifact.v1"
CARRY_TYPE = "native-archive"      # the one typed kind of large package a continuation may carry
CARRY_MAX = 4                      # carried native archives per successor (one per admission of the chain; names collide beyond one)
CARRY_TOTAL = 2 << 30              # aggregate bytes of the separate typed copy ledger
CARRY_RESERVE = 256 << 20          # free space the copy volume keeps
CARRY_PASS_FACTOR = 11             # archive-sized hash passes one carry charges: source proof 2, four source digest rechecks 4,
                                   # copy 1, pre-publication source proof 2 and destination proof 2
CARRY_PASS_SLACK = 32 << 20        # central directories and local headers read by the proofs, with margin
FORMAT_SCOPE = "tes5se-generated-behavior-candidate"
PATH_KEYS = ("target_mo2", "receipt", "candidates", "materialized_root", "gen_root", "execution_root",
             "execution_review", "formal_baseline", "plan", "admission", "pandora_root")
OPTIONAL_PATHS = {"plan", "admission", "pandora_root"}
LIMIT_KEYS = ("deadline_s", "native_timeout_s", "protection_max_mib", "max_files", "audit_max_files",
              "max_hash_mib", "max_copy_mib", "min_free_mib")


def fail(api, code, message, status="FAIL"):
    raise api.ModopsError("NATIVE_ADMISSION_" + code, message, status)


def path_keys(api, manifest):
    contracts = api.toolkit_sibling("generation_host")
    if manifest.get("schema") == contracts.PACKAGE:
        required = {"schema", "state", "execution_root", "execution_inputs", "execution_receipt_sha256", "execution_bindings",
                    "archive", "candidate", "catalogue", "source_providers", "retained_gaps", "format_qualified", "installed", "activated",
                    "generation_ready", "runtime_ready", "accepted", "redistribution_authorized", "engine_host", "engine_outcome"}
        flags = ("format_qualified", "installed", "activated", "generation_ready", "runtime_ready", "accepted", "redistribution_authorized")
        if set(manifest) != required or manifest["state"] != "PACKAGED_UNVERIFIED" or any(manifest[k] is not False for k in flags):
            fail(api, "VARIANT", "host-native package requires its exact distinct schema and false readiness flags")
        return (*PATH_KEYS, *contracts.HOST_PATH_KEYS)
    if manifest.get("schema") == SCHEMA:
        return PATH_KEYS
    fail(api, "VARIANT", "unknown native package variant; never infer or strip host selection")


def namespace(api, args, manifest):
    values = manifest.get("execution_inputs")
    keys = path_keys(api, manifest)
    base = set(keys) | set(LIMIT_KEYS)
    # Source modes are explicit True-only options. Packed replay always carries the effective materializer limit, never None.
    optional = {"game_data_provider", "packed_inputs", "max_packed_mib"}
    if (not isinstance(values, dict) or not base <= set(values) or not set(values) <= base | optional
            or ("game_data_provider" in values and values["game_data_provider"] is not True)
            or ("packed_inputs" in values and values["packed_inputs"] is not True)
            or ("max_packed_mib" in values) != ("packed_inputs" in values)
            or ("packed_inputs" in values and (type(values["max_packed_mib"]) is not int or not 1 <= values["max_packed_mib"] <= 4096))):
        fail(api, "INPUTS", "native package lacks its exact bounded read-only reobservation inputs")
    for key in keys:
        value = values[key]
        if value == "" and key in OPTIONAL_PATHS:
            continue
        if not isinstance(value, str) or not value or not Path(value).is_absolute():
            fail(api, "INPUTS", "native execution input must be an explicit absolute path: " + key)
    for key in LIMIT_KEYS:
        if type(values[key]) is not int:
            fail(api, "INPUTS", "native reobservation limits must be integers")
    if api._plan_path_key(Path(values["target_mo2"])) != api._plan_path_key(Path(args.target_mo2)):
        fail(api, "SOURCE", "native package was produced for another MO2 instance")
    options = dict(values)
    for key in OPTIONAL_PATHS:
        if options[key] == "":
            options[key] = None
    ns = argparse.Namespace(**options, report=getattr(args, "report", None), execute=False, inspect_completed=True)
    return ns


def guard_inputs(api, args, manifest):
    if manifest.get("schema") not in (SCHEMA, api.toolkit_sibling("generation_host").PACKAGE):
        return [], []
    ns = namespace(api, args, manifest)
    # This is a read-only destination guard; execution is unconditionally false.
    api.toolkit_sibling("generation_execution").guard(api, ns)
    names, roots = [], []
    for key in path_keys(api, manifest):
        if getattr(ns, key, None):
            name = "native_source_" + key
            setattr(args, name, getattr(ns, key))
            names.append(name)
            roots.append(("native reobservation input " + key, Path(getattr(ns, key))))
    intake = api.toolkit_sibling("artifact_intake")
    review, _ = api.plan_input(ns.execution_review, "native execution review")
    for i, row in enumerate(intake.evidence_rows(api, review)):
        name = "native_execution_evidence_" + str(i)
        path = Path(ns.execution_review).parent.joinpath(*intake.relative(api, row["file"]))
        setattr(args, name, str(path))
        names.append(name)
    return names, roots


def observe(api, ns):
    execution = api.toolkit_sibling("generation_execution")
    nested = api.StageReport("inspect-native-output-for-admission")
    api._REPORTS.append(nested)
    try:
        clone = argparse.Namespace(**vars(ns))
        clone.report = None
        execution.guard(api, clone)
        result = execution.run(api, clone, capture=True)
    finally:
        api._REPORTS.pop()
    if not isinstance(result, dict):
        fail(api, "SOURCE", "completed native output could not be reobserved read-only")
    return result


def package_inputs(api, reader, root, manifest, context, base):
    expected_keys = {"schema", "state", "execution_root", "execution_inputs", "execution_receipt_sha256", "execution_bindings",
                     "archive", "candidate", "catalogue", "source_providers", "retained_gaps", "format_qualified", "installed",
                     "activated", "generation_ready", "runtime_ready", "accepted", "redistribution_authorized"}
    contracts = api.toolkit_sibling("generation_host")
    expected_keys |= {"engine_host", "engine_outcome"}
    if (not isinstance(manifest, dict) or set(manifest) != expected_keys or manifest["schema"] != contracts.PACKAGE
            or manifest["state"] != "PACKAGED_UNVERIFIED"
            or any(manifest[key] is not False for key in ("format_qualified", "installed", "activated", "generation_ready",
                                                        "runtime_ready", "accepted", "redistribution_authorized"))):
        fail(api, "STATE", "requires an exact uninstalled, unqualified private native package")
    ns = namespace(api, reader.args, manifest)
    if manifest["execution_root"] != ns.execution_root:
        fail(api, "SOURCE", "native execution root aliases differ")
    native = observe(api, ns)
    if (native["receipt_sha256"] != manifest["execution_receipt_sha256"]
            or not api.tm_strict_equal(native["engine_outcome"], manifest["engine_outcome"])
            or not api.tm_strict_equal(contracts.reference(api, native["cin"]["host"]), manifest["engine_host"])
            or native["bindings"] != manifest["execution_bindings"]
            or native["cin"]["source"]["install_receipt_sha256"] != context["receipt_sha256"]
            or native["receipt"]["gaps"] != manifest["retained_gaps"]):
        fail(api, "SOURCE", "native output does not bind the current producing trial/execution/gaps")
    package = api.toolkit_sibling("generation_package")
    expected_members = {rel: pair for rel, pair in native["observation"]["inventory"].items()
                        if rel in native["receipt"]["diagnostics"]["exported_hkx_candidates"] or rel in package.TEXT_MEMBERS}
    if set(native["observation"]["inventory"]) - set(expected_members) - package.DIAGNOSTIC_MEMBERS:
        fail(api, "OUTPUT_SCOPE", "native output contains unmodelled members")
    arc = manifest["archive"]
    if (not isinstance(arc, dict) or set(arc) != {"name", "bytes", "sha256", "members"}
            or arc["name"] != "generated-native.zip" or arc["members"] != expected_members):
        fail(api, "ARCHIVE", "native archive membership is not the exact allowed output projection")
    ids = sorted(native["bindings"]["source_modification_rights"])
    if manifest["source_providers"] != ids or not ids or len(ids) > 64:
        fail(api, "SOURCE", "native artifact source membership is not exact")
    installed = {value["id"]: value for value in context["receipt"]["mods"]}
    for cid in ids:
        mod = installed.get(cid)
        if (mod is None or cid not in base or mod["version"] != base[cid]["version"]
                or mod["archive"]["sha256"] != base[cid]["source"]["sha256"]
                or base[cid]["rights"] != native["bindings"]["source_modification_rights"][cid]["rights"]
                or base[cid]["rights"]["modify"] != "allowed"):
            fail(api, "SOURCE", "native provider archive/version/modification rights changed, including same-version rebuilds")
    cat_raw = reader.bound(root, manifest["catalogue"])
    catalogue, cat_binding = api.plan_input(root / manifest["catalogue"]["name"], "native generated catalogue", data=cat_raw)
    meta, candidates = api.plan_candidates(catalogue)
    cid = manifest["candidate"]
    if meta["qualification"] != "unreviewed" or set(candidates) != {cid} or cid != "generated-native-" + arc["sha256"][:24]:
        fail(api, "CATALOGUE", "native package catalogue identity or qualification changed")
    source = candidates[cid]["source"]
    expected_dependencies = [{"kind": "required", "any_of": [{"id": value, "version": base[value]["version"]}],
                              "reason": "Exact receipt-bound provider consumed by this native generator candidate"} for value in ids]
    if (source["community"] != "generated" or source["retrieval"] != {"route": "manual"}
            or source["file_name"] != arc["name"] or source["sha256"] != arc["sha256"]
            or source["page_url"] != base[ids[0]]["source"]["page_url"]
            or candidates[cid]["dependencies"] != expected_dependencies):
        fail(api, "CATALOGUE", "native archive provenance or exact dependencies changed")
    path = root / arc["name"]
    verifier = api.toolkit_sibling("native_archive")
    def verify_archive():
        return verifier.verify(api, path, expected_members, arc["bytes"], arc["sha256"],
                               reader.args.audit_hash_budget, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
    verify_archive()
    # Keep small producer/input files inside the existing Reader limits. The
    # potentially large execution snapshots/archive use a separate, typed set.
    for old_path, (raw, _) in native["reader"].files.items():
        if reader.read(old_path) != raw:
            fail(api, "SOURCE", "native source input changed while admitted")
    native_bindings = [{"kind": "archive", "path": str(path), "bytes": arc["bytes"], "sha256": arc["sha256"]}]
    native_bindings += [{"kind": "execution-evidence", "path": name, "bytes": row[0], "sha256": row[1]}
                       for name, row in sorted(native["evidence_bindings"].items())]
    if len(native_bindings) > 32 or sum(row["bytes"] for row in native_bindings) > (2 << 30):
        fail(api, "LIMIT", "native replay bindings exceed their separate fixed budget")
    reader.native_bindings = native_bindings
    def recheck():
        later = observe(api, ns)
        if (later["receipt_sha256"] != native["receipt_sha256"] or later["bindings"] != native["bindings"]
                or later["observation"] != native["observation"] or later["evidence_bindings"] != native["evidence_bindings"]):
            fail(api, "SOURCE_CHANGED", "native source/evidence changed before admission publication")
        verify_archive()
    reader.external_rechecks.append(recheck)
    reader.native_member_inventory = {cid: expected_members}
    priority = context["doc"].get("profile", {}).get("enabled")
    if priority != context["receipt"]["modlist_priority"]:
        fail(api, "PRIORITY", "native source actual priority differs from its receipt")
    intention = api.toolkit_sibling("native_intent").build(
        api, cid, expected_members, native["receipt"]["diagnostics"]["exported_hkx_candidates"],
        {row["id"]: row for row in context["verified"]}, installed, base, priority,
        time.monotonic() + api.GX_VERIFY_DEADLINE_S)
    required_ids = sorted(set(ids) | set(intention["required_sources"]))
    if len(required_ids) > 64:
        fail(api, "DEPENDENCIES", "native source/override dependencies exceed the original catalogue bound")
    description = {"candidate": cid, "source_candidate": ids[0], "name": arc["name"], "bytes": arc["bytes"], "sha256": arc["sha256"],
                   "required_sources": [{"id": value, "version": base[value]["version"], "archive_sha256": base[value]["source"]["sha256"]}
                                        for value in required_ids]}
    # These are declarations only. The caller admits them exclusively under the
    # separately typed, exact native review scope, never a table or generic waiver.
    return catalogue, cat_binding, candidates, [description], {cid: set(required_ids)}, intention["entries"]


def recheck_bindings(api, document, hashes, deadline):
    """Recheck a separately typed native binding set during installed-trial audit.

    It grants no loose override and does not relax the ordinary Reader's caps.
    The original package manifest constrains every large path and role.
    """
    if "native_bindings" not in document:
        if "native_candidate_review" in document:
            fail(api, "BINDINGS", "native review declaration has no native bindings")
        return
    root = Path(document["local_archive_root"])
    if not root.is_absolute():
        fail(api, "BINDINGS", "native source root is not absolute")
    bound = document["inputs"]["artifact"]
    source_pins = api.tm_plain_chain(root)
    api.tm_check_pins(source_pins)
    raw, _ = api.tm_plain_file(root / "manifest.json", 16 << 20, "native source manifest", hashes)
    if len(raw) != bound["bytes"] or hashlib.sha256(raw).hexdigest() != bound["sha256"]:
        fail(api, "BINDINGS", "native source manifest changed after admission")
    source, _ = api.plan_input(root / "manifest.json", "native source manifest", data=raw)
    review = document.get("native_candidate_review")
    contracts = api.toolkit_sibling("generation_host")
    host_variant = source.get("schema") == contracts.PACKAGE
    if (source.get("schema") not in (SCHEMA, contracts.PACKAGE) or not isinstance(review, dict)
            or set(review) != {"scope", "evidence", "format_validated_by_code", "runtime_ready"}
            or review["scope"] != FORMAT_SCOPE or review["format_validated_by_code"] is not False or review["runtime_ready"] is not False):
        fail(api, "BINDINGS", "native review/source kind is missing or misrepresented")
    api._pv_evidence(review["evidence"], "native format-review declaration", True)
    execution_root = Path(source["execution_root"])
    if not execution_root.is_absolute():
        fail(api, "BINDINGS", "native execution root is not absolute")
    bindings = document["native_bindings"]
    api._pv_list(bindings, "native byte bindings", 32,
                 lambda value, where: api._pv_obj(value, where, ("kind", "path", "bytes", "sha256")), 2)
    names = {api.GENERATION_MARKER_NAME, "execution.json", "review.json", "native-request.json", "host.json", "host-stdout.bin",
             "host-stderr.bin", "journal.jsonl", "protection-before.json", "protection-after.json", "clone-ledger.json",
             "output-observation.json", "scratch-observation.json"}
    observed_host = None
    if host_variant:
        names |= {"engine-request.json", "host-outcome-evidence.json", "outcome.json", "stages.jsonl", "diagnostics.bin"}
        # Reconstruct the EXPLICIT host variant, including the independent
        # source-mode choice, and reuse the mandatory completed outcome gate.
        ns = namespace(api, argparse.Namespace(target_mo2=source["execution_inputs"]["target_mo2"], report=None), source)
        observed_host = observe(api, ns)
        if (observed_host["receipt_sha256"] != source["execution_receipt_sha256"]
                or observed_host["bindings"] != source["execution_bindings"]
                or not api.tm_strict_equal(observed_host["engine_outcome"], source["engine_outcome"])
                or not api.tm_strict_equal(contracts.reference(api, observed_host["cin"]["host"]), source["engine_host"])):
            fail(api, "BINDINGS", "host variant cannot be reobserved as its original admitted producer")
        exact = {str(root / "generated-native.zip"): (source["archive"]["bytes"], source["archive"]["sha256"])}
        exact.update({name: (row[0], row[1]) for name, row in observed_host["evidence_bindings"].items()})
        supplied = {row.get("path"): (row.get("bytes"), row.get("sha256")) for row in bindings if isinstance(row, dict)}
        if not api.tm_strict_equal(supplied, exact) or len(bindings) != len(exact):
            fail(api, "BINDINGS", "host execution evidence paths and bytes are not the exact freshly reobserved set")
    seen_paths, seen_names, archive_seen, total = set(), set(), False, 0
    execution_receipt_path = None
    verifier = api.toolkit_sibling("native_archive")
    for binding in bindings:
        api._pv_str(binding["path"], "native binding path", limit=4096)
        path = Path(binding["path"])
        key = api._plan_path_key(path)
        if not path.is_absolute() or key in seen_paths:
            fail(api, "BINDINGS", "native binding is relative or duplicated")
        seen_paths.add(key)
        api._pv_int(binding["bytes"], "native binding bytes", 0, verifier.MAX_ARCHIVE_BYTES)
        api._pv_str(binding["sha256"], "native binding digest", verifier.HEX64)
        total += binding["bytes"]
        if total > 2 << 30:
            fail(api, "BINDINGS", "native binding total exceeds its separate two-GiB cap")
        if binding["kind"] == "archive":
            arc = source["archive"]
            if (archive_seen or path != root / "generated-native.zip" or arc["name"] != path.name
                    or binding["bytes"] != arc["bytes"] or binding["sha256"] != arc["sha256"]):
                fail(api, "BINDINGS", "native archive binding is not exact")
            archive_seen = True
            cap = verifier.MAX_ARCHIVE_BYTES
        elif binding["kind"] == "execution-evidence":
            if not api.tm_contains(execution_root, path) or path.name not in names or path.name in seen_names:
                fail(api, "BINDINGS", "native execution evidence namespace is not exact")
            seen_names.add(path.name)
            if path.name == "execution.json":
                if binding["sha256"] != source["execution_receipt_sha256"]:
                    fail(api, "BINDINGS", "native execution receipt binding changed")
                execution_receipt_path = path
            if path.name == api.GENERATION_MARKER_NAME and path != execution_root / api.GENERATION_MARKER_NAME:
                fail(api, "BINDINGS", "native root marker binding moved")
            cap = 64 << 20
        else:
            fail(api, "BINDINGS", "unknown native binding kind")
        verifier.verify_file_digest(api, path, binding["bytes"], binding["sha256"], hashes, deadline, cap=cap)
    if not archive_seen or seen_names != names:
        fail(api, "BINDINGS", "native archive/execution binding set is incomplete")
    receipt_raw, _ = api.tm_plain_file(execution_receipt_path, 16 << 20, "native execution receipt projection", hashes)
    if hashlib.sha256(receipt_raw).hexdigest() != source["execution_receipt_sha256"]:
        fail(api, "BINDINGS", "native execution receipt changed during projection")
    execution = api.toolkit_sibling("generation_execution")
    receipt = execution.decode_transport(api, receipt_raw)
    if (receipt.get("schema") != (contracts.EXECUTION if host_variant else execution.RECEIPT)
            or receipt.get("state") != (contracts.STATE if host_variant else "BUILT_UNVERIFIED") or receipt.get("scope") != execution.SCOPE
            or receipt.get("bindings") != source.get("execution_bindings") or receipt.get("gaps") != source.get("retained_gaps")
            or any(receipt.get(key) is not False for key in ("generation_ready", "runtime_ready", "accepted", "fully_automated"))):
        fail(api, "BINDINGS", "native execution evidence projection differs from its package")
    registered = receipt.get("diagnostics", {}).get("exported_hkx_candidates")
    api._pv_list(registered, "registered native HKX", 4096, lambda value, where: api._pv_str(value, where), 1)
    if len(set(registered)) != len(registered):
        fail(api, "BINDINGS", "native HKX registration repeats a member")
    members = source["archive"].get("members")
    if not isinstance(members, dict) or not 1 <= len(members) <= 4096:
        fail(api, "BINDINGS", "native member projection is missing or unbounded")
    hkx, layout, member_bytes = set(), [], 0
    text_members = api.toolkit_sibling("generation_package").TEXT_MEMBERS
    for name, pair in members.items():
        api.tm_deadline_check(deadline)
        parts = api.ni_member(name, "native member projection")
        if "/".join(parts) != name or not isinstance(pair, list) or len(pair) != 2:
            fail(api, "BINDINGS", "native member projection is malformed")
        api._pv_int(pair[0], "native member size", 0, 1 << 30)
        api._pv_str(pair[1], "native member digest", verifier.HEX64)
        member_bytes += pair[0]
        if member_bytes > 1 << 30:
            fail(api, "BINDINGS", "native member projection exceeds its byte cap")
        layout.append((parts, False))
        if name.startswith("meshes/") and name.endswith(".hkx"):
            hkx.add(name)
        elif name not in text_members:
            fail(api, "BINDINGS", "native member is not a registered behavior candidate or known animation table")
    api.ni_layout(layout, "native member projection")
    if hkx != set(registered):
        fail(api, "BINDINGS", "native package HKX projection differs from the exact execution registration")
    if source.get("candidate") != "generated-native-" + source["archive"]["sha256"][:24]:
        fail(api, "BINDINGS", "native candidate identity changed")
    again, _ = api.tm_plain_file(root / "manifest.json", 16 << 20, "native source manifest recheck", hashes)
    if again != raw:
        fail(api, "BINDINGS", "native source manifest changed during binding observation")
    api.tm_check_pins(source_pins)
    return source


def members_digest(members):
    """The canonical digest of one native member inventory ({name: [size, sha256]}); what a carried-package row binds."""
    return hashlib.sha256(json.dumps(members, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def carry_descriptor(api, comp):
    """The typed large-carry descriptor of ONE chain component, or a stop. The authority is the component's `native_source`: the
    native package manifest that recheck_bindings returned in this very audit, after it had re-read the original source manifest,
    the exact execution evidence and the archive binding. A `native` policy label, a document's own archive row or a path in a
    JSON file grants nothing by itself; everything here is derived from that source and checked against the document again.
    Returns the candidate, plain archive name, size, SHA256, member inventory and the original archive path, all of which the
    carry then proves again byte by byte with native_archive.verify; it reads and writes nothing."""
    verifier = api.toolkit_sibling("native_archive")
    doc, source = comp.get("doc"), comp.get("native_source")
    if (comp.get("policy") != "native" or not isinstance(doc, dict) or not isinstance(source, dict)
            or source.get("schema") not in (SCHEMA, api.toolkit_sibling("generation_host").PACKAGE)):
        fail(api, "CARRY_TYPE", "only a fully rechecked native admission component can carry a native archive above the ordinary package bound")
    archive = source.get("archive")
    if (not isinstance(archive, dict) or set(archive) != {"name", "bytes", "sha256", "members"} or archive["name"] != "generated-native.zip"
            or type(archive["bytes"]) is not int or not 1 <= archive["bytes"] <= verifier.MAX_ARCHIVE_BYTES
            or not isinstance(archive["sha256"], str) or not verifier.HEX64.fullmatch(archive["sha256"])
            or not isinstance(archive["members"], dict) or not verifier.MIN_MEMBERS <= len(archive["members"]) <= verifier.MAX_MEMBERS):
        fail(api, "CARRY_SOURCE", "the rechecked native source does not describe one bounded generated-native.zip with a member inventory")
    candidate = source.get("candidate")
    if candidate != "generated-native-" + archive["sha256"][:24]:
        fail(api, "CARRY_SOURCE", "the rechecked native source names another candidate than its archive digest gives")
    rows = doc.get("archives")
    row = rows[0] if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) else None
    if (row is None or row.get("candidate") != candidate or row.get("name") != archive["name"] or row.get("bytes") != archive["bytes"]
            or row.get("sha256") != archive["sha256"] or comp.get("generated") != {candidate}):
        fail(api, "CARRY_SOURCE", "the admission's archive row is not the rechecked native source's one archive")
    root = doc.get("local_archive_root")
    if not isinstance(root, str) or not root or not Path(root).is_absolute():
        fail(api, "CARRY_SOURCE", "the admission records no usable original native artifact folder")
    origin = Path(root) / archive["name"]
    bound = [item for item in doc.get("native_bindings") or () if isinstance(item, dict) and item.get("kind") == "archive"]
    if (len(bound) != 1 or not isinstance(bound[0].get("path"), str) or Path(bound[0]["path"]) != origin
            or bound[0].get("bytes") != archive["bytes"] or bound[0].get("sha256") != archive["sha256"]):
        fail(api, "CARRY_SOURCE", "the admission's native archive binding is not the rechecked native source's archive path and bytes")
    return {"candidate": candidate, "name": archive["name"], "bytes": archive["bytes"], "sha256": archive["sha256"],
            "members": archive["members"], "members_sha256": members_digest(archive["members"]), "origin": origin}


def carry_hash_need(size):
    """The shared hash budget one carried archive of this size charges across its source proof, rechecks, copy and final proofs."""
    return CARRY_PASS_FACTOR * size + CARRY_PASS_SLACK
