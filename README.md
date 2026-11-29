# Dragon Break Workshop

Dragon Break Workshop prepares a Mod Organizer 2 (MO2) profile for Steam Skyrim Special Edition **1.7.104** on Windows. The 1,000 tier has prior live verification on an existing installation. A new run must earn its own `VERIFY_PASS`.

## Start

You need Windows, Steam Skyrim SE 1.7.104 with the three official DLCs, and internet access. The Python toolkit uses Python 3 and the standard library. The launcher can provision pinned Python and other missing prerequisites. A free Nexus Mods account is needed for missing Nexus archives; Premium is not required.

Double-click **`DragonBreak.exe`** in the project root beside `tools/modops.py`. In a source checkout, run **`go.cmd`**; it builds the executable if stale, then starts it. Choose the profile and size in Settings, then Start.

- **Verify:** the default runs the prepared profile through one SKSE startup and Riverwood world QA, closes the game, and checks cleanup. Only completed checks can produce `VERIFY_PASS`.
- **Play:** enable `--play` in Settings to keep a normal-profile session open. This is not in-world VERIFY.
- **Smoke:** a 14-entry test profile, not proof of a fresh full installation.

The toolkit checks requirements and archive identity, acquires verified GitHub/direct files, installs verified archives, prepares MO2/SKSE and other pinned prerequisites, sets profile order, runs LOOT with a guarded fallback, applies configured generators, prepares Traditional Chinese localization, and checks compatibility before launch. It snapshots affected files before changes and backs up saves before the game starts. Optional generators run only when configured and safe. After a complete VERIFY, guarded cleanup removes obsolete mods, unneeded downloads and older backups; cleanup failure prevents `VERIFY_PASS`.

**Owner actions:** sign in, solve CAPTCHA, make any payment or upgrade decision, and click Nexus download links on the automatically opened `<downloads>/modops-nexus-click.html` page. The software never automates Nexus website download clicks. It resumes once the required local archives pass identity checks. Missing bootstrap prerequisites may have a separate download page.

For an already configured installation, the direct CLI is `python -B tools/modops.py go --profile ModOps-Main`; it does **not** bootstrap missing launcher prerequisites. Preview without changes using `go --profile ModOps-Main --dry-run`.

## Unattended verification

`DragonBreak.exe --service` consumes a file named `request` in the configured `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`). `DragonBreak.exe --install-service` registers the logon task. The service uses `service.worktree` (default: the folder `DragonBreak.exe` runs from), writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log`, and honors a `stop` file. Do not place a new request while another run is active. Every path in `config/local-settings.json` is optional; `config/local-settings.example.json` lists each key with its derived default.

## Recovery and evidence

Affected MO2 profile, INI, mod and game-root files are recorded under `<backup_dir>/snapshot-*/manifest.json`. Saves are copied separately to `<backup_dir>/saves-*/manifest.json` **before launch**. Restore a snapshot with:

```powershell
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

This restores snapshot contents, **not** the separate save backup. Check `<mo2_root>/profiles/<profile>/modops-verify.json`, `modops-world.json`, `modops-worldqa/<stamp>/`, other `modops-*.json` receipts, `logs/go-*.log`, and the service queue logs. A file, a log line or a successful offline test alone is not a live-world PASS.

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

Already bound by default and left alone: TDM lock-on (middle mouse), TK Dodge (G), Compare Equipment (V), JunkIt (M, N, B), Dialogue History, Open Animation Replacer UI (Shift+O), Immersive Equipment Displays (Backspace). Not assigned: It Just Works (no key needed), Follower Equip Control quick trade (INI-only, no preset channel) and Toggle Compass Hotkey (classic MCM, bind in game).

## Limits

- The **1,000 tier** has live evidence on an existing installation. The **1,500 tier** is the audited ceiling (`VERIFIED_MAX`) with no live run yet; **tiers above 1,500 are unverified**. The extra 500 entries at 1,500 are catalogue candidates, not proof of an install. The smoke tier passed a cold install from zero in an isolated root; fresh-PC setup and a fresh full-tier install have not been end-to-end verified.
- About **2 of 12** recent 1,000-tier VERIFY runs crashed while loading the save-check save right after the in-world action checks. 42 repeated save/load cycles, with and without the QA plugin, did not reproduce it, so the cause is unknown. A crash always fails the run.
- Another program that opens a console window during VERIFY (for example a scheduled task) can take the foreground. The run then stops as UNVERIFIED instead of typing into that window; rerun it.
- Kept in English on purpose: **93 kept-original strings** (89 distinct cipher-script, acronym, code and animation-tag texts, listed in `cht-todo.json` `kept_source_entries`), **970 editor-style identifiers**, **2 skipped localization overrides** (a localized winning parent), the Rainbows Remade startup line (an SKSE DLL message, not a script) and the SkyUI `MCM: Registered <N> new menu(s).` line.
- Grass precache may fall back to live grass; a verified grass cache is not guaranteed.
- Runtime repair has **not** been proven against a real crash. A boot or offline PASS is not proof of crash-free play.
- RaceMenu has no 1.7.104 build: no character-creation sliders, and the plugins that need it (XPMSE, RaceMenu morph patches) stay disabled; the Compass Navigation Overhaul MCM page is lost for the same runtime reason.
- Optional framework APIs are not installed (NPCs Names Distributor, Perk Entry Point Extender, SmoothCam, Merge Mapper). The matching plugins log a notice and run without those features; add them to the catalogue only if the features are wanted.
- Classic (non-MCM Helper) MCM menus cannot be preset. The only owner in-game steps are the ones a catalogue note requires: EVG Conditional Idles (disable Shield Cover and Modesty), Simple Fishing Overhaul (bait mechanic) and new-game-only setups (Starfrost and Survival, Real Rabbits HD, Simple Taxes Extended). MCM Helper menus without a preset are recorded under `__policy__.defaults_ok` in `config/mcm-presets.json`.
- Missing or incompatible pinned tools, archives, runtime components, or permissions can block the run. Nexus owner clicks remain mandatory for missing Nexus downloads.

## Development

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```

See [localization](docs/LOCALIZATION.md), [mod sources](docs/MOD-SOURCE-POLICY.md) and [build pipeline](docs/build-pipeline.md).
