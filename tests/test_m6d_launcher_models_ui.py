"""M6-D2: launcher AI models dialog (local engines, cloud APIs, CLI harnesses), offline checks."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
LAUNCHER = ROOT / "tools" / "launcher"
MODELS_UI = LAUNCHER / "ModelsUI.cs"
BUILD = LAUNCHER / "build.ps1"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
CORE = ("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "AddMods.cs")
SECRET = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,})")


class ModelsDialogSource(unittest.TestCase):
    def setUp(self):
        self.raw = MODELS_UI.read_bytes()
        self.src = self.raw.decode("utf-8")

    def test_lf_and_csharp5_only(self):
        self.assertNotIn(b"\r", self.raw)
        self.assertIsNone(re.search(r'(?<=[\s(=,+:?])\$@?"|\?\.[A-Za-z_]|\bnameof\s*\(|\?\?=', self.src))
        self.assertIsNone(re.search(r"^\s*(?:(?:internal|private|public|protected|static|override|readonly)\s+)+"
                                    r"[\w<>\[\],. ]+\s+\w+\s*(?:\([^)]*\))?\s*=>", self.src, re.M))
        self.assertIsNone(re.search(r"\bis\s+\w+\s+\w+\s*[)&|]", self.src), "no pattern matching")

    def test_no_hardcoded_secrets(self):
        for path in (MODELS_UI, LAUNCHER / "UI.cs", LAUNCHER / "Program.cs"):
            self.assertIsNone(SECRET.search(path.read_text(encoding="utf-8")), path.name)

    def test_presets_and_secret_handling(self):
        for tok in ('"pi"', '"strata"', '"abyss"', '"ollama"', '"lm-studio"', '"llamacpp"', '"vllm"', '"tabbyapi"',
                    '"custom-local"', '"openai"', '"anthropic"', '"gemini"', '"openrouter"', '"deepseek"',
                    '"claude-cli"', '"agy"', '"omp"', '"opencode"', '"gemini-cli"', '"aider"',
                    "MODOPS_ALLOW_PAID_API", "UseSystemPasswordChar = true", "EnvironmentVariableTarget.User",
                    "EnvironmentVariableTarget.Process", '"^[A-Z][A-Z0-9_]{2,63}$"', 'cloudKey.Text = ""',
                    "ThreadPool.QueueUserWorkItem", "BeginInvoke", "UseShellExecute = false", "CreateNoWindow = true",
                    "RedirectStandardOutput = true", "RedirectStandardError = true", "tools/modops.py models",
                    '"--add-provider"', '"--add-harness"', '"--probe-url"', '"--set-executable"', '"--agy-canary"',
                    '"--remove"', '"--test"', '"--diagnose"', '"--argv-json"', '"--api-key-env"'):
            self.assertIn(tok, self.src)
        # The key value never reaches an argv builder or the JSON config.
        self.assertNotIn("--api-key\"", self.src)
        store = self.src[self.src.index("internal static void StoreSecret"):self.src.index("internal static string Exec")]
        self.assertNotIn("Exec(", store)

    def _body(self, start, end):
        return self.src[self.src.index(start):self.src.index(end)]

    def test_paid_gate_follows_checkbox(self):
        # R1 Carbon P0-2 / Neon P1-1: unticking "Allow paid API" must reach Python and the env gate.
        add = self._body("internal static List<string> BuildAddProviderArgs", "internal static List<string> BuildAddHarnessArgs")
        self.assertIn('allowPaid ? "--allow-paid" : "--no-allow-paid"', add)
        import argparse
        import modops_models
        self.assertIs(False, modops_models.add_cli_arguments(argparse.ArgumentParser()).parse_args(["--no-allow-paid"]).allow_paid)
        store = self._body("internal static void StoreSecret", "internal static string Exec")
        self.assertLess(store.index("EnvironmentVariableTarget.Process"), store.index("EnvironmentVariableTarget.User"))
        self.assertIn('Environment.SetEnvironmentVariable(PaidGate, allowPaid ? "1" : null, target)', store)
        save = self._body("private void SaveSecret", "private void SaveHarness")
        self.assertIn("ModelsUI.StoreSecret(env, secret, paid)", save)
        self.assertNotIn("cloudPaid.Checked = true", save)
        self.assertLess(save.index("if (!SetBusy(true)) return;"), save.index("ThreadPool.QueueUserWorkItem"))
        self.assertIn("SetBusy(false);", save)

    def test_reserved_env_names_refused(self):
        # R1 Carbon P1-1 / Neon P2-4: a key never overwrites PATH, TEMP, the paid gate, or uses a raw key as its name.
        names = self._body("ReservedEnv = {", "internal static readonly ModelPreset[] LocalPresets")
        for tok in ("PATH", "PATHEXT", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "SYSTEMROOT", "WINDIR",
                    "COMSPEC", "PYTHONPATH", "PYTHONHOME", "HOME", "HOMEDRIVE", "HOMEPATH", "OS", "USERNAME",
                    "PROCESSOR_ARCHITECTURE"):
            self.assertIn(f'"{tok}"', names)
        self.assertIn("PaidGate };", names)
        for prefix in ("SK_", "AIZA", "GSK_", "XAI_", "HF_", "GHP_"):
            self.assertIn(f'"{prefix}"', names)
        check = self._body("internal static bool IsEnvName", "internal static bool IsBuiltIn")
        self.assertIn("ToUpperInvariant()", check)
        self.assertIn("Array.IndexOf(ReservedEnv, upper) >= 0", check)
        # The self-test exercises every reserved name and prefix against IsEnvName and StoreSecret.
        self.assertIn('Throws(delegate { StoreSecret(name, "x", false); }, "StoreSecret refuses " + name);', self.src)

    def test_profile_dir_reaches_list_test_and_canary(self):
        # R1 Carbon P1-3: the dialog reads and records AGY canary state in the MO2 profile that go uses.
        self.assertIn("profileDir = ModelsUI.ProfileDir(settings);", self.src)
        self.assertIn('Path.Combine(s.Mo2Root, "profiles", s.Profile)', self.src)
        for tok in ("Run(ModelsUI.BuildListArgs(profileDir)", 'ModelsUI.WithProfile(new List<string> { "--diagnose", "--json" }, profileDir)',
                    "Run(ModelsUI.BuildTestArgs(name, null, profileDir)", "Run(ModelsUI.BuildCanaryArgs(profileDir)"):
            self.assertIn(tok, self.src)
        self.assertNotIn('new List<string> { "--agy-canary" }, 300000', self.src)
        self.assertIn('string.Join(" ", BuildCanaryArgs("P")) == "--agy-canary --profile-dir P"', self.src)
        import modops
        with mock.patch("modops_models.agy_isolation_canary", return_value={"status": "PASS"}) as canary:
            self.assertEqual(0, modops.main(["models", "--agy-canary", "--profile-dir", "D:/MO2/profiles/Main"]))
        self.assertEqual(Path("D:/MO2/profiles/Main"), canary.call_args.args[0])

    def test_vision_defaults_match_python(self):
        # R1 Carbon P2-3 / Neon P2-7: C# preset vision defaults equal modops_models.py.
        import modops_models
        engines = dict(re.findall(r'Engine\("([\w-]+)",[^;]*?, (true|false)\)', self.src))
        self.assertEqual("true", engines["strata"])
        for pid, flag in engines.items():
            self.assertEqual(modops_models.PROVIDER_PRESETS[pid]["supports_vision"], flag == "true", pid)
        self.assertTrue(modops_models.HARNESS_PRESETS["pi"]["supports_vision"])
        self.assertIn('id == "pi", exe, argv, hint', self.src)
        apply = self._body("private void ApplyHarness", "private void SetBanner")
        self.assertIn("harnessVision.Checked = p.Vision;", apply)
        self.assertIn('harnessArgs.ReadOnly = builtIn || p.Id == "pi"', apply)

    def test_single_line_test_and_scan_banners(self):
        # R1 Neon P3-9: test results and an empty scan show one clean line, not raw JSON.
        test = self._body("private void TestSelected", "private void RemoveSelected")
        self.assertIn("ModelsUI.TestLine(output)", test)
        self.assertIn('"provider:strata: OK (0.31s)"', self.src)
        self.assertIn('"provider:strata: UNAVAILABLE (LOCAL_PORT_CLOSED)"', self.src)
        self.assertIn('{"noModels",new[]{"未偵測到本機模型","No local models found"}}', self.src)
        scan = self._body("private void ScanModels", "private void SaveLocal")
        self.assertIn('models.Count == 0 && code == 0 && found is object[]) { SetBanner(W("noModels"), Look.Muted); return; }', scan)

    def test_launcher_wiring(self):
        ui = (LAUNCHER / "UI.cs").read_text(encoding="utf-8")
        program = (LAUNCHER / "Program.cs").read_text(encoding="utf-8")
        self.assertIn('{"models",new[]{"AI 模型與 Harness","AI Models & Harnesses"}}', ui)
        self.assertIn("new ModelsDialog(settings, root, lang)", ui)
        self.assertIn("ModelsUI.SelfTest();", program)
        src = [(LAUNCHER / n).read_text(encoding="utf-8") for n in CORE]
        self.assertLess(sum(len(t.splitlines()) for t in src), 2000)


class ModelsDialogBuild(unittest.TestCase):
    def test_build_script_format(self):
        raw = BUILD.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8-sig")
        self.assertNotIn("Invoke-Expression", text)
        self.assertIn('"ModelsUI.cs"', text)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell 5.1 required")
    def test_build_script_parses_in_ps51(self):
        script = ("$e = $null; $t = $null; [void][Management.Automation.Language.Parser]::ParseFile($env:DBW_PS1, "
                  "[ref]$t, [ref]$e); $PSVersionTable.PSVersion.Major; $e.Count")
        res = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, text=True,
                             timeout=60, env=dict(os.environ, DBW_PS1=str(BUILD)))
        self.assertEqual(["5", "0"], res.stdout.split(), res.stdout + res.stderr)

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_offline_build_and_self_test(self):
        bin_before, exe_before = (LAUNCHER / "bin").exists(), (ROOT / "DragonBreak.exe").exists()
        with tempfile.TemporaryDirectory(prefix="dbw-m6d-launcher-") as temp:
            exe = Path(temp) / "DragonBreak.exe"
            built = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(BUILD),
                                    "-OutputFile", str(exe), "-NoManifest"],
                                   cwd=str(ROOT), capture_output=True, text=True, timeout=180)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            res = subprocess.run([str(exe), "--self-test"], cwd=temp, capture_output=True, text=True, timeout=60)
            self.assertEqual(0, res.returncode, res.stdout + res.stderr)
            self.assertIn("SELF-TEST PASS", res.stdout)
        self.assertEqual(exe_before, (ROOT / "DragonBreak.exe").exists())
        self.assertEqual(bin_before, (LAUNCHER / "bin").exists())


if __name__ == "__main__":
    unittest.main()
