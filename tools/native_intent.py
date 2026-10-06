"""Exact native generated-loose intent declarations; pure, no I/O, no authority.

The caller has already verified the native archive, the producing receipt and the
owner-reviewed catalogue. This helper only declares which verified generated
members an original loose mod also provides with different bytes, and which
original ids those declarations depend on. It never authorizes installation,
validates Havok, changes review scope or marks runtime acceptance.
"""
from __future__ import annotations

import math
import re

SCHEMA = "modops.native-generated-loose-intent.v1"
REVIEW_SCOPE = "separate-new-game-native-catalogue-and-loose-intent"
MAX_MEMBERS = 4096
MAX_BYTES = 1 << 30
MAX_SOURCE_ENTRIES = 2_000_000
MAX_PROVIDER_ROWS = 65536
MAX_REQUIRED_SOURCES = 64
TEXT_MEMBERS = frozenset({"meshes/animationdatasinglefile.txt", "meshes/animationsetdatasinglefile.txt"})
HEX64 = re.compile(r"[0-9a-f]{64}")


def fail(api, code, message):
    raise api.ModopsError("NATIVE_INTENT_" + code, message)


def clip(value):
    return value if len(value) <= 120 else value[:120] + "..."


def _id(api, value, where):
    api._pv_id(value, "native loose intent " + where)
    return value


def _text(api, value, where):  # a bounded plain version string, the same bound the receipts use for versions
    if not isinstance(value, str) or not value or len(value) > 512 or re.search(r"[\x00-\x1f\x7f]", value):
        fail(api, "INPUT", where + " is not a bounded plain version string")
    return value


def _sha(api, value, where):
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        fail(api, "DIGEST", where + " is not a lowercase 64-character SHA256")
    return value


def _size(api, value, where, cap=MAX_BYTES):
    if type(value) is not int or not 0 <= value <= cap:
        fail(api, "INVENTORY", where + " is not an integer byte count within the native package cap")
    return value


def _pair(api, value, where, cap=MAX_BYTES):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        fail(api, "INVENTORY", where + " is not a [bytes, sha256] pair")
    return _size(api, value[0], where + " bytes", cap), _sha(api, value[1], where + " sha256")


def _member(api, value, where):
    parts = api.ni_member(value, where)
    return parts, "/".join(parts)


def _deadline(api, value):
    if type(value) not in (int, float):
        fail(api, "DEADLINE", "the monotonic deadline is not a finite positive number")
    try:
        finite = math.isfinite(value) and value > 0
    except OverflowError:
        finite = False
    if not finite:
        fail(api, "DEADLINE", "the monotonic deadline is not a finite positive number")
    return value


def _generated(api, generated_inventory, exported_hkx, deadline):
    """The verified native output members and the exact registered exported-HKX selection over them."""
    if not generated_inventory or len(generated_inventory) > MAX_MEMBERS:
        fail(api, "LIMIT", "the verified native inventory is empty or has more than " + str(MAX_MEMBERS) + " members")
    generated, rows = {}, []
    for rel, pair in generated_inventory.items():
        api.tm_deadline_check(deadline)
        parts, exact = _member(api, rel, "generated native member")
        if exact != rel:
            fail(api, "PATH", "generated native member " + clip(rel) + " is not a canonical forward-slash path")
        generated[exact] = _pair(api, pair, "generated native member " + clip(exact))
        rows.append((exact, parts))
    if sum(pair[0] for pair in generated.values()) > MAX_BYTES:
        fail(api, "LIMIT", "the verified native output exceeds the " + str(MAX_BYTES) + " byte native package cap")
    # One Windows name for two generated members, or a generated member that is both a file and a folder.
    api.ni_layout([(parts, False) for _, parts in rows], "generated native output")
    by_key, ancestors, tops = {}, {}, set()
    for exact, parts in rows:
        key = api.ni_key(parts)
        if key in by_key:
            fail(api, "ALIAS", "generated native members " + clip(by_key[key]) + " and " + clip(exact) + " are one name on Windows")
        by_key[key] = exact
        tops.add(api.ni_key(parts[:1]))
        for i in range(1, len(parts)):
            ancestors.setdefault(api.ni_key(parts[:i]), exact)
    if not isinstance(exported_hkx, (list, tuple)) or not exported_hkx or len(exported_hkx) > MAX_MEMBERS:
        fail(api, "EXPORT", "the registered exported HKX list is empty, not a list, or larger than " + str(MAX_MEMBERS))
    exported, exported_exact = set(), set()
    for rel in exported_hkx:
        api.tm_deadline_check(deadline)
        parts, exact = _member(api, rel, "registered exported HKX member")
        if exact != rel:
            fail(api, "PATH", "registered exported HKX member " + clip(rel) + " is not a canonical forward-slash path")
        if len(parts) < 2 or parts[0].lower() != "meshes" or not parts[-1].lower().endswith(".hkx"):
            fail(api, "EXPORT", "registered native member " + clip(exact) + " is not a meshes/ HKX output member")
        key = api.ni_key(parts)
        if key in exported:
            fail(api, "EXPORT", "registered exported HKX member " + clip(exact) + " is listed more than once")
        exported.add(key)
        exported_exact.add(exact)
        if exact not in generated:
            fail(api, "MEMBERSHIP", "registered exported HKX member " + clip(exact) + " is not in the verified native inventory")
    for exact in generated:
        if exact not in exported_exact and exact not in TEXT_MEMBERS:
            fail(api, "OUTPUT_SCOPE", "generated native member " + clip(exact) + " is neither a registered exported HKX member "
                    "nor one of the two known native text members")
    return generated, rows, by_key, ancestors, tops


def _mods(api, mods, deadline):
    """The producing profile's installed mods, with their inventories and folder lists normalized once."""
    by_id, folders, traversed = {}, {}, 0
    for mid, mod in mods.items():
        api.tm_deadline_check(deadline)
        _id(api, mid, "installed mod id")
        if not isinstance(mod, dict) or mod.get("id") != mid:
            fail(api, "INPUT", "installed mod " + mid + " is not a dictionary bound to its own id")
        for field in ("folder", "inventory", "dirs"):
            if field not in mod:
                fail(api, "INPUT", "installed mod " + mid + " lacks its " + field + " field")
        if not isinstance(mod["inventory"], dict) or not isinstance(mod["dirs"], (list, tuple, set, frozenset)):
            fail(api, "INPUT", "installed mod " + mid + " has a malformed inventory or dirs collection")
        parts, folder = _member(api, mod["folder"], "installed mod folder")
        if len(parts) != 1:
            fail(api, "PATH", "mod folder " + clip(folder) + " is not one Data-folder child name")
        key = api.ni_key(parts)
        if key in folders:
            fail(api, "ALIAS", "mods " + folders[key] + " and " + mid + " have one mod folder name on Windows")
        folders[key] = mid
        traversed += len(mod["inventory"]) + len(mod["dirs"])
        if traversed > MAX_SOURCE_ENTRIES:
            fail(api, "LIMIT", "source entry bound exceeded before normalized-row allocation")
        rows = []
        for rel, pair in mod["inventory"].items():
            api.tm_deadline_check(deadline)
            member, exact = _member(api, rel, "installed mod " + mid + " member")
            if exact != rel:
                fail(api, "PATH", "mod " + mid + " member " + clip(rel) + " is not a canonical forward-slash path")
            # Unrelated BSA/texture files may exceed the native package cap;
            # they get no permission. Actual overlapping members are capped below.
            rows.append((exact, member, api.ni_key(member)) + _pair(api, pair, "mod " + mid + " member " + clip(exact), (1 << 63) - 1))
        dirs = []
        for rel in mod["dirs"]:
            api.tm_deadline_check(deadline)
            member, exact = _member(api, rel, "installed mod " + mid + " directory")
            if exact != rel:
                fail(api, "PATH", "source directory is not canonical")
            dirs.append((exact, member, api.ni_key(member)))
        by_id[mid] = {"id": mid, "rows": rows, "dirs": dirs}
    if len({mid.casefold() for mid in mods}) != len(mods):
        fail(api, "ALIAS", "the installed mod set has two ids that differ only by case")
    return by_id, folders


def _sources(api, receipt_mods, candidates, deadline):
    for mid, row in receipt_mods.items():
        api.tm_deadline_check(deadline)
        _id(api, mid, "receipt mod id")
        if not isinstance(row, dict) or row.get("id") != mid or not isinstance(row.get("archive"), dict) or "version" not in row:
            fail(api, "INPUT", "receipt mod " + mid + " lacks its id, version or archive binding")
        _text(api, row["version"], "receipt mod " + mid + " version")
        _sha(api, row["archive"].get("sha256"), "receipt mod " + mid + " archive sha256")
    for cid, cand in candidates.items():
        api.tm_deadline_check(deadline)
        _id(api, cid, "catalogue candidate id")
        if (not isinstance(cand, dict) or not isinstance(cand.get("source"), dict) or not isinstance(cand.get("rights"), dict)
                or "version" not in cand or "modify" not in cand["rights"] or "evidence" not in cand["rights"]):
            fail(api, "INPUT", "catalogue candidate " + cid + " lacks its version, source archive or modification rights")
        _text(api, cand["version"], "catalogue candidate " + cid + " version")
        _sha(api, cand["source"].get("sha256"), "catalogue candidate " + cid + " source sha256")
    if len({cid.casefold() for cid in candidates}) != len(candidates):
        fail(api, "ALIAS", "the reviewed catalogue has two candidate ids that differ only by case")


def _priority(api, mods, by_id, folders, priority, deadline):
    if not isinstance(priority, (list, tuple)):
        fail(api, "PRIORITY", "the producing-profile priority order is not a list of mod folders")
    ordered, seen = [], set()
    for folder in priority:
        api.tm_deadline_check(deadline)
        parts, name = _member(api, folder, "producing-profile priority entry")
        if len(parts) != 1:
            fail(api, "PRIORITY", "priority entry " + clip(name) + " is not one mod folder name")
        key = api.ni_key(parts)
        if key in seen:
            fail(api, "PRIORITY", "the priority order lists " + clip(name) + " twice or under a Windows alias")
        seen.add(key)
        if key not in folders:
            fail(api, "PRIORITY", "the priority order names " + clip(name) + ", which is not an installed mod")
        ordered.append(by_id[folders[key]])
    if len(ordered) != len(mods):
        fail(api, "PRIORITY", "the priority order does not cover exactly the current installed mod folder set")
    return ordered


def _providers(api, ordered, by_key, ancestors, tops, deadline):
    """Every original provider of each generated member, in source priority order, with path-alias and
    file/folder clashes involving the generated paths refused."""
    traversed, found, providers = 0, 0, {}
    for mod in ordered:
        api.tm_deadline_check(deadline)
        for exact, parts, key, size, sha in mod["rows"]:
            api.tm_deadline_check(deadline)
            if exact == "meta.ini":  # MO2 keeps the root meta.ini out of the virtual Data folder, as the ordinary audit does
                continue
            traversed += 1
            if traversed > MAX_SOURCE_ENTRIES:
                fail(api, "LIMIT", "the producing profile exceeds " + str(MAX_SOURCE_ENTRIES) + " traversed source entries")
            if key in by_key:
                _size(api, size, "overlapping source member bytes")
                if exact != by_key[key]:
                    fail(api, "ALIAS", "mod " + mod["id"] + " provides " + clip(exact) + ", which aliases the generated member "
                            + clip(by_key[key]) + " under one Windows name")
                providers.setdefault(key, []).append((mod["id"], size, sha))
                found += 1
                if found > MAX_PROVIDER_ROWS:
                    fail(api, "LIMIT", "the producing profile provides more than " + str(MAX_PROVIDER_ROWS)
                            + " rows over the generated members")
                continue
            if key in ancestors:
                fail(api, "CLASH", "mod " + mod["id"] + " has a file at " + clip(exact) + ", which the generated member "
                        + clip(ancestors[key]) + " needs as a folder")
            if len(parts) > 1 and api.ni_key(parts[:1]) in tops:
                for i in range(len(parts) - 1, 0, -1):
                    parent = api.ni_key(parts[:i])
                    if parent in by_key:
                        fail(api, "CLASH", "mod " + mod["id"] + " has a file under " + clip(exact) + ", which the generated "
                                "member " + clip(by_key[parent]) + " would have to be a folder for")
        for exact, parts, key in mod["dirs"]:
            api.tm_deadline_check(deadline)
            traversed += 1
            if traversed > MAX_SOURCE_ENTRIES:
                fail(api, "LIMIT", "the producing profile exceeds " + str(MAX_SOURCE_ENTRIES) + " traversed source entries")
            if key in by_key:
                fail(api, "CLASH", "the generated member " + clip(by_key[key]) + " is a file while mod " + mod["id"]
                        + " has a folder there")
            if len(parts) > 1 and api.ni_key(parts[:1]) in tops:
                for i in range(len(parts) - 1, 0, -1):
                    parent = api.ni_key(parts[:i])
                    if parent in by_key:
                        fail(api, "CLASH", "mod " + mod["id"] + " has a folder under " + clip(exact) + ", which the generated "
                                "member " + clip(by_key[parent]) + " would have to be a folder for")
    return providers


def _source_rights(api, mid, receipt_mods, candidates, checked):
    """An overlapping original provider keeps its own reviewed version, archive and modification rights; the
    generated review grants no source permission."""
    if mid in checked:
        return
    checked.add(mid)
    cand, receipt = candidates.get(mid), receipt_mods.get(mid)
    if cand is None or receipt is None:
        fail(api, "DEPENDENCY", "the overlapping original provider " + mid + " has no reviewed catalogue candidate or "
                "producing receipt entry")
    if receipt["version"] != cand["version"] or receipt["archive"]["sha256"] != cand["source"]["sha256"]:
        fail(api, "SOURCE", "the producing receipt version or archive of " + mid + " differs from the reviewed catalogue candidate")
    rights = cand["rights"]
    if rights["modify"] != "allowed":
        fail(api, "RIGHTS", "the original provider " + mid + " does not allow modification; generated review grants no "
                "source permission")
    if not isinstance(rights["evidence"], list) or not rights["evidence"]:
        fail(api, "RIGHTS", "the modification rights of the original provider " + mid + " carry no evidence")
    api._pv_evidence(rights["evidence"], "native loose intent evidence of " + mid, True)


def build(api, generated_id, generated_inventory, exported_hkx, mods, receipt_mods, candidates, priority, deadline):
    """Declare the exact native generated/loose overlaps and the original ids they depend on.

    Every argument is already audited caller data; nothing here is read, executed or written, and no caller
    dictionary or list is mutated. Refusals are NATIVE_INTENT_* ModopsError values, except where an upstream
    api validator refuses first.
    """
    _deadline(api, deadline)
    generated_id = _id(api, generated_id, "generated candidate id")
    for label, value in (("generated inventory", generated_inventory), ("installed mod", mods), ("receipt mod", receipt_mods),
                         ("catalogue candidate", candidates)):
        if not isinstance(value, dict):
            fail(api, "INPUT", "the " + label + " collection is not a dictionary")
    if generated_id in mods or generated_id in candidates:
        fail(api, "IDENTITY", "the generated candidate id collides with an original source or catalogue id")
    if (not mods or len(mods) > 5000 or len(candidates) > 5000 or set(mods) != set(receipt_mods)
            or not set(mods) <= set(candidates)):
        fail(api, "SOURCE", "source collections are empty, unbounded or have inconsistent installed ids")
    _sources(api, receipt_mods, {mid: candidates[mid] for mid in mods}, deadline)
    generated, rows, by_key, ancestors, tops = _generated(api, generated_inventory, exported_hkx, deadline)
    by_id, folders = _mods(api, mods, deadline)
    ordered = _priority(api, mods, by_id, folders, priority, deadline)
    providers = _providers(api, ordered, by_key, ancestors, tops, deadline)

    api.tm_deadline_check(deadline)
    entries, required, checked, declared_rows = [], {}, set(), 0
    for exact, parts in sorted(rows):
        api.tm_deadline_check(deadline)
        base = providers.get(api.ni_key(parts))
        if not base:
            continue
        for mid, _, _ in base:
            api.tm_deadline_check(deadline)
            _source_rights(api, mid, receipt_mods, candidates, checked)
            required[mid] = True
            if len(required) > MAX_REQUIRED_SOURCES:
                fail(api, "LIMIT", "overlapping source dependency bound exceeded")
        if len({mid for mid, _, _ in base}) != len(base):
            fail(api, "DUPLICATE", "one mod is listed twice as a provider of the generated member " + clip(exact))
        size, sha = generated[exact]
        if len({(size, sha)} | {(row_size, row_sha) for _, row_size, row_sha in base}) < 2:
            continue  # identical bytes or a new path have nothing to waive; the ordinary audit keeps reporting those
        declared_rows += 1 + len(base)
        if declared_rows > MAX_PROVIDER_ROWS:
            fail(api, "LIMIT", "the declared native loose intent exceeds " + str(MAX_PROVIDER_ROWS) + " provider rows")
        entries.append({"path": exact, "winner": generated_id,
                        "providers": [{"mod": generated_id, "bytes": size, "sha256": sha}]
                                    + [{"mod": mid, "bytes": row_size, "sha256": row_sha} for mid, row_size, row_sha in base]})
    return {"entries": entries, "required_sources": sorted(required)}
