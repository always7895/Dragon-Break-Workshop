"""Offline contract checks for tagged, source-allowlisted Dragon Break releases.

No game, MO2, go.cmd, network, release creation or launcher UI is run here.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile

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
        # Parse the named YAML steps' literal run blocks using their indentation;
        # no YAML dependency and no workflow commands are executed.
        cls.steps = {}
        for block in re.split(r"(?m)^      - name: ", cls.release)[1:]:
            name, body = block.split("\n", 1)
            run = re.search(r"(?m)^        run: \|\n((?:          [^\n]*(?:\n|$)|\n)+)", body)
            if run:
                cls.steps[name] = textwrap.dedent(run.group(1))

    def source_policy(self, step_name, variable):
        step = self.steps[step_name]
        allow = re.search(rf"\${variable} -cnotmatch '([^']+)'", step)
        self.assertIsNotNone(allow)
        # Read the actual PowerShell deny regexes and exact-path exceptions,
        # rather than maintaining a second copy of the packaging policy.
        denies = []
        for match in re.finditer(
                rf"\${variable} -match '([^']+)'"
                rf"((?: -and \${variable} -cne '[^']+')*)",
                step[allow.end():]):
            exceptions = tuple(re.findall(
                rf"\${variable} -cne '([^']+)'", match.group(2)))
            denies.append((match.group(1), exceptions))
        self.assertGreaterEqual(len(denies), 6)
        return allow.group(1), denies

    @staticmethod
    def included_by_policy(path, allow, denies):
        return bool(re.search(allow, path)) and not any(
            re.search(pattern, path, re.I) and path not in exceptions
            for pattern, exceptions in denies)

    def test_package_and_verify_path_policies_include_sources_and_exclude_live_artifacts(self):
        package = self.source_policy("Package allowlisted source files", "relative")
        verify = self.source_policy("Verify archive contents and embedded tag SHA", "name")
        self.assertEqual(package[1], verify[1])
        allowed = (
            "go.cmd", "README.md", "LICENSE", "LICENSE.txt", "LICENSE-MIT",
            "tools/modops.py", "tools/launcher/Program.cs", "tools/launcher/build.ps1",
            "tools/qa_coc/ModOpsQACoc.cpp", "tools/qa_coc/PCH.h",
            "tools/qa_coc/CMakeLists.txt", "tools/qa_coc/vcpkg.json",
            "tools/qa_coc/build.ps1", "tools/qa_coc/README.md", "tools/qa_coc/LICENSE",
            "tools/qa_coc/dist/ModOpsQACoc.dll",
            "tools/first_run/dist/ModOpsFirstRun.dll", "tools/MO2-API-BRIDGE-LICENSE.txt",
            "config/modlist-catalog.json", "config/local-settings.example.json",
            "docs/LOCALIZATION.md")
        forbidden = (
            ".pi/HANDOFF.md", "tests/test_release_pipeline.py", "DragonBreak.exe",
            "config/local-settings.json", "config/local-settings.json.bak",
            "tools/local-settings.json", "tools/launcher/bin/DragonBreak.exe",
            "tools/qa_coc/build/CMakeCache.txt", "tools/qa_coc/out/generated.cpp",
            "tools/qa_coc/dist/other.dll", "tools/qa_coc/dist/ModOpsQACoc.pdb",
            "tools/first_run/dist/other.dll", "tools/first_run/dist/ModOpsFirstRun.pdb",
            "tools/first_run/dist/README.md", "tools/first_run/dist/modopsfirstrun.dll",
            "tools/qa_coc/dist/README.md", "tools/unexpected.dll", "tools/build.pdb",
            "tools/__pycache__/modops.pyc", "tools/tests/fixture.py",
            "tools/.pi/task.md", "tools/artifacts/results.json",
            "config/saves/owner.ess", "docs/saves/owner.skse", "tools/save.ess",
            "tools/save.skse", "tools/logs/run.json", "tools/crash.log",
            "tools/save-backups.zip", "tools/backups/manifest.json",
            "docs/modops-worldqa/run/modops-world.json", "tools/crash.dmp",
            "tools/archives/mod.7z", "config/downloads/mod.rar",
            "docs/Data/Dialogue.txt", "docs/Skyrim_English.txt",
            "docs/Bethesda.txt", "config/Skyrim_English.strings",
            "tools/Translations/Skyrim.dlstrings", "docs/book.ilstrings",
            "tools/mods/Generated CHT/ModOps - CHT Fill.esp",
            "config/generated.esl", "tools/patch.esm", "tools/game.bsa",
            "tools/game.ba2", "docs/script.pex", "docs/script.psc")
        for policy_name, policy in (("package", package), ("verify", verify)):
            for path in allowed:
                with self.subTest(policy=policy_name, allowed=path):
                    self.assertTrue(self.included_by_policy(path, *policy))
            for path in forbidden:
                if policy_name == "verify" and path == "DragonBreak.exe":
                    continue  # Built launcher is the verifier's explicit exception.
                with self.subTest(policy=policy_name, forbidden=path):
                    self.assertFalse(self.included_by_policy(path, *policy))
        verify_script = self.steps["Verify archive contents and embedded tag SHA"]
        self.assertIn("$name -cne 'DragonBreak.exe' -and (", verify_script)
        for path in allowed:
            if path.startswith(("tools/qa_coc/", "tools/first_run/")) or path == "tools/MO2-API-BRIDGE-LICENSE.txt":
                self.assertIn("'" + path + "'", verify_script)

    def test_first_run_dll_is_shippable_and_required_in_constructed_zip(self):
        """Exercise both release rules and read back an actual offline ZIP.

        A future tagged release must also track these exact worktree bytes;
        this test does not publish, tag, launch or write to the Git index.
        """
        native = "tools/first_run/dist/ModOpsFirstRun.dll"
        package = self.source_policy("Package allowlisted source files", "relative")
        verify = self.source_policy("Verify archive contents and embedded tag SHA", "name")
        for name, policy in (("package", package), ("verify", verify)):
            with self.subTest(policy=name):
                self.assertTrue(self.included_by_policy(native, *policy))
                for denied in ("tools/first_run/dist/another.dll",
                               "tools/first_run/dist/ModOpsFirstRun.pdb",
                               "tools/first_run/dist/README.md",
                               "tools/first_run/dist/modopsfirstrun.dll"):
                    self.assertFalse(self.included_by_policy(denied, *policy))

        verify_script = self.steps["Verify archive contents and embedded tag SHA"]
        manifest = re.search(
            r"foreach \(\$required in @\((.*?)\)\) \{", verify_script, re.S)
        self.assertIsNotNone(manifest, "Missing archive required-content gate")
        required = re.findall(r"'([^']+)'", manifest.group(1))
        self.assertEqual(len(required), len(set(required)))
        self.assertIn(native, required)
        self.assertIn("tools/qa_coc/dist/ModOpsQACoc.dll", required)

        pinned = json.loads(
            (REPO / "config/first-run-policy.json").read_text(encoding="utf-8")
        )["dll_sha256"]
        binary = (REPO / native).read_bytes()
        self.assertEqual(hashlib.sha256(binary).hexdigest(), pinned)

        # Build a real pre-integration ZIP from present worktree source bytes,
        # preserving the same two allowlist filters and required-content gate.
        extras = ("config/first-run-policy.json",
                  "tools/modops_first_run.py",
                  "tools/first_run/ModOpsFirstRun.cpp")
        with tempfile.TemporaryDirectory(prefix="dragonbreak-first-run-zip-") as folder:
            archive = pathlib.Path(folder) / "offline-release-acceptance.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
                output.writestr("DragonBreak.exe", b"offline archive fixture only")
                for path in dict.fromkeys(required + list(extras)):
                    if path == "DragonBreak.exe":
                        continue
                    self.assertTrue(self.included_by_policy(path, *package), path)
                    self.assertTrue(self.included_by_policy(path, *verify), path)
                    source = REPO / path
                    self.assertTrue(source.is_file(), f"Required input missing: {path}")
                    output.write(source, arcname=path)
            with zipfile.ZipFile(archive, "r") as packed:
                names = packed.namelist()
                self.assertEqual(len(names), len(set(names)))
                self.assertEqual([], [path for path in required if path not in names])
                self.assertEqual(packed.read(native), binary)
                self.assertEqual(hashlib.sha256(packed.read(native)).hexdigest(), pinned)
                self.assertFalse(any(
                    path.endswith((".pdb", ".lib")) for path in names))

    @unittest.skipUnless(shutil.which("git"), "Git unavailable for read-only tree audit")
    def test_current_tag_source_tree_keeps_all_shipped_source_and_licenses(self):
        tree = subprocess.run(
            ["git", "ls-tree", "-rz", "--name-only", "HEAD"], cwd=REPO,
            capture_output=True, text=True, timeout=30, check=True).stdout.split("\0")
        policy = self.source_policy("Package allowlisted source files", "relative")
        shipped = [path for path in tree if path.startswith(("tools/", "config/", "docs/"))
                   or path in ("go.cmd", "README.md") or path.startswith("LICENSE")]
        self.assertTrue(shipped)
        self.assertIn("tools/qa_coc/dist/ModOpsQACoc.dll", shipped)
        for path in shipped:
            with self.subTest(tracked_source=path):
                self.assertTrue(self.included_by_policy(path, *policy))

    def test_release_assets_title_and_build_sha_notes(self):
        package = self.steps["Package allowlisted source files"]
        self.assertIn('("DragonBreak-Workshop-" + $tag + ".zip")', package)
        self.assertIn("$shaPath = $zipPath + '.sha256'", package)
        publish = self.steps["Publish GitHub Release"]
        create = re.findall(r"(?m)^& gh release create (.+)$", publish)
        self.assertEqual(1, len(create))
        args, options = create[0].split(" --verify-tag", 1)
        self.assertEqual("$env:RELEASE_TAG $env:RELEASE_ZIP $env:RELEASE_SHA256", args)
        self.assertIn('--title ("Dragon Break Workshop " + $env:RELEASE_TAG)', options)
        self.assertIn('--notes ("Build SHA: " + $env:RELEASE_SHA)', options)
        self.assertIn("--generate-notes", options)
        self.assertNotIn("gh release upload", publish)
        self.assertNotIn("--notes-file", publish)

    @unittest.skipUnless(shutil.which("powershell.exe"), "PowerShell 5.1 unavailable")
    def test_workflow_run_blocks_parse_without_executing(self):
        for name, script in self.steps.items():
            # ParseInput only: no build, download, git archive, tag or publication.
            literal = script.replace("'", "''")
            command = ("$err=$null; [void][Management.Automation.Language.Parser]::ParseInput('"
                       + literal + "',[ref]$null,[ref]$err); "
                       "if($err){ $err | Out-String | Write-Output; exit 1 }")
            with self.subTest(step=name):
                parsed = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(0, parsed.returncode, parsed.stdout + parsed.stderr)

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
