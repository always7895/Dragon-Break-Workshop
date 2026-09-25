---
name: skyrim-runtime-qa
description: Runs Skyrim runtime QA through MO2 on the disposable QA profile — preflight, snapshot, launch, keyboard-driven menus and movement, save round-trips, screenshots, VFS proofs and postflight protection checks. Use when launching the game, staging or verifying a mod or DLL change in the QA profile, or working on playtest tasks T1–T6.
---

# Skyrim runtime QA

Runtime work follows the authority and safety rules in `AGENTS.md`. Native DLL changes need the owner's release of `DLL_LOCK` for that change. This skill is the procedure; `scripts/runtime/SkyrimQa.ps1` holds the tools.

## Targets

| Item | Value |
|---|---|
| Game | SkyrimSE 1.7.104, SKSE 2.3.1, `E:\SteamLibrary\steamapps\common\Skyrim Special Edition` |
| MO2 | 2.5.2, `E:\Modding\Skyrim\MO2` (override with `MODOPS_MO2_ROOT`) |
| QA profile | `Skyrim ModOps Final QA 20260923`; local saves in the profile's `saves` folder; disposable |
| Protected | formal profile `Skyrim CHT BFCO - LOD Build`; 206 formal saves in `private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json` |
| Playtest criteria | `private-evidence/project-final/PROJECT-COMPLETION-PLAN.json` |

Keep evidence for each session in `private-evidence/project-final/evidence/<batch>/`, with a `RESULT.json` stating PASS, PARTIAL, UNKNOWN or BLOCKED for each task and its limits.

## Session procedure

1. **Preflight.** Make sure no `SkyrimSE`, `skse64_loader` or `ModOrganizer` process is running. Don't adopt or kill processes you didn't start. Run `Test-QaFormalSaves -Baseline <FORMAL-SAVES.json>` and require `Pass`. Check `nvidia-smi` free VRAM and record it.
2. **Snapshot before writes.** Copy the QA profile, the formal profile and `ModOrganizer.ini` into the batch folder with a SHA256 manifest. Record hashes of any mod file you'll change, and confirm new mod folders don't exist yet.
3. **Prove the effective files.** MO2 priority is the reverse of the UI: the first `modlist.txt` entry wins. Prove winners with `Invoke-QaVfsProbe` instead of inferring them from order.
4. **Launch.** Use `Start-QaGame -ProfileName <QA profile>`, which runs MO2's `run -e SKSE`, then call `Set-QaForeground` before any input. The main menu appears roughly 45–65 s after start.
5. **Drive the game with the keyboard.**
   - Skyrim reads DirectInput, so use `Send-QaKey` (hardware scan codes).
   - Main menu: `Enter` selects the highlighted `繼續`; a second `Enter` confirms `從最近的存檔繼續遊戲嗎？`. Loading a save takes about 60 s.
   - Movement: `Send-QaKey W 2000` walks forward for 2 s. `F5` quicksaves.
   - `Send-QaMouseMove` turns the camera. Absolute mouse clicks don't reach the game's cursor.
6. **Observe.**
   - Take a screenshot with `Save-QaScreen` after every step and look at it.
   - `Get-QaImageDifference` returns about 1 for an idle scene and over 40 after walking a few metres.
   - SKSE and plugin logs are in `Documents\My Games\Skyrim Special Edition\SKSE`. `skse64.log` lists `loaded correctly` per plugin. Crashes write `crash-*.log` there (CrashLogger).
7. **Close.** `Stop-QaGame` closes the recorded game window, waits for MO2 to exit, and returns any process still running (it should return nothing).
8. **Postflight.**
   - Re-run `Test-QaFormalSaves`.
   - Diff the QA and formal profiles against the snapshot. MO2 rewrites `plugins.txt` (header and line endings) on every launch; that's expected.
   - Anything touching the formal profile or formal saves is a stop-and-restore event.

## Known pitfalls

- **Screenshots:** a DPI-unaware process captures only the top-left 2560×1440 of the 150 %-scaled 4K screen, so menus look missing. `SkyrimQa.ps1` calls `SetProcessDPIAware` for this reason.
- **Scripts under MO2's usvfs:**
  - PowerShell 7 exits silently.
  - Windows PowerShell 5.1 can't autoload modules, so `Get-FileHash` is missing there. `Probe-Mo2Vfs.ps1` therefore uses .NET SHA256.
- **VRAM:** TabbyAPI (`D:\tabbyAPI`, not part of this project) holds about 31.5 GB of the 32 GB. The game still reaches the world, but textures can render white and the GPU sits at 100 %, so visual and performance results are not meaningful. Stopping TabbyAPI needs the owner's consent.
- **Malformed plugin:** MO2 logs `zzz - Magic School CHT.esp: record incomplete`.
- **Credentials:** never automate Nexus login or CAPTCHA pages.

## Status (2026-09-25)

- OAR 3.2.1 QA canary: PASS at the main menu (`claude-oar-canary-01`).
- T1, T2 and T3: PASS. T5 and T6: partial. T4: blocked, because BDI and the animation consumers are disabled (`claude-t2t3-01`).
- Next: free VRAM with the owner's consent before visual or performance QA. Qualify BDI and the animation stack for T4. Check MCM and zh-TW string coverage for T5.
