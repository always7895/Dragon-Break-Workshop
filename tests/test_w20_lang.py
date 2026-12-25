"""W3-LANG: one switch for everything a person reads; fewer MO2 separators without another winner for any file."""
import contextlib, io, json, random, re, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, put
import modops, modops_done, modops_owner_click as page, modops_ready, modops_sort as ms
CJK = re.compile("[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]")
LABELS = json.loads((ROOT / "config/mo2-labels.json").read_text(encoding="utf-8"))
MESSAGES = json.loads((ROOT / "config/ready-messages.json").read_text(encoding="utf-8"))
def runs(names, place): return 1 + sum(place[a][0] != place[b][0] for a, b in zip(names, names[1:]))
def broken(high, got, off, keys, rules):
    """What another order would change: the winner of a file, also with our generated mods switched off, or a rule."""
    def wins(order, hidden): return {k: n for n in reversed(order) if n not in off and not (hidden and n.startswith("ModOps - ")) for k in keys[n]}
    out = [f"winner, generated hidden: {h}" for h in (False, True) if wins(high, h) != wins(got, h)]
    out += [f"{g} no longer above {n}" for g in got if g.startswith("ModOps - ") and g not in off for n in got if n not in off and high.index(g) < high.index(n) and got.index(g) > got.index(n)]
    return out + [f"rule {a} {b}" for a, b in rules if a not in off and b not in off and (high.index(a) < high.index(b)) != (got.index(a) < got.index(b))]
class GroupTests(unittest.TestCase):
    def cases(self, count=250):
        rng, kinds = random.Random(20261223), [(i, k) for i, t in enumerate(LABELS["themes"]) for k in ("", *t["kinds"])]
        for _ in range(count):
            high = [("ModOps - " if rng.random() < .1 else "M") + str(i) for i in range(rng.randrange(2, 60))]
            keys = {n: {n, *rng.sample("abcdefghijkl", rng.choice((0, 0, 1, 3)))} for n in high}
            yield high, {n for n in high if rng.random() < .2}, keys, {n: kinds[-1] if n[1] == "o" else rng.choice(kinds[:12]) for n in high}, [rng.sample(high, 2) for _ in range(len(high) // 6)]
    def grouped(self, high, off, keys, place, rules):
        with mock.patch.dict(ms.LABELS, min_kind=2, min_again=3), mock.patch.object(ms, "_asset_keys", lambda folder: keys[folder.name]), mock.patch.object(ms, "ThreadPoolExecutor", lambda _n: contextlib.nullcontext(SimpleNamespace(map=map))):
            return ms.group_mods("mods", high, off, place, rules)
    def test_generated_lists_keep_every_winner_and_rule(self):
        before = after = 0
        for high, off, keys, place, rules in self.cases():
            rows = self.grouped(high, off, keys, place, rules)
            got = [n for _, names in rows for n in names][::-1]
            self.assertEqual((sorted(high), []), (sorted(got), broken(high, got, off, keys, rules)))
            for (t, _), names in rows: self.assertEqual({t} if names else set(), {place[n][0] for n in names})
            before, after = before + runs(high, place), after + runs(got, place)
            if any(n.startswith("ModOps - ") for n in high): continue
            more = [*high, "New"]  # one more mod that shares nothing: the others keep their places
            new = self.grouped(more, off, {**keys, "New": {"New"}}, {**place, "New": place[high[0]]}, rules)
            self.assertEqual(got, [n for _, names in new for n in names if n != "New"][::-1])
        self.assertLess(after, before / 2)
    def test_an_order_that_forgets_a_constraint_is_caught(self):
        forget = {"files": lambda c: (*c[:2], {n: {n} for n in c[0]}, *c[3:]), "one file": lambda c: (*c[:2], {n: k - {"a"} for n, k in c[2].items()}, *c[3:]), "rules": lambda c: (*c[:4], ()), "one rule": lambda c: (*c[:4], c[4][1:])}
        for name, spoil in forget.items():
            self.assertTrue(any(broken(c[0], [n for _, names in self.grouped(*spoil(c)) for n in names][::-1], c[1], c[2], c[4]) for c in self.cases()), name)
        with mock.patch.object(ms, "_UI_PINNED", re.compile("(?!)")):
            self.assertTrue(any(broken(c[0], [n for _, names in self.grouped(*c) for n in names][::-1], c[1], c[2], c[4]) for c in self.cases()), "generated on top")
    def test_one_material_set_counts_as_one_file(self):  # PGPatcher takes the material of the highest mod that has any map of it
        with tempfile.TemporaryDirectory() as tmp:
            put(Path(tmp) / "Pbr/Textures/PBR/wall/stone_rmaos.dds"), put(Path(tmp) / "Plain/textures/wall/stone.dds"), put(Path(tmp) / "Other/textures/wall/stone2.dds")
            pbr, plain, other = (ms._asset_keys(Path(tmp) / n) for n in ("Pbr", "Plain", "Other"))
        self.assertTrue(pbr & plain and not other & plain)
class LanguageDataTests(unittest.TestCase):
    def test_both_languages_are_complete_and_pure(self):
        names = [ms.label((i, k), lang) for lang in ("zh", "en") for i, t in enumerate(LABELS["themes"]) for k in ("", *t["kinds"])]
        self.assertEqual(len(names), len({n.casefold() for n in names}))
        self.assertFalse([n for n in names if re.search(r'[<>:"/\\|?*]|[ .]$', n)])
        self.assertEqual(sorted(ms.CATEGORIES), sorted(c for t in LABELS["themes"] for c in t["from"]))
        def walk(zh, en, where):
            self.assertEqual(type(zh), type(en), where)
            if isinstance(zh, dict): self.assertEqual(zh.keys(), en.keys(), where)
            if isinstance(zh, str): self.assertEqual((sorted(re.findall(r"\{\d*\}", zh)), None), (sorted(re.findall(r"\{\d*\}", en)), CJK.search(en)), where)
            else: [walk(zh[k], en[k], f"{where}.{k}") for k in (zh if isinstance(zh, dict) else range(len(zh)))]
        for key, en in MESSAGES["en"].items(): walk(MESSAGES[key], en, key)
        walk(MESSAGES["page"]["zh"], MESSAGES["page"]["en"], "page")
    def test_the_first_installation_speaks_the_chosen_language(self):
        import modops_bootstrap as boot, modops_hardware as hw, modops_shared, test_w20_boot as pcs
        self.assertIsNone(CJK.search((ROOT / "tools/modops_bootstrap.py").read_text(encoding="utf-8")))  # every text has one place, config/ready-messages.json
        used = {m for n in ("bootstrap", "hardware") for m in re.findall(r'say\("(\w+)", "(\w+)"', (ROOT / f"tools/modops_{n}.py").read_text(encoding="utf-8"))}
        self.assertEqual([], [m for m in sorted(used) if not any(k == m[1] or m[1].endswith("_") and k.startswith(m[1]) for k in MESSAGES[m[0]])])
        cases = [pcs.pc(on_battery=True), pcs.pc(ram=16), pcs.pc(ram=6), pcs.pc(arm64=True), pcs.pc(build=17000), pcs.pc(drives=(("C:", 20, False),))]
        for lang, want in (("en", False), ("zh", True)):
            with mock.patch.dict("os.environ", MODOPS_LANG=lang):
                said = [p.get("refuse") or p["text"] for p in map(pcs.plan, cases)] + [boot.offline_reason(PermissionError()), modops_shared.say("steps", "driver")]
            self.assertEqual([want] * len(said), [bool(CJK.search(t)) for t in said], said)
    def test_page_report_and_gate_follow_the_switch(self):
        rows = [{"name": "Alpha", "kind": "nexus", "modid": 5, "fileid": 6, "purpose_zh": "加入新的狼群", "why": "Adds wolf packs", "needed_by": ["Beta"]}]
        extra = [{"name": "Gamma", "modid": 7, "fileid": 8, "kind": k, "purpose": "換成 4K 檔", "replaces": "Old", "size_bytes": 5 << 20} for k in ("repick", "renewal", "expansion")]
        plan = page.owner_click_plan(required=rows, optional_4k=extra, compat_candidates=[{"status": "NEEDS_FILE", "nexus_modid": 9, "trigger_plugin": "X.esp"}], needs_fomod_pin=[{"modid": 3, "fileid": 4, "name": "Pin"}])
        zh, en = page.render_owner_download_html(plan), page.render_owner_download_html(plan, "en")
        self.assertTrue("用途：加入新的狼群；〈Beta〉需要它" in zh and "Adds wolf packs" in en)
        self.assertIsNone(CJK.search(re.sub("(?s)<style>.*?</style>", "", en)))
        done = [modops_done._row("loot", "LOOT PASS", modops_done.NOT_DONE, "x.json", "未完成")]
        self.assertIsNone(CJK.search(modops_done._summary_en(done, modops_done.NOT_DONE, {})))
class LabelTests(FakeMO2, unittest.TestCase):
    def write(self, lang, rows):
        self.ctx.lang = lang
        with contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, rows)
        state = {p.relative_to(self.mo2).as_posix(): p.read_bytes() for pat in ("mods/*/meta.ini", "categories.dat", "ModOrganizer.ini", "profiles/*/*list.txt") for p in self.mo2.glob(pat)}
        return state, "\n".join(b.decode("utf-8") for b in state.values())
    def test_switching_back_and_forth_loses_nothing(self):
        rows = [{**self.entry(n, priority=i), "modid": i + 1, "subtype": s, "purpose_zh": f"第 {i} 個模組", "why": f'Mod "{i}"'} for i, (n, s) in enumerate((("Wolves", "creatures"), ("Mine", "hud"), ("Sky", "sky")))]
        for r in rows: put(self.mo2 / "mods" / r["name"] / "a.txt", r["name"].encode())
        put(self.mo2 / "ModOrganizer.ini", b"[General]\nselected_profile=P\n\n[Settings]\nstyle=x\nlanguage=de\n")
        put(self.mo2 / "categories.dat", "7|我的分類|0\n".encode())
        put(self.mo2 / "mods/Mine/meta.ini", '[General]\r\ncategory="7,"\r\ncomments=\\x81ea\\x5df1\\x5beb\\x7684\r\nmodid=2\r\n'.encode())
        put(self.mo2 / "mods/Sky/meta.ini", b"[General]\ncomments=installed by tools/modops.py\n")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        zh, text = self.write("zh", rows)
        for want in ('comments="第 0 個模組"', 'comments="第 2 個模組"', "language=zh_TW", "|生物與動物|106", "六、人物與生物_separator", 'category="10202,102,7,"', "\\x81ea\\x5df1"): self.assertIn(want, text)
        self.assertEqual(zh, self.write("zh", rows)[0])  # nothing is written twice
        en, text = self.write("en", rows)
        self.assertTrue("language=en_US" in text and 'Mod \\"0\\"' in text and "06 People and creatures_separator" in text)
        self.assertIsNone(CJK.search(text.replace("7|我的分類|0", "")))
        self.assertEqual({k: v for k, v in zh.items() if "_separator" not in k}, {k: v for k, v in self.write("zh", rows)[0].items() if "_separator" not in k})
    def test_a_note_does_not_make_our_own_mods_foreign(self):
        import modops_vfs_engine as vfs
        folder = self.mo2 / "mods" / vfs.FONT_MOD
        outputs = {rel: modops.sha256(put(folder / rel, b"x")) for rel in vfs._WANTED.values()}
        modops.write_json(folder / vfs.FONT_RECEIPT, {"schema": vfs.FONT_SCHEMA, "mod": vfs.FONT_MOD, "outputs": outputs})
        put(folder / "meta.ini", b"[General]\n")
        self.assertTrue(vfs.owned_fonts(folder))
        put(folder / "Interface/other.swf", b"x")
        self.assertFalse(vfs.owned_fonts(folder))
    def test_a_new_mod_gets_its_sentence_by_itself(self):
        self.catalog([{**self.entry(n), "why": "Adds wolves"} for n in ("Good", "Long", "Ad", "Silent")])
        reply = [{"i": 0, "zh": "野外新增狼群", "c": "creatures"}, {"i": 1, "zh": "長" * 31}, {"i": 2, "zh": "完美的狼群模組"}, {"i": 9, "zh": "沒有這一個模組"}]
        ask = mock.Mock(return_value={"ok": True, "answer": {"items": reply}})
        self.assertEqual(1, ms.write_purposes(self.ctx, ask))
        self.assertEqual([("野外新增狼群", "creatures")] + [(None, None)] * 3, [(e.get("purpose_zh"), e.get("subtype")) for e in modops.load_json(self.ctx.catalogue)["entries"]])
        self.assertEqual(0, ms.write_purposes(self.ctx, mock.Mock(return_value={"ok": False, "answer": None})))
        self.ctx.lang = "en"
        self.assertEqual((0, 1), (ms.write_purposes(self.ctx, ask), ask.call_count))  # English: no model call
