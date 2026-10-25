# Automation coverage — CI-qualified source, runtime-unqualified

**Full end-to-end automation is not established.** This is a source-coverage index, not a runtime guarantee or acceptance. Static/synthetic checks do not close the gaps below. Current commit/check evidence belongs in `.pi/HANDOFF.md` and private evidence, not copied commit ranges here.

## Autonomy (S0–S6b and S5a source)

**Implemented source path.**
- Policy/consent, supply gates, automated-policy synthesis and downloads-only `autopilot`; fixed launcher-baseline protection, known-folder STOP, failure precedence and guarded summaries.
- S3-4n adds exact game-default Skyrim.ini plus empty SkyrimCustom.ini seeding, receipt/audit binding and pre-install file/folder clash facts.
- Fresh explicit runs carry shared spent-baseline budgets through a durable transfer and continuation binding; summary v3 and legacy CLI v2 remain distinct. No idle-wait timer or automatic retry dispatch remains.
- Stage reports use explicit per-stage diagnostics and per-row causal-code contracts (`COMMAND_STAGE_DIAGNOSTICS`, `COMMAND_ROW_CAUSAL`, `command_report_problem`). An unlisted code is HARD_STOP `AUTOPILOT_OUTCOME_UNLISTED`; safety facts and rollback failure retain precedence.
- Before every mutation, launch and rollback, owner/modlist activity returns a non-mutating DEFER. A later new run revalidates inputs and protections; no wait or automatic replay is added.
- The read-only `hardware-inventory` command records machine facts and a fingerprint; the default objective is `frame_budget_ms = 1000 / primary display refresh rate`, with T6 p95 at or below it and no crash/regression. A pin may only tighten it; unknown/ambiguous facts cannot qualify a plan. [Inventory and objective](NEW-MODLIST-PLANNER.md#hardware-inventory-and-default-objective).
- S5a adds, in source only, the observed launch of one trial in a marked dedicated MO2 instance (`--observed-launch`, run schema v3, summary v4, report v2): dedicated-instance identity and exemption rule v1, the launch snapshot/restore engine with its recovery guard, the shared audit launch gate (`audit_launch_gate`) and the seeded-INI launch binding (`seed_ini_launch_problem`), the automated owned mode of `Invoke-QaLaunch.ps1`, the runtime stages `runtime-prepare`, `runtime` and `runtime-feedback`, the owner-started `autopilot --recover-launch`, and, in the launcher, the Observed launch checkbox, the dedicated-instance settings and the Restore button (built and checked by synthetic non-UI tests and static pins only; not exercised in a running launcher or against a real MO2).
- D4 (owner decision 2026-10-18, 「開放GitHub 來源、各大網站的MOD都開放權限」) adds, in source, the policy route `owner_supplied`: an archive the user placed in the downloads folder that Nexus does not identify is identified by its SHA256 alone (the adjacent MO2 `.meta` file only names its source and is never followed; no request), is gated by the unchanged inspection, extension allowlist, Defender scan and rights rules (a DLL, EXE or script inside it is still excluded; modification and translation stay unknown), and uses the plugin masters alone as its dependency basis (`DEPENDENCIES_MASTERS_ONLY`, ranked below an author-declared list; amendment items E1 to E4, section hash re-bound). Synthetic tests only; it has not run against a real downloads folder. See [AUTOPILOT.md](AUTOPILOT.md#owner-supplied-archives).
- Synthetic and static qualification only

**Remaining boundary or functionality.**
- **Enabled in the committed policy on 2026-10-18 (owner delegation, QS4): `autopilot`, `automated_review`, `network_capture` and `observed_launch`; exemption rule v1 is bound. `localization_admission` was enabled on 2026-10-20 (G4a, below).** A path runs only after the user of that installation grants the matching consent on the launcher consent page (no agent or command writes consent); the observed launch also needs `autopilot_mo2_root` and a marked dedicated MO2 instance. Owner decision 4 (INI seed source) does not enable a code path.
- No runtime or owner acceptance.
- The NXM-1 run-mode path (the one close of MO2's nxm-registration box inside an automated observed launch) is unproven at runtime: QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`), and only the first start of the dedicated copy (QS0a attempt 2) has closed one.
- The observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for elevation, in `runtime-prepare` and again beside the Steam check before the marker: an application manifest level of `requireAdministrator` or `highestAvailable`, a `uiAccess` of `true`, an external `<binary>.manifest` file or folder beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` compatibility layer in the registry (either hive, either view, by the binary's full path or by its file name in any folder) or in `__COMPAT_LAYER`, or a binary, manifest, registry key or listing that cannot be judged ends the run as HARD_STOP `RUNTIME_ELEVATION_REQUESTED` (row DG7b), because MO2 would answer the request with a box that only a human click resolves; the PowerShell producer and the manual launch are unchanged.
- EXCLUDABLE stays empty; no exclude/replan/reinstall loop.
- S5a is in source and, since 2026-10-18 (owner delegation, QS4), enabled in the committed policy: the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds exemption rule v1. It runs only after the user grants the matching consent, and marking the dedicated instance, writing the consent, enabling or disabling a policy code path and starting Restore belong to the owner. No run of it has happened: the first real observed launch (QS5) has not run.
- Consent changes require a fresh grant (`CONSENT_STATEMENT_CHANGED`). Incomplete Nexus requirement lists exclude the candidate; absent lists use masters-only. Unusable source metadata becomes `SOURCE_UNVERIFIED`. Exact rules: [autopilot](AUTOPILOT.md#owner-supplied-archives).
- D5 (observed launch; the owner-away wait was removed by owner decision on 2026-10-18; in source, never run for real): `runtime-prepare` now reads no idle time and sleeps for none; `idle-wait.json` and `idle_wait` no longer exist; the producer is not given `MODOPS_QA_IDLE_S`. Automated mode does not refuse `IDLE_THRESHOLD` or defer `OWNER_ACTIVE` for idle time; `owner_idle_s` is written to `result.json` only in a not-started result and decides nothing. Launch follows install/audit immediately. Owner/modlist activity (DG3), missing Steam (DG4), locked session (DG4b), the producer's pre-start guards and input during observation (`RUNTIME_OWNER_INTERFERED`, F6) still defer. Renew stale observed-launch consent. Runtime budget remains 2800 s. The marker reader uses `FileShare.ReadWrite | FileShare.Delete`; restore retries the marker's final unlink on a sharing violation (5 tries, 0.2 s apart).
- S3a is in source: the System-One calibration schema, evaluator and binding check in `tools/system_one.py`; no gate is configured in the policy and no calibration exists, so every System-One question is FAIL (`NO_GATE`), and the labels and the limits are owner decisions.
- SX1 is in source: the System-One sidecar is now xor 1.2 (owner change 2026-10-17, Qwen3.6-35B-A3B with its vision projector in a loopback llama-server, CPU only), `tools/system_one_client.py` is the only code that talks to it, `qa_vision.py` and `qa_pilot.py` run on it with the toolkit's Python and the standard library only, `Invoke-QaLaunch.ps1` leaves `vision: UNAVAILABLE` (and fails a pilot scenario) unless `python tools/system_one_client.py status --require-folder` exits 0 (a bound System-One folder is required: no folder, no weights hash, no answers document), and `modops.py status` reports `system_one` instead of `decider`; it has not run against the real sidecar, and CPU latency per frame is measured only at runtime.
- SX2 is in source (built and checked by the launcher's non-UI tests and source pins only, never run in a running launcher): the launcher's Settings page, model page (with a read-only Check sidecar button), check row, QA buttons use the System One folder and loopback URL (`system_one_dir`, `system_one_url`; an old `decider_dir` is ignored) and the static precondition `Settings.SystemOneOk` in place of the decider folder, and its bundle carries `tools/system_one_client.py`.
- Next: S5b, S4.
- No resume, native generation, promotion or release authority

## Existing-list updates

**Implemented source path.** Existing `auto` / update-cycle / launcher resume

**Remaining boundary or functionality.** Human, deferred, rollback and runtime failures still stop; this is not the fresh-list pipeline

## Replacement lifecycle

**Implemented source path.** Exact-selection new-game-trial continuation through the existing installer; independent run-namespaced mod folders

**Remaining boundary or functionality.** No in-place replacement/removal executor or existing-save migration is authorized; facts/review gates still apply

## Fresh-list planning/acquisition/install

**Implemented source path.** Existing guarded commands coordinated by launcher

**Remaining boundary or functionality.** Missing downloads, rights or evidence remain visible stops; no payment or entitlement bypass

## Trial audit

**Implemented source path.**
- Receipt-bound diagnostics; launcher still requires audit PASS before producer stages.
- An opt-in, source-only container layer (`--container-layer`) reports a runtime-unqualified BSA precedence model and never relaxes the human gate.
- Ancestry-checked reads and inspections cover the documented installed-content, facts, generation/record/inline/container, profile, overwrite, INI and listing accesses and their second-reading rechecks, anchored at the target MO2 folder (see [audit scope](NEW-MODLIST-AUDIT.md)).
- Source-only, untested, runtime-unqualified

**Remaining boundary or functionality.**
- The ancestry checks are path-based, not race-free; the anchor's ancestors and receipt/state/supplied-input reads are outside this hardening.
- Other loose/record/container conflicts remain unresolved; base-game/CC archives, INI defaults, unresolved or ambiguous archive order, comparison limits and runtime qualification remain open

## Traditional Chinese localization

Receipt-bound loose Interface tables, explicitly selected plugin string tables or separate inline-plugin overlays; optional packed-interface/packed-precedence models and per-provider packages. No in-place plugin edits or archive repacking. Existing-list packed text is separately opt-in (`zhtw_packed`, default false).

Full source/rights checks, closed schemas, source bindings, codec/refusal rules and limits are canonical in [TRIAL-LOCALIZATION.md](TRIAL-LOCALIZATION.md); UI/frozen-state rules in [the launcher contract](NEW-MODLIST-LAUNCHER.md#inputs); existing-list behavior in [ZHTW-PACKED.md](ZHTW-PACKED.md).

In particular: 8 MiB inline source, 16 MiB overlay/provider package, 10,000 queue rows; a selector never raises limits or covers unselected plugins. UTF-8 rendering, later record overrides, base-game/CC/external providers, real archive/VFS precedence, linguistic review and post-install/runtime integration remain unqualified. Original artifacts are unaccepted; a read-only packed check is not import or runtime permission.

## Static font code-table membership (optional)

Explicit `--font-selection` binds one config, aliases, inspector and observations. Export checks advisory source strings; build checks accepted targets plus merged written Interface values. Optional packed fonts require `--packed-interface` too and a separate uncached model; translation collection is unchanged.

All config/tag/provider/budget/refusal details are canonical in [the font contract](TRIAL-LOCALIZATION.md#optional-static-font-selection---font-selection). Packed stored/decoded members are capped at 16 MiB; over-limit is `TOO_LARGE`, never coverage. Source changes and exhausted budgets refuse, not partial success.

All acceptance flags stay false. Unknown/ambiguous providers, unsupported formats, dependency gaps, duplicate families and empty corpora never establish coverage. Static membership does not prove glyphs, rendering, game font selection, text-to-alias mapping, translation quality, rights, admission or full-language/runtime acceptance; it acquires, selects for installation, modifies and installs no font.

## Runtime/optimization/CTD feedback

**Implemented source path.**
- Existing runtime tooling and evidence gates.
- Producer-side trial binding (source only): `scripts/runtime/Invoke-QaLaunch.ps1` takes optional `-TrialReceipt`; without it every legacy launch behavior is unchanged.
- With it the script refuses before the output folder exists unless the receipt, formal-save baseline, scenarios and output folder pass bounded, link-free path checks, the configured game root is known, the baseline covers the exact preflight scope below and `-AutoFrames`, `-Frames` and `-KeepRunning` are absent.
- Paths are normalized for IO and also compared by device: a fixed local drive whose single current DOS mapping is `\Device\HarddiskVolume<digits>` is supported (queried with `QueryDosDeviceW`/`GetDriveTypeW` through one fixed, bounded P/Invoke type declared only when trial mode runs); SUBST, network, removable and unmodelled drives, `~digit` short names, trailing dots or spaces, streams, device names and unreadable metadata are refused, so two drive letters of one device cannot hide an overlap, and a changed mapping refuses at every re-check.
- The profile folder must exist exactly once under `profiles\`, spelled exactly like `-ProfileName` and the receipt's profile name.
- After the formal-save pre-check and before any game call it runs one recorded, bounded `audit-new-trial` of that exact receipt in the configured MO2 root, checks the stage report and nested audit with exact scalar types, the receipt/baseline/scenario bytes, the bound toolkit set (top-level `tools/*.py`, this script, `SkyrimQa.ps1`, `Bounded-Native.ps1`, `qa_pilot.py`, `qa_vision.py`; at most 64 files, 32 MiB each, 64 MiB together, same file set before and after) and the profile list hashes, and writes `trial_binding` into `result.json` before the launch point and on an owner-idle deferral.
- After the launch the baseline hash is verified again before the stray-save move and around the formal postflight; a changed baseline skips the dependent step, records a lifecycle error and keeps the verdict from PASS, while owned-process cleanup still runs.
- Preflight failures (paths, options, local-saves check, formal pre-check) may throw without writing a result; only failures inside the binding catch record `not_started=TRIAL_BINDING_FAILED` and end without starting the game.

**Remaining boundary or functionality.**
- Nothing here was executed, tested, compiled or runtime-qualified.
- The binding is unsigned local evidence (hashes of bytes the script read, never authenticity), the pre-audit and the re-checks are not exclusive locks so the profile or mappings can change in between, the toolkit hashes cover the listed bundled files only (not Python, .NET, the OS or site-packages; the run is not hermetic), and `runtime_ready`, `accepted` and `authorizes_write` are fixed false.
- Unsupported preconditions, refused on purpose and never waived: the preflight scope is the global `Saves` folder, every existing immediate `My Games\Skyrim Special Edition\__MO_Saves*` folder and the `saves` folder of every existing profile except the trial, and the supplied baseline must cover all of it without covering the trial's own saves, so an existing QA or older trial profile with local saves that the baseline does not cover is refused (never widened, exempted by name or downgraded to a warning); an audit that needs a human decision (for example several plugins or packed BSA/BA2 containers) is refused.
- Scope of these two statements: they describe the manual and legacy paths, which are unchanged.
- The automated observed-launch mode of the autopilot (`--observed-launch`; enabled in the committed policy since 2026-10-18, owner delegation, QS4: the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds rule v1; it runs only after the user's consent) works in the marked dedicated MO2 instance only and applies exemption rule v1 ([dedicated-instance-exemption.md](development/dedicated-instance-exemption.md), SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6, bound by that policy key) solely to other pipeline-created trial profiles whose automated-policy receipts prove them, never to a formal, QA, hand-made or other-instance profile.
- Its audit gate (`audit_launch_gate`, S5a-1, in source) lets a NEEDS_HUMAN audit through to the launch only when every human finding is one of the seven (e) incomplete-analysis classes (`AUDIT_LAUNCH_PASSABLE`); every other finding blocks.
- It reaches the game through the automated owned mode of `Invoke-QaLaunch.ps1` (`-TrialAutomatedInputs`, built only by `tools/autopilot.py`; a manual or legacy launch never binds it): a run that passes the preflight Table P continues into the pipeline and, after a launchable audit, into the runtime stages (S5a-4b replaced the temporary row P24, HARD_STOP `OBSERVED_LAUNCH_NOT_IMPLEMENTED`), a run that asked for a launch never exits 0 (`TRIAL_CODE_SIGNALS_ONLY` exits 3), an interrupted or blocked launch keeps `launch-restore-pending.json` in the dedicated instance, and only the owner starts the rollback (`autopilot --recover-launch`, the launcher's Restore button; see [the launcher page](NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-enabled-in-the-policy)).
- On the manual and legacy paths only the baseline-covered, audit-PASS subset is handled, not general readiness of the user's current trial; further baseline-policy and semantic-audit work is a separate owner and safety decision.
- Old results are not retrofitted; measurements and runtime operations are currently prohibited

The launcher explicitly records `fully_automated: false` and `runtime_qualified: false` for new runs.
- Its terminal state means only the selected limited pipeline ended.
- A failed/missing audit report cannot mark that pipeline complete.

## Shared budget across fresh runs

Each Start dispatches one fresh run, never an automatic retry. Before a budget-carrying click Start, `<data>\autopilot\transfer.json` binds its run id, target, downloads, start time and baseline. Start first settles any earlier transfer and reads the continuation for the same target/downloads.
- Only DEFER/4 with `NO_OBSERVATION_OWNER_ACTIVE` or `TOOLS_RUNNING`, validated v3 FINAL counters or REFUSED/reusable evidence, formal saves PASS/NOT_CONFIGURED and no alarm carries cumulative spend into `continuation.json`.
- All eight budget counters persist: network requests/bytes, Nexus requests, disk reservations, download bytes, attempts, exclusions and elapsed run seconds. Python enforces current policy caps minus `series_spent`; run.json v2 and the report retain it. Unflagged CLI stays run.json v1 / summary v2.
- Settlement uses the run's own validated summary once. Its last-write time, bounded by start and observation, fixes elapsed time; repeated settlement never charges waiting time or counts the run twice.
- A malformed or contradictory continuation is `CONTINUATION_INVALID`: both files stay and the next Start is refused. Missing/malformed summaries or failed settlement likewise keep the transfer and refuse Start, never reset the budget.
- A resolved non-carrying outcome or explicit Stop/Cancel drops the budget; closing/crashing the launcher alone does not. Restored runs may settle from durable evidence but never automatically restart.
- **Cancel series** never kills or writes Stop; a running member continues. Pending Stop entries still refuse Start. No policy or consent changes are made by budget settlement.
- [Restore activity deferral, pending markers and alarms](NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-enabled-in-the-policy).


## S5 observed-launch precondition: trial INI binding

S3-4n's seed copies the game's `Skyrim_Default.ini` exactly into trial `Skyrim.ini` and seeds `SkyrimCustom.ini` empty.
- Source, SHA256 and size are recorded; Skyrim.ini values are game defaults, not the owner's.
- Since S5a-PREFS the install also seeds SkyrimPrefs.ini as a byte copy of the owner's global My Games SkyrimPrefs.ini, read once and bounded (seed record `modops.autopilot-ini-seed.v2`; v1 records, which left it unseeded, stay readable).
- Missing/unsafe or strictly unreadable/incomplete defaults, or an absent, non-plain, oversized, unreadable or unresolved global SkyrimPrefs.ini (`PREFS_*`), remain unseeded with a closed report gap.
- Every preflight check of a path under Documents or of a formal-save baseline root walks the unresolved path root down from directory metadata (`root_down_walk`) before anything resolves it, so a link or cloud placeholder in the ancestry is refused before it is followed or its host contacted.
- Owner decision 4 (owner decision, 2026-10-18): the trial's `Skyrim.ini` seed is the game folder's `Skyrim_Default.ini`, as implemented; this also confirms the 2026-10-09 OQ8 reading. Enabling autopilot is a separate decision.

**S5 must refuse an observed launch unless Skyrim.ini and SkyrimCustom.ini are `SEEDED_UNCHANGED` before the launch and, after it, still the seed or exactly the state MO2's launch measurably leaves them in.**
- Container-layer results hold only for those audited INI bytes.
- A complete seed can move a BSA trial to `TRIAL_INSTALLED_AUDIT_INCOMPLETE` (item (e)); it does not make the container model runtime-qualified or suppress real archive findings.
- That enforcement is in source (S5a-1 `seed_ini_launch_problem`: before the launch, at row DG8b, the two files must equal the receipt's seed byte for byte; after the launch, called by the automated assessor with `after_launch=True` (S5a-3m), it also accepts exactly MO2's measured launch rewrite, Skyrim.ini = the seed followed by MO2's fixed `[Launcher]` append (`MO2_SKYRIM_INI_APPEND`; the seed ends in CRLF or is empty) and SkyrimCustom.ini = MO2's fixed content (`MO2_SKYRIM_CUSTOM_INI`) over an empty seed, and any other change fails with a `*_CHANGED` reason; `Invoke-QaLaunch.ps1` has a PowerShell mirror of the pre-launch check, `Test-QaTrialSeedIniBinding`) and belongs to the observed-launch code path (enabled in the policy, needing the user's consent); the seed itself authorizes nothing.
- The binding covers Skyrim.ini and SkyrimCustom.ini only, because the game rewrites SkyrimPrefs.ini.
- Formal-save hashing, receipt binding, consent and all other launch gates remain required.

## Current development boundary

- Runtime PASS, save safety, full automation and final acceptance must not be inferred from these source changes or static/synthetic checks; live operations still require their applicable safety and acceptance gates.
- The live packed zh-TW check is read-only evidence, not translation-import or runtime qualification.
- Cancelled telemetry is not part of this work.

The remaining implementation work includes broader semantic/tool/generator coverage, complete language coverage/overlay integration and runtime-feedback orchestration, and eventual qualified promotion/cleanup beyond isolated lifecycle trials.
- The isolated lifecycle-trial entry and bounded loose-table and (explicitly selected, separately) plugin string-table or inline-plugin-text localization chains, and the optional explicit static font code-table membership check of their aliases (`--font-selection`; membership only), are written but unverified.
- Launcher report sections were corrected to consume the backend's flat report shape; no execution has confirmed the integration.
- These are actual missing capabilities, not merely missing validation of otherwise completed functionality.

- G4FA (the font route, enabled in the committed policy since 2026-10-20 by the owner-rule commit): `font_swf_proof`, the policy key `acquisition.font_swf_allowlist`, the supply, synthesizer and audit lift for exact font-library SWF files, `font_gate_open`, `FONT_ROUTE_AMENDMENT_SHA256` (the section that holds the font item), the read-only inspector `tools/font_inspect.py`, the changed `localization_admission` consent statement and `FONT_ROW_MISMATCH`; see [TRIAL-LOCALIZATION.md](TRIAL-LOCALIZATION.md). The committed policy carries the main library's row (`cht-university-base`) and the `localization_font` key. Not exercised against the real library.
- G4a (localization in the automatic run, build only) is enabled in the committed policy since 2026-10-20: the owner's personal-use clause is in the amendment, `rights.personal_use_translation` is `true`, `code_paths.localization_admission` is on and the section digest is pinned in `tools/autonomy.py`. The committed policy carries `localization_font` and the font row `cht-university-base` (G4FA). A run that is not a launch run, with a fresh user consent for `localization_admission`, translates through the loopback sidecar; the build is `BUILT` only when the winning fontconfig matches the row (without the row's library, or with incomplete coverage, the build ends `NOT_ADMITTED:FONT_NOT_QUALIFIED`; with the row's SWF installed, a different winning fontconfig or a changed byte is the HARD_STOP `FONT_ROW_MISMATCH`). A grant given under the earlier statement reads `CONSENT_STATEMENT_CHANGED` and must be renewed, and the font library enters a trial only as an owner-made archive of the CHT folder placed in the downloads folder (route `owner_supplied`). Four internal stages (`localize-queue`, `localize-translate`, `localize-build`, `localize-close`) install nothing, and the artifact stays isolated and `QUALITY_UNVERIFIED`; there is no runtime acceptance yet; see [TRIAL-LOCALIZATION.md](TRIAL-LOCALIZATION.md). Not exercised against a real sidecar, trial or game.
