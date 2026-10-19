"""scripts/export_public.py: what the public snapshot ships, and how it reads its two children.

Synthetic Git repositories and stand-in children only; no network, no real export. This file tests the export script, which
is not shipped, so the export lists it in EXCLUDE.
"""
import ast
import contextlib
import getpass
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("export_public_under_test", ROOT / "scripts" / "export_public.py")
export_public = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(export_public)
_GATE_SPEC = importlib.util.spec_from_file_location("check_public_privacy_under_test", ROOT / "scripts" / "check_public_privacy.py")
gate = importlib.util.module_from_spec(_GATE_SPEC)
sys.modules[_GATE_SPEC.name] = gate
_GATE_SPEC.loader.exec_module(gate)

CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
IDENTITY = ("-c", "user.name=Export Test", "-c", "user.email=export-test@local.invalid", "-c", "commit.gpgsign=false",
            "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false")


def git(repo, *args):
    return subprocess.run(["git", *IDENTITY, "-C", str(repo), *args], check=True, capture_output=True, timeout=60, shell=False,
                          env=CLEAN_ENV).stdout


def tracked():
    return git(ROOT, "ls-files").decode("utf-8").splitlines()


def candidates():
    """Tracked files plus new files that are not ignored: what a commit of the working tree would hold."""
    return sorted(set(git(ROOT, "ls-files", "--cached", "--others", "--exclude-standard").decode("utf-8").splitlines()))


def gate_codes(data, terms=()):
    """The privacy gate's own verdict on one file's bytes (its decoded views and its rules), not a copy of its patterns."""
    codes = set()
    for view in gate.decode_views(data):
        codes.update(gate.scan_text(view, list(terms)))
    return codes


def imported_modules(path):
    names = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8-sig"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def synthetic_repo(base, files):
    """A one-commit repository holding exactly `files` ({path: bytes}); returns (folder, commit)."""
    repo = Path(base) / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet")
    for name, data in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    git(repo, "add", "--", *files)
    git(repo, "commit", "--quiet", "-m", "synthetic export fixture")
    return repo, git(repo, "rev-parse", "HEAD").decode().strip()


class ShippedSetTests(unittest.TestCase):
    def test_every_tracked_tools_file_is_shipped_or_private(self):
        files = [f for f in tracked() if f.startswith("tools/")]
        self.assertTrue(files)
        for name in files:
            with self.subTest(path=name):
                self.assertNotEqual(export_public.shipped(name), name in export_public.PRIVATE or name in export_public.EXCLUDE,
                                    name + ": a tools/ file is either shipped or named in PRIVATE or EXCLUDE, never both and never neither")
        for name in export_public.PRIVATE:
            with self.subTest(private=name):
                self.assertIn(name, files)
                self.assertFalse(export_public.shipped(name))

    def test_include_enumerates_paths_and_every_entry_names_a_tracked_file(self):
        files = tracked()
        self.assertNotIn("tools/", export_public.INCLUDE)
        self.assertNotIn("docs/", export_public.INCLUDE)
        for entry in export_public.INCLUDE:
            with self.subTest(entry=entry):
                if entry.endswith("/"):
                    self.assertTrue(any(f.startswith(entry) for f in files))
                else:
                    self.assertIn(entry, files)

    def test_the_launcher_payload_is_shipped(self):
        script = (ROOT / "tools/Launcher/Build-Launcher.ps1").read_text(encoding="utf-8-sig")
        line = next(line for line in script.splitlines() if line.startswith("$paths = "))
        payload = re.findall(r"'([^']+)'", line)
        self.assertGreater(len(payload), 20)
        files = tracked()
        for entry in payload:
            with self.subTest(path=entry):
                members = [f for f in files if f == entry or f.startswith(entry + "/")]
                self.assertTrue(members, entry + " is not a tracked file or folder")
                self.assertTrue(all(export_public.shipped(f) for f in members), entry + " is in the launcher payload but not shipped")

    LAUNCHER_SHIPPED = [
        "tools/Launcher/Advisor.cs", "tools/Launcher/AutonomyPage.cs", "tools/Launcher/AutopilotPage.cs", "tools/Launcher/AutopilotRun.cs", "tools/Launcher/Build-Launcher.ps1",
        "tools/Launcher/Core.cs", "tools/Launcher/DelegatedRoute.cs", "tools/Launcher/MainForm.cs", "tools/Launcher/ModelTab.cs", "tools/Launcher/NewModlist.cs", "tools/Launcher/NewModlistPage.cs",
        "tools/Launcher/ObservedLaunch.cs", "tools/Launcher/Pages.cs", "tools/Launcher/Theme.cs", "tools/Launcher/tests/NewModlistChecks.cs",
        "tools/Launcher/tests/autopilot-summary-EXISTING.json", "tools/Launcher/tests/autopilot-summary-FINAL.json", "tools/Launcher/tests/autopilot-summary-INTERRUPTED.json",
        "tools/Launcher/tests/autopilot-summary-REFUSED.json", "tools/Launcher/tests/autopilot-summary-v3-EXHAUSTED.json", "tools/Launcher/tests/autopilot-summary-v3-FINAL-AUDITED.json",
        "tools/Launcher/tests/autopilot-summary-v3-FINAL.json", "tools/Launcher/tests/autopilot-summary-v3-REFUSED.json", "tools/Launcher/tests/autopilot-summary-v4-EXISTING.json",
        "tools/Launcher/tests/autopilot-summary-v4-FINAL-CRASH.json", "tools/Launcher/tests/autopilot-summary-v4-FINAL-SIGNALS.json",
        "tools/Launcher/tests/autopilot-summary-v4-INTERRUPTED.json", "tools/Launcher/tests/autopilot-summary-v4-LIMIT.json", "tools/Launcher/tests/autopilot-summary-v4-REFUSED-DEFER.json",
        "tools/Launcher/tests/dedicated-check-for-mark.json", "tools/Launcher/tests/dedicated-instance-marker.golden.json"]
    LAUNCHER_PRIVATE = ["tools/Launcher/Test-Launcher.ps1", "tools/Launcher/tests/CoreTests.cs", "tools/Launcher/tests/ObservedTests.cs"]

    def test_the_shipped_files_under_the_launcher_folder_prefix_are_exactly_these(self):
        """INCLUDE names tools/Launcher/ as a folder, so a file added under it would ship unseen. The exact list makes that a decision."""
        files = candidates()
        for prefix, want, private in (("tools/Launcher/", self.LAUNCHER_SHIPPED, self.LAUNCHER_PRIVATE),):
            with self.subTest(prefix=prefix):
                self.assertEqual(sorted(f for f in files if f.startswith(prefix) and export_public.shipped(f)), sorted(want),
                                 "a file under " + prefix + " would ship (or stop shipping) without this list changing")
                self.assertEqual(sorted(f for f in files if f.startswith(prefix) and not export_public.shipped(f)), sorted(private))

    def test_the_private_repository_markers_of_tests_private_only_are_never_shipped(self):
        """tests/private_only.py fails (not skips) a missing private file wherever one of its markers exists; the export must ship neither, or the public export would fail."""
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import private_only
        finally:
            sys.path.pop(0)
        for marker in private_only.PRIVATE_MARKERS:
            with self.subTest(marker=marker):
                self.assertFalse(export_public.shipped(marker))
                self.assertTrue((ROOT / marker).exists(), marker + " is a marker of the private repository and must exist in it")

    def test_the_policy_and_the_exemption_rule_ship_but_the_amendment_and_the_agent_files_do_not(self):
        shipped = export_public.shipped
        self.assertTrue(shipped("config/autonomy-policy.json"))
        self.assertTrue(shipped("docs/development/dedicated-instance-exemption.md"))
        for name in ("docs/AUTONOMY-AMENDMENT.md", "AGENTS.md", "CLAUDE.md", ".mcp.json", ".claude/skills/exact-review/SKILL.md",
                     ".github/workflows/ci.yml", "docs/AUTOPILOT.md", "tools/chatgpt_review.py", "scripts/export_public.py",
                     "tests/test_modops_export_public.py", "private-evidence/x.md"):
            with self.subTest(path=name):
                self.assertFalse(shipped(name))


class ExportBuildTests(unittest.TestCase):
    FILES = {
        "tools/modops.py": b"print('toolkit')\n",
        "docs/PRIVATE-NOTES.md": b"private routing history\n",
        "docs/MOD-SOURCE-POLICY.md": b"the old private policy\n",
        "release/public/MOD-SOURCE-POLICY.md": "the public policy 公開\n".encode("utf-8"),
        "release/public/README.md": b"public readme\n",
        "release/public/LICENSE": b"public licence\n",
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo, self.commit = synthetic_repo(self.base, self.FILES)
        self.count = 0

    def build(self, include=None):
        self.count += 1
        out = self.base / ("out%d" % self.count)
        out.mkdir()
        patches = [mock.patch.object(export_public, "REPO", self.repo)]
        if include is not None:
            patches.append(mock.patch.object(export_public, "INCLUDE", include))
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            written = export_public.build(self.commit, out)
        return out, written

    def test_a_private_doc_is_not_shipped_and_the_public_policy_replaces_the_old_one(self):
        out, written = self.build()
        self.assertNotIn("docs/PRIVATE-NOTES.md", written)
        self.assertFalse((out / "docs" / "PRIVATE-NOTES.md").exists())
        self.assertIn("docs/MOD-SOURCE-POLICY.md", written)
        self.assertEqual((out / "docs" / "MOD-SOURCE-POLICY.md").read_bytes(), self.FILES["release/public/MOD-SOURCE-POLICY.md"])
        self.assertNotEqual((out / "docs" / "MOD-SOURCE-POLICY.md").read_bytes(), self.FILES["docs/MOD-SOURCE-POLICY.md"])
        self.assertEqual((out / "README.md").read_bytes(), self.FILES["release/public/README.md"])
        self.assertEqual(sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()), written)

    def test_restoring_the_docs_folder_to_include_ships_the_private_doc(self):
        # The regression that the test above guards: with "docs/" in INCLUDE the private doc leaks, so that test would fail.
        out, written = self.build(include=export_public.INCLUDE + ("docs/",))
        self.assertIn("docs/PRIVATE-NOTES.md", written)
        self.assertTrue((out / "docs" / "PRIVATE-NOTES.md").is_file())
        # the replacement still wins for the policy document, which is why only the private doc shows the leak
        self.assertEqual((out / "docs" / "MOD-SOURCE-POLICY.md").read_bytes(), self.FILES["release/public/MOD-SOURCE-POLICY.md"])


PRIVACY_CHILD = '''import os, sys
open(os.path.join(os.environ["STANDIN_OUT_DIR"], "privacy-env.txt"), "w", encoding="utf-8").write(os.environ.get("PYTHONIOENCODING", "<unset>"))
sys.stdout.buffer.write("privacy: \\u7e41\\u9ad4\\u4e2d\\u6587 ok\\n".encode("utf-8"))
sys.stdout.buffer.write(b"privacy tail \\xff\\xfe end\\n")
sys.stdout.flush()
for n in range(25):  # the real gate prints its findings and its verdict on stderr
    sys.stderr.buffer.write(("PUBLIC_PRIVACY_FINDING path_sha256=%02d code=rule\\n" % n).encode("ascii"))
sys.stderr.buffer.write(b"PUBLIC_PRIVACY_SCAN=FAIL findings=25 \\xff\\xfe\\n")
sys.stderr.flush()
sys.exit(int(os.environ["STANDIN_PRIVACY_EXIT"]))
'''

TESTS_CHILD = '''import os, sys
open(os.path.join(os.environ["STANDIN_OUT_DIR"], "tests-env.txt"), "w", encoding="utf-8").write(os.environ.get("PYTHONIOENCODING", "<unset>"))
sys.stderr.buffer.write("tests: \\u7e41\\u9ad4\\u4e2d\\u6587\\n".encode("utf-8"))
sys.stderr.buffer.write(b"tests bad \\xff\\xfe bytes\\n")
sys.stderr.buffer.write(b"Ran 0 tests\\n")
sys.stderr.flush()
os._exit(int(os.environ["STANDIN_TESTS_EXIT"]))
'''


class ExportChildrenTests(unittest.TestCase):
    """main() runs the privacy gate and the export's own tests as children and must read both as UTF-8 with replacement."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        files = {
            "tools/modops.py": b"print('toolkit')\n",
            "scripts/check_public_privacy.py": PRIVACY_CHILD.encode("utf-8"),
            "tests/test_modops_standin.py": TESTS_CHILD.encode("utf-8"),
            "release/public/README.md": b"public readme\n",
            "release/public/LICENSE": b"public licence\n",
            "release/public/MOD-SOURCE-POLICY.md": b"public policy\n",
        }
        self.repo, self.commit = synthetic_repo(self.base, files)
        self.records = self.base / "records"
        self.records.mkdir()
        self.runs = 0

    def run_main(self, privacy_exit, tests_exit):
        self.runs += 1
        out, manifest = self.base / ("export%d" % self.runs), self.base / ("manifest%d.json" % self.runs)
        argv = ["--out", str(out), "--forbid-owner", "owner-x", "--forbid-repository", "owner-x/repo-x", "--commit", self.commit,
                "--manifest", str(manifest)]
        env = dict(CLEAN_ENV, STANDIN_OUT_DIR=str(self.records), STANDIN_PRIVACY_EXIT=str(privacy_exit), STANDIN_TESTS_EXIT=str(tests_exit))
        env.pop("PYTHONIOENCODING", None)
        shown = io.StringIO()
        real_run = subprocess.run
        with mock.patch.object(export_public, "REPO", self.repo), mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(export_public.subprocess, "run", wraps=real_run) as spy, contextlib.redirect_stdout(shown):
            code = export_public.main(argv)
        children = [c for c in spy.call_args_list if c.args and c.args[0][0] == sys.executable]
        return code, shown.getvalue(), json.loads(manifest.read_text(encoding="utf-8")), children

    def test_both_children_are_decoded_as_utf8_with_replacement_and_told_to_print_utf8(self):
        code, shown, manifest, children = self.run_main(0, 0)
        self.assertEqual(code, 0)
        self.assertIn("PUBLIC_EXPORT=PASS", shown)
        self.assertEqual(len(children), 2)
        for call in children:
            with self.subTest(child=call.args[0][1:4]):
                self.assertEqual(call.kwargs["encoding"], "utf-8")
                self.assertEqual(call.kwargs["errors"], "replace")
                self.assertEqual(call.kwargs["env"]["PYTHONIOENCODING"], "utf-8")
        self.assertEqual((self.records / "privacy-env.txt").read_text(encoding="utf-8"), "utf-8")
        self.assertEqual((self.records / "tests-env.txt").read_text(encoding="utf-8"), "utf-8")
        self.assertEqual(manifest["privacy"], {"exit": 0, "tail": ["privacy tail �� end"]})
        self.assertEqual(manifest["tests"]["tail"], ["tests: 繁體中文", "tests bad �� bytes", "Ran 0 tests"])
        self.assertIn("privacy tail �� end", shown)
        self.assertNotIn("PUBLIC_PRIVACY_FINDING", shown, "a passing gate's stderr is not printed")

    def test_a_failed_gate_prints_and_records_the_tail_of_its_stderr(self):
        """The gate's findings (redacted path identity and rule code) and its verdict go to stderr; a failed export showed only 'FAIL' before."""
        code, shown, manifest, _ = self.run_main(2, 0)
        self.assertEqual(code, 1)
        tail = manifest["privacy"]["stderr_tail"]
        self.assertEqual(len(tail), export_public.GATE_STDERR_LINES)
        self.assertEqual(tail[-1], "PUBLIC_PRIVACY_SCAN=FAIL findings=25 ��", "the verdict line is the last, decoded as UTF-8 with replacement")
        self.assertEqual(tail[0], "PUBLIC_PRIVACY_FINDING path_sha256=06 code=rule", "the last 20 of 26 lines")
        for line in tail:
            self.assertIn(line, shown)
        self.assertNotIn("PUBLIC_PRIVACY_FINDING path_sha256=05 ", shown, "only the tail is printed")
        self.assertLess(shown.index(tail[0]), shown.index("PUBLIC_EXPORT=FAIL"))

    def test_a_nonzero_privacy_exit_with_malformed_utf8_fails_the_export(self):
        code, shown, manifest, _ = self.run_main(3, 0)
        self.assertEqual(code, 1)
        self.assertIn("PUBLIC_EXPORT=FAIL", shown)
        self.assertEqual(manifest["privacy"]["exit"], 3)
        self.assertEqual(manifest["privacy"]["tail"], ["privacy tail �� end"])
        self.assertEqual(manifest["tests"]["exit"], 0)

    def test_a_nonzero_tests_exit_with_malformed_utf8_fails_the_export(self):
        code, shown, manifest, _ = self.run_main(0, 5)
        self.assertEqual(code, 1)
        self.assertIn("PUBLIC_EXPORT=FAIL", shown)
        self.assertEqual(manifest["tests"]["exit"], 5)
        self.assertEqual(manifest["tests"]["tail"][1], "tests bad �� bytes")
        self.assertEqual(manifest["privacy"]["exit"], 0)


class ExcludedFilesTests(unittest.TestCase):
    """Files the export leaves out because the generic gate cannot tell their synthetic fixtures from private paths."""

    def test_every_excluded_path_exists_and_is_never_shipped(self):
        for name in export_public.EXCLUDE:
            with self.subTest(path=name):
                self.assertTrue((ROOT / name).is_file(), name + " is excluded but does not exist (a stale entry hides nothing and misleads)")
                self.assertFalse(export_public.shipped(name))

    def test_each_excluded_harness_file_really_matches_the_gate(self):
        for name in export_public.HARNESS_TESTS + ("tools/Launcher/Test-Launcher.ps1", "tools/Launcher/tests/CoreTests.cs"):
            with self.subTest(path=name):
                self.assertTrue(gate_codes((ROOT / name).read_bytes()), name + " passes the gate, so it should be shipped")

    def test_each_dependent_exclusion_imports_an_excluded_module_and_the_launcher_tests_run_from_the_excluded_harness(self):
        excluded = {Path(n).stem for n in export_public.EXCLUDE if n.startswith("tests/")}
        for name in export_public.DEPENDENT_TESTS:
            with self.subTest(path=name):
                self.assertTrue(imported_modules(ROOT / name) & (excluded - {Path(name).stem}), name + " imports no excluded test module")
        self.assertIn("ObservedTests.Run(", (ROOT / "tools/Launcher/tests/CoreTests.cs").read_text("utf-8-sig"))
        self.assertIn("tests\\CoreTests.cs", (ROOT / "tools/Launcher/Test-Launcher.ps1").read_text("utf-8-sig"))

    def test_no_shipped_test_imports_an_excluded_test_module(self):
        excluded = {Path(n).stem for n in export_public.EXCLUDE if n.startswith("tests/")}
        shipped_tests = [f for f in candidates() if f.startswith("tests/") and f.endswith(".py") and export_public.shipped(f)]
        self.assertGreater(len(shipped_tests), 20)
        for name in shipped_tests:
            with self.subTest(path=name):
                self.assertEqual(sorted(imported_modules(ROOT / name) & excluded), [])


class TranslatedOutputGateTests(unittest.TestCase):
    """G4a T28 through the same loaded gate module the export uses: machine-translated output, queues, replies and containers never pass."""

    def codes(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, data in files.items():
                path = root.joinpath(*name.split("/"))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            return {code for _, code in gate.scan(root, ["private-owner", "private-repository"], 1 << 20)}

    def test_each_spelling_of_a_translation_artifact_is_a_finding(self):
        row = json.dumps({"id": "a" * 40, "target": "測試"}, ensure_ascii=False).encode("utf-8") + b"\n"
        for label, files, code in (
                ("translations path", {"x/Interface/Translations/A_english.txt": b"t"}, "translation_table_path"),
                ("strings file", {"x/strings/a_english.dlstrings": b"t"}, "string_table_path"),
                ("queue", {"queue.jsonl": row}, "translation_artifact_name"),
                ("translated", {"translated.jsonl": row}, "translation_artifact_name"),
                ("remaining", {"a.remaining.jsonl": row}, "translation_artifact_name"),
                ("part", {"localize-part-002.jsonl": row}, "translation_artifact_name"),
                ("renamed rows", {"docs/notes.txt": row}, "translation_rows_json"),
                ("schema", {"a.json": b'{"schema": "modops.autopilot-localize-build.v1"}'}, "localization_schema_json"),
                ("reply rows", {"docs/reply.json": b'[{"id": "a", "target": "b"}]'}, "translation_rows_json"),
                ("bsa", {"docs/a.bsa": b"BSA\x00xxxx"}, "container_signature"),
                ("zstd", {"docs/notes.dat": b"\x28\xb5\x2f\xfdxxxx"}, "container_signature"),
                ("gz", {"docs/a.gz": b"\x1f\x8bxxxx"}, "container_signature"),
                ("blob", {"docs/readme.txt": b"\x80\x81\x82\x83"}, "binary_not_allowlisted"),
                ("renamed table", {"docs/guide.txt": "$Key\tHello\n".encode("utf-16")}, "translation_table_shape"),
                ("dotted key", {"docs/dotted.txt": "$Mod.Title\t標題\n".encode("utf-8")}, "translation_table_shape"),
                ("leading whitespace value", {"docs/lead.txt": "$Key\t  value\n".encode("utf-8")}, "translation_table_shape")):
            with self.subTest(label):
                self.assertIn(code, self.codes(files))

    def test_an_ordinary_tree_has_none_of_these_findings(self):
        found = self.codes({"README.md": b"# t\n", "docs/a.json": b'{"id": 1}', "tools/x.py": b"print(1)\n", "icon.png": b"\x89PNG\r\n\x1a\n\x00\x00"})
        self.assertFalse(found & {"translation_table_path", "string_table_path", "translation_artifact_name", "translation_rows_json", "localization_schema_json",
                                  "container_signature", "binary_not_allowlisted", "translation_table_shape"})


class PrivacyGateTests(unittest.TestCase):
    def test_a_fresh_export_of_the_working_tree_passes_the_public_privacy_gate(self):
        """The gate on a real export (export_public.build over a temporary commit of this tree), not on a copy of its patterns.
        The commit objects go to a temporary object folder; no ref, index or object of the repository changes."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            objects = base / "objects"
            objects.mkdir()
            real = Path(git(ROOT, "rev-parse", "--path-format=absolute", "--git-path", "objects").decode().strip())
            env = dict(CLEAN_ENV, GIT_INDEX_FILE=str(base / "index"), GIT_OBJECT_DIRECTORY=str(objects), GIT_ALTERNATE_OBJECT_DIRECTORIES=str(real))

            def run(*args):
                return subprocess.run(["git", *IDENTITY, "-C", str(ROOT), *args], check=True, capture_output=True, timeout=120, shell=False,
                                      env=env).stdout.decode("utf-8").strip()

            run("read-tree", "HEAD")
            run("add", "-A", "--", ".")
            commit = run("commit-tree", run("write-tree"), "-p", "HEAD", "-m", "temporary export fixture")
            out = base / "export"
            out.mkdir()
            with mock.patch.dict(os.environ, {"GIT_OBJECT_DIRECTORY": str(objects), "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(real)}):
                written = export_public.build(commit, out)
            self.assertGreater(len(written), 100)
            # The owner and repository names of this checkout's remote, as the real export is told them, and this machine's account name. A scan without the
            # remote's names would pass whatever the export carried of them, so a checkout without a GitHub origin fails here instead of scanning with no terms.
            try:
                remote = git(ROOT, "config", "--get", "remote.origin.url").decode().strip()
            except subprocess.CalledProcessError:
                remote = ""
            match = re.search(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?$", remote)
            self.assertIsNotNone(match, "origin names no GitHub owner and repository, so the scan would run without the terms it exists for")
            terms = [match.group(1), match.group(1) + "/" + match.group(2)]
            account = getpass.getuser()
            if len(account) >= 4:  # a shorter name would match inside ordinary words
                terms.append(account)
            self.assertGreaterEqual(len(terms), 2)
            findings = gate.scan(out, terms, gate.DEFAULT_MAX_FILE_BYTES)
            self.assertEqual(findings, [], "the export carries text the public privacy gate refuses (file, rule)")


class VendorFolderPinTests(unittest.TestCase):
    """Windows system folders that safety checks name. They are written as two adjacent literals so the generic absolute-path rule of the
    privacy gate does not read them as private paths; these pins hold the values that the code resolved before."""

    @classmethod
    def setUpClass(cls):
        from mo2fixture import modops
        cls.modops = modops

    def test_the_program_files_fallback_and_the_claude_policy_folder(self):
        self.assertEqual(self.modops.PROGRAM_FILES_FALLBACK, r"C:\Program Files")
        expected = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files") / "ClaudeCode"
        self.assertEqual(self.modops.CLAUDE_POLICY_DIR, expected)

    def test_the_gemini_system_folder(self):
        self.assertEqual(self.modops.GEMINI_SYSTEM_DIR, Path(r"C:\ProgramData\gemini-cli"))
        self.assertEqual(str(self.modops.GEMINI_SYSTEM_DIR), r"C:\ProgramData\gemini-cli")

    def test_the_node_path_falls_back_to_program_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "npm" / "node_modules" / "@google" / "gemini-cli"
            (pkg / "bundle").mkdir(parents=True)
            (pkg / "bundle" / "gemini.js").write_bytes(b"")
            (pkg / "package.json").write_text(json.dumps({"name": "@google/gemini-cli", "version": self.modops.GEMINI_VERSION}), encoding="utf-8")
            real_is_file = Path.is_file
            env = {k: v for k, v in os.environ.items() if k not in ("ProgramW6432", "ProgramFiles")}
            env["APPDATA"] = tmp
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(Path, "is_file", lambda self: True if self.name == "node.exe" else real_is_file(self)):
                node, script = self.modops.gemini_cli()
            self.assertEqual(node, r"C:\Program Files\nodejs\node.exe")
            self.assertEqual(script, str(pkg / "bundle" / "gemini.js"))

    def test_the_default_windows_folder_of_the_defender_scan(self):
        supply = self.modops.toolkit_sibling("autonomy_supply")
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "sample.zip"
            sample.write_bytes(b"not an archive")
            runner = mock.Mock(return_value=(0, b"not JSON"))
            env = {k: v for k, v in os.environ.items() if k.upper() != "SYSTEMROOT"}
            with mock.patch.dict(os.environ, env, clear=True):
                supply.defender_scan(sample, runner=runner)
            self.assertEqual(runner.call_args.args[0][0], r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")


@unittest.skipUnless(os.name == "nt", "Windows PowerShell 5.1 runs the observed-launch script")
class PresentMonSourceTests(unittest.TestCase):
    """The -PresentMon default named the owner's install folder. It comes from -PresentMon, MODOPS_PRESENTMON or the presentmon setting now."""
    SCRIPT = ROOT / "scripts/runtime/Invoke-QaLaunch.ps1"

    def test_the_script_has_no_machine_path_default_and_keeps_the_pin(self):
        raw = self.SCRIPT.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8-sig")
        self.assertEqual(re.findall(r"\[string\]\$PresentMon\s*(?:=[^\n]*)?,", text), ["[string]$PresentMon,"])
        self.assertEqual(text.count("[string]$PresentMonSha256 = 'b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af',"), 1)
        self.assertEqual(text.count("$PresentMonSha256.ToLowerInvariant()) { throw 'pinned PresentMon SHA256 mismatch' }"), 1)
        from mo2fixture import modops
        self.assertIn(modops.PRESENTMON_260_SHA256, text)

    def run_script(self, settings=None, environment=None, parameter=False, absent_environment=False):
        """Run the script against a copy of scripts/runtime with -AutoFrames; every case stops at the PresentMon check, before anything is created."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "scripts" / "runtime"
            (runtime / "scenarios").mkdir(parents=True)
            source = ROOT / "scripts" / "runtime"
            for item in source.iterdir():
                if item.is_file():
                    (runtime / item.name).write_bytes(item.read_bytes())
            for item in (source / "scenarios").iterdir():
                (runtime / "scenarios" / item.name).write_bytes(item.read_bytes())
            fake = root / "fake-presentmon.exe"
            fake.write_bytes(b"not PresentMon")
            settings_file = root / "local-settings.json"
            settings_file.write_text(json.dumps({"presentmon": str(fake)} if settings else {}), encoding="utf-8")
            child = {k: v for k, v in os.environ.items() if k != "MODOPS_PRESENTMON"}
            child.update(MODOPS_LOCAL_SETTINGS=str(settings_file), MODOPS_FORMAL_SAVES_BASELINE=str(root / "none.json"))
            if environment:
                child["MODOPS_PRESENTMON"] = str(fake)
            if absent_environment:
                child["MODOPS_PRESENTMON"] = str(root / "absent.exe")
            argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runtime / "Invoke-QaLaunch.ps1"), "-ProfileName", "QA",
                    "-OutDir", str(root / "out"), "-Pilot", "t6-stability.json", "-AutoFrames", "-Scene", "synthetic"]
            if parameter:
                argv += ["-PresentMon", str(fake)]
            done = subprocess.run(argv, capture_output=True, timeout=180, env=child)
            self.assertFalse((root / "out").exists(), "nothing is created before the PresentMon check")
            return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")

    def test_nothing_configured_stops_with_a_clear_code(self):
        code, text = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("PRESENTMON_NOT_CONFIGURED", text)
        self.assertNotIn("pinned PresentMon SHA256 mismatch", text)

    def test_each_source_is_read_and_the_pin_is_still_checked(self):
        for label, kwargs in (("environment", {"environment": True}), ("settings", {"settings": True}), ("parameter", {"parameter": True})):
            with self.subTest(source=label):
                code, text = self.run_script(**kwargs)
                self.assertEqual(code, 1)
                self.assertIn("pinned PresentMon SHA256 mismatch", text)
                self.assertNotIn("PRESENTMON_NOT_CONFIGURED", text)

    def test_the_parameter_wins_over_the_environment(self):
        code, text = self.run_script(parameter=True, absent_environment=True)
        self.assertEqual(code, 1)
        self.assertIn("pinned PresentMon SHA256 mismatch", text)


class SettingsExampleTests(unittest.TestCase):
    def test_the_example_settings_name_the_presentmon_key_the_script_reads(self):
        example = json.loads((ROOT / "config" / "local-settings.example.json").read_text("utf-8"))
        self.assertIn("'presentmon'", (ROOT / "scripts/runtime/Invoke-QaLaunch.ps1").read_text("utf-8-sig"))
        self.assertIn("presentmon", example)
        self.assertTrue(all(isinstance(v, str) for v in example.values()))

    def test_the_public_readme_lists_the_presentmon_setting_and_the_runtime_skill_names_its_sources_not_a_machine_path(self):
        readme = (ROOT / "release" / "public" / "README.md").read_text("utf-8")
        row = next((line for line in readme.splitlines() if line.startswith("| `presentmon` |")), None)
        self.assertIsNotNone(row, "the settings table of the public README has no presentmon row")
        self.assertIn("`MODOPS_PRESENTMON`", row)
        self.assertIn("`-PresentMon`", row)
        keys = [line.split("|")[1].strip() for line in readme.splitlines() if re.match(r"\| `[a-z0-9_]+` \| `MODOPS_[A-Z0-9_]+` \|", line)]
        self.assertIn("`presentmon`", keys)
        example = json.loads((ROOT / "config" / "local-settings.example.json").read_text("utf-8"))
        self.assertEqual(sorted(k.strip("`") for k in keys), sorted(k for k in example if not k.startswith("_")),
                         "every setting key of the example file has a row in the public README table, and no other")
        skill = (ROOT / ".claude" / "skills" / "skyrim-runtime-qa" / "SKILL.md").read_text("utf-8")
        line = next(line for line in skill.splitlines() if line.startswith("- Opt-in automatic capture uses the pinned Intel PresentMon 2.6.0"))
        for source in ("`-PresentMon`", "`MODOPS_PRESENTMON`", "`presentmon`"):
            self.assertIn(source, line)
        self.assertNotIn("PresentMon-2.6.0-x64.exe", line)
        self.assertNotIn("E:/", line)


if __name__ == "__main__":
    unittest.main()
