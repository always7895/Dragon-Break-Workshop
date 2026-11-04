"""S7 pure contracts over caller-bounded observations, never mutation authority.

Evidence maps relative paths to exact bytes already safely read by the caller.
No path is opened here. Callers remain responsible for fresh no-follow sensors,
plain/single-link/ancestry checks and guarded writes. Hashes are not authentication.
"""
import functools
import hashlib
import json
import ntpath
import re


class InstallError(ValueError):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


# Tool input bound for a plugin list (not an engine statement): 254 full + 4096 light plugins plus disabled entries.
PLUGIN_ROWS_MAX = 8192
JOURNAL_BYTES_MAX = 256 * 1024 * 1024


def _need(ok, detail, code="S7_HARD_STOP"):
    if not ok:
        raise InstallError(code, detail)


def _closed(function):
    """Malformed caller observations are refusals, never leaked low-level exceptions."""
    @functools.wraps(function)
    def guarded(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except InstallError:
            raise
        except (TypeError, KeyError, AttributeError, IndexError, ValueError, RecursionError, OverflowError) as exc:
            raise InstallError("S7_HARD_STOP", "malformed observation: " + type(exc).__name__) from exc
    return guarded


def canonical(document):
    """Canonical JSON bytes; reject non-JSON values, floats and excessive nesting."""
    def walk(v, depth=0):
        _need(depth <= 64, "document nesting")
        if type(v) is dict:
            _need(all(type(k) is str for k in v), "object keys")
            for item in v.values():
                walk(item, depth + 1)
        elif type(v) is list:
            for item in v:
                walk(item, depth + 1)
        else:
            _need(v is None or type(v) in (str, int, bool), "noncanonical JSON value")
    walk(document)
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def seal(document):
    result = dict(document)
    result.pop("sha256", None)
    result["sha256"] = hashlib.sha256(canonical(result)).hexdigest()
    return result


def _path(value, writable=False):
    _need(type(value) is str and 0 < len(value) <= 1024 and "\\" not in value, "relative path")
    for part in value.split("/"):
        _need(part not in ("", ".", "..") and len(part) <= 255
              and not part.endswith((".", " ")) and not any(ord(c) < 32 or c in '<>:"|?*' for c in part)
              and re.fullmatch(r"(?i)(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])(?:\..*)?", part) is None,
              "unsafe path component")
        if writable:
            _need(re.search(r"~[0-9]", part) is None, "writable short-name alias")
    return value


def _absolute(value):
    _need(type(value) is str and re.match(r"^[A-Za-z]:[\\/]", value) is not None,
          "qualified local absolute path required")
    _path(value[3:].replace("\\", "/"), True)
    return value


def _inside(path, root, name_key, *, equal=True):
    p, r = name_key(path.replace("\\", "/").rstrip("/")), name_key(root.replace("\\", "/").rstrip("/"))
    return (equal and p == r) or p.startswith(r + "/")


def _same_content(left, right):
    """Two Refs naming the same exact bytes, whatever the evidence-relative spelling."""
    return left["bytes"] == right["bytes"] and left["sha256"] == right["sha256"]


def _same_path(left, right, name_key):
    return name_key(left.replace("\\", "/").rstrip("/")) == name_key(right.replace("\\", "/").rstrip("/"))


# A small closed schema table keeps required/null/unknown-key rules in one place.
# '?' is explicit nullable, '[]' is a bounded array; all nested objects are closed.
SCHEMAS = {
    "Ref": "path:R bytes:U sha256:H",
    "File": "path:R bytes:U sha256:H identity:I",
    "Root": "path:A identity:I",
    "Bindings": "implementation_commit:C implementation_tree_sha256:H plan:Ref seal:Ref acquisition:Ref qualification:Ref runtime_row:Ref toolchain:Ref policy:Ref amendment:Ref consent:Ref instance_doc:Ref formal_baseline:Ref schema_sha256:H",
    "Protection": "formal:Ref real_mo2:Ref game:Ref nxm_ini:Ref nxm_registry:Ref",
    "Category": "candidate_id:ID category_ids:U[] primary_category_id:U",
    "CategoryMap": "schema:=modops.s7-category-map.v1 plan_sha256:H taxonomy_sha256:H mo2_categories:File rows:Category[] sha256:H",
    "Answer": "step:S group:S selected:S[] explicit_none:B",
    "Mapping": "source:R destination:W sha256:H",
    "FomodBinding": "schema:=modops.s7-fomod-binding.v1 plan_sha256:H candidate_id:ID archive_sha256:H mode:=none|answers|required-only module_config_sha256:H? answers:Answer[] mapping:Mapping[] runtime_row_sha256:H environment_sha256:H sha256:H",
    "Provider": "kind:=MOD|BASE|CC|OVERWRITE id:ID file:File enabled:B asset_rank:U?",
    "Winner": "path:R providers:Provider[] winner:U? state:=BOUND_LOOSE|FILE_FOLDER_CLASH|UNKNOWN",
    "WinnerMap": "schema:=modops.s7-file-winners.v1 plan_sha256:H modlist_sha256:H base_inventory:Ref entries:Winner[] sha256:H",
    "Plugin": "name:S provider:ID file:File masters:S[] esm:B light:B enabled:B base_or_cc:B",
    "Archive": "provider:ID file:File format:=BSA|BA2 associated_plugins:S[] profile_lists_sha256:H enabled:=ENABLED|DISABLED|UNKNOWN|UNSUPPORTED enable_basis:Ref member_index:Ref?",
    "GameInventory": "schema:=modops.s7-game-inventory.v1 runtime_row_sha256:H game_data:Root masters:Plugin[] archives:Archive[] cc_manifest:Ref complete:T sha256:H",
    "Orders": "asset_highest_first:ID[] plugin_earliest_first:PluginNames rules_sha256:H plugin_metadata:Plugin[] capacity_status:=NOT_ADMITTED_S7A",
    "Profile": "root:Root files:File[] local_saves:T local_settings:T saves_root:Root save_files:File[] ini_sources:Ref[]",
    "Intent": "schema:=modops.s7-install-intent.v1 run_id:ID trial_id:ID operation_id:ID bindings:Bindings instance:Root mods_root:Root profiles_root:Root work_parent:Root new_work_root:A new_mod_paths:W[] new_profile_path:W category_taxonomy:File normalization_qualification:Ref pre_snapshot:Ref protection:Protection sha256:H",
    "Node": "kind:=MOD|PROFILE|WORK path:W identity:I inventory:Ref",
    "ArchiveInput": "path:A identity:I bytes:U sha256:H",
    "ListingEntry": "path:R kind:=DIR|FILE bytes:U? crc32:CRC?",
    "ExtractionListing": "schema:=modops.s7-extraction-listing.v1 archive:ArchiveInput format:=ZIP|7Z|RAR entries:ListingEntry[] sha256:H",
    "Directory": "path:R identity:I",
    "TreeFile": "path:R identity:I bytes:U sha256:H crc32:CRC",
    "TreeInventory": "schema:=modops.s7-tree-inventory.v1 root:Root dirs:Directory[] files:TreeFile[] sha256:H",
    "SourceFile": "kind:=FILE root:Root file:File",
    "SourceBytes": "kind:=BYTES content:Ref",
    "PlannedFile": "path:W bytes:U sha256:H source:ContentSource",
    "StageTreePlan": "schema:=modops.s7-stage-tree.v1 dirs:W[] files:PlannedFile[] sha256:H",
    "StageWrite": "kind:=DIR|FILE|TREE path:A parent_identity:I expected_root_identity:I? expected_bytes:U? expected_sha256:H? inventory:Ref? expected_content:ContentSource? absent_before:T",
    "OwnedStageEntry": "kind:=DIR|FILE|TREE path:A identity:I bytes:U? sha256:H? inventory:Ref?",
    "ProcessIdentity": "pid:P creation_filetime:FT",
    "IntentActor": "installer:ProcessIdentity job:ExtractionJob?",
    "TailSnapshot": "schema:=modops.s7-tail-snapshot.v1 path:A parent:Root kind:=FILE|DIR absent:B identity:I? bytes:U? file_sha256:H? tree:Ref? sha256:H",
    "IntentRecovery": "schema:=modops.s7-intent-recovery.v1 intent_event:Ref kind:=DIR|FILE|TREE|LEASE|LEASE_RELEASE|SCRATCH_REMOVE|SLOT_RELEASE installer:ProcessIdentity process_query:Ref job:ExtractionJob? job_query:Ref? observation:Ref actor:IntentActor sha256:H",
    "ProcessEndQuery": "schema:=modops.s7-process-end.v1 expected:ProcessIdentity observed:ProcessIdentity? state:=NOT_FOUND|EXITED|PID_REUSED signaled:B? win32_error:U? sha256:H",
    "ExtractionJob": "name:S nonce:ID created_new:T kill_on_close:T breakaway:F active_limit:=1",
    "JobCandidate": "pid:P creation_filetime:FT? state:=NOT_FOUND|EXITED signaled:T? win32_error:U?",
    "JobEndQuery": "schema:=modops.s7-extraction-job-end.v1 job:ExtractionJob state:=GONE|EMPTY active_processes:U? open_error:U? limits_match:T? snapshot_complete:T snapshot_count:U candidates:JobCandidate[] sha256:H",
    "ExtractIntent": "archive:ArchiveInput listing:Ref root:Root installer:ProcessIdentity backend:=ZIP_STDLIB|SEVEN_ZIP argv:S[] cwd:Root timeout_ms:U? toolchain:Ref job:ExtractionJob?",
    "Extracted": "intent_event:Ref inventory:Ref",
    "ExtractionEnd": "backend:=ZIP_STDLIB|SEVEN_ZIP reason:=ZIP_RAISED|NONZERO_EXIT|DEADLINE original_code:S exit_code:N? proof:=ZIP_UNWOUND|RETURN_AFTER_JOB_GONE|TIMEOUT_AFTER_JOB_GONE runner_contract:Ref? child_exited:B? job_tree_gone:B?",
    "RecoveredExtractionEnd": "schema:=modops.s7-extraction-recovery.v1 intent_event:Ref source_outcome:Ref? backend:=ZIP_STDLIB|SEVEN_ZIP installer:ProcessIdentity installer_gone:T process_query:Ref job:ExtractionJob? job_state:=GONE|EMPTY? job_members:U? job_query:Ref? sha256:H",
    "ExtractAborted": "intent_event:Ref inventory:Ref termination:Termination",
    "ScratchRemoval": "root:Root ownership_event:Ref inventory:Ref recovery:Ref?",
    "StagedNode": "kind:=MOD|PROFILE staged_path:A destination:W identity:I inventory:Ref",
    "StagedBinding": "schema:=modops.s7-staged-binding.v1 run_id:ID trial_id:ID operation_id:ID intent:Ref stage_complete_journal:Ref staged_inventory:Ref nodes:StagedNode[] categories:Ref fomod:Ref[] winners:Ref game_inventory:Ref orders:Orders normalization:Ref sha256:H",
    "Journal": "schema:=modops.s7-install-journal.v1 run_id:ID trial_id:ID operation_id:ID sequence:U previous_sha256:H? phase:Phase actor:IntentActor intent_recovery:Ref? intent:Ref entry_receipt:Ref nodes:Node[] staged_binding:Ref? stage_write:StageWrite? created:OwnedStageEntry? extract_intent:ExtractIntent? extracted:Extracted? extract_aborted:ExtractAborted? scratch:ScratchRemoval? lease_intent:LeaseIntent? lease_held:LeaseHeld? receipt:Ref? result_code:Code? sha256:H",
    "LeaseIntent": "path:A parent_identity:I bytes:U sha256:H content:Ref borrowed:B parent_receipt:Ref?",
    "LeaseHeld": "intent_event:Ref identity:I",
    "EntryReceipt": "schema:=modops.entry-receipt.v1 entry:=install_publish capability:=install_categorize_sort run_id:ID evidence_sha256:H decision:=PROCEED sha256:H",
    "Pending": "schema:=modops.s7-install-pending.v1 operation_id:ID run_id:ID trial_id:ID instance:Root intent:Ref intent_document:Intent entry_receipt_document:EntryReceipt slot_source:R journal_root:R sha256:H",
    "TempFile": "path:A identity:I bytes:U sha256:H",
    "Creator": "pid:P creation_time:P",
    "PendingTempJournal": "schema:=modops.s7-pending-temp.v1 instance:Root operation_id:ID temp:TempFile creator:Creator pending_document:Pending phase:=TEMP_PREPARED|TEMP_REMOVE_INTENT|TEMP_REMOVED previous:Ref? absent:B sha256:H",
    "Resolved": "schema:=modops.s7-install-resolved.v1 pending:Ref terminal_journal:Ref post_snapshot:Ref view_receipt:Ref? resolution:=COMMITTED|ROLLED_BACK|NO_STAGE sha256:H",
    "Slot": "path:A identity:I",
    "SlotRelease": "schema:=modops.s7-slot-release.v1 slot:Slot pending:Ref resolved:Ref phase:=RELEASE_INTENT|RELEASED previous:Ref? actor:IntentActor recovery:Ref? absent:B sha256:H",
    "InstallReceipt": "schema:=modops.s7-install-receipt.v1 run_id:ID trial_id:ID operation_id:ID intent:Ref staged_binding:Ref base_install_receipt:Ref journal_verified:Ref categories:Ref winners:Ref fomod:Ref[] game_inventory:Ref orders:Orders profile:Profile mods:Node[] protection_before:Protection runtime_ready:F accepted:F sha256:H",
    "NormalizationRow": "path:W before:File after_bytes:U after_sha256:H qualification:Ref",
    "NormalizationPlan": "schema:=modops.s7-normalization.v1 instance:Root profile_path:W mod_paths:W[] rows:NormalizationRow[] sha256:H",
    "RunnerFunction": "name:=WinJob|run_cli|newinstall_native sha256:H",
    "RunnerContract": "schema:=modops.s7-runner-contract.v1 scope:=SYNTHETIC_ONLY|WINDOWS_QUALIFIED implementation_commit:C checked_tree_sha256:H s5_seal:Ref runner_sha256:H functions:RunnerFunction[] checks:Ref windows_fixture:Ref? sha256:H",
    "S7ToolAdmission": "schema:=modops.s7-tool-admission.v1 s5_admission:Ref s5_seal:Ref runner_contract:Ref sha256:H",
    "QualifiedLedgerBinding": "schema:=modops.s7-qualified-ledger.v1 instance:Root anchor:Root ledger:Root s5a_qualification:Ref sha256:H",
    "AbsenceWitness": "path:W ancestor:Root absent_component:W",
    "NoS7Ledger": "schema:=modops.s7-pending-gate.v1 state:=NO_S7_LEDGER target:Root ledger_namespace:AbsenceWitness qualification:AbsenceWitness authority:=NONE sha256:H",
    "QualifiedPendingGate": "schema:=modops.s7-pending-gate.v1 state:=CLEAR|OWN_OPERATION|HARD_STOP target:Root? ledger:Root? qualification:Ref? reason:=CLEAR|OWN_OPERATION|TARGET_REQUIRED|PENDING|LEDGER_MISSING|SIDECAR_MISSING|UNREADABLE|MALFORMED|CAP_EXCEEDED|BINDING_DRIFT sha256:H",
    "NoTargetGate": "schema:=modops.s7-pending-gate.v1 state:=NO_TARGET stage:=acquire sealed_plan:Ref authority:=NONE sha256:H",
    "UnresolvedGroup": "step:S group:S options:S[]",
    "Handoff": "schema:=modops.s7-installer-handoff.v1 run_id:ID trial_id:ID plan:Ref candidate_id:ID community:S author:S page_url:S release:S file_id:S version:S archive_name:S destination:A expected:Ref observed:Ref? module_config_sha256:H? unresolved_groups:UnresolvedGroup[] reason:S required_action:S authority:=NONE sha256:H",
}
PHASES = set("PREPARED LEASE_INTENT LEASE_HELD LEASE_RELEASE_INTENT LEASE_RELEASED STAGE_WRITE_INTENT STAGE_WRITTEN STAGE_EXTRACT_INTENT STAGE_EXTRACTED STAGE_EXTRACT_ABORTED STAGE_SCRATCH_REMOVE_INTENT STAGE_SCRATCH_REMOVED STAGING_COMPLETE STAGED_BOUND PRESTAGE_VERIFIED PRESTAGE_RESOLVED PUBLISH_INTENT PUBLISHED VERIFIED COMMITTED VIEW_VERIFIED INTENT_ABORTED ROLLBACK_INTENT REMOVED ROLLED_BACK HARD_STOP ROLLBACK_FAILED".split())
CODES = set("S7_INSTALLED S7_CHECKED S7_ROLLED_BACK S7_HARD_STOP S7_FAILED_ROLLED_BACK S7_NOT_QUALIFIED S7_UNKNOWN S7_NEEDS_OWNER_ACTION AUTONOMY_DISABLED STOPPED S7_DEFER ROLLBACK_FAILED".split())


def _tail_snapshot(value, where):
    observed = (value["identity"], value["bytes"], value["file_sha256"], value["tree"])
    if value["absent"]:
        _need(all(item is None for item in observed), where + ": absence carries observed identity")
    elif value["kind"] == "FILE":
        _need(None not in observed[:3] and observed[3] is None, where + ": FILE snapshot fields")
    else:
        _need(value["identity"] is not None and value["tree"] is not None
              and value["bytes"] is None and value["file_sha256"] is None, where + ": DIR snapshot fields")


def _resolved(value, where):
    _need((value["view_receipt"] is not None) == (value["resolution"] == "COMMITTED"), where + ": resolution/view binding")


def _slot_release(value, where):
    if value["phase"] == "RELEASE_INTENT":
        _need(value["absent"] is False and value["previous"] is None, where + ": release intent fields")
    else:
        _need(value["absent"] is True and value["previous"] is not None, where + ": released fields")


def _category_rows(value, where):
    _need(value["taxonomy_sha256"] == hashlib.sha256(canonical(CATEGORY_TAXONOMY)).hexdigest(), where + ": taxonomy drift")
    previous = None
    for row in value["rows"]:
        ids = row["category_ids"]
        _need(ids and ids == sorted(set(ids)) and row["primary_category_id"] in ids, where + ": category membership")
        _need(previous is None or previous < row["candidate_id"], where + ": rows must be unique and sorted")
        previous = row["candidate_id"]


def _winner_rows(value, where):
    seen = set()
    for entry in value["entries"]:
        providers, winner = entry["providers"], entry["winner"]
        _need(providers and entry["path"] not in seen and entry["state"] != "FILE_FOLDER_CLASH", where + ": winner entry")
        seen.add(entry["path"])
        _need(all(p["kind"] != "OVERWRITE" for p in providers), where + ": unexpected overwrite content")
        mods = [p for p in providers if p["kind"] == "MOD"]
        ranks = [p["asset_rank"] for p in mods]
        _need(None not in ranks and ranks == sorted(set(ranks)) and providers[:len(mods)] == mods
              and all(p["asset_rank"] is None for p in providers[len(mods):]), where + ": provider priority order")
        enabled = [i for i, p in enumerate(providers) if p["enabled"]]
        if entry["state"] == "BOUND_LOOSE":
            _need(enabled and winner == enabled[0], where + ": winner must be the highest enabled provider")
        else:
            _need(winner is None and not enabled, where + ": unknown winner state")


SEMANTICS = {"TailSnapshot": _tail_snapshot, "Resolved": _resolved, "SlotRelease": _slot_release,
             "CategoryMap": _category_rows, "WinnerMap": _winner_rows}


def _check(value, spec, where="document"):
    if spec.endswith("?"):
        if value is None:
            return
        return _check(value, spec[:-1], where)
    if spec == "PluginNames":
        _need(type(value) is list and len(value) <= PLUGIN_ROWS_MAX, where + ": array bound")
        for item in value:
            _check(item, "S", where + "[]")
        return
    if spec.endswith("[]"):
        cap = 200000 if spec[:-2] in ("File", "TreeFile", "Directory", "ListingEntry", "Winner", "Provider", "Mapping", "PlannedFile", "W") else PLUGIN_ROWS_MAX if spec[:-2] == "Plugin" else 4096
        _need(type(value) is list and len(value) <= cap, where + ": array bound")
        for item in value:
            _check(item, spec[:-2], where + "[]")
        return
    if spec.startswith("="):
        if spec == "=1":
            _need(type(value) is int and value == 1, where)
        else:
            _need(type(value) is str and value in spec[1:].split("|"), where)
        return
    if spec in SCHEMAS:
        fields = dict(field.split(":", 1) for field in SCHEMAS[spec].split())
        _need(type(value) is dict and set(value) == set(fields), where + ": closed " + spec)
        for key, child in fields.items():
            _check(value[key], child, where + "." + key)
        if "schema" in fields:
            _need(value["sha256"] == seal(value)["sha256"], where + ": self hash")
        if spec in SEMANTICS:
            SEMANTICS[spec](value, where)
        return
    if spec == "ContentSource":
        _need(type(value) is dict and value.get("kind") in ("FILE", "BYTES"), where)
        return _check(value, "SourceFile" if value["kind"] == "FILE" else "SourceBytes", where)
    if spec == "Termination":
        _need(type(value) is dict, where)
        return _check(value, "RecoveredExtractionEnd" if "schema" in value else "ExtractionEnd", where)
    if spec in ("R", "W"):
        return _path(value, spec == "W")
    if spec == "A":
        return _absolute(value)
    if spec == "I":
        _need(type(value) is list and len(value) == 2 and all(type(v) is str and re.fullmatch(r"0|[1-9][0-9]{0,38}", v) for v in value), where)
    elif spec in ("U", "P", "N"):
        _need(type(value) is int and (-2**63 if spec == "N" else 1 if spec == "P" else 0) <= value <= 2**63 - 1, where)
    elif spec == "FT":
        _need(type(value) is str and re.fullmatch(r"[1-9][0-9]{0,19}", value) is not None and int(value) < 2**64, where)
    elif spec in ("B", "T", "F"):
        _need(type(value) is bool and (spec == "B" or value == (spec == "T")), where)
    elif spec in ("H", "C", "CRC", "ID"):
        pattern = {"H": r"[0-9a-f]{64}", "C": r"[0-9a-f]{40}", "CRC": r"[0-9a-f]{8}", "ID": r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"}[spec]
        _need(type(value) is str and re.fullmatch(pattern, value) is not None, where)
    elif spec == "S":
        _need(type(value) is str and 0 < len(value) <= 4096 and not any(ord(c) < 32 for c in value), where)
    elif spec in ("Phase", "Code"):
        _need(type(value) is str and value in (PHASES if spec == "Phase" else CODES), where)
    else:
        raise AssertionError("unknown internal schema " + spec)


def _json(data):
    def pairs(items):
        out = {}
        for key, value in items:
            _need(key not in out, "duplicate JSON key")
            out[key] = value
        return out
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
    except InstallError:
        raise
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise InstallError("S7_HARD_STOP", "invalid JSON evidence") from exc
    _need(canonical(obj) == data, "noncanonical evidence bytes")
    return obj


def _resolve(ref, evidence, spec=None):
    _check(ref, "Ref")
    _need(type(evidence) is dict and ref["path"] in evidence, "missing evidence: " + ref["path"])
    data = evidence[ref["path"]]
    _need(type(data) is bytes and len(data) <= 64 * 1024 * 1024 and len(data) == ref["bytes"]
          and hashlib.sha256(data).hexdigest() == ref["sha256"], "reference bytes: " + ref["path"])
    if spec is None:
        return data
    obj = _json(data)
    _check(obj, spec)
    return obj


def _same_ref(ref, document, evidence, spec):
    value = _resolve(ref, evidence, spec)
    _need(value == document, "referenced document drift")
    return value


def _unique(rows, field, name_key):
    _need(type(rows) is list and len(rows) <= 200000, "bounded observations required")
    result = {}
    for row in rows:
        _need(not field or type(row) is dict and field in row, "observation field")
        value = row[field] if field else row
        key = name_key(value)
        _need(key not in result, "duplicate/colliding " + str(value))
        result[key] = row
    return result


def _closure(dirs, files, name_key):
    directory = _unique(dirs, "", name_key)
    filemap = _unique(files, "path", name_key)
    _need(not (directory.keys() & filemap.keys()), "file/folder clash")
    for path in list(dirs) + [f["path"] for f in files]:
        parts = path.split("/")
        for end in range(1, len(parts)):
            parent = name_key("/".join(parts[:end]))
            _need(parent in directory and parent not in filemap, "missing directory closure")
    return directory, filemap


@_closed
def validate_install_contract(intent, *, expected, evidence, name_key):
    """Validate immutable pre-write Intent against independent sealed observations."""
    _check(intent, "Intent")
    _need(intent == expected, "current/sealed intent mismatch")
    _need(_inside(intent["new_work_root"], intent["work_parent"]["path"], name_key, equal=False), "work parent")
    for root in (intent["instance"], intent["mods_root"], intent["profiles_root"]):
        _need(not _inside(intent["new_work_root"], root["path"], name_key)
              and not _inside(root["path"], intent["new_work_root"], name_key), "work overlaps instance")
    _need(_inside(intent["mods_root"]["path"], intent["instance"]["path"], name_key, equal=False)
          and _inside(intent["profiles_root"]["path"], intent["instance"]["path"], name_key, equal=False), "instance roots")
    _need(0 < len(intent["new_mod_paths"]) <= 4096, "selected mods bound")
    _unique(intent["new_mod_paths"] + [intent["new_profile_path"]], "", name_key)
    _need(all(p.startswith("mods/") and p.count("/") == 1 for p in intent["new_mod_paths"])
          and intent["new_profile_path"].startswith("profiles/") and intent["new_profile_path"].count("/") == 1,
          "new destination namespace")
    for field in SCHEMAS["Bindings"].split():
        key, spec = field.split(":")
        if spec == "Ref":
            _resolve(intent["bindings"][key], evidence)
    for ref in [intent["normalization_qualification"], intent["pre_snapshot"], *intent["protection"].values()]:
        _resolve(ref, evidence)
    return intent


# Feature labels come from sealed planner categories, not Nexus numeric IDs.
# IDs are resolved ONLY against the qualified existing categories.dat interpretation.
CATEGORY_TAXONOMY = {"interface": "User Interface", "weather": "Weather and Lighting",
                     "sound": "Audio", "textures": "Models and Textures", "animation": "Animation",
                     "combat": "Combat", "bugfix": "Bug Fixes", "utility": "Utilities"}


@_closed
def build_category_map(selected, features, categories, *, plan_sha256, categories_file, expected_categories_file, name_key):
    _check(plan_sha256, "H")
    _check(categories_file, "File")
    _need(categories_file == expected_categories_file, "categories.dat changed")
    _check(selected, "ID[]")
    _unique(selected, "", name_key)
    _need(type(features) is dict and set(features) == set(selected), "complete selected feature map")
    _need(type(categories) is dict and all(type(k) is str and type(v) is int and 0 < v < 2 ** 63 for k, v in categories.items())
          and len(set(categories.values())) == len(categories), "qualified category interpretation")
    rows = []
    for candidate in sorted(selected):
        values = features[candidate]
        _need(type(values) is list and values and all(type(v) is str and v in CATEGORY_TAXONOMY for v in values)
              and len(values) == len(set(values)), "missing/unknown/duplicate taxonomy", "S7_NOT_QUALIFIED")
        _need(all(CATEGORY_TAXONOMY[v] in categories for v in values), "missing MO2 category", "S7_NOT_QUALIFIED")
        ids = sorted(categories[CATEGORY_TAXONOMY[v]] for v in values)
        rows.append({"candidate_id": candidate, "category_ids": ids, "primary_category_id": ids[0]})
    result = seal({"schema": "modops.s7-category-map.v1", "plan_sha256": plan_sha256,
                   "taxonomy_sha256": hashlib.sha256(canonical(CATEGORY_TAXONOMY)).hexdigest(),
                   "mo2_categories": categories_file, "rows": rows})
    _check(result, "CategoryMap")
    return result


@_closed
def _bind_fomod_answers(binding, *, sealed_binding, groups, name_key):
    """Bind strict ni_fomod observations; never parse XML or choose defaults here.

    groups is the strict evaluator's complete visible group projection, including
    options, required options, cardinality and a definitely true conditions_known.
    """
    _check(binding, "FomodBinding")
    _need(binding == sealed_binding, "FOMOD plan/XML/runtime/environment/mapping drift", "S7_NEEDS_OWNER_ACTION")
    _need(type(groups) is list and len(groups) <= 4096, "FOMOD groups")
    if binding["mode"] == "none":
        _need(binding["module_config_sha256"] is None and not binding["answers"] and not groups, "FOMOD none")
    else:
        _need(binding["module_config_sha256"] is not None, "FOMOD XML digest")
        answers = {}
        for answer in binding["answers"]:
            pair = (answer["step"], answer["group"])
            _need(pair not in answers, "ambiguous FOMOD group")
            _unique(answer["selected"], "", name_key)
            _need(answer["explicit_none"] == (not answer["selected"]), "explicit FOMOD none")
            answers[pair] = answer
        seen = set()
        for group in groups:
            _need(type(group) is dict and set(group) == {"step", "group", "options", "required", "minimum", "maximum", "conditions_known"}, "FOMOD group fields")
            _need(group["conditions_known"] is True, "unmodelled FOMOD predicate", "S7_NEEDS_OWNER_ACTION")
            _check(group["step"], "S", "FOMOD group step")
            _check(group["group"], "S", "FOMOD group name")
            _check(group["options"], "S[]", "FOMOD options")
            _check(group["required"], "S[]", "FOMOD required")
            _need(len(set(group["required"])) == len(group["required"]) and set(group["required"]) <= set(group["options"]),
                  "FOMOD required options must be unique members of the options")
            pair = (group["step"], group["group"])
            _need(pair not in seen and pair in answers, "missing/ambiguous FOMOD answer: " + repr(pair), "S7_NEEDS_OWNER_ACTION")
            seen.add(pair)
            options = _unique(group["options"], "", name_key)
            _need(type(group["minimum"]) is int and type(group["maximum"]) is int
                  and 0 <= group["minimum"] <= group["maximum"] <= len(options), "FOMOD cardinality")
            selected = answers[pair]["selected"]
            _need(set(selected) <= set(group["options"]) and set(group["required"]) <= set(selected)
                  and group["minimum"] <= len(selected) <= group["maximum"], "FOMOD selection: " + repr(pair), "S7_NEEDS_OWNER_ACTION")
        _need(set(answers) == seen, "unused FOMOD answers", "S7_NEEDS_OWNER_ACTION")
        _need(binding["mode"] != "required-only" or not groups, "required-only contains choice groups")
    _unique(binding["mapping"], "destination", name_key)
    return binding


@_closed
def bind_fomod_answers(binding, *, sealed_binding, groups, name_key, handoff):
    """Return the exact binding or raise with a complete inert ``error.handoff``.

    Provenance comes from the current sealed source, not inferred display names.
    The caller provides the full bounded handoff; this function never persists it.
    """
    _check(handoff, "Handoff")
    _check(sealed_binding, "FomodBinding")
    _need(handoff["candidate_id"] == sealed_binding["candidate_id"]
          and handoff["module_config_sha256"] == sealed_binding["module_config_sha256"],
          "handoff candidate/XML binding")
    try:
        return _bind_fomod_answers(binding, sealed_binding=sealed_binding, groups=groups, name_key=name_key)
    except InstallError as exc:
        exc.handoff = seal({**handoff, "reason": exc.detail})
        raise


@_closed
def build_file_winner_map(providers, asset_highest_first, *, plan_sha256, modlist_sha256, base_inventory, name_key):
    _check(plan_sha256, "H")
    _check(modlist_sha256, "H")
    _check(base_inventory, "Ref")
    _check(providers, "Provider[]")
    _check(asset_highest_first, "ID[]")
    _unique(asset_highest_first, "", name_key)
    ranks = {p: i for i, p in enumerate(asset_highest_first)}
    grouped = {}
    for provider in providers:
        _need(provider["kind"] != "OVERWRITE", "unexpected overwrite content")
        if provider["kind"] == "MOD":
            _need(provider["id"] in ranks and provider["asset_rank"] == ranks[provider["id"]], "asset priority drift")
            if name_key(provider["file"]["path"]) == name_key("meta.ini"):
                continue
        else:
            _need(provider["asset_rank"] is None, "base/CC rank must be null")
        grouped.setdefault(name_key(provider["file"]["path"]), []).append(provider)
    for path in grouped:
        parts = path.split("/")
        _need(not any("/".join(parts[:i]) in grouped for i in range(1, len(parts))), "file/folder clash")
    entries = []
    for path in sorted(grouped):
        rows = sorted(grouped[path], key=lambda p: (p["asset_rank"] if p["kind"] == "MOD" else len(ranks), p["kind"], p["id"]))
        _need(len({(p["kind"], p["id"]) for p in rows}) == len(rows), "duplicate provider path")
        enabled = [i for i, p in enumerate(rows) if p["enabled"]]
        _need(len([p for p in rows if p["kind"] in ("BASE", "CC") and p["enabled"]]) <= 1, "ambiguous base/CC loose provider")
        entries.append({"path": rows[0]["file"]["path"], "providers": rows,
                        "winner": enabled[0] if enabled else None, "state": "BOUND_LOOSE" if enabled else "UNKNOWN"})
    return seal({"schema": "modops.s7-file-winners.v1", "plan_sha256": plan_sha256,
                 "modlist_sha256": modlist_sha256, "base_inventory": base_inventory, "entries": entries})


@_closed
def bind_extraction_listing(archive, archive_format, entries, *, name_key):
    """Retain the existing extractor's parsed names/sizes and bind its CRC data.

    ZIP supplies ZipInfo.CRC integers unchanged in value. The existing 7z listing
    adapter supplies hex strings; only an empty native FILE may omit its CRC.
    This is not an archive parser or extraction engine.
    """
    _check(archive, "ArchiveInput")
    _need(archive_format in ("ZIP", "7Z", "RAR"), "archive format")
    _need(type(entries) is list and len(entries) <= 200000, "listing entries bound")
    bound = []
    for row in entries:
        _need(type(row) is dict and set(row) == {"path", "kind", "bytes", "crc32"}, "raw listing fields")
        _need(row["kind"] in ("DIR", "FILE"), "listing kind")
        crc = row["crc32"]
        if row["kind"] == "DIR":
            _need(row["bytes"] is None and crc is None, "directory listing fields")
        elif archive_format == "ZIP":
            _need(type(crc) is int and 0 <= crc <= 0xffffffff, "ZIP CRC value")
            crc = f"{crc:08x}"
        elif crc in (None, ""):
            _need(type(row["bytes"]) is int and row["bytes"] == 0, "missing native CRC on nonempty file")
            crc = "00000000"
        else:
            _need(type(crc) is str and re.fullmatch(r"[0-9A-Fa-f]{8}", crc) is not None, "malformed native CRC")
            crc = crc.lower()
        bound.append({**row, "crc32": crc})
    listing = seal({"schema": "modops.s7-extraction-listing.v1", "archive": archive,
                    "format": archive_format, "entries": bound})
    return validate_extraction_listing(listing, archive=archive, name_key=name_key)


@_closed
def validate_extraction_listing(listing, *, archive, name_key, inventory=None, partial=False):
    _check(listing, "ExtractionListing")
    _check(archive, "ArchiveInput")
    _need(listing["archive"] == archive, "archive identity/bytes drift")
    entries = _unique(listing["entries"], "path", name_key)
    dirs, files = {}, {}
    for key, entry in entries.items():
        if entry["kind"] == "DIR":
            _need(entry["bytes"] is None and entry["crc32"] is None, "directory size/CRC")
            dirs[key] = entry["path"]
        else:
            _need(entry["bytes"] is not None and entry["crc32"] is not None, "file size/CRC required")
            files[key] = entry
        parts = entry["path"].split("/")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            dirs.setdefault(name_key(parent), parent)
    _need(not dirs.keys() & files.keys(), "listing file/folder clash")
    _need(len(dirs) + len(files) <= 200000, "expanded listing cap")
    if inventory is not None:
        _check(inventory, "TreeInventory")
        actual_dirs, actual_files = _closure([d["path"] for d in inventory["dirs"]], inventory["files"], name_key)
        _need(actual_dirs.keys() <= dirs.keys() and actual_files.keys() <= files.keys(), "unlisted extraction node")
        if not partial:
            _need(actual_dirs.keys() == dirs.keys() and actual_files.keys() == files.keys(), "incomplete extraction")
        for key, row in actual_files.items():
            expected = files[key]
            _need(row["bytes"] <= expected["bytes"] if partial else row["bytes"] == expected["bytes"]
                  and row["crc32"] == expected["crc32"], "extraction size/CRC")
    return listing


def _process_gone(query, expected):
    _check(query, "ProcessEndQuery")
    _need(query["expected"] == expected, "process identity mismatch")
    state, observed = query["state"], query["observed"]
    if state == "NOT_FOUND":
        _need(observed is None and query["signaled"] is None and query["win32_error"] == 87, "definitive process absence")
    elif state == "EXITED":
        _need(observed == expected and query["signaled"] is True and query["win32_error"] is None, "process not ended")
    else:
        _need(observed is not None and observed["pid"] == expected["pid"]
              and observed["creation_filetime"] != expected["creation_filetime"]
              and type(query["signaled"]) is bool and query["win32_error"] is None, "PID reuse proof")


def _job_gone(query, expected):
    _check(query, "JobEndQuery")
    _need(query["job"] == expected, "job identity mismatch")
    _need(0 <= query["snapshot_count"] <= 4096 and len(query["candidates"]) <= query["snapshot_count"], "process snapshot cap")
    _need(len({c["pid"] for c in query["candidates"]}) == len(query["candidates"]), "duplicate process query")
    if query["state"] == "EMPTY":
        _need(query["active_processes"] == 0 and query["limits_match"] is True and query["open_error"] is None, "job not empty")
    else:
        _need(query["active_processes"] is None and query["limits_match"] is None and query["open_error"] == 2, "job absence proof")
    for candidate in query["candidates"]:
        if candidate["state"] == "EXITED":
            _need(candidate["creation_filetime"] is not None and candidate["signaled"] is True and candidate["win32_error"] is None, "live/unknown child")
        else:
            _need(candidate["creation_filetime"] is None and candidate["signaled"] is None and candidate["win32_error"] == 87, "unknown child absence")


def _extract_context(intent):
    _check(intent, "ExtractIntent")
    if intent["backend"] == "ZIP_STDLIB":
        _need(intent["job"] is None and intent["timeout_ms"] is None and intent["argv"] == [], "ZIP native fields")
    else:
        _need(intent["job"] is not None and type(intent["timeout_ms"]) is int and 0 < intent["timeout_ms"] <= 1800000
              and intent["argv"], "native extraction context")
        job = intent["job"]
        _need(job["name"].startswith("Global\\SkyrimModOps.S7.Extract.") and len(job["name"]) <= 240
              and job["name"].endswith("." + job["nonce"]), "prearmed job name")


@_closed
def validate_extraction_abort(aborted, *, intent_event, intent, listing, evidence, name_key, runner_contract=None):
    _check(aborted, "ExtractAborted")
    _extract_context(intent)
    _need(aborted["intent_event"] == intent_event, "abort intent mismatch")
    termination = aborted["termination"]
    _need("schema" not in termination, "use explicit recovery validator for recovered abort")
    _need(termination["backend"] == intent["backend"], "abort backend mismatch")
    _need("CLEANUP_UNPROVEN" not in termination["original_code"], "unproven cleanup never qualifies as abort")
    if intent["backend"] == "ZIP_STDLIB":
        _need(termination["reason"] == "ZIP_RAISED" and termination["proof"] == "ZIP_UNWOUND"
              and all(termination[k] is None for k in ("exit_code", "runner_contract", "child_exited", "job_tree_gone")), "ZIP unwind proof")
    else:
        _need(termination["child_exited"] is True and termination["job_tree_gone"] is True
              and runner_contract is not None and termination["runner_contract"] == runner_contract, "native termination proof")
        _resolve(runner_contract, evidence, "RunnerContract")
        if termination["reason"] == "NONZERO_EXIT":
            _need(type(termination["exit_code"]) is int and termination["exit_code"] != 0
                  and termination["proof"] == "RETURN_AFTER_JOB_GONE", "nonzero exit proof")
        else:
            _need(termination["reason"] == "DEADLINE" and termination["exit_code"] is None
                  and termination["proof"] == "TIMEOUT_AFTER_JOB_GONE", "deadline proof")
    inventory = _resolve(aborted["inventory"], evidence, "TreeInventory")
    _need(inventory["root"] == intent["root"], "extraction root drift")
    _same_ref(intent["listing"], listing, evidence, "ExtractionListing")
    validate_extraction_listing(listing, archive=intent["archive"], name_key=name_key, inventory=inventory, partial=True)
    return aborted


@_closed
def validate_extraction_recovery(recovery, *, intent_event, intent, listing, inventory, evidence, name_key, extracted=None):
    _check(recovery, "RecoveredExtractionEnd")
    _extract_context(intent)
    _need(recovery["intent_event"] == intent_event and recovery["backend"] == intent["backend"]
          and recovery["installer"] == intent["installer"] and recovery["job"] == intent["job"], "recovery original bindings")
    _process_gone(_resolve(recovery["process_query"], evidence, "ProcessEndQuery"), intent["installer"])
    if intent["job"] is None:
        _need(all(recovery[k] is None for k in ("job_state", "job_members", "job_query")), "ZIP recovery job fields")
    else:
        query = _resolve(recovery["job_query"], evidence, "JobEndQuery")
        _job_gone(query, intent["job"])
        _need(recovery["job_state"] == query["state"] and recovery["job_members"] == query["active_processes"], "recovery job observation")
    _need(inventory["root"] == intent["root"], "recovery root drift")
    _same_ref(intent["listing"], listing, evidence, "ExtractionListing")
    if extracted is None:
        _need(recovery["source_outcome"] is None, "unexpected prior extraction outcome")
        validate_extraction_listing(listing, archive=intent["archive"], name_key=name_key, inventory=inventory, partial=True)
    else:
        event = _resolve(recovery["source_outcome"], evidence, "Journal")
        _need(event["phase"] == "STAGE_EXTRACTED" and event["extracted"] == extracted
              and extracted["intent_event"] == intent_event, "preserve original EXTRACTED")
        _same_ref(extracted["inventory"], inventory, evidence, "TreeInventory")
        validate_extraction_listing(listing, archive=intent["archive"], name_key=name_key, inventory=inventory)
    return recovery


def _source_bytes(source, size, digest, evidence, content):
    _check(source, "ContentSource")
    if source["kind"] == "BYTES":
        data = _resolve(source["content"], evidence)
    else:
        file = source["file"]
        _need(file["bytes"] == size and file["sha256"] == digest, "source binding")
        key = source["root"]["path"].replace("\\", "/").rstrip("/") + "/" + file["path"]
        _need(key in content, "unavailable immutable source")
        data = content[key]
    _need(type(data) is bytes and len(data) == size and hashlib.sha256(data).hexdigest() == digest,
          "source full bytes/hash")
    return data


def _prefix(data, size, digest, source):
    _need(type(data) is bytes and len(data) == size and hashlib.sha256(data).hexdigest() == digest,
          "observed file bytes/hash")
    _need(size <= len(source) and source.startswith(data), "partial file exceeds or differs from source prefix")


@_closed
def validate_intent_recovery(recovery, *, source_event, observation, evidence, content, name_key):
    """Prove only protective closure of a dead writer's original intent.

    content maps exact absolute observation/source paths to bounded bytes. DIR
    tails admit no files, even files named in StageTreePlan (disposition A-3).
    """
    _check(recovery, "IntentRecovery")
    source_spec = "SlotRelease" if recovery["kind"] == "SLOT_RELEASE" else "Journal"
    _check(source_event, source_spec)
    _same_ref(recovery["intent_event"], source_event, evidence, source_spec)
    _same_ref(recovery["observation"], observation, evidence, "TailSnapshot")
    actor = source_event["actor"]
    _need(recovery["installer"] == actor["installer"] and recovery["job"] == actor["job"],
          "original writer identity")
    _need(recovery["actor"]["job"] is None
          and recovery["actor"]["installer"] != actor["installer"], "recovery actor")
    _process_gone(_resolve(recovery["process_query"], evidence, "ProcessEndQuery"), actor["installer"])
    if actor["job"] is None:
        _need(recovery["job_query"] is None, "unexpected recovery job")
    else:
        _job_gone(_resolve(recovery["job_query"], evidence, "JobEndQuery"), actor["job"])
    absent = observation["absent"]
    phase, kind = source_event["phase"], recovery["kind"]
    if phase == "STAGE_WRITE_INTENT":
        write = source_event["stage_write"]
        _need(write is not None and kind == write["kind"], "stage recovery kind")
        _stage_write(write)
        _need(_same_path(observation["path"], write["path"], name_key)
              and observation["parent"]["identity"] == write["parent_identity"]
              and _same_path(ntpath.dirname(write["path"]), observation["parent"]["path"], name_key),
              "original path/parent")
        _need(observation["kind"] == ("FILE" if kind == "FILE" else "DIR"), "tail kind drift")
        if kind == "FILE":
            source = _source_bytes(write["expected_content"], write["expected_bytes"],
                                   write["expected_sha256"], evidence, content)
            if not absent:
                _need(observation["path"] in content, "missing observed bytes")
                _prefix(content[observation["path"]], observation["bytes"], observation["file_sha256"], source)
        else:
            _need(kind != "TREE" or not absent, "TREE root vanished")
        if kind != "FILE" and not absent:
            tree = _resolve(observation["tree"], evidence, "TreeInventory")
            _need(_same_path(tree["root"]["path"], observation["path"], name_key)
                  and tree["root"]["identity"] == observation["identity"], "tail tree root")
            dirs, files = _closure([d["path"] for d in tree["dirs"]], tree["files"], name_key)
            if kind == "DIR":
                _need(not files, "DIR tail contains foreign FILE")
            else:
                _need(observation["identity"] == write["expected_root_identity"], "TREE root replacement")
            if write["inventory"] is None:
                _need(not dirs and not files, "empty-only DIR tail")
            else:
                plan = _resolve(write["inventory"], evidence, "StageTreePlan")
                planned_dirs, planned_files = _closure(plan["dirs"], plan["files"], name_key)
                _need(dirs.keys() <= planned_dirs.keys() and files.keys() <= planned_files.keys(), "tail outside plan")
                for key, row in files.items():
                    planned = planned_files[key]
                    source = _source_bytes(planned["source"], planned["bytes"], planned["sha256"], evidence, content)
                    path = observation["path"].replace("\\", "/").rstrip("/") + "/" + row["path"]
                    _need(path in content, "missing tail file bytes")
                    _prefix(content[path], row["bytes"], row["sha256"], source)
    elif phase in ("LEASE_INTENT", "LEASE_RELEASE_INTENT"):
        _need(kind == ("LEASE" if phase == "LEASE_INTENT" else "LEASE_RELEASE"), "lease recovery kind")
        original = source_event
        abandoned = None
        if phase == "LEASE_RELEASE_INTENT":
            held = source_event["lease_held"]
            if held is None:
                proof = _resolve(source_event["intent_recovery"], evidence, "IntentRecovery")
                _need(proof["kind"] == "LEASE", "abandoned lease proof")
                abandoned = _resolve(proof["observation"], evidence, "TailSnapshot")
                original = _resolve(proof["intent_event"], evidence, "Journal")
            else:
                original = _resolve(held["intent_event"], evidence, "Journal")
            _need(original["phase"] == "LEASE_INTENT", "lease origin")
        lease = original["lease_intent"]
        _need(lease is not None and observation["kind"] == "FILE"
              and _same_path(observation["path"], lease["path"], name_key)
              and observation["parent"]["identity"] == lease["parent_identity"], "lease tail binding")
        data = _resolve(lease["content"], evidence)
        _need(len(data) == lease["bytes"] and hashlib.sha256(data).hexdigest() == lease["sha256"], "lease content")
        if lease["borrowed"]:
            _need(not absent and lease["parent_receipt"] is not None, "borrowed lease must remain")
            _resolve(lease["parent_receipt"], evidence)
        if not absent:
            _need(observation["path"] in content, "lease observed bytes")
            _prefix(content[observation["path"]], observation["bytes"], observation["file_sha256"], data)
            if abandoned is not None:
                _need(not lease["borrowed"] and not abandoned["absent"]
                      and all(observation[k] == abandoned[k] for k in ("path", "identity", "bytes", "file_sha256")),
                      "abandoned lease exact partial bytes/identity")
            elif phase == "LEASE_RELEASE_INTENT" or lease["borrowed"]:
                _need(observation["bytes"] == len(data), "release/borrowed lease full bytes")
                if phase == "LEASE_RELEASE_INTENT":
                    _need(observation["identity"] == source_event["lease_held"]["identity"], "foreign lease identity")
    elif phase == "STAGE_SCRATCH_REMOVE_INTENT":
        _need(kind == "SCRATCH_REMOVE" and source_event["scratch"] is not None, "scratch recovery kind")
        scratch = source_event["scratch"]
        _need(_same_path(observation["path"], scratch["root"]["path"], name_key) and observation["kind"] == "DIR", "scratch path")
        original = _resolve(scratch["inventory"], evidence, "TreeInventory")
        _need(original["root"] == scratch["root"], "scratch inventory root")
        if not absent:
            current = _resolve(observation["tree"], evidence, "TreeInventory")
            _need(current["root"] == original["root"]
                  and observation["identity"] == original["root"]["identity"], "scratch replacement")
            for field in ("dirs", "files"):
                previous = _unique(original[field], "path", name_key)
                present = _unique(current[field], "path", name_key)
                _need(all(key in previous and row == previous[key] for key, row in present.items()),
                      "remaining scratch not exact recorded subset")
    elif phase == "RELEASE_INTENT":
        _need(kind == "SLOT_RELEASE" and source_event["previous"] is None and source_event["absent"] is False,
              "slot release source")
        slot = source_event["slot"]
        _need(_same_path(observation["path"], slot["path"], name_key) and observation["kind"] == "FILE", "slot release path")
        resolved = _resolve(source_event["resolved"], evidence, "Resolved")
        _need(resolved["pending"] == source_event["pending"], "slot resolved pending")
        pending = _resolve(source_event["pending"], evidence, "Pending")
        if not absent:
            _need(observation["identity"] == slot["identity"] and observation["path"] in content,
                  "replacement slot")
            data = canonical(pending)
            _prefix(content[observation["path"]], observation["bytes"], observation["file_sha256"], data)
            _need(observation["bytes"] == len(data), "slot full pending bytes")
    else:
        _need(False, "unsupported source intent tail")
    return recovery


def _stage_write(write):
    _check(write, "StageWrite")
    kind = write["kind"]
    if kind == "DIR":
        _need(all(write[k] is None for k in ("expected_root_identity", "expected_bytes", "expected_sha256", "expected_content")),
              "DIR write fields")
    elif kind == "FILE":
        _need(write["expected_root_identity"] is None and write["inventory"] is None
              and all(write[k] is not None for k in ("expected_bytes", "expected_sha256", "expected_content")), "FILE write fields")
    else:
        _need(write["expected_root_identity"] is not None and write["inventory"] is not None
              and all(write[k] is None for k in ("expected_bytes", "expected_sha256", "expected_content")), "TREE write fields")


def _entry_bound(entry, intent):
    """R_install binds this run and this exact Intent (self-hash or exact-byte hash)."""
    _need(entry["run_id"] == intent["run_id"]
          and entry["evidence_sha256"] in (intent["sha256"], hashlib.sha256(canonical(intent)).hexdigest()),
          "entry receipt not bound to this Intent")


def _tree_matches_plan(inventory, plan, name_key):
    dirs, files = _closure([d["path"] for d in inventory["dirs"]], inventory["files"], name_key)
    planned_dirs, planned_files = _closure(plan["dirs"], plan["files"], name_key)
    _need(dirs.keys() == planned_dirs.keys() and files.keys() == planned_files.keys(), "tree differs from plan")
    for key, row in files.items():
        _need(row["bytes"] == planned_files[key]["bytes"] and row["sha256"] == planned_files[key]["sha256"],
              "tree file differs from plan")


def _owned_inventory(owner, evidence):
    """The inventory Ref that an owning scratch event journaled, or None when it owns none."""
    if owner["phase"] == "STAGE_EXTRACTED":
        return owner["extracted"]["inventory"]
    if owner["phase"] == "STAGE_EXTRACT_ABORTED":
        return owner["extract_aborted"]["inventory"]
    if owner["phase"] == "STAGE_WRITTEN" and owner["created"]["kind"] == "TREE":
        return owner["created"]["inventory"]
    if owner["phase"] == "INTENT_ABORTED":
        proof = _resolve(owner["intent_recovery"], evidence, "IntentRecovery")
        return _resolve(proof["observation"], evidence, "TailSnapshot")["tree"]
    return None


@_closed
def validate_install_journal(events, *, intent, intent_ref, entry_receipt, evidence, name_key, archive_count,
                             runner_contract=None):
    """Validate a gap-free immutable prefix, including outstanding intent tails.

    runner_contract is the independently admitted RunnerContract Ref; a native
    extraction abort cannot validate without it.
    """
    _check(intent, "Intent")
    _same_ref(intent_ref, intent, evidence, "Intent")
    _entry_bound(_resolve(entry_receipt, evidence, "EntryReceipt"), intent)
    _need(type(archive_count) is int and 0 <= archive_count <= 4096, "archive count")
    _need(type(events) is list and 0 < len(events) <= 16 * archive_count + 128, "per-archive journal budget")
    _need(sum(len(canonical(e)) for e in events) <= JOURNAL_BYTES_MAX, "journal byte budget")
    pending, binding, state = None, None, "START"
    aborted = False
    lease, held, abandoned_lease = "NONE", None, None
    payloads = {"STAGE_WRITE_INTENT": "stage_write", "STAGE_WRITTEN": "created",
                "STAGE_EXTRACT_INTENT": "extract_intent", "STAGE_EXTRACTED": "extracted",
                "STAGE_EXTRACT_ABORTED": "extract_aborted", "STAGE_SCRATCH_REMOVE_INTENT": "scratch",
                "STAGE_SCRATCH_REMOVED": "scratch", "LEASE_INTENT": "lease_intent",
                "LEASE_HELD": "lease_held", "LEASE_RELEASE_INTENT": "lease_held", "LEASE_RELEASED": "lease_held"}
    pairs = {"LEASE_INTENT": {"LEASE_HELD", "INTENT_ABORTED"},
             "LEASE_RELEASE_INTENT": {"LEASE_RELEASED"},
             "STAGE_WRITE_INTENT": {"STAGE_WRITTEN", "INTENT_ABORTED"},
             "STAGE_EXTRACT_INTENT": {"STAGE_EXTRACTED", "STAGE_EXTRACT_ABORTED"},
             "STAGE_SCRATCH_REMOVE_INTENT": {"STAGE_SCRATCH_REMOVED"},
             "PUBLISH_INTENT": {"PUBLISHED"}, "ROLLBACK_INTENT": {"REMOVED"}}
    all_payloads = set(payloads.values())
    completed_extracts, removed_roots, created, prior = set(), set(), {}, {}
    for index, event in enumerate(events):
        _check(event, "Journal")
        phase = event["phase"]
        _need(event["sequence"] == index and event["previous_sha256"] == (events[index - 1]["sha256"] if index else None),
              "journal chain gap")
        _need(all(event[k] == intent[k] for k in ("run_id", "trial_id", "operation_id"))
              and event["intent"] == intent_ref and event["entry_receipt"] == entry_receipt, "journal operation binding")
        _need(index != 0 or phase == "PREPARED", "journal must start PREPARED")
        _need(index == 0 or phase != "PREPARED", "duplicate PREPARED")
        for field in all_payloads:
            if field == "lease_held" and phase in ("LEASE_RELEASE_INTENT", "LEASE_RELEASED"):
                continue  # checked with the lease pair below: aborted-lease pairs carry recovery instead
            _need((event[field] is not None) == (payloads.get(phase) == field), "journal payload: " + phase + "/" + field)
        recovery = event["intent_recovery"]
        _need(recovery is None or phase in
              ("INTENT_ABORTED", "STAGE_SCRATCH_REMOVED", "LEASE_RELEASE_INTENT", "LEASE_RELEASED"),
              "unexpected intent recovery")
        if phase == "INTENT_ABORTED":
            _need(recovery is not None, "abort needs recovery proof")
            _resolve(recovery, evidence, "IntentRecovery")
        if pending is not None:
            _need(phase in pairs[pending["phase"]] or phase in ("HARD_STOP", "ROLLBACK_FAILED"), "unclosed intent")
            if phase not in ("HARD_STOP", "ROLLBACK_FAILED"):
                recovered_abort = phase == "STAGE_EXTRACT_ABORTED" and "schema" in event["extract_aborted"]["termination"]
                if event["actor"] != pending["actor"]:
                    _need(recovered_abort or (recovery is not None and recovery != pending["intent_recovery"]),
                          "completion actor changed without recovery")
                else:
                    _need(not recovered_abort and phase != "INTENT_ABORTED", "recovery needs a different actor")
                if recovery is not None and recovery != pending["intent_recovery"]:
                    proof = _resolve(recovery, evidence, "IntentRecovery")
                    expected_kind = {"LEASE_INTENT": "LEASE", "LEASE_RELEASE_INTENT": "LEASE_RELEASE",
                                     "STAGE_SCRATCH_REMOVE_INTENT": "SCRATCH_REMOVE"}.get(pending["phase"])
                    if pending["phase"] == "STAGE_WRITE_INTENT":
                        expected_kind = pending["stage_write"]["kind"]
                    _same_ref(proof["intent_event"], pending, evidence, "Journal")
                    _need(proof["kind"] == expected_kind and proof["actor"] == event["actor"], "recovery proof binding")
            if phase == "STAGE_WRITTEN":
                write, made = pending["stage_write"], event["created"]
                _need(made["kind"] == write["kind"] and _same_path(made["path"], write["path"], name_key), "stage pair")
                if write["kind"] == "FILE":
                    _need(made["bytes"] == write["expected_bytes"] and made["sha256"] == write["expected_sha256"]
                          and made["inventory"] is None, "file completion bytes")
                else:
                    _need(made["bytes"] is None and made["sha256"] is None, "directory completion fields")
                    if write["kind"] == "TREE":
                        _need(made["identity"] == write["expected_root_identity"] and made["inventory"] is not None,
                              "tree completion identity")
                        inventory = _resolve(made["inventory"], evidence, "TreeInventory")
                        _need(inventory["root"] == {"path": made["path"], "identity": made["identity"]}, "tree completion root")
                        _tree_matches_plan(inventory, _resolve(write["inventory"], evidence, "StageTreePlan"), name_key)
                created[name_key(made["path"].replace("\\", "/").rstrip("/"))] = (made["kind"], made["identity"])
            if phase == "LEASE_HELD":
                _same_ref(event["lease_held"]["intent_event"], pending, evidence, "Journal")
                held = event["lease_held"]
            if phase in ("STAGE_EXTRACTED", "STAGE_EXTRACT_ABORTED"):
                outcome = event[payloads[phase]]
                _same_ref(outcome["intent_event"], pending, evidence, "Journal")
                _need(outcome["intent_event"]["sha256"] not in completed_extracts, "duplicate extraction outcome")
                completed_extracts.add(outcome["intent_event"]["sha256"])
                aborted |= phase == "STAGE_EXTRACT_ABORTED"
                extraction = pending["extract_intent"]
                listing = _resolve(extraction["listing"], evidence, "ExtractionListing")
                tree = _resolve(outcome["inventory"], evidence, "TreeInventory")
                _need(tree["root"] == extraction["root"], "extraction outcome root")
                if phase == "STAGE_EXTRACTED":
                    validate_extraction_listing(listing, archive=extraction["archive"], name_key=name_key, inventory=tree)
                elif "schema" in outcome["termination"]:
                    validate_extraction_recovery(outcome["termination"], intent_event=outcome["intent_event"],
                                                 intent=extraction, listing=listing, inventory=tree,
                                                 evidence=evidence, name_key=name_key)
                else:
                    validate_extraction_abort(outcome, intent_event=outcome["intent_event"], intent=extraction,
                                              listing=listing, evidence=evidence, name_key=name_key,
                                              runner_contract=runner_contract)
            if phase in ("STAGE_SCRATCH_REMOVED", "LEASE_RELEASED"):
                _need(event[payloads[phase]] == pending[payloads[phase]], "release/removal pair drift")
            if phase in ("PUBLISHED", "REMOVED"):
                _need(event["nodes"] == pending["nodes"], "publication/rollback node drift")
            pending = None
        else:
            _need(phase not in {"LEASE_HELD", "LEASE_RELEASED", "STAGE_WRITTEN", "STAGE_EXTRACTED",
                               "STAGE_EXTRACT_ABORTED", "STAGE_SCRATCH_REMOVED", "PUBLISHED", "REMOVED", "INTENT_ABORTED"},
                  "completion without intent")
        if phase in pairs:
            pending = event
        if phase == "LEASE_INTENT":
            _need(lease == "NONE" and state == "START" and not aborted, "lease must be the first single pair")
            lease = "INTENT"
        elif phase == "INTENT_ABORTED":
            aborted = True
            if prior[event["previous_sha256"]]["phase"] == "LEASE_INTENT":
                snapshot = _resolve(_resolve(recovery, evidence, "IntentRecovery")["observation"], evidence, "TailSnapshot")
                lease, abandoned_lease = ("CLEAR", None) if snapshot["absent"] else ("ABORTED", recovery)
        elif phase == "LEASE_HELD":
            lease, state = "HELD", phase
        elif phase == "LEASE_RELEASE_INTENT":
            _need(lease in ("HELD", "ABORTED"), "lease release without a held or abandoned lease")
            if lease == "HELD":
                _need(event["lease_held"] == held and recovery is None, "release must name the held lease")
            else:
                _need(event["lease_held"] is None and recovery == abandoned_lease,
                      "abandoned lease release must carry its abort proof and no held lease")
            lease = "RELEASING"
        elif phase == "LEASE_RELEASED":
            lease = "CLEAR"
        elif phase == "STAGE_WRITE_INTENT":
            write = event["stage_write"]
            _stage_write(write)
            _need(lease == "HELD" and state in ("LEASE_HELD", "STAGING") and not aborted, "stage before lease/after abort")
            _need(_inside(write["path"], intent["new_work_root"], name_key), "stage outside work root")
            parent = write["path"].replace("\\", "/").rstrip("/").rsplit("/", 1)[0]
            if _same_path(write["path"], intent["new_work_root"], name_key):
                _need(write["parent_identity"] == intent["work_parent"]["identity"], "stage parent is not the Intent work parent")
            else:
                _need(created.get(name_key(parent)) == ("DIR", write["parent_identity"]), "stage parent was not created as a directory")
            _need(write["kind"] != "TREE" or created.get(name_key(write["path"].replace("\\", "/").rstrip("/")))
                  == ("DIR", write["expected_root_identity"]), "TREE root was not exclusively created")
            state = "STAGING"
        elif phase == "STAGE_EXTRACT_INTENT":
            extraction = event["extract_intent"]
            _extract_context(extraction)
            _need(extraction["installer"] == event["actor"]["installer"]
                  and extraction["job"] == event["actor"]["job"], "extraction actor")
            _need(lease == "HELD" and state == "STAGING" and not aborted, "extraction outside staging")
            _need(_inside(extraction["root"]["path"], intent["new_work_root"], name_key)
                  and created.get(name_key(extraction["root"]["path"].replace("\\", "/").rstrip("/")))
                  == ("DIR", extraction["root"]["identity"]), "extraction root was not exclusively created")
        elif phase == "STAGE_SCRATCH_REMOVE_INTENT":
            scratch = event["scratch"]
            owner = _resolve(scratch["ownership_event"], evidence, "Journal")
            _need(prior.get(owner["sha256"]) == owner, "scratch ownership event is not in this prefix")
            tree = _resolve(scratch["inventory"], evidence, "TreeInventory")
            _need(tree["root"] == scratch["root"], "scratch inventory root")
            key = name_key(scratch["root"]["path"].replace("\\", "/").rstrip("/"))
            _need(key not in removed_roots, "duplicate scratch removal")
            removed_roots.add(key)
            owned = _owned_inventory(owner, evidence)
            _need(owned is not None and _same_content(owned, scratch["inventory"]), "scratch inventory differs from owned inventory")
            if scratch["recovery"] is not None:
                recovered = _resolve(scratch["recovery"], evidence, "RecoveredExtractionEnd")
                _need(recovered["source_outcome"] is not None and _same_content(recovered["source_outcome"], scratch["ownership_event"]),
                      "recovery must preserve original EXTRACTED")
        elif phase == "STAGING_COMPLETE":
            _need(state == "STAGING" and not aborted, "invalid staging completion")
            state = phase
        elif phase == "STAGED_BOUND":
            _need(state == "STAGING_COMPLETE" and event["staged_binding"] is not None, "binding before complete stage")
            binding, state = event["staged_binding"], phase
        elif phase == "PUBLISH_INTENT":
            _need(state in ("STAGED_BOUND", "PUBLISHED") and not aborted, "publication before binding/after abort")
        elif phase == "PUBLISHED":
            state = phase
        elif phase in ("VERIFIED", "COMMITTED", "VIEW_VERIFIED"):
            _need(state == {"VERIFIED": "PUBLISHED", "COMMITTED": "VERIFIED", "VIEW_VERIFIED": "COMMITTED"}[phase],
                  "invalid commit/view transition")
            state = phase
        elif phase in ("ROLLBACK_INTENT", "ROLLED_BACK"):
            _need(state not in ("COMMITTED", "VIEW_VERIFIED"), "cannot roll back committed install")
            state = "ROLLBACK"
        elif phase == "PRESTAGE_VERIFIED":
            _need(state in ("START", "LEASE_HELD") and not aborted, "NO_STAGE after staging")
            state = phase
        elif phase == "PRESTAGE_RESOLVED":
            _need(state == "PRESTAGE_VERIFIED", "NO_STAGE without verification")
            state = phase
        _need(event["staged_binding"] == binding, "staged binding changed")
        if phase in ("VIEW_VERIFIED", "ROLLED_BACK", "PRESTAGE_RESOLVED"):
            _need(lease in ("NONE", "CLEAR"), "lease must be released before a resolving terminal")
        if phase in ("HARD_STOP", "ROLLBACK_FAILED", "ROLLED_BACK", "PRESTAGE_RESOLVED", "VIEW_VERIFIED"):
            _need(index == len(events) - 1, "events after terminal")
        prior[event["sha256"]] = event
    return events


def _archive_required(archive, orders, name_key):
    """An archive is required when its provider is selected or an associated plugin is in the final order."""
    plugins = {name_key(name) for name in orders["plugin_earliest_first"]}
    return archive["provider"] in orders["asset_highest_first"] or any(name_key(n) in plugins for n in archive["associated_plugins"])


def _game_inventory(game, expected, name_key, orders):
    _check(game, "GameInventory")
    _need(game == expected, "base/CC inventory drift")
    _unique(game["masters"], "name", name_key)
    _unique(game["archives"], "file", lambda f: name_key(f["path"]))
    _need(all(p["base_or_cc"] and p["enabled"] for p in game["masters"]), "base/CC master flags")
    for archive in game["archives"]:
        if archive["format"] == "BA2":
            _need(archive["enabled"] == "UNSUPPORTED", "BA2 cannot imply enabled or disabled")
        if archive["enabled"] in ("UNKNOWN", "UNSUPPORTED"):
            _need(not _archive_required(archive, orders, name_key), "required archive loading not qualified", "S7_NOT_QUALIFIED")


@_closed
def validate_staged_binding(binding, *, intent, expected, evidence, name_key):
    _check(binding, "StagedBinding")
    _need(binding == expected, "staged binding drift")
    _same_ref(binding["intent"], intent, evidence, "Intent")
    _need(all(binding[k] == intent[k] for k in ("run_id", "trial_id", "operation_id")), "staged operation")
    complete = _resolve(binding["stage_complete_journal"], evidence, "Journal")
    _need(complete["phase"] == "STAGING_COMPLETE" and complete["staged_binding"] is None
          and complete["intent"] == binding["intent"], "stage prefix must precede binding")
    _resolve(binding["staged_inventory"], evidence)
    _need(sum(1 for node in binding["nodes"] if node["kind"] == "PROFILE") == 1, "exactly one staged profile required")
    destinations = _unique(binding["nodes"], "destination", name_key)
    expected_paths = intent["new_mod_paths"] + [intent["new_profile_path"]]
    _need(set(destinations) == {name_key(p) for p in expected_paths}, "staged destination coverage")
    _unique(binding["nodes"], "staged_path", name_key)
    for node in binding["nodes"]:
        _need(_inside(node["staged_path"], intent["new_work_root"], name_key), "staged node outside work")
        _need(node["kind"] == ("PROFILE" if name_key(node["destination"]) == name_key(intent["new_profile_path"]) else "MOD"), "staged node kind")
        target = intent["profiles_root"] if node["kind"] == "PROFILE" else intent["mods_root"]
        _need(node["identity"][0] == target["identity"][0], "cross-volume publication")
        tree = _resolve(node["inventory"], evidence, "TreeInventory")
        _need(tree["root"] == {"path": node["staged_path"], "identity": node["identity"]}, "staged root identity")
        _closure([d["path"] for d in tree["dirs"]], tree["files"], name_key)
    normalization = _resolve(binding["normalization"], evidence, "NormalizationPlan")
    _need(normalization["instance"] == intent["instance"] and normalization["profile_path"] == intent["new_profile_path"]
          and normalization["mod_paths"] == intent["new_mod_paths"], "normalization targets")
    eligible = {intent["new_profile_path"] + "/" + n for n in ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt")}
    eligible.update(p + "/meta.ini" for p in intent["new_mod_paths"])
    _unique(normalization["rows"], "path", name_key)
    for row in normalization["rows"]:
        _need(row["path"] in eligible and row["before"]["path"] == row["path"], "normalization exact eligible path")
        destination, relative = row["path"].rsplit("/", 1)
        node = destinations[name_key(destination)]
        tree = _resolve(node["inventory"], evidence, "TreeInventory")
        files = _unique(tree["files"], "path", name_key)
        before = files.get(name_key(relative))
        _need(before is not None and all(row["before"][k] == before[k] for k in ("identity", "bytes", "sha256")), "normalization before identity/bytes")
        _resolve(row["qualification"], evidence)
    categories = _resolve(binding["categories"], evidence, "CategoryMap")
    winners = _resolve(binding["winners"], evidence, "WinnerMap")
    game = _resolve(binding["game_inventory"], evidence, "GameInventory")
    _game_inventory(game, game, name_key, binding["orders"])
    _need(categories["mo2_categories"] == intent["category_taxonomy"], "categories.dat differs from the Intent file")
    _need(len(categories["rows"]) == len(intent["new_mod_paths"]), "category map must cover every selected mod once")
    orders = binding["orders"]
    candidates = {row["candidate_id"] for row in categories["rows"]}
    _need(len(set(orders["asset_highest_first"])) == len(orders["asset_highest_first"])
          and set(orders["asset_highest_first"]) == candidates, "asset order must cover the selected mods exactly once")
    enabled = _unique([p for p in orders["plugin_metadata"] if p["enabled"]], "name", name_key)
    _need(len(orders["plugin_earliest_first"]) == len(enabled)
          and {name_key(n) for n in orders["plugin_earliest_first"]} == set(enabled),
          "plugin order must list exactly the enabled plugin metadata")
    plans = {categories["plan_sha256"], winners["plan_sha256"]}
    fomod_ids = set()
    for ref in binding["fomod"]:
        answers = _resolve(ref, evidence, "FomodBinding")
        plans.add(answers["plan_sha256"])
        _need(answers["candidate_id"] not in fomod_ids
              and answers["candidate_id"] in {row["candidate_id"] for row in categories["rows"]}, "FOMOD binding candidate")
        fomod_ids.add(answers["candidate_id"])
    _need(len(plans) == 1, "generated documents bind different plans")
    return binding


@_closed
def validate_s7_receipt(receipt, *, binding, expected, evidence, name_key, game_inventory):
    _check(receipt, "InstallReceipt")
    _need(receipt == expected, "install receipt drift")
    _same_ref(receipt["staged_binding"], binding, evidence, "StagedBinding")
    for field in ("run_id", "trial_id", "operation_id", "intent", "categories", "winners", "fomod", "game_inventory", "orders"):
        _need(receipt[field] == binding[field], "receipt/staged " + field)
    journal = _resolve(receipt["journal_verified"], evidence, "Journal")
    _need(journal["phase"] == "VERIFIED" and journal["staged_binding"] == receipt["staged_binding"], "receipt verified prefix")
    _resolve(receipt["base_install_receipt"], evidence)
    actual_game = _resolve(receipt["game_inventory"], evidence, "GameInventory")
    _game_inventory(actual_game, game_inventory, name_key, receipt["orders"])
    intent = _resolve(receipt["intent"], evidence, "Intent")
    _need(receipt["protection_before"] == intent["protection"], "receipt protection binding")
    expected_mods = [{"kind": "MOD", "path": n["destination"], "identity": n["identity"], "inventory": n["inventory"]}
                     for n in binding["nodes"] if n["kind"] == "MOD"]
    _need(receipt["mods"] == expected_mods, "receipt mod coverage/identity")
    profiles = [n for n in binding["nodes"] if n["kind"] == "PROFILE"]
    _need(len(profiles) == 1, "one staged profile required")
    profile_node = profiles[0]
    profile = receipt["profile"]
    _need(profile["root"] == {"path": intent["instance"]["path"].rstrip("/\\") + "/" + profile_node["destination"],
                             "identity": profile_node["identity"]}, "published profile identity")
    tree = _resolve(profile_node["inventory"], evidence, "TreeInventory")
    _need(profile["files"] == [{k: v for k, v in f.items() if k != "crc32"} for f in tree["files"]], "profile staged inventory")
    names = {name_key(f["path"]) for f in profile["files"]}
    _need({name_key(n) for n in ("settings.ini", "modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt", "Skyrim.ini")} <= names,
          "effective profile lists/settings/INI missing")
    _need(not profile["save_files"] and profile["ini_sources"], "new empty local saves and seeded INIs required")
    _need(_inside(profile["saves_root"]["path"], profile["root"]["path"], name_key, equal=False), "profile local saves root")
    _unique(profile["files"], "path", name_key)
    _unique(receipt["mods"], "path", name_key)
    _need(all(n["kind"] == "MOD" for n in receipt["mods"]), "receipt mod kind")
    for ref in profile["ini_sources"] + list(receipt["protection_before"].values()):
        _resolve(ref, evidence)
    return receipt


@_closed
def validate_runner_contract(contract, *, current, evidence, production=True):
    """current is the independently checked commit/tree/runner/function projection."""
    _check(contract, "RunnerContract")
    _need(type(current) is dict and set(current) == {"implementation_commit", "checked_tree_sha256", "runner_sha256", "functions", "s5_seal", "checks", "windows_fixture"},
          "current runner observations")
    _need(all(contract[k] == v for k, v in current.items()), "runner admission drift")
    _need(len(contract["functions"]) == 3
          and {f["name"] for f in contract["functions"]} == {"WinJob", "run_cli", "newinstall_native"}, "runner function pins")
    _need(not production or contract["scope"] == "WINDOWS_QUALIFIED" and contract["windows_fixture"] is not None,
          "Windows runner qualification required", "S7_NOT_QUALIFIED")
    for field in ("s5_seal", "checks", "windows_fixture"):
        if contract[field] is not None:
            _resolve(contract[field], evidence)
    return contract


@_closed
def validate_tool_admission(admission, *, runner, current, s5_admission_bytes, s5_seal_bytes, current_graph, evidence, production=True):
    """Bind S5's already revalidated original admission/scan/source/output bytes.

    The S5 adapter supplies the current resolve_selected_closure projection and
    exact independently validated evidence. This does not replace S5 validation.
    """
    _check(admission, "S7ToolAdmission")
    _need(_resolve(admission["s5_admission"], evidence) == s5_admission_bytes
          and _resolve(admission["s5_seal"], evidence) == s5_seal_bytes, "original S5 admission/seal drift")
    _same_ref(admission["runner_contract"], runner, evidence, "RunnerContract")
    validate_runner_contract(runner, current=current, evidence=evidence, production=production)
    _need(admission["s5_seal"] == runner["s5_seal"] and type(current_graph) is dict
          and current_graph.get("runner_sha256") == runner["runner_sha256"], "S5 full runner binding")
    return admission


@_closed
def validate_pending_gate(gate, *, expected, evidence, name_key, stage, target, expected_qualification=None):
    """Validate a bounded gate observation, never mint an invocation context.

    OWN_OPERATION is intentionally rejected here: only B's live nonserializable
    context can admit it. Serialized claims cannot acquire that capability.
    """
    _need(type(gate) is dict, "pending gate object")
    state = gate.get("state")
    spec = "NoS7Ledger" if state == "NO_S7_LEDGER" else "NoTargetGate" if state == "NO_TARGET" else "QualifiedPendingGate"
    _check(gate, spec)
    _need(gate == expected, "pending observation drift")
    _need(stage in ("acquire", "install"), "pending stage")
    if state == "NO_TARGET":
        _need(stage == "acquire" and target is None and expected_qualification is None, "target-free acquire only")
        _resolve(gate["sealed_plan"], evidence)
    elif state == "NO_S7_LEDGER":
        _need(gate["target"] == target and expected_qualification is None, "cannot downgrade qualified target")
        for key, path in (("ledger_namespace", "modops/s7"), ("qualification", "modops/s5a-qualification.json")):
            witness = gate[key]
            _need(witness["path"] == path, "literal absence path")
            ancestor, base = (witness["ancestor"]["path"].replace("\\", "/").rstrip("/"), target["path"].replace("\\", "/").rstrip("/"))
            _need(_inside(ancestor, base, name_key), "absence ancestor outside target")
            parts, have = path.split("/"), [x for x in ancestor[len(base) + 1:].split("/") if x]
            _need(len(have) < len(parts) and [name_key(x) for x in have] == [name_key(x) for x in parts[:len(have)]],
                  "ancestor is not on the literal path chain")
            _need(name_key(witness["absent_component"]) == name_key(parts[len(have)]), "first missing component")
    else:
        _need(state == "CLEAR" and gate["reason"] == "CLEAR", "pending/unknown/serialized ownership refuses")
        _need(target is not None and gate["target"] == target and gate["ledger"] is not None
              and gate["qualification"] is not None and gate["qualification"] == expected_qualification, "qualified gate binding")
        binding = _resolve(gate["qualification"], evidence, "QualifiedLedgerBinding")
        _need(binding["instance"] == target and binding["ledger"] == gate["ledger"]
              and _same_path(binding["anchor"]["path"], target["path"] + "/modops/s7", name_key), "ledger identity binding")
        _resolve(binding["s5a_qualification"], evidence)
    return gate


@_closed
def validate_pending_temp_journal(events, *, evidence, ledger, name_key):
    _check(ledger, "Root")
    _need(type(events) is list and 1 <= len(events) <= 3, "pending-temp phase count")
    first = events[0]
    phases = ("TEMP_PREPARED", "TEMP_REMOVE_INTENT", "TEMP_REMOVED")
    for i, event in enumerate(events):
        _check(event, "PendingTempJournal")
        _need(event["phase"] == phases[i] and event["absent"] == (i == 2), "temp phase/absence")
        _need(all(event[k] == first[k] for k in ("instance", "operation_id", "temp", "creator", "pending_document")), "temp tuple drift")
        if i == 0:
            _need(event["previous"] is None, "temp initial previous")
        else:
            _same_ref(event["previous"], events[i - 1], evidence, "PendingTempJournal")
        pending = event["pending_document"]
        _need(pending["operation_id"] == event["operation_id"] and pending["instance"] == event["instance"], "temp pending identity")
        _need(all(pending[k] == pending["intent_document"][k] for k in ("operation_id", "run_id", "trial_id"))
              and pending["intent_document"]["instance"] == pending["instance"]
              and pending["entry_receipt_document"]["run_id"] == pending["run_id"], "embedded pending binding")
        _entry_bound(pending["entry_receipt_document"], pending["intent_document"])
        raw = canonical(pending["intent_document"])
        _need(len(raw) == pending["intent"]["bytes"] and hashlib.sha256(raw).hexdigest() == pending["intent"]["sha256"], "embedded intent ref")
        expected_path = ledger["path"].replace("\\", "/").rstrip("/") + "/" + pending["slot_source"]
        _need(name_key(event["temp"]["path"].replace("\\", "/")) == name_key(expected_path)
              and pending["slot_source"].startswith(".pending-" + event["operation_id"] + "-")
              and "/" not in pending["slot_source"] and pending["slot_source"].endswith(".tmp")
              and event["temp"]["identity"][0] == ledger["identity"][0], "temp source/volume")
        raw = canonical(pending)
        _need(event["temp"]["bytes"] == len(raw) and event["temp"]["sha256"] == hashlib.sha256(raw).hexdigest(), "complete pending temp bytes")
    return events
