"""update-cycle, status and next with a fake stage runner and a synthetic MO2 instance (M12). Nothing real is launched."""
import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run

ROOT = Path(__file__).resolve().parents[1]
RULES = str(ROOT / "config" / "modops-rules.json")
NEXUS_URL = "https://www.nexusmods.com/skyrimspecialedition/mods/1?tab=files&file_id=2"


class FakeRunner:
    """Stands in for every stage command: writes the stage report (or verdict) a real command would and logs argv."""

    def __init__(self, outcomes=None):
        self.outcomes = {"generate-pandora": {"status": "SKIPPED"}, "generate-pgpatcher": {"status": "SKIPPED"}} | (outcomes or {})
        self.calls = []

    def names(self):
        out = []
        for argv in self.calls:
            if "--report" in argv:
                out.append(Path(argv[argv.index("--report") + 1]).stem)
            elif "-File" in argv:
                out.append("runtime")
            else:
                out.append("formal-saves-check")
        return out

    def __call__(self, argv, log, env=None):
        self.calls.append(list(argv))
        if "-File" in argv:
            o = self.outcomes.get("runtime", {"status": "PASS"})
            out = Path(argv[argv.index("-OutDir") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / "verdict.json").write_text(json.dumps({"schema": "modops.qa-verdict.v1", "status": o["status"],
                                                          "findings": o.get("findings", []), "human_actions": o.get("human", [])}), encoding="utf-8")
            if o.get("crash"):
                (out / "crash-2026-09-25-18-56-49.log").write_text("CALL STACK", encoding="utf-8")
            return modops.EXIT_CODES[o["status"]]
        if "--report" not in argv:
            return self.outcomes.get("formal-saves-check", {}).get("exit", 0)
        rp = Path(argv[argv.index("--report") + 1])
        name = rp.stem
        o = self.outcomes.get(name, {})
        status = o.get("status", "PASS")
        if name == "install-list":
            Path(argv[argv.index("--install-report") + 1]).write_text(json.dumps({"schema": "modops.install-report.v1", "entries": o.get("entries", [])}),
                                                                     encoding="utf-8")
        findings = [{"code": "BOOM", "severity": "error", "subject": name, "detail": "failed"}] if status == "FAIL" else []
        rp.write_text(json.dumps({"schema": "modops.stage-report.v1", "stage": name, "status": status, "inputs": o.get("inputs", {}),
                                  "findings": findings, "human_actions": o.get("human", []), "rollback": o.get("rollback", {})}),
                      encoding="utf-8")
        return modops.EXIT_CODES[status]


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        tmp = Path(self.tmp.name)
        self.mo2 = make_mo2(tmp, mods={"A": {"a.txt": "a"}}, profiles={"QA": {"modlist": "+A\r\n", "plugins": ""},
                                                                       "Formal": {"modlist": "+A\r\n", "plugins": ""}})
        self.list = tmp / "list.json"
        self.list.write_text("[]", encoding="utf-8")
        self.evidence = tmp / "evidence"
        self.cycle = self.evidence / "cycle.json"
        env = mock.patch.dict(modops.os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for key in ("MODOPS_LLM_BASE_URL", "MODOPS_LLM_MODEL"):
            modops.os.environ.pop(key, None)

    def cycle_argv(self, *extra):
        return ["--mo2", str(self.mo2), "--rules", RULES, "update-cycle", "--list", str(self.list), "--qa-profile", "QA",
                "--formal-profile", "Formal", "--evidence", str(self.evidence), "--formal-baseline", str(Path(self.tmp.name) / "FORMAL.json"),
                "--min-free-gb", "0", *extra]

    def go(self, runner, argv):
        with mock.patch.object(modops, "cycle_runner", runner), fake_tasklist(), contextlib.redirect_stdout(io.StringIO()):
            code = run(argv)
        return code, json.loads(self.cycle.read_text(encoding="utf-8"))

    def resume(self, runner, *extra):
        return self.go(runner, ["--mo2", str(self.mo2), "--rules", RULES, "update-cycle", "--resume", str(self.cycle), *extra])

    def statuses(self, cy):
        return {s["stage"]: s["status"] for s in cy["stages"]}

    def next_cmd(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run(["--mo2", str(self.mo2), "next", "--cycle", str(self.cycle)])
        return code, out.getvalue().strip().splitlines()

    def test_happy_path(self):
        runner = FakeRunner()
        code, cy = self.go(runner, self.cycle_argv())
        self.assertEqual((code, cy["overall"]), (0, "PASS"))
        st = self.statuses(cy)
        self.assertEqual((st["generate-pandora"], st["generate-pgpatcher"]), ("SKIPPED", "SKIPPED"))
        self.assertEqual({s for s, v in st.items() if v not in ("PASS", "SKIPPED")}, set())
        self.assertEqual(runner.names(), ["formal-saves-check", "snapshot", "install-list", "reconcile", "carry-over", "config-merge",
                                          "overlay-sync", "zhtw-export", "generate-pandora", "generate-pgpatcher", "runtime", "profile-sync",
                                          "cleanup-mods"])
        sync = runner.calls[runner.names().index("profile-sync")]
        self.assertEqual(sync[sync.index("--verdict") + 1], str(self.evidence / "runtime-1" / "verdict.json"))
        launch = runner.calls[runner.names().index("runtime")]
        self.assertIn("continue-walk-save.json", launch[launch.index("-Pilot") + 1])
        # every runtime test starts from a lit, known place: a long t6 walk had ended in Embershard Mine (2026-09-26)
        pilots = [Path(p).name for p in launch[launch.index("-Pilot") + 1].split("|")]
        self.assertEqual(pilots[:2], ["continue-walk-save.json", "reset-riverwood-noon.json"])
        self.assertTrue(all((modops.REPO_ROOT / "scripts" / "runtime" / "scenarios" / p).is_file() for p in pilots))
        self.assertEqual(cy["schema"], "modops.update-cycle.v1")
        self.assertEqual(self.next_cmd(), (0, ["DONE"]))

    def test_missing_downloads_need_a_human_and_the_chain_continues(self):
        human = [{"code": "NEXUS_DOWNLOAD", "text": "Mod 1.0: download this file by hand", "url": NEXUS_URL}]
        installed = [{"folder": "Other 2.0", "status": "PASS"}, {"folder": "Mod 1.0", "status": "NEEDS_HUMAN"}]
        code, cy = self.go(FakeRunner({"install-list": {"status": "NEEDS_HUMAN", "human": human, "entries": installed}}), self.cycle_argv())
        self.assertEqual((code, cy["overall"]), (3, "NEEDS_HUMAN"))
        self.assertEqual(self.statuses(cy)["cleanup-mods"], "PASS")
        self.assertEqual(cy["human_actions"][0]["url"], NEXUS_URL)
        code, lines = self.next_cmd()
        self.assertEqual(code, 3)
        self.assertTrue(lines[0].startswith("HUMAN NEXUS_DOWNLOAD:") and lines[0].endswith(NEXUS_URL))

    def test_nothing_installed_stops_before_the_other_stages(self):
        human = [{"code": "NEXUS_DOWNLOAD", "text": "Mod 1.0: download this file by hand", "url": NEXUS_URL}]
        runner = FakeRunner({"install-list": {"status": "NEEDS_HUMAN", "human": human, "entries": [{"folder": "Mod 1.0", "status": "NEEDS_HUMAN"}]}})
        code, cy = self.go(runner, self.cycle_argv())
        self.assertEqual((code, cy["overall"]), (3, "NEEDS_HUMAN"))
        self.assertNotIn("runtime", runner.names())
        self.assertEqual(self.statuses(cy)["reconcile"], "NOT_RUN")

    def test_config_conflict_stops_before_runtime(self):
        runner = FakeRunner({"config-merge": {"status": "NEEDS_HUMAN", "human": [{"code": "CONFIG_CONFLICT", "text": "x.ini: both changed"}]}})
        code, cy = self.go(runner, self.cycle_argv())
        st = self.statuses(cy)
        self.assertEqual((code, cy["overall"]), (3, "NEEDS_HUMAN"))
        self.assertEqual((st["runtime"], st["profile-sync"], st["cleanup-mods"]), ("NOT_RUN", "NOT_RUN", "NOT_RUN"))
        self.assertNotIn("runtime", runner.names())

    def test_needs_human_without_a_stated_action_still_stops(self):
        # A blocking stage that ends NEEDS_HUMAN but names no human action must not let the chain run on to runtime,
        # and next must not exit 0 with nothing printed.
        runner = FakeRunner({"carry-over": {"status": "NEEDS_HUMAN"}})
        code, cy = self.go(runner, self.cycle_argv())
        st = self.statuses(cy)
        self.assertEqual((code, cy["overall"], st["config-merge"], st["runtime"], st["cleanup-mods"]),
                         (3, "NEEDS_HUMAN", "NOT_RUN", "NOT_RUN", "NOT_RUN"))
        self.assertNotIn("runtime", runner.names())
        code, lines = self.next_cmd()
        self.assertEqual(code, 3)
        self.assertTrue(lines and lines[0].startswith("HUMAN CYCLE_NEEDS_HUMAN: carry-over is NEEDS_HUMAN"), lines)
        self.assertIn("update-cycle --resume", lines[0])

    def test_runtime_fail_gives_no_sync(self):
        runner = FakeRunner({"runtime": {"status": "FAIL", "crash": True,
                                         "findings": [{"code": "CRASH_LOG", "severity": "error", "subject": "crash", "detail": "x"}]}})
        code, cy = self.go(runner, self.cycle_argv())
        st = self.statuses(cy)
        self.assertEqual((code, cy["overall"], st["profile-sync"], st["cleanup-mods"]), (1, "FAIL", "NOT_RUN", "NOT_RUN"))
        self.assertNotIn("cleanup-mods", runner.names())
        code, lines = self.next_cmd()
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"crash-triage .*crash-2026-09-25-18-56-49\.log.* --profile QA")

    def test_generator_fail_runs_its_rollback(self):
        snap = str(Path(self.tmp.name) / "snap-gen")
        runner = FakeRunner({"generate-pandora": {"status": "FAIL", "rollback": {"snapshot": snap}}})
        code, cy = self.go(runner, self.cycle_argv())
        self.assertEqual((code, cy["overall"]), (1, "FAIL"))
        restore = runner.calls[runner.names().index("generate-pandora-restore-1")]
        self.assertEqual(restore[restore.index("restore"):], ["restore", snap])
        self.assertEqual(self.statuses(cy)["generate-pgpatcher"], "NOT_RUN")
        code, lines = self.next_cmd()
        self.assertEqual(code, 3)
        self.assertTrue(lines[0].startswith("HUMAN STAGE_FAILED: generate-pandora FAIL"))

    def test_failed_rollback(self):
        runner = FakeRunner({"reconcile": {"status": "FAIL", "rollback": {"snapshot": "S"}}, "reconcile-restore-1": {"status": "FAIL"}})
        code, cy = self.go(runner, self.cycle_argv())
        self.assertEqual((code, cy["overall"]), (5, "ROLLBACK_FAILED"))
        self.assertEqual(self.next_cmd()[1][-1].split()[-2:], ["restore", "S"])

    def test_runtime_defer_parks_and_resume_continues_there(self):
        code, cy = self.go(FakeRunner({"runtime": {"status": "DEFER"}}), self.cycle_argv())
        self.assertEqual((code, cy["overall"], self.statuses(cy)["profile-sync"]), (4, "DEFER", "NOT_RUN"))
        code, lines = self.next_cmd()
        self.assertEqual((code, len(lines)), (0, 1))
        self.assertIn("update-cycle --resume", lines[0])
        again = FakeRunner()
        code, cy = self.resume(again)
        self.assertEqual((code, cy["overall"]), (0, "PASS"))
        self.assertEqual(again.names(), ["formal-saves-check", "runtime", "profile-sync", "cleanup-mods"])
        self.assertTrue(all(s.get("resumed") for s in cy["stages"] if s["stage"] in ("snapshot", "install-list", "zhtw")))
        self.assertTrue((self.evidence / "runtime-2" / "verdict.json").is_file())

    def test_a_cycle_parked_without_a_baseline_takes_one_made_since(self):
        # Review 2026-09-28: a --no-runtime cycle started before any baseline existed kept its empty baseline on resume, so
        # the launcher's "create the baseline, then press Start" could never finish it. A recorded one is never replaced.
        argv = [a for a in self.cycle_argv("--no-runtime")]
        i = argv.index("--formal-baseline")
        del argv[i:i + 2]
        with mock.patch.object(modops, "FORMAL_BASELINE", Path(self.tmp.name) / "absent.json"):
            code, cy = self.go(FakeRunner(), argv)
            self.assertEqual((code, cy["args"]["formal_baseline"]), (4, ""))
            made = str(Path(self.tmp.name) / "MADE.json")
            with mock.patch.dict(modops.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": made}):
                code, cy = self.resume(FakeRunner())
            self.assertEqual((code, cy["args"]["formal_baseline"]), (0, made))
            with mock.patch.dict(modops.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(Path(self.tmp.name) / "OTHER.json")}):
                code, cy = self.resume(FakeRunner())
            self.assertEqual(cy["args"]["formal_baseline"], made)

    def test_resume_reruns_from_a_changed_input(self):
        digest = modops.sha256_file(self.list)
        first = FakeRunner({"install-list": {"inputs": {str(self.list): digest}}})
        self.assertEqual(self.go(first, self.cycle_argv())[0], 0)
        unchanged = FakeRunner({"install-list": {"inputs": {str(self.list): digest}}})
        self.assertEqual(self.resume(unchanged)[0], 0)
        self.assertEqual(unchanged.names(), ["formal-saves-check"])
        self.list.write_text('[{"changed": true}]', encoding="utf-8")
        changed = FakeRunner()
        code, cy = self.resume(changed)
        self.assertEqual(code, 0)
        self.assertEqual(changed.names()[:3], ["formal-saves-check", "install-list", "reconcile"])
        self.assertNotIn("snapshot", changed.names())
        self.assertIn("cleanup-mods", changed.names())

    def test_no_runtime_parks_the_cycle(self):
        runner = FakeRunner()
        code, cy = self.go(runner, self.cycle_argv("--no-runtime"))
        self.assertEqual((code, cy["overall"], self.statuses(cy)["runtime"]), (4, "DEFER", "NOT_RUN"))
        self.assertNotIn("formal-saves-check", runner.names())

    def test_preflight_refuses_running_tools(self):
        runner = FakeRunner()
        with mock.patch.object(modops, "cycle_runner", runner), fake_tasklist('"SkyrimSE.exe","1","Console","1","1 K"\r\n'), \
                contextlib.redirect_stdout(io.StringIO()):
            code = run(self.cycle_argv())
        cy = json.loads(self.cycle.read_text(encoding="utf-8"))
        self.assertEqual((code, cy["stages"][0]["status"], cy["stages"][0]["problems"][0]["code"]), (1, "FAIL", "TOOLS_RUNNING"))
        self.assertEqual(runner.names(), ["formal-saves-check"])

    def test_translator_runs_only_when_configured(self):
        def with_queue(argv, log, env=None, inner=FakeRunner()):
            code = inner(argv, log, env)
            if "zhtw-queue" in argv and "export" in argv:
                Path(argv[argv.index("--out") + 1]).write_text('{"id": "x"}\n', encoding="utf-8")
            return code
        code, cy = self.go(with_queue, self.cycle_argv())
        self.assertEqual((code, self.statuses(cy)["zhtw"], self.statuses(cy)["cleanup-mods"]), (3, "NEEDS_HUMAN", "PASS"))
        self.assertEqual(cy["human_actions"][0]["code"], "ZHTW_QUEUE_PENDING")

    def test_status_stays_small(self):
        human = [{"code": "NEXUS_DOWNLOAD", "text": "x" * 300, "url": NEXUS_URL}] * 40
        self.go(FakeRunner({"install-list": {"status": "NEEDS_HUMAN", "human": human, "entries": [{"folder": "A", "status": "PASS"}]}}),
                self.cycle_argv())
        out = io.StringIO()
        with fake_tasklist(), contextlib.redirect_stdout(out):
            self.assertEqual(run(["--mo2", str(self.mo2), "status", "--cycle", str(self.cycle)]), 0)
        text = out.getvalue().strip()
        self.assertLessEqual(len(text.encode("utf-8")), 2048)
        status = json.loads(text)
        self.assertEqual((status["cycle"]["overall"], status["lists_equal"], status["last_verdict"], status["llm"]),
                         ("NEEDS_HUMAN", True, "PASS", "unset"))

    def test_rules_update_cycle_validation(self):
        good = ["preflight", "install-list", "generate-pandora", "runtime", "profile-sync"]
        self.assertEqual(modops._update_cycle(good, "update_cycle"), good)
        for bad in (["install-list"], ["preflight", "runtime", "install-list"], ["preflight", "profile-sync"],
                    ["preflight", "runtime", "cleanup-mods"], ["preflight", "preflight"], ["preflight", "unknown"], ["preflight", 3]):
            with self.assertRaises(modops.ModopsError, msg=bad):
                modops._update_cycle(bad, "update_cycle")


class DocumentationTests(unittest.TestCase):
    def test_every_command_named_in_the_skills_exists(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run(["--help"])
        known = set(re.search(r"\{([a-z,-]+)\}", out.getvalue()).group(1).split(","))
        named = set()
        # AGENTS.md, the skills and release/public/ exist in the private repository only; the public export's README.md
        # is release/public/README.md
        optional = [ROOT / "AGENTS.md", ROOT / "release" / "public" / "README.md", *sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md"))]
        for path in [ROOT / "README.md", *[p for p in optional if p.is_file()]]:
            named |= set(re.findall(r"modops\.py (?:--\S+ \S+ )*([a-z][a-z-]*[a-z])", path.read_text(encoding="utf-8")))
        self.assertTrue(named)
        self.assertEqual(sorted(named - known), [])


if __name__ == "__main__":
    unittest.main()
