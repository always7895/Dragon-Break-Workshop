"""SX1: the System-One scripts (qa_vision.py, qa_pilot.py, qa_keys.py) use only the standard library. Image helpers, qa_vision against a fake
llama-server and the capture entrypoints; no model, no real server, no game.

Removed with the decider (slice SX1): test_cpu_uses_reference_fallback_imports, test_cuda_does_not_change_optional_extensions and
test_late_cpu_configuration_requires_fresh_process (they tested configure_cpu_kernels, the torch/FLA workaround that is gone) and
test_both_entrypoints_configure_before_model_imports (replaced by the standard-library import checks below)."""
import ast
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import random
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import system_one as s3a  # noqa: E402
import system_one_client as sc  # noqa: E402
from system_one_fake import FakeLlama, closed_port_url  # noqa: E402

SPEC = importlib.util.spec_from_file_location("qa_cpu_vision_test", ROOT / "scripts/runtime/qa_vision.py")
vision = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vision)
HASH = hashlib.sha256(b"weights").hexdigest()
RUNTIME = ROOT / "scripts" / "runtime"
STDLIB = set(sys.stdlib_module_names)
SIBLINGS = {"qa_vision", "qa_pilot"}


def imported(path):
    names = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    return names


def decode_png(data):
    """(width, height, rgb) of a PNG written by encode_png (8-bit RGB, filter 0), decoded independently of the encoder."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    position, chunks = 8, {}
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        body = data[position + 8:position + 8 + length]
        assert struct.unpack(">I", data[position + 8 + length:position + 12 + length])[0] == zlib.crc32(kind + body) & 0xFFFFFFFF
        chunks[kind] = body
        position += 12 + length
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    assert (depth, color, compression, filtering, interlace) == (8, 2, 0, 0, 0)
    raw = zlib.decompress(chunks[b"IDAT"])
    stride = width * 3
    rows = []
    for y in range(height):
        line = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        assert line[0] == 0
        rows.append(line[1:])
    return width, height, b"".join(rows)


def reference_box(rgb, width, height, kx, ky):
    out_w, out_h = width // kx, height // ky
    out = bytearray()
    for oy in range(out_h):
        for ox in range(out_w):
            for c in range(3):
                total = sum(rgb[((oy * ky + dy) * width + ox * kx + dx) * 3 + c] for dy in range(ky) for dx in range(kx))
                out.append(total // (kx * ky))
    return bytes(out), out_w, out_h


class StandardLibraryTests(unittest.TestCase):
    def test_the_system_one_scripts_import_only_the_standard_library_and_each_other(self):
        for name in ("qa_vision.py", "qa_pilot.py", "qa_keys.py"):
            with self.subTest(name=name):
                self.assertEqual(sorted(imported(RUNTIME / name) - STDLIB - SIBLINGS), [])

    def test_nothing_of_the_decider_survives_in_the_scripts_the_toolkit_or_the_settings_template(self):
        files = [RUNTIME / "qa_vision.py", RUNTIME / "qa_pilot.py", RUNTIME / "qa_keys.py", RUNTIME / "Invoke-QaLaunch.ps1", RUNTIME / "SkyrimQa.ps1",
                 ROOT / "tools" / "modops.py", ROOT / "tools" / "system_one_client.py", ROOT / "config" / "local-settings.example.json"]
        for path in files:
            text = path.read_text("utf-8-sig")
            with self.subTest(path=path.name):
                self.assertNotIn("decider", text.lower())
                for gone in ("configure_cpu_kernels", "speed_up", "VisionDecisionModel", "slot_logits", "import torch"):
                    self.assertNotIn(gone, text)

    def test_the_example_settings_name_the_sidecar_url_and_folder(self):
        example = json.loads((ROOT / "config" / "local-settings.example.json").read_text("utf-8"))
        self.assertIn("system_one_url", example)
        self.assertIn("system_one_dir", example)
        self.assertNotIn("decider_dir", example)
        self.assertTrue(all(isinstance(v, str) for v in example.values()))


class ImageHelperTests(unittest.TestCase):
    def test_png_size_reads_the_header_and_refuses_everything_else(self):
        png = vision.encode_png(5, 3, bytes(45))
        self.assertEqual(vision.png_size(png), (5, 3))
        for name, data in (("jpeg", b"\xff\xd8\xff" + bytes(60)), ("text", b"hello world, this is not an image at all"), ("empty", b""), ("truncated", png[:30]),
                           ("signature only", png[:8]), ("bad checksum", png[:29] + bytes([png[29] ^ 1]) + png[30:]), ("bad size field, in range", png[:23] + bytes([png[23] ^ 1]) + png[24:]), ("other first chunk", png[:12] + b"IDAT" + png[16:])):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    vision.png_size(data)
        for width, height in ((0, 3), (3, 0), (70000, 3)):
            header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
            data = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + header + struct.pack(">I", zlib.crc32(b"IHDR" + header) & 0xFFFFFFFF)
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError):
                    vision.png_size(data)

    def test_encode_png_round_trips_through_an_independent_decoder(self):
        rng = random.Random(7)
        rgb = bytes(rng.randrange(256) for _ in range(7 * 5 * 3))
        png = vision.encode_png(7, 5, rgb)
        self.assertEqual(decode_png(png), (7, 5, rgb))
        self.assertEqual(vision.png_size(png), (7, 5))

    def test_a_frame_knows_its_size_and_its_blank(self):
        with self.assertRaises(ValueError):
            vision.Frame(2, 2, bytes(11))
        with self.assertRaises(ValueError):
            vision.Frame(0, 2, b"")
        flat = vision.Frame(4, 3, bytes([9, 8, 7]) * 12)
        self.assertTrue(flat.is_uniform())
        lit = bytearray(bytes([9, 8, 7]) * 12)
        lit[20] ^= 1  # one pixel differs in one channel
        self.assertFalse(vision.Frame(4, 3, bytes(lit)).is_uniform())
        self.assertTrue(vision.Frame(1, 1, b"\x01\x02\x03").is_uniform())

    def test_bgrx_rows_become_rgb(self):
        frame = vision.Frame.from_bgrx(2, 1, bytes([1, 2, 3, 255, 4, 5, 6, 255]), {"sampled_qpc_s": 5.0})
        self.assertEqual(frame.rgb, bytes([3, 2, 1, 6, 5, 4]))
        self.assertEqual(frame.info, {"sampled_qpc_s": 5.0})
        with self.assertRaises(ValueError):
            vision.Frame.from_bgrx(2, 1, bytes(7))

    def test_resize_averages_whole_blocks_then_picks_the_nearest_pixel(self):
        rng = random.Random(3)
        rgb = bytes(rng.randrange(256) for _ in range(6 * 4 * 3))
        frame = vision.Frame(6, 4, rgb, {"sampled_qpc_s": 1.5})
        self.assertIs(frame.resize((6, 4)), frame)
        half = frame.resize((3, 2))
        self.assertEqual((half.width, half.height, half.rgb), (3, 2, reference_box(rgb, 6, 4, 2, 2)[0]))
        self.assertEqual(half.info, {"sampled_qpc_s": 1.5})
        self.assertIsNot(half.info, frame.info)
        # a ratio that is not whole: 6x4 to 4x3 averages nothing (6 // 4 == 1) and picks int((x + 0.5) * 6 / 4) columns, int((y + 0.5) * 4 / 3) rows
        picked = frame.resize((4, 3))
        columns, rows = [int((x + 0.5) * 6 / 4) for x in range(4)], [int((y + 0.5) * 4 / 3) for y in range(3)]
        expected = b"".join(rgb[(row * 6 + column) * 3:(row * 6 + column) * 3 + 3] for row in rows for column in columns)
        self.assertEqual(picked.rgb, expected)
        # a block average first, the edge remainder dropped: 5x5 to 2x2 averages 2x2 blocks of the top-left 4x4
        five = vision.Frame(5, 5, bytes(rng.randrange(256) for _ in range(75)))
        self.assertEqual(five.resize((2, 2)).rgb, reference_box(five.rgb, 5, 5, 2, 2)[0])
        # upscaling repeats pixels
        up = vision.Frame(2, 2, bytes(range(12))).resize((4, 4))
        self.assertEqual(up.rgb[:12], bytes(range(0, 3)) * 2 + bytes(range(3, 6)) * 2)
        self.assertEqual((up.width, up.height, len(up.rgb)), (4, 4, 48))

    def test_resize_keeps_a_bright_thin_line_that_a_plain_pick_would_miss(self):
        # a 1-pixel bright row (the compass bar) in a 12x12 black frame, shrunk 4x: the block average keeps it (63), nearest-only would pick other rows
        rgb = bytearray(12 * 12 * 3)
        for x in range(12):
            for c in range(3):
                rgb[(5 * 12 + x) * 3 + c] = 252
        small = vision.Frame(12, 12, bytes(rgb)).resize((3, 3))
        self.assertEqual({small.rgb[(1 * 3 + x) * 3] for x in range(3)}, {63})

    def test_frames_are_saved_and_encoded_as_png(self):
        frame = vision.Frame(3, 2, bytes(range(18)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frame.png"
            frame.save(path)
            self.assertEqual(path.read_bytes(), frame.to_png())
        self.assertEqual(decode_png(frame.to_png()), (3, 2, bytes(range(18))))

    def test_a_large_frame_resizes_in_bounded_time(self):
        rng = random.Random(1)
        frame = vision.Frame(960, 540, bytes(rng.randrange(256) for _ in range(256)) * (960 * 540 * 3 // 256))
        began = time.monotonic()
        small = frame.resize((480, 270))
        self.assertEqual((small.width, small.height, len(small.rgb)), (480, 270, 480 * 270 * 3))
        self.assertLess(time.monotonic() - began, 30)


QUESTIONS = {
    "health_bar": ("Is a red health bar visible near the bottom-left corner of the screen?", ["no", "yes"]),
    "compass": ("Is a thin horizontal compass bar visible at the top center of the screen?", ["no", "yes"]),
    "menu_list": ("Is a vertical list of menu text options visible on the right side of the screen?", ["no", "yes"]),
    "white_textures": ("Are any large surfaces (ground, walls, rocks, armor) rendered plain bright white, as if their textures are missing?", ["no", "yes"]),
}
CONTEXT = "This is a screenshot from the video game The Elder Scrolls V: Skyrim Special Edition, taken during testing."


class VisionMainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
            os.environ.pop(name, None)
        os.environ["MODOPS_LOCAL_SETTINGS"] = str(self.dir / "no-such-settings.json")
        self.fake = FakeLlama().start()
        self.addCleanup(self.fake.stop)
        self.fake.belief = {"no": 0.1, "yes": 0.8}
        os.environ["MODOPS_SYSTEM_ONE_URL"] = self.fake.url
        # runtime QA needs a bound System-One folder (L1F0): a tiny real models folder whose hash the answers document must carry
        self.folder = self.dir / "xor"
        (self.folder / "models").mkdir(parents=True)
        (self.folder / "models" / "xor.gguf").write_bytes(b"weights of the synthetic model")
        self.fake.model_path = str(self.folder / "models" / "xor.gguf")
        os.environ["MODOPS_SYSTEM_ONE_DIR"] = str(self.folder)
        self.weights = s3a.model_files_sha256(self.folder / "models")
        self.shots = [self.png("a.png", 1), self.png("b.png", 2)]
        self.json = str(self.dir / "vision.json")

    def png(self, name, seed):
        path = self.dir / name
        path.write_bytes(vision.encode_png(8, 4, bytes((i * 7 + seed) % 256 for i in range(96))))
        return str(path)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vision.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def paths(self):
        return [path for _, path, _ in self.fake.requests]

    def test_the_questions_and_the_context_are_unchanged(self):
        self.assertEqual(vision.QUESTIONS, QUESTIONS)
        self.assertEqual(vision.CONTEXT, CONTEXT)

    def test_the_answers_document_is_the_calibration_modules_and_the_summary_is_the_old_one(self):
        code, out, err = self.run_main(*self.shots, "--json", self.json)
        self.assertEqual(code, 0, err)
        raw = Path(self.json).read_bytes()
        document = s3a.parse_answers(raw)  # the calibration module's own closed schema
        self.assertEqual(document["schema"], "modops.system-one-answers.v1")
        self.assertEqual(document["weights_sha256"], self.weights)
        self.assertEqual(document["producer"], sc.SystemOneClient(url=self.fake.url).producer())
        self.assertEqual(list(document["questions"]), list(QUESTIONS))
        for key, (text, options) in QUESTIONS.items():
            self.assertEqual(document["questions"][key], {"text": CONTEXT + "\n\n" + text, "options": options})
        self.assertEqual([row["sha256"] for row in document["results"]], [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in self.shots])
        for row in document["results"]:
            self.assertEqual(row["size"], [8, 4])
            self.assertEqual(list(row["answers"]), list(QUESTIONS))
            for entry in row["answers"].values():
                self.assertEqual(entry["answer"], "yes")
                self.assertAlmostEqual(entry["probabilities"]["yes"], 0.8 / 0.9)
                self.assertEqual(set(entry["probabilities"]), {"no", "yes"})
        lines = out.splitlines()
        self.assertEqual(lines[0], "xor 1.2 System-One at " + self.fake.url)
        self.assertEqual(lines[1], "a.png: health_bar=yes (0.889), compass=yes (0.889), menu_list=yes (0.889), white_textures=yes (0.889)")
        self.assertEqual(lines[2][:6], "b.png:")
        self.assertEqual(len(self.fake.completions), 16)  # per frame: four questions, a forward and a reversed request each
        self.assertEqual(self.paths().count("/tokenize"), 2)  # the image proof, once per frame

    def test_the_meta_file_holds_what_the_closed_schema_cannot(self):
        code, out, err = self.run_main(*self.shots, "--json", self.json)
        self.assertEqual(code, 0, err)
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual((meta["url"], meta["model_path"], meta["build_info"], meta["n_ctx"], meta["failed_frames"], meta["weights_bound"]),
                         (self.fake.url, str(self.folder / "models" / "xor.gguf"), "b11632-fake", 8192, 0, True))
        self.assertEqual(meta["producer"], json.loads(Path(self.json).read_text("utf-8"))["producer"])
        self.assertEqual([frame["image"] for frame in meta["frames"]], ["a.png", "b.png"])
        for frame, shot in zip(meta["frames"], self.shots):
            self.assertEqual((frame["sha256"], frame["size"], frame["image_tokens"]), (hashlib.sha256(Path(shot).read_bytes()).hexdigest(), [8, 4], 300))
            self.assertIsInstance(frame["seconds"], float)
            self.assertEqual(frame["answers"], {key: "yes" for key in QUESTIONS})

    def test_the_answers_carry_the_models_hash_and_never_run_without_a_bound_folder(self):
        # L1F0: no all-zero sentinel anywhere: without a folder (or without its models folder) nothing is asked and no answers document exists
        code, out, err = self.run_main(self.shots[0], "--json", self.json)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(Path(self.json).read_text("utf-8"))["weights_sha256"], self.weights)
        self.assertNotEqual(self.weights, "0" * 64)
        self.assertTrue(json.loads(Path(self.json + ".meta.json").read_text("utf-8"))["weights_bound"])
        for name, setup in (("no folder", lambda: os.environ.pop("MODOPS_SYSTEM_ONE_DIR")),
                            ("no models folder", lambda: os.environ.update(MODOPS_SYSTEM_ONE_DIR=str(self.dir / "empty")))):
            with self.subTest(name=name):
                (self.dir / "empty").mkdir(exist_ok=True)
                os.environ["MODOPS_SYSTEM_ONE_DIR"] = str(self.folder)
                setup()
                before = len(self.fake.requests)
                target = str(self.dir / (name.replace(" ", "-") + ".json"))
                code, out, err = self.run_main(self.shots[0], "--json", target)
                self.assertEqual(code, 2)
                self.assertIn("NO_FOLDER", err)
                self.assertFalse(Path(target).exists())  # no answers document, so no placeholder weights hash can reach a calibration
                meta = json.loads(Path(target + ".meta.json").read_text("utf-8"))
                self.assertEqual((meta["weights_bound"], meta["error"]["code"], meta["frames"]), (False, "NO_FOLDER", []))
                self.assertEqual(len(self.fake.requests), before)  # the server was not even asked
                self.assertEqual(out, "")
        self.assertNotIn("0" * 64, (ROOT / "scripts" / "runtime" / "qa_vision.py").read_text("utf-8"))

    def test_the_same_pixels_twice_are_asked_once_and_listed_twice(self):
        copy = self.dir / "a-again.png"
        copy.write_bytes(Path(self.shots[0]).read_bytes())
        code, out, err = self.run_main(self.shots[0], str(copy), "--json", self.json)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(s3a.parse_answers(Path(self.json).read_bytes())["results"]), 1)  # the schema refuses a frame hash twice
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual([frame["image"] for frame in meta["frames"]], ["a.png", "a-again.png"])
        self.assertEqual(meta["frames"][0]["answers"], meta["frames"][1]["answers"])
        self.assertEqual(len(self.fake.completions), 8)
        self.assertEqual(len(out.splitlines()), 3)

    def test_a_frame_with_a_client_error_has_no_answers_and_the_exit_code_is_1(self):
        second = base64.b64encode(Path(self.shots[1]).read_bytes()).decode("ascii")

        def prose(method, path, payload):
            if path == "/completion" and payload["prompt"].get("multimodal_data") == [second]:
                return 200, {"tokens_evaluated": 900, "completion_probabilities": [{"top_logprobs": [{"token": "The", "logprob": -0.1}]}]}
        self.fake.hook = prose
        code, out, err = self.run_main(*self.shots, "--json", self.json)
        self.assertEqual(code, 1)
        self.assertIn("b.png: ERROR LABEL_MASS", err)
        document = s3a.parse_answers(Path(self.json).read_bytes())  # still a valid document: the failed frame is simply absent
        self.assertEqual([row["sha256"] for row in document["results"]], [hashlib.sha256(Path(self.shots[0]).read_bytes()).hexdigest()])
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual(meta["failed_frames"], 1)
        self.assertNotIn("error", meta["frames"][0])
        self.assertEqual(meta["frames"][1]["error"]["code"], "LABEL_MASS")
        self.assertNotIn("answers", meta["frames"][1])
        self.assertEqual(out.splitlines()[1][:6], "a.png:")
        self.assertEqual(len(out.splitlines()), 2)  # no summary line for the failed frame

    def test_when_every_frame_fails_the_document_is_still_written_and_is_not_a_valid_answers_document(self):
        self.fake.image_tokens = 10
        code, out, err = self.run_main(*self.shots, "--json", self.json)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(Path(self.json).read_text("utf-8"))["results"], [])
        with self.assertRaises(s3a.SystemOneError):
            s3a.parse_answers(Path(self.json).read_bytes())
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual([frame["error"]["code"] for frame in meta["frames"]], ["IMAGE_NOT_CONSUMED", "IMAGE_NOT_CONSUMED"])

    def test_files_that_are_not_png_are_refused_frame_by_frame(self):
        jpeg, text = self.dir / "shot.png", self.dir / "text.png"
        jpeg.write_bytes(b"\xff\xd8\xff" + bytes(60))
        text.write_text("not an image at all, just words of some length", encoding="utf-8")
        code, out, err = self.run_main(str(jpeg), self.shots[0], str(text), str(self.dir / "missing.png"), "--json", self.json)
        self.assertEqual(code, 1)
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual([frame.get("error", {}).get("code") for frame in meta["frames"]], ["PNG_INVALID", None, "PNG_INVALID", "INPUT_UNREADABLE"])
        self.assertEqual(len(s3a.parse_answers(Path(self.json).read_bytes())["results"]), 1)

    def test_an_unreachable_sidecar_exits_2_without_an_answers_document(self):
        os.environ["MODOPS_SYSTEM_ONE_URL"] = closed_port_url()
        code, out, err = self.run_main(*self.shots, "--json", self.json)
        self.assertEqual(code, 2)
        self.assertIn("UNREACHABLE", err)
        self.assertFalse(Path(self.json).exists())
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual((meta["error"]["code"], meta["frames"]), ("UNREACHABLE", []))
        os.environ["MODOPS_SYSTEM_ONE_URL"] = "http://example.com:30001"
        self.assertEqual(self.run_main(self.shots[0])[0], 2)  # a remote endpoint is refused, with or without --json

    def test_a_sidecar_that_goes_away_stops_the_run_and_skips_the_rest(self):
        real, calls = sc.SystemOneClient.ask, []

        def ask(client, *args):
            calls.append(1)
            if len(calls) > 4:
                raise sc.SystemOneError("UNREACHABLE", "the server went away")
            return real(client, *args)
        third = self.png("c.png", 3)
        with mock.patch.object(sc.SystemOneClient, "ask", ask):
            code, out, err = self.run_main(*self.shots, third, "--json", self.json)
        self.assertEqual((code, len(calls)), (1, 5))
        meta = json.loads(Path(self.json + ".meta.json").read_text("utf-8"))
        self.assertEqual([frame.get("error", {}).get("code") for frame in meta["frames"]], [None, "UNREACHABLE", "SKIPPED"])

    def test_without_json_nothing_is_written(self):
        before = sorted(os.listdir(self.dir))
        code, out, err = self.run_main(self.shots[0])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(self.dir)), before)


class CaptureEntrypointTests(unittest.TestCase):
    def test_qa_capture_entrypoints_bind_window_and_launcher_passes_observed_target(self):
        runtime = ROOT / "scripts/runtime"
        pilot = ast.parse((runtime / "qa_pilot.py").read_text("utf-8"))
        capture_calls = [node for node in ast.walk(pilot) if isinstance(node, ast.Call) and
                         isinstance(node.func, ast.Attribute) and node.func.attr == "PrintWindow"]
        self.assertTrue(any(len(call.args) == 3 and isinstance(call.args[0], ast.Name) and
                            call.args[0].id == "TARGET_HWND" and isinstance(call.args[2], ast.Constant) and
                            call.args[2].value == 2 for call in capture_calls))
        called = {node.func.attr for node in ast.walk(pilot) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        self.assertNotIn("BitBlt", called)
        self.assertNotIn("GetDC", called)
        self.assertNotIn("GetWindowDC", called)
        for filename in ("qa_pilot.py", "qa_keys.py"):
            source = (runtime / filename).read_text("utf-8")
            self.assertIn('"--pid"', source)
            self.assertIn('"--hwnd"', source)
            self.assertIn('"--creation-filetime"', source)
        launcher = (runtime / "Invoke-QaLaunch.ps1").read_text("utf-8-sig")
        self.assertIn("'--pid',[string]$game.Id,'--hwnd',('0x{0:X}' -f $gameWindow.ToInt64())", launcher)
        self.assertIn("'--creation-filetime',[string]$result.creation_filetime", launcher)
        self.assertIn("-NativeArgs $pilotArgs", launcher)
        self.assertIn("ToFileTimeUtc()", launcher)
        self.assertIn("Save-QaScreenBounded", launcher)
        self.assertTrue((runtime / "Capture-QaWindow.ps1").is_file())
        self.assertIn('"--capture-worker"', (runtime / "qa_pilot.py").read_text("utf-8"))
        library = (runtime / "SkyrimQa.ps1").read_text("utf-8-sig")
        self.assertIn("Capture-QaWindow.ps1", library)
        self.assertIn("Invoke-BoundedNative", library)
        self.assertIn("-TimeoutSeconds 8", library)
        self.assertIn("scripts/development/Bounded-Native.ps1", (ROOT / "tools/Launcher/Build-Launcher.ps1").read_text("utf-8-sig"))
        self.assertIn("CaptureWindow($Window, [uint32]$Process.Id, $dc", library)
        self.assertIn("PrintWindow(h, dst, 2)", library)
        self.assertNotIn("GetWindowDC", library)
        self.assertNotIn("BitBlt", library)
        self.assertNotIn("CopyFromScreen", library)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_the_launch_script_keeps_its_bom_and_parses_in_windows_powershell_5_1(self):
        import subprocess
        path = RUNTIME / "Invoke-QaLaunch.ps1"
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(b"Invoke-Expression", raw)
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        code = "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + str(path).replace("'", "''") + "',[ref]$t,[ref]$e); if($e.Count){exit 1}"
        done = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_launch_script_runs_the_sidecar_scripts_with_the_toolkits_python(self):
        text = (RUNTIME / "Invoke-QaLaunch.ps1").read_text("utf-8-sig")
        self.assertIn("-FilePath $python -NativeArgs $pilotArgs", text)
        self.assertIn("-FilePath $python -NativeArgs $visionArgs", text)
        self.assertIn("system_one_client.py", text)
        self.assertIn("'status'", text)
        for gone in ("MODOPS_DECIDER", "decider_dir", "deciderPython", ".venv"):
            self.assertNotIn(gone, text)

    def test_required_recording_waits_for_ordinary_capture_completion(self):
        # Six ordinary one-second captures must complete before an action can advance; no game or failure injection.
        tree = ast.parse((ROOT / "scripts/runtime/qa_pilot.py").read_text("utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_action")
        env = {"time": time, "CAPTURE_TIMEOUT": 4}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "qa_pilot.run_action", "exec"), env)
        log = {}
        def record(count, every_ms, *, stop):
            frames = []
            for index in range(count):
                time.sleep(1)
                frames.append(f"normal-{index}.png")
            log["recorded"] = frames
        env["run_action"]({"record": [6, 0]}, log, record)
        self.assertEqual(log["recorded"], [f"normal-{i}.png" for i in range(6)])
        self.assertNotIn("record_error", log)


if __name__ == "__main__":
    unittest.main()
