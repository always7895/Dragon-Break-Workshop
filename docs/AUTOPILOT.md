# Autopilot and autonomy status

Downloads-only trial pipeline: policy, consent and supply gates. All five paths are enabled in the committed policy, but each needs matching installation-user consent; no agent or CLI writes it. No runtime acceptance: the first real observed launch (QS5) has not run. [Launcher controls/series/Restore](NEW-MODLIST-LAUNCHER.md#automatic-install-trial); [coverage and open gaps](AUTOMATION-STATUS.md); [binding authority](AUTONOMY-AMENDMENT.md).

## Policy, consent and bundle stamp

### Status command

- `python -B tools/modops.py autonomy-status [--json PATH]` reports the strict v3 policy, unsigned-HEAD amendment binding and installation consent without network or pipeline execution.
- `autopilot`, `automated_review`, `network_capture`, `observed_launch` and `localization_admission` are enabled. `owner_amendment.sha256` binds the approved amendment section; `observed_launch_exemption_rule_sha256` binds exemption rule v1.
- Scanning and shared request/byte caps remain mandatory across acquisition routes.

### Consent page

- The launcher's **Automation consent / 自動化同意** page displays Python's current statement texts and hashes, grant states and refusal reasons.
- Its zh-TW explanations are keyed to those hashes; the English text is authoritative.
- Only your **Save consent** click writes your choices to the RoamingAppData `SkyrimModOps/autonomy-consent.json`; **Withdraw all** clears all grants even if status or statements cannot be read.
- A stale statement is not pre-checked.
- The `autopilot` statement discloses owner-supplied archives identified only by SHA256. The `observed_launch` statement changed again the same day by your decision: it no longer waits for you to be away; input during observation defers an otherwise clean run. A consent recorded under the earlier text reads `CONSENT_STATEMENT_CHANGED`, honours nothing and has to be granted again on this page.
- The `autopilot` consent also covers `automated_review`.
- Saving consent does not enable a disabled code path.

### Build stamp and procedural limits

- Build-Launcher includes `config/autonomy-build.json` only when the committed policy and the amendment in `docs/AUTONOMY-AMENDMENT.md` bind and the staged payload matches HEAD (the rules' known profile-name transform is checked against the clean checkout input).
- Otherwise an unbound build prints `autonomy: not bound (<reason>)` and ships no stamp.
- Bundles require a matching stamp to honour any path.
- The stamp records a build-time check, not authentication: a same-user process can forge the policy, consent and stamp together, or drop a stamp into the unpacked toolkit folder.
- Consent likewise is a procedural record, not a defence against a process with the user's write access.
- `amendment_bound` binds text in an unsigned HEAD commit, not authenticated owner identity.
- The exclusion ledger's checksum detects corruption, not authorship.
- `owner_delegation` is `true` in the committed policy (ROUTE-1 enabling commit). It is a separate top-level key, not a code path, so it needs no consent: the launcher's delegated route works only while `autonomy-status` reports `owner_delegation.honoured` (valid policy, bound amendment, policy equal to HEAD, key true). `resolve_run`, `clear_stop`, `resume` and `grant_consent` each still need the owner's word; `start_observed` takes no word and relies on the granted consents and the clean-start, stop and dedicated-instance gates. Restore is not a delegated action.

## Command

```text
python -B tools/modops.py autopilot --run <new-dir> --downloads <dir> --target-mo2 <dir> --trial <new-label> [--runtime <x.y.z>] [--report <path>]
```

- The policy enables `autopilot`, `automated_review` and `network_capture` (2026-10-18); the command still **runs only after the user's consent** on the launcher consent page, and no command grants it.
- It works only from already-downloaded archives.
- An archive that Nexus does not identify unambiguously (`NOT_FOUND` or `AMBIGUOUS`; from GitHub, LoversLab, ModDB or any other site) goes to the policy route `owner_supplied` when the policy lists it; otherwise it is excluded as before. See [Owner-supplied archives](#owner-supplied-archives).
- Bounded Nexus identity/facts lookups use the shared network budget; it never downloads mods or tools.
- Policies permitting Nexus Premium fetching are refused in this mode.
- Set `--runtime` for your target game (toolkit default: `1.7.104`).
- The launcher's **Automatic install (trial) / 自動安裝（試用）** page starts a downloads-only run with that default version, and at most five runs per Start through the capped automatic series ([launcher page](NEW-MODLIST-LAUNCHER.md#automatic-install-trial)); it is separate from Home's existing-list **Automatic update**.

## Fixed baseline

- Discovery and planning need only the [fixed baseline](TOOL-PROVISIONING.md#fixed-baseline): the pinned managed 7-Zip. Each use re-reads its manifest and pins, and a baseline that cannot be established is `TOOL_MISSING` (exit 3). No configured or PATH 7-Zip is tried, and nothing is downloaded or written.
- `provision_baseline` is the only pipeline route that creates baseline bytes. It runs under `fixed_baseline` (disabled; matching consent is still required). S0 checks run before setup, child launch, rollback and cleanup. Initial owner/modlist activity returns non-mutating `DEFER`. After setup, guard refusals retain state and the lock: safety-fact codes and `STOPPED` preserve their original exception; other guard Stops become `HARD_STOP`, retaining their original code and details. Retained-lock advice requires inspection and does not declare the run reusable. An unresolved toolchain lock blocks even read-only use; a bare forensic stage blocks new provisioning, not `PRESENT` confirmation or offline use. Bootstrap refusals use the existing `HARD_STOP` or `TOOL_MISSING` summary code without changing the launcher contract; private details retain the cause and cleanup record described in the [fixed-baseline contract](TOOL-PROVISIONING.md#fixed-baseline). There is no idle wait, repair or retry.
- S2b adds the separately versioned [supply-chain and per-volume/path gates](TOOL-PROVISIONING.md#supply-chain-and-path-admission) without rewriting the accepted baseline manifest. Its internal `toolchain.py` child scans downloaded code before execution and extracted code before publication; the existing standalone `modops.py ensure-tools` is not that route. Scan errors, unknowns and detections stop with a vendor/owner handoff, never an exclusion or policy change. Offline use also requires source/output scan receipts bound to the sidecar and current hashes. This does not enable `fixed_baseline` or establish runtime acceptance.

## Sealed selection and downstream cutover (S6a)

The owned run no longer authorizes acquisition from a legacy `plan-new-modlist`
`SELECTED` document. Its order is:

1. Read the parent-indexed S4 inputs and run the actual selector. Missing resource,
   runtime, rights or quality evidence remains unknown; no qualification is inferred
   from S3's conservative catalogue.
2. Bind the five predecessor lifecycle receipts, through `PLAN_SELECTED_UNSEALED`,
   to the actual indexed evidence and selected proposal.
3. Create a nested selected root owned and indexed by the parent run. Call S5's
   existing `validate`, `provision`, `seal` and `verify` actions under the existing
   mutation, activity, STOP and formal-save guards. No second sealing implementation
   or unindexed temporary authorization is used.
4. Project the exact selected variants, options, dependency order and source
   identities into the immutable install-plan shape. Bind the proposal, request,
   run, opaque trial identity, target baseline and S5 seal digest.
5. Require a fresh seal before and after every dependent stage: projection,
   acquisition, target ownership, install/probe, audit, localization and runtime.
   Claim the target install lock only after sealing and immediately before install.

`require_current_seal(stage)` verifies the current parent index, exact seal bytes,
S5 proof, policy/consent/formal-baseline bindings and run/trial identity. The owned
runtime guard remains authoritative after launch; an expected owned process is
not mistaken for unrelated owner activity. Cached contexts do not authorize work.
Acquisition/install enforce the same proof internally, before ordinary writers;
their CLI inputs include `--sealed-root` and `--seal-sha256`. Manifest and install
receipt bindings retain that digest. Drift refuses downstream work and attempts
guarded invalidation without a fallback writer; old evidence is retained.

Malformed selector refusals are hard failures, not `NOTHING_ELIGIBLE`. A
non-selected result must match the existing S4 selector's recomputed result.
Refusing ordinary report publication also does not erase an observed install
exit 5: the coordinator validates and bounds the retained rollback diagnostics
before writing them only to its precharged owned failure journal. This does not
restore seal authority, re-enable the ordinary writer, or permit replay.

Acquisition uses `automated_acquisition`; preselection capture/quarantine retain
their existing gates. `selected_tools` and `automated_acquisition` remain disabled,
with no policy, consent or amendment enablement. The shipped tool list and mapping
are empty, and current S3 observations do not provide qualified S4 evidence.
The current owned driver has no production producer for its indexed S4 input
descriptor; absent input ends as `NOTHING_ELIGIBLE` with private reason
`S4_EVIDENCE_UNAVAILABLE`. Synthetic descriptor injection does not establish that
production integration.
Consequently production evidence gaps stop before acquisition; synthetic positive
tests are not production qualification. A seal alone grants no generation, launch,
runtime acceptance or promotion.

S6a emits sealed plan projections as `modops.new-modlist-plan.v3`, acquisition
manifests as `modops.new-modlist-acquisition.v3`, and install receipts as
`modops.new-modlist-install.v3`. The legacy v1 planner, manifest and historical
v1/v2 receipts have only bounded historical/read-only audit compatibility, not
current seal authority, install, launch or retry eligibility.

Run-journal records follow the same split. The ownership claim and the command record carry the seal digest under new names,
`modops.autopilot-owned.v2` and `modops.autopilot-command.v2`; the claim is written only after the plan projection. A pre-S6a run (its
ownership claim `modops.autopilot-owned.v1` is the second outcome, its command records `modops.autopilot-command.v1`) still validates and
recovers read-only, and a v1 record can never satisfy a current seal check. A sealed projection that names a manual-route source is refused
with `PLAN_SEAL_MANUAL_SOURCE` at acquire and install, and `runtime-feedback` is a sealed stage like the runtime stages.

The launcher's **New modlist** legacy coordinator now ends after read-only planning,
retaining its plan and reports, and advises the owner to use the separate
**Full automatic** owned S4/S5 route. Preparing any historical acquire/install,
audit or localization stage refuses before an attempt, report, cache or target
write. New-list localization options cannot be silently transferred to the
automated route; S6b will define any new handoff. No legacy-plan-to-acquire
exception or fake seal is provided.

S6b's shared acquisition-spend ledger, quota/reset semantics, typed external-file
handoff and local-source re-entry are separate work, not features of this cutover.


## Target observation

- Do not change the target MO2 instance during a run, except its downloads folder.
- The supplied `--downloads` and MO2's configured download directory are excluded from the non-owned target observation when inside the target.
- MO2's `%BASE_DIR%` means its `base_directory` setting (the instance folder by default).
- A configured MO2 download folder lexically outside the target is not inspected or protected by autopilot.
- An ancestor of the target or a non-canonical spelling (`~<digit>`, device prefix, trailing dot/space or stream) refuses without probing an outside folder.
- SUBST, junction and `\\localhost` aliases remain an accepted residual.
- The run directory must still stay outside the supplied `--downloads`.
- Archives used by autopilot are copied and SHA256-bound in the run's quarantine.
- The target observation checks names and metadata, not file contents, at preflight, immediately before install dispatch and at closure.
- It does not establish byte equality.
- Its limit is **1,000,000 non-owned entries**; an entry or stage-time bound gives `CAP_REACHED` (exit 3), or HARD_STOP (exit 1) at final closure, which cannot be finalized as successful without completing that observation.
- Cap refusals retain their bound and limit in CLI output and guarded summaries, including pre-run reservation refusals; journaled refusals also retain them in the journal, closure and run-directory reports.

## Formal-save protection

- Formal-save protection chooses its baseline once at preflight.
- A toolkit with `private-evidence/` uses its project `FORMAL-SAVES.json`; an unknown lookup or unsafe entry fails closed, and the environment is never read for this choice.
- Without that folder (including a linked checkout or CI), it uses the fixed Windows RoamingAppData known-folder file `SkyrimModOps/FORMAL-SAVES.json`.
- A nonempty `MODOPS_FORMAL_SAVES_BASELINE` must resolve to that same file, never a different baseline.
- A missing file with the variable unset is `NOT_CONFIGURED`; an explicit missing baseline, an unreadable/invalid baseline or an unresolved known folder is HARD_STOP.
- Autopilot never creates or rebases a baseline.
- Preflight v2 and reports record source `checkout`, `known_folder`, `environment` or `none`; baseline paths stay inside the private run evidence.
- The launcher STOP is also resolved through Windows' LocalAppData known folder, never the `LOCALAPPDATA` environment variable.

## Trial INI seed

### What is seeded

- The trial INI seed uses the game's own `Skyrim_Default.ini`, copied byte-for-byte as `Skyrim.ini`, plus an empty `SkyrimCustom.ini` and, since S5a-PREFS, a byte copy of the owner's global My Games `SkyrimPrefs.ini` (read once and bounded at install).
- The run's listed `stages/<NNNNN>-install/ini-seed.json` (schema `modops.autopilot-ini-seed.v2`; v1 records, which left `SkyrimPrefs.ini` unseeded, stay readable) records source `game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini`, each copy's SHA256 and size; the receipt and audit must match that seed.
- **Skyrim.ini values (including language and display) are game defaults, not the owner's settings.**
- No `Skyrim.ini` or `SkyrimCustom.ini` values come from another profile or Documents INIs; only `SkyrimPrefs.ini` is a copy of the owner's Documents file.
- This deliberately differs from MO2's missing-INI default: `SkyrimCustom.ini` is already empty, so MO2 cannot copy global archive overrides into it.
- The container-layer result holds **only for the audited INI bytes**.

### When it is not seeded, and the observed launch

- An absent, unsafe, oversized, unreadable, malformed or incomplete default is not seeded.
- The report retains `TRIAL_INI_NOT_SEEDED:<reason>` with reason `ABSENT`, `NOT_PLAIN`, `TOO_LARGE`, `UNREADABLE`, `INI_UNREADABLE` or `LISTS_INCOMPLETE` for the game default, and `PREFS_ABSENT`, `PREFS_NOT_PLAIN`, `PREFS_TOO_LARGE`, `PREFS_UNREADABLE` or `PREFS_UNRESOLVED` for the global SkyrimPrefs.ini; it never synthesizes archive lists.
- Seeded or unseeded INI-binding disagreements hard-stop.
- **Owner decision 4 (the seed source), owner decision 2026-10-18:** the trial's `Skyrim.ini` seed is the game folder's `Skyrim_Default.ini`, as implemented (this also confirms the 2026-10-09 OQ8 reading). Enabling or disabling a code path is a separate decision.
- This seed can let BSA trials reach the incomplete-analysis terminal and therefore matters to the item-(e) observed launch (`--observed-launch`, enabled in the committed policy and needing the user's consent); the seed-source decision does not enable it.
- The observed launch binds Skyrim.ini and SkyrimCustom.ini to this seed before and after the launch: [the INI binding section of AUTOMATION-STATUS.md](AUTOMATION-STATUS.md#s5-observed-launch-precondition-trial-ini-binding).

## Pre-install conflicts

- Pre-install conflicts include shared installed paths and proper-prefix file/folder clashes.
- These use conservative casefold keys across both loose files and packed BSA members; they are not measured compatibility.
- Unpinned conflicting components are excluded as ties, an owner pin can keep one, and conflicting pins stop.
- Existing packed-member overlap checks are unchanged.
- Audit-driven `EXCLUDABLE` remains empty: there is no exclude/replan/reinstall loop or automatic crash exclusion.

## Terminals, reports and summaries

### Terminals

- Without `--observed-launch` it ends at best at `TRIAL_INSTALLED_AUDITED`: **automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed**.
- A launch-requested run never exits 0 (see [the observed launch](NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-enabled-in-the-policy)).
- A launch-requested run installs and audits, then starts the launch right away: it does not wait for you to stop using the keyboard or mouse (owner decision 2026-10-18). It still ends DEFER when an owner process or a guarded process is running (`RUNTIME_OWNER_ACTIVE`), Steam is not running (`STEAM_NOT_RUNNING`) or the session is locked (`RUNTIME_SESSION_LOCKED`): found before the run writes anything for the launch, that leaves no marker and nothing to restore; found by the producer just before the game starts, after the restore marker is written, the run also ends DEFER and then restores the dedicated instance from its snapshot; keyboard or mouse input during the roughly two minutes the game runs ends an otherwise clean run DEFER (`RUNTIME_OWNER_INTERFERED`). **Stop** ends the run as before. The result has no PASS meaning.
- Plugins or other incomplete analysis can instead end at `TRIAL_INSTALLED_AUDIT_INCOMPLETE` or `AUDIT_FINDINGS`.
- `REPORT.md` and `report.json` in the run directory bind its terminal closure.

### S6 terminals and the shared budget (S6b)

The lifecycle (`tools/autonomy.py`) knows six terminals, none with a successor inside its run: `NEEDS_OWNER_ACTION`, `DEFER`, `RATE_LIMITED`, `NOT_QUALIFIED`, `UNKNOWN` and `HARD_STOP`. Unknown is never zero, false or PASS. A fresh run requires new run and trial identities. It may follow `DEFER` or `NEEDS_OWNER_ACTION`; `RATE_LIMITED` requires the recorded provider reset; `NOT_QUALIFIED` or `UNKNOWN` requires changed evidence; `HARD_STOP` never permits continuation.

**One acquisition ledger per run, one cumulative series allowance.** The owned run creates `modops.acquisition-ledger.v2` at `<run>/work/acq-ledger/ledger.json` when selected-tool provisioning begins. Caps come from the bound policy through `policy_caps`, with `stage_seconds` from `stage_wall_seconds`. Without a predecessor, every ledger counter is seeded from prior `series_spent` (optional missing values mean zero). With a predecessor, every counter is carried unchanged, never re-seeded or reset; before run creation its caps and six mirrored totals must match the policy and supplied baseline. Old v1 reset semantics and mismatches refuse with `AUTOPILOT_SERIES_LEDGER_INVALID`. The six `LEDGER_SYNC` dimensions are `network_requests`, `nexus_requests`, `network_bytes`, `download_bytes`, `attempts` and `exclusions`. Current capture/resolution charges are absorbed once before recording the delta baseline. Only later child deltas are mirrored, exactly once even on error exits. Run counters remain current-run deltas; the next series total is prior spend plus those deltas.

Artifacts alone supplies series `disk_bytes`, including the archive-plus-cache-marker reservation before acquisition; mirroring child disk charges would count the same bytes twice. The launcher alone supplies series `stage_seconds` using the transfer UTC start and durable summary-file UTC end, identically for live and restored settlements. `Account` rounds fractions up, preserves exact seconds, and refuses missing/negative durations or checked-addition overflow without changing the total. Durable continuation/transfer records are closed v2; the launcher supplies all eight CLI counters, including zero extras. A predecessor ledger retains its subordinate disk/time guards, but neither counter is synced. Local copies are disk spend, not download spend; attempts and exclusions share the same cumulative policy allowance as the other dimensions.

The selected stage's listed `ledger-binding.json` binds series, policy digest, lowered caps, predecessor digest and initial ledger digest. Binding is checked before and after acquire; selected-tool actions use the ledger's per-charge file check. The same ledger goes to selected-tool `validate`, `provision`, `seal`, `verify` and acquire. Acquire receives `--budget-ledger`, `--budget-carried-from` and `--budget-ledger-sha256`; even a zero-spend replacement with the right predecessor fails the digest check. The child emits `acquisition_evidence.ledger` in `finally`, including when it raises. Afterward, autopilot requires unchanged series, caps, predecessor, policy and lowered caps, nondecreasing sequence and counters, and counters and stop equal to the child evidence. A missing ledger section is accepted only if the reloaded document is exactly unchanged from before dispatch. Any mismatch is `AUTOPILOT_SERIES_LEDGER_INVALID`.

`run_downloads(series_ledger=<predecessor ledger>)` refuses before writes until the predecessor's provider reset passes; missing reset never passes. Pinned and selected transfers also check and record the shared per-user provider stops inside ledger scopes. The exact record names, folder, override rules and retirement behavior are specified in [Acquisition budget, quota evidence and owner handoff](NEW-MODLIST-ACQUISITION.md#acquisition-budget-quota-evidence-and-the-owner-handoff-s6b). An unresolved folder, relative override or invalid provider is `ACQUIRE_PROVIDER_STOP_INVALID` before requests or `ACQUIRE_PROVIDER_STOP_UNRECORDED` on recording, both hard stops. Model-environment scrubbing never disables provider stops.

A rate limit in acquire (`ACQUIRE_RATE_LIMITED`, exit 4) or selected-tool transfer (`SELECTED_RATE_LIMITED`, after rollback disposition) ends as `RATE_LIMITED`, not plain `DEFER`. Budget, invalid-ledger and provider-stop failures retain their own hard-stop codes. The launcher mirrors the terminals in `AutopilotRun.cs` and `Core.cs`. None of this implies runtime acceptance.

The fresh-run CLI accepts `--series-ledger`, `--series-ledger-sha256` and `--series-ledger-series` only together, with all eight spend counters. The digest binds exact ledger file bytes, not only the document self-digest. The shared gate checks the canonical owned-run path, plain single-link files, policy, series, totals and standing stops before font staging, and rechecks before claiming the run. Recovery, marker inspection and observed launch cannot use this bridge.

The launcher retains a closed `modops.autopilot-continuation.v2` and publishes a `modops.autopilot-transfer.v2` before dispatch. They bind inputs, cumulative spend, stable series identity, preceding run/trial/terminal, exact ledger/index digests and any selected handoff. The transfer additionally binds the current trial label, so settlement after loss of launcher state does not invent an identity. Old or malformed documents are refusals, never a zero baseline. Valid `DEFER`, `NEEDS_OWNER_ACTION`, `RATE_LIMITED`, `NOT_QUALIFIED` and `UNKNOWN` outcomes carry accounting; `CanRetry` remains restricted to its existing DEFER cases. Nothing waits or starts automatically.

For `NOT_QUALIFIED`/`UNKNOWN`, the summary's `details.qualification_sha256` binds canonical UTF-8 JSON of the complete stored S4 request (`sort_keys=True`, separators `(",", ":")`, `ensure_ascii=False`). Retained review/discovery/release/scan dates remain unchanged in that digest; run IDs, trial IDs and newly generated timestamps are not added. The launcher passes only `--prior-qualification-sha256` from its validated predecessor. The child verifies its durable transfer before staging, then compares the current request at S4 before selection dispatch or ledger creation. Unchanged evidence ends with the same terminal and `EVIDENCE_UNCHANGED`; changed evidence still needs normal qualification. A null ledger can also carry `DEFER` or `NEEDS_OWNER_ACTION` when neither the settled run nor its predecessor chain opened one; `RATE_LIMITED` and any handoff require a ledger. If no acquisition index exists and no handoff is selected, settlement binds the validated ledger directly and records a null index digest; a present index must validate and match that exact ledger. No index is created during terminal handling.

An indexless reference may name an earlier series member only when the settled member has no ledger file; its ledger is revalidated and its index must still be absent. For an indexless CLI binding, the current launcher's v2 transfer must bind the same ledger reference, inputs and spend with no handoff. An absent, malformed or mismatched transfer refuses before staging.

`--owner-handoff-sha256` selects one exact indexed predecessor handoff for a fresh run and trial. It requires the complete ledger triplet and all eight counters, and conflicts with prior-qualification selection, recovery, marker inspection and observed launch. Invalid transfer/index/selection bindings refuse before font staging. The owner-file path, retained expectation, rights, pre-copy reservation and quarantine-only S4/S5 consumption are specified in [Fresh owner-file continuation](NEW-MODLIST-ACQUISITION.md#fresh-owner-file-continuation); merely placing a file in downloads is not typed re-entry authority.


### Summary contracts and series flags

- Optional `--report` (global or subcommand form) writes a new, redacted `modops.autopilot-summary.v2` outside protected roots; its plain parent must exist.
- A series member writes v3 and a launch-requested run v4 (the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states, while v2 and v3 always say `NOT_RUN`).
- Launcher series members use `modops.autopilot-summary.v3` instead (the same keys plus `counters`: exactly the four series counters for FINAL, null for every other phase).
- The four optional `--series-spent-network-requests`, `--series-spent-network-bytes`, `--series-spent-nexus-requests`, `--series-spent-disk-bytes` flags are all-or-none, canonical non-negative integers through 2^42.
- They subtract earlier spend from the policy loaded by this member; they can never widen a cap.
- Spent at or above a cap refuses after the summary guard, before the claim, with `CAP_REACHED` and limit 0.
- An existing run directory (even empty) with these flags refuses `AUTOPILOT_SERIES_SPENT_INVALID` before the summary guard.
- A flagged run uses run.json v2 with fixed `series_spent` and the unchanged marker; its private report adds `series_spent`.
- Without the flags, run.json v1, private report and summary v2 contracts remain unchanged.

### Status summaries

- It covers finalized runs, refusals after a successful preflight (including ownership setup and unfinalized closure), and readable existing/interrupted status with listed preflight evidence.
- Only this external summary may be added by status: the run, target, downloads and recorded protected roots stay unchanged.
- A status summary is guarded by the protected set recorded when that run started, not today's baseline folder or newly added save roots.
- Use the LocalAppData sibling layout below, never a newly protected location.
- `<run>/report.json` is a canonical-output alias only for a finalized fresh run, never a refusal/status summary.
- The closed v2 document is at most 4096 bytes and contains no paths.
- Consumers key on `(phase, code)`: phases are `FINAL`, `REFUSED`, `EXISTING`, `INTERRUPTED`; `terminal` is null for status, which uses `recorded_terminal`.
- Only `FINAL` has `finalized: true`.
- It also reports cap details, formal-save status and `formal_baseline_source`.

### No machine-readable result

- There is **no machine-readable result** for usage errors, unguarded early refusals (including disabled autonomy, preflight inspection failures and early STOP/activity), inspection-raised failures, a refused destination, summary write failure or a process interruption.
- See the log and `<run>/REPORT.md` if present; do not assume a missing summary means success.
- A `NOT_WRITTEN` warning preserves the invocation's code/exit.
- S6a's output contract is a fresh `<LocalAppData>/SkyrimModOps/autopilot/<run-id>.summary.json` and sibling `<run-id>` run directory, not the protected RoamingAppData baseline folder; the page uses this layout in both checkout and bundle mode.

## Retry, resume and locks

### `run_reusable`

- `run_reusable` alone never permits an automatic retry.
- In v2 it is true only for pre-journal DEFER/STOPPED when `--run` is absent or an empty plain directory, not for any safety failure, HARD_STOP, existing run or `AUTOPILOT_RUN_LOCKED`.
- Resolve the cause (close guarded tools or clear the requested STOP) before retrying; there is no earlier trial to audit.
- `AUTOPILOT_RUN_LOCKED` instead means another autopilot may be running this run: wait, or use a new empty `--run`.
- A v3 exhausted-series-budget refusal also marks the empty run reusable, but CAP_REACHED never triggers a retry.

### No resume, exit codes

- **There is no resume.**
- After DEFER or STOPPED, start a new run with both a new `--run` directory and a new `--trial` label.
- An interrupted run is final (`HARD_STOP_INTERRUPTED`); its persisted counters are lower bounds and its install probe is `NOT_RUN`.
- Inspect the trial profile, for example with `audit-new-trial`; no install is replayed.
- An existing marked run directory is read-only status (`AUTOPILOT_RUN_EXISTS`, exit 3, for a readable finished run; interrupted state exits 1).
- Earlier evidence and trial profiles are left as they are.
- Exit 0 means audited trial only (a launch-requested run never exits 0); 1 failure, 2 usage, 3 needs a person, 4 DEFER, and 5 rollback failure.
- An observed install exit 5 remains rollback failure even if binding its evidence or a later check refuses; no refused write is bypassed.

### Run claim and the install lock

- A present run claim cannot distinguish a live process from an interruption: if another autopilot process is still running that run, wait for it to finish; otherwise the run was interrupted and is final.
- The target lease is not acquired during bootstrap. An existing target lock is detected read-only, without creating or adopting it. An unqualified selection or seal refusal leaves the target unclaimed; a valid sealed projection is required before the ownership stage immediately preceding installation.
- An interrupted run or another installer may retain the target-relative `modops/new-installs/.install-new-modlist.lock`; autopilot never removes that retained lock.
- While it remains, new runs on the same target will DEFER with `AUTOPILOT_TARGET_LOCKED` until the user clears it after confirming no autopilot or installer is running.
- Status omits that lock advice when closure records its release.

## Supply gates (`autonomy-inspect`)

### Diagnostic command

- `python -B tools/modops.py autonomy-inspect --archive PATH [--nexus-mod N --nexus-file N] [--scan] [--json OUT]` inspects its own temporary quarantine copy and checks the original's hash before and after.
- This is **diagnostic only; not admission evidence**: identity and scan outcomes are reported separately, and inspection still runs.
- The last line is `INSPECT=PASS|EXCLUDE`; completed inspection exits 0 even for EXCLUDE, internal errors or changed original bytes exit 1, and usage errors exit 2 (never 3).
- JSON output must be a new file.
- No installation or consent change occurs.
- Optional Nexus identification uses public GraphQL; optional Defender scanning writes MpCmdRun.log, and PowerShell Add-Type can write temporary files.
- The diagnostic never deletes the original or deletes on a threat result.

### Admission gate

- The separate admission gate requires a marked, single-link quarantine copy, a matching recorded SHA256, a completed clean Defender scan and archive inspection, then re-hashes before returning.
- Unknown-hash Nexus copies stop at `IDENTIFIED_AWAITING_REBIND` without listing or extraction; S3 must bind the identified bytes through review → catalogue → re-plan before inspection.
- Nexus MD5 is **identity only**, not cryptographic integrity; the download transport was not observed.
- `fileSize` is recorded but not compared because its GraphQL unit is not established in the toolkit.
- Premium route permission is not Premium entitlement.
- Nexus retries still need S3's shared network-budget wrapper.

### What passes inspection

- Only allowlisted data extensions pass.
- Nested archives, BA2, FOMOD scripts and unsafe FOMOD destinations refuse, including extension-changing file renames and BSA destinations without a listed, inspected BSA source.
- Namespaced file/folder directives refuse because the installer does not model them.
- BSA/BA2 magic under another extension gives `DISGUISED_ARCHIVE`: ZIP member headers are checked within the listing limits; 7z/RAR checks only members already extracted for inspection, never extra members for this check.
- ZIP/7z/RAR use installer path/count/expansion/ratio limits (200,000 entries, 64 GiB expanded, ratio 1000; native runs 1800 seconds); at most 64 BSAs are indexed with a 96 MiB aggregate metadata budget.
- BSA indexing proves member names, not decoded payload safety.
- Defender's signature version must be present and unchanged; a scan is **not proof of safety**, and content beyond Defender's archive limits may not be scanned.
- Native, Papyrus and SWF code is excluded by default; a native-code source allowlist entry still gives `CODE_REVIEW_REQUIRED`, never automated PASS. The one exception is the font-library SWF files of a policy font row (exact path and SHA256, a byte proof of a closed tag list, the pinned tags of the amendment's item 5 for three named files, a non-launch run under the personal-use clause); the committed policy carries the main library's row since the owner-rule commit of 2026-10-20, and a changed byte, an extra SWF or a different fontconfig ends `FONT_ROW_MISMATCH` (HARD_STOP) after the install or at any localization stage.
- "No code" does not mean "no behaviour change": SPID/BOS/KID INIs, OAR JSON conditions, console batch TXT files and plugins attaching existing scripts can drive engines already installed.

### Rights and scope

- Gate PASS covers acquisition/personal installation only.
- Modification/translation is always UNKNOWN (prohibited downstream) in S2, even with an owner allowlist entry, except loose Interface translation tables in the automatic run's localization mode under the owner's personal-use clause (basis `OWNER_PERSONAL_USE`; a recorded `restricted` right still excludes them; see "Localization stages (G4a)"); redistribution is always excluded.
- The SPDX table lists **allowlistable licences**, not permission grants.
- Modification needs a later evidence-bearing owner allowlist schema bound to the exact release and affected files; current bare source entries grant nothing.
- S3 must also re-check the final FOMOD placement map before staging.
- Five autonomy paths are enabled in the committed policy (four on 2026-10-18, `localization_admission` on 2026-10-20) and run only after the user's consent, and runtime QA is not accepted (the first real observed launch, QS5, has not run).
- The launcher's **Automatic install (trial)** page ([launcher page](NEW-MODLIST-LAUNCHER.md#automatic-install-trial)) starts only while those paths are honoured.

## Owner-supplied archives

Owner decision 2026-10-18 (「開放GitHub 來源、各大網站的MOD都開放權限」) admits owner-supplied archives to the preselection inspection route. Content-hash identity and those existing inspection gates do not constitute S4 eligibility or an S5 seal. Selection and installation additionally require the sealed route above; unsupported manual sources have no automatic re-entry in S6a.

- **Route.** The policy lists `owner_supplied` in `acquisition.routes` (the committed policy does since 2026-10-18). Each archive directly in `--downloads` is first offered to the Nexus MD5 identification, with the same network budget as before. An archive that Nexus does not identify unambiguously (`NOT_FOUND` or `AMBIGUOUS`) becomes `OWNER_SUPPLIED`; an archive that Nexus identified but that fails later (`CAPTURE_INVALID`, `FILE_NOT_MAIN`, a name collision) stays excluded as before. Without the route in the policy the archive is excluded as an unidentified archive, exactly as before.
- **Identity is the SHA256 and nothing else.** The archive is hashed, copied into the run's quarantine and bound by that SHA256 into the plan before any extraction or installation (the gate compares the hash first; a changed byte stops with `HASH_MISMATCH` or `ARCHIVE_CHANGED`). Its candidate id is `owner.<first 16 hex of the SHA256>`, its name the archive's file name without the extension, its version the label `0.<first 12 hex>`, and its hash trust `content-hash`. This never claims authenticity, authorship or the integrity of a publisher's release.
- **The source is recorded, never followed.** If an MO2 download metadata file `<archive>.meta` sits next to the archive, its `[General]` keys `url` (a public https URL on a DNS host), `repository` (a short label) and `installationFile` (a plain file name) are read in that order of preference, strictly: a duplicate key, a malformed line, a control character, a path instead of a URL, a signed or credential-bearing URL, any of the three values that is present but unusable (the next key is never used instead) or an oversized file makes the whole file unusable; a value that is empty (MO2 writes one for what it does not know) is no claim and is skipped. Anything else is `SOURCE_UNVERIFIED`. No request is made for this route and the metadata is not fetched or resolved; its SHA256 is recorded in the intake row.
- **Gate.** Inspection, the extension allowlist, the Defender scan and every existing exclusion apply unchanged: a DLL, EXE, script or unscannable member inside the archive is still excluded (no native-code allowlist entry applies to this route), and so is every SWF or GFX file, except the font-library SWF files that a policy font row (`acquisition.font_swf_allowlist`) lists by exact path and SHA256 under the amendment's font item, in a non-launch run in which the personal-use clause holds. Rights: `acquire` and `install_personal` are allowed (the archive counts as downloaded by you for personal use); `modify_translate_private` stays UNKNOWN (no owner allowlist entry can grant it for this route); redistribution is never allowed.
- **Dependency basis `DEPENDENCIES_MASTERS_ONLY`.** There is no author-declared list, so only the plugin masters are checked: each master must be the base game, a plugin that another selected candidate installs in the Data root under the bound installer answers, or the candidate is excluded (`DEPENDENCIES_UNKNOWN`). Every other dependency is unknown and not verified. The same basis applies to a Nexus archive whose capture holds no requirement list at all; a list that is there but incomplete (another page, truncated, a count that differs, too many nodes) is not an absent list, so its dependencies stay unknown and the candidate is excluded (`DEPENDENCIES_UNKNOWN`). Such a candidate ranks below one with a declared list; where they conflict it is the one excluded (`RANKED_BELOW_DECLARED_DEPENDENCIES`), and equal ranks are still ties that only an owner pin resolves (`autopilot.conflict.owner.<16 hex>` pins a candidate).
- **Reports.** The report and the plan gaps name the route and the labels: `ROUTE_OWNER_SUPPLIED`, `SOURCE_UNVERIFIED` (when no usable source was named) and `DEPENDENCIES_MASTERS_ONLY`. No terminal and no PASS meaning changes.

### Private font library

The default local font row is `cht-university-base` (大學漢化). Original members are
kept, without modification, in the Windows Local AppData `SkyrimModOps/font-store`
folder, outside the checkout and launcher payload. They are never exported.

```powershell
python -B tools/modops.py font-store import --from "<original folder or archive>"
python -B tools/modops.py font-store list
python -B tools/modops.py font-store select <admitted-local-row-id>
python -B tools/modops.py font-store inspect --from "<candidate folder or archive>"
```

Import verifies the fontconfig and every SWF against the selected policy row,
preserves their exact bytes, and publishes the private library once. Unknown or
malformed selections refuse with `FONT_SELECTION_UNKNOWN`. The choice is a local setting;
it does not change policy or consent (a launcher control is deferred to S14).
Selection refuses `FONT_SELECTION_ACTIVE` while the configured dedicated instance's
installer lease exists or cannot be inspected. A run binds its selection at
preflight; a later change stops it with `FONT_SELECTION_CHANGED`, rather than
adopting the new row.
Inspection writes an **unadmitted proposal** for review, never a new admission.
A replacement row still requires a reviewed policy commit before selection.

Before a fresh dedicated-instance run whose admitted localization or launch trial
needs the library, the toolkit copies the selected private ZIP into that instance's
downloads folder. This is a pre-run owner-supplied-file action,
not a pipeline stage. The dedicated marker/path/program identity must pass; existing
run claims, installer leases and pending launch-restore markers refuse. The copy
holds the existing installer lease and uses Windows create-only publication.
Identical existing bytes return `FONT_STAGE_PRESENT`; differing bytes return
`FONT_STAGE_CONFLICT` without replacement. The normal pipeline then performs its
unchanged SHA256, quarantine, scan and font-admission checks via `owner_supplied`.
Pre-run staging refusals use the pipeline's same STOP/DEFER guidance and empty-run
reuse rules; if a requested summary cannot be safely written, the CLI warns that it
was not written.

## Localization stages (G4a)

Enabled in the committed policy since 2026-10-20 (the owner's personal-use clause is admitted), and run only after the user's consent for `localization_admission`; the committed policy carries the `localization_font` key (without it the first stage would end `FONT_SELECTION_MISSING` and produce no artifact); with a font selection and no qualified library a build ends `NOT_ADMITTED:FONT_NOT_QUALIFIED`; any artifact is `QUALITY_UNVERIFIED`. When the clause is admitted and consented, a run that is not a launch run adds four stages after a clean or incomplete audit and scrubs the model environment variables once at run start (`MODOPS_LLM_*`, `MODOPS_SYSTEM_ONE_URL` and `_DIR` are removed, `MODOPS_NO_MODEL_CONFIG=1`, `MODOPS_LOCAL_SETTINGS` kept). The `localization_admission` consent statement changed; a grant under the earlier text reads `CONSENT_STATEMENT_CHANGED`. The stages never install anything. When a localization stage saw the game (`localize-close` recorded `GAME_RUNNING`) and the owner is still active at the closure, the run ends `DEFER` with the code `LOCALIZE_OWNER_ACTIVE`, which the launcher does not retry; owner activity that appears only later keeps the usual retryable `NO_OBSERVATION_OWNER_ACTIVE`. Details: [TRIAL-LOCALIZATION.md](TRIAL-LOCALIZATION.md).
