# CS / BFCO — source closure and migration decisions

[Runtime matrix](modlist-runtime-support-2026-09-14.md) · [Publisher ledger](modlist-publisher-observations-2026-09-14.md) · [Migration batch](modlist-migration-batch-01.md)

2026-09-14 public-source follow-up. This is repository-only planning, not installed inventory, archive verification, runtime PASS or an accepted checkpoint. Actual installation remains UNKNOWN. No binaries, fonts, builds, game/profile/save access or settings changes. FREE_ONLY/USD0; effective runtime authority ALL_FALSE.

## C01 — Community Shaders 1.8.4

Pinned [source](https://github.com/community-shaders/skyrim-community-shaders/tree/02646c3008dd7cae91fc790c67c0f342a29aa938), resolved from v1.8.4; CMake declares 1.8.4. This is not proof that the publisher DLL was built from these bytes.

### Runtime closure

- `src/XSEPlugin.cpp` declares UsesAddressLibrary/UsesNoStructs, not an explicit exact-runtime support list. Generic flags and a successful Query return are not whole-plugin qualification.
- `.gitmodules` identifies alandtse/CommonLibVR; the gitlink pins `8f4205da56f01cbe98557422c008a5719c180fb9`. Its `include/REL/ID.h` passes format 2 for AE and 1 for SE; header parsing rejects a different format. VR has a conditional CSV path. This inspected reader does not establish V5 support for 1.7.x.
- CS forces COMMONLIB_PREBUILT in `cmake/XSEPlugin.cmake`. The pinned library's `cmake/Prebuilt.cmake` permits an explicit prebuilt directory or eligible clean-tag bundle, otherwise source fallback. Therefore the source reader is a concrete unresolved build/reader issue, NOT proof that every shipped CS DLL is incompatible. Require exact package, build mode and reader provenance before promotion. Do not run CMake: it can fetch prebuilt artifacts.
- `Load()` requires `Data/SKSE/Plugins/EngineFixes.dll` to load; missing DLL adds an error and suppresses hooks/features. Engine Fixes' beta publisher claim is **1.7.99 only** (B06). Thus current CS + Engine Fixes evidence does not close a 1.7.104 branch. Missing dependency must not be bypassed by renamed/stub DLLs.
- If PrivateProfileRedirector is present, this source rejects versions below 0.6.2. It is conditional, not a new mandatory install.

### Explicit conflict surface

The source probes these 11 DLL paths and adds errors if LoadLibrary succeeds:

`ShaderTools.dll`, `SSEShaderTools.dll`, `SkyrimUpscaler.dll`, `EVLaS.dll`, `AELAS.dll`, `SSEReShadeHelper.dll`, `TAASharpen.dll`, `NVIDIA_Reflex.dll`, `MARA.dll`, `NativeWaterLightStabilizer.dll`, `DynamicWetness.dll`.

These are a source-declared conflict set, not 11 detected installed conflicts. For M02, bind each actual file to owner/version, consumers and any replacement feature. Do not blindly remove a MOD, disable a shared dependency, rename a DLL, or infer that generic ReShade equals SSEReShadeHelper. One renderer branch must be evaluated with final feature/settings/material/weather inputs; PBR remains optional.

`LoadLibrary` executes initialization; CS also initializes a log, creates default theme JSON and can write shader-cache metadata. A launch/load test is NOT read-only metadata inspection. Future preflight/rollback must cover affected configuration/cache/log destinations under separate authorization.

### Traditional Chinese preparation

The non-truncated pinned tree lists nine locale JSONs (de/en/es/fr/ja/nl/pl/ru/zh_CN), no zh_TW in that subtree. The English source has 2211 string entries excluding `_meta`; that is a source work estimate, not full UI coverage or translated strings.

`I18n.cpp` detects zh_TW for non-simplified Chinese Windows variants, then may match the `zh` prefix if the exact locale is unavailable. With this tree, zh_CN can be selected. Missing keys fall back to English and then inline defaults/key text. Hence a Chinese menu or a successful load does not establish Traditional Chinese completeness.

CS expects its own `zh_TW` locale naming; the FSMP candidate's `zh_tw` identifier is a different component contract and must not be copied blindly. Bind selected CS version, keys/placeholders, locale settings, actual font bytes/licenses/glyphs and all final player-visible surfaces before M05 completion. A locale-sensitive font signature is not glyph coverage. Do not bulk-translate 2211 keys before the current renderer/version branch is bound; do not rerun FSMP PASS checks.

## C02 — BFCO public source is not its current package

Pinned [source](https://github.com/max-su-2019/BFCO/tree/7510cab59c30b2109f2e51ac9dfc6dde9da7c40f), resolved from master. `CMakeLists.txt` declares **3.0.9**. Neither this nor an older indexed 3.3.13 filename establishes today's Nexus package version.

`Plugin.h.in` declares Address Library use and generic Query success, not an exact-runtime matrix. CommonLibSSE and DKUtil come from environment paths in this build description, without bound revisions here. Do not reinterpret build dependencies as a complete player requirements list or infer V5 support. CMake invokes `!Update.ps1`; source inspection must not run it.

`BFCO.cpp` inspects `SCAR_ComboStart` annotations and has an NPC attack-state branch conditional on `scarPlugin`. This identifies an annotation/consumer review target, not proof that SCAR is mandatory or a full BFCO/SCAR/MCO combination works.

M03 remains conditional: require exact publisher file/dependencies, all actual animation packs and behavior patches, generator/version/output ownership, OAR API consumers, combat record/script ownership and save-risk limits. Do not promote historical BFCO evidence, rename DLLs, translate event identifiers, or generate behaviors from a synthetic list.

## Decision and unblock inputs

No default runtime upgrade, renderer switch or BFCO replacement is justified. Retain candidate comparisons using quality → stability → compatibility → performance → maintenance → patch complexity → Traditional Chinese → coherence; current measurements are unknown, not zero.

The existing [M00 input package](modlist-migration-batch-01.md#m00-input-package--required-before-real-per-mod-decisions) is sufficient; do not add another intake framework. First supply legally repository-held, same-snapshot exports with provenance: modlist/plugins/loadorder, storefront/game/SKSE and per-DLL identities; then record and loose/BSA winner chains, patch/generator consumers, current UI/translation surfaces and new-game versus existing-save intent. Missing fields remain UNKNOWN. Do not access the live game/profile to fill them under ALL_FALSE.

Specific remaining external evidence: current BFCO publisher package/support; CS exact publisher DLL/build/reader provenance; current inventory and runtime target; actual patch winners and translation/font coverage. Desktop control remains separately deferred, not AUTH_REQUIRED. Public-source research remains permitted, but unselected variants do not justify endless candidate accumulation.

Raw source observations are retained privately in `.pi/autopilot-v2/modlist-optimization-v3/public-source/`; current source bindings and review are separate from earlier immutable evidence. This note authorizes no install, activation/removal, generation, runtime or release.
