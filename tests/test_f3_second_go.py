"""F3: after a completed go, a second go reinstalls nothing and deactivates no fill plugin."""
import contextlib
import io
import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, sub, z

FOMOD = ("<config><installSteps><installStep name='Language'><optionalFileGroups>"
         "<group name='Pick' type='SelectExactlyOne'><plugins>"
         "<plugin name='English'><files><folder source='EN' destination=''/></files></plugin>"
         "<plugin name='Japanese'><files><folder source='JA' destination=''/></files></plugin>"
         "</plugins></group></optionalFileGroups></installStep></installSteps></config>")


class SecondGoStaging(FakeMO2, unittest.TestCase):
    def test_completed_install_receipt_satisfies_every_reinstall_input(self):
        # Pinned FOMOD choice, excluded files and a catalogue reinstall token: the three
        # inputs that made the live runs reinstall Animated Ships, VIGILANT and Cozy Campfires.
        row = self.entry("Pinned Mod", kind="nexus", modid=41, fileid=52, archive="pinned.zip",
                         reinstall="2026-11-25-4k-unpin", exclude_files=["facegen.nif"])
        archive = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(archive, "w") as z_file:
            z_file.writestr("fomod/ModuleConfig.xml", FOMOD)
            z_file.writestr("EN/Pinned.esp", b"TES4" + bytes(200))
            z_file.writestr("EN/facegen.nif", b"face")
            z_file.writestr("JA/Pinned.esp", b"TES4" + bytes(100))
        self.ctx.rules = {"fomod_choices": {"41:52": ["Language / Pick / English"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(modops.requires_install(self.ctx, row))
            self.assertTrue(modops.install_one(self.ctx, row, archive))
        folder = self.mo2 / "mods" / row["name"]
        self.assertFalse((folder / "facegen.nif").exists())
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            self.assertFalse(modops.requires_install(self.ctx, row))
        self.assertEqual("", log.getvalue())

    def fill_profile(self, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        mods = ["Patch", "Base"]
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + m + "\n" for m in mods), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "".join("*" + p + "\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(
            "".join(p + "\n" for p in plugins), encoding="utf-8")

    def test_no_fill_for_plugin_with_absent_master_and_repair_deactivates_nothing(self):
        for mod, name, masters, text in (("Base", "Base.esp", [], "Iron Sword"),
                                         ("Patch", "Patch.esp", ["Gone.esp"], "Steel Sword")):
            folder = self.mo2 / "mods" / mod
            folder.mkdir(parents=True)
            item = record("WEAP", (len(masters) << 24) | 0x800, [sub("FULL", z(text))])
            (folder / name).write_bytes(plugin_bytes([group("WEAP", item)], masters=masters))
        self.fill_profile(["Base.esp", "Patch.esp"])
        out = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        result = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, out)
        self.assertEqual(["Base.esp"], [f["source"] for f in result["files"]])
        reasons = {row["reason"] for row in result["skipped"]["records"]
                   if row.get("plugin") == "Patch.esp"}
        self.assertEqual({"fill master inactive or absent: Gone.esp"}, reasons)
        self.assertIn("fill master inactive or absent: Gone.esp",
                      result["skipped"]["by_reason"])
        # Simulated completed go: the fill is published and active; the source with the
        # absent master was already left inactive by the go's own master repair.
        published = [Path(f["path"]).name for f in result["files"]]
        self.fill_profile(["Base.esp", *published])
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+" + tr.FILL_MOD + "\n+Patch\n+Base\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([], modops.repair_active_masters(self.ctx))

    def test_rule_change_reinstall_message_prints_once_per_mod(self):
        row = self.entry("Rule Mod", kind="nexus", modid=61, fileid=62, archive="rule.zip")
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir(parents=True)
        (folder / ".modops-install.json").write_text(
            json.dumps({"install_rule_inputs": {"stale": True}}), encoding="utf-8")
        (self.mo2 / "downloads" / row["archive"]).write_bytes(b"PK")
        other = dict(row, name="Other Mod")
        other_folder = self.mo2 / "mods" / other["name"]
        other_folder.mkdir(parents=True)
        (other_folder / ".modops-install.json").write_text(
            json.dumps({"install_rule_inputs": {"stale": True}}), encoding="utf-8")
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            for _ in range(3):
                self.assertTrue(modops.requires_install(self.ctx, row))
            self.assertTrue(modops.requires_install(self.ctx, other))
        lines = [x for x in log.getvalue().splitlines() if "rules changed; reinstalling" in x]
        self.assertEqual(["[install] Rule Mod: install selection rules changed; reinstalling",
                          "[install] Other Mod: install selection rules changed; reinstalling"], lines)

    def test_publication_removes_previous_fill_whose_source_became_inactive(self):
        root = self.base / "root"
        (root / "config").mkdir(parents=True)
        (root / "config" / "cht-dictionary.json").write_text(
            json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}},
                       ensure_ascii=False), encoding="utf-8")
        patch = mock.patch.object(modops, "ROOT", root)
        patch.start()
        self.addCleanup(patch.stop)
        for mod, name, text in (("Base", "Base.esp", "Iron Sword"), ("Patch", "Patch.esp", "Steel Sword")):
            folder = self.mo2 / "mods" / mod
            folder.mkdir(parents=True)
            item = record("WEAP", 0x800, [sub("FULL", z(text))])
            (folder / name).write_bytes(plugin_bytes([group("WEAP", item)]))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.fill_profile(["Base.esp", "Patch.esp"])
        first = modops.generate_cht_fill(self.ctx)
        self.assertEqual(2, len(first["plugins"]))
        # The go's master repair left Patch.esp inactive (its master is gone); the old fill
        # that mastered it is still in the profile and must go with the next publication.
        item = record("WEAP", (1 << 24) | 0x800, [sub("FULL", z("Steel Sword"))])
        (self.mo2 / "mods" / "Patch" / "Patch.esp").write_bytes(
            plugin_bytes([group("WEAP", item)], masters=["Gone.esp"]))
        fills = first["plugins"]
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "\n".join(["*Base.esp", "*" + fills[0], "*" + fills[1], "Patch.esp"]) + "\n",
            encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(
            "\n".join(["Base.esp", fills[0], fills[1], "Patch.esp"]) + "\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            second = modops.generate_cht_fill(self.ctx)
        self.assertFalse(second["cached"])
        self.assertEqual(1, len(second["plugins"]))
        output = self.mo2 / "mods" / tr.FILL_MOD
        stale = set(first["plugins"]) - set(second["plugins"])
        self.assertTrue(stale)
        self.assertFalse(any((output / name).exists() for name in stale))
        active = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertFalse(any(name in active for name in stale))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([], modops.repair_active_masters(self.ctx))


if __name__ == "__main__":
    unittest.main()
