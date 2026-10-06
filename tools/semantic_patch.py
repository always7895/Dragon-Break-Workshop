"""Isolated, explicit WRLD field-forwarding artifacts. No activation or runtime acceptance.

The caller supplies the modops module to reuse its bounded readers, serializers and guards without
loading a second CLI/report context. File-format facts: TES5Edit9fb016884bec138ea6c7b872cec831537d464c3e,
Core/wbDefinitionsCommon.pas and wbDefinitionsTES5.pas. No upstream implementation is copied here.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
from pathlib import Path
import re
import struct
import zlib
import zipfile

SCHEMA = "modops.semantic-override-rules.v1"
MANIFEST = "modops.semantic-override-artifact.v1"
FIELDS = frozenset(("ICON", "MNAM", "ONAM", "NAMA", "TNAM", "UNAM"))
# These source-file spatial caches are explicitly NoCopyAsOverride in the pinned TES5 definitions.
OMIT = frozenset(("RNAM", "MHDT", "OFST"))
PASSTHROUGH = frozenset(("EDID", "FULL", "WCTR", "LTMP", "XEZN", "XLCN", "WNAM", "PNAM", "CNAM",
                        "NAM2", "NAM3", "NAM4", "DNAM", "DATA", "NAM0", "NAM9", "ZNAM", "NNAM", "XNAM", "XWEM")) | FIELDS


def fail(api, code, detail, status="FAIL"):
    raise api.ModopsError("SEMANTIC_" + code, detail, status)


def rules_input(api, data):
    api._pv_obj(data, "semantic rules", ("schema", "rules"), ("plugin_name",))
    api._pv_enum(data["schema"], "semantic rules.schema", (SCHEMA,))
    name = data.get("plugin_name", "SemanticOverride.esp")
    api._pv_file_name(name, "semantic rules.plugin_name")
    if not name.isascii() or Path(name).suffix.lower() != ".esp":
        fail(api, "NAME", "output must be an ASCII .esp filename")
    seen, ids, winners = set(), set(), set()
    def one(rule, where):
        api._pv_obj(rule, where, ("id", "origin", "object_id", "type", "donor", "winner", "fields"))
        api._pv_id(rule["id"], where + ".id")
        if rule["id"] in ids:
            fail(api, "RULE_DUPLICATE", "rule ids must be unique")
        ids.add(rule["id"])
        api._pv_file_name(rule["origin"], where + ".origin")
        if Path(rule["origin"]).suffix.lower() not in (".esp", ".esm", ".esl"):
            fail(api, "ORIGIN", "origin must be a plugin filename")
        api._pv_str(rule["object_id"], where + ".object_id", re.compile(r"[0-9a-fA-F]{6}"))
        if int(rule["object_id"], 16) == 0:
            fail(api, "ORIGIN", "object id zero is reserved")
        api._pv_enum(rule["type"], where + ".type", ("WRLD",))
        for role in ("donor", "winner"):
            source = api._pv_obj(rule[role], where + "." + role, ("plugin", "sha256"))
            api._pv_file_name(source["plugin"], where + "." + role + ".plugin")
            if Path(source["plugin"]).suffix.lower() not in (".esp", ".esm", ".esl"):
                fail(api, "SOURCE", "source must be a plugin filename")
            api._pv_str(source["sha256"], where + "." + role + ".sha256", re.compile(r"[0-9a-f]{64}"))
        winners.add((api.name_key(rule["winner"]["plugin"]), rule["winner"]["sha256"]))
        api._pv_list(rule["fields"], where + ".fields", len(FIELDS), lambda v, w: api._pv_enum(v, w, FIELDS), 1)
        fields = set(rule["fields"])
        for pair in ({"TNAM", "UNAM"}, {"MNAM", "ONAM"}):
            if fields & pair and not pair <= fields:
                fail(api, "COUPLED_FIELDS", "select " + ", ".join(sorted(pair)) + " together from the same donor")
        for field in fields:
            key = (api.name_key(rule["origin"]), int(rule["object_id"], 16), field)
            if key in seen:
                fail(api, "RULE_DUPLICATE", "a record field is assigned more than once")
            seen.add(key)
    api._pv_list(data["rules"], "semantic rules.rules", 128, one, 1)
    if len(winners) != 1:
        fail(api, "MASTER_CONTEXT", "one request must have one winning plugin and digest; separate incompatible master contexts")
    return name


def spans(data):
    """Strict subrecord spans, preserving the original XXXX framing for untouched values."""
    result, pos = [], 0
    while pos < len(data):
        start = pos
        if len(data) - pos < 6:
            raise ValueError("truncated subrecord")
        tag, size = data[pos:pos+4], struct.unpack_from("<H", data, pos+4)[0]
        if tag == b"XXXX":
            if size != 4 or len(data) - pos < 16:
                raise ValueError("invalid extended subrecord")
            size = struct.unpack_from("<I", data, pos+6)[0]
            pos += 10
            tag = data[pos:pos+4]
            if tag == b"XXXX":
                raise ValueError("nested extended subrecord")
        end = pos + 6 + size
        if end > len(data):
            raise ValueError("subrecord exceeds body")
        result.append((tag.decode("ascii"), data[pos+6:end], start, end))
        pos = end
    return result


def raw_records(api, data, plugin, wanted, limits):
    """Bound original group/record framing; strictly decode only requested canonical records.

    Unrelated record payloads are not declared valid. Their frames are traversed so a later provider
    of a requested identity cannot be hidden behind a signature filter or an early stopping point.
    """
    if len(data) < 24 or len(data) > 128 << 20 or data[:4] != b"TES4":
        raise ValueError("unsupported plugin size/header")
    header_end = 24 + struct.unpack_from("<I", data, 4)[0]
    if header_end > len(data):
        raise ValueError("header exceeds file")
    frames, visits = {}, [0]
    def walk(start, end, groups):
        if len(groups) > 32:
            raise ValueError("raw group ancestry exceeds bound")
        pos = start
        while pos < end:
            visits[0] += 1
            if visits[0] > 1000000 or end - pos < 24:
                raise ValueError("record framing/count exceeds bound")
            header = data[pos:pos+24]
            tag, size = header[:4], struct.unpack_from("<I", header, 4)[0]
            if tag == b"GRUP":
                if size < 24 or size > end - pos:
                    raise ValueError("invalid group extent")
                walk(pos+24, pos+size, groups + [header])
                pos += size
                continue
            if size > end - pos - 24 or not re.fullmatch(rb"[A-Z0-9_]{4}", tag) or tag == b"TES4":
                raise ValueError("invalid record extent/signature")
            fid = struct.unpack_from("<I", header, 12)[0]
            index = fid >> 24
            if index > len(plugin["masters"]):
                raise ValueError("unmapped file-local FormID")
            origin = plugin["name"] if index == len(plugin["masters"]) else plugin["masters"][index]
            key = (api.name_key(origin), fid & 0xFFFFFF)
            if key in wanted:
                if key in frames:
                    raise ValueError("duplicate canonical record in one plugin")
                frames[key] = (header, data[pos+24:pos+24+size], groups)
            pos += 24 + size
    walk(header_end, len(data), [])
    # Exact original header/record bytes, not a permissive parse/re-serialization. Group provenance
    # stays separately bound above; the strict reader performs bounded decompression and subrecord checks.
    subset = data[:header_end] + b"".join(header + body for header, body, _ in frames.values())
    selected = {}
    for row in api.audit_record_stream(subset, plugin["name"], plugin["masters"], *limits):
        key = (api.name_key(row["origin"]), row["object"])
        header, encoded, groups = frames[key]
        compressed = bool(row["flags"] & 0x40000)
        body = zlib.decompress(encoded[4:]) if compressed else encoded
        row.update(header=header, body=body, groups=groups, spans=spans(body), compressed=compressed)
        selected[key] = row
    return selected


def field_value(api, field, value):
    if field in ("ICON", "TNAM", "UNAM"):
        if not 2 <= len(value) <= 4096 or not value.endswith(b"\0") or b"\0" in value[:-1]:
            fail(api, "RESOURCE_PATH", field + " must be one bounded terminated resource path")
        text = value[:-1].decode("utf-8")
        parts = text.replace("\\", "/").split("/")
        if text != text.strip() or any(p in ("", ".", "..") for p in parts) or re.search(r'[<>:"|?*\x00-\x1f]', text):
            fail(api, "RESOURCE_PATH", field + " is not a plain relative resource path")
        for part in parts:
            api._pv_file_name(part, field + " resource component")
        return {"resource": text, "resource_verified": False}
    if field == "MNAM":
        if len(value) != 28:
            fail(api, "LAYOUT", "MNAM must have the TES5 28-byte layout")
        x, y, nx, ny, sx, sy, low, high, pitch = struct.unpack("<2i4h3f", value)
        if x <= 0 or y <= 0 or nx > sx or ny < sy or not all(map(math.isfinite, (low, high, pitch))) or low > high:
            fail(api, "MAP_DATA", "MNAM dimensions, cell bounds or camera range are not supported")
        return {"dimensions": [x, y], "nw": [nx, ny], "se": [sx, sy], "camera": [low, high, pitch]}
    if field == "ONAM":
        if len(value) != 16:
            fail(api, "LAYOUT", "ONAM must have the TES5 four-float layout")
        values = struct.unpack("<4f", value)
        if not all(map(math.isfinite, values)) or values[0] <= 0:
            fail(api, "MAP_DATA", "ONAM must have a finite positive scale and finite offsets")
        return {"scale": values[0], "offset": list(values[1:])}
    if field == "NAMA":
        if len(value) != 4 or not math.isfinite(struct.unpack("<f", value)[0]) or struct.unpack("<f", value)[0] <= 0:
            fail(api, "LAYOUT", "NAMA must be one finite positive float")
        return {"lod_multiplier": struct.unpack("<f", value)[0]}
    fail(api, "FIELD", "unsupported field")


def source_record(api, row, winner=False):
    if row["type"] != "WRLD" or row["flags"] & (0x20 | 0x4000):
        fail(api, "RECORD", "only non-deleted, non-partial WRLD records are supported")
    groups = row["groups"]
    if len(groups) != 1 or groups[0][8:12] != b"WRLD" or struct.unpack_from("<I", groups[0], 12)[0] != 0:
        fail(api, "GROUP", "WRLD record is not directly in a type-0 WRLD group")
    if struct.unpack_from("<H", row["header"], 20)[0] != 44:
        fail(api, "RECORD_VERSION", "only SSE form-version44 records are supported")
    grouped = {}
    for tag, value, _, _ in row["spans"]:
        grouped.setdefault(tag, []).append(value)
    if winner:
        unknown = set(grouped) - PASSTHROUGH - OMIT
        if unknown:
            fail(api, "UNMODELLED_FIELDS", "winning WRLD contains unsupported extensions/model fields: " + ", ".join(sorted(unknown)))
        if any(len(values) != 1 for tag, values in grouped.items() if tag not in OMIT):
            fail(api, "RECORD", "winning WRLD contains repeated singleton fields")
    return grouped


def build(api, request, plugin_name, observed, chains):
    winner_key = api.name_key(request["rules"][0]["winner"]["plugin"])
    winner = observed.get(winner_key)
    if winner is None or winner["facts"]["light"] or struct.unpack_from("<I", winner["raw"], 8)[0] & 0x80:
        fail(api, "MASTER_CONTEXT", "winner must be an observed non-light, non-localized plugin")
    masters = winner["facts"]["masters"] + [winner["name"]]
    if (len(masters) > 253 or len({api.name_key(n) for n in masters}) != len(masters) or
            any(not n.isascii() for n in masters) or api.name_key(plugin_name) in observed or
            api.name_key(plugin_name) in {api.name_key(n) for n in masters}):
        fail(api, "MASTER_CONTEXT", "master order is ambiguous, non-ASCII, too large, or collides with the output name")
    replacements, selected, details = {}, {}, []
    for rule in request["rules"]:
        key = (api.name_key(rule["origin"]), int(rule["object_id"], 16))
        chain = chains.get(key, [])
        if not chain or api.name_key(chain[-1][0]) != winner_key:
            fail(api, "WINNER_CHANGED", rule["id"] + ": requested winner is not the last observed trial provider")
        row = chain[-1][1]
        donor_key = api.name_key(rule["donor"]["plugin"])
        donor = observed.get(donor_key)
        drow = donor["rows"].get(key) if donor else None
        if drow is None:
            fail(api, "DONOR_MISSING", rule["id"] + ": donor record is not observed")
        for role, source in (("winner", winner), ("donor", donor)):
            if source["sha256"] != rule[role]["sha256"]:
                fail(api, "SOURCE_CHANGED", rule["id"] + ": " + role + " bytes differ")
            # an effective overlay is the real input: the original source candidate and the overlay holder both need the right (one check
            # when they are the same candidate); neither is inferred from the other
            holders = [(role, source["candidate"])]
            if source.get("holder", source["candidate"]) is not source["candidate"]:
                holders.append((role + " effective overlay", source["holder"]))
            for label, candidate in holders:
                rights = candidate.get("rights", {})
                if not isinstance(rights, dict) or rights.get("modify") != "allowed" or not rights.get("evidence"):
                    fail(api, "RIGHTS", label + " needs bound modification-right evidence", "NEEDS_HUMAN")
                api._pv_evidence(rights["evidence"], label + " modification-right evidence", True)
        current, source = source_record(api, row, True), source_record(api, drow)
        parent = current.get("PNAM", [b"\0\0"])[0]
        if len(parent) != 2:
            fail(api, "PARENT_FLAGS", "PNAM must be uint16")
        flags = struct.unpack("<H", parent)[0]
        if "WNAM" in current and ((flags & 4 and set(rule["fields"]) & {"ICON", "MNAM", "ONAM"}) or
                                   (flags & 2 and set(rule["fields"]) & {"NAMA", "TNAM", "UNAM"})):
            fail(api, "INHERITED_DATA", "requested data is inherited from a parent world; parent flags are not silently changed")
        selected[key] = row
        for field in rule["fields"]:
            if len(current.get(field, [])) != 1 or len(source.get(field, [])) != 1:
                fail(api, "FIELD_OCCURRENCE", rule["id"] + ": requested field must occur once in both sources")
            before, after = current[field][0], source[field][0]
            parsed = field_value(api, field, after)
            field_value(api, field, before)
            replacements.setdefault(key, {})[field] = after
            details.append({"rule": rule["id"], "origin": rule["origin"], "object_id": rule["object_id"], "field": field,
                            "donor": donor["name"], "winner": winner["name"], "changed": before != after,
                            "before_sha256": hashlib.sha256(before).hexdigest(), "after_sha256": hashlib.sha256(after).hexdigest(),
                            "value": parsed})
    changed = {(api.name_key(d["origin"]), int(d["object_id"], 16)) for d in details if d["changed"]}
    selected = {key: row for key, row in selected.items() if key in changed}
    if not selected:
        return None, {"masters": masters, "records": 0, "fields": details, "omitted": [], "full_plugin_slots": 0,
                      "activated": False, "runtime_ready": False, "accepted": False, "gaps": ["no selected field differs"]}
    nodes, omitted = [], []
    for key, row in sorted(selected.items()):
        chunks = []
        for tag, value, start, end in row["spans"]:
            if tag in OMIT:
                omitted.append({"origin": row["origin"], "object_id": f"{row['object']:06X}", "field": tag,
                                "sha256": hashlib.sha256(value).hexdigest(), "reason": "TES5 NoCopyAsOverride spatial cache"})
            elif tag in replacements[key] and replacements[key][tag] != value:
                chunks.append(api.join_subrecords([(tag.encode("ascii"), replacements[key][tag])]))
            else:
                chunks.append(row["body"][start:end])
        nodes.append(["REC", row["header"], b"".join(chunks), row["compressed"]])
    header_end = 24 + struct.unpack_from("<I", winner["raw"], 4)[0]
    header_fields = spans(winner["raw"][24:header_end])
    hedr = [v for t, v, _, _ in header_fields if t == "HEDR"]
    if len(hedr) != 1 or len(hedr[0]) != 12 or round(struct.unpack_from("<f", hedr[0])[0], 2) not in (1.7, 1.71):
        fail(api, "HEADER", "winning header version/layout is unsupported")
    subs = [(b"HEDR", hedr[0][:4] + struct.pack("<II", len(nodes) + 1, 0x800)),
            (b"CNAM", b"Skyrim-ModOps\0"), (b"SNAM", b"Explicit source-bound WRLD field forwarding; unaccepted artifact\0")]
    master_values = []
    for i, (tag, value, _, _) in enumerate(header_fields):
        if tag == "MAST":
            if i + 1 >= len(header_fields) or header_fields[i+1][0] != "DATA" or len(header_fields[i+1][1]) != 8:
                fail(api, "HEADER", "MAST must be followed by its eight-byte DATA")
            master_values.append(value)
            subs.extend(((b"MAST", value), (b"DATA", header_fields[i+1][1])))
    if master_values != [n.encode("ascii") + b"\0" for n in masters[:-1]]:
        fail(api, "HEADER", "master framing/spelling is not canonical")
    subs.extend(((b"MAST", masters[-1].encode("ascii") + b"\0"), (b"DATA", struct.pack("<Q", len(winner["raw"]))),
                 (b"INCC", struct.pack("<I", 0))))
    header = struct.pack("<4sIIIIHH", b"TES4", 0, 0, 0, 0, 44, 0)
    group = struct.pack("<4sI4sIHHHH", b"GRUP", 0, b"WRLD", 0, 0, 0, 0, 0)
    output = api.build_plugin([["REC", header, api.join_subrecords(subs), False], ["GRUP", group, nodes]])
    # Product post-construction predicate, not a runtime or compatibility verdict.
    parsed = api.audit_record_stream(output, plugin_name, masters, [len(nodes)], [256 << 20], [250000])
    if len(parsed) != len(nodes) or {(api.name_key(r["origin"]), r["object"]) for r in parsed} != set(selected):
        fail(api, "SERIALIZATION", "serialized record identities disagree")
    return output, {"masters": masters, "records": len(nodes), "fields": details, "omitted": omitted,
                    "full_plugin_slots": 1, "winner_scope": "last observed receipt-known active trial providers",
                    "activated": False, "runtime_ready": False, "accepted": False,
                    "gaps": ["resource paths not resolved through MO2 VFS", "base-game/CCC/external providers not qualified",
                             "generated plugin not qualified in xEdit or the game", "only the explicitly selected WRLD fields are handled"]}


def destinations(api, args, extra_inputs=(), extra_roots=()):
    # A source admission's bundle (its embedded earlier admissions and retained packages) is protected like any other input.
    member_names, member_roots = api.toolkit_sibling("admission_continuation").guard_inputs(api, args)
    extra_inputs, extra_roots = tuple(extra_inputs) + tuple(member_names), tuple(extra_roots) + tuple(member_roots)
    for key, high in (("max_files", 100000000), ("max_hash_mib", api.NEW_PLAN_MIB)):
        api._pv_int(getattr(args, key), key, 1, high)
    hashes = [args.max_hash_mib << 20]
    named = [(key, getattr(args, key)) for key in ("target_mo2", "receipt", "candidates", "plan", "patch_rules", "admission", "out_root", "report") + tuple(extra_inputs)
             if getattr(args, key, None)]
    roots = api.ni_named_roots(named)
    protected = api.audit_protected_roots(Path(args.target_mo2), hashes) + list(extra_roots)
    formal_roots = []
    inputs = [(key, Path(value)) for key, value in named if key in ("receipt", "candidates", "plan", "patch_rules", "admission") + tuple(extra_inputs)]
    baseline = Path(os.environ.get("MODOPS_FORMAL_SAVES_BASELINE") or api.FORMAL_BASELINE)
    baseline_digest = None
    if baseline.exists() or os.environ.get("MODOPS_FORMAL_SAVES_BASELINE"):
        raw = api.audit_read(baseline, hashes, api.NEW_PLAN_INPUT_LIMIT, "formal baseline root declarations")
        baseline_digest = hashlib.sha256(raw).hexdigest()
        data, _ = api.plan_input(baseline, "formal baseline root declarations", allow_null=True, data=raw.removeprefix(b"\xef\xbb\xbf"))
        formal = data.get("roots") if isinstance(data, dict) else None
        if not isinstance(formal, list) or not 1 <= len(formal) <= 512 or not all(isinstance(p, str) and Path(p).is_absolute() for p in formal):
            fail(api, "PROTECTED_ROOTS", "formal baseline has no bounded absolute root declarations")
        formal_roots = [("declared formal save root", Path(p)) for p in formal]
        protected += formal_roots
        inputs.append(("formal baseline", baseline))
    out = Path(args.out_root).absolute()
    if not out.parent.is_dir():
        fail(api, "OUTPUT_PARENT", "create the isolated output's parent first; the output directory itself must be new")
    pins = []
    for path in reversed(list(out.parents)):
        api.tm_pin_existing(path, pins)
    def check_output():
        api.tm_check_pins(pins)
        if baseline_digest is not None:
            current = api.audit_read(baseline, hashes, api.NEW_PLAN_INPUT_LIMIT, "protected-root declaration recheck")
            if hashlib.sha256(current).hexdigest() != baseline_digest:
                fail(api, "PROTECTION_CHANGED", "formal root declarations changed", "ROLLBACK_FAILED")
        elif baseline.exists():
            fail(api, "PROTECTION_CHANGED", "formal root declarations appeared during the operation", "ROLLBACK_FAILED")
        owned = getattr(args, "semantic_owned", None)
        if api.ni_lookup(out) != "absent":
            if owned is None:
                fail(api, "OUTPUT_EXISTS", "artifact directory already exists; no replay, overwrite or automatic cleanup")
            st = os.lstat(out)
            if api._acq_is_link(st) or (st.st_dev, st.st_ino) != owned:
                fail(api, "OUTPUT_CHANGED", "owned output identity changed", "ROLLBACK_FAILED")
        for label, root in protected + inputs:
            if api.tm_contains(out, root) or api.tm_contains(root, out):
                fail(api, "OUTPUT_PROTECTED", "output overlaps " + label)
        api.ni_protected_ancestry_guard(dict.fromkeys((*out.parents, *out.resolve().parents)), "SEMANTIC", "--out-root")
    check_output()
    # The report is also excluded from the artifact and rule namespaces before its writer is installed.
    api.ni_report_guard(args, "SEMANTIC", roots, protected + [("semantic artifact", out)], inputs)
    writer = getattr(args, "write_report", None)
    if writer:
        def guarded_report(data):
            check_output()
            checked = api.argparse.Namespace(**vars(args))
            fresh = api.audit_protected_roots(Path(args.target_mo2), hashes) + formal_roots + list(extra_roots)
            api.ni_report_guard(checked, "SEMANTIC", roots, fresh + [("semantic artifact", out)], inputs)
            checked.write_report(data)
        args.write_report = guarded_report
    args.audit_hash_budget = hashes
    args.audit_guarded = True
    args.semantic_guard = (out, pins, check_output)


def context_ok(api, context):
    st = context["doc"]["statuses"]
    if (context["doc"]["result"] == "FAIL" or st["input_integrity"] != "PASS" or
            st["content_integrity"] not in ("PASS", "METADATA_REWRITTEN") or st["profile"] != "PASS" or
            st["plugin_order"] != "PASS" or st["candidate_declarations"] != "CHECKED"):
        fail(api, "TRIAL_UNQUALIFIED", "receipt, current bytes, profile order and bound candidate declarations are required", "NEEDS_HUMAN")


def collect(api, context, request):
    observed, chains = {}, {}
    wanted = {(api.name_key(r["origin"]), int(r["object_id"], 16)) for r in request["rules"]}
    winner = api.name_key(request["rules"][0]["winner"]["plugin"])
    limits = ([1000000], [256 << 20], [250000])
    # The effective view: a plugin name held by exactly one byte-proven inline-plugin pair of the checked source admission is seen
    # once, as its overlay (donor/winner requests bind these effective bytes, never the shadowed source); every other duplicate
    # provider, an unproven pair and a third or competing provider included, still fails below.
    by_plugin, pairs = api.toolkit_sibling("admission_continuation").effective_view(api, context)
    for name in context["active"]:
        key = api.name_key(name)
        matches = by_plugin.get(key, [])
        if len(matches) != 1 or key in observed:
            fail(api, "PROVIDER_UNKNOWN", name + ": active plugin provider is absent, duplicate or outside this receipt")
        mod, facts = matches[0]
        path = mod["path"] / facts["name"]
        size, expected = mod["inventory"][facts["name"]]
        if size > 128 << 20:
            fail(api, "PLUGIN_LIMIT", "plugin exceeds128 MiB bounded framing input")
        raw = api.audit_read(path, context["hashes"], size, "semantic source " + name)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != expected:
            fail(api, "SOURCE_CHANGED", name + " no longer matches verified installed bytes")
        rows = raw_records(api, raw, facts, wanted, limits)
        # an effective overlay carries both its original source candidate and its actual holder; build requires the modification right
        # of each (the same candidate object for an ordinary source, so that case is checked once)
        origin = pairs[key]["source"]["mod"] if key in pairs else mod["id"]
        declared = context["declared"]["candidates"]
        observed[key] = {"name": facts["name"], "facts": facts, "rows": rows, "sha256": digest, "bytes": size,
                         "path": path, "candidate": declared[origin], "holder": declared[mod["id"]]}
        if key == winner:
            observed[key]["raw"] = raw
        for identity, row in rows.items():
            chains.setdefault(identity, []).append((facts["name"], row))
        api.report().inputs[str(path)] = digest
    return observed, chains


def package_candidate(api, plugin_name, plugin, manifest, context):
    """Create deterministic local acquisition bytes and an explicitly unreviewed catalogue.

    This bridge goes back through the planner/acquirer/new-trial installer; it never adds a mod
    to the producing trial or edits that trial's receipt. The original source page is provenance,
    not a claim that the upstream author distributes this generated archive.
    """
    digest = manifest["output"]["sha256"]
    name = "generated-" + digest[:24]
    stream = io.BytesIO()
    member = zipfile.ZipInfo(plugin_name, (1980, 1, 1, 0, 0, 0))
    member.create_system = 0
    member.external_attr = 0x20
    member.compress_type = zipfile.ZIP_STORED
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        archive.writestr(member, plugin)
    payload = stream.getvalue()
    sha = hashlib.sha256(payload).hexdigest()
    # Lookup by the bound winning provider, never take an arbitrary source page.
    winner_names = {api.name_key(row["winner"]) for row in manifest["details"]["fields"]}
    view, _ = api.toolkit_sibling("admission_continuation").effective_view(api, context)  # an effective pair is its overlay
    holders = {mod["id"]: mod for key in winner_names for mod, _ in view.get(key, ())}
    providers = list(holders.values())
    if len(providers) != 1:
        fail(api, "PACKAGE_SOURCE", "the generated package must retain one exact winning candidate provenance")
    source = context["declared"]["candidates"][providers[0]["id"]]["source"]
    candidate = {"id": name, "name": name, "version": "0-generated-" + digest[:24],
                 "family": name, "categories": ["semantic-patches"],
                 "source": {"community": "generated", "page_url": source["page_url"],
                            "release": "local-artifact-" + digest[:24], "file_id": digest,
                            "file_name": name + ".zip", "sha256": sha, "hash_trust": "unverified",
                            "retrieval": {"route": "manual"}},
                 "rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown", "evidence": []},
                 "cost": "unknown", "runtime": {"supports": [], "status": "unknown", "evidence": []},
                 "skse": {"plugins": False, "status": "not-applicable", "evidence": []},
                 "install": {"fomod": "none", "choose": []}, "resources": "unknown", "ranking": "unreviewed",
                 "localization": {"zh_tw": "unknown"}, "dependencies": "unknown", "conflicts": "unknown", "generators": "unknown"}
    catalogue = {"schema": api.NEW_PLAN_CANDIDATES, "catalogue": {"id": name, "qualification": "unreviewed", "reviewed_on": "unknown",
                 "evidence": ["Generated local artifact, not an upstream publication; page_url identifies its source candidate",
                              "Source receipt SHA256 " + manifest["inputs"]["receipt_sha256"],
                              "Rules SHA256 " + manifest["inputs"]["rules"]["sha256"],
                              "Plugin SHA256 " + digest, "ZIP SHA256 " + sha,
                              "Dependencies require review against the exact masters listed in the artifact manifest"]},
                 "candidates": [candidate]}
    api.plan_candidates(catalogue)
    return payload, catalogue


def run(api, args):
    if not hasattr(args, "semantic_guard"):
        destinations(api, args)
    out, pins, check_output = args.semantic_guard
    request, binding = api.plan_input(args.patch_rules, "semantic rules")
    plugin_name = rules_input(api, request)
    api.report().inputs[str(args.patch_rules)] = binding["sha256"]
    context = api.audit_run(args, capture=True)
    context_ok(api, context)
    observed, chains = collect(api, context, request)
    plugin, details = build(api, request, plugin_name, observed, chains)
    digest = hashlib.sha256(plugin).hexdigest() if plugin is not None else None
    source = {"rules": binding, "receipt_sha256": context["receipt_sha256"], "active_trial_order": context["active"],
              "plugins": [{"name": item["name"], "bytes": item["bytes"], "sha256": item["sha256"]} for item in observed.values()],
              "builder_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "modops_source_sha256": context["doc"]["auditor"]["sha256"],
              "python_version": list(api.sys.version_info[:3]), "zlib_version": zlib.ZLIB_RUNTIME_VERSION}
    continuation = api.toolkit_sibling("admission_continuation")
    _, effective_pairs = continuation.effective_view(api, context)
    if effective_pairs:  # raw evidence of every pair seen once as its overlay, and the exact helper and source admission that proved it
        source["effective_inline_pairs"] = continuation.pair_rows(effective_pairs)
        source["effective_view_sha256"] = hashlib.sha256(Path(continuation.__file__).read_bytes()).hexdigest()
        source["effective_intent_sha256"] = context["intent"]["sha256"]
    manifest = {"schema": MANIFEST, "status": "PLANNED" if plugin is not None else "NO_CHANGE", "inputs": source,
                "output": {"name": plugin_name, "bytes": len(plugin), "sha256": digest} if plugin is not None else None,
                "details": details, "activated": False, "runtime_ready": False, "accepted": False}
    api.report().sections["semantic_patch"] = manifest
    def source_recheck():
        _, now = api.plan_input(args.patch_rules, "semantic rules")
        if now != binding or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != source["builder_source_sha256"]:
            fail(api, "INPUT_CHANGED", "rules or builder source changed")
        later = api.audit_run(args, capture=True)
        context_ok(api, later)
        if later["snapshot"] != context["snapshot"]:
            fail(api, "INPUT_CHANGED", "trial snapshot changed after field selection")
        for item in observed.values():
            raw = api.audit_read(item["path"], context["hashes"], item["bytes"], "semantic source recheck")
            if hashlib.sha256(raw).hexdigest() != item["sha256"]:
                fail(api, "SOURCE_CHANGED", item["name"] + " changed after field selection")
    source_recheck()
    if not args.execute or plugin is None:
        api.report().add("SEMANTIC_ARTIFACT_NOT_WRITTEN", "info", str(out),
                         "no selected value differs" if plugin is None else "check-only; --execute creates an isolated artifact")
        print(f"patch-trial-overrides: {manifest['status']}; no artifact directory created, no activation")
        return 0
    check_output()
    ledger = {}
    args.semantic_owned = api.tm_mkdir_owned(out, pins, ledger)
    # Failure leaves the new directory and its bytes for diagnosis. Only a final manifest is a completion marker.
    target = out / plugin_name
    identity = api.tm_write_new(target, plugin, pins)
    actual = api.audit_read(target, context["hashes"], len(plugin), "written semantic artifact")
    st = os.lstat(target)
    if (st.st_dev, st.st_ino) != identity or actual != plugin:
        fail(api, "WRITE_MISMATCH", "written artifact identity or bytes differ", "ROLLBACK_FAILED")
    source_recheck()
    check_output()
    package_outputs = []
    if getattr(args, "package", False):
        payload, catalogue = package_candidate(api, plugin_name, plugin, manifest, context)
        package_path = out / catalogue["candidates"][0]["source"]["file_name"]
        catalogue_path = out / "unreviewed-candidate.json"
        package_info = {}
        for label, path, raw in (("archive", package_path, payload),
                                 ("catalogue", catalogue_path, api.plan_json_bytes(catalogue))):
            check_output()
            file_id = api.tm_write_new(path, raw, pins)
            reread = api.audit_read(path, context["hashes"], len(raw), "written generated package " + label)
            st = os.lstat(path)
            if (st.st_dev, st.st_ino) != file_id or reread != raw:
                fail(api, "WRITE_MISMATCH", "generated package bytes or identity changed", "ROLLBACK_FAILED")
            package_info[label] = {"name": path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            package_outputs.append(path)
        manifest["package"] = package_info | {"qualification": "unreviewed", "authorizes_install": False,
                                              "integration": "review catalogue, replan and install into a separate new trial"}
        source_recheck()
        check_output()
    completed = manifest | {"status": "BUILT_UNVERIFIED", "directory_id": list(args.semantic_owned), "created_at": api.utc_now()}
    encoded = api.plan_json_bytes(completed)
    pending, marker = out / ".manifest.pending.json", out / "manifest.json"
    marker_id = api.tm_write_new(pending, encoded, pins)
    if api.audit_read(pending, context["hashes"], len(encoded), "pending artifact manifest") != encoded:
        fail(api, "WRITE_MISMATCH", "pending completion marker bytes differ", "ROLLBACK_FAILED")
    check_output()
    marker_stat = os.lstat(pending)
    if (marker_stat.st_dev, marker_stat.st_ino) != marker_id:
        fail(api, "WRITE_MISMATCH", "pending completion marker identity changed", "ROLLBACK_FAILED")
    api._acq_publish(pending, marker)  # existing exclusive publication: never replace a destination
    manifest.update(completed)
    api.report().output(target)
    api.report().output(marker)
    for package_path in package_outputs:
        api.report().output(package_path)
    api.report().human("SEMANTIC_ARTIFACT_UNACCEPTED", "isolated artifact only; resources, engine load order and runtime qualification remain open")
    print(f"patch-trial-overrides: BUILT_UNVERIFIED -> {target}; not installed, not activated, not accepted")
    return 0
