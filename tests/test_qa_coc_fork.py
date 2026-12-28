"""Read-only/offline regression for the pinned VERIFY-only ModOpsQACoc DLL."""
import hashlib, json, os, subprocess, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, ROOT, modops
import modops_stability as stability, modops_worldqa as wq

class QACocForkOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pin = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["qa_tools"]["modops_qa_coc"]
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "qa_tools": {wq.COC_TOOL: self.pin}})
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def test_catalog_source_contracts_and_repro_build(self):
        self.assertEqual(("modops_qa_coc", "SKSE/Plugins/ModOpsQACoc.dll", wq.QA_COC_UPSTREAM_COMMIT, wq.QA_COC_COMMONLIB_COMMIT, self.pin["dll_sha256"]),
                         (wq.COC_TOOL, wq.COC_DLL, self.pin["upstream_commit"], self.pin["commonlib_commit"], wq.qa_tool(self.ctx)["dll_sha256"]))
        for path, digest in ((wq.QA_COC_SOURCE, self.pin["source_sha256"]), (wq.QA_COC_BUILT_DLL, self.pin["dll_sha256"])):
            self.assertTrue(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest, path)
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        prepare = src[src.index('command == "prepare"'):]
        self.assertIn("InstallPlayerGraphSink(player)", prepare[:prepare.index("else if")])
        for needle in ('"attack_events":{}', '"power_attack_events":{}', '"attack_event_age_ms":{}', "weaponswing", "hitframe", "kDataLoaded", "AddUITask(",
                       "AwaitMainMenu", "AwaitConsole", "Submitting", "QA_MENU_NOT_READY", "QA_CONSOLE_NOT_READY", "COC_SUBMITTED", "GetCurrentThreadId",
                       "std::chrono::seconds(180)", "compare_exchange_strong", "held - original.arrowCount", "IronArrow() && original.arrowCount >= 0",
                       "IronArrow(), nullptr, original.arrowCount - held, nullptr", "std::thread poster(", "std::this_thread::sleep_for(std::chrono::milliseconds(100))",
                       'SetVerifiedGodMode(player, true)', 'SetVerifiedGodMode(player, original.god)', 'RELOCATION_ID(517711, 404238)', '*godMode = enabled',
                       'tutorials->SetBool(false)', 'tutorials->SetBool(original.tutorials)', 'original.right', 'original.left',
                       'QA_EQUIPMENT_RESTORED_VERIFIED', 'QA_PREPARE_VERIFIED', 'QA_FLAMES_EQUIP_VERIFIED', 'GetMappedKey', 'IsInCombat()',
                       'IsCasting(Flames())', 'command != "equipment_restore"', 'command != "restore"', 'requestPath', 'lastRequest', 'id.size() != 32',
                       '0x12EB7', '0x12FCD', 'left ? 0x13F43 : 0x13F42', 'ActorState1.running[bit7]', 'ActorState1.sprinting[bit8]',
                       'inputTraceManager->RemoveEventSink(&inputTraceSink)', 'inputTraceSinkInstalled.exchange(false)', 'run_to_publish_ms',
                       'killmovestart', 'pairedkillmove', '"player_in_killmove":{}', '"killmove_events":{}', '"killmove_age_ms":{}', '"dummy_ai_enabled":{}',
                       'combat_killmove_prep', 'combat_killmove_restore', 'kKillMoveRandomGlobal = 0x0005159D', 'kKillMoveGlobal = 0x00100F19',
                       'TESForm::LookupByID<RE::TESGlobal>(kKillMoveRandomGlobal)', 'TESForm::LookupByID<RE::TESGlobal>(kKillMoveGlobal)',
                       'std::fabs(km->value - 100.0f) < 0.01f', 'RemoveAnimationGraphEventSink(&dummyGraphSink)',
                       'RemoveAnimationGraphEventSink(&playerGraphSink)', 'kPreLoadGame', 'kPostLoadGame', 'QA_COMBAT_DUMMY_REPOSITIONED',
                       'QA_FACE_SUBJECT_AI_FROZEN', 'QA_FACE_DUMMY_AI_RESTORED', 'QA_COMBAT_DUMMY_AI_ACTIVE', 'script->CompileAndRun(nullptr);',
                       'bool courierQuietActive = false;', 'if (courierQuietActive && command != "restore") QuietCourier(true);',
                       'ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME)', 'handle && topics && topics->IsCurrentSpeaker(handle)',
                       'QA_COURIER_DIALOGUE_CLOSED'):
            self.assertIn(needle, src)
        # Run 27: kDataLoaded leaves the deadline unarmed; the first main-thread Poll() arms it.
        data_loaded = src.split("SKSE::MessagingInterface::kDataLoaded", 1)[1].split("PostPoll();  // one initial check", 1)[0]
        self.assertTrue(('deadline = Clock::time_point{};' in data_loaded) and ('Clock::now() + kTimeout' not in data_loaded))
        # Run 28: the 900 s poster starts on the first task tick after every kDataLoaded handler, not inside kDataLoaded.
        after = src.split("PostPoll();  // one initial check, never self-queued from Poll()\n", 1)[1].split("SKSEPluginLoad(", 1)[0]
        self.assertTrue(
            (after.startswith('        if (taskInterface) {\n')) and (after.index('taskInterface->AddTask([] {') < after.index('StartClockPoster();'))
            and ('StartClockPoster' not in data_loaded)
        )
        self.assertEqual(1, src.count("StartClockPoster();"))
        poll = src.split("    void Poll()\n", 1)[1].split("        auto* ui = RE::UI::GetSingleton();", 1)[0]
        self.assertLess(poll.index("if (deadline == Clock::time_point{}) {\n            deadline = Clock::now() + kTimeout;"), poll.index("if (Clock::now() >= deadline)"))
        quiet_fn = src.split("    void QuietCourier(bool quiet)", 1)[1].split("    bool RestoreAll()", 1)[0]
        self.assertTrue(
            (quiet_fn.index('IsCurrentSpeaker(handle)') < quiet_fn.index('courier->Disable()'))
            and (quiet_fn.index('QA_COURIER_DIALOGUE_CLOSED') < quiet_fn.index('courier->Disable()'))
        )
        pre_load = src.split("SKSE::MessagingInterface::kPreLoadGame", 1)[1].split("SKSE::MessagingInterface::kPostLoadGame", 1)[0]
        post_load = src.split("SKSE::MessagingInterface::kPostLoadGame", 1)[1].split("SKSE::MessagingInterface::kDataLoaded", 1)[0]
        for load_blk in (pre_load, post_load):
            self.assertTrue(('courierDisabled = false;' in load_blk) and ('courierQuietActive =' not in load_blk))
        for forbidden in ("IronArrow(), 30, RE::ITEM_REMOVE_REASON::kRemove", "CenterOnCell(", "ExecuteCommand(", "script->CompileAndRun(player);"): self.assertNotIn(forbidden, src)
        control = src.split("    ControlResult BuildControlReply(", 1)[1].split("    void PostControl()", 1)[0]
        self.assertGreater(control.index("ReadStamina(ready ? player : nullptr)"), control.index("PreparePlayer(player)"))
        for f in ("sprint_scan", "moving_forward", "stamina_current", "stamina_max", "stamina_valid", "movement_controls_enabled", "sneaking", "swimming", "sitting", "staggered"):
            self.assertIn(f'"{f}":{{}}', control)
        for tok in ("PlayerState(player)->IsSprinting()", "PlayerState(player)->IsRunning()", 'if (command == "restore" || command == "equipment_restore") StopInputTrace();', "if (!ok) StopInputTrace();"):
            self.assertIn(tok, control)
        self.assertTrue("sleep_for" not in control and "AddTask" not in control)
        publish = src.split("    bool PublishControlReply()", 1)[1].split("    ControlResult BuildControlReply(", 1)[0]
        poll = src.split("    void PostControl()", 1)[1].split("    void Stop(", 1)[0]
        for tok in ("QA_CONTROL_REPLY_MOVE_FAILED", "QA_CONTROL_REPLY_WRITE_FAILED", 'replyPath.wstring() + L"."'): self.assertIn(tok, publish)
        self.assertTrue(publish.index("if (!::MoveFileExW") < publish.index("lastRequest = pendingRequest") and "MOVEFILE_REPLACE_EXISTING" not in publish)
        self.assertTrue("if (id == pendingRequest) { PublishControlReply(); return; }" in poll and "lastRequest = id" not in poll and "pendingBody = completedControl->body" in poll)
        queued = poll.split("const auto task = [", 1)[1]
        for tok in ("StopInputTrace();", "generation != controlGeneration", "generation == controlGeneration", "lock(controlResultMutex)"): self.assertIn(tok, queued)
        self.assertLess(queued.index("generation != controlGeneration"), queued.index("BuildControlReply("))
        pre_ui = poll.split("const auto task = [", 1)[0]
        self.assertTrue("RE::" not in pre_ui and "GetSingleton(" not in pre_ui)
        for tok in ("if (controlPending && controlQueuedId == id) samePending = true;", "if (samePending)", "generation = ++controlGeneration", "lock(controlResultMutex)",
                    "QA_CONTROL_REQUEST_SEEN", "QA_CONTROL_TASK_QUEUED", "QA_CONTROL_TASK_RUN", "QA_CONTROL_PENDING", "QA_CONTROL_PENDING_SUPERSEDED", "QA_CONTROL_TASK_SUPERSEDED"):
            self.assertIn(tok, poll)
        callback = src.split("    class InputTraceSink final", 1)[1].split("    InputTraceSink inputTraceSink;", 1)[0]
        self.assertTrue("std::try_to_lock" in callback and "SKSE::log" not in callback and "Log(" not in callback)
        root = ROOT / "tools" / "qa_coc"
        script = (root / "build.ps1").read_text(encoding="utf-8-sig")
        cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertTrue((root / "build.ps1").read_bytes().startswith(b"\xef\xbb\xbf") and "vswhere -latest" not in script)
        for tok in ("/Brepro", "/experimental:deterministic", "/pathmap", "/INCREMENTAL:NO", "/DEBUG:NONE", "/PDBALTPATH:ModOpsQACoc.pdb",
                    "-DCMAKE_CXX_FLAGS=", "-DCMAKE_SHARED_LINKER_FLAGS=", "-DCMAKE_STATIC_LINKER_FLAGS=", "$compilerVersion -cne '19.44.35228.0'",
                    "$env:VCToolsVersion -cne '14.44.35207'", "$cmakeVersion -cne 'cmake version 3.31.6-msvc6'", "$ninjaVersion -cne '1.12.1'",
                    "'10.0.26100.0'", "throw 'Pinned vcpkg baseline mismatch'"):
            self.assertIn(tok, script)
        self.assertLess(script.index("Pinned MSVC version mismatch"), script.index("Get-PinnedRepo $commonSrc"))
        for tok in ('add_compile_options("/pathmap:${pair}")', "${CMAKE_SOURCE_DIR}=Q:/modops/qa_coc", "${CMAKE_BINARY_DIR}=Q:/modops/build", "${MODOPS_REPRO_ROOT}=Q:/modops/deps"):
            self.assertIn(tok, cmake)
        self.assertLess(cmake.index("add_compile_options"), cmake.index("add_subdirectory"))
        baseline = json.loads((root / "vcpkg.json").read_text(encoding="utf-8"))["builtin-baseline"]
        self.assertEqual(("ee12231b20c95013c6638d845d04c91559a1d1ff", True), (baseline, f"$vcpkgSha = '{baseline}'" in script))

    def test_survival_trace_queue_header_logs_and_plain_launch_disable(self):
        lines = [f"[2026-11-18 01:02:03.004] [tid=12] [info] event={e} tid=12" for e in ("QA_SURVIVAL_PROMPT_MARKED", "QA_SURVIVAL_PROMPT_ABSENT")]
        with mock.patch.object(wq, "_coc_log_lines", return_value=lines):
            self.assertEqual(["QA_SURVIVAL_PROMPT_MARKED", "QA_SURVIVAL_PROMPT_ABSENT"], [i["event"] for i in wq.qa_coc_events(self.ctx, 0)])
        ev = "event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[Sprint] value=1 held_duration=0"
        with mock.patch.object(wq, "_coc_log_lines", return_value=[ev, "event=QA_INPUT_TRACE_LIMIT_REACHED", "event=OTHER"]):
            trace = wq.qa_input_trace(self.ctx, 0)
        self.assertEqual((2, True), (len(trace["lines"]), trace["truncated"]))
        with mock.patch.object(wq, "_coc_log_lines", return_value=["event=QA_INPUT_TRACE_OVERFLOW dropped=3"]):
            self.assertTrue(wq.qa_input_trace(self.ctx, 0)["truncated"])
        tf = Path(self.ctx.ini) / "SKSE" / "ModOpsQACoc.trace.log"
        tf.parent.mkdir(parents=True, exist_ok=True)
        tf.write_text("event=QA_INPUT_TRACE_OVERFLOW dropped_at_least=2\n", encoding="utf-8")
        with mock.patch.object(wq, "_coc_log_lines", return_value=[]):
            self.assertEqual((True, []), (wq.qa_input_trace(self.ctx, 0)["truncated"], wq.qa_input_trace(self.ctx, time.time() + 3600)["lines"]))
        tf.unlink()
        with mock.patch.object(wq, "_coc_log_lines", return_value=[ev] * 521):
            trace2 = wq.qa_input_trace(self.ctx, 0)
        self.assertEqual((520, True), (len(trace2["lines"]), trace2["truncated"]))
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        poll = src.split("    void Poll()\n    {", 1)[1].split("    void OnMessage(", 1)[0]
        poster = src.split("    void StartClockPoster()\n    {", 1)[1].split("    bool PrepareSurvivalPrompt()", 1)[0]
        post_poll = src.split("    void PostPoll()\n    {", 1)[1].split("    class MenuSignal", 1)[0]
        submit = src.split("    void SubmitOnUI()\n    {", 1)[1].split("    void Poll()\n    {", 1)[0]
        for tok in ("NextTick(", "pluginThreadId", "uiThreadId", "QA_UI_THREAD_", "game_thread_mismatch", "VerifyUIThread"): self.assertNotIn(tok, src)
        for tok in ("AddTask(", "PostPoll(", "sleep_for("): self.assertNotIn(tok, poll)
        for tok in ("AddEventSink<RE::MenuOpenCloseEvent>", "!ui->IsMenuOpen(RE::LoadWaitSpinner::MENU_NAME)", "ui->IsMenuOpen(RE::MainMenu::MENU_NAME)",
                    "phase.store(Phase::AwaitConsole)", "ui->IsMenuOpen(RE::Console::MENU_NAME)", "SubmitOnUI();"): self.assertIn(tok, poll)
        for tok in ("pollPending.compare_exchange_strong", "taskInterface->AddTask("): self.assertIn(tok, post_poll)
        for tok in ("std::thread poster(", "StopInputTrace();", "StartInputTraceWriter();", "PostPoll();", "std::this_thread::sleep_for("): self.assertIn(tok, poster)
        self.assertTrue(
            ('DrainInputTrace(' not in poster and 'RE::' not in poster and ('GetSingleton(' not in poster))
            and ('SetVariable(kCommandEntry, kCommand)' in submit and 'COC_SUBMITTED command[coc riverwood]' in submit)
        )
        header = stability.parse_skse_version(wq.QA_COC_BUILT_DLL)
        self.assertTrue(header["status"] == "HEADER_OK" and header["compatible"], header)
        with mock.patch.object(modops, "download_verified", side_effect=AssertionError("not permitted")):
            receipt = wq.ensure_qa_mod(self.ctx)
        self.assertEqual((self.pin["dll_sha256"], wq.COC_MOD, False), (hashlib.sha256((self.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL).read_bytes()).hexdigest(), receipt["mod"], (self.mo2 / "mods" / wq.LEGACY_COC_MOD).exists()))
        for field in ("dll_sha256", "source_sha256", "commonlib_commit", "upstream_commit"):
            with self.subTest(field=field):
                modops.write_json(self.base / "catalog.json", {"qa_tools": {wq.COC_TOOL: dict(self.pin, **{field: "0" * 64})}})
                with self.assertRaises(wq.QaToolError): wq.ensure_qa_mod(self.ctx)
        modops.write_json(self.base / "catalog.json", {"qa_tools": {wq.COC_TOOL: self.pin}})
        folder = self.ini / "SKSE"
        folder.mkdir(parents=True, exist_ok=True)
        native = folder / wq.COC_LOG
        since = time.time() - 10
        (folder / "CocOnLoad.log").write_text("[2026-11-16 07:28:13] command[coc riverwood] execute[true]\n", encoding="utf-8")
        native.write_text("[2026-11-16 07:28:09.000] [tid=101] [info] event=QA_DATA_LOADED_ARMED tid=101\n[2026-11-16 07:28:11.000] [tid=202] [info] event=QA_COMMAND_SET tid=202\n", encoding="utf-8")
        self.assertEqual(([], None), (wq.coc_command_rows(self.ctx, since), wq.coc_command_time(self.ctx, since)))
        native.write_text(native.read_text(encoding="utf-8") + "[2026-11-16 07:28:12.250] [tid=202] [info] event=COC_SUBMITTED command[coc riverwood] execute[true] tid=202\n", encoding="utf-8")
        events = wq.qa_coc_events(self.ctx, since)
        self.assertEqual((1, True, ["QA_DATA_LOADED_ARMED", "QA_COMMAND_SET", "COC_SUBMITTED"], [101, 202, 202]),
                         (len(wq.coc_command_rows(self.ctx, since)), wq.coc_command_time(self.ctx, since) is not None, [e["event"] for e in events], [e["thread_id"] for e in events]))
        native.write_text("[2026-11-16 07:30:00.200] [tid=99] [info] event=QA_MENU_NOT_READY tid=99 timeout_180s\n", encoding="utf-8")
        self.assertTrue("QA_MENU_NOT_READY" in wq.coc_command_failure(self.ctx, since) and wq.coc_command_time(self.ctx, since) is None)
        (self.ctx.profile_dir / "modlist.txt").write_text("+ModOps QA - COC On Load\n+ModOps QA - ModOpsQACoc\n+NormalMod\n", encoding="utf-8")
        for name, dll in ((wq.LEGACY_COC_MOD, wq.LEGACY_COC_DLL), (wq.COC_MOD, wq.COC_DLL)):
            p = self.mo2 / "mods" / name / dll
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"fake")
        with mock.patch.object(modops, "snapshot", return_value=self.base / "test-snapshot"):
            receipt2 = wq.prepare_plain_launch_qa(self.ctx)
        lines2 = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue({wq.COC_MOD, wq.LEGACY_COC_MOD} == set(receipt2["disabled"]) and "-" + wq.COC_MOD in lines2 and "-" + wq.LEGACY_COC_MOD in lines2 and "+NormalMod" in lines2)

    def test_native_dispatch_and_menu_with_changing_thread_ids(self):
        vcvars = Path("C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Auxiliary/Build/vcvars64.bat")
        compiler = vcvars.parents[2] / "Tools/MSVC/14.44.35207/bin/Hostx64/x64/cl.exe"
        if not vcvars.is_file() or not compiler.is_file(): self.skipTest("Pinned MSVC Build Tools not available for native dispatch fixture")
        src = wq.QA_COC_SOURCE.read_text(encoding="utf-8")
        post = "void PostControl()" + src.split("    void PostControl()", 1)[1].split("    void Stop(", 1)[0]
        post_poll = "void PostPoll()\n    {" + src.split("    void PostPoll()\n    {", 1)[1].split("    class MenuSignal", 1)[0]
        harness = ("#include <Windows.h>\nDWORD simulatedTid = 40372;\nDWORD SimulatedThreadId() { return simulatedTid; }\n#define GetCurrentThreadId SimulatedThreadId\n"
                   "#include <atomic>\n#include <chrono>\n#include <filesystem>\n#include <fstream>\n#include <functional>\n#include <mutex>\n#include <optional>\n#include <stdexcept>\n#include <string>\n#include <string_view>\n#include <vector>\n"
                   "using Clock = std::chrono::steady_clock;\nstd::function<void()> onInfo;\nnamespace SKSE { namespace log { template<class... T> void info(const char*, T&&...) { if (onInfo) onInfo(); } template<class... T> void error(const char*, T&&...) {} } }\n"
                   "void Log(const char*) {}\nvoid StopInputTrace() {}\nbool paused = false; namespace RE { struct UI { bool GameIsPaused() { return paused; } static UI* GetSingleton() { static UI u; return &u; } }; }\n"
                   "struct Tasks { std::vector<std::function<void()>> queue; void AddTask(std::function<void()> t) { queue.push_back(std::move(t)); } void AddUITask(std::function<void()> t) { ui.push_back(std::move(t)); } std::vector<std::function<void()>> ui; } tasks;\nTasks* taskInterface = &tasks;\n"
                   "bool controlPending = false; std::uint64_t controlGeneration = 0, controlClaimed = 0; std::string controlQueuedId; std::atomic<bool> controlExpired{false};\n"
                   "std::filesystem::path requestPath; std::string lastRequest, pendingRequest, pendingCommand, pendingBody; bool pendingOK = false;\n"
                   "struct ControlResult { std::string id, command, body; bool ok; Clock::time_point seen, queued, run; };\nstd::mutex controlResultMutex; std::optional<ControlResult> completedControl; Clock::time_point pendingRun{};\n"
                   "std::vector<std::string> processed, published;\nbool PublishControlReply() { { std::ofstream f(requestPath.wstring() + L\".body\"); f << pendingBody; } lastRequest=pendingRequest; published.push_back(pendingRequest); pendingRequest.clear(); return true; }\n"
                   "ControlResult BuildControlReply(const std::string& id, const std::string& command, const std::string&, Clock::time_point seen, Clock::time_point queued, Clock::time_point run) { processed.push_back(id); if (id[0] == 'd') throw std::runtime_error(\"bad \\\"quote\\\"\"); return {id,command,\"{}\",true,seen,queued,run}; }\n"
                   + post +
                   "int main(int argc, char** argv) { if (argc != 2) return 1; requestPath = argv[1]; const std::string a(32,'a'), b(32,'b'), c(32,'c');\n"
                   "auto write = [](const std::string& id) { std::ofstream f(requestPath); f << id << \" state\\n\"; };\n"
                   "write(a); PostControl(); if (tasks.queue.size()!=1 || !processed.empty()) return 2;\n"
                   # the UI copy stays out of a running world; paused, it answers, and the same request never runs twice
                   "tasks.ui[0](); if (!processed.empty()) return 20;\n"
                   "write(b); PostControl(); if (tasks.queue.size()!=2 || !processed.empty()) return 3;\n"
                   "tasks.queue[0](); if (!processed.empty()) return 4; simulatedTid=63556; tasks.queue[1](); if (processed.size()!=1 || processed[0]!=b) return 5;\n"
                   "PostControl(); if (published.size()!=1 || published[0]!=b) return 6; simulatedTid=45816; write(c); PostControl(); if (tasks.queue.size()!=3) return 7;\n"
                   "paused=true; tasks.ui[2](); if (processed.size()!=2) return 21; paused=false; tasks.queue[2](); if (processed.size()!=2 || processed[1]!=c || controlPending) return 8; PostControl();\n"
                   "if (processed.size()!=2 || processed[1]!=c || published.size()!=2 || published[1]!=c) return 12;\n"
                   # a reply that completes between the top check and the queue lock is published, never run a second time
                   "const std::string d(32,'d'), e(32,'e'); write(e); bool fired = false; onInfo = [&] { if (fired) return; fired = true; completedControl = ControlResult{c,\"state\",\"{}\",true,{},{},{}}; }; PostControl(); if (tasks.queue.size()!=3) return 13;\n"
                   "PostControl(); if (tasks.queue.size()!=4) return 14; tasks.queue[3](); PostControl(); if (published.back()!=e || processed.size()!=3) return 15;\n"
                   # an exception answers once with ok=false and the same request is never queued again
                   "write(d); PostControl(); tasks.queue[4](); if (controlPending) return 16; for (int i=0; i<5; ++i) PostControl(); return tasks.queue.size()==5 && processed.size()==4 && published.back()==d ? 0 : 17; }\n")
        msvc = compiler.parents[3]
        sdk = Path("C:/Program Files (x86)/Windows Kits/10")
        if (sdk / "Lib/10.0.26100.0/um/x64").is_dir():
            env = {**os.environ, "PATH": f"{compiler.parent};{sdk / 'bin/10.0.26100.0/x64'};{os.environ.get('PATH', '')}",
                   "INCLUDE": ";".join(str(p) for p in (msvc / "include", *(sdk / "Include/10.0.26100.0" / s for s in ("ucrt", "shared", "um", "winrt")))),
                   "LIB": ";".join(str(p) for p in (msvc / "lib/x64", sdk / "Lib/10.0.26100.0/ucrt/x64", sdk / "Lib/10.0.26100.0/um/x64"))}
        else:
            setup = subprocess.run([os.environ["COMSPEC"], "/d", "/c", "call", str(vcvars), "10.0.26100.0", "-vcvars_ver=14.44.35207", ">nul", "&&", "set"], cwd=self.base, capture_output=True, text=True, timeout=CHILD_LIMIT)
            self.assertEqual(0, setup.returncode, setup.stderr)
            env = dict(os.environ, **{k: v for l in setup.stdout.splitlines() if "=" in l and not l.startswith("=") for k, v in [l.split("=", 1)]})
        jobs = []
        def compile_and_run(cpp_text, *args):
            jobs.append((cpp_text, args or ((),)))
        compile_and_run(harness, (str(self.base / "request.txt"),))
        survival = "bool PrepareSurvivalPrompt()\n    {" + src.split("    bool PrepareSurvivalPrompt()\n    {", 1)[1].split("    void SubmitOnUI()", 1)[0]
        submit = "void SubmitOnUI()\n    {" + src.split("    void SubmitOnUI()\n    {", 1)[1].split("    void Poll()\n    {", 1)[0]
        poll = "void Poll()\n    {" + src.split("    void Poll()\n    {", 1)[1].split("    void OnMessage(", 1)[0]
        compile_and_run((ROOT / "tests/fixtures/qa_coc_menu_dispatch.cpp").read_text(encoding="utf-8").replace("// NATIVE_FUNCTIONS", "constexpr auto kTimeout = std::chrono::seconds(180);\n" + post_poll + survival + submit + poll),
                        "present", "absent", "enabled", "missing_mode", "missing_data")
        accessor = "RE::ActorState* PlayerState" + src.split("    RE::ActorState* PlayerState", 1)[1].split("    bool RestoreEquipment(", 1)[0]
        compile_and_run((ROOT / "tests/fixtures/qa_coc_runtime_accessors.cpp").read_text(encoding="utf-8").replace("// NATIVE_FUNCTIONS", accessor))
        self.assertTrue("player->GetActorValue(" not in src and "player->actorState1" not in src)
        for inh in ("IsWeaponDrawn", "IsSprinting", "IsRunning", "IsWalking", "IsSneaking", "IsSwimming", "IsSitting", "IsStaggered", "GetAttackState"):
            self.assertNotIn(f"player->{inh}()", src)
        trace = "struct InputTraceRecord" + src.split("    struct InputTraceRecord", 1)[1].split("    // Player and UI game objects", 1)[0]
        compile_and_run((ROOT / "tests/fixtures/qa_coc_input_trace.cpp").read_text(encoding="utf-8").replace("// NATIVE_FUNCTIONS", trace))
        isolated = trace.replace("std::ofstream out(path, std::ios::out | std::ios::trunc);", "BlockingStream out;")
        self.assertNotEqual(isolated, trace)
        poster = ("void StartClockPoster()\n    {" + src.split("    void StartClockPoster()\n    {", 1)[1].split("    bool PrepareSurvivalPrompt()", 1)[0]).replace("std::chrono::seconds(std::clamp(std::atoi(seconds), 900, 14400))", "std::chrono::milliseconds(120)")
        compile_and_run((ROOT / "tests/fixtures/qa_coc_trace_expiry.cpp").read_text(encoding="utf-8").replace("// NATIVE_FUNCTIONS", isolated).replace("// POSTER_FUNCTION", poster))
        def _run_fx(item):
            idx, (cpp_text, args_list) = item
            fx_dir = self.base / f"fx-{idx}"
            fx_dir.mkdir(parents=True, exist_ok=True)
            src_p = fx_dir / f"dispatch-{idx}.cpp"
            obj_p = fx_dir / f"dispatch-{idx}.obj"
            exe_p = fx_dir / f"dispatch-{idx}.exe"
            src_p.write_text(cpp_text, encoding="utf-8")
            built = subprocess.run([str(compiler), "/nologo", "/std:c++20", "/EHsc", f"/Fo:{obj_p}", f"/Fe:{exe_p}", str(src_p)], cwd=fx_dir, env=env, capture_output=True, text=True, timeout=CHILD_LIMIT)
            runs = [subprocess.run([str(exe_p), *(a if isinstance(a, tuple) else (a,))], capture_output=True, text=True, timeout=CHILD_LIMIT) for a in args_list] if built.returncode == 0 else []
            return built, runs
        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(_run_fx, enumerate(jobs)))
        for built, runs in outcomes:
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            for r in runs:
                self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        failed = json.loads((self.base / "request.txt.body").read_text(encoding="utf-8"))
        self.assertEqual(("modops.qa-control.v1", "d" * 32, "state", False, int), (failed["schema"], failed["request_id"], failed["command"], failed["ok"], type(failed["pid"])))

    def test_hold_dummy_respawns_stale_dead_dummy(self):
        import modops_combat_qa as cq
        from test_t8a_combat_qa import Clock, World
        clock = Clock()
        world = World(clock)
        orig_req = world.request
        killed_once = [False]
        def stale_dead_req(cmd, **kw):
            if cmd == "combat_engage" and "combat_dodge" in world.calls and not killed_once[0]:
                killed_once[0] = True
                world.s.update(dummy_dead=True, dummy_health=0.0)
            return orig_req(cmd, **kw)
        world.request = stale_dead_req
        res = cq.run_combat(world, world, capture=lambda l: {"path": l + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
        rows = {r["name"]: r for r in res["groups"]}
        self.assertEqual(("PASS", "PASS", True), (res["status"], rows["shout_cast"]["status"], killed_once[0]), rows)
        self.assertGreaterEqual(world.calls.count("combat_remove"), 2)
