"""Who may win a script or a face tint: each rule with an order that is right and one that is wrong."""
import contextlib, io, unittest
from unittest import mock
from _helpers import bsa_file, plugin_bytes
from fixture import FakeMO2, modops, put
from test_t32_pex_notifications import make_pex
import modops_sort as so
TINT, HEAD = "textures/actors/character/facegendata/facetint/skyrim.esm/", "meshes/actors/character/facegendata/facegeom/skyrim.esm/"
def script(text, *more, built=1):
    """A compiled script that shows `text`; each name in `more` is one more function."""
    names = [b"Manager", b"Register", b"Debug", b"Notification", b"::nonevar", text.encode(), *(m.encode() for m in more)]
    data = make_pex(names, functions=[(1, [(25, [(1, 2), (1, 3), (1, 4), (3, 1), (2, 5)])]), *((6 + i, []) for i in range(len(more)))])
    return data[:8] + built.to_bytes(8, "big") + data[16:]
class Order(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.mods = self.mo2 / "mods"
    def mod(self, name, files):
        for rel, data in files.items(): put(self.mods / name / rel, data)
    def guard(self, names):
        snap, out = mock.Mock(), io.StringIO()
        with contextlib.redirect_stdout(out): order = so.guard(self.ctx, names, snapshot=snap)
        return order, snap, out.getvalue()
    def test_an_old_translated_script_is_hidden_and_a_true_one_stays(self):
        self.mod("Menu", {"Menu.esp": plugin_bytes([]), "Menu.bsa": bsa_file({"scripts/manager.pex": script("Ready", "NextID"), "scripts/good.pex": script("Ready")})})
        self.mod("Old CHT Overlay", {"scripts/Manager.pex": script("就緒"), "scripts/good.pex": script("就緒", built=9), "scripts/own.pex": script("孤本"), "scripts/broken.pex": b"no script"})
        names = ["Old CHT Overlay", "Menu"]
        order, snap, out = self.guard(names)
        self.assertEqual(names, order)  # no plugin was moved: no mod for texts
        self.assertEqual(["Manager.pex.mohidden", "broken.pex", "good.pex", "own.pex"], sorted(p.name for p in (self.mods / names[0] / "scripts").iterdir()))
        self.assertEqual([self.mods / names[0] / "scripts" / "Manager.pex"], snap.call_args.kwargs["mod_files"])
        self.assertIn("its code is not that", out)
        self.assertNotIn("texts are still used", out)
        self.assertEqual(0, self.guard(names)[1].call_count)  # nothing left to do
    def test_the_archive_of_the_last_plugin_is_the_original(self):
        for name, data in (("Quest", script("Go")), ("Quest Fix", script("Go", "Repaired"))): self.mod(name, {f"{name}.esp": plugin_bytes([]), f"{name}.bsa": bsa_file({"scripts/q.pex": data})})
        self.mod("Quest CHT", {"scripts/q.pex": script("走")})
        names = ["Quest CHT", "Quest Fix", "Quest"]
        self.assertEqual([], so.unsafe(self.mo2, names))  # order unknown: it is true to one of them
        self.assertEqual([], so.unsafe(self.mo2, names, ["Quest Fix.esp", "Quest.esp"]))
        put(self.ctx.profile_dir / "loadorder.txt", "Quest.esp\nQuest Fix.esp\n".encode())
        self.assertEqual(["q.pex"], [p.name for p, _, _ in so.unsafe(self.mo2, names, so._load_order(self.ctx))])
        self.guard(names)
        self.assertFalse((self.mods / "Quest CHT/scripts/q.pex").exists())
    def test_a_loose_original_counts_before_archives_and_mods_that_translate_nothing_are_left_alone(self):
        self.mod("Menu", {"Menu.bsa": bsa_file({"scripts/m.pex": script("Ready")})})
        self.mod("Recorder", {"scripts/m.pex": script("Ready", "Record")})  # replaces it on purpose
        self.mod("Menu CHT", {"scripts/m.pex": script("就緒")})
        self.assertEqual([], so.unsafe(self.mo2, ["Recorder", "Menu"]))
        self.assertEqual(["Menu CHT"], [n for _, n, _ in so.unsafe(self.mo2, ["Menu CHT", "Recorder", "Menu"])])
    def test_the_same_code_built_again_is_no_conflict(self):
        self.mod("Shack", {"scripts/a.pex": script("Hi", built=1), "scripts/b.pex": script("Hi", built=1)})
        self.mod("Master", {"scripts/a.pex": script("Hello", built=5), "scripts/b.pex": script("Hi", "Fixed", built=5)})
        self.assertEqual({"a.pex": "Shack", "b.pex": "Master"}, {r["script"]: r["expected"] for r in so.script_conflicts(self.mods, ["Master", "Shack"])})
    def test_tints_alone_lose_to_whole_faces(self):
        self.mod("Zeta Faces", {HEAD + "1.nif": b"n", TINT + "1.dds": b"d"})
        self.mod("Alpha Head", {HEAD + "1.nif": b"n"})  # brings no tint: nothing to win
        self.mod("Clean Tints", {TINT + "1.dds": b"v", TINT + "2.dds": b"v"})
        self.mod("Zeta Tints", {"Tints.esp": plugin_bytes([], masters=["Zeta.esp"]), TINT + "1.dds": b"p"})  # made for these faces
        put(self.mods / "Zeta Faces/Zeta.esp", plugin_bytes([]))
        self.assertEqual({"Zeta Faces": ["Clean Tints"], "Zeta Tints": ["Zeta Faces"]}, so.patch_edges(self.mo2, ["Zeta Faces", "Alpha Head", "Clean Tints", "Zeta Tints"]))
        entries = [{"name": n} for n in ("Zeta Faces", "Clean Tints", "Zeta Tints")]
        low = [*reversed(modops.sort_mods(so.with_patches_above(self.ctx, entries), self.mo2))]
        self.assertEqual({"Zeta Faces", "Clean Tints", "Zeta Tints"}, set(low))
        first = lambda order: order.index("Clean Tints") < order.index("Zeta Faces") < order.index("Zeta Tints")
        self.assertTrue(first(low) or first(low[::-1]), low)
        put(self.ctx.profile_dir / "modlist.txt", b"+Zeta Tints\n+Clean Tints\n+Zeta Faces\n")
        self.assertEqual(["Zeta Faces 應該蓋過 Clean Tints"], so.problems(self.ctx))
        put(self.ctx.profile_dir / "modlist.txt", b"+Zeta Tints\n+Zeta Faces\n+Clean Tints\n")
        self.assertEqual([], so.problems(self.ctx))
if __name__ == "__main__": unittest.main()
