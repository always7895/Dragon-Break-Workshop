import os
import unittest
from unittest import mock

from fixture import FakeMO2, modops, put as _put, po, rbytes, rtxt, md, ae, at
import modops_repair
from modops_sort import repair_lowest_priority

REPAIR = modops_repair.REPAIR_MOD
put = lambda root, rel, data: _put(root / rel, data)

class RepairSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for n in ("Real Hair", REPAIR):
            md(self.mp(n))
        self.real, self.repair = self.mp('Real Hair'), self.mp(REPAIR)
        put(self.repair, "textures/a/hair.dds", b"repair")
        put(self.repair, "textures/a/only.dds", b"only")
        put(self.real, "Textures/A/Hair.dds", b"real")

    def test_overlap_dropped_missing_kept_and_rebuild(self):
        row = modops_repair.plan(self.mo2, ["Real Hair", REPAIR])["drop"][0]
        ae((('Real Hair', False), 'PRUNED'),
            ((row['provider'], row['same_hash']), modops_repair.prune(self.mo2, ['Real Hair', REPAIR])['status']))
        at(
            ((not ((self.repair / 'textures/a/hair.dds').exists())) and ((self.repair / 'textures/a/only.dds').exists()))
            and ("CURRENT") == (modops_repair.prune(self.mo2, ["Real Hair", REPAIR])["status"])
        )
        (self.real / "Textures/A/Hair.dds").unlink()
        ae(('PRUNED', b'repair'),
            (modops_repair.prune(self.mo2, ['Real Hair', REPAIR])['status'], rbytes(self.repair / 'textures/a/hair.dds')))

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
                md(prof)
                put(self.real, "Real.bsa", b"")
                (prof / "plugins.txt").write_text(plugins, "utf-8")
                (prof / "Skyrim.ini").write_text(ini, "utf-8")
                with po(modops_repair, "_bsa_paths", {"textures/a/only.dds"}):
                    modops_repair.prune(self.mo2, ["Real Hair", REPAIR], profile_dir=prof)
                ae(expected, (self.repair / "textures/a/only.dds").exists())

    def test_deep_loss_disabled_sort_and_write_profile(self):
        put(self.real, "Textures/Deep/x/y/z.dds", b"1")
        put(self.repair, "textures/deep/x/y/z.dds", b"r")
        mods = ["Real Hair", REPAIR]
        modops_repair.prune(self.mo2, mods)
        stamp = self.real.stat().st_mtime_ns
        (self.real / "Textures/Deep/x/y/z.dds").unlink()
        os.utime(self.real, ns=(stamp, stamp))
        ae(('PRUNED', b'r'), (modops_repair.prune(self.mo2, mods)['status'], rbytes(self.repair / 'textures/deep/x/y/z.dds')))
        self.setUp()
        at(("DISABLED") == (modops_repair.prune(self.mo2, ["Real Hair"])["status"]) and ((self.repair / "textures/a/hair.dds").exists()))
        ae((['A', 'B', REPAIR.lower()], (['A', 'B', REPAIR], ['A'])),
            (repair_lowest_priority([REPAIR.lower(), 'A', 'B']), (repair_lowest_priority([REPAIR, 'A', 'B']), repair_lowest_priority(['A']))))
        entries = [self.entry("Real Hair", priority=5), self.entry(REPAIR, priority=900, kind="local")]
        modops.write_profile(self.ctx, entries)
        rows = [l[1:].strip() for l in rtxt(self.pf("modlist.txt")).splitlines()
                if l[:1] in "+-" and l[1:].strip() in ("Real Hair", REPAIR)]
        at((["Real Hair", REPAIR]) == (rows) and not ((self.repair / "textures/a/hair.dds").exists()))
