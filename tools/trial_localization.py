"""Receipt-bound localization queues and isolated overlays; never import into a live trial.

Queue export is not translation approval or whole-modlist language coverage. Only receipt-known
winning Interface/Translations/*_english.txt files with bound modification/translation rights enter
translation. Existing translators remain responsible for endpoint/account/tool-use safeguards.

Optional, explicitly requested (--binary-strings with a closed --string-source-encoding): receipt-known plugin string
tables (<plugin>_english.STRINGS/DLSTRINGS/ILSTRINGS) from loose files or from the plugin's own BSA, through
tools/localization_binary.py. Those queues and artifacts use distinct v2 schemas; the loose v1 path is unchanged. No plugin
record, script, font or archive is rewritten, and a packed table is never treated as a known loose winner.

Optional, explicitly requested (--inline-plugin-text with a closed --string-source-encoding; exclusive with --binary-strings):
the allowlisted inline text fields of receipt-known, active, non-localized plugins, through tools/localization_inline.py. Those
queues and artifacts use distinct v3 schemas: a translated plugin is a same-name private overlay (never an in-place edit of a
source, never a new patch plugin). The v1 loose path and the v2 string-table path are unchanged.
Optionally, repeated --inline-plugin NAME (only with --inline-plugin-text) names the exact active receipt-known plugins to read; without it every
eligible plugin is processed as before. The names are 1-128 distinct ASCII plugin file names, frozen as the canonical (lowercase, sorted) list
option inline_plugins of the v3 options; omitting it keeps the exact earlier options. The whole trial audit and the name-ambiguity check run
before the selector is applied; an unknown or inactive name refuses the run; every unselected plugin is neither read nor translated and is
listed in the inline gap INLINE_PLUGIN_NOT_SELECTED. No limit changes: the 10,000-row queue bound still applies to the selected rows. A selected
run is a deliberate partial-language run, never full-list coverage, rights review, installation or runtime acceptance.

Optional, explicitly requested (--font-selection <JSON>, usable with any of the above): a static code-table inspection by tools/font_coverage.py of the
font aliases of ONE named receipt-known fontconfig. Config/library winners are loose files by receipt priority or, with --packed-interface,
may be packed providers resolved by the runtime-unqualified model only when no loose copy exists, the model outcome is resolved, the archive
is not base-master-named and codec limits are met. The frozen selection, winners and inspector bytes are pinned into the queue and artifact
manifests and rechecked before any publication; export reports advisory SOURCE-corpus membership and build binds the exact accepted translated
rows. Membership only: never glyph shapes, rendering, the game's real font selection, text-to-alias mapping or language acceptance, and nothing
here acquires, rewrites or installs a font. Without --font-selection every path behaves exactly as before.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import io
import json
import os
import re
import stat
import struct
import zipfile
from pathlib import Path, PurePosixPath
import shutil

QUEUE = "modops.trial-localization-queue.v1"
ARTIFACT = "modops.trial-localization-artifact.v1"
QUEUE_V2 = "modops.trial-localization-queue.v2"
ARTIFACT_V2 = "modops.trial-localization-artifact.v2"
QUEUE_V3 = "modops.trial-localization-queue.v3"
ARTIFACT_V3 = "modops.trial-localization-artifact.v3"
QUEUE_V4 = "modops.trial-localization-queue.v4"
ARTIFACT_V4 = "modops.trial-localization-artifact.v4"
LIMIT = 16 << 20
FILE_LIMIT = 1 << 20
MAX_ROWS = 10000
MAX_FILES = 256
MAX_CONTAINERS = 4096          # listed archives
MAX_SCANNED = 512              # plugin-owned archives whose metadata is read
MAX_BINARY_GAPS = 512
INLINE_RETAIN_LIMIT = 64 << 20   # source plugin bytes kept for the translated plugins of one run
INLINE_GAP_NAMES = 64            # plugin names listed per aggregated inline gap
INLINE_SELECT_MAX = 128          # explicitly selected plugins per inline run
INLINE_SELECT_NAME_MAX = 255     # ASCII characters of one selected plugin file name
INLINE_SELECT_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
INLINE_SELECT_DEVICE = re.compile(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$) *(\..*)?")
TEXTURES_SUFFIX = " - Textures"  # compared only after api.name_key, never as raw text
MAX_ESCAPED = 8192

# the runtime-unqualified archive precedence model: optional string-table tie-breaker and packed Interface translation sources
PACKED_MODEL_ALLOWANCE = 4 << 40
PACKED_MODEL_COMPARE = 64 << 20
PACKED_MODEL_ENTRIES = 10000
PACKED_MODEL_ID = "skyrim-se-archive-precedence.v1"


# ---------------------------------------------------------------- G4a: the owner's personal-use basis (DESIGN-G4 r5 3.3, 3.4)
# The only thing that lets an `unknown` modify/translate right queue a table is this basis. It is true only while ALL of these hold: the automated mode
# (--facts), the exact v1 loose mode, a fresh autonomy status that admits it (autonomy.personal_use_admitted), and an in-process token that only the
# autopilot's LocalizeAdapter sets. The token travels in a ContextVar, never in an environment variable, file, argument or parser option, so a hand-made
# or cloud-made --translated file given on a command line can never build anything under it.
PERSONAL_BASIS = "OWNER_PERSONAL_USE"
PERSONAL_LABEL = "QUALITY_UNVERIFIED"
_TOKEN = contextvars.ContextVar("modops_localize_token", default=None)
SKIPPABLE_TABLE_CODES = ("ENCODING", "TABLE_SHAPE", "TABLE_KEY")   # decode refusals that the automated export records as a gap instead of failing


@contextlib.contextmanager
def localize_token(token):
    """Set the in-process token for the duration of one adapter call; reset in `finally` on every exit path."""
    handle = _TOKEN.set(token)
    try:
        yield
    finally:
        _TOKEN.reset(handle)


class TableRefused(Exception):
    """Internal: under the personal basis one third-party table is skipped and recorded as a gap TABLE_REFUSED:<code>, never a failure of the run."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def token_shape_ok(token):
    """The token the adapter sets: closed keys, hex digests, bounded parts. Anything else grants no basis."""
    hexed = lambda v: isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) is not None
    if not isinstance(token, dict) or set(token) != {"run", "policy_sha256", "consent_sha256", "sidecar", "parts", "translated_sha256"}:
        return False
    if (not isinstance(token["run"], str) or not token["run"] or not hexed(token["policy_sha256"]) or not hexed(token["consent_sha256"]) or
            not (token["translated_sha256"] is None or hexed(token["translated_sha256"])) or not isinstance(token["sidecar"], dict) or
            not isinstance(token["parts"], list) or len(token["parts"]) > MAX_FILES):
        return False
    return all(isinstance(p, dict) and set(p) == {"name", "sha256", "lines"} and isinstance(p["name"], str) and hexed(p["sha256"]) and
               type(p["lines"]) is int and 0 <= p["lines"] <= MAX_ROWS for p in token["parts"])


def git_tree_problem(path):
    """None, or why `path` (a run folder or --out-root) may not hold machine-translated output (r5 7.1): after resolving links and junctions it or any ancestor holds a
    .git entry (a file or a directory), or it lies in the toolkit checkout. Both the given and the resolved spelling are walked; an unresolvable path is refused."""
    spelled = Path(os.path.abspath(path))
    try:
        resolved = Path(os.path.realpath(spelled))
    except (OSError, ValueError):
        return "UNRESOLVABLE"
    checkout = Path(__file__).resolve().parents[1]
    for candidate in dict.fromkeys((resolved, spelled)):
        for folder in (candidate, *candidate.parents):
            try:
                if os.path.lexists(folder / ".git"):
                    return "GIT_ENTRY"
            except OSError:
                return "UNINSPECTABLE"
    if resolved == checkout or checkout in resolved.parents:
        return "CHECKOUT"
    return None


def personal_context(api, args, options):
    """None unless every precondition of the basis holds right now; otherwise {"inputs": the hashes that go into queue inputs and are recomputed at build,
    "token": the adapter's token}. Never raises for a missing precondition (the caller then simply has no basis)."""
    token = _TOKEN.get()
    if (token is None or not token_shape_ok(token) or not getattr(args, "facts", None) or options is not None or getattr(args, "package", False) or
            not (getattr(args, "cmd", None) in ("export-trial-localization", "build-trial-localization"))):
        return None
    autonomy = api.toolkit_sibling("autonomy")
    try:
        snapshot = autonomy.status()
        raw, policy = autonomy.load_policy(Path(autonomy.__file__).resolve().parents[1] / autonomy.POLICY_PATH)
    except (autonomy.AutonomyPolicyError, OSError, ValueError, KeyError, TypeError):
        return None
    if not autonomy.personal_use_admitted(snapshot, raw, policy):
        return None
    if snapshot.get("policy_sha256") != token["policy_sha256"] or snapshot.get("consent_sha256") != token["consent_sha256"]:
        return None
    return {"inputs": {"basis": PERSONAL_BASIS, "flag": True, "policy_sha256": snapshot["policy_sha256"], "consent_sha256": snapshot["consent_sha256"],
                       "amendment_section_sha256": snapshot["amendment_section_sha256"]}, "token": token}


def check_assembly(api, token, translated):
    """The build recomputes the assembly of the translate stage's part files: the translated bytes must hash to the token's assembly digest and split, in order,
    into exactly the parts the run's Artifacts recorded at write time (their recorded digests, not a re-read of anything the build could be handed)."""
    if token["translated_sha256"] != hashlib.sha256(translated).hexdigest():
        fail(api, "TRANSLATION_RIGHTS_UNRESOLVED", "the translated rows are not the assembly of the translate stage's recorded part files", "NEEDS_HUMAN")
    lines = translated.splitlines(keepends=True)
    index = 0
    for part in token["parts"]:
        chunk = b"".join(lines[index:index + part["lines"]])
        if len(lines[index:index + part["lines"]]) != part["lines"] or hashlib.sha256(chunk).hexdigest() != part["sha256"]:
            fail(api, "TRANSLATION_RIGHTS_UNRESOLVED", "a translated part differs from the one the translate stage recorded", "NEEDS_HUMAN")
        index += part["lines"]
    if index != len(lines):
        fail(api, "TRANSLATION_RIGHTS_UNRESOLVED", "the translated rows hold lines that no recorded part has", "NEEDS_HUMAN")


def fail(api, code, text, status="FAIL"):
    raise api.ModopsError("TRIAL_LOCALIZATION_" + code, text, status)


def destinations(api, args):
    extra, protected = [], []
    if getattr(args, "queue_root", None):
        extra.extend(("queue_root", "translated"))
        protected.append(("source localization queue", Path(args.queue_root)))
    if getattr(args, "font_selection", None):
        extra.append("font_selection")  # the explicit selection file is protected like every other named input
    output_guard(api, args, extra, protected)
    args.record_overrides = False


def output_guard(api, args, extra_inputs=(), extra_roots=()):
    for key, high in (("max_files", 100000000), ("max_hash_mib", api.NEW_PLAN_MIB)):
        api._pv_int(getattr(args, key), key, 1, high)
    hashes = [args.max_hash_mib << 20]
    named = [(key, getattr(args, key)) for key in ("target_mo2", "receipt", "candidates", "plan", "translation_rules", "out_root", "report") + tuple(extra_inputs)
             if getattr(args, key, None)]
    roots = api.ni_named_roots(named)
    protected = api.audit_protected_roots(Path(args.target_mo2), hashes) + list(extra_roots)
    formal_roots = []
    inputs = [(key, Path(value)) for key, value in named if key in ("receipt", "candidates", "plan", "translation_rules") + tuple(extra_inputs)]
    if any(getattr(args, key, None) for key in ("facts", "sources", "request")):
        # G4a, the automated mode: the same receipt-bound automated inputs and the one enablement snapshot that audit-new-trial binds before any report is authorized
        # (automated_audit_context refuses an unreadable, unbound or inconsistent set). Its capture directory is protected like the audit's.
        automated_inputs, _ = api.automated_audit_context(args, hashes)
        if automated_inputs:
            roots = api.ni_named_roots(named + automated_inputs)
            inputs += automated_inputs
            protected.append(("the read-only capture directory", Path(args.sources)))
    explicit = getattr(args, "formal_baseline_path", None)
    expected_digest = getattr(args, "formal_baseline_sha256", None)
    if bool(explicit) != bool(expected_digest) or expected_digest is not None and re.fullmatch(r"[0-9a-f]{64}", str(expected_digest)) is None:
        fail(api, "FORMAL_BASELINE_ARGS", "--formal-baseline-path and --formal-baseline-sha256 (64 lower-case hex digits) are given together or not at all")
    if explicit:
        # The autopilot passes the baseline its run bound, by path and digest; no environment variable is read or changed, and a missing or different file is a refusal.
        baseline = Path(explicit)
        if not baseline.is_absolute() or not baseline.is_file():
            fail(api, "FORMAL_BASELINE_UNCONFIGURED", "the named formal baseline is not an absolute path to a file")
    else:
        baseline = Path(os.environ.get("MODOPS_FORMAL_SAVES_BASELINE") or api.FORMAL_BASELINE)
    baseline_digest, mismatch = None, False
    if explicit or baseline.exists() or os.environ.get("MODOPS_FORMAL_SAVES_BASELINE"):
        raw = api.audit_read(baseline, hashes, api.NEW_PLAN_INPUT_LIMIT, "formal baseline root declarations")
        baseline_digest = hashlib.sha256(raw).hexdigest()
        mismatch = bool(explicit) and baseline_digest != expected_digest   # refused below, after the report writer exists, so the stage report carries the code
        data, _ = api.plan_input(baseline, "formal baseline root declarations", allow_null=True, data=raw.removeprefix(b"\xef\xbb\xbf"))
        formal = data.get("roots") if isinstance(data, dict) else None
        if not isinstance(formal, list) or not 1 <= len(formal) <= 512 or not all(isinstance(p, str) and Path(p).is_absolute() for p in formal):
            fail(api, "PROTECTED_ROOTS", "formal baseline has no bounded absolute root declarations")
        formal_roots = [("declared formal save root", Path(p)) for p in formal]
        protected += formal_roots
        inputs.append(("formal baseline", baseline))
    out = Path(args.out_root).absolute()
    if getattr(args, "facts", None):  # G4a (r5 7.1): the automated output never lands in a Git tree
        why = git_tree_problem(out)
        if why is not None:
            fail(api, "OUTPUT_IN_GIT_TREE", "the automated output folder must not lie in a Git working tree or the toolkit checkout (" + why + ")")
    if not out.parent.is_dir():
        fail(api, "OUTPUT_PARENT", "create the isolated output's parent first; the output directory itself must be new")
    pins = []
    for path in reversed(list(out.parents)):
        api.tm_pin_existing(path, pins)
    def check_output():
        api.tm_check_pins(pins)
        if baseline_digest is not None:
            current = api.audit_read(baseline, hashes, api.NEW_PLAN_INPUT_LIMIT, "protected-root declaration recheck")
            if hashlib.sha256(current).hexdigest() != baseline_digest:
                fail(api, "PROTECTION_CHANGED", "formal root declarations changed", "ROLLBACK_FAILED")
        elif baseline.exists():
            fail(api, "PROTECTION_CHANGED", "formal root declarations appeared during the operation", "ROLLBACK_FAILED")
        owned = getattr(args, "semantic_owned", None)
        if api.ni_lookup(out) != "absent":
            if owned is None:
                fail(api, "OUTPUT_EXISTS", "artifact directory already exists; no replay, overwrite or automatic cleanup")
            st = os.lstat(out)
            if api._acq_is_link(st) or (st.st_dev, st.st_ino) != owned:
                fail(api, "OUTPUT_CHANGED", "owned output identity changed", "ROLLBACK_FAILED")
        for label, root in protected + inputs:
            if api.tm_contains(out, root) or api.tm_contains(root, out):
                fail(api, "OUTPUT_PROTECTED", "output overlaps " + label)
        api.ni_protected_ancestry_guard(dict.fromkeys((*out.parents, *out.resolve().parents)), "TRIAL_LOCALIZATION", "--out-root")
    check_output()
    # The report is also excluded from the artifact and rule namespaces before its writer is installed.
    api.ni_report_guard(args, "TRIAL_LOCALIZATION", roots, protected + [("localization artifact", out)], inputs)
    writer = getattr(args, "write_report", None)
    if writer:
        def guarded_report(data):
            check_output()
            checked = api.argparse.Namespace(**vars(args))
            fresh = api.audit_protected_roots(Path(args.target_mo2), hashes) + formal_roots + list(extra_roots)
            api.ni_report_guard(checked, "TRIAL_LOCALIZATION", roots, fresh + [("localization artifact", out)], inputs)
            checked.write_report(data)
        args.write_report = guarded_report
    args.audit_hash_budget = hashes
    args.audit_guarded = True
    args.semantic_guard = (out, pins, check_output)
    if mismatch:
        fail(api, "FORMAL_BASELINE_MISMATCH", "the formal baseline differs from the one the run bound")


def context_ok(api, context):
    st = context["doc"]["statuses"]
    if (context["doc"]["result"] == "FAIL" or st["input_integrity"] != "PASS" or
            st["content_integrity"] not in ("PASS", "METADATA_REWRITTEN") or st["profile"] != "PASS" or
            st["plugin_order"] != "PASS" or st["candidate_declarations"] != "CHECKED"):
        fail(api, "TRIAL_UNQUALIFIED", "receipt, current bytes, profile order and bound candidate declarations are required", "NEEDS_HUMAN")


def rules_snapshot(api, args):
    raw, identity = api.tm_plain_file(Path(args.translation_rules), LIMIT, "translation rules", args.audit_hash_budget)
    api.plan_input(args.translation_rules, "translation rules", data=raw)
    rules = api.load_rules(args.translation_rules, data=raw)
    later, later_id = api.tm_plain_file(Path(args.translation_rules), LIMIT, "translation rules recheck", args.audit_hash_budget)
    if raw != later or identity != later_id:
        fail(api, "RULES_CHANGED", "translation rules changed while parsed")
    return rules, hashlib.sha256(raw).hexdigest()


def audit_context(api, args):
    nested = api.StageReport("audit-new-trial")
    api._REPORTS.append(nested)
    try:
        context = api.audit_run(args, capture=True)
    finally:
        api._REPORTS.pop()
    api.report().sections["localization_source_audit"] = nested.to_json()
    api.report().inputs.update(nested.inputs)
    context_ok(api, context)
    if nested.status in ("FAIL", "DEFER", "ROLLBACK_FAILED") or context["doc"].get("invalidated"):
        fail(api, "SOURCE_UNSTABLE", "the receipt-bound source audit did not establish stable source observations")
    return context


def value_line_ok(text):
    """True when `text` as a table value stays one line of a table that decode_table reads back: the decoder splits with str.splitlines (which also breaks at VT, FF,
    FS, GS, RS, NEL, LS and PS) and refuses NUL; the table is written as UTF-8 or UTF-16, so a lone surrogate (not encodable) is refused too. The adapter's
    validator and the build's round trip share this one predicate."""
    line = "$k\t" + text
    try:
        line.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in line and len(line.splitlines()) == 1


def translated_row_problem(api, original, target, rules, inline):
    """None when the build accepts `target` as the translation of the queued row `original`, else (code, message). This is the one acceptance the build applies
    to a translated row after it parses the line (the strict planner-input rule on the row exactly as the part file writes it, the validator, and the reversible
    escape checks); the adapter calls it before it keeps a target, so no character class passes the adapter and fails the build (L0F0 round 3)."""
    try:
        line = jsonl([{**original, "target": target}]).rstrip(b"\n")
    except (UnicodeEncodeError, TypeError, ValueError):
        return "PLAN_INPUT_INVALID", "the row cannot be written as the part file writes it"
    try:
        api.plan_input("translated row", "translated row", data=line)
    except api.ModopsError as exc:
        return "PLAN_INPUT_INVALID", str(exc)
    errors = api.validate_translation(original["source"], target, rules)
    if errors:
        return "TRANSLATED_INVALID", original["id"] + ": " + ", ".join(errors)
    if inline and original.get("format") == inline_module(api).FORMAT:  # inline-text rows: one reversible line each
        codec = inline_module(api)
        try:
            codec.unescape_line(target)
        except codec.CodecError as exc:
            return "TRANSLATED_INVALID", original["id"] + ": " + exc.code
        if codec.control_tokens(original["source"]) != codec.control_tokens(target):
            return "TRANSLATED_INVALID", original["id"] + ": tab escapes differ"
    elif original.get("format") is not None:  # string-table rows: reversible escapes must survive exactly
        codec = codec_module(api)
        try:
            codec.unescape_text(target)
        except codec.CodecError as exc:
            return "TRANSLATED_INVALID", original["id"] + ": " + exc.code
        if codec.control_tokens(original["source"]) != codec.control_tokens(target):
            return "TRANSLATED_INVALID", original["id"] + ": line-break/tab escapes differ"
    return None


def decode_table(api, raw, label):
    try:
        text = raw[2:].decode("utf-16-le") if raw.startswith(b"\xff\xfe") else raw.decode("utf-8-sig")
    except UnicodeError:
        fail(api, "ENCODING", label + ": only strict UTF-16 LE with BOM or UTF-8 is supported")
    if "\x00" in text:
        fail(api, "ENCODING", label + ": embedded NUL is not a supported translation table")
    rows, seen = [], set()
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith((";", "#")):
            continue
        if "\t" not in line:
            fail(api, "TABLE_SHAPE", label + ": a non-comment line is not key<TAB>value")
        key, value = line.split("\t", 1)
        if not key or key != key.strip() or key.casefold() in seen:
            fail(api, "TABLE_KEY", label + ": empty, ambiguous or duplicate key")
        seen.add(key.casefold())
        rows.append((key, value))
    return rows


def jsonl(rows):
    return b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8") for row in rows)


def codec_module(api):
    return api.toolkit_sibling("localization_binary")


def inline_module(api):
    return api.toolkit_sibling("localization_inline")


def inline_selection(api, values):
    """The canonical form (lowercase ASCII, ordinal order) of an explicit plugin selection, or a refusal. Only a list of 1-128 distinct
    plain ASCII plugin file names (.esm/.esp/.esl, case-insensitive) of at most 255 characters passes: no other type is coerced, a name with a
    non-ASCII or control character, a Windows-invalid character, a separator, a leading dot, a trailing dot or space, an outer space or a reserved
    device name is refused, and a case-insensitive duplicate is refused rather than merged. ASCII only on purpose: the launcher applies the same
    rules, so no runtime can see a different name equivalence. Nothing here widens or infers a selection."""
    if type(values) is not list or not 1 <= len(values) <= INLINE_SELECT_MAX:
        fail(api, "INLINE_SELECTION", "an inline plugin selection is a list of 1 to " + str(INLINE_SELECT_MAX) + " plugin file names")
    names = []
    for value in values:
        if (type(value) is not str or not 1 <= len(value) <= INLINE_SELECT_NAME_MAX or not value.isascii() or value != value.strip() or
                value.startswith(".") or value.endswith((".", " ")) or INLINE_SELECT_BAD.search(value) or INLINE_SELECT_DEVICE.fullmatch(value) or
                not inline_module(api).plugin_name_ok(value)):
            fail(api, "INLINE_SELECTION", "a selected plugin must be a plain ASCII .esm/.esp/.esl file name of at most " +
                 str(INLINE_SELECT_NAME_MAX) + " characters, not a path, device name or name with an unsafe character: " + ascii(value)[:80])
        names.append(value.lower())
    if len(set(names)) != len(names):
        fail(api, "INLINE_SELECTION", "a plugin is selected more than once (names compare case-insensitively)")
    return sorted(names)


def inline_selected(api, options):
    """None when the options carry no selection (every eligible plugin); otherwise the validated canonical list. A stored selection that is not
    already its own canonical form is refused, never normalized into another identity."""
    if options is None or "inline_plugins" not in options:
        return None
    if not options.get("inline_plugin_text"):
        fail(api, "INLINE_SELECTION", "a plugin selection is only valid with the inline-plugin option")
    given = options["inline_plugins"]
    canonical = inline_selection(api, given)
    if canonical != given:
        fail(api, "INLINE_SELECTION", "the stored plugin selection is not in its canonical (lowercase, sorted) form")
    return canonical


def inline_options(api, args):
    """None unless --inline-plugin-text; otherwise the frozen explicit options. No default source encoding exists, and the
    inline-plugin path is a separate run from the string-table path. --inline-plugin NAME (repeatable) adds the canonical selection under
    inline_plugins; without a selection every eligible plugin is processed. --packed-interface independently adds its frozen model option."""
    selected = getattr(args, "inline_plugins", None)
    if not getattr(args, "inline_plugin_text", False):
        if selected is not None:
            fail(api, "INLINE_OPTIONS", "--inline-plugin is only valid together with --inline-plugin-text")
        return None
    if getattr(args, "binary_strings", False):
        fail(api, "OPTIONS_EXCLUSIVE", "--inline-plugin-text and --binary-strings are separate runs and cannot be combined")
    if getattr(args, "packed_precedence", False):
        fail(api, "OPTIONS_EXCLUSIVE", "--packed-precedence is a string-table option and cannot be combined with --inline-plugin-text")
    encoding = getattr(args, "string_source_encoding", None)
    if encoding not in inline_module(api).ENCODINGS:
        fail(api, "INLINE_OPTIONS", "--inline-plugin-text requires an explicit --string-source-encoding of utf-8 or windows-1252; "
                                    "no encoding is guessed")
    options = {"inline_plugin_text": True, "string_source_encoding": encoding}
    if getattr(args, "packed_interface", False):
        options["packed_interface"] = PACKED_MODEL_ID
    if selected is not None:
        options["inline_plugins"] = inline_selection(api, list(selected))
    return options


def localization_mode(options):
    """Classify the closed frozen options; packed Interface text alone never selects a plugin codec/rebuild path."""
    if options is None:
        return "loose"
    if type(options) is dict:
        if options == {"packed_interface": PACKED_MODEL_ID}:
            return "loose-packed"
        for mode, flag, optional in (
                ("binary", "binary_string_tables", {"packed_precedence", "packed_interface"}),
                ("inline", "inline_plugin_text", {"inline_plugins", "packed_interface"})):
            required = {flag, "string_source_encoding"}
            if (required <= set(options) <= required | optional and options[flag] is True and
                    options["string_source_encoding"] in ("utf-8", "windows-1252") and
                    all(options[key] == PACKED_MODEL_ID for key in ("packed_precedence", "packed_interface") if key in options)):
                return mode
    raise ValueError("localization options are not a closed supported mode")


def run_options(api, args):
    inline = inline_options(api, args)
    return inline if inline is not None else binary_options(api, args)


def binary_options(api, args):
    """None for the unchanged loose-only path; packed Interface text alone freezes only its model option (no source encoding).
    `--packed-precedence` still requires `--binary-strings`; inline_options handles packed interface text in inline mode.
    Without either packed option, the returned options are exactly as before."""
    enabled = bool(getattr(args, "binary_strings", False))
    encoding = getattr(args, "string_source_encoding", None)
    packed = bool(getattr(args, "packed_precedence", False))
    interface = bool(getattr(args, "packed_interface", False))
    if not enabled:
        if packed:
            fail(api, "BINARY_OPTIONS", "--packed-precedence is only valid together with --binary-strings")
        if encoding is not None and not getattr(args, "inline_plugin_text", False):
            fail(api, "BINARY_OPTIONS", "--string-source-encoding is only valid together with --binary-strings or --inline-plugin-text")
        return {"packed_interface": PACKED_MODEL_ID} if interface else None
    if encoding not in codec_module(api).ENCODINGS:
        fail(api, "BINARY_OPTIONS", "--binary-strings requires an explicit --string-source-encoding of utf-8 or windows-1252; "
                                    "no encoding is guessed")
    options = {"binary_string_tables": True, "string_source_encoding": encoding}
    if packed:
        options["packed_precedence"] = PACKED_MODEL_ID
    if interface:
        options["packed_interface"] = PACKED_MODEL_ID
    return options


def font_module(api):
    return api.toolkit_sibling("font_coverage")


def font_call(api, call, *params):
    """One font_coverage operation; its bounded refusals become this command's explicit refusals (no partial font claim survives)."""
    try:
        return call(*params)
    except font_module(api).FontError as exc:
        fail(api, "FONT_" + exc.code, str(exc))


def font_options(api, args):
    """None unless --font-selection: the exact bytes, identity and strictly validated content of the explicit selection file. No default
    config, language or alias selection exists, and the file's optional descriptive evidence is never trusted."""
    path = getattr(args, "font_selection", None)
    if not path:
        return None
    loaded = font_call(api, font_module(api).load_selection, api, path, args.audit_hash_budget)
    api.report().inputs[str(path)] = loaded["sha256"]
    return loaded


def row_text(api, row, inline, field):
    """The real text of one queue row (an escaped string-table or inline-plugin row is unescaped first, with the codec that built it)."""
    value = row[field]
    if row.get("format") is None:
        return value
    codec = inline_module(api) if inline else codec_module(api)
    try:
        return (codec.unescape_line if inline else codec.unescape_text)(value)
    except codec.CodecError as exc:
        fail(api, "FONT_CORPUS", row["id"] + ": " + exc.code, "NEEDS_HUMAN")


def font_source_corpus(api, rows, inline):
    """The SOURCE corpus: the real source text of every queued row, in queue order."""
    font = font_module(api)
    corpus = font.Corpus(font.SOURCE_KIND, [
        "advisory: the exported SOURCE-language strings of the queued rows, never the translated target text",
        "strings of tables with unresolved rights and unqueued untranslatable values are not queued, hence not inspected"])
    for row in rows:
        font_call(api, corpus.add_row, row["id"], row_text(api, row, inline, "source"))
    return corpus


def font_target_corpus(api, rows, options, inline, texts, values):
    """The TARGET corpus of one build: `texts` maps every queued row id to its accepted real target text, `values` lists the merged (translated
    plus unchanged) values of every written loose table in write order. The build derives both from the accepted translated rows and its merged
    tables."""
    font = font_module(api)
    mode = localization_mode(options)
    gaps = ["unchanged values of loose tables that no queued row changed are not part of any output and are not inspected"]
    if mode == "inline":
        gaps.append("unchanged text of inline plugin overlays is not inspected (only the translated lines are)")
    elif mode == "binary":
        gaps.append("unchanged values of rebuilt string tables are not inspected (only the translated strings are)")
    if mode != "loose" and options.get("packed_interface") == PACKED_MODEL_ID:
        gaps.append("packed interface text contributes its merged output values; other packed resources, scripts, other providers' interface assets "
                    "and any text outside the accepted rows are not inspected")
    else:
        gaps.append("scripts, archives, other providers' interface assets and any text outside the accepted rows are not inspected")
    corpus = font.Corpus(font.TARGET_KIND, gaps)
    if set(texts) != {row["id"] for row in rows}:
        fail(api, "FONT_CORPUS", "the accepted target texts are not exactly the queued rows", "NEEDS_HUMAN")
    for row in rows:  # every row is bound; only string-table/inline rows add characters here, loose rows through their merged tables
        font_call(api, corpus.add_row, row["id"], texts[row["id"]], row.get("format") is not None)
    for value in values:
        font_call(api, corpus.add_text, value, True)
    return corpus


def open_container(api, path, size):
    st = os.lstat(api.win_long(path))
    if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != size:
        raise ValueError("archive is not the plain single-link file of the bound size")
    handle = open(api.win_long(path), "rb")
    after = os.fstat(handle.fileno())
    if (after.st_dev, after.st_ino, after.st_size) != (st.st_dev, st.st_ino, st.st_size):
        handle.close()
        raise ValueError("archive changed while it was opened")
    return handle


def plugin_localized(api, context, mod, name):
    """The TES4 localized flag (0x80) of one receipt-bound plugin, from its 24-byte header; the plugin bytes themselves are
    bound by the audited inventory digest recorded in the manifest."""
    size = mod["inventory"][name][0]
    path = mod["path"] / name
    st = os.lstat(api.win_long(path))
    if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != size or size < 24:
        raise ValueError("plugin is not the plain file of the audited size")
    api.audit_charge(context["hashes"], 24, "plugin header " + name)
    with open(api.win_long(path), "rb") as handle:
        before = os.fstat(handle.fileno())
        head = handle.read(24)
        after = os.fstat(handle.fileno())
    if (before.st_dev, before.st_ino, before.st_size) != (st.st_dev, st.st_ino, st.st_size) or after.st_size != size \
            or len(head) != 24 or head[:4] != b"TES4":
        raise ValueError("plugin header changed or is not TES4")
    return bool(struct.unpack_from("<I", head, 8)[0] & 0x80)


def packed_model(api, context, options=None, font_config=None):
    """One reading of the `skyrim-se-archive-precedence.v1` container model over this audit's verified bytes.
    Options select string-table keys, translation-file keys or their union; omitted options retain the legacy filter.
    An explicit font_config instead selects only that canonical config key and Interface SWF/GFX keys, in a separate call.

    It reads only digest-bound bytes: the ranked verified mods by actual profile order, the profile snapshot's
    `[Archive]` INI lists and the archives opened through the audit's verified opener. Every archive the model
    registers is re-verified against its audited inventory digest before any result may be used, so a changed or
    unreadable source refuses the run (`SOURCE_CHANGED`) and exhausting the cumulative hash budget is a resource
    failure (`LIMIT`), never a gap. The model's own bound or an unreadable INI only make it unusable for this call,
    which is reported as a gap. It is runtime-unqualified and never selects a source the existing rules refuse.
    """
    cl = api.toolkit_sibling("container_layer")
    codec = codec_module(api)
    fonts = font_config is not None
    interface = not fonts and options is not None and options.get("packed_interface") == PACKED_MODEL_ID
    strings = not fonts and (options is None or options.get("packed_precedence") == PACKED_MODEL_ID)
    member_paths, member_index, opened = {}, {}, [None]

    class IndexedCodec:
        """Retain accepted member spellings and, for fonts, size metadata from the model's own bound index."""
        def __getattr__(self, name):
            return getattr(codec, name)

        def extract_members(self, *args):
            archive, members = codec.extract_members(*args)
            folder, rel = opened[0]
            for member in archive.members:
                key = cl.container_key(member.path, api.ni_key)
                if (key_filter(key) if fonts else api.is_translation_file(key.casefold())):
                    identity = (by_folder[folder]["id"], rel, key)
                    member_paths[identity] = member.path
                    if fonts:
                        member_index[identity] = (member, archive.version, archive.flags)
            return archive, members

    by_folder = {v["folder"]: v for v in context["verified"]}
    ranked = [by_folder[folder] for folder in context["doc"]["profile"]["enabled"]]
    inis = {}
    for name, entry in (context["snapshot"][1] or {}).items():
        if isinstance(entry, dict) and entry.get("kind") == "file" and name.casefold() in ("skyrim.ini", "skyrimcustom.ini"):
            inis[name.casefold()] = entry.get("data")
    digests, late = {}, []
    allowance, exhausted = [PACKED_MODEL_ALLOWANCE], [False]

    def charge_hash(n, label):
        """R2 §3b: the fixed per-call allowance decides the model's own limit; the cumulative audit budget is still
        charged and its exhaustion only sets the caller-local flag, so it is never mistaken for a changed source.
        Nothing but `cl.LayerLimit` is ever raised here."""
        if n > allowance[0]:
            raise cl.LayerLimit("model allowance")
        if n > context["hashes"][0]:
            exhausted[0] = True
            raise cl.LayerLimit("hash budget")
        allowance[0] -= n
        context["hashes"][0] -= n

    def hash_remaining():
        return allowance[0]

    def open_verified(folder, rel):
        v = by_folder[folder]
        opened[0] = (folder, rel)
        return api.audit_open_verified(context["mo2"], v["path"], v["dir_id"], rel, v["inventory"][rel][0])

    def key_filter(key):
        if fonts:
            return key == font_config or (key.casefold().startswith("interface/") and key.casefold().endswith((".swf", ".gfx")))
        parts = key.split("/")
        return ((strings and len(parts) == 2 and parts[0].casefold() == "strings" and codec.table_identity(parts[1]) is not None)
                or (interface and api.is_translation_file(key.casefold())))

    refusal = None
    try:
        ini = cl.parse_ini_lists(inis.get("skyrim.ini"), inis.get("skyrimcustom.ini"), api.ni_key)
        report = cl.analyse(codec=IndexedCodec() if interface or fonts else codec, ni_key=api.ni_key, ranked=ranked, active=context["active"],
                            active_plugins=context["doc"]["profile"]["active_plugins"], base_masters=api.BASE_MASTERS,
                            ini=ini, open_verified=open_verified, change_errors=(api._AuditChanged, api._AuditShape),
                            charge_hash=charge_hash, hash_remaining=hash_remaining, compare_bytes=PACKED_MODEL_COMPARE,
                            max_entries=PACKED_MODEL_ENTRIES, digests=digests, late=late, key_filter=key_filter)
    except cl.LayerLimit as exc:
        refusal = "the archive precedence model reached its own bound: " + str(exc)[:160]
    except cl.IniUnreadable as exc:
        refusal = "the profile INI archive lists could not be read: " + str(exc)[:160]
    if refusal is None and (late or report["status"] == "INVALIDATED"):
        fail(api, "SOURCE_CHANGED", "packed precedence sources changed while they were read: " + str(late[0])[:160]
             if late else "the packed precedence model reported changed sources")
    if late:  # analyse may have raised after recording a change; report is then unassigned
        fail(api, "SOURCE_CHANGED", "packed precedence sources changed while they were read: " + str(late[0])[:160])
    if exhausted[0]:
        fail(api, "LIMIT", "the hash budget cannot cover the packed precedence model")
    for (folder, rel), (size, digest) in sorted(digests.items()):   # R2 §3a: every registered archive, read or refused
        v = by_folder[folder]
        try:
            api.audit_charge(context["hashes"], size, "packed precedence archive " + rel)
            current = api.audit_digest_verified(context["mo2"], v["path"], v["dir_id"], rel, size)
        except (api._AuditShape, api._AuditChanged, OSError) as exc:
            fail(api, "SOURCE_CHANGED", "a packed precedence archive cannot be read as audited: " + str(exc)[:160])
        except api.ModopsError as exc:
            if getattr(exc, "code", "") != "AUDIT_LIMIT":
                raise
            fail(api, "LIMIT", "the hash budget cannot cover the packed precedence model")
        if current != digest:
            fail(api, "SOURCE_CHANGED", "a packed precedence archive differs from the audited inventory: " + rel)
    if refusal is not None:
        return {"usable": False, "reason": refusal, "by_key": {}}
    if not report["listed_all"]:
        return {"usable": False, "reason": "the model listed more keys than its entry bound, so no key is resolved",
                "by_key": {}}
    counts = report["counts"]["archives"]
    if counts.get(cl.ST_UNSUPPORTED, 0) or counts.get(cl.ST_NAME_CLASH, 0):
        return {"usable": False, "reason": "an archive with unknown members exists", "by_key": {}}
    result = {"usable": True, "reason": "", "by_key": {entry["path"]: entry for entry in report["entries"]}}
    if interface or fonts:
        result["member_paths"] = member_paths
    if fonts:
        result["member_index"] = member_index
    return result


def font_packed_resolver(api, context, font_in, options):
    """Inject a font-only resolver; never read or populate the translation view/cache. Even initial calls build afresh."""
    if font_in is None or not (isinstance(options, dict) and options.get("packed_interface") == PACKED_MODEL_ID):
        return None

    def resolve(fresh=False):
        # No font cache exists. fresh=True explicitly travels through every publication recheck.
        return packed_font_view(api, context, font_in["selection"]["config"])
    return resolve


def packed_font_view(api, context, config_path):
    """One independent font model and a batched receipt resolver for the config, then its discovered libraries.
    Private bytes/indexes live only for this inspect; collect() cannot see them and rechecks never reuse them."""
    cl, codec, font = api.toolkit_sibling("container_layer"), codec_module(api), font_module(api)
    config_key = cl.container_key(config_path, api.ni_key)
    model = packed_model(api, context, font_config=config_key)
    by_id = {v["id"]: v for v in context["verified"]}
    ranks = {folder: i for i, folder in enumerate(context["doc"]["profile"]["enabled"])}
    loose_folds = {rel.casefold() for mod in context["verified"] for rel in mod["inventory"]}
    base_stems = {api.name_key(b.rsplit(".", 1)[0]) for b in api.BASE_MASTERS}
    suffix = api.name_key(TEXTURES_SUFFIX)
    font_budget = codec.Budget(font.MAX_LIBRARIES + 1, font.MAX_TOTAL_LIBRARY_BYTES)
    decoded_remaining = [font.MAX_TOTAL_LIBRARY_BYTES]

    def charge(n, label):
        try:
            api.audit_charge(context["hashes"], n, "packed font " + label)
        except api.ModopsError as exc:
            if getattr(exc, "code", "") != "AUDIT_LIMIT":
                raise
            fail(api, "LIMIT", "the hash budget cannot cover packed font inspection")

    def refuse(record, state, reason):
        hit = model["by_key"][cl.container_key(record["requested"], api.ni_key)]
        providers = sorted({(p["mod"], p["path"]) for p in hit["providers"] if p.get("kind") == "archive"})
        record.update(state=state, winner=None, reason=reason, outcome=hit["outcome"],
                      packed_providers=[{"mod": mod, "path": path} for mod, path in providers[:16]])

    def resolve(located):
        if not model["usable"]:
            return
        groups = {}
        for record in located.values():
            key = cl.container_key(record["requested"], api.ni_key)
            hit = model["by_key"].get(key)
            providers = [] if hit is None else [p for p in hit["providers"] if p.get("kind") == "archive"]
            if not providers:
                continue  # exact old loose result, including its failures
            winner, outcome = hit["winner"], hit["outcome"]
            precedence = {"model": PACKED_MODEL_ID, "outcome": outcome, "qualified": False}
            if (outcome == "LOOSE_OVER_PACKED" and record["state"] == "WINNER" and winner is not None and
                    winner.get("kind") == "loose" and winner.get("mod") == record["winner"]["candidate"] and
                    winner.get("path") == record["winner"]["path"]):
                record["shadowed_packed"] = [dict(p, precedence=dict(precedence)) for p in providers]
                record["winner"] = dict(record["winner"], precedence=precedence)
                continue
            if (outcome in ("PACKED_SINGLE", "PACKED_OVERRIDE") and record["state"] == "ABSENT" and
                    record["requested"].casefold() not in loose_folds and winner in providers):
                mod = by_id.get(winner["mod"])
                rel = winner["path"]
                stem = api.name_key(rel[:-4])
                base_archive = stem in base_stems or (stem.endswith(suffix) and stem[:-len(suffix)] in base_stems)
                identity = (winner["mod"], rel, key)
                member_path = model["member_paths"].get(identity)
                indexed = model["member_index"].get(identity)
                if mod is None:
                    fail(api, "SOURCE_CHANGED", "packed font model winner is not a verified receipt mod (invariant)")
                if not base_archive and member_path is not None and indexed is not None and rel in mod["inventory"]:
                    member, version, flags = indexed
                    if member.path != member_path or cl.container_key(member.path, api.ni_key) != key:
                        fail(api, "SOURCE_CHANGED", "packed font member index differs from the model")
                    if key == config_key and member.stored > font.MAX_CONFIG_BYTES:
                        refuse(record, "TOO_LARGE", "packed config stored bytes exceed the 64 KiB config limit; not extracted")
                        continue
                    if member.stored > codec.MEMBER_LIMIT:
                        refuse(record, "TOO_LARGE", "packed member stored bytes exceed the codec's 16 MiB limit")
                        continue
                    groups.setdefault((mod["id"], rel), []).append((key, record, member, version, flags, precedence))
                    continue
            refuse(record, "PACKED_UNRESOLVED", "packed font precedence unresolved or disagrees with the loose winner: " + outcome)
        for (cid, rel), items in sorted(groups.items()):
            mod = by_id[cid]
            size, digest = mod["inventory"][rel]
            planned = []
            try:
                with api.audit_open_verified(context["mo2"], mod["path"], mod["dir_id"], rel, size) as handle:
                    for item in items:
                        key, record, member, version, flags, precedence = item
                        original = None
                        if member.compressed:
                            pos, prefix_size = member.offset, 4
                            if flags & codec.ARCHIVE_EMBED_NAMES:
                                if member.stored < 1:
                                    codec.fail("MEMBER_NAME", "packed font lacks an embedded-name length")
                                charge(1, "embedded-name length")
                                handle.seek(pos)
                                raw = handle.read(1)
                                if len(raw) != 1:
                                    fail(api, "SOURCE_CHANGED", "packed font embedded-name length read shortened")
                                prefix_size += 1 + raw[0]
                                pos += 1 + raw[0]
                            if prefix_size > member.stored:
                                codec.fail("MEMBER_SIZE", "packed font lacks its compressed-size prefix")
                            charge(4, "decoded-size prefix")
                            handle.seek(pos)
                            raw = handle.read(4)
                            if len(raw) != 4:
                                fail(api, "SOURCE_CHANGED", "packed font decoded-size prefix read shortened")
                            original = struct.unpack("<I", raw)[0]
                            if key == config_key and original > font.MAX_CONFIG_BYTES:
                                refuse(record, "TOO_LARGE", "packed config decoded-size prefix exceeds the 64 KiB config limit; not extracted")
                                continue
                            if not 1 <= original <= codec.TABLE_LIMIT:
                                refuse(record, "TOO_LARGE", "packed member decoded size is zero or exceeds the codec's 16 MiB limit")
                                continue
                        planned.append((item, original))
                    if not planned:
                        continue
                    requested = {item[2].key for item, _ in planned}
                    reserved = sum(item[2].stored if original is None else original for item, original in planned)
                    if reserved > decoded_remaining[0]:
                        fail(api, "LIMIT", "packed font extraction exceeds its decoded-byte budget")
                    decoded_remaining[0] -= reserved  # conservative: failed batches and embedded-name overhead are not refunded
                    charge(36, "archive header")
                    archive, members = codec.extract_members(handle, size, digest, requested, charge, font_budget)
                if set(members) != requested:
                    fail(api, "SOURCE_CHANGED", "packed font extraction returned a different member set")
                for item, original in planned:
                    key, record, indexed, version, flags, precedence = item
                    member = archive.by_key.get(indexed.key)
                    if (member is None or archive.version != version or archive.flags != flags or
                            (member.path, member.stored, member.compressed, member.offset) !=
                            (indexed.path, indexed.stored, indexed.compressed, indexed.offset) or
                            cl.container_key(member.path, api.ni_key) != key):
                        fail(api, "SOURCE_CHANGED", "packed font member identity differs from the model")
                    raw = members[indexed.key]
                    if (member.compressed and len(raw) != original) or (not member.compressed and len(raw) > member.stored):
                        fail(api, "SOURCE_CHANGED", "packed font decoded length differs from its size reservation")
                    charge(len(raw), "decoded member hash")
                    member_sha = hashlib.sha256(raw).hexdigest()
                    out_rel = member.path.replace("\\", "/")
                    packed = {"container": {"mod": cid, "path": rel, "bytes": size, "sha256": digest,
                                            "version": archive.version, "flags": archive.flags},
                              "member": {"path": out_rel, "stored_bytes": member.stored, "compressed": member.compressed,
                                         "codec": ("lz4-frame" if archive.version == 105 else "zlib") if member.compressed else "stored",
                                         "bytes": len(raw), "sha256": member_sha}}
                    provider = {"candidate": cid, "folder": mod["folder"], "path": out_rel, "bytes": len(raw), "sha256": member_sha,
                                "priority": ranks[mod["folder"]], "packed": packed, "precedence": precedence}
                    record.update(state="WINNER", winner=provider, mod=mod, _packed_raw=raw)
                api.report().inputs[str(mod["path"] / rel)] = digest
            except codec.CodecError as exc:
                if exc.code in ("ARCHIVE_MISSING", "ARCHIVE_CHANGED"):
                    fail(api, "SOURCE_CHANGED", "packed font archive/member changed: " + str(exc)[:160])
                if exc.code == "ARCHIVE_BUDGET":
                    fail(api, "LIMIT", "packed font extraction exceeds its member/byte budget")
                # One size-valid decode/format failure invalidates this whole container's requested batch, never another container.
                for _, record, _, _, _, _ in items:
                    if record["state"] != "TOO_LARGE":
                        refuse(record, "PACKED_UNRESOLVED", exc.code + ": " + str(exc)[:160])
            except (api._AuditShape, api._AuditChanged, OSError, ValueError, KeyError, IndexError, struct.error) as exc:
                fail(api, "SOURCE_CHANGED", "packed font archive cannot be read as audited: " + str(exc)[:160])
    return {"model": PACKED_MODEL_ID, "usable": model["usable"], "reason": model["reason"], "resolve": resolve}


def packed_view(api, context, options, fresh=False):
    """One option-derived model and interface extraction for the first derivation; rechecks explicitly bypass the cache.
    Precedence-only calls are never cached. Retained bytes are private to this audit context, never manifest data."""
    interface = options.get("packed_interface") == PACKED_MODEL_ID
    cache_key = tuple(sorted(options.items()))
    if interface and not fresh:
        cached = context.get("_packed_interface_view")
        if cached is not None and cached[0] == cache_key:
            return cached[1]
    model = packed_model(api, context, options)
    view = {"model": model, "packed": {}, "withheld": set(), "shadowed": {}, "gaps": []}
    if not interface:
        return view
    cl, codec = api.toolkit_sibling("container_layer"), codec_module(api)
    by_folder = {v["folder"]: v for v in context["verified"]}
    by_id = {v["id"]: v for v in context["verified"]}
    loose, canonical_loose = {}, {}
    for folder in context["doc"]["profile"]["enabled"]:
        mod = by_folder[folder]
        for rel, (size, digest) in mod["inventory"].items():
            if api.is_translation_file(rel.casefold()):
                loose.setdefault(rel.casefold(), (mod, rel, size, digest))
    for low, item in loose.items():
        canonical_loose.setdefault(cl.container_key(item[1], api.ni_key), []).append(low)

    def gap(code, path, **extra):
        view["gaps"].append({"code": code, "path": path, **extra})

    selected = []
    if not model["usable"]:
        gap("INTERFACE_TRANSLATION_PACKED_NOT_ANALYSED", "Interface/Translations/", reason=model["reason"])
    else:
        base_stems = {api.name_key(b.rsplit(".", 1)[0]) for b in api.BASE_MASTERS}
        suffix = api.name_key(TEXTURES_SUFFIX)
        for key, hit in sorted(model["by_key"].items()):
            if not api.is_translation_file(key.casefold()):
                continue
            providers = [p for p in hit["providers"] if p.get("kind") == "archive"]
            if not providers:
                continue
            lows = canonical_loose.get(key, [])
            winner, outcome = hit["winner"], hit["outcome"]
            if outcome == "LOOSE_OVER_PACKED" and len(lows) == 1 and winner is not None:
                mod, rel, _, _ = loose[lows[0]]
                if (winner.get("kind") == "loose" and winner.get("mod", "").casefold() == mod["id"].casefold() and
                        winner.get("path", "").replace("\\", "/").casefold() == rel.replace("\\", "/").casefold()):
                    view["shadowed"][lows[0]] = providers
                    continue
            elif outcome in ("PACKED_SINGLE", "PACKED_OVERRIDE") and not lows and winner in providers:
                mod = by_id.get(winner["mod"])
                rel = winner["path"]
                stem = api.name_key(rel[:-4])
                base_archive = stem in base_stems or (stem.endswith(suffix) and stem[:-len(suffix)] in base_stems)
                member_path = model["member_paths"].get((winner["mod"], rel, key))
                if mod is None:
                    fail(api, "SOURCE_CHANGED", "packed translation model winner is not a verified receipt mod (invariant)")
                if not base_archive and member_path is not None and rel in mod["inventory"]:
                    out_rel = member_path.replace("\\", "/")
                    for part in PurePosixPath(out_rel).parts:
                        api._pv_file_name(part, "translation source path component")
                    selected.append((key, mod, rel, member_path, out_rel, outcome))
                    continue
            view["withheld"].update(lows)
            gap("INTERFACE_TRANSLATION_PACKED_UNRESOLVED", key, outcome=outcome, providers=hit["providers"])
    paths = set(loose) | {item[4].casefold() for item in selected}
    if len(paths) > MAX_FILES:
        fail(api, "LIMIT", "too many winning loose and packed translation tables")
    parents = {str(p).casefold() for low in paths for p in PurePosixPath(low).parents if str(p) != "."}
    for mod in context["verified"]:
        if any(rel.casefold() in paths for rel in mod["dirs"]) or any(rel.casefold() in parents for rel in mod["inventory"]):
            fail(api, "FILE_FOLDER_CLASH", "a table or its parent has ambiguous file/folder providers", "NEEDS_HUMAN")
    groups = {}
    for item in selected:
        groups.setdefault((item[1]["id"], item[2]), []).append(item)
    budget, total = codec.Budget(MAX_FILES, LIMIT), 0

    def charge(n, label):
        api.audit_charge(context["hashes"], n, label)

    for (cid, rel), items in sorted(groups.items()):
        mod = by_id[cid]
        size, digest = mod["inventory"][rel]
        keys = [item[3].replace("/", "\\").casefold() for item in items]
        try:
            with api.audit_open_verified(context["mo2"], mod["path"], mod["dir_id"], rel, size) as handle:
                archive, members = codec.extract_members(handle, size, digest, keys, charge, budget)
        except codec.CodecError as exc:
            if exc.code in ("ARCHIVE_MISSING", "ARCHIVE_CHANGED"):
                fail(api, "SOURCE_CHANGED", "packed translation archive/member changed: " + str(exc)[:160])
            if exc.code == "ARCHIVE_BUDGET":
                fail(api, "LIMIT", "packed translation extraction exceeds its stored-byte budget")
            for item in items:
                gap("INTERFACE_TRANSLATION_PACKED_UNREADABLE", item[0], container=rel, reason=exc.code + ": " + str(exc)[:160])
            continue
        except (api._AuditShape, api._AuditChanged, OSError, ValueError) as exc:
            fail(api, "SOURCE_CHANGED", "packed translation archive cannot be read as audited: " + str(exc)[:160])
        api.report().inputs[str(mod["path"] / rel)] = digest
        for item, codec_key in zip(items, keys):
            key, _, _, _, out_rel, outcome = item
            member = archive.by_key.get(codec_key)
            if member is None or codec_key not in members or cl.container_key(member.path, api.ni_key) != key:
                fail(api, "SOURCE_CHANGED", "packed translation member identity differs from the model")
            raw = members[codec_key]
            total += len(raw)
            if len(raw) > FILE_LIMIT or total > LIMIT:
                fail(api, "LIMIT", "packed translation input exceeds bounded file/total byte limits")
            table = decode_table(api, raw, out_rel)
            member_sha = hashlib.sha256(raw).hexdigest()
            packed = {"container": {"mod": cid, "path": rel, "bytes": size, "sha256": digest,
                                    "version": archive.version, "flags": archive.flags},
                      "member": {"path": member.path.replace("\\", "/"), "stored_bytes": member.stored,
                                 "compressed": member.compressed,
                                 "codec": ("lz4-frame" if archive.version == 105 else "zlib") if member.compressed else "stored",
                                 "bytes": len(raw), "sha256": member_sha}}
            view["packed"][out_rel.casefold()] = {"mod": mod, "path": out_rel, "bytes": len(raw), "sha256": member_sha,
                                                "raw": raw, "table": table, "packed": packed,
                                                "precedence": {"model": PACKED_MODEL_ID, "outcome": outcome, "qualified": False}}
            gap("INTERFACE_TRANSLATION_PRECEDENCE_MODELLED", out_rel,
                detail="selected by the runtime-unqualified archive precedence model")
    view["gaps"].sort(key=lambda item: (item["path"].casefold(), item["code"]))
    context["_packed_interface_view"] = (cache_key, view)
    return view


def collect_binary(api, context, rules, options, used_rows, fresh_packed=False):
    """Receipt-known plugin string tables (loose, or inside an archive the game auto-loads for an active plugin) as queue rows.

    A table is a source only when its <stem>_english.<kind> name matches exactly one active, receipt-known, localized plugin,
    exactly one provider candidate exists (the highest-priority loose copy, or one packed copy in that plugin's own archive
    with no loose copy anywhere), its bytes parse and decode strictly and the provider has translate/modify rights.

    Archives: every top-level *.bsa provider across the receipt priority is listed. Of one archive name only the highest-
    priority provider is read by the game and examined; lower ones are reported as overridden. Only the exact names
    <plugin>.bsa and <plugin> - Textures.bsa are associated with an active plugin of ANY mod (the supported conservative
    subset, not a claim about every rule the engine might have); other '<plugin> - <suffix>.bsa' names are explicit unproven
    gaps. The same two exact names for an implicit base master (Skyrim, Update, Dawnguard, HearthFires, Dragonborn) are
    scanned when a receipt mod ships them, as scan-only: no base master becomes a receipt plugin, no game Data archive is
    inventoried or read, and every table found there is foreign, never selectable. Every examined archive is bound to its receipt inventory SHA-256, so its metadata, or its absence of tables, is
    a verified observation; an applicable archive that cannot be examined blocks every selection instead of being skipped.
    Everything else is an explicit gap with its reason; nothing is skipped silently and a packed table never wins by
    assumption over a loose one."""
    codec = codec_module(api)
    encoding = options["string_source_encoding"]
    hashes = context["hashes"]

    def charge(n, label):
        api.audit_charge(hashes, n, label)
    by_folder = {v["folder"]: v for v in context["verified"]}
    priority = context["doc"]["profile"]["enabled"]
    active_keys = {api.name_key(n) for n in context["active"]}
    plugins = {}
    for mod in context["verified"]:
        for facts in context["facts"][mod["id"]]["plugins"]:
            if api.name_key(facts["name"]) in active_keys:
                plugins.setdefault(api.name_key(facts["name"].rsplit(".", 1)[0]), []).append((mod, facts))
    gaps = []

    def gap(code, path, detail, **extra):
        if len(gaps) >= MAX_BINARY_GAPS:
            fail(api, "LIMIT", "too many string-table source gaps to list explicitly")
        gaps.append({"code": code, "path": path, "detail": detail, **extra})
    groups = {}

    def group(stem, kind):
        return groups.setdefault((api.name_key(stem), kind), {"stem": stem, "kind": kind, "loose": [], "packed": []})
    for folder in priority:  # highest priority first
        mod = by_folder[folder]
        for rel, (size, digest) in sorted(mod["inventory"].items()):
            parts = rel.split("/")
            if len(parts) == 2 and parts[0].casefold() == "strings":
                ident = codec.table_identity(parts[1])
                if ident is not None:
                    group(*ident)["loose"].append((mod, rel, size, digest))
    listed, providers_of = [], {}
    for folder in priority:  # highest priority first, so the first provider of a name is the one the VFS serves
        mod = by_folder[folder]
        for rel, (size, digest) in sorted(mod["inventory"].items()):
            if "/" in rel or not rel.casefold().endswith(".bsa"):
                continue
            if len(listed) >= MAX_CONTAINERS:
                fail(api, "LIMIT", "too many archives to list")
            record = {"mod": mod["id"], "folder": mod["folder"], "path": rel, "bytes": size, "sha256": digest}
            listed.append((mod, rel, size, digest, record))
            providers_of.setdefault(api.name_key(rel), []).append(record)
    suffix_key = api.name_key(TEXTURES_SUFFIX)
    base_stems = {api.name_key(b.rsplit(".", 1)[0]) for b in api.BASE_MASTERS}
    containers, scanned, unexamined = [], 0, []
    for mod, rel, size, digest, record in listed:
        containers.append(record)
        winner = providers_of[api.name_key(rel)][0]
        if record is not winner:
            record["state"] = "OVERRIDDEN"
            record["overridden_by"] = winner["mod"]
            gap("CONTAINER_OVERRIDDEN", rel, "a higher-priority mod provides an archive of the same name; this copy is not the file the "
                "game reads and is not examined", mod=mod["id"], overridden_by=winner["mod"])
            continue
        stem = api.name_key(rel[:-4])
        owners = {stem} if stem in plugins else set()
        if stem.endswith(suffix_key) and stem[:-len(suffix_key)] in plugins:
            owners.add(stem[:-len(suffix_key)])
        base_archive = stem in base_stems or (stem.endswith(suffix_key) and stem[:-len(suffix_key)] in base_stems)
        if base_archive:
            owners = set()  # scan-only: a base-associated archive owns no receipt plugin's table
        if not owners and not base_archive:
            if any(stem.startswith(key + " - ") for key in set(plugins) | base_stems):
                record["state"] = "NAME_UNPROVEN"
                gap("CONTAINER_NAME_UNPROVEN", rel, "only <plugin>.bsa and <plugin> - Textures.bsa are associated with a plugin here; "
                    "whether the game loads this archive is not established, so it is not examined and no owner is assumed", mod=mod["id"])
            else:
                record["state"] = "NOT_APPLICABLE"
            continue
        if scanned >= MAX_SCANNED:
            fail(api, "LIMIT", "too many plugin-owned archives to examine")
        scanned += 1
        path = mod["path"] / rel
        try:
            with open_container(api, path, size) as handle:
                archive = codec.scan_archive(handle, size, charge, digest)
        except codec.CodecError as exc:
            if exc.code == "ARCHIVE_CHANGED":
                fail(api, "SOURCE_CHANGED", "archive bytes differ from the audited inventory: " + str(exc)[:160])
            record["state"] = "UNSUPPORTED:" + exc.code
            gap("CONTAINER_UNSUPPORTED", rel, "possible packed string tables were not examined: " + str(exc)[:160], mod=mod["id"])
            unexamined.append(rel)
            continue
        except (OSError, ValueError) as exc:
            record["state"] = "UNSUPPORTED:" + type(exc).__name__
            gap("CONTAINER_UNSUPPORTED", rel, "possible packed string tables were not examined: " + str(exc)[:160], mod=mod["id"])
            unexamined.append(rel)
            continue
        if base_archive:
            record["base_master_scan_only"] = True
        record.update({"state": "SCANNED", "owners": sorted(owners), "version": archive.version, "flags": archive.flags,
                       "members": len(archive.members)})
        tables = 0
        for member in archive.members:
            ident = codec.table_identity(member.name) if member.folder.casefold() == "strings" else None
            if ident is None:
                continue
            tables += 1
            group(*ident)["packed"].append({"mod": mod, "container": rel, "size": size, "digest": digest, "member": member,
                                            "archive": archive, "own": api.name_key(ident[0]) in owners})
        record["tables"] = tables
        api.report().inputs[str(path)] = digest
    model = None
    if options.get("packed_precedence") == PACKED_MODEL_ID:
        model = packed_view(api, context, options, fresh=fresh_packed)["model"]
        if not model["usable"]:
            gap("PACKED_PRECEDENCE_NOT_ANALYSED", "Strings/", model["reason"])
    cl = api.toolkit_sibling("container_layer") if options.get("packed_precedence") == PACKED_MODEL_ID else None

    def canonical(path):
        return cl.container_key(path, api.ni_key)

    def model_hit(key):
        return None if model is None or not model["usable"] else model["by_key"].get(key)

    def model_extra(hit):
        """The unchanged gap plus what the model said about this key, so a reviewer sees an unresolved key was asked."""
        if model is None or not model["usable"]:
            return {}
        return {"model_outcome": hit["outcome"] if hit is not None else "NOT_LISTED"}

    selected, blocked, modelled = [], [], {}
    for (stem_key, kind), g in sorted(groups.items()):
        matches = plugins.get(stem_key, [])
        label = "Strings/" + g["stem"] + "_english." + kind
        if len(matches) != 1:
            gap("STRING_TABLE_PLUGIN_UNKNOWN" if not matches else "STRING_TABLE_PLUGIN_AMBIGUOUS", label,
                "no active receipt-known plugin owns this table name" if not matches else "several active plugins share this stem")
            continue
        plugin_mod, facts = matches[0]
        out_rel = "Strings/" + facts["name"].rsplit(".", 1)[0] + "_english." + kind
        try:
            localized = plugin_localized(api, context, plugin_mod, facts["name"])
        except (OSError, ValueError) as exc:
            gap("PLUGIN_HEADER_UNREADABLE", out_rel, str(exc)[:160])
            continue
        if not localized:
            gap("PLUGIN_NOT_LOCALIZED", out_rel, "the plugin does not use string tables")
        elif unexamined:
            blocked.append(out_rel)
        elif g["loose"] and g["packed"]:
            hit = None if model is None or not model["usable"] else model_hit(canonical(g["loose"][0][1]))
            if (hit is not None and hit["outcome"] == "LOOSE_OVER_PACKED" and hit["winner"] is not None
                    and hit["winner"].get("kind") == "loose" and hit["winner"].get("mod") == g["loose"][0][0]["id"]
                    and hit["winner"].get("path") == g["loose"][0][1]):
                modelled[out_rel] = "LOOSE_OVER_PACKED"
                selected.append((out_rel, kind, facts, plugin_mod, g))
            else:
                gap("STRING_TABLE_SOURCE_AMBIGUOUS", out_rel,
                    "loose and packed copies both exist; archive/loose precedence is not proven here, so neither is used",
                    **model_extra(hit))
        else:
            chosen = None
            if len(g["packed"]) > 1:
                hit = None if model is None or not model["usable"] else model_hit(canonical(g["packed"][0]["member"].path))
                winner = hit["winner"] if hit is not None and hit["outcome"] == "PACKED_OVERRIDE" else None
                copies = [p for p in g["packed"] if winner is not None and winner.get("kind") == "archive"
                          and p["mod"]["id"] == winner.get("mod") and p["container"] == winner.get("path")]
                if len(copies) != 1:
                    gap("STRING_TABLE_PACKED_AMBIGUOUS", out_rel,
                        "several archives hold this table and their precedence is not proven here", **model_extra(hit))
                    continue
                g["packed"].remove(copies[0])
                g["packed"].insert(0, copies[0])
                chosen = "PACKED_OVERRIDE"
            refused_winner = {"model_outcome": "PACKED_OVERRIDE_WINNER_REFUSED"} if chosen is not None else {}
            if g["packed"] and not g["packed"][0]["own"]:
                gap("STRING_TABLE_PACKED_FOREIGN_ARCHIVE", out_rel,
                    "the model's winning archive is not this plugin's own archive in its own mod; it is not used" if chosen is not None else
                    "the only packed copy is in an archive that belongs to another plugin; it is not used as this plugin's own table",
                    **refused_winner)
            elif g["packed"] and g["packed"][0]["mod"]["id"] != plugin_mod["id"]:
                gap("STRING_TABLE_PACKED_CROSS_MOD", out_rel,
                    "the model's winning archive is not this plugin's own archive in its own mod; it is not used" if chosen is not None else
                    "the archive and the plugin come from different mods; such a source is observed for ambiguity but not selected",
                    **refused_winner)
            else:
                if chosen is not None:
                    modelled[out_rel] = chosen
                selected.append((out_rel, kind, facts, plugin_mod, g))
    if blocked:
        gap("STRING_TABLES_ARCHIVES_UNEXAMINED", "Strings/", "an archive the game loads for an active plugin could not be examined, so "
            "the absence of other copies is unproven and no table is selected", tables=len(blocked), paths=sorted(blocked)[:64],
            archives=sorted(unexamined))
    selected.sort(key=lambda item: item[0].casefold())
    outputs = {item[0].casefold() for item in selected}
    parents = {str(p).casefold() for low in outputs for p in PurePosixPath(low).parents if str(p) != "."}
    for mod in context["verified"]:
        if any(rel.casefold() in outputs for rel in mod["dirs"]) or any(rel.casefold() in parents for rel in mod["inventory"]):
            fail(api, "FILE_FOLDER_CLASH", "a string table or its parent has ambiguous file/folder providers", "NEEDS_HUMAN")
    raws, total = {}, 0
    packed_by_container = {}
    for item in selected:
        out_rel, kind, facts, plugin_mod, g = item
        if g["loose"]:
            mod, rel, size, digest = g["loose"][0]
            if size > codec.TABLE_LIMIT:
                gap("STRING_TABLE_UNSUPPORTED", out_rel, "TABLE_SIZE: table exceeds the bound")
                continue
            total += size
            if total > codec.AGGREGATE_LIMIT:
                fail(api, "LIMIT", "string-table input exceeds the aggregate byte bound")
            path = mod["path"].joinpath(*PurePosixPath(rel).parts)
            raw = api.audit_read(path, hashes, size, "winning string table " + rel)
            if hashlib.sha256(raw).hexdigest() != digest:
                fail(api, "SOURCE_CHANGED", "string table bytes differ from the audited inventory")
            api.report().inputs[str(path)] = digest
            raws[out_rel] = raw
        else:
            packed_by_container.setdefault((g["packed"][0]["mod"]["folder"], g["packed"][0]["container"]), []).append(item)
    budget = codec.Budget()
    for (folder, rel), items in sorted(packed_by_container.items()):
        first = items[0][4]["packed"][0]
        keys = [item[4]["packed"][0]["member"].key for item in items]
        try:
            with open_container(api, first["mod"]["path"] / rel, first["size"]) as handle:
                _, members = codec.extract_members(handle, first["size"], first["digest"], keys, charge, budget)
        except codec.CodecError as exc:
            if exc.code == "ARCHIVE_CHANGED":
                fail(api, "SOURCE_CHANGED", "archive bytes differ from the audited inventory: " + str(exc)[:160])
            for item in items:
                gap("STRING_TABLE_UNSUPPORTED", item[0], exc.code + ": " + str(exc)[:160], container=rel)
            continue
        except (OSError, ValueError) as exc:
            fail(api, "SOURCE_CHANGED", "archive cannot be read as audited: " + str(exc)[:160])
        for item in items:
            raw = members[item[4]["packed"][0]["member"].key]
            total += len(raw)
            if total > codec.AGGREGATE_LIMIT:
                fail(api, "LIMIT", "string-table input exceeds the aggregate byte bound")
            raws[item[0]] = raw
    rows, sources, tables = [], [], {}
    for out_rel, kind, facts, plugin_mod, g in selected:
        raw = raws.get(out_rel)
        if raw is None:
            continue
        try:
            table = codec.parse_table(raw, kind)
        except codec.CodecError as exc:
            gap("STRING_TABLE_UNSUPPORTED", out_rel, exc.code + ": " + str(exc)[:160])
            continue
        loose = g["loose"][0] if g["loose"] else None
        provider = loose[0] if loose else g["packed"][0]["mod"]
        rights = context["declared"]["candidates"][provider["id"]]["rights"]
        permitted = rights["translate"] == "allowed" and rights["modify"] == "allowed" and bool(rights["evidence"])
        skipped, unsupported, queued, candidates, undecodable = {}, {}, {}, [], 0

        def count(bucket, name):
            bucket[name] = bucket.get(name, 0) + 1
        for sid, _ in table.entries:
            try:
                text = codec.decode_text(table.text(sid), encoding)
            except codec.CodecError:
                undecodable += 1
                continue
            if not text.strip():
                count(skipped, "blank")
                continue
            try:
                escaped = codec.escape_text(text)
            except codec.CodecError as exc:
                count(unsupported, exc.code.lower())
                continue
            if api.is_untranslatable(escaped, rules):
                count(skipped, "untranslatable")
            elif not api.validate_translation(escaped, escaped, rules):
                count(skipped, "already_target")
            elif not re.search(r"[^\W\d_]", escaped):
                count(skipped, "no_letters")
            elif len(escaped) > MAX_ESCAPED:
                count(unsupported, "too_long")
            else:
                candidates.append((sid, escaped))
        if undecodable:  # a string that cannot be decoded cannot be kept as its value either, so the table is not used at all
            gap("STRING_TABLE_UNSUPPORTED", out_rel, "TEXT_UNDECODABLE: strings are not decodable under the chosen source rule (" +
                encoding + "); the table is not used", strings=undecodable)
            continue
        if unsupported:
            gap("STRING_TEXT_UNSUPPORTED", out_rel, "some strings cannot be queued as one-line text; they are never translated and keep "
                "their decoded value, written as UTF-8 if the table is rebuilt", strings=sum(unsupported.values()),
                reasons=dict(sorted(unsupported.items())))
        norm = []
        if candidates and permitted:  # untouched strings that a rebuilt, entirely UTF-8 table must rewrite
            try:
                norm = codec.normalization(table, encoding, {sid for sid, _ in candidates})
            except codec.CodecError as exc:
                gap("STRING_TABLE_UNSUPPORTED", out_rel, exc.code + ": " + str(exc)[:160])
                continue
        if candidates and not permitted:
            gap("TRANSLATION_RIGHTS_UNRESOLVED", out_rel, "provider translation/modification rights are unresolved",
                candidate=provider["id"], strings=len(candidates))
        elif candidates:
            for sid, escaped in candidates:
                key = "%08X" % sid
                rows.append({"id": api.queue_id(out_rel, key), "profile": context["receipt"]["profile"]["name"], "mod": provider["folder"],
                             "file": out_rel, "file_sha256": hashlib.sha256(raw).hexdigest(), "key": key, "source": escaped,
                             "target": "", "issues": api.validate_translation(escaped, escaped, rules), "format": codec.FORMAT})
                queued[sid] = escaped
                if used_rows + len(rows) > MAX_ROWS:
                    fail(api, "LIMIT", "translation queue exceeds the row limit")
        digest = hashlib.sha256(raw).hexdigest()
        entry = {"path": out_rel, "kind": kind, "format": codec.FORMAT, "encoding": encoding, "candidate": provider["id"],
                 "mod": provider["folder"], "origin": "loose" if loose else "packed", "bytes": len(raw), "sha256": digest,
                 "plugin": {"name": facts["name"], "candidate": plugin_mod["id"], "mod": plugin_mod["folder"],
                            "sha256": plugin_mod["inventory"][facts["name"]][1], "localized": True},
                 "strings": len(table.entries), "queued": len(queued), "normalized": len(norm),
                 "normalized_sha256": codec.normalization_digest(norm),
                 "state": "QUEUED" if queued else "RIGHTS_UNRESOLVED" if candidates else "NO_TEXT_WORK",
                 "not_queued": dict(sorted(skipped.items())), "unsupported": dict(sorted(unsupported.items()))}
        if loose:
            entry["providers"] = [{"mod": m["id"], "bytes": s, "sha256": d} for m, _, s, d in g["loose"]]
        else:
            packed = g["packed"][0]
            member = packed["member"]
            entry["container"] = {"path": packed["container"], "bytes": packed["size"], "sha256": packed["digest"],
                                  "version": packed["archive"].version, "flags": packed["archive"].flags}
            entry["member"] = {"path": member.path.replace("\\", "/"), "stored_bytes": member.stored, "compressed": member.compressed,
                               "codec": ("lz4-frame" if packed["archive"].version == 105 else "zlib") if member.compressed else "stored",
                               "bytes": len(raw), "sha256": digest}
        if out_rel in modelled:      # every model-selected source is visibly marked as unqualified
            entry["precedence"] = {"model": PACKED_MODEL_ID, "outcome": modelled[out_rel], "qualified": False}
            gap("STRING_TABLE_PRECEDENCE_MODELLED", out_rel, "selected by the runtime-unqualified archive precedence model")
        sources.append(entry)
        if queued:
            tables[out_rel.casefold()] = {"table": table, "raw": raw, "kind": kind, "queued": queued, "normalized": norm}
    return {"rows": rows, "sources": sources, "containers": containers, "gaps": gaps, "tables": tables}


def collect_inline(api, context, rules, options, used_rows):
    """Receipt-known, active, non-localized plugins as queue rows of their allowlisted inline text fields.

    A plugin is a source only when exactly one receipt mod provides its (active) file name, the file is a plain file of the
    audited bytes within the codec's source bound (8 MiB; the overlay may grow to 16 MiB), its TES4 header and record/group framing parse strictly (tools/localization_inline.py:
    sizes, depth, counts, bounded decompression, FormID master context, supported form versions), it is not localized (that text
    lives in string tables, the separate string-table option) and the provider has translate AND modify rights with evidence.
    Only the codec's explicit record/subrecord allowlist is read; a multi-line value becomes one row per line (the separators are
    never edited). Everything else is an explicit, aggregated gap with its reason, or a counted skip inside the plugin's entry;
    nothing is skipped silently. Each translated plugin is later written as a same-name private overlay, never in place.

    With an explicit selection (options["inline_plugins"]) the whole-trial audit and the active receipt-known plugin map are unchanged and
    complete first, and every selected name must resolve in that map (an absent or inactive name refuses the run, never an empty success). The
    name-ambiguity check still runs for every plugin before the selector applies, so a selection never picks one of several providers. Plugins
    that were not selected are not read, hashed or parsed; each becomes the aggregated gap INLINE_PLUGIN_NOT_SELECTED. Selected plugins pass
    every check above unchanged: naming a plugin never forces an unsupported, localized or rights-unresolved one into the queue."""
    codec = inline_module(api)
    encoding = options["string_source_encoding"]
    selected = inline_selected(api, options)
    hashes = context["hashes"]
    active_keys = {api.name_key(n) for n in context["active"]}
    plugins = {}
    for mod in context["verified"]:
        for facts in context["facts"][mod["id"]]["plugins"]:
            if api.name_key(facts["name"]) in active_keys:
                plugins.setdefault(api.name_key(facts["name"]), []).append((mod, facts))
    selected_keys = None
    if selected is not None:
        selected_keys = {api.name_key(name) for name in selected}
        absent = [name for name in selected if api.name_key(name) not in plugins]
        if absent:
            fail(api, "INLINE_SELECTION_UNKNOWN", "selected plugins are not active receipt-known plugins of this trial: " + ", ".join(absent[:8]) +
                 (" (and " + str(len(absent) - 8) + " more)" if len(absent) > 8 else ""))
    pending, sources, rows, retained, retained_bytes = {}, [], [], {}, 0

    def gap(code, name, detail, strings=0, candidate=None):
        item = pending.setdefault(code, {"code": code, "path": "plugins", "detail": detail, "plugins": 0, "strings": 0,
                                         "names": [], "candidates": []})
        item["plugins"] += 1
        item["strings"] += strings
        item["names"].append(name)
        if candidate is not None and candidate not in item["candidates"]:
            item["candidates"].append(candidate)

    def count(bucket, name):
        bucket[name] = bucket.get(name, 0) + 1
    for key, matches in sorted(plugins.items()):
        if len(matches) != 1:
            gap("PLUGIN_AMBIGUOUS", matches[0][1]["name"], "several receipt mods provide this plugin name; the winning plugin is not unique "
                "here, so no overlay can be proven for it")
            continue
        mod, facts = matches[0]
        name = facts["name"]
        if selected_keys is not None and key not in selected_keys:
            gap("INLINE_PLUGIN_NOT_SELECTED", name, "the plugin was not named in the explicit plugin selection; it was not read, parsed or translated "
                "(a deliberate partial run, not full-language coverage)")
            continue
        size, digest = mod["inventory"][name]
        if size > codec.PLUGIN_LIMIT:
            gap("PLUGIN_TOO_LARGE", name, "the plugin is larger than the source bound (" + str(codec.PLUGIN_LIMIT) + " bytes), so it is "
                "not read; a source within it may grow into an overlay of up to " + str(codec.OUTPUT_LIMIT) + " bytes")
            continue
        path = mod["path"] / name
        try:
            raw = api.audit_read(path, hashes, size, "inline plugin " + name)
        except (OSError, api._AuditShape, api._AuditChanged) as exc:
            fail(api, "SOURCE_CHANGED", name + " cannot be read as audited: " + type(exc).__name__)
        if hashlib.sha256(raw).hexdigest() != digest:
            fail(api, "SOURCE_CHANGED", "plugin bytes differ from the audited inventory")
        api.report().inputs[str(path)] = digest
        try:
            scan = codec.scan_plugin(raw, encoding)
        except codec.CodecError as exc:
            gap("PLUGIN_UNSUPPORTED", name, "the plugin's framing, header or limits are not supported (" + exc.code + "); it is not used")
            continue
        if scan.localized:
            gap("PLUGIN_LOCALIZED", name, "the plugin keeps its text in string tables; the separate string-table option handles that, "
                "not this one")
            continue
        rights = context["declared"]["candidates"][mod["id"]]["rights"]
        permitted = rights["translate"] == "allowed" and rights["modify"] == "allowed" and bool(rights["evidence"])
        skipped, unsupported, candidates = {}, {}, []
        for field in scan.fields:
            texts, _ = codec.split_lines(field.text)
            if len(texts) > codec.MAX_SEGMENTS:
                count(unsupported, "too_many_lines")
                continue
            for number, text in enumerate(texts):
                if not text.strip():
                    count(skipped, "blank")
                    continue
                try:
                    escaped = codec.escape_line(text)
                except codec.CodecError as exc:
                    count(unsupported, exc.code.lower())
                    continue
                if api.is_untranslatable(escaped, rules):
                    count(skipped, "untranslatable")
                elif not api.validate_translation(escaped, escaped, rules):
                    count(skipped, "already_target")
                elif not re.search(r"[^\W\d_]", api.PLACEHOLDER.sub("", escaped)):
                    count(skipped, "no_letters")
                elif len(escaped) > MAX_ESCAPED:
                    count(unsupported, "too_long")
                else:
                    candidates.append((field, number, escaped))
        queued = {}
        if candidates and not permitted:
            gap("TRANSLATION_RIGHTS_UNRESOLVED", name, "provider translation/modification rights are unresolved", len(candidates), mod["id"])
        elif candidates:
            for field, number, escaped in candidates:
                row_key = codec.row_key(field, number)
                rows.append({"id": api.queue_id(name, row_key), "profile": context["receipt"]["profile"]["name"], "mod": mod["folder"],
                             "file": name, "file_sha256": digest, "key": row_key, "source": escaped, "target": "",
                             "issues": api.validate_translation(escaped, escaped, rules), "format": codec.FORMAT})
                queued[row_key] = escaped
                if used_rows + len(rows) > MAX_ROWS:
                    fail(api, "LIMIT", "translation queue exceeds the row limit")
        queued_fields = {codec.field_key(field): field for field, _, _ in candidates} if queued else {}
        sources.append({
            "path": name, "kind": "plugin", "format": codec.FORMAT, "encoding": encoding, "candidate": mod["id"], "mod": mod["folder"],
            "priority": context["receipt"]["modlist_priority"].index(mod["folder"]),
            "rights": {"translate": rights["translate"], "modify": rights["modify"], "evidence": list(rights["evidence"])},
            "bytes": size, "sha256": digest, "localized": False, "masters": list(scan.masters), "records": scan.records,
            "groups": scan.groups, "fields": len(scan.fields), "supported_fields_sha256": codec.supported_digest(scan),
            "fallback_fields": sum(1 for field in scan.fields if field.fallback), "queued": len(queued),
            "queued_fields": len(queued_fields), "normalized_fields": sum(1 for field in queued_fields.values() if field.fallback),
            "state": "QUEUED" if queued else "RIGHTS_UNRESOLVED" if candidates else "NO_TEXT_WORK",
            "not_queued": dict(sorted(skipped.items())), "unsupported": dict(sorted(unsupported.items())),
            "records_skipped": dict(sorted(scan.skipped.items()))})
        if queued:
            retained_bytes += size
            if retained_bytes > INLINE_RETAIN_LIMIT or len(retained) >= MAX_FILES:
                fail(api, "LIMIT", "translated plugins exceed the retained source byte or file bound")
            retained[name.casefold()] = {"raw": raw, "scan": scan, "queued": queued}
    gaps = []
    for code, item in sorted(pending.items()):
        item["names"] = sorted(item["names"], key=str.casefold)[:INLINE_GAP_NAMES]
        item["candidates"] = sorted(item["candidates"])[:INLINE_GAP_NAMES]
        gaps.append(item)
    return {"rows": rows, "sources": sources, "gaps": gaps, "plugins": retained}


def binary_view(binary):
    """What two observations of the optional string-table or inline-plugin sources must agree on, never the retained bytes."""
    return None if binary is None else {key: binary[key] for key in ("sources", "containers", "gaps") if key in binary}


def translation_source(api, context, rules, mod, rel, size, digest, table, used_rows, packed=None, personal=None):
    """The unchanged loose-table queue/rights projection, shared with packed sources. With the personal basis (G4a) a right that is `unknown` (never a recorded
    `restricted`) also permits the table, the entry records basis OWNER_PERSONAL_USE, and a table that breaks a bound is refused as TableRefused (the caller
    records a gap) instead of failing the run."""
    rights = context["declared"]["candidates"][mod["id"]]["rights"]
    catalogue_allowed = rights["translate"] == "allowed" and rights["modify"] == "allowed" and bool(rights["evidence"])
    personal_allowed = personal is not None and "restricted" not in (rights["translate"], rights["modify"])
    permitted = catalogue_allowed or personal_allowed
    rows, gaps, queued, needs = [], [], 0, 0
    for key, source in table:
        if api.is_untranslatable(source, rules) or not api.validate_translation(source, source, rules):
            continue
        needs += 1
        if not permitted:
            continue
        if len(source) > 8192 or len(key) > 512 or any(ord(ch) < 32 or ord(ch) == 127 for ch in source + key):
            if personal is not None:
                raise TableRefused("STRING_SHAPE")
            fail(api, "STRING_SHAPE", "a queued key/value exceeds the bounded, control-free translation format")
        identifier = api.queue_id(rel, key)
        rows.append({"id": identifier, "profile": context["receipt"]["profile"]["name"], "mod": mod["folder"],
                     "file": rel, "file_sha256": digest, "key": key, "source": source, "target": "",
                     "issues": api.validate_translation(source, source, rules)})
        queued += 1
        if used_rows + len(rows) > MAX_ROWS:
            if personal is not None:
                raise TableRefused("ROW_LIMIT")
            fail(api, "LIMIT", "translation queue exceeds the row limit")
    state = "QUEUED" if queued else "RIGHTS_UNRESOLVED" if needs else "NO_TEXT_WORK"
    if needs and not permitted:
        gaps.append({"code": "TRANSLATION_RIGHTS_UNRESOLVED", "candidate": mod["id"], "path": rel, "strings": needs})
    entry = {"path": rel, "candidate": mod["id"], "mod": mod["folder"], "bytes": size,
             "sha256": digest, "keys": len(table), "queued": queued, "state": state}
    if queued and personal_allowed and not catalogue_allowed:
        entry["basis"] = PERSONAL_BASIS   # the owner's own acceptance of risk, never author permission
    if packed is not None:
        entry.update({"packed": packed["packed"], "precedence": packed["precedence"]})
    return rows, entry, gaps


def refused_entry(mod, rel, size, digest):
    return {"path": rel, "candidate": mod["id"], "mod": mod["folder"], "bytes": size, "sha256": digest, "keys": 0, "queued": 0, "state": "TABLE_REFUSED"}


def collect(api, context, rules, options=None, personal=None):
    mode = localization_mode(options)
    by_folder = {v["folder"]: v for v in context["verified"]}
    priority = context["doc"].get("profile", {}).get("enabled")
    if priority != context["receipt"]["modlist_priority"] or set(priority) != set(by_folder):
        fail(api, "PRIORITY", "actual profile priority differs from the complete receipt-known provider set")
    winners = {}
    for folder in priority:  # modlist.txt/receipt order is highest priority first
        mod = by_folder[folder]
        for rel, (size, digest) in mod["inventory"].items():
            if api.is_translation_file(rel.casefold()):
                parts = PurePosixPath(rel).parts
                if len(parts) < 3 or any(p in ("", ".", "..") for p in parts):
                    fail(api, "PATH", "translation source has an unsafe relative path")
                for part in parts:
                    api._pv_file_name(part, "translation source path component")
                winners.setdefault(rel.casefold(), (mod, rel, size, digest))
    interface = packed_view(api, context, options) if mode != "loose" and options.get("packed_interface") == PACKED_MODEL_ID else None
    if interface is not None:
        for low, item in interface["packed"].items():
            winners[low] = (item["mod"], item["path"], item["bytes"], item["sha256"])
    over_count = 0
    if len(winners) > MAX_FILES:
        if personal is None:
            fail(api, "LIMIT", "too many winning loose translation tables")
        kept = sorted(winners)[:MAX_FILES]   # the personal basis: the first MAX_FILES tables, the rest one recorded gap
        over_count = len(winners) - MAX_FILES
        winners = {low: winners[low] for low in kept}
    parent_paths = {str(parent).casefold() for low in winners for parent in PurePosixPath(low).parents if str(parent) != "."}
    for mod in context["verified"]:
        if any(rel.casefold() in winners for rel in mod["dirs"]) or any(rel.casefold() in parent_paths for rel in mod["inventory"]):
            fail(api, "FILE_FOLDER_CLASH", "a table or its parent has ambiguous file/folder providers", "NEEDS_HUMAN")
    rows, files, originals, gaps, total = [], [], {}, [] if interface is None else list(interface["gaps"]), 0
    if over_count:
        gaps.append({"code": "TABLE_REFUSED:FILE_COUNT", "strings": over_count})
    def refuse(mod, rel, size, digest, code):
        files.append(refused_entry(mod, rel, size, digest))
        gaps.append({"code": "TABLE_REFUSED:" + code, "candidate": mod["id"], "path": rel})
    for low, (mod, rel, size, digest) in sorted(winners.items()):
        total += size
        if size > FILE_LIMIT or total > LIMIT:
            if personal is None:
                fail(api, "LIMIT", "loose translation input exceeds bounded file/total byte limits")
            total -= size
            refuse(mod, rel, size, digest, "FILE_LIMIT" if size > FILE_LIMIT else "LIMIT")
            continue
        packed = None if interface is None else interface["packed"].get(low)
        path = mod["path"].joinpath(*PurePosixPath(rel).parts)
        if packed is None:
            raw = api.audit_read(path, context["hashes"], size, "winning translation " + rel)
            if hashlib.sha256(raw).hexdigest() != digest:
                fail(api, "SOURCE_CHANGED", "translation bytes differ from the audited inventory")
            try:
                table = decode_table(api, raw, rel)
            except api.ModopsError as exc:
                code = str(getattr(exc, "code", "")).removeprefix("TRIAL_LOCALIZATION_")
                if personal is None or code not in SKIPPABLE_TABLE_CODES:
                    raise
                api.report().inputs[str(path)] = digest
                refuse(mod, rel, size, digest, code)
                continue
        else:
            raw, table = packed["raw"], packed["table"]
        if interface is not None and low in interface["withheld"]:
            files.append({"path": rel, "candidate": mod["id"], "mod": mod["folder"], "bytes": size,
                          "sha256": digest, "keys": len(table), "queued": 0, "state": "PACKED_PRECEDENCE_UNRESOLVED"})
            originals[low] = (raw, table)
            api.report().inputs[str(path)] = digest
            continue
        try:
            queued_rows, entry, rights_gaps = translation_source(api, context, rules, mod, rel, size, digest, table, len(rows), packed, personal)
        except TableRefused as skipped:
            api.report().inputs[str(path)] = digest
            refuse(mod, rel, size, digest, skipped.code)
            continue
        rows.extend(queued_rows)
        files.append(entry)
        gaps.extend(rights_gaps)
        originals[low] = (raw, table)
        if packed is None:
            api.report().inputs[str(path)] = digest
            if interface is not None and low in interface["shadowed"]:
                files[-1]["shadowed_packed"] = interface["shadowed"][low]
    binary = None
    # Defensive: localization_mode(options) above already rejects inline_plugins outside inline mode.
    if mode != "loose" and "inline_plugins" in options and mode != "inline":
        fail(api, "INLINE_SELECTION", "a plugin selection is only valid with the inline-plugin option")
    if mode in ("binary", "inline"):
        binary = (collect_inline if mode == "inline" else collect_binary)(api, context, rules, options, len(rows))
        rows.extend(binary["rows"])
    raw_queue = jsonl(rows)
    if len(raw_queue) > LIMIT:
        fail(api, "LIMIT", "serialized translation queue exceeds16 MiB")
    return rows, files, originals, gaps, raw_queue, binary


def source_inputs(api, context, rule_sha, options=None, font_in=None, personal=None):
    mode = localization_mode(options)
    inputs = {"receipt_sha256": context["receipt_sha256"], "rules_sha256": rule_sha,
              "modops_sha256": context["doc"]["auditor"]["sha256"],
              "python_version": list(api.sys.version_info[:3]),
              "builder_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if mode == "inline":  # the codec bytes are pinned through queue and build
        inputs["inline_codec_sha256"] = hashlib.sha256(Path(inline_module(api).__file__).read_bytes()).hexdigest()
        inputs["active_plugin_order"] = list(context["active"])  # the actual load order the overlays were derived under
        if options.get("packed_interface") == PACKED_MODEL_ID:
            inputs["codec_sha256"] = hashlib.sha256(Path(codec_module(api).__file__).read_bytes()).hexdigest()
            inputs["container_layer_sha256"] = hashlib.sha256(Path(api.toolkit_sibling("container_layer").__file__).read_bytes()).hexdigest()
    elif mode in ("binary", "loose-packed"):  # the binary codec also extracts packed Interface members
        inputs["codec_sha256"] = hashlib.sha256(Path(codec_module(api).__file__).read_bytes()).hexdigest()
        if options.get("packed_precedence") == PACKED_MODEL_ID or options.get("packed_interface") == PACKED_MODEL_ID:
            inputs["container_layer_sha256"] = hashlib.sha256(Path(api.toolkit_sibling("container_layer").__file__).read_bytes()).hexdigest()
    if font_in is not None:  # the exact selection bytes and the static inspector are pinned through queue and build
        inputs["font_selection_sha256"] = font_in["sha256"]
        inputs["font_coverage_sha256"] = hashlib.sha256(Path(font_module(api).__file__).read_bytes()).hexdigest()
    if personal is not None:  # the policy, consent and amendment-section hashes and the flag: any change between export and build is QUEUE_STALE
        inputs["personal_use"] = dict(personal["inputs"])
    return inputs


def recheck(api, args, context, rule_sha, source, rows, files, options=None, binary=None, font_run=None, gaps=None):
    font_in = None if font_run is None else font_run["input"]
    rules, later_sha = rules_snapshot(api, args)
    later = audit_context(api, args)
    later_personal = personal_context(api, args, options)   # a fresh status: a policy, consent or amendment change meanwhile changes the inputs below
    later_rows, later_files, _, later_gaps, _, later_binary = collect(api, later, rules, options, later_personal)
    if (later["snapshot"] != context["snapshot"] or later_sha != rule_sha or
            source_inputs(api, later, later_sha, options, font_in, later_personal) != source or later_rows != rows or later_files != files or
            (gaps is not None and later_gaps != gaps) or binary_view(later_binary) != binary_view(binary)):
        fail(api, "SOURCE_CHANGED", "source trial, rules, tables or producer changed; no completion marker may be published")
    if font_run is not None:  # selection bytes/identity, then the whole config/library observation, must be the frozen one
        font_call(api, font_module(api).recheck, api, font_in, font_run["state"], later,
                  font_packed_resolver(api, later, font_in, options))


def package_candidates(api, manifest, context, overlays, typed, binary_overlays=None, inline_overlays=None):
    """One private archive per exact source provider; never attribute a mixed-author bundle to one upstream page.
    Explicit typing is off only for v1; v4 has typed interface-text archives without plugin overlay arguments.
    With binary_overlays (string tables, v2 only) each provider gets one further archive of string tables; with
    inline_overlays (same-name plugin overlays, v3 only) one further archive of plugins."""
    provenance = {item["path"].casefold(): item for item in manifest["source_files"]}
    groups, bprov, bgroups, igroups = {}, {}, {}, {}
    for rel, raw in overlays.items():
        if not api.is_translation_file(rel.casefold()) or rel.casefold() not in provenance:
            fail(api, "PACKAGE_SCOPE", "only bound loose English-table overlays may enter a localization package")
        groups.setdefault(provenance[rel.casefold()]["candidate"], {})[rel] = raw
    if binary_overlays is not None:
        bprov = {item["path"].casefold(): item for item in manifest["binary_sources"]}
        for rel, raw in binary_overlays.items():
            if rel.casefold() not in bprov:
                fail(api, "PACKAGE_SCOPE", "only bound string-table overlays may enter a string-table package")
            bgroups.setdefault(bprov[rel.casefold()]["candidate"], {})[rel] = raw
    if inline_overlays is not None:
        iprov = {item["path"].casefold(): item for item in manifest["inline_sources"]}
        for rel, raw in inline_overlays.items():
            if rel.casefold() not in iprov or not inline_module(api).plugin_name_ok(rel):
                fail(api, "PACKAGE_SCOPE", "only bound plugin overlays may enter an inline-plugin package")
            igroups.setdefault(iprov[rel.casefold()]["candidate"], {})[rel] = raw
    outputs, candidates, archives = {}, [], []
    plan = [(source_id, "", members) for source_id, members in sorted(groups.items())]
    if typed:
        plan = ([(source_id, "interface-text", members) for source_id, _, members in plan] +
                [(source_id, "string-tables", members) for source_id, members in sorted(bgroups.items())] +
                [(source_id, "inline-plugins", members) for source_id, members in sorted(igroups.items())])
    for source_id, content, members in plan:
        source_candidate = context["declared"]["candidates"][source_id]
        source_archive = source_candidate["source"]["sha256"]
        if not isinstance(source_archive, str) or len(source_archive) != 64 or any(c not in "0123456789abcdef" for c in source_archive):
            fail(api, "PACKAGE_SOURCE", "localized packages require the exact source archive digest")
        if sum(len(raw) for raw in members.values()) > LIMIT:
            fail(api, "PACKAGE_LIMIT", "a source-provider package exceeds the16 MiB archive limit")
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
            for rel, raw in sorted(members.items()):
                member = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
                member.create_system = 0
                member.external_attr = 0x20
                member.compress_type = zipfile.ZIP_STORED
                archive.writestr(member, raw)
                if stream.tell() > LIMIT:
                    fail(api, "PACKAGE_LIMIT", "localized archive exceeds the16 MiB limit")
        payload = stream.getvalue()
        if len(payload) > LIMIT:
            fail(api, "PACKAGE_LIMIT", "localized archive including its directory exceeds16 MiB")
        digest = hashlib.sha256(payload).hexdigest()
        cid = "generated-zhtw-" + digest[:24]
        name = cid + ".zip"
        if name in outputs:
            fail(api, "PACKAGE_COLLISION", "different source providers produced a colliding archive identity")
        candidate = {"id": cid, "name": cid, "version": "0-zhtw-" + digest[:24], "family": cid,
                     "categories": ["localization"],
                     "source": {"community": "generated", "page_url": source_candidate["source"]["page_url"],
                                "release": "local-translation-" + digest[:24], "file_id": digest, "file_name": name,
                                "sha256": digest, "hash_trust": "unverified", "retrieval": {"route": "manual"}},
                     "rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown", "evidence": []},
                     "cost": "unknown", "runtime": {"supports": [], "status": "unknown", "evidence": []},
                     "skse": {"plugins": False, "status": "not-applicable", "evidence": []},
                     "install": {"fomod": "none", "choose": []}, "resources": "unknown", "ranking": "unreviewed",
                     "localization": {"zh_tw": "unknown"}, "conflicts": "unknown", "generators": "unknown",
                     "dependencies": [{"kind": "required", "any_of": [{"id": source_id, "version": source_candidate["version"]}],
                                       "reason": "Loose tables copied from this exact receipt-bound winning provider; overlay follows its source"}]}
        if content == "interface-text" and manifest.get("options", {}).get("packed_interface") == PACKED_MODEL_ID:
            candidate["dependencies"][0]["reason"] = ("Interface translation tables copied from this exact receipt-bound provider (loose or packed); "
                                                      "loose overlay follows its source, archive precedence is runtime-unqualified")
        if content == "string-tables":
            candidate["dependencies"][0]["reason"] = ("String tables rebuilt from this exact receipt-bound provider (loose or packed); "
                                                      "overlay follows its source")
            for plugin_id in sorted({bprov[rel.casefold()]["plugin"]["candidate"] for rel in members} - {source_id}):
                candidate["dependencies"].append({"kind": "required", "any_of": [{"id": plugin_id,
                                                  "version": context["declared"]["candidates"][plugin_id]["version"]}],
                                                  "reason": "Plugin that owns these string tables; the tables only apply with it"})
        if content == "inline-plugins":
            candidate["dependencies"][0]["reason"] = ("Same-name plugin overlay copied from this exact receipt-bound provider with only allowlisted "
                                                      "inline text fields changed; it must be installed after and win over its source")
        candidates.append(candidate)
        outputs[name] = payload
        archive = {"candidate": cid, "source_candidate": source_id, "source_version": source_candidate["version"],
                   "source_archive_sha256": source_archive, "name": name, "bytes": len(payload), "sha256": digest, "members": sorted(members)}
        if typed:
            archive["content"] = content
        archives.append(archive)
    if not candidates:
        fail(api, "PACKAGE_EMPTY", "an empty overlay is not an install candidate")
    listed = (manifest["files"] if not typed else
              {"files": manifest["files"], "inline_files": manifest["inline_files"]} if inline_overlays is not None else
              {"files": manifest["files"], "binary_files": manifest["binary_files"]} if binary_overlays is not None else
              {"files": manifest["files"]})
    tables_sha = hashlib.sha256(api.plan_json_bytes(listed)).hexdigest()
    catalogue = {"schema": api.NEW_PLAN_CANDIDATES,
                 "catalogue": {"id": "zhtw-overlay-" + tables_sha[:24], "qualification": "unreviewed", "reviewed_on": "unknown",
                               "evidence": ["Generated local translations, not upstream publications; each page_url identifies that archive's sole source provider",
                                            "Source receipt SHA256 " + manifest["inputs"]["receipt_sha256"],
                                            "Rules SHA256 " + manifest["inputs"]["rules_sha256"],
                                            "Translated JSONL SHA256 " + manifest["translated_sha256"],
                                            "Output table inventory SHA256 " + tables_sha,
                                            "Exact source-version dependencies are seeded facts, not compatibility or linguistic approval"]},
                 "candidates": candidates}
    api.plan_candidates(catalogue)
    raw_catalogue = api.plan_json_bytes(catalogue)
    api.plan_input("unreviewed-candidates.json", "localization candidate catalogue", data=raw_catalogue)
    outputs["unreviewed-candidates.json"] = raw_catalogue
    return outputs, {"archives": archives,
                     "catalogue": {"name": "unreviewed-candidates.json", "bytes": len(raw_catalogue),
                                   "sha256": hashlib.sha256(raw_catalogue).hexdigest()},
                     "qualification": "unreviewed", "authorizes_install": False,
                     "integration": "review and compose with exact source candidates, then plan/acquire/install a separate new-game trial"}


def publish(api, args, manifest, outputs, before_commit):
    """Publish the byte outputs under one owned ledger and one exclusive completion marker."""
    out, pins, check_output = args.semantic_guard
    if not args.execute:
        api.report().skipped = True
        return
    if shutil.disk_usage(out.parent).free < sum(len(raw) for raw in outputs.values()) + (256 << 20):
        fail(api, "SPACE", "isolated artifact must retain256 MiB free space", "DEFER")
    check_output()
    ledger, written = {}, {}
    args.semantic_owned = api.tm_mkdir_owned(out, pins, ledger)
    for rel, raw in sorted(outputs.items()):
        path = out.joinpath(*PurePosixPath(rel).parts)
        for parent in reversed(list(path.parents)):
            if parent == out or not parent.is_relative_to(out):
                continue
            presence = api.ni_lookup(parent)
            if presence == "absent":
                api.tm_mkdir_owned(parent, pins, ledger)
            elif presence != "present" or not any(Path(owned) == parent and entry[0] == "dir" for owned, entry in ledger.items()):
                fail(api, "FOREIGN_OUTPUT", "an output subdirectory is foreign or cannot be inspected", "ROLLBACK_FAILED")
            api.tm_check_pins(pins)
        check_output()
        identity = api.tm_write_new(path, raw, pins)
        actual, seen = api.tm_plain_file(path, LIMIT, "written localization artifact", args.audit_hash_budget)
        if identity != seen or actual != raw:
            fail(api, "WRITE_MISMATCH", "written localization artifact changed", "ROLLBACK_FAILED")
        written[rel] = identity
    before_commit()
    check_output()
    for rel, raw in outputs.items():
        actual, identity = api.tm_plain_file(out.joinpath(*PurePosixPath(rel).parts), LIMIT,
                                            "localization pre-publication recheck", args.audit_hash_budget)
        if identity != written[rel] or actual != raw:
            fail(api, "WRITE_MISMATCH", "artifact changed before completion publication", "ROLLBACK_FAILED")
    raw_manifest = api.plan_json_bytes(manifest)
    api.plan_input(out / "manifest.json", "localization manifest", allow_null=True, data=raw_manifest)
    pending, final = out / ".manifest.pending.json", out / "manifest.json"
    identity = api.tm_write_new(pending, raw_manifest, pins)
    actual, seen = api.tm_plain_file(pending, LIMIT, "localization completion marker", args.audit_hash_budget)
    if identity != seen or actual != raw_manifest:
        fail(api, "WRITE_MISMATCH", "completion marker changed", "ROLLBACK_FAILED")
    check_output()
    api._acq_publish(pending, final)
    for rel in outputs:
        api.report().output(out.joinpath(*PurePosixPath(rel).parts))
    api.report().output(final)


def run(api, args):
    if not hasattr(args, "semantic_guard"):
        destinations(api, args)
    options = run_options(api, args)
    mode = localization_mode(options)
    inline = mode == "inline"
    font_in, font_run = font_options(api, args), None
    rules, rule_sha = rules_snapshot(api, args)
    context = audit_context(api, args)
    personal = personal_context(api, args, options)   # None for every direct command line: only the autopilot's adapter sets the token
    rows, files, originals, gaps, raw_queue, binary = collect(api, context, rules, options, personal)
    source = source_inputs(api, context, rule_sha, options, font_in, personal)
    manifest = {"schema": QUEUE, "status": "QUEUE_READY" if rows else "NO_TEXT_WORK", "inputs": source,
                "source_files": files, "queue": {"name": "queue.jsonl", "bytes": len(raw_queue),
                "sha256": hashlib.sha256(raw_queue).hexdigest(), "rows": len(rows)}, "gaps": gaps,
                "scope": "receipt-known winning loose English translation tables only",
                "activated": False, "runtime_ready": False, "accepted": False,
                "coverage_gaps": ["packed resources", "plugin strings and dialogue", "fonts and rendered UI/MCM",
                                  "external/base-game providers", "runtime and linguistic review"]}
    if inline:
        manifest.update({
            "schema": QUEUE_V3, "options": options, "inline_sources": binary["sources"], "inline_gaps": binary["gaps"],
            "scope": "receipt-known winning loose English translation tables and the allowlisted inline text fields of receipt-known, active, "
                     "non-localized plugins (record signature + subrecord signature allowlist of tools/localization_inline.py); a translated "
                     "plugin becomes a same-name private overlay, never an edit in place",
            "coverage_gaps": ["every record/subrecord outside the explicit allowlist, including conditional and union fields, aliases, scripts "
                              "and text whose structural context is not proven (counted per plugin as skipped)",
                              "localized plugins and string tables (the separate string-table option, not combinable in one run)",
                              "plugins listed in inline_gaps: ambiguous, too large, unsupported framing/limits, rights unresolved",
                              *(["plugins not named by options.inline_plugins (INLINE_PLUGIN_NOT_SELECTED in inline_gaps): neither read, parsed nor "
                                 "translated; a selected subset is not full-language coverage, rights review, installation or runtime acceptance"]
                                if "inline_plugins" in options else []),
                              "records or text that a later plugin or an archive overrides in the game: record override chains are not analysed",
                              "whether the game renders UTF-8 text from a non-localized plugin: fonts, engine support and game VFS/INI behavior",
                              "base-game, Creation Club or other external providers", "scripts, fonts and rendered UI/MCM",
                              "runtime and linguistic review"]})
    elif mode == "binary":
        manifest.update({
            "schema": QUEUE_V2, "options": options, "binary_sources": binary["sources"], "binary_containers": binary["containers"],
            "binary_gaps": binary["gaps"],
            "scope": "receipt-known winning loose English translation tables and receipt-known plugin string tables (loose, or packed "
                     "in the owning plugin's own archive with no loose copy) only; rebuilt tables are entirely UTF-8",
            "coverage_gaps": ["plugin records with inline or non-localized strings, and dialogue outside string tables",
                              "string tables of base-game, Creation Club or other external providers",
                              "archives and tables listed in binary_gaps, including archive names beyond <plugin>.bsa and <plugin> - Textures.bsa",
                              "archives listed in game INI files and every other archive-loading rule not established here",
                              "archive load order and loose/archive precedence in the game, which are not observed",
                              "scripts, fonts and rendered UI/MCM", "runtime and linguistic review"]})
    elif mode == "loose-packed":
        manifest.update({"schema": QUEUE_V4, "options": options})
        manifest["coverage_gaps"][0] = "packed translation files are modelled (runtime-unqualified); other packed resources stay excluded"
    if mode != "loose" and options.get("packed_interface") == PACKED_MODEL_ID:
        manifest["scope"] += "; packed Interface/Translations files are modelled, runtime-unqualified, and emitted as loose overlays"
        if mode != "loose-packed":
            manifest["coverage_gaps"].append("packed translation files are modelled (runtime-unqualified); other packed resources stay excluded")
    if font_in is not None:  # optional static font inspection: frozen selection plus the advisory SOURCE-corpus membership, never acceptance
        font = font_module(api)
        font_state = font_call(api, font.inspect, api, context, font_in, font_packed_resolver(api, context, font_in, options))
        manifest["font_selection"] = font_state["block"]
        manifest["font_source_coverage"] = font_call(api, font.evaluate, font_state, font_source_corpus(api, rows, inline))
        manifest["coverage_gaps"] = list(manifest["coverage_gaps"]) + list(font_state["block"]["gaps"])
        font_run = {"input": font_in, "state": font_state}
    outputs = {"queue.jsonl": raw_queue}
    if args.cmd == "build-trial-localization":
        root = Path(args.queue_root).absolute()
        if not api.ni_plain_dir(root, "queue root", "TRIAL_LOCALIZATION_QUEUE_INVALID"):
            fail(api, "QUEUE_INVALID", "source queue root is absent")
        queue_pins = []
        for folder in reversed([root, *root.parents]):
            api.tm_pin_existing(folder, queue_pins)
        queue_manifest_raw, _ = api.tm_plain_file(root / "manifest.json", LIMIT, "source queue manifest", args.audit_hash_budget)
        saved, queue_binding = api.plan_input(root / "manifest.json", "source queue manifest", allow_null=True, data=queue_manifest_raw)
        saved_font = saved.get("font_selection") if isinstance(saved, dict) else None
        saved_font_sha = saved_font.get("selection", {}).get("sha256") if isinstance(saved_font, dict) and isinstance(saved_font.get("selection"), dict) else None
        if (saved_font is None) != (font_in is None) or (font_in is not None and saved_font_sha != font_in["sha256"]):
            fail(api, "FONT_OPTION_MISMATCH", "the font selection of this build is not the one frozen in the source queue (a queue without a selection "
                 "cannot be built with one, and a queue with one cannot be built without it or with different bytes)")
        if inline and isinstance(saved, dict) and isinstance(saved.get("options"), dict) and \
                saved["options"].get("inline_plugins") != options.get("inline_plugins"):
            fail(api, "INLINE_SELECTION_MISMATCH", "the plugin selection of this build is not the one frozen in the source queue (a queue without a "
                 "selection cannot be built with one, and a queue with one cannot be built without it or with a different list)")
        if saved != manifest:
            fail(api, "QUEUE_STALE", "source queue is not the current receipt/rules/table projection")
        saved_queue, _ = api.tm_plain_file(root / "queue.jsonl", LIMIT, "source queue rows", args.audit_hash_budget)
        if saved_queue != raw_queue:
            fail(api, "QUEUE_CHANGED", "queue rows no longer match their source manifest")
        translated, translated_id = api.tm_plain_file(Path(args.translated), LIMIT, "translated rows", args.audit_hash_budget)
        if personal is not None:
            check_assembly(api, personal["token"], translated)
        expected, received = {row["id"]: row for row in rows}, {}
        for number, line in enumerate(translated.splitlines(), 1):
            if not line.strip():
                fail(api, "TRANSLATED_SHAPE", "blank lines are not translated rows")
            row, _ = api.plan_input(args.translated, "translated row " + str(number), data=line)
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in expected or row["id"] in received:
                fail(api, "TRANSLATED_SHAPE", "unknown, missing or duplicate translation identity")
            original = expected[row["id"]]
            if set(row) != set(original) or any(row[k] != original[k] for k in original if k != "target"):
                fail(api, "TRANSLATED_CHANGED", "translation changed source or routing metadata")
            problem = translated_row_problem(api, original, row["target"], rules, inline)
            if problem:
                fail(api, problem[0], problem[1], "NEEDS_HUMAN")
            received[row["id"]] = row
        if set(received) != set(expected):
            fail(api, "TRANSLATION_INCOMPLETE", "not every permitted queued string has a valid target", "NEEDS_HUMAN")
        updates, binary_updates, inline_updates = {}, {}, {}
        for row in received.values():
            if inline and row.get("format") == inline_module(api).FORMAT:
                inline_updates.setdefault(row["file"].casefold(), {})[row["key"]] = inline_module(api).unescape_line(row["target"])
            elif row.get("format") is not None:
                binary_updates.setdefault(row["file"].casefold(), {})[int(row["key"], 16)] = codec_module(api).unescape_text(row["target"])
            else:
                updates.setdefault(row["file"].casefold(), {})[row["key"]] = row["target"]
        outputs, written, font_values = {}, [], []
        for item in files:
            low = item["path"].casefold()
            if low not in updates:
                continue
            raw, table = originals[low]
            merged = api.merge_translation_keys(raw, updates[low])
            wanted = [(key, updates[low].get(key, value)) for key, value in table]
            font_values.extend(value for _, value in wanted)  # the merged (translated plus unchanged) values of every written loose table
            if decode_table(api, merged, item["path"]) != wanted:
                fail(api, "MERGE_MISMATCH", "overlay changed unexpected keys or values")
            outputs[item["path"]] = merged
            written.append({"path": item["path"], "bytes": len(merged), "sha256": hashlib.sha256(merged).hexdigest()})
        binary_written, binary_outputs, inline_written, inline_outputs = [], {}, [], {}
        if inline:
            codec = inline_module(api)
            encoding = options["string_source_encoding"]
            for entry in binary["sources"]:
                targets = inline_updates.get(entry["path"].casefold())
                if not targets:
                    continue
                info = binary["plugins"][entry["path"].casefold()]
                if set(targets) != set(info["queued"]):
                    fail(api, "MERGE_MISMATCH", "translated ids differ from the queued ids of " + entry["path"])
                try:
                    built, replacements = codec.apply_targets(info["scan"], targets)
                    checked = codec.inspect_overlay(info["raw"], built, encoding)
                except codec.CodecError as exc:
                    if exc.code in ("OUTPUT_SIZE", "PLUGIN_SIZE"):  # translated text grew the plugin past the overlay bound: no partial artifact
                        fail(api, "OUTPUT_TOO_LARGE", entry["path"] + ": the translated overlay would be larger than the " +
                             str(codec.OUTPUT_LIMIT) + "-byte overlay bound (" + exc.code + "); this run publishes nothing, and the "
                             "plugin cannot be localized by this option")
                    fail(api, "MERGE_MISMATCH", entry["path"] + ": " + exc.code + ": " + str(exc)[:160])
                if (checked["replacements"] != replacements or checked["normalized"] != entry["normalized_fields"] or
                        len(replacements) != entry["queued_fields"]):
                    fail(api, "MERGE_MISMATCH", "the rebuilt plugin's changed fields differ from the queued ones for " + entry["path"])
                inline_outputs[entry["path"]] = built
                inline_written.append({"path": entry["path"], "bytes": len(built), "sha256": hashlib.sha256(built).hexdigest(),
                                       "format": codec.FORMAT, "source_sha256": entry["sha256"], "changed": len(replacements),
                                       "queued": len(targets), "encoding": encoding, "normalized": checked["normalized"],
                                       "fields_sha256": checked["fields_sha256"],
                                       "supported_fields_sha256": entry["supported_fields_sha256"]})
            if {p.casefold() for p in outputs} & {p.casefold() for p in inline_outputs}:
                fail(api, "PACKAGE_COLLISION", "an inline-plugin overlay collides with a loose-text overlay")
        elif mode == "binary":
            codec = codec_module(api)
            encoding = options["string_source_encoding"]
            for entry in binary["sources"]:
                targets = binary_updates.get(entry["path"].casefold())
                if not targets:
                    continue
                info = binary["tables"][entry["path"].casefold()]
                if set(targets) != set(info["queued"]):
                    fail(api, "MERGE_MISMATCH", "translated ids differ from the queued ids of " + entry["path"])
                try:
                    built = codec.rebuild_table(info["table"], targets, encoding)
                    codec.verify_rebuild(info["raw"], built, info["kind"], targets, encoding)
                    normalized = codec.normalization(info["table"], encoding, set(targets))
                except codec.CodecError as exc:
                    fail(api, "MERGE_MISMATCH", entry["path"] + ": " + exc.code + ": " + str(exc)[:160])
                if (len(normalized) != entry["normalized"] or codec.normalization_digest(normalized) != entry["normalized_sha256"] or
                        normalized != info["normalized"]):
                    fail(api, "MERGE_MISMATCH", "the UTF-8 normalization of untouched strings differs from the queued one for " + entry["path"])
                binary_outputs[entry["path"]] = built
                binary_written.append({"path": entry["path"], "bytes": len(built), "sha256": hashlib.sha256(built).hexdigest(),
                                       "format": codec.FORMAT, "source_sha256": entry["sha256"], "changed": len(targets),
                                       "encoding": encoding, "normalized": len(normalized),
                                       "normalized_sha256": codec.normalization_digest(normalized)})
            if {p.casefold() for p in outputs} & {p.casefold() for p in binary_outputs}:
                fail(api, "PACKAGE_COLLISION", "a string-table output collides with a loose-text overlay")
        manifest = dict(manifest, schema={"loose": ARTIFACT, "loose-packed": ARTIFACT_V4, "binary": ARTIFACT_V2, "inline": ARTIFACT_V3}[mode],
                        status="BUILT_UNVERIFIED" if written or binary_written or inline_written else "NO_TEXT_WORK",
                        queue_manifest_sha256=queue_binding["sha256"], translated_sha256=hashlib.sha256(translated).hexdigest(),
                        files=written)
        if personal is not None:  # the label travels with the artifact; the translator identity is the sidecar the token names
            manifest.update(basis=PERSONAL_BASIS, label=PERSONAL_LABEL, translator=dict(personal["token"]["sidecar"]))
        if inline:
            manifest["inline_files"] = inline_written
        elif mode == "binary":
            manifest["binary_files"] = binary_written
        if font_run is not None:  # the exact accepted translated rows plus the merged values of the written loose tables, membership only
            font = font_module(api)
            texts = {row_id: row_text(api, row, inline, "target") for row_id, row in received.items()}
            target = font_target_corpus(api, rows, options, inline, texts, font_values)
            manifest["font_target_coverage"] = font_call(api, font.evaluate, font_run["state"], target)
        if getattr(args, "package", False) and (written or binary_written or inline_written):
            packages, description = package_candidates(api, manifest, context, outputs, typed=mode != "loose",
                                                       binary_overlays=binary_outputs if mode == "binary" else None,
                                                       inline_overlays=inline_outputs if inline else None)
            outputs.update(binary_outputs)
            outputs.update(inline_outputs)
            if set(packages) & set(outputs):
                fail(api, "PACKAGE_COLLISION", "package output collides with an overlay member")
            outputs.update(packages)
            manifest["package"] = description
        else:
            outputs.update(binary_outputs)
            outputs.update(inline_outputs)
        frozen_rules, _ = api.tm_plain_file(Path(args.translation_rules), LIMIT, "artifact rules snapshot", args.audit_hash_budget)
        if hashlib.sha256(frozen_rules).hexdigest() != rule_sha:
            fail(api, "RULES_CHANGED", "rules changed before their exact snapshot was retained")
        outputs["translation-rules.json"] = frozen_rules
        manifest["translation_rules"] = {"name": "translation-rules.json", "bytes": len(frozen_rules), "sha256": rule_sha}
        def input_recheck():
            api.tm_check_pins(queue_pins)
            now, identity = api.tm_plain_file(Path(args.translated), LIMIT, "translated rows recheck", args.audit_hash_budget)
            queued, _ = api.tm_plain_file(root / "queue.jsonl", LIMIT, "source queue rows recheck", args.audit_hash_budget)
            stored, _ = api.tm_plain_file(root / "manifest.json", LIMIT, "source queue manifest recheck", args.audit_hash_budget)
            if now != translated or identity != translated_id or queued != saved_queue or stored != queue_manifest_raw:
                fail(api, "INPUT_CHANGED", "translation or queue artifacts changed")
        api.report().inputs[str(root / "manifest.json")] = queue_binding["sha256"]
        api.report().inputs[str(args.translated)] = hashlib.sha256(translated).hexdigest()
    else:
        input_recheck = lambda: None
    if font_run is not None:  # the exact selection bytes travel with the artifact so a later reader can re-derive the frozen observation
        if font_module(api).SELECTION_FILE in outputs:
            fail(api, "FONT_OUTPUT_COLLISION", "the retained font selection collides with another output")
        outputs[font_module(api).SELECTION_FILE] = font_in["raw"]
    api.report().sections["trial_localization"] = manifest
    def all_rechecks():
        input_recheck()
        recheck(api, args, context, rule_sha, source, rows, files, options, binary, font_run, gaps=gaps)
    all_rechecks()
    publish(api, args, manifest, outputs, all_rechecks)
    if args.execute and args.cmd == "build-trial-localization":
        api.report().human("TRIAL_LOCALIZATION_UNACCEPTED", "isolated loose-table overlay" + (" and same-name inline-plugin overlays" if inline else
                           " and string-table overrides" if mode == "binary" else "") +
                           (" including packed interface text emitted as loose overlays" if mode != "loose" and
                            options.get("packed_interface") == PACKED_MODEL_ID else "") +
                           " only; not installed, enabled, linguistically reviewed or runtime accepted")
    else:
        api.report().add("TRIAL_LOCALIZATION_SCOPE", "info", str(args.out_root), "queue preparation only; skipped rights and broader language coverage remain explicit gaps")
    if inline and "inline_plugins" in options:
        api.report().add("TRIAL_LOCALIZATION_INLINE_SELECTION", "info", str(args.out_root),
                         str(len(options["inline_plugins"])) + " explicitly selected plugin(s); every other active plugin is an INLINE_PLUGIN_NOT_SELECTED gap, neither "
                         "read nor translated: a partial-language run, not full-list coverage, rights review, installation or runtime acceptance")
    if font_run is not None:
        api.report().add("TRIAL_LOCALIZATION_FONT_SCOPE", "info", str(args.out_root),
                         "static font code-table membership of the selected aliases only: conditional config selection, not glyph shapes, rendering, "
                         "the game's real font selection, text-to-alias mapping or full-language coverage; no font was acquired, changed or installed")
    print(f"{args.cmd}: {manifest['status']}; {len(rows)} permitted strings; no live writes or language/runtime acceptance" +
          ("; font membership is static and advisory only" if font_run is not None else ""))
