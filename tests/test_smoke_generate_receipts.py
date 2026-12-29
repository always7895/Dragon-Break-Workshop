import unittest
from unittest import mock
from fixture import FakeMO2, modops, put, pm, po, rbytes, md, ae, at
class GeneratorReceiptsSmoke(FakeMO2, unittest.TestCase):
    def exercise(self, tool, change):
        self.setUp()
        md(self.ctx.profile_dir)
        modlist = put(self.pf("modlist.txt"), "+First\n+Second\n-Disabled\n")
        for i, name in enumerate(("First", "Second", "Disabled")):  # one shared file per generator, plus one only the disabled mod ships
            for rel in ("meshes/a.hkx", "meshes/a.nif", *(("meshes/b.hkx", "meshes/b.nif") if i == 2 else ())): put(self.mp(name) / rel, b"x" * (i + 1))
        exe = put(self.base / (tool + ".exe"), b"tool version one")
        if tool == "Pandora":
            self.ctx.pandora = exe
            entries = [self.entry("Pandora Engine")]
            output = self.mp('Pandora Output')
        else:
            entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
            output = self.mp('PGPatcher Output')
        def run_generator(ctx, executable, arguments, label, done_file=None):
            if done_file:
                put(done_file, b"TES4")
        with po(modops, "find_pgpatcher", exe),  po(modops, "run_mo2_generator", se=run_generator) as run,  po(modops, "write_profile"):
            at(((modops.generate(self.ctx, entries)) and (not (modops.generate(self.ctx, entries)))) and (1) == (run.call_count))
            if change == "reorder":
                put(modlist, "+Second\n+First\n-Disabled\n")
            elif change == "disabled":
                put(modlist, "+First\n+Second\n+Disabled\n")
            elif change == "old":
                receipt = output / ".modops-generate.json"
                data = modops.load_json(receipt)
                del data["input_fingerprint"]
                modops.write_json(receipt, data)
            elif change == "version":
                if tool == "Pandora":
                    with mock.patch.dict(modops.toolpins.TOOL_PINS["pandora"], version="changed"):
                        at(modops.generate(self.ctx, entries))
                    ae(2, run.call_count)
                    return
                put(exe, b"tool version two")
            at((modops.generate(self.ctx, entries)) and (2) == (run.call_count) and not (modops.generate(self.ctx, entries)))
    def test_invalidation_causes_for_both_generators(self):
        for change in ("reorder", "disabled", "old", "version"):
            for tool in ("Pandora", "PGPatcher"):
                with self.subTest(change=change, tool=tool):
                    self.exercise(tool, change)
    def test_missing_pgpatcher_behavior(self):
        self.ctx.profile_dir.mkdir()
        modlist = put(self.pf("modlist.txt"), "+First\n+Second\n")
        for name in ("First", "Second"): put(self.mp(name) / "textures/a.dds", name.encode())
        exe = put(self.base / "PGPatcher.exe", b"generator")
        entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        output = self.mp('PGPatcher Output')
        with po(modops, "find_pgpatcher", exe) as find,  po(modops, "run_mo2_generator", se=lambda c, e, a, l,
            done_file=None: done_file.write_bytes(b"TES4")) as run,  po(modops, "write_profile"), pm("builtins.print") as printed:
            at(modops.generate(self.ctx, entries))
            find.return_value = None
            self.assertFalse(modops.generate(self.ctx, entries))
            printed.assert_any_call("[generate] retaining current PGPatcher output; executable not configured")
            ae(1, run.call_count)
            put(modlist, "+Second\n+First\n")
            self.assertRaisesRegex(modops.ModopsError, "not current", lambda: modops.generate(self.ctx, entries))
            put(modlist, "+First\n+Second\n")
            receipt = output / ".modops-generate.json"
            old = modops.load_json(receipt)
            del old["exe_sha256"]
            modops.write_json(receipt, old)
            self.assertRaisesRegex(modops.ModopsError, "not current", lambda: modops.generate(self.ctx, entries))
        ae(b"TES4", rbytes(output / "PGPatcher.esp"))
        self.setUp()
        output = self.mp('PGPatcher Output')
        put(output / "PGPatcher.esp", b"old")
        with po(modops, "find_pgpatcher", None),  self.assertRaisesRegex(modops.ModopsError, "not current"):
            modops.generate(self.ctx, [self.entry("PGPatcher Output", kind="generated")])
        ae(b"old", rbytes(output / "PGPatcher.esp"))
