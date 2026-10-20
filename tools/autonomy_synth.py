"""Pure S3-1a synthesis; no admission, network, toolkit imports or wall clock.

Inputs are bytes (or, for policy/request, a mapping bound by compact sorted JSON,
 or an exact (bytes, decoded-mapping) pair). Sources are versioned capture
projections, not new authenticity claims:
  {schema: modops.autonomy-source.v1, intake: {id,name,version,family,categories,
   source,rights}, nexus_requirements: unknown | incomplete | {mod_id,required_mod_ids,external},
   github_license: null | {repo,tag,commit_sha,blob_sha,spdx_id,modify,translate}}
`source` is the existing intake source projection; its GitHub sha256 is the
published asset digest, not an archive-derived replacement. `rights` contains
acquire/modify/translate/redistribute observations (unknown or restricted).
Nexus requirements must be explicitly projected from the captured mod payload;
missing requirements are unknown (masters only, item (f)) and an incomplete list is incomplete (dependencies unknown, the candidate excluded), never an empty list. S3-3 must bind
these projections to its own capture ledger. Same-user forgery remains possible.

Each bundle candidate carries the identical intake, source_ref (capture SHA256),
archive_facts and the complete S2 gate. The native S2 `stage` envelope and R3's
`stages` envelope are supported without discarding additional stage observations.
Nexus routes need explicit acquisition_route in gate.facts.route: nexus_premium
also requires entitled=true; existing marked copies must record nexus_present.
Unknown placement is excluded, rather than asserting no overlaps/providers for an
unresolved set.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import urllib.parse

SCHEMA = "modops.new-modlist-candidates.automated-policy.v1"
FACTS_SCHEMA = "modops.autonomy-facts.v1"
SOURCE_SCHEMA = "modops.autonomy-source.v1"
LIMIT = 16 << 20
ID = r"[a-z0-9][a-z0-9._:-]{0,127}"
HEX = r"[0-9a-f]{64}"
VERSION = r"[0-9A-Za-z][0-9A-Za-z._+-]{0,63}"
RUNTIME = r"\d{1,3}(\.\d{1,5}){2,3}"
BASE = frozenset(s.casefold() for s in ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"))
CODE = frozenset("dll exe com cmd bat ps1 vbs js py jar msi scr pex psc swf gfx".split())  # gfx (G4a, r5 6.2 (1)): a Scaleform library is code like swf
BUDGETS = ("disk_mib", "vram_mib", "ram_mib", "full_plugins", "light_plugins")
UNASSESSED = ("quality", "stability", "performance", "integration")
IDENTITY = ("id", "name", "version", "family", "categories", "source", "rights")
# owner_supplied (owner decision 2026-10-18): an archive the user placed in the downloads folder that no other route identifies. Its identity is
# its SHA256 and nothing else (hash_trust content-hash, never an authenticity claim); the planner sees it as a manual retrieval.
ROUTES = ("github_digest", "nexus_present", "nexus_premium", "owner_supplied")
OWNER = "owner-supplied"
OWNER_TRUST = "content-hash"
OWNER_SOURCES = ("SOURCE_UNVERIFIED", "META_URL", "META_REPOSITORY", "META_INSTALLATION_FILE")
MASTERS_ONLY = "masters-only"
# nexus_requirements besides the projected object: "unknown" is a capture that holds no requirement list at all; "incomplete" is a list that was there but cannot
# be trusted whole (truncated, paged, a count that differs, more nodes than the limit, or a shape that is not the expected page). Review b-1, B1-3.
NR_UNKNOWN = "unknown"
NR_INCOMPLETE = "incomplete"
NR_MARKERS = (NR_UNKNOWN, NR_INCOMPLETE)
ARCHIVE_FIELDS = ("unpacked_bytes", "dds_bytes", "non_dds_bytes", "plugins", "bsa", "nif", "hkx",
                  "generator_inputs", "exterior", "installed_paths", "lod_grass_unmodelled")
CONFLICT_EVIDENCE = "no machine-readable conflict facts; integration UNASSESSED_AUTOMATED"
RESOURCE_EVIDENCE = "content-byte accounting of the installed set; not a runtime memory measurement"
RUNTIME_EVIDENCE = ("S2 inspection: no native code; plugin HEDR raw-u32 0x3FD9999A or runtime-qualified 0x3FDAE148; "
                    "form version 44; BSA 105; all NIF/BTO/BTR SE and HKX 64-bit headers checked")


class SynthError(ValueError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


def fail(detail, code="AUTOMATED_INPUT_INVALID"):
    raise SynthError(code, detail)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def decode(raw):
    if not isinstance(raw, bytes) or len(raw) > LIMIT or raw.startswith(b"\xef\xbb\xbf"):
        fail("expected bounded UTF-8 JSON bytes without BOM")
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                fail("duplicate JSON key")
            out[k] = v
        return out
    def constant(_):
        fail("non-finite JSON number")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
        def walk(v, depth=0):
            if depth > 32:
                fail("JSON depth exceeds 32")
            if isinstance(v, str):
                v.encode("utf-8")
                if re.search(r"[\x00-\x1f\x7f]", v):
                    fail("control character")
            elif isinstance(v, dict):
                for k, item in v.items():
                    walk(k, depth + 1)
                    walk(item, depth + 1)
            elif isinstance(v, list):
                for item in v:
                    walk(item, depth + 1)
            elif type(v) in (int, float) and not math.isfinite(float(v)):
                fail("non-finite JSON number")
        walk(value)
        return value
    except (UnicodeError, ValueError, OverflowError, RecursionError) as exc:
        if isinstance(exc, SynthError):
            raise
        fail("invalid JSON: " + type(exc).__name__)


def bound(value):
    if isinstance(value, tuple) and len(value) == 2:
        raw, parsed = value
        actual = decode(raw)
        if canonical(actual) != canonical(parsed):
            fail("decoded mapping differs from bound bytes")
        return raw, actual
    if isinstance(value, bytes):
        return value, decode(value)
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        fail("invalid bound mapping")
    return raw, decode(raw)


def obj(v, required, optional=()):
    if not isinstance(v, dict) or not set(required) <= set(v) or set(v) - set(required) - set(optional):
        fail("invalid object fields; expected " + ", ".join(required))
    return v


def text(v, pattern=None, limit=512):
    if not isinstance(v, str) or not v or v != v.strip() or len(v) > limit:
        fail("expected nonempty trimmed bounded string")
    if re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", v) or (pattern is not None and not re.fullmatch(pattern, v)):
        fail("invalid string")
    return v


def integer(v, lo=0, hi=2**63-1):
    if type(v) is not int or not lo <= v <= hi:
        fail("invalid integer")
    return v


def enum(v, choices):
    if not isinstance(v, str) or v not in choices:
        fail("invalid enum")
    return v


def boolean(v):
    if type(v) is not bool:
        fail("expected boolean")


def sequence(v, check, maximum=5000, minimum=0):
    if not isinstance(v, list) or not minimum <= len(v) <= maximum:
        fail("invalid list size")
    seen = set()
    for item in v:
        check(item)
        key = canonical(item)
        if key in seen:
            fail("duplicate list item")
        seen.add(key)
    return v


def ident(v):
    return text(v, ID)


def version(v):
    text(v, VERSION, 64)
    if not re.search(r"\d", v):
        fail("version needs a digit")


def date(v):
    text(v, r"\d{4}-\d{2}-\d{2}")
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        fail("invalid calendar date")


def filename(v, archive=False, limit=None):
    text(v, limit=limit or (255 if archive else 120))
    if (v.startswith(".") or v.endswith(".") or re.search(r'[<>:"/\\|?*]', v)
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\..*)?", v)
            or (archive and Path(v).suffix.lower() not in (".zip", ".7z", ".rar"))):
        fail("not a plain Windows name")


def path(v):
    text(v, limit=1024)
    for part in v.split("/"):
        filename(part, limit=255)


def plugin_name(v):
    filename(v, limit=255)
    if Path(v).suffix.lower() not in (".esp", ".esm", ".esl"):
        fail("not a plugin name")


def url(v):
    text(v)
    try:
        p = urllib.parse.urlsplit(v)
        if p.scheme != "https" or not p.hostname or p.username is not None or p.password is not None or " " in v:
            fail("not a public HTTPS URL")
        if any(re.search(r"(?i)token|sig|expire|key|auth|credential|session|password", k)
               for k, _ in urllib.parse.parse_qsl(p.query, keep_blank_values=True)):
            fail("signed/personal URL")
    except ValueError:
        fail("invalid URL")


def evidence(v, needed=True):
    sequence(v, text, 16, int(needed))


def source(v, automated=False):
    obj(v, ("community", "page_url", "release", "file_id", "file_name", "sha256", "hash_trust", "retrieval"))
    enum(v["community"], ("nexus", "github", OWNER))
    url(v["page_url"])
    text(v["release"], limit=128)
    owner = v["community"] == OWNER
    text(v["file_id"], HEX if owner else r"[1-9][0-9]{0,19}", 128)
    if v["file_name"] != "unknown":
        filename(v["file_name"], True)
    text(v["sha256"], HEX if automated or owner else HEX + "|unknown")
    r = v["retrieval"]
    if owner:
        # No locator beyond the content hash: the planner treats the archive as one that a person provides (manual), by its SHA256.
        obj(r, ("route",))
        enum(r["route"], ("manual",))
        if v["file_name"] == "unknown" or v["file_id"] != v["sha256"]:
            fail("owner-supplied identity mismatch")
        trust = OWNER_TRUST
    elif v["community"] == "nexus":
        obj(r, ("route", "game", "mod_id", "file_id"))
        enum(r["route"], ("nexus",))
        enum(r["game"], ("skyrimspecialedition",))
        for k in ("mod_id", "file_id"):
            integer(r[k], 1, 2**31-1)
        if v["file_id"] != str(r["file_id"]) or v["page_url"] != f"https://www.nexusmods.com/skyrimspecialedition/mods/{r['mod_id']}":
            fail("Nexus intake identity mismatch")
        trust = "nexus-identity"
    else:
        obj(r, ("route", "repo", "tag"))
        enum(r["route"], ("github-release",))
        text(r["repo"], r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}", 140)
        text(r["tag"], r"[0-9A-Za-z][0-9A-Za-z._+/-]{0,127}", 128)
        if r["repo"].split("/")[1] in (".", "..") or ".." in r["tag"]:
            fail("invalid GitHub locator")
        if v["page_url"] != "https://github.com/" + r["repo"] + "/releases/tag/" + urllib.parse.quote(r["tag"], safe=""):
            fail("GitHub intake page mismatch")
        trust = "publisher-digest"
    enum(v["hash_trust"], (trust,) if automated or owner else ("unverified", trust))
    if v["sha256"] == "unknown" and v["hash_trust"] != "unverified":
        fail("unknown digest cannot be trusted")


def identity(v):
    ident(v["id"])
    filename(v["name"])
    version(v["version"])
    ident(v["family"])
    sequence(v["categories"], ident, 64, 1)


def intake(v):
    obj(v, IDENTITY)
    identity(v)
    source(v["source"])
    src, cid = v["source"], v["id"]
    r = src["retrieval"]
    if src["release"] != v["version"]:
        fail("intake release/version mismatch")
    if src["community"] == OWNER:
        # One archive, one identity: the planner's family rule must never merge two archives the user supplied.
        if cid != "owner." + src["sha256"][:16] or v["family"] != cid:
            fail("owner-supplied intake id mismatch")
    elif src["community"] == "nexus":
        if cid != f"nexus.{r['mod_id']}.{r['file_id']}":
            fail("intake id mismatch")
    elif not re.fullmatch(r"github\.[1-9][0-9]{0,18}\." + re.escape(src["file_id"]), cid) or r["tag"] != v["version"]:
        fail("GitHub intake id/tag mismatch")
    obj(v["rights"], ("acquire", "modify", "translate", "redistribute"), ("evidence",))
    for key in ("acquire", "modify", "translate", "redistribute"):
        enum(v["rights"][key], ("unknown", "restricted"))
    if "evidence" in v["rights"]:
        evidence(v["rights"]["evidence"], False)


def request_input(v):
    obj(v, ("schema", "game_runtime", "target_resolution", "required_categories", "optional_categories",
            "optional_dependencies", "pins", "exclude", "budgets", "search_limit"), ("exact_selection",))
    enum(v["schema"], ("modops.new-modlist-request.v1",))
    text(v["game_runtime"], RUNTIME, 32)
    obj(v["target_resolution"], ("width", "height"))
    for n in v["target_resolution"].values():
        integer(n, 1, 100000)
    # This validator is only for automated-policy synthesis. An exact selection replaces required categories,
    # but still has to pass its own non-empty/unique-ID validation below.
    for k, cap, minimum in (("required_categories", 256, 0 if "exact_selection" in v else 1), ("optional_categories", 256, 0),
                            ("optional_dependencies", 1024, 0), ("exclude", 1024, 0), ("exact_selection", 5000, 1)):
        if k in v:
            sequence(v[k], ident, cap, minimum)
    if set(v["required_categories"]) & set(v["optional_categories"]) or set(v.get("exact_selection", [])) & set(v["exclude"]):
        fail("contradictory request categories/selection")
    def pin(p):
        obj(p, ("category", "candidate"))
        ident(p["category"])
        ident(p["candidate"])
        if p["category"] not in v["required_categories"] + v["optional_categories"] or p["candidate"] in v["exclude"]:
            fail("invalid pin")
    sequence(v["pins"], pin, 256)
    if len({p["category"] for p in v["pins"]}) != len(v["pins"]):
        fail("duplicate pinned category")
    obj(v["budgets"], BUDGETS)
    for k in BUDGETS:
        integer(v["budgets"][k], 0, {"full_plugins": 254, "light_plugins": 4096}.get(k, 1 << 24))
    integer(v["search_limit"], 1, 1000000)


def archive_input(a):
    obj(a, ("schema", "sha256", "size", "facts_code_sha256", "seven_zip_version", "inspection", "fomod", "reasons") + ARCHIVE_FIELDS)
    enum(a["schema"], ("modops.autonomy-archive-facts.v1",))
    text(a["sha256"], HEX + "|unknown")
    text(a["facts_code_sha256"], HEX)
    text(a["seven_zip_version"], r"[0-9]+\.[0-9]+|not-used|unknown")
    sequence(a["reasons"], lambda v: text(v, r"[A-Z][A-Z0-9_]*"), 128)
    for k in ("size", "unpacked_bytes", "dds_bytes", "non_dds_bytes"):
        if a[k] != "unknown":
            integer(a[k])
    for k in ("exterior", "lod_grass_unmodelled"):
        if a[k] != "unknown":
            boolean(a[k])
    if a["installed_paths"] != "unknown":
        sequence(a["installed_paths"], path, 200000)
        if len(set(p.casefold() for p in a["installed_paths"])) != len(a["installed_paths"]):
            fail("case-aliased installed paths")
    if a["generator_inputs"] != "unknown":
        sequence(a["generator_inputs"], text, 32)
    def plugin(p):
        obj(p, ("name", "masters", "esm", "light", "hedr_version", "form_version", "top_groups"))
        plugin_name(p["name"])
        sequence(p["masters"], plugin_name, 4096)
        if len({m.casefold() for m in p["masters"]}) != len(p["masters"]):
            fail("duplicate master name")
        boolean(p["esm"])
        boolean(p["light"])
        text(p["hedr_version"], r"0x[0-9A-F]{8}")
        integer(p["form_version"], 0, 65535)
        sequence(p["top_groups"], lambda v: text(v, r"[A-Z0-9_]{4}"), 4096)
    if a["plugins"] != "unknown":
        sequence(a["plugins"], plugin, 5000)
        names = [p["name"].casefold() for p in a["plugins"]]
        if len(set(names)) != len(names) or (a["installed_paths"] != "unknown" and not set(names) <= {p.casefold() for p in a["installed_paths"]}):
            fail("plugins are not unique Data-root destinations")
    def bsa(b):
        obj(b, ("name", "version", "files"))
        path(b["name"])
        if not b["name"].lower().endswith(".bsa"):
            fail("not a BSA")
        integer(b["version"], 0, 2**32-1)
        integer(b["files"], 0, 200000)
    if a["bsa"] != "unknown":
        sequence(a["bsa"], bsa, 5000)
    for k in ("nif", "hkx"):
        if a[k] != "unknown":
            obj(a[k], ("checked", "se_format", "le_format", "other"))
            for n in a[k].values():
                integer(n, 0, 200000)
            if a[k]["checked"] != sum(a[k][s] for s in ("se_format", "le_format", "other")):
                fail("inconsistent header counts")
            suffixes = (".nif", ".bto", ".btr") if k == "nif" else (".hkx",)
            if a["installed_paths"] != "unknown" and a[k]["checked"] < sum(p.lower().endswith(suffixes) for p in a["installed_paths"]):
                fail("unchecked installed content")
    f = obj(a["fomod"], ("present", "required_only", "answers"))
    for k in ("present", "required_only"):
        if f[k] != "unknown":
            boolean(f[k])
    if f["answers"] is not None:
        sequence(f["answers"], lambda v: text(v, limit=256), 64)
    if f["present"] is False and (f["required_only"] is not False or f["answers"] != []):
        fail("inconsistent absent FOMOD")
    if f["required_only"] is True and (f["present"] is not True or f["answers"] != []):
        fail("inconsistent required-only FOMOD")
    ins = a["inspection"]
    if ins != "unknown":
        obj(ins, ("verdict", "reasons", "members", "extensions", "bsa", "sample"), ("detail", "font_swf"))
        enum(ins["verdict"], ("PASS", "EXCLUDE"))
        sequence(ins["reasons"], lambda v: text(v, r"[A-Z][A-Z0-9_]*"), 128)
        integer(ins["members"], 0, 200000)
        if not isinstance(ins["extensions"], dict):
            fail("missing inspection extension counts")
        for k, n in ins["extensions"].items():
            if k:
                text(k, r"[a-z0-9]{1,10}")
            integer(n, 1, 200000)
        if sum(ins["extensions"].values()) != ins["members"] or (ins["verdict"] == "PASS" and ins["reasons"]):
            fail("inconsistent inspection")
        def inspected(b):
            obj(b, ("name", "files", "sha256"))
            path(b["name"])
            integer(b["files"], 0, 200000)
            text(b["sha256"], HEX)
        sequence(ins["bsa"], inspected, 64)
        sequence(ins["sample"], lambda v: (obj(v, ("name", "reason")), text(v["name"], limit=1024), text(v["reason"])), 20)
        if "detail" in ins:
            text(ins["detail"])
        if "font_swf" in ins:   # G4FA: the evidence of the font-library lift (autonomy_supply._font_lift)
            rec = obj(ins["font_swf"], ("row", "kind", "basis", "fontconfig", "members"))
            text(rec["row"], r"[a-z0-9:-]{3,60}")
            enum(rec["kind"], ("local", "nexus"))
            enum(rec["basis"], ("OWNER_SUPPLIED", "NEXUS"))
            fc = obj(rec["fontconfig"], ("path", "sha256"))
            path(fc["path"])
            text(fc["sha256"], HEX)
            def member_record(m):
                obj(m, ("path", "sha256", "tags_total", "pinned_tags"))
                path(m["path"])
                text(m["sha256"], HEX)
                integer(m["tags_total"], 1, 4096)
                sequence(m["pinned_tags"], lambda t: (obj(t, ("index", "code", "sha256")), integer(t["index"], 0, 4095), integer(t["code"], 0, 1023), text(t["sha256"], HEX)), 8)
            sequence(rec["members"], member_record, 8)


def gate_input(g):
    obj(g, ("verdict", "reasons", "facts"), ("stage", "stages", "review_kind", "policy_sha256", "detail"))
    enum(g["verdict"], ("PASS", "EXCLUDE", "IDENTIFIED_AWAITING_REBIND"))
    if "stage" not in g and "stages" not in g:
        fail("gate lacks stage record")
    if "stage" in g:
        text(g["stage"])
    if "stages" in g:
        sequence(g["stages"], text, 32)
    sequence(g["reasons"], lambda v: text(v, r"[A-Z][A-Z0-9_]*"), 128)
    if not isinstance(g["facts"], dict):
        fail("gate facts must be an object")
    if "review_kind" in g:
        enum(g["review_kind"], ("automated-policy",))
    if "policy_sha256" in g and g["policy_sha256"] is not None:
        text(g["policy_sha256"], HEX)
    # An early S2 exclusion legitimately lacks observations from later stages.
    if g["verdict"] != "PASS":
        if not g["reasons"]:
            fail("excluded gate needs a reason")
        return
    if g["reasons"]:
        fail("passing gate has exclusion reasons")
    f = g["facts"]
    if not {"rights", "route", "sha256", "md5", "size", "scan"} <= set(f):
        fail("passing gate lacks complete observations")
    text(f["sha256"], HEX)
    text(f["md5"], r"[0-9a-f]{32}")
    integer(f["size"])
    r = obj(f["rights"], ("acquire", "install_personal", "modify_translate_private", "redistribute", "evidence", "notes"))
    for k in ("acquire", "install_personal", "modify_translate_private", "redistribute"):
        enum(r[k], ("ALLOW", "EXCLUDE", "UNKNOWN"))
    evidence(r["evidence"])
    sequence(r["notes"], text, 32)
    rt = obj(f["route"], ("route", "quarantine"), ("acquisition_route", "entitled"))
    text(rt["route"])
    boolean(rt["quarantine"])
    if "acquisition_route" in rt:
        text(rt["acquisition_route"])
    if "entitled" in rt:
        boolean(rt["entitled"])
    sc = f["scan"]
    if not isinstance(sc, dict) or not {"status", "signature_before", "signature_after", "threats"} <= set(sc):
        fail("gate lacks scan record")
    text(sc["status"])
    for k in ("signature_before", "signature_after"):
        if sc[k] is not None:
            text(sc[k], limit=100)
    sequence(sc["threats"], lambda v: text(v, limit=200), 20)
    ident_record = f.get("identity")
    if ident_record is not None:
        if not isinstance(ident_record, dict) or "status" not in ident_record:
            fail("invalid identity observation")
        text(ident_record["status"])
        for k in ("mod_id", "file_id"):
            if k in ident_record:
                integer(ident_record[k], 1, 2**31-1)


def validate_facts(facts_bytes, sources, policy, request):
    """Validate and return (bundle, decoded_sources, policy, request, policy_digest)."""
    pbytes, p = bound(policy)
    rbytes, req = bound(request)
    request_input(req)
    if not isinstance(p, dict) or not isinstance(p.get("acquisition"), dict):
        fail("policy lacks acquisition rules")
    sequence(p["acquisition"].get("routes"), lambda v: enum(v, ROUTES), 4)
    f = obj(decode(facts_bytes), ("schema", "captured_on", "policy_sha256", "request_sha256", "sources", "candidates"))
    enum(f["schema"], (FACTS_SCHEMA,))
    date(f["captured_on"])
    for k in ("policy_sha256", "request_sha256"):
        text(f[k], HEX)
    if f["policy_sha256"] != sha(pbytes):
        fail("facts policy binding differs", "AUTONOMY_POLICY_MISMATCH")
    if f["request_sha256"] != sha(rbytes):
        fail("facts request binding differs", "AUTOMATED_REQUEST_MISMATCH")
    def reference(s):
        obj(s, ("file", "sha256"))
        path(s["file"])
        text(s["sha256"], HEX)
    sequence(f["sources"], reference, 5000)
    hashes = {s["sha256"] for s in f["sources"]}
    if len(hashes) != len(f["sources"]) or len({s["file"].casefold() for s in f["sources"]}) != len(hashes):
        fail("duplicate source identity")
    if not isinstance(sources, dict) or set(sources) != hashes:
        fail("source set differs from bound list", "AUTOMATED_SOURCE_MISMATCH")
    parsed = {}
    for digest, raw in sources.items():
        if not isinstance(raw, bytes) or sha(raw) != digest:
            fail("source bytes differ", "AUTOMATED_SOURCE_MISMATCH")
        s = obj(decode(raw), ("schema", "intake", "nexus_requirements", "github_license"), ("owner_source",))
        enum(s["schema"], (SOURCE_SCHEMA,))
        intake(s["intake"])
        nr, lic = s["nexus_requirements"], s["github_license"]
        community = s["intake"]["source"]["community"]
        # What the MO2 download metadata named, recorded and never followed; absent for every other community.
        if (community == OWNER) != ("owner_source" in s):
            fail("owner source record differs from the community")
        if community == OWNER:
            os_ = obj(s["owner_source"], ("state", "value"))
            enum(os_["state"], OWNER_SOURCES)
            if (os_["state"] == "SOURCE_UNVERIFIED") != (os_["value"] is None):
                fail("owner source value differs from its state")
            if os_["value"] is not None:
                text(os_["value"], limit=512)
            if nr != NR_UNKNOWN or s["github_license"] is not None:
                fail("owner-supplied archive carries no Nexus or GitHub facts")
        if nr == NR_INCOMPLETE and community != "nexus":
            fail("an incomplete requirement list belongs to a Nexus capture")
        if nr not in NR_MARKERS:
            obj(nr, ("mod_id", "required_mod_ids", "external"))
            integer(nr["mod_id"], 1, 2**31-1)
            sequence(nr["required_mod_ids"], lambda v: integer(v, 1, 2**31-1), 5000)
            boolean(nr["external"])
            if community != "nexus" or nr["mod_id"] != s["intake"]["source"]["retrieval"]["mod_id"]:
                fail("requirement payload identity differs")
        if lic is not None:
            obj(lic, ("repo", "tag", "commit_sha", "blob_sha", "spdx_id", "modify", "translate"))
            if community != "github" or any(lic[k] != s["intake"]["source"]["retrieval"][k] for k in ("repo", "tag")):
                fail("licence research identity differs")
            for k in ("commit_sha", "blob_sha"):
                text(lic[k], r"[0-9a-f]{40}")
            text(lic["spdx_id"], limit=128)
            for k in ("modify", "translate"):
                enum(lic[k], ("unknown", "restricted"))
        parsed[digest] = s
    def candidate(c):
        obj(c, ("id", "source_ref", "intake", "gate", "archive_facts"))
        ident(c["id"])
        text(c["source_ref"], HEX)
        intake(c["intake"])
        if c["id"] != c["intake"]["id"] or c["source_ref"] not in parsed or c["intake"] != parsed[c["source_ref"]]["intake"]:
            fail("candidate intake/source identity differs")
        gate_input(c["gate"])
        archive_input(c["archive_facts"])
    sequence(f["candidates"], candidate, 5000)
    if len({c["id"] for c in f["candidates"]}) != len(f["candidates"]):
        fail("duplicate candidate id")
    return f, parsed, p, req, sha(pbytes)


def validate_row(c):
    """Automated row structure, at least v1-strict on shared fields."""
    obj(c, ("id", "name", "version", "family", "categories", "source", "rights", "cost", "runtime", "skse", "install",
            "resources", "ranking", "localization", "dependencies", "conflicts", "generators"))
    identity(c)
    source(c["source"], True)
    r = obj(c["rights"], ("acquire", "modify", "translate", "redistribute", "evidence"))
    enum(r["acquire"], ("allowed",))
    for k in ("modify", "translate"):
        enum(r[k], ("unknown", "restricted"))
    enum(r["redistribute"], ("restricted",))
    evidence(r["evidence"])
    enum(c["cost"], ("free",))
    rt = obj(c["runtime"], ("supports", "status", "evidence"))
    sequence(rt["supports"], lambda v: text(v, RUNTIME, 32), 32)
    enum(rt["status"], ("automated-header-checked", "unknown"))
    evidence(rt["evidence"], rt["status"] != "unknown")
    if bool(rt["supports"]) != (rt["status"] == "automated-header-checked"):
        fail("runtime supports require checked headers")
    sk = obj(c["skse"], ("plugins", "status", "evidence"))
    if sk["plugins"] is not False or sk["status"] != "not-applicable":
        fail("automated rows cannot grant native-code compatibility")
    evidence(sk["evidence"])
    inst = obj(c["install"], ("fomod", "choose"))
    enum(inst["fomod"], ("none", "required-only", "answers", "unknown"))
    sequence(inst["choose"], lambda v: text(v, limit=256), 64)
    if bool(inst["choose"]) != (inst["fomod"] == "answers"):
        fail("answers/choose mismatch")
    if c["resources"] != "unknown":
        rs = obj(c["resources"], BUDGETS + ("basis", "evidence"))
        for k in BUDGETS:
            integer(rs[k], 0, {"full_plugins": 254, "light_plugins": 4096}.get(k, 1 << 24))
        enum(rs["basis"], ("automated-content-bytes",))
        evidence(rs["evidence"])
    obj(c["localization"], ("zh_tw",))
    enum(c["localization"]["zh_tw"], ("unknown",))
    def dep(d):
        obj(d, ("kind", "any_of", "reason"))
        enum(d["kind"], ("required",))
        sequence(d["any_of"], lambda v: (obj(v, ("id", "version")), ident(v["id"]), version(v["version"])), 1, 1)
        if d["any_of"][0]["id"] == c["id"]:
            fail("self dependency")
        text(d["reason"])
    if c["dependencies"] != "unknown":
        sequence(c["dependencies"], dep, 64)
    def conflict(d):
        obj(d, ("candidate", "reason"))
        ident(d["candidate"])
        if d["candidate"] == c["id"]:
            fail("self conflict")
        text(d["reason"])
    sequence(c["conflicts"], conflict, 64)
    if len({d["candidate"] for d in c["conflicts"]}) != len(c["conflicts"]):
        fail("duplicate conflict target")
    if c["generators"] != "unknown" and c["generators"] != []:
        fail("generation is excluded")
    # dependency_basis exists only on a masters-only row (item (f)); a row with an author-declared list keeps the original key set byte for byte
    rank = obj(c["ranking"], ("kind", "compatibility_recorded", "recorded_conflicts", "zh_tw_evidence", "evidence") + UNASSESSED, ("dependency_basis",))
    if "dependency_basis" in rank:
        enum(rank["dependency_basis"], (MASTERS_ONLY,))
    enum(rank["kind"], ("automated-policy",))
    for k in UNASSESSED:
        enum(rank[k], ("UNASSESSED_AUTOMATED",))
    if rank["compatibility_recorded"] is not False:
        fail("integration remains unassessed")
    integer(rank["recorded_conflicts"], 0, 64)
    if rank["recorded_conflicts"] != len(c["conflicts"]):
        fail("conflict count differs")
    enum(rank["zh_tw_evidence"], ("none",))
    evidence(rank["evidence"])
    return c


def validate_structure(data):
    """Structure only, NOT an admission or recomputation result."""
    data = decode(data) if isinstance(data, bytes) else decode(canonical(data))
    obj(data, ("schema", "catalogue", "candidates"))
    enum(data["schema"], (SCHEMA,))
    cat = obj(data["catalogue"], ("id", "qualification", "review_kind", "policy_sha256", "facts_sha256", "synthesizer_sha256",
                                  "generated_on", "excluded", "excluded_rows", "evidence", "gaps"))
    ident(cat["id"])
    for k in ("qualification", "review_kind"):
        enum(cat[k], ("automated-policy",))
    for k in ("policy_sha256", "facts_sha256", "synthesizer_sha256"):
        text(cat[k], HEX)
    date(cat["generated_on"])
    sequence(cat["evidence"], lambda v: text(v, limit=2048), 50000, 1)
    sequence(cat["gaps"], lambda v: text(v, r"[A-Z][A-Z0-9_]*"), 32)
    def excluded(v, row=False):
        obj(v, ("id", "family", "categories", "code") if row else ("id", "code"))
        ident(v["id"])
        text(v["code"], r"[A-Z][A-Z0-9_]*")
        if row:
            ident(v["family"])
            sequence(v["categories"], ident, 64, 1)
    sequence(cat["excluded"], excluded)
    sequence(cat["excluded_rows"], lambda v: excluded(v, True))
    if cat["excluded"] != [{k: v[k] for k in ("id", "code")} for v in cat["excluded_rows"]]:
        fail("excluded row/code mismatch")
    sequence(data["candidates"], validate_row)
    ids = [v["id"] for v in data["candidates"] + cat["excluded"]]
    if len(set(ids)) != len(ids) or len(ids) > 5000:
        fail("duplicate candidate/excluded id or too many rows")
    seen = {k: set() for k in ("name", "file_name", "sha256", "locator")}
    rows = {c["id"]: c for c in data["candidates"]}
    for c in rows.values():
        s = c["source"]
        r = s["retrieval"]
        if s["community"] == OWNER:
            locator = (OWNER, s["sha256"])
        else:
            locator = (r["game"], r["file_id"]) if r["route"] == "nexus" else (r["repo"].casefold(), r["tag"], s["file_name"].casefold())
        for k, val in (("name", c["name"].casefold()), ("file_name", s["file_name"].casefold()), ("sha256", s["sha256"]), ("locator", locator)):
            if k == "file_name" and val == "unknown":
                continue
            if val in seen[k]:
                fail("duplicate " + k)
            seen[k].add(val)
        for d in c["conflicts"]:
            other = rows.get(d["candidate"])
            if other is None or {"candidate": c["id"], "reason": d["reason"]} not in other["conflicts"]:
                fail("conflicts must be bilateral")
        if c["dependencies"] != "unknown":
            for d in c["dependencies"]:
                target = d["any_of"][0]
                if target["id"] not in rows or rows[target["id"]]["version"] != target["version"]:
                    fail("dependency target/version absent")
    return data


def _font_lift_ok(ins, a, p, src):
    """True only when the inspection carries the font-library lift evidence (G4FA) and it matches, field for field, one font row of the policy: the same SWF set
    and hashes (pinned tags as the row's own pin objects, which the policy loader already holds to the code table), the same fontconfig, the community that row
    kind needs, and a resolved destination set whose SWF files are exactly the row's. This module is pure: whether the run-level gate was open is decided where the
    evidence is produced (the supply gate and the facts recompute) and again by the installer-side recompute."""
    try:
        rec = ins.get("font_swf") if isinstance(ins, dict) else None
        if not isinstance(rec, dict) or p["rights"].get("personal_use_translation") is not True or p["code_paths"].get("localization_admission") is not True:
            return False
        for row in p["acquisition"].get("font_swf_allowlist", []):
            if row["kind"] != rec["kind"]:
                continue
            if row["kind"] == "local":
                if rec["row"] != row["id"] or src["community"] != OWNER:
                    continue
            else:
                retrieval = src["retrieval"]
                if (rec["row"] != "nexus:%d:%d" % (row["mod_id"], row["file_id"]) or src["community"] != "nexus"
                        or (int(retrieval["mod_id"]), int(retrieval["file_id"])) != (row["mod_id"], row["file_id"])):
                    continue
            if rec["fontconfig"] != row["fontconfig"] or rec["basis"] != ("OWNER_SUPPLIED" if row["kind"] == "local" else "NEXUS"):
                continue
            listed = {path.casefold(): value for path, value in row["members"].items()}
            seen = {m["path"].casefold(): m for m in rec["members"]}
            if set(seen) != set(listed) or len(seen) != len(rec["members"]) or not seen:
                continue
            for key, value in listed.items():
                m = seen[key]
                pins = [] if isinstance(value, str) else [{k: t[k] for k in ("index", "code", "sha256")} for t in value["pinned_tags"]]
                if m["sha256"] != (value if isinstance(value, str) else value["sha256"]) or m["pinned_tags"] != pins:
                    break
            else:
                if set(ins["extensions"]) & CODE != {"swf"} or ins["extensions"]["swf"] != len(seen):
                    return False
                if a["installed_paths"] != "unknown":
                    installed = {v for v in a["installed_paths"] if Path(v).suffix.lower().lstrip(".") in CODE}
                    if installed != set(seen) or row["fontconfig"]["path"].casefold() not in a["installed_paths"]:
                        return False
                return True
        return False
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _exclusion(c, p, pdigest):
    g, a, i = c["gate"], c["archive_facts"], c["intake"]
    if g["verdict"] != "PASS":
        return g["reasons"][0]
    f, src = g["facts"], i["source"]
    if g.get("policy_sha256", pdigest) != pdigest:
        return "AUTONOMY_POLICY_MISMATCH"
    if a["sha256"] != f["sha256"] or a["size"] != f["size"]:
        return "HASH_MISMATCH"
    for record in (f.get("hash"), f.get("identity"), f["scan"]):
        if isinstance(record, dict) and any(k in record and record[k] != f[k] for k in ("sha256", "md5", "size")):
            return "HASH_MISMATCH"
    sc = f["scan"]
    if (sc["status"] != "CLEAN" or not sc["signature_before"] or sc["signature_before"] != sc["signature_after"]
            or sc["threats"] or sc.get("verdict", "PASS") != "PASS"):
        return "SCAN_NOT_CLEAN"
    if src["community"] == "nexus":
        identity_record = f.get("identity")
        if not isinstance(identity_record, dict) or identity_record.get("status") != "IDENTIFIED":
            return "HASH_UNTRUSTED"
        if any(identity_record.get(k) != src["retrieval"][k] for k in ("mod_id", "file_id")):
            return "MISMATCH"
        if identity_record.get("verdict", "PASS") != "PASS":
            return "HASH_UNTRUSTED"
        if src["sha256"] not in ("unknown", a["sha256"]):
            return "HASH_UNTRUSTED"
    elif src["sha256"] != a["sha256"]:
        return "HASH_UNTRUSTED"
    if i["rights"]["acquire"] == "restricted":
        return "CATALOGUE_ACQUIRE_RESTRICTED"
    if f["rights"]["acquire"] != "ALLOW" or f["rights"]["install_personal"] != "ALLOW":
        return "RIGHTS_NOT_ALLOWED"
    r = f["route"]
    if r["route"] != src["retrieval"]["route"] or r["quarantine"] is not True:
        return "SOURCE_ROUTE_MISMATCH"
    if src["community"] in ("nexus", OWNER) and "acquisition_route" not in r:
        return "ROUTE_UNRECORDED"
    mode = r.get("acquisition_route", "github_digest")
    # each community has its own routes: an owner-supplied archive is only ever the owner_supplied route, and no other community may use it
    kinds = {"github": ("github_digest",), OWNER: ("owner_supplied",)}.get(src["community"], ("nexus_present", "nexus_premium"))
    if (mode not in p["acquisition"]["routes"] or mode not in kinds
            or (mode == "nexus_premium" and r.get("entitled") is not True)):
        return "ROUTE_NOT_ALLOWED"
    ins = a["inspection"]
    if ins == "unknown":
        return a["reasons"][0] if a["reasons"] else "INSPECTION_UNKNOWN"
    if ins["verdict"] != "PASS":
        return ins["reasons"][0] if ins["reasons"] else "INSPECTION_NOT_PASS"
    if "inspection" in f and f["inspection"] != ins:
        return "INSPECTION_MISMATCH"
    lifted = _font_lift_ok(ins, a, p, src)
    if set(ins["extensions"]) & CODE and not lifted:
        return "CODE_CONTENT"
    if a["installed_paths"] == "unknown":
        return a["reasons"][0] if a["reasons"] else "INSTALLED_PATHS_UNKNOWN"
    if any(Path(v).suffix.lower().lstrip(".") in CODE for v in a["installed_paths"]) and not lifted:
        return "CODE_CONTENT"
    if any(v.rsplit("/", 1)[-1].casefold() in BASE for v in a["installed_paths"]):
        return "SHIPS_BASE_MASTER"
    return None


def _install(a):
    f = a["fomod"]
    if f["present"] is False:
        return {"fomod": "none", "choose": []}, "archive_facts.fomod.present=false: no ModuleConfig"
    if f["present"] is True and f["required_only"] is True:
        return {"fomod": "required-only", "choose": []}, "archive_facts.fomod: required-only; strict empty answers accepted"
    if f["present"] is True and f["required_only"] is False and f["answers"]:
        return {"fomod": "answers", "choose": f["answers"]}, "archive_facts.fomod: deterministic answers accepted by strict placement"
    return {"fomod": "unknown", "choose": []}, "archive_facts.fomod: deterministic installation unknown"


def _dependencies(c, admitted, candidates, s):
    """(dependencies, evidence, basis). The basis is None for an author-declared list and MASTERS_ONLY where none exists (item (f)): an owner-supplied archive, or a
    Nexus capture that holds no requirement list at all. Then only the plugin masters are checked. A list that is there but incomplete (paged, truncated, a count that
    differs) is not an absent list: its dependencies are unknown and the candidate is excluded, as before item (f)."""
    a, digest = c["archive_facts"], c["source_ref"]
    community = c["intake"]["source"]["community"]
    if community == "github":
        return "unknown", "GitHub structured requirements unavailable; dependencies unknown", None
    nr = s["nexus_requirements"]
    if nr == NR_INCOMPLETE:
        return "unknown", "Nexus requirement list incomplete (truncated or paged); dependencies unknown", None
    masters_only = community == OWNER or nr == NR_UNKNOWN
    basis = MASTERS_ONLY if masters_only else None
    if a["plugins"] == "unknown" or (not masters_only and nr["external"]):
        return "unknown", "author-declared requirements or plugin masters unresolved at capture " + digest, basis
    dependencies = []
    def add(provider, reason):
        dependencies.append({"kind": "required", "any_of": [{"id": provider["id"], "version": provider["intake"]["version"]}], "reason": reason})
    masters = sorted({m for plugin in a["plugins"] for m in plugin["masters"] if m.casefold() not in BASE}, key=lambda m: (m.casefold(), m))
    for master in masters:
        providers = [v for v in admitted if v["id"] != c["id"] and _install(v["archive_facts"])[0]["fomod"] != "unknown"
                     and v["archive_facts"]["plugins"] != "unknown"
                     and any(p["name"].casefold() == master.casefold() for p in v["archive_facts"]["plugins"])]
        if len(providers) != 1:
            return "unknown", "plugin master provider not unique: " + master, basis
        add(providers[0], "plugin master: " + master + "; installed Data-root provider")
    if masters_only:
        # Nothing else is inferred: every other dependency of this archive is unknown and not verified.
        return dependencies, ("no author-declared list; plugin masters only (DEPENDENCIES_MASTERS_ONLY): "
                              + ("masters provided by the installed Data-root providers above" if dependencies else "no plugin master beyond the base game")
                              + "; every other dependency is unknown and not verified"), basis
    admitted_ids = {v["id"] for v in admitted if v["id"] != c["id"]}
    for mid in sorted(nr["required_mod_ids"]):
        providers = [v for v in candidates if v["intake"]["source"]["community"] == "nexus"
                     and v["intake"]["source"]["retrieval"]["mod_id"] == mid]
        if len(providers) != 1 or providers[0]["id"] not in admitted_ids:
            return "unknown", "author-declared Nexus requirement not uniquely admitted: mod " + str(mid) + " at capture " + digest, basis
        add(providers[0], "author-declared Nexus requirement: mod " + str(mid) + " at capture " + digest)
    if not dependencies:
        return [], "author declared no requirements on the Nexus page at capture " + digest + "; plugin masters base-game only", basis
    return dependencies, "author-declared Nexus requirements plus installed plugin masters at capture " + digest + "; declared, not verified", basis


def _runtime(a, runtime):
    parts = tuple(map(int, runtime.split(".")))
    parts += (0,) * (4 - len(parts))
    newer = parts >= (1, 6, 1130, 0)
    checked = (a["plugins"] != "unknown" and a["bsa"] != "unknown"
               and all(p["form_version"] == 44 and (p["hedr_version"] == "0x3FD9999A" or
                       p["hedr_version"] == "0x3FDAE148" and newer) for p in a["plugins"])
               and all(b["version"] == 105 for b in a["bsa"])
               and all(a[k] != "unknown" and a[k]["le_format"] == a[k]["other"] == 0 for k in ("nif", "hkx")))
    return {"supports": [runtime] if checked else [], "status": "automated-header-checked" if checked else "unknown",
            "evidence": [RUNTIME_EVIDENCE if checked else "archive_facts: one or more SE header checks unknown or unsupported"]}


def _resources(a):
    if any(a[k] == "unknown" for k in ("unpacked_bytes", "dds_bytes", "non_dds_bytes", "plugins")):
        return "unknown"
    values = {k: (a[f] + (1 << 20) - 1) // (1 << 20) for k, f in
              (("disk_mib", "unpacked_bytes"), ("vram_mib", "dds_bytes"), ("ram_mib", "non_dds_bytes"))}
    values.update(full_plugins=sum(not p["light"] for p in a["plugins"]), light_plugins=sum(p["light"] for p in a["plugins"]))
    if any(values[k] > {"full_plugins": 254, "light_plugins": 4096}.get(k, 1 << 24) for k in BUDGETS):
        return "unknown"
    return values | {"basis": "automated-content-bytes", "evidence": [RESOURCE_EVIDENCE,
        "MiB=1048576 bytes, rounded up; disk=installed files (each BSA once); VRAM=uncompressed DDS; RAM=uncompressed non-DDS; plugins=Data-root headers"]}


def synthesize(facts_bytes, sources, policy, request):
    f, snapshots, p, req, pdigest = validate_facts(facts_bytes, sources, policy, request)
    excluded, excluded_rows, admitted = [], [], []
    for c in sorted(f["candidates"], key=lambda v: v["id"]):
        code = _exclusion(c, p, pdigest)
        if code:
            excluded.append({"id": c["id"], "code": code})
            excluded_rows.append({k: c["intake"][k] for k in ("id", "family", "categories")} | {"code": code})
        else:
            admitted.append(c)
    conflicts = {c["id"]: [] for c in admitted}
    paths = {c["id"]: {v.casefold() for v in c["archive_facts"]["installed_paths"]} for c in admitted}
    # One inverted index over admitted facts, never request.exact_selection.
    # installed_paths mixes loose files and packed members: prefix clashes are
    # deliberately a conservative superset of the audit's loose-only clashes.
    owners = {}
    for cid, installed in paths.items():
        for key in installed:
            owners.setdefault(key, (set(), set()))[0].add(cid)
            parts = key.split("/")
            for end in range(1, len(parts)):
                owners.setdefault("/".join(parts[:end]), (set(), set()))[1].add(cid)
    clashes = {}
    for key in sorted(owners):
        files, folders = owners[key]
        pairs = {tuple(sorted((left, right))) for left in files for right in folders if left != right}
        for pair in pairs:
            first, count = clashes.get(pair, (key, 0))
            clashes[pair] = (first, count + 1)
    for index, c in enumerate(admitted):
        for d in admitted[index + 1:]:
            shared = sorted(paths[c["id"]] & paths[d["id"]])
            clash = clashes.get((c["id"], d["id"]))
            if shared:
                # Keep the existing overlap entry and reason byte-identical.
                reason = f"installed path overlap: {shared[0]} (+{len(shared) - 1})"
            elif clash:
                key, count = clash
                lead, tail = "installed file/folder clash: ", f" (+{count - 1})"
                room = 512 - len(lead) - len(tail)
                reason = lead + (key if len(key) <= room else key[:room - 3] + "...") + tail
            else:
                continue
            for x, y in ((c, d), (d, c)):
                conflicts[x["id"]].append({"candidate": y["id"], "reason": reason})
    rows, ev = [], ["Captured observations and S2 gates are producer-authenticated only; same-user forgery remains possible",
                   "Header checks and content-byte accounting are not runtime PASS"]
    gaps = {"CATALOGUE_AUTOMATED_POLICY", "QUALITY_UNASSESSED", "DEPENDENCIES_AUTHOR_DECLARED", "RUNTIME_HEADER_CHECKED_ONLY", "RESOURCES_CONTENT_BYTES"}
    for c in admitted:
        a, i, cid = c["archive_facts"], c["intake"], c["id"]
        snapshot = snapshots[c["source_ref"]]
        install, inst_ev = _install(a)
        deps, deps_ev, basis = _dependencies(c, admitted, f["candidates"], snapshot)
        community = i["source"]["community"]
        route = c["gate"]["facts"]["route"]
        mode = route["acquisition_route"] if community in ("nexus", OWNER) else route.get("acquisition_route", "github_digest")
        route_ev = "S2 route: " + mode + ("; existing entitlement recorded" if mode == "nexus_premium" else "")
        if basis is not None:
            gaps.add("DEPENDENCIES_MASTERS_ONLY")
        if community == OWNER:
            origin = snapshot["owner_source"]
            gaps.update(("ROUTE_OWNER_SUPPLIED", "SOURCE_UNVERIFIED") if origin["state"] == "SOURCE_UNVERIFIED" else ("ROUTE_OWNER_SUPPLIED",))
            ev.append(cid + ": owner-supplied archive; identity by SHA256 only, no authenticity, authorship or release-integrity claim; source "
                      + origin["state"] + ("" if origin["value"] is None else " " + json.dumps(origin["value"], ensure_ascii=True)))
        generators = ([] if a["generator_inputs"] == [] and a["exterior"] is False and a["hkx"] != "unknown"
                      and a["hkx"]["checked"] == 0 and not any(v.endswith(".hkx") for v in paths[cid]) else "unknown")
        gen_ev = ("archive_facts.generator_inputs=[]; exterior=false; hkx.checked=0" if generators == [] else
                  "archive_facts: generator inputs, HKX presence or exterior generation unresolved; generation excluded")
        if (a["lod_grass_unmodelled"] is not False or (a["plugins"] != "unknown" and any(set(p["top_groups"]) & {"STAT", "TREE", "GRAS", "LTEX"} for p in a["plugins"]))
                or any(v.startswith("textures/terrain/") or "lod" in v.split("/")[:-1] for v in paths[cid])):
            gaps.add("LOD_GRASS_UNMODELLED")
        license_fact = snapshot["github_license"] or {}
        rights = {k: "restricted" if i["rights"][k] == "restricted" or license_fact.get(k) == "restricted" else "unknown" for k in ("modify", "translate")}
        rights.update(acquire="allowed", redistribute="restricted", evidence=[route_ev, "S2 never grants modification/translation; NEVER_REDISTRIBUTE"])
        trust = {"nexus": "nexus-identity", "github": "publisher-digest", OWNER: OWNER_TRUST}[community]
        src = dict(i["source"], sha256=a["sha256"], hash_trust=trust)
        ranking = {"kind": "automated-policy", **dict.fromkeys(UNASSESSED, "UNASSESSED_AUTOMATED"),
                   "compatibility_recorded": False, "recorded_conflicts": len(conflicts[cid]),
                   "zh_tw_evidence": "none", "evidence": [CONFLICT_EVIDENCE]}
        if basis is not None:
            ranking["dependency_basis"] = basis  # ranks below every row with an author-declared list; only this row carries the key
        row = {k: i[k] for k in ("id", "name", "version", "family", "categories")}
        row.update(source=src, rights=rights, cost="free", runtime=_runtime(a, req["game_runtime"]),
                   skse={"plugins": False, "status": "not-applicable", "evidence": ["S2 inspection: no .dll"]},
                   install=install, dependencies=deps, conflicts=conflicts[cid], generators=generators,
                   resources=_resources(a), localization={"zh_tw": "unknown"}, ranking=ranking)
        ev.extend(cid + ": " + value for value in (route_ev, inst_ev, deps_ev, CONFLICT_EVIDENCE, gen_ev))
        rows.append(row)
    digest = sha(facts_bytes)
    result = {"schema": SCHEMA, "catalogue": {"id": "automated." + digest[:12], "qualification": "automated-policy",
              "review_kind": "automated-policy", "policy_sha256": pdigest, "facts_sha256": digest,
              "synthesizer_sha256": sha(Path(__file__).read_bytes()), "generated_on": f["captured_on"],
              "excluded": excluded, "excluded_rows": excluded_rows, "evidence": ev, "gaps": sorted(gaps)}, "candidates": rows}
    validate_structure(result)
    return canonical(result)


def validate_automated(catalogue_bytes, facts_bytes, sources, policy, request):
    """Recompute exact bytes; return the validated document, never an admission."""
    data = validate_structure(catalogue_bytes)
    cat = data["catalogue"]
    if cat["policy_sha256"] != sha(bound(policy)[0]):
        fail("catalogue policy binding differs", "AUTONOMY_POLICY_MISMATCH")
    if not isinstance(facts_bytes, bytes) or cat["facts_sha256"] != sha(facts_bytes):
        fail("catalogue facts binding differs", "AUTOMATED_FACTS_MISMATCH")
    if cat["synthesizer_sha256"] != sha(Path(__file__).read_bytes()):
        fail("synthesizer bytes differ", "AUTOMATED_SYNTHESIZER_MISMATCH")
    if catalogue_bytes != synthesize(facts_bytes, sources, policy, request):
        fail("catalogue not reproduced from bound inputs", "AUTOMATED_CATALOGUE_NOT_REPRODUCED")
    return data
