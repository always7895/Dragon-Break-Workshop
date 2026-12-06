"""P3 T4: EasyNPC face check (engine model, race defaults, regression gate) and facegen QA row."""
import os, struct, sys, tempfile, unittest, unittest.mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402,F401
from fixture import FakeMO2, modops  # noqa: E402
from test_smoke_sort import real_tes4, tes4  # noqa: E402
from easynpc_fixture import facegeom, make_bsa  # noqa: E402
import modops_autogen as ag, modops_easynpc_check as chk, modops_faceforward as ff, modops_textures as tx, modops_translate as tr  # noqa: E402
import test_smoke_cht_fill_go as _fill  # noqa: E402
from test_smoke_translate import group, plugin_bytes, record, sub as tsub, z  # noqa: E402

NPC, RACE, HEAD_DEFAULT, HEAD_HAIR, OUT = 0x800, 0x100, 0x210, 0x211, "NPC Appearances Merged.esp"
sub = lambda tag, payload: tag + struct.pack("<H", len(payload)) + payload
u32 = lambda value: struct.pack("<I", value)
acbs = lambda traits=False: bytes(18) + bytes([1 if traits else 0]) + bytes(5)
tint = lambda plugin, form: "textures\\actors\\character\\facegendata\\facetint\\%s\\%08x.dds" % (plugin, form)
race_record = lambda: [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_DEFAULT)), (b"FNAM", b""), (b"HEAD", u32(HEAD_DEFAULT))]

def npc(face_ftst=0x300, parts=(HEAD_HAIR,), edid="Tester", traits=False, template=False):
    subs = [(b"EDID", edid.encode() + b"\0"), (b"ACBS", acbs(traits=traits)), (b"RNAM", u32(RACE))] + ([(b"TPLT", u32(0x900))] if template else [])
    return subs + [(b"PNAM", u32(p)) for p in parts] + [(b"FTST", u32(face_ftst)), (b"NAM9", struct.pack("<2f", 0.5, 0.25)), (b"TINI", b"\x02\x00")]

def write_plugin(path, masters, groups, flags=0):
    """groups: {label bytes: {form id: [(tag, payload)]}}."""
    body = sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800)) + b"".join(sub(b"MAST", n.encode("latin-1") + b"\0") + sub(b"DATA", b"\0" * 8) for n in masters)
    out = b"TES4" + struct.pack("<IIIIHH", len(body), flags, 0, 0, 44, 0) + body
    for label, records in groups.items():
        blob = b"".join(label + struct.pack("<IIIIHH", len(d := b"".join(sub(t, p) for t, p in s)), 0, form, 0, 44, 0) + d for form, s in records.items())
        out += b"GRUP" + struct.pack("<I", 24 + len(blob)) + label + struct.pack("<IHHI", 0, 0, 0, 0) + blob
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)

class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="t4_")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.mods, self.game, self.out = self.base / "mods", self.base / "Data", self.base / "out"
        self.out.mkdir()
        self.skyrim = {NPC: npc()}
        self.write_game()
        self.names, self.order = ["Skyrim.esm"], []
    def write_game(self):
        write_plugin(self.game / "Skyrim.esm", [], {b"RACE": {RACE: race_record()}, b"HDPT": {HEAD_DEFAULT: [(b"PNAM", u32(0))], HEAD_HAIR: [(b"PNAM", u32(1))]}, b"NPC_": self.skyrim})
        make_bsa(self.game / "Skyrim - Meshes0.bsa", [facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
    def output(self, subs, bsa=()):
        write_plugin(self.out / OUT, ["Skyrim.esm"], {b"NPC_": {NPC: subs}})
        if bsa: make_bsa(self.out / "NPC Appearances Merged.bsa", list(bsa))
    def mod(self, name, plugin, subs, bsa=(), loose=()):
        write_plugin(self.mods / name / plugin, ["Skyrim.esm"], {b"NPC_": {NPC: subs}})
        if bsa: make_bsa(self.mods / name / (Path(plugin).stem + ".bsa"), list(bsa))
        for rel in loose:
            t = self.mods / name / rel
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(b"x")
        self.order.append(name)
        self.names.append(plugin)
    assess = lambda self, names=None: chk.assess_output(self.out, "", context={"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game, "plugin_names": list(names if names is not None else self.names), "output_mod": "EasyNPC Output"})

class FaceModelTests(Base):
    def test_face_model_and_head_tables(self):
        self.output(npc(parts=(HEAD_HAIR, HEAD_DEFAULT)))
        c1 = self.assess()["face_coverage"]
        self.assertEqual(({"match": 1}, []), (c1["on"], c1["head_candidates"]))
        self.output(npc(parts=(0x212,)))
        c2 = self.assess()["face_coverage"]
        self.assertTrue(c2["on"] == {"mismatch": 1} and [r["edid"] for r in c2["head_candidates"]] == ["Tester"] and c2["tint_only"] == 0 and "PNAM" in c2["head_candidates"][0]["fields"])
        self.output(npc() + [(b"TINI", b"\x09\x00")])
        c3 = self.assess()["face_coverage"]
        self.assertEqual((1, 0), (c3["tint_only"], len(c3["head_candidates"])))
        self.output(npc(face_ftst=0x777))
        v = chk.assess_output(self.out, "")
        self.assertTrue(v["complete"] and "face_coverage" not in v)
        self.skyrim = {NPC: npc(traits=True, template=True)}
        self.write_game()
        self.output(npc(face_ftst=0x777, traits=True, template=True))
        c4 = self.assess()["face_coverage"]
        self.assertEqual(({"templated": 1}, False), (c4["on"], c4["regression"]))
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"RACE": {RACE: [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_HAIR))]}})
        plugins = {"skyrim.esm": self.game / "Skyrim.esm", "dawnguard.esm": self.game / "Dawnguard.esm"}
        for first in ("skyrim.esm", "dawnguard.esm"):
            tables = chk.HeadTables(plugins, ["skyrim.esm", "dawnguard.esm"])
            tables._load(first)
            tables._load("dawnguard.esm" if first == "skyrim.esm" else "skyrim.esm")
            self.assertEqual(["skyrim.esm:000211"], tables.race_defaults("skyrim.esm:000100", False), first)

class EngineModelTests(Base):
    def _case(self, setup):
        self.setUp()
        setup()
        return self.assess()
    def test_engine_provider_archive_and_regression_cases(self):
        fg, ft = facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)
        for setup, check in (
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), loose=["meshes/actors/character/facegendata/facegeom/faces.esp/00000800.nif", "textures/actors/character/facegendata/facetint/faces.esp/00000800.dds"]), self.output(npc()), self.names.append(OUT)),
             lambda v: self.assertEqual(({"match": 1}, {"mismatch": 1}), (v["face_coverage"]["on"], v["face_coverage"]["off"]))),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), bsa=[fg, ft]), self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: self.assertEqual(({"match": 1}, {"match": 1}), (v["face_coverage"]["on"], v["face_coverage"]["off"]))),
            (lambda: (self.mod("A", "A.esp", npc(face_ftst=0x701), bsa=[fg, ft]), self.mod("B", "B.esp", npc(face_ftst=0x702), bsa=[fg, ft]), self.output(npc(face_ftst=0x701)), setattr(self, "names", ["Skyrim.esm", "B.esp", "A.esp", OUT])),
             lambda v: self.assertEqual({"match": 1}, v["face_coverage"]["on"])),
            (lambda: (self.output(npc(face_ftst=0x777), [fg, ft]), self.names.append(OUT)),
             lambda v: self.assertTrue(v["complete"] and v["face_coverage"]["on"] == {"match": 1})),
            (lambda: (self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: self.assertTrue(not v["complete"] and v["problems"][0].startswith("FACE_COVERAGE_REGRESSION") and (v["face_coverage"]["on"], v["face_coverage"]["off"]) == ({"mismatch": 1}, {"match": 1}))),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777)), self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: self.assertTrue(v["complete"] and (1, 1, False) == (v["face_coverage"]["on"]["mismatch"], v["face_coverage"]["off"]["mismatch"], v["face_coverage"]["regression"]))),
            (lambda: (self.output(npc()), self.mod("Late", "Late.esp", npc(face_ftst=0x555)), setattr(self, "names", ["Skyrim.esm", OUT, "Late.esp"])),
             lambda v: self.assertEqual(1, v["face_coverage"]["overridden_later"])),
            (lambda: (make_bsa(self.game / "Skyrim - Meshes0.bsa", [fg]), self.output(npc())),
             lambda v: self.assertEqual({"geom_no_tint": 1}, v["face_coverage"]["on"])),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), loose=["meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif", "textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds"]), self.output(npc(face_ftst=0x555), [fg, ft]), self.names.append(OUT)),
             lambda v: self.assertEqual({"mismatch": 1}, v["face_coverage"]["on"])),
        ): check(self._case(setup))
        self.setUp()
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.output(npc(face_ftst=0x777))
        self.assertEqual({"match": 1}, self.assess(["Skyrim.esm", "Dawnguard.esm", OUT])["face_coverage"]["on"])
        self.setUp()
        write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", OUT], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.order.append("Patch")
        self.output(npc())
        c_off = self.assess(["Skyrim.esm", OUT, "Patch.esp"])["face_coverage"]
        self.assertEqual(({"mismatch": 1}, {"match": 1}), (c_off["on"], c_off["off"]))

class FaceForwardTests(Base):
    """Dangling head parts: detection, the copy, ordering and the no-flag case."""
    subs = lambda self, parts, extra=(): [(b"EDID", b"Vamp\x00"), (b"ACBS", acbs()), (b"RNAM", u32(RACE))] + [(b"PNAM", u32(p)) for p in parts] + [(b"FTST", u32(0x300)), (b"NAM9", struct.pack("<2f", 0.1, 0.2)), (b"TINI", b"\x05\x00")] + list(extra)
    def setUp(self):
        super().setUp()
        write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", "Gone.esp"], {b"NPC_": {NPC: self.subs([0x01000800], [(b"SPLO", u32(0x02000800))])}})
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800], [(b"SPLO", u32(0x03000800)), (b"FULL", "吸血鬼".encode("utf-8") + b"\x00")])}})
        self.order, self.names, self.state = ["Patch", "Fill"], ["Skyrim.esm", "Patch.esp", "Fill.esp"], self.base / "state.json"
    load_order = lambda self: {"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game, "plugin_names": self.names}
    def test_detect_copy_rerun_and_canonical_order(self):
        self.assertEqual([(("skyrim.esm", "00000800"), "fill.esp", "skyrim.esm")], [(k, w, s) for k, w, s, _ in ff.detect(ff._load_order(self.load_order()))])
        res = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("GENERATED", ["skyrim.esm:00000800"]), (res["status"], res["npcs"]))
        folder, plugin = self.mods / ff.MOD, self.mods / ff.MOD / ff.PLUGIN
        data = plugin.read_bytes()
        self.assertTrue(struct.unpack_from("<I", data, 8)[0] & 0x200 and ff.owned(folder) and ff._header(plugin)[0] == ["Skyrim.esm", "Gone.esp", "Patch.esp", "Fill.esp"])
        mine, theirs = ff._raw_npcs(plugin, {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1], ff._raw_npcs(self.mods / "Fill" / "Fill.esp", {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        keep = lambda subs: [(t, p) for t, p in subs if t not in ff.FACE_TAGS]
        self.assertTrue(keep(theirs) == keep(mine) and (b"FULL", "吸血鬼".encode("utf-8") + b"\x00") in mine and [p for t, p in chk.npc_records(plugin)[("skyrim.esm", "00000800")]["face"] if t == b"PNAM"] == [b"skyrim.esm:%06x" % HEAD_HAIR]
                        and ff.hashlib.sha256(data).hexdigest() == ff.json.loads((folder / ff.RECEIPT).read_text(encoding="utf-8"))["files"][ff.PLUGIN])
        self.assertEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
        (self.mods / "Patch" / "Patch.esp").write_bytes((self.mods / "Patch" / "Patch.esp").read_bytes() + b"\x00")
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
        fill = self.mods / "Fill" / "Fill.esp"
        d, b4 = bytearray(fill.read_bytes()), fill.stat().st_mtime_ns
        d[-1] ^= 0x01
        fill.write_bytes(bytes(d))
        os.utime(fill, ns=(b4 + 10**9, b4 + 10**9))
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
    def test_registration_localized_order_cleanup_foreign_and_disabled(self):
        self.names = self.names + ["ModOps - CHT Fill - Fill.esp"]
        self.assertEqual("GENERATED", ff.run(self.load_order(), self.base, self.state)["status"])
        built = (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns
        self.names = self.names + [ff.PLUGIN, "Synthesis.esp"]
        sec = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("CURRENT", built), (sec["status"], (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns))
        extra = [(b"SPLO", u32(0x03000800)), (b"ZNAM", u32(0x1)), (b"NAM5", b"AA"), (b"CRIF", b"BBBB")]
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800], extra)}})
        ff.run(self.load_order(), self.base, self.state)
        subs = ff._raw_npcs(self.mods / ff.MOD / ff.PLUGIN, {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        self.assertEqual([b"EDID", b"ACBS", b"RNAM", b"PNAM", b"SPLO", b"ZNAM", b"NAM5", b"CRIF", b"FTST", b"NAM9", b"TINI"], [t for t, _ in subs])
        self.assertTrue(ff.run(self.load_order(), self.base, self.state, enabled=False)["status"] == "DISABLED" and not (self.mods / ff.MOD).exists())
        ff.run(self.load_order(), self.base, self.state)
        for p, m in (("Patch", ["Skyrim.esm"]), ("Fill", ["Skyrim.esm", "Patch.esp"])): write_plugin(self.mods / p / (p + ".esp"), m, {b"NPC_": {NPC: self.subs([HEAD_HAIR])}})
        r_none = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("NONE_FLAGGED", [], False), (r_none["status"], r_none["npcs"], (self.mods / ff.MOD).exists()))
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800])}}, flags=0x80)
        r_loc = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("UNFIXABLE", [("skyrim.esm:00000800", "LOCALIZED_WINNER")], False), (r_loc["status"], [tuple(r) for r in r_loc["unfixed"]], (self.mods / ff.MOD).exists()))
        (self.mods / ff.MOD).mkdir(parents=True)
        (self.mods / ff.MOD / "owner.txt").write_text("mine", encoding="utf-8")
        self.assertEqual(("FOREIGN_FOLDER", True), (ff.run(self.load_order(), self.base, self.state)["status"], (self.mods / ff.MOD / "owner.txt").is_file()))

class FaceForwardProfileTests(FakeMO2, unittest.TestCase):
    """write_profile keeps the owned Face Forward mod above the fill and its plugin after the fill."""
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        for mod, fn, data, receipt in ((tr.FILL_MOD, "AA-Fill.esp", bytes(light), {"schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "plugins": ["AA-Fill.esp"]}),
                                       (ff.MOD, "AA-Forward.esp", tes4(["AA-Fill.esp"]), {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["AA-Forward.esp"]}), ("Provider", "ZZ-Base.esp", real_tes4(), None)):
            d = self.mo2 / "mods" / mod
            d.mkdir()
            (d / fn).write_bytes(data)
            if receipt: modops.write_json(d / (".modops-cht-fill.json" if mod == tr.FILL_MOD else ff.RECEIPT), receipt)
        self.entries = [self.entry("Provider", plugins=["ZZ-Base.esp"])]
        self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+Provider"])
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*AA-Fill.esp"])
        self.rows("loadorder.txt", ["ZZ-Base.esp", "AA-Fill.esp"])
    rows = lambda self, name, lines: (self.ctx.profile_dir / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    def test_profile_ordering_disabled_and_failed_run(self):
        modops.write_profile(self.ctx, self.entries)
        mods = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        active = [r[1:] for r in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines() if r.startswith("*")]
        self.assertTrue("+" + ff.MOD in mods and active == ["ZZ-Base.esp", "AA-Fill.esp", "AA-Forward.esp"])
        self.rows("modlist.txt", ["-" + ff.MOD, "+" + tr.FILL_MOD, "+Provider"])
        modops.write_profile(self.ctx, self.entries)
        self.assertTrue("-" + ff.MOD in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines() and "*AA-Forward.esp" not in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines())
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
        orig = ff.run
        ff.run = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("simulated"))
        try: self.assertIsNone(modops.go_face_forward(self.ctx, self.entries))
        finally: ff.run = orig
        self.assertEqual(["*ZZ-Base.esp", ff.PLUGIN, "*AA-Fill.esp"], (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines())
    def test_current_status_repairs_only_out_of_order_profile(self):
        import modops_synthesis as synthesis
        folder = self.mo2 / "mods" / ff.MOD
        current = {"status": "CURRENT", "changed": False, "npcs": ["skyrim.esm:00000800"]}
        modops.write_profile(self.ctx, self.entries)
        with unittest.mock.patch.object(ff, "run", return_value=current), unittest.mock.patch.object(modops, "write_profile", wraps=modops.write_profile) as wp:
            self.assertEqual("CURRENT", modops.go_face_forward(self.ctx, self.entries)["status"])
            self.assertEqual(0, wp.call_count)
        (folder / "AA-Forward.esp").unlink()
        (folder / ff.PLUGIN).write_bytes(tes4(["AA-Fill.esp"]))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+" + ff.MOD, "+Provider"])
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
        self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "AA-Fill.esp"])
        with unittest.mock.patch.object(ff, "run", return_value=current), unittest.mock.patch.object(modops, "write_profile", wraps=modops.write_profile) as wp:
            res = modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual("CURRENT", res["status"])
            self.assertEqual(1, wp.call_count)
            self.assertTrue(wp.call_args.kwargs.get("keep_plugin_order"))
            mods = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
            self.assertLess(mods.index("+" + ff.MOD), mods.index("+" + tr.FILL_MOD))
            for fn, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
                rows = (self.ctx.profile_dir / fn).read_text(encoding="utf-8").splitlines()
                self.assertLess(rows.index(star + "AA-Fill.esp"), rows.index(star + ff.PLUGIN))
            wp.reset_mock()
            modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual(0, wp.call_count)
            self.rows("modlist.txt", ["-" + ff.MOD, "+" + ff.MOD, "+" + tr.FILL_MOD, "+Provider"])
            modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual(0, wp.call_count)
            synth_out = self.mo2 / "mods" / "Synthesis Output"
            synth_out.mkdir()
            (synth_out / "Synthesis.esp").write_bytes(real_tes4())
            modops.write_json(synth_out / synthesis.RECEIPT, {"schema": "modops.synthesis-receipt.v1", "plugins": ["Synthesis.esp"], "files": synthesis._tree(synth_out, exclude=(synthesis.RECEIPT,))})
            modops.write_json(self.ctx.catalogue, {"entries": [], "synthesis": {"enabled": True, "output_mod": "Synthesis Output", "outputs": ["Synthesis.esp"], "patchers": {"Example": {}}}})
            self.rows("modlist.txt", ["+" + ff.MOD, "+" + tr.FILL_MOD, "+Synthesis Output", "+Provider"])
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*AA-Fill.esp", "*Synthesis.esp", "*" + ff.PLUGIN])
            self.rows("loadorder.txt", ["ZZ-Base.esp", "AA-Fill.esp", "Synthesis.esp", ff.PLUGIN])
            modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual(1, wp.call_count)
            for fn, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
                rows = (self.ctx.profile_dir / fn).read_text(encoding="utf-8").splitlines()
                self.assertEqual([star + "ZZ-Base.esp", star + "AA-Fill.esp", star + ff.PLUGIN, star + "Synthesis.esp"], rows[-4:])
            wp.reset_mock()
            modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual(0, wp.call_count)
            (folder / ff.PLUGIN).write_bytes(tes4(["ZZ-Base.esp"]))
            modops.write_json(self.ctx.catalogue, {"entries": []})
            (self.mo2 / "mods" / "Extra").mkdir()
            (self.mo2 / "mods" / "Extra" / "ZZ-Extra.esp").write_bytes(real_tes4())
            entries_extra = self.entries + [self.entry("Extra", plugins=["ZZ-Extra.esp"])]
            self.rows("modlist.txt", ["+" + ff.MOD, "+Extra", "+Provider"])
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*ZZ-Extra.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "ZZ-Extra.esp"])
            modops.go_face_forward(self.ctx, entries_extra)
            self.assertEqual(1, wp.call_count)
            wp.reset_mock()
            modops.go_face_forward(self.ctx, entries_extra)
            self.assertEqual(0, wp.call_count)
            modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["  "]})
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*ZZ-Extra.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "ZZ-Extra.esp"])
            modops.go_face_forward(self.ctx, entries_extra)
            self.assertEqual(1, wp.call_count)
            for fn, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
                rows = (self.ctx.profile_dir / fn).read_text(encoding="utf-8").splitlines()
                self.assertEqual([star + "ZZ-Base.esp", star + "ZZ-Extra.esp", star + ff.PLUGIN], rows[-3:])
            wp.reset_mock()
            modops.go_face_forward(self.ctx, entries_extra)
            self.assertEqual(0, wp.call_count)
            (folder / ff.PLUGIN).write_bytes(tes4(["AA-Fill.esp"]))
            self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+" + ff.MOD, "+Provider"])
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "AA-Fill.esp"])
            modops.go_face_forward(self.ctx, self.entries)
            self.assertEqual(1, wp.call_count)
            self.assertEqual(["*ZZ-Base.esp", "*AA-Fill.esp", "*" + ff.PLUGIN], (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()[-3:])

class FillViewTests(_fill.ChtFillGoSmoke):
    """The fill-free view of generate_cht_fill drops Face Forward like Synthesis (fill, forward, fill)."""
    def test_fill_then_face_forward_then_fill_keeps_the_fill(self):
        first = modops.generate_cht_fill(self.ctx)
        folder = self.mo2 / "mods" / ff.MOD
        folder.mkdir()
        (folder / ff.PLUGIN).write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]))], masters=("A.esp", first["plugins"][0])))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        profile = self.ctx.profile_dir
        for fn, line, prepend in (("modlist.txt", "+" + ff.MOD, True), ("plugins.txt", "*" + ff.PLUGIN, False), ("loadorder.txt", ff.PLUGIN, False)):
            txt = (profile / fn).read_text(encoding="utf-8-sig")
            (profile / fn).write_text((line + "\n" + txt) if prepend else (txt.rstrip("\n") + "\n" + line + "\n"), encoding="utf-8")
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Extra": "額外"})
        (self.mo2 / "mods" / "A" / "A.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]) + record("WEAP", 0x801, [tsub("FULL", z("Extra"))]))]))
        second = modops.generate_cht_fill(self.ctx)
        third = modops.generate_cht_fill(self.ctx)
        mods = (profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
        for fn in ("plugins.txt", "loadorder.txt"):
            rows = [r.lstrip("*") for r in (profile / fn).read_text(encoding="utf-8").splitlines()]
            self.assertTrue(all(rows.index(pl) < rows.index(ff.PLUGIN) for pl in second["plugins"]), fn)
        self.assertTrue(not second.get("cached") and third["cached"] and mods.index("+" + ff.MOD) < mods.index("+" + tr.FILL_MOD)
                        and "*" + ff.PLUGIN in (profile / "plugins.txt").read_text(encoding="utf-8")
                        and ff.PLUGIN not in self.receipt()["inputs"]["active_plugins"] and modops.repair_active_masters(self.ctx) == [])
    def test_fill_tail_order_with_header_face_forward_and_synthesis(self):
        import modops_synthesis as synthesis
        first = modops.generate_cht_fill(self.ctx)
        folder = self.mo2 / "mods" / ff.MOD
        folder.mkdir()
        (folder / ff.PLUGIN).write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]))], masters=("A.esp", first["plugins"][0])))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        self.mod("Synthesis Output", "Synthesis.esp", "Iron Sword")
        synth_out = self.mo2 / "mods" / "Synthesis Output"
        modops.write_json(synth_out / synthesis.RECEIPT, {"schema": "modops.synthesis-receipt.v1", "plugins": ["Synthesis.esp"], "files": synthesis._tree(synth_out, exclude=(synthesis.RECEIPT,))})
        modops.write_json(self.ctx.catalogue, {"entries": [], "synthesis": {"enabled": True, "output_mod": "Synthesis Output", "outputs": ["Synthesis.esp"], "patchers": {"Example": {}}}})
        profile = self.ctx.profile_dir
        sep = next(p.name for p in (self.mo2 / "mods").glob("ModOps Generated *_separator"))
        def scramble(fill_plugins):
            self.profile(f"\n# Generated by Dragon Break Workshop\n+{tr.FILL_MOD}\n+{ff.MOD}\n+{ff.MOD}\n-{sep}\n+Synthesis Output\n+B\n+A\n",
                         "\n".join(["*A.esp", "*B.esp", "*Synthesis.esp", "*" + ff.PLUGIN, *("*" + p for p in fill_plugins)]) + "\n")
            (profile / "loadorder.txt").write_text("\n".join(["A.esp", "B.esp", "Synthesis.esp", ff.PLUGIN, *fill_plugins]) + "\n", encoding="utf-8")
        def assert_order(fill_plugins):
            mods = (profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(["", "# Generated by Dragon Break Workshop", "+" + ff.MOD, "+" + tr.FILL_MOD], mods[:4])
            self.assertEqual(1, mods.count("+" + ff.MOD))
            for fn in ("plugins.txt", "loadorder.txt"):
                rows = [r.lstrip("*") for r in (profile / fn).read_text(encoding="utf-8").splitlines() if r.strip()]
                ff_pos, synth_pos = rows.index(ff.PLUGIN), rows.index("Synthesis.esp")
                self.assertTrue(all(rows.index(pl) < ff_pos for pl in fill_plugins) and ff_pos < synth_pos, fn)
            self.assertEqual([], modops.repair_active_masters(self.ctx))
        scramble(first["plugins"])
        cached = modops.generate_cht_fill(self.ctx)
        self.assertTrue(cached["cached"])
        assert_order(cached["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Extra": "額外"})
        (self.mo2 / "mods" / "A" / "A.esp").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]) + record("WEAP", 0x801, [tsub("FULL", z("Extra"))]))]))
        scramble(cached["plugins"])
        rebuilt = modops.generate_cht_fill(self.ctx)
        self.assertFalse(rebuilt["cached"])
        assert_order(rebuilt["plugins"])
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["  "]})
        scramble(rebuilt["plugins"])
        fallback = modops.generate_cht_fill(self.ctx)
        self.assertTrue(fallback["cached"])
        assert_order(fallback["plugins"])

for _name in unittest.TestLoader().getTestCaseNames(_fill.ChtFillGoSmoke): setattr(FillViewTests, _name, None)

class ContextAndTextureTests(unittest.TestCase):
    def test_context_and_facegeom_not_loaded(self):
        with tempfile.TemporaryDirectory(prefix="t4c_") as raw:
            base = Path(raw)
            class Ctx: profile_dir, mo2, game = base / "profile", base / "MO2", base / "Game"
            self.assertIsNone(ag._face_context(Ctx, "EasyNPC Output"))
            Ctx.profile_dir.mkdir()
            (Ctx.profile_dir / "modlist.txt").write_text("+High\n+Low\n-Off\n", encoding="utf-8")
            (Ctx.profile_dir / "plugins.txt").write_text("*Skyrim.esm\nOff.esp\n*Mod.esp\n", encoding="utf-8")
            ctx = ag._face_context(Ctx, "EasyNPC Output")
            self.assertEqual((["Low", "High"], ["Skyrim.esm", "Mod.esp"], Ctx.game / "Data", "EasyNPC Output"), (ctx["mods_lowest_first"], ctx["plugin_names"], ctx["game_data"], ctx["output_mod"]))
        with tempfile.TemporaryDirectory(prefix="t4t_") as raw:
            mod, memo, fmt = Path(raw), {}, "meshes/actors/character/facegendata/facegeom/faces.esp/%08x.nif"
            write_plugin(mod / "Faces.esp", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(), 0x00000900: npc()}})
            self.assertEqual((None, "FACEGEN_NOT_LOADED", None, None), (tx._facegen_not_loaded(fmt % 0x800, mod, memo), tx._facegen_not_loaded(fmt % 0x900, mod, memo), tx._facegen_not_loaded("meshes/armor/x.nif", mod, memo), tx._facegen_not_loaded("meshes/actors/character/facegendata/facegeom/missing.esp/00000800.nif", mod, memo)))

if __name__ == "__main__":
    unittest.main()
