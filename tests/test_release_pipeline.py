"""Offline contract checks for tagged, source-allowlisted Dragon Break releases.

No game, MO2, go.cmd, network, release creation or launcher UI is run here.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
RELEASE = REPO / ".github" / "workflows" / "release.yml"
CI = REPO / ".github" / "workflows" / "ci.yml"
BUILD = REPO / "tools" / "launcher" / "build.ps1"
PROGRAM = REPO / "tools" / "launcher" / "Program.cs"
UI = REPO / "tools" / "launcher" / "UI.cs"


class ReleasePipelineContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = RELEASE.read_text(encoding="utf-8")
        cls.ci = CI.read_text(encoding="utf-8")
        cls.build = BUILD.read_text(encoding="utf-8-sig")

    def test_triggers_runner_and_token(self):
        self.assertRegex(self.release, r"(?m)^  push:\s*$")
        self.assertRegex(self.release, r"(?m)^\s+tags: \['v\*'\]$")
        self.assertIn("workflow_dispatch:", self.release)
        self.assertIn("inputs.tag", self.release)
        self.assertIn("contents: write", self.release)
        self.assertIn("runs-on: [self-hosted, Windows, X64, skyrim-modops-dev]",
                      self.release)
        self.assertIn("Skyrim-ModOps-Dev-Windows", self.release)  # runner ID, not branding
        self.assertIn("secrets.GITHUB_TOKEN", self.release)
        self.assertIn("gh release create", self.release)
        self.assertIn("--verify-tag", self.release)

    def test_every_action_is_pinned_to_exact_ci_sha(self):
        uses = re.findall(r"(?m)^\s*uses:\s*(\S+)", self.release)
        self.assertTrue(uses, "Release must include at least pinned checkout")
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"^[\w.-]+/[\w.-]+@[0-9a-fA-F]{40}$")
        ci_checkout = re.search(
            r"(?m)^\s*uses:\s*actions/checkout@([0-9a-fA-F]{40})\s*$", self.ci)
        self.assertIsNotNone(ci_checkout)
        self.assertIn("actions/checkout@" + ci_checkout.group(1), uses)
        self.assertIn("persist-credentials: false", self.release)

    def test_tag_commit_build_and_version_gate(self):
        for text in ("git rev-parse --verify HEAD", "refs/tags/", "^{commit}",
                     "Checkout is not the tagged commit", "-CommitSha $env:RELEASE_SHA",
                     "DragonBreak.exe", "--version", "WaitForExit(15000)",
                     "ZipFile]::OpenRead", "Get-FileHash", "RELEASE_SHA256"):
            with self.subTest(contract=text):
                self.assertIn(text, self.release)
        self.assertIn("python -B -m unittest discover -s tests -p 'test_*.py'",
                      self.release)
        self.assertIn("PowerShell 5.1 parse and BOM", self.release)

    def test_allowlist_and_forbidden_artifacts(self):
        for allowed in ("go.cmd", "README.md", "tools", "config", "docs", "LICENSE",
                        "config/local-settings.example.json"):
            self.assertIn(allowed, self.release)
        for forbidden in ("config/local-settings.json", "__pycache__", "archives?",
                          ".pi", "tests", "esp|esm|esl|bsa|ba2", "Bethesda"):
            with self.subTest(forbidden=forbidden):
                self.assertIn(forbidden.lower(), self.release.lower())
        self.assertIn("Forbidden release content:", self.release)
        self.assertIn("Not on release allowlist:", self.release)
        self.assertIn("Duplicate archive entry:", self.release)
        self.assertIn("Symlink in release source:", self.release)

    def test_package_and_verify_against_tracked_tag_tree(self):
        package = self.release.split(
            "- name: Package allowlisted source files", 1)[1].split(
            "- name: Verify archive contents and embedded tag SHA", 1)[0]
        verify = self.release.split(
            "- name: Verify archive contents and embedded tag SHA", 1)[1].split(
            "- name: Publish GitHub Release", 1)[0]
        # Both checks independently use the immutable tagged commit, not the
        # checkout after its test suite has potentially written artifacts.
        for step in (package, verify):
            self.assertIn("git -C $repo archive --format=zip", step)
            self.assertIn("$env:RELEASE_SHA", step)
        self.assertIn("$sourceArchive.Entries", package)
        self.assertIn("$entry.Open()", package)
        self.assertIn("$sourceStream.CopyTo($destStream)", package)
        self.assertNotIn("Get-ChildItem -LiteralPath $source", package)
        self.assertNotIn("$file.FullName", package)
        self.assertIn("$tracked.Add($sourceEntry.FullName)", verify)
        self.assertIn("$tracked.Contains($name)", verify)
        self.assertIn("$name -cne 'DragonBreak.exe'", verify)
        self.assertIn("Untracked release content:", verify)

    def test_build_parameter_generated_constant_and_headless_version(self):
        self.assertTrue(BUILD.read_bytes().startswith(b"\xef\xbb\xbf"))
        param = re.search(r"(?ms)^param\((.*?)^\)", self.build)
        self.assertIsNotNone(param)
        self.assertRegex(param.group(1), r"\[string\]\$CommitSha")
        self.assertIn("DRAGONBREAK_COMMIT_SHA", self.build)
        self.assertIn("git -C $repo rev-parse HEAD", self.build)
        self.assertIn("BuildCommit.g.cs", self.build)
        self.assertIn("AssemblyInformationalVersion", self.build)
        self.assertIn("$inputs + @($buildCommit)", self.build)
        program = PROGRAM.read_text(encoding="utf-8")
        self.assertIn('args[0] == "--version"', program)
        self.assertIn("Console.WriteLine(BuildInfo.CommitSha)", program)
        self.assertLess(program.index('args[0] == "--version"'),
                        program.index('args[0] == "--service"'))
        self.assertIn('args[0] == "--service-detached"', program)
        self.assertIn("BuildInfo.DisplayName", UI.read_text(encoding="utf-8"))
        self.assertIn('if not exist "%~dp0.git"', (REPO / "go.cmd").read_text())

    @unittest.skipUnless(
        shutil.which("powershell.exe") and pathlib.Path(
            r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe").is_file(),
        "PowerShell 5.1 or C# 5 compiler unavailable")
    def test_no_git_path_embeds_unknown_version_and_warns(self):
        limited = dict(os.environ)
        limited.pop("DRAGONBREAK_COMMIT_SHA", None)
        limited["PATH"] = (
            str(pathlib.Path(sys.executable).parent)
            + ";C:/Windows/system32;C:/Windows;"
            + "C:/Windows/System32/WindowsPowerShell/v1.0"
        )
        with tempfile.TemporaryDirectory(prefix="dragonbreak-no-git-") as folder:
            exe = pathlib.Path(folder) / "DragonBreak.exe"
            command = ["powershell.exe", "-NoProfile", "-NonInteractive",
                       "-ExecutionPolicy", "Bypass", "-File", str(BUILD),
                       "-OutputFile", str(exe), "-NoManifest"]
            built = subprocess.run(command, cwd=REPO, env=limited,
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            self.assertTrue(exe.is_file())
            self.assertIn("WARNING", built.stdout + built.stderr)
            self.assertIn("commit SHA unknown", built.stdout + built.stderr)
            version = subprocess.run([str(exe), "--version"], cwd=REPO,
                                     env=limited, capture_output=True,
                                     text=True, timeout=30)
            self.assertEqual(0, version.returncode, version.stdout + version.stderr)
            self.assertEqual("unknown", version.stdout.strip())
            # Explicit parameter still overrides any environment SHA and is strict.
            bad = subprocess.run(command + ["-CommitSha", "unknown"],
                                 cwd=REPO, env=limited, capture_output=True,
                                 text=True, timeout=30)
            self.assertNotEqual(0, bad.returncode)
            self.assertIn("CommitSha must be a 40-hex commit SHA",
                          bad.stdout + bad.stderr)
            invalid_env = dict(limited, DRAGONBREAK_COMMIT_SHA="unknown")
            bad_env = subprocess.run(command, cwd=REPO, env=invalid_env,
                                     capture_output=True, text=True, timeout=30)
            self.assertNotEqual(0, bad_env.returncode)
            self.assertIn("CommitSha must be a 40-hex commit SHA",
                          bad_env.stdout + bad_env.stderr)
            explicit = "a" * 40
            valid = subprocess.run(command + ["-CommitSha", explicit],
                                   cwd=REPO, env=invalid_env, capture_output=True,
                                   text=True, timeout=120)
            self.assertEqual(0, valid.returncode, valid.stdout + valid.stderr)
            version = subprocess.run([str(exe), "--version"], cwd=REPO,
                                     env=limited, capture_output=True,
                                     text=True, timeout=30)
            self.assertEqual(0, version.returncode)
            self.assertEqual(explicit, version.stdout.strip())

    @unittest.skipUnless(shutil.which("powershell.exe"), "PowerShell 5.1 unavailable")
    def test_build_ps1_parses_in_powershell(self):
        file = str(BUILD).replace("'", "''")
        script = (
            "$err=$null; [void][Management.Automation.Language.Parser]::ParseFile("
            + "'" + file + "'" + ",[ref]$null,[ref]$err); "
            "if($err){ $err | Out-String | Write-Output; exit 1 }"
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=20)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
