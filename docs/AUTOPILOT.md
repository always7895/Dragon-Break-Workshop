# Autopilot and autonomy status

The downloads-only `autopilot` command and the autonomy layers around it (policy, consent, supply gates). Every code path here is **off** until the owner enables it in `config/autonomy-policy.json` and the installation user grants consent; no agent or CLI writes consent. The launcher's **Automatic install (trial)** page that starts these runs, its capped series and the observed launch are described in [the launcher page](NEW-MODLIST-LAUNCHER.md#automatic-install-trial). What exists in source, and what is still unqualified, is in [AUTOMATION-STATUS.md](AUTOMATION-STATUS.md).

## Policy, consent and bundle stamp

### Status command

- `python -B tools/modops.py autonomy-status [--json PATH]` reports the strict v2 policy, unsigned-HEAD amendment binding and installation consent without network access or running the pipeline.
- All five flags still ship disabled; the amendment hash is bound to the owner-approved AGENTS.md section (2026-10-08).
- The v2 policy requires scanning and shared request/byte caps across acquisition routes.

### Consent page

- The launcher's **Automation consent / 自動化同意** page displays Python's current statement texts and hashes, grant states and refusal reasons.
- Its zh-TW explanations are keyed to those hashes; the English text is authoritative.
- Only your **Save consent** click writes your choices to the RoamingAppData `SkyrimModOps/autonomy-consent.json`; **Withdraw all** clears all grants even if status or statements cannot be read.
- A stale statement is not pre-checked.
- The `autopilot` consent also covers `automated_review`.
- Saving consent does not enable a disabled code path.
- The owner approved the autonomy amendment on 2026-10-08; every code path still stays disabled until the owner enables it in the policy, and no agent or CLI writes consent.

### Build stamp and procedural limits

- Build-Launcher includes `config/autonomy-build.json` only when the committed policy and AGENTS.md amendment bind and the staged payload matches HEAD (the rules' known profile-name transform is checked against the clean checkout input).
- Otherwise an unbound build prints `autonomy: not bound (<reason>)` and ships no stamp.
- Bundles require a matching stamp to honour any path.
- The stamp records a build-time check, not authentication: a same-user process can forge the policy, consent and stamp together, or drop a stamp into the unpacked toolkit folder.
- Consent likewise is a procedural record, not a defence against a process with the user's write access.
- `amendment_bound` binds text in an unsigned HEAD commit, not authenticated owner identity.
- The exclusion ledger's checksum detects corruption, not authorship.

## Command

```text
python -B tools/modops.py autopilot --run <new-dir> --downloads <dir> --target-mo2 <dir> --trial <new-label> [--runtime <x.y.z>] [--report <path>]
```

- The command exists but stays **off until the owner enables `autopilot`, `automated_review` and `network_capture` in the policy and the user consents**; no command grants either.
- It works only from already-downloaded archives.
- Bounded Nexus identity/facts lookups use the shared network budget; it never downloads mods or tools.
- Policies permitting Nexus Premium fetching are refused in this mode.
- Set `--runtime` for your target game (toolkit default: `1.7.104`).
- The launcher's **Automatic install (trial) / 自動安裝（試用）** page starts a downloads-only run with that default version, and at most five runs per Start through the capped automatic series ([launcher page](NEW-MODLIST-LAUNCHER.md#automatic-install-trial)); it is separate from Home's existing-list **Automatic update**.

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
- **Owner decision 4 (the seed source) remains open; all code paths remain off.**
- This recommendation can let BSA trials reach the incomplete-analysis terminal and therefore matters to the item-(e) observed launch (`--observed-launch`, in source and off); enabling autopilot is not itself approval of the seed-source decision.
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
- A launch-requested run never exits 0 (see [the observed launch](NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-off)).
- Plugins or other incomplete analysis can instead end at `TRIAL_INSTALLED_AUDIT_INCOMPLETE` or `AUDIT_FINDINGS`.
- `REPORT.md` and `report.json` in the run directory bind its terminal closure.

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
- Native, Papyrus and SWF code is excluded by default; a native-code source allowlist entry still gives `CODE_REVIEW_REQUIRED`, never automated PASS.
- "No code" does not mean "no behaviour change": SPID/BOS/KID INIs, OAR JSON conditions, console batch TXT files and plugins attaching existing scripts can drive engines already installed.

### Rights and scope

- Gate PASS covers acquisition/personal installation only.
- Modification/translation is always UNKNOWN (prohibited downstream) in S2, even with an owner allowlist entry; redistribution is always excluded.
- The SPDX table lists **allowlistable licences**, not permission grants.
- Modification needs a later evidence-bearing owner allowlist schema bound to the exact release and affected files; current bare source entries grant nothing.
- S3 must also re-check the final FOMOD placement map before staging.
- All autonomy paths remain off until the owner enables them in the policy; runtime QA and localization admission are later slices.
- The launcher's **Automatic install (trial)** page ([launcher page](NEW-MODLIST-LAUNCHER.md#automatic-install-trial)) also remains off until enabled.
