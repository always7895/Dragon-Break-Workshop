# Dragon Break Workshop

Dragon Break Workshop uses **DragonBreak.exe** and Mod Organizer 2 (MO2) to turn an owned **Steam Skyrim Special Edition 1.7.104** installation into a **Traditional Chinese (Taiwan), 1,000-mod-tier** game. It installs or repairs the profile, verifies one game launch, or starts a play session. **Only the 1,000 tier has been verified on the live installation.**

## Requirements

- Windows; Steam Skyrim Special Edition **1.7.104** with **Dawnguard, HearthFires and Dragonborn** DLC; matching SKSE; portable MO2 containing `ModOrganizer.exe`.
- Python **3.12+**, using only the standard library; a **free Nexus Mods account**. No Nexus Premium or other paid modding service is required.
- Copy `config/local-settings.example.json` to `config/local-settings.json`. Set `game_root` (folder with `SkyrimSE.exe`), `mo2_root` (folder with `ModOrganizer.exe`) and `backup_dir`. Adjust `ini_dir`, `downloads_dir` and `tools_dir` if needed.
- Keep `DragonBreak.exe` in the project root beside `tools/modops.py`. If it is missing or outdated, run `go.cmd` to build and open it.

## Start

1. Double-click **`DragonBreak.exe`**. In **Settings**, confirm MO2 folder, Game Data folder, backup folder, profile (default `ModOps-Main`), language and the **1,000** tier.
2. **Verify (default):** Leave **Keep game open after final check (`--play`)** unchecked; click **Start**. One SKSE launch checks startup and in-world QA (Riverwood, walking and idle), closes the game, and restores temporary QA settings. Only a full startup/world/cleanup pass yields `VERIFY_PASS`.
3. **Play:** Enable **Keep game open after final check (`--play`)** in Settings, then click **Start**. It uses one normal-profile boot without QA COC or automatic QA cleanup; the focus/IME guardian remains attached until the game closes.
4. If archives are missing, open `<downloads_dir>/modops-nexus-click.html` (default: `<mo2_root>/downloads/modops-nexus-click.html`) (or the GUI **Open download page** button). **You** sign in, handle any CAPTCHA, and click each Nexus **Slow Download** link; Nexus website download automation is not allowed. Acknowledge a Windows UAC prompt only if one appears. After setup, no per-mod installation clicks beyond the Nexus downloads are intended.

CLI alternative: `python -B tools/modops.py go --profile ModOps-Main` (append `--play` to play). `python -B tools/modops.py update --profile ModOps-Main` previews updates (add `--apply` to apply). For other commands, use `python -B tools/modops.py <command> --help`.

Save/reload verification is opt-in: set `"save_check": true` in `config/local-settings.json` or pass `--save-check` to `go`. Use `--no-save-check` to override the setting for one run. It is ignored in play mode or with `--no-world-qa`.

## Recovery

- Before a game launch, saves are backed up to `<backup_dir>/saves-<timestamp>-<id>/`, with a `manifest.json` and `formal/` and/or `profile/` save folders.
- Before affected files are changed, the profile, INIs and relevant game/mod files are snapshotted under `<backup_dir>/snapshot-<timestamp>-<id>/` with a `manifest.json`.
- Restore a recorded snapshot with `python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-..."`. **This restores snapshot state, not the separately backed-up saves.**
- After completing missing manual downloads or restoring, click **Start** again (or rerun `go --profile ModOps-Main`).

## Evidence

- `<mo2_root>/profiles/<profile>/modops-*.json`, especially `modops-verify.json` and `modops-world.json`.
- `<mo2_root>/profiles/<profile>/modops-worldqa/<stamp>/` for each in-world QA run's evidence.
- `<project>/logs/go-*.log` for GUI runs; `<service.queue>/runner.log` and `run-*.log` for verification service runs (example queue: `D:\t\runner`).

## Not verified / exceptions

- **Verified:** 1,000-mod tier (the baseline catalogue has 1,057 entries). **1,500+ tiers are unverified.**
- **Fresh install from zero is unverified by owner decision.** Verification was performed on the existing live installation.
- **Runtime crash repair has not been validated against a real crash.** Normal VERIFY collects available crash evidence and stops on a world-QA crash; it does not quarantine a mod or retry. The separate soak command may quarantine an evidence-backed suspect or named DLL-dialog provider and retry, with safety checks and at most three game launches. PLAY crash handling is report-only regardless of whether saves are present.
- **Grass precache is optional and UNVERIFIED.**
- 87 kept-source strings and two localized-parent INFO strings remain in English.
- One Rainbows `.pex` message, **“Rainbows Remade initialized”**, remains in English.
- **SSE Engine Fixes 7.0.21-beta5** is labelled for runtime 1.7.99, and **Papyrus Tweaks NG 4.2.1** is beta/experimental; evidence is limited to live-world passes.
- An intermittent QA save-load crash is under investigation.
- Intermittent main-menu stalls are handled by **one guarded console resend during QA**; this is not proof that stalls cannot recur.

## Development

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```

Self-hosted Windows CI checks Python syntax, PowerShell 5.1 scripts and offline tests. See [localization](docs/LOCALIZATION.md) and [mod source rules](docs/MOD-SOURCE-POLICY.md).
