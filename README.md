# Dragon Break Workshop

Prepares a portable Mod Organizer 2 (MO2) installation and profile for Steam Skyrim Special Edition **1.7.104** on Windows, with Traditional Chinese (Taiwan) localization. Live-verified tiers: 1000, 1500. Every new installation or profile must earn its own `VERIFY_PASS`.

## Install and start

1. **Game:** install Steam Skyrim SE 1.7.104 (with all three DLC masters) in a library outside `Program Files` and set Steam Automatic Updates to *Only update this game when I launch it*. If the game has never run on this PC, start it once from Steam to the main menu, then quit. Afterwards always start through Dragon Break Workshop.
2. **Folder:** extract the release to a short plain folder (at most 34 characters, for example `C:\DBW`) outside OneDrive and `Program Files`, with no symlinks or junctions. If `Documents` is redirected into OneDrive, set `ini_dir` in `config/local-settings.json` to a folder outside it; `config/local-settings.example.json` lists every optional key.
3. **Start:** double-click `DragonBreak.exe`, or run `go.cmd` in a source checkout. In **Settings** choose the profile (`ModOps-Main`) and size (`Smoke test`, or any built tier from 1000 to 10000), then click **Play**.
   - **Verify** (default, `--play` unchecked) runs one SKSE startup with in-world QA and closes the game. Only completed checks produce `VERIFY_PASS`.
   - `--play` checked keeps the game open after the final check. It is not VERIFY.
4. **Owner actions:** approve the UAC prompt; it installs the Visual C++ x64 Redistributable and applies the pagefile size and Defender exclusions where needed. Python, 7-Zip, MO2, Engine Fixes and portable .NET 10.0.16 are provisioned for you. Sign in to Nexus (free account), solve any CAPTCHA and click the links on `modops-bootstrap-downloads.html` (SKSE) and `modops-nexus-click.html` (mods). The toolkit never automates Nexus clicks and resumes once archives pass hash checks.

Without the launcher: `python -B tools/modops.py go --profile ModOps-Main --size 1500` (add `--dry-run` to preview).

## Unattended verification

`DragonBreak.exe --service` consumes one `request` file at a time in `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`), writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log`, and honors a `stop` file. `DragonBreak.exe --install-service` registers the logon task.

## Recovery

Profile, INI, mod and game-root files are snapshotted under `<backup_dir>/snapshot-*/` before installing; saves are copied to `<backup_dir>/saves-*/` before every launch. Restore a snapshot (not the save backup) with:

```powershell
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

## Controls

Rebind any of these in the mod's MCM. Defaults: `config/hotkey-defaults.json`.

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

- Larger tiers than those listed above are `UNVERIFIED`. Full tiers still need owner-supplied local and translation archives on an unseeded PC.
- If another window takes focus during VERIFY, the run tries to regain it up to 3 times, then stops as `UNVERIFIED`. It never fights your own input, so leave the desktop idle.
- RaceMenu has no verified 1.7.104 build, so its morphs stay inert.

## Docs

[AI models](docs/MODELS.md) and [scaling to 4,000 mods](docs/SCALE-4000-GUIDE.md). Tests: `python -B tests/run_parallel.py`.
