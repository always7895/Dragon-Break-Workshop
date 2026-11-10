import copy
import struct
import unittest

from fixture import FakeMO2
from modops_sort import cht_new_unsafe_winners, cht_safe_priority
from test_smoke_translate import group, plugin_bytes, record, sub, z


def plugin(text, extra=False):
    records = record("WEAP", 0x800, [sub("FULL", z(text))])
    if extra:
        records += record("WEAP", 0x801, [sub("FULL", z(text))])
    return plugin_bytes([group("WEAP", records)])


class CHTPrioritySmoke(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())

    def pair(self, translated=None):
        self.mod("Base", {"Shared.esp": plugin("Iron Sword"), "meta.ini": "base"})
        self.mod("Translation", {"shared.ESP": translated or plugin("鐵劍"), "meta.ini": "translation"})

    def test_safe_promotion_uses_proposed_order_and_real_fit_evidence(self):
        self.pair()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+Translation\n+Base\n", encoding="utf-8")
        order = ["Base", "Translation"]
        entries = [self.entry("Base"), self.entry("Translation", requires=["base"])]
        original_entries = copy.deepcopy(entries)
        result, rows = cht_safe_priority(self.ctx, order, entries)
        self.assertEqual(["Translation", "Base"], result)
        self.assertEqual(["Base", "Translation"], order)
        self.assertEqual(original_entries, entries)
        self.assertEqual("+Translation\n+Base\n", profile.read_text(encoding="utf-8"))
        self.assertEqual(1, len(rows))
        row = rows[0]
        self.assertEqual(("Shared.esp", "Base", "Translation", "MATCH", False),
                         (row["plugin"], row["base_mod"], row["translation_mod"], row["fit"], row["wins"]))
        self.assertEqual((0, 1, "promoted", []),
                         (row["base_cht"], row["translation_cht"], row["status"], row["changed_paths"]))
        self.assertIn("BSA", row["reason"])

    def test_text_only_compressed_record_is_safe(self):
        def variant(text, compress):
            return plugin_bytes([group("WEAP", record("WEAP", 0x800,
                                [sub("FULL", z(text)), sub("DATA", b"\x01\x02")],
                                compress=compress))])
        self.mod("Base", {"Shared.esp": variant("Iron Sword", False)})
        self.mod("Translation", {"Shared.esp": variant("鐵劍", True)})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Translation", "Base"], result)
        self.assertEqual("promoted", rows[0]["status"])

    def test_other_known_inline_text_types_promote(self):
        def variant(text):
            groups = [group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))]))]
            for index, kind in enumerate(("ENCH", "AVIF", "LSCR", "RACE", "CLAS"), 0x801):
                groups.append(group(kind, record(kind, index,
                                    [sub("FULL", z(text)), sub("DESC", z(text))])))
            return plugin_bytes(groups)
        self.mod("Base", {"Shared.esp": variant("Iron Sword")})
        self.mod("Translation", {"Shared.esp": variant("鐵劍")})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Translation", "Base"], result)
        self.assertEqual("promoted", rows[0]["status"])

    def test_npc_rnam_reference_is_not_text(self):
        def variant(text, reference):
            return plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))])),
                group("NPC_", record("NPC_", 0x801, [sub("RNAM", struct.pack("<I", reference))])),
            ])
        self.mod("Base", {"Shared.esp": variant("Iron Sword", 0x800)})
        self.mod("Translation", {"Shared.esp": variant("鐵劍", 0x801)})
        result, _ = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)

    def test_printable_numbered_subrecord_is_still_ambiguous(self):
        def variant(text, numbered):
            return plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))])),
                group("QUST", record("QUST", 0x801, [sub("NNAM", numbered)])),
            ])
        self.mod("Base", {"Shared.esp": variant("Iron Sword", b"ABC\0")})
        self.mod("Translation", {"Shared.esp": variant("鐵劍", b"DEF\0")})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertEqual("UNKNOWN", rows[0]["fit"])
        self.assertIn("ambiguous", rows[0]["reason"])

    def test_binary_reference_change_in_compressed_unlisted_record_is_unsafe(self):
        def variant(text, reference):
            return plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("FULL", z(text))])),
                group("REFR", record("REFR", 0x801, [sub("RNAM", struct.pack("<I", reference))],
                                     compress=True)),
            ])
        self.mod("Base", {"Shared.esp": variant("Iron Sword", 0x800)})
        self.mod("Translation", {"Shared.esp": variant("鐵劍", 0x801)})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertNotEqual("MATCH", rows[0]["fit"])

    def test_reordered_masters_are_not_safe_even_with_matching_skeleton(self):
        def variant(text, masters):
            return plugin_bytes([group("WEAP", record("WEAP", 0x02000800,
                                [sub("FULL", z(text))]))], masters=masters)
        self.mod("Base", {"Shared.esp": variant("Iron Sword", ["A.esm", "B.esm"])})
        self.mod("Translation", {"Shared.esp": variant("鐵劍", ["B.esm", "A.esm"])})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertEqual("UNKNOWN", rows[0]["fit"])
        self.assertIn("master ordering", rows[0]["reason"])

    def test_generated_plugins_are_never_promoted(self):
        for name in ("DynDOLOD.esp", "Occlusion.esp"):
            with self.subTest(name=name):
                self.mod("Base", {name: plugin("Iron Sword")})
                self.mod("Translation", {name: plugin("鐵劍")})
                result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
                self.assertEqual(["Base", "Translation"], result)
                row = next(row for row in rows if row["plugin"] == name)
                self.assertEqual("blocked", row["status"])
                self.assertIn("load-order-generated", row["reason"])

    def test_collateral_loose_file_and_plugin_winners_block(self):
        self.pair()
        self.mod("Base", {"Scripts/Shared.pex": "base", "Other.esp": plugin("Other")})
        self.mod("Translation", {"scripts/shared.PEX": "translation", "other.ESP": plugin("Other")})
        original = ["Base", "Translation"]
        result, rows = cht_safe_priority(self.ctx, original, [])
        row = next(r for r in rows if r["plugin"].casefold() == "shared.esp")
        self.assertEqual(original, result)
        self.assertEqual("blocked", row["status"])
        self.assertEqual(["other.esp", "scripts/shared.pex"], row["changed_paths"])

    def test_nested_same_basename_is_not_the_target_plugin(self):
        self.pair()
        self.mod("Base", {"Nested/Shared.esp": "base"})
        self.mod("Translation", {"nested/shared.ESP": "translation"})
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertEqual("blocked", rows[0]["status"])
        self.assertEqual(["nested/shared.esp"], rows[0]["changed_paths"])

    def test_stale_is_not_promoted(self):
        self.pair(plugin("鐵劍", extra=True))
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertEqual("STALE", rows[0]["fit"])
        self.assertEqual("stale", rows[0]["status"])
        self.assertTrue(rows[0]["reasons"])

    def test_unknown_is_not_promoted(self):
        valid = record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])
        unresolved = record("WEAP", 0x02000801, [sub("FULL", z("鐵劍"))])
        self.pair(plugin_bytes([group("WEAP", valid + unresolved)]))
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], [])
        self.assertEqual(["Base", "Translation"], result)
        self.assertEqual("UNKNOWN", rows[0]["fit"])
        self.assertEqual("unknown", rows[0]["status"])
        self.assertTrue(rows[0]["reasons"])

    def test_baseline_reorder_cannot_newly_select_stale_translation(self):
        self.pair(plugin("鐵劍", extra=True))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+Base\n+Translation\n", encoding="utf-8")
        proposed = ["Translation", "Base"]
        _, rows = cht_safe_priority(self.ctx, proposed, [])
        unsafe = cht_new_unsafe_winners(self.ctx, proposed, (), rows)
        self.assertEqual(1, len(unsafe))
        self.assertEqual(("Shared.esp", "Base", "Translation", "STALE"),
                         tuple(unsafe[0][key] for key in ("plugin", "old_provider", "new_provider", "fit")))
        self.assertEqual(rows[0]["reasons"], unsafe[0]["reasons"])
        self.assertEqual("+Base\n+Translation\n", profile.read_text(encoding="utf-8"))
        self.assertEqual([], cht_new_unsafe_winners(self.ctx, proposed, ("Translation",), rows))

    def test_existing_stale_winner_is_allowed(self):
        self.pair(plugin("鐵劍", extra=True))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Translation\n+Base\n", encoding="utf-8")
        proposed = ["Translation", "Base"]
        _, rows = cht_safe_priority(self.ctx, proposed, [])
        self.assertEqual("STALE", rows[0]["fit"])
        self.assertEqual([], cht_new_unsafe_winners(self.ctx, proposed, (), rows))

    def test_unknown_new_winner_with_no_previous_plugin_is_unsafe(self):
        valid = record("WEAP", 0x800, [sub("FULL", z("鐵劍"))])
        unresolved = record("WEAP", 0x02000801, [sub("FULL", z("鐵劍"))])
        self.pair(plugin_bytes([group("WEAP", valid + unresolved)]))
        proposed = ["Translation", "Base"]
        _, rows = cht_safe_priority(self.ctx, proposed, [])
        unsafe = cht_new_unsafe_winners(self.ctx, proposed, (), rows)
        self.assertEqual(1, len(unsafe))
        self.assertEqual((None, "Translation", "UNKNOWN"),
                         (unsafe[0]["old_provider"], unsafe[0]["new_provider"], unsafe[0]["fit"]))
        self.assertTrue(unsafe[0]["reasons"])

    def test_constraints_and_disabled_entries(self):
        self.pair()
        self.mod("Disabled", {"Shared.esp": plugin("鐵劍", extra=True), "Scripts/X.pex": "disabled"})
        entries = [self.entry("Translation", requires=["Base"], dependencies=["Base"],
                              patch_for=["base"], after=["Base"], before=["Top"]),
                   self.entry("Top", requires=["Translation"])]
        order = ["Top", "Base", "Disabled", "Translation"]
        result, rows = cht_safe_priority(self.ctx, order, entries, disabled=("disabled",))
        self.assertEqual(["Top", "Translation", "Base", "Disabled"], result)
        self.assertEqual("promoted", rows[0]["status"])
        self.assertEqual("MATCH", rows[0]["fit"])
        entries.append(self.entry("Disabled", after=["Translation"]))
        result, rows = cht_safe_priority(self.ctx, order, entries, disabled=("Disabled",))
        self.assertEqual(order, result)
        self.assertEqual("blocked", rows[0]["status"])
        self.assertIn("priority constraints", rows[0]["reason"])

    def test_blocked_candidate_is_retried_after_later_safe_promotion(self):
        self.mod("Base B", {"B.esp": plugin("Iron Sword")})
        self.mod("Base A", {"A.esp": plugin("Iron Sword")})
        self.mod("Translation B", {"B.esp": plugin("鐵劍")})
        self.mod("Translation A", {"A.esp": plugin("鐵劍")})
        order = ["Base B", "Base A", "Translation B", "Translation A"]
        entries = [self.entry("Translation B", requires=["Translation A"])]
        result, rows = cht_safe_priority(self.ctx, order, entries)
        self.assertEqual(["Translation B", "Base B", "Translation A", "Base A"], result)
        self.assertEqual(["A.esp", "B.esp"], [row["plugin"] for row in rows])
        self.assertEqual(["promoted", "promoted"], [row["status"] for row in rows])
        self.assertEqual([[], []], [row["changed_paths"] for row in rows])

    def test_retry_after_shared_provider_resolves_collateral_plugin(self):
        self.mod("Base A", {"A.esp": plugin("Iron Sword")})
        self.mod("Base B", {"B.esp": plugin("Iron Sword")})
        self.mod("Translation", {"A.esp": plugin("鐵劍"), "B.esp": plugin("鐵劍")})
        result, rows = cht_safe_priority(
            self.ctx, ["Base A", "Base B", "Translation"], [])
        self.assertEqual(["Translation", "Base A", "Base B"], result)
        self.assertEqual(["A.esp", "B.esp"], [row["plugin"] for row in rows])
        self.assertEqual(["promoted", "promoted"], [row["status"] for row in rows])
        self.assertEqual([[], []], [row["changed_paths"] for row in rows])

    def test_existing_matching_winner_is_never_displaced(self):
        self.pair()
        self.mod("Winner", {"SHARED.esp": plugin("鐵劍")})
        order = ["Winner", "Base", "Translation"]
        result, rows = cht_safe_priority(self.ctx, order, [])
        self.assertEqual(order, result)
        by_provider = {row["translation_mod"]: row for row in rows}
        self.assertEqual("already_wins", by_provider["Winner"]["status"])
        self.assertEqual("existing_match_wins", by_provider["Translation"]["status"])

    def test_catalogue_translation_with_zero_cht_is_compared_to_other_copy(self):
        self.mod("Base", {"Shared.esp": plugin("Iron Sword")})
        self.mod("Translation", {"Shared.esp": plugin("Iron Sword")})
        entries = [self.entry("Base"), self.entry("Translation", kind="translation")]
        result, rows = cht_safe_priority(self.ctx, ["Base", "Translation"], entries)
        self.assertEqual(["Translation", "Base"], result)
        self.assertEqual(1, len(rows))
        self.assertEqual(("Base", "Translation", 0, 0, "MATCH", "promoted"),
                         tuple(rows[0][key] for key in
                               ("base_mod", "translation_mod", "base_cht", "translation_cht", "fit", "status")))

    def test_inferred_zero_cht_matching_winner_is_not_displaced(self):
        self.mod("Base", {"Shared.esp": plugin("Iron Sword")})
        self.mod("Zero CHT", {"Shared.esp": plugin("Iron Sword")})
        self.mod("Rich CHT", {"Shared.esp": plugin("鐵劍")})
        order = ["Zero CHT", "Base", "Rich CHT"]
        entries = [self.entry(name) for name in order]
        result, rows = cht_safe_priority(self.ctx, order, entries)
        self.assertEqual(order, result)
        by_provider = {row["translation_mod"]: row for row in rows}
        self.assertEqual(("MATCH", 0, "already_wins"),
                         (by_provider["Zero CHT"]["fit"], by_provider["Zero CHT"]["translation_cht"],
                          by_provider["Zero CHT"]["status"]))
        self.assertEqual("existing_match_wins", by_provider["Rich CHT"]["status"])

    def test_game_data_translation_is_never_moved(self):
        (self.game / "Data" / "Shared.esp").write_bytes(plugin("鐵劍"))
        self.mod("Base", {"Shared.esp": plugin("Iron Sword")})
        result, rows = cht_safe_priority(self.ctx, ["Base"], [])
        self.assertEqual(["Base"], result)
        self.assertEqual("(game Data)", rows[0]["translation_mod"])
        self.assertEqual("blocked", rows[0]["status"])

    def test_game_data_base_is_available_to_fit(self):
        (self.game / "Data" / "Shared.esp").write_bytes(plugin("Iron Sword"))
        self.mod("Translation", {"Shared.esp": plugin("鐵劍")})
        result, rows = cht_safe_priority(self.ctx, ["Translation"], [])
        self.assertEqual(["Translation"], result)
        self.assertEqual(("(game Data)", "MATCH", "already_wins"),
                         (rows[0]["base_mod"], rows[0]["fit"], rows[0]["status"]))


if __name__ == "__main__":
    unittest.main()
