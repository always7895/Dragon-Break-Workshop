import struct
import unittest

from fixture import FakeMO2, modops
from modops_stability import capacity


def plugin():
    return (struct.pack("<4sIIIII", b"TES4", 0, 0, 0, 0, 0)
            + struct.pack("<4sIIIII", b"NPC_", 0, 0, 0x800, 0, 0))


class CapacityOwnershipSmoke(FakeMO2, unittest.TestCase):
    def test_generated_provider_trees_are_not_flagged(self):
        rows = [
            ("Custom Synthesis", "CustomPatch.esp", ".modops-synthesis.json",
             {"schema": "modops.synthesis-receipt.v1", "plugins": ["CustomPatch.esp"]}),
            ("CHT Fill", "Translation.esp", ".modops-cht-fill.json",
             {"schema": "modops.cht-fill-receipt.v1", "mod": "CHT Fill", "plugins": ["Translation.esp"]}),
            ("Grass Cache", "GrassPlugin.esp", ".modops-grass.json",
             {"schema": "modops.grass-cache.v1", "status": "COMPLETE"}),
            ("Damaged Output", "Damaged.esp", ".modops-synthesis.json", None),
            ("Ordinary Mod", "Synthesis.esp", None, None),
        ]
        paths = {}
        for mod, name, marker, receipt in rows:
            root = self.mo2 / "mods" / mod
            root.mkdir()
            paths[name] = root / name
            paths[name].write_bytes(plugin())
            if marker:
                if receipt is None:
                    (root / marker).write_text("{broken", encoding="utf-8")
                else:
                    modops.write_json(root / marker, receipt)
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + mod + "\n" for mod, _, _, _ in rows), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "".join("*" + name + "\n" for _, name, _, _ in rows), encoding="utf-8")
        before = {name: path.read_bytes() for name, path in paths.items()}
        snapshots = []
        result = capacity(self.ctx, fix=True,
                          snapshot_fn=lambda files: snapshots.extend(files) or self.base / "snapshot")
        self.assertEqual(["Synthesis.esp"], result["flagged"])
        self.assertEqual([paths["Synthesis.esp"]], snapshots)
        self.assertEqual({"full": 4, "light": 1}, result["counts"])
        candidates = {row["plugin"]: row for row in result["candidates"]}
        for name in ("CustomPatch.esp", "Translation.esp", "GrassPlugin.esp", "Damaged.esp"):
            self.assertEqual("GENERATED_OUTPUT", candidates[name]["reason"])
            self.assertNotIn(name, result["merge_candidates"])
            self.assertEqual(before[name], paths[name].read_bytes())
        self.assertEqual(0x200, struct.unpack_from("<I", paths["Synthesis.esp"].read_bytes(), 8)[0])
