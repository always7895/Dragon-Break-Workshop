#define NOMINMAX
#include <Windows.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>
#include <vector>
#include <sstream>
#include <fstream>
#include <filesystem>
#include <chrono>

std::atomic<bool> controlExpired{false};
std::filesystem::path inputTracePath;
std::vector<std::string> logs;
void Log(std::string_view event) { logs.emplace_back(event); }
std::ostringstream traceOutput;
bool insideCallback=false, loggedInsideCallback=false;
namespace RE {
enum class BSEventNotifyControl { kContinue };
enum class INPUT_DEVICE { kKeyboard, kMouse };
template<class T> class BSTEventSource {};
template<class T> class BSTEventSink {
public:
 virtual BSEventNotifyControl ProcessEvent(const T*, BSTEventSource<T>*)=0;
};
struct BSInputDeviceManager {
 static bool available;
 int registrations=0;
 static BSInputDeviceManager* GetSingleton() { static BSInputDeviceManager manager; return available ? &manager : nullptr; }
 template<class T> void AddEventSink(T*) { ++registrations; }
 template<class T> void RemoveEventSink(T*) { --registrations; }
};
bool BSInputDeviceManager::available=false;
struct Name { std::string text; const char* c_str() const { return text.c_str(); } };
struct ButtonEvent;
struct InputEvent {
 InputEvent* next=nullptr;
 INPUT_DEVICE device=INPUT_DEVICE::kKeyboard;
 virtual ~InputEvent()=default;
 INPUT_DEVICE GetDevice() const { return device; }
 virtual ButtonEvent* AsButtonEvent() { return nullptr; }
};
struct ButtonEvent : InputEvent {
 unsigned id; Name name; float value, held;
 ButtonEvent(unsigned key, const char* event, float v, float h) : id(key),name{event},value(v),held(h) {}
 ButtonEvent* AsButtonEvent() override { return this; }
 unsigned GetIDCode() const { return id; }
 float Value() const { return value; }
 float HeldDuration() const { return held; }
 const Name& GetUserEvent() const { return name; }
};
}


std::atomic<bool> writerBlocked{false}, releaseWriter{false}, writerExited{false};
std::string capturedTrace;
struct BlockingBuffer : std::streambuf {
 int overflow(int c) override {
  writerBlocked.store(true);
  while (!releaseWriter.load()) Sleep(1);
  capturedTrace.push_back(static_cast<char>(c));
  return c;
 }
};
struct BlockingStream : std::ostream {
 BlockingBuffer buffer;
 BlockingStream() : std::ostream(&buffer) {}
 ~BlockingStream() { writerExited.store(true); }
};
// NATIVE_FUNCTIONS
using Clock = std::chrono::steady_clock;
enum class Phase { Done, Failed };
std::atomic<Phase> phase{Phase::Done};
std::atomic<int> controlCalls{0}, restoreQueued{0}, restored{0};
void PostPoll() {}
void PostControl() { ++controlCalls; }
void RestoreAll() { ++restored; }
struct Tasks { template<class F> void AddTask(F f) { ++restoreQueued; f(); } } tasks;
Tasks* taskInterface=&tasks;
// POSTER_FUNCTION
int main() {
 RE::BSInputDeviceManager::available=true;
 InstallInputTraceSink(); StartInputTrace();
 RE::ButtonEvent forward(17,"Forward",1,0); RE::InputEvent* head=&forward;
 for (int i=0;i<600;++i) inputTraceSink.ProcessEvent(&head,nullptr);
 if (!inputTraceDropped.load()) return 3;
 StartClockPoster();
 auto limit=Clock::now()+std::chrono::seconds(3);
 while (!writerBlocked.load() && Clock::now()<limit) Sleep(1);
 if (!writerBlocked.load()) { releaseWriter.store(true); return 1; }
 while ((!controlExpired.load() || !restoreQueued.load() || !restored.load()) && Clock::now()<limit) Sleep(1);
 bool passed=controlExpired.load() && !inputTraceEnabled.load() && !inputTraceSinkInstalled.load() &&
   RE::BSInputDeviceManager::GetSingleton()->registrations==0 && controlCalls.load()>0 &&
   restoreQueued.load()==1 && restored.load()==1 && !releaseWriter.load();
 releaseWriter.store(true);
 while (!writerExited.load() && Clock::now()<limit) Sleep(1);
 return passed && writerExited.load() &&
   capturedTrace.find("event=QA_INPUT_TRACE_STOPPED")!=std::string::npos &&
   capturedTrace.find("event=QA_INPUT_TRACE_OVERFLOW")!=std::string::npos ? 0 : 2;
}
