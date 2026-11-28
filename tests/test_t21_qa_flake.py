"""T21: healing cast proof is sampled right after the press with bounded retry; steering
answers are reported as STEER, never as a failed check or a pass."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_actions_extra as extra
import modops_uiqa as uiqa
import test_t20_actions_extra as _x
FakeNative = _x.FakeNative


class LateCastSender:
    """Cast flag is true only at the start of the hold and gone by the 600 ms sample."""
    def __init__(self, native, *, succeed_on=1):
        self.native, self.presses, self.succeed_on = native, 0, succeed_on
        self.first_ms = []
        self.keys = []
    def guard(self): pass
    def key(self, name, ms=80, **kw):
        self.keys.append(name)
        if name == "LCtrl":
            self.native.state["sneaking"] = not self.native.state["sneaking"]
        if name == "Escape":
            self.native.state.update(container_menu_open=False, menu_blocked=False)
    def mouse(self, dx, dy, steps=4): pass
    def button(self, name, ms=80, **kw):
        cb = kw.get("during")
        if name == "right":
            self.presses += 1
            self.first_ms.append(kw.get("first_ms"))
            self.native.state["casting_healing"] = self.presses >= self.succeed_on
        elif name == "left":
            self.native.state["attack_state"] = 1
        if cb:
            cb()
        self.native.state.update(casting_healing=False, attack_state=0)


def run(sender_factory):
    native = FakeNative()
    sender = sender_factory(native)
    value = extra.run_extra(sender, native, lambda label: {"path": "x/" + label + ".png"},
                            health_check=lambda: False, window_state=lambda: {"hung": False},
                            sleep=lambda s: None)
    return value, sender, {g["name"]: g for g in value["groups"]}


class HealingProof(unittest.TestCase):
    def test_cast_seen_in_a_later_sample_passes(self):
        # the flag is only set for the first reading in the sample list
        native = FakeNative()
        sender = LateCastSender(native)
        reads = []
        orig = native.request
        def request(command, **kw):
            reply = orig(command, **kw)
            if command == "state" and sender.presses and not reads:
                reply["casting_healing"] = False
            if command == "state" and sender.presses:
                reads.append(1)
                reply["casting_healing"] = len(reads) >= 3
            return reply
        native.request = request
        value = extra.run_extra(sender, native, lambda l: {"path": "x/" + l}, health_check=lambda: False,
                                window_state=lambda: {"hung": False}, sleep=lambda s: None)
        row = {g["name"]: g for g in value["groups"]}["restoration_healing"]
        self.assertEqual("PASS", row["status"], row)
        self.assertEqual("HEALING_NATIVE_CAST", row["reason"])
        self.assertIn(120, sender.first_ms)

    def test_retry_then_pass(self):
        value, sender, groups = run(lambda n: LateCastSender(n, succeed_on=2))
        self.assertEqual("PASS", groups["restoration_healing"]["status"], groups["restoration_healing"])
        self.assertEqual(2, groups["restoration_healing"]["attempts"])
        self.assertEqual(2, sender.presses)

    def test_never_cast_stays_unverified_after_bounded_retries(self):
        value, sender, groups = run(lambda n: LateCastSender(n, succeed_on=99))
        row = groups["restoration_healing"]
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertEqual("HEALING_CAST_UNVERIFIED", row["reason"])
        self.assertEqual(extra.HEALING_ATTEMPTS, sender.presses)
        self.assertNotEqual("PASS", value["status"])


class Steering(unittest.TestCase):
    def verdict(self, status, reason):
        return {"status": status, "reason": reason, "answer": {"choice": "mcm_below", "confidence": .93}}

    def test_wrong_choice_is_a_steer_step_with_raw_kept(self):
        out = uiqa.steering(self.verdict("FAIL", "VISION_WRONG_CHOICE"))
        self.assertEqual("STEER", out["status"])
        self.assertEqual("FAIL", out["raw_status"])
        self.assertEqual("VISION_WRONG_CHOICE", out["raw_reason"])

    def test_other_statuses_unchanged(self):
        for st, rs in (("PASS", "VISION_EXPECTED"), ("UNVERIFIED", "VISION_LOW_CONFIDENCE"),
                       ("UNVERIFIED", "VISION_NO_VERIFIED_BACKEND")):
            v = self.verdict(st, rs)
            self.assertIs(v, uiqa.steering(v))
        self.assertIsNone(uiqa.steering(None))


class FinalMenuKeepsFail(unittest.TestCase):
    def test_confident_wrong_final_menu_answer_is_fail_not_steer(self):
        def judge(path, prompt, choices, expected, profile_dir=None):
            return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE",
                    "answer": {"choice": "english", "confidence": .95}}
        out = uiqa.ui_verdict({"path": "x.png"}, "skills", judge=judge)
        self.assertEqual("FAIL", out["status"])
        self.assertEqual("VISION_WRONG_CHOICE", out["reason"])

    def test_steering_is_used_only_on_navigation_judges(self):
        src = Path(uiqa.__file__).read_text(encoding="utf-8")
        import re
        body = src[src.index("def run_ui_checks"):]
        calls = re.findall(r"steering\(bounded_judge\(path,.*?(?:_CHOICES|rows),", body, re.S)
        self.assertEqual(4, len(calls))
        self.assertEqual(4, body.count("steering(bounded_judge("))
        self.assertEqual(0, body.count("steering(judge("))  # F14: no unbounded navigation judge
        for forbidden in ("ui_verdict", "camera_verdict", "world_closed_verdict"):
            self.assertNotIn("steering(" + forbidden, src)
        # steering results only ever feed navigation records, never result["checks"] status
        self.assertNotIn('row["status"] = steering', body)


import json
import modops_translate as tr
import test_t20_ui_flow as _flow

TWEEN_SKILLS = ('{\n\t"skseName":"StatsMenu",\n\t"menuName":"SKILLS",\n\t"icon":"skills",\n'
                '\t"priority":50,\n\t"category": "top"\n}')


class TweenMenuFill(unittest.TestCase):
    def entries(self):
        raw = tr.load_dictionary(Path(__file__).resolve().parents[1] / "config/cht-dictionary.json")
        return tr.usable_dictionary(raw)[0]

    def test_shipped_dictionary_has_the_five_tab_labels(self):
        usable = self.entries()
        for english, chinese in {"ITEMS": "物品", "MAGIC": "魔法", "MAP": "地圖",
                                 "QUESTS": "任務", "SKILLS": "技能"}.items():
            self.assertEqual(chinese, usable.get(english), english)

    def test_menu_name_is_replaced_and_everything_else_is_kept(self):
        data, changed = tr.fill_tween_json(TWEEN_SKILLS.encode(), self.entries())
        self.assertEqual({"SKILLS": "技能"}, changed)
        doc = json.loads(data.decode("utf-8"))
        self.assertEqual("技能", doc["menuName"])
        self.assertEqual({"skseName": "StatsMenu", "icon": "skills", "priority": 50, "category": "top"},
                         {k: v for k, v in doc.items() if k != "menuName"})

    def test_bom_is_kept_and_a_chinese_label_is_untouched(self):
        data, changed = tr.fill_tween_json(b"\xef\xbb\xbf" + TWEEN_SKILLS.encode(), self.entries())
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        again, changed2 = tr.fill_tween_json(data, self.entries())
        self.assertEqual({}, changed2)
        self.assertEqual(data, again)

    def test_unknown_label_stays_and_is_not_reported(self):
        raw = TWEEN_SKILLS.replace("SKILLS", "WHATEVER LABEL").encode()
        data, changed = tr.fill_tween_json(raw, self.entries())
        self.assertEqual({}, changed)
        self.assertEqual(raw, data)

    def test_resource_scan_knows_the_tween_option_files(self):
        src = (Path(__file__).resolve().parents[1] / "tools/modops_translate.py").read_text(encoding="utf-8")
        self.assertIn("interface/tweenoptions/", src)
        self.assertIn('surface = "tween_json"', src)


class TabMenuQa(unittest.TestCase):
    def run_case(self, judge, *, tween_native=True):
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        if not tween_native:
            original = sender.key

            def key(name, hold_ms=80):
                original(name, hold_ms)
                if name == "Tab":
                    native.tween_open = False
            sender.key = key
        return uiqa.run_ui_checks(sender, native, lambda l: {"path": "fake/" + l + ".png"},
                                  judge=judge, health_check=lambda: False, sleep=lambda s: None)

    def good(self):
        def judge(path, prompt, choices, expected, **kw):
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        return judge

    def test_tab_menu_is_photographed_and_judged(self):
        seen = []

        def judge(path, prompt, choices, expected, **kw):
            seen.append((expected, prompt, choices))
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        result = self.run_case(judge)
        tween = next(c for c in result["checks"] if c["name"] == "tween")
        self.assertEqual("PASS", tween["status"])
        entry = next(x for x in seen if x[0] == "all_zh")
        self.assertIn("some_english", entry[2])
        self.assertIn("ONE", entry[1])

    def test_english_tab_labels_fail_the_menu_check(self):
        def judge(path, prompt, choices, expected, **kw):
            if expected == "all_zh" and "skills-nav" in str(path):
                return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "backend": "fake",
                        "answer": {"choice": "some_english", "confidence": .93}}
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        result = self.run_case(judge)
        tween = next(c for c in result["checks"] if c["name"] == "tween")
        self.assertEqual("FAIL", tween["status"])
        self.assertNotEqual("PASS", result["status"])

    def test_missing_native_signal_is_unverified_never_pass(self):
        result = self.run_case(self.good(), tween_native=False)
        tween = next(c for c in result["checks"] if c["name"] == "tween")
        self.assertEqual("UNVERIFIED", tween["status"])
        self.assertEqual("TWEEN_MENU_NOT_OPEN_NATIVE", tween["reason"])
        self.assertNotEqual("PASS", result["status"])

    def test_language_question_names_every_label_and_has_the_some_english_choice(self):
        for kind in ("inventory", "magic", "map", "skills", "journal", "tween"):
            prompt, choices, expected = uiqa.question(kind)
            self.assertIn("EVERY visible menu label", prompt)
            self.assertIn("some_english", choices)
            self.assertIn("english", choices)
            self.assertEqual(uiqa.MENU_CHOICES[kind], expected)


class CameraJudge(unittest.TestCase):
    def verdict(self, choice):
        seen = {}

        def judge(path, prompt, choices, expected, **kw):
            seen[expected] = dict(prompt=prompt, choices=choices)
            answer = choice if choice in choices else expected
            status = "PASS" if answer == expected else "FAIL"
            return {"status": status, "answer": {"choice": answer, "confidence": .95}}
        return uiqa.camera_verdict({"path": "x.png"}, judge=judge), seen

    def test_camera_below_the_character_fails(self):
        out, seen = self.verdict("below")
        self.assertEqual("FAIL", out["status"])
        self.assertIn("below", seen["behind_level"]["choices"])

    def test_missing_character_fails(self):
        out, seen = self.verdict("no")
        self.assertEqual("FAIL", out["status"])
        self.assertIn("no", seen["yes"]["choices"])

    def test_level_whole_character_passes(self):
        out, _ = self.verdict("whole_level")
        self.assertEqual("PASS", out["status"])

    def test_every_action_group_is_judged(self):
        import modops_worldqa as wq
        self.assertEqual({"third_person", "jump_sprint", "draw_sword", "light_attacks",
                          "power_attack", "block", "flames"}, set(wq.CAMERA_JUDGED_GROUPS))


class TweenProviderScan(unittest.TestCase):
    def test_option_files_are_found_and_the_fill_mod_would_win(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = Path(tmp)
            base = mo2 / "mods" / "Tween Menu Overhaul 1.2.1" / "interface" / "tweenoptions"
            (base / "categories").mkdir(parents=True)
            (base / "skills.json").write_text(TWEEN_SKILLS, encoding="utf-8")
            (base / "categories" / "categories.json").write_text("{}", encoding="utf-8")
            fill = mo2 / "mods" / "ModOps - CHT Fill" / "Interface" / "tweenoptions"
            fill.mkdir(parents=True)
            (fill / "skills.json").write_text(TWEEN_SKILLS.replace("SKILLS", "技能"), encoding="utf-8")
            found = tr.resource_providers(mo2, ["Tween Menu Overhaul 1.2.1", "ModOps - CHT Fill"])
        rel = "interface/tweenoptions/skills.json"
        self.assertEqual(["Tween Menu Overhaul 1.2.1", "ModOps - CHT Fill"], [m for m, _ in found[rel]])
        self.assertIn("interface/tweenoptions/categories/categories.json", found)


CATEGORIES = '{\r\n\t"top":"character",\r\n\t"left":"inventory",\r\n\t"right":"journal",\r\n\t"bottom":"world"\r\n}'


class TweenCategoryFill(unittest.TestCase):
    def entries(self):
        raw = tr.load_dictionary(Path(__file__).resolve().parents[1] / "config/cht-dictionary.json")
        return tr.usable_dictionary(raw)[0]

    def test_four_banner_names_are_translated_keys_kept(self):
        data, changed = tr.fill_tween_json(CATEGORIES.encode(), self.entries())
        self.assertEqual({"character", "inventory", "journal", "world"}, set(changed))
        doc = json.loads(data.decode("utf-8"))
        self.assertEqual({"top", "left", "right", "bottom"}, set(doc))
        for value in doc.values():
            self.assertEqual("CHT", tr.classify(value), value)

    def test_option_file_category_position_is_not_a_label(self):
        data, changed = tr.fill_tween_json(TWEEN_SKILLS.encode(), self.entries())
        self.assertEqual("top", json.loads(data.decode("utf-8"))["category"])

    def test_scanner_and_fill_know_the_categories_folder(self):
        src = (Path(__file__).resolve().parents[1] / "tools/modops_translate.py").read_text(encoding="utf-8")
        self.assertIn("interface/tweenoptions/categories/", src)
        self.assertIn('"categories/"', src)


CE_INI = ("\ufeff[Translations]\r\n\r\n# Text to display next to button hint\r\nbuttonCompareText = Compare\r\n"
          'damageLabelText = <font color="#D4D4D4" size="12">Damage:</font>\r\n'
          "notApplicable = N/A\r\nnormalWrapperEnd = </font>\r\nleftHand = Left Hand\r\n")


class CompareEquipmentIni(unittest.TestCase):
    def test_values_are_translated_wrappers_comments_and_other_keys_kept(self):
        data, changed = tr.fill_compare_translation_ini(CE_INI.encode("utf-8"))
        text = data.decode("utf-8-sig")
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertIn("buttonCompareText = 比較\r\n", text)
        self.assertIn('damageLabelText = <font color="#D4D4D4" size="12">傷害:</font>\r\n', text)
        self.assertIn("leftHand = 左手", text)
        self.assertIn("# Text to display next to button hint", text)
        self.assertIn("notApplicable = N/A", text)
        self.assertIn("normalWrapperEnd = </font>", text)
        self.assertEqual({"buttoncomparetext", "damagelabeltext", "lefthand"}, set(changed))

    def test_idempotent_on_chinese(self):
        data, _ = tr.fill_compare_translation_ini(CE_INI.encode("utf-8"))
        again, changed = tr.fill_compare_translation_ini(data)
        self.assertEqual((data, {}), (again, changed))

    def test_overwrite_file_is_rewritten_once_with_a_backup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = Path(tmp) / "mo2"
            target = mo2 / "overwrite" / tr.CE_TRANSLATION_INI
            target.parent.mkdir(parents=True)
            target.write_bytes(CE_INI.encode("utf-8"))
            backup = Path(tmp) / "bak"
            self.assertEqual(3, tr.localize_compare_equipment_ini(mo2, backup))
            self.assertIn("比較", target.read_text(encoding="utf-8"))
            self.assertEqual(CE_INI.encode("utf-8"), (backup / (target.name + ".orig")).read_bytes())
            self.assertEqual(0, tr.localize_compare_equipment_ini(mo2, backup))
            self.assertFalse(list(target.parent.glob("*.modops-tmp")))

    def test_missing_file_is_a_noop(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(0, tr.localize_compare_equipment_ini(Path(tmp)))

    def test_fill_run_localises_the_file_before_generating(self):
        src = (Path(__file__).resolve().parents[1] / "tools/modops.py").read_text(encoding="utf-8")
        body = src.split("def go_cht_fill(ctx):", 1)[1].split("def ", 1)[0]
        self.assertIn("localize_compare_equipment(ctx)", body)


if __name__ == "__main__":
    unittest.main()
