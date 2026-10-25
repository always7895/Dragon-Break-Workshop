# Skyrim ModOps

Private tooling for the owner's Skyrim Special Edition modlist, run through Mod Organizer 2 (MO2): mod updates for the current game runtime, Traditional Chinese localization and runtime QA. It is not a release or an installation package.

[AGENTS.md](AGENTS.md) is the project contract (authority, roles, delivery rules). Procedures live in the project skills `.claude/skills/skyrim-mod-update` and `.claude/skills/skyrim-runtime-qa`.

## Quick start

- **Launcher.** `tools\Launcher\bin\SkyrimModOps.exe` is the whole toolkit in one window, Traditional Chinese or English:
  - the full automatic update, which resumes by itself after manual downloads or a deferral;
  - a [fresh-list workflow](docs/NEW-MODLIST-LAUNCHER.md) from hardware detection to an audited isolated trial, with explicit stops and resume;
  - the other commands, runtime QA, machine settings (detected on first run) and the text model (local servers detected; cloud providers with your own key, stored with Windows DPAPI; the choice goes to `%APPDATA%\SkyrimModOps\model.json`).
  - Build it with `tools\Launcher\Build-Launcher.ps1` (the C# compiler that ships with Windows). Outside a checkout it carries its own copy of the toolkit and downloads a pinned, SHA256-checked Python when none is installed.
- **Command line.** `python tools/modops.py auto` does everything in one command: it detects the hardware, checks the display settings, lists the Nexus and GitHub updates and runs `update-cycle` on them. Run it again to resume after a manual step; `open-downloads` opens the Nexus pages of the files it waits for. `python tools/modops.py next` prints the one next command of a cycle and `python tools/modops.py status` its state.
- **Settings.** Machine folders (MO2 root, game Data, backup folder, the xor 1.2 System-One folder and its loopback URL) come from environment variables or the untracked `config/local-settings.json` (template `config/local-settings.example.json`). Owner decisions (FOMOD answers, keep-disabled mods, preserved config keys, generators, performance baseline, stage order) are data in `config/modops-rules.json`.

## Documentation

| Document | Covers |
|---|---|
| [Automation coverage](docs/AUTOMATION-STATUS.md) | What automation exists in source and what is still unqualified |
| [Autopilot](docs/AUTOPILOT.md) | The downloads-only `autopilot` command, policy and consent status, supply gates |
| [Launcher: fresh trial](docs/NEW-MODLIST-LAUNCHER.md) | The New modlist and Automatic install (trial) pages, the observed launch and its Restore |
| [Mod source policy](docs/MOD-SOURCE-POLICY.md) | Which sources may supply candidates, and the shared admission gates |
| [Adaptive best-available policy](docs/development/adaptive-best-available-policy.md) | Comparison order and the assessment before a replacement |
| [Dedicated-instance exemption](docs/development/dedicated-instance-exemption.md) | Exemption rule v1 for the dedicated MO2 instance (hash-bound; edit only by owner decision) |
| [Planner](docs/NEW-MODLIST-PLANNER.md) | `plan-new-modlist` input contract |
| [Acquisition](docs/NEW-MODLIST-ACQUISITION.md) | `acquire-new-modlist` |
| [Installation](docs/NEW-MODLIST-INSTALL.md) | `install-new-modlist` into a disposable trial profile |
| [Audit](docs/NEW-MODLIST-AUDIT.md) | `audit-new-trial` |
| [Trial localization](docs/TRIAL-LOCALIZATION.md) | Receipt-bound Traditional Chinese overlays for a trial |
| [Tool provisioning](docs/TOOL-PROVISIONING.md) | `ensure-tools` and the bounded 7-Zip bootstrap |
| [Packed translation files](docs/ZHTW-PACKED.md) | `zhtw-check --packed` and `zhtw-queue --packed` for the existing modlist |

## Commands

| Command | Use |
|---|---|
| `python tools/modops.py auto` | Existing-list update and resume; see Quick start |
| `python tools/modops.py update-cycle` / `next` / `status` | Guarded update stages, rollback and resume; `next` prints the next command |
| `python tools/modops.py hardware` / `settings-check` | Detect hardware/display and compare effective frame-cap settings |
| `python tools/modops.py catalog-export` / `catalog-enrich` / `plan-modlist` | Rebuild an existing catalogue; resolve file/version/texture variants and optionally write verified Nexus ids with `--write-meta` |
| `python tools/modops.py plan-new-modlist` | [Fresh-list planning](docs/NEW-MODLIST-PLANNER.md): no acquisition/install permission or production catalogue |
| `python tools/modops.py acquire-new-modlist` | [Exact-plan acquisition](docs/NEW-MODLIST-ACQUISITION.md): check by default; `--execute` verifies cache bytes; missing entitlement/manual sources remain human actions |
| `python tools/modops.py install-new-modlist` | [Disposable-trial installation](docs/NEW-MODLIST-INSTALL.md): explicit FOMOD answers, no adoption/replacement/save writes; not runtime readiness |
| `python tools/modops.py audit-new-trial` | [Read-only audit](docs/NEW-MODLIST-AUDIT.md): reports integrity/overlaps; no conflict-resolution or write authority |
| `python tools/modops.py skse-scan` / `plugins-check` | Predict loader refusal; find missing/late masters and plugin-list gaps |
| `python tools/modops.py route-state --data <launcher data folder> --json <new file>` | Read-only SKSE-log equality fact for one autopilot launch folder; authorizes nothing |
| `python tools/modops.py mod-check <Nexus URL or id>` | Requirements, runtime notes, rule verdict and a `--list-out` update list |
| `python tools/modops.py nexus-check` / `github-check` | Available updates; unambiguous entries may become `--list-out` |
| `python tools/modops.py ensure-tools` | [Pinned 7-Zip provisioning](docs/TOOL-PROVISIONING.md), Windows only; `MODOPS_7Z_ROOT` chooses its private root |
| `python tools/modops.py install` / `install-list` / `fetch-github` | Guarded install/rollback and digest-verified GitHub assets; dry-runs never bootstrap tools |
| `python tools/modops.py overrides` / `retranslate` | Find stale overlays; rebuild plugin text against the updated source |
| `python tools/modops.py reconcile` / `carry-over` / `config-merge` / `overlay-sync` | Reconcile profile state, old-only files, tuned config and zh-TW overlays |
| `python tools/modops.py zhtw-check` / `zhtw-queue` / `zhtw-translate` | Queue/validate translations; optional [packed text](docs/ZHTW-PACKED.md) |
| `python tools/modops.py generate` | Guarded MO2 Pandora/PGPatcher generation, verification and rollback |
| `python tools/modops.py qa-verdict` / `crash-triage` / `ini-effective` | Code-based runtime verdict, crash attribution and effective INI values |
| `python tools/modops.py profile-sync` / `cleanup-mods` | Sync only after matching QA PASS; delete only unreferenced replaced folders |
| `python tools/modops.py snapshot` / `restore` | SHA256-bound profile/INI/mod backup and verified restore |
| `python tools/modops.py backup-local` / `restore-local` | Incremental SHA256-verified/pruned local-mod mirror; `--verify` re-hashes; restore into the rebuilt MO2 instance |
| `scripts/runtime/Invoke-QaLaunch.ps1` | Observed launch, protected saves, dialogs/logs/pilot and `qa-verdict` |
| `scripts/runtime/qa_pilot.py` | Pre-authored, owner-idle scenario driving through the System-One client |

## Repository layout

| Path | Contents |
|---|---|
| `tools/modops.py` | Standard-library CLI; `--report` stage evidence |
| `tools/nexus_mcp.py` | Read-only Nexus stdio MCP: requirements/files/update chains/archive identity/pending downloads |
| `tools/chatgpt_review.py` | Browser fallback review; route restrictions in the exact-review skill |
| `tools/system_one.py`, `tools/system_one_client.py` | Calibration/binding; only the client contacts the loopback sidecar |
| `tools/autopilot.py`, `tools/autonomy*.py`, `tools/trial_qa_native.py` | Consent/policy-gated trial pipeline; [contract](docs/AUTOPILOT.md) |
| `tools/Launcher/` | Windows C# launcher, bundled toolkit, build and non-UI checks |
| `scripts/runtime/` | MO2/game launch, owned-window capture/input, VFS probes, scenarios and frame-time collection |
| `scripts/development/` | Bounded-native runner/checks, CI test runner, Defender scan |
| `scripts/` | Privacy checking, public export and their checks |
| `config/` | Rules, local-settings template, catalogue and bound autonomy policy |
| `tests/` | Synthetic `test_modops*.py`, `mo2fixture.py` |
| `docs/` | Operator/artifact contracts indexed above |
| `release/public/` | Public README/LICENSE export inputs; not the private agent contract |
| `.github/` | runner21 CI; weekly pinned-action dependency updates |
| `AGENTS.md`, `CLAUDE.md`, `.mcp.json` | Contract, Claude import/mapping, GitHub/Nexus MCP registration |
| `.claude/skills/` | On-demand maintenance, exact review, runtime QA and mod-update procedures |

## Build and test

Canonical test commands and CI/delivery gates: [AGENTS.md, Build and test](AGENTS.md#build-and-test). Build the launcher with `tools/Launcher/Build-Launcher.ps1`.

## Automatic install (trial) and the observed launch

Since 2026-10-18 (owner delegation, QS4) the committed `config/autonomy-policy.json` enables `autopilot`, `automated_review`, `network_capture` and `observed_launch` and binds exemption rule v1; since 2026-10-20 it also enables `localization_admission` and the personal-use translation right. A path runs only after the installation user grants the matching consent on the launcher's consent page; no agent or CLI writes consent. There is no runtime acceptance: the first real observed launch (QS5) has not run. The commands, flags and exit codes are in [docs/AUTOPILOT.md](docs/AUTOPILOT.md), the page in [docs/NEW-MODLIST-LAUNCHER.md](docs/NEW-MODLIST-LAUNCHER.md#automatic-install-trial), and what exists in source in [docs/AUTOMATION-STATUS.md](docs/AUTOMATION-STATUS.md).

- **Command.** `python -B tools/modops.py autopilot --run <new-dir> --downloads <dir> --target-mo2 <dir> --trial <new-label> [--runtime <x.y.z>] [--report <path>]` works only from already-downloaded archives and never downloads mods or tools. An archive that Nexus does not identify (from GitHub, LoversLab, ModDB or any other site) is used through the policy route `owner_supplied`: it is identified by its SHA256 alone, the MO2 `.meta` file next to it only names its source (parsed strictly, never followed, no request), and its dependencies are checked by the plugin masters only (`DEPENDENCIES_MASTERS_ONLY`, ranked below a declared list). Inspection, the extension allowlist, the Defender scan and the rights rules are unchanged: a DLL, EXE or script inside it is still excluded, modification and translation stay unknown, redistribution never. `python -B tools/modops.py autonomy-status [--json PATH]` reports the policy and the consent without network access.
- **Result.** Without `--observed-launch` a run ends at best at `TRIAL_INSTALLED_AUDITED`: **automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed**. Exit 0 means an audited trial only (a launch-requested run never exits 0); 1 is failure, 2 usage, 3 needs a person, 4 DEFER and 5 rollback failure. There is no resume: after DEFER or STOPPED start a new run with a new `--run` directory and a new `--trial` label; an interrupted run is final (`HARD_STOP_INTERRUPTED`).
- **Qualification.** The launcher's **Automatic install (trial)** page was built and checked by synthetic non-UI tests and static pins only. It has not been exercised in a running launcher or against a real MO2 instance in this slice; there is no runtime QA or owner acceptance. Localization is not part of this page's launch run: a run that is not a launch run may add the localization stages once the user has consented to `localization_admission`; the committed policy carries `localization_font` and the font row `cht-university-base`, a consented run translates through the loopback sidecar and builds only when the winning fontconfig matches the row (without the row's library, or with incomplete coverage, the build ends `NOT_ADMITTED:FONT_NOT_QUALIFIED`; with the row's SWF installed, a different winning fontconfig or a changed byte is the HARD_STOP `FONT_ROW_MISMATCH`), and the artifact stays isolated and `QUALITY_UNVERIFIED` with no runtime acceptance. A grant given under the earlier statement reads `CONSENT_STATEMENT_CHANGED` and must be renewed, and the font library enters a trial only as an owner-made archive of the CHT folder placed in the downloads folder (route `owner_supplied`). There is no runtime QA: the optional observed launch below is one launch for code signals only.
- **Start.** Start stays disabled until `autopilot`, `automated_review` and `network_capture` are all honoured (the reason codes `CODE_PATH_DISABLED`, `CONSENT_*` and `BUNDLE_*` are shown); the page never writes policy or consent. The target is Settings' MO2 root; a run adds a new disposable `-nm-` trial profile and new `-nm-` mod folders, with its installer records under `modops/new-installs`; autopilot leaves existing profiles, mods and saves unchanged, but MO2 itself may later add the new, unticked folders to other profiles' mod lists. Do not use MO2 or Skyrim until the run ends.
- **Fresh runs, no automatic retry.** Each Start runs once; DEFER ends visibly, with no idle-wait timer or automatic dispatch. Every stage report is checked against explicit per-stage diagnostics and per-row causal-code contracts (`COMMAND_STAGE_DIAGNOSTICS`, `COMMAND_ROW_CAUSAL`, `command_report_problem`); an unlisted code is HARD_STOP `AUTOPILOT_OUTCOME_UNLISTED`, with safety facts and rollback failure retaining precedence. Owner/modlist activity before every mutation, launch and rollback returns a non-mutating DEFER; a later new run revalidates inputs and protections.
- **Budget.** Before a budget-carrying Start, `<data>\autopilot\transfer.json` durably binds the run, target, downloads and cumulative spend. Settlement uses the run's own validated summary once: only DEFER `NO_OBSERVATION_OWNER_ACTIVE` or `TOOLS_RUNNING`, valid v3 FINAL counters or REFUSED/reusable evidence, formal saves PASS/NOT_CONFIGURED and no alarm carries spend into `continuation.json` for the same target/downloads. Counters cover requests, bytes, Nexus requests, disk reservations, download bytes, attempts, exclusions and elapsed run seconds. Settlement uses the summary's bounded last-write time, not time spent waiting to settle. An unresolved run keeps the transfer and refuses the next Start; a malformed or contradictory continuation is `CONTINUATION_INVALID`, keeps both files and refuses Start. A resolved non-carrying outcome or explicit Stop/Cancel drops the budget; closing the launcher alone never resets it.
- **Machine objective.** The read-only `hardware-inventory` command records the machine fingerprint and default `frame_budget_ms = 1000 / primary display refresh rate`; T6 p95 must meet it without crash/regression, and an optional pin may only tighten it. Unknown/ambiguous facts never qualify a plan. [Inventory and objective contract](docs/NEW-MODLIST-PLANNER.md#hardware-inventory-and-default-objective).
- **Stop and close.** Any Stop button only writes the `autopilot.stop` request and never kills the job. Closing an owned run asks Yes/No (No default); Yes requests Stop first, then kills the job, and an in-stage interruption is final `HARD_STOP_INTERRUPTED`. The page never deletes or offers to clear the target MO2 install lock; remove `<target>/modops/new-installs/.install-new-modlist.lock` by hand only after confirming no autopilot, installer or other launcher window uses that instance.
- **After a launcher crash.** A lifetime `Local\SkyrimModOps.Launcher` mutex refuses a second window. A replacement window blocks other starts while the orphan process lives. After manually checking that no autopilot is running, click **I have checked: no autopilot is running** and confirm: this clears only the launcher's record (`autopilot_run` in RoamingAppData `SkyrimModOps/launcher.json`), never the stop file, target files or install lock.
- **Result display.** For a restored orphan the page says "the launcher was closed during this run; the result comes from its summary", or, without a valid summary, "the run ended while the launcher was closed; no machine-readable result; see REPORT.md". `NOT_CONFIGURED` formal-save status means saves were **not checked**, `UNVERIFIED` means not verified, never protected.

**Observed launch (single run; source only, enabled in the policy).**

- **Scope:** manual and legacy paths unchanged; automated mode in the marked dedicated MO2 instance only, under exemption rule v1 (SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6) and (e)-only NEEDS_HUMAN, that is, a NEEDS_HUMAN audit goes on to the launch only when every human finding is one of the seven (e) incomplete-analysis classes.
- **Enabled, consent needed.** The policy path `observed_launch` is true (2026-10-18, owner delegation, QS4) and rule v1 is bound; the launch runs only after the user's consent and needs `autopilot_mo2_root` and a marked dedicated MO2 instance. Marking the dedicated instance, writing the consent, enabling or disabling a policy code path and starting Restore belong to the owner. The first real observed launch (QS5) has not run.
- **Qualification.** These launcher features were built and checked by synthetic non-UI tests and static pins only and have not been exercised in a running launcher or against a real MO2.
- **Run.** The checkbox **Observed launch (code signals only)** starts ONE run (`autopilot ... --observed-launch`) in the dedicated instance instead of Settings' MO2 root: never a series, never retried.
- **Result.** Its v4 summary (the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states, while v2 and v3 always say `NOT_RUN`) ends at `TRIAL_CODE_SIGNALS_ONLY` (exit 3) only when the game process stayed up for the observation window with no exit, crash log, crash dump or dialog (the main menu is not verified, no screenshots are taken): not PASS, not runtime QA, not FINAL_ACCEPT.
- **Seeded INIs.** The trial's `Skyrim.ini` is the game's own `Skyrim_Default.ini` and `SkyrimCustom.ini` is empty; since S5a-PREFS `SkyrimPrefs.ini` is a byte copy of the owner's global My Games `SkyrimPrefs.ini`. The observed launch requires Skyrim.ini and SkyrimCustom.ini to equal the seed byte for byte before the launch and, after it, to be the seed or exactly MO2's measured launch rewrite (`seed_ini_launch_problem`, `after_launch=True`); any other change fails. Owner decision 4 (owner decision, 2026-10-18): this `Skyrim_Default.ini` is the seed source ([details](docs/AUTOPILOT.md#trial-ini-seed)).
- **Restore (owner only).** An interrupted or blocked launch leaves `launch-restore-pending.json` in the instance; only the owner presses **Restore the dedicated MO2 instance after an interrupted launch**, which runs `python tools/modops.py autopilot --recover-launch <dead run dir> --out <new folder>`.
- **Closing the launcher during a launch.** A confirmed close kills MO2 and Skyrim and leaves the dedicated MO2 instance blocked until you press Restore, but only when this launcher window owns the launch (a restored or unknown-ownership session neither kills nor adopts the runtime, which may continue, and Restore refuses while it runs); if only the launcher process is killed the launch may continue in the background and Restore refuses until it has ended; a Windows shutdown, a PC crash or a killed Python process leaves an interrupted run that needs Restore.
- Settings, results, alarm and Restore in detail: [launcher page](docs/NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-enabled-in-the-policy).

## Mod sources and delivery

Candidates may come from any community or author. [The source policy](docs/MOD-SOURCE-POLICY.md) keeps eligibility separate from provenance, permission, compatibility and safety checks.

The full pre-renewal state (Go supervisor, contracts, receipts) is tagged `archive/pre-renewal-20260925`. Public delivery: `python -B scripts/export_public.py --out <empty dir> --forbid-owner <owner> --forbid-repository <owner/repo>` builds the allow-listed snapshot (public README and LICENSE from `release/public/`) and runs the privacy gate and the tests on it.
