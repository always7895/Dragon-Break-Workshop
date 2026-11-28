import unittest
import struct
from pathlib import Path
from fixture import FakeMO2, modops
from modops_conflicts import plugin_records


def tes4(masters=()):
    body = b"".join(b"MAST" + (len(m) + 1).to_bytes(2,"little") + m.encode() + b"\0" for m in masters)
    return b"TES4" + len(body).to_bytes(4,"little") + bytes(16) + body


class SortSmoke(FakeMO2, unittest.TestCase):
    def test_determinism_and_tes4_master_order(self):
        row1 = self.entry("Base", priority=0, plugins=["A.esm"])
        row2 = self.entry("Child", priority=1, plugins=["B.esp"], dependencies=["Base"])
        for name, filename, data in [("Base","A.esm",tes4()), ("Child","B.esp",tes4(["A.esm"]))]:
            folder = self.mo2 / "mods" / name
            folder.mkdir()
            (folder / filename).write_bytes(data)
        self.assertEqual(modops.sort_mods([row1,row2]), modops.sort_mods([row1,row2]))
        self.assertEqual(["A.esm","B.esp"], modops.sort_plugins(self.ctx,[row1,row2]))
        modops.write_profile(self.ctx, [row1,row2])
        txt = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertLess(txt.index("A.esm"), txt.index("B.esp"))

    def test_master_gate_deactivates_dependents_until_stable(self):
        entries=[self.entry(name) for name in ("A","B","C")]
        for name, masters in (("A",["Lost.esm"]),("B",["A.esp"]),("C",[])):
            root=self.mo2/"mods"/name
            root.mkdir()
            (root/(name+".esp")).write_bytes(tes4(masters))
        modops.write_profile(self.ctx,entries)
        output=(self.ctx.profile_dir/"plugins.txt").read_text(encoding="utf-8")
        self.assertIn("A.esp\n",output)
        self.assertNotIn("*A.esp",output)
        self.assertNotIn("*B.esp",output)
        self.assertIn("*C.esp",output)
        receipt=modops.load_json(self.ctx.profile_dir/"modops-masters.json")
        self.assertEqual({"A.esp","B.esp"},
                         {r["plugin"] for r in receipt["deactivated"]})

    def test_official_skse_scripts_mod_is_enabled_without_catalogue_entry(self):
        (self.mo2 / "mods" / "SKSE Scripts").mkdir()
        modops.write_profile(self.ctx, [])
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertIn("+SKSE Scripts", lines)

    def test_keep_plugin_order_retains_loot_order_and_masters(self):
        # Face Forward re-registers the profile after the final LOOT run and the CHT fill:
        # the existing order must survive, or record winners change under the fill.
        entries = [self.entry(name) for name in ("A", "B", "C", "D")]
        for name, masters in (("A", []), ("B", []), ("C", []), ("D", ["A.esp"])):
            root = self.mo2 / "mods" / name
            root.mkdir()
            (root / (name + ".esp")).write_bytes(tes4(masters))
        modops.write_profile(self.ctx, entries)
        plugins = self.ctx.profile_dir / "plugins.txt"

        def order():
            return [line.lstrip("*") for line in plugins.read_text(encoding="utf-8").splitlines()
                    if line and not line.startswith("#")]
        computed = order()
        loot = ["C.esp", "D.esp", "B.esp", "A.esp"]  # D before its master A: not loadable as is
        self.assertNotEqual(computed, loot)
        plugins.write_text("".join("*" + p + "\n" for p in loot), encoding="utf-8")
        modops.write_profile(self.ctx, entries, keep_plugin_order=True)
        self.assertEqual(["C.esp", "B.esp", "A.esp", "D.esp"], order())
        modops.write_profile(self.ctx, entries)
        self.assertEqual(computed, order())

    def test_write_parse_resolve_highest_enabled_provider(self):
        from modops_conflicts import ordered_mods, plugin_paths, scan_files

        entries = [self.entry("Disabled"), self.entry("Patch", dependencies=["Base"]),
                   self.entry("Base")]
        paths = ("Shared.esp", "SKSE/Plugins/EngineFixes.toml", "SKSE/Plugins/Shared.dll")
        for entry in entries:
            for relative in paths:
                path = self.mo2 / "mods" / entry["name"] / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tes4() if relative.endswith(".esp") else entry["name"].encode())
        self.ctx.profile_dir.mkdir()
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {"Disabled": ""})
        modops.write_profile(self.ctx, entries)

        enabled = ordered_mods(self.ctx.profile_dir)
        self.assertEqual(["Base", "Patch"], enabled)
        winners = {row["file"].casefold(): row["winner"]
                   for row in scan_files(self.mo2 / "mods", enabled)}
        self.assertEqual({path.casefold(): "Patch" for path in paths}, winners)
        self.assertEqual("Patch", plugin_paths(self.mo2, self.game, enabled)["shared.esp"]["provider"])


def real_tes4(masters=(), records=(), grouped=False):
    data = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) +
                    m.encode("cp1252") + b"\0" for m in masters)
    result = struct.pack("<4sIIIII", b"TES4", len(data), 0, 0, 0, 0) + data
    body = b"".join(struct.pack("<4sIIIII", b"NPC_", 0, flags, formid, 0, 0)
                    for formid, flags in records)
    if grouped and body:
        body = struct.pack("<4sI4sIII", b"GRUP", len(body)+24, b"NPC_", 0, 0, 0) + body
    return result + body


class RecordConflictSmoke(FakeMO2, unittest.TestCase):
    def test_master_index_normalizes_formid_and_group_headers(self):
        entries = [self.entry("Source", priority=0), self.entry("Override", priority=1)]
        for mod in entries:
            (self.mo2 / "mods" / mod["name"]).mkdir()
        (self.mo2 / "mods" / "Source" / "Source.esm").write_bytes(
            real_tes4(records=[(0x00001234, 0)]))
        (self.mo2 / "mods" / "Override" / "Override.esp").write_bytes(
            real_tes4(masters=["Source.esm"], records=[(0x00001234, 0),
                                                       (0x00001235, 0x00040000)], grouped=True))
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Source\n+Override\n",encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Source.esm\n*Override.esp\n",encoding="utf-8")
        from modops_conflicts import scan_plugins
        report = scan_plugins(self.mo2, self.game, self.ctx.profile_dir, ["Source", "Override"])
        self.assertEqual(1, len(report["record_conflicts"]))
        self.assertEqual("Override.esp", report["record_conflicts"][0]["winner"])
        self.assertEqual(["Source.esm"], report["record_conflicts"][0]["losers"])
        self.assertEqual("source.esm", report["record_conflicts"][0]["origin"])
        self.assertEqual("001234", report["record_conflicts"][0]["formid"])
        self.assertEqual(1, report["record_counts"]["Override.esp"]["compressed_records_skipped"])
        self.assertFalse(report["issues"])

    def test_missing_master_and_wrong_load_order_reported(self):
        (self.mo2 / "mods" / "Broken").mkdir()
        (self.mo2 / "mods" / "Broken" / "Broken.esp").write_bytes(real_tes4(masters=["Lost.esm"]))
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "plugins.txt").write_text("*Broken.esp\n",encoding="utf-8")
        from modops_conflicts import scan_plugins
        report = scan_plugins(self.mo2, self.game, self.ctx.profile_dir, ["Broken"])
        self.assertTrue(any(x["issue"]=="MISSING_MASTER" for x in report["issues"]))

    def test_file_overrides_conflicts_json_report_on_fake_mo2(self):
        from modops_conflicts import scan_files, priority_order
        entries = [self.entry("Patch", priority=0, after=["Base"]),
                   self.entry("Base", priority=1)]
        for entry in entries:
            folder = self.mo2 / "mods" / entry["name"] / "textures"
            folder.mkdir(parents=True)
            (folder / "test.dds").write_bytes(entry["name"].encode())
        self.catalog(entries)
        # catalogue declares Base the expected winner, but Patch actually wins.
        raw = modops.load_json(self.base / "catalog.json")
        raw["file_winners"] = {"textures/test.dds": "Base"}
        modops.write_json(self.base / "catalog.json", raw)
        modops.write_profile(self.ctx, entries)
        rows = scan_files(self.mo2 / "mods", ["Base","Patch"],raw["file_winners"])
        self.assertEqual("Patch", rows[0]["winner"])
        self.assertEqual(["Base"], rows[0]["losers"])
        self.assertTrue(rows[0]["unexpected"])
        proposed, missing = priority_order(["Patch","Base"], entries)
        self.assertEqual(["Base","Patch"], proposed)
        self.assertFalse(missing)
        _, report = modops.run_conflicts(self.ctx, entries, fix=False)
        self.assertTrue((self.ctx.profile_dir / "modops-conflicts.json").is_file())
        self.assertEqual(report["schema"], modops.load_json(self.ctx.profile_dir / "modops-conflicts.json")["schema"])


class PriorityFixSmoke(FakeMO2, unittest.TestCase):
    def test_declared_after_before_reorders_modlist_in_fake_profile(self):
        a=self.entry("Patch",priority=0,after=["Base"])
        b=self.entry("Base",priority=1)
        self.catalog([a,b])
        for name in ("Patch","Base"):
            folder=self.mo2/"mods"/name
            folder.mkdir()
            (folder/"shared.dds").write_bytes(name.encode())
        modops.write_profile(self.ctx,[a,b])
        modops.write_text(self.ctx.profile_dir/"modlist.txt", "# synthetic unsorted\n+Base\n+Patch\n")
        original=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8")
        self.assertLess(original.index("+Base"),original.index("+Patch"))
        _,report=modops.run_conflicts(self.ctx,[a,b],fix=True)
        updated=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8")
        self.assertLess(updated.index("+Patch"),updated.index("+Base"))
        self.assertTrue(report["generators"]["priority_reordered"])
        self.assertEqual("Patch",report["file_overrides"][0]["winner"])
        self.assertEqual((False, []), modops.reapply_priority(self.ctx, [a, b], True))
        self.assertEqual(updated, (self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8"))


class ScaleCapacitySmoke(FakeMO2, unittest.TestCase):
    def make_mod(self, name, filename, body):
        root=self.mo2/"mods"/name
        root.mkdir(parents=True,exist_ok=True)
        (root/filename).write_bytes(body)
        return root/filename

    def setup_profile(self, mods, plugins):
        from modops import write_text
        self.ctx.profile_dir.mkdir(exist_ok=True)
        write_text(self.ctx.profile_dir/"modlist.txt",
                   "".join("+"+m+"\n" for m in mods))
        write_text(self.ctx.profile_dir/"plugins.txt",
                   "".join("*"+p+"\n" for p in plugins))

    def test_light_flag_eligibility_with_valid_and_invalid_formids(self):
        from modops_stability import scan_formids,eligibility
        good=self.make_mod("Good","Good.esp",
                           real_tes4(records=[(0x800,0),(0xfff,0)],grouped=True))
        info=scan_formids(good)
        self.assertEqual(2,info["new_records"])
        self.assertEqual((True,"ELIGIBLE"),eligibility(info))
        bad=self.make_mod("Bad","Bad.esp",real_tes4(records=[(0x1000,0)]))
        self.assertEqual("NEW_FORMID_OUT_OF_RANGE",eligibility(scan_formids(bad))[1])
        big=self.make_mod("Many","Many.esp",
                          real_tes4(records=[(0x800,0)]*4096,grouped=True))
        self.assertEqual("TOO_MANY_NEW_RECORDS",eligibility(scan_formids(big))[1])
        esm=self.make_mod("Master","Master.esp",
                          real_tes4(records=[(0x800,0)]))
        content=bytearray(esm.read_bytes())
        struct.pack_into("<I",content,8,1)
        esm.write_bytes(content)
        self.assertEqual("ESM_MASTER",eligibility(scan_formids(esm))[1])

    def test_esl_104_formid_and_record_count_boundaries(self):
        from modops_stability import eligibility
        def info(count, ids):
            return {"flags":0,"new_records":count,"new_ids":ids}
        self.assertEqual((True,"ELIGIBLE"),eligibility(info(2,[0x000,0xFFF])))
        self.assertEqual((True,"ELIGIBLE"),eligibility(info(4095,[0x000,0xFFF])))
        self.assertEqual("TOO_MANY_NEW_RECORDS",eligibility(info(4096,[0xFFF]))[1])
        self.assertEqual("NEW_FORMID_OUT_OF_RANGE",eligibility(info(1,[0x1000]))[1])

    def test_capacity_count_and_flagged_esp_master_eligible_snapshot(self):
        from modops_stability import capacity
        a=self.make_mod("M1","A.esp",real_tes4(records=[(0x800,0)]))
        self.make_mod("M2","B.esp",real_tes4(masters=["A.esp"],records=[(0x01000801,0)]))
        self.make_mod("M3","C.esl",real_tes4(records=[(0x801,0)]))
        self.setup_profile(["M1","M2","M3"],["A.esp","B.esp","C.esl"])
        result=capacity(self.ctx)
        self.assertEqual({"full":2,"light":1},result["counts"])
        self.assertIn("B.esp",result["candidates"][1]["plugin"])
        self.assertIn("B.esp",result["candidates"][0]["dependents"])
        fixed=capacity(self.ctx,fix=True)
        self.assertIn("A.esp",fixed["flagged"])
        self.assertTrue(fixed["snapshot"])
        self.assertEqual(0x200 & struct.unpack_from("<I",a.read_bytes(),8)[0],0x200)
        restored=self.base/"unused"
        modops.restore(Path(fixed["snapshot"]))
        self.assertEqual(0,struct.unpack_from("<I",a.read_bytes(),8)[0] & 0x200)

    def test_over_254_full_plugins_reports_merge_candidates(self):
        from modops_stability import capacity
        folder=self.mo2/"mods"/"Many"
        folder.mkdir()
        plugins=[]
        for i in range(255):
            name=f"Plugin{i:03d}.esp"
            (folder/name).write_bytes(real_tes4(records=[(0x1000+i,0)]))
            plugins.append(name)
        self.setup_profile(["Many"],plugins)
        result=capacity(self.ctx)
        self.assertTrue(result["over_capacity"])
        self.assertEqual(255,result["counts"]["full"])
        self.assertTrue(result["merge_candidates"])
        with self.assertRaisesRegex(ValueError,"merge candidates"):
            capacity(self.ctx,fix=True)


    def test_3000_mod_dependency_order_is_deterministic(self):
        rows=[self.entry(f"Mod-{i:04d}",priority=i,
                         dependencies=[f"Mod-{i-1:04d}"] if i else [])
              for i in range(3000)]
        actual=modops.sort_mods(rows)
        self.assertEqual(3000,len(actual))
        self.assertEqual("Mod-2999",actual[0])
        self.assertEqual("Mod-0000",actual[-1])
        self.assertEqual(actual,modops.sort_mods(rows))


if __name__ == "__main__":
    unittest.main()
