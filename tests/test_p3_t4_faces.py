"""P3 T4: EasyNPC face check (engine model, race defaults, regression gate) and facegen QA row."""
from pathlib import Path
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: E402,F401  (puts tools/ on sys.path)
from fixture import FakeMO2, modops  # noqa: E402
from test_smoke_sort import real_tes4, tes4  # noqa: E402
from easynpc_fixture import facegeom, make_bsa  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_easynpc_check as chk  # noqa: E402
import modops_faceforward as ff  # noqa: E402
import modops_textures as tx  # noqa: E402
import modops_translate as tr  # noqa: E402
import test_smoke_cht_fill_go as _fill  # noqa: E402
from test_smoke_translate import group, plugin_bytes, record, sub as tsub, z  # noqa: E402

NPC = 0x800
RACE = 0x100
HEAD_DEFAULT = 0x210   # race default head part, type 0
HEAD_HAIR = 0x211      # explicit head part, type 1
OUT = "NPC Appearances Merged.esp"


def sub(tag, payload):
    return tag + struct.pack("<H", len(payload)) + payload


def u32(value):
    return struct.pack("<I", value)


def acbs(traits=False):
    raw = bytearray(24)
    if traits:
        raw[18] = 1
    return bytes(raw)


def npc(face_ftst=0x300, parts=(HEAD_HAIR,), edid="Tester", traits=False, template=False):
    subs = [(b"EDID", edid.encode() + b"\0"), (b"ACBS", acbs(traits=traits)), (b"RNAM", u32(RACE))]
    if template:
        subs.append((b"TPLT", u32(0x900)))
    subs += [(b"PNAM", u32(p)) for p in parts]
    subs += [(b"FTST", u32(face_ftst)), (b"NAM9", struct.pack("<2f", 0.5, 0.25)), (b"TINI", b"\x02\x00")]
    return subs


def write_plugin(path, masters, groups, flags=0):
    """groups: {label bytes: {form id: [(tag, payload)]}}."""
    body = sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800))
    for name in masters:
        body += sub(b"MAST", name.encode("latin-1") + b"\0") + sub(b"DATA", b"\0" * 8)
    out = b"TES4" + struct.pack("<IIIIHH", len(body), flags, 0, 0, 44, 0) + body
    for label, records in groups.items():
        blob = b""
        for form, subs in records.items():
            data = b"".join(sub(t, p) for t, p in subs)
            blob += label + struct.pack("<IIIIHH", len(data), 0, form, 0, 44, 0) + data
        out += b"GRUP" + struct.pack("<I", 24 + len(blob)) + label + struct.pack("<IHHI", 0, 0, 0, 0) + blob
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)


def race_record():
    return [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_DEFAULT)),
            (b"FNAM", b""), (b"HEAD", u32(HEAD_DEFAULT))]


def tint(plugin, form):
    return "textures\\actors\\character\\facegendata\\facetint\\%s\\%08x.dds" % (plugin, form)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="t4_")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.mods = self.base / "mods"
        self.game = self.base / "Data"
        self.out = self.base / "out"
        self.out.mkdir()
        self.skyrim = {NPC: npc()}
        self.write_game()
        self.names = ["Skyrim.esm"]
        self.order = []

    def write_game(self):
        write_plugin(self.game / "Skyrim.esm", [], {
            b"RACE": {RACE: race_record()},
            b"HDPT": {HEAD_DEFAULT: [(b"PNAM", u32(0))], HEAD_HAIR: [(b"PNAM", u32(1))]},
            b"NPC_": self.skyrim})
        make_bsa(self.game / "Skyrim - Meshes0.bsa", [facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])

    def output(self, subs, bsa=()):
        write_plugin(self.out / OUT, ["Skyrim.esm"], {b"NPC_": {NPC: subs}})
        if bsa:
            make_bsa(self.out / "NPC Appearances Merged.bsa", list(bsa))

    def mod(self, name, plugin, subs, bsa=(), loose=()):
        write_plugin(self.mods / name / plugin, ["Skyrim.esm"], {b"NPC_": {NPC: subs}})
        if bsa:
            make_bsa(self.mods / name / (Path(plugin).stem + ".bsa"), list(bsa))
        for rel in loose:
            target = self.mods / name / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"x")
        self.order.append(name)
        self.names.append(plugin)

    def assess(self, names=None):
        names = list(names if names is not None else self.names)
        context = {"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game,
                   "plugin_names": names, "output_mod": "EasyNPC Output"}
        return chk.assess_output(self.out, "", context=context)


class FaceModelTests(Base):
    def test_race_default_head_parts_complete_the_record(self):
        # The vanilla NPC leaves the default head part type unset; EasyNPC writes it explicitly.
        self.output(npc(parts=(HEAD_HAIR, HEAD_DEFAULT)))
        cover = self.assess()["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])
        self.assertEqual([], cover["head_candidates"])

    def test_a_different_head_part_is_a_head_candidate(self):
        self.output(npc(parts=(0x212,)))
        cover = self.assess()["face_coverage"]
        self.assertEqual({"mismatch": 1}, cover["on"])
        self.assertEqual(["Tester"], [row["edid"] for row in cover["head_candidates"]])
        self.assertIn("PNAM", cover["head_candidates"][0]["fields"])
        self.assertEqual(0, cover["tint_only"])

    def test_tint_only_difference_is_counted_apart(self):
        self.output(npc() + [(b"TINI", b"\x09\x00")])
        cover = self.assess()["face_coverage"]
        self.assertEqual((1, 0), (cover["tint_only"], len(cover["head_candidates"])))

    def test_templated_npc_is_skipped(self):
        self.skyrim = {NPC: npc(traits=True, template=True)}
        self.write_game()
        self.output(npc(face_ftst=0x777, traits=True, template=True))
        cover = self.assess()["face_coverage"]
        self.assertEqual({"templated": 1}, cover["on"])
        self.assertFalse(cover["regression"])

    def test_no_context_skips_the_check(self):
        self.output(npc(face_ftst=0x777))
        verdict = chk.assess_output(self.out, "")
        self.assertTrue(verdict["complete"])
        self.assertNotIn("face_coverage", verdict)


class HeadTablesTests(Base):
    def test_race_override_of_the_later_plugin_wins_whichever_is_read_first(self):
        # Dawnguard overrides Skyrim's vampire race head parts; the table used to keep the plugin read
        # last (set iteration, hash seed), so 61 vampires flipped to a false PNAM mismatch in one run.
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"RACE": {
            RACE: [(b"EDID", b"R\0"), (b"NAM0", b""), (b"MNAM", b""), (b"HEAD", u32(HEAD_HAIR))]}})
        plugins = {"skyrim.esm": self.game / "Skyrim.esm", "dawnguard.esm": self.game / "Dawnguard.esm"}
        for first in ("skyrim.esm", "dawnguard.esm"):
            tables = chk.HeadTables(plugins, ["skyrim.esm", "dawnguard.esm"])
            tables._load(first)
            tables._load("dawnguard.esm" if first == "skyrim.esm" else "skyrim.esm")
            self.assertEqual(["skyrim.esm:000211"], tables.race_defaults("skyrim.esm:000100", False), first)


class EngineModelTests(Base):
    def test_non_origin_folder_is_never_a_provider(self):
        # OBIS-style copy under its own plugin folder: the engine reads skyrim.esm/ only.
        self.mod("Faces", "Faces.esp", npc(face_ftst=0x777),
                 loose=["meshes/actors/character/facegendata/facegeom/faces.esp/00000800.nif",
                        "textures/actors/character/facegendata/facetint/faces.esp/00000800.dds"])
        self.output(npc())
        self.names.append(OUT)
        cover = self.assess()["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])
        # Without the output, Faces.esp wins and the vanilla facegen no longer fits its record.
        self.assertEqual({"mismatch": 1}, cover["off"])

    def test_bsa_owner_record_is_the_facegen_source(self):
        self.mod("Faces", "Faces.esp", npc(face_ftst=0x777),
                 bsa=[facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
        self.output(npc(face_ftst=0x777))
        self.names.append(OUT)
        cover = self.assess()["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])
        self.assertEqual({"match": 1}, cover["off"])

    def test_archives_follow_plugin_load_order(self):
        self.mod("A", "A.esp", npc(face_ftst=0x701), bsa=[facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
        self.mod("B", "B.esp", npc(face_ftst=0x702), bsa=[facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
        self.output(npc(face_ftst=0x701))
        # Mod order says B is higher, but the plugin order puts A.esp last, so A's archive wins.
        self.names = ["Skyrim.esm", "B.esp", "A.esp", OUT]
        cover = self.assess()["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])

    def test_output_facegen_at_the_origin_folder_covers_the_change(self):
        self.output(npc(face_ftst=0x777), [facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
        self.names.append(OUT)
        verdict = self.assess()
        self.assertTrue(verdict["complete"], verdict["problems"])
        self.assertEqual({"match": 1}, verdict["face_coverage"]["on"])

    def test_regression_fails(self):
        # The output adds a mismatch the load order did not have: blocking.
        self.output(npc(face_ftst=0x777))
        self.names.append(OUT)
        verdict = self.assess()
        self.assertFalse(verdict["complete"])
        self.assertTrue(verdict["problems"][0].startswith("FACE_COVERAGE_REGRESSION"))
        cover = verdict["face_coverage"]
        self.assertEqual(({"mismatch": 1}, {"match": 1}), (cover["on"], cover["off"]))

    def test_equal_counts_with_and_without_the_output_pass(self):
        # Faces.esp already mismatches the vanilla facegen; the output copies its face.
        self.mod("Faces", "Faces.esp", npc(face_ftst=0x777))
        self.output(npc(face_ftst=0x777))
        self.names.append(OUT)
        verdict = self.assess()
        self.assertTrue(verdict["complete"], verdict["problems"])
        cover = verdict["face_coverage"]
        self.assertEqual((1, 1, False), (cover["on"]["mismatch"], cover["off"]["mismatch"], cover["regression"]))

    def test_later_plugin_override_is_counted(self):
        self.output(npc())
        self.mod("Late", "Late.esp", npc(face_ftst=0x555))
        self.names = ["Skyrim.esm", OUT, "Late.esp"]
        cover = self.assess()["face_coverage"]
        self.assertEqual(1, cover["overridden_later"])

    def test_game_archive_facegen_comes_from_the_dlc_winner(self):
        # Dawnguard overrides the vanilla NPC; the vanilla facegen was baked from that record.
        write_plugin(self.game / "Dawnguard.esm", ["Skyrim.esm"], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.output(npc(face_ftst=0x777))
        self.names = ["Skyrim.esm", "Dawnguard.esm", OUT]
        cover = self.assess(self.names)["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])

    def test_off_model_drops_plugins_that_master_the_output(self):
        write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", OUT], {b"NPC_": {NPC: npc(face_ftst=0x777)}})
        self.order.append("Patch")
        self.output(npc())
        self.names = ["Skyrim.esm", OUT, "Patch.esp"]
        cover = self.assess(self.names)["face_coverage"]
        # With the output on, Patch.esp (a dependant) wins and mismatches; off, the guard removes it.
        self.assertEqual({"mismatch": 1}, cover["on"])
        self.assertEqual({"match": 1}, cover["off"])

    def test_geom_without_tint_is_reported_even_when_the_record_matches(self):
        make_bsa(self.game / "Skyrim - Meshes0.bsa", [facegeom("skyrim.esm", NPC)])
        self.output(npc())
        self.assertEqual({"geom_no_tint": 1}, self.assess()["face_coverage"]["on"])

    def test_output_archive_ranks_below_a_loose_mod_file(self):
        self.mod("Faces", "Faces.esp", npc(face_ftst=0x777),
                 loose=["meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif",
                        "textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds"])
        self.output(npc(face_ftst=0x555), [facegeom("skyrim.esm", NPC), tint("skyrim.esm", NPC)])
        self.names.append(OUT)
        # The loose mod facegen (baked from Faces.esp) wins over the output archive, so the output
        # record no longer fits its source.
        self.assertEqual({"mismatch": 1}, self.assess()["face_coverage"]["on"])


class FaceForwardTests(Base):
    """Dangling head parts: detection, the copy, ordering and the no-flag case."""

    def subs(self, parts, extra=()):
        return ([(b"EDID", b"Vamp\x00"), (b"ACBS", acbs()), (b"RNAM", u32(RACE))]
                + [(b"PNAM", u32(p)) for p in parts]
                + [(b"FTST", u32(0x300)), (b"NAM9", struct.pack("<2f", 0.1, 0.2)), (b"TINI", b"\x05\x00")]
                + list(extra))

    def setUp(self):
        super().setUp()
        gone = 0x01000800  # head part of Gone.esp, which is not in the load order
        patch = self.subs([gone], [(b"SPLO", u32(0x02000800))])
        write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", "Gone.esp"], {b"NPC_": {NPC: patch}})
        fill = self.subs([gone], [(b"SPLO", u32(0x03000800)), (b"FULL", "吸血鬼".encode("utf-8") + b"\x00")])
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"], {b"NPC_": {NPC: fill}})
        self.order = ["Patch", "Fill"]
        self.names = ["Skyrim.esm", "Patch.esp", "Fill.esp"]
        self.state = self.base / "state.json"

    def load_order(self):
        return {"mods_dir": self.mods, "mods_lowest_first": self.order, "game_data": self.game,
                "plugin_names": self.names}

    def test_detects_a_winner_with_head_parts_that_no_plugin_defines(self):
        model = ff._load_order(self.load_order())
        flagged = ff.detect(model)
        self.assertEqual([(("skyrim.esm", "00000800"), "fill.esp", "skyrim.esm")],
                         [(k, w, s) for k, w, s, _ in flagged])

    def test_copy_replaces_only_face_subrecords_and_orders_after_the_fill(self):
        result = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("GENERATED", ["skyrim.esm:00000800"]), (result["status"], result["npcs"]))
        folder = self.mods / ff.MOD
        plugin = folder / ff.PLUGIN
        data = plugin.read_bytes()
        self.assertTrue(struct.unpack_from("<I", data, 8)[0] & 0x200)  # ESL flag
        masters, _ = ff._header(plugin)
        self.assertEqual(["Skyrim.esm", "Gone.esp", "Patch.esp", "Fill.esp"], masters)  # after the fill
        mine = ff._raw_npcs(plugin, {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        theirs = ff._raw_npcs(self.mods / "Fill" / "Fill.esp", {("skyrim.esm", "00000800")})[("skyrim.esm", "00000800")][1]
        keep = lambda subs: [(t, p) for t, p in subs if t not in ff.FACE_TAGS]  # noqa: E731
        self.assertEqual(keep(theirs), keep(mine))
        self.assertIn((b"FULL", "吸血鬼".encode("utf-8") + b"\x00"), mine)
        face = chk.npc_records(plugin)[("skyrim.esm", "00000800")]["face"]
        self.assertEqual([b"skyrim.esm:%06x" % HEAD_HAIR], [p for t, p in face if t == b"PNAM"])
        receipt = ff.json.loads((folder / ff.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(ff.hashlib.sha256(data).hexdigest(), receipt["files"][ff.PLUGIN])
        self.assertTrue(ff.owned(folder))

    def test_rerun_is_current_until_an_input_changes(self):
        ff.run(self.load_order(), self.base, self.state)
        self.assertEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])
        (self.mods / "Patch" / "Patch.esp").write_bytes((self.mods / "Patch" / "Patch.esp").read_bytes() + b"\x00")
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])

    def test_second_unchanged_go_does_not_rebuild_once_the_plugin_is_registered(self):
        self.names = self.names + ["ModOps - CHT Fill - Fill.esp"]  # the fill marks where inputs end
        first = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual("GENERATED", first["status"])
        built = (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns
        # write_profile has registered the plugin: plugins.txt now lists it, after the fill.
        self.names = self.names + [ff.PLUGIN, "Synthesis.esp"]
        second = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual("CURRENT", second["status"])
        self.assertEqual(built, (self.mods / ff.MOD / ff.PLUGIN).stat().st_mtime_ns)

    def test_same_size_content_change_of_a_winner_rebuilds(self):
        ff.run(self.load_order(), self.base, self.state)
        fill = self.mods / "Fill" / "Fill.esp"
        data = bytearray(fill.read_bytes())
        data[-1] ^= 0x01  # same size, different content
        before = fill.stat().st_mtime_ns
        fill.write_bytes(bytes(data))
        os.utime(fill, ns=(before + 10**9, before + 10**9))  # same-size write inside one tick keeps mtime
        self.assertNotEqual("CURRENT", ff.run(self.load_order(), self.base, self.state)["status"])

    def test_localized_winner_is_skipped_and_reported(self):
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"],
                     {b"NPC_": {NPC: self.subs([0x01000800])}}, flags=0x80)
        result = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual("UNFIXABLE", result["status"])
        self.assertEqual([("skyrim.esm:00000800", "LOCALIZED_WINNER")], [tuple(row) for row in result["unfixed"]])
        self.assertFalse((self.mods / ff.MOD).exists())

    def test_face_subrecords_follow_the_canonical_npc_order(self):
        extra = [(b"SPLO", u32(0x03000800)), (b"ZNAM", u32(0x1)), (b"NAM5", b"AA"), (b"CRIF", b"BBBB")]
        write_plugin(self.mods / "Fill" / "Fill.esp", ["Skyrim.esm", "Gone.esp", "Patch.esp"],
                     {b"NPC_": {NPC: self.subs([0x01000800], extra)}})
        ff.run(self.load_order(), self.base, self.state)
        key = ("skyrim.esm", "00000800")
        subs = ff._raw_npcs(self.mods / ff.MOD / ff.PLUGIN, {key})[key][1]
        self.assertEqual([b"EDID", b"ACBS", b"RNAM", b"PNAM", b"SPLO", b"ZNAM", b"NAM5", b"CRIF",
                          b"FTST", b"NAM9", b"TINI"], [t for t, _ in subs])

    def test_no_flagged_npcs_writes_no_plugin_and_removes_a_stale_one(self):
        ff.run(self.load_order(), self.base, self.state)
        self.assertTrue((self.mods / ff.MOD / ff.PLUGIN).is_file())
        # Fixing the dangling head part leaves nothing to forward.
        for plugin, masters in (("Patch", ["Skyrim.esm"]), ("Fill", ["Skyrim.esm", "Patch.esp"])):
            write_plugin(self.mods / plugin / (plugin + ".esp"), masters, {b"NPC_": {NPC: self.subs([HEAD_HAIR])}})
        result = ff.run(self.load_order(), self.base, self.state)
        self.assertEqual(("NONE_FLAGGED", []), (result["status"], result["npcs"]))
        self.assertFalse((self.mods / ff.MOD).exists())

    def test_foreign_folder_is_never_touched(self):
        (self.mods / ff.MOD).mkdir(parents=True)
        (self.mods / ff.MOD / "owner.txt").write_text("mine", encoding="utf-8")
        self.assertEqual("FOREIGN_FOLDER", ff.run(self.load_order(), self.base, self.state)["status"])
        self.assertTrue((self.mods / ff.MOD / "owner.txt").is_file())

    def test_switch_off_removes_the_mod(self):
        ff.run(self.load_order(), self.base, self.state)
        self.assertEqual("DISABLED", ff.run(self.load_order(), self.base, self.state, enabled=False)["status"])
        self.assertFalse((self.mods / ff.MOD).exists())


class FaceForwardProfileTests(FakeMO2, unittest.TestCase):
    """write_profile keeps the owned Face Forward mod above the fill and its plugin after the fill."""

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        light = bytearray(real_tes4())
        struct.pack_into("<I", light, 8, 0x200)
        fill = self.mo2 / "mods" / tr.FILL_MOD
        fill.mkdir()
        (fill / "AA-Fill.esp").write_bytes(bytes(light))
        modops.write_json(fill / ".modops-cht-fill.json", {
            "schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "plugins": ["AA-Fill.esp"]})
        forward = self.mo2 / "mods" / ff.MOD
        forward.mkdir()
        (forward / "AA-Forward.esp").write_bytes(tes4(["AA-Fill.esp"]))
        modops.write_json(forward / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": ["AA-Forward.esp"]})
        provider = self.mo2 / "mods" / "Provider"
        provider.mkdir()
        (provider / "ZZ-Base.esp").write_bytes(real_tes4())
        self.entries = [self.entry("Provider", plugins=["ZZ-Base.esp"])]
        self.rows("modlist.txt", ["+" + tr.FILL_MOD, "+Provider"])
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*AA-Fill.esp"])
        self.rows("loadorder.txt", ["ZZ-Base.esp", "AA-Fill.esp"])

    def rows(self, name, lines):
        (self.ctx.profile_dir / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_forward_plugin_loads_after_the_fill_and_mod_is_registered(self):
        modops.write_profile(self.ctx, self.entries)
        mods = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        active = [row[1:] for row in plugins if row.startswith("*")]
        self.assertIn("+" + ff.MOD, mods)
        self.assertEqual(["ZZ-Base.esp", "AA-Fill.esp", "AA-Forward.esp"], active)

    def test_owner_disabled_forward_mod_stays_disabled(self):
        self.rows("modlist.txt", ["-" + ff.MOD, "+" + tr.FILL_MOD, "+Provider"])
        modops.write_profile(self.ctx, self.entries)
        mods = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-" + ff.MOD, mods)
        self.assertNotIn("*AA-Forward.esp", plugins)

    def test_failed_run_deactivates_the_plugin(self):
        self.rows("plugins.txt", ["*ZZ-Base.esp", "*" + ff.PLUGIN, "*AA-Fill.esp"])
        original = ff.run

        def boom(*args, **kwargs):
            raise RuntimeError("simulated")

        ff.run = boom
        try:
            self.assertIsNone(modops.go_face_forward(self.ctx, self.entries))
        finally:
            ff.run = original
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(["*ZZ-Base.esp", ff.PLUGIN, "*AA-Fill.esp"], plugins)


class FillViewTests(_fill.ChtFillGoSmoke):
    """The fill-free view of generate_cht_fill drops Face Forward like Synthesis (fill, forward, fill)."""

    def test_fill_then_face_forward_then_fill_keeps_the_fill(self):
        first = modops.generate_cht_fill(self.ctx)
        folder = self.mo2 / "mods" / ff.MOD
        folder.mkdir()
        item = record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))])
        data = plugin_bytes([group("WEAP", item)], masters=("A.esp", first["plugins"][0]))
        (folder / ff.PLUGIN).write_bytes(data)
        modops.write_json(folder / ff.RECEIPT, {"schema": ff.SCHEMA, "mod": ff.MOD, "plugins": [ff.PLUGIN]})
        profile = self.ctx.profile_dir
        mods = (profile / "modlist.txt").read_text(encoding="utf-8-sig")
        plugins = (profile / "plugins.txt").read_text(encoding="utf-8-sig")
        loads = (profile / "loadorder.txt").read_text(encoding="utf-8-sig")
        (profile / "modlist.txt").write_text("+" + ff.MOD + "\n" + mods, encoding="utf-8")
        (profile / "plugins.txt").write_text(plugins.rstrip("\n") + "\n*" + ff.PLUGIN + "\n", encoding="utf-8")
        (profile / "loadorder.txt").write_text(loads.rstrip("\n") + "\n" + ff.PLUGIN + "\n", encoding="utf-8")
        # Edit a fill input so the fill really rebuilds instead of reporting cached.
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Extra": "額外"})
        (self.mo2 / "mods" / "A" / "A.esp").write_bytes(
            plugin_bytes([group("WEAP", record("WEAP", 0x800, [tsub("FULL", z("Iron Sword"))])
                                + record("WEAP", 0x801, [tsub("FULL", z("Extra"))]))]))
        second = modops.generate_cht_fill(self.ctx)  # must not raise "active master order invalid"
        self.assertFalse(second.get("cached"))
        self.assertIn("+" + ff.MOD, (profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertIn("*" + ff.PLUGIN, (profile / "plugins.txt").read_text(encoding="utf-8"))
        self.assertIn("+" + tr.FILL_MOD, (profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])  # no toggling on the next run
        # Face Forward is not a fill input.
        self.assertNotIn(ff.PLUGIN, self.receipt()["inputs"]["active_plugins"])


for _name in unittest.TestLoader().getTestCaseNames(_fill.ChtFillGoSmoke):
    setattr(FillViewTests, _name, None)  # the inherited tests already run in their own module


class ContextAndTextureTests(unittest.TestCase):
    def test_context_has_load_order_and_output_mod(self):
        with tempfile.TemporaryDirectory(prefix="t4c_") as raw:
            base = Path(raw)

            class Ctx:
                profile_dir = base / "profile"
                mo2 = base / "MO2"
                game = base / "Game"

            self.assertIsNone(ag._face_context(Ctx, "EasyNPC Output"))
            Ctx.profile_dir.mkdir()
            (Ctx.profile_dir / "modlist.txt").write_text("+High\n+Low\n-Off\n", encoding="utf-8")
            (Ctx.profile_dir / "plugins.txt").write_text("*Skyrim.esm\nOff.esp\n*Mod.esp\n", encoding="utf-8")
            context = ag._face_context(Ctx, "EasyNPC Output")
            self.assertEqual(["Low", "High"], context["mods_lowest_first"])
            self.assertEqual(["Skyrim.esm", "Mod.esp"], context["plugin_names"])
            self.assertEqual((Ctx.game / "Data", "EasyNPC Output"), (context["game_data"], context["output_mod"]))

    def test_facegeom_in_a_folder_without_own_record_is_not_loaded(self):
        with tempfile.TemporaryDirectory(prefix="t4t_") as raw:
            mod = Path(raw)
            # Faces.esp owns 0x800 (index 1 = itself); 0x900 is an override of Skyrim.esm.
            write_plugin(mod / "Faces.esp", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(), 0x00000900: npc()}})
            memo = {}
            base = "meshes/actors/character/facegendata/facegeom/faces.esp/%08x.nif"
            self.assertIsNone(tx._facegen_not_loaded(base % 0x800, mod, memo))
            self.assertEqual("FACEGEN_NOT_LOADED", tx._facegen_not_loaded(base % 0x900, mod, memo))
            self.assertIsNone(tx._facegen_not_loaded("meshes/armor/x.nif", mod, memo))
            self.assertIsNone(tx._facegen_not_loaded(
                "meshes/actors/character/facegendata/facegeom/missing.esp/00000800.nif", mod, memo))


if __name__ == "__main__":
    unittest.main()
