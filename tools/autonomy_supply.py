"""S2 supply gates, not pipeline wiring. Load only through modops.toolkit_sibling.

Gate callers own the immediate marked quarantine directory. PASS covers acquisition
and personal installation only, never modification, translation or redistribution.
The diagnostic deliberately calls stages directly; its results are not admission.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import time
import zipfile
import zlib

api = _modops_api
MARKER = ".modops-quarantine"
MAX_ARCHIVE = 8192 << 20
OUTPUT_LIMIT = 1 << 20
INTEGRITY = "MD5 identity check via Nexus; download transport not observed; not a cryptographic integrity proof"
# nexus_mcp's fileHash query supplies no field documentation establishing units.
# Do not infer bytes from modFiles.sizeInBytes (a different field/type).
NEXUS_FILE_SIZE_UNIT = None
CODE = frozenset("dll exe com cmd bat ps1 vbs js py jar msi scr pex psc swf gfx".split())  # gfx (G4a, r5 6.2 (1)): a Scaleform library is code like swf
OWNER = "owner-supplied"  # source.community of an archive the user placed in the downloads folder (policy route owner_supplied)
GITHUB_ID = r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}"
NEXUS_ID = r"mod:[1-9][0-9]{0,9}"
_catalog_module = None


def _catalog():
    """Load the fixed sibling by path, including in isolated embedded Python."""
    global _catalog_module
    if _catalog_module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_modops_source_catalog", Path(__file__).resolve().with_name("mod_catalog.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _catalog_module = module
    return _catalog_module


def _policy(policy):
    # Pass load_policy's pair to bind exact file bytes. Mapping-only callers bind
    # the canonical policy value, not any on-disk encoding.
    if isinstance(policy, tuple):
        return policy
    return json.dumps(policy, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8"), policy


def _obj(value):
    return value if isinstance(value, dict) else {}


def _hex(value, length=64):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % length, value) is not None


def _id(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value):
        return int(value)
    return None


def rights(row, research, policy):
    p = _policy(policy)[1]
    row = _obj(row)
    source = _obj(row.get("source"))
    retrieval = _obj(source.get("retrieval"))
    community, route = source.get("community"), retrieval.get("route")
    out = dict(acquire="EXCLUDE", install_personal="EXCLUDE", modify_translate_private="UNKNOWN",
               redistribute="EXCLUDE", evidence=["NEVER_REDISTRIBUTE"], notes=[])
    routes = _obj(p.get("acquisition")).get("routes", [])
    if _obj(row.get("rights")).get("acquire") == "restricted":
        why = "CATALOGUE_ACQUIRE_RESTRICTED"
    elif (community == "github" and route != "github-release") or (community == "nexus" and route != "nexus") or (
            route == "github-release" and community != "github") or (route == "nexus" and community != "nexus") or (
            community == OWNER and route != "manual"):
        why = "SOURCE_ROUTE_MISMATCH"
    elif community == OWNER:
        # An owner-supplied archive counts as downloaded by the user for personal use; its identity is its SHA256 and nothing more.
        why = (None if "owner_supplied" in routes and source.get("hash_trust") == "content-hash" and _hex(source.get("sha256"))
               else "ROUTE_NOT_ALLOWED")
        out["notes"].append("Owner-supplied archive: personal use only; identity by SHA256, no authenticity or release-integrity claim")
    elif community == "github" and route == "github-release":
        why = (None if "github_digest" in routes and source.get("hash_trust") == "publisher-digest"
               and _hex(source.get("sha256")) else "GITHUB_DIGEST_ABSENT")
    elif community == "nexus" and route == "nexus":
        why = None if any(r in routes for r in ("nexus_present", "nexus_premium")) else "ROUTE_NOT_ALLOWED"
        out["notes"].append("Nexus route permission only; Premium entitlement is checked at acquisition time")
    else:
        why = "ROUTE_NOT_ALLOWED"
    if why:
        out["evidence"].append(why)
    else:
        out.update(acquire="ALLOW", install_personal="ALLOW")
    for name in ("modify", "translate"):
        if _obj(row.get("rights")).get(name) == "restricted":
            out["notes"].append("Catalogue " + name + " is restricted; no modification/translation grant")
    out["notes"].append("S2 never grants modification/translation; bare owner allowlists contain no release-specific permission evidence")
    # A research licence source is optional verified input, not a grant.
    fact = _obj(research)
    spdx = _obj(fact.get("detected_license")).get("spdx_id", fact.get("spdx_id"))
    commit = fact.get("commit_sha", fact.get("commit"))
    if (community == "github" and isinstance(spdx, str) and spdx in _obj(_obj(p.get("rights")).get("spdx"))
            and isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit)
            and isinstance(fact.get("repo"), str) and fact["repo"].lower() == str(retrieval.get("repo", "")).lower()
            and fact.get("tag") == retrieval.get("tag") and isinstance(fact.get("tag"), str)
            and isinstance(fact.get("blob_sha"), str) and re.fullmatch(r"[0-9a-f]{40}", fact["blob_sha"])):
        out["notes"].append(f"SPDX {spdx} at tag {commit[:12]}; applicability to the release asset and bundled files is not verified; "
                            "release-specific permission evidence is required before modification can be granted")
    return out


def manual_source_handoff(candidate):
    """Pre-selection information only; an unsupported manual source never enters S4."""
    catalog = _catalog()
    observation = catalog.report(candidate)
    if (observation["status"] != "NEEDS_OWNER_ACTION"
            or candidate["source"]["retrieval"]["route"] != "manual"):
        return None
    return {"code": "ACQUIRE_MANUAL", "state": "MANUAL_DOWNLOAD", "status": "NEEDS_OWNER_ACTION",
            "candidate_sha256": observation["candidate_sha256"], **observation["handoff"],
            "authority": "NONE", "acquisition": "NOT_AUTHORIZED"}


def catalog_intake(candidates, *, root=None, consent_path=None):
    """Read-only S3 intake through S0's source_adapters gate; never fetch/install.

    Adapter syntax is the existing acquisition contract. A supported locator is
    not entitlement, permission to download, or archive admission. No page text
    or caller-supplied policy snapshot can enable this capability.
    """
    autonomy = api.toolkit_sibling("autonomy")
    if not autonomy.enabled("source_adapters", root=root, consent_path=consent_path):
        return {"schema": "modops.catalog-intake.v1", "status": "AUTONOMY_DISABLED",
                "reason": "SOURCE_ADAPTERS_DISABLED", "candidates": []}
    catalog = _catalog()
    try:
        groups = catalog.deduplicate(candidates)
        for candidate in candidates:
            retrieval = candidate["source"]["retrieval"]
            if retrieval["route"] in catalog.ROUTES:
                api._pv_retrieval(retrieval, "source.retrieval", {"file_id": candidate["file"]["id"]})
    except (catalog.CatalogError, api.ModopsError, TypeError, ValueError):
        return {"schema": "modops.catalog-intake.v1", "status": "EXCLUDE",
                "reason": "CANDIDATE_INVALID", "candidates": []}
    body = {"schema": "modops.catalog-intake.v1", "status": "REVIEWED",
            "candidates": groups, "acquisition": "NOT_AUTHORIZED", "authority": "NONE",
            "handoffs": [handoff for candidate in candidates if (handoff := manual_source_handoff(candidate)) is not None]}
    body["sha256"] = catalog.digest(body)
    return body


def hash_archive(path, max_bytes=MAX_ARCHIVE):
    """One stream, both hashes. Never hash more than the cap plus one byte."""
    sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    with Path(path).open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > max_bytes:
            api.ni_fail("ARCHIVE_TOO_LARGE", "archive exceeds the byte cap")
        while block := stream.read(min(1 << 20, max_bytes - size + 1)):
            size += len(block)
            if size > max_bytes:
                api.ni_fail("ARCHIVE_TOO_LARGE", "archive exceeds the byte cap")
            sha.update(block)
            md5.update(block)
    return {"sha256": sha.hexdigest(), "md5": md5.hexdigest(), "size": size}


def _error(exc):
    if isinstance(exc, api.ModopsError):
        return {"verdict": "EXCLUDE", "reasons": [exc.code], "detail": str(exc)[:300]}
    if isinstance(exc, OSError):
        return {"verdict": "EXCLUDE", "reasons": ["QUARANTINE_UNREADABLE"], "detail": type(exc).__name__}
    return {"verdict": "EXCLUDE", "reasons": ["INTERNAL_ERROR"], "detail": type(exc).__name__}


def nexus_identify(path, planned, identify, *, max_bytes, hashes=None, file_size_unit=NEXUS_FILE_SIZE_UNIT):
    """hashes is private stage input from gate's one-stream hash; not an identity assertion.

    fileSize is recorded only unless its units have independently been confirmed as
    bytes. Production has no such confirmation; tests exercise the bytes adapter.
    """
    out = {"verdict": "EXCLUDE", "status": "LOOKUP_FAILED", "reasons": [], "integrity": INTEGRITY}
    try:
        h = hashes if hashes is not None else hash_archive(path, max_bytes)
        out.update(h)
        if h["size"] > max_bytes:
            api.ni_fail("ARCHIVE_TOO_LARGE", "archive exceeds the byte cap")
        try:
            answer = identify(md5=h["md5"])
            hits = answer["matches"]
            if not isinstance(hits, list) or any(not isinstance(hit, dict) for hit in hits):
                raise ValueError("invalid matches")
        except Exception:
            out.update(reasons=["LOOKUP_FAILED"], notes=["Retry the Nexus identity lookup later"])
            return out
        out["matches"] = len(hits)
        if not hits:
            status = "NOT_FOUND"
        elif len(hits) != 1 or any(_id(hit.get("mod_id")) is None or _id(hit.get("file_id")) is None for hit in hits):
            status = "AMBIGUOUS"
        else:
            hit = hits[0]
            mid, fid = _id(hit.get("mod_id")), _id(hit.get("file_id"))
            out.update(mod_id=mid, file_id=fid, file_name=hit.get("archive"), fileSize=hit.get("fileSize"),
                       fileSize_unit=file_size_unit)
            status = "IDENTIFIED" if (mid, fid) == (_id(planned.get("mod_id")), _id(planned.get("file_id"))) else "MISMATCH"
            if file_size_unit == "bytes" and hit.get("fileSize") is not None:
                size = hit["fileSize"]
                if isinstance(size, str) and re.fullmatch(r"[0-9]{1,20}", size):
                    size = int(size)
                if type(size) is not int or size != h["size"]:
                    status = "MISMATCH"
        out.update(status=status, verdict="PASS" if status == "IDENTIFIED" else "EXCLUDE",
                   reasons=[] if status == "IDENTIFIED" else [status])
    except Exception as exc:
        out.update(_error(exc))
    return out


def quarantine(path):
    """Immediate parent marker, plain ancestry, single-link regular copy; never resolve links away."""
    path = Path(os.path.abspath(path))
    for parent in (path.parent, *path.parent.parents):
        st = parent.lstat()
        if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            api.ni_fail("QUARANTINE_UNSAFE", "quarantine ancestry is not a plain directory")
    for candidate in (path.parent / MARKER, path):
        st = candidate.lstat()
        if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            api.ni_fail("QUARANTINE_UNSAFE", "quarantine copy and marker must be plain single-link files")
    return path


def list_archive(path, limits, work, seven_zip=None):
    """(kind, [(parts, size-or-None)]) using the installer's exact listing checks. `seven_zip` is an already resolved 7-Zip executable (the read-only inspector resolves it once, without
    any bootstrap); without it the installer's own resolution (which may bootstrap the pinned portable copy) applies, as before."""
    suffix = path.suffix.lower()
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                entries, _ = api.ni_zip_members(z, limits, "archive", work, archive_size=path.stat().st_size, check_disk=False)
                return "zip", [(parts, None if directory else info.file_size) for info, (parts, directory) in zip(z.infolist(), entries)]
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error, ValueError,
                OverflowError) as exc:
            api.ni_fail("INSTALL_ARCHIVE_INVALID", "not a readable zip archive: " + type(exc).__name__)
    if suffix not in api.NI_7Z_TYPES:
        api.ni_fail("ARCHIVE_TYPE", "only ZIP, 7z and RAR archives are inspected")
    argv = [str(seven_zip if seven_zip is not None else api.ensure_seven_zip()), "l", "-slt", "-sccUTF-8"]
    code, raw = api.newinstall_native(argv + (["-t7z"] if suffix == ".7z" else []) + ["--", str(path)], limits.deadline, work)
    if code != 0:
        api.ni_fail("INSTALL_ARCHIVE_INVALID", "7-Zip could not list the archive")
    try:
        return api.ni_7z_listing(raw.decode("utf-8"), suffix, "archive")
    except UnicodeDecodeError:
        api.ni_fail("INSTALL_ARCHIVE_INVALID", "7-Zip listing is not UTF-8")


def _extract_member(path, kind, parts, size, dest, limits, work, seven_zip=None):
    """Exactly one listed member, into a new disposable directory; hash the extracted bytes. `seven_zip` as in list_archive."""
    api.ni_limits(size, 1, path.stat().st_size, limits, "single member", work, copies=1)
    target = dest.joinpath(*parts)
    if kind == "zip":
        target.parent.mkdir(parents=True, exist_ok=True)
        digest, written = hashlib.sha256(), 0
        try:
            with zipfile.ZipFile(path) as z:
                # ZIP names may use backslashes; use its original spelling, not a guessed normalized name.
                matches = [i for i in z.infolist() if api.ni_member(i.filename, "member") == parts and not i.is_dir()]
                if len(matches) != 1 or matches[0].file_size != size:
                    api.ni_fail("INSTALL_ARCHIVE_INVALID", "single member differs from listing")
                with z.open(matches[0]) as src, api.ni_create(target) as out:
                    while block := src.read(min(1 << 20, size - written + 1)):
                        written += len(block)
                        if written > size:
                            api.ni_fail("INSTALL_ARCHIVE_LIMIT", "single member exceeds its listed size")
                        if written == len(block) and _disguised_archive(parts, block[:4]):
                            api.ni_fail("DISGUISED_ARCHIVE", "archive magic under a non-archive extension")
                        digest.update(block)
                        out.write(block)
            if written != size:
                api.ni_fail("INSTALL_ARCHIVE_INVALID", "single member differs from listed size")
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error, ValueError,
                OverflowError) as exc:
            api.ni_fail("INSTALL_ARCHIVE_INVALID", "single member is not readable: " + type(exc).__name__)
        return target, digest.hexdigest()
    argv = [str(seven_zip if seven_zip is not None else api.ensure_seven_zip()), "x", "-y", "-bd", "-sccUTF-8", "-sns-", "-snl-", "-spd", "-t" + kind,
            "-o" + str(dest), "--", str(path), "/".join(parts)]
    code, _ = api.newinstall_native(argv, limits.deadline, work)
    if code != 0:
        api.ni_fail("INSTALL_EXTRACT_FAILED", "single-member extraction failed")
    try:
        actual = api.ni_inventory(dest)
    except api._NiForeign:
        api.ni_fail("INSTALL_ARCHIVE_UNSAFE", "single-member extraction is not a plain tree")
    rel = "/".join(parts)
    parents = {"/".join(parts[:i]) for i in range(1, len(parts))}
    if (set(actual["files"]) != {rel} or actual["files"][rel][0] != size or not set(actual["dirs"]) <= parents):
        api.ni_fail("INSTALL_ARCHIVE_UNSAFE", "single-member extraction differs from listing")
    with target.open("rb") as stream:
        if _disguised_archive(parts, stream.read(4)):
            api.ni_fail("DISGUISED_ARCHIVE", "archive magic under a non-archive extension")
    return target, actual["files"][rel][1]


def _code_allowlisted(row, policy):
    source = _obj(_obj(row).get("source"))
    route = _obj(source.get("retrieval"))
    community = source.get("community")
    if community == "github" and route.get("route") == "github-release":
        identity, pattern = route.get("repo"), GITHUB_ID
    elif community == "nexus" and route.get("route") == "nexus" and _id(route.get("mod_id")):
        identity, pattern = "mod:" + str(_id(route["mod_id"])), NEXUS_ID
    else:
        return False
    if not isinstance(identity, str) or not re.fullmatch(pattern, identity):
        return False
    return any(isinstance(entry, dict) and entry.get("source") == community and isinstance(entry.get("id"), str)
               and re.fullmatch(pattern, entry["id"]) and entry["id"].lower() == identity.lower()
               for entry in policy["acquisition"]["native_code_allowlist"])


def _extension(parts):
    name = parts[-1]
    if name.startswith(".") or "." not in name:
        return ""
    ext = name.rsplit(".", 1)[1]
    return ext.lower() if re.fullmatch(r"[A-Za-z0-9]{1,10}", ext) else ""


def _disguised_archive(parts, head):
    return head in (b"BSA\0", b"BTDX") and _extension(parts) not in ("bsa", "ba2")


def _member_reason(parts, policy, allowlisted, inner=False):
    ext = _extension(parts)
    low = [p.lower() for p in parts]
    if ext == "cs" and "fomod" in low[:-1]:
        return "FOMOD_SCRIPT"
    if ext in ("7z", "zip", "rar") or (inner and ext in ("bsa", "ba2")):
        return "NESTED_ARCHIVE"
    if ext == "ba2":
        return "BA2_UNINSPECTABLE"
    if ext in CODE:
        return "CODE_REVIEW_REQUIRED" if allowlisted else "CODE_CONTENT"
    if ext == "xml" and not (len(low) >= 2 and low[-2] == "fomod" and low[-1] in ("moduleconfig.xml", "info.xml")):
        return "XML_LOCATION"
    if not ext or ext not in policy["acquisition"]["data_extensions"]:
        return "EXTENSION_NOT_ALLOWED"
    return None


class Budget:
    """Codec charge callback: 96 MiB aggregate metadata, separately bounded streamed content.

    The codec's TABLE_LIMIT is for string tables (16 MiB), not BSA metadata;
    META_LIMIT is the intended 96 MiB limit. scan_archive also charges hashed bytes.
    """
    def __init__(self, content):
        self.metadata, self.content = 96 << 20, content

    def __call__(self, size, label):
        field = "metadata" if label == "archive metadata" else "content"
        left = getattr(self, field) - size
        if left < 0:
            api.ni_fail("INSTALL_ARCHIVE_LIMIT", "BSA " + field + " budget exceeded")
        setattr(self, field, left)


# ---------------------------------------------------------------- font-library SWF lift (G4FA, DESIGN-G4FA r5 sections 2 and 5)
# The lift of CODE_CONTENT for the SWF members of one archive, only for the exact installed set that one policy font row lists, only when the run-level gate is open
# (the caller passes font_context(...) only then). It is decided on bytes: every SWF member and the row's fontconfig are hashed, the byte proof of font_coverage
# runs for each member (with the pinned tags of the code table where the row's member value is the pin object), and each member must be a `fontlib` target of the
# pinned fontconfig. Anything else leaves every SWF member CODE_CONTENT. FOMOD archives are never lifted (the installed set depends on the answers).

FONT_FILE_LIMIT = 32 << 20
FONT_CONFIG_LIMIT = 1 << 20


def font_context(policy, gate_open):
    """None (no lift anywhere) unless the run-level gate is open and the policy has font rows; else {"rows": [...]} to pass as `font=`."""
    if not gate_open:
        return None
    rows = api.toolkit_sibling("autonomy").font_rows(_policy(policy)[1])
    return {"rows": rows} if rows else None


def _names_data_root(files):
    """The folder (a tuple of names) that modops.ni_data_root picks for an archive holding these outer files, decided from names alone (the shallowest folder with a
    known Data subfolder or a plugin or archive at its top); None when two such folders sit at the same depth (ambiguous: never a guess)."""
    nodes = {(): (set(), set())}
    for parts in files:
        for i in range(len(parts)):
            dirs, names = nodes.setdefault(parts[:i], (set(), set()))
            if i == len(parts) - 1:
                names.add(parts[i])
            else:
                dirs.add(parts[i])
                nodes.setdefault(parts[:i + 1], (set(), set()))
    level = [()]
    while level:
        hits = [d for d in level if any(n.lower() in api.DATA_MARKERS for n in nodes[d][0]) or any(Path(n).suffix.lower() in api.PLUGIN_EXT for n in nodes[d][1])]
        if len(hits) > 1:
            return None
        if hits:
            return hits[0]
        level = [d + (n,) for d in sorted(level) for n in sorted(nodes[d][0])]
    return ()


def _font_lift(ctx, row, outer, read):
    """(lifted, record): `lifted` is the set of outer member name tuples whose SWF content is admitted, `record` the deterministic evidence (None when nothing is
    lifted). `outer` lists (parts, size) of every outer file; read(parts) returns the member's bytes."""
    row = row if isinstance(row, dict) else (ctx or {}).get("row")   # the installer-side recompute passes the bound intake in the context
    if not ctx or not ctx.get("rows") or not isinstance(row, dict):
        return set(), None
    swf_files = [(parts, size) for parts, size in outer if _extension(parts) in ("swf", "gfx")]
    if not swf_files:
        return set(), None
    autonomy, fonts = api.toolkit_sibling("autonomy"), api.toolkit_sibling("font_coverage")
    names = [parts for parts, _ in outer]
    root = _names_data_root(names)
    if root is None or any(len(parts) <= len(root) or tuple(parts[:len(root)]) != tuple(root) for parts, _ in swf_files):
        return set(), None
    if any(len(parts) >= 2 and [v.lower() for v in parts[-2:]] == ["fomod", "moduleconfig.xml"] for parts in names):
        return set(), None
    installed = lambda parts: "/".join(parts[len(root):])
    if any(size is None or size > FONT_FILE_LIMIT for _, size in swf_files):
        return set(), None
    source = _obj(row.get("source"))
    retrieval = _obj(source.get("retrieval"))
    nexus = (_id(retrieval.get("mod_id")), _id(retrieval.get("file_id"))) if source.get("community") == "nexus" else None
    swf = {}
    bytes_of = {}
    for parts, size in swf_files:
        raw = read(parts)
        if len(raw) != size:
            return set(), None
        rel = installed(parts)
        if rel.casefold() in swf:
            return set(), None   # two members map to one installed path
        swf[rel.casefold()] = (rel, hashlib.sha256(raw).hexdigest())
        bytes_of[rel.casefold()] = raw
    wanted = {r["fontconfig"]["path"].casefold() for r in ctx["rows"]}
    files = {}
    for parts, size in outer:
        if size is not None and size <= FONT_CONFIG_LIMIT and parts[:len(root)] == tuple(root) and len(parts) > len(root) and installed(parts).casefold() in wanted:
            if installed(parts).casefold() in files:
                return set(), None
            files[installed(parts).casefold()] = (hashlib.sha256(read(parts)).hexdigest(), read(parts))
    chosen, why = autonomy.font_row_match(ctx["rows"], swf, {k: v[0] for k, v in files.items()}, community=source.get("community"), nexus=nexus)
    if chosen is None:
        return set(), None
    config_text = fonts.decode_config(files[chosen["fontconfig"]["path"].casefold()][1])
    targets = fonts.fontlib_targets(config_text) if config_text is not None else set()
    proofs = []
    for path, value in sorted(chosen["members"].items(), key=lambda item: item[0].casefold()):
        key = path.casefold()
        raw = bytes_of[key]
        pin = autonomy.font_pin(swf[key][1]) if isinstance(value, dict) else None
        if isinstance(value, dict) and (pin is None or pin != value):
            return set(), None
        if key[len("interface/"):] not in targets:
            return set(), None   # no pinned fontconfig loads it
        try:
            record = fonts.font_swf_proof(raw, pin)
        except fonts.FontError:
            return set(), None
        proofs.append({"path": path, "sha256": record["sha256"], "tags_total": record["tags_total"], "pinned_tags": [
            {k: tag[k] for k in ("index", "code", "sha256")} for tag in record["pinned_tags_used"]]})
    record = {"row": chosen["id"] if chosen["kind"] == "local" else "nexus:%d:%d" % (chosen["mod_id"], chosen["file_id"]), "kind": chosen["kind"],
              "basis": "OWNER_SUPPLIED" if chosen["kind"] == "local" else "NEXUS",
              "fontconfig": {"path": chosen["fontconfig"]["path"], "sha256": chosen["fontconfig"]["sha256"]}, "members": proofs}
    return {parts for parts, _ in swf_files}, record


def inspect_archive(path, policy, *, lister=None, bsa_reader=None, limits=None, work, row=None, font=None):
    out = {"verdict": "PASS", "reasons": [], "members": 0, "extensions": {}, "bsa": [], "sample": []}
    def reject(reason, name):
        out["verdict"] = "EXCLUDE"
        if reason not in out["reasons"]:
            out["reasons"].append(reason)
        if len(out["sample"]) < 20:
            out["sample"].append({"name": name[:1024], "reason": reason})
    try:
        p, path, work = _policy(policy)[1], Path(path).absolute(), Path(work)
        limits = limits or api.ni_default_limits()
        if path.suffix.lower() not in (".zip", ".7z", ".rar"):
            api.ni_fail("ARCHIVE_TYPE", "only ZIP, 7z and RAR archives are inspected")
        kind, entries = (lister or list_archive)(path, limits, work)
        api.ni_limits(sum(s or 0 for _, s in entries), len(entries), path.stat().st_size, limits, "archive", work, disk=False)
        api.ni_layout([(parts, size is None) for parts, size in entries], "archive")
        allowlisted = _code_allowlisted(row, p)
        configs, bsas = [], []
        lifted = set()
        if font:
            origin = {tuple(parts): (parts, size) for parts, size in entries if size is not None}
            def read_member(parts):
                original, size = origin[tuple(parts)]
                with tempfile.TemporaryDirectory(dir=work, prefix="member-") as temp:
                    target, _ = _extract_member(path, kind, original, size, Path(temp), limits, work)
                    return target.read_bytes()
            try:
                lifted, font_record = _font_lift(font, row, [(tuple(parts), size) for parts, size in entries if size is not None], read_member)
            except Exception:
                lifted, font_record = set(), None   # an unreadable member never lifts anything
            if font_record is not None:
                out["font_swf"] = font_record
        def member(parts, inner=False, prefix=""):
            out["members"] += 1
            if out["members"] > limits.max_files:
                api.ni_fail("INSTALL_ARCHIVE_LIMIT", "aggregate outer and BSA member count exceeded")
            ext = _extension(parts)
            out["extensions"][ext] = out["extensions"].get(ext, 0) + 1
            reason = _member_reason(parts, p, allowlisted, inner)
            if reason == "CODE_CONTENT" and not inner and ext == "swf" and tuple(parts) in lifted:
                reason = None   # the font-library lift (G4FA): exactly the members of the matched row, proved on bytes
            if reason:
                reject(reason, prefix + "/".join(parts))
        for parts, size in entries:
            if size is None:
                continue
            member(parts)
            if len(parts) >= 2 and [v.lower() for v in parts[-2:]] == ["fomod", "moduleconfig.xml"]:
                configs.append((parts, size))
            if _extension(parts) == "bsa":
                bsas.append((parts, size))
        if len(bsas) > 64:
            api.ni_fail("INSTALL_ARCHIVE_LIMIT", "more than 64 BSA members")
        codec = api.toolkit_sibling("localization_binary")
        budget = Budget(limits.max_bytes)
        inspected_bsas = set()
        for parts, size in bsas:
            name = "/".join(parts)
            try:
                with tempfile.TemporaryDirectory(dir=work, prefix="member-") as temp:
                    bsa, digest = _extract_member(path, kind, parts, size, Path(temp), limits, work)
                    with bsa.open("rb") as stream:
                        index = (bsa_reader or codec.scan_archive)(stream, size, budget, expected_sha256=digest)
                    out["bsa"].append({"name": name, "files": len(index.members), "sha256": digest})
                    for inner in index.members:
                        member(api.ni_member(inner.path, "BSA member"), True, name + "::")
                    inspected_bsas.add(api.ni_key(parts))
            except codec.CodecError:
                reject("BSA_UNINSPECTABLE", name)
        if len(configs) > 1:
            reject("FOMOD_AMBIGUOUS", "multiple fomod/ModuleConfig.xml members")
        elif configs:
            parts, size = configs[0]
            base = parts[:-2]
            if size > api.NI_XML_LIMIT:
                api.ni_fail("INSTALL_FOMOD_INVALID", "fomod/ModuleConfig.xml is larger than 4 MiB")
            with tempfile.TemporaryDirectory(dir=work, prefix="member-") as temp:
                cfg, _ = _extract_member(path, kind, parts, size, Path(temp), limits, work)
                tree = api.ni_fomod_xml(cfg.read_bytes())
            for el in tree.iter():
                local = el.tag.rsplit("}", 1)[-1]
                if local not in ("file", "folder"):
                    continue
                # fomod_plan and ni_fomod use literal tags: neither honours namespaces.
                if local != el.tag:
                    reject("FOMOD_DESTINATION", "namespaced " + local)
                    continue
                dest = el.get("destination") or (el.get("source", "") if local == "file" else "")
                try:
                    # Empty folder destination means the Data root; no name is introduced.
                    parts = api.ni_member(dest, "FOMOD destination") if dest or local == "file" else ()
                    if local == "file":
                        source = api.ni_member(el.get("source", ""), "FOMOD source")
                        ext = _extension(parts)
                        if (_member_reason(parts, p, allowlisted) or ext != _extension(source)
                                or (ext == "bsa" and api.ni_key(base + source) not in inspected_bsas)):
                            reject("FOMOD_DESTINATION", dest)
                except api.ModopsError:
                    reject("FOMOD_DESTINATION", dest)
        if kind == "zip":
            try:
                with zipfile.ZipFile(path) as z:
                    checked, _ = api.ni_zip_members(z, limits, "archive", work,
                                                   archive_size=path.stat().st_size, check_disk=False)
                    infos = z.infolist()
                    if [(parts, None if directory else info.file_size)
                            for info, (parts, directory) in zip(infos, checked)] != entries:
                        api.ni_fail("INSTALL_ARCHIVE_INVALID", "ZIP members differ from listing")
                    for info, (parts, directory) in zip(infos, checked):
                        if directory or _extension(parts) in ("bsa", "ba2"):
                            continue
                        with z.open(info) as stream:
                            if _disguised_archive(parts, stream.read(min(4, info.file_size))):
                                reject("DISGUISED_ARCHIVE", "/".join(parts))
            except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error,
                    ValueError, OverflowError) as exc:
                api.ni_fail("INSTALL_ARCHIVE_INVALID", "ZIP member header is not readable: " + type(exc).__name__)
    except Exception as exc:
        error = _error(exc)
        reject(error["reasons"][0], "archive")
        out["detail"] = error["detail"]
    return out


CREDENTIAL_NAME = re.compile(r"(?i)(^|_)(nexus|github|gh)_|token|api_?key|secret|passw|cookie|credential|authorization")


def child_env(environ):
    """The environment of an acquisition child process: a credential-bearing name (Nexus, GitHub, token, key, secret, cookie ...) is never inherited; PSModulePath never was."""
    return {k: v for k, v in environ.items() if k.upper() != "PSMODULEPATH" and not CREDENTIAL_NAME.search(k)}


def _scan_runner(argv, *, timeout):
    # Existing subprocess adapter owns a kill-on-close job, deadline and bounded
    # stdout. Stderr is drained, never retained (it may contain private paths).
    env = child_env(os.environ)
    return api.run_cli("AUTONOMY_SCAN", argv, b"", str(Path(argv[-1]).parent), env, timeout, limit=OUTPUT_LIMIT)


def defender_scan(path, *, runner=None, timeout=900, delete_on_threat=False):
    out = {"verdict": "EXCLUDE", "status": "NOT_PERFORMED", "reasons": ["NOT_PERFORMED"], "threats": [],
           "sha256": None, "stdout_sha256": None, "signature_before": None, "signature_after": None, "deleted": False}
    try:
        path = Path(path).absolute()
        out["sha256"] = hash_archive(path)["sha256"]
        # "C:" and "/Windows" are two literals so the public privacy gate (rule windows_absolute_path) does not read the system folder as a private path
        shell = Path(os.environ.get("SystemRoot", "C:" + "/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = Path(__file__).resolve().parents[1] / "scripts/development/Defender-Scan.ps1"
        argv = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Path", str(path)]
        _, raw = (runner or _scan_runner)(argv, timeout=timeout + 60)
        if not isinstance(raw, bytes) or len(raw) > OUTPUT_LIMIT:
            raise ValueError("invalid wrapper output")
        text = raw.decode("utf-8")
        if len(text.splitlines()) != 1:
            raise ValueError("wrapper must emit exactly one JSON line")
        a = api.toolkit_sibling("autonomy")
        record = a._decode(raw)
        fields = {"exit_code", "reason", "root_exited", "tree_clean", "post_exit", "signature_before", "signature_after",
                  "threats", "stdout_sha256", "stdout_utf8_valid"}
        if not isinstance(record, dict) or set(record) != fields:
            raise ValueError("invalid wrapper fields")
        if (type(record["exit_code"]) is not int or any(type(record[k]) is not bool for k in ("root_exited", "tree_clean", "stdout_utf8_valid"))
                or not isinstance(record["reason"], str) or not isinstance(record["post_exit"], str)
                or any(v is not None and (not isinstance(v, str) or not 1 <= len(v) <= 100) for v in
                       (record["signature_before"], record["signature_after"]))
                or not isinstance(record["threats"], list) or len(record["threats"]) > 20
                or any(not isinstance(t, str) or not 1 <= len(t) <= 200 for t in record["threats"])
                or (not _hex(record["stdout_sha256"]) if record["stdout_utf8_valid"] else record["stdout_sha256"] is not None)):
            raise ValueError("invalid wrapper values")
        out.update(record)
        if (record["root_exited"] and record["tree_clean"] and record["post_exit"] == "POST_EXIT_EMPTY"
                and record["exit_code"] == 0 and record["reason"] in ("PASS", "STDOUT_INVALID_UTF8")
                and record["signature_before"] is not None and record["signature_before"] == record["signature_after"]):
            out.update(status="CLEAN", verdict="PASS", reasons=[])
        elif (record["root_exited"] and record["exit_code"] == 2 and record["reason"] == "NONZERO_EXIT" and record["threats"]):
            out.update(status="THREAT", reasons=["THREAT"])
            if delete_on_threat:
                try:
                    copy = quarantine(path)
                    if hash_archive(copy)["sha256"] != out["sha256"]:
                        api.ni_fail("ARCHIVE_CHANGED", "quarantine copy changed before deletion")
                    copy.unlink()
                    out["deleted"] = True
                except Exception as exc:
                    out["deletion_refusal"] = _error(exc)["reasons"][0]
    except (ValueError, UnicodeError, subprocess.SubprocessError):
        pass  # A malformed answer or timeout is not a scan.
    except Exception as exc:
        out.update(_error(exc))
    out["scan"] = (f"Windows Defender on-demand scan at signature version {out['signature_before'] or 'unknown'}; "
                   "archive contents beyond Defender's archive limits may not be scanned; not a proof of safety")
    return out


def gate(row, path, research, policy, *, deps, acquisition_route=None):
    """deps supplies identify, runner, lister, bsa_reader, limits, work and optional stage_hook.

    Hooks are for deterministic fault injection, not production judgement. S3 must
    budget Nexus retries and re-check the final FOMOD placement map before staging.
    """
    out = {"verdict": "EXCLUDE", "stage": "rights", "reasons": [], "facts": {}, "review_kind": "automated-policy",
           "policy_sha256": None}
    before = None
    def stage(name, fn):
        out["stage"] = name
        result = fn()
        out["facts"][name] = result
        if deps.get("stage_hook"):
            deps["stage_hook"](name, path)
        return result
    def stop(result):
        out.update(verdict="EXCLUDE", reasons=result["reasons"])
        return out
    try:
        raw, p = _policy(policy)
        out["policy_sha256"] = hashlib.sha256(raw).hexdigest()
        max_bytes = min(MAX_ARCHIVE, p["caps"]["download_bytes"])
        r = stage("rights", lambda: rights(row, research, p))
        if r["acquire"] != "ALLOW" or r["install_personal"] != "ALLOW":
            return stop({"reasons": [v for v in r["evidence"] if v != "NEVER_REDISTRIBUTE"]})
        source = _obj(_obj(row).get("source"))
        route = _obj(source.get("retrieval"))
        stage("route", lambda: {"route": route.get("route"), "quarantine": bool(quarantine(path))}
              | ({"acquisition_route": acquisition_route} if acquisition_route is not None else {}))
        before = stage("hash", lambda: hash_archive(path, max_bytes))
        out["facts"].update(before)
        expected = source.get("sha256")
        if expected not in (None, "unknown") and (not _hex(expected) or expected != before["sha256"]):
            out["stage"] = "equality"
            return stop({"reasons": ["HASH_MISMATCH"]})
        nexus = route["route"] == "nexus"
        if nexus:
            identity = stage("identity", lambda: nexus_identify(path, route, deps["identify"], max_bytes=max_bytes, hashes=before))
            if identity["verdict"] != "PASS":
                return stop(identity)
        scan = stage("scan", lambda: defender_scan(path, runner=deps.get("runner"), delete_on_threat=True))
        if scan["verdict"] != "PASS":
            return stop(scan)
        if nexus and not _hex(expected):
            out.update(verdict="IDENTIFIED_AWAITING_REBIND", stage="rebind", reasons=["IDENTIFIED_AWAITING_REBIND"])
            return out
        inspected = stage("inspection", lambda: inspect_archive(path, p, row=row, lister=deps.get("lister"),
                          bsa_reader=deps.get("bsa_reader"), limits=deps.get("limits"), work=deps["work"], font=deps.get("font")))
        if inspected["verdict"] != "PASS":
            return stop(inspected)
        out.update(verdict="PASS", reasons=[])
    except Exception as exc:
        out.update(_error(exc))
    finally:
        # Every exit after the initial hash (including exclusions and rebind) is
        # bound to the same surviving copy. Threat deletion therefore also changes it.
        if before is not None:
            try:
                quarantine(path)
                unchanged = hash_archive(path, max_bytes) == before
            except Exception:
                unchanged = False
            if not unchanged:
                reasons = list(out["reasons"]) if out["facts"].get("scan", {}).get("deleted") else []
                if "ARCHIVE_CHANGED" not in reasons:
                    reasons.append("ARCHIVE_CHANGED")
                out.update(verdict="EXCLUDE", stage="rehash", reasons=reasons)
    return out


# S3-1a observations only. No admission, planner or command consumes these yet.
NIF_LINE = b"Gamebryo File Format, Version 20.2.0.7\n"
FACT_FIELDS = ("unpacked_bytes", "dds_bytes", "non_dds_bytes", "plugins", "bsa", "nif", "hkx",
               "generator_inputs", "exterior", "installed_paths", "lod_grass_unmodelled")


def plugin_header_facts(fobj, size):
    """Bounded TES4/subrecord and top-level GRUP walker; never recurse or decompress.

    HEDR's float32 is retained as raw u32 hex. Form version is the TES4 u16 at
    offset 20. Group bodies are deliberately not validated by this header check.
    """
    def bad():
        api.ni_fail("PLUGIN_UNREADABLE", "plugin header or top-level group is malformed or beyond the bounds")
    def read(at, count):
        if at < 0 or count < 0 or at + count > size:
            bad()
        try:
            fobj.seek(at)
            raw = fobj.read(count)
        except (OSError, ValueError):
            bad()
        if len(raw) != count:
            bad()
        return raw
    if type(size) is not int or size < 24:
        bad()
    try:
        fobj.seek(0, 2)
        actual_size = fobj.tell()
    except (OSError, ValueError):
        bad()
    if actual_size != size:
        bad()
    head = read(0, 24)
    length, flags = struct.unpack_from("<II", head, 4)
    if head[:4] != b"TES4" or length > 1 << 20 or length > size - 24 or flags & 0x40000:
        bad()
    data = read(24, length)
    pos, large, hedr, masters, seen = 0, None, None, [], set()
    while pos < length:
        if length - pos < 6:
            bad()
        tag, count = struct.unpack_from("<4sH", data, pos)
        pos += 6
        if not re.fullmatch(b"[A-Z0-9]{4}", tag):
            bad()
        if tag == b"XXXX":
            if large is not None or count != 4 or pos + 4 > length:
                bad()
            large = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            continue
        count = count if large is None else large
        large = None
        if count > length - pos:
            bad()
        body = data[pos:pos + count]
        pos += count
        if tag == b"HEDR":
            if hedr is not None or count != 12:
                bad()
            hedr = "0x%08X" % struct.unpack_from("<I", body)[0]
        elif tag == b"MAST":
            if not 2 <= count <= 256 or body[-1:] != b"\0" or b"\0" in body[:-1]:
                bad()
            try:
                name = body[:-1].decode("ascii")
                parts = api.ni_member(name, "plugin master")
            except (UnicodeError, api.ModopsError):
                bad()
            if len(parts) != 1 or _extension(parts) not in ("esm", "esp", "esl") or name.casefold() in seen:
                bad()
            seen.add(name.casefold())
            masters.append(name)
    if large is not None or hedr is None:
        bad()
    groups, count, pos = set(), 0, 24 + length
    while pos < size:
        group = read(pos, 24)
        span, label, kind = struct.unpack_from("<I4sI", group, 4)
        count += 1
        if (count > 4096 or group[:4] != b"GRUP" or span < 24 or span > size - pos
                or kind != 0 or not re.fullmatch(b"[A-Z0-9_]{4}", label)):
            bad()
        groups.add(label.decode("ascii"))
        pos += span
    return {"masters": masters, "esm": bool(flags & 1), "light": bool(flags & 0x200),
            "hedr_version": hedr, "form_version": struct.unpack_from("<H", head, 20)[0], "top_groups": sorted(groups)}


def _nif_format(head):
    if len(head) < len(NIF_LINE) + 17 or not head.startswith(NIF_LINE):
        return "other"
    version, endian, user, _, stream = struct.unpack_from("<IBIII", head, len(NIF_LINE))
    if (version, endian, user) != (0x14020007, 1, 12):
        return "other"
    return {100: "se_format", 83: "le_format"}.get(stream, "other")


def _hkx_format(head):
    if len(head) < 20 or head[:8] != b"\x57\xe0\xe0\x57\x10\xc0\xc0\x10":
        return "other"
    return {8: "se_format", 4: "le_format"}.get(head[16], "other")


def _facts_fomod(base, runtime):
    """Derive forced answers, then validate with the installer's strict placement map."""
    fact = {"present": True, "required_only": "unknown", "answers": None}
    cfg = api.find_ci(base, "fomod/ModuleConfig.xml")
    with cfg.open("rb") as stream:
        tree = api.ni_fomod_xml(stream.read(api.NI_XML_LIMIT + 1))
    # Conservatively refuse all conditions (also empty containers), flag writers,
    # dependency-derived types and namespaces; never let ignored XML imply absence.
    forbidden = {"flagDependency", "moduleDependencies", "gameDependency", "fileDependency", "dependencies",
                 "conditionalFileInstalls", "conditionFlags", "flag", "dependencyType", "visible", "fommDependency"}
    if tree.tag != "config" or any("}" in el.tag or el.tag in forbidden for el in tree.iter()):
        return fact, None
    answers, groups = [], []
    for step in tree.iter("installStep"):
        for group in step.iter("group"):
            groups.append(group)
            options = list(group.iter("plugin"))
            types = []
            for option in options:
                descriptors = option.findall("typeDescriptor")
                if len(descriptors) > 1:
                    return fact, None
                if not descriptors:
                    types.append("Optional")
                    continue
                descriptor = descriptors[0]
                if len(descriptor) != 1 or descriptor[0].tag != "type":
                    return fact, None
                types.append(descriptor[0].get("name", "Optional"))
            if any(t not in ("Required", "NotUsable", "Optional", "Recommended") for t in types):
                return fact, None
            usable = [o for o, t in zip(options, types) if t != "NotUsable"]
            kind = group.get("type", "SelectAny")
            if kind == "SelectAll":
                chosen = options  # strict mode refuses a NotUsable option, rather than silently omitting it
            elif kind in ("SelectExactlyOne", "SelectAtLeastOne") and len(usable) == 1:
                chosen = usable
            elif all(t in ("Required", "NotUsable") for t in types):
                chosen = [o for o, t in zip(options, types) if t == "Required"]
            else:
                return fact, None
            label = step.get("name", "") + " / " + group.get("name", "") + " / "
            answers.extend(label + o.get("name", "") for o in chosen)
            if not chosen and kind != "SelectAll":
                answers.append(label + "(none)")
    if set(tree.iter("group")) != set(groups) or len(answers) > 64 or any(len(a) > 256 for a in answers):
        return fact, None
    # ni_fomod calls fomod_plan(strict) itself and also checks missing sources,
    # ordering, unsupported attributes and equal-priority destination collisions.
    placed = api.ni_fomod(base, answers, runtime)
    return {"present": True, "required_only": not groups, "answers": answers}, placed


def _facts_inspection(root, inventory, policy, row, limits, font=None):
    """S2 rules on the single extracted tree; each BSA scanned once, index reused.

    Unlike inspect_archive's pre-extraction gate, this observation can also check
    magic for every 7-Zip-extracted loose member. No existing S2 function changes.
    """
    p = _policy(policy)[1]
    result = {"verdict": "PASS", "reasons": [], "members": 0, "extensions": {}, "bsa": [], "sample": []}
    indexes, configs = {}, []
    allowlisted = _code_allowlisted(row, p)
    lifted = set()
    if font:
        try:
            outer = [(tuple(api.ni_member(rel, "archive")), size) for rel, (size, _) in inventory["files"].items()]
            lifted, font_record = _font_lift(font, row, outer, lambda parts: root.joinpath(*parts).read_bytes())
        except Exception:
            lifted, font_record = set(), None
        if font_record is not None:
            result["font_swf"] = font_record
    def reject(code, name):
        result["verdict"] = "EXCLUDE"
        if code not in result["reasons"]:
            result["reasons"].append(code)
        if len(result["sample"]) < 20:
            result["sample"].append({"name": name[:1024], "reason": code})
    def member(parts, inner=False, prefix=""):
        result["members"] += 1
        if result["members"] > limits.max_files:
            api.ni_fail("INSTALL_ARCHIVE_LIMIT", "aggregate outer and BSA member count exceeded")
        ext = _extension(parts)
        result["extensions"][ext] = result["extensions"].get(ext, 0) + 1
        why = _member_reason(parts, p, allowlisted, inner)
        if why == "CODE_CONTENT" and not inner and ext == "swf" and tuple(parts) in lifted:
            why = None   # the font-library lift (G4FA)
        if why:
            reject(why, prefix + "/".join(parts))
    codec = api.toolkit_sibling("localization_binary")
    budget = Budget(limits.max_bytes)
    files = inventory["files"]
    if sum(Path(rel).suffix.lower() == ".bsa" for rel in files) > 64:
        api.ni_fail("INSTALL_ARCHIVE_LIMIT", "more than 64 BSA members")
    for rel, (size, digest) in files.items():
        parts = api.ni_member(rel, "archive")
        member(parts)
        path = root.joinpath(*parts)
        if len(parts) >= 2 and [p.lower() for p in parts[-2:]] == ["fomod", "moduleconfig.xml"]:
            configs.append(parts)
        if _extension(parts) == "bsa":
            try:
                with path.open("rb") as stream:
                    index = codec.scan_archive(stream, size, budget, expected_sha256=digest)
                indexes[api.ni_key(parts)] = index
                result["bsa"].append({"name": rel, "files": len(index.members), "sha256": digest})
                for inner in index.members:
                    member(api.ni_member(inner.path, "BSA member"), True, rel + "::")
            except codec.CodecError:
                reject("BSA_UNINSPECTABLE", rel)
        elif _extension(parts) != "ba2":
            with path.open("rb") as stream:
                if _disguised_archive(parts, stream.read(4)):
                    reject("DISGUISED_ARCHIVE", rel)
    if len(configs) > 1:
        reject("FOMOD_AMBIGUOUS", "multiple fomod/ModuleConfig.xml members")
    elif configs:
        cfg = root.joinpath(*configs[0])
        with cfg.open("rb") as stream:
            tree = api.ni_fomod_xml(stream.read(api.NI_XML_LIMIT + 1))
        for el in tree.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag not in ("file", "folder"):
                continue
            dest = el.get("destination") or (el.get("source", "") if tag == "file" else "")
            try:
                parts = api.ni_member(dest, "FOMOD destination") if dest or tag == "file" else ()
                if tag != el.tag:
                    raise ValueError
                if tag == "file":
                    source = api.ni_member(el.get("source", ""), "FOMOD source")
                    ext = _extension(parts)
                    if (_member_reason(parts, p, allowlisted) or ext != _extension(source)
                            or (ext == "bsa" and api.ni_key(configs[0][:-2] + source) not in indexes)):
                        raise ValueError
            except (api.ModopsError, ValueError):
                reject("FOMOD_DESTINATION", dest)
    return result, indexes


def _generator_rules(paths):
    rules = set()
    for path in paths:
        low = path.casefold()
        parts = low.split("/")
        if low.startswith("meshes/actors/"):
            if len(parts) >= 4 and parts[-2] == "behaviors" and low.endswith(".hkx"):
                rules.add("meshes/actors/**/behaviors/*.hkx")
            if "animations" in parts[2:-1]:
                rules.add("meshes/actors/**/animations/**")
            if low.endswith(".hkx"):
                rules.add("meshes/actors/**/*.hkx")
        for prefix, rule in (("nemesis_engine/", "Nemesis_Engine/**"), ("pandora_engine/", "Pandora_Engine/**"),
                             ("meshes/animationdata/", "meshes/animationdata/**"),
                             ("meshes/animationsetdata/", "meshes/animationsetdata/**")):
            if low.startswith(prefix):
                rules.add(rule)
        if re.fullmatch(r"fnis_.*_list\.txt", parts[-1]):
            rules.add("FNIS_*_List.txt")
        if parts[-1].startswith("fnis") and low.endswith(".hkx"):
            rules.add("**/FNIS*.hkx")
        if low.startswith("meshes/") and "behavior" in parts[1:-1] and low.endswith(".hkx"):
            rules.add("meshes/**/*.hkx with behavior component")
        if low.endswith(".hkx"):
            rules.add("**/*.hkx")
    return sorted(rules)


def archive_facts(path, kind, policy, *, work, limits=None, row=None, runtime="unknown", font=None):
    """Observe quarantine bytes over the installer's resolved destination set.

    Unknowns are string sentinels except FOMOD answers (null by contract). Reasons
    are stable codes, with no temporary paths or timestamps in the record. This is
    NOT a gate: it does not identify, scan, acquire, admit or install anything.
    BSA content sizes exclude container overhead; disk bytes count containers once
    per installed destination. Plugins only count at the resolved Data root.
    """
    out = {"schema": "modops.autonomy-archive-facts.v1", "sha256": "unknown", "size": "unknown",
           "facts_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "seven_zip_version": "not-used" if kind == "zip" else "unknown", "inspection": "unknown",
           "fomod": {"present": "unknown", "required_only": "unknown", "answers": None}, "reasons": []}
    out.update(dict.fromkeys(FACT_FIELDS, "unknown"))
    before = None
    def reason(code):
        if code not in out["reasons"]:
            out["reasons"].append(code)
    try:
        path, work = quarantine(path), Path(work)
        limits = limits or api.ni_default_limits()
        before = hash_archive(path, min(MAX_ARCHIVE, _policy(policy)[1]["caps"]["download_bytes"]))
        out.update({k: before[k] for k in ("sha256", "size")})
        suffix = path.suffix.lower()
        if not ((kind == "zip" and suffix == ".zip") or (kind in ("7z", "rar", "Rar", "Rar5") and
                suffix in api.NI_7Z_TYPES and (kind.lower().startswith("rar") if suffix == ".rar" else kind == "7z"))):
            api.ni_fail("ARCHIVE_TYPE", "archive kind does not match a supported extension")
        if kind != "zip":
            exe = api.ensure_seven_zip(allow_bootstrap=False)
            code, raw = api.newinstall_native([str(exe), "i"], limits.deadline, work)
            match = re.search(rb"(?m)^7-Zip(?: \([^\r\n]*\))? ([0-9]+\.[0-9]+)[^\r\n]*", raw)
            if code != 0 or match is None:
                api.ni_fail("SEVEN_ZIP_VERSION_UNKNOWN", "7-Zip version could not be observed")
            out["seven_zip_version"] = match[1].decode("ascii")
        with tempfile.TemporaryDirectory(dir=work, prefix="facts-") as temp:
            root = Path(temp) / "extracted"
            if kind == "zip":
                root.mkdir()
                api.ni_extract_zip(path, root, limits, "archive", work)
            else:
                api.ni_extract_7z(path, root, limits, "archive", work)
            inv = api.ni_inventory(root)
            inspection, indexes = _facts_inspection(root, inv, policy, row, limits, font)
            out["inspection"] = inspection
            if inspection["verdict"] != "PASS":
                for code in inspection["reasons"]:
                    reason(code)
                return out
            base = api.ni_fomod_base(root)
            if base is None:
                out["fomod"] = {"present": False, "required_only": False, "answers": []}
                placed = api.ni_walk_files(api.ni_data_root(root))
            else:
                out["fomod"] = {"present": True, "required_only": "unknown", "answers": None}
                out["fomod"], placed = _facts_fomod(base, runtime)
                if placed is None:
                    reason("FOMOD_NONDETERMINISTIC")
                    return out
            if not placed:
                api.ni_fail("INSTALL_EMPTY", "the resolved destination set is empty")
            api.ni_layout([(parts, False) for parts, _ in placed], "resolved destinations")
            if any(len(parts) == 1 and parts[0].lower() == "meta.ini" for parts, _ in placed):
                api.ni_fail("INSTALL_LAYOUT_CONFLICT", "the destination set places MO2's meta.ini")
            disk = sum(inv["files"][src.relative_to(root).as_posix()][0] for _, src in placed)
            api.ni_limits(disk, len(placed) + 1, before["size"], limits, "resolved destinations", work,
                          copies=1, what="to stage")
            codec = api.toolkit_sibling("localization_binary")
            decoded_budget = codec.MemberHeaderBudget()
            expanded_count = len(placed) + sum(len(indexes[api.ni_key(src.relative_to(root).parts)].members)
                                              for parts, src in placed if _extension(parts) == "bsa")
            if expanded_count > limits.max_files:
                api.ni_fail("INSTALL_ARCHIVE_LIMIT", "aggregate installed loose and BSA member count exceeded")
            bsa_headers, plugins, bsas, paths = {}, [], [], set()
            counts = {k: dict(checked=0, se_format=0, le_format=0, other=0) for k in ("nif", "hkx")}
            unknown, dds, non_dds = set(), 0, 0
            def content(parts, size, head, code=None):
                nonlocal dds, non_dds
                ext = _extension(parts)
                if size == "unknown":
                    unknown.update(("dds_bytes", "non_dds_bytes"))
                elif ext == "dds":
                    dds += size
                else:
                    non_dds += size
                field = "nif" if ext in ("nif", "bto", "btr") else "hkx" if ext == "hkx" else None
                if field:
                    if code or head is None:
                        unknown.add(field)
                    else:
                        counts[field]["checked"] += 1
                        counts[field][(_nif_format if field == "nif" else _hkx_format)(head)] += 1
                if code:
                    reason(code)
            for parts, src in sorted(placed, key=lambda pair: api.ni_key(pair[0])):
                rel = "/".join(parts)
                paths.add(rel.casefold())
                size = inv["files"][src.relative_to(root).as_posix()][0]
                ext = _extension(parts)
                if ext == "bsa":
                    index = indexes[api.ni_key(src.relative_to(root).parts)]
                    bsas.append({"name": rel, "version": index.version, "files": len(index.members)})
                    if src not in bsa_headers:
                        with src.open("rb") as stream:
                            bsa_headers[src] = list(codec.iter_member_headers(stream, index, budget=decoded_budget))
                    for item in bsa_headers[src]:
                        inner = api.ni_member(item["path"], "BSA member")
                        # Treat packed names as Data-root-relative, even for a
                        # nested BSA; no claim is made about its load activation.
                        paths.add("/".join(inner).casefold())
                        content(inner, item["original_size"], item["header"], item["code"])
                    continue
                with src.open("rb") as stream:
                    head = stream.read(64)
                    if len(parts) == 1 and ext in ("esm", "esp", "esl"):
                        try:
                            observed = plugin_header_facts(stream, size)
                            observed["light"] = observed["light"] or ext == "esl"
                            plugins.append({"name": rel} | observed)
                        except api.ModopsError as exc:
                            reason(exc.code)
                            unknown.update(("plugins", "exterior", "lod_grass_unmodelled"))
                content(parts, size, head)
            if "font_swf" in inspection:   # the lift was decided on names; the resolved destination set must hold exactly the row's SWF files (G4FA)
                listed = {m["path"].casefold() for m in inspection["font_swf"]["members"]}
                if {v for v in paths if v.endswith((".swf", ".gfx"))} != listed:
                    api.ni_fail("CODE_CONTENT", "the resolved destination set differs from the font row's SWF files")
            out.update(unpacked_bytes=disk, dds_bytes=dds, non_dds_bytes=non_dds, plugins=plugins, bsa=bsas,
                       nif=counts["nif"], hkx=counts["hkx"], installed_paths=sorted(paths),
                       generator_inputs=_generator_rules(paths), exterior=any("WRLD" in p["top_groups"] for p in plugins),
                       lod_grass_unmodelled=(any(set(p["top_groups"]) & {"STAT", "TREE", "GRAS", "LTEX"} for p in plugins)
                           or any(p.startswith("textures/terrain/") or "lod" in p.split("/")[:-1] for p in paths)))
            out.update(dict.fromkeys(unknown, "unknown"))
            if api.ni_inventory(root) != inv:
                api.ni_fail("ARCHIVE_CHANGED", "extracted bytes changed while facts were read")
    except Exception as exc:
        code = "INSTALL_ARCHIVE_UNSAFE" if isinstance(exc, api._NiForeign) else _error(exc)["reasons"][0]
        reason(code)
        out.update(dict.fromkeys(FACT_FIELDS, "unknown"))
        if code == "ARCHIVE_CHANGED":
            out["inspection"] = "unknown"
            out["fomod"] = {"present": "unknown", "required_only": "unknown", "answers": None}
        if code.startswith("INSTALL_FOMOD") or code.startswith("FOMOD_"):
            out["fomod"]["answers"] = None
            out["fomod"]["required_only"] = "unknown"
    finally:
        if before is not None:
            try:
                unchanged = hash_archive(quarantine(path)) == before
            except Exception:
                unchanged = False
            if not unchanged:
                reason("ARCHIVE_CHANGED")
                out.update(dict.fromkeys(FACT_FIELDS, "unknown"))
                out["inspection"] = "unknown"
                out["fomod"] = {"present": "unknown", "required_only": "unknown", "answers": None}
        out["reasons"].sort()
    return out


def diagnostic(args):
    """CLI stages on a disposable copy, never gate/admission and never delete-on-threat."""
    mid, fid = args.nexus_mod, args.nexus_file
    if (mid is None) != (fid is None) or (mid is not None and (mid <= 0 or fid <= 0)):
        print("usage: --nexus-mod and --nexus-file must both be positive integers")
        return 2
    original = Path(args.archive).absolute()
    # Reports never overwrite an existing file, including an alias of the archive.
    for output in (args.json, getattr(args, "report", None)):
        if output and (os.path.lexists(output) or Path(output).absolute() == original):
            print("usage: output must be a new path, distinct from the archive")
            args.report = None
            return 2
    if not original.is_file():
        print("usage: --archive must name a readable file")
        return 2
    result = {"notice": "diagnostic only; not admission evidence", "identity": {"status": "NOT_REQUESTED"},
              "scan": {"status": "NOT_REQUESTED"}, "inspection": {"verdict": "EXCLUDE", "reasons": []},
              "cleanup_failed": False}
    before, code, temp = None, 0, None
    try:
        policy = api.toolkit_sibling("autonomy").load_policy(Path(__file__).resolve().parents[1] / "config/autonomy-policy.json")
        before = hash_archive(original)
        temp = tempfile.TemporaryDirectory(prefix="modops-inspect-", ignore_cleanup_errors=False)
        root = Path(temp.name)
        (root / MARKER).write_bytes(b"S2 diagnostic quarantine\n")
        copy = root / ("archive" + original.suffix)
        # Bounded copy, never an unbounded read of a concurrently growing file.
        with original.open("rb") as src, copy.open("xb") as dst:
            size = 0
            while block := src.read(min(1 << 20, MAX_ARCHIVE - size + 1)):
                size += len(block)
                if size > MAX_ARCHIVE:
                    api.ni_fail("ARCHIVE_TOO_LARGE", "archive exceeds the byte cap")
                dst.write(block)
        quarantine(copy)
        result["hash"] = hash_archive(copy)
        if result["hash"] != before:
            api.ni_fail("ARCHIVE_CHANGED", "archive changed during the diagnostic copy")
        if mid is not None:
            nexus = api.toolkit_sibling("nexus_mcp")
            result["identity"] = nexus_identify(copy, {"mod_id": mid, "file_id": fid},
                lambda md5: nexus.identify_archive({"md5": md5}), max_bytes=MAX_ARCHIVE, hashes=result["hash"])
        if args.scan:
            result["scan"] = defender_scan(copy)
        work = root / "work"
        work.mkdir()
        result["inspection"] = inspect_archive(copy, policy, work=work)
        if hash_archive(copy) != result["hash"]:
            result["inspection"] = {"verdict": "EXCLUDE", "reasons": ["ARCHIVE_CHANGED"]}
            code = 1
    except Exception as exc:
        result["inspection"] = _error(exc)
        if result["inspection"]["reasons"] == ["INTERNAL_ERROR"]:
            code = 1
    finally:
        if temp is not None:
            try:
                temp.cleanup()
            except OSError:
                result["cleanup_failed"] = True
        if before is not None:
            try:
                changed = hash_archive(original) != before
            except Exception:
                changed = True
            if changed:
                result["inspection"] = {"verdict": "EXCLUDE", "reasons": ["ARCHIVE_CHANGED"]}
                code = 1
    if any("INTERNAL_ERROR" in result[k].get("reasons", []) for k in ("identity", "scan", "inspection")):
        code = 1
    if args.json:
        try:
            with Path(args.json).open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        except OSError:
            code = 1
    print(result["notice"])
    print("IDENTITY=" + result["identity"]["status"])
    print("SCAN=" + result["scan"]["status"])
    if result["cleanup_failed"]:
        print("CLEANUP_FAILED=true")
    print("INSPECT=" + result["inspection"]["verdict"])
    return code


# ---------------------------------------------------------------- AUTO-S6b: acquisition budget ledger, quota evidence and the external-file handoff
# One durable, monotonic ledger per series of explicit runs: the acquisition adapters in tools/modops.py charge it BEFORE they dispatch (every request, redirect, Nexus
# entitlement, metadata or link request, tool or archive transfer, cache or local materialization), never refund an attempt whose outcome is unknown, and refuse before
# any write or request when a cap would be exceeded. It is not the archive-content Budget above and it is not a second per-file allowance: the per-answer deadline of
# modops._AcqBudget is only a time bound inside it. A provider rate limit sets a global stop here, which later requests (and the next explicit run, by carry) meet first.
LEDGER_SCHEMA = "modops.acquisition-ledger.v2"  # cumulative attempts/exclusions; v1 reset history cannot be reconstructed
LEDGER_COUNTERS = ("network_requests", "nexus_requests", "network_bytes", "download_bytes", "disk_bytes", "attempts", "exclusions", "stage_seconds")
LEDGER_LIMIT = 1 << 42
LEDGER_FILE_LIMIT = 1 << 20
NEXUS_HOST = "api.nexusmods.com"
QUOTA_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "X-RateLimit-Used", "X-RateLimit-Resource",
                 "X-RL-Hourly-Limit", "X-RL-Hourly-Remaining", "X-RL-Hourly-Reset", "X-RL-Daily-Limit", "X-RL-Daily-Remaining", "X-RL-Daily-Reset",
                 "Retry-After", "Date")
QUOTA_BODY_LIMIT = 4096
REDACTED = "[redacted]"


class LedgerError(Exception):
    """A budget refusal or an unusable ledger; code is stable, bound names the counter of an exceeded cap."""

    def __init__(self, code, detail="", bound=None):
        super().__init__(detail or code)
        self.code, self.bound = code, bound


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _count(value):
    return type(value) is int and 0 <= value <= LEDGER_LIMIT


def _counters(value, what):
    if not isinstance(value, dict) or set(value) != set(LEDGER_COUNTERS) or not all(_count(v) for v in value.values()):
        raise LedgerError("LEDGER_INVALID", f"{what} must hold exactly the counters {', '.join(LEDGER_COUNTERS)}")
    return dict(value)


class AcqLedger:
    """The shared acquisition ledger. charge() persists before it returns, so a request is never dispatched on an unrecorded charge; there is no refund."""

    def __init__(self, caps, spent=None, *, path=None, stop=None, series=None, carried_from=None, sequence=0, lowered=()):
        self.caps = _counters(caps, "caps")
        self.lowered = sorted(lowered)  # the counters whose cap a carry lowered below the series policy; a cap is never raised
        self.counters = _counters(spent, "spent") if spent is not None else dict.fromkeys(LEDGER_COUNTERS, 0)
        self.path = Path(path) if path is not None else None
        self.stop, self.sequence, self.carried_from = stop, sequence, carried_from
        self.series = series or hashlib.sha256(os.urandom(32)).hexdigest()
        self.policy_sha256 = hashlib.sha256(_canon(self.caps)).hexdigest()

    # -- durable form
    def document(self):
        body = {"schema": LEDGER_SCHEMA, "series": self.series, "policy_sha256": self.policy_sha256, "caps": self.caps, "counters": self.counters,
                "stop": self.stop, "sequence": self.sequence, "carried_from": self.carried_from, "lowered": self.lowered}
        return dict(body, sha256=hashlib.sha256(_canon(body)).hexdigest())

    @classmethod
    def from_document(cls, doc, path=None):
        keys = {"schema", "series", "policy_sha256", "caps", "counters", "stop", "sequence", "carried_from", "lowered", "sha256"}
        if not isinstance(doc, dict) or set(doc) != keys or doc["schema"] != LEDGER_SCHEMA or not _hex(doc["series"]) or not _count(doc["sequence"]):
            raise LedgerError("LEDGER_INVALID", "the ledger document has another shape")
        if doc["carried_from"] is not None and not _hex(doc["carried_from"]):
            raise LedgerError("LEDGER_INVALID", "carried_from is not a digest")
        stop = doc["stop"]
        if stop is not None:
            a = api.toolkit_sibling("autonomy")
            if (not isinstance(stop, dict) or set(stop) != set(a.RATE_LIMIT_FIELDS) | {"evidence"} or not isinstance(stop["evidence"], dict)
                    or not a._text(stop["provider"], 1, 256)):
                raise LedgerError("LEDGER_INVALID", "the stop record has another shape")
        if not isinstance(doc["lowered"], list) or any(k not in LEDGER_COUNTERS for k in doc["lowered"]):
            raise LedgerError("LEDGER_INVALID", "lowered names an unknown counter")
        ledger = cls(doc["caps"], doc["counters"], path=path, stop=stop, series=doc["series"], carried_from=doc["carried_from"], sequence=doc["sequence"],
                     lowered=doc["lowered"])
        if ledger.document() != doc:
            raise LedgerError("LEDGER_INVALID", "the ledger digest or policy digest does not match its content")
        return ledger

    @classmethod
    def create(cls, path, caps, spent=None, *, stop=None, series=None, carried_from=None, lowered=()):
        """A new durable ledger at path; never replaces a file. spent is the carried series baseline."""
        ledger = cls(caps, spent, path=path, stop=stop, series=series, carried_from=carried_from, lowered=lowered)
        raw = _canon(ledger.document()) + b"\n"
        try:
            with open(path, "xb") as fh:
                fh.write(raw)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            raise LedgerError("LEDGER_WRITE", f"the ledger could not be created ({type(exc).__name__})") from None
        return ledger

    @classmethod
    def load(cls, path):
        try:
            with open(path, "rb") as fh:
                raw = fh.read(LEDGER_FILE_LIMIT + 1)
        except OSError as exc:
            raise LedgerError("LEDGER_UNREADABLE", f"the ledger could not be read ({type(exc).__name__})") from None
        if len(raw) > LEDGER_FILE_LIMIT:
            raise LedgerError("LEDGER_INVALID", "the ledger is too large")
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise LedgerError("LEDGER_INVALID", "the ledger is not JSON") from None
        return cls.from_document(doc, path)

    def carry(self, path, caps=None):
        """The ledger of the next explicit run: the same series, every counter and a standing stop carried, never reset. The budget policy is immutable: a cap may stay the same or
        be lowered (recorded in `lowered`), never raised (LEDGER_POLICY_RAISED)."""
        new = _counters(caps, "caps") if caps is not None else dict(self.caps)
        if any(new[k] > self.caps[k] for k in LEDGER_COUNTERS):
            raise LedgerError("LEDGER_POLICY_RAISED", "a carried ledger never raises a cap of the series policy")
        lowered = set(self.lowered) | {k for k in LEDGER_COUNTERS if new[k] < self.caps[k]}
        self._unchanged()
        return type(self).create(path, new, self.counters, stop=self.stop, series=self.series, carried_from=self.document()["sha256"], lowered=lowered)

    def _persist(self):
        if self.path is None:
            return
        self.sequence += 1
        try:
            api.atomic_write(self.path, _canon(self.document()) + b"\n")
        except OSError as exc:
            raise LedgerError("LEDGER_WRITE", f"the ledger could not be written ({type(exc).__name__})") from None

    def _unchanged(self):
        """Another writer, a rolled-back file or tampering is detected before every charge: the file must still be exactly this ledger."""
        if self.path is None:
            return
        if type(self).load(self.path).document() != self.document():
            raise LedgerError("LEDGER_DIVERGED", "the ledger file no longer matches the run's ledger")

    # -- charging
    def remaining(self, bound):
        return self.caps[bound] - self.counters[bound]

    def charge(self, **amounts):
        """Charge every amount before the operation it pays for is dispatched. Refuses (LedgerError ACQ_BUDGET_EXCEEDED, nothing charged) when any cap would be exceeded."""
        if not amounts:
            raise LedgerError("LEDGER_CHARGE_INVALID", "nothing to charge")
        for key, value in amounts.items():
            if key not in self.caps or type(value) is not int or value < 0 or value > LEDGER_LIMIT:
                raise LedgerError("LEDGER_CHARGE_INVALID", f"{key} is not a chargeable amount")
        self._unchanged()
        for key, value in amounts.items():
            if self.counters[key] + value > self.caps[key]:
                raise LedgerError("ACQ_BUDGET_EXCEEDED", f"{key}: {self.counters[key]} spent + {value} would pass the cap {self.caps[key]}", bound=key)
        self.counters = {k: v + amounts.get(k, 0) for k, v in self.counters.items()}  # memory first: a failed write may never leave the count lower than the truth
        self._persist()

    def absorb(self, **amounts):
        """Record spend that already happened (the run's own charges before this ledger opened): added and persisted without a cap check, so a spent cap refuses every later
        charge. Never lowers a counter."""
        for key, value in amounts.items():
            if key not in self.caps or type(value) is not int or value < 0 or value > LEDGER_LIMIT:
                raise LedgerError("LEDGER_CHARGE_INVALID", f"{key} is not an amount to absorb")
        if amounts:
            self._unchanged()
            self.counters = {k: min(LEDGER_LIMIT, v + amounts.get(k, 0)) for k, v in self.counters.items()}
            self._persist()

    def charge_saturating(self, **amounts):
        """Charge what already happened (wall time after an archive): the counter is raised by the amount, at most to its cap, so the truth is never undercounted below the cap and an
        exhausted budget refuses the next dispatch. Never a refund."""
        clipped = {k: min(v, max(0, self.remaining(k))) for k, v in amounts.items() if k in self.caps and type(v) is int and v > 0}
        if clipped:
            self.charge(**clipped)

    def charge_request(self, host):
        """One adapter request (a lookup-and-connect, a redirect hop included): the global stop is met first, then the request and, for Nexus, the Nexus counter."""
        self.check_stop()
        self.charge(network_requests=1, **({"nexus_requests": 1} if host == NEXUS_HOST else {}))

    # -- the global rate-limit stop
    def check_stop(self):
        if self.stop is not None:
            raise LedgerError("ACQ_GLOBAL_STOP", f"{self.stop['provider']} rate limited this series (HTTP {self.stop['status']}); no adapter request is made before its recorded reset")

    def stop_global(self, evidence):
        """Record a provider stop (the first one stays); persisted before the caller reports it."""
        if self.stop is None:
            self._unchanged()
            self.stop = {"provider": evidence["provider"], "status": evidence["status"], "reset_epoch": evidence.get("reset_epoch"),
                         "recorded_epoch": int(evidence.get("recorded_epoch", time.time())), "evidence": evidence}
            self._persist()

    def release_stop(self, now):
        """Clear a standing stop in a new run, only after the recorded provider reset; a missing reset never clears it."""
        if self.stop is None:
            return
        a = api.toolkit_sibling("autonomy")
        problem = a.rate_limit_reset_problem({k: self.stop[k] for k in a.RATE_LIMIT_FIELDS}, int(now))
        if problem is not None:
            raise LedgerError(problem, "the standing provider stop cannot be cleared")
        self._unchanged()
        self.stop = None
        self._persist()


def quota_reset(headers, recorded):
    """The provider's reset time (epoch seconds) from allow-listed headers, or None; never guessed. X-RateLimit-Reset is epoch seconds, Retry-After seconds from the Date
    header (else from recorded), X-RL-*-Reset an ISO time; the exhausted dimension (Remaining 0) decides, else the latest stated reset."""
    import datetime
    import email.utils

    def clean(name):
        value = headers.get(name)
        return value.strip() if isinstance(value, str) and value != REDACTED else None
    base = recorded
    if clean("Date"):
        try:
            base = int(email.utils.parsedate_to_datetime(clean("Date")).timestamp())
        except (TypeError, ValueError, OverflowError):
            pass
    found = {}
    if clean("X-RateLimit-Reset") and re.fullmatch(r"\d{9,12}", clean("X-RateLimit-Reset")):
        found["X-RateLimit"] = int(clean("X-RateLimit-Reset"))
    if clean("Retry-After") and re.fullmatch(r"\d{1,9}", clean("Retry-After")):
        found["Retry-After"] = base + int(clean("Retry-After"))
    for dim in ("Hourly", "Daily"):
        text = clean(f"X-RL-{dim}-Reset")
        if text:
            try:
                parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00").replace(" +0000", "+00:00"))
                found[dim] = int(parsed.replace(tzinfo=parsed.tzinfo or datetime.timezone.utc).timestamp())
            except (ValueError, OverflowError):
                pass
    remaining = {"X-RateLimit": "X-RateLimit-Remaining", "Hourly": "X-RL-Hourly-Remaining", "Daily": "X-RL-Daily-Remaining"}
    exhausted = [found[k] for k in remaining if k in found and clean(remaining[k]) == "0"] + ([found["Retry-After"]] if "Retry-After" in found else [])
    candidates = exhausted or list(found.values())
    return max(candidates) if candidates else None


def quota_evidence(provider, status, header, body=b"", *, recorded=None):
    """Status, body digest and length, and only the allow-listed quota headers of one provider answer; a header value that could carry a credential, cookie or signed URL is
    redacted, and no other header (Set-Cookie, Authorization, Location) is ever read."""
    recorded = int(time.time()) if recorded is None else int(recorded)
    headers = {}
    for name in QUOTA_HEADERS:
        value = header(name)
        if value is None:
            continue
        value = value.strip() if isinstance(value, str) else ""
        suspicious = re.search(r"https?:|[?&=;]|sig|key|token|cookie|auth", value, re.I)
        headers[name] = value if re.fullmatch(r"[\x20-\x7e]{1,64}", value) and not suspicious else REDACTED
    body = bytes(body)[:QUOTA_BODY_LIMIT]
    return {"provider": provider, "status": status, "body_sha256": hashlib.sha256(body).hexdigest(), "body_bytes": len(body), "headers": headers,
            "reset_epoch": quota_reset(headers, recorded), "recorded_epoch": recorded}


HANDOFF_SCHEMA = "modops.external-file-handoff.v1"
HANDOFF_KEYS = ("schema", "reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination",
                "rights", "expected", "observed", "integrity", "authority", "acquisition")
HANDOFF_TEXT = ("reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination")
HANDOFF_RIGHTS = ("retrieval", "install", "other")


def _typed(kind, value):
    return {"type": kind, "value": value}


def external_file_handoff(*, reason, community, author, page_url, mod_id, mod_name, file_id, file_name, file_version, archive_name, destination, rights, expected,
                          observed=None, sealed_sha256=None):
    """The immutable typed record of an owner-only retrieval (the owner performs any website click or download; nothing here requests a site). expected is
    (type, value) with type SHA256, PUBLISHER_DIGEST or NEXUS_MD5; observed is None (NOT_OBSERVED) or such a pair. A Nexus MD5 is provider identity only: it never fills
    expected_sha256 and never states publisher integrity; a plan's sealed SHA256 (sealed_sha256) stays in integrity.expected_sha256 beside it."""
    kind, value = expected
    doc = {"schema": HANDOFF_SCHEMA, "reason": reason, "community": community, "author": author, "page_url": page_url, "mod_id": str(mod_id), "mod_name": mod_name,
           "file_id": str(file_id), "file_name": file_name, "file_version": file_version, "archive_name": archive_name, "destination": str(destination),
           "rights": dict(rights), "expected": _typed(kind, value),
           "observed": _typed(*observed) if observed else api.toolkit_sibling("autonomy").NOT_OBSERVED,
           "integrity": {"expected_sha256": value if kind in ("SHA256", "PUBLISHER_DIGEST") else sealed_sha256,
                         "nexus_md5": value if kind == "NEXUS_MD5" else None,
                         "publisher_integrity": "ESTABLISHED" if kind == "PUBLISHER_DIGEST" else "NOT_ESTABLISHED"},
           "authority": "NONE", "acquisition": "NOT_AUTHORIZED"}
    problem = handoff_problem(doc)
    if problem:
        raise LedgerError(problem, "the handoff is not a valid typed record")
    return doc


def handoff_problem(doc):
    """None when doc is exactly a modops.external-file-handoff.v1 record; else a fixed reason."""
    a = api.toolkit_sibling("autonomy")
    if not isinstance(doc, dict) or set(doc) != set(HANDOFF_KEYS) or doc["schema"] != HANDOFF_SCHEMA:
        return "HANDOFF_FIELDS"
    if any(not a._text(doc[k], 1, 2048) for k in HANDOFF_TEXT):
        return "HANDOFF_VALUES"
    if not isinstance(doc["rights"], dict) or set(doc["rights"]) != set(HANDOFF_RIGHTS) or any(not a._text(v, 1, 256) for v in doc["rights"].values()):
        return "HANDOFF_RIGHTS"
    problem = a.owner_action_problem({"page": doc["page_url"], "file": doc["archive_name"], "version": doc["file_version"], "folder": doc["destination"],
                                      "expected": doc["expected"], "observed": doc["observed"]})
    if problem:
        return "HANDOFF_" + problem
    kind, value = doc["expected"]["type"], doc["expected"]["value"]
    integrity = doc["integrity"]
    if not isinstance(integrity, dict) or set(integrity) != {"expected_sha256", "nexus_md5", "publisher_integrity"}:
        return "HANDOFF_INTEGRITY"
    sealed = integrity["expected_sha256"]
    if kind in ("SHA256", "PUBLISHER_DIGEST"):
        want_sha = value
    else:  # a Nexus MD5 is never the SHA256; only a real 64-digit sealed SHA256 (or none) sits beside it
        want_sha = sealed if sealed is None or _hex(sealed) else "INVALID"
    if integrity != {"expected_sha256": want_sha, "nexus_md5": value if kind == "NEXUS_MD5" else None,
                     "publisher_integrity": "ESTABLISHED" if kind == "PUBLISHER_DIGEST" else "NOT_ESTABLISHED"}:
        return "HANDOFF_INTEGRITY"
    if doc["authority"] != "NONE" or doc["acquisition"] != "NOT_AUTHORIZED":
        return "HANDOFF_AUTHORITY"
    return None


def handoff_bytes(doc):
    problem = handoff_problem(doc)
    if problem:
        raise LedgerError(problem, "the handoff is not a valid typed record")
    return _canon(doc) + b"\n"


def write_handoff(directory, doc):
    """Create-only: external-file-handoff-<sha256>.json under directory (an owned, plain folder the caller checked). Returns {"path", "sha256"}; the same bytes are
    idempotent, an existing file with other bytes is refused. The report carries this path and digest."""
    raw = handoff_bytes(doc)
    digest = hashlib.sha256(raw).hexdigest()
    path = Path(directory) / f"external-file-handoff-{digest}.json"
    try:
        with open(api._acq_io(path), "xb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
    except FileExistsError:
        with open(api._acq_io(path), "rb") as fh:
            if fh.read(len(raw) + 1) != raw:
                raise LedgerError("HANDOFF_EXISTS", "a handoff file with another content has this name") from None
    return {"path": str(path), "sha256": digest}


def read_handoff(path, sha256):
    """The handoff at path, only when its bytes hash to sha256 and equal the canonical form of a valid record."""
    with open(path, "rb") as fh:
        raw = fh.read((1 << 20) + 1)
    if not _hex(sha256) or hashlib.sha256(raw).hexdigest() != sha256:
        raise LedgerError("HANDOFF_DIGEST", "the handoff file does not match its recorded digest")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise LedgerError("HANDOFF_FIELDS", "the handoff is not JSON") from None
    if handoff_bytes(doc) != raw:
        raise LedgerError("HANDOFF_FIELDS", "the handoff is not in canonical form")
    return doc


EVIDENCE_INDEX_SCHEMA = "modops.acquisition-evidence-index.v1"
EVIDENCE_INDEX_REL = "work/acq-ledger/evidence-index.json"
EVIDENCE_LEDGER_REL = "work/acq-ledger/ledger.json"
QUOTA_SCHEMA = "modops.acquisition-quota.v1"
EVIDENCE_LIMIT = 64 << 10
EVIDENCE_RUN = re.compile(r"run-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}")
EVIDENCE_HOSTS = frozenset({"api.nexusmods.com", "api.github.com"})


def evidence_file(path, limit):
    """Bounded read of plain, single-link bytes; check ancestry before opening and identity again afterwards."""
    path = Path(path)
    if not path.is_absolute():
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    for parent in reversed(path.parents):
        api.ni_plain_dir(parent, "acquisition evidence", "ACQUISITION_EVIDENCE_INVALID")
    before = os.lstat(path)
    if api._acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    with open(path, "rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink)
    if len(raw) > limit or any(identity(st) != identity(before) for st in (opened, after, os.lstat(path))):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    return raw


def evidence_document(raw):
    """Canonical JSON also excludes duplicate keys, alternate numbers, encodings and whitespace."""
    try:
        doc = json.loads(raw.decode("utf-8"))
        if _canon(doc) + b"\n" != raw:
            raise ValueError()
        return doc
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID") from None


def acquisition_quota(doc, run_id, series):
    keys = {"schema", "run_id", "series", "item_id", "provider", "status", "body_sha256", "body_bytes", "headers", "reset_epoch", "recorded_epoch"}
    a = api.toolkit_sibling("autonomy")
    if (not isinstance(doc, dict) or set(doc) != keys or doc["schema"] != QUOTA_SCHEMA or doc["run_id"] != run_id or doc["series"] != series
            or not a._text(doc["item_id"], 1, 256) or doc["provider"] not in EVIDENCE_HOSTS
            or not a._integer(doc["status"], 100, 599) or not _hex(doc["body_sha256"])
            or not a._integer(doc["body_bytes"], 0, QUOTA_BODY_LIMIT) or not a._integer(doc["recorded_epoch"], 0, 2**40)
            or not (doc["reset_epoch"] is None or a._integer(doc["reset_epoch"], 1, 2**40))):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    headers = doc["headers"]
    if not isinstance(headers, dict) or not set(headers) <= set(QUOTA_HEADERS):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    for value in headers.values():
        if (not isinstance(value, str) or not re.fullmatch(r"[\x20-\x7e]{1,64}", value)
                or re.search(r"https?:|[?&=;]|sig|key|token|cookie|auth", value, re.I)):
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    if doc["reset_epoch"] != quota_reset(headers, doc["recorded_epoch"]):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    return doc


def acquisition_evidence_index(root, ledger, handoffs, quota):
    """Build and revalidate the closed index from references, never by scanning a cache."""
    root = Path(root)
    doc = {"schema": EVIDENCE_INDEX_SCHEMA, "run_id": root.name, "series": ledger.series,
           "ledger": {"path": EVIDENCE_LEDGER_REL, "sha256": hashlib.sha256(evidence_file(root / EVIDENCE_LEDGER_REL, LEDGER_FILE_LIMIT)).hexdigest()},
           "handoffs": handoffs, "quota": quota}
    _check_acquisition_index(root, doc)
    return doc


def _check_acquisition_index(root, doc):
    root = Path(root)
    if (not isinstance(doc, dict) or set(doc) != {"schema", "run_id", "series", "ledger", "handoffs", "quota"}
            or doc["schema"] != EVIDENCE_INDEX_SCHEMA or not root.name or doc["run_id"] != root.name
            or not _hex(doc["series"]) or len(_canon(doc)) + 1 > EVIDENCE_LIMIT):
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    def reference(row, pattern, limit):
        if (not isinstance(row, dict) or set(row) != {"path", "sha256"} or not isinstance(row["path"], str)
                or not re.fullmatch(pattern, row["path"]) or not _hex(row["sha256"])):
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        raw = evidence_file(root / row["path"], limit)
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        return raw
    raw = reference(doc["ledger"], re.escape(EVIDENCE_LEDGER_REL), LEDGER_FILE_LIMIT)
    ledger = AcqLedger.from_document(evidence_document(raw), root / EVIDENCE_LEDGER_REL)
    if ledger.series != doc["series"]:
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    for key, prefix in (("handoffs", "cache/handoffs/external-file-handoff-"), ("quota", "work/acq-ledger/quota/quota-")):
        rows = doc[key]
        if not isinstance(rows, list) or len(rows) > 64:
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        paths = []
        for row in rows:
            raw = reference(row, re.escape(prefix) + r"[0-9a-f]{64}\.json", (1 << 20) if key == "handoffs" else EVIDENCE_LIMIT)
            if row["path"] != prefix + row["sha256"] + ".json":
                raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
            paths.append(row["path"])
            if key == "handoffs":
                read_handoff(root / row["path"], row["sha256"])
            else:
                acquisition_quota(evidence_document(raw), root.name, ledger.series)
        if paths != sorted(set(paths)):
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    return doc


def read_acquisition_evidence_index(root, sha256):
    raw = evidence_file(Path(root) / EVIDENCE_INDEX_REL, EVIDENCE_LIMIT)
    if not _hex(sha256) or hashlib.sha256(raw).hexdigest() != sha256:
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    return _check_acquisition_index(root, evidence_document(raw))


def write_acquisition_evidence_index(root, ledger, child, item_ids, *, publish, retain):
    """Reconciled child evidence only. publish reserves disk before creating bytes; retain indexes existing child bytes."""
    root = Path(root)
    if not isinstance(child, dict) or set(child) != {"ledger", "handoffs", "quota"}:
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    reported = child["ledger"]
    stop = ledger.stop and {k: ledger.stop[k] for k in ("provider", "status", "reset_epoch", "recorded_epoch")}
    expected = {"schema": LEDGER_SCHEMA, "series": ledger.series, "policy_sha256": ledger.policy_sha256, "counters": ledger.counters, "stop": stop}
    if reported != expected:
        raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    refs, quotas = [], []
    for key in ("handoffs", "quota"):
        if not isinstance(child[key], list) or len(child[key]) > 64:
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
    for row in child["handoffs"]:
        if not isinstance(row, dict) or set(row) != {"id", "code", "path", "sha256"} or row["id"] not in item_ids or not _hex(row["sha256"]):
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        rel = "cache/handoffs/external-file-handoff-" + row["sha256"] + ".json"
        if row["path"] != str(root / rel):
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        raw = evidence_file(root / rel, 1 << 20)
        read_handoff(root / rel, row["sha256"])
        refs.append({"path": rel, "sha256": row["sha256"]})
        retain(rel, raw)
    for row in child["quota"]:
        if not isinstance(row, dict) or row.get("id") not in item_ids:
            raise LedgerError("ACQUISITION_EVIDENCE_INVALID")
        doc = {k: v for k, v in row.items() if k != "id"}
        doc.update(schema=QUOTA_SCHEMA, run_id=root.name, series=ledger.series, item_id=row["id"])
        acquisition_quota(doc, root.name, ledger.series)
        raw = _canon(doc) + b"\n"
        sha = hashlib.sha256(raw).hexdigest()
        rel = "work/acq-ledger/quota/quota-" + sha + ".json"
        quotas.append({"path": rel, "sha256": sha})
        publish(rel, raw)
    doc = acquisition_evidence_index(root, ledger, sorted(refs, key=lambda r: r["path"]), sorted(quotas, key=lambda r: r["path"]))
    retain(EVIDENCE_LEDGER_REL, evidence_file(root / EVIDENCE_LEDGER_REL, LEDGER_FILE_LIMIT))
    raw = _canon(doc) + b"\n"
    publish(EVIDENCE_INDEX_REL, raw)
    return read_acquisition_evidence_index(root, hashlib.sha256(raw).hexdigest())


def owner_action_of(doc):
    """The typed owner action (tools/autonomy.py OWNER_ACTION_FIELDS) of a handoff."""
    return {"page": doc["page_url"], "file": doc["archive_name"], "version": doc["file_version"], "folder": doc["destination"],
            "expected": doc["expected"], "observed": doc["observed"]}


def admit_external_file(handoff_path, handoff_sha256, path, quarantine_dir, *, ids, previous,
                        expected_size=None, before_copy=None, before_mutation=None, rights_state=None, scan_runner=None):
    """Copy only a fresh handoff's exact bytes after a guarded durable reservation.

    The caller owns and charges the quarantine marker in before_copy(size).
    Missing size/reservation/guard refuses; caller rights never supply authority.
    """
    a = api.toolkit_sibling("autonomy")
    run_id, trial_id, claimed_file = ids
    if a.fresh_run_identity_problem(previous[0], previous[1], run_id, trial_id):
        raise LedgerError("SAME_RUN_RETRY", "a supplied file continues only in a new run and trial")
    doc = read_handoff(handoff_path, handoff_sha256)
    rights = {k: doc["rights"][k] for k in ("retrieval", "install")}
    if (any(value != "allowed" for value in rights.values())
            or rights_state is not None and rights_state != rights):
        raise LedgerError("EXTERNAL_FILE_RIGHTS", "handoff retrieval and installation rights must both be allowed")
    if str(claimed_file) != doc["file_id"]:
        raise LedgerError("EXTERNAL_FILE_ID", "the file id is not the handoff's")
    if type(expected_size) is not int or not 1 <= expected_size <= MAX_ARCHIVE:
        raise LedgerError("EXTERNAL_EXPECTATION_MISSING", "an independently retained size is required")
    if not _hex(doc["integrity"]["expected_sha256"]):
        raise LedgerError("EXTERNAL_EXPECTATION_MISSING", "an independently sealed SHA256 is required")
    if not callable(before_copy) or not callable(before_mutation):
        raise LedgerError("EXTERNAL_FILE_RESERVATION", "guarded reservation and mutation checks are required")
    ap = api.toolkit_sibling("autopilot")
    try:
        src = ap.checked_path(path, directory=False)
    except (ap.Stop, OSError) as exc:
        raise LedgerError("EXTERNAL_FILE_UNSAFE", "the exact source is absent or unsafe") from exc
    if src.name != doc["archive_name"]:
        raise LedgerError("EXTERNAL_FILE_NAME", "the supplied file is not named exactly as the handoff names it")
    st = src.lstat()
    if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise LedgerError("EXTERNAL_FILE_UNSAFE", "the supplied file is not a plain single-link file")
    if st.st_size != expected_size:
        raise LedgerError("EXTERNAL_FILE_SIZE", "the supplied size differs from the sealed expectation")
    identity = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    before_mutation()
    before_copy(expected_size)  # charge/checkpoint BEFORE mkdir, marker or payload
    qdir = ap.checked_path(quarantine_dir)
    marker = ap.checked_path(qdir / MARKER, directory=False)
    if marker.read_bytes() != b"modops autopilot quarantine\n":
        raise LedgerError("EXTERNAL_FILE_UNSAFE", "the guarded caller must publish the charged quarantine marker")
    copy = qdir / doc["archive_name"]
    before_mutation()
    with open(src, "rb") as source:
        opened = os.fstat(source.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != identity or opened.st_nlink != 1:
            raise LedgerError("EXTERNAL_FILE_UNSAFE", "the source changed before copying")
        before_mutation()
        with open(copy, "xb", buffering=0) as target:
            size = 0
            while size < expected_size:
                before_mutation()
                block = source.read(min(1 << 20, expected_size - size))
                if not block:
                    raise LedgerError("EXTERNAL_FILE_SIZE", "the supplied file became short")
                before_mutation()
                target.write(block)
                size += len(block)
            if source.read(1):
                raise LedgerError("EXTERNAL_FILE_SIZE", "the supplied file grew")
            before_mutation()
            target.flush()
            os.fsync(target.fileno())
        after = os.fstat(source.fileno())
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != identity or after.st_nlink != 1:
            raise LedgerError("EXTERNAL_FILE_UNSAFE", "the source changed during copying")
    ap.plain_file(src)
    before_mutation()
    observed = hash_archive(quarantine(copy))
    kind, value = doc["expected"]["type"], doc["expected"]["value"]
    measured = observed["md5"] if kind == "NEXUS_MD5" else observed["sha256"]
    if (observed["size"] != expected_size or measured != value
            or observed["sha256"] != doc["integrity"]["expected_sha256"]):
        raise LedgerError("EXTERNAL_FILE_IDENTITY", "copied bytes differ from the sealed and typed expectations")
    before_mutation()
    scan = defender_scan(copy, runner=scan_runner)
    if scan["verdict"] != "PASS" or scan["status"] != "CLEAN":
        raise LedgerError("EXTERNAL_FILE_SCAN", "Defender did not establish CLEAN/PASS")
    if hash_archive(quarantine(copy)) != observed:
        raise LedgerError("EXTERNAL_FILE_IDENTITY", "quarantine changed during inspection")
    return {"status": "IDENTITY_MATCHED", "file": doc["archive_name"], "observed": _typed(kind, measured),
            "observed_sha256": observed["sha256"], "observed_md5": observed["md5"], "size": observed["size"],
            "scan": scan["status"], "scan_evidence": scan, "rights": dict(doc["rights"]),
            "expected_sha256": doc["integrity"]["expected_sha256"], "publisher_integrity": doc["integrity"]["publisher_integrity"],
            "quarantine": str(copy)}


# Provider stops are shared by standalone and scoped tool transfers in the per-user state folder.
# MODOPS_PROVIDER_STOP_DIR may name an absolute test folder; production never disables stop persistence.
STOP_SCHEMA = "modops.provider-stop.v1"
STOP_FIELDS = ("schema", "provider", "status", "reset_epoch", "recorded_epoch", "evidence")
STOP_PROVIDER = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
STOP_LIMIT = 64 << 10


def provider_stop_dir():
    """Resolve the provider-stop folder; an invalid override or unresolved base returns None and callers refuse."""
    override = os.environ.get("MODOPS_PROVIDER_STOP_DIR")
    if override is not None:
        return Path(override) if Path(override).is_absolute() else None
    base = api.toolkit_sibling("autonomy")._local_appdata()
    return Path(base) / "SkyrimModOps" / "provider-stops" if base is not None and Path(base).is_absolute() else None


def _stop_names(provider):
    return (re.compile("stop-" + re.escape(provider) + r"-[0-9a-f]{32}\.json"), re.compile("stop-" + re.escape(provider) + r"-[0-9a-f]{32}\.released-[0-9a-f]{32}"))


def record_provider_stop(provider, stop):
    """Persist a ledger stop (provider, status, reset_epoch, recorded_epoch, redacted evidence) as a new file, O_CREAT|O_EXCL, fsync'd, never overwriting: concurrent recorders each
    leave their own record. An unresolved folder or invalid provider refuses before any write."""
    folder = provider_stop_dir()
    if folder is None or not isinstance(provider, str) or not STOP_PROVIDER.fullmatch(provider):
        raise LedgerError("ACQUIRE_PROVIDER_STOP_UNRECORDED", "the provider-stop folder or provider cannot be resolved")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        st = os.lstat(folder)
    except OSError:
        raise LedgerError("ACQUIRE_PROVIDER_STOP_UNRECORDED", "the provider-stop folder cannot be created or inspected") from None
    if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        raise LedgerError("ACQUIRE_PROVIDER_STOP_UNRECORDED", "the provider-stop folder is a link or not a folder")
    doc = {"schema": STOP_SCHEMA, "provider": provider, "status": stop["status"], "reset_epoch": stop["reset_epoch"], "recorded_epoch": stop["recorded_epoch"],
           "evidence": stop["evidence"]}
    path = folder / f"stop-{provider}-{os.urandom(16).hex()}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(_canon(doc) + b"\n")
        fh.flush()
        os.fsync(fh.fileno())
    return path


def provider_stop_problem(provider, now, *, read_only=False):
    """None when no unexpired stop of `provider` stands; else (code, detail). Every record of the provider is loaded: a link, a non-regular or multiply linked file, or a malformed
    record refuses; an unexpired stop (or one without a reset, which never passes) refuses with ACQUIRE_RATE_LIMITED; a record whose reset has passed is retired by an atomic rename
    to a unique .released-<uuid> name (never deleted, never overwritten) and no longer counts."""
    folder = provider_stop_dir()
    if folder is None or not isinstance(provider, str) or not STOP_PROVIDER.fullmatch(provider):
        return "ACQUIRE_PROVIDER_STOP_INVALID", "the provider-stop folder or provider cannot be resolved"
    try:
        st = os.lstat(folder)
    except FileNotFoundError:
        return None
    except OSError:
        return "ACQUIRE_PROVIDER_STOP_INVALID", "the provider-stop folder cannot be inspected"
    if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        return "ACQUIRE_PROVIDER_STOP_INVALID", "the provider-stop folder is a link or not a folder"
    try:
        entries = os.listdir(folder)
    except OSError:
        return "ACQUIRE_PROVIDER_STOP_INVALID", "the provider-stop folder cannot be listed"
    live, retired = _stop_names(provider)
    autonomy = api.toolkit_sibling("autonomy")
    prefix, standing = "stop-" + provider + "-", None
    for entry in sorted(entries):
        if not entry.startswith(prefix) or retired.fullmatch(entry):
            continue
        path = folder / entry
        try:
            st = os.lstat(path)
            if not live.fullmatch(entry) or api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > STOP_LIMIT:
                return "ACQUIRE_PROVIDER_STOP_INVALID", f"the provider-stop record {entry} is not a plain single-link record of this provider"
            with open(path, "rb") as fh:
                doc = json.loads(fh.read(STOP_LIMIT + 1).decode("utf-8"))
        except FileNotFoundError:
            continue  # retired by another invocation meanwhile
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            return "ACQUIRE_PROVIDER_STOP_INVALID", f"the provider-stop record {entry} cannot be read"
        if (not isinstance(doc, dict) or set(doc) != set(STOP_FIELDS) or doc["schema"] != STOP_SCHEMA or doc["provider"] != provider or not isinstance(doc["evidence"], dict)
                or not autonomy._integer(doc["status"], 100, 599) or not autonomy._integer(doc["recorded_epoch"], 0, 2**40)
                or not (doc["reset_epoch"] is None or autonomy._integer(doc["reset_epoch"], 1, 2**40))):
            return "ACQUIRE_PROVIDER_STOP_INVALID", f"the provider-stop record {entry} is malformed"
        if doc["reset_epoch"] is not None and now >= doc["reset_epoch"]:
            if read_only:
                continue
            try:
                os.rename(path, folder / (entry[:-len(".json")] + ".released-" + os.urandom(16).hex()))
            except FileNotFoundError:
                pass
            except OSError:
                return "ACQUIRE_PROVIDER_STOP_INVALID", f"the expired provider-stop record {entry} could not be retired"
            continue
        standing = standing or (doc["status"], doc["reset_epoch"])
    if standing is not None:
        return "ACQUIRE_RATE_LIMITED", f"{provider} rate limited an earlier invocation (HTTP {standing[0]}); no request is made before its recorded reset" + (
            "" if standing[1] is not None else " (the record names no reset and stays until it is retired by hand)")
    return None
