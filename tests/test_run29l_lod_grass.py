import struct, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_autogen as ag
def tes4(flags): return b"TES4" + struct.pack("<II", 0, flags) + b"\0" * 12
class Run29lTests(unittest.TestCase):
    def test_unresolved_light_formid_names_plugin(self):
        with tempfile.TemporaryDirectory() as t:
            mo2 = Path(t); prof = mo2 / "profiles" / "P"; prof.mkdir(parents=True); (mo2 / "mods" / "M").mkdir(parents=True)
            (prof / "modlist.txt").write_text("+M\n")
            names = ["a.esp", "b.esp", "c.esp"]
            for n, fl in zip(names, (0x200, 0, 0x200)): (mo2 / "mods" / "M" / n).write_bytes(tes4(fl))
            (prof / "plugins.txt").write_text("".join("*" + n + "\n" for n in [*names, "gone.esp"]))
            (g := mo2 / "game" / "Data").mkdir(parents=True); (g.parent / "Skyrim.ccc").write_text("cc.esl\n"); (g / "cc.esl").write_bytes(tes4(0))
            ctx = type("C", (), {"mo2": mo2, "profile_dir": prof, "game": mo2 / "game"})()
            msg = "TOOL_DIALOG: dyndolod: Unresolved FormID [FE001C4C] [buttons: x]"
            self.assertIn("slot 0x1 = 'c.esp', record 0xC4C", ag.name_unresolved_formid(type("C", (), {"mo2": mo2, "profile_dir": prof})(), msg))  # no game, gone.esp skipped
            self.assertIn("slot 0x2 = 'c.esp'", ag.name_unresolved_formid(ctx, msg.replace("001", "002")))  # Skyrim.ccc cc.esl is implicit slot 0
            self.assertEqual("plain", ag.name_unresolved_formid(ctx, "plain"))
            self.assertEqual(msg.replace("001", "7FF"), ag.name_unresolved_formid(ctx, msg.replace("001", "7FF")))
if __name__ == "__main__": unittest.main()
