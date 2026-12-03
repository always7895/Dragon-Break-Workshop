"""P3-T12b-0: pure conflict rules (modops_conflict_rules) and masterlist cleaning readers."""
import tempfile, unittest, zlib
from pathlib import Path
import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
import modops_conflict_rules as R

POS, HOLDERS = {"base": 0, "a": 1, "b": 2, "c": 3, "d": 4}, ["base", "a", "b", "c", "d"]
masters = lambda **kw: {k: frozenset(v) for k, v in kw.items()}

class BaseDefinition(unittest.TestCase):
    def test_base_and_untagged_kind(self):
        m = masters(a={"base"}, b={"base", "a"}, c={"base"}, d={"base", "a", "c"})
        self.assertEqual(("c", "a", "base", "a", "base"),
                         (R.base_plugin("d", HOLDERS, m, POS), R.base_plugin("b", HOLDERS, m, POS), R.base_plugin("c", HOLDERS, m, POS),
                          R.base_plugin("c", HOLDERS, masters(c={"base", "a", "d"}), POS), R.base_plugin("c", HOLDERS, masters(c=set()), POS)))
        for a, b, kw, exp in (((1,), (1,), {}, "A"), ((2,), (1,), {}, "B"), (None, None, {}, "A"), (None, (1,), {}, "B"), (1, 2, {"equal": lambda x, y: True}, "A")):
            self.assertEqual(exp, R.untagged_kind(a, b, **kw))

class RuleA(unittest.TestCase):
    def test_resolve_a_cases(self):
        for name, losers, m, loser, skipped, reason, logged, sup in (
            ("winner_masters", ["b"], masters(d={"base", "b"}), None, ("b",), "WINNER_MASTERS_ALL", False, ()),
            ("skipped_no_block", ["a", "b"], masters(d={"base", "b"}), "a", ("b",), "SINGLE_LOSER", False, ()),
            ("last_logged", ["b", "c"], masters(d={"base"}, b={"base"}, c={"base"}), "c", (), "UNRELATED_LAST_IN_LOAD_ORDER", True, ("b",)),
            ("mastering_loser", ["b", "c"], masters(d={"base"}, c={"base", "b"}), "c", (), "MASTERING_LOSER_WINS", False, ("b",)),
        ):
            with self.subTest(name=name):
                res = R.resolve_a("d", losers, m, POS)
                self.assertEqual((loser, skipped, reason, logged, sup), (res.loser, res.skipped, res.reason, res.logged, res.superseded))
        res2 = R.resolve_a("d", ["a", "b", "c"], masters(d={"base"}, b={"base", "a"}), POS)
        self.assertEqual(("c", True, {"a", "b"}), (res2.loser, res2.logged, set(res2.superseded)))
    def test_rule_a_same_value_candidates_are_not_logged(self):
        m = masters(d={"base"}, b={"base"}, c={"base"})
        res = R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "v"})
        self.assertTrue((res.loser, res.logged) == ("c", False) and R.resolve_a("d", ["b", "c"], m, POS, {"b": "v", "c": "w"}).logged)

class GroupClassification(unittest.TestCase):
    ROW_TAG, ROW_PLAIN = {"tagged": True, "tag_whitelisted": True}, {"tagged": False, "pure_add": False}
    def classify(self, sub, kind, rows, m=None, rtype="NPC_", **kw):
        return R.classify_group(rtype, sub, "d", kind, rows, m or masters(d={"base"}), POS, **kw)
    def test_classification_rules(self):
        row = {"tagged": False, "pure_add": True}
        out = self.classify("KWDA", "A", {"b": dict(self.ROW_PLAIN), "c": dict(self.ROW_PLAIN)}, masters(d={"base"}), rtype="ARMO")
        self.assertEqual(((R.KEPT, "WINNER_MASTERS_LOSER"), (R.FORWARD_TAGGED, "TAG"), (R.NEEDS_PATCH, "TAG_GROUP_DEFERRED"),
                          (R.FORWARD_A, "UNRELATED_LAST_IN_LOAD_ORDER"), (R.KEPT, "SUPERSEDED_BY_OTHER_LOSER"),
                          (R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED"), (R.FORWARD_A, "B_PURE_ADDITION"),
                          (R.NEEDS_PATCH, "B_BOTH_CHANGED"), (R.NEEDS_PATCH, "B_BOTH_CHANGED"), (R.NEEDS_PATCH, "VMAD_REPORT_ONLY")),
                         (self.classify("KWDA", "A", {"b": dict(self.ROW_TAG)}, masters(d={"base", "b"}), rtype="ARMO")["b"],
                          self.classify("KWDA", "B", {"b": dict(self.ROW_TAG)}, rtype="ARMO")["b"],
                          self.classify("DNAM", "B", {"b": {"tagged": True, "tag_whitelisted": False}})["b"],
                          out["c"], out["b"], self.classify("DNAM", "A", {"b": dict(self.ROW_PLAIN)})["b"],
                          self.classify("KWDA", "B", {"b": row}, rtype="ARMO")["b"],
                          self.classify("DATA", "B", {"b": row}, rtype="ARMO", group_whitelisted=True)["b"],
                          self.classify("KWDA", "B", {"b": dict(self.ROW_PLAIN)}, rtype="ARMO")["b"],
                          self.classify("VMAD", "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)["b"]))
        for sub in ("FULL", "DESC"):
            self.assertEqual((R.KEPT, "NAMES_TEXT_WITHOUT_TAG"), self.classify(sub, "A", {"b": dict(self.ROW_PLAIN)}, group_whitelisted=True)["b"])
    def test_whitelist_and_partial_tag_invariants(self):
        for rtype, sub, exp in (("ARMO", "KWDA", True), ("CELL", "XCLR", True), ("CELL", "XCCM", True), ("CELL", "XCLL", True), ("CELL", "LTMP", True),
                                ("CELL", "DATA", False), ("CELL", "XCLW", False), ("CELL", "XCWT", False), ("NPC_", "DNAM", False), ("NPC_", "~FLAGS", False)):
            self.assertEqual(exp, R.whitelisted(rtype, sub), (rtype, sub))
        self.assertTrue(not R.whitelisted("CELL", "XCCM", ["Keywords"]) and "C.Water" not in R.WHITELIST_TAGS and "C.Light" in R.WHITELIST_TAGS)
        for tag in R.WHITELIST_TAGS:
            self.assertIn(bt.TAG_FACTS[tag]["phase1"], ("SAFE", "SAFE_IF"), tag)
            if bt.TAG_FACTS[tag]["partial_subrecord"]:
                whole = R.PARTIAL_TAG_WHOLE_SUBRECORDS[tag]
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for rtype in types:
                        for sub in subs: self.assertEqual(sub in whole, R.whitelisted(rtype, sub, [tag]), (tag, rtype, sub))
        allowed, seen = {("CELL", n) for names in R.PARTIAL_TAG_WHOLE_SUBRECORDS.values() for n in names}, 0
        for tag, rows in bt.TAG_COVERAGE.items():
            if not bt.TAG_FACTS[tag]["partial_subrecord"]: continue
            for types, subs in rows:
                self.assertTrue(types is not None and subs is not None, tag)
                for rtype in types:
                    for sub in subs:
                        seen += 1
                        self.assertEqual((rtype, sub) in allowed, R.whitelisted(rtype, sub), (tag, rtype, sub))
        self.assertGreater(seen, 100)
    def test_deletion_pure_addition_and_record_class(self):
        pos, m1, m2 = {"base": 0, "a": 1, "b": 2}, masters(b={"base"}, a={"base"}), masters(b={"base", "a"})
        self.assertEqual(("FINAL", ("MASKED_REORDERABLE", ["a"]), "MASKED_STABLE", "NONE", R.FORWARD_A, R.FORWARD_TAGGED, R.NEEDS_PATCH, R.KEPT),
                         (R.deletion_status([("base", False), ("a", True), ("b", True)], m1, pos)[0],
                          R.deletion_status([("base", False), ("a", True), ("b", False)], m1, pos),
                          R.deletion_status([("base", False), ("a", True), ("b", False)], m2, pos)[0],
                          R.deletion_status([("base", False), ("b", False)], m2, pos)[0],
                          R.record_class([R.KEPT, R.FORWARD_A]), R.record_class([R.FORWARD_A, R.FORWARD_TAGGED]),
                          R.record_class([R.KEPT, R.NEEDS_PATCH, R.FORWARD_TAGGED]), R.record_class([])))
        self.assertTrue(R.pure_addition({1, 2}, {1}, {1}) and not R.pure_addition({1, 2}, {1}, {1, 2}) and not R.pure_addition({2}, {1}, {1}) and not R.pure_addition({1}, {1}, {1}))

class CleaningReaders(unittest.TestCase):
    YAML = ("prelude:\n  common:\n    - &quickClean\n      util: '[SSEEdit](https://example.invalid/164)'\n"
            "plugins:\n  - name: 'Dirty.esp'\n    dirty:\n      - <<: *quickClean\n        crc: 0x0000ABCD\n        itm: 5\n        udr: 2\n        nav: 1\n"
            "      - {crc: 0xDEADBEEF, util: 'other'}\n    clean:\n      - {crc: 0x00001234, util: 'SSEEdit v4.1'}\n"
            "  - name: 'cc[a-z]{3}sse\\d{3}-.+\\.esl'\n    clean:\n      - crc: 0x0000ABCD\n")
    def test_cleaning_entries_status_and_crc(self):
        ml = bt.Masterlist(bt.parse_yaml(self.YAML))
        info = bt.cleaning_entries(ml, "dirty.esp")
        self.assertEqual(([0xABCD, 0xDEADBEEF], (5, 2, 1, 0), [0x1234], [0xABCD], 255, 0xABCD1234, None),
                         ([r["crc"] for r in info["dirty"]], (info["dirty"][0]["itm"], info["dirty"][0]["udr"], info["dirty"][0]["nav"], info["dirty"][1]["itm"]),
                          [r["crc"] for r in info["clean"]], [r["crc"] for r in bt.cleaning_entries(ml, "ccabcsse001-thing.esl")["clean"]],
                          bt._crc_value("0x00FF"), bt._crc_value("ABCD1234"), bt._crc_value("zz")))
        self.assertIn("SSEEdit", info["dirty"][0]["util"])
        for plug, crc, exp in (("Dirty.esp", 0xABCD, "dirty"), ("Dirty.esp", 0x1234, "clean"), ("Dirty.esp", 0x1, "unknown"), ("Other.esp", 0xABCD, "unknown")):
            self.assertEqual(exp, bt.cleaning_status(ml, plug, crc)[0])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.bin"
            p.write_bytes(b"hello world" * 1000)
            self.assertEqual(zlib.crc32(b"hello world" * 1000) & 0xFFFFFFFF, bt.file_crc32(p))

if __name__ == "__main__":
    unittest.main()
