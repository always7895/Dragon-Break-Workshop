"""Offline regression: last CHT gaps, localized inline text, and explicit skip accounting."""
import struct
import unittest
from pathlib import Path

from fixture import FakeMO2
import modops_translate as tr
from modops_conflicts import iter_subrecords
from test_smoke_translate import group, plugin_bytes, record, strings_file, sub, z


class Last305Smoke(FakeMO2, unittest.TestCase):
    def mod(self, mod, files):
        for relative, blob in files.items():
            path = self.mo2 / "mods" / mod / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)

    def profile(self, mods, plugins):
        target = self.ctx.profile_dir
        target.mkdir(parents=True, exist_ok=True)
        (target / "modlist.txt").write_text(
            "# synthetic\n" + "".join("+" + mod + "\n" for mod in reversed(mods)),
            encoding="utf-8")
        (target / "plugins.txt").write_text(
            "# synthetic\n" + "".join("*" + name + "\n" for name in plugins),
            encoding="utf-8")

    def fill(self, dictionary):
        before = tr.scan_profile(self.ctx)
        result = tr.build_cht_fill(
            self.ctx, dictionary, self.base / "scratch" / tr.FILL_NAME, scan=before)
        after = tr.scan_profile(
            self.ctx, extra=[(Path(f["path"]).name, f["path"]) for f in result["files"]],
            extra_resources=[(f["relative"], f["path"]) for f in result["resource_files"]])
        return before, result, after

    def test_localized_mgef_dnam_with_full_id_preserved_as_inline(self):
        # A localized MGEF uses an integer FULL ID and literal DNAM text.
        # Its unlocalized fill patch must inline BOTH fields to avoid leaking
        # binary string IDs into a nonlocalized record.
        raw = plugin_bytes([group("MGEF", record("MGEF", 0x800, [
            sub("EDID", z("SyntheticEffect")),
            sub("FULL", struct.pack("<I", 17)),
            sub("DNAM", z("Deals <mag> damage for <dur> seconds."))]))],
            localized=True)
        self.mod("Core CHT", {
            "Core.esp": raw,
            "Strings/Core_english.STRINGS": strings_file([(17, "Winter spell")])})
        self.profile(["Core CHT"], ["Core.esp"])
        dictionary = {
            "Deals <mag> damage for <dur> seconds.": "造成 <mag> 點傷害，持續 <dur> 秒。",
            "Winter spell": "寒冬法術"}
        before, output, after = self.fill(dictionary)
        self.assertEqual(2, len(before.gaps))
        self.assertEqual((1, 2), (output["records"], output["strings"]))
        self.assertEqual({}, output["skipped"]["by_reason"])
        fill = Path(output["files"][0]["path"])
        self.assertFalse(tr.plugin_header(fill)["localized"])
        texts = tr.read_plugin_text(fill)["texts"]
        self.assertEqual({"FULL": "寒冬法術", "DNAM": "造成 <mag> 點傷害，持續 <dur> 秒。"},
                         {subrecord: tr.decode_text(value)
                          for _, _, _, subrecord, _, value in texts})
        self.assertEqual(0, len(after.gaps))
        self.assertEqual(raw, (self.mo2 / "mods" / "Core CHT" / "Core.esp").read_bytes())

    def test_localized_activate_and_flora_rnam_overlay_and_placeholder_safety(self):
        texts = [
            ("ACTI", 0x800, 21, "Mine <mag> shards", "挖掘 <mag> 碎片"),
            ("FLOR", 0x801, 22, "Harvest plants", "採集植物")]
        groups = []
        for kind, oid, sid, english, _zh in texts:
            groups.append(group(kind, record(kind, oid, [
                sub("FULL", struct.pack("<I", sid)),
                sub("RNAM", z(english))])))
        original = plugin_bytes(groups, localized=True)
        self.mod("zz - Synthetic Translation Overlay", {
            "Overlay.esp": original,
            "Strings/Overlay_english.STRINGS": strings_file(
                [(21, "Ore node"), (22, "Green flowers")])})
        self.profile(["zz - Synthetic Translation Overlay"], ["Overlay.esp"])
        dictionary = {english: zh for _, _, _, english, zh in texts}
        before, output, after = self.fill(dictionary)
        self.assertEqual(4, len(before.gaps))
        self.assertEqual(2, output["strings"])
        self.assertEqual(2, output["records"])
        self.assertTrue(all(g["subrecord"] == "FULL" for g in after.gaps))
        self.assertEqual({"Ore node", "Green flowers"}, {g["text"] for g in after.gaps})
        self.assertEqual(2, output["skipped"]["by_reason"]["no_dictionary_entry"])
        self.assertEqual(original, (self.mo2 / "mods" /
                         "zz - Synthetic Translation Overlay" / "Overlay.esp").read_bytes())

    def test_missing_localized_full_resource_rejects_record_explicitly(self):
        self.mod("Core", {"Core.esp": plugin_bytes([group(
            "ACTI", record("ACTI", 0x800, [
                sub("FULL", struct.pack("<I", 22)),
                sub("RNAM", z("Take object"))]))], localized=True)})
        self.profile(["Core"], ["Core.esp"])
        before, result, after = self.fill({"Take object": "拿取物品"})
        self.assertEqual(1, len(before.gaps))
        self.assertEqual([], result["files"])
        reasons = result["skipped"]["by_reason"]
        self.assertEqual(1, sum(reasons.values()))
        self.assertIn("localized resource unavailable", next(iter(reasons)))
        self.assertIn("localized resource unavailable",
                      result["skipped"]["records"][0]["reason"])
        self.assertEqual(1, len(after.gaps))

    def test_dial_full_and_info_nam1_keep_english_are_reported_rejected(self):
        # A learned "suggestion" may equal the English original. It is NOT
        # a usable CHT dictionary translation, despite appearing in todo.
        dia = record("DIAL", 0x800, [sub("FULL", z("[Synthetic noise]"))])
        info = record("INFO", 0x801, [sub("NAM1", z("[Someone coughs]"))])
        self.mod("Quest", {"Quest.esp": plugin_bytes([
            group("DIAL", dia + group(struct.pack("<I", 0x800), info, 7))])})
        self.profile(["Quest"], ["Quest.esp"])
        dictionary = {"[Synthetic noise]": "[Synthetic noise]",
                      "[Someone coughs]": "[Someone coughs]"}
        before, result, after = self.fill(dictionary)
        self.assertEqual(2, len(before.gaps))
        self.assertEqual([], result["files"])
        self.assertEqual(2, sum(result["skipped"]["by_reason"].values()))
        self.assertEqual({"dictionary rejected: value is not Traditional Chinese"},
                         set(result["skipped"]["by_reason"]))
        self.assertCountEqual(["DIAL", "INFO"],
                              [gap["record"] for gap in result["skipped"]["gaps"]])
        self.assertEqual(2, len(after.gaps))

    def test_whitespace_exact_match_not_normalized_silently(self):
        # No ad-hoc whitespace normalization: report an exact-key miss.
        self.mod("A", {"A.esp": plugin_bytes([group(
            "MGEF", record("MGEF", 0x800, [
                sub("DNAM", z("Open  door"))]))])})
        self.profile(["A"], ["A.esp"])
        _, result, _ = self.fill({"Open door": "打開門"})
        self.assertEqual(1, result["skipped"]["no_dictionary_entry"])
        self.assertEqual(1, result["skipped"]["by_reason"]["no_dictionary_entry"])
        self.assertEqual("Open  door", result["skipped"]["gaps"][0]["text"])

    def test_localized_parent_without_its_string_is_explicitly_refused_not_silent(self):
        dialog = record("DIAL", 0x800, [sub("FULL", z("Original topic"))])
        response = record("INFO", 0x801, [sub("NAM1", z("Coastal greeting"))])
        source = plugin_bytes([group(
            "DIAL", dialog + group(struct.pack("<I", 0x800), response, 7))])
        winning_dial = plugin_bytes([group("DIAL", record(
            "DIAL", 0x00000800, [sub("FULL", struct.pack("<I", 8))]))],
            masters=["A.esp"], localized=True)
        self.mod("Base", {"A.esp": source})
        self.mod("Patch", {"Patch.esp": winning_dial,
                           "Strings/Patch_english.STRINGS": strings_file(
                               [(9, "Other topic")])})
        self.profile(["Base", "Patch"], ["A.esp", "Patch.esp"])
        before, result, after = self.fill({"Coastal greeting": "海岸問候"})
        self.assertGreaterEqual(len(before.gaps), 1)
        self.assertEqual([], result["files"])
        reason = "winning parent localized FULL ID 8 is unavailable"
        reasons = [item["reason"] for item in result["skipped"]["gaps"]
                   if item["text"] == "Coastal greeting"]
        self.assertEqual(1, len(reasons))
        self.assertIn(reason, reasons[0])
        self.assertTrue(any(reason in x["reason"]
                            for x in result["skipped"]["records"]))
        self.assertTrue(any(x["text"] == "Coastal greeting" for x in after.gaps))


if __name__ == "__main__":
    unittest.main()
