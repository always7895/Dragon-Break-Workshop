# Build a fresh trial from the launcher

The **建立新配單 / New modlist** page connects hardware, planner, acquirer, new-trial installer and audit commands, with opt-in isolated input preparation, receipt-bound localization and semantic artifact production. **The New modlist pipeline extensions described below (not the separate Automatic install page) are source-only and unverified: no tests, builds or runtime qualification have been performed for them.** It does not send a new-list plan through the legacy update cycle. The old **Automatic update** still maintains the configured existing QA profile.

## Automatic install (trial)

Built and checked by synthetic non-UI tests and static pins only. The page has not been exercised in a running launcher or against a real MO2 instance in this slice; there is no runtime QA or owner acceptance. The committed policy has enabled the paths since 2026-10-18 (owner delegation, QS4); exercising the page still requires the installation user to grant the matching consent, and the first real observed launch (QS5) has not run.

The separate **自動安裝（試用） / Automatic install (trial)** page starts a downloads-only `autopilot` series of at most five runs (one user Start and four automatic dispatches), or, with the **Observed launch** checkbox, one single observed run in the dedicated MO2 instance (see *Observed launch* below), not the reviewed-catalogue chain below or Home's automatic update.
- It is honoured only when the user has granted the consent for `autopilot`, `automated_review` and `network_capture`; the committed policy enables all three (2026-10-18), and `localization_admission` stays off.
- On open and before Start it checks all three paths: `CODE_PATH_DISABLED` means policy enablement is missing, `CONSENT_*` points to **Automation consent** (autopilot consent also covers automated review), and `BUNDLE_*` means this launcher build is not bound and cannot enable the path.
- No policy or consent is written by this page.

The target is **Settings' MO2 root** (with **Observed launch** ticked, the dedicated MO2 instance instead), shown read-only and captured once per click.
- A run adds a new disposable `<MO2>/profiles/<label> -nm-<id>`, its new mod folders `<MO2>/mods/<name> -nm-<id>` and installer records under `<MO2>/modops/new-installs/`.
- They are not promoted or synced.
- Autopilot leaves existing profiles, mods and saves unchanged; MO2 itself lists the new folders unticked in every profile and may write them into a profile's mod list when next opened.
- Do not use MO2 or Skyrim during a run.
- The downloads picker is read-only to the pipeline, using only archives directly in that folder.
- An archive in that folder that Nexus does not identify (from GitHub or any other mod site) is used when the policy lists the `owner_supplied` route (the committed policy does): it is identified by its SHA256 alone, the MO2 `.meta` file next to it only names its source (never followed, no request), and its dependencies are checked by the plugin masters only (`DEPENDENCIES_MASTERS_ONLY`). The run report names `ROUTE_OWNER_SUPPLIED`, `SOURCE_UNVERIFIED` and `DEPENDENCIES_MASTERS_ONLY`; see [Owner-supplied archives](AUTOPILOT.md#owner-supplied-archives). The page needs no setting for it.
- `<MO2>/downloads` is the default only when the INI has neither `download_directory` nor `base_directory` and the folder exists; no path-setting values are interpreted by the launcher.
- Otherwise select the folder yourself.

Start generates a non-editable `Auto-<UTC yyyyMMdd-HHmmss>-<4 hex>` label and `run-<UTC yyyyMMddTHHmmssfffZ>-<8 hex>` id.
- The run directory and sibling `<id>.summary.json` must both be absent, below the LocalAppData known folder's `SkyrimModOps/autopilot/`, not the checkout or RoamingAppData baseline folder.
- It uses game version **1.7.104**, no localization and no runtime QA (an observed run adds one launch for code signals only, which is not runtime QA).

Each user Start opens a fresh budget.
- The first member passes all four `--series-spent-*` flags as zero; each automatic member passes cumulative finalized network requests/bytes, Nexus requests and disk reservations.
- Python subtracts these from the policy caps it actually loads. Requests persist before transport; only finalized bytes are carried forward.
- `series_spent` is fixed in that member's run.json v2 and private report; no series list is saved in launcher.json.
- Each retry keeps the initial target/downloads and uses a fresh run directory and trial label.
- Refused dispatches count against five; a failed dispatch ends the series.

Only an observed exit 4 with DEFER / `NO_OBSERVATION_OWNER_ACTIVE` or `TOOLS_RUNNING`, a valid `modops.autopilot-summary.v3`, FINAL (with counters) or REFUSED/reusable (with null counters), formal saves PASS/NOT_CONFIGURED and no alarm can retry.
- First-read activity with no summary and preflight-stage UNVERIFIED protection end the series.
- STOPPED, LOOKUP_FAILED, STAGE_DEFER, locks, caps, missing/invalid summaries, restored/orphan sessions, save failures and unknown results never retry.
- It waits for two quiet minutes of guarded-process observations at 30-second checks; failed observation or six hours since the member ended stops the series.
- The clock is monotonic.
- The page shows run k of 5, owner/tools wait and next-check time.
- Every command through the shared launcher gate (update cycle, Tools/custom commands, autopilot status, the Models page's Gemini check) is blocked during a wait; the Claude sign-in check and the model listing and test requests on the Models page are not.

**Cancel series** disposes the wait and prevents another automatic run, without a stop file or a kill.
- A running member continues to its own end; Stop requests its cooperative stop and also ends the series, even when the stop-file write fails.
- Stop during a wait acts as Cancel.
- Clear, recovery, any stop-token rotation and window closure end the series.
- Pending or unreadable stop entries end it at the retry decision or just before dispatch; they are never automatically cleared.

Owner **decision (g)** (owner decision, 2026-10-18) accepts this reading of the persisted budget as implemented: `series_spent` plus the finalized member counters persists in each member; the in-memory series cannot survive the window (closing it ends the series), and a user Start opens a fresh budget and is not a retry.
- Durable cross-start budgeting is a separate slice.
- Managed 7-Zip (`MODOPS_7Z_ROOT`, otherwise LocalAppData `SkyrimModOps/tools/7zip`) must already exist; if missing, the page points to `ensure-tools` in **Tools > custom command**, which downloads pinned 7-Zip outside autopilot's network budget.
- It never runs that command for you.
- Progress is elapsed time and **Details**, never live journal reads.

**Stop is a request, not termination.**
- During autopilot, every Stop button in the launcher creates the empty plain LocalAppData `SkyrimModOps/autopilot.stop` file if absent, only verifies an existing plain file (never truncates it), never kills the job, and reports write/check failures with Retry.
- It is checked after the current stage, potentially taking the stage time limit; another terminal may result.
- The request remains until explicitly cleared, even if the run finished first.
- Any entry or unreadable stop path blocks Start.
- **Clear stop request** is visible for pending entries but refuses while running, and deletes only a plain file, never a directory/link.
- Its confirmation warns that clearing also lets autopilots started outside this window continue past their next check.

Closing an owned run warns with **No default**; No cancels the close without teardown.
- Yes writes Stop first, then ends the job.
- An in-stage interruption is final `HARD_STOP_INTERRUPTED`, never resumed, and may leave partial `-nm-` folders and `<target>/modops/new-installs/.install-new-modlist.lock`, causing later `AUTOPILOT_TARGET_LOCKED` deferrals.
- **This page never touches that lock or offers a clear-lock button.**
- Only delete it by hand after confirming no autopilot, installer or other launcher window is running on the target.
- Windows shutdown requests Stop without prompting or blocking close.

During an observed launch the confirmation text (`ap.close`) tells three cases apart (ASTRA-13).
- (1) A confirmed close kills MO2 and Skyrim and leaves the dedicated MO2 instance blocked until you press **Restore**, but only when this launcher window owns the launch; closing a restored or unknown-ownership session neither kills nor adopts the runtime, so it may continue, and Restore refuses (`RECOVERY_GUARD_HELD`) while it runs.
- (2) If only the launcher process is killed, the launch may continue in the background and Restore refuses until it has ended.
- (3) A Windows shutdown, a PC crash or a killed Python process leaves an interrupted run whose `launch-restore-pending.json` needs Restore.
- After a crash of the launched game, a regression, a protection failure, malformed evidence or an unknown outcome nothing is restored or deleted, and the instance stays blocked until the owner runs Restore (ASTRA-5).

The lifetime `Local\SkyrimModOps.Launcher` mutex prevents a second launcher window in this Windows session.
- A launcher crash can leave the run in the background; the next window checks its saved run id/PID/creation time, blocks other starts and stop clearing, and polls that process every five seconds.
- It can request Stop but never kills the orphan.
- An unresolved identity/reservation instead says an earlier automatic install may still be running or was interrupted; it does not claim polling.
- Manually check that no autopilot is running, then click **I have checked: no autopilot is running** and confirm.
- This clears only the launcher's record (`autopilot_run` in RoamingAppData `SkyrimModOps/launcher.json`), never the stop file, target files or install lock.
- A matching live process still blocks recovery.
- This is not exclusion against arbitrary CLI tools.
- Clearing the record never clears a pending `launch-restore-pending.json` in the dedicated instance: the page then shows the pending-launch guidance (do not clear the lock; run Restore first).

For a restored orphan, a summary with a valid terminal exit can be accepted even if its process exit differs: a lost stdout reader can change that exit.
- Every other parser check and the saved pre-start absence binding still applies.
- The page says "the launcher was closed during this run; the result comes from its summary".
- Without a valid summary it says "the run ended while the launcher was closed; no machine-readable result; see REPORT.md".

After exit the page accepts only its own new, plain, bounded summary whose exit matches the process, except for that restored-orphan case: v3, or v2 for a session without series spend (a restored run, whose launcher record does not carry series spend, or an older launcher's run), which it shows with its success text and alarms; series decisions use v3 only.
- A session that asked for an observed launch accepts `modops.autopilot-summary.v4` only (the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states `NOT_RUN`, `DEFERRED`, `CODE_SIGNALS_ONLY`, `STOPPED`, `RESTORE_PENDING` and `RESTORE_FAILED`, while v2 and v3 always say `NOT_RUN`); a v2 or v3 file is not read for it.
- It shows the report, cap details, honesty sentence and the summary's formal-save status/source, not a guess from launcher settings.
- `PASS` means hashes unchanged; `NOT_CONFIGURED` means **not checked**, and `UNVERIFIED` is not protection.
- A bundle with no baseline warns before Start.
- Changed saves, safety codes and rollback failures raise a modal error and stop repeats.
- No update-cycle timer restarts autopilot; only the capped series above starts automatic runs.
- Missing summaries are normal for early refusals: inspect **Details** and `REPORT.md` if present.

Even exit 0 is only **an automated-policy trial install, installed and statically audited — not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed; nothing promoted or synced**.
- A run that asked for an observed launch never exits 0: a summary with exit 0 is refused (`OBSERVED_EXIT_ZERO`) and shown as an unreadable result, never as a success or a quiet one.
- Incomplete audit is not PASS.
- Existing/interrupted summaries label their terminal as an earlier run's, not a new installation.
- Outside the closed retry table above, DEFER/STOPPED means **start a new run yourself**; `run_reusable` alone is never permission to retry.
- Legacy unflagged CLI runs retain summary v2.
- The page shows a v2 summary only for a session without series spend (a restored run, whose launcher record does not carry series spend, or an older launcher's run); no series decision ever uses v2 or treats its absent counters as zero.

### Observed launch (single run; source only, enabled in the policy)

Scope: manual and legacy paths unchanged; automated mode in the marked dedicated instance only: exemption rule v1 (SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6) and (e)-only NEEDS_HUMAN, that is, a NEEDS_HUMAN audit goes on to the launch only when every human finding is one of the seven (e) incomplete-analysis classes.
- Enabled in the committed policy on 2026-10-18 (owner delegation, QS4): the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds rule v1. It runs only after the user grants the matching consent, needs `autopilot_mo2_root` and a marked dedicated MO2 instance, and has not run for real (QS5).
- Marking the dedicated instance, writing the consent, enabling or disabling a policy code path and starting Restore belong to the owner; an agent does none of them on a real instance.
- The launcher parts below (the checkbox, the Settings controls, summary v4, the alarm, the close text and Restore) were built and checked by synthetic non-UI tests and static pins only and have not been exercised in a running launcher or against a real MO2.

**Settings.**
- The dedicated MO2 instance row (`autopilot_mo2_root`; never your own MO2 instance) accepts only a full folder path that starts with a drive letter (the launcher refuses a relative, drive-relative, root-relative, quoted or malformed path, a UNC path and any path that does not start with a drive letter and a separator; it makes no claim about a mapped network drive letter, and the CLI's `dedicated-instance check` rows U1, P3-P6 and P8-P17 judge the folder itself, including that it is not a link, a reparse point or a non-folder) and that is not your own MO2 instance, does not contain it and does not lie inside it.
- Changing or clearing it is refused while a command or an autopilot run is active (`ap.dedicated.root.busy`) and while the old instance holds a pending launch-restore marker (`ap.dedicated.root.pending`).
- **Mark as dedicated instance** is owner only: the launcher first reads the dedicated-instance check (`dedicated-instance check --for-mark`), asks Yes/No with **No as the default** (the question says: never play in this instance; saves of disposable trial profiles there are exempt from formal-save baseline coverage under rule v1; it becomes the only automatic launch target), writes `modops/dedicated-instance.json` only after Yes, and verifies it with a plain `dedicated-instance check` (without `--for-mark`); a marker that fails that check is removed.
- Nothing else in the launcher writes that marker.

**The checkbox.**
- **Observed launch (code signals only)** (`ap.observed`) is enabled only when no guard fails, in this order: nothing else is running (`BUSY`), the policy status is readable (`STATUS`), the policy path and the consent are in effect (`NOT_HONOURED`), a dedicated instance is set (`DEDICATED_UNSET`) and passes its check (`DEDICATED_INVALID`), and a formal-save baseline exists (`BASELINE`); a failing guard is shown as `ap.observed.off.<code>`.
- Start checks every guard and the saved dedicated root again before it dispatches, and the checkbox is frozen while a start is in progress.
- One Start (`autopilot ... --observed-launch`) is one trial install and static audit, then one observed launch of Skyrim through the dedicated instance for code signals only.
- It is a single run: never a series (no series budget), never retried, and its target is the dedicated instance, not Settings' MO2 root.
- Keep the PC unlocked with Steam running. After the trial is installed and audited the game starts right away: the run does not wait for the PC to be idle (owner decision 2026-10-18). A locked session, a missing Steam or a running game or MO2 still defer the run (`runtime` `DEFERRED`): found before the run writes anything for the launch, they end it with no restore marker and nothing to restore; found by the producer just before the game starts, after the restore marker is written, they also end it DEFER, and the run then restores the dedicated instance from its snapshot; keyboard or mouse input during the roughly two minutes the game runs ends an otherwise clean run DEFER (`RUNTIME_OWNER_INTERFERED`). The report says why a run was deferred; the result has no PASS meaning.

**Result, summary v4 and the alarm.**
- The page shows `Runtime: <state> (<reason>)` from the v4 summary.
- `TRIAL_CODE_SIGNALS_ONLY` (exit 3) is reached only when the game process stayed up for the observation window with no exit, crash log, crash dump or dialog; the main menu is not verified and no screenshots are taken.
- `TRIAL_CODE_SIGNALS_ONLY` reads "Observed launch ended on code signals only": the trial profile was launched and the instance restored, with no visual verdict, not PASS, not full QA, not FINAL_ACCEPT.
- A DEFER is worded from the recorded launch evidence: "installed and audited but not launched" only when non-start is proven, "launched; observation was deferred because owner interference was recorded" for owner interference, and "whether Skyrim was launched is unknown" otherwise; a DEFER before the runtime stages (`runtime` `NOT_RUN`) keeps the ordinary DEFER text.
- The runtime alarm codes (`RUNTIME_CRASH`, `RUNTIME_RESTORE_DEFERRED`, `RUNTIME_RESTORE_BLOCKED`, `RUNTIME_CLEANUP_UNPROVEN`, `RUNTIME_OUTSIDE_WRITE`, `RUNTIME_INSTANCE_UNPROVEN`, `RUNTIME_STEAM_IN_JOB`) and the states `RESTORE_PENDING` and `RESTORE_FAILED` raise the alarm; a result that may keep the pending marker (those two states, `RUNTIME_CLEANUP_UNPROVEN`, the `RUNTIME_RESTORE_*` codes and `AUTOPILOT_LAUNCH_RESTORE_PENDING`) points to Restore.
- An observed run whose summary is missing, unreadable or refused is never a quiet result.

**Restore (owner only).**
- A readable `launch-restore-pending.json` in the dedicated instance and an idle launcher show the button **Restore the dedicated MO2 instance after an interrupted launch**; the guidance beside it shows whenever any such entry exists (an unreadable one says Restore is not offered and the instance must be inspected by hand).
- The confirmation names the run id and the record folder and defaults to No; it says that the rollback restores the instance's own MO2 files from that run's snapshot, removes the pending marker last, refuses while a launch is still running and never touches the formal saves.
- The button runs `autopilot --recover-launch <dead run dir> --out <new folder>` (the launcher creates no folder; the toolkit creates the record folder, in a packaged launcher in a `SkyrimModOps-LaunchRecovery` folder beside, not inside, `SkyrimModOps` under the LocalApplicationData folder, in a checkout under `private-evidence/launch-recovery`).
- The result is one of: RECOVERED (exit 0: restored; the interrupted run stays final, recovery never clears the install lock and a new run needs a new run directory and a new trial label); HARD_STOP (exit 1: stopped, read the reasons); DEFER (exit 4: close MO2, Skyrim and the tools and press Restore again), and its `RECOVERY_GUARD_HELD` form, the live-holder refusal, when a launch process still holds the recovery guard (a run from an earlier launcher window or another process; nothing was changed); ROLLBACK_FAILED (exit 5: the instance may be partly restored and stays blocked); exit 2 (the command line or the dedicated-instance setting was refused); or a result that cannot be read.
- A formal-save fact (the result code `FORMAL_SAVE_CHANGED` or `FORMAL_SAVE_PROTECTION_FAILED`), a failed rollback and an unreadable result block new runs in that launcher window and raise the alarm: the page keeps the block text until the launcher is restarted, even after a later restore reports RECOVERED, and the owner checks the formal saves and the instance first.

The remaining sections describe the separate **New modlist** page.

## Inputs

1. Configure the MO2 and game Data paths in Settings.
2. Select a [reviewed candidate catalogue and request](NEW-MODLIST-PLANNER.md). Candidate intake produces an **unreviewed** catalogue; this page does not turn it into an approved recommendation or invent quality scores, rights, measured resources or compatibility evidence.
3. Optionally select a local download folder. Archive bytes are verified by the existing acquirer; filenames alone do not establish identity.
4. Optionally choose **After audit PASS, prepare isolated generation inputs**. This invokes the guarded lexical materializer, not a generator. Supplying the optional native-stage immutable formal baseline also enables private tool/context preparation and real review-binding description. That flow stops for a real review, then performs read-only admission and stops again for a separate **one-invocation** action; `pipeline_not_autorun` remains true. The action expires after five minutes, is not inherited on restart and cannot replay an already attempted invocation. See [native generation](GENERATION-EXECUTION.md).
5. Optionally select explicit [semantic patch rules](SEMANTIC-OVERRIDE-PATCHES.md) for automatic isolated artifact production after the audit (and materialization, if selected). Rules must bind actual source plugin digests and are frozen by hash for the run. The pipeline also requests a private ZIP/unreviewed catalogue for later reviewed acquisition into a separate trial. This does not install or activate a patch.
6. Optionally select a localization rules file to enable the [receipt-bound localization chain](TRIAL-LOCALIZATION.md).
   - It uses the existing configured translation provider, with all account/credit/endpoint safeguards intact, and produces an unaccepted private overlay rather than changing the trial.
   - Two further controls, off by default, add receipt-known **plugin string tables** (loose, or in `<plugin>.bsa` / `<plugin> - Textures.bsa`): the *Also process plugin string tables* box and the source-encoding rule list (`utf-8` = every string strict UTF-8; `windows-1252` = strict UTF-8 first, Windows-1252 only for a string that is not valid UTF-8; no default, no locale detection, required when the box is checked; a table with an undecodable string is not used and rebuilt tables are entirely UTF-8).
   - Both are frozen with the rules before any stage starts, saved in `run.json` (older states have neither and stay loose-only), passed as fixed quoted `--binary-strings --string-source-encoding <value>` to the export and build stages and to the standalone export/build buttons, and rechecked on resume; the stages then expect the v2 queue/artifact schemas, the exact frozen options in the manifest, and only `Strings/<plugin>_english.<kind>` members for the string tables.
   - Receipt-shipped archives with the exact names of an implicit base master are scanned only to detect extra copies (never selected, the game's own archives are not read).
   - A third control, also off by default, **Instead process allowlisted inline text of non-localized plugins**, shares that encoding list and is a **separate run** from the string-table box (checking one clears the other; the page, `ConfigureLocalization` and the CLI refuse both): it passes fixed quoted `--inline-plugin-text --string-source-encoding <value>` to the export and build stages and the standalone buttons, is saved as `localization_inline` in `run.json` (older states have no such key and keep their behavior), and expects the v3 queue/artifact schemas, the exact frozen `options` (`inline_plugin_text`, `string_source_encoding`, optional `packed_interface` as described below and, only with a plugin selection, `inline_plugins`), `inline_sources`/`inline_gaps` and, in the artifact, only plain plugin file names in `inline_files`.
   - Translated plugins are same-name private overlays; the retained message says they need their own inline-plugin review and exact-byte intent and that UTF-8 rendering is unverified.
   - An optional multi-line field beside that box, **Inline text: only these plugins**, selects a subset (one plugin file name per line, ASCII only, at most 128 distinct names, blank = every eligible plugin as before; empty lines and line-edge whitespace are ignored, every other invalid entry is refused, and text with the inline box unchecked is refused).
   - A positive selection is frozen with the rules before any stage starts, in canonical lowercase sorted form, and the run is then saved as `modops.launcher-new-modlist.v2` (`localization_inline_plugins`, `localization_inline_plugins_frozen`, `localization_inline_plugins_sha256`) so an older launcher, which accepts only v1, refuses it rather than resuming with every plugin; a run without a selection stays v1 with none of those keys.
   - This launcher rejects a v1 state carrying any selector field, and a v2 state with a missing, altered, non-canonical, empty or digest-mismatched selection or without the inline option; nothing is migrated or repaired at load, resume uses the saved list and never the current field, and the digests are consistency checks, not authentication of the local file.
   - The export and build commands receive `--inline-plugin=<name>` for each name, the standalone buttons use the field's current text, and the queue and artifact `options` must carry exactly the frozen list (a missing, added or different list is refused).
   - Unselected plugins are untranslated gaps, the 10,000-row cap is unchanged and a subset is neither full-list coverage nor acceptance; the unchanged reviewed admission path accepts the optional `inline_plugins` option key and re-derives the selection through the collector, with every rights, review and intent requirement kept (see [trial localization](TRIAL-LOCALIZATION.md#optional-plugin-selection---inline-plugin)).
   - Scope, bounds, gaps and what is not covered: [trial localization](TRIAL-LOCALIZATION.md).
   - Source-only and untested.
7. With the native stage enabled, optionally enter a **new short native workspace**.
   - Its parent must exist but the target must not; after browsing to the parent, append a new folder name manually.
   - Blank creates a separate workspace under the toolkit data directory's `g` subfolder.
   - The launcher freezes this path for all three new-trial entry points; resume uses the saved path, not the current field.
   - Excessively long full paths are rejected before preparation.
   - Native paths must use ordinary local volume drives without reparse ancestry; SUBST, mapped/UNC and device namespaces are refused.
   - Protected marker ancestry is checked before directory creation, and overlap with the saved inputs/admission source is compared using resolved physical paths.
   - It never moves or deletes earlier workspaces to make room.
   - This UI is source-only and unverified.
8. Optionally tick **Optional (default off): also use the plain loose files of the three scope folders ... in the game's own Data folder as the lowest-ranked provider** (the *game-Data loose provider*; it needs the input preparation of item 4, directly or implied by a native baseline, and is never switched on for you).
   - It is an ephemeral, default-off box, not a saved setting.
   - For a new run it is frozen once before any stage starts as the strict boolean `game_data_provider` in `run.json`.
   - With both v6 packed options off (materializer packed inputs in item 9 and packed Interface translation below), and without localization packed precedence, the run is then saved as `modops.launcher-new-modlist.v3` (which also carries any inline-plugin selection, whose own keys are unchanged; packed precedence with this provider uses v5 below), so an older launcher, which accepts only v1/v2, refuses it instead of resuming without the option.
   - A state without the key (every older run) means off.
   - The materialize step and every native step then pass the fixed `--game-data-provider` (the frozen value, never the current box); without materializer packed inputs the materializer receipt must be exactly `modops.trial-winning-inputs.v2` with the physical-loose-only, `UNKNOWN_RIGHTS`, non-authorizing block (a v1 receipt for a v2 run, a v2 receipt for a v1 run, a missing or altered block, a dropped gap or a misstated external row count stops the run), the recorded receipt version is rechecked on every resume, and a native context must carry the same source mode; a stale, mixed or corrupt choice is refused, never read as the other mode and never upgraded.
   - The page text and the retained message say it is the physical loose-file view only (packed contents, engine archive/INI priority and the virtual file system were **not** read and vanilla provenance is not established), that the rights of those files are always unknown, that any nonempty external row holds native execution (the review-description stage then stops with the refusal; no review, checkbox or approval changes it) and that the rest of the functionality is unfinished.
   - Read-only saved-run feedback inspection supports v1–v6 (v6 rules are in the packed-input section below); for v1–v5: v3/v5 require `game_data_provider` exactly true, while v1/v2/v4 require it absent or exactly false; v4/v5 require `localization_packed_precedence` and `localization_binary` both exactly true (string tables), while v1/v2/v3 require `localization_packed_precedence` absent, never stored false.
   - Unchanged receipt/target/false-authority checks still apply, without granting native execution, external-file rights or engine-verified packed precedence.
   - The manual native card has its own default-off box that appends the same flag for an existing v2 root; the backend refuses a root of the other mode.
   - Source-only, unbuilt and untested; see [the materializer page](TRIAL-WINNING-INPUTS.md#optional-game-data-loose-provider---game-data-provider-receipt-v2-source-only-unqualified).
9. Optionally tick **Optional (default off): materialize in-scope members of trial-mod BSA archives resolved by the archive precedence model (runtime-unqualified)** beside the game-Data provider. This is independent of localization packed precedence and packed Interface translation. It is always enabled, but all three start entry points refuse it before creating a run unless input preparation is selected or implied by a native baseline. It freezes `materializer_packed_inputs: true` in schema v6 before any stage; off leaves the key absent. See the packed-input section below. **Source-only, unbuilt and untested.**
10. Give the new trial a label and choose **Plan and create new trial**. Optionally tick the default-off **observe-once** consent beside that button; when that box is ticked naming its formal-save baseline JSON is **required** (the initially blank field is a UI default, not permission to leave it blank with consent: a ticked box with a blank or invalid baseline is refused at the click, and the field is used only when the box is ticked). The tick belongs to this single click and this invocation only, is never saved, inherited or re-ticked automatically, and is refused at any other entry point (details: *Initial observe-once consent* under the trial-feedback entry).

The launcher creates a fresh run under its own evidence folder, `new-modlists/<id>/`. It records fixed source file paths and hashes, target MO2/game paths, trial label, hardware and successful intermediate artifact hashes. Every attempt receives new report/artifact paths; earlier reports are retained. `run.json` is the current resumable state; it is updated in place. Earlier per-attempt reports and artifacts are retained, not overwritten.

### Optional materializer packed inputs (runtime-unqualified)

**Source-only, unbuilt and untested.** The default-off **materializer packed inputs** box / **以封存優先模型解析並實體化試驗模組 BSA 封存檔內的範圍內成員（未經實機驗證）** is always enabled, like the game-Data provider box. Clearing input preparation does not clear either source option: the click-time pre-check rejects a selected source option unless preparation is checked or a native baseline is supplied. This happens before `Create`, `CreateArtifactTrial` or `CreateLifecycle`. All three starts call `ConfigureMaterializerPackedInputs` immediately after `ConfigureGameDataProvider`, after native configuration has enabled preparation when applicable.

The choice is frozen before the first stage (hardware phase, no active step, attempt zero), never inferred or read from the current UI on resume.
- Only strict boolean `materializer_packed_inputs: true` is stored; off removes the key.
- A present false or non-boolean refuses.
- Enabling it requires input preparation and a previously frozen `game_data_provider` choice; disabling it does not require that key.
- Schema `modops.launcher-new-modlist.v6` is the umbrella used if and only if `materializer_packed_inputs` or `localization_packed_interface` is exactly true.
- Each key, if present, must be exactly true; the interface key also requires `localization_rules` to be a nonempty string (a configured localization run), not a plugin mode or input preparation.
- Both keys must be absent in v1–v5.
- V6 requires `game_data_provider` present as a strict boolean, true or false; a missing key refuses with "lacks its frozen game-Data provider choice".
- Any inline selection retains its own complete marker/list/digest checks; optional `localization_packed_precedence` must be absent or exactly true with `localization_binary` true.
- Those options use their own keys in v6, not separate schemas.
- The accepted asymmetry remains: dropping `localization_packed_precedence` inside v6 is not detected by the schema; it is not required merely because string tables are enabled.
- With both v6 keys absent, existing v1–v5 choices and checks remain unchanged.
- Older launchers refuse unknown v6 instead of dropping the option.
- Saved-run feedback inspection and connected observation use the same v6 schema/key rules (preparation validation remains the launcher's responsibility); feedback-document schemas are unchanged.

Materialization and every native prepare/run/package step, including review description and completed-output inspection, repeat the fixed `--packed-inputs`, beside `--game-data-provider` when frozen.
- No `--max-packed-mib` is passed: the default **256 MiB** is used throughout.
- The expected materializer receipt is v3 without the game-Data provider, v4 with it; v1/v2 remain the flag-absent choices.
- The recorded version is checked on resume; legacy materialized state with no recorded version remains v1, never upgraded.
- Packed receipt `mode` must be exactly `["packed-inputs.v1"]` or `["game-data-provider.v2", "packed-inputs.v1"]` in that order.
- Its `packed_inputs` block must name `skyrim-se-archive-precedence.v1`, contain a gaps list and keep `model_qualified`, `runtime_ready`, `accepted`, `authorizes_generation` false.
- The receipt retains all four packed gaps and excludes `CONTAINERS_REFUSED_NOT_ANALYSED`; v3 must have no `game_data`, while v4 keeps the existing unknown-rights game-Data checks.
- Without the packed option any `packed_inputs` block refuses.
- Native context mode must match the same list; review descriptions must include `source_mode` and a 64-lowercase-hex `packed_inputs_sha256` (the latter is forbidden without the option).

Packed members remain their own mod's content, requiring the same mod rights, not a new rights grant.
- The archive precedence model is **not engine-verified**; unknown in-scope members, unresolved ties or other unsupported archives refuse the run rather than guessing.
- Base-game archives are not inventoried; the game-Data provider still reads only loose files.
- The retained materialization message adds one packed-model note; with both options on, its provider note specifically says **game-Data packed resources were not read**, not that trial-mod archives were unread.
- No checkbox grants generation or runtime authority, and all review, invocation, protection and rights gates remain.
- Details and refusals: [packed inputs](TRIAL-WINNING-INPUTS.md#optional-packed-inputs---packed-inputs-source-only-unqualified).

The **Separate native generator candidate** card has a separate default-off box: **The committed input root above is a packed-inputs (v3/v4) root (default off; must match how it was made, never inferred)**. It passes `--packed-inputs` for prepare, inspect, execute, describe, inspect-completed and package, never tool provision. V4 also needs that card's game-Data box. The default 256 MiB must match the root's effective materialization limit; roots made with another limit are not supported by this card and refuse rather than being inferred or changed.

### Optional packed string-table precedence (runtime-unqualified)

**Source-only, unbuilt and untested.** Below the string-table box, **Resolve string-table source ties with the archive precedence model (runtime-unqualified)** / **以封存檔優先模型解決字串表來源衝突（未經實機驗證）** is off by default and enabled only while string tables are checked; clearing string tables also clears and disables it.

`ConfigureLocalization` freezes `localization_packed_precedence` before any stage starts: only boolean `true` is written; off leaves the key absent, and absence in older states means off.
- Packed precedence requires string tables, never inline localization.
- With both v6 packed options off, a localization-packed run uses `modops.launcher-new-modlist.v4` without the game-Data provider, or `modops.launcher-new-modlist.v5` with it, regardless of configuration order.
- With all packed options off, the existing v1/v2/v3 state shape and schema choices stay unchanged.
- Materializer packed inputs or packed Interface translation instead select the v6 umbrella described above.
- `NewModlistRun.Load` accepts exactly v1–v6; older launchers refuse schemas they do not recognize rather than dropping the option.

Load/resume refuses a present non-boolean or false packed key, true without string tables or a packed schema, and v4/v5 without true (a lost frozen option). The game-Data provider still requires input preparation and its matching schema (v3/v5, or v6 with its own strict provider key); v3/v5 without the provider refuse, even before a materializer receipt exists. All receipt and inline-selection checks remain, and the schema must match the complete frozen combination. These are local consistency checks, not authentication.

Pipeline export and build receive the frozen `--packed-precedence`; the standalone export/build buttons use the current box.
- Binary queue and artifact manifest options are a closed set: `binary_string_tables: true`, the exact frozen `string_source_encoding`, plus `packed_precedence: "skyrim-se-archive-precedence.v1"` if frozen and `packed_interface: "skyrim-se-archive-precedence.v1"` if frozen.
- The count is exactly two plus one per selected packed localization option; missing, extra or different options refuse.
- Resume never substitutes the current UI choice.
- This is only a [runtime-unqualified source tie-breaker](TRIAL-LOCALIZATION.md#packed-string-table-precedence---packed-precedence), not runtime precedence proof or acceptance.

### Optional packed Interface translation (runtime-unqualified)

**Source-only, unbuilt and untested.**
- Below packed string-table precedence, the default-off checkbox **Also translate MCM/UI translation files packed in archives (archive precedence model, runtime-unqualified)** / **同時翻譯封存檔內的 MCM/UI 翻譯檔（封存優先模型，未經實機驗證）** is always enabled in loose-only, string-table and inline-plugin modes.
- Switching modes, clearing both plugin modes and rebuilding the page do not clear it.
- Clearing the rules does not silently discard the choice: configuration with this box selected and no rules is refused before state is written.
- It is independent of the other packed options.
- Packed string-table precedence still requires string tables and is cleared when switching to inline text.

All three new-trial entry points pass the choice to the trailing optional `packedInterface` parameter of `ConfigureLocalization`.
- Only strict boolean `localization_packed_interface: true` is stored; off removes the key.
- `ConfigureLocalization` requires a rules path before writing state; resume's `ValidateLocalizationPackedInterfaceState` and both backend saved-run readers (`ti_capture` and `to_state`) require the same key, `localization_rules`, to be a nonempty string.
- No plugin mode is required.
- The choice selects the v6 umbrella above.
- Before saving an interface-enabled run, `ConfigureLocalization` writes `game_data_provider: false` only if that key is absent, so the intermediate v6 save is valid even if later native configuration fails; `ConfigureGameDataProvider` subsequently writes the explicit choice.
- Resume validates the frozen keys and never reads the current checkbox.

Pipeline export and build append `--packed-interface` in all three modes (after `--packed-precedence` in the string-table branch when both are frozen); standalone export/build use the current box likewise.
- The loose-only branch appends no source encoding.
- Both manifests require the exact closed options: v2 as above, v3 the two inline base keys plus the frozen `inline_plugins` list when present and `packed_interface: "skyrim-se-archive-precedence.v1"` only when frozen.
- The v3 count is two plus one per selected optional key; a missing, extra or different key refuses.
- Loose-only plus the frozen interface option instead expects `modops.trial-localization-queue.v4` / `modops.trial-localization-artifact.v4` with options exactly `{"packed_interface": "skyrim-se-archive-precedence.v1"}` and no binary/inline fields; loose-only without it remains v1 with no options.
- These localization schema numbers are distinct from the run-state v6 umbrella.
- The launcher does not parse `source_files` entries, their states, queue rows or gap contents; no strict parser needs widening for `packed`, `precedence`, `shadowed_packed` or `PACKED_PRECEDENCE_UNRESOLVED`.
- Source re-derivation remains in the backend.
- The existing `files` path checks and **256-file cap** are unchanged: the producer caps combined loose and packed Interface winners at 256 and emits at most one overlay per winner, so this list cannot exceed that cap.
- Admission now uses dedicated `interface_bindings` (cap 256, no plugin key), separately from the restored strict plugin-bound `string_table_bindings` (cap 256).
- Interface-only v3 artifacts can use catalogue-only admission only with no inline files or loose-overlap decisions and a nonempty interface-binding list; this does not authorize an inline duplicate.
- V4 uses the ordinary tables policy (or catalogue-only `{}` as v1), with untyped loose decisions and interface bindings only at top level.
- Its package archives are typed `interface-text`, unlike v1's untyped archives.
- `AcceptAdmission` is unchanged: neither that tables policy nor `{}` supplies inline-plugin intent or bindings.

The retained message adds a packed-interface note at empty export completion, successful export and build retention: packed translation files are resolved by the runtime-unqualified model and translated as loose overlays above the archive, not engine-verified. No archive is rewritten, installed or accepted. See [packed translation files](TRIAL-LOCALIZATION.md#optional-packed-translation-files---packed-interface).

**L3b test phase remains NOT RUN:**
- cover the always-enabled box on page rebuild, both mode switches and retaining it when both are cleared; pipeline and standalone loose-only argv without encoding; exact v4 manifests and v3 option counts with/without selection and packed interface; rules-required configuration before writes and saved-run acceptance/refusal with missing, empty or non-string `localization_rules`; flag-absent v1 identity.
- Python v4 export/build **with `--package`**, admission and binding-tamper cases are listed in [trial localization](TRIAL-LOCALIZATION.md#l3b-test-phase-notes-not-run-extends-l3a).
- No build, test, command or runtime qualification was performed for this source-only change.

### Optional font selection (static code-table check)

**Source-only and untested.**
- Next to the localization rules the page has an optional **Font selection JSON** field (`modops.font-selection.v1`: the receipt-relative path of ONE `Interface/` fontconfig and distinct aliases; no default config, alias or language is guessed).
- It is frozen with the rules before any stage starts: `localization_font_selection` (path), `localization_font_selection_sha256` and the marker `localization_font_frozen` in `run.json`.
- Older run states have none and behave exactly as before; a state with a digest but no path, a changed or non-plain selection file, a file larger than 64 KiB or one that overlaps the run folder, the MO2/game roots, the native workspace or another frozen input stops the run, so a frozen selection cannot be silently dropped.
- The same fixed quoted `--font-selection <path>` is passed to the export and build stages (never to the translation step) and to the standalone export/build buttons, which also refuse a selection inside their output folder; the backend refuses a build whose selection differs from the exported queue's (`FONT_OPTION_MISMATCH`).

The coordinator accepts a localization manifest only if its font blocks are exactly this run's frozen selection and inspector pin (selection digest, producer pin, `SOURCE_ADVISORY` source coverage, a `BUILT_TARGET` block for the artifact only, one shared frozen-observation digest, every acceptance flag false) and the retained `font-selection.json` matches the producer's report; a run without a selection must find none of these fields.
- These are shape and binding checks only: the launcher does not recompute coverage values, which the backend re-derives and compares exactly at admission (`admit-generated-artifact`).
- Retained queue and artifact copies are rechecked on resume.
- The retained run message (English) and the page text and standalone status (Traditional Chinese and English) state that this is **static code-table membership of explicitly selected aliases only** (a conditional config selection, not glyph shapes, rendering, the game's real font selection, text-to-alias mapping, translation quality or full-language coverage), that unresolved, unsupported and ambiguous fonts are explicit gaps, that an empty corpus is not a pass, that no font is acquired, changed or installed, and that nothing here is review, rights or admission.
- Details: [trial localization](TRIAL-LOCALIZATION.md#optional-static-font-selection---font-selection).
- Nothing starts automatically: explicit invocation, durable command intents and `pipeline_not_autorun` are unchanged, and an interrupted attempt stays inspection-only until an explicit new attempt.

## Lifecycle trial entry

The lifecycle card can start **Create new trial from desired selection** using its before/after catalogues and lifecycle request, plus the planner template/trial/download/later-stage settings above. These extra sources are frozen by hash. After hardware capture, `prepare-lifecycle-trial` emits a normal exact-selection request and a catalogue copy with run-unique MO2 folder labels; subsequent stages use those report-bound artifacts. This avoids overwriting/reusing the old trial's mod folders. It is new-game only and preserves all original profiles/mods/saves. See [lifecycle rules](CANDIDATE-LIFECYCLE.md).

## Candidate review entry

The fresh-list card can **prepare a non-authorizing review draft** from the selected unreviewed catalogue and **record a completed review** with its dossier and evidence folder, using [`prepare-candidate-review` and `review-candidates`](CANDIDATE-REVIEW.md). A draft is incomplete (attestation false, exit 3) and only fills an empty dossier path. Recording selects the new catalogue only after the exit-0 report, flags and output SHA256 check out, never starts installation, and does not overwrite a selection the user changed meanwhile. Review declarations are not authenticated, and the result is not runtime acceptance. Source-only and unverified.

**Optional provenance index.**
- The card also has a *Provenance index JSON* picker (optional).
- Leave it empty for the blank draft above.
- The index is a closed object `{"schema": "modops.candidate-provenance-inputs.v1", "sources": [{"kind": "observations" or "reviewed-catalogue", "path": "relative/path.json"}]}`; each `path` is a relative, slash-separated file below the index file's own folder (no absolute path, `..`, link or alias), and the page says so next to the picker.
- When an index is chosen, **Prepare non-authorizing review draft** passes fixed, quoted `--provenance-index <index> --evidence-out <new run folder>\evidence`, a folder inside the draft's own new run folder, so nothing existing is adopted or overwritten; there is no editable command text.
- The backend re-imports the saved sources offline, checks every candidate row against them and copies the exact source bytes into that new folder (details, bounds and refusals: [the provenance bundle](CANDIDATE-REVIEW.md)).

The launcher adopts paths only after the expected exit 3, the exact `prepare-candidate-review` stage with NEEDS_HUMAN and `DRAFT_REVIEW`, the raw draft hash, a false attestation and the catalogue binding all check out, **and** the report's `BUNDLE_COMPLETE` provenance binding matches the files on disk: the index's raw hash and size, the bundle manifest, every member's raw hash and size, the draft's evidence entries and per-row provenance ids, and an exact folder listing (members plus the manifest, no links, nothing else).
- Only then does it fill the dossier path and the evidence-folder path, and only if both fields were empty and untouched when the draft finished; a user's edits made during the run are never overwritten.
- A failed or unverifiable bundle is retained and never retried in place (start again, which uses a fresh folder).
- The launcher never approves, records, installs or attests anything: the draft still has blank reviewer, date, assessments and topic references, and a person must add genuine review documents and declarations.
- No network, no semantic reading of the sources.

**Optional author-source research.**
- The card has an *Author-source research snapshot JSON* picker and a **Capture author sources (network)** button (Traditional Chinese and English), using [`research-candidates`](CANDIDATE-RESEARCH.md).
- The button is the only network consent: it is never run automatically, by selecting a catalogue, or by drafting, and it passes a fixed, quoted `--fetch` command (no editable command text) into a new `candidate-research-…` folder.
- The launcher sets the snapshot path only after exit 3 (CAPTURED: every row captured with a confirmed source identity and kept text, which the launcher re-checks from the snapshot's own status counts) or exit 4 (PARTIAL, which it keeps labelled partial and unreviewed, never complete), the exact `research-candidates` stage with NEEDS_HUMAN/DEFER, a result section whose status matches the exit code and whose flags are all false, and both SHA256 bindings (the exact selected catalogue and the exact snapshot file) all check out; an offline PLANNED or failed output is never adopted, and a snapshot is not applied if the catalogue field changed while it ran.
- A label shows the snapshot's own scope view for the selected catalogue only: candidates by status (captured, identity-only, partial, unavailable, unsupported, pending, identity mismatch) and how many have a confirmed source identity, documents, requirements listed and how many match no catalogue mod.
- Nothing is described as resolved.
- Changing the catalogue field drops a snapshot that no longer binds the exact selected bytes, so stale or foreign rows do not survive; a manually typed path is accepted only if it binds the current catalogue and is a fetched snapshot (`CAPTURED`, or `PARTIAL`, which stays labelled partial and unreviewed); a planned-only, stale or foreign snapshot is not.
- With a snapshot and the provenance index chosen, **Prepare non-authorizing review draft** adds `--research`, produces the v2 draft and bundle, and verifies the v2 manifest, the research member and the references before adopting paths; research without an index is refused.
- The v1 workflow and a genuine manual review are unchanged: the launcher never attests, reviews, plans or installs.
- Research text is unverified author assertion, not provenance or a review document; this is not a semantic reading of any source, and it is source-only and untested.

[Candidate composition](CANDIDATE-COMPOSITION.md) is a separate source-bound operation for integrating addon/generated candidates. Its output remains unreviewed and is never automatically selected as an install input.

## Reviewed generated-artifact entry

The **Admit reviewed artifact into a separate trial** card freezes the producing receipt, completed package directory and explicit review JSON, along with the exact producing catalogue/request selected above. After hardware, `admit-generated-artifact` verifies upstream/source/ZIP/evidence bindings and produces a reviewed combined catalogue plus an exact-selection request with run-unique folder labels. It never invents review assertions or edits the producing trial. Details and the review schema: [generated-artifact admission](GENERATED-ARTIFACT-ADMISSION.md).

The remaining ordinary plan/acquire/install steps use those bound derived files.
- Acquisition receives the artifact root beside the optional download directory in a single `--local` list.
- Resume rechecks retained source/evidence/archive bindings.
- Post-install audits still apply.
- Only explicitly reviewed generated-table intent can recognize its exact installed provider bytes and winner; catalogue approval alone waives nothing.
- Other conflict/runtime gates remain.
- When the accepted admission carries the typed [inline-plugin intent](GENERATED-ARTIFACT-ADMISSION.md) (the coordinator reads its policy schema and bindings from the admission manifest and saves `admission_inline_intent`), the install step is also given that bound admission file: it is the only thing that lets `install-new-modlist` accept the duplicate plugin file name of a source and its same-name overlay (after re-proving the text-only change on the staged bytes, before anything is published, and counting the pair as one plugin slot), and the audit, which the coordinator also gives that admission, repeats the proof from the installed bytes and, with its default `--record-overrides`, projects each proven overlay once into the raw record chains.
- Without that flag the install step never receives `--admission`, so every duplicate plugin name still refuses the install.

### Source admission and continuation (a trial that was itself installed from an admission)

**Source-only and untested.**
- When the producing trial was installed from an admission (a run whose own admission is in its `run.json` as `admission_manifest_path`), the card's **Source admission manifest.json** field names that file.
- It is a separate frozen input (state keys `admission_parent_manifest` and `admission_parent_manifest_sha256`) and must not be the review, the receipt, the artifact manifest, the catalogue or request, nor lie in the artifact folder; the source admission's own catalogue/request must be the catalogue and request chosen above.
- The admission step passes it to `admit-generated-artifact --admission`, the backend validates every earlier admission it embeds with its own byte proofs and writes the exact copies and the exact private packages of their generated candidates into the new admission's bundle, and the coordinator then (a) checks that the accepted manifest binds exactly the frozen file and that every bundle member and package named in its `continuation` block exists with the recorded size and SHA-256 and is bound by the stage report (a native archive above 16 MiB is a typed `native_packages` row of the v2 block, at most 4 files and 2 GiB in all: the launcher checks its exact length and hashes it as a stream, never as a JSON or byte-array read, and takes the report binding the backend proved; the original native evidence and artifact folders stay where they are, are not frozen or copied by the launcher and are re-read by the backend; this is a bounded streamed copy, not evidence migration and no native format, rights or runtime verdict; source written, NOT_RUN), (b) records `admission_continuation` and, if any carried admission has the inline-plugin intent, `admission_inline_intent`, (c) hashes the frozen file, the source bundle and the new bundle at every later stage, and (d) adds the new bundle's folder to the single `--local` acquisition list.
- Plain, inline-parent and composed runs are all shown honestly by these keys: a run with no source admission is the unchanged ordinary admission, and a successor of a trial that holds generated candidates without one is stopped by the backend (never silently ordinary).
- The resume card's **Select this run's trial and artifact** button fills the receipt, catalogue, request and source admission of a finished run and, only when it retained exactly one generated artifact folder, that folder; it never fills in a review.
- The standalone semantic and localization actions pass the same field as `--admission`.
- A saved run whose source admission or bundle changed, or whose state is inconsistent (a continuation without its source admission, a source admission without an artifact input), is refused on load: it can be read, not resumed.
- One explicit action starts one invocation; nothing autoruns, accepts or consents on the owner's behalf, and no account or runtime action is involved.

## Trial-feedback reader entry (diagnostics only)

**Source-only: never built, tested or run.**
- A separate card, **Read trial feedback (diagnostics only)** / 讀取試驗回饋（僅診斷）, invokes the existing read-only [`trial-feedback`](TRIAL-FEEDBACK.md) reader with values you name (the connected observe/inspect pair at the end of this card is a separate, equally source-only entry: **Observe saved trial and retain UNPINNED feedback** / **Inspect retained trial observation (read-only)**): the trial install receipt, the `Invoke-QaLaunch` output folder, the existing output subfolder below the launcher evidence root (required and initially blank; nothing is created or read to check it), in the ordinary pinned mode the required SHA256 of `result.json` and an optional SHA256 of `verdict.json` (or, only by ticking the **Locally observed, unpinned diagnostic mode** box, which is unchecked on every start and never saved, no digest at all: both digest fields must then be blank after trimming, a stale value is refused rather than ignored or cleared, and the command carries `--locally-observed-inputs` and no `--expect-*` option; the toolkit then writes a `modops.trial-feedback.v2` document that records the digests of the bytes it read as local observations, always holds the `CALLER_INPUTS_UNPINNED` gap, is never a clean result and never exits 0), the formal-save baseline (required and initially blank; select it explicitly, and nothing is read to check it) and an optional reassessment rules file.
- The pickers are your own metadata selection: no selected file is inspected automatically.
- There is no digest calculation, no editable command text and no selectable output root (only an existing subfolder **below** the fixed root).
- The two destinations are derived - `trial-feedback-<guid>.json` and `trial-feedback-<guid>.report.json` - and are named only inside the **existing** subfolder **strictly below** the launcher's own evidence folder that you pick in the required **Existing output subfolder** field; the required root is shown on the page as text and is never itself a destination (a parent equal to the evidence root is refused, as the backend has always required).
- The page compares that choice as text only, through one string-only normalizer that never calls `Path.GetFullPath` and does no IO (separators become `\`, at most one terminal separator is accepted, the component spelling and case are kept, comparison is case-insensitive, and the evidence root plus exactly one separator must be a strict prefix).
- It refuses an empty interior component, `.` or `..`, a component ending in a dot or space, a colon after the drive, wildcard or device-invalid characters and any `~digit` short-name spelling, so such folders cannot be selected in this card; it never expands, resolves or canonicalizes an alias, and its normalization is not a filesystem proof.
- It creates no folder, never checks whether any input or output file exists, and reads, hashes and writes nothing.
- The toolkit proves the selected folder exists as a plain, unlinked, unprotected, non-marker folder immediately before writing and refuses otherwise; only in the packaged launcher (the `--launcher-evidence-root` domain) does it also refuse a folder inside a toolkit or payload tree; a checkout uses its own `private-evidence/` domain, which lies inside its own toolkit, so no toolkit or payload exclusion is claimed there.
- An evidence root with no usable subfolder is an explicit unsupported precondition, never auto-created.

This card is not part of a new-list run: it starts no pipeline step, saves no state or setting, never attaches its output to a saved run, and never replays or resumes an earlier attempt (each click names new files, and unresolved files are retained).
- In a packaged launcher the command passes exactly that evidence folder as `--launcher-evidence-root`, and only after the page compares its own known-folder-derived spelling with the `LOCALAPPDATA` environment value's `SkyrimModOps\evidence` folder (ordinary rooted spelling, no control characters or quotes; both sides use the same string-only normalizer, so an environment value containing a `~digit` short name, a trailing dot or space or another refused spelling also stops here); a mismatch or missing value refuses before any child process starts, with no environment override and no payload fallback, and no claim about who owns the folder.
- In a checkout no such option is passed and the reader keeps its own `private-evidence/` domain.
- The page's path/digest checks are lexical only (an ordinary drive-rooted spelling, no control characters or quotes, at most 1024 characters per path, exactly 64 lowercase hex digits in the pinned mode, supplied text never re-cased; blank digests in the observed mode); every alias, device, reparse, size, baseline-first and protected-path guard stays in the toolkit, which is authoritative.
- What you get back is the raw process diagnostics plus the requested destination strings: exit 0 is not runtime verification or acceptance, output after a cancel or crash may be partial, a reader started before a closed window can outlive it, and the busy gate is not a lock against CLI tools (the launcher now separately refuses a second window with its lifetime mutex).
- Launcher QA folders currently have no `TrialReceipt` and may be refused (the folder the explicit trial-bound observed launch below requests is the intended producer of one, but only as an unverified hint; nothing here proves it exists or holds a valid binding); the evidence is unsigned attach-time evidence, not original provenance; and the private paths in the output are not public-export material.

**Inspect saved-run feedback (read-only) / 檢查已儲存的回饋（唯讀）.**
- Source-only, unbuilt and untested; never run.
- Saved-run schemas v1–v6 are supported.
- V6 requires at least one of `materializer_packed_inputs` or `localization_packed_interface` exactly true, each present key exactly true, and `game_data_provider` present as a strict boolean.
- The interface key requires `localization_rules` to be a nonempty string (all three localization modes); optional `localization_packed_precedence` is absent or exactly true with `localization_binary` true (a dropped precedence key inside v6 is not schema-detected).
- Both v6 packed keys must be absent in v1–v5, whose rules stay unchanged: v3/v5 require `game_data_provider` exactly true, and v1/v2/v4 require it absent or exactly false. v4/v5 require `localization_packed_precedence` exactly true with `localization_binary` exactly true (string tables); v1/v2/v3 require the packed key absent, never stored false.
- These same frozen-mode rules apply to the connected observe/inspect pair below, not to the separate feedback-document schema versions.
- A second button on the same card runs the toolkit's [`inspect-trial-feedback`](TRIAL-FEEDBACK.md#saved-run-inspection-inspect-trial-feedback) with a fixed argument list: the MO2 target from Settings, the run state file (the resume card's existing field), two new ephemeral pickers for the saved feedback document and its stage report, the formal-save baseline field above and, in a packaged launcher, the same `--launcher-evidence-root` as the manual reader (the known-folder-versus-`LOCALAPPDATA` check is one shared helper; the manual reader's behavior is unchanged).
- Only the lexical spelling checks and the busy and ready gates run in the page: it opens, hashes, lists, parses, creates and writes nothing, passes no global `--report` and no digest, and never saves or attaches anything to the run.
- The only view is the process diagnostics log, which the toolkit prints only after all of its checks passed; that text is unsigned and unauthenticated, not runtime verification or acceptance, not a durable attachment and not automatic QA production, remediation or continuation.
- Exit 0 only means the checked bindings agree, not that the feedback passed (a recorded FAIL can be consistently associated).
- There is no durable adoption, no remediation and no native continuation **for these two manual entries**; the connected pair described at the end of this card is a separate entry and does retain a checked, unsigned association of its own.

**Run one trial-bound observed launch (not full QA) / 執行一次試驗綁定的觀察啟動（不是完整 QA）.** Source-only: never built, tested or run, and no launch was made to write it. A third button on the same card is the producer-side entry for the reader above. **It really starts the game through MO2** (periodic screenshots, error-dialog capture, a clean close by the script, the script's own formal-save checks and stray-save handling) and is therefore a clearly warned, explicit single action, not full QA and not acceptance. The page text says so in Traditional Chinese and English.

- **Inputs.** It reuses the reader card's *trial installation receipt* and *formal-save baseline* fields exactly as you selected them (nothing is prefilled or read). It adds two ephemeral, never-saved fields, both initially blank: the **trial profile name** (required, typed by you; never derived from the receipt, a profile scan or the QA/formal defaults, and refused when it equals the configured QA or formal profile name) and an optional **admission manifest.json** (`-TrialAdmission`, only for a trial installed from an admission).
- **Command.**
  - One `RunProcess` call (so the same job-object lifetime, cancel and busy handling as every other command) of Windows PowerShell with `-NoProfile -NonInteractive -ExecutionPolicy Bypass -File <toolkit>\scripts\runtime\Invoke-QaLaunch.ps1 -ProfileName <name> -OutDir <fresh folder> -FormalSavesBaseline <baseline> -TrialReceipt <receipt> [-TrialAdmission <manifest>]`, every value quoted with the page's `Quote` (trailing backslashes doubled; `QaObserved.Arguments` is not used because it neither quotes that way nor knows the trial parameters).
  - There is no editable command text, no shell, and none of `-Pilot`, `-AutoFrames`, `-Frames`, `-KeepRunning`, `-NoVision` or any other switch: the producer's defaults give one observed launch with no scenario and no frame capture.
  - It is never started after an install, an audit or a resume, there is no native continuation and no timer starts it (the repeat timer is only stopped, as the reader does).
- **Environment and targets.**
  - The child gets `RunProcess`'s `Start()` environment: every inherited `MODOPS_MO2_ROOT`, `MODOPS_GAME_DATA`, `MODOPS_BACKUP_DIR`, `MODOPS_SYSTEM_ONE_URL`, `MODOPS_SYSTEM_ONE_DIR`, the retired `MODOPS_DECIDER_DIR`, `MODOPS_DECIDER_PYTHON` and `MODOPS_DECIDER_VISION` (nothing reads them any more, but a stale environment can never reach a child), `MODOPS_LOCAL_SETTINGS`, `MODOPS_RULES`, `MODOPS_EVIDENCE` and `MODOPS_AUTOPILOT_MO2_ROOT` is removed first and the settings, rules and evidence of this window are set (a development checkout reads its own `config\local-settings.json`, which is the same file); the launcher's Python is `MODOPS_PYTHON`.
  - The MO2 root is additionally pinned (`pinned` argument) to the Settings value shown in this window, so an inherited variable cannot send a configured target elsewhere.
  - The game Data folder and the System-One URL and folder reach the script through that same settings file (`system_one_url`, `system_one_dir`; the sidecar is xor 1.2, reached only through `tools/system_one_client.py`); the one child of the observe-once hand-over is also given the captured folder and URL as variables (see the bullet "The System One folder and URL are bound by the click").
  - The Settings page holds the System One folder and the loopback URL (empty means the client's default `http://127.0.0.1:30001`): the URL must pass a mirror of the client's loopback rule when it is saved, and the Python client stays authoritative and applies its own rule at every run.
  - An old `decider_dir` stays in the settings file as an unknown key and is never read.
  - The existing Settings precondition (`Settings.SystemOneOk`, the same one the other observed launches use) must hold: `<System One folder>\models` is a folder with a model (a `*.gguf` that is not `mmproj*`) and a vision projector (`mmproj*.gguf`).
  - It is static; whether the sidecar runs is checked at run time by `Invoke-QaLaunch.ps1` (`python tools/system_one_client.py status --require-folder`; otherwise `vision: UNAVAILABLE` and the verdict fails closed).
  - The model page's **Check sidecar** button runs plain `status`, which checks that the server is ready and reads images and, when a folder is configured, that it serves a model from that folder; it needs no folder and never hashes, and it only reads the status (it starts, stops and kills nothing); the folder lines on the same card show this static precondition.
  - The scripts read none of the old names.
  - The baseline passed is the explicit field, never `Places.Baseline` or an inherited `MODOPS_FORMAL_SAVES_BASELINE`.
- **Output folder.** `<launcher evidence root>\trial-launch-<guid>`: a fresh GUID name placed directly below the evidence root by string concatenation only. The page creates, lists, hashes and checks nothing; the producer requires the parent to exist, the folder to be absent or empty and plain, and refuses an overlap with the MO2, game, My Games, toolkit or baseline-root trees before it writes anything. An evidence root that does not exist yet is therefore a producer refusal, never auto-created here.
- **Guards that stay in the producer.**
  - Only lexical spelling checks run in the page (an ordinary drive-rooted path, no control characters or quotes, length caps; a plain profile name without path or wildcard characters, a leading `-`, a trailing dot, edge whitespace or a `~digit` spelling).
  - The producer alone proves that the receipt lies at `<MO2>\modops\new-installs\<id>\receipt.json` of the configured root, that the profile folder exists exactly once with exactly that spelling, that the receipt's profile name is the same string, that a fresh `audit-new-trial` PASSes with matching bytes, that the baseline is readable, plain and covers every non-trial save scope (and not the trial's own), that the trial profile uses local saves and that the formal saves equal the baseline before launch and after.
  - Existing baseline-coverage and audit-PASS-only refusals are unchanged; the page can neither bypass nor widen them.
- **After the process ends.**
  - The callback logs the process's own exit code and the requested folder as neutral diagnostics (not claimed to exist or to hold a binding), says the exit code is not runtime verification, full QA or acceptance and that exit 0 is not qualification, and tells you how to read the folder yourself with the reader or the saved-run inspection above.
  - The requested folder is logged only as an unverified hint; the callback never changes the reader's **Launch output folder** field, including on refusal, cancellation or crash, so a user edit cannot be overwritten.
  - The page never reads or hashes `result.json`, `verdict.json` or any output, never invents a caller digest, never enables the unpinned mode, never runs the reader or the inspector, never attaches anything to a saved run and never edits `run.json`.
- **Limits (always).** A cancel or crash can leave a partial folder or a still-running game or MO2 process the page cannot prove is gone; retained folders are never cleaned, adopted or replayed, and another click uses a new folder, not a resume. The same-process busy gate is not cross-process locking. The producer's evidence is unsigned, its pre-audit is not a lock, and nothing in this entry qualifies the trial, the modlist or the runtime.

**Observe saved trial and retain UNPINNED feedback / 觀察已儲存的試驗並保留未固定回饋 and Inspect retained trial observation (read-only) / 檢查保留的試驗觀察（唯讀）.**
- Source-only: never built, tested or run, and no game was started to write this.
- A clearly labelled subsection at the end of the same card adds the connected pair of [`observe-trial-feedback`](TRIAL-FEEDBACK.md#connected-observation-observe-trial-feedback--source-only-unqualified-unexecuted): one explicit invocation that **really starts the game through MO2**, then consumes the unpinned v2 feedback evidence of that same invocation and retains a checked, unsigned association after the backend's guards, plus a read-only inspection of a retained observation.
- It is not full QA, scenarios, performance, acceptance, promotion or remediation.
- **Inputs.**
  - It reuses existing fields, passing strings only: the run state file of the **Resume a previous run** card, the *formal-save baseline* of the reader card, and the *trial profile name* and optional *admission manifest* of the observed launch above.
  - The page loads no run state, calls no `NewModlistRun.Load`/`ReadObject`, hashes nothing, checks no existence, creates no folder and reads no protected file; the ordinary `NewListReady`/Settings checks and the existing lexical path/profile validators are the only UI checks.
  - The configured QA and formal profile names are refused here too, as the observed launch refuses them.
  - Inspection adds one new ephemeral, initially blank **session id** text field (exactly 32 lowercase hex, typed or copied from the log by you; never auto-filled, never a file picker, never re-cased) and needs neither the consent nor a vision-model folder, because it starts no native activity.
- **Consent.** The execute action requires its own dedicated, initially-unchecked, never-saved consent for locally observed, unpinned input; no action, run or resume ever ticks it, and a new page never inherits it. The standalone reader's digest fields and its locally-observed option are unrelated to this subsection and unchanged.
- **Command.**
  - `--mo2 <captured Settings target> observe-trial-feedback --target-mo2 <same> --run-state <selected> --formal-baseline <explicit> --profile <exact typed text> --session-id <fresh `Guid.NewGuid().ToString("N")` per click> --execute --locally-observed-inputs`, plus `--admission <explicit, when non-blank>` and, in a packaged launcher, `--launcher-evidence-root` from the existing shared `TrialFeedbackLauncherRoot` helper; every value goes through the page's `Quote`.
  - `RunModops` has no pinned overload, so the pair uses the existing `RunProcess` call with the same fixed `python tools\modops.py` argument pattern (the same job-object, cancel and busy handling as every other command); the manual pair keeps its existing interface and routes through the shared, amended `RunProcess` and `ChildProcess.Start`, including the explicit handling of a failed `ResumeThread` that every launcher command goes through - this is not a claim that those files are untouched or that every failure-path behavior is byte-identical.
  - The child environment pins `MODOPS_MO2_ROOT` and `MODOPS_FORMAL_SAVES_BASELINE` exactly as the standalone trial-bound launch does.
  - Because the execute action starts the game and its native capture, the same existing Settings precondition (`Settings.SystemOneOk`) must hold; inspection does not need it.
- **After the process ends.**
  - The requested/generated session id is logged **before** the process starts and the neutral returned exit code and id are logged afterwards.
  - Callbacks never overwrite any text field, never auto-populate an id or path, never adopt state, never run another command and never read stdout or an exit code as qualification; you copy the logged id into the explicit inspect field yourself.
  - Execute never returns runtime PASS: it returns the backend's terminal with its exit code (3, 1, 4; a missing terminal means interrupted or ambiguous), and inspect exit 0 only means the unsigned record's consistency was checked.
  - A negative or unexpected exit is not treated as "no code".
  - A cancel, a closed window or a crash can leave ambiguous files; nothing is retried or replayed automatically, and any retry needs a new explicit execute click, a fresh id and the backend's full protection checks.
- **Nothing automatic, nothing displaced.** No launch, observe or inspect action runs after an install, an audit or a resume, and no timer starts one; one action is one backend process. The only exception is the initial observe-once consent described below: it stays entirely inside the one uninterrupted ordinary fresh-list invocation that carried the tick and never extends to any other start. The manual producer, reader and inspector actions above stay available and unchanged, and `run.json` is never mutated. All authority flags stay false; no runtime, test or acceptance claim is made.

### Initial observe-once consent (the sole default-off initial-consent exception)

**Source-only: written, never compiled, built, tested or run; no game was started to write this.** Next to the **Plan and create new trial** button row, the fresh-list card has two ephemeral controls (declared earlier and assigned at layout build): an initially-unchecked, never-saved **observe-once** checkbox and an initially-blank **formal-save baseline JSON** field (independent of the native-stage baseline field). Neither is seeded from a saved field, the native baseline, the manual card or any run state; there is no persistence handler and no SetFlag/Save; the box clears at the click and another start needs another tick.

- **What the tick authorizes.** Ticking the box at the **Plan and create new trial** click is the sole DEFAULT-OFF explicit-initial-consent exception to the former blanket statement that no launch follows an install, an audit or a resume: that same uninterrupted ordinary fresh-list invocation - and only that one - may, after its own installation completes and only when the run really reaches `complete`, launch Skyrim once through MO2 via the existing `observe-trial-feedback --execute --locally-observed-inputs` command and retain only UNPINNED, unsigned diagnostics. It is not full QA, scenarios, performance or acceptance, and it does not make the pipeline fully automatic.
- **Nothing serialized.** No serialized run schema or field changed; the authorization is an in-memory token, never saved, restored or inherited. The final `CompleteStep` Save runs, then a complete run is sealed and handed over; `run.json` is never written again after that final Save and no observation evidence is read back or adopted. The reservation covers only `RunProcess`-dispatched starts - it is not a whole-machine or all-UI writer/process exclusion; legacy, manual and timer starts through `RunProcess` are refused while the token is reserved, even when not busy.
- **Job semantics unchanged elsewhere.** Prior install jobs keep the existing non-kill-on-close job and its crash/recovery semantics; only the observation child is kill-on-close.
- **The System One folder and URL are bound by the click.**
  - The in-memory token captures the Settings page's System One folder and URL next to the MO2 target and the game Data folder.
  - The hand-over boundary refuses, with the settings-changed text, when any of the four differs from the saved settings (compared ordinally), and again when `Settings.SystemOneOk` no longer holds for the captured folder.
  - After the usual environment cleanup the one observation child always gets the captured `MODOPS_SYSTEM_ONE_DIR` and `MODOPS_SYSTEM_ONE_URL` (an empty captured URL is passed as the client's default `http://127.0.0.1:30001`, so the child never reads `system_one_url` from the settings file after the boundary, and a URL saved during the hand-over cannot reach it), and no `MODOPS_DECIDER_*` variable.
  - The precondition is static: whether the sidecar runs is checked by the producer at run time, and the client alone talks to it.
- **The paired clocks are an internal handover protocol.** The child command carries the paired `--initial-owner-utc` (canonical `yyyy-MM-ddTHH:mm:ss.fffZ`) and `--initial-owner-tick-ms` (kernel32 `GetTickCount64` uptime) options with the original 300000 ms lifetime measured from the click, including installation and pre-audit. Never copy an old pair of arguments to replay a launch: a new start needs a new explicit tick. Inspecting a recorded pair validates only the exact shapes and links (the session id must equal the run folder's own name for that variant) and applies no present-day expiry. Historical journals remain unsigned and carry no authority.
- **Expiry and refusals are visible.**
  - An early expiry (the click-time check, the hand-over boundary or the Python guard before any evidence IO) launches nothing and visibly says so.
  - A late expiry inside the PowerShell producer records an unbound `TRIAL_BINDING_FAILED` and leads the existing `ATTACHMENT_INCOMPLETE` exit-1 terminal, not `RECORDED_FAILURE_ATTACHED`; the bounded child-log tail shown is unverified escaped text, not a verdict or authority.
  - Attached statuses keep the existing 3 / 1 / 4 mapping; no runtime PASS.
  - A native-stage baseline refuses the tick at the click; a localization NEEDS_HUMAN or BUILT_UNVERIFIED result, any stop, cancel, pause, resume, restart or window close, and any non-complete stop launch nothing; artifact-admission, lifecycle and resume entry points refuse a ticked box and clear it.
  - Long installs, native stages and localization stops still need a fresh explicit manual action; the explicit standalone observe/inspect entries and the observed-launch button remain unchanged, the generic `update_cycle` is unchanged, and nothing launches automatically on Load/Resume or replay.

## What runs

| Step | Existing command | Automatic progression requires |
|---|---|---|
| Hardware | `hardware --json ...` | PASS report and matching hardware JSON output hash/schema |
| Lifecycle preparation (lifecycle entry only) | `prepare-lifecycle-trial ...` | PASS with exact desired ids, frozen source bindings, a run-namespace-bound catalogue and derived request; no live-replacement/save-migration authorization |
| Generated-artifact admission (reviewed artifact entry only) | `admit-generated-artifact --execute ...` (plus the frozen source admission as `--admission` when one was supplied) | PASS with exact frozen inputs, retained evidence/package bytes, admitted selected ids, namespace-bound derived files and false mutation/acceptance flags |
| Plan | `plan-new-modlist --target-mo2 ...` | PASS and a SELECTED, hash-bound plan |
| Acquire | `acquire-new-modlist --execute ...` | PASS and a COMPLETE, hash-bound acquisition manifest |
| Install | `install-new-modlist --execute --trial ...` (plus bound `--admission` only when this admission or a carried earlier one has an inline-plugin intent) | PASS and a verified output receipt under the fixed target's `modops/new-installs/<id>/receipt.json` |
| Audit | `audit-new-trial --record-overrides ...` (plus bound `--admission` for this entry) | Exit0 + PASS report bound to the run's receipt; exact optional generated-table intent cannot exempt other conflicts; failed/missing reports stay stopped |
| Isolated inputs (opt-in) | `materialize-trial-inputs --execute ...` (plus frozen `--game-data-provider` and/or `--packed-inputs` when selected) | PASS with a committed materializer receipt bound to this trial and the run's private output root, of exactly the frozen mode's version (v1/v2 without packed inputs, v3/v4 with them), exact mode/block/gap checks and no generation/acceptance flags |
| Localization queue (opt-in) | `export-trial-localization --execute ...` (plus the frozen `--font-selection` when one was chosen) | PASS with a receipt/rules-bound manifest and queue digest; unknown rights/coverage are explicit gaps; with a selection, exactly its frozen font block and advisory SOURCE coverage |
| Translate permitted strings | `zhtw-translate ...` | PASS, frozen queue/rules input digests and hash-bound validated output; provider/game-running/validation failures stop |
| Isolated localization overlay | `build-trial-localization --execute ...` (plus the same frozen `--font-selection`) | BUILT_UNVERIFIED/NO_TEXT_WORK artifact retained with NEEDS_HUMAN; no installation or activation; later mutation does not start; with a selection, also its target membership block and retained selection copy, all acceptance flags false |
| Semantic artifact (opt-in) | `patch-trial-overrides --execute ...` | NO_CHANGE may end this limited chain; a BUILT_UNVERIFIED artifact deliberately stops with NEEDS_HUMAN, retaining hash-bound manifest/plugin/private ZIP/unreviewed catalogue for review |

The child commands retain their own path guards, source/target verification, resource limits, exclusive install lock, transaction recovery and receipt replay checks. The launcher is a coordinator, not an alternative installer or a source of authorization. Long derived Windows cache filenames are opened internally through extended-length paths; external manifest/report spellings stay ordinary, and file type, link, size, digest and no-replace publication checks remain in place.

## Waiting, stop and resume

- NEEDS_HUMAN, DEFER, FAIL and ROLLBACK_FAILED stop the chain. Read **Details** for the actual report reasons. There is no busy retry loop.
- Non-Premium Nexus downloads, login, challenges, source entitlements or missing information are not bypassed. Supply permitted downloads in the selected local folder, then resume.
- Select the saved `run.json` (the latest selected run is remembered) and choose **Verify inputs and resume**. The target/game settings and frozen inputs/artifacts must still match. A changed catalogue/request is a new plan, not a silent revision of an old run.
- Successful hardware/planning stages are not repeated during normal resume. Installation retries use the backend's existing receipt/transaction replay, not a hand-built recovery routine. Materialization retries use the same private root and its backend replay/recovery checks. Semantic attempts use fresh artifact directories, never overwrite earlier output, and remain unaccepted.
- Frozen semantic rules and prior report/manifest/plugin hashes are checked on resume. If source rules change, create a new run rather than silently alter the operation.
- For this **New modlist** chain, **Stop** or closing the window revokes later callbacks and ends the existing child job; it also revokes a live observe-once authorization (nothing is kept for a later click; another start needs another explicit tick). A stopped step can be attempted again through resume, with new evidence paths. This does **not** describe an active **Automatic install (trial)** run: while autopilot is active every Stop button only writes the durable stop request, and only a confirmed close ends its owned job, as described above.
- While the chain is active, another update/QA command cannot start between its steps. Changing settings does not silently redirect the running chain; it stops before the next stage.

## What completion means here

A terminal limited pipeline is **not full modlist completion**.
- The run state explicitly keeps `runtime_qualified` and `fully_automated` false.
- Audit failures and invalid reports cannot become a completed run.
- NEEDS_HUMAN stops remain visible; only the separately verified native unaccepted-artifact retention path may continue to other selected private producers or end that limited producer sequence, without becoming runtime PASS or installation approval.
- An installed trial can still require record semantics, container inspection, patches, generators, Traditional Chinese coverage, measured frame-time/resource feedback and actual runtime/CTD validation.
- The optional producers retain isolated WRLD, loose-table or explicitly reviewed native candidate artifacts; none is runtime acceptance.
- Localization precedes semantic production when both are selected, and its unaccepted-artifact stop leaves later steps pending.
- Producer steps do not activate their artifacts.
- The separate reviewed-artifact entry can install them through the existing guarded new-trial installer, but does not qualify their conflict/runtime behavior.
- Native generation requires its distinct scoped review and fresh separate one-invocation action; ordinary pipeline continuation cannot invoke it.
- Only exact retained unaccepted native observations may continue to private packaging, never automatic installation.
- The page never launches the game as part of a pipeline, resume or audit, and never promotes/synchronizes profiles, modifies formal saves or grants FINAL_ACCEPT; the only exceptions are explicitly clicked actions that start the game by themselves: the single *Run one trial-bound observed launch (not full QA)* button and the connected *Observe saved trial and retain UNPINNED feedback* action described under the trial-feedback entry above, and the initial observe-once consent ticked at the *Plan and create new trial* click, whose one observed launch stays inside that same uninterrupted invocation (the sole default-off initial-consent exception).
- Each starts one observed game run and none of them is full runtime QA, T1-T6, a performance measurement, promotion or acceptance.
- An audit's NEEDS_HUMAN result remains visible even after installation succeeds.

See [acquisition](NEW-MODLIST-ACQUISITION.md), [installation](NEW-MODLIST-INSTALL.md) and [audit](NEW-MODLIST-AUDIT.md) for the underlying artifact contracts and limitations. Tests use explicitly synthetic catalogues/archives and do not establish production rankings or runtime acceptance.
