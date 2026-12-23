"""M5-B: OS/GPU/audio optimizer, CS 2.x presets, *_DESC.ini CHT, crash diagnosis, rule logs, save health, doctor."""
import contextlib, io, json, struct, sys, time, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT, modops
import modops_audit, modops_hardware as hw, modops_loggates as lg, modops_sources as src, modops_stability as st, modops_translate as tr
BAL = "381b4222-f694-41f0-9685-ff5bb260df2e"
GPU_KEY, MPO_KEY = hw.OS_REGISTRY["hags"][1], hw.OS_REGISTRY["mpo"][1]

def wave_blob(rate):  # VT_BLOB header then WAVEFORMATEX (tag, channels, rate, ...)
    return b"\x41\0\0\0\x01\0\0\0" + struct.pack("<HHIIHH", 0xFFFE, 2, rate, rate * 4, 4, 16)
class FakeOS:
    """fsutil / powercfg / nvidia-smi and the registry as plain state; admin=False refuses what Windows refuses."""
    def __init__(self, admin=True):
        self.admin, self.la, self.d83, self.active, self.schemes, self.calls = admin, 2, 0, BAL, {BAL, hw.HIGH_PLAN}, []
        dev = rf"{hw.MMDEV}\{{dev1}}"
        self.reg = {("HKLM", GPU_KEY, "HwSchMode"): 2, ("HKCU", hw.OS_REGISTRY["game_mode"][1], "AutoGameModeEnabled"): 0,
                    ("HKCU", hw.OS_REGISTRY["game_dvr"][1], "AppCaptureEnabled"): 1, ("HKLM", dev, "DeviceState"): 1,
                    ("HKLM", dev + r"\Properties", hw.PKEY_FORMAT): wave_blob(96000), ("HKLM", dev + r"\Properties", hw.PKEY_NAME): "Speakers"}
    def state(self): return (self.la, self.d83, self.active, sorted(self.schemes), dict(self.reg))
    def run(self, cmd):
        self.calls.append(list(cmd))
        out, rc = "", 0
        if cmd[0] == "fsutil" and (cmd[2] == "set" or cmd[1] == "8dot3name") and not self.admin:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"Error 5: Access is denied.")
        if cmd[:3] == ["fsutil", "behavior", "query"]: out = f"DisableLastAccess = {self.la}  (System Managed, Last Access Time Updates ENABLED)"
        elif cmd[:3] == ["fsutil", "behavior", "set"]: self.la = int(cmd[4])
        elif cmd[:3] == ["fsutil", "8dot3name", "query"]: out = f"The volume state is: {self.d83} (8dot3 name creation is enabled).\nThe registry state is: 2 (Per volume setting - the default)."
        elif cmd[:3] == ["fsutil", "8dot3name", "set"]: self.d83 = int(cmd[4])
        elif cmd[1] == "/getactivescheme": out = f"Power Scheme GUID: {self.active}  (Balanced)"
        elif cmd[1] == "/list": out = "\n".join(f"Power Scheme GUID: {g}" for g in sorted(self.schemes))
        elif cmd[1] == "/duplicatescheme": self.schemes.add(cmd[3])
        elif cmd[1] == "/setactive":
            rc = 0 if cmd[2] in self.schemes else 1
            self.active = cmd[2] if rc == 0 else self.active
        elif cmd[1] == "/delete": self.schemes.discard(cmd[2])
        elif cmd[0] == "nvidia-smi": out = "NVIDIA GeForce RTX 5090, 621.14, P8, 600.00, 32607, 2005\n"
        return SimpleNamespace(returncode=rc, stdout=out.encode(), stderr=b"")
    def read(self, hive, key, name):
        if name is None: return ["{dev1}"] if key == hw.MMDEV else None
        return self.reg.get((hive, key, name))
    def write(self, hive, key, name, value):
        if hive == "HKLM" and not self.admin: raise PermissionError(5, "Access is denied")
        if value is None: self.reg.pop((hive, key, name), None)
        else: self.reg[(hive, key, name)] = value
class OsOptimizer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (cache := self.tmp / "DXCache").mkdir()
        (cache / "a.bin").write_bytes(b"x" * 1234)
        self.cache, self.ctx = [cache], SimpleNamespace(mo2=Path("E:/Modding/MO2"), profile_dir=self.tmp)
    def kw(self, fake): return {"runner": fake.run, "reg_reader": fake.read, "cache_dirs": self.cache}
    def test_audit_is_read_only_and_flags_each_setting(self):
        fake = FakeOS()
        before = fake.state()
        c = hw.audit_os_optimization(self.ctx, **self.kw(fake))["checks"]
        self.assertEqual(before, fake.state())
        self.assertFalse([cmd for cmd in fake.calls if "set" in cmd or "/setactive" in cmd or "/duplicatescheme" in cmd])
        got = {n: c[n]["status"] for n in ("ntfs_last_access", "ntfs_8dot3", "power_plan", "hags", "game_mode", "game_dvr", "mpo", "nvidia", "audio")}
        self.assertEqual({"ntfs_last_access": "CHANGE", "ntfs_8dot3": "CHANGE", "power_plan": "CHANGE", "hags": "OPTIMAL", "game_mode": "CHANGE",
                          "game_dvr": "CHANGE", "mpo": "ADVISORY", "nvidia": "ADVISORY", "audio": "CHANGE"}, got)
        self.assertEqual(("E:", "P8", 1234, 96000), (c["ntfs_8dot3"]["drive"], c["nvidia"]["pstate"], c["nvidia"]["shader_cache_bytes"], c["audio"]["devices"][0]["sample_rate_hz"]))
        fake.active = hw.HIGH_PLAN
        pw = hw.audit_os_optimization(self.ctx, **self.kw(fake))["checks"]["power_plan"]
        self.assertEqual(("OPTIMAL", True), (pw["status"], pw["ultimate_upgrade_available"]))
    def test_dry_run_plans_without_touching_the_os(self):
        fake = FakeOS()
        before = fake.state()
        res = hw.apply_os_optimization(self.ctx, dry_run=True, **self.kw(fake), reg_writer=fake.write)
        self.assertEqual(before, fake.state())
        self.assertEqual(["ntfs_last_access", "ntfs_8dot3", "power_plan", "game_mode", "game_dvr"], [s["name"] for s in res["steps"]])
        self.assertEqual([], list(self.tmp.glob("os-optimize-backup-*.json")))
    def test_apply_snapshots_first_is_idempotent_and_restores_exactly(self):
        fake, seen = FakeOS(), []
        before, run = fake.state(), fake.run
        def guarded(cmd):  # every mutating command must find the rollback snapshot already on disk
            if "set" in cmd or "/duplicatescheme" in cmd: seen.append(bool(list(self.tmp.glob("os-optimize-backup-*.json"))))
            return run(cmd)
        res = hw.apply_os_optimization(self.ctx, dry_run=False, include_mpo=True, backup_dir=self.tmp, runner=guarded, reg_reader=fake.read, reg_writer=fake.write, cache_dirs=self.cache)
        self.assertTrue(seen and all(seen))
        self.assertEqual({"APPLIED"}, {s["result"]["status"] for s in res["steps"]})
        self.assertEqual((1, 1, hw.MODOPS_ULTIMATE, hw.MPO_OFF), (fake.la, fake.d83, fake.active, fake.reg[("HKLM", MPO_KEY, "OverlayTestMode")]))
        again = hw.apply_os_optimization(self.ctx, dry_run=True, include_mpo=True, **self.kw(fake), reg_writer=fake.write)
        self.assertEqual([], again["steps"])
        backup = json.loads(Path(res["backup"]).read_text(encoding="utf-8"))
        self.assertEqual("APPLIED", backup["steps"][0]["result"]["status"])
        out = hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertEqual({"RESTORED"}, {s["status"] for s in out["steps"]})
        self.assertEqual(before, fake.state())  # MPO value deleted again, power copy removed, NTFS values back
    def test_non_admin_steps_are_needs_elevation_not_a_crash(self):
        fake = FakeOS(admin=False)
        res = hw.apply_os_optimization(self.ctx, dry_run=False, include_mpo=True, backup_dir=self.tmp, **self.kw(fake), reg_writer=fake.write)
        status = {s["name"]: s["result"]["status"] for s in res["steps"]}
        self.assertEqual({"ntfs_last_access": "NEEDS_ELEVATION", "power_plan": "APPLIED", "game_mode": "APPLIED", "game_dvr": "APPLIED", "mpo": "NEEDS_ELEVATION"}, status)
        self.assertEqual("UNKNOWN", res["audit"]["checks"]["ntfs_8dot3"]["status"])  # unreadable without admin: never planned
        self.assertEqual(2, fake.la)
        self.assertNotIn(("HKLM", MPO_KEY, "OverlayTestMode"), fake.reg)
        with self.assertRaises(ValueError):
            (bad := self.tmp / "bad.json").write_text("{}", encoding="utf-8")
            hw.restore_os_optimization(bad, runner=fake.run, reg_writer=fake.write)
    def test_crafted_backup_is_refused_before_any_change(self):
        gm = hw.OS_REGISTRY["game_mode"]
        good = {"name": "game_mode", "kind": "reg", "hive": gm[0], "key": gm[1], "value": gm[2], "previous": 0}
        for steps in ([], {"steps": []}, [{"name": "evil", "kind": "cmd", "revert": [["cmd", "/c", "calc"]]}], [{**good, "key": r"SYSTEM\CurrentControlSet\Services\X"}],
                      [{**good, "hive": "HKCR"}], [{**good, "previous": 2**32}], [{**good, "previous": "1"}], [{**good, "previous": True}],
                      [{"name": "ntfs_last_access", "previous": "1 & calc"}], [{"name": "ntfs_last_access", "previous": 7}], [{"name": "ntfs_8dot3", "previous": 0, "drive": "C: & x"}],
                      [{"name": "power_plan", "previous": "not-a-guid", "made": True}], [{"name": "power_plan", "previous": BAL, "made": "yes"}], [good, {"name": "mpo", "previous": 1}]):
            with self.subTest(steps=steps):
                fake = FakeOS()
                before = fake.state()
                (bad := self.tmp / "crafted.json").write_text(json.dumps(steps if isinstance(steps, dict) else {"schema": "modops.os-optimize-backup.v1", "steps": steps} if steps else []), encoding="utf-8")
                with self.assertRaises(ValueError): hw.restore_os_optimization(bad, runner=fake.run, reg_writer=fake.write)
                self.assertEqual((before, []), (fake.state(), [c for c in fake.calls if c[1] != "/getactivescheme"]))
        for args in (("HKLM", r"SOFTWARE\Evil", "X", 1), ("HKCR", gm[1], gm[2], 1), (*gm[:3], -1), (*gm[:3], "1")):
            with self.subTest(write=args), self.assertRaises(ValueError): hw._reg_write(*args)  # refused before winreg opens anything
        self.assertEqual({v[:3] for k, v in hw.OS_REGISTRY.items() if k != "hags"}, hw.OS_REG_WRITABLE)
    def test_snapshot_commands_never_run_and_owner_power_plan_stays(self):
        fake = FakeOS()
        res = hw.apply_os_optimization(self.ctx, dry_run=False, backup_dir=self.tmp, **self.kw(fake), reg_writer=fake.write)
        snap = json.loads(Path(res["backup"]).read_text(encoding="utf-8"))
        for s in snap["steps"]: s["revert"] = [["cmd", "/c", "calc"]]
        Path(res["backup"]).write_text(json.dumps(snap), encoding="utf-8")
        fake.active, fake.calls = hw.HIGH_PLAN, []  # the owner picked another plan after apply
        out = hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertEqual({"RESTORED"}, {s["status"] for s in out["steps"]})
        self.assertFalse([c for c in fake.calls if c[0] == "cmd" or c[1] == "/setactive"])
        self.assertEqual((hw.HIGH_PLAN, {BAL, hw.HIGH_PLAN}, 2, 0), (fake.active, fake.schemes, fake.la, fake.d83))
        fake.active = hw.HIGH_PLAN  # HIGH is OPTIMAL in the audit, so apply leaves it alone
        self.assertNotIn("power_plan", [s["name"] for s in hw.apply_os_optimization(self.ctx, dry_run=True, **self.kw(fake))["steps"]])
        second = hw.apply_os_optimization(self.ctx, dry_run=False, backup_dir=self.tmp, **self.kw(fake), reg_writer=fake.write)
        self.assertNotEqual(res["backup"], second["backup"])
        self.assertEqual(2, len(list(self.tmp.glob("os-optimize-backup-*.json"))))
    def test_failed_is_not_needs_elevation(self):
        fake = FakeOS()
        res = hw.apply_os_optimization(self.ctx, dry_run=False, backup_dir=self.tmp, **self.kw(fake), reg_writer=fake.write)
        snap = json.loads(Path(res["backup"]).read_text(encoding="utf-8"))
        snap["steps"] = [dict(s, previous="00000000-0000-0000-0000-000000000000") for s in snap["steps"] if s["name"] == "power_plan"]  # owner deleted the old plan
        Path(res["backup"]).write_text(json.dumps(snap), encoding="utf-8")
        self.assertEqual("FAILED", hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)["steps"][0]["status"])
        def missing(cmd):
            if cmd[1] == "/setactive": raise FileNotFoundError(2, "The system cannot find the file specified")
            return fake.run(cmd)
        self.assertEqual("FAILED", hw._os_step({"kind": "cmd", "apply": [["powercfg", "/setactive", BAL]]}, missing, fake.write)["status"])
    def test_8dot3_reads_line_one_in_any_language(self):
        def run_with(text, rc=0):
            fake = FakeOS()
            return lambda cmd: SimpleNamespace(returncode=rc, stdout=text, stderr="") if cmd[:3] == ["fsutil", "8dot3name", "query"] else fake.run(cmd)
        for text, rc, want in (("The volume state for Disable8dot3 is 0 (8dot3 name creation is enabled).\nThe registry state is: 1 (Disable 8dot3 name creation on all volumes).", 0, (0, "CHANGE")),
                               ("磁碟區狀態為：1 （已停用 8dot3 名稱建立）。\n登錄狀態為：2 （每個磁碟區設定 - 預設值）。", 0, (1, "OPTIMAL")),
                               ("Volume state unknown\nThe registry state is: 1 (x)", 0, (None, "UNKNOWN")), ("Error:  Access is denied.", 5, (None, "UNKNOWN"))):
            row = hw.audit_os_optimization(self.ctx, runner=run_with(text, rc), reg_reader=FakeOS().read, cache_dirs=self.cache)["checks"]["ntfs_8dot3"]
            self.assertEqual(want, (row["current"], row["status"]))
            self.assertEqual(rc != 0 and row["status"] == "UNKNOWN", row.get("detail", "").startswith("NEEDS_ELEVATION"))
    def test_unreadable_or_non_dword_registry_is_unknown_and_never_planned(self):
        fake = FakeOS()
        def read(hive, key, name):
            if name == "AutoGameModeEnabled": raise PermissionError(5, "Access is denied")
            return b"\x01\0\0\0" if name == "AppCaptureEnabled" else "5" if name == "OverlayTestMode" else fake.read(hive, key, name)
        res = hw.apply_os_optimization(self.ctx, dry_run=True, include_mpo=True, runner=fake.run, reg_reader=read, cache_dirs=self.cache)
        self.assertEqual(["UNKNOWN"] * 3, [res["audit"]["checks"][n]["status"] for n in ("game_mode", "game_dvr", "mpo")])
        self.assertFalse({"game_mode", "game_dvr", "mpo"} & {s["name"] for s in res["steps"]})
        json.dumps(res)  # REG_BINARY bytes never reach the snapshot
        winreg = __import__("winreg")
        key = mock.MagicMock()
        with mock.patch.object(winreg, "OpenKey", return_value=key) as ok, mock.patch.object(winreg, "QueryValueEx") as q:
            for got, want in (((5, winreg.REG_DWORD), 5), (("5", winreg.REG_SZ), "5"), ((5, winreg.REG_QWORD), {"regtype": winreg.REG_QWORD})):
                q.return_value = got
                self.assertEqual(want, hw._reg_read("HKCU", "k", "v"))
            self.assertTrue(ok.call_args.args[3] & winreg.KEY_WOW64_64KEY)
            ok.side_effect = FileNotFoundError(2, "absent")
            self.assertIsNone(hw._reg_read("HKCU", "k", "v"))
            ok.side_effect = PermissionError(5, "denied")
            with self.assertRaises(PermissionError): hw._reg_read("HKCU", "k", "v")
    def test_audio_over_48k_and_mpo_preview_in_summary(self):
        audit = hw.audit_os_optimization(self.ctx, **self.kw(FakeOS()), include_mpo=True)
        lines = modops._optimize_lines({"os": audit, "game": {"status": "OPTIMAL", "pending": []}})
        self.assertIn("[optimize] change audio: 96000 Hz -> <= 48000 Hz", lines)
        self.assertIn(f"[optimize] change mpo: None -> {hw.MPO_OFF}", lines)
        self.assertEqual("ADVISORY", hw.audit_os_optimization(self.ctx, **self.kw(FakeOS()))["checks"]["mpo"]["status"])
class InGameTune(FakeMO2, unittest.TestCase):
    HW = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None, "gpu": "NVIDIA GeForce RTX 5090"}
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        plug = self.mo2 / "mods" / "Core" / "SKSE" / "Plugins"
        (plug / "CommunityShaders").mkdir(parents=True)
        (plug / "EngineFixes.toml").write_text("[Patches]\nbMaxStdIO = false\niMaxStdIO = 2048\n", encoding="utf-8")
        (plug / "SSEDisplayTweaks.ini").write_text("[Render]\nFramerateLimit=60\n", encoding="utf-8")
        (plug / "PapyrusTweaks.ini").write_text("[Experimental]\nbSpeedUpNativeCalls = false\nbIgnoreMemoryLimit = false\n", encoding="utf-8")
        (plug / "ScrambledBugs.json").write_text("{broken", encoding="utf-8")
        self.cs = plug / "CommunityShaders" / "SettingsUser.json"
        self.cs.write_text(json.dumps({"Version": "2-0-6-0", "Upscaling": {}, "Disable at Boot": {"Effects11": True}}), encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Core\n")
        self.preset = next(p for p in json.loads((ROOT / "config" / "c1-presets.json").read_text(encoding="utf-8"))["presets"] if p["name"] == "low")
    def changes(self, **kw): return {(c["section"], c["key"]): c["new"] for c in st.tune(self.ctx, dry_run=True, hardware=self.HW, **kw)["changes"]}
    def test_cs2_and_engine_keys_but_papyrus_experimental_untouched(self):
        got = self.changes(preset=self.preset)
        self.assertEqual(("8192", "true"), (got[("Patches", "iMaxStdIO")], got[("Patches", "bMaxStdIO")]))
        self.assertFalse([k for k in got if k[0] == "Experimental"])  # upstream-off experimental Papyrus flags stay as the owner set them
        self.assertEqual((0, 2, 0.5, True, 32.0), (got[("Volumetric Lighting", "ExteriorQuality")], got[("Screen Space GI", "NumSlices")], got[("Cloud Shadows", "Opacity")],
                                                    got[("Disable at Boot", "VolumetricLighting")], got[("Grass Optimizations", "FullDetailPixelSize")]))
    def test_cs1_settings_ignore_cs2_block(self):
        have = {**st.CS_FEATURE_SETTINGS, **{(s, k): v for s, keys in self.preset["cs"].items() if s != "Upscaling" for k, v in keys.items()}}
        doc = {"Upscaling": {}, "Disable at Boot": {"Effects11": True}}
        for s, k in have: doc.setdefault(s, {})[k] = 0
        self.cs.write_text(json.dumps(doc), encoding="utf-8")  # a full CS 1.x file: no Version, every owned key present
        got = {(c["section"], c["key"]) for c in st.tune(self.ctx, dry_run=True, hardware=self.HW, preset=self.preset)["changes"] if c["file"] == str(self.cs)}
        cs2 = {(s, k) for s, keys in self.preset["cs2"].items() for k in keys} - set(have)
        self.assertTrue(cs2 and got and got <= set(have))
        self.assertIn(("Screen Space GI", "ResolutionMode"), got)
    def test_old_c1_winner_gains_cs2_and_audit_reports_without_writing(self):
        winner = {k: v for k, v in self.preset.items() if k != "cs2"}
        (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps({"winner": {"name": "low", "preset": winner}}), encoding="utf-8")
        self.assertEqual(self.preset["cs2"], st.c1_winner_preset(self.ctx)["cs2"])
        before = self.cs.read_bytes()
        with mock.patch.object(st, "_tune_hardware", return_value=self.HW): audit = st.optimize_game_audit(self.ctx)
        self.assertEqual(before, self.cs.read_bytes())
        self.assertEqual(("CHANGE", False), (audit["status"], audit["scrambled_bugs"]["valid_json"]))
        self.assertIn(("Cloud Shadows", "Opacity", 0.5), {(p["section"], p["key"], p["new"]) for p in audit["pending"]})
DESC = ("# header comment\r\n\r\n0xF~Skyrim.esm|A septim, the standard currency of the Empire.|99\r\n"
        "0x12~Update.esm|<font color='#FFD700'>Rare</font> coin worth 5 gold.\r\n"
        "MQ105Horn|Untranslated relic text.\r\n0x13~Update.esm|Tag lost here <b>x</b>.|-1\r\n0x14~Update.esm|カタカナ text.\r\n")
DICT = {"A septim, the standard currency of the Empire.": "一枚賽普金幣，帝國的標準貨幣。",
        "<font color='#FFD700'>Rare</font> coin worth 5 gold.": "<font color='#FFD700'>稀有</font>硬幣，值 5 枚金幣。",
        "Tag lost here <b>x</b>.": "這裡的標籤遺失了。"}
class DescIni(unittest.TestCase):
    def test_parse_keeps_prefix_priority_comments_and_eol(self):
        rows = [r for r in tr.parse_desc_ini(DESC) if "text" in r]
        self.assertEqual(("0xF~Skyrim.esm", "99", "\r\n"), (rows[0]["key"], rows[0]["priority"], rows[0]["eol"]))
        self.assertEqual(("MQ105Horn", None, "-1"), (rows[2]["key"], rows[2]["priority"], rows[3]["priority"]))
        self.assertEqual(DESC, "".join(r["raw"] for r in tr.parse_desc_ini(DESC)))
    def test_translate_uses_dictionary_and_guards_tags(self):
        out, changed = tr.translate_desc_ini(DESC, DICT)
        lines = out.split("\r\n")
        self.assertEqual("0xF~Skyrim.esm|" + tr.taiwan_unify(DICT["A septim, the standard currency of the Empire."], surface="plugin") + "|99", lines[2])
        self.assertTrue(lines[3].startswith("0x12~Update.esm|<font color='#FFD700'>") and "稀有" in lines[3])
        self.assertEqual(["# header comment", "", "MQ105Horn|Untranslated relic text.", "0x13~Update.esm|Tag lost here <b>x</b>.|-1"], [lines[0], lines[1], lines[4], lines[5]])
        self.assertEqual(2, len(changed))  # the tag-dropping entry fails batch_problems; kana never translates
        self.assertEqual((DESC, {}), tr.translate_desc_ini(DESC, {}))
        data, _ = tr.fill_desc_ini(b"\xef\xbb\xbf" + DESC.encode("utf-8"), DICT)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf") and not data.startswith(b"\xef\xbb\xbf" * 2) and "稀有" in data.decode("utf-8-sig"))
    def test_multiline_or_priority_shaped_translation_is_refused(self):
        text = "0x20~A.esp|A plain gold ring.\r\n0x21~A.esp|Rank 7 ring.|5\r\n0x22~A.esp|Rank 7 ring.\r\n"
        bad = {"A plain gold ring.": "一枚普通\r金戒指。", "Rank 7 ring.": "七級戒指。|7"}  # both pass batch_problems
        out, changed = tr.translate_desc_ini(text, bad)
        self.assertEqual(({}, text), (changed, out))  # a | in the text would add a field, so even a row with its own |5 keeps English
        odd = "0x1~A.esp|<font>Gem.|1 \n0x2~A.esp|Gem.|<font>|1\n"  # live ScrollDescriptions2_DESC.ini rows 91 and 123
        self.assertEqual([("<font>Gem.", "1", "|1 "), ("Gem.", None, "|<font>|1")], [(r["text"], r["priority"], r["tail"]) for r in tr.parse_desc_ini(odd) if "text" in r])
        self.assertEqual("0x1~A.esp|<font>寶石。|1 \n0x2~A.esp|寶石。|<font>|1\n", tr.translate_desc_ini(odd, {"<font>Gem.": "<font>寶石。", "Gem.": "寶石。"})[0])
    def test_report_and_providers_take_root_files_only(self):
        mo2 = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (sub := (mod := mo2 / "mods" / "M") / "sub").mkdir(parents=True)
        (mod / "Dir_DESC.ini").mkdir()
        for p in (sub / "Deep_DESC.ini", mod / "Root_DESC.ini"): p.write_text("0x1~A.esp|English text here.\n", encoding="utf-8")
        self.assertEqual(["root_desc.ini"], [k for k in tr.resource_providers(mo2, ["M"]) if k.endswith("_desc.ini")])
        rep = tr.desc_ini_report({"root_desc.ini": ("M", mod / "Root_DESC.ini"), "sub/deep_desc.ini": ("M", sub / "Deep_DESC.ini"), "dir_desc.ini": ("M", mod / "Dir_DESC.ini")})
        self.assertEqual((1, 1), (rep["files"], rep["english_left"]))
class DescIniProfile(FakeMO2, unittest.TestCase):
    def test_cht_fill_writes_desc_overlay_and_report_counts_english(self):
        coins = self.mo2 / "mods" / "Coins"
        coins.mkdir(parents=True)
        (coins / "Coins_DESC.ini").write_bytes(DESC.encode("utf-8"))
        self.ctx.profile_dir.mkdir(parents=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Coins\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("", encoding="utf-8")
        before = tr.desc_ini_status(self.ctx)
        self.assertEqual((1, 5, 4, "MQ105Horn"), (before["files"], before["total_entries"], before["english_left"], before["samples"][2]["key"]))
        res = tr.build_cht_fill(self.ctx, DICT, self.base / "out" / tr.FILL_NAME)
        row = next(r for r in res["resource_files"] if r["surface"] == "desc_ini")
        self.assertEqual(("Coins_DESC.ini", 2), (row["relative"], row["strings"]))
        (fill := self.mo2 / "mods" / tr.FILL_MOD).mkdir()
        (fill / "Coins_DESC.ini").write_bytes(Path(row["path"]).read_bytes())
        (self.ctx.profile_dir / "modlist.txt").write_text(f"+{tr.FILL_MOD}\n+Coins\n", encoding="utf-8")
        after = tr.desc_ini_status(self.ctx)
        self.assertEqual((1, 2, tr.FILL_MOD), (after["files"], after["english_left"], after["samples"][0]["mod"]))
        (coins / "Folder_DESC.ini").mkdir()  # a folder never counts or crashes
        self.assertEqual(1, tr.desc_ini_status(self.ctx)["files"])
        fin = __import__("modops_finalscan").verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 2, 2), (fin["ok"], fin["desc_ini"]["english_left"], fin["counts"]["desc_ini_english_left"]))  # GAP-1: English *_DESC.ini rows fail the final gate
CRASH_DLL = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF8AB12 hdtSMP64.dll+0012A40
PROBABLE CALL STACK:
	[0] 0x7FF8AB12 hdtSMP64.dll+0012A40
	[1] 0x7FF6A000 SkyrimSE.exe+0100000
	[2] 0x7FF8C000 SomeMod.dll+0000400
POSSIBLE RELEVANT OBJECTS:
	RSP+48: (Character*) "Lydia" [0x000A2C94] ("Skyrim.esm")
MODULES:
	nvwgf2umx.dll 0x7FF800000
PLUGINS:
	[ 0] "Skyrim.esm"
"""
CRASH_NIF = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A123 SkyrimSE.exe+0D6DDDA
POSSIBLE RELEVANT OBJECTS:
	RSP+60: (BSFadeNode*) "meshes\\armor\\broken\\cuirass.nif"
	RSP+80: (TESObjectARMO*) "Broken Cuirass" [0x2A000801] ("BrokenArmor.esp")
"""
CRASH_MASTER = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A123 SkyrimSE.exe+0198090
POSSIBLE RELEVANT OBJECTS:
	RSP+60: (TESForm*) [0x05001234] ("Orphan Patch.esp") missing master Dawnguard.esm
"""

class CrashDiagnosis(unittest.TestCase):
    def setUp(self): self.dir = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
    def diag(self, name, text):
        (p := self.dir / name).write_text(text, encoding="utf-8")
        return lg.diagnose_crash_log(p)
    def test_dll_nif_and_master_signatures(self):
        dll = self.diag("crash-1.log", CRASH_DLL)
        self.assertEqual(("skse_plugin", "12A40", "000A2C94"), (dll["faulting"], dll["rva"], dll["formids"][0]))
        self.assertEqual(["SKSE_PLUGIN_DLL", "SKELETON_PHYSICS"], [h["code"] for h in dll["hints"]])  # nvwgf2umx in MODULES is no evidence
        self.assertEqual(["hdtsmp64.dll+12A40", "somemod.dll+400"], dll["top_frames"])
        nif = self.diag("crash-2.log", CRASH_NIF)
        self.assertEqual(("game", ["meshes\\armor\\broken\\cuirass.nif"], ["BrokenArmor.esp"]), (nif["faulting"], nif["assets"], nif["plugins"]))
        self.assertEqual(["MESH_NIF", "PLUGIN_RECORD"], [h["code"] for h in nif["hints"]])
        master = self.diag("crash-3.log", CRASH_MASTER)
        self.assertEqual(["MISSING_MASTER", "PLUGIN_RECORD"], [h["code"] for h in master["hints"]])
        __import__("os").utime(master["log"], (2e9, 2e9))
        self.assertEqual(master["log"], lg.diagnose_crash_log(self.dir)["log"])  # a folder yields its newest crash log
    def test_absent_log(self):
        self.assertEqual("ABSENT", lg.diagnose_crash_log(self.dir)["status"])
        self.assertEqual("ABSENT", lg.diagnose_crash_log(None)["status"])
    def test_apostrophes_non_utf8_and_non_files(self):
        text = CRASH_NIF.replace('"meshes\\armor\\broken\\cuirass.nif"', '"meshes\\lydia\'s\\body.nif"').replace('("BrokenArmor.esp")', '("Lydia\'s Armor.esp")')
        (log := self.dir / "crash-1.log").write_bytes(text.encode("utf-8") + b"\tRSP+90: (TESNPC*) \"Caf\xe9\" [0x00000014] (\"Skyrim.esm\")\n")
        (self.dir / "crash-9.log").mkdir()  # newest by name, but a folder
        try: __import__("os").symlink(self.dir / "gone.log", self.dir / "crash-8.log")
        except OSError: pass  # symlinks need privilege on Windows; the folder covers the is_file filter
        rep = lg.diagnose_crash_log(self.dir)
        self.assertEqual((str(log), ["meshes\\lydia's\\body.nif"], ["Lydia's Armor.esp", "Skyrim.esm"]), (rep["log"], rep["assets"], rep["plugins"]))
        self.assertIn("PLUGIN_RECORD", [h["code"] for h in rep["hints"]])
class RuleLogsAndSaves(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.ini = self.base / "ini"
        self.skse = self.ctx.ini / "SKSE"
        self.skse.mkdir(parents=True)
    def test_e4_extended_reports_errors_and_never_blocks(self):
        (self.skse / "po3_KeywordItemDistributor.log").write_text("[08:41:14.882] [1] [I] KID v4\n[08:41:56.756] [1] [W] [ANY][0x802~a.esp] SKIP - (form not found)\n", encoding="utf-8")
        (self.skse / "po3_SpellPerkItemDistributor.log").write_text("[x] [A_DISTR.ini] [0x800] (B.esp) FAIL - formID doesn't exist\n", encoding="utf-8")
        (self.skse / "OpenAnimationReplacer.log").write_text("[08:41:15.513] [1] [I] Creating replacement animations for x\n", encoding="utf-8")
        out = lg.evaluate_e4_extended(self.ctx)
        self.assertEqual(("WARN", 0, 1), (out["kid"]["status"], out["kid"]["errors"], out["kid"]["warnings"]))
        self.assertEqual(("WARN", 1), (out["spid"]["status"], out["spid"]["errors"]))
        self.assertIn("formID doesn't exist", out["spid"]["samples"][0])
        self.assertEqual(("PASS", "ABSENT"), (out["oar"]["status"], out["bos"]["status"]))
        self.assertFalse(any(r["blocking"] for r in out.values()))
    def test_e4_extended_case_counts_stale_and_no_ini(self):
        (self.skse / "SkyPatcher.log").write_text("[12:00:01] [ERROR] bad filter\n", encoding="utf-8")
        (self.skse / "SoundRecordDistributor.log").write_text("[12:00:01] [WARNING] odd entry\n", encoding="utf-8")
        (self.skse / "po3_BaseObjectSwapper.log").write_text("[12:00:01] [I] 0 invalid entries\n[12:00:01] [I] 12 swaps\n", encoding="utf-8")
        (self.skse / "PayloadInterpreter.log").write_text("[12:00:01] [I] 3 invalid entries\n", encoding="utf-8")
        out = lg.evaluate_e4_extended(self.ctx)
        self.assertEqual([("WARN", 1, 0), ("WARN", 0, 1), ("PASS", 0, 0), ("WARN", 0, 1)], [(out[n]["status"], out[n]["errors"], out[n]["warnings"]) for n in ("skypatcher", "srd", "bos", "payload")])
        for text, want in (("payloadManager.cpp: Error: invalid key. Key should begin with $.", ("WARN", 1, False)), ("[I] mapping loaded for $A\n[I] mapping loaded for $ErrorHandler", ("PASS", 0, False))):
            (self.skse / "PayloadInterpreter.log").write_text(text + "\n", encoding="utf-8")
            row = lg.evaluate_e4_extended(self.ctx)["payload"]
            with self.subTest(text=text): self.assertEqual(want, (row["status"], row["errors"], row["blocking"]))
        stale = lg.evaluate_e4_extended(self.ctx, launched_at=(self.skse / "SkyPatcher.log").stat().st_mtime + 60)
        self.assertEqual(("STALE", "ABSENT"), (stale["skypatcher"]["status"], stale["kid"]["status"]))
        self.ctx.ini = None
        self.assertEqual({"ABSENT"}, {r["status"] for r in lg.evaluate_e4_extended(self.ctx).values()})
    def test_rule_log_triage_buckets(self):
        self.profile_files(plugins="*Active.esp\nOff.esp\n")
        w = lambda key, *rows: (self.skse / lg.E4X_LOGS[key]).write_text("\n".join(rows) + "\n", encoding="utf-8")
        w("kid", "[1] [2] [I] fine", "[1] [2] [W] \t[ANY][0xD62~Gone Mod.esp] SKIP - (form not found)", "[1] [2] [W] \t[ANY][0x1~Active.esp] SKIP - (form not found)",
          "[1] [2] [W] \t[ANY][0X826Active.esp] SKIP - (mod not found)", "[1] [2] [E] \tInvalid/missing filters, skipping distribution")
        w("bos", "[1] [E] \tfail : [0x2D847~Skyrim.esm|0x800~Off.esp] (SWAP formID not found)", "[1] [E] \tfail : [0x1~Skyrim.esm|SomeEditorId] (SWAP formID not found)")
        w("skypatcher", "[1][info] Gone.esp not found or is not a valid plugin file, skipping config file .\\Data\\SKSE\\Gone.esp.ini.", "[1][error] Failed to dispatch message to MergeMapper")
        out = lg.triage_rule_logs(self.mo2, self.ctx.profile_dir, self.skse)
        self.assertEqual((3, 2, 2), tuple(out[k] for k in ("missing_plugin", "active_plugin_error", "unattributed")))
        self.assertEqual(("LOG_MISSING", 1), (out["logs"]["spid"]["status"], out["logs"]["bos"]["missing_plugin"]))
        self.profile_files(plugins="")
        self.assertEqual((0, 0, 7), tuple(lg.triage_rule_logs(self.mo2, self.ctx.profile_dir, self.skse)[k] for k in ("missing_plugin", "active_plugin_error", "unattributed")))
    def test_jbo_warning_is_benign_only_with_all_paths_in_every_hkx(self):
        warn, char = "WARN : FNIS Parser > Scan FNIS Animations > JBO in defaultmale > FAILED\n", self.base / "out" / "meshes" / "actors" / "character"
        self.assertEqual(11, len(lg._JBO_ANIMS))
        for rel in lg._JBO_HKX:
            self.assertFalse(lg.jbo_verified(self.base / "out"))
            (char / rel).parent.mkdir(parents=True, exist_ok=True)
            (char / rel).write_bytes(b"\0".join(lg._JBO_ANIMS).upper())
        got = lambda text: lg.gate_pandora(text, {}, output=self.base / "out")["unlisted_count"]
        self.assertEqual((0, 1), (got(warn), got(warn.replace("JBO", "Other"))))
        (char / lg._JBO_HKX[1]).write_bytes(b"\0".join(lg._JBO_ANIMS[1:]))
        self.assertEqual(1, got(warn))
    def test_uncovered_jewelry_with_built_meshes_is_info(self):
        for mod in ("HDT Necklaces", "Stringy Body"): (d := self.mo2 / "mods" / mod / "meshes" / "a").mkdir(parents=True), (d / "x.NIF").write_bytes(b"n")
        rows = lg.bodyslide_uncovered_rows(self.mo2, ["HDT Necklaces", "Stringy Body", "Unbuilt Amulet"])
        self.assertEqual(["INFO", "WARN", "WARN"], [r["status"] for r in rows])
    def test_conflict_detail_keeps_only_high_impact_needs_patch(self):
        import modops_conflict_patch as cp
        rec = lambda kind, cls: {"label": f"{kind} a.esm:000001", "type": kind, "class": cls, "forwards": 0, "winner": "B.esp", "reasons": [["NEEDS_PATCH", "B_BOTH_CHANGED", "DATA"], ["KEPT", "X", "EDID"]]}
        cp.write_conflict_detail(self.ctx.profile_dir, [rec("QUST", "NEEDS_PATCH"), rec("NPC_", "KEPT"), rec("WEAP", "NEEDS_PATCH"), rec("RACE", "NEEDS_PATCH")])
        got = modops.load_json(self.ctx.profile_dir / "modops-conflicts-detail.json")
        self.assertEqual((2, {"QUST": 1, "RACE": 1}, ["DATA:B_BOTH_CHANGED"]), (got["count"], got["by_type"], got["records"][0]["reasons"]))
    def test_hardware_report_reads_auto_hdr_for_the_game_exe(self):
        exe, seen, hdr = self.game / "SkyrimSE.exe", [], {"hdr_active": True}
        values = {"directxuserglobalsettings": "AutoHDREnable=1;", str(exe).casefold(): "AutoHDREnable=0;"}
        read = lambda e: seen.append(e) or hw.read_autohdr(e, values=values)
        for cs, want in ((False, "HDR_PASSTHROUGH"), (True, "CS_HDR")):
            ctx = SimpleNamespace(game=self.game, profile_dir=self.base, catalogue=self.base / "hw.json", cs_hdr=cs)
            modops.write_json(ctx.catalogue, {"scale": {}})
            gpu = {"luid": None, "driver_version": "1", "vendor": "nvidia"}
            backend = SimpleNamespace(autohdr_enabled=read, system_memory_bytes=lambda: 1)
            with mock.patch.object(hw, "probe_dxgi_adapters", return_value=[]), mock.patch.object(hw, "select_primary_gpu", return_value=gpu), mock.patch.object(hw, "probe_hdr_display", return_value=hdr), mock.patch.object(hw, "recommend_tiers", return_value={}):
                self.assertEqual(want, hw.build_hardware_report(ctx, backend=backend, write=False)["auto_hdr"]["status"])
        self.assertEqual([exe, exe], seen)
    def test_basalt_resume_marker_rules_and_breakaway_fallback(self):
        import modops_hostlock as hl, modops_models as models
        marker, now, start = self.base / "resume-basalt.json", time.time(), mock.Mock()
        with mock.patch.dict("os.environ", {hl.LOCK_ENV: str(self.base / "host.lock")}), mock.patch.object(hl, "skyrim_live", return_value=False):
            for bad in ("{broken", "[]", "{}", *(json.dumps({"stopped_at": v}) for v in (True, "1", None, [], float("nan"), float("inf"), 10**400, now - 7 * 3600, now + 600))):
                marker.write_text(bad, encoding="utf-8")
                with self.subTest(bad=bad[:40]): self.assertEqual(("NO_MARKER", False), (hl.resume_llm_servers(env={}, starter=start)["reason"], marker.exists()))
            start.assert_not_called()
            for result, kept in (({"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}, True), ({"ok": False, "reason": "LAUNCHER_NOT_FOUND"}, False), ({"ok": True}, False)):
                marker.write_text(json.dumps({"stopped_at": now}), encoding="utf-8")
                seen = lambda: self.assertTrue(marker.exists()) or result
                with self.subTest(result=result): self.assertEqual((result, kept), (hl.resume_llm_servers(env={}, starter=seen), marker.exists()))
            marker.write_text(json.dumps({"stopped_at": now}), encoding="utf-8")
            with mock.patch.dict(sys.modules), mock.patch.object(hl, "resume_llm_servers", return_value={"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}) as resume, contextlib.redirect_stderr(io.StringIO()) as err:
                sys.modules.pop("unittest", None)
                with hl.held("t"): pass
            resume.assert_called_once_with(timeout=45)
            self.assertIn("NOT_HEALTHY_AFTER_START", err.getvalue())
        with mock.patch.object(models, "_launch_argv", return_value=["x"]), mock.patch.object(models.subprocess, "Popen", side_effect=[PermissionError(5, "job"), None]) as popen:
            models.ensure_executor_server(env={}, port_probe=lambda p: False, timeout=0)
        first, second = (c.kwargs["creationflags"] for c in popen.call_args_list)
        self.assertEqual(getattr(models.subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), first ^ second)
    def test_save_health_truncated_non_utf8_oversize_and_unreadable(self):
        self.ess("big.ess", player=b"Caf\xe9", size=36 * 2**20)
        (trunc := self.ess("trunc.ess")).write_bytes(trunc.read_bytes()[:20])
        (self.ctx.profile_dir / "saves" / "folder.ess").mkdir()
        rows = {Path(r["file"]).name: r for r in lg.inspect_save_health(self.ctx)["saves"]}
        self.assertEqual({"big.ess", "trunc.ess"}, set(rows))
        self.assertEqual(("WARN", ["ESS_OVER_35MB"], "Caf\ufffd"), (rows["big.ess"]["status"], rows["big.ess"]["reasons"], rows["big.ess"]["player"]))
        self.assertEqual("FAIL", rows["trunc.ess"]["status"])
        self.assertTrue(rows["trunc.ess"]["reasons"][0].startswith("HEADER_CORRUPT"))
        with mock.patch("modops_vfs_engine.save_details", side_effect=PermissionError(13, "locked")): rep = lg.inspect_save_health(self.ctx)
        big = next(r for r in rep["saves"] if r["file"].endswith("big.ess"))
        self.assertEqual(("FAIL", "WARN"), (rep["status"], big["status"]))
        self.assertTrue(big["reasons"][0].startswith("UNREADABLE: PermissionError"))
    def ess(self, name, *, player="Prisoner", size=0, magic=b"TESV_SAVEGAME", plugins=("Skyrim.esm",)):
        ws = lambda s: struct.pack("<H", len(b := s if isinstance(s, bytes) else s.encode("utf-8"))) + b
        hdr = struct.pack("<II", 12, 7) + ws(player) + struct.pack("<I", 3) + ws("Whiterun") + ws("Day 1") + ws("NordRace") + struct.pack("<HffQIIH", 0, 0.0, 1.0, 0, 1, 1, 1)
        info = bytes([len(plugins)]) + b"".join(ws(p) for p in plugins) + struct.pack("<H", 0)
        body = bytes([78]) + struct.pack("<I", len(info)) + info
        packed = zlib.compress(body)
        raw = magic + struct.pack("<I", len(hdr)) + hdr + b"\0" * 4 + struct.pack("<II", len(body), len(packed)) + packed
        (saves := self.ctx.profile_dir / "saves").mkdir(parents=True, exist_ok=True)
        (saves / name).write_bytes(raw + b"\0" * size)
        return saves / name
    def test_save_health_header_bloat_and_corrupt(self):
        self.assertEqual("ABSENT", lg.inspect_save_health(self.ctx)["status"])
        good = self.ess("good.ess", plugins=("Skyrim.esm", "Update.esm"))
        good.with_suffix(".skse").write_bytes(b"\0" * 1024)
        rep = lg.inspect_save_health(self.ctx)
        row = rep["saves"][0]
        self.assertEqual(("PASS", "Prisoner", 7, "Whiterun", 2), (rep["status"], row["player"], row["save_number"], row["location"], row["plugins_full"]))
        good.with_suffix(".skse").write_bytes(b"\0" * (6 * 2**20))
        self.assertEqual(["COSAVE_OVER_5MB"], lg.inspect_save_health(self.ctx)["saves"][0]["reasons"])
        self.ess("bad.ess", magic=b"NOT_A_SAVEGAM")
        rep = lg.inspect_save_health(self.ctx)
        self.assertEqual("FAIL", rep["status"])
        self.assertTrue(next(r for r in rep["saves"] if r["file"].endswith("bad.ess"))["reasons"][0].startswith("HEADER_CORRUPT"))
class DoctorAndCli(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.ctx.ini = self.base / "ini"
        (self.ctx.profile_dir / "modlist.txt").write_text("", encoding="utf-8")
        for name, data in (("capacity", {"counts": {"full": 136, "light": 953}, "limit_full": 254, "limit_light": 4096, "over_capacity": False}),
                           ("refcount", {"spec_count": 319446, "spec_threshold": 800000, "status": "REPORT"}), ("done", {"status": "DONE", "generated_at": "t"}),
                           ("finalscan", {"ok": True, "counts": {"english_left": 0}})):
            (self.ctx.profile_dir / f"modops-{name}.json").write_text(json.dumps(data), encoding="utf-8")
    def test_run_doctor_combines_every_view(self):
        rep = modops_audit.run_doctor(self.ctx, os_audit={"summary": {"OPTIMAL": 9}})
        self.assertEqual((136, 319446, "DONE", True, "UNPINNED"), (rep["capacity"]["full"], rep["ref_handles"]["spec_count"], rep["cht"]["done"], rep["cht"]["finalscan_ok"], rep["bsarch"]["status"]))
        self.assertEqual((0, "ABSENT", "ABSENT"), (rep["cht"]["desc_ini"]["files"], rep["save_health"]["status"], rep["crash"]["status"]))
        self.assertEqual({"ABSENT"}, {r["status"] for r in rep["e4_extended"].values()})
        self.assertGreaterEqual(rep["mirrors"]["direct_mirrors"], 1)
        self.assertGreaterEqual(rep["tiers"]["effective_verified_max"], 1000)
        self.assertEqual(9, len(modops_audit.doctor_lines(rep)))
    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = modops.main([*argv, "--mo2", str(self.mo2), "--profile", self.ctx.profile])
        return rc, buf.getvalue()
    def test_cli_routes_each_health_command(self):
        os_rep = {"checks": {"game_mode": {"status": "CHANGE", "current": 0, "recommended": 1}}, "summary": {"CHANGE": 1}}
        with mock.patch.object(hw, "audit_os_optimization", return_value=os_rep), mock.patch.object(st, "optimize_game_audit", return_value={"status": "OPTIMAL", "pending": []}):
            rc, out = self.cli("optimize")
        self.assertEqual(0, rc)
        self.assertIn("[optimize] change game_mode: 0 -> 1", out)
        (log := self.base / "crash-9.log").write_text(CRASH_NIF, encoding="utf-8")
        rc, out = self.cli("diagnose-crash", "--log", str(log))
        self.assertTrue(rc == 0 and "[diagnose-crash] DIAGNOSED SkyrimSE.exe ['MESH_NIF', 'PLUGIN_RECORD']" in out)
        with mock.patch.object(lg, "inspect_save_health", return_value={"status": "PASS", "saves": []}) as sh: rc, out = self.cli("save-health")
        self.assertTrue(rc == 0 and sh.called and "[save-health] PASS: 0 save(s)" in out)
        with mock.patch.object(modops_audit, "run_doctor", return_value={"schema": "modops.doctor.v1"}): rc, out = self.cli("doctor", "--json")
        self.assertEqual((0, "modops.doctor.v1"), (rc, json.loads(out)["schema"]))
        with mock.patch.object(hw, "restore_os_optimization", return_value={"steps": [{"name": "power_plan", "status": "RESTORED"}]}) as ro:
            rc, out = self.cli("optimize", "--restore-os", str(self.base / "b.json"))
        self.assertTrue(rc == 0 and ro.called and "[optimize] restore power_plan: RESTORED" in out)
    def test_cli_flag_conflicts_json_only_and_failure_exit_codes(self):
        for argv in (("--audit", "--apply"), ("--apply", "--restore-os", "b.json"), ("--audit", "--restore-os", "b.json"), ("--restore-os", "b.json", "--include-mpo")):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): self.cli("optimize", *argv)
        game = {"status": "OPTIMAL", "pending": []}
        with mock.patch.object(hw, "audit_os_optimization", return_value={"checks": {}, "summary": {}}) as au, mock.patch.object(st, "optimize_game_audit", return_value=game):
            rc, out = self.cli("optimize", "--include-mpo", "--json")
        self.assertEqual((0, {}, True), (rc, json.loads(out)["os"]["checks"], au.call_args.kwargs["include_mpo"]))
        for status, want in (("RESTORED", 0), ("NEEDS_ELEVATION", 1), ("FAILED", 1)):
            with mock.patch.object(hw, "restore_os_optimization", return_value={"steps": [{"name": "mpo", "status": status}]}):
                self.assertEqual(want, self.cli("optimize", "--restore-os", str(self.base / "b.json"))[0])
        applied = {"os": {"steps": [{"name": "mpo", "result": {"status": "NEEDS_ELEVATION"}}], "audit": {"checks": {}, "summary": {}}}, "game": {"changes": []}}
        with mock.patch.object(hw, "apply_os_optimization", return_value=applied["os"]), mock.patch.object(modops, "_tune_with_runtime", return_value=applied["game"]), mock.patch.object(modops, "require_owned_profile"):
            rc, out = self.cli("optimize", "--apply")
        self.assertEqual((1, True), (rc, "[optimize] mpo: NEEDS_ELEVATION" in out))
        with mock.patch.object(lg, "inspect_save_health", return_value={"status": "FAIL", "saves": [{"status": "FAIL", "file": "x.ess", "reasons": ["HEADER_CORRUPT: x"]}]}):
            self.assertEqual(1, self.cli("save-health")[0])
            rc, out = self.cli("save-health", "--json")
        self.assertEqual((1, "FAIL"), (rc, json.loads(out)["status"]))
        (log := self.base / "crash-9.log").write_text(CRASH_NIF, encoding="utf-8")
        self.assertEqual("DIAGNOSED", json.loads(self.cli("diagnose-crash", "--log", str(log), "--json")[1])["status"])
    def test_doctor_survives_a_bsarch_crash(self):
        with mock.patch("modops_build_pipeline.find_bsarch", side_effect=RuntimeError("boom")):
            self.assertEqual("ERROR", modops_audit.run_doctor(self.ctx, os_audit={})["bsarch"]["status"])
class NeonP3PinnedDirect(FakeMO2, unittest.TestCase):
    def test_pre_pinned_direct_candidate_without_repo_or_tag(self):
        prof = self.mo2 / "profiles" / "Smoke"
        (prof / "saves").mkdir(parents=True, exist_ok=True)
        (prof / "modlist.txt").write_text("+Crash Logger\n", encoding="utf-8")
        self.catalog([self.entry("Crash Logger", kind="nexus", category="Core", modid=59596, fileid=1, plugins=[], priority=1)])
        pref = {"source_policy": src.PREFERRED, "kind": "direct", "url": "https://example.invalid/CrashLogger.7z", "archive": "CrashLogger.7z", "sha256": "ab" * 32, "repo": None}
        with mock.patch.object(src, "resolve_preferred_source", return_value=pref):
            spec = src.discover_renewal_spec(self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json",
                                             query_fn=lambda *_a, **_k: {"mods": {"nodes": []}}, files_fn=lambda *_a, **_k: [], contents_fn=lambda *_a: [])
        cand = next(c for c in spec["slots"]["crash-logger"]["candidates"] if c["id"] == "crashlogger-59818")
        self.assertEqual((pref["url"], pref["sha256"], src.PREFERRED), (cand["url"], cand["sha256"], cand["preferred_source"]))
        self.assertNotIn("repo", cand)
if __name__ == "__main__": unittest.main()
