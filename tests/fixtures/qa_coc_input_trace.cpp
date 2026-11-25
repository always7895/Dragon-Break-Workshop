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

// NATIVE_FUNCTIONS

int main() {
 InstallInputTraceSink();
 if (inputTraceSinkInstalled.load()) return 8;
 RE::BSInputDeviceManager::available=true;
 InstallInputTraceSink(); InstallInputTraceSink();
 if (!inputTraceSinkInstalled.load() || RE::BSInputDeviceManager::GetSingleton()->registrations!=1) return 9;
 RE::ButtonEvent forward(17,"Forward",1,0), alt(56,"Sprint",1,0);
 forward.next=&alt;
 RE::InputEvent* head=&forward;
 inputTraceSink.ProcessEvent(&head,nullptr);
 if (!traceOutput.str().empty()) return 1;
 StartInputTrace();
 insideCallback=true; inputTraceSink.ProcessEvent(&head,nullptr); insideCallback=false;
 if (!traceOutput.str().empty() || inputTraceSize!=2 || loggedInsideCallback) return 2;
 DrainInputTrace(traceOutput);
 if (traceOutput.str().find("user_event=[Forward]")==std::string::npos || traceOutput.str().find("user_event=[Sprint]")==std::string::npos || traceOutput.str().find("event_epoch_ms=0")!=std::string::npos) return 10;
 forward.held=.2f; alt.held=.2f;
 inputTraceSink.ProcessEvent(&head,nullptr);
 auto count=inputTraceSize;
 inputTraceSink.ProcessEvent(&head,nullptr);
 if (inputTraceSize!=count) return 3;
 forward.value=0; forward.held=2; alt.value=0; alt.held=2;
 inputTraceSink.ProcessEvent(&head,nullptr);
 if (inputTraceSize!=count+2) return 4;
 DrainInputTrace(traceOutput);
 if (traceOutput.str().find("value=0 held_duration=2")==std::string::npos) return 11;
 forward.device=RE::INPUT_DEVICE::kMouse; forward.next=nullptr;
 count=inputTraceSize; inputTraceSink.ProcessEvent(&head,nullptr);
 if (inputTraceSize!=count) return 5;
 forward.device=RE::INPUT_DEVICE::kKeyboard;
 inputTraceMutex.lock();
 std::thread contended([&] { inputTraceSink.ProcessEvent(&head,nullptr); });
 contended.join(); inputTraceMutex.unlock();
 if (!inputTraceDropped.load()) return 12;
 for (int i=0;i<600;++i) inputTraceSink.ProcessEvent(&head,nullptr);
 if (inputTraceCount!=512 || !inputTraceDropped.load() || loggedInsideCallback) return 6;
 DrainInputTrace(traceOutput);
 if (traceOutput.str().find("event=QA_INPUT_TRACE_OVERFLOW")==std::string::npos) return 14;
 auto firstOverflow=traceOutput.str().find("event=QA_INPUT_TRACE_OVERFLOW");
 for (int i=0;i<20;++i) inputTraceSink.ProcessEvent(&head,nullptr);
 DrainInputTrace(traceOutput);
 if (traceOutput.str().find("event=QA_INPUT_TRACE_OVERFLOW",firstOverflow+1)!=std::string::npos) return 17;
 StopInputTrace();
 if (inputTraceEnabled.load() || inputTraceSinkInstalled.load() ||
     RE::BSInputDeviceManager::GetSingleton()->registrations!=0) return 13;
 DrainInputTrace(traceOutput);
 inputTraceSink.ProcessEvent(&head,nullptr);
 if (inputTraceSize!=0) return 7;
 InstallInputTraceSink(); StartInputTrace(); StopInputTrace(); StopInputTrace();
 if (inputTraceSinkInstalled.load() || RE::BSInputDeviceManager::GetSingleton()->registrations!=0) return 15;
 controlExpired.store(true); InstallInputTraceSink(); StartInputTrace();
 if (inputTraceEnabled.load() || inputTraceSinkInstalled.load()) return 16;
 return 0;
}
