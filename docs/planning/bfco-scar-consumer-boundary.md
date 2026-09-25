# BFCO × SCAR consumer boundary (artifact-local)

> **DEFER — latest initialization analysis has NOT passed review.** Retained text below is an executor draft, not an adopted compatibility finding. The two-file follow-up and its narrowed retry ended at MAX_TURNS / response length. In particular, references below to a publisher package “3.0.9”, a required enabled SCAR ESP, “any file named SCAR.dll”, and exhaustive first-event/process-lifetime behavior are NOT established. Only source label 3.0.9 is known; a matching already-loaded module is not a mere file or verified package; full-program ordering/refresh and actual dependencies remain UNKNOWN. Preserve this draft for correction under a new authorized condition; do not promote it or repeat the exhausted slice. See `.pi/autopilot-v2/bfco-scar-flag-binding.json` review disposition. Existing reviewed v3 source notes and runtime ceilings remain controlling.

**Scope.** One file: `.pi/autopilot-v2/modlist-optimization-v3/public-source/bfco-BFCO.cpp` (144 lines; whole file read as 2 bounded contexts, ≤120 lines each). Pinned source: `max-su-2019/BFCO` @ `7510cab59c30b2109f2e51ac9dfc6dde9da7c40f` — https://github.com/max-su-2019/BFCO/commit/7510cab59c30b2109f2e51ac9dfc6dde9da7c40f — Source label "3.0.9" is NOT the current publisher package (per contract; not re-verified). Pinned [source path](https://github.com/max-su-2019/BFCO/blob/7510cab59c30b2109f2e51ac9dfc6dde9da7c40f/src/BFCO.cpp) is bound by the existing v3 source-bindings.json. No network, browser, runtime, install, or profile/save access (ALL_FALSE/USD0).

## Branch selection — code fact
- `BFCO::ProcessAttackWinStart(RE::Actor*)` (lines 134–144) early-returns on `!a_actor || a_actor->IsPlayerRef() || !a_actor->IsAttacking() || (scarPlugin && HasSCARComboEvent(a_actor))` (line 136).
- Otherwise, if `kNone < attackState < kNextAttack`, it forces `actorState1.meleeAttackState = kNextAttack` (lines 139–142).
- The SCAR branch therefore fires only for **non-player, currently attacking NPC** actors, and only when `scarPlugin` is true AND the NPC's live animation graph carries a `SCAR_ComboStart` annotation. BFCO then defers: it skips its own attack-state rewrite.
- `HasSCARComboEvent` (lines 37–68) walks `graphs[0]->behaviorGraph->activeNodes`, casts nodes to `hkbClipGenerator` via `ToClipGenerator` (lines 25–35), reads `binding->animation->annotationTracks[0].annotations` (track 0 only), returns true on any annotation with `text.starts_with("SCAR_ComboStart")` (line 57).

## Presence / flag
- Code fact: `scarPlugin` is a condition token at line 136; exactly 1 occurrence in the file.
- **Resolved (pinned source, `src/BFCO.h`, 106 lines; evidence: `.pi/autopilot-v2/bfco-scar-flag-binding.json`):**
  - Type: `HMODULE scarPlugin;` — private BFCO member (BFCO.h L105). Truthiness of the handle is used as a bool at BFCO.cpp line 136; it is not a declared `bool`.
  - Initialization: `BFCO()` constructor (L91–94): `static constexpr auto scarDLLName = "SCAR.dll"; scarPlugin = GetModuleHandleA(scarDLLName);`.
  - What detection observes: a module named exactly **SCAR.dll already loaded in the game process** (DLL-module presence via `GetModuleHandleA`, which does not load). It is not an ESP/plugin-manager check and says nothing about SCAR's ESP enablement, version, or ABI — any file named `SCAR.dll` satisfies it.
  - Timing: value fixed on first `BFCO::GetSingleton()` call (magic static, BFCO.h L6–8) — i.e., first MovementHandler thumbstick/button event or `BFCO_AttackWinStart` anim event (L52/L62/L80), not at `SKSEPlugin_Load` (main.cpp L19 only calls `BFCO::InstallHooks()`). No re-check: if `SCAR.dll` is absent at that first event, `scarPlugin` stays NULL for the process lifetime.
  - Still UNKNOWN: whether the publisher package 3.0.9 matches this pinned source; annotation production; installed consumers; save compatibility. No claim that the flag equals "SCAR correctly installed".

## Proven / not proven (SCAR or annotations absent)
- Proven (this function only): BFCO backs off the NPC attack-state rewrite when both conditions hold; the player is always excluded before SCAR logic (line 136).
- Code fact: false `scarPlugin` or an absent annotation only removes the SCAR-specific early return. The actor guards and `kNone < attackState < kNextAttack` must still hold before a rewrite. This function does not establish a mandatory SCAR dependency. Code does not prove a working BFCO+SCAR+MCO combination, actual installed consumers, or save compatibility. Producer of `SCAR_ComboStart` (SCAR code/assets) is out of scope → UNKNOWN.

## M03 inputs needed to qualify actual animation/behavior consumers
1. ~~`scarPlugin` declaration + actual initialization sites~~ **Resolved:** declaration BFCO.h L105 (`HMODULE`), initialization BFCO.h L91–94 (`GetModuleHandleA("SCAR.dll")`); mechanism = in-process `SCAR.dll` module presence at first singleton construction (see `.pi/autopilot-v2/bfco-scar-flag-binding.json`). M03 still needs the *installed* mapping of that DLL to an enabled SCAR ESP + version.
2. Installed-profile plugin inventory: is SCAR present, at which version (flag→package mapping).
3. Animation asset inventory: which NPC clips' `annotationTracks[0]` actually start with `SCAR_ComboStart` (the real consumers of the backoff branch).
4. SCAR-side source/asset provenance confirming the annotation producer (separate bounded source).

## Conditional migration gates
- G1 (resolved): flag definition pinned — `scarPlugin` is `GetModuleHandleA("SCAR.dll")` captured once at first singleton construction (BFCO.h L91–94, L105). Residual gate: the flag only proves a `SCAR.dll` module was in-process at that moment; it does not prove SCAR ESP enablement, version/ABI, annotation output, or consumer/save compatibility. Do not re-open declaration/initialization; treat installed-state mapping as M03 input 1's remainder.
- G2: Qualify an NPC animation as a SCAR-combo consumer only if its installed clip contains `SCAR_ComboStart` in track 0; never infer from plugin presence.
- G3: Do not route player attack-path migration through this branch — `IsPlayerRef()` returns before SCAR logic (line 136).
- G4: Do not infer a mandatory SCAR combination: false flag or absent annotation does not itself suppress this function, but a rewrite still requires all actor/state guards (lines 136–142). No numeric compatibility claims.
- G5: No save-compatibility or runtime-behavior claims without runtime evidence; consumer qualification remains artifact-local until M03 inputs 1–3 land.

## Validation (one focused pass)
Re-grep of the bounded file returned exactly: `37:static inline bool HasSCARComboEvent(RE::Actor* a_actor)`; `57:…if (text.starts_with("SCAR_ComboStart"))`; `136:	if (!a_actor || a_actor->IsPlayerRef() || !a_actor->IsAttacking() || (scarPlugin && HasSCARComboEvent(a_actor))) {`; `scarPlugin` count = 1; file = 144 lines. All quoted identifiers/passages match; all unsupported statuses (annotation producer, installed consumers, save compatibility) remain UNKNOWN. Reported PASS — artifact-local only, not checkpoint acceptance.

**Flag-binding verification (one focused pass, this update):** two pinned raw files fetched (`src/BFCO.h` 106 lines sha256 `94ac6a7c…55b85`; `src/main.cpp` 22 lines sha256 `9d7056b5…fef7`, full hashes in JSON). Quotes re-grepped in fetched text: BFCO.h `L93: static constexpr auto scarDLLName = "SCAR.dll";`, `L94: scarPlugin = GetModuleHandleA(scarDLLName);`, `L105: HMODULE scarPlugin;`; main.cpp `L19: BFCO::InstallHooks();`. All match. Flag definition no longer UNKNOWN; annotation producer, consumers, and save compatibility remain UNKNOWN. The executor reached MAX_TURNS at ~164741ms after producing this file; normal task completion was not established. Astra made only the guard-qualification/source-link corrections above; no original check was rerun.
