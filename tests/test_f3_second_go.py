"""F3: after a completed go, a second go reinstalls nothing and deactivates no fill plugin."""
import contextlib, io, json, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, sub, z
FOMOD = ("<config><installSteps><installStep name='Language'><optionalFileGroups>" "<group name='Pick' type='SelectExactlyOne'><plugins>" "<plugin name='English'><files><folder source='EN' destination=''/></files></plugin>" "<plugin name='Japanese'><files><folder source='JA' destination=''/></files></plugin>" "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
class SecondGoStaging(FakeMO2, unittest.TestCase):
    def fill_profile(self, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Patch\n+Base\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("".join("*" + p + "\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(p + "\n" for p in plugins), encoding="utf-8")
    def write_plug(self, mod, name, text, masters=()):
        folder = self.mo2 / "mods" / mod
        folder.mkdir(parents=True, exist_ok=True)
        item = record("WEAP", (len(masters) << 24) | 0x800, [sub("FULL", z(text))])
        (folder / name).write_bytes(plugin_bytes([group("WEAP", item)], masters=list(masters)))
    def test_completed_install_receipt_satisfies_every_reinstall_input(self):
        row = self.entry("Pinned Mod", kind="nexus", modid=41, fileid=52, archive="pinned.zip", reinstall="2026-11-25-4k-unpin", exclude_files=["facegen.nif"])
        archive = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(archive, "w") as zf:
            for p, d in (("fomod/ModuleConfig.xml", FOMOD), ("EN/Pinned.esp", b"TES4" + bytes(200)), ("EN/facegen.nif", b"face"), ("JA/Pinned.esp", b"TES4" + bytes(100))):
                zf.writestr(p, d)
        self.ctx.rules = {"fomod_choices": {"41:52": ["Language / Pick / English"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(modops.requires_install(self.ctx, row))
            self.assertTrue(modops.install_one(self.ctx, row, archive))
        self.assertFalse((self.mo2 / "mods" / row["name"] / "facegen.nif").exists())
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            self.assertFalse(modops.requires_install(self.ctx, row))
        self.assertEqual("", log.getvalue())
    def test_no_fill_for_absent_master_and_stale_fill_cleanup(self):
        self.write_plug("Base", "Base.esp", "Iron Sword")
        self.write_plug("Patch", "Patch.esp", "Steel Sword", ["Gone.esp"])
        self.fill_profile(["Base.esp", "Patch.esp"])
        out = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        result = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, out)
        self.assertEqual(["Base.esp"], [f["source"] for f in result["files"]])
        self.assertEqual({"fill master inactive or absent: Gone.esp"}, {r["reason"] for r in result["skipped"]["records"] if r.get("plugin") == "Patch.esp"})
        self.assertIn("fill master inactive or absent: Gone.esp", result["skipped"]["by_reason"])
        self.fill_profile(["Base.esp", *[Path(f["path"]).name for f in result["files"]]])
        (self.ctx.profile_dir / "modlist.txt").write_text("+" + tr.FILL_MOD + "\n+Patch\n+Base\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([], modops.repair_active_masters(self.ctx))
        self.setUp()
        root = self.base / "root"
        (root / "config").mkdir(parents=True)
        (root / "config" / "cht-dictionary.json").write_text( json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(modops, "ROOT", root):
            self.write_plug("Base", "Base.esp", "Iron Sword")
            self.write_plug("Patch", "Patch.esp", "Steel Sword")
            self.fill_profile(["Base.esp", "Patch.esp"])
            first = modops.generate_cht_fill(self.ctx)
            self.assertEqual(2, len(first["plugins"]))
            self.write_plug("Patch", "Patch.esp", "Steel Sword", ["Gone.esp"])
            fills = first["plugins"]
            (self.ctx.profile_dir / "plugins.txt").write_text( "\n".join(["*Base.esp", "*" + fills[0], "*" + fills[1], "Patch.esp"]) + "\n", encoding="utf-8")
            (self.ctx.profile_dir / "loadorder.txt").write_text( "\n".join(["Base.esp", fills[0], fills[1], "Patch.esp"]) + "\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                second = modops.generate_cht_fill(self.ctx)
        self.assertFalse(second["cached"])
        self.assertEqual(1, len(second["plugins"]))
        stale = set(first["plugins"]) - set(second["plugins"])
        self.assertTrue(stale)
        self.assertFalse(any((self.mo2 / "mods" / tr.FILL_MOD / n).exists() for n in stale))
        active = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertFalse(any(n in active for n in stale))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([], modops.repair_active_masters(self.ctx))
    def test_rule_change_reinstall_message_prints_once_per_mod(self):
        row = self.entry("Rule Mod", kind="nexus", modid=61, fileid=62, archive="rule.zip")
        other = dict(row, name="Other Mod")
        for r in (row, other):
            folder = self.mo2 / "mods" / r["name"]
            folder.mkdir(parents=True)
            (folder / ".modops-install.json").write_text(json.dumps({"install_rule_inputs": {"stale": True}}), encoding="utf-8")
        (self.mo2 / "downloads" / row["archive"]).write_bytes(b"PK")
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            for _ in range(3):
                self.assertTrue(modops.requires_install(self.ctx, row))
            self.assertTrue(modops.requires_install(self.ctx, other))
        lines = [x for x in log.getvalue().splitlines() if "rules changed; reinstalling" in x]
        self.assertEqual(["[install] Rule Mod: install selection rules changed; reinstalling", "[install] Other Mod: install selection rules changed; reinstalling"], lines)
if __name__ == "__main__":
    unittest.main()
