import unittest
from fixture import FakeMO2, modops
import modops_repair
from modops_sort import repair_lowest_priority

REPAIR = modops_repair.REPAIR_MOD


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class RepairSmoke(FakeMO2, unittest.TestCase):
    def mods(self, *names):
        for n in names:
            (self.mo2 / "mods" / n).mkdir(exist_ok=True)
        return [self.mo2 / "mods" / n for n in names]

    def setUp(self):
        super().setUp()
        self.real, self.repair = self.mods("Real Hair", REPAIR)
        put(self.repair, "textures/a/hair.dds", b"repair")
        put(self.repair, "textures/a/only.dds", b"only")
        put(self.real, "Textures/A/Hair.dds", b"real")

    def test_overlap_dropped_missing_kept(self):
        out = modops_repair.prune(self.mo2, ["Real Hair", REPAIR])
        self.assertEqual("PRUNED", out["status"])
        self.assertFalse((self.repair / "textures/a/hair.dds").exists())
        self.assertTrue((self.repair / "textures/a/only.dds").exists())
        self.assertEqual("CURRENT", modops_repair.prune(self.mo2, ["Real Hair", REPAIR])["status"])

    def test_plan_reports_hash_difference(self):
        row = modops_repair.plan(self.mo2, ["Real Hair", REPAIR])["drop"][0]
        self.assertEqual(("Real Hair", False), (row["provider"], row["same_hash"]))

    def test_rebuild_when_mods_change(self):
        modops_repair.prune(self.mo2, ["Real Hair", REPAIR])
        (self.real / "Textures/A/Hair.dds").unlink()
        out = modops_repair.prune(self.mo2, ["Real Hair", REPAIR])
        self.assertEqual("PRUNED", out["status"])
        self.assertEqual(b"repair", (self.repair / "textures/a/hair.dds").read_bytes())

    def _bsa_case(self, plugins="", ini=""):
        from unittest import mock
        prof = self.ctx.profile_dir
        prof.mkdir(parents=True, exist_ok=True)
        (prof / "plugins.txt").write_text(plugins, encoding="utf-8")
        (prof / "Skyrim.ini").write_text(ini, encoding="utf-8")
        put(self.real, "Real.bsa", b"")
        with mock.patch.object(modops_repair, "_bsa_paths", return_value={"textures/a/only.dds"}):
            modops_repair.prune(self.mo2, ["Real Hair", REPAIR], profile_dir=prof)
        return (self.repair / "textures/a/only.dds").exists()

    def test_bsa_not_loaded_keeps_file(self):
        self.assertTrue(self._bsa_case(plugins="*Other.esp\n"))

    def test_bsa_loaded_by_active_plugin_counts(self):
        self.assertFalse(self._bsa_case(plugins="*Real.esp\n"))

    def test_bsa_inactive_plugin_does_not_count(self):
        self.assertTrue(self._bsa_case(plugins="Real.esp\n"))

    def test_bsa_listed_in_ini_counts(self):
        self.assertFalse(self._bsa_case(ini="[Archive]\nsResourceArchiveList2=Foo.bsa, Real.bsa\n"))

    def test_deep_file_loss_detected_with_same_folder_mtime(self):
        import os
        put(self.real, "Textures/Deep/x/y/z.dds", b"1")
        put(self.repair, "textures/deep/x/y/z.dds", b"r")
        mods = ["Real Hair", REPAIR]
        modops_repair.prune(self.mo2, mods)
        stamp = (self.real).stat().st_mtime_ns
        (self.real / "Textures/Deep/x/y/z.dds").unlink()
        os.utime(self.real, ns=(stamp, stamp))
        out = modops_repair.prune(self.mo2, mods)
        self.assertEqual("PRUNED", out["status"])
        self.assertEqual(b"r", (self.repair / "textures/deep/x/y/z.dds").read_bytes())

    def test_disabled_repair_is_not_pruned(self):
        self.assertEqual("DISABLED", modops_repair.prune(self.mo2, ["Real Hair"])["status"])
        self.assertTrue((self.repair / "textures/a/hair.dds").exists())

    def test_sorts_lowest(self):
        self.assertEqual(["A", "B", REPAIR.lower()], repair_lowest_priority([REPAIR.lower(), "A", "B"]))
        self.assertEqual(["A", "B", REPAIR], repair_lowest_priority([REPAIR, "A", "B"]))
        self.assertEqual(["A"], repair_lowest_priority(["A"]))

    def test_write_profile_puts_repair_last(self):
        entries = [self.entry("Real Hair", priority=5), self.entry(REPAIR, priority=900, kind="local")]
        modops.write_profile(self.ctx, entries)
        rows = [l[1:].strip() for l in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
                if l[:1] in "+-" and l[1:].strip() in ("Real Hair", REPAIR)]
        self.assertEqual(["Real Hair", REPAIR], rows)
        self.assertFalse((self.repair / "textures/a/hair.dds").exists())


if __name__ == "__main__":
    unittest.main()
