"""S5a synthetic-only SKSE root transaction, inventory, and durable rollback ledger.

This module has no live-stage adapter. All mutation paths require an explicitly
marked, toolkit-owned synthetic root under the test TEMP directory. Evidence is
create-only, hash-bound, and checked again before every irreversible action.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import time

if "_modops_api" in globals() and "_s5a_qualification" in globals():
    api, q = _modops_api, _s5a_qualification
else:  # standalone synthetic unit-test imports only
    import mo2_instance_qualification as q
    import modops as api

MAX_ENTRIES = 200_000
MAX_HASH_BYTES = 1 << 40
MAX_SECONDS = 1_800
MAX_EVENTS = 4_096
MAX_LEDGER_BYTES = 16 << 20
MAX_LEDGER_SECONDS = 10
SYNTHETIC_MARKER = ".modops-s5a-synthetic-root"
SYNTHETIC_MARKER_BYTES = b"modops.s5a.synthetic-root.v1\n"
_IN_SESSION_PERMITS = set()  # Never a durable authorization or cross-process fallback.
_TEST_LEDGER_ROOT = None  # test-only module hook; production code never sets it (no env var, no argument)
COMPANIONS = ("snapshot.json", "restored-journal.json", "recovery.json", "post-snapshot.json")
LEDGER_FILES = {"pending.json", "game.json", "resolved.json", "launch-claim.json", *COMPANIONS}


class SkseStageError(Exception):
    def __init__(self, code, detail="unproven synthetic SKSE stage", *, status="HARD_STOP"):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


def require(test, code, detail="unproven synthetic SKSE stage", *, status="HARD_STOP"):
    if not test:
        raise SkseStageError(code, detail, status=status)


def ledger_root():
    """The single game-wide ledger home: one fixed per-user location, never derived from __file__."""
    if _TEST_LEDGER_ROOT is not None:
        return Path(_TEST_LEDGER_ROOT)
    # The known-folder API, as the STOP file uses: never an environment variable.
    base = api.toolkit_sibling("autonomy")._local_appdata()
    if base is None or not re.match(r"[A-Za-z]:[\\/]", str(base)):
        raise SkseStageError("S5A_INTERLOCK_UNKNOWN", "the local app-data known folder is unresolved or not absolute")
    return Path(os.path.abspath(str(base))) / "Skyrim-ModOps" / "state" / "skse-stage-ledger"


def _plain(path, kind=None):
    """Reject reparse, cloud, hard-link and unreadable nodes (no path following)."""
    try:
        st = os.lstat(api.win_long(Path(path)))
    except OSError as exc:
        raise SkseStageError("STAGE_PATH_UNKNOWN", str(path)) from exc
    attrs = getattr(st, "st_file_attributes", 0)
    require(not (attrs & (0x400 | 0x1000 | 0x40000 | 0x400000))
            and st.st_ino and st.st_dev >= 0, "STAGE_PATH_UNSAFE")
    require((kind is None or kind == "DIR" and stat.S_ISDIR(st.st_mode)
             or kind == "FILE" and stat.S_ISREG(st.st_mode)), "STAGE_NODE_KIND")
    if stat.S_ISREG(st.st_mode):
        require(st.st_nlink == 1, "STAGE_HARDLINK")
    elif not stat.S_ISDIR(st.st_mode):
        raise SkseStageError("STAGE_NODE_KIND")
    return st


def _ident(path):
    st = _plain(path)
    return [str(st.st_dev), str(st.st_ino)]


def _ancestors(path):
    require(api._dedicated_chain(Path(path)) is not None, "STAGE_ANCESTRY_UNKNOWN")


def _root(path):
    p = q.absolute(str(path))
    _ancestors(p)
    _plain(p, "DIR")
    return p


def _read_hash(path, size_limit, deadline):
    before = _plain(path, "FILE")
    require(before.st_size <= size_limit and time.monotonic() <= deadline, "STAGE_WALKER_CAP")
    h, length = hashlib.sha256(), 0
    try:
        with open(api.win_long(Path(path)), "rb", buffering=0) as stream:
            while True:
                require(time.monotonic() <= deadline, "STAGE_WALKER_CAP")
                part = stream.read(min(1 << 20, size_limit - length + 1))
                if not part:
                    break
                length += len(part)
                require(length <= size_limit, "STAGE_WALKER_CAP")
                h.update(part)
    except OSError as exc:
        raise SkseStageError("STAGE_FILE_UNREADABLE", str(path)) from exc
    after = _plain(path, "FILE")
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
            and length == before.st_size, "STAGE_FILE_DRIFT")
    return length, h.hexdigest(), [str(before.st_dev), str(before.st_ino)]


def snapshot_game_root(root, limits=None):
    """Whole-tree stable, capped read. Valid for read-only inspection of any root."""
    require(limits is None or type(limits) is dict
            and set(limits) <= {"entries", "bytes", "seconds"}
            and all(type(v) is int and v > 0 for v in limits.values()), "STAGE_LIMITS")
    limits = limits or {}
    max_entries = min(limits.get("entries", MAX_ENTRIES), MAX_ENTRIES)
    max_bytes = min(limits.get("bytes", MAX_HASH_BYTES), MAX_HASH_BYTES)
    deadline = time.monotonic() + min(limits.get("seconds", MAX_SECONDS), MAX_SECONDS)
    started = time.monotonic()
    target = _root(root)
    root_id = _ident(target)
    entries, used, seen = [], 0, set()
    stack = [(target, "")]
    while stack:
        folder, prefix = stack.pop()
        require(time.monotonic() <= deadline, "STAGE_WALKER_CAP")
        _plain(folder, "DIR")
        try:
            children = list(os.scandir(api.win_long(folder)))
        except OSError as exc:
            raise SkseStageError("STAGE_DIR_UNREADABLE", str(folder)) from exc
        for child in children:
            require(time.monotonic() <= deadline and len(entries) < max_entries, "STAGE_WALKER_CAP")
            name = child.name
            rel = prefix + name
            q.member(rel, inventory=True)
            key = rel.casefold()
            require(key not in seen and len(rel) <= 240, "STAGE_PATH_COLLISION")
            seen.add(key)
            path = folder / name
            st = _plain(path)
            identity = [str(st.st_dev), str(st.st_ino)]
            if stat.S_ISDIR(st.st_mode):
                entries.append({"path": rel, "kind": "DIRECTORY", "identity": identity,
                                "bytes": None, "sha256": None})
                stack.append((path, rel + "/"))
            else:
                length, sha, observed_id = _read_hash(path, max_bytes - used, deadline)
                require(identity == observed_id, "STAGE_FILE_DRIFT")
                used += length
                entries.append({"path": rel, "kind": "FILE", "identity": identity,
                                "bytes": length, "sha256": sha})
    require(time.monotonic() <= deadline and _ident(target) == root_id, "STAGE_ROOT_DRIFT")
    entries.sort(key=lambda r: (r["path"].casefold(), r["path"]))
    inventory_sha = q.digest({"target_identity": root_id, "entries": entries})
    elapsed = int((time.monotonic() - started) * 1000)
    result = q.seal({"schema": "modops.skse-root-snapshot.v1", "target_root": str(target),
                     "target_identity": root_id, "entries": entries, "hashed_bytes": used,
                     "elapsed_ms": min(elapsed, MAX_SECONDS * 1000), "complete": True,
                     "inventory_sha256": inventory_sha})
    q.validate_document(result, "snapshot")
    return result


def _strictly_in_temp(path):
    temp = os.environ.get("TEMP")
    require(temp and os.path.isabs(temp), "STAGE_SYNTHETIC_ONLY")
    _ancestors(Path(temp))
    temp_root = Path(temp).resolve(strict=True)  # normalize the TEST_TMP 8.3 alias
    _plain(temp_root, "DIR")
    try:
        common = os.path.commonpath((str(path).casefold(), str(temp_root).casefold()))
    except ValueError as exc:
        raise SkseStageError("STAGE_SYNTHETIC_ONLY") from exc
    require(common == str(temp_root).casefold() and
            str(path).casefold() != str(temp_root).casefold(), "STAGE_SYNTHETIC_ONLY")


def _synthetic_target(root):
    target = _root(root)
    _strictly_in_temp(target)
    marker = target / SYNTHETIC_MARKER
    require(q.plain_read(marker, 4096) == SYNTHETIC_MARKER_BYTES, "STAGE_SYNTHETIC_OWNERSHIP")
    return target


def formal_protected_roots(observers):
    """The formal-baseline document and the save folders it names, from the same source the formal-save protection uses."""
    try:
        formal = observers.formal()
        roots = [str(formal.path)] + [str(root) for root in formal.roots]
        require(formal.configured and len(roots) >= 2 and all(os.path.isabs(r) for r in roots),
                "STAGE_FORMAL_UNRESOLVED")
        return roots
    except SkseStageError:
        raise
    except Exception as exc:
        raise SkseStageError("STAGE_FORMAL_UNRESOLVED") from exc


def _protected(target, doc, ledger_home, journal_dir, formal_roots):
    prohibited = [doc["game_root"], doc["real_mo2_root"], doc["instance"]["root"],
                  doc["roots"]["saves"], doc["roots"]["profile_ini"], *formal_roots]
    profile = doc.get("profile")
    if type(profile) is dict and profile.get("root"):
        prohibited.append(profile["root"])
    for root in prohibited:
        require(not api.dedicated_overlap(target, root), "STAGE_PROTECTED_ROOT")
        # KK-4: the evidence directories never lie in or around a protected root.
        require(not api.dedicated_overlap(journal_dir, root)
                and not api.dedicated_overlap(ledger_home, root), "STAGE_EVIDENCE_PROTECTED")
    _strictly_in_temp(Path(journal_dir))
    require(not api.dedicated_overlap(target, ledger_home)
            and not api.dedicated_overlap(target, journal_dir)
            and not api.dedicated_overlap(journal_dir, ledger_home), "STAGE_EVIDENCE_OVERLAP")


def validate_stage_manifest(doc, observers, evidence_index):
    """Re-use S5 selected outputs and closed per-file rights/scan/native receipts."""
    try:
        q.validate_instance_doc(doc)
        evidence = q.Evidence(evidence_index)
        selected, _ = observers.selected()
        require(type(selected) is dict and type(selected.get("graph")) is dict
                and type(selected["graph"].get("tools")) is list, "STAGE_S5_PLAN_UNKNOWN")
        require(selected.get("run_id") == doc["run_id"]
                and selected.get("trial_id") == doc["trial_id"],
                "STAGE_S5_PLAN_DRIFT")
        proposed = selected.get("proposal")
        require(type(proposed) is dict and type(proposed.get("binding")) is dict
                and proposed["binding"].get("runtime_row_sha256") ==
                doc["bindings"]["runtime_row_sha256"], "STAGE_RUNTIME_ROW_DRIFT")
        # Bind actual game executable, pinned dedicated MO2 and its USVFS/plugin
        # inventory before publication; a claimed digest is not an observation.
        game_image = q.absolute(doc["game_root"]) / "SkyrimSE.exe"
        _, actual_game_sha, _ = _read_hash(game_image, 1 << 30,
                                           time.monotonic() + 60)
        require(actual_game_sha == doc["bindings"]["game_executable_sha256"],
                "STAGE_GAME_EXECUTABLE_DRIFT")
        program = api.dedicated_program_manifest(q.absolute(doc["instance"]["root"]))
        require(program["sha256"] == doc["bindings"]["mo2_program_manifest_sha256"],
                "STAGE_MO2_PROGRAM_DRIFT")
        program_files = program["files"]
        require(q.digest([r for r in program_files if
                          Path(r["path"]).name.casefold().startswith("usvfs")]) ==
                doc["bindings"]["usvfs_inventory_sha256"],
                "STAGE_USVFS_DRIFT")
        require(q.digest([r for r in program_files if
                          r["path"].casefold().startswith("plugins/")]) ==
                doc["bindings"]["mo2_extension_inventory_sha256"],
                "STAGE_MO2_PLUGIN_DRIFT")
        selected_run = q.absolute(observers.context["selected_run"])
        rows = []
        for planned in doc["skse_files"]:
            q.member(planned["source"])
            q.member(planned["destination"])
            require(planned["runtime_row_sha256"] == doc["bindings"]["runtime_row_sha256"],
                    "STAGE_RUNTIME_ROW_DRIFT")
            admission = evidence.document(planned["admission_receipt_sha256"])
            q._closed(admission, "schema source_root source release bytes file_sha256 runtime_row_sha256 install_rights_receipt_sha256 defender_scan_receipt_sha256 native_allowlist_entry_sha256 sha256", "STAGE_ADMISSION")
            require(admission["schema"] == "modops.s5a-file-admission.v1"
                    and admission["source"] == planned["source"]
                    and type(admission["bytes"]) is int and admission["bytes"] == planned["bytes"]
                    and admission["file_sha256"] == planned["sha256"]
                    and admission["runtime_row_sha256"] == planned["runtime_row_sha256"],
                    "STAGE_ADMISSION_DRIFT")
            q.member(admission["release"])
            matches = [tool for tool in selected["graph"]["tools"]
                       if type(tool) is dict and type(tool.get("outputs")) is list
                       and any(type(row) is dict
                               and row.get("file") == planned["source"]
                               and type(row.get("bytes")) is int and row["bytes"] == planned["bytes"]
                               and row.get("sha256") == planned["sha256"] for row in tool["outputs"])]
            require(len(matches) == 1, "STAGE_S5_ADMISSION")
            tool = matches[0]
            require(type(tool.get("tool_id")) is str
                    and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", tool["tool_id"])
                    and "rootbuilder" not in tool["tool_id"].replace("_", "").casefold()
                    and type(tool.get("supported_runtime")) is dict
                    and doc["bindings"]["runtime_row_sha256"] in tool["supported_runtime"].get("runtime_rows", []),
                    "STAGE_S5_ADMISSION")
            source_root = selected_run / "toolchain" / tool["tool_id"]
            require(q.same(source_root, admission["source_root"]), "STAGE_SOURCE_ROOT")
            _ancestors(source_root)
            require(not api.dedicated_overlap(source_root, doc["game_root"])
                    and not api.dedicated_overlap(source_root, doc["real_mo2_root"]), "STAGE_SOURCE_PROTECTED")
            for key, expected in (
                ("install_rights_receipt_sha256", ("modops.s5a-install-rights.v1", "ALLOW_INSTALL_PERSONAL")),
                ("defender_scan_receipt_sha256", ("modops.s5a-defender-scan.v1", "CLEAN")),
                ("native_allowlist_entry_sha256", ("modops.s5a-native-admission.v1", "ADMITTED")),
            ):
                require(admission[key] == planned[key], "STAGE_ADMISSION_BINDING")
                proof = evidence.document(planned[key])
                q._closed(proof, "schema release source bytes file_sha256 runtime_row_sha256 result evidence_sha256 sha256", "STAGE_PROOF")
                require((proof["schema"], proof["result"]) == expected
                        and all(proof[k] == admission[k]
                                for k in ("release", "source", "bytes", "file_sha256", "runtime_row_sha256")),
                        "STAGE_PROOF_REFUSED")
                evidence.payload(proof["evidence_sha256"])
            source = source_root.joinpath(*planned["source"].split("/"))
            _ancestors(source)
            length, sha, _ = _read_hash(source, planned["bytes"], time.monotonic() + 60)
            require(length == planned["bytes"] and sha == planned["sha256"], "STAGE_SOURCE_DRIFT")
            rows.append((planned, source))
        return rows
    except q.Mo2QualificationError as exc:
        raise SkseStageError(exc.code, exc.detail) from exc
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise SkseStageError("STAGE_ADMISSION_UNKNOWN") from exc


def guard_skse_staging(dispatch, *, run_id, snapshot, activity, formal_save, stop):
    """One dedicated observed_launch entry; no evidence is written on refusal."""
    au = api.toolkit_sibling("autonomy")
    decision, result = au.guarded_entry("launch", "observed_launch", snapshot, dispatch,
                                       activity=activity, formal_save=formal_save,
                                       stop=stop, run_id=run_id)
    if decision.kind != "PROCEED":
        raise SkseStageError(decision.reason, "stage guard refused",
                             status=decision.kind)
    return result


def _create_json(path, value):
    raw = q.canonical(value)
    require(api.ni_lookup(path) == "absent" and api._dedicated_chain(path.parent) is not None,
            "STAGE_EVIDENCE_COLLISION")
    try:
        with open(api.win_long(path), "xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise SkseStageError("STAGE_EVIDENCE_WRITE_UNKNOWN") from exc
    require(q.plain_read(path, len(raw) + 1) == raw, "STAGE_EVIDENCE_DRIFT")
    return value


def _load_json(path, definition):
    try:
        value = q.load_json(path, canonical_only=True)
        return q.validate_document(value, definition) if definition is not None else value
    except q.Mo2QualificationError as exc:
        raise SkseStageError("STAGE_EVIDENCE_INVALID", exc.code) from exc


def _ledger_home(state_root):
    """KK-2: only the one fixed game-wide ledger home, never a caller-chosen directory."""
    require(state_root is not None, "STAGE_LEDGER_UNCONFIGURED")
    fixed = ledger_root()
    require(q.same(str(state_root), str(fixed)), "STAGE_LEDGER_ROOT")
    root = _root(state_root)
    require(q.plain_read(root / ".modops-s5a-ledger", 4096) ==
            b"modops.s5a.pending-ledger.v1\n", "STAGE_LEDGER_UNOWNED")
    return root


def _game_identity(game_root):
    """KK-3/KK-8: the game root's [st_dev, st_ino] after a plain-ancestry check; relative values refuse."""
    require(isinstance(game_root, (str, os.PathLike)), "STAGE_GAME_ROOT")
    text = os.fspath(game_root)
    require(type(text) is str and re.match(r"[A-Za-z]:[\\/]", text) is not None, "STAGE_GAME_ROOT")
    root = q.absolute(text)
    _ancestors(root)
    return _ident(root)


def _game_key(game_root):
    return hashlib.sha256(q.canonical({"schema": "modops.skse-game-key.v1",
                                       "identity": _game_identity(game_root)})).hexdigest()


def _ledger_folder(home, game_root):
    return home / _game_key(game_root)


def _bounded_listing(folder, deadline, *, max_items=MAX_EVENTS):
    require(time.monotonic() <= deadline, "STAGE_LEDGER_LIMIT")
    _plain(folder, "DIR")
    try:
        rows = list(os.scandir(api.win_long(folder)))
    except OSError as exc:
        raise SkseStageError("STAGE_LEDGER_UNREADABLE") from exc
    require(len(rows) <= max_items and time.monotonic() <= deadline, "STAGE_LEDGER_LIMIT")
    for row in rows:
        _plain(folder / row.name)
    return sorted(rows, key=lambda row: row.name.casefold())


def _game_record(folder, group, game_root):
    """KK-3: the recorded game-root identity binds the operation to the identity-keyed group."""
    record = _load_json(folder / "game.json", None)
    require(type(record) is dict and set(record) == {"schema", "operation_id", "game_root",
                                                      "game_identity", "sha256"}
            and record["schema"] == "modops.skse-stage-game-identity.v1"
            and q.seal(record) == record and record["operation_id"] == folder.name
            and type(record["game_identity"]) is list
            and hashlib.sha256(q.canonical({"schema": "modops.skse-game-key.v1",
                                            "identity": record["game_identity"]})).hexdigest()
            == group.name and _game_identity(game_root) == record["game_identity"],
            "STAGE_LEDGER_BINDING")
    return record


def _verify_resolved(folder, pending, resolved):
    """KK-1: a resolved row is settled from immutable ledger evidence alone.

    The current target and the TEMP journal are never read here; the digests
    and documents were copied into the operation folder before resolved.json.
    """
    require(resolved["pending_sha256"] == pending["sha256"], "STAGE_RESOLVED_MISMATCH")
    before = _load_json(folder / "snapshot.json", "snapshot")
    restored = _load_json(folder / "restored-journal.json", "journal")
    recovery = _load_json(folder / "recovery.json", "recovery")
    post = _load_json(folder / "post-snapshot.json", "snapshot")
    require(before["sha256"] == pending["pre_snapshot_sha256"]
            and before["target_identity"] == pending["target_identity"]
            and q.same(before["target_root"], pending["target_root"]),
            "STAGE_PENDING_BINDING")
    require(restored["phase"] == "RESTORED" and restored["owned_nodes"] == []
            and restored["sha256"] == resolved["restored_journal_sha256"]
            and all(restored[k] == pending[k] for k in
                    ("run_id", "trial_id", "operation_id", "intent_sha256",
                     "entry_receipt_sha256", "pre_snapshot_sha256", "target_identity"))
            and q.same(restored["target_root"], pending["target_root"]),
            "STAGE_RESOLVED_MISMATCH")
    require(recovery["status"] == "RECOVERED"
            and resolved["recovery_receipt_sha256"] == recovery["sha256"]
            and recovery["pending_sha256"] == pending["sha256"]
            and recovery["entry_receipt_sha256"] == pending["entry_receipt_sha256"]
            and recovery["restored_journal_sha256"] == restored["sha256"]
            and recovery["post_snapshot_sha256"] == post["sha256"],
            "STAGE_RECOVERY_COMPANION_INVALID")
    require(post["sha256"] == resolved["post_snapshot_sha256"]
            and post["target_identity"] == before["target_identity"]
            and post["inventory_sha256"] == before["inventory_sha256"]
            and post["entries"] == before["entries"], "STAGE_RESTORE_PROOF_INVALID")


def _pending_rows(game_root, state_root):
    """Read every operation in the game-wide stable ledger. Corruption blocks."""
    home = _ledger_home(state_root)
    group = _ledger_folder(home, game_root)
    if api.ni_lookup(group) == "absent":
        return []
    deadline = time.monotonic() + MAX_LEDGER_SECONDS
    rows, charged = [], 0
    for op in _bounded_listing(group, deadline):
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", op.name)
                and op.is_dir(follow_symlinks=False), "STAGE_LEDGER_INVALID")
        folder = group / op.name
        files = _bounded_listing(folder, deadline, max_items=len(LEDGER_FILES))
        names = {f.name for f in files}
        require({"pending.json", "game.json"} <= names and names <= LEDGER_FILES,
                "STAGE_LEDGER_INVALID")
        for f in files:
            require(f.is_file(follow_symlinks=False), "STAGE_LEDGER_INVALID")
            try:
                charged += os.stat(f.path, follow_symlinks=False).st_size
            except OSError as exc:
                raise SkseStageError("STAGE_LEDGER_UNREADABLE") from exc
        require(charged <= MAX_LEDGER_BYTES and time.monotonic() <= deadline,
                "STAGE_LEDGER_LIMIT")
        pending = _load_json(folder / "pending.json", "pending")
        require(op.name == pending["operation_id"], "STAGE_LEDGER_BINDING")
        _game_record(folder, group, game_root)
        resolved = _load_json(folder / "resolved.json", "resolved") if "resolved.json" in names else None
        if resolved is None:
            require(not api.dedicated_overlap(folder, pending["target_root"])
                    and not api.dedicated_overlap(folder, pending["journal_root"]),
                    "STAGE_LEDGER_OVERLAP")
        else:
            # LL-3: a settled row compares its recorded paths lexically only; the old TEMP
            # paths may be gone or have become a junction without un-settling the row.
            require(not api.tf_overlap(folder, Path(pending["target_root"]))
                    and not api.tf_overlap(folder, Path(pending["journal_root"])),
                    "STAGE_LEDGER_OVERLAP")
            require(set(COMPANIONS) <= names, "STAGE_RESOLVED_MISMATCH")
            _verify_resolved(folder, pending, resolved)
        claim = _load_json(folder / "launch-claim.json", None) if "launch-claim.json" in names else None
        if claim is not None:
            require(type(claim) is dict and set(claim) ==
                    {"schema", "pending_sha256", "run_id", "trial_id", "operation_id",
                     "entry_receipt_sha256", "sha256"} and
                    claim["schema"] == "modops.skse-stage-launch-claim.v1"
                    and claim["pending_sha256"] == pending["sha256"]
                    and q.seal(claim) == claim and
                    all(claim[k] == pending[k] for k in
                        ("run_id", "trial_id", "operation_id", "entry_receipt_sha256")),
                    "STAGE_LAUNCH_CLAIM_INVALID")
        rows.append((folder, pending, resolved, claim))
    return rows


def _journal_events(journal_dir):
    root = _root(journal_dir)
    deadline = time.monotonic() + MAX_LEDGER_SECONDS
    rows = _bounded_listing(root, deadline, max_items=MAX_EVENTS + 5)
    names = [row.name for row in rows]
    require({"intent.json", "entry.json", "snapshot.json"} <= set(names),
            "STAGE_JOURNAL_MISSING")
    event_names = sorted(n for n in names if re.fullmatch(r"[0-9]{6}\.json", n))
    require(len(event_names) >= 1 and len(event_names) <= MAX_EVENTS,
            "STAGE_JOURNAL_MISSING")
    require(set(names) - {"post-snapshot.json", "recovery.json"} == set(event_names) | {"intent.json", "entry.json", "snapshot.json"},
            "STAGE_JOURNAL_EXTRA")
    require(event_names == [f"{i:06d}.json" for i in range(len(event_names))],
            "STAGE_JOURNAL_GAP")
    intent = _load_json(root / "intent.json", "intent")
    before = _load_json(root / "snapshot.json", "snapshot")
    entry = _load_json(root / "entry.json", None)
    au = api.toolkit_sibling("autonomy")
    require(au.receipt_problem(entry, "observed_launch", intent["run_id"]) is None
            and entry["evidence_sha256"] == intent["sha256"],
            "STAGE_ENTRY_RECEIPT")
    require(intent["target_kind"] == "SYNTHETIC"
            and intent["pre_snapshot_sha256"] == before["sha256"]
            and intent["target_identity"] == before["target_identity"]
            and q.same(intent["target_root"], before["target_root"]),
            "STAGE_INTENT_BINDING")
    phases = {
        "PREPARED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
        "DIR_CREATED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
        "FILE_CREATED": {"DIR_CREATED", "FILE_CREATED", "STAGED", "ROLLBACK_STARTED"},
        "STAGED": {"ROLLBACK_STARTED"},
        "ROLLBACK_STARTED": {"FILE_REMOVED", "DIR_REMOVED", "RESTORED"},
        "FILE_REMOVED": {"FILE_REMOVED", "DIR_REMOVED", "RESTORED"},
        "DIR_REMOVED": {"DIR_REMOVED", "RESTORED"},
    }
    constant = ("run_id", "trial_id", "operation_id", "target_kind", "target_root",
                "target_identity", "bindings", "capability", "entry",
                "entry_receipt_sha256", "intent_sha256", "pre_snapshot_sha256",
                "inventory_sha256", "file_plan")
    entries = []
    allowed_files = {r["destination"].casefold(): r for r in intent["file_plan"]}
    allowed_dirs = {"/".join(r["destination"].split("/")[:i]).casefold()
                    for r in intent["file_plan"]
                    for i in range(1, len(r["destination"].split("/")))}
    prev = None
    for sequence, name in enumerate(event_names):
        event = _load_json(root / name, "journal")
        require(event["sequence"] == sequence
                and event["intent_sha256"] == intent["sha256"]
                and event["entry_receipt_sha256"] == entry["sha256"]
                and event["pre_snapshot_sha256"] == before["sha256"]
                and event["target_kind"] == "SYNTHETIC"
                and event["inventory_sha256"] == before["inventory_sha256"]
                and all(event[k] == intent[k] for k in
                        ("run_id", "trial_id", "operation_id", "target_kind",
                         "target_root", "target_identity", "bindings", "file_plan")),
                "STAGE_JOURNAL_BINDING")
        if prev is None:
            require(event["phase"] == "PREPARED" and
                    event["previous_sha256"] is None and event["owned_nodes"] == [],
                    "STAGE_JOURNAL_PREFIX")
        else:
            require(event["previous_sha256"] == prev["sha256"] and
                    event["phase"] in phases.get(prev["phase"], set())
                    and all(event[k] == prev[k] for k in constant),
                    "STAGE_JOURNAL_CHAIN")
            old, new = prev["owned_nodes"], event["owned_nodes"]
            phase = event["phase"]
            if phase in ("DIR_CREATED", "FILE_CREATED"):
                require(len(new) == len(old) + 1 and new[:-1] == old, "STAGE_JOURNAL_NODE")
                node = new[-1]
                q.member(node["destination"])
                require(node["destination"].casefold() not in
                        {r["destination"].casefold() for r in old}, "STAGE_JOURNAL_NODE")
                if phase == "DIR_CREATED":
                    require(node["kind"] == "DIRECTORY" and node["sha256"] is None
                            and node["destination"].casefold() in allowed_dirs,
                            "STAGE_JOURNAL_NODE")
                else:
                    planned = allowed_files.get(node["destination"].casefold())
                    require(node["kind"] == "FILE" and planned is not None
                            and node["sha256"] == planned["sha256"],
                            "STAGE_JOURNAL_NODE")
            elif phase in ("FILE_REMOVED", "DIR_REMOVED"):
                require(len(new) == len(old) - 1 and len(old) > 0
                        and new == old[:-1]
                        and old[-1]["kind"] ==
                        ("FILE" if phase == "FILE_REMOVED" else "DIRECTORY"),
                        "STAGE_JOURNAL_REMOVE")
            else:
                require(new == old, "STAGE_JOURNAL_NODE")
            if phase == "STAGED":
                staged = {node["destination"].casefold(): node for node in new
                          if node["kind"] == "FILE"}
                require(set(staged) == set(allowed_files), "STAGE_FILES_INCOMPLETE")
            if phase == "RESTORED":
                require(new == [], "STAGE_RESTORE_INCOMPLETE")
        prev = event
        entries.append(event)
    return intent, before, entry, entries


def _journal_latest(journal_dir):
    return _journal_events(journal_dir)[-1][-1]


def _expected_entries(before, owned_nodes, file_plan):
    entries = {r["path"].casefold(): dict(r) for r in before["entries"]}
    planned = {p["destination"].casefold(): p for p in file_plan}
    for node in owned_nodes:
        key = node["destination"].casefold()
        require(key not in entries, "STAGE_ROOT_DELTA")
        if node["kind"] == "DIRECTORY":
            entries[key] = {"path": node["destination"], "kind": "DIRECTORY",
                            "identity": node["identity"], "bytes": None, "sha256": None}
        else:
            item = planned.get(key)
            require(item is not None and node["sha256"] == item["sha256"],
                    "STAGE_OWNED_FILE_UNPROVEN")
            entries[key] = {"path": node["destination"], "kind": "FILE",
                            "identity": node["identity"], "bytes": item["bytes"],
                            "sha256": node["sha256"]}
    return sorted(entries.values(), key=lambda r: (r["path"].casefold(), r["path"]))


def _verify_root(before, nodes, plan):
    current = snapshot_game_root(before["target_root"])
    require(current["target_identity"] == before["target_identity"]
            and current["entries"] == _expected_entries(before, nodes, plan),
            "STAGE_ROOT_DELTA")
    return current


def _append_event(journal_dir, intent, before, entry, old_event, phase, owned):
    sequence = old_event["sequence"] + 1
    require(sequence < MAX_EVENTS, "STAGE_JOURNAL_CAP")
    row = q.seal({"schema": "modops.skse-root-journal.v1",
                  "run_id": intent["run_id"], "trial_id": intent["trial_id"],
                  "operation_id": intent["operation_id"], "sequence": sequence,
                  "phase": phase, "target_kind": "SYNTHETIC",
                  "target_root": intent["target_root"],
                  "target_identity": intent["target_identity"],
                  "bindings": intent["bindings"], "capability": "observed_launch",
                  "entry": "launch", "entry_receipt_sha256": entry["sha256"],
                  "intent_sha256": intent["sha256"],
                  "previous_sha256": old_event["sha256"],
                  "pre_snapshot_sha256": before["sha256"],
                  "inventory_sha256": before["inventory_sha256"],
                  "file_plan": intent["file_plan"], "owned_nodes": owned})
    q.validate_document(row, "journal")
    _create_json(Path(journal_dir) / f"{sequence:06d}.json", row)
    require(_journal_latest(journal_dir)["sha256"] == row["sha256"], "STAGE_JOURNAL_POST")
    return row


def _make_prepared(intent, before, entry):
    row = q.seal({"schema": "modops.skse-root-journal.v1",
                  "run_id": intent["run_id"], "trial_id": intent["trial_id"],
                  "operation_id": intent["operation_id"], "sequence": 0,
                  "phase": "PREPARED", "target_kind": "SYNTHETIC",
                  "target_root": intent["target_root"],
                  "target_identity": intent["target_identity"],
                  "bindings": intent["bindings"], "capability": "observed_launch",
                  "entry": "launch", "entry_receipt_sha256": entry["sha256"],
                  "intent_sha256": intent["sha256"], "previous_sha256": None,
                  "pre_snapshot_sha256": before["sha256"],
                  "inventory_sha256": before["inventory_sha256"],
                  "file_plan": intent["file_plan"], "owned_nodes": []})
    q.validate_document(row, "journal")
    return row


def _verified_pending(folder, pending, claim, *, allow_restored=False):
    """An unreadable or vanished journal is never treated as resolved (unresolved rows only)."""
    intent, before, entry, events = _journal_events(pending["journal_root"])
    final = events[-1]
    require(pending["run_id"] == intent["run_id"] and
            pending["trial_id"] == intent["trial_id"] and
            pending["operation_id"] == intent["operation_id"] and
            q.same(pending["target_root"], intent["target_root"]) and
            pending["target_identity"] == intent["target_identity"] and
            pending["intent_sha256"] == intent["sha256"] and
            pending["pre_snapshot_sha256"] == before["sha256"] and
            pending["entry_receipt_sha256"] == entry["sha256"],
            "STAGE_PENDING_BINDING")
    require(_ident(pending["target_root"]) == pending["target_identity"],
            "STAGE_PENDING_TARGET_DRIFT")
    # An unresolved row with a RESTORED journal has no companion yet: only the
    # explicit recovery may finish it (KK-7); every interlock keeps refusing.
    require(final["phase"] != "RESTORED" or allow_restored, "STAGE_UNRESOLVED_RESTORED")
    _verify_root(before, final["owned_nodes"], intent["file_plan"])
    return final


def _reject_replaced_game_root(game_root, state_root):
    """LL-5: a game root replaced by a new inode must not hide an unresolved operation of the old identity.

    Every other identity group is scanned (bounded, fail closed) for an unresolved
    operation whose recorded game_root is this very path.
    """
    home = _ledger_home(state_root)
    own = _game_key(game_root)
    text = os.fspath(game_root)
    deadline = time.monotonic() + MAX_LEDGER_SECONDS
    scanned = 0
    for group in _bounded_listing(home, deadline):
        if group.name == own or group.name == ".modops-s5a-ledger":
            continue
        require(re.fullmatch(r"[0-9a-f]{64}", group.name) and group.is_dir(follow_symlinks=False),
                "STAGE_LEDGER_INVALID")
        for op in _bounded_listing(home / group.name, deadline):
            scanned += 1
            require(scanned <= MAX_EVENTS and op.is_dir(follow_symlinks=False), "STAGE_LEDGER_LIMIT")
            folder = home / group.name / op.name
            names = {f.name for f in _bounded_listing(folder, deadline, max_items=len(LEDGER_FILES))}
            require({"pending.json", "game.json"} <= names and names <= LEDGER_FILES,
                    "STAGE_LEDGER_INVALID")
            if "resolved.json" in names:
                # NN-1: settled only after the same validation as the own-group path; a torn
                # or forged resolved.json (or companion) refuses instead of being skipped.
                settled = _load_json(folder / "resolved.json", "resolved")
                _verify_resolved(folder, _load_json(folder / "pending.json", "pending"), settled)
                continue
            record = _load_json(folder / "game.json", None)
            require(type(record) is dict and type(record.get("game_root")) is str, "STAGE_LEDGER_INVALID")
            require(not q.same(record["game_root"], text), "STAGE_GAME_ROOT_REPLACED")


def pending_rollback_state(game_root, state_root, *, run_id=None, trial_id=None,
                           operation_id=None, entry_receipt_sha256=None):
    """Read-only global obligation lookup, fail closed for uncertain evidence.

    Every verification failure surfaces as S5A_PENDING_ROLLBACK, with the
    underlying cause as its detail, so callers map a pending obligation uniformly.
    """
    try:
        return _pending_rollback_state(game_root, state_root, run_id, trial_id,
                                       operation_id, entry_receipt_sha256)
    except SkseStageError as exc:
        if exc.code == "S5A_PENDING_ROLLBACK":
            raise
        raise SkseStageError("S5A_PENDING_ROLLBACK", exc.code, status=exc.status) from exc
    except q.Mo2QualificationError as exc:
        raise SkseStageError("S5A_PENDING_ROLLBACK", exc.code) from exc
    except (OSError, KeyError, TypeError) as exc:
        raise SkseStageError("S5A_PENDING_ROLLBACK", type(exc).__name__) from exc


def _pending_rollback_state(game_root, state_root, run_id, trial_id, operation_id,
                            entry_receipt_sha256):
    rows = _pending_rows(game_root, state_root)
    outstanding = []
    for folder, pending, resolved, claim in rows:
        if resolved is None:
            outstanding.append((folder, pending, claim,
                                _verified_pending(folder, pending, claim)))
    if not outstanding:
        _reject_replaced_game_root(game_root, state_root)
        return {"state": "CLEAR", "reason": "CLEAR", "pending_sha256": None}
    if len(outstanding) != 1:
        return {"state": "ROLLBACK_DEFERRED", "reason": "MULTIPLE_PENDING",
                "pending_sha256": None}
    folder, pending, claim, final = outstanding[0]
    token = (pending["sha256"], pending["run_id"], pending["trial_id"],
             pending["operation_id"], pending["entry_receipt_sha256"])
    exact = (run_id, trial_id, operation_id, entry_receipt_sha256) == token[1:]
    if final["phase"] == "STAGED" and claim is None and exact and token in _IN_SESSION_PERMITS:
        state = "STAGED_AWAITING_ROLLBACK"
    else:
        state = "ROLLBACK_DEFERRED"
    return {"state": state, "reason": "S5A_PENDING_ROLLBACK",
            "pending_sha256": pending["sha256"], "folder": str(folder),
            "run_id": pending["run_id"], "trial_id": pending["trial_id"],
            "operation_id": pending["operation_id"],
            "entry_receipt_sha256": pending["entry_receipt_sha256"]}


def require_no_pending_rollback(game_root, state_root, *, action,
                                run_id=None, trial_id=None, operation_id=None,
                                entry_receipt_sha256=None, consume_launch=False):
    """Refuse all new work, except one original, still-local dedicated trial launch.

    A claim is persisted before its child dispatch, never on a refusal. No new
    process can reconstruct an in-session permit after a crash or DEFER.
    """
    require(action in ("startup", "acquisition", "staging", "launch"),
            "STAGE_INTERLOCK_ACTION")
    current = pending_rollback_state(
        game_root, state_root, run_id=run_id, trial_id=trial_id,
        operation_id=operation_id, entry_receipt_sha256=entry_receipt_sha256)
    if current["state"] == "CLEAR":
        return current
    if action == "launch" and current["state"] == "STAGED_AWAITING_ROLLBACK" and consume_launch:
        claim = q.seal({"schema": "modops.skse-stage-launch-claim.v1",
                         "pending_sha256": current["pending_sha256"],
                         "run_id": current["run_id"], "trial_id": current["trial_id"],
                         "operation_id": current["operation_id"],
                         "entry_receipt_sha256": current["entry_receipt_sha256"]})
        _create_json(Path(current["folder"]) / "launch-claim.json", claim)
        _IN_SESSION_PERMITS.discard((
            current["pending_sha256"], current["run_id"], current["trial_id"],
            current["operation_id"], current["entry_receipt_sha256"]))
        return current
    raise SkseStageError("S5A_PENDING_ROLLBACK",
                         "receipt-bound protective rollback required before " + action)


def _check_new_destinations(target, plan):
    for item in plan:
        rel = q.member(item["destination"])
        parent = target
        for component in rel.split("/")[:-1]:
            parent /= component
            state = api.ni_lookup(parent)
            require(state != "unknown", "STAGE_PARENT_UNKNOWN")
            if state == "present":
                _ancestors(parent)
                _plain(parent, "DIR")
        out = target.joinpath(*rel.split("/"))
        require(api.ni_lookup(out) == "absent", "STAGE_DESTINATION_OCCUPIED")
        _ancestors(out.parent)


def _open_plain_file_new(path):
    require(api.ni_lookup(path) == "absent", "STAGE_TARGET_OCCUPIED")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        return os.open(api.win_long(path), flags, 0o600)
    except OSError as exc:
        raise SkseStageError("STAGE_TARGET_WRITE_UNKNOWN") from exc


def _stream_source(source, fd, expected):
    h, used = hashlib.sha256(), 0
    try:
        with open(api.win_long(source), "rb", buffering=0) as src:
            with os.fdopen(fd, "wb", buffering=0) as dst:
                while True:
                    block = src.read(1 << 20)
                    if not block:
                        break
                    used += len(block)
                    require(used <= expected["bytes"], "STAGE_SOURCE_DRIFT")
                    dst.write(block)
                    h.update(block)
                dst.flush()
                os.fsync(dst.fileno())
    except OSError as exc:
        raise SkseStageError("STAGE_TARGET_WRITE_UNKNOWN") from exc
    require(used == expected["bytes"] and h.hexdigest() == expected["sha256"],
            "STAGE_SOURCE_DRIFT")


def stage_exact_files(root, instance_doc, observers, evidence_index, *,
                      journal_dir, state_root, operation_id, guard_snapshot,
                      activity, formal_save, stop, before_mutation):
    """Stage ONLY in a dedicated synthetic TEMP root; pending is pre-armed.

    All inputs are revalidated after the entry guard and before target writes.
    No automatic rollback follows an ambiguous outcome. Recovery is explicit.
    """
    require(callable(before_mutation), "STAGE_OBSERVER_MISSING")
    try:
        doc = q.validate_instance_doc(instance_doc)
        q.member(operation_id)
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",
                             operation_id) is not None, "STAGE_OPERATION_ID")
        target = _synthetic_target(root)
        home = _ledger_home(state_root)
        journal = _root(journal_dir)
        _protected(target, doc, home, journal, formal_protected_roots(observers))
        require(api.ni_lookup(_ledger_folder(home, doc["game_root"])) != "unknown",
                "STAGE_LEDGER_UNREADABLE")
        require(not _bounded_listing(journal, time.monotonic() + MAX_LEDGER_SECONDS,
                                     max_items=0), "STAGE_JOURNAL_NOT_EMPTY")
        require_no_pending_rollback(doc["game_root"], home, action="staging")
        files = validate_stage_manifest(doc, observers, evidence_index)
        before = snapshot_game_root(target)
        _check_new_destinations(target, doc["skse_files"])
    except q.Mo2QualificationError as exc:
        raise SkseStageError(exc.code, exc.detail) from exc

    intent = q.seal({"schema": "modops.skse-staging-intent.v1",
                     "run_id": doc["run_id"], "trial_id": doc["trial_id"],
                     "operation_id": operation_id, "target_kind": "SYNTHETIC",
                     "target_root": str(target),
                     "target_identity": before["target_identity"],
                     "bindings": doc["bindings"], "pre_snapshot_sha256": before["sha256"],
                     "file_plan": doc["skse_files"]})
    q.validate_document(intent, "intent")
    au = api.toolkit_sibling("autonomy")
    receipt = au.entry_receipt("launch", "observed_launch",
                               doc["run_id"], intent["sha256"])
    require(receipt is not None, "STAGE_RECEIPT_UNKNOWN")
    prepared = _make_prepared(intent, before, receipt)
    game_identity = _game_identity(doc["game_root"])
    group = _ledger_folder(home, doc["game_root"])
    obligation_dir = group / operation_id
    game_record = q.seal({"schema": "modops.skse-stage-game-identity.v1",
                          "operation_id": operation_id, "game_root": doc["game_root"],
                          "game_identity": game_identity})
    pending = q.seal({"schema": "modops.skse-pending-rollback.v1",
                      "run_id": doc["run_id"], "trial_id": doc["trial_id"],
                      "operation_id": operation_id, "target_root": str(target),
                      "target_identity": before["target_identity"],
                      "instance_doc_sha256": q.digest(doc),
                      "entry_receipt_sha256": receipt["sha256"],
                      "intent_sha256": intent["sha256"],
                      "pre_snapshot_sha256": before["sha256"],
                      "journal_root": str(journal)})
    q.validate_document(pending, "pending")

    def dispatch():
        require_no_pending_rollback(doc["game_root"], home, action="staging")
        _verify_root(before, [], intent["file_plan"])
        _check_new_destinations(target, intent["file_plan"])
        fresh = validate_stage_manifest(doc, observers, evidence_index)
        require(fresh == files, "STAGE_SOURCE_DRIFT")
        # A previously resolved operation retains its create-only evidence in
        # the game-wide group. Validate and reuse that group; only this new
        # operation directory must be absent and exclusively created.
        group_state = api.ni_lookup(group)
        require(group_state != "unknown", "STAGE_LEDGER_COLLISION")
        if group_state == "absent":
            _ancestors(group.parent)
            try:
                os.mkdir(api.win_long(group))
            except OSError as exc:
                raise SkseStageError("STAGE_LEDGER_CREATE_UNKNOWN") from exc
        _ancestors(group)
        _plain(group, "DIR")
        require(api.ni_lookup(obligation_dir) == "absent", "STAGE_LEDGER_COLLISION")
        try:
            os.mkdir(api.win_long(obligation_dir))
        except OSError as exc:
            raise SkseStageError("STAGE_LEDGER_CREATE_UNKNOWN") from exc
        _plain(obligation_dir, "DIR")
        # All four immutable receipts and the global pending obligation precede
        # the first target write. Any failure leaves evidence for fail-closed review.
        for name, value in (("intent.json", intent), ("entry.json", receipt),
                            ("snapshot.json", before), ("000000.json", prepared)):
            _create_json(journal / name, value)
        require(_game_identity(doc["game_root"]) == game_identity, "STAGE_GAME_ROOT_DRIFT")
        _create_json(obligation_dir / "game.json", game_record)
        _create_json(obligation_dir / "pending.json", pending)
        event = prepared
        nodes = []
        # All owned directories are created before ANY file, so reverse-order
        # rollback removes all files before empty directories (journal grammar).
        for item, _ in files:
            parts = q.member(item["destination"]).split("/")
            for i in range(1, len(parts)):
                rel = "/".join(parts[:i])
                directory = target.joinpath(*parts[:i])
                if api.ni_lookup(directory) == "absent":
                    before_mutation("mkdir", str(directory))
                    _verify_root(before, nodes, intent["file_plan"])
                    require(api.ni_lookup(directory) == "absent", "STAGE_PARENT_DRIFT")
                    try:
                        os.mkdir(api.win_long(directory))
                    except OSError as exc:
                        raise SkseStageError("STAGE_DIR_CREATE_UNKNOWN") from exc
                    node = {"destination": rel, "kind": "DIRECTORY",
                            "identity": _ident(directory), "sha256": None}
                    nodes.append(node)
                    event = _append_event(journal, intent, before, receipt, event,
                                          "DIR_CREATED", list(nodes))
                    _verify_root(before, nodes, intent["file_plan"])
                else:
                    _plain(directory, "DIR")
        for item, source in files:
            relative = q.member(item["destination"])
            parts = relative.split("/")
            dest = target.joinpath(*parts)
            before_mutation("create-file", str(dest))
            _verify_root(before, nodes, intent["file_plan"])
            _check_new_destinations(target, [item])
            length, sha, _ = _read_hash(source, item["bytes"], time.monotonic() + 60)
            require((length, sha) == (item["bytes"], item["sha256"]),
                    "STAGE_SOURCE_DRIFT")
            fd = _open_plain_file_new(dest)
            try:
                st = os.fstat(fd)
                node = {"destination": relative, "kind": "FILE",
                        "identity": [str(st.st_dev), str(st.st_ino)],
                        "sha256": item["sha256"]}
                nodes.append(node)
                event = _append_event(journal, intent, before, receipt, event,
                                      "FILE_CREATED", list(nodes))
                _stream_source(source, fd, item)
            except BaseException:
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise
            _verify_root(before, nodes, intent["file_plan"])
        event = _append_event(journal, intent, before, receipt, event, "STAGED", list(nodes))
        _verify_root(before, nodes, intent["file_plan"])
        permit = (pending["sha256"], doc["run_id"], doc["trial_id"],
                  operation_id, receipt["sha256"])
        _IN_SESSION_PERMITS.add(permit)
        return {"journal": event, "pending": pending, "entry_receipt": receipt,
                "intent": intent, "pre_snapshot": before, "journal_dir": str(journal),
                "state_root": str(home)}

    return guard_skse_staging(dispatch, run_id=doc["run_id"],
                              snapshot=guard_snapshot, activity=activity,
                              formal_save=formal_save, stop=stop)


def _recovery_result(intent, entry, pending, *, status, reason,
                     journal_sha=None, post_sha=None):
    code = {"RECOVERED": 0, "DEFER": 4, "HARD_STOP": 1}[status]
    value = q.seal({"schema": "modops.skse-recovery-result.v1",
                    "run_id": intent["run_id"], "trial_id": intent["trial_id"],
                    "exit_code": code, "status": status, "code": status,
                    "reason": reason, "entry": "rollback",
                    "entry_receipt_sha256": entry["sha256"],
                    "pending_sha256": pending["sha256"],
                    "restored_journal_sha256": journal_sha,
                    "post_snapshot_sha256": post_sha})
    q.validate_document(value, "recovery")
    return value


def rollback_exact_files(journal_dir, staging_receipt, *, instance_doc, state_root,
                         guard_snapshot, activity, formal_save, stop,
                         before_mutation, formal_roots, recovery=False):
    """Only exact, previously recorded nodes can be removed; no broad cleanup.

    A deferred rollback leaves both the journal and ledger byte-identical.
    A fully proven interruption is eligible for an explicit protective recovery.
    """
    require(callable(before_mutation), "STAGE_OBSERVER_MISSING")
    try:
        doc = q.validate_instance_doc(instance_doc)
        journal = _root(journal_dir)
        intent, before, entry, events = _journal_events(journal)
        require(staging_receipt == entry and
                staging_receipt["sha256"] == entry["sha256"],
                "STAGE_WRONG_RECEIPT")
        require(intent["run_id"] == doc["run_id"]
                and intent["trial_id"] == doc["trial_id"]
                and intent["bindings"] == doc["bindings"]
                and intent["file_plan"] == doc["skse_files"],
                "STAGE_RECOVERY_BINDING")
        target = _synthetic_target(intent["target_root"])
        home = _ledger_home(state_root)
        require(callable(formal_roots), "STAGE_FORMAL_UNRESOLVED")
        try:
            formal = list(formal_roots())
        except SkseStageError:
            raise
        except Exception as exc:
            raise SkseStageError("STAGE_FORMAL_UNRESOLVED") from exc
        # NN-2: the same rules as formal_protected_roots (at least two entries, all absolute strings)
        require(len(formal) >= 2 and all(type(r) is str and os.path.isabs(r) for r in formal),
                "STAGE_FORMAL_UNRESOLVED")
        _protected(target, doc, home, journal, formal)
        group = _ledger_folder(home, doc["game_root"])
        folder = group / intent["operation_id"]
        require(api.ni_lookup(folder) == "present", "STAGE_PENDING_MISSING")
        rows = _pending_rows(doc["game_root"], home)
        found = [r for r in rows if r[1]["operation_id"] == intent["operation_id"]]
        require(len(found) == 1, "STAGE_PENDING_MISSING")
        folder, pending, resolved, claim = found[0]
        require(pending["instance_doc_sha256"] == q.digest(doc)
                and pending["entry_receipt_sha256"] == entry["sha256"]
                and pending["intent_sha256"] == intent["sha256"]
                and pending["pre_snapshot_sha256"] == before["sha256"]
                and pending["target_identity"] == before["target_identity"]
                and q.same(pending["journal_root"], journal),
                "STAGE_PENDING_BINDING")
        require(resolved is None, "STAGE_ALREADY_RESOLVED")
        require(events[-1]["phase"] != "HARD_STOP", "STAGE_RECOVERY_TERMINAL")
        require(recovery or events[-1]["phase"] == "STAGED",
                "STAGE_RECOVERY_REQUIRES_EXPLICIT")
        # Prior to any guard, a replaced file or foreign child is a HARD_STOP.
        _verify_root(before, events[-1]["owned_nodes"], intent["file_plan"])
    except q.Mo2QualificationError as exc:
        raise SkseStageError(exc.code, exc.detail) from exc
    permit = (pending["sha256"], intent["run_id"], intent["trial_id"],
              intent["operation_id"], entry["sha256"])
    _IN_SESSION_PERMITS.discard(permit)

    def unwind(event, nodes):
        if event["phase"] not in ("ROLLBACK_STARTED", "FILE_REMOVED", "DIR_REMOVED"):
            event = _append_event(journal, intent, before, entry, event,
                                  "ROLLBACK_STARTED", list(nodes))
        # Ownership of every node is proven by its immutable FILE_CREATED /
        # DIR_CREATED event AND the current whole-root inventory at each step.
        while nodes:
            item = nodes[-1]
            relative = q.member(item["destination"])
            path = target.joinpath(*relative.split("/"))
            _verify_root(before, nodes, intent["file_plan"])
            require(_ident(path) == item["identity"], "STAGE_REPLACED_NODE")
            if item["kind"] == "FILE":
                planned = next((p for p in intent["file_plan"]
                                if p["destination"].casefold() == relative.casefold()), None)
                require(planned is not None, "STAGE_NODE_NOT_PLANNED")
                length, sha, _ = _read_hash(path, planned["bytes"], time.monotonic() + 60)
                require(length == planned["bytes"] and sha == item["sha256"],
                        "STAGE_FILE_DRIFT")
                before_mutation("unlink", str(path))
                _verify_root(before, nodes, intent["file_plan"])
                try:
                    os.unlink(api.win_long(path))
                except OSError as exc:
                    raise SkseStageError("STAGE_ROLLBACK_FILE_UNKNOWN") from exc
                phase = "FILE_REMOVED"
            else:
                require(item["kind"] == "DIRECTORY", "STAGE_NODE_KIND")
                before_mutation("rmdir", str(path))
                _verify_root(before, nodes, intent["file_plan"])
                try:
                    require(not list(os.scandir(api.win_long(path))),
                            "STAGE_FOREIGN_CHILD")
                    os.rmdir(api.win_long(path))
                except OSError as exc:
                    raise SkseStageError("STAGE_ROLLBACK_DIR_UNKNOWN") from exc
                phase = "DIR_REMOVED"
            nodes.pop()
            event = _append_event(journal, intent, before, entry, event,
                                  phase, list(nodes))
            _verify_root(before, nodes, intent["file_plan"])
        _verify_root(before, [], intent["file_plan"])
        return _append_event(journal, intent, before, entry, event, "RESTORED", [])

    def put_once(path, value):
        """Create-only; an existing file must be byte-identical (a finished earlier step)."""
        raw = q.canonical(value)
        if api.ni_lookup(path) == "absent":
            _create_json(path, value)
        else:
            require(q.plain_read(path, len(raw) + 1) == raw, "STAGE_LEDGER_COMPANION")

    def dispatch():
        _verified_pending(folder, pending, claim, allow_restored=True)
        event = _journal_latest(journal)
        nodes = list(event["owned_nodes"])
        _verify_root(before, nodes, intent["file_plan"])
        if event["phase"] != "RESTORED":
            event = unwind(event, nodes)
        require(event["phase"] == "RESTORED" and event["owned_nodes"] == [], "STAGE_RESTORE_INCOMPLETE")
        # KK-7: a RESTORED journal without companions is finished here: re-snapshot,
        # prove equality with the pre-snapshot, then write create-only, never delete.
        post = snapshot_game_root(target)
        require(post["target_identity"] == before["target_identity"]
                and post["inventory_sha256"] == before["inventory_sha256"]
                and post["entries"] == before["entries"], "STAGE_POST_RESTORE_DRIFT")
        post_path = journal / "post-snapshot.json"
        if api.ni_lookup(post_path) == "absent":
            _create_json(post_path, post)
        else:
            post = _load_json(post_path, "snapshot")
            require(post["target_identity"] == before["target_identity"]
                    and post["inventory_sha256"] == before["inventory_sha256"]
                    and post["entries"] == before["entries"], "STAGE_POST_RESTORE_DRIFT")
        recovery_path = journal / "recovery.json"
        if api.ni_lookup(recovery_path) == "absent":
            result = _recovery_result(intent, entry, pending,
                                      status="RECOVERED", reason="EXACT_RESTORE",
                                      journal_sha=event["sha256"], post_sha=post["sha256"])
            _create_json(recovery_path, result)
        else:
            result = _load_json(recovery_path, "recovery")
            require(result["status"] == "RECOVERED"
                    and result["pending_sha256"] == pending["sha256"]
                    and result["entry_receipt_sha256"] == entry["sha256"]
                    and result["restored_journal_sha256"] == event["sha256"]
                    and result["post_snapshot_sha256"] == post["sha256"],
                    "STAGE_RECOVERY_COMPANION_INVALID")
        # KK-1: copy the immutable evidence into the ledger before resolved.json, so a
        # resolved row never needs the TEMP journal or the live target again.
        for name, value in (("snapshot.json", before), ("restored-journal.json", event),
                            ("recovery.json", result), ("post-snapshot.json", post)):
            put_once(folder / name, value)
        resolved = q.seal({"schema": "modops.skse-rollback-resolved.v1",
                           "pending_sha256": pending["sha256"],
                           "restored_journal_sha256": event["sha256"],
                           "recovery_receipt_sha256": result["sha256"],
                           "post_snapshot_sha256": post["sha256"]})
        q.validate_document(resolved, "resolved")
        _create_json(folder / "resolved.json", resolved)
        require(pending_rollback_state(doc["game_root"], home)["state"] == "CLEAR",
                "STAGE_RESTORE_LEDGER_UNKNOWN")
        return result

    au = api.toolkit_sibling("autonomy")
    decision, result = au.guarded_entry(
        "rollback", "observed_launch", guard_snapshot, dispatch,
        activity=activity, formal_save=formal_save, stop=stop,
        run_id=intent["run_id"], receipt=entry)
    if decision.kind == "DEFER":
        return _recovery_result(intent, entry, pending, status="DEFER",
                                reason=decision.reason)
    if decision.kind != "PROCEED":
        raise SkseStageError(decision.reason, "protective rollback refused",
                             status=decision.kind)
    return result


def recover_interrupted_stage(journal_dir, staging_receipt, *,
                              instance_doc, state_root, guard_snapshot,
                              activity, formal_save, stop, before_mutation, formal_roots):
    """Separate, receipt-bound protective recovery, never a stage/resume."""
    return rollback_exact_files(journal_dir, staging_receipt,
                                instance_doc=instance_doc, state_root=state_root,
                                guard_snapshot=guard_snapshot, activity=activity,
                                formal_save=formal_save, stop=stop,
                                before_mutation=before_mutation, formal_roots=formal_roots,
                                recovery=True)
