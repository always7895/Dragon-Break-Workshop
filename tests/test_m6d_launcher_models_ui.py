"""M6-D2: launcher AI models dialog (local engines, cloud APIs, CLI harnesses), offline checks."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
