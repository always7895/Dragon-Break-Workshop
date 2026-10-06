"""Bounded, typed continuation of verified generated-artifact admissions; never a generic trusted parent and never a waiver.

A trial that was installed from an admission carries that admission's reviewed, byte-proven intent (same-name inline-plugin
pairs, generated translation tables, string tables, native behavior files). An admission made FROM such a trial, and the
installation and audit of its successor trial, must carry that intent forward or stop. This module holds the parts that are the
same for every intent family and adds no authority of its own:

  * the chain: an admission document may embed a `continuation` block that names the exact earlier admission documents (each a
    complete modops.generated-artifact-admission.v1 manifest, copied byte for byte into the successor's private bundle under
    continuation/<index>-<sha16>.json) and the exact private package archives of every generated candidate they admitted. Nothing in
    the block is a verdict: every component is validated again, with its own kind-specific validators, against the installed bytes of
    the trial that is audited (artifact_intake.audit_loose_intent) or against the plan and staged bytes of the install
    (localization_inline_intent.load_install_intent). The chain is linear, hash-chained, bounded and acyclic by construction;
  * the effective plugin view: a plugin name provided by exactly one byte-proven inline-plugin pair is seen once, as its overlay,
    with the pair kept as raw evidence (effective_view); an unproven, third-provider or competing duplicate stays a duplicate;
  * the native guard: an earlier native output never survives a later change of the generator's inputs by assertion; a mod added
    after it that can change those inputs makes the audit fail until the output is generated and reviewed again;
  * the successor: what an admission over a trial with generated candidates must add to its own output (the chain, the exact
    package bytes, same-target and native-input checks) or refuse (successor).

A package above PACKAGE_LIMIT is carried only when it is the native archive of a native admission component whose native source
the same audit fully rechecked (native_admission.carry_descriptor): it never goes through the ordinary reader, it is proven with
the streaming native_archive.verify, copied by the shared publisher as a separate typed bounded copy and recorded in a v2 block
(`native_packages`, with the code that proved it); every other package keeps the v1 block and its 16 MiB bound exactly. This is an
exact private copy of an existing archive, not evidence migration, a rights grant or a native format/runtime verdict: the original
native evidence and artifact folders stay required. What the destination and report guards protect is exactly what a source
admission's own native bindings name (native_protection): the original artifact folder (`local_archive_root`) with its manifest and archive,
the execution-evidence files and the execution folder that holds the generation root marker; any other folder is not protected.

Review declarations stay explicit owner/controller inputs, not authenticated signatures and not runtime verdicts.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from pathlib import Path

SCHEMA = "modops.admission-continuation.v1"
SCHEMA_NATIVE = "modops.admission-continuation.v2"  # v1 plus typed `native_packages` and the `proof` of the code that carried them
MAX_CHAIN = 7                    # earlier admissions one document may carry; the document itself is the eighth
MEMBER_LIMIT = 16 << 20          # one embedded admission document
PACKAGE_LIMIT = 16 << 20         # one retained private package archive (the admission reader's own per-input bound)
MAX_PACKAGES = 64
PROOF_KEYS = ("modops_sha256", "continuation_sha256", "native_admission_sha256", "native_archive_sha256", "publisher_sha256")
HEX = re.compile(r"[0-9a-f]{64}")
KINDS = ("none", "tables", "string-table", "inline-plugin", "native")
RESERVED = frozenset(("catalogue.json", "request.json", "manifest.json", ".manifest.pending.json"))
BUNDLE_INPUTS = ("catalogue.json", "request.json")  # the fixed input files a producer writes beside the admission document itself
NATIVE_PREFIXES = ("nemesis_engine/", "pandora_engine/")
NATIVE_HITS_SHOWN = 6
NATIVE_GUARD_BINDINGS = 32       # native byte bindings read per admission document by the guards (recheck_bindings' own bound)


def fail(api, code, message, status="FAIL"):
    raise api.ModopsError("ADMISSION_CONTINUATION_" + code, message, status)


def member_name(index, digest):
    return "continuation/" + str(index) + "-" + digest[:16] + ".json"


def policy_kind(api, doc):
    """The intent family one admission document declares: native bindings, or its loose-policy schema, or none."""
    intake = api.toolkit_sibling("artifact_intake")
    if not isinstance(doc, dict):
        fail(api, "MEMBER_SHAPE", "an admission document is not an object")
    if "native_bindings" in doc or "native_candidate_review" in doc:
        return "native"
    policy = doc.get("loose_policy")
    if policy is None or policy == {}:  # a catalogue-only admission writes an empty policy
        return "none"
    if not isinstance(policy, dict):
        fail(api, "KIND", "an embedded admission's loose policy is not an object")
    schema = policy.get("schema")
    if not isinstance(schema, str):  # never look an unhashable or non-string schema up
        fail(api, "KIND", "an embedded admission's loose-policy schema is not a string")
    kinds = {"modops.generated-loose-intent.v1": "tables", intake.STRING_POLICY: "string-table", intake.INLINE_POLICY: "inline-plugin",
             api.toolkit_sibling("native_intent").SCHEMA: "native"}
    kind = kinds.get(schema)
    if kind is None:
        fail(api, "KIND", "an embedded admission declares a loose-policy kind this toolkit does not model")
    return kind


# ---------------------------------------------------------------- the chain

def block_shape(api, block):
    """Closed shape of one continuation block; says nothing about any byte."""
    intake = api.toolkit_sibling("artifact_intake")
    api._pv_obj(block, "admission continuation", ("schema",), ("components", "packages", "native_packages", "proof"))
    api._pv_enum(block["schema"], "admission continuation.schema", (SCHEMA, SCHEMA_NATIVE))
    typed = block["schema"] == SCHEMA_NATIVE  # only the v2 block may carry native_packages and proof; v1 keeps its closed shape
    api._pv_obj(block, "admission continuation", ("schema", "components", "packages") + (("native_packages", "proof") if typed else ()))
    native = api.toolkit_sibling("native_admission")
    cap = api.toolkit_sibling("native_archive").MAX_ARCHIVE_BYTES

    def component(row, where):
        api._pv_obj(row, where, ("index", "member", "bytes", "sha256", "policy", "generated"))
        api._pv_int(row["index"], where + ".index", 0, MAX_CHAIN - 1)
        api._pv_int(row["bytes"], where + ".bytes", 1, MEMBER_LIMIT)
        api._pv_str(row["sha256"], where + ".sha256", HEX)
        api._pv_enum(row["policy"], where + ".policy", KINDS)
        api._pv_list(row["generated"], where + ".generated", 256, api._pv_id, 1)
        if row["generated"] != sorted(row["generated"]) or row["member"] != member_name(row["index"], row["sha256"]):
            fail(api, "SHAPE", "a continuation component is not in canonical order or names another member")

    def package(row, where):
        api._pv_obj(row, where, ("candidate", "name", "bytes", "sha256"))
        api._pv_id(row["candidate"], where + ".candidate")
        parts = intake.relative(api, row["name"])
        if len(parts) != 1 or not row["name"].lower().endswith(".zip") or row["name"].casefold() in RESERVED:
            fail(api, "SHAPE", "a retained package must be one plain .zip directly in the bundle")
        api._pv_int(row["bytes"], where + ".bytes", 1, PACKAGE_LIMIT)
        api._pv_str(row["sha256"], where + ".sha256", HEX)
    api._pv_list(block["components"], "admission continuation.components", MAX_CHAIN, component, 1)
    if [row["index"] for row in block["components"]] != list(range(len(block["components"]))):
        fail(api, "SHAPE", "continuation components are not numbered in order")
    def typed_package(row, where):
        api._pv_obj(row, where, ("candidate", "name", "bytes", "sha256", "type", "component", "members_sha256"))
        api._pv_id(row["candidate"], where + ".candidate")
        parts = intake.relative(api, row["name"])
        if len(parts) != 1 or not row["name"].lower().endswith(".zip") or row["name"].casefold() in RESERVED:
            fail(api, "SHAPE", "a retained native package must be one plain .zip directly in the bundle")
        api._pv_enum(row["type"], where + ".type", (native.CARRY_TYPE,))
        api._pv_int(row["bytes"], where + ".bytes", PACKAGE_LIMIT + 1, cap)  # exactly the sizes the ordinary rows cannot hold
        api._pv_str(row["sha256"], where + ".sha256", HEX)
        api._pv_str(row["members_sha256"], where + ".members_sha256", HEX)
        api._pv_int(row["component"], where + ".component", 0, MAX_CHAIN - 1)
    api._pv_list(block["packages"], "admission continuation.packages", MAX_PACKAGES, package, 0 if typed else 1)
    rows = list(block["packages"])
    if typed:
        api._pv_list(block["native_packages"], "admission continuation.native_packages", native.CARRY_MAX, typed_package, 1)
        api._pv_obj(block["proof"], "admission continuation.proof", PROOF_KEYS)
        for key in PROOF_KEYS:
            api._pv_str(block["proof"][key], "admission continuation.proof." + key, HEX)
        for row in block["native_packages"]:
            owner = block["components"][row["component"]] if row["component"] < len(block["components"]) else None
            if owner is None or owner["policy"] != "native" or row["candidate"] not in owner["generated"]:
                fail(api, "SHAPE", "a retained native package is not owned by a native component that generated its candidate")
        if sum(row["bytes"] for row in block["native_packages"]) > native.CARRY_TOTAL:
            fail(api, "SHAPE", "the retained native packages exceed their separate " + str(native.CARRY_TOTAL >> 30) + " GiB aggregate bound")
        rows += block["native_packages"]
    if (len({row["name"].casefold() for row in rows}) != len(rows) or
            len({row["candidate"] for row in rows}) != len(rows)):
        fail(api, "SHAPE", "continuation packages repeat a candidate or an archive name")


def archive_rows(api, doc, where):
    """The generated archive rows of one admission document (the trial's own or an embedded one), type and shape checked before any
    row is hashed, put in a set or looked up: candidate id, plain name, integer size (a bool is not one), hex digest and the
    dependency list. Checks nothing about any byte or any installed mod; returns the rows."""
    arcs = doc.get("archives") if isinstance(doc, dict) else None
    if not isinstance(arcs, list) or not 1 <= len(arcs) <= 256 or not all(isinstance(arc, dict) for arc in arcs):
        fail(api, "MEMBER_SHAPE", where + " lists no bounded set of generated archive objects")

    def dependency(row, label):
        api._pv_obj(row, label, ("id", "version", "archive_sha256"))
        api._pv_id(row["id"], label + ".id")
        api._pv_str(row["version"], label + ".version")
        api._pv_str(row["archive_sha256"], label + ".archive_sha256", HEX)
    for arc in arcs:
        api._pv_id(arc.get("candidate"), where + " archive candidate")
        api._pv_str(arc.get("name"), where + " archive name", limit=2048)
        api._pv_int(arc.get("bytes"), where + " archive bytes", 1, 1 << 40)
        api._pv_str(arc.get("sha256"), where + " archive sha256", HEX)
        api._pv_list(arc.get("required_sources"), where + " archive sources", 5000, dependency, 1)
    return arcs


def load_chain(api, doc, doc_path, budget, pins):
    """The earlier admissions an admission document embeds, oldest first: every member is a plain, link-free file of the
    document's own bundle with exactly the recorded bytes, parses as one admission document in the closed scope, declares the
    kind and generated candidates the block says, and itself embeds exactly the components before it. Returns [] for a document
    without a continuation block. `budget` is a charged byte budget list, `pins` collects the pinned folders. Type-specific
    validation of every component is the caller's, with the original validators."""
    block = doc.get("continuation")
    if block is None:
        return []
    block_shape(api, block)
    intake = api.toolkit_sibling("artifact_intake")
    base = Path(doc_path).absolute().parent
    comps, shas, generated_seen, expected_packages, expected_native = [], [], set(), set(), set()
    for row in block["components"]:
        path = base.joinpath(*intake.relative(api, row["member"]))
        for parent in reversed(list(path.parents)):
            api.tm_pin_existing(parent, pins)
        raw, identity = api.tm_plain_file(path, MEMBER_LIMIT, "admission continuation member", budget)
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            fail(api, "MEMBER_CHANGED", "an embedded admission no longer has the recorded bytes: " + row["member"])
        component, _ = api.plan_input(path, "admission continuation member", data=raw)
        if not isinstance(component, dict):
            fail(api, "MEMBER_SHAPE", "an embedded admission is not an object: " + row["member"])
        intake.scope(api, component)
        api.report().inputs[str(path)] = row["sha256"]
        generated = []
        arcs = archive_rows(api, component, "an embedded admission")
        kind = policy_kind(api, component)
        for arc in arcs:
            if arc["bytes"] > PACKAGE_LIMIT:  # a typed limit, not a later "packages differ"; only a native archive may be above it
                if kind != "native" or not native_row(api, component, arc):
                    fail(api, "PACKAGE_UNSUPPORTED", "an embedded admission lists a package above the " + str(PACKAGE_LIMIT >> 20) + " MiB bound ("
                         + arc["candidate"] + ") that is not the bounded native archive of a native admission; continuation over it is not "
                         "supported by this toolkit and nothing is regenerated or skipped", "NEEDS_HUMAN")
                expected_native.add((arc["candidate"], arc["name"], arc["bytes"], arc["sha256"], row["index"]))
            else:
                expected_packages.add(tuple(arc[key] for key in ("candidate", "name", "bytes", "sha256")))
            generated.append(arc["candidate"])
        if len(set(generated)) != len(generated) or sorted(generated) != row["generated"] or kind != row["policy"]:
            fail(api, "MEMBER_SHAPE", "an embedded admission is not the kind or generated set its component row declares")
        if generated_seen & set(generated):
            fail(api, "OVERLAP", "two admissions of the chain admit the same generated candidate")
        generated_seen |= set(generated)
        if row["sha256"] in shas:
            fail(api, "CYCLE", "an admission appears twice in its own chain")
        shas.append(row["sha256"])
        comps.append({"index": row["index"], "member": row["member"], "path": path, "raw": raw, "identity": identity, "bytes": len(raw),
                      "sha256": row["sha256"], "doc": component, "policy": kind, "generated": set(generated)})
    for index, comp in enumerate(comps):  # each document embeds exactly the components before it, so the chain is linear
        inner = comp["doc"].get("continuation")
        if inner is None:
            if index:
                fail(api, "CHAIN", "an embedded admission after the first has no continuation of its own")
            continue
        block_shape(api, inner)
        if [row["sha256"] for row in inner["components"]] != shas[:index] or \
                [row["member"] for row in inner["components"]] != [c["member"] for c in comps[:index]]:
            fail(api, "CHAIN", "an embedded admission does not embed exactly the components before it")
    declared = {tuple(row[key] for key in ("candidate", "name", "bytes", "sha256")) for row in block["packages"]}
    if declared != expected_packages:
        fail(api, "PACKAGES", "the retained packages are not exactly the generated archives of the embedded admissions")
    declared_native = {tuple(row[key] for key in ("candidate", "name", "bytes", "sha256", "component")) for row in block.get("native_packages", ())}
    if declared_native != expected_native:
        fail(api, "PACKAGES", "the retained native packages are not exactly the native archives above the " + str(PACKAGE_LIMIT >> 20) +
             " MiB bound of the embedded admissions (a v1 continuation block cannot carry one)")
    return comps


def native_row(api, doc, arc):
    """Whether one large archive row of an embedded admission is, by the document's own typed facts, the one bounded native archive
    of a native admission: one archive row named generated-native.zip whose recorded native archive binding has the same bytes and
    SHA256 and a path of that name, within the verifier's fixed archive bound. Cheap shape only; the type authority is the audit's
    rechecked native source (native_admission.carry_descriptor), and nothing here reads a byte."""
    bindings = doc.get("native_bindings")
    bound = [item for item in bindings if isinstance(item, dict) and item.get("kind") == "archive"] if isinstance(bindings, list) else []
    return (isinstance(doc.get("native_candidate_review"), dict) and len(doc["archives"]) == 1 and len(bound) == 1 and
            arc["name"] == "generated-native.zip" and arc["bytes"] <= api.toolkit_sibling("native_archive").MAX_ARCHIVE_BYTES and
            bound[0].get("bytes") == arc["bytes"] and bound[0].get("sha256") == arc["sha256"] and isinstance(bound[0].get("path"), str) and
            Path(bound[0]["path"]).name == arc["name"])


def install_documents(api, doc, doc_path):
    """The embedded admissions of one document at install time, with fresh bounded budget and pins."""
    if doc.get("continuation") is None:
        return []
    budget = [(MAX_CHAIN + 1) * MEMBER_LIMIT]
    return load_chain(api, doc, doc_path, budget, [])


def native_protection(api, candidate):
    """(files, roots) that one admission document's own native facts name as the original, immutable native inputs: the artifact
    folder `local_archive_root` (a root) with its manifest.json, the archive binding, every execution-evidence binding, and the
    execution folder, derived only from the binding of the generation root marker (the one place recheck_bindings pins it). Nothing
    broader is inferred: no parent of an evidence file other than that marker's folder, and no folder a binding does not name. Read
    leniently and per entry, so one malformed row never unprotects the valid ones; strict consumers still reject invalid metadata and
    this grants no type authority. A relative, unordinary or filesystem-root path is skipped, never guessed."""
    files, roots = [], []
    bindings = candidate.get("native_bindings") if isinstance(candidate, dict) else None
    if not isinstance(bindings, list):
        return files, roots

    def specific(text):
        if not isinstance(text, str) or not text or "\x00" in text or api._plan_path_spelling(text) or not Path(text).is_absolute():
            return None
        path = Path(text)
        return None if path.parent == path else path  # never protect (or name) a whole drive or share
    root = specific(candidate.get("local_archive_root"))
    if root is not None:
        roots.append(("original native artifact folder of an admission in the source chain", root))
        files.append(root / "manifest.json")
    for item in bindings[:NATIVE_GUARD_BINDINGS]:
        path = specific(item.get("path")) if isinstance(item, dict) else None
        if path is None or item.get("kind") not in ("archive", "execution-evidence"):
            continue
        files.append(path)
        if item["kind"] == "execution-evidence" and path.name == api.GENERATION_MARKER_NAME and specific(str(path.parent)) is not None:
            roots.append(("original native execution folder of an admission in the source chain", path.parent))
    return files, roots


def guard_inputs(api, args):
    """(argument names, protected roots) of the source admission's bundle for the destination guards: its folder, the fixed
    catalogue.json and request.json the producer writes beside the admission document, every embedded member and every retained
    package, and, for every native admission of the chain (its own and the embedded ones, small or large archive), the original
    native files and folders of native_protection, so no output or report can land on any of them. Only the files the bundle names are
    inputs, never the folder as a whole. Lenient on purpose: a source admission that cannot be read here still names its fixed
    catalogue.json and request.json; it fails strictly where it is read for real, and only the error-stage report, checked against
    these rows, can still be published."""
    admission = getattr(args, "admission", None)
    if not admission:
        return [], []
    base = Path(admission).absolute().parent
    names, roots, native_files = [], [("source admission bundle", base)], []
    fixed = [base / name for name in BUNDLE_INPUTS]  # bound inputs of the bundle itself, named without being read here
    def note_native(candidate):
        files, found = native_protection(api, candidate)
        native_files.extend(files)
        roots.extend(found)
    paths = []
    try:
        doc, _ = api.plan_input(admission, "source admission (destination guard)")
        block = doc.get("continuation") if isinstance(doc, dict) else None
        intake = api.toolkit_sibling("artifact_intake")
        note_native(doc)
        if isinstance(block, dict):
            for key, field in (("components", "member"), ("packages", "name"), ("native_packages", "name")):
                rows = block.get(key)
                for row in rows[:256] if isinstance(rows, list) else ():
                    if isinstance(row, dict) and isinstance(row.get(field), str):
                        try:  # one malformed row must not unprotect the others
                            path = base.joinpath(*intake.relative(api, row[field]))
                        except api.ModopsError:
                            continue
                        paths.append(path)
                        if key == "components" and len(paths) <= MAX_CHAIN:
                            try:  # lenient: an embedded native admission names the original folder the same way
                                note_native(api.plan_input(path, "embedded admission (destination guard)")[0])
                            except (api.ModopsError, OSError, ValueError):
                                continue
    except api.ModopsError:
        paths = []  # the fixed rows are named without reading the source, so a failed initial read still protects them
    for prefix, found in (("admission_bundle_", fixed + paths[:256]), ("admission_native_", native_files[:(MAX_CHAIN + 1) * (NATIVE_GUARD_BINDINGS + 1)])):
        for index, path in enumerate(found):
            name = prefix + str(index)
            setattr(args, name, str(path))
            names.append(name)
    return names, roots


def guard_protection(api, admission):
    """(input rows, protected root rows) of one source admission for the report/input guards that take (label, Path) rows: the
    bundle's own catalogue.json and request.json, its embedded members and retained packages and the original native files as input
    rows, and the original native artifact and execution folders as protected roots. The source bundle folder is not made a root
    here and no parent run folder is: only the files it names are inputs, so a report or output directory beside those files, or
    in any other folder of the bundle, stays usable."""
    holder = type("Holder", (), {})()
    holder.admission = admission
    names, roots = guard_inputs(api, holder)
    rows = [("--admission bundle member" if name.startswith("admission_bundle_") else "--admission original native file",
             Path(getattr(holder, name))) for name in names]
    return rows, [row for row in roots if row[0] != "source admission bundle"]


def guard_paths(api, admission):
    """The input rows of guard_protection alone, for callers that have no protected-root list."""
    return guard_protection(api, admission)[0]


# ---------------------------------------------------------------- the effective plugin view

def effective_view(api, context):
    """({plugin name key: [(mod, facts)]}, {plugin name key: pair}) of an audited trial context. A plugin name provided by exactly a
    byte-proven inline-plugin pair of the checked intent (the audit's own proof of the installed bytes, `proven_inline`; the same
    results the record projection uses) appears once, as its overlay, with the same name, FormIDs and masters; the pair (source
    and overlay mod, bytes) is returned as the raw evidence. Any other duplicate - unproven, a third provider, a competing overlay
    or bytes other than the intent's - stays a duplicate for the caller to refuse."""
    intent = context.get("intent")
    proven = context.get("proven_inline") or frozenset()
    pairs = intent.get("plugins", {}) if intent is not None else {}
    raw = {}
    for mod in context["verified"]:
        for facts in context["facts"][mod["id"]]["plugins"]:
            raw.setdefault(api.name_key(facts["name"]), []).append((mod, facts))
    view, used = {}, {}
    for key, matches in raw.items():
        pair = pairs.get(key) if key in proven else None
        if (pair is not None and len(matches) == 2 and {m["id"] for m, _ in matches} == {pair["source"]["mod"], pair["winner"]} and
                all(matches[0][1][k] == matches[1][1][k] for k in ("masters", "esm", "light"))):
            overlay = next(match for match in matches if match[0]["id"] == pair["winner"])
            source = next(match for match in matches if match[0]["id"] == pair["source"]["mod"])
            if (list(overlay[0]["inventory"].get(overlay[1]["name"], ())) == [pair["output"]["bytes"], pair["output"]["sha256"]] and
                    list(source[0]["inventory"].get(source[1]["name"], ())) == [pair["source"]["bytes"], pair["source"]["sha256"]]):
                view[key] = [overlay]
                used[key] = {"plugin": overlay[1]["name"],
                             "source": {"mod": pair["source"]["mod"], "bytes": pair["source"]["bytes"], "sha256": pair["source"]["sha256"]},
                             "overlay": {"mod": pair["winner"], "bytes": pair["output"]["bytes"], "sha256": pair["output"]["sha256"]}}
                continue
        view[key] = matches
    return view, used


def pair_rows(used):
    """The manifest form of the effective pairs: stable order, nothing else."""
    return [used[key] for key in sorted(used, key=lambda k: used[k]["plugin"].casefold())]


# ---------------------------------------------------------------- the native guard

def native_scope(api, rel):
    """Whether one mod file can change what a native behavior generator reads: the generator's own roots and copy extensions,
    its tool layout, or any archive (whose contents are not inventoried)."""
    low = rel.casefold()
    suffix = Path(low).suffix
    return suffix in (".bsa", ".ba2") or low.startswith(NATIVE_PREFIXES) or (api.tm_in_scope(rel) and suffix in api.TM_COPY_EXTENSIONS)


def native_guard(api, intent, verified, notes):
    """Audit: a native generated output is valid only while the mods added after it cannot change its generator inputs. The first
    such file makes the audit FAIL with the next action; nothing here repairs, regenerates or waives."""
    for comp in intent.get("native_components") or ():
        hits = []
        for mod in verified:
            if mod["id"] in comp["selected"]:
                continue
            hits.extend(mod["folder"] + "/" + rel for rel in sorted(mod["inventory"]) if rel != "meta.ini" and native_scope(api, rel))
        if hits:
            notes.error("AUDIT_NATIVE_INPUTS_INVALIDATED", hits[0], f"{len(hits)} file(s) of mods added after the carried native output "
                        f"({', '.join(hits[:NATIVE_HITS_SHOWN])}) can change that generator's inputs; the native output is not carried over by "
                        "this admission: generate it again from this trial's inputs and review it again")


def native_guard_names(api, intent, package_members):
    """Admission: the same guard on the member names of the new packages, before anything is published."""
    if not intent.get("native_components"):
        return
    hits = sorted(name for names in package_members.values() for name in names if native_scope(api, name))
    if hits:
        fail(api, "NATIVE_INPUTS", "the new package adds files that can change the inputs of a carried native output ("
             + ", ".join(hits[:NATIVE_HITS_SHOWN]) + "); that output is not waived: generate it again in the new trial and review it again",
             "NEEDS_HUMAN")


# ---------------------------------------------------------------- the successor admission

def find_package(api, reader, roots, cid, name, size, digest):
    """The exact bytes of one carried package from the first root that holds them. Only a real absence in every root is PACKAGE_MISSING.
    A recorded size above the bound, an input count or byte budget the reader cannot honour, a link or special file, an unreadable root
    and a read failure of a present file each stop under their own code and are never turned into "missing"; a file there with other
    size or bytes is PACKAGE_CHANGED. Nothing is regenerated, replaced or retried here."""
    intake = api.toolkit_sibling("artifact_intake")
    if size > PACKAGE_LIMIT:
        fail(api, "PACKAGE_UNSUPPORTED", "the carried package of " + cid + " (" + name + ") is above the " + str(PACKAGE_LIMIT >> 20) + " MiB per-package "
             "bound of the ordinary continuation and is not the bounded native archive of a fully validated native admission, the only "
             "package type that may exceed it; a successor admission over this trial is not supported, and regenerating the artifact "
             "does not change that", "NEEDS_HUMAN")
    changed = None
    for root in roots:
        path = Path(root) / name
        try:
            st = os.lstat(api.win_long(path))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            fail(api, "PACKAGE_ROOT", "the package location of " + cid + " cannot be inspected (" + type(exc).__name__ + "): " + str(path))
        if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            fail(api, "PACKAGE_LINK", "the carried package of " + cid + " is a link, a special file or has another name: " + str(path))
        if st.st_size != size:  # another file of this name: not the exact package, and not read
            changed = changed or path
            continue
        if path.absolute() not in reader.files:  # a cached read costs nothing more
            if len(reader.files) >= 1024:
                fail(api, "PACKAGE_INPUT_COUNT", "the admission reader's 1024-input limit is spent; the carried package of " + cid +
                     " cannot be read, so continuation over this trial is not supported here", "NEEDS_HUMAN")
            if size > intake.TOTAL - reader.total:
                fail(api, "PACKAGE_BUDGET", "the admission reader's " + str(intake.TOTAL >> 20) + " MiB total is spent; the carried package of " + cid +
                     " (" + str(size) + " bytes) cannot be read, so continuation over this many or this large packages is not supported",
                     "NEEDS_HUMAN")
            if size > reader.args.audit_hash_budget[0]:
                fail(api, "PACKAGE_BUDGET", "the remaining --max-hash-mib budget is too small to read the carried package of " + cid +
                     " (" + str(size) + " bytes)", "NEEDS_HUMAN")
        data = reader.read(path, PACKAGE_LIMIT)  # a failure of a present, size-matching file is a real error and propagates
        if len(data) == size and hashlib.sha256(data).hexdigest() == digest:
            return data
        changed = changed or path
    if changed is not None:
        fail(api, "PACKAGE_CHANGED", "a file named " + name + " for " + cid + " exists (" + str(changed) + ") but is not the exact recorded package; restore "
             "the original bytes - nothing here replaces or regenerates it")
    fail(api, "PACKAGE_MISSING", "the carried package of " + cid + " (" + name + ") is absent beside the source admission and in its original "
         "artifact folder; restore the exact file there - a different file is not accepted for it, and nothing here regenerates it", "NEEDS_HUMAN")


def native_stop(api, exc, what):
    """A refusal of a streaming native proof under this module's codes and the right status: a spent hash budget or deadline is an
    explicit stop for the operator, never a "regenerate" verdict; any other refusal of the verifier propagates unchanged."""
    code = getattr(exc, "code", "")
    if code in ("NATIVE_ARCHIVE_BUDGET", "AUDIT_LIMIT"):
        fail(api, "PACKAGE_BUDGET", "the --max-hash-mib budget is spent while " + what + " (" + code + "); raise it and run the admission again; "
             "nothing was regenerated, skipped or published", "NEEDS_HUMAN")
    if code == "MATERIALIZE_VERIFY_DEADLINE":
        fail(api, "PACKAGE_DEADLINE", "the time limit of the streaming proof ran out while " + what + "; run the admission again; nothing was "
             "regenerated, skipped or published", "DEFER")
    raise exc


def find_native_package(api, reader, bundle, comp, arc, spent):
    """One carried native archive above the ordinary package bound: its type authority is the typed descriptor of its own component's
    fully rechecked native source, never the archive row or a label. The archive is looked for beside the source admission and in its
    original native artifact folder; a plain, single-link file of exactly the recorded size is proven streaming by native_archive.verify
    (digest, framing, every member against the native inventory) under the shared hash budget and a finite deadline, and is never read
    into memory. A real absence is PACKAGE_MISSING, other bytes PACKAGE_CHANGED, and a link, special file, an exhausted budget or
    deadline or more carried archives than the separate bounds allow each stop under their own code. `spent` is [count, bytes] of the
    typed copy ledger. Returns the continuation row and the typed copy item for the publisher."""
    native = api.toolkit_sibling("native_admission")
    verifier = api.toolkit_sibling("native_archive")
    carry = native.carry_descriptor(api, comp)
    cid, name, size, digest = (arc[key] for key in ("candidate", "name", "bytes", "sha256"))
    if (carry["candidate"], carry["name"], carry["bytes"], carry["sha256"]) != (cid, name, size, digest):
        fail(api, "PACKAGE_IDENTITY", "a carried native candidate is not the archive its rechecked native source proves: " + cid)
    spent[0] += 1
    spent[1] += size
    if spent[0] > native.CARRY_MAX or spent[1] > native.CARRY_TOTAL:
        fail(api, "PACKAGE_BUDGET", "the carried native archives exceed their separate bound of " + str(native.CARRY_MAX) + " archives and " +
             str(native.CARRY_TOTAL >> 30) + " GiB in total; continuation over this many or this large native packages is not supported",
             "NEEDS_HUMAN")
    budget = reader.args.audit_hash_budget
    need = native.carry_hash_need(size)
    if need > budget[0]:
        fail(api, "PACKAGE_BUDGET", "the remaining --max-hash-mib budget (" + str(budget[0] >> 20) + " MiB) is below the " + str(need >> 20) + " MiB "
             "that carrying the native package of " + cid + " (" + str(size) + " bytes) charges across its proofs, rechecks and copy; raise "
             "--max-hash-mib and run the admission again", "NEEDS_HUMAN")
    changed, found = None, None
    for path in dict.fromkeys((Path(bundle) / name, carry["origin"])):
        try:
            st = os.lstat(api.win_long(path))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            fail(api, "PACKAGE_ROOT", "the package location of " + cid + " cannot be inspected (" + type(exc).__name__ + "): " + str(path))
        if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            fail(api, "PACKAGE_LINK", "the carried native package of " + cid + " is a link, a special file or has another name: " + str(path))
        if st.st_size != size:  # another file of this name: not the exact package, and not read
            changed = changed or path
            continue
        try:
            verifier.verify(api, path, carry["members"], size, digest, budget, time.monotonic() + api.GX_VERIFY_DEADLINE_S)
        except api.ModopsError as exc:
            if exc.code in ("NATIVE_ARCHIVE_DIGEST", "NATIVE_ARCHIVE_SIZE"):  # other bytes under this name
                changed = changed or path
                continue
            native_stop(api, exc, "proving the carried native package of " + cid)
        found = path
        break
    if found is None:
        if changed is not None:
            fail(api, "PACKAGE_CHANGED", "a file named " + name + " for " + cid + " exists (" + str(changed) + ") but is not the exact recorded native "
                 "package; restore the original bytes - nothing here replaces or regenerates it")
        fail(api, "PACKAGE_MISSING", "the carried native package of " + cid + " (" + name + ") is absent beside the source admission and in its "
             "original native artifact folder; restore the exact file there - a different file is not accepted for it, and nothing here "
             "regenerates it", "NEEDS_HUMAN")

    def recheck(path=found):  # before publication, with every other input: the same streaming digest, charged to the shared budget
        try:
            verifier.verify_file_digest(api, path, size, digest, reader.args.audit_hash_budget, time.monotonic() + api.GX_VERIFY_DEADLINE_S,
                                        cap=verifier.MAX_ARCHIVE_BYTES)
        except api.ModopsError as exc:
            if exc.code.startswith("NATIVE_ARCHIVE_") and exc.code != "NATIVE_ARCHIVE_BUDGET":
                fail(api, "PACKAGE_CHANGED", "the carried native package of " + cid + " changed while it was admitted (" + exc.code + ")")
            native_stop(api, exc, "rechecking the carried native package of " + cid)
    reader.external_rechecks.append(recheck)
    row = {"candidate": cid, "name": name, "bytes": size, "sha256": digest, "type": native.CARRY_TYPE, "component": None,
           "members_sha256": carry["members_sha256"]}
    copy = {"name": name, "source": found, "bytes": size, "sha256": digest, "members": carry["members"], "candidate": cid}
    return row, copy


def proof_row(api, reader):
    """The code that proved and carried the native packages, bound by the exact bytes this run read (the reader rechecks every one of
    them before publication): this toolkit's copy primitive (modops.py), this module, the typed descriptor, the streaming verifier
    and the shared publisher. Evidence of what ran, not a signature."""
    def digest(path):
        return hashlib.sha256(reader.read(Path(path))).hexdigest()
    return {"modops_sha256": digest(api.__file__), "continuation_sha256": digest(__file__),
            "native_admission_sha256": digest(api.toolkit_sibling("native_admission").__file__),
            "native_archive_sha256": digest(api.toolkit_sibling("native_archive").__file__),
            "publisher_sha256": digest(api.toolkit_sibling("trial_localization").__file__)}


def check_native_rows(api, block, chain):
    """Audit and replay: every `native_packages` row of the audited admission's own continuation block must be exactly what the fully
    rechecked native source of its owning component derives again (candidate, name, size, SHA256, member inventory digest). A forged
    row, another component, a changed inventory or a v1 block holding one cannot pass; a document without such rows is unchanged."""
    rows = block.get("native_packages") if isinstance(block, dict) else None
    if rows is None:
        return
    native = api.toolkit_sibling("native_admission")
    for row in rows:
        if not isinstance(row.get("component"), int) or not 0 <= row["component"] < len(chain):
            fail(api, "NATIVE_ROW", "a retained native package names a component outside the audited chain")
        carry = native.carry_descriptor(api, chain[row["component"]])
        if ((row["candidate"], row["name"], row["bytes"], row["sha256"], row["members_sha256"], row["type"]) !=
                (carry["candidate"], carry["name"], carry["bytes"], carry["sha256"], carry["members_sha256"], native.CARRY_TYPE)):
            fail(api, "NATIVE_ROW", "a retained native package is not what its component's rechecked native source derives: " + row["candidate"])


def successor(api, reader, args, context, base, source_ids, own_archives):
    """What an admission over a trial with generated candidates adds to its output, or None for the ordinary admission over a trial
    without any. `context["intent"]` is the audit's fully validated composite intent of the source trial (the source audit ran with
    --admission); a trial with generated candidates and no such intent is refused, so reviewed intent is never dropped silently and
    its artifacts are never passed on as ordinary mods. Returns the block, the exact retained bytes (embedded admissions and package
    archives, by bundle-relative name), the source-admission binding and the covered generated ids; refuses a package that has
    vanished or changed, a name collision, a same-target second provider and a native input change. A carried native archive above the
    ordinary package bound is never held in memory or listed in `retained`: it comes back as a typed `native_copies` item for the
    shared publisher, and its component's native source must have been rechecked by the source audit."""
    intake = api.toolkit_sibling("artifact_intake")
    in_source = sorted(cid for cid in source_ids if base[cid]["source"].get("community") == "generated")
    intent = context.get("intent")
    if intent is None:
        if in_source:
            fail(api, "PARENT_REQUIRED", "the source trial already contains generated candidates (" + ", ".join(in_source[:4]) + "); pass "
                 "--admission with the admission that admitted them so their reviewed intent is carried over, never dropped", "NEEDS_HUMAN")
        return None
    chain = intent["chain"]
    if len(chain) > MAX_CHAIN:
        fail(api, "DEPTH", "the admission chain would exceed " + str(MAX_CHAIN) + " earlier admissions", "NEEDS_HUMAN")
    covered = set()
    for comp in chain:
        if covered & comp["generated"]:
            fail(api, "OVERLAP", "two admissions of the chain admit the same generated candidate")
        covered |= comp["generated"]
    if covered != set(in_source):
        fail(api, "COVERAGE", "the source admission does not cover exactly the generated candidates of the source trial", "NEEDS_HUMAN")
    document, binding = reader.document(args.admission)
    if binding["sha256"] != intent["sha256"] or document.get("status") != "ADMITTED":
        fail(api, "PARENT_CHANGED", "the source admission is not the document the source audit validated")
    bundle = Path(args.admission).absolute().parent
    # same-target and native-input stops, from the new packages' member names and the installed bytes of the carried mods
    claimed, taken = set(intent["expected"]), set()
    for mod in context["verified"]:
        if mod["id"] in covered:
            taken.update(api.ni_key(rel.split("/")) for rel in mod["inventory"] if rel != "meta.ini")
    for names in reader.package_members.values():
        for name in names:
            if api.ni_key(name.split("/")) in claimed | taken:
                fail(api, "SAME_TARGET", "the new package provides " + name + ", which a carried generated mod already provides: layered "
                     "overlays and re-translation of a reviewed output are not supported by this continuation", "NEEDS_HUMAN")
    native_guard_names(api, intent, reader.package_members)
    retained, components, packages, names_seen = {}, [], [], {}
    natives, copies, spent = [], [], [0, 0]  # typed native rows, their publisher copy items and the [count, bytes] of the copy ledger
    for index, comp in enumerate(chain):
        name = member_name(index, comp["sha256"])
        if not comp.get("own") and reader.read(comp["path"], MEMBER_LIMIT) != comp["raw"]:
            fail(api, "MEMBER_CHANGED", "an embedded admission changed while it was admitted")
        retained[name] = comp["raw"]
        components.append({"index": index, "member": name, "bytes": comp["bytes"], "sha256": comp["sha256"], "policy": comp["policy"],
                           "generated": sorted(comp["generated"])})
    for index, comp in enumerate(chain):
        roots = [bundle]
        if comp["doc"]["archives"]:
            original = comp["doc"].get("local_archive_root")
            if not isinstance(original, str) or not original or not Path(original).is_absolute():
                fail(api, "PACKAGE_ROOT", "a carried admission records no usable original artifact folder (local_archive_root is missing, not a "
                     "string or not an absolute path), so its packages cannot be searched there; the admission is malformed")
            roots.append(Path(original))
        for arc in comp["doc"]["archives"]:
            cid, name, size, digest = arc["candidate"], arc["name"], arc["bytes"], arc["sha256"]
            if cid not in base:
                fail(api, "PACKAGE_IDENTITY", "a carried generated candidate is not in the source catalogue: " + cid)
            source = base[cid]["source"]
            parts = intake.relative(api, name)
            if (len(parts) != 1 or not name.lower().endswith(".zip") or name.casefold() in RESERVED or source.get("file_name") != name or
                    source.get("sha256") != digest or source.get("retrieval") != {"route": "manual"}):
                fail(api, "PACKAGE_IDENTITY", "a carried generated candidate is not its exact private package: " + cid)
            if name in own_archives and own_archives[name] != digest:
                fail(api, "PACKAGE_COLLISION", "a carried package and a new package share the name " + name + " with different bytes")
            if size > PACKAGE_LIMIT and comp.get("policy") == "native" and comp.get("native_source") is not None:
                # the one type that may exceed the ordinary bound: a native archive of a component whose native source this audit rechecked
                if name.casefold() in names_seen or name in retained:
                    fail(api, "PACKAGE_COLLISION", "two carried generated candidates share the package name " + name)
                names_seen[name.casefold()] = name
                row, copy = find_native_package(api, reader, bundle, comp, arc, spent)
                natives.append(row | {"component": index})
                copies.append(copy)
                continue
            found = find_package(api, reader, roots, cid, name, size, digest)
            if name.casefold() in names_seen or name in retained:
                fail(api, "PACKAGE_COLLISION", "two carried generated candidates share the package name " + name)
            names_seen[name.casefold()] = name
            retained[name] = found
            packages.append({"candidate": cid, "name": name, "bytes": size, "sha256": digest})
    if len(packages) + len(natives) > MAX_PACKAGES:
        fail(api, "PACKAGES", "more carried packages than " + str(MAX_PACKAGES), "NEEDS_HUMAN")
    block = {"schema": SCHEMA, "components": components, "packages": packages}
    if natives:  # the v2 block exists only for a carried native archive; every other successor keeps the v1 block byte for byte
        block = {"schema": SCHEMA_NATIVE, "components": components, "packages": packages, "native_packages": natives,
                 "proof": proof_row(api, reader)}
    block_shape(api, block)
    return {"block": block, "retained": retained, "binding": binding, "covered": sorted(covered), "native_copies": copies}
