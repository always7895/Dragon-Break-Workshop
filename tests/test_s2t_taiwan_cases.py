"""Audit S2T conversion and Taiwan validation through temporary MO2 fixtures only."""
from pathlib import Path
import struct
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
TESTS = REPO / "tests"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from fixture import FakeMO2  # noqa: E402
import modops_model_translate as model_translate  # noqa: E402
import modops_s2twp as s2twp  # noqa: E402
import modops_translate as translate  # noqa: E402


# Each source/expected pair is contextual so the Traditional form of
# one-to-many characters can be reviewed without relying on character-only
# conversion.
S2T_CASES = (
    ("s2t-001", "头发", "頭髮"),
    ("s2t-002", "发生", "發生"),
    ("s2t-003", "干净", "乾淨"),
    ("s2t-004", "干部", "幹部"),
    ("s2t-005", "干涉", "干涉"),
    ("s2t-006", "若干", "若干"),
    ("s2t-007", "后面", "後面"),
    ("s2t-008", "皇后", "皇后"),
    ("s2t-009", "里面", "裡面"),
    ("s2t-010", "公里", "公里"),
    ("s2t-011", "面条", "麵條"),
    ("s2t-012", "面对", "面對"),
    ("s2t-013", "复杂", "複雜"),
    ("s2t-014", "重复", "重複"),
    ("s2t-015", "答复", "答覆"),
    ("s2t-016", "历史", "歷史"),
    ("s2t-017", "日历", "日曆"),
    ("s2t-018", "只有", "只有"),
    ("s2t-019", "一只", "一隻"),
    ("s2t-020", "钟表", "鐘錶"),
    ("s2t-021", "钟情", "鍾情"),
    ("s2t-022", "松树", "松樹"),
    ("s2t-023", "放松", "放鬆"),
    ("s2t-024", "范围", "範圍"),
    ("s2t-025", "姓范", "姓范"),
    ("s2t-026", "制度", "制度"),
    ("s2t-027", "制造", "製造"),
    ("s2t-028", "准备", "準備"),
    ("s2t-029", "批准", "批准"),
    ("s2t-030", "冲突", "衝突"),
    ("s2t-031", "冲茶", "沖茶"),
    ("s2t-032", "战斗", "戰鬥"),
    ("s2t-033", "斗量", "斗量"),
    ("s2t-034", "山谷", "山谷"),
    ("s2t-035", "谷物", "穀物"),
    ("s2t-036", "余下", "餘下"),
    ("s2t-037", "姓余", "姓余"),
    ("s2t-038", "云彩", "雲彩"),
    ("s2t-039", "人云亦云", "人云亦云"),
    ("s2t-040", "尽管", "儘管"),
    ("s2t-041", "尽力", "盡力"),
    ("s2t-042", "汇合", "匯合"),
    ("s2t-043", "词汇", "詞彙"),
    ("s2t-044", "卷轴", "卷軸"),
    ("s2t-045", "试卷", "試卷"),
    ("s2t-046", "台湾", "臺灣"),
    ("s2t-047", "台风", "颱風"),
    ("s2t-048", "舞台", "舞臺"),
    ("s2t-049", "系统", "系統"),
    ("s2t-050", "关系", "關係"),
    ("s2t-051", "系鞋带", "繫鞋帶"),
    ("s2t-052", "签名", "簽名"),
    ("s2t-053", "竹签", "竹籤"),
    ("s2t-054", "脏乱", "髒亂"),
    ("s2t-055", "心脏", "心臟"),
    ("s2t-056", "游戏", "遊戲"),
    ("s2t-057", "游泳", "游泳"),
    ("s2t-058", "采集", "採集"),
    ("s2t-059", "神采", "神采"),
    ("s2t-060", "获得", "獲得"),
    ("s2t-061", "收获", "收穫"),
    ("s2t-062", "了解", "瞭解"),
    ("s2t-063", "了结", "了結"),
    ("s2t-064", "秋天", "秋天"),
    ("s2t-065", "秋千", "鞦韆"),
    ("s2t-066", "恶心", "噁心"),
    ("s2t-067", "厌恶", "厭惡"),
    ("s2t-068", "药剂", "藥劑"),
    ("s2t-069", "药方", "藥方"),
    ("s2t-070", "龙裔", "龍裔"),
    ("s2t-071", "吸血鬼", "吸血鬼"),
    ("s2t-072", "附魔", "附魔"),
    ("s2t-073", "炼金", "鍊金"),
    ("s2t-074", "锻造", "鍛造"),
    ("s2t-075", "法术书", "法術書"),
    ("s2t-076", "召唤", "召喚"),
    ("s2t-077", "叫喊", "叫喊"),
    ("s2t-078", "发型", "髮型"),
)

TAIWAN_CASES = (
    ("tw-001", "信息", "資訊"),
    ("tw-002", "设置", "設定"),
    ("tw-003", "默认", "預設"),
    ("tw-004", "加载", "載入"),
    ("tw-005", "存档", "存檔"),
    ("tw-006", "菜单", "選單"),
    ("tw-007", "鼠标", "滑鼠"),
    ("tw-008", "屏幕", "螢幕"),
    ("tw-009", "质量", "質量"),
    ("tw-010", "支持", "支援"),
    ("tw-011", "文件", "檔案"),
    ("tw-012", "程序", "程式"),
    ("tw-013", "网络", "網路"),
    ("tw-014", "硬件", "硬體"),
    ("tw-015", "界面", "介面"),
    ("tw-016", "数据", "資料"),
    ("tw-017", "内存", "記憶體"),
    ("tw-018", "分辨率", "解析度"),
    ("tw-019", "兼容", "相容"),
    ("tw-020", "视频", "影片"),
    ("tw-021", "默认值", "預設值"),
    ("tw-022", "快捷键", "快捷鍵"),
)

# Short UI/MCM and lore entries are read from the shipped hand dictionary.
HAND_ENGLISH_CASES = (
    ("en-001", "Close Menu", "關閉選單"),
    ("en-002", "Blur Menu", "模糊選單"),
    ("en-003", "Blur menu background", "模糊選單背景"),
    ("en-004", "Alchemy Mastery", "鍊金術精通"),
    ("en-005", "Advanced Smithing", "進階鍛造"),
    ("en-006", "Basic Smithing", "基礎鍛造"),
    ("en-007", "Enchanting Mastery", "附魔精通"),
    ("en-008", "Vampire Lord", "吸血鬼領主"),
    ("en-009", "Scroll of Banish Daedra", "驅逐魔神卷軸"),  # owner term 2026-11-26: Daedra is 魔神
)

# Confirmed against the existing official glossary cache; these values are
# supplied to check_answer as authoritative exact terms, with no cache write.
OFFICIAL_TERM_CASES = (
    ("official-001", "Dragonborn", "龍裔"),
    ("official-002", "Vampire", "吸血鬼"),
    ("official-003", "Enchanting", "附魔"),
    ("official-004", "Alchemy", "鍊金術"),
    ("official-005", "Smithing", "鐵匠"),
    ("official-006", "Scroll", "卷軸"),
    ("official-007", "Default", "預設"),
    ("official-008", "Save", "儲存"),
    ("official-009", "Magic", "魔法"),
)

NEGATIVE_CASES = (
    ("simplified-only residue", "头发", "头髮",
     "value is not Traditional Chinese"),
    ("wrong hair variant", "头发", "頭發",
     "ambiguous Simplified conversion differs:"),
    ("wrong hair-style variant", "发型", "發型",
     "s2twp one-to-many differs:"),
    ("Mainland wording", "Software settings", "軟體設置",
     "mainland vocabulary:"),
)


def _production_cases():
    cases = list(S2T_CASES + TAIWAN_CASES + HAND_ENGLISH_CASES +
                 OFFICIAL_TERM_CASES)
    for index, (name, source, _invalid, _prefix) in enumerate(NEGATIVE_CASES):
        expected = "軟體設定" if name == "Mainland wording" else s2twp.convert(source)
        cases.append((f"negative-source-{index + 1}", source, expected))
    return tuple(cases)


def _interface_fixture(cases):
    lines = []
    for index, (_case_id, source, _expected) in enumerate(cases):
        lines.append(f"$audit{index:03}\t{source}\r\n")
    return b"\xff\xfe" + "".join(lines).encode("utf-16-le")


def _plugin_fixture(records):
    header = b"HEDR" + struct.pack("<HfII", 12, 1.7, 0, 0x800)
    tes4 = (b"TES4" + struct.pack("<IIIIHH", len(header), 0, 0, 0, 44, 0) +
            header)
    encoded_records = []
    for index, fields in enumerate(records):
        body = bytearray()
        for name, text in fields.items():
            payload = text.encode("utf-8") + b"\0"
            body.extend(name.encode("ascii"))
            body.extend(struct.pack("<H", len(payload)))
            body.extend(payload)
        encoded_records.append(
            b"WEAP" + struct.pack("<IIIIHH", len(body), 0, 0x800 + index,
                                   0, 44, 0) + body)
    content = b"".join(encoded_records)
    group = (b"GRUP" + struct.pack("<I", 24 + len(content)) + b"WEAP" +
             struct.pack("<IHHHH", 0, 0, 0, 0, 0) + content)
    return tes4 + group


def _validator_reason(source, output, taiwan, ambiguous, *, exact=None):
    return model_translate.check_answer(
        {"en": source, "terms": []}, output, taiwan=taiwan,
        ambiguous=ambiguous, exact=exact)


class S2TTaiwanCaseAudit(FakeMO2, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hand = translate.load_dictionary(REPO / "config" / "cht-dictionary.json")
        cls.taiwan = model_translate._taiwan_terms()
        cls.ambiguous = model_translate._ambiguous_examples()

    def _mod(self, name, files):
        for relative, data in files.items():
            path = self.mo2 / "mods" / name / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def _profile(self, mods, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + mod + "\n" for mod in mods), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "".join("*" + plugin + "\n" for plugin in plugins),
            encoding="utf-8")

    def test_122_audit_sources_through_profile_scan_and_production_fill(self):
        cases = _production_cases()
        self.assertEqual(122, len(cases))
        self.assertGreaterEqual(len(S2T_CASES) + len(TAIWAN_CASES), 60)
        # Only sources the scan treats as untranslated (EN, or a Simplified-only character)
        # go through the fill; Traditional-script wording is left alone (see the loop below).
        cases = [case for case in cases
                 if translate.classify_source(case[1]) in ("EN", "CHS")]
        self.assertGreaterEqual(len(cases), 80)
        dictionary = dict(self.hand)
        dictionary.update({source: expected for _, source, expected in
                           OFFICIAL_TERM_CASES})
        dictionary["Software settings"] = "軟體設定"
        self._mod("S2T Audit", {
            "S2T Audit.esp": _plugin_fixture(
                [{"FULL": source} for _, source, _ in cases]),
            "Interface/Translations/audit_english.txt":
                _interface_fixture(cases)})
        self._profile(["S2T Audit"], ["S2T Audit.esp"])
        scan = translate.scan_profile(self.ctx)

        for source, expected in (("信息", "資訊"), ("屏幕", "螢幕"),
                                 ("硬件", "硬體")):
            # Traditional-script wording is not CHS (only Simplified-only characters are).
            self.assertEqual("CHT", translate.classify_source(source))
            self.assertIn(expected, {target for _, _, target in TAIWAN_CASES})
            self.assertEqual(0, sum(gap["text"] == source for gap in scan.gaps))
        expected_gap_rows = sum(
            translate.classify_source(source) in ("EN", "CHS")
            for _, source, _ in cases)
        self.assertEqual(expected_gap_rows * 2, len(scan.gaps))

        result = translate.build_cht_fill(
            self.ctx, dictionary, self.base / "out" / translate.FILL_NAME,
            scan=scan)
        after = translate.scan_profile(
            self.ctx,
            extra=[(Path(item["path"]).name, item["path"])
                   for item in result["files"]],
            extra_resources=[(item["relative"], item["path"])
                             for item in result["resource_files"]],
            validated_targets=result["validated_targets"])
        self.assertEqual(0, after.report["overall"]["CHS"])
        expected_changed = 2 * sum(source != expected
                                  for _, source, expected in cases)
        self.assertEqual(expected_changed, result["strings"])

        resource = next(row for row in result["resource_files"]
                        if row["surface"] == "translation_txt")
        actual_resource = translate.parse_translation_txt(
            Path(resource["path"]))
        expected_resource = {
            f"$audit{index:03}".casefold(): expected
            for index, (_case_id, _source, expected) in enumerate(cases)}
        self.assertEqual(expected_resource, actual_resource)

        actual_plugin = {0x800 + index: source
                         for index, (_case_id, source, _expected) in
                         enumerate(cases)}
        for item in result["files"]:
            for (_origin, object_id, _record, subrecord, _n,
                 payload) in translate.read_plugin_text(
                     Path(item["path"]))["texts"]:
                if subrecord == "FULL":
                    actual_plugin[object_id] = translate.decode_text(payload)
        expected_plugin = {0x800 + index: expected
                           for index, (_case_id, _source, expected) in
                           enumerate(cases)}
        self.assertEqual(expected_plugin, actual_plugin)

        failures = []
        official = {case_id: expected for case_id, _source, expected
                    in OFFICIAL_TERM_CASES}
        for index, (case_id, source, expected) in enumerate(cases):
            actual = actual_resource[f"$audit{index:03}".casefold()]
            exact = official.get(case_id)
            reason = _validator_reason(source, actual, self.taiwan,
                                       self.ambiguous, exact=exact)
            if actual != expected or reason is not None:
                failures.append(
                    f"{case_id}: expected={expected!r}, actual={actual!r}, "
                    f"validator={reason!r}")
        self.assertEqual([], failures, "S2T/Taiwan audit failures:\n" + "\n".join(failures))

    def test_rebuild_keeps_s2t_mapping_for_original_refill_source(self):
        source_mod, source_plugin = "Audit Source", "Audit Source.esp"
        full, desc = "头发", "Untranslated description"
        self._mod(source_mod, {source_plugin: _plugin_fixture(
            [{"FULL": full, "DESC": desc}])})
        self._profile([source_mod], [source_plugin])

        first_scan = translate.scan_profile(self.ctx)
        first = translate.build_cht_fill(
            self.ctx, {}, self.base / "first" / translate.FILL_NAME,
            scan=first_scan)
        self.assertEqual(1, first["strings"])
        self.assertEqual({"FULL": "頭髮", "DESC": desc}, {
            subrecord: translate.decode_text(payload)
            for (_origin, _object_id, _record, subrecord, _n, payload)
            in translate.read_plugin_text(
                Path(first["files"][0]["path"]))["texts"]})

        first_path = Path(first["files"][0]["path"])
        self._mod(translate.FILL_MOD,
                  {first_path.name: first_path.read_bytes()})
        self._profile([translate.FILL_MOD, source_mod],
                      [source_plugin, first_path.name])
        second_scan = translate.scan_profile(self.ctx)
        self.assertEqual([desc], [gap["text"] for gap in second_scan.gaps])
        self.assertIn(full, {gap["text"] for gap in second_scan.refill_gaps})

        second = translate.build_cht_fill(
            self.ctx, {desc: "說明"}, self.base / "second" / translate.FILL_NAME,
            scan=second_scan)
        self.assertEqual(2, second["strings"])
        second_path = Path(second["files"][0]["path"])
        actual = {
            subrecord: translate.decode_text(payload)
            for (_origin, _object_id, _record, subrecord, _n, payload)
            in translate.read_plugin_text(second_path)["texts"]}
        self.assertEqual({"FULL": "頭髮", "DESC": "說明"}, actual)
        rebuilt_scan = translate.scan_profile(
            self.ctx, extra=[(second_path.name, second_path)])
        self.assertEqual([], rebuilt_scan.gaps)

    def test_official_terms_are_accepted_as_exact_authority(self):
        failures = []
        print("\ncase | source | official CHT | validator | status")
        for case_id, source, expected in OFFICIAL_TERM_CASES:
            reason = _validator_reason(source, expected, self.taiwan,
                                       self.ambiguous, exact=expected)
            status = "PASS" if reason is None else "FAIL"
            print(f"{case_id} | {source} | {expected} | {reason or 'PASS'} | {status}")
            if reason is not None:
                failures.append(f"{case_id}: validator; {reason}")
        self.assertEqual([], failures, "Official-term validator failures:\n" + "\n".join(failures))

    def test_validator_rejects_simplified_residue_wrong_variant_and_mainland_wording(self):
        probes = NEGATIVE_CASES
        failures = []
        print("\nnegative | source | output | validator | status")
        for name, source, output, expected_prefix in probes:
            reason = _validator_reason(source, output, self.taiwan,
                                       self.ambiguous)
            status = "PASS" if isinstance(reason, str) and reason.startswith(expected_prefix) else "FAIL"
            print(f"{name} | {source} | {output} | {reason or 'ACCEPTED'} | {status}")
            if status != "PASS":
                failures.append(f"{name}: expected {expected_prefix!r}, got {reason!r}")
        self.assertEqual([], failures, "Validator-negative failures:\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
