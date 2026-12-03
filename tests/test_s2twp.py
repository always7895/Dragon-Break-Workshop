"""Offline tests for the pinned Simplified-to-Taiwan conversion baseline."""
import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import modops_model_translate as model_translate  # noqa: E402
import modops_s2twp as s2twp  # noqa: E402
import modops_translate as translate  # noqa: E402


class S2TwpTests(unittest.TestCase):
    def test_vendored_assets_and_conversions(self):
        root = REPO / "config" / "opencc"
        lock = json.loads((root / "opencc-s2twp-lock.json").read_text(encoding="utf-8"))
        self.assertEqual(("ver.1.2.0", "907bfcbbd3aae86ff04bc8eaca67c8af03108ddf"), (lock["tag"], lock["commit"]))
        for entry in lock["files"]:
            self.assertEqual(entry["sha256"], hashlib.sha256((root / entry["path"]).read_bytes()).hexdigest(), entry["path"])

        cases = (
            ("头发", "頭髮"), ("发生", "發生"), ("干部", "幹部"), ("干净", "乾淨"), ("干涉", "干涉"),
            ("后面", "後面"), ("皇后", "皇后"), ("里面", "裡面"), ("姓范", "姓范"), ("姓余", "姓余"),
            ("台湾", "臺灣"), ("舞台", "舞臺"), ("信息", "資訊"), ("质量", "質量"), ("快捷键", "快捷鍵"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(expected, s2twp.convert(source))

        simp = s2twp.simplified_only_characters()
        self.assertTrue({"发", "头"}.issubset(simp) and "干" not in simp)
        self.assertIn("发", translate.SIMPLIFIED_ONLY)
        self.assertNotIn("雇", translate.SIMPLIFIED_ONLY)
        self.assertIn(("发型", "髮型"), s2twp.one_to_many_expectations("发型"))
        self.assertIn("发", s2twp.one_to_many_characters())
        self.assertEqual(("CHS", "CHT", "CHT"),
                         (translate.classify_source("干部门"), translate.classify("干涉"), translate.classify("一群")))
        self.assertTrue(s2twp.has_simplified_phrase_difference("后面"))

    def test_classification_prompt_and_resources(self):
        for source in ("信息", "屏幕", "硬件", "我支持你。", "黑檀岩長劍", "竹筐後背包：鮮花", "遠征", "薩里克", "那卷軸", "家具"):
            with self.subTest(cht=source):
                self.assertEqual("CHT", translate.classify_source(source))
        for source in ("发型", "黑檀岩长剑", "干部门"):
            with self.subTest(chs=source):
                self.assertEqual("CHS", translate.classify_source(source))
        trad = "我發現，如果人們以為你是個神秘法師，那他們就會對你睜一隻眼閉一隻眼。"
        self.assertTrue(s2twp.has_simplified_phrase_difference(trad))
        self.assertEqual((trad, "CHT", None),
                         (s2twp.convert(trad), translate.classify_source(trad), translate._translation_for(trad, {})))
        self.assertEqual("頭髮", translate._translation_for("头发", {}))
        self.assertEqual("手工譯名", translate._translation_for("头发", {"头发": "手工譯名"}))
        self.assertIsNone(translate._translation_for("Plain English", {}))
        self.assertEqual("<色彩=红>頭髮 {0}", translate._s2twp_output("<色彩=红>头发 {0}"))
        prompt = json.loads(model_translate._batch_prompt([{"en": "发型", "class": "CHS", "where": "audit"}]))
        self.assertEqual("髮型", prompt["items"][0]["s2twp_baseline"])
        self.assertIn("Preserve any s2twp_baseline exactly", prompt["task"])
        body = "头发\0".encode("utf-8")
        _, changed = translate.fill_strings(struct.pack("<II", 1, len(body)) + struct.pack("<II", 0x100, 0) + body,
                                            "strings", {"unrelated": "詞"})
        self.assertEqual({0x100: "頭髮"}, changed)
        filled_mcm, changed_mcm = translate.fill_mcm_config(
            json.dumps({"text": "头发"}, ensure_ascii=False).encode("utf-8"), {"unrelated": "詞"})
        self.assertEqual(({"头发": "頭髮"}, "頭髮"), (changed_mcm, json.loads(filled_mcm)["text"]))

        txt = lambda v: b"\xff\xfe" + f"$Phrase\t{v}\r\n".encode("utf-16-le")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src, prev = root / "source_english.txt", root / "previous_english.txt"
            src.write_bytes(txt("信息"))
            prev.write_bytes(txt("資訊"))
            rel = "interface/translations/source_english.txt"
            sc = SimpleNamespace(parsed=[], winners={rel: (translate.FILL_MOD, prev)},
                                 providers={rel: [("Source CHT", src), (translate.FILL_MOD, prev)]})
            prepared = translate._resource_fills(sc, {"Unrelated": "詞"})
        self.assertEqual((1, {"$phrase": "資訊"}, "$Phrase\t資訊\r\n"),
                         (len(prepared), prepared[0][3], prepared[0][2][2:].decode("utf-16-le")))
        self.assertEqual("", s2twp.convert(""))
        with self.assertRaises(TypeError):
            s2twp.convert(None)
        self.assertIs(s2twp._tables(), s2twp._tables())


if __name__ == "__main__":
    unittest.main()
