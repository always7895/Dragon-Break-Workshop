# Dragon Break Workshop

Dragon Break Workshop uses **DragonBreak.exe** and Mod Organizer 2 (MO2) to turn an owned **Steam Skyrim Special Edition 1.7.104** installation into a **Traditional Chinese (Taiwan), 1,000-mod-tier** game. It installs or repairs the profile, verifies one game launch, or starts a play session. **Only the 1,000 tier has been verified on the live installation.**

## Requirements

- Windows; Steam Skyrim Special Edition **1.7.104** with **Dawnguard, HearthFires and Dragonborn** DLC; an internet connection and a **free Nexus Mods account**. No Nexus Premium or other paid modding service is required.
- On Start, the launcher uses compatible Python **3.12+** or provisions pinned Python, discovers the game in Steam libraries, and fills missing local settings. It provisions portable MO2 and its instance and SKSE shortcut, SKSE64, the VC++ runtime, missing first-run INIs and Engine Fixes Part 2 as needed. Downloads are verified; root prerequisites can come from the cache or the bootstrap download page.
- Keep `DragonBreak.exe` in the project root beside `tools/modops.py`. In a source checkout, `go.cmd` only builds it when stale and starts it.

## Start

1. Double-click **`DragonBreak.exe`**. In **Settings**, review the folders, profile (default `ModOps-Main`) and language; choose **1,000** or **Smoke test** (14 entries, save-check always on). Click **Start** to provision missing prerequisites and run the selected tier.
2. **Verify (default):** Leave **Keep game open after final check (`--play`)** unchecked; click **Start**. One SKSE launch checks startup and in-world QA (Riverwood, walking and idle), closes the game, and restores temporary QA settings. Only a full startup/world/cleanup pass yields `VERIFY_PASS`.
3. **Play:** Enable **Keep game open after final check (`--play`)** in Settings, then click **Start**. It uses one normal-profile boot without QA COC or automatic QA cleanup; the focus/IME guardian remains attached until the game closes.
4. If prompted for root prerequisites, open `<downloads_dir>/modops-bootstrap-downloads.html`; for mod archives, open `<downloads_dir>/modops-nexus-click.html` (default: `<mo2_root>/downloads/`; the GUI **Open download page** button opens the mod page). **You** sign in, handle any CAPTCHA, click Nexus downloads and respond to Windows UAC prompts. Nexus website download automation is not allowed. While the run is waiting, it continues automatically when verified downloads arrive; bootstrap waits up to one hour. Click **Start** again only if the run has ended or timed out.

Unattended verification: `DragonBreak.exe --service` (registered once with `--install-service`) runs `go` for each `request` file placed in its queue (`service.queue` in `config/local-settings.json`, default `D:\t\runner`), writing `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log` there; a `stop` file pauses it. The old `go-runner.ps1` scripts are retired. Whenever a run waits for Nexus downloads, `modops-nexus-click.html` opens once on your desktop.

CLI alternative, for an already provisioned installation with compatible Python and configured game and MO2 paths: `python -B tools/modops.py go --profile ModOps-Main` (append `--play` to play). This direct command does not run bootstrap. `python -B tools/modops.py update --profile ModOps-Main` previews updates (add `--apply` to apply). For other commands, use `python -B tools/modops.py <command> --help`.

For the 1,000 tier, save/reload verification is opt-in: set `"save_check": true` in `config/local-settings.json` or pass `--save-check` to `go`. Use `--no-save-check` to override the setting for one run. It is ignored in play mode or with `--no-world-qa`. Smoke test always requires save-check.
VERIFY can recognize a fast reload when the game window is blank immediately after the load command and the next sample shows the world. It still requires a closed console and a responsive, changing world for 20 seconds after loading. A written save or a submitted load command is not a pass.

## Archive cache

- Before writing the click page, the run checks the archive cache, MO2 downloads and your browser Downloads folder. Archives are identified by SHA256 or by Nexus MD5 metadata. The click page lists only archives that are still missing, each once.
- The cache is `download_cache_dir` in `config/local-settings.json`, `MODOPS_DOWNLOAD_CACHE` or `--download-cache`. It defaults to `E:\DBW-Cache` if drive E: exists and is not the Windows drive. Set it to `off` to disable it.
- After a verified install, the archive is kept in the cache, by hardlink on the same drive or otherwise by a checked copy that keeps 2 GiB free. `dbw-cache-index.json` records the hashes and Nexus file IDs, so cached Nexus archives later need no click and no metadata request. Archives you put in the cache yourself are never moved or changed.
- Partial downloads unchanged for 30 minutes (`.crdownload`, `.part` and similar) are moved to `.dbw-quarantine/` in MO2 downloads or the cache. The same happens to files with the catalogue archive name but wrong bytes, and to kept cache files whose hash changed. `quarantine.json` records each move. Browser partial downloads are left alone.
- **Keeping the cache across a Windows reinstall:** keep the cache on a non-system drive, such as `E:\DBW-Cache`, and do not format that drive. After reinstalling, point `download_cache_dir` at the same folder again, or keep the default. The next run takes every cached archive without a click.

## Recovery

- Before a game launch, saves are backed up to `<backup_dir>/saves-<timestamp>-<id>/`, with a `manifest.json` and `formal/` and/or `profile/` save folders.
- Before affected files are changed, the profile, INIs and relevant game/mod files are snapshotted under `<backup_dir>/snapshot-<timestamp>-<id>/` with a `manifest.json`.
- Restore a recorded snapshot with `python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-..."`. **This restores snapshot state, not the separately backed-up saves.**
- After completing missing manual downloads, let an active run continue automatically. After a run has ended or timed out, or after restoring, click **Start** again (or rerun `go --profile ModOps-Main` on an already provisioned installation).

## Evidence

- `<mo2_root>/profiles/<profile>/modops-*.json`, especially `modops-verify.json` and `modops-world.json`.
- `<mo2_root>/profiles/<profile>/modops-worldqa/<stamp>/` for each in-world QA run's evidence.
- If an action stops with `AIM_AWAY_FROM_NPCS_UNVERIFIED`, no attack input was sent for that group. QA allows at most four camera moves to establish a downward pitch of −1.1 radians or lower with a known, non-actor crosshair target.
- For draw and sheathe, VERIFY waits for the Ready Weapon input group to be enabled, sends `R` once, and checks the native weapon state. Waiting for permission and confirming the transition share a 12-second limit. A keypress alone does not pass.
- Before sending Space or holding W with the mapped Sprint key, VERIFY checks that the corresponding input bindings are enabled. Waiting for these controls uses time from the existing 9.5-second sprint observation allowance. Running forward does not count as sprinting.
- `<project>/logs/go-*.log` for GUI runs; `<service.queue>/runner.log` and `run-*.log` for verification service runs (example queue: `D:\t\runner`).

## Not verified / exceptions

- The 1,000 tier (1,057 catalogue entries) has prior successful in-world runs on an existing installation. That does not certify a new candidate; check its own `modops-verify.json`. The 1,500 tier adds 500 source/file-pinned catalogue candidates (1,557 total); **these additions are UNVERIFIED, not installed or downloaded, and do not change the selected size of 1,000**. Nexus archive downloads require owner clicks.
- Fresh bootstrap and the 14-entry smoke tier are **pending verification**. Fresh installation of the full 1,000 tier and a clean Windows image are not claimed; live verification used the existing installation.
- **Runtime crash repair has not been validated against a real crash.** Normal VERIFY collects available crash evidence and stops on a world-QA crash; it does not quarantine a mod or retry. The separate soak command may quarantine an evidence-backed suspect or named DLL-dialog provider and retry, with safety checks and at most three game launches. PLAY crash handling is report-only regardless of whether saves are present.
- **Grass precache is optional and UNVERIFIED.**
- OpenCC s2twp is phrase-based and context-blind; ambiguous senses may need review.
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
