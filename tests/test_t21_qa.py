"""T21 offline QA: healing proof, combat recovery, CHT fill swap, refocus, console windows, vision split and native timeouts."""
import ast, ctypes, hashlib, inspect, json, os, pathlib, re, struct, subprocess, sys, tempfile, unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "tests"
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_actions_extra as extra, modops_ime as ime, modops_models as models
import modops_refocus as refocus_mod, modops_shared as shared, modops_stability as stability
import modops_translate as tr, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
import test_action_qa as _aq, test_smoke_cht_fill_go as _x, test_t20_qa as _t20_qa
from modops_worldqa_startup import await_action_startup_quiet

# T21: healing cast proof is sampled right after the press with bounded retry; steering
FakeNative = _t20_qa.ActionsExtraFakeNative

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
        out = ui.steering(self.verdict("FAIL", "VISION_WRONG_CHOICE"))
        self.assertEqual(("STEER", "FAIL", "VISION_WRONG_CHOICE"), (out["status"], out["raw_status"], out["raw_reason"]))
        for st, rs in (("PASS", "VISION_EXPECTED"), ("UNVERIFIED", "VISION_LOW_CONFIDENCE"), ("UNVERIFIED", "VISION_NO_VERIFIED_BACKEND")):
            v = self.verdict(st, rs)
            self.assertIs(v, ui.steering(v))
        self.assertIsNone(ui.steering(None))
        fin = ui.ui_verdict({"path": "x.png"}, "skills", judge=lambda p, pr, ch, ex, profile_dir=None: {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "english", "confidence": .95}})
        self.assertEqual(("FAIL", "VISION_WRONG_CHOICE"), (fin["status"], fin["reason"]))
        src = Path(ui.__file__).read_text(encoding="utf-8")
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
        sender, native = _t20_qa.FakeSender(), _t20_qa.FakeNative()
        sender.native = native
        if not tween_native:
            orig = sender.key
            sender.key = lambda n, h=80: (orig(n, h), setattr(native, "tween_open", False) if n == "Tab" else None)
        return ui.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"}, judge=judge, health_check=lambda: False, sleep=lambda s: None)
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
        for kind in ("inventory", "magic", "favorites", "map", "skills", "journal", "tween"):
            pr, ch, ex = ui.question(kind)
            self.assertTrue("EVERY visible menu label" in pr and "some_english" in ch and "english" in ch and ex == ui.MENU_CHOICES[kind])
        for choice, exp_st, key, needle in (("below", "FAIL", "behind_level", "below"), ("no", "FAIL", "yes", "no"), ("whole_level", "PASS", None, None)):
            sc = {}
            out = ui.camera_verdict({"path": "x.png"}, judge=lambda p, pr, ch, ex, **kw: (sc.__setitem__(ex, dict(prompt=pr, choices=ch)), {"status": "PASS" if (choice if choice in ch else ex) == ex else "FAIL", "answer": {"choice": choice if choice in ch else ex, "confidence": .95}})[1])
            self.assertEqual(exp_st, out["status"])
            if key: self.assertIn(needle, sc[key]["choices"])
        self.assertEqual({"third_person", "jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames"}, set(wq.CAMERA_JUDGED_GROUPS))

    def test_deferred_checks_and_finalize_ui_result(self):
        sender, native = _t20_qa.FakeSender(), _t20_qa.FakeNative()
        sender.native = native
        deferred = []
        res = ui.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"},
            judge=lambda p, pr, ch, ex, **kw: {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}},
            health_check=lambda: False, sleep=lambda _s: None, phase="menus", deferred_checks=deferred)
        self.assertEqual(("DEFERRED", "UI_VISION_DEFERRED", 8), (res["status"], res["reason"], len(deferred)))
        fail_merge = ui.merge_ui_results({"status": "DEFERRED", "phase": "menus", "checks": [], "navigation": []},
            {"status": "UNVERIFIED", "phase": "mcm", "reason": "MCM_LIST_NOT_REACHED", "checks": [], "navigation": []})
        self.assertEqual(("UNVERIFIED", "MCM_LIST_NOT_REACHED"), (fail_merge["status"], fail_merge["reason"]))
        pass_merge = ui.merge_ui_results(res, {"status": "PASS", "phase": "mcm", "checks": [], "navigation": []})
        self.assertEqual(("DEFERRED", "all"), (pass_merge["status"], pass_merge["phase"]))
        ui.finalize_ui_result(pass_merge, mcm_gating=True)
        self.assertTrue(pass_merge["status"] == "UNVERIFIED" and {"mcm_list", "mcm_page"}.issubset(set(pass_merge["missing"])))
        for row, _frame, _extra, _name, _ro in deferred:
            ui.apply_ui_verdict(row, {"status": "PASS", "backend": "fake", "answer": {"choice": "screen_ok", "confidence": .97}})
        miss_skills = {**res, "checks": [dict(r) for r in res["checks"] if r["name"] != "skills"]}
        ui.finalize_ui_result(miss_skills, mcm_gating=True)
        self.assertEqual(("UNVERIFIED", ["skills"]), (miss_skills["status"], miss_skills["missing"]))
        bad_close = {**res, "checks": [dict(r, status="UNVERIFIED" if r["name"] == "inventory_closed" else r["status"]) for r in res["checks"]]}
        ui.finalize_ui_result(bad_close, mcm_gating=True)
        self.assertEqual(("UNVERIFIED", []), (bad_close["status"], bad_close["missing"]))
        ui.finalize_ui_result(res, mcm_gating=True)
        self.assertEqual(("PASS", "ALL_UI_AND_CLOSURES_JUDGED"), (res["status"], res["reason"]))

# T21 round 3: fail-closed protected combat recovery and MCM language proof.
class Clock:
    t = 0.0
    now = lambda self: self.t
    sleep = lambda self, d: setattr(self, "t", self.t + d)

class StartupCombatRecovery(unittest.TestCase):
    def run_case(self, *, recover="ok", initially_protected=True, camera=True, max_wait_s=22):
        clock, calls, guards = Clock(), [], []
        state = {"ok": True, "ready": True, "protected": initially_protected, "menu_blocked": False, "in_combat": True, "first_person": camera, "third_person": False}
        def recover_combat():
            calls.append(clock.now())
            if recover == "ok":
                state["in_combat"] = False
            return {"command": "combat_quiet", "ok": recover != "refuse", "ready": True, "protected": True, "in_combat": state["in_combat"]}
        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1, probe_state=lambda: (clock.sleep(.1), dict(state))[1],
            valid_state=lambda x: x.get("ok") is True and x.get("ready") is True and x.get("protected") is True and x.get("in_combat") is False and x.get("first_person") != x.get("third_person"),
            recover_combat=recover_combat, guard=lambda: guards.append(clock.now()), health_check=lambda: False,
            clock=clock.now, sleep=clock.sleep, min_settle_s=8, quiet_s=4, max_wait_s=max_wait_s,
            combat_recovery_after_s=5, combat_recovery_cooldown_s=3, max_combat_recoveries=2, sample_interval_s=1)
        return out, calls, guards

    def test_combat_recovery_variants_and_native_surface(self):
        out, calls, guards = self.run_case()
        self.assertEqual(("PASS", 1, True, 4), (out["status"], len(calls), out["combat_recoveries"][0]["accepted"], out["samples"][-1]["consecutive_fast"]), out)
        self.assertTrue(out["samples"][-1]["quiet_s"] >= 4 and len(guards) > 3)
        for kw, exp_st, exp_rs, exp_c in (({"recover": "stuck", "max_wait_s": 18}, "UNVERIFIED", "COMBAT_QUIET_NOT_VERIFIED", 2),
                                          ({"recover": "refuse"}, "UNVERIFIED", "COMBAT_QUIET_REFUSED", 1),
                                          ({"initially_protected": False, "max_wait_s": 12}, "UNVERIFIED", "STARTUP_QUIET_DEADLINE", 0),
                                          ({"camera": False, "max_wait_s": 18}, "UNVERIFIED", "POST_COMBAT_NATIVE_STATE_UNVERIFIED", 1)):
            with self.subTest(**kw):
                o, c, _ = self.run_case(**kw)
                self.assertEqual((exp_st, exp_rs, exp_c), (o["status"], o["reason"], len(c)))
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ('command == "combat_quiet"', "original.captured && !original.restoreRequested", "player->StopCombat();",
                       "actor->IsCombatTarget(player)", "QA_COMBAT_TARGET_LIMIT", "highActorHandles", "middleHighActorHandles",
                       "middleLowActorHandles", "lowActorHandles", "QA_COMBAT_CANDIDATE", '"quiet_affected":{}',
                       "quiet_player_still_in_combat", '"restore_failed_terms":{}', "QA_EQUIPMENT_RESTORE_FAILED_TERMS",
                       "QA_COMBAT_MOUNT_REFUSED_STATE", "IsWeaponDrawn() != original.drawn) player->DrawWeaponMagicHands(original.drawn)"):
            self.assertIn(needle, cpp)
        quiet = cpp[cpp.index('command == "combat_quiet"'):cpp.index("QA_COMBAT_ALREADY_QUIET")]
        self.assertTrue("ToggleGlobalAI" not in cpp and "3000.0f" not in quiet and "Is3DLoaded() &&" not in quiet)
        self.assertEqual(3, inspect.signature(await_action_startup_quiet).parameters["max_combat_recoveries"].default)

class McmCombatAndAtlasTests(unittest.TestCase):
    def test_mcm_mixed_language_and_combat_pending_and_atlas(self):
        prompt, choices, expected = ui.question("mcm_page")
        self.assertTrue(all(s in prompt for s in ("EVERY", "even ONE", "mixed Chinese-English")) and "some_english" in choices and expected == "mcm_page_zh")
        def mixed_judge(path, pr, ch, ex, profile_dir=None):
            if ex != "all_zh":
                return {"status": "PASS", "backend": "fixture", "answer": {"choice": ex, "confidence": 0.99}}
            self.assertTrue("even ONE" in pr and "some_english" in ch)
            return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "backend": "fixture", "answer": {"choice": "some_english", "confidence": 0.99}}
        verdict = ui.ui_verdict({"path": "mixed-mcm.png"}, "mcm_page", judge=mixed_judge)
        self.assertEqual(("FAIL", "some_english"), (verdict["status"], verdict["answer"]["choice"]))
        state = {"ok": True, "ready": True, "protected": True, "tutorials_disabled": True, "bindings_standard": True,
                 "menu_blocked": False, "sword_right": True, "left_empty": True, "in_combat": True}
        class Native:
            request = lambda self, cmd, **kw: (assert_eq := (cmd == "prepare"), dict(state))[1] if cmd == "prepare" else (_ for _ in ()).throw(AssertionError(cmd))
            await_state = lambda self, rep, pred, **kw: rep if pred(rep) else (_ for _ in ()).throw(AssertionError(rep))
        class Sender:
            guard = lambda self: None
        with mock.patch.object(wq, "_save_check_world_frame", return_value=True):
            res = wq.protect_qa_player(Sender(), {"path": "arrival.png"}, None, native=Native())
        self.assertEqual(("SENT", "NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING", False), (res["status"], res["reason"], wq.qa_native_ready(res["state"])))
        dictionary, _ = tr.usable_dictionary(tr.load_dictionary(ROOT / "config/cht-dictionary.json"))
        self.assertEqual(("阿特拉斯 地圖標記", "自動載入設定"), (dictionary["Atlas Map Markers"], dictionary["Autoload Settings"]))
        tab, nl = "\t", "\r\n"
        src = f"$ATLAS_AtlasMapMarkers{tab}Atlas Map Markers{nl}$AutoloadSettings_Header{tab}Autoload Settings{nl}"
        data, changed = tr.fill_translation_txt(bytes.fromhex("fffe") + src.encode("utf-16-le"), dictionary)
        rendered = data[2:].decode("utf-16-le")
        self.assertTrue(len(changed) == 2 and f"$ATLAS_AtlasMapMarkers{tab}阿特拉斯 地圖標記{nl}" in rendered and f"$AutoloadSettings_Header{tab}自動載入設定{nl}" in rendered)

def locked_rename(real):
    return lambda self, target: (_ for _ in ()).throw(PermissionError(13, "access denied", None, 5)) if self.name == tr.FILL_MOD else real(self, target)

class LockedFillSwap(unittest.TestCase):
    def setUp(self):
        self.h = _x.ChtFillGoSmoke("test_real_pipeline_cache_and_exclusion")
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        for n in ("ctx", "output", "set_dictionary", "receipt", "read_profile"):
            setattr(self, n, getattr(self.h, n))
        p = mock.patch.object(modops, "FILL_LOCK_DELAY", 0)
        p.start()
        self.addCleanup(p.stop)

    def files(self):
        return {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}

    def test_locked_swap_inplace_sync_put_file_and_deactivation(self):
        old = set(modops.generate_cht_fill(self.ctx)["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        calls, fake = [], locked_rename(pathlib.Path.rename)
        with mock.patch.object(pathlib.Path, "rename", lambda s, t: (calls.append(1) if s.name == tr.FILL_MOD else None, fake(s, t))[1]):
            res = modops.go_cht_fill(self.ctx)
        new = set(res["plugins"])
        self.assertEqual((modops.FILL_LOCK_RETRIES, False, 1, new, True),
                         (len(calls), res["cached"], len(new), set(self.receipt()["plugins"]), modops.generate_cht_fill(self.ctx)["cached"]))
        self.assertTrue(all(not (self.output / n).exists() for n in old - new) and all((self.output / n).is_file() for n in new))
        self.assertIn("+" + tr.FILL_MOD, (self.ctx.profile_dir / "modlist.txt").read_text())
        before, f_snap = self.read_profile(), self.files()
        self.set_dictionary({"Iron Sword": "鋼劍"})
        with mock.patch.object(pathlib.Path, "rename", locked_rename(pathlib.Path.rename)), \
             mock.patch.object(modops, "_sync_fill_dir", side_effect=[OSError("locked file"), None]), \
             mock.patch("builtins.print") as printed:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        txt = " ".join(str(c) for c in printed.call_args_list)
        self.assertTrue("CHT_FILL_STALE_LOCKED" in txt and "deactivated" not in txt and self.read_profile() == before and self.files() == f_snap)
        folder = self.h.base / "putfile"
        folder.mkdir()
        src, dst = folder / "src.txt", folder / "dest.txt"
        src.write_bytes(b"new")
        dst.write_bytes(b"old")
        real_rep, rc = modops.os.replace, []
        with mock.patch.object(modops.os, "replace", lambda a, b: rc.append(1) or ((_ for _ in ()).throw(PermissionError(13, "denied", None, 5)) if len(rc) < 3 else real_rep(a, b))):
            modops._put_file(src, dst)
        self.assertEqual(b"new", dst.read_bytes())
        dst.write_bytes(b"old")
        with mock.patch.object(modops.os, "replace", side_effect=PermissionError(13, "denied", None, 5)):
            modops._put_file(src, dst)
        self.assertEqual((b"new", ["src.txt", "dest.txt"]), (dst.read_bytes(), sorted((p.name for p in folder.iterdir()), reverse=True)))
        gen = modops.generate_cht_fill(self.ctx)
        b_deact = self.read_profile()
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=OSError(2, "gone")):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.h.assert_disabled(b_deact, gen["plugins"])

class SprintRetap(unittest.TestCase):
    class Bridge(_aq.Bridge):
        retapped = never = False
        def request(self, cmd, **kw):
            reply = super().request(cmd, **kw)
            if cmd == "state" and not self.retapped:
                reply.update(sprinting=False, moving_forward=True, running=True)
            return reply
        await_state = _aq.PollingBridge.await_state

    class Sender(_aq.Sender):
        def retap(self, code):
            self.events.append(("retap", code))
            if not self.bridge.never:
                self.bridge.retapped = self.bridge.state["sprinting"] = True

    def test_sprint_retap_recovery_and_bounded_exhaustion(self):
        for never in (False, True):
            def factory(clock, never=never):
                b = self.Bridge(clock)
                b.never = never
                return b
            with mock.patch.object(_aq, "Sender", self.Sender):
                res, sender, _ = _aq.ActionQAOffline("run_actions").run_actions(bridge_factory=factory)
            row = res["groups"][1]
            if not never:
                self.assertEqual(("PASS", 1, True, 1),
                                 (res["status"], row["sprint_retaps"], row["during"]["sprinting"],
                                  sum(1 for e in sender.events if isinstance(e, tuple) and e[0] == "retap")))
                self.assertNotIn("failing_criterion", row)
            else:
                self.assertEqual(("UNVERIFIED", "sprinting_true", wq.SPRINT_MAX_RETAPS),
                                 (res["status"], row["failing_criterion"], row["sprint_retaps"]))

# T21 round 5: every in-game foreground check uses the same bounded refocus.
class LateStability(_t20_qa.FakeStability):
    def __init__(self, front_after_polls, **kw):
        super().__init__(**kw)
        self.polls, self.front_after = 0, front_after_polls
    def _foreground_hwnd(self):
        if self.front == "other" and self.attempts:
            self.polls += 1
            if self.polls >= self.front_after:
                self.front = "game"
        return super()._foreground_hwnd()
def real_sender(state):
    sent = []
    return wq.InputSender( 7, foreground_pid=lambda: 7 if state["front"] == "game" else 99, foreground_hwnd=lambda: 1 if state["front"] == "game" else 2, main_hwnd=lambda pid: 1, last_input=lambda: 1, send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _s: None), sent
def wrapped(stab, state, tries=3):
    raw, sent = real_sender(state)
    events = []
    class Link:
        def __getattr__(self, name):
            return getattr(stab, name)
        def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
            ok, err = stab._foreground_skyrim(pid, trace=trace, allow_alt=allow_alt)
            state["front"] = stab.front
            return ok, err
    refocus = refocus_mod.make_refocus(7, Link(), sender=raw, events=events, tries=tries, sleep=lambda _s: None)
    return refocus_mod.RefocusSender(raw, refocus), raw, sent, events
class SetupLoss(unittest.TestCase):
    def test_refocus_regain_failure_late_private_and_wiring(self):
        stab = _t20_qa.FakeStability(accept_on=2, thief={ "hwnd": 2, "pid": 99, "exe": "windowsterminal.exe", "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows Terminal"})
        proxy, _, sent, events = wrapped(stab, {"front": "other"})
        proxy.key("Enter", 10)
        self.assertTrue(sent)
        self.assertEqual(("windowsterminal.exe", 2, True), (events[0]["thief_exe"], events[0]["tries"], events[0]["regained"]))
        proxy, _, sent, events = wrapped(_t20_qa.FakeStability(accept_on=None), {"front": "other"})
        self.assertRaises(wq.ForegroundLost, lambda: proxy.key("Enter", 10))
        self.assertEqual([], sent)
        self.assertEqual((3, False), (events[0]["tries"], events[0]["regained"]))
        self.assertTrue(refocus_mod.make_refocus(1, LateStability(front_after_polls=4), events=[], sleep=lambda _s: None)())
        proxy, raw, _, events = wrapped(_t20_qa.FakeStability(accept_on=1), {"front": "other"})
        self.assertEqual(99, proxy._foreground_pid())
        self.assertEqual([], events)
        self.assertIs(raw._last_injected_tick, proxy._last_injected_tick)
        src = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8")
        self.assertIn("sender = ui_sender = modops_refocus.RefocusSender(", src)
        self.assertNotIn(" sender = InputSender(state[\"pid\"])", src)
class SaveCheckLoss(unittest.TestCase):
    def test_save_check_console_regain_and_refuse(self):
        proxy, _, _, events = wrapped(_t20_qa.FakeStability(accept_on=1), {"front": "other"})
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME, sleep=lambda _s: None)
        self.assertNotEqual("REFUSED_FOREGROUND", out["status"])
        self.assertEqual(1, len(events))
        self.assertTrue(events[0]["regained"])
        proxy, _, sent, events = wrapped(_t20_qa.FakeStability(accept_on=None), {"front": "other"})
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME, sleep=lambda _s: None)
        self.assertEqual(("REFUSED_FOREGROUND", 3, []), (out["status"], events[0]["tries"], sent))
class ImeTimeout(unittest.TestCase):
    class Backend:
        pid_of = staticmethod(lambda hwnd: 7)
        get_context = staticmethod(lambda hwnd: None)
        default_ime_hwnd = staticmethod(lambda hwnd: 5)
        def message(self, hwnd, command, value=0, timeout_ms=300):
            raise TimeoutError("SendMessageTimeoutW failed or timed out")
    def test_ime_timeouts_and_verify_veto_comment(self):
        out = ime.close_window_ime(7, 1, backend=self.Backend(), main_hwnd=lambda pid: 1)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("TimeoutError", out["error"])
        guard = ime.GameImeGuard(7, backend=self.Backend(), main_hwnd=lambda pid: 1)
        for _ in range(4):
            out = guard.ensure(hwnd=1, retry=True)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto", (ROOT / "tools" / "modops.py").read_text(encoding="utf-8"))

# T21 round 6: console children never open a window; mid-hold focus loss reruns the group once.
SPAWN = {"run", "Popen", "check_output", "check_call", "call"}
PRE_GAME_ONLY = {"modops_bootstrap.py", "modops_build_pipeline.py", "modops_synthesis.py", "modops_synthesis_install.py"}
SUBPROCESS_KWARGS = {"capture_output", "text", "check", "stdout", "stderr", "stdin"}

def spawn_call(node):
    fn = node.func
    if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "subprocess" and fn.attr in SPAWN:
        return True
    if isinstance(fn, ast.Name) and fn.id in ("runner", "execute"):
        return (bool(node.args) and isinstance(node.args[0], ast.List)) or any(k.arg in SUBPROCESS_KWARGS for k in node.keywords)
    return isinstance(fn, ast.BoolOp) and any(isinstance(v, ast.Attribute) and ast.unparse(v) in {"subprocess." + n for n in SPAWN} for v in fn.values)

class NoConsoleWindowScan(unittest.TestCase):
    def test_spawn_sites_terminate_tree_and_service_cs(self):
        missing, seen = [], 0
        for path in sorted((ROOT / "tools").glob("modops*.py")):
            if path.name in PRE_GAME_ONLY:
                continue
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            owner = {id(inner): fn for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for inner in ast.walk(fn)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and spawn_call(node):
                    seen += 1
                    if any(k.arg == "cwd" and ast.unparse(k.value) == "ctx.mo2" for k in node.keywords) or any(k.arg == "creationflags" for k in node.keywords):
                        continue
                    fn = owner.get(id(node))
                    if any(k.arg is None for k in node.keywords) and fn is not None and "creationflags" in ast.get_source_segment(src, fn):
                        continue
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertTrue(seen > 20 and missing == [])
        calls = []
        shared.terminate_tree(5, runner=lambda args, **kw: calls.append(kw))
        self.assertEqual(getattr(shared.subprocess, "CREATE_NO_WINDOW", 0), calls[0]["creationflags"])
        svc = (ROOT / "tools/launcher/Service.cs").read_text(encoding="utf-8")
        starts = [m.start() for m in re.finditer(r"new ProcessStartInfo\(", svc)]
        self.assertGreaterEqual(len(starts), 3)
        for st in starts:
            txt = svc[st:st + 900]
            if not (txt.startswith('new ProcessStartInfo("explorer.exe"') or "service-fake-child" in txt or "go --profile" in txt[:200]):
                self.assertIn("CreateNoWindow", txt)
        self.assertIn("psi.UseShellExecute = false; psi.CreateNoWindow = true;", svc)

class ThiefOwnerAndFocusRerun(unittest.TestCase):
    TABLE = {4: (0, "system"), 100: (4, "svchost.exe"), 200: (100, "windowsterminal.exe"),
             201: (200, "openconsole.exe"), 202: (201, "python.exe"), 203: (202, "tasklist.exe"), 300: (4, "unrelated.exe")}
    def test_thief_ancestry_and_refocus_events(self):
        with mock.patch.object(stability, "_process_cmdlines") as lines:
            info = stability.process_ancestry(200, table=self.TABLE)
        lines.assert_not_called()
        self.assertEqual((200, 100, "windowsterminal.exe", "svchost.exe", [201, 202, 203], "python.exe", False),
                         (info["pid"], info["ppid"], info["exe"], info["parent_exe"], [c["pid"] for c in info["children"]], info["children"][1]["exe"], "cmdline" in info))
        with mock.patch.object(stability, "_process_table", return_value=self.TABLE), \
             mock.patch.object(stability, "_process_cmdlines", return_value={200: "wt.exe -d D:/x", 202: "python.exe job.py"}) as clines:
            live = stability.process_ancestry(200)
        self.assertEqual(("wt.exe -d D:/x", "python.exe job.py", [200, 201, 202, 203]), (live["cmdline"], live["children"][1]["cmdline"], clines.call_args[0][0]))
        self.assertIsNone(stability.process_ancestry(999, table=self.TABLE)["ppid"])
        if os.name == "nt":
            me = stability.process_ancestry(os.getpid())
            self.assertTrue(me["pid"] == os.getpid() and isinstance(me["ppid"], int) and me["exe"].endswith(".exe"))
        class Stab(_t20_qa.FakeStability):
            def process_ancestry(self, pid):
                return stability.process_ancestry(pid, table=ThiefOwnerAndFocusRerun.TABLE)
        events = []
        self.assertTrue(refocus_mod.make_refocus(1, Stab(thief={"hwnd": 7, "pid": 200, "exe": "windowsterminal.exe",
                        "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows PowerShell"}, accept_on=1), events=events, sleep=lambda _: None)())
        owner = events[0]["thief_owner"]
        self.assertEqual((200, 100, "python.exe"), (owner["pid"], owner["ppid"], owner["children"][1]["exe"]))

    def test_mid_hold_focus_rerun_and_key_release(self):
        def run_with(lost_calls, regain):
            cnt, orig = {"lost": 0, "regain": 0}, _aq.Sender.button
            def btn(s, name, ms, *, during=None):
                if name == "right" and ms == 1800 and cnt["lost"] < lost_calls:
                    cnt["lost"] += 1
                    s.sent += 1
                    raise wq.ForegroundLost("foreground is not the main HWND of Skyrim PID 1")
                return orig(s, name, ms, during=during)
            with mock.patch.object(_aq.Sender, "button", btn), \
                 mock.patch.object(_aq.Sender, "regain_focus", lambda s: cnt.__setitem__("regain", cnt["regain"] + 1) or regain, create=True):
                return _aq.ActionQAOffline("run_actions").run_actions()[0], cnt
        r1, c1 = run_with(1, True)
        self.assertEqual(("PASS", 1, 1, ["flames"], True),
                         (r1["status"], c1["regain"], [g["name"] for g in r1["groups"]].count("flames"), [n["group"] for n in r1["focus_reruns"]], r1["focus_reruns"][0]["regained"]))
        r2, c2 = run_with(2, True)
        self.assertTrue(r2["status"] != "PASS" and r2["failed_group"] == "flames" and c2["regain"] == 1)
        r3, _ = run_with(1, False)
        self.assertEqual(("UNVERIFIED", "flames", False), (r3["status"], r3["failed_group"], r3["focus_reruns"][0]["regained"]))
        state, sent = {"front": "game"}, []
        raw = wq.InputSender(7, foreground_pid=lambda: 7 if state["front"] == "game" else 99,
                             foreground_hwnd=lambda: 1 if state["front"] == "game" else 2, main_hwnd=lambda pid: 1,
                             last_input=lambda: 1, send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _: state.update(front="other"))
        with self.assertRaises(wq.ForegroundLost):
            raw.key("W", 500)
        self.assertEqual([(wq.SCAN["W"], False), (wq.SCAN["W"], True)], sent)
        self.assertEqual((True, False), (refocus_mod.RefocusSender(object(), lambda: True).regain_focus(), refocus_mod.RefocusSender(object(), None).regain_focus()))

# T21 round 8: vision judging never runs inside the timed in-game phase; split questions.
def verdict(expected, choice, conf):
    status = "UNVERIFIED" if conf < vision.THRESHOLD else "PASS" if choice == expected else "FAIL"
    reason = ("VISION_LOW_CONFIDENCE" if conf < vision.THRESHOLD else "VISION_EXPECTED" if choice == expected else "VISION_WRONG_CHOICE")
    return {"status": status, "reason": reason, "backend": "fake", "answer": {"choice": choice, "confidence": conf}}
class CameraSplit(unittest.TestCase):
    def run_cam(self, answers):
        calls = []
        def judge(path, prompt, choices, expected, **kw):
            calls.append((path, expected))
            return answers(path, expected)
        return ui.camera_verdict({"path": "a.png"}, judge=judge), calls
    def test_camera_verdict_and_extra_frame_recheck(self):
        out, calls = self.run_cam(lambda p, e: verdict(e, e, .9))
        self.assertEqual(("PASS", {"yes", "behind_level"}, {"visibility", "position"}), (out["status"], {e for _, e in calls}, set(out["parts"])))
        self.assertEqual("FAIL", self.run_cam(lambda p, e: verdict(e, "partly" if e == "yes" else e, .95))[0]["status"])
        self.assertEqual("FAIL", self.run_cam(lambda p, e: verdict(e, "below" if e == "behind_level" else e, .95))[0]["status"])
        out, _ = self.run_cam(lambda p, e: verdict(e, e, .6 if e == "yes" else .9))
        self.assertEqual(("UNVERIFIED", "VISION_LOW_CONFIDENCE", .8), (out["status"], out["reason"], vision.THRESHOLD))
        group = {"screenshot": {"path": "first.png"}, "camera_extra_screenshot": {"path": "extra.png"}}
        seen = []
        def judge(path, prompt, choices, expected, **kw):
            seen.append(path)
            return verdict(expected, expected, .5 if path == "first.png" else .9)
        out = ui.camera_group_verdict(group, judge=judge)
        self.assertEqual(("PASS", "first.png", {"first.png", "extra.png"}), (out["status"], out["recheck"]["first_screenshot"], set(seen)))
        seen.clear()
        self.assertEqual("UNVERIFIED", ui.camera_group_verdict(dict(group, camera_extra_screenshot=None), judge=judge)["status"])
        self.assertEqual({"first.png"}, set(seen))
class NoInlineJudging(unittest.TestCase):
    def test_no_inline_judging_order_and_timing(self):
        result, _, _ = _aq.ActionQAOffline("run_actions").run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for name in wq.CAMERA_RECHECK_GROUPS:
            row = next(g for g in result["groups"] if g["name"] == name)
            extra = row["camera_extra_screenshot"]["path"]
            self.assertTrue(extra.endswith(name + "-recheck.png") or name + "-recheck" in extra)
            self.assertNotIn("camera_verdict", row)
        self.assertNotIn("camera_judge", wq.run_action_qa.__code__.co_varnames)
        order = models.DEFAULT_ORDERS["vision"]
        self.assertEqual(("claude-cli", "agy"), (order[0], order[1]["backend"]))
        self.assertNotIn("systemone", order)
        listing = {"jobs": {"vision": [{"backend": "claude-cli"}]}, "backends": [{"name": "claude-cli", "status": "AVAILABLE"}]}
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "x.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 200)
            out = vision.judge(img, "q", {"a": "A", "b": "B"}, "a", listing=listing, invoke=lambda *a: {"ok": True, "answer": {"choice": "a", "confidence": .9, "reason": "ok"}})
        self.assertEqual("claude-cli", out["backend"])
        self.assertIn("elapsed_s", out)
        self.assertIn("elapsed_s", out["attempts"][0])
class MenuSplit(_t20_qa.UIFlowOffline):
    def test_menu_split_and_rejudge(self):
        r = ui.ui_verdict({"path": "m.png"}, "inventory", judge=lambda p, pr, c, e, **kw: verdict(e, "some_english" if e == "all_zh" else e, .95))
        self.assertEqual(("FAIL", {"screen", "language"}), (r["status"], set(r["parts"])))
        seen = []
        def judge(path, prompt, choices, expected, **kw):
            if expected in ("screen_ok", "all_zh"):
                seen.append(path)
                if path.endswith("mcm_page.png") or "mcm_page" in path and "recheck" not in path:
                    return verdict(expected, expected, .5)
            return self.judge(path, prompt, choices, expected)
        row = [c for c in self.run_case(judge=judge)["checks"] if c["name"] == "mcm_page"][-1]
        self.assertTrue(row.get("extra_screenshot"))
        self.assertTrue(any("recheck" in p for p in seen))

# T21 round 9: QA camera zoom, startup notification localisation, HUD wait, language exceptions.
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
        self.assertEqual({}, tr.fill_pex_notifications(make_pex([b"MCM: Registered ", b" new menu(s)."]), "UnlistedModScript", self.dic)[1])
        self.assertNotIn("unlistedmodscript", tr.PEX_NOTIFICATIONS)
        _, ski = tr.fill_pex_notifications(make_pex([b"MCM: Registered ", b" new menu(s)."]), "SKI_ConfigManager", self.dic)
        self.assertEqual({"MCM: Registered ", " new menu(s)."}, set(ski))
        self.assertTrue(all(v.strip() and not any(c.isascii() and c.isalpha() for c in v.replace("MCM", "")) for v in ski.values()), ski)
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
        self.assertEqual(0.80, vision.THRESHOLD)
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

# T21 round 10: one recoverable native timeout per action group, CHT fill receipt check, language exception.
def make_fill(root, files, receipt_files=None):
    out = Path(root) / "ModOps - CHT Fill"
    out.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for rel, data in files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        outputs[rel] = hashlib.sha256(data).hexdigest()
    outputs.update(receipt_files or {})
    (out / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
    return out

class Round10And11Tests(unittest.TestCase):
    def run_with(self, fail_flames, fail_resync=False):
        real, seen = _aq.Bridge.request, {"flames": 0, "resync_pending": False, "resync_failed": 0}
        def request(bridge, cmd, *, guard=None, timeout=3):
            if cmd == "flames":
                seen["flames"] += 1
                if seen["flames"] <= fail_flames:
                    seen["resync_pending"] = True
                    bridge.clock.sleep(timeout)
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            elif seen["resync_pending"] and cmd == "state":
                seen["resync_pending"] = False
                if fail_resync:
                    seen["resync_failed"] += 1
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return real(bridge, cmd, guard=guard, timeout=timeout)
        with mock.patch.object(_aq.Bridge, "request", request):
            return _aq.ActionQAOffline("run_actions").run_actions()[0], seen

    def test_timeout_reruns_and_language_exceptions(self):
        r0, _ = self.run_with(0)
        r1, s1 = self.run_with(1)
        note, fl1 = r1["native_reruns"][0], [g for g in r1["groups"] if g["name"] == "flames"]
        self.assertEqual((("PASS", []), ("PASS", 2, 1, "flames", "NATIVE_REPLY_TIMEOUT", True, "NATIVE_REPLY_TIMEOUT", 1, 2, "PASS", True)),
                         ((r0["status"], r0["native_reruns"]),
                          (r1["status"], s1["flames"], len(r1["native_reruns"]), note["group"], note["reason"], note["resync"]["ok"],
                           note["first_attempt"]["reason"], len(fl1), fl1[0]["attempt"], fl1[0]["status"], fl1[0]["during"]["casting_flames"])))
        r2, s2 = self.run_with(2)
        fl2 = [g for g in r2["groups"] if g["name"] == "flames"]
        r3, s3 = self.run_with(1, fail_resync=True)
        fl3 = [g for g in r3["groups"] if g["name"] == "flames"]
        self.assertTrue((r2["status"], r2["reason"], s2["flames"], len(r2["native_reruns"]), fl2[0]["attempt"], fl2[0]["status"])
                        == ("UNVERIFIED", "NATIVE_REPLY_TIMEOUT", 2, 1, 2, "UNVERIFIED") and r2["native_reruns"][0]["first_attempt"]["reason"])
        self.assertEqual(("UNVERIFIED", 1, False, False), (r3["status"], s3["flames"], r3["native_reruns"][0]["resync"]["ok"], "attempt" in fl3[0]))
        self.assertEqual("Rainbows Remade initialized", ui.LANGUAGE_EXCEPTION_LINE)
        for kind in ("inventory", "map", "main_menu"):
            prompt = ui.question_parts(kind)[1][1]
            self.assertTrue("'Rainbows Remade initialized'" in prompt and "any other wording is English" in prompt and prompt.count("Rainbows") == 1)
        lang = dict((k, p) for k, p, _, _ in ui.question_parts("mcm_list"))["language"]
        menu = dict((k, p) for k, p, _, _ in ui.question_parts("main_menu"))["language"]
        self.assertTrue(all(s in lang for s in ("MCM: Registered <N> new menu(s).", "MOD NAMES", "SkyUI logo"))
                        and "news panel" in menu and "must still be Traditional Chinese" in menu
                        and "news panel" not in dict((k, p) for k, p, _, _ in ui.question_parts("inventory"))["language"])

    def test_fill_receipt_security_junctions_and_inplace_swap(self):
        def inv(out):
            with self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_INVALID"):
                modops.check_cht_fill_receipt(out, "before-launch")
        good = hashlib.sha256(b"x").hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual([], modops.cht_fill_receipt_mismatches(root / "nothing"))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(root / "ModOps - CHT Fill", "after-game", True)
            out = make_fill(root, {"Scripts/ski_configmanager.pex": b"translated", "a.txt": b"x"})
            self.assertEqual([], modops.cht_fill_receipt_mismatches(out))
            modops.check_cht_fill_receipt(out, "t")
            modops.check_cht_fill_receipt(out, "after-game", True)
            (out / "Scripts/ski_configmanager.pex").write_bytes(b"original FastLean bytes")
            with self.assertRaises(modops.ModopsError) as c_rev:
                modops.check_cht_fill_receipt(out, "after-game")
            self.assertTrue("CHT_FILL_RECEIPT_MISMATCH[after-game]" in str(c_rev.exception) and "ski_configmanager.pex" in str(c_rev.exception))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(make_fill(root / "m", {"a.txt": b"x"}, {"Scripts/gone.pex": "0" * 64}), "before-launch")
            o2 = make_fill(root / "inv", {"a.txt": b"x"})
            (o2 / ".modops-cht-fill.json").unlink()
            inv(o2)
            (o2 / ".modops-cht-fill.json").write_text("{not json", encoding="utf-8")
            inv(o2)
            inv(make_fill(root / "empty", {}))
            (o2 / ".modops-cht-fill.json").write_text(json.dumps({"schema": "other", "mod": "Someone Else", "outputs": {"a.txt": good}}), encoding="utf-8")
            inv(o2)
            (o2 / "sub").mkdir()
            for outputs in ({"../outside.txt": good}, {"/abs.txt": good}, {"C:/abs.txt": good}, {"a/../b.txt": good}, {"a.txt": None},
                            {"a.txt": good[:10]}, {"a.txt": good.upper()}, {"a\\b.txt": good}, {"NUL": good}, {"nul.txt": good},
                            {"sub/COM1.log": good}, {"lpt9 .": good}, {"a:stream": good}, {"sub": "0" * 64}, {"a\x00b.txt": good}, {"a\x1fb.txt": good}, {"a\nb.txt": good}):
                (o2 / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill", "outputs": outputs}), encoding="utf-8")
                inv(o2)
            with mock.patch.object(modops, "_fill_output_unsafe", side_effect=ValueError("embedded null")):
                inv(make_fill(root / "ve", {"a.txt": b"x"}))
            o_van = make_fill(root / "van", {"a.txt": b"x"})
            (o_van / "a.txt").write_bytes(b"tampered")
            real_load = modops.load_json
            with mock.patch.object(modops, "load_json", lambda p, *a, **k: (res := real_load(p, *a, **k), Path(p).unlink())[0]), \
                 self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_MISMATCH"):
                modops.check_cht_fill_receipt(o_van, "after-game")
            ml = root / "ml"
            ml.mkdir()
            self.assertFalse(modops.cht_fill_enabled(ml))
            (ml / "modlist.txt").write_text("+ModOps - CHT Fill\n", encoding="utf-8")
            self.assertTrue(modops.cht_fill_enabled(ml))
            with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")), self.assertRaisesRegex(modops.ModopsError, "CHT_FILL_RECEIPT_INVALID"):
                modops.cht_fill_enabled(ml)
            (ml / "modlist.txt").write_bytes(b"\xff\xfe\x00bad\x80")
            with self.assertRaises(modops.ModopsError):
                modops.cht_fill_enabled(ml)
            outside, out_j = root / "outside", make_fill(root / "j", {"a.txt": b"x"})
            outside.mkdir()
            (outside / "payload.txt").write_bytes(b"EXTERNAL")
            link = out_j / "linked"
            made = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True, text=True) if os.name == "nt" else None
            ok = made is not None and made.returncode == 0
            if not ok:
                try:
                    os.symlink(str(outside), str(link), target_is_directory=True)
                    ok = True
                except (OSError, NotImplementedError):
                    pass
            if ok:
                try:
                    (out_j / ".modops-cht-fill.json").write_text(json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill",
                                                                             "outputs": {"linked/payload.txt": hashlib.sha256(b"EXTERNAL").hexdigest()}}), encoding="utf-8")
                    inv(out_j)
                finally:
                    try:
                        link.unlink()
                    except OSError:
                        link.rmdir()
            if os.name == "nt":
                o_sw = make_fill(root / "sw", {"a.txt": b"old", "Scripts/ski_configmanager.pex": b"original"})
                pkg = make_fill(root / "pkg", {"a.txt": b"new", "Scripts/ski_configmanager.pex": b"translated", "Scripts/PDGAXP_playerscript.pex": b"t2"})
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateFileW.restype = wintypes.HANDLE
                handle = kernel.CreateFileW(str(o_sw / "a.txt"), 0x80000000 | 0x40000000, 1 | 2, None, 3, 0x80, None)
                try:
                    with mock.patch.object(modops, "FILL_LOCK_DELAY", 0), mock.patch("builtins.print"):
                        self.assertEqual("inplace", modops._swap_fill_dir(o_sw, pkg, root / "previous"))
                    self.assertEqual(([], b"translated"), (modops.cht_fill_receipt_mismatches(o_sw), (o_sw / "Scripts/ski_configmanager.pex").read_bytes()))
                finally:
                    kernel.CloseHandle(handle)
