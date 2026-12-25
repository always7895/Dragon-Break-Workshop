import unittest
from unittest import mock
from fixture import FakeMO2, modops, put
class GeneratorReceiptsSmoke(FakeMO2, unittest.TestCase):
    def exercise(self, tool, change):
        self.setUp()
        self.ctx.profile_dir.mkdir(exist_ok=True)
        modlist = put(self.ctx.profile_dir / "modlist.txt", "+First\n+Second\n-Disabled\n")
        for i, name in enumerate(("First", "Second", "Disabled")):  # one shared file per generator, plus one only the disabled mod ships
            for rel in ("meshes/a.hkx", "meshes/a.nif", *(("meshes/b.hkx", "meshes/b.nif") if i == 2 else ())): put(self.mo2 / "mods" / name / rel, b"x" * (i + 1))
        exe = put(self.base / (tool + ".exe"), b"tool version one")
        if tool == "Pandora":
            self.ctx.pandora = exe
            entries = [self.entry("Pandora Engine")]
            output = self.mo2 / "mods" / "Pandora Output"
        else:
            entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
            output = self.mo2 / "mods" / "PGPatcher Output"
        def run_generator(ctx, executable, arguments, label, done_file=None):
            if done_file:
                done_file.write_bytes(b"TES4")
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe),  mock.patch.object(modops, "run_mo2_generator", side_effect=run_generator) as run,  mock.patch.object(modops, "write_profile"):
            self.assertTrue(modops.generate(self.ctx, entries))
            self.assertFalse(modops.generate(self.ctx, entries))
            self.assertEqual(1, run.call_count)
            if change == "reorder":
                modlist.write_text("+Second\n+First\n-Disabled\n", encoding="utf-8")
            elif change == "disabled":
                modlist.write_text("+First\n+Second\n+Disabled\n", encoding="utf-8")
            elif change == "old":
                receipt = output / ".modops-generate.json"
                data = modops.load_json(receipt)
                del data["input_fingerprint"]
                modops.write_json(receipt, data)
            elif change == "version":
                if tool == "Pandora":
                    with mock.patch.dict(modops.toolpins.TOOL_PINS["pandora"], version="changed"):
                        self.assertTrue(modops.generate(self.ctx, entries))
                    self.assertEqual(2, run.call_count)
                    return
                exe.write_bytes(b"tool version two")
            self.assertTrue(modops.generate(self.ctx, entries))
            self.assertEqual(2, run.call_count)
            self.assertFalse(modops.generate(self.ctx, entries))
    def test_invalidation_causes_for_both_generators(self):
        for change in ("reorder", "disabled", "old", "version"):
            for tool in ("Pandora", "PGPatcher"):
                with self.subTest(change=change, tool=tool):
                    self.exercise(tool, change)
    def test_missing_pgpatcher_behavior(self):
        self.ctx.profile_dir.mkdir()
        modlist = put(self.ctx.profile_dir / "modlist.txt", "+First\n+Second\n")
        for name in ("First", "Second"): put(self.mo2 / "mods" / name / "textures/a.dds", name.encode())
        exe = put(self.base / "PGPatcher.exe", b"generator")
        entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        output = self.mo2 / "mods" / "PGPatcher Output"
        with mock.patch.object(modops, "find_pgpatcher", return_value=exe) as find,  mock.patch.object(modops, "run_mo2_generator", side_effect=lambda c, e, a, l, done_file=None: done_file.write_bytes(b"TES4")) as run,  mock.patch.object(modops, "write_profile"), mock.patch("builtins.print") as printed:
            self.assertTrue(modops.generate(self.ctx, entries))
            find.return_value = None
            self.assertFalse(modops.generate(self.ctx, entries))
            printed.assert_any_call("[generate] retaining current PGPatcher output; executable not configured")
            self.assertEqual(1, run.call_count)
            modlist.write_text("+Second\n+First\n", encoding="utf-8")
            self.assertRaisesRegex(modops.ModopsError, "not current", lambda: modops.generate(self.ctx, entries))
            modlist.write_text("+First\n+Second\n", encoding="utf-8")
            receipt = output / ".modops-generate.json"
            old = modops.load_json(receipt)
            del old["exe_sha256"]
            modops.write_json(receipt, old)
            self.assertRaisesRegex(modops.ModopsError, "not current", lambda: modops.generate(self.ctx, entries))
        self.assertEqual(b"TES4", (output / "PGPatcher.esp").read_bytes())
        self.setUp()
        output = self.mo2 / "mods" / "PGPatcher Output"
        put(output / "PGPatcher.esp", b"old")
        with mock.patch.object(modops, "find_pgpatcher", return_value=None),  self.assertRaisesRegex(modops.ModopsError, "not current"):
            modops.generate(self.ctx, [self.entry("PGPatcher Output", kind="generated")])
        self.assertEqual(b"old", (output / "PGPatcher.esp").read_bytes())
