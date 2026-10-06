"""Bounded public author-source text capture for candidate catalogue rows; never review, rights or compatibility inference.

research-candidates reads one unreviewed catalogue and, only with an explicit --fetch, asks the public GitHub REST API and the
credential-free Nexus GraphQL API for the author's own text about each exact catalogue selector: release notes, the README and
licence file at the resolved full commit of the selected tag, and the Nexus mod summary, selected-file description and
requirements. The tool keeps that text and exact bindings; it does not read it for meaning. Everything here is an unverified
author assertion: no source provenance, review document, rights, compatibility, ranking, installation or runtime acceptance.
Without --fetch only a planned status is written, which is not evidence.

The same strict validator re-derives a snapshot offline (candidate_review imports it for the v2 dossier), so edited passages,
stale catalogue rows, fabricated attribution and relabelled scopes are refused instead of trusted.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import http.client
import json
import os
import re
import urllib.parse

SCHEMA = "modops.candidate-research.v1"
RESULT = "modops.candidate-research-result.v1"
STATUSES = ("PLANNED", "CAPTURED", "PARTIAL")
# captured: the selected source identity was confirmed from the response AND at least one author document is retained; identity-only: identity
# confirmed but no author text retained; unavailable: the source, repository, release, mod, publication or selected file could not be confirmed
CANDIDATE_STATUSES = ("captured", "identity-only", "partial", "unavailable", "unsupported", "pending", "mismatch")
GAP_KINDS = ("absent", "error", "unsupported", "pending", "mismatch", "invalid", "too-large")
PENDING_CODES = ("FETCH_NOT_REQUESTED", "CANDIDATE_LIMIT", "HALTED_EARLIER")
GAME = "skyrimspecialedition"
OFFSET_UNIT = "unicode-code-points"
NOT_CAPTURED = "not-captured"

MAX_CANDIDATES = 32  # researched per run; every further row is listed as pending, never dropped
MAX_CALLS, MAX_DEADLINE = 200, 900
DEFAULT_CALLS, DEFAULT_DEADLINE = 60, 240
DOC_BYTES = 256 << 10  # one document's exact UTF-8 bytes
DOC_LINES = 8000
TOTAL_TEXT = 2 << 20  # all distinct documents together
DOCS_OUTPUT = 4 << 20  # serialized document records together
OUTPUT_LIMIT = 12 << 20  # whole snapshot; below the planner-input and evidence reader limits
PASSAGE_LINES, PASSAGE_CHARS = 50, 6000
MAX_DOCUMENTS = 4 * MAX_CANDIDATES
MAX_REQUIREMENTS = 200
FIELD_LIMIT = 8192  # one requirement string

SHA = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00")
TOPIC = re.compile(r"[a-z][a-z-]{0,31}")
CODE = re.compile(r"[A-Z][A-Z0-9_]{0,47}")
GITHUB_ID = re.compile(r"github\.([1-9][0-9]{0,18})\.([1-9][0-9]{0,18})")
ASSET_ID = re.compile(r"[1-9][0-9]{0,18}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
DIGEST_VALUE = re.compile(r"sha256:[0-9a-f]{64}")
URL_PATH_CHARS = re.compile(r"[A-Za-z0-9._~!$&'()*+,;=:@%/-]+")
SHA_ACCEPT = "application/vnd.github.sha"  # documented commit read that returns only the commit's SHA-1 as text
GITHUB_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
GITHUB_SHA_HEADERS = {"Accept": SHA_ACCEPT, "X-GitHub-Api-Version": "2022-11-28"}
COMMIT_TEXT_LIMIT = 128  # a 40-character SHA plus slack; anything larger is an unusable answer for that one source
DIGEST_STATES = {"not-published": "DIGEST_NOT_PUBLISHED", "unsupported": "ASSET_DIGEST_UNSUPPORTED"}
DIGEST_CODES = tuple(DIGEST_STATES.values())
# Gap codes that say the selected source identity could not be confirmed; a record that carries an observation never lists one.
ABSENCE_CODES = ("REPO_NOT_PUBLIC", "REPO_REDIRECTED", "RELEASE_ABSENT", "RELEASE_REDIRECTED", "MOD_ABSENT", "MOD_NOT_PUBLISHED", "FILE_NOT_LISTED")

LABELS = (
    "Documents are public author-written text captured by an explicit --fetch; the tool keeps them and does not read them for meaning.",
    "Document text is a decoded UTF-8 representation of normalized API JSON (a base64 file body or one exact string field), "
    "not raw HTTP bytes, not authenticated by the provider and not a rendered page.",
    "The commit SHA of a tag is the ASCII text of GitHub's commit-SHA media type, validated as exactly 40 hex characters; it is not a JSON response.",
    "README and licence text is kept only when the answer's own returned contents url names the same repository, path and the exact resolved commit as its ref; otherwise it is a gap and no text is kept.",
    "A candidate is captured only when its selected source identity was confirmed from the response and author text was kept; identity-only, unavailable, partial, unsupported, pending and mismatch rows are never complete research.",
    "A release asset digest that GitHub does not publish is a gap, not a mismatch and not a verification: the archive stays unverified because no asset is downloaded.",
    "Observed metadata strings are normalized (control characters replaced, length bounded); only document text is exact.",
    "Every statement is an unverified author assertion; absent or unavailable text is a gap, never proof of permission, deletion or incompatibility.",
    "A repository README or licence is author evidence about that repository at one commit only; it grants no right to the packaged mod, fonts or native payloads.",
    "Nexus mod-level fields describe the current mod page; the file description describes only the selected file; a selected old file need not match the latest mod version.",
    "Requirement entries are author assertions; a catalogue match by Nexus mod id never means the selected file satisfies the requirement.",
    "This snapshot is not source provenance, a review document, a rights, compatibility or ranking judgment, installation authority or acceptance.",
)
SCOPE_NOTE = ("counts cover only the researched catalogue; only a captured row has a confirmed selected source identity with author text, "
              "an identity-only row has none, and unavailable, partial, unsupported, pending and mismatch rows are not complete research; "
              "no requirement is resolved, no dependency is satisfied and no candidate is selected, ranked or approved by this snapshot")
NEXUS_SCOPE_NOTE = ("mod fields are the current mod page; file fields are the selected file only; the file version need not equal the mod version")
FLAGS = (("credentials_used", False), ("asset_downloaded", False), ("links_followed", False), ("semantic_review", False),
         ("rights_inferred", False), ("authorizes_install", False), ("accepted", False))
STATIC_LIMITS = {"candidates_researched": MAX_CANDIDATES, "document_bytes": DOC_BYTES, "document_lines": DOC_LINES,
                 "total_text_bytes": TOTAL_TEXT, "documents_output_bytes": DOCS_OUTPUT, "output_bytes": OUTPUT_LIMIT,
                 "passage_lines": PASSAGE_LINES, "passage_chars": PASSAGE_CHARS, "requirements_per_candidate": MAX_REQUIREMENTS}
TOP = ("schema", "id", "status", "qualification", "fetch_requested", "captured_at", "input", "limits", "calls", "stop", "candidates",
       "documents", "scope_view", "labels", "network_used", "credentials_used", "asset_downloaded", "links_followed", "semantic_review",
       "rights_inferred", "authorizes_install", "accepted")
DOC_KEYS = ("id", "kind", "scope", "representation", "assertion", "claims_authenticated", "offset_unit", "source", "observed_at",
            "bytes", "sha256", "lines", "text_base64", "passages")
RECORD_KEYS = ("candidate_id", "source_row_sha256", "community", "selector", "status", "observed", "documents", "requirements", "gaps")

# kind: (scope, representation, required source keys, constant source values)
DOC_SPECS = {
    "github-release-notes": ("release-tag", "normalized-json-field-utf8", ("api", "request", "repo", "tag", "release_id", "field"),
                             {"api": "github-rest", "request": "releases/tags", "field": "body"}),
    "github-readme": ("repository-at-commit", "decoded-contents-utf8",
                      ("api", "request", "repo", "tag", "commit_sha", "path", "blob_sha", "ref_requested", "response_url"),
                      {"api": "github-rest", "request": "readme"}),
    "github-license": ("repository-at-commit", "decoded-contents-utf8",
                       ("api", "request", "repo", "tag", "commit_sha", "path", "blob_sha", "ref_requested", "response_url", "detected_license"),
                       {"api": "github-rest", "request": "license"}),
    "nexus-mod-summary": ("mod-level-current", "normalized-json-field-utf8", ("api", "game", "mod_id", "field"),
                          {"api": "nexus-graphql-v2", "game": GAME, "field": "mod.summary"}),
    "nexus-file-description": ("file-level", "normalized-json-field-utf8", ("api", "game", "mod_id", "file_id", "field"),
                               {"api": "nexus-graphql-v2", "game": GAME, "field": "modFiles.description"}),
    "nexus-requirements": ("mod-level-current", "normalized-json-lines-utf8", ("api", "game", "mod_id", "field", "format"),
                           {"api": "nexus-graphql-v2", "game": GAME, "field": "mod.modRequirements.nexusRequirements.nodes",
                            "format": "jsonl-sorted-keys"}),
}


def fail(api, code, message):
    raise api.ModopsError("CANDIDATE_RESEARCH_" + code, message, "NEEDS_HUMAN")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canon_hash(value):
    """Same structural digest as candidate_review.row_hash: sorted keys, compact separators, UTF-8, no trailing newline."""
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def safe(value, limit=256):
    """A response-derived label made safe for the strict snapshot reader; unusable values become "unknown"."""
    if not isinstance(value, str):
        return "unknown"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "unknown"
    return CONTROL.sub(" ", value).strip()[:limit].strip() or "unknown"


def scalar(value):
    return value if type(value) is int else safe(value, 64)


def clean_code(code):
    text = re.sub(r"[^A-Z0-9_]", "_", str(code).upper())[:48]
    return text if CODE.fullmatch(text) else "E_" + text[:44]


def utf8(value):
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError:
        return None


def gap(topic, code, kind, detail):
    return {"topic": topic, "code": code, "kind": kind, "detail": safe(detail, 300)}


def add_gap(gaps, item):
    if item not in gaps and len(gaps) < 16:
        gaps.append(item)


def plain_path(value):
    return (isinstance(value, str) and 0 < len(value) <= 255 and not CONTROL.search(value) and not value.startswith("/") and "\\" not in value
            and all(part not in ("", ".", "..") for part in value.split("/")))


def derive_status(gaps, documents, observed):
    """Candidate status from the retained gaps, documents and response-derived observation. captured needs a confirmed selected source
    identity (a non-empty observation) and at least one kept author document; optional documents may still be absent."""
    kinds = {item["kind"] for item in gaps}
    if "unsupported" in kinds:
        return "unsupported"
    if "mismatch" in kinds:
        return "mismatch"
    if "pending" in kinds:
        return "pending"
    if kinds & {"error", "invalid", "too-large"}:
        return "partial"
    if not observed:
        return "unavailable"
    return "captured" if documents else "identity-only"


def overall_status(fetch, records):
    """PLANNED offline; CAPTURED only when every researched row is captured; otherwise PARTIAL, never complete."""
    if not fetch:
        return "PLANNED"
    return "CAPTURED" if all(rec["status"] == "captured" for rec in records) else "PARTIAL"


def contents_url_ok(repo, path, ref, url):
    """True only when a returned contents url is untrusted metadata that names exactly this repository, path and ref. It is parsed, never
    fetched: fixed https://api.github.com, the repository segment (case-insensitive), the payload path correctly percent-encoded, and a
    query that is exactly ref=<the full commit SHA> (no absent, duplicate, foreign, default-branch or different ref)."""
    if (not isinstance(url, str) or not isinstance(path, str) or not isinstance(ref, str) or not GIT_SHA.fullmatch(ref)
            or not 0 < len(url) <= 1024 or not url.isascii() or CONTROL.search(url) or "#" in url or " " in url or "\\" in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc != "api.github.com" or parts.fragment or parts.query != "ref=" + ref:
        return False
    prefix = "/repos/" + repo + "/contents/"
    if parts.path[:len(prefix)].casefold() != prefix.casefold():
        return False
    tail = parts.path[len(prefix):]
    if not URL_PATH_CHARS.fullmatch(tail) or tail.count("/") != path.count("/"):
        return False
    try:
        return urllib.parse.unquote(tail, errors="strict") == path
    except UnicodeDecodeError:
        return False


def digest_state(sel, observed):
    """The gap code a known catalogue SHA256 owes for the observed asset digest (None when nothing is owed). Re-derived from the retained
    observation, never from a flag the writer asserts."""
    if not observed or sel.get("kind") != "github-release" or sel["asset_sha256"] == "unknown":
        return None
    return DIGEST_STATES.get(observed["asset"]["digest_status"])


def passages(text, doc_id):
    """Deterministic bounded line/character passages over the exact text; offsets are Unicode code points."""
    lines = text.split("\n")
    starts, at = [], 0
    for line in lines:
        starts.append(at)
        at += len(line) + 1
    out, begin = [], 0
    while begin < len(lines):
        end, size = begin, 0
        while end < len(lines) and end - begin < PASSAGE_LINES and (end == begin or size + len(lines[end]) + 1 <= PASSAGE_CHARS):
            size += len(lines[end]) + 1
            end += 1
        start, stop = starts[begin], starts[end - 1] + len(lines[end - 1])
        out.append({"id": f"{doc_id}#p{len(out) + 1}", "line_start": begin + 1, "line_end": end, "char_start": start, "char_end": stop,
                    "sha256": digest(text[start:stop].encode("utf-8"))})
        begin = end
    return out


def selector_of(row):
    """(exact source selector, unsupported gap or None) of one catalogue row. Nothing is guessed from a latest release or a page."""
    src = row["source"]
    community = src["community"]
    route = src.get("retrieval", {"route": "manual"})

    def unsupported(code, detail):
        return ({"kind": "unsupported", "community": community, "route": route["route"]}, gap("source", code, "unsupported", detail))
    if community == "github" and route["route"] == "github-release":
        if route["tag"] == "latest":
            return unsupported("TAG_NOT_EXACT", "a release tag named latest cannot be told from a latest-release guess; research it manually")
        if not ASSET_ID.fullmatch(src["file_id"]):
            return unsupported("ASSET_ID_NOT_NUMERIC", "the GitHub asset id of the selected file is not a numeric id")
        found = GITHUB_ID.fullmatch(row["id"])
        return ({"kind": "github-release", "repo": route["repo"], "tag": route["tag"],
                 "repo_id": found.group(1) if found and found.group(2) == src["file_id"] else "not-bound",
                 "asset_id": src["file_id"], "asset_name": src["file_name"], "asset_sha256": src["sha256"], "release": src["release"],
                 "page_url": src["page_url"]}, None)
    if community == "nexus" and route["route"] == "nexus":
        if route["game"] != GAME or src["page_url"] != f"https://www.nexusmods.com/{GAME}/mods/{route['mod_id']}":
            return unsupported("NEXUS_SELECTOR_NOT_EXACT", "the Nexus selector is not the Skyrim Special Edition mod and file of its page")
        return ({"kind": "nexus-file", "game": GAME, "mod_id": route["mod_id"], "file_id": route["file_id"], "file_name": src["file_name"],
                 "version": row["version"], "page_url": src["page_url"]}, None)
    if community in ("github", "nexus"):
        return unsupported("SOURCE_ROUTE_NOT_EXACT", "the row lacks the exact " + community + " retrieval selector needed to bind source text")
    return unsupported("COMMUNITY_UNSUPPORTED", "no author-source reader exists for this community; read its source text manually")


def nexus_index(rows):
    """{Nexus mod id: sorted candidate ids} over the catalogue; only exact Skyrim SE selectors are indexed."""
    index = {}
    for cid, row in rows.items():
        selector, _ = selector_of(row)
        if selector["kind"] == "nexus-file":
            index.setdefault(selector["mod_id"], []).append(cid)
    return {mid: sorted(ids) for mid, ids in index.items()}


def derive_requirements(text, index):
    """Requirement entries from the exact requirements document text; a catalogue match is never a resolved dependency."""
    out = []
    for number, line in enumerate(text.split("\n"), 1):
        if not line:
            continue
        node = json.loads(line)
        if not isinstance(node, dict):
            raise ValueError("requirement line is not an object")
        mod_id = node.get("modId")
        mod_id = mod_id if type(mod_id) is int and mod_id > 0 else None
        external = node.get("externalRequirement") is True
        if external:
            link, ids = "external", []
        elif mod_id is None:
            link, ids = "no-id", []
        else:
            ids = list(index.get(mod_id, []))
            link = "catalogue-mod-match" if len(ids) == 1 else "unmatched" if not ids else "ambiguous"
        entry = {"line": number, "name": safe(node.get("modName")), "external": external, "link": link, "candidate_ids": ids, "resolved": False}
        if mod_id is not None:
            entry["mod_id"] = mod_id
        out.append(entry)
    return out


def derive_scope(records, documents):
    by_status = {name: 0 for name in CANDIDATE_STATUSES}
    by_community, kinds = {}, {}
    listed = {"listed": 0, "catalogue-mod-match": 0, "unmatched": 0, "ambiguous": 0, "external": 0, "no-id": 0}
    ids = {name: [] for name in ("unsupported", "pending", "mismatch", "partial", "unavailable", "identity-only")}
    unresolved = []
    confirmed = 0
    for rec in records:
        by_status[rec["status"]] += 1
        confirmed += bool(rec["observed"])
        by_community[rec["community"]] = by_community.get(rec["community"], 0) + 1
        if rec["status"] in ids:
            ids[rec["status"]].append(rec["candidate_id"])
        for req in rec["requirements"]:
            listed["listed"] += 1
            listed[req["link"]] += 1
            if req["link"] != "catalogue-mod-match":
                item = {"candidate_id": rec["candidate_id"], "line": req["line"], "link": req["link"]}
                if "mod_id" in req:
                    item["mod_id"] = req["mod_id"]
                unresolved.append(item)
    for doc in documents:
        kinds[doc["kind"]] = kinds.get(doc["kind"], 0) + 1
    return {"candidates": len(records), "by_status": by_status, "by_community": dict(sorted(by_community.items())),
            "documents": len(documents), "documents_by_kind": dict(sorted(kinds.items())), "unsupported": ids["unsupported"],
            "pending": ids["pending"], "mismatch": ids["mismatch"], "partial": ids["partial"], "unavailable": ids["unavailable"],
            "identity_only": ids["identity-only"], "identity_confirmed": confirmed, "requirements": listed,
            "unresolved_requirements": unresolved, "requirements_resolved": 0, "note": SCOPE_NOTE}


# ---------------------------------------------------------------- bounded transport

class Stop(Exception):
    """A source stop that ends the whole bounded capture; no retry and no probe follows."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


class SourceError(Exception):
    """A source answer that is unusable for one source only; the capture continues with the next one."""

    def __init__(self, code, detail, kind="invalid"):
        super().__init__(detail)
        self.code, self.detail, self.kind = code, detail, kind


class Moved(Exception):
    """A redirect, which is never followed."""


class Ctx:
    def __init__(self, api, max_calls, deadline_s):
        self.api, self.max_calls, self.calls, self.stop = api, max_calls, 0, None
        self.overall = api._AcqBudget(deadline_s, "candidate author-source research")
        self.documents, self.text_bytes, self.doc_bytes = {}, 0, 0
        self.github, self.nexus = {}, {}


def spend(ctx):
    if ctx.calls >= ctx.max_calls:
        raise Stop("CALL_BUDGET", "the bounded logical call budget is exhausted; nothing more is asked in this run")
    ctx.calls += 1


def read_text(api, response, host, budget, limit):
    """The ASCII text body of an answer, at most limit bytes within the budget; an oversize or non-ASCII body is an unusable answer for
    that one source, a truncated one a deferred stop."""
    length = response.header("Content-Length")
    if length is not None:
        if not re.fullmatch(r"\d{1,19}", length.strip()):
            raise SourceError("ANSWER_UNUSABLE", host + " announces an unreadable answer length")
        if int(length) > limit:
            raise SourceError("ANSWER_TOO_LARGE", f"{host} announces a text answer larger than {limit} bytes; it was not read", "too-large")
    chunks, size = [], 0
    try:
        while True:
            budget.left()
            block = response.read(limit + 1 - size)
            if not block:
                break
            size += len(block)
            if size > limit:
                raise SourceError("ANSWER_TOO_LARGE", f"{host} sent a text answer larger than {limit} bytes; it was not used", "too-large")
            chunks.append(block)
    except (OSError, http.client.HTTPException) as exc:
        raise api._acq_net_stop(exc, host, "reading the commit answer", budget) from None
    if length is not None and size != int(length):
        raise api._AcqStop("NETWORK_FAILED", "ACQUIRE_TRUNCATED", f"{host}: {size} of the {length.strip()} announced bytes arrived; nothing of it was used, rerun later", "DEFER")
    raw = b"".join(chunks)
    if not raw.isascii():
        raise SourceError("ANSWER_UNUSABLE", host + " sent a text answer that is not ASCII")
    return raw.decode("ascii")


def github_get(ctx, path, text_limit=None):
    """One credential-free GET through the shared no-redirect public transport; None for 404, which is never evidence of deletion. The
    answer is normalized JSON, or with text_limit the bounded ASCII text of the commit-SHA media type (never called JSON). An answer that
    is unusable or oversize ends only that source (SourceError); a rate limit, refusal, server error or the overall deadline stops the run."""
    api = ctx.api
    spend(ctx)
    response = None
    try:
        budget = api._AcqBudget(30, "GitHub author source answer", within=ctx.overall)
        response, host = api.acquire_get("https://api.github.com/" + path, GITHUB_SHA_HEADERS if text_limit else GITHUB_HEADERS,
                                         redirects=False, budget=budget)
        if response.status == 404:
            return None
        api._acq_answer(response, host, "public GitHub author source text")
        if text_limit:
            return read_text(api, response, host, budget, text_limit)
        return api._acq_json(response, host, "public GitHub author source text", budget)
    except SourceError:
        raise
    except Exception as exc:
        code = getattr(exc, "code", "")
        if code == "ACQUIRE_REDIRECT_REFUSED":
            raise Moved() from None
        if code == "ACQUIRE_API_INVALID":
            raise SourceError("ANSWER_UNUSABLE", safe(str(exc), 300), "too-large" if "larger than" in str(exc) else "invalid") from None
        raise Stop(clean_code(code or "SOURCE_ERROR"), safe(str(exc) or type(exc).__name__, 300)) from None
    finally:
        if response is not None:
            response.close()


def unusable(topic, exc):
    return gap(topic, clean_code(exc.code), exc.kind, exc.detail)


def nexus_query(api):
    """The mod_check query shape (mod fields, requirements, file description), plus the grounded modFiles uri."""
    return ("query($id: ID!) { mod(modId: $id, gameId: %d) { modId name version author summary category status adultContent updatedAt "
            "modRequirements { nexusRequirements { nodes { modId modName url notes externalRequirement } } } } "
            "modFiles(modId: $id, gameId: %d) { fileId name version category date description uri } }" % (api.NEXUS_GAME_ID, api.NEXUS_GAME_ID))


def nexus_get(ctx, mid):
    api = ctx.api
    spend(ctx)
    try:
        budget = api._AcqBudget(30, "Nexus author source answer", within=ctx.overall)
        budget.left()
        return api.nexus_discovery_query(nexus_query(api), {"id": str(mid)}, budget=budget)
    except Exception as exc:
        code = getattr(exc, "code", "SOURCE_ERROR")
        if code == "DISCOVERY_NEXUS_INVALID":  # a GraphQL-level answer problem, not an HTTP stop
            raise SourceError(clean_code(code), safe(str(exc), 300)) from None
        raise Stop(clean_code(code), safe(str(exc) or type(exc).__name__, 300)) from None


# ---------------------------------------------------------------- documents

def add_document(ctx, kind, source, raw, topic):
    """(document id, None) or (None, gap). raw is the exact UTF-8 text; ids are shared by identical source text."""
    scope, representation, _, _ = DOC_SPECS[kind]
    if not raw:
        return None, gap(topic, "EMPTY_DOCUMENT", "absent", "the source text is empty")
    if len(raw) > DOC_BYTES:
        return None, gap(topic, "DOCUMENT_TOO_LARGE", "too-large", f"the source text exceeds {DOC_BYTES} bytes and was not retained")
    if b"\x00" in raw:
        return None, gap(topic, "NOT_TEXT", "invalid", "the source text contains NUL bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, gap(topic, "NOT_UTF8", "invalid", "the source text is not valid UTF-8")
    lines = text.count("\n") + 1
    if lines > DOC_LINES:
        return None, gap(topic, "DOCUMENT_TOO_MANY_LINES", "too-large", f"the source text exceeds {DOC_LINES} lines and was not retained")
    sha = digest(raw)
    doc_id = "doc." + canon_hash({"kind": kind, "scope": scope, "source": source, "sha256": sha})[:24]
    if doc_id not in ctx.documents:
        doc = {"id": doc_id, "kind": kind, "scope": scope, "representation": representation, "assertion": "author-statement",
               "claims_authenticated": False, "offset_unit": OFFSET_UNIT, "source": source, "observed_at": ctx.api.utc_now(),
               "bytes": len(raw), "sha256": sha, "lines": lines, "text_base64": base64.b64encode(raw).decode("ascii"),
               "passages": passages(text, doc_id)}
        size = len(json.dumps(doc, ensure_ascii=False, indent=1))
        if ctx.text_bytes + len(raw) > TOTAL_TEXT or ctx.doc_bytes + size > DOCS_OUTPUT:
            return None, gap(topic, "SNAPSHOT_BUDGET", "too-large", "the snapshot's total text budget is exhausted; this document was not retained")
        ctx.text_bytes += len(raw)
        ctx.doc_bytes += size
        ctx.documents[doc_id] = doc
    return doc_id, None


def attach(ctx, rec, kind, source, raw, topic):
    doc_id, found = add_document(ctx, kind, source, raw, topic)
    if found:
        add_gap(rec["gaps"], found)
        return None
    ref = {"id": doc_id, "kind": kind}
    if ref not in rec["documents"]:
        rec["documents"].append(ref)
    return doc_id


def field_document(ctx, rec, kind, source, value, topic):
    """One exact string field as a document, or an honest absent/invalid gap."""
    if not isinstance(value, str) or not value.strip():
        add_gap(rec["gaps"], gap(topic, "NO_" + topic.upper().replace("-", "_"), "absent", "the source states no text here; that is not a statement of permission"))
        return None
    raw = utf8(value)
    if raw is None:
        add_gap(rec["gaps"], gap(topic, "NOT_UTF8", "invalid", "the source text cannot be encoded as UTF-8"))
        return None
    return attach(ctx, rec, kind, source, raw, topic)


# ---------------------------------------------------------------- GitHub

def decode_contents(topic, data, repo, ref):
    """({raw, path, blob_sha, url, license}, None) or (None, gap) for one contents-style answer. The Git blob SHA is recomputed, and the
    answer's own returned url must bind this repository, its path and exactly ref; otherwise no text is kept."""
    code = topic.upper()
    if (not isinstance(data, dict) or data.get("type") != "file" or not isinstance(data.get("sha"), str) or not GIT_SHA.fullmatch(data["sha"])
            or type(data.get("size")) is not int or data["size"] < 0 or not plain_path(data.get("path"))):
        return None, gap(topic, code + "_SHAPE", "invalid", "the answer is not one bounded file with a path, size and Git blob SHA")
    if not contents_url_ok(repo, data["path"], ref, data.get("url")):
        return None, gap(topic, code + "_REF_UNBOUND", "invalid",
                         "the answer's returned contents url does not name this repository, path and the exact resolved commit as its ref; no text was kept")
    if data.get("encoding") == "none" or data["size"] > DOC_BYTES:
        return None, gap(topic, code + "_TOO_LARGE", "too-large", f"the file exceeds {DOC_BYTES} bytes or has no inline content; it was not retained")
    content = data.get("content")
    if data.get("encoding") != "base64" or not isinstance(content, str) or len(content) > DOC_BYTES * 2:
        return None, gap(topic, code + "_SHAPE", "invalid", "the file content is not bounded base64")
    try:
        raw = base64.b64decode("".join(content.split()), validate=True)
    except (binascii.Error, ValueError):
        return None, gap(topic, code + "_ENCODING", "invalid", "the file content is not valid base64")
    if len(raw) != data["size"]:
        return None, gap(topic, code + "_SIZE", "invalid", "the decoded file size differs from the declared size")
    if hashlib.sha1(b"blob %d\x00" % len(raw) + raw, usedforsecurity=False).hexdigest() != data["sha"]:
        return None, gap(topic, code + "_BLOB_SHA", "invalid", "the decoded bytes do not match the returned Git blob SHA")
    return {"raw": raw, "path": data["path"], "blob_sha": data["sha"], "url": data["url"], "license": data.get("license")}, None


class GithubSource:
    """Memoized reads of one repository tag: repository, release, resolved commit, README and licence at that commit."""

    def __init__(self, ctx, repo, tag):
        self.ctx, self.repo, self.tag, self.memo = ctx, repo, tag, {}

    def step(self, name, fetch):
        if name not in self.memo:  # a Stop propagates uncached: the capture ends
            self.memo[name] = fetch()
        return self.memo[name]

    def repository(self):
        return self.step("repository", self._repository)

    def release(self):
        return self.step("release", self._release)

    def commit(self):
        return self.step("commit", self._commit)

    def readme(self):
        return self.step("readme", lambda: self._contents("readme"))

    def license(self):
        return self.step("license", lambda: self._contents("license"))

    def _repository(self):
        try:
            data = github_get(self.ctx, "repos/" + self.repo)
        except Moved:
            return None, gap("source", "REPO_REDIRECTED", "absent", "the public API redirected (renamed or moved repository); a redirect is never followed")
        except SourceError as exc:
            return None, unusable("source", exc)
        if data is None:
            return None, gap("source", "REPO_NOT_PUBLIC", "absent", "no public repository answered; this is not evidence of deletion")
        if (not isinstance(data, dict) or data.get("private") is not False or type(data.get("id")) is not int or data["id"] < 1
                or not isinstance(data.get("full_name"), str) or data["full_name"].casefold() != self.repo.casefold()):
            return None, gap("identity", "REPO_IDENTITY", "mismatch", "the repository identity or public visibility disagrees with the catalogue")
        return data, None

    def _release(self):
        try:
            data = github_get(self.ctx, "repos/%s/releases/tags/%s" % (self.repo, urllib.parse.quote(self.tag, safe="")))
        except Moved:
            return None, gap("release", "RELEASE_REDIRECTED", "absent", "the public API redirected the release request; a redirect is never followed")
        except SourceError as exc:
            return None, unusable("release", exc)
        if data is None:
            return None, gap("release", "RELEASE_ABSENT", "absent", "no public release answers for the exact tag; this is not evidence of deletion")
        if (not isinstance(data, dict) or data.get("draft") is not False or type(data.get("id")) is not int or type(data.get("prerelease")) is not bool
                or not isinstance(data.get("assets"), list) or len(data["assets"]) > 5000
                or not all(isinstance(item, dict) and type(item.get("id")) is int for item in data["assets"])
                or not (data.get("body") is None or isinstance(data["body"], str))):
            return None, gap("release", "RELEASE_SHAPE", "invalid", "the answer is not a bounded public non-draft release")
        if data.get("tag_name") != self.tag:
            return None, gap("identity", "RELEASE_TAG_MISMATCH", "mismatch", "the release answer names another tag than the catalogue selector")
        return data, None

    def _commit(self):
        """The full commit SHA the exact tag resolves to, read with the documented commit-SHA media type: a tiny ASCII body, not the commit's
        JSON with its file diffs."""
        try:
            text = github_get(self.ctx, "repos/%s/commits/tags/%s" % (self.repo, urllib.parse.quote(self.tag, safe="/")), COMMIT_TEXT_LIMIT)
        except Moved:
            return None, gap("commit", "COMMIT_REDIRECTED", "absent", "the public API redirected the commit request; a redirect is never followed")
        except SourceError as exc:
            return None, unusable("commit", exc)
        if text is None:
            return None, gap("commit", "COMMIT_ABSENT", "absent", "the exact tag does not resolve to a public commit")
        sha = text[:-1] if text.endswith("\n") else text
        if not GIT_SHA.fullmatch(sha):
            return None, gap("commit", "COMMIT_SHAPE", "invalid", "the commit answer is not exactly a 40-character lowercase hex commit SHA")
        return sha, None

    def _contents(self, topic):
        sha, found = self.commit()
        if found:
            return None, gap(topic, "COMMIT_UNRESOLVED", "absent", "no exact commit was resolved for the tag, so nothing is read from the default branch")
        try:
            data = github_get(self.ctx, "repos/%s/%s?%s" % (self.repo, topic, urllib.parse.urlencode({"ref": sha})))
        except Moved:
            return None, gap(topic, topic.upper() + "_REDIRECTED", "absent", "the public API redirected the request; a redirect is never followed")
        except SourceError as exc:
            return None, unusable(topic, exc)
        if data is None:
            return None, gap(topic, topic.upper() + "_ABSENT", "absent", "no public " + topic + " answers at the resolved commit; this is not a statement of permission")
        return decode_contents(topic, data, self.repo, sha)


def commit_request(tag):
    """How the commit SHA of a tag was read: the documented commit-SHA media type, an ASCII text answer (never JSON)."""
    return {"request": "commits/tags", "ref": "tags/" + tag, "accept": SHA_ACCEPT, "representation": "ascii-text-sha"}


def github_candidate(ctx, rec, row, sel, index):
    gaps = rec["gaps"]
    key = (sel["repo"].casefold(), sel["tag"])
    if key not in ctx.github:
        ctx.github[key] = GithubSource(ctx, sel["repo"], sel["tag"])
    source = ctx.github[key]
    repo, found = source.repository()
    if found:
        add_gap(gaps, found)
        return
    if sel["repo_id"] != "not-bound" and str(repo["id"]) != sel["repo_id"]:
        add_gap(gaps, gap("identity", "REPO_ID_MISMATCH", "mismatch", "the repository id differs from the id bound in the catalogue candidate id"))
        return
    release, found = source.release()
    if found:
        add_gap(gaps, found)
        return
    asset = next((item for item in release["assets"] if item["id"] == int(sel["asset_id"])), None)
    if asset is None:
        problem = gap("identity", "ASSET_ABSENT", "mismatch", "the selected asset id is not listed on the exact tagged release")
    elif sel["asset_name"] != "unknown" and asset.get("name") != sel["asset_name"]:
        problem = gap("identity", "ASSET_NAME_MISMATCH", "mismatch", "the release asset name differs from the catalogue file name")
    elif asset.get("state") != "uploaded":
        problem = gap("identity", "ASSET_STATE", "mismatch", "the selected release asset is not in the uploaded state")
    else:
        problem = None
    published = asset.get("digest") if asset is not None else None
    if published is None:
        digest_status, shown = "not-published", "none"
    elif isinstance(published, str) and DIGEST_VALUE.fullmatch(published):
        digest_status, shown = "sha256", published
    else:  # another algorithm, other casing or a non-string: never treated as equal to anything
        shown = safe(published, 80) if isinstance(published, str) else "unsupported-type"
        digest_status, shown = "unsupported", "unsupported-value" if DIGEST_VALUE.fullmatch(shown) else shown
    if problem is None and sel["asset_sha256"] != "unknown" and digest_status == "sha256" and shown != "sha256:" + sel["asset_sha256"]:
        problem = gap("identity", "ASSET_DIGEST_MISMATCH", "mismatch", "the release asset's published digest differs from the known catalogue SHA256")
    if problem:
        add_gap(gaps, problem)
        return
    rec["observed"] = {"repository": {"id": repo["id"], "full_name": safe(repo["full_name"]), "private": False},
                       "release": {"id": release["id"], "tag_name": sel["tag"], "draft": False, "prerelease": release["prerelease"]},
                       "asset": {"id": asset["id"], "name": safe(asset.get("name")), "state": "uploaded", "digest": shown, "digest_status": digest_status},
                       "commit_sha": "unresolved", "commit_request": commit_request(sel["tag"])}
    owed = digest_state(sel, rec["observed"])
    if owed == DIGEST_STATES["not-published"]:
        add_gap(gaps, gap("archive", owed, "absent", "GitHub publishes no digest for the selected asset, so the known catalogue SHA256 stays unverified "
                                                   "against the release (no asset is downloaded, nothing is inferred); this is not a mismatch"))
    elif owed:
        add_gap(gaps, gap("archive", owed, "invalid", "the asset's digest is not a lowercase sha256: value, so the known catalogue SHA256 stays unverified; "
                                                      "it is neither equal nor a mismatch"))
    field_document(ctx, rec, "github-release-notes",
                   {"api": "github-rest", "request": "releases/tags", "repo": sel["repo"], "tag": sel["tag"], "release_id": release["id"], "field": "body"},
                   release.get("body"), "release-notes")
    sha, found = source.commit()
    if found:
        add_gap(gaps, found)
        for topic in ("readme", "license"):
            add_gap(gaps, gap(topic, topic.upper() + "_UNRESOLVED", "absent", "no exact commit was resolved, so this document was not read"))
        return
    rec["observed"]["commit_sha"] = sha
    for topic in ("readme", "license"):
        item, found = getattr(source, topic)()
        if found:
            add_gap(gaps, found)
            continue
        src = {"api": "github-rest", "request": topic, "repo": sel["repo"], "tag": sel["tag"], "commit_sha": sha, "path": item["path"],
               "blob_sha": item["blob_sha"], "ref_requested": sha, "response_url": item["url"]}
        if topic == "license":
            license_info = item["license"] if isinstance(item["license"], dict) else {}
            src["detected_license"] = {name: safe(license_info.get(name), 128) for name in ("key", "name", "spdx_id")}
        attach(ctx, rec, "github-" + topic, src, item["raw"], topic)


# ---------------------------------------------------------------- Nexus

def nexus_fetch(ctx, mid):
    """(mod, files, gap) of one Nexus mod, cached per mod id for every candidate that names it."""
    try:
        data = nexus_get(ctx, mid)
    except SourceError as exc:
        return None, None, gap("source", exc.code, "error", exc.detail)
    mod, files = data.get("mod"), data.get("modFiles")
    if mod is None:
        return None, None, gap("source", "MOD_ABSENT", "absent", "the public Nexus API returned no such Skyrim SE mod; this is not evidence of deletion")
    if (not isinstance(mod, dict) or type(mod.get("modId")) is not int or mod["modId"] != mid or not isinstance(files, list) or len(files) > 5000
            or not all(isinstance(item, dict) for item in files)):
        return None, None, gap("source", "NEXUS_SHAPE", "invalid", "the Nexus answer is not the exact mod with a bounded file list")
    return mod, files, None


def requirement_lines(mod):
    """(sorted-key JSONL bytes, None) or (None, gap) for the mod's Nexus requirement nodes; (None, None) when none are listed."""
    block = mod.get("modRequirements")
    block = block.get("nexusRequirements") if isinstance(block, dict) else None
    nodes = block.get("nodes") if isinstance(block, dict) else None
    if nodes is None:
        return None, None
    if not isinstance(nodes, list) or not all(isinstance(node, dict) for node in nodes):
        return None, gap("requirements", "REQUIREMENTS_SHAPE", "invalid", "the requirement list is not a list of objects")
    if len(nodes) > MAX_REQUIREMENTS:
        return None, gap("requirements", "TOO_MANY_REQUIREMENTS", "too-large", f"more than {MAX_REQUIREMENTS} requirements were listed; none were retained")
    lines = []
    for node in nodes:
        mod_id = node.get("modId")
        if isinstance(mod_id, str) and re.fullmatch(r"[0-9]{1,10}", mod_id):
            mod_id = int(mod_id)
        item = {"modId": mod_id if type(mod_id) is int else None, "modName": node.get("modName"), "url": node.get("url"), "notes": node.get("notes"),
                "externalRequirement": node.get("externalRequirement")}
        if (any(not (item[name] is None or isinstance(item[name], str)) for name in ("modName", "url", "notes"))
                or not (item["externalRequirement"] is None or type(item["externalRequirement"]) is bool)):
            return None, gap("requirements", "REQUIREMENTS_SHAPE", "invalid", "a requirement has an unexpected field type")
        if any(isinstance(item[name], str) and len(item[name]) > FIELD_LIMIT for name in ("modName", "url", "notes")):
            return None, gap("requirements", "REQUIREMENT_FIELD_TOO_LARGE", "too-large", "a requirement field exceeds its bound; none were retained")
        lines.append(json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    raw = utf8("\n".join(lines))
    if raw is None:
        return None, gap("requirements", "NOT_UTF8", "invalid", "a requirement cannot be encoded as UTF-8")
    return raw, None


def nexus_candidate(ctx, rec, row, sel, index):
    api, gaps, mid = ctx.api, rec["gaps"], sel["mod_id"]
    if mid not in ctx.nexus:
        ctx.nexus[mid] = nexus_fetch(ctx, mid)
    mod, files, found = ctx.nexus[mid]
    if found:
        add_gap(gaps, found)
        return
    if mod.get("status") != "published":
        add_gap(gaps, gap("source", "MOD_NOT_PUBLISHED", "absent", "the public Nexus API does not list the mod as published; no text was captured"))
        return
    matches = [item for item in files if type(item.get("fileId")) is int and item["fileId"] == sel["file_id"]]
    if not matches:
        add_gap(gaps, gap("file", "FILE_NOT_LISTED", "absent", "the selected file id is not listed for the mod; a hidden or removed file is not evidence of anything else"))
        return
    if len(matches) > 1:
        add_gap(gaps, gap("file", "FILE_DUPLICATE", "invalid", "the file list names the selected file id more than once"))
        return
    file = matches[0]
    archive = file.get("uri")
    plain = isinstance(archive, str) and api.plain_archive_name(archive)
    if file.get("version") != sel["version"]:
        add_gap(gaps, gap("identity", "FILE_VERSION_MISMATCH", "mismatch", "the selected file's version differs from the catalogue version"))
        return
    if plain and sel["file_name"] != "unknown" and archive != sel["file_name"]:
        add_gap(gaps, gap("identity", "FILE_ARCHIVE_MISMATCH", "mismatch", "the selected file's archive name differs from the catalogue file name"))
        return
    rec["observed"] = {"mod": {"mod_id": mid, "name": safe(mod.get("name")), "version": safe(mod.get("version")), "author": safe(mod.get("author")),
                               "status": "published", "updated_at": scalar(mod.get("updatedAt"))},
                       "file": {"file_id": sel["file_id"], "name": safe(file.get("name")), "version": sel["version"],
                                "category": safe(file.get("category"), 64), "date": scalar(file.get("date")),
                                "archive": safe(archive, 255) if plain else "unknown"},
                       "scope_note": NEXUS_SCOPE_NOTE}
    base = {"api": "nexus-graphql-v2", "game": GAME, "mod_id": mid}
    field_document(ctx, rec, "nexus-mod-summary", base | {"field": "mod.summary"}, mod.get("summary"), "mod-summary")
    field_document(ctx, rec, "nexus-file-description", base | {"file_id": sel["file_id"], "field": "modFiles.description"},
                   file.get("description"), "file-description")
    raw, found = requirement_lines(mod)
    if found:
        add_gap(gaps, found)
    elif not raw:
        # An empty or missing requirement list does not establish that the mod has no dependencies: it is a gap, never "none".
        add_gap(gaps, gap("requirements", "NO_REQUIREMENTS_LISTED", "absent",
                          "the API lists no Nexus requirements; that does not establish that the mod has no dependencies"))
    elif attach(ctx, rec, "nexus-requirements", base | {"field": "mod.modRequirements.nexusRequirements.nodes", "format": "jsonl-sorted-keys"},
                raw, "requirements"):
        rec["requirements"] = derive_requirements(raw.decode("utf-8"), index)


# ---------------------------------------------------------------- capture

def limits(max_calls, deadline_s):
    return dict(STATIC_LIMITS, max_calls=max_calls, deadline_s=deadline_s)


def build(api, binding, meta, rows, order, fetch, max_calls, deadline_s):
    """The research snapshot of the exact catalogue rows. Offline (fetch False) nothing is read and every row is a planned gap."""
    index = nexus_index(rows)
    ctx = None
    if fetch:
        selectors = [selector_of(rows[cid])[0] for cid in order]
        if any(s["kind"] == "github-release" for s in selectors) and os.environ.get("MODOPS_GITHUB_OFFLINE") == "1":
            raise api.ModopsError("DISCOVERY_OFFLINE", "--fetch is disabled by MODOPS_GITHUB_OFFLINE=1", "DEFER")
        if any(s["kind"] == "nexus-file" for s in selectors) and os.environ.get("MODOPS_NEXUS_OFFLINE") == "1":
            raise api.ModopsError("DISCOVERY_OFFLINE", "--fetch is disabled by MODOPS_NEXUS_OFFLINE=1", "DEFER")
        ctx = Ctx(api, max_calls, deadline_s)
    started = api.utc_now() if fetch else NOT_CAPTURED
    records, researched = [], 0
    for cid in order:
        row = rows[cid]
        sel, unsupported = selector_of(row)
        rec = {"candidate_id": cid, "source_row_sha256": canon_hash(row), "community": row["source"]["community"], "selector": sel,
               "status": "pending", "observed": {}, "documents": [], "requirements": [], "gaps": []}
        records.append(rec)
        if unsupported:
            rec["gaps"].append(unsupported)
        elif not fetch:
            rec["gaps"].append(gap("candidate", "FETCH_NOT_REQUESTED", "pending", "offline plan only; --fetch is the only network consent"))
        elif ctx.stop is not None:
            rec["gaps"].append(gap("candidate", "HALTED_EARLIER", "pending", "an earlier source stop ended this bounded capture: " + ctx.stop["reason"]))
        elif researched >= MAX_CANDIDATES:
            rec["gaps"].append(gap("candidate", "CANDIDATE_LIMIT", "pending", f"at most {MAX_CANDIDATES} candidates are researched per run; rerun with a smaller catalogue"))
        else:
            researched += 1
            try:
                (github_candidate if sel["kind"] == "github-release" else nexus_candidate)(ctx, rec, row, sel, index)
            except Stop as stop:
                ctx.stop = {"reason": stop.code, "detail": stop.detail}
                add_gap(rec["gaps"], gap("source", stop.code, "error", stop.detail))
        rec["status"] = derive_status(rec["gaps"], rec["documents"], rec["observed"])
    docs = list(ctx.documents.values()) if ctx else []
    status = overall_status(fetch, records)
    out = {"schema": SCHEMA, "id": "research." + binding["sha256"][:12], "status": status, "qualification": "unreviewed",
           "fetch_requested": fetch, "captured_at": started,
           "input": {"catalogue_sha256": binding["sha256"], "catalogue_bytes": binding["bytes"], "catalogue_id": meta["id"], "candidates": len(records)},
           "limits": limits(max_calls, deadline_s), "calls": {"logical": ctx.calls if ctx else 0},
           "stop": dict(ctx.stop) if ctx and ctx.stop else {"reason": "none", "detail": "none"},
           "candidates": records, "documents": docs, "scope_view": derive_scope(records, docs), "labels": list(LABELS),
           "network_used": bool(ctx and ctx.calls)}
    out.update(FLAGS)
    return out


# ---------------------------------------------------------------- strict validation

def check_gaps(api, gaps, where):
    api._pv_list(gaps, where + ".gaps", 16, lambda v, w: api._pv_obj(v, w, ("topic", "code", "kind", "detail")))
    for item in gaps:
        api._pv_str(item["topic"], where + ".gap.topic", TOPIC, 32)
        api._pv_str(item["code"], where + ".gap.code", CODE, 48)
        api._pv_enum(item["kind"], where + ".gap.kind", GAP_KINDS)
        api._pv_str(item["detail"], where + ".gap.detail", limit=300)
    return gaps


def check_selector(api, sel, where):
    if not isinstance(sel, dict):
        api._pv_fail(where + ".selector", "must be an object")
    kind = api._pv_enum(sel.get("kind"), where + ".selector.kind", ("github-release", "nexus-file", "unsupported"))
    if kind == "github-release":
        api._pv_obj(sel, where + ".selector", ("kind", "repo", "tag", "repo_id", "asset_id", "asset_name", "asset_sha256", "release", "page_url"))
        api._pv_retrieval({"route": "github-release", "repo": sel["repo"], "tag": sel["tag"]}, where + ".selector", {})
        api._pv_str(sel["repo_id"], where + ".selector.repo_id", re.compile(r"[1-9][0-9]{0,18}|not-bound"), 19)
        api._pv_str(sel["asset_id"], where + ".selector.asset_id", ASSET_ID, 19)
        api._pv_str(sel["asset_name"], where + ".selector.asset_name", limit=255)
        api._pv_str(sel["asset_sha256"], where + ".selector.asset_sha256", re.compile(r"[0-9a-f]{64}|unknown"), 64)
        api._pv_str(sel["release"], where + ".selector.release", limit=128)
        api._pv_url(sel["page_url"], where + ".selector.page_url")
    elif kind == "nexus-file":
        api._pv_obj(sel, where + ".selector", ("kind", "game", "mod_id", "file_id", "file_name", "version", "page_url"))
        api._pv_enum(sel["game"], where + ".selector.game", (GAME,))
        api._pv_int(sel["mod_id"], where + ".selector.mod_id", 1, 2 ** 31 - 1)
        api._pv_int(sel["file_id"], where + ".selector.file_id", 1, 2 ** 31 - 1)
        api._pv_str(sel["file_name"], where + ".selector.file_name", limit=255)
        api._pv_str(sel["version"], where + ".selector.version", limit=64)
        api._pv_url(sel["page_url"], where + ".selector.page_url")
    else:
        api._pv_obj(sel, where + ".selector", ("kind", "community", "route"))
        api._pv_id(sel["community"], where + ".selector.community")
        api._pv_enum(sel["route"], where + ".selector.route", api.NEW_PLAN_ROUTES)
    return sel


def check_source(api, kind, source, where):
    _, _, keys, constants = DOC_SPECS[kind]
    api._pv_obj(source, where, keys)
    for name, expected in constants.items():
        if source[name] != expected:
            api._pv_fail(where + "." + name, "must be " + expected)
    if kind.startswith("github-"):
        api._pv_retrieval({"route": "github-release", "repo": source["repo"], "tag": source["tag"]}, where, {})
    else:
        api._pv_int(source["mod_id"], where + ".mod_id", 1, 2 ** 31 - 1)
        if "file_id" in source:
            api._pv_int(source["file_id"], where + ".file_id", 1, 2 ** 31 - 1)
    if kind == "github-release-notes":
        api._pv_int(source["release_id"], where + ".release_id", 1, 2 ** 63 - 1)
    if "commit_sha" in source:
        for name in ("commit_sha", "blob_sha", "ref_requested"):
            api._pv_str(source[name], where + "." + name, GIT_SHA, 40)
        if source["ref_requested"] != source["commit_sha"]:
            api._pv_fail(where, "the file must have been requested at the exact resolved commit")
        if not plain_path(source["path"]):
            api._pv_fail(where + ".path", "is not a plain repository path")
        api._pv_str(source["response_url"], where + ".response_url", limit=1024)
        if not contents_url_ok(source["repo"], source["path"], source["commit_sha"], source["response_url"]):  # the same server-binding the capture enforced
            fail(api, "REF_UNBOUND", "the returned contents url does not name this repository, path and the exact resolved commit as its ref")
    if "detected_license" in source:
        api._pv_obj(source["detected_license"], where + ".detected_license", ("key", "name", "spdx_id"))
        for name in ("key", "name", "spdx_id"):
            api._pv_str(source["detected_license"][name], where + ".detected_license." + name, limit=128)
    return source


def check_document(api, doc, where):
    """(text, raw bytes) of one document after re-deriving its id, digest, line count and every passage."""
    api._pv_obj(doc, where, DOC_KEYS)
    kind = api._pv_enum(doc["kind"], where + ".kind", tuple(DOC_SPECS))
    scope, representation, _, _ = DOC_SPECS[kind]
    if (doc["scope"] != scope or doc["representation"] != representation or doc["assertion"] != "author-statement"
            or doc["claims_authenticated"] is not False or doc["offset_unit"] != OFFSET_UNIT):
        api._pv_fail(where, "scope, representation or assertion label differs from the document kind")
    check_source(api, kind, doc["source"], where + ".source")
    api._pv_str(doc["observed_at"], where + ".observed_at", STAMP, 32)
    encoded = api._pv_str(doc["text_base64"], where + ".text_base64", limit=DOC_BYTES * 4 // 3 + 16)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        api._pv_fail(where + ".text_base64", "is not valid base64")
    if base64.b64encode(raw).decode("ascii") != encoded or not raw or len(raw) > DOC_BYTES or b"\x00" in raw:
        api._pv_fail(where + ".text_base64", "is not canonical, bounded, non-empty text")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        api._pv_fail(where + ".text_base64", "is not valid UTF-8")
    if (type(doc["bytes"]) is not int or doc["bytes"] != len(raw) or doc["sha256"] != digest(raw) or type(doc["lines"]) is not int
            or doc["lines"] != text.count("\n") + 1 or doc["lines"] > DOC_LINES):
        api._pv_fail(where, "byte count, SHA256 or line count differs from the retained text")
    if doc["id"] != "doc." + canon_hash({"kind": kind, "scope": scope, "source": doc["source"], "sha256": doc["sha256"]})[:24]:
        api._pv_fail(where + ".id", "is not the deterministic id of this kind, source and text")
    if doc["passages"] != passages(text, doc["id"]):
        api._pv_fail(where + ".passages", "differ from the passages derived from the retained text")
    if kind in ("github-readme", "github-license") and hashlib.sha1(b"blob %d\x00" % len(raw) + raw, usedforsecurity=False).hexdigest() != doc["source"]["blob_sha"]:
        api._pv_fail(where, "the retained bytes do not match the recorded Git blob SHA")
    return text, raw


def check_observed(api, observed, sel, where):
    if not isinstance(observed, dict):
        api._pv_fail(where, "observed must be an object")
    if not observed:
        return
    if sel["kind"] == "github-release":
        api._pv_obj(observed, where, ("repository", "release", "asset", "commit_sha", "commit_request"))
        repo = api._pv_obj(observed["repository"], where + ".repository", ("id", "full_name", "private"))
        api._pv_int(repo["id"], where + ".repository.id", 1, 2 ** 63 - 1)
        api._pv_str(repo["full_name"], where + ".repository.full_name", limit=256)
        if repo["private"] is not False or repo["full_name"].casefold() != sel["repo"].casefold():
            api._pv_fail(where, "repository facts differ from the selector")
        release = api._pv_obj(observed["release"], where + ".release", ("id", "tag_name", "draft", "prerelease"))
        api._pv_int(release["id"], where + ".release.id", 1, 2 ** 63 - 1)
        if release["tag_name"] != sel["tag"] or release["draft"] is not False or type(release["prerelease"]) is not bool:
            api._pv_fail(where, "release facts differ from the selector")
        asset = api._pv_obj(observed["asset"], where + ".asset", ("id", "name", "state", "digest", "digest_status"))
        if asset["id"] != int(sel["asset_id"]) or asset["state"] != "uploaded":
            api._pv_fail(where, "asset facts differ from the selector")
        api._pv_str(asset["name"], where + ".asset.name", limit=256)
        api._pv_str(asset["digest"], where + ".asset.digest", limit=80)
        if sel["asset_name"] != "unknown" and asset["name"] != sel["asset_name"]:
            api._pv_fail(where, "asset name differs from the selector")
        # The digest state is re-derived from the retained digest string: a missing digest is a gap (never a mismatch), an unsupported form is
        # never equal to anything, and only a published sha256 that equals a known catalogue SHA256 can sit beside an observation.
        state = api._pv_enum(asset["digest_status"], where + ".asset.digest_status", ("sha256", "not-published", "unsupported"))
        if (state == "sha256") != bool(DIGEST_VALUE.fullmatch(asset["digest"])) or (state == "not-published") != (asset["digest"] == "none" and state != "unsupported"):
            api._pv_fail(where + ".asset.digest", "differs from the digest state it is labelled with")
        if state == "sha256" and sel["asset_sha256"] != "unknown" and asset["digest"] != "sha256:" + sel["asset_sha256"]:
            api._pv_fail(where, "a published asset digest that differs from the known catalogue SHA256 is a mismatch, not an observation")
        api._pv_str(observed["commit_sha"], where + ".commit_sha", re.compile(r"[0-9a-f]{40}|unresolved"), 40)
        if observed["commit_request"] != commit_request(sel["tag"]):
            api._pv_fail(where + ".commit_request", "differs from the documented commit-SHA text read of the selected tag")
        if sel["repo_id"] != "not-bound" and str(repo["id"]) != sel["repo_id"]:
            api._pv_fail(where, "repository id differs from the selector")
    elif sel["kind"] == "nexus-file":
        api._pv_obj(observed, where, ("mod", "file", "scope_note"))
        mod = api._pv_obj(observed["mod"], where + ".mod", ("mod_id", "name", "version", "author", "status", "updated_at"))
        file = api._pv_obj(observed["file"], where + ".file", ("file_id", "name", "version", "category", "date", "archive"))
        if mod["mod_id"] != sel["mod_id"] or file["file_id"] != sel["file_id"] or file["version"] != sel["version"] or mod["status"] != "published":
            api._pv_fail(where, "mod or file facts differ from the selector")
        for name in ("name", "version", "author"):
            api._pv_str(mod[name], where + ".mod." + name, limit=256)
        for name in ("name", "category", "archive"):
            api._pv_str(file[name], where + ".file." + name, limit=256)
        for value in (mod["updated_at"], file["date"]):
            if type(value) is not int:
                api._pv_str(value, where + ".timestamp", limit=64)
        if observed["scope_note"] != NEXUS_SCOPE_NOTE:
            api._pv_fail(where + ".scope_note", "differs from the fixed scope note")
    else:
        api._pv_fail(where, "an unsupported selector has no observation")


def doc_matches(sel, observed, doc):
    source, kind = doc["source"], doc["kind"]
    if kind.startswith("github-"):
        if (sel["kind"] != "github-release" or source["repo"].casefold() != sel["repo"].casefold() or source["tag"] != sel["tag"] or not observed):
            return False
        if kind == "github-release-notes":
            return observed["release"]["id"] == source["release_id"]
        return observed["commit_sha"] == source["commit_sha"]
    if sel["kind"] != "nexus-file" or source["mod_id"] != sel["mod_id"] or not observed:
        return False
    return kind != "nexus-file-description" or source["file_id"] == sel["file_id"]


def check_record(api, rec, where, docs, catalogue, index, fetch, used):
    api._pv_obj(rec, where, RECORD_KEYS)
    cid = api._pv_id(rec["candidate_id"], where + ".candidate_id")
    api._pv_str(rec["source_row_sha256"], where + ".source_row_sha256", SHA, 64)
    api._pv_id(rec["community"], where + ".community")
    status = api._pv_enum(rec["status"], where + ".status", CANDIDATE_STATUSES)
    gaps = check_gaps(api, rec["gaps"], where)
    sel = check_selector(api, rec["selector"], where)
    if catalogue is not None:
        row = catalogue["rows"][cid]
        derived, unsupported = selector_of(row)
        if rec["source_row_sha256"] != canon_hash(row) or rec["community"] != row["source"]["community"] or sel != derived:
            fail(api, "STALE", "candidate " + cid + " no longer matches the exact catalogue row and selector this snapshot binds")
        if (unsupported is not None) != (status == "unsupported") or (unsupported is not None and gaps != [unsupported]):
            fail(api, "STALE", "candidate " + cid + " has the wrong unsupported-source gap for its catalogue row")
    if (sel["kind"] == "unsupported") != (status == "unsupported"):
        api._pv_fail(where, "only an unsupported selector has the unsupported status")
    api._pv_list(rec["documents"], where + ".documents", 4, lambda v, w: api._pv_obj(v, w, ("id", "kind")))
    kinds = []
    for ref in rec["documents"]:
        found = docs.get(ref["id"])
        if found is None or found[0]["kind"] != ref["kind"]:
            api._pv_fail(where + ".documents", "references a document that is absent or of another kind")
        kinds.append(ref["kind"])
        used.add(ref["id"])
    if len(set(kinds)) != len(kinds):
        api._pv_fail(where + ".documents", "one document per kind")
    check_observed(api, rec["observed"], sel, where + ".observed")
    for ref in rec["documents"]:
        if not doc_matches(sel, rec["observed"], docs[ref["id"]][0]):
            fail(api, "ATTRIBUTION", "document " + ref["id"] + " is not attributable to the exact selector of candidate " + cid)
    if derive_status(gaps, rec["documents"], rec["observed"]) != status:
        api._pv_fail(where + ".status", "differs from the status its gaps, documents and retained observation imply")
    if status in ("pending", "unsupported", "mismatch", "unavailable") and (rec["documents"] or rec["observed"]):
        api._pv_fail(where, "a " + status + " candidate carries no observation or document")
    if status in ("unavailable", "identity-only") and not gaps:
        api._pv_fail(where, "a " + status + " candidate names the gap that explains it")
    if rec["observed"] and any(item["code"] in ABSENCE_CODES for item in gaps):
        fail(api, "IDENTITY", "candidate " + cid + " lists a source-absence gap beside a confirmed source identity")
    owed = digest_state(sel, rec["observed"])
    if {item["code"] for item in gaps if item["code"] in DIGEST_CODES} != ({owed} if owed else set()):
        fail(api, "DIGEST", "candidate " + cid + " must list exactly the digest gap its retained asset digest owes: a missing or unsupported digest is a gap")
    if any(item["kind"] != ("absent" if item["code"] == DIGEST_STATES["not-published"] else "invalid") for item in gaps if item["code"] in DIGEST_CODES):
        fail(api, "DIGEST", "candidate " + cid + " labels a digest gap with the wrong kind")
    if status == "pending" and (len(gaps) != 1 or gaps[0]["code"] not in PENDING_CODES or (gaps[0]["code"] == "FETCH_NOT_REQUESTED") != (not fetch)):
        api._pv_fail(where, "a pending candidate has exactly one pending gap consistent with the fetch request")
    if status == "mismatch" and any(item["kind"] != "mismatch" for item in gaps):
        api._pv_fail(where, "a mismatch candidate lists only identity mismatches")
    if not fetch and status not in ("pending", "unsupported"):
        api._pv_fail(where, "an offline plan holds no captured candidate")
    requirements = rec["requirements"]
    api._pv_list(requirements, where + ".requirements", MAX_REQUIREMENTS, lambda v, w: api._pv_obj(
        v, w, ("line", "name", "external", "link", "candidate_ids", "resolved"), ("mod_id",)))
    sources = [ref for ref in rec["documents"] if ref["kind"] == "nexus-requirements"]
    if not sources:
        if requirements:
            api._pv_fail(where + ".requirements", "requirements need their requirements document")
    elif catalogue is not None:
        try:
            derived_requirements = derive_requirements(docs[sources[0]["id"]][1], index)
        except ValueError:
            api._pv_fail(where + ".requirements", "the requirements document is not sorted-key JSON lines")
        if requirements != derived_requirements:
            fail(api, "STALE", "requirement links of candidate " + cid + " differ from those derived from its document and the catalogue")
    else:
        for item in requirements:
            api._pv_int(item["line"], where + ".requirement.line", 1, DOC_LINES)
            api._pv_enum(item["link"], where + ".requirement.link", ("catalogue-mod-match", "unmatched", "ambiguous", "external", "no-id"))
            if item["resolved"] is not False or type(item["external"]) is not bool:
                api._pv_fail(where + ".requirements", "a requirement is never resolved by research")
    return cid


def validate(api, data, catalogue=None, captured=False):
    """Strictly validate and re-derive one snapshot. catalogue = {binding, id, rows, order} also re-derives every selector, row hash,
    attribution and requirement link from the exact catalogue; captured refuses an offline plan. Returns data; never trusts a
    reported scope, status, count or digest."""
    where = "candidate research"
    api._pv_obj(data, where, TOP)
    api._pv_enum(data["schema"], where + ".schema", (SCHEMA,))
    api._pv_id(data["id"], where + ".id")
    status = api._pv_enum(data["status"], where + ".status", STATUSES)
    api._pv_enum(data["qualification"], where + ".qualification", ("unreviewed",))
    for name, expected in FLAGS:
        if data[name] is not expected:
            fail(api, "FLAG", name + " must be false: research grants no authority")
    for name in ("fetch_requested", "network_used"):
        if type(data[name]) is not bool:
            api._pv_fail(where + "." + name, "must be true or false")
    if data["labels"] != list(LABELS):
        fail(api, "LABELS", "the fixed scope labels were edited")
    fetch = data["fetch_requested"]
    if fetch:
        api._pv_str(data["captured_at"], where + ".captured_at", STAMP, 32)
    elif data["captured_at"] != NOT_CAPTURED:
        api._pv_fail(where + ".captured_at", "an offline plan has no capture time")
    if (status == "PLANNED") == fetch:
        api._pv_fail(where + ".status", "PLANNED exactly when no fetch was requested")
    if captured and status == "PLANNED":
        fail(api, "NOT_CAPTURED", "an offline planned status is not captured research evidence")
    info = api._pv_obj(data["input"], where + ".input", ("catalogue_sha256", "catalogue_bytes", "catalogue_id", "candidates"))
    api._pv_str(info["catalogue_sha256"], where + ".input.catalogue_sha256", SHA, 64)
    api._pv_int(info["catalogue_bytes"], where + ".input.catalogue_bytes", 1, api.NEW_PLAN_INPUT_LIMIT)
    api._pv_id(info["catalogue_id"], where + ".input.catalogue_id")
    lim = api._pv_obj(data["limits"], where + ".limits", tuple(STATIC_LIMITS) + ("max_calls", "deadline_s"))
    for name, expected in STATIC_LIMITS.items():
        if lim[name] != expected:
            fail(api, "LIMITS", "the fixed bounds were edited")
    api._pv_int(lim["max_calls"], where + ".limits.max_calls", 1, MAX_CALLS)
    api._pv_int(lim["deadline_s"], where + ".limits.deadline_s", 10, MAX_DEADLINE)
    calls = api._pv_obj(data["calls"], where + ".calls", ("logical",))
    api._pv_int(calls["logical"], where + ".calls.logical", 0, lim["max_calls"])
    if data["network_used"] != (calls["logical"] > 0) or (not fetch and calls["logical"]):
        api._pv_fail(where + ".calls", "network use must match the recorded calls")
    stop = api._pv_obj(data["stop"], where + ".stop", ("reason", "detail"))
    api._pv_str(stop["reason"], where + ".stop.reason", re.compile(r"none|[A-Z][A-Z0-9_]{0,47}"), 48)
    api._pv_str(stop["detail"], where + ".stop.detail", limit=300)
    if status == "CAPTURED" and stop["reason"] != "none":
        api._pv_fail(where + ".stop", "a complete capture has no source stop")
    if catalogue is not None:
        binding = catalogue["binding"]
        if (info["catalogue_sha256"] != binding["sha256"] or info["catalogue_bytes"] != binding["bytes"] or info["catalogue_id"] != catalogue["id"]
                or data["id"] != "research." + binding["sha256"][:12]):
            fail(api, "STALE", "the snapshot does not bind the exact input catalogue bytes")
    api._pv_list(data["documents"], where + ".documents", MAX_DOCUMENTS, lambda v, w: None)
    docs, total = {}, 0
    for i, doc in enumerate(data["documents"]):
        text, raw = check_document(api, doc, f"{where}.documents[{i}]")
        if doc["id"] in docs:
            api._pv_fail(where + ".documents", "duplicate document id")
        docs[doc["id"]] = (doc, text)
        total += len(raw)
    if total > TOTAL_TEXT or (not fetch and docs):
        api._pv_fail(where + ".documents", "document text exceeds the snapshot bound, or an offline plan holds documents")
    api._pv_list(data["candidates"], where + ".candidates", 5000, lambda v, w: None, 1)
    if info["candidates"] != len(data["candidates"]):
        api._pv_fail(where + ".input.candidates", "differs from the number of candidate records")
    index = nexus_index(catalogue["rows"]) if catalogue is not None else None
    ids, used = [], set()
    for i, rec in enumerate(data["candidates"]):
        if catalogue is not None and (not isinstance(rec, dict) or not isinstance(rec.get("candidate_id"), str)
                                      or rec["candidate_id"] not in catalogue["rows"]):
            fail(api, "STALE", "a research record names a candidate that is not in the catalogue")
        ids.append(check_record(api, rec, f"{where}.candidates[{i}]", docs, catalogue, index, fetch, used))
    if len(set(ids)) != len(ids) or (catalogue is not None and ids != catalogue["order"]):
        fail(api, "COVERAGE", "research must cover every catalogue candidate exactly once, in catalogue order")
    if used != set(docs):
        fail(api, "ATTRIBUTION", "every document must be referenced by a candidate; no detached text")
    if status != overall_status(fetch, data["candidates"]):
        api._pv_fail(where + ".status", "CAPTURED needs every row captured with a confirmed source identity; any other row makes the snapshot PARTIAL")
    if data["scope_view"] != derive_scope(data["candidates"], data["documents"]):
        fail(api, "SCOPE", "the scope view differs from the one derived from the candidate records")
    if len(api.plan_json_bytes(data)) > OUTPUT_LIMIT:
        fail(api, "SIZE", "the snapshot exceeds its bounded serialized size")
    return data


def references(data, evidence_id):
    """{candidate id: exact reference the v2 review draft records}: record digest, status and each document's scope, digest, passages."""
    docs = {doc["id"]: doc for doc in data["documents"]}
    out = {}
    for rec in data["candidates"]:
        out[rec["candidate_id"]] = {
            "evidence": evidence_id, "record_sha256": canon_hash(rec), "status": rec["status"],
            "documents": [{"id": ref["id"], "kind": ref["kind"], "scope": docs[ref["id"]]["scope"], "sha256": docs[ref["id"]]["sha256"],
                           "passages": len(docs[ref["id"]]["passages"])} for ref in rec["documents"]]}
    return out


def import_snapshot(api, raw, path, catalogue):
    """Strictly parse and validate saved snapshot bytes against the exact catalogue; only a captured or partial one is evidence."""
    data, binding = api.plan_input(path, "research snapshot", data=raw)
    return validate(api, data, catalogue, captured=True), binding


# ---------------------------------------------------------------- command

def destinations(api, args):
    """Create-only outputs outside inputs and protected roots, exactly as the review bridge checks them."""
    api.toolkit_sibling("candidate_review").destinations(api, args)


def run(api, args):
    review = api.toolkit_sibling("candidate_review")
    if not hasattr(args, "candidate_review_guard"):
        destinations(api, args)
    snapshot = review.Snapshot(api)
    args.candidate_review_recheck = snapshot.recheck
    fetch = getattr(args, "fetch", False)
    if type(fetch) is not bool:
        api._pv_fail("research-candidates.fetch", "must be a boolean")
    max_calls = api._pv_int(getattr(args, "max_calls", DEFAULT_CALLS), "--max-calls", 1, MAX_CALLS)
    deadline_s = api._pv_int(getattr(args, "deadline_s", DEFAULT_DEADLINE), "--deadline-s", 10, MAX_DEADLINE)
    raw = snapshot.read(args.candidates, api.NEW_PLAN_INPUT_LIMIT, "research catalogue")
    source, binding = api.plan_input(args.candidates, "research catalogue", data=raw)
    meta, rows = api.plan_candidates(source)
    if meta["qualification"] != "unreviewed":
        fail(api, "SCOPE", "research an unreviewed intake/composition catalogue")
    order = [row["id"] for row in source["candidates"]]
    out = build(api, binding, meta, rows, order, fetch, max_calls, deadline_s)
    validate(api, out, {"binding": binding, "id": meta["id"], "rows": rows, "order": order})  # a snapshot the tool could not re-derive is never written
    encoded = api.plan_json_bytes(out)
    api.plan_input(args.out, "research output", data=encoded)
    snapshot.recheck()
    args.candidate_review_guard()
    args.write_out(out)
    scope = out["scope_view"]
    api.report().sections["candidate_research"] = {
        "schema": RESULT, "status": out["status"], "scope": "author-source-text", "inputs": {"candidates": binding},
        "output_sha256": digest(encoded), "fetch_requested": fetch, "network_used": out["network_used"], "calls": out["calls"]["logical"],
        "stop": out["stop"]["reason"], "candidates": scope["candidates"], "by_status": scope["by_status"],
        "identity_confirmed": scope["identity_confirmed"], "documents": scope["documents"], "requirements": scope["requirements"],
        "unresolved_requirements": len(scope["unresolved_requirements"]), "requirements_resolved": 0,
        "semantic_review": False, "rights_inferred": False, "authorizes_install": False, "runtime_ready": False, "accepted": False,
        "next_command": "prepare-candidate-review"}
    api.report().human("CANDIDATE_RESEARCH_REVIEW_REQUIRED",
                       "Author text, where any was kept, was captured and not read for meaning: a person or controller must still review it in a real review document")
    if out["status"] != "CAPTURED":
        api.report().add("CANDIDATE_RESEARCH_INCOMPLETE", "warn", str(args.out),
                         "the snapshot is a plan or PARTIAL (unreviewed, never complete research): inspect the unavailable, identity-only, partial, "
                         "unsupported, pending and mismatch candidates and their gaps", escalate="DEFER")
    by = scope["by_status"]
    print(f"research-candidates {out['status']}: {scope['candidates']} candidates ({scope['identity_confirmed']} with a confirmed source identity), "
          f"{scope['documents']} documents; captured {by['captured']}, identity-only {by['identity-only']}, partial {by['partial']}, "
          f"unavailable {by['unavailable']}, unsupported {by['unsupported']}, pending {by['pending']}, mismatch {by['mismatch']}; "
          "unreviewed author assertions only")
