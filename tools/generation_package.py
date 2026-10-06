"""Private unreviewed packages from reobserved native output; never install/activate.

Packaging a registered HKX candidate does NOT validate Havok semantics. Only the
existing byte/evidence-bound completed-run verifier is consumed, without replay.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import stat
import struct
import time
import zipfile

SCHEMA = "modops.native-generation-artifact.v1"
MARKER = b'{"schema":"modops.native-generation-artifact-root.v1","version":1}\n'
MAX_MEMBERS = 4096
MAX_BYTES = 1 << 30  # below Python's non-ZIP64 writer threshold, including framing headroom
MAX_ZIP_BYTES = MAX_BYTES + (4 << 20)
TEXT_MEMBERS = {"meshes/animationdatasinglefile.txt", "meshes/animationsetdatasinglefile.txt"}
DIAGNOSTIC_MEMBERS = {"Engine.log", "Pandora_Engine/ActiveMods.json", "Pandora_Engine/PreviousOutput.txt"}


def fail(api, code, text, status="FAIL"):
    raise api.ModopsError("GENERATION_PACKAGE_" + code, text, status)


def guard(api, args):
    execution = api.toolkit_sibling("generation_execution")
    args.inspect_completed, args.execute = True, False
    execution.guard(api, args)
    def refuse(_):
        fail(api, "REPORT_GUARD", "native package destinations were not fully admitted")
    args.write_report = refuse
    original = argparse.Namespace(**vars(args))
    original.gen_root = args.package_root
    writer = api.gx_preflight(original)
    root = Path(args.package_root).absolute()
    extra = [Path(args.gen_root), Path(args.execution_root), Path(args.execution_review), Path(args.formal_baseline)]
    extra += [Path(api.__file__).resolve().parent.parent / rel for rel in execution.PRODUCERS]
    review, _ = api.plan_input(args.execution_review, "native execution review")
    intake = api.toolkit_sibling("artifact_intake")
    extra += [Path(args.execution_review).absolute().parent.joinpath(*intake.relative(api, row["file"]))
              for row in intake.evidence_rows(api, review)]
    api.ni_named_roots([("native package root", str(root))] + [("native source", str(path)) for path in extra])
    for path in extra:
        if api.tm_contains(root, path) or api.tm_contains(path, root):
            fail(api, "ROOT_OVERLAP", "private package root overlaps source/evidence")
        if args.report and (api.tm_contains(Path(args.report), path) or api.tm_contains(path, Path(args.report))):
            fail(api, "REPORT_OVERLAP", "package report overlaps source/evidence")
    if args.report:
        def write_report(data):
            checked = guard(api, argparse.Namespace(**vars(args)))
            checked(data)
        args.write_report = write_report
    return writer


def stream_package(api, path, source, inventory, pins, deadline):
    api.tm_check_pins(pins)
    copied, total = {}, sum(pair[0] for pair in inventory.values())
    if not 1 <= len(inventory) <= MAX_MEMBERS or total > MAX_BYTES:
        fail(api, "LIMIT", "native package exceeds fixed member/byte bounds")
    with open(path, "xb") as file:
        created = os.fstat(file.fileno())
        with zipfile.ZipFile(file, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
            for rel, (size, digest) in sorted(inventory.items()):
                api.tm_deadline_check(deadline)
                api.ni_member(rel, "native package member")
                src = source.joinpath(*rel.split("/"))
                api.tm_plain_chain(src.parent)
                before = os.lstat(src)
                if (api._acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                        or before.st_size != size):
                    fail(api, "SOURCE_DRIFT", "native package input changed kind or size")
                stamp = api.toolkit_sibling("generation_execution").file_stamp(before)
                member = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
                member.create_system, member.external_attr = 0, 0x20
                member.compress_type, member.file_size = zipfile.ZIP_STORED, size
                hashed, left = hashlib.sha256(), size
                with open(src, "rb") as inp, archive.open(member, "w", force_zip64=False) as out:
                    if api.toolkit_sibling("generation_execution").file_stamp(os.fstat(inp.fileno())) != stamp:
                        fail(api, "SOURCE_DRIFT", "native package input changed before copying")
                    while left:
                        api.tm_deadline_check(deadline)
                        block = inp.read(min(1 << 20, left))
                        if not block:
                            fail(api, "SOURCE_DRIFT", "native package input shortened during copying")
                        out.write(block)
                        hashed.update(block)
                        left -= len(block)
                    if (api.toolkit_sibling("generation_execution").file_stamp(os.fstat(inp.fileno())) != stamp
                            or api.toolkit_sibling("generation_execution").file_stamp(os.lstat(src)) != stamp):
                        fail(api, "SOURCE_DRIFT", "native package input changed while copying")
                if hashed.hexdigest() != digest:
                    fail(api, "SOURCE_DRIFT", "native package input digest changed")
                copied[rel] = [size, digest]
                if file.tell() > MAX_ZIP_BYTES:
                    fail(api, "LIMIT", "native ZIP exceeds its fixed byte cap")
        file.flush()
        os.fsync(file.fileno())
    api.tm_check_pins(pins)
    current = os.lstat(path)
    if (api._acq_is_link(current) or current.st_nlink != 1 or not stat.S_ISREG(current.st_mode)
            or (current.st_dev, current.st_ino) != (created.st_dev, created.st_ino) or current.st_size > MAX_ZIP_BYTES):
        fail(api, "ZIP_DRIFT", "private ZIP identity or size changed")
    # Admit bounded central-directory framing before zipfile sees the archive.
    with open(path, "rb") as file:
        if file_stamp(api, os.fstat(file.fileno())) != file_stamp(api, current) or current.st_size < 22:
            fail(api, "ZIP_DRIFT", "private ZIP changed before readback")
        file.seek(-22, os.SEEK_END)
        sig, disk, cd_disk, count_disk, count, cd_size, cd_offset, comment = struct.unpack("<4s4H2LH", file.read(22))
        if (sig != b"PK\x05\x06" or disk or cd_disk or count != len(inventory) or count_disk != count
                or comment or cd_size > 4 << 20 or cd_offset + cd_size != current.st_size - 22):
            fail(api, "ZIP_LAYOUT", "private ZIP framing differs from its bounded stored recipe")
        file.seek(0)
        hashed = hashlib.sha256()
        left = current.st_size
        while left:
            api.tm_deadline_check(deadline)
            block = file.read(min(1 << 20, left))
            if not block:
                fail(api, "ZIP_DRIFT", "private ZIP shortened while hashing")
            hashed.update(block)
            left -= len(block)
        file.seek(0)
        with zipfile.ZipFile(file) as archive:
            entries = archive.infolist()
            if len(entries) != len(inventory) or [item.filename for item in entries] != sorted(inventory):
                fail(api, "ZIP_LAYOUT", "private ZIP membership differs from the selected output")
            for entry in entries:
                pair = inventory[entry.filename]
                if (entry.compress_type != zipfile.ZIP_STORED or entry.file_size != pair[0] or entry.compress_size != pair[0]
                        or entry.flag_bits & ~0x800 or entry.extra or entry.comment or entry.is_dir()):
                    fail(api, "ZIP_LAYOUT", "private ZIP has unsupported framing or metadata")
                member_sha, remaining = hashlib.sha256(), pair[0]
                with archive.open(entry) as member:
                    while remaining:
                        api.tm_deadline_check(deadline)
                        block = member.read(min(1 << 20, remaining))
                        if not block:
                            fail(api, "ZIP_DRIFT", "private ZIP member shortened")
                        member_sha.update(block)
                        remaining -= len(block)
                if member_sha.hexdigest() != pair[1]:
                    fail(api, "ZIP_DRIFT", "private ZIP member readback differs from output bytes")
        if file_stamp(api, os.fstat(file.fileno())) != file_stamp(api, current):
            fail(api, "ZIP_DRIFT", "private ZIP changed during readback")
    if file_stamp(api, os.lstat(path)) != file_stamp(api, current):
        fail(api, "ZIP_DRIFT", "private ZIP path changed during readback")
    return {"name": path.name, "bytes": current.st_size, "sha256": hashed.hexdigest(), "members": copied}


def file_stamp(api, st):
    return api.toolkit_sibling("generation_execution").file_stamp(st)


def run(api, args):
    execution = api.toolkit_sibling("generation_execution")
    root = Path(args.package_root).absolute()
    if api.ni_lookup(root) != "absent":
        fail(api, "ROOT_EXISTS", "private package roots are never reused or repaired", "ROLLBACK_FAILED")
    context = execution.run(api, args, capture=True)
    contracts = api.toolkit_sibling("generation_host")
    if (not isinstance(context, dict) or context.get("engine_outcome", {}).get("state") != contracts.STATE
            or context.get("receipt", {}).get("schema") != contracts.EXECUTION or context.get("cin", {}).get("host") is None):
        fail(api, "SOURCE", "packaging requires fresh typed host-outcome reobservation; legacy evidence cannot be captured")
    observed, source = context["observation"], context["paths"]["output"]
    # execution.run(capture=True) performs fresh mandatory semantic reobservation, never borrows a stored comparison label.
    if not TEXT_MEMBERS.issubset(observed["inventory"]):
        fail(api, "TABLES_REQUIRED", "both exact semantically reobserved animation tables are mandatory before package writes")
    registered = set(context["receipt"]["diagnostics"]["exported_hkx_candidates"])
    selected = {rel: pair for rel, pair in observed["inventory"].items() if rel in registered or rel in TEXT_MEMBERS}
    unknown = set(observed["inventory"]) - set(selected) - DIAGNOSTIC_MEMBERS
    if unknown or not registered:
        fail(api, "OUTPUT_SCOPE", "native output has unmodelled files or lacks registered HKX candidates", "NEEDS_HUMAN")
    if len(context["bindings"]["source_modification_rights"]) > 64:
        fail(api, "DEPENDENCY_LIMIT", "native artifact exceeds the catalogue's exact-dependency bound", "NEEDS_HUMAN")
    if not 1 <= len(selected) <= MAX_MEMBERS or sum(pair[0] for pair in selected.values()) > MAX_BYTES:
        fail(api, "LIMIT", "native artifact exceeds the fixed package member/byte bounds")
    for path in context["protected"] + [Path(args.execution_root)]:
        if api.tm_contains(root, path) or api.tm_contains(path, root):
            fail(api, "ROOT_OVERLAP", "package destination overlaps a fully bound protected namespace")
    if not getattr(args, "package_execute", False):
        api.report().skipped = True
        api.report().sections["native_artifact"] = {"state": "CHECK_ONLY", "root": str(root), "files": len(selected),
                                                  "bytes": sum(pair[0] for pair in selected.values()), "installed": False, "accepted": False}
        print("package-generation-output: check-only; no archive, catalogue or output root written")
        return 0
    proof = api.gx_ancestry_proof(root)
    pins, ledger = proof["pins"], {}
    api.gx_space(root, 2 * sum(pair[0] for pair in selected.values()) + (8 << 20), args.min_free_mib << 20)
    deadline, phase = time.monotonic() + args.deadline_s, "CREATE"
    try:
        api.gx_mkdir_owned(root, pins, ledger)
        api.gx_write_owned(root / api.GENERATION_MARKER_NAME, MARKER, ledger, pins, deadline)
        phase = "ZIP"
        archive = stream_package(api, root / "generated-native.zip", source, selected, pins, deadline)
        cid = "generated-native-" + archive["sha256"][:24]
        raw_catalogue, _ = context["reader"].document(args.candidates)
        _, candidates = api.plan_candidates(raw_catalogue)
        ids = sorted(context["bindings"]["source_modification_rights"])
        dependencies = [{"kind": "required", "any_of": [{"id": value, "version": candidates[value]["version"]}],
                         "reason": "Exact receipt-bound provider consumed by this native generator candidate"} for value in ids]
        candidate = {"id": cid, "name": cid, "version": "0-native-" + archive["sha256"][:24], "family": cid,
                     "categories": ["generated-behaviors"],
                     "source": {"community": "generated", "page_url": candidates[ids[0]]["source"]["page_url"],
                                "release": "local-native-" + archive["sha256"][:24], "file_id": archive["sha256"],
                                "file_name": archive["name"], "sha256": archive["sha256"], "hash_trust": "unverified",
                                "retrieval": {"route": "manual"}},
                     "rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown", "evidence": []},
                     "cost": "unknown", "runtime": {"supports": [], "status": "unknown", "evidence": []},
                     "skse": {"plugins": False, "status": "not-applicable", "evidence": []},
                     "install": {"fomod": "none", "choose": []}, "resources": "unknown", "ranking": "unreviewed",
                     "localization": {"zh_tw": "unknown"}, "conflicts": "unknown", "generators": "unknown", "dependencies": dependencies}
        catalogue = {"schema": api.NEW_PLAN_CANDIDATES, "catalogue": {"id": cid, "qualification": "unreviewed", "reviewed_on": "unknown",
                     "evidence": ["Private generated candidate; page_url is provenance, not an upstream publication or license",
                                  "Execution receipt SHA256 " + context["receipt_sha256"],
                                  "Native output format and full game/runtime closure remain unqualified"]}, "candidates": [candidate]}
        api.plan_candidates(catalogue)
        phase = "REOBSERVE_BEFORE_PUBLICATION"
        # The ZIP copy proves output bytes; it cannot lend authority to stale
        # terminal/transport/protection evidence. Reuse the same mandatory gate.
        later = execution.run(api, args, capture=True)
        if (later["receipt_sha256"] != context["receipt_sha256"] or later["bindings"] != context["bindings"]
                or later["observation"] != context["observation"] or later["evidence_bindings"] != context["evidence_bindings"]
                or not api.tm_strict_equal(later["engine_outcome"], context["engine_outcome"])):
            fail(api, "SOURCE_DRIFT", "host execution evidence changed during packaging", "ROLLBACK_FAILED")
        phase = "MANIFEST"
        catalog_binding = execution.write_bytes(api, root / "unreviewed-candidates.json", api.plan_json_bytes(catalogue), pins)
        context["reader"].recheck()
        adapter = api.toolkit_sibling("native_admission")
        execution_inputs = {key: str(Path(getattr(args, key)).absolute()) if getattr(args, key, None) else ""
                            for key in (*adapter.PATH_KEYS, *contracts.HOST_PATH_KEYS)}
        execution_inputs["pandora_root"] = str(api.pandora_root(args.pandora_root).absolute())
        execution_inputs.update({key: getattr(args, key) for key in adapter.LIMIT_KEYS})
        if getattr(args, "game_data_provider", False) is True:  # explicit game-Data choice; never inferred from a receipt
            execution_inputs["game_data_provider"] = True
        if getattr(args, "packed_inputs", False) is True:
            execution_inputs.update({"packed_inputs": True, "max_packed_mib": getattr(args, "max_packed_mib", None)})
        manifest = {"schema": contracts.PACKAGE, "state": "PACKAGED_UNVERIFIED", "execution_root": str(Path(args.execution_root).absolute()),
                    "engine_host": contracts.reference(api, context["cin"]["host"]), "engine_outcome": context["engine_outcome"],
                    "execution_inputs": execution_inputs,
                    "execution_receipt_sha256": context["receipt_sha256"], "execution_bindings": context["bindings"],
                    "archive": archive, "candidate": cid, "catalogue": catalog_binding,
                    "source_providers": ids, "retained_gaps": context["receipt"]["gaps"],
                    "format_qualified": False, "installed": False, "activated": False, "generation_ready": False,
                    "runtime_ready": False, "accepted": False, "redistribution_authorized": False}
        final = execution.write_bytes(api, root / "manifest.json", api.plan_json_bytes(manifest), pins)
        api.gx_exact_names(root, (api.GENERATION_MARKER_NAME, "generated-native.zip", "unreviewed-candidates.json", "manifest.json"), "native artifact")
        api.report().sections["native_artifact"] = {"state": "PACKAGED_UNVERIFIED", "root": str(root), "manifest": final,
                                                  "archive": archive, "catalogue": catalog_binding, "accepted": False, "installed": False}
    except BaseException as exc:
        api.report().sections["native_artifact"] = {"state": "RETAINED", "root": str(root), "phase": phase, "accepted": False}
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        fail(api, "RETAINED", "private package retained at " + phase + ": " + getattr(exc, "code", type(exc).__name__), "ROLLBACK_FAILED")
    api.report().human("NATIVE_ARTIFACT_UNREVIEWED", "private package/catalogue built; format, rights, conflict intent and separate-trial admission remain unreviewed")
    print("package-generation-output: PACKAGED_UNVERIFIED; original execution unchanged; no installation or activation")
    return 0
