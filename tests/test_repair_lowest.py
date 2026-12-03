import os
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_repair
from modops_sort import repair_lowest_priority

REPAIR = modops_repair.REPAIR_MOD


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class RepairSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for n in ("Real Hair", REPAIR):
            (self.mo2 / "mods" / n).mkdir(exist_ok=True)
        self.real, self.repair = self.mo2 / "mods" / "Real Hair", self.mo2 / "mods" / REPAIR
        put(self.repair, "textures/a/hair.dds", b"repair")
        put(self.repair, "textures/a/only.dds", b"only")
        put(self.real, "Textures/A/Hair.dds", b"real")

    def test_overlap_dropped_missing_kept_and_rebuild(self):
        row = modops_repair.plan(self.mo2, ["Real Hair", REPAIR])["drop"][0]
        self.assertEqual(("Real Hair", False), (row["provider"], row["same_hash"]))
        self.assertEqual("PRUNED", modops_repair.prune(self.mo2, ["Real Hair", REPAIR])["status"])
        self.assertFalse((self.repair / "textures/a/hair.dds").exists())
        self.assertTrue((self.repair / "textures/a/only.dds").exists())
        self.assertEqual("CURRENT", modops_repair.prune(self.mo2, ["Real Hair", REPAIR])["status"])
        (self.real / "Textures/A/Hair.dds").unlink()
        self.assertEqual("PRUNED", modops_repair.prune(self.mo2, ["Real Hair", REPAIR])["status"])
        self.assertEqual(b"repair", (self.repair / "textures/a/hair.dds").read_bytes())

    def test_bsa_loading_rules(self):
        cases = (
            ("not_loaded", "*Other.esp\n", "", True),
            ("active_plugin", "*Real.esp\n", "", False),
            ("inactive_plugin", "Real.esp\n", "", True),
            ("ini_listed", "", "[Archive]\nsResourceArchiveList2=Foo.bsa, Real.bsa\n", False),
        )
        for name, plugins, ini, expected in cases:
            with self.subTest(name=name):
                self.setUp()
                prof = self.ctx.profile_dir
                prof.mkdir(parents=True, exist_ok=True)
                put(self.real, "Real.bsa", b"")
                (prof / "plugins.txt").write_text(plugins, encoding="utf-8")
                (prof / "Skyrim.ini").write_text(ini, encoding="utf-8")
                with mock.patch.object(modops_repair, "_bsa_paths", return_value={"textures/a/only.dds"}):
                    modops_repair.prune(self.mo2, ["Real Hair", REPAIR], profile_dir=prof)
                self.assertEqual(expected, (self.repair / "textures/a/only.dds").exists())

    def test_deep_loss_disabled_sort_and_write_profile(self):
        put(self.real, "Textures/Deep/x/y/z.dds", b"1")
        put(self.repair, "textures/deep/x/y/z.dds", b"r")
        mods = ["Real Hair", REPAIR]
        modops_repair.prune(self.mo2, mods)
        stamp = self.real.stat().st_mtime_ns
        (self.real / "Textures/Deep/x/y/z.dds").unlink()
        os.utime(self.real, ns=(stamp, stamp))
        self.assertEqual("PRUNED", modops_repair.prune(self.mo2, mods)["status"])
        self.assertEqual(b"r", (self.repair / "textures/deep/x/y/z.dds").read_bytes())

        self.setUp()
        self.assertEqual("DISABLED", modops_repair.prune(self.mo2, ["Real Hair"])["status"])
        self.assertTrue((self.repair / "textures/a/hair.dds").exists())
        self.assertEqual(["A", "B", REPAIR.lower()], repair_lowest_priority([REPAIR.lower(), "A", "B"]))
        self.assertEqual(["A", "B", REPAIR], repair_lowest_priority([REPAIR, "A", "B"]))
        self.assertEqual(["A"], repair_lowest_priority(["A"]))
        entries = [self.entry("Real Hair", priority=5), self.entry(REPAIR, priority=900, kind="local")]
        modops.write_profile(self.ctx, entries)
        rows = [l[1:].strip() for l in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
                if l[:1] in "+-" and l[1:].strip() in ("Real Hair", REPAIR)]
        self.assertEqual(["Real Hair", REPAIR], rows)
        self.assertFalse((self.repair / "textures/a/hair.dds").exists())


if __name__ == "__main__":
    unittest.main()
