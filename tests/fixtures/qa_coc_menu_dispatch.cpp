
#include <Windows.h>
#include <atomic>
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
thread_local DWORD simulatedTid=40372;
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
std::atomic<DWORD>uiThreadId{0};
std::mutex pollMutex;
bool pollPending=false,menuSinkInstalled=false;
std::uint64_t pollGeneration=0;
Clock::time_point pollQueuedAt{},deadline=Clock::now()+std::chrono::seconds(180);
constexpr auto kCommand="coc riverwood";
constexpr auto kCommandEntry="_global.Console.ConsoleInstance.CommandEntry.text";
int menuSignal=0, gameAccess=0, enters=0;
std::string command;
void access(){require(simulatedTid==13136,"game access on wrong thread");++gameAccess;}
namespace RE{
struct MainMenu{static constexpr auto MENU_NAME="MainMenu";};
struct Console{static constexpr auto MENU_NAME="Console";};
struct LoadWaitSpinner{static constexpr auto MENU_NAME="Spinner";};
struct MenuOpenCloseEvent{};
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
 std::atomic<bool> entering{false};
 std::vector<std::function<void()>>queue;
 void AddUITask(std::function<void()>task){
  entering=true;
  std::lock_guard<std::mutex> lock(queueMutex);
  queue.push_back(std::move(task));
 }
}tasks;
Tasks*taskInterface=&tasks;
void Stop(std::string_view message){Log(message);phase=Phase::Failed;}
void Poll();

// NATIVE_FUNCTIONS

int main() {
 require(simulatedTid==40372 && uiThreadId==0,"plugin load must not anchor");
 simulatedTid=60836;
 PostPoll();
 { std::lock_guard<std::mutex> lock(pollMutex); pollQueuedAt=Clock::now()-std::chrono::seconds(2); }
 std::unique_lock<std::mutex> uiLock(tasks.queueMutex);
 tasks.entering=false;
 std::thread poster([] { simulatedTid=60836; PostPoll(); });
 auto until=Clock::now()+std::chrono::seconds(10);
 while(!tasks.entering.load() && Clock::now()<until) std::this_thread::yield();
 require(tasks.entering,"replacement did not wait on UI queue lock");
 auto ready=std::move(tasks.queue); tasks.queue.clear();
 require(ready.size()==1,"original check missing");
 simulatedTid=13136;
 ready[0]();
 require(uiThreadId==13136 && phase==Phase::AwaitConsole && gameAccess>0,
         "original check failed to reach console while enqueue waited");
 uiLock.unlock(); poster.join();
 {
  std::lock_guard<std::mutex> lock(tasks.queueMutex);
  require(tasks.queue.size()==1,"replacement missing");
  tasks.queue[0]();
 }
 require(phase==Phase::Done && enters==1 && command=="coc riverwood",
         "console did not submit exactly one COC");
 Poll(); SubmitOnUI();
 require(enters==1,"COC was submitted twice");
 return 0;
}
