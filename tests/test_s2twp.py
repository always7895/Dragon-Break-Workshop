"""Offline tests for the pinned Simplified-to-Taiwan conversion baseline."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import modops_model_translate as model_translate  # noqa: E402
import modops_s2twp as s2twp  # noqa: E402
import modops_translate as translate  # noqa: E402


class S2TwpTests(unittest.TestCase):
    def test_vendored_assets_match_pinned_hashes(self):
        root = REPO / "config" / "opencc"
        lock = json.loads((root / "opencc-s2twp-lock.json").read_text(encoding="utf-8"))
        self.assertEqual("ver.1.2.0", lock["tag"])
        self.assertEqual("907bfcbbd3aae86ff04bc8eaca67c8af03108ddf", lock["commit"])
        for entry in lock["files"]:
            path = root / entry["path"]
            self.assertEqual(entry["sha256"], hashlib.sha256(path.read_bytes()).hexdigest(),
                             entry["path"])

    def test_phrase_character_and_taiwan_conversion_order(self):
        cases = (
            ("头发", "頭髮"), ("发生", "發生"), ("干部", "幹部"),
            ("干净", "乾淨"), ("干涉", "干涉"), ("后面", "後面"),
            ("皇后", "皇后"), ("里面", "裡面"), ("姓范", "姓范"),
            ("姓余", "姓余"), ("台湾", "臺灣"), ("舞台", "舞臺"),
            ("信息", "資訊"), ("质量", "質量"), ("快捷键", "快捷鍵"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(expected, s2twp.convert(source))

    def test_derived_script_and_one_to_many_expectations(self):
        simplified_only = s2twp.simplified_only_characters()
        self.assertIn("发", simplified_only)
        self.assertIn("头", simplified_only)
        self.assertNotIn("干", simplified_only)
        self.assertIn("发", translate.SIMPLIFIED_ONLY)
        self.assertNotIn("雇", translate.SIMPLIFIED_ONLY)
        self.assertIn(("发型", "髮型"), s2twp.one_to_many_expectations("发型"))
        self.assertIn("发", s2twp.one_to_many_characters())
        self.assertEqual("CHS", translate.classify_source("干部"))
        self.assertEqual("CHT", translate.classify("干涉"))
        self.assertEqual("CHT", translate.classify("一群"))
        self.assertTrue(s2twp.has_simplified_phrase_difference("后面"))

    def test_taiwan_phrase_only_sources_are_detected_as_simplified(self):
        for source, expected in (("信息", "資訊"), ("屏幕", "螢幕"),
                                 ("硬件", "硬體")):
            with self.subTest(source=source):
                self.assertEqual("CHS", translate.classify_source(source))
                self.assertEqual("CHT", translate.classify(expected))
                self.assertTrue(s2twp.has_taiwan_phrase_difference(source))
                self.assertEqual({source: expected},
                                 translate.usable_dictionary(
                                     {source: expected})[0])

        # Taiwan phrase detection is a source rule; valid Traditional target
        # wording must be judged by the target validator.
        self.assertEqual("CHS", translate.classify_source("我支持你。"))
        self.assertEqual("CHT", translate.classify("我支持你。"))

    def test_source_detection_uses_full_conversion_not_intermediate_st_stage(self):
        traditional = (
            "我發現，如果人們以為你是個神秘法師，那他們就會對你睜一隻眼閉一隻眼。")
        self.assertTrue(s2twp.has_simplified_phrase_difference(traditional))
        self.assertEqual(traditional, s2twp.convert(traditional))
        self.assertEqual("CHT", translate.classify_source(traditional))
        self.assertIsNone(translate._translation_for(traditional, {}))

    def test_translation_and_model_prompt_use_baseline(self):
        self.assertEqual("頭髮", translate._translation_for("头发", {}))
        self.assertEqual("手工譯名", translate._translation_for("头发", {"头发": "手工譯名"}))
        self.assertIsNone(translate._translation_for("Plain English", {}))
        self.assertEqual("<色彩=红>頭髮 {0}",
                         translate._s2twp_output("<色彩=红>头发 {0}"))
        prompt = json.loads(model_translate._batch_prompt([
            {"en": "发型", "class": "CHS", "where": "audit"}]))
        self.assertEqual("髮型", prompt["items"][0]["s2twp_baseline"])
        self.assertIn("Preserve any s2twp_baseline exactly", prompt["task"])

    def test_resource_surfaces_use_baseline_without_an_exact_entry(self):
        body = "头发\0".encode("utf-8")
        raw = (struct.pack("<II", 1, len(body)) +
               struct.pack("<II", 0x100, 0) + body)
        _filled, changed = translate.fill_strings(raw, "strings", {"unrelated": "詞"})
        self.assertEqual({0x100: "頭髮"}, changed)

        raw_mcm = json.dumps({"text": "头发"}, ensure_ascii=False).encode("utf-8")
        filled_mcm, changed_mcm = translate.fill_mcm_config(
            raw_mcm, {"unrelated": "詞"})
        self.assertEqual({"头发": "頭髮"}, changed_mcm)
        self.assertEqual("頭髮", json.loads(filled_mcm)["text"])

    def test_resource_rebuild_keeps_s2twp_only_interface_values(self):
        def txt(value):
            return b"\xff\xfe" + f"$Phrase\t{value}\r\n".encode("utf-16-le")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source_english.txt"
            previous_fill = root / "previous_english.txt"
            source.write_bytes(txt("信息"))
            previous_fill.write_bytes(txt("資訊"))
            relative = "interface/translations/source_english.txt"
            sc = SimpleNamespace(
                parsed=[],
                winners={relative: (translate.FILL_MOD, previous_fill)},
                providers={relative: [("Source CHT", source),
                                      (translate.FILL_MOD, previous_fill)]},
            )

            prepared = translate._resource_fills(sc, {"Unrelated": "詞"})

        self.assertEqual(1, len(prepared))
        self.assertEqual({"$phrase": "資訊"}, prepared[0][3])
        self.assertEqual("$Phrase\t資訊\r\n",
                         prepared[0][2][2:].decode("utf-16-le"))

    def test_converter_type_empty_and_cached_tables(self):
        self.assertEqual("", s2twp.convert(""))
        with self.assertRaises(TypeError):
            s2twp.convert(None)
        self.assertIs(s2twp._tables(), s2twp._tables())


if __name__ == "__main__":
    unittest.main()
