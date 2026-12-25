// Dragon Break Workshop - normal GO/PLAY first-run bootstrap.
// SPDX-License-Identifier: GPL-3.0-or-later
// This plugin has no UI, no synthetic input and no game/MO2 launch code.
// It acts on the Skyrim game task queue; no third-party DLL is patched.
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <Windows.h>
#include <imm.h>
#pragma comment(lib, "imm32.lib")
#pragma comment(lib, "user32.lib")

namespace
{
    void PrepareSurvival()
    {
        auto* data = RE::TESDataHandler::GetSingleton();
        if (!data) {
            SKSE::log::warn("FIRST_RUN_SURVIVAL_DATA_UNAVAILABLE");
            return;
        }
        constexpr auto file = "ccQDRSSE001-SurvivalMode.esl";
        // Resolve local FormIDs in the named file, never load-order indices.
        auto* prompted = data->LookupForm<RE::TESGlobal>(0x8DF, file);
        if (!prompted) {
            SKSE::log::info("FIRST_RUN_SURVIVAL_NOT_INSTALLED");
            return;
        }
        auto* enabled = data->LookupForm<RE::TESGlobal>(0x826, file);
        auto* toggle = data->LookupForm<RE::TESGlobal>(0x828, file);
        if (!enabled || !toggle) {
            // Do not modify partial/unrecognized game state.
            SKSE::log::warn("FIRST_RUN_SURVIVAL_STATE_UNVERIFIED");
            return;
        }
        if (prompted->value != 0.0f || enabled->value != 0.0f ||
            toggle->value != 0.0f) {
            SKSE::log::info("FIRST_RUN_SURVIVAL_EXISTING_CHOICE_KEPT");
            return;
        }
        // Fresh/default Survival OFF: acknowledge the initial question before
        // the first world is entered, leaving gameplay Survival disabled.
        prompted->value = 1.0f;
        SKSE::log::info("FIRST_RUN_SURVIVAL_PROMPT_SUPPRESSED");
    }

    BOOL CALLBACK CloseIme(HWND window, LPARAM closed)
    {
        DWORD owner = 0;
        GetWindowThreadProcessId(window, &owner);
        if (owner != GetCurrentProcessId() || !IsWindowVisible(window)) return TRUE;
        const HWND ime = ImmGetDefaultIMEWnd(window);
        DWORD_PTR open = 1;
        // Same messages as the QA tools: IMC_GETOPENSTATUS (5) and IMC_SETOPENSTATUS (6).
        if (!ime || !SendMessageTimeoutW(ime, WM_IME_CONTROL, 6, 0, SMTO_ABORTIFHUNG, 300, nullptr) ||
            !SendMessageTimeoutW(ime, WM_IME_CONTROL, 5, 0, SMTO_ABORTIFHUNG, 300, &open) || open) return TRUE;
        *reinterpret_cast<bool*>(closed) = true;
        return FALSE;
    }

    // Chinese input starts open and swallows typing in search, name and console boxes.
    // Closed once per game start; afterwards the player's own switch is respected.
    void CloseImeOnce()
    {
        static bool closed = false;
        if (closed) return;
        EnumWindows(CloseIme, reinterpret_cast<LPARAM>(&closed));
        SKSE::log::info("FIRST_RUN_IME_{}", closed ? "CLOSED" : "NOT_READY");
    }

    void OnMessage(SKSE::MessagingInterface::Message* message)
    {
        if (!message) return;
        // Data loaded covers a fresh main menu; NewGame re-applies after game
        // initialization when the global may have reset. Never open a menu.
        if (message->type != SKSE::MessagingInterface::kDataLoaded &&
            message->type != SKSE::MessagingInterface::kNewGame &&
            message->type != SKSE::MessagingInterface::kPostLoadGame) {
            return;
        }
        if (const auto* task = SKSE::GetTaskInterface()) {
            task->AddTask([] { PrepareSurvival(); CloseImeOnce(); });
        } else {
            SKSE::log::warn("FIRST_RUN_SURVIVAL_TASK_UNAVAILABLE");
        }
    }
}

SKSEPluginLoad(const SKSE::LoadInterface* skse)
{
    SKSE::Init(skse, SKSE::InitInfo{
        .log = true,
        .logLevel = spdlog::level::info,
        .logName = "ModOpsFirstRun"
    });
    auto* messaging = SKSE::GetMessagingInterface();
    if (!messaging || !messaging->RegisterListener(OnMessage) ||
        !SKSE::GetTaskInterface()) {
        SKSE::log::error("FIRST_RUN_PLUGIN_INIT_FAILED");
        return false;
    }
    SKSE::log::info("FIRST_RUN_PLUGIN_INITIALIZED_NORMAL_GO_PLAY");
    return true;
}
