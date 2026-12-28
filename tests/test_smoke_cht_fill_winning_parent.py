"""Offline winning-parent CHT fill tests with synthetic Skyrim plugin records."""
import struct, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2
from modops_conflicts import iter_subrecords
import modops_model_translate as mt, modops_translate as tr
from _helpers import group, plugin_bytes, record, strings_file, sub, z

u32 = lambda v: struct.pack("<I", v)
class WinningParentFillSmoke(FakeMO2, unittest.TestCase):
    def install(self, name, contents, filename=None):
        dest = self.mo2 / "mods" / name / (filename or name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(contents)
        return dest
    def profile(self, enabled_low_first, plugin_names):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# synthetic\n" + "".join(f"+{n}\n" for n in reversed(enabled_low_first)), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("# synthetic\n" + "".join(f"*{n}\n" for n in plugin_names), encoding="utf-8")
    def fill(self, dictionary):
        scan = tr.scan_profile(self.ctx)
        return scan, tr.build_cht_fill(self.ctx, dictionary, self.base / "scratch-output" / "Fill.esp", scan=scan)
    @staticmethod
    def inspect(path):
        return tr._open_plugin(Path(path), lambda mm, size: ((hdr := tr.read_tes4(mm, size)),
            {(k.decode(), f): {"flags": fl, "body": b, "fields": dict(iter_subrecords(b))} for (pos, k, fl, f, end, _), _ in tr._record_paths(mm, size, hdr["start"]) for b in [tr._record_body(mm, pos, end, fl)]}))
    def test_dialogue_cell_and_extra_winning_master(self):
        dial_id = 0x02000900
        info_id = 0x02000901
        source = plugin_bytes([group("DIAL", record("DIAL", dial_id, [sub("EDID", z("SyntheticDialogue")), sub("PNAM", struct.pack("<f", 25.0)), sub("QNAM", u32(0x02000222)), sub("DATA", b"\0\x07\x01\0"), sub("SNAM", b"HELO"), sub("TIFC", u32(1))]) +
            group(u32(dial_id), record("INFO", info_id, [sub("NAM1", z("A test greeting")), sub("RNAM", z("Example response"))]), 7))], masters=["Skyrim.esm", "Update.esm"])
        winner = plugin_bytes([group("DIAL", record("DIAL", 0x01000900, [sub("EDID", z("WinningDialogue")), sub("FULL", z("Winning topic")), sub("PNAM", struct.pack("<f", 72.0)), sub("BNAM", u32(0x02000333)), sub("QNAM", u32(0x01000222)), sub("DATA", b"\0\x07\x01\0"), sub("SNAM", b"HELO"), sub("TIFC", u32(2))]))], masters=["Skyrim.esm", "Inigo.esp"])
        self.install("Original", source, "Inigo.esp"), self.install("Winner", winner, "Inigo Official Patch SE.esp")
        self.profile(["Original", "Winner"], ["Inigo.esp", "Inigo Official Patch SE.esp"])
        scan, result = self.fill({"A test greeting": "測試問候"})
        info = result["files"][0]
        header, rows = self.inspect(info["path"])
        df = rows["DIAL", dial_id]["fields"]
        inf = rows["INFO", info_id]["fields"]
        self.assertEqual((1, 2, 1, {0}, [], ["Skyrim.esm", "Update.esm", "Inigo.esp", "Inigo Official Patch SE.esp"], header["masters"], {("DIAL", dial_id), ("INFO", info_id)}, z("WinningDialogue"), z("Winning topic"),
                          struct.pack("<f", 72.0), u32(0x03000333), u32(0x02000222), z("測試問候"), z("Example response"), source, winner),
                         (sum(g["text"] == "A test greeting" for g in scan.gaps), result["records"], result["strings"], result["filled"], result["skipped"]["records"], info["masters"], info["masters"], set(rows),
                          df[b"EDID"], df[b"FULL"], df[b"PNAM"], df[b"BNAM"], df[b"QNAM"], inf[b"NAM1"], inf[b"RNAM"], (self.mo2 / "mods/Original/Inigo.esp").read_bytes(), (self.mo2 / "mods/Winner/Inigo Official Patch SE.esp").read_bytes()))
        cell_id = 0x01000810
        refr_id = 0x01000811
        src_c = plugin_bytes([group("CELL", record("CELL", cell_id, [sub("FULL", z("Source chamber")), sub("DATA", b"\x01\0")]) +
            group(u32(cell_id), group(u32(cell_id), record("REFR", refr_id, [sub("FULL", z("Unused label")), sub("NAME", u32(0x200)), sub("DATA", b"\0" * 24)]), 8), 6))], masters=["Skyrim.esm"])
        win_c = plugin_bytes([group("CELL", record("CELL", cell_id, [sub("EDID", z("OccludedChamber")), sub("FULL", z("Winning chamber")), sub("DATA", b"\x03\0"), sub("XCLL", b"\x55" * 92),
            sub("XCLR", u32(0x333) + u32(0x02000123)), sub("LTMP", u32(0x02000444)), sub("XCLC", struct.pack("<iiB3s", 4, 9, 0, b"\0" * 3))], compress=True))], masters=["Skyrim.esm", "Source.esp"])
        self.install("Original", src_c, "Source.esp"), self.install("Occlusion", win_c, "Occlusion.esp")
        self.profile(["Original", "Occlusion"], ["Source.esp", "Occlusion.esp"])
        _, res_c = self.fill({"Unused label": "未使用標示"})
        hdr_c, rows_c = self.inspect(res_c["files"][0]["path"])
        fc = rows_c["CELL", cell_id]["fields"]
        self.assertEqual((2, 1, ["Skyrim.esm", "Source.esp", "Occlusion.esp"], z("Winning chamber"), b"\x55" * 92, u32(0x333) + u32(0x02000123), u32(0x02000444), 0, z("未使用標示")),
                         (res_c["records"], res_c["strings"], hdr_c["masters"], fc[b"FULL"], fc[b"XCLL"], fc[b"XCLR"], fc[b"LTMP"], rows_c["CELL", cell_id]["flags"] & 0x40000, rows_c["REFR", refr_id]["fields"][b"FULL"]))
        dial = 0x01000800
        info2 = 0x01000801
        src2 = plugin_bytes([group("DIAL", record("DIAL", dial, [sub("FULL", z("Source topic"))]) + group(u32(dial), record("INFO", info2, [sub("NAM1", z("Another test reply"))]), 7))], masters=["Skyrim.esm"])
        win2 = plugin_bytes([group("DIAL", record("DIAL", 0x02000800, [sub("EDID", z("Patch wins")), sub("BNAM", u32(0x01000444)), sub("QNAM", u32(0x02000333)), sub("PNAM", struct.pack("<f", 47.0))]))], masters=["Skyrim.esm", "Auxiliary.esm", "A.esp", "Unused.esm"])
        self.install("A", src2, "A.esp"), self.install("Aux", plugin_bytes([]), "Auxiliary.esm"), self.install("Winner", win2, "W.esp")
        self.profile(["A", "Aux", "Winner"], ["A.esp", "Auxiliary.esm", "W.esp"])
        _, res2 = self.fill({"Another test reply": "另一次測試回覆"})
        hdr2, rows2 = self.inspect(res2["files"][0]["path"])
        self.assertEqual((2, 1, ["Skyrim.esm", "A.esp", "Auxiliary.esm", "W.esp"], u32(0x02000444), u32(0x01000333), struct.pack("<f", 47.0), False),
                         (res2["records"], res2["strings"], hdr2["masters"], rows2["DIAL", dial]["fields"][b"BNAM"], rows2["DIAL", dial]["fields"][b"QNAM"], rows2["DIAL", dial]["fields"][b"PNAM"], "Unused.esm" in hdr2["masters"]))
    def test_corrupted_remap_two_children_localized_and_nested(self):
        dial_id = 0x800
        info_id = 0x801
        source = plugin_bytes([group("DIAL", record("DIAL", dial_id, [sub("FULL", z("Old parent"))]) + group(u32(dial_id), record("INFO", info_id, [sub("NAM1", z("Untranslated child"))]), 7))])
        winner = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Winning parent")), sub("BNAM", u32(0x222)), sub("QNAM", u32(0x223))]))], masters=["A.esp"])
        self.install("A", source, "A.esp"), self.install("W", winner, "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        original = tr._remap_winning_parent
        for corruption in ("formid", "non_formid", "master_overflow"):
            def corrupted(*args, c=corruption, **kwargs):
                out, extra = original(*args, **kwargs)
                raw = bytearray(out)
                if c == "formid": raw[raw.index(b"BNAM" + struct.pack("<H", 4)) + 6] ^= 1
                elif c == "non_formid": raw[raw.index(b"FULL" + struct.pack("<H", 15)) + 6] = ord("L")
                else: extra = [*extra, *((f"Unsafe{i:03}.esm", b"Unsafe\0") for i in range(254))]
                return bytes(raw), extra
            with mock.patch.object(tr, "_remap_winning_parent", side_effect=corrupted): scan, res = self.fill({"Untranslated child": "未翻譯的子紀錄"})
            self.assertTrue((res["files"], res["records"], res["strings"], res["filled"], len(res["skipped"]["records"])) == ([], 0, 0, set(), 1)
                            and "winning parent integrity mismatch" in res["skipped"]["records"][0]["reason"] and "Untranslated child" in {g["text"] for g in scan.gaps})
        self.install("W", plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Winning topic")), sub("XZZZ", u32(0x01000123))]))], masters=["A.esp"]), "W.esp")
        _, res2 = self.fill({"Untranslated child": "替換文字"})
        self.assertEqual((0, 0, set(), [], 1, "winning parent has unmapped subrecord XZZZ", False),
                         (res2["records"], res2["strings"], res2["filled"], res2["files"], len(res2["skipped"]["records"]), res2["skipped"]["records"][0]["reason"], (self.base / "scratch-output").exists()))
        src = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Source topic"))]) + group(u32(0x800), record("INFO", 0x801, [sub("NAM1", z("Welcome one"))]) + record("INFO", 0x802, [sub("NAM1", z("Welcome two"))]), 7))])
        self.install("A", src, "A.esp"), self.install("W", plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", z("Winning topic")), sub("QNAM", u32(0x777))]))], masters=["A.esp"]), "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        _, res3 = self.fill({"Welcome one": "歡迎甲", "Welcome two": "歡迎乙"})
        hdr, rows = self.inspect(res3["files"][0]["path"])
        self.assertEqual((3, 2, {0, 1}, ["A.esp", "W.esp"], {("DIAL", 0x800), ("INFO", 0x801), ("INFO", 0x802)}, [], z("Winning topic"), z("歡迎甲"), z("歡迎乙")),
                         (res3["records"], res3["strings"], res3["filled"], hdr["masters"], set(rows), res3["skipped"]["records"], rows["DIAL", 0x800]["fields"][b"FULL"], rows["INFO", 0x801]["fields"][b"NAM1"], rows["INFO", 0x802]["fields"][b"NAM1"]))
        self.install("W", plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("FULL", u32(7)), sub("QNAM", u32(0x777))]))], masters=["A.esp"], localized=True), "W.esp")
        for strings, expected in (([(7, "勝出話題")], z("勝出話題")), ([(8, "其他")], None)):
            self.install("W", strings_file(strings), "Strings/W_english.strings")
            scan, r_loc = self.fill({"Welcome one": "歡迎甲"})
            if expected is None: self.assertTrue(r_loc["files"] == [] and "unavailable" in r_loc["skipped"]["records"][0]["reason"] and "Welcome one" in {g["text"] for g in scan.gaps})
            else:
                h_loc, rw_loc = self.inspect(r_loc["files"][0]["path"])
                self.assertEqual((0, [], {0}, ["A.esp", "W.esp"], expected, u32(0x777), z("歡迎甲")),
                                 (h_loc["flags"] & 0x80, r_loc["skipped"]["records"], r_loc["filled"], h_loc["masters"], rw_loc["DIAL", 0x800]["fields"][b"FULL"], rw_loc["DIAL", 0x800]["fields"][b"QNAM"], rw_loc["INFO", 0x801]["fields"][b"NAM1"]))
        src_w = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("Original world")), sub("DATA", b"\x01")]) +
            group(u32(0x800), record("CELL", 0x801, [sub("FULL", z("Original cell")), sub("DATA", b"\x01\0")]) + group(u32(0x801), group(u32(0x801), record("REFR", 0x802, [sub("FULL", z("Nested lantern"))]), 8), 6), 1))])
        self.install("A", src_w, "A.esp")
        self.install("WorldPatch", plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("New world")), sub("CNAM", u32(0x777)), sub("DATA", b"\x09"), sub("NAM4", struct.pack("<f", 1.5))], compress=True))], masters=["A.esp"]), "WorldPatch.esp")
        self.install("CellPatch", plugin_bytes([group("CELL", record("CELL", 0x801, [sub("FULL", z("New cell")), sub("DATA", b"\x07\0"), sub("XOWN", u32(0x200))]))], masters=["A.esp"]), "CellPatch.esp")
        self.profile(["A", "WorldPatch", "CellPatch"], ["A.esp", "WorldPatch.esp", "CellPatch.esp"])
        _, r_nest = self.fill({"Nested lantern": "巢狀燈籠"})
        h_n, rw_n = self.inspect(r_nest["files"][0]["path"])
        self.assertTrue((r_nest["records"], r_nest["strings"], r_nest["filled"], h_n["masters"], set(rw_n), rw_n["WRLD", 0x800]["flags"] & 0x40000, rw_n["WRLD", 0x800]["fields"][b"FULL"], rw_n["CELL", 0x801]["fields"][b"FULL"], rw_n["REFR", 0x802]["fields"][b"FULL"])
                        == (3, 1, {0}, ["A.esp", "WorldPatch.esp", "CellPatch.esp"], {("WRLD", 0x800), ("CELL", 0x801), ("REFR", 0x802)}, 0, z("New world"), z("New cell"), z("巢狀燈籠")) and not any(r["reason"].startswith("required parent loses") for r in r_nest["skipped"]["records"]))
    def test_second_build_signed_bridge_wrld_rnam_and_master_cap(self):
        dial = 0x02000900
        info = 0x02000901
        weapon = 0x02000902
        source = plugin_bytes([group("WEAP", record("WEAP", weapon, [sub("FULL", z("Steel Sword"))])), group("DIAL", record("DIAL", dial, [sub("FULL", z("Original topic"))]) + group(u32(dial), record("INFO", info, [sub("NAM1", z("Welcome, traveller"))]), 7))], masters=["Skyrim.esm", "Update.esm"])
        for winning_patch in (True, False):
            self.setUp(), self.install("Original", source, "Inigo.esp")
            enabled = ["Original"]
            plugins = ["Inigo.esp"]
            if winning_patch:
                self.install("Patch", plugin_bytes([group("DIAL", record("DIAL", 0x01000900, [sub("FULL", z("Winning topic")), sub("BNAM", u32(0x02000333)), sub("QNAM", u32(0x01000222))]))], masters=["Skyrim.esm", "Inigo.esp"]), "Inigo Official Patch SE.esp")
                enabled.append("Patch"), plugins.append("Inigo Official Patch SE.esp")
            self.profile(enabled, plugins)
            dictionary = {"Steel Sword": "鋼劍", "Welcome, traveller": "歡迎，旅人"}
            first = tr.build_cht_fill(self.ctx, dictionary, self.base / "scratch-output" / tr.FILL_NAME, scan=tr.scan_profile(self.ctx))
            first_file = Path(first["files"][0]["path"])
            first_bytes = first_file.read_bytes()
            self.assertEqual((3, 2, 1, ["Skyrim.esm", "Update.esm", "Inigo.esp"] + (["Inigo Official Patch SE.esp"] if winning_patch else [])), (first["records"], first["strings"], len(first["files"]), tr.plugin_header(first_file)["masters"]))
            installed = self.install(tr.FILL_MOD, first_bytes, first_file.name)
            self.profile([*enabled, tr.FILL_MOD], [*plugins, first_file.name])
            s2 = tr.scan_profile(self.ctx)
            self.assertTrue({"Steel Sword", "Welcome, traveller"} <= {r["text"] for r in s2.refill_gaps} and {"Steel Sword", "Welcome, traveller"}.isdisjoint({r["text"] for r in s2.gaps}) and len(s2.fill_source_positions) >= 2 and s2.fill_record_winners["inigo.esp", 0x902] == self.mo2 / "mods/Original/Inigo.esp")
            if winning_patch:
                rem = [g for g in s2.gaps if g["text"] == "Winning topic"]
                self.assertEqual((self.mo2 / "mods/Patch/Inigo Official Patch SE.esp", 1, "Patch", "Inigo Official Patch SE.esp", "EN", 0), (s2.fill_record_winners["inigo.esp", 0x900], len(rem), rem[0]["mod"], rem[0]["plugin"], rem[0]["class"], s2.report["overall"]["unresolved"]))
            p2 = self.base / "second-build" / first_file.name
            sec = tr.build_cht_fill(self.ctx, dictionary, p2, scan=s2)
            self.assertEqual((first["records"], first["strings"], [], 1, first_bytes, first_bytes), (sec["records"], sec["strings"], sec["skipped"]["records"], len(sec["files"]), Path(sec["files"][0]["path"]).read_bytes(), installed.read_bytes()))
            s3 = tr.scan_profile(self.ctx, extra=[(first_file.name, p2)])
            self.assertTrue({"Steel Sword", "Welcome, traveller"}.isdisjoint({r["text"] for r in s3.gaps}))
            if winning_patch: self.assertEqual(([("Winning topic", "Patch")], 0), ([(r["text"], r["mod"]) for r in s3.gaps if r["text"] == "Winning topic"], s3.report["overall"]["unresolved"]))
        self.setUp()
        src_b = {"name": "Inigo.esp", "mod": "Inigo", "path": self.base / "Inigo.esp", "record": {"masters": ["Skyrim.esm", "Update.esm"], "records": {("inigo.esp", 0x901)}}}
        key, text, identity = ("inigo.esp", 0x901), "A short synthetic dialogue.", ("A short synthetic dialogue.", "Inigo", "EN")
        gap = {"surface": "plugin_text", "text": text, "mod": "Inigo", "class": "EN", "origin": "inigo.esp", "object_id": 0x901, "record": "INFO", "subrecord": "NAM1", "n": 0, "parsed": 0}
        for named in (True, False):
            name = "ModOps - CHT Fill - Inigo.esp" if named else tr.FILL_NAME
            fill = {"name": name, "mod": tr.FILL_MOD, "path": self.base / name, "record": {"masters": ["Skyrim.esm", "Update.esm", "Inigo.esp", "Inigo Official Patch SE.esp"], "records": {key}}}
            scan = SimpleNamespace(parsed=[src_b, fill], gaps=[gap], fill_source_positions={key: 0}, record_winners={key: fill["path"]})
            self.assertTrue(tr._fill_source_prefix_matches(fill, src_b))
            verified, ambiguous = mt._verified_fill_identity_rows(scan, {identity: []})
            self.assertEqual((identity, set()), (verified[(text, "EN", "INFO.NAM1 " + name)], ambiguous))
        self.assertFalse(tr._fill_source_prefix_matches(dict(fill, name="ModOps - CHT Fill - Other.esp"), src_b))
        src_w2 = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("Original world"))]) + group(u32(0x800), record("CELL", 0x801, [sub("FULL", z("Child cell")), sub("DATA", b"\x01\0")]), 1))])
        for fields, reason in (([sub("RNAM", struct.pack("<hhI", 0, 0, 2) + struct.pack("<Ihh", 0x111, 1, 2))], "winning parent malformed subrecord RNAM"), ([sub("UNKN", u32(0))], "winning parent has unmapped subrecord UNKN")):
            self.install("A", src_w2, "A.esp")
            self.install("Patch", plugin_bytes([group("WRLD", record("WRLD", 0x800, fields))], masters=["A.esp"]), "Patch.esp")
            self.profile(["A", "Patch"], ["A.esp", "Patch.esp"])
            _, res_k = self.fill({"Child cell": "子區域"})
            self.assertEqual((0, set(), 1, reason), (res_k["records"], res_k["filled"], len(res_k["skipped"]["records"]), res_k["skipped"]["records"][0]["reason"]))
        self.install("A", src_w2, "A.esp")
        self.install("Ofst", plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("FULL", z("W world")), sub("OFST", u32(0))]))], masters=["A.esp"]), "Ofst.esp")
        self.profile(["A", "Ofst"], ["A.esp", "Ofst.esp"])
        _, res_ofst = self.fill({"Child cell": "子區域"})
        _, recs_ofst = self.inspect(res_ofst["files"][0]["path"])
        ofst_tags = [k for k, _v in iter_subrecords(recs_ofst["WRLD", 0x800]["body"])]
        self.assertEqual((2, 1, [], z("W world"), False), (res_ofst["records"], res_ofst["strings"], res_ofst["skipped"]["records"], recs_ofst["WRLD", 0x800]["fields"][b"FULL"], b"OFST" in ofst_tags))
        rnam_pre = struct.pack("<hhI", -3, 7, 2)
        win_rnam = plugin_bytes([group("WRLD", record("WRLD", 0x01000800, [sub("FULL", z("W world")), sub("RNAM", rnam_pre + struct.pack("<Ihh", 0x444, 4, 5) + struct.pack("<Ihh", 0x01000333, -7, 8))]))], masters=["Auxiliary.esm", "A.esp"])
        self.install("A", src_w2, "A.esp"), self.install("Aux", plugin_bytes([]), "Auxiliary.esm"), self.install("W", win_rnam, "W.esp")
        self.profile(["A", "Aux", "W"], ["A.esp", "Auxiliary.esm", "W.esp"])
        _, res_rnam = self.fill({"Child cell": "世界裡的地點"})
        hdr_rn, recs_rn = self.inspect(res_rnam["files"][0]["path"])
        self.assertEqual((2, 1, ["A.esp", "Auxiliary.esm", "W.esp"], z("W world"), [rnam_pre + struct.pack("<Ihh", 0x01000444, 4, 5) + struct.pack("<Ihh", 0x333, -7, 8)]),
                         (res_rnam["records"], res_rnam["strings"], hdr_rn["masters"], recs_rn["WRLD", 0x800]["fields"][b"FULL"], [v for k, v in iter_subrecords(recs_rn["WRLD", 0x800]["body"]) if k == b"RNAM"]))
        for case in ("not-loaded", "full-master-cap"):
            s = plugin_bytes([group("DIAL", record("DIAL", 0x800 if case == "not-loaded" else 0xFD000800, [sub("FULL", z("Topic"))]) + group(u32(0x800 if case == "not-loaded" else 0xFD000800), record("INFO", 0x801 if case == "not-loaded" else 0xFD000801, [sub("NAM1", z("One word"))]), 7))], masters=() if case == "not-loaded" else tuple(f"P{i:03}.esm" for i in range(253)))
            w = plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("QNAM", u32(0x01000222 if case == "not-loaded" else 0x222))]))], masters=["A.esp", "B.esm"] if case == "not-loaded" else ["A.esp"])
            self.install("A", s, "A.esp"), self.install("W", w, "W.esp")
            self.profile(["A", "W"], ["A.esp", "W.esp"])
            _, r_cap = self.fill({"One word": "一個詞"})
            self.assertTrue((r_cap["files"], r_cap["strings"], r_cap["filled"], len(r_cap["skipped"]["records"])) == ([], 0, set(), 1) and ("not in load order" if case == "not-loaded" else "exceeds 254") in r_cap["skipped"]["records"][0]["reason"])
