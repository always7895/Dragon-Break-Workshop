---
name: skyrim-runtime-qa
description: Runs Skyrim runtime QA through MO2 on the disposable QA profile — preflight, snapshot, launch, keyboard-driven menus and movement, save round-trips, screenshots, VFS proofs and postflight protection checks — and covers the dedicated MO2 instance used by the automatic pipeline's observed launch. Use when launching the game, staging or verifying a mod or DLL change in the QA profile, working on playtest tasks T1–T6, or provisioning or launching in the dedicated instance (QS0a, QS2, S5a).
---

# Skyrim runtime QA

Runtime work follows `AGENTS.md`. The owner pre-approves mod, DLL and profile changes; formal saves are never modified.

- `scripts/runtime/SkyrimQa.ps1` holds the functions.
- `scripts/runtime/Invoke-QaLaunch.ps1` runs one observed launch: formal-save check (the baseline is mandatory), error-dialog capture, screenshots, optional `-Pilot` scenarios while the game runs, logs, a clean close, the stray-save move and `python tools/modops.py qa-verdict`. It writes `result.json` and `verdict.json` and exits with the verdict's code (0 PASS, 1 FAIL, 3 NEEDS_HUMAN, 4 DEFER). The `runtime` stage of `python tools/modops.py update-cycle` calls it with the three scenarios below.
  - The automated owned mode (`-TrialAutomatedInputs`, built only by `tools/autopilot.py`; a manual or legacy launch never binds it) differs: no screenshots, pilots or vision, no stray-save move (`stray_save_move` is `SKIPPED_AUTOMATED`), the `qa-verdict` result is recorded but its text is not echoed, and it ends with its own exit code (0, 1, 3 or 4) after writing `evidence-manifest.json` (every file of the output folder with its size and SHA256) and printing the digest line `modops-trial-evidence-v1 session=… manifest_sha256=… manifest_bytes=… exit=…` last; a refusal before the output folder exists is the single line `modops-trial-refused-v1 reason=…` and exit 1.
- Verdicts come from code, never from a model: dialogs, SKSE refusals outside `rules.known_rejected`, missing expected DLLs, crash logs, formal saves, missing or unsure vision and failed pilots all fail closed; FOCUS_LOST or OWNER_ACTIVE defers.
- Mod updates follow the `skyrim-mod-update` skill.

## Targets

| Item | Value |
|---|---|
| Game | SkyrimSE 1.7.104, SKSE 2.3.1, `E:/SteamLibrary/steamapps/common/Skyrim Special Edition` |
| MO2 | 2.5.2, `E:/Modding/Skyrim/MO2` (override with `MODOPS_MO2_ROOT`) |
| QA profile | `Skyrim ModOps Final QA 20260923`; local saves in the profile's `saves` folder; disposable |
| Protected | formal profile `Skyrim CHT BFCO - LOD Build`; 206 formal saves in `private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json` |
| Playtest criteria | `private-evidence/project-final/PROJECT-COMPLETION-PLAN.json` |

Keep evidence for each session in `private-evidence/project-final/evidence/<batch>/`, with a `RESULT.json` stating PASS, PARTIAL, UNKNOWN or BLOCKED for each task and its limits.

## Dedicated instance (automatic pipeline, autonomy S5a)

The automatic pipeline's observed launch runs only in a separate **dedicated MO2 instance**, `E:/Modding/Skyrim/MO2-Autopilot`, never in the real instance. QS2 measurements run in an unmarked clone, `E:/Modding/Skyrim/MO2-Measure`.
- **Plans and evidence** are in `private-evidence/reviews/autonomy-s5a-20261009/` (PLAN-S5a-R4, PLAN-QS0a, PLAN-QS2, PLAN-S5a-NXM-1). Current state is in `.pi/HANDOFF.md`.
- **Provisioning** uses only the reviewed tools, with their bound bytes re-checked first:
  - `qs0a/provision_dedicated_mo2.py` (snapshot, copy, verify, compare, rollback);
  - `qs0a/first_run.py` (seed, start, clean-runtime-folders).

  The owner's Bash allow rules cover exactly `python -I private-evidence/reviews/autonomy-s5a-20261009/qs0a/<tool>.py …` and `…/qs2/qs2_measure.py …`. Keep that exact spelling. Never add `-B`.
- **The copy has no `nxmhandler.exe`** (PLAN-QS0a N1). With it, MO2 would register the copy in the real `nxmhandler.ini`.
- **Formal saves are OneDrive-backed** (cloud reparse tags). Read them only through `autopilot.FormalSaves`, which refuses recall placeholders. A plain `os.lstat` or `open` on a save root can hydrate a file.
- **Elevation (H2a):** the observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for administrator rights, in `runtime-prepare` and again before the marker (HARD_STOP `RUNTIME_ELEVATION_REQUESTED`, row DG7b). A request is a manifest level of `requireAdministrator` or `highestAvailable`, a `uiAccess` of `true`, an external `<binary>.manifest` beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` layer under `AppCompatFlags\Layers` (HKCU or HKLM, both registry views; by the binary's full path or its file name in any folder) or in `__COMPAT_LAYER`; a binary, manifest, registry key or folder listing that cannot be judged also refuses. MO2 would answer the request with a box that only a human click resolves. The manual launch and the PowerShell producer are unchanged.
- **Launcher-only:** marking the instance, consent, Restore, Start and Clear stop are owner clicks on the launcher's pages until the launcher's delegated route is committed; after that, the controller uses only that route for marking, consent, Restore and Start, and clears a stop through it only on the owner's word in chat (`AGENTS.md`, Authority).

## Session procedure

1. **Preflight.** Make sure no `SkyrimSE`, `skse64_loader` or `ModOrganizer` process is running. Don't adopt or kill processes you didn't start. Run `Test-QaFormalSaves -Baseline <FORMAL-SAVES.json>` and require `Pass`. Check `nvidia-smi` free VRAM and record it.
2. **Snapshot before writes.** Copy the QA profile, the formal profile and `ModOrganizer.ini` into the batch folder with a SHA256 manifest. Record hashes of any mod file you'll change, and confirm new mod folders don't exist yet.
3. **Prove the effective files.** MO2 priority is the reverse of the UI: the first `modlist.txt` entry wins. Prove winners with `Invoke-QaVfsProbe` instead of inferring them from order.
4. **Launch.** Use `Start-QaGame -ProfileName <QA profile>`, which runs MO2's `run -e SKSE`, then call `Set-QaForeground` before any input. The main menu appears roughly 45–65 s after start.
5. **Drive the game with a System-One scenario** (the owner's preferred fast path).
   - Write the scenario ahead of time as a JSON state machine in `scripts/runtime/scenarios/`. Each rule is a yes/no question or a lettered choice, mapped to keys, a mouse move, a wait, a state change or a result.
   - `Invoke-QaLaunch.ps1` supplies `qa_pilot.py` the launched process ID, observed main-window handle, and exact process creation FILETIME (`--pid`/`--hwnd`/`--creation-filetime`). For direct `qa_pilot.py` or `qa_keys.py` use, obtain all three from the observed launcher; creation FILETIME is the integer from `.StartTime.ToUniversalTime().ToFileTimeUtc()`. Do not discover or substitute a window by title. These tools require the explicit process/window/creation binding and capture only that window; unavailable capture fails/defer rather than taking a desktop screenshot.
   - Synchronous window capture runs only in an owned, bounded capture child (`Capture-QaWindow.ps1` or the Python pilot's capture-worker entry); a timeout discards its output and never terminates the observed game. Uniform loading frames are withheld and pilot observation retries within its existing timeout without inference or input; blank waits do not advance scenario ticks or usable-duration actions.
   - The pilot takes the foreground only when the owner has not used keyboard or mouse for `MODOPS_QA_IDLE_S` seconds (default 600, checked once at start, after the sidecar is bound: binding hashes the whole models folder and takes minutes, so any keyboard or mouse input during the binding also refuses, whatever `MODOPS_QA_IDLE_S` is); otherwise it writes `pilot.json` with `OWNER_ACTIVE` and exits 4 without touching the game. `Invoke-QaLaunch.ps1` applies the same threshold before it starts the game when pilots are requested: an owner at the PC gets `not_started: OWNER_ACTIVE` and a DEFER verdict, and the game never opens over their work.
   - The pilot asks each state's questions of the xor 1.2 sidecar through `tools/system_one_client.py` (two requests per question on a CPU server: seconds per question, to be measured at runtime, where the old GPU decider took about 80 ms) and logs every decision with its image tokens and milliseconds to `pilot.json`. A client error ends the tick as "nothing confident" (no rule fires), three in a row end the run with `SYSTEM_ONE_ERROR`, and a sidecar that cannot be bound (no System-One folder included: `NO_FOLDER`) ends it with `SYSTEM_ONE_UNAVAILABLE` before the game is touched.
   - When the forward and the reversed request agree on an option, the pilot uses it with its mean probability even below the client's 0.75 floor, so a rule's `min_p` (0.6 in the scenarios) works as before; a disagreement or an exact tie counts as unsure.
   - An answer below the scenario's `min_confidence` waits instead of acting.
   - `continue-walk-save.json` goes from main menu to Continue, the world, F5 and the HUD check in about 17 s. The old way took about 130 s.
   - `reset-riverwood-noon.json` runs `set gamehour to 12` and `coc riverwood` through the scenario's `console` action and quicksaves once the HUD is back (about 25 s). The update cycle runs it right after continue-walk-save, so screenshots, vision checks and frame times always see lit Riverwood: a long t6 walk once ended in Embershard Mine and the next session's frames were black, which the vision questions did not flag.
   - The model reads screen state reliably (menus, confirmation boxes, HUD). It is weak at 3D judgments such as "is a wall ahead", so script movement and let the model gate it.
   - Pass/fail still comes from logs, crash logs and save hashes.
   - `t4-animation-combat.json` runs idle, walk, run, sprint, jump, draw, light attacks, power attack, block and sheathe, and checks the HUD before each step (about 40 s).
   - `t4-combat-features.json` (disposable QA save only) gives and equips an iron sword through the console, switches to third person (gated on the vision model seeing the player character; F and R toggle, and the QA save carries camera and weapon state between runs) and draws it with one attack click (no vision gate), then BFCO light and power attacks, a TK Dodge roll (G while moving; its ini key, scan code 34), spawns a skeever and locks on with TDM (middle mouse, 258) once TrueHUD's enemy bar shows. Pilot PASS does not prove the sword or the lock: the controller checks the recorded attack frames for the sword in hand and the swing, and the dodge and lock frames for the roll and lock-on marker.
   - Before changing a vision question, probe candidates on saved frames whose truth you checked by zooming (`private-evidence/project-final/evidence/final-acceptance-20260927/probe_draw_questions.py`): "is the player holding a sword?" once answered yes on sheathed frames and no on a drawn one.
- T3 save round-trip: `python tools/modops.py qa-roundtrip --before <launch A result.json> --after <launch B result.json> --profile <QA>` passes when A's game closed cleanly (`game_stop: closed`, recorded by `Invoke-QaLaunch.ps1`), no save was written between the launches, and B's first save continues A's last one (same character, play time from the save header continuing within B's running time).
6. **Drive the game with the keyboard** when you need manual steps.
   - `qa_keys.py --pid <PID> --hwnd <HWND> --creation-filetime <FILETIME> <tokens> --out shot.png` (the toolkit's Python, standard library only) requires the observed game PID/window handle/creation identity, sends keys, clicks (`click:left`) or relative mouse moves (`mouse:dx,dy`), then captures only that window. It never discovers a replacement by title or falls back to the desktop.
   - Menus take relative mouse input at about 1 unit per pixel of a 1280-wide screenshot. The cursor starts at the screen center; nudge, screenshot, then click.
   - MCM by keyboard: `Esc` opens the journal on the System page (a first-time tutorial box closes with `Tab`), `Down` x5 selects 模組配置, `Enter` opens it. The mod list is alphabetical; `Down`/`Up` move and `Enter` opens a mod and then a page. Hovering an option with `mouse:dx,dy` shows its help text at the bottom; don't click, that toggles it. The vision model can't read Chinese, so the controller reads the text off the screenshots.
   - Skyrim reads DirectInput, so use `Send-QaKey` (hardware scan codes).
   - Main menu: `Enter` selects the highlighted `繼續`; a second `Enter` confirms `從最近的存檔繼續遊戲嗎？`. Loading a save takes about 60 s.
   - Movement: `Send-QaKey W 2000` walks forward for 2 s. `F5` quicksaves.
   - `Send-QaMouseMove` turns the camera. Absolute mouse clicks don't reach the game's cursor.
7. **Observe.**
   - Use `Save-QaScreenBounded` with the launched process object and observed HWND. It runs the raw `Save-QaScreen` renderer only inside `Capture-QaWindow.ps1` through the owned bounded runner, requires runner PASS and target/frame validation before publication, and retains native results. Python uses the same `PrintWindow(PW_RENDERFULLCONTENT)` renderer into a zeroed memory DIB in its timed capture-only child; the standard-library `Frame` of `qa_vision.py` converts, resizes and PNG-encodes the bytes (Pillow is no longer used, and its HWND ImageGrab, which uses display blitting, never was). No desktop fallback. Unresolved capture failure invalidates the launch verdict. Required scenario recording must finish with the requested usable frames before progression or the pilot stops non-PASS.
   - Owner requirement: visual judgments use the System-One sidecar **xor 1.2** (owner change 2026-10-17: Qwen3.6-35B-A3B with its vision projector, a llama.cpp `llama-server` on loopback, CPU only). Run `python scripts/runtime/qa_vision.py <png...> --json out.json` with the toolkit's Python; `Invoke-QaLaunch.ps1` already does this after closing the game and writes `vision.json` (the `modops.system-one-answers.v1` document) and `vision.json.meta.json` (server, image tokens and seconds per frame).
     - Availability: `python tools/system_one_client.py status --require-folder` exits 0 only when a System-One folder with a `models` folder is configured (`MODOPS_SYSTEM_ONE_DIR` / `system_one_dir`; runtime QA never runs unbound), the server is ready, reads images and serves a model from that folder's `models`; it never hashes. Otherwise `vision` stays `UNAVAILABLE` and a pilot scenario fails its verdict. Plain `status` (no folder needed) is for agents. `MODOPS_SYSTEM_ONE_URL` / `system_one_url` change the loopback endpoint (default `http://127.0.0.1:30001`). Nothing falls back to another model or a guess.
     - Agents may also ask it for advice on a screenshot or a log excerpt: `python tools/system_one_client.py ask --image F --question Q --options a,b` or `--text-file F` prints one JSON object with `"advisory": true`. It is advice whose claims are checked like Gemini's, never a PASS.
     - It answers four yes/no questions per frame: health bar, compass, menu list and white textures. Each answer is the mean of a forward and a reversed-option request.
     - An answer below 0.75 confidence, or one on which the two requests disagree, is `UNSURE`, and `UNSURE` fails closed; a reply that is not an option code, or a server that did not read the image, is an error, not an answer.
     - The model is English-only and weak at open "what screen is this" questions. Keep its questions concrete.
     - It never authorizes save or DLL changes, pushes or acceptance. It runs on the CPU, so the game keeps the GPU.
   - `Get-QaImageDifference` returns about 1 for an idle scene and over 40 after walking a few metres.
   - SKSE and plugin logs are in `Documents/My Games/Skyrim Special Edition/SKSE`. `skse64.log` lists `loaded correctly` per plugin. Crashes write `crash-*.log` there (CrashLogger).
   - `python tools/modops.py crash-triage <crash-*.log> --profile <QA> [--install-report install-report.json]` names the first non-system module of the probable call stack and the mod that provides it. It never disables anything; for a mod changed in this cycle it proposes a `rules.keep_disabled` entry as a human action.
8. **Close.** `Stop-QaGame` closes the recorded game window, waits for MO2 to exit, and returns any process still running (it should return nothing).
9. **Postflight.**
   - Run `Move-QaStraySaveFiles -Since <run start> -Destination <evidence> -QaSaves <QA profile>/saves`. po3 Dialogue History and ConversationHistory write a JSON per QA save into the global `Saves` folder, ignoring MO2 local saves. Only files named after a save the run wrote are moved; any other new file is left in place and reported (NEEDS_HUMAN), because the owner may be playing. `Invoke-QaLaunch` does this itself.
   - Re-run `Test-QaFormalSaves`.
   - Diff the QA and formal profiles against the snapshot. MO2 rewrites `plugins.txt` (header and line endings) on every launch; that's expected.
   - Anything touching the formal profile or formal saves is a stop-and-restore event.

## Performance

- Opt-in automatic capture uses the pinned Intel PresentMon 2.6.0 (SHA256 `b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af`), whose path comes from `-PresentMon`, else `MODOPS_PRESENTMON`, else the `presentmon` key of `config/local-settings.json`; with none of them the script stops. Example: `Invoke-QaLaunch.ps1 -ProfileName '<QA profile>' -OutDir '<run folder>' -Pilot t6-stability.json -AutoFrames -Scene exterior`. `-Scene` is an operator/scenario label, not automatic proof of interior/exterior classification. `-FrameSeconds` defaults to 180; the pilot begins capture only after its `frames_ready` action is selected from a usable frame with the scenario confidence threshold and succeeds.
- The pilot owns and joins its collector process. The collector uses the observed PID, HWND and exact creation FILETIME, a unique session, a timed PresentMon run and the bounded native runner; it never uses process-name/global-session controls or elevated restart. A PASS requires the runner's verified cleanup plus a receipt bound to the CSV hash, pinned tool, ready marker and target lifetime. `qa-verdict` validates actual Skyrim/PID/single-swap-chain rows and adequate post-warmup coverage. If `-AutoFrames` was requested but no valid capture is produced, verdict is non-PASS; manually supplied `--frames` remains optional and its missing-file warning remains non-blocking.
- `python tools/modops.py qa-verdict --launch result.json --frames frames.csv --scene interior|exterior` preserves optional manual-file behavior, drops the first 30 s and reports average FPS, 1 % low, p99 and frames over 50 ms. An evaluated regression against `rules.performance` (`min_ratio` 0.9) remains the existing non-blocking `PERF_REGRESSION` warning; missing/invalid explicitly requested automatic telemetry is a separate error.
- Frame cap: the owner's monitor runs at 240 Hz. `322URX - Display and HDR Settings` ships `SSEDisplayTweaks_Custom.ini` (MaximumRefreshRate=240, FramerateLimit=237, VSync, borderless), and that file overrides the base `SSEDisplayTweaks.ini`. The base file is aligned to the same values.
  - Don't lower the cap.
  - The Display Tweaks HAVOK fix adjusts `fMaxTime` dynamically (log: Max FPS = 240), so `skyrim.ini` needs no `[HAVOK]` override.
  - Check the effective values in `Documents/My Games/Skyrim Special Edition/SKSE/SSEDisplayTweaks.log`, or in one step: `python tools/modops.py ini-effective --profile <QA> --file SKSE/Plugins/SSEDisplayTweaks.ini --overlay SKSE/Plugins/SSEDisplayTweaks_Custom.ini --key Render:FramerateLimit --log <SSEDisplayTweaks.log> --log-pattern "Framerate limit \(game\): (\d+)"`.

## Known pitfalls

- **Screenshots:** a DPI-unaware process captures only the top-left 2560×1440 of the 150 %-scaled 4K screen, so menus look missing. `SkyrimQa.ps1` calls `SetProcessDPIAware` for this reason.
- **Scripts under MO2's usvfs:**
  - PowerShell 7 exits silently.
  - Windows PowerShell 5.1 can't autoload modules, so `Get-FileHash` is missing there. `Probe-Mo2Vfs.ps1` therefore uses .NET SHA256.
- **VRAM:** a local LLM server can hold 28–31 GB of the 32 GB. This is TabbyAPI or another `python start.py`, and it is not part of this project. Check the `\GPU Process Memory(*)\Dedicated Usage` counter before judging performance, and leave the owner's services running.
- **Error dialogs:** a CommonLib failure opens a modal dialog titled with the DLL's name. `Get-QaDialogs` reads it and `Close-QaDialogs` dismisses it.
- **MO2 nxm registration box (QS0a).** MO2 2.5.2 runs `<root>/nxmhandler.exe reg …` at every start. Without that file, it shows a modal Qt box titled `Failed` ("Failed to start the helper application") before the main window, and the start stalls. MO2's log records it as `failed to invoke 'open …/nxmhandler.exe reg …'`.
  - **Dedicated instance:** only the reviewed rule NXM-1 (`PLAN-S5a-NXM-1.md`) may close it. NXM-1 sends one `WM_CLOSE` after an exact match on the title, the process, `nxmhandler.exe` being absent and the log line.
  - **Run mode unproven:** the NXM-1 path inside an automated observed launch has not been exercised at runtime. QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`); only the first start of the dedicated copy (QS0a attempt 2) has closed one. Report it as unproven until a launch exercises it.
  - **Everything else:** every other window still fails closed.
  - Qt boxes have no Win32 child controls: their text cannot be read with `GetWindowText`.
- **Credentials:** never automate Nexus login or CAPTCHA pages.
- **Tutorial boxes and Esc:** the QA character is level 1, so first-time tutorial boxes ("耐力低下", "生命低下", the journal tutorial; all say "Tab 離開") hide the HUD mid-scenario. Scenarios answer a HUD that is gone for several ticks in a row with Tab (`"no": {"keys": ["Tab"], "after": N, "min_p": 0.6}` in `qa_pilot.py`): the streak breaks on any frame below 0.6, and 0.6 rather than the scenario's 0.75 because the boxes show up on dark night frames too. A Tab on a wrong guess opens the tween menu, and the next streak closes it again. Never send Esc while in the world: item text on the right side once looked like a menu list to the model, and Esc opened the system menu. While the model is unsure about the HUD, turning the camera a little gives it a new view and walks the character off walls.
- **Start On Save (po3):** it auto-loads the last save while the main menu is still opening. With the current modlist this crashed in AI package code (`claude-updates-02/launch1`), so keep it disabled; the same save loads fine through Continue.

## Old patterns

Historical measurements and state, kept as evidence and context. They are not a guarantee, an optimization claim or whole-modlist acceptance; new numbers describe only the recorded QA workload and scene-label provenance. Check `.pi/HANDOFF.md` before relying on any of it.

**Frame-time measurements**
- 2026-09-27, interior (Sleeping Giant Inn at noon via `reset-sleeping-giant-noon.json`, 120 s of frames after the 30 s skip): 240.0 FPS average, 1 % low 194.0, p99 4.65 ms, max 9.11 ms, no frames over 50 ms. Evidence: `private-evidence/project-final/evidence/t6-interior-mcm-20260927/`.
- 2026-09-26 after the 16-mod update, Winged Hussar 1.3 and the EngineFixes #98 setting (Riverwood noon, 150 s): 235.0 FPS average, 1 % low 127.3, p99 5.99 ms, no frames over 50 ms. No regression against the exterior baseline. Evidence: `private-evidence/project-final/evidence/t6-perf-20260926/`.
- Baseline (2026-09-25, 4K 240 Hz borderless, RTX 5090 with VRAM free):
  - Interior: 240 FPS average, 1 % low about 172, p99 4.8 ms, CPU-bound (CPU 4.0 ms against GPU 2.8 ms).
  - Exterior (Riverwood, reached with `qa_keys.py console "type:coc riverwood" Enter` on a QA save): 234 FPS average, 1 % low 122, p99 6.4 ms, no frames over 50 ms, 11 GB VRAM.

**Status (2026-09-27)**

- T1–T6 PASS on the current stack: T4 in the reenable cycle (`private-evidence/auto/20260926T134700Z-reenable-17/runtime-2`), T6 exterior on 2026-09-26 and interior on 2026-09-27, T5 with the SkyUI MCM text 預設值：開啟 seen in game on 2026-09-27.
- OAR 3.2.1 (`Open Animation Replacer 3.2.1`), Community Shaders 1.9.1 and Engine Fixes 7.0.21 load on 1.7.104 and the white textures are fixed (2026-09-25, `claude-oar-canary-01`, `claude-cs191-01`).
