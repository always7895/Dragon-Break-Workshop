// ModOpsQACoc: VERIFY-only, main/UI-task-safe successor to CocOnLoad.
// Concept based on Dylbill-Iroh/Skyrim_CocOnLoad @ 7b27b1c44659d5e67e94e733d0800eda02b6ac49.
// Copyright (C) 2026 Dragon Break Workshop contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <Windows.h>

#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <optional>
#include <sstream>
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
    std::mutex pollMutex;
    bool pollPending = false;
    std::uint64_t pollGeneration = 0;
    Clock::time_point pollQueuedAt{};
    std::atomic<bool> entered{ false };
    Clock::time_point deadline{};
    const SKSE::TaskInterface* taskInterface = nullptr;
    bool menuSinkInstalled = false;  // accessed only by the game task
    bool controlPending = false;  // protected by controlResultMutex
    std::uint64_t controlGeneration = 0;
    std::string controlQueuedId;
    std::atomic<bool> controlExpired{ false };
    std::filesystem::path requestPath, replyPath;
    std::string lastRequest;
    std::string pendingRequest, pendingCommand, pendingBody;
    bool pendingOK = false;
    std::atomic<DWORD> uiThreadId{ 0 };
    struct ControlResult {
        std::string id, command, body;
        bool ok;
        Clock::time_point seen, queued, run;
    };
    std::mutex controlResultMutex;
    std::optional<ControlResult> completedControl;
    Clock::time_point pendingRun{};

    struct OriginalState {
        bool captured = false, god = false, tutorials = false, knowsFlames = false;
        bool addedSword = false, drawn = false, equipmentRestored = false;
        bool equipmentRestoreRequested = false, restoreRequested = false;
        RE::FormID right = 0, left = 0;  // IDs survive the disposable save reload.
        std::int32_t swordCount = 0;
    } original;

    void Log(std::string_view event)
    {
        // SKSE's log pattern includes full wall-clock date/time and task thread id.
        SKSE::log::info("event={} tid={}", event, ::GetCurrentThreadId());
    }

    // Called only from an AddUITask callback (or synchronously inside one).
    bool VerifyUIThread(std::string_view context)
    {
        const DWORD tid = ::GetCurrentThreadId();
        DWORD expected = 0;
        if (uiThreadId.compare_exchange_strong(expected, tid)) {
            SKSE::log::info("event=QA_UI_THREAD_ANCHORED context={} ui_tid={}", context, tid);
            return true;
        }
        if (expected == tid) return true;
        SKSE::log::error("event=QA_UI_THREAD_MISMATCH context={} expected_tid={} actual_tid={}", context, expected, tid);
        return false;
    }

    // Player and UI game objects are touched only by thread-checked UI tasks.
    // The PID-scoped, nonce-correlated local protocol has no arbitrary console
    // command, form id, path, actor or world-edit argument.
    auto* Sword() { return RE::TESForm::LookupByID<RE::TESObjectWEAP>(0x12EB7); }
    auto* Flames() { return RE::TESForm::LookupByID<RE::SpellItem>(0x12FCD); }
    auto* Slot(bool left) { return RE::TESForm::LookupByID<RE::BGSEquipSlot>(left ? 0x13F43 : 0x13F42); }
    RE::FormID EquippedID(RE::PlayerCharacter* player, bool left) {
        auto* form = player->GetEquippedObject(left);
        return form ? form->GetFormID() : 0;
    }
    auto* TutorialSetting() {
        auto* settings = RE::INISettingCollection::GetSingleton();
        return settings ? settings->GetSetting("bShowTutorials:Interface") : nullptr;
    }
    bool SetVerifiedGodMode(RE::PlayerCharacter* player, bool enabled) {
        player->SetGodMode(enabled);
        if (RE::PlayerCharacter::IsGodMode() != enabled) {
            // This is the same global read by CommonLibSSE-NG's IsGodMode().
            static REL::Relocation<bool*> godMode{ RELOCATION_ID(517711, 404238) };
            *godMode = enabled;
        }
        return RE::PlayerCharacter::IsGodMode() == enabled;
    }
    std::int32_t SwordCount(RE::PlayerCharacter* player) {
        auto counts = player->GetInventoryCounts();
        const auto found = counts.find(Sword());
        return found == counts.end() ? 0 : found->second;
    }
    void ClearHand(RE::PlayerCharacter* player, bool left) {
        auto* form = player->GetEquippedObject(left);
        if (!form) return;
        if (auto* spell = form->As<RE::SpellItem>()) player->DeselectSpell(spell);
        else if (auto* item = form->As<RE::TESBoundObject>())
            RE::ActorEquipManager::GetSingleton()->UnequipObject(player, item, nullptr, 1, Slot(left), false, true, false, true);
    }
    void EquipForm(RE::PlayerCharacter* player, RE::TESForm* form, bool left) {
        if (!form) return;
        auto* equip = RE::ActorEquipManager::GetSingleton();
        if (auto* spell = form->As<RE::SpellItem>()) equip->EquipSpell(player, spell, Slot(left));
        else if (auto* item = form->As<RE::TESBoundObject>())
            equip->EquipObject(player, item, nullptr, 1, Slot(left), false, true, false, true);
    }
    bool RestoreEquipment(RE::PlayerCharacter* player) {
        if (!original.captured) return true;
        if (!player->GetParentCell() || !player->Is3DLoaded()) return false;
        if (!original.equipmentRestoreRequested) {
            ClearHand(player, true); ClearHand(player, false);
            EquipForm(player, RE::TESForm::LookupByID(original.right), false);
            EquipForm(player, RE::TESForm::LookupByID(original.left), true);
            if (original.addedSword) {
                player->RemoveItem(Sword(), 1, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
                original.addedSword = false;
            }
            if (!original.knowsFlames && player->HasSpell(Flames())) player->RemoveSpell(Flames());
            player->DrawWeaponMagicHands(original.drawn);
            original.equipmentRestoreRequested = true;
        }
        const bool verified = EquippedID(player, false) == original.right &&
            EquippedID(player, true) == original.left && SwordCount(player) == original.swordCount &&
            player->HasSpell(Flames()) == original.knowsFlames && player->IsWeaponDrawn() == original.drawn;
        original.equipmentRestored = verified;
        Log(verified ? "QA_EQUIPMENT_RESTORED_VERIFIED" : "QA_EQUIPMENT_RESTORE_UNVERIFIED");
        return verified;
    }
    bool RestoreAll() {
        if (!original.captured) return true;
        auto* player = RE::PlayerCharacter::GetSingleton();
        auto* tutorials = TutorialSetting();
        if (!player || !tutorials) return false;
        const bool equipment = RestoreEquipment(player);
        if (!original.restoreRequested) {
            SetVerifiedGodMode(player, original.god);
            tutorials->SetBool(original.tutorials);
            original.restoreRequested = true;
        }
        const bool verified = equipment && RE::PlayerCharacter::IsGodMode() == original.god &&
            tutorials->GetBool() == original.tutorials;
        Log(verified ? "QA_NATIVE_STATE_RESTORED_VERIFIED" : "QA_NATIVE_STATE_RESTORE_UNVERIFIED");
        if (verified) original.captured = false;
        return verified;
    }
    bool PreparePlayer(RE::PlayerCharacter* player) {
        auto* tutorials = TutorialSetting();
        auto* equip = RE::ActorEquipManager::GetSingleton();
        if (!tutorials || !equip || !Sword() || !Flames() || !Slot(true) || !Slot(false) || original.captured)
            return false;
        original = OriginalState{};
        original.captured = true;
        original.god = RE::PlayerCharacter::IsGodMode();
        original.tutorials = tutorials->GetBool();
        original.right = EquippedID(player, false);
        original.left = EquippedID(player, true);
        original.drawn = player->IsWeaponDrawn();
        original.knowsFlames = player->HasSpell(Flames());
        original.swordCount = SwordCount(player);
        const bool protectedPlayer = SetVerifiedGodMode(player, true);
        tutorials->SetBool(false);
        Log("QA_PROTECTION_SET_REQUESTED");
        if (!protectedPlayer) return false;
        if (original.swordCount == 0) {
            player->AddObjectToContainer(Sword(), nullptr, 1, nullptr);
            original.addedSword = true; Log("QA_SWORD_ADDED");
        }
        ClearHand(player, true); ClearHand(player, false);
        equip->EquipObject(player, Sword(), nullptr, 1, Slot(false), false, true, false, true);
        Log("QA_SWORD_EQUIP_REQUESTED");
        const bool verified = RE::PlayerCharacter::IsGodMode() && !tutorials->GetBool() &&
            player->GetEquippedObject(false) == Sword() && player->GetEquippedObject(true) == nullptr;
        Log(verified ? "QA_PREPARE_VERIFIED" : "QA_PREPARE_UNVERIFIED");
        return verified;
    }
    bool StandardBindings() {
        auto* map = RE::ControlMap::GetSingleton();
        if (!map) return false;
        const auto key = [map](const char* event) { return map->GetMappedKey(event, RE::INPUT_DEVICE::kKeyboard); };
        return key("Forward") == 0x11 && key("Jump") == 0x39 && key("Sprint") == 0x38 &&
            key("Ready Weapon") == 0x13 && key("Toggle POV") == 0x21 &&
            map->GetMappedKey("Right Attack/Block", RE::INPUT_DEVICE::kMouse) == 0 &&
            map->GetMappedKey("Left Attack/Block", RE::INPUT_DEVICE::kMouse) == 1;
    }
    bool PublishControlReply() {
        const auto destination = replyPath.wstring() + L"." + std::wstring(pendingRequest.begin(), pendingRequest.end());
        const auto temp = destination + L".tmp";
        std::ofstream output(temp, std::ios::binary | std::ios::trunc);
        output << pendingBody;
        output.flush();
        const bool written = output.good();
        output.close();
        if (!written || output.fail()) {
            Log("QA_CONTROL_REPLY_WRITE_FAILED");
            return false;
        }
        if (!::MoveFileExW(temp.c_str(), destination.c_str(), MOVEFILE_WRITE_THROUGH)) {
            SKSE::log::warn("event=QA_CONTROL_REPLY_MOVE_FAILED request={} error={} tid={}",
                            pendingRequest, ::GetLastError(), ::GetCurrentThreadId());
            return false;
        }
        lastRequest = pendingRequest;
        SKSE::log::info("event=QA_CONTROL_REPLY request={} command={} ok={} tid={} run_to_publish_ms={}",
                        pendingRequest, pendingCommand, pendingOK, ::GetCurrentThreadId(),
                        std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now()-pendingRun).count());
        pendingRequest.clear(); pendingCommand.clear(); pendingBody.clear();
        return true;
    }
    ControlResult BuildControlReply(const std::string& id, const std::string& command,
                                    Clock::time_point seen, Clock::time_point queued, Clock::time_point run) {
        auto* player = RE::PlayerCharacter::GetSingleton();
        auto* ui = RE::UI::GetSingleton();
        const bool ready = player && player->GetParentCell() && player->Is3DLoaded() && ui &&
            !ui->IsMenuOpen(RE::MainMenu::MENU_NAME) && !ui->IsMenuOpen(RE::LoadingMenu::MENU_NAME);
        bool protectionVerified = true;
        if (ready && original.captured && !original.restoreRequested) {
            auto* tutorials = TutorialSetting();
            if (!RE::PlayerCharacter::IsGodMode() || (tutorials && tutorials->GetBool())) {
                protectionVerified = SetVerifiedGodMode(player, true);
                if (tutorials) tutorials->SetBool(false);
                Log("QA_PROTECTION_REESTABLISHED");
            }
        }
        bool ok = ready && protectionVerified;
        if (command == "restore") ok = RestoreAll();
        else if (command == "state" && original.restoreRequested) ok = RestoreAll();
        else if (ready && command == "state" && original.equipmentRestoreRequested) ok = RestoreEquipment(player) && protectionVerified;
        else if (ready && protectionVerified && command == "prepare") ok = PreparePlayer(player);
        else if (ready && command == "equipment_restore") ok = RestoreEquipment(player) && protectionVerified;
        else if (ready && protectionVerified && command == "flames") {
            ok = original.captured && !original.equipmentRestored && !player->IsInCombat() && Flames() && Slot(true);
            if (ok) {
                if (!player->HasSpell(Flames())) { player->AddSpell(Flames()); Log("QA_FLAMES_ADDED"); }
                RE::ActorEquipManager::GetSingleton()->EquipSpell(player, Flames(), Slot(true));
                Log("QA_FLAMES_EQUIP_REQUESTED");
                ok = player->HasSpell(Flames()) && player->GetEquippedObject(true) == Flames();
                Log(ok ? "QA_FLAMES_EQUIP_VERIFIED" : "QA_FLAMES_EQUIP_UNVERIFIED");
            }
        }
        auto* tutorials = TutorialSetting();
        auto* camera = RE::PlayerCamera::GetSingleton();
        auto* crosshair = RE::CrosshairPickData::GetSingleton();
        auto target = crosshair ? crosshair->GetActiveTarget().get() : RE::NiPointer<RE::TESObjectREFR>{};
        const bool aimActor = target && target->As<RE::Actor>();
        const float pitch = ready ? player->GetAngleX() : 0.0f;
        const auto body = fmt::format(
            R"({{"schema":"modops.qa-control.v1","pid":{},"request_id":"{}","command":"{}","ok":{},"ready":{},"protected":{},"tutorials_disabled":{},"sword_right":{},"left_empty":{},"flames_left":{},"in_combat":{},"third_person":{},"first_person":{},"weapon_drawn":{},"sprinting":{},"blocking":{},"casting_flames":{},"attack_state":{},"pitch":{},"aim_actor":{},"aim_known":{},"bindings_standard":{},"equipment_restored":{},"restored":{},"menu_blocked":{},"original_protected":{},"original_tutorials":{},"original_right":{},"original_left":{}}})",
            ::GetCurrentProcessId(), id, command, ok, ready, RE::PlayerCharacter::IsGodMode(),
            tutorials && !tutorials->GetBool(), ready && player->GetEquippedObject(false) == Sword(),
            ready && !player->GetEquippedObject(true), ready && player->GetEquippedObject(true) == Flames(),
            ready && player->IsInCombat(), camera && camera->IsInThirdPerson(), camera && camera->IsInFirstPerson(),
            ready && player->IsWeaponDrawn(), ready && player->IsSprinting(), ready && player->IsBlocking(),
            ready && Flames() && player->IsCasting(Flames()), ready ? static_cast<int>(player->GetAttackState()) : 0,
            std::isfinite(pitch) ? pitch : 0.0f, aimActor, crosshair != nullptr, StandardBindings(),
            original.equipmentRestored, !original.captured,
            ui && (ui->GameIsPaused() || ui->IsMenuOpen(RE::MessageBoxMenu::MENU_NAME) || ui->IsMenuOpen(RE::Console::MENU_NAME)),
            original.god, original.tutorials, original.right, original.left);
        return { id, command, body, ok, seen, queued, run };
    }
    void PostControl() {
        if (!taskInterface || requestPath.empty() || controlExpired.load()) return;
        {
            std::lock_guard<std::mutex> lock(controlResultMutex);
            if (completedControl) {
                pendingRequest = completedControl->id; pendingCommand = completedControl->command;
                pendingBody = completedControl->body; pendingOK = completedControl->ok;
                pendingRun = completedControl->run; completedControl.reset();
            }
        }
        std::error_code ec;
        if (!std::filesystem::is_regular_file(requestPath, ec) || std::filesystem::file_size(requestPath, ec) > 128) return;
        std::string id, command, extra;
        { std::ifstream input(requestPath); input >> id >> command >> extra; }
        if (id.size() != 32 || !extra.empty() || id.find_first_not_of("0123456789abcdef") != std::string::npos) return;
        if (command != "prepare" && command != "state" && command != "flames" &&
            command != "equipment_restore" && command != "restore") return;
        static std::string seenId;
        static Clock::time_point seenAt{};
        static Clock::time_point pendingNoticeAt{};
        if (id != seenId) {
            seenId = id; seenAt = Clock::now();
            SKSE::log::info("event=QA_CONTROL_REQUEST_SEEN request={} command={} tid={}", id, command, ::GetCurrentThreadId());
        }
        if (id == pendingRequest) { PublishControlReply(); return; }
        if (id == lastRequest) return;
        std::uint64_t generation = 0;
        std::string superseded;
        bool samePending = false;
        {
            std::lock_guard<std::mutex> lock(controlResultMutex);
            if (controlPending && controlQueuedId == id) samePending = true;
            else {
                if (controlPending) superseded = controlQueuedId;
                controlQueuedId = id;
                generation = ++controlGeneration;
                controlPending = true;
            }
        }
        if (samePending) {
            const auto now = Clock::now();
            if (now - pendingNoticeAt >= std::chrono::seconds(1)) {
                pendingNoticeAt = now;
                SKSE::log::info("event=QA_CONTROL_PENDING request={} seen_to_now_ms={} tid={}", id,
                                std::chrono::duration_cast<std::chrono::milliseconds>(now-seenAt).count(), ::GetCurrentThreadId());
            }
            return;
        }
        if (!superseded.empty())
            SKSE::log::info("event=QA_CONTROL_PENDING_SUPERSEDED request={} previous={} tid={}", id, superseded, ::GetCurrentThreadId());
        pendingRequest.clear(); pendingCommand.clear(); pendingBody.clear();
        const auto queued = Clock::now();
        SKSE::log::info("event=QA_CONTROL_TASK_QUEUED request={} seen_to_queue_ms={} tid={}", id,
                        std::chrono::duration_cast<std::chrono::milliseconds>(queued-seenAt).count(), ::GetCurrentThreadId());
        taskInterface->AddUITask([id, command, seen = seenAt, queued, generation] {
            const auto run = Clock::now();
            const auto tid = ::GetCurrentThreadId();
            SKSE::log::info("event=QA_CONTROL_TASK_RUN request={} queue_to_run_ms={} tid={} expected_tid={}", id,
                            std::chrono::duration_cast<std::chrono::milliseconds>(run-queued).count(), tid, uiThreadId.load());
            if (!VerifyUIThread("control")) {
                Log("QA_CONTROL_THREAD_UNVERIFIED");
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation == controlGeneration) controlPending = false;
                return;
            }
            {
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation != controlGeneration) {
                    SKSE::log::info("event=QA_CONTROL_TASK_SUPERSEDED request={} tid={}", id, ::GetCurrentThreadId());
                    return;
                }
            }
            try {
                auto result = BuildControlReply(id, command, seen, queued, run);
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation == controlGeneration) {
                    completedControl = std::move(result);
                    controlPending = false;
                }
            } catch (const std::exception& ex) {
                SKSE::log::error("event=QA_CONTROL_TASK_FAILED request={} error={} tid={}", id, ex.what(), tid);
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation == controlGeneration) controlPending = false;
            }
        });
    }

    void Stop(std::string_view reason)
    {
        phase.store(Phase::Failed);
        Log(reason);
    }

    void Poll();

    void PostPoll()
    {
        // Never call this from Poll(). Retry a dropped/stalled UI task at most
        // once per second. Older queued checks remain eligible: the UI drain
        // can own its queue lock while a replacement is waiting to enqueue.
        const auto current = phase.load();
        if (!taskInterface || current == Phase::Idle ||
            current == Phase::Done || current == Phase::Failed) {
            return;
        }
        std::uint64_t generation;
        {
            std::lock_guard<std::mutex> lock(pollMutex);
            const auto now = Clock::now();
            if (pollPending && now - pollQueuedAt < std::chrono::seconds(1)) return;
            pollPending = true; pollQueuedAt = now; generation = ++pollGeneration;
        }
        taskInterface->AddUITask([generation] {
            if (!VerifyUIThread("menu_poll")) {
                Stop("QA_MENU_NOT_READY ui_thread_mismatch");
                std::lock_guard<std::mutex> lock(pollMutex);
                if (generation == pollGeneration) pollPending = false;
                return;
            }
            Poll();
            std::lock_guard<std::mutex> lock(pollMutex);
            if (generation == pollGeneration) pollPending = false;
        });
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
                    // The external poster schedules the next check; never
                    // enqueue back into the UI queue from its event callback.
                }
            }
            return RE::BSEventNotifyControl::kContinue;
        }
    };
    MenuSignal menuSignal;

    void StartClockPoster()
    {
        // The poster reads requests and publishes replies without touching game
        // objects. UI work is queued from outside the draining UI callback.
        const auto stopAt = Clock::now() + std::chrono::seconds(900);
        std::thread poster([stopAt] {
            while (Clock::now() < stopAt) {
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
                const auto current = phase.load();
                PostControl();
                if (current != Phase::Done && current != Phase::Failed) PostPoll();
            }
            controlExpired.store(true);
            taskInterface->AddUITask([] {
                if (VerifyUIThread("expiry_restore"))
                    RestoreAll();
                else Log("QA_CONTROL_THREAD_UNVERIFIED");
                Log("QA_NATIVE_SESSION_EXPIRED");
            });
        });
        poster.detach();
        Log("QA_CLOCK_POSTER_STARTED");
    }

    void SubmitOnUI()
    {
        if (!VerifyUIThread("console_submit")) {
            Stop("QA_CONSOLE_NOT_READY ui_thread_mismatch");
            return;
        }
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
                    Log("QA_SUBMIT_UI_TASK_EXECUTING");
                    SubmitOnUI();  // Poll is already on the verified UI thread.
                }
            }
        }
        // Return to the UI queue. The event sink / independent clock poster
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
        if (auto directory = SKSE::log::log_directory()) {
            const auto prefix = "ModOpsQACoc-" + std::to_string(::GetCurrentProcessId());
            requestPath = *directory / (prefix + ".request");
            replyPath = *directory / (prefix + ".reply");
            std::error_code ec;
            std::filesystem::remove(requestPath, ec);
            std::filesystem::remove(replyPath, ec);
        }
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
