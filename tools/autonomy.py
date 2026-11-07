"""Disabled-by-default autonomy foundations. No network or consent writer.

Only ExclusionLedger and the build-stamp entry point write files; neither writes
consent. Bindings are procedural records, not authentication. The ledger checksum
detects corruption, not authorship.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

POLICY_PATH = "config/autonomy-policy.json"
AMENDMENT_PATH = "docs/AUTONOMY-AMENDMENT.md"
POLICY_SCHEMA = "modops.autonomy-policy.v3"
# owner_supplied (owner decision 2026-10-18): an archive the user placed in the downloads folder, identified by its SHA256 only
ACQUISITION_ROUTES = ("github_digest", "nexus_present", "nexus_premium", "owner_supplied")
BUILD_SCHEMA = "modops.autonomy-build.v1"
BUILD_PATH = "config/autonomy-build.json"
CONSENT_SCHEMA = "modops.autonomy-consent.v1"
# AUTO-S0 repair (review S0-1 D4): a grant is bound to the amendment section it was given under and to a consent revision. The launcher consent page and the delegated
# route write both fields; status() honours a grant only while its amendment_sha256 is the committed, bound section's digest and its revision is this one. A grant
# without the fields (every grant before the r2 amendment) or with other values is CONSENT_AMENDMENT_CHANGED or CONSENT_REVISION_CHANGED and is given again. Raising
# the revision invalidates every grant without touching a statement (a changed tool manifest or rights scope).
CONSENT_REVISION = 3
CONSENT_ROW_FIELDS = ("granted", "statement_sha256", "at")
CONSENT_BINDING_FIELDS = ("amendment_sha256", "revision")
LEDGER_SCHEMA = "modops.autonomy-exclusions.v1"
# The five paths of the 2026-10-08 amendment. The launcher's consent page and status aggregate know exactly these.
LEGACY_CODE_PATHS = ("autopilot", "automated_review", "network_capture", "observed_launch", "localization_admission")
# AUTO-S0 (owner decision 2026-10-24, tenth; amendment section "Two layers and per-capability enablement"): one separately gated code path per new capability.
# All are false in the committed policy and each has its own consent statement (CAPABILITY_CONSENT_STATEMENTS); no slice enables one without a later reviewed commit.
CAPABILITY_PATHS = ("fixed_baseline", "source_adapters", "hardware_selection", "selected_tools", "automated_acquisition", "install_categorize_sort",
                    "conflict_analysis", "patch_generation", "native_tools", "integrated_localization", "integrated_runtime_qa", "local_promotion",
                    "minimized_launcher")
CODE_CONSENTS = {"autopilot": "autopilot", "automated_review": "autopilot",
                 "network_capture": "network_capture", "observed_launch": "observed_launch",
                 "localization_admission": "localization_admission",
                 **{name: name for name in CAPABILITY_PATHS}}
# gfx (G4a, r5 6.2 (1)): a Scaleform library is code like swf; a code change that only refuses more, whatever the owner decides on the font route.
CODE_EXTENSIONS = frozenset("dll exe com cmd bat ps1 vbs js py jar msi scr pex psc swf gfx 7z zip rar".split())
CAP_RANGES = {"attempts": (1, 50), "exclusions": (1, 500), "stage_wall_seconds": (60, 86400),
              "download_bytes": (1, 2**40), "disk_bytes": (1, 2**42), "nexus_requests": (1, 2000),
              "network_requests": (1, 20000), "network_bytes": (1, 2**40)}
# S3a: the optional policy key system_one holds the gates of the System-One questions (tools/system_one.py reads them).
# G4a (r5 3.2, 3.3): the approved amendment-section digests, pinned in code. Set by the G4a enable (2026-10-20) to the digest of the section
# that holds the personal-use clause; were it empty, personal_use_admitted would never be true and the whole localization feature would be inert.
PERSONAL_USE_AMENDMENT_SHA256 = frozenset({"cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e", "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935",
                                           "0f33895c7a2844196d75c684d881273203aaa2557a7506498b41001ac26f2ee7", "aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"})   # G4a, G4FA, OWNER-DECISION-14 and OWNER-DECISION-24 (2026-11-03)
FONT_SELECTION_SCHEMA = "modops.font-selection.v1"
GATE_KEY = r"[a-z][a-z0-9_]{0,39}"
GATE_KINDS = ("defect", "positive")
GATE_FIELDS = ("kind", "decision_threshold", "min_precision", "min_recall", "max_false_negative_rate", "min_frames_per_class")
MAX_GATES = 32
# Consent statements (S0 approved 2026-10-08). Text changes invalidate older recorded consents. Two statements changed on 2026-10-18 (review b-1, B1-1): autopilot now
# discloses the owner-supplied route (D4) and observed_launch the owner-away wait (D5), so a grant recorded under the earlier text reads CONSENT_STATEMENT_CHANGED.
# On 2026-10-18 (owner decision) observed_launch no longer waits for the owner to be away, so a grant recorded under the D5 text reads CONSENT_STATEMENT_CHANGED.
CONSENT_STATEMENTS = {
    # Exact literal: autonomy-s1b-20261007/PLAN-R3.md (supersedes R2).
    "autopilot": "I allow Skyrim-ModOps to run the automatic pipeline (automated-policy candidate review, planning, acquisition, installation and audit) into a new disposable trial profile only, without asking me at each step. Acquisition uses only GitHub files whose bytes match their published SHA256 digest, Nexus files that are already downloaded or that my Premium account can download through its API key, or archives that I put into its downloads folder myself from any mod site; Nexus files are quarantined, matched to the planned mod and file by Nexus (an identity check, not a cryptographic integrity proof) and hashed before use; an archive I supplied myself is quarantined and identified only by its SHA256 (with the source named in its MO2 .meta file when there is one), which proves neither who published it nor that it is genuine, and it counts as downloaded by me for my personal use. It may also install, in a later fresh trial, a patch or generator package that it produced itself on this machine from my installed mods; such a package is identified only by its SHA256 and by the receipt of the run that made it, claims no publisher, and never leaves this machine. Automated review never claims human review or measured quality. It never changes my formal profile or saves, never promotes, merges or releases, and never enters credentials.",
    "network_capture": "I allow Skyrim-ModOps to fetch public author pages and API facts (GitHub, Nexus) for candidate discovery and rights checks within the configured request and byte caps, without asking me at each fetch. It never signs in, solves challenges or buys anything.",
    "observed_launch": "I allow Skyrim-ModOps to launch Skyrim through Mod Organizer 2 for automated code-signal checks, without asking me at each launch, only on a disposable trial profile that its automatic pipeline created and only in the separate MO2 instance I marked for it, never in my own MO2 instance or on my formal profile. It re-hashes my formal saves before and after each launch and never changes them. It starts the launch right after the install and audit, plus, when a font-library file is in use, one short local step that admits the machine translations built earlier under my localization consent, and does not wait for me to stop using the keyboard or mouse. It does not start a launch while I am using Skyrim or MO2, while my session is locked or while Steam is not running; in those cases it ends that run as deferred instead, does not reuse the install, and never starts Steam. Once the game has started it runs in front of my desktop for about two minutes and takes no screenshots; keyboard or mouse input during those minutes ends an otherwise clean run as deferred; any Steam process started during the launch is closed with the game. Before each launch it copies the marked instance's own MO2 files that MO2 or the game may change (such as ModOrganizer.ini and logs); afterwards, only when the launch ended cleanly, it restores them and deletes new files in overwrite, logs, webcache and crash dumps, keeping bounded copies of new logs and crash dumps as evidence. After a crash, a regression, a protection failure, malformed evidence or an unknown outcome it restores and deletes nothing, keeps the evidence, and the marked instance stays blocked until I run the restore. It does not restore the launched trial profile, which keeps its new saves and settings; MO2 and the game rewrite its lists and INI files at each launch. Saves of disposable trial profiles in the marked instance are not covered by my formal-save baseline (exemption rule v1, SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6). Each launch also lets SKSE and its plugins write files, such as their logs and data, in my My Games SKSE folder, which it does not check for changes or restore; after each launch attempt it keeps bounded copies of the files written at that folder's top level since the attempt began, even by a game I started myself, as evidence. Apart from the SKSE staging described below, it does not restore files outside the marked instance: if the launch changed my Skyrim INI files in My Games, Mod Organizer registry settings or MO2's application data, it stops and leaves them to me. If the restore fails or is interrupted, including when I confirm closing the launcher while it owns a launch (which kills MO2 and Skyrim; closing a restored or unknown-ownership session neither kills nor adopts it) or the PC shuts down or crashes, the marked instance stays blocked until I run the restore. If only the launcher is killed, the launch may continue in the background, and the restore refuses until it has ended. MO2, Steam and the game may use the network outside the toolkit's network budget. When a scenario run needs the Skyrim Script Extender, it may write the SKSE files its receipt owns into absent places of my Skyrim game folder immediately before the launch and remove them right after the game exits, checking that the whole folder equals an inventory taken before the first write; if the removal is deferred because I am active, or fails, those files stay in the game folder and the launcher warns me until a receipt-bound rollback completes. It reports code signals only, never a PASS.",
    # G4a (r5 3.5, owner decision 2026-10-19): machine translations made only by the local loopback model, for the owner's personal use. A grant under the earlier text reads CONSENT_STATEMENT_CHANGED.
    # G4FA (DESIGN-G4FA r5 3.1): the statement also discloses the font-library SWF files a policy font row lists by exact SHA256 (one with a pinned, unanalysed ActionScript stub); a G4a-era grant reads CONSENT_STATEMENT_CHANGED.
    "localization_admission": "I allow Skyrim-ModOps to add machine translations made only by the local loopback model into the disposable trial profile, for my own personal non-commercial use, without the permission of the mod authors. They are never shared, committed or exported, are labelled QUALITY_UNVERIFIED, and are not linguistically reviewed. It may also install, in that profile only, the font-library SWF files that my policy lists by their exact SHA256, including one file whose pinned ActionScript font stub is not analysed. I also allow it to admit, into the disposable trial profile of a later launch it starts in the marked instance, the machine-translated interface tables that a non-launch run of the same installation built, through one short local step before that launch; nothing else is carried over.",
}
# AUTO-S0 (2026-10-24): one consent statement per new capability path. They stay out of CONSENT_STATEMENTS on purpose: the launcher's consent page and its status reader
# (AutonomyConsent.Statements) demand exactly the four statements above, so the new ones are a separate list that status() reports by digest under capability_consent_sha256.
# Nothing writes a consent for them yet: until a later reviewed commit teaches the consent page and the delegated route these names, every new path reads CONSENT_ABSENT
# and is not honoured, even if its policy value were true. A changed text makes an earlier recorded grant read CONSENT_STATEMENT_CHANGED.
CAPABILITY_CONSENT_STATEMENTS = {
    "fixed_baseline": "I allow Skyrim-ModOps to provision, inside its own toolkit folder only, the closed fixed baseline of tools that hardware capture, source discovery and plan calculation need, each by exact version and SHA256 and bounded by its manifest, without asking me at each tool. It provisions no tool that only a possible mod would need, and it never signs in, solves challenges or buys anything.",
    "source_adapters": "I allow Skyrim-ModOps to run separately reviewed candidate and source adapters that read public mod pages and API facts from any community for discovery, ranking and rights intake, within the shared request and byte budget, without asking me at each fetch. Pages and archives are untrusted input and never change what the toolkit may do. It never signs in, solves challenges or scrapes around access controls.",
    "hardware_selection": "I allow Skyrim-ModOps to rank eligible candidates against my detected hardware and the deterministic default performance objective derived from my primary display, and to record the result as an unsealed selection, without asking me to confirm the objective. Unknown compatibility, rights or resource cost excludes a candidate.",
    "selected_tools": "I allow Skyrim-ModOps to provision, only after candidates are selected, the platform and mod-conditioned tools that the selected candidates require, each admitted, licensed, versioned, hashed and bounded by its manifest, inside its own dedicated MO2 instance and toolkit folder, and to seal the plan only when every tool hash is bound. It never touches my own MO2 instance.",
    "automated_acquisition": "I allow Skyrim-ModOps to fetch archive bytes through separately reviewed public HTTPS, GitHub digest or my Nexus Premium API routes into a hash-bound quarantine, within one shared finite request, byte, disk, time and attempt budget that carries across runs, without asking me at each download. It never automates the Nexus free-account download click, sign-in or challenge pages; for those it shows me the exact page and file and waits for me.",
    "install_categorize_sort": "I allow Skyrim-ModOps to install the planned archives, and a patch or generator package it produced itself on this machine in an earlier run (identified only by its SHA256 and that run's receipt), into new toolkit-owned mod folders and new disposable profiles of its dedicated MO2 instance, to categorize them and sort the plugin order, and to bind that order to the sealed plan, with a snapshot and a rollback receipt for each write. It never adopts an existing mod or profile and never writes to my own MO2 instance, my formal profile or my saves.",
    "conflict_analysis": "I allow Skyrim-ModOps to analyse conflicts between loose files, archives, plugin records, scripts and patches of its disposable profiles without writing to them, and to make capped pre-runtime exclusions followed by a fresh plan, only for a deterministic finding that points to exactly one hash-bound mod. A crash is never used to pick a mod to exclude.",
    "patch_generation": "I allow Skyrim-ModOps to generate patches for understood conflicts with pinned tools into a new managed patch mod of its dedicated MO2 instance, only where retained rights evidence covers the exact release and files of every third-party input, and then to reinstall and re-audit in a fresh trial. Unknown or restricted rights block the output. A patch may read or name the official base-game and Creation Club master plugins of my own installation as masters; it stays on this machine and is never exported.",
    "native_tools": "I allow Skyrim-ModOps to run the pinned, admitted native Skyrim tools that the sealed plan requires (such as behavior, LOD, shader, cache and animation generators, and one archive packer), one closed adapter each, through its bounded runner on a hash-verified read-only copy of the exact inputs in a run-owned folder, and then to install the resulting deterministic package into a fresh disposable profile of its dedicated MO2 instance, with exact inputs, an owned output root, process and output caps, cleanup and rollback. The sealed plan, this consent and the closed generation plan are the only authority for each run, and it asks me nothing per invocation. Outputs stay on this machine, claim no publisher, and may read or name the official base-game and Creation Club master plugins of my own installation as masters. A missing adapter, a timeout or a leaked process stops the run.",
    "integrated_localization": "I allow Skyrim-ModOps to extend its machine translation with the local loopback model to the rights-scoped text of its disposable profiles, keeping the output on this machine, labelled QUALITY_UNVERIFIED and checked by the deterministic validator, and to record complete-coverage receipts. Where the right is unknown and the personal-use clause does not apply, nothing is translated, and no subscription or remote model is ever used.",
    "integrated_runtime_qa": "I allow Skyrim-ModOps to run its six versioned runtime scenarios (launch, menu, disposable-save load, selected features, streaming and a bounded soak) on the exact disposable profile of its dedicated MO2 instance, for roughly 30 to 60 minutes in front of my desktop, taking screenshots and sending keyboard and mouse input through its pilot while I am away, with exclusive ownership, my formal saves re-hashed before and after every session, and every crash, regression or unknown result a hard stop. A launch is deferred, not started, while I am using Skyrim or MO2. When the scenarios need the Skyrim Script Extender, it may write the SKSE files its receipt owns into absent places of my Skyrim game folder immediately before the launch and remove them right after the game exits, checking that the whole folder equals an inventory taken before the first write; if the removal is deferred because I am active, those files stay in the game folder and the launcher warns me until a receipt-bound rollback completes.",
    "local_promotion": "I allow Skyrim-ModOps to mark a modlist that passed every gate as a versioned stable profile inside its dedicated MO2 instance, as a local status record only, with a snapshot and rollback of that record. It never writes to my own MO2 instance or formal profile, never sets FINAL_ACCEPT, and never merges, releases or publishes.",
    "minimized_launcher": "I allow Skyrim-ModOps to offer its minimized launcher surfaces (Build, Machine setup, and Safety and evidence) as the way to start, stop and continue the pipeline, with Stop always visible. The surfaces start nothing that the other capability consents do not already allow, and they accept no free-form command.",
}
ALL_CONSENT_STATEMENTS = {**CONSENT_STATEMENTS, **CAPABILITY_CONSENT_STATEMENTS}
LIMITS = {
    "consent": "Consent is a procedural record of the user's decision, not a defence against a process with the user's write access. Only the launcher writes consent: the user's two clicks on the consent page, or the delegated route on the owner's word. No CLI command writes it.",
    "amendment_bound": "amendment_bound binds the text of an unsigned HEAD commit: a procedural record, not authentication.",
    "ledger": "self_sha256 detects corruption; it does not authenticate the ledger.",
    "marker": "The dedicated-instance marker records the owner's confirmation that one MO2 folder is the dedicated instance for observed launches. Only the launcher writes it, after a confirmation whose default is No; no agent or CLI command writes it. It is a procedural record, not authentication: a process with the user's write access can forge the marker together with the instance it names.",
    "bundle_stamp": "The bundle stamp records a build-time check that the committed policy and amendment section (docs/AUTONOMY-AMENDMENT.md) matched HEAD and the payload was clean; it is a procedural record, not authentication. A same-user process can forge the stamp, the policy and the consent together, or drop a stamp file into the unpacked toolkit folder.",
}


class AutonomyPolicyError(ValueError):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


class LedgerCorrupt(ValueError):
    pass


class CapReached(ValueError):
    pass


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _require(ok, detail):
    if not ok:
        raise ValueError(detail)


def _object(value, keys, where):
    _require(isinstance(value, dict) and set(value) == set(keys), where + ": wrong fields")


def _text(value, low, high):
    return isinstance(value, str) and low <= len(value) <= high


def _match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _hex(value):
    return _match(r"[0-9a-f]{64}", value)


def _integer(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("non-finite JSON number")


def _read(path, limit):
    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    _require(len(raw) <= limit, "file exceeds size limit")
    return raw


def _decode(raw):
    _require(not raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM refused")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_reject_constant)
    _canonical(value)  # also reject unpaired Unicode surrogates
    return value


def _list(value, low, high, where):
    _require(isinstance(value, list) and low <= len(value) <= high, where + ": invalid list")


def _number(value, low, high, strict=False):
    """A JSON number (never a bool) inside [low, high], or inside (low, high) when strict."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) or (isinstance(value, float) and not math.isfinite(value)):
        return False
    return low < value < high if strict else low <= value <= high


def _validate_gates(section):
    """The closed schema of the optional system_one policy key: {"questions": {<key>: <gate>}}."""
    _object(section, ("questions",), "system_one")
    questions = section["questions"]
    _require(isinstance(questions, dict) and len(questions) <= MAX_GATES, "system_one.questions")
    for key, gate in questions.items():
        _require(_match(GATE_KEY, key), "system_one question key")
        _object(gate, GATE_FIELDS, "system_one gate")
        _require(isinstance(gate["kind"], str) and gate["kind"] in GATE_KINDS, "system_one gate kind")
        _require(_number(gate["decision_threshold"], 0, 1, strict=True), "system_one decision_threshold")
        _require(_number(gate["min_precision"], 0, 1), "system_one min_precision")
        _require(_number(gate["min_recall"], 0, 1), "system_one min_recall")
        limit = gate["max_false_negative_rate"]
        _require(_number(limit, 0, 1) if gate["kind"] == "defect" else limit is None, "system_one max_false_negative_rate")
        _require(_integer(gate["min_frames_per_class"], 20, 100000), "system_one min_frames_per_class")


def system_one_gates(policy):
    """The validated system_one section of a policy; a policy without the key has no gates."""
    section = policy["system_one"] if "system_one" in policy else {"questions": {}}
    _validate_gates(section)
    return section


def gates_sha256(policy):
    """SHA-256 of the canonical gate section (of {"questions": {}} when the policy has none)."""
    return _sha(_canonical(system_one_gates(policy)))


def _encodable(text):
    """plan_input's rule for any string of a document it reads: it must encode as UTF-8 (no lone surrogate)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _validate_font_selection(section):
    """The closed schema of the optional localization_font policy key: one Interface/ fontconfig (.txt) and distinct aliases, as tools/font_coverage.py parses
    the same bytes (modops.font-selection.v1); the optional descriptive evidence list is bounded plain text."""
    _require(isinstance(section, dict) and {"schema", "config", "aliases"} <= set(section) <= {"schema", "config", "aliases", "evidence"},
             "localization_font: wrong fields")
    _require(section["schema"] == FONT_SELECTION_SCHEMA, "localization_font.schema")
    config = section["config"]
    _require(isinstance(config, str) and 1 <= len(config) <= 260 and "\\" not in config and not any(ord(c) < 32 or ord(c) == 127 for c in config) and
             _encodable(config) and config.casefold().endswith(".txt"), "localization_font.config")
    parts = config.split("/")
    _require(2 <= len(parts) <= 8 and parts[0].casefold() == "interface", "localization_font.config path")
    for part in parts:   # the rule of font_coverage._interface_parts through modops._pv_file_name: a plain Windows name of at most 120 characters
        _require(0 < len(part) <= 120 and part == part.strip() and not part.startswith(".") and not part.endswith(".") and
                 re.search(r'[<>:"/\\|?*\x00-\x1f]', part) is None and
                 re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9\u00b9\u00b2\u00b3]|lpt[0-9\u00b9\u00b2\u00b3]) *(\..*)?", part) is None, "localization_font.config name")
    aliases = section["aliases"]
    _require(isinstance(aliases, list) and 1 <= len(aliases) <= 64, "localization_font.aliases")
    seen = set()
    for alias in aliases:
        _require(isinstance(alias, str) and 1 <= len(alias) <= 128 and alias == alias.strip() and '"' not in alias and
                 not any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0x2028, 0x2029) for c in alias) and
                 alias.casefold() not in seen, "localization_font alias")
        seen.add(alias.casefold())
    evidence = section.get("evidence", [])
    _require(isinstance(evidence, list) and len(evidence) <= 16 and all(isinstance(v, str) and 1 <= len(v) <= 512 and
             not any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0x2028, 0x2029) for c in v) for v in evidence), "localization_font.evidence")


# OWNER-DECISION-24 AMEND-3: closed, exact-section rule pins. No consumer is enabled in this slice.
AMENDMENT_RULE_SHA256 = {
    "skse_staging": frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"}),
    "overlay_carry": frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"}),
    "official_masters": frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"}),
    "native_tools_scope": frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"}),
}


def amendment_rule_admitted(snapshot, rule):
    """Pure closed-rule gate. Malformed, stale or unbound input always refuses."""
    try:
        if not isinstance(snapshot, dict) or not isinstance(rule, str) or rule not in AMENDMENT_RULE_SHA256:
            return False
        section = snapshot.get("amendment_section_sha256")
        return (snapshot.get("amendment_bound") is True and _hex(section)
                and section in AMENDMENT_RULE_SHA256[rule])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def personal_use_admitted(snapshot, policy_raw, policy):
    """True only while every gate of r5 3.3 holds: the snapshot's amendment is bound to a section digest that the toolkit's code pins, the policy bytes are the
    ones the snapshot read, rights.personal_use_translation is literally true, and the localization_admission code path is honoured (configured, consented).
    Anything malformed is False; this never raises."""
    try:
        if not isinstance(snapshot, dict) or snapshot.get("amendment_bound") is not True:
            return False
        section = snapshot.get("amendment_section_sha256")
        if not _hex(section) or section not in PERSONAL_USE_AMENDMENT_SHA256:
            return False
        if not isinstance(policy_raw, (bytes, bytearray)) or _sha(bytes(policy_raw)) != snapshot.get("policy_sha256"):
            return False
        if not isinstance(policy, dict) or not isinstance(policy.get("rights"), dict) or policy["rights"].get("personal_use_translation") is not True:
            return False
        return code_path_status("localization_admission", snapshot)["honoured"] is True
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


# ---------------------------------------------------------------- font-library SWF route (G4FA, DESIGN-G4FA r5 sections 3 to 5)
# The policy key acquisition.font_swf_allowlist and the gate of the lift. Everything here is pure: no file, no network. The lift itself (supply gate,
# facts, synthesizer, audit adapter) lives next to the code it lifts and calls font_row_match below; the byte proof is font_coverage.font_swf_proof.
# FONT_ROUTE_AMENDMENT_SHA256 holds the section digests that contain the font item of the amendment (block hash FONT_CLAUSE_SHA256). It was EMPTY until the
# owner-rule commit of DESIGN-G4FA 3.1 step 5 (2026-10-20), which set it to the section that holds the font item and added that section to PERSONAL_USE_AMENDMENT_SHA256 too;
# were it empty, font_gate_open would never be true and every SWF member would stay CODE_CONTENT. It is a subset of PERSONAL_USE_AMENDMENT_SHA256.
# OWNER-DECISION-14: only the current section admits the dedicated-instance launch exception.
# Earlier sections remain historical personal-use bindings, not launch-font authority.
# OWNER-DECISION-24: byte-identical font clause, current launch font gate bound to D3.
FONT_ROUTE_AMENDMENT_SHA256 = frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"})
# OWNER-DECISION-14 admits only this existing complete row, including paths, fontconfig and tag pins.
FONT_LAUNCH_ROW_SHA256 = "6d1160050ca79c61f0c0a3bfcdf4174082e77e81b74212d05c61084ec9fa85d6"
# OWNER-DECISION-14's addition changes only item 1 of the font clause. Exact font bytes and tag pins stay unchanged.
FONT_CLAUSE_SHA256 = "583fcde6702353da9c2dcbb204e7236cfb15b18a7b5f1fd6e0b82ce33005cd60"
FONT_CLAUSE_LENGTH = 5017
MAX_FONT_ROWS = 16
MAX_FONT_MEMBERS = 8
MAX_FONT_SWF = 32
FONT_ROW_ID = r"[a-z0-9][a-z0-9-]{2,39}"
FONT_ENTRIES = ("owner_archive",)
# The base game's own Interface movies: the 53 `Interface/*.swf` paths of `Skyrim - Interface.bsa` (casefolded), read through the toolkit's bounded BSA reader from the game install's
# Data folder on 2026-10-20 (BSA sha256 e3d0c8d13d76ddb5cf9fc4cffe916475b708ea6cac2a46956442a558f14324de; listing sha256 741560182605c3224fd35adfabe8d46005fda90bcbb9bd3df38bde5a69334038,
# kept as evidence by the controller). A font row may never name one of these files.
FONT_BASE_MOVIES = frozenset(n.strip() for n in """
interface/bartermenu.swf
interface/bethesdanetlogin.swf
interface/book.swf
interface/bookmenu.swf
interface/console.swf
interface/containermenu.swf
interface/craftingmenu.swf
interface/creationclubmenu.swf
interface/creditsmenu.swf
interface/cursormenu.swf
interface/dialoguemenu.swf
interface/fadermenu.swf
interface/favoritesmenu.swf
interface/fonts_buttons.swf
interface/fonts_cclub.swf
interface/fonts_cn.swf
interface/fonts_console.swf
interface/fonts_en.swf
interface/fonts_ja.swf
interface/fonts_pl.swf
interface/fonts_ru.swf
interface/gfxfontlib.swf
interface/giftmenu.swf
interface/hudmenu.swf
interface/inventory components/bottombar.swf
interface/inventory components/inventorylists.swf
interface/inventory components/invertedinventorylists.swf
interface/inventory components/itemcard.swf
interface/inventorymenu.swf
interface/kinectmenu.swf
interface/levelupmenu.swf
interface/loadingmenu.swf
interface/loadwaitspinner.swf
interface/lockpickingmenu.swf
interface/logindialog.swf
interface/magicmenu.swf
interface/map.swf
interface/messagebox.swf
interface/modmanager.swf
interface/quest_journal.swf
interface/racesex_menu.swf
interface/safezone.swf
interface/sharedcomponents.swf
interface/sleepwaitmenu.swf
interface/startmenu.swf
interface/statsmenu.swf
interface/streaminginstall.swf
interface/textentry.swf
interface/titles.swf
interface/trainingmenu.swf
interface/tutorialmenu.swf
interface/tweenmenu.swf
interface/widgetoverlay.swf
""".splitlines() if n.strip())
_font_coverage_module = None


def _font_coverage():
    """tools/font_coverage.py, loaded by file name next to this module (it holds the pinned-tag table FONT_PINNED_EXCEPTIONS)."""
    global _font_coverage_module
    api = globals().get("_modops_api")
    if api is not None:
        return api.toolkit_sibling("font_coverage")
    if _font_coverage_module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_modops_bundled_font_coverage_pins", Path(__file__).resolve().with_name("font_coverage.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _font_coverage_module = module
    return _font_coverage_module


def font_pin(sha256):
    """The FONT_PINNED_EXCEPTIONS entry of one whole-file SHA256 (a deep copy), or None."""
    entry = _font_coverage().FONT_PINNED_EXCEPTIONS.get(sha256)
    return None if entry is None else json.loads(json.dumps(entry))


def _font_path(value, suffix, where):
    _require(isinstance(value, str) and 1 <= len(value) <= 200 and _encodable(value) and "\\" not in value and
             not any(ord(c) < 32 or ord(c) == 127 for c in value), where)
    parts = value.split("/")
    _require(len(parts) >= 2 and parts[0].casefold() == "interface" and value.casefold().endswith(suffix), where)
    for part in parts:
        _require(0 < len(part) <= 120 and part not in (".", "..") and part == part.rstrip(" .") and
                 re.search(r'[<>:"|?*]', part) is None and
                 re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\..*)?", part) is None, where)


def _font_pin_object(value, where):
    _object(value, ("sha256", "header_sha256", "tags_total", "pinned_tags"), where)
    _require(_hex(value["sha256"]) and _hex(value["header_sha256"]) and _integer(value["tags_total"], 1, 4096), where)
    tags = value["pinned_tags"]
    _list(tags, 1, 8, where + ".pinned_tags")
    last = -1
    for tag in tags:
        _object(tag, ("index", "code", "length", "long_form", "sha256"), where + ".pinned_tags entry")
        _require(_integer(tag["index"], 0, value["tags_total"] - 1) and tag["index"] > last and _integer(tag["code"], 0, 1023) and
                 _integer(tag["length"], 0, 2**31) and isinstance(tag["long_form"], bool) and _hex(tag["sha256"]), where + ".pinned_tags value")
        last = tag["index"]
    # the object is accepted only when it equals the code table's entry for that file, field for field (a policy row cannot add or change an exception)
    _require(value == font_pin(value["sha256"]), where + ": not the pinned exception of the code table")


def _validate_font_rows(rows):
    """acquisition.font_swf_allowlist (DESIGN-G4FA r5 4.1): a closed list of at most 16 rows of two kinds, `nexus` and `local`. fontconfig is required in every row,
    a .swf path appears in one row only, a fontconfig.txt path may repeat, a member is a SHA256 or (local rows only) the pinned-tag object of the code table."""
    _list(rows, 0, MAX_FONT_ROWS, "font_swf_allowlist")
    swf_paths, ids, pairs, total = set(), set(), set(), 0
    for row in rows:
        _require(isinstance(row, dict) and row.get("kind") in ("nexus", "local"), "font_swf_allowlist: kind")
        if row["kind"] == "nexus":
            _object(row, ("kind", "mod_id", "file_id", "fontconfig", "members"), "font_swf_allowlist nexus row")
            _require(_integer(row["mod_id"], 1, 10**9) and _integer(row["file_id"], 1, 10**12), "font_swf_allowlist nexus ids")
            _require((row["mod_id"], row["file_id"]) not in pairs, "font_swf_allowlist: duplicate nexus pair")
            pairs.add((row["mod_id"], row["file_id"]))
            low = 0
        else:
            _object(row, ("kind", "id", "label", "entries", "fontconfig", "members") + (("folder",) if "folder" in row else ()), "font_swf_allowlist local row")
            _require(_match(FONT_ROW_ID, row["id"]) and row["id"] not in ids, "font_swf_allowlist local id")
            ids.add(row["id"])
            for field in ("label",) + (("folder",) if "folder" in row else ()):
                _require(isinstance(row[field], str) and 1 <= len(row[field]) <= 80 and row[field].isprintable() and _encodable(row[field]) and
                         not any(0xD800 <= ord(c) <= 0xDFFF for c in row[field]), "font_swf_allowlist " + field)
            _require(row["entries"] == list(FONT_ENTRIES), "font_swf_allowlist entries")
            low = 1
        _object(row["fontconfig"], ("path", "sha256"), "font_swf_allowlist fontconfig")
        _font_path(row["fontconfig"]["path"], ".txt", "font_swf_allowlist fontconfig path")
        _require(_hex(row["fontconfig"]["sha256"]), "font_swf_allowlist fontconfig sha256")
        members = row["members"]
        _require(isinstance(members, dict) and low <= len(members) <= MAX_FONT_MEMBERS, "font_swf_allowlist members")
        for path, value in members.items():
            _font_path(path, ".swf", "font_swf_allowlist member path")
            key = path.casefold()
            _require(key not in swf_paths and key not in FONT_BASE_MOVIES, "font_swf_allowlist member path unique and not a base movie")
            swf_paths.add(key)
            total += 1
            if isinstance(value, str):
                _require(_hex(value), "font_swf_allowlist member sha256")
            else:
                _require(row["kind"] == "local", "font_swf_allowlist: pinned tags only in a local row")
                _font_pin_object(value, "font_swf_allowlist member")
    _require(total <= MAX_FONT_SWF, "font_swf_allowlist: more than 32 pinned SWF files")


def font_rows(policy):
    """The font rows of a parsed policy (a list, empty when the key is absent or the policy is malformed)."""
    try:
        rows = policy["acquisition"].get("font_swf_allowlist", [])
        return rows if isinstance(rows, list) else []
    except (KeyError, TypeError, AttributeError):
        return []


def font_lift_allowed(policy):
    """The policy-only half of the gate (it needs no snapshot): the committed amendment section is a font-route one, the personal-use right and the localization
    code path are on in the policy, and there is at least one row. The synthesizer and the installer-side recompute use this; the run-level half is font_gate_open."""
    try:
        return (policy["owner_amendment"]["sha256"] in FONT_ROUTE_AMENDMENT_SHA256 and FONT_ROUTE_AMENDMENT_SHA256 <= PERSONAL_USE_AMENDMENT_SHA256
                and policy["rights"].get("personal_use_translation") is True and policy["code_paths"].get("localization_admission") is True
                and bool(font_rows(policy)))
    except (KeyError, TypeError, AttributeError):
        return False


def font_gate_open(snapshot, policy_raw, policy, launch=False, *, launch_trial=False):
    """The personal-use font gate. Launch additionally requires the driver's verified dedicated disposable trial
    and the exact OWNER-DECISION-14 row; no caller-supplied policy row can widen that launch exception."""
    try:
        if type(launch) is not bool or not personal_use_admitted(snapshot, policy_raw, policy):
            return False
        if launch and (launch_trial is not True or len(font_rows(policy)) != 1
                       or _sha(_canonical(font_rows(policy)[0])) != FONT_LAUNCH_ROW_SHA256):
            return False
        return (snapshot["amendment_section_sha256"] in FONT_ROUTE_AMENDMENT_SHA256 and FONT_ROUTE_AMENDMENT_SHA256 <= PERSONAL_USE_AMENDMENT_SHA256
                and bool(font_rows(policy)))
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def font_row_match(rows, swf, files, *, community, nexus=None):
    """(row, None) when exactly one row admits the observed installed set, else (None, reason). `swf` maps the casefolded installed path of every .swf or .gfx file
    to (path, sha256); `files` maps the casefolded installed path of every other file to its sha256 (only the row's fontconfig is looked up). A row matches only
    when its member set equals the observed SWF set exactly (a missing, extra, unlisted or renamed file is no match), every hash is equal, and its pinned fontconfig
    is present with its hash. A local row needs community `owner-supplied` (an archive Nexus identified takes the Nexus route); a nexus row needs `nexus` ==
    (mod_id, file_id). `.gfx` files never match."""
    if not swf:
        return None, "NO_SWF"
    if any(path.casefold().endswith(".gfx") for path, _ in swf.values()):
        return None, "GFX"
    hits = []
    for row in rows:
        if row["kind"] == "local":
            if community != "owner-supplied":
                continue
        elif nexus != (row["mod_id"], row["file_id"]):
            continue
        listed = {path.casefold(): (path, value if isinstance(value, str) else value["sha256"]) for path, value in row["members"].items()}
        if set(listed) != set(swf) or any(listed[key][1] != swf[key][1] for key in listed):
            continue
        if files.get(row["fontconfig"]["path"].casefold()) != row["fontconfig"]["sha256"]:
            continue
        hits.append(row)
    if len(hits) != 1:
        return None, "NO_ROW" if not hits else "AMBIGUOUS_ROW"
    return hits[0], None


def font_receipt_problem(rows, receipt):
    """(reason, used): None for the reason when the installed trial of one install receipt holds no .swf or .gfx file, or holds exactly the SWF set of one font row (the
    same paths and hashes, each from one mod only) and the winning `fontconfig.txt` by receipt priority equals that row's pinned fontconfig hash; else a short reason.
    `used` lists (folder, path, sha256) of every file the check relied on (the SWF files and the winning fontconfig) so a caller can re-hash them on disk. Pure; a
    malformed receipt is a reason, never an exception. (G4FA, DESIGN-G4FA r5 5.4: the post-install audit and every later stage entry.)"""
    try:
        if isinstance(receipt, dict) and "mods" not in receipt:
            return None, []   # not an install receipt (every real receipt lists its mods and is audited for it); nothing recorded to check
        mods, priority = receipt["mods"], receipt["modlist_priority"]
        found = {}
        for mod in mods:
            for rel, (size, sha) in mod["inventory"]["files"].items():
                name = rel.rsplit("/", 1)[-1]
                if "." in name and name.rsplit(".", 1)[1].casefold() in ("swf", "gfx"):
                    found.setdefault(rel.casefold(), []).append((mod["folder"], rel, sha))
        if not found:
            return None, []
        if any(key.endswith(".gfx") for key in found):
            return "GFX_INSTALLED", []
        if any(len(v) != 1 for v in found.values()):
            return "SWF_PROVIDED_TWICE", []
        installed = {key: (v[0][1], v[0][2]) for key, v in found.items()}
        for row in rows:
            listed = {path.casefold(): (value if isinstance(value, str) else value["sha256"]) for path, value in row["members"].items()}
            if set(listed) != set(installed) or any(listed[key] != installed[key][1] for key in listed):
                continue
            winner = None
            for folder in priority:
                inventory = next(m["inventory"]["files"] for m in mods if m["folder"] == folder)
                hit = next((rel for rel in inventory if rel.casefold() == row["fontconfig"]["path"].casefold()), None)
                if hit is not None:
                    winner = (folder, hit, inventory[hit][1])
                    break
            if winner is None or winner[2] != row["fontconfig"]["sha256"]:
                return "FONTCONFIG_MISMATCH", []
            return None, [(v[0][0], v[0][1], v[0][2]) for v in found.values()] + [winner]
        return "NO_ROW", []
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        return "RECEIPT_SHAPE", []


def _validate_policy(p):
    # v3 (S5a-0b) adds observed_launch_exemption_rule_sha256: null until the owner binds exemption rule v1. A v2 document lacks it.
    _require(not isinstance(p, dict) or p.get("schema") != "modops.autonomy-policy.v2", "schema v2 superseded")
    # owner_delegation (route-1, owner decision 2026-10-19): an optional boolean; absent means false. It is not a code path and stays outside CODE_CONSENTS.
    _object(p, ("schema", "owner_amendment", "code_paths", "observed_launch_exemption_rule_sha256", "rights", "acquisition", "owner_pins", "caps") +
            (("system_one",) if isinstance(p, dict) and "system_one" in p else ()) +
            (("owner_delegation",) if isinstance(p, dict) and "owner_delegation" in p else ()) +
            (("localization_font",) if isinstance(p, dict) and "localization_font" in p else ()), "policy")
    _require("owner_delegation" not in p or isinstance(p["owner_delegation"], bool), "owner_delegation: boolean required")
    _require(p["schema"] != "modops.autonomy-policy.v1", "schema v1 superseded")
    _require(p["schema"] == POLICY_SCHEMA, "schema")
    _require(p["observed_launch_exemption_rule_sha256"] is None or _hex(p["observed_launch_exemption_rule_sha256"]),
             "observed_launch_exemption_rule_sha256")
    a = p["owner_amendment"]
    _object(a, ("heading", "sha256"), "owner_amendment")
    _require(_match(r"## [^\r\n]{1,117}", a["heading"]), "owner_amendment.heading")
    _require(a["sha256"] is None or _hex(a["sha256"]), "owner_amendment.sha256")
    _object(p["code_paths"], CODE_CONSENTS, "code_paths")
    _require(all(isinstance(v, bool) for v in p["code_paths"].values()), "code_paths: booleans required")
    r = p["rights"]
    # personal_use_translation (G4a, r5 3.2): optional, a literal true (a bool only: 1, "true" and null are refused); absent means false.
    _object(r, ("spdx", "nexus_allowlist", "github_allowlist") + (("personal_use_translation",) if isinstance(r, dict) and "personal_use_translation" in r else ()), "rights")
    _require("personal_use_translation" not in r or r["personal_use_translation"] is True, "rights.personal_use_translation: literal true required")
    _require(isinstance(r["spdx"], dict) and len(r["spdx"]) <= 200, "rights.spdx")
    _require(all(_match(r"[A-Za-z0-9][A-Za-z0-9.+-]{0,63}", k) and v == "ALLOW"
                 for k, v in r["spdx"].items()), "rights.spdx entry")
    _list(r["nexus_allowlist"], 0, 1000, "nexus_allowlist")
    seen = set()
    for row in r["nexus_allowlist"]:
        _object(row, ("mod_id",), "nexus_allowlist entry")
        mid = row["mod_id"]
        _require(_integer(mid, 1, 10**9), "nexus_allowlist.mod_id")
        _require(mid not in seen, "duplicate nexus mod")
        seen.add(mid)
    _list(r["github_allowlist"], 0, 1000, "github_allowlist")
    seen = set()
    for repo in r["github_allowlist"]:
        _require(_match(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", repo), "github_allowlist entry")
        _require(repo.lower() not in seen, "duplicate github repository")
        seen.add(repo.lower())
    a = p["acquisition"]
    _object(a, ("routes", "data_extensions", "native_code_allowlist", "scan") + (("font_swf_allowlist",) if isinstance(a, dict) and "font_swf_allowlist" in a else ()), "acquisition")
    if "font_swf_allowlist" in a:
        _validate_font_rows(a["font_swf_allowlist"])
    _list(a["routes"], 1, 4, "routes")
    _require(all(isinstance(v, str) and v in ACQUISITION_ROUTES for v in a["routes"]), "routes entry")
    _require(len(set(a["routes"])) == len(a["routes"]), "duplicate route")
    _list(a["data_extensions"], 1, 100, "data_extensions")
    _require(all(_match(r"[a-z0-9]{1,10}", v) and v not in CODE_EXTENSIONS for v in a["data_extensions"]),
             "data_extensions entry")
    _require(len(set(a["data_extensions"])) == len(a["data_extensions"]), "duplicate extension")
    _list(a["native_code_allowlist"], 0, 1000, "native_code_allowlist")
    seen = set()
    for row in a["native_code_allowlist"]:
        _object(row, ("source", "id"), "native_code_allowlist entry")
        _require(row["source"] in ("github", "nexus"), "native_code_allowlist source")
        pattern = r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}" if row["source"] == "github" else r"mod:[1-9][0-9]{0,9}"
        _require(_match(pattern, row["id"]), "native_code_allowlist id")
        key = (row["source"], row["id"].lower() if row["source"] == "github" else row["id"])
        _require(key not in seen, "duplicate native code entry")
        seen.add(key)
    _require(a["scan"] == "required", "scan")
    pins = p["owner_pins"]
    _require(isinstance(pins, dict) and len(pins) <= 200, "owner_pins")
    _require(all(_text(k, 1, 64) and _text(v, 1, 140) for k, v in pins.items()), "owner_pins entry")
    _object(p["caps"], CAP_RANGES, "caps")
    for key, (low, high) in CAP_RANGES.items():
        _require(_integer(p["caps"][key], low, high), "caps." + key)
    _require(p["caps"]["download_bytes"] <= p["caps"]["network_bytes"], "download_bytes exceeds network_bytes")
    _require(p["caps"]["nexus_requests"] <= p["caps"]["network_requests"], "nexus_requests exceeds network_requests")
    if "system_one" in p:
        _validate_gates(p["system_one"])
    if "localization_font" in p:
        _validate_font_selection(p["localization_font"])


def load_policy(path):
    """Return (exact parsed bytes, validated policy); never read a policy twice."""
    try:
        raw = _read(path, 256 << 10)
        policy = _decode(raw)
        _validate_policy(policy)
        return raw, policy
    except FileNotFoundError as exc:
        raise AutonomyPolicyError("POLICY_MISSING", "policy file is absent") from exc
    except OSError as exc:
        raise AutonomyPolicyError("POLICY_UNREADABLE", "policy file cannot be read") from exc
    except (ValueError, RecursionError) as exc:
        raise AutonomyPolicyError("POLICY_INVALID", "policy must satisfy the strict policy schema and encoding: " + str(exc)) from exc


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=20, shell=False, check=True,
                          env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}).stdout


def _bundle_layer(root, policy_bytes, policy, result):
    try:
        stamp = _decode(_read(Path(root) / BUILD_PATH, 4096))
        _object(stamp, ("schema", "policy_sha256", "amendment_section_sha256", "source_head"), "build stamp")
        _require(stamp["schema"] == BUILD_SCHEMA and _hex(stamp["policy_sha256"]) and
                 _hex(stamp["amendment_section_sha256"]) and
                 _match(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", stamp["source_head"]), "build stamp values")
    except FileNotFoundError:
        return result
    except (OSError, ValueError, RecursionError):
        result["amendment_reason"] = "BUNDLE_STAMP_INVALID"
        return result
    expected = policy["owner_amendment"]["sha256"]
    reason = ("BUNDLE_STAMP_POLICY_MISMATCH" if stamp["policy_sha256"] != _sha(policy_bytes) else
              "AMENDMENT_SHA256_UNSET" if expected is None else
              "BUNDLE_STAMP_AMENDMENT_MISMATCH" if stamp["amendment_section_sha256"] != expected else
              "AMENDMENT_BOUND")
    result.update(amendment_reason=reason, amendment_bound=reason == "AMENDMENT_BOUND",
                  amendment_section_sha256=stamp["amendment_section_sha256"] if reason == "AMENDMENT_BOUND" else None)
    return result


def developer_layer(root, policy_bytes, policy, *, head="HEAD", consult_stamp=True):
    """Bind policy and amendment text to unsigned HEAD, never authenticate them."""
    result = {"mode": "bundle", "amendment_bound": False, "amendment_section_sha256": None,
              "amendment_reason": "BUNDLE_STAMP_MISSING"}
    def bundle():
        return _bundle_layer(root, policy_bytes, policy, result) if consult_stamp else result
    try:
        root = Path(root).resolve()
        top = _git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
        if not top or Path(top).resolve() != root:
            return bundle()
    except (OSError, ValueError, subprocess.SubprocessError):
        return bundle()
    result["mode"] = "checkout"
    try:
        head_policy = _git(root, "cat-file", "blob", head + ":" + POLICY_PATH)
    except (OSError, subprocess.SubprocessError):
        result["amendment_reason"] = "HEAD_POLICY_UNREADABLE"
        return result
    policy_matches = head_policy == policy_bytes
    try:
        blob = _git(root, "cat-file", "blob", head + ":" + AMENDMENT_PATH)
    except (OSError, subprocess.SubprocessError):
        result["amendment_reason"] = "HEAD_AMENDMENT_UNREADABLE"
        return result
    lines = blob.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    heading = policy["owner_amendment"]["heading"].encode("utf-8")
    indices = [i for i, line in enumerate(lines) if line == heading]
    if len(indices) != 1:
        result["amendment_reason"] = "AMENDMENT_HEADING_MISSING" if not indices else "AMENDMENT_HEADING_DUPLICATED"
        return result
    start = indices[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(b"## ")), len(lines))
    computed = _sha(b"".join(line + b"\n" for line in lines[start:end]))
    result["amendment_section_sha256"] = computed
    expected = policy["owner_amendment"]["sha256"]
    reason = ("HEAD_POLICY_MISMATCH" if not policy_matches else "AMENDMENT_SHA256_UNSET" if expected is None else
              "AMENDMENT_SHA256_MISMATCH" if expected != computed else "AMENDMENT_BOUND")
    result.update(amendment_reason=reason, amendment_bound=reason == "AMENDMENT_BOUND")
    return result


FOLDERID_RoamingAppData = "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D"
FOLDERID_LocalAppData = "F1B32785-6FBA-4FCF-9D55-7B8E7F157091"


def _known_folder(folder_id):
    """Resolve a Windows known folder without creation or environment fallback."""
    if os.name != "nt":
        return None
    # KNOWNFOLDERID is a GUID in Windows in-memory byte order. Do not consult APPDATA.
    import ctypes
    from ctypes import wintypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    pointer = ctypes.c_void_p()
    try:
        folder = GUID.from_buffer_copy(uuid.UUID(folder_id).bytes_le)
        shell = ctypes.WinDLL("shell32", use_last_error=True)
        ole = ctypes.WinDLL("ole32", use_last_error=True)
        get = shell.SHGetKnownFolderPath
        get.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        get.restype = ctypes.c_long
        free = ole.CoTaskMemFree
        free.argtypes, free.restype = [ctypes.c_void_p], None
        try:
            # KF_FLAG_DONT_VERIFY: resolve only; never request folder creation.
            if get(ctypes.byref(folder), 0x4000, None, ctypes.byref(pointer)) != 0 or not pointer.value:
                return None
            text = ctypes.wstring_at(pointer)
            return Path(text) if text else None
        finally:
            if pointer.value:
                free(pointer)
    except (OSError, ValueError, AttributeError):
        return None


def _roaming_appdata():
    return _known_folder(FOLDERID_RoamingAppData)


def _local_appdata():
    return _known_folder(FOLDERID_LocalAppData)


def _consent_path():
    folder = _roaming_appdata()
    return folder / "SkyrimModOps" / "autonomy-consent.json" if folder is not None else None


def load_consent(path):
    """Read a procedural record. None resolves the real known folder; never writes."""
    path = _consent_path() if path is None else Path(path)
    result = {"consent_path_resolved": path is not None, "consent_sha256": None,
              "consent_reason": "CONSENT_PATH_UNRESOLVED", "consents": {}, "consent_bindings": {}}
    reason = "CONSENT_PATH_UNRESOLVED"
    data = None
    if path is not None:
        try:
            raw = _read(path, 64 << 10)
            candidate = _decode(raw)
            _object(candidate, ("schema", "consents"), "consent")
            _require(candidate["schema"] == CONSENT_SCHEMA, "consent schema")
            consents = candidate["consents"]
            _require(isinstance(consents, dict) and set(consents) <= set(ALL_CONSENT_STATEMENTS), "consent names")
            for row in consents.values():
                _require(isinstance(row, dict) and set(CONSENT_ROW_FIELDS) <= set(row) <= set(CONSENT_ROW_FIELDS + CONSENT_BINDING_FIELDS), "consent entry: wrong fields")
                _require(isinstance(row["granted"], bool) and _hex(row["statement_sha256"]) and _text(row["at"], 1, 64),
                         "consent entry values")
                _require("amendment_sha256" not in row or row["amendment_sha256"] is None or _hex(row["amendment_sha256"]), "consent entry amendment_sha256")
                _require("revision" not in row or row["revision"] is None or _integer(row["revision"], 0, 10**6), "consent entry revision")
            data = candidate
            result["consent_sha256"] = _sha(raw)
            reason = "CONSENT_LOADED"
        except FileNotFoundError:
            reason = "CONSENT_ABSENT"
        except OSError:
            reason = "CONSENT_UNREADABLE"
        except (ValueError, RecursionError):
            reason = "CONSENT_MALFORMED"
    result["consent_reason"] = reason
    for name, statement in ALL_CONSENT_STATEMENTS.items():
        row = data["consents"].get(name) if data is not None else None
        state = reason if data is None else "CONSENT_ABSENT"
        if row is not None:
            state = ("CONSENT_STATEMENT_CHANGED" if row["statement_sha256"] != _sha(statement.encode("utf-8")) else
                     "CONSENT_GRANTED" if row["granted"] is True else "CONSENT_NOT_GRANTED")
        result["consents"][name] = {"granted": state == "CONSENT_GRANTED", "reason": state}
        result["consent_bindings"][name] = {"amendment_sha256": row.get("amendment_sha256") if row is not None else None,
                                            "revision": row.get("revision") if row is not None else None}
    return result


def code_path_status(name, snapshot):
    """The reason-bearing counterpart of the boolean enabled() query."""
    if not isinstance(name, str) or name not in CODE_CONSENTS:
        return {"configured": False, "honoured": False, "reason": "UNKNOWN_CODE_PATH"}
    return dict(snapshot["code_paths"][name])


def enabled(name, *, root=None, consent_path=None):
    if not isinstance(name, str) or name not in CODE_CONSENTS:
        return False
    return code_path_status(name, status(root=root, consent_path=consent_path))["honoured"]


def status(root=None, consent_path=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    result = {"policy_path": POLICY_PATH, "policy_sha256": None, "policy_error": None,
              "limits": dict(LIMITS),
              "consent_statements": {name: {"text": text, "sha256": _sha(text.encode("utf-8"))}
                                     for name, text in CONSENT_STATEMENTS.items()},
              # AUTO-S0: the capability statements are reported apart and by digest only, so the launcher's strict four-statement reader (AutonomyConsent.Statements)
              # never sees them and `autonomy-status` prints no statement text (S1b PLAN-R2 P3-1). A later slice that teaches the consent page these names adds their text.
              "capability_consent_sha256": {name: _sha(text.encode("utf-8")) for name, text in CAPABILITY_CONSENT_STATEMENTS.items()}}
    policy = None
    try:
        raw, policy = load_policy(root / POLICY_PATH)
        result["policy_sha256"] = _sha(raw)
        result.update(developer_layer(root, raw, policy))
    except AutonomyPolicyError as exc:
        result["policy_error"] = {"code": exc.code, "detail": exc.detail}
        # Mode is still diagnostic when the policy itself is invalid.
        try:
            top = _git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
            checkout = bool(top) and Path(top).resolve() == root.resolve()
        except (OSError, ValueError, subprocess.SubprocessError):
            checkout = False
        result.update(mode="checkout" if checkout else "bundle", amendment_bound=False,
                      amendment_section_sha256=None, amendment_reason=exc.code)
    result.update(load_consent(consent_path))
    result["consent_revision"] = CONSENT_REVISION
    # AUTO-S0 repair (D4): a grant counts only under the revision and the amendment section it was given under. While the amendment is not bound nothing is honoured anyway
    # (the code paths report the binding reason), so the recorded choices are left as read; once it is bound, an unbound or older grant is not granted.
    if result.get("amendment_bound") is True:
        for name, row in result["consents"].items():
            if row["granted"]:
                bound = result["consent_bindings"][name]
                if bound["revision"] != CONSENT_REVISION:
                    row.update(granted=False, reason="CONSENT_REVISION_CHANGED")
                elif bound["amendment_sha256"] != result["amendment_section_sha256"]:
                    row.update(granted=False, reason="CONSENT_AMENDMENT_CHANGED")
    result["code_paths"] = {}
    for name, consent in CODE_CONSENTS.items():
        configured = policy["code_paths"][name] if policy is not None else False
        state = result["consents"][consent]
        reason = (result["policy_error"]["code"] if policy is None else
                  result["amendment_reason"] if not result["amendment_bound"] else
                  "CODE_PATH_DISABLED" if not configured else state["reason"] if not state["granted"] else "ENABLED")
        result["code_paths"][name] = {"configured": configured, "honoured": reason == "ENABLED", "reason": reason}
    # The aggregate is that of the five paths of the 2026-10-08 amendment (what the launcher shows); the AUTO-S0 capability paths are false until a later reviewed
    # commit and would otherwise pin the aggregate at PARTIAL. They are reported one by one in code_paths and counted in capability_paths below.
    count = sum(result["code_paths"][name]["honoured"] for name in LEGACY_CODE_PATHS)
    result["autonomy"] = "ENABLED" if count == len(LEGACY_CODE_PATHS) else "PARTIAL" if count else "DISABLED"
    result["capability_paths"] = {"total": len(CAPABILITY_PATHS), "honoured": sum(result["code_paths"][name]["honoured"] for name in CAPABILITY_PATHS)}
    # The delegated launcher route works only while this is honoured: policy valid, amendment bound and the key true. It is not a code path.
    configured = policy is not None and policy.get("owner_delegation", False) is True
    reason = (result["policy_error"]["code"] if policy is None else
              result["amendment_reason"] if not result["amendment_bound"] else
              "OWNER_DELEGATION_DISABLED" if not configured else "ENABLED")
    result["owner_delegation"] = {"configured": configured, "honoured": reason == "ENABLED", "reason": reason}
    return result


def _payload_path(text):
    _require(isinstance(text, str) and bool(text) and not text.startswith(("/", "\\")) and
             "\\" not in text and ":" not in text and
             all(part not in ("", ".", "..") for part in text.split("/")) and
             not any(ord(c) < 32 for c in text), "invalid payload path")
    return text


def _payload_list(path):
    raw = _read(path, 4 << 20)
    _require(not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw, "invalid payload list encoding")
    lines = raw.decode("utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    _require(len(lines) > 1 and lines[0].startswith("#paths "), "invalid payload list header")
    prefixes = [_payload_path(p) for p in lines[0][7:].split("\t")]
    paths = [_payload_path(p) for p in lines[1:]]
    _require(len(set(prefixes)) == len(prefixes) and len(set(paths)) == len(paths), "duplicate payload path")
    _require({POLICY_PATH, "tools/autonomy.py"} <= set(paths), "required payload path missing")
    return prefixes, paths


def _blob_id(path, oid):
    # Hash exact bytes, not Git's stat cache or clean filters. Bound memory even for large payload files.
    digest = hashlib.sha1() if len(oid) == 40 else hashlib.sha256()
    with Path(path).open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        digest.update(b"blob %d\0" % size)
        remaining = size
        while remaining:
            chunk = stream.read(min(remaining, 1 << 20))
            _require(bool(chunk), "payload changed while reading")
            digest.update(chunk)
            remaining -= len(chunk)
        _require(not stream.read(1), "payload changed while reading")
    return digest.hexdigest()


def _payload_matches(root, stage, prefixes, paths, head):
    tree = _git(root, "-c", "core.quotepath=off", "ls-tree", "-r", "-z", "--full-tree", head)
    _require(len(tree) <= 16 << 20, "tree exceeds size limit")
    entries = {}
    for row in tree.split(b"\0"):
        if not row:
            continue
        meta, raw_path = row.split(b"\t", 1)
        path = raw_path.decode("utf-8")
        if not any(path == p or path.startswith(p + "/") for p in prefixes):
            continue
        mode, kind, oid = meta.decode("ascii").split(" ")
        if kind != "blob" or mode not in ("100644", "100755"):
            return False
        _require(_match(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid), "invalid blob id")
        entries[path] = oid
    if set(entries) != set(paths):
        return False
    for path, oid in entries.items():
        base = root if path == "config/modops-rules.json" else stage
        file = (base / path).resolve()
        if not file.is_relative_to(base) or not file.is_file() or _blob_id(file, oid) != oid:
            return False
    return True


def build_stamp(root, stage, payload_list, out):
    """Read-only towards root. Return (exit code, one stdout line); never read an old stamp."""
    temp = None
    try:
        root, stage, out = Path(root).resolve(), Path(stage).resolve(), Path(out).resolve()
        _require(not out.is_relative_to(root), "output must be outside checkout")
        _require(not out.exists() and not Path(str(out) + ".tmp").exists(), "output already exists")
        try:
            head = _git(root, "rev-parse", "HEAD").decode("ascii").strip()
            top = _git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
            if not top or Path(top).resolve() != root:
                return 3, "NOT_BOUND NOT_A_CHECKOUT"
        except (OSError, subprocess.SubprocessError):
            return 3, "NOT_BOUND NOT_A_CHECKOUT"
        _require(_match(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", head), "invalid HEAD")
        raw, policy = load_policy(root / POLICY_PATH)
        layer = developer_layer(root, raw, policy, head=head, consult_stamp=False)
        if layer["mode"] != "checkout":
            return 3, "NOT_BOUND NOT_A_CHECKOUT"
        if not layer["amendment_bound"]:
            return 3, "NOT_BOUND " + layer["amendment_reason"]
        prefixes, paths = _payload_list(payload_list)
        matches = _payload_matches(root, stage, prefixes, paths, head)
        if _git(root, "rev-parse", "HEAD").decode("ascii").strip() != head:
            return 2, "ERROR HEAD_MOVED"
        if not matches:
            return 3, "NOT_BOUND PAYLOAD_NOT_HEAD"
        stamp = {"amendment_section_sha256": layer["amendment_section_sha256"], "policy_sha256": _sha(raw),
                 "schema": BUILD_SCHEMA, "source_head": head}
        encoded = json.dumps(stamp, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
        temp = Path(str(out) + ".tmp")
        with temp.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, out)
        return 0, "BOUND " + stamp["policy_sha256"]
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as exc:
        # Do not echo private paths or multiline native diagnostics.
        return 2, "ERROR " + type(exc).__name__
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass  # preserve the single-line error result; never mask it with a cleanup traceback


def main(argv=None):
    import argparse

    class Parser(argparse.ArgumentParser):
        def error(self, message):
            raise ValueError("invalid arguments")

    parser = Parser(description="Read-only checkout binding for the launcher build")
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("build-stamp")
    for flag in ("root", "stage", "payload-list", "out"):
        command.add_argument("--" + flag, required=True)
    try:
        args = parser.parse_args(argv)
        code, message = build_stamp(args.root, args.stage, args.payload_list, args.out)
    except ValueError:
        code, message = 2, "ERROR invalid arguments"
    print(message)
    return code


@dataclass(frozen=True)
class Outcome:
    stage: str
    exit_code: int
    code: str | None
    mods: tuple[str, ...]
    facts: frozenset[str]


@dataclass(frozen=True)
class Verdict:
    kind: str
    mod: str | None
    reason: str


FACTS = frozenset({"formal_save_changed", "protection_failed", "intent_ambiguous", "privacy_failed", "ledger_corrupt"})
EXCLUDABLE = frozenset()


def classify(outcome: Outcome) -> Verdict:
    if (not isinstance(outcome, Outcome) or not _text(outcome.stage, 1, 64) or
            not isinstance(outcome.exit_code, int) or isinstance(outcome.exit_code, bool) or
            not (outcome.code is None or _text(outcome.code, 0, 64)) or
            not isinstance(outcome.mods, tuple) or not all(isinstance(v, str) and v for v in outcome.mods) or
            not isinstance(outcome.facts, frozenset) or not all(isinstance(v, str) for v in outcome.facts)):
        return Verdict("HARD_STOP", None, "TYPE_VIOLATION")
    if outcome.facts - FACTS:
        return Verdict("HARD_STOP", None, "UNKNOWN_FACT")
    if outcome.facts:
        return Verdict("HARD_STOP", None, "FACT:" + sorted(outcome.facts)[0])
    if outcome.exit_code == 0:
        return Verdict("PASS", None, "EXIT_0")
    if outcome.exit_code == 4:
        return Verdict("DEFER", None, "EXIT_4")
    if outcome.exit_code == 5:
        return Verdict("HARD_STOP", None, "EXIT_5")
    if outcome.exit_code == 3:
        if (outcome.stage, outcome.code) in EXCLUDABLE and len(outcome.mods) == 1:
            return Verdict("EXCLUDE", outcome.mods[0], "EXCLUDABLE")
        return Verdict("FAIL", None, "NOT_EXCLUDABLE")
    return Verdict("HARD_STOP", None, "EXIT_OTHER")


# ---------------------------------------------------------------- AUTO-S0: the entry-point contract, the lifecycle and the closed result schemas
# (amendment 2026-10-24, "Owner-activity deferral" and item (i); design PROGRAM.r2.md S0). Pure: no file, no network, no process, no clock. The observers are
# arguments; each is called at most once per decision, and a failure of any of them is an unknown, never a pass.
# Every entry point that mutates, launches or rolls back names the capability paths that may govern it. A caller names the one that does; the decision fails closed
# when the pair is not listed. `rollback` is protective: a Stop or a withdrawn consent must still let the pipeline undo what it did, so it needs no honoured path and
# no clear Stop. That exemption is not an authorization: a rollback needs the hash-bound receipt of an owned operation of the same capability and run that an earlier
# PROCEED released (entry_receipt), and it still meets the activity deferral and the formal-save check. `promotion` needs every conflict layer COMPLETE.
ENTRY_POINTS = {
    "baseline_provisioning": frozenset({"fixed_baseline"}),
    "tool_provisioning": frozenset({"selected_tools"}),
    "acquisition_cache_write": frozenset({"autopilot", "network_capture", "automated_acquisition"}),
    "install_publish": frozenset({"autopilot", "install_categorize_sort"}),
    "patch_write": frozenset({"patch_generation"}),
    "generator_write": frozenset({"native_tools"}),
    "localization_write": frozenset({"localization_admission", "integrated_localization"}),
    "launch": frozenset({"observed_launch", "integrated_runtime_qa"}),
    "rollback": frozenset({"observed_launch", "integrated_runtime_qa", "local_promotion"}),
    "promotion": frozenset({"local_promotion"}),
}
PROTECTIVE_ENTRIES = frozenset({"rollback"})
ENTRY_KINDS = ("PROCEED", "DEFER", "HARD_STOP", "STOPPED", "AUTONOMY_DISABLED")
FORMAL_SAVE_STATES = ("UNCHANGED", "CHANGED")
RECEIPT_SCHEMA = "modops.entry-receipt.v1"
# the entry whose PROCEED a rollback of each capability undoes
ROLLBACK_OF = {"observed_launch": "launch", "integrated_runtime_qa": "launch", "local_promotion": "promotion"}
# Amendment item (e): each layer is COMPLETE, INCOMPLETE or INVALIDATED; incomplete is never PASS and blocks promotion.
CONFLICT_LAYERS = ("loose_assets", "archive_precedence", "plugin_records_order", "scripts", "dependencies", "patches", "generator_inputs")
LAYER_RESULTS = ("COMPLETE", "INCOMPLETE", "INVALIDATED")
# The seven global incomplete-analysis classes of the audit (modops.AUDIT_LAUNCH_PASSABLE; a test pins the two sets to each other). Under the replacement item (e) they are
# INCOMPLETE results of the layer they name, not conflict findings: a trial whose only findings are these may still be launched for observation (the launch gate is
# unchanged), the result is never PASS, and a promotion entry refuses it.
AUDIT_CLASS_LAYER = {
    "AUDIT_RECORD_SEMANTICS_NOT_ANALYSED": "plugin_records_order", "AUDIT_RECORD_ORDER_UNQUALIFIED": "plugin_records_order",
    "AUDIT_RECORD_ORIGIN_GAPS": "plugin_records_order", "AUDIT_RECORDS_NOT_ANALYSED": "plugin_records_order",
    "AUDIT_CONTAINERS_NOT_PARSED": "archive_precedence", "AUDIT_CONTAINER_ORDER_UNQUALIFIED": "archive_precedence",
    "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED": "archive_precedence",
}
AUDIT_INCOMPLETE_CLASSES = frozenset(AUDIT_CLASS_LAYER)


def audit_layers(codes):
    """The layer results that a static audit speaks for: plugin_records_order and archive_precedence, INCOMPLETE when one of the seven global classes names them, else
    COMPLETE. Every other layer is not the audit's to state and is absent, so a promotion built from this alone is refused."""
    found = {AUDIT_CLASS_LAYER[code] for code in codes if isinstance(code, str) and code in AUDIT_CLASS_LAYER}
    return {layer: ("INCOMPLETE" if layer in found else "COMPLETE") for layer in ("plugin_records_order", "archive_precedence")}


def layers_problem(layers):
    """None when every conflict layer is stated and COMPLETE; else the first fixed reason."""
    if not isinstance(layers, dict) or set(layers) != set(CONFLICT_LAYERS):
        return "LAYER_EVIDENCE_MISSING"
    if any(not isinstance(value, str) or value not in LAYER_RESULTS for value in layers.values()):
        return "LAYER_RESULT_UNKNOWN"
    return None if all(layers[name] == "COMPLETE" for name in CONFLICT_LAYERS) else "LAYER_INCOMPLETE"


@dataclass(frozen=True)
class EntryDecision:
    kind: str
    entry: str | None
    capability: str | None
    reason: str

    def record(self):
        """The closed, path-free form that evidence may carry: the exact entry point and the reason (a DEFER names both)."""
        return {"kind": self.kind, "entry": self.entry, "capability": self.capability, "reason": self.reason}


def entry_receipt(entry, capability, run_id, evidence_sha256):
    """The hash-bound record of an owned operation that a PROCEED decision released: the entry, its capability path, the run and the SHA256 of the evidence the operation
    wrote (its journal intent, its marker). A rollback is dispatched only against such a record. None when a field is malformed or the entry is a rollback itself."""
    if (not isinstance(entry, str) or entry not in ENTRY_POINTS or entry in PROTECTIVE_ENTRIES or not isinstance(capability, str) or capability not in ENTRY_POINTS[entry]
            or not _text(run_id, 1, 128) or not _hex(evidence_sha256)):
        return None
    body = {"schema": RECEIPT_SCHEMA, "entry": entry, "capability": capability, "run_id": run_id, "evidence_sha256": evidence_sha256, "decision": "PROCEED"}
    return dict(body, sha256=_sha(_canonical(body)))


def receipt_problem(receipt, capability, run_id):
    """None when `receipt` is a well-formed, self-consistent receipt of a PROCEEDed owned operation that a rollback of `capability` undoes in `run_id`; else a fixed reason."""
    keys = {"schema", "entry", "capability", "run_id", "evidence_sha256", "decision", "sha256"}
    if not isinstance(receipt, dict) or set(receipt) != keys:
        return "ROLLBACK_WITHOUT_RECEIPT"
    try:
        rebuilt = entry_receipt(receipt["entry"], receipt["capability"], receipt["run_id"], receipt["evidence_sha256"])
    except (TypeError, ValueError):
        rebuilt = None
    if rebuilt is None or rebuilt != receipt:
        return "ROLLBACK_RECEIPT_INVALID"
    if receipt["capability"] != capability or receipt["run_id"] != run_id or ROLLBACK_OF.get(capability) != receipt["entry"]:
        return "ROLLBACK_RECEIPT_MISMATCH"
    return None


def _observe(call):
    """(True, value) or (False, None) when the observer raised. An observation that cannot be made is never read as quiet, unchanged or clear."""
    try:
        return True, call()
    except Exception:
        return False, None


def entry_decision(entry, capability, snapshot, *, activity, formal_save, stop, run_id=None, receipt=None, layers=None):
    """The decision immediately before a mutation, a launch or a rollback is dispatched. Order: the pair is listed; the capability path is honoured (policy true, the
    amendment section bound, a matching consent: a disabled path never defers) and the Stop entry is clear, neither for the protective rollback; the evidence the entry
    needs is present (a rollback: the receipt of the owned operation it undoes; a promotion: every layer COMPLETE); owner or modlist activity is absent (DEFER); the
    formal saves are unchanged (HARD_STOP). Activity precedes the save check on purpose: the owner's own play changes their saves and must read as a deferral, not as
    damage. `activity()` is True or False, `stop()` is True or False and `formal_save()` is "UNCHANGED" or "CHANGED"; any other answer or an exception fails closed.
    Only a PROCEED decision may be followed by the dispatch, and nothing here waits, sleeps or retries."""
    def make(kind, reason):
        return EntryDecision(kind, entry if isinstance(entry, str) else None, capability if isinstance(capability, str) else None, reason)
    if not isinstance(entry, str) or entry not in ENTRY_POINTS:
        return make("HARD_STOP", "UNKNOWN_ENTRY_POINT")
    if not isinstance(capability, str) or capability not in ENTRY_POINTS[entry]:
        return make("HARD_STOP", "CAPABILITY_NOT_FOR_ENTRY")
    if not all(callable(call) for call in (activity, formal_save, stop)):
        return make("HARD_STOP", "OBSERVER_MISSING")
    protective = entry in PROTECTIVE_ENTRIES
    if not protective:
        try:
            row = snapshot["code_paths"][capability]
            honoured, reason = row["honoured"] is True, row["reason"]
        except (KeyError, TypeError):
            return make("AUTONOMY_DISABLED", "SNAPSHOT_INVALID")
        if not honoured:
            return make("AUTONOMY_DISABLED", reason if isinstance(reason, str) and reason else "SNAPSHOT_INVALID")
        known, stopped = _observe(stop)
        if not known or type(stopped) is not bool:
            return make("STOPPED", "STOP_UNREADABLE")
        if stopped:
            return make("STOPPED", "STOP_REQUESTED")
    if protective:
        problem = receipt_problem(receipt, capability, run_id)
        if problem is not None:
            return make("HARD_STOP", problem)
    elif entry == "promotion":
        problem = layers_problem(layers)
        if problem is not None:
            return make("HARD_STOP", problem)
    known, active = _observe(activity)
    if not known or type(active) is not bool:
        return make("DEFER", "ACTIVITY_UNKNOWN")
    if active:
        return make("DEFER", "OWNER_ACTIVE")
    known, saves = _observe(formal_save)
    if not known or saves not in FORMAL_SAVE_STATES:
        return make("HARD_STOP", "FORMAL_SAVE_UNKNOWN")
    if saves == "CHANGED":
        return make("HARD_STOP", "FORMAL_SAVE_DELTA")
    return make("PROCEED", "CLEAR")


def guarded_entry(entry, capability, snapshot, dispatch, *, activity, formal_save, stop, run_id=None, receipt=None, layers=None):
    """(decision, result). `dispatch` is called once, right after a PROCEED decision, and never otherwise; a refusal leaves no write, child process, launch or rollback
    and no retry (result is None). An exception of the dispatch is not caught."""
    decision = entry_decision(entry, capability, snapshot, activity=activity, formal_save=formal_save, stop=stop, run_id=run_id, receipt=receipt, layers=layers)
    if decision.kind != "PROCEED":
        return decision, None
    return decision, dispatch()


# ---------------------------------------------------------------- AUTO-S0: the shared lifecycle (PROGRAM.r2.md "Shared lifecycle, authority, and stop semantics")
# Every stage ends in an immutable, hash-bound receipt; a state is entered only from its predecessor, and the receipt names that predecessor's digest. DEFER,
# NEEDS_OWNER_ACTION, RATE_LIMITED, NOT_QUALIFIED, UNKNOWN and HARD_STOP end a run: none has a successor inside it (S6b: the three S6 terminals). A fresh run may follow a
# DEFER or a NEEDS_OWNER_ACTION, a RATE_LIMITED one only after the recorded provider reset, a NOT_QUALIFIED or UNKNOWN one only after the evidence changed (and revalidates
# everything); it never follows a HARD_STOP and never reuses the identity of the run it follows. Unknown is never encoded as zero, false or PASS: a state name, a status or a
# field that is not listed is refused.
LIFECYCLE_STATES = ("PREFLIGHTED", "MACHINE_BOUND", "BASELINE_READY", "CANDIDATES_REVIEWED", "SELECTED_UNSEALED", "TOOLCHAIN_READY", "PLAN_SEALED", "ACQUIRED",
                    "INSTALLED", "ANALYSED", "PATCHED", "GENERATED", "LOCALIZED", "RUNTIME_ACCEPTED", "PROMOTED")
LIFECYCLE_TERMINALS = ("NEEDS_OWNER_ACTION", "DEFER", "RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN", "HARD_STOP")
LIFECYCLE_RECEIPT_SCHEMA = "modops.lifecycle-receipt.v1"
LIFECYCLE_STATUSES = ("COMPLETE", "NOT_REQUIRED")
OWNER_ACTION_FIELDS = ("page", "file", "version", "folder", "expected", "observed")
IDENTITY_TYPES = {"SHA256": 64, "PUBLISHER_DIGEST": 64, "NEXUS_MD5": 32}  # the typed identities of an owner action; a Nexus MD5 is provider identity, never a SHA256
RATE_LIMIT_FIELDS = ("provider", "status", "reset_epoch", "recorded_epoch")
NOT_OBSERVED = "NOT_OBSERVED"


def lifecycle_transition_allowed(current, target):
    """True for the next state in order and for a terminal result from any state that is not itself a terminal; nothing else (no skip, no step back, no exit from a terminal)."""
    if not isinstance(current, str) or not isinstance(target, str):
        return False
    if current in LIFECYCLE_STATES:
        order = LIFECYCLE_STATES.index(current)
        return target in LIFECYCLE_TERMINALS or order + 1 < len(LIFECYCLE_STATES) and target == LIFECYCLE_STATES[order + 1]
    return False


def rate_limit_reset_problem(evidence, now):
    """None when `evidence` is a complete provider rate-limit record whose recorded reset has passed at `now` (epoch seconds); else a fixed reason. A missing or malformed
    reset is never read as passed: the provider's own reset time is the only thing that allows a fresh run after RATE_LIMITED."""
    if (not isinstance(evidence, dict) or set(evidence) != set(RATE_LIMIT_FIELDS) or not _text(evidence["provider"], 1, 256)
            or not _integer(evidence["status"], 100, 599) or not _integer(now, 0, 2**40)):
        return "RATE_LIMIT_EVIDENCE"
    if evidence["reset_epoch"] is None:
        return "RATE_LIMIT_RESET_MISSING"
    if not _integer(evidence["reset_epoch"], 1, 2**40) or not _integer(evidence["recorded_epoch"], 0, 2**40):
        return "RATE_LIMIT_EVIDENCE"
    return None if now >= evidence["reset_epoch"] else "RATE_LIMIT_NOT_RESET"


def evidence_change_problem(previous, current):
    """None when two evidence digests are both valid and differ (new bytes, a new dependency or a new finding); else a fixed reason. NOT_QUALIFIED and UNKNOWN reopen only
    on changed evidence, never on the passage of time or a repeated request."""
    if not _hex(previous) or not _hex(current):
        return "EVIDENCE_DIGEST"
    return "EVIDENCE_UNCHANGED" if previous == current else None


def fresh_run_identity_problem(previous_run_id, previous_trial_id, run_id, trial_id):
    """None when the next run has its own run and trial identity; else SAME_RUN_RETRY. A retry inside the run that ended is never a fresh run."""
    if not all(_text(v, 1, 128) for v in (previous_run_id, previous_trial_id, run_id, trial_id)):
        return "RUN_IDENTITY"
    return "SAME_RUN_RETRY" if run_id == previous_run_id or trial_id == previous_trial_id else None


def fresh_run_may_follow(terminal, *, evidence=None, previous=None, current=None, now=None):
    """A new run (new run and trial identity, everything revalidated, the shared budgets carried) may follow a DEFER or a NEEDS_OWNER_ACTION; a RATE_LIMITED only when
    `evidence` (the provider record) names a reset that has passed at `now`; a NOT_QUALIFIED or UNKNOWN only when the evidence digest `current` differs from `previous`. A
    HARD_STOP, an unknown result and anything else bypass nothing: they allow none."""
    if not isinstance(terminal, str):
        return False
    if terminal in ("DEFER", "NEEDS_OWNER_ACTION"):
        return True
    if terminal == "RATE_LIMITED":
        return rate_limit_reset_problem(evidence, now) is None
    if terminal in ("NOT_QUALIFIED", "UNKNOWN"):
        return evidence_change_problem(previous, current) is None
    return False


def _identity_problem(value, allow_not_observed):
    if allow_not_observed and value == NOT_OBSERVED:
        return None
    if not isinstance(value, dict) or set(value) != {"type", "value"} or not isinstance(value["type"], str) or value["type"] not in IDENTITY_TYPES:
        return "OWNER_ACTION_IDENTITY"
    return None if _match(r"[0-9a-f]{%d}" % IDENTITY_TYPES[value["type"]], value["value"]) else "OWNER_ACTION_IDENTITY"


def owner_action_problem(action):
    """None when `action` names the exact page, file, version and folder of an owner action (credentials, a challenge, a payment, the Nexus free-account download click,
    unresolved third-party rights) with a typed expected identity (SHA256, PUBLISHER_DIGEST or NEXUS_MD5, each of its own exact length: an MD5 is never a SHA256) and a
    typed observed identity or NOT_OBSERVED; else a fixed reason. The owner's action is the only thing a NEEDS_OWNER_ACTION asks for."""
    if not isinstance(action, dict) or set(action) != set(OWNER_ACTION_FIELDS):
        return "OWNER_ACTION_FIELDS"
    if any(not _text(action[name], 1, 2048) for name in OWNER_ACTION_FIELDS[:4]):
        return "OWNER_ACTION_VALUES"
    return _identity_problem(action["expected"], False) or _identity_problem(action["observed"], True)


def lifecycle_receipt(state, run_id, predecessor_sha256, evidence_sha256, status="COMPLETE"):
    """The receipt of one lifecycle state. predecessor_sha256 is None for PREFLIGHTED and the previous receipt's `sha256` for every other state. None when a field is
    malformed or the state is not a lifecycle state."""
    if (not isinstance(state, str) or state not in LIFECYCLE_STATES or not _text(run_id, 1, 128) or not _hex(evidence_sha256)
            or not isinstance(status, str) or status not in LIFECYCLE_STATUSES
            or (state == LIFECYCLE_STATES[0]) != (predecessor_sha256 is None) or (predecessor_sha256 is not None and not _hex(predecessor_sha256))):
        return None
    body = {"schema": LIFECYCLE_RECEIPT_SCHEMA, "state": state, "run_id": run_id, "predecessor_sha256": predecessor_sha256, "evidence_sha256": evidence_sha256, "status": status}
    return dict(body, sha256=_sha(_canonical(body)))


def lifecycle_problem(chain):
    """None when `chain` is a gap-free run of receipts from PREFLIGHTED, each in the legal order, each naming its predecessor's digest, each self-consistent and all of
    one run; else the first fixed reason. A chain may stop at any state (a run that ended), never skip one."""
    if not isinstance(chain, (list, tuple)) or not chain:
        return "LIFECYCLE_EMPTY"
    if len(chain) > len(LIFECYCLE_STATES):  # review S0-2 E8: the last state has no successor, so a receipt beyond it is a forbidden successor, not an index
        return "LIFECYCLE_ORDER"
    previous = None
    for index, receipt in enumerate(chain):
        if not isinstance(receipt, dict) or set(receipt) != {"schema", "state", "run_id", "predecessor_sha256", "evidence_sha256", "status", "sha256"}:
            return "LIFECYCLE_RECEIPT_SHAPE"
        try:
            rebuilt = lifecycle_receipt(receipt["state"], receipt["run_id"], receipt["predecessor_sha256"], receipt["evidence_sha256"], receipt["status"])
        except TypeError:
            rebuilt = None
        if rebuilt is None or rebuilt != receipt:
            return "LIFECYCLE_RECEIPT_INVALID"
        if receipt["state"] != LIFECYCLE_STATES[index]:
            return "LIFECYCLE_ORDER"
        if previous is not None and (receipt["predecessor_sha256"] != previous["sha256"] or receipt["run_id"] != previous["run_id"]):
            return "LIFECYCLE_PREDECESSOR"
        previous = receipt
    return None


# Result schemas of the stages. The stages of the 2026-10-08 pipeline that run an external command return the one command-result document
# (tools/autopilot.py COMMAND_SCHEMA) with an exit code of 0 to 5. Review S0-2 E7: each registers the exact rows that tools/autopilot.py autopilot_outcome can act on, as
# (exit code, row label); the schema is the one command-result schema. The label is the code of the row, not any finding of the report: for a success it is the evidence that
# the success requires (the plan names PLAN_SELECTED, the acquisition ACQUIRED, an install INSTALL_COMPLETE or INSTALL_ALREADY_COMPLETE), for a deferral or a rollback failure
# the cause that the row names. A result in none of these rows, an unknown code beside success evidence included, is HARD_STOP before `classify`. The adapter of every other
# stage registers its (schema, exit code, code) triples in the same reviewed change that adds the stage; until then a stage has none, and any result of it is a HARD_STOP.
COMMAND_RESULT_SCHEMA = "modops.autopilot-command.v1"
COMMAND_STAGES = ("hardware", "plan", "acquire", "install", "install-probe", "audit")
COMMAND_STAGE_ROWS = {
    "hardware": ((0, "HARDWARE_COMPLETE"),),
    "plan": ((0, "PLAN_SELECTED"),),
    "acquire": ((0, "ACQUIRED"), (1, "TOOLS_RUNNING"), (4, "STAGE_DEFER")),
    "install": ((0, "INSTALL_COMPLETE"), (0, "INSTALL_ALREADY_COMPLETE"), (1, "INSTALL_PLAN_STALE"), (1, "INSTALL_TARGET_CHANGED"), (1, "TOOLS_RUNNING"), (4, "STAGE_DEFER"), (5, "ROLLBACK_FAILED")),
    "install-probe": ((0, "INSTALL_ALREADY_COMPLETE"),),
    "audit": ((0, "AUDIT_COMPLETE"), (3, "AUDIT_NEEDS_HUMAN")),
}
STAGE_RESULT_CONTRACTS = {stage: frozenset((COMMAND_RESULT_SCHEMA, exit_code, label) for exit_code, label in COMMAND_STAGE_ROWS[stage]) for stage in COMMAND_STAGES}

# Review S0-3 H3: the codes a SUCCESS report (exit 0, status PASS or SKIPPED) of each command stage may carry. The decisive evidence code of the row is one of them; the others
# are the explicit, reviewed diagnostics (info or warn findings, never an error, an escalation or a human action) that the command itself can add beside it. tools/autopilot.py
# autopilot_outcome holds EVERY report to them (command_report_problem below, review S0-4 K3: the non-causal codes of any row, a refusal and a deferral included), so an unknown
# code beside valid success evidence ends HARD_STOP AUTOPILOT_OUTCOME_UNLISTED. The sets are the closed output of tools/modops.py (tests/test_modops_autonomy_s0.py scans the
# command functions and fails when a command can add a code that is not listed here): a new code is a reviewed change of this table, never an implicit pass.
_PLAN_GAPS = frozenset({
    "ACQUISITION_NOT_AUTHORIZED", "ARTIFACTS_NOT_VERIFIED", "CONFLICTS_NOT_ANALYSED", "RUNTIME_NOT_QUALIFIED", "AUTOMATED_OBSERVATIONS_PROCEDURAL", "CATALOGUE_SYNTHETIC",
    "CATALOGUE_REVIEW_DECLARED", "CATALOGUE_UNREVIEWED", "RUNTIME_DOCUMENTED_ONLY", "RESOURCES_ESTIMATED", "ZH_TW_INCOMPLETE", "TARGET_NOT_INSPECTED", "TARGET_NOT_EMPTY",
    "TARGET_NAME_COLLISION",
    # the gap codes of the bound automated catalogue (tools/autonomy_synth.py): the closed set it can write
    "CATALOGUE_AUTOMATED_POLICY", "QUALITY_UNASSESSED", "DEPENDENCIES_AUTHOR_DECLARED", "DEPENDENCIES_MASTERS_ONLY", "RUNTIME_HEADER_CHECKED_ONLY", "RESOURCES_CONTENT_BYTES",
    "ROUTE_OWNER_SUPPLIED", "SOURCE_UNVERIFIED", "LOD_GRASS_UNMODELLED"})
# INSTALL_CHECK_ONLY and INSTALL_RECOVERY_PENDING are the two install codes that autopilot_outcome refuses on their own (a check-only run installed nothing, a pending recovery is
# unfinished work): they are deliberately not diagnostics.
_INSTALL_CODES = frozenset({
    "INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE", "INSTALL_ID", "INSTALL_MAPPING", "INSTALL_RECOVERED", "INSTALL_STAGED", "FOMOD_PICK",
    "INSTALL_ATTEMPT_ABANDONED", "INSTALL_COMMIT_UNRECORDED", "INSTALL_LOCK_LEFT", "INSTALL_LOCK_PRESENT", "INSTALL_ROLLBACK_LEFTOVER",
    "INSTALL_STATE_UNKNOWN_ENTRY", "INSTALL_WORK_KEPT", "INSTALL_WORK_LEFT",
    # the open gaps of the install receipt (tools/modops.py ni_gaps)
    "RUNTIME_NOT_QUALIFIED", "CONFLICTS_NOT_ANALYSED", "GENERATORS_NOT_RUN", "ZH_TW_NOT_VERIFIED", "PROFILE_NOT_PROMOTED", "MO2_REWRITES_LISTS", "CATALOGUE_REVIEW_DECLARED",
    "HASH_IS_NOT_AUTHENTICITY", "PROFILE_INI_NOT_SEEDED", "SKSE_NOT_PROVEN", "SKSE_VERDICT_RUNTIME"})
COMMAND_STAGE_DIAGNOSTICS = {
    "hardware": frozenset(),
    "plan": frozenset({"PLAN_SELECTED"}) | _PLAN_GAPS,
    "acquire": frozenset({"ACQUIRED", "ACQUIRE_LOCAL_AVAILABLE", "ACQUIRE_WOULD_FETCH", "ACQUIRE_STALE_PARTIAL", "LOCAL_HASH_MISMATCH", "LOCAL_OVERSIZE"}),
    "install": _INSTALL_CODES,
    "install-probe": _INSTALL_CODES,
    "audit": frozenset({"AUDIT_ATTEMPT_ABANDONED", "AUDIT_COMMIT_UNRECORDED", "AUDIT_CONTAINER_ENTRIES_TRUNCATED", "AUDIT_FACTS_DIFFER", "AUDIT_FOREIGN_SUFFIX",
                        "AUDIT_JOURNAL_TORN", "AUDIT_OVERLAPS_TRUNCATED", "AUDIT_RECOVERY_UNREFERENCED", "AUDIT_STATE_UNKNOWN_ENTRY",
                        "AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "AUDIT_RECORD_ORDER_UNQUALIFIED", "AUDIT_RECORD_ORIGIN_GAPS", "AUDIT_RECORDS_NOT_ANALYSED",
                        "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_CONTAINER_ORDER_UNQUALIFIED", "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED",
                        # review S0-6 L4: _AuditNotes.close adds this warning when one code has more than AUDIT_SHOWN cases (a diagnostic of a large audit, never a human action)
                        "AUDIT_FINDINGS_TRUNCATED"}),
}
assert set(COMMAND_STAGE_DIAGNOSTICS) == set(COMMAND_STAGES)

# Review S0-4 K3: the contract of every row of COMMAND_STAGE_ROWS for the report that falls in it, checked by tools/autopilot.py autopilot_outcome BEFORE the row's own handling
# (command_report_problem). A report is within its row when (a) every CAUSAL code of it (an error finding, a finding escalated to DEFER or ROLLBACK_FAILED, a human action) is a
# causal code the row names here, and (b) every other code of it is a listed diagnostic of the stage (COMMAND_STAGE_DIAGNOSTICS). Any other code, beside valid success evidence
# or beside a refusal, a deferral or an incomplete audit alike, is HARD_STOP AUTOPILOT_OUTCOME_UNLISTED. A success row has no causal code (a PASS or SKIPPED report has none by
# construction). TOOLS_RUNNING and the two stale-input rows are exactly their one code. The deferral rows name the transport deferrals of the acquirer (tools/modops.py
# _AcqStop with the status DEFER: the install stage meets them through its pinned 7-Zip download; only an acquisition has a provider that an earlier refusal halted). The audit
# row names the codes the audit emits as human actions (review S0-5 L3, below). ROLLBACK_FAILED is not validated here: it is the
# stronger outcome and an unknown code beside it never downgrades it (as a safety fact, which autopilot_outcome checks first, never is). tests/test_modops_autonomy_s0.py scans
# the sources and fails when a command can raise a code that this table does not list: a new code is a reviewed change of the table.
_TRANSPORT_DEFER_CODES = frozenset({"ACQUIRE_DEADLINE", "ACQUIRE_DNS", "ACQUIRE_HTTP", "ACQUIRE_NETWORK", "ACQUIRE_RATE_LIMITED", "ACQUIRE_TRUNCATED"})
# Review S0-5 L3: the human-action vocabulary of the audit is exactly its producers on the audit command's paths in tools/modops.py and tools/container_layer.py: a Report.human(...)
# call (directly, through _AuditNotes.human and its close, through the profile audit's local wrapper, or through the container layer's notes) and a ModopsError or ni_fail raised
# with the status NEEDS_HUMAN. An audit failure (an error finding, status FAIL: AUDIT_STATE_INVALID, AUDIT_ATTEMPT_UNRESOLVED and the rest of its integrity and input
# refusals) is never a human action, and a diagnostic-only code (COMMAND_STAGE_DIAGNOSTICS) is not one either: a NEEDS_HUMAN report that carries such a code as a human action is
# not a report the audit makes and is HARD_STOP AUTOPILOT_OUTCOME_UNLISTED. The two AUTONOMY_ codes are the automated-review gate that the audit command meets before it reads a
# receipt (automated_audit_context, automated_plan_context). tests/test_modops_autonomy_s0.py scans these producers and fails in both directions: a producer that emits an unlisted
# human code, and a listed code that has no human producer.
AUDIT_HUMAN_CODES = frozenset({
    "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_CONTAINER_AMBIGUOUS", "AUDIT_CONTAINER_DIFFERS", "AUDIT_CONTAINER_INI_UNREADABLE", "AUDIT_CONTAINER_LIMIT", "AUDIT_CONTAINER_NAME_CLASH",
    "AUDIT_CONTAINER_NOT_COMPARED", "AUDIT_CONTAINER_ORDER_UNQUALIFIED", "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED", "AUDIT_CONTAINER_UNRESOLVED", "AUDIT_CONTAINER_UNSUPPORTED",
    "AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH", "AUDIT_META_REWRITTEN", "AUDIT_MO2_PATHS_CUSTOM", "AUDIT_OVERWRITE_ACTIVE", "AUDIT_PROFILE_UNKNOWN_ENTRY",
    "AUDIT_PROFILE_UNMANAGED", "AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_RECORD_ORDER_UNQUALIFIED", "AUDIT_RECORD_ORIGIN_GAPS", "AUDIT_RECORD_SEMANTICS_NOT_ANALYSED",
    "AUTONOMY_DISABLED", "AUTONOMY_POLICY_MISMATCH"})
COMMAND_ROW_CAUSAL = {
    ("hardware", "HARDWARE_COMPLETE"): frozenset(),
    ("plan", "PLAN_SELECTED"): frozenset(),
    ("acquire", "ACQUIRED"): frozenset(),
    ("acquire", "TOOLS_RUNNING"): frozenset({"TOOLS_RUNNING"}),
    ("acquire", "STAGE_DEFER"): _TRANSPORT_DEFER_CODES | {"ACQUIRE_PROVIDER_HALTED"},
    ("install", "INSTALL_COMPLETE"): frozenset(),
    ("install", "INSTALL_ALREADY_COMPLETE"): frozenset(),
    ("install", "INSTALL_PLAN_STALE"): frozenset({"INSTALL_PLAN_STALE"}),
    ("install", "INSTALL_TARGET_CHANGED"): frozenset({"INSTALL_TARGET_CHANGED"}),
    ("install", "TOOLS_RUNNING"): frozenset({"TOOLS_RUNNING"}),
    ("install", "STAGE_DEFER"): _TRANSPORT_DEFER_CODES,
    ("install", "ROLLBACK_FAILED"): None,
    ("install-probe", "INSTALL_ALREADY_COMPLETE"): frozenset(),
    ("audit", "AUDIT_COMPLETE"): frozenset(),
    ("audit", "AUDIT_NEEDS_HUMAN"): AUDIT_HUMAN_CODES,
}
assert set(COMMAND_ROW_CAUSAL) == {(stage, label) for stage in COMMAND_STAGES for _, label in COMMAND_STAGE_ROWS[stage]}


def command_report_problem(stage, row, causal, codes):
    """The sorted codes of one command report that lie outside the contract of its row (COMMAND_ROW_CAUSAL, COMMAND_STAGE_DIAGNOSTICS), () when it is within it, None when the
    row has no contract to check (no row, or ROLLBACK_FAILED, which keeps precedence)."""
    key = (stage, row)
    if key not in COMMAND_ROW_CAUSAL or COMMAND_ROW_CAUSAL[key] is None:
        return None
    allowed, causal = COMMAND_ROW_CAUSAL[key], set(causal)
    return tuple(sorted({c for c in causal if c not in allowed} | {c for c in codes if c not in causal and c not in COMMAND_STAGE_DIAGNOSTICS[stage]}))


def adjudicate_stage_result(stage, result, contracts=None):
    """Before `classify`: a result is classified only when its stage lists exactly its (schema, exit code, code) triple and every field has its closed type. Anything else,
    an exit code of 0 and a code beside valid success evidence included, is HARD_STOP UNKNOWN_RESULT_SCHEMA. No code stands for another: there is no wildcard."""
    table = STAGE_RESULT_CONTRACTS if contracts is None else contracts
    try:
        if not _text(stage, 1, 64) or not isinstance(result, dict) or set(result) != {"schema", "exit_code", "code", "mods", "facts"}:
            return Verdict("HARD_STOP", None, "UNKNOWN_RESULT_SCHEMA")
        schema, exit_code, code = result["schema"], result["exit_code"], result["code"]
        allowed = table.get(stage) if isinstance(table, dict) else None
        if (not isinstance(allowed, frozenset) or not isinstance(schema, str) or not isinstance(exit_code, int) or isinstance(exit_code, bool)
                or not (code is None or isinstance(code, str)) or (schema, exit_code, code) not in allowed):
            return Verdict("HARD_STOP", None, "UNKNOWN_RESULT_SCHEMA")
        return classify(Outcome(stage, exit_code, code, result["mods"], result["facts"]))
    except TypeError:
        return Verdict("HARD_STOP", None, "UNKNOWN_RESULT_SCHEMA")


# Stop ownership (amendment 2026-10-24 and OWNER-DECISION-11; review S0-2 E1). The kill switch is the owner's: every Stop press is the owner's, and until the reviewed
# controller-action route exists (a later slice) no record and no file can make a press the controller's. The controller never clears a Stop. The owner's words stay in
# private evidence and in the request the controller writes; the code holds their SHA256 only, and tools/Launcher/DelegatedRoute.cs repeats the digest
# (tests/test_modops_autonomy_s0.py pins the two copies to each other).
STOP_ORIGINS = ("owner",)
DECISION_11_ID = "OWNER-DECISION-11"
DECISION_11_QUOTE_SHA256 = "b465990a412407ef69ddd160248bd100e25e21c948c1b377dfe398129f751494"


def stop_clear_decision(origins, evidence_quote):
    """(allowed, reason) for a clear of the pending Stop by the controller: never allowed. Every origin is the owner's (an unknown origin, a missing one or an origin claimed
    by a file included) and no word, the decision-11 words included, clears an owner-origin Stop."""
    return False, "OWNER_ORIGIN_STOP"


class ExclusionLedger:
    """Monotonic single-writer ledger. self_sha256 is corruption detection, not authentication."""
    def __init__(self, path, *, dependents, category_of, required_categories, cap):
        _require(isinstance(category_of, dict) and all(isinstance(k, str) and isinstance(v, str)
                                                     for k, v in category_of.items()), "category_of types")
        _require(isinstance(dependents, dict) and all(isinstance(k, str) and isinstance(v, frozenset) and
                 all(isinstance(m, str) for m in v) for k, v in dependents.items()), "dependents types")
        _require(isinstance(required_categories, frozenset) and all(isinstance(v, str) for v in required_categories),
                 "required_categories types")
        _require(_integer(cap, *CAP_RANGES["exclusions"]), "cap")
        _require(set(dependents) <= set(category_of) and all(v <= set(category_of) for v in dependents.values()),
                 "unknown dependent")
        _require(required_categories <= set(category_of.values()), "unknown required category")
        self.path = Path(path)
        self._dependents, self._categories = dict(dependents), dict(category_of)
        self._required, self._cap = required_categories, cap
        self.inputs_sha256 = _sha(_canonical({"category_of": category_of,
            "dependents": {k: sorted(v) for k, v in dependents.items()}, "required_categories": sorted(required_categories)}))
        self._entries = []
        try:
            raw = _read(self.path, 4 << 20)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            raise LedgerCorrupt("ledger unreadable or oversized") from exc
        try:
            doc = _decode(raw)
            _object(doc, ("schema", "inputs_sha256", "entries", "self_sha256"), "ledger")
            _require(doc["schema"] == LEDGER_SCHEMA, "ledger schema")
            _require(doc["inputs_sha256"] == self.inputs_sha256, "ledger inputs mismatch")
            expected = _sha(_canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
            _require(doc["self_sha256"] == expected, "ledger checksum mismatch")
            self._validate_entries(doc["entries"])
            self._entries = doc["entries"]
        except (ValueError, TypeError, RecursionError) as exc:
            raise LedgerCorrupt("invalid ledger: " + str(exc)) from exc

    def _validate_entries(self, entries):
        _list(entries, 0, self._cap, "ledger entries")
        seen, roots = set(), set()
        for seq, row in enumerate(entries):
            _object(row, ("mod", "reason", "cascaded_from", "seq"), "ledger entry")
            mod, reason, parent = row["mod"], row["reason"], row["cascaded_from"]
            _require(isinstance(mod, str) and mod in self._categories and mod not in seen, "unknown or duplicate mod")
            _require(_text(reason, 1, 500), "ledger reason")
            _require(_integer(row["seq"], seq, seq), "ledger seq")
            _require(parent is None or isinstance(parent, str) and parent in roots, "cascade must name an earlier root")
            if parent is None:
                roots.add(mod)
            else:
                _require(reason == "cascade:" + parent, "cascade reason")
            seen.add(mod)
        _require(all(self._dependents.get(mod, frozenset()) <= seen for mod in seen), "broken dependent closure")

    def _document(self, entries):
        return {"schema": LEDGER_SCHEMA, "inputs_sha256": self.inputs_sha256, "entries": entries}

    def ledger_digest(self):
        return _sha(_canonical(self._document(self._entries))), len(self._entries)

    def _write(self, entries):
        doc = self._document(entries)
        doc["self_sha256"] = _sha(_canonical(doc))
        raw = _canonical(doc)
        _require(len(raw) <= 4 << 20, "ledger exceeds size limit")
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="wb", dir=self.path.parent, prefix=self.path.name + ".", suffix=".tmp",
                                             delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass  # preserve the original write error; a failed temporary is not a ledger

    def exclude(self, mod, reason):
        excluded = {row["mod"] for row in self._entries}
        _require(isinstance(mod, str) and mod in self._categories, "unknown mod")
        _require(mod not in excluded, "direct re-exclusion")
        _require(_text(reason, 1, 500), "reason must have 1..500 characters")
        closure, pending = {mod}, [mod]
        while pending:
            current = pending.pop()
            for child in self._dependents.get(current, frozenset()) - excluded - closure:
                closure.add(child)
                pending.append(child)
        if len(excluded) + len(closure) > self._cap:
            raise CapReached("exclusion cap includes the cascade")
        added = [mod] + sorted(closure - {mod})
        entries = self._entries + [{"mod": name, "reason": reason if name == mod else "cascade:" + mod,
                                    "cascaded_from": None if name == mod else mod, "seq": len(self._entries) + i}
                                   for i, name in enumerate(added)]
        self._validate_entries(entries)
        self._write(entries)
        self._entries = entries  # only after os.replace succeeded
        return added

    def status(self):
        remaining = set(self._categories) - {row["mod"] for row in self._entries}
        if not remaining:
            return "NOTHING_ELIGIBLE"
        if self._required - {self._categories[mod] for mod in remaining}:
            return "COVERAGE_LOST"
        return "OK"


if __name__ == "__main__":
    raise SystemExit(main())
