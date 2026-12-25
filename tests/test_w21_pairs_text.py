"""W21, texts and game test: each mistake as a pair (the right case passes, the wrong one is caught), and what must hold for every letter case, encoding, line end, order, length and second run."""
import contextlib, io, itertools, json, random, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture  # noqa: F401  (puts tools/ on the path)
import test_action_qa as aq, test_smoke_model_translate as mt_smoke
import modops_autodebug as ad, modops_model_translate as mt, modops_owner_terms as ot, modops_translate as tr, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
SEEDS = range(40)
quiet = lambda: contextlib.redirect_stdout(io.StringIO())
mixed = lambda rng, s: "".join(rng.choice((c.upper(), c.lower())) for c in s)
TOKENS = ("<Alias=Target>", "%d", "%s", "{0}", "10%", "<br>", "[PageBreak]", "<font color='#FF0000'>")
class Texts(unittest.TestCase):
    def test_simplified_characters_are_seen_and_traditional_ones_are_left_alone(self):
        for chs, cht in (("铁剑", "鐵劍"), ("设置", "設定"), ("网络", "網路"), ("龙", "龍"), ("战争", "戰爭"), ("伤害", "傷害")):
            with self.subTest(chs):
                self.assertEqual(("CHS", "CHT", cht), (tr.classify(chs), tr.classify(cht), tr._s2twp_output(chs)))
                self.assertIsNotNone(mt.check_answer({"en": "Iron Sword"}, chs))
    def test_these_simplified_characters_are_seen_too(self):
        self.assertEqual([], [c for c in "丝别剧焕荚软马" if tr.classify(c) == "CHT" or mt.check_answer({"en": "Horse"}, c) is None])
    def test_a_correction_touches_only_the_wrong_spelling(self):
        for text, want in (("馬克製造的劍", "馬克製造的劍"), ("諾德拉克製造", "諾德拉克製造"), ("他克製自己", "他克制自己"), ("<font face='克製'>克製", "<font face='克製'>克制"), ("Iron", "Iron"), ("", "")):
            with self.subTest(text): self.assertEqual(want, tr.taiwan_unify(text))
        for rng in map(random.Random, SEEDS):
            text = "".join(rng.choice(("軟件", "克製", "龍", "製造", "網絡", "信息", "里面", "Iron ", " ", "\r\n", *TOKENS)) for _ in range(rng.choice((0, 3, 12, 400))))
            once = tr.taiwan_unify(text)
            self.assertEqual((once, tr.protected_tokens(text)), (tr.taiwan_unify(once), tr.protected_tokens(once)), text[:80])
    def test_an_answer_that_lost_or_doubled_a_tag_is_refused(self):
        for rng in map(random.Random, SEEDS):
            tags = rng.sample(TOKENS, rng.randint(1, 4))
            en, zh = "Strike the wolf " + " and ".join(tags) + " then run", lambda t: "攻擊那隻狼 " + "和 ".join(t) + " 然後逃跑"
            self.assertIsNone(mt.check_answer({"en": en}, zh(tags)), tags)
            for bad in (tags[1:], [*tags, tags[0]], *([[tags[0][:-1], *tags[1:]]] if tags[0] != "10%" else ())):  # 百分之 10 is good Chinese
                with self.subTest(tags=tags, bad=bad): self.assertIsNotNone(mt.check_answer({"en": en}, zh(bad)))
    def test_an_answer_out_of_form_or_too_short_is_refused(self):
        long = "The old sword was forged long ago by the blind smith of Whiterun and never lost its edge."
        for en, good, bads in (("Iron Sword", "鐵劍", ("", None, 7, [], "Iron Sword", "铁剑", "鐵のけん", "鐵검", "é\u008d\u0090", "鐵劍" * 60)), (long, "這把古老的劍是很久以前由白漫城的盲眼鐵匠所鍛造，從未失去鋒芒。", ("劍", "", long))):
            item = {"en": en, "where": "WEAP.FULL x"} if en != long else {"en": en}
            self.assertIsNone(mt.check_answer(item, good))
            for bad in bads:
                with self.subTest(en=en[:9], bad=str(bad)[:9]): self.assertIsNotNone(mt.check_answer(item, bad))
    def test_a_translation_file_reads_the_same_in_every_encoding(self):
        codecs = {"utf-16-le+bom": lambda s: b"\xff\xfe" + s.encode("utf-16-le"), "utf-16-be+bom": lambda s: b"\xfe\xff" + s.encode("utf-16-be"), **{c: (lambda s, c=c: s.encode(c)) for c in ("utf-16-le", "utf-8", "utf-8-sig", "cp1252")}}
        for rng in map(random.Random, SEEDS):
            for name, enc in codecs.items():
                words = ("Café", "Sword  ", "Naïve plan", "") + (() if name == "cp1252" else ("鐵劍", "铁剑", "龍" * 5000))
                rows = [(mixed(rng, f"$Key{rng.randrange(5)}"), rng.choice(words)) for _ in range(rng.randint(0, 9))]
                want = {}
                for k, v in rows: want.setdefault(k.casefold(), v)  # the game keeps the first of two equal keys
                with self.subTest(name, rows=len(rows)): self.assertEqual(want, tr._parse_translation_txt_data(enc("".join(f"{k}\t{v}{rng.choice((chr(13) + chr(10), chr(10)))}" for k, v in rows))))
    def test_filling_a_translation_file_twice_changes_nothing_more(self):
        words = {"Iron Sword": "鐵劍", "Deals {0} damage": "造成 {0} 點傷害"}
        for rng in map(random.Random, SEEDS):
            rows = [(f"$K{n}", rng.choice((*words, "龍裔", "Unknown Thing", "", "$Other"))) for n in range(rng.randint(0, 12))]
            data = b"\xff\xfe" + "".join(f"{k}\t{v}{rng.choice((chr(13) + chr(10), chr(10)))}" for k, v in rows).encode("utf-16-le")
            fill = lambda raw: (got[0] if isinstance(got := tr.fill_translation_txt(raw, words), tuple) else got) or raw
            once = fill(data)
            self.assertEqual([(k.casefold(), words.get(v, v)) for k, v in rows], tr._translation_txt_pairs(once))
            self.assertEqual(once, fill(once))
    def test_owner_terms_hold_after_one_pass(self):
        rules = ot._parse({"schema": ot.SCHEMA, "rules": [{"id": "whiterun", "trigger": r"\bWhiterun\b", "flags": "i", "replace": [["雪漫城", "白漫城"]], "scope": "place", "reason": "owner"}]})
        for rng in map(random.Random, SEEDS):
            english, old = mixed(rng, "Go to Whiterun now"), "前往" + "雪漫城" * rng.randint(1, 3) + rng.choice(("", " ", "\r\n"))
            once = ot.apply(english, old, rules)
            self.assertEqual((old.replace("雪漫城", "白漫城"), once, old), (once, ot.apply(english, once, rules), ot.apply("Go to Whiteruns", old, rules)))
            self.assertEqual((False, True, True), tuple(bool(x) for x in (ot.missing_forms(english, once, rules), ot.missing_forms(english, old, rules), ot.old_forms(english, old, rules))))
class LongAndMany(unittest.TestCase):
    def test_a_long_book_comes_back_whole(self):
        for rng in map(random.Random, SEEDS):
            book = "".join(rng.choice(("The dragon came at night. ", "<br>", "\r\n\r\n", "\n", "[pagebreak]", "<font face='x'>Old words</font> ", "Run! ", "word " * 90)) for _ in range(rng.randint(40, 200)))
            if len(book) <= mt.MAX_SOURCE_CHARS: continue
            split = mt._split_long_book(book)
            self.assertEqual(book, mt._join_long_book(split, split["segments"]))
            self.assertLessEqual(max(map(len, split["segments"])), mt.MAX_SOURCE_CHARS)
            for bad in (split["segments"][1:], [*split["segments"][1:], ""], [None, *split["segments"][1:]]): self.assertRaises(ValueError, mt._join_long_book, split, bad)
        for short in ("", "short", None): self.assertRaises(ValueError, mt._split_long_book, short)
    def test_every_text_is_in_one_batch(self):
        for rng in map(random.Random, SEEDS):
            rows = [{"en": f"{n} " + "word " * rng.choice((1, 9, 200, 700)), "mod": f"M{n // rng.choice((3, 50))}"} for n in range(rng.randint(0, 130))]
            got = mt._bounded_batches(rows)
            self.assertEqual([r for r in rows if len(r["en"]) <= mt.MAX_SOURCE_CHARS], [r for b in got for r in b])
            self.assertTrue(all(b and len(b) <= mt.DEFAULT_BATCH_SIZE and len({r["mod"] for r in b}) == 1 and sum(len(r["en"]) for r in b) <= mt.MAX_SOURCE_CHARS for b in got))
    def job(self, rows, runner, **kw):
        help_ = mt_smoke.ModelTranslationSmoke()
        help_.setUp()
        self.addCleanup(help_.doCleanups)
        run = lambda **more: help_.run_job(mt_smoke.fixture_scan(*rows), runner, **{"max_batches": 99, **kw, **more})
        return help_, run
    ROWS = [{"text": f"The {a} dragon guards {b} gate", "mod": f"Mod {a}"} for a in ("red", "blue", "old", "young", "blind", "cold", "tall") for b in ("this", "that")]
    CHINESE = [{"text": t, "mod": "Mod red", "class": "CHT"} for t in ("紅龍守護這道門", "鐵劍")]
    def runner(self, asked, bad=()):
        lock = threading.Lock()
        def run(job, prompt, *a, **kw):
            with lock: asked.append(prompt)
            if any(b in prompt for b in bad): return {"ok": True, "answer": "sorry"}
            return {"ok": True, "answer": {r["text"]: "那條龍守護著大門" for r in self.ROWS if json.dumps(r["text"])[1:-1] in prompt}}
        return run
    def test_six_calls_at_a_time_learn_what_one_at_a_time_learns(self):
        learned = {}
        for workers in (1, 6):
            asked = []
            help_, run = self.job([*self.ROWS, *self.CHINESE], self.runner(asked), workers=workers)
            run()
            learned[workers], first = {k: v for k, v in help_.learned().items() if k in {r["text"] for r in self.ROWS}}, len(asked)
            self.assertEqual({r["text"] for r in self.ROWS}, set(learned[workers]))
            self.assertFalse([p for p in asked for r in self.CHINESE if r["text"] in p], "Chinese text was sent to the model")
            run()
            self.assertEqual(first, len(asked), "a second run asked again")
        self.assertEqual(learned[1], learned[6])
    def test_one_bad_batch_costs_only_its_own_texts(self):
        asked = []
        help_, run = self.job(self.ROWS, self.runner(asked, bad=["The old dragon"]), workers=6)
        run()
        self.assertEqual({r["text"] for r in self.ROWS if r["mod"] != "Mod old"}, {r["text"] for r in self.ROWS} & set(help_.learned()))
class Pictures(unittest.TestCase):
    CHOICES = {"good": "fine", "bad": "broken"}
    def judge(self, answers, backends=("claude-cli",)):
        img = self.enterContext(__import__("tempfile").TemporaryDirectory()) + "/a.png"
        Path(img).write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)
        asked, answers = [], iter(answers)
        def invoke(*a):
            asked.append(a[0])
            if isinstance(got := next(answers), Exception): raise got
            return got
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        with mock.patch.object(vision.systemone, "ask", return_value=None): got = vision.judge(img, "q", self.CHOICES, "good", listing={"backends": [{"name": b, "status": "AVAILABLE"} for b in backends], "jobs": {"vision": [{"backend": b} for b in backends]}}, invoke=invoke)
        return got, asked
    def test_only_a_clear_answer_in_form_is_a_pass(self):
        ok = {"choice": "good", "confidence": 0.95, "reason": "ok"}
        for good in (ok, json.dumps(ok), {**ok, "english_text": []}): self.assertEqual("PASS", self.judge([{"ok": True, "answer": good}])[0]["status"], good)
        self.assertEqual("FAIL", self.judge([{"ok": True, "answer": {**ok, "choice": "bad"}}])[0]["status"])
        bad = [None, "", "good", [], {}, {"choice": "good"}, *({**ok, **x} for x in ({"choice": ["good"]}, {"choice": "GOOD"}, {"confidence": "0.9"}, {"confidence": float("nan")}, {"confidence": 1.5}, {"confidence": -1}, {"confidence": True}, {"confidence": 0.79}, {"reason": 5}, {"reason": "x" * 401}, {"more": 1}, {"english_text": "x"}))]
        for answer in ([{"ok": True, "answer": b} for b in bad] + [{"ok": False, "error": "TIMEOUT"}, {}, TimeoutError(), OSError(), ValueError()]):
            with self.subTest(str(answer)[:90]):
                got, asked = self.judge([answer] * 9)
                self.assertEqual("UNVERIFIED", got["status"])
                self.assertLessEqual(len(asked), 2)
    def test_a_doubt_of_one_model_is_not_overruled_by_the_next(self):
        say = lambda choice, conf: {"ok": True, "answer": {"choice": choice, "confidence": conf, "reason": "r"}}
        for first, want in ((say("bad", 0.5), "UNVERIFIED"), (say("bad", 0.9), "FAIL"), (say("good", 0.5), "PASS")):
            with self.subTest(want): self.assertEqual(want, self.judge([first, say("good", 0.9)], ("claude-cli", "agy"))[0]["status"])
    def test_one_unclear_part_keeps_the_whole_picture_from_passing(self):
        kinds = [{"status": "PASS"}, {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "x"}}, {"status": "UNVERIFIED", "reason": "T"}, {"status": "CRASH"}, {}, None, "PASS"]
        for got in itertools.product(kinds, repeat=2):
            with self.subTest(got):
                res = ui.two_part_verdict("a.png", [(k, k, {}, "x") for k in "ab"], judge=lambda _p, prompt, *a, **kw: got["ab".index(prompt)])
                self.assertEqual(all(isinstance(g, dict) and g.get("status") == "PASS" for g in got), res["status"] == "PASS")
    def test_a_refused_or_missing_menu_is_never_dropped(self):
        names = [f"{n}{x}" for n in sorted(ui._required("menus", False)) for x in ("", "_closed")]
        result = lambda change=lambda rows: rows: ui.finalize_ui_result({"phase": "menus", "checks": change([{"name": n, "status": "PASS", "verdict": {"status": "PASS"}} for n in names])}, mcm_gating=False)
        self.assertEqual("PASS", result()["status"])
        for name, status in itertools.product(names, ("FAIL", "UNVERIFIED", None, "CRASH")):
            with self.subTest(name, status=status): self.assertNotIn("PASS", result(lambda rows: [{**r, "status": status} if r["name"] == name else r for r in rows])["status"])
        for name in names:
            if not name.endswith("_closed"):
                with self.subTest(missing=name): self.assertNotIn("PASS", result(lambda rows: [r for r in rows if r["name"] != name])["status"])
    def test_two_halves_pass_only_when_both_pass(self):
        ok = ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS")
        for a, b in itertools.product((*ok, "DEFERRED", "FAIL", "UNVERIFIED", "CRASH", None), repeat=2):
            with self.subTest((a, b)): self.assertEqual(a in ok and b in ok, ui.merge_ui_results({"status": a, "phase": "menus"}, {"status": b, "phase": "mcm"})["status"] in ok)
class Game(unittest.TestCase):
    def test_a_message_box_that_stays_is_shown_and_never_a_pass(self):
        for closes_after, status in ((0, "SENT"), (1, "SENT"), (5, "SENT"), (99, None)):
            bridge, keys, shots = aq.Bridge(aq.helpers.FakeClock()), mock.Mock(), []
            bridge.sleep, bridge.state["menu_blocked"] = lambda _s: None, closes_after > 0
            keys.key.side_effect = lambda _k: bridge.state.update(menu_blocked=keys.key.call_count < closes_after)
            with self.subTest(closes_after), quiet():
                got = wq.protect_qa_player(keys, aq.helpers.sample_frame("arrival"), shots.append, native=bridge)
                self.assertEqual(status == "SENT", got["status"] == "SENT", got)
                self.assertEqual([f"message-box-{n + 1}" for n in range(min(closes_after, 5))], shots)
    def test_a_game_that_stops_during_the_focus_test_never_passes(self):
        for rng in map(random.Random, SEEDS):
            steals, frozen, sick = [rng.random() < .6 for _ in range(6)], rng.choice((None, *range(6))), rng.choice((None, None, *range(6)))
            native, n = mock.Mock(), itertools.count()
            native.request.side_effect = lambda *a, **kw: (_ for _ in ()).throw(wq.NativeQAError("NATIVE_REPLY_TIMEOUT")) if next(n) == frozen else {}
            seen, turn = itertools.count(), iter(steals)
            got = wq.focus_qa(native, 7, mock.Mock(_foreground_skyrim=lambda pid, allow_alt: (True, None)), check=lambda: "hung" if next(seen) == sick else None, steal=lambda st, pid: next(turn), sleep=lambda s: None)
            want = ("FAIL" if frozen is not None and (sick is None or frozen < sick) else "UNVERIFIED" if sick is not None or not any(steals) else "PASS")
            self.assertEqual(want, got["status"], (steals, frozen, sick))
class Crashes(unittest.TestCase):
    def off(self, culprit, entries, enabled=None):
        st = mock.MagicMock()
        st._enabled_mod_names.return_value = enabled if enabled is not None else [e["name"] for e in entries if e.get("enabled", True)]
        ctx = SimpleNamespace(mo2=Path("Z:/none"), profile_dir=Path("Z:/none"), _autodebug_snapshot="snap")
        with mock.patch.dict("sys.modules", modops_stability=st), quiet(): got = ad.quarantine(ctx, culprit, entries)
        kept = st._set_mods.call_args[0][1] if st._set_mods.called else st._enabled_mod_names.return_value
        return got, set(st._enabled_mod_names.return_value) - set(kept)
    def test_one_crash_switches_off_one_mod_and_what_is_made_for_it(self):
        for rng in map(random.Random, range(300)):
            names = [f"Mod {n}" for n in range(rng.randint(1, 9))] + rng.choice(([], ["SkyUI 5"], ["Tool"]))
            rows = [{"name": n, "enabled": rng.random() < .9, "framework": n == "Tool", rng.choice(("requires", "patch_for")): [mixed(rng, x) for x in rng.sample(names, min(len(names), rng.choice((0, 0, 1, 2)))) if x != n]} for n in names]
            rng.shuffle(rows)
            culprit, want = rng.choice([r["name"] for r in rows]), set()
            grow = {culprit}
            while grow - want:
                want |= grow
                low = {w.casefold() for w in want}
                grow = want | {r["name"] for r in rows if r["enabled"] and low & {x.casefold() for k in ("requires", "patch_for") for x in r.get(k, ())}}
            got, off = self.off(culprit, rows)
            allowed = len(want) <= 6 and not want & {"SkyUI 5", "Tool"} and next(r for r in rows if r["name"] == culprit)["enabled"]
            self.assertEqual((allowed, want if allowed else set()), (got["status"] == "QUARANTINED", off), (culprit, rows, got))
    def test_the_letter_case_of_a_requirement_does_not_matter(self):
        rows = [{"name": "Better Camera"}, {"name": "Camera Fix", "requires": ["better camera"]}]
        self.assertEqual({"Better Camera", "Camera Fix"}, self.off("Better Camera", rows)[1])
    def test_the_culprit_itself_is_found_in_any_letter_case(self):
        rows = [{"name": "Better Camera"}]
        self.assertEqual(("QUARANTINED", {"better CAMERA"}), (lambda r: (r[0]["status"], r[1]))(self.off("Better Camera", rows, enabled=["better CAMERA", "Other"])))
        self.assertEqual("ALREADY_DISABLED", self.off("Better Camera", rows, enabled=["Other"])[0]["status"])
    def test_the_letter_case_in_the_modlist_does_not_matter(self):
        rows = [{"name": "Better Camera"}, {"name": "Camera Fix", "requires": ["better camera"]}]
        self.assertEqual({"Better Camera", "Camera fix"}, self.off("Better Camera", rows, ["Better Camera", "Camera fix"])[1])
if __name__ == "__main__": unittest.main()
