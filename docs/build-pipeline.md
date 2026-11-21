# Offline build pipeline (T11)

Dragon Break Workshop Skyrim SE **1.7.104** keeps game, MO2 and Outfit Studio closed during these operations. Commands use only free pinned tools; no Nexus page is downloaded automatically, no official ESM is Quick Auto Cleaned, and Nemesis, Wrye Bash, Mator Smash and xEdit QAC are **not** pipeline stages.

## Inspect first (read-only)

    python -B tools/modops.py build-pipeline --profile ModOps-Main

This reports game-root file SHA256, effective EngineFixes.toml [Patches] bMaxStdIO = true (8192 handles; do not invent a numeric 8192 TOML key), matching versionlib-1-7-104-0.bin Address Library, dotnet --list-sdks versus dotnet --list-runtimes and read-only Windows registry probes for VC++ x86 and x64. Windows Desktop Runtime does not satisfy the SDK requirement. PRESENT_ON_DISK for SKSE/Part2 DLLs does not prove that a matching-runtime process loaded them; only a runtime log can do that. The command never launches SkyrimSE.exe or ModOrganizer.exe.

## BodySlide

config/build-pipeline.json pins the executable SHA256, CBBE/3BA source overlays, preset CBBE Curvy, group CBBE Bodies, and exact output mod. BodySlide.exe is the ONLY program invoked for the headless generator; OutfitStudio.exe is never invoked:

    python -B tools/modops.py build-pipeline --profile ModOps-Main --execute --verify-live --evidence D:/t/dbw-plan/work/T11-build-pipeline-freeze/body-live-check.json

--verify-live invokes the installed real BodySlide.exe using copied tool/slider files and temporary game-data and output folders. It requires exit code 0, nonempty .nif, and records SHA256 and mesh count; it does NOT publish over existing owner meshes or start MO2/Skyrim. Without --verify-live, --execute publishes only to an absent, empty or valid receipt-owned output; a legacy owner-managed BodySlide Output is refused rather than overwritten. A controller can enable catalogue.build_pipeline.bodyslide with a safe named output and pin. GO generator invokes it only when explicitly enabled. A matching receipt plus verified output hashes gives CURRENT with no rerun; changing modlist.txt, tool bytes, slider source or group/preset invalidates it. Any tampered output fails closed.

## Synthesis and FasterNGIO

The existing tools/modops_synthesis.py uses a pinned self-contained executable-only CLI; it requires a pinned V2 pipeline, prebuilt patcher bundles and every recipe/settings file pinned by SHA256. It validates the exact Synthesis.esp contract, TES4, masters and full/light slots. No source build and no unpinned patcher is admitted. --execute invokes the Synthesis controller only when catalogue.synthesis.enabled is true and a nonempty fully pinned patcher list exists. NOT_CONFIGURED is a BLOCKER, not a synthetic PASS.

Synthesis receipt identity includes all winning TES4/BSA/string hashes AND modlist.txt SHA256; CURRENT checks resulting plugin bytes and slot policy. FasterNGIO grass --execute verifies all .cgid file SHA256 plus complete world/season evidence; grass input identity also contains modlist.txt SHA256. Any modlist change invalidates cached generation; unverified output is not a hit.

## Game-root DLL deployment and 0-diff restore

The explicit --root-manifest PATH --execute action accepts a modops.root-deployment-spec.v1 JSON of files (d3dx9_42.dll, skse64_loader.exe, skse64_1_7_104.dll), each with absolute source path and pinned lowercase SHA256. No other root target accepted. The operation snapshots previous files (including absent files), records before/after inventory, checks pins before each write, and restores on any failure. It requires game/MO2 idle. Afterwards run:

    python -B tools/modops.py build-pipeline --root-restore <SNAPSHOT_DIR>

Restore refuses changed live after-state and verifies the original vanilla file hashes/absence with VANILLA_ROOT_0_DIFF. Snapshot path must be under the configured backup root. Fixture tests prove successful restore and partial-write rollback without touching the live game root. No Windows security, registry or account mutation is performed.

## Acceptance gate

    python -B -m unittest discover -s tests -p "test_*.py"

The executor records the exact full-suite exit/count and real-tool status in D:/t/dbw-plan/work/T11-build-pipeline-exec.md, with evidence under T11-build-pipeline-freeze/. If live Synthesis is unpinned, SDK or VC++ prerequisite is absent, or DLL runtime activation cannot be established without launching the game, the acceptance gate remains BLOCKED even when fixtures and offline code suite pass.
