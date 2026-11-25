"""T21 round 9: QA camera zoom, startup notification localisation, HUD wait, language exceptions."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))

import modops_translate as tr
import modops_uiqa as ui
import modops_worldqa as wq
import test_action_qa as _aq


def make_pex(strings):
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, 3, 2, 0, 1)) + b"\0" * 8
    for name in (b"x.psc", b"user", b"pc"):
        head += struct.pack(">H", len(name)) + name
    table = struct.pack(">H", len(strings)) + b"".join(struct.pack(">H", len(s)) + s for s in strings)
    return head + table + b"TAILBYTES"


class PexNotifications(unittest.TestCase):
    dic = {"PDGAXP Initialised!": "PDGAXP 已初始化！", "MCM: Registered": "MCM：已註冊",
           "new menu(s).": "個新選單。"}

    def test_literal_replaced_and_tail_kept(self):
        raw = make_pex([b"Notification", b"PDGAXP Initialised!", b"OnInit"])
        out, changed = tr.fill_pex_notifications(raw, "PDGAXP_playerscript", self.dic)
        self.assertEqual({"PDGAXP Initialised!": "PDGAXP 已初始化！"}, changed)
        start, strings, end = tr._pex_string_table(out)
        self.assertEqual([b"Notification", "PDGAXP 已初始化！".encode(), b"OnInit"], strings)
        self.assertTrue(out.endswith(b"TAILBYTES"))
        again, changed2 = tr.fill_pex_notifications(out, "PDGAXP_playerscript", self.dic)
        self.assertEqual({}, changed2)
        self.assertEqual(out, again)

    def test_skyui_framework_script_is_not_translated(self):
        raw = make_pex([b"MCM: Registered ", b" new menu(s)."])
        out, changed = tr.fill_pex_notifications(raw, "SKI_ConfigManager", self.dic)
        self.assertEqual({}, changed)
        self.assertNotIn("ski_configmanager", tr.PEX_NOTIFICATIONS)

    def test_only_listed_scripts_and_literals(self):
        raw = make_pex([b"PDGAXP Initialised!"])
        _, changed = tr.fill_pex_notifications(raw, "OtherScript", self.dic)
        self.assertEqual({}, changed)
        with self.assertRaises(ValueError):
            tr.fill_pex_notifications(b"not a pex at all", "PDGAXP_playerscript", self.dic)

    def test_provider_finds_listed_script_only(self):
        with tempfile.TemporaryDirectory() as d:
            mo2 = Path(d)
            sc = mo2 / "mods" / "ModA" / "Scripts"
            sc.mkdir(parents=True)
            (sc / "PDGAXP_playerscript.pex").write_bytes(make_pex([b"PDGAXP Initialised!"]))
            (sc / "Unlisted.pex").write_bytes(make_pex([b"x"]))
            found = tr.resource_providers(mo2, ["ModA"])
        self.assertIn("scripts/pdgaxp_playerscript.pex", found)
        self.assertNotIn("scripts/unlisted.pex", found)

    def test_resource_fill_has_pex_surface(self):
        src = Path(tr.__file__).read_text(encoding="utf-8")
        self.assertIn('"pex_notifications"', src)

    def test_real_dictionary_has_entries(self):
        dic = tr.load_dictionary(HERE.parent / "config" / "cht-dictionary.json")
        for key in ("PDGAXP Initialised!", "MCM: Registered", "new menu(s)."):
            self.assertIn(key, dic)


class HudWait(unittest.TestCase):
    def frame(self, cells):
        return {"path": "x.png", "image": {"qa_menu_regions": {"notification": [200] * cells + [10] * (240 - cells)}}}

    def test_quiet_after_two_clean_frames(self):
        seq = iter([10, 6, 1, 0, 0])
        sleeps = []
        out = ui.wait_hud_quiet(lambda l: self.frame(next(seq)), lambda: None,
                                sleep=sleeps.append, clock=lambda: len(sleeps))
        self.assertEqual("QUIET", out["status"])
        self.assertEqual(4, out["polls"])

    def test_timeout_is_evidence_not_error(self):
        sleeps = []
        out = ui.wait_hud_quiet(lambda l: self.frame(20), lambda: None, max_s=6,
                                sleep=lambda s: sleeps.append(s), clock=lambda: 2 * len(sleeps))
        self.assertEqual("TIMEOUT", out["status"])

    def test_missing_region_and_capture_error(self):
        out = ui.wait_hud_quiet(lambda l: {"path": "x"}, lambda: None, sleep=lambda s: None)
        self.assertEqual("HUD_REGION_UNAVAILABLE", out["reason"])

        def boom(label):
            raise OSError("gone")
        out = ui.wait_hud_quiet(boom, lambda: None, sleep=lambda s: None)
        self.assertEqual("UNVERIFIED", out["status"])


class LanguageQuestion(unittest.TestCase):
    def test_exceptions_stated_and_threshold_kept(self):
        prompt = ui.question_parts("inventory")[1][1]
        for word in ("acronyms", "key or button glyphs".split()[0], "numbers", "Completionist", "notification"):
            self.assertIn(word, prompt)
        import modops_vision
        self.assertEqual(0.80, modops_vision.THRESHOLD)


class CameraZoom(unittest.TestCase):
    def test_extra_frames_and_zoom_out_then_restore(self):
        self.assertIn("third_person", wq.CAMERA_RECHECK_GROUPS)
        self.assertIn("jump_sprint", wq.CAMERA_RECHECK_GROUPS)
        wheels = []
        _aq.Sender.wheel = lambda self, n: wheels.append(n)
        try:
            helper = _aq.ActionQAOffline("run_actions")
            result, sender, bridge = helper.run_actions()
        finally:
            del _aq.Sender.wheel
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual([-6, -6, 6, 6], wheels)
        sheathe = next(g for g in result["groups"] if g["name"] == "sheathe_first_person")
        self.assertEqual(wq.THIRD_PERSON_ZOOM_DETENTS, sheathe.get("zoom_restored_detents"))
        third = next(g for g in result["groups"] if g["name"] == "third_person")
        self.assertEqual(wq.THIRD_PERSON_ZOOM_DETENTS, third.get("zoom_out_detents"))
        for name in ("third_person", "jump_sprint"):
            row = next(g for g in result["groups"] if g["name"] == name)
            self.assertIn("-recheck", row["camera_extra_screenshot"]["path"])


if __name__ == "__main__":
    unittest.main()
