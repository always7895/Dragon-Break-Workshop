#include <cmath>
#include <limits>
#include <cstdlib>
namespace RE {
enum class ActorValue { kStamina };
struct ActorValueOwner {
 virtual ~ActorValueOwner() = default;
 virtual float GetActorValue(ActorValue) { std::abort(); }
};
struct ActorState { struct { bool movingForward = false; } actorState1; bool running = false; bool IsRunning() const { return running; } };
struct ActualOwner : ActorValueOwner {
 float value = 83.0f;
 float GetActorValue(ActorValue which) override { if (which != ActorValue::kStamina) std::abort(); return value; }
};
struct PlayerCharacter : ActorValueOwner, ActorState {
 ActualOwner actualOwner;
 ActorState actualState;
 ActorValueOwner* AsActorValueOwner() { return &actualOwner; }
 ActorState* AsActorState() { return &actualState; }
 float GetActorValueMax(ActorValue which) { if (which != ActorValue::kStamina) std::abort(); return 120.0f; }
};
}
// NATIVE_FUNCTIONS
int main() {
 RE::PlayerCharacter player;
 player.actualState.running=true; player.actualState.actorState1.movingForward=true;
 if (PlayerState(nullptr) || PlayerState(&player)!=&player.actualState || !PlayerState(&player)->IsRunning() || !PlayerState(&player)->actorState1.movingForward) return 1;
 const auto absent=ReadStamina(nullptr);
 if (absent.valid || absent.current!=0 || absent.maximum!=0) return 2;
 const auto stamina=ReadStamina(&player);
 if (!stamina.valid || stamina.current!=83.0f || stamina.maximum!=120.0f) return 3;
 player.actualOwner.value=std::numeric_limits<float>::quiet_NaN();
 if (ReadStamina(&player).valid) return 4;
 return 0;
}