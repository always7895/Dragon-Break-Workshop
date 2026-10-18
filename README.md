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
| [Candidate discovery](docs/CANDIDATE-DISCOVERY.md) | `discover-candidates`: public Nexus and GitHub discovery and tracking |
| [Candidate intake](docs/CANDIDATE-INTAKE.md) | `candidate-intake`: saved observations into an unreviewed catalogue |
| [Author-source research](docs/CANDIDATE-RESEARCH.md) | `research-candidates`: exact public author text bound to catalogue rows |
| [Candidate review](docs/CANDIDATE-REVIEW.md) | `prepare-candidate-review` and `review-candidates` |
| [Candidate composition](docs/CANDIDATE-COMPOSITION.md) | `compose-candidates`: exact rows from two catalogues |
| [Candidate lifecycle](docs/CANDIDATE-LIFECYCLE.md) | `plan-candidate-lifecycle`: replacement proposals from declared selections |
| [Planner](docs/NEW-MODLIST-PLANNER.md) | `plan-new-modlist` input contract |
| [Acquisition](docs/NEW-MODLIST-ACQUISITION.md) | `acquire-new-modlist` |
| [Installation](docs/NEW-MODLIST-INSTALL.md) | `install-new-modlist` into a disposable trial profile |
| [Audit](docs/NEW-MODLIST-AUDIT.md) | `audit-new-trial` |
| [Winning inputs](docs/TRIAL-WINNING-INPUTS.md) | `materialize-trial-inputs`: private copies of the winning generator inputs |
| [Trial localization](docs/TRIAL-LOCALIZATION.md) | Receipt-bound Traditional Chinese overlays for a trial |
| [Semantic patches](docs/SEMANTIC-OVERRIDE-PATCHES.md) | `patch-trial-overrides`: explicit source-bound WRLD forwarding |
| [Generation execution](docs/GENERATION-EXECUTION.md) | Scoped native generator candidates |
| [Generated-artifact admission](docs/GENERATED-ARTIFACT-ADMISSION.md) | `admit-generated-artifact`: reviewed outputs into a separate trial |
| [Trial feedback](docs/TRIAL-FEEDBACK.md) | `trial-feedback`, `inspect-trial-feedback`, `observe-trial-feedback` |
| [Tool provisioning](docs/TOOL-PROVISIONING.md) | `ensure-tools` and the bounded 7-Zip bootstrap |
| [Packed translation files](docs/ZHTW-PACKED.md) | `zhtw-check --packed` and `zhtw-queue --packed` for the existing modlist |

## Commands

| Command | Use |
|---|---|
| `python tools/modops.py auto` | The whole update in one command (see Quick start) |
| `python tools/modops.py update-cycle` / `next` / `status` | Run a whole update (install, reconcile, carry-over, config merge, overlays, zh-TW, generators, runtime QA, profile sync, cleanup) with gating, rollback and resume; `next` prints the one next command |
| `python tools/modops.py hardware` / `settings-check` | Detect GPU/VRAM, CPU, RAM and display; derive the planning tier and frame cap; compare the effective SSE Display Tweaks settings |
| `python tools/modops.py catalog-export` / `catalog-enrich` / `plan-modlist` | Export the modlist as a catalog, resolve Nexus files (upload time, file id, version) and 1K/2K/4K variants, identify local mods by their Nexus archive name, record the ids in meta.ini (`--write-meta`), plan a download list for a hardware tier |
| `python tools/modops.py plan-new-modlist` | Choose a **new** modlist from a reviewed candidate catalogue, a request and hardware budgets, with reasons for every choice and the stages still open. It only plans: no download or install is authorized and no reviewed production catalogue exists yet. Complete semantic conflict resolution and full-list runtime qualification remain unfinished. [Input contract](docs/NEW-MODLIST-PLANNER.md) |
| `python tools/modops.py acquire-new-modlist` | Re-verify a plan against its exact inputs, then check (default) or, with `--execute`, fetch its archives into a dedicated cache, each bound to its expected SHA256 (local copies first, then reviewed https URLs, GitHub release assets or, for a Premium account only, the Nexus API). Manual sources and missing entitlements stay human actions. It installs nothing. [Contract](docs/NEW-MODLIST-ACQUISITION.md) |
| `python tools/modops.py install-new-modlist` | Re-verify a `COMPLETE` manifest, its plan and every cached archive, then check (default) or, with `--execute`, install into new plan-scoped mod folders and a new disposable trial profile (local saves and settings) of a named MO2 instance. It uses only the plan's explicit FOMOD answers, checks paths, SKSE DLLs and plugin masters, never replaces an existing folder or touches saves, and takes back its own folders on failure. Not runtime-ready: conflicts, generators, zh-TW and runtime QA follow. [Contract](docs/NEW-MODLIST-INSTALL.md) |
| `python tools/modops.py audit-new-trial` | Read-only audit of one installed trial (receipt, journal, every installed byte, the profile as MO2 left it, loose-file overlaps by MO2 priority). Differing overlaps, archives and plugin records stay open for a person; it writes only its report and authorizes nothing. [Contract](docs/NEW-MODLIST-AUDIT.md) |
| `python tools/modops.py skse-scan` | Predict which SKSE plugin DLLs the loader refuses on the installed runtime |
| `python tools/modops.py mod-check <Nexus URL or id>` | Before installing a mod: its requirements in the QA profile, game-1.7 notes, the owner's rules, a verdict and a recommendation (QA profile or trial profile) from fixed rules; `--list-out` writes the download list `update-cycle` installs from |
| `python tools/modops.py nexus-check` / `github-check` | List newer Nexus files through the public API, and newer GitHub releases of mods installed from GitHub; `--list-out` writes the unambiguous ones as a download list |
| `python tools/modops.py ensure-tools` | Verify the configured 7-Zip or bootstrap its pinned official portable build for archive extraction; Windows only. `MODOPS_7Z_ROOT` chooses the managed root. [Provisioning contract](docs/TOOL-PROVISIONING.md) |
| `python tools/modops.py install` / `install-list` / `fetch-github` | Install archives into MO2 with fail-closed FOMOD selection, an SKSE gate and rollback; fetch digest-verified GitHub release assets. Missing 7-Zip is privately bootstrapped only when extraction is actually applied; dry-runs do not download tools |
| `python tools/modops.py plugins-check` | Find missing or late masters and plugins missing from `plugins.txt` |
| `python tools/modops.py overrides` / `retranslate` | Find stale overlay files after an update; rebuild a translated plugin on the new version, keeping only its text |
| `python tools/modops.py reconcile` / `carry-over` / `config-merge` / `overlay-sync` | After an install: enabled state, executables and LOD order; old-only files; owner-tuned config values; stale zh-TW overlays |
| `python tools/modops.py zhtw-check` / `zhtw-queue` / `zhtw-translate` | Report untranslated strings; queue them, translate with a local model and import only validated rows; `--packed` adds mod BSA text ([packed files](docs/ZHTW-PACKED.md)) |
| `python tools/modops.py generate` | Rerun Pandora or PGPatcher through MO2, verify the output and roll back on failure |
| `python tools/modops.py qa-verdict` / `crash-triage` / `ini-effective` | Deterministic runtime verdict (with frame times); name the mod behind a crash; show the INI value the game sees |
| `python tools/modops.py profile-sync` / `cleanup-mods` | Copy QA lists to the formal profile after a QA PASS; delete replaced mod folders nothing references |
| `python tools/modops.py snapshot` / `restore` | Copy profile lists, `ModOrganizer.ini` or mod files with a SHA256 manifest; restore only after the copies verify |
| `python tools/modops.py backup-local` / `restore-local` | Mirror the enabled local and translation mods (the ones no download brings back) to the `backup_dir` of `config/local-settings.json`: incremental, SHA256-verified, pruned to the current set; `--verify` re-hashes it; `restore-local` copies them back into an MO2 instance (a rebuild with `plan-modlist`) |
| `scripts/runtime/Invoke-QaLaunch.ps1` | One observed game launch: dialogs, SKSE logs, crash logs, pilot scenarios, formal-save check, then `qa-verdict` |
| `scripts/runtime/qa_pilot.py` | Drive the game from a pre-authored scenario with the xor 1.2 System-One sidecar (`tools/system_one_client.py`), only after the owner has been idle |

## Repository layout

| Path | Contents |
|---|---|
| `tools/modops.py` | Modlist CLI (Python standard library only) with the commands listed under Commands; every command can write a `--report` stage report |
| `tools/nexus_mcp.py` | Read-only Nexus MCP server (stdio, standard library): mod search, requirements, files, the author's update chain of a file, archive identification by MD5, and the downloads the open `auto` cycle waits for. `.mcp.json` registers it as `nexus` next to the GitHub MCP server `github` |
| `tools/chatgpt_review.py` | Code review by ChatGPT in the browser (standard library), the fallback review route: sends the exact bytes of a diff file through the owner's local chatgpt-web-mcp server; `python tools/chatgpt_review.py review <diff>` |
| `tools/system_one.py`, `tools/system_one_client.py` | System-One calibration schema, evaluator and binding check; the client is the only code that talks to the xor 1.2 sidecar's loopback llama-server |
| `tools/autopilot.py`, `tools/autonomy*.py`, `tools/trial_qa_native.py` and the other pipeline modules | The automatic pipeline (`modops.py autopilot`, the launcher's "Full automatic"): run engine and stage tables, policy and consent layers, supply chain, and the observed-launch session owner. Enabled in the committed policy since 2026-10-18 (owner delegation, QS4) and run only after the user's consent; `localization_admission` stays off (see `docs/AUTONOMY-AMENDMENT.md`) |
| `tools/Launcher/` | Windows launcher (C#, the compiler that ships with Windows): `Build-Launcher.ps1` embeds the toolkit into `bin/SkyrimModOps.exe`, `Test-Launcher.ps1` tests its non-UI logic |
| `tools/GenerationHost/` | The original managed host console project of native generation, a distinct producer ([Generation execution](docs/GENERATION-EXECUTION.md)) |
| `scripts/runtime/` | MO2/Skyrim QA: `SkyrimQa.ps1` (library), `Invoke-QaLaunch.ps1` (observed launch), `Capture-QaWindow.ps1` (bounded game-window capture), `Start-QaFrameCapture.ps1` (PresentMon frame-time capture), `Invoke-Mo2Tool.ps1` (runs one MO2 executable such as a generator through MO2), `Probe-Mo2Vfs.ps1` (read-only file hashes inside MO2's virtual file system), `qa_keys.py` (manual key sequence and screenshot), `qa_pilot.py` + `scenarios/` (System-One scenario driver), `qa_vision.py` (visual verdicts) |
| `scripts/development/` | `Bounded-Native.ps1` (bounded native runner) with `Test-Bounded-Native.ps1` (its test), `run_tests_parallel.py` (the parallel test runner of CI's suite step), `Defender-Scan.ps1` (on-demand Defender scan), `Generation-Native.ps1` (internal native transport for generation runs, not an authorization) |
| `scripts/` | `check_public_privacy.py` (privacy gate for public exports) with `test_check_public_privacy.py` (its test), `export_public.py` (builds the public snapshot and runs the gate on it) |
| `config/` | `modops-rules.json` (owner decisions as data), `local-settings.example.json` (template of the untracked `local-settings.json`), `modlist-catalog.json` (the owner's modlist catalog), `autonomy-policy.json` (the policy; every path off) |
| `tests/` | `test_modops*.py` and the synthetic MO2 builder `mo2fixture.py` |
| `docs/` | The documents listed above |
| `localization/candidates/` | Staged Traditional Chinese localization candidates |
| `release/public/` | The public README and LICENSE that `scripts/export_public.py` puts into the public snapshot |
| `.github/` | `workflows/ci.yml` (CI on the owner's self-hosted runner) and `dependabot.yml` (weekly GitHub Actions updates) |
| `AGENTS.md`, `CLAUDE.md`, `.mcp.json` | The project contract, its Claude Code mapping, and the MCP servers `github` and `nexus` |
| `.claude/skills/` | Project skills, also loaded by Pi: `project-maintenance`, `exact-review` (the independent review procedure and its scripts), `skyrim-runtime-qa`, `skyrim-mod-update` |

## Build and test

```powershell
python -B -m unittest discover -s tests -p "test_modops*.py"
python -B scripts/test_check_public_privacy.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/development/Test-Bounded-Native.ps1
```

CI (`.github/workflows/ci.yml`, runner21 only) and the rest of the delivery rules are in [AGENTS.md](AGENTS.md).

## Automatic install (trial) and the observed launch

Since 2026-10-18 (owner delegation, QS4) the committed `config/autonomy-policy.json` enables `autopilot`, `automated_review`, `network_capture` and `observed_launch` and binds exemption rule v1; `localization_admission` stays off. A path runs only after the installation user grants the matching consent on the launcher's consent page; no agent or CLI writes consent. There is no runtime acceptance: the first real observed launch (QS5) has not run. The commands, flags and exit codes are in [docs/AUTOPILOT.md](docs/AUTOPILOT.md), the page in [docs/NEW-MODLIST-LAUNCHER.md](docs/NEW-MODLIST-LAUNCHER.md#automatic-install-trial), and what exists in source in [docs/AUTOMATION-STATUS.md](docs/AUTOMATION-STATUS.md).

- **Command.** `python -B tools/modops.py autopilot --run <new-dir> --downloads <dir> --target-mo2 <dir> --trial <new-label> [--runtime <x.y.z>] [--report <path>]` works only from already-downloaded archives and never downloads mods or tools. An archive that Nexus does not identify (from GitHub, LoversLab, ModDB or any other site) is used through the policy route `owner_supplied`: it is identified by its SHA256 alone, the MO2 `.meta` file next to it only names its source (parsed strictly, never followed, no request), and its dependencies are checked by the plugin masters only (`DEPENDENCIES_MASTERS_ONLY`, ranked below a declared list). Inspection, the extension allowlist, the Defender scan and the rights rules are unchanged: a DLL, EXE or script inside it is still excluded, modification and translation stay unknown, redistribution never. `python -B tools/modops.py autonomy-status [--json PATH]` reports the policy and the consent without network access.
- **Result.** Without `--observed-launch` a run ends at best at `TRIAL_INSTALLED_AUDITED`: **automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed**. Exit 0 means an audited trial only (a launch-requested run never exits 0); 1 is failure, 2 usage, 3 needs a person, 4 DEFER and 5 rollback failure. There is no resume: after DEFER or STOPPED start a new run with a new `--run` directory and a new `--trial` label; an interrupted run is final (`HARD_STOP_INTERRUPTED`).
- **Qualification.** The launcher's **Automatic install (trial)** page was built and checked by synthetic non-UI tests and static pins only. It has not been exercised in a running launcher or against a real MO2 instance in this slice; there is no runtime QA or owner acceptance. There is no localization on this page and no runtime QA: the optional observed launch below is one launch for code signals only.
- **Start.** Start stays disabled until `autopilot`, `automated_review` and `network_capture` are all honoured (the reason codes `CODE_PATH_DISABLED`, `CONSENT_*` and `BUNDLE_*` are shown); the page never writes policy or consent. The target is Settings' MO2 root; a run adds a new disposable `-nm-` trial profile and new `-nm-` mod folders, with its installer records under `modops/new-installs`; autopilot leaves existing profiles, mods and saves unchanged, but MO2 itself may later add the new, unticked folders to other profiles' mod lists. Do not use MO2 or Skyrim until the run ends.
- **Capped automatic series.** One user Start opens a fresh budget and at most five runs (four automatic dispatches, including refused starts). Each member subtracts the earlier `series_spent` from the policy caps and reports `modops.autopilot-summary.v3`. Only an observed exit 4 with DEFER `NO_OBSERVATION_OWNER_ACTIVE` or `TOOLS_RUNNING`, a validated v3 FINAL or REFUSED/reusable summary, formal saves PASS/NOT_CONFIGURED and no alarm can retry; every other outcome ends the series. A retry waits for two quiet minutes of guarded-process observations (polled every 30 seconds); a failed observation or six hours elapsed ends the series. While it waits, every launcher command that runs through the shared command gate is blocked. **Cancel series** ends the wait and the series without a stop file or a kill; a running member continues to its own end.
- **Budget.** Owner **decision (g)** (owner decision, 2026-10-18: accepted as implemented): the persisted budget is each member's `series_spent` plus final counters under the policy in force; closing the window ends the series, and a new user Start is a fresh budget. Durable cross-start budgeting is not implemented.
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
