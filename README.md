# Dragon Break Workshop

Dragon Break Workshop prepares a portable Mod Organizer 2 (MO2) installation and profile for Steam Skyrim Special Edition **1.7.104** on Windows, with Traditional Chinese (Taiwan) localization. The 1,000 and 1,500 tiers are live-verified; every new installation or profile must earn its own `VERIFY_PASS`.

## Install and start

1. **Game:** install Steam Skyrim SE 1.7.104 (with all three DLC masters) in a library outside `Program Files`. Set Steam Automatic Updates to *Only update this game when I launch it*. If the game has never run on this PC, start it once from Steam to the main menu so default INIs exist, then quit. Afterwards always start through Dragon Break Workshop.
2. **Folder:** extract the release to a short plain folder (at most 34 characters, for example `C:\DBW`) outside OneDrive and `Program Files`, with no symlinks or junctions. This keeps the deepest mod path within Windows `MAX_PATH`. Bootstrap `[preflight]` also recommends a pagefile of at least 20480 MB and Defender exclusions for the game, `MO2`, `ModOps-Tools` and `MO2\downloads`.
3. **Settings (optional):** every key in `config/local-settings.json` is optional; `config/local-settings.example.json` lists each one with its derived default. On a non-system drive `download_cache_dir` defaults to `<drive>\DBW-Cache` (archives verify by SHA-256/MD5). If `Documents` is redirected into OneDrive, set `ini_dir` to a folder outside it.
4. **Start:** in a release folder double-click `DragonBreak.exe`; in a source checkout run `go.cmd` (it rebuilds the launcher offline when stale). In **Settings** choose the profile (`ModOps-Main`) and size (`Smoke test`, `1000` or `1500`), leave `--play` unchecked to verify, and click **Start**.
   - **Verify** (default) prepares the profile, runs one SKSE startup and in-world QA, closes the game and runs post-verify checks. Only completed checks produce `VERIFY_PASS`.
   - **Play:** enable `--play` to launch a normal session and keep it open. Play mode is not VERIFY.
   - **Smoke:** a 14-entry cold-install profile (`config/smoke-tier.json`) with no owner-local mods.
5. **Owner actions:** approve the one-time Visual C++ 2015-2022 x64 Redistributable and UAC prompts. The launcher provisions pinned Python, 7-Zip, MO2 and Engine Fixes; click the official SKSE link on `modops-bootstrap-downloads.html` if it opens. For Nexus archives, sign in (free account), solve any CAPTCHA and click the links on `modops-nexus-click.html`; the toolkit never automates Nexus clicks and resumes once archives pass hash checks.

On an already provisioned installation: `python -B tools/modops.py go --profile ModOps-Main --size 1500` (add `--dry-run` to preview).

## Unattended verification

`DragonBreak.exe --service` consumes a `request` file in `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`); `DragonBreak.exe --install-service` registers the logon task. It writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log`, and honors a `stop` file. Place one request at a time.

## Recovery and evidence

Before installing, profile, INI, mod and game-root files are snapshotted under `<backup_dir>/snapshot-*/`; saves are copied to `<backup_dir>/saves-*/` before every launch. Restore a snapshot (not the save backup) with:

```powershell
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

Live acceptance needs current receipts in `<mo2_root>/profiles/<profile>/`: `modops-verify.json` (`VERIFY_PASS`), `modops-world.json`, `modops-done.json` and `modops-worldqa/<stamp>/`. A log line or offline test alone is never a live PASS.

## Controls

Keyboard defaults come from `config/mcm-presets.json` (DirectInput scan codes, registry in `config/hotkey-defaults.json`, enforced by a test). Rebind any of them in the mod's MCM.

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

Mod defaults left alone: TDM lock-on (middle mouse), Compare Equipment (V), JunkIt (M, N, B), Animation Replacer UI (Shift+O), Immersive Equipment Displays (Backspace). G stays free for TK Dodge.

## Limits

- Tiers above 1,500 are `UNVERIFIED`. Full tiers still need owner-supplied local and translation archives on an unseeded PC.
- A rare crash while loading the save-check save has not been reproduced; any crash fails the run.
- Another window taking focus during VERIFY stops the run as `UNVERIFIED`; rerun on an idle desktop.
- Grass precache and LOD need an idle desktop and run grass first, then LOD.
- RaceMenu and HDT-SMP have no verified 1.7.104 builds, so morphs and SMP physics stay inert.
- Classic (non-MCM-Helper) menus use playable defaults.
- Credentials, sign-in, CAPTCHA, payments and Nexus download clicks remain owner-only.

## Docs

[AI models](docs/MODELS.md) and [scaling to 4,000 mods](docs/SCALE-4000-GUIDE.md). Tests: `python -B tests/run_parallel.py`.
