# Migration batch 01 — conditional execution specification

[Optimization decisions](modlist-optimization-2026-09-14.md) · [Candidate matrix](modlist-candidate-matrix-2026-09-14.csv) · [Sources](modlist-optimization-sources-2026-09-14.md)

**Planning status: READY_FOR_INPUT_BINDING. Runtime/install status: BLOCKED_BY_ACTIVE_CEILING.** No game/MO2/save read, snapshot, installation, generator run, activation, removal or runtime test has occurred. Actual installed inventory and target hardware are not established. This plan is not a launch script; no scheduled action or automatic retry crosses that boundary.

## Batch order / dependencies

| Batch | Inputs / dependency | Preparation already possible | Conditional operation after admission | Acceptance / stop |
|---|---|---|---|---|
| M00 Current-state binding | Authentic repo-provided exports; provenance/collection date/profile identity | Field requirements below; retain raw source order and bytes | Under separately valid authority, capture a consistent modlist/plugins/loadorder/meta/asset/patch inventory and protected snapshot | Missing/contradictory export, unknown owner, stale cross-file mix or missing rollback material: stop. No synthetic substitution |
| M01 Runtime/DLL baseline | M00 + storefront/game/SKSE/Address Library/DLL identities | Public source S01 establishes edition-specific current SKSE options, not a local upgrade order | Choose a supported runtime branch; migrate its dependency closure atomically only when needed | Every required DLL has exact support/file binding; no partial runtime/SKSE upgrade. Unknown DLL blocks that branch, not other research |
| M02 Renderer/weather/material branch | M01 + current renderer/preset/weather/water/materials and hardware budget | Compare C01–C06; enforce S05 conflict edges; PBR optional | Isolated profile A/B between retained baseline and ONE renderer branch; keep presets distinct from binaries | No unintended ENBSeries+Effects11 or KiLoader+Effects11 combination; preset exceptions satisfied; same scene quality/stability/performance evidence |
| M03 Combat/animation branch | M01 + all animation packs, behavior patches, skeleton/conditions, save dependencies | Separate attack framework, generator and conditional animation layers; C07–C11 | Select BFCO/MCO/alternative gameplay route by desired behavior; regenerate a version-bound isolated output with chosen generator | No lost patch coverage, T-pose/behavior failures, unintended stagger/stamina owner, or mismatched animation conditions. Beta is not automatically disallowed but requires evidence before promotion |
| M04 NPC/physics/audio integration | M01 plus selected behavior/asset choices and complete relevant records | C12/C15/C19 dependency and conflict review; compare one suite versus patched combinations | Review NPC semantic winners + matching FaceGen; scoped physics XML and audio integration | NPC AI/quest/faction data preserved alongside faces; no missing head/hair/tint; no unsupported skeleton/body/XML; audio winner reasons recorded |
| M05 Final localization/UI closure | Selected plugin/asset/UI versions from M01–M04; not merely display names | Inventory source surfaces and the coverage checklist below; C13/C14/C23 | Translate or apply exact-matching translations in an isolated development copy only with permission; choose a supported UI branch | No unreviewed machine-only/fuzzy match, missing glyph/placeholder, English fallback, or untranslated selected-player surface. Experimental UI cannot override this gate |
| M06 Derived output regeneration | Final relevant worldspaces/trees/meshes/textures/behavior/patch inputs, M02–M05 decisions | Map exact input→output ownership; consult S08/S12 | Regenerate only affected TexGen/DynDOLOD/behavior/merge outputs in separate owned locations | Generated outputs bind final inputs and tool/settings versions; stale outputs archived and disabled only after verified replacement. No generic cleanup |
| M07 A/B acceptance and rollback | M00–M06 snapshot, candidate outputs, exact declared test scenario and thresholds | Define scenes/actions/metrics and stop criteria without claiming observations | Authorized isolated runtime validation, then explicit promotion review | All required signals observed; regressions or unknown critical evidence trigger rollback, never silent downgrade of gate |

M02 and M03 can be **researched** independently once their input assumptions are explicit. Actual generation and runtime steps follow the dependency order. M05 planning starts early, but final localization coverage must be rebound after upstream versions/outputs settle. Runtime execution remains blocked; only scoped repo-only preparation is ready now.

## CS / BFCO refinement — apply to M01/M02/M03/M05, not a new execution batch

[Fixed-source decisions](modlist-cs-bfco-source-closure-2026-09-14.md) add concrete gates without changing the execution ceiling:

- **M01:** CS 1.8.4 source's pinned CommonLib format-1/2 reader plus its prebuilt/source build branches leave V5 provenance unbound. Bind the actual DLL/package/build, not merely the Address Library filename. CS requires Engine Fixes; B06's 1.7.99-only beta does not close 1.7.104. No partial upgrade or downgrade is proposed.
- **M02:** Match the 11 source-declared incompatible DLL names to actual owners/consumers before branch selection. These are not 11 installed conflicts. PrivateProfileRedirector >=0.6.2 applies only if present. Do not mistake SSEReShadeHelper for all ReShade or remove shared packages automatically. Future snapshot scope must include CS theme/config/cache/log writes; LoadLibrary is execution, not an inventory probe.
- **M03:** BFCO public source 3.0.9 is not a current publisher version. Bind current package requirements and SCAR annotation/behavior consumers; no event-name translation, unqualified generator run or synthetic patch list.
- **M05:** CS's nine source locales omit zh_TW; its 2211 English entries are a bounded source estimate, not verified full UI coverage. DetectSystemLocale may select zh_CN when zh_TW is absent. Bind the selected version and CS-specific locale/font contract before bulk translation; existing FSMP data PASS is neither rerun nor transferred.

[Native-menu follow-up](modlist-native-menu-dependencies-2026-09-14.md) adds N01–N03: Menu Framework's selected DLL/API/CommonLib/VR/controller dependencies remain unbound. Its own 33-key source catalog uses one fixed winning `SKSEMenuFrameworkStrings.json`, not FSMP/CS locale discovery; preserve U+F0D7 and bind actual Chinese font coverage. This is additional M01/M05 preparation, not a rerun or extension of the FSMP translation PASS.

M00 remains the primary blocker to real per-MOD KEEP/REPLACE/REMOVE. Its existing input package below is sufficient; no new intake framework, completed inventory rescan or historical/synthetic substitution is needed.

## M00 input package — required before real per-MOD decisions

Existing legal exports can be placed in the repository for read-only analysis; obtaining them from game/MO2 is a separate blocked lane. Do not request passwords, session tokens, auth files or entire user directories.

- Export metadata: collection timestamp, provenance/collector, profile identifier redacted for publication, storefront/runtime/SKSE/tool versions, scope and whether all files represent one snapshot.
- Raw `modlist.txt`: preserve `+`, `-`, `*` as encoded by the known MO2 writer; foreign entries are not ordinary disabled entries. Preserve comments/order for source interpretation; do not equate mod priority with plugin load order.
- Raw `plugins.txt` and `loadorder.txt`: distinguish installed/enabled/light/full plugins; missing file is unknown, not zero.
- Per MOD: stable source identity + version/file ID/content hash, installed directory owner, enabled state, plugin/assets/scripts/native DLLs, declared direct dependencies and consumers.
- Per plugin: exact identity/hash, masters, ESL/ESM flags, important record groups, localized flag and corresponding strings; load order is not a semantic conflict-resolution proof.
- Patches and generated outputs: generator/version/settings/input hashes, parent versions, output owner, original justification and all consumers. Detect orphan patches, missing masters and stale derived outputs without deleting them.
- Conflict exports: both plugin record chains **and** loose/BSA asset winners, with exact winning MOD and provenance. Neither graph substitutes for the other.
- Hardware/target evidence: CPU/GPU/VRAM/RAM, resolution, display mode, performance target and source date. No use of generic or historical profiles as current measurements.
- Save-risk evidence: whether migration targets a new game or existing save; relevant scripted/persistent components and author migration limits. No save itself is required for this repo-only preparation, and none is read.

Until populated, `current_installation=UNKNOWN`, actual dependency/conflict counts are unknown, and KEEP/REPLACE/REMOVE remain conditional proposals.

## Translation and UI preparation

Evaluate complete player-visible coverage, not just plugin name translations:

| Surface | Required binding and checks |
|---|---|
| Plugin strings / dialogue / books / messages | Exact plugin hash + record/string IDs + source text; target zh-TW terminology; preserve quest/record semantics; detect newly added or changed strings |
| Interface/MCM translation files | Exact keys, selected language filename, UTF-8/control sequences, format tokens, hotkey tokens and winning mod priority; missing keys cannot fall back to English as completeness proof |
| PEX / dynamic strings | Identify string-bearing scripts and approved translation method; do not blindly replace script bytes or confuse strings with identifiers |
| SWF/fonts/layout/input | Selected UI and font asset versions; Traditional glyph coverage, wrapping/overflow, readable scale, input mapping and MCM compatibility; package title or font existence is insufficient |
| Voices/subtitles | Scope voiced language versus subtitle translation explicitly; audio overhaul does not provide complete dialogue localization |
| Generated merged content | Reconcile final record IDs/winners and names; a pre-merge translation pass cannot prove final-output coverage |

Use offline dictionary reuse only when identities/context match. Simplified→Traditional conversion and automated translation are draft aids, not final review. No paid translation API, credential setup or live UI testing occurs. `translated/required` counts remain **UNKNOWN**, not 0/0 PASS.

## Snapshot / rollback contract for every major replacement

**Current snapshot status: NOT_CREATED. Rollback rehearsal status: NOT_EXECUTED.** Planning files are not evidence of a real backup.

Before a future authorized mutation, retain a complete ownership-bound rollback set: old MOD/package versions and hashes; mod priority/plugin order; native DLL/root injector ownership; INI/MCM/preset/config state; patches and generated outputs with their source mappings; matching save **and co-save** where required, captured only under valid authority. Keep all necessary redistributable/retained originals and licensing constraints; do not assume an old binary remains downloadable.

1. Define the exact change set and affected consumers. No broad folder cleanup, no overwrite of another profile's outputs.
2. Verify snapshot completeness and restore procedure **before** changing the first dependency. Record what cannot be reversed and whether a new game is required.
3. Use an isolated candidate output/profile. Retain the old version set separately; do not mix renderer branches or generator outputs through stale priority.
4. Stop on crashes, missing masters, changed record identities, unowned write, unintended save persistence, untranslated required text, or missed quality/stability/performance thresholds.
5. Restore the whole affected version/output/config set and matching pre-change save/co-save; verify restored hashes, order and declared behavior. Do not merely remove an ESP/DLL from a continuing save and call that rollback.
6. A change that is new-game-only must never be silently promoted to an existing save. Do not propose save-cleaning tools as a blanket cure.

The actual restore procedure must be tailored once M00 identifies real artifacts. Unknown snapshot coverage blocks execution; it does not block continuing candidate research.

## Future A/B evidence, not claimed results

Predeclare the same scene/action/save context, warm-up, resolution/settings, driver/runtime and sample duration. Separate visual preference from repeatable defects. Compare representative interiors/exteriors/weather/water/vegetation/LOD, NPC crowds/hair, combat transitions, menus and dialogue. Record frame-time distribution/low-percentile performance, memory pressure, stability logs, functional behavior, complete zh-TW coverage and maintenance/patch effort. Frame generation or marketing FPS cannot conceal poor base frame-time, input behavior or artifacts.

Targets/thresholds cannot be invented without hardware and preference evidence or adjusted after results to force a winner. A newer framework is promoted only when its whole-modlist outcome is demonstrably better and rollback remains viable.

## Safe next work / current execution boundaries

- Continue accepting and reviewing repository-held exports and exact public release/support documents. Fill real candidate consumers, patch parents and zh-TW coverage when data becomes available.
- 403/404 or an empty release body remains missing evidence; do not buy access, scrape credentials, spoof source trust or infer compatible binaries from a README.
- All real game/MO2/save/installation/generation/removal/runtime work: **BLOCKED_BY_ACTIVE_CEILING**. No migration step has been run and no MOD has been replaced.
- No governance rewrite, UTF-8 rerun, routing deployment or resurrection of the exhausted record-metadata implementation lane is part of this batch. Product conflict analysis here is distinct from changing that deferred parser implementation.
