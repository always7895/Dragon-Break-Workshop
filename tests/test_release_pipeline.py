"""Offline contract checks for tagged, source-allowlisted Dragon Break releases."""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, textwrap, unittest, zipfile
from concurrent.futures import ThreadPoolExecutor
REPO = pathlib.Path(__file__).resolve().parents[1]
RELEASE, CI = REPO / ".github" / "workflows" / "release.yml", REPO / ".github" / "workflows" / "ci.yml"
BUILD, PROGRAM, UI = REPO / "tools" / "launcher" / "build.ps1", REPO / "tools" / "launcher" / "Program.cs", REPO / "tools" / "launcher" / "UI.cs"
class ReleasePipelineContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release, cls.ci, cls.build = RELEASE.read_text(encoding="utf-8"), CI.read_text(encoding="utf-8"), BUILD.read_text(encoding="utf-8-sig")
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
        denies = [(m.group(1), tuple(re.findall(rf"\${variable} -cne '([^']+)'", m.group(2)))) for m in re.finditer(rf"\${variable} -match '([^']+)'((?: -and \${variable} -cne '[^']+')*)", step[allow.end():])]
        self.assertGreaterEqual(len(denies), 6)
        return allow.group(1), denies
    @staticmethod
    def included_by_policy(path, allow, denies):
        return bool(re.search(allow, path)) and not any(re.search(pat, path, re.I) and path not in exc for pat, exc in denies)
    def test_package_and_verify_policies_first_run_dll_and_gates(self):
        package, verify = self.source_policy("Package allowlisted source files", "relative"), self.source_policy("Verify archive contents and embedded tag SHA", "name")
        self.assertEqual(package[1], verify[1])
        allowed = ("go.cmd", "README.md", "LICENSE", "LICENSE.txt", "LICENSE-MIT", "tools/modops.py", "tools/launcher/Program.cs", "tools/launcher/build.ps1", "tools/qa_coc/ModOpsQACoc.cpp", "tools/qa_coc/PCH.h", "tools/qa_coc/CMakeLists.txt", "tools/qa_coc/vcpkg.json", "tools/qa_coc/build.ps1", "tools/qa_coc/README.md", "tools/qa_coc/LICENSE", "tools/qa_coc/dist/ModOpsQACoc.dll", "tools/first_run/dist/ModOpsFirstRun.dll", "config/modlist-catalog.json", "config/local-settings.example.json", "docs/LOCALIZATION.md")
        forbidden = (".pi/HANDOFF.md", "tests/test_release_pipeline.py", "DragonBreak.exe", "config/local-settings.json", "config/local-settings.json.bak", "tools/local-settings.json", "tools/launcher/bin/DragonBreak.exe", "tools/qa_coc/build/CMakeCache.txt", "tools/qa_coc/out/generated.cpp", "tools/qa_coc/dist/other.dll", "tools/qa_coc/dist/ModOpsQACoc.pdb", "tools/first_run/dist/other.dll", "tools/first_run/dist/ModOpsFirstRun.pdb", "tools/first_run/dist/README.md", "tools/first_run/dist/modopsfirstrun.dll", "tools/qa_coc/dist/README.md", "tools/unexpected.dll", "tools/build.pdb", "tools/__pycache__/modops.pyc", "tools/tests/fixture.py", "tools/.pi/task.md", "tools/artifacts/results.json", "config/saves/owner.ess", "docs/saves/owner.skse", "tools/save.ess", "tools/save.skse", "tools/logs/run.json", "tools/crash.log", "tools/save-backups.zip", "tools/backups/manifest.json", "docs/modops-worldqa/run/modops-world.json", "tools/crash.dmp", "tools/archives/mod.7z", "config/downloads/mod.rar", "docs/Data/Dialogue.txt", "docs/Skyrim_English.txt", "docs/Bethesda.txt", "config/Skyrim_English.strings", "tools/Translations/Skyrim.dlstrings", "docs/book.ilstrings", "tools/mods/Generated CHT/ModOps - CHT Fill.esp", "config/generated.esl", "tools/patch.esm", "tools/game.bsa", "tools/game.ba2", "docs/script.pex", "docs/script.psc")
        for pname, pol in (("package", package), ("verify", verify)):
            for p in allowed:
                with self.subTest(policy=pname, allowed=p):
                    self.assertTrue(self.included_by_policy(p, *pol))
            for p in forbidden:
                if not (pname == "verify" and p == "DragonBreak.exe"):
                    with self.subTest(policy=pname, forbidden=p):
                        self.assertFalse(self.included_by_policy(p, *pol))
        vs = self.steps["Verify archive contents and embedded tag SHA"]
        self.assertIn("$name -cne 'DragonBreak.exe' -and (", vs)
        for p in allowed:
            if p.startswith(("tools/qa_coc/", "tools/first_run/")):
                self.assertIn(f"'{p}'", vs)
        native = "tools/first_run/dist/ModOpsFirstRun.dll"
        for name, pol in (("package", package), ("verify", verify)):
            with self.subTest(policy=name):
                self.assertTrue(self.included_by_policy(native, *pol))
                for denied in ("tools/first_run/dist/another.dll", "tools/first_run/dist/ModOpsFirstRun.pdb", "tools/first_run/dist/README.md", "tools/first_run/dist/modopsfirstrun.dll"):
                    self.assertFalse(self.included_by_policy(denied, *pol))
        manifest = re.search(r"foreach \(\$required in @\((.*?)\)\) \{", vs, re.S)
        self.assertIsNotNone(manifest, "Missing archive required-content gate")
        required = re.findall(r"'([^']+)'", manifest.group(1))
        self.assertTrue(len(required) == len(set(required)) and native in required and "tools/qa_coc/dist/ModOpsQACoc.dll" in required)
        pinned, binary = json.loads((REPO / "config/first-run-policy.json").read_text(encoding="utf-8"))["dll_sha256"], (REPO / native).read_bytes()
        self.assertEqual(hashlib.sha256(binary).hexdigest(), pinned)
        with tempfile.TemporaryDirectory(prefix="dragonbreak-first-run-zip-") as folder:
            archive = pathlib.Path(folder) / "offline-release-acceptance.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
                out.writestr("DragonBreak.exe", b"offline archive fixture only")
                for p in dict.fromkeys(required + ["config/first-run-policy.json", "tools/modops_first_run.py", "tools/first_run/ModOpsFirstRun.cpp"]):
                    if p != "DragonBreak.exe":
                        self.assertTrue(self.included_by_policy(p, *package) and self.included_by_policy(p, *verify), p)
                        src = REPO / p
                        self.assertTrue(src.is_file(), f"Required input missing: {p}")
                        out.write(src, arcname=p)
            with zipfile.ZipFile(archive, "r") as packed:
                names = packed.namelist()
                self.assertEqual((len(names), [], packed.read(native), hashlib.sha256(packed.read(native)).hexdigest(), False), (len(set(names)), [p for p in required if p not in names], binary, pinned, any(p.endswith((".pdb", ".lib")) for p in names)))
        pkg, pub = self.steps["Package allowlisted source files"], self.steps["Publish GitHub Release"]
        self.assertTrue('("DragonBreak-Workshop-" + $tag + ".zip")' in pkg and "$shaPath = $zipPath + '.sha256'" in pkg)
        create = re.findall(r"(?m)^& gh release create (.+)$", pub)
        self.assertEqual(1, len(create))
        args, opts = create[0].split(" --verify-tag", 1)
        self.assertEqual("$env:RELEASE_TAG $env:RELEASE_ZIP $env:RELEASE_SHA256", args)
        for tok in ('--title ("Dragon Break Workshop " + $env:RELEASE_TAG)', '--notes ("Build SHA: " + $env:RELEASE_SHA)', "--generate-notes"):
            self.assertIn(tok, opts)
        self.assertTrue("gh release upload" not in pub and "--notes-file" not in pub)
        self.assertRegex(self.release, r"(?m)^  push:\s*$")
        self.assertRegex(self.release, r"(?m)^\s+tags: \['v\*'\]$")
        for tok in ("workflow_dispatch:", "inputs.tag", "contents: write", "runs-on: [self-hosted, Windows, X64, skyrim-modops-dev]", "Skyrim-ModOps-Dev-Windows", "secrets.GITHUB_TOKEN", "gh release create", "--verify-tag", "persist-credentials: false", "python -B -m unittest discover -s tests -p 'test_*.py'", "PowerShell 5.1 parse and BOM", "Forbidden release content:", "Not on release allowlist:", "Duplicate archive entry:", "Symlink in release source:"):
            self.assertIn(tok, self.release)
        for wf in (self.release, self.ci):  # F-12: compile every tool module; no paid-API or proxy env reaches the suite
            self.assertTrue(all(t in wf for t in ("Get-ChildItem .\\tools, .\\tests -Filter '*.py'", "OPENAI_|GEMINI_|OPENROUTER_", "'MODOPS_ALLOW_PAID_API', 'HTTP_PROXY', 'HTTPS_PROXY'")))
        uses = re.findall(r"(?m)^\s*uses:\s*(\S+)", self.release)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"^[\w.-]+/[\w.-]+@[0-9a-fA-F]{40}$")
        ci_co = re.search(r"(?m)^\s*uses:\s*actions/checkout@([0-9a-fA-F]{40})\s*$", self.ci)
        self.assertTrue(ci_co is not None and "actions/checkout@" + ci_co.group(1) in uses)
        for txt in ("git rev-parse --verify HEAD", "refs/tags/", "^{commit}", "Checkout is not the tagged commit", "PYTHONPYCACHEPREFIX", "-CommitSha $env:RELEASE_SHA", "DragonBreak.exe", "--version", "WaitForExit(15000)", "ZipFile]::OpenRead", "Get-FileHash", "RELEASE_SHA256"):
            with self.subTest(contract=txt):
                self.assertIn(txt, self.release)
        for allowed_tok in ("go.cmd", "README.md", "tools", "config", "docs", "LICENSE", "config/local-settings.example.json"):
            self.assertIn(allowed_tok, self.release)
        for forbidden_tok in ("config/local-settings.json", "__pycache__", "archives?", ".pi", "tests", "esp|esm|esl|bsa|ba2", "Bethesda"):
            with self.subTest(forbidden=forbidden_tok):
                self.assertIn(forbidden_tok.lower(), self.release.lower())
        pblock = self.release.split("- name: Package allowlisted source files", 1)[1].split("- name: Verify archive contents and embedded tag SHA", 1)[0]
        vblock = self.release.split("- name: Verify archive contents and embedded tag SHA", 1)[1].split("- name: Publish GitHub Release", 1)[0]
        for step in (pblock, vblock):
            self.assertTrue("git -C $repo archive --format=zip" in step and "$env:RELEASE_SHA" in step)
        self.assertTrue((all(tok in pblock for tok in ("$sourceArchive.Entries", "$entry.Open()", "$sourceStream.CopyTo($destStream)")) and "Get-ChildItem -LiteralPath $source" not in pblock and "$file.FullName" not in pblock) and (all(tok in vblock for tok in ("$tracked.Add($sourceEntry.FullName)", "$tracked.Contains($name)", "$name -cne 'DragonBreak.exe'", "Untracked release content:"))))
    @unittest.skipUnless(shutil.which("git"), "Git unavailable for read-only tree audit")
    def test_current_tag_source_tree_keeps_all_shipped_source_and_licenses(self):
        tree = subprocess.run(["git", "ls-tree", "-rz", "--name-only", "HEAD"], cwd=REPO, capture_output=True, text=True, timeout=30, check=True).stdout.split("\0")
        policy = self.source_policy("Package allowlisted source files", "relative")
        shipped = [p for p in tree if p.startswith(("tools/", "config/", "docs/")) or p in ("go.cmd", "README.md") or p.startswith("LICENSE")]
        self.assertTrue(shipped and "tools/qa_coc/dist/ModOpsQACoc.dll" in shipped)
        for p in shipped:
            with self.subTest(tracked_source=p):
                self.assertTrue(self.included_by_policy(p, *policy))
    def test_build_parameter_generated_constant_and_headless_version(self):
        self.assertTrue(BUILD.read_bytes().startswith(b"\xef\xbb\xbf"))
        param = re.search(r"(?ms)^param\((.*?)^\)", self.build)
        self.assertIsNotNone(param)
        self.assertRegex(param.group(1), r"\[string\]\$CommitSha")
        self.assertTrue(all(tok in self.build for tok in ("DRAGONBREAK_COMMIT_SHA", "git -C $repo rev-parse HEAD", "BuildCommit.g.cs", "AssemblyInformationalVersion", "$inputs + @($buildCommit)")))
        program = PROGRAM.read_text(encoding="utf-8")
        self.assertTrue('args[0] == "--version"' in program and "Console.WriteLine(BuildInfo.CommitSha)" in program and 'args[0] == "--service-detached"' in program)
        self.assertLess(program.index('args[0] == "--version"'), program.index('args[0] == "--service"'))
        self.assertTrue("BuildInfo.DisplayName" in UI.read_text(encoding="utf-8") and 'if not exist "%~dp0.git"' in (REPO / "go.cmd").read_text())
    @unittest.skipUnless(shutil.which("powershell.exe"), "PowerShell 5.1 unavailable")
    def test_workflow_run_blocks_and_build_ps1_parse(self):
        items = [{"name": name, "script": script} for name, script in self.steps.items()] + [{"name": "build.ps1", "path": str(BUILD)}]
        with tempfile.TemporaryDirectory(prefix="ps-parse-") as td:
            spec, ps1 = pathlib.Path(td) / "items.json", pathlib.Path(td) / "check.ps1"
            spec.write_text(json.dumps(items), encoding="utf-8")
            ps1.write_text("\n".join([
                "$items = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8 | ConvertFrom-Json",
                "$rows = foreach ($it in $items) {",
                "  $err = $null",
                "  if ($it.PSObject.Properties['path']) { [void][Management.Automation.Language.Parser]::ParseFile($it.path, [ref]$null, [ref]$err) }",
                "  else { [void][Management.Automation.Language.Parser]::ParseInput($it.script, [ref]$null, [ref]$err) }",
                "  [pscustomobject]@{ name = [string]$it.name; error = if ($err) { ($err | Out-String) } else { '' } }",
                "}",
                "ConvertTo-Json -InputObject @($rows) -Compress",
            ]), encoding="utf-8-sig")
            res = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps1), str(spec)], capture_output=True, text=True, timeout=60)
            self.assertEqual(0, res.returncode, res.stdout + res.stderr)
            errors = {row["name"]: row["error"] for row in json.loads(res.stdout)}
        for item in items:
            with self.subTest(step=item["name"]):
                self.assertEqual("", errors[item["name"]], errors[item["name"]])
    @unittest.skipUnless(shutil.which("powershell.exe") and pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe").is_file(), "PowerShell 5.1 or C# 5 compiler unavailable")
    def test_no_git_path_embeds_unknown_version_and_warns(self):
        limited = dict(os.environ)
        limited.pop("DRAGONBREAK_COMMIT_SHA", None)
        limited["PATH"] = f"{pathlib.Path(sys.executable).parent};C:/Windows/system32;C:/Windows;C:/Windows/System32/WindowsPowerShell/v1.0"
        with tempfile.TemporaryDirectory(prefix="dragonbreak-no-git-") as folder:
            base, explicit = pathlib.Path(folder), "a" * 40
            exe, exe_explicit = base / "b0" / "DragonBreak.exe", base / "b3" / "DragonBreak.exe"
            jobs = [
                (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(exe), "-NoManifest"], limited, 120),
                (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(base / "b1" / "bad1.exe"), "-NoManifest", "-CommitSha", "unknown"], limited, 30),
                (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(base / "b2" / "bad2.exe"), "-NoManifest"], dict(limited, DRAGONBREAK_COMMIT_SHA="unknown"), 30),
                (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(exe_explicit), "-NoManifest", "-CommitSha", explicit], dict(limited, DRAGONBREAK_COMMIT_SHA="unknown"), 120),
            ]
            with ThreadPoolExecutor(max_workers=2) as pool:
                built, bad1, bad2, valid = list(pool.map(lambda j: subprocess.run(j[0], cwd=REPO, env=j[1], capture_output=True, text=True, timeout=j[2]), jobs))
            self.assertTrue(built.returncode == 0 and exe.is_file() and "WARNING" in built.stdout + built.stderr and "commit SHA unknown" in built.stdout + built.stderr, built.stdout + built.stderr)
            for bad in (bad1, bad2):
                self.assertTrue(bad.returncode != 0 and "CommitSha must be a 40-hex commit SHA" in bad.stdout + bad.stderr)
            self.assertEqual(0, valid.returncode, valid.stdout + valid.stderr)
            with ThreadPoolExecutor(max_workers=2) as pool:
                ver, ver2 = list(pool.map(lambda target: subprocess.run([str(target), "--version"], cwd=REPO, env=limited, capture_output=True, text=True, timeout=30), (exe, exe_explicit)))
            self.assertEqual(((0, "unknown"), (0, explicit)), ((ver.returncode, ver.stdout.strip()), (ver2.returncode, ver2.stdout.strip())))
if __name__ == "__main__":
    unittest.main()
