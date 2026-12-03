"""Offline regression: last CHT gaps, localized inline text, and explicit skip accounting."""
import struct
import unittest
from pathlib import Path
from fixture import FakeMO2
import modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, strings_file, sub, z

class Last305Smoke(FakeMO2, unittest.TestCase):
    def mod(self, mod, files):
        for rel, blob in files.items():
            p = self.mo2 / "mods" / mod / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(blob)
    def profile(self, mods, plugins):
        t = self.ctx.profile_dir
        t.mkdir(parents=True, exist_ok=True)
        (t / "modlist.txt").write_text("# synthetic\n" + "".join(f"+{m}\n" for m in reversed(mods)), encoding="utf-8")
        (t / "plugins.txt").write_text("# synthetic\n" + "".join(f"*{n}\n" for n in plugins), encoding="utf-8")
    def fill(self, dictionary):
        before = tr.scan_profile(self.ctx)
        res = tr.build_cht_fill(self.ctx, dictionary, self.base / "scratch" / tr.FILL_NAME, scan=before)
        after = tr.scan_profile(self.ctx, extra=[(Path(f["path"]).name, f["path"]) for f in res["files"]],
                                extra_resources=[(f["relative"], f["path"]) for f in res["resource_files"]])
        return before, res, after

    def test_localized_inline_and_rnam_overlay_preservation(self):
        raw = plugin_bytes([group("MGEF", record("MGEF", 0x800, [sub("EDID", z("SyntheticEffect")),
            sub("FULL", struct.pack("<I", 17)), sub("DNAM", z("Deals <mag> damage for <dur> seconds."))]))], localized=True)
        self.mod("Core CHT", {"Core.esp": raw, "Strings/Core_english.STRINGS": strings_file([(17, "Winter spell")])})
        self.profile(["Core CHT"], ["Core.esp"])
        b1, out1, a1 = self.fill({"Deals <mag> damage for <dur> seconds.": "造成 <mag> 點傷害，持續 <dur> 秒。", "Winter spell": "寒冬法術"})
        fill_p = Path(out1["files"][0]["path"])
        self.assertEqual((2, 1, 2, {}, False, 0, raw),
                         (len(b1.gaps), out1["records"], out1["strings"], out1["skipped"]["by_reason"],
                          tr.plugin_header(fill_p)["localized"], len(a1.gaps), (self.mo2 / "mods/Core CHT/Core.esp").read_bytes()))
        self.assertEqual({"FULL": "寒冬法術", "DNAM": "造成 <mag> 點傷害，持續 <dur> 秒。"},
                         {sr: tr.decode_text(v) for _, _, _, sr, _, v in tr.read_plugin_text(fill_p)["texts"]})
        rows = [("ACTI", 0x800, 21, "Mine <mag> shards", "挖掘 <mag> 碎片"), ("FLOR", 0x801, 22, "Harvest plants", "採集植物")]
        orig = plugin_bytes([group(k, record(k, oid, [sub("FULL", struct.pack("<I", sid)), sub("RNAM", z(en))])) for k, oid, sid, en, _ in rows], localized=True)
        self.mod("zz - Synthetic Translation Overlay", {"Overlay.esp": orig, "Strings/Overlay_english.STRINGS": strings_file([(21, "Ore node"), (22, "Green flowers")])})
        self.profile(["zz - Synthetic Translation Overlay"], ["Overlay.esp"])
        b2, out2, a2 = self.fill({en: zh for _, _, _, en, zh in rows})
        self.assertEqual((4, 2, 2, {"Ore node", "Green flowers"}, 2, orig),
                         (len(b2.gaps), out2["strings"], out2["records"], {g["text"] for g in a2.gaps},
                          out2["skipped"]["by_reason"]["no_dictionary_entry"], (self.mo2 / "mods/zz - Synthetic Translation Overlay/Overlay.esp").read_bytes()))
        self.assertTrue(all(g["subrecord"] == "FULL" for g in a2.gaps))

    def test_explicit_skip_accounting_and_parent_refusal(self):
        self.mod("Core", {"Core.esp": plugin_bytes([group("ACTI", record("ACTI", 0x800, [sub("FULL", struct.pack("<I", 22)), sub("RNAM", z("Take object"))]))], localized=True)})
        self.profile(["Core"], ["Core.esp"])
        b1, r1, a1 = self.fill({"Take object": "拿取物品"})
        self.assertEqual((1, [], 1, 1), (len(b1.gaps), r1["files"], sum(r1["skipped"]["by_reason"].values()), len(a1.gaps)))
        self.assertTrue("localized resource unavailable" in next(iter(r1["skipped"]["by_reason"]))
                        and "localized resource unavailable" in r1["skipped"]["records"][0]["reason"])
        dia, info = record("DIAL", 0x800, [sub("FULL", z("[Synthetic noise]"))]), record("INFO", 0x801, [sub("NAM1", z("[Someone coughs]"))])
        self.mod("Quest", {"Quest.esp": plugin_bytes([group("DIAL", dia + group(struct.pack("<I", 0x800), info, 7))])})
        self.profile(["Quest"], ["Quest.esp"])
        b2, r2, a2 = self.fill({"[Synthetic noise]": "[Synthetic noise]", "[Someone coughs]": "[Someone coughs]"})
        self.assertEqual((2, [], 2, {"dictionary rejected: value is not Traditional Chinese"}, 2),
                         (len(b2.gaps), r2["files"], sum(r2["skipped"]["by_reason"].values()), set(r2["skipped"]["by_reason"]), len(a2.gaps)))
        self.assertCountEqual(["DIAL", "INFO"], [g["record"] for g in r2["skipped"]["gaps"]])
        self.mod("A", {"A.esp": plugin_bytes([group("MGEF", record("MGEF", 0x800, [sub("DNAM", z("Open  door"))]))])})
        self.profile(["A"], ["A.esp"])
        _, r3, _ = self.fill({"Open door": "打開門"})
        self.assertEqual((1, 1, "Open  door"), (r3["skipped"]["no_dictionary_entry"], r3["skipped"]["by_reason"]["no_dictionary_entry"], r3["skipped"]["gaps"][0]["text"]))
        src = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Original topic"))])
                                  + group(struct.pack("<I", 0x800), record("INFO", 0x801, [sub("NAM1", z("Coastal greeting"))]), 7))])
        win = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", struct.pack("<I", 8))]))], masters=["A.esp"], localized=True)
        self.mod("Base", {"A.esp": src})
        self.mod("Patch", {"Patch.esp": win, "Strings/Patch_english.STRINGS": strings_file([(9, "Other topic")])})
        self.profile(["Base", "Patch"], ["A.esp", "Patch.esp"])
        b4, r4, a4 = self.fill({"Coastal greeting": "海岸問候"})
        msg = "winning parent localized FULL ID 8 is unavailable"
        reasons = [x["reason"] for x in r4["skipped"]["gaps"] if x["text"] == "Coastal greeting"]
        self.assertTrue(len(b4.gaps) >= 1 and r4["files"] == [] and len(reasons) == 1 and msg in reasons[0]
                        and any(msg in x["reason"] for x in r4["skipped"]["records"]) and any(x["text"] == "Coastal greeting" for x in a4.gaps))

if __name__ == "__main__":
    unittest.main()
