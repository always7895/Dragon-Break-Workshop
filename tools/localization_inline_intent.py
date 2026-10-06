"""Exact admission, install and audit proof of same-name inline-plugin overlays; never a general plugin-replacement waiver.

An inline-plugin overlay is a private mod that carries one receipt-known plugin under its ORIGINAL file name with only
allowlisted inline text fields changed (tools/localization_inline.py). Its admission is a distinct, narrowly typed intent:

  * admission (artifact_intake.package_inputs -> inline_inputs) derives the source plugin bytes, the queued segments and the
    expected overlay again from the receipt-bound installed source, the frozen rules and the codec, and admits an overlay only
    when it is exactly that derivation (every changed segment queued and validator-clean, nothing else changed);
  * the resulting policy (schema POLICY) names, per plugin, the exact source mod and bytes, the exact overlay mod and bytes, the
    changed-field digest and the codec/allowlist digests, and lists every exact duplicate it covers; it is bound to the reviewed
    artifact and to the explicit review, and it authorizes nothing else;
  * install-new-modlist accepts a duplicate plugin name only for exactly one such pair (source staged first, then its overlay,
    both with exactly the intent's bytes and equal header facts); before anything is published the text-only proof is run again on
    the staged bytes (prove_pair), not on the admission file's claims; the profile lists the plugin once at the source's position;
    the overlay of a proven pair takes no plugin slot of its own (additional_plugins), so the pair counts once;
  * audit-new-trial repeats the whole proof from the installed bytes and reports exactly which duplicates are intentional.

A later admission may embed this admission (tools/admission_continuation.py): install and audit of a successor trial then read the
embedded copy, check it against the same plan or receipt and prove each carried pair exactly as above, once, under the same plugin
name; a third provider, a second pair on one name or a generated mod as a pair's source fails closed.

Ordinary duplicates, competing overlays, a stale/forged/missing intent, another mod's bytes, changed headers or a changed
allowlist all fail closed. Nothing here authenticates a reviewer, grants runtime readiness or touches a profile or save.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

POLICY = "modops.generated-inline-plugin-intent.v1"
SCOPE = "separate-new-game-catalogue-and-inline-plugin-intent"
HEX = re.compile(r"[0-9a-f]{64}")
KINDS = ("interface-text", "inline-plugin")
BINDING_FIELDS = ("path", "winner", "source", "output", "encoding", "changed_fields", "queued", "fields_sha256",
                  "supported_fields_sha256", "normalized_fields", "masters", "codec_sha256", "allowlist_sha256")
FILE_FIELDS = ("path", "bytes", "sha256", "format", "source_sha256", "changed", "queued", "encoding", "normalized",
               "fields_sha256", "supported_fields_sha256")
FLAGS = ("activated", "runtime_ready", "accepted", "authorizes_install", "authorizes_live_replacement", "authorizes_save_migration",
         "review_assertions_authenticated")


def fail(api, code, message, status="FAIL"):
    raise api.ModopsError(code, message, status)


def codec_of(api):
    return api.toolkit_sibling("localization_inline")


def plugin_name(api, name):
    codec = codec_of(api)
    if not codec.plugin_name_ok(name) or len(name) > 120:
        fail(api, "INLINE_INTENT_PATH", "an inline-plugin path is not one plain plugin file name")
    return name


# ---------------------------------------------------------------- proof of one pair from actual bytes

def read_member(api, root, name, want, label):
    """The bytes of one staged or installed plugin file: the bounded, link-free, single-name, identity-stable read of the audit
    (api.audit_read, charged against a budget of exactly the expected size), which must be exactly the bytes the intent names."""
    data = api.audit_read(Path(root) / name, [want["bytes"]], want["bytes"], label)
    if len(data) != want["bytes"] or hashlib.sha256(data).hexdigest() != want["sha256"]:
        raise ValueError("the file is not the file the intent names")
    return data


def prove_pair(api, binding, source, overlay):
    """The text-only proof of one source/overlay pair from the actual bytes, never from admission-file claims: both files are the
    intent's bytes, the overlay is exactly its source with only allowlisted inline text fields changed (structure, TES4 header,
    masters, FormIDs, flags, versions, group labels, record order and every non-target subrecord; codec.inspect_overlay), and the
    changed-field, supported-field, master and allowlist digests are the admitted ones. Raises CodecError or ValueError; returns
    the inspection result."""
    codec = codec_of(api)
    for data, want in ((source, binding["source"]), (overlay, binding["output"])):
        if len(data) != want["bytes"] or hashlib.sha256(data).hexdigest() != want["sha256"]:
            raise ValueError("a plugin's bytes differ from the intent's")
    if binding["allowlist_sha256"] != codec.ALLOW_SHA256:
        raise ValueError("the supported-field allowlist differs from the admitted one")
    result = codec.inspect_overlay(source, overlay, binding["encoding"])
    scan = result["scan"]
    if (len(result["replacements"]) != binding["changed_fields"] or result["fields_sha256"] != binding["fields_sha256"] or
            result["normalized"] != binding["normalized_fields"] or codec.supported_digest(scan) != binding["supported_fields_sha256"] or
            scan.masters != binding["masters"]):
        raise ValueError("the overlay's changes differ from the admitted digests")
    return result


def additional_plugins(api, pairs, cid, plugins, files):
    """The plugins of mod `cid` that occupy a plugin slot of their own. With a loaded or checked inline intent (`pairs`: plugin name
    key -> binding) the exact bound overlay members (this mod is the binding's winner and the file is the intent's exact output
    bytes) are left out: the same-name plugin of their source already holds that slot, and the profile lists it once. This is
    only a count; the pair itself is proven by allow_duplicate / finish_install (install) and audit_plugin_order / audit_installed
    (audit), and an install or audit without a matching pair fails. Without `pairs` every plugin counts, as before."""
    if not pairs:
        return list(plugins)
    out = []
    for plugin in plugins:
        binding = pairs.get(api.name_key(plugin["name"]))
        found = files.get(plugin["name"])
        if (binding is not None and binding["winner"] == cid and found is not None and
                list(found) == [binding["output"]["bytes"], binding["output"]["sha256"]]):
            continue
        out.append(plugin)
    return out


# ---------------------------------------------------------------- shape of the policy bindings

def binding_shape(api, bindings, minimum=0):
    """Closed shape of the per-plugin bindings; raises nothing about the receipt, only about their own consistency."""
    codec = codec_of(api)

    def one(value, where):
        api._pv_obj(value, where, BINDING_FIELDS)
        plugin_name(api, value["path"])
        api._pv_id(value["winner"], where + ".winner")
        for key, limit in (("source", codec.PLUGIN_LIMIT), ("output", codec.OUTPUT_LIMIT)):
            api._pv_obj(value[key], where + "." + key, ("mod", "bytes", "sha256") if key == "source" else ("bytes", "sha256"))
            api._pv_int(value[key]["bytes"], where + "." + key + ".bytes", 24, limit)
            api._pv_str(value[key]["sha256"], where + "." + key + ".sha256", HEX)
        api._pv_id(value["source"]["mod"], where + ".source.mod")
        if value["source"]["mod"] == value["winner"]:
            fail(api, "INLINE_INTENT_SHAPE", "an overlay cannot be its own source")
        api._pv_enum(value["encoding"], where + ".encoding", tuple(codec.ENCODINGS))
        api._pv_int(value["changed_fields"], where + ".changed_fields", 1, codec.MAX_FIELDS)
        api._pv_int(value["queued"], where + ".queued", 1, 10000)
        api._pv_int(value["normalized_fields"], where + ".normalized_fields", 0, codec.MAX_FIELDS)
        for key in ("fields_sha256", "supported_fields_sha256", "codec_sha256", "allowlist_sha256"):
            api._pv_str(value[key], where + "." + key, HEX)
        api._pv_list(value["masters"], where + ".masters", codec.MAX_MASTERS, lambda m, w: plugin_name(api, m))
    api._pv_list(bindings, "inline plugin bindings", 256, one, minimum)
    keys = [api.name_key(b["path"]) for b in bindings]
    if len(set(keys)) != len(keys):
        fail(api, "INLINE_INTENT_SHAPE", "two inline-plugin bindings name the same plugin")


def check_bindings(api, bindings, mods, generated):
    """Bindings recorded by admission against the receipt of the trial that installed them: the overlay and the source are
    installed mods of this trial, the overlay is a generated candidate and the source is not, both files have exactly the
    recorded bytes, and both plugin facts agree. A stale or edited intent fails here. The bindings authorize nothing."""
    binding_shape(api, bindings)
    codec = codec_of(api)
    for binding in bindings:
        name = binding["path"]
        winner, source = binding["winner"], binding["source"]["mod"]
        if winner not in generated or winner not in mods or source not in mods or source in generated:
            fail(api, "INLINE_INTENT_SOURCE", "an inline-plugin binding names a mod outside this trial or mixes generated and source mods")
        if binding["allowlist_sha256"] != codec.ALLOW_SHA256:
            fail(api, "INLINE_INTENT_CODEC", "the supported-field allowlist changed since this intent was admitted; admit again")
        facts = []
        for cid, want in ((source, binding["source"]), (winner, binding["output"])):
            files = mods[cid]["inventory"]["files"]
            if list(files.get(name, ())) != [want["bytes"], want["sha256"]]:
                fail(api, "INLINE_INTENT_SOURCE", "an inline-plugin binding no longer matches the installed receipt inventories")
            plugins = [p for p in mods[cid].get("plugins", []) if api.name_key(p.get("name", "")) == api.name_key(name)]
            if len(plugins) != 1:
                fail(api, "INLINE_INTENT_SOURCE", "an inline-plugin binding names a plugin the receipt does not list exactly once")
            facts.append(plugins[0])
        if facts[0]["masters"] != facts[1]["masters"] or facts[0]["masters"] != binding["masters"] or \
                facts[0]["esm"] != facts[1]["esm"] or facts[0]["light"] != facts[1]["light"]:
            fail(api, "INLINE_INTENT_SOURCE", "the overlay's plugin header facts differ from its source's")


def entry_ok(api, entry, bindings):
    """Typed path rule of one policy entry: loose Interface/Translations text, or exactly a bound plugin overlay with exactly
    its provider set (the overlay winning, then its one source)."""
    api._pv_enum(entry["kind"], "inline-plugin intent kind", KINDS)
    if entry["kind"] == "interface-text":
        return api.is_translation_file(entry["path"].casefold())
    for binding in bindings:
        if binding["path"] == entry["path"]:
            wanted = [(binding["winner"], binding["output"]["bytes"], binding["output"]["sha256"]),
                      (binding["source"]["mod"], binding["source"]["bytes"], binding["source"]["sha256"])]
            actual = [(p["mod"], p["bytes"], p["sha256"]) for p in entry["providers"]]
            return entry["winner"] == binding["winner"] and actual == wanted
    return False


# ---------------------------------------------------------------- admission

def check_inline_options(api, options):
    """One closed v3 option check, before packed-interface derivation and before inline-plugin derivation.
    Canonical inline_plugins validation remains in the collector's inline_selected."""
    api._pv_obj(options, "inline-plugin options", ("inline_plugin_text", "string_source_encoding"), ("inline_plugins", "packed_interface"))
    if (options["inline_plugin_text"] is not True or options["string_source_encoding"] not in codec_of(api).ENCODINGS or
            ("packed_interface" in options and options["packed_interface"] != "skyrim-se-archive-precedence.v1")):
        fail(api, "ARTIFACT_ADMISSION_SOURCE", "inline-plugin options are not the closed explicit set")


def inline_inputs(api, reader, root, manifest, context, base, mods, rules, producer, arcs, archives, required, decisions):
    """The DISTINCT exact inline-plugin path of a v3 localization artifact. Source plugins, supported fields, queued segments and
    the expected overlay are all derived again from receipt-bound inputs, the frozen rules and the codec; the artifact is
    admitted only when every overlay is byte-for-byte (content-for-content for compressed records) that derivation."""
    codec = codec_of(api)
    options = manifest.get("options")
    check_inline_options(api, options)
    encoding = options["string_source_encoding"]
    info = producer.collect_inline(api, context, rules, options, 0)
    if manifest.get("inline_sources") != info["sources"] or manifest.get("inline_gaps") != info["gaps"]:
        fail(api, "ARTIFACT_ADMISSION_SOURCE", "inline-plugin sources or gaps differ from the receipt-bound installed bytes")

    def recheck_sources():  # repeated before publication: plugins, fields, queue and gaps must still be the same observations
        later = producer.collect_inline(api, context, rules, options, 0)
        if (later["sources"] != info["sources"] or later["gaps"] != info["gaps"] or
                [row["id"] for row in later["rows"]] != [row["id"] for row in info["rows"]]):
            fail(api, "ARTIFACT_ADMISSION_SOURCE_CHANGED", "inline-plugin source observations changed before publication")
    reader.external_rechecks.append(recheck_sources)
    by_path = {entry["path"].casefold(): entry for entry in info["sources"]}
    api._pv_list(manifest.get("inline_files"), "inline plugin output files", 256, lambda v, w: api._pv_obj(v, w, FILE_FIELDS))
    inputs = manifest["inputs"]
    outputs = {}
    for item in manifest["inline_files"]:
        name = plugin_name(api, item["path"])
        low = name.casefold()
        entry = by_path.get(low)
        if (entry is None or entry["state"] != "QUEUED" or low in outputs or low not in info["plugins"] or
                item["format"] != codec.FORMAT or item["encoding"] != encoding or item["source_sha256"] != entry["sha256"] or
                item["supported_fields_sha256"] != entry["supported_fields_sha256"]):
            fail(api, "ARTIFACT_ADMISSION_SOURCE", "inline-plugin output has no queued, uniquely bound source plugin")
        rights = base[entry["candidate"]]["rights"]
        if rights["modify"] != "allowed" or rights["translate"] != "allowed" or not rights["evidence"]:
            fail(api, "ARTIFACT_ADMISSION_RIGHTS", "upstream modification/translation rights cannot be supplied by generated-package review",
                 "NEEDS_HUMAN")
        raw = reader.bound(root, {"name": name, "bytes": item["bytes"], "sha256": item["sha256"]})
        plugin = info["plugins"][low]
        try:
            result = codec.inspect_overlay(plugin["raw"], raw, encoding)
            targets, touched = {}, set()
            for field, new_text in result["changed"]:
                old_segments, old_separators = codec.split_lines(field.text)
                new_segments, new_separators = codec.split_lines(new_text)
                if old_separators != new_separators or len(old_segments) != len(new_segments):
                    fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "a changed field has other line framing than its source")
                for number, (before, after) in enumerate(zip(old_segments, new_segments)):
                    key = codec.row_key(field, number)
                    queued = plugin["queued"].get(key)
                    if queued is None:
                        if before != after:
                            fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "an unqueued segment of a changed field was changed")
                        continue
                    escaped = codec.escape_line(after)
                    if (before == after or api.validate_translation(queued, escaped, rules) or
                            codec.control_tokens(queued) != codec.control_tokens(escaped)):
                        fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "a queued segment is unchanged or no longer satisfies the frozen deterministic translation rules")
                    targets[key] = after
                    touched.add(codec.field_key(field))
                if codec.field_key(field) not in touched:
                    fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "a field changed without any queued translation")
            if set(targets) != set(plugin["queued"]) or len(targets) != entry["queued"]:
                fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "the overlay does not change exactly the queued segments")
            rebuilt, replacements = codec.apply_targets(plugin["scan"], targets)
            if not codec.same_content(rebuilt, raw) or replacements != result["replacements"]:
                fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "the overlay differs from the permitted frozen-source rebuild")
        except (codec.CodecError, UnicodeError) as exc:
            fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "inline-plugin overlay is not the exact permitted rebuild: " + getattr(exc, "code", "ENCODING"))
        if (item["changed"] != len(result["replacements"]) or item["queued"] != len(targets) or item["fields_sha256"] != result["fields_sha256"]
                or item["normalized"] != result["normalized"] or item["normalized"] != entry["normalized_fields"]
                or entry["queued"] != len(targets)):
            fail(api, "ARTIFACT_ADMISSION_TRANSLATION", "the overlay's change counts or digests differ from the queue's derivation")
        outputs[low] = (name, raw, entry, result)
    if set(outputs) != {low for low, entry in by_path.items() if entry["state"] == "QUEUED"}:
        fail(api, "ARTIFACT_ADMISSION_SOURCE", "inline-plugin outputs do not cover every queued plugin")
    covered = set()
    for arc in arcs:
        source_id, cid = arc["source_candidate"], arc["candidate"]
        if source_id not in mods or arc["source_version"] != base[source_id]["version"] or arc["source_archive_sha256"] != base[source_id]["source"]["sha256"]:
            fail(api, "ARTIFACT_ADMISSION_SOURCE", "package source version/archive differs")
        api._pv_list(arc["members"], "inline-plugin archive members", 256, lambda v, w: plugin_name(api, v), 1)
        names = arc["members"]
        if len(names) != len({n.casefold() for n in names}):
            fail(api, "ARTIFACT_ADMISSION_SOURCE", "duplicate package members")
        required[cid] = {source_id}
        for member in names:
            low = member.casefold()
            if low not in outputs or outputs[low][0] != member or outputs[low][2]["candidate"] != source_id or low in covered:
                fail(api, "ARTIFACT_ADMISSION_SOURCE", "package membership mixes or duplicates inline-plugin providers")
            covered.add(low)
            name, raw, entry, result = outputs[low]
            output = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            source = {"mod": source_id, "bytes": entry["bytes"], "sha256": entry["sha256"]}
            decisions.append({"path": name, "winner": cid, "kind": "inline-plugin",
                              "providers": [{"mod": cid, **output}, {k: source[k] for k in ("mod", "bytes", "sha256")}]})
            reader.inline_bindings.append({
                "path": name, "winner": cid, "source": source, "output": output, "encoding": encoding,
                "changed_fields": len(result["replacements"]), "queued": entry["queued"], "fields_sha256": result["fields_sha256"],
                "supported_fields_sha256": entry["supported_fields_sha256"], "normalized_fields": result["normalized"],
                "masters": list(entry["masters"]), "codec_sha256": inputs["inline_codec_sha256"], "allowlist_sha256": codec.ALLOW_SHA256})
        archives.append((arc, {n: outputs[n.casefold()][1] for n in names}, source_id))
    if covered != set(outputs):
        fail(api, "ARTIFACT_ADMISSION_SOURCE", "inline-plugin archives do not cover the complete queued overlay")
    reader.inline_bindings.sort(key=lambda binding: binding["path"].casefold())


# ---------------------------------------------------------------- install

def declared_bindings(api, doc):
    """The inline-plugin bindings one admission document declares, shape-checked and equal to its policy's own copy; empty when that
    document's intent is another kind (it then must carry no inline-plugin bindings at all)."""
    policy, bindings = doc.get("loose_policy"), doc.get("inline_plugin_bindings")
    if not isinstance(policy, dict) or policy.get("schema") != POLICY:
        if bindings is not None:
            fail(api, "INSTALL_INLINE_INTENT_SCOPE", "an admission carries inline-plugin bindings without an inline-plugin intent")
        return []
    if policy.get("runtime_ready") is not False or policy.get("accepted") is not False:
        fail(api, "INSTALL_INLINE_INTENT_SCOPE", "an inline-plugin intent claims runtime readiness or acceptance")
    binding_shape(api, bindings)
    if policy.get("inline_plugins") != bindings:
        fail(api, "INSTALL_INLINE_INTENT_SCOPE", "the policy and the admission's inline-plugin bindings differ")
    return bindings


def load_install_intent(api, args, ctx):
    """The intent install-new-modlist may use for duplicate plugin names: exactly the inline-plugin pairs of an ADMITTED admission that
    binds this plan's catalogue and request, its selection, folder names and generated archives, and of every earlier admission it
    embeds (a continuation; each embedded document is checked against this same plan, never trusted as a verdict). A missing, forged,
    stale or foreign intent never reaches here with any effect: without one every duplicate plugin name still refuses the install."""
    intake = api.toolkit_sibling("artifact_intake")
    continuation = api.toolkit_sibling("admission_continuation")
    doc, binding = api.plan_input(args.admission, "install admission intent")
    if (not isinstance(doc, dict) or doc.get("schema") != intake.SCHEMA or doc.get("status") != "ADMITTED" or
            doc.get("scope") != "separate-new-game-trial" or any(doc.get(flag) is not False for flag in FLAGS)):
        fail(api, "INSTALL_INLINE_INTENT_SCOPE", "--admission is not an ADMITTED separate-trial admission without install/runtime authority")
    own_bindings = declared_bindings(api, doc)
    api._pv_list(doc.get("files"), "admission outputs", 2, lambda v, w: api._pv_obj(v, w, ("name", "bytes", "sha256")), 2)
    named = {item["name"]: item for item in doc["files"]}
    if (set(named) != {"catalogue.json", "request.json"} or named["catalogue.json"]["sha256"] != ctx.bindings["candidates"]["sha256"] or
            named["request.json"]["sha256"] != ctx.bindings["request"]["sha256"]):
        fail(api, "INSTALL_INLINE_INTENT_SOURCE", "the plan was not made from this admission's catalogue and request")
    ids = set(ctx.plan["install_order"])
    api._pv_list(doc.get("selected_ids"), "admitted selection", 5000, api._pv_id, 1)
    if set(doc["selected_ids"]) != ids:
        fail(api, "INSTALL_INLINE_INTENT_SOURCE", "the admission does not cover exactly this plan's selection")
    api._pv_list(doc.get("folders"), "admitted folders", 5000, lambda v, w: api._pv_obj(v, w, ("id", "before", "after")), 1)
    folders = {item["id"]: item["after"] for item in doc["folders"]}
    if len(folders) != len(doc["folders"]) or set(folders) != ids or any(folders[cid] != ctx.cands[cid]["name"] for cid in ids):
        fail(api, "INSTALL_INLINE_INTENT_SOURCE", "the admission's folder namespace differs from this plan")
    api._pv_list(doc.get("archives"), "admitted archives", 256, lambda v, w: None, 1)
    inputs = {item["id"]: item for item in ctx.plan["install_inputs"]}
    generated = set()
    for arc in doc["archives"]:
        item = inputs.get(arc.get("candidate"))
        if item is None or item["archive"] != arc.get("name") or item["sha256"] != arc.get("sha256") or arc["candidate"] in generated:
            fail(api, "INSTALL_INLINE_INTENT_SOURCE", "a generated archive differs from this plan's")
        generated.add(arc["candidate"])
    chain = continuation.install_documents(api, doc, args.admission)
    inputs_doc = doc.get("inputs")
    declared = inputs_doc.get("source_admission") if isinstance(inputs_doc, dict) else None
    if bool(chain) != (declared is not None) or (chain and (not isinstance(declared, dict) or declared.get("sha256") != chain[-1]["sha256"])):
        fail(api, "INSTALL_INLINE_INTENT_SCOPE", "the admission's source-admission binding and its continuation block must come together and agree")
    everyone, prior, parts = set(generated), set(), []
    for comp in chain:  # an embedded admission is an earlier, exact part of this plan: its selection, its archives, nothing else
        cdoc = comp["doc"]
        api._pv_list(cdoc.get("selected_ids"), "embedded admitted selection", 5000, api._pv_id, 1)
        selected = set(cdoc["selected_ids"])
        if not (prior <= selected <= ids) or not comp["generated"] <= selected or everyone & comp["generated"]:
            fail(api, "INSTALL_INLINE_INTENT_SOURCE", "an embedded admission is not an earlier part of this plan's selection")
        for arc in cdoc["archives"]:
            item = inputs.get(arc.get("candidate"))
            if item is None or item["archive"] != arc.get("name") or item["sha256"] != arc.get("sha256"):
                fail(api, "INSTALL_INLINE_INTENT_SOURCE", "a generated archive of an embedded admission differs from this plan's")
        everyone |= comp["generated"]
        prior = selected
        parts.append((declared_bindings(api, cdoc), comp["generated"]))
    parts.append((own_bindings, generated))
    if not any(found for found, _ in parts):
        fail(api, "INSTALL_INLINE_INTENT_SCOPE", "--admission carries no inline-plugin intent; another admission kind cannot permit duplicate plugins")
    plugins = {}
    for found, part_generated in parts:
        for item in found:
            if item["winner"] not in part_generated or item["source"]["mod"] not in ids or item["source"]["mod"] in everyone:
                fail(api, "INSTALL_INLINE_INTENT_SOURCE", "an inline-plugin binding names a mod outside this plan or mixes generated and source mods")
            if item["allowlist_sha256"] != codec_of(api).ALLOW_SHA256:
                fail(api, "INSTALL_INLINE_INTENT_CODEC", "the supported-field allowlist changed since admission; admit again")
            key = api.name_key(item["path"])
            if key in plugins:
                fail(api, "INSTALL_INLINE_INTENT_SOURCE", "two admissions of the chain bind the same plugin name")
            plugins[key] = item
    return {"path": str(args.admission), "sha256": binding["sha256"], "plugins": plugins, "matched": set(),
            "members": [(str(comp["path"]), comp["sha256"]) for comp in chain]}


def allow_duplicate(api, inline, plugin, old, new, by_id):
    """True when `new` (a staged mod) holds exactly the intent's overlay of the plugin that `old` (the row already placed)
    holds as its source: source first, both files with exactly the intent's bytes, equal header facts. Another provider of
    a covered name is a hard failure (a competing overlay), never a second permission."""
    key = api.name_key(plugin["name"])
    binding = inline["plugins"].get(key)
    if binding is None:
        return False
    if old["cid"] != binding["source"]["mod"] or new["id"] != binding["winner"]:
        fail(api, "INSTALL_INLINE_COMPETING", f"{plugin['name']} is provided by {old['cid']} and {new['id']}, not by exactly the reviewed "
             "source and its overlay (in that install order)")
    facts = []
    for cid, want in ((old["cid"], binding["source"]), (new["id"], binding["output"])):
        staged = by_id[cid]
        found = staged["inventory"]["files"].get(binding["path"])
        if found is None or list(found) != [want["bytes"], want["sha256"]]:
            fail(api, "INSTALL_INLINE_BYTES", f"{binding['path']} in {cid} is not the byte-exact plugin the inline intent names")
        rows = [p for p in staged["plugins"] if api.name_key(p["name"]) == key]
        if len(rows) != 1:
            fail(api, "INSTALL_INLINE_BYTES", f"{binding['path']} is not listed exactly once among {cid}'s plugins")
        facts.append(rows[0])
    if any(facts[0][k] != facts[1][k] for k in ("masters", "esm", "light")):
        fail(api, "INSTALL_INLINE_BYTES", f"the overlay's {binding['path']} has other header facts than its source")
    # Before anything is published: the text-only proof again on the actual staged bytes (the admission file's byte bindings and
    # digests are claims of an unauthenticated document until the bytes themselves show them)
    codec = codec_of(api)
    try:
        raws = [read_member(api, by_id[cid]["stage"], binding["path"], want, "inline plugin " + binding["path"])
                for cid, want in ((old["cid"], binding["source"]), (new["id"], binding["output"]))]
        prove_pair(api, binding, raws[0], raws[1])
    except (codec.CodecError, ValueError, OSError, api._AuditShape, api._AuditChanged, api.ModopsError) as exc:
        fail(api, "INSTALL_INLINE_PROOF", f"the overlay of {binding['path']} is not provably its source with only allowlisted inline text "
             "changed (" + getattr(exc, "code", type(exc).__name__) + ": " + str(exc)[:160] + "); nothing is published")
    inline["matched"].add(key)
    return True


def finish_install(api, inline):
    if inline is not None and inline["matched"] != set(inline["plugins"]):
        fail(api, "INSTALL_INLINE_UNMATCHED", "the inline intent names plugins the installed set does not duplicate exactly: "
             + ", ".join(sorted(inline["plugins"][k]["path"] for k in set(inline["plugins"]) - inline["matched"])[:6]))


# ---------------------------------------------------------------- audit

def audit_installed(api, intent, verified, hashes, notes, doc):
    """The whole proof again from the installed bytes of the trial: both plugin files are the intent's exact bytes, the overlay
    changes nothing but supported inline text fields (structure, headers, order, every non-target subrecord), the changed-field,
    supported-field and master digests are the admitted ones. Reports exactly which duplicate plugins are intentional."""
    codec = codec_of(api)
    by_id = {v["id"]: v for v in verified}
    shown, proven = [], set()
    for binding in intent["inline"]:
        name = binding["path"]
        try:
            raws = []
            for cid, want in ((binding["source"]["mod"], binding["source"]), (binding["winner"], binding["output"])):
                mod = by_id[cid]
                size, digest = mod["inventory"][name]
                if [size, digest] != [want["bytes"], want["sha256"]]:
                    raise ValueError("the installed file is not the file the intent names")
                data = api.audit_read_verified(mod["path"].parent.parent, mod["path"], mod["dir_id"], name,
                                               hashes, size, "inline plugin " + name)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("the installed file differs from its verified inventory")
                raws.append(data)
            prove_pair(api, binding, raws[0], raws[1])
        except (codec.CodecError, ValueError, KeyError, OSError, api._AuditShape, api._AuditChanged) as exc:
            notes.error("AUDIT_INLINE_PLUGIN_PROOF", name, "the inline-plugin overlay is not provably the admitted one: "
                        + getattr(exc, "code", type(exc).__name__) + ": " + str(exc)[:160])
            continue
        proven.add(api.name_key(name))
        shown.append({"plugin": name, "source": binding["source"]["mod"], "overlay": binding["winner"],
                      "changed_fields": binding["changed_fields"], "fields_sha256": binding["fields_sha256"]})
    doc["inline_plugins"] = {"intentional_duplicates": shown, "verified_from_installed_bytes": len(shown) == len(intent["inline"]),
                             "runtime_ready": False,
                             "note": "only these exact same-name plugin pairs are intentional; the overlay of each proven pair takes no plugin "
                                     "slot of its own and its records stand for the plugin in the record projection; game/VFS rendering of "
                                     "UTF-8 inline text, later overrides of translated records and runtime behavior are not established"}
    return proven
