import os, time, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, po, put, rbytes, rtxt, md, ae, at
import modops_shared

OLD_NS = (time.time_ns() - 3600 * 10**9)

class GeneratorScopeTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.exe = self.base / "PGPatcher.exe"
        put(self.exe, b"tool one")
        self.out = self.mp('PGPatcher Output')
        self.entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        md(self.mp('Meshy/meshes'))
        put(self.mp('Meshy/meshes/m.nif'), b"mesh")
        md(self.mp('PluginOnly'))
        put(self.mp('PluginOnly/PluginOnly.esp'), b"TES4")
        self.runs, self.payload = [], {"a.dds": b"same", "b.dds": b"one"}

    def run_generator(self, ctx, exe, args, label, done_file=None):
        self.runs.append(label)
        md(self.out / "textures")
        for name, data in self.payload.items(): put(self.out / "textures" / name, data)
        put(done_file, b"TES4")

    def generate(self, modlist):
        put(self.pf("modlist.txt"), modlist)
        with po(modops, "find_pgpatcher", self.exe), po(modops, "run_mo2_generator", se=self.run_generator), \
             po(modops, "body_receipt_fingerprints", {}), po(modops, "write_profile"):
            return modops.generate(self.ctx, self.entries)

    def test_s1_plugin_only_toggle_keeps_pgpatcher_current(self):
        self.generate("+Meshy\n+PluginOnly\n")
        self.generate("+Meshy\n-PluginOnly\n")
        ae(1, len(self.runs))
        self.generate("-Meshy\n-PluginOnly\n")  # a mod that ships meshes still invalidates
        ae(2, len(self.runs))
        (self.out / 'textures/a.dds').unlink()  # output digest check stays intact
        self.generate("-Meshy\n-PluginOnly\n")
        ae(3, len(self.runs))

    def test_s1_pure_bsa_toggle_invalidates_pgpatcher(self):
        md(self.mp('PureBsa'))
        put(self.mp('PureBsa/PureBsa.bsa'), b"BSA")  # meshes and textures packed, no loose folders
        self.generate("+Meshy\n+PureBsa\n+PluginOnly\n")
        self.generate("+Meshy\n+PureBsa\n-PluginOnly\n")
        ae(1, len(self.runs))
        self.generate("+Meshy\n-PureBsa\n-PluginOnly\n")
        ae(2, len(self.runs))

    def test_s2_identical_regenerated_file_keeps_mtime(self):
        self.generate("+Meshy\n")
        for name in ("a.dds", "b.dds"): os.utime(self.out / "textures" / name, ns=(OLD_NS, OLD_NS))
        put(self.exe, b"tool two")  # forces a re-run
        self.payload["b.dds"] = b"two"
        self.generate("+Meshy\n")
        at(
            ((2, OLD_NS)) == ((len(self.runs), (self.out / 'textures/a.dds').stat().st_mtime_ns))
            and (OLD_NS) != ((self.out / 'textures/b.dds').stat().st_mtime_ns) and not (self.out.with_name(self.out.name + ".modops-prev").exists())
        )

class HashMemoTests(FakeMO2, unittest.TestCase):
    def test_s6_memo_invalidates_on_size_and_mtime(self):
        path = self.base / "f.bin"
        put(path, b"aaaa")
        os.utime(path, ns=(OLD_NS, OLD_NS))
        first = modops_shared.hash_file(path)
        with po(modops_shared.hashlib, "new", se=AssertionError("memo miss")):
            ae(first, modops_shared.hash_file(path))
        put(path, b"aaaaa")
        os.utime(path, ns=(OLD_NS, OLD_NS))  # same mtime, new size
        ae(modops_shared.sha256_bytes(b"aaaaa"), modops_shared.hash_file(path))
        put(path, b"bbbbb")
        os.utime(path, ns=(OLD_NS + 10**9, OLD_NS + 10**9))  # same size, new mtime
        ae(modops_shared.sha256_bytes(b"bbbbb"), modops_shared.hash_file(path))
        put(path, b"ccccc")  # fresh mtime: never memoised, so a same-tick rewrite cannot go stale
        ae(modops_shared.sha256_bytes(b"ccccc"), modops_shared.hash_file(path))
        put(path, b"ddddd")
        ae(modops_shared.sha256_bytes(b"ddddd"), modops_shared.hash_file(path))

class SettingsAndNamesTests(FakeMO2, unittest.TestCase):
    def test_c12_corrupt_local_settings_is_modops_error(self):
        path = self.base / "local-settings.json"
        for text in ("{bad", "", "[]", "null"):
            put(path, text)
            with self.subTest(text=text), mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}):
                with self.assertRaises(modops.ModopsError): modops.Context(SimpleNamespace())

    def test_c18_reserved_device_names(self):
        for bad in ("CON", "con.7z", "CON .7z", "NUL.txt", "COM1", "COM¹", "LPT³.zip", "CONIN$", "conout$.7z", "AUX . 7z"):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): modops.simple_name(bad)
        for bad in ("Data/CONIN$", "Data/CON .txt", "COM²/a.esp"):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): modops.archive_member(bad)
        for ok in ("Console.7z", "CONFIG", "COM10", "Connie"): ae(ok, modops.simple_name(ok))

class InvariantTests(FakeMO2, unittest.TestCase):
    def test_inv2_truncated_root_dll_is_repaired_atomically(self):
        dll = self.game / "d3dx9_42.dll"
        good = b"GOOD-DLL" * 64
        put(dll, good[:10])  # left by a killed copy
        def fake_extract(archive, out, seven_zip=None): put(out / "d3dx9_42.dll", good)
        with mock.patch.dict(os.environ, {"MODOPS_ENGINE_PART2_ARCHIVE": str(self.base / "ef.7z")}), po(modops, "check_hash"), \
             po(modops, "extract", se=fake_extract), po(modops.shutil, "copy2", se=AssertionError("non-atomic copy")):
            at(modops.ensure_engine_part2(self.ctx))
            ae(good, rbytes(dll))
            self.assertFalse(modops.ensure_engine_part2(self.ctx))  # intact copy is left alone

    def test_inv4_resolve_nexus_never_downloads(self):
        import modops_net
        row = self.entry("Manual", kind="nexus", modid=200, fileid=300, archive="manual.7z")
        with po(modops_net, "fetch_to_file", se=AssertionError("automatic Nexus download")), \
             po(modops, "nexus_hash_batch", {}), self.assertRaisesRegex(modops.ModopsError, "manually clicked"):
            modops.resolve_nexus(self.ctx, [row], wait_seconds=0)

MCMU_INI = "; MCM Unlocked - Mod Settings\r\n\r\n[General]\r\n# Levels of verbosity:\r\niVerboseMode = 1\r\n\r\n# If enabled, the mod will overwrite invalid script files.\r\nbOverwriteInvalidScripts = 1\r\n\r\n[Input]\r\niResetKey = 19\r\n\r\n[Language]\r\nRenameMenu_English = Rename: %s\r\nRenameMenu_Chinese = 重命名：%s\r\n"

class McmUnlockedScriptOverwriteTests(FakeMO2, unittest.TestCase):
    def test_tune_disables_overwrite_keeps_comments_and_is_idempotent(self):
        from pathlib import Path
        from modops_stability import tune
        self.ctx.profile_dir.mkdir()
        files = {"Engine/SKSE/Plugins/EngineFixes.toml": "[Patches]\n", "Display/SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\n",
                 "MCMU/SKSE/Plugins/MCM-Unlocked.dll": "x", "MCMU/SKSE/Plugins/MCM-Unlocked.ini": MCMU_INI}
        for rel, text in files.items():
            (p := self.mp(rel)).parent.mkdir(parents=True, exist_ok=True)
            put(p, text.encode("utf-8"))
        modops.write_text(self.pf("modlist.txt"), "+MCMU\n+Engine\n+Display\n")
        hw = {"width": 1920, "height": 1080, "refresh_hz": 60, "vrr": None, "gpu": "AMD", "vram_mib": 8192, "cpu_cores": 8, "ram_bytes": 32 * 2**30}
        ini = self.mp('MCMU/SKSE/Plugins/MCM-Unlocked.ini')
        tune(self.ctx, hardware=hw)
        first = rbytes(ini)
        at(first.startswith(MCMU_INI.replace("bOverwriteInvalidScripts = 1", "bOverwriteInvalidScripts = 0").replace("Rename: %s",
            "重新命名：%s").encode("utf-8")), first)  # GAP-2 adds the other *_English keys
        res = tune(self.ctx, hardware=hw)
        ae(first, rbytes(ini))
        at(
            not (any(f["changed"] for f in res["files"] if f["path"] == str(ini)))
            and not (Path(self.mo2, "overwrite", "SKSE", "Plugins", "MCM-Unlocked.ini").exists())
        )

    def test_ce_l8_requires_winning_ini_with_overwrite_off(self):
        import modops_vfs_engine as vfs
        gen = lambda v: MCMU_INI.replace("bOverwriteInvalidScripts = 1", "bOverwriteInvalidScripts = " + v)
        cases = {"dll only": ([(True, None)], ["CE-L8"]), "no general": ([(True, "[Input]\r\niResetKey = 19\r\n")], ["CE-L8"]),
                 "no key": ([(True, MCMU_INI.replace("bOverwriteInvalidScripts = 1\r\n", ""))], ["CE-L8"]),
                 "lower 1 comment": ([(True, gen("1 ; default").replace("[General]", "[general]"))], ["CE-L8"]),
                 "true": ([(True, gen("true"))], ["CE-L8"]), "yes": ([(True, gen("yes"))], ["CE-L8"]), "on": ([(True, gen("on"))], ["CE-L8"]),
                 "bom 1": ([(True, "\ufeff" + MCMU_INI)], ["CE-L8"]), "0": ([(True, gen("0"))], []), "false": ([(True, gen("false"))], []),
                 "0 comment": ([(True, gen("0 ; tuned"))], []), "lower 0": ([(True, gen("0").replace("[General]", "[general]"))], []),
                 "ini without dll": ([(False, MCMU_INI)], []), "override": ([(True, MCMU_INI), (False, gen("0"))], [])}
        for name, (mods, want) in cases.items():
            with self.subTest(name):
                names = []
                for i, (dll, ini) in enumerate(mods):
                    names.append(f"{name} {i}")
                    root = self.mp(names[-1]) / 'SKSE/Plugins'
                    md(root)
                    if dll: put(root / "MCM-Unlocked.dll", b"x")
                    if ini is not None: put(root / "MCM-Unlocked.ini", ini.encode("utf-8"))
                ae(want, [r["id"] for r in vfs.audit_live_counterexamples(self.mo2 / "mods", names)])

    def test_ce_l8_closed_loop_tune_writes_overwrite_ini(self):
        import modops_vfs_engine as vfs
        from modops_stability import tune
        self.ctx.profile_dir.mkdir()
        files = {"Engine/SKSE/Plugins/EngineFixes.toml": "[Patches]\n", "Display/SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\n", "MCMU/SKSE/Plugins/MCM-Unlocked.dll": "x"}
        for rel, text in files.items():
            (p := self.mp(rel)).parent.mkdir(parents=True, exist_ok=True)
            put(p, text.encode("utf-8"))
        modops.write_text(self.pf("modlist.txt"), "+MCMU\n+Engine\n+Display\n")
        ae(["CE-L8"], [r["id"] for r in vfs.live_counterexamples(self.ctx)])
        tune(self.ctx, hardware={"width": 1920, "height": 1080, "refresh_hz": 60, "vrr": None, "gpu": "AMD", "vram_mib": 8192, "cpu_cores": 8, "ram_bytes": 32 * 2**30})
        ini = self.mo2 / 'overwrite/SKSE/Plugins/MCM-Unlocked.ini'
        self.assertRegex(rtxt(ini), r"bOverwriteInvalidScripts\s*=\s*0")
        ae([], [r["id"] for r in vfs.live_counterexamples(self.ctx)])
