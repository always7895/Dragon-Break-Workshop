"""System-One calibration schema, evaluator, binding check and gate (slice S3a). Standard library only.

A calibration is EVIDENCE for a later gate, never a PASS by itself. This module defines the documents (the answers any
producer writes, the labels the owner chooses, the calibration derived from both), the exact-arithmetic evaluator
that turns held-out frames into counts, rates and a status, and the per-frame gate that S5b will call during an observed
launch. No gate is configured in `config/autonomy-policy.json` and no calibration exists, so every question is FAIL
(`NO_GATE`) until the owner adds gates and a calibration is produced. Who labels frames, the thresholds and the limits are
owner decisions; this code ships none of them.

Documents (closed schemas, size-limited, no BOM, no duplicate keys, no NaN/Infinity; malformed input raises SystemOneError):

* `modops.system-one-answers.v1`: producer, weights hash, the questions asked and one result row per frame.
* `modops.system-one-labels.v1`: frames with a split (`tuning` or `held_out`), a source and yes/no labels per question.
* `modops.system-one-calibration.v1`: written by `calibrate`, bound to the gates, the weights, the producer, the
  resolution and the UI scale; `load_calibration` re-derives every rate, interval and status and refuses a difference.

Every comparison against a threshold uses exact rational arithmetic (`fractions.Fraction(str(number))`), so a rate equal to
its limit is exactly at the limit. Wilson intervals are floats and are disclosed, never compared. Only `held_out` frames of
`real_capture` origin count in the metrics. An UNSURE answer never passes, at calibration or at runtime.

Residuals: the calibration and the answers are authenticated only procedurally (a process with the user's write access can
forge both, the "Accepted residual" of AGENTS.md); the producer's `config_sha256` is trusted as the producer wrote it, since
this module cannot check what it covers; the model files are bound by hash, the server process that loads them is not.
"Thresholds declared in advance" is procedural. The owner commits the gates before the held-out labels and answers exist. Re-running `calibrate` after a gate edit on the same held-out set is not detected (same-user limit).

CLI: `calibrate`, `show` and `model-hash`; no other command.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from fractions import Fraction

ANSWERS_SCHEMA = "modops.system-one-answers.v1"
LABELS_SCHEMA = "modops.system-one-labels.v1"
CALIBRATION_SCHEMA = "modops.system-one-calibration.v1"
UNSURE = "UNSURE"
YES_NO = ["yes", "no"]
SOURCES = ("real_capture", "synthetic")
SPLITS = ("tuning", "held_out")
QUESTION_KEY = r"[a-z][a-z0-9_]{0,39}"
PRODUCER_NAME = r"[a-z0-9][a-z0-9._-]{0,63}"
UI_SCALE = r"[A-Za-z0-9._-]{1,32}"
MAX_QUESTIONS = 32
MAX_FRAMES = 100000
ANSWERS_LIMIT = 64 << 20
LABELS_LIMIT = 64 << 20
CALIBRATION_LIMIT = 4 << 20
MAX_MODEL_FILES = 20000  # the one bound on the entries (files and folders, root excluded) a model walk may visit
CHUNK = 1 << 20
REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT: junctions, symbolic links, mount points
WILSON_Z = 1.959963984540054
REASONS = ("NO_GATE", "ANSWER_MISSING", "TOO_FEW_FRAMES", "PRECISION_BELOW", "RECALL_BELOW", "FNR_ABOVE", "RATE_UNDEFINED")
MISMATCH_FIELDS = ("WEIGHTS", "PRODUCER", "RESOLUTION", "UI_SCALE", "QUESTION")
RUNTIME_FIELDS = ("weights_sha256", "producer", "resolution", "ui_scale", "questions")
COUNT_FIELDS = ("yes", "no", "tp", "fp", "tn", "fn", "tuning_frames")
DERIVED_FIELDS = ("counts", "precision", "recall", "false_negative_rate", "false_positive_rate", "status", "reasons")
DEFAULT_POLICY = Path(__file__).resolve().parents[1] / "config" / "autonomy-policy.json"


class SystemOneError(ValueError):
    """A refused input. `code` is a closed identifier, `detail` a short human sentence."""

    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def _autonomy():
    """The sibling tools/autonomy.py, loaded by path (it does not need the toolkit API) under the toolkit's own module key."""
    key = "_modops_bundled_autonomy"
    module = sys.modules.get(key)
    if module is None:
        spec = importlib.util.spec_from_file_location(key, Path(__file__).resolve().with_name("autonomy.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(key, None)
            raise
    return module


def _require(ok, detail):
    if not ok:
        raise ValueError(detail)


def _match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _hex(value):
    return _match(r"[0-9a-f]{64}", value)


def _integer(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _probability(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool) and
            not (isinstance(value, float) and not math.isfinite(value)) and 0 <= value <= 1)


def _size(value):
    return isinstance(value, list) and len(value) == 2 and all(_integer(v, 1, 65535) for v in value)


def _as_size(value):
    """A [width, height] pair from a list or tuple, else None."""
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(_integer(v, 1, 65535) for v in value):
        return (value[0], value[1])
    return None


def _exact(number):
    """The exact rational of a JSON number: the decimal its shortest representation spells."""
    return Fraction(str(number))


def _canonical(value):
    return _autonomy()._canonical(value)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _guarded(code, work):
    """Run `work()`; any schema ValueError becomes SystemOneError(code, ...), a typed error passes through."""
    try:
        return work()
    except SystemOneError:
        raise
    except (ValueError, RecursionError) as exc:
        raise SystemOneError(code, str(exc) or exc.__class__.__name__) from exc


def _decode(raw, code):
    if not isinstance(raw, (bytes, bytearray)):
        raise SystemOneError(code, "document bytes required")
    return _guarded(code, lambda: _autonomy()._decode(bytes(raw)))


def _object(value, keys, where):
    _autonomy()._object(value, keys, where)


def _check_questions(questions):
    """The closed `questions` map of an answers document: 1 to 32 entries {text, options}."""
    _require(isinstance(questions, dict) and 1 <= len(questions) <= MAX_QUESTIONS, "questions: 1 to 32 entries required")
    for key, record in questions.items():
        _require(_match(QUESTION_KEY, key), "questions: bad key")
        _object(record, ("text", "options"), "question")
        _require(isinstance(record["text"], str) and 1 <= len(record["text"]) <= 2000, "question text")
        options = record["options"]
        _require(isinstance(options, list) and 2 <= len(options) <= 8, "question options: 2 to 8 required")
        _require(all(isinstance(o, str) and 1 <= len(o) <= 64 and o != UNSURE for o in options), "question option")
        _require(len(set(options)) == len(options), "question options must be distinct")


def _check_row(row, questions):
    """One result row against the questions map (also the gate's check of the runtime result)."""
    _object(row, ("sha256", "size", "answers"), "result")
    _require(_hex(row["sha256"]), "result sha256")
    _require(_size(row["size"]), "result size")
    answers = row["answers"]
    _require(isinstance(answers, dict) and len(answers) <= MAX_QUESTIONS, "result answers")
    for key, entry in answers.items():
        _require(isinstance(key, str) and key in questions, "result answer for an unknown question")
        _object(entry, ("answer", "probabilities"), "answer")
        options = questions[key]["options"]
        _require(isinstance(entry["answer"], str) and (entry["answer"] == UNSURE or entry["answer"] in options), "answer outside the options")
        probabilities = entry["probabilities"]
        _require(isinstance(probabilities, dict) and set(probabilities) == set(options), "probabilities must cover exactly the options")
        _require(all(_probability(v) for v in probabilities.values()), "probability outside [0, 1]")


def _check_producer(producer):
    _object(producer, ("name", "config_sha256"), "producer")
    _require(_match(PRODUCER_NAME, producer["name"]), "producer name")
    _require(_hex(producer["config_sha256"]), "producer config_sha256")


def parse_answers(raw):
    """Validate the exact bytes of an answers document and return it. Mixed frame sizes are allowed here; `calibrate` refuses them."""
    def work():
        if isinstance(raw, (bytes, bytearray)) and len(raw) > ANSWERS_LIMIT:  # the library entry point holds the limit itself, not only the CLI reader
            raise SystemOneError("ANSWERS_INVALID", "document exceeds the size limit")
        doc = _decode(raw, "ANSWERS_INVALID")
        _object(doc, ("schema", "producer", "weights_sha256", "questions", "results"), "answers")
        _require(doc["schema"] == ANSWERS_SCHEMA, "answers schema")
        _check_producer(doc["producer"])
        _require(_hex(doc["weights_sha256"]), "weights_sha256")
        _check_questions(doc["questions"])
        results = doc["results"]
        _require(isinstance(results, list) and 1 <= len(results) <= MAX_FRAMES, "results: 1 to 100000 rows required")
        seen = set()
        for row in results:
            _check_row(row, doc["questions"])
            if row["sha256"] in seen:
                raise SystemOneError("ANSWERS_DUPLICATE_FRAME", "a frame hash occurs twice in the results")
            seen.add(row["sha256"])
        return doc
    return _guarded("ANSWERS_INVALID", work)


def parse_labels(raw):
    """Validate the exact bytes of a labels document and return it."""
    def work():
        if isinstance(raw, (bytes, bytearray)) and len(raw) > LABELS_LIMIT:
            raise SystemOneError("LABELS_INVALID", "document exceeds the size limit")
        doc = _decode(raw, "LABELS_INVALID")
        _object(doc, ("schema", "frames"), "labels")
        _require(doc["schema"] == LABELS_SCHEMA, "labels schema")
        frames = doc["frames"]
        _require(isinstance(frames, list) and 1 <= len(frames) <= MAX_FRAMES, "frames: 1 to 100000 rows required")
        seen = {}
        for frame in frames:
            _object(frame, ("sha256", "source", "split", "labels"), "frame")
            _require(_hex(frame["sha256"]), "frame sha256")
            _require(isinstance(frame["source"], str) and frame["source"] in SOURCES, "frame source")
            _require(isinstance(frame["split"], str) and frame["split"] in SPLITS, "frame split")
            labels = frame["labels"]
            _require(isinstance(labels, dict) and len(labels) <= MAX_QUESTIONS, "frame labels")
            _require(all(_match(QUESTION_KEY, k) and isinstance(v, str) and v in YES_NO for k, v in labels.items()), "frame label")
            if frame["split"] == "held_out" and frame["source"] != "real_capture":
                raise SystemOneError("LABELS_HELD_OUT_NOT_REAL", "a held_out frame must be a real_capture")
            if frame["sha256"] in seen:
                raise SystemOneError("LABELS_HASH_IN_BOTH_SPLITS" if seen[frame["sha256"]] != frame["split"] else "LABELS_DUPLICATE_FRAME",
                                     "a frame hash occurs twice in the labels")
            seen[frame["sha256"]] = frame["split"]
        return doc
    return _guarded("LABELS_INVALID", work)


def _gates_section(policy):
    """The validated system_one section of a policy (or of a load_policy pair); raises SystemOneError(POLICY_INVALID)."""
    policy = policy[1] if isinstance(policy, tuple) and len(policy) == 2 else policy
    if not isinstance(policy, dict):
        raise SystemOneError("POLICY_INVALID", "a policy mapping is required")
    return _guarded("POLICY_INVALID", lambda: _autonomy().system_one_gates(policy))


def gates_sha256(policy):
    """SHA-256 of the canonical gate section of the policy (of {"questions": {}} when it has none)."""
    return _sha(_canonical(_gates_section(policy)))


def question_sha256(record):
    """The binding of one question: canonical JSON of its text and options."""
    return _sha(_canonical({"text": record["text"], "options": record["options"]}))


def _question_matches(record, text_sha256):
    """True when the observed question record hashes to the calibrated one; a malformed record never matches."""
    try:
        return (isinstance(record, dict) and set(record) == {"text", "options"} and isinstance(record["text"], str) and
                isinstance(record["options"], list) and question_sha256(record) == text_sha256)
    except (TypeError, ValueError):
        return False


def _gate_passes(kind, answer, p_yes, threshold):
    """The per-frame outcome shared by calibration and runtime: an UNSURE answer never passes."""
    if answer == UNSURE:
        return False
    return p_yes < threshold if kind == "defect" else p_yes >= threshold


# ---- rates, intervals and the status (exact; the Wilson interval is disclosure only)

def _round6(fraction):
    """Round a non-negative Fraction half up to six places and spell it."""
    scaled = (fraction.numerator * 2 * 10**6 + fraction.denominator) // (2 * fraction.denominator)
    return f"{scaled // 10**6}.{scaled % 10**6:06d}"


def _wilson(k, n):
    """The Wilson 95% interval of k out of n (n > 0) as floats clamped to [0, 1]."""
    z2 = WILSON_Z * WILSON_Z
    p = k / n
    denominator = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denominator
    margin = WILSON_Z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _rate(numerator, denominator):
    """A rate as a reduced fraction string, a six-place decimal (display only) and the disclosed Wilson interval; a zero denominator is undefined, never 0 or 1."""
    if denominator == 0:
        return {"numerator": numerator, "denominator": 0, "fraction": None, "decimal": None,
                "wilson95_low": None, "wilson95_high": None, "wilson95_width": None}
    value = Fraction(numerator, denominator)
    low, high = _wilson(numerator, denominator)
    return {"numerator": numerator, "denominator": denominator, "fraction": f"{value.numerator}/{value.denominator}",
            "decimal": _round6(value), "wilson95_low": _round6(Fraction(low)), "wilson95_high": _round6(Fraction(high)),
            "wilson95_width": _round6(Fraction(high) - Fraction(low))}


def _derive(counts, gate):
    """Rates, status and reasons from the recorded counts and the gate of the question (None without a gate)."""
    tp, fp, tn, fn = counts["tp"], counts["fp"], counts["tn"], counts["fn"]
    derived = {"counts": dict(counts), "precision": _rate(tp, tp + fp), "recall": _rate(tp, tp + fn),
               "false_negative_rate": _rate(fn, tp + fn), "false_positive_rate": _rate(fp, fp + tn)}
    reasons = set()
    if gate is None:
        reasons.add("NO_GATE")
    else:
        if tp + fp + tn + fn != counts["yes"] + counts["no"]:
            reasons.add("ANSWER_MISSING")
        if counts["yes"] < gate["min_frames_per_class"] or counts["no"] < gate["min_frames_per_class"]:
            reasons.add("TOO_FEW_FRAMES")
        if tp + fp == 0:
            reasons.add("RATE_UNDEFINED")
        elif Fraction(tp, tp + fp) < _exact(gate["min_precision"]):
            reasons.add("PRECISION_BELOW")
        if tp + fn == 0:
            reasons.add("RATE_UNDEFINED")
        else:
            if Fraction(tp, tp + fn) < _exact(gate["min_recall"]):
                reasons.add("RECALL_BELOW")
            if gate["kind"] == "defect" and Fraction(fn, tp + fn) > _exact(gate["max_false_negative_rate"]):
                reasons.add("FNR_ABOVE")
    derived["reasons"] = [r for r in REASONS if r in reasons]
    derived["status"] = "UNCALIBRATED" if reasons else "CALIBRATED"
    return derived


def calibrate(labels, answers, policy, ui_scale):
    """The calibration document (a dict) from the exact bytes of the labels and the answers, the policy and the UI scale the caller names.

    The status of each question in the answers is CALIBRATED only when its gate and its held-out frames allow it; the document
    is evidence for a later gate and is never a PASS by itself."""
    if not _match(UI_SCALE, ui_scale):
        raise SystemOneError("UI_SCALE_INVALID", "ui_scale must match [A-Za-z0-9._-]{1,32}")
    gates = copy.deepcopy(_gates_section(policy))  # the document owns its copy; the caller's policy is never aliased
    labels_doc, answers_doc = parse_labels(labels), parse_answers(answers)
    questions, results = answers_doc["questions"], answers_doc["results"]
    sizes = {tuple(row["size"]) for row in results}
    if len(sizes) != 1:
        raise SystemOneError("ANSWERS_MIXED_RESOLUTION", "all results of a calibration must share one frame size")
    for key in gates["questions"]:
        if key in questions and questions[key]["options"] != YES_NO:
            raise SystemOneError("ANSWERS_QUESTION_NOT_YES_NO", "a gated question must have the options yes and no, in that order")
    counts = {key: dict.fromkeys(COUNT_FIELDS, 0) for key in questions}
    by_frame = {row["sha256"]: row for row in results}
    for frame in labels_doc["frames"]:
        for key, label in frame["labels"].items():
            if key not in questions:
                raise SystemOneError("LABELS_UNKNOWN_QUESTION", "the labels name a question that the answers do not hold")
            if questions[key]["options"] != YES_NO:
                raise SystemOneError("LABELS_QUESTION_NOT_YES_NO", "a labelled question must have the options yes and no, in that order")
            tally = counts[key]
            if frame["split"] != "held_out":
                tally["tuning_frames"] += 1  # tuning frames are counted, never measured
                continue
            tally[label] += 1
            gate = gates["questions"].get(key)
            row = by_frame.get(frame["sha256"])
            entry = row["answers"].get(key) if row is not None else None
            if gate is None or entry is None:
                continue
            passes = _gate_passes(gate["kind"], entry["answer"], _exact(entry["probabilities"]["yes"]), _exact(gate["decision_threshold"]))
            flagged = (not passes) if gate["kind"] == "defect" else passes  # the predicted positive class
            tally[("tp" if flagged else "fn") if label == "yes" else ("fp" if flagged else "tn")] += 1
    width, height = next(iter(sizes))
    return {"schema": CALIBRATION_SCHEMA, "gates": gates, "gates_sha256": _sha(_canonical(gates)),
            "weights_sha256": answers_doc["weights_sha256"], "producer": answers_doc["producer"],
            "resolution": [width, height], "ui_scale": ui_scale,
            "labels_sha256": _sha(labels), "answers_sha256": _sha(answers),
            "questions": {key: {"text_sha256": question_sha256(questions[key]),
                                **_derive(counts[key], gates["questions"].get(key))} for key in sorted(questions)}}


def calibration_bytes(document):
    """The deterministic bytes of a calibration document (sorted keys, LF)."""
    return (json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def validate_calibration(document):
    """Closed schema, then re-derive every rate, interval and status from the recorded counts and the recorded gates (bound by gates_sha256)."""
    def work():
        _object(document, ("schema", "gates", "gates_sha256", "weights_sha256", "producer", "resolution", "ui_scale",
                           "labels_sha256", "answers_sha256", "questions"), "calibration")
        _require(document["schema"] == CALIBRATION_SCHEMA, "calibration schema")
        _autonomy()._validate_gates(document["gates"])
        _require(_hex(document["gates_sha256"]) and document["gates_sha256"] == _sha(_canonical(document["gates"])),
                 "gates_sha256 does not bind the recorded gates")
        _require(_hex(document["weights_sha256"]), "weights_sha256")
        _check_producer(document["producer"])
        _require(_size(document["resolution"]), "resolution")
        _require(_match(UI_SCALE, document["ui_scale"]), "ui_scale")
        _require(_hex(document["labels_sha256"]) and _hex(document["answers_sha256"]), "input digests")
        questions = document["questions"]
        _require(isinstance(questions, dict) and 1 <= len(questions) <= MAX_QUESTIONS, "questions: 1 to 32 entries required")
        for key, entry in questions.items():
            _require(_match(QUESTION_KEY, key), "question key")
            _object(entry, ("text_sha256",) + DERIVED_FIELDS, "question entry")
            _require(_hex(entry["text_sha256"]), "question text_sha256")
            _object(entry["counts"], COUNT_FIELDS, "counts")
            counts = entry["counts"]
            _require(all(_integer(counts[f], 0, MAX_FRAMES) for f in COUNT_FIELDS), "counts")
            _require(counts["tp"] + counts["fn"] <= counts["yes"] and counts["fp"] + counts["tn"] <= counts["no"], "counts are inconsistent")
            derived = _derive(counts, document["gates"]["questions"].get(key))
            for field in DERIVED_FIELDS:
                if _canonical(entry[field]) != _canonical(derived[field]):
                    raise SystemOneError("CALIBRATION_INVALID", f"{key}: the recorded {field} differs from its re-derivation")
        return document
    return _guarded("CALIBRATION_INVALID", work)


def load_calibration(path):
    """Read, decode and validate a calibration file; the recorded values are never trusted, always re-derived."""
    raw = _read_input(path, CALIBRATION_LIMIT, "CALIBRATION_INVALID")
    return validate_calibration(_decode(raw, "CALIBRATION_INVALID"))


# ---- the gate

def _gate(key, result, runtime, calibration, policy):
    try:
        gate = _gates_section(policy)["questions"].get(key) if isinstance(key, str) else None
    except SystemOneError:
        gate = None
    if gate is None:
        return "FAIL", "NO_GATE"
    if not isinstance(calibration, dict):
        return "FAIL", "UNCALIBRATED"
    if not _hex(calibration.get("gates_sha256")):  # no well-formed binding to any gates: this is not a calibration, so the policy cannot have changed under it
        return "FAIL", "UNCALIBRATED"
    if calibration.get("gates_sha256") != gates_sha256(policy):
        return "FAIL", "GATES_CHANGED"
    try:
        validate_calibration(calibration)
    except SystemOneError:
        return "FAIL", "UNCALIBRATED"
    entry = calibration["questions"].get(key)
    if entry is None or entry["status"] != "CALIBRATED":
        return "FAIL", "UNCALIBRATED"
    runtime = runtime if isinstance(runtime, dict) else {}
    questions = runtime.get("questions")
    record = questions.get(key) if isinstance(questions, dict) else None
    size = result.get("size") if isinstance(result, dict) else None
    mismatches = {
        "WEIGHTS": runtime.get("weights_sha256") != calibration["weights_sha256"],
        "PRODUCER": runtime.get("producer") != calibration["producer"],
        "RESOLUTION": (_as_size(runtime.get("resolution")) != tuple(calibration["resolution"]) or
                       (size is not None and _as_size(size) != _as_size(runtime.get("resolution")))),
        "UI_SCALE": runtime.get("ui_scale") != calibration["ui_scale"],
        "QUESTION": not _question_matches(record, entry["text_sha256"]),
    }
    for field in MISMATCH_FIELDS:
        if mismatches[field]:
            return "FAIL", "CONFIG_MISMATCH_" + field
    try:
        _require(set(runtime) == set(RUNTIME_FIELDS), "runtime record")
        _check_questions(questions)
        _check_row(result, questions)
        found = result["answers"].get(key)
        _require(found is not None, "no answer for the question in the result")
        p_yes = _exact(found["probabilities"]["yes"])
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        return "FAIL", "ERROR"
    if found["answer"] == UNSURE:
        return "FAIL", "UNSURE"
    passes = _gate_passes(gate["kind"], found["answer"], p_yes, _exact(gate["decision_threshold"]))
    if gate["kind"] == "defect":
        return ("PASS", "NO_DEFECT") if passes else ("FAIL", "DEFECT_PRESENT")
    return ("PASS", "PRESENT") if passes else ("FAIL", "NOT_PRESENT")


def gate(key, result, runtime, calibration, policy):
    """("PASS" | "FAIL", code) for one question on one frame's result row.

    FAIL codes in this order: NO_GATE, GATES_CHANGED, UNCALIBRATED, CONFIG_MISMATCH_{WEIGHTS,PRODUCER,RESOLUTION,UI_SCALE,QUESTION},
    ERROR, UNSURE, DEFECT_PRESENT (kind defect) or NOT_PRESENT (kind positive). PASS codes: NO_DEFECT, PRESENT.
    `runtime` is exactly {weights_sha256, producer, resolution, ui_scale, questions} as the caller observed them; a missing fact
    is the same mismatch as a different one. A calibration that is not a dict, or whose gates_sha256 is not 64 lowercase hex characters,
    is UNCALIBRATED (checked before the GATES_CHANGED comparison). Never raises: anything unforeseen is FAIL ERROR."""
    try:
        return _gate(key, result, runtime, calibration, policy)
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RecursionError):
        return "FAIL", "ERROR"


# ---- the model files

def _refuse_model(detail):
    raise SystemOneError("MODEL_DIR_REFUSED", detail)


def _is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE_POINT)


def _open_model_file(path):
    return open(path, "rb", buffering=0)


def model_files_sha256(model_dir):
    """SHA-256 over the canonical JSON of the sorted [relative POSIX path, size, sha256] of every file under model_dir.

    The walk never follows links: a link, junction or other reparse point, a non-regular entry, more than 20000 entries (files and
    folders together, the root not counted), a folder without any file or an unreadable file raises SystemOneError(MODEL_DIR_REFUSED).
    Files are read in chunks of at most 1 MiB."""
    root = Path(model_dir)
    try:
        info = os.lstat(root)
    except OSError:
        _refuse_model("the model folder cannot be read")
    if _is_link(info) or not stat.S_ISDIR(info.st_mode):
        _refuse_model("the model folder must be a real folder, not a link")
    files, pending, visited = [], [(root, "")], 0
    while pending:
        folder, prefix = pending.pop()
        entries = []
        try:
            with os.scandir(folder) as listing:
                for entry in listing:
                    visited += 1  # one bound for the whole walk: a tree of empty folders is as unbounded as a tree of files
                    if visited > MAX_MODEL_FILES:
                        _refuse_model("more than 20000 entries (files and folders)")
                    entries.append(entry)
        except OSError:
            _refuse_model("a folder cannot be listed")
        entries.sort(key=lambda e: e.name)
        for entry in entries:
            relative = prefix + entry.name
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                _refuse_model("an entry cannot be inspected")
            if _is_link(info):
                _refuse_model("a link or reparse point is refused: " + relative)
            if stat.S_ISDIR(info.st_mode):
                pending.append((Path(entry.path), relative + "/"))
            elif not stat.S_ISREG(info.st_mode):
                _refuse_model("a non-regular entry is refused: " + relative)
            else:
                files.append((relative, Path(entry.path), info.st_size))
    if not files:
        _refuse_model("the model folder holds no file")
    rows = []
    for relative, path, size in sorted(files, key=lambda f: f[0]):
        digest, total = hashlib.sha256(), 0
        try:
            with _open_model_file(path) as stream:
                while True:
                    chunk = stream.read(CHUNK)
                    if not chunk:
                        break
                    digest.update(chunk)
                    total += len(chunk)
        except OSError:
            _refuse_model("a file cannot be read: " + relative)
        if total != size:
            _refuse_model("a file changed while it was read: " + relative)
        rows.append([relative, size, digest.hexdigest()])
    try:
        return _sha(_canonical(rows))
    except ValueError:
        _refuse_model("a file name cannot be encoded")


# ---- the command line

def _read_input(path, limit, code):
    try:
        return _autonomy()._read(path, limit)
    except OSError as exc:
        raise SystemOneError("INPUT_UNREADABLE", f"{Path(path).name} cannot be read") from exc
    except ValueError as exc:
        raise SystemOneError(code, "file exceeds size limit") from exc


def _load_policy(path):
    autonomy = _autonomy()
    try:
        return autonomy.load_policy(path)
    except autonomy.AutonomyPolicyError as exc:
        raise SystemOneError("POLICY_INVALID", f"{exc.code}") from exc


def _line(text):
    return " ".join(str(text).split())


def _show(document, current):
    lines = ["System-One calibration (evidence for a later gate; never a PASS by itself)",
             f"schema {document['schema']}",
             f"weights_sha256 {document['weights_sha256']}",
             f"producer {document['producer']['name']} config_sha256 {document['producer']['config_sha256']}",
             f"resolution {document['resolution'][0]}x{document['resolution'][1]}, ui_scale {document['ui_scale']}",
             f"gates_sha256 {document['gates_sha256']}",
             "gates: CURRENT" if current else "gates: CHANGED since calibration (every gate is FAIL GATES_CHANGED)",
             f"labels_sha256 {document['labels_sha256']}, answers_sha256 {document['answers_sha256']}"]
    for key, entry in document["questions"].items():
        gate_text = document["gates"]["questions"].get(key)
        reasons = ", ".join(entry["reasons"]) if entry["reasons"] else "none"
        lines.append(f"question {key}: {entry['status']} (reasons: {reasons}; gate: {gate_text['kind'] if gate_text else 'none'})")
        lines.append("  counts " + " ".join(f"{field}={entry['counts'][field]}" for field in COUNT_FIELDS))
        for name in ("precision", "recall", "false_negative_rate", "false_positive_rate"):
            rate = entry[name]
            if rate["fraction"] is None:
                lines.append(f"  {name} undefined ({rate['numerator']}/{rate['denominator']})")
            else:
                lines.append(f"  {name} {rate['fraction']} = {rate['decimal']} on n={rate['denominator']}, Wilson 95% interval "
                             f"[{rate['wilson95_low']}, {rate['wilson95_high']}], width {rate['wilson95_width']}")
    return "\n".join(lines)


def _create_only(path, raw):
    """Write `raw` to a path that must not exist; a failed write leaves no file behind."""
    try:
        stream = open(path, "xb")
    except FileExistsError as exc:
        raise SystemOneError("OUT_EXISTS", "the output file exists; calibrations are create-only") from exc
    except OSError as exc:
        raise SystemOneError("OUT_UNWRITABLE", "the output file cannot be created") from exc
    try:
        with stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise SystemOneError("OUT_UNWRITABLE", "the output file cannot be written") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(prog="system_one.py", description="System-One calibration evidence (never a PASS by itself).")
    commands = parser.add_subparsers(dest="command", required=True)
    cal = commands.add_parser("calibrate", help="derive a calibration from labels and answers (create-only output)")
    cal.add_argument("--labels", required=True)
    cal.add_argument("--answers", required=True)
    cal.add_argument("--ui-scale", required=True)
    cal.add_argument("--out", required=True)
    cal.add_argument("--policy", default=str(DEFAULT_POLICY), help="the policy whose system_one gates apply (default: the toolkit's)")
    show = commands.add_parser("show", help="print a calibration with its rates, intervals and widths")
    show.add_argument("--calibration", required=True)
    show.add_argument("--policy", default=str(DEFAULT_POLICY), help="the policy the gates are compared with (default: the toolkit's)")
    model = commands.add_parser("model-hash", help="print the SHA-256 of a model folder's files")
    model.add_argument("--model-dir", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "calibrate":
            document = calibrate(_read_input(args.labels, LABELS_LIMIT, "LABELS_INVALID"), _read_input(args.answers, ANSWERS_LIMIT, "ANSWERS_INVALID"),
                                 _load_policy(args.policy), args.ui_scale)
            raw = calibration_bytes(document)
            _create_only(args.out, raw)
            calibrated = sum(1 for e in document["questions"].values() if e["status"] == "CALIBRATED")
            print(f"CALIBRATION_WRITTEN questions={len(document['questions'])} calibrated={calibrated} sha256={_sha(raw)} (evidence only, never a PASS)")
        elif args.command == "show":
            document = load_calibration(args.calibration)  # re-derived from the recorded gates
            print(_show(document, document["gates_sha256"] == gates_sha256(_load_policy(args.policy))))
        else:
            print(model_files_sha256(args.model_dir))
    except SystemOneError as exc:
        print(f"{exc.code}: {_line(exc.detail)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
