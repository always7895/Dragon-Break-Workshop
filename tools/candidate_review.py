"""Offline, byte-bound catalogue review bridge; no approval inference and no research of its own.

Review assertions remain owner/controller declarations, not authenticated signatures
or machine-verified facts. Ordinary planner/acquisition/install/runtime gates remain.
An explicitly captured author-source research snapshot (candidate_research) may be copied into a v2 evidence bundle and
referenced per candidate; it is a distinct evidence kind that is neither source provenance nor a review document, and the
owner/controller declaration and the review-document citations stay required.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat

SCHEMA = "modops.candidate-review.v1"
SCHEMA_V2 = "modops.candidate-review.v2"  # only with a research snapshot; v1 is unchanged
RESULT = "modops.candidate-review-result.v1"
TOPICS = ("archive", "rights", "compatibility", "installation", "relationships", "resources", "localization", "ranking")
KINDS = ("observations", "reviewed-catalogue", "review-document")
RESEARCH_KIND = "source-research"  # v2 only: author text, never provenance and never a review document
LIMIT = 16 << 20
BUDGET = 128 << 20
SHA = re.compile(r"[0-9a-f]{64}")
PROVENANCE_INDEX = "modops.candidate-provenance-inputs.v1"
PROVENANCE_BUNDLE = "modops.candidate-provenance-bundle.v1"
PROVENANCE_BUNDLE_V2 = "modops.candidate-provenance-bundle.v2"
SOURCE_KINDS = ("observations", "reviewed-catalogue")
BUNDLE_SCHEMA_PREFIXES = ("modops.candidate-research", "modops.candidate-provenance")  # top-level schemas of a research snapshot, provenance index and bundle manifests
INDEX_LIMIT = 1 << 20  # the index lists names only
EVIDENCE_COUNT = 128  # the dossier's evidence limit
SOURCE_COUNT = EVIDENCE_COUNT - 1  # reserves one entry for a review document
SOURCE_BUDGET = BUDGET - 2 * LIMIT - LIMIT  # the dossier's total evidence bound minus one full-size review document
MANIFEST, PENDING = ".provenance-bundle.json", ".provenance-bundle.pending.json"  # leading dot: never citable as evidence


def fail(api, code, message):
    raise api.ModopsError("CANDIDATE_REVIEW_" + code, message, "NEEDS_HUMAN")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def row_hash(api, value):
    """Canonical structural digest for source rows and the evidence index (never a file or output binding): UTF-8 JSON with
    sorted keys, compact separators, no NaN and no trailing newline, so key order and whitespace do not matter."""
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def output_hash(api, value):
    """SHA256 of the exact bytes the writer publishes (plan_json_bytes: insertion order, indent=1, trailing newline)."""
    return digest(api.plan_json_bytes(value))


def observe(api, code, call, *args):
    """Run a read-only source observation. Nothing was written, so the shared helpers' ROLLBACK_FAILED refusals (oversize,
    missing, linked or changed source) become this bridge's NEEDS_HUMAN source failures. Anything else propagates."""
    try:
        return call(*args)
    except api.ModopsError as exc:
        if exc.status != "ROLLBACK_FAILED" or not exc.code.startswith("MATERIALIZE_"):
            raise
        fail(api, "SOURCE_CHANGED" if exc.code == "MATERIALIZE_IDENTITY_CHANGED" else code, str(exc))


def destinations(api, args):
    """Create-only metadata, outside evidence/input/target and marked protected roots."""
    args.write_report = None
    index, bundle = getattr(args, "provenance_index", None), getattr(args, "evidence_out", None)
    if bool(index) != bool(bundle):
        fail(api, "PROVENANCE_PAIR", "--provenance-index and --evidence-out belong together; give both or neither")
    if bundle and not getattr(args, "prepare", False):
        fail(api, "PROVENANCE_PAIR", "provenance bundles are only prepared by prepare-candidate-review")
    research = getattr(args, "research", None)
    if research and not (index and bundle):
        fail(api, "RESEARCH_PAIR", "--research needs --provenance-index and --evidence-out: research never replaces source provenance")
    named = [(key, getattr(args, key)) for key in ("candidates", "review", "evidence_root", "out", "report", "target_mo2",
                                                    "provenance_index", "evidence_out", "research") if getattr(args, key, None)]
    api.ni_named_roots(named)  # rejects unsafe Windows spellings/namespace ambiguity
    pins, protected = [], []
    if not getattr(args, "prepare", False):
        evidence = Path(args.evidence_root).absolute()
        pins = observe(api, "SOURCE_UNREADABLE", api.tm_plain_chain, evidence)
        st = os.lstat(evidence)
        if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            fail(api, "EVIDENCE_ROOT", "evidence root must be an existing plain directory")
        protected.append(("evidence root", evidence))
    labels = ("candidates",) if getattr(args, "prepare", False) else ("candidates", "review")
    if research:
        labels += ("research",)
    inputs = [(key, Path(getattr(args, key)).absolute()) for key in labels]
    protected += inputs
    if index:  # the whole source directory is protected: relative sources live below it
        index_path = Path(index).absolute()
        inputs.append(("provenance index", index_path))
        protected += [("provenance index", index_path), ("provenance source directory", index_path.parent)]
    if args.target_mo2:
        protected.append(("target MO2", Path(args.target_mo2).absolute()))
    outputs = [(key, Path(value).absolute()) for key, value in named if key in ("out", "report")]
    trees = []
    for _, path in inputs:
        pins.extend(observe(api, "SOURCE_UNREADABLE", api.tm_plain_chain, path.parent))
    for _, path in outputs:
        if path.suffix.lower() != ".json" or not path.parent.is_dir():
            fail(api, "OUTPUT", "outputs must be new .json files with existing parents")
        pins.extend(api.tm_plain_chain(path.parent))
        if api.ni_lookup(path) != "absent":
            fail(api, "OUTPUT_EXISTS", "an output/report exists or is uninspectable; choose new destinations")
    if len(outputs) == 2 and api._plan_path_key(outputs[0][1]) == api._plan_path_key(outputs[1][1]):
        fail(api, "OUTPUT", "catalogue and report must be different files")
    if bundle:
        tree = Path(bundle).absolute()
        try:
            api._pv_file_name(tree.name, "evidence-out name")
        except api.ModopsError:
            fail(api, "OUTPUT", "--evidence-out must name a plain new folder")
        if not tree.parent.is_dir():
            fail(api, "OUTPUT", "--evidence-out needs an existing parent folder")
        if len(str(tree)) + 1 + len("provenance-" + "0" * 64 + ".json") > 240:  # the writers use ordinary Windows paths
            fail(api, "OUTPUT", "--evidence-out is too long for its member names; choose a shorter path")
        pins.extend(api.tm_plain_chain(tree.parent))
        if api.ni_lookup(tree) != "absent":  # the whole bundle is new: never adopted, completed or cleaned
            fail(api, "OUTPUT_EXISTS", "the evidence bundle exists or is uninspectable; choose a new folder")
        for label, path in outputs:
            if api.tm_contains(tree, path) or api.tm_contains(path, tree):
                fail(api, "OUTPUT", "--evidence-out overlaps the " + label + " output")
        trees.append(("evidence bundle", tree))

    def check(heavy=True):
        api.tm_check_pins(pins)
        for _, path in (*outputs, *trees):
            for label, root in protected:
                if api.tm_contains(root, path) or api.tm_contains(path, root):
                    fail(api, "OUTPUT_PROTECTED", "metadata output overlaps " + label)
            api.ni_protected_ancestry_guard(dict.fromkeys((*path.parents, *path.resolve().parents)),
                                          "CANDIDATE_REVIEW", "metadata output")
        recheck = getattr(args, "candidate_review_recheck", None)
        if heavy and recheck:  # between bundle member writes only the cheap identity and path checks run
            recheck()

    check()

    def writer(path):
        def publish(value):
            check()
            raw = api.plan_json_bytes(value)
            # O_EXCL: never overwrite an intervening file. Failed writes are retained.
            identity = api.tm_write_new(path, raw, pins)
            after, found = api.tm_plain_file(path, max(len(raw), 1), "review metadata post-write", [max(len(raw), 1)])
            if found != identity or after != raw:
                fail(api, "OUTPUT_CHANGED", "published metadata no longer matches the written bytes")
            api.report().output(path)
        return publish

    args.write_out = writer(Path(args.out).absolute())
    if args.report:
        args.write_report = writer(Path(args.report).absolute())
    args.candidate_review_guard = check
    args.candidate_review_bundle = (trees[0][1], pins) if trees else None


class Snapshot:
    def __init__(self, api):
        self.api, self.files, self.pins, self.budget = api, {}, [], [BUDGET]

    def read(self, path, limit, label):
        api, path = self.api, Path(path).absolute()
        self.pins.extend(observe(api, "SOURCE_UNREADABLE", api.tm_plain_chain, path.parent))
        observe(api, "SOURCE_UNREADABLE", api.tm_check_pins, self.pins)
        raw, identity = observe(api, "SOURCE_UNREADABLE", api.tm_plain_file, path, limit, label, self.budget)
        entry = (len(raw), digest(raw), identity)
        if path in self.files and self.files[path] != entry:
            fail(api, "SOURCE_CHANGED", "an already observed source changed")
        self.files[path] = entry
        api.report().inputs[str(path)] = entry[1]
        return raw

    def recheck(self):
        api = self.api
        observe(api, "SOURCE_CHANGED", api.tm_check_pins, self.pins)
        budget = [BUDGET]
        for path, (size, sha, identity) in self.files.items():
            raw, current = observe(api, "SOURCE_CHANGED", api.tm_plain_file, path, max(size, 1), "review source recheck", budget)
            if len(raw) != size or digest(raw) != sha or current != identity:
                fail(api, "SOURCE_CHANGED", "review source bytes or identity changed")
        observe(api, "SOURCE_CHANGED", api.tm_check_pins, self.pins)


def evidence_path(api, root, text):
    api._pv_str(text, "evidence.path", limit=180)
    if "\\" in text or ":" in text or text.startswith("/"):
        fail(api, "EVIDENCE_PATH", "evidence paths must be relative slash-separated names")
    parts = text.split("/")
    for part in parts:
        api._pv_file_name(part, "evidence path component")
        if part != part.strip() or part.endswith("."):
            fail(api, "EVIDENCE_PATH", "evidence names cannot contain ambiguous trailing characters")
    path = root.joinpath(*parts)
    observe(api, "SOURCE_UNREADABLE", api.tm_plain_chain, path.parent, root)
    return path


def dossier(api, data, binding, meta, rows):
    version2 = isinstance(data, dict) and data.get("schema") == SCHEMA_V2
    api._pv_obj(data, "review", ("schema", "id", "catalogue_sha256", "catalogue_id", "reviewer", "reviewed_on",
                                 "owner_review_attested", "evidence", "candidates") + (("research",) if version2 else ()))
    api._pv_enum(data["schema"], "review.schema", (SCHEMA, SCHEMA_V2))
    if data["owner_review_attested"] is not True:  # first, so an unfinished draft is refused as a draft
        fail(api, "REVIEW_REQUIRED", "an explicit owner/controller review declaration is required; never inferred")
    for name in ("id", "catalogue_id"):
        api._pv_id(data[name], "review." + name)
    api._pv_str(data["reviewer"], "review.reviewer", limit=128)
    api._pv_date(data["reviewed_on"], "review.reviewed_on")
    if data["reviewed_on"] > datetime.date.today().isoformat():
        fail(api, "DATE", "review date cannot be in the future")
    if data["owner_review_attested"] is not True:
        fail(api, "REVIEW_REQUIRED", "an explicit owner/controller review declaration is required; never inferred")
    api._pv_str(data["catalogue_sha256"], "review.catalogue_sha256", SHA)
    if data["catalogue_sha256"] != binding["sha256"]:
        fail(api, "SOURCE_CHANGED", "review does not bind the exact input catalogue bytes")
    if meta["qualification"] != "unreviewed":
        fail(api, "SCOPE", "only an unreviewed intake/composition catalogue enters this bridge")
    if data["catalogue_id"] == meta["id"]:
        fail(api, "IDENTITY", "reviewed output must have a distinct catalogue id")
    api._pv_list(data["evidence"], "review.evidence", EVIDENCE_COUNT, lambda v, w: api._pv_obj(v, w, ("id", "path", "bytes", "sha256", "kind")), 1)
    evidence = {}
    names = set()
    total = 0
    for entry in data["evidence"]:
        api._pv_id(entry["id"], "evidence.id")
        api._pv_str(entry["path"], "evidence.path", limit=180)
        api._pv_str(entry["sha256"], "evidence.sha256", SHA)
        api._pv_int(entry["bytes"], "evidence.bytes", 1, LIMIT)
        api._pv_enum(entry["kind"], "evidence.kind", KINDS + ((RESEARCH_KIND,) if version2 else ()))
        if entry["id"] in evidence or entry["path"].casefold() in names:
            fail(api, "EVIDENCE_DUPLICATE", "evidence ids and paths must be unique; reuse a reference instead")
        evidence[entry["id"]] = entry
        names.add(entry["path"].casefold())
        total += entry["bytes"]
    if total > BUDGET - 2 * api.NEW_PLAN_INPUT_LIMIT:
        fail(api, "LIMIT", "review evidence exceeds the bounded snapshot budget")
    if version2:  # exactly one research snapshot, named by the dossier and by every candidate, distinct from all provenance
        api._pv_obj(data["research"], "review.research", ("evidence",))
        cited = api._pv_id(data["research"]["evidence"], "review.research.evidence")
        if [eid for eid, entry in evidence.items() if entry["kind"] == RESEARCH_KIND] != [cited]:
            fail(api, "RESEARCH_EVIDENCE", "a v2 dossier lists exactly one source-research evidence entry, and it is the one cited")
    api._pv_list(data["candidates"], "review.candidates", 5000, lambda v, w: api._pv_obj(v, w,
                 ("id", "source_row_sha256", "provenance", "candidate", "topics") + (("research",) if version2 else ())), 1)
    selected = [row["id"] for row in data["candidates"]]
    for cid in selected:
        api._pv_id(cid, "review candidate.id")
    if len(set(selected)) != len(selected) or set(selected) != set(rows):
        fail(api, "COVERAGE", "review must cover every input candidate exactly once; compose a subset first")
    return evidence


class Pairs(list):
    """A parsed JSON object as its ordered key/value pairs, so a duplicate key cannot hide a recognized schema."""


def bundle_schema(raw):
    """The recognized research/evidence/provenance bundle schema these bytes parse as, else None. Decoding follows the existing input readers
    (a UTF-16 byte order mark, otherwise UTF-8 with or without a BOM). Only the top-level schema is read; this refuses a copied snapshot, it
    does not judge whether any other document is a genuine review."""
    try:
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
        value = json.loads(text, object_pairs_hook=Pairs)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(value, Pairs):
        return None
    for key, item in value:
        if key == "schema" and isinstance(item, str) and item.startswith(BUNDLE_SCHEMA_PREFIXES):
            return item[:64]
    return None


def immutable(api, source, candidate):
    for field in ("id", "name", "version", "family", "categories"):
        if source[field] != candidate.get(field):
            fail(api, "IDENTITY", "review cannot change selected candidate " + field)
    src, dst = source["source"], candidate.get("source")
    if not isinstance(dst, dict):
        fail(api, "IDENTITY", "reviewed source must be an object")
    for field in ("community", "page_url", "release", "file_id", "retrieval"):
        if (field in src) != (field in dst) or src.get(field) != dst.get(field):
            fail(api, "IDENTITY", "review cannot replace source identity or retrieval route")
    for field in ("file_name", "sha256"):
        if src[field] != "unknown" and src[field] != dst.get(field):
            fail(api, "IDENTITY", "known archive identity cannot be changed by review")


def topic_references(api, topics, evidence, used):
    api._pv_obj(topics, "candidate topics", TOPICS)
    refs = {}
    for topic in TOPICS:
        row = topics[topic]
        api._pv_obj(row, "topic " + topic, ("references", "assessment"))
        api._pv_str(row["assessment"], "topic assessment", limit=2048)
        api._pv_list(row["references"], "topic references", 16, api._pv_id, 1)
        if len(set(row["references"])) != len(row["references"]):
            fail(api, "EVIDENCE_DUPLICATE", "a topic repeats an evidence reference")
        if any(ref not in evidence or evidence[ref]["kind"] != "review-document" for ref in row["references"]):
            fail(api, "REVIEW_REQUIRED", "each topic must cite captured review documents, not unreviewed observations")
        used.update(row["references"])
        refs[topic] = ["review-evidence:" + ref + ":sha256:" + evidence[ref]["sha256"] for ref in row["references"]]
    return refs


def complete(api, row, reviewed_on):
    if (row["source"]["file_name"] == "unknown" or row["source"]["sha256"] == "unknown" or row["source"]["hash_trust"] == "unverified"
            or any(row["rights"][key] == "unknown" for key in ("acquire", "modify", "translate", "redistribute"))
            or row["cost"] == "unknown" or row["runtime"]["status"] == "unknown" or row["skse"]["plugins"] == "unknown"
            or row["skse"]["status"] == "unknown" or row["install"]["fomod"] == "unknown" or row["resources"] == "unknown"
            or row["ranking"] == "unreviewed" or row["localization"]["zh_tw"] == "unknown"
            or any(row[key] == "unknown" for key in ("dependencies", "conflicts", "generators"))):
        fail(api, "INCOMPLETE", "review leaves unknown facts/rankings; output is not promoted")
    if row["ranking"]["reviewed_on"] != reviewed_on:
        fail(api, "DATE", "ranking must belong to this review date")


def provenance(api, args, snapshot, rows):
    """Offline import of the saved provenance an index names; read-only, so every refusal precedes the first write.

    Each distinct source (by full raw SHA256) is re-imported exactly as review-candidates will import it (observations through
    candidate_source_intake, never a fetch; a catalogue only when owner-reviewed) and must reproduce every input row under the
    structural row_hash. Missing, conflicting or ambiguous rows refuse; nothing is chosen, repaired or inferred.
    Returns the index binding, the draft evidence entries, each candidate's evidence id, the bundle members and unused sources."""
    index_path = Path(args.provenance_index).absolute()
    raw = snapshot.read(index_path, INDEX_LIMIT, "provenance index")
    index, index_binding = api.plan_input(index_path, "provenance index", data=raw)
    api._pv_obj(index, "provenance index", ("schema", "sources"))
    api._pv_enum(index["schema"], "provenance index.schema", (PROVENANCE_INDEX,))
    api._pv_list(index["sources"], "provenance index.sources", SOURCE_COUNT,
                 lambda v, w: api._pv_obj(v, w, ("kind", "path")), 1)
    index_binding["canonical_sha256"] = row_hash(api, index)  # structural only; the raw SHA256 binds the file
    index_identity = snapshot.files[index_path][2]
    declared, distinct, total = set(), {}, 0
    for i, item in enumerate(index["sources"]):
        where = f"provenance index.sources[{i}]"
        kind = api._pv_enum(item["kind"], where + ".kind", SOURCE_KINDS)
        path = evidence_path(api, index_path.parent, item["path"])  # strict relative name below the index directory
        if item["path"].casefold() in declared:
            fail(api, "PROVENANCE_DUPLICATE", "the index names a source path twice")
        declared.add(item["path"].casefold())
        data = snapshot.read(path, LIMIT, "provenance source")
        if snapshot.files[path][2] == index_identity:
            fail(api, "PROVENANCE_SOURCE", "the index cannot name itself as a source")
        total += len(data)
        if total > SOURCE_BUDGET:
            fail(api, "LIMIT", "provenance sources exceed the bounded evidence budget")
        sha = digest(data)
        found = distinct.setdefault(sha, {"sha256": sha, "bytes": len(data), "kind": kind, "raw": data, "first": path, "paths": []})
        if found["kind"] != kind:
            fail(api, "PROVENANCE_CONFLICT", "identical source bytes are declared with two kinds")
        found["paths"].append(item["path"])  # byte-identical sources collapse into one reference
    for sha, found in sorted(distinct.items()):
        doc, source_binding = api.plan_input(found["first"], "provenance source", allow_null=found["kind"] == "observations", data=found["raw"])
        if found["kind"] == "observations":
            doc = api.candidate_source_intake(doc, source_binding)  # pure saved-data import, never fetch
        meta, source_rows = api.plan_candidates(doc)
        if found["kind"] == "reviewed-catalogue" and meta["qualification"] != "owner-reviewed":
            fail(api, "PROVENANCE", "inherited catalogue provenance must be owner-reviewed, never synthetic/unreviewed")
        found["rows"] = set()
        for cid, row in source_rows.items():
            if cid not in rows:
                continue
            if row_hash(api, row) != row_hash(api, rows[cid]):
                fail(api, "PROVENANCE_CONFLICT", "a provenance source row for candidate " + cid + " differs from the input row")
            found["rows"].add(cid)
    chosen = {}
    for cid in rows:
        hits = [sha for sha, found in sorted(distinct.items()) if cid in found["rows"]]
        if not hits:
            fail(api, "PROVENANCE_MISSING", "no provenance source reproduces candidate " + cid)
        if len(hits) > 1:
            fail(api, "PROVENANCE_AMBIGUOUS", "candidate " + cid + " is reproduced by more than one distinct source; list only one")
        chosen[cid] = "provenance." + hits[0]
    members = []
    for sha in sorted({value[len("provenance."):] for value in chosen.values()}):
        found = distinct[sha]  # ids and names carry the FULL digest: no truncation, so no collision to detect
        members.append({"id": "provenance." + sha, "name": "provenance-" + sha + ".json", "bytes": found["bytes"], "sha256": sha,
                        "kind": found["kind"], "declared_paths": found["paths"], "raw": found["raw"],
                        "candidates": [cid for cid, value in chosen.items() if value == "provenance." + sha]})
    unused = [{"sha256": sha, "kind": found["kind"], "declared_paths": found["paths"]}
              for sha, found in sorted(distinct.items()) if "provenance." + sha not in chosen.values()]
    evidence = [{"id": m["id"], "path": m["name"], "bytes": m["bytes"], "sha256": m["sha256"], "kind": m["kind"]} for m in members]
    return {"index": index_binding, "evidence": evidence, "coverage": chosen, "members": members, "unused": unused}


def publish_bundle(api, args, draft, binding, found):
    """Create the new bundle directory, copy the exact source bytes, publish an exclusive manifest, then the draft. A failure keeps
    the directory and whatever was written, marks the report, and is never completed, cleaned or retried in place."""
    tree, pins = args.candidate_review_bundle
    guard, members = args.candidate_review_guard, found["members"]
    guard()  # sources, pins and every destination once more before the first write
    if api.ni_lookup(tree) != "absent":
        fail(api, "OUTPUT_EXISTS", "the evidence bundle appeared before creation; nothing is adopted")
    # Marked before the mkdir: if it fails after the folder exists (or part-way), the attempted path may hold retained state
    # whose creation and ownership are unproven. The identity is filled in only after the helper returns.
    summary = {"status": "BUNDLE_INCOMPLETE", "retained": "unknown", "path": str(tree), "directory_id": None,
               "index": found["index"]}
    api.report().sections["candidate_review"] = {"schema": RESULT, "status": "BUNDLE_INCOMPLETE", "scope": "catalogue-metadata-only",
                                                  "provenance": summary, "authorizes_install": False, "runtime_ready": False, "accepted": False}
    directory = None
    try:
        directory = api.tm_mkdir_owned(tree, pins, {})  # exclusive: an existing folder is refused, not adopted
        summary["directory_id"], summary["retained"] = list(directory), True
        for member in members:
            guard(False)
            raw, path = member["raw"], tree / member["name"]
            identity = api.tm_write_new(path, raw, pins)
            again, current = api.tm_plain_file(path, max(len(raw), 1), "provenance member post-write", [max(len(raw), 1)])
            if current != identity or again != raw:
                fail(api, "BUNDLE_CHANGED", "a copied provenance source no longer matches the exact source bytes")
            api.report().output(path)
        research = found.get("research")  # v2 only: the exact research snapshot is one more member, never provenance
        manifest = {"schema": PROVENANCE_BUNDLE_V2 if research else PROVENANCE_BUNDLE, "status": "COMPLETE", "created_by": "prepare-candidate-review",
                    "directory_id": list(directory), "candidates_sha256": binding["sha256"], "draft_sha256": output_hash(api, draft),
                    "index": found["index"],
                    "members": [{key: member[key] for key in ("id", "name", "bytes", "sha256", "kind", "declared_paths", "candidates")}
                                for member in members],
                    "network": False, "semantic_review": False, "owner_review_attested": False, "authorizes_install": False}
        if research:
            manifest["research"] = {key: research[key] for key in ("id", "sha256", "bytes", "status", "snapshot_id", "documents")}
        encoded = api.plan_json_bytes(manifest)
        guard(False)
        pending, final = tree / PENDING, tree / MANIFEST
        identity = api.tm_write_new(pending, encoded, pins)
        again, current = api.tm_plain_file(pending, len(encoded), "provenance manifest pending", [len(encoded)])
        if current != identity or again != encoded:
            fail(api, "BUNDLE_CHANGED", "the pending bundle manifest no longer matches the written bytes")
        guard(False)
        api._acq_publish(pending, final)  # exclusive rename: never replaces a manifest
        again, current = api.tm_plain_file(final, len(encoded), "provenance manifest", [len(encoded)])
        if current != identity or again != encoded:
            fail(api, "BUNDLE_CHANGED", "the published bundle manifest no longer matches the written bytes")
        api.report().output(final)
        if api.tm_list_names(tree) != sorted([MANIFEST] + [member["name"] for member in members]):
            fail(api, "BUNDLE_CHANGED", "the bundle holds entries other than the manifest and its members")
        for member in members:
            again, _ = api.tm_plain_file(tree / member["name"], max(member["bytes"], 1), "provenance member verification", [max(member["bytes"], 1)])
            if again != member["raw"]:
                fail(api, "BUNDLE_CHANGED", "a bundle member differs from the exact source bytes")
        args.write_out(draft)  # last: a draft exists only beside a complete, verified bundle
    except BaseException:
        if directory is None:  # failed inside the folder creation: nothing proves what exists at the path
            note = ("the folder creation did not complete, so its creation and ownership are not established; the attempted path may "
                    "hold retained partial or unknown state that is not valid evidence; nothing was adopted, completed, cleaned or "
                    "retried; inspect it and choose a new --evidence-out for a fresh attempt")
        else:
            note = ("the new bundle folder and whatever was written are retained and not valid evidence; nothing was adopted, "
                    "completed or cleaned; choose a new --evidence-out for a fresh attempt")
        api.report().add("CANDIDATE_REVIEW_BUNDLE_RETAINED", "error", str(tree), note)
        raise
    return {"status": "BUNDLE_COMPLETE", "index": found["index"], "path": str(tree), "directory_id": list(directory),
            "manifest": {"name": MANIFEST, "bytes": len(encoded), "sha256": digest(encoded)},
            "members": [{key: member[key] for key in ("id", "name", "bytes", "sha256", "kind")} for member in members],
            "unused_sources": found["unused"], "network": False, "semantic_review": False,
            **({"research": {key: found["research"][key] for key in ("id", "sha256", "bytes", "status", "snapshot_id", "documents")}}
               if found.get("research") else {})}


def attach_research(api, args, snapshot, source, binding, meta, rows, found):
    """Add one explicitly captured research snapshot to the evidence bundle as its own kind. Read-only until publish_bundle: the
    snapshot is re-validated against the exact catalogue rows, so a stale, edited, offline-planned or foreign snapshot refuses."""
    module = api.toolkit_sibling("candidate_research")
    path = Path(args.research).absolute()
    raw = snapshot.read(path, api.NEW_PLAN_INPUT_LIMIT, "research snapshot")
    catalogue = {"binding": binding, "id": meta["id"], "rows": rows, "order": [row["id"] for row in source["candidates"]]}
    data, research_binding = module.import_snapshot(api, raw, path, catalogue)
    if len(found["members"]) + 1 > SOURCE_COUNT:
        fail(api, "LIMIT", "too many evidence members for a research snapshot beside provenance and one review document")
    if sum(member["bytes"] for member in found["members"]) + len(raw) > SOURCE_BUDGET:
        fail(api, "LIMIT", "provenance sources and the research snapshot exceed the bounded evidence budget")
    sha = digest(raw)
    eid = "research." + sha
    member = {"id": eid, "name": "research-" + sha + ".json", "bytes": len(raw), "sha256": sha, "kind": RESEARCH_KIND, "declared_paths": [],
              "raw": raw, "candidates": list(catalogue["order"])}
    found["members"].append(member)
    found["evidence"].append({"id": eid, "path": member["name"], "bytes": len(raw), "sha256": sha, "kind": RESEARCH_KIND})
    found["research"] = {"id": eid, "sha256": sha, "bytes": len(raw), "status": data["status"], "snapshot_id": data["id"],
                         "documents": len(data["documents"]), "references": module.references(data, eid), "binding": research_binding}


def prepare(api, args):
    """Write a non-authorizing draft with exact source row hashes, never review facts. With a provenance index and a new
    evidence-out folder it also copies the exact saved source bytes there and fills only the evidence/provenance references.
    With --research as well, the draft is v2: it also copies the exact validated research snapshot and records per-candidate
    research references; reviewer, attestation, assessments, topic references and every rights/runtime/ranking fact stay blank."""
    if not hasattr(args, "candidate_review_guard"):
        destinations(api, args)
    snapshot = Snapshot(api)
    args.candidate_review_recheck = snapshot.recheck
    raw = snapshot.read(Path(args.candidates), api.NEW_PLAN_INPUT_LIMIT, "review draft source")
    source, binding = api.plan_input(args.candidates, "review draft source", data=raw)
    meta, rows = api.plan_candidates(source)
    if meta["qualification"] != "unreviewed":
        fail(api, "SCOPE", "prepare review from an unreviewed intake/composition catalogue")
    found = None
    if getattr(args, "provenance_index", None):
        if not getattr(args, "candidate_review_bundle", None):
            fail(api, "PROVENANCE_PAIR", "--provenance-index needs its new --evidence-out folder")
        found = provenance(api, args, snapshot, rows)
    if getattr(args, "research", None):
        if not found:
            fail(api, "RESEARCH_PAIR", "--research needs --provenance-index and --evidence-out: research never replaces source provenance")
        attach_research(api, args, snapshot, source, binding, meta, rows, found)
    research = found.get("research") if found else None
    draft = {"schema": SCHEMA_V2 if research else SCHEMA, "id": "review." + binding["sha256"][:12], "catalogue_sha256": binding["sha256"],
             "catalogue_id": "reviewed." + binding["sha256"][:12], "reviewer": "", "reviewed_on": "",
             "owner_review_attested": False, "evidence": [], "candidates": []}
    if found:  # verified references only; assessments, topic references and the attestation stay blank
        draft["evidence"] = found["evidence"]
    if research:
        draft["research"] = {"evidence": research["id"]}
    for row in source["candidates"]:
        replacement = copy.deepcopy(row)
        for field in ("rights", "runtime", "skse", "resources", "ranking"):
            if isinstance(replacement[field], dict):
                replacement[field]["evidence"] = []
        entry = {"id": row["id"], "source_row_sha256": row_hash(api, row),
                 "provenance": found["coverage"][row["id"]] if found else "",
                 "candidate": replacement,
                 "topics": {topic: {"references": [], "assessment": ""} for topic in TOPICS}}
        if research:
            entry["research"] = research["references"][row["id"]]
        draft["candidates"].append(entry)
    api.plan_input(args.out, "review draft output", data=api.plan_json_bytes(draft))
    bundle = publish_bundle(api, args, draft, binding, found) if found else None
    if not found:
        args.write_out(draft)
    api.report().sections["candidate_review"] = {
        "schema": RESULT, "status": "DRAFT_REVIEW", "scope": "catalogue-metadata-only", "inputs": {"candidates": binding},
        "output_sha256": output_hash(api, draft), "review_assertions_authenticated": False, "evidence_semantics_verified": False,
        "authorizes_install": False, "runtime_ready": False, "accepted": False, "next_command": "review-candidates"}
    if bundle:
        api.report().sections["candidate_review"]["provenance"] = bundle
    if research:
        api.report().sections["candidate_review"]["research"] = {
            "evidence": research["id"], "sha256": research["sha256"], "status": research["status"], "documents": research["documents"],
            "is_provenance": False, "is_review_document": False, "semantic_review": False, "owner_review_attested": False}
    api.report().human("CANDIDATE_REVIEW_REQUIRED", "Draft has no review authority; complete real evidence and explicit declarations before recording review")
    print(f"prepare-candidate-review: {len(rows)} exact source rows; incomplete draft only, no approval inferred"
          + (f"; {len(bundle['members'])} source-bound evidence files copied, no review documents" if bundle else "")
          + ("; research snapshot referenced as author text only" if research else ""))


def run(api, args):
    if not hasattr(args, "candidate_review_guard"):
        destinations(api, args)
    snapshot = Snapshot(api)
    args.candidate_review_recheck = snapshot.recheck
    values, bindings = {}, {}
    for key in ("candidates", "review"):
        path = Path(getattr(args, key))
        raw = snapshot.read(path, api.NEW_PLAN_INPUT_LIMIT, "candidate review " + key)
        values[key], bindings[key] = api.plan_input(path, key, data=raw)
    meta, original = api.plan_candidates(values["candidates"])
    review = values["review"]
    evidence = dossier(api, review, bindings["candidates"], meta, original)
    root = Path(args.evidence_root).absolute()
    version2 = review["schema"] == SCHEMA_V2
    provenance, seen_files, researched = {}, set(), {}
    catalogue = {"binding": bindings["candidates"], "id": meta["id"], "rows": original,
                 "order": [row["id"] for row in values["candidates"]["candidates"]]}
    captured = {item["sha256"] for item in evidence.values() if item["kind"] != "review-document"}  # source-research and provenance bytes
    for eid, entry in evidence.items():
        path = evidence_path(api, root, entry["path"])
        raw = snapshot.read(path, min(LIMIT, entry["bytes"]), "candidate review evidence")
        identity = snapshot.files[path][2]
        if identity in seen_files:
            fail(api, "EVIDENCE_DUPLICATE", "evidence entries alias the same physical file")
        seen_files.add(identity)
        if len(raw) != entry["bytes"] or digest(raw) != entry["sha256"]:
            fail(api, "EVIDENCE_CHANGED", "evidence differs from the review's exact bytes")
        if entry["kind"] == "review-document":
            # A copy of captured research or provenance bytes, under any path, is not a review document (v1 and v2). This does not detect
            # every semantically empty review, and it does not authenticate the reviewer; the declaration and topic gates still apply.
            laundered = bundle_schema(raw)
            if entry["sha256"] in captured or laundered:
                fail(api, "REVIEW_DOCUMENT_LAUNDERED", "a review document cannot be a copy of captured research or provenance bytes"
                     + (" (" + laundered + ")" if laundered else ""))
        if entry["kind"] == RESEARCH_KIND:
            # Author text captured by research-candidates: re-derived against the exact catalogue, never imported as provenance.
            if eid != "research." + entry["sha256"]:
                fail(api, "RESEARCH_EVIDENCE", "research evidence ids are research.<its full SHA256>")
            module = api.toolkit_sibling("candidate_research")
            research, _ = module.import_snapshot(api, raw, path, catalogue)
            if research["captured_at"][:10] > review["reviewed_on"]:
                fail(api, "DATE", "research capture postdates this decision")
            researched[eid] = (research, module.references(research, eid))
        elif entry["kind"] != "review-document":
            doc, binding = api.plan_input(path, "review provenance", allow_null=entry["kind"] == "observations", data=raw)
            if entry["kind"] == "observations":
                doc = api.candidate_source_intake(doc, binding)  # pure saved-data import, never fetch
            source_meta, source_rows = api.plan_candidates(doc)
            if entry["kind"] == "reviewed-catalogue" and source_meta["qualification"] != "owner-reviewed":
                fail(api, "PROVENANCE", "inherited catalogue provenance must be owner-reviewed, never synthetic/unreviewed")
            if source_meta["reviewed_on"] != "unknown" and source_meta["reviewed_on"] > review["reviewed_on"]:
                fail(api, "DATE", "provenance review postdates this decision")
            provenance[eid] = source_rows
    candidates, used = {}, set()
    for entry in review["candidates"]:
        cid = entry["id"]
        api._pv_str(entry["source_row_sha256"], "source row hash", SHA)
        api._pv_id(entry["provenance"], "candidate provenance")
        source = original[cid]
        imported = provenance.get(entry["provenance"], {}).get(cid)
        if imported is None or row_hash(api, imported) != row_hash(api, source) or entry["source_row_sha256"] != row_hash(api, source):
            fail(api, "PROVENANCE", "candidate must exactly match its bound capture or reviewed source catalogue row")
        used.add(entry["provenance"])
        if version2:  # the exact validated snapshot's own reference; a stale, edited or foreign one fails closed
            cited = researched.get(review["research"]["evidence"])
            if cited is None or entry["research"] != cited[1].get(cid):
                fail(api, "RESEARCH_STALE", "candidate " + cid + " research reference differs from the exact validated research snapshot")
            used.add(review["research"]["evidence"])
        refs = topic_references(api, entry["topics"], evidence, used)
        row = copy.deepcopy(entry["candidate"])
        if not isinstance(row, dict):
            fail(api, "SHAPE", "reviewed candidate must be an object")
        immutable(api, source, row)
        # Only hash-bound dossier references become catalogue evidence. Free-form
        # evidence strings in replacement rows are refused, not silently trusted.
        for field, topic in (("rights", "rights"), ("runtime", "compatibility"), ("skse", "compatibility"),
                             ("resources", "resources"), ("ranking", "ranking")):
            if not isinstance(row.get(field), dict) or row[field].get("evidence") != []:
                fail(api, "EVIDENCE_SHAPE", "reviewed " + field + ".evidence must be []; references come from topics")
            row[field]["evidence"] = refs[topic]
        api._pv_candidate(row, "reviewed candidate")
        complete(api, row, review["reviewed_on"])
        candidates[cid] = row
    if used != set(evidence):
        fail(api, "EVIDENCE_COVERAGE", "every supplied evidence file must be used; no detached evidence")
    result = {"schema": api.NEW_PLAN_CANDIDATES,
              "catalogue": {"id": review["catalogue_id"], "qualification": "owner-reviewed", "reviewed_on": review["reviewed_on"],
                            "evidence": ["Source catalogue SHA256 " + bindings["candidates"]["sha256"],
                                         "Review dossier SHA256 " + bindings["review"]["sha256"],
                                         "Reviewer declaration: " + review["reviewer"] + "; assertions are not authenticated or semantically verified",
                                         "Evidence index SHA256 " + row_hash(api, review["evidence"]) + "; retain dossier and original evidence",
                                         *(["Source research SHA256 " + evidence[review["research"]["evidence"]]["sha256"] +
                                            ": public author text captured by explicit fetch; unverified author assertions, not provenance, a review document, rights, compatibility or ranking"]
                                           if version2 else []),
                                         "Metadata review only; planner, acquisition, installation and runtime gates remain"]},
              "candidates": [candidates[row["id"]] for row in values["candidates"]["candidates"]]}
    api.plan_candidates(result)
    api.plan_input(args.out, "reviewed catalogue", data=api.plan_json_bytes(result))
    snapshot.recheck()
    args.candidate_review_guard()
    args.write_out(result)
    api.report().sections["candidate_review"] = {
        "schema": RESULT, "status": "REVIEW_RECORDED", "scope": "catalogue-metadata-only",
        "inputs": bindings, "reviewer": review["reviewer"], "reviewed_on": review["reviewed_on"],
        "candidates": list(candidates), "evidence": list(evidence.values()), "output_sha256": output_hash(api, result),
        "review_assertions_authenticated": False, "evidence_semantics_verified": False,
        "authorizes_install": False, "runtime_ready": False, "accepted": False, "next_command": "plan-new-modlist"}
    if version2:
        snapshot_data = researched[review["research"]["evidence"]][0]
        api.report().sections["candidate_review"]["research"] = {
            "evidence": review["research"]["evidence"], "status": snapshot_data["status"], "documents": len(snapshot_data["documents"]),
            "is_provenance": False, "is_review_document": False, "semantic_review": False}
    api.report().add("CANDIDATE_REVIEW_DECLARATIONS", "info", str(args.out),
                     "Exact source/evidence bytes bound; review assertions are unauthenticated, not inferred facts or runtime acceptance")
    print(f"review-candidates: {len(candidates)} source-bound review declarations recorded; nothing acquired or installed")
