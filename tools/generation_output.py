"""Internal post-native output observations; no execution, installation or acceptance.

The execution coordinator must prove exclusive ownership and process cleanup
before calling this module. A byte inventory does not validate Havok/behavior formats,
complete game inputs, source rights, protection snapshots or runtime usability.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat

MAX_ENTRIES = 200_000
MAX_BYTES = 2 << 30
MAX_PATH = 150
BLOCK = 1 << 20
TRANSPORT_SCHEMA = "modops.generation-native-transport.v1"
TABLE_MEMBERS = ("meshes/animationdatasinglefile.txt", "meshes/animationsetdatasinglefile.txt")


def fail(api, code, message):
    raise api.ModopsError("GENERATION_OUTPUT_" + code, message, "ROLLBACK_FAILED")


def transport_complete(api, document, request_sha256, executable, argv, cwd, environment):
    """Check exact execution facts, not a caller-provided PASS label.

    Outer-process termination and UTF-8/JSON admission must already be checked by
    the coordinator. These predicates do not replace its independent postflight.
    """
    if not isinstance(document, dict):
        fail(api, "TRANSPORT", "missing native transport document")
    expected = {
        "schema": TRANSPORT_SCHEMA, "request_sha256": request_sha256,
        "state": "TRANSPORT_COMPLETE_UNVERIFIED", "reason": "PASS",
        "executable": str(executable), "argv": list(argv),
        "working_directory": str(cwd), "environment": dict(environment),
        "failure_phase": None, "exception_type": None,
    }
    keys = set(expected) | {"native", "generation_ready", "runtime_ready", "accepted", "execution_attempted", "executed"}
    if set(document) != keys or any(document.get(key) != value for key, value in expected.items()):
        fail(api, "TRANSPORT", "native transport facts differ from the admitted invocation")
    if (any(document.get(key) is not False for key in ("generation_ready", "runtime_ready", "accepted"))
            or any(document.get(key) is not True for key in ("execution_attempted", "executed"))):
        fail(api, "TRANSPORT", "native transport readiness or execution flags are invalid")
    native = document.get("native")
    native_keys = {"Reason", "Stdout", "Stderr", "PostExitAccounting", "FinalCleanupAccounting", "ExitCode", "RootProcessId",
                   "ElapsedMilliseconds", "RootProcessExited", "ProcessTreeClean", "StdoutUTF8Valid", "StderrUTF8Valid"}
    if (not isinstance(native, dict) or set(native) != native_keys or native.get("Reason") != "PASS"
            or type(native.get("ElapsedMilliseconds")) is not int or not 0 <= native["ElapsedMilliseconds"] < (1 << 63)
            or type(native.get("ExitCode")) is not int or native["ExitCode"] != 0
            or type(native.get("RootProcessId")) is not int or native["RootProcessId"] <= 0
            or any(native.get(key) is not True for key in
                   ("RootProcessExited", "ProcessTreeClean", "StdoutUTF8Valid", "StderrUTF8Valid"))
            or native.get("PostExitAccounting") != "POST_EXIT_EMPTY"
            or native.get("FinalCleanupAccounting") != "FINAL_CLEANUP_EMPTY"
            or any(not isinstance(native.get(key), str) for key in ("Stdout", "Stderr"))
            or any(len(native[key].encode("utf-8")) > 1 << 20 for key in ("Stdout", "Stderr"))
            or native.get("Stderr") != ""):
        fail(api, "TRANSPORT", "natural process exit and descendant cleanup are not proven")
    return native


def host_complete(api, cin, paths, request, request_sha256, evidence, outer, transport, protection_ok, budget, deadline):
    """Shared strict typed outcome gate; logs/exit0 never synthesize completion."""
    return api.toolkit_sibling("generation_host").complete(api, cin, paths, request, request_sha256,
                                                           evidence, outer, transport, protection_ok, budget, deadline)


def _identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def parse_animation_table(api, data, state, rel):
    """Native writer framing, not the template parser's inter-section/trailing-blank tolerance."""
    scan = api.GxTableScanner(data, state, rel, output=True)
    count = scan.count("native animation project count", minimum=1)
    names, seen = [], set()
    for _ in range(count):
        line = scan.take("native animation project .txt name", nonempty=True)
        name = line[:-4]
        if not line.endswith(".txt") or not name or name != name.strip(" ") or any(c in name for c in "/\\:."):
            scan.fail("native project name is outside the writer domain")
        key = name.translate(api.GX_ASCII_FOLD)
        if key in seen:
            scan.fail("native project names repeat under ASCII folding")
        seen.add(key)
        names.append(name)
    rows = []
    for name in names:
        api.gx_table_record(state, "native animation project")
        declared = scan.count("native animation section line count")
        api.gx_table_record(state, "native animation section")
        end, scan.end = scan.end, scan.pos + declared
        lead = scan.number("native animation lead", "signed")
        assets = scan.count("native asset count", minimum=1)
        asset_lines = []
        for _ in range(assets):
            asset_lines.append(scan.take("native asset line"))
        flag = scan.take("native motion flag")
        if flag not in ("0", "1"):
            scan.fail("native flag must be exactly 0 or 1")
        clips, motions = [], []
        while scan.pos < scan.end:
            api.gx_table_clip(scan, projection=clips)
            if scan.take("native clip separator") != "":
                scan.fail("native populated clip requires one counted empty separator")
        scan.end = end
        if flag == "0" and clips:
            scan.fail("UNSUPPORTED_WRITER_LAYOUT: flag 0 with clips")
        if flag == "1":
            if not clips and scan.take("native empty-clip join line") != "":
                scan.fail("zero-clip flag-1 section requires one empty line outside its count")
            declared = scan.count("native motion section line count")
            api.gx_table_record(state, "native motion section")
            end, scan.end = scan.end, scan.pos + declared
            ids = set()
            while scan.pos < scan.end:
                ident = api.gx_table_motion(scan, projection=motions)
                if ident in ids:
                    scan.fail("native motion IDs repeat within one section")
                ids.add(ident)
                if scan.take("native motion separator") != "":
                    scan.fail("native populated motion requires one counted empty separator")
            scan.end = end
            if not motions and scan.take("native empty-motion join line") != "":
                scan.fail("zero-block motion section requires one empty line outside its zero count")
        rows.append({"name": name, "key": name.translate(api.GX_ASCII_FOLD), "lead": lead, "assets": tuple(asset_lines),
                     "flag": int(flag), "clips": clips, "motions": motions})
    scan.finish()
    return rows


def parse_set_table(api, data, state, rel):
    """Exact set writer record framing: no additional inter-record or trailing separators."""
    scan = api.GxTableScanner(data, state, rel, output=True)
    count = scan.count("native set-data project count", minimum=1)
    paths, keys = [], set()
    for _ in range(count):
        path = scan.take("native set-data project path", nonempty=True)
        parts = path.split("\\")
        if (any(not part or part != part.strip(" ") for part in parts) or ":" in path or "/" in path
                or not parts[-1].endswith(".txt") or len(parts[-1]) <= 4):
            scan.fail("native set-data path is outside the writer domain")
        key = parts[-1][:-4]
        folded = key.translate(api.GX_ASCII_FOLD)
        if folded in keys:
            scan.fail("native set-data keys repeat under ASCII folding")
        keys.add(folded)
        paths.append((key, path))
    rows = []
    for key, path in paths:
        api.gx_table_record(state, "native set-data project")
        count = scan.count("native set count")
        names, seen = [], set()
        for _ in range(count):
            name = scan.take("native set name")
            folded = name.translate(api.GX_ASCII_FOLD)
            if folded in seen:
                scan.fail("native set names repeat under ASCII folding")
            seen.add(folded)
            names.append(name)
        sets = []
        for name in names:
            api.gx_table_set(scan, name, projection=sets)
        rows.append({"path": path, "key": key, "sets": sets})
    scan.finish()
    return rows


def table_equal(api, expected, actual, state, where, depth=0):
    """Bounded exact structural equality; float fields already contain correctly rounded binary32 bits."""
    api.gx_table_tick(state)
    work = state.get("comparisons", 0)
    if work >= api.GX_TABLE_LINES_MAX + 16 * api.GX_TABLE_RECORDS_MAX:
        fail(api, "TABLE_LIMIT", "bounded table comparison work exceeded")
    state["comparisons"] = work + 1
    if depth > 8:
        fail(api, "TABLE_UNSUPPORTED", "unmodelled private table projection nesting")
    if isinstance(expected, (tuple, list)) and isinstance(actual, (tuple, list)):
        if len(expected) != len(actual):
            fail(api, "TABLE_MISMATCH", where + ": ordered field length changed")
        for index in range(len(expected)):
            table_equal(api, expected[index], actual[index], state, where, depth + 1)
    elif isinstance(expected, dict) and isinstance(actual, dict):
        if expected.keys() != actual.keys():
            fail(api, "TABLE_MISMATCH", where + ": record fields changed")
        for key in expected:
            table_equal(api, expected[key], actual[key], state, where, depth + 1)
    elif type(expected) is not type(actual) or expected != actual:
        fail(api, "TABLE_MISMATCH", where + ": preserved or modeled field changed")


def compare_animation_table(api, baseline, actual, expectations, state):
    if len(actual) < len(baseline):
        fail(api, "TABLE_MISMATCH", "animation-data baseline projects are missing")
    unsupported = "unexplained animation-data project additions" if len(actual) > len(baseline) else None
    fresh_ids = set()
    for index in range(len(baseline)):
        api.gx_table_tick(state)
        before, after = baseline[index], actual[index]
        where = "animation project " + before["name"]
        for field in ("name", "key", "lead", "assets", "flag"):
            table_equal(api, before[field], after[field], state, where)
        for field in ("clips", "motions"):
            if len(after[field]) < len(before[field]):
                fail(api, "TABLE_MISMATCH", where + ": baseline " + field + " missing")
            for position in range(len(before[field])):
                table_equal(api, before[field][position], after[field][position], state, where + " baseline " + field)
        modeled = expectations["clips"].get(before["key"], {})
        seen, paired = set(), {}
        for position in range(len(before["clips"]), len(after["clips"])):
            api.gx_table_tick(state)
            clip = after["clips"][position]
            key = clip["name"].translate(api.GX_ASCII_FOLD)
            pair = modeled.get(key)
            if pair is None or key in seen:
                unsupported = unsupported or where + ": unexplained or repeated added clip"
                continue
            seen.add(key)
            for field in ("name", "floats", "triggers"):
                table_equal(api, pair["clip"][field], clip[field], state, where + " injected clip")
            ident = clip["id"]
            if (not 0 <= ident <= 32767 or ident in expectations["clip_ids"] or ident in expectations["motion_ids"]
                    or ident in fresh_ids):
                fail(api, "TABLE_MISMATCH", where + ": injected clip ID is not globally fresh in 0..32767")
            fresh_ids.add(ident)
            paired[ident] = pair["motion"]
        if len(seen) != len(modeled):
            fail(api, "TABLE_MISMATCH", where + ": modeled injected clip is missing")
        matched = set()
        for position in range(len(before["motions"]), len(after["motions"])):
            api.gx_table_tick(state)
            motion = after["motions"][position]
            ident = motion["id"]
            expected = paired.get(ident)
            if expected is None or ident in matched:
                unsupported = unsupported or where + ": unexplained or repeated added motion"
                continue
            matched.add(ident)
            for field in ("duration", "translations", "rotations"):
                table_equal(api, expected[field], motion[field], state, where + " paired injected motion")
        if len(matched) != len(paired):
            fail(api, "TABLE_MISMATCH", where + ": modeled injected clip has no paired motion ID")
    return unsupported


def compare_set_table(api, baseline, actual, expectations, state):
    if len(actual) < len(baseline):
        fail(api, "TABLE_MISMATCH", "set-data baseline projects are missing")
    unsupported = "unexplained set-data project additions" if len(actual) > len(baseline) else None
    for index in range(len(baseline)):
        api.gx_table_tick(state)
        before, after = baseline[index], actual[index]
        where = "set-data project " + before["key"]
        for field in ("path", "key"):
            table_equal(api, before[field], after[field], state, where)
        if len(after["sets"]) < len(before["sets"]):
            fail(api, "TABLE_MISMATCH", where + ": baseline sets missing")
        if len(after["sets"]) > len(before["sets"]):
            unsupported = unsupported or where + ": unexplained set additions"
        for position in range(len(before["sets"])):
            api.gx_table_tick(state)
            original, observed = before["sets"][position], after["sets"][position]
            for field in ("name", "version", "triggers", "conditions", "attacks"):
                table_equal(api, original[field], observed[field], state, where)
            prefix = original["infos"]
            additions = expectations["set_additions"].get((before["key"], original["name"].translate(api.GX_ASCII_FOLD)), ())
            required = len(prefix) + len(additions)
            if len(observed["infos"]) < required:
                fail(api, "TABLE_MISMATCH", where + ": baseline or modeled CRC triplets missing")
            for info in range(len(prefix)):
                table_equal(api, prefix[info], observed["infos"][info], state, where + " baseline CRC prefix")
            for info in range(len(additions)):
                table_equal(api, additions[info], observed["infos"][len(prefix) + info], state, where + " ordered injected CRC")
            if len(observed["infos"]) > required:
                unsupported = unsupported or where + ": unexplained CRC triplet additions"
    return unsupported


def validate_tables(api, root, inventory, cin, budget, deadline):
    """Mandatory fresh semantic reobservation, with independent post-native phase state and owner-separated read caches."""
    expectations = cin["_table_expectations"]
    if any(rel not in inventory for rel in TABLE_MEMBERS):
        fail(api, "TABLE_MISMATCH", "both exact rewritten animation tables are mandatory")
    state = api.gx_table_state(budget, deadline)
    owner = {"final": root}
    try:
        data = api.gx_table_bytes(owner, TABLE_MEMBERS[0], inventory[TABLE_MEMBERS[0]], state, owner_kind="output")
        animation = parse_animation_table(api, data, state, TABLE_MEMBERS[0])
        data = api.gx_table_bytes(owner, TABLE_MEMBERS[1], inventory[TABLE_MEMBERS[1]], state, owner_kind="output")
        sets = parse_set_table(api, data, state, TABLE_MEMBERS[1])
        animation_extra = compare_animation_table(api, expectations["animation"], animation, expectations, state)
        set_extra = compare_set_table(api, expectations["sets"], sets, expectations, state)
        # Preserve/check all modeled records before refusing well-framed unexplained extras; never presume FNIS/OAR exceptions.
        if animation_extra or set_extra:
            fail(api, "TABLE_UNSUPPORTED", animation_extra or set_extra)
        api.gx_table_tick(state)
    except api.ModopsError as exc:
        if exc.code.startswith("GENERATION_OUTPUT_TABLE_"):
            raise
        if exc.code in ("GENERATION_TABLE_LIMIT", "GENERATION_DEADLINE", "GENERATION_HASH_BUDGET", "AUDIT_LIMIT"):
            fail(api, "TABLE_LIMIT", "bounded table reobservation refused: " + str(exc))
        fail(api, "TABLE_UNSUPPORTED", "strict table reobservation refused: " + str(exc))


def collect(api, root: Path, authored: dict, cin: dict, budget: list, deadline):
    """Observe a quiescent output tree twice under fixed bounds, without modifying it.

    `authored` is the coordinator's invariant control-file inventory (e.g.
    ActiveMods.json), never an inventory returned by the native tool. It is either
    the pre-run inventory or narrowly normalized JSON whose exact semantics the
    coordinator revalidated against the pre-run bytes and records in the receipt.
    These control files are not generated artifacts. Required private `cin` projections drive mandatory bounded semantic
    reobservation of both rewritten tables after the double inventory, before publication. Every format/readiness flag remains
    false: neither this subset comparison, a suffix nor process exit constitutes full format or runtime approval.
    """
    root = Path(root)
    expectations = cin.get("_table_expectations") if isinstance(cin, dict) else None
    required = {"gid", "animation", "sets", "clips", "set_additions", "clip_ids", "motion_ids"}
    if (not isinstance(expectations, dict) or set(expectations) != required or expectations["gid"] != cin.get("gid")
            or any(not isinstance(expectations[key], list) or not 1 <= len(expectations[key]) <= api.GX_TABLE_RECORDS_MAX
                   for key in ("animation", "sets"))
            or any(not isinstance(expectations[key], dict) or len(expectations[key]) > api.GX_TABLE_RECORDS_MAX
                   for key in ("clips", "set_additions"))
            or any(not isinstance(expectations[key], set) or len(expectations[key]) > api.GX_TABLE_RECORDS_MAX
                   for key in ("clip_ids", "motion_ids"))):
        fail(api, "TABLE_UNSUPPORTED", "verified private cin table expectations are required; no caller PASS flag is accepted")
    if budget[0] < api.GX_TABLE_BUDGET:
        fail(api, "TABLE_LIMIT", "collector lacks its explicitly reserved table-read allowance")
    # Carve this fixed allowance out of the supplied total once, before either whole-tree hash. Never refill either bucket.
    budget[0] -= api.GX_TABLE_BUDGET
    table_budget = [api.GX_TABLE_BUDGET]
    if not isinstance(authored, dict) or not authored:
        fail(api, "BASELINE", "a nonempty pre-native authored inventory is required")
    if len(authored) > MAX_ENTRIES:
        fail(api, "LIMIT", "authored inventory exceeds the fixed entry limit")
    for rel, pair in authored.items():
        api.ni_member(rel, "native authored output")
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or type(pair[0]) is not int
                or pair[0] < 0 or not isinstance(pair[1], str)
                or not api.re.fullmatch(r"[0-9a-f]{64}", pair[1])):
            fail(api, "BASELINE", "invalid pre-native authored inventory")
    inventory, identities, dirs, names = {}, {}, {}, set()
    count, total = 0, 0
    try:
        # Resolve/ancestry admission is the coordinator's responsibility. Also
        # check ancestry here so neither traversal follows an observed junction.
        for ancestor in (root, *root.parents):
            st = os.lstat(ancestor)
            if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                fail(api, "PATH", "native output ancestry is not plain directories")
        root_st = os.lstat(root)
        device = root_st.st_dev
        todo = [root]
        while todo:
            api.tm_deadline_check(deadline)
            folder = todo.pop()
            before = os.lstat(folder)
            if api._acq_is_link(before) or not stat.S_ISDIR(before.st_mode) or before.st_dev != device:
                fail(api, "PATH", "native output contains a link or another volume")
            entries = []
            with os.scandir(folder) as scan:
                for entry in scan:
                    count += 1
                    if count > MAX_ENTRIES:
                        fail(api, "LIMIT", "native output entry limit exceeded")
                    entries.append(entry.name)
            dirs[str(folder)] = ((before.st_dev, before.st_ino), tuple(sorted(entries)))
            for name in entries:
                api.tm_deadline_check(deadline)
                path = folder / name
                rel = path.relative_to(root).as_posix()
                api.ni_member(rel, "native output")
                if len(rel.encode("utf-16-le")) // 2 > MAX_PATH:
                    fail(api, "LIMIT", "native output relative path exceeds the fixed bound")
                key = rel.casefold()
                if key in names:
                    fail(api, "PATH", "native output contains case-equivalent paths")
                names.add(key)
                st = os.lstat(path)
                if api._acq_is_link(st) or st.st_dev != device:
                    fail(api, "PATH", "native output contains a link or another volume")
                if stat.S_ISDIR(st.st_mode):
                    todo.append(path)
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    fail(api, "PATH", "native output contains a special file or hard link")
                if rel in TABLE_MEMBERS and st.st_size > api.GX_TABLE_FILE_MAX:
                    fail(api, "TABLE_LIMIT", "native table exceeds its per-file cap before any read")
                total += st.st_size
                if total > MAX_BYTES or st.st_size > budget[0]:
                    fail(api, "LIMIT", "native output byte or shared hash budget exceeded")
                budget[0] -= st.st_size
                digest = hashlib.sha256()
                identity = _identity(st)
                with open(path, "rb") as handle:
                    if _identity(os.fstat(handle.fileno())) != identity:
                        fail(api, "DRIFT", "native output changed before reading")
                    remaining = st.st_size
                    while remaining:
                        api.tm_deadline_check(deadline)
                        block = handle.read(min(BLOCK, remaining))
                        if not block:
                            fail(api, "DRIFT", "native output shortened while reading")
                        digest.update(block)
                        remaining -= len(block)
                    if (_identity(os.fstat(handle.fileno())) != identity
                            or _identity(os.lstat(path)) != identity):
                        fail(api, "DRIFT", "native output changed while reading")
                inventory[rel] = [st.st_size, digest.hexdigest()]
                identities[rel] = identity
        for rel, pair in authored.items():
            if inventory.get(rel) != list(pair):
                fail(api, "AUTHORED_DRIFT", "native execution changed or removed authored output bytes")
        # Exact second traversal/hash: reject missing/extra files, extra empty
        # folders, links and digest changes instead of silently filtering them.
        proof = api.tm_verify_tree(root, inventory, budget, max_entries=MAX_ENTRIES, deadline=deadline)
        if proof["dir_id"] != [root_st.st_dev, root_st.st_ino]:
            fail(api, "DRIFT", "native output root changed identity")
        for rel, identity in identities.items():
            api.tm_deadline_check(deadline)
            if _identity(os.lstat(root.joinpath(*rel.split("/")))) != identity:
                fail(api, "DRIFT", "native output file identity changed after verification")
        for folder, (identity, old_names) in dirs.items():
            api.tm_deadline_check(deadline)
            st = os.lstat(folder)
            current = []
            with os.scandir(folder) as scan:
                for entry in scan:
                    current.append(entry.name)
                    if len(current) > len(old_names):
                        fail(api, "DRIFT", "native output directory grew after verification")
            if ((st.st_dev, st.st_ino) != identity or api._acq_is_link(st)
                    or tuple(sorted(current)) != old_names):
                fail(api, "DRIFT", "native output directory changed after verification")
        validate_tables(api, root, inventory, cin, table_budget, deadline)
        for rel in TABLE_MEMBERS:
            api.tm_deadline_check(deadline)
            if _identity(os.lstat(root.joinpath(*rel.split("/")))) != identities[rel]:
                fail(api, "DRIFT", "native table identity changed during semantic reobservation")
    except OSError as exc:
        fail(api, "IO", "native output observation failed: " + type(exc).__name__)
    generated = {rel: pair for rel, pair in sorted(inventory.items()) if rel not in authored}
    if not generated:
        fail(api, "EMPTY", "native execution produced no new output files")
    return {
        "schema": "modops.generation-output-observation.v1",
        "state": "OBSERVED_UNVERIFIED", "root_identity": proof["dir_id"],
        "inventory": dict(sorted(inventory.items())), "generated": generated,
        "inventory_sha256": api.tm_inventory_sha(inventory),
        "files": len(inventory), "bytes": total,
        "format_qualified": False, "generation_ready": False,
        "runtime_ready": False, "accepted": False,
        "gaps": ["OUTPUT_FORMAT_NOT_QUALIFIED", "GAME_INPUT_CLOSURE_NOT_ESTABLISHED",
                 "PROTECTION_POSTFLIGHT_REQUIRED", "RIGHTS_NOT_ADMITTED", "RUNTIME_NOT_QUALIFIED"],
    }
