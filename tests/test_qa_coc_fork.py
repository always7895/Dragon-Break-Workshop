"""Read-only/offline regression for the pinned VERIFY-only ModOpsQACoc DLL."""

import hashlib
import json
import os
import re
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops
import modops_worldqa as wq
import modops_stability as stability


class QACocForkOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        catalog = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        self.pin = catalog["qa_tools"]["modops_qa_coc"]
        modops.write_json(self.base / "catalog.json",
                          {"schema": "modops.modlist-catalog.v1", "entries": [],
                           "qa_tools": {wq.COC_TOOL: self.pin}})
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def test_catalog_pin_source_and_dll_are_exact(self):
        self.assertEqual("modops_qa_coc", wq.COC_TOOL)
        self.assertEqual("SKSE/Plugins/ModOpsQACoc.dll", wq.COC_DLL)
        self.assertEqual(wq.QA_COC_UPSTREAM_COMMIT, self.pin["upstream_commit"])
        self.assertEqual(wq.QA_COC_COMMONLIB_COMMIT, self.pin["commonlib_commit"])
        for path, digest in ((wq.QA_COC_SOURCE, self.pin["source_sha256"]),
                             (wq.QA_COC_BUILT_DLL, self.pin["dll_sha256"])):
            self.assertTrue(path.is_file(), path)
            self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(self.pin["dll_sha256"], wq.qa_tool(self.ctx)["dll_sha256"])

    def test_player_graph_sink_starts_with_the_session_and_reports_attack_events(self):
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        prepare = src[src.index('command == "prepare"'):]
        self.assertIn("InstallPlayerGraphSink(player)", prepare[:prepare.index("else if")])
        for needle in ('"attack_events":{}', '"power_attack_events":{}', '"attack_event_age_ms":{}', "weaponswing", "hitframe"):
            self.assertIn(needle, src)

    def test_native_source_uses_nonblocking_task_queues_and_one_shot_latch(self):
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        for required in ("kDataLoaded", "AddUITask(", "AwaitMainMenu",
                         "AwaitConsole", "Submitting", "QA_MENU_NOT_READY",
                         "QA_CONSOLE_NOT_READY", "COC_SUBMITTED", "GetCurrentThreadId",
                         "std::chrono::seconds(180)", "compare_exchange_strong"):
            self.assertIn(required, src)
        self.assertIn("held - original.arrowCount", src)  # arrows restore by delta, not a fixed 30
        self.assertNotIn("IronArrow(), 30, RE::ITEM_REMOVE_REASON::kRemove", src)
        self.assertIn("IronArrow() && original.arrowCount >= 0", src)  # no addedArrows guard: a shortfall is added back
        self.assertIn("IronArrow(), nullptr, original.arrowCount - held, nullptr", src)
        self.assertIn("std::thread poster(", src)  # timer only, no game/UI access
        self.assertIn("std::this_thread::sleep_for(std::chrono::milliseconds(100))", src)
        self.assertNotIn("CenterOnCell(", src)
        self.assertNotIn("ExecuteCommand(", src)

    def test_survival_prompt_outcome_is_preserved_in_qa_events(self):
        lines = ["[2026-11-18 01:02:03.004] [tid=12] [info] event=" + event + " tid=12"
                 for event in ("QA_SURVIVAL_PROMPT_MARKED", "QA_SURVIVAL_PROMPT_ABSENT")]
        with mock.patch.object(wq, "_coc_log_lines", return_value=lines):
            events = wq.qa_coc_events(self.ctx, 0)
        self.assertEqual(["QA_SURVIVAL_PROMPT_MARKED", "QA_SURVIVAL_PROMPT_ABSENT"],
                         [item["event"] for item in events])

    def test_native_input_trace_evidence_is_bounded_and_marks_limit(self):
        lines = ["event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[Sprint] value=1 held_duration=0"]
        lines += ["event=QA_INPUT_TRACE_LIMIT_REACHED", "event=OTHER"]
        with mock.patch.object(wq, "_coc_log_lines", return_value=lines):
            trace = wq.qa_input_trace(self.ctx, 0)
        self.assertEqual(2, len(trace["lines"]))
        self.assertTrue(trace["truncated"])
        with mock.patch.object(wq, "_coc_log_lines", return_value=["event=QA_INPUT_TRACE_OVERFLOW dropped=3"]):
            self.assertTrue(wq.qa_input_trace(self.ctx, 0)["truncated"])
        trace_file = Path(self.ctx.ini) / "SKSE" / "ModOpsQACoc.trace.log"
        trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_file.write_text("event=QA_INPUT_TRACE_OVERFLOW dropped_at_least=2\n", encoding="utf-8")
        with mock.patch.object(wq, "_coc_log_lines", return_value=[]):
            self.assertTrue(wq.qa_input_trace(self.ctx, 0)["truncated"])
            self.assertEqual([], wq.qa_input_trace(self.ctx, time.time() + 3600)["lines"])
        trace_file.unlink()
        with mock.patch.object(wq, "_coc_log_lines", return_value=[lines[0]]*521):
            trace = wq.qa_input_trace(self.ctx, 0)
        self.assertEqual(520, len(trace["lines"]))
        self.assertTrue(trace["truncated"])

    def test_reproducible_build_flags_and_exact_toolchain_guards(self):
        root = ROOT / "tools" / "qa_coc"
        script = (root / "build.ps1").read_text(encoding="utf-8-sig")
        self.assertTrue((root / "build.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        for flag in ("/Brepro", "/experimental:deterministic", "/pathmap", "/INCREMENTAL:NO", "/DEBUG:NONE",
                     "/PDBALTPATH:ModOpsQACoc.pdb", "-DCMAKE_CXX_FLAGS=",
                     "-DCMAKE_SHARED_LINKER_FLAGS=", "-DCMAKE_STATIC_LINKER_FLAGS="):
            self.assertIn(flag, script)
        for guard in ("$compilerVersion -cne '19.44.35228.0'",
                      "$env:VCToolsVersion -cne '14.44.35207'",
                      "$cmakeVersion -cne 'cmake version 3.31.6-msvc6'",
                      "$ninjaVersion -cne '1.12.1'", "'10.0.26100.0'",
                      "throw 'Pinned vcpkg baseline mismatch'"):
            self.assertIn(guard, script)
        self.assertNotIn("vswhere -latest", script)
        self.assertLess(script.index("Pinned MSVC version mismatch"),
                        script.index("Get-PinnedRepo $commonSrc"))
        cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn('add_compile_options("/pathmap:${pair}")', cmake)
        for mapped in ("${CMAKE_SOURCE_DIR}=Q:/modops/qa_coc",
                       "${CMAKE_BINARY_DIR}=Q:/modops/build",
                       "${MODOPS_REPRO_ROOT}=Q:/modops/deps"):
            self.assertIn(mapped, cmake)
        self.assertLess(cmake.index("add_compile_options"), cmake.index("add_subdirectory"))
        manifest = json.loads((root / "vcpkg.json").read_text(encoding="utf-8"))
        self.assertEqual("ee12231b20c95013c6638d845d04c91559a1d1ff", manifest["builtin-baseline"])
        self.assertIn("$vcpkgSha = '" + manifest["builtin-baseline"] + "'", script)

    def test_fixed_native_action_channel_sets_reads_back_and_restores_state(self):
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        for required in ('SetVerifiedGodMode(player, true)', 'SetVerifiedGodMode(player, original.god)',
                         'RELOCATION_ID(517711, 404238)', '*godMode = enabled',
                         'tutorials->SetBool(false)', 'tutorials->SetBool(original.tutorials)',
                         'original.right', 'original.left', 'QA_EQUIPMENT_RESTORED_VERIFIED',
                         'QA_PREPARE_VERIFIED', 'QA_FLAMES_EQUIP_VERIFIED',
                         'GetMappedKey', 'IsInCombat()', 'IsCasting(Flames())',
                         'command != "equipment_restore"', 'command != "restore"',
                         'requestPath', 'lastRequest', 'id.size() != 32',
                         '0x12EB7', '0x12FCD', 'left ? 0x13F43 : 0x13F42'):
            self.assertIn(required, src)
        control = src.split('    ControlResult BuildControlReply(', 1)[1].split('    void PostControl()', 1)[0]
        self.assertIn('"sprint_scan":{}', control)
        self.assertIn('PlayerState(player)->IsSprinting()', control)
        self.assertIn('PlayerState(player)->IsRunning()', control)
        self.assertGreater(control.index('ReadStamina(ready ? player : nullptr)'), control.index('PreparePlayer(player)'))
        for field in ('moving_forward', 'stamina_current', 'stamina_max', 'stamina_valid',
                      'movement_controls_enabled', 'sneaking', 'swimming', 'sitting', 'staggered'):
            self.assertIn('"' + field + '":{}', control)
        self.assertIn('ActorState1.running[bit7]', src)
        self.assertIn('ActorState1.sprinting[bit8]', src)
        self.assertIn('if (command == "restore" || command == "equipment_restore") StopInputTrace();', control)
        self.assertIn('if (!ok) StopInputTrace();', control)
        self.assertIn('inputTraceManager->RemoveEventSink(&inputTraceSink)', src)
        self.assertIn('inputTraceSinkInstalled.exchange(false)', src)
        self.assertNotIn('sleep_for', control)
        self.assertNotIn('AddTask', control)
        self.assertNotIn('ExecuteCommand(', src)

    def test_native_reply_publication_only_consumes_after_success(self):
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        publish = src.split('    bool PublishControlReply()', 1)[1].split('    ControlResult BuildControlReply(', 1)[0]
        poll = src.split('    void PostControl()', 1)[1].split('    void Stop(', 1)[0]
        self.assertIn('QA_CONTROL_REPLY_MOVE_FAILED', publish)
        self.assertIn('QA_CONTROL_REPLY_WRITE_FAILED', publish)
        self.assertLess(publish.index('if (!::MoveFileExW'), publish.index('lastRequest = pendingRequest'))
        self.assertIn('replyPath.wstring() + L"."', publish)
        self.assertNotIn('MOVEFILE_REPLACE_EXISTING', publish)
        self.assertIn('if (id == pendingRequest) { PublishControlReply(); return; }', poll)
        self.assertNotIn('lastRequest = id', poll)
        self.assertIn('pendingBody = completedControl->body', poll)

    def test_control_dispatch_supersedes_stalled_requests_without_worker_game_access(self):
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        poster = src.split('    void PostControl()', 1)[1].split('    void Stop(', 1)[0]
        queued = poster.split('taskInterface->AddUITask(', 1)[1]
        self.assertIn('StopInputTrace();', queued)
        self.assertIn('if (controlPending && controlQueuedId == id) samePending = true;', poster)
        self.assertIn('if (samePending)', poster)
        self.assertIn('generation = ++controlGeneration', poster)
        self.assertIn('generation != controlGeneration', queued)
        self.assertIn('generation == controlGeneration', queued)
        self.assertIn('lock(controlResultMutex)', poster)
        self.assertIn('lock(controlResultMutex)', queued)
        self.assertLess(queued.index('generation != controlGeneration'), queued.index('BuildControlReply('))
        self.assertNotIn('RE::', poster.split('taskInterface->AddUITask(', 1)[0])
        self.assertNotIn('GetSingleton(', poster.split('taskInterface->AddUITask(', 1)[0])
        for event in ('QA_CONTROL_REQUEST_SEEN', 'QA_CONTROL_TASK_QUEUED', 'QA_CONTROL_TASK_RUN', 'QA_CONTROL_PENDING',
                      'QA_CONTROL_PENDING_SUPERSEDED', 'QA_CONTROL_TASK_SUPERSEDED'):
            self.assertIn(event, poster)
        self.assertIn('run_to_publish_ms', src)
        callback = src.split('    class InputTraceSink final', 1)[1].split('    InputTraceSink inputTraceSink;', 1)[0]
        self.assertIn('std::try_to_lock', callback)
        self.assertNotIn('SKSE::log', callback)
        self.assertNotIn('Log(', callback)

    def test_native_dispatch_and_menu_with_changing_thread_ids(self):
        vcvars = Path('C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Auxiliary/Build/vcvars64.bat')
        compiler = vcvars.parents[2]/'Tools/MSVC/14.44.35207/bin/Hostx64/x64/cl.exe'
        if not vcvars.is_file() or not compiler.is_file():
            self.skipTest('Pinned MSVC Build Tools not available for native dispatch fixture')
        src = wq.QA_COC_SOURCE.read_text(encoding='utf-8')
        post = 'void PostControl()' + src.split('    void PostControl()', 1)[1].split('    void Stop(', 1)[0]
        post_poll = 'void PostPoll()\n    {' + src.split('    void PostPoll()\n    {', 1)[1].split('    class MenuSignal', 1)[0]
        harness = r'''
#include <Windows.h>
DWORD simulatedTid = 40372;
DWORD SimulatedThreadId() { return simulatedTid; }
#define GetCurrentThreadId SimulatedThreadId
#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <functional>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <vector>
using Clock = std::chrono::steady_clock;
namespace SKSE { namespace log { template<class... T> void info(const char*, T&&...) {} template<class... T> void error(const char*, T&&...) {} } }
void Log(const char*) {}
void StopInputTrace() {}
struct Tasks { std::vector<std::function<void()>> queue; void AddUITask(std::function<void()> t) { queue.push_back(std::move(t)); } } tasks;
Tasks* taskInterface = &tasks;
bool controlPending = false;
std::uint64_t controlGeneration = 0;
std::string controlQueuedId;
std::atomic<bool> controlExpired{false};
std::filesystem::path requestPath;
std::string lastRequest, pendingRequest, pendingCommand, pendingBody;
bool pendingOK = false;
struct ControlResult { std::string id, command, body; bool ok; Clock::time_point seen, queued, run; };
std::mutex controlResultMutex;
std::optional<ControlResult> completedControl;
Clock::time_point pendingRun{};
std::vector<std::string> processed, published;
bool PublishControlReply() { lastRequest=pendingRequest; published.push_back(pendingRequest); pendingRequest.clear(); return true; }
ControlResult BuildControlReply(const std::string& id, const std::string& command, Clock::time_point seen, Clock::time_point queued, Clock::time_point run) {
    processed.push_back(id); return {id,command,"{}",true,seen,queued,run};
}
''' + post + r'''
int main(int argc, char** argv) {
    if (argc != 2) return 1;
    requestPath = argv[1];
    const std::string a(32,'a'), b(32,'b'), c(32,'c');
    auto write = [](const std::string& id) { std::ofstream f(requestPath); f << id << " state\n"; };
    write(a); PostControl();
    if (tasks.queue.size()!=1 || !processed.empty()) return 2;
    write(b); PostControl();
    if (tasks.queue.size()!=2 || !processed.empty()) return 3;
    tasks.queue[0]();
    if (!processed.empty()) return 4;
    simulatedTid=63556; tasks.queue[1]();
    if (processed.size()!=1 || processed[0]!=b) return 5;
    PostControl();
    if (published.size()!=1 || published[0]!=b) return 6;
    simulatedTid=45816; write(c); PostControl();
    if (tasks.queue.size()!=3) return 7;
    tasks.queue[2]();
    if (processed.size()!=2 || processed[1]!=c || controlPending) return 8;
    PostControl();
    if (processed.size()!=2 || processed[1]!=c || published.size()!=2 || published[1]!=c) return 12;
    return 0;
}
'''
        source, exe = self.base/'dispatch-fixture.cpp', self.base/'dispatch-fixture.exe'
        source.write_text(harness, encoding='utf-8')
        setup = subprocess.run([os.environ['COMSPEC'], '/d', '/c', 'call', str(vcvars),
                                '10.0.26100.0', '-vcvars_ver=14.44.35207', '>nul', '&&', 'set'], cwd=self.base,
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(0, setup.returncode, setup.stderr)
        env = dict(os.environ)
        for line in setup.stdout.splitlines():
            if '=' in line and not line.startswith('='):
                name, value = line.split('=', 1)
                env[name] = value
        built = subprocess.run([str(compiler), '/nologo', '/std:c++17', '/EHsc', '/Fe:' + str(exe), str(source)],
                               cwd=self.base, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        run = subprocess.run([str(exe), str(self.base/'request.txt')], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stdout + run.stderr)

        # Model a delayed task while the UI drain owns the game queue lock.
        # Use actual menu/console code with simulated APIs and thread IDs.
        template = (ROOT/'tests/fixtures/qa_coc_menu_dispatch.cpp').read_text(encoding='utf-8')
        survival = 'bool PrepareSurvivalPrompt()\n    {' + src.split('    bool PrepareSurvivalPrompt()\n    {', 1)[1].split('    void SubmitOnUI()', 1)[0]
        submit = 'void SubmitOnUI()\n    {' + src.split('    void SubmitOnUI()\n    {', 1)[1].split('    void Poll()\n    {', 1)[0]
        poll = 'void Poll()\n    {' + src.split('    void Poll()\n    {', 1)[1].split('    void OnMessage(', 1)[0]
        source.write_text(template.replace('// NATIVE_FUNCTIONS', post_poll + survival + submit + poll), encoding='utf-8')
        built = subprocess.run([str(compiler), '/nologo', '/std:c++17', '/EHsc', '/Fe:' + str(exe), str(source)],
                               cwd=self.base, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        for scenario in ('present', 'absent', 'enabled', 'missing_mode', 'missing_data'):
            with self.subTest(scenario=scenario):
                run = subprocess.run([str(exe), scenario], capture_output=True, text=True, timeout=20)
                self.assertEqual(0, run.returncode, run.stdout + run.stderr)

        # Use production accessor helpers against deliberately poisoned legacy
        # base subobjects: only the runtime-selected subobjects are valid.
        accessor = 'RE::ActorState* PlayerState' + src.split('    RE::ActorState* PlayerState', 1)[1].split('    bool RestoreEquipment(', 1)[0]
        template = (ROOT/'tests/fixtures/qa_coc_runtime_accessors.cpp').read_text(encoding='utf-8')
        source.write_text(template.replace('// NATIVE_FUNCTIONS', accessor), encoding='utf-8')
        built = subprocess.run([str(compiler), '/nologo', '/std:c++17', '/EHsc', '/Fe:' + str(exe), str(source)],
                               cwd=self.base, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stdout + run.stderr)
        self.assertNotIn('player->GetActorValue(', src)
        for inherited in ('IsWeaponDrawn', 'IsSprinting', 'IsRunning', 'IsWalking', 'IsSneaking', 'IsSwimming', 'IsSitting', 'IsStaggered', 'GetAttackState'):
            self.assertNotIn('player->' + inherited + '()', src)
        self.assertNotIn('player->actorState1', src)

        trace = 'struct InputTraceRecord' + src.split('    struct InputTraceRecord', 1)[1].split('    // Player and UI game objects', 1)[0]
        template = (ROOT/'tests/fixtures/qa_coc_input_trace.cpp').read_text(encoding='utf-8')
        source.write_text(template.replace('// NATIVE_FUNCTIONS', trace), encoding='utf-8')
        built = subprocess.run([str(compiler), '/nologo', '/std:c++17', '/EHsc', '/Fe:' + str(exe), str(source)],
                               cwd=self.base, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
        self.assertEqual(0, run.returncode, run.stdout + run.stderr)

        # Hold the trace writer indefinitely while actual poster/teardown code runs.
        template = (ROOT/'tests/fixtures/qa_coc_trace_expiry.cpp').read_text(encoding='utf-8')
        isolated = trace.replace('std::ofstream out(path, std::ios::out | std::ios::trunc);',
                                 'BlockingStream out;')
        self.assertNotEqual(isolated, trace)
        poster = 'void StartClockPoster()\n    {' + src.split('    void StartClockPoster()\n    {', 1)[1].split('    bool PrepareSurvivalPrompt()', 1)[0]
        poster = poster.replace('std::chrono::seconds(900)', 'std::chrono::milliseconds(120)')
        source.write_text(template.replace('// NATIVE_FUNCTIONS', isolated).replace('// POSTER_FUNCTION', poster), encoding='utf-8')
        built = subprocess.run([str(compiler), '/nologo', '/std:c++17', '/EHsc', '/Fe:' + str(exe), str(source)],
                               cwd=self.base, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stdout + run.stderr)

    def test_no_task_requeues_itself_while_skse_drains_the_queue(self):
        """SKSE's task and UI queues drain until empty.

        A Poll -> queued Poll cycle would busy-loop on the game thread.
        An external clock/event poster must initiate each subsequent check.
        """
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        poll = src.split("    void Poll()\n    {", 1)[1].split(
            "    void OnMessage(", 1)[0]
        poster = src.split("    void StartClockPoster()\n    {", 1)[1].split(
            "    bool PrepareSurvivalPrompt()", 1)[0]
        post_poll = src.split("    void PostPoll()\n    {", 1)[1].split(
            "    class MenuSignal", 1)[0]

        self.assertNotIn("NextTick(", src)
        self.assertNotIn("AddTask(", poll)
        self.assertNotIn("PostPoll(", poll)
        self.assertNotIn("sleep_for(", poll)
        self.assertIn("pollPending.compare_exchange_strong", post_poll)
        self.assertIn("taskInterface->AddTask(", post_poll)
        for removed in ("pluginThreadId", "uiThreadId", "QA_UI_THREAD_", "game_thread_mismatch", "VerifyUIThread"):
            self.assertNotIn(removed, src)
        self.assertIn("std::thread poster(", poster)
        self.assertIn("StopInputTrace();", poster)
        self.assertNotIn("DrainInputTrace(", poster)
        self.assertIn("StartInputTraceWriter();", poster)
        self.assertIn("PostPoll();", poster)
        self.assertIn("std::this_thread::sleep_for(", poster)
        self.assertNotIn("RE::", poster)
        self.assertNotIn("GetSingleton(", poster)
        self.assertIn("AddEventSink<RE::MenuOpenCloseEvent>", poll)
        self.assertIn("!ui->IsMenuOpen(RE::LoadWaitSpinner::MENU_NAME)", poll)
        self.assertIn("ui->IsMenuOpen(RE::MainMenu::MENU_NAME)", poll)
        self.assertIn("phase.store(Phase::AwaitConsole)", poll)
        self.assertIn("ui->IsMenuOpen(RE::Console::MENU_NAME)", poll)
        self.assertIn("SubmitOnUI();", poll)
        submit = src.split('    void SubmitOnUI()\n    {', 1)[1].split('    void Poll()\n    {', 1)[0]
        self.assertIn('SetVariable(kCommandEntry, kCommand)', submit)
        self.assertIn('COC_SUBMITTED command[coc riverwood]', submit)

    def test_real_header_is_skse_compatible_and_installs_without_network(self):
        header = stability.parse_skse_version(wq.QA_COC_BUILT_DLL)
        self.assertEqual("HEADER_OK", header["status"], header)
        self.assertTrue(header["compatible"], header)
        with mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("not permitted")):
            receipt = wq.ensure_qa_mod(self.ctx)
        installed = self.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL
        self.assertEqual(self.pin["dll_sha256"], hashlib.sha256(installed.read_bytes()).hexdigest())
        self.assertEqual(wq.COC_MOD, receipt["mod"])
        self.assertFalse((self.mo2 / "mods" / wq.LEGACY_COC_MOD).exists())

    def test_missing_or_tampered_pin_refuses_without_installing(self):
        for field in ("dll_sha256", "source_sha256", "commonlib_commit", "upstream_commit"):
            with self.subTest(field=field):
                malformed = dict(self.pin, **{field: "0" * 64})
                modops.write_json(self.base / "catalog.json",
                                  {"qa_tools": {wq.COC_TOOL: malformed}})
                with self.assertRaises(wq.QaToolError):
                    wq.ensure_qa_mod(self.ctx)
                self.assertFalse((self.mo2 / "mods" / wq.COC_MOD).exists())
        modops.write_json(self.base / "catalog.json",
                          {"qa_tools": {wq.COC_TOOL: self.pin}})

    def test_log_parser_requires_coc_submitted_not_earlier_transition(self):
        folder = self.ini / "SKSE"
        folder.mkdir(parents=True, exist_ok=True)
        native = folder / wq.COC_LOG
        legacy = folder / "CocOnLoad.log"
        legacy.write_text("[2026-11-16 07:28:13] command[coc riverwood] execute[true]\n",
                          encoding="utf-8")
        native.write_text(
            "[2026-11-16 07:28:09.000] [tid=101] [info] event=QA_DATA_LOADED_ARMED tid=101\n"
            "[2026-11-16 07:28:11.000] [tid=202] [info] event=QA_COMMAND_SET tid=202\n",
            encoding="utf-8")
        since = time.time() - 10
        self.assertEqual([], wq.coc_command_rows(self.ctx, since))
        self.assertIsNone(wq.coc_command_time(self.ctx, since))
        native.write_text(native.read_text(encoding="utf-8") +
                          "[2026-11-16 07:28:12.250] [tid=202] [info] "
                          "event=COC_SUBMITTED command[coc riverwood] execute[true] tid=202\n",
                          encoding="utf-8")
        self.assertEqual(1, len(wq.coc_command_rows(self.ctx, since)))
        self.assertIsNotNone(wq.coc_command_time(self.ctx, since))
        events = wq.qa_coc_events(self.ctx, since)
        self.assertEqual(["QA_DATA_LOADED_ARMED", "QA_COMMAND_SET", "COC_SUBMITTED"],
                         [e["event"] for e in events])
        self.assertEqual([101, 202, 202], [e["thread_id"] for e in events])

    def test_named_timeout_log_is_diagnostic_not_command_proof(self):
        folder = self.ini / "SKSE"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / wq.COC_LOG).write_text(
            "[2026-11-16 07:30:00.200] [tid=99] [info] "
            "event=QA_MENU_NOT_READY tid=99 timeout_180s\n", encoding="utf-8")
        since = time.time() - 10
        self.assertIn("QA_MENU_NOT_READY", wq.coc_command_failure(self.ctx, since))
        self.assertIsNone(wq.coc_command_time(self.ctx, since))

    def test_play_and_boot_only_disable_both_qa_plugin_generations(self):
        folder = self.ctx.profile_dir
        (folder / "modlist.txt").write_text(
            "+ModOps QA - COC On Load\n+ModOps QA - ModOpsQACoc\n+NormalMod\n",
            encoding="utf-8")
        for name, dll in ((wq.LEGACY_COC_MOD, wq.LEGACY_COC_DLL),
                          (wq.COC_MOD, wq.COC_DLL)):
            p = self.mo2 / "mods" / name / dll
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"fake")
        with mock.patch.object(modops, "snapshot", return_value=self.base / "test-snapshot"):
            receipt = wq.prepare_plain_launch_qa(self.ctx)
        self.assertEqual({wq.COC_MOD, wq.LEGACY_COC_MOD}, set(receipt["disabled"]))
        lines = (folder / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-" + wq.COC_MOD, lines)
        self.assertIn("-" + wq.LEGACY_COC_MOD, lines)
        self.assertIn("+NormalMod", lines)


if __name__ == "__main__":
    unittest.main()
