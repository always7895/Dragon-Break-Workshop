import contextlib, io, json, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pn, put, rtxt, wjson, md, ae, af, at
import modops_translate as tr
from _helpers import group, plugin_bytes, record, sub, z
FOMOD = ("<config><installSteps><installStep name='Language'><optionalFileGroups>" "<group name='Pick' type='SelectExactlyOne'><plugins>" "<plugin name='English'><files><folder source='EN' destination=''/></files></plugin>" "<plugin name='Japanese'><files><folder source='JA' destination=''/></files></plugin>" "</plugins></group></optionalFileGroups></installStep></installSteps></config>")
class SecondGoStaging(FakeMO2, unittest.TestCase):
    def fill_profile(self, plugins):
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+Patch\n+Base\n")
        put(self.pf("plugins.txt"), "".join("*" + p + "\n" for p in plugins))
        put(self.pf("loadorder.txt"), "".join(p + "\n" for p in plugins))
    def write_plug(self, mod, name, text, masters=()):
        folder = self.mp(mod)
        md(folder)
        item = record("WEAP", (len(masters) << 24) | 0x800, [sub("FULL", z(text))])
        put(folder / name, plugin_bytes([group("WEAP", item)], masters=list(masters)))
    def test_completed_install_receipt_satisfies_every_reinstall_input(self):
        row = self.entry("Pinned Mod", kind="nexus", modid=41, fileid=52, archive="pinned.zip", reinstall="2026-11-25-4k-unpin", exclude_files=["facegen.nif"])
        archive = self.mo2 / "downloads" / row["archive"]
        with zipfile.ZipFile(archive, "w") as zf:
            for p, d in (("fomod/ModuleConfig.xml", FOMOD), ("EN/Pinned.esp", b"TES4" + bytes(200)), ("EN/facegen.nif", b"face"), ("JA/Pinned.esp", b"TES4" + bytes(100))):
                zf.writestr(p, d)
        self.ctx.rules = {"fomod_choices": {"41:52": ["Language / Pick / English"]}}
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        with contextlib.redirect_stdout(io.StringIO()):
            at((modops.requires_install(self.ctx, row)) and (modops.install_one(self.ctx, row, archive)))
        af((self.mp(row["name"]) / "facegen.nif").exists())
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            af(modops.requires_install(self.ctx, row))
        ae("", log.getvalue())
    def test_no_fill_for_absent_master_and_stale_fill_cleanup(self):
        self.write_plug("Base", "Base.esp", "Iron Sword")
        self.write_plug("Patch", "Patch.esp", "Steel Sword", ["Gone.esp"])
        self.fill_profile(["Base.esp", "Patch.esp"])
        out = self.mp(tr.FILL_MOD) / tr.FILL_NAME
        result = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, out)
        ae((['Base.esp'], {'fill master inactive or absent: Gone.esp'}),
            ([f['source'] for f in result['files']], {r['reason'] for r in result['skipped']['records'] if r.get('plugin') == 'Patch.esp'}))
        self.assertIn("fill master inactive or absent: Gone.esp", result["skipped"]["by_reason"])
        self.fill_profile(["Base.esp", *[Path(f["path"]).name for f in result["files"]]])
        put(self.pf("modlist.txt"), "+" + tr.FILL_MOD + "\n+Patch\n+Base\n")
        with contextlib.redirect_stdout(io.StringIO()):
            ae([], modops.repair_active_masters(self.ctx))
        self.setUp()
        root = self.base / "root"
        md(root / "config")
        wjson(root / 'config/cht-dictionary.json', {"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False)
        with pn(modops, "ROOT", root):
            self.write_plug("Base", "Base.esp", "Iron Sword")
            self.write_plug("Patch", "Patch.esp", "Steel Sword")
            self.fill_profile(["Base.esp", "Patch.esp"])
            first = modops.generate_cht_fill(self.ctx)
            ae(2, len(first["plugins"]))
            self.write_plug("Patch", "Patch.esp", "Steel Sword", ["Gone.esp"])
            fills = first["plugins"]
            put(self.pf("plugins.txt"), "\n".join(["*Base.esp", "*" + fills[0], "*" + fills[1], "Patch.esp"]) + "\n")
            put(self.pf("loadorder.txt"), "\n".join(["Base.esp", fills[0], fills[1], "Patch.esp"]) + "\n")
            with contextlib.redirect_stdout(io.StringIO()):
                second = modops.generate_cht_fill(self.ctx)
        at(not (second["cached"]) and (1) == (len(second["plugins"])))
        stale = set(first["plugins"]) - set(second["plugins"])
        at((stale) and (not (any(((self.mp(tr.FILL_MOD) / n).exists() for n in stale)))))
        active = rtxt(self.pf("plugins.txt"))
        af(any(n in active for n in stale))
        with contextlib.redirect_stdout(io.StringIO()):
            ae([], modops.repair_active_masters(self.ctx))
    def test_rule_change_reinstall_message_prints_once_per_mod(self):
        row = self.entry("Rule Mod", kind="nexus", modid=61, fileid=62, archive="rule.zip")
        other = dict(row, name="Other Mod")
        for r in (row, other):
            folder = self.mp(r["name"])
            md(folder)
            wjson(folder / ".modops-install.json", {"install_rule_inputs": {"stale": True}})
        (self.mo2 / "downloads" / row["archive"]).write_bytes(b"PK")
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            for _ in range(3):
                at(modops.requires_install(self.ctx, row))
            at(modops.requires_install(self.ctx, other))
        lines = [x for x in log.getvalue().splitlines() if "rules changed; reinstalling" in x]
        ae(["[install] Rule Mod: install selection rules changed; reinstalling", "[install] Other Mod: install selection rules changed; reinstalling"], lines)
