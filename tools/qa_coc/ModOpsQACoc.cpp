// ModOpsQACoc: VERIFY-only, main/UI-task-safe successor to CocOnLoad.
// Concept based on Dylbill-Iroh/Skyrim_CocOnLoad @ 7b27b1c44659d5e67e94e733d0800eda02b6ac49.
// Copyright (C) 2026 Dragon Break Workshop contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <Windows.h>

#include <atomic>
#include <chrono>
#include <system_error>
#include <thread>

namespace
{
    using Clock = std::chrono::steady_clock;
    constexpr auto kTimeout = std::chrono::seconds(180);
    constexpr auto kCommand = "coc riverwood";
    constexpr auto kCommandEntry = "_global.Console.ConsoleInstance.CommandEntry.text";

    enum class Phase : std::uint8_t {
        Idle,
        AwaitMainMenu,
        AwaitConsole,
        Submitting,
        Done,
        Failed
    };

    std::atomic<Phase> phase{ Phase::Idle };
    std::atomic<bool> pollPending{ false };
    std::atomic<bool> entered{ false };
    Clock::time_point deadline{};
    const SKSE::TaskInterface* taskInterface = nullptr;
    bool menuSinkInstalled = false;  // accessed only by the game task

    void Log(std::string_view event)
    {
        // SKSE's log pattern includes full wall-clock date/time and task thread id.
        SKSE::log::info("event={} tid={}", event, ::GetCurrentThreadId());
    }

    void Stop(std::string_view reason)
    {
        phase.store(Phase::Failed);
        Log(reason);
    }

    void Poll();

    void PostPoll()
    {
        // SKSE BSTaskPool::ProcessTasks drains until EMPTY. Never call this
        // from Poll(): only event notifications and the EXTERNAL clock poster
        // may queue a task. pollPending bounds the queue to one outstanding job.
        const auto current = phase.load();
        if (!taskInterface || current == Phase::Idle ||
            current == Phase::Done || current == Phase::Failed) {
            return;
        }
        bool expected = false;
        if (pollPending.compare_exchange_strong(expected, true)) {
            taskInterface->AddTask([] {
                Poll();
                pollPending.store(false);
            });
        }
    }

    class MenuSignal final : public RE::BSTEventSink<RE::MenuOpenCloseEvent>
    {
    public:
        RE::BSEventNotifyControl ProcessEvent(
            const RE::MenuOpenCloseEvent* event,
            RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
        {
            if (event && event->opening) {
                const std::string_view name{ event->menuName.c_str() };
                if (name == RE::MainMenu::MENU_NAME ||
                    name == RE::Console::MENU_NAME) {
                    Log("QA_MENU_OPEN_EVENT");
                    PostPoll();  // no game/UI object access in this callback
                }
            }
            return RE::BSEventNotifyControl::kContinue;
        }
    };
    MenuSignal menuSignal;

    void StartClockPoster()
    {
        // Only this detached *timer* thread sleeps. It never accesses UI,
        // movie, queue state or game objects: it only posts one SKSE task at
        // a time from outside the main-thread draining callback.
        const auto stopAt = Clock::now() + kTimeout + std::chrono::seconds(1);
        std::thread poster([stopAt] {
            while (Clock::now() < stopAt) {
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
                const auto current = phase.load();
                if (current == Phase::Done || current == Phase::Failed) {
                    return;
                }
                PostPoll();
            }
        });
        poster.detach();
        Log("QA_CLOCK_POSTER_STARTED");
    }

    void SubmitOnUI()
    {
        // Only UI-task code may touch Scaleform movie objects or synthesize keys.
        if (phase.load() != Phase::Submitting) {
            return;
        }
        auto* ui = RE::UI::GetSingleton();
        if (!ui || !ui->IsMenuOpen(RE::Console::MENU_NAME)) {
            Stop("QA_CONSOLE_NOT_READY closed_before_submission");
            return;
        }
        const auto menu = ui->GetMenu<RE::Console>();
        if (!menu || !menu->uiMovie) {
            Stop("QA_CONSOLE_NOT_READY movie_missing");
            return;
        }

        // Fail closed if the expected command text field is not exposed.
        RE::GFxValue field;
        if (!menu->uiMovie->GetVariable(&field, kCommandEntry)) {
            Stop("QA_CONSOLE_NOT_READY command_field_missing");
            return;
        }
        if (!menu->uiMovie->SetVariable(kCommandEntry, kCommand)) {
            Stop("QA_CONSOLE_NOT_READY set_variable_failed");
            return;
        }
        Log("QA_COMMAND_SET");

        // One and only one Enter. Never call ExecuteCommand or CenterOnCell.
        RE::GFxKeyEvent enter{};
        enter.keyCode = RE::GFxKey::Code::kKP_Enter;
        enter.type = RE::GFxEvent::EventType::kKeyDown;
        enter.asciiCode = 28;
        phase.store(Phase::Done);  // latch before the synchronous event dispatch
        const auto result = menu->uiMovie->HandleEvent(enter);
        if (result == RE::GFxMovieView::HEResult::kNotHandled) {
            Stop("QA_CONSOLE_NOT_READY enter_not_handled");
            return;
        }
        SKSE::log::info("event=COC_SUBMITTED command[coc riverwood] execute[true] tid={}",
                        ::GetCurrentThreadId());

        // Do not synthesize a trailing Grave. Hide only if Console is still open.
        if (ui->IsMenuOpen(RE::Console::MENU_NAME)) {
            if (auto* queue = RE::UIMessageQueue::GetSingleton()) {
                queue->AddMessage(RE::Console::MENU_NAME, RE::UI_MESSAGE_TYPE::kHide, nullptr);
                Log("QA_CONSOLE_HIDE_QUEUED");
            }
        }
    }

    void Poll()
    {
        const auto current = phase.load();
        if (current == Phase::Idle || current == Phase::Done || current == Phase::Failed) {
            return;
        }
        if (Clock::now() >= deadline) {
            auto expected = current;
            if (phase.compare_exchange_strong(expected, Phase::Failed)) {
                Log(current == Phase::AwaitMainMenu ?
                    "QA_MENU_NOT_READY timeout_180s" : "QA_CONSOLE_NOT_READY timeout_180s");
            }
            return;
        }

        auto* ui = RE::UI::GetSingleton();
        if (ui && !menuSinkInstalled) {
            ui->AddEventSink<RE::MenuOpenCloseEvent>(&menuSignal);
            menuSinkInstalled = true;
            Log("QA_MENU_SINK_INSTALLED");
        }
        if (current == Phase::AwaitMainMenu) {
            if (ui && !ui->IsMenuOpen(RE::LoadWaitSpinner::MENU_NAME) &&
                ui->IsMenuOpen(RE::MainMenu::MENU_NAME)) {
                const auto mainMenu = ui->GetMenu<RE::MainMenu>();
                if (mainMenu && mainMenu->uiMovie) {
                    Log("QA_MAIN_MENU_READY");
                    if (auto* queue = RE::UIMessageQueue::GetSingleton()) {
                        queue->AddMessage(RE::Console::MENU_NAME,
                                          RE::UI_MESSAGE_TYPE::kShow, nullptr);
                        phase.store(Phase::AwaitConsole);
                        Log("QA_CONSOLE_SHOW_QUEUED");
                    }
                }
            }
        } else if (current == Phase::AwaitConsole) {
            if (ui && ui->IsMenuOpen(RE::Console::MENU_NAME)) {
                const auto menu = ui->GetMenu<RE::Console>();
                if (menu && menu->uiMovie) {
                    Log("QA_CONSOLE_READY");
                    phase.store(Phase::Submitting);
                    if (auto* tasks = SKSE::GetTaskInterface()) {
                        tasks->AddUITask([] { SubmitOnUI(); });
                        Log("QA_SUBMIT_UI_TASK_QUEUED");
                    } else {
                        Stop("QA_CONSOLE_NOT_READY ui_task_interface_missing");
                        return;
                    }
                }
            }
        }
        // Return to BSTaskPool. The event sink / independent clock poster
        // queues subsequent checks AFTER the current task has completed.
    }

    void OnMessage(SKSE::MessagingInterface::Message* message)
    {
        if (!message || message->type != SKSE::MessagingInterface::kDataLoaded) {
            return;
        }
        bool expected = false;
        if (!entered.compare_exchange_strong(expected, true)) {
            Log("QA_DUPLICATE_DATA_LOADED_IGNORED");
            return;
        }
        deadline = Clock::now() + kTimeout;
        phase.store(Phase::AwaitMainMenu);
        Log("QA_DATA_LOADED_ARMED");
        PostPoll();  // one initial check, never self-queued from Poll()
        try {
            StartClockPoster();
        } catch (const std::system_error&) {
            Stop("QA_MENU_NOT_READY clock_poster_start_failed");
        }
    }
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
    SKSE::Init(skse, SKSE::InitInfo{
        .log = true,
        .logLevel = spdlog::level::info,
        .logName = "ModOpsQACoc",
        .logPattern = "[%Y-%m-%d %H:%M:%S.%e] [tid=%t] [%l] %v"
    });
    Log("QA_PLUGIN_LOADED");
    taskInterface = SKSE::GetTaskInterface();
    if (!taskInterface ||
        !SKSE::GetMessagingInterface()->RegisterListener(OnMessage)) {
        Log("QA_PLUGIN_INIT_FAILED");
        return false;
    }
    Log("QA_PLUGIN_INITIALIZED_VERIFY_ONLY");
    return true;
}
