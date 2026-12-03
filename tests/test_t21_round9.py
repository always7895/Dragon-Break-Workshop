"""T21 round 9: QA camera zoom, startup notification localisation, HUD wait, language exceptions."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import modops_translate as tr  # noqa: E402
import modops_uiqa as ui  # noqa: E402
import modops_vision  # noqa: E402
import modops_worldqa as wq  # noqa: E402
import test_action_qa as _aq  # noqa: E402

def make_pex(strings):
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, 3, 2, 0, 1)) + b"\0" * 8 + b"".join(struct.pack(">H", len(n)) + n for n in (b"x.psc", b"user", b"pc"))
    return head + struct.pack(">H", len(strings)) + b"".join(struct.pack(">H", len(s)) + s for s in strings) + b"TAILBYTES"

class PexNotifications(unittest.TestCase):
    dic = {"PDGAXP Initialised!": "PDGAXP 已初始化！", "MCM: Registered": "MCM：已註冊", "new menu(s).": "個新選單。"}
    def test_pex_replacement_allowlist_providers_and_dictionary(self):
        out, changed = tr.fill_pex_notifications(make_pex([b"Notification", b"PDGAXP Initialised!", b"OnInit"]), "PDGAXP_playerscript", self.dic)
        self.assertEqual(({"PDGAXP Initialised!": "PDGAXP 已初始化！"}, [b"Notification", "PDGAXP 已初始化！".encode(), b"OnInit"], True),
                         (changed, tr._pex_string_table(out)[1], out.endswith(b"TAILBYTES")))
        self.assertEqual((out, {}), tr.fill_pex_notifications(out, "PDGAXP_playerscript", self.dic))
        self.assertEqual({}, tr.fill_pex_notifications(make_pex([b"MCM: Registered ", b" new menu(s)."]), "SKI_ConfigManager", self.dic)[1])
        self.assertNotIn("ski_configmanager", tr.PEX_NOTIFICATIONS)
        self.assertEqual({}, tr.fill_pex_notifications(make_pex([b"PDGAXP Initialised!"]), "OtherScript", self.dic)[1])
        with self.assertRaises(ValueError):
            tr.fill_pex_notifications(b"not a pex at all", "PDGAXP_playerscript", self.dic)
        with tempfile.TemporaryDirectory() as d:
            sc = Path(d) / "mods/ModA/Scripts"
            sc.mkdir(parents=True)
            (sc / "PDGAXP_playerscript.pex").write_bytes(make_pex([b"PDGAXP Initialised!"]))
            (sc / "Unlisted.pex").write_bytes(make_pex([b"x"]))
            found = tr.resource_providers(Path(d), ["ModA"])
        self.assertTrue("scripts/pdgaxp_playerscript.pex" in found and "scripts/unlisted.pex" not in found)
        self.assertIn('"pex_notifications"', Path(tr.__file__).read_text(encoding="utf-8"))
        real = tr.load_dictionary(HERE.parent / "config/cht-dictionary.json")
        self.assertTrue(all(k in real for k in ("PDGAXP Initialised!", "MCM: Registered", "new menu(s).")))

class HudAndZoomChecks(unittest.TestCase):
    def test_hud_wait_language_prompt_and_camera_zoom(self):
        frame = lambda c: {"path": "x.png", "image": {"qa_menu_regions": {"notification": [200] * c + [10] * (240 - c)}}}
        seq, s1, s2 = iter([10, 6, 1, 0, 0]), [], []
        q = ui.wait_hud_quiet(lambda l: frame(next(seq)), lambda: None, sleep=s1.append, clock=lambda: len(s1))
        t = ui.wait_hud_quiet(lambda l: frame(20), lambda: None, max_s=6, sleep=s2.append, clock=lambda: 2 * len(s2))
        m = ui.wait_hud_quiet(lambda l: {"path": "x"}, lambda: None, sleep=lambda s: None)
        u = ui.wait_hud_quiet(lambda l: (_ for _ in ()).throw(OSError("gone")), lambda: None, sleep=lambda s: None)
        self.assertEqual((("QUIET", 4), "TIMEOUT", "HUD_REGION_UNAVAILABLE", "UNVERIFIED"),
                         ((q["status"], q["polls"]), t["status"], m["reason"], u["status"]))
        prompt = ui.question_parts("inventory")[1][1]
        self.assertTrue(all(w in prompt for w in ("acronyms", "key", "numbers", "Completionist", "notification")))
        self.assertEqual(0.80, modops_vision.THRESHOLD)
        self.assertTrue("third_person" in wq.CAMERA_RECHECK_GROUPS and "jump_sprint" in wq.CAMERA_RECHECK_GROUPS)
        wheels = []
        _aq.Sender.wheel = lambda self_s, n: wheels.append(n)
        try:
            res, _, _ = _aq.ActionQAOffline("run_actions").run_actions()
        finally:
            del _aq.Sender.wheel
        by_name = {g["name"]: g for g in res["groups"]}
        self.assertEqual(("PASS", [-6, -6, 6, 6], wq.THIRD_PERSON_ZOOM_DETENTS, wq.THIRD_PERSON_ZOOM_DETENTS),
                         (res["status"], wheels, by_name["sheathe_first_person"].get("zoom_restored_detents"), by_name["third_person"].get("zoom_out_detents")))
        for n in ("third_person", "jump_sprint"):
            self.assertIn("-recheck", by_name[n]["camera_extra_screenshot"]["path"])

if __name__ == "__main__":
    unittest.main()
