"""Admit reviewed private generated packages for a separate new-game trial, never the producing trial.

Review declarations are explicit owner/controller inputs, not authenticated signatures and not runtime verdicts.
No network, archive relocation, mod/profile writes, activation, or model/provider calls occur here.
"""
from __future__ import annotations

import copy
import hashlib
import io
import re
import struct
import time
import zipfile
from pathlib import Path, PurePosixPath

SCHEMA = "modops.generated-artifact-admission.v1"
REVIEW = "modops.generated-artifact-review.v1"
LOCAL_V1 = "modops.trial-localization-artifact.v1"
LOCAL_V2 = "modops.trial-localization-artifact.v2"  # adds explicit receipt-bound plugin string tables
STRING_SCOPE = "separate-new-game-catalogue-and-string-table-intent"
STRING_POLICY = "modops.generated-string-table-intent.v1"
LOCAL_V3 = "modops.trial-localization-artifact.v3"  # adds explicit same-name inline-plugin text overlays (exclusive with v2 tables)
LOCAL_V4 = "modops.trial-localization-artifact.v4"  # loose translation text plus the explicit packed-interface model, no plugin mode
INLINE_SCOPE = "separate-new-game-catalogue-and-inline-plugin-intent"
INLINE_POLICY = "modops.generated-inline-plugin-intent.v1"
LIMIT = 16 << 20
TOTAL = 128 << 20
FACTS = ("rights", "cost", "runtime", "resources", "ranking", "localization", "dependencies", "conflicts", "generators")
HEX = re.compile(r"[0-9a-f]{64}")
ADMISSION_FLAGS = ("activated", "runtime_ready", "accepted", "authorizes_install", "authorizes_live_replacement", "authorizes_save_migration",
                   "review_assertions_authenticated")


def fail(api, code, message, status="FAIL"):
    raise api.ModopsError("ARTIFACT_ADMISSION_" + code, message, status)


def relative(api, value):
    api._pv_str(value, "artifact/evidence relative path", limit=2048)
    parts = PurePosixPath(value).parts
    if "\\" in value or not parts or "/".join(parts) != value or PurePosixPath(value).is_absolute():
        fail(api, "PATH", "only canonical relative member paths are admitted")
    for part in parts:
        api._pv_file_name(part, "artifact/evidence path component")
        if part in (".", ".."):
            fail(api, "PATH", "relative parent/self components are not admitted")
    return parts


def evidence_rows(api, review):
    rows = review.get("evidence") if isinstance(review, dict) else None
    def row(value, where):
        api._pv_obj(value, where, ("file", "sha256"))
        relative(api, value["file"])
        api._pv_str(value["sha256"], where + ".sha256", HEX)
    api._pv_list(rows, "review.evidence", 64, row, 1)
    if len({r["file"].casefold() for r in rows}) != len(rows):
        fail(api, "EVIDENCE", "duplicate evidence paths")
    return rows


def destinations(api, args):
    # Refuse error-report fallback until every review-named evidence input has been protected.
    def refuse(_):
        fail(api, "REPORT_GUARD", "report destinations were not fully admitted")
    args.write_report = refuse
    if getattr(args, "admission", None):  # the source admission is its own input: never the review, the artifact or another named input
        parent = Path(args.admission)
        for label, other in (("--review", Path(args.review)), ("the --artifact-root manifest", Path(args.artifact_root) / "manifest.json"),
                             ("--receipt", Path(args.receipt)), ("--candidates", Path(args.candidates)), ("--request", Path(args.request))):
            if api._plan_path_key(parent) == api._plan_path_key(other):
                fail(api, "INPUT_ALIAS", "--admission (the source admission) is the same file as " + label)
        if api.tm_contains(Path(args.artifact_root), parent):
            fail(api, "INPUT_ALIAS", "the source admission must lie outside --artifact-root")
    review, binding = api.plan_input(args.review, "artifact review")
    args.admission_review_sha256 = binding["sha256"]
    extra = ["artifact_root", "review", "request"]
    manifest, manifest_binding = api.plan_input(Path(args.artifact_root) / "manifest.json", "generated artifact manifest")
    args.admission_manifest_sha256 = manifest_binding["sha256"]
    native_names, native_roots = api.toolkit_sibling("native_admission").guard_inputs(api, args, manifest)
    extra.extend(native_names)
    for i, row in enumerate(evidence_rows(api, review)):
        name = "admission_evidence_" + str(i)
        setattr(args, name, str(Path(args.review).absolute().parent.joinpath(*relative(api, row["file"]))))
        extra.append(name)
    api.toolkit_sibling("semantic_patch").destinations(
        api, args, extra_inputs=tuple(extra), extra_roots=(("source generated artifact", Path(args.artifact_root)), *native_roots))
    if getattr(args, "report", None):
        writer = args.write_report
        def guarded_report(data):
            _, current = api.plan_input(args.review, "artifact review report guard")
            _, current_manifest = api.plan_input(Path(args.artifact_root) / "manifest.json", "artifact manifest report guard")
            if current["sha256"] != args.admission_review_sha256 or current_manifest["sha256"] != args.admission_manifest_sha256:
                fail(api, "REVIEW_CHANGED", "review/manifest evidence namespace changed; no report file is written")
            writer(data)
        args.write_report = guarded_report


class Reader:
    def __init__(self, api, args):
        self.api, self.args, self.files, self.pins, self.total = api, args, {}, [], 0
        self.external_rechecks = []
        self.native_bindings = []
        self.string_bindings = []
        self.interface_bindings = []
        self.inline_bindings = []
        self.font_blocks = False  # set when a localization artifact carries a re-derived static font coverage block
        self.package_members = {}  # generated candidate id -> sorted member names of its package, set by package_inputs

    def read(self, path, limit=LIMIT):
        path = Path(path).absolute()
        if path in self.files:
            raw = self.files[path][0]
            if len(raw) > limit:
                fail(self.api, "LIMIT", "cached input exceeds its narrower limit")
            return raw
        if len(self.files) >= 1024:
            fail(self.api, "LIMIT", "too many admission inputs")
        for parent in reversed(list(path.parents)):
            self.api.tm_pin_existing(parent, self.pins)
        raw, identity = self.api.tm_plain_file(path, min(limit, TOTAL - self.total), "artifact admission input", self.args.audit_hash_budget)
        self.total += len(raw)
        self.files[path] = (raw, identity)
        self.api.report().inputs[str(path)] = hashlib.sha256(raw).hexdigest()
        return raw

    def document(self, path):
        return self.api.plan_input(path, "artifact admission JSON", data=self.read(path))

    def bound(self, root, value, member=False):
        self.api._pv_obj(value, "bound artifact file", ("name", "bytes", "sha256"))
        parts = relative(self.api, value["name"])
        if not member and len(parts) != 1:
            fail(self.api, "PATH", "package/manifest names must be direct artifact children")
        self.api._pv_int(value["bytes"], "artifact bytes", 0, LIMIT)
        self.api._pv_str(value["sha256"], "artifact sha256", HEX)
        raw = self.read(Path(root).joinpath(*parts))
        if len(raw) != value["bytes"] or hashlib.sha256(raw).hexdigest() != value["sha256"]:
            fail(self.api, "BYTES", "artifact bytes no longer match the completed manifest")
        return raw

    def recheck(self):
        self.api.tm_check_pins(self.pins)
        for path, (raw, identity) in self.files.items():
            now, ident = self.api.tm_plain_file(path, len(raw), "artifact admission input recheck", self.args.audit_hash_budget)
            if ident != identity or now != raw:
                fail(self.api, "INPUT_CHANGED", "an admission input changed before publication")
        for check in self.external_rechecks:
            check()


def verify_zip(api, payload, expected):
    # Admit the bounded central directory before zipfile allocates its entry objects.
    if not 1 <= len(expected) <= 256 or len(payload) < 22 or not payload.startswith(b"PK\x03\x04"):
        fail(api, "ZIP", "empty, prefixed or unsupported generated ZIP")
    sig, disk, cd_disk, here, count, size, offset, comment = struct.unpack("<4s4H2LH", payload[-22:])
    if (sig != b"PK\x05\x06" or disk or cd_disk or here != count or count != len(expected) or comment or
            size > 1 << 20 or offset + size != len(payload) - 22):
        fail(api, "ZIP", "generated ZIP directory is not bounded, single-volume and comment-free")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = archive.infolist()
        if len(entries) != count or {i.filename for i in entries} != set(expected) or len({i.filename.casefold() for i in entries}) != count:
            fail(api, "ZIP", "ZIP members differ from the exact loose output set")
        end = 0
        for info in sorted(entries, key=lambda i: i.header_offset):
            relative(api, info.filename)
            raw = expected[info.filename]
            if (info.is_dir() or info.header_offset != end or info.compress_type != zipfile.ZIP_STORED or
                    info.flag_bits & ~0x800 or info.extra or info.comment or info.create_system != 0 or info.external_attr != 0x20 or
                    info.date_time != (1980, 1, 1, 0, 0, 0) or info.file_size != len(raw) or info.compress_size != len(raw)):
                fail(api, "ZIP", "only contiguous plain stored generated members are admitted")
            if end + 30 > offset:
                fail(api, "ZIP", "truncated local ZIP header")
            fields = struct.unpack("<4s5H3L2H", payload[end:end + 30])
            sig, _, flags, method, _, _, crc, packed, unpacked, name_len, extra_len = fields
            data_start = end + 30 + name_len + extra_len
            if (sig != b"PK\x03\x04" or extra_len or flags != info.flag_bits or method != 0 or crc != info.CRC or
                    packed != len(raw) or unpacked != len(raw) or data_start + len(raw) > offset):
                fail(api, "ZIP", "local/central ZIP framing differs")
            with archive.open(info) as fh:
                if fh.read(len(raw) + 1) != raw:
                    fail(api, "ZIP", "ZIP bytes differ from the reviewed loose artifact")
            end = data_start + len(raw)
        if end != offset:
            fail(api, "ZIP", "unclaimed bytes precede the ZIP directory")


def audit(api, args):
    context = api.toolkit_sibling("trial_localization").audit_context(api, args)
    section = api.report().sections.pop("localization_source_audit", None)
    api.report().sections["artifact_admission_source_audit"] = section
    return context


def check_binary_options(api, options, codec):
    """The closed v2 set, also checked before the opt-in packed-interface loose handler can use it."""
    api._pv_obj(options, "string-table options", ("binary_string_tables", "string_source_encoding"), ("packed_precedence", "packed_interface"))
    for key in ("packed_precedence", "packed_interface"):
        if key in options and options[key] != "skyrim-se-archive-precedence.v1":
            fail(api, "SOURCE", "string-table options are not the closed explicit set")
    if options["binary_string_tables"] is not True or options["string_source_encoding"] not in codec.ENCODINGS:
        fail(api, "SOURCE", "string-table options are not the closed explicit set")


def binary_inputs(api, reader, root, manifest, context, base, mods, rules, producer, codec, binary_arcs, archives, required,
                  string_providers):
    """The DISTINCT exact string-table path of a v2 localization artifact. Source tables, their provenance, the queued ids and the
    expected output bytes are all derived again from receipt-bound inputs, the frozen rules and the codec; the artifact is
    admitted only when every output member is byte-for-byte that derivation. Nothing here widens loose-text intent."""
    options = manifest.get("options")
    check_binary_options(api, options, codec)
    info = producer.collect_binary(api, context, rules, options, 0)
    if (manifest.get("binary_sources") != info["sources"] or manifest.get("binary_containers") != info["containers"] or
            manifest.get("binary_gaps") != info["gaps"]):
        fail(api, "SOURCE", "string-table sources, archive scan or gaps differ from the receipt-bound installed bytes")
    def recheck_sources():  # repeated before publication: tables, archives, plugin flags and gaps must still be the same observations
        if options.get("packed_interface") == "skyrim-se-archive-precedence.v1":
            later = producer.collect_binary(api, context, rules, options, 0, fresh_packed=True)
        else:
            later = producer.collect_binary(api, context, rules, options, 0)
        if (later["sources"] != info["sources"] or later["containers"] != info["containers"] or later["gaps"] != info["gaps"] or
                [row["id"] for row in later["rows"]] != [row["id"] for row in info["rows"]]):
            fail(api, "SOURCE_CHANGED", "string-table source observations changed before publication")
    reader.external_rechecks.append(recheck_sources)
    by_path = {entry["path"].casefold(): entry for entry in info["sources"]}
    encoding = options["string_source_encoding"]
    api._pv_list(manifest.get("binary_files"), "string-table output files", 256,
                 lambda v, w: api._pv_obj(v, w, ("path", "bytes", "sha256", "format", "source_sha256", "changed", "encoding",
                                                 "normalized", "normalized_sha256")))
    outputs = {}
    for item in manifest["binary_files"]:
        rel = item["path"]
        relative(api, rel)
        low = rel.casefold()
        entry = by_path.get(low)
        if (entry is None or entry["state"] != "QUEUED" or low in outputs or item["format"] != codec.FORMAT or
                item["source_sha256"] != entry["sha256"] or low not in info["tables"] or item["encoding"] != encoding):
            fail(api, "SOURCE", "string-table output has no queued, uniquely bound source table")
        rights = base[entry["candidate"]]["rights"]
        if rights["modify"] != "allowed" or rights["translate"] != "allowed" or not rights["evidence"]:
            fail(api, "RIGHTS", "upstream modification/translation rights cannot be supplied by generated-package review", "NEEDS_HUMAN")
        raw = reader.bound(root, {"name": rel, "bytes": item["bytes"], "sha256": item["sha256"]}, member=True)
        table = info["tables"][low]
        try:
            built = codec.parse_table(raw, table["kind"])
            if built.ids != table["table"].ids:
                fail(api, "TRANSLATION", "string-table output changed the id set or id order")
            # an id is untouched when it carries its decoded source value as canonical UTF-8; anything else must be a queued target
            canonical = {sid: codec.canonical_text(table["table"], sid, encoding) for sid in built.ids}
            changed = {sid: built.text(sid) for sid in built.ids if built.text(sid) != canonical[sid]}
            if set(changed) != set(table["queued"]) or len(changed) != entry["queued"] or item["changed"] != len(changed):
                fail(api, "TRANSLATION", "string-table output does not change exactly the queued ids")
            normalized = codec.normalization(table["table"], encoding, set(changed))
            digest = codec.normalization_digest(normalized)
            if (normalized != table["normalized"] or item["normalized"] != len(normalized) or entry["normalized"] != len(normalized) or
                    item["normalized_sha256"] != digest or entry["normalized_sha256"] != digest):
                fail(api, "TRANSLATION", "the UTF-8 normalization of untouched strings differs from the queued, receipt-bound one")
            decoded = {}
            for sid, text_bytes in changed.items():
                text = text_bytes.decode("utf-8")
                escaped = codec.escape_text(text)
                if (api.validate_translation(table["queued"][sid], escaped, rules) or
                        codec.control_tokens(table["queued"][sid]) != codec.control_tokens(escaped)):
                    fail(api, "TRANSLATION", "string-table output no longer satisfies the frozen deterministic translation rules")
                decoded[sid] = text
            if codec.rebuild_table(table["table"], decoded, encoding) != raw:
                fail(api, "TRANSLATION", "string-table bytes differ from the permitted frozen-source rebuild")
            codec.verify_rebuild(table["raw"], raw, table["kind"], decoded, encoding)
        except (codec.CodecError, UnicodeDecodeError) as exc:
            fail(api, "TRANSLATION", "string-table output is not the exact permitted rebuild: " + getattr(exc, "code", "ENCODING"))
        outputs[low] = (rel, raw, entry)
    if set(outputs) != {low for low, entry in by_path.items() if entry["state"] == "QUEUED"}:
        fail(api, "SOURCE", "string-table outputs do not cover every queued table")
    covered = set()
    for arc in binary_arcs:
        source_id, cid = arc["source_candidate"], arc["candidate"]
        if source_id not in mods or arc["source_version"] != base[source_id]["version"] or arc["source_archive_sha256"] != base[source_id]["source"]["sha256"]:
            fail(api, "SOURCE", "package source version/archive differs")
        api._pv_list(arc["members"], "string-table archive members", 256, lambda v, w: relative(api, v), 1)
        names = arc["members"]
        if len(names) != len({n.casefold() for n in names}):
            fail(api, "SOURCE", "duplicate package members")
        required[cid] = {source_id}
        for name in names:
            low = name.casefold()
            if low not in outputs or outputs[low][2]["candidate"] != source_id or low in covered:
                fail(api, "SOURCE", "package membership mixes or duplicates string-table providers")
            covered.add(low)
            rel, raw, entry = outputs[low]
            required[cid].add(entry["plugin"]["candidate"])
            if entry["origin"] == "loose":
                string_providers[low] = [dict(provider) for provider in entry["providers"]]
                required[cid].update(provider["mod"] for provider in entry["providers"])
            else:
                reader.string_bindings.append({
                    "path": rel, "winner": cid, "origin": "packed",
                    "container": {"mod": source_id, "path": entry["container"]["path"], "bytes": entry["container"]["bytes"],
                                  "sha256": entry["container"]["sha256"]},
                    "member": dict(entry["member"]),
                    "plugin": {"mod": entry["plugin"]["candidate"], "name": entry["plugin"]["name"], "sha256": entry["plugin"]["sha256"]},
                    "output": {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}})
        archives.append((arc, {n: outputs[n.casefold()][1] for n in names}, source_id))
    if covered != set(outputs):
        fail(api, "SOURCE", "string-table archives do not cover the complete queued overlay")


FONT_KEYS = ("font_selection", "font_source_coverage", "font_target_coverage")
FONT_PINS = ("font_selection_sha256", "font_coverage_sha256")


def font_target_derivation(api, reader, root, manifest, producer, collected, loose, options, inline):
    """The accepted target text of every queued row and the merged values of every written loose table, derived from the ADMITTED output bytes
    only (the checked loose tables, the string-table or inline-plugin overlay members already verified as the exact permitted rebuild) and the
    queue rows of producer.collect. Rows map to outputs by the deterministic (file, key) identity the producer queued them under."""
    rows, files, binary = collected[0], collected[1], collected[5]
    by_key = {(row["file"].casefold(), row["key"]): row["id"] for row in rows}
    if len(by_key) != len(rows):
        fail(api, "FONT_TARGET", "queued rows do not have unique file/key identities")
    texts, values = {}, []

    def put(path, key, text):
        identifier = by_key.get((path.casefold(), key))
        if identifier is None or identifier in texts:
            fail(api, "FONT_TARGET", "an output text has no unique queued row")
        texts[identifier] = text
    tables = {rel.casefold(): producer.decode_table(api, raw, rel) for rel, raw in loose.items()}
    if set(tables) != {entry["path"].casefold() for entry in files if entry["state"] == "QUEUED"}:
        fail(api, "FONT_TARGET", "the admitted loose tables are not exactly the queued tables")
    for entry in files:  # producer order: queue file order, only the tables the build wrote
        table = tables.get(entry["path"].casefold())
        if table is None:
            continue
        values.extend(value for _, value in table)
        for key, value in table:
            if (entry["path"].casefold(), key) in by_key:
                put(entry["path"], key, value)
    mode = producer.localization_mode(options)
    codec = api.toolkit_sibling("localization_inline") if mode == "inline" else api.toolkit_sibling("localization_binary") if mode == "binary" else None
    errors = (KeyError, ValueError, UnicodeError) + ((codec.CodecError,) if codec is not None else ())
    try:
        if mode == "inline":
            encoding = options["string_source_encoding"]
            for item in manifest["inline_files"]:
                plugin = binary["plugins"][item["path"].casefold()]
                result = codec.inspect_overlay(plugin["raw"], reader.read(Path(root).joinpath(*relative(api, item["path"]))), encoding)
                for field, new_text in result["changed"]:
                    old_segments, _ = codec.split_lines(field.text)
                    new_segments, _ = codec.split_lines(new_text)
                    for number, (_, after) in enumerate(zip(old_segments, new_segments)):
                        key = codec.row_key(field, number)
                        if key in plugin["queued"]:
                            put(item["path"], key, after)
        elif mode == "binary":
            for item in manifest["binary_files"]:
                table = binary["tables"][item["path"].casefold()]
                built = codec.parse_table(reader.read(Path(root).joinpath(*relative(api, item["path"]))), table["kind"])
                for sid in table["queued"]:
                    put(item["path"], "%08X" % sid, built.text(sid).decode("utf-8"))
    except errors as exc:
        fail(api, "FONT_TARGET", "an admitted output does not yield its queued target texts: " + getattr(exc, "code", type(exc).__name__))
    return texts, values


def font_inputs(api, reader, root, manifest, context, inputs, producer, rules, options, loose):
    """The optional static font coverage of a localization artifact, called after the loose, string-table and inline-plugin outputs were verified
    as the exact permitted rebuild. Admission re-derives EVERYTHING it records and compares exactly, trusting no recorded summary, count or
    digest: the frozen observation (selection bytes, config and library winners by receipt priority, their bytes and parse), the SOURCE coverage
    result (from the actual producer.collect queue rows) and the TARGET coverage result (from the same rows' target texts and the merged values
    of the written loose tables, taken from the admitted output bytes), through the producer's own corpus code. The coverage stays advisory
    code-table membership: it never supplies review, rights, a font permission or any acceptance. A manifest without font keys and pins is
    untouched."""
    present = [key for key in FONT_KEYS if key in manifest]
    pinned = [key for key in FONT_PINS if key in inputs]
    if not present and not pinned:
        return
    font = api.toolkit_sibling("font_coverage")
    mode = producer.localization_mode(options)
    inline = mode == "inline"
    try:
        block = font.check_manifest(manifest, True)
        selection = block.get("selection")
        pin = block.get("producer")
        if (not isinstance(selection, dict) or not isinstance(pin, dict) or selection.get("name") != font.SELECTION_FILE or
                set(pinned) != set(FONT_PINS)):
            fail(api, "FONT", "the font blocks and producer pins are not the complete expected shape")
        module_sha = hashlib.sha256(reader.read(font.__file__)).hexdigest()
        if (inputs.get("font_coverage_sha256") != module_sha or pin.get("sha256") != module_sha or
                inputs.get("font_selection_sha256") != selection.get("sha256")):
            fail(api, "PRODUCER", "font inspector or selection bytes changed; regenerate before admission")
        raw = reader.bound(root, {"name": selection["name"], "bytes": selection["bytes"], "sha256": selection["sha256"]})
        loaded = {"path": Path(root) / font.SELECTION_FILE, "raw": raw, "sha256": hashlib.sha256(raw).hexdigest(),
                  "selection": font.parse_selection(api, raw, Path(root) / font.SELECTION_FILE)}
        frozen_options = manifest.get("options")
        packed_enabled = isinstance(frozen_options, dict) and frozen_options.get("packed_interface") == producer.PACKED_MODEL_ID
        packed = producer.font_packed_resolver(api, context, loaded, frozen_options) if packed_enabled else None
        state = font.inspect(api, context, loaded, packed)
        if state["block"] != block:
            fail(api, "FONT_SOURCE", "the frozen font selection observation differs from the receipt-bound installed sources")
        collected = producer.collect(api, context, rules, options)
        texts, values = font_target_derivation(api, reader, root, manifest, producer, collected, loose, options, inline)
        source = font.evaluate(state, producer.font_source_corpus(api, collected[0], inline))
        target = font.evaluate(state, producer.font_target_corpus(api, collected[0], options, inline, texts, values))
        if manifest["font_source_coverage"] != source or manifest["font_target_coverage"] != target:
            fail(api, "FONT_COVERAGE", "a recorded font coverage result differs from its re-derivation from the receipt-bound sources and the admitted outputs")
    except font.FontError as exc:
        fail(api, "FONT_" + exc.code, str(exc))
    def recheck_fonts():  # repeated before publication: observation and queue rows must still be the frozen ones; the outputs are rechecked as bytes
        try:
            later = font.inspect(api, context, loaded, None if packed is None else lambda fresh: packed(fresh=True))
        except font.FontError as exc:
            fail(api, "FONT_" + exc.code, str(exc))
        if later["block"] != state["block"]:
            fail(api, "SOURCE_CHANGED", "font config or library observations changed before publication")
        if packed_enabled:
            context.pop("_packed_interface_view", None)
        again = producer.collect(api, context, rules, options)
        if again[0] != collected[0] or again[1] != collected[1] or (
                packed_enabled and again[3] != collected[3]):
            fail(api, "SOURCE_CHANGED", "the queue rows behind the font coverage changed before publication")
    reader.external_rechecks.append(recheck_fonts)
    reader.font_blocks = True


def package_inputs(api, reader, root, manifest, context, base):
    if manifest.get("schema") in ("modops.native-generation-artifact.v1", api.toolkit_sibling("generation_host").PACKAGE):
        result = api.toolkit_sibling("native_admission").package_inputs(api, reader, root, manifest, context, base)
        reader.package_members = {cid: sorted(names) for cid, names in reader.native_member_inventory.items()}
        return result
    if manifest.get("status") != "BUILT_UNVERIFIED" or any(manifest.get(k) is not False for k in ("activated", "runtime_ready", "accepted")):
        fail(api, "STATE", "requires a completed, unactivated and unaccepted generated artifact")
    inputs, package = manifest.get("inputs"), manifest.get("package")
    if not isinstance(inputs, dict) or inputs.get("receipt_sha256") != context["receipt_sha256"] or not isinstance(package, dict):
        fail(api, "SOURCE", "artifact does not bind the producing receipt or has no package")
    if package.get("qualification") != "unreviewed" or package.get("authorizes_install") is not False:
        fail(api, "STATE", "generated package must remain unreviewed, without installation authority")
    cat_bytes = reader.bound(root, package["catalogue"])
    catalogue, cat_binding = api.plan_input(root / package["catalogue"]["name"], "generated catalogue", data=cat_bytes)
    cat_meta, candidates = api.plan_candidates(catalogue)
    if cat_meta["qualification"] != "unreviewed":
        fail(api, "STATE", "the producing package catalogue must not already claim approval")
    mods = {v["id"]: v for v in context["verified"]}
    receipt_mods = {v["id"]: v for v in context["receipt"]["mods"]}
    if set(mods) != set(receipt_mods) or not set(mods) <= set(base):
        fail(api, "SOURCE", "producing receipt and current provider set differ")
    for cid in mods:
        if base[cid]["version"] != receipt_mods[cid]["version"] or base[cid]["source"]["sha256"] != receipt_mods[cid]["archive"]["sha256"]:
            fail(api, "SOURCE", "source version/archive identity changed, including a same-version rebuild")
    archives, required, loose_decisions, string_providers = [], {}, [], {}
    schema = manifest.get("schema")
    if schema in (LOCAL_V1, LOCAL_V2, LOCAL_V3, LOCAL_V4):
        v2 = schema == LOCAL_V2
        v3 = schema == LOCAL_V3
        v4 = schema == LOCAL_V4
        producer = api.toolkit_sibling("trial_localization")
        if (inputs.get("modops_sha256") != context["doc"]["auditor"]["sha256"] or
                inputs.get("builder_sha256") != hashlib.sha256(reader.read(producer.__file__)).hexdigest() or
                inputs.get("artifact_guard_sha256") != hashlib.sha256(reader.read(api.toolkit_sibling("semantic_patch").__file__)).hexdigest()):
            fail(api, "PRODUCER", "localization producer/guard/toolkit bytes changed; regenerate before admission")
        options = manifest.get("options")
        if v4:  # the producer's shared validator admits exactly {packed_interface: PACKED_MODEL_ID} for this mode
            try:
                mode = producer.localization_mode(options)
            except ValueError:
                fail(api, "SOURCE", "v4 options must be exactly the packed-interface model option")
            if mode != "loose-packed":
                fail(api, "SOURCE", "v4 options must be exactly the packed-interface model option")
        packed_interface = (v2 or v3 or v4) and isinstance(options, dict) and options.get("packed_interface") == producer.PACKED_MODEL_ID
        codec = api.toolkit_sibling("localization_binary") if v2 or packed_interface else None
        if (v2 or packed_interface) and inputs.get("codec_sha256") != hashlib.sha256(reader.read(codec.__file__)).hexdigest():
            fail(api, "PRODUCER", "string-table codec bytes changed; regenerate before admission")
        if packed_interface or (v2 and isinstance(options, dict) and options.get("packed_precedence") == producer.PACKED_MODEL_ID):
            if "container_layer_sha256" not in inputs:
                fail(api, "PRODUCER", "archive precedence module digest missing; regenerate the artifact")
            container_layer = api.toolkit_sibling("container_layer")
            if inputs.get("container_layer_sha256") != hashlib.sha256(reader.read(container_layer.__file__)).hexdigest():
                fail(api, "PRODUCER", "archive precedence module bytes changed; regenerate before admission")
        elif "container_layer_sha256" in inputs or (v3 and "codec_sha256" in inputs):
            fail(api, "PRODUCER", "archive precedence digests require --packed-precedence or --packed-interface; "
                 "v3 codec_sha256 and container_layer_sha256 require --packed-interface")
        inline_codec = api.toolkit_sibling("localization_inline") if v3 else None
        inline_intent = api.toolkit_sibling("localization_inline_intent") if v3 else None
        if v3 and (inputs.get("inline_codec_sha256") != hashlib.sha256(reader.read(inline_codec.__file__)).hexdigest() or
                   inputs.get("inline_intent_sha256") != hashlib.sha256(reader.read(inline_intent.__file__)).hexdigest()):
            fail(api, "PRODUCER", "inline-plugin codec or intent bytes changed; regenerate before admission")
        if v3 and inputs.get("active_plugin_order") != context["active"]:
            fail(api, "SOURCE", "the actual plugin load order differs from the one the inline-plugin overlays were derived under")
        if schema == LOCAL_V1 and any(key in manifest for key in ("options", "binary_sources", "binary_files", "binary_gaps", "binary_containers",
                                                                  "inline_sources", "inline_files", "inline_gaps")):
            fail(api, "SCHEMA", "a v1 localization artifact cannot carry string-table or inline-plugin fields")
        if v2 and any(key in manifest for key in ("inline_sources", "inline_files", "inline_gaps")):
            fail(api, "SCHEMA", "a v2 localization artifact cannot carry inline-plugin fields")
        if v3 and any(key in manifest for key in ("binary_sources", "binary_files", "binary_gaps", "binary_containers")):
            fail(api, "SCHEMA", "a v3 localization artifact cannot carry string-table fields")
        if v4 and (any(key in manifest for key in ("binary_sources", "binary_files", "binary_gaps", "binary_containers",
                                                  "inline_sources", "inline_files", "inline_gaps")) or
                   any(key in inputs for key in ("inline_codec_sha256", "inline_intent_sha256", "active_plugin_order"))):
            fail(api, "SCHEMA", "a v4 localization artifact cannot carry string-table or inline-plugin fields")
        rules_raw = reader.bound(root, manifest["translation_rules"])
        if hashlib.sha256(rules_raw).hexdigest() != inputs.get("rules_sha256"):
            fail(api, "SOURCE", "frozen translation rules differ from the producer binding")
        api.plan_input(root / manifest["translation_rules"]["name"], "frozen translation rules", data=rules_raw)
        rules = api.load_rules(root / manifest["translation_rules"]["name"], data=rules_raw)
        api._pv_list(manifest.get("source_files"), "localization source files", 256, lambda v, w: None, 0 if v2 or v3 else 1)
        source_files, winners, providers, table_providers = {}, {}, {}, {}
        interface = None
        if (v2 or v3 or v4) and isinstance(options, dict) and "packed_interface" in options:
            if v3:
                inline_intent.check_inline_options(api, options)
            elif v2:
                check_binary_options(api, options, codec)
            # v4 was validated with localization_mode before any codec/container inputs were used.
            interface = producer.packed_view(api, context, options)

            def packed_projection(view):
                entries, gaps, used = {}, [], 0
                for low, item in sorted(view["packed"].items()):
                    rows, entry, rights_gaps = producer.translation_source(
                        api, context, rules, item["mod"], item["path"], item["bytes"], item["sha256"], item["table"], used, item)
                    entries[low] = entry
                    gaps.extend(rights_gaps)
                    used += len(rows)
                return entries, gaps

            packed_sources, packed_rights = packed_projection(interface)
            api._pv_list(manifest.get("gaps"), "localization gaps", 20000, lambda v, w: None)
            if any(not isinstance(gap, dict) or not isinstance(gap.get("code"), str) for gap in manifest["gaps"]):
                fail(api, "SOURCE", "localization gaps are not coded observations")
            recorded = [gap for gap in manifest["gaps"] if gap["code"].startswith("INTERFACE_TRANSLATION_")]
            expected_gaps = [gap for gap in interface["gaps"] if gap["code"].startswith("INTERFACE_TRANSLATION_")]
            recorded_rights = [gap for gap in manifest["gaps"] if gap["code"] == "TRANSLATION_RIGHTS_UNRESOLVED" and
                               isinstance(gap.get("path"), str) and gap["path"].casefold() in packed_sources]
            if recorded != expected_gaps or recorded_rights != packed_rights:
                fail(api, "SOURCE", "packed interface gaps differ from the receipt-bound model and extraction")

            def recheck_interface():
                later = producer.packed_view(api, context, options, fresh=True)
                later_sources, later_rights = packed_projection(later)
                admitted = {low: entry for low, entry in source_files.items() if "packed" in entry}
                withheld = {low for low, entry in source_files.items() if entry["state"] == "PACKED_PRECEDENCE_UNRESOLVED"}
                shadowed = {low: entry["shadowed_packed"] for low, entry in source_files.items() if "shadowed_packed" in entry}
                if (later != interface or later_sources != admitted or later_rights != recorded_rights or
                        later["withheld"] != withheld or later["shadowed"] != shadowed):
                    fail(api, "SOURCE_CHANGED", "packed interface sources, withheld loose keys, shadowed providers or gaps changed before publication")
            reader.external_rechecks.append(recheck_interface)
        by_folder = {v["folder"]: v for v in mods.values()}
        priority = context["doc"].get("profile", {}).get("enabled")
        if priority != context["receipt"]["modlist_priority"] or set(priority) != set(by_folder):
            fail(api, "SOURCE", "current profile priority differs from the complete receipt provider set")
        for folder in priority:
            for rel in by_folder[folder]["inventory"]:
                if api.is_translation_file(rel.casefold()):
                    winners.setdefault(rel.casefold(), by_folder[folder]["id"])
                    providers.setdefault(rel.casefold(), set()).add(by_folder[folder]["id"])
                    size, digest = by_folder[folder]["inventory"][rel]
                    table_providers.setdefault(rel.casefold(), []).append({"mod": by_folder[folder]["id"], "bytes": size, "sha256": digest})
        if interface is not None:
            for low, item in interface["packed"].items():
                winners[low] = item["mod"]["id"]
        parents = {str(p).casefold() for name in winners for p in PurePosixPath(name).parents if str(p) != "."}
        if any(any(n.casefold() in winners for n in v["dirs"]) or any(n.casefold() in parents for n in v["inventory"]) for v in mods.values()):
            fail(api, "SOURCE", "translation table/parent file-folder priority is ambiguous")
        for entry in manifest["source_files"]:
            rel = entry["path"]
            relative(api, rel)
            mod = mods.get(entry["candidate"])
            low = rel.casefold()
            packed = None if interface is None else interface["packed"].get(low)
            if (mod is None or winners.get(low) != entry["candidate"] or low in source_files or entry["mod"] != mod["folder"]):
                fail(api, "SOURCE", "source translation inventory/provider changed")
            if interface is not None:
                withheld = low in interface["withheld"]
                if (("packed" in entry) != (packed is not None) or ("precedence" in entry) != (packed is not None) or
                        (entry.get("state") == "PACKED_PRECEDENCE_UNRESOLVED") != withheld or
                        (withheld and entry.get("queued") != 0) or
                        ("shadowed_packed" in entry) != (low in interface["shadowed"]) or
                        entry.get("shadowed_packed") != interface["shadowed"].get(low)):
                    fail(api, "SOURCE", "translation source packed/loose decision differs from the re-derived model")
                if withheld and any(gap["code"] == "TRANSLATION_RIGHTS_UNRESOLVED" and isinstance(gap.get("path"), str) and
                                    gap["path"].casefold() == low for gap in manifest["gaps"]):
                    fail(api, "SOURCE", "a withheld translation file cannot carry a translation-rights gap")
            if packed is None:
                if mod["inventory"].get(rel) != [entry["bytes"], entry["sha256"]]:
                    fail(api, "SOURCE", "source translation inventory/provider changed")
            else:
                container = packed["packed"]["container"]
                if (entry != packed_sources[low] or
                        mod["inventory"].get(container["path"]) != [container["bytes"], container["sha256"]]):
                    fail(api, "SOURCE", "packed translation container/member bytes or precedence differ from the re-derived extraction")
            source_files[low] = entry
        if set(source_files) != set(winners):
            fail(api, "SOURCE", "translation source inventory is not the complete winning loose-table set")
        if interface is not None and (any(entry["bytes"] > producer.FILE_LIMIT for entry in source_files.values()) or
                                      sum(entry["bytes"] for entry in source_files.values()) > producer.LIMIT):
            fail(api, "SOURCE", "loose and packed translation sources exceed the shared file/total byte limits")
        api._pv_list(manifest.get("files"), "localization output files", 256, lambda v, w: None, 0 if v2 or v3 else 1)
        loose, owners = {}, {}
        for entry in manifest["files"]:
            rel = entry["path"]
            low = rel.casefold()
            src = source_files.get(low)
            if not api.is_translation_file(low) or src is None or low in owners:
                fail(api, "SOURCE", "overlay has a foreign or duplicate table")
            if interface is not None and low in interface["withheld"]:
                fail(api, "SOURCE", "a withheld translation source cannot have an output")
            loose[rel] = reader.bound(root, {"name": rel, "bytes": entry["bytes"], "sha256": entry["sha256"]}, member=True)
            rights = base[src["candidate"]]["rights"]
            if rights["modify"] != "allowed" or rights["translate"] != "allowed" or not rights["evidence"]:
                fail(api, "RIGHTS", "upstream modification/translation rights cannot be supplied by generated-package review", "NEEDS_HUMAN")
            original = (interface["packed"][low]["raw"] if interface is not None and low in interface["packed"] else
                        reader.read(mods[src["candidate"]]["path"].joinpath(*relative(api, src["path"])), 1 << 20))
            if len(original) != src["bytes"] or hashlib.sha256(original).hexdigest() != src["sha256"]:
                fail(api, "SOURCE", "winning source translation bytes changed")
            before = producer.decode_table(api, original, rel)
            after = producer.decode_table(api, loose[rel], rel)
            if [k for k, _ in before] != [k for k, _ in after]:
                fail(api, "TRANSLATION", "overlay changed translation keys or their ordering")
            changes = {}
            for (key, value), (_, translated) in zip(before, after):
                if api.is_untranslatable(value, rules) or not api.validate_translation(value, value, rules):
                    if translated != value:
                        fail(api, "TRANSLATION", "overlay changed an unqueued source value")
                else:
                    if api.validate_translation(value, translated, rules):
                        fail(api, "TRANSLATION", "overlay no longer satisfies frozen deterministic translation rules")
                    changes[key] = translated
            if not changes or len(changes) != src["queued"] or src["state"] != "QUEUED" or api.merge_translation_keys(original, changes) != loose[rel]:
                fail(api, "TRANSLATION", "overlay bytes differ from the permitted frozen source-key merge")
            owners[low] = src["candidate"]
        api._pv_list(package.get("archives"), "localization archives", 256, lambda v, w: None, 1)
        covered, binary_arcs, inline_arcs = set(), [], []
        for arc in package["archives"]:
            if schema == LOCAL_V1 and isinstance(arc, dict) and "content" in arc:
                fail(api, "SCHEMA", "a v1 localization archive cannot carry a content type; only v2/v3 artifacts branch on it")
            if v2 and arc.get("content") == "string-tables":
                binary_arcs.append(arc)
                continue
            if v3 and arc.get("content") == "inline-plugins":
                inline_arcs.append(arc)
                continue
            if (v2 or v3 or v4) and arc.get("content") != "interface-text":
                fail(api, "SOURCE", "a v4 localization archive must name its interface-text content type" if v4 else
                     "a v2/v3 localization archive must name its content type")
            source_id, cid = arc["source_candidate"], arc["candidate"]
            if source_id not in mods or arc["source_version"] != base[source_id]["version"] or arc["source_archive_sha256"] != base[source_id]["source"]["sha256"]:
                fail(api, "SOURCE", "package source version/archive differs")
            api._pv_list(arc["members"], "archive members", 256, lambda v, w: relative(api, v), 1)
            names = arc["members"]
            if len(names) != len({n.casefold() for n in names}):
                fail(api, "SOURCE", "duplicate package members")
            if any(n not in loose or owners[n.casefold()] != source_id or n.casefold() in covered for n in names):
                fail(api, "SOURCE", "package membership mixes or duplicates source providers")
            covered.update(n.casefold() for n in names)
            required[cid] = {source_id}
            for name in names:
                low = name.casefold()
                if interface is not None and low in interface["packed"]:
                    packed = interface["packed"][low]["packed"]
                    reader.interface_bindings.append({
                        "path": name, "winner": cid, "origin": "packed",
                        "container": {key: packed["container"][key] for key in ("mod", "path", "bytes", "sha256")},
                        "member": dict(packed["member"]),
                        "output": {"bytes": len(loose[name]), "sha256": hashlib.sha256(loose[name]).hexdigest()}})
                else:
                    required[cid].update(providers[low])
            archives.append((arc, {n: loose[n] for n in names}, source_id))
        if covered != set(owners) or covered != {k for k, v in source_files.items() if v["state"] == "QUEUED"}:
            fail(api, "SOURCE", "package archives do not cover the complete queued overlay")
        if v2:
            binary_inputs(api, reader, root, manifest, context, base, mods, rules, producer, codec, binary_arcs, archives, required,
                          string_providers)
        if v3:
            inline_intent.inline_inputs(api, reader, root, manifest, context, base, mods, rules, producer, inline_arcs, archives, required,
                                        loose_decisions)
        font_inputs(api, reader, root, manifest, context, inputs, producer, rules, options if v2 or v3 or v4 else None, loose)
    elif schema == "modops.semantic-override-artifact.v1":
        producer = api.toolkit_sibling("semantic_patch")
        continuation = api.toolkit_sibling("admission_continuation")
        if (inputs.get("modops_source_sha256") != context["doc"]["auditor"]["sha256"] or
                inputs.get("builder_source_sha256") != hashlib.sha256(reader.read(producer.__file__)).hexdigest() or
                inputs.get("active_trial_order") != context["active"]):
            fail(api, "PRODUCER", "semantic producer/toolkit/order changed; regenerate before admission")
        # The effective view of the source trial: a name held by exactly one byte-proven inline-plugin pair of the checked source
        # admission is seen once, as its overlay; the raw pair evidence must be exactly what the artifact recorded.
        by_plugin, used_pairs = continuation.effective_view(api, context)
        pair_rows = continuation.pair_rows(used_pairs)
        if (inputs.get("effective_inline_pairs") or []) != pair_rows:
            fail(api, "SOURCE", "the artifact's effective inline-plugin pairs differ from the byte-proven pairs of the source trial; regenerate before admission")
        if pair_rows:
            if (inputs.get("effective_view_sha256") != hashlib.sha256(reader.read(continuation.__file__)).hexdigest() or
                    inputs.get("effective_intent_sha256") != context["intent"]["sha256"]):
                fail(api, "PRODUCER", "the effective-view helper or the source admission changed; regenerate before admission")
        elif "effective_view_sha256" in inputs or "effective_intent_sha256" in inputs:
            fail(api, "SCHEMA", "effective-view bindings without any effective pair")
        api._pv_list(inputs.get("plugins"), "semantic source plugins", 5000, lambda v, w: None, 1)
        seen = set()
        for entry in inputs["plugins"]:
            key = api.name_key(entry["name"])
            matches = by_plugin.get(key, [])
            if key in seen or len(matches) != 1 or matches[0][0]["inventory"].get(matches[0][1]["name"]) != [entry["bytes"], entry["sha256"]]:
                fail(api, "SOURCE", "semantic source plugin bytes/provider differ")
            seen.add(key)
        if seen != {api.name_key(n) for n in context["active"]}:
            fail(api, "SOURCE", "semantic source set is incomplete")
        fields = manifest["details"]["fields"]
        api._pv_list(fields, "semantic field provenance", 5000, lambda v, w: None, 1)
        winners = {api.name_key(f["winner"]) for f in fields}
        providers = {by_plugin[n][0][0]["id"] for n in winners if len(by_plugin.get(n, [])) == 1}
        if len(winners) != 1 or not winners <= seen or len(providers) != 1 or len(candidates) != 1:
            fail(api, "SOURCE", "semantic package needs one exact winning provider and one candidate")
        cid, source_id = next(iter(candidates)), next(iter(providers))
        output = manifest["output"]
        if not output["name"].lower().endswith(".esp"):
            fail(api, "SCOPE", "semantic package output is not an ESP")
        raw = reader.bound(root, output)
        required[cid] = {source_id}
        for name in {f["donor"] for f in fields} | {f["winner"] for f in fields}:
            key = api.name_key(name)
            matches = by_plugin.get(key, [])
            if key not in seen or len(matches) != 1:
                fail(api, "SOURCE", "semantic donor/winner is not a uniquely bound active source")
            holder = matches[0][0]["id"]
            # an effective overlay stands for its upstream plugin, and the new package is derived from the overlay's bytes: modification
            # rights must be allowed, with evidence, for the original source candidate AND the actual overlay holder (one check when
            # they are the same candidate); both stay exact dependencies of the new package. No right is inferred for either.
            origin = used_pairs[key]["source"]["mod"] if key in used_pairs else holder
            for role in dict.fromkeys((origin, holder)):
                rights = base[role]["rights"]
                if rights["modify"] != "allowed" or not rights["evidence"]:
                    fail(api, "RIGHTS", "semantic source modification rights remain unresolved" +
                         (" for the effective overlay" if role != origin else ""), "NEEDS_HUMAN")
            required[cid].update((holder, origin))
        for name in manifest["details"]["masters"]:
            key = api.name_key(name)
            matches = by_plugin.get(key, [])
            if len(matches) != 1:
                fail(api, "SOURCE", "a generated plugin master has no unique receipt provider")
            required[cid].add(matches[0][0]["id"])
            if key in used_pairs:
                required[cid].add(used_pairs[key]["source"]["mod"])
        archives = [(package["archive"] | {"candidate": cid}, {output["name"]: raw}, source_id)]
    else:
        fail(api, "SCHEMA", "unsupported generated artifact schema")
    seen_ids, descriptions = set(), []
    for arc, members, source_id in archives:
        cid = arc["candidate"]
        if cid in seen_ids or cid not in candidates:
            fail(api, "IDENTITY", "duplicate or foreign package candidate")
        seen_ids.add(cid)
        original = candidates[cid]
        src = original["source"]
        if (src.get("community") != "generated" or src.get("retrieval") != {"route": "manual"} or
                src["file_name"] != arc["name"] or src["sha256"] != arc["sha256"] or
                src["page_url"] != base[source_id]["source"]["page_url"]):
            fail(api, "IDENTITY", "generated candidate source is not its exact private archive/provider")
        payload = reader.bound(root, {k: arc[k] for k in ("name", "bytes", "sha256")})
        verify_zip(api, payload, members)
        if schema in (LOCAL_V1, LOCAL_V2, LOCAL_V3, LOCAL_V4) and not (schema == LOCAL_V3 and arc.get("content") == "inline-plugins"):
            for name, raw in sorted(members.items()):
                generated_provider = {"mod": cid, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                if schema == LOCAL_V2 and arc.get("content") == "string-tables":
                    if name.casefold() in string_providers:  # loose-origin tables overlap their loose providers; packed ones do not
                        loose_decisions.append({"path": name, "winner": cid, "kind": "string-table",
                                                "providers": [generated_provider] + string_providers[name.casefold()]})
                elif schema in (LOCAL_V2, LOCAL_V3, LOCAL_V4) and interface is not None and name.casefold() in interface["packed"]:
                    continue  # packed-origin interface output has a binding, not a loose overlap or implied loose review scope
                else:
                    decision = {"path": name, "winner": cid, "providers": [generated_provider] + table_providers[name.casefold()]}
                    if schema in (LOCAL_V2, LOCAL_V3):
                        decision["kind"] = "interface-text"
                    loose_decisions.append(decision)
        descriptions.append({"candidate": cid, "source_candidate": source_id, "name": arc["name"], "bytes": len(payload),
                             "sha256": arc["sha256"], "required_sources": [{"id": i, "version": base[i]["version"],
                             "archive_sha256": base[i]["source"]["sha256"]} for i in sorted(required[cid])]})
    if seen_ids != set(candidates):
        fail(api, "IDENTITY", "catalogue and package candidate sets differ")
    reader.package_members = {arc["candidate"]: sorted(members) for arc, members, _ in archives}
    return catalogue, cat_binding, candidates, descriptions, required, loose_decisions


def run(api, args):
    if not hasattr(args, "semantic_guard"):
        destinations(api, args)
    api._pv_str(args.namespace, "admission namespace", re.compile(r"[a-z0-9][a-z0-9_-]{0,39}"), 40)
    reader = Reader(api, args)
    review, review_binding = reader.document(args.review)
    if review_binding["sha256"] != args.admission_review_sha256:
        fail(api, "REVIEW_CHANGED", "review changed after destination admission")
    rows = evidence_rows(api, review)
    api._pv_obj(review, "artifact review", ("schema", "id", "reviewer", "reviewed_on", "scope", "artifact_sha256",
                "generated_catalogue_sha256", "source_catalogue_sha256", "source_receipt_sha256", "request_sha256",
                "selected_ids", "evidence", "combined_evidence", "candidates"),
                ("loose_paths", "loose_evidence", "native_format_scope", "native_format_evidence"))
    api._pv_enum(review["schema"], "review.schema", (REVIEW,))
    api._pv_enum(review["scope"], "review.scope", ("separate-new-game-catalogue-declarations", "separate-new-game-catalogue-and-loose-intent",
                                                "separate-new-game-native-catalogue-and-loose-intent", STRING_SCOPE, INLINE_SCOPE))
    api._pv_id(review["id"], "review.id")
    api._pv_str(review["reviewer"], "review.reviewer", limit=256)
    api._pv_date(review["reviewed_on"], "review.reviewed_on")
    evidence = set()
    for row in rows:
        path = Path(args.review).absolute().parent.joinpath(*relative(api, row["file"]))
        raw = reader.read(path, 1 << 20)
        if not raw or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            fail(api, "EVIDENCE", "review evidence is empty or its exact bytes changed")
        evidence.add("sha256:" + row["sha256"])
    def refs(values, where):
        api._pv_evidence(values, where, True)
        if any(value not in evidence for value in values):
            fail(api, "EVIDENCE", where + " must name only verified sha256:<digest> evidence references")
    refs(review["combined_evidence"], "combined review evidence")
    original, base_binding = reader.document(args.candidates)
    base_meta, base = api.plan_candidates(original)
    if base_meta["qualification"] != "owner-reviewed":
        fail(api, "BASE_REVIEW", "unreviewed/synthetic base catalogues cannot be promoted through artifact admission", "NEEDS_HUMAN")
    template, request_binding = reader.document(args.request)
    api.plan_request(template)
    context = audit(api, args)
    receipt, receipt_binding = reader.document(args.receipt)
    if (receipt_binding["sha256"] != context["receipt_sha256"] or receipt["inputs"]["request"]["sha256"] != request_binding["sha256"] or
            receipt["inputs"]["candidates"]["sha256"] != base_binding["sha256"]):
        fail(api, "SOURCE", "use the exact producing receipt and original planner request")
    if hashlib.sha256(reader.read(api.__file__)).hexdigest() != context["doc"]["auditor"]["sha256"]:
        fail(api, "PRODUCER", "toolkit source changed during source audit")
    root = Path(args.artifact_root).absolute()
    manifest, artifact_binding = reader.document(root / "manifest.json")
    if artifact_binding["sha256"] != args.admission_manifest_sha256:
        fail(api, "MANIFEST_CHANGED", "artifact manifest changed after destination guarding")
    native_artifact = manifest.get("schema") in ("modops.native-generation-artifact.v1", api.toolkit_sibling("generation_host").PACKAGE)
    if native_artifact:
        if review.get("native_format_scope") != api.toolkit_sibling("native_admission").FORMAT_SCOPE:
            fail(api, "NATIVE_FORMAT_REVIEW", "native output requires an explicit separate candidate-format review declaration", "NEEDS_HUMAN")
        refs(review.get("native_format_evidence"), "native candidate-format review evidence")
        if review["scope"] not in ("separate-new-game-catalogue-declarations", api.toolkit_sibling("native_intent").REVIEW_SCOPE):
            fail(api, "NATIVE_INTENT_SCOPE", "native behavior-file intent is not a translation-table waiver", "NEEDS_HUMAN")
    elif ("native_format_scope" in review or "native_format_evidence" in review
          or review["scope"] == "separate-new-game-native-catalogue-and-loose-intent"):
        fail(api, "REVIEW_SCOPE", "native-format evidence cannot be attached to another artifact kind")
    string_artifact = manifest.get("schema") == LOCAL_V2
    if (review["scope"] == STRING_SCOPE and not string_artifact) or (
            string_artifact and review["scope"] == "separate-new-game-catalogue-and-loose-intent"):
        fail(api, "REVIEW_SCOPE", "the string-table scope belongs only to v2 string-table artifacts, and those need it for loose-overlap intent")
    inline_artifact = manifest.get("schema") == LOCAL_V3
    if not (isinstance(manifest.get("options"), dict) and manifest["options"].get("packed_interface") == "skyrim-se-archive-precedence.v1"):
        if (review["scope"] == INLINE_SCOPE) != inline_artifact:
            fail(api, "REVIEW_SCOPE", "the inline-plugin scope belongs only to v3 inline-plugin artifacts, and those need it for their same-name plugin and loose-overlap intent")
    elif (review["scope"] == INLINE_SCOPE and not inline_artifact) or (inline_artifact and review["scope"] not in (
            INLINE_SCOPE, "separate-new-game-catalogue-declarations")):
        fail(api, "REVIEW_SCOPE", "the inline-plugin scope belongs only to v3 inline-plugin artifacts; v3 packed-interface artifacts require that scope or catalogue-only review")
    generated, cat_binding, addons, archives, required, loose_decisions = package_inputs(api, reader, root, manifest, context, base)
    if inline_artifact and review["scope"] == "separate-new-game-catalogue-declarations" and (
            manifest.get("inline_files") != [] or loose_decisions or not reader.interface_bindings):
        fail(api, "REVIEW_SCOPE", "catalogue-only v3 admission requires only packed-origin interface outputs, no inline files or loose-overlap decisions")
    # Defensive invariant: every nonempty v4 package member yields either a loose decision or a packed interface binding.
    if (manifest.get("schema") == LOCAL_V4 and review["scope"] == "separate-new-game-catalogue-declarations" and
            not loose_decisions and not reader.interface_bindings):
        fail(api, "REVIEW_SCOPE", "catalogue-only v4 admission without loose decisions requires packed interface bindings")
    loose_policy = {}
    if review["scope"] == "separate-new-game-catalogue-and-loose-intent":
        api._pv_list(review.get("loose_paths"), "review.loose_paths", 256, lambda v, w: relative(api, v), 1)
        refs(review.get("loose_evidence"), "review.loose_evidence")
        if not loose_decisions or set(review["loose_paths"]) != {entry["path"] for entry in loose_decisions}:
            fail(api, "REVIEW_SCOPE", "loose intent must explicitly name the exact complete generated table set")
        loose_policy = {"schema": "modops.generated-loose-intent.v1", "review_sha256": review_binding["sha256"],
                        "entries": loose_decisions, "runtime_ready": False, "accepted": False}
    elif review["scope"] == "separate-new-game-native-catalogue-and-loose-intent":
        native_intent = api.toolkit_sibling("native_intent")
        api._pv_list(review.get("loose_paths"), "native review.loose_paths", native_intent.MAX_MEMBERS, lambda value, where: relative(api, value), 1)
        refs(review.get("loose_evidence"), "native loose-file review evidence")
        if (not native_artifact or not loose_decisions or len(review["loose_paths"]) != len(loose_decisions)
                or set(review["loose_paths"]) != {entry["path"] for entry in loose_decisions}):
            fail(api, "REVIEW_SCOPE", "native intent must name the exact complete differing native member set, without duplicates")
        loose_policy = {"schema": native_intent.SCHEMA, "review_sha256": review_binding["sha256"], "entries": loose_decisions,
                        "native_members": reader.native_member_inventory, "source_manifest_sha256": artifact_binding["sha256"],
                        "runtime_ready": False, "accepted": False}
    elif review["scope"] == STRING_SCOPE:
        api._pv_list(review.get("loose_paths"), "string-table review.loose_paths", 256, lambda value, where: relative(api, value), 1)
        refs(review.get("loose_evidence"), "string-table loose-file review evidence")
        if (not loose_decisions or len(review["loose_paths"]) != len(loose_decisions) or
                set(review["loose_paths"]) != {entry["path"] for entry in loose_decisions}):
            fail(api, "REVIEW_SCOPE", "string-table intent must explicitly name the exact complete differing generated member set")
        loose_policy = {"schema": STRING_POLICY, "review_sha256": review_binding["sha256"], "entries": loose_decisions,
                        "string_tables": reader.string_bindings, "source_manifest_sha256": artifact_binding["sha256"],
                        **({"interface_bindings": reader.interface_bindings} if reader.interface_bindings else {}),
                        "runtime_ready": False, "accepted": False}
    elif review["scope"] == INLINE_SCOPE:
        api._pv_list(review.get("loose_paths"), "inline-plugin review.loose_paths", 512, lambda value, where: relative(api, value), 1)
        refs(review.get("loose_evidence"), "inline-plugin loose-file review evidence")
        if (not loose_decisions or len(review["loose_paths"]) != len(loose_decisions) or
                set(review["loose_paths"]) != {entry["path"] for entry in loose_decisions}):
            fail(api, "REVIEW_SCOPE", "inline-plugin intent must explicitly name the exact complete differing generated member set")
        loose_policy = {"schema": INLINE_POLICY, "review_sha256": review_binding["sha256"], "entries": loose_decisions,
                        "inline_plugins": reader.inline_bindings, "source_manifest_sha256": artifact_binding["sha256"],
                        **({"interface_bindings": reader.interface_bindings} if reader.interface_bindings else {}),
                        "runtime_ready": False, "accepted": False}
    elif "loose_paths" in review or "loose_evidence" in review:
        fail(api, "REVIEW_SCOPE", "catalogue-only review cannot contain an implied conflict permission")
    for field, value in (("artifact_sha256", artifact_binding["sha256"]), ("generated_catalogue_sha256", cat_binding["sha256"]),
                         ("source_catalogue_sha256", base_binding["sha256"]), ("source_receipt_sha256", context["receipt_sha256"]),
                         ("request_sha256", request_binding["sha256"])):
        api._pv_str(review[field], "review." + field, HEX)
        if review[field] != value:
            fail(api, "REVIEW_CHANGED", "review does not bind the exact " + field)
    source_ids = {v["id"] for v in context["verified"]}
    if source_ids & set(addons):
        fail(api, "IDENTITY", "generated candidate identity collides with the producing trial")
    # A source trial that already holds generated candidates passes their reviewed intent on (or the admission stops); the ordinary
    # admission over a trial without any gets None and is unchanged. The new review below approves only the new candidates.
    continuing = api.toolkit_sibling("admission_continuation").successor(
        api, reader, args, context, base, source_ids, {item["name"]: item["sha256"] for item in archives})
    selected = source_ids | set(addons)
    api._pv_list(review["selected_ids"], "review.selected_ids", 5000, api._pv_id, 1)
    if set(review["selected_ids"]) != selected:
        fail(api, "REVIEW_SCOPE", "combined review must cover exactly the producing selection plus every package candidate")
    api._pv_list(review["candidates"], "review.candidates", 256, lambda v, w: api._pv_obj(v, w, ("id", "facts")), 1)
    declarations = {v["id"]: v["facts"] for v in review["candidates"]}
    if len(declarations) != len(review["candidates"]) or set(declarations) != set(addons):
        fail(api, "REVIEW_SCOPE", "review must declare each generated candidate once, and no others")
    # Every member of an inline-plugin package is the same-name overlay of one exact bound source plugin, which already holds the
    # plugin slot: such a candidate adds none, and its declaration must say so (the planner sums declared figures; install-new-modlist and
    # the audit leave exactly the byte-proven bound overlay plugins out of the actual count, so both agree)
    inline_winners = {binding["winner"] for binding in reader.inline_bindings} if inline_artifact else set()
    reviewed = []
    for cid, candidate in sorted(addons.items()):
        facts = declarations[cid]
        api._pv_obj(facts, "review facts " + cid, FACTS)
        value = copy.deepcopy(candidate)
        for key in FACTS:
            prior = candidate[key]
            if key == "dependencies":
                if not isinstance(facts[key], list) or (isinstance(prior, list) and any(dep not in facts[key] for dep in prior)):
                    fail(api, "FACT_OVERRIDE", "known dependency obligations cannot be removed or weakened")
                for source_id in required[cid]:
                    wanted = [{"id": source_id, "version": base[source_id]["version"]}]
                    if not any(isinstance(d, dict) and d.get("kind") == "required" and d.get("any_of") == wanted for d in facts[key]):
                        fail(api, "DEPENDENCY", "review must retain exact source/order dependency " + source_id)
            elif prior not in ("unknown", "unreviewed") and not (isinstance(prior, dict) and (prior.get("status") == "unknown" or
                    key == "rights" and all(prior.get(k) == "unknown" for k in ("acquire", "modify", "translate", "redistribute")) or
                    key == "localization" and prior.get("zh_tw") == "unknown")):
                if facts[key] != prior:
                    fail(api, "FACT_OVERRIDE", "review cannot alter an already-known generated fact: " + key)
            value[key] = copy.deepcopy(facts[key])
        value["source"]["hash_trust"] = "owner-verified"
        def walk(node):
            if isinstance(node, dict):
                for key, child in node.items():
                    if key == "evidence":
                        refs(child, cid + ".evidence")
                    else:
                        walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)
        walk(facts)
        api._pv_candidate(value, "reviewed generated candidate")
        if value["rights"]["acquire"] != "allowed" or value["cost"] != "free" or any(value[k] == "unknown" for k in ("resources", "dependencies", "conflicts", "generators")) or value["ranking"] == "unreviewed":
            fail(api, "REVIEW_INCOMPLETE", "admission needs complete free-acquisition, resource, dependency, conflict, generator and ranking declarations", "NEEDS_HUMAN")
        if cid in inline_winners and (value["resources"]["full_plugins"] != 0 or value["resources"]["light_plugins"] != 0):
            fail(api, "REVIEW_RESOURCES", "an inline-plugin overlay candidate adds no plugin slot (its same-name source plugin holds it): "
                 "declare resources.full_plugins and resources.light_plugins as 0 for " + cid, "NEEDS_HUMAN")
        reviewed.append(value)
    existing = template.get("exact_selection")
    if existing is not None and set(existing) not in (source_ids, selected):
        fail(api, "REQUEST", "original exact-selection obligation disagrees with the producing selection")
    if any(p["candidate"] not in selected for p in template["pins"]) or set(template["exclude"]) & selected:
        fail(api, "REQUEST", "planner pins/exclusions contradict the admitted selection")
    derived = copy.deepcopy(template)
    # The exact selected-only catalogue cannot reintroduce these excluded ids. Keeping nonexistent ids would instead
    # make the normal planner reject EXCLUDE_UNKNOWN; selected exclusions were already refused above.
    omitted_exclusions = sorted(cid for cid in template["exclude"] if cid not in selected)
    derived["exclude"] = [cid for cid in template["exclude"] if cid in selected]
    derived["exact_selection"] = sorted(selected)
    api.plan_request(derived)
    combined = {"schema": api.NEW_PLAN_CANDIDATES, "catalogue": {"id": "admitted-" + review_binding["sha256"][:24],
                "qualification": "owner-reviewed", "reviewed_on": review["reviewed_on"],
                "evidence": ["Explicit combined review SHA256 " + review_binding["sha256"],
                             "Producing catalogue SHA256 " + base_binding["sha256"],
                             "Artifact manifest SHA256 " + artifact_binding["sha256"]] +
                            (["Source admission SHA256 " + continuing["binding"]["sha256"]] if continuing is not None else [])},
                "candidates": [copy.deepcopy(base[cid]) for cid in sorted(source_ids)] + reviewed}
    folders = []
    for candidate in combined["candidates"]:
        old = candidate["name"]
        candidate["name"] = "ModOps." + args.namespace + "." + hashlib.sha256(candidate["id"].encode("utf-8")).hexdigest()[:32]
        folders.append({"id": candidate["id"], "before": old, "after": candidate["name"]})
    api.plan_candidates(combined)
    outputs = {"catalogue.json": api.plan_json_bytes(combined), "request.json": api.plan_json_bytes(derived)}
    for name, raw in outputs.items():
        api.plan_input(name, "admission output", data=raw)
    result = {"schema": SCHEMA, "status": "ADMITTED" if args.execute else "PLANNED", "scope": "separate-new-game-trial",
              "inputs": {"receipt": receipt_binding, "candidates": base_binding, "request": request_binding,
                         "review": review_binding, "artifact": artifact_binding, "generated_catalogue": cat_binding},
              "source_catalogue_metadata": copy.deepcopy(base_meta), "generated_catalogue_metadata": generated["catalogue"],
              "namespace": args.namespace, "folders": folders, "selected_ids": sorted(selected),
              "excluded_ids_omitted_from_subset": omitted_exclusions,
              "reviewer": review["reviewer"], "reviewed_on": review["reviewed_on"], "review_assertions_authenticated": False,
              "local_archive_root": str(root), "archives": archives,
              "loose_policy": loose_policy,
              "bound_files": [{"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                              for path, (raw, _) in sorted(reader.files.items(), key=lambda item: str(item[0]))],
              "files": [{"name": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in outputs.items()],
              "source_checks": {"snapshot_consistent": True, "archive_bytes_verified": True},
              "authorizes_install": False, "authorizes_live_replacement": False, "authorizes_save_migration": False,
              "activated": False, "runtime_ready": False, "accepted": False, "next_command": "plan-new-modlist",
              "gaps": ["review assertions are owner/controller declarations, not authenticated signatures",
                       "planner, acquisition, installation, generated load-order compatibility and runtime gates remain",
                       "producing artifact/trial/receipt are unchanged; only new-game trial integration is admitted"]}
    if reader.interface_bindings:
        result["interface_bindings"] = reader.interface_bindings
    packed_interface = (string_artifact or inline_artifact or manifest.get("schema") == LOCAL_V4) and manifest.get("options", {}).get("packed_interface") == "skyrim-se-archive-precedence.v1"
    if packed_interface:
        result["gaps"].append("packed Interface/Translations sources and optional string-table tie-breaks use a runtime-unqualified archive "
                              "precedence model; packed-origin interface outputs are loose overlays recorded in interface_bindings with "
                              "container/member bindings and no plugin identity. Other packed resources, the game's archive/INI order, fonts "
                              "and rendering are not verified")
    if string_artifact:
        result["string_table_bindings"] = reader.string_bindings
        if not packed_interface:
            result["gaps"].append("packed string-table sources use only the exact <plugin>.bsa and <plugin> - Textures.bsa names (a conservative subset, "
                                  "not every rule the engine may have) and are chosen only when no loose/archive precedence question exists; the game's "
                                  "archive order, INI-listed archives, fonts and runtime rendering are not verified")
    if inline_artifact and review["scope"] == INLINE_SCOPE:
        result["inline_plugin_bindings"] = reader.inline_bindings
        result["gaps"].append("inline-plugin overlays are same-name private copies of exact receipt plugins with only allowlisted text fields changed; "
                              "the duplicate is admitted only for the exact bound pairs. Record override chains, a later plugin overriding a translated "
                              "record, UTF-8 rendering of inline text by the game, fonts and runtime behavior are not verified")
    if reader.font_blocks:
        result["gaps"].append("static font coverage of the artifact is advisory code-table membership of explicitly selected aliases only. Both coverage results and the frozen observation were re-derived (source from the producer's queue rows, target from the admitted output bytes) and compared exactly, "
                              "against receipt-known loose winners by receipt priority: it is not glyph-shape, rendering, game font-selection, packed-provider, "
                              "full-language or runtime evidence, grants no review or font permission, and installs no font")
    if native_artifact:
        result["native_bindings"] = reader.native_bindings
        result["native_candidate_review"] = {"scope": review["native_format_scope"], "evidence": review["native_format_evidence"],
                                             "format_validated_by_code": False, "runtime_ready": False}
        result["gaps"].append("native format admission is an explicit review declaration; only separately typed exact loose intent is recognized; full game/VFS/runtime closure remains unqualified")
    bundle = dict(outputs)
    if continuing is not None:
        # The earlier admissions stay immutable and are copied byte for byte into this private bundle with the exact package archives
        # of their generated candidates; this review approves only the candidates above, never any carried content.
        result["inputs"]["source_admission"] = continuing["binding"]
        result["continuation"] = continuing["block"]
        bundle.update(continuing["retained"])
        result["gaps"].append("continuation: the " + str(len(continuing["block"]["components"])) + " earlier admission(s) and their generated packages are "
                              "carried unchanged and re-validated with their own kind-specific proofs against the installed successor; this review adds "
                              "no approval for them, an earlier component whose guarded inputs changed (native output) fails the audit until it is generated "
                              "and reviewed again, and the embedded documents are exact copies, not authenticated declarations")
        if continuing["native_copies"]:
            result["gaps"].append("continuation: " + str(len(continuing["native_copies"])) + " native archive(s) above the ordinary package bound are "
                                  "carried as exact streamed copies (typed native_packages rows, proven with the streaming native archive verifier, never read "
                                  "into memory); this is not evidence migration: the original native evidence and artifact folders stay required, and "
                                  "no native format, rights, game/VFS or runtime verdict follows from the copy")
    api.plan_input("manifest.json", "admission manifest", data=api.plan_json_bytes(result))
    def recheck():
        reader.recheck()
        later = audit(api, args)
        if later["snapshot"] != context["snapshot"]:
            fail(api, "SOURCE_CHANGED", "producing trial changed during package admission")
        reader.recheck()
    recheck()
    api.report().sections["artifact_admission"] = result
    api.toolkit_sibling("trial_localization").publish(api, args, result, bundle, recheck,
                                                      continuing["native_copies"] if continuing is not None else ())
    api.report().add("ARTIFACT_ADMISSION_SCOPE", "info", str(args.out_root), "declared catalogue admission only; ordinary planner and installer gates still apply")
    print(f"admit-generated-artifact: {result['status']}; {len(selected)} exact candidates; producing trial unchanged")


def string_path_ok(api, entry):
    """Typed path rule of the string-table intent: loose Interface/Translations text, or exactly Strings/<plugin>_english.<kind>.
    Never any other binary member, plugin, script or DLL."""
    api._pv_enum(entry["kind"], "string-table intent kind", ("interface-text", "string-table"))
    if entry["kind"] == "interface-text":
        return api.is_translation_file(entry["path"].casefold())
    parts = entry["path"].split("/")
    return (len(parts) == 2 and parts[0].casefold() == "strings" and
            api.toolkit_sibling("localization_binary").table_identity(parts[1]) is not None)


def check_string_tables(api, bindings, mods, generated):
    """Packed-source bindings recorded by admission must still describe bytes the trial's receipt inventories contain: the
    container and plugin of the source mods and the generated output member. They authorize nothing."""
    def shape(value, where, fields):
        api._pv_obj(value, where, fields)
        for key in fields:
            if key == "sha256":
                api._pv_str(value[key], where + ".sha256", HEX)
    api._pv_list(bindings, "string-table bindings", 256, lambda v, w: api._pv_obj(v, w, ("path", "winner", "origin", "container",
                                                                                          "member", "plugin", "output")))
    seen = set()
    for item in bindings:
        relative(api, item["path"])
        low = item["path"].casefold()
        if low in seen or item["origin"] != "packed" or item["winner"] not in generated:
            fail(api, "POLICY_SCOPE", "string-table binding is duplicate, not packed or not a generated candidate's")
        seen.add(low)
        shape(item["container"], "string-table container", ("mod", "path", "bytes", "sha256"))
        shape(item["member"], "string-table member", ("path", "stored_bytes", "compressed", "codec", "bytes", "sha256"))
        shape(item["plugin"], "string-table plugin", ("mod", "name", "sha256"))
        shape(item["output"], "string-table output", ("bytes", "sha256"))
        if item["container"]["mod"] not in mods or item["plugin"]["mod"] not in mods:
            fail(api, "POLICY_SOURCE", "string-table binding names a mod outside this trial")
        def files(cid):
            return mods[cid]["inventory"]["files"]
        container, plugin, output = item["container"], item["plugin"], item["output"]
        found = files(item["winner"]) if item["winner"] in mods else {}
        generated_member = [value for name, value in found.items() if name.casefold() == low]
        if (list(files(container["mod"]).get(container["path"], ())) != [container["bytes"], container["sha256"]] or
                container["mod"] != plugin["mod"] or
                list(files(plugin["mod"]).get(plugin["name"], (0, "")))[1:] != [plugin["sha256"]] or
                len(generated_member) != 1 or list(generated_member[0]) != [output["bytes"], output["sha256"]]):
            fail(api, "POLICY_SOURCE", "a packed string-table binding no longer matches the installed receipt inventories")


def check_interface_bindings(api, bindings, mods, generated, everyone):
    """Packed Interface sources and loose outputs against installed inventories, without a fictitious plugin identity.
    These bindings authorize no loose overlap and never enter component_policy's expected-member map."""
    def shape(value, where, fields):
        api._pv_obj(value, where, fields)
        for key in fields:
            if key == "sha256":
                api._pv_str(value[key], where + ".sha256", HEX)
            elif key in ("bytes", "stored_bytes") and (type(value[key]) is not int or value[key] < 0):
                fail(api, "POLICY_SCOPE", where + "." + key + " must be a non-negative integer")
    api._pv_list(bindings, "interface bindings", 256, lambda v, w: api._pv_obj(v, w, ("path", "winner", "origin", "container",
                                                                                   "member", "output")))
    seen = set()
    for item in bindings:
        relative(api, item["path"])
        low = item["path"].casefold()
        api._pv_id(item["winner"], "interface binding winner")
        if low in seen or not api.is_translation_file(low) or item["origin"] != "packed" or item["winner"] not in generated:
            fail(api, "POLICY_SCOPE", "interface binding is duplicate, not translation text, not packed or not a generated candidate's")
        seen.add(low)
        shape(item["container"], "interface container", ("mod", "path", "bytes", "sha256"))
        shape(item["member"], "interface member", ("path", "stored_bytes", "compressed", "codec", "bytes", "sha256"))
        shape(item["output"], "interface output", ("bytes", "sha256"))
        container, member, output = item["container"], item["member"], item["output"]
        api._pv_id(container["mod"], "interface container mod")
        relative(api, container["path"])
        if (member["path"] != item["path"] or type(member["compressed"]) is not bool or
                member["codec"] not in (("zlib", "lz4-frame") if member["compressed"] else ("stored",))):
            fail(api, "POLICY_SCOPE", "interface member path or compression metadata differs from its binding")
        if container["mod"] not in mods or container["mod"] in everyone or item["winner"] not in mods:
            fail(api, "POLICY_SOURCE", "interface binding names a mod outside this trial or a generated container source")
        source_files = mods[container["mod"]]["inventory"]["files"]
        found = mods[item["winner"]]["inventory"]["files"]
        generated_member = [value for name, value in found.items() if name.casefold() == low]
        if (list(source_files.get(container["path"], ())) != [container["bytes"], container["sha256"]] or
                len(generated_member) != 1 or list(generated_member[0]) != [output["bytes"], output["sha256"]]):
            fail(api, "POLICY_SOURCE", "a packed interface binding no longer matches the installed receipt inventories")


def scope(api, doc):
    """One admission document in the closed scope: ADMITTED for a separate new-game trial, with no install, replacement, save, runtime or
    authentication authority."""
    if (doc.get("schema") != SCHEMA or doc.get("status") != "ADMITTED" or doc.get("scope") != "separate-new-game-trial" or
            any(doc.get(k) is not False for k in ADMISSION_FLAGS)):
        fail(api, "POLICY_SCOPE", "only explicit separate-trial admission declarations can supply loose intent")


def archives_ok(api, doc, mods):
    """The generated archives one admission lists against the installed receipt (each is an installed mod with exactly that archive
    identity, and every original archive it requires still has its recorded version and bytes). Returns the generated candidate ids."""
    api.toolkit_sibling("admission_continuation").archive_rows(api, doc, "an admission")  # types and shapes before any set or dict lookup
    api._pv_list(doc.get("archives"), "admitted archives", 256, lambda v, w: None, 1)
    generated = set()
    for arc in doc["archives"]:
        cid = arc["candidate"]
        if cid in generated or cid not in mods or mods[cid]["archive"] != {"file_name": arc["name"], "sha256": arc["sha256"]}:
            fail(api, "POLICY_SOURCE", "generated archive identity differs from its installation")
        generated.add(cid)
        api._pv_list(arc["required_sources"], "admitted archive sources", 5000, lambda v, w: None, 1)
        for dependency in arc["required_sources"]:
            mod = mods.get(dependency["id"])
            if mod is None or mod["version"] != dependency["version"] or mod["archive"]["sha256"] != dependency["archive_sha256"]:
                fail(api, "POLICY_SOURCE", "an original dependency archive/version no longer matches")
    return generated


def audit_loose_intent(api, args, receipt, hashes):
    """Read one explicitly supplied admission and, when it embeds earlier admissions (a continuation), each of those; authenticate no
    reviewer and grant no runtime authority. Every document, the trial's own and every embedded one, is validated against the installed
    receipt with its own kind-specific validators (component_policy); the composite intent merges them only when no member, plugin or
    generated candidate is claimed twice. Without a continuation block the result is exactly the single-document intent."""
    path = getattr(args, "admission", None)
    if not path:
        return None
    continuation = api.toolkit_sibling("admission_continuation")
    pins = []
    source = Path(path).absolute()
    for parent in reversed(list(source.parents)):
        api.tm_pin_existing(parent, pins)
    raw, identity = api.tm_plain_file(source, LIMIT, "admission loose intent", hashes)
    doc, binding = api.plan_input(source, "admission loose intent", data=raw)
    scope(api, doc)
    api._pv_list(doc.get("files"), "admission outputs", 2, lambda v, w: api._pv_obj(v, w, ("name", "bytes", "sha256")), 2)
    outputs = {v["name"]: v for v in doc["files"]}
    if set(outputs) != {"catalogue.json", "request.json"}:
        fail(api, "POLICY_SCOPE", "admission output binding is incomplete")
    for name, label in (("catalogue.json", "candidates"), ("request.json", "request")):
        if outputs[name]["sha256"] != receipt["inputs"][label]["sha256"]:
            fail(api, "POLICY_SOURCE", "new trial inputs do not match the reviewed admission outputs")
    mods = {v["id"]: v for v in receipt["mods"]}
    api._pv_list(doc.get("selected_ids"), "admitted selection", 5000, api._pv_id, 1)
    if set(mods) != set(doc["selected_ids"]):
        fail(api, "POLICY_SOURCE", "policy does not cover exactly this trial's installed candidate set")
    api._pv_list(doc.get("folders"), "admitted folders", 5000, lambda v, w: api._pv_obj(v, w, ("id", "before", "after")), 1)
    folders = {v["id"]: v["after"] for v in doc["folders"]}
    if (len(folders) != len(doc["folders"]) or set(folders) != set(mods) or
            any(folders[cid] != m["name"] or m["folder"] != m["name"] + " -nm-" + receipt["install_id"] for cid, m in mods.items())):
        fail(api, "POLICY_SOURCE", "policy folder namespace differs from this installation")
    generated = archives_ok(api, doc, mods)
    chain = continuation.load_chain(api, doc, source, hashes, pins)
    inputs = doc.get("inputs")
    declared = inputs.get("source_admission") if isinstance(inputs, dict) else None
    if bool(chain) != (declared is not None) or (chain and (not isinstance(declared, dict) or declared.get("sha256") != chain[-1]["sha256"])):
        fail(api, "POLICY_SCOPE", "the admission's source-admission binding and its continuation block must come together and agree")
    everyone, prior = set(generated), set()
    for comp in chain:  # earlier documents: the same shape and identity proofs, against the same receipt, never a replacement of it
        cdoc = comp["doc"]
        api._pv_list(cdoc.get("selected_ids"), "embedded admitted selection", 5000, api._pv_id, 1)
        ids = set(cdoc["selected_ids"])
        if not (prior <= ids <= set(mods)) or archives_ok(api, cdoc, mods) != comp["generated"] or not comp["generated"] <= ids:
            fail(api, "POLICY_SOURCE", "an embedded admission is not an earlier, installed part of this trial's selection")
        if everyone & comp["generated"]:
            fail(api, "POLICY_SCOPE", "two admissions of the chain admit the same generated candidate")
        everyone |= comp["generated"]
        prior = ids
    if not prior <= set(mods):
        fail(api, "POLICY_SOURCE", "the chain names mods this trial did not install")
    parts = [component_policy(api, comp["doc"], mods, comp["generated"], everyone, hashes) for comp in chain]
    parts.append(component_policy(api, doc, mods, generated, everyone, hashes))
    expected, inline, plugins, natives, kinds = {}, [], {}, [], set()
    for comp, part in zip([*chain, None], parts):
        for key, entry in part["expected"].items():
            if key in expected:
                fail(api, "POLICY_SCOPE", "two admissions of the chain claim the same member: a same-target second provider is not carried over")
            expected[key] = entry
        for item in part["inline"]:
            name = api.name_key(item["path"])
            if name in plugins:
                fail(api, "POLICY_SCOPE", "two admissions of the chain claim the same inline-plugin name")
            if item["source"]["mod"] in everyone:
                fail(api, "POLICY_SCOPE", "an inline-plugin pair has a generated mod as its source: layered overlays are not supported")
            plugins[name] = item
            inline.append(item)
        if part["native_document"] is not None:
            natives.append((part["native_document"], set((comp["doc"] if comp is not None else doc)["selected_ids"])))
        if part["expected"] or part["inline"] or part["native_document"] is not None:
            kinds.add(part["kind"])
    own = parts[-1]
    for comp, part in zip(chain, parts):  # the native source each rechecked component proved: the only authority of a large native carry
        comp["native_source"] = part["native_source"]
    continuation.check_native_rows(api, doc.get("continuation"), chain)
    kind = own["kind"] if not chain else next(iter(kinds)) if len(kinds) == 1 else "composite" if kinds else own["kind"]
    api.report().inputs[str(source)] = binding["sha256"]
    own_item = {"path": source, "raw": raw, "identity": identity, "bytes": len(raw), "sha256": binding["sha256"], "doc": doc,
                "policy": continuation.policy_kind(api, doc), "generated": generated, "own": True, "native_source": own["native_source"]}
    return {"path": source, "raw": raw, "identity": identity, "pins": pins, "sha256": binding["sha256"], "expected": expected,
            "matched": set(), "kind": kind, "native_binding_document": own["native_document"], "inline": inline, "plugins": plugins,
            "native_documents": [document for document, _ in natives],
            "native_components": [{"selected": ids} for _, ids in natives], "members": chain, "chain": [*chain, own_item]}


def component_policy(api, doc, mods, generated, everyone, hashes):
    """The kind-specific validation of ONE admission document against the installed receipt mods, exactly the original single-document
    rules: `generated` is that document's own generated candidates, `everyone` every generated candidate of the composite (an intended
    member may be provided by its winner and no other generated mod). Returns the expected member map, the intent kind, the checked
    native source and document, and the inline-plugin bindings; it reads, grants and publishes nothing."""
    native_source = None
    if "native_bindings" in doc or "native_candidate_review" in doc:
        native_source = api.toolkit_sibling("native_admission").recheck_bindings(api, doc, hashes, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
    has_interface_bindings = "interface_bindings" in doc
    if has_interface_bindings:  # independent of loose policy: packed outputs are proven here, never loose-overlap expected members
        if "native_bindings" in doc or "native_candidate_review" in doc:
            fail(api, "POLICY_SCOPE", "a native package cannot carry interface bindings")
        check_interface_bindings(api, doc["interface_bindings"], mods, generated, everyone)
    has_string_bindings = "string_table_bindings" in doc
    if has_string_bindings:  # packed-source bindings are rechecked whatever the loose scope, like the native bindings
        if native_source is not None:
            fail(api, "POLICY_SCOPE", "a native package cannot carry string-table bindings")
        check_string_tables(api, doc["string_table_bindings"], mods, generated)
    has_inline_bindings = "inline_plugin_bindings" in doc
    inline_intent = api.toolkit_sibling("localization_inline_intent") if has_inline_bindings else None
    if has_inline_bindings:  # rechecked against the receipt whatever the policy says, so a stale or edited binding cannot hide
        if native_source is not None or has_string_bindings:
            fail(api, "POLICY_SCOPE", "an inline-plugin admission cannot carry native or string-table bindings")
        inline_intent.check_bindings(api, doc["inline_plugin_bindings"], mods, generated)
    policy = doc.get("loose_policy")
    if not isinstance(policy, dict):
        fail(api, "POLICY_SCOPE", "explicit loose-policy field is missing")
    expected, kind = {}, "native" if native_source is not None else "tables"
    if policy:
        native_policy = policy.get("schema") == "modops.native-generated-loose-intent.v1"
        string_policy = policy.get("schema") == STRING_POLICY
        inline_policy = policy.get("schema") == INLINE_POLICY
        if inline_policy != has_inline_bindings:
            fail(api, "POLICY_SCOPE", "inline-plugin bindings and the inline-plugin intent must come together")
        if native_policy:
            kind = "native"
            api._pv_obj(policy, "native loose intent", ("schema", "review_sha256", "entries", "runtime_ready", "accepted", "native_members", "source_manifest_sha256"))
            if (native_source is None or policy["source_manifest_sha256"] != doc["inputs"]["artifact"]["sha256"]
                    or policy["native_members"] != {native_source["candidate"]: native_source["archive"]["members"]}
                    or generated != {native_source["candidate"]}):
                fail(api, "POLICY_SCOPE", "native intent is not bound to its exact native source/member set")
            expected_schema, entry_limit, member_limit = "modops.native-generated-loose-intent.v1", 4096, 1 << 30
        elif string_policy:
            api._pv_obj(policy, "string-table intent", ("schema", "review_sha256", "entries", "runtime_ready", "accepted",
                                                         "string_tables", "source_manifest_sha256"), ("interface_bindings",))
            if native_source is not None or policy["source_manifest_sha256"] != doc["inputs"]["artifact"]["sha256"]:
                fail(api, "POLICY_SCOPE", "string-table intent is not bound to its exact generated artifact")
            expected_schema, entry_limit, member_limit = STRING_POLICY, 512, LIMIT
            if not has_string_bindings or policy["string_tables"] != doc["string_table_bindings"]:
                fail(api, "POLICY_SCOPE", "string-table intent differs from the admission's checked string-table bindings")
        elif inline_policy:
            kind = "inline-plugin"
            api._pv_obj(policy, "inline-plugin intent", ("schema", "review_sha256", "entries", "runtime_ready", "accepted",
                                                          "inline_plugins", "source_manifest_sha256"), ("interface_bindings",))
            if native_source is not None or policy["source_manifest_sha256"] != doc["inputs"]["artifact"]["sha256"]:
                fail(api, "POLICY_SCOPE", "inline-plugin intent is not bound to its exact generated artifact")
            expected_schema, entry_limit, member_limit = INLINE_POLICY, 512, LIMIT
            if policy["inline_plugins"] != doc["inline_plugin_bindings"]:
                fail(api, "POLICY_SCOPE", "inline-plugin intent differs from the admission's checked inline-plugin bindings")
        else:
            api._pv_obj(policy, "loose intent", ("schema", "review_sha256", "entries", "runtime_ready", "accepted"))
            if native_source is not None:
                fail(api, "POLICY_SCOPE", "a native package cannot use translation-table permissions")
            expected_schema, entry_limit, member_limit = "modops.generated-loose-intent.v1", 256, LIMIT
        if (string_policy or inline_policy) and (("interface_bindings" in policy) != has_interface_bindings or
                                                policy.get("interface_bindings") != doc.get("interface_bindings")):
            fail(api, "POLICY_SCOPE", "localization intent differs from the admission's checked interface bindings")
        if (policy["schema"] != expected_schema or policy["runtime_ready"] is not False or policy["accepted"] is not False or
                policy["review_sha256"] != doc["inputs"]["review"]["sha256"]):
            fail(api, "POLICY_SCOPE", "loose intent is not bound to the explicit review")
        api._pv_str(policy["review_sha256"], "loose review digest", HEX)
        api._pv_list(policy["entries"], "loose intent entries", entry_limit,
                     lambda v, w: api._pv_obj(v, w, ("path", "winner", "providers") + (("kind",) if string_policy or inline_policy else ())), 1)
        provider_count = 0
        for entry in policy["entries"]:
            relative(api, entry["path"])
            key = api.ni_key(entry["path"].split("/"))
            if native_policy:
                allowed_path = entry["path"] in policy["native_members"].get(entry["winner"], {})
            elif string_policy:
                allowed_path = string_path_ok(api, entry)
            elif inline_policy:
                allowed_path = inline_intent.entry_ok(api, entry, doc["inline_plugin_bindings"])
            else:
                allowed_path = api.is_translation_file(entry["path"].casefold())
            if not allowed_path or key in expected or entry["winner"] not in generated:
                fail(api, "POLICY_SCOPE", "loose intent has a duplicate/foreign member or the wrong typed file kind")
            api._pv_list(entry["providers"], "loose intent providers", 5000, lambda v, w: api._pv_obj(v, w, ("mod", "bytes", "sha256")), 2)
            providers = set()
            seen = set()
            for value in entry["providers"]:
                cid = value["mod"]
                if cid not in mods or cid in seen:
                    fail(api, "POLICY_SOURCE", "foreign or duplicate intended file provider")
                seen.add(cid)
                api._pv_int(value["bytes"], "intended member size", 0, member_limit)
                api._pv_str(value["sha256"], "intended member digest", HEX)
                providers.add((cid, value["bytes"], value["sha256"]))
                provider_count += 1
                if native_policy and provider_count > 65536:
                    fail(api, "POLICY_SCOPE", "native provider row count exceeds its fixed bound")
                if native_policy and cid == entry["winner"] and policy["native_members"][cid][entry["path"]] != [value["bytes"], value["sha256"]]:
                    fail(api, "POLICY_SCOPE", "native winner bytes differ from the admitted archive member")
            if native_policy and len({(value[1], value[2]) for value in providers}) < 2:
                fail(api, "POLICY_SCOPE", "native intent cannot waive an absent/identical difference")
            if entry["winner"] not in seen or seen & everyone != {entry["winner"]}:
                fail(api, "POLICY_SCOPE", "loose intent cannot mask another generated provider")
            expected[key] = {"winner": entry["winner"], "providers": providers, "kind": kind}
    return {"expected": expected, "kind": kind, "native_source": native_source,
            "native_document": doc if "native_bindings" in doc or "native_candidate_review" in doc else None,
            # exactly the reviewed duplicates the audit may recognize; each is proven again from installed bytes
            "inline": list(doc["inline_plugin_bindings"]) if kind == "inline-plugin" else []}


def check_loose_intent(api, policy, path, providers):
    """Caller still reports raw byte differences; only exact, explicitly declared intent is recognized. Returns the kind of the
    recognized member's intent (truthy), or False for a member no admission declared."""
    if policy is None:
        return False
    key = api.ni_key(path.split("/"))
    entry = policy["expected"].get(key)
    if entry is None:
        return False
    actual = {(p["mod"], p["bytes"], p["sha256"]) for p in providers}
    if not providers or providers[0]["mod"] != entry["winner"] or actual != entry["providers"] or len(actual) != len(providers):
        fail(api, "POLICY_DRIFT", "reviewed typed member provider bytes or actual winner differ: " + path)
    policy["matched"].add(key)
    return entry["kind"]


def recheck_loose_intent(api, policy, hashes):
    if policy is None:
        return
    api.tm_check_pins(policy["pins"])
    now, identity = api.tm_plain_file(policy["path"], LIMIT, "admission loose intent recheck", hashes)
    if now != policy["raw"] or identity != policy["identity"] or policy["matched"] != set(policy["expected"]):
        fail(api, "POLICY_DRIFT", "loose intent changed or was not completely observed in this trial")
    for member in policy.get("members", ()):  # the embedded admissions: the same exact bytes and identities, then their own proofs
        later, later_identity = api.tm_plain_file(member["path"], api.toolkit_sibling("admission_continuation").MEMBER_LIMIT,
                                                  "embedded admission recheck", hashes)
        if later != member["raw"] or later_identity != member["identity"]:
            fail(api, "POLICY_DRIFT", "an embedded admission changed during the audit")
    for document in policy.get("native_documents", ()):
        api.toolkit_sibling("native_admission").recheck_bindings(api, document, hashes, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
