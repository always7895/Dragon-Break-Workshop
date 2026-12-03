import struct, unittest
from fixture import FakeMO2, modops
from modops_stability import capacity


def plugin(fid=0x800):
    return struct.pack("<4sIIIII", b"TES4", 0, 0, 0, 0, 0) + struct.pack("<4sIIIII", b"NPC_", 0, 0, fid, 0, 0)


class CapacityOwnershipSmoke(FakeMO2, unittest.TestCase):
    def test_generated_provider_trees_are_not_flagged(self):
        rows = [("Custom Synthesis", "CustomPatch.esp", ".modops-synthesis.json", {"schema": "modops.synthesis-receipt.v1", "plugins": ["CustomPatch.esp"]}),
                ("CHT Fill", "Translation.esp", ".modops-cht-fill.json", {"schema": "modops.cht-fill-receipt.v1", "mod": "CHT Fill", "plugins": ["Translation.esp"]}),
                ("Grass Cache", "GrassPlugin.esp", ".modops-grass.json", {"schema": "modops.grass-cache.v1", "status": "COMPLETE"}),
                ("Damaged Output", "Damaged.esp", ".modops-synthesis.json", None),
                ("Ordinary Mod", "Synthesis.esp", None, None)]
        paths = {}
        for mod, name, marker, receipt in rows:
            root = self.mo2 / "mods" / mod
            root.mkdir()
            paths[name] = root / name
            paths[name].write_bytes(plugin())
            if marker:
                modops.write_json(root / marker, receipt) if receipt else (root / marker).write_text("{broken", encoding="utf-8")
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("".join(f"+{m}\n" for m, *_ in rows), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for _, n, *_ in rows), encoding="utf-8")
        before, snaps = {n: p.read_bytes() for n, p in paths.items()}, []
        res = capacity(self.ctx, fix=True, snapshot_fn=lambda files: snaps.extend(files) or self.base / "snapshot")
        self.assertEqual((["Synthesis.esp"], [paths["Synthesis.esp"]], {"full": 4, "light": 1}), (res["flagged"], snaps, res["counts"]))
        cands = {r["plugin"]: r for r in res["candidates"]}
        for n in ("CustomPatch.esp", "Translation.esp", "GrassPlugin.esp", "Damaged.esp"):
            self.assertTrue(cands[n]["reason"] == "GENERATED_OUTPUT" and n not in res["merge_candidates"] and paths[n].read_bytes() == before[n])
        self.assertEqual(0x200, struct.unpack_from("<I", paths["Synthesis.esp"].read_bytes(), 8)[0])

    def test_plugin_with_unresolved_master_index_is_left_unflagged(self):
        odd, paths = plugin(0x03000800), {}
        for mod, name, data in (("Odd", "Odd.esp", odd), ("Plain", "Plain.esp", plugin())):
            (self.mo2 / "mods" / mod).mkdir()
            paths[name] = self.mo2 / "mods" / mod / name
            paths[name].write_bytes(data)
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Odd\n+Plain\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Odd.esp\n*Plain.esp\n", encoding="utf-8")
        res = capacity(self.ctx, fix=True, snapshot_fn=lambda _: self.base / "snapshot")
        self.assertEqual((["Plain.esp"], odd, {"full": 1, "light": 1}, [], ["Odd.esp"]),
                         (res["flagged"], paths["Odd.esp"].read_bytes(), res["counts"], res["issues"], [r["plugin"] for r in res["not_flaggable"]]))
        self.assertEqual(("FORMID_SCAN_FAILED", False), ({r["plugin"]: r for r in res["candidates"]}["Odd.esp"]["reason"], "Odd.esp" in res["merge_candidates"]))
