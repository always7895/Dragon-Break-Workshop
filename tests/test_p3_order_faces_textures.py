import hashlib, io, json, os, struct, tempfile, unittest
from contextlib import redirect_stdout; from pathlib import Path; from unittest import mock
import fixture, modops, modops_autogen as ag, modops_conflicts as conflicts, modops_vfs_engine as chk
import modops_faceforward as ff, modops_lstring as ls, modops_stability
import modops_vfs_engine as tx, modops_translate as tr, test_smoke_cht_fill_go as _fill
import test_smoke_textures as _tex, test_t25_lean as _lean
from easynpc_fixture import facegeom, make_bsa; from fixture import FakeMO2, put, pm, po, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
from modops_vfs_engine import PGPATCHER_RERUN_TOKEN, gate_line, pgpatcher_purple_signature, purple_gate, texture_qa
from test_smoke_sort import real_tes4, tes4
from _helpers import U32 as u32, group, plugin_bytes, record, strings_file, sub, sub as tsub, z
_jl = json.loads
# P3 T4: EasyNPC face check (engine model, race defaults, regression gate) and facegen QA row.
NPC, RACE, HEAD_DEFAULT, HEAD_HAIR, OUT = 0x800, 0x100, 0x210, 0x211, "NPC Appearances Merged.esp"
acbs = lambda traits=False: bytes(18) + bytes([1 if traits else 0]) + bytes(5)
tint = lambda plugin, form: "textures\\actors\\character\\facegendata\\facetint\\%s\\%08x.dds" % (plugin, form)
race_record = lambda: [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_DEFAULT)), (b"FNAM", b""), (b"HEAD", u32(HEAD_DEFAULT))]
def npc(face_ftst=0x300, parts=(HEAD_HAIR,), edid="Tester", traits=False, template=False):
    subs = [(b"EDID", edid.encode() + b"\0"), (b"ACBS", acbs(traits=traits)), (b"RNAM", u32(RACE))] + ([(b"TPLT", u32(0x900))] if template else [])
    return subs + [(b"PNAM", u32(p)) for p in parts] + [(b"FTST", u32(face_ftst)), (b"NAM9", struct.pack("<2f", 0.5, 0.25)), (b"TINI", b"\x02\x00")]
def write_plugin(path, masters, groups, flags=0):
    gs = [group(l, [record(l, f, [sub(t, p) for t, p in s]) for f, s in rs.items()]) for l, rs in groups.items()]
    put(path, plugin_bytes(gs, masters, flags=flags, enc="latin-1"))
class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="t4_"); self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.mods, self.game, self.out = self.base / "mods", self.base / "Data", self.base / "out"
        self.out.mkdir(); self.skyrim = {NPC: npc()}; self.write_game()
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
            t = self.mods / name / rel; put(t, b"x")
        self.order.append(name); self.names.append(plugin)
    assess = lambda self, names=None: chk.assess_output(self.out, "", context={"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game, "plugin_names": list(names if names is not None else self.names), "output_mod": "EasyNPC Output"})
class FaceModelTests(Base):
    def test_a_merged_copy_of_a_part_is_that_part_and_an_odd_npc_leaves_the_plugin(self):
        part = lambda name: [(b"EDID", name + b"\0"), (b"MODL", b"hair.nif\0"), (b"PNAM", u32(3))]
        ours = lambda *forms: tuple(0x01000000 | f for f in forms)
        self.skyrim = {NPC: npc(), NPC + 1: npc(edid="Odd")}; self.write_game()
        write_plugin(self.mods / "Faces/Faces.esp", ["Skyrim.esm"], {b"HDPT": {0x01000850: part(b"HairAsh")}, b"NPC_": {n: npc(0x777, ours(0x850)) for n in (NPC, NPC + 1)}})
        for rel in (f(form) for form in (NPC, NPC + 1) for f in (lambda x: facegeom("skyrim.esm", x), lambda x: tint("skyrim.esm", x))): fixture.put(self.mods / "Faces" / rel.replace("\\", "/"), b"x")
        write_plugin(self.out / OUT, ["Skyrim.esm"], {b"HDPT": {0x01000900: part(b"hairash"), 0x01000901: part(b"Beard")}, b"NPC_": {NPC: npc(0x777, ours(0x900)), NPC + 1: npc(0x777, ours(0x900, 0x901))}})
        with redirect_stdout(io.StringIO()): v = chk.assess_and_trim(self.out, "", {"mods_dir": self.mods, "mods_lowest_first": ["Faces"], "game_data": self.game, "plugin_names": ["Skyrim.esm", "Faces.esp"], "output_mod": "EasyNPC Output"})
        ae(
            ((True, ["skyrim.esm:00000801"], {"match": 1}, [("skyrim.esm", "00000800")]), {"skyrim.esm:%06x" % HEAD_DEFAULT},),
            ((v["complete"], v["left_out"], v["face_coverage"]["on"], list(chk.npc_records(self.out / OUT))),
             {k for k in chk.HeadTables({"skyrim.esm": self.game / "Skyrim.esm"}).race_defaults("skyrim.esm:%06x" % RACE, False)},),
        )  # the rest of the plugin is still readable
    def test_face_model_and_head_tables(self):
        self.output(npc(parts=(HEAD_HAIR, HEAD_DEFAULT))); c1 = self.assess()["face_coverage"]
        ae(({"match": 1}, []), (c1["on"], c1["head_candidates"]))
        self.output(npc(parts=(0x212,))); c2 = self.assess()["face_coverage"]
        at(c2["on"] == {"mismatch": 1} and [r["edid"] for r in c2["head_candidates"]] == ["Tester"] and c2["tint_only"] == 0
            and "PNAM" in c2["head_candidates"][0]["fields"])
        self.output(npc() + [(b"TINI", b"\x09\x00")]); c3 = self.assess()["face_coverage"]
        ae((1, 0), (c3["tint_only"], len(c3["head_candidates"])))
        self.output(npc(face_ftst=0x777)); v = chk.assess_output(self.out, "")
        at(v["complete"] and "face_coverage" not in v)
        self.skyrim = {NPC: npc(traits=True, template=True)}; self.write_game()
        self.output(npc(face_ftst=0x777, traits=True, template=True))
        c4 = self.assess()["face_coverage"]
        ae(({"templated": 1}, False), (c4["on"], c4["regression"]))
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"RACE": {RACE: [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_HAIR))]}})
        plugins = {"skyrim.esm": self.game / "Skyrim.esm", "dawnguard.esm": self.game / "Dawnguard.esm"}
        for first in ("skyrim.esm", "dawnguard.esm"):
            tables = chk.HeadTables(plugins, ["skyrim.esm", "dawnguard.esm"]); tables._load(first)
            tables._load("dawnguard.esm" if first == "skyrim.esm" else "skyrim.esm")
            ae(["skyrim.esm:000211"], tables.race_defaults("skyrim.esm:000100", False), first)
class EngineModelTests(Base):
    def _case(self, setup):
        self.setUp(); setup(); return self.assess()
    def test_engine_provider_archive_and_regression_cases(self):
        fg, ft = facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)
        for setup, check in (
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), loose=["meshes/actors/character/facegendata/facegeom/faces.esp/00000800.nif", "textures/actors/character/facegendata/facetint/faces.esp/00000800.dds"]), self.output(npc()), self.names.append(OUT)),
             lambda v: ae(({"match": 1}, {"mismatch": 1}), (v["face_coverage"]["on"], v["face_coverage"]["off"]))),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), bsa=[fg, ft]), self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: ae(({"match": 1}, {"match": 1}), (v["face_coverage"]["on"], v["face_coverage"]["off"]))),
            (lambda: (self.mod("A", "A.esp", npc(face_ftst=0x701), bsa=[fg, ft]), self.mod("B", "B.esp", npc(face_ftst=0x702), bsa=[fg, ft]), self.output(npc(face_ftst=0x701)), setattr(self, "names", ["Skyrim.esm", "B.esp", "A.esp", OUT])),
             lambda v: ae({"match": 1}, v["face_coverage"]["on"])),
            (lambda: (self.output(npc(face_ftst=0x777), [fg, ft]), self.names.append(OUT)),
             lambda v: at(v["complete"] and v["face_coverage"]["on"] == {"match": 1})),
            (lambda: (self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: at(not v["complete"] and v["problems"][0].startswith("FACE_COVERAGE_REGRESSION") and (v["face_coverage"]["on"],
                 v["face_coverage"]["off"]) == ({"mismatch": 1}, {"match": 1}))),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777)), self.output(npc(face_ftst=0x777)), self.names.append(OUT)),
             lambda v: at(v["complete"] and (1, 1, False) == (v["face_coverage"]["on"]["mismatch"], v["face_coverage"]["off"]["mismatch"],
                 v["face_coverage"]["regression"]))),
            (lambda: (self.output(npc()), self.mod("Late", "Late.esp", npc(face_ftst=0x555)), setattr(self, "names", ["Skyrim.esm", OUT, "Late.esp"])),
             lambda v: ae(1, v["face_coverage"]["overridden_later"])),
            (lambda: (make_bsa(self.game / "Skyrim - Meshes0.bsa", [fg]), self.output(npc())),
             lambda v: ae({"geom_no_tint": 1}, v["face_coverage"]["on"])),
            (lambda: (self.mod("Faces", "Faces.esp", npc(face_ftst=0x777), loose=["meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif", "textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds"]), self.output(npc(face_ftst=0x555), [fg, ft]), self.names.append(OUT)),
             lambda v: ae({"mismatch": 1}, v["face_coverage"]["on"])),
        ): check(self._case(setup))
        self.setUp()
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.output(npc(face_ftst=0x777))
        ae({"match": 1}, self.assess(["Skyrim.esm", "Dawnguard.esm", OUT])["face_coverage"]["on"])
        self.setUp()
        write_plugin(self.mods / 'Patch/Patch.esp', ["Skyrim.esm", OUT], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.order.append("Patch"); self.output(npc())
        c_off = self.assess(["Skyrim.esm", OUT, "Patch.esp"])["face_coverage"]
        ae(({"mismatch": 1}, {"match": 1}), (c_off["on"], c_off["off"]))
class FaceForwardTests(Base):
    subs = lambda self, parts, extra=(): [(b"EDID", b"Vamp\x00"), (b"ACBS", acbs()), (b"RNAM", u32(RACE))] + [(b"PNAM", u32(p)) for p in parts] + [(b"FTST", u32(0x300)), (b"NAM9", struct.pack("<2f", 0.1, 0.2)), (b"TINI", b"\x05\x00")] + list(extra)
    def setUp(self):
        super().setUp()
        write_plugin(self.mods / 'Patch/Patch.esp', ["Skyrim.esm", "Gone.esp"], {b"NPC_": {NPC: self.subs([0x01000800], [(b"SPLO", u32(0x02000800))])}})
        write_plugin(self.mods / 'Fill/Fill.esp', ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800], [(b"SPLO",
            u32(0x03000800)), (b"FULL", "吸血鬼".encode("utf-8") + b"\x00")])}})
        self.order, self.names, self.state = ["Patch", "Fill"], ["Skyrim.esm", "Patch.esp", "Fill.esp"], self.base / "state.json"
    def load_order(self):
        put(self.base / "modlist.txt", "".join(f"+{m}\n" for m in reversed(self.order)))
        put(self.base / "plugins.txt", "".join(f"*{n}\n" for n in self.names))
        return {"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game, "plugin_names": self.names}
    def test_detect_copy_rerun_and_canonical_order(self):
        ae([(("skyrim.esm", "00000800"), "fill.esp", "skyrim.esm")], [(k, w, s) for k, w, s, _ in ff.detect(ff._load_order(self.load_order()))])
        res = ff.run(self.load_order(), self.base, self.state)
        ae(("GENERATED", ["skyrim.esm:00000800"]), (res["status"], res["npcs"]))
        folder, plugin = self.mods / ff.MOD, self.mods / ff.MOD / ff.PLUGIN; data = rbytes(plugin)
        at(struct.unpack_from("<I", data, 8)[0] & 0x200 and ff.owned(folder) and ff.read_tes4(io.BytesIO(data), len(data))["masters"] == ["Skyrim.esm",
            "Gone.esp", "Patch.esp", "Fill.esp"])
        mine = ff._raw_npcs(plugin, {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        theirs = ff._raw_npcs(self.mods / 'Fill/Fill.esp', {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        keep = lambda subs: [(t, p) for t, p in subs if t not in ff.FACE_TAGS]
        at(keep(theirs) == keep(mine) and (b"FULL", "吸血鬼".encode("utf-8") + b"\x00") in mine and [p for t, p in chk.npc_records(plugin)[("skyrim.esm",
            "00000800")]["face"] if t == b"PNAM"] == [b"skyrim.esm:%06x" % HEAD_HAIR]
                        and hashlib.sha256(data).hexdigest() == rjson(folder / ff.RECEIPT)["files"][ff.PLUGIN])
        ae("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
        put(self.mods / "Patch" / "Patch.esp", (self.mods / "Patch" / "Patch.esp").read_bytes() + b"\x00")
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
        fill = self.mods / 'Fill/Fill.esp'
        d, b4 = bytearray(rbytes(fill)), fill.stat().st_mtime_ns; d[-1] ^= 0x01
        put(fill, bytes(d)); os.utime(fill, ns=(b4 + 10**9, b4 + 10**9))
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
    def test_registration_localized_order_cleanup_foreign_and_disabled(self):
        self.names = self.names + ["ModOps - CHT Fill - Fill.esp"]
        ae("GENERATED", ff.run(self.load_order(), self.base, self.state)["status"])
        built = (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns
        self.names = self.names + [ff.PLUGIN, "Synthesis.esp"]
        sec = ff.run(self.load_order(), self.base, self.state)
        ae(("CURRENT", built), (sec["status"], (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns))
        extra = [(b"SPLO", u32(0x03000800)), (b"ZNAM", u32(0x1)), (b"NAM5", b"AA"), (b"CRIF", b"BBBB")]
        write_plugin(self.mods / 'Fill/Fill.esp', ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800], extra)}})
        ff.run(self.load_order(), self.base, self.state)
        subs = ff._raw_npcs(self.mods / ff.MOD / ff.PLUGIN, {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        at(
            ([b"EDID", b"ACBS", b"RNAM", b"PNAM", b"SPLO", b"ZNAM", b"NAM5", b"CRIF", b"FTST", b"NAM9", b"TINI"]) == ([t for t, _ in subs])
            and (ff.run(self.load_order(), self.base, self.state, enabled=False)["status"] == "DISABLED" and not (self.mods / ff.MOD).exists())
        )
        ff.run(self.load_order(), self.base, self.state)
        for p, m in (("Patch", ["Skyrim.esm"]), ("Fill", ["Skyrim.esm", "Patch.esp"])): write_plugin(self.mods / p / (p + ".esp"), m, {b"NPC_": {NPC: self.subs([HEAD_HAIR])}})
        r_none = ff.run(self.load_order(), self.base, self.state)
        ae(("NONE_FLAGGED", [], False), (r_none["status"], r_none["npcs"], (self.mods / ff.MOD).exists()))
        write_plugin(self.mods / 'Fill/Fill.esp', ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: self.subs([0x01000800])}}, flags=0x80)
        r_loc = ff.run(self.load_order(), self.base, self.state)
        ae(("UNFIXABLE", [("skyrim.esm:00000800", "LOCALIZED_WINNER")], False), (r_loc["status"], [tuple(r) for r in r_loc["unfixed"]],
            (self.mods / ff.MOD).exists()))
        md(self.mods / ff.MOD)
        put(self.mods / ff.MOD / "owner.txt", "mine")
        ae(("FOREIGN_FOLDER", True), (ff.run(self.load_order(), self.base, self.state)["status"], (self.mods / ff.MOD / "owner.txt").is_file()))
class FaceForwardProfileTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp(); self.ctx.profile_dir.mkdir(); light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        for mod, fn, data, receipt in ((tr.FILL_MOD, "AA-Fill.esp", bytes(light), {"schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "plugins": ["AA-Fill.esp"]}),
                                       (ff.MOD, "AA-Forward.esp", tes4(["AA-Fill.esp"]), {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["AA-Forward.esp"]}), ("Provider", "ZZ-Base.esp", real_tes4(), None)):
            d = self.mp(mod); d.mkdir(); put(d / fn, data)
            if receipt: modops.write_json(d / (".modops-cht-fill.json" if mod == tr.FILL_MOD else ff.RECEIPT), receipt)
        self.entries = [self.entry("Provider", plugins=["ZZ-Base.esp"])]
        self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+Provider"])
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*AA-Fill.esp"])
        self.rows("loadorder.txt", ["ZZ-Base.esp", "AA-Fill.esp"])
    rows = lambda self, name, lines: (self.pf(name)).write_text("\n".join(lines) + "\n", "utf-8")
    def test_profile_ordering_disabled_and_failed_run(self):
        modops.write_profile(self.ctx, self.entries)
        mods = rtxt(self.pf("modlist.txt")).splitlines()
        active = [r[1:] for r in rtxt(self.pf("plugins.txt")).splitlines() if r.startswith("*")]
        at("+" + ff.MOD in mods and active == ["ZZ-Base.esp", "AA-Fill.esp", "AA-Forward.esp"])
        self.rows("modlist.txt", ["-" + ff.MOD, "+" + tr.FILL_MOD, "+Provider"])
        modops.write_profile(self.ctx, self.entries)
        at("-" + ff.MOD in (self.ctx.profile_dir / "modlist.txt").read_text("utf-8").splitlines()
            and "*AA-Forward.esp" not in (self.ctx.profile_dir / "plugins.txt").read_text("utf-8").splitlines())
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"]); orig = ff.run
        ff.run = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("simulated"))
        try: self.assertIsNone(modops.go_face_forward(self.ctx, self.entries))
        finally: ff.run = orig
        ae(["*ZZ-Base.esp", ff.PLUGIN, "*AA-Fill.esp"], rtxt(self.pf("plugins.txt")).splitlines())
    def test_current_status_repairs_only_out_of_order_profile(self):
        folder = self.mp(ff.MOD)
        current = _jl('{"status":"CURRENT","changed":false,"npcs":["skyrim.esm:00000800"]}')
        modops.write_profile(self.ctx, self.entries)
        with po(ff, "run", current), po(modops, "write_profile", wraps=modops.write_profile) as wp:
            ae(("CURRENT", 0), (modops.go_face_forward(self.ctx, self.entries)["status"], wp.call_count))
        (folder / "AA-Forward.esp").unlink(); put(folder / ff.PLUGIN, tes4(["AA-Fill.esp"]))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+" + ff.MOD, "+Provider"])
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
        self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "AA-Fill.esp"])
        with po(ff, "run", current), po(modops, "write_profile", wraps=modops.write_profile) as wp:
            res = modops.go_face_forward(self.ctx, self.entries)
            at((("CURRENT", 1)) == ((res["status"], wp.call_count)) and (wp.call_args.kwargs.get("keep_plugin_order")))
            mods = rtxt(self.pf("modlist.txt")).splitlines()
            self.assertLess(mods.index("+" + ff.MOD), mods.index("+" + tr.FILL_MOD))
            for fn, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
                rows = rtxt(self.pf(fn)).splitlines()
                self.assertLess(rows.index(star + "AA-Fill.esp"), rows.index(star + ff.PLUGIN))
            wp.reset_mock(); modops.go_face_forward(self.ctx, self.entries)
            ae(0, wp.call_count)
            self.rows("modlist.txt", ["-" + ff.MOD, "+" + ff.MOD, "+" + tr.FILL_MOD, "+Provider"])
            modops.go_face_forward(self.ctx, self.entries); ae(0, wp.call_count)
            wp.reset_mock(); modops.go_face_forward(self.ctx, self.entries)
            ae(0, wp.call_count); put(folder / ff.PLUGIN, tes4(["ZZ-Base.esp"]))
            modops.write_json(self.ctx.catalogue, {"entries": []}); (self.mp('Extra')).mkdir()
            put(self.mp("Extra") / "ZZ-Extra.esp", real_tes4())
            entries_extra = self.entries + [self.entry("Extra", plugins=["ZZ-Extra.esp"])]
            self.rows("modlist.txt", ["+" + ff.MOD, "+Extra", "+Provider"])
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*ZZ-Extra.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "ZZ-Extra.esp"])
            modops.go_face_forward(self.ctx, entries_extra); ae(1, wp.call_count)
            wp.reset_mock(); modops.go_face_forward(self.ctx, entries_extra)
            ae(0, wp.call_count)
            modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["  "]})
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*ZZ-Extra.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "ZZ-Extra.esp"])
            modops.go_face_forward(self.ctx, entries_extra); ae(1, wp.call_count)
            for fn, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
                rows = rtxt(self.pf(fn)).splitlines()
                ae([star + "ZZ-Base.esp", star + "ZZ-Extra.esp", star + ff.PLUGIN], rows[-3:])
            wp.reset_mock(); modops.go_face_forward(self.ctx, entries_extra)
            ae(0, wp.call_count); put(folder / ff.PLUGIN, tes4(["AA-Fill.esp"]))
            self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+" + ff.MOD, "+Provider"])
            self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
            self.rows("loadorder.txt", ["ZZ-Base.esp", ff.PLUGIN, "AA-Fill.esp"])
            modops.go_face_forward(self.ctx, self.entries); ae(1, wp.call_count)
            ae(["*ZZ-Base.esp", "*AA-Fill.esp", "*" + ff.PLUGIN], rtxt(self.pf("plugins.txt")).splitlines()[-3:])
class FillViewTests(_fill.ChtFillGoSmoke):
    def test_fill_then_face_forward_then_fill_keeps_the_fill(self):
        first = modops.generate_cht_fill(self.ctx); folder = self.mo2 / "mods" / ff.MOD; folder.mkdir()
        put(folder / ff.PLUGIN, plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]))], masters=("A.esp", first["plugins"][0])))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        profile = self.ctx.profile_dir
        for fn, line, prepend in (("modlist.txt", "+" + ff.MOD, True), ("plugins.txt", "*" + ff.PLUGIN, False), ("loadorder.txt", ff.PLUGIN, False)):
            txt = (profile / fn).read_text("utf-8-sig")
            put(profile / fn, (line + "\n" + txt) if prepend else (txt.rstrip("\n") + "\n" + line + "\n"))
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Extra": "額外"})
        put(self.mo2 / "mods" / "A" / "A.esp", plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]) + record("WEAP", 0x801,
            [tsub("FULL", z("Extra"))]))]))
        second = modops.generate_cht_fill(self.ctx); third = modops.generate_cht_fill(self.ctx)
        mods = rtxt(profile / "modlist.txt").splitlines()
        for fn in ("plugins.txt", "loadorder.txt"):
            rows = [r.lstrip("*") for r in rtxt(profile / fn).splitlines()]
            at(all(rows.index(pl) < rows.index(ff.PLUGIN) for pl in second["plugins"]), fn)
        at(not second.get("cached") and third["cached"] and mods.index("+" + ff.MOD) < mods.index("+" + tr.FILL_MOD)
                        and "*" + ff.PLUGIN in rtxt(profile / "plugins.txt")
                        and ff.PLUGIN not in self.receipt()["inputs"]["active_plugins"] and modops.repair_active_masters(self.ctx) == [])
    def test_fill_tail_order_with_header_face_forward_and_synthesis(self):
        first = modops.generate_cht_fill(self.ctx)
        folder = self.mo2 / "mods" / ff.MOD; folder.mkdir()
        put(folder / ff.PLUGIN, plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]))], masters=("A.esp", first["plugins"][0])))
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        profile = self.ctx.profile_dir
        sep = next(p.name for p in (self.mo2 / "mods").glob("自動產生*_separator"))
        def scramble(fill_plugins):
            self.profile(f"\n# Generated by Dragon Break Workshop\n+{tr.FILL_MOD}\n+{ff.MOD}\n+{ff.MOD}\n-{sep}\n+B\n+A\n",
                         "\n".join(["*A.esp", "*B.esp", "*" + ff.PLUGIN, *("*" + p for p in fill_plugins)]) + "\n")
            put(profile / "loadorder.txt", "\n".join(["A.esp", "B.esp", ff.PLUGIN, *fill_plugins]) + "\n")
        def assert_order(fill_plugins):
            mods = rtxt(profile / "modlist.txt").splitlines()
            ae((["", "# Generated by Dragon Break Workshop", "+" + ff.MOD, "+" + tr.FILL_MOD], 1), (mods[:4], mods.count("+" + ff.MOD)))
            for fn in ("plugins.txt", "loadorder.txt"):
                rows = [r.lstrip("*") for r in rtxt(profile / fn).splitlines() if r.strip()]
                ff_pos = rows.index(ff.PLUGIN)
                at(all(rows.index(pl) < ff_pos for pl in fill_plugins), fn)
            ae([], modops.repair_active_masters(self.ctx))
        scramble(first["plugins"]); cached = modops.generate_cht_fill(self.ctx)
        at(cached["cached"]); assert_order(cached["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Extra": "額外"})
        put(self.mo2 / "mods" / "A" / "A.esp", plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))]) + record("WEAP", 0x801,
            [tsub("FULL", z("Extra"))]))]))
        scramble(cached["plugins"]); rebuilt = modops.generate_cht_fill(self.ctx)
        af(rebuilt["cached"]); assert_order(rebuilt["plugins"])
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["  "]})
        scramble(rebuilt["plugins"]); fallback = modops.generate_cht_fill(self.ctx)
        at(fallback["cached"]); assert_order(fallback["plugins"])
for _name in unittest.TestLoader().getTestCaseNames(_fill.ChtFillGoSmoke): setattr(FillViewTests, _name, None)
class ContextAndTextureTests(unittest.TestCase):
    def test_context_and_facegeom_not_loaded(self):
        with tempfile.TemporaryDirectory(prefix="t4c_") as raw:
            base = Path(raw)
            class Ctx: profile_dir, mo2, game = base / "profile", base / "MO2", base / "Game"
            self.assertIsNone(ag._face_context(Ctx, "EasyNPC Output")); Ctx.profile_dir.mkdir()
            put(Ctx.profile_dir / "modlist.txt", "+High\n+Low\n-Off\n")
            put(Ctx.profile_dir / "plugins.txt", "*Skyrim.esm\nOff.esp\n*Mod.esp\n")
            ctx = ag._face_context(Ctx, "EasyNPC Output")
            ae((["Low", "High"], ["Skyrim.esm", "Mod.esp"], Ctx.game / "Data", "EasyNPC Output"), (ctx["mods_lowest_first"], ctx["plugin_names"],
                ctx["game_data"], ctx["output_mod"]))
        with tempfile.TemporaryDirectory(prefix="t4t_") as raw:
            mod = Path(raw)
            memo = {}
            fmt = "meshes/actors/character/facegendata/facegeom/faces.esp/%08x.nif"
            write_plugin(mod / "Faces.esp", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(), 0x00000900: npc()}})
            ae((None, "FACEGEN_NOT_LOADED", None, None), (tx._facegen_not_loaded(fmt % 0x800, mod, memo), tx._facegen_not_loaded(fmt % 0x900, mod, memo),
                tx._facegen_not_loaded("meshes/armor/x.nif", mod,
                memo), tx._facegen_not_loaded("meshes/actors/character/facegendata/facegeom/missing.esp/00000800.nif", mod, memo)))
# P3-T1: engine-accurate effective load order, load-order validator, lstring header flags and
ESM = 0x1
ESL = 0x200
LOCALIZED = 0x80
def plugin(groups=(), masters=(), flags=0):
    data = bytearray(plugin_bytes(list(groups), masters=masters)); struct.pack_into("<I", data, 8, flags)
    return bytes(data)
avif = lambda fid, text: group("AVIF", record("AVIF", fid, [tsub("FULL", z(text))]))
class Env(FakeMO2):
    def mod(self, name, files):
        for rel, data in files.items():
            p = self.mp(name) / rel; put(p, data if isinstance(data, bytes) else data.encode("utf-8"))
    def profile(self, mods_high_first, plugins, active=True):
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "# header\n" + "".join(f"+{m}\n" for m in mods_high_first))
        put(self.pf("plugins.txt"), "# header\n" + "".join(f"{'*' if active else ''}{p}\n" for p in plugins))
        put(self.pf("loadorder.txt"), "".join(f"{p}\n" for p in plugins))
    visible = lambda self: conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
class EffectiveOrder(Env, unittest.TestCase):
    def test_effective_order_fallback_and_sort_plugins(self):
        self.mod("Adamant", {"Adamant.esp": plugin()})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin(flags=ESM)})
        self.mod("Pack", {"Light.esl": plugin(flags=ESL), "Late.esm": plugin()})
        self.profile(["Pack", "USSEP", "Adamant"], ["Adamant.esp", "unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl"])
        names = conflicts.read_plugin_list(self.pf("plugins.txt"), active_only=True)
        ae(["unofficial skyrim special edition patch.esp", "Late.esm", "Light.esl", "Adamant.esp"], conflicts.effective_load_order(names, self.visible()))
        at(conflicts.is_master_plugin("X.ESM") and not conflicts.is_master_plugin("X.esp", self.base / "missing.esp"))
        order = modops.sort_plugins(self.ctx, [self.entry("Adamant", plugins=["Adamant.esp"], priority=1), self.entry("USSEP", plugins=["unofficial skyrim special edition patch.esp"], priority=2)], ["Adamant", "USSEP"])
        self.assertLess(order.index("unofficial skyrim special edition patch.esp"), order.index("Adamant.esp"))
class WinnerResolution(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Destruction")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin([avif(0x45A, "毀滅系法術")], ["Skyrim.esm"], flags=ESM)})
        self.profile(["USSEP", "Adamant"], ["Adamant.esp", "unofficial skyrim special edition patch.esp"])
    def test_winner_resolution_fill_and_unlisted_gap(self):
        sc = tr.scan_profile(self.ctx)
        ae((["unofficial skyrim special edition patch.esp", "Adamant.esp"], ["Destruction"], "Adamant.esp"),
            ([p["name"] for p in sc.parsed if p["name"] != "Skyrim.esm"], [g["text"] for g in sc.gaps], sc.parsed[sc.gaps[0]["parsed"]]["name"]))
        hand = self.base / "hand.json"
        wjson(hand, {"entries": {"Destruction": "毀滅系法術"}})
        res = tr.cht_pipeline(self.ctx, self.base / "o2", hand)
        ae((1, 1, 0), (res["coverage"]["before"]["EN"], res["fill"]["records"], res["coverage"]["after"]["EN"]))
        self.mod("Adamant", {"Adamant.esp": plugin([avif(0x45A, "Zzzz Unlisted Skill")], ["Skyrim.esm"])})
        self.mod("USSEP", {"unofficial skyrim special edition patch.esp": plugin([avif(0x45A, "未列出")], ["Skyrim.esm"], flags=ESM)})
        ae(["Zzzz Unlisted Skill"], [g["text"] for g in tr.scan_profile(self.ctx).gaps])
class LoadOrderValidator(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for m, kw in (("A", {"masters": ["B.esp"]}), ("B", {}), ("M", {"flags": ESM})): self.mod(m, {f"{m}.esp": plugin(**kw)})
    def problems(self, order):
        self.profile(["M", "B", "A"], order)
        return conflicts.load_order_problems(self.ctx.profile_dir, self.visible())
    def test_validator_cases(self):
        ae([], self.problems(["M.esp", "B.esp", "A.esp"]))
        p_m = self.problems(["B.esp", "M.esp", "A.esp"])
        at(
            (len(p_m) == 1 and "M.esp is master-flagged but listed after non-master B.esp" in p_m[0])
            and (["A.esp loads before its master B.esp in the effective load order"]) == (self.problems(["M.esp", "A.esp", "B.esp"]))
        )
        self.profile(["M", "B", "A"], ["B.esp", "M.esp"], active=False)
        ae([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        self.profile(["M", "B", "A"], ["B.esp", "M.esp", "A.esp"])
        with self.assertRaises(modops.ModopsError) as caught: modops.require_valid_load_order(self.ctx)
        at("invalid load order" in str(caught.exception) and not rjson(self.pf("modops-load-order.json"))["valid"])
        self.profile(["M", "B", "A"], ["M.esp", "B.esp", "A.esp"])
        modops.require_valid_load_order(self.ctx)
class LstringHeaderFlags(Env, unittest.TestCase):
    flags_of = lambda self, data: struct.unpack_from("<I", data, 8)[0]
    def test_repair_keeps_esm_and_esl(self):
        self.mod("CHT Pack", {"X.esp": plugin([avif(0x800, "Hello")], flags=ESM | ESL | LOCALIZED)})
        r1 = ls.find_defects(self.mo2, ["CHT Pack"])
        ae((["all_inline_localized"], ESM | ESL), ([r["class"] for r in r1], self.flags_of(ls.repair_row(self.mo2, ["CHT Pack"], r1[0])["X.esp"])))
        body = record("AVIF", 0x800, [tsub("FULL", z("Hello"))]) + record("AVIF", 0x801, [tsub("FULL", struct.pack("<I", 5))])
        self.mod("CHT Pack", {"X.esp": plugin([group("AVIF", body)], flags=ESM | ESL | LOCALIZED), "Strings/X_english.STRINGS": strings_file([(5, "Existing")])})
        r2 = ls.find_defects(self.mo2, ["CHT Pack"])
        ae((["inline_in_localized"], ESM | ESL | LOCALIZED), ([r["class"] for r in r2], self.flags_of(ls.repair_row(self.mo2, ["CHT Pack"], r2[0])["X.esp"])))
class GeneratorOwnership(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"
    def easynpc(self, data=None):
        data = data or plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("EasyNPC Output", {self.NAME: data, ".modops-autogen.json": json.dumps({"schema": "modops.easynpc-auto.v1", "files": {self.NAME: hashlib.sha256(data).hexdigest()}})})
    stale = lambda self: self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x900, "Old")], ["Skyrim.esm"])})
    def test_generator_ownership_and_stale_hiding(self):
        self.mod("zz - Stale CHT Overlay", {self.NAME: plugin([avif(0x800, "Hello")], flags=LOCALIZED)})
        ae([], ls.find_defects(self.mo2, ["zz - Stale CHT Overlay"])); self.easynpc()
        bad = plugin([avif(0x800, "Hello")], flags=LOCALIZED)
        self.mod("zz - Stale CHT Overlay", {self.NAME: bad, "Other.esp": bad})
        ae(["Other.esp"], [r["plugin"] for r in ls.find_defects(self.mo2, ["EasyNPC Output", "zz - Stale CHT Overlay"])])
        self.stale(); hand = self.base / "hand.json"
        wjson(hand, {"entries": {"Fresh": "新鮮", "Old": "舊的"}})
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        sr = tr.cht_pipeline(self.ctx, self.base / "o1", hand)
        ae((0, {"generator_output_not_owned": 1}), (sr["fill"]["records"], sr["fill"]["skipped"]["by_reason"]))
        self.profile(["EasyNPC Output", "zz - Stale CHT Overlay"], [self.NAME])
        ae(1, tr.cht_pipeline(self.ctx, self.base / "o2", hand)["fill"]["records"])
        self.profile(["zz - Stale CHT Overlay", "EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as c1: modops.require_generator_ownership(self.ctx)
        ain("not by its generator", str(c1.exception))
        rows = modops.hide_stale_generator_copies(self.ctx)
        stale_dir = self.mp('zz - Stale CHT Overlay')
        ae(([("zz - Stale CHT Overlay", self.NAME)], False, True), ([(r["mod"], r["plugin"]) for r in rows], (stale_dir / self.NAME).exists(),
            (stale_dir / (self.NAME + ".mohidden")).is_file()))
        modops.require_generator_ownership(self.ctx)
        ae([], modops.hide_stale_generator_copies(self.ctx))
        put(self.mp('EasyNPC Output') / self.NAME, b"tampered")
        self.profile(["EasyNPC Output"], [self.NAME])
        with self.assertRaises(modops.ModopsError) as c2: modops.require_generator_ownership(self.ctx)
        ain("differs from its receipt", str(c2.exception))
class HoistingFirstGoAndDynDolod(Env, unittest.TestCase):
    NAME = "NPC Appearances Merged.esp"
    def test_hoisting_implicit_and_sort_invisible(self):
        self.mod("A", {"A.esp": plugin()})
        self.mod("M", {"M.esp": plugin(masters=["A.esp"], flags=ESM)})
        self.mod("B", {"B.esp": plugin()}); self.profile(["B", "M", "A"], ["A.esp", "B.esp", "M.esp"])
        vis = self.visible()
        ae(({"a.esp"}, ["A.esp", "M.esp", "B.esp"]), (conflicts.hoisted_plugins(["A.esp", "B.esp", "M.esp"], vis), conflicts.effective_load_order(["A.esp",
            "B.esp", "M.esp"], vis)))
        self.profile(["B", "M", "A"], ["A.esp", "M.esp", "B.esp"])
        ae([], conflicts.load_order_problems(self.ctx.profile_dir, vis))
        self.profile(["M", "A"], ["M.esp", "A.esp"])
        ae(["M.esp loads before its master A.esp in the effective load order"], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        order = modops.sort_plugins(self.ctx, [self.entry(n, plugins=[f"{n}.esp"]) for n in ("B", "A", "M")], ["B", "A", "M"])
        at(order.index("A.esp") < order.index("M.esp") < order.index("B.esp"))
        self.profile(["B", "A", "M"], order)
        ae([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        self.profile(["B"], ["B.esp", "Missing.esm"])
        ae([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        ae(["Skyrim.esm", "HearthFires.esm", "Dragonborn.esm", "ccFish.esm", "ccCurios.esm", "Embers XD.esm"],
                         conflicts.effective_load_order(["Dragonborn.esm", "Embers XD.esm", "HearthFires.esm", "ccCurios.esm", "Skyrim.esm", "ccFish.esm"],
                             {}, implicit=_jl(
                             '["Skyrim.esm","Update.esm","Dawnguard.esm","HearthFires.esm","Dragonborn.esm","ccFish.esm","ccCurios'
                             '.esm"]'
                         )))
    def test_first_go_sequence_and_dyndolod_ownership(self):
        stale = plugin([avif(0x900, "Old")], ["Skyrim.esm"], flags=ESL)
        fresh = plugin([avif(0x900, "Fresh")], ["Skyrim.esm", "Inigo.esp"])
        self.mod("zz - Stale CHT Overlay", {self.NAME: stale})
        self.mod("EasyNPC Output", {self.NAME: fresh, ".modops-autogen.json": json.dumps({"files": {self.NAME: hashlib.sha256(fresh).hexdigest()}})})
        self.mod("Inigo", {"Inigo.esp": plugin(masters=["Skyrim.esm"])})
        mods = ["zz - Stale CHT Overlay", "EasyNPC Output", "Inigo"]
        self.profile(mods, [self.NAME, "Inigo.esp"])
        ae([], conflicts.load_order_problems(self.ctx.profile_dir, self.visible()))
        modops.hide_stale_generator_copies(self.ctx)
        ae(1, len(conflicts.load_order_problems(self.ctx.profile_dir, self.visible())))
        order = modops.sort_plugins(self.ctx, [self.entry(m, plugins=[]) for m in reversed(mods)], mods)
        self.assertLess(order.index("Inigo.esp"), order.index(self.NAME)); self.profile(mods, order)
        modops.require_valid_load_order(self.ctx); modops.require_generator_ownership(self.ctx)
        self.setUp(); out = plugin([avif(0x900, "Fresh")], ["Skyrim.esm"])
        self.mod("DynDOLOD Output - E115", {"DynDOLOD.esp": out, "Other.esp": out})
        self.mod("zz - FastLean", {"DynDOLOD.esp": plugin([avif(0x900, "Old")], ["Skyrim.esm"])})
        ae({"dyndolod.esp"}, set(conflicts.generator_owners(self.mo2 / "mods")))
        self.profile(["zz - FastLean", "DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        ae([("zz - FastLean", "DynDOLOD.esp")], [(r["mod"], r["plugin"]) for r in modops.hide_stale_generator_copies(self.ctx)])
        modops.require_generator_ownership(self.ctx); hand = self.base / "hand.json"
        wjson(hand, {"entries": {"Fresh": "新鮮"}})
        self.profile(["DynDOLOD Output - E115"], ["DynDOLOD.esp"])
        ae(1, tr.cht_pipeline(self.ctx, self.base / "o", hand)["fill"]["records"])
        self.setUp(); self.mod("My Generated", {"PGPatcher.esp": plugin(), "Plain.esp": plugin()})
        ae(({}, {"pgpatcher.esp"}), (conflicts.generator_owners(self.mo2 / "mods"), set(conflicts.generator_owners(self.mo2 / "mods",
            generated=["My Generated"]))))
# P3 T6: purple allowlist triage, go-visible purple gate, PGPatcher rerun token, lean safety.
ALLOWLIST = Path(__file__).resolve().parents[1] / 'config/texture-qa-allowlist.json'
report = lambda rows, status="COMPLETE": {"status": status, "rows": rows}
purple = lambda mod, mesh="meshes/a.nif": {"severity": "PURPLE", "mod": mod, "mesh": mesh}
class AllowlistData(unittest.TestCase):
    def test_allowlist_entries_rows_and_triaged_mods(self):
        allowed = tx._allowed_texture_references()
        data = rjson(ALLOWLIST)
        ae((len(data["entries"]), 6), (len(allowed), sum(1 for k in allowed if k[0] == "emissive gemstones 1.0 - subtle")))
        at(len(allowed) > 150 and all(len(r) > 20 for r in allowed.values()) and ("photo mode 3.0.4 1.7.99+", "meshes/photomode/fullscreen01.nif",
            "textures/screenshots/screenshot_0.dds") in allowed)
        mods = {k[0] for k in allowed}
        at(all(m in mods for m in ("sleepwalking into a nightmare - new daedric prince quest 1.0.9", "memorable bounties - witcher inspired quests 1.0.4",
            "lux", "azurite weathers iii")) and not any("pgpatcher" in m for m in mods))
class AllowlistScan(_tex.TextureSmoke):
    LUX_MESH = "meshes/dlc02/clutter/dlc2darkelflantern01love.nif"
    def test_allowlist_mod_scoped_scan(self):
        res = texture_qa(self.ctx, [self.add("Lux", mesh=self.LUX_MESH, raw=b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0textures\\effects\\other_n.dds\0")])
        res2 = texture_qa(self.ctx, [self.add("Some Other Mod", mesh=self.LUX_MESH, raw=b"BSShaderTextureSet\0textures\\effects\\glowsoft01_enbl.dds\0")])
        gate = purple_gate(res2)
        ae((1, 0, "PASS", 1, "FAIL", 1), (res["allowed_count"], res["purple_count"], purple_gate(res)["status"], res2["purple_count"], gate["status"],
            gate["purple_outside_allowlist"]), (res, res2))
class GateTests(unittest.TestCase):
    def test_gate_statuses_and_evidence(self):
        rows = [purple("PGPatcher Output"), purple("A"), purple("A", "meshes/b.nif"), {"severity": "DEGRADED", "mod": "A"}, {"severity": "UNREACHABLE", "mod": "B"}]
        gate = purple_gate(report(rows))
        partial = purple_gate(report(rows, "PARTIAL_TIME_LIMIT"))
        line = gate_line(gate)
        base = {**report([]), "archive_unverified": [{"path": "x.ba2", "reason": "BA2_UNVERIFIED"}]}
        ae(("PASS", "FAIL", 3, 1, "UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "PASS"),
                         (purple_gate(report([]))["status"], gate["status"], gate["purple_outside_allowlist"], gate["pgpatcher_purple"], partial["status"], purple_gate(None)["status"], purple_gate(base)["status"],
                          purple_gate(report([{"severity": "UNVERIFIED", "mod": "A", "reason": "ARCHIVE_OR_PATH_UNVERIFIED"}]))["status"], purple_gate(report([{"severity": "DEGRADED", "mod": "A"}, {"severity": "UNVERABLE" if False else "UNREACHABLE", "mod": "A"}]))["status"]))
        at("GATE purple outside allowlist 3 FAIL" in line and "PGPatcher Output 1" in line and "UNVERIFIED" in gate_line(partial))
class RunTextureQa(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp(); md(self.ctx.profile_dir)
    def run_with(self, value):
        out = io.StringIO()
        with pm("modops_vfs_engine.texture_qa", value), redirect_stdout(out): return modops.run_texture_qa(self.ctx, []), out.getvalue()
    def test_go_prints_gate_persists_and_handles_errors(self):
        _, text = self.run_with({"schema": "modops.textures.v2", "status": "COMPLETE", "purple_count": 1, "degraded_count": 0, "unreachable_count": 0, "scanned_meshes": 1, "rows": [purple("PGPatcher Output")]})
        saved = rjson(self.pf("modops-textures.json"))
        res, text2 = self.run_with(_jl(
            '{"schema":"modops.textures.v2","status":"COMPLETE","purple_count":0,"degraded_count":3,"unreachable_'
            'count":9,"scanned_meshes":1,"rows":[]}'
        ))
        at(
            ("GATE purple outside allowlist 1 FAIL" in text and "GATE purple outside allowlist 0 PASS" in text2)
            and (("FAIL", 1, 1, "PASS")) == ((saved["purple_gate"], saved["purple_outside_allowlist"], saved["purple_pgpatcher"], res["purple_gate"]))
        )
        with pm("modops_vfs_engine.texture_qa", se=OSError("x")), redirect_stdout(io.StringIO()):
            ae("UNVERIFIED", modops.run_texture_qa(self.ctx, [])["purple_gate"])
class CatalogueAndOrder(unittest.TestCase):
    def test_catalogue_exclusions_and_pgpatcher_priority(self):
        from modops_sort import pgpatcher_priority
        entries = json.loads((Path(__file__).resolve().parents[1] / 'config/modlist-catalog.json').read_text("utf-8"))["entries"]
        allowed = tx._allowed_texture_references()
        mods = {k[0] for k in allowed}
        cozy, kagouti, mead, v68, key = next(e for e in entries if e["name"] == "Cozy Campfires 1.0"), next(e for e in entries if e["name"].startswith("Kagoutis and Guars- Mihail")), next(e for e in entries if e["name"].startswith("Xocco3's Mead")), next(e for e in entries if e["name"].startswith("V68 T0 - Torch Permanent")), next(k for k in allowed if k[0].startswith("get on with it"))
        got = pgpatcher_priority(_jl(
            '["ModOps - CHT Fill","ModOps - CHT Lstring Repair","A","B","DynDOLOD Output - E115","Mid","EasyNPC O'
            'utput","Z","PGPatcher Output"]'
        ))
        ae((8, 8, {
            "meshes/actors/character/facegendata/facegeom/dawnguard.esm/000093a1.nif",
            "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.dds",
            "textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.tga",
        },
                          ["meshes/clutter/common/torchpermanent01.nif"], _jl(
                              '["ModOps - CHT Fill","ModOps - CHT Lstring Repair","DynDOLOD Output - E115","EasyNPC Output","PGPatc'
                              'her Output","A","B","Mid","Z"]'
                          ), ["A", "B"], got,
                          ["TexGen Output - E114", "xLODGen Terrain Output - E113", "PGPatcher Output", "Alpha", "EasyNPC Output Backup", "DynDOLOD Output Old"]),
                         (len(cozy["exclude_files"]), len(modops.normalized_exclusions(cozy)), set(modops.normalized_exclusions(kagouti)), modops.normalized_exclusions(v68), got, pgpatcher_priority(["A", "B"]), pgpatcher_priority(got),
                          pgpatcher_priority(["Alpha", "EasyNPC Output Backup", "TexGen Output - E114", "xLODGen Terrain Output - E113", "DynDOLOD Output Old", "PGPatcher Output"])))
        at("cozy campfires 1.0" not in mods and not any("torch permanent" in m for m in mods) and mead["enabled"] is False and mead["keep_installed"] is True
            and (mead.get("disabled_reason") or mead["exclude_reason"]) and not any(k[0].startswith("xocco3") for k in allowed)
            and allowed[key].startswith("unverified, vanilla placement"))
class LocalExclusionAndProfile(FakeMO2, unittest.TestCase):
    def test_local_exclude_files_and_non_local(self):
        mod = self.mp('Local Torch')
        nexus = self.mp('Nexus Mod/meshes')
        broken = mod / 'meshes/torch.nif'
        kept = mod / 'meshes/off.nif'
        for p in (broken, kept, nexus / "a.nif"):
            put(p, b"nif")
        entry = _jl('{"name":"Local Torch","kind":"local","enabled":true,"exclude_files":["meshes/torch.nif"]}')
        with po(modops, "snapshot") as snap:
            ae((1, []), (len(modops.hide_excluded_local_files(self.ctx, [entry])), modops.hide_excluded_local_files(self.ctx, [entry])))
            snap.assert_called_once(); ae([broken], snap.call_args.kwargs["mod_files"])
        at(not broken.exists() and rbytes(mod / "meshes" / "torch.nif.mohidden") == b"nif" and kept.is_file())
        ae(([], True), (modops.hide_excluded_local_files(self.ctx, [_jl('{"name":"Nexus Mod","kind":"nexus","exclude_files":["meshes/a.nif"]}')]),
            (nexus / "a.nif").is_file()))
    def test_write_profile_puts_pgpatcher_output_above_ordinary_mods(self):
        names = ["Alpha", "Beta", "DynDOLOD Output - E115", "PGPatcher Output", "Gamma"]
        entries = []
        for i, n in enumerate(names):
            md(self.mp(n))
            entries.append(self.entry(n, priority=i, kind="generated" if "Output" in n else "local"))
        modops.write_profile(self.ctx, entries)
        rows = [l[1:].strip() for l in (self.pf("modlist.txt")).read_text("utf-8-sig").splitlines() if l[:1] in "+-"]
        self.assertLess(rows.index("DynDOLOD Output - E115"), rows.index("PGPatcher Output"))
        for other in ("Alpha", "Beta", "Gamma"): self.assertLess(rows.index("PGPatcher Output"), rows.index(other))
class LocalHidden(FakeMO2, unittest.TestCase):
    def test_existing_mohidden(self):
        folder = self.mp('Local Torch/meshes'); md(folder)
        row = _jl('{"name":"Local Torch","kind":"local","enabled":true,"exclude_files":["meshes/torch.nif"]}')
        put(folder / "torch.nif", b"new"); put(folder / "torch.nif.mohidden", b"old")
        out = io.StringIO()
        with po(modops, "snapshot") as snap, redirect_stdout(out): hidden = modops.hide_excluded_local_files(self.ctx, [row])
        ae(([str(folder / "torch.nif")], {folder / "torch.nif", folder / "torch.nif.mohidden"}, b"new"),
                         (hidden, set(snap.call_args.kwargs["mod_files"]), rbytes(folder / "torch.nif.mohidden")))
        at(not (folder / "torch.nif").exists() and "snapshotted, then replaced" in out.getvalue())
class PgpatcherRerunAndLean(_lean.LeanBase, unittest.TestCase):
    def test_signature_and_lean_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "modops-textures.json"
            wjson(p, {"status": "COMPLETE", "rows": [purple("PGPatcher Output", "meshes/B.nif"), purple("PGPatcher Output", "meshes/a.nif"), purple("Other")]})
            old = hashlib.sha256(b"meshes/a.nif\nmeshes/b.nif").hexdigest()
            new = hashlib.sha256(("meshes/a.nif\nmeshes/b.nif\n" + PGPATCHER_RERUN_TOKEN).encode()).hexdigest()
            sig = pgpatcher_purple_signature(tmp); at(sig == new and sig != old)
            wjson(p, {"status": "COMPLETE", "rows": [purple("Other")]})
            self.assertIsNone(pgpatcher_purple_signature(tmp))
        mods = self.mo2 / "mods"
        files = [mods / 'Has Mesh/meshes/a.nif', mods / 'Has Mesh/textures/a.dds', mods / 'Unlisted Mod/textures/b.dds', mods / 'Unlisted Mod/textures/b_n.dds']
        for f in files: _lean.touch(f, age=400 * _lean.DAY)
        self.lean()
        data = rjson(self.ctx.profile_dir / "modops-lean.json")
        at(all(f.is_file() for f in files) and not any("mods" in i["path"].replace("\\", "/").split("/") for i in data["removed"]))
# go picks texture variants from detected hardware, in memory only.
GIB = 2**30
class TextureTierGo(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp(); md(self.ctx.profile_dir)
        self.entries = [self.entry("Tex Mod", kind="nexus", modid=7, fileid=300, archive="old.7z",
                                   variants=_jl('{"1K":100,"2K":{"fileid":200,"archive":"two.7z"},"4K":{"fileid":300,"archive":"four.7z"}}')), self.entry(
                                       "Plain Mod")]
        self.catalog(self.entries); self.raw = rbytes(self.base / "catalog.json")
    facts = lambda self, vram_gib, height: {"vram_bytes": None if vram_gib is None else vram_gib * GIB, "display_height": height}
    def run_tier(self, hardware):
        rows = modops.read_catalogue(self.ctx)
        out = io.StringIO()
        with po(modops_stability, "planning_hardware", hardware), redirect_stdout(out):
            modops.go_texture_tier(self.ctx, rows)
        return rows, out.getvalue()
    def installed(self, fileid):
        f = self.mp('Tex Mod'); md(f)
        wjson(f / ".modops-install.json", {"fileid": fileid})
    def marked(self):
        self.entries[0]["reinstall"] = "2026-11-25-4k-unpin"; self.catalog(self.entries)
    def bare_folder(self, meta_fileid=None):
        f = self.mp('Tex Mod'); md(f)
        put(f / "textures.dds", b"x")
        if meta_fileid is not None: put(f / "meta.ini", f"[General]\nmodid=7\nfileid={meta_fileid}\n")
    def test_tier_selection_unknown_error_and_stale(self):
        for vram, h, fid, arch, needle in ((32, 2160, 300, None, "texture tier 4K"), (12, 2160, 200, "two.7z", "texture tier 2K"), (32, 1080, 200, "two.7z", "texture tier 2K")):
            self.setUp(); rows, out = self.run_tier(self.facts(vram, h))
            tex = next(r for r in rows if r["name"] == "Tex Mod")
            at(tex["fileid"] == fid and needle in out and (arch is None or tex["archive"] == arch))
        ae(rbytes(self.base / "catalog.json"), self.raw)
        before = modops.read_catalogue(self.ctx); rows_u, out_u = self.run_tier(self.facts(None, None))
        at((rows_u, self.ctx._texture_tier) == (before, None) and "unknown" in out_u)
        out_err = io.StringIO()
        with po(modops_stability, "planning_hardware", se=RuntimeError("boom")), redirect_stdout(out_err):
            tier = modops.go_texture_tier(self.ctx, modops.read_catalogue(self.ctx))
        at((tier, self.ctx._texture_tier) == (None, None) and "unavailable" in out_err.getvalue())
        self.catalog(self.entries + [self.entry("Stale Mod", kind="nexus", modid=8, fileid=999, variants={"2K": 200, "4K": 300})])
        rows_s, out_s = self.run_tier(self.facts(32, 2160))
        at((next(r for r in rows_s if r["name"] == "Stale Mod")["fileid"], self.ctx._texture_stale) == (999, ["Stale Mod"]) and "1 stale_variant_map" in out_s)
    def test_install_decisions_optional_4k_and_reinstall_markers(self):
        self.run_tier(self.facts(12, 1080))
        tex = next(r for r in modops.read_catalogue(self.ctx) if r["name"] == "Tex Mod")
        ae(200, tex["fileid"]); folder = self.mp('Tex Mod')
        md(folder)
        wjson(folder / ".modops-install.json", {"fileid": 300, "install_rule_inputs": modops.install_rule_inputs(self.ctx.rules, tex)})
        with po(modops, "missing_payload", False), po(modops, "_install_transform_wrong", False), \
             po(modops, "_excluded_payload_reappeared", False), po(modops, "flattened_install", False):
            at(modops.requires_install(self.ctx, tex)); tex["fileid"] = 300
            wjson(folder / ".modops-install.json", {"fileid": 300, "install_rule_inputs": modops.install_rule_inputs(self.ctx.rules, tex)})
            af(modops.requires_install(self.ctx, tex))
        self.setUp(); self.installed(200)
        with po(modops, "resolve_nexus", {}) as probe:
            rows, _ = self.run_tier(self.facts(32, 2160))
        t_keep = next(r for r in rows if r["name"] == "Tex Mod")
        ae((200, "two.7z", 0, True, [("Tex Mod", 300)]),
                         (t_keep["fileid"], t_keep["archive"], probe.call_args.kwargs["wait_seconds"], probe.call_args.kwargs["inventory_only"], [(o["name"], o["fileid"]) for o in self.ctx._texture_optional]))
        page = self.base / "click.html"
        fixture.click_page([t_keep], page, optional=self.ctx._texture_optional)
        pt = rtxt(page)
        at("<h3>畫質升級" in pt and "file_id=300" in pt); self.setUp()
        self.installed(200)
        with po(modops, "resolve_nexus", {"Tex Mod": self.base / "a.7z"}):
            rows_up, _ = self.run_tier(self.facts(32, 2160))
        ae((300, []), (next(r for r in rows_up if r["name"] == "Tex Mod")["fileid"], self.ctx._texture_optional))
        self.setUp(); self.installed(200)
        with po(modops, "resolve_nexus", se=modops.ModopsError("x")):
            ae(200, next(r for r in self.run_tier(self.facts(32, 2160))[0] if r["name"] == "Tex Mod")["fileid"])
        self.ctx.verified_nexus_md5 = {"Other": "abc"}
        with po(modops, "resolve_nexus", se=lambda ctx, *a, **k: (setattr(ctx, "verified_nexus_md5", {}), {})[1]):
            self.run_tier(self.facts(32, 2160))
        ae({"Other": "abc"}, self.ctx.verified_nexus_md5); self.setUp()
        with po(modops, "resolve_nexus") as probe2:
            rows_cold, _ = self.run_tier(self.facts(32, 2160))
        ae((300, []), (next(r for r in rows_cold if r["name"] == "Tex Mod")["fileid"], self.ctx._texture_optional))
        probe2.assert_not_called()
        for setup_fn, nexus_ret, exp_fid, has_reinstall, exp_opt in (
            (lambda: self.bare_folder(200), {}, 200, False, [300]), (lambda: self.bare_folder(), {}, None, False, [300]),
            (lambda: self.bare_folder(), {"Tex Mod": self.base / "a.7z"}, 300, True, []), (lambda: self.installed(200), {}, 200, False, [300]),
            (lambda: self.installed(999), {}, None, False, [300]),
        ):
            with self.subTest(exp_fid=exp_fid, has_reinstall=has_reinstall, exp_opt=exp_opt):
                self.setUp(); self.marked(); setup_fn()
                with po(modops, "resolve_nexus", nexus_ret):
                    rows_m, _ = self.run_tier(self.facts(32, 2160))
                tm = next(r for r in rows_m if r["name"] == "Tex Mod")
                if exp_fid is not None: ae(exp_fid, tm["fileid"])
                ae((has_reinstall, exp_opt), ("reinstall" in tm, [o["fileid"] for o in self.ctx._texture_optional]))
                if setup_fn.__code__.co_consts == (None,) and not nexus_ret:
                    with po(modops, "missing_payload", False), po(modops, "_install_transform_wrong", False), \
                         po(modops, "_excluded_payload_reappeared", False), po(modops, "flattened_install", False):
                        af(modops.requires_install(self.ctx, tm))
