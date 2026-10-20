# Automation coverage — CI-qualified source, runtime-unqualified

**Full end-to-end automation is not established.** The earlier fresh-list source is committed and CI-qualified on `develop/full-modlist-bootstrap-20260929` (`ed3b5b92` through `ef0384a8`), with tests run on every commit and runner21 CI PASS. Autonomy has the separate source range and delivery evidence described in its section below. This page describes source coverage, not end-to-end qualification or a promise that a path works. The functionality remains runtime-unqualified and unaccepted; static/synthetic checks do not close the implementation gaps below.

## Autonomy (S0–S6b and S5a source)

**Implemented source path.**
- Policy/consent, supply gates, automated-policy synthesis and downloads-only `autopilot`; fixed launcher-baseline protection, known-folder STOP, failure precedence and guarded summaries.
- S3-4n adds exact game-default Skyrim.ini plus empty SkyrimCustom.ini seeding, receipt/audit binding and pre-install file/folder clash facts.
- S6b adds capped automatic new runs with shared spent-baseline budgets and summary v3 (legacy CLI v2 unchanged).
- S5a adds, in source only, the observed launch of one trial in a marked dedicated MO2 instance (`--observed-launch`, run schema v3, summary v4, report v2): dedicated-instance identity and exemption rule v1, the launch snapshot/restore engine with its recovery guard, the shared audit launch gate (`audit_launch_gate`) and the seeded-INI launch binding (`seed_ini_launch_problem`), the automated owned mode of `Invoke-QaLaunch.ps1`, the runtime stages `runtime-prepare`, `runtime` and `runtime-feedback`, the owner-started `autopilot --recover-launch`, and, in the launcher, the Observed launch checkbox, the dedicated-instance settings and the Restore button (built and checked by synthetic non-UI tests and static pins only; not exercised in a running launcher or against a real MO2).
- D4 (owner decision 2026-10-18, 「開放GitHub 來源、各大網站的MOD都開放權限」) adds, in source, the policy route `owner_supplied`: an archive the user placed in the downloads folder that Nexus does not identify is identified by its SHA256 alone (the adjacent MO2 `.meta` file only names its source and is never followed; no request), is gated by the unchanged inspection, extension allowlist, Defender scan and rights rules (a DLL, EXE or script inside it is still excluded; modification and translation stay unknown), and uses the plugin masters alone as its dependency basis (`DEPENDENCIES_MASTERS_ONLY`, ranked below an author-declared list; amendment items E1 to E4, section hash re-bound). Synthetic tests only; it has not run against a real downloads folder. See [AUTOPILOT.md](AUTOPILOT.md#owner-supplied-archives).
- Synthetic and static qualification only

**Remaining boundary or functionality.**
- **Enabled in the committed policy on 2026-10-18 (owner delegation, QS4): `autopilot`, `automated_review`, `network_capture` and `observed_launch`; exemption rule v1 is bound. `localization_admission` was enabled on 2026-10-20 (G4a, below).** A path runs only after the user of that installation grants the matching consent on the launcher consent page (no agent or command writes consent); the observed launch also needs `autopilot_mo2_root` and a marked dedicated MO2 instance. Owner decision 4 (INI seed source) and decision (g) (persisted series budget) were taken on 2026-10-18 (owner decision, 2026-10-18; recorded below); neither enables a code path.
- No runtime or owner acceptance.
- The NXM-1 run-mode path (the one close of MO2's nxm-registration box inside an automated observed launch) is unproven at runtime: QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`), and only the first start of the dedicated copy (QS0a attempt 2) has closed one.
- The observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for elevation, in `runtime-prepare` and again beside the Steam check before the marker: an application manifest level of `requireAdministrator` or `highestAvailable`, a `uiAccess` of `true`, an external `<binary>.manifest` file or folder beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` compatibility layer in the registry (either hive, either view, by the binary's full path or by its file name in any folder) or in `__COMPAT_LAYER`, or a binary, manifest, registry key or listing that cannot be judged ends the run as HARD_STOP `RUNTIME_ELEVATION_REQUESTED` (row DG7b), because MO2 would answer the request with a box that only a human click resolves; the PowerShell producer and the manual launch are unchanged.
- EXCLUDABLE stays empty; no exclude/replan/reinstall loop.
- S5a is in source and, since 2026-10-18 (owner delegation, QS4), enabled in the committed policy: the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds exemption rule v1. It runs only after the user grants the matching consent, and marking the dedicated instance, writing the consent, enabling or disabling a policy code path and starting Restore belong to the owner. No run of it has happened: the first real observed launch (QS5) has not run.
- B1 (review b-1): the `autopilot` and `observed_launch` consent statements were reworded to disclose the owner-supplied route and the owner-away wait, so a consent recorded under the earlier text reads `CONSENT_STATEMENT_CHANGED` and must be granted again; the idle wait ended in the bound DEFER at any poll at or past 1800 s whatever the reading (its record could never be older than the bound; the wait itself was removed on 2026-10-18, see D5); a Nexus requirement list that is incomplete (paged, truncated, a count that differs) keeps its dependencies unknown and the candidate excluded, and only a capture with no requirement list at all (or an owner-supplied archive) is masters only; an unusable `url`, `repository` or `installationFile` value in a `.meta` file makes the whole file `SOURCE_UNVERIFIED`.
- D5 (observed launch; the owner-away wait was removed by owner decision on 2026-10-18; in source, never run for real): `runtime-prepare` briefly waited, before row DG3, until the owner's input idle time reached the producer's 600 s plus a 15 s margin (bounded at 1800 s, recorded as `idle-wait.json` and reported as `idle_wait`). The owner cancelled that design (「取消閒置，直接啟動」): `runtime-prepare` now reads no idle time and sleeps for none, `idle-wait.json` and `idle_wait` no longer exist, the producer is not given `MODOPS_QA_IDLE_S`, and its automated mode neither refuses `IDLE_THRESHOLD` nor defers `OWNER_ACTIVE` for the owner's idle time (it still reads the idle time at its two points; `owner_idle_s` is written to `result.json` only in a not-started result, and nothing is decided on it). The launch starts right after the install and audit. What still defers a run: row DG3 (an owner process or a modlist change), DG4 (Steam not running) and DG4b (a locked session) in `runtime-prepare`, the producer's own session, Steam and guarded-process checks before the game starts, and keyboard or mouse input during the roughly two minutes the game runs (row F6, `RUNTIME_OWNER_INTERFERED`). The `observed_launch` consent statement no longer describes a wait, so a consent recorded under the D5 text reads `CONSENT_STATEMENT_CHANGED` and must be granted again on the consent page. The runtime stage's budget (2800 s) is unchanged. The launcher's marker reader opens `launch-restore-pending.json` with `FileShare.ReadWrite | FileShare.Delete`, and the restore retries the marker's final unlink on a sharing violation (5 tries, 0.2 s apart) before it declares the restore failed.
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

**Implemented source path.**
- Receipt-bound loose-table translation; per-source packages and frozen rules; exact source-key/ZIP revalidation.
- Explicit opt-in (`--binary-strings` with a closed source encoding; launcher box/list and `run.json` state): receipt-known plugin STRINGS/DLSTRINGS/ILSTRINGS tables from loose files or from `<plugin>.bsa` / `<plugin> - Textures.bsa` (BSA v104/v105; standard-library codec with zlib, LZ4 frame/block, XXH32 and verified TES5 lookup hashes; exact data aliases accepted (C1); strict UTF-8 first with an optional Windows-1252 per-string fallback; rebuilt tables entirely UTF-8), v2 queue/artifact schemas, create-only loose `Strings/` overrides.
- A second explicit opt-in, a separate run from string tables (`--inline-plugin-text` with a closed source encoding; launcher box and `run.json` state): the allowlisted inline text (names, descriptions, book text, quest log/objective text, dialogue responses/prompts) of receipt-known non-localized plugins, with multi-line values queued per line, through a strict standard-library plugin codec (24-byte record/GRUP framing, bounded zlib decompression, XXXX framing, master context, lock-step rebuild proof), v3 queue/artifact schemas, same-name private plugin overlays (never in place, never a patch plugin; header versions HEDR 0.94/1.70/1.71, source plugins up to 8 MiB and overlays up to 16 MiB).
- A third explicit opt-in (`--packed-precedence`, valid only with `--binary-strings`, refused with `--inline-plugin-text`, frozen as the `packed_precedence` option, with a default-off launcher box and v4/v5 saved-run state unless a v6 packed option selects the umbrella; source/CI-qualified, runtime-unqualified): the loose-plus-packed and multi-archive string-table ties are broken only by the runtime-unqualified `skyrim-se-archive-precedence.v1` container model re-verified against the audited inventory bytes, every such source is marked with a `precedence` field and a `STRING_TABLE_PRECEDENCE_MODELLED` gap row, an unresolved key keeps its original gap plus `model_outcome`, and a model that could not be run says so once with `PACKED_PRECEDENCE_NOT_ANALYSED`.
- Optional `--packed-interface` on both export and build additionally selects receipt-mod BSA `Interface/Translations` files through the same runtime-unqualified model, independently of packed string-table precedence, and produces private loose overlays with source/rights rechecks, never repacked archives.
- It is available in all three modes: v2 string tables, v3 inline plugins and v4 loose-plus-packed Interface text (no plugin encoding or plugin collection).
- The always-enabled default-off launcher box freezes `localization_packed_interface` in the v6 umbrella.
- Packed-origin overlays use dedicated, at-most-256 `interface_bindings` with no fictitious plugin; string-table bindings retain their separate strict 256-item bound.
- Existing-list `zhtw-check --packed` / `zhtw-queue --packed` optionally include packed translation files (`zhtw_packed` in rules, default false).
- After C1, the live read-only check scanned all 8 previously refused archives and found MCM Helper's packed `interface/translations/mcmhelper_english.txt`: 28 files and 50 English strings, versus 27 files and 48 English strings loose-only.
- No MO2 write, translation import or runtime validation was performed; formal saves were untouched.
- Source/CI-qualified, runtime-unqualified

**Remaining boundary or functionality.** Inline text outside the explicit allowlist (conditional/union fields, aliases, scripts), source plugins over 8 MiB, overlays over 16 MiB (the run fails, nothing is published) or whose provider package passes 16 MiB, localized plugins in an inline run, the 10,000-row queue cap (an optional explicit `--inline-plugin` subset, source-only and never run, narrows which plugins are read, canonical in the v3 options and, in the launcher, a v2 saved-run state; it is ASCII-only, leaves every unselected plugin a `INLINE_PLUGIN_NOT_SELECTED` gap, does not raise the cap and is not full-list coverage), whether the game renders UTF-8 text from a non-localized plugin, later plugins overriding translated records (raw chains only, no semantic or VFS verdict), base-game/CC/external providers (the game's own `Data` archives are neither inventoried nor read; only a receipt mod's own `<base master>.bsa` / `<base master> - Textures.bsa` is scanned, scan-only, and its tables count as foreign), fonts and rendered output, the game's archive/VFS precedence (the conservative string-table path keeps loose-plus-packed, multi-archive, overridden or unexamined-archive sources as gaps; the optional packed modes above supply only model-dependent choices, source/CI-qualified but runtime-unqualified, not engine-verified winners or complete archive coverage), linguistic review and post-install conflict/runtime qualification remain incomplete; original artifacts remain unaccepted

## Static font code-table membership (optional)

**Implemented source path.**
- Explicit `--font-selection` on `export-trial-localization` / `build-trial-localization` (launcher field, frozen in `run.json`; CLI, launcher and payload source): `tools/font_coverage.py` (standard library) resolves ONE named receipt-relative `Interface/` fontconfig and its `fontlib` libraries as receipt-known loose winners by receipt priority (grounded subset only: quoted `fontlib`, `map ... Normal`, `validNameChars`; literal backslashes), frames SWF/GFX containers (FWS/CWS/GFX/CFX, bounded inflation, exact tag framing), reads DefineFont2/3 and DefineCompactedFont (1005) UCS-2 code tables, and reports per selected alias the missing code points of a bounded corpus (export: advisory SOURCE strings; build: the exact accepted translated rows plus the merged values of written loose tables).
- With `--packed-interface` as well, a separate uncached font-only model additionally resolves receipt-mod BSA config/library providers (never changes the translation model/filter), requires exact loose/model agreement, binds extracted member and container bytes plus unqualified precedence, and batches library extraction per container; every recheck runs the model and extraction afresh.
- The selection bytes, config/library identities and inspector bytes are frozen into queue/artifact manifests, rechecked before publication and retained as `font-selection.json`; every acceptance flag is fixed false.
- Source-only, untested, runtime-unqualified, never run

**Remaining boundary or functionality.**
- Without both options packed fonts remain unresolved.
- Base-game, Creation Club, INI-listed, BA2 and external providers remain unqualified/unresolved; a base-master-named packed winner (including ` - Textures`) is refused.
- Stored or decoded packed members above the codec's 16 MiB bound (common for large CJK libraries) give `TOO_LARGE`, not coverage; size-valid decode errors invalidate the whole requested container batch, and the shared audit budget can refuse with `LIMIT` across fresh inspections.
- Other fontconfig styles and directives, DefineFont1/DefineFontInfo, DefineFont4/CFF, LZMA/encrypted containers are explicit unsupported gaps, a texture-backed library keeps a dependency gap that keeps its aliases out of the summary flags, and an unresolved library, a family-less unparsed tag, ImportAssets or a case/whitespace-variant family make the alias winner unknown (never a membership result); glyph shapes, rendering and layout, the game's real font selection, the text-to-alias mapping (every alias is checked against the whole corpus), unchanged string-table and inline-plugin text, translation quality and runtime behavior are not established; same-family duplicates are ambiguous, never merged; an empty corpus is never a pass; no font candidate is selected, acquired, licensed or installed, and membership is neither review, rights, admission nor full-language acceptance

## Runtime/optimization/CTD feedback

**Implemented source path.**
- Existing runtime tooling and evidence gates.
- Producer-side trial binding (source only): `scripts/runtime/Invoke-QaLaunch.ps1` takes optional `-TrialReceipt` (and `-TrialAdmission`, valid only with a receipt); without them every legacy launch behavior is unchanged.
- With them it refuses before the output folder exists unless the receipt, admission, formal-save baseline, scenarios and output folder pass bounded, link-free path checks, the configured game root is known, the baseline covers the exact preflight scope below and `-AutoFrames`, `-Frames` and `-KeepRunning` are absent.
- Paths are normalized for IO and also compared by device: a fixed local drive whose single current DOS mapping is `\Device\HarddiskVolume<digits>` is supported (queried with `QueryDosDeviceW`/`GetDriveTypeW` through one fixed, bounded P/Invoke type declared only when trial mode runs); SUBST, network, removable and unmodelled drives, `~digit` short names, trailing dots or spaces, streams, device names and unreadable metadata are refused, so two drive letters of one device cannot hide an overlap, and a changed mapping refuses at every re-check.
- The profile folder must exist exactly once under `profiles\`, spelled exactly like `-ProfileName` and the receipt's profile name.
- After the formal-save pre-check and before any game call it runs one recorded, bounded `audit-new-trial` of that exact receipt in the configured MO2 root, checks the stage report and nested audit with exact scalar types, the receipt/admission/baseline/scenario bytes, the bound toolkit set (top-level `tools/*.py`, this script, `SkyrimQa.ps1`, `Bounded-Native.ps1`, `qa_pilot.py`, `qa_vision.py`; at most 64 files, 32 MiB each, 64 MiB together, same file set before and after) and the profile list hashes, and writes `trial_binding` into `result.json` before the launch point and on an owner-idle deferral.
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

## S6b launcher series boundary

A user Start permits at most five fresh runs, counting even refused automatic dispatches.
- All members pass four `--series-spent-*` values: zero initially, then cumulative finalized counters.
- Python enforces current policy caps minus this baseline; run.json v2 and report.json retain `series_spent` while the bounded `modops.autopilot-summary.v3` carries counters only for FINAL.
- Unflagged CLI contracts stay run.json v1 / summary v2.
- No policy or consent changes are made by this slice.

Only observed DEFER/4 with NO_OBSERVATION_OWNER_ACTIVE or TOOLS_RUNNING, accepted FINAL or REFUSED/reusable v3 evidence, PASS/NOT_CONFIGURED formal saves and no alarm can retry.
- Missing summaries, preflight UNVERIFIED, LOOKUP_FAILED, STAGE_DEFER, STOPPED, locks, caps and other outcomes end the series.
- It needs two quiet minutes of process observations, checked every 30 seconds; failures or six hours elapsed end it.
- **Cancel series** never kills or writes Stop; a running member continues.
- Commands through the shared launcher gate (update cycle, Tools, custom commands, autopilot status, the Models-page Gemini check) are blocked while waiting; the Claude sign-in check and Models-page model listing/test requests are not.
- Stop/Clear/recovery/closing also end the series.
- Restored/orphan runs never restart it.
- Target/downloads stay pinned.

The list lives only in this window: closing it ends the series, so no further automatic run starts; a member already running (Windows shutdown, crash) may continue to its own end and is then shown only as a restored run.
- Owner decision (g) (owner decision, 2026-10-18): accepted as implemented. Each member's persisted `series_spent` plus final counters is the shared budget under the policy in force, closing the window ends the series, and a user Start opens a fresh budget.
- Durable cross-start budgeting is not implemented.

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
