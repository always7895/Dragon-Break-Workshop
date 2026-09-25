# Native menu dependency closure — FSMP / Menu Framework

[Runtime matrix](modlist-runtime-support-2026-09-14.md) · [Migration batch](modlist-migration-batch-01.md) · [FSMP candidate](../../localization/candidates/fsmp-4.1.1/README.md)

**Source-only, 2026-09-14.** This closes a documentation gap, not the actual dependency chain. Current inventory, selected Menu Framework package and runtime remain unbound. No previous FSMP translation checks were rerun; no binary/font acquisition, build, live settings or runtime access occurred. ALL_FALSE / FREE_ONLY / USD0; checkpointAccepted=false.

## N01 — FSMP's API header is not dependency qualification

[FSMP v4.1.1 tree](https://github.com/DaymareOn/hdtSMP64/tree/e52ad960048c14e637d14fcbd65314ca017fc3b8) contains `extern/SKSEMenuFramework/include/SKSEMenuFramework.h`. In this pinned header:

- `IsInstalled()` checks whether `Data/SKSE/Plugins/SKSEMenuFramework.dll` exists.
- The module handle and exported functions use `GetModuleHandle` / `GetProcAddress`.
- File existence alone does not bind the loaded module, supported runtime, exported API, package version or every consumer's ABI. Do not treat an existence check as a dependency PASS.

The previously prepared 144 FSMP strings cover that catalog only. They do not translate the framework's own controls, validate its glyphs or establish a functioning native menu. The FSMP 3.5 MCM / 4.x native-menu migration and legacy stub/save-risk gates remain unchanged.

## N02 — inspected Menu Framework source branch

Public discovery identified [SKSE Menu Framework 3](https://github.com/QTR-Modding/SKSE-Menu-Framework-3/tree/7d0581110e44b55a09f75a316bc214ab7f76780e). This fixed master revision is a **source candidate**, not proof of the currently published package or a recommendation to install master.

- `CMakeLists.txt` project version is **3.14.0.0**; `SKSEMenuFramework.cpp` exports a **3.8f** framework value and API version **1**. These are distinct version signals; no unsupported claim that the difference itself is a bug. Bind the exact API exports expected by FSMP and other consumers, not a guessed package number.
- CMake prefers `COMMONLIB_SSE_FOLDER` if supplied, otherwise the vendored gitlink `f5b9ab5b6d8f91f73140b4ba37be79263b7fef05`. This build choice remains part of provenance; enabling SE/AE/VR build flags is not exact-runtime qualification.
- The build references ImGuiVRHelper API v1.8.0; plugin source connects at `kPostPostLoad`. This is a VR integration review target, not evidence that a flat-screen user must install a VR helper.
- README requires [ImGui Icons](https://www.nexusmods.com/skyrimspecialedition/mods/114790) for controller prompts and allows compatible style patches. Inventory the actual controller mode and artwork winner; do not turn one artwork brand/style into a permanent requirement.
- The source's CMake/automatic output helpers are not run. Runtime plugin initialization calls configuration/menu setup, translation loading and hook installation. A load test is not repo-only inspection.

Exact DLL/runtime and all-consumer closure remains **UNESTABLISHED**, including 1.7.x. Neither this source nor old/new-header compatibility prose replaces package/build/runtime evidence.

## N03 — framework translation is a separate surface

The pinned `public/SKSE/plugins/SKSEMenuFrameworkStrings.json` has **33 string entries**. These include control-panel settings, controller prompts, favorites and menu archiving. “Archive menu” describes framework menu state; it must not be presented as MOD/file deletion.

`Translations.cpp` reads the single fixed path `Data/SKSE/Plugins/SKSEMenuFrameworkStrings.json`. It is **not** the CS `zh_TW` or FSMP `zh_tw` locale discovery mechanism. Placing another `_zh_TW.json` next to it does not establish that it will be selected. Missing keys return the literal `missing translation`; this inspected loader provides no demonstrated English-catalog fallback. Final preparation therefore needs the exact selected framework's full key set and the actual winning file owner.

The `Options` value contains private-use glyph **U+F0D7**. Preserve that UI icon separately from translated wording, and bind the applicable icon font/artwork. A translated label alone cannot prove the icon renders.

`FontManager.cpp` includes ChineseFull glyph ranges only when `Config::EnableChinese` is enabled. This is an inspected source condition, not observation of the user's configuration. A range request is not proof that the chosen font contains the required Traditional Chinese or icon glyphs. No font file was acquired or examined, and no setting was changed.

## N04 — concrete FSMP consumer/API follow-up

A further read of the same pinned FSMP `src/main.cpp` and `src/UI/FSMPMenu.cpp`, plus the pinned framework's export declarations, narrows the integration gate:

- At `kPostPostLoad`, FSMP calls `FSMPMenu::Register()`. The inspected registration path does **not** compare `GetMenuFrameworkVersion()` or an API-version value. This is a bounded finding in these two files, not a universal claim about every release or consumer. No numeric minimum publisher version is established here.
- Registration sets a local section key, adds nine localized pages through `AddSectionItem` and creates a non-blocking performance overlay through `AddWindow`. The vendored wrappers check whether those exported functions resolve: absent section registration becomes a no-op; absent AddWindow returns null. **The native-menu/UI dependency is not evidence that all FSMP physics necessarily fails without the framework.** Conversely, silent missing pages/overlay are not acceptable UI completion.
- The inspected Menu Framework header declares those C exports. `SetSection` is local wrapper state, not another required DLL export. Source name declarations are not actual PE export-table/ABI/binary evidence; ImGui wrapper calls and other consumers still require their own compatibility binding.
- `LoadTexture` is used for the FSMP logo; its wrapper returns a null texture if unresolved. FontAwesome PushSolid/Pop calls are separate font/icon consumers. Missing images or icons cannot be hidden by a translation-key PASS.
- FSMP's `pushMonoFont()` directly resolves **PushFont**, an export newer than its vendored header. If the export is absent it returns false, avoiding a matching Pop and leaving the default font. If the export exists, it calls `PushFont("FSMPMono")` and returns true; **that return value does not verify the font file or glyph coverage**, despite the nearby comment's broader fallback wording. The framework source declares PushFont, but actual font selection/rendering remains unobserved.

For M01, bind actual module identity/load phase, required callback exports, shared window layout and consumer build/API provenance. For M05, observe the nine pages, logo/icon handling, overlay and monospace text/font fallback separately after authorization. Do not turn an unversioned registration path into an unsupported “any version works” claim or use source fallback as UI/runtime PASS.

## Migration decisions

1. **M00/M01:** obtain same-snapshot legal repo-held runtime/DLL/package/consumer evidence before choosing a framework branch. Do not launch the game/MO2 or copy a profile to create it under ALL_FALSE.
2. **M04/M05:** keep separate inventories for FSMP's 144-key catalog, the selected framework's own strings, fonts/icons and other consumer menus. Counts are neither additive full-game coverage nor interchangeable contracts.
3. **M05 preparation:** once the actual branch is bound, prepare an exact-key Traditional Chinese candidate at a repository-only path, preserving U+F0D7, tokens and identifiers; record selected runtime file/winner, license and fonts. No current translation candidate is promoted by this note.
4. **M07:** future authorized UI QA must observe framework navigation, FSMP content, fallback behavior, glyphs, controller prompts and input capture without treating source declarations as runtime PASS. Preserve versioned rollback for settings/menu-state files and all shared consumers.

Raw observations are private in `.pi/autopilot-v2/modlist-optimization-v3/public-source/`; their supplemental bindings are separate from the earlier CS/BFCO source binding. This task does not reopen governance, Event139 UTF-8, completed FSMP checks, routing or runtime/install lanes.
