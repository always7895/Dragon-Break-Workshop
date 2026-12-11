"""M2 classic MCM globals, ESPFE, Papyrus patches, BSA/PEX, hotkeys, registry and universal config closure."""
import hashlib, json, os, random, struct, subprocess, sys, tempfile, types, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_classic_mcm as mcm, modops_config_engine as cfg
import modops_fastpath as fp

# M2-W3 offline suite: Q2 ESPFE GLOB overrides, Q3 Caprica patch rollback, and hotkey bijection v2.
TOOLS = ROOT / "tools"

def master_plugin(own, masters=()):
    """A master whose own GLOB records use the top byte len(masters)."""
    return mcm.build_espfe(list(masters), sorted((len(masters) << 24 | fid, e, f, v) for fid, e, f, v in own))

def bsa(files, *, compress=False, embed=False):
    """Minimal BSA v105 with one folder: files = {name: bytes}."""
    flags = 3 | (4 if compress else 0) | (0x100 if embed else 0)
    folder = b"scripts"
    names = b"".join(n.encode() + b"\0" for n in files)
    head_len, folder_rec = 36, 24
    block = bytes([len(folder) + 1]) + folder + b"\0"
    data_start = head_len + folder_rec + len(block) + 16 * len(files) + len(names)
    recs, blobs, off = b"", b"", data_start
    for name, payload in files.items():
        blob = (bytes([len("scripts\\" + name)]) + ("scripts\\" + name).encode()) if embed else b""
        blob += struct.pack("<I", len(payload)) + zlib.compress(payload) if compress else payload
        recs += struct.pack("<QII", 0, len(blob), off)
        blobs, off = blobs + blob, off + len(blob)
    head = struct.pack("<4sIIIIIIIHH", b"BSA\0", 0x69, 36, flags, 1, len(files), len(folder) + 1, len(names), 0, 0)
    return head + struct.pack("<QIIQ", 0, len(files), 0, 0) + block + recs + names + blobs

def pex_bytes(stamp, user, machine, body=b"\x00\x01payload"):
    strs = b"".join(struct.pack(">H", len(s)) + s for s in (b"C:\\tmp\\x\\ModOpsClassicMcmInit.psc", user, machine))
    return mcm.PEX_MAGIC + b"\x03\x02\x00\x01" + struct.pack(">Q", stamp) + strs + body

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
        import modops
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

def tags(data):
    """Top-level record and GRUP tags, then the records inside each GRUP, in file order."""
    out, pos = [], 0
    while pos + 24 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, pos)
        out.append(tag)
        pos += 24 if tag == b"GRUP" else 24 + size
    return out

def subs(record):
    return list(mcm._subs(record[24:]))

class ReadPluginU2Tests(unittest.TestCase):
    def test_compressed_glob_and_missing_fltv(self):
        body = mcm._sub(b"EDID", b"Zip\0") + mcm._sub(b"FNAM", b"l") + mcm._sub(b"FLTV", struct.pack("<f", 3.0))
        packed = mcm._rec(b"GLOB", 0x801, struct.pack("<I", len(body)) + zlib.compress(body), 0x40000)
        bare = mcm._rec(b"GLOB", 0x802, mcm._sub(b"EDID", b"Bare\0") + mcm._sub(b"FNAM", b"s"))
        data = mcm._plugin([], b"GLOB", [packed, bare], 0)
        self.assertEqual({0x801: ("Zip", "l", 3.0), 0x802: ("Bare", "s", 0.0)}, mcm.read_plugin(data)[2])

class Q3HostEslTests(unittest.TestCase):
    def test_host_is_one_static_esl_quest_bound_to_the_init_script(self):
        data = mcm.build_q3_host_esl()
        self.assertEqual([b"TES4", b"GRUP", b"QUST"], tags(data))
        tag, size, flags = struct.unpack_from("<4sII", data, 0)
        self.assertEqual(0x201, flags)
        hedr = dict(subs(data))[b"HEDR"]
        self.assertEqual((2, 0x801), struct.unpack_from("<fII", hedr)[1:])
        self.assertEqual(["Skyrim.esm"], mcm.read_plugin(data)[1])
        quest = data[24 + size + 24:]
        self.assertEqual(0x01000800, struct.unpack_from("<I", quest, 12)[0])
        rows = dict(subs(quest))
        self.assertEqual(0x0101, struct.unpack_from("<H", rows[b"DNAM"])[0])
        self.assertEqual(12, len(rows[b"DNAM"]))
        self.assertEqual((0x14, b"Player\0", b""), (struct.unpack("<I", rows[b"ALFR"])[0], rows[b"ALID"], rows[b"ALED"]))
        vmad = rows[b"VMAD"]
        self.assertEqual((5, 2, 0, 2, 0, 0, 1), struct.unpack_from("<hhHbHHH", vmad))  # no quest script, 1 alias
        self.assertEqual((0, 0, 0x01000800, 5, 2, 1), struct.unpack_from("<HhIhhH", vmad, 13))  # alias 0 of this quest
        name_len = struct.unpack_from("<H", vmad, 27)[0]
        self.assertEqual(mcm.INIT_SCRIPT.encode(), vmad[29:29 + name_len])
        self.assertEqual(b"\0\0\0", vmad[29 + name_len:])
        self.assertEqual(data, mcm.build_q3_host_esl())
        self.assertEqual("ModOps_Q3_Host.esl", mcm.Q3_HOST_ESL)

class PapyrusPatchTests(Fixture):
    def setUp(self):
        super().setUp()
        self.target = b"compiled target pex"
        self.archive = self.data / "Toggle Compass.bsa"
        self.archive.write_bytes(bsa({"tch_mcm.pex": self.target}, compress=True))
        for name, argv in (("champollion", ["{exe}", "champ", "{pex}", "{out}"]), ("caprica", ["{exe}", "capr", "{src}", "{out}"])):
            exe = self.tools / f"{name}.exe"
            exe.write_bytes(name.encode())
            (self.cfg / f"{name}.json").write_text(json.dumps({"exe": exe.name, "sha256": hashlib.sha256(name.encode()).hexdigest(),
                                                              "argv": argv}), encoding="utf-8")
        self.specs["targets"] = [{"script": "TCH_MCM", "bsa": str(self.archive), "plugin": "Toggle Compass.esp",
                                  "formid": 0x800, "properties": {"iHotkey": 0, "bEnabled": True}}]
        self.temp_root = Path(self.tmp.name) / "temp"
        self.temp_root.mkdir()
        patcher = mock.patch.object(tempfile, "tempdir", str(self.temp_root))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls, self.caprica_rc, self.decompiled = [], 0, "Scriptname TCH_MCM\nInt Property iHotkey Auto\nBool Property bEnabled Auto\n"

    def runner(self, argv):
        self.calls.append(argv)
        out = Path(argv[3])
        out.mkdir(parents=True, exist_ok=True)
        if argv[1] == "champ":
            self.assertEqual(self.target, Path(argv[2]).read_bytes())
            (out / "TCH_MCM.psc").write_text(self.decompiled, encoding="utf-8")
        else:
            self.init_source = Path(argv[2]).read_text(encoding="utf-8")
            (out / "ModOpsClassicMcmInit.pex").write_bytes(pex_bytes(len(self.calls), b"owner", b"BARRY"))
        return subprocess.CompletedProcess(argv, self.caprica_rc if argv[1] == "capr" else 0, "", "")

    def seed_existing(self):
        mod = self.mods / mcm.CLASSIC_MOD_NAME
        (mod / "Scripts").mkdir(parents=True)
        (mod / mcm.CLASSIC_ESP_NAME).write_bytes(b"old esp")
        (mod / "Scripts" / "ModOpsClassicMcmInit.pex").write_bytes(b"old pex")
        return mod

    def snapshot(self, mod):
        return {str(p.relative_to(mod)): p.read_bytes() for p in mod.rglob("*") if p.is_file()}

    def test_success_commits_esp_pex_and_receipt_together(self):
        receipt = mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        mod = self.mods / mcm.CLASSIC_MOD_NAME
        pex = (mod / "Scripts" / "ModOpsClassicMcmInit.pex").read_bytes()
        self.assertEqual(hashlib.sha256(pex).hexdigest(), receipt["pex_sha256"])
        host = (mod / mcm.Q3_HOST_ESL).read_bytes()
        self.assertEqual((mcm.build_q3_host_esl(), hashlib.sha256(host).hexdigest()), (host, receipt["host_esl_sha256"]))
        self.assertEqual(mcm.compile_classic_glob_espfe(self.ctx, self.specs, dry_run=True)["bytes"], (mod / mcm.CLASSIC_ESP_NAME).read_bytes())
        self.assertIn(f"If iModOpsAppliedRev != {receipt['rev']}", self.init_source)
        self.assertIn('TCH_MCM t0 = (Game.GetFormFromFile(0x800, "Toggle Compass.esp") as Quest) as TCH_MCM', self.init_source)
        self.assertIn("            t0.bEnabled = True", self.init_source)
        self.assertEqual([], list(self.temp_root.iterdir()))

    def test_u2_reload_hook_none_guard_and_local_formids(self):
        src = mcm._init_source({"targets": [{"script": "A", "plugin": "Big.esp", "formid": 0x05012345, "properties": {"x": 1}},
                                            {"script": "B", "plugin": "Light.esl", "formid": 0xFE012ABC, "properties": {"y": 2.5}},
                                            {"script": "C", "plugin": "Flagged.esp", "esl": True, "formid": 0xFE001801, "properties": {"z": False}}]}, 7)
        self.assertTrue(src.startswith("Scriptname ModOpsClassicMcmInit extends ReferenceAlias\n"))
        for line in ("Event OnPlayerLoadGame()", "Event OnInit()", "    RegisterForSingleUpdate(5.0)", "Event OnUpdate()",
                     'Game.GetFormFromFile(0x12345, "Big.esp")', 'Game.GetFormFromFile(0xabc, "Light.esl")', 'Game.GetFormFromFile(0x801, "Flagged.esp")'):
            self.assertIn(line, src)
        # the rev latches only when every form resolved; a None form leaves it unset for the next load
        self.assertEqual(3, src.count("            ok = False"))
        self.assertTrue(src.rstrip().endswith("        If ok\n            iModOpsAppliedRev = 7\n        EndIf\n    EndIf\nEndEvent"))

    def test_loose_pex_wins_over_bsa(self):
        low, high = Path(self.tmp.name) / "low", Path(self.tmp.name) / "high"
        for mod, body in ((low, b"low"), (high, self.target)):
            (mod / "Scripts").mkdir(parents=True)
            (mod / "Scripts" / "TCH_MCM.pex").write_bytes(body)
        self.archive.write_bytes(b"not a bsa")
        self.ctx.vfs_providers = [low, high]
        mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        self.assertEqual("champ", self.calls[0][1])

    def test_caprica_warning_or_failure_rolls_back_both_files(self):
        mod = self.seed_existing()
        before = self.snapshot(mod)
        self.caprica_rc = 1
        with self.assertRaisesRegex(ValueError, "Q3_CAPRICA_COMPILE_FAILED"):
            mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        self.assertEqual(before, self.snapshot(mod))
        self.assertEqual([], list(self.temp_root.iterdir()))
        self.caprica_rc = 0
        def warn(argv):
            done = self.runner(argv)
            return subprocess.CompletedProcess(argv, 0, "Warning: implicit cast", "") if argv[1] == "capr" else done
        with self.assertRaisesRegex(ValueError, "Q3_CAPRICA_COMPILE_FAILED"):
            mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=warn, tools_dir=self.cfg)
        self.assertEqual(before, self.snapshot(mod))

    def test_champollion_drift_and_unpinned_tool_fail_closed(self):
        mod = self.seed_existing()
        before = self.snapshot(mod)
        self.decompiled = "Scriptname TCH_MCM\nInt Property iHotkeyOld Auto\n"
        with self.assertRaisesRegex(ValueError, "Q3_CHAMPOLLION_DRIFT"):
            mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        (self.cfg / "caprica.json").write_text(json.dumps({"exe": "caprica.exe", "sha256": "", "argv": []}), encoding="utf-8")
        self.decompiled = "Int Property iHotkey Auto\nBool Property bEnabled Auto\n"
        with self.assertRaisesRegex(ValueError, "Q3_TOOL_UNPINNED"):
            mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        self.assertEqual(before, self.snapshot(mod))

    def flaky_replace(self):
        real = os.replace
        def flaky(a, b):
            if str(a).endswith(".staging"):
                raise OSError("disk full")
            return real(a, b)
        return mock.patch.object(mcm.os, "replace", flaky)

    def test_swap_failure_restores_previous_mod(self):
        mod = self.seed_existing()
        before = self.snapshot(mod)
        with self.flaky_replace(), self.assertRaises(OSError):
            mcm.build_classic_papyrus_patch(self.ctx, self.specs, runner=self.runner, tools_dir=self.cfg)
        self.assertEqual(before, self.snapshot(mod))
        self.assertEqual([mcm.CLASSIC_MOD_NAME], sorted(p.name for p in self.mods.iterdir()))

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

    def test_unsafe_spec_names_and_values_are_refused(self):
        for bad in ({"script": "X; Debug", "properties": {"a": 1}}, {"script": "X", "properties": {"a": "s"}},
                    {"script": "X", "properties": {"a b": 1}}):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "Q3_SPEC_UNSAFE"):
                mcm._init_source({"targets": [dict(bad, plugin="P.esp", formid=1)]}, 7)

    def test_runner_hides_console_window(self):
        self.assertEqual(getattr(subprocess, "CREATE_NO_WINDOW", 0), mcm._run.keywords["creationflags"])
        if os.name == "nt":
            self.assertEqual(0x08000000, mcm.NO_WINDOW)

class BsaAndPexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dbw-m2w3-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, data):
        path = self.root / f"a{len(list(self.root.iterdir()))}.bsa"
        path.write_bytes(data)
        return path

    def test_plain_zlib_and_embedded_names(self):
        files = {"a.pex": b"alpha" * 10, "b.pex": b"beta"}
        for kw in ({}, {"compress": True}, {"compress": True, "embed": True}, {"embed": True}):
            path = self.write(bsa(files, **kw))
            with self.subTest(kw):
                self.assertEqual(b"beta", mcm.extract_bsa_pex(path, "Scripts/B.pex"))
                self.assertEqual(b"alpha" * 10, mcm.extract_bsa_pex(path, "scripts\\a.pex"))
        with self.assertRaises(FileNotFoundError):
            mcm.extract_bsa_pex(path, "scripts/c.pex")

    def test_lz4_frames_go_to_modops_lz4(self):
        payload = b"lz4 payload"
        raw = bytearray(bsa({"a.pex": payload}, compress=True))
        blob = struct.pack("<I", len(payload)) + mcm.LZ4_MAGIC + b"frame"
        raw[-len(struct.pack("<I", len(payload)) + zlib.compress(payload)):] = blob
        head = 36 + 24 + 9
        struct.pack_into("<I", raw, head + 8, len(blob))
        stub = types.ModuleType("modops_lz4")
        stub._lz4_decode = mock.Mock(return_value=payload)
        with mock.patch.dict(sys.modules, {"modops_lz4": stub}):
            self.assertEqual(payload, mcm.extract_bsa_pex(self.write(bytes(raw)), "scripts/a.pex"))
        stub._lz4_decode.assert_called_once_with(mcm.LZ4_MAGIC + b"frame", len(payload))

    def test_rejects_other_versions(self):
        raw = bytearray(bsa({"a.pex": b"x"}))
        struct.pack_into("<I", raw, 4, 0x68)
        with self.assertRaisesRegex(ValueError, "Q3_BSA_UNSUPPORTED"):
            mcm.extract_bsa_pex(self.write(bytes(raw)), "scripts/a.pex")

    def test_pex_normalisation_is_deterministic_and_checks_structure(self):
        a, b = mcm._normalize_pex(pex_bytes(1, b"u1", b"m1")), mcm._normalize_pex(pex_bytes(99999, b"other", b"HOST-2"))
        self.assertEqual(a, b)
        self.assertEqual(bytes(8), a[8:16])
        self.assertTrue(a.endswith(b"\x00\x01payload"))
        for bad in (b"\0" * 40, pex_bytes(1, b"u", b"m")[:4] + b"\x02" + pex_bytes(1, b"u", b"m")[5:]):
            with self.assertRaisesRegex(ValueError, "Q3_PEX_HASH_MISMATCH"):
                mcm._normalize_pex(bad)

    def test_vfs_winner_is_highest_priority_provider(self):
        low, high, dest = self.root / "Base SDK", self.root / "SkyUI", self.root / "stage"
        (low / "Scripts" / "Source").mkdir(parents=True)
        (high / "Source" / "Scripts").mkdir(parents=True)
        (low / "Scripts" / "Source" / "SKI_ConfigBase.psc").write_text("low", encoding="utf-8")
        (low / "Scripts" / "Source" / "Actor.psc").write_text("base", encoding="utf-8")
        (high / "Source" / "Scripts" / "SKI_ConfigBase.psc").write_text("high", encoding="utf-8")
        mcm.stage_vfs_psc(dest, [low, high])
        self.assertEqual(("high", "base"), ((dest / "SKI_ConfigBase.psc").read_text(encoding="utf-8"),
                                            (dest / "Actor.psc").read_text(encoding="utf-8")))

class ToolManifestTests(unittest.TestCase):
    def test_manifests_are_unpinned_until_owner_pins(self):
        for name in ("champollion", "caprica"):
            spec = json.loads((ROOT / "config" / "tools" / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual("", spec["sha256"])
            self.assertTrue(all(isinstance(a, str) for a in spec["argv"]) and spec["argv"][0] == "{exe}")
        self.assertIn("--all-warnings-as-errors", json.loads((ROOT / "config" / "tools" / "caprica.json").read_text(encoding="utf-8"))["argv"])

class HotkeyTests(unittest.TestCase):
    def test_static_table_is_injective_inside_keyboard_space(self):
        values = list(cfg.VK_TO_DIK.values())
        self.assertEqual(len(values), len(set(values)))
        self.assertTrue(all(0 < v < 0xDE for v in values))
        self.assertFalse({0x10, 0x11, 0x12} & set(cfg.VK_TO_DIK))

    def test_wn06_special_keys_and_extended_navigation(self):
        expect = {0x23: 0xCF, 0x13: 0xC5, 0x90: 0x45, 0x2C: 0xB7, 0x24: 0xC7, 0x21: 0xC9, 0x22: 0xD1, 0x2D: 0xD2, 0x2E: 0xD3,
                  0x25: 0xCB, 0x26: 0xC8, 0x27: 0xCD, 0x28: 0xD0, 0xA3: 0x9D, 0xA5: 0xB8, 0x6F: 0xB5, 0x5B: 0xDB}
        for vk, dik in expect.items():
            with self.subTest(vk=hex(vk)):
                self.assertEqual(dik, cfg.normalize_code("vk", vk))
        self.assertNotEqual(cfg.normalize_code("vk", 0x13), cfg.normalize_code("vk", 0x90))
        self.assertEqual((0x41, 0x58, 0x52), (cfg.normalize_code("vk", 0x76), cfg.normalize_code("vk", 0x7B), cfg.normalize_code("vk", 0x60)))

    def test_parsing_unbound_and_ranges(self):
        self.assertEqual((0x23, 35, 0x23, 258, 270), (cfg.normalize_code("dik", "0x23"), cfg.normalize_code("dik", "35"),
                                                      cfg.normalize_code("dik", " 0X23 "), cfg.normalize_code("mouse", 258),
                                                      cfg.normalize_code("gamepad", "270")))
        for raw in (0, -1, 255, "0", "-1", "0xFF", "-0x1"):
            self.assertEqual(0, cfg.normalize_code("dik", raw))
        for enc, raw in (("dik", 0xDE), ("mouse", 266), ("gamepad", 265), ("vk", 0x10), ("vk", 0xFE), ("joy", 3), ("dik", True), ("dik", 3.0)):
            with self.subTest(enc=enc, raw=raw), self.assertRaises(ValueError):
                cfg.normalize_code(enc, raw)

    def test_normalization_is_idempotent(self):
        for raw in list(cfg.VK_TO_DIK) + [256, 281]:
            enc = "vk" if raw < 256 else cfg.encoding_of(raw)
            code = cfg.normalize_code(enc, raw)
            self.assertEqual(code, cfg.normalize_code(cfg.encoding_of(code), code))

    def test_vk_end_vs_dik_h_counterexample(self):
        rows = [("tdm", "lock", "vk", 0x23), ("photo", "open", "dik", 0x23)]
        self.assertEqual([], cfg.find_hotkey_collisions(rows))
        rows.append(("ied", "toggle", "dik", 0xCF))
        self.assertEqual([(("ied", "toggle"), ("tdm", "lock"), 0xCF)], cfg.find_hotkey_collisions(rows))

    def test_modifier_combo_collisions_and_shared_ok(self):
        rows = [("oar", "open", "dik", "0x2A+0x18"), ("bfco", "combo", "dik", [0x2A, 0x19]), ("x", "solo", "vk", "0x41")]
        self.assertEqual([(("bfco", "combo"), ("oar", "open"), 0x2A)], cfg.find_hotkey_collisions(rows))
        self.assertEqual([], cfg.find_hotkey_collisions(rows, shared_ok={frozenset((("oar", "open"), ("bfco", "combo")))}))
        self.assertEqual([0x2A, 0x2E], cfg.binding_codes("vk", "0xA0+0x43"))
        self.assertEqual([], cfg.binding_codes("dik", "0+-1"))

    def test_property_250_random_assignments(self):
        rng, pool = random.Random(20261205), sorted(cfg.VK_TO_DIK)
        for trial in range(250):
            picks = rng.sample(pool, 12)
            rows = [(f"s{i % 3}", f"k{i}", "vk", vk if rng.random() < 0.5 else hex(vk)) for i, vk in enumerate(picks)]
            rows += [("pad", "a", "gamepad", 266 + trial % 16), ("mouse", "m", "mouse", 256 + trial % 10), ("off", "u", "dik", 255)]
            self.assertEqual([], cfg.find_hotkey_collisions(rows))
            a, b = rng.sample(range(12), 2)
            dik = cfg.normalize_code("vk", picks[a])
            rows[b] = (rows[b][0], rows[b][1], "dik", str(dik))
            got = cfg.find_hotkey_collisions(rows)
            self.assertEqual(got, cfg.find_hotkey_collisions(rng.sample(rows, len(rows))))
            self.assertEqual([(min(rows[a][:2], rows[b][:2]), max(rows[a][:2], rows[b][:2]), dik)], got)

class RegistryV2Tests(unittest.TestCase):
    def setUp(self):
        self.reg = json.loads((ROOT / "config" / "hotkey-defaults-v2.json").read_text(encoding="utf-8"))

    def test_shipped_registry_is_valid_and_c4_keyboard_only(self):
        self.assertEqual([], cfg.validate_registry_v2(self.reg))
        self.assertEqual(cfg.HOTKEY_SCHEMA_V2, cfg.load_hotkey_registry(ROOT / "config" / "hotkey-defaults-v2.json")["schema"])
        self.assertEqual([65, 66, 82, 64, 75, 77, 72, 79, 81], [r["dik"] for r in self.reg["assignments"]])
        self.assertTrue(all(0 < r["dik"] < 0xDE for r in self.reg["assignments"]))
        self.assertEqual(([258], []), ([r["code"] for r in self.reg["assignments_mouse"]], self.reg["assignments_gamepad"]))
        self.assertNotIn("True Directional Movement: lock-on", [r["feature"] for r in self.reg["not_assigned"]])

    def test_u4_mouse_pad_collisions_and_mod_key_duplicates(self):
        bad = json.loads(json.dumps(self.reg))
        bad["assignments_gamepad"] = [{"feature": "pad", "code": 258}]
        bad["mod_keys"] += [dict(bad["mod_keys"][0])]
        errs = cfg.validate_registry_v2(bad)
        self.assertEqual(2, len(errs), errs)
        self.assertTrue(any("258 outside 266..281" in e for e in errs) and any("listed twice" in e for e in errs))
        bad = json.loads(json.dumps(self.reg))
        bad["assignments_gamepad"] = [{"feature": "pad", "code": 270}, {"feature": "pad2", "code": 270}]
        self.assertEqual(["assignments_gamepad: pad2: 270 already used by pad"], cfg.validate_registry_v2(bad))

    def test_c4_violations_are_reported(self):
        bad = json.loads(json.dumps(self.reg))
        bad["assignments"][0]["dik"] = 258
        bad["assignments"][1]["dik"] = 57
        bad["assignments"][2]["dik"] = 64
        bad["assignments_mouse"] = [{"feature": "m", "code": 300}, {"feature": "ok", "code": 258}]
        bad["assignments_gamepad"] = [{"feature": "g", "code": 258}, {"feature": "pad", "code": 270}]
        errs = cfg.validate_registry_v2(bad)
        self.assertEqual(5, len(errs), errs)
        self.assertTrue(any("258 outside 1..221" in e for e in errs) and any("vanilla" in e for e in errs))
        self.assertTrue(any("already used" in e for e in errs))

    def test_schema_and_presets_source(self):
        self.assertEqual(["schema"], cfg.validate_registry_v2(dict(self.reg, schema="modops.hotkey-defaults.v1")))
        presets = {r["preset"]: {r["section"]: {}} for r in self.reg["assignments"]}
        for r in self.reg["assignments"]:
            presets[r["preset"]].setdefault(r["section"], {})[r["key"]] = r["dik"]
        self.assertEqual([], cfg.validate_registry_v2(self.reg, presets))
        presets["PhotoMode"]["Controls"]["iOpenPhotoModeKey"] = 0x101
        self.assertEqual(1, len(cfg.validate_registry_v2(self.reg, presets)))
        with tempfile.TemporaryDirectory(prefix="dbw-m2w3-") as tmp:
            path = Path(tmp) / "h.json"
            path.write_text(json.dumps(dict(self.reg, assignments_mouse=[{"feature": "x", "code": 1}])), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "HOTKEY_CONFLICT_UNRESOLVED"):
                cfg.load_hotkey_registry(path)

    def test_shipped_v2_matches_mcm_presets(self):
        presets = json.loads((ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
        self.assertEqual([], cfg.validate_registry_v2(self.reg, presets))

# M2-W3 offline suite: universal 7-surface shadow cleanup, MCM Recorder 1.0.7 dual layout, autorun gates, and config closure.
SURF = {"skse_config": {"SKSE/Plugins/po3_Tweaks.ini": {"owner": "ModOps Settings",
                                                         "hash": "good"}}}

def mods(*rows):
    return [(m, files) for m, files in rows]

class ShadowCleanupTests(unittest.TestCase):
    def test_overwrite_shadow_is_quarantined_or_merged(self):
        base = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}))
        r = cfg.plan_shadow_cleanup(SURF, base, {"skse/plugins/PO3_TWEAKS.ini": "bad"})
        self.assertEqual([a["action"] for a in r["actions"]], ["quarantine_overwrite"])
        r = cfg.plan_shadow_cleanup(SURF, base, {"SKSE\\Plugins\\po3_Tweaks.ini": "good"})
        self.assertEqual([a["action"] for a in r["actions"]], ["merge_into_owner"])

    def test_higher_priority_mod_is_hidden_lower_is_ignored(self):
        rows = mods(("Low", {"SKSE/Plugins/po3_Tweaks.ini": "old"}),
                    ("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("Same", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("High", {"SKSE/Plugins/po3_Tweaks.ini": "bad"}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {})
        self.assertEqual([(a["action"], a["source"]) for a in r["actions"]],
                         [("hide_in_mod", "High")])
        self.assertEqual(r["status"], "ACTIONS")

    def test_missing_winner_is_restored_and_everyone_above_hidden(self):
        rows = mods(("Other", {"SKSE/Plugins/po3_Tweaks.ini": "bad"}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {})
        self.assertEqual(sorted(a["action"] for a in r["actions"]),
                         ["hide_in_mod", "restore_winner"])

    def test_clean_and_unknown_surface(self):
        rows = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}))
        self.assertEqual(cfg.plan_shadow_cleanup(SURF, rows, {}),
                         {"status": "CLEAN", "actions": [], "journal": []})
        with self.assertRaisesRegex(ValueError, "unknown config surface"):
            cfg.plan_shadow_cleanup({"registry": {}}, rows, {})

STEPS = [{"page": "General", "option": "Enable", "type": "checkbox", "value": True},
         {"page": "General", "option": "Scale", "type": "slider", "value": 2},
         {"page": "Look", "option": "Theme", "type": "menu", "value": "Dark", "index": 2},
         {"page": "Keys", "option": "Toggle", "type": "keymap", "value": 48},
         {"page": "General", "option": "Debug", "type": "checkbox", "value": False}]

class McmRecorderTests(unittest.TestCase):
    def test_recording_folder_info_and_actions(self):
        out = cfg.synthesize_mcm_recorder("SkyUI", STEPS)
        folder = "McmRecorder/ModOps - SkyUI"
        self.assertEqual(sorted(out), [f"{folder}.json", f"{folder}/SkyUI.json"])
        info = json.loads(out[f"{folder}.json"])
        self.assertEqual((info["autorun"], info["name"]), ("true", "ModOps - SkyUI"))
        self.assertEqual((info["verbose"], info["promptOnFailures"]), (False, False))
        acts = json.loads(out[f"{folder}/SkyUI.json"])
        self.assertEqual([a.get("toggle") for a in acts], ["on", None, None, None, "off"])
        self.assertEqual(acts[1]["slider"], 2.0)
        self.assertEqual((acts[2]["choose"], acts[2]["index"]), ("Dark", 2))
        self.assertEqual((acts[3]["shortcut"], "keymap" in acts[3]), (48, False))  # U-1: Player checks "shortcut"
        self.assertEqual(cfg.recorder_dispatch("SkyUI"), {"mod_event": "McmRecorder_PlayRecording", "recording": "ModOps - SkyUI"})
        self.assertTrue(all(a["mod"] == "SkyUI" for a in acts))

    def test_recording_bytes_are_deterministic_lf_json(self):
        one, two = (cfg.synthesize_mcm_recorder("SkyUI", STEPS) for _ in range(2))
        self.assertEqual(one, two)
        self.assertTrue(all(b.endswith(b"\n") and b"\r" not in b for b in one.values()))

    def test_recording_validation_fails_closed(self):
        bad = [dict(STEPS[0], value=1), dict(STEPS[1], value=True),
               dict(STEPS[1], value=float("nan")), dict(STEPS[2], value=" "),
               dict(STEPS[3], value=0), dict(STEPS[3], value=222), dict(STEPS[3], value=255),
               dict(STEPS[3], value=282), dict(STEPS[3], value=True),
               dict(STEPS[0], type="color"), dict(STEPS[0], option=""),
               dict(STEPS[0], page="")]
        for step in bad:
            with self.assertRaises(ValueError, msg=str(step)):
                cfg.synthesize_mcm_recorder("SkyUI", [step])
        for name in ("../x", "a/b", "", "..", "c:x"):
            with self.assertRaises(ValueError):
                cfg.synthesize_mcm_recorder(name, STEPS)
        with self.assertRaises(ValueError):
            cfg.synthesize_mcm_recorder("SkyUI", [])
        for code in (221, 256, 258, 265, 266, 281):  # U-4: keyboard 1..221, mouse 256..265, gamepad 266..281
            acts = json.loads(cfg.synthesize_mcm_recorder("SkyUI", [dict(STEPS[3], value=code)])["McmRecorder/ModOps - SkyUI/SkyUI.json"])
            self.assertEqual(acts[0]["shortcut"], code)

DESIRED = {"ini": {"Skyrim.ini": {"[General]uGridsToLoad": "5", "[Display]bTAA": True}},
           "mo2": {"modorganizer.ini": {"[General]profile": "ModOps-Main"}},
           "classic_mcm_recorder": {"SkyUI": {"General/Scale": 2.0}}}
LIVE = {"Skyrim.ini": {"[General]uGridsToLoad": "5", "[Display]bTAA": "1"},
        "modorganizer.ini": {"[General]profile": "modops-main"}}
GAME = {"Skyrim.ini": {"[General]uGridsToLoad": 5, "[Display]bTAA": "on"},
        "SkyUI": {"General/Scale": "2.00001"}}

class ConfigClosureTests(unittest.TestCase):
    def test_pass_with_canonical_equivalence(self):
        r = cfg.verify_config_closure(DESIRED, LIVE, GAME)
        self.assertEqual((r["verdict"], r["checked"], r["drifts"]), ("PASS", 4, []))

    def test_drift_reports_key_surface_and_side(self):
        live = {**LIVE, "Skyrim.ini": dict(LIVE["Skyrim.ini"], **{"[Display]bTAA": "0"})}
        game = {**GAME, "Skyrim.ini": dict(GAME["Skyrim.ini"], **{"[General]uGridsToLoad": 7})}
        r = cfg.verify_config_closure(DESIRED, live, game)
        self.assertEqual(r["verdict"], "DRIFT_DETECTED")
        got = {(d["surface"], d["key"], d["where"]) for d in r["drifts"]}
        self.assertEqual(got, {("ini", "[Display]bTAA", "disk"),
                               ("ini", "[General]uGridsToLoad", "ingame")})
        both = cfg.verify_config_closure(DESIRED, live, {**game, "Skyrim.ini": {}})
        self.assertIn(("ini", "[Display]bTAA", "disk+ingame"),
                      {(d["surface"], d["key"], d["where"]) for d in both["drifts"]})

    def test_surface_sides(self):
        r = cfg.verify_config_closure(DESIRED, LIVE, {**GAME, "SkyUI": {}})
        self.assertEqual([(d["surface"], d["where"]) for d in r["drifts"]],
                         [("classic_mcm_recorder", "ingame")])
        r = cfg.verify_config_closure(DESIRED, {**LIVE, "modorganizer.ini": {}}, GAME)
        self.assertEqual([(d["surface"], d["where"]) for d in r["drifts"]], [("mo2", "disk")])
        with self.assertRaises(ValueError):
            cfg.verify_config_closure({"bogus": {}}, {}, {})

    def test_all_seven_surfaces_known(self):
        self.assertEqual(len(cfg.SURFACES), 7)
        for s in cfg.SURFACES:
            self.assertEqual(cfg.verify_config_closure({s: {}}, {}, {})["verdict"], "PASS")

class ConfigHardeningTests(unittest.TestCase):
    def test_flat_recording_alone_fails_layout(self):
        info = json.dumps({"name": "x", "author": "a", "version": "1", "autorun": "true"}).encode()
        self.assertEqual(cfg.validate_recorder_layout({"McmRecorder/x.json": info}),
                         ["MCM_RECORDER_FLAT_LAYOUT:x"])
        self.assertEqual(cfg.validate_recorder_layout({"McmRecorder/x/SkyUI.json": b"[]"}),
                         ["MCM_RECORDER_NO_METADATA:x"])
        both = {"McmRecorder/x.json": info, "McmRecorder/x/SkyUI.json": b"[]"}
        self.assertEqual(cfg.validate_recorder_layout(both), [])
        extra = json.dumps({"name": "x", "author": "a", "version": "1", "autorun": "true", "loop": 1}).encode()
        self.assertEqual(cfg.validate_recorder_layout(dict(both, **{"McmRecorder/x.json": extra})), ["MCM_RECORDER_BAD_METADATA:x"])
        self.assertEqual(cfg.validate_recorder_layout(dict(both, **{"McmRecorder/x.json": b"{}"})),
                         ["MCM_RECORDER_BAD_METADATA:x"])
        self.assertEqual(cfg.validate_recorder_layout({}), ["MCM_RECORDER_EMPTY"])
        self.assertEqual(cfg.validate_recorder_layout({"Scripts/x.json": b"[]"}),
                         ["MCM_RECORDER_FOREIGN_PATH:Scripts/x.json"])
        self.assertEqual(cfg.validate_recorder_layout(cfg.synthesize_mcm_recorder("SkyUI", STEPS)), [])

    def evidence(self, **kw):
        texts = [t for st in STEPS for t in (st["page"], st["option"])] + ["Dark"]
        base = {"registered_mods": ["SkyUI"], "localized_strings": {"SkyUI": texts},
                "papyrus_log": "[01/01] SKI_ConfigManager: Registered SkyUI\n[01/01] Other mod "
                               "warning: unrelated\n",
                "recorder_log": "Playing ModOps - SkyUI\nDone\n",
                "readback": {f"{st['page']}/{st['option']}": st["value"] for st in STEPS}}
        return dict(base, **kw)

    def test_all_four_autorun_gates(self):
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence()),
                         {"verdict": "PASS", "failures": []})
        cases = {"MCM_NOT_REGISTERED": dict(registered_mods=[]),
                 "MCM_STRING_UNPINNED:Theme": dict(localized_strings={"SkyUI": ["General"]}),
                 "AUTORUN_LOG_WARNING:papyrus_log": dict(papyrus_log="VM is frozen\n"),
                 "AUTORUN_LOG_MISSING:recorder_log": dict(recorder_log=None),
                 "MCM_READBACK_MISMATCH:Keys/Toggle": dict(readback={"Keys/Toggle": 47})}
        for code, change in cases.items():
            got = cfg.autorun_gates("SkyUI", STEPS, self.evidence(**change))
            self.assertEqual(got["verdict"], "FAIL", code)
            self.assertTrue(any(f.startswith(code) for f in got["failures"]), (code, got))
        for line in ("SkyUI: property not found", "McmRecorder: step failed"):
            got = cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=line))
            self.assertEqual(got["verdict"], "FAIL", line)
        unpinned = cfg.autorun_gates("SkyUI", STEPS, self.evidence(localized_strings={"SkyUI": [t for st in STEPS for t in (st["page"], st["option"])]}))
        self.assertEqual(unpinned["failures"], ["MCM_STRING_UNPINNED:Dark"])  # menu value must be the pinned CHT string
        noise = "warning: Property X on script SKI_ConfigManager attached to (1A) cannot be initialized because the script no longer contains that property\n"
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=noise))["verdict"], "PASS")
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=noise + "VM is frozen\n"))["verdict"], "FAIL")
        warn = cfg.autorun_gates("SkyUI", STEPS, self.evidence(recorder_log="Warning: option"))
        self.assertIn("AUTORUN_LOG_WARNING:recorder_log:warning: option", warn["failures"])

    def test_partial_layered_patch_is_never_pruned_and_removals_are_journaled(self):
        rows = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("Layer", {"SKSE/Plugins/po3_Tweaks.ini": {"hash": "lay", "partial": True}}),
                    ("Full", {"SKSE/Plugins/po3_Tweaks.ini": {"hash": "bad", "partial": False}}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {"SKSE/Plugins/po3_Tweaks.ini": "ow"})
        self.assertEqual([(a["action"], a["source"]) for a in r["actions"]],
                         [("hide_in_mod", "Full"), ("keep_partial_layer", "Layer"),
                          ("quarantine_overwrite", "overwrite")])
        self.assertEqual(r["journal"], [
            {"op": "hide_in_mod", "mod": "Full", "path": "skse/plugins/po3_tweaks.ini", "hash": "bad"},
            {"op": "quarantine_overwrite", "mod": "overwrite", "path": "skse/plugins/po3_tweaks.ini",
             "hash": "ow"}])

    def test_recorder_dual_layout_watched_by_fastpath(self):
        with tempfile.TemporaryDirectory(prefix="dbw-m2w3-") as tmp:
            root = Path(tmp)
            profile_dir, game_dir, mo2_dir = root / "profile", root / "game", root / "mo2"
            data_dir = game_dir / "Data"
            profile_dir.mkdir(parents=True)
            data_dir.mkdir(parents=True)
            (mo2_dir / "overwrite").mkdir(parents=True)
            for rel, payload in cfg.synthesize_mcm_recorder("SkyUI", STEPS).items():
                dest = data_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(payload)
            ctx = SimpleNamespace(profile_dir=profile_dir, game=game_dir, mo2=mo2_dir)
            watched = fp.config_watch(ctx)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI.json", watched)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI/SkyUI.json", watched)
