"""Private execution coordinator for receipt-bound generator candidates.

Preparation never grants execution. An explicit, byte/evidence-bound scoped review
is required, and no review erases the lexical input gaps or grants runtime readiness.
All writes are to one exclusively created private root; failed attempts are retained.
"""
from __future__ import annotations

import argparse
import ctypes
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import uuid

REVIEW = "modops.generation-execution-review.v1"
RECEIPT = "modops.generation-execution.v1"
MARKER = b'{"schema":"modops.generation-execution-root.v1","version":1}\n'
LIMIT = 64 << 20
METADATA_LIMIT = 16 << 20
MAX_ENTRIES = 1_000_000
MAX_PROTECTION_BYTES = 1 << 40
HEX = re.compile(r"[0-9a-f]{64}")
SCOPE = "isolated-lexical-generator-candidate-only"
PRODUCERS = ("tools/modops.py", "tools/generation_execution.py", "tools/generation_native.py", "tools/generation_output.py",
             "tools/generation_package.py", "tools/native_admission.py", "tools/native_archive.py", "tools/native_intent.py", "tools/artifact_intake.py",
             "scripts/development/Generation-Native.ps1", "scripts/development/Bounded-Native.ps1",
             "tools/generation_host.py", "tools/GenerationHost/GenerationHost.csproj", "tools/GenerationHost/Program.cs",
             "tools/GenerationHost/Protocol.cs", "tools/GenerationHost/EngineSession.cs", "tools/GenerationHost/OwnedPaths.cs")
RESIDUALS = (
    "LEXICAL_INPUTS_ARE_NOT_FULL_GAME_OR_VFS_CLOSURE",
    "PINNED_BINARY_IS_UNSIGNED_AND_NOT_REPRODUCED",
    "TOOL_THIRD_PARTY_LICENSES_AND_REDISTRIBUTION_REMAIN_UNVERIFIED",
    "ENVIRONMENT_AND_JOB_OBJECTS_ARE_NOT_A_SANDBOX",
    "OUTPUTS_REQUIRE_SEPARATE_FORMAT_RIGHTS_AND_RUNTIME_ADMISSION",
)


def fail(api, code, message, status="FAIL"):
    raise api.ModopsError("GENERATION_EXECUTION_" + code, message, status)


def digest(api, value):
    return hashlib.sha256(api.plan_json_bytes(value)).hexdigest()


def process_guard(api):
    """Bounded OS process enumeration, no tasklist child or inherited search path."""
    if os.name != "nt":
        fail(api, "PLATFORM", "native execution requires Windows")
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("exe", wintypes.WCHAR * 260)]
    create = k32.CreateToolhelp32Snapshot
    create.argtypes, create.restype = [wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE
    first, next_ = k32.Process32FirstW, k32.Process32NextW
    for function in (first, next_):
        function.argtypes, function.restype = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)], wintypes.BOOL
    close = k32.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    handle = create(2, 0)
    if handle in (None, ctypes.c_void_p(-1).value):
        fail(api, "PROCESS_STATE", "cannot obtain the OS process snapshot")
    found, count, entry = [], 0, ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    try:
        ok = first(handle, ctypes.byref(entry))
        while ok:
            count += 1
            if count > 32768:
                fail(api, "PROCESS_STATE", "process snapshot exceeds the fixed limit")
            if any(fnmatch.fnmatchcase(entry.exe.casefold(), pattern.casefold()) for pattern in api.GUARDED_TOOLS):
                found.append(entry.exe)
            ok = next_(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES, not an incomplete snapshot
            fail(api, "PROCESS_STATE", "process enumeration did not complete")
    finally:
        close(handle)
    if found:
        fail(api, "TOOLS_RUNNING", "guarded MO2/game/generator processes are running: " + ", ".join(sorted(set(found))))


def file_stamp(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def tree_snapshot(api, roots, budget, deadline):
    """Read-only protection inventory, including absent roots and empty folders.

    Bounded hashes are facts, not rollback copies. A changed protected namespace
    is a hard stop; this coordinator never restores or edits a formal save.
    """
    files, folders, absent, observed, visited = {}, {}, [], {}, 0
    for root in roots:
        root = Path(root)
        api.tm_deadline_check(deadline)
        api.tm_plain_chain(root.parent)
        try:
            st = os.lstat(root)
        except FileNotFoundError:
            absent.append(str(root))
            continue
        todo = [(root, st)]
        while todo:
            api.tm_deadline_check(deadline)
            path, before = todo.pop()
            visited += 1
            if visited > MAX_ENTRIES or api._acq_is_link(before):
                fail(api, "PROTECTION_LIMIT_OR_LINK", "protected namespace exceeds the entry limit or contains a link")
            if stat.S_ISDIR(before.st_mode):
                children = []
                with os.scandir(path) as scan:
                    for entry in scan:
                        if visited + len(todo) + len(children) >= MAX_ENTRIES:
                            fail(api, "PROTECTION_LIMIT", "protected namespace entry limit exceeded")
                        # Names come from direct filesystem enumeration, not an
                        # archive or caller path. Observe literal tilde names in
                        # the pinned official payload without granting the copy
                        # guard any new short-name exception.
                        if (entry.name in (".", "..") or any(c in entry.name for c in '/\\\\:<>\"|?*')
                                or any(ord(c) < 32 for c in entry.name)
                                or entry.name.endswith((".", " "))):
                            fail(api, "PROTECTION_NAME", "noncanonical protected directory entry")
                        children.append(entry.name)
                if len({name.casefold() for name in children}) != len(children):
                    fail(api, "PROTECTION_ALIAS", "protected namespace has case-equivalent entries")
                folders[str(path)] = [before.st_dev, before.st_ino]
                observed[str(path)] = tuple(sorted(children))
                for name in children:
                    child = path / name
                    todo.append((child, os.lstat(child)))
            elif stat.S_ISREG(before.st_mode) and before.st_nlink == 1:
                if before.st_size > budget[0]:
                    fail(api, "PROTECTION_LIMIT", "protected namespace hash budget exhausted")
                budget[0] -= before.st_size
                expected = file_stamp(before)
                hashed = hashlib.sha256()
                with open(path, "rb") as handle:
                    if file_stamp(os.fstat(handle.fileno())) != expected:
                        fail(api, "PROTECTION_DRIFT", "protected file changed before hashing")
                    left = before.st_size
                    while left:
                        api.tm_deadline_check(deadline)
                        block = handle.read(min(1 << 20, left))
                        if not block:
                            fail(api, "PROTECTION_DRIFT", "protected file shortened while hashing")
                        hashed.update(block)
                        left -= len(block)
                    if file_stamp(os.fstat(handle.fileno())) != expected or file_stamp(os.lstat(path)) != expected:
                        fail(api, "PROTECTION_DRIFT", "protected file changed while hashing")
                files[str(path)] = {"bytes": before.st_size, "sha256": hashed.hexdigest(), "identity": list(expected)}
            else:
                fail(api, "PROTECTION_ENTRY", "protected namespace contains a special file or hard link")
    for path, names in observed.items():
        api.tm_deadline_check(deadline)
        current = []
        with os.scandir(path) as scan:
            for entry in scan:
                if len(current) >= len(names):
                    fail(api, "PROTECTION_DRIFT", "protected namespace grew during observation")
                current.append(entry.name)
        st = os.lstat(path)
        if (api._acq_is_link(st) or [st.st_dev, st.st_ino] != folders[path]
                or tuple(sorted(current)) != names):
            fail(api, "PROTECTION_DRIFT", "protected namespace changed during observation")
    for path, row in files.items():
        api.tm_deadline_check(deadline)
        if list(file_stamp(os.lstat(path))) != row["identity"]:
            fail(api, "PROTECTION_DRIFT", "protected file identity changed after observation")
    for path in absent:
        if api.ni_lookup(Path(path)) != "absent":
            fail(api, "PROTECTION_DRIFT", "previously absent protected namespace appeared")
    result = {"files": files, "folders": folders, "absent": sorted(absent)}
    if len(api.plan_json_bytes(result)) > LIMIT:
        fail(api, "PROTECTION_LIMIT", "protected namespace manifest exceeds its fixed bound")
    return result


def compact_roots(api, roots):
    """Deduplicate by protected ancestry, not by lossy string-prefix comparison."""
    result = []
    for raw in sorted({str(Path(path).absolute()) for path in roots}, key=lambda value: (len(value), value.casefold())):
        path = Path(raw)
        if not any(api.tm_contains(other, path) for other in result):
            result.append(path)
    return result


def formal_document(api, reader, path):
    document, _ = reader.document(path)
    if (not isinstance(document, dict) or not isinstance(document.get("roots"), list)
            or not 1 <= len(document["roots"]) <= 128 or not isinstance(document.get("files"), list)
            or type(document.get("count")) is not int or document["count"] != len(document["files"])
            or not 1 <= document["count"] <= 100_000):
        fail(api, "FORMAL_BASELINE", "a bounded nonempty formal-save baseline is mandatory")
    roots = [Path(value) for value in document["roots"] if isinstance(value, str) and Path(value).is_absolute()]
    if len(roots) != len(document["roots"]):
        fail(api, "FORMAL_BASELINE", "formal-save roots must be explicit absolute paths")
    files = {}
    for row in document["files"]:
        if (not isinstance(row, dict) or not isinstance(row.get("path"), str) or not Path(row["path"]).is_absolute()
                or type(row.get("bytes")) is not int or row["bytes"] < 0
                or not isinstance(row.get("sha256"), str) or not HEX.fullmatch(row["sha256"].lower())):
            fail(api, "FORMAL_BASELINE", "malformed formal-save baseline row")
        key = str(Path(row["path"]).absolute())
        if key.casefold() in files or not any(api.tm_contains(root, Path(key)) for root in roots):
            fail(api, "FORMAL_BASELINE", "duplicate or out-of-root formal-save baseline row")
        files[key.casefold()] = (row["bytes"], row["sha256"].lower())
    return roots, files


def check_formal(api, snapshot, roots, expected):
    actual = {path.casefold(): (row["bytes"], row["sha256"]) for path, row in snapshot["files"].items()
              if any(api.tm_contains(root, Path(path)) for root in roots)}
    if actual != expected:
        fail(api, "FORMAL_SAVES_CHANGED", "formal-save membership or bytes differ from the immutable baseline", "ROLLBACK_FAILED")


def protected_roots(api, args, reader):
    baseline = Path(args.formal_baseline).absolute()
    formal_roots, formal_files = formal_document(api, reader, baseline)
    roots = [path for _, path in api.audit_protected_roots(Path(args.target_mo2), args.audit_hash_budget)]
    roots += [Path(args.target_mo2), Path(args.gen_root), Path(args.materialized_root), api.pandora_root(args.pandora_root), baseline]
    roots += formal_roots
    host_paths = api.toolkit_sibling("generation_host").guard_paths(api, args)
    for host_path in host_paths:
        if any(api.tm_contains(root, host_path) or api.tm_contains(host_path, root) for root in formal_roots):
            fail(api, "HOST_FORMAL_OVERLAP", "host inputs overlap an immutable formal-save root")
    roots += host_paths
    # Preserve the real-user namespaces the recipe might otherwise default to.
    # Missing environment roots are a refusal, not an empty protection list.
    for env in ("LOCALAPPDATA", "TEMP", "USERPROFILE"):
        value = os.environ.get(env)
        if not value or not Path(value).is_absolute():
            fail(api, "PROTECTED_ROOT", "cannot establish real-user " + env + " protection")
    local, temp = (Path(os.environ[key]) for key in ("LOCALAPPDATA", "TEMP"))
    for name in ("Pandora", "Pandora_Engine", "Pandora Behaviour Engine", "Pandora Behaviour Engine+"):
        roots += [local / name, temp / name]
    roots += [temp / ".net", api.documents_dir() / "My Games/Skyrim Special Edition"]
    # All input/evidence files and source producers are protected too.
    roots += list(reader.files)
    return compact_roots(api, roots), formal_roots, formal_files


def source_rights(api, args, source, reader):
    # Archive members carry their receipt mod's rights, including losing providers. Game Data and every other kind still have
    # UNKNOWN rights: even a shadowed or byte-identical row stops the run before any clone or invocation; no rights are granted here.
    game_data = source.get("game_data")
    external = [row for entry in source["receipt"]["entries"] for row in entry["providers"] if row.get("kind", "mod") not in ("mod", "archive")]
    if external or (game_data is not None and game_data.get("external_rows") != 0):
        fail(api, "RIGHTS", "UNKNOWN_RIGHTS: the source holds rows from the game's own Data folder; no rights model exists for them and none is "
                            "granted, so native execution is not invoked", "NEEDS_HUMAN")
    if not args.candidates:
        fail(api, "RIGHTS", "native derivative output requires the exact reviewed source catalogue", "NEEDS_HUMAN")
    installed, _ = reader.document(args.receipt)
    candidates, _ = api.audit_candidates(Path(args.candidates), installed, args.audit_hash_budget)
    catalogue, _ = reader.document(args.candidates)
    api.plan_candidates(catalogue)
    ids = {row["mod_id"] for entry in source["receipt"]["entries"] for row in entry["providers"]}
    result = {}
    for candidate_id in sorted(ids):
        candidate = candidates.get(candidate_id)
        rights = candidate.get("rights") if isinstance(candidate, dict) else None
        if not isinstance(rights, dict) or rights.get("modify") != "allowed" or not rights.get("evidence"):
            fail(api, "RIGHTS", "source candidate lacks bound modification rights: " + candidate_id, "NEEDS_HUMAN")
        api._pv_evidence(rights["evidence"], "native source modification rights", True)
        result[candidate_id] = {"version": candidate["version"], "rights": rights}
    if not result:
        fail(api, "RIGHTS", "no receipt-known mod providers were admitted for native derivative output", "NEEDS_HUMAN")
    reader.recheck()
    return result


def source_bindings(api, args, cin, context, reader):
    toolkit = Path(api.__file__).resolve().parent.parent
    sources = {}
    for rel in PRODUCERS:
        raw = reader.read(toolkit / rel)
        sources[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    bindings = {
        "context_receipt_sha256": context["receipt_sha256"], "context_identity": cin["identity"],
        "source_inventory_sha256": cin["source"]["inventory_sha256"],
        "tool_receipt_sha256": cin["tool"]["receipt_sha256"],
        "recipe_sha256": api.tm_inventory_sha(api.gx_recipe_doc(cin["recipe"], cin.get("host"))),
        "formal_baseline_sha256": hashlib.sha256(reader.read(Path(args.formal_baseline))).hexdigest(),
        "source_modification_rights": source_rights(api, args, cin["source"], reader),
        "execution_policy": {"execution_root": str(Path(args.execution_root).absolute()),
                             "bounds": {key: getattr(args, key) for key in
                                        ("deadline_s", "native_timeout_s", "protection_max_mib", "max_files", "audit_max_files",
                                         "max_hash_mib", "max_copy_mib", "min_free_mib")},
                             "reuse_or_retry_authorized": False},
        "producers": sources,
    }
    if cin.get("host") is not None:
        contracts = api.toolkit_sibling("generation_host")
        bindings["engine_host"] = contracts.reference(api, cin["host"])
        bindings["host_semantic_gaps"] = list(contracts.GAPS)
    game_data, packed = api.gx_source_modes(cin["source"])
    if game_data or packed:
        bindings["source_mode"] = cin["source"]["mode"]
    if game_data:
        bindings.update({"game_data_observation_sha256": cin["source"]["game_data"]["observation_sha256"],
                         "game_data_external_rows": cin["source"]["game_data"]["external_rows"]})
    if packed:
        bindings["packed_inputs_sha256"] = api.tm_inventory_sha(cin["source"]["receipt"]["packed_inputs"])
    return bindings


def admission(api, args, bindings, reader):
    review, _ = reader.document(args.execution_review)
    required = {"schema", "scope", "bindings", "residual_risks", "evidence"}
    if (not isinstance(review, dict) or set(review) != required or review["schema"] != REVIEW
            or review["scope"] != SCOPE or review["bindings"] != bindings
            or review["residual_risks"] != list(RESIDUALS)):
        fail(api, "REVIEW", "execution requires a distinct exact-byte scoped review with every residual risk retained", "NEEDS_HUMAN")
    intake = api.toolkit_sibling("artifact_intake")
    for row in intake.evidence_rows(api, review):
        path = Path(args.execution_review).absolute().parent.joinpath(*intake.relative(api, row["file"]))
        raw = reader.read(path)
        if not raw or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            fail(api, "REVIEW_EVIDENCE", "execution review evidence is empty or changed", "NEEDS_HUMAN")
    return review


def guard(api, args):
    """Protect both reports and the new output root before authorizing any writer."""
    def refuse(_):
        fail(api, "REPORT_GUARD", "execution destinations were not fully admitted")
    args.write_report = refuse
    describe = bool(getattr(args, "describe_admission", False))
    if describe and (args.execute or getattr(args, "inspect_completed", False) or getattr(args, "execution_review", None)):
        fail(api, "ARGS", "review-binding description is read-only and cannot consume a review, inspect a completed run or execute")
    if not describe and not getattr(args, "execution_review", None):
        fail(api, "REVIEW_REQUIRED", "supply --execution-review, or request --describe-admission without it", "NEEDS_HUMAN")
    for key, low, high in (("native_timeout_s", 1, 1800), ("protection_max_mib", 1, MAX_PROTECTION_BYTES >> 20)):
        if type(getattr(args, key, None)) is not int or not low <= getattr(args, key) <= high:
            fail(api, "ARGS", key + " exceeds the fixed bound")
    packed = getattr(args, "packed_inputs", False) is True
    max_packed = getattr(args, "max_packed_mib", None)
    if max_packed is not None and not packed:
        fail(api, "ARGS", "--max-packed-mib requires --packed-inputs")
    if packed and max_packed is None:
        args.max_packed_mib = 256  # persist the effective materializer default, not None; the materializer validates its range
    if getattr(args, "audit_hash_budget", None) is None:
        args.audit_hash_budget = [args.max_hash_mib << 20]
    clone = argparse.Namespace(**vars(args))
    clone.gen_root = args.execution_root
    writer = api.gx_preflight(clone)
    reader = api.toolkit_sibling("artifact_intake").Reader(api, args)
    toolkit = Path(api.__file__).resolve().parent.parent
    for rel in PRODUCERS:
        reader.read(toolkit / rel)
    extras = [Path(args.gen_root), Path(args.formal_baseline)]
    if not describe:
        review, _ = reader.document(args.execution_review)
        intake = api.toolkit_sibling("artifact_intake")
        evidence_paths = [Path(args.execution_review).absolute().parent.joinpath(*intake.relative(api, row["file"]))
                          for row in intake.evidence_rows(api, review)]
        extras += [Path(args.execution_review), *evidence_paths]
    root = Path(args.execution_root).absolute()
    api.ni_named_roots([("--execution-root", str(root))] + [("execution input", str(path)) for path in extras])
    for path in extras:
        if api.tm_contains(root, path) or api.tm_contains(path, root):
            fail(api, "ROOT_OVERLAP", "execution destination overlaps a prepared context or review/protection input")
    protection, _, _ = protected_roots(api, args, reader)
    for path in protection:
        if api.tm_contains(root, path) or api.tm_contains(path, root):
            fail(api, "ROOT_OVERLAP", "execution destination overlaps a protected namespace")
    if args.report:
        report = Path(args.report).absolute()
        for path in extras + protection:
            if api.tm_contains(report, path) or api.tm_contains(path, report):
                fail(api, "REPORT_OVERLAP", "execution report overlaps a protected context or input")
        def write_report(data):
            fresh = argparse.Namespace(**vars(args))
            checked = guard(api, fresh)
            checked(data)
        args.write_report = write_report
    return writer


def write_bytes(api, path, raw, pins):
    if len(raw) > LIMIT:
        fail(api, "METADATA_LIMIT", "execution evidence exceeds the fixed file bound")
    api.tm_write_new(path, raw, pins)
    actual, _ = api.tm_plain_file(path, len(raw), "execution evidence readback", [len(raw)])
    if actual != raw:
        fail(api, "EVIDENCE_DRIFT", "execution evidence readback changed", "ROLLBACK_FAILED")
    return {"name": path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def decode_transport(api, raw, object_only=True):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("nonfinite JSON number")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeError, ValueError, RecursionError):
        fail(api, "TRANSPORT_DOCUMENT", "native transport did not emit one strict UTF-8 JSON document", "ROLLBACK_FAILED")
    if object_only and not isinstance(document, dict):
        fail(api, "TRANSPORT_DOCUMENT", "native transport emitted a non-object document", "ROLLBACK_FAILED")
    return document


def post_controls(api, paths, bits, recipe, ledger, deadline, *, engine_host=False):
    """Only source-modelled JSON serialization and the literal app Engine.log.

    The pinned source rewrites these control files. No changed mod membership,
    priorities, active flags, data/output paths, other settings or payload byte
    is permitted. Preparation's original bytes remain unchanged in its own root.
    """
    settings, _ = api.tm_plain_file(paths["settings"], api.GX_SETTINGS_MAX, "post-native settings", [api.GX_SETTINGS_MAX])
    active, _ = api.tm_plain_file(paths["active"], api.GX_ACTIVE_MAX, "post-native active mods", [api.GX_ACTIVE_MAX])
    if engine_host:
        if settings != bits["settings"]["data"] or active != bits["active"]["data"]:
            fail(api, "HOST_CONTROL_DRIFT", "original host controls must remain byte-exact", "ROLLBACK_FAILED")
        api.gx_verify_app(paths["app"], recipe, len(settings), hashlib.sha256(settings).hexdigest(),
                          [recipe["archive"]["unpacked"] + api.GX_SETTINGS_MAX], deadline, ledger)
        return {"settings": {"before_sha256": bits["settings"]["sha256"], "after": [len(settings), hashlib.sha256(settings).hexdigest()]},
                "active": {"before_sha256": bits["active"]["sha256"], "after": [len(active), hashlib.sha256(active).hexdigest()]},
                "app_diagnostics": {}}
    expected = decode_transport(api, bits["settings"]["data"])
    settings_doc = decode_transport(api, settings)
    variants = [api.plan_json_bytes(expected)]
    expected["app"] = {"theme": 0}  # pinned AppTheme.System default, never a free-form setting allowance
    variants.append(api.plan_json_bytes(expected))
    if api.plan_json_bytes(settings_doc) not in variants:
        fail(api, "SETTINGS_DRIFT", "native execution changed paths or unmodelled settings", "ROLLBACK_FAILED")
    if api.plan_json_bytes(decode_transport(api, active, False)) != api.plan_json_bytes(decode_transport(api, bits["active"]["data"], False)):
        fail(api, "ACTIVE_DRIFT", "native execution changed active mods, order or priorities", "ROLLBACK_FAILED")
    clone = api.gx_clone_recipe(recipe, len(settings), hashlib.sha256(settings).hexdigest())
    diagnostics = {}
    app_log = paths["app"] / "Engine.log"
    if api.ni_lookup(app_log) != "absent":
        if "Engine.log" in clone["inventory_map"]:
            fail(api, "RECIPE_COLLISION", "app diagnostic path collides with a pinned payload file")
        raw, _ = api.tm_plain_file(app_log, METADATA_LIMIT, "app diagnostic log", [METADATA_LIMIT])
        inspect_log(api, raw)
        pair = [len(raw), hashlib.sha256(raw).hexdigest()]
        clone["inventory_map"]["Engine.log"] = pair
        clone["children"][""].add("Engine.log")
        diagnostics["app/Engine.log"] = pair
    proof = api.pd_verify_installed(paths["app"], clone, [recipe["archive"]["unpacked"] + api.GX_SETTINGS_MAX + METADATA_LIMIT], deadline)
    for path, identity in ledger.items():
        if Path(path) == paths["app"]:
            now = ("dir", *proof["proof"]["dir_id"])
        elif api.tm_contains(paths["app"], Path(path)):
            rel = Path(path).relative_to(paths["app"]).as_posix()
            now = proof["proof"]["identities"].get(rel)
        else:
            continue
        if tuple(now or ()) != identity:
            fail(api, "APP_IDENTITY", "native execution replaced a pinned tool-copy entry", "ROLLBACK_FAILED")
    return {"settings": {"before_sha256": bits["settings"]["sha256"], "after": [len(settings), hashlib.sha256(settings).hexdigest()]},
            "active": {"before_sha256": bits["active"]["sha256"], "after": [len(active), hashlib.sha256(active).hexdigest()]},
            "app_diagnostics": diagnostics}


def inspect_log(api, raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        fail(api, "LOG_ENCODING", "native diagnostics are not strict UTF-8", "ROLLBACK_FAILED")
    if ("\x00" in text or re.search(r"^\s*(ERROR|FATAL)\s*:", text, re.M)
            or "CRITICAL FAILURE" in text or "Critical error:" in text or "Update failed" in text):
        fail(api, "NATIVE_DIAGNOSTICS", "native diagnostics contain a failure or unsupported control byte", "ROLLBACK_FAILED")
    return text


def output_diagnostics(api, paths, observation, expected_mods, *, engine_host=False):
    root = paths["output"]
    log_pair, extra = None, []
    if not engine_host or "Engine.log" in observation["inventory"]:
        raw, _ = api.tm_plain_file(root / "Engine.log", METADATA_LIMIT, "native engine log", [METADATA_LIMIT])
        log_pair = [len(raw), hashlib.sha256(raw).hexdigest()]
        if observation["inventory"].get("Engine.log") != log_pair:
            fail(api, "LOG_DRIFT", "native diagnostic bytes changed after output observation", "ROLLBACK_FAILED")
        if not engine_host:
            text = inspect_log(api, raw)
            problems, extra = api.verify_pandora_log(text, [row["name"] for row in expected_mods])
            if problems:
                fail(api, "NATIVE_DIAGNOSTICS", "legacy log lacks expected mod observations", "ROLLBACK_FAILED")
    # Original-host diagnostics never substitute for the typed outcome gate.
    # No desktop NLog configuration/UI completion is claimed.
    previous, _ = api.tm_plain_file(root / "Pandora_Engine/PreviousOutput.txt", METADATA_LIMIT,
                                    "native exported-file registry", [METADATA_LIMIT])
    try:
        lines = previous.decode("utf-8-sig").splitlines()
    except UnicodeError:
        fail(api, "OUTPUT_REGISTRY", "native exported-file registry is not strict UTF-8", "ROLLBACK_FAILED")
    registered = []
    for line in lines:
        path = Path(line)
        if not line or not path.is_absolute() or not api.tm_contains(root, path):
            fail(api, "OUTPUT_REGISTRY", "exported-file registry contains a non-output path", "ROLLBACK_FAILED")
        rel = path.relative_to(root).as_posix()
        api.ni_member(rel, "native exported-file registry")
        if rel not in observation["generated"] or not rel.startswith("meshes/") or not rel.endswith(".hkx"):
            fail(api, "OUTPUT_REGISTRY", "exported-file registry names an unsupported or unobserved artifact", "ROLLBACK_FAILED")
        registered.append(rel)
    expected = {rel for rel in observation["generated"] if rel.startswith("meshes/") and rel.endswith(".hkx")}
    if not expected or len(set(registered)) != len(registered) or set(registered) != expected:
        fail(api, "OUTPUT_REGISTRY", "exported Havok candidate membership is empty, repeated or incomplete", "ROLLBACK_FAILED")
    registry_pair = [len(previous), hashlib.sha256(previous).hexdigest()]
    if observation["inventory"].get("Pandora_Engine/PreviousOutput.txt") != registry_pair:
        fail(api, "OUTPUT_REGISTRY", "exported-file registry changed after output observation", "ROLLBACK_FAILED")
    return {"log": log_pair, "registry": registry_pair,
            "exported_hkx_candidates": sorted(expected), "extra_logged_mod_names": extra,
            "format_qualified": False, "runtime_ready": False}


def inspect_completed(api, args, cin, bindings, reader, protected, formal_roots, formal_files, capture=False):
    """Reobserve a completed private run without spawning, repairing or deleting.

    Exact terminal journal, source bytes, control semantics, copy identities,
    protection snapshots and every output byte are required. This remains an
    unadmitted candidate, not an installation/runtime-success claim.
    """
    contracts = api.toolkit_sibling("generation_host")
    if cin.get("host") is None:
        fail(api, "OUTCOME_REQUIRED", "legacy receipts are historical/unqualified and cannot be captured")
    contracts.recheck(api, cin["host"])
    root = Path(args.execution_root).absolute()
    ancestry = api.gx_ancestry_proof(root)
    pins = ancestry["pins"]
    head = api.gx_layout(root, cin["gid"])
    if api.ni_lookup(head["lock"]) != "absent":
        fail(api, "REPLAY_LOCKED", "an owned/interrupted execution lock is present; nothing is resumed", "ROLLBACK_FAILED")
    metadata_budget, consumed = [16 * LIMIT], {}
    def read(path, limit):
        raw, identity = api.tm_plain_file(path, limit, "completed generation evidence", metadata_budget)
        consumed[str(path)] = (len(raw), hashlib.sha256(raw).hexdigest(), identity)
        return raw
    if read(head["marker"], len(MARKER)) != MARKER:
        fail(api, "REPLAY_MARKER", "not a native execution root")
    raw_receipt = read(head["gid"] / "execution.json", METADATA_LIMIT)
    receipt = decode_transport(api, raw_receipt)
    receipt_sha = hashlib.sha256(raw_receipt).hexdigest()
    required_keys = {"schema", "state", "scope", "gid", "attempt", "bindings", "review", "request", "host", "clone_ledger",
                     "control_normalizations", "diagnostics", "protection_before", "protection_after", "output", "scratch",
                     "source_files", "executed", "authorizes_generation", "generation_ready", "runtime_ready", "accepted",
                     "fully_automated", "gaps", "engine_host", "engine_request", "outcome_evidence", "engine_outcome"}
    if (set(receipt) != required_keys or receipt["schema"] != contracts.EXECUTION or receipt["state"] != contracts.STATE
            or receipt["engine_host"] != contracts.reference(api, cin["host"])
            or receipt["scope"] != SCOPE or receipt["bindings"] != bindings or receipt["gid"] != cin["gid"]
            or not isinstance(receipt["attempt"], str) or not api.GX_ATTEMPT.fullmatch(receipt["attempt"])
            or receipt["executed"] is not True
            or any(receipt[key] is not False for key in ("authorizes_generation", "generation_ready", "runtime_ready", "accepted", "fully_automated"))):
        fail(api, "REPLAY_RECEIPT", "native receipt differs from its admitted source or readiness contract")
    paths = contracts.execution_paths(api.gx_layout(root, cin["gid"], receipt["attempt"]))
    for folder in (paths["state"], paths["gid"], paths["attempt"]):
        api.tm_pin_existing(folder, pins)
    evidence_names = set()
    def bound(row, expected_name):
        if (not isinstance(row, dict) or set(row) != {"name", "bytes", "sha256"} or row["name"] != expected_name
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= LIMIT
                or not isinstance(row["sha256"], str) or not HEX.fullmatch(row["sha256"])):
            fail(api, "REPLAY_BINDING", "malformed native evidence binding")
        evidence_names.add(expected_name)
        raw = read(paths["attempt"] / expected_name, row["bytes"])
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            fail(api, "REPLAY_BINDING", "native evidence bytes changed")
        return raw
    raw_review = bound(receipt["review"], "review.json")
    if raw_review != reader.read(Path(args.execution_review)):
        fail(api, "REPLAY_REVIEW", "completed native review differs from the current exact review")
    raw_request = bound(receipt["request"], "native-request.json")
    request = decode_transport(api, raw_request)
    contracts.validate_native_request(api, request, paths["run"], cin["host"], args.native_timeout_s)
    if api.plan_json_bytes(request) != raw_request:
        fail(api, "REPLAY_REQUEST", "native request is not canonical")
    engine_bytes = bound(receipt["engine_request"], "engine-request.json")
    engine_request = decode_transport(api, engine_bytes)
    contracts.validate_engine_request(api, cin, paths, engine_request, engine_bytes,
                                       [cin["plan"]["info_bytes"] + api.GX_BUILTIN_BUDGET],
                                       time.monotonic() + api.GX_VERIFY_DEADLINE_S)
    if request["engine_request"] != {"path": str(paths["engine_request"]), "bytes": len(engine_bytes), "sha256": hashlib.sha256(engine_bytes).hexdigest()}:
        fail(api, "REPLAY_REQUEST", "native and typed-engine request bindings differ")
    outcome_files = decode_transport(api, bound(receipt["outcome_evidence"], "host-outcome-evidence.json"))
    actual_outcome = contracts.retain_outcome(api, paths, [contracts.EVIDENCE_MAX], time.monotonic() + api.GX_VERIFY_DEADLINE_S)
    if outcome_files != actual_outcome:
        fail(api, "REPLAY_OUTCOME", "retained raw host evidence changed")
    for name, pair in actual_outcome.items():
        if hashlib.sha256(read(paths["outcome"] / name, pair[0])).hexdigest() != pair[1]:
            fail(api, "REPLAY_OUTCOME", "raw host evidence changed while binding it")
    host = decode_transport(api, bound(receipt["host"], "host.json"))
    stdout = bound(host.get("stdout"), "host-stdout.bin")
    if bound(host.get("stderr"), "host-stderr.bin").strip():
        fail(api, "REPLAY_HOST", "outer host stderr contains unmodelled diagnostics")
    native = api.toolkit_sibling("generation_native")
    shell, environment = native.environment(api, paths["run"], engine_host=True)
    expected_argv = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                     "-File", str(Path(api.__file__).resolve().parent.parent / native.WRAPPER),
                     "-RequestPath", str(paths["attempt"] / "native-request.json"), "-RequestSha256", receipt["request"]["sha256"]]
    if (host.get("schema") != "modops.generation-host-observation.v1" or host.get("reason") != "HOST_COMPLETE"
            or type(host.get("exit_code")) is not int or host["exit_code"] != 0 or host.get("argv") != expected_argv
            or host.get("environment") != environment or host.get("working_directory") != str(paths["cwd"])
            or any(host.get(key) is not True for key in ("natural_tree_exit", "process_tree_clean", "stdout_complete", "stderr_complete"))
            or any(host.get(key) is not False for key in ("generation_ready", "runtime_ready", "accepted"))):
        fail(api, "REPLAY_HOST", "host invocation/cleanup evidence is not complete and exact")
    live_limits, usage = host.get("live_limits"), host.get("live_usage_last")
    max_run_bytes = api.gx_need(cin, api.gx_bits(paths, cin))["copy"] + cin["host"]["bytes"] + api.GX_BUNDLE_BYTES + 2 * api.GX_OUTPUT_MAX_BYTES + (1 << 20)
    if (not isinstance(live_limits, dict) or set(live_limits) != {"root", "max_bytes", "min_free_bytes"}
            or live_limits["root"] != str(paths["run"]) or type(live_limits["max_bytes"]) is not int
            or live_limits["max_bytes"] != max_run_bytes or type(live_limits["min_free_bytes"]) is not int
            or not 0 <= live_limits["min_free_bytes"] <= 1 << 40
            or not isinstance(usage, dict) or set(usage) != {"entries", "bytes", "free_bytes"}
            or any(type(value) is not int or value < 0 for value in usage.values())
            or usage["entries"] > 1_000_000 or usage["bytes"] > max_run_bytes or usage["free_bytes"] < live_limits["min_free_bytes"]):
        fail(api, "REPLAY_LIMITS", "native live resource observation is missing or exceeded its bounds")
    output_module = api.toolkit_sibling("generation_output")
    transport = decode_transport(api, stdout)
    output_module.transport_complete(api, transport, receipt["request"]["sha256"],
        paths["host_deployment"] / cin["host"]["manifest"]["entry"],
        ["--request", str(paths["engine_request"]), "--sha256", receipt["engine_request"]["sha256"]], paths["cwd"], environment)
    journal = read(paths["journal"], api.GX_JOURNAL_LIMIT)
    events = [decode_transport(api, line) for line in journal.splitlines()]
    if (not journal.endswith(b"\n") or [row.get("event") for row in events] !=
            ["BEGIN", "STAGED", "NATIVE_INTENT", "OUTPUT_OBSERVED", "COMMITTED"]
            or any(row.get("schema") != "modops.generation-execution-journal.v1" or not isinstance(row.get("at"), str) for row in events)):
        fail(api, "REPLAY_JOURNAL", "execution is interrupted, retained or lacks its exact terminal journal", "ROLLBACK_FAILED")
    facts = [
        {"bindings_sha256": digest(api, bindings), "review_sha256": receipt["review"]["sha256"], "gid": cin["gid"], "attempt": receipt["attempt"]},
        {"request_sha256": receipt["request"]["sha256"], "protection_sha256": receipt["protection_before"]["sha256"]},
        {"request_sha256": receipt["request"]["sha256"]}, {"receipt_sha256": receipt_sha}, {"receipt_sha256": receipt_sha}]
    for event, expected in zip(events, facts):
        if set(event) != {"event", "schema", "at"} | set(expected) or any(event[key] != value for key, value in expected.items()):
            fail(api, "REPLAY_JOURNAL", "execution journal does not bind its completed evidence")
    before = bound(receipt["protection_before"], "protection-before.json")
    after = bound(receipt["protection_after"], "protection-after.json")
    if before != after:
        fail(api, "REPLAY_PROTECTION", "native pre/postflight protected namespaces differ", "ROLLBACK_FAILED")
    end = time.monotonic() + args.deadline_s
    live = tree_snapshot(api, protected, [args.protection_max_mib << 20], end)
    check_formal(api, live, formal_roots, formal_files)
    if api.plan_json_bytes(live) != after:
        fail(api, "REPLAY_PROTECTION", "protected source namespaces changed since native execution", "ROLLBACK_FAILED")
    outcome = output_module.host_complete(api, cin, paths, engine_request, receipt["engine_request"]["sha256"], outcome_files,
                                           host, transport, before == after and api.plan_json_bytes(live) == after,
                                           [2 * contracts.EVIDENCE_MAX], end)
    if outcome != receipt["engine_outcome"]:
        fail(api, "REPLAY_OUTCOME", "fresh typed outcome predicate differs from execution receipt")
    source_files = [{"path": str(path), "bytes": len(value[0]), "sha256": hashlib.sha256(value[0]).hexdigest()}
                    for path, value in sorted(reader.files.items(), key=lambda pair: str(pair[0]))]
    if receipt["source_files"] != source_files:
        fail(api, "REPLAY_SOURCE", "native source/evidence membership changed")
    ledger_doc = decode_transport(api, bound(receipt["clone_ledger"], "clone-ledger.json"))
    bits = api.gx_bits(paths, cin)
    files = {paths["app"].joinpath(*rel.split("/")) for rel in cin["recipe"]["inventory_map"]}
    files |= {paths["settings"], paths["stub"], paths["active"], paths["marker"]}
    files |= {paths["data"].joinpath(*rel.split("/")) for rel in cin["source"]["inventory"]}
    dirs = {root, paths["state"], paths["gid"], paths["attempt"], paths["run"]}
    dirs |= {paths["run"].joinpath(*rel.split("/")) for rel in api.GX_RUN_DIRS}
    dirs |= {paths["app"].joinpath(*rel.split("/")) for rel in cin["recipe"]["dirs"]}
    dirs |= {paths["data"].joinpath(*rel.split("/")) for rel in cin["plan"]["dirs"]}
    host_files, host_dirs = contracts.staged_members(api, cin["host"], paths)
    files |= host_files
    dirs |= host_dirs
    if set(ledger_doc) != {str(path) for path in files | dirs}:
        fail(api, "REPLAY_LEDGER", "clone creation ledger membership is not exact")
    ledger = {}
    for path, row in ledger_doc.items():
        if (not isinstance(row, list) or len(row) != 3 or row[0] != ("file" if Path(path) in files else "dir")
                or any(type(value) is not int or value < 0 for value in row[1:])):
            fail(api, "REPLAY_LEDGER", "malformed clone creation identity")
        ledger[path] = tuple(row)
    api.gx_roots_proof(paths, pins, ledger, ancestry["dev"])
    api.gx_exact_names(paths["run"], (*api.GX_RUN_CHILDREN, "host"), "completed run")
    api.gx_exact_names(paths["game"], (api.GX_STUB_NAME, "Data"), "completed isolated game")
    controls = post_controls(api, paths, bits, cin["recipe"], ledger, end, engine_host=True)
    contracts.verify_staged(api, cin["host"], paths, ledger, end)
    if controls != receipt["control_normalizations"]:
        fail(api, "REPLAY_CONTROLS", "native control-file normalization evidence changed")
    data = api.tm_verify_tree(paths["data"], cin["source"]["inventory"], [sum(pair[0] for pair in cin["source"]["inventory"].values())],
                              max_entries=args.max_files, deadline=end)
    for rel, identity in data["identities"].items():
        if tuple(identity) != ledger[str(paths["data"].joinpath(*rel.split("/")))]:
            fail(api, "REPLAY_CLONE", "an input-copy identity changed")
    if api.gx_plain_entry(paths["stub"], "file", 0) != ledger[str(paths["stub"])]:
        fail(api, "REPLAY_CLONE", "isolated game stub changed identity")
    observed = output_module.collect(api, paths["output"], {api.GX_ACTIVE_REL: controls["active"]["after"]}, cin,
                                     [2 * api.GX_OUTPUT_MAX_BYTES + api.GX_TABLE_BUDGET], end)
    if api.plan_json_bytes(observed) != bound(receipt["output"], "output-observation.json"):
        fail(api, "REPLAY_OUTPUT", "generated output membership or bytes changed")
    mods = api.gx_expected_mods(cin["plan"], paths["data"], [api.GX_META_BUDGET], end)
    if output_diagnostics(api, paths, observed, mods, engine_host=True) != receipt["diagnostics"]:
        fail(api, "REPLAY_DIAGNOSTICS", "native diagnostics or export registry changed")
    scratch = tree_snapshot(api, [paths[name] for name in ("cwd", "temp", "home", "bundle")], [api.GX_OUTPUT_MAX_BYTES], end)
    if api.plan_json_bytes(scratch) != bound(receipt["scratch"], "scratch-observation.json"):
        fail(api, "REPLAY_SCRATCH", "native scratch namespace changed")
    if receipt["gaps"] != api.gx_context_gaps(cin["source"]) + list(RESIDUALS) + observed["gaps"] + list(contracts.GAPS):
        fail(api, "REPLAY_GAPS", "native receipt erased or changed retained input/output gaps")
    api.gx_exact_names(root, (api.GENERATION_MARKER_NAME, api.GX_STATE_NAME), "completed execution root")
    api.gx_exact_names(paths["state"], (cin["gid"],), "completed state")
    api.gx_exact_names(paths["gid"], (receipt["attempt"], "execution.json"), "completed identity")
    api.gx_exact_names(paths["outcome"], contracts.OUTCOME_FILES, "completed host outcome")
    api.gx_exact_names(paths["attempt"], evidence_names | {"journal.jsonl", "run", "engine-outcome"}, "completed evidence")
    reader.recheck()
    contracts.recheck(api, cin["host"])
    for path, (size, sha, identity) in consumed.items():
        api.tm_deadline_check(end)
        raw, current = api.tm_plain_file(Path(path), size, "completed evidence recheck", metadata_budget)
        if current != identity or len(raw) != size or hashlib.sha256(raw).hexdigest() != sha:
            fail(api, "REPLAY_DRIFT", "native evidence changed during read-only inspection")
    api.tm_check_pins(pins)
    section = api.report().sections.setdefault("generation_execution", {})
    section.update({"state": "HOST_SEQUENCE_REOBSERVED_OUTPUT_UNQUALIFIED", "receipt": str(paths["gid"] / "execution.json"),
                    "receipt_sha256": receipt_sha, "executed": False, "native_replayed": False,
                    "generation_ready": False, "runtime_ready": False, "accepted": False, "fully_automated": False,
                    "gaps": receipt["gaps"]})
    if capture:
        return {"receipt": receipt, "receipt_sha256": receipt_sha, "paths": paths, "observation": observed,
                "cin": cin, "bindings": bindings, "reader": reader, "protected": protected, "evidence_bindings": dict(consumed),
                "engine_outcome": outcome}
    api.report().human("GENERATOR_OUTPUT_UNADMITTED", "completed output reobserved without native replay; format/rights/package/runtime admission remains separate")
    print("run-generation-context: HOST_SEQUENCE_REOBSERVED_OUTPUT_UNQUALIFIED; no native replay, repair or installation")
    return 0


def historical_inspection(api, args):
    """Read only the bounded legacy receipt namespace; NO completion proof.

    Old producer identities need not match today's source identity to be reported
    as historical. No context is upgraded and no source is returned for packages.
    """
    root = Path(args.execution_root).absolute()
    api.tm_plain_chain(root)
    api.gx_exact_names(root, (api.GENERATION_MARKER_NAME, api.GX_STATE_NAME), "historical execution root")
    raw_marker, _ = api.tm_plain_file(root / api.GENERATION_MARKER_NAME, len(MARKER), "historical marker", [len(MARKER)])
    if raw_marker != MARKER:
        fail(api, "HISTORICAL_MARKER", "not a marked legacy execution root")
    state = root / api.GX_STATE_NAME
    api.tm_plain_chain(state)
    api.gx_plain_entry(state, "dir")
    gids = api.tm_list_names(state, 2)
    if len(gids) != 1 or not api.GX_GID.fullmatch(gids[0]):
        fail(api, "HISTORICAL_NAMESPACE", "historical receipt namespace is ambiguous")
    gdir = state / gids[0]
    api.tm_plain_chain(gdir)
    raw, _ = api.tm_plain_file(gdir / "execution.json", METADATA_LIMIT, "historical execution receipt", [METADATA_LIMIT])
    doc = decode_transport(api, raw)
    keys = {"schema", "state", "scope", "gid", "attempt", "bindings", "review", "request", "host", "clone_ledger",
            "control_normalizations", "diagnostics", "protection_before", "protection_after", "output", "scratch",
            "source_files", "executed", "authorizes_generation", "generation_ready", "runtime_ready", "accepted", "fully_automated", "gaps"}
    if (set(doc) != keys or doc["schema"] != RECEIPT or doc["state"] != "BUILT_UNVERIFIED" or doc["gid"] != gids[0]
            or doc["scope"] != SCOPE or not isinstance(doc["attempt"], str) or not api.GX_ATTEMPT.fullmatch(doc["attempt"])
            or any(doc[k] is not False for k in ("authorizes_generation", "generation_ready", "runtime_ready", "accepted", "fully_automated"))):
        fail(api, "HISTORICAL_SCHEMA", "legacy inspection cannot relabel or qualify another receipt variant")
    api.gx_exact_names(gdir, (doc["attempt"], "execution.json"), "historical identity")
    api.report().sections["generation_execution"].update({"state": "HISTORICAL_OUTCOME_UNQUALIFIED", "authorizes_generation": False,
        "receipt_sha256": hashlib.sha256(raw).hexdigest(), "native_replayed": False, "evidence_reverified": False})
    print("run-generation-context: HISTORICAL_OUTCOME_UNQUALIFIED; receipt metadata only, no completion or package authority")
    return 0


def run(api, args, *, capture=False):
    """Separate owned-copy transaction. No write to the input context/tool/MO2.

    Reusing any execution root is refused, including completed roots. Inspection
    and artifact admission are separate read-only consumers, never native replay.
    """
    section = api.report().sections.setdefault("generation_execution", {})
    section.update({"executed": False, "generation_ready": False, "runtime_ready": False,
                    "accepted": False, "fully_automated": False, "state": "PREFLIGHT"})
    contracts = api.toolkit_sibling("generation_host")
    if not contracts.paired(api, args) and (args.execute or capture):
        fail(api, "AUTHORITATIVE_PRODUCER", "legacy execution/capture has no authoritative outcome producer; no native launch or package admission")
    process_guard(api)
    root = Path(args.execution_root).absolute()
    inspecting = bool(getattr(args, "inspect_completed", False))
    if inspecting and args.execute:
        fail(api, "ARGS", "completed-output inspection cannot request native execution")
    if not inspecting and api.ni_lookup(root) != "absent":
        fail(api, "ROOT_EXISTS", "execution root already exists; it is never repaired, deleted or executed again", "ROLLBACK_FAILED")
    if inspecting and not contracts.paired(api, args):
        return historical_inspection(api, args)
    reader = api.toolkit_sibling("artifact_intake").Reader(api, args)
    for name in ("receipt", "plan", "candidates", "admission"):
        if getattr(args, name, None):
            reader.read(Path(getattr(args, name)))
    recipe = api.pd_recipe()
    tool = api.gx_tool(api.pandora_root(args.pandora_root), recipe)
    source = api.gx_source(args)
    engine_host = contracts.select(api, args, reader)
    cin = api.gx_inputs(tool, source, recipe, args.max_files, native_output_expectations=True, engine_host=engine_host)
    context = api.gx_prepare(cin, args.gen_root, execute=False, run_deadline_s=args.deadline_s)
    if context["state"] != "READY" or context["journal_tail"] is not None:
        fail(api, "CONTEXT", "execution requires a fully committed, replay-verified preparation context; nothing is repaired")
    bindings = source_bindings(api, args, cin, context, reader)
    section["required_bindings"] = bindings
    if getattr(args, "describe_admission", False):
        protected, formal_roots, formal_files = protected_roots(api, args, reader)
        for path in protected:
            if api.tm_contains(root, path) or api.tm_contains(path, root):
                fail(api, "ROOT_OVERLAP", "planned execution root overlaps a newly bound protected namespace")
        before = tree_snapshot(api, protected, [args.protection_max_mib << 20], time.monotonic() + args.deadline_s)
        check_formal(api, before, formal_roots, formal_files)
        reader.recheck()
        section.update({"state": "REVIEW_REQUIRED", "scope": SCOPE, "required_review_schema": REVIEW,
                        "required_residual_risks": list(RESIDUALS), "protection_observation_sha256": digest(api, before),
                        "authorizes_generation": False, "retained_input_gaps": api.gx_context_gaps(cin["source"])})
        api.report().human("GENERATOR_EXECUTION_REVIEW_REQUIRED", "exact source/destination/bound facts described; no review/evidence was invented and no execution path was created")
        print("run-generation-context: REVIEW_REQUIRED; read-only binding description, not an approval or native invocation")
        return 0
    review = admission(api, args, bindings, reader)
    review_sha256 = hashlib.sha256(reader.read(Path(args.execution_review))).hexdigest()
    protected, formal_roots, formal_files = protected_roots(api, args, reader)
    for path in protected:
        if api.tm_contains(root, path) or api.tm_contains(path, root):
            fail(api, "ROOT_OVERLAP", "execution root overlaps a newly bound protected namespace")
    if inspecting:
        return inspect_completed(api, args, cin, bindings, reader, protected, formal_roots, formal_files, capture=capture)
    deadline = time.monotonic() + args.deadline_s
    protection_budget = [args.protection_max_mib << 20]
    before = tree_snapshot(api, protected, protection_budget, deadline)
    check_formal(api, before, formal_roots, formal_files)
    if protection_budget[0] < sum(row["bytes"] for row in before["files"].values()):
        fail(api, "PROTECTION_LIMIT", "the shared protection budget cannot cover the mandatory postflight")
    reader.recheck()
    section.update({"state": "SCOPED_INPUTS_BOUND", "scope": SCOPE,
                    "review_sha256": review_sha256, "protection_sha256": digest(api, before),
                    "retained_input_gaps": api.gx_context_gaps(cin["source"])})
    if not args.execute:
        api.report().skipped = True
        print("run-generation-context: check-only; scoped bytes observed; no path created and no native execution")
        return 0
    native = api.toolkit_sibling("generation_native")
    outputs = api.toolkit_sibling("generation_output")
    toolkit = Path(api.__file__).resolve().parent.parent
    if api.gx_longest_path(root, recipe, source["inventory"]) > api.GX_PATH_MAX:
        fail(api, "PATH_LIMIT", "the complete private execution layout exceeds the Windows path bound")
    proof = api.gx_ancestry_proof(root)
    pins, ledger = proof["pins"], {}
    attempt = "a" + uuid.uuid4().hex[:8]
    paths = contracts.execution_paths(api.gx_layout(root, cin["gid"], attempt))
    bits = api.gx_bits(paths, cin)
    need = api.gx_need(cin, bits)
    host_bytes = cin["host"]["bytes"]
    if need["copy"] + host_bytes > args.max_copy_mib << 20:
        fail(api, "COPY_LIMIT", "asset/Data and distinct host clones exceed the copy budget")
    if max(api.pd_units(str(paths["host_deployment"].joinpath(*rel.split("/")))) for rel in cin["host"]["manifest"]["inventory"]) > api.GX_PATH_MAX:
        fail(api, "PATH_LIMIT", "complete host deployment exceeds the canonical Windows path bound")
    max_run_bytes = need["copy"] + host_bytes + api.GX_BUNDLE_BYTES + 2 * api.GX_OUTPUT_MAX_BYTES + (1 << 20)
    api.gx_space(root, max_run_bytes, args.min_free_mib << 20)
    owned, started, complete, phase = None, False, False, "CREATE"
    # All failures after exclusive root creation retain the entire attempt. No
    # rollback operation can touch a source, formal save or unknown file.
    try:
        root_identity = api.gx_mkdir_owned(root, pins, ledger)
        api.gx_write_owned(paths["marker"], MARKER, ledger, pins, deadline)
        owned = api.gx_lock_create(paths, cin, pins, [api.GX_META_BUDGET])
        for folder in (paths["state"], paths["gid"], paths["attempt"]):
            api.gx_mkdir_owned(folder, pins, ledger)
        journal_pins = list(pins)
        def event(name, **values):
            api.gx_journal_append(paths["journal"], {"schema": "modops.generation-execution-journal.v1",
                "event": name, "at": api.utc_now(), **values}, journal_pins, create_new=(name == "BEGIN"))
        event("BEGIN", bindings_sha256=digest(api, bindings), review_sha256=review_sha256, gid=cin["gid"], attempt=attempt)
        before_binding = write_bytes(api, paths["attempt"] / "protection-before.json", api.plan_json_bytes(before), journal_pins)
        review_binding = write_bytes(api, paths["attempt"] / "review.json", reader.read(Path(args.execution_review)), journal_pins)
        phase = "CLONE"
        built = api.gx_populate(paths, cin, bits, need, ledger, pins, proof["dev"], [need["total"]],
                        [args.max_copy_mib << 20], deadline, args.min_free_mib << 20)
        contracts.stage(api, cin["host"], paths, ledger, pins, deadline,
                        [(args.max_copy_mib << 20) - need["copy"]], args.min_free_mib << 20)
        reader.recheck()
        process_guard(api)
        api.gx_lock_check(*owned, pins, [api.GX_META_BUDGET])
        ledger_binding = write_bytes(api, paths["attempt"] / "clone-ledger.json", api.plan_json_bytes(ledger), journal_pins)
        engine_request = contracts.request(api, cin, paths, uuid.uuid4().hex,
                                            [cin["plan"]["info_bytes"] + api.GX_BUILTIN_BUDGET], deadline)
        engine_bytes = api.plan_json_bytes(engine_request)
        engine_binding = write_bytes(api, paths["engine_request"], engine_bytes, journal_pins)
        request = contracts.native_request(api, cin["host"], paths, engine_binding, args.native_timeout_s)
        request_bytes = api.plan_json_bytes(request)
        request_path = paths["attempt"] / "native-request.json"
        request_binding = write_bytes(api, request_path, request_bytes, journal_pins)
        event("STAGED", request_sha256=request_binding["sha256"], protection_sha256=before_binding["sha256"])
        host, postflight = None, None
        outcome_budget = [4 * contracts.EVIDENCE_MAX]
        # Pins precede child creation, encompass both jobs' cleanup and the
        # independent unconditional postflight, and are hashed through handles.
        with native.producer_pins(api, toolkit, paths, request_path, request_bytes, cin["host"]) as producer_lease:
            phase = "NATIVE_INTENT"
            api.tm_deadline_check(deadline)
            event("NATIVE_INTENT", request_sha256=request_binding["sha256"])
            started = True
            section["executed"] = None
            producer_lease["release_allowed"] = False
            try:
                host = native.invoke(api, toolkit, paths["run"], request_path, request_bytes, args.native_timeout_s,
                                     max_run_bytes, args.min_free_mib << 20, engine_host=cin["host"], producer_locked=True)
                producer_lease["release_allowed"] = host.get("process_tree_clean") is True
                phase = "RAW_EVIDENCE"
                stdout_binding = write_bytes(api, paths["attempt"] / "host-stdout.bin", host["stdout"], journal_pins)
                stderr_binding = write_bytes(api, paths["attempt"] / "host-stderr.bin", host["stderr"], journal_pins)
                host_metadata = {key: value for key, value in host.items() if key not in ("stdout", "stderr")}
                host_metadata.update({"stdout": stdout_binding, "stderr": stderr_binding})
                host_binding = write_bytes(api, paths["attempt"] / "host.json", api.plan_json_bytes(host_metadata), journal_pins)
                outcome_files = contracts.retain_outcome(api, paths, outcome_budget, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
                outcome_binding = write_bytes(api, paths["attempt"] / "host-outcome-evidence.json", api.plan_json_bytes(outcome_files), journal_pins)
            finally:
                # Always runs even if transport/host evidence is malformed.
                phase = "POSTFLIGHT"
                end = time.monotonic() + api.GX_VERIFY_DEADLINE_S
                after = tree_snapshot(api, protected, protection_budget, end)
                postflight = write_bytes(api, paths["attempt"] / "protection-after.json", api.plan_json_bytes(after), journal_pins)
                check_formal(api, after, formal_roots, formal_files)
                if after != before:
                    fail(api, "PROTECTED_CHANGED", "a protected namespace changed during native execution", "ROLLBACK_FAILED")
                reader.recheck()
                process_guard(api)
                api.gx_lock_check(*owned, pins, [api.GX_META_BUDGET])
                controls = post_controls(api, paths, bits, recipe, ledger, end, engine_host=True)
                contracts.verify_staged(api, cin["host"], paths, ledger, end)
                contracts.recheck(api, cin["host"])
        if (host is None or host["reason"] != "HOST_COMPLETE" or host["exit_code"] != 0 or host["stderr"].strip()
                or any(host[key] is not True for key in ("natural_tree_exit", "process_tree_clean", "stdout_complete", "stderr_complete"))):
            fail(api, "HOST_FAILED", "raw host evidence was retained; bounded native host did not complete cleanly", "ROLLBACK_FAILED")
        document = decode_transport(api, host["stdout"])
        _, native_env = native.environment(api, paths["run"], engine_host=True)
        expected_argv = ["--request", str(paths["engine_request"]), "--sha256", engine_binding["sha256"]]
        outputs.transport_complete(api, document, request_binding["sha256"], paths["host_deployment"] / cin["host"]["manifest"]["entry"],
                                   expected_argv, paths["cwd"], native_env)
        outcome = outputs.host_complete(api, cin, paths, engine_request, engine_binding["sha256"], outcome_files,
                                         host, document, after == before, outcome_budget, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
        section["executed"] = True
        phase = "OUTPUT_OBSERVATION"
        end = time.monotonic() + api.GX_VERIFY_DEADLINE_S
        # Retain every admitted payload/input byte; only the explicitly modelled
        # JSON serialization and literal diagnostic file may differ in this copy.
        api.gx_roots_proof(paths, pins, ledger, proof["dev"])
        api.gx_exact_names(paths["run"], (*api.GX_RUN_CHILDREN, "host"), "private execution run")
        api.gx_exact_names(paths["game"], (api.GX_STUB_NAME, "Data"), "private execution game")
        controls = post_controls(api, paths, bits, recipe, ledger, end, engine_host=True)
        contracts.verify_staged(api, cin["host"], paths, ledger, end)
        data_proof = api.tm_verify_tree(paths["data"], source["inventory"],
                                       [sum(pair[0] for pair in source["inventory"].values())], max_entries=args.max_files, deadline=end)
        for rel, identity in data_proof["identities"].items():
            if tuple(identity) != ledger.get(str(paths["data"].joinpath(*rel.split("/")))):
                fail(api, "CLONE_IDENTITY", "native execution replaced an admitted input-copy entry", "ROLLBACK_FAILED")
        if api.gx_plain_entry(paths["stub"], "file", 0) != ledger[str(paths["stub"])]:
            fail(api, "CLONE_IDENTITY", "native execution replaced the isolated game stub", "ROLLBACK_FAILED")
        observation = outputs.collect(api, paths["output"], {api.GX_ACTIVE_REL: controls["active"]["after"]}, cin,
                                      [2 * api.GX_OUTPUT_MAX_BYTES + api.GX_TABLE_BUDGET], end)
        diagnostics = output_diagnostics(api, paths, observation, built["mods"], engine_host=True)
        scratch = tree_snapshot(api, [paths[name] for name in ("cwd", "temp", "home", "bundle")], [api.GX_OUTPUT_MAX_BYTES], end)
        scratch_binding = write_bytes(api, paths["attempt"] / "scratch-observation.json", api.plan_json_bytes(scratch), journal_pins)
        observation_binding = write_bytes(api, paths["attempt"] / "output-observation.json", api.plan_json_bytes(observation), journal_pins)
        reader.recheck()
        evidence_bindings = [before_binding, postflight, review_binding, request_binding, host_binding,
                             stdout_binding, stderr_binding, observation_binding, scratch_binding, ledger_binding, engine_binding, outcome_binding]
        api.gx_exact_names(paths["outcome"], contracts.OUTCOME_FILES, "terminal host evidence")
        api.gx_exact_names(paths["attempt"], ["run", "journal.jsonl", "engine-outcome"] + [row["name"] for row in evidence_bindings],
                           "private execution evidence")
        metadata_budget = [8 * LIMIT]
        for row in evidence_bindings:
            raw, _ = api.tm_plain_file(paths["attempt"] / row["name"], row["bytes"], "final execution evidence", metadata_budget)
            if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
                fail(api, "EVIDENCE_DRIFT", "execution evidence changed before the manifest commit", "ROLLBACK_FAILED")
        api.gx_exact_names(root, (api.GENERATION_MARKER_NAME, api.GX_LOCK_NAME, api.GX_STATE_NAME), "execution root")
        api.gx_exact_names(paths["state"], (cin["gid"],), "execution state")
        api.gx_exact_names(paths["gid"], (attempt,), "execution identity")
        final_outcome = outputs.host_complete(api, cin, paths, engine_request, engine_binding["sha256"], outcome_files,
                                               host, document, after == before, outcome_budget, end)
        if final_outcome != outcome:
            fail(api, "OUTCOME_DRIFT", "typed completion evidence changed before receipt publication", "ROLLBACK_FAILED")
        contracts.recheck(api, cin["host"])
        receipt = {"schema": contracts.EXECUTION, "state": contracts.STATE, "scope": SCOPE,
                   "engine_host": contracts.reference(api, cin["host"]), "engine_request": engine_binding,
                   "outcome_evidence": outcome_binding, "engine_outcome": outcome,
                   "gid": cin["gid"], "attempt": attempt, "bindings": bindings, "review": review_binding,
                   "request": request_binding, "host": host_binding, "clone_ledger": ledger_binding,
                   "control_normalizations": controls, "diagnostics": diagnostics,
                   "protection_before": before_binding,
                   "protection_after": postflight, "output": observation_binding, "scratch": scratch_binding,
                   "source_files": [{"path": str(path), "bytes": len(value[0]), "sha256": hashlib.sha256(value[0]).hexdigest()}
                                    for path, value in sorted(reader.files.items(), key=lambda pair: str(pair[0]))],
                   "executed": True, "authorizes_generation": False, "generation_ready": False,
                   "runtime_ready": False, "accepted": False, "fully_automated": False,
                   "gaps": api.gx_context_gaps(cin["source"]) + list(RESIDUALS) + observation["gaps"] + list(contracts.GAPS)}
        phase = "COMMIT"
        receipt_bytes = api.plan_json_bytes(receipt)
        event("OUTPUT_OBSERVED", receipt_sha256=hashlib.sha256(receipt_bytes).hexdigest())
        final = write_bytes(api, paths["gid"] / "execution.json", receipt_bytes, journal_pins)
        event("COMMITTED", receipt_sha256=final["sha256"])
        complete = True
        section.update({"state": contracts.STATE, "receipt": str(paths["gid"] / "execution.json"),
                        "receipt_sha256": final["sha256"], "output": observation_binding, "gaps": receipt["gaps"]})
    except BaseException as exc:
        section.update({"state": "RETAINED", "phase": phase, "execution_attempted": started, "root": str(root)})
        if "event" in locals():
            try:
                event("RETAINED", phase=phase, code=getattr(exc, "code", type(exc).__name__))
            except (OSError, api.ModopsError):
                section["journal_retention_unrecorded"] = True
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        fail(api, "RETAINED", "private attempt retained at " + phase + ": " + getattr(exc, "code", type(exc).__name__), "ROLLBACK_FAILED")
    finally:
        if owned is not None and not api.gx_lock_release(*owned, (root, root_identity)):
            section["state"] = "RETAINED"
            fail(api, "LOCK_LEFT", "execution ownership changed; the lock was left in place", "ROLLBACK_FAILED")
    if complete:
        api.report().human("GENERATOR_OUTPUT_UNADMITTED", "private native output is retained; format/rights/package admission and runtime qualification remain separate")
        print("run-generation-context: HOST_SEQUENCE_COMPLETE_OUTPUT_UNQUALIFIED; no output installed or trial activated")
    return 0
