"""P3-T12b-0: pure conflict rules (modops_conflict_rules) and masterlist cleaning readers."""
import tempfile
import unittest
import zlib
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
import modops_conflict_rules as R

# load order: base, a, b, c, d
POS = {"base": 0, "a": 1, "b": 2, "c": 3, "d": 4}
HOLDERS = ["base", "a", "b", "c", "d"]


def masters(**kw):
    return {k: frozenset(v) for k, v in kw.items()}


class BaseDefinition(unittest.TestCase):
    def test_base_is_latest_holder_in_own_master_set(self):
        m = masters(a={"base"}, b={"base", "a"}, c={"base"}, d={"base", "a", "c"})
        self.assertEqual(R.base_plugin("d", HOLDERS, m, POS), "c")
        self.assertEqual(R.base_plugin("b", HOLDERS, m, POS), "a")
        self.assertEqual(R.base_plugin("c", HOLDERS, m, POS), "base")

    def test_base_ignores_holders_not_mastered_or_later(self):
        m = masters(c={"base", "a", "d"})  # d is later: never a base of c
        self.assertEqual(R.base_plugin("c", HOLDERS, m, POS), "a")
        self.assertEqual(R.base_plugin("c", HOLDERS, masters(c=set()), POS), "base")

    def test_kind_a_when_winner_group_equals_its_base(self):
        self.assertEqual(R.untagged_kind((1,), (1,)), "A")
        self.assertEqual(R.untagged_kind((2,), (1,)), "B")
        self.assertEqual(R.untagged_kind(None, None), "A")
        self.assertEqual(R.untagged_kind(None, (1,)), "B")
        self.assertEqual(R.untagged_kind(1, 2, equal=lambda x, y: True), "A")


class RuleA(unittest.TestCase):
    def test_winner_masters_loser_is_skipped(self):
        m = masters(d={"base", "b"})
        res = R.resolve_a("d", ["b"], m, POS)
        self.assertIsNone(res.loser)
        self.assertEqual(res.skipped, ("b",))
        self.assertEqual(res.reason, "WINNER_MASTERS_ALL")

    def test_skipped_loser_does_not_block_others(self):
        m = masters(d={"base", "b"})
        res = R.resolve_a("d", ["a", "b"], m, POS)
        self.assertEqual(res.loser, "a")
        self.assertEqual(res.skipped, ("b",))
        self.assertEqual(res.reason, "SINGLE_LOSER")
        self.assertFalse(res.logged)

    def test_last_in_load_order_wins_and_is_logged(self):
        m = masters(d={"base"}, b={"base"}, c={"base"})
        res = R.resolve_a("d", ["b", "c"], m, POS)
        self.assertEqual(res.loser, "c")
        self.assertTrue(res.logged)
        self.assertEqual(res.reason, "UNRELATED_LAST_IN_LOAD_ORDER")
        self.assertEqual(res.superseded, ("b",))

    def test_mastering_loser_wins_over_its_master(self):
        m = masters(d={"base"}, c={"base", "b"})
        res = R.resolve_a("d", ["b", "c"], m, POS)
        self.assertEqual(res.loser, "c")
        self.assertFalse(res.logged)
        self.assertEqual(res.reason, "MASTERING_LOSER_WINS")

    def test_mastering_pair_plus_unrelated_loser(self):
        m = masters(d={"base"}, b={"base", "a"})
        res = R.resolve_a("d", ["a", "b", "c"], m, POS)
        self.assertEqual(res.loser, "c")  # a is dropped for b, then c is last
        self.assertTrue(res.logged)
        self.assertEqual(set(res.superseded), {"a", "b"})


class GroupClassification(unittest.TestCase):
    ROW_TAG = {"tagged": True, "tag_whitelisted": True}
    ROW_PLAIN = {"tagged": False, "pure_add": False}

    def classify(self, sub, kind, rows, m=None, rtype="NPC_", **kw):
        return R.classify_group(rtype, sub, "d", kind, rows, m or masters(d={"base"}), POS, **kw)

    def test_winner_masters_loser_is_kept_even_when_tagged(self):
        out = self.classify("KWDA", "A", {"b": dict(self.ROW_TAG)}, masters(d={"base", "b"}), rtype="ARMO")
        self.assertEqual(out["b"], (R.KEPT, "WINNER_MASTERS_LOSER"))

    def test_tagged_whitelisted_forwards_else_needs_patch(self):
        out = self.classify("KWDA", "B", {"b": dict(self.ROW_TAG)}, rtype="ARMO")
        self.assertEqual(out["b"], (R.FORWARD_TAGGED, "TAG"))
        out = self.classify("DNAM", "B", {"b": {"tagged": True, "tag_whitelisted": False}})
        self.assertEqual(out["b"], (R.NEEDS_PATCH, "TAG_GROUP_DEFERRED"))

    def test_untagged_a_whitelisted_forwards_last_loser(self):
        rows = {"b": dict(self.ROW_PLAIN), "c": dict(self.ROW_PLAIN)}
        out = self.classify("KWDA", "A", rows, masters(d={"base"}), rtype="ARMO")
        self.assertEqual(out["c"], (R.FORWARD_A, "UNRELATED_LAST_IN_LOAD_ORDER"))
        self.assertEqual(out["b"], (R.KEPT, "SUPERSEDED_BY_OTHER_LOSER"))

    def test_untagged_a_outside_whitelist_needs_patch(self):
        out = self.classify("DNAM", "A", {"b": dict(self.ROW_PLAIN)})
        self.assertEqual(out["b"], (R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED"))

    def test_untagged_b_pure_addition_forwards_only_on_set_groups(self):
        row = {"tagged": False, "pure_add": True}
        out = self.classify("KWDA", "B", {"b": row}, rtype="ARMO")
        self.assertEqual(out["b"], (R.FORWARD_A, "B_PURE_ADDITION"))
        out = self.classify("DATA", "B", {"b": row}, rtype="ARMO", group_whitelisted=True)
        self.assertEqual(out["b"], (R.NEEDS_PATCH, "B_BOTH_CHANGED"))
        out = self.classify("KWDA", "B", {"b": dict(self.ROW_PLAIN)}, rtype="ARMO")
        self.assertEqual(out["b"], (R.NEEDS_PATCH, "B_BOTH_CHANGED"))

    def test_names_text_without_tag_never_forwarded_and_vmad_report_only(self):
        for sub in ("FULL", "DESC"):
            out = self.classify(sub, "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)
            self.assertEqual(out["b"], (R.KEPT, "NAMES_TEXT_WITHOUT_TAG"))
        out = self.classify("VMAD", "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)
        self.assertEqual(out["b"], (R.NEEDS_PATCH, "VMAD_REPORT_ONLY"))

    def test_whitelist_membership(self):
        self.assertTrue(R.whitelisted("ARMO", "KWDA"))
        self.assertTrue(R.whitelisted("CELL", "XCLR"))
        self.assertTrue(R.whitelisted("CELL", "XCCM"))   # C.Climate contributes XCCM only
        self.assertTrue(R.whitelisted("CELL", "XCLL"))   # C.Light is verified SAFE
        self.assertTrue(R.whitelisted("CELL", "LTMP"))
        self.assertFalse(R.whitelisted("CELL", "DATA"))  # never forwarded whole
        self.assertFalse(R.whitelisted("CELL", "XCLW"))  # C.Water is UNSAFE
        self.assertFalse(R.whitelisted("CELL", "XCWT"))
        self.assertFalse(R.whitelisted("NPC_", "DNAM"))
        self.assertFalse(R.whitelisted("NPC_", "~FLAGS"))
        self.assertFalse(R.whitelisted("CELL", "XCCM", ["Keywords"]))  # limited to the held tags

    def test_every_whitelisted_tag_is_safe_or_safe_if(self):
        self.assertNotIn("C.Water", R.WHITELIST_TAGS)
        self.assertIn("C.Light", R.WHITELIST_TAGS)
        for tag in R.WHITELIST_TAGS:
            self.assertIn(bt.TAG_FACTS[tag]["phase1"], ("SAFE", "SAFE_IF"), tag)

    def test_no_whitelisted_subrecord_is_partly_carried(self):
        for tag in R.WHITELIST_TAGS:
            if not bt.TAG_FACTS[tag]["partial_subrecord"]:
                continue
            whole = R.PARTIAL_TAG_WHOLE_SUBRECORDS[tag]
            for types, subs in bt.TAG_COVERAGE[tag]:
                for rtype in types:
                    for sub in subs:
                        self.assertEqual(R.whitelisted(rtype, sub, [tag]), sub in whole, (tag, rtype, sub))

    def test_default_call_never_whitelists_a_partly_carried_subrecord(self):
        """P3-T12b-5: with all tags considered, every pair that any partial tag covers is blocked,
        except the one whole subrecord a partial tag is allowed to carry (C.Climate XCCM)."""
        allowed = {("CELL", name) for tag, names in R.PARTIAL_TAG_WHOLE_SUBRECORDS.items() for name in names}
        seen = 0
        for tag, rows in bt.TAG_COVERAGE.items():
            if not bt.TAG_FACTS[tag]["partial_subrecord"]:
                continue
            for types, subs in rows:
                self.assertIsNotNone(types, tag)
                self.assertIsNotNone(subs, tag)
                for rtype in types:
                    for sub in subs:
                        seen += 1
                        if (rtype, sub) in allowed:
                            self.assertTrue(R.whitelisted(rtype, sub), (tag, rtype, sub))
                        else:
                            self.assertFalse(R.whitelisted(rtype, sub), (tag, rtype, sub))
        self.assertGreater(seen, 100)

    def test_rule_a_same_value_candidates_are_not_logged(self):
        m = masters(d={"base"}, b={"base"}, c={"base"})
        res = R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "v"})
        self.assertEqual(res.loser, "c")
        self.assertFalse(res.logged)
        res = R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "w"})
        self.assertTrue(res.logged)

    def test_deletion_status(self):
        pos = {"base": 0, "a": 1, "b": 2}
        m = masters(b={"base"}, a={"base"})
        self.assertEqual(R.deletion_status([("base", False), ("a", True), ("b", True)], m, pos)[0], "FINAL")
        self.assertEqual(R.deletion_status([("base", False), ("a", True), ("b", False)], m, pos),
                         ("MASKED_REORDERABLE", ["a"]))
        m = masters(b={"base", "a"})
        self.assertEqual(R.deletion_status([("base", False), ("a", True), ("b", False)], m, pos)[0],
                         "MASKED_STABLE")
        self.assertEqual(R.deletion_status([("base", False), ("b", False)], m, pos)[0], "NONE")

    def test_pure_addition(self):
        self.assertTrue(R.pure_addition({1, 2}, {1}, {1}))
        self.assertFalse(R.pure_addition({1, 2}, {1}, {1, 2}))   # winner already has it
        self.assertFalse(R.pure_addition({2}, {1}, {1}))         # removal
        self.assertFalse(R.pure_addition({1}, {1}, {1}))         # no change

    def test_record_class_precedence_and_sum(self):
        self.assertEqual(R.record_class([R.KEPT, R.FORWARD_A]), R.FORWARD_A)
        self.assertEqual(R.record_class([R.FORWARD_A, R.FORWARD_TAGGED]), R.FORWARD_TAGGED)
        self.assertEqual(R.record_class([R.KEPT, R.NEEDS_PATCH, R.FORWARD_TAGGED]), R.NEEDS_PATCH)
        self.assertEqual(R.record_class([]), R.KEPT)


class CleaningReaders(unittest.TestCase):
    YAML = """\
prelude:
  common:
    - &quickClean
      util: '[SSEEdit](https://example.invalid/164)'
plugins:
  - name: 'Dirty.esp'
    dirty:
      - <<: *quickClean
        crc: 0x0000ABCD
        itm: 5
        udr: 2
        nav: 1
      - crc: 0xDEADBEEF
        util: 'other'
    clean:
      - crc: 0x00001234
        util: 'SSEEdit v4.1'
  - name: 'cc[a-z]{3}sse\\d{3}-.+\\.esl'
    clean:
      - crc: 0x0000ABCD
"""

    def setUp(self):
        self.ml = bt.Masterlist(bt.parse_yaml(self.YAML))

    def test_entries_parse_crc_counts_and_merge(self):
        info = bt.cleaning_entries(self.ml, "dirty.esp")
        self.assertEqual([r["crc"] for r in info["dirty"]], [0xABCD, 0xDEADBEEF])
        self.assertEqual((info["dirty"][0]["itm"], info["dirty"][0]["udr"], info["dirty"][0]["nav"]), (5, 2, 1))
        self.assertIn("SSEEdit", info["dirty"][0]["util"])  # alias merge kept the util
        self.assertEqual(info["dirty"][1]["itm"], 0)
        self.assertEqual([r["crc"] for r in info["clean"]], [0x1234])

    def test_regex_entry_applies(self):
        info = bt.cleaning_entries(self.ml, "ccabcsse001-thing.esl")
        self.assertEqual([r["crc"] for r in info["clean"]], [0xABCD])

    def test_status_matches_crc(self):
        self.assertEqual(bt.cleaning_status(self.ml, "Dirty.esp", 0xABCD)[0], "dirty")
        self.assertEqual(bt.cleaning_status(self.ml, "Dirty.esp", 0x1234)[0], "clean")
        self.assertEqual(bt.cleaning_status(self.ml, "Dirty.esp", 0x1)[0], "unknown")
        self.assertEqual(bt.cleaning_status(self.ml, "Other.esp", 0xABCD)[0], "unknown")

    def test_crc_values_and_file_crc(self):
        self.assertEqual(bt._crc_value("0x00FF"), 255)
        self.assertEqual(bt._crc_value("ABCD1234"), 0xABCD1234)
        self.assertIsNone(bt._crc_value("zz"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.bin"
            path.write_bytes(b"hello world" * 1000)
            self.assertEqual(bt.file_crc32(path), zlib.crc32(b"hello world" * 1000) & 0xffffffff)


if __name__ == "__main__":
    unittest.main()
