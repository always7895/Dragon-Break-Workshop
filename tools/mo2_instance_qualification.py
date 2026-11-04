"""S5a instance inspection and closed, externally observed qualification evidence.

No provisioning, probe, staging, consent writer or executable dispatcher lives here.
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


def protection_ok(protection):
    return all(protection[p + "_before"] is not None and protection[p + "_before"] == protection[p + "_after"] for p in PROTECTION_PAIRS)


def _bound(receipt, doc):
    need(all(receipt[k] == doc[k] for k in ("run_id", "trial_id", "bindings"))
         and receipt["instance_doc_sha256"] == digest(doc), "RECEIPT_BINDING", status="HARD_STOP")


def _vfs(vfs, doc, observation, evidence):
    _bound(vfs, doc)
    need(vfs["root_id"] == doc["instance"]["root_id"] and same(vfs["game_data"], str(Path(doc["game_root"]) / "Data")), "VFS_ROOT", status="HARD_STOP")
    if vfs["status"] != "QUALIFIED":
        # Once either process was dispatched, incomplete/unknown outcomes stop.
        need(vfs["mo2_process"] is None and vfs["probe_process"] is None or vfs["status"] == "HARD_STOP", "VFS_OPERATION_UNKNOWN", status="HARD_STOP")
        return
    need(protection_ok(vfs["protection"]) and vfs["process_tree_clean"] is True, "VFS_PROTECTION", status="HARD_STOP")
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
    need(type(effective["bytes"]) is int and effective["bytes"] == len(sentinel)
         and effective["sha256"].lower() == vfs["sentinel"]["observed_sha256"]
         and type(effective["text"]) is str and effective["text"].encode("utf-8") == sentinel, "VFS_RAW_SENTINEL", status="HARD_STOP")
    nxm = evidence.document(vfs["nxm_record_sha256"])
    need(type(nxm) is dict and set(nxm) == {"rule", "process", "handler_error", "matches", "close_count", "resolved", "log_sha256"}
         and nxm["rule"] == "NXM-1" and nxm["process"] == vfs["mo2_process"] and type(nxm["handler_error"]) is int
         and nxm["handler_error"] == 2 and nxm["matches"] is True and type(nxm["close_count"]) is int
         and nxm["close_count"] == 1 and nxm["resolved"] is True, "NXM_FIRST_EXERCISE", status="HARD_STOP")
    evidence.payload(nxm["log_sha256"])
    for pair in PROTECTION_PAIRS:
        for suffix in ("_before", "_after"):
            evidence.document(vfs["protection"][pair + suffix])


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
        for pair in PROTECTION_PAIRS:
            before, after = receipt["protection"][pair + "_before"], receipt["protection"][pair + "_after"]
            need(before is None and after is None or before is not None and before == after,
                 "PROTECTION_DELTA", status="HARD_STOP")
    if receipt["status"] == "NEEDS_OWNER_ACTION":
        _owner_action(receipt, evidence)
    if receipt["vfs_status"] == "NOT_RUN":
        need(receipt["vfs_receipt_sha256"] is None and receipt["status"] in ("UNKNOWN", "NOT_QUALIFIED", "AUTONOMY_DISABLED", "STOPPED", "DEFER", "NEEDS_OWNER_ACTION", "HARD_STOP"), "VFS_NOT_RUN", status="HARD_STOP")
    else:
        need(receipt["vfs_receipt_sha256"] is not None, "VFS_RECEIPT_MISSING", status="HARD_STOP")
        vfs = evidence.document(receipt["vfs_receipt_sha256"], "vfs")
        _vfs(vfs, doc, current, evidence)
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
         and receipt["synthetic_commit"] == bindings["implementation_commit"] and protection_ok(receipt["protection"]), "QUALIFICATION_INCOMPLETE", status="HARD_STOP")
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


def create_qualification_receipt(path, instance_doc, bindings, observations):
    """Create-only publication inside the existing observed_launch entry guard."""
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
            receipt = create_qualification_receipt(args.out, doc, doc["bindings"], observations)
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
