"""T21: healing cast proof is sampled right after the press with bounded retry; steering"""
import json, re, sys, tempfile, unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parent)]
import modops_actions_extra as extra, modops_translate as tr, modops_uiqa as uiqa, modops_worldqa as wq
import test_t20_actions_extra as _x, test_t20_ui_flow as _flow

FakeNative = _x.FakeNative

class LateCastSender:
    """Cast flag is true only at the start of the hold and gone by the 600 ms sample."""
    def __init__(self, native, *, succeed_on=1): self.native, self.presses, self.succeed_on, self.first_ms, self.keys = native, 0, succeed_on, [], []
    guard = lambda self: None
    mouse = lambda self, dx, dy, steps=4: None
    def key(self, name, ms=80, **kw):
        self.keys.append(name)
        if name == "LCtrl": self.native.state["sneaking"] = not self.native.state["sneaking"]
        if name == "Escape": self.native.state.update(container_menu_open=False, menu_blocked=False)
    def button(self, name, ms=80, **kw):
        if name == "right":
            self.presses += 1
            self.first_ms.append(kw.get("first_ms"))
            self.native.state["casting_healing"] = self.presses >= self.succeed_on
        elif name == "left": self.native.state["attack_state"] = 1
        if kw.get("during"): kw["during"]()
        self.native.state.update(casting_healing=False, attack_state=0)

def run(sender_factory):
    native = FakeNative()
    sender = sender_factory(native)
    val = extra.run_extra(sender, native, lambda l: {"path": f"x/{l}.png"}, health_check=lambda: False, window_state=lambda: {"hung": False}, sleep=lambda s: None)
    return val, sender, {g["name"]: g for g in val["groups"]}

class HealingProof(unittest.TestCase):
    def test_healing_retry_and_exhaustion(self):
        native, reads = FakeNative(), []
        sender, orig = LateCastSender(native), native.request
        def req(cmd, **kw):
            rep = orig(cmd, **kw)
            if cmd == "state" and sender.presses:
                reads.append(1)
                rep["casting_healing"] = len(reads) >= 3
            return rep
        native.request = req
        v1 = extra.run_extra(sender, native, lambda l: {"path": f"x/{l}"}, health_check=lambda: False, window_state=lambda: {"hung": False}, sleep=lambda s: None)
        r1 = {g["name"]: g for g in v1["groups"]}["restoration_healing"]
        self.assertTrue((r1["status"], r1["reason"]) == ("PASS", "HEALING_NATIVE_CAST") and 120 in sender.first_ms, r1)
        _, s2, g2 = run(lambda n: LateCastSender(n, succeed_on=2))
        self.assertEqual(("PASS", 2, 2), (g2["restoration_healing"]["status"], g2["restoration_healing"]["attempts"], s2.presses))
        v3, s3, g3 = run(lambda n: LateCastSender(n, succeed_on=99))
        r3 = g3["restoration_healing"]
        self.assertTrue((r3["status"], r3["reason"], s3.presses) == ("UNVERIFIED", "HEALING_CAST_UNVERIFIED", extra.HEALING_ATTEMPTS) and v3["status"] != "PASS")

class SteeringAndFinalMenu(unittest.TestCase):
    verdict = lambda self, s, r: {"status": s, "reason": r, "answer": {"choice": "mcm_below", "confidence": .93}}
    def test_steering_and_final_menu_and_navigation_scope(self):
        out = uiqa.steering(self.verdict("FAIL", "VISION_WRONG_CHOICE"))
        self.assertEqual(("STEER", "FAIL", "VISION_WRONG_CHOICE"), (out["status"], out["raw_status"], out["raw_reason"]))
        for st, rs in (("PASS", "VISION_EXPECTED"), ("UNVERIFIED", "VISION_LOW_CONFIDENCE"), ("UNVERIFIED", "VISION_NO_VERIFIED_BACKEND")):
            v = self.verdict(st, rs)
            self.assertIs(v, uiqa.steering(v))
        self.assertIsNone(uiqa.steering(None))
        fin = uiqa.ui_verdict({"path": "x.png"}, "skills", judge=lambda p, pr, ch, ex, profile_dir=None: {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "english", "confidence": .95}})
        self.assertEqual(("FAIL", "VISION_WRONG_CHOICE"), (fin["status"], fin["reason"]))
        src = Path(uiqa.__file__).read_text(encoding="utf-8")
        body = src[src.index("def run_ui_checks"):]
        self.assertEqual((4, 4, 0), (len(re.findall(r"steering\(bounded_judge\(path,.*?(?:_CHOICES|rows),", body, re.S)), body.count("steering(bounded_judge("), body.count("steering(judge(")))
        self.assertTrue(all(f"steering({f}" not in src for f in ("ui_verdict", "camera_verdict", "world_closed_verdict")) and 'row["status"] = steering' not in body)

TWEEN_SKILLS = '{\n\t"skseName":"StatsMenu",\n\t"menuName":"SKILLS",\n\t"icon":"skills",\n\t"priority":50,\n\t"category": "top"\n}'
CATEGORIES = '{\r\n\t"top":"character",\r\n\t"left":"inventory",\r\n\t"right":"journal",\r\n\t"bottom":"world"\r\n}'
CE_INI = '\ufeff[Translations]\r\n\r\n# Text to display next to button hint\r\nbuttonCompareText = Compare\r\ndamageLabelText = <font color="#D4D4D4" size="12">Damage:</font>\r\nnotApplicable = N/A\r\nnormalWrapperEnd = </font>\r\nleftHand = Left Hand\r\n'

class TweenAndCompareIni(unittest.TestCase):
    entries = lambda self: tr.usable_dictionary(tr.load_dictionary(Path(__file__).resolve().parents[1] / "config/cht-dictionary.json"))[0]
    def test_tween_menu_categories_and_provider_scan(self):
        usable = self.entries()
        for en, zh in {"ITEMS": "物品", "MAGIC": "魔法", "MAP": "地圖", "QUESTS": "任務", "SKILLS": "技能"}.items(): self.assertEqual(zh, usable.get(en), en)
        data, changed = tr.fill_tween_json(TWEEN_SKILLS.encode(), usable)
        doc = json.loads(data.decode("utf-8"))
        self.assertEqual(({"SKILLS": "技能"}, "技能", {"skseName": "StatsMenu", "icon": "skills", "priority": 50, "category": "top"}, "top"), (changed, doc["menuName"], {k: v for k, v in doc.items() if k != "menuName"}, doc["category"]))
        bom, _ = tr.fill_tween_json(b"\xef\xbb\xbf" + TWEEN_SKILLS.encode(), usable)
        self.assertTrue(bom.startswith(b"\xef\xbb\xbf") and tr.fill_tween_json(bom, usable) == (bom, {}))
        unk = TWEEN_SKILLS.replace("SKILLS", "WHATEVER LABEL").encode()
        self.assertEqual((unk, {}), tr.fill_tween_json(unk, usable))
        src = (Path(__file__).resolve().parents[1] / "tools/modops_translate.py").read_text(encoding="utf-8")
        self.assertTrue("interface/tweenoptions/" in src and 'surface = "tween_json"' in src and "interface/tweenoptions/categories/" in src and '"categories/"' in src)
        d_cat, c_cat = tr.fill_tween_json(CATEGORIES.encode(), usable)
        doc_c = json.loads(d_cat.decode("utf-8"))
        self.assertTrue(set(c_cat) == {"character", "inventory", "journal", "world"} and set(doc_c) == {"top", "left", "right", "bottom"} and all(tr.classify(v) == "CHT" for v in doc_c.values()))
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
        self.assertTrue(["Tween Menu Overhaul 1.2.1", "ModOps - CHT Fill"] == [m for m, _ in found["interface/tweenoptions/skills.json"]] and "interface/tweenoptions/categories/categories.json" in found)
    def test_compare_equipment_ini(self):
        data, changed = tr.fill_compare_translation_ini(CE_INI.encode("utf-8"))
        text = data.decode("utf-8-sig")
        self.assertTrue(data.startswith(b"\xef\xbb\xbf") and "buttonCompareText = 比較\r\n" in text and 'damageLabelText = <font color="#D4D4D4" size="12">傷害:</font>\r\n' in text
                        and "leftHand = 左手" in text and "# Text to display next to button hint" in text and "notApplicable = N/A" in text and "normalWrapperEnd = </font>" in text)
        self.assertEqual(({"buttoncomparetext", "damagelabeltext", "lefthand"}, (data, {})), (set(changed), tr.fill_compare_translation_ini(data)))
        with tempfile.TemporaryDirectory() as tmp:
            mo2, bak = Path(tmp) / "mo2", Path(tmp) / "bak"
            tgt = mo2 / "overwrite" / tr.CE_TRANSLATION_INI
            tgt.parent.mkdir(parents=True)
            tgt.write_bytes(CE_INI.encode("utf-8"))
            self.assertEqual((3, CE_INI.encode("utf-8"), 0, []), (tr.localize_compare_equipment_ini(mo2, bak), (bak / (tgt.name + ".orig")).read_bytes(), tr.localize_compare_equipment_ini(mo2, bak), list(tgt.parent.glob("*.modops-tmp"))))
            self.assertTrue("比較" in tgt.read_text(encoding="utf-8") and tr.localize_compare_equipment_ini(Path(tmp) / "absent") == 0)
        self.assertIn("localize_compare_equipment(ctx)", (Path(__file__).resolve().parents[1] / "tools/modops.py").read_text(encoding="utf-8").split("def go_cht_fill(ctx, lstring=True):", 1)[1].split("def ", 1)[0])

class TabMenuAndCameraJudge(unittest.TestCase):
    def run_case(self, judge, *, tween_native=True):
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        if not tween_native:
            orig = sender.key
            sender.key = lambda n, h=80: (orig(n, h), setattr(native, "tween_open", False) if n == "Tab" else None)
        return uiqa.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"}, judge=judge, health_check=lambda: False, sleep=lambda s: None)
    def test_tab_menu_and_camera_judge(self):
        seen = []
        r1 = self.run_case(lambda p, pr, ch, ex, **kw: (seen.append((ex, pr, ch)), {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}})[1])
        e = next(x for x in seen if x[0] == "all_zh")
        self.assertTrue(next(c for c in r1["checks"] if c["name"] == "tween")["status"] == "PASS" and "some_english" in e[2] and "ONE" in e[1])
        r2 = self.run_case(lambda p, pr, ch, ex, **kw: {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "backend": "fake", "answer": {"choice": "some_english", "confidence": .93}} if ex == "all_zh" and "skills-nav" in str(p) else {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}})
        self.assertTrue(next(c for c in r2["checks"] if c["name"] == "tween")["status"] == "FAIL" and r2["status"] != "PASS")
        r3 = self.run_case(lambda p, pr, ch, ex, **kw: {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}}, tween_native=False)
        t3 = next(c for c in r3["checks"] if c["name"] == "tween")
        self.assertTrue((t3["status"], t3["reason"]) == ("UNVERIFIED", "TWEEN_MENU_NOT_OPEN_NATIVE") and r3["status"] != "PASS")
        for kind in ("inventory", "magic", "map", "skills", "journal", "tween"):
            pr, ch, ex = uiqa.question(kind)
            self.assertTrue("EVERY visible menu label" in pr and "some_english" in ch and "english" in ch and ex == uiqa.MENU_CHOICES[kind])
        for choice, exp_st, key, needle in (("below", "FAIL", "behind_level", "below"), ("no", "FAIL", "yes", "no"), ("whole_level", "PASS", None, None)):
            sc = {}
            out = uiqa.camera_verdict({"path": "x.png"}, judge=lambda p, pr, ch, ex, **kw: (sc.__setitem__(ex, dict(prompt=pr, choices=ch)), {"status": "PASS" if (choice if choice in ch else ex) == ex else "FAIL", "answer": {"choice": choice if choice in ch else ex, "confidence": .95}})[1])
            self.assertEqual(exp_st, out["status"])
            if key: self.assertIn(needle, sc[key]["choices"])
        self.assertEqual({"third_person", "jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames"}, set(wq.CAMERA_JUDGED_GROUPS))

    def test_deferred_checks_and_finalize_ui_result(self):
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        deferred = []
        res = uiqa.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"},
            judge=lambda p, pr, ch, ex, **kw: {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}},
            health_check=lambda: False, sleep=lambda _s: None, phase="menus", deferred_checks=deferred)
        self.assertEqual(("DEFERRED", "UI_VISION_DEFERRED", 7), (res["status"], res["reason"], len(deferred)))
        fail_merge = uiqa.merge_ui_results({"status": "DEFERRED", "phase": "menus", "checks": [], "navigation": []},
            {"status": "UNVERIFIED", "phase": "mcm", "reason": "MCM_LIST_NOT_REACHED", "checks": [], "navigation": []})
        self.assertEqual(("UNVERIFIED", "MCM_LIST_NOT_REACHED"), (fail_merge["status"], fail_merge["reason"]))
        pass_merge = uiqa.merge_ui_results(res, {"status": "PASS", "phase": "mcm", "checks": [], "navigation": []})
        self.assertEqual(("DEFERRED", "all"), (pass_merge["status"], pass_merge["phase"]))
        uiqa.finalize_ui_result(pass_merge, mcm_gating=True)
        self.assertTrue(pass_merge["status"] == "UNVERIFIED" and {"mcm_list", "mcm_page"}.issubset(set(pass_merge["missing"])))
        for row, _frame, _extra, _name, _ro in deferred:
            uiqa.apply_ui_verdict(row, {"status": "PASS", "backend": "fake", "answer": {"choice": "screen_ok", "confidence": .97}})
        miss_skills = {**res, "checks": [dict(r) for r in res["checks"] if r["name"] != "skills"]}
        uiqa.finalize_ui_result(miss_skills, mcm_gating=True)
        self.assertEqual(("UNVERIFIED", ["skills"]), (miss_skills["status"], miss_skills["missing"]))
        bad_close = {**res, "checks": [dict(r, status="UNVERIFIED" if r["name"] == "inventory_closed" else r["status"]) for r in res["checks"]]}
        uiqa.finalize_ui_result(bad_close, mcm_gating=True)
        self.assertEqual(("UNVERIFIED", []), (bad_close["status"], bad_close["missing"]))
        uiqa.finalize_ui_result(res, mcm_gating=True)
        self.assertEqual(("PASS", "ALL_UI_AND_CLOSURES_JUDGED"), (res["status"], res["reason"]))

if __name__ == "__main__":
    unittest.main()
