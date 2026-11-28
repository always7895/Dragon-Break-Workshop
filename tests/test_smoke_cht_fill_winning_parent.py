"""Offline winning-parent CHT fill tests with synthetic Skyrim plugin records."""
import struct
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

from fixture import FakeMO2
import modops_translate as tr
import modops_model_translate as mt
from modops_conflicts import iter_subrecords
from test_smoke_translate import group, plugin_bytes, record, strings_file, sub, z


def u32(value):
    return struct.pack("<I", value)


class WinningParentFillSmoke(FakeMO2, unittest.TestCase):
    def install(self, name, contents, filename=None):
        filename = filename or name
        dest = self.mo2 / "mods" / name / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(contents)
        return dest

    def profile(self, enabled_low_first, plugin_names):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# synthetic\n" + "".join("+" + name + "\n"
                                     for name in reversed(enabled_low_first)),
            encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# synthetic\n" + "".join("*" + name + "\n" for name in plugin_names),
            encoding="utf-8")

    def fill(self, dictionary):
        scan = tr.scan_profile(self.ctx)
        target = self.base / "scratch-output" / "Fill.esp"
        result = tr.build_cht_fill(self.ctx, dictionary, target, scan=scan)
        return scan, result

    @staticmethod
    def inspect(path):
        def walk(mm, size):
            header = tr.read_tes4(mm, size)
            records = {}
            for (pos, kind, flags, form, end, _dial), _groups in tr._record_paths(
                    mm, size, header["start"]):
                body = tr._record_body(mm, pos, end, flags)
                records[(kind.decode(), form)] = {
                    "flags": flags, "body": body,
                    "fields": dict(iter_subrecords(body))}
            return header, records
        return tr._open_plugin(Path(path), walk)

    def test_dialogue_winner_parent_remaps_bnam_qnam_without_touching_source_info(self):
        dial_id, info_id = 0x02000900, 0x02000901
        source_dial = record("DIAL", dial_id, [
            sub("EDID", z("SyntheticDialogue")),
            sub("PNAM", struct.pack("<f", 25.0)),
            sub("QNAM", u32(0x02000222)),
            sub("DATA", b"\0\x07\x01\0"), sub("SNAM", b"HELO"),
            sub("TIFC", u32(1))])
        source_info = record("INFO", info_id, [
            sub("NAM1", z("A test greeting")), sub("RNAM", z("Example response"))])
        source = plugin_bytes([group("DIAL", source_dial +
                group(u32(dial_id), source_info, 7))],
                masters=["Skyrim.esm", "Update.esm"])
        winner_dial = record("DIAL", 0x01000900, [
            sub("EDID", z("WinningDialogue")),
            sub("FULL", z("Winning topic")),
            sub("PNAM", struct.pack("<f", 72.0)),
            sub("BNAM", u32(0x02000333)),  # W's *own* branch
            sub("QNAM", u32(0x01000222)),  # Inigo quest
            sub("DATA", b"\0\x07\x01\0"), sub("SNAM", b"HELO"),
            sub("TIFC", u32(2))])
        winner = plugin_bytes([group("DIAL", winner_dial)],
                              masters=["Skyrim.esm", "Inigo.esp"])
        self.install("Original", source, "Inigo.esp")
        self.install("Winner", winner, "Inigo Official Patch SE.esp")
        self.profile(["Original", "Winner"],
                     ["Inigo.esp", "Inigo Official Patch SE.esp"])
        scan, result = self.fill({"A test greeting": "測試問候"})
        self.assertEqual(1, sum(g["text"] == "A test greeting" for g in scan.gaps))
        self.assertEqual((2, 1), (result["records"], result["strings"]))
        self.assertEqual({0}, result["filled"])
        self.assertEqual([], result["skipped"]["records"])
        info = result["files"][0]
        self.assertEqual(["Skyrim.esm", "Update.esm", "Inigo.esp",
                          "Inigo Official Patch SE.esp"], info["masters"])
        header, rows = self.inspect(info["path"])
        self.assertEqual(info["masters"], header["masters"])
        self.assertEqual({("DIAL", dial_id), ("INFO", info_id)}, set(rows))
        self.assertEqual(z("WinningDialogue"), rows["DIAL", dial_id]["fields"][b"EDID"])
        self.assertEqual(z("Winning topic"), rows["DIAL", dial_id]["fields"][b"FULL"])
        self.assertEqual(struct.pack("<f", 72.0),
                         rows["DIAL", dial_id]["fields"][b"PNAM"])  # Float, not FormID.
        self.assertEqual(u32(0x03000333), rows["DIAL", dial_id]["fields"][b"BNAM"])
        self.assertEqual(u32(0x02000222), rows["DIAL", dial_id]["fields"][b"QNAM"])
        self.assertEqual(z("測試問候"), rows["INFO", info_id]["fields"][b"NAM1"])
        self.assertEqual(z("Example response"),
                         rows["INFO", info_id]["fields"][b"RNAM"])
        self.assertEqual(source, (self.mo2 / "mods/Original/Inigo.esp").read_bytes())
        self.assertEqual(winner, (self.mo2 / "mods/Winner/Inigo Official Patch SE.esp").read_bytes())

    def test_cell_winner_preserves_occlusion_fields_and_remaps_array(self):
        cell_id, refr_id = 0x01000810, 0x01000811
        source = plugin_bytes([group("CELL",
            record("CELL", cell_id, [sub("FULL", z("Source chamber")),
                                    sub("DATA", b"\x01\0")]) +
            group(u32(cell_id), group(u32(cell_id),
                record("REFR", refr_id, [sub("FULL", z("Unused label")),
                                         sub("NAME", u32(0x00000200)),
                                         sub("DATA", b"\0" * 24)]), 8), 6))],
            masters=["Skyrim.esm"])
        winner_cell = record("CELL", 0x01000810, [
            sub("EDID", z("OccludedChamber")),
            sub("FULL", z("Winning chamber")),
            sub("DATA", b"\x03\0"),
            sub("XCLL", b"\x55" * 92),
            sub("XCLR", u32(0x00000333) + u32(0x02000123)),
            sub("LTMP", u32(0x02000444)),
            sub("XCLC", struct.pack("<iiB3s", 4, 9, 0, b"\0" * 3))],
            compress=True)
        winner = plugin_bytes([group("CELL", winner_cell)],
                              masters=["Skyrim.esm", "Source.esp"])
        self.install("Original", source, "Source.esp")
        self.install("Occlusion", winner, "Occlusion.esp")
        self.profile(["Original", "Occlusion"], ["Source.esp", "Occlusion.esp"])
        scan, result = self.fill({"Unused label": "未使用標示"})
        self.assertEqual((2, 1), (result["records"], result["strings"]))
        header, rows = self.inspect(result["files"][0]["path"])
        self.assertEqual(["Skyrim.esm", "Source.esp", "Occlusion.esp"], header["masters"])
        fields = rows["CELL", cell_id]["fields"]
        self.assertEqual(z("Winning chamber"), fields[b"FULL"])
        self.assertEqual(b"\x55" * 92, fields[b"XCLL"])
        self.assertEqual(u32(0x00000333) + u32(0x02000123), fields[b"XCLR"])
        self.assertEqual(u32(0x02000444), fields[b"LTMP"])
        self.assertFalse(rows["CELL", cell_id]["flags"] & 0x00040000)
        self.assertEqual(z("未使用標示"), rows["REFR", refr_id]["fields"][b"FULL"])

    def test_extra_winning_master_is_appended_only_when_referenced(self):
        dial, info = 0x01000800, 0x01000801
        src = plugin_bytes([group("DIAL",
            record("DIAL", dial, [sub("FULL", z("Source topic"))]) +
            group(u32(dial), record("INFO", info,
                [sub("NAM1", z("Another test reply"))]), 7))],
            masters=["Skyrim.esm"])
        # Winner's master indices: Skyrim=0, Auxiliary=1, A=2,
        # Unused=3, winner itself=4. Only Auxiliary and W are needed.
        win = plugin_bytes([group("DIAL",
            record("DIAL", 0x02000800, [
                sub("EDID", z("Patch wins")),
                sub("BNAM", u32(0x01000444)),
                sub("QNAM", u32(0x02000333)),
                sub("PNAM", struct.pack("<f", 47.0))]))],
            masters=["Skyrim.esm", "Auxiliary.esm", "A.esp", "Unused.esm"])
        self.install("A", src, "A.esp")
        self.install("Aux", plugin_bytes([]), "Auxiliary.esm")
        self.install("Winner", win, "W.esp")
        self.profile(["A", "Aux", "Winner"],
                     ["A.esp", "Auxiliary.esm", "W.esp"])
        _scan, result = self.fill({"Another test reply": "另一次測試回覆"})
        self.assertEqual((2, 1), (result["records"], result["strings"]))
        header, rows = self.inspect(result["files"][0]["path"])
        self.assertEqual(["Skyrim.esm", "A.esp", "Auxiliary.esm", "W.esp"],
                         header["masters"])
        self.assertNotIn("Unused.esm", header["masters"])
        self.assertEqual(u32(0x02000444), rows["DIAL", dial]["fields"][b"BNAM"])
        self.assertEqual(u32(0x01000333), rows["DIAL", dial]["fields"][b"QNAM"])
        self.assertEqual(struct.pack("<f", 47.0),
                         rows["DIAL", dial]["fields"][b"PNAM"])

    def test_corrupted_parent_remap_is_rejected_before_child_commit(self):
        dial_id, info_id = 0x800, 0x801
        source = plugin_bytes([group("DIAL",
            record("DIAL", dial_id, [sub("FULL", z("Old parent"))]) +
            group(u32(dial_id), record("INFO", info_id, [
                sub("NAM1", z("Untranslated child"))]), 7))])
        winner = plugin_bytes([group("DIAL",
            record("DIAL", 0x00000800, [
                sub("FULL", z("Winning parent")),
                sub("BNAM", u32(0x00000222)),
                sub("QNAM", u32(0x00000223))]))],
            masters=["A.esp"])
        self.install("A", source, "A.esp")
        self.install("W", winner, "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        original = tr._remap_winning_parent

        for corruption in ("formid", "non_formid", "master_overflow"):
            with self.subTest(corruption=corruption):
                def corrupted(*args, **kwargs):
                    output, extra = original(*args, **kwargs)
                    raw = bytearray(output)
                    if corruption == "formid":
                        offset = raw.index(b"BNAM" + struct.pack("<H", 4)) + 6
                        raw[offset] ^= 1
                    elif corruption == "non_formid":
                        offset = raw.index(b"FULL" + struct.pack("<H", 15)) + 6
                        raw[offset] = ord("L")
                    else:
                        extra = [*extra, *((f"Unsafe{i:03}.esm", b"Unsafe\0")
                                          for i in range(254))]
                    return bytes(raw), extra
                with mock.patch.object(tr, "_remap_winning_parent",
                                       side_effect=corrupted):
                    scan, result = self.fill(
                        {"Untranslated child": "未翻譯的子紀錄"})
                self.assertEqual([], result["files"])
                self.assertEqual(0, result["records"])
                self.assertEqual(0, result["strings"])
                self.assertEqual(set(), result["filled"])
                self.assertEqual(1, len(result["skipped"]["records"]))
                self.assertIn("winning parent integrity mismatch",
                              result["skipped"]["records"][0]["reason"])
                self.assertIn("Untranslated child",
                              {gap["text"] for gap in scan.gaps})

    def test_unknown_subrecord_is_fail_closed_without_child_or_extra_masters(self):
        dial, info = 0x800, 0x801
        src = plugin_bytes([group("DIAL",
            record("DIAL", dial, [sub("FULL", z("Topic"))]) +
            group(u32(dial), record("INFO", info, [sub("NAM1", z("Word to change"))]), 7))])
        patched = plugin_bytes([group("DIAL", record("DIAL", 0x00000800, [
            sub("FULL", z("Winning topic")), sub("XZZZ", u32(0x01000123))]))],
            masters=["A.esp"])
        self.install("A", src, "A.esp")
        self.install("W", patched, "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        _scan, result = self.fill({"Word to change": "替換文字"})
        self.assertEqual(0, result["records"])
        self.assertEqual(0, result["strings"])
        self.assertEqual(set(), result["filled"])
        self.assertEqual([], result["files"])
        self.assertEqual(1, len(result["skipped"]["records"]))
        self.assertEqual("winning parent has unmapped subrecord XZZZ",
                         result["skipped"]["records"][0]["reason"])
        self.assertFalse((self.base / "scratch-output").exists())

    def test_one_winning_parent_for_two_distinct_child_infos(self):
        dial = 0x800
        children = (record("INFO", 0x801, [sub("NAM1", z("Welcome one"))]) +
                    record("INFO", 0x802, [sub("NAM1", z("Welcome two"))]))
        src = plugin_bytes([group("DIAL",
            record("DIAL", dial, [sub("FULL", z("Source topic"))]) +
            group(u32(dial), children, 7))])
        winning = plugin_bytes([group("DIAL",
            record("DIAL", 0x00000800, [sub("FULL", z("Winning topic")),
                                        sub("QNAM", u32(0x00000777))]))],
            masters=["A.esp"])
        self.install("A", src, "A.esp")
        self.install("W", winning, "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        _scan, result = self.fill({"Welcome one": "歡迎甲", "Welcome two": "歡迎乙"})
        self.assertEqual((3, 2), (result["records"], result["strings"]))
        self.assertEqual({0, 1}, result["filled"])
        header, rows = self.inspect(result["files"][0]["path"])
        self.assertEqual(["A.esp", "W.esp"], header["masters"])
        self.assertEqual({("DIAL", dial), ("INFO", 0x801), ("INFO", 0x802)},
                         set(rows))
        self.assertEqual(z("Winning topic"), rows["DIAL", dial]["fields"][b"FULL"])
        self.assertEqual(z("歡迎甲"), rows["INFO", 0x801]["fields"][b"NAM1"])
        self.assertEqual(z("歡迎乙"), rows["INFO", 0x802]["fields"][b"NAM1"])
        self.assertEqual([], result["skipped"]["records"])

    def test_localized_winning_parent_is_inlined_or_fail_closed(self):
        # A localized winner (an lstring-repaired or overlay plugin) of the DIAL must not block
        # the translated child INFOs: the nonlocalized fill carries its FULL as inline text.
        dial, info = 0x800, 0x801
        src = plugin_bytes([group("DIAL",
            record("DIAL", dial, [sub("FULL", z("Source topic"))]) +
            group(u32(dial), record("INFO", info, [sub("NAM1", z("Welcome one"))]), 7))])
        winning = plugin_bytes([group("DIAL",
            record("DIAL", 0x00000800, [sub("FULL", u32(7)), sub("QNAM", u32(0x00000777))]))],
            masters=["A.esp"], localized=True)
        self.install("A", src, "A.esp")
        self.install("W", winning, "W.esp")
        self.profile(["A", "W"], ["A.esp", "W.esp"])
        for strings, expected in (([(7, "勝出話題")], z("勝出話題")), ([(8, "其他")], None)):
            with self.subTest(strings=strings):
                self.install("W", strings_file(strings), "Strings/W_english.strings")
                scan, result = self.fill({"Welcome one": "歡迎甲"})
                if expected is None:
                    self.assertEqual([], result["files"])
                    self.assertIn("unavailable", result["skipped"]["records"][0]["reason"])
                    self.assertIn("Welcome one", {gap["text"] for gap in scan.gaps})
                    continue
                self.assertEqual([], result["skipped"]["records"])
                self.assertEqual({0}, result["filled"])
                header, rows = self.inspect(result["files"][0]["path"])
                self.assertFalse(header["flags"] & 0x80)
                self.assertEqual(["A.esp", "W.esp"], header["masters"])
                self.assertEqual(expected, rows["DIAL", dial]["fields"][b"FULL"])
                self.assertEqual(u32(0x00000777), rows["DIAL", dial]["fields"][b"QNAM"])
                self.assertEqual(z("歡迎甲"), rows["INFO", info]["fields"][b"NAM1"])

    def test_two_nested_losing_parents_are_copied_without_other_siblings(self):
        world_id, cell_id, child_id = 0x800, 0x801, 0x802
        child = record("REFR", child_id, [sub("FULL", z("Nested lantern"))])
        src = plugin_bytes([group("WRLD",
            record("WRLD", world_id, [sub("FULL", z("Original world")),
                                     sub("DATA", b"\x01")]) +
            group(u32(world_id),
                record("CELL", cell_id, [sub("FULL", z("Original cell")),
                                        sub("DATA", b"\x01\0")]) +
                group(u32(cell_id), group(u32(cell_id), child, 8), 6), 1))])
        world_patch = plugin_bytes([group("WRLD", record("WRLD", 0x00000800, [
            sub("FULL", z("New world")),
            sub("CNAM", u32(0x00000777)),
            sub("DATA", b"\x09"), sub("NAM4", struct.pack("<f", 1.5))],
            compress=True))], masters=["A.esp"])
        cell_patch = plugin_bytes([group("CELL", record("CELL", 0x00000801, [
            sub("FULL", z("New cell")), sub("DATA", b"\x07\0"),
            sub("XOWN", u32(0x00000200))]))], masters=["A.esp"])
        self.install("A", src, "A.esp")
        self.install("WorldPatch", world_patch, "WorldPatch.esp")
        self.install("CellPatch", cell_patch, "CellPatch.esp")
        self.profile(["A", "WorldPatch", "CellPatch"],
                     ["A.esp", "WorldPatch.esp", "CellPatch.esp"])
        scan, result = self.fill({"Nested lantern": "巢狀燈籠"})
        self.assertEqual((3, 1), (result["records"], result["strings"]))
        self.assertEqual({0}, result["filled"])
        header, rows = self.inspect(result["files"][0]["path"])
        self.assertEqual(["A.esp", "WorldPatch.esp", "CellPatch.esp"], header["masters"])
        self.assertEqual({("WRLD", world_id), ("CELL", cell_id),
                          ("REFR", child_id)}, set(rows))
        self.assertEqual(z("New world"), rows["WRLD", world_id]["fields"][b"FULL"])
        self.assertEqual(z("New cell"), rows["CELL", cell_id]["fields"][b"FULL"])
        self.assertEqual(z("巢狀燈籠"), rows["REFR", child_id]["fields"][b"FULL"])
        self.assertFalse(rows["WRLD", world_id]["flags"] & 0x00040000)
        self.assertFalse(any(row["reason"].startswith("required parent loses")
                             for row in result["skipped"]["records"]))

    def _assert_second_build_preserves_source(self, *, winning_patch):
        # Two independent source strings: one top-level WEAP, one nested
        # INFO under a DIAL whose winning parent may come from W.
        dial, info, weapon = 0x02000900, 0x02000901, 0x02000902
        source = plugin_bytes([
            group("WEAP", record("WEAP", weapon, [
                sub("FULL", z("Steel Sword"))])),
            group("DIAL",
                  record("DIAL", dial, [sub("FULL", z("Original topic"))]) +
                  group(u32(dial), record("INFO", info, [
                      sub("NAM1", z("Welcome, traveller"))]), 7))],
            masters=["Skyrim.esm", "Update.esm"])
        self.install("Original", source, "Inigo.esp")
        enabled, plugins = ["Original"], ["Inigo.esp"]
        if winning_patch:
            # Inigo.esp masters Skyrim/Update, W masters Skyrim/Inigo:
            # appended W lands AFTER the source in the generated TES4 MASTs.
            winning = plugin_bytes([group("DIAL",
                record("DIAL", 0x01000900, [
                    sub("FULL", z("Winning topic")),
                    sub("BNAM", u32(0x02000333)),
                    sub("QNAM", u32(0x01000222))]))],
                masters=["Skyrim.esm", "Inigo.esp"])
            self.install("Patch", winning, "Inigo Official Patch SE.esp")
            enabled.append("Patch")
            plugins.append("Inigo Official Patch SE.esp")
        self.profile(enabled, plugins)
        dictionary = {"Steel Sword": "鋼劍", "Welcome, traveller": "歡迎，旅人"}
        first_scan = tr.scan_profile(self.ctx)
        first = tr.build_cht_fill(
            self.ctx, dictionary, self.base / "scratch-output" / tr.FILL_NAME,
            scan=first_scan)
        self.assertEqual((3, 2), (first["records"], first["strings"]))
        self.assertEqual(1, len(first["files"]))
        first_file = Path(first["files"][0]["path"])
        first_bytes = first_file.read_bytes()
        first_masters = tr.plugin_header(first_file)["masters"]
        self.assertEqual(
            ["Skyrim.esm", "Update.esm", "Inigo.esp"] +
            (["Inigo Official Patch SE.esp"] if winning_patch else []),
            first_masters)
        # Synthetic installation into a test-only MO2 root. Second scan
        # must treat these as generated Fill, not new independent evidence.
        installed = self.install(tr.FILL_MOD, first_bytes, first_file.name)
        self.profile([*enabled, tr.FILL_MOD], [*plugins, first_file.name])
        second_scan = tr.scan_profile(self.ctx)
        # Untranslated parent FULL can also be a refill candidate in the
        # control case; the dictionary has no entry for that field.
        self.assertLessEqual(
            {"Steel Sword", "Welcome, traveller"},
            {row["text"] for row in second_scan.refill_gaps})
        self.assertNotIn("Steel Sword", {row["text"] for row in second_scan.gaps})
        self.assertNotIn("Welcome, traveller",
                         {row["text"] for row in second_scan.gaps})
        self.assertGreaterEqual(len(second_scan.fill_source_positions), 2)
        self.assertEqual(
            self.mo2 / "mods/Original/Inigo.esp",
            second_scan.fill_record_winners["inigo.esp", 0x902])
        if winning_patch:
            self.assertEqual(
                self.mo2 / "mods/Patch/Inigo Official Patch SE.esp",
                second_scan.fill_record_winners["inigo.esp", 0x900])
            remaining = [gap for gap in second_scan.gaps
                         if gap["text"] == "Winning topic"]
            self.assertEqual(1, len(remaining))
            self.assertEqual("Patch", remaining[0]["mod"])
            self.assertEqual("Inigo Official Patch SE.esp",
                             remaining[0]["plugin"])
            self.assertEqual("EN", remaining[0]["class"])
            self.assertEqual(0, second_scan.report["overall"]["unresolved"])
        second_path = self.base / "second-build" / first_file.name
        second = tr.build_cht_fill(
            self.ctx, dictionary, second_path, scan=second_scan)
        self.assertEqual((first["records"], first["strings"]),
                         (second["records"], second["strings"]))
        self.assertEqual([], second["skipped"]["records"])
        self.assertEqual(1, len(second["files"]))
        self.assertEqual(first_bytes, Path(second["files"][0]["path"]).read_bytes())
        self.assertEqual(first_bytes, installed.read_bytes())
        # Translation coverage must not oscillate across repeated rebuilds.
        third_scan = tr.scan_profile(self.ctx, extra=[
            (first_file.name, second_path)])
        self.assertNotIn("Steel Sword", {row["text"] for row in third_scan.gaps})
        self.assertNotIn("Welcome, traveller",
                         {row["text"] for row in third_scan.gaps})
        if winning_patch:
            self.assertEqual(
                [("Winning topic", "Patch")],
                [(row["text"], row["mod"]) for row in third_scan.gaps
                 if row["text"] == "Winning topic"])
            self.assertEqual(0, third_scan.report["overall"]["unresolved"])

    def test_second_build_with_appended_winner_master_is_identical(self):
        self._assert_second_build_preserves_source(winning_patch=True)

    def test_second_build_without_winner_master_is_identical(self):
        self._assert_second_build_preserves_source(winning_patch=False)

    def test_signed_queue_bridge_verifies_prefix_with_appended_winning_master(self):
        source = {"name": "Inigo.esp", "mod": "Inigo", "path": self.base / "Inigo.esp",
                  "record": {"masters": ["Skyrim.esm", "Update.esm"],
                             "records": {("inigo.esp", 0x901)}}}
        extra = "Inigo Official Patch SE.esp"
        fill_name = "ModOps - CHT Fill - Inigo.esp"
        key = ("inigo.esp", 0x901)
        text = "A short synthetic dialogue."
        gap = {"surface": "plugin_text", "text": text, "mod": "Inigo",
               "class": "EN", "origin": "inigo.esp", "object_id": 0x901,
               "record": "INFO", "subrecord": "NAM1", "n": 0, "parsed": 0}
        identity = (text, "Inigo", "EN")
        for named in (True, False):
            name = fill_name if named else tr.FILL_NAME
            fill = {"name": name, "mod": tr.FILL_MOD, "path": self.base / name,
                    "record": {"masters": ["Skyrim.esm", "Update.esm",
                                            "Inigo.esp", extra],
                               "records": {key}}}
            with self.subTest(named=named):
                scan = SimpleNamespace(parsed=[source, fill], gaps=[gap],
                                       fill_source_positions={key: 0},
                                       record_winners={key: fill["path"]})
                self.assertTrue(tr._fill_source_prefix_matches(fill, source))
                verified, ambiguous = mt._verified_fill_identity_rows(
                    scan, {identity: []})
                where = (text, "EN", "INFO.NAM1 " + name)
                self.assertEqual(identity, verified[where])
                self.assertEqual(set(), ambiguous)
        forged = dict(fill)
        forged["name"] = "ModOps - CHT Fill - Other.esp"
        self.assertFalse(tr._fill_source_prefix_matches(forged, source))

    def test_wrld_rnam_malformed_and_ofst_fail_closed(self):
        world, cell = 0x800, 0x801
        src = plugin_bytes([group("WRLD",
            record("WRLD", world, [sub("FULL", z("Original world"))]) +
            group(u32(world), record("CELL", cell, [
                sub("FULL", z("Child cell")), sub("DATA", b"\x01\0")]), 1))])
        for kind, fields, reason in (
                ("length", [sub("RNAM", struct.pack("<hhI", 0, 0, 2) +
                                 struct.pack("<Ihh", 0x00000111, 1, 2))],
                 "winning parent malformed subrecord RNAM"),
                ("unknown", [sub("OFST", u32(0))],
                 "winning parent has unmapped subrecord OFST")):
            with self.subTest(kind=kind):
                winner = plugin_bytes([group("WRLD", record("WRLD",
                    0x00000800, fields))], masters=["A.esp"])
                self.install("A", src, "A.esp")
                self.install("Patch", winner, "Patch.esp")
                self.profile(["A", "Patch"], ["A.esp", "Patch.esp"])
                scan, result = self.fill({"Child cell": "子區域"})
                self.assertEqual(0, result["records"])
                self.assertEqual(set(), result["filled"])
                self.assertEqual(1, len(result["skipped"]["records"]))
                self.assertEqual(reason, result["skipped"]["records"][0]["reason"])

    def test_wrld_rnam_prelude_and_reference_array_remap(self):
        world, cell = 0x800, 0x801
        src = plugin_bytes([group("WRLD",
            record("WRLD", world, [sub("FULL", z("Old world"))]) +
            group(u32(world), record("CELL", cell, [
                sub("FULL", z("Place by world")),
                sub("DATA", b"\x01\0")]), 1))])
        # Single RNAM subrecord: <hhI> header then count x <Ihh>.
        # W index 1 is A, index 0 is Aux; both must be remapped.
        rnam_prelude = struct.pack("<hhI", -3, 7, 2)
        rnam_items = (struct.pack("<Ihh", 0x00000444, 4, 5) +
                      struct.pack("<Ihh", 0x01000333, -7, 8))
        win = plugin_bytes([group("WRLD", record("WRLD", 0x01000800, [
            sub("FULL", z("W world")),
            sub("RNAM", rnam_prelude + rnam_items)]))],
            masters=["Auxiliary.esm", "A.esp"])
        self.install("A", src, "A.esp")
        self.install("Aux", plugin_bytes([]), "Auxiliary.esm")
        self.install("W", win, "W.esp")
        self.profile(["A", "Aux", "W"], ["A.esp", "Auxiliary.esm", "W.esp"])
        _scan, result = self.fill({"Place by world": "世界裡的地點"})
        self.assertEqual((2, 1), (result["records"], result["strings"]))
        hdr, records = self.inspect(result["files"][0]["path"])
        self.assertEqual(["A.esp", "Auxiliary.esm", "W.esp"], hdr["masters"])
        self.assertEqual(z("W world"), records["WRLD", world]["fields"][b"FULL"])
        rnam = [value for kind, value in iter_subrecords(
            records["WRLD", world]["body"]) if kind == b"RNAM"]
        self.assertEqual([rnam_prelude +
                          struct.pack("<Ihh", 0x01000444, 4, 5) +
                          struct.pack("<Ihh", 0x00000333, -7, 8)], rnam)

    def test_missing_master_dependency_and_254_limit_are_fail_closed(self):
        for case in ("not-loaded", "full-master-cap"):
            with self.subTest(case=case):
                source = plugin_bytes([group("DIAL",
                    record("DIAL", 0x800, [sub("FULL", z("Topic"))]) +
                    group(u32(0x800), record("INFO", 0x801,
                        [sub("NAM1", z("One word"))]), 7))])
                winning = plugin_bytes([group("DIAL",
                    record("DIAL", 0x00000800, [sub("FULL", z("Won topic")),
                        sub("QNAM", u32(0x00000222))]))],
                    masters=["A.esp"])
                if case == "not-loaded":
                    # Winning DIAL depends on extra B.esm, but B.esm is
                    # deliberately missing from active load order.
                    winning = plugin_bytes([group("DIAL", record("DIAL", 0x00000800,
                        [sub("QNAM", u32(0x01000222))]))],
                        masters=["A.esp", "B.esm"])
                    source_masters = ()
                else:
                    source_masters = tuple(f"P{i:03}.esm" for i in range(253))
                    source = plugin_bytes([group("DIAL",
                        record("DIAL", 0xFD000800, [sub("FULL", z("Topic"))]) +
                        group(u32(0xFD000800), record("INFO", 0xFD000801,
                            [sub("NAM1", z("One word"))]), 7))],
                        masters=source_masters)
                    winning = plugin_bytes([group("DIAL",
                        record("DIAL", 0x00000800, [sub("QNAM", u32(0x00000222))]))],
                        masters=["A.esp"])
                self.install("A", source, "A.esp")
                self.install("W", winning, "W.esp")
                self.profile(["A", "W"], ["A.esp", "W.esp"])
                _scan, result = self.fill({"One word": "一個詞"})
                self.assertEqual([], result["files"])
                self.assertEqual(0, result["strings"])
                self.assertEqual(set(), result["filled"])
                self.assertEqual(1, len(result["skipped"]["records"]))
                message = result["skipped"]["records"][0]["reason"]
                self.assertIn("not in load order" if case == "not-loaded"
                              else "exceeds 254", message)


if __name__ == "__main__":
    unittest.main()
