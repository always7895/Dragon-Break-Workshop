"""Audit S2T conversion and Taiwan validation through temporary MO2 fixtures only."""
import json, struct, sys, unittest
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "tools", REPO / "tests"):
    if str(p) not in sys.path: sys.path.insert(0, str(p))
from fixture import FakeMO2  # noqa: E402
import modops_model_translate as model_translate, modops_s2twp as s2twp, modops_translate as translate  # noqa: E402

S2T_CASES, TAIWAN_CASES = (tuple(map(tuple, rows)) for rows in json.loads((REPO / "tests" / "fixtures" / "s2t_taiwan_cases.json").read_text(encoding="utf-8")).values())
HAND_ENGLISH_CASES = (
    ("en-001", "Close Menu", "關閉選單"), ("en-002", "Blur Menu", "模糊選單"), ("en-003", "Blur menu background", "模糊選單背景"), ("en-004", "Alchemy Mastery", "鍊金術精通"),
    ("en-005", "Advanced Smithing", "進階鍛造"), ("en-006", "Basic Smithing", "基礎鍛造"), ("en-007", "Enchanting Mastery", "附魔精通"), ("en-008", "Vampire Lord", "吸血鬼領主"),
    ("en-009", "Scroll of Banish Daedra", "驅逐魔神卷軸"))
OFFICIAL_TERM_CASES = (
    ("official-001", "Dragonborn", "龍裔"), ("official-002", "Vampire", "吸血鬼"), ("official-003", "Enchanting", "附魔"), ("official-004", "Alchemy", "鍊金術"),
    ("official-005", "Smithing", "鐵匠"), ("official-006", "Scroll", "卷軸"), ("official-007", "Default", "預設"), ("official-008", "Save", "儲存"), ("official-009", "Magic", "魔法"))
NEGATIVE_CASES = (
    ("simplified-only residue", "头发", "头髮", "value is not Traditional Chinese"), ("wrong hair variant", "头发", "頭發", "ambiguous Simplified conversion differs:"),
    ("wrong hair-style variant", "发型", "發型", "s2twp one-to-many differs:"), ("Mainland wording", "Software settings", "軟體設置", "mainland vocabulary:"))

def _production_cases():
    return S2T_CASES + TAIWAN_CASES + HAND_ENGLISH_CASES + OFFICIAL_TERM_CASES + tuple(
        (f"negative-source-{i + 1}", src, "軟體設定" if name == "Mainland wording" else s2twp.convert(src)) for i, (name, src, _, _) in enumerate(NEGATIVE_CASES))

def _plugin_fixture(records):
    hdr = b"HEDR" + struct.pack("<HfII", 12, 1.7, 0, 0x800)
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(hdr), 0, 0, 0, 44, 0) + hdr
    recs = [b"WEAP" + struct.pack("<IIIIHH", len(b := b"".join(k.encode("ascii") + struct.pack("<H", len(p := v.encode("utf-8") + b"\0")) + p for k, v in fields.items())), 0, 0x800 + i, 0, 44, 0) + b for i, fields in enumerate(records)]
    content = b"".join(recs)
    return tes4 + b"GRUP" + struct.pack("<I", 24 + len(content)) + b"WEAP" + struct.pack("<IHHHH", 0, 0, 0, 0, 0) + content

class S2TTaiwanCaseAudit(FakeMO2, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hand = translate.load_dictionary(REPO / "config" / "cht-dictionary.json")
        cls.taiwan, cls.ambiguous = model_translate._taiwan_terms(), model_translate._ambiguous_examples()

    def _mod(self, name, files):
        for rel, data in files.items():
            p = self.mo2 / "mods" / name / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def _profile(self, mods, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("".join(f"+{m}\n" for m in mods), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{p}\n" for p in plugins), encoding="utf-8")

    def test_122_audit_sources_through_profile_scan_and_production_fill(self):
        all_cases = _production_cases()
        cases = [c for c in all_cases if translate.classify_source(c[1]) in ("EN", "CHS")]
        self.assertTrue(len(all_cases) == 122 and len(S2T_CASES) + len(TAIWAN_CASES) >= 60 and len(cases) >= 80)
        dictionary = dict(self.hand) | {s: e for _, s, e in OFFICIAL_TERM_CASES} | {"Software settings": "軟體設定"}
        self._mod("S2T Audit", {"S2T Audit.esp": _plugin_fixture([{"FULL": s} for _, s, _ in cases]),
                                "Interface/Translations/audit_english.txt": b"\xff\xfe" + "".join(f"$audit{i:03}\t{s}\r\n" for i, (_, s, _) in enumerate(cases)).encode("utf-16-le")})
        self._profile(["S2T Audit"], ["S2T Audit.esp"])
        scan = translate.scan_profile(self.ctx)
        for src, exp in (("信息", "資訊"), ("屏幕", "螢幕"), ("硬件", "硬體")):
            self.assertTrue(translate.classify_source(src) == "CHT" and exp in {t for _, _, t in TAIWAN_CASES} and sum(g["text"] == src for g in scan.gaps) == 0)
        self.assertEqual(2 * sum(translate.classify_source(s) in ("EN", "CHS") for _, s, _ in cases), len(scan.gaps))
        res = translate.build_cht_fill(self.ctx, dictionary, self.base / "out" / translate.FILL_NAME, scan=scan)
        after = translate.scan_profile(self.ctx, extra=[(Path(i["path"]).name, i["path"]) for i in res["files"]],
                                       extra_resources=[(i["relative"], i["path"]) for i in res["resource_files"]], validated_targets=res["validated_targets"])
        self.assertEqual((0, 2 * sum(s != e for _, s, e in cases)), (after.report["overall"]["CHS"], res["strings"]))
        actual_res = translate.parse_translation_txt(Path(next(r for r in res["resource_files"] if r["surface"] == "translation_txt")["path"]))
        self.assertEqual({f"$audit{i:03}".casefold(): e for i, (_, _, e) in enumerate(cases)}, actual_res)
        actual_plug = {0x800 + i: s for i, (_, s, _) in enumerate(cases)}
        for item in res["files"]:
            for _o, oid, _r, sub, _n, pay in translate.read_plugin_text(Path(item["path"]))["texts"]:
                if sub == "FULL": actual_plug[oid] = translate.decode_text(pay)
        self.assertEqual({0x800 + i: e for i, (_, _, e) in enumerate(cases)}, actual_plug)
        official = {cid: exp for cid, _, exp in OFFICIAL_TERM_CASES}
        failures = [f"{cid}: expected={e!r}, actual={actual_res[f'$audit{i:03}'.casefold()]!r}, validator={r!r}" for i, (cid, s, e) in enumerate(cases)
                    if (a := actual_res[f"$audit{i:03}".casefold()]) != e or (r := model_translate.check_answer({"en": s, "terms": []}, a, taiwan=self.taiwan, ambiguous=self.ambiguous, exact=official.get(cid))) is not None]
        self.assertEqual([], failures, "\n".join(failures))

    def test_rebuild_keeps_s2t_mapping_for_original_refill_source(self):
        full, desc = "头发", "Untranslated description"
        self._mod("Audit Source", {"Audit Source.esp": _plugin_fixture([{"FULL": full, "DESC": desc}])})
        self._profile(["Audit Source"], ["Audit Source.esp"])
        first = translate.build_cht_fill(self.ctx, {}, self.base / "first" / translate.FILL_NAME, scan=translate.scan_profile(self.ctx))
        fp = Path(first["files"][0]["path"])
        self.assertEqual((1, {"FULL": "頭髮", "DESC": desc}), (first["strings"], {s: translate.decode_text(p) for _, _, _, s, _, p in translate.read_plugin_text(fp)["texts"]}))
        self._mod(translate.FILL_MOD, {fp.name: fp.read_bytes()})
        self._profile([translate.FILL_MOD, "Audit Source"], ["Audit Source.esp", fp.name])
        sc2 = translate.scan_profile(self.ctx)
        self.assertTrue([g["text"] for g in sc2.gaps] == [desc] and full in {g["text"] for g in sc2.refill_gaps})
        sec = translate.build_cht_fill(self.ctx, {desc: "說明"}, self.base / "second" / translate.FILL_NAME, scan=sc2)
        sp = Path(sec["files"][0]["path"])
        self.assertEqual((2, {"FULL": "頭髮", "DESC": "說明"}, []),
                         (sec["strings"], {s: translate.decode_text(p) for _, _, _, s, _, p in translate.read_plugin_text(sp)["texts"]}, translate.scan_profile(self.ctx, extra=[(sp.name, sp)]).gaps))

    def test_official_terms_and_negative_validator_cases(self):
        for cid, src, exp in OFFICIAL_TERM_CASES:
            with self.subTest(case_id=cid):
                self.assertIsNone(model_translate.check_answer({"en": src, "terms": []}, exp, taiwan=self.taiwan, ambiguous=self.ambiguous, exact=exp))
        for name, src, out, pfx in NEGATIVE_CASES:
            with self.subTest(name=name):
                reason = model_translate.check_answer({"en": src, "terms": []}, out, taiwan=self.taiwan, ambiguous=self.ambiguous)
                self.assertTrue(isinstance(reason, str) and reason.startswith(pfx), (name, reason))

    def test_noodle_and_behind_misconversions_only_fix_safe_phrases(self):
        for bad, good in (("龍祭司麵具", "龍祭司面具"), ("至高皇後", "至高皇后"), ("天際的皇後", "天際的皇后"), ("國王和皇後們", "國王和皇后們"), ("孤獨王後", "孤獨王后"), ("母親王後", "母親王后"),
                          ("新的王後袍", "新的王后袍"), ("獨自麵對巨龍", "獨自面對巨龍"), ("對於麵對死亡", "對於面對死亡"), ("和麵對他", "和面對他"), ("站在我的麵前", "站在我的面前")):
            for surface in ("plugin", "translation_txt"):
                self.assertEqual((good, good), (translate.taiwan_unify(bad, surface=surface), translate.taiwan_unify(good, surface=surface)))
        for text in ("在國王後面", "國王後代", "先王後裔", "女皇後裔", "吃麵對身體好", "湯麵前", "舌頭發乾", "回頭發現"):
            for surface in ("plugin", "translation_txt"): self.assertEqual(text, translate.taiwan_unify(text, surface=surface))
        pairs = json.loads(translate.TAIWAN_UNIFY_PATH.read_text(encoding="utf-8"))["common_pairs"]
        self.assertFalse({"皇後", "王後", "麵對", "麵前", "頭發"} & set(pairs))
