// ModOpsQACoc: VERIFY-only, main/UI-task-safe successor to CocOnLoad.
// Concept based on Dylbill-Iroh/Skyrim_CocOnLoad @ 7b27b1c44659d5e67e94e733d0800eda02b6ac49.
// Copyright (C) 2026 Dragon Break Workshop contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <Windows.h>
#include <Psapi.h>

#include <algorithm>
#include <atomic>
#include <array>
#include <bit>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <vector>

namespace
{
    using Clock = std::chrono::steady_clock;
    constexpr auto kTimeout = std::chrono::seconds(180);
    constexpr auto kMenuSettle = std::chrono::milliseconds(2500);  // console held back after the menu renders
    constexpr auto kCommand = "coc riverwood";
    // Fixed QA spot on the open Riverwood road (Tamriel cell 4,-12): the road runs
    // west to east at y about -47080 (the cell centre lies on it); nothing stands within 200 units of the
    // line for 400 units west of the spot, so the zoomed-out camera has a clear view.
    // Skyrim heading 0 = north, pi/2 = east: the player faces east along the road. (T42 tried west,
    // 3*pi/2, and put the camera inside a pine: six judged groups failed; T43 restores pi/2 and adds
    // the camera_los / yaw_step line-of-sight guard below.)
    constexpr float kSpotX = 18450.0f, kSpotY = -47085.0f, kSpotZ = -100.0f;
    constexpr float kSpotYaw = 1.5707964f;
    constexpr float kSpotMaxSourceDistance = 3000.0f;
    // QA-only third-person framing: the farthest zoom offset (the vanilla wheel clamps at 1.0),
    // pinned on both the target and the current value and read back in every state reply.
    constexpr float kFrameZoom = 1.0f;
    // Camera line-of-sight guard (T43): the camera must see the player's head and feet. A hit that stops
    // the ray more than kLosMargin units before its end is an obstruction; the last units are the
    // player's own capsule and never count. yaw_step rotates the player by kYawStep (30 degrees).
    constexpr float kLosMargin = 40.0f, kYawStep = 0.5235988f, kFeetLift = 12.0f, kHeadFallback = 110.0f;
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
    bool controlPending = false;  // protected by controlResultMutex
    std::uint64_t controlGeneration = 0, controlClaimed = 0;
    std::string controlQueuedId;
    std::atomic<bool> controlExpired{ false };
    std::filesystem::path requestPath, replyPath, inputTracePath;
    std::string lastRequest;
    std::string pendingRequest, pendingCommand, pendingBody;
    bool pendingOK = false;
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
        std::int32_t swordCount = 0, bowCount = 0, arrowCount = 0, bookCount = 0;
        bool addedBow = false, addedArrows = false, addedBook = false;
        bool knowsHealing = false;
        RE::FormID originalAmmo = 0;
        bool knowsShout = false, addedShout = false, addedShield = false;
        RE::FormID shout = 0;
        std::int32_t shieldCount = 0;
        std::int32_t greatswordCount = 0;
        bool addedGreatsword = false, wordUnlocked = false;
    } original;
    // Native weapon draw: the Flames equip sheathes the hands ~0.3 s later and a simulated R is then ignored.
    Clock::time_point drawUntil{};
    bool drawUntilDrawn = false;
    struct OriginalZoom { bool captured = false; float target = 0.0f, current = 0.0f; } originalZoom;
    // The vanilla courier force-greets about 80 s into every session; its Dialogue Menu disables controls mid-QA.
    constexpr RE::FormID kCourierRef = 0x39FB7;
    bool courierDisabled = false;
    bool courierQuietActive = false;
    // L3 stability pass: tcl (collision) and speedmult 250, both restored by l3_fly_off and RestoreAll.
    struct L3State { bool fly = false; float speed = 0.0f; } l3;
    // Vista perf sample: the sky's current weather held with ForceWeather and the game hour set to noon.
    std::atomic<bool> vistaLocked{ false };
    bool qaActivateIssued = false;
    RE::FormID qaBookRef = 0;
    bool bookBaseFormTried = false;

    void Log(std::string_view event)
    {
        // SKSE's log pattern includes full wall-clock date/time and task thread id.
        SKSE::log::info("event={} tid={}", event, ::GetCurrentThreadId());
    }

    struct InputTraceRecord {
        std::uint32_t id = 0;
        DWORD tid = 0;
        float value = 0.0f, held = 0.0f;
        std::uint64_t epochMs = 0;
        std::array<char, 64> name{};
        bool nameTruncated = false;
    };
    std::atomic<bool> inputTraceEnabled{ false };
    std::atomic<bool> inputTraceSinkInstalled{ false };
    std::atomic<std::uint32_t> inputTraceDropped{ 0 };
    std::atomic<bool> inputTraceOverflowReported{ false };
    std::atomic<bool> inputTraceWriterStop{ false };
    std::atomic<unsigned> inputTraceSignals{ 0 };
    std::mutex inputTraceMutex, inputTraceLifecycleMutex;
    std::array<int, 256> inputTraceBuckets{};
    std::array<InputTraceRecord, 512> inputTraceBuffer{};
    std::size_t inputTraceHead = 0, inputTraceSize = 0;
    std::uint32_t inputTraceCount = 0;
    RE::BSInputDeviceManager* inputTraceManager = nullptr;

    class InputTraceSink final : public RE::BSTEventSink<RE::InputEvent*>
    {
    public:
        RE::BSEventNotifyControl ProcessEvent(RE::InputEvent* const* events,
            RE::BSTEventSource<RE::InputEvent*>*) override
        {
            if (!inputTraceEnabled.load() || !events) return RE::BSEventNotifyControl::kContinue;
            for (auto* event = *events; event; event = event->next) {
                if (event->GetDevice() != RE::INPUT_DEVICE::kKeyboard) continue;
                auto* button = event->AsButtonEvent();
                if (!button) continue;
                const auto id = button->GetIDCode();
                const auto value = button->Value();
                const auto held = button->HeldDuration();
                bool emit = false;
                {
                    // Never wait on input dispatch. Contention is evidence too.
                    std::unique_lock<std::mutex> lock(inputTraceMutex, std::try_to_lock);
                    if (!lock.owns_lock()) { inputTraceDropped.fetch_add(1); continue; }
                    if (!inputTraceEnabled.load()) break;
                    if (value <= 0.0f || held <= 0.0f || !std::isfinite(held) || id >= inputTraceBuckets.size()) {
                        emit = true;
                        if (id < inputTraceBuckets.size()) inputTraceBuckets[id] = -1;
                    } else {
                        const auto bucket = static_cast<int>(std::min(held, 3600.0f));
                        if (bucket > inputTraceBuckets[id]) { inputTraceBuckets[id] = bucket; emit = true; }
                    }
                    if (emit) {
                        if (inputTraceCount >= inputTraceBuffer.size() || inputTraceSize >= inputTraceBuffer.size()) {
                            inputTraceDropped.fetch_add(1);
                        } else {
                            auto& record = inputTraceBuffer[(inputTraceHead + inputTraceSize) % inputTraceBuffer.size()];
                            record = InputTraceRecord{};
                            record.id = id; record.value = value; record.held = held; record.tid = ::GetCurrentThreadId();
                            FILETIME stamp{};
                            ::GetSystemTimeAsFileTime(&stamp);
                            const auto ticks = (static_cast<std::uint64_t>(stamp.dwHighDateTime) << 32) | stamp.dwLowDateTime;
                            record.epochMs = ticks / 10000ULL - 11644473600000ULL;
                            const char* name = button->GetUserEvent().c_str();
                            std::size_t i = 0;
                            for (; i + 1 < record.name.size() && name[i]; ++i) record.name[i] = name[i];
                            record.nameTruncated = name[i] != '\0';
                            ++inputTraceSize; ++inputTraceCount;
                        }
                    }
                }
            }
            return RE::BSEventNotifyControl::kContinue;
        }
    };
    InputTraceSink inputTraceSink;

    void InstallInputTraceSink()
    {
        std::lock_guard<std::mutex> lifecycle(inputTraceLifecycleMutex);
        if (controlExpired.load()) return;
        if (inputTraceSinkInstalled.load()) return;
        if (auto* manager = RE::BSInputDeviceManager::GetSingleton()) {
            manager->AddEventSink(&inputTraceSink);
            inputTraceManager = manager;
            inputTraceSinkInstalled.store(true);
            inputTraceSignals.fetch_or(1);
        } else {
            inputTraceSignals.fetch_or(2);
        }
    }

    void StartInputTrace()
    {
        {
            std::lock_guard<std::mutex> lifecycle(inputTraceLifecycleMutex);
            if (controlExpired.load() || !inputTraceSinkInstalled.load()) return;
            std::lock_guard<std::mutex> lock(inputTraceMutex);
            inputTraceBuckets.fill(-1);
            inputTraceCount = 0;
            inputTraceOverflowReported.store(false);
            inputTraceEnabled.store(true);
        }
        inputTraceSignals.fetch_or(4);
    }

    void StopInputTrace()
    {
        bool hadTrace = false;
        {
            std::lock_guard<std::mutex> lifecycle(inputTraceLifecycleMutex);
            hadTrace = inputTraceEnabled.exchange(false);
            if (inputTraceSinkInstalled.exchange(false)) {
                if (inputTraceManager) inputTraceManager->RemoveEventSink(&inputTraceSink);
                inputTraceManager = nullptr;
                hadTrace = true;
            }
        }
        if (hadTrace) inputTraceSignals.fetch_or(8);
    }

    void DrainInputTrace(std::ostream& out)
    {
        // Only the dedicated trace writer calls this. File I/O never holds a
        // buffer or lifecycle lock and never shares the SKSE logger's lock.
        const auto signals = inputTraceSignals.exchange(0);
        if (signals & 1) out << "event=QA_INPUT_TRACE_SINK_INSTALLED\n";
        if (signals & 2) out << "event=QA_INPUT_TRACE_SINK_UNAVAILABLE\n";
        if (signals & 4) out << "event=QA_INPUT_TRACE_STARTED\n"
                             << "event=QA_SPRINT_TRACE running=ActorState1.running[bit7] sprinting=ActorState1.sprinting[bit8]\n";
        if (signals & 8) out << "event=QA_INPUT_TRACE_STOPPED\n";
        for (std::size_t i = 0; i < 512; ++i) {
            InputTraceRecord record;
            {
                std::lock_guard<std::mutex> lock(inputTraceMutex);
                if (!inputTraceSize) break;
                record = inputTraceBuffer[inputTraceHead];
                inputTraceHead = (inputTraceHead + 1) % inputTraceBuffer.size();
                --inputTraceSize;
            }
            out << "event=QA_INPUT_EVENT device=keyboard id_code=" << record.id
                << " user_event=[" << record.name.data() << "] name_truncated=" << record.nameTruncated
                << " value=" << record.value << " held_duration=" << record.held
                << " event_epoch_ms=" << record.epochMs << " tid=" << record.tid << '\n';
        }
        const auto dropped = inputTraceDropped.exchange(0);
        if (dropped && !inputTraceOverflowReported.exchange(true))
            out << "event=QA_INPUT_TRACE_OVERFLOW dropped_at_least=" << dropped << '\n';
        out.flush();
    }

    void StartInputTraceWriter()
    {
        const auto path = inputTracePath;
        std::thread writer([path] {
            std::ofstream out(path, std::ios::out | std::ios::trunc);
            while (!inputTraceWriterStop.load()) {
                DrainInputTrace(out);
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
            }
            DrainInputTrace(out);
        });
        writer.detach();  // never joined by control or expiry
    }

    // Player and UI game objects are touched only by SKSE tasks.
    // The PID-scoped, nonce-correlated local protocol has no arbitrary console
    // command, form id, path, actor or world-edit argument.
    auto* Sword() { return RE::TESForm::LookupByID<RE::TESObjectWEAP>(0x12EB7); }
    auto* Flames() { return RE::TESForm::LookupByID<RE::SpellItem>(0x12FCD); }
    auto* Healing() { return RE::TESForm::LookupByID<RE::SpellItem>(0x12FCC); }
    auto* LongBow() { return RE::TESForm::LookupByID<RE::TESObjectWEAP>(0x3B562); }
    auto* IronArrow() { return RE::TESForm::LookupByID<RE::TESAmmo>(0x1397D); }
    auto* QABook() { return RE::TESForm::LookupByID<RE::TESObjectBOOK>(0xF86FE); }
    auto* QAShout() { return RE::TESForm::LookupByID<RE::TESShout>(0x13E07); }   // Unrelenting Force
    auto* QAShield() { return RE::TESForm::LookupByID<RE::TESObjectARMO>(0x12EB6); }  // Iron Shield
    auto* Greatsword() { return RE::TESForm::LookupByID<RE::TESObjectWEAP>(0x1359D); }  // IronGreatsword (combat QA two-hander)
    // The equipped power. HighProcessData::currentShout only names the shout being cast right now.
    RE::TESForm*& SelectedPower(RE::PlayerCharacter* player) { return player->GetActorRuntimeData().selectedPower; }
    RE::FormID SelectedPowerID(RE::PlayerCharacter* player) { return SelectedPower(player) ? SelectedPower(player)->GetFormID() : 0; }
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
    std::int32_t QAItemCount(RE::PlayerCharacter* player, RE::TESBoundObject* item) {
        if (!item) return -1;
        const auto counts = player->GetInventoryCounts();
        const auto found = counts.find(item);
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
    // ---- Combat QA (T8a): fixed, argument-free commands -----------------------------------------
    // One hostile low-level dummy, one horse, the face close-up framing and the frame-time sampler.
    // Base forms are vanilla Skyrim.esm records (load index 0, so the IDs are plain): they are the
    // only things that can be spawned; the protocol still takes no form id, path or actor argument.
    constexpr RE::FormID kBanditBase = 0x1BCD8;   // EncBandit01Melee1HNordM (level-scaled, lowest bandit tier)
    constexpr RE::FormID kHorseBase = 0x23AB2;    // EncHorseSaddledBrown
    constexpr RE::FormID kAlvorRef = 0x13482;     // AlvorREF (NPC_ 0x13475)
    constexpr RE::FormID kSigridRef = 0x13483;    // SigridREF (NPC_ 0x13476)
    constexpr RE::FormID kZaynabiRef = 0x74348;   // Zaynabi, a Khajiit woman (persistent caravan reference)
    constexpr float kDummyDistance = 90.0f;       // melee reach in front of the QA player
    constexpr float kHorseDistance = 200.0f;
    constexpr float kFaceDistance = 90.0f;        // eye-to-face distance of the close-up
    constexpr float kFaceKeepDistance = 160.0f;   // same limit as the Python face_framed check
    constexpr float kTwoPi = 6.2831853f;
    constexpr RE::FormID kKillMoveRandomGlobal = 0x0005159D;   // KillMoveRandom TESGlobal (Skyrim.esm)
    constexpr RE::FormID kKillMoveGlobal = 0x00100F19;         // KillMove TESGlobal (Skyrim.esm)
    constexpr const char* kTdmLockVariable = "TDM_TargetLock";   // graph variable written by TrueDirectionalMovement
    constexpr const char* kTkDodgingVariable = "bIsDodging";     // graph variable of TK Dodge RE Addon
    RE::ActorHandle dummyHandle, horseHandle, faceFrozenHandle;
    constexpr RE::FormID kBanditFaction = 0x1BCC0, kPlayerEnemyFaction = 0x1DD0F;   // WEPlayerEnemy: hostile to the player only
    bool dummyFactionsOk = false;
    std::vector<RE::FormID> ambientAggressors;   // non-dummy actors calmed by combat_quiet
    // Last combat_quiet / RestoreEquipment diagnostics, appended to every reply.
    std::int32_t quietAffected = -1, quietCandidates = 0;
    bool quietPlayerStill = false;
    std::string restoreFailedTerms = "[]";
    bool dummyAiHeld = false, dummyEngaged = false, dummyFrozenForFace = false, faceCameraActive = false, combatNoTgm = false;
    RE::NiPoint3 faceSavedPos{}, faceSavedAng{};
    bool faceSavedValid = false, faceSheathed = false;
    Clock::time_point faceMovedAt{};
    struct KillMoveState {
        bool active = false, hasRandom = false, hasEnable = false, hasVats = false, vats = false;
        float random = 50.0f, enableVal = 1.0f;
    } killMoveState;
    RE::FormID dummySinkFor = 0;
    std::atomic<std::uint32_t> tkDodgeEvents{ 0 }, dummyStaggerEvents{ 0 }, attackEvents{ 0 }, powerAttackEvents{ 0 }, killMoveEvents{ 0 }, bowFireEvents{ 0 }, jumpEvents{ 0 };
    std::atomic<std::int64_t> lastAttackEventMs{ -1 }, lastKillMoveStartMs{ -1 };   // steady-clock ms of newest graph events
    std::atomic<bool> dummyStaggerLatched{ false };
    std::mutex lastEventMutex;
    std::string lastGraphEvent;

    RE::Actor* ActorFromHandle(const RE::ActorHandle& handle) {
        auto pointer = handle.get();
        return pointer ? pointer.get() : nullptr;
    }
    bool ActorUsable(RE::Actor* actor) { return actor && !actor->IsDeleted() && !actor->IsDisabled(); }
    float Finite(float value) { return std::isfinite(value) ? value : 0.0f; }
    RE::NiPoint3 AheadOf(RE::Actor* actor, float distance) {
        const float yaw = actor->GetAngleZ();
        return RE::NiPoint3(actor->GetPositionX() + std::sin(yaw) * distance,
                            actor->GetPositionY() + std::cos(yaw) * distance, actor->GetPositionZ() + 5.0f);
    }
    float HeadingTo(const RE::NiPoint3& from, const RE::NiPoint3& to) {
        float yaw = std::atan2(to.x - from.x, to.y - from.y);  // Skyrim heading: 0 = north (+y), pi/2 = east (+x)
        if (yaw < 0.0f) yaw += kTwoPi;
        return yaw;
    }
    // Graph events: the player sink counts TK Dodge events, the dummy sink counts stagger events.
    class GraphEventSink final : public RE::BSTEventSink<RE::BSAnimationGraphEvent>
    {
    public:
        explicit GraphEventSink(bool forPlayer) : player(forPlayer) {}
        RE::BSEventNotifyControl ProcessEvent(const RE::BSAnimationGraphEvent* event,
            RE::BSTEventSource<RE::BSAnimationGraphEvent>*) override
        {
            const char* raw = event ? event->tag.c_str() : nullptr;
            if (!raw) return RE::BSEventNotifyControl::kContinue;
            std::string tag(raw);
            if (tag.size() > 64) tag.resize(64);
            std::string lower = tag;
            for (auto& c : lower) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
            if (player) {
                if (lower.rfind("tkdr_dodgestart", 0) == 0 || lower.rfind("tkdodge", 0) == 0) tkDodgeEvents.fetch_add(1);
                if (lower.find("killmovestart") != std::string::npos || lower.find("pairedkillmove") != std::string::npos) {
                    killMoveEvents.fetch_add(1);
                    lastKillMoveStartMs.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now().time_since_epoch()).count());
                }
                if (lower.find("bowfire") != std::string::npos || lower.find("arrowrelease") != std::string::npos) bowFireEvents.fetch_add(1);
                if (lower == "jumpup") jumpEvents.fetch_add(1);
                // Action QA attack evidence: swing, hit-frame and stop events (vanilla and BFCO names).
                if (lower.find("weaponswing") != std::string::npos || lower.find("weaponleftswing") != std::string::npos ||
                    lower.find("hitframe") != std::string::npos || lower.find("attackstop") != std::string::npos ||
                    lower.find("attackstart") != std::string::npos || lower.find("attackpower") != std::string::npos) {
                    attackEvents.fetch_add(1);
                    if (lower.find("power") != std::string::npos) powerAttackEvents.fetch_add(1);
                    lastAttackEventMs.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now().time_since_epoch()).count());
                }
                std::unique_lock<std::mutex> lock(lastEventMutex, std::try_to_lock);
                if (lock.owns_lock()) {
                    lastGraphEvent.clear();
                    for (char c : tag) if (std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '.') lastGraphEvent.push_back(c);
                }
            } else if (lower.find("stagger") != std::string::npos) {
                dummyStaggerEvents.fetch_add(1);
            }
            return RE::BSEventNotifyControl::kContinue;
        }
    private:
        bool player;
    };
    GraphEventSink playerGraphSink{ true }, dummyGraphSink{ false };
    bool playerGraphSinkInstalled = false;
    int dodgeNotifyResult = -1;   // -1 never sent, 0 refused, 1 accepted (NotifyAnimationGraph return value)
    constexpr const char* kTkDodgeEvent = "TKDodgeBack";   // sDefaultDodgeEvent of tk-dodge.toml
    void InstallPlayerGraphSink(RE::PlayerCharacter* player) {
        if (playerGraphSinkInstalled || !player) return;
        playerGraphSinkInstalled = player->AddAnimationGraphEventSink(&playerGraphSink);
        Log(playerGraphSinkInstalled ? "QA_COMBAT_PLAYER_GRAPH_SINK" : "QA_COMBAT_PLAYER_GRAPH_SINK_FAILED");
    }

    bool IsQaProtected() {
        return RE::PlayerCharacter::IsGodMode() || (original.captured && !original.restoreRequested && combatNoTgm);
    }
    void TopUpPlayerVitals(RE::PlayerCharacter* player) {
        if (!player) return;
        if (auto* owner = player->AsActorValueOwner()) {
            for (auto av : { RE::ActorValue::kHealth, RE::ActorValue::kStamina }) {
                const float missing = player->GetActorValueMax(av) - owner->GetActorValue(av);
                if (std::isfinite(missing) && missing > 0.0f) owner->RestoreActorValue(av, missing);
            }
        }
    }
    void ConfigureActiveDummy(RE::Actor* dummy, bool aggressive) {
        if (!ActorUsable(dummy)) return;
        if (auto* owner = dummy->AsActorValueOwner()) {
            owner->SetActorValue(RE::ActorValue::kAggression, aggressive ? 1.0f : 0.0f);
            owner->SetActorValue(RE::ActorValue::kAssistance, 0.0f);
            owner->SetActorValue(RE::ActorValue::kSpeedMult, 0.0f);   // pinned: it turns and swings but never walks off
            owner->SetActorValue(RE::ActorValue::kConfidence, 4.0f);
            owner->SetActorValue(RE::ActorValue::kAttackDamageMult, 0.0f);
            owner->SetActorValue(RE::ActorValue::kUnarmedDamage, 0.0f);
            owner->SetActorValue(RE::ActorValue::kCombatHealthRegenMultiply, 0.0f);
        }
    }
    RE::TESGlobal* KillMoveRandomGlobal() {
        return RE::TESForm::LookupByID<RE::TESGlobal>(kKillMoveRandomGlobal);
    }
    RE::TESGlobal* KillMoveGlobal() {
        return RE::TESForm::LookupByID<RE::TESGlobal>(kKillMoveGlobal);
    }
    RE::Setting* VatsDisableSetting() {
        if (auto* ini = RE::INISettingCollection::GetSingleton())
            if (auto* s = ini->GetSetting("bVATSDisable:VATS")) return s;
        auto* pref = RE::INIPrefSettingCollection::GetSingleton();
        return pref ? pref->GetSetting("bVATSDisable:VATS") : nullptr;
    }
    bool PrepKillMove(RE::PlayerCharacter* player) {
        auto* km = KillMoveRandomGlobal();
        if (!km || !player) return false;
        auto* ke = KillMoveGlobal();
        if (!killMoveState.active) {
            killMoveState.random = km->value;
            killMoveState.hasRandom = true;
            if (ke) {
                killMoveState.enableVal = ke->value;
                killMoveState.hasEnable = true;
            }
            if (auto* vd = VatsDisableSetting()) {
                killMoveState.vats = vd->GetBool();
                killMoveState.hasVats = true;
            }
            killMoveState.active = true;
        }
        km->value = 100.0f;
        if (ke) ke->value = 1.0f;
        if (killMoveState.hasVats)
            if (auto* vd = VatsDisableSetting()) vd->SetBool(false);
        combatNoTgm = true;
        SetVerifiedGodMode(player, false);
        TopUpPlayerVitals(player);
        if (auto* dummy = ActorFromHandle(dummyHandle); ActorUsable(dummy) && dummy->Is3DLoaded() && !dummy->IsDead()) {
            ConfigureActiveDummy(dummy, true);
            dummy->EnableAI(true);
            dummyFrozenForFace = false;
            if (!dummy->IsInCombat()) dummy->StartCombat(player);
        }
        Log("QA_COMBAT_KILLMOVE_PREPPED");
        return std::fabs(km->value - 100.0f) < 0.01f;
    }
    bool RestoreKillMove(RE::PlayerCharacter* player) {
        bool ok = true;
        if (killMoveState.active) {
            if (killMoveState.hasRandom) {
                if (auto* km = KillMoveRandomGlobal()) {
                    km->value = killMoveState.random;
                    ok = std::fabs(km->value - killMoveState.random) < 0.01f;
                } else ok = false;
            }
            if (killMoveState.hasEnable) {
                if (auto* ke = KillMoveGlobal()) {
                    ke->value = killMoveState.enableVal;
                    ok = std::fabs(ke->value - killMoveState.enableVal) < 0.01f && ok;
                } else ok = false;
            }
            if (killMoveState.hasVats)
                if (auto* vd = VatsDisableSetting()) vd->SetBool(killMoveState.vats);
            if (ok) killMoveState = KillMoveState{};
        }
        if (original.captured && !original.restoreRequested && player) {
            combatNoTgm = false;
            ok = SetVerifiedGodMode(player, true) && ok;
        }
        Log(ok ? "QA_COMBAT_KILLMOVE_RESTORED" : "QA_COMBAT_KILLMOVE_RESTORE_UNVERIFIED");
        return ok;
    }
    bool CombatActorsPresent() {
        return ActorUsable(ActorFromHandle(dummyHandle)) || ActorUsable(ActorFromHandle(horseHandle));
    }
    void RemoveActor(RE::ActorHandle& handle) {
        if (auto* actor = ActorFromHandle(handle)) {
            if (dummySinkFor != 0 && dummySinkFor == actor->GetFormID()) {
                if (!actor->IsDeleted()) actor->RemoveAnimationGraphEventSink(&dummyGraphSink);
                dummySinkFor = 0;
            }
            actor->Disable();
            actor->SetDelete(true);
        }
        handle = RE::ActorHandle();
    }
    void ReleaseFrozenFaceActor() {
        if (auto* frozen = ActorFromHandle(faceFrozenHandle); ActorUsable(frozen)) frozen->EnableAI(true);
        faceFrozenHandle = RE::ActorHandle();
    }
    // Remove the dummy and the horse. A mounted horse is left alone (the caller must dismount first).
    void CleanupCombatActors(RE::PlayerCharacter* player) {
        ReleaseFrozenFaceActor();
        RemoveActor(dummyHandle);
        dummyAiHeld = dummyEngaged = dummyFrozenForFace = false;
        if (ActorFromHandle(horseHandle) && player && player->IsOnMount()) {
            Log("QA_COMBAT_HORSE_KEPT_WHILE_MOUNTED");
        } else {
            RemoveActor(horseHandle);
        }
        if (!killMoveState.active && original.captured && !original.restoreRequested && player) {
            combatNoTgm = false;
            SetVerifiedGodMode(player, true);
        }
        Log("QA_COMBAT_ACTORS_REMOVED");
    }
    // Hostile to the player alone: no bandit camp or guard joins the fight.
    bool IsolateDummyFactions(RE::Actor* dummy) {
        auto* bandits = RE::TESForm::LookupByID<RE::TESFaction>(kBanditFaction);
        auto* enemy = RE::TESForm::LookupByID<RE::TESFaction>(kPlayerEnemyFaction);
        if (!bandits || !enemy) return false;
        dummy->RemoveFromFaction(bandits);
        dummy->AddToFaction(enemy, 0);
        // Base ranks are visited first, then this reference's changes: the last rank seen is the effective one.
        int banditRank = -1, enemyRank = -1;
        dummy->VisitFactions([&](RE::TESFaction* faction, std::int8_t rank) {
            if (faction == bandits) banditRank = rank;
            if (faction == enemy) enemyRank = rank;
            return false;
        });
        return banditRank < 0 && enemyRank >= 0;
    }
    bool SpawnDummy(RE::PlayerCharacter* player) {
        auto* base = RE::TESForm::LookupByID<RE::TESBoundObject>(kBanditBase);
        if (!base) return false;
        auto* dummy = ActorFromHandle(dummyHandle);
        if (!ActorUsable(dummy)) {
            auto placed = player->PlaceObjectAtMe(base, false);
            dummy = placed ? placed->As<RE::Actor>() : nullptr;
            if (!dummy) return false;
            dummyHandle = dummy->GetHandle();
            dummyAiHeld = dummyEngaged = dummyFrozenForFace = false;
            dummyStaggerLatched.store(false);
            ConfigureActiveDummy(dummy, false);
            dummyFactionsOk = IsolateDummyFactions(dummy);
            Log(dummyFactionsOk ? "QA_COMBAT_DUMMY_FACTIONS_VERIFIED" : "QA_COMBAT_DUMMY_FACTIONS_UNVERIFIED");
            Log("QA_COMBAT_DUMMY_PLACED");
        }
        if (dummySinkFor != dummy->GetFormID() && dummy->AddAnimationGraphEventSink(&dummyGraphSink)) {
            dummySinkFor = dummy->GetFormID();
            Log("QA_COMBAT_DUMMY_GRAPH_SINK");
        }
        ConfigureActiveDummy(dummy, dummyEngaged);
        if (!dummyAiHeld && !dummy->IsDead()) {
            const auto ahead = AheadOf(player, kDummyDistance);
            dummy->SetPosition(RE::NiPoint3(ahead.x, ahead.y, player->GetPositionZ()), true);
            dummy->SetAngle(RE::NiPoint3(0.0f, 0.0f, HeadingTo(dummy->GetPosition(), player->GetPosition())));
            if (dummy->Is3DLoaded()) {   // keep active AI on flat road so Precision & paired killmoves work natively
                if (!dummyFrozenForFace) dummy->EnableAI(true);
                if (dummyEngaged && !dummy->IsDead() && !dummy->IsInCombat()) dummy->StartCombat(player);
                dummyAiHeld = true;
                Log("QA_COMBAT_DUMMY_AI_ACTIVE");
            }
        }
        return true;
    }
    bool EngageDummy(RE::PlayerCharacter* player) {
        auto* dummy = ActorFromHandle(dummyHandle);
        if (!player || !ActorUsable(dummy) || !dummy->Is3DLoaded() || dummy->IsDead()) return false;
        combatNoTgm = true;
        SetVerifiedGodMode(player, false);
        TopUpPlayerVitals(player);
        const float dx = dummy->GetPositionX() - player->GetPositionX();
        const float dy = dummy->GetPositionY() - player->GetPositionY();
        const float distSq = dx * dx + dy * dy;
        constexpr float kMaxDist = 125.0f;
        constexpr float kMinDist = 45.0f;
        if (distSq > kMaxDist * kMaxDist || distSq < kMinDist * kMinDist) {
            const auto ahead = AheadOf(player, kDummyDistance);
            dummy->SetPosition(RE::NiPoint3(ahead.x, ahead.y, player->GetPositionZ()), true);
            dummy->SetAngle(RE::NiPoint3(0.0f, 0.0f, HeadingTo(dummy->GetPosition(), player->GetPosition())));
            Log("QA_COMBAT_DUMMY_REPOSITIONED");
        }
        dummyEngaged = true;
        dummyFrozenForFace = false;
        ConfigureActiveDummy(dummy, true);
        dummy->EnableAI(true);
        dummy->StartCombat(player);
        Log("QA_COMBAT_DUMMY_ENGAGED");
        return true;
    }
    bool HealDummy() {
        auto* dummy = ActorFromHandle(dummyHandle);
        if (!ActorUsable(dummy) || dummy->IsDead()) return false;
        auto* owner = dummy->AsActorValueOwner();
        const float missing = dummy->GetActorValueMax(RE::ActorValue::kHealth) - owner->GetActorValue(RE::ActorValue::kHealth);
        if (missing > 0.0f) owner->RestoreActorValue(RE::ActorValue::kHealth, missing);
        dummyStaggerLatched.store(false);
        return true;
    }
    bool DummyToOneHealth() {
        auto* dummy = ActorFromHandle(dummyHandle);
        if (!ActorUsable(dummy) || dummy->IsDead()) return false;
        if (auto* player = RE::PlayerCharacter::GetSingleton(); player && dummy->GetDistance(player) > 100.0f) {
            const auto ahead = AheadOf(player, 85.0f);
            dummy->SetPosition(RE::NiPoint3(ahead.x, ahead.y, player->GetPositionZ()), true);
            dummy->SetAngle(RE::NiPoint3(0.0f, 0.0f, HeadingTo(dummy->GetPosition(), player->GetPosition())));
        }
        auto* owner = dummy->AsActorValueOwner();
        const float health = owner->GetActorValue(RE::ActorValue::kHealth);
        if (health > 1.0f) owner->DamageActorValue(RE::ActorValue::kHealth, health - 1.0f);
        Log("QA_COMBAT_DUMMY_ONE_HEALTH");
        return true;
    }
    bool SpawnHorse(RE::PlayerCharacter* player) {
        auto* base = RE::TESForm::LookupByID<RE::TESBoundObject>(kHorseBase);
        if (!base) return false;
        auto* horse = ActorFromHandle(horseHandle);
        if (!ActorUsable(horse)) {
            auto placed = player->PlaceObjectAtMe(base, false);
            horse = placed ? placed->As<RE::Actor>() : nullptr;
            if (!horse) return false;
            horseHandle = horse->GetHandle();
            horse->SetPosition(AheadOf(player, kHorseDistance), true);
            Log("QA_COMBAT_HORSE_PLACED");
        }
        return true;
    }
    bool MountHorse(RE::PlayerCharacter* player) {
        auto* horse = ActorFromHandle(horseHandle);
        if (!ActorUsable(horse) || !horse->Is3DLoaded() || player->IsOnMount()) return false;
        if (auto* pl = RE::ProcessLists::GetSingleton()) {
            pl->StopCombatAndAlarmOnActor(player, false);
            pl->StopCombatAndAlarmOnActor(horse, false);
        }
        player->StopCombat();
        horse->StopCombat();
        const bool issued = horse->ActivateRef(player, 0, nullptr, 1, false);
        Log(issued ? "QA_COMBAT_MOUNT_REQUESTED" : "QA_COMBAT_MOUNT_REFUSED");
        if (!issued)
            SKSE::log::info("event=QA_COMBAT_MOUNT_REFUSED_STATE horse_dead={} horse_in_combat={} horse_hostile={} "
                            "horse_ai={} horse_z={:.0f} player_z={:.0f} distance={:.0f} same_cell={} "
                            "player_killmove={} player_in_combat={} tid={}",
                            horse->IsDead(), horse->IsInCombat(), horse->IsHostileToActor(player),
                            horse->IsAIEnabled(), horse->GetPositionZ(), player->GetPositionZ(),
                            horse->GetDistance(player), horse->GetParentCell() == player->GetParentCell(),
                            player->IsInKillMove(), player->IsInCombat(), ::GetCurrentThreadId());
        return issued;
    }
    int RightWeaponType(RE::PlayerCharacter* player) {
        auto* form = player->GetEquippedObject(false);
        auto* weapon = form ? form->As<RE::TESObjectWEAP>() : nullptr;
        return weapon ? static_cast<int>(weapon->GetWeaponType()) : -1;
    }
    // Face close-up: the subject (dummy, Alvor, Sigrid, Zaynabi) is brought to the fixed spot ahead of the player when
    // it is not already loaded in the player's cell, then the player is moved to kFaceDistance in front of
    // its face, turned to it, and the camera is forced to first person. Returns true only once framed.
    RE::Actor* FaceSubject(int which) {
        if (which == 0) return ActorFromHandle(dummyHandle);
        auto* ref = RE::TESForm::LookupByID<RE::TESObjectREFR>(which == 1 ? kAlvorRef : which == 2 ? kSigridRef : kZaynabiRef);
        return ref ? ref->As<RE::Actor>() : nullptr;
    }
    float faceDistanceNow = 0.0f;
    float faceHeadX = -1.0f, faceHeadY = -1.0f, faceNeckX = -1.0f, faceNeckY = -1.0f;
    bool faceInView = false;
    bool hudFrozenByQa = false, hudMenusHiddenByQa = false, lastHudCamValid = false;
    RE::NiPoint3 lastHudCamPos{ 0.0f, 0.0f, 0.0f };
    float hudCamDelta = 999.0f;
    bool faceSubjectLoaded = false;
    RE::FormID faceMovedFor = 0, faceFramedFor = 0;   // cleared by EndFaceCamera
    void ProjectFaceBones(RE::Actor* subject) {
        faceHeadX = faceHeadY = faceNeckX = faceNeckY = -1.0f;
        faceInView = false;
        auto* root3d = subject ? subject->Get3D() : nullptr;
        auto* cam = RE::Main::WorldRootCamera();
        if (!root3d || !cam) return;
        static const RE::BSFixedString kHeadBone("NPC Head [Head]");
        static const RE::BSFixedString kNeckBone("NPC Neck [Neck]");
        auto* head = root3d->GetObjectByName(kHeadBone);
        auto* neck = root3d->GetObjectByName(kNeckBone);
        if (!head || !neck) return;
        float hx = -1.0f, hy = -1.0f, hz = -1.0f, nx = -1.0f, ny = -1.0f, nz = -1.0f;
        const bool hOk = cam->WorldPtToScreenPt3(head->world.translate, hx, hy, hz, 1e-5f);
        const bool nOk = cam->WorldPtToScreenPt3(neck->world.translate, nx, ny, nz, 1e-5f);
        if (hOk && std::isfinite(hx) && std::isfinite(hy)) { faceHeadX = hx; faceHeadY = hy; }
        if (nOk && std::isfinite(nx) && std::isfinite(ny)) { faceNeckX = nx; faceNeckY = ny; }
        faceInView = hOk && nOk && hx >= 0.0f && hx <= 1.0f && hy >= 0.0f && hy <= 1.0f && hz > 0.0f && hz < 1.0f;
    }
    void UpdateHudCamDelta() {
        auto* camera = RE::PlayerCamera::GetSingleton();
        if (!camera || !camera->cameraRoot) { hudCamDelta = 999.0f; return; }
        const RE::NiPoint3 cur = camera->cameraRoot->world.translate;
        hudCamDelta = lastHudCamValid ? Finite(cur.GetDistance(lastHudCamPos)) : 999.0f;
        lastHudCamPos = cur;
        lastHudCamValid = true;
    }
    bool IsMarkerErrorName(const char* text) {
        if (!text || !*text) return false;
        std::string low;
        for (const char* p = text; *p && low.size() < 260; ++p)
            low.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(*p))));
        return low.find("marker_error.nif") != std::string::npos || low.find("marker_error") != std::string::npos;
    }
    bool FrameFace(RE::PlayerCharacter* player, int which) {
        auto* subject = FaceSubject(which);
        faceSubjectLoaded = false;
        if (!subject || subject->IsDeleted()) return false;
        if (which != 0 && (subject->IsDisabled() || !subject->Is3DLoaded() ||
                           subject->GetParentCell() != player->GetParentCell())) {
            if (faceMovedFor != subject->GetFormID()) {
                subject->MoveTo(player);   // bring the villager to the QA spot once; 3D loads on later frames
                faceMovedFor = subject->GetFormID(); faceMovedAt = Clock::now();
                Log("QA_FACE_NPC_MOVED_TO_SPOT");
                return false;
            }
            if (subject->IsDisabled()) return false;
        }
        // Fresh 3D needs a moment of live animation before it is frozen, or the face shot shows a bind pose.
        if (!subject->Is3DLoaded() || (faceMovedFor == subject->GetFormID() && Clock::now() - faceMovedAt < std::chrono::milliseconds(1500)))
            return false;
        faceSubjectLoaded = true;
        if (auto* hands = player->AsActorState(); hands->IsWeaponDrawn()) {   // a raised weapon covers the face
            if (hands->GetWeaponState() == RE::WEAPON_STATE::kDrawn) player->DrawWeaponMagicHands(false);
            drawUntil = Clock::time_point{}; faceSheathed = true;
            return false;
        }
        if (faceFramedFor == subject->GetFormID() && faceCameraActive && faceSavedValid) {
            // Already framed: read back only, so repeated requests never snap the actors again.
            const float now = player->GetPosition().GetDistance(subject->GetPosition());
            if (std::isfinite(now) && now <= kFaceKeepDistance) {
                if (auto* camera = RE::PlayerCamera::GetSingleton(); camera && !camera->IsInFirstPerson()) camera->ForceFirstPerson();
                faceDistanceNow = now;
                ProjectFaceBones(subject);
                return true;
            }
        }
        if (!faceSavedValid) {
            faceSavedPos = player->GetPosition();
            faceSavedAng = RE::NiPoint3(player->GetAngleX(), player->GetAngleY(), player->GetAngleZ());
            faceSavedValid = true;
        }
        if (which == 0) {
            const float eastYaw = faceSavedAng.z;
            const RE::NiPoint3 camPlace(faceSavedPos.x + std::sin(eastYaw) * kFaceDistance,
                                        faceSavedPos.y + std::cos(eastYaw) * kFaceDistance, faceSavedPos.z);
            player->SetPosition(camPlace, true);
            player->SetAngle(RE::NiPoint3(0.0f, 0.0f, HeadingTo(camPlace, faceSavedPos)));
            subject->StopCombat();
            subject->StopMoving(1.0f);
            subject->SetPosition(faceSavedPos, true);
            subject->SetAngle(RE::NiPoint3(0.0f, 0.0f, eastYaw));
        }
        if (which == 0 ? !dummyFrozenForFace : faceFrozenHandle != subject->GetHandle()) {
            // A villager with live AI walks into the camera (90 to 43 units in 0.5 s) and pushes the player.
            ReleaseFrozenFaceActor();
            subject->EnableAI(false);
            if (which == 0) dummyFrozenForFace = true;
            else faceFrozenHandle = subject->GetHandle();
            Log("QA_FACE_SUBJECT_AI_FROZEN");
        }
        if (which != 0) {
            if (auto* pl = RE::ProcessLists::GetSingleton()) {
                pl->StopCombatAndAlarmOnActor(player, false);
                pl->StopCombatAndAlarmOnActor(subject, false);
            }
            player->StopCombat();
            subject->StopCombat();
            subject->StopAlarmOnActor();
            subject->SetPosition(RE::NiPoint3(faceSavedPos.x + std::sin(faceSavedAng.z) * kDummyDistance,
                                              faceSavedPos.y + std::cos(faceSavedAng.z) * kDummyDistance, faceSavedPos.z), true);
            subject->StopMoving(1.0f);
        }
        const auto target = subject->GetPosition();
        RE::NiPoint3 place;
        float heading = 0.0f;
        const float actorYaw = (which == 0) ? faceSavedAng.z : subject->GetAngleZ();
        if (std::isfinite(actorYaw)) {
            place = RE::NiPoint3(target.x + std::sin(actorYaw) * kFaceDistance,
                                 target.y + std::cos(actorYaw) * kFaceDistance, target.z);
            heading = HeadingTo(place, target);
        } else {
            const auto from = player->GetPosition();
            heading = HeadingTo(from, target);
            const float length = from.GetDistance(target);
            if (!std::isfinite(length) || length < 1.0f) return false;
            place = RE::NiPoint3(target.x - std::sin(heading) * kFaceDistance,
                                 target.y - std::cos(heading) * kFaceDistance, target.z);
        }
        player->SetPosition(place, true);
        player->SetAngle(RE::NiPoint3(0.0f, 0.0f, heading));
        if (auto* camera = RE::PlayerCamera::GetSingleton()) { camera->ForceFirstPerson(); faceCameraActive = true; }
        faceDistanceNow = Finite(player->GetPosition().GetDistance(subject->GetPosition()));
        faceFramedFor = subject->GetFormID();
        ProjectFaceBones(subject);
        return true;
    }
    // Dialogue QA: bring Sigrid in front of the player, then activate her the way the player does.
    bool TalkToVillager(RE::PlayerCharacter* player) {
        auto* npc = FaceSubject(2);
        if (!ActorUsable(npc)) return false;
        const float distance = npc->GetPosition().GetDistance(player->GetPosition());
        if (distance > 250.0f) { npc->MoveTo(player); return false; }
        if (!npc->Is3DLoaded()) return false;
        if (distance < 60.0f) { npc->SetPosition(AheadOf(player, kDummyDistance), true); return false; }
        return npc->ActivateRef(player, 0, nullptr, 1, false);
    }
    void EndFaceCamera(RE::PlayerCharacter* player) {
        ReleaseFrozenFaceActor();
        if (faceSheathed && player) {
            player->DrawWeaponMagicHands(true);
            drawUntil = Clock::now() + std::chrono::seconds(3); drawUntilDrawn = true;
        }
        faceSheathed = false;
        if (dummyFrozenForFace && faceSavedValid) {
            if (auto* frozenDummy = ActorFromHandle(dummyHandle); ActorUsable(frozenDummy) && !frozenDummy->IsDead()) {
                const RE::NiPoint3 staging(faceSavedPos.x + std::sin(faceSavedAng.z) * (kFaceDistance + 120.0f),
                                           faceSavedPos.y + std::cos(faceSavedAng.z) * (kFaceDistance + 120.0f), faceSavedPos.z);
                frozenDummy->SetPosition(staging, true);
            }
        }
        if (faceCameraActive) {
            if (auto* cam = RE::PlayerCamera::GetSingleton()) cam->ForceThirdPerson();
            faceCameraActive = false;
        }
        if (faceSavedValid && player) {
            player->SetPosition(faceSavedPos, true);
            player->SetAngle(faceSavedAng);
        }
        if (dummyFrozenForFace) {
            if (auto* dummy = ActorFromHandle(dummyHandle); ActorUsable(dummy) && !dummy->IsDead()) {
                if (faceSavedValid) {
                    const RE::NiPoint3 ahead(faceSavedPos.x + std::sin(faceSavedAng.z) * kDummyDistance,
                                             faceSavedPos.y + std::cos(faceSavedAng.z) * kDummyDistance, faceSavedPos.z);
                    dummy->SetPosition(ahead, true);
                    dummy->SetAngle(RE::NiPoint3(0.0f, 0.0f, HeadingTo(ahead, faceSavedPos)));
                }
                dummy->EnableAI(true);
            }
            dummyFrozenForFace = false;
            Log("QA_FACE_DUMMY_AI_RESTORED");
        }
        faceSavedValid = false;
        faceMovedFor = faceFramedFor = 0;
        faceHeadX = faceHeadY = faceNeckX = faceNeckY = -1.0f;
        faceInView = false;
    }

    // Frame-time sampler. BSTimer is the game's main-loop timer: its fields change once per rendered
    // frame, so a dedicated poller thread timestamps every change (QueryPerformanceCounter) and stores the
    // interval. No game object is written; the thread only reads three words and the clock.
    std::mutex perfMutex;
    std::vector<float> perfIntervalsMs;
    std::atomic<bool> perfActive{ false }, perfThreadStarted{ false };
    std::atomic<std::int64_t> perfDiscardUntilMs{ 0 };
    constexpr std::int64_t kPerfResumeSettleMs = 400;   // PrintWindow/teleport frames after a resume are harness cost
    std::int64_t SteadyMs() {
        return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now().time_since_epoch()).count();
    }
    struct PerfStats { std::uint32_t frames = 0; float seconds = 0, medianFps = 0, p1LowFps = 0, avgFps = 0, maxMs = 0; } perfLast;
    constexpr std::size_t kPerfMaxFrames = 200000;
    void PerfThreadMain() {
        LARGE_INTEGER freq{};
        ::QueryPerformanceFrequency(&freq);
        std::uint64_t previousSignature = 0;
        LARGE_INTEGER previous{};
        bool havePrevious = false;
        while (!controlExpired.load()) {   // ends with the control session
            if (!perfActive.load()) { havePrevious = false; ::Sleep(5); continue; }
            auto* timer = RE::BSTimer::GetSingleton();
            if (!timer) { ::Sleep(5); continue; }
            // Two words written together by BSTimer::Update (not qpcBaseline, whose update point is unknown).
            const std::uint64_t signature =
                (static_cast<std::uint64_t>(std::bit_cast<std::uint32_t>(timer->realTimeDelta)) << 32) ^
                static_cast<std::uint64_t>(timer->runTimeMS);
            if (signature != previousSignature) {
                previousSignature = signature;
                LARGE_INTEGER now{};
                ::QueryPerformanceCounter(&now);
                if (havePrevious && freq.QuadPart > 0 && SteadyMs() >= perfDiscardUntilMs.load()) {
                    const double ms = 1000.0 * static_cast<double>(now.QuadPart - previous.QuadPart) / static_cast<double>(freq.QuadPart);
                    std::lock_guard<std::mutex> lock(perfMutex);
                    // Intervals under 1 ms are a torn read of one frame (the words are written one by one).
                    if (ms >= 1.0 && perfIntervalsMs.size() < kPerfMaxFrames) perfIntervalsMs.push_back(static_cast<float>(ms));
                }
                previous = now;
                havePrevious = true;
            }
            ::Sleep(0);
        }
    }
    void PerfStart() {
        if (!perfThreadStarted.exchange(true)) {
            { std::lock_guard<std::mutex> lock(perfMutex); perfIntervalsMs.clear(); perfIntervalsMs.reserve(40000); }
            std::thread worker(PerfThreadMain);
            worker.detach();   // ends with the control session or the process
        }
        if (!perfActive.load()) perfDiscardUntilMs.store(SteadyMs() + kPerfResumeSettleMs);   // before the sampler can see it active
        perfActive.store(true);
        Log("QA_PERF_STARTED");
    }
    PerfStats PerfCompute() {
        std::vector<float> copy;
        { std::lock_guard<std::mutex> lock(perfMutex); copy = perfIntervalsMs; }
        PerfStats out;
        out.frames = static_cast<std::uint32_t>(copy.size());
        if (copy.empty()) { perfLast = out; return out; }
        double sum = 0.0;
        for (float v : copy) sum += v;
        std::sort(copy.begin(), copy.end());
        const float median = copy[copy.size() / 2];
        // 1% low = average of the slowest 1% of frames (at least one frame), as a frame rate.
        const std::size_t worst = std::max<std::size_t>(1, copy.size() / 100);
        double worstSum = 0.0;
        for (std::size_t i = copy.size() - worst; i < copy.size(); ++i) worstSum += copy[i];
        const double worstMean = worstSum / static_cast<double>(worst);
        out.seconds = static_cast<float>(sum / 1000.0);
        out.medianFps = median > 0.0f ? 1000.0f / median : 0.0f;
        out.p1LowFps = worstMean > 0.0 ? static_cast<float>(1000.0 / worstMean) : 0.0f;
        out.avgFps = sum > 0.0 ? static_cast<float>(1000.0 * static_cast<double>(copy.size()) / sum) : 0.0f;
        out.maxMs = copy.back();
        perfLast = out;
        return out;
    }
    // Actor's inherited subobjects move in 1.6.629+; direct inherited
    // calls/fields use the compile-time SE layout in a multi-runtime build.
    RE::ActorState* PlayerState(RE::PlayerCharacter* player) {
        return player ? player->AsActorState() : nullptr;
    }
    struct StaminaSample { float current = 0.0f, maximum = 0.0f; bool valid = false; };
    StaminaSample ReadStamina(RE::PlayerCharacter* player) {
        if (!player) return {};
        auto* owner = player->AsActorValueOwner();
        if (!owner) return {};
        const float current = owner->GetActorValue(RE::ActorValue::kStamina);
        const float maximum = player->GetActorValueMax(RE::ActorValue::kStamina);
        return { current, maximum, std::isfinite(current) && std::isfinite(maximum) };
    }
    bool RestoreEquipment(RE::PlayerCharacter* player) {
        if (!original.captured) return true;
        if (!player->GetParentCell() || !player->Is3DLoaded()) return false;
        if (!original.equipmentRestoreRequested) {
            EndFaceCamera(player);
            RestoreKillMove(player);
            CleanupCombatActors(player);
            ClearHand(player, true); ClearHand(player, false);
            EquipForm(player, RE::TESForm::LookupByID(original.right), false);
            EquipForm(player, RE::TESForm::LookupByID(original.left), true);
            if (original.addedSword) {
                player->RemoveItem(Sword(), 1, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
                original.addedSword = false;
            }
            if (!original.knowsFlames && player->HasSpell(Flames())) player->RemoveSpell(Flames());
            if (Healing() && !original.knowsHealing && player->HasSpell(Healing()))
                player->RemoveSpell(Healing());
            if (original.originalAmmo && RE::TESForm::LookupByID<RE::TESAmmo>(original.originalAmmo))
                RE::ActorEquipManager::GetSingleton()->EquipObject(player,
                    RE::TESForm::LookupByID<RE::TESAmmo>(original.originalAmmo),
                    nullptr, 1, nullptr, false, true, false, true);
            if (original.addedBow && LongBow())
                player->RemoveItem(LongBow(), 1, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
            if (IronArrow() && original.arrowCount >= 0) {
                // Delta, not a fixed 30: arrows fired or picked up since capture shift the count either way.
                const auto held = QAItemCount(player, IronArrow());
                if (held > original.arrowCount)
                    player->RemoveItem(IronArrow(), held - original.arrowCount, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
                else if (held < original.arrowCount)
                    player->AddObjectToContainer(IronArrow(), nullptr, original.arrowCount - held, nullptr);
            }
            if (qaBookRef) {
                if (auto* placed = RE::TESForm::LookupByID<RE::TESObjectREFR>(qaBookRef)) {
                    placed->Disable();
                    placed->SetDelete(true);
                }
                qaBookRef = 0;
            }
            if (QABook()) {
                const auto held = QAItemCount(player, QABook());
                if (held > original.bookCount)
                    player->RemoveItem(QABook(), held - original.bookCount, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
            }
            if (original.addedShield && QAShield())
                player->RemoveItem(QAShield(), 1, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
            if (original.addedGreatsword && Greatsword())
                player->RemoveItem(Greatsword(), 1, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
            original.addedGreatsword = false;
            if (QAShout()) {
                if (original.addedShout) {
                    if (auto* base = player->GetActorBase(); base && base->actorEffects)
                        base->actorEffects->RemoveShout(QAShout());
                    original.addedShout = false;
                }
                if (SelectedPowerID(player) != original.shout) {
                    if (auto* shout = RE::TESForm::LookupByID<RE::TESShout>(original.shout))
                        RE::ActorEquipManager::GetSingleton()->EquipShout(player, shout);
                    else SelectedPower(player) = RE::TESForm::LookupByID(original.shout);
                }
            }
            original.addedBow = original.addedArrows = original.addedBook = original.addedShield = false; bookBaseFormTried = false;
            player->DrawWeaponMagicHands(original.drawn);
            original.equipmentRestoreRequested = true;
        }
        // L1 r17: the weapon was drawn again after the first sheathe (the re-equip lands late) and nothing
        // sheathed it, so `weapon_drawn` failed every later state. Re-issue the original draw state until it holds.
        if (PlayerState(player)->IsWeaponDrawn() != original.drawn) player->DrawWeaponMagicHands(original.drawn);
        std::string failed;
        const auto term = [&failed](bool good, const char* name) {
            if (!good) failed += (failed.empty() ? "\"" : ",\"") + std::string(name) + "\"";
        };
        term(EquippedID(player, false) == original.right, "right_hand");
        term(EquippedID(player, true) == original.left, "left_hand");
        term(SwordCount(player) == original.swordCount, "sword_count");
        term(player->HasSpell(Flames()) == original.knowsFlames, "flames_spell");
        term(!Healing() || player->HasSpell(Healing()) == original.knowsHealing, "healing_spell");
        term(!LongBow() || QAItemCount(player, LongBow()) == original.bowCount, "bow_count");
        term(!IronArrow() || QAItemCount(player, IronArrow()) == original.arrowCount, "arrow_count");
        term(!QABook() || QAItemCount(player, QABook()) == original.bookCount, "book_count");
        term(!QAShield() || QAItemCount(player, QAShield()) == original.shieldCount, "shield_count");
        term(!Greatsword() || QAItemCount(player, Greatsword()) == original.greatswordCount, "greatsword_count");
        term(!CombatActorsPresent(), "combat_actors_present");
        term(!killMoveState.active, "killmove_setting");
        term(!QAShout() || (player->HasShout(QAShout()) == original.knowsShout &&
                SelectedPowerID(player) == original.shout), "shout");
        term(PlayerState(player)->IsWeaponDrawn() == original.drawn, "weapon_drawn");
        const bool verified = failed.empty();
        restoreFailedTerms = "[" + failed + "]";
        if (!verified) SKSE::log::info("event=QA_EQUIPMENT_RESTORE_FAILED_TERMS terms={}", restoreFailedTerms);
        original.equipmentRestored = verified;
        Log(verified ? "QA_EQUIPMENT_RESTORED_VERIFIED" : "QA_EQUIPMENT_RESTORE_UNVERIFIED");
        return verified;
    }
    // Third-person zoom offsets (ThirdPersonState 0x74/0x78 on every SE/AE runtime); the
    // camera state array is only indexed on non-VR runtimes.
    RE::ThirdPersonState* ThirdPersonCameraState(RE::PlayerCamera* camera) {
        if (!camera || REL::Module::IsVR()) return nullptr;
        return static_cast<RE::ThirdPersonState*>(
            camera->GetRuntimeData().cameraStates[RE::CameraState::kThirdPerson].get());
    }
    struct ZoomSample { float target = 0.0f, current = 0.0f; bool valid = false; };
    ZoomSample ReadZoom(RE::PlayerCamera* camera) {
        auto* state = ThirdPersonCameraState(camera);
        if (!state) return {};
        const float target = state->targetZoomOffset, current = state->currentZoomOffset;
        return { target, current, std::isfinite(target) && std::isfinite(current) };
    }
    bool ToggleCollision() {
        auto* factory = RE::IFormFactory::GetConcreteFormFactoryByType<RE::Script>();
        auto* script = factory ? factory->Create() : nullptr;
        if (!script) return false;
        script->SetCommand("tcl");
        // No target: global tcl (free-fly noclip); player.tcl left terrain collision on.
        script->CompileAndRun(nullptr);
        delete script;
        return true;
    }
    bool L3Fly(RE::PlayerCharacter* player, bool on) {
        if (on == l3.fly) return true;
        auto* values = player->AsActorValueOwner();
        if (on) {
            l3.speed = values->GetActorValue(RE::ActorValue::kSpeedMult);
            values->SetActorValue(RE::ActorValue::kSpeedMult, 250.0f);
        }
        if (!ToggleCollision()) {
            if (on) values->SetActorValue(RE::ActorValue::kSpeedMult, l3.speed);
            return false;
        }
        if (!on) values->SetActorValue(RE::ActorValue::kSpeedMult, l3.speed);
        l3.fly = on;
        Log(on ? "QA_L3_FLY_ON" : "QA_L3_FLY_OFF");
        return true;
    }
    // shortcut: locks the weather the sky already shows (the exterior's own region weather), not a named
    // heavy weather; the reply records its FormID and the hour so the sample stays comparable.
    bool Vista(bool on, float hour = 12.0f) {
        auto* sky = RE::Sky::GetSingleton();
        if (!on) {
            if (vistaLocked.exchange(false)) {
                if (sky) sky->ReleaseWeatherOverride();
                Log("QA_VISTA_RELEASED");
            }
            return true;
        }
        auto* calendar = RE::Calendar::GetSingleton();
        if (!sky || !calendar || !calendar->gameHour) return false;
        auto* weather = sky->currentWeather ? sky->currentWeather : sky->defaultWeather;
        if (!weather) return false;
        sky->ForceWeather(weather, true);
        calendar->gameHour->value = hour;
        vistaLocked.store(true);
        Log("QA_VISTA_LOCKED");
        return true;
    }
    std::uint32_t VistaWeatherID() {
        auto* sky = RE::Sky::GetSingleton();
        return sky && sky->currentWeather ? sky->currentWeather->GetFormID() : 0;
    }
    float VistaHour() {
        auto* calendar = RE::Calendar::GetSingleton();
        return calendar && calendar->gameHour ? Finite(calendar->gameHour->value) : 0.0f;
    }
    void QuietCourier(bool quiet) {
        courierQuietActive = quiet;
        auto* courier = RE::TESForm::LookupByID<RE::TESObjectREFR>(kCourierRef);
        if (!courier) return;
        if (quiet) {
            if (auto* ui = RE::UI::GetSingleton(); ui && ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME)) {
                const auto handle = courier->GetHandle();
                if (auto* topics = RE::MenuTopicManager::GetSingleton();
                    handle && topics && topics->IsCurrentSpeaker(handle)) {
                    if (auto* queue = RE::UIMessageQueue::GetSingleton()) {
                        queue->AddMessage(RE::DialogueMenu::MENU_NAME, RE::UI_MESSAGE_TYPE::kHide, nullptr);
                        Log("QA_COURIER_DIALOGUE_CLOSED");
                    }
                }
            }
            if (!courier->IsDisabled()) {
                courier->Disable();
                courierDisabled = true;
                Log("QA_COURIER_DISABLED");
            }
        } else if (courierDisabled) {
            courier->Enable(false);
            courierDisabled = false;
            Log("QA_COURIER_RESTORED");
        }
    }
    bool RestoreAll() {
        if (!original.captured) return true;
        auto* player = RE::PlayerCharacter::GetSingleton();
        auto* tutorials = TutorialSetting();
        if (!player || !tutorials) return false;
        Vista(false);
        QuietCourier(false);
        RestoreKillMove(player);
        if (hudFrozenByQa) {
            if (auto* main = RE::Main::GetSingleton()) main->GetRuntimeData().freezeTime = false;
            hudFrozenByQa = false;
        }
        if (hudMenusHiddenByQa) {
            if (auto* ui = RE::UI::GetSingleton()) ui->ShowMenus(true);
            hudMenusHiddenByQa = false;
        }
        lastHudCamValid = false;
        combatNoTgm = false;
        const bool flyRestored = L3Fly(player, false);
        const bool equipment = RestoreEquipment(player) && flyRestored;
        if (playerGraphSinkInstalled) {
            if (ActorUsable(player)) player->RemoveAnimationGraphEventSink(&playerGraphSink);
            playerGraphSinkInstalled = false;
        }
        if (!original.restoreRequested) {
            SetVerifiedGodMode(player, original.god);
            tutorials->SetBool(original.tutorials);
            original.restoreRequested = true;
        }
        if (originalZoom.captured) {
            if (auto* third = ThirdPersonCameraState(RE::PlayerCamera::GetSingleton())) {
                third->targetZoomOffset = originalZoom.target;
                third->currentZoomOffset = originalZoom.current;
            }
            originalZoom.captured = false;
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
        original.drawn = PlayerState(player)->IsWeaponDrawn();
        original.knowsFlames = player->HasSpell(Flames());
        original.swordCount = SwordCount(player);
        original.bowCount = QAItemCount(player, LongBow());
        original.arrowCount = QAItemCount(player, IronArrow());
        original.bookCount = QAItemCount(player, QABook());
        original.knowsHealing = Healing() && player->HasSpell(Healing());
        original.knowsShout = QAShout() && player->HasShout(QAShout());
        original.shout = SelectedPowerID(player);
        original.shieldCount = QAItemCount(player, QAShield());
        original.greatswordCount = QAItemCount(player, Greatsword());
        qaActivateIssued = false;
        original.originalAmmo = player->GetCurrentAmmo() ? player->GetCurrentAmmo()->GetFormID() : 0;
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
    struct KeyboardBinding {
        std::uint32_t scan;
        bool enabled;
    };
    KeyboardBinding ReadKeyboardBinding(RE::ControlMap* map, const RE::BSFixedString& event) {
        if (!map) return { 0xFFFFFFFFu, false };
        RE::ControlMap::UserEventMapping mapping{};
        if (!map->GetMappingFromEventName(event, RE::UserEvents::INPUT_CONTEXT_ID::kGameplay,
                RE::INPUT_DEVICE::kKeyboard, mapping))
            return { RE::ControlMap::kInvalid, false };
        // kInvalid is the ungrouped sentinel; preserve every actual group, including plugin-assigned bits.
        auto groups = mapping.userEventGroupFlag;
        groups.reset(RE::UserEvents::USER_EVENT_FLAG::kInvalid);
        return { mapping.inputKey, mapping.inputKey > 0 && mapping.inputKey < RE::ControlMap::kInvalid &&
            !map->GetRuntimeData().ignoreKeyboardMouse && map->AreControlsEnabled(groups.get()) };
    }
    bool StandardBindings(const RE::ControlMap* map, bool readyWeaponOnR, bool forwardOnW, bool jumpOnSpace) {
        return map && readyWeaponOnR && forwardOnW && jumpOnSpace &&
            map->GetMappedKey("Toggle POV", RE::INPUT_DEVICE::kKeyboard) == 0x21 &&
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
    // Native line-of-sight probe from the live third-person camera to the player's head and feet.
    // checked is false whenever any input is missing, so Python treats the shot as unverified.
    struct LosResult {
        bool checked = false, headClear = false, feetClear = false;
        float x = 0.0f, y = 0.0f, z = 0.0f;
    };
    // true = clear, false = obstructed; nullopt = the pick itself failed.
    std::optional<bool> RayClear(RE::bhkWorld* world, const RE::NiPoint3& from, const RE::NiPoint3& to) {
        if (!world) return std::nullopt;
        const float scale = RE::bhkWorld::GetWorldScale();
        const float length = from.GetDistance(to);
        if (!std::isfinite(scale) || scale <= 0.0f || !std::isfinite(length) || length <= kLosMargin)
            return std::nullopt;
        RE::bhkPickData pick;
        pick.rayInput.from = RE::hkVector4(from * scale);
        pick.rayInput.to = RE::hkVector4(to * scale);
        pick.ray = pick.rayInput.to - pick.rayInput.from;
        pick.rayInput.filterInfo.SetCollisionLayer(RE::COL_LAYER::kLOS);
        pick.rayOutput.Reset();
        bool hit = false;
        {
            RE::BSReadLockGuard lock(world->worldLock);
            hit = world->PickObject(pick);
        }
        if (pick.pickFailed) return std::nullopt;
        if (!hit || !pick.rayOutput.HasHit()) return true;
        return pick.rayOutput.hitFraction * length >= length - kLosMargin;
    }
    LosResult ProbeCameraLos(RE::PlayerCharacter* player, RE::PlayerCamera* camera) {
        LosResult out;
        if (!player || !camera || !camera->IsInThirdPerson() || !camera->cameraRoot) return out;
        auto* cell = player->GetParentCell();
        auto* world = cell ? cell->GetbhkWorld() : nullptr;
        const RE::NiPoint3 eye = camera->cameraRoot->world.translate;
        float height = player->GetHeight();
        if (!std::isfinite(height) || height < 40.0f) height = kHeadFallback;
        const RE::NiPoint3 base = player->GetPosition();
        const auto head = RayClear(world, eye, RE::NiPoint3(base.x, base.y, base.z + height * 0.92f));
        const auto feet = RayClear(world, eye, RE::NiPoint3(base.x, base.y, base.z + kFeetLift));
        out.x = eye.x; out.y = eye.y; out.z = eye.z;
        out.checked = head.has_value() && feet.has_value() && std::isfinite(eye.x + eye.y + eye.z);
        out.headClear = head.value_or(false);
        out.feetClear = feet.value_or(false);
        return out;
    }

    bool CombatAllowed(RE::UI* ui) {
        return original.captured && !original.restoreRequested && IsQaProtected() &&
               ui && !ui->GameIsPaused();
    }
    std::string CombatFields(RE::PlayerCharacter* player, bool ready) {
        auto* dummy = ready ? ActorFromHandle(dummyHandle) : nullptr;
        const bool present = ActorUsable(dummy);
        float health = 0.0f, healthMax = 0.0f, distance = 0.0f;
        bool dead = false, staggered = false, ragdoll = false, loaded = false;
        // Reference form id (not the base): the kill row proves it is the same actor from hold to readback.
        const RE::FormID dummyRef = present ? dummy->GetFormID() : 0;
        if (present) {
            health = Finite(dummy->AsActorValueOwner()->GetActorValue(RE::ActorValue::kHealth));
            healthMax = Finite(dummy->GetActorValueMax(RE::ActorValue::kHealth));
            distance = Finite(dummy->GetPosition().GetDistance(player->GetPosition()));
            dead = dummy->IsDead();
            staggered = dummy->AsActorState() && dummy->AsActorState()->IsStaggered();
            ragdoll = dummy->IsInRagdollState();
            loaded = dummy->Is3DLoaded();
            if (staggered || ragdoll) dummyStaggerLatched.store(true);
        }
        auto* horse = ready ? ActorFromHandle(horseHandle) : nullptr;
        bool lockValue = false, dodgingValue = false;
        const bool lockKnown = ready && player->GetGraphVariableBool(kTdmLockVariable, lockValue);
        const bool dodgingKnown = ready && player->GetGraphVariableBool(kTkDodgingVariable, dodgingValue);
        const int weaponType = ready ? RightWeaponType(player) : -1;
        const auto perf = perfLast;
        const auto lastAttackMs = lastAttackEventMs.load();
        const auto lastKillMoveMs = lastKillMoveStartMs.load();
        const auto nowMs = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
        const std::int64_t attackEventAgeMs = lastAttackMs < 0 ? -1 : (std::min)(nowMs - lastAttackMs, std::int64_t{ 600000 });
        const std::int64_t killMoveAgeMs = lastKillMoveMs < 0 ? -1 : (std::min)(nowMs - lastKillMoveMs, std::int64_t{ 600000 });
        auto* kmGlobal = ready ? KillMoveRandomGlobal() : nullptr;
        std::string lastEvent;
        { std::lock_guard<std::mutex> lock(lastEventMutex); lastEvent = lastGraphEvent; }
        return fmt::format(
            R"("dummy_present":{},"dummy_ref":{},"dummy_loaded":{},"dummy_dead":{},"dummy_health":{},"dummy_health_max":{},"dummy_distance":{},"dummy_staggered":{},"dummy_ragdoll":{},"dummy_stagger_latched":{},"dummy_stagger_events":{},"dummy_ai_held":{},"dummy_ai_enabled":{},"horse_present":{},"horse_loaded":{},"mounted":{},"tdm_lock_known":{},"tdm_target_lock":{},"tk_dodging_known":{},"tk_dodging":{},"tk_dodge_events":{},"dodge_notify":{},"last_graph_event":"{}","attack_events":{},"power_attack_events":{},"attack_event_age_ms":{},"player_in_killmove":{},"killmove_events":{},"killmove_age_ms":{},"killmove_prep_active":{},"killmove_random":{},"shout_recovery":{},"right_weapon_type":{},"right_is_sword":{},"right_empty":{},"face_loaded":{},"face_distance":{},"face_camera":{},"face_head_xy":[{},{}],"face_neck_xy":[{},{}],"face_in_view":{},"perf_active":{},"perf_frames":{},"perf_seconds":{},"perf_median_fps":{},"perf_p1_low_fps":{},"perf_avg_fps":{},"perf_max_frame_ms":{})",
            present, dummyRef, loaded, dead, health, healthMax, distance, staggered, ragdoll,
            dummyStaggerLatched.load(), dummyStaggerEvents.load(), dummyAiHeld, present && dummy->IsAIEnabled(),
            ActorUsable(horse), horse && horse->Is3DLoaded(), ready && player->IsOnMount(),
            lockKnown, lockKnown && lockValue, dodgingKnown, dodgingKnown && dodgingValue,
            tkDodgeEvents.load(), dodgeNotifyResult, lastEvent, attackEvents.load(), powerAttackEvents.load(), attackEventAgeMs,
            ready && player->IsInKillMove(), killMoveEvents.load(), killMoveAgeMs, killMoveState.active,
            kmGlobal ? Finite(kmGlobal->value) : -1.0f,
            ready ? Finite(player->GetVoiceRecoveryTime()) : 0.0f,
            weaponType, ready && Sword() && player->GetEquippedObject(false) == Sword(),
            ready && !player->GetEquippedObject(false), faceSubjectLoaded, faceDistanceNow, faceCameraActive,
            Finite(faceHeadX), Finite(faceHeadY), Finite(faceNeckX), Finite(faceNeckY), faceInView,
            perfActive.load(), perf.frames, Finite(perf.seconds), Finite(perf.medianFps), Finite(perf.p1LowFps),
            Finite(perf.avgFps), Finite(perf.maxMs));
    }

    // ---- World tour (modops_tour.py): console text, menus by name and a survey of what stands around the player ----
    std::string surveyFields;
    std::string qaV1113Fields;
    std::string JsonText(const char* text) {
        std::string out;
        for (const char* c = text ? text : ""; *c && out.size() < 110; ++c)
            out += *c == '\\' ? '/' : (static_cast<unsigned char>(*c) < 0x20 || *c == '"') ? '_' : *c;
        // An odd byte of another code page would make the whole reply unreadable.
        for (auto& c : out) if (static_cast<unsigned char>(c) >= 0x80) c = '_';
        return out;
    }
    std::string RefRow(RE::TESObjectREFR* ref) {
        auto* base = ref->GetBaseObject();
        auto* model = base ? base->As<RE::TESModel>() : nullptr;
        auto* placed = ref->GetFile(-1);
        auto* form = base ? base->GetFile(-1) : nullptr;
        return fmt::format(R"(["{:08X}","{}","{}","{}"])", ref->GetFormID(), JsonText(placed ? placed->fileName : ""),
                           JsonText(form ? form->fileName : ""), JsonText(model ? model->GetModel() : ""));
    }
    // "@<base id> text" runs on the nearest loaded reference of that base, plain text on the player.
    // "menu <name>" shows a menu, "barter" and "train" need a target. Accepted is no proof: Python reads the state back.
    bool TourCommand(RE::PlayerCharacter* player, std::string text) {
        RE::TESObjectREFR* target = player;
        if (text.starts_with('@')) {
            const auto space = text.find(' ');
            const auto base = static_cast<RE::FormID>(std::strtoul(text.c_str() + 1, nullptr, 16));
            if (space == std::string::npos || !base) return false;
            text.erase(0, space + 1);
            target = nullptr;
            float best = 1.0e30f;
            RE::TES::GetSingleton()->ForEachReferenceInRange(player, 4000.0f, [&](RE::TESObjectREFR* ref) {
                if (ref && ref != player && !ref->IsDisabled() && !ref->IsDeleted() && ref->Is3DLoaded() &&
                    ref->GetBaseObject() && ref->GetBaseObject()->GetFormID() == base) {
                    const float distance = ref->GetPosition().GetDistance(player->GetPosition());
                    if (distance < best) { best = distance; target = ref; }
                }
                return RE::BSContainer::ForEachResult::kContinue;
            });
            if (!target) return false;
        }
        const auto handle = target->GetHandle();
        // After this reply is built: a cell change must not pull the player's cell away under the reply's own reads.
        taskInterface->AddTask([handle, text] {
            auto ref = handle.get();
            if (!ref) return;
            auto* actor = ref->As<RE::Actor>();
            if (text.starts_with("menu ")) {
                if (auto* queue = RE::UIMessageQueue::GetSingleton()) queue->AddMessage(text.substr(5), RE::UI_MESSAGE_TYPE::kShow, nullptr);
            } else if (text == "barter") {
                if (actor) RE::BarterMenu::OpenMenu(actor);
            } else if (text == "train") {
                auto* vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
                RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> done;
                if (vm && actor) vm->DispatchStaticCall("Game", "ShowTrainingMenu", RE::MakeFunctionArguments(static_cast<RE::Actor*>(actor)), done);
            } else if (auto* script = RE::IFormFactory::Create<RE::Script>()) {
                script->SetCommand(text);
                script->CompileAndRun(ref.get());
                delete script;
            }
            SKSE::log::info("event=QA_TOUR_COMMAND_RUN text={} tid={}", text, ::GetCurrentThreadId());
        });
        return true;
    }
    constexpr std::array kTourMenus{ "Crafting Menu"sv, "BarterMenu"sv, "ContainerMenu"sv, "Lockpicking Menu"sv, "Training Menu"sv,
        "LevelUp Menu"sv, "RaceSex Menu"sv, "MapMenu"sv, "StatsMenu"sv, "Sleep/Wait Menu"sv, "Journal Menu"sv, "InventoryMenu"sv };
    void Survey(RE::PlayerCharacter* player) {
        std::uint32_t refs = 0, actors = 0, unloaded = 0, floating = 0, missingMeshCount = 0;
        float maxActorBoundR = 0.0f;
        std::string suspects, seen, missingMeshRefs;
        int suspectRows = 0, seenRows = 0, missingRows = 0;
        auto* tes = RE::TES::GetSingleton();
        auto* cell = player->GetParentCell();
        auto* world = cell->GetbhkWorld();
        tes->ForEachReferenceInRange(player, 5000.0f, [&](RE::TESObjectREFR* ref) {
            constexpr auto next = RE::BSContainer::ForEachResult::kContinue;
            auto* base = ref && ref != player && !ref->IsDisabled() && !ref->IsDeleted() ? ref->GetBaseObject() : nullptr;
            if (!base) return next;
            ++refs;
            auto* actor = ref->As<RE::Actor>();
            if (actor) ++actors;
            auto* model = base->As<RE::TESModel>();
            auto* ref3d = ref->Get3D();
            if (actor && !actor->IsDead() && ref3d) {
                const float baseR = (std::max)(32.0f, Finite(actor->GetHeight()) * 0.65f);
                const float rRatio = Finite(ref3d->worldBound.radius / baseR);
                if (rRatio > maxActorBoundR) maxActorBoundR = rRatio;
            }
            const bool hasModelPath = model && model->GetModel() && *model->GetModel();
            if (!actor && hasModelPath && !base->IsMarker() &&
                ref->GetPosition().GetDistance(player->GetPosition()) < 3000.0f) {
                const bool markerErr = !ref3d || IsMarkerErrorName(model->GetModel()) ||
                    (ref3d && IsMarkerErrorName(ref3d->name.c_str()));
                if (markerErr) {
                    ++missingMeshCount;
                    if (missingRows++ < 16)
                        missingMeshRefs += fmt::format("{}{}", missingMeshRefs.empty() ? "" : ",", RefRow(ref));
                }
            }
            const char* why = nullptr;
            const bool standing = base->Is(RE::FormType::Container) || base->Is(RE::FormType::Furniture) || (actor && !actor->IsDead());
            if (!actor && hasModelPath && !base->IsMarker() && !ref->Is3DLoaded() &&
                ref->GetPosition().GetDistance(player->GetPosition()) < 3000.0f) { ++unloaded; why = "unloaded"; }
            else if (standing && ref->Is3DLoaded()) {
                const auto at = ref->GetPosition();
                float land = 0.0f;
                const bool outside = cell->IsExteriorCell() && tes->GetLandHeight(at, land);
                // Only air: no land just below, and a ray from under the object meets nothing for 150 units.
                if ((!outside || at.z - land > 150.0f) &&
                    RayClear(world, { at.x, at.y, at.z - 4.0f }, { at.x, at.y, at.z - 154.0f }).value_or(false)) { ++floating; why = "floating"; }
            }
            if (why && suspectRows++ < 8) suspects += fmt::format(R"({}["{}",{}])", suspects.empty() ? "" : ",", why, RefRow(ref));
            return next;
        });
        // What the camera really looks at: one ray per field of a 6 x 4 grid.
        if (auto* camera = RE::PlayerCamera::GetSingleton(); camera && camera->cameraRoot && world) {
            const auto& turn = camera->cameraRoot->world.rotate.entry;
            const auto eye = camera->cameraRoot->world.translate;
            const float scale = RE::bhkWorld::GetWorldScale();
            std::vector<RE::TESObjectREFR*> known;
            RE::BSReadLockGuard lock(world->worldLock);
            for (int i = 0; i < 24; ++i) {
                const float right = (i % 6 - 2.5f) * 0.30f, up = (1.5f - i / 6) * 0.26f;
                RE::NiPoint3 way{ turn[0][1] + turn[0][0] * right + turn[0][2] * up, turn[1][1] + turn[1][0] * right + turn[1][2] * up,
                                  turn[2][1] + turn[2][0] * right + turn[2][2] * up };
                RE::bhkPickData pick;
                pick.rayInput.from = RE::hkVector4((eye + way * 60.0f) * scale);
                pick.rayInput.to = RE::hkVector4((eye + way * 9000.0f) * scale);
                pick.ray = pick.rayInput.to - pick.rayInput.from;
                pick.rayInput.filterInfo.SetCollisionLayer(RE::COL_LAYER::kLOS);
                pick.rayOutput.Reset();
                if (!world->PickObject(pick) || pick.pickFailed || !pick.rayOutput.HasHit()) continue;
                auto* ref = RE::TESHavokUtilities::FindCollidableRef(*pick.rayOutput.rootCollidable);
                if (!ref || ref == player || std::ranges::find(known, ref) != known.end()) continue;
                known.push_back(ref);
                seen += fmt::format("{}{}", seenRows++ ? "," : "", RefRow(ref));
            }
        }
        PROCESS_MEMORY_COUNTERS_EX memory{};
        ::K32GetProcessMemoryInfo(::GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&memory), sizeof(memory));
        auto* vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
        std::size_t stacks = 0;
        if (vm) { RE::BSSpinLockGuard lock(vm->runningStacksLock); stacks = vm->allRunningStacks.size(); }
        auto* first = cell->GetFile(0);
        auto* last = cell->GetFile(-1);
        // Who the player is now, and three settings as the running game holds them (null: the game knows no such setting).
        auto* race = player->GetRace();
        auto* actorBase = player->GetActorBase();
        auto* left = player->GetEquippedObject(true);
        auto* right = player->GetEquippedObject(false);
        std::string settings;
        for (const char* name : { "fMusicUnDuckingSeconds:Audio", "uLargeRefLODGridSize:General", "iMaxDesired:Particles" }) {
            auto* own = RE::INISettingCollection::GetSingleton();
            auto* prefs = RE::INIPrefSettingCollection::GetSingleton();
            auto* setting = own ? own->GetSetting(name) : nullptr;
            if (!setting && prefs) setting = prefs->GetSetting(name);
            settings += fmt::format(R"({}"{}":{})", settings.empty() ? "" : ",", name, !setting ? "null" :
                *name == 'f' ? fmt::format("{}", Finite(setting->GetFloat())) : fmt::format("{}", setting->GetInteger()));
        }
        surveyFields = fmt::format(
            R"(,"survey":{{"refs":{},"actors":{},"unloaded":{},"floating":{},"missing_mesh_count":{},"missing_mesh_refs":[{}],"max_actor_bound_r":{},"memory_mb":{},"stacks":{},"overstressed":{},"cell_file":"{}","cell_winner":"{}","race":"{}","female":{},"torch":{},"dual":{},"settings":{{{}}},"suspects":[{}],"seen":[{}]}})",
            refs, actors, unloaded, floating, missingMeshCount, missingMeshRefs, Finite(maxActorBoundR),
            memory.PrivateUsage >> 20, stacks, vm && vm->overstressed,
            JsonText(first ? first->fileName : ""), JsonText(last ? last->fileName : ""), JsonText(race ? race->GetFormEditorID() : ""),
            actorBase && actorBase->IsFemale(), left && left->Is(RE::FormType::Light), left && right && left->IsWeapon() && right->IsWeapon(),
            settings, suspects, seen);
    }

    void CheckTPose(RE::PlayerCharacter* player) {
        auto* tes = RE::TES::GetSingleton();
        if (!tes || !player) {
            qaV1113Fields = R"(,"tpose_count":0,"anim_driven_count":0,"tpose_actors":[])";
            return;
        }
        std::string rows;
        int count = 0, animDrivenCount = 0;
        tes->ForEachReferenceInRange(player, 2500.0f, [&](RE::TESObjectREFR* ref) {
            constexpr auto next = RE::BSContainer::ForEachResult::kContinue;
            if (!ref || ref == player || ref->IsDisabled() || ref->IsDeleted()) return next;
            auto* actor = ref->As<RE::Actor>();
            auto* root = actor && !actor->IsDead() ? actor->Get3D() : nullptr;
            if (!root) return next;
            auto bone = [&](const char* fullName, const char* shortName) -> RE::NiAVObject* {
                auto* obj = root->GetObjectByName(fullName);
                return obj ? obj : root->GetObjectByName(shortName);
            };
            auto* lu = bone("NPC L UpperArm [LUar]", "NPC L UpperArm");
            auto* ru = bone("NPC R UpperArm [RUar]", "NPC R UpperArm");
            auto* lf = bone("NPC L Forearm [LLar]", "NPC L Forearm");
            auto* rf = bone("NPC R Forearm [RLar]", "NPC R Forearm");
            RE::BSTSmartPointer<RE::BSAnimationGraphManager> mgr;
            const bool hasGraph = actor->GetAnimationGraphManager(mgr) && mgr && !mgr->graphs.empty();
            bool tpose = false, bindPose = false;
            if (lu && ru && lf && rf) {
                const auto ld = lf->world.translate - lu->world.translate;
                const auto rd = rf->world.translate - ru->world.translate;
                const float ln = ld.Length(), rn = rd.Length();
                if (ln > 1.0f && rn > 1.0f) {
                    const float lhor = std::fabs(ld.z) / ln, rhor = std::fabs(rd.z) / rn;
                    const float spread = (lf->world.translate - rf->world.translate).Length();
                    if (lhor < 0.12f && rhor < 0.12f && spread > 40.0f) tpose = true;
                    const auto* st = actor->AsActorState();
                    const bool activeMotion = st && (st->IsWalking() || st->IsRunning() || st->IsSprinting() || st->IsSitting() || st->IsSwimming());
                    if (!hasGraph && !activeMotion && std::fabs(lhor - rhor) < 0.08f && spread > 32.0f) {
                        bindPose = true;
                        tpose = true;
                    }
                }
            }
            bool animDriven = false;
            actor->GetGraphVariableBool("bAnimationDriven", animDriven);
            if (animDriven) ++animDrivenCount;
            if (tpose) {
                if (count++ < 16)
                    rows += fmt::format(R"({}{{"form_id":"{:08X}","name":"{}","tpose":{},"bind_pose":{},"has_graph":{},"anim_driven":{}}})",
                        rows.empty() ? "" : ",", actor->GetFormID(), JsonText(actor->GetName()), tpose, bindPose, hasGraph, animDriven);
            }
            return next;
        });
        qaV1113Fields = fmt::format(R"(,"tpose_count":{},"anim_driven_count":{},"tpose_actors":[{}])", count, animDrivenCount, rows);
    }

    bool RunDoorWalk(RE::PlayerCharacter* player) {
        auto* tes = RE::TES::GetSingleton();
        auto* curCell = player ? player->GetParentCell() : nullptr;
        if (!tes || !player || !curCell) {
            qaV1113Fields = R"(,"door_walk":{"found":false,"activated":false,"door_form_id":"00000000","linked_form_id":"00000000"})";
            return false;
        }
        RE::TESObjectREFR* best = nullptr;
        RE::FormID linkedId = 0;
        float bestDist = 2500.0f;
        tes->ForEachReferenceInRange(player, 2500.0f, [&](RE::TESObjectREFR* ref) {
            constexpr auto next = RE::BSContainer::ForEachResult::kContinue;
            if (!ref || ref == player || ref->IsDisabled() || ref->IsDeleted() || !ref->Is3DLoaded() ||
                ref->IsLocked() || ref->IsCrimeToActivate() || ref->IsActivationBlocked())
                return next;
            auto* base = ref->GetBaseObject();
            if (!base || !base->As<RE::TESObjectDOOR>()) return next;
            auto* xt = ref->extraList.GetByType<RE::ExtraTeleport>();
            if (!xt || !xt->teleportData || !xt->teleportData->linkedDoor) return next;
            auto dst = xt->teleportData->linkedDoor.get();
            if (!dst || dst->IsDisabled() || dst->IsDeleted() || dst->GetParentCell() == curCell) return next;
            const float d = ref->GetPosition().GetDistance(player->GetPosition());
            if (d < bestDist) { bestDist = d; best = ref; linkedId = dst->GetFormID(); }
            return next;
        });
        const bool activated = best != nullptr && best->ActivateRef(player, 0, nullptr, 1, false);
        qaV1113Fields = fmt::format(R"(,"door_walk":{{"found":{},"activated":{},"door_form_id":"{:08X}","linked_form_id":"{:08X}"}})",
            best != nullptr, activated, best ? best->GetFormID() : 0u, linkedId);
        return activated;
    }

    void CheckQuests() {
        constexpr std::array kCoreQuests{ "MQ101", "C00", "MG01", "TG00", "DBEntranceQuest", "DLC1VQ01", "DLC2Init" };
        std::string checks, failed, emptyAliases;
        for (const char* edid : kCoreQuests) {
            auto* q = RE::TESForm::LookupByEditorID<RE::TESQuest>(edid);
            const bool found = q != nullptr;
            const bool startEnabled = found && q->data.flags.all(RE::QuestFlag::kStartsEnabled);
            const bool completed = found && q->IsCompleted();
            const bool running = found && q->IsEnabled() && q->IsRunning();
            const std::uint32_t total = found ? static_cast<std::uint32_t>(q->aliases.size()) : 0u;
            std::uint32_t filled = 0, mandatory = 0, mandatoryFilled = 0;
            if (found) {
                RE::BSReadLockGuard lock(q->aliasAccessLock);
                for (const auto* alias : q->aliases) {
                    if (!alias) continue;
                    const bool optional = alias->flags.any(RE::BGSBaseAlias::FLAGS::kOptional, RE::BGSBaseAlias::FLAGS::kSceneOptional);
                    const auto& type = alias->GetTypeString();
                    bool aliasFilled = false, checked = false;
                    if (type == "Ref"sv) {
                        checked = true;
                        if (auto it = q->refAliasMap.find(alias->aliasID); it != q->refAliasMap.end() && it->second && it->second.get() != nullptr)
                            aliasFilled = true;
                    } else if (type == "Loc"sv) {
                        checked = true;
                        for (const auto& [k, v] : q->unk0A0) {
                            if (static_cast<std::uint32_t>(k) == alias->aliasID && v != 0) { aliasFilled = true; break; }
                        }
                    }
                    if (!checked) continue;
                    if (aliasFilled) ++filled;
                    if (!optional) {
                        ++mandatory;
                        if (aliasFilled) ++mandatoryFilled;
                    }
                }
            }
            checks += fmt::format(R"({}{{"edid":"{}","found":{},"starts_enabled":{},"running":{},"completed":{},"aliases":{},"mandatory_aliases":{},"filled_aliases":{},"mandatory_filled":{}}})",
                checks.empty() ? "" : ",", edid, found, startEnabled, running, completed, total, mandatory, filled, mandatoryFilled);
            if (!found || (startEnabled && !running && !completed))
                failed += fmt::format(R"({}"{}")", failed.empty() ? "" : ",", edid);
            if (found && running && mandatory > 0 && mandatoryFilled == 0)
                emptyAliases += fmt::format(R"({}"{}")", emptyAliases.empty() ? "" : ",", edid);
        }
        qaV1113Fields = fmt::format(R"(,"quest_checks":[{}],"failed_quests":[{}],"empty_aliases":[{}])", checks, failed, emptyAliases);
    }

    ControlResult BuildControlReply(const std::string& id, const std::string& command, const std::string& argument,
                                    Clock::time_point seen, Clock::time_point queued, Clock::time_point run) {
        surveyFields.clear();
        qaV1113Fields.clear();
        auto* player = RE::PlayerCharacter::GetSingleton();
        auto* ui = RE::UI::GetSingleton();
        const bool ready = player && player->GetParentCell() && player->Is3DLoaded() && ui &&
            !ui->IsMenuOpen(RE::MainMenu::MENU_NAME) && !ui->IsMenuOpen(RE::LoadingMenu::MENU_NAME);
        bool protectionVerified = true;
        if (ready && original.captured && !original.restoreRequested) {
            if (courierQuietActive && command != "restore") QuietCourier(true);
            auto* tutorials = TutorialSetting();
            if (combatNoTgm) {
                TopUpPlayerVitals(player);
                if (tutorials && tutorials->GetBool()) tutorials->SetBool(false);
            } else if (!RE::PlayerCharacter::IsGodMode() || (tutorials && tutorials->GetBool())) {
                protectionVerified = SetVerifiedGodMode(player, true);
                if (tutorials) tutorials->SetBool(false);
                Log("QA_PROTECTION_REESTABLISHED");
            }
        }
        bool ok = ready && protectionVerified;
        if (ok && Clock::now() < drawUntil && original.captured && !original.equipmentRestored) {
            if (PlayerState(player)->IsWeaponDrawn()) { if (drawUntilDrawn) drawUntil = Clock::time_point{}; }
            else { player->DrawWeaponMagicHands(true); Log("QA_DRAW_REISSUED"); }
        }
        LosResult los;
        if (command == "restore" || command == "equipment_restore") StopInputTrace();
        if (command == "restore") ok = RestoreAll();
        else if (command == "state" && original.restoreRequested) ok = RestoreAll();
        else if (ready && command == "state" && original.equipmentRestoreRequested) ok = RestoreEquipment(player) && protectionVerified;
        else if (ready && protectionVerified && command == "prepare") {
            ok = PreparePlayer(player);
            if (ok) { InstallInputTraceSink(); StartInputTrace(); InstallPlayerGraphSink(player); QuietCourier(true); }
        }
        else if (ready && command == "equipment_restore") ok = RestoreEquipment(player) && protectionVerified;
        else if (ready && protectionVerified && command == "book") {
            auto* book = QABook();
            ok = original.captured && book && original.bookCount >= 0 &&
                 !book->TeachesSkill() && !book->TeachesSpell();
            if (ok && original.bookCount == 0 && !original.addedBook) {
                player->AddObjectToContainer(book, nullptr, 1, nullptr);
                original.addedBook = true;
            }
            ok = ok && QAItemCount(player, book) > 0;
        }
        else if (ready && protectionVerified && command == "open_book") {
            auto* book = QABook();
            ok = original.captured && book && !ui->GameIsPaused() &&
                 QAItemCount(player, book) > 0 &&
                 !book->TeachesSkill() && !book->TeachesSpell();
            if (ok && qaBookRef) {
                // Second phase: the placed copy has loaded by now. Activate it like the game does.
                auto* placed = RE::TESForm::LookupByID<RE::TESObjectREFR>(qaBookRef);
                ok = placed && placed->Is3DLoaded() && placed->ActivateRef(player, 0, nullptr, 1, false);
                Log(ok ? "QA_BOOK_WORLD_ACTIVATE_REQUESTED" : "QA_BOOK_WORLD_NOT_READY");
            } else if (ok) {
                ok = !bookBaseFormTried && book->Read(player);
                Log(ok ? "QA_BOOK_OPEN_REQUESTED" : "QA_BOOK_READ_REFUSED");
                if (!ok && !bookBaseFormTried) {
                    // Same menu entry the inventory uses: open the book page from its base form.
                    bookBaseFormTried = true;
                    RE::BookMenu::OpenMenuFromBaseForm(book);
                    ok = true;
                    Log("QA_BOOK_BASEFORM_REQUESTED");
                } else if (!ok) {
                    // Inventory Read() was refused: place one copy (activated by the next request,
                    // once its 3D has loaded). It is disabled and deleted again on restore.
                    auto placed = player->PlaceObjectAtMe(book, false);
                    if (placed) {
                        qaBookRef = placed->GetFormID();
                        ok = true;
                    }
                    Log(ok ? "QA_BOOK_WORLD_PLACED" : "QA_BOOK_OPEN_REFUSED");
                }
            }
        }
        else if (ready && protectionVerified && command == "bow") {
            ok = original.captured && !player->IsInCombat() && LongBow() &&
                 IronArrow() && original.bowCount >= 0 && original.arrowCount >= 0;
            if (ok) {
                if (original.bowCount == 0 && !original.addedBow) {
                    player->AddObjectToContainer(LongBow(), nullptr, 1, nullptr);
                    original.addedBow = true;
                }
                if (original.arrowCount < 30 && !original.addedArrows) {
                    player->AddObjectToContainer(IronArrow(), nullptr, 30, nullptr);
                    original.addedArrows = true;
                }
                ClearHand(player, true); ClearHand(player, false);
                auto* equip = RE::ActorEquipManager::GetSingleton();
                equip->EquipObject(player, LongBow(), nullptr, 1, Slot(false), false, true, false, true);
                equip->EquipObject(player, IronArrow(), nullptr, 1, nullptr, false, true, false, true);
                // EquipObject can settle on a later game frame. "ok" means
                // the bounded protected request was issued, NOT equipped.
                // Python must read fresh native bow_right+arrow_current before
                // it can inject any attack button.
                const bool immediate = player->GetEquippedObject(false) == LongBow() &&
                    player->GetCurrentAmmo() == IronArrow();
                Log(immediate ? "QA_BOW_EQUIP_IMMEDIATE" : "QA_BOW_EQUIP_PENDING");
            }
        }
        else if (ready && protectionVerified && command == "shout") {
            auto* shout = QAShout();
            ok = original.captured && !player->IsInCombat() && shout;
            if (ok) {
                if (!player->HasShout(shout)) {
                    player->AddShout(shout);
                    if (!player->HasShout(shout)) {
                        // The actor-level call did not teach it: use the base spell list.
                        if (auto* base = player->GetActorBase(); base && base->actorEffects)
                            base->actorEffects->AddShout(shout);
                    }
                    original.addedShout = !original.knowsShout && player->HasShout(shout);
                }
                // A shout without an unlocked word equips but never fires.
                if (auto* word = shout->variations[0].word; word && !original.wordUnlocked) {
                    auto* owner = player->AsActorValueOwner();
                    const float souls = owner->GetActorValue(RE::ActorValue::kDragonSouls);
                    word->SetPlayerKnows(true);
                    player->UnlockWord(word);
                    if (owner->GetActorValue(RE::ActorValue::kDragonSouls) != souls)
                        owner->SetActorValue(RE::ActorValue::kDragonSouls, souls);
                    original.wordUnlocked = true;
                    Log("QA_SHOUT_WORD_UNLOCKED");
                }
                RE::ActorEquipManager::GetSingleton()->EquipShout(player, shout);
                if (player->HasShout(shout) && SelectedPower(player) != shout) SelectedPower(player) = shout;
                SKSE::log::info("event=QA_SHOUT_DIAG has_shout={} current_is_qa={} added={} level={} tid={}",
                                player->HasShout(shout), SelectedPower(player) == shout,
                                original.addedShout, player->GetCurrentShoutLevel(), ::GetCurrentThreadId());
            }
        }
        else if (ready && protectionVerified && command == "equip") {
            auto* shield = QAShield();
            ok = original.captured && !player->IsInCombat() && shield && original.shieldCount >= 0;
            if (ok) {
                if (original.shieldCount == 0 && !original.addedShield) {
                    player->AddObjectToContainer(shield, nullptr, 1, nullptr);
                    original.addedShield = true;
                }
                ClearHand(player, true);
                RE::ActorEquipManager::GetSingleton()->EquipObject(player, shield, nullptr, 1,
                    nullptr, false, true, false, true);
                Log("QA_SHIELD_EQUIP_REQUESTED");
            }
        }
        else if (ready && protectionVerified && command == "talk") {
            ok = original.captured && !ui->GameIsPaused() && !player->IsInCombat() && TalkToVillager(player);
        }
        else if (ready && protectionVerified && (command == "activate" || command == "craft")) {
            ok = original.captured && !ui->GameIsPaused() && !ui->IsMenuOpen(RE::ContainerMenu::MENU_NAME);
            RE::TESObjectREFR* best = nullptr;
            if (ok) {
                float bestDistance = 1.0e30f;
                RE::TES::GetSingleton()->ForEachReferenceInRange(player, 3000.0f, [&](RE::TESObjectREFR* ref) {
                    if (!ref || ref == player || ref->IsDisabled() || ref->IsDeleted() || !ref->Is3DLoaded())
                        return RE::BSContainer::ForEachResult::kContinue;
                    auto* base = ref->GetBaseObject();
                    auto* bench = base && command == "craft" ? base->As<RE::TESFurniture>() : nullptr;
                    const int bench_type = bench ? static_cast<int>(bench->workBenchData.benchType.underlying()) : 0;
                    // 2 grindstone, 7 workbench: mods make camp seats and other odd places of the type a forge has
                    if (!base || !(command == "craft" ? bench_type == 2 || bench_type == 7 :
                                                        base->As<RE::TESObjectCONT>() != nullptr) || ref->IsLocked() || ref->IsCrimeToActivate())
                        return RE::BSContainer::ForEachResult::kContinue;
                    const float distance = ref->GetPosition().GetDistance(player->GetPosition());
                    if (distance < bestDistance) { bestDistance = distance; best = ref; }
                    return RE::BSContainer::ForEachResult::kContinue;
                });
                ok = best != nullptr;
                Log(ok ? "QA_ACTIVATE_TARGET_FOUND" : "QA_ACTIVATE_TARGET_MISSING");
            }
            if (ok) {
                ok = best->ActivateRef(player, 0, nullptr, 1, false);
                qaActivateIssued = ok;
                Log(ok ? "QA_ACTIVATE_REQUESTED" : "QA_ACTIVATE_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "combat_quiet") {
            // VERIFY-only: the disposable COC world may put the protected player
            // in combat with a Riverwood spawn before action QA. Only actors that target
            // the player are calmed (Aggression 0 + StopCombat, so they do not re-engage);
            // actors fighting one another are not touched. No arbitrary
            // actor IDs, commands, locations or parameters are accepted.
            ok = original.captured && !original.restoreRequested &&
                 IsQaProtected() && !ui->GameIsPaused();
            quietAffected = -1; quietCandidates = 0; quietPlayerStill = false;
            if (ok && player->IsInCombat()) {
                std::vector<RE::Actor*> aggressors;
                bool overflow = false;
                // Every actor that is in combat with the player as target, loaded or not and at any
                // distance (L1 r15: the 3D-loaded 3000-unit scan found none while the player stayed
                // in combat). Nothing else is touched.
                const auto consider = [&](const RE::ActorHandle& handle) {
                    auto* actor = ActorFromHandle(handle);
                    if (!actor || actor == player) return;
                    const bool hostile = actor->IsInCombat() && actor->IsCombatTarget(player);
                    ++quietCandidates;
                    if (!hostile) return;
                    SKSE::log::info("event=QA_COMBAT_CANDIDATE form_id={:08X} name=[{}] distance={:.0f} loaded={} "
                                    "in_combat={} targets_player={} tid={}",
                                    actor->GetFormID(), actor->GetName(), actor->GetDistance(player),
                                    actor->Is3DLoaded(), actor->IsInCombat(), hostile, ::GetCurrentThreadId());
                    if (std::find(aggressors.begin(), aggressors.end(), actor) != aggressors.end()) return;
                    if (aggressors.size() < 12) aggressors.push_back(actor);
                    else overflow = true;
                };
                if (auto* lists = RE::ProcessLists::GetSingleton()) {
                    for (auto* list : { &lists->highActorHandles, &lists->middleHighActorHandles,
                                        &lists->middleLowActorHandles, &lists->lowActorHandles })
                        for (auto& handle : *list) consider(handle);
                } else {
                    ok = false;
                }
                // Collect before mutating: never partially clear a crowd when
                // the bounded target set cannot be observed in full.
                if (overflow) { ok = false; Log("QA_COMBAT_TARGET_LIMIT"); }
                if (ok) {
                    for (auto* actor : aggressors) {
                        SKSE::log::info("event=QA_COMBAT_TARGET form_id={:08X} name=[{}] tid={}",
                                        actor->GetFormID(), actor->GetName(), ::GetCurrentThreadId());
                        if (actor != ActorFromHandle(dummyHandle)) {
                            if (auto* owner = actor->AsActorValueOwner()) owner->SetActorValue(RE::ActorValue::kAggression, 0.0f);
                            const auto ref = actor->GetFormID();
                            if (ambientAggressors.size() < 32 &&
                                std::find(ambientAggressors.begin(), ambientAggressors.end(), ref) == ambientAggressors.end())
                                ambientAggressors.push_back(ref);
                        }
                        actor->StopCombat();  // only an actor targeting the QA player
                    }
                    player->StopCombat();
                    quietAffected = static_cast<std::int32_t>(aggressors.size());
                    quietPlayerStill = player->IsInCombat();
                    SKSE::log::info("event=QA_COMBAT_QUIET_REQUESTED affected={} candidates={} "
                                    "player_still_in_combat={} tid={}",
                                    aggressors.size(), quietCandidates, quietPlayerStill, ::GetCurrentThreadId());
                }
            } else if (ok) {
                Log("QA_COMBAT_ALREADY_QUIET");
            }
            // ok = accepted, NOT a proof of calm. Python requires fresh
            // in_combat=false, camera XOR and four fast state replies.
        }
        else if (ready && protectionVerified && command == "spot") {
            // VERIFY-only: put the protected disposable player on the fixed open
            // road spot facing along the road. Refused far from the spot (wrong
            // world) or while paused; Python reads the position back from state.
            auto* cell = player->GetParentCell();
            const float dx = player->GetPositionX() - kSpotX, dy = player->GetPositionY() - kSpotY;
            ok = original.captured && !original.restoreRequested &&
                 IsQaProtected() && !ui->GameIsPaused() &&
                 cell && cell->IsExteriorCell() &&
                 std::sqrt(dx * dx + dy * dy) < kSpotMaxSourceDistance;
            const float turn = std::fabs(std::remainder(player->GetAngleZ() - kSpotYaw, kTwoPi));
            if (ok && std::sqrt(dx * dx + dy * dy) <= 15.0f && turn <= 0.05f &&
                std::fabs(player->GetPositionZ() - kSpotZ) <= 200.0f) {
                Log("QA_SPOT_KEPT");   // already there: no visible snap
            } else if (ok) {
                player->SetPosition(RE::NiPoint3(kSpotX, kSpotY, kSpotZ), true);
                player->SetAngle(RE::NiPoint3(0.0f, 0.0f, kSpotYaw));
                Log("QA_SPOT_REQUESTED");
            } else {
                Log("QA_SPOT_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "camera_frame") {
            // VERIFY-only: pin the third-person zoom at the farthest offset so the whole body
            // is framed. The original offsets are kept once for camera_unframe; Python reads
            // zoom_target/zoom_current back from state and fails closed otherwise.
            auto* camera = RE::PlayerCamera::GetSingleton();
            auto* third = ThirdPersonCameraState(camera);
            ok = original.captured && !original.restoreRequested && !ui->GameIsPaused() &&
                 third && camera->IsInThirdPerson();
            if (ok) {
                if (!originalZoom.captured) {
                    originalZoom = { true, third->targetZoomOffset, third->currentZoomOffset };
                }
                third->targetZoomOffset = kFrameZoom;
                third->currentZoomOffset = kFrameZoom;
                Log("QA_CAMERA_FRAME_REQUESTED");
            } else {
                Log("QA_CAMERA_FRAME_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "camera_unframe") {
            auto* camera = RE::PlayerCamera::GetSingleton();
            auto* third = ThirdPersonCameraState(camera);
            ok = third && originalZoom.captured;
            if (ok) {
                third->targetZoomOffset = originalZoom.target;
                third->currentZoomOffset = originalZoom.current;
                originalZoom.captured = false;
                Log("QA_CAMERA_UNFRAME_REQUESTED");
            } else {
                Log("QA_CAMERA_UNFRAME_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "camera_los") {
            // VERIFY-only, read-only: ray-cast from the live camera to the player's head and feet.
            los = ProbeCameraLos(player, RE::PlayerCamera::GetSingleton());
            ok = los.checked;
            Log(ok ? "QA_CAMERA_LOS_CHECKED" : "QA_CAMERA_LOS_UNAVAILABLE");
        }
        else if (ready && protectionVerified && command == "yaw_step") {
            // VERIFY-only: turn the protected QA player 30 degrees; the third-person camera follows.
            ok = original.captured && !original.restoreRequested && !ui->GameIsPaused();
            if (ok) {
                constexpr float kTwoPi = 6.2831853f;
                float yaw = std::fmod(player->GetAngleZ() + kYawStep, kTwoPi);
                if (yaw < 0.0f) yaw += kTwoPi;
                player->SetAngle(RE::NiPoint3(player->GetAngleX(), player->GetAngleY(), yaw));
                Log("QA_YAW_STEP_REQUESTED");
            } else {
                Log("QA_YAW_STEP_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "healing") {
            ok = original.captured && !player->IsInCombat() && Healing() && Slot(true);
            if (ok) {
                if (!player->HasSpell(Healing())) player->AddSpell(Healing());
                ClearHand(player, true); ClearHand(player, false);
                RE::ActorEquipManager::GetSingleton()->EquipSpell(player, Healing(), Slot(true));
                const bool immediate = player->GetEquippedObject(true) == Healing();
                Log(immediate ? "QA_HEALING_EQUIP_IMMEDIATE" : "QA_HEALING_EQUIP_PENDING");
                // Actual spell equip/cast is independently checked by Python
                // from subsequent protected native state replies.
            }
        }
        else if (ready && protectionVerified && command == "flames") {
            ok = original.captured && !original.equipmentRestored && !player->IsInCombat() && Flames() && Slot(true);
            if (ok) {
                if (!player->HasSpell(Flames())) { player->AddSpell(Flames()); Log("QA_FLAMES_ADDED"); }
                RE::ActorEquipManager::GetSingleton()->EquipSpell(player, Flames(), Slot(true));
                Log("QA_FLAMES_EQUIP_REQUESTED");
                player->DrawWeaponMagicHands(true);
                drawUntil = Clock::now() + std::chrono::seconds(3); drawUntilDrawn = false;
                ok = player->HasSpell(Flames()) && player->GetEquippedObject(true) == Flames();
                Log(ok ? "QA_FLAMES_EQUIP_VERIFIED" : "QA_FLAMES_EQUIP_UNVERIFIED");
            }
        }
        else if (ready && protectionVerified && command == "draw") {
            ok = original.captured && !original.equipmentRestored && Sword() && !player->IsInCombat();
            if (ok) {
                player->DrawWeaponMagicHands(true);
                drawUntil = Clock::now() + std::chrono::seconds(3); drawUntilDrawn = true;
                Log("QA_DRAW_REQUESTED");
            }
        }
        else if (ready && protectionVerified && command == "combat_spawn") {
            ok = CombatAllowed(ui);
            if (ok) { InstallPlayerGraphSink(player); ok = SpawnDummy(player); }
        }
        else if (ready && protectionVerified && command == "combat_engage") {
            ok = CombatAllowed(ui) && EngageDummy(player);
        }
        else if (ready && protectionVerified && command == "combat_heal") {
            ok = CombatAllowed(ui) && HealDummy();
        }
        else if (ready && protectionVerified && command == "combat_hp1") {
            ok = CombatAllowed(ui) && DummyToOneHealth();
        }
        else if (ready && protectionVerified && command == "combat_remove") {
            ok = CombatAllowed(ui);
            if (ok) CleanupCombatActors(player);
        }
        else if (ready && protectionVerified && command == "combat_horse") {
            ok = CombatAllowed(ui) && SpawnHorse(player);
        }
        else if (ready && protectionVerified && command == "combat_dodge") {
            // The dodge key (uDodgeKey=274) is a gamepad button: send TK Dodge's own graph event instead.
            ok = CombatAllowed(ui) && PlayerState(player)->GetAttackState() == RE::ATTACK_STATE_ENUM::kNone;
            if (ok) {
                InstallPlayerGraphSink(player);
                const bool accepted = player->NotifyAnimationGraph(kTkDodgeEvent);
                dodgeNotifyResult = accepted ? 1 : 0;
                Log(accepted ? "QA_COMBAT_DODGE_EVENT_ACCEPTED" : "QA_COMBAT_DODGE_EVENT_REFUSED");
            }
        }
        else if (ready && protectionVerified && command == "combat_mount") {
            ok = CombatAllowed(ui) && MountHorse(player);
        }
        else if (ready && protectionVerified && (command == "combat_weapon_1h" || command == "combat_weapon_2h" ||
                                                 command == "combat_weapon_unarmed")) {
            ok = CombatAllowed(ui) && Sword() && Greatsword() && original.greatswordCount >= 0;
            if (ok) {
                ClearHand(player, true); ClearHand(player, false);
                if (command == "combat_weapon_1h") {
                    EquipForm(player, Sword(), false);
                } else if (command == "combat_weapon_2h") {
                    if (original.greatswordCount == 0 && !original.addedGreatsword) {
                        player->AddObjectToContainer(Greatsword(), nullptr, 1, nullptr);
                        original.addedGreatsword = true;
                    }
                    EquipForm(player, Greatsword(), false);
                }
                // EquipObject can settle on a later game frame: Python reads right_weapon_type back.
                Log("QA_COMBAT_WEAPON_REQUESTED");
            }
        }
        else if (ready && protectionVerified && command == "combat_killmove_prep") {
            ok = CombatAllowed(ui);
            if (ok) { InstallPlayerGraphSink(player); ok = PrepKillMove(player); }
        }
        else if (ready && protectionVerified && command == "combat_killmove_restore") {
            ok = original.captured && !original.restoreRequested && RestoreKillMove(player);
        }
        else if (ready && protectionVerified && (command == "face_dummy" || command == "face_alvor" ||
                                                 command == "face_sigrid" || command == "face_khajiit")) {
            // SetPosition on a mounted player freezes the game: refuse.
            ok = CombatAllowed(ui) && !player->IsOnMount() &&
                 FrameFace(player, command == "face_dummy" ? 0 : command == "face_alvor" ? 1 : command == "face_sigrid" ? 2 : 3);
        }
        else if (ready && protectionVerified && command == "face_end") {
            ok = CombatAllowed(ui);
            if (ok) {
                EndFaceCamera(player);
                Log("QA_FACE_END");
            }
        }
        else if (ready && protectionVerified && (command == "l3_fly_on" || command == "l3_fly_off")) {
            ok = L3Fly(player, command == "l3_fly_on");
        }
        else if (ready && command == "perf_start") { PerfStart(); }
        else if (ready && command == "perf_stop") { perfActive.store(false); PerfCompute(); Log("QA_PERF_STOPPED"); }
        else if (ready && command == "perf_sample") { PerfCompute(); }
        else if (ready && command == "perf_reset") {
            perfActive.store(false);
            { std::lock_guard<std::mutex> lock(perfMutex); perfIntervalsMs.clear(); }
            PerfCompute();
        }
        else if (ready && (command == "vista_lock" || command == "vista_night" || command == "vista_release")) {
            ok = Vista(command != "vista_release", command == "vista_night" ? 23.0f : 12.0f);
        }
        else if (ready && command == "tour") { ok = protectionVerified && original.captured && TourCommand(player, argument); }
        else if (ready && command == "survey") { Survey(player); }
        else if (ready && command == "tpose_check") { CheckTPose(player); }
        else if (ready && command == "door_walk") { ok = protectionVerified && original.captured && ui && !ui->GameIsPaused() && RunDoorWalk(player); }
        else if (ready && command == "check_quests") { CheckQuests(); }
        else if (ready && (command == "camera_first" || command == "camera_third")) {
            auto* view = RE::PlayerCamera::GetSingleton();
            ok = view != nullptr;
            if (ok && command == "camera_first") view->ForceFirstPerson(); else if (ok) view->ForceThirdPerson();
        }
        else if (command == "menus_close") {
            auto* queue = RE::UIMessageQueue::GetSingleton();
            ok = ui && queue;
            if (ok) for (const auto name : kTourMenus) if (ui->IsMenuOpen(name)) queue->AddMessage(name, RE::UI_MESSAGE_TYPE::kForceHide, nullptr);
        }
        else if (ready && command == "hud_freeze_on") {
            UpdateHudCamDelta();
            auto* main = RE::Main::GetSingleton();
            ok = main != nullptr;
            if (ok) { main->GetRuntimeData().freezeTime = true; hudFrozenByQa = true; Log("QA_HUD_FREEZE_ON"); }
        }
        else if (ready && command == "hud_freeze_off") {
            auto* main = RE::Main::GetSingleton();
            ok = main != nullptr;
            if (ok) { main->GetRuntimeData().freezeTime = false; hudFrozenByQa = false; }
            if (hudMenusHiddenByQa && ui) { ui->ShowMenus(true); hudMenusHiddenByQa = false; }
            lastHudCamValid = false;
            Log("QA_HUD_FREEZE_OFF");
        }
        else if (ready && command == "tm_toggle") {
            UpdateHudCamDelta();
            ok = ui != nullptr;
            if (ok) {
                hudMenusHiddenByQa = !hudMenusHiddenByQa;
                ui->ShowMenus(!hudMenusHiddenByQa);
                Log(hudMenusHiddenByQa ? "QA_HUD_TM_OFF" : "QA_HUD_TM_ON");
            }
        }
        if (!ok) StopInputTrace();
        auto* tutorials = TutorialSetting();
        auto* camera = RE::PlayerCamera::GetSingleton();
        auto* controlMap = RE::ControlMap::GetSingleton();
        static const RE::BSFixedString readyWeaponEvent("Ready Weapon");
        static const RE::BSFixedString jumpEvent("Jump"), sprintEvent("Sprint"), forwardEvent("Forward");
        const auto readyWeapon = ReadKeyboardBinding(controlMap, readyWeaponEvent);
        const auto jump = ReadKeyboardBinding(controlMap, jumpEvent);
        const auto sprint = ReadKeyboardBinding(controlMap, sprintEvent);
        const auto forward = ReadKeyboardBinding(controlMap, forwardEvent);
        const bool readyWeaponOnR = readyWeapon.scan == 0x13, jumpOnSpace = jump.scan == 0x39, forwardOnW = forward.scan == 0x11;
        const bool movementEnabled = controlMap && controlMap->IsMovementControlsEnabled();
        const bool readyWeaponInputEnabled = readyWeaponOnR && readyWeapon.enabled && controlMap->IsFightingControlsEnabled();
        const bool jumpInputEnabled = jumpOnSpace && jump.enabled && controlMap->IsJumpingControlsEnabled();
        const bool sprintInputEnabled = forwardOnW && forward.enabled && sprint.enabled && sprint.scan != forward.scan && movementEnabled;
        auto* crosshair = RE::CrosshairPickData::GetSingleton();
        auto target = crosshair ? crosshair->GetActiveTarget().get() : RE::NiPointer<RE::TESObjectREFR>{};
        const bool aimActor = target && target->As<RE::Actor>();
        const float pitch = ready ? player->GetAngleX() : 0.0f;
        const auto stamina = ReadStamina(ready ? player : nullptr);
        const auto zoom = ReadZoom(camera);
        const auto body = fmt::format(
            R"({{"schema":"modops.qa-control.v1","pid":{},"request_id":"{}","command":"{}","ok":{},"ready":{},"protected":{},"tutorials_disabled":{},"sword_right":{},"left_empty":{},"flames_left":{},"in_combat":{},"third_person":{},"first_person":{},"weapon_drawn":{},"sprinting":{},"running":{},"sprint_scan":{},"moving_forward":{},"walking":{},"sneaking":{},"swimming":{},"sitting":{},"staggered":{},"control_map_present":{},"movement_controls_enabled":{},"ready_weapon_input_enabled":{},"jump_input_enabled":{},"sprint_input_enabled":{},"stamina_valid":{},"stamina_current":{},"stamina_max":{},"blocking":{},"casting_flames":{},"attack_state":{},"pitch":{},"aim_actor":{},"aim_known":{},"bindings_standard":{},"equipment_restored":{},"restored":{},"menu_blocked":{},"original_protected":{},"original_tutorials":{},"original_right":{},"original_left":{},"bow_right":{},"arrow_current":{},"healing_left":{},"casting_healing":{},"book_available":{},"activate_safe":{},"shout_ready":{},"book_menu_open":{},"inventory_menu_open":{},"magic_menu_open":{},"map_menu_open":{},"stats_menu_open":{},"journal_menu_open":{},"shout_equipped":{},"container_menu_open":{},"shield_worn":{},"activate_issued":{},"pos_x":{},"pos_y":{},"pos_z":{},"yaw":{},"zoom_valid":{},"zoom_target":{},"zoom_current":{},"zoom_framed_by_qa":{},"camera_x":{},"camera_y":{},"camera_z":{},"los_checked":{},"los_head_clear":{},"los_feet_clear":{}}})",
            ::GetCurrentProcessId(), id, command, ok, ready, IsQaProtected(),
            tutorials && !tutorials->GetBool(), ready && player->GetEquippedObject(false) == Sword(),
            ready && !player->GetEquippedObject(true), ready && player->GetEquippedObject(true) == Flames(),
            ready && player->IsInCombat(), camera && camera->IsInThirdPerson(), camera && camera->IsInFirstPerson(),
            ready && PlayerState(player)->IsWeaponDrawn(), ready && PlayerState(player)->IsSprinting(), ready && PlayerState(player)->IsRunning(), sprint.scan,
            ready && static_cast<bool>(PlayerState(player)->actorState1.movingForward), ready && PlayerState(player)->IsWalking(),
            ready && PlayerState(player)->IsSneaking(), ready && PlayerState(player)->IsSwimming(), ready && PlayerState(player)->IsSitting(),
            ready && PlayerState(player)->IsStaggered(), controlMap != nullptr, movementEnabled,
            readyWeaponInputEnabled, jumpInputEnabled, sprintInputEnabled,
            stamina.valid, stamina.valid ? stamina.current : 0.0f, stamina.valid ? stamina.maximum : 0.0f, ready && player->IsBlocking(),
            ready && Flames() && player->IsCasting(Flames()), ready ? static_cast<int>(PlayerState(player)->GetAttackState()) : 0,
            std::isfinite(pitch) ? pitch : 0.0f, aimActor, crosshair != nullptr, StandardBindings(controlMap, readyWeaponOnR, forwardOnW, jumpOnSpace),
            original.equipmentRestored, !original.captured,
            ui && (ui->GameIsPaused() || ui->IsMenuOpen(RE::MessageBoxMenu::MENU_NAME) || ui->IsMenuOpen(RE::Console::MENU_NAME)),
            original.god, original.tutorials, original.right, original.left,
            ready && player->GetEquippedObject(false) == LongBow(),
            ready && player->GetCurrentAmmo() == IronArrow(),
            ready && player->GetEquippedObject(true) == Healing(),
            ready && Healing() && player->IsCasting(Healing()),
            ready && QABook() && QAItemCount(player, QABook()) > 0,
            ready && target && target->GetBaseObject() &&
                (target->GetBaseObject()->As<RE::TESObjectDOOR>() ||
                 target->GetBaseObject()->As<RE::TESObjectCONT>()),
            ready && SelectedPower(player) && SelectedPower(player)->As<RE::TESShout>(),
            ui && ui->IsMenuOpen(RE::BookMenu::MENU_NAME),
            ui && ui->IsMenuOpen(RE::InventoryMenu::MENU_NAME),
            ui && ui->IsMenuOpen(RE::MagicMenu::MENU_NAME),
            ui && ui->IsMenuOpen(RE::MapMenu::MENU_NAME),
            ui && ui->IsMenuOpen(RE::StatsMenu::MENU_NAME),
            ui && ui->IsMenuOpen(RE::JournalMenu::MENU_NAME),
            ready && QAShout() && SelectedPower(player) == QAShout() && player->HasShout(QAShout()),
            ui && ui->IsMenuOpen(RE::ContainerMenu::MENU_NAME),
            ready && QAShield() && player->GetWornArmor(QAShield()->GetFormID()) != nullptr,
            qaActivateIssued,
            ready ? player->GetPositionX() : 0.0f, ready ? player->GetPositionY() : 0.0f,
            ready ? player->GetPositionZ() : 0.0f, ready ? player->GetAngleZ() : 0.0f,
            zoom.valid, zoom.valid ? zoom.target : 0.0f, zoom.valid ? zoom.current : 0.0f,
            originalZoom.captured,
            los.x, los.y, los.z, los.checked, los.headClear, los.feetClear);
        std::string full = body, ambient;
        for (const auto ref : ambientAggressors) ambient += fmt::format(R"({}"{:08X}")", ambient.empty() ? "" : ",", ref);
        if (!full.empty() && full.back() == '}') {
            full.pop_back();
            full += "," + CombatFields(ready ? player : nullptr, ready) +
                fmt::format(R"(,"l3_fly":{},"speed_mult":{})", l3.fly,
                            ready ? player->AsActorValueOwner()->GetActorValue(RE::ActorValue::kSpeedMult) : 0.0f) +
                fmt::format(R"(,"vista_locked":{},"vista_weather":{},"vista_hour":{})", vistaLocked.load(),
                            VistaWeatherID(), VistaHour()) +
                fmt::format(R"(,"quiet_affected":{},"quiet_candidates":{},"quiet_player_still_in_combat":{},"restore_failed_terms":{})",
                            quietAffected, quietCandidates, quietPlayerStill, restoreFailedTerms) +
                fmt::format(R"(,"ambient_aggressors":[{}],"dummy_factions_ok":{},"shout_level":{})", ambient, dummyFactionsOk,
                            ready ? player->GetCurrentShoutLevel() : -1) +
                fmt::format(R"(,"weapon_state":{},"bow_fire_events":{},"jump_events":{},"dialogue_menu_open":{},"crafting_menu_open":{},"wait_menu_open":{})",
                            ready ? static_cast<int>(PlayerState(player)->GetWeaponState()) : -1, bowFireEvents.load(), jumpEvents.load(),
                            ui && ui->IsMenuOpen(RE::DialogueMenu::MENU_NAME), ui && ui->IsMenuOpen(RE::CraftingMenu::MENU_NAME),
                            ui && ui->IsMenuOpen(RE::SleepWaitMenu::MENU_NAME)) +
                // Visit readback: identity of the loaded cell/worldspace (0 when not ready or interior).
                fmt::format(R"(,"cell_form_id":{},"cell_exterior":{},"worldspace_form_id":{},"hud_frozen":{},"hud_menus_hidden":{},"hud_cam_delta":{})",
                            ready ? player->GetParentCell()->GetFormID() : 0u,
                            ready && player->GetParentCell()->IsExteriorCell(),
                            ready && player->GetWorldspace() ? player->GetWorldspace()->GetFormID() : 0u,
                            hudFrozenByQa, hudMenusHiddenByQa, Finite(hudCamDelta));
            std::string open;
            for (const auto name : kTourMenus) if (ui && ui->IsMenuOpen(name)) open += fmt::format(R"({}"{}")", open.empty() ? "" : ",", name);
            full += fmt::format(R"(,"open_menus":[{}])", open) + (command == "survey" && ok && !surveyFields.empty() ? surveyFields : "") +
                ((command == "tpose_check" || command == "door_walk" || command == "check_quests") && !qaV1113Fields.empty() ? qaV1113Fields : "") + "}";
        }
        return { id, command, full, ok, seen, queued, run };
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
        { std::ifstream input(requestPath); input >> id >> command >> std::ws; std::getline(input, extra); }
        const bool tourText = command == "tour" && !extra.empty() && std::ranges::all_of(extra, [](unsigned char c) {
            return std::isalnum(c) || c == ' ' || c == '_' || c == '.' || c == '-' || c == '@' || c == '/';
        });
        if (id.size() != 32 || (!tourText && (command == "tour" || !extra.empty())) || id.find_first_not_of("0123456789abcdef") != std::string::npos) return;
        if (command != "prepare" && command != "state" && command != "flames" && command != "draw" &&
            command != "bow" && command != "healing" && command != "book" &&
            command != "open_book" && command != "equipment_restore" && command != "restore" &&
            command != "shout" && command != "equip" && command != "activate" &&
            command != "combat_quiet" && command != "spot" &&
            command != "camera_frame" && command != "camera_unframe" &&
            command != "camera_los" && command != "yaw_step" &&
            command != "combat_spawn" && command != "combat_engage" && command != "combat_heal" &&
            command != "combat_hp1" && command != "combat_remove" && command != "combat_horse" &&
            command != "combat_mount" && command != "combat_dodge" && command != "combat_weapon_1h" && command != "combat_weapon_2h" &&
            command != "combat_weapon_unarmed" && command != "combat_killmove_prep" && command != "combat_killmove_restore" &&
            command != "face_dummy" && command != "face_alvor" &&
            command != "face_sigrid" && command != "face_khajiit" && command != "face_end" && command != "perf_start" &&
            command != "talk" && command != "craft" && command != "vista_night" &&
            command != "perf_stop" && command != "perf_sample" && command != "perf_reset" &&
            command != "vista_lock" && command != "vista_release" &&
            command != "tour" && command != "survey" && command != "menus_close" &&
            command != "tpose_check" && command != "door_walk" && command != "check_quests" &&
            command != "camera_first" && command != "camera_third" &&
            command != "l3_fly_on" && command != "l3_fly_off") return;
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
            if (completedControl) return;  // finished since the check above: publish it on the next tick, never run it twice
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
        const auto task = [id, command, extra, seen = seenAt, queued, generation] {
            const auto run = Clock::now();
            const auto tid = ::GetCurrentThreadId();
            {
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (controlClaimed == generation) return;   // the other queue already ran it
                if (generation != controlGeneration) {
                    SKSE::log::info("event=QA_CONTROL_TASK_SUPERSEDED request={} tid={}", id, ::GetCurrentThreadId());
                    return;
                }
                controlClaimed = generation;
            }
            SKSE::log::info("event=QA_CONTROL_TASK_RUN request={} queue_to_run_ms={} tid={}", id,
                            std::chrono::duration_cast<std::chrono::milliseconds>(run-queued).count(), tid);
            try {
                auto result = BuildControlReply(id, command, extra, seen, queued, run);
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation == controlGeneration) {
                    completedControl = std::move(result);
                    controlPending = false;
                }
            } catch (const std::exception& ex) {
                StopInputTrace();
                SKSE::log::error("event=QA_CONTROL_TASK_FAILED request={} error={} tid={}", id, ex.what(), tid);
                std::lock_guard<std::mutex> lock(controlResultMutex);
                if (generation == controlGeneration) {
                    // Answer once with a fixed text (never ex.what() inside JSON): the same request must not run again.
                    completedControl = ControlResult{ id, command,
                        R"({"schema":"modops.qa-control.v1","pid":)" + std::to_string(::GetCurrentProcessId()) +
                            R"(,"request_id":")" + id + R"(","command":")" + command +
                            R"(","ok":false,"ready":false,"error":"NATIVE_TASK_EXCEPTION"})", false, seen, queued, run };
                    controlPending = false;
                }
            }
        };
        // World edits belong in the main loop's task pool: UI tasks run on render workers beside the simulation.
        // Only the UI queue is proven to drain while the game is paused or loading, so it answers there.
        taskInterface->AddTask(task);
        taskInterface->AddUITask([task] {
            if (auto* ui = RE::UI::GetSingleton(); ui && ui->GameIsPaused()) task();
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
        StartInputTraceWriter();
        char seconds[8]{};  // the tour is the long run: it asks for a longer session, never a shorter one
        ::GetEnvironmentVariableA("DBW_QA_S", seconds, sizeof(seconds));
        const auto stopAt = Clock::now() + std::chrono::seconds(std::clamp(std::atoi(seconds), 900, 14400));
        std::thread poster([stopAt] {
            std::uint32_t pollTick = 0;
            while (Clock::now() < stopAt) {
                std::this_thread::sleep_for(std::chrono::milliseconds(15));
                const auto current = phase.load();
                if (current != Phase::Done && current != Phase::Failed && (pollTick++ % 7) == 0) PostPoll();
                PostControl();
            }
            controlExpired.store(true);
            StopInputTrace();
            inputTraceWriterStop.store(true);
            taskInterface->AddTask([] { RestoreAll(); Log("QA_NATIVE_SESSION_EXPIRED"); });
        });
        poster.detach();
        Log("QA_CLOCK_POSTER_STARTED");
    }

    bool PrepareSurvivalPrompt()
    {
        // VERIFY-only, before the main-menu COC creates the disposable world.
        // Resolve by local FormID + file, never by a load-order-dependent ID.
        auto* data = RE::TESDataHandler::GetSingleton();
        if (!data) {
            Log("QA_SURVIVAL_DATA_UNVERIFIED");
            return false;
        }
        constexpr auto file = "ccQDRSSE001-SurvivalMode.esl";
        auto* prompted = data->LookupForm<RE::TESGlobal>(0x8DF, file);
        if (!prompted) {
            Log("QA_SURVIVAL_PROMPT_ABSENT");
            return true;
        }
        auto* enabled = data->LookupForm<RE::TESGlobal>(0x826, file);
        auto* toggle = data->LookupForm<RE::TESGlobal>(0x828, file);
        if (!enabled || !toggle) {
            Log("QA_SURVIVAL_MODE_UNVERIFIED");
            return false;
        }
        if (enabled->value != 0.0f || toggle->value != 0.0f) {
            Log("QA_SURVIVAL_MODE_NOT_OFF");
            return false;
        }
        prompted->value = 1.0f;
        Log("QA_SURVIVAL_PROMPT_MARKED");
        return true;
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
        if (!PrepareSurvivalPrompt()) {
            Stop("QA_CONSOLE_NOT_READY survival_state_unverified");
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
        // Later kDataLoaded handlers can run for minutes; count 180s from the first main-thread poll.
        if (deadline == Clock::time_point{}) {
            deadline = Clock::now() + kTimeout;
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
                    // The rendered menu is the screenshot target: hold the console back for a
                    // fixed settle so VERIFY can photograph the genuine menu after this event.
                    static Clock::time_point menuReadyAt{};
                    if (menuReadyAt == Clock::time_point{}) {
                        menuReadyAt = Clock::now();
                        Log("QA_MAIN_MENU_READY");
                    }
                    if (Clock::now() - menuReadyAt < kMenuSettle) return;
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
        if (!message) return;
        if (message->type == SKSE::MessagingInterface::kPreLoadGame) {
            if (playerGraphSinkInstalled) {
                if (auto* player = RE::PlayerCharacter::GetSingleton(); ActorUsable(player)) {
                    player->RemoveAnimationGraphEventSink(&playerGraphSink);
                }
                playerGraphSinkInstalled = false;
            }
            if (dummySinkFor != 0) {
                if (auto* dummy = ActorFromHandle(dummyHandle); ActorUsable(dummy) && dummySinkFor == dummy->GetFormID()) {
                    dummy->RemoveAnimationGraphEventSink(&dummyGraphSink);
                }
                dummySinkFor = 0;
            }
            dummyHandle = RE::ActorHandle();
            horseHandle = RE::ActorHandle();
            faceFrozenHandle = RE::ActorHandle();
            dummyAiHeld = dummyEngaged = dummyFrozenForFace = combatNoTgm = false;
            courierDisabled = false;
            killMoveState = KillMoveState{};
            Log("QA_PRELOAD_SINKS_DETACHED");
            return;
        }
        if (message->type == SKSE::MessagingInterface::kPostLoadGame) {
            playerGraphSinkInstalled = false;
            dummySinkFor = 0;
            courierDisabled = false;
            killMoveState = KillMoveState{};
            Log("QA_POSTLOAD_STATE_RESET");
            return;
        }
        if (message->type != SKSE::MessagingInterface::kDataLoaded) {
            return;
        }
        bool expected = false;
        if (!entered.compare_exchange_strong(expected, true)) {
            Log("QA_DUPLICATE_DATA_LOADED_IGNORED");
            return;
        }
        deadline = Clock::time_point{};
        if (auto directory = SKSE::log::log_directory()) {
            const auto prefix = "ModOpsQACoc-" + std::to_string(::GetCurrentProcessId());
            inputTracePath = *directory / "ModOpsQACoc.trace.log";
            requestPath = *directory / (prefix + ".request");
            replyPath = *directory / (prefix + ".reply");
            std::error_code ec;
            std::filesystem::remove(requestPath, ec);
            std::filesystem::remove(replyPath, ec);
        }
        phase.store(Phase::AwaitMainMenu);
        Log("QA_DATA_LOADED_ARMED");
        PostPoll();  // one initial check, never self-queued from Poll()
        if (taskInterface) {
            // first main-thread task tick runs after every kDataLoaded handler, so the 900 s clock excludes load time
            taskInterface->AddTask([] {
                try {
                    StartClockPoster();
                } catch (const std::system_error&) {
                    inputTraceWriterStop.store(true);
                    StopInputTrace();
                    Stop("QA_MENU_NOT_READY clock_poster_start_failed");
                }
            });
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
    char armed[4]{};
    if (::GetEnvironmentVariableA("DBW_QA", armed, sizeof(armed)) != 1 || armed[0] != '1') {
        Log("QA_NOT_ARMED");   // a normal game: no listener, no thread, no input
        return true;
    }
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
