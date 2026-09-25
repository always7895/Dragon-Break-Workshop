"""M00 acquisition package (preparation only; standalone stdlib, not a framework).

Source of requirements: docs/planning/modlist-migration-batch-01.md, section
"M00 input package - required before real per-MOD decisions" (existing
contract), plus completed discovery
.pi/autopilot-v2/modlist-optimization-v1/inventory-discovery-v3.json
(authoritativeCurrentInventoryEstablished=false, atomicSnapshot=false,
repository-metadata-only scope).

Actual current inventory: NOT_ESTABLISHED. current_installation=UNKNOWN.
Dependency/conflict counts unknown; KEEP/REPLACE/REMOVE remain conditional
proposals. This script fabricates no owner, consumer, snapshot, hash or
installed data; planning files are not evidence of a real export or backup.

Required authentic repo-provided exports (read-only; raw source order and
bytes retained; obtaining them from game/MO2 is a separate blocked lane; no
passwords, session tokens, auth files or whole user directories):

MINIMAL runtime-binding inputs (required before any M00/M01 binding):
  export_metadata           collection timestamp; provenance/collector; profile
                            id redacted for publication; storefront/game
                            edition, runtime, SKSE and tool versions; scope;
                            whether all files represent ONE snapshot.
  modlist_txt               raw modlist.txt; '+', '-', '*' exactly as encoded
                            by the known MO2 writer; foreign entries are not
                            ordinary disabled entries; comments/order
                            preserved; mod priority is not plugin load order.
  plugins_txt               raw plugins.txt; installed/enabled/light/full;
                            a missing file is unknown, not zero.
  loadorder_txt             raw loadorder.txt; load order is not a semantic
                            conflict-resolution proof.
  runtime_dll_inventory     text metadata: storefront/edition; observed
                            game build/version/hash metadata; exact SKSE
                            version plus matching-runtime evidence; per-DLL
                            filename/relative owner/version/fileID/SHA256
                            and support-evidence kind (source claim vs
                            package vs actual binary). Fields that are not
                            known stay UNKNOWN; no new schema is
                            prescribed; the executable itself is never
                            read, parsed or executed.
  same_snapshot_provenance  provenance/collection date/profile identity tying
                            every supplied export to the same snapshot.

SUBSEQUENT record/asset/UI/save-intent inputs (consumed after binding):
  mod_metadata              per MOD: stable source identity, version/file ID,
                            content hash, installed directory owner, enabled
                            state, plugins/assets/scripts/native DLLs,
                            declared direct dependencies and consumers.
  plugin_record_groups      per plugin: exact identity/hash, masters, ESL/ESM
                            flags, important record groups, localized flag
                            and corresponding strings.
  patch_generator_outputs   generator/version/settings/input hashes, parent
                            versions, output owner, original justification
                            and all consumers; detect (do not delete) orphan
                            patches, missing masters, stale derived outputs.
  conflict_export           BOTH plugin record chains AND loose/BSA asset
                            winners, with exact winning MOD and provenance;
                            neither graph substitutes for the other.
  hardware_target_evidence  CPU/GPU/VRAM/RAM, resolution, display mode,
                            performance target, source date (current target,
                            never generic or historical profiles).
  save_risk_evidence        new-game vs existing-save intent; relevant
                            scripted/persistent components; author migration
                            limits. No save file is required, none is read.

Provenance requirements (all exports):
  - Authentic, repo-provided; raw source order and bytes retained.
  - Missing/contradictory export, unknown owner, or stale cross-file mix:
    stop; no synthetic substitution.
  - A hash binds ONLY the bytes it was computed from; it proves neither
    cross-file atomicity nor authenticity or same-snapshot status.
  - Complete byte presence of every required label yields at most
    INPUT_BYTES_PRESENT_AUTHENTICITY_UNVERIFIED, never M00 acceptance.

Safety: no live collector, no game/MO2/profile discovery, no subprocess,
network, or mutation of any file. Default mode prints this checklist only.
The explicit opt-in staged check (--check-staged) accepts individual
repo-relative file paths with semantic labels (no directory recursion) and
refuses any path that is absolute, contains '.', '..' or drive components,
is or passes through a symlink/reparse point, is not an existing regular
file, is not nonempty, is not a clearly named text export, or escapes the
resolved repo root. Arbitrary external roots are refused. No auto-run, no
policy-changing switch.

SCOPE: SYNTAX-ONLY PREPARATION / NOT EXECUTION-QUALIFIED. The staged
path prechecks are not race-free confinement and not atomic-snapshot
proof. Any future use requires an authorized, stable, exclusively
controlled repo-held text staging plus focused execution and security
checks first. --check-staged does not override active ALL_FALSE restrictions;
discovery atomicSnapshot=false remains unchanged. No new locking or security
framework or policy switch is introduced by this pass; neither this
script nor the default checklist is run in this session.
"""

import hashlib
import os
import re
import stat
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_INVALID_ARGUMENTS = 2
EXIT_BLOCKED_INPUT = 3
CHUNK = 1024 * 1024

MINIMAL_LABELS = {
    "export_metadata": "timestamp, provenance/collector, redacted profile id, storefront/game/runtime/SKSE/tool versions, scope, one-snapshot flag",
    "modlist_txt": "raw MO2 modlist.txt; +/-/* encoding, comments, order preserved; mod priority is not plugin load order",
    "plugins_txt": "raw plugins.txt; installed/enabled/light/full; missing file is unknown, not zero",
    "loadorder_txt": "raw loadorder.txt; not a semantic conflict-resolution proof",
    "runtime_dll_inventory": "per-DLL exact identity/owner (text metadata; not permission to open executables)",
    "same_snapshot_provenance": "provenance/collection date/profile identity tying all exports to one snapshot",
}
SUBSEQUENT_LABELS = {
    "mod_metadata": "per MOD identity/version/file ID/content hash, directory owner, enabled state, plugins/assets/scripts/DLLs, declared deps and consumers",
    "plugin_record_groups": "per plugin identity/hash, masters, ESL/ESM flags, record groups, localized flag and strings",
    "patch_generator_outputs": "generator/version/settings/input hashes, parents, output owner, justification, all consumers",
    "conflict_export": "plugin record chains AND loose/BSA asset winners, exact winning MOD and provenance",
    "hardware_target_evidence": "CPU/GPU/VRAM/RAM, resolution, display mode, performance target, source date",
    "save_risk_evidence": "new-game vs existing-save intent, scripted/persistent components, author migration limits; no save read",
}
REQUIRED_LABELS = tuple(MINIMAL_LABELS)
KNOWN_LABELS = set(MINIMAL_LABELS) | set(SUBSEQUENT_LABELS)
# Staged acceptance is restricted to clearly named text exports; anything
# else (executables, saves, DLL, BSA, fonts or other binary bytes) is
# refused.
ALLOWED_TEXT_EXTENSIONS = (".txt", ".json", ".csv", ".tsv", ".log", ".md", ".yaml", ".yml")


def _repo_root():
    # Repo root is pinned to this script's parent-of-parent; no root switch.
    return Path(__file__).resolve().parent.parent


def _is_link_or_reparse(path):
    try:
        st = os.lstat(path)
    except OSError:
        return True  # fail closed: an unstat-able path is treated as suspect
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse and (getattr(st, "st_file_attributes", 0) & reparse):
        return True
    return False


def validate_staged_path(raw, root, root_resolved):
    """Return (path, None) or (None, error). No bytes are read here."""
    if not isinstance(raw, str) or not raw:
        return None, "empty path"
    if raw.startswith(("/", "\\")) or raw.startswith("//") or re.match(r"^[A-Za-z]:", raw):
        return None, "absolute path refused"
    if any(ord(c) < 0x20 or ord(c) == 0x7f for c in raw):
        return None, "NUL or control character in path refused"
    parts = [p for p in raw.replace("\\", "/").split("/") if p]
    if not parts:
        return None, "empty path"
    if any(p in (".", "..") for p in parts) or any(re.match(r"^[A-Za-z]:", p) for p in parts):
        return None, "forbidden path component"
    if any(":" in p for p in parts):
        return None, "path component containing ':' (ADS) refused"
    cur = root
    for part in parts:
        cur = cur / part
        if _is_link_or_reparse(cur):
            return None, "symlink/reparse point component: %s" % part
    if not cur.is_file():
        return None, "not an existing regular file"
    suffix = cur.suffix.lower()
    if suffix not in ALLOWED_TEXT_EXTENSIONS:
        return None, "not a clearly named text export (allowed: %s)" % ", ".join(ALLOWED_TEXT_EXTENSIONS)
    resolved = cur.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        return None, "path escapes repo root"
    return cur, None


def hash_file(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()


def print_checklist():
    print("M00 staged-export acquisition checklist (preparation only)")
    print("Actual current inventory: NOT_ESTABLISHED (discovery: authoritativeCurrentInventoryEstablished=false, atomicSnapshot=false)")
    print("current_installation=UNKNOWN; dependency/conflict counts unknown; KEEP/REPLACE/REMOVE conditional.")
    print("")
    print("MINIMAL runtime-binding inputs (required):")
    for label, desc in MINIMAL_LABELS.items():
        print("  %-24s %s" % (label, desc))
    print("")
    print("SUBSEQUENT record/asset/UI/save-intent inputs:")
    for label, desc in SUBSEQUENT_LABELS.items():
        print("  %-24s %s" % (label, desc))
    print("")
    print("Provenance: authentic repo-provided exports only; raw order/bytes retained;")
    print("missing/contradictory export, unknown owner, or stale cross-file mix => stop, no synthetic substitution.")
    print("Hashes bind bytes only: no cross-file atomicity or authenticity claim.")
    print("Staged opt-in (future authorized use): --check-staged label=repo/relative/file pairs.")
    print("STATUS: CHECKLIST_ONLY")


def run_staged(pairs):
    root = _repo_root()
    root_resolved = root.resolve()
    # Phase 1: validate ALL labels and ALL paths before any byte is read.
    resolved, problems, seen = [], [], set()
    for pair in pairs:
        if "=" not in pair:
            problems.append("invalid pair (need label=repo/relative/file): %r" % pair)
            continue
        label, raw = pair.split("=", 1)
        label = label.strip()
        if label not in KNOWN_LABELS:
            problems.append("unknown label: %r" % label)
            continue
        if label in seen:
            problems.append("duplicate label: %r" % label)
            continue
        seen.add(label)
        path, err = validate_staged_path(raw, root, root_resolved)
        if err:
            problems.append("%s: %s (%r)" % (label, err, raw))
            continue
        resolved.append((label, path, raw))
    if problems:
        for p in problems:
            print("REJECTED " + p)
        print("STATUS: INVALID_ARGUMENTS")
        return EXIT_INVALID_ARGUMENTS
    missing = [l for l in REQUIRED_LABELS if l not in seen]
    if missing:
        for l in missing:
            print("MISSING_REQUIRED_LABEL " + l)
        print("STATUS: BLOCKED_INPUT missing=%d" % len(missing))
        return EXIT_BLOCKED_INPUT
    # Phase 2: nonempty presence/size/hash only; no metadata or read error
    # is reported as successful presence.
    print("repo_root: " + root_resolved.as_posix())
    problems = []
    for label, path, raw in resolved:
        try:
            size, digest = hash_file(path)
        except OSError as exc:
            problems.append("%s: read error (%s)" % (label, exc.strerror or "I/O error"))
            continue
        if size == 0:
            problems.append("%s: empty file (nonempty required)" % label)
            continue
        print("PRESENT %s path=%s size=%d sha256=%s" % (label, raw, size, digest))
    if problems:
        for p in problems:
            print("BLOCKED " + p)
        print("STATUS: BLOCKED_INPUT problems=%d" % len(problems))
        return EXIT_BLOCKED_INPUT
    print("NOTE: hashes bind bytes only; no cross-file atomicity or authenticity claim.")
    print("STATUS: INPUT_BYTES_PRESENT_AUTHENTICITY_UNVERIFIED (not M00 acceptance)")
    return EXIT_OK


def main(argv):
    if not argv:
        print_checklist()
        return EXIT_OK
    if argv[0] == "--check-staged" and len(argv) > 1:
        return run_staged(argv[1:])
    print("REJECTED unknown or empty argument: %r" % (argv[0],))
    print("Default prints the checklist only; --check-staged is explicit opt-in.")
    print("STATUS: INVALID_ARGUMENTS")
    return EXIT_INVALID_ARGUMENTS


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
