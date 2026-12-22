"""M2 classic MCM globals, ESPFE, owned-mod swap and McmRecorder config watch."""
import json, os, struct, sys, tempfile, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
import modops_classic_mcm as mcm
import modops_fastpath as fp

# M2-W3 offline suite: Q2 ESPFE GLOB overrides.

def master_plugin(own, masters=()):
    """A master whose own GLOB records use the top byte len(masters)."""
    return mcm.build_espfe(list(masters), sorted((len(masters) << 24 | fid, e, f, v) for fid, e, f, v in own))

class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dbw-m2w3-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.data, self.mods, self.tools, self.cfg = root / "data", root / "mods", root / "toolroot", root / "cfg"
        for d in (self.data, self.mods, self.tools, self.cfg):
            d.mkdir()
        (self.data / "Simple Taxes.esp").write_bytes(master_plugin([(0x800, "STGlobRate", "f", 0.5), (0x801, "STGlobOn", "s", 1.0)]))
        (self.data / "OBIS SE.esp").write_bytes(master_plugin([(0x900, "OBISChance", "l", 25.0)], ["Skyrim.esm"]))
        self.ctx = SimpleNamespace(data_dir=self.data, mods_dir=self.mods, tool_root=self.tools, vfs_providers=[],
                                   load_order=["Skyrim.esm", "OBIS SE.esp", "Simple Taxes.esp"])
        self.specs = {"globals": [{"master": "Simple Taxes.esp", "formid": 0x800, "value": 0.25},
                                  {"master": "OBIS SE.esp", "formid": 0x01000900, "value": 10},
                                  {"master": "Simple Taxes.esp", "formid": 0x801, "value": 0}]}

class EspfeTests(Fixture):
    def test_tes4_flag_is_esl_only_and_name_is_esp(self):
        out = mcm.compile_classic_glob_espfe(self.ctx, self.specs, dry_run=True)
        tag, _, flags = struct.unpack_from("<4sII", out["bytes"], 0)
        self.assertEqual((b"TES4", 0x00000200), (tag, flags))
        self.assertNotEqual(0x00000201, flags)
        self.assertEqual(0, flags & 1)
        self.assertTrue(out["plugin"].endswith(".esp") and mcm.CLASSIC_ESP_NAME == "ModOps - Classic MCM Globals.esp")

    def test_fnam_copied_from_master_masters_in_load_order_and_overrides_only(self):
        data = mcm.compile_classic_glob_espfe(self.ctx, self.specs, dry_run=True)["bytes"]
        _, masters, globs = mcm.read_plugin(data)
        self.assertEqual(["OBIS SE.esp", "Simple Taxes.esp"], masters)
        self.assertEqual({0x00000900: ("OBISChance", "l", 10.0), 0x01000800: ("STGlobRate", "f", 0.25),
                          0x01000801: ("STGlobOn", "s", 0.0)}, globs)
        self.assertTrue(all(fid >> 24 < len(masters) for fid in globs))
        hedr = data[24:24 + 6 + 12]
        self.assertEqual((b"HEDR", 4), (hedr[:4], struct.unpack_from("<fII", hedr, 6)[1]))
        self.assertAlmostEqual(1.71, struct.unpack_from("<f", hedr, 6)[0], places=5)

    def test_bytes_are_deterministic_and_round_trip(self):
        one = mcm.compile_classic_glob_espfe(self.ctx, self.specs, dry_run=True)["bytes"]
        two = mcm.compile_classic_glob_espfe(self.ctx, dict(self.specs, globals=self.specs["globals"][::-1]), dry_run=True)["bytes"]
        _, masters, globs = mcm.read_plugin(one)
        self.assertEqual(one, two)
        self.assertEqual(one, mcm.build_espfe(masters, sorted((fid,) + rec for fid, rec in globs.items())))

    def test_fail_closed_cases(self):
        cases = {"Q2_MASTER_MISSING": {"master": "Missing.esp", "formid": 0x800, "value": 1},
                 "Q2_FORMID_NOT_OVERRIDE": {"master": "Simple Taxes.esp", "formid": 0x999, "value": 1},
                 "Q2_VALUE_TYPE": {"master": "Simple Taxes.esp", "formid": 0x801, "value": 1.5},
                 "Q2_FORMID_NOT_OVERRIDE$": {"master": "Simple Taxes.esp", "formid": 0x800, "edid": "Moved", "value": 1}}  # edid drift
        for code, row in cases.items():
            with self.subTest(code), self.assertRaisesRegex(ValueError, code):
                mcm.compile_classic_glob_espfe(self.ctx, {"globals": [row]}, dry_run=True)
        with self.assertRaisesRegex(ValueError, "Q2_DUPLICATE_GLOBAL"):
            mcm.compile_classic_glob_espfe(self.ctx, {"globals": self.specs["globals"][:1] * 2}, dry_run=True)
        (self.data / "Over.esp").write_bytes(mcm.build_espfe(["Skyrim.esm"], [(0x00000800, "SkyOwned", "f", 1.0)]))
        self.ctx.load_order.append("Over.esp")
        with self.assertRaisesRegex(ValueError, "Q2_FORMID_NOT_OVERRIDE"):
            mcm.compile_classic_glob_espfe(self.ctx, {"globals": [{"master": "Over.esp", "formid": 0x800, "value": 1}]}, dry_run=True)

    def test_q2_esp_is_pure_glob_overrides(self):
        data = mcm.compile_classic_glob_espfe(self.ctx, self.specs, dry_run=True)["bytes"]
        self.assertEqual([b"TES4", b"GRUP", b"GLOB", b"GLOB", b"GLOB"], tags(data))
        self.assertNotIn(b"QUST", data)
        self.assertNotIn(b"VMAD", data)
        empty = mcm.build_espfe(["Skyrim.esm"], [])
        self.assertEqual(([b"TES4"], 0), (tags(empty), struct.unpack_from("<fII", empty, 30)[1]))

    def test_commit_writes_only_the_owned_mod(self):
        mcm.compile_classic_glob_espfe(self.ctx, self.specs)
        mod = self.mods / mcm.CLASSIC_MOD_NAME
        self.assertTrue((mod / mcm.CLASSIC_ESP_NAME).is_file())
        self.assertEqual([mcm.CLASSIC_MOD_NAME], sorted(p.name for p in self.mods.iterdir()))

class GoClassicMcmTests(unittest.TestCase):
    def test_go_compiles_morehud_glob_once_and_retires_it_with_its_master(self):
        with tempfile.TemporaryDirectory(prefix="dbw-q2go-") as tmp:
            mo2 = Path(tmp)
            (src := mo2 / "mods" / "moreHUD").mkdir(parents=True)
            (prof := mo2 / "profiles" / "P").mkdir(parents=True)
            src.joinpath("AHZmoreHUD.esp").write_bytes(master_plugin([(0x22ED, "AHZShowIngredientWidget", "s", 1.0), (0x10FDA, "AHZIngredientsWidgetStyle", "s", 0.0)], ["Skyrim.esm"]))
            for fn, text in (("modlist.txt", "# h\n+moreHUD\n"), ("plugins.txt", "*AHZmoreHUD.esp\n"), ("loadorder.txt", "AHZmoreHUD.esp\n")): (prof / fn).write_text(text, encoding="utf-8")
            ctx, esp = SimpleNamespace(mo2=mo2, profile_dir=prof, game=None, dry=False), mo2 / "mods" / mcm.CLASSIC_MOD_NAME / mcm.CLASSIC_ESP_NAME
            status = modops.go_classic_mcm(ctx)["status"]
            self.assertEqual(("GENERATED", (0x200, ["AHZmoreHUD.esp"], {0x22ED: ("AHZShowIngredientWidget", "s", 0.0)})), (status, mcm.read_plugin(esp.read_bytes())))
            stamp, rows = esp.stat().st_mtime_ns, lambda: [(prof / fn).read_text(encoding="utf-8").splitlines() for fn in ("modlist.txt", "plugins.txt", "loadorder.txt")]
            self.assertEqual(("CURRENT", stamp), (modops.go_classic_mcm(ctx)["status"], esp.stat().st_mtime_ns))  # unchanged input: no rewrite
            self.assertEqual([["# h", "+moreHUD", "+" + mcm.CLASSIC_MOD_NAME], ["*AHZmoreHUD.esp", "*" + mcm.CLASSIC_ESP_NAME], ["AHZmoreHUD.esp", mcm.CLASSIC_ESP_NAME]], rows())
            (prof / "plugins.txt").write_text("AHZmoreHUD.esp\n*" + mcm.CLASSIC_ESP_NAME + "\n", encoding="utf-8")
            self.assertEqual(({"status": "OFF", "globals": 0}, False, True), (modops.go_classic_mcm(ctx), esp.exists(), esp.parent.is_dir()))
            self.assertEqual([["# h", "+moreHUD"], ["AHZmoreHUD.esp"], ["AHZmoreHUD.esp"]], rows())
            (prof / "plugins.txt").write_text("*AHZmoreHUD.esp\n", encoding="utf-8")
            src.joinpath("AHZmoreHUD.esp").write_bytes(master_plugin([(0x22ED, "WrongEdid", "s", 1.0)], ["Skyrim.esm"]))
            self.assertEqual(({"status": "OFF", "globals": 0}, False, True), (modops.go_classic_mcm(ctx), esp.exists(), esp.parent.is_dir()))
    def test_off_creates_the_empty_mod_folder_only_for_a_catalogued_row(self):
        with tempfile.TemporaryDirectory(prefix="dbw-q2off-") as tmp:
            ctx = SimpleNamespace(mo2=Path(tmp), profile_dir=Path(tmp), game=None, dry=False, catalogue=Path(tmp) / "catalogue.json")
            for name, made in (("Other Mod", False), (mcm.CLASSIC_MOD_NAME, True)):
                modops.write_json(ctx.catalogue, {"mods": [{"name": name}]})
                self.assertEqual(("OFF", made), (modops.go_classic_mcm(ctx)["status"], (ctx.mo2 / "mods" / mcm.CLASSIC_MOD_NAME).is_dir()))

def tags(data):
    """Top-level record and GRUP tags, then the records inside each GRUP, in file order."""
    out, pos = [], 0
    while pos + 24 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, pos)
        out.append(tag)
        pos += 24 if tag == b"GRUP" else 24 + size
    return out

class ReadPluginU2Tests(unittest.TestCase):
    def test_compressed_glob_and_missing_fltv(self):
        body = mcm._sub(b"EDID", b"Zip\0") + mcm._sub(b"FNAM", b"l") + mcm._sub(b"FLTV", struct.pack("<f", 3.0))
        packed = mcm._rec(b"GLOB", 0x801, struct.pack("<I", len(body)) + zlib.compress(body), 0x40000)
        bare = mcm._rec(b"GLOB", 0x802, mcm._sub(b"EDID", b"Bare\0") + mcm._sub(b"FNAM", b"s"))
        data = mcm._plugin([], b"GLOB", [packed, bare], 0)
        self.assertEqual({0x801: ("Zip", "l", 3.0), 0x802: ("Bare", "s", 0.0)}, mcm.read_plugin(data)[2])

class PapyrusPatchTests(Fixture):
    def seed_existing(self):
        mod = self.mods / mcm.CLASSIC_MOD_NAME
        (mod / "Scripts").mkdir(parents=True)
        (mod / mcm.CLASSIC_ESP_NAME).write_bytes(b"old esp")
        (mod / "Scripts" / "ModOpsClassicMcmInit.pex").write_bytes(b"old pex")
        return mod

    def snapshot(self, mod):
        return {str(p.relative_to(mod)): p.read_bytes() for p in mod.rglob("*") if p.is_file()}


    def flaky_replace(self):
        real = os.replace
        def flaky(a, b):
            if str(a).endswith(".staging"):
                raise OSError("disk full")
            return real(a, b)
        return mock.patch.object(mcm.os, "replace", flaky)


    def test_crashed_swap_backup_is_never_deleted(self):
        mod = self.seed_existing()
        before = self.snapshot(mod)
        os.replace(mod, mod.with_name(mod.name + ".rollback"))
        with self.flaky_replace(), self.assertRaises(OSError):
            mcm._commit(mod, {"x.txt": b"x"})
        self.assertEqual(before, self.snapshot(mod))
        mcm._commit(mod, {"x.txt": b"x"})
        self.assertEqual({"x.txt": b"x"}, self.snapshot(mod))
        self.assertEqual([mcm.CLASSIC_MOD_NAME], sorted(p.name for p in self.mods.iterdir()))

class ToolManifestTests(unittest.TestCase):
    def test_manifests_are_unpinned_until_owner_pins(self):
        for name in ("champollion", "caprica"):
            spec = json.loads((ROOT / "config" / "tools" / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual("", spec["sha256"])
            self.assertTrue(all(isinstance(a, str) for a in spec["argv"]) and spec["argv"][0] == "{exe}")
        self.assertIn("--all-warnings-as-errors", json.loads((ROOT / "config" / "tools" / "caprica.json").read_text(encoding="utf-8"))["argv"])


# M2-W3 offline suite: universal 7-surface shadow cleanup, MCM Recorder 1.0.7 dual layout, autorun gates, and config closure.

class ConfigHardeningTests(unittest.TestCase):
    def test_recorder_dual_layout_watched_by_fastpath(self):
        with tempfile.TemporaryDirectory(prefix="dbw-m2w3-") as tmp:
            root = Path(tmp)
            profile_dir, game_dir, mo2_dir = root / "profile", root / "game", root / "mo2"
            data_dir = game_dir / "Data"
            profile_dir.mkdir(parents=True)
            data_dir.mkdir(parents=True)
            (mo2_dir / "overwrite").mkdir(parents=True)
            for rel in ("McmRecorder/ModOps - SkyUI.json", "McmRecorder/ModOps - SkyUI/SkyUI.json"):
                (dest := data_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"{}")
            ctx = SimpleNamespace(profile_dir=profile_dir, game=game_dir, mo2=mo2_dir)
            watched = fp.config_watch(ctx)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI.json", watched)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI/SkyUI.json", watched)
