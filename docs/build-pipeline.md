# Build pipeline

Use the read-only status command first. It checks Skyrim SE **1.7.104** game-root DLLs (`skse64_loader.exe`, `skse64_1_7_104.dll`, `d3dx9_42.dll`), SSE Engine Fixes `bMaxStdIO` (`8192` handles), Address Library (`versionlib-1-7-104-0.bin`), `.NET` SDK/Desktop Runtime, VC++ x64/x86 redistributables, BodySlide status, and Synthesis lock readiness. A file present on disk never proves that the game loaded it.

```powershell
python -B tools/modops.py build-pipeline --profile ModOps-Main
```

`--execute` runs explicitly configured, SHA-256-pinned offline generators while MO2 and Skyrim are closed. `--execute --verify-live --evidence PATH` runs BodySlide in isolated temporary staging without publishing meshes to `MO2/mods`. Add `--strict` to require game-root DLLs, Engine Fixes `8192`, Address Library, `mesh_count > 0`, and `GENERATED`/`CURRENT` Synthesis status. An unconfigured generator reports `NOT_CONFIGURED`, not `PASS`.

## BodySlide (`CBBE 3BA` + `HIMBO`), `PGPatcher`, and `E5` winner checks

- **`CBBE 3BA` merge-missing and cold-install protection:** With `"merge_missing": true`, `run_bodyslide` stages pinned `BodySlide.exe` (`6.1.0`), builds `--groupbuild <groups> --preset "CBBE Curvy" --targetdir <temp> --quiet --trimorphs`, snapshots `BodySlide Output`, copies only missing or receipt-owned `.nif`/`.tri` files, and records hashes in `.modops-bodyslide-additions.json`. When `BodySlide Output` has no `.nif` meshes yet (cold install), `run_bodyslide` marks `"cold_install": true`, resolves cold-install groups (`cold_install_groups` or `cold_install_all_groups` when set, otherwise `groups`; the HIMBO pass always uses its resolved `groups` per `modops_build_pipeline.py::_select_cold_groups`), and removes any newly created directory if generation fails so an empty folder is never left behind.
- **`HIMBO` early pass:** `config/modlist-catalog.json` enables `build_pipeline.himbo` (`preset_preferences`: `["HIMBO", "HIMBO Default", "HIMBO Standard"]`, `ksa_only: true`, receipt `.modops-bodyslide-additions-himbo.json`). During `go`, `run_himbo_early` resolves the preset and KSA groups across enabled BodySlide mods (`NOT_APPLICABLE` when no KSA groups are present) before `PGPatcher` runs.
- **Downstream binding (`PGPatcher` and `modops-e5.json`):** `PGPatcher` records BodySlide receipt fingerprints under `body_inputs` in `PGPatcher Output/.modops-generate.json`, and `go_e5_report` writes `modops-e5.json` verifying SliderSet coverage, `XPMSSE` skeleton winners, and `Pandora Output` behaviour `.hkx` winners (`FAIL` halts `go`).

## Synthesis, Grass Cache, and LOD chain

- **Synthesis (`0.36.6`):** Requires a commit-pinned self-contained CLI bundle, V2 `PipelineSettings.json`, pinned `CliPatcherSettings` bundles, and offline `NuGet.Config` (`<clear />`), executed via MO2's `run` channel when enabled.
- **Grass precache and LOD (sequential, idle MO2 required):** Run `python -B tools/modops.py grass --profile ModOps-Main --execute` (`FasterNGIO 1.6` -> `Grass Cache` `.cgid` files) **before** `python -B tools/modops.py lod --profile ModOps-Main` (`TexGen` -> `xLODGen` terrain -> `DynDOLOD` -> `modops-lod-auto.json` and `modops-lod-gates.json`). Never run `grass` and `lod` in parallel.

## Host runtime prerequisites

- Microsoft Visual C++ 2015-2022 Redistributable x64 (`>= 14.44.35211.0`, SHA-256 pinned `VC_redist.x64.exe` in `config/bootstrap-lock.json`): required by SSE Engine Fixes and the SKSE plugins.
- `.NET Desktop Runtime`: required only when a pinned tool that is not self-contained (such as `Pandora`) runs. The Synthesis `0.36.6` bundle is published self-contained, and `DragonBreak.exe` is compiled against the in-box .NET Framework 4.x.

## Game-root deployment and rollback

A standalone game-root replacement requires `--root-manifest PATH --execute` and accepts only `d3dx9_42.dll`, `skse64_loader.exe`, and `skse64_1_7_104.dll` with absolute source paths and SHA-256 pins. It snapshots prior files and writes `<snapshot>/root-deployment.json`. Roll back only that deployment (verifying `0`-diff before and after) with:

```powershell
python -B tools/modops.py build-pipeline --profile ModOps-Main --root-restore "D:\path\to\snapshot-folder"
```

## Offline verification baseline

Verified `develop` baseline `e5b1817fd5a8d7eb40de337a87440333360258b9` (self-hosted CI run `47522456489` on `Skyrim-ModOps-Dev-Windows`: `success`) enforces Rule 05 (`76` flat `tools/*.py` / `32,497` LOC + `218` `tests/*.py` / `38,913` LOC = `71,410` LOC, `<= 74,000` cap). `python -B tests/run_parallel.py` passes `891` tests (including `7` precision tests in `tests/test_precision_required_settings.py`) in `<= 33.0s` on dual `TEMP` runs with `0` repository `__pycache__` directories, and `tests/test_smoke_model_translate.py` finishes in `< 90s`.

None of these offline receipts proves a successful game launch. Never execute generators, MO2, or Skyrim during a documentation-only review. See [README](../README.md).
