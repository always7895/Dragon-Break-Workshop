
#include <Windows.h>
#include <atomic>
#include <algorithm>
#include <chrono>
#include <functional>
#include <iostream>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <thread>
thread_local DWORD simulatedTid=63556;
DWORD SimulatedThreadId(){return simulatedTid;}
#define GetCurrentThreadId SimulatedThreadId
using Clock=std::chrono::steady_clock;
namespace SKSE{namespace log{
template<class...T>void info(const char*,T&&...){}
template<class...T>void error(const char*,T&&...){}
}}
void require(bool value,const char* message){if(!value)throw std::runtime_error(message);}
std::vector<std::string> events;
void Log(std::string_view s){events.emplace_back(s);}
enum class Phase{Idle,AwaitMainMenu,AwaitConsole,Submitting,Done,Failed};
std::atomic<Phase>phase{Phase::AwaitMainMenu};
std::atomic<bool> pollPending{false};
bool menuSinkInstalled=false;
Clock::time_point deadline=Clock::now()+std::chrono::seconds(180);
constexpr auto kMenuSettle=std::chrono::milliseconds(0);  // the dispatch fixture has no simulated clock
constexpr auto kCommand="coc riverwood";
constexpr auto kCommandEntry="_global.Console.ConsoleInstance.CommandEntry.text";
int menuSignal=0, gameAccess=0, enters=0;
std::string command;
void access(){require(simulatedTid==63556 || simulatedTid==45816 || simulatedTid==13136,"unexpected task thread");++gameAccess;}
namespace RE{
struct MainMenu{static constexpr auto MENU_NAME="MainMenu";};
struct Console{static constexpr auto MENU_NAME="Console";};
struct LoadWaitSpinner{static constexpr auto MENU_NAME="Spinner";};
struct MenuOpenCloseEvent{};
struct TESGlobal { float value=0; };
struct TESDataHandler {
 bool installed=false, available=true, modeAvailable=true;
 TESGlobal prompted, enabled, toggle;
 static TESDataHandler* GetSingleton() { static TESDataHandler data; return data.available ? &data : nullptr; }
 template<class T> T* LookupForm(unsigned id, std::string_view file) {
  require(file=="ccQDRSSE001-SurvivalMode.esl", "incorrect survival plugin");
  if (!installed) return nullptr;
  if (id==0x8DF) return &prompted;
  if (!modeAvailable) return nullptr;
  if (id==0x826) return &enabled;
  if (id==0x828) return &toggle;
  return nullptr;
 }
};
struct GFxValue{};
struct GFxKey{enum class Code{kKP_Enter};};
struct GFxEvent{enum class EventType{kKeyDown};};
struct GFxKeyEvent{GFxKey::Code keyCode;GFxEvent::EventType type;int asciiCode;};
struct GFxMovieView{enum class HEResult{kHandled,kNotHandled};};
struct Movie{
 bool GetVariable(GFxValue*,const char*){access();return true;}
 bool SetVariable(const char*,const char*value){access();command=value;return true;}
 GFxMovieView::HEResult HandleEvent(const GFxKeyEvent&){access();++enters;return GFxMovieView::HEResult::kHandled;}
};
struct Menu{std::shared_ptr<Movie>uiMovie=std::make_shared<Movie>();};
struct UI{
 bool console=false;
 static UI* GetSingleton(){access();static UI value;return &value;}
 bool IsMenuOpen(std::string_view name){access();return name==MainMenu::MENU_NAME||(name==Console::MENU_NAME&&console);}
 template<class T>std::shared_ptr<Menu>GetMenu(){access();return std::make_shared<Menu>();}
 template<class T>void AddEventSink(int*){access();}
};
enum class UI_MESSAGE_TYPE{kShow,kHide};
struct UIMessageQueue{
 static UIMessageQueue*GetSingleton(){access();static UIMessageQueue value;return &value;}
 void AddMessage(const char*,UI_MESSAGE_TYPE type,void*){access();UI::GetSingleton()->console=type==UI_MESSAGE_TYPE::kShow;}
};
}
struct Tasks{
 std::mutex queueMutex;
 std::vector<std::function<void()>>queue;
 std::vector<std::function<void()>>uiQueue;
 void AddTask(std::function<void()>task){
  std::lock_guard<std::mutex> lock(queueMutex);
  queue.push_back(std::move(task));
 }
 void AddUITask(std::function<void()>task){
  uiQueue.push_back(std::move(task));
 }
}tasks;
Tasks*taskInterface=&tasks;
namespace SKSE { Tasks* GetTaskInterface() { return &tasks; } }
void Stop(std::string_view message){Log(message);phase=Phase::Failed;}
void Poll();

// NATIVE_FUNCTIONS

int main(int argc, char** argv) {
 require(argc==2,"scenario missing");
 const std::string scenario=argv[1];
 auto* survival=RE::TESDataHandler::GetSingleton();
 survival->installed=scenario!="absent";
 if (scenario=="enabled") survival->enabled.value=1;
 if (scenario=="missing_mode") survival->modeAvailable=false;
 if (scenario=="missing_data") survival->available=false;
 require(simulatedTid==63556,"unexpected plugin load thread");
 simulatedTid=67532;
 PostPoll();
 std::unique_lock<std::mutex> uiLock(tasks.queueMutex);
 std::this_thread::sleep_for(std::chrono::milliseconds(1100));
 std::thread poster([] { simulatedTid=67532; PostPoll(); });
 poster.join();
 auto ready=std::move(tasks.queue); tasks.queue.clear();
 require(ready.size()==1,"delayed check was replaced or duplicated");
 simulatedTid=63556;
 ready[0]();
 require(phase==Phase::AwaitConsole && gameAccess>0,
         "delayed check failed to reach console");
 uiLock.unlock();
 simulatedTid=67532; PostPoll();
 {
  std::lock_guard<std::mutex> lock(tasks.queueMutex);
  require(tasks.queue.size()==1,"next menu check missing");
  simulatedTid=45816;
  tasks.queue[0]();
 }
 require(phase==Phase::Submitting && tasks.uiQueue.size()==1,"console submission not queued");
 simulatedTid=13136; tasks.uiQueue[0]();
 if (scenario=="enabled" || scenario=="missing_mode" || scenario=="missing_data") {
  require(phase==Phase::Failed && enters==0 && survival->prompted.value==0,
          "enabled Survival Mode must fail closed before mutation/COC");
  require(survival->enabled.value==(scenario=="enabled" ? 1.0f : 0.0f) &&
          survival->toggle.value==0,"mode globals changed");
  return 0;
 }
 require(phase==Phase::Done && enters==1 && command=="coc riverwood",
         "console did not submit exactly one COC");
 require(survival->prompted.value==(scenario=="present" ? 1.0f : 0.0f), "prompt flag mismatch");
 require(survival->enabled.value==0 && survival->toggle.value==0,"mode globals changed");
 const auto expected=scenario=="present" ? "QA_SURVIVAL_PROMPT_MARKED" : "QA_SURVIVAL_PROMPT_ABSENT";
 require(std::find(events.begin(),events.end(),expected)!=events.end(),"missing survival evidence event");
 Poll(); SubmitOnUI();
 require(enters==1,"COC was submitted twice");
 return 0;
}
