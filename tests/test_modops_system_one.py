"""S3a: System-One calibration schema, evaluator, binding check and gate (tools/system_one.py). Synthetic labels, answers and folders only:
no model, no frame, no save, no launch, no read of the System-One folder."""
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import autonomy as a  # noqa: E402
import system_one as s  # noqa: E402

DEFAULT = (ROOT / a.POLICY_PATH).read_bytes()
SIZE = [1920, 1080]
WEIGHTS = hashlib.sha256(b"weights").hexdigest()
CONFIG = hashlib.sha256(b"producer config").hexdigest()
PRODUCER = {"name": "xor-test", "config_sha256": CONFIG}
QUESTION = {"text": "Is a red health bar visible near the bottom-left corner of the screen?", "options": ["yes", "no"]}
DEFECT = {"kind": "defect", "decision_threshold": 0.5, "min_precision": 0.5, "min_recall": 0.5,
          "max_false_negative_rate": 0.1, "min_frames_per_class": 20}
POSITIVE = {"kind": "positive", "decision_threshold": 0.5, "min_precision": 0.5, "min_recall": 0.5,
            "max_false_negative_rate": None, "min_frames_per_class": 20}
LENIENT = {"min_precision": 0, "min_recall": 0, "max_false_negative_rate": 1}
# a threshold that is neither 0.5 nor equal to any other number of its gate (review finding L0F0)
DEFECT_03 = {"kind": "defect", "decision_threshold": 0.3, "min_precision": 0.6, "min_recall": 0.7, "max_false_negative_rate": 0.25, "min_frames_per_class": 20}
POSITIVE_03 = {"kind": "positive", "decision_threshold": 0.3, "min_precision": 0.6, "min_recall": 0.7, "max_false_negative_rate": None, "min_frames_per_class": 20}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def frame_hash(tag):
    return sha(f"frame:{tag}".encode())


def policy_with(gates=None):
    policy = json.loads(DEFAULT)
    if gates is not None:
        policy["system_one"] = {"questions": gates}
    return policy


def probabilities(p_yes):
    return {"yes": p_yes, "no": round(1 - p_yes, 6)}


def answer(p_yes, text=None):
    return {"answer": text or ("yes" if p_yes >= 0.5 else "no"), "probabilities": probabilities(p_yes)}


def result_row(tag, answers, size=SIZE):
    return {"sha256": frame_hash(tag), "size": list(size), "answers": answers}


def answers_doc(rows, questions=None, **over):
    doc = {"schema": s.ANSWERS_SCHEMA, "producer": copy.deepcopy(PRODUCER), "weights_sha256": WEIGHTS,
           "questions": copy.deepcopy(questions or {"q": QUESTION}), "results": copy.deepcopy(rows)}
    doc.update(over)
    return doc


def labels_frame(tag, label, split="held_out", source="real_capture", key="q"):
    return {"sha256": frame_hash(tag), "source": source, "split": split, "labels": {key: label}}


def labels_doc(frames):
    return {"schema": s.LABELS_SCHEMA, "frames": frames}


class Scenario:
    """Frames labelled for the question "q" plus their answers. Held-out frames flag (p(yes) >= 0.5) or not."""

    def __init__(self, size=SIZE):
        self.frames, self.rows, self.count, self.size = [], [], 0, size

    def add(self, label, p_yes, split="held_out", source="real_capture", text=None, row=True, key="q"):
        tag, self.count = self.count, self.count + 1
        self.frames.append(labels_frame(tag, label, split, source, key))
        if row:
            self.rows.append(result_row(tag, {key: answer(p_yes, text)}, self.size))

    def counts(self, tp=0, fn=0, fp=0, tn=0):
        for label, p_yes, number in (("yes", 0.9, tp), ("yes", 0.1, fn), ("no", 0.9, fp), ("no", 0.1, tn)):
            for _ in range(number):
                self.add(label, p_yes)
        return self

    def build(self):
        return canonical(labels_doc(self.frames)), canonical(answers_doc(self.rows))


def scenario(tp=18, fn=2, fp=2, tn=18, size=SIZE):
    return Scenario(size).counts(tp, fn, fp, tn)


def calibrate(sc, policy, ui_scale="1.0"):
    labels, answers = sc.build()
    return s.calibrate(labels, answers, policy, ui_scale)


def threshold_scenario():
    """20 yes frames (5 at 0.29, 7 at 0.30, 8 at 0.31) and 20 no frames (14 at 0.29, 3 at 0.30, 3 at 0.31): at threshold 0.3 15 yes and 6 no frames are flagged."""
    sc = Scenario()
    for label, p_yes, number in (("yes", 0.29, 5), ("yes", 0.3, 7), ("yes", 0.31, 8), ("no", 0.29, 14), ("no", 0.3, 3), ("no", 0.31, 3)):
        for _ in range(number):
            sc.add(label, p_yes)
    return sc


def gate_set(**over):
    return {"q": {**DEFECT, **over}}


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, raw):
        path = self.root / name
        path.write_bytes(raw)
        return path

    def refused(self, call, code, *args):
        with self.assertRaises(s.SystemOneError) as caught:
            call(*args)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return caught.exception


def edit(doc, path, value=None, remove=False):
    node = doc
    for key in path[:-1]:
        node = node[key]
    if remove:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return doc


class AnswersSchemaTests(TempCase):
    def base(self):
        return answers_doc([result_row(0, {"q": answer(0.9)}), result_row(1, {})])

    def test_valid_document_and_mixed_sizes_are_accepted_by_the_schema(self):
        doc = s.parse_answers(canonical(self.base()))
        self.assertEqual(doc["producer"], PRODUCER)
        mixed = self.base()
        mixed["results"][1]["size"] = [1280, 720]
        s.parse_answers(canonical(mixed))  # one resolution per calibration is calibrate's rule, not the schema's

    def test_closed_sets_at_every_level(self):
        paths = ((), ("producer",), ("questions", "q"), ("results", 0), ("results", 0, "answers", "q"))
        for path in paths:
            for operation in ("add", "remove"):
                with self.subTest(path=path, operation=operation):
                    doc = self.base()
                    node = doc
                    for key in path:
                        node = node[key]
                    if operation == "add":
                        node["unexpected"] = 1
                    else:
                        del node[sorted(node)[0]]
                    self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))

    def test_each_value_refusal(self):
        long_option = "x" * 65
        cases = {
            "schema": (("schema",), [None, "modops.system-one-answers.v0", "modops.system-one-answers.v2"]),
            "producer name": (("producer", "name"), ["", "A", "-x", ".x", "x" * 65, "x y", None, 1]),
            "producer digest": (("producer", "config_sha256"), ["", "A" * 64, "a" * 63, "a" * 65, "a" * 64 + "\n", None, 1]),
            "weights": (("weights_sha256",), ["", "A" * 64, "a" * 63, None, True]),
            "question text": (("questions", "q", "text"), ["", "x" * 2001, None, 1]),
            "options not a list": (("questions", "q", "options"), [None, "yes", {"yes": 1}, ["yes"], ["yes"] * 9, ["yes", "yes"],
                                                                   ["yes", "no", "yes"], ["yes", ""], ["yes", long_option], ["yes", 1],
                                                                   ["yes", "UNSURE"], ["UNSURE", "no"]]),
            "frame hash": (("results", 0, "sha256"), ["", "A" * 64, "a" * 63, None, 1]),
            "frame size": (("results", 0, "size"), [None, [1], [1, 2, 3], [0, 1], [1, 0], [65536, 1], [1, 65536], [1.0, 2], [True, 2], "ab"]),
            "answer value": (("results", 0, "answers", "q", "answer"), ["maybe", "", None, 1, "Yes", "unsure"]),
            "probabilities shape": (("results", 0, "answers", "q", "probabilities"),
                                    [None, [], {}, {"yes": 0.5}, {"yes": 0.5, "no": 0.5, "maybe": 0}, {"yes": 0.5, "nope": 0.5}]),
            "probability out of range": (("results", 0, "answers", "q", "probabilities", "yes"), [1.0000001, -0.0000001, 2, -1, "0.5", None, True, False, [0.5]]),
            "answers not a mapping": (("results", 0, "answers"), [None, [], "q"]),
            "results": (("results",), [None, [], {}, "x"]),
            "questions": (("questions",), [None, [], {}, "x"]),
        }
        for label, (path, values) in cases.items():
            for value in values:
                with self.subTest(label=label, value=repr(value)[:60]):
                    doc = edit(self.base(), path, value)
                    self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))

    def test_question_and_row_counts_and_keys(self):
        for count in (0, 33):
            doc = self.base()
            doc["questions"] = {f"q{i}": QUESTION for i in range(count)}
            doc["results"] = [result_row(0, {})]
            self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        ok = self.base()
        ok["questions"] = {f"q{i}": QUESTION for i in range(32)}
        ok["results"] = [result_row(0, {})]
        s.parse_answers(canonical(ok))
        for key in ("Q", "1q", "a-b", "", "a" * 41, "q\n"):
            doc = self.base()
            doc["questions"] = {key: QUESTION}
            doc["results"] = [result_row(0, {})]
            with self.subTest(key=key):
                self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        doc = self.base()
        doc["results"][0]["answers"]["other"] = answer(0.9)  # an answer for a question the document does not hold
        self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        doc = self.base()
        doc["results"] = []
        self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        with mock.patch.object(s, "MAX_FRAMES", 2):
            doc = self.base()
            doc["results"].append(result_row(2, {}))
            self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        self.assertEqual(s.MAX_FRAMES, 100000)
        self.assertEqual(s.MAX_QUESTIONS, 32)

    def test_probability_boundaries_and_option_boundaries_are_accepted(self):
        doc = self.base()
        doc["results"][0]["answers"]["q"] = {"answer": "UNSURE", "probabilities": {"yes": 0, "no": 1}}
        doc["questions"]["q"] = {"text": "x", "options": ["yes", "no"]}
        s.parse_answers(canonical(doc))
        doc["questions"]["q"] = {"text": "t" * 2000, "options": [f"o{i}" + "x" * 61 for i in range(8)]}
        doc["results"][0]["answers"]["q"] = {"answer": "o0" + "x" * 61, "probabilities": {o: 0.125 for o in doc["questions"]["q"]["options"]}}
        s.parse_answers(canonical(doc))

    def test_question_records_are_refused_on_their_own_without_help_from_the_rows(self):
        variants = {
            "empty text": {"text": "", "options": ["yes", "no"]},
            "text of 2001": {"text": "x" * 2001, "options": ["yes", "no"]},
            "one option": {"text": "t", "options": ["yes"]},
            "nine distinct options": {"text": "t", "options": [f"o{i}" for i in range(9)]},
            "duplicate options": {"text": "t", "options": ["yes", "no", "yes"]},
            "empty option": {"text": "t", "options": ["yes", ""]},
            "option of 65": {"text": "t", "options": ["yes", "x" * 65]},
            "non-string option": {"text": "t", "options": ["yes", 1]},
            "extra field": {"text": "t", "options": ["yes", "no"], "x": 1},
            "options missing": {"text": "t"},
        }
        for label, record in variants.items():
            with self.subTest(label=label):
                self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(answers_doc([result_row(0, {})], questions={"q": record})))
        for record in ({"text": "x" * 2000, "options": ["yes", "no"]}, {"text": "t", "options": [f"o{i}" for i in range(8)]}, {"text": "t", "options": ["a", "x" * 64]}):
            s.parse_answers(canonical(answers_doc([result_row(0, {})], questions={"q": record})))

    def test_unsure_is_never_an_option_even_when_no_row_answers_the_question(self):
        for options in (["yes", "UNSURE"], ["UNSURE", "no"], ["yes", "no", "UNSURE"]):
            doc = answers_doc([result_row(0, {})], questions={"q": {"text": "t", "options": options}})
            with self.subTest(options=options):
                self.refused(s.parse_answers, "ANSWERS_INVALID", canonical(doc))
        s.parse_answers(canonical(answers_doc([result_row(0, {})], questions={"q": {"text": "t", "options": ["yes", "unsure"]}})))

    def test_the_library_entry_point_enforces_the_size_limit_itself(self):
        raw = canonical(self.base())
        with mock.patch.object(s, "ANSWERS_LIMIT", len(raw)):
            s.parse_answers(raw)  # exactly at the limit
            error = self.refused(s.parse_answers, "ANSWERS_INVALID", raw + b" ")
            self.assertIn("size limit", error.detail)
            self.refused(s.parse_answers, "ANSWERS_INVALID", bytearray(raw + b" "))
        error = self.refused(s.parse_answers, "ANSWERS_INVALID", b" " * (s.ANSWERS_LIMIT + 1))  # the real constant, handed over directly
        self.assertIn("size limit", error.detail)

    def test_duplicate_frame_hash_is_refused(self):
        doc = self.base()
        doc["results"][1]["sha256"] = doc["results"][0]["sha256"]
        self.refused(s.parse_answers, "ANSWERS_DUPLICATE_FRAME", canonical(doc))

    def test_encoding_rules(self):
        raw = canonical(self.base())
        self.refused(s.parse_answers, "ANSWERS_INVALID", b"\xef\xbb\xbf" + raw)
        self.refused(s.parse_answers, "ANSWERS_INVALID", raw.replace(b'"schema"', b'"schema":"x","schema"', 1))
        self.refused(s.parse_answers, "ANSWERS_INVALID", raw.replace(b"0.9", b"NaN", 1))
        self.refused(s.parse_answers, "ANSWERS_INVALID", raw.replace(b"0.9", b"Infinity", 1))
        self.refused(s.parse_answers, "ANSWERS_INVALID", b"[" * 5000)
        self.refused(s.parse_answers, "ANSWERS_INVALID", b"not json")
        self.refused(s.parse_answers, "ANSWERS_INVALID", "text")
        self.refused(s.parse_answers, "ANSWERS_INVALID", b'"\\ud800"')

    def test_input_files_are_size_limited_and_must_exist(self):
        path = self.write("a.json", b"x" * 11)
        self.refused(s._read_input, "ANSWERS_INVALID", path, 10, "ANSWERS_INVALID")
        self.assertEqual(s._read_input(path, 11, "ANSWERS_INVALID"), b"x" * 11)
        self.refused(s._read_input, "INPUT_UNREADABLE", self.root / "missing.json", 10, "ANSWERS_INVALID")
        self.refused(s._read_input, "INPUT_UNREADABLE", self.root, 10, "ANSWERS_INVALID")
        self.assertEqual((s.ANSWERS_LIMIT, s.LABELS_LIMIT, s.CALIBRATION_LIMIT), (64 << 20, 64 << 20, 4 << 20))


class LabelsSchemaTests(TempCase):
    def base(self):
        return labels_doc([labels_frame(0, "yes"), labels_frame(1, "no", split="tuning", source="synthetic")])

    def test_valid_document(self):
        doc = s.parse_labels(canonical(self.base()))
        self.assertEqual(len(doc["frames"]), 2)
        ok = self.base()
        ok["frames"].append({"sha256": frame_hash(9), "source": "real_capture", "split": "tuning", "labels": {}})
        s.parse_labels(canonical(ok))

    def test_closed_sets_and_values(self):
        for path in ((), ("frames", 0)):
            for operation in ("add", "remove"):
                with self.subTest(path=path, operation=operation):
                    doc = self.base()
                    node = doc
                    for key in path:
                        node = node[key]
                    if operation == "add":
                        node["unexpected"] = 1
                    else:
                        del node[sorted(node)[0]]
                    self.refused(s.parse_labels, "LABELS_INVALID", canonical(doc))
        cases = {
            "schema": (("schema",), [None, "modops.system-one-labels.v0", "x"]),
            "frames": (("frames",), [None, [], {}, "x"]),
            "frame hash": (("frames", 0, "sha256"), ["", "A" * 64, "a" * 63, None, 1]),
            "source": (("frames", 0, "source"), ["real", "Real_Capture", None, 1, ["real_capture"]]),
            "split": (("frames", 0, "split"), ["held-out", "validation", None, 1, ["held_out"]]),
            "labels": (("frames", 0, "labels"), [None, [], "q"]),
            "label value": (("frames", 0, "labels", "q"), ["maybe", "Yes", "", None, True, False, 1, 0]),
        }
        for label, (path, values) in cases.items():
            for value in values:
                with self.subTest(label=label, value=repr(value)[:60]):
                    self.refused(s.parse_labels, "LABELS_INVALID", canonical(edit(self.base(), path, value)))
        # an unknown source string is refused for the source itself (the detail names it), on either split
        for value in ("other", "", "Synthetic", "synthetic ", "real_capture ", "capture", "REAL_CAPTURE"):
            for split in ("tuning", "held_out"):
                doc = self.base()
                doc["frames"][0]["source"], doc["frames"][0]["split"] = value, split
                with self.subTest(source=value, split=split):
                    error = self.refused(s.parse_labels, "LABELS_INVALID", canonical(doc))
                    self.assertIn("frame source", error.detail)
        # "synthetic" itself is a known source, so it cannot give LABELS_INVALID: it tunes, and a held_out frame may not use it (its own code)
        for split, code in (("tuning", None), ("held_out", "LABELS_HELD_OUT_NOT_REAL")):
            doc = self.base()
            doc["frames"][0]["source"], doc["frames"][0]["split"] = "synthetic", split
            if code is None:
                s.parse_labels(canonical(doc))
            else:
                error = self.refused(s.parse_labels, code, canonical(doc))
                self.assertNotIn("frame source", error.detail)
        for key in ("Q", "1q", "a-b", "", "a" * 41, "q\n"):
            doc = self.base()
            doc["frames"][0]["labels"] = {key: "yes"}
            with self.subTest(key=key):
                self.refused(s.parse_labels, "LABELS_INVALID", canonical(doc))
        doc = self.base()
        doc["frames"][0]["labels"] = {f"q{i}": "yes" for i in range(33)}
        self.refused(s.parse_labels, "LABELS_INVALID", canonical(doc))
        doc["frames"][0]["labels"] = {f"q{i}": "yes" for i in range(32)}
        s.parse_labels(canonical(doc))

    def test_the_library_entry_point_enforces_the_size_limit_itself(self):
        raw = canonical(self.base())
        with mock.patch.object(s, "LABELS_LIMIT", len(raw)):
            s.parse_labels(raw)  # exactly at the limit
            error = self.refused(s.parse_labels, "LABELS_INVALID", raw + b" ")
            self.assertIn("size limit", error.detail)
            self.refused(s.parse_labels, "LABELS_INVALID", bytearray(raw + b" "))
        error = self.refused(s.parse_labels, "LABELS_INVALID", b" " * (s.LABELS_LIMIT + 1))
        self.assertIn("size limit", error.detail)
        labels, answers = scenario().build()  # calibrate goes through the same entry points
        with mock.patch.object(s, "LABELS_LIMIT", len(labels) - 1):
            self.refused(s.calibrate, "LABELS_INVALID", labels, answers, policy_with(), "1.0")
        with mock.patch.object(s, "ANSWERS_LIMIT", len(answers) - 1):
            self.refused(s.calibrate, "ANSWERS_INVALID", labels, answers, policy_with(), "1.0")
        s.calibrate(labels, answers, policy_with(), "1.0")

    def test_held_out_frames_must_be_real_captures(self):
        doc = self.base()
        doc["frames"][0]["source"] = "synthetic"
        self.refused(s.parse_labels, "LABELS_HELD_OUT_NOT_REAL", canonical(doc))
        doc["frames"][0]["split"] = "tuning"
        s.parse_labels(canonical(doc))  # synthetic frames may tune

    def test_duplicate_hash_and_hash_in_both_splits_are_distinct_refusals(self):
        doc = self.base()
        doc["frames"].append(copy.deepcopy(doc["frames"][0]))
        self.refused(s.parse_labels, "LABELS_DUPLICATE_FRAME", canonical(doc))
        doc = self.base()
        doc["frames"].append(copy.deepcopy(doc["frames"][1]))
        self.refused(s.parse_labels, "LABELS_DUPLICATE_FRAME", canonical(doc))
        doc = self.base()
        twin = copy.deepcopy(doc["frames"][0])
        twin["split"], twin["source"] = "tuning", "real_capture"
        doc["frames"].append(twin)
        self.refused(s.parse_labels, "LABELS_HASH_IN_BOTH_SPLITS", canonical(doc))
        doc = self.base()
        doc["frames"].append({**doc["frames"][1], "split": "held_out", "source": "real_capture"})
        self.refused(s.parse_labels, "LABELS_HASH_IN_BOTH_SPLITS", canonical(doc))

    def test_encoding_and_row_bounds(self):
        raw = canonical(self.base())
        self.refused(s.parse_labels, "LABELS_INVALID", b"\xef\xbb\xbf" + raw)
        self.refused(s.parse_labels, "LABELS_INVALID", raw.replace(b'"frames"', b'"frames":[],"frames"', 1))
        self.refused(s.parse_labels, "LABELS_INVALID", None)
        with mock.patch.object(s, "MAX_FRAMES", 1):
            self.refused(s.parse_labels, "LABELS_INVALID", raw)
        self.assertEqual(s.MAX_FRAMES, 100000)

    def test_cross_document_refusals_in_calibrate(self):
        sc = scenario()
        labels, answers = sc.build()
        unknown = canonical(labels_doc([labels_frame(0, "yes", key="other")]))
        self.refused(s.calibrate, "LABELS_UNKNOWN_QUESTION", unknown, answers, policy_with(), "1.0")
        tuning_unknown = canonical(labels_doc([labels_frame(0, "yes", split="tuning", key="other")]))
        self.refused(s.calibrate, "LABELS_UNKNOWN_QUESTION", tuning_unknown, answers, policy_with(), "1.0")
        for options in (["no", "yes"], ["yes", "no", "maybe"], ["a", "b"]):
            doc = answers_doc(sc.rows, questions={"q": {"text": "t", "options": options}})
            for row in doc["results"]:
                row["answers"]["q"] = {"answer": options[0], "probabilities": {o: 0.5 for o in options}}
            with self.subTest(options=options):
                self.refused(s.calibrate, "LABELS_QUESTION_NOT_YES_NO", labels, canonical(doc), policy_with(), "1.0")
        # a gate that names such a question is refused too, even when nothing is labelled for it
        doc = answers_doc([result_row(0, {})], questions={"q": {"text": "t", "options": ["no", "yes"]}})
        self.refused(s.calibrate, "ANSWERS_QUESTION_NOT_YES_NO", canonical(labels_doc([labels_frame(0, "yes", key="z")])), canonical(doc),
                     policy_with(gate_set()), "1.0")
        s.calibrate(labels, canonical(answers_doc(sc.rows)), policy_with(gate_set()), "1.0")  # the same gate with proper options is fine


class CalibrationTests(TempCase):
    def test_exactly_the_minimum_frames_passes_and_one_fewer_is_too_few(self):
        gates = policy_with(gate_set(**LENIENT))
        entry = calibrate(scenario(18, 2, 2, 18), gates)["questions"]["q"]
        self.assertEqual((entry["status"], entry["reasons"]), ("CALIBRATED", []))
        for tp, fn, fp, tn in ((17, 2, 2, 18), (18, 2, 2, 17), (17, 2, 2, 17)):
            with self.subTest(counts=(tp, fn, fp, tn)):
                entry = calibrate(scenario(tp, fn, fp, tn), gates)["questions"]["q"]
                self.assertEqual((entry["status"], entry["reasons"]), ("UNCALIBRATED", ["TOO_FEW_FRAMES"]))
        for floor in (21, 50):  # the gate's own minimum applies
            entry = calibrate(scenario(18, 2, 2, 18), policy_with(gate_set(min_frames_per_class=floor, **LENIENT)))["questions"]["q"]
            self.assertEqual(entry["reasons"], ["TOO_FEW_FRAMES"])

    def test_a_rate_exactly_at_each_limit_passes_and_the_next_frame_over_fails(self):
        def reasons(sc, **gate):
            return calibrate(sc, policy_with(gate_set(**{**LENIENT, **gate})))["questions"]["q"]["reasons"]
        # precision 16/20 = 0.8 exactly at the limit; one more false positive is 16/21
        self.assertEqual(reasons(scenario(16, 4, 4, 16), min_precision=0.8), [])
        self.assertEqual(reasons(scenario(16, 4, 5, 16), min_precision=0.8), ["PRECISION_BELOW"])
        # recall 16/20 = 0.8 exactly at the limit; one fewer true positive is 15/20
        self.assertEqual(reasons(scenario(16, 4, 0, 20), min_recall=0.8), [])
        self.assertEqual(reasons(scenario(15, 5, 0, 20), min_recall=0.8), ["RECALL_BELOW"])
        # false-negative rate 2/20 = 0.1 exactly at the limit; 3/20 is above
        self.assertEqual(reasons(scenario(18, 2, 0, 20), max_false_negative_rate=0.1), [])
        self.assertEqual(reasons(scenario(17, 3, 0, 20), max_false_negative_rate=0.1), ["FNR_ABOVE"])
        # the limit values 0 and 1 are exact too
        self.assertEqual(reasons(scenario(20, 0, 0, 20), max_false_negative_rate=0), [])
        self.assertEqual(reasons(scenario(19, 1, 0, 20), max_false_negative_rate=0), ["FNR_ABOVE"])
        self.assertEqual(reasons(scenario(20, 0, 0, 20), min_precision=1, min_recall=1), [])
        self.assertEqual(reasons(scenario(20, 0, 1, 19), min_precision=1), ["PRECISION_BELOW"])

    def test_the_comparisons_are_exact_rational_not_float(self):
        # 5/6 is not a double: its nearest double prints as 0.8333333333333334, which is above 5/6; 1/6 prints as
        # 0.16666666666666666, which is below 1/6. A float comparison would equal them, exact arithmetic does not.
        def reasons(**gate):
            return calibrate(scenario(20, 4, 4, 20), policy_with(gate_set(**{**LENIENT, **gate})))["questions"]["q"]["reasons"]
        self.assertEqual(reasons(min_precision=0.8333333333333334), ["PRECISION_BELOW"])
        self.assertEqual(reasons(min_recall=0.8333333333333334), ["RECALL_BELOW"])
        self.assertEqual(reasons(max_false_negative_rate=0.16666666666666666), ["FNR_ABOVE"])
        self.assertEqual(reasons(min_precision=0.8333333333333333, min_recall=0.8333333333333333, max_false_negative_rate=0.1666666666666667), [])

    def test_counts_for_the_defect_and_positive_outcomes_and_unsure(self):
        sc = Scenario()
        for label, p_yes, text, number in (("yes", 0.9, None, 20), ("yes", 0.1, None, 3), ("no", 0.9, None, 2), ("no", 0.1, None, 20),
                                           ("yes", 0.1, "UNSURE", 1), ("no", 0.9, "UNSURE", 1), ("no", 0.1, "UNSURE", 1)):
            for _ in range(number):
                sc.add(label, p_yes, text=text)
        # defect: a frame is flagged when the gate does not pass (p(yes) >= threshold, or UNSURE)
        counts = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]["counts"]
        self.assertEqual(counts, {"yes": 24, "no": 24, "tp": 21, "fn": 3, "fp": 4, "tn": 20, "tuning_frames": 0})
        # positive: a frame is flagged when the gate passes (p(yes) >= threshold and not UNSURE)
        counts = calibrate(sc, policy_with({"q": {**POSITIVE, **LENIENT, "max_false_negative_rate": None}}))["questions"]["q"]["counts"]
        self.assertEqual(counts, {"yes": 24, "no": 24, "tp": 20, "fn": 4, "fp": 2, "tn": 22, "tuning_frames": 0})

    def test_the_decision_threshold_is_the_boundary_for_both_kinds(self):
        sc = Scenario()
        for _ in range(20):
            sc.add("yes", 0.5)  # exactly at the threshold
            sc.add("no", 0.49)
        defect = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]["counts"]
        positive = calibrate(sc, policy_with({"q": {**POSITIVE, **LENIENT, "max_false_negative_rate": None}}))["questions"]["q"]["counts"]
        for counts in (defect, positive):  # p(yes) = 0.5 is not below 0.5 (defect) and is at least 0.5 (positive): both flag it
            self.assertEqual((counts["tp"], counts["fn"], counts["fp"], counts["tn"]), (20, 0, 0, 20))

    def test_the_gates_own_decision_threshold_decides_not_0_5_nor_another_gate_number(self):
        expected = {"yes": 20, "no": 20, "tp": 15, "fn": 5, "fp": 6, "tn": 14, "tuning_frames": 0}
        for name, gate_def in (("defect", DEFECT_03), ("positive", POSITIVE_03)):
            with self.subTest(kind=name):
                entry = calibrate(threshold_scenario(), policy_with({"q": gate_def}))["questions"]["q"]
                self.assertEqual(entry["counts"], expected)
                self.assertEqual((entry["status"], entry["reasons"]), ("CALIBRATED", []))
                self.assertEqual([entry[k]["fraction"] for k in ("precision", "recall", "false_negative_rate", "false_positive_rate")], ["5/7", "3/4", "1/4", "3/10"])
        # moving only the threshold moves the counts at every point (p(yes) == threshold is flagged)
        for threshold, tp, fn, fp, tn in ((0.29, 20, 0, 20, 0), (0.3, 15, 5, 6, 14), (0.31, 8, 12, 3, 17), (0.32, 0, 20, 0, 20)):
            for kind_gate in ({**DEFECT, **LENIENT}, {**POSITIVE, **LENIENT, "max_false_negative_rate": None}):
                gate_def = {**kind_gate, "decision_threshold": threshold}
                with self.subTest(threshold=threshold, kind=gate_def["kind"]):
                    counts = calibrate(threshold_scenario(), policy_with({"q": gate_def}))["questions"]["q"]["counts"]
                    self.assertEqual((counts["tp"], counts["fn"], counts["fp"], counts["tn"]), (tp, fn, fp, tn))

    def test_tuning_frames_are_counted_and_never_measured(self):
        sc = scenario(18, 2, 2, 18)
        for _ in range(30):  # tuning frames that would change every count, real and synthetic
            sc.add("yes", 0.1, split="tuning")
            sc.add("no", 0.9, split="tuning", source="synthetic")
        entry = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["counts"], {"yes": 20, "no": 20, "tp": 18, "fn": 2, "fp": 2, "tn": 18, "tuning_frames": 60})
        self.assertEqual(entry["status"], "CALIBRATED")
        few = scenario(10, 2, 2, 10)  # 12 + 12 held-out frames; tuning frames never fill the minimum
        for _ in range(50):
            few.add("yes", 0.9, split="tuning")
            few.add("no", 0.1, split="tuning")
        self.assertEqual(calibrate(few, policy_with(gate_set(**LENIENT)))["questions"]["q"]["reasons"], ["TOO_FEW_FRAMES"])

    def test_zero_denominators_are_undefined_never_zero_or_one(self):
        entry = calibrate(scenario(0, 20, 0, 20), policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["reasons"], ["RATE_UNDEFINED"])  # nothing flagged: precision has no denominator; the lenient limits pass
        self.assertEqual(entry["status"], "UNCALIBRATED")
        precision = entry["precision"]
        self.assertEqual((precision["numerator"], precision["denominator"]), (0, 0))
        for field in ("fraction", "decimal", "wilson95_low", "wilson95_high", "wilson95_width"):
            self.assertIsNone(precision[field])
        self.assertEqual(entry["recall"]["fraction"], "0/1")
        # a question nobody labelled: every class is empty, every rate is undefined
        sc = scenario(18, 2, 2, 18)
        doc = answers_doc(sc.rows, questions={"q": QUESTION, "z": QUESTION})
        gates = {**gate_set(), "z": {**DEFECT, **LENIENT}}
        entry = s.calibrate(sc.build()[0], canonical(doc), policy_with(gates), "1.0")["questions"]["z"]
        self.assertEqual(entry["reasons"], ["TOO_FEW_FRAMES", "RATE_UNDEFINED"])
        for name in ("precision", "recall", "false_negative_rate", "false_positive_rate"):
            self.assertIsNone(entry[name]["fraction"])
            self.assertEqual(entry[name]["denominator"], 0)
        # recall and FNR share a denominator: with no yes frame at all they are undefined as well
        sc = Scenario().counts(0, 0, 2, 18)
        for _ in range(20):
            sc.add("no", 0.1)
        entry = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["reasons"], ["TOO_FEW_FRAMES", "RATE_UNDEFINED"])

    def test_every_reason_and_their_order(self):
        policy = policy_with(gate_set(min_precision=0.9, min_recall=0.9, max_false_negative_rate=0.05))
        entry = calibrate(scenario(10, 5, 10, 5), policy)["questions"]["q"]
        self.assertEqual(entry["reasons"], ["TOO_FEW_FRAMES", "PRECISION_BELOW", "RECALL_BELOW", "FNR_ABOVE"])
        sc = scenario(0, 21, 0, 21)
        self.assertEqual(calibrate(sc, policy)["questions"]["q"]["reasons"], ["RECALL_BELOW", "FNR_ABOVE", "RATE_UNDEFINED"])
        sc = scenario(18, 2, 2, 18)
        sc.add("yes", 0.9, row=False)  # a labelled held-out frame without an answer
        entry = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["reasons"], ["ANSWER_MISSING"])
        self.assertEqual(entry["counts"]["yes"], 21)
        self.assertEqual(entry["counts"]["tp"] + entry["counts"]["fn"], 20)
        no_gate = calibrate(sc, policy_with())["questions"]["q"]
        self.assertEqual((no_gate["status"], no_gate["reasons"]), ("UNCALIBRATED", ["NO_GATE"]))
        self.assertEqual(no_gate["counts"]["yes"], 21)  # the frames are still counted
        self.assertEqual(s.REASONS, ("NO_GATE", "ANSWER_MISSING", "TOO_FEW_FRAMES", "PRECISION_BELOW", "RECALL_BELOW", "FNR_ABOVE", "RATE_UNDEFINED"))

    def test_a_frame_whose_row_lacks_the_question_has_no_answer(self):
        sc = scenario(18, 2, 2, 18)
        sc.rows[0]["answers"] = {}
        entry = calibrate(sc, policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["reasons"], ["ANSWER_MISSING"])

    def test_positive_kind_does_not_gate_the_false_negative_rate(self):
        gates = {"q": {**POSITIVE, "min_recall": 0.5}}
        entry = calibrate(scenario(11, 9, 0, 20), policy_with(gates))["questions"]["q"]
        self.assertEqual((entry["status"], entry["reasons"]), ("CALIBRATED", []))
        self.assertEqual(entry["false_negative_rate"]["fraction"], "9/20")  # disclosed, not gated
        self.assertEqual(calibrate(scenario(9, 11, 0, 20), policy_with(gates))["questions"]["q"]["reasons"], ["RECALL_BELOW"])

    def test_wilson_intervals_and_displayed_decimals_match_hand_computed_constants(self):
        expected = {  # (k, n): (reduced fraction, decimal, low, high, width), computed independently with 60-digit decimals
            (20, 20): ("1/1", "1.000000", "0.838875", "1.000000", "0.161125"),
            (0, 20): ("0/1", "0.000000", "0.000000", "0.161125", "0.161125"),
            (10, 20): ("1/2", "0.500000", "0.299298", "0.700702", "0.401404"),
            (2, 20): ("1/10", "0.100000", "0.027866", "0.301034", "0.273167"),
            (18, 20): ("9/10", "0.900000", "0.698966", "0.972134", "0.273167"),
            (7, 21): ("1/3", "0.333333", "0.171948", "0.546265", "0.374318"),
            (1, 3): ("1/3", "0.333333", "0.061492", "0.792340", "0.730848"),
            (1, 1): ("1/1", "1.000000", "0.206549", "1.000000", "0.793451"),
            (19, 20): ("19/20", "0.950000", "0.763869", "0.991119", "0.227250"),
            (40, 40): ("1/1", "1.000000", "0.912378", "1.000000", "0.087622"),
        }
        for (k, n), values in expected.items():
            with self.subTest(k=k, n=n):
                rate = s._rate(k, n)
                self.assertEqual((rate["fraction"], rate["decimal"], rate["wilson95_low"], rate["wilson95_high"], rate["wilson95_width"]), values)
                self.assertEqual((rate["numerator"], rate["denominator"]), (k, n))
        self.assertEqual(s.WILSON_Z, 1.959963984540054)
        self.assertEqual(s._round6(s.Fraction(1, 2000000)), "0.000001")  # half rounds up
        self.assertEqual(s._round6(s.Fraction(1, 3000000)), "0.000000")
        entry = calibrate(scenario(20, 0, 0, 20), policy_with(gate_set(**LENIENT)))["questions"]["q"]
        self.assertEqual(entry["recall"], s._rate(20, 20))
        self.assertEqual(entry["false_positive_rate"], s._rate(0, 20))

    def test_the_document_binds_every_input(self):
        sc = scenario()
        labels, answers = sc.build()
        policy = policy_with(gate_set())
        doc = s.calibrate(labels, answers, policy, "UI-1.25_b")
        self.assertEqual(doc["schema"], "modops.system-one-calibration.v1")
        self.assertEqual(doc["weights_sha256"], WEIGHTS)
        self.assertEqual(doc["producer"], PRODUCER)
        self.assertEqual(doc["resolution"], SIZE)
        self.assertEqual(calibrate(scenario(size=[1280, 720]), policy)["resolution"], [1280, 720])  # the shared size of the results, not a constant
        self.assertEqual(doc["ui_scale"], "UI-1.25_b")
        self.assertEqual(doc["labels_sha256"], sha(labels))
        self.assertEqual(doc["answers_sha256"], sha(answers))
        self.assertEqual(doc["gates"], policy["system_one"])
        doc["gates"]["questions"]["q"]["min_recall"] = 0  # the document holds its own copy of the gates, not the caller's policy
        self.assertEqual(policy["system_one"]["questions"]["q"]["min_recall"], 0.5)
        doc["gates"]["questions"]["q"]["min_recall"] = 0.5
        self.assertEqual(doc["gates_sha256"], sha(canonical(policy["system_one"])))
        self.assertEqual(doc["gates_sha256"], s.gates_sha256(policy))
        self.assertEqual(doc["questions"]["q"]["text_sha256"], sha(canonical({"options": ["yes", "no"], "text": QUESTION["text"]})))
        self.assertNotIn("inference_width", doc)
        self.assertNotIn("min_confidence", doc)
        self.assertEqual(s.calibration_bytes(doc), s.calibration_bytes(s.calibrate(labels, answers, policy, "UI-1.25_b")))
        self.assertTrue(s.calibration_bytes(doc).endswith(b"}\n"))
        self.assertNotIn(b"\r", s.calibration_bytes(doc))
        self.assertEqual(s.gates_sha256(policy_with()), sha(canonical({"questions": {}})))
        self.assertEqual(s.gates_sha256(policy_with({})), sha(canonical({"questions": {}})))
        self.assertEqual(s.gates_sha256((DEFAULT, policy)), s.gates_sha256(policy))  # a load_policy pair is accepted
        self.refused(s.gates_sha256, "POLICY_INVALID", [])
        self.refused(s.gates_sha256, "POLICY_INVALID", policy_with({"Q": DEFECT}))

    def test_refused_inputs(self):
        sc = scenario()
        labels, answers = sc.build()
        for scale in ("", "x" * 33, "1 0", "1/0", "a\n", None, 1.0):
            with self.subTest(scale=scale):
                self.refused(s.calibrate, "UI_SCALE_INVALID", labels, answers, policy_with(), scale)
        s.calibrate(labels, answers, policy_with(), "x" * 32)
        mixed = answers_doc(sc.rows)
        mixed["results"][5]["size"] = [1280, 720]
        self.refused(s.calibrate, "ANSWERS_MIXED_RESOLUTION", labels, canonical(mixed), policy_with(), "1.0")
        self.refused(s.calibrate, "POLICY_INVALID", labels, answers, {"system_one": {"questions": {"q": {}}}}, "1.0")
        self.refused(s.calibrate, "POLICY_INVALID", labels, answers, None, "1.0")
        self.refused(s.calibrate, "LABELS_INVALID", b"{}", answers, policy_with(), "1.0")
        self.refused(s.calibrate, "ANSWERS_INVALID", labels, b"{}", policy_with(), "1.0")
        # the policy is checked before the documents are, and the gates are the policy's, not a caller's
        self.assertEqual(s.calibrate(labels, answers, (DEFAULT, policy_with(gate_set())), "1.0")["gates"], {"questions": gate_set()})

    def test_two_questions_are_measured_separately(self):
        sc = Scenario()
        rows = []
        for tag in range(40):
            label = "yes" if tag < 20 else "no"
            sc.frames.append({**labels_frame(tag, label), "labels": {"a": label, "b": "no" if label == "yes" else "yes"}})
            rows.append(result_row(tag, {"a": answer(0.9 if label == "yes" else 0.1), "b": answer(0.9)}))
        questions = {"a": QUESTION, "b": {"text": "Is a second thing visible?", "options": ["yes", "no"]}}
        doc = s.calibrate(canonical(labels_doc(sc.frames)), canonical(answers_doc(rows, questions=questions)),
                          policy_with({"a": {**DEFECT, **LENIENT}, "b": {**POSITIVE, **LENIENT, "max_false_negative_rate": None}}), "1.0")
        self.assertEqual(doc["questions"]["a"]["counts"]["tp"], 20)
        self.assertEqual(doc["questions"]["b"]["counts"], {"yes": 20, "no": 20, "tp": 20, "fn": 0, "fp": 20, "tn": 0, "tuning_frames": 0})  # p(yes) 0.9 always passes
        self.assertNotEqual(doc["questions"]["a"]["text_sha256"], doc["questions"]["b"]["text_sha256"])


class LoadCalibrationTests(TempCase):
    def setUp(self):
        super().setUp()
        self.policy = policy_with(gate_set())
        self.doc = calibrate(scenario(), self.policy)

    def stored(self, doc):
        return self.write("c.json", s.calibration_bytes(doc))

    def test_round_trip(self):
        self.assertEqual(s.load_calibration(self.stored(self.doc)), self.doc)
        self.assertEqual(self.doc["questions"]["q"]["status"], "CALIBRATED")

    def test_every_edit_of_a_recorded_value_is_refused(self):
        edits = {
            "count": (("questions", "q", "counts", "tp"), 17),
            "count inconsistent": (("questions", "q", "counts", "yes"), 19),
            "label count": (("questions", "q", "counts", "no"), 21),
            "precision fraction": (("questions", "q", "precision", "fraction"), "1/1"),
            "precision decimal": (("questions", "q", "precision", "decimal"), "0.900001"),
            "precision numerator": (("questions", "q", "precision", "numerator"), 17),
            "recall low": (("questions", "q", "recall", "wilson95_low"), "0.700000"),
            "recall high": (("questions", "q", "recall", "wilson95_high"), "0.990000"),
            "recall width": (("questions", "q", "recall", "wilson95_width"), "0.100000"),
            "fnr": (("questions", "q", "false_negative_rate", "fraction"), "0/1"),
            "fpr": (("questions", "q", "false_positive_rate", "decimal"), "0.000000"),
            "status": (("questions", "q", "status"), "UNCALIBRATED"),
            "reasons": (("questions", "q", "reasons"), ["NO_GATE"]),
            "rate as bool": (("questions", "q", "precision", "numerator"), True),
            "text hash": (("questions", "q", "text_sha256"), "A" * 64),
            "gates hash": (("gates_sha256",), "0" * 64),
            "gate threshold with the old hash": (("gates", "questions", "q", "min_recall"), 0.0),
            "weights": (("weights_sha256",), "x"),
            "producer name": (("producer", "name"), "Bad Name"),
            "resolution": (("resolution",), [0, 1]),
            "ui scale": (("ui_scale",), "a b"),
            "labels hash": (("labels_sha256",), "g" * 64),
            "answers hash": (("answers_sha256",), None),
            "schema": (("schema",), "modops.system-one-calibration.v0"),
        }
        for number, (label, (path, value)) in enumerate(edits.items()):
            with self.subTest(label=label):
                doc = copy.deepcopy(self.doc)
                edit(doc, path, value)
                self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write(f"edit{number}.json", s.calibration_bytes(doc)))
        # a status edited on an UNCALIBRATED document is re-derived as well
        low = calibrate(scenario(18, 2, 2, 17), self.policy)
        low["questions"]["q"]["status"] = "CALIBRATED"
        self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write("low.json", s.calibration_bytes(low)))
        low["questions"]["q"]["status"] = "UNCALIBRATED"
        low["questions"]["q"]["reasons"] = []
        self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write("low2.json", s.calibration_bytes(low)))

    def test_closed_sets(self):
        for path in ((), ("questions", "q"), ("questions", "q", "counts"), ("questions", "q", "precision"), ("producer",), ("gates",), ("gates", "questions", "q")):
            for operation in ("add", "remove"):
                with self.subTest(path=path, operation=operation):
                    doc = copy.deepcopy(self.doc)
                    node = doc
                    for key in path:
                        node = node[key]
                    if operation == "add":
                        node["unexpected"] = 1
                    else:
                        del node[sorted(node)[0]]
                    self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write(f"closed-{len(path)}-{operation}.json", s.calibration_bytes(doc)))
        self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write("e.json", b"\xef\xbb\xbf" + s.calibration_bytes(self.doc)))
        self.refused(s.load_calibration, "INPUT_UNREADABLE", self.root / "missing.json")
        with mock.patch.object(s, "CALIBRATION_LIMIT", 10):
            self.refused(s.load_calibration, "CALIBRATION_INVALID", self.stored(self.doc))

    def test_a_forged_but_consistent_gate_loads_and_is_caught_by_the_gate_binding(self):
        forged = copy.deepcopy(self.doc)
        forged["gates"]["questions"]["q"]["min_recall"] = 0.0
        forged["gates_sha256"] = sha(canonical(forged["gates"]))
        loaded = s.load_calibration(self.stored(forged))  # procedurally consistent: re-derivation uses the recorded gates
        self.assertEqual(loaded["gates"]["questions"]["q"]["min_recall"], 0.0)
        self.assertEqual(gate_for(loaded, self.policy)[1], "GATES_CHANGED")  # but the policy's gates are the owner's

    def test_type_confusions_between_equal_values_are_refused(self):
        doc = calibrate(scenario(20, 0, 0, 20), self.policy)
        self.assertEqual(doc["questions"]["q"]["false_positive_rate"]["numerator"], 0)
        for number, (path, value) in enumerate(((("questions", "q", "false_positive_rate", "numerator"), False),
                                                (("questions", "q", "false_positive_rate", "denominator"), 20.0),
                                                (("questions", "q", "recall", "numerator"), 20.0),
                                                (("questions", "q", "false_negative_rate", "numerator"), False))):
            with self.subTest(path=path, value=value):
                forged = copy.deepcopy(doc)
                edit(forged, path, value)
                self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write(f"typed{number}.json", s.calibration_bytes(forged)))

    def test_counts_that_contradict_each_other_are_refused_even_when_everything_else_is_re_derived(self):
        forged = copy.deepcopy(self.doc)
        entry = forged["questions"]["q"]
        entry["counts"].update(yes=19, no=21)  # 20 yes-frames were measured but only 19 are said to exist
        entry.update(s._derive(entry["counts"], forged["gates"]["questions"]["q"]))
        self.assertEqual(entry["reasons"], ["TOO_FEW_FRAMES"])  # a consistent re-derivation would accept it
        self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write("forged.json", s.calibration_bytes(forged)))
        forged = copy.deepcopy(self.doc)
        entry = forged["questions"]["q"]
        entry["counts"].update(yes=21, no=19)  # and 20 no-frames were measured against 19
        entry.update(s._derive(entry["counts"], forged["gates"]["questions"]["q"]))
        self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write("forged2.json", s.calibration_bytes(forged)))

    def test_recorded_gates_must_satisfy_the_policy_schema_even_with_a_matching_hash(self):
        for number, change in enumerate(({"kind": "other"}, {"decision_threshold": 1}, {"min_frames_per_class": 5}, {"extra": 1})):
            forged = copy.deepcopy(self.doc)
            forged["gates"]["questions"]["q"].update(change)
            forged["gates_sha256"] = sha(canonical(forged["gates"]))
            with self.subTest(change=change):
                self.refused(s.load_calibration, "CALIBRATION_INVALID", self.write(f"gates{number}.json", s.calibration_bytes(forged)))

    def test_undefined_rates_and_empty_questions_round_trip(self):
        doc = calibrate(scenario(0, 20, 0, 20), policy_with(gate_set(**LENIENT)))
        self.assertEqual(s.load_calibration(self.stored(doc))["questions"]["q"]["precision"]["fraction"], None)
        doc = calibrate(scenario(), policy_with())
        self.assertEqual(s.validate_calibration(doc)["questions"]["q"]["reasons"], ["NO_GATE"])


def runtime_record(**over):
    record = {"weights_sha256": WEIGHTS, "producer": copy.deepcopy(PRODUCER), "resolution": list(SIZE), "ui_scale": "1.0",
              "questions": {"q": copy.deepcopy(QUESTION)}}
    record.update(over)
    return record


def gate_for(calibration, policy, p_yes=0.1, key="q", **over):
    result = over.pop("result", result_row("runtime", {key: answer(p_yes)}))
    runtime = over.pop("runtime", runtime_record())
    return s.gate(key, result, runtime, calibration, policy)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.policy = policy_with(gate_set())
        self.calibration = calibrate(scenario(), self.policy)
        self.positive_policy = policy_with({"q": POSITIVE})
        self.positive = calibrate(scenario(), self.positive_policy)

    def test_outcomes_for_both_kinds_and_the_threshold_boundary(self):
        self.assertEqual(gate_for(self.calibration, self.policy, 0.1), ("PASS", "NO_DEFECT"))
        self.assertEqual(gate_for(self.calibration, self.policy, 0.49), ("PASS", "NO_DEFECT"))
        self.assertEqual(gate_for(self.calibration, self.policy, 0.5), ("FAIL", "DEFECT_PRESENT"))
        self.assertEqual(gate_for(self.calibration, self.policy, 0.9), ("FAIL", "DEFECT_PRESENT"))
        self.assertEqual(gate_for(self.positive, self.positive_policy, 0.9), ("PASS", "PRESENT"))
        self.assertEqual(gate_for(self.positive, self.positive_policy, 0.5), ("PASS", "PRESENT"))
        self.assertEqual(gate_for(self.positive, self.positive_policy, 0.49), ("FAIL", "NOT_PRESENT"))
        self.assertEqual(gate_for(self.positive, self.positive_policy, 0.1), ("FAIL", "NOT_PRESENT"))
        # the decision uses p(yes) against the threshold, not the producer's answer text
        self.assertEqual(gate_for(self.calibration, self.policy, result=result_row("r", {"q": {"answer": "yes", "probabilities": probabilities(0.1)}})),
                         ("PASS", "NO_DEFECT"))

    def test_the_gates_own_decision_threshold_decides_the_runtime_outcome(self):
        defect_policy, positive_policy = policy_with({"q": DEFECT_03}), policy_with({"q": POSITIVE_03})
        defect, positive = calibrate(threshold_scenario(), defect_policy), calibrate(threshold_scenario(), positive_policy)
        self.assertEqual((defect["questions"]["q"]["status"], positive["questions"]["q"]["status"]), ("CALIBRATED", "CALIBRATED"))
        # 0.5, 0.6 (min_precision), 0.7 (min_recall) and 0.25 (the limit) are all different from 0.3
        for p_yes, defect_outcome, positive_outcome in ((0.29, ("PASS", "NO_DEFECT"), ("FAIL", "NOT_PRESENT")),
                                                        (0.3, ("FAIL", "DEFECT_PRESENT"), ("PASS", "PRESENT")),
                                                        (0.31, ("FAIL", "DEFECT_PRESENT"), ("PASS", "PRESENT"))):
            with self.subTest(p_yes=p_yes):
                self.assertEqual(gate_for(defect, defect_policy, p_yes), defect_outcome)
                self.assertEqual(gate_for(positive, positive_policy, p_yes), positive_outcome)

    def test_a_calibration_without_a_well_formed_gates_hash_is_uncalibrated_not_gates_changed(self):
        for calibration in ({}, {"gates_sha256": None}, {"gates_sha256": ""}, {"gates_sha256": "A" * 64}, {"gates_sha256": "a" * 63},
                            {"gates_sha256": "a" * 65}, {"gates_sha256": "a" * 64 + "x"}, {"gates_sha256": 5}, {"schema": "other"}):
            with self.subTest(calibration=str(calibration)[:40]):
                self.assertEqual(gate_for(calibration, self.policy), ("FAIL", "UNCALIBRATED"))
        self.assertEqual(gate_for({"gates_sha256": "0" * 64}, self.policy), ("FAIL", "GATES_CHANGED"))  # well formed but not the policy's: the policy changed
        self.assertEqual(gate_for({}, policy_with()), ("FAIL", "NO_GATE"))  # NO_GATE still comes first

    def test_unsure_never_passes(self):
        for calibration, policy, p_yes in ((self.calibration, self.policy, 0.1), (self.positive, self.positive_policy, 0.9)):
            result = result_row("r", {"q": answer(p_yes, "UNSURE")})
            self.assertEqual(gate_for(calibration, policy, result=result), ("FAIL", "UNSURE"))

    def test_no_gate_for_every_key_without_gates(self):
        for policy in (policy_with(), policy_with({}), (DEFAULT, policy_with()), None, [], {"system_one": []}):
            for key in ("q", "z", "", None, 3):
                with self.subTest(policy=type(policy).__name__, key=key):
                    self.assertEqual(gate_for(self.calibration, policy, key=key), ("FAIL", "NO_GATE"))
        self.assertEqual(gate_for(self.calibration, self.policy, key="z"), ("FAIL", "NO_GATE"))
        self.assertEqual(gate_for(None, policy_with()), ("FAIL", "NO_GATE"))

    def test_gates_changed(self):
        for change in ({"decision_threshold": 0.4}, {"min_precision": 0.6}, {"min_recall": 0.6}, {"max_false_negative_rate": 0.2},
                       {"min_frames_per_class": 21}, {"kind": "positive", "max_false_negative_rate": None}):
            with self.subTest(change=change):
                self.assertEqual(gate_for(self.calibration, policy_with(gate_set(**change))), ("FAIL", "GATES_CHANGED"))
        extra = policy_with({**gate_set(), "z": DEFECT})
        self.assertEqual(gate_for(self.calibration, extra), ("FAIL", "GATES_CHANGED"))
        stale = calibrate(scenario(1, 19, 2, 18), policy_with(gate_set(min_recall=0.1, max_false_negative_rate=1)))  # UNCALIBRATED and stale
        self.assertEqual(gate_for(stale, self.policy)[1], "GATES_CHANGED")  # GATES_CHANGED comes before UNCALIBRATED

    def test_uncalibrated(self):
        low = calibrate(scenario(18, 2, 2, 17), self.policy)
        self.assertEqual(low["questions"]["q"]["status"], "UNCALIBRATED")
        self.assertEqual(gate_for(low, self.policy), ("FAIL", "UNCALIBRATED"))
        self.assertEqual(gate_for(None, self.policy), ("FAIL", "UNCALIBRATED"))
        self.assertEqual(gate_for("x", self.policy), ("FAIL", "UNCALIBRATED"))
        both = policy_with({**gate_set(), "z": DEFECT})
        calibration = calibrate(scenario(), both)
        self.assertEqual(gate_for(calibration, both, key="q"), ("PASS", "NO_DEFECT"))
        self.assertEqual(gate_for(calibration, both, key="z"), ("FAIL", "UNCALIBRATED"))  # the calibration does not hold the question at all
        edited = copy.deepcopy(self.calibration)
        edited["questions"]["q"]["counts"]["tp"] = 19
        self.assertEqual(gate_for(edited, self.policy), ("FAIL", "UNCALIBRATED"))  # a hand-edited document is never trusted
        edited = copy.deepcopy(low)
        edited["questions"]["q"]["status"] = "CALIBRATED"  # a status that its counts do not support
        self.assertEqual(gate_for(edited, self.policy), ("FAIL", "UNCALIBRATED"))

    def test_each_config_mismatch_and_a_missing_fact(self):
        cases = {
            "WEIGHTS": runtime_record(weights_sha256=sha(b"other")),
            "PRODUCER": runtime_record(producer={"name": "other", "config_sha256": CONFIG}),
            "RESOLUTION": runtime_record(resolution=[1280, 720]),
            "UI_SCALE": runtime_record(ui_scale="1.5"),
            "QUESTION": runtime_record(questions={"q": {**QUESTION, "text": QUESTION["text"] + "?"}}),
        }
        cases["PRODUCER digest"] = runtime_record(producer={"name": PRODUCER["name"], "config_sha256": sha(b"other config")})
        cases["PRODUCER extra field"] = runtime_record(producer={**PRODUCER, "x": 1})
        cases["QUESTION options"] = runtime_record(questions={"q": {**QUESTION, "options": ["no", "yes"]}})
        cases["QUESTION absent"] = runtime_record(questions={})
        cases["QUESTION other key"] = runtime_record(questions={"z": QUESTION})
        cases["QUESTION not a mapping"] = runtime_record(questions=None)
        cases["QUESTION record not a mapping"] = runtime_record(questions={"q": "x"})
        cases["QUESTION unhashable options"] = runtime_record(questions={"q": {"text": "t", "options": [{1, 2}]}})
        for label, runtime in cases.items():
            with self.subTest(label=label):
                self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime), ("FAIL", "CONFIG_MISMATCH_" + label.split()[0]))
        for field, name in (("weights_sha256", "WEIGHTS"), ("producer", "PRODUCER"), ("resolution", "RESOLUTION"), ("ui_scale", "UI_SCALE"), ("questions", "QUESTION")):
            runtime = runtime_record()
            del runtime[field]
            with self.subTest(missing=field):
                self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime), ("FAIL", "CONFIG_MISMATCH_" + name))
        for runtime in (None, {}, [], "x"):
            self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime), ("FAIL", "CONFIG_MISMATCH_WEIGHTS"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(resolution=tuple(SIZE))), ("PASS", "NO_DEFECT"))

    def test_a_result_of_another_size_is_a_resolution_mismatch(self):
        for size in ([1280, 720], [1920, 1081], "x", [1920], [True, 1080]):
            result = result_row("r", {"q": answer(0.1)})
            result["size"] = size
            with self.subTest(size=size):
                self.assertEqual(gate_for(self.calibration, self.policy, result=result), ("FAIL", "CONFIG_MISMATCH_RESOLUTION"))
        result = result_row("r", {"q": answer(0.1)}, size=[1280, 720])
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(resolution=[1280, 720]), result=result),
                         ("FAIL", "CONFIG_MISMATCH_RESOLUTION"))  # the runtime must also equal the calibrated resolution
        result = result_row("r", {"q": answer(0.1)})
        del result["size"]
        self.assertEqual(gate_for(self.calibration, self.policy, result=result), ("FAIL", "ERROR"))  # no size at all is a malformed result

    def test_errors(self):
        good = result_row("r", {"q": answer(0.1)})
        bad = {}
        bad["none"] = None
        bad["list"] = []
        bad["extra key"] = {**good, "x": 1}
        bad["no sha"] = {k: v for k, v in good.items() if k != "sha256"}
        bad["bad sha"] = {**good, "sha256": "A" * 64}
        bad["no answers"] = {**good, "answers": {}}
        bad["answers none"] = {**good, "answers": None}
        bad["other question only"] = {**good, "answers": {"z": answer(0.1)}}
        bad["answer text"] = {**good, "answers": {"q": {"answer": "maybe", "probabilities": probabilities(0.1)}}}
        bad["no probabilities"] = {**good, "answers": {"q": {"answer": "no"}}}
        bad["missing option"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": 0.1}}}}
        bad["extra option"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": 0.1, "no": 0.9, "x": 0}}}}
        bad["above one"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": 1.5, "no": 0.5}}}}
        bad["below zero"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": -0.1, "no": 1.1}}}}
        bad["bool"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": False, "no": 1}}}}
        bad["string"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": "0.1", "no": 0.9}}}}
        bad["nan"] = {**good, "answers": {"q": {"answer": "no", "probabilities": {"yes": float("nan"), "no": 0.9}}}}
        bad["unsure with bad probabilities"] = {**good, "answers": {"q": {"answer": "UNSURE", "probabilities": {"yes": 2, "no": 0.9}}}}
        bad["unknown question next to the right one"] = {**good, "answers": {"q": answer(0.1), "z": answer(0.1)}}
        for label, result in bad.items():
            with self.subTest(label=label):
                self.assertEqual(gate_for(self.calibration, self.policy, result=result), ("FAIL", "ERROR"))
        extra = runtime_record()
        extra["device"] = "cpu"
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=extra), ("FAIL", "ERROR"))  # the runtime record is closed
        broken = runtime_record(questions={"q": QUESTION, "z": {"text": "", "options": ["yes", "no"]}})
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=broken), ("FAIL", "ERROR"))

    def test_the_fail_codes_apply_in_their_order(self):
        wrong = runtime_record(weights_sha256="0" * 64, ui_scale="9")
        unsure = result_row("r", {"q": answer(0.1, "UNSURE")})
        broken = result_row("r", {"q": {"answer": "UNSURE", "probabilities": {"yes": 5, "no": 0}}})
        stale = policy_with(gate_set(decision_threshold=0.4))
        low = calibrate(scenario(18, 2, 2, 17), self.policy)
        self.assertEqual(gate_for(self.calibration, policy_with(), runtime=wrong), ("FAIL", "NO_GATE"))
        self.assertEqual(gate_for(low, stale, runtime=wrong), ("FAIL", "GATES_CHANGED"))
        self.assertEqual(gate_for(low, self.policy, runtime=wrong), ("FAIL", "UNCALIBRATED"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=wrong, result=unsure), ("FAIL", "CONFIG_MISMATCH_WEIGHTS"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(ui_scale="9", resolution=[1, 1]), result=unsure),
                         ("FAIL", "CONFIG_MISMATCH_RESOLUTION"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(ui_scale="9", questions={}), result=unsure),
                         ("FAIL", "CONFIG_MISMATCH_UI_SCALE"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(producer={"name": "o", "config_sha256": CONFIG}, ui_scale="9")),
                         ("FAIL", "CONFIG_MISMATCH_PRODUCER"))
        self.assertEqual(gate_for(self.calibration, self.policy, result=broken), ("FAIL", "ERROR"))
        self.assertEqual(gate_for(self.calibration, self.policy, result=unsure), ("FAIL", "UNSURE"))
        # CONFIG_MISMATCH comes before ERROR, and UNCALIBRATED before CONFIG_MISMATCH
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=wrong, result=broken), ("FAIL", "CONFIG_MISMATCH_WEIGHTS"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(ui_scale="9"), result=None), ("FAIL", "CONFIG_MISMATCH_UI_SCALE"))
        self.assertEqual(gate_for(self.calibration, self.policy, runtime=runtime_record(questions=None), result=result_row("r", {"q": answer(0.1)})),
                         ("FAIL", "CONFIG_MISMATCH_QUESTION"))
        self.assertEqual(gate_for(low, self.policy, runtime=wrong, result=broken), ("FAIL", "UNCALIBRATED"))
        self.assertEqual(s.MISMATCH_FIELDS, ("WEIGHTS", "PRODUCER", "RESOLUTION", "UI_SCALE", "QUESTION"))

    def test_gate_never_raises(self):
        junk = (None, 0, "x", [], {}, object(), {"a": {"b": [1, {2}]}})
        for key in ("q", None):
            for result in junk:
                for runtime in junk + (runtime_record(),):
                    for calibration in (None, {}, self.calibration):
                        verdict, code = s.gate(key, result, runtime, calibration, self.policy)
                        self.assertEqual(verdict, "FAIL")
                        self.assertIsInstance(code, str)

    def test_an_unforeseen_exception_inside_the_gate_is_an_error_not_a_crash(self):
        class Hostile(dict):
            def get(self, *args):
                raise TypeError("hostile")

        calibration = Hostile(self.calibration)
        self.assertEqual(s.gate("q", result_row("r", {"q": answer(0.1)}), runtime_record(), calibration, self.policy), ("FAIL", "ERROR"))
        self.assertEqual(s.gate("q", result_row("r", {"q": answer(0.1)}), runtime_record(), self.calibration, self.policy), ("PASS", "NO_DEFECT"))

    def test_the_gate_does_not_modify_its_inputs(self):
        before = canonical(self.calibration)
        gate_for(self.calibration, self.policy)
        self.assertEqual(canonical(self.calibration), before)


class ModelHashTests(TempCase):
    def tree(self, files, folder=None):
        folder = folder or self.root / "model"
        for relative, data in files.items():
            path = folder / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    def expected(self, files):
        rows = [[name, len(data), sha(data)] for name, data in sorted(files.items())]
        return sha(json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    FILES = {"model.gguf": b"weights" * 100, "mmproj.gguf": b"projector", "sub/config.json": b"{}", "sub/deeper/tokens.txt": b"abc", "empty.bin": b"",
             "aa/zz.bin": b"nested sorts before the root files"}

    def test_digest_is_the_documented_algorithm(self):
        folder = self.tree(self.FILES)
        self.assertEqual(s.model_files_sha256(folder), self.expected(self.FILES))
        self.assertEqual(s.model_files_sha256(str(folder)), self.expected(self.FILES))

    def test_order_independence_and_sensitivity(self):
        first = self.tree(self.FILES, self.root / "a")
        reordered = self.tree(dict(reversed(list(self.FILES.items()))), self.root / "b")
        self.assertEqual(s.model_files_sha256(first), s.model_files_sha256(reordered))
        base = s.model_files_sha256(first)
        (first / "sub/config.json").write_bytes(b"{ }")
        self.assertNotEqual(s.model_files_sha256(first), base)
        (first / "sub/config.json").write_bytes(b"{}")
        self.assertEqual(s.model_files_sha256(first), base)
        (first / "empty.bin").write_bytes(b"\0")  # a single changed byte, same size class
        self.assertNotEqual(s.model_files_sha256(first), base)
        (first / "empty.bin").write_bytes(b"")
        (first / "model.gguf").rename(first / "model2.gguf")
        self.assertNotEqual(s.model_files_sha256(first), base)  # a renamed file
        (first / "model2.gguf").rename(first / "model.gguf")
        (first / "extra.txt").write_bytes(b"")
        self.assertNotEqual(s.model_files_sha256(first), base)  # an added empty file
        self.assertEqual(s.model_files_sha256(self.tree(self.FILES, self.root / "c")), base)

    def test_a_missing_or_empty_or_file_root_is_refused(self):
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", self.root / "absent")
        (self.root / "empty").mkdir()
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", self.root / "empty")
        (self.root / "empty" / "sub").mkdir()
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", self.root / "empty")  # folders alone are not a model
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", self.write("file.txt", b"x"))

    def test_a_large_file_is_read_in_chunks_of_at_most_one_mebibyte(self):
        data = os.urandom(1) * ((2 << 20) + 17)
        folder = self.tree({"big.gguf": data, "small.txt": b"x"})
        reads = []
        real = s._open_model_file

        class Recording:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.stream.close()

            def read(self, size=-1):
                reads.append(size)
                return self.stream.read(size)

        with mock.patch.object(s, "_open_model_file", lambda path: Recording(real(path))):
            digest = s.model_files_sha256(folder)
        self.assertEqual(digest, self.expected({"big.gguf": data, "small.txt": b"x"}))
        self.assertTrue(reads and all(0 < size <= 1 << 20 for size in reads), reads)
        self.assertGreaterEqual(len(reads), 5)  # two full chunks, a partial one and an end-of-file read for the big file, one more pair for the small one
        self.assertEqual(s.CHUNK, 1 << 20)

    def test_unreadable_or_changing_files_are_refused(self):
        folder = self.tree({"a.bin": b"abc"})
        with mock.patch.object(s, "_open_model_file", side_effect=PermissionError("denied")):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)

        class Short:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __init__(self):
                self.done = False

            def read(self, size=-1):
                if self.done:
                    return b""
                self.done = True
                return b"ab"  # one byte fewer than the listing said

        with mock.patch.object(s, "_open_model_file", lambda path: Short()):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)
        with mock.patch.object(os, "scandir", side_effect=PermissionError("denied")):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)
        nested = self.tree({"a.bin": b"x", "sub/b.bin": b"y"}, self.root / "nested")
        real_scandir = os.scandir

        def fail_in_sub(path):
            if Path(path).name == "sub":
                raise PermissionError("denied")
            return real_scandir(path)

        with mock.patch.object(os, "scandir", fail_in_sub):  # the root lists, one folder below it does not: the digest must not silently drop its files
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", nested)
        s.model_files_sha256(nested)

    def test_the_entry_count_bound_counts_files_and_folders_of_the_whole_walk(self):
        self.assertEqual(s.MAX_MODEL_FILES, 20000)
        folder = self.tree({f"f{i}.bin": b"x" for i in range(5)})
        with mock.patch.object(s, "MAX_MODEL_FILES", 5):
            s.model_files_sha256(folder)  # exactly at the bound
        with mock.patch.object(s, "MAX_MODEL_FILES", 4):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)
        nested = self.tree({"a/1": b"x", "a/2": b"x", "b/3": b"x"}, self.root / "nested")  # 2 folders and 3 files: 5 entries, the root is not counted
        with mock.patch.object(s, "MAX_MODEL_FILES", 5):
            s.model_files_sha256(nested)
        with mock.patch.object(s, "MAX_MODEL_FILES", 4):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", nested)  # the folders count: counting files alone, this walk would pass
        with mock.patch.object(s, "MAX_MODEL_FILES", 2):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", nested)
        # one file and many empty folders: a tree of folders is bounded too, and before any file is read
        many = self.tree({"keep.bin": b"x"}, self.root / "many")
        for number in range(5):
            (many / f"empty{number}").mkdir()
        chain = self.tree({"d1/d2/d3/d4/f.bin": b"x"}, self.root / "chain")  # 4 folders and 1 file
        with mock.patch.object(s, "MAX_MODEL_FILES", 6):
            s.model_files_sha256(many)  # 1 file and 5 folders
        with mock.patch.object(s, "MAX_MODEL_FILES", 5), mock.patch.object(s, "_open_model_file", side_effect=AssertionError("a file was read")):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", many)  # 6 entries; no file was opened before the refusal
        with mock.patch.object(s, "MAX_MODEL_FILES", 5):
            s.model_files_sha256(chain)
        with mock.patch.object(s, "MAX_MODEL_FILES", 4):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", chain)
        # the bound holds while one folder is still being listed: no sub-folder is entered after it was passed
        seen = []
        real_scandir = os.scandir

        def recording_scandir(path):
            seen.append(Path(path).name)
            return real_scandir(path)

        with mock.patch.object(s, "MAX_MODEL_FILES", 3), mock.patch.object(os, "scandir", recording_scandir):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", many)
        self.assertEqual(seen, ["many"])
        # the refusal comes while a huge folder is still being listed, not after the whole listing was held in memory
        consumed = []

        class Lazy:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                for number in range(1000):
                    consumed.append(number)
                    yield types.SimpleNamespace(name=f"e{number}")

        with mock.patch.object(s, "MAX_MODEL_FILES", 3), mock.patch.object(os, "scandir", lambda path: Lazy()):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", many)
        self.assertEqual(consumed, [0, 1, 2, 3])

    def fake_entries(self, entries):
        class Entry:
            def __init__(self, name, mode, attributes=0):
                self.name, self.path = name, str(Path(folder_name) / name)
                self.info = types.SimpleNamespace(st_mode=mode, st_size=1, st_file_attributes=attributes)

            def stat(self, follow_symlinks=True):
                self.follow = follow_symlinks
                return self.info

        folder_name = str(self.root / "model")

        class Scan:
            def __init__(self, items):
                self.items = items

            def __enter__(self):
                return iter(self.items)

            def __exit__(self, *args):
                return False

        items = [Entry(*row) for row in entries]
        return mock.patch.object(os, "scandir", lambda path: Scan(items)), items

    def test_links_reparse_points_and_special_entries_are_refused(self):
        folder = self.tree({"a.bin": b"x"})
        for label, row in (("symlink", ("l", stat.S_IFLNK | 0o777)), ("reparse point on a regular entry", ("r", stat.S_IFREG | 0o644, 0x400)),
                           ("reparse point on a folder", ("j", stat.S_IFDIR | 0o755, 0x410)), ("fifo", ("p", stat.S_IFIFO | 0o644)),
                           ("socket", ("k", stat.S_IFSOCK | 0o644)), ("char device", ("c", stat.S_IFCHR | 0o644))):
            patcher, items = self.fake_entries([("ok.bin", stat.S_IFREG | 0o644), row])
            with self.subTest(label=label), patcher, mock.patch.object(s, "_open_model_file", lambda path: io.BytesIO(b"x")):
                self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)
                self.assertTrue(all(getattr(item, "follow", False) is False for item in items if hasattr(item, "follow")))
        patcher, _ = self.fake_entries([("ok.bin", stat.S_IFREG | 0o644, 0x20)])  # an archive attribute alone is fine
        with patcher, mock.patch.object(s, "_open_model_file", lambda path: io.BytesIO(b"x")):
            s.model_files_sha256(folder)

    def test_a_real_junction_or_symlink_inside_or_as_the_root_is_refused(self):
        outside = self.tree({"secret.bin": b"s"}, self.root / "outside")
        folder = self.tree({"a.bin": b"x"})
        link = folder / "link"
        made = self.make_link(link, outside)
        self.assertTrue(made)
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)
        root_link = self.root / "rootlink"
        self.make_link(root_link, folder)
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", root_link)  # refused at the junction inside it as well
        # the model root itself is a junction to a clean folder (no link anywhere inside it): refused for the root, before it is listed and before any file is read
        clean = self.tree({"a.bin": b"x", "sub/b.bin": b"y"}, self.root / "clean")
        clean_link = self.root / "cleanlink"
        self.make_junction(clean_link, clean)
        info = os.lstat(clean_link)
        self.assertTrue(stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400, "the test link is not a link or reparse point")
        listed = []
        real_scandir = os.scandir

        def recording_scandir(path):
            listed.append(str(path))
            return real_scandir(path)

        with mock.patch.object(os, "scandir", recording_scandir), mock.patch.object(s, "_open_model_file", side_effect=AssertionError("a file was read")):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", clean_link)
        self.assertEqual(listed, [])
        s.model_files_sha256(clean)  # the folder behind the link is fine on its own: only the link was refused
        # the same root checks from metadata alone, on every platform: a symbolic link, and a directory with the reparse-point attribute
        real_lstat = os.lstat
        for label, mode, attributes in (("symbolic link", stat.S_IFLNK | 0o777, 0), ("reparse point", stat.S_IFDIR | 0o755, 0x410)):
            fake = types.SimpleNamespace(st_mode=mode, st_size=0, st_file_attributes=attributes)
            listed.clear()
            with self.subTest(root=label), mock.patch.object(os, "scandir", recording_scandir), \
                    mock.patch.object(s, "_open_model_file", side_effect=AssertionError("a file was read")), \
                    mock.patch.object(os, "lstat", lambda path, fake=fake: fake if str(path) == str(clean) else real_lstat(path)):
                self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", clean)
            self.assertEqual(listed, [])

    def test_a_real_directory_symbolic_link_as_the_root_is_refused_before_any_file_is_read(self):
        clean = self.tree({"a.bin": b"x"}, self.root / "clean")
        link = self.root / "symlink"
        try:
            os.symlink(clean, link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create a symbolic link here: " + str(exc))
        self.addCleanup(lambda: os.rmdir(link) if os.path.isdir(link) else None)
        self.assertTrue(os.path.islink(link))
        with mock.patch.object(s, "_open_model_file", side_effect=AssertionError("a file was read")):
            self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", link)

    def make_junction(self, link, target):
        """A junction with the standard library (no privilege needed); mklink /J, or a skip, where that is not available."""
        if os.name == "nt":
            try:
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
            except (ImportError, AttributeError, OSError):
                return self.make_link(link, target)
            self.addCleanup(lambda: os.rmdir(link) if os.path.isdir(link) else None)
            return True
        return self.make_link(link, target)

    def make_link(self, link, target):
        if os.name == "nt":
            done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
            if done.returncode != 0:
                self.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
            self.addCleanup(lambda: os.rmdir(link) if os.path.isdir(link) else None)
            return True
        try:
            os.symlink(target, link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create a symbolic link here: " + str(exc))
        return True

    def test_a_real_file_symlink_is_refused(self):
        folder = self.tree({"a.bin": b"x"})
        target = self.write("target.bin", b"t")
        try:
            os.symlink(target, folder / "l.bin")
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create a symbolic link here: " + str(exc))
        self.refused(s.model_files_sha256, "MODEL_DIR_REFUSED", folder)

    def test_cli_model_hash(self):
        folder = self.tree(self.FILES)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = s.main(["model-hash", "--model-dir", str(folder)])
        self.assertEqual((code, out.getvalue(), err.getvalue()), (0, self.expected(self.FILES) + "\n", ""))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = s.main(["model-hash", "--model-dir", str(self.root / "absent")])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertRegex(err.getvalue(), r"^MODEL_DIR_REFUSED: [^\n]+\n$")
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                s.main(["model-hash"])


class CliTests(TempCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = s.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def files(self, sc=None, gates=None):
        labels, answers = (sc or scenario()).build()
        policy = self.write("policy.json", canonical(policy_with(gates)))
        return self.write("labels.json", labels), self.write("answers.json", answers), policy

    def test_calibrate_is_create_only_and_writes_the_deterministic_bytes(self):
        labels, answers, policy = self.files(gates=gate_set())
        out = self.root / "cal.json"
        code, text, err = self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(out), "--policy", str(policy))
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(text, r"^CALIBRATION_WRITTEN questions=1 calibrated=1 sha256=[0-9a-f]{64} \(evidence only, never a PASS\)\n$")
        raw = out.read_bytes()
        self.assertEqual(raw, s.calibration_bytes(s.calibrate(labels.read_bytes(), answers.read_bytes(), policy_with(gate_set()), "1.0")))
        self.assertIn(sha(raw), text)
        code, text, err = self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(out), "--policy", str(policy))
        self.assertEqual((code, text), (1, ""))
        self.assertRegex(err, r"^OUT_EXISTS: [^\n]+\n$")
        self.assertEqual(out.read_bytes(), raw)  # untouched

    def test_the_shipped_policy_has_no_gate_so_every_question_is_uncalibrated_but_the_exit_is_zero(self):
        labels, answers, _ = self.files()
        out = self.root / "cal.json"
        code, text, err = self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(out))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("questions=1 calibrated=0", text)
        doc = s.load_calibration(out)
        self.assertEqual(doc["gates"], {"questions": {}})
        self.assertEqual(doc["questions"]["q"]["reasons"], ["NO_GATE"])
        self.assertEqual(s.DEFAULT_POLICY, ROOT / a.POLICY_PATH)

    def test_refused_inputs_exit_non_zero_with_one_line_and_create_nothing(self):
        labels, answers, policy = self.files()
        cases = {
            "LABELS_INVALID": (self.write("bad-labels.json", b"{}"), answers, "1.0", policy),
            "ANSWERS_INVALID": (labels, self.write("bad-answers.json", b"{}"), "1.0", policy),
            "UI_SCALE_INVALID": (labels, answers, "a b", policy),
            "INPUT_UNREADABLE": (self.root / "missing.json", answers, "1.0", policy),
            "POLICY_INVALID": (labels, answers, "1.0", self.write("bad-policy.json", b"{}")),
        }
        for code_name, (lab, ans, scale, pol) in cases.items():
            out = self.root / f"{code_name}.json"
            with self.subTest(code=code_name):
                code, text, err = self.run_cli("calibrate", "--labels", str(lab), "--answers", str(ans), "--ui-scale", scale, "--out", str(out), "--policy", str(pol))
                self.assertEqual((code, text), (1, ""))
                self.assertRegex(err, "^" + code_name + r": [^\n]+\n$")
                self.assertFalse(out.exists())
        out = self.root / "x" / "cal.json"  # the folder is not created
        code, _, err = self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(out), "--policy", str(policy))
        self.assertEqual(code, 1)
        self.assertRegex(err, r"^OUT_UNWRITABLE: ")
        with mock.patch.object(s, "ANSWERS_LIMIT", 10):
            code, _, err = self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(self.root / "o.json"), "--policy", str(policy))
            self.assertEqual(code, 1)
            self.assertRegex(err, r"^ANSWERS_INVALID: ")

    def test_a_failed_write_leaves_no_file(self):
        out = self.root / "partial.json"
        with mock.patch.object(os, "fsync", side_effect=OSError("disk")):
            self.refused(s._create_only, "OUT_UNWRITABLE", out, b"data")
        self.assertFalse(out.exists())

    def test_show_prints_status_reasons_counts_rates_intervals_and_widths(self):
        labels, answers, policy = self.files(gates=gate_set(min_recall=0.95))
        out = self.root / "cal.json"
        self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.25", "--out", str(out), "--policy", str(policy))
        code, text, err = self.run_cli("show", "--calibration", str(out), "--policy", str(policy))
        self.assertEqual((code, err), (0, ""))
        for phrase in ("never a PASS by itself", "gates: CURRENT", "question q: UNCALIBRATED (reasons: RECALL_BELOW; gate: defect)", f"weights_sha256 {WEIGHTS}",
                       f"producer xor-test config_sha256 {CONFIG}", "resolution 1920x1080, ui_scale 1.25", "counts yes=20 no=20 tp=18 fp=2 tn=18 fn=2 tuning_frames=0",
                       "precision 9/10 = 0.900000 on n=20, Wilson 95% interval [0.698966, 0.972134], width 0.273167",
                       "recall 9/10 = 0.900000 on n=20, Wilson 95% interval [0.698966, 0.972134], width 0.273167",
                       "false_negative_rate 1/10 = 0.100000 on n=20, Wilson 95% interval [0.027866, 0.301034], width 0.273167",
                       "false_positive_rate 1/10 = 0.100000 on n=20"):
            self.assertIn(phrase, text)
        self.assertNotIn("\r", text)
        undefined = calibrate(scenario(0, 20, 0, 20), policy_with(gate_set(**LENIENT)))
        path = self.write("u.json", s.calibration_bytes(undefined))
        code, text, _ = self.run_cli("show", "--calibration", str(path))
        self.assertEqual(code, 0)
        self.assertIn("precision undefined (0/0)", text)

    def test_show_states_whether_the_gates_are_current(self):
        labels, answers, policy = self.files(gates=gate_set())
        out = self.root / "cal.json"
        self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(out), "--policy", str(policy))
        current = "gates: CURRENT"
        changed = "gates: CHANGED since calibration (every gate is FAIL GATES_CHANGED)"
        code, text, err = self.run_cli("show", "--calibration", str(out), "--policy", str(policy))
        self.assertEqual((code, err), (0, ""))
        self.assertIn(current, text)
        self.assertNotIn(changed, text)
        # the default policy is the toolkit's, which holds no gate: this calibration's gates are not the current ones
        code, text, err = self.run_cli("show", "--calibration", str(out))
        self.assertEqual((code, err), (0, ""))
        self.assertIn(changed, text)
        self.assertNotIn(current, text)
        self.assertIn("question q: CALIBRATED", text)  # the re-derivation still uses the recorded gates
        edited = self.write("edited-policy.json", canonical(policy_with(gate_set(min_recall=0.95))))
        code, text, _ = self.run_cli("show", "--calibration", str(out), "--policy", str(edited))
        self.assertEqual(code, 0)
        self.assertIn(changed, text)
        self.assertIn("question q: CALIBRATED", text)
        # a calibration written under the shipped policy (no gates) is current against it
        shipped = self.root / "shipped.json"
        self.run_cli("calibrate", "--labels", str(labels), "--answers", str(answers), "--ui-scale", "1.0", "--out", str(shipped))
        code, text, _ = self.run_cli("show", "--calibration", str(shipped))
        self.assertEqual(code, 0)
        self.assertIn(current, text)
        self.assertNotIn(changed, text)
        # an unreadable or invalid policy is a refusal
        self.write("invalid.json", b"{}")
        self.write("bad.json", b"not json")
        for name in ("missing.json", "invalid.json", "bad.json"):
            with self.subTest(policy=name):
                code, text, err = self.run_cli("show", "--calibration", str(out), "--policy", str(self.root / name))
                self.assertEqual((code, text), (1, ""))
                self.assertRegex(err, r"^POLICY_INVALID: [^\n]+\n$")
        # the calibration is loaded first
        code, _, err = self.run_cli("show", "--calibration", str(self.root / "gone.json"), "--policy", str(self.root / "missing.json"))
        self.assertEqual(code, 1)
        self.assertRegex(err, r"^INPUT_UNREADABLE: ")

    def test_show_refuses_a_hand_edited_file(self):
        doc = calibrate(scenario(), policy_with(gate_set()))
        doc["questions"]["q"]["counts"]["tp"] = 19
        path = self.write("edited.json", s.calibration_bytes(doc))
        code, text, err = self.run_cli("show", "--calibration", str(path))
        self.assertEqual((code, text), (1, ""))
        self.assertRegex(err, r"^CALIBRATION_INVALID: [^\n]+\n$")
        code, text, err = self.run_cli("show", "--calibration", str(self.root / "missing.json"))
        self.assertEqual((code, text), (1, ""))
        self.assertRegex(err, r"^INPUT_UNREADABLE: ")

    def test_only_three_commands_exist(self):
        for argv in (["other"], [], ["calibrate"], ["show"]):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
                s.main(argv)
            self.assertEqual(caught.exception.code, 2)

    def test_the_script_runs_standalone_with_a_clean_environment(self):
        labels, answers, policy = self.files(gates=gate_set())
        out = self.root / "cal.json"
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
        env["MODOPS_NO_MODEL_CONFIG"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "system_one.py"), "calibrate", "--labels", str(labels), "--answers", str(answers),
                               "--ui-scale", "1.0", "--out", str(out), "--policy", str(policy)], cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        shown = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "system_one.py"), "show", "--calibration", str(out)], cwd=self.root, env=env,
                               capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0)
        self.assertIn("question q: CALIBRATED", shown.stdout)


class ModuleRuleTests(unittest.TestCase):
    def test_standard_library_only_and_documented_as_evidence(self):
        import ast
        source = (ROOT / "tools" / "system_one.py").read_text(encoding="utf-8")
        self.assertNotIn("\r", source)
        modules = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.add((node.module or "").split(".")[0])
        self.assertLessEqual(modules, set(sys.stdlib_module_names) | {"__future__"})
        self.assertIn("never a PASS by itself", s.__doc__)
        self.assertIn("evidence", s.__doc__.lower())

    def test_the_module_states_that_declared_in_advance_is_procedural(self):
        doc = " ".join(s.__doc__.split())
        self.assertIn('"Thresholds declared in advance" is procedural. The owner commits the gates before the held-out labels and answers exist. '
                      'Re-running `calibrate` after a gate edit on the same held-out set is not detected (same-user limit).', doc)

    def test_the_shipped_policy_has_no_gate_and_no_calibration_makes_every_question_fail(self):
        self.assertNotIn(b"system_one", DEFAULT)
        raw, policy = a.load_policy(ROOT / a.POLICY_PATH)
        self.assertEqual(raw, DEFAULT)
        self.assertNotIn("system_one", policy)
        self.assertEqual(s.gates_sha256(policy), sha(canonical({"questions": {}})))
        for key in ("health_bar", "main_menu", "q"):
            self.assertEqual(s.gate(key, None, None, None, (raw, policy)), ("FAIL", "NO_GATE"))


if __name__ == "__main__":
    unittest.main()
