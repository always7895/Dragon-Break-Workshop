# Dragon Break Workshop

Dragon Break Workshop prepares a portable Mod Organizer 2 (MO2) installation and profile for Steam Skyrim Special Edition **1.7.104** on Windows, with Traditional Chinese (Taiwan) localization. Both the **1,000** and **1,500** tiers (`1,581` catalogue entries: `1,072` at tier `1000` and `509` at tier `1500`; `1,577` enabled, `4` kept-disabled) have live `VERIFY_PASS`, `C1` quality-ladder, `L3` long-run stability, grass precache, DynDOLOD, and `L2` second-`go` fastpath evidence on an existing installation. Every new installation or profile run must earn its own `VERIFY_PASS`.

## Bare-PC cold install and start

1. **Prepare Steam Skyrim SE 1.7.104 outside `Program Files`:**
   - Install Steam Skyrim Special Edition **1.7.104** with `Skyrim.esm`, `Update.esm`, `Dawnguard.esm`, `HearthFires.esm`, and `Dragonborn.esm` in a Steam library **outside** `C:\Program Files` and `C:\Program Files (x86)` (if installed there, open Steam > Settings > Storage, add a library such as `D:\SteamLibrary` or `E:\SteamLibrary`, and Move Skyrim Special Edition).
   - In Steam > Library > right-click **Skyrim Special Edition** > Properties > Updates, set Automatic Updates to **Only update this game when I launch it**. After first-time initialization, always start the game through Dragon Break Workshop, never with Steam's Play button.
   - If Skyrim Special Edition has never been started on this PC (no `Skyrim.ini` or `SkyrimPrefs.ini` under `Documents\My Games\Skyrim Special Edition` and no Bethesda `Installed Path` registry entry), start it **once** from Steam to the launcher or main menu so default INIs exist, then quit immediately.
2. **Extract to a short plain folder outside OneDrive:**
   - Extract the release archive (or clone the repository) to a plain folder with no symlinks or junctions, outside `Program Files` and OneDrive, at most **34 characters** long (for example `C:\DBW` or `E:\DBW-ColdTest-v110`, keeping `<root>\MO2` at most **38 characters** so the deepest staged mod path stays within Windows `MAX_PATH` 259 characters).
   - Path-depth scope: for `E:\DBW-ColdTest-v110` the computed deepest leaf is `245` characters (`<= 259`): `<mo2_root>\mods\` plus the larger of an installed mod path (`194`) and the install staging leaf `.modops-stage-<32 hex>\unpacked\` plus the deepest catalogue-relative path (`159`). This bound does not cover 7-Zip extraction under `%TEMP%\modops-archive-*`, FOMOD source paths inside an archive, or generated `McmRecorder/` targets; keep `%TEMP%` short. `M1` neither sets nor requires `LongPathsEnabled = 1`; the `<= 259` bound is the only supported path limit.
   - Recommended OS checks (reported by bootstrap `[preflight]`): set the Windows pagefile to **System managed size** or a custom maximum of at least `20480 MB` (code enforces only `PAGEFILE_MIN_MB = 20480` as a warning; a `>= 40 GB` commit ceiling is recommended, not enforced, for 1,500-tier LOD and grass generation), and add Windows Defender folder exclusions for `<game_root>`, `<root>\MO2`, `<root>\ModOps-Tools`, and `<root>\MO2\downloads`.
3. **Optional `config/local-settings.json` overrides:**
   - Every key in `config/local-settings.json` is optional; copy from `config/local-settings.example.json` only to override a derived default (`mo2_root` defaults to `<root>\MO2`, `backup_dir` to `<root>\Backups`, `tools_dir` to `<root>\ModOps-Tools`, `downloads_dir` to `<mo2_root>\downloads`).
   - **Archive cache (`download_cache_dir`):** when `<mo2_root>` is on a non-system drive (such as `D:` or `E:`), `download_cache_dir` defaults automatically to `<drive>\DBW-Cache` (for example `E:\DBW-Cache`); otherwise set `"download_cache_dir"` to an absolute non-overlapping folder or `"off"`. A read-only `DBW-Cache` is supported: cached archives verify by SHA-256/MD5, and cache-miss retention logs a non-fatal warning without stopping `go`.
   - **OneDrive Documents isolation:** if Windows redirects `Documents` into OneDrive, set `"ini_dir"` in `config/local-settings.json` to an absolute folder outside OneDrive (for example `"C:\\DBW\\INIs"`). Portable MO2 (`portable.txt`) keeps `LocalSettings=true` and `LocalSaves=true` in `profiles/<profile>/settings.ini`.
4. **Build (source only), configure, and press Start:**
   - In a release folder, double-click **`DragonBreak.exe`** beside `tools/modops.py`. In a source checkout, run **`go.cmd`**; it compiles `DragonBreak.exe` offline if stale and opens the launcher.
   - Open **Settings**, choose profile (`ModOps-Main`) and size (`Smoke test`, `1000`, or `1500`), leave `--play` unchecked for verification, save, and click **Start**.
   - **Verify (default):** prepares the profile, runs one SKSE startup, Riverwood world QA, Whiterun/dungeon visits (full tiers), closes the game, runs post-verify generators/readback/E3 new-game checks when due, and runs guarded cleanup. Only completed checks produce `VERIFY_PASS`.
   - **Play:** enable `--play` in Settings to launch a normal-profile session and keep it open. Play mode is not in-world VERIFY.
   - **Smoke:** a 14-entry cold-install verification profile (`config/smoke-tier.json`), self-contained with zero owner-local mod dependencies.
5. **Owner actions during launcher and bootstrap provisioning:**
   - Host runtime prerequisites: Microsoft Visual C++ 2015-2022 Redistributable x64 (`>= 14.44.35211.0`, SHA-256 pinned `VC_redist.x64.exe`) is required by SSE Engine Fixes and the SKSE plugins; approve its one-time prompt and Windows UAC dialog if missing. `.NET Desktop Runtime` is required only when a pinned tool that is not self-contained (such as `Pandora`) runs; the Synthesis bundle is self-contained and `DragonBreak.exe` uses the in-box .NET Framework 4.x.
   - `DragonBreak.exe` provisions embeddable Python `3.13.15` (SHA-256 pinned) when no verified Python 3.12+ exists; bootstrap then downloads and SHA-256-verifies `7zr.exe` `26.06`, portable MO2 `2.5.2`, and SSE Engine Fixes Part 2 (`6.0.2`) when missing. If `skse64_loader.exe` and `skse64_1_7_104.dll` are not yet in `<game_root>` and `skse64_2_03_01.7z` is not in `<downloads_dir>` or `Downloads`, bootstrap opens `<downloads_dir>/modops-bootstrap-downloads.html`; click the official SKSE `2.3.1` link once and bootstrap resumes automatically.
   - For Nexus archives not already in `<downloads_dir>` or `download_cache_dir`, sign in on Nexus Mods (free account; Premium is not required), solve any CAPTCHA, and click the listed links on the automatically opened `<downloads_dir>/modops-nexus-click.html` page. The toolkit never automates Nexus website clicks and resumes once arriving archives pass hash checks.

For an already provisioned installation, the direct CLI is `python -B tools/modops.py go --profile ModOps-Main --size 1500`; it does **not** provision missing launcher Python or bootstrap prerequisites. Preview without changes using `python -B tools/modops.py go --profile ModOps-Main --dry-run`.

## Unattended verification

`DragonBreak.exe --service` consumes a file named `request` in the configured `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`). `DragonBreak.exe --install-service` registers the logon task. The service uses `service.worktree` (default: the folder `DragonBreak.exe` runs from), writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log`, and honors a `stop` file. Do not place a new request while another run is active. Every path in `config/local-settings.json` is optional; `config/local-settings.example.json` lists each path key with its derived default.

## Recovery and evidence

Affected MO2 profile, INI, mod and game-root files are recorded under `<backup_dir>/snapshot-*/manifest.json`. Saves are copied separately to `<backup_dir>/saves-*/manifest.json` **before launch**. Restore a snapshot with:

```powershell
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

This restores snapshot contents, **not** the separate save backup. Live acceptance requires structured receipts under `<mo2_root>/profiles/<profile>/`: `modops-verify.json` (`VERIFY_PASS`), `modops-world.json`, `modops-done.json`, `modops-c1.json` (`tune --c1`), `modops-second-go.json` (second-`go` fastpath), `modops-newgame-e3.json`, `modops-worldqa/<stamp>/`, `logs/go-*.log`, and service queue logs. A file on disk, a log line, or an offline unit test alone is never a live-world PASS.

## Controls

The toolkit assigns these keyboard defaults through `config/mcm-presets.json` (MCM Helper settings written by the ModOps MCM Presets mod). Keys are DirectInput scan codes chosen to avoid the vanilla controls and the keys other installed mods use; `config/hotkey-defaults.json` holds the registry and a test enforces it. The owner can rebind any of them in the mod's MCM.

| Feature | Key | Scan code |
|---|---|---|
| Photo Mode: open photo mode | F7 | 65 |
| Photo Mode: open gallery | F8 | 66 |
| Photo Mode: take photo | Numpad 0 | 82 |
| Follower Stats: open window | F6 | 64 |
| True Directional Movement: switch target left | Numpad 4 | 75 |
| True Directional Movement: switch target right | Numpad 6 | 77 |
| True Directional Movement: lock behind target | Numpad 8 | 72 |
| BFCO: power attack | Numpad 1 | 79 |
| BFCO: combo power attack | Numpad 3 | 81 |

Already bound by default and left alone: TDM lock-on (middle mouse), Compare Equipment (V), JunkIt (M, N, B), Dialogue History, Open Animation Replacer UI (Shift+O), Immersive Equipment Displays (Backspace). Not assigned: TK Dodge RE 3.3.0 keyboard dodge (its tk-dodge.toml binds only gamepad LB; G stays free for it), It Just Works (no key needed), Follower Equip Control quick trade (INI-only, no preset channel) and Toggle Compass Hotkey (classic MCM, bind in game).

## Limits

- **Tier verification and cold-install scope:** the **1,000** and **1,500** tiers (`VERIFIED_MAX = 1500`, `scale.tier_status["1500"] = "VERIFIED"`) are live-verified; **tiers above 1,500 are `UNVERIFIED`**. In `v1.1.0`, the **Smoke** tier (`14` entries) passes a cold install from zero archives in an isolated root (`Smoke` requires a configured local vision CLI backend such as `agy` or `claude`). Full `1,000`/`1,500` profiles still reference **78 `local`** and **22 `translation`** owner-supplied entries (plus `1` Nexus entry awaiting a pinned `fileid`) that `acquire` does not fabricate on an unseeded PC; zero-seed full-tier cold provisioning is scheduled for `v1.2.0`.
- **Known save-check crash:** About **2 of 12** recent 1,000-tier VERIFY runs crashed while loading the save-check save right after the in-world action checks. 42 repeated save/load cycles, with and without the QA plugin, did not reproduce it, so the cause is unknown. A crash always fails the run.
- **Bare-PC vision fallback:** on non-smoke `VERIFY` runs where zero AI vision backends are installed on the PC (`NOT_INSTALLED`, `LOCAL_PORT_CLOSED`, or `LOCAL_CPU_SERVICE_DOWN` in `tools/modops_worldqa.py::VISION_ABSENT_REASONS`), `tools/modops_worldqa.py::deterministic_vision_fallback` accepts `DETERMINISTIC_NO_BACKEND` only when all native startup, action, combat, performance, face-fix, UI-closure, and save-check gates pass and screenshots are written to disk. Smoke runs never qualify, and if a vision CLI is installed, screenshot judgments remain strict.
- **Foreground focus:** another program that steals the foreground window during `VERIFY` stops the run as `UNVERIFIED` instead of sending synthetic keys to the wrong window; rerun when the desktop is idle.
- **Kept in English on purpose:** **93 kept-original strings** (89 distinct cipher-script, acronym, code and animation-tag texts, listed in `cht-todo.json` `kept_source_entries`), **970 editor-style identifiers**, **2 skipped localization overrides** (a localized winning parent), the Rainbows Remade startup line (an SKSE DLL message, not a script), and the SkyUI `MCM: Registered <N> new menu(s).` line.
- **Grass precache and LOD:** offline `FasterNGIO 1.6` precache (`python -B tools/modops.py grass --profile ModOps-Main --execute`) and `DynDOLOD` (`python -B tools/modops.py lod --profile ModOps-Main`) require an idle MO2/Skyrim desktop and run sequentially (grass before LOD). `VERIFY` consumes an existing valid grass cache or skips inline helper execution cleanly.
- **Runtime and framework limits on 1.7.104:** RaceMenu and standalone HDT-SMP/FSMP have no verified `1.7.104` DLL builds, so RaceMenu morph plugins stay disabled and SMP cloth/hair physics remain inert (CBPC bounce remains active); Compass Navigation Overhaul loses its MCM page for the same runtime reason. Optional framework APIs (NPCs Names Distributor, Perk Entry Point Extender, SmoothCam, Merge Mapper) are omitted unless added to the catalogue. Runtime repair has not been proven against an arbitrary crash, and a boot or offline PASS is not proof of crash-free play.
- **Classic MCM menus:** non-MCM-Helper menus cannot be written offline in `v1.1.0`; optional in-game preferences (EVG Conditional Idles, Simple Fishing Overhaul, Starfrost, Real Rabbits HD, Simple Taxes, Toggle Compass Hotkey) use playable defaults unless adjusted by the owner. MCM Helper menus intentionally left at author defaults are listed under `__policy__.defaults_ok` in `config/mcm-presets.json`.
- **Mandatory owner boundaries:** credentials, sign-in, CAPTCHA, payment decisions, and Nexus website download clicks remain owner-only.

## Development

Verified baseline on `develop`: commit `e5b1817fd5a8d7eb40de337a87440333360258b9` (self-hosted GitHub Actions run `47522456489` on `Skyrim-ModOps-Dev-Windows`: `success`). Codebase size at `e5b1817f`: `76` flat `tools/*.py` files (`32,497` LOC) and `218` `tests/*.py` files (`38,913` LOC), combined `71,410` LOC (`<= 74,000` M1 cap, `78.27` mean bytes/line); `tools/modops.py` exposes `27` CLI subcommands. LOC ceilings: `M1` (`v1.1.0`) keeps `tools/*.py <= 32,500`; the post-`v1.1.0` `M2+` 6-engine consolidation may use `tools/*.py <= 36,000`, and `M2+` engine code is never merged into `M1`.

Offline verification gates (`.agents/rules/04-teamwork-and-model-routing.md` and `.agents/rules/05-ultra-lean-lifecycle-and-precision.md`):

```powershell
python -B tests/run_parallel.py
python -B -m unittest discover -s tests -p "test_*.py"
```

- `python -B tests/run_parallel.py` passes all `891` tests (including `7` precision tests in `tests/test_precision_required_settings.py`) in `<= 33.0s` across dual `TEMP` runs with `0` repository `__pycache__` directories.
- `tests/test_smoke_model_translate.py` completes in `< 90s`.

See [localization](docs/LOCALIZATION.md), [mod sources](docs/MOD-SOURCE-POLICY.md) and [build pipeline](docs/build-pipeline.md).
