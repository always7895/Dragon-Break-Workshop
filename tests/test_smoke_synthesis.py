"""TEMP-only locked-runner tests. Only the authored Python fake is executed."""
import json, os, shlex, struct, subprocess, sys, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_synthesis as synthesis

FAKE = r'''import hashlib, json, os, pathlib, struct, sys, time
args = sys.argv[1:]
option = lambda n: pathlib.Path(args[args.index(n) + 1])
output, profile = option('--OutputDirectory'), json.loads(option('--PipelineSettingsPath').read_text(encoding='utf-8'))['Profiles'][0]
settings_path = option('--ExtraDataFolder') / profile['Nickname'] / 'Merge' / 'settings.json'
settings = json.loads(settings_path.read_text(encoding='utf-8'))
mode = settings.get('mode', 'ok')
if profile['UpdateLoadOrderAfterRun'] or profile['IgnoreMissingMods']: raise RuntimeError('unsafe profile')
if mode == 'timeout':
    if settings.get('child_pid_file'): pathlib.Path(settings['child_pid_file']).write_text(str(os.getpid()), encoding='ascii')
    time.sleep(10)
if mode == 'missing': sys.exit(0)
order = option('--LoadOrderFilePath').read_text(encoding='utf-8')
if '*Synthesis.esp' in order: raise RuntimeError('previous output fed back into patcher')
state = option('--PersistencePath') / 'FormIDs.txt'
if settings.get('expect_state') and not state.is_file(): raise RuntimeError('lost persisted FormIDs')
state.write_text('Synthesis.esp:000800\n', encoding='utf-8')
sub = lambda t, b: t + struct.pack('<H', len(b)) + b
plugin = lambda a, m='Skyrim.esm': (b := sub(b'HEDR', struct.pack('<fII', 1.71, 0, 0x801)) + sub(b'CNAM', a.encode() + b'\0') + sub(b'MAST', m.encode() + b'\0') + sub(b'DATA', bytes(8)), struct.pack('<4sIIIIHH', b'TES4', len(b), 0, 0, 0, 44, 0) + b)[1]
source = option('--DataFolderPath') / 'Skyrim.esm'
author = hashlib.sha256(source.read_bytes() + order.encode()).hexdigest()
res = plugin(author, 'Missing.esm' if mode == 'bad-master' else 'Skyrim.esm')
if mode == 'light': res = res[:8] + struct.pack('<I', 0x200) + res[12:]
(output / 'Synthesis.esp').write_bytes(res)
if mode == 'extra': (output / 'Surprise.esp').write_bytes(plugin(author))
if mode == 'malformed': (output / 'Synthesis.esp').write_bytes(b'TES4' + bytes(20))
if mode == 'mutate-input': source.write_bytes(plugin('changed externally', ''))
if mode == 'mutate-settings': settings_path.write_text('{}', encoding='utf-8')
print('authored fake diagnostic', file=sys.stderr)
if mode == 'mutate-archive': (option('--DataFolderPath') / 'test.bsa').write_bytes(b'changed during execution')
if mode == 'mutate-archive-restored-mtime':
    arch = option('--DataFolderPath') / 'test.bsa'
    b4, data = arch.stat(), arch.read_bytes()
    arch.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    os.utime(arch, ns=(b4.st_atime_ns, b4.st_mtime_ns))
print('authored fake completed')
if mode == 'failure': sys.exit(7)'''
_REAL_POPEN = subprocess.Popen

def plugin(author="base", masters=()):
    sub = lambda t, b: t + struct.pack("<H", len(b)) + b
    body = sub(b"HEDR", struct.pack("<fII", 1.71, 0, 0x800)) + sub(b"CNAM", author.encode() + b"\0") + b"".join(sub(b"MAST", m.encode() + b"\0") + sub(b"DATA", bytes(8)) for m in masters)
    return struct.pack("<4sIIIIHH", b"TES4", len(body), 0, 0, 0, 44, 0) + body

class LockedSynthesisSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "# fake profile\n")
        self.source = self.game / "Data" / "Skyrim.esm"
        self.source.write_bytes(plugin())
        self.catalog([])
        self.output, self.cli, self.patcher = self.mo2 / "mods" / "Synthesis Output", self.bundle("cli", cli=True), self.bundle("patcher")
        self.settings_root = self.base / "Pinned Settings"
        self.settings_root.mkdir()
        self.settings = self.settings_root / "settings.json"
        modops.write_json(self.settings, {"mode": "ok"})
        self.pipeline = self.base / "Pinned Pipeline.json"
        self.document = {"Version": 2, "Profiles": [{"Nickname": "Smoke", "ID": "smoke-id", "TargetRelease": "SkyrimSE", "UpdateLoadOrderAfterRun": False, "SplitIfMaxMastersExceeded": False,
            "IgnoreMissingMods": False, "FormIdPersistence": "Text", "MutagenVersioning": "Manual", "MutagenManualVersion": "0.54.4", "SynthesisVersioning": "Manual",
            "SynthesisManualVersion": "0.36.6", "LockToCurrentVersioning": True, "TargetLanguage": "English", "UseUtf8ForEmbeddedStrings": True, "MasterStyle": "Full",
            "Groups": [{"On": True, "Name": "Synthesis", "Patchers": [{"$type": synthesis.CLI_TYPE, "On": True, "Nickname": "Merge", "PathToExecutable": str(Path(self.patcher["root"]) / "fake.exe")}]}]}]}
        modops.write_json(self.pipeline, self.document)
        self.config = {"enabled": True, "pipeline": str(self.pipeline), "pipeline_sha256": modops.sha256(self.pipeline), "profile_identifier": "Smoke", "output_mod": "Synthesis Output",
                       "outputs": ["Synthesis.esp"], "max_masters": 200, "cli": self.cli, "patchers": {"Merge": {"bundle": self.patcher, "settings_root": str(self.settings_root), "settings_files": synthesis._tree(self.settings_root)}}}
        for p in (mock.patch.object(synthesis, "_idle"), mock.patch.object(synthesis.subprocess, "Popen", side_effect=self.fake_mo2)): p.start(), self.addCleanup(p.stop)
        self.real_popen, self.runs, self.drop_marker = _REAL_POPEN, 0, False
    def bundle(self, name, *, cli=False):
        root, manifest = self.base / name, self.base / f"{name}-manifest.json"
        root.mkdir()
        (root / "fake.exe").write_text(FAKE, encoding="utf-8", newline="\n")
        modops.write_json(manifest, {"schema": "modops.synthesis-bundle.v1", "repo": "Mutagen-Modding/Synthesis" if cli else "fixture/Patcher", "commit": synthesis.SOURCE_COMMIT if cli else "b" * 40,
                                     "sdk": "10.0.403", "self_contained": True, "entrypoint": "fake.exe", "dependency_locks": {"packages.lock.json": "a" * 64}, "files": synthesis._tree(root)})
        return {"root": str(root), "manifest": str(manifest), "sha256": modops.sha256(manifest)}
    def fake_mo2(self, command, **kwargs):
        if Path(command[0]).name.casefold() != "modorganizer.exe": return self.real_popen(command, **kwargs)
        args = [s[1:-1] if s.startswith('"') and s.endswith('"') else s for s in shlex.split(command[5], posix=False)]
        self.runs += 1
        if self.drop_marker: return self.real_popen([sys.executable, "-c", "pass"], **kwargs)
        return self.real_popen([sys.executable, "-B", *args[:3], sys.executable, "-B", args[3], *args[4:]], **kwargs)
    def repin_pipeline(self):
        modops.write_json(self.pipeline, self.document)
        self.config["pipeline_sha256"] = modops.sha256(self.pipeline)
    def mode(self, value, **extra):
        modops.write_json(self.settings, {"mode": value, **extra})
        self.config["patchers"]["Merge"]["settings_files"] = synthesis._tree(self.settings_root)
    run_patch = lambda self: synthesis.run_synthesis(self.ctx, self.config)
    output_bytes = lambda self: (self.output / "Synthesis.esp").read_bytes()
    def test_controller_disabled_receipt_and_invalidation(self):
        self.assertEqual(({"status": "NOT_CONFIGURED"}, False, 0), (synthesis.run_synthesis(self.ctx, {"enabled": False}), self.output.exists(), self.runs))
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli):
            entries, first = modops.apply_synthesis(self.ctx, [], self.config)
            self.assertTrue(first["status"] == "GENERATED" and "+Synthesis Output" in (self.ctx.profile_dir / "modlist.txt").read_text() and "*Synthesis.esp" in (self.ctx.profile_dir / "plugins.txt").read_text())
            entries, second = modops.apply_synthesis(self.ctx, entries, self.config)
        self.assertEqual(("CURRENT", 1), (second["status"], self.runs))
        self.setUp()
        before = (self.ctx.profile_dir / "plugins.txt").read_bytes()
        self.assertEqual(("GENERATED", before), (self.run_patch()["status"], (self.ctx.profile_dir / "plugins.txt").read_bytes()))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Synthesis.esp\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Synthesis Output\n# fake profile\n")
        self.assertEqual(("CURRENT", 1, "Synthesis.esp:000800\n"), (self.run_patch()["status"], self.runs, (self.output / synthesis.PERSISTENCE / "FormIDs.txt").read_text()))
        b_out = self.output_bytes()
        self.source.write_bytes(plugin("new input"))
        self.mode("ok", expect_state=True)
        self.assertTrue(self.run_patch()["status"] == "GENERATED" and b_out != self.output_bytes() and self.runs == 2)
        self.setUp()
        for n in ("A.esp", "B.esp"): (self.game / "Data" / n).write_bytes(plugin(masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*A.esp\n*B.esp\n")
        self.run_patch()
        b_ord = self.output_bytes()
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*B.esp\n*A.esp\n")
        self.assertTrue(self.run_patch()["status"] == "GENERATED" and b_ord != self.output_bytes())
        self.setUp()
        folder = self.mo2 / "mods" / "Override"
        (folder / "Strings").mkdir(parents=True)
        (folder / "Skyrim.esm").write_bytes(plugin("override"))
        (folder / "Strings" / "Skyrim_Chinese.strings").write_bytes(b"CHT v1")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Override\n")
        self.run_patch()
        (folder / "Strings" / "Skyrim_Chinese.strings").write_bytes(b"CHT v2")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "-Override\n")
        self.assertEqual(("GENERATED", 3), (self.run_patch()["status"], self.runs))
    def test_archive_invalidation_caching_and_midrun_mutation(self):
        iface = self.game / "Data" / "Skyrim - Interface.bsa"
        iface.write_bytes(b"strings v1")
        self.run_patch()
        iface.write_bytes(b"strings v2")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.setUp()
        arch, real_hash, hashed = self.game / "Data" / "test.bsa", modops.sha256, []
        arch.write_bytes(b"archive one")
        with mock.patch.object(modops, "sha256", side_effect=lambda p: (hashed.append(p) if Path(p) == arch else None, real_hash(p))[1]):
            self.run_patch()
            self.assertEqual(("CURRENT", 1), (self.run_patch()["status"], len(hashed)))
            arch.write_bytes(b"archive two changed")
            self.assertEqual(("GENERATED", 2), (self.run_patch()["status"], len(hashed)))
        self.setUp()
        arch = self.game / "Data" / "test.bsa"
        arch.write_bytes(b"archive one")
        self.assertEqual("GENERATED", self.run_patch()["status"])
        b4 = arch.stat()
        arch.write_bytes(b"archive two")
        os.utime(arch, ns=(b4.st_atime_ns, b4.st_mtime_ns))
        after = arch.stat()
        self.assertEqual(((b4.st_size, b4.st_mtime_ns), "GENERATED", 2, "CURRENT", 2), ((after.st_size, after.st_mtime_ns), self.run_patch()["status"], self.runs, self.run_patch()["status"], self.runs))
        accepted = synthesis._tree(self.output)
        with mock.patch.object(synthesis, "_archive_identity", side_effect=OSError("metadata unavailable")), self.assertRaises(OSError): self.run_patch()
        self.assertEqual((accepted, 2), (synthesis._tree(self.output), self.runs))
        for m in ("mutate-archive", "mutate-archive-restored-mtime"):
            with self.subTest(mode=m):
                self.mode(m)
                with self.assertRaises(ValueError): self.run_patch()
                self.assertEqual(accepted, synthesis._tree(self.output))
    def test_policy_pinning_and_patcher_validation_rejections(self):
        profile = self.document["Profiles"][0]
        for key, bad in (("TargetLanguage", "Chinese"), ("UseUtf8ForEmbeddedStrings", False), ("MasterStyle", "Small"), ("MasterStyle", None), ("MasterStyleFallbackEnabled", True)):
            with self.subTest(key=key, value=bad):
                prev = profile.get(key)
                profile.pop(key, None) if bad is None else profile.__setitem__(key, bad)
                self.repin_pipeline()
                with self.assertRaises(ValueError): self.run_patch()
                profile.pop(key, None) if prev is None else profile.__setitem__(key, prev)
        patcher = profile["Groups"][0]["Patchers"][0]
        patcher["On"] = False
        for kind in ("GithubPatcherSettings", "SolutionPatcherSettings"):
            with self.subTest(kind=kind):
                patcher["$type"] = synthesis.CLI_TYPE.replace("CliPatcherSettings", kind)
                self.repin_pipeline()
                with self.assertRaises(ValueError): self.run_patch()
        self.setUp()
        self.document["Profiles"][0]["MutagenVersioning"] = "Latest"
        self.repin_pipeline()
        with self.assertRaises(ValueError): self.run_patch()
        self.pipeline.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError): self.run_patch()
        self.assertEqual(0, self.runs)
    def test_approved_changes_and_failure_modes_preserve_output(self):
        self.run_patch()
        accepted = synthesis._tree(self.output)
        for m in ("light", "missing", "extra", "bad-master", "malformed", "mutate-settings", "mutate-input", "failure"):
            with self.subTest(mode=m):
                self.mode(m)
                with self.assertRaises(ValueError): self.run_patch()
                self.assertEqual(accepted, synthesis._tree(self.output))
        log = max(self.ctx.backup.glob("snapshot-*/synthesis.log"), key=lambda p: (p.parent.name.rsplit("-", 1)[0], p.stat().st_mtime_ns, p.parent.name)).read_text()
        self.assertTrue("authored fake completed" in log and "authored fake diagnostic" in log)
        self.drop_marker = True
        with self.assertRaises(ValueError): self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))
        self.setUp()
        self.run_patch()
        self.document["Profiles"][0]["HeaderVersionOverride"] = 1.71
        self.repin_pipeline()
        self.assertEqual(("GENERATED", 2), (self.run_patch()["status"], self.runs))
        modops.write_json(self.settings, {"mode": "ok", "expect_state": True})
        with self.assertRaises(ValueError): self.run_patch()
        self.config["patchers"]["Merge"]["settings_files"] = synthesis._tree(self.settings_root)
        self.assertEqual(("GENERATED", 3), (self.run_patch()["status"], self.runs))
        (Path(self.cli["root"]) / "dependency.dll").write_bytes(b"new dependency")
        with self.assertRaises(ValueError): self.run_patch()
        manifest = Path(self.cli["manifest"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"] = synthesis._tree(Path(self.cli["root"]))
        modops.write_json(manifest, data)
        self.cli["sha256"] = modops.sha256(manifest)
        self.assertEqual("GENERATED", self.run_patch()["status"])
    def test_locks_masters_foreign_output_tampering_and_publication_rollback(self):
        work = self.mo2 / "modops"
        work.mkdir()
        lock = work / synthesis.LOCK_NAME
        modops.write_json(lock, {"pid": os.getpid(), "start": "different birth time", "timestamp": 1})
        self.assertEqual(("GENERATED", False), (self.run_patch()["status"], lock.exists()))
        self.source.write_bytes(plugin("new input"))
        live = {"pid": os.getpid(), "start": synthesis._process_start(os.getpid()), "timestamp": 1}
        modops.write_json(lock, live)
        with self.assertRaises(ValueError): self.run_patch()
        self.assertEqual(live, json.loads(lock.read_text()))
        lock.unlink()
        owner = synthesis._acquire_lock(work)
        repl = dict(owner, token="someone else")
        modops.write_json(lock, repl)
        synthesis._release_lock(work, owner)
        self.assertEqual(repl, json.loads(lock.read_text()))
        lock.unlink()
        (self.output / "Synthesis.esp").write_bytes(plugin("tampered"))
        with self.assertRaises(ValueError): self.run_patch()
        self.assertEqual(1, self.runs)
        self.setUp()
        (self.game / "Data" / "Dependent.esp").write_bytes(plugin(masters=["Absent.esm"]))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Dependent.esp\n")
        with self.assertRaises(ValueError): self.run_patch()
        self.setUp()
        (self.mo2 / "overwrite").mkdir()
        (self.mo2 / "overwrite" / "Synthesis.esp").write_bytes(plugin("foreign"))
        with self.assertRaises(ValueError): self.run_patch()
        self.assertEqual(0, self.runs)
        self.setUp()
        self.run_patch()
        accepted, rename = synthesis._tree(self.output), Path.rename
        self.source.write_bytes(plugin("new input"))
        with mock.patch.object(Path, "rename", lambda p, d: (_ for _ in ()).throw(OSError("publication denied")) if p.name == "output" and d == self.output else rename(p, d)), self.assertRaises(OSError): self.run_patch()
        self.assertEqual(accepted, synthesis._tree(self.output))
    def test_timeout_and_windows_access_denied_termination(self):
        self.run_patch()
        accepted, pid_file = synthesis._tree(self.output), self.base / "timeout-child.pid"
        self.mode("timeout", child_pid_file=str(pid_file))
        self.config["timeout_seconds"] = 1.0
        with self.assertRaises(subprocess.TimeoutExpired): self.run_patch()
        self.assertEqual((accepted, False, True), (synthesis._tree(self.output), (self.mo2 / "modops" / synthesis.LOCK_NAME).exists(), pid_file.is_file()))
        if os.name == "nt": self.assertIsNone(synthesis._process_start(int(pid_file.read_text(encoding="ascii"))))
        logs = list(self.ctx.backup.glob("snapshot-*/synthesis.log"))
        self.assertTrue(logs)
        for log in logs:
            probe = log.with_name(log.name + ".probe")
            log.rename(probe)
            probe.rename(log)
        if os.name == "nt":
            import ctypes
            (self.mo2 / "modops").mkdir(exist_ok=True)
            child_handle, last_error, error_reads, waits, kernel = 12345, {"code": 0}, [], [], mock.Mock()
            def wait_c(h, ms):
                self.assertEqual(child_handle, h)
                waits.append(ms)
                last_error["code"] = 87
                return 0x102 if ms == 0 else 0
            def term_c(h, code):
                self.assertEqual((child_handle, 1), (h, code))
                last_error["code"] = 5
                return 0
            kernel.WaitForSingleObject.side_effect, kernel.TerminateProcess.side_effect = wait_c, term_c
            parent = mock.Mock(pid=424242, poll=mock.Mock(return_value=None), wait=mock.Mock(side_effect=[subprocess.TimeoutExpired("offline fake", 0.2), 0]))
            with mock.patch.object(synthesis.subprocess, "Popen", return_value=parent), mock.patch.object(synthesis, "_windows_descendant_handles", return_value=(kernel, [child_handle])), mock.patch.object(synthesis, "terminate_tree") as taskkill, mock.patch.object(ctypes, "get_last_error", side_effect=lambda: (error_reads.append(last_error["code"]), last_error["code"])[1]), self.assertRaises(subprocess.TimeoutExpired):
                synthesis._execute(self.ctx, "offline-fake.exe", [], {}, 0.2, self.base / "synthesis.log")
            self.assertTrue(error_reads == [5] and len(waits) == 2 and waits[0] == 0 and waits[1] > 0 and parent.wait.call_count == 2 and list((self.mo2 / "modops").glob("synthesis-shim-*")) == [])
            kernel.TerminateProcess.assert_called_once_with(child_handle, 1)
            kernel.CloseHandle.assert_called_once_with(child_handle)
            taskkill.assert_called_once()
            parent.kill.assert_called_once()

if __name__ == "__main__":
    unittest.main()
