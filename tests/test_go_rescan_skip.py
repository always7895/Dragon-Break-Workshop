"""Phase 2B: go skips its second texture and lstring pass only when no step changed what they read."""
import os, shutil, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402

ENTRIES = [{"name": "PGPatcher Output", "kind": "generated"}, {"name": "Mod CHT", "kind": "translation"}, {"name": "Plain", "kind": "nexus"}]

class GoRescanSkip(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="go-skip-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ctx = SimpleNamespace(mo2=self.tmp, profile_dir=self.tmp / "profiles" / "P", dry=False, _go_report={"tools": {}})
        for rel, data in (("profiles/P/modlist.txt", "+Plain\n"), ("profiles/P/plugins.txt", "*A.esp\n"), ("mods/PGPatcher Output/meshes/a.nif", "nif"),
                          ("mods/Mod CHT/strings/a_english.strings", "s"), ("mods/Plain/meshes/b.nif", "nif"), ("overwrite/SKSE/x.ini", "a=1")):
            (p := self.tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            p.write_text(data, encoding="utf-8")

    def unchanged_after(self, change):
        mark = modops._go_mark(self.ctx, ENTRIES)
        change()
        return modops._go_unchanged(self.ctx, ENTRIES, mark)

    def test_skip_only_when_no_tool_ran_and_no_read_file_changed(self):
        cur = lambda tool: lambda: modops.record_tool(self.ctx, tool, "CURRENT")
        def touch(rel, data="changed"):
            return lambda: (self.tmp / rel).write_text(data, encoding="utf-8")
        def fresh(): self.ctx._autogen_fresh = [{"mod": "EasyNPC Output", "kind": "easynpc"}]
        with mock.patch("builtins.print"):
            same = [self.unchanged_after(c) for c in (lambda: None, cur("Pandora"), touch("overwrite/SKSE/x.ini"), touch("mods/Plain/meshes/b.nif"))]
            moved = [self.unchanged_after(c) for c in (lambda: modops.record_tool(self.ctx, "PGPatcher", "RAN"), touch("mods/PGPatcher Output/meshes/a.nif"),
                                                       touch("mods/Mod CHT/strings/a_english.strings"), touch("overwrite/new.dds"), touch("profiles/P/plugins.txt"),
                                                       touch("profiles/P/modlist.txt"), fresh)]
        self.assertEqual(([True] * 4, [False] * 7), (same, moved))  # an ini in overwrite and a non-generated mod are outside what a go step writes
        self.assertFalse(modops._go_unchanged(self.ctx, ENTRIES, None))
        self.assertFalse(modops._go_unchanged(self.ctx, ENTRIES + [{"name": "New Patch", "kind": "patch"}], modops._go_mark(self.ctx, ENTRIES)))  # a new catalogue patch reruns pass 2
        self.assertFalse(modops._go_unchanged(self.ctx, ENTRIES + [{"name": "X", "kind": "mod"}], modops._go_mark(self.ctx, ENTRIES + [{"name": "X", "kind": "patch"}])))  # same name, new kind
        with mock.patch.object(os, "scandir", side_effect=PermissionError("denied")):
            self.assertIsNone(modops._go_mark(self.ctx, ENTRIES))

    def test_second_passes_skip_or_rerun(self):
        with mock.patch.object(modops, "run_texture_qa", return_value={"status": "COMPLETE"}) as qa, mock.patch("builtins.print"):
            self.assertEqual((None, 0), (modops.go_texture_refresh(self.ctx, ENTRIES, unchanged=True), qa.call_count))
            modops.go_texture_refresh(self.ctx, ENTRIES)
            self.assertEqual(1, qa.call_count)
        with mock.patch.object(modops, "go_lstring_repair") as ls, mock.patch.object(modops, "generate_cht_fill", return_value={}), mock.patch("builtins.print"):
            modops.go_cht_fill(self.ctx, lstring=False)
            self.assertEqual(0, ls.call_count)
            modops.go_cht_fill(self.ctx)
            self.assertEqual(1, ls.call_count)
        self.assertEqual({"textures": ["CURRENT"], "lstring": ["CURRENT"]}, {t: [d["decision"] for d in v] for t, v in self.ctx._go_report["tools"].items()})
