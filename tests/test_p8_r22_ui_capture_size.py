"""P8 R22: UI and combat vision frames keep 1280x720 detail; keycap legends are not English leaks."""
from __future__ import annotations

import inspect
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_uiqa as uiqa  # noqa: E402
import modops_vision as vision  # noqa: E402
import modops_worldqa as wq  # noqa: E402

W4K, H4K = 3840, 2160


def gradient_4k():
    base = bytes(range(256)) * (W4K * 3 // 256 + 2)
    return b"".join(base[y % 256:y % 256 + W4K * 3] for y in range(H4K))


class UiCaptureSizeTests(unittest.TestCase):
    def capture(self, rgb, label):
        encoded = []
        real = wq.encode_png
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wq.os, "name", "nt"), \
                mock.patch.object(wq, "_thread_dpi_aware"), mock.patch.object(wq, "_skyrim_hwnd", return_value=1), \
                mock.patch.object(wq, "_print_window", return_value=(W4K, H4K, rgb)), \
                mock.patch.object(wq, "encode_png", side_effect=lambda w, h, b: encoded.append((w, h)) or real(w, h, b)):
            out_png = Path(tmp) / f"{label}.png"
            max_w, max_b = wq.vision_capture_size(label)
            out = wq.capture_window(4242, out_png, max_width=max_w, max_bytes=max_b)
            size = out_png.stat().st_size if out_png.exists() else None
        return out, encoded, size

    def test_label_sizes_and_vision_limit(self):
        ui = (wq.UI_VISION_MAX_W, wq.UI_VISION_MAX_B)
        self.assertEqual((1280, 2_500_000), ui)
        self.assertLessEqual(wq.UI_VISION_MAX_B, vision.MAX_IMAGE)
        for label in ("ui-inventory", "ui-magic", "ui-map-recheck", "ui-book", "ui-mcm-nav-0", "combat-mounted",
                      "combat-midswing-1", "combat-shout", "combat-face-front"):
            self.assertEqual(ui, wq.vision_capture_size(label), label)
        for label in ("hud-wait", "action-third_person", "save-check-loading-01", "menu-resend-open", "arrival"):
            self.assertEqual((wq.VISION_MAX_W, wq.VISION_MAX_B), wq.vision_capture_size(label), label)
        self.assertEqual(((960, 450_000), (960, 450_000)),
                         ((wq.VISION_MAX_W, wq.VISION_MAX_B), (vision.CAPTURE_MAX_W, vision.CAPTURE_MAX_B)))

    def test_ui_cap_routes_by_label_and_keeps_explicit_overrides(self):
        src = inspect.getsource(wq._run)
        self.assertIn("max_width=max_w or vision_capture_size(label)[0], max_bytes=max_b or vision_capture_size(label)[1]", src)
        self.assertIn("with pause_perf(): return ui_cap(label)", src)
        self.assertIn("capture=lambda lbl: ui_cap(lbl, max_w=640, max_b=1_000_000)", src)
        self.assertIn('ui_cap(f"save-check-loading-{load_sample_n:02d}", max_w=640, max_b=1_000_000)', src)
        ui_src = inspect.getsource(uiqa.run_ui_checks)
        self.assertTrue('capture("ui-" + label)' in ui_src and 'capture("hud-wait")' in inspect.getsource(uiqa))

    def test_4k_frame_becomes_1280x720_in_one_pass(self):
        for label in ("ui-inventory", "combat-mounted"):
            out, encoded, size = self.capture(gradient_4k(), label)
            self.assertIn("path", out, out)
            self.assertEqual([1280, 720], out["size"])
            self.assertEqual([(1280, 720)], encoded)
            self.assertLessEqual(size, wq.UI_VISION_MAX_B)
        out, encoded, _ = self.capture(gradient_4k(), "hud-wait")
        self.assertEqual(([960, 540], [(960, 540)]), (out["size"], encoded))

    def test_incompressible_4k_frame_steps_down_within_budget(self):
        out, encoded, size = self.capture(random.Random(20261211).randbytes(W4K * H4K * 3), "ui-book")
        self.assertIn("path", out, out)
        self.assertEqual((1280, 720), encoded[0])
        self.assertGreater(len(encoded), 1)
        self.assertLessEqual(size, min(wq.UI_VISION_MAX_B, vision.MAX_IMAGE))


class LanguagePromptTests(unittest.TestCase):
    def test_keycaps_exempt_but_english_and_tofu_still_fail(self):
        name, prompt, choices, expected = uiqa.question_parts("inventory")[1]
        self.assertEqual(("language", "all_zh"), (name, expected))
        for key in ("Tab", "Esc", "Enter", "Space", "Shift", "Ctrl", "Alt", "Wheel", "LMB", "RMB", "F1-F12", "single letters"):
            self.assertIn(key, prompt)
        for rule in ("If even ONE label contains an English word", "a mixed Chinese-English label, choose some_english",
                     "Every other English", "no squares or missing glyphs", "english_text"):
            self.assertIn(rule, prompt)
        self.assertEqual({"all_zh", "some_english", "english", "missing"}, set(choices))
        self.assertIn("squares", choices["missing"])


if __name__ == "__main__":
    unittest.main()
