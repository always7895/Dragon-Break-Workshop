# Build a fresh trial from the launcher

The **建立新配單 / New modlist** page connects hardware, planner, acquirer, new-trial installer and audit commands, with receipt-bound localization. **The New modlist pipeline extensions described below (not the separate Automatic install page) are source-only and unverified: no tests, builds or runtime qualification have been performed for them.** It does not send a new-list plan through the legacy update cycle. The old **Automatic update** still maintains the configured existing QA profile.

## Automatic install (trial)

Built and checked with synthetic core tests, safety pins, and an isolated launcher-surface smoke that rendered owner evidence and dispatched one explicit fresh continuation through a synthetic command transport. No real MO2 instance or game was used; this is not runtime QA or acceptance. The committed policy has enabled the paths since 2026-10-18 (owner delegation, QS4); a real run still requires the installation user's matching consent. These checks do not qualify observed launch.

The separate **自動安裝（試用） / Automatic install (trial)** page starts one downloads-only `autopilot` run per Start, or, with the **Observed launch** checkbox, one observed run in the dedicated MO2 instance (see *Observed launch* below), not the reviewed-catalogue chain below or Home's automatic update. It never waits for idle activity or automatically dispatches another run.
- It is honoured only when the user has granted the consent for `autopilot`, `automated_review` and `network_capture`; the committed policy enables all three (2026-10-18) and, since 2026-10-20, `localization_admission` (the personal-use clause), which needs its own consent.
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
- It uses game version **1.7.104** and no runtime QA; a run that is not a launch run may add the localization stages after the consent for `localization_admission`; the committed policy carries `localization_font` and the font row, the build is `BUILT` only when the winning fontconfig matches the row (without the row's library, or with incomplete coverage, the build ends `NOT_ADMITTED:FONT_NOT_QUALIFIED`; with the row's SWF installed, a different winning fontconfig or a changed byte is the HARD_STOP `FONT_ROW_MISMATCH`), and the artifact stays isolated and `QUALITY_UNVERIFIED` (an observed run adds one launch for code signals only, which is not runtime QA). A grant given under the earlier statement reads `CONSENT_STATEMENT_CHANGED` and must be renewed, and the font library enters a trial only as an owner-made archive of the CHT folder placed in the downloads folder (route `owner_supplied`).

Each explicit Start creates a fresh run and trial label; a deferred run is final, never resumed.
- For a budget-carrying click Start, the launcher first settles any earlier `<data>\autopilot\transfer.json`, reads `continuation.json` for the same target/downloads, then writes the new transfer before dispatch. No binding means a zero baseline; an unreadable binding is never zero.
- The baseline covers network requests/bytes, Nexus requests, disk reservations, download bytes, attempts, exclusions and elapsed run seconds. Python subtracts it from the current policy caps; `series_spent` stays fixed in run.json v2 and the private report.
- Valid `DEFER`, `NEEDS_OWNER_ACTION`, `RATE_LIMITED`, `NOT_QUALIFIED` and `UNKNOWN` terminals carry the bound budget, ledger/index and applicable evidence. Retry eligibility remains the existing restricted DEFER table; no terminal automatically starts another run.
- Settlement reads the run's own validated summary. Its last-write time, bounded by the run's start and the observation time, supplies the end time; repeated settlement does not charge the run twice or add the wait before settlement.
- The continuation binds target, downloads, run id and all eight counters. A malformed or contradictory binding is `CONTINUATION_INVALID`: both files stay, the next Start is refused. Other unreadable/unsettled transfers likewise refuse Start; missing or malformed summaries never reset spending.
- A resolved non-carrying outcome or the owner's explicit Stop/Cancel removes the continuation and transfer. Closing or crashing the launcher alone does not reset the durable budget; a restored run can settle from its summary, never start another run automatically.
- **Cancel series** drops the carried budget without writing Stop or killing a running member; that member continues to its own end. Stop requests its cooperative stop and ends the series, even when the stop-file write fails. Pending or unreadable Stop entries block Start and are never automatically cleared.
- A later Start revalidates inputs and protections; no timer or hidden replay starts it.

Validated owner-action results show the exact handoff and quota/reset evidence as inert text. **Supplied exact file: start a fresh run and trial** selects that handoff's digest and uses the bound inputs through the existing Start/consent/Stop gates, with a dedicated-instance recheck and no observed launch or automatic series. It does not call legacy acquisition resume. See [Fresh owner-file continuation](NEW-MODLIST-ACQUISITION.md#fresh-owner-file-continuation) for the retained-size/hash, rights and scan requirements; an existing handoff is not necessarily admissible.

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

After exit the page accepts only its own new, plain, bounded summary whose exit matches the process, except for that restored-orphan case: v3, or v2 for a session without series spend, which it shows with its success text and alarms; budget-carrying decisions use v3 only.
- A session that asked for an observed launch accepts `modops.autopilot-summary.v4` only (the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states `NOT_RUN`, `DEFERRED`, `CODE_SIGNALS_ONLY`, `STOPPED`, `RESTORE_PENDING` and `RESTORE_FAILED`, while v2 and v3 always say `NOT_RUN`); a v2 or v3 file is not read for it.
- It shows the report, cap details, honesty sentence and the summary's formal-save status/source, not a guess from launcher settings.
- `PASS` means hashes unchanged; `NOT_CONFIGURED` means **not checked**, and `UNVERIFIED` is not protection.
- A bundle with no baseline warns before Start.
- Changed saves, safety codes and rollback failures raise a modal error and stop repeats.
- No update-cycle timer or series automatically restarts autopilot; every new run needs an explicit Start.
- Missing summaries are normal for early refusals: inspect **Details** and `REPORT.md` if present.

Even exit 0 is only **an automated-policy trial install, installed and statically audited — not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed; nothing promoted or synced**.
- A run that asked for an observed launch never exits 0: a summary with exit 0 is refused (`OBSERVED_EXIT_ZERO`) and shown as an unreadable result, never as a success or a quiet one.
- Incomplete audit is not PASS.
- Existing/interrupted summaries label their terminal as an earlier run's, not a new installation.
- DEFER/STOPPED ends the run; start a new run yourself only after its guards pass. `run_reusable` alone is never permission to retry; only the closed budget-carrying table above preserves spend.
- Legacy unflagged CLI runs retain summary v2.
- The page shows a v2 summary only for a session without series spend; a restored run may recover its baseline from the durable transfer. No budget-carrying decision uses v2 or treats its absent counters as zero.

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
- `RUNTIME_RESTORE_DEFERRED` is a non-mutating DEFER for owner/modlist activity at the Restore entry: the pending marker stays, no alarm is raised, and the page points to a later Restore. It is not an automatic retry or permission for a new run while the marker remains.
- Genuine protection refusals keep their alarm: `RUNTIME_CRASH`, `RUNTIME_RESTORE_BLOCKED`, `RUNTIME_CLEANUP_UNPROVEN`, `RUNTIME_OUTSIDE_WRITE`, `RUNTIME_INSTANCE_UNPROVEN`, `RUNTIME_STEAM_IN_JOB` and the states `RESTORE_PENDING`/`RESTORE_FAILED` outside that exact deferral. Results that may keep the pending marker (those two states, `RUNTIME_CLEANUP_UNPROVEN`, the `RUNTIME_RESTORE_*` codes and `AUTOPILOT_LAUNCH_RESTORE_PENDING`) point to Restore.
- An observed run whose summary is missing, unreadable or refused is never a quiet result.

**Restore (owner only).**
- A readable `launch-restore-pending.json` in the dedicated instance and an idle launcher show the button **Restore the dedicated MO2 instance after an interrupted launch**; the guidance beside it shows whenever any such entry exists (an unreadable one says Restore is not offered and the instance must be inspected by hand).
- The confirmation names the run id and the record folder and defaults to No; it says that the rollback restores the instance's own MO2 files from that run's snapshot, removes the pending marker last, refuses while a launch is still running and never touches the formal saves.
- The button runs `autopilot --recover-launch <dead run dir> --out <new folder>` (the launcher creates no folder; the toolkit creates the record folder, in a packaged launcher in a `SkyrimModOps-LaunchRecovery` folder beside, not inside, `SkyrimModOps` under the LocalApplicationData folder, in a checkout under `private-evidence/launch-recovery`).
- The result is one of: RECOVERED (exit 0: restored; the interrupted run stays final, recovery never clears the install lock and a new run needs a new run directory and a new trial label); HARD_STOP (exit 1: stopped, read the reasons); DEFER (exit 4: close MO2, Skyrim and the tools and press Restore again), and its `RECOVERY_GUARD_HELD` form, the live-holder refusal, when a launch process still holds the recovery guard (a run from an earlier launcher window or another process; nothing was changed); ROLLBACK_FAILED (exit 5: the instance may be partly restored and stays blocked); exit 2 (the command line or the dedicated-instance setting was refused); or a result that cannot be read.
- A formal-save fact (the result code `FORMAL_SAVE_CHANGED` or `FORMAL_SAVE_PROTECTION_FAILED`), a failed rollback and an unreadable result block new runs in that launcher window and raise the alarm: the page keeps the block text until the launcher is restarted, even after a later restore reports RECOVERED, and the owner checks the formal saves and the instance first.

**System One sidecar (Settings, model page and QA buttons).**
- The Settings page holds the System One folder and the loopback URL (empty means the client's default `http://127.0.0.1:30001`): the URL must pass a mirror of the client's loopback rule when it is saved, and the Python client stays authoritative and applies its own rule at every run.
- An old `decider_dir` stays in the settings file as an unknown key and is never read.
- Every child process gets the environment of `RunProcess`'s `Start()`: every inherited `MODOPS_MO2_ROOT`, `MODOPS_GAME_DATA`, `MODOPS_BACKUP_DIR`, `MODOPS_SYSTEM_ONE_URL`, `MODOPS_SYSTEM_ONE_DIR`, the retired `MODOPS_DECIDER_DIR`, `MODOPS_DECIDER_PYTHON` and `MODOPS_DECIDER_VISION` (nothing reads them any more, but a stale environment can never reach a child), `MODOPS_LOCAL_SETTINGS`, `MODOPS_RULES`, `MODOPS_EVIDENCE` and `MODOPS_AUTOPILOT_MO2_ROOT` is removed first and the settings, rules and evidence of this window are set (a development checkout reads its own `config\local-settings.json`, which is the same file); the launcher's Python is `MODOPS_PYTHON`.
- The game Data folder and the System-One URL and folder reach the scripts through that same settings file (`system_one_url`, `system_one_dir`; the sidecar is xor 1.2, reached only through `tools/system_one_client.py`). The scripts read none of the old names.
- The existing Settings precondition (`Settings.SystemOneOk`, the same one the QA buttons use) must hold: `<System One folder>\models` is a folder with a model (a `*.gguf` that is not `mmproj*`) and a vision projector (`mmproj*.gguf`).
- It is static; whether the sidecar runs is checked at run time by `Invoke-QaLaunch.ps1` (`python tools/system_one_client.py status --require-folder`; otherwise `vision: UNAVAILABLE` and the verdict fails closed).
- The model page's **Check sidecar** button runs plain `status`, which checks that the server is ready and reads images and, when a folder is configured, that it serves a model from that folder; it needs no folder and never hashes, and it only reads the status (it starts, stops and kills nothing); the folder lines on the same card show this static precondition.

The remaining sections describe the separate **New modlist** page.

## Inputs

1. Configure the MO2 and game Data paths in Settings.
2. Select a [reviewed candidate catalogue and request](NEW-MODLIST-PLANNER.md).
3. Optionally select a local download folder. Archive bytes are verified by the existing acquirer; filenames alone do not establish identity.
4. Optionally select a localization rules file to enable the [receipt-bound localization chain](TRIAL-LOCALIZATION.md).
   - It uses the existing configured translation provider, with all account/credit/endpoint safeguards intact, and produces an unaccepted private overlay rather than changing the trial.
   - **Also process plugin string tables** and an explicit encoding rule (`utf-8` or strict UTF-8-first/Windows-1252 fallback), off by default. No guessed encoding; undecodable tables are gaps and rebuilt tables are entirely UTF-8. Source/codec limits live in [trial localization](TRIAL-LOCALIZATION.md#optional-plugin-string-tables-binary-localization).
   - Both are frozen with the rules before any stage starts, saved in `run.json` (older states have neither and stay loose-only), passed as fixed quoted `--binary-strings --string-source-encoding <value>` to the export and build stages and to the standalone export/build buttons, and rechecked on resume; the stages then expect the v2 queue/artifact schemas, the exact frozen options in the manifest, and only `Strings/<plugin>_english.<kind>` members for the string tables.
   - Receipt-shipped base-master-named archives are scan-only for extra copies, never selected; game archives are not read.
   - A third control, also off by default, **Instead process allowlisted inline text of non-localized plugins**, shares that encoding list and is a **separate run** from the string-table box (checking one clears the other; the page, `ConfigureLocalization` and the CLI refuse both): it passes fixed quoted `--inline-plugin-text --string-source-encoding <value>` to the export and build stages and the standalone buttons, is saved as `localization_inline` in `run.json` (older states have no such key and keep their behavior), and expects the v3 queue/artifact schemas, the exact frozen `options` (`inline_plugin_text`, `string_source_encoding`, optional `packed_interface` as described below and, only with a plugin selection, `inline_plugins`), `inline_sources`/`inline_gaps` and, in the artifact, only plain plugin file names in `inline_files`.
   - Translated plugins are same-name private overlays; the retained message says this launcher does not install them and that UTF-8 rendering is unverified.
   - An optional multi-line field beside that box, **Inline text: only these plugins**, selects a subset (one plugin file name per line, ASCII only, at most 128 distinct names, blank = every eligible plugin as before; empty lines and line-edge whitespace are ignored, every other invalid entry is refused, and text with the inline box unchecked is refused).
   - A positive selection is frozen with the rules before any stage starts, in canonical lowercase sorted form, and the run is then saved as `modops.launcher-new-modlist.v2` (`localization_inline_plugins`, `localization_inline_plugins_frozen`, `localization_inline_plugins_sha256`) so an older launcher, which accepts only v1, refuses it rather than resuming with every plugin; a run without a selection stays v1 with none of those keys.
   - This launcher rejects a v1 state carrying any selector field, and a v2 state with a missing, altered, non-canonical, empty or digest-mismatched selection or without the inline option; nothing is migrated or repaired at load, resume uses the saved list and never the current field, and the digests are consistency checks, not authentication of the local file.
   - The export and build commands receive `--inline-plugin=<name>` for each name, the standalone buttons use the field's current text, and the queue and artifact `options` must carry exactly the frozen list (a missing, added or different list is refused).
   - Unselected plugins are untranslated gaps, the 10,000-row cap is unchanged and a subset is neither full-list coverage nor acceptance (see [trial localization](TRIAL-LOCALIZATION.md#optional-plugin-selection---inline-plugin)).
   - Source-only and untested.
5. Give the new trial a label and choose **Plan and create new trial**.

The launcher creates a fresh run under its own evidence folder, `new-modlists/<id>/`. It records fixed source file paths and hashes, target MO2/game paths, trial label, hardware and successful intermediate artifact hashes. Every attempt receives new report/artifact paths; earlier reports are retained. `run.json` is the current resumable state; it is updated in place. Earlier per-attempt reports and artifacts are retained, not overwritten.

### Optional packed string-table precedence (runtime-unqualified)

**Source-only, unbuilt and untested.** Below the string-table box, **Resolve string-table source ties with the archive precedence model (runtime-unqualified)** / **以封存檔優先模型解決字串表來源衝突（未經實機驗證）** is off by default and enabled only while string tables are checked; clearing string tables also clears and disables it.

`ConfigureLocalization` freezes `localization_packed_precedence` before any stage starts: only boolean `true` is written; off leaves the key absent, and absence in older states means off.
- Packed precedence requires string tables, never inline localization.
- Unless packed Interface translation selects the v6 umbrella, a localization-packed run uses `modops.launcher-new-modlist.v4`, regardless of configuration order.
- With all packed options off, the existing v1/v2 state shape and schema choices stay unchanged.
- Packed Interface translation instead selects the v6 umbrella described below.
- `NewModlistRun.Load` accepts exactly v1, v2, v4 and v6 and refuses a saved run that still carries a stage or setting of the removed native generation and admission track (the v3 and v5 schemas, a nonempty `admission_*`, `native_*`, `semantic_*` or `materializer_*` key, `prepare_inputs`, `patch_rules` or `game_data_provider` set to a value other than empty or false, and a phase of that track); older launchers refuse schemas they do not recognize rather than dropping the option.

Load/resume refuses a present non-boolean or false packed key, true without string tables or a packed schema, and v4 without true (a lost frozen option). All receipt and inline-selection checks remain, and the schema must match the complete frozen combination. These are local consistency checks, not authentication.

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
- `ConfigureLocalization` requires a rules path before writing state; resume's `ValidateLocalizationPackedInterfaceState` requires the same key, `localization_rules`, to be a nonempty string.
- No plugin mode is required.
- The choice selects the v6 umbrella: `modops.launcher-new-modlist.v6` is used if and only if `localization_packed_interface` is exactly true, and the key is absent in v1–v5.
- Any inline selection retains its own complete marker/list/digest checks; optional `localization_packed_precedence` must be absent or exactly true with `localization_binary` true.
- The accepted asymmetry remains: dropping `localization_packed_precedence` inside v6 is not detected by the schema; it is not required merely because string tables are enabled.
- Older launchers refuse unknown v6 instead of dropping the option.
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
- V4 package archives are typed `interface-text`, unlike v1's untyped archives.

The retained message adds a packed-interface note at empty export completion, successful export and build retention: packed translation files are resolved by the runtime-unqualified model and translated as loose overlays above the archive, not engine-verified. No archive is rewritten, installed or accepted. See [packed translation files](TRIAL-LOCALIZATION.md#optional-packed-translation-files---packed-interface).

### Optional font selection (static code-table check)

**Source-only and untested.**
- Next to the localization rules the page has an optional **Font selection JSON** field (`modops.font-selection.v1`: the receipt-relative path of ONE `Interface/` fontconfig and distinct aliases; no default config, alias or language is guessed).
- It is frozen with the rules before any stage starts: `localization_font_selection` (path), `localization_font_selection_sha256` and the marker `localization_font_frozen` in `run.json`.
- Older run states have none and behave exactly as before; a state with a digest but no path, a changed or non-plain selection file, a file larger than 64 KiB or one that overlaps the run folder, the MO2/game roots or another frozen input stops the run, so a frozen selection cannot be silently dropped.
- The same fixed quoted `--font-selection <path>` is passed to the export and build stages (never to the translation step) and to the standalone export/build buttons, which also refuse a selection inside their output folder; the backend refuses a build whose selection differs from the exported queue's (`FONT_OPTION_MISMATCH`).

The coordinator accepts a localization manifest only if its font blocks are exactly this run's frozen selection and inspector pin (selection digest, producer pin, `SOURCE_ADVISORY` source coverage, a `BUILT_TARGET` block for the artifact only, one shared frozen-observation digest, every acceptance flag false) and the retained `font-selection.json` matches the producer's report; a run without a selection must find none of these fields.
- These are shape and binding checks only: the launcher does not recompute coverage values, which the backend re-derives and compares exactly.
- Retained queue and artifact copies are rechecked on resume.
- The retained run message (English) and the page text and standalone status (Traditional Chinese and English) state that this is **static code-table membership of explicitly selected aliases only** (a conditional config selection, not glyph shapes, rendering, the game's real font selection, text-to-alias mapping, translation quality or full-language coverage), that unresolved, unsupported and ambiguous fonts are explicit gaps, that an empty corpus is not a pass, that no font is acquired, changed or installed, and that nothing here is review, rights or admission.
- Details: [trial localization](TRIAL-LOCALIZATION.md#optional-static-font-selection---font-selection).
- Nothing starts automatically: each stage needs an explicit start, and an interrupted attempt stays inspection-only until an explicit new attempt.

## Lifecycle trial entry

The lifecycle card can start **Create new trial from desired selection** using its before/after catalogues and lifecycle request, plus the planner template/trial/download/later-stage settings above. These extra sources are frozen by hash. After hardware capture, `prepare-lifecycle-trial` emits a normal exact-selection request and a catalogue copy with run-unique MO2 folder labels; subsequent stages use those report-bound artifacts. This avoids overwriting/reusing the old trial's mod folders. It is new-game only and preserves all original profiles/mods/saves.

## What runs

| Step | Existing command | Automatic progression requires |
|---|---|---|
| Hardware | `hardware --json ...` | PASS report and matching hardware JSON output hash/schema |
| Lifecycle preparation (lifecycle entry only) | `prepare-lifecycle-trial ...` | PASS with exact desired ids, frozen source bindings, a run-namespace-bound catalogue and derived request; no live-replacement/save-migration authorization |
| Plan | `plan-new-modlist --target-mo2 ...` | PASS and a SELECTED, hash-bound plan |
| Acquire | `acquire-new-modlist --execute ...` | PASS and a COMPLETE, hash-bound acquisition manifest |
| Install | `install-new-modlist --execute --trial ...` | PASS and a verified output receipt under the fixed target's `modops/new-installs/<id>/receipt.json` |
| Audit | `audit-new-trial --record-overrides ...` | Exit0 + PASS report bound to the run's receipt; failed/missing reports stay stopped |
| Localization queue (opt-in) | `export-trial-localization --execute ...` (plus the frozen `--font-selection` when one was chosen) | PASS with a receipt/rules-bound manifest and queue digest; unknown rights/coverage are explicit gaps; with a selection, exactly its frozen font block and advisory SOURCE coverage |
| Translate permitted strings | `zhtw-translate ...` | PASS, frozen queue/rules input digests and hash-bound validated output; provider/game-running/validation failures stop |
| Isolated localization overlay | `build-trial-localization --execute ...` (plus the same frozen `--font-selection`) | BUILT_UNVERIFIED/NO_TEXT_WORK artifact retained with NEEDS_HUMAN; no installation or activation; later mutation does not start; with a selection, also its target membership block and retained selection copy, all acceptance flags false |

The Hardware step still runs `hardware --json`. The separate `hardware-inventory` command ([planner](NEW-MODLIST-PLANNER.md#hardware-inventory-and-default-objective)) captures the bare PC and the default frame-time objective; an unreadable value stays `UNKNOWN`, never a fallback, and no performance target is asked of the owner. The launcher does not call it yet.

The separate `supported-runtime` command adds [S1b exact OS/game qualification and
configuration bindings](NEW-MODLIST-PLANNER.md#exact-runtime-qualification-s1b).
It is read-only and is not called by this launcher's legacy Hardware step.
The owned backend records and binds identity for non-launch planning, acquisition,
installation and audit without refusing solely for `NOT_QUALIFIED`/`UNKNOWN`.
Only observed-launch entry requires qualification, using existing `TOOL_MISSING`
(exit 3) before native-session construction, with the cause/handoff in backend
details. Binding drift invalidates dependents and stops stale work with
`AUTOPILOT_INPUTS_CHANGED` (`HARD_STOP`, exit 1).
The legacy launcher summary's CAP-only details contract is unchanged; dedicated
S1b handoff presentation is not implemented here. An observed game installation
does not qualify a matrix row. No game update, downgrade, account action or
pagefile change is automated.

The child commands retain their own path guards, source/target verification, resource limits, exclusive install lock, transaction recovery and receipt replay checks. The launcher is a coordinator, not an alternative installer or a source of authorization. Long derived Windows cache filenames are opened internally through extended-length paths; external manifest/report spellings stay ordinary, and file type, link, size, digest and no-replace publication checks remain in place.

## Waiting, stop and resume

- NEEDS_HUMAN, DEFER, FAIL and ROLLBACK_FAILED stop the chain. Read **Details** for the actual report reasons. There is no busy retry loop.
- Non-Premium Nexus downloads, login, challenges, source entitlements or missing information are not bypassed. Supply permitted downloads in the selected local folder, then resume.
- Select the saved `run.json` (the latest selected run is remembered) and choose **Verify inputs and resume**. The target/game settings and frozen inputs/artifacts must still match. A changed catalogue/request is a new plan, not a silent revision of an old run.
- Successful hardware/planning stages are not repeated during normal resume. Installation retries use the backend's existing receipt/transaction replay, not a hand-built recovery routine.
- For this **New modlist** chain, **Stop** or closing the window revokes later callbacks and ends the existing child job. A stopped step can be attempted again through resume, with new evidence paths. This does **not** describe an active **Automatic install (trial)** run: while autopilot is active every Stop button only writes the durable stop request, and only a confirmed close ends its owned job, as described above.
- While the chain is active, another update/QA command cannot start between its steps. Changing settings does not silently redirect the running chain; it stops before the next stage.

## What completion means here

A terminal limited pipeline is **not full modlist completion**.
- The run state explicitly keeps `runtime_qualified` and `fully_automated` false.
- Audit failures and invalid reports cannot become a completed run.
- NEEDS_HUMAN stops remain visible.
- An installed trial can still require record semantics, container inspection, patches, generators, Traditional Chinese coverage, measured frame-time/resource feedback and actual runtime/CTD validation.
- The optional producers retain isolated loose-table artifacts; none is runtime acceptance.
- Producer steps do not activate their artifacts.
- The page never launches the game as part of a pipeline, resume or audit, and never promotes/synchronizes profiles, modifies formal saves or grants FINAL_ACCEPT.
- An audit's NEEDS_HUMAN result remains visible even after installation succeeds.

See [acquisition](NEW-MODLIST-ACQUISITION.md), [installation](NEW-MODLIST-INSTALL.md) and [audit](NEW-MODLIST-AUDIT.md) for the underlying artifact contracts and limitations. Tests use explicitly synthetic catalogues/archives and do not establish production rankings or runtime acceptance.

The summary code `LOCALIZE_OWNER_ACTIVE` (G4a) is a closure `DEFER`, outside the closed budget-carrying table above. It ends the run without automatic dispatch.
