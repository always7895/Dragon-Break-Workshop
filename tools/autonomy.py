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
LEDGER_SCHEMA = "modops.autonomy-exclusions.v1"
CODE_CONSENTS = {"autopilot": "autopilot", "automated_review": "autopilot",
                 "network_capture": "network_capture", "observed_launch": "observed_launch",
                 "localization_admission": "localization_admission"}
# gfx (G4a, r5 6.2 (1)): a Scaleform library is code like swf; a code change that only refuses more, whatever the owner decides on the font route.
CODE_EXTENSIONS = frozenset("dll exe com cmd bat ps1 vbs js py jar msi scr pex psc swf gfx 7z zip rar".split())
CAP_RANGES = {"attempts": (1, 50), "exclusions": (1, 500), "stage_wall_seconds": (60, 86400),
              "download_bytes": (1, 2**40), "disk_bytes": (1, 2**42), "nexus_requests": (1, 2000),
              "network_requests": (1, 20000), "network_bytes": (1, 2**40)}
# S3a: the optional policy key system_one holds the gates of the System-One questions (tools/system_one.py reads them).
# G4a (r5 3.2, 3.3): the approved amendment-section digests, pinned in code. Set by the G4a enable (2026-10-20) to the digest of the section
# that holds the personal-use clause; were it empty, personal_use_admitted would never be true and the whole localization feature would be inert.
PERSONAL_USE_AMENDMENT_SHA256 = frozenset({"cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e", "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"})   # the G4a section, then the section that adds the font item (G4FA, 2026-10-20)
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
    "autopilot": "I allow Skyrim-ModOps to run the automatic pipeline (automated-policy candidate review, planning, acquisition, installation and audit) into a new disposable trial profile only, without asking me at each step. Acquisition uses only GitHub files whose bytes match their published SHA256 digest, Nexus files that are already downloaded or that my Premium account can download through its API key, or archives that I put into its downloads folder myself from any mod site; Nexus files are quarantined, matched to the planned mod and file by Nexus (an identity check, not a cryptographic integrity proof) and hashed before use; an archive I supplied myself is quarantined and identified only by its SHA256 (with the source named in its MO2 .meta file when there is one), which proves neither who published it nor that it is genuine, and it counts as downloaded by me for my personal use. Automated review never claims human review or measured quality. It never changes my formal profile or saves, never promotes, merges or releases, and never enters credentials.",
    "network_capture": "I allow Skyrim-ModOps to fetch public author pages and API facts (GitHub, Nexus) for candidate discovery and rights checks within the configured request and byte caps, without asking me at each fetch. It never signs in, solves challenges or buys anything.",
    "observed_launch": "I allow Skyrim-ModOps to launch Skyrim through Mod Organizer 2 for automated code-signal checks, without asking me at each launch, only on a disposable trial profile that its automatic pipeline created and only in the separate MO2 instance I marked for it, never in my own MO2 instance or on my formal profile. It re-hashes my formal saves before and after each launch and never changes them. It starts the launch right after the install and audit and does not wait for me to stop using the keyboard or mouse. It does not start a launch while I am using Skyrim or MO2, while my session is locked or while Steam is not running; in those cases it ends that run as deferred instead, does not reuse the install, and never starts Steam. Once the game has started it runs in front of my desktop for about two minutes and takes no screenshots; keyboard or mouse input during those minutes ends an otherwise clean run as deferred; any Steam process started during the launch is closed with the game. Before each launch it copies the marked instance's own MO2 files that MO2 or the game may change (such as ModOrganizer.ini and logs); afterwards, only when the launch ended cleanly, it restores them and deletes new files in overwrite, logs, webcache and crash dumps, keeping bounded copies of new logs and crash dumps as evidence. After a crash, a regression, a protection failure, malformed evidence or an unknown outcome it restores and deletes nothing, keeps the evidence, and the marked instance stays blocked until I run the restore. It does not restore the launched trial profile, which keeps its new saves and settings; MO2 and the game rewrite its lists and INI files at each launch. Saves of disposable trial profiles in the marked instance are not covered by my formal-save baseline (exemption rule v1, SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6). Each launch also lets SKSE and its plugins write files, such as their logs and data, in my My Games SKSE folder, which it does not check for changes or restore; after each launch attempt it keeps bounded copies of the files written at that folder's top level since the attempt began, even by a game I started myself, as evidence. It does not restore files outside the marked instance: if the launch changed my Skyrim INI files in My Games, Mod Organizer registry settings or MO2's application data, it stops and leaves them to me. If the restore fails or is interrupted, including when I confirm closing the launcher while it owns a launch (which kills MO2 and Skyrim; closing a restored or unknown-ownership session neither kills nor adopts it) or the PC shuts down or crashes, the marked instance stays blocked until I run the restore. If only the launcher is killed, the launch may continue in the background, and the restore refuses until it has ended. MO2, Steam and the game may use the network outside the toolkit's network budget. It reports code signals only, never a PASS.",
    # G4a (r5 3.5, owner decision 2026-10-19): machine translations made only by the local loopback model, for the owner's personal use. A grant under the earlier text reads CONSENT_STATEMENT_CHANGED.
    # G4FA (DESIGN-G4FA r5 3.1): the statement also discloses the font-library SWF files a policy font row lists by exact SHA256 (one with a pinned, unanalysed ActionScript stub); a G4a-era grant reads CONSENT_STATEMENT_CHANGED.
    "localization_admission": "I allow Skyrim-ModOps to add machine translations made only by the local loopback model into the disposable trial profile, for my own personal non-commercial use, without the permission of the mod authors. They are never shared, committed or exported, are labelled QUALITY_UNVERIFIED, and are not linguistically reviewed. It may also install, in that profile only, the font-library SWF files that my policy lists by their exact SHA256, including one file whose pinned ActionScript font stub is not analysed.",
}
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
FONT_ROUTE_AMENDMENT_SHA256 = frozenset({"85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"})
FONT_CLAUSE_SHA256 = "65462ff54fd244125b78916b47453da6852926ba13e0b35db8b71a69bc85cbf0"   # the reviewed font item (DESIGN-G4FA r5 3, `block-r5.out`)
FONT_CLAUSE_LENGTH = 5015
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


def font_gate_open(snapshot, policy_raw, policy, launch=False):
    """True only in a non-launch run in which personal_use_admitted holds (the clause, the right, the consent) and the bound amendment section is a font-route
    one; anything malformed is False and this never raises. A launch-requested run keeps every SWF CODE_CONTENT."""
    try:
        if launch or not personal_use_admitted(snapshot, policy_raw, policy):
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
              "consent_reason": "CONSENT_PATH_UNRESOLVED", "consents": {}}
    reason = "CONSENT_PATH_UNRESOLVED"
    data = None
    if path is not None:
        try:
            raw = _read(path, 64 << 10)
            candidate = _decode(raw)
            _object(candidate, ("schema", "consents"), "consent")
            _require(candidate["schema"] == CONSENT_SCHEMA, "consent schema")
            consents = candidate["consents"]
            _require(isinstance(consents, dict) and set(consents) <= set(CONSENT_STATEMENTS), "consent names")
            for row in consents.values():
                _object(row, ("granted", "statement_sha256", "at"), "consent entry")
                _require(isinstance(row["granted"], bool) and _hex(row["statement_sha256"]) and _text(row["at"], 1, 64),
                         "consent entry values")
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
    for name, statement in CONSENT_STATEMENTS.items():
        row = data["consents"].get(name) if data is not None else None
        state = reason if data is None else "CONSENT_ABSENT"
        if row is not None:
            state = ("CONSENT_STATEMENT_CHANGED" if row["statement_sha256"] != _sha(statement.encode("utf-8")) else
                     "CONSENT_GRANTED" if row["granted"] is True else "CONSENT_NOT_GRANTED")
        result["consents"][name] = {"granted": state == "CONSENT_GRANTED", "reason": state}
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
                                     for name, text in CONSENT_STATEMENTS.items()}}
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
    result["code_paths"] = {}
    for name, consent in CODE_CONSENTS.items():
        configured = policy["code_paths"][name] if policy is not None else False
        state = result["consents"][consent]
        reason = (result["policy_error"]["code"] if policy is None else
                  result["amendment_reason"] if not result["amendment_bound"] else
                  "CODE_PATH_DISABLED" if not configured else state["reason"] if not state["granted"] else "ENABLED")
        result["code_paths"][name] = {"configured": configured, "honoured": reason == "ENABLED", "reason": reason}
    count = sum(row["honoured"] for row in result["code_paths"].values())
    result["autonomy"] = "ENABLED" if count == len(CODE_CONSENTS) else "PARTIAL" if count else "DISABLED"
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
