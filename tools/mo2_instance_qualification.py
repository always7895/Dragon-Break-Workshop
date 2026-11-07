"""S5a instance inspection and closed, externally observed qualification evidence.

No provisioning, staging or consent writer lives here; the only probe is the closed B2 owned-job adapter.
Inspection is read-only. Receipt publication is exclusive and guarded separately.
"""
from __future__ import annotations

import argparse
from functools import wraps
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import time

if "_modops_api" in globals():
    api = _modops_api  # private path loader supplies the exact calling toolkit API
else:
    import modops as api

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "config/mo2-instance.schema.json"
SCHEMA_SHA256 = "703bc5d193db6332d2e550bfabdb68d6a31aa819622b709316a9d7ed07f63af9"
JSON_LIMIT = 64 << 20
TERMINALS = {
    "QUALIFIED": (0, "S5A_QUALIFIED"),
    "HARD_STOP": (1, "S5A_HARD_STOP"),
    "NOT_QUALIFIED": (2, "S5A_NOT_QUALIFIED"),
    "UNKNOWN": (2, "S5A_UNKNOWN"),
    "NEEDS_OWNER_ACTION": (3, "S5A_NEEDS_OWNER_ACTION"),
    "DEFER": (4, "S5A_DEFER"),
    "AUTONOMY_DISABLED": (2, "AUTONOMY_DISABLED"),
    "STOPPED": (1, "STOPPED"),
}
VFS_TO_QUALIFICATION = {"NOT_RUN": "UNKNOWN", **{s: s for s in TERMINALS}}
ROOT_CHILDREN = ("downloads", "mods", "profiles", "overwrite")
PROTECTION_PAIRS = ("game", "real_mo2", "formal", "nxm_ini", "nxm_registry")
LIST_NAMES = ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt")
INI_NAMES = ("Skyrim.ini", "SkyrimPrefs.ini")
VFS_FIXTURE_MOD = "S5aProbeFixture"
VFS_SENTINEL_BYTES = b"modops.s5a.vfs-sentinel.v1\n"


class Mo2QualificationError(Exception):
    def __init__(self, code, detail, *, status="NOT_QUALIFIED"):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


def need(condition, code, detail="evidence cannot be proven", *, status="NOT_QUALIFIED"):
    if not condition:
        raise Mo2QualificationError(code, detail, status=status)


def canonical(value):
    # JSON has no tuples, non-string keys, floats or Python's bool-as-int coercion.
    def check(item, depth=0):
        need(depth <= 64, "JSON_DEPTH")
        if type(item) is dict:
            need(all(type(k) is str for k in item), "JSON_KEY")
            for child in item.values():
                check(child, depth + 1)
        elif type(item) is list:
            for child in item:
                check(child, depth + 1)
        else:
            need(item is None or type(item) in (str, int, bool), "JSON_TYPE")
    check(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def seal(value):
    body = {k: v for k, v in value.items() if k != "sha256"}
    return dict(body, sha256=digest(body))


def decode(raw, *, canonical_only=False):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            need(key not in result, "JSON_DUPLICATE")
            result[key] = value
        return result
    def invalid(_):
        raise Mo2QualificationError("JSON_NUMBER", "floats and non-finite numbers are refused")
    try:
        need(len(raw) <= JSON_LIMIT, "JSON_LIMIT")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                           parse_float=invalid, parse_constant=invalid)
        encoded = canonical(value)
        need(not canonical_only or encoded == raw, "JSON_NONCANONICAL")
        return value
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Mo2QualificationError("JSON_INVALID", "invalid bounded UTF-8 JSON") from exc


def plain_read(path, limit=JSON_LIMIT):
    """Reuse the dedicated reader, adding complete ancestry and stable-handle checks."""
    path = Path(path)
    need(api._dedicated_chain(path.parent) is not None, "PATH_ANCESTRY")
    try:
        before = os.lstat(path)
        data = api._dedicated_plain_file(path, limit)
        after = os.lstat(path)
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
             (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "FILE_CHANGED")
        return data
    except (OSError, ValueError) as exc:
        raise Mo2QualificationError("FILE_UNREADABLE", "plain, stable, single-link file required") from exc


def load_json(path, *, canonical_only=False):
    return decode(plain_read(path), canonical_only=canonical_only)


def schema_bundle():
    raw = plain_read(SCHEMA_PATH, 1 << 20)
    need(hashlib.sha256(raw).hexdigest() == SCHEMA_SHA256, "SCHEMA_DRIFT")
    return decode(raw)


def _equal(a, b):
    return type(a) is type(b) and a == b


def validate_document(value, definition="input", *, self_hash=True):
    """Closed stdlib validator for the shipped draft-2020-12 subset, plus semantics."""
    bundle = schema_bundle()
    need(definition in bundle["$defs"], "SCHEMA_DEFINITION")
    canonical(value)

    def walk(item, rule, where, depth=0):
        need(depth <= 64, "SCHEMA_DEPTH", where)
        if "$ref" in rule:
            target = rule["$ref"]
            need(target.startswith("#/$defs/"), "SCHEMA_REFERENCE")
            name = target.removeprefix("#/$defs/")
            walk(item, bundle["$defs"][name], where, depth + 1)
            if name in ("rel", "inventory_path"):
                member(item, inventory=name == "inventory_path")
            elif name == "path":
                absolute(item)
        for keyword in ("allOf", "anyOf", "oneOf"):
            if keyword not in rule:
                continue
            matches = 0
            for branch in rule[keyword]:
                try:
                    walk(item, branch, where, depth + 1)
                    matches += 1
                except Mo2QualificationError:
                    pass
            need(matches == len(rule[keyword]) if keyword == "allOf" else
                 matches == 1 if keyword == "oneOf" else matches > 0, "SCHEMA_COMBINATION", where)
        if "type" in rule:
            allowed = rule["type"] if type(rule["type"]) is list else [rule["type"]]
            kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
            need(any(type(item) is kinds[k] for k in allowed), "SCHEMA_TYPE", where)
        if "const" in rule:
            need(_equal(item, rule["const"]), "SCHEMA_CONST", where)
        if "enum" in rule:
            need(any(_equal(item, e) for e in rule["enum"]), "SCHEMA_ENUM", where)
        if type(item) is dict:
            properties = rule.get("properties", {})
            need(set(rule.get("required", ())) <= item.keys(), "SCHEMA_REQUIRED", where)
            if rule.get("additionalProperties") is False:
                need(item.keys() <= properties.keys(), "SCHEMA_EXTRA", where)
            for key in item.keys() & properties.keys():
                walk(item[key], properties[key], where + "." + key, depth + 1)
        elif type(item) is list:
            need(rule.get("minItems", 0) <= len(item) <= rule.get("maxItems", 200000), "SCHEMA_ITEMS", where)
            if "items" in rule:
                for i, child in enumerate(item):
                    walk(child, rule["items"], where + "[" + str(i) + "]", depth + 1)
        elif type(item) is str:
            need(rule.get("minLength", 0) <= len(item) <= rule.get("maxLength", JSON_LIMIT), "SCHEMA_LENGTH", where)
            if "pattern" in rule:
                need(re.fullmatch(rule["pattern"], item) is not None, "SCHEMA_PATTERN", where)
        elif type(item) is int:
            need(rule.get("minimum", item) <= item <= rule.get("maximum", item), "SCHEMA_BOUND", where)
    walk(value, bundle["$defs"][definition], definition)
    if self_hash and type(value) is dict and "schema" in value and "sha256" in value:
        need(seal(value) == value, "SELF_HASH", status="HARD_STOP")
    if definition in ("input", "intent", "journal"):
        rows = value.get("skse_files", value.get("file_plan", []))
        destinations = [r["destination"].casefold() for r in rows]
        need(len(set(destinations)) == len(destinations), "DESTINATION_COLLISION")
        need(not any(a.startswith(b + "/") for a in destinations for b in destinations if a != b), "DESTINATION_COLLISION")
    if definition == "inventory_entry":
        need((value["kind"] == "DIRECTORY" and value["bytes"] is None and value["sha256"] is None)
             or (value["kind"] == "FILE" and type(value["bytes"]) is int and value["sha256"] is not None), "INVENTORY_KIND")
    if definition == "snapshot":
        entries = value["entries"]
        paths = [e["path"] for e in entries]
        need(paths == sorted(paths, key=lambda p: (p.casefold(), p)) and len(set(p.casefold() for p in paths)) == len(paths), "SNAPSHOT_ORDER")
        for entry in entries:
            need((entry["kind"] == "DIRECTORY" and entry["bytes"] is None and entry["sha256"] is None)
                 or (entry["kind"] == "FILE" and type(entry["bytes"]) is int and entry["sha256"] is not None), "INVENTORY_KIND")
        need(value["hashed_bytes"] == sum(e["bytes"] or 0 for e in entries), "SNAPSHOT_BYTES")
        need(value["inventory_sha256"] == digest({"target_identity": value["target_identity"], "entries": entries}), "SNAPSHOT_INVENTORY")
    if definition == "recovery":
        need((value["exit_code"], value["status"], value["code"]) in
             ((0, "RECOVERED", "RECOVERED"), (1, "HARD_STOP", "HARD_STOP"), (4, "DEFER", "DEFER")), "RECOVERY_TERMINAL", status="HARD_STOP")
        if value["status"] == "RECOVERED":
            need(value["restored_journal_sha256"] is not None and value["post_snapshot_sha256"] is not None, "RECOVERY_EVIDENCE", status="HARD_STOP")
    if definition == "cli":
        need(value["status"] != "QUALIFIED" or value["bindings"] is not None
             and value["qualification_receipt_sha256"] is not None, "CLI_QUALIFICATION", status="HARD_STOP")
        need(value["status"] != "NEEDS_OWNER_ACTION" or value["owner_action_sha256"] is not None,
             "OWNER_ACTION_MISSING", status="HARD_STOP")
    return value


def member(value, *, inventory=False):
    need(type(value) is str and value and not re.search(r'[<>:"\\|?*\x00-\x1f\x7f]', value), "PATH_MEMBER")
    for part in value.split("/"):
        base = part.split(".", 1)[0].upper()
        need(part and part not in (".", "..") and part == part.rstrip(" .") and not re.search(r"~[0-9]", part)
             and base not in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
             and not re.fullmatch(r"(?:COM|LPT)[1-9¹²³]", base), "PATH_MEMBER")
        need(inventory or re.fullmatch(r"[A-Za-z0-9_.+() -]+", part), "PATH_MEMBER")
    return value


def absolute(value):
    need(type(value) is str and re.fullmatch(r"[A-Za-z]:\\.+", value) is not None and len(value) <= 240, "PATH_ABSOLUTE")
    member(value[3:].replace("\\", "/"), inventory=True)
    need(not any(c in value for c in ("%", "$")), "PATH_UNRESOLVED")
    return Path(value)


def same(a, b):
    return str(PureWindowsPath(a)).casefold() == str(PureWindowsPath(b)).casefold()


def validate_instance_doc(doc):
    validate_document(doc)
    name = doc["profile"]["name"]
    member(name)
    need(name.rsplit(" -nm-", 1)[0] == doc["trial_id"], "PROFILE_TRIAL_ID")
    need(api.check_mod_name(name) == name, "PROFILE_NAME")
    root, roots = doc["instance"]["root"], doc["roots"]
    need(same(roots["base"], root), "ROOT_LAYOUT")
    for name in ROOT_CHILDREN:
        need(same(roots[name], str(PureWindowsPath(root) / name)), "ROOT_LAYOUT")
    profile = str(PureWindowsPath(roots["profiles"]) / doc["profile"]["name"])
    need(same(doc["profile"]["root"], profile) and same(roots["profile_ini"], profile)
         and same(roots["saves"], str(PureWindowsPath(profile) / "saves")), "PROFILE_LOCAL_ROOTS")
    need(doc["bindings"]["schema_sha256"] == SCHEMA_SHA256, "SCHEMA_DRIFT")
    return doc


def load_instance_doc(path):
    return validate_instance_doc(load_json(path))


def file_manifest(folder, names):
    rows = []
    for name in names:
        raw = plain_read(folder / name, 16 << 20)
        rows.append({"path": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    return rows


def strict_ini(raw):
    try:
        rows = api._dedicated_parse_ini(raw)
    except (ValueError, UnicodeError) as exc:
        raise Mo2QualificationError("INI_INVALID", "strict QSettings INI required") from exc
    found = {}
    for section, key, values in rows:
        full = (key if section.casefold() == "general" else section + "/" + key).casefold().replace("\\", "/")
        need(full not in found, "INI_REPEATED_KEY")
        found[full] = values
    return found


class Observers:
    """Real read-only adapters; tests replace external admission/OS observations only."""
    def __init__(self, context):
        self.context = validate_document(context, "context")

    def formal(self):
        ap = api.toolkit_sibling("autopilot")
        return ap.FormalSaves(api.DEDICATED_TOOLKIT_ROOT, Path(self.context["formal_baseline"]), check=lambda: None)

    def path(self, path):
        return api.toolkit_sibling("autopilot").toolchain_module()._local_module("path_preflight").inspect_path(path, suffix_units=0)

    def selected(self):
        # verify_selected_plan's drift path writes invalidation. Reuse its read-only
        # source/inventory validators instead: inspection must never append evidence.
        tc, au = api.toolkit_sibling("autopilot").toolchain_module(), api.toolkit_sibling("autonomy")
        root, owner, request, proposal, chain = tc._selected_context(api, self.context["selected_run"])
        need(all(api.ni_lookup(root / n) == "absent" for n in (".seal-intent", ".execution-intent")), "PENDING_INTENT", status="HARD_STOP")
        tc.verify_selected_owner_sources(api, root, request, proposal, owner)
        graph = tc.resolve_selected_closure(api, request, proposal)
        provision = tc._selected_verify_inventory(api, root, graph)
        completed = tc._selected_read(root / "sealed-chain.json")
        sealed = tc._selected_read(root / "plan-seal.json")
        need(au.lifecycle_problem(completed) is None and len(completed) == 7 and completed[:5] == chain
             and all(r["status"] == "COMPLETE" for r in completed)
             and completed[5]["evidence_sha256"] == tc._selected_digest(provision)
             and completed[6]["evidence_sha256"] == tc._selected_digest(sealed), "PLAN_SEALED")
        expected = {"schema": "modops.plan-seal.v1", "run_id": owner["run_id"], "trial_id": owner["trial_id"],
                    "owner_sha256": owner["sha256"], "predecessor_sha256": completed[5]["sha256"],
                    "request_sha256": owner["request_sha256"], "proposal": proposal, "bindings": owner["bindings"],
                    "graph": graph, "provision": provision, "runtime_accepted": False, "authority": "LOCAL_TOOLCHAIN_ONLY"}
        need(sealed == expected, "PLAN_SEAL_DRIFT")
        return sealed, completed

    def runtime(self):
        return api.toolkit_sibling("hardware_inventory").load_matrix()


def read_reference(reference):
    validate_document(reference, "reference")
    raw = plain_read(absolute(reference["path"]))
    need(hashlib.sha256(raw).hexdigest() == reference["sha256"], "REFERENCE_DRIFT", status="HARD_STOP")
    return decode(raw)


def directory(path, observers):
    path = absolute(str(path))
    observers.path(path)
    chain = api._dedicated_chain(path)
    need(chain is not None and chain and same(chain[-1][0], path), "PATH_ANCESTRY")
    try:
        st = os.lstat(path)
        need(stat.S_ISDIR(st.st_mode) and not api._acq_is_link(st) and st.st_ino, "ROOT_KIND")
        need(not getattr(st, "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000), "ROOT_CLOUD")
    except OSError as exc:
        raise Mo2QualificationError("ROOT_UNREADABLE", "derived root must exist") from exc
    return {"path": str(path), "identity": api.dedicated_root_id(path)}


def _inspect(instance_doc, observers):
    doc = validate_instance_doc(instance_doc)
    context = validate_document(observers.context, "context")
    root = absolute(doc["instance"]["root"])
    bindings = doc["bindings"]
    try:
        active = bool(api.toolkit_sibling("autopilot").owner_processes())
    except Exception as exc:
        raise Mo2QualificationError("ACTIVITY_UNKNOWN", "owner activity could not be observed", status="DEFER") from exc
    need(not active, "OWNER_ACTIVE", "owner activity precedes save inspection", status="DEFER")
    formal = observers.formal()
    need(formal.configured and formal.verify()["status"] == "PASS", "FORMAL_SAVE_PROTECTION_FAILED", status="HARD_STOP")
    need(hashlib.sha256(formal.raw).hexdigest() == bindings["formal_saves_sha256"], "FORMAL_BASELINE_DRIFT", status="HARD_STOP")
    need(same(api.DEFAULT_MO2, doc["real_mo2_root"]) and same(Path(api.GAME_DATA).parent, doc["game_root"]), "CONFIGURED_ROOT_DRIFT")
    # Separate every writable root before reading its INI, marker or inventory.
    protected = [doc["real_mo2_root"], doc["game_root"], *formal.roots]
    for path in (root, *map(Path, doc["roots"].values())):
        need(not any(api.dedicated_overlap(path, other) for other in protected), "PROTECTED_ROOT_OVERLAP")
    check = api.dedicated_check(root)
    if not check["ok"]:
        failure = check["failure"]
        raise Mo2QualificationError(failure["code"], failure["detail"],
                                    status="HARD_STOP" if failure["row"] == "U1" else "NOT_QUALIFIED")
    marker = api.dedicated_marker_read(root)
    marker_raw = plain_read(root.joinpath(*api.DEDICATED_MARKER))
    need(hashlib.sha256(marker_raw).hexdigest() == doc["instance"]["marker_sha256"], "ORIGINAL_MARKER_DRIFT")
    original = read_reference(context["original_marker"])
    need(context["original_marker"]["sha256"] == doc["instance"]["marker_sha256"] and original == marker, "ORIGINAL_MARKER_REQUIRED")
    need(marker["root_id"] == doc["instance"]["root_id"] == api.dedicated_root_id(root), "INSTANCE_IDENTITY")
    provision = read_reference(context["provisioning"])
    keys = {"schema", "source", "dest", "dest_root_id", "list_files_sha256", "started_utc", "finished_utc", "file_count", "total_bytes", "portable_txt_sha256"}
    need(type(provision) is dict and set(provision) == keys and provision["schema"] == "modops.qs0a-copy-record.v1", "PROVISIONING_RECEIPT")
    need(same(provision["dest"], root) and same(provision["source"], doc["real_mo2_root"])
         and provision["dest_root_id"] == marker["root_id"], "PROVISIONING_IDENTITY")
    copied = read_reference(context["copy_inventory"])
    need(type(copied) is dict and type(copied.get("files")) is list, "PROVISIONING_INVENTORY")
    rows = copied["files"]
    need(0 < len(rows) <= 4096 and digest(rows) == copied.get("files_sha256") == provision["list_files_sha256"], "PROVISIONING_INVENTORY")
    seen = set()
    for row in rows:
        need(type(row) is dict and set(row) == {"path", "bytes", "sha256"}, "PROVISIONING_INVENTORY")
        member(row["path"], inventory=True)
        need(type(row["bytes"]) is int and 0 <= row["bytes"] <= 1 << 30 and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), "PROVISIONING_INVENTORY")
        need(row["path"].casefold() not in seen, "PROVISIONING_INVENTORY")
        seen.add(row["path"].casefold())
    need(type(provision["file_count"]) is int and provision["file_count"] == len(rows)
         and type(provision["total_bytes"]) is int and provision["total_bytes"] == sum(r["bytes"] for r in rows), "PROVISIONING_INVENTORY")
    portable = hashlib.sha256(plain_read(root / "portable.txt", 1 << 20)).hexdigest()
    need(portable == doc["instance"]["portable_sha256"] == marker["portable_sha256"] == provision["portable_txt_sha256"], "PORTABLE_DRIFT")
    roots = {name: directory(Path(path), observers) for name, path in doc["roots"].items()}
    unique = [roots[n]["identity"] for n in ROOT_CHILDREN]
    need(len({tuple(i) for i in unique}) == 4, "ROOT_IDENTITY_COLLISION")
    for i, name in enumerate(ROOT_CHILDREN):
        for other in ROOT_CHILDREN[i + 1:]:
            need(not api.dedicated_overlap(roots[name]["path"], roots[other]["path"]), "ROOT_ALIAS")
    need(not api.dedicated_overlap(doc["roots"]["evidence"], root), "EVIDENCE_ROOT_OVERLAP")
    profile = directory(Path(doc["profile"]["root"]), observers)
    need(roots["saves"]["identity"] != profile["identity"], "PROFILE_LOCAL_ROOTS")
    with os.scandir(root / "profiles") as entries:
        names = [e.name for e in entries]
    need(names == [doc["profile"]["name"]], "SHARED_TRIAL_MOD_ROOT")
    # Complete P16 already verifies every installed mod/profile receipt. Require
    # this profile's original installation proof too, not merely its presence.
    install_base = root / "modops" / "new-installs"
    proofs = []
    if api.ni_lookup(install_base) == "present":
        directory(install_base, observers)
        with os.scandir(install_base) as entries:
            for index, entry in enumerate(entries):
                need(index < 256, "INSTALL_RECEIPT_LIMIT")
                proof = api._dedicated_receipt_proof(root, install_base, entry.name)
                if proof is not None:
                    proofs.append(proof)
    need(len(proofs) == 1 and proofs[0][0] == doc["profile"]["name"], "PROFILE_PROVISIONING_REQUIRED")
    raw_ini = plain_read(root / "ModOrganizer.ini", 1 << 20)
    strict_ini(raw_ini)
    need(same(api.tm_game_data_parse_ini(raw_ini), doc["game_root"]), "GAME_PATH_DRIFT")
    settings_raw = plain_read(Path(doc["profile"]["root"]) / "settings.ini", 1 << 20)
    settings = strict_ini(settings_raw)
    need(settings.get("localsaves") == ["true"] and settings.get("localsettings") == ["true"], "PROFILE_LOCAL_SETTINGS")
    profile_lists = file_manifest(Path(doc["profile"]["root"]), LIST_NAMES)
    profile_inis = file_manifest(Path(doc["profile"]["root"]), INI_NAMES)
    program = api.dedicated_program_manifest(root)
    need(program == marker["program"] and program["sha256"] == bindings["mo2_program_manifest_sha256"], "PROGRAM_PIN_DRIFT")
    copied_by_path = {r["path"]: r for r in rows}
    need(all(copied_by_path.get(r["path"]) == r for r in program["files"]), "PROVISIONING_PROGRAM_DRIFT")
    usvfs = [r for r in program["files"] if PureWindowsPath(r["path"]).name.casefold().startswith("usvfs")]
    extensions = [r for r in program["files"] if r["path"].casefold().startswith("plugins/")]
    need(usvfs and digest(usvfs) == bindings["usvfs_inventory_sha256"], "USVFS_PIN_DRIFT")
    need(digest(extensions) == bindings["mo2_extension_inventory_sha256"], "EXTENSION_PIN_DRIFT")
    sealed, chain = observers.selected()
    need(sealed["run_id"] == doc["run_id"] and sealed["trial_id"] == doc["trial_id"], "PLAN_TRIAL_BINDING")
    need(digest(sealed) == bindings["plan_sha256"] and digest(sealed["provision"]) == bindings["toolchain_receipt_sha256"], "S5_SEAL_BINDING")
    for key in ("policy_sha256", "amendment_sha256", "consent_sha256"):
        need(sealed["bindings"][key] == bindings[key], "S5_BINDING_DRIFT")
    need(sealed["bindings"]["formal_baseline_sha256"] == bindings["formal_saves_sha256"], "S5_BINDING_DRIFT")
    tools = [t for t in sealed["graph"]["tools"] if any(r["file"].casefold() == "modorganizer.exe" for r in t["outputs"])]
    need(len(tools) == 1 and tools[0]["version"] == "2.5.2", "S5_MO2_UNPINNED")
    admitted = {r["file"]: {"path": r["file"], "bytes": r["bytes"], "sha256": r["sha256"]} for r in tools[0]["outputs"]}
    need(all(admitted.get(r["path"]) == r for r in program["files"]), "S5_PROGRAM_UNPINNED")
    runtime_rows = [r for r in observers.runtime()["games"] if digest(r) == bindings["runtime_row_sha256"]]
    need(len(runtime_rows) == 1 and runtime_rows[0]["status"] == "QUALIFIED"
         and runtime_rows[0]["executable_sha256"] == bindings["game_executable_sha256"], "S1B_RUNTIME_UNPINNED")
    need(hashlib.sha256(plain_read(Path(doc["game_root"]) / "SkyrimSE.exe", 512 << 20)).hexdigest() == bindings["game_executable_sha256"], "GAME_EXECUTABLE_DRIFT")
    need(sealed["proposal"]["binding"]["runtime_row_sha256"] == bindings["runtime_row_sha256"], "S5_RUNTIME_DRIFT")
    need(formal.verify()["status"] == "PASS", "FORMAL_SAVE_PROTECTION_FAILED", status="HARD_STOP")
    observed = seal({"schema": "modops.mo2-instance-observation.v1", "run_id": doc["run_id"], "trial_id": doc["trial_id"],
        "instance_doc_sha256": digest(doc), "bindings": bindings, "provisioning_sha256": context["provisioning"]["sha256"],
        "original_marker_sha256": context["original_marker"]["sha256"], "roots": roots, "profile": profile,
        "ini_sha256": hashlib.sha256(raw_ini).hexdigest(), "profile_settings_sha256": hashlib.sha256(settings_raw).hexdigest(),
        "profile_lists_sha256": digest(profile_lists), "profile_inis_sha256": digest(profile_inis),
        "program_sha256": program["sha256"], "predecessor_sha256": chain[-1]["sha256"]})
    return validate_document(observed, "instance_observation")


def inspect_first_run(instance_doc, observers):
    """Return a bound observation, never QUALIFIED; all adapters are read-only."""
    try:
        return _inspect(instance_doc, observers)
    except Mo2QualificationError:
        raise
    except Exception as exc:
        code = getattr(exc, "code", "INSPECTION_UNPROVEN")
        if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", code):
            code = "INSPECTION_UNPROVEN"
        status = "HARD_STOP" if getattr(exc, "terminal", None) == "HARD_STOP" else "NOT_QUALIFIED"
        raise Mo2QualificationError(code, "required read-only observation failed", status=status) from exc


class Evidence:
    """Digest-addressed files, re-read each time; bounded, canonical and no aliases."""
    def __init__(self, index):
        need(type(index) is dict and len(index) <= 4096, "EVIDENCE_INDEX")
        self.index, self.bytes, self.deadline = index, 0, time.monotonic() + 120
        for key, path in index.items():
            need(re.fullmatch(r"[0-9a-f]{64}", key) is not None, "EVIDENCE_INDEX")
            absolute(path)

    def raw(self, sha):
        need(sha in self.index, "EVIDENCE_MISSING", status="UNKNOWN")
        need(time.monotonic() <= self.deadline, "EVIDENCE_LIMIT", status="HARD_STOP")
        raw = plain_read(self.index[sha])
        self.bytes += len(raw)
        need(self.bytes <= 256 << 20, "EVIDENCE_LIMIT", status="HARD_STOP")
        return raw

    def document(self, sha, definition=None):
        raw = self.raw(sha)
        doc = decode(raw, canonical_only=True)
        need((seal(doc) == doc and doc["sha256"] == sha) if type(doc) is dict and "schema" in doc and "sha256" in doc
             else hashlib.sha256(raw).hexdigest() == sha, "REFERENCE_DRIFT", status="HARD_STOP")
        return validate_document(doc, definition) if definition else doc

    def payload(self, sha):
        raw = self.raw(sha)
        need(hashlib.sha256(raw).hexdigest() == sha, "REFERENCE_DRIFT", status="HARD_STOP")
        return raw


def protection_ok(protection, evidence, *, allow_absent=False):
    """Compare immutable receipts by digest, time-varying inventories by stable evidence fields."""
    stable_fields = ("target_root", "target_identity", "entries", "hashed_bytes",
                     "inventory_sha256", "complete")
    for pair in PROTECTION_PAIRS:
        before, after = protection[pair + "_before"], protection[pair + "_after"]
        if before is None or after is None:
            if allow_absent and before is None and after is None:
                continue
            return False
        if pair in ("game", "real_mo2"):
            if before not in evidence.index or after not in evidence.index:
                return False
            old_doc = evidence.document(before)
            new_doc = evidence.document(after)
            if not all(old_doc.get(key) == new_doc.get(key) for key in stable_fields):
                return False
        elif before != after:
            return False
    return True


def _bound(receipt, doc):
    need(all(receipt[k] == doc[k] for k in ("run_id", "trial_id", "bindings"))
         and receipt["instance_doc_sha256"] == digest(doc), "RECEIPT_BINDING", status="HARD_STOP")



# S5a-B2: the fixed parent of the owned VFS probe. No caller supplies a
# command, executable, arguments, environment or a configurable time budget.
# Test patches replace the native/OS observers, never the production argv.
def verify_vfs_receipt(instance_doc, observation, vfs_receipt, evidence_index):
    """Require the complete S5a VFS receipt and all digest-addressed evidence."""
    doc = validate_instance_doc(instance_doc)
    need(type(observation) is dict, "VFS_OBSERVATION_UNKNOWN", status="HARD_STOP")
    receipt = validate_document(vfs_receipt, "vfs")
    _checked_vfs(receipt, doc, observation, Evidence(evidence_index))
    return receipt


def _vfs_protected_state(doc, observers):
    """Full read-only inventory; never skip a subtree or infer a registry value."""
    stage = api.skse_stage_module()
    def tree(path):
        record = stage.snapshot_game_root(path)
        need(record["complete"] is True, "VFS_INVENTORY_INCOMPLETE", status="HARD_STOP")
        return record
    def one(path):
        state = api.ni_lookup(path)
        need(state in ("present", "absent"), "VFS_INVENTORY_UNKNOWN", status="HARD_STOP")
        if state == "absent":
            return {"state": "ABSENT", "sha256": None}
        raw = plain_read(path, 1 << 20)
        return {"state": "PRESENT", "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw)}
    def registry():
        import winreg  # read-only; no registry create/set/delete anywhere
        names = (
            (winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm"),
            (winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm\shell\open\command"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\nxm\UserChoice"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Classes\nxm"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Classes\nxm\shell\open\command"),
            (winreg.HKEY_CLASSES_ROOT, r"nxm"),
            (winreg.HKEY_CLASSES_ROOT, r"nxm\shell\open\command"),
        )
        rows = []
        for hive, name in names:
            for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                item = {"hive": "HKCU" if hive == winreg.HKEY_CURRENT_USER else
                        "HKLM" if hive == winreg.HKEY_LOCAL_MACHINE else "HKCR",
                        "path": name, "view": "32" if view == winreg.KEY_WOW64_32KEY else "64"}
                try:
                    with winreg.OpenKey(hive, name, 0, winreg.KEY_READ | view) as key:
                        subcount, nvals, _ = winreg.QueryInfoKey(key)
                        need(subcount <= 512 and nvals <= 512, "VFS_NXM_REGISTRY_LIMIT", status="HARD_STOP")
                        item["status"] = "PRESENT"
                        values = []
                        for i in range(nvals):
                            n, v, kind = winreg.EnumValue(key, i)
                            need(type(v) in (str, int, bytes) and len(n) <= 256
                                 and (type(v) is int or len(v) <= 8192), "VFS_NXM_REGISTRY_LIMIT", status="HARD_STOP")
                            # Binary representations are serialized only as hashes;
                            # no secrets or arbitrary third-party registry value bytes.
                            values.append({"name": n, "kind": kind,
                                           "value_sha256": hashlib.sha256(v if type(v) is bytes
                                            else str(v).encode("utf-8")).hexdigest()})
                        item["values"] = sorted(values, key=lambda r: (r["name"].casefold(), r["name"]))
                        # Whole subtree grammar: registration may be on a subkey.
                        item["subkeys"] = sorted((winreg.EnumKey(key, i) for i in range(subcount)), key=str.casefold)
                except FileNotFoundError:
                    item["status"] = "ABSENT"
                except OSError as exc:
                    raise Mo2QualificationError("VFS_NXM_REGISTRY_UNKNOWN", "read-only NXM registration unavailable",
                                                status="HARD_STOP") from exc
                rows.append(item)
        return rows

    formal = observers.formal()
    need(formal.configured and formal.verify()["status"] == "PASS"
         and hashlib.sha256(formal.raw).hexdigest() == doc["bindings"]["formal_saves_sha256"],
         "VFS_FORMAL_PROTECTION", status="HARD_STOP")
    return {
        "game": tree(doc["game_root"]),
        "real_mo2": tree(doc["real_mo2_root"]),
        "formal": {"baseline_sha256": hashlib.sha256(formal.raw).hexdigest(),
                   "status": "UNCHANGED"},
        "nxm_ini": {"real": one(Path(doc["real_mo2_root"]) / "nxmhandler.ini"),
                    "dedicated": one(Path(doc["instance"]["root"]) / "nxmhandler.ini")},
        "nxm_registry": registry(),
    }


def _vfs_expected_fixture(doc):
    """A unique, enabled fixture exists ONLY in owned trial mods; not Data."""
    modlist = plain_read(Path(doc["profile"]["root"]) / "modlist.txt", 16 << 20)
    try:
        lines = modlist.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError as exc:
        raise Mo2QualificationError("VFS_MODLIST_UNREADABLE",
                                    "strict fixture modlist required") from exc
    need(lines.count("+" + VFS_FIXTURE_MOD) == 1,
         "VFS_FIXTURE_NOT_ENABLED", status="NOT_QUALIFIED")
    mods = Path(doc["roots"]["mods"])
    need(api._dedicated_chain(mods) is not None, "VFS_MOD_ROOT", status="HARD_STOP")
    with os.scandir(mods) as listing:
        names = [item.name for item in listing]
    need(len(names) <= 4096 and len({x.casefold() for x in names}) == len(names),
         "VFS_FIXTURE_MODS_AMBIGUOUS", status="HARD_STOP")
    need(sum(name.casefold() == VFS_FIXTURE_MOD.casefold() for name in names) == 1,
         "VFS_FIXTURE_MOD_MISSING", status="NOT_QUALIFIED")
    for name in names:
        target = mods / name / "S5aProbe/sentinel.txt"
        state = api.ni_lookup(target)
        need(state in ("present", "absent"), "VFS_FIXTURE_PATH_UNKNOWN", status="HARD_STOP")
        need(name.casefold() == VFS_FIXTURE_MOD.casefold() or state == "absent",
             "VFS_FIXTURE_MULTIPLE", status="NOT_QUALIFIED")
    overwrite = Path(doc["roots"]["overwrite"])
    ow_target = overwrite / "S5aProbe/sentinel.txt"
    ow_state = api.ni_lookup(ow_target)
    need(ow_state in ("present", "absent"), "VFS_FIXTURE_PATH_UNKNOWN", status="HARD_STOP")
    need(ow_state == "absent", "VFS_FIXTURE_MULTIPLE", status="NOT_QUALIFIED")
    fixture = mods / VFS_FIXTURE_MOD / "S5aProbe/sentinel.txt"
    need(plain_read(fixture, 1 << 20) == VFS_SENTINEL_BYTES,
         "VFS_FIXTURE_BYTES", status="NOT_QUALIFIED")
    return hashlib.sha256(VFS_SENTINEL_BYTES).hexdigest()


def _vfs_pin_plan(doc_path, doc):
    toolkit = Path(__file__).resolve().parents[1]
    need(same(Path(doc_path).parent, Path(doc["roots"]["evidence"])),
         "VFS_INSTANCE_DOC_LOCATION", status="HARD_STOP")
    entries = [
        ("wrapper", toolkit / "scripts/runtime/Invoke-Mo2Tool.ps1", "mo2_tool_script_sha256"),
        ("skyrim_qa", toolkit / "scripts/runtime/SkyrimQa.ps1", "skyrim_qa_script_sha256"),
        ("probe", toolkit / "scripts/runtime/Probe-Mo2Vfs.ps1", "probe_script_sha256"),
        ("instance_doc", Path(doc_path), None),
    ]
    result = []
    for label, path, binding in entries:
        need(path.is_absolute() and api._dedicated_chain(path.parent) is not None,
             "VFS_PIN_PATH", status="HARD_STOP")
        raw = plain_read(path, 1 << 20)
        sha = hashlib.sha256(raw).hexdigest()
        need(binding is None or sha == doc["bindings"][binding],
             "VFS_SCRIPT_DRIFT", status="HARD_STOP")
        result.append({"label": label, "path": str(path),
                       "size": len(raw), "sha256": sha})
    need(result[-1]["sha256"] == hashlib.sha256(plain_read(doc_path, 1 << 20)).hexdigest(),
         "VFS_INSTANCE_DRIFT", status="HARD_STOP")
    return result


def _vfs_outputs_absent(doc):
    evidence = Path(doc["roots"]["evidence"])
    for name in ("vfs-producer.json", "vfs-native-outcome.json",
                 "vfs.json", "vfs.json.started", "vfs.json.error"):
        need(api.ni_lookup(evidence / name) == "absent",
             "VFS_OUTPUT_COLLISION", "an output is occupied or unreadable", status="NOT_QUALIFIED")


def run_owned_vfs_probe(instance_doc_path, observations):
    """Bounded S5a owned probe; no arbitrary command/argv and no real game writes.

    Only the real observed-launch guard may start the fixed native producer.
    This function does not grant qualification: the returned receipt must still
    pass verify_vfs_receipt, stage proof, the checked-tree pin and consent.
    """
    doc = load_instance_doc(instance_doc_path)
    need(type(observations) is dict and set(observations) == {"observers", "evidence", "receipt"},
         "VFS_OBSERVATIONS", status="HARD_STOP")
    observers = observations["observers"]
    current = inspect_first_run(doc, observers)
    evidence = Evidence(observations["evidence"])
    _complete_bindings(doc, evidence, observers)  # before any native start
    need(api.ni_lookup(Path(doc["game_root"]) / "Data/S5aProbe/sentinel.txt") == "absent",
         "VFS_PHYSICAL_SENTINEL", status="NOT_QUALIFIED")
    _vfs_outputs_absent(doc)
    try:
        handler = api.nxmhandler_error(doc["instance"]["root"])
    except Exception as exc:
        raise Mo2QualificationError("VFS_NXM_HANDLER_UNKNOWN",
                                    "NXM state could not be observed",
                                    status="NOT_QUALIFIED") from exc
    need(handler == 2, "VFS_NXM_PREFLIGHT", status="NOT_QUALIFIED")
    pinned_sentinel_sha256 = _vfs_expected_fixture(doc)
    pins = _vfs_pin_plan(instance_doc_path, doc)
    import subprocess
    shell = Path(api.WINDOWS_DIR) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    need(hashlib.sha256(plain_read(shell, 64 << 20)).hexdigest() ==
         doc["bindings"]["powershell_executable_sha256"],
         "VFS_SYSTEM_POWERSHELL", status="HARD_STOP")
    # No callable, tool name, unbounded argument or shell string from the caller.
    argv = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
            "Bypass", "-File", pins[0]["path"], "-InstanceDoc",
            str(instance_doc_path), "-InstanceDocSha256", pins[3]["sha256"],
            "-Out", str(Path(doc["roots"]["evidence"]) / "vfs-producer.json")]
    output_dir = Path(doc["roots"]["evidence"])
    # Only one sealed native module is allowed; the development runner is excluded.
    import importlib.util
    native_path = Path(__file__).resolve().with_name("trial_qa_native.py")
    spec = importlib.util.spec_from_file_location("_modops_s5a_native_owned", native_path)
    need(spec is not None and spec.loader is not None, "VFS_NATIVE_MODULE", status="HARD_STOP")
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    au = api.toolkit_sibling("autonomy")
    ap = api.toolkit_sibling("autopilot")
    def activity():
        return bool(ap.owner_processes())
    def formal_state():
        formal = observers.formal()
        return ("UNCHANGED" if formal.configured and formal.verify()["status"] == "PASS"
                and hashlib.sha256(formal.raw).hexdigest() == doc["bindings"]["formal_saves_sha256"]
                else "CHANGED")
    def stopped():
        home = au._local_appdata()
        need(home is not None, "VFS_STOP_UNKNOWN", status="HARD_STOP")
        state = api.ni_lookup(home / "SkyrimModOps" / "autopilot.stop")
        need(state in ("present", "absent"), "VFS_STOP_UNKNOWN", status="HARD_STOP")
        return state != "absent"
    def dispatch():
        _vfs_outputs_absent(doc)
        before = _vfs_protected_state(doc, observers)
        _vfs_outputs_absent(doc)
        identity = api.dedicated_root_id(doc["instance"]["root"])
        need(identity == doc["instance"]["root_id"], "VFS_ROOT_IDENTITY", status="HARD_STOP")
        owner = native.NativeSession(os.urandom(16).hex())
        outcome = None
        repin = None
        closed = None
        producer_started = False
        try:
            try:
                owner.acquire()
                owner.pin_inputs(pins, per_file_limit=1 << 20, total_limit=4 << 20,
                                 deadline_seconds=60)
                # Deliberately avoid inherited untracked config/local settings.
                producer_started = True
                outcome = owner.run_producer(
                    argv, str(Path(__file__).resolve().parents[1]),
                    environment_overrides={
                        "MODOPS_LOCAL_SETTINGS": str(output_dir / "unconfigured-settings.json"),
                        "MODOPS_MO2_ROOT": None,
                    },
                    timeout_seconds=150, settle_seconds=60,
                    stdout_limit=1 << 20, stderr_limit=1 << 20)
                repin = owner.recheck_pins(reread=True, deadline_seconds=60)
            finally:
                closed = owner.close()
            # Even a failed or interrupted native producer is retained BEFORE
            # its result is classified. This is never a qualification receipt.
            native_bytes = canonical({"schema": "modops.s5a-vfs-native-outcome.v1",
                                      "outcome": outcome, "pin_recheck": repin,
                                      "close": closed})
            with (output_dir / "vfs-native-outcome.json").open("xb") as stream:
                stream.write(native_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            need(plain_read(output_dir / "vfs-native-outcome.json", 8 << 20) == native_bytes,
                 "VFS_NATIVE_EVIDENCE_DRIFT", status="HARD_STOP")
            need(type(outcome) is dict and native.progression_blockers(outcome) == []
                 and outcome["root_exit_code"] == 0 and repin is not None
                 and repin["checked"] == 4 and repin["mismatches"] == []
                 and owner.reread_bytes <= 12 << 20
                 and closed is not None and closed["cleanup_proven"] is True
                 and closed["job_handle_closed"] is True and closed["pins_closed"] == 4
                 and not closed["close_errors"] and not closed["forced"],
                 "VFS_OWNED_OUTCOME_UNPROVEN", status="HARD_STOP")
            after = _vfs_protected_state(doc, observers)
            for key in PROTECTION_PAIRS:
                if key in ("game", "real_mo2"):
                    fields = ("target_root", "target_identity", "entries", "hashed_bytes",
                              "inventory_sha256", "complete")
                    equal = all(before[key][name] == after[key][name] for name in fields)
                else:
                    equal = before[key] == after[key]
                need(equal, "VFS_PROTECTION_DELTA", status="HARD_STOP")
            need(api.dedicated_root_id(doc["instance"]["root"]) == identity,
                 "VFS_ROOT_CHANGED", status="HARD_STOP")
            need(api.ni_lookup(output_dir / "vfs.json.error") == "absent",
                 "VFS_PROBE_ERROR_SIDECAR", status="HARD_STOP")
            report = load_json(output_dir / "vfs-producer.json", canonical_only=False)
            _closed(report, "schema status instance_doc_sha256 root_id game_data probe_argv mo2_argv "
                    "mo2_pid mo2_creation_filetime mo2_image_sha256 mo2_exit_code probe_pid probe_creation_filetime "
                    "probe_image_sha256 probe_exit_code nxm_handler_error nxm_box lineage", "VFS_PRODUCER_DOCUMENT")
            need(report["schema"] == "modops.s5a-vfs-producer.v1" and report["status"] ==
                 "OBSERVED_UNVERIFIED" and report["instance_doc_sha256"] == pins[3]["sha256"]
                 and report["root_id"] == identity and report["nxm_handler_error"] == 2
                 and all(type(report[k]) is int and report[k] > 0
                         for k in ("mo2_pid", "probe_pid"))
                 and report["mo2_pid"] != report["probe_pid"]
                 and all(type(report[k]) is int and report[k] == 0
                         for k in ("mo2_exit_code", "probe_exit_code")),
                 "VFS_PRODUCER_MISMATCH", status="HARD_STOP")
            expected = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(Path(__file__).resolve().parents[1] /
                                      "scripts/runtime/Probe-Mo2Vfs.ps1"), "-Out",
                        str(output_dir / "vfs.json"), "-Paths", "S5aProbe/sentinel.txt",
                        "-GameData", str(Path(doc["game_root"]) / "Data")]
            expected_mo2 = [str(Path(doc["instance"]["root"]) / "ModOrganizer.exe"),
                            "-p", doc["profile"]["name"], "run", str(shell), "-a",
                            subprocess.list2cmdline(expected[1:])]
            need(report["probe_argv"] == expected and report["mo2_argv"] == expected_mo2,
                 "VFS_FIXED_ARGV", status="HARD_STOP")
            probe_raw = plain_read(output_dir / "vfs.json", 1 << 20)
            started_raw = plain_read(output_dir / "vfs.json.started", 1 << 20)
            probe = decode(probe_raw)
            _closed(probe, "schema utc pid data files", "VFS_PROBE_OUTPUT")
            row = probe["files"].get("S5aProbe/sentinel.txt") if type(probe["files"]) is dict else None
            need(probe["schema"] == "skyrim.vfs-probe.v2" and probe["pid"] == report["probe_pid"]
                 and same(probe["data"], report["game_data"])
                 and type(row) is dict and set(row) == {"bytes", "sha256", "text"},
                 "VFS_PROBE_OUTPUT", status="HARD_STOP")
            need(row["sha256"] == pinned_sentinel_sha256
                 and row["text"].encode("utf-8") == VFS_SENTINEL_BYTES
                 and row["bytes"] == len(VFS_SENTINEL_BYTES),
                 "VFS_SENTINEL_BYTES", status="HARD_STOP")
            box = report["nxm_box"]
            need(type(box) is dict and box.get("action_count") == 1
                 and type(box.get("entries")) is list
                 and len(box["entries"]) == 1
                 and box["entries"][0].get("action") == "WM_CLOSE"
                 and box["entries"][0].get("reason") == "matched",
                 "VFS_NXM_FIRST_EXERCISE_UNPROVEN", status="NOT_QUALIFIED")
            lineage = report["lineage"]
            need(type(lineage) is dict and type(lineage.get("members")) is list
                 and type(lineage.get("events")) is dict
                 and lineage["events"].get("settled") is True
                 and lineage["events"].get("overflow") is False,
                 "VFS_LINEAGE_UNPROVEN", status="HARD_STOP")
            members = lineage["members"]
            # The producer exists before the lineage watcher is armed. Only its
            # two newly created children may enter after arm: MO2 and VFS PowerShell.
            need(len(members) == 2 and {row.get("pid") for row in members} ==
                 {report["mo2_pid"], report["probe_pid"]},
                 "VFS_UNEXPECTED_CHILD", status="HARD_STOP")
            for item in members:
                is_mo2 = item["pid"] == report["mo2_pid"]
                full_path = str(PureWindowsPath(item.get("image") or ""))
                expected_full_path = str(PureWindowsPath(Path(doc["instance"]["root"]) / "ModOrganizer.exe")) if is_mo2 else str(PureWindowsPath(shell))
                expected_time = report["mo2_creation_filetime"] if is_mo2 else report["probe_creation_filetime"]
                expected_parent = outcome["root_pid"] if is_mo2 else report["mo2_pid"]
                need(item.get("in_job") == 1 and full_path.casefold() == expected_full_path.casefold()
                     and str(item.get("creation_filetime")) == expected_time
                     and item.get("parent_pid") == expected_parent,
                     "VFS_CHILD_IDENTITY", status="HARD_STOP")
            entry = box["entries"][0]
            need(entry.get("pid") == report["mo2_pid"] and entry.get("title") == "Failed"
                 and str(entry.get("class", "")).startswith("Qt")
                 and entry.get("owner_hwnd") == 0
                 and type(entry.get("applicability")) is dict
                 and entry["applicability"].get("root_kind") == "dedicated"
                 and entry["applicability"].get("nxmhandler_error") == 2
                 and type(entry.get("log")) is dict
                 and entry["log"].get("line_sha256") is not None,
                 "VFS_NXM_DETAIL_UNPROVEN", status="HARD_STOP")
            image = next(r["sha256"] for r in api.dedicated_program_manifest(
                Path(doc["instance"]["root"]))["files"] if r["path"].casefold() == "modorganizer.exe")
            need(report.get("mo2_image_sha256") == image
                 and report.get("probe_image_sha256") == doc["bindings"]["powershell_executable_sha256"],
                 "VFS_IMAGE_BINDING", status="HARD_STOP")

            # Immutable digest-addressed evidence. Existing output files never
            # count as a successful substitute for this create-only publication.
            index = dict(observations["evidence"])
            written = {}
            def publish(raw, evidence_sha=None):
                h = evidence_sha or hashlib.sha256(raw).hexdigest()
                if h in written:
                    need(written[h] == raw, "VFS_EVIDENCE_DIGEST_COLLISION", status="HARD_STOP")
                    return h
                path = output_dir / ("s5a-vfs-" + h + ".json")
                with path.open("xb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                need(plain_read(path) == raw, "VFS_EVIDENCE_DRIFT", status="HARD_STOP")
                written[h] = raw
                index[h] = str(path)
                return h
            def put(value):
                sha = None
                if type(value) is dict and "schema" in value and "sha256" in value:
                    need(seal(value) == value, "VFS_EVIDENCE_SELF_HASH", status="HARD_STOP")
                    sha = value["sha256"]
                return publish(canonical(value), sha)
            doc_sha = put(doc)
            au_receipt = au.entry_receipt("launch", "observed_launch", doc["run_id"], doc_sha)
            need(au_receipt is not None, "VFS_ENTRY_RECEIPT", status="HARD_STOP")
            entry_sha = put(au_receipt)
            protection = {}
            for key in PROTECTION_PAIRS:
                protection[key + "_before"] = put(before[key])
                protection[key + "_after"] = put(after[key])
            lists = file_manifest(Path(doc["profile"]["root"]), LIST_NAMES)
            need(digest(lists) == current["profile_lists_sha256"], "VFS_LIST_DRIFT", status="HARD_STOP")
            for row2 in lists:
                publish(plain_read(Path(doc["profile"]["root"]) / row2["path"], 16 << 20))
            lists_sha = put(lists)
            outputs = [{"path": "vfs.json", "bytes": len(probe_raw), "sha256": publish(probe_raw)},
                       {"path": "vfs.json.started", "bytes": len(started_raw), "sha256": publish(started_raw)}]
            output_sha = put(outputs)
            sentinel_sha = publish(VFS_SENTINEL_BYTES)
            proc_mo2 = {"pid": report["mo2_pid"], "creation_filetime":
                        report["mo2_creation_filetime"], "image_sha256": report["mo2_image_sha256"], "exit_code": 0}
            proc_probe = {"pid": report["probe_pid"], "creation_filetime":
                          report["probe_creation_filetime"],
                          "image_sha256": report["probe_image_sha256"],
                          "exit_code": 0}
            lineage_sha = put([proc_mo2, proc_probe])
            log = plain_read(Path(doc["instance"]["root"]) / "logs/mo_interface.log", 1 << 20)
            nxm = {"rule": "NXM-1", "process": proc_mo2, "handler_error": 2,
                   "matches": True, "close_count": 1, "resolved": True,
                   "log_sha256": publish(log)}
            nxm_sha = put(nxm)
            argv_sha = put({"probe": expected, "mo2": expected_mo2})
            vfs = seal({"schema": "modops.mo2-vfs-receipt.v1",
                        "run_id": doc["run_id"], "trial_id": doc["trial_id"],
                        "instance_doc_sha256": digest(doc), "bindings": doc["bindings"],
                        "exit_code": 0, "status": "QUALIFIED", "code": "S5A_QUALIFIED",
                        "reason": "VFS_COMPLETE", "entry_receipt_sha256": entry_sha,
                        "root_id": identity, "game_data": str(Path(doc["game_root"]) / "Data"),
                        "sentinel": {"path": "S5aProbe/sentinel.txt",
                                     "expected_sha256": sentinel_sha, "observed_sha256": sentinel_sha,
                                     "physical_state": "ABSENT"},
                        "mo2_process": proc_mo2, "probe_process": proc_probe,
                        "argv_sha256": argv_sha, "profile_lists_sha256": lists_sha,
                        "nxm_handler_error": 2, "nxm_record_sha256": nxm_sha,
                        "lineage_sha256": lineage_sha, "outputs_manifest_sha256": output_sha,
                        "process_tree_clean": True, "protection": protection})
            vfs_sha = put(vfs)
            verify_vfs_receipt(doc, current, vfs, index)
            return {"receipt": vfs, "receipt_sha256": vfs_sha, "evidence": index}
        except Mo2QualificationError as exc:
            if producer_started:
                raise Mo2QualificationError(exc.code, exc.detail, status="HARD_STOP") from exc
            raise
    decision, result = au.guarded_entry(
        "launch", "observed_launch", au.status(), dispatch,
        activity=activity, formal_save=formal_state, stop=stopped,
        run_id=doc["run_id"])
    if result is None:
        raise Mo2QualificationError(decision.reason, "owned VFS launch guard refused",
                                    status=decision.kind)
    return result


def _checked_vfs(vfs, doc, observation, evidence):
    try:
        _vfs(vfs, doc, observation, evidence)
    except Mo2QualificationError as exc:
        # Once MO2/probe was dispatched, a missing digest-addressed payload,
        # unknown registry/process outcome or malformed evidence is operational
        # HARD_STOP, never a recoverable pre-dispatch UNKNOWN.
        if vfs.get("mo2_process") is not None or vfs.get("probe_process") is not None:
            raise Mo2QualificationError(exc.code, exc.detail, status="HARD_STOP") from exc
        raise


def _vfs(vfs, doc, observation, evidence):
    _bound(vfs, doc)
    need(vfs["root_id"] == doc["instance"]["root_id"] and same(vfs["game_data"], str(Path(doc["game_root"]) / "Data")), "VFS_ROOT", status="HARD_STOP")
    if vfs["status"] != "QUALIFIED":
        # Once either process was dispatched, incomplete/unknown outcomes stop.
        need(vfs["mo2_process"] is None and vfs["probe_process"] is None or vfs["status"] == "HARD_STOP", "VFS_OPERATION_UNKNOWN", status="HARD_STOP")
        return
    need(all(vfs["protection"].get(p + s) is not None for p in PROTECTION_PAIRS for s in ("_before", "_after"))
         and all(vfs["protection"][p + "_before"] == vfs["protection"][p + "_after"] for p in ("formal", "nxm_ini", "nxm_registry"))
         and vfs["process_tree_clean"] is True, "VFS_PROTECTION", status="HARD_STOP")
    need(vfs["sentinel"]["physical_state"] == "ABSENT" and vfs["sentinel"]["observed_sha256"] == vfs["sentinel"]["expected_sha256"], "VFS_SENTINEL", status="HARD_STOP")
    need(type(vfs["nxm_handler_error"]) is int and vfs["nxm_handler_error"] == 2, "NXM_HANDLER", status="HARD_STOP")
    need(all(vfs[p] is not None and vfs[p]["exit_code"] == 0 for p in ("mo2_process", "probe_process")), "VFS_PROCESS", status="HARD_STOP")
    need(vfs["profile_lists_sha256"] == observation["profile_lists_sha256"], "VFS_PROFILE_DRIFT", status="HARD_STOP")
    au = api.toolkit_sibling("autonomy")
    entry = evidence.document(vfs["entry_receipt_sha256"])
    need(au.receipt_problem(entry, "observed_launch", doc["run_id"]) is None, "VFS_ENTRY", status="HARD_STOP")
    evidence.document(entry["evidence_sha256"])
    program = api.dedicated_program_manifest(Path(doc["instance"]["root"]))
    image = next(r["sha256"] for r in program["files"] if r["path"].casefold() == "modorganizer.exe")
    need(vfs["mo2_process"]["image_sha256"] == image
         and vfs["probe_process"]["image_sha256"] == doc["bindings"]["powershell_executable_sha256"]
         and vfs["mo2_process"]["pid"] != vfs["probe_process"]["pid"], "VFS_IMAGE_BINDING", status="HARD_STOP")
    for key in ("argv_sha256", "profile_lists_sha256", "outputs_manifest_sha256", "lineage_sha256", "nxm_record_sha256"):
        need(vfs[key] is not None, "VFS_EVIDENCE", status="HARD_STOP")
    argv = evidence.document(vfs["argv_sha256"])
    from subprocess import list2cmdline
    _closed(argv, "mo2 probe", "VFS_ARGV")
    need(type(argv["probe"]) is list and argv["probe"] and all(type(s) is str for s in argv["probe"]), "VFS_ARGV", status="HARD_STOP")
    shell = absolute(argv["probe"][0])
    need(shell.name.casefold() == "powershell.exe" and shell.parent.name.casefold() == "v1.0"
         and shell.parent.parent.name.casefold() == "windowspowershell"
         and hashlib.sha256(plain_read(shell)).hexdigest() == doc["bindings"]["powershell_executable_sha256"], "VFS_SYSTEM_POWERSHELL", status="HARD_STOP")
    expected = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
        str(Path(__file__).resolve().parents[1] / "scripts/runtime/Probe-Mo2Vfs.ps1"), "-Out",
        str(Path(doc["roots"]["evidence"]) / "vfs.json"), "-Paths", "S5aProbe/sentinel.txt",
        "-GameData", str(Path(doc["game_root"]) / "Data")]
    need(argv["probe"] == expected and argv["mo2"] == [str(Path(doc["instance"]["root"]) / "ModOrganizer.exe"),
         "-p", doc["profile"]["name"], "run", str(shell), "-a", list2cmdline(expected[1:])], "VFS_FIXED_ARGV", status="HARD_STOP")
    need(api.ni_lookup(Path(doc["game_root"]) / "Data/S5aProbe/sentinel.txt") == "absent", "VFS_PHYSICAL_SENTINEL", status="HARD_STOP")
    lists = evidence.document(vfs["profile_lists_sha256"])
    need(type(lists) is list and [r["path"] for r in lists] == list(LIST_NAMES), "VFS_PROFILE_LISTS", status="HARD_STOP")
    for row in lists:
        need(len(evidence.payload(row["sha256"])) == row["bytes"], "VFS_PROFILE_BYTES", status="HARD_STOP")
    lineage = evidence.document(vfs["lineage_sha256"])
    need(type(lineage) is list and lineage == [vfs["mo2_process"], vfs["probe_process"]], "VFS_LINEAGE", status="HARD_STOP")
    outputs = evidence.document(vfs["outputs_manifest_sha256"])
    need(type(outputs) is list and outputs, "VFS_OUTPUTS", status="HARD_STOP")
    for row in outputs:
        need(type(row) is dict and set(row) == {"path", "bytes", "sha256"}, "VFS_OUTPUTS", status="HARD_STOP")
        member(row["path"])
        need(type(row["bytes"]) is int and len(evidence.payload(row["sha256"])) == row["bytes"], "VFS_OUTPUT_BYTES", status="HARD_STOP")
    need({r["path"] for r in outputs} == {"vfs.json", "vfs.json.started"} and len(outputs) == 2, "VFS_OUTPUT_SET", status="HARD_STOP")
    probe = decode(evidence.payload(next(r["sha256"] for r in outputs if r["path"] == "vfs.json")))
    _closed(probe, "schema utc pid data files", "VFS_RAW_RESULT")
    need(probe["schema"] == "skyrim.vfs-probe.v2" and probe["pid"] == vfs["probe_process"]["pid"]
         and same(probe["data"], vfs["game_data"]) and type(probe["files"]) is dict
         and set(probe["files"]) == {"S5aProbe/sentinel.txt"}, "VFS_RAW_RESULT", status="HARD_STOP")
    effective = _closed(probe["files"]["S5aProbe/sentinel.txt"], "bytes sha256 text", "VFS_RAW_SENTINEL")
    sentinel = evidence.payload(vfs["sentinel"]["expected_sha256"])
    need(sentinel == VFS_SENTINEL_BYTES and type(effective["bytes"]) is int
         and effective["bytes"] == len(sentinel)
         and effective["sha256"].lower() == vfs["sentinel"]["observed_sha256"]
         and type(effective["text"]) is str and effective["text"].encode("utf-8") == sentinel,
         "VFS_RAW_SENTINEL", status="HARD_STOP")
    nxm = evidence.document(vfs["nxm_record_sha256"])
    need(type(nxm) is dict and set(nxm) == {"rule", "process", "handler_error", "matches", "close_count", "resolved", "log_sha256"}
         and nxm["rule"] == "NXM-1" and nxm["process"] == vfs["mo2_process"] and type(nxm["handler_error"]) is int
         and nxm["handler_error"] == 2 and nxm["matches"] is True and type(nxm["close_count"]) is int
         and nxm["close_count"] == 1 and nxm["resolved"] is True, "NXM_FIRST_EXERCISE", status="HARD_STOP")
    evidence.payload(nxm["log_sha256"])
    for pair in PROTECTION_PAIRS:
        before_doc = evidence.document(vfs["protection"][pair + "_before"])
        after_doc = evidence.document(vfs["protection"][pair + "_after"])
        if pair in ("game", "real_mo2"):
            fields = ("target_root", "target_identity", "entries", "hashed_bytes",
                      "inventory_sha256", "complete")
            equal = all(before_doc.get(name) == after_doc.get(name) for name in fields)
        else:
            equal = before_doc == after_doc
        need(equal, "VFS_PROTECTION_DELTA", status="HARD_STOP")


def _closed(value, keys, code):
    need(type(value) is dict and set(value) == set(keys.split()), code, status="HARD_STOP")
    return value


def _complete_bindings(doc, evidence, observers):
    """Re-read the declared implementation, scripts and native/scan references."""
    bindings = doc["bindings"]
    toolkit = Path(__file__).resolve().parents[1]
    for key, relative in (
        ("schema_sha256", "config/mo2-instance.schema.json"),
        ("mo2_tool_script_sha256", "scripts/runtime/Invoke-Mo2Tool.ps1"),
        ("skyrim_qa_script_sha256", "scripts/runtime/SkyrimQa.ps1"),
        ("probe_script_sha256", "scripts/runtime/Probe-Mo2Vfs.ps1"),
    ):
        need(hashlib.sha256(plain_read(toolkit / relative)).hexdigest() == bindings[key],
             "IMPLEMENTATION_DRIFT", status="HARD_STOP")
    tree = evidence.document(bindings["implementation_tree_sha256"])
    _closed(tree, "implementation_commit files", "CHECKED_TREE")
    need(tree["implementation_commit"] == bindings["implementation_commit"] and type(tree["files"]) is list
         and 1 <= len(tree["files"]) <= 20000, "CHECKED_TREE", status="HARD_STOP")
    names = set()
    for row in tree["files"]:
        _closed(row, "path bytes sha256", "CHECKED_TREE")
        member(row["path"], inventory=True)
        need(row["path"].casefold() not in names, "CHECKED_TREE", status="HARD_STOP")
        names.add(row["path"].casefold())
        raw = plain_read(toolkit / row["path"])
        need(type(row["bytes"]) is int and len(raw) == row["bytes"]
             and hashlib.sha256(raw).hexdigest() == row["sha256"], "CHECKED_TREE_DRIFT", status="HARD_STOP")
    need({"tools/mo2_instance_qualification.py", "config/mo2-instance.schema.json",
          "tools/modops.py", "tools/autopilot.py", "tools/toolchain.py",
          "tools/autonomy.py", "tools/trial_qa_native.py", "tools/skse_root_staging.py",
          "scripts/runtime/invoke-mo2tool.ps1", "scripts/runtime/skyrimqa.ps1",
          "scripts/runtime/probe-mo2vfs.ps1"} <= names, "CHECKED_TREE_INCOMPLETE", status="HARD_STOP")
    evidence.payload(bindings["powershell_executable_sha256"])
    scans = evidence.document(bindings["defender_evidence_sha256"])
    _closed(scans, "schema files", "DEFENDER_EVIDENCE")
    need(scans["schema"] == "modops.s5a-admission-evidence.v1" and type(scans["files"]) is list,
         "DEFENDER_EVIDENCE", status="HARD_STOP")
    selected, _ = observers.selected()
    for planned in doc["skse_files"]:
        admission = evidence.document(planned["admission_receipt_sha256"])
        _closed(admission, "schema source_root source release bytes file_sha256 runtime_row_sha256 install_rights_receipt_sha256 defender_scan_receipt_sha256 native_allowlist_entry_sha256 sha256", "FILE_ADMISSION")
        need(admission["schema"] == "modops.s5a-file-admission.v1" and admission["source"] == planned["source"]
             and type(admission["bytes"]) is int and admission["bytes"] == planned["bytes"]
             and admission["file_sha256"] == planned["sha256"]
             and admission["runtime_row_sha256"] == planned["runtime_row_sha256"] == bindings["runtime_row_sha256"],
             "FILE_ADMISSION", status="HARD_STOP")
        member(admission["release"])
        admitted = [tool for tool in selected["graph"]["tools"] if any(
            row["file"] == planned["source"] and row["bytes"] == planned["bytes"] and row["sha256"] == planned["sha256"]
            for row in tool["outputs"])]
        need(len(admitted) == 1 and bindings["runtime_row_sha256"] in admitted[0]["supported_runtime"]["runtime_rows"],
             "S5_FILE_ADMISSION", status="HARD_STOP")
        admitted_root = Path(observers.context["selected_run"]) / "toolchain" / admitted[0]["tool_id"]
        need(same(admission["source_root"], admitted_root), "S5_SOURCE_ROOT", status="HARD_STOP")
        source = absolute(admission["source_root"]) / planned["source"]
        raw = plain_read(source, 512 << 20)
        need(len(raw) == planned["bytes"] and hashlib.sha256(raw).hexdigest() == planned["sha256"], "FILE_SOURCE_DRIFT", status="HARD_STOP")
        for key in ("install_rights_receipt_sha256", "defender_scan_receipt_sha256", "native_allowlist_entry_sha256"):
            need(admission[key] == planned[key], "FILE_ADMISSION_BINDING", status="HARD_STOP")
            proof = evidence.document(planned[key])
            _closed(proof, "schema release source bytes file_sha256 runtime_row_sha256 result evidence_sha256 sha256", "FILE_ADMISSION_PROOF")
            need(all(proof[k] == admission[k] for k in ("release", "source", "bytes", "file_sha256", "runtime_row_sha256")),
                 "FILE_ADMISSION_BINDING", status="HARD_STOP")
            expected = {
                "install_rights_receipt_sha256": ("modops.s5a-install-rights.v1", "ALLOW_INSTALL_PERSONAL"),
                "defender_scan_receipt_sha256": ("modops.s5a-defender-scan.v1", "CLEAN"),
                "native_allowlist_entry_sha256": ("modops.s5a-native-admission.v1", "ADMITTED"),
            }[key]
            need((proof["schema"], proof["result"]) == expected, "FILE_ADMISSION_REFUSED", status="HARD_STOP")
            evidence.payload(proof["evidence_sha256"])
        need(planned["defender_scan_receipt_sha256"] in scans["files"], "DEFENDER_EVIDENCE", status="HARD_STOP")


def _journal_proof(journal, doc, evidence):
    au = api.toolkit_sibling("autonomy")
    intent = evidence.document(journal["intent_sha256"], "intent")
    entry = evidence.document(journal["entry_receipt_sha256"])
    need(au.receipt_problem(entry, "observed_launch", doc["run_id"]) is None
         and entry["evidence_sha256"] == intent["sha256"], "STAGING_ENTRY", status="HARD_STOP")
    need(all(intent[k] == journal[k] for k in ("run_id", "trial_id", "operation_id", "target_kind",
         "target_root", "target_identity", "bindings", "pre_snapshot_sha256", "file_plan"))
         and intent["target_kind"] == "SYNTHETIC" and intent["file_plan"] == doc["skse_files"],
         "STAGING_INTENT", status="HARD_STOP")
    before = evidence.document(journal["pre_snapshot_sha256"], "snapshot")
    need(before["target_identity"] == journal["target_identity"] and same(before["target_root"], journal["target_root"])
         and before["inventory_sha256"] == journal["inventory_sha256"], "STAGING_SNAPSHOT", status="HARD_STOP")
    need(not api.dedicated_overlap(journal["target_root"], doc["game_root"])
         and not api.dedicated_overlap(journal["target_root"], doc["real_mo2_root"]), "SYNTHETIC_ROOT", status="HARD_STOP")


def _owner_action(receipt, evidence):
    au = api.toolkit_sibling("autonomy")
    found = []
    for sha in evidence.index:
        raw = evidence.raw(sha)
        try:
            value = decode(raw, canonical_only=True)
        except Mo2QualificationError:
            continue
        if type(value) is dict and value.get("schema") == "modops.s5a-owner-action.v1":
            value = evidence.document(sha)
            _closed(value, "schema run_id trial_id reason action", "OWNER_ACTION")
            if all(value[k] == receipt[k] for k in ("run_id", "trial_id", "reason")):
                need(au.owner_action_problem(value["action"]) is None, "OWNER_ACTION", status="HARD_STOP")
                found.append(sha)
    need(len(found) == 1, "OWNER_ACTION_MISSING", status="HARD_STOP")
    return found[0]


def _qualification_errors(function):
    @wraps(function)
    def checked(instance_doc, bindings, observations):
        try:
            return function(instance_doc, bindings, observations)
        except Mo2QualificationError as exc:
            if exc.status == "DEFER":
                raise
            receipt = observations.get("receipt") if type(observations) is dict else None
            ran = type(receipt) is dict and (
                receipt.get("vfs_status") not in (None, "NOT_RUN")
                or receipt.get("stage_status") not in (None, "NOT_RUN"))
            if ran:
                raise Mo2QualificationError(exc.code, exc.detail, status="HARD_STOP") from exc
            raise
        except Exception as exc:
            raise Mo2QualificationError("QUALIFICATION_UNPROVEN", "unknown external evidence outcome", status="HARD_STOP") from exc
    return checked


@_qualification_errors
def qualify_instance(instance_doc, bindings, observations):
    """Validate complete external evidence. Nothing is executed or written."""
    doc = validate_instance_doc(instance_doc)
    need(bindings == doc["bindings"], "CURRENT_BINDING_DRIFT")
    need(type(observations) is dict and set(observations) == {"observers", "receipt", "evidence"}, "OBSERVATIONS")
    current = inspect_first_run(doc, observations["observers"])
    evidence = Evidence(observations["evidence"])
    receipt = validate_document(observations["receipt"], "qualification")
    _bound(receipt, doc)
    need(receipt["predecessor_sha256"] == current["predecessor_sha256"], "PLAN_PREDECESSOR", status="HARD_STOP")
    need(receipt["instance_observation_sha256"] == current["sha256"]
         and evidence.document(current["sha256"], "instance_observation") == current, "INSTANCE_OBSERVATION_DRIFT", status="HARD_STOP")
    if receipt["status"] != "HARD_STOP":
        need(receipt["pending_rollback_state"] == "CLEAR", "PENDING_ROLLBACK", status="HARD_STOP")
        need(protection_ok(receipt["protection"], evidence, allow_absent=True),
             "PROTECTION_DELTA", status="HARD_STOP")
    if receipt["status"] == "NEEDS_OWNER_ACTION":
        _owner_action(receipt, evidence)
    if receipt["vfs_status"] == "NOT_RUN":
        need(receipt["vfs_receipt_sha256"] is None and receipt["status"] in ("UNKNOWN", "NOT_QUALIFIED", "AUTONOMY_DISABLED", "STOPPED", "DEFER", "NEEDS_OWNER_ACTION", "HARD_STOP"), "VFS_NOT_RUN", status="HARD_STOP")
    else:
        need(receipt["vfs_receipt_sha256"] is not None, "VFS_RECEIPT_MISSING", status="HARD_STOP")
        vfs = evidence.document(receipt["vfs_receipt_sha256"], "vfs")
        _checked_vfs(vfs, doc, current, evidence)
        need(receipt["vfs_status"] == vfs["status"], "VFS_STATUS_DRIFT", status="HARD_STOP")
        need(receipt["status"] in ("QUALIFIED", "NOT_QUALIFIED", "HARD_STOP"),
             "VFS_DISPATCH_TERMINAL", status="HARD_STOP")
        if vfs["status"] != "QUALIFIED":
            need(receipt["status"] == VFS_TO_QUALIFICATION[vfs["status"]] and receipt["reason"] == vfs["reason"], "VFS_TERMINAL", status="HARD_STOP")
    if receipt["stage_status"] == "FAILED":
        need(receipt["status"] == "HARD_STOP", "STAGE_FAILED", status="HARD_STOP")
    if receipt["status"] != "QUALIFIED":
        return receipt
    need(receipt["vfs_status"] == "QUALIFIED" and receipt["stage_status"] == "SYNTHETIC_ONLY"
         and receipt["synthetic_commit"] == bindings["implementation_commit"]
         and protection_ok(receipt["protection"], evidence), "QUALIFICATION_INCOMPLETE", status="HARD_STOP")
    _complete_bindings(doc, evidence, observations["observers"])
    for key in ("test_run_sha256", "synthetic_journal_sha256", "real_snapshot_receipt_sha256"):
        need(receipt[key] is not None, "QUALIFICATION_INCOMPLETE", status="HARD_STOP")
    run = evidence.document(receipt["test_run_sha256"], "test_run")
    need(run["implementation_commit"] == bindings["implementation_commit"] and run["implementation_tree_sha256"] == bindings["implementation_tree_sha256"]
         and run["synthetic_journal_sha256"] == receipt["synthetic_journal_sha256"], "SYNTHETIC_TEST_BINDING", status="HARD_STOP")
    required = {"python -B -m unittest discover -s tests -p test_modops*.py", "python -B scripts/test_check_public_privacy.py",
                "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/development/Test-Bounded-Native.ps1",
                "python -B -m unittest discover -s tests -p test_modops_mo2_instance.py",
                "python -B -m unittest discover -s tests -p test_modops_skse_root_staging.py",
                "powershell -NoProfile -ExecutionPolicy Bypass -File tools/Launcher/Test-Launcher.ps1"}
    need(required <= {s["command"] for s in run["suite_runs"]}, "SYNTHETIC_SUITES", status="HARD_STOP")
    for suite in run["suite_runs"]:
        evidence.payload(suite["output_sha256"])
    evidence.document(run["mutants_manifest_sha256"])
    journal = evidence.document(receipt["synthetic_journal_sha256"], "journal")
    need(journal["phase"] == "RESTORED" and journal["target_kind"] == "SYNTHETIC" and not journal["owned_nodes"]
         and journal["bindings"] == bindings and journal["run_id"] == doc["run_id"] and journal["trial_id"] == doc["trial_id"], "SYNTHETIC_RESTORE", status="HARD_STOP")
    _journal_proof(journal, doc, evidence)
    seen, last = set(), journal
    while True:
        need(last["sha256"] not in seen and len(seen) <= 4096, "JOURNAL_CHAIN", status="HARD_STOP")
        seen.add(last["sha256"])
        if last["sequence"] == 0:
            need(last["phase"] == "PREPARED" and last["previous_sha256"] is None, "JOURNAL_CHAIN", status="HARD_STOP")
            break
        previous = evidence.document(last["previous_sha256"], "journal")
        transitions = {
            "PREPARED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
            "DIR_CREATED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
            "FILE_CREATED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
            "STAGED": {"ROLLBACK_STARTED"},
            "ROLLBACK_STARTED": {"FILE_REMOVED", "DIR_REMOVED", "RESTORED"},
            "FILE_REMOVED": {"FILE_REMOVED", "DIR_REMOVED", "RESTORED"},
            "DIR_REMOVED": {"DIR_REMOVED", "RESTORED"},
        }
        need(last["phase"] in transitions.get(previous["phase"], set()), "JOURNAL_TRANSITION", status="HARD_STOP")
        need(previous["sequence"] + 1 == last["sequence"] and previous["phase"] not in ("RESTORED", "HARD_STOP")
             and all(previous[k] == journal[k] for k in ("run_id", "trial_id", "operation_id", "target_kind", "target_root", "target_identity", "bindings", "intent_sha256", "entry_receipt_sha256", "pre_snapshot_sha256", "file_plan")), "JOURNAL_CHAIN", status="HARD_STOP")
        last = previous
    snapshot = evidence.document(receipt["real_snapshot_receipt_sha256"], "snapshot")
    need(same(snapshot["target_root"], doc["game_root"]), "REAL_SNAPSHOT_ROOT", status="HARD_STOP")
    need(journal["inventory_sha256"] == last["inventory_sha256"], "SYNTHETIC_INVENTORY_DELTA", status="HARD_STOP")
    for pair in PROTECTION_PAIRS:
        for suffix in ("_before", "_after"):
            evidence.document(receipt["protection"][pair + suffix])
    return receipt


def cli_result(doc, status, reason, *, entry="inspect", qualification=None):
    status = status if status in TERMINALS else "HARD_STOP"
    code, label = TERMINALS[status]
    return seal({"schema": "modops.mo2-result.v1", "run_id": doc["run_id"] if doc else "unobserved",
        "trial_id": doc["trial_id"] if doc else "unobserved", "bindings": doc["bindings"] if doc else None,
        "exit_code": code, "status": status, "code": label, "reason": reason, "entry": entry,
        "qualification_receipt_sha256": qualification["sha256"] if qualification else None,
        "vfs_receipt_sha256": qualification["vfs_receipt_sha256"] if qualification else None,
        "journal_sha256": qualification["synthetic_journal_sha256"] if qualification else None,
        "pending_sha256": None, "owner_action_sha256": None})


def create_qualification_receipt(path, instance_doc, bindings, observations, *, instance_doc_path=None):
    """Create-only publication. A QUALIFIED claim must execute the fresh owned probe."""
    au, ap = api.toolkit_sibling("autonomy"), api.toolkit_sibling("autopilot")
    observers = observations["observers"]
    formal_errors = []
    def formal_state():
        try:
            formal = observers.formal()
            return "UNCHANGED" if formal.configured and formal.verify()["status"] == "PASS" else "CHANGED"
        except Exception as exc:
            if getattr(exc, "code", None) == "FORMAL_SAVE_CHANGED":
                return "CHANGED"
            if getattr(exc, "terminal", None) == "HARD_STOP":
                formal_errors.append(exc)
            raise
    def stopped():
        local = au._local_appdata()
        need(local is not None, "STOP_UNREADABLE", status="STOPPED")
        return api.ni_lookup(local / "SkyrimModOps/autopilot.stop") != "absent"
    decision = au.entry_decision("launch", "observed_launch", au.status(),
        activity=lambda: bool(ap.owner_processes()), formal_save=formal_state, stop=stopped,
        run_id=instance_doc["run_id"])
    if decision.kind != "PROCEED":
        if decision.reason == "FORMAL_SAVE_UNKNOWN" and formal_errors:
            exc = formal_errors[-1]
            raise Mo2QualificationError(exc.code, "formal-save protection failed", status="HARD_STOP") from exc
        raise Mo2QualificationError(decision.reason, "qualification entry refused", status=decision.kind)
    # A caller-supplied digest-addressed VFS receipt is evidence for a read-only
    # validator, never proof of a fresh live exercise at qualification entry.
    # This is a second guarded entry, independent from publication; it may not
    # adopt an external process or accept an arbitrary executable/argv.
    if observations["receipt"]["status"] == "QUALIFIED":
        need(instance_doc_path is not None and type(instance_doc_path) in (str, Path),
             "VFS_FRESH_INSTANCE_DOC", status="HARD_STOP")
        need(load_instance_doc(instance_doc_path) == validate_instance_doc(instance_doc),
             "VFS_FRESH_INSTANCE_BINDING", status="HARD_STOP")
        observed = run_owned_vfs_probe(instance_doc_path, observations)
        previous = observations["receipt"]["vfs_receipt_sha256"]
        need(previous is None or previous == observed["receipt_sha256"],
             "VFS_FRESH_RECEIPT_CHANGED", status="HARD_STOP")
        observations = dict(observations, evidence=observed["evidence"],
            receipt=seal(dict(observations["receipt"], vfs_status="QUALIFIED",
                              vfs_receipt_sha256=observed["receipt_sha256"])))
    receipt = qualify_instance(instance_doc, bindings, observations)
    if receipt["status"] in ("DEFER", "NEEDS_OWNER_ACTION", "HARD_STOP", "STOPPED", "AUTONOMY_DISABLED"):
        return receipt
    def publish():
        # Validate the final file member before the first shared output check.
        # On NTFS, an existing file plus ':stream' otherwise appears absent.
        member(Path(path).name)
        for key, snapshot_key in (("policy_sha256", "policy_sha256"), ("amendment_sha256", "amendment_section_sha256"),
                                  ("consent_sha256", "consent_sha256")):
            need(snapshot.get(snapshot_key) == bindings[key], "CURRENT_AUTHORIZATION_DRIFT", status="HARD_STOP")
        out = api.dedicated_output_check(path, instance_doc["instance"]["root"])
        need(same(out.parent, instance_doc["roots"]["evidence"]), "EVIDENCE_DESTINATION")
        directory(out.parent, observers)
        api.dedicated_output_check(out, instance_doc["instance"]["root"])
        stream = out.open("xb")
        try:
            with stream:
                stream.write(canonical(receipt))
                stream.flush()
                os.fsync(stream.fileno())
            need(plain_read(out) == canonical(receipt), "PUBLICATION_DRIFT", status="HARD_STOP")
        except Mo2QualificationError as exc:
            raise Mo2QualificationError(exc.code, exc.detail, status="HARD_STOP") from exc
        except Exception as exc:
            raise Mo2QualificationError("PUBLICATION_UNVERIFIED", "receipt created but verification failed", status="HARD_STOP") from exc
        return receipt
    fresh = qualify_instance(instance_doc, bindings, observations)
    need(fresh == receipt, "QUALIFICATION_DRIFT", status="HARD_STOP")
    snapshot = au.status()
    decision, result = au.guarded_entry("launch", "observed_launch", snapshot, publish,
        activity=lambda: bool(ap.owner_processes()), formal_save=formal_state, stop=stopped, run_id=instance_doc["run_id"])
    if result is None:
        if decision.reason == "FORMAL_SAVE_UNKNOWN" and formal_errors:
            exc = formal_errors[-1]
            raise Mo2QualificationError(exc.code, "formal-save protection failed", status="HARD_STOP") from exc
        raise Mo2QualificationError(decision.reason, "publication guard refused", status=decision.kind)
    return result


def _recover_stage_cli(instance_doc, observers, receipt_path, journal_dir, state_root):
    """Explicit synthetic-only protective recovery, never a stage retry.

    The private path loader is anchored to this exact toolkit. Even a valid
    recovery receipt does not qualify a real game-root stage or a launch.
    """
    au, ap = api.toolkit_sibling("autonomy"), api.toolkit_sibling("autopilot")
    stage = api.skse_stage_module()
    need(same(state_root, api.skse_stage_ledger_root()), "RECOVERY_LEDGER_ROOT",
         status="HARD_STOP")  # no alternate ledger can hide a pending obligation
    entry = load_json(receipt_path, canonical_only=True)

    def activity():
        return bool(ap.owner_processes())

    def formal_state():
        formal = observers.formal()
        return "UNCHANGED" if formal.configured and formal.verify()["status"] == "PASS" else "CHANGED"

    def stopped():
        home = au._local_appdata()
        need(home is not None, "STOP_UNREADABLE", status="HARD_STOP")
        return api.ni_lookup(home / "SkyrimModOps/autopilot.stop") != "absent"

    def before_mutation(kind, target):
        # The entry guard ran before any deletion; changing protections mid-
        # recovery is a HARD_STOP, never a request to continue deleting.
        try:
            need(not activity(), "RECOVERY_OWNER_ACTIVE", status="HARD_STOP")
            need(formal_state() == "UNCHANGED", "FORMAL_SAVE_PROTECTION_FAILED",
                 status="HARD_STOP")
        except Mo2QualificationError as exc:
            raise stage.SkseStageError(exc.code) from exc

    return stage.recover_interrupted_stage(
        journal_dir, entry, instance_doc=instance_doc, state_root=state_root,
        guard_snapshot=au.status(), activity=activity, formal_save=formal_state,
        stop=stopped, before_mutation=before_mutation,
        formal_roots=lambda: stage.formal_protected_roots(observers))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "qualify", "recover"))
    parser.add_argument("--instance", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--receipt", help="qualification document, or exact staging entry receipt for recover")
    parser.add_argument("--evidence")
    parser.add_argument("--out")
    parser.add_argument("--journal", help="recover: existing synthetic stage journal directory")
    parser.add_argument("--state-root", help="recover: exact toolkit-owned durable ledger directory")
    args = parser.parse_args(argv)
    doc = None
    try:
        need(args.command != "inspect" or not any((args.receipt, args.evidence, args.out,
                                                    args.journal, args.state_root)), "INSPECT_READ_ONLY")
        need(args.command != "qualify" or all((args.receipt, args.evidence, args.out))
             and not any((args.journal, args.state_root)), "QUALIFICATION_INPUTS")
        need(args.command != "recover" or all((args.receipt, args.journal, args.state_root))
             and not any((args.evidence, args.out)), "RECOVERY_INPUTS", status="HARD_STOP")
        doc = load_instance_doc(args.instance)
        observers = Observers(load_json(args.context))
        if args.command == "inspect":
            inspect_first_run(doc, observers)
            result = cli_result(doc, "NOT_QUALIFIED", "INSPECTION_ONLY")
        elif args.command == "recover":
            result = _recover_stage_cli(doc, observers, args.receipt, args.journal, args.state_root)
        else:
            observations = {"observers": observers, "receipt": load_json(args.receipt, canonical_only=True), "evidence": load_json(args.evidence)}
            receipt = create_qualification_receipt(args.out, doc, doc["bindings"], observations,
                                                   instance_doc_path=args.instance)
            result = cli_result(doc, receipt["status"], receipt["reason"], entry="qualify", qualification=receipt)
            if receipt["status"] == "NEEDS_OWNER_ACTION":
                result["owner_action_sha256"] = _owner_action(receipt, Evidence(observations["evidence"]))
                result = seal(result)
    except Mo2QualificationError as exc:
        status = "HARD_STOP" if args.command == "recover" else exc.status
        result = cli_result(doc, status, exc.code, entry="rollback" if args.command == "recover" else args.command)
    except Exception as exc:
        status = "HARD_STOP"
        result = cli_result(doc, status, getattr(exc, "code", "OPERATION_UNPROVEN"),
                            entry="rollback" if args.command == "recover" else args.command)
    validate_document(result, "recovery" if result["schema"] == "modops.skse-recovery-result.v1" else "cli")
    print(canonical(result).decode("utf-8"))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
