"""Audit S2T conversion and Taiwan validation through temporary MO2 fixtures only."""
import struct, sys, unittest
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "tools", REPO / "tests"):
    if str(p) not in sys.path: sys.path.insert(0, str(p))
from fixture import FakeMO2  # noqa: E402
import modops_model_translate as model_translate, modops_s2twp as s2twp, modops_translate as translate  # noqa: E402

S2T_CASES = (
    ("s2t-001", "头发", "頭髮"), ("s2t-002", "发生", "發生"), ("s2t-003", "干净", "乾淨"), ("s2t-004", "干部", "幹部"), ("s2t-005", "干涉", "干涉"), ("s2t-006", "若干", "若干"),
    ("s2t-007", "后面", "後面"), ("s2t-008", "皇后", "皇后"), ("s2t-009", "里面", "裡面"), ("s2t-010", "公里", "公里"), ("s2t-011", "面条", "麵條"), ("s2t-012", "面对", "面對"),
    ("s2t-013", "复杂", "複雜"), ("s2t-014", "重复", "重複"), ("s2t-015", "答复", "答覆"), ("s2t-016", "历史", "歷史"), ("s2t-017", "日历", "日曆"), ("s2t-018", "只有", "只有"),
    ("s2t-019", "一只", "一隻"), ("s2t-020", "钟表", "鐘錶"), ("s2t-021", "钟情", "鍾情"), ("s2t-022", "松树", "松樹"), ("s2t-023", "放松", "放鬆"), ("s2t-024", "范围", "範圍"),
    ("s2t-025", "姓范", "姓范"), ("s2t-026", "制度", "制度"), ("s2t-027", "制造", "製造"), ("s2t-028", "准备", "準備"), ("s2t-029", "批准", "批准"), ("s2t-030", "冲突", "衝突"),
    ("s2t-031", "冲茶", "沖茶"), ("s2t-032", "战斗", "戰鬥"), ("s2t-033", "斗量", "斗量"), ("s2t-034", "山谷", "山谷"), ("s2t-035", "谷物", "穀物"), ("s2t-036", "余下", "餘下"),
    ("s2t-037", "姓余", "姓余"), ("s2t-038", "云彩", "雲彩"), ("s2t-039", "人云亦云", "人云亦云"), ("s2t-040", "尽管", "儘管"), ("s2t-041", "尽力", "盡力"), ("s2t-042", "汇合", "匯合"),
    ("s2t-043", "词汇", "詞彙"), ("s2t-044", "卷轴", "卷軸"), ("s2t-045", "试卷", "試卷"), ("s2t-046", "台湾", "臺灣"), ("s2t-047", "台风", "颱風"), ("s2t-048", "舞台", "舞臺"),
    ("s2t-049", "系统", "系統"), ("s2t-050", "关系", "關係"), ("s2t-051", "系鞋带", "繫鞋帶"), ("s2t-052", "签名", "簽名"), ("s2t-053", "竹签", "竹籤"), ("s2t-054", "脏乱", "髒亂"),
    ("s2t-055", "心脏", "心臟"), ("s2t-056", "游戏", "遊戲"), ("s2t-057", "游泳", "游泳"), ("s2t-058", "采集", "採集"), ("s2t-059", "神采", "神采"), ("s2t-060", "获得", "獲得"),
    ("s2t-061", "收获", "收穫"), ("s2t-062", "了解", "瞭解"), ("s2t-063", "了结", "了結"), ("s2t-064", "秋天", "秋天"), ("s2t-065", "秋千", "鞦韆"), ("s2t-066", "恶心", "噁心"),
    ("s2t-067", "厌恶", "厭惡"), ("s2t-068", "药剂", "藥劑"), ("s2t-069", "药方", "藥方"), ("s2t-070", "龙裔", "龍裔"), ("s2t-071", "吸血鬼", "吸血鬼"), ("s2t-072", "附魔", "附魔"),
    ("s2t-073", "炼金", "鍊金"), ("s2t-074", "锻造", "鍛造"), ("s2t-075", "法术书", "法術書"), ("s2t-076", "召唤", "召喚"), ("s2t-077", "叫喊", "叫喊"), ("s2t-078", "发型", "髮型"))
TAIWAN_CASES = (
    ("tw-001", "信息", "資訊"), ("tw-002", "设置", "設定"), ("tw-003", "默认", "預設"), ("tw-004", "加载", "載入"), ("tw-005", "存档", "存檔"), ("tw-006", "菜单", "選單"),
    ("tw-007", "鼠标", "滑鼠"), ("tw-008", "屏幕", "螢幕"), ("tw-009", "质量", "質量"), ("tw-010", "支持", "支援"), ("tw-011", "文件", "檔案"), ("tw-012", "程序", "程式"),
    ("tw-013", "网络", "網路"), ("tw-014", "硬件", "硬體"), ("tw-015", "界面", "介面"), ("tw-016", "数据", "資料"), ("tw-017", "内存", "記憶體"), ("tw-018", "分辨率", "解析度"),
    ("tw-019", "兼容", "相容"), ("tw-020", "视频", "影片"), ("tw-021", "默认值", "預設值"), ("tw-022", "快捷键", "快捷鍵"))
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

if __name__ == "__main__":
    unittest.main()
