# Skyrim ModOps

Private tooling for the owner's Skyrim Special Edition modlist, run through Mod Organizer 2 (MO2). It covers mod updates for the current game runtime, Traditional Chinese localization, and runtime QA. This is not a release or an installation package.

[AGENTS.md](AGENTS.md) is the project contract: authority, roles, commands and delivery rules.

## Tools

| Tool | Use |
|---|---|
| `python tools/modops.py auto` | Everything in one command: detect the hardware, check display settings, list the Nexus and GitHub updates and run `update-cycle` on them; run it again to resume after a manual step; `open-downloads` opens the Nexus pages of the files it waits for |
| `python tools/modops.py update-cycle` / `next` / `status` | Run a whole update (install, reconcile, carry-over, config merge, overlays, zh-TW, generators, runtime QA, profile sync, cleanup) with gating, rollback and resume; `next` prints the one next command |
| `tools\Launcher\bin\SkyrimModOps.exe` | The whole toolkit in one window, Traditional Chinese or English: full automatic update that resumes by itself after manual downloads or a deferral, a [fresh-list workflow](docs/NEW-MODLIST-LAUNCHER.md) from hardware detection to an audited isolated trial (with explicit stops and resume), the other commands, runtime QA, machine settings (detected on first run) and the text model (local servers detected; cloud providers with your own key, stored with Windows DPAPI; the choice goes to `%APPDATA%\SkyrimModOps\model.json`). Build it with `tools\Launcher\Build-Launcher.ps1` (the C# compiler that ships with Windows); outside a checkout it carries its own copy of the toolkit and downloads a pinned, SHA256-checked Python when none is installed |
| `python tools/modops.py hardware` / `settings-check` | Detect GPU/VRAM, CPU, RAM and display; derive the planning tier and frame cap; compare the effective SSE Display Tweaks settings |
| `python tools/modops.py catalog-export` / `catalog-enrich` / `plan-modlist` | Export the modlist as a catalog, resolve Nexus files (upload time, file id, version) and 1K/2K/4K variants, identify local mods by their Nexus archive name, record the ids in meta.ini (`--write-meta`), plan a download list for a hardware tier |
| `python tools/modops.py plan-new-modlist` | Choose a **new** modlist from a reviewed candidate catalogue, a request and hardware budgets: exact versions, sources and hashes, dependency closure and order, declared conflicts and variant families, reasons for every choice, and the stages still open. It only plans: no download or install is authorized and no reviewed production catalogue exists yet. Plan-bound installation exists as `install-new-modlist` below; complete semantic conflict resolution and full-list runtime qualification remain unfinished. [Input contract](docs/NEW-MODLIST-PLANNER.md) |
| `python tools/modops.py acquire-new-modlist` | The next stage: re-verify a plan against its exact inputs, then check (default) or, with `--execute`, fetch its archives into a dedicated cache, each bound to its expected SHA256: local copies first, then reviewed https URLs, GitHub release assets or, for a Premium account only, the Nexus API. Manual sources and missing entitlements stay human actions. It installs nothing. [Contract](docs/NEW-MODLIST-ACQUISITION.md) |
| `python tools/modops.py install-new-modlist` | The stage after acquisition: re-verify a `COMPLETE` manifest, its plan and every cached archive, then check (default) or, with `--execute`, install them into new plan-scoped mod folders and a new disposable trial profile (local saves and settings) of a named MO2 instance. Uses only the plan's explicit FOMOD answers, checks paths, SKSE DLLs and plugin masters, never replaces an existing folder or touches saves, and takes back its own folders on failure. Not runtime-ready: conflicts, generators, zh-TW and runtime QA follow. [Contract](docs/NEW-MODLIST-INSTALL.md) |
| `python tools/modops.py audit-new-trial` | Read-only audit of one installed trial: the install receipt and its journal binding (also for a receipt an older tool build wrote, without planning again), every installed byte, the trial profile as MO2 left it (enabled mods, plugin order, local saves) and loose-file overlaps by actual MO2 priority. Differing overlaps, archives and plugin records stay open for a person; it writes only its report and authorizes nothing. [Contract](docs/NEW-MODLIST-AUDIT.md) |
| `python tools/modops.py skse-scan` | Predict which SKSE plugin DLLs the loader refuses on the installed runtime |
| `python tools/modops.py mod-check <Nexus URL or id>` | Before installing a mod: its requirements in the QA profile, game-1.7 notes, the owner's rules, a verdict and a recommendation (QA profile or trial profile) from fixed rules; `--list-out` writes the download list `update-cycle` installs from |
| `python tools/modops.py nexus-check` / `github-check` | List newer Nexus files through the public API, and newer GitHub releases of mods installed from GitHub; `--list-out` writes the unambiguous ones as a download list |
| `python tools/modops.py ensure-tools` | Verify the configured 7-Zip or bootstrap its pinned official portable build for archive extraction; Windows only. `MODOPS_7Z_ROOT` chooses the managed root. [Provisioning contract](docs/TOOL-PROVISIONING.md) |
| `python tools/modops.py install` / `install-list` / `fetch-github` | Install archives into MO2 with fail-closed FOMOD selection, an SKSE gate and rollback; fetch digest-verified GitHub release assets. Missing 7-Zip is privately bootstrapped only when extraction is actually applied; dry-runs do not download tools |
| `python tools/modops.py plugins-check` | Find missing or late masters and plugins missing from `plugins.txt` |
| `python tools/modops.py overrides` / `retranslate` | Find stale overlay files after an update; rebuild a translated plugin on the new version, keeping only its text |
| `python tools/modops.py reconcile` / `carry-over` / `config-merge` / `overlay-sync` | After an install: enabled state, executables and LOD order; old-only files; owner-tuned config values; stale zh-TW overlays |
| `python tools/modops.py zhtw-check` / `zhtw-queue` / `zhtw-translate` | Report untranslated strings; queue them, translate with a local model and import only validated rows |
| `python tools/modops.py generate` | Rerun Pandora or PGPatcher through MO2, verify the output and roll back on failure |
| `python tools/modops.py qa-verdict` / `crash-triage` / `ini-effective` | Deterministic runtime verdict (with frame times); name the mod behind a crash; show the INI value the game sees |
| `python tools/modops.py profile-sync` / `cleanup-mods` | Copy QA lists to the formal profile after a QA PASS; delete replaced mod folders nothing references |
| `python tools/modops.py snapshot` / `restore` | Copy profile lists, `ModOrganizer.ini` or mod files with a SHA256 manifest; restore only after the copies verify |
| `python tools/modops.py backup-local` / `restore-local` | Mirror the enabled local and translation mods (the ones no download brings back) to the `backup_dir` of `config/local-settings.json`: incremental, SHA256-verified, pruned to the current set; `--verify` re-hashes it; `restore-local` copies them back into an MO2 instance (a rebuild with `plan-modlist`) |
| `scripts/runtime/Invoke-QaLaunch.ps1` | One observed game launch: dialogs, SKSE logs, crash logs, pilot scenarios, formal-save check, then `qa-verdict` |
| `scripts/runtime/qa_pilot.py` | Drive the game from a pre-authored scenario with the xor 1.2 System-One sidecar (`tools/system_one_client.py`), only after the owner has been idle |

Machine folders (MO2 root, game Data, backup folder, the xor 1.2 System-One folder and its loopback URL) come from environment variables or the untracked `config/local-settings.json` (template `config/local-settings.example.json`).

Owner decisions (FOMOD answers, keep-disabled mods, preserved config keys, generators, performance baseline, stage order) are data in `config/modops-rules.json`.

Procedures: `.claude/skills/skyrim-mod-update` and `.claude/skills/skyrim-runtime-qa`.

## Autonomy (each path off until the owner enables it)

`python -B tools/modops.py autonomy-status [--json PATH]` reports the strict v2 policy,
unsigned-HEAD amendment binding and installation consent without network access or
running the pipeline. All five flags still ship disabled; the amendment hash is bound to the owner-approved
AGENTS.md section (2026-10-08).
The v2 policy requires scanning and shared request/byte caps across acquisition routes.

The launcher's **Automation consent / 自動化同意** page displays Python's current statement
texts and hashes, grant states and refusal reasons. Its zh-TW explanations are keyed to
those hashes; the English text is authoritative. Only your **Save consent** click writes
your choices to the RoamingAppData `SkyrimModOps/autonomy-consent.json`; **Withdraw all**
clears all grants even if status or statements cannot be read. A stale statement is not
pre-checked. The `autopilot` consent also covers `automated_review`. Saving consent does
not enable a disabled code path. The owner approved the autonomy amendment on 2026-10-08;
every code path still stays disabled until the owner enables it in the policy, and no agent
or CLI writes consent.

Build-Launcher includes `config/autonomy-build.json` only when the committed policy and
AGENTS.md amendment bind and the staged payload matches HEAD (the rules' known profile-name
transform is checked against the clean checkout input). Otherwise an unbound build prints
`autonomy: not bound (<reason>)` and ships no stamp. Bundles require a matching stamp to
honour any path. The stamp records a build-time check, not authentication: a same-user
process can forge the policy, consent and stamp together, or drop a stamp into the unpacked
toolkit folder. Consent likewise is a procedural record, not a defence against a process
with the user's write access. `amendment_bound` binds text in an unsigned HEAD commit,
not authenticated owner identity. The exclusion ledger's checksum detects corruption,
not authorship.

### Downloads-only autopilot (off until enabled)

```text
python -B tools/modops.py autopilot --run <new-dir> --downloads <dir> --target-mo2 <dir> --trial <new-label> [--runtime <x.y.z>] [--report <path>]
```

The command exists but stays **off until the owner enables `autopilot`, `automated_review` and
`network_capture` in the policy and the user consents**; no command grants either. It works only from already-downloaded archives. Bounded Nexus
identity/facts lookups use the shared network budget; it never downloads mods or tools.
Policies permitting Nexus Premium fetching are refused in this mode. Set `--runtime`
for your target game (toolkit default: `1.7.104`). The launcher's **Automatic install (trial) /
自動安裝（試用）** page starts a downloads-only run with that default version, and at most five runs per Start
through the capped automatic series below; it is separate from Home's existing-list
**Automatic update**.

Do not change the target MO2 instance during a run, except its downloads folder. The
supplied `--downloads` and MO2's configured download directory are excluded from the
non-owned target observation when inside the target. MO2's `%BASE_DIR%` means its
`base_directory` setting (the instance folder by default). A configured MO2 download
folder lexically outside the target is not inspected or protected by autopilot. An
ancestor of the target or a non-canonical spelling (`~<digit>`, device prefix, trailing
dot/space or stream) refuses without probing an outside folder. SUBST, junction and
`\\localhost` aliases remain an accepted residual. The run directory must still stay
outside the supplied `--downloads`. Archives used by autopilot are
copied and SHA256-bound in the run's quarantine. The target observation checks names and metadata, not file
contents, at preflight, immediately before install dispatch and at closure. It does
not establish byte equality. Its limit is **1,000,000 non-owned entries**; an entry or
stage-time bound gives `CAP_REACHED` (exit 3), or HARD_STOP (exit 1) at final closure,
which cannot be finalized as successful without completing that observation. Cap
refusals retain their bound and limit in CLI output and guarded summaries, including
pre-run reservation refusals; journaled refusals also retain them in the journal,
closure and run-directory reports.

Formal-save protection chooses its baseline once at preflight. A toolkit with
`private-evidence/` uses its project `FORMAL-SAVES.json`; an unknown lookup or unsafe
entry fails closed, and the environment is never read for this choice. Without that
folder (including a linked checkout or CI), it uses the fixed Windows RoamingAppData
known-folder file `SkyrimModOps/FORMAL-SAVES.json`. A nonempty
`MODOPS_FORMAL_SAVES_BASELINE` must resolve to that same file, never a different
baseline. A missing file with the variable unset is `NOT_CONFIGURED`; an explicit
missing baseline, an unreadable/invalid baseline or an unresolved known folder is
HARD_STOP. Autopilot never creates or rebases a baseline. Preflight v2 and reports
record source `checkout`, `known_folder`, `environment` or `none`; baseline paths
stay inside the private run evidence. The launcher STOP is also resolved through
Windows' LocalAppData known folder, never the `LOCALAPPDATA` environment variable.

The trial INI seed uses the game's own `Skyrim_Default.ini`, copied byte-for-byte as
`Skyrim.ini`, plus an empty `SkyrimCustom.ini` and, since S5a-PREFS, a byte copy of the
owner's global My Games `SkyrimPrefs.ini` (read once and bounded at install). The run's
listed `stages/<NNNNN>-install/ini-seed.json` (schema `modops.autopilot-ini-seed.v2`; v1
records, which left `SkyrimPrefs.ini` unseeded, stay readable) records source
`game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini`, each copy's SHA256 and size; the receipt and
audit must match that seed. **Skyrim.ini values (including language and display) are
game defaults, not the owner's settings.** No `Skyrim.ini` or `SkyrimCustom.ini` values
come from another profile or Documents INIs; only `SkyrimPrefs.ini` is a copy of the
owner's Documents file. This deliberately differs from MO2's missing-INI default:
`SkyrimCustom.ini` is already empty, so MO2 cannot copy global archive overrides into
it. The container-layer result holds **only for the audited INI bytes**.

An absent, unsafe, oversized, unreadable, malformed or incomplete default is not
seeded. The report retains `TRIAL_INI_NOT_SEEDED:<reason>` with reason `ABSENT`,
`NOT_PLAIN`, `TOO_LARGE`, `UNREADABLE`, `INI_UNREADABLE` or `LISTS_INCOMPLETE` for the game default,
and `PREFS_ABSENT`, `PREFS_NOT_PLAIN`, `PREFS_TOO_LARGE`, `PREFS_UNREADABLE` or `PREFS_UNRESOLVED`
for the global SkyrimPrefs.ini; it never synthesizes archive lists. Seeded or unseeded INI-binding disagreements hard-stop.
**Owner decision 4 (the seed source) remains open; all code paths remain off.**
This recommendation can let BSA trials reach the incomplete-analysis terminal and
therefore matters to the item-(e) observed launch (`--observed-launch`, in source and off);
enabling autopilot is not itself approval of the seed-source decision. The observed launch
requires Skyrim.ini and SkyrimCustom.ini to equal the seed byte for byte before the launch
and, after it, to be the seed or exactly MO2's measured launch rewrite
(`seed_ini_launch_problem`, `after_launch=True`); any other change fails.

Pre-install conflicts include shared installed paths and proper-prefix file/folder
clashes. These use conservative casefold keys across both loose files and packed BSA
members; they are not measured compatibility. Unpinned conflicting components are
excluded as ties, an owner pin can keep one, and conflicting pins stop. Existing
packed-member overlap checks are unchanged. Audit-driven `EXCLUDABLE` remains empty:
there is no exclude/replan/reinstall loop or automatic crash exclusion.

Without `--observed-launch` it ends at best at `TRIAL_INSTALLED_AUDITED`: **automated-policy trial
install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed**. A
launch-requested run never exits 0 (see *Observed launch* below). Plugins or other incomplete
analysis can instead end at `TRIAL_INSTALLED_AUDIT_INCOMPLETE` or `AUDIT_FINDINGS`.
`REPORT.md` and `report.json` in the run directory bind its terminal closure. Optional
`--report` (global or subcommand form) writes a new, redacted
`modops.autopilot-summary.v2` outside protected roots; its plain parent must exist. A series
member writes v3 and a launch-requested run v4 (the v2 keys plus `runtime_reason`; `runtime`
then takes one of the closed states, while v2 and v3 always say `NOT_RUN`).
Launcher series members use `modops.autopilot-summary.v3` instead (the same keys plus
`counters`: exactly the four series counters for FINAL, null for every other phase).
The four optional `--series-spent-network-requests`, `--series-spent-network-bytes`,
`--series-spent-nexus-requests`, `--series-spent-disk-bytes` flags are all-or-none,
canonical non-negative integers through 2^42. They subtract earlier spend from the
policy loaded by this member; they can never widen a cap. Spent at or above a cap
refuses after the summary guard, before the claim, with `CAP_REACHED` and limit 0.
An existing run directory (even empty) with these flags refuses `AUTOPILOT_SERIES_SPENT_INVALID`
before the summary guard. A flagged run uses run.json v2 with fixed `series_spent`
and the unchanged marker; its private report adds `series_spent`. Without the flags,
run.json v1, private report and summary v2 contracts remain unchanged.
It covers finalized runs, refusals after a successful preflight (including ownership
setup and unfinalized closure), and readable existing/interrupted status with listed
preflight evidence. Only this external summary may be added by status: the run,
target, downloads and recorded protected roots stay unchanged. A status summary is
guarded by the protected set recorded when that run started, not today's baseline
folder or newly added save roots. Use the LocalAppData sibling layout below, never
a newly protected location. `<run>/report.json` is a canonical-output alias only for
a finalized fresh run, never a refusal/status summary.
The closed v2 document is at most 4096 bytes and contains no paths. Consumers key on
`(phase, code)`: phases are `FINAL`, `REFUSED`, `EXISTING`, `INTERRUPTED`; `terminal`
is null for status, which uses `recorded_terminal`. Only `FINAL` has `finalized: true`.
It also reports cap details, formal-save status and `formal_baseline_source`.

There is **no machine-readable result** for usage errors, unguarded early refusals
(including disabled autonomy, preflight inspection failures and early STOP/activity),
inspection-raised failures, a refused destination, summary write failure or a process
interruption. See the log and `<run>/REPORT.md` if present; do not assume a missing
summary means success. A `NOT_WRITTEN` warning preserves the invocation's code/exit.
S6a's output contract is a fresh `<LocalAppData>/SkyrimModOps/autopilot/<run-id>.summary.json`
and sibling `<run-id>` run directory, not the protected RoamingAppData baseline folder;
the page uses this layout in both checkout and bundle mode.

`run_reusable` alone never permits an automatic retry. In v2 it is true
only for pre-journal DEFER/STOPPED when `--run` is absent or an empty plain directory,
not for any safety failure, HARD_STOP, existing run or `AUTOPILOT_RUN_LOCKED`. Resolve
the cause (close guarded tools or clear the requested STOP) before retrying; there is
no earlier trial to audit. `AUTOPILOT_RUN_LOCKED` instead means another autopilot may
be running this run: wait, or use a new empty `--run`. A v3 exhausted-series-budget
refusal also marks the empty run reusable, but CAP_REACHED never triggers a retry.

**There is no resume.** After DEFER or STOPPED, start a new run with both a new `--run`
directory and a new `--trial` label. An interrupted run is final (`HARD_STOP_INTERRUPTED`);
its persisted counters are lower bounds and its install probe is `NOT_RUN`. Inspect the
trial profile, for example with `audit-new-trial`; no install is replayed. An existing
marked run directory is read-only status (`AUTOPILOT_RUN_EXISTS`, exit 3, for a readable
finished run; interrupted state exits 1). Earlier evidence and trial profiles are left
as they are. Exit 0 means audited trial only (a launch-requested run never exits 0); 1 failure, 2 usage, 3 needs a person,
4 DEFER, and 5 rollback failure. An observed install exit 5 remains rollback failure
even if binding its evidence or a later check refuses; no refused write is bypassed.

A present run claim cannot distinguish a live process from an interruption: if another
autopilot process is still running that run, wait for it to finish; otherwise the run
was interrupted and is final. An interrupted run or another installer may retain the
target-relative `modops/new-installs/.install-new-modlist.lock`; autopilot never removes
that retained lock. While it remains, new runs on the same target will DEFER with
`AUTOPILOT_TARGET_LOCKED` until the user clears it after confirming no autopilot or
installer is running. Status omits that lock advice when closure records its release.

### Launcher: Automatic install (trial)

Built and checked by synthetic non-UI tests and static pins only. The page has
not been exercised in a running launcher or against a real MO2 instance in this slice;
there is no runtime QA or owner acceptance. Exercising it still requires the owner to
enable the paths and the installation user to grant consent.

Start stays disabled until `autopilot`, `automated_review` and `network_capture` are all
honoured. The page checks `autonomy-status` on open and again at each Start, showing the
reason codes: `CODE_PATH_DISABLED` needs the owner to enable the policy; `CONSENT_*`
needs the corresponding grant on **Automation consent** (`autopilot` also covers
`automated_review`); `BUNDLE_*` means this build is not bound and cannot enable the path.
It never writes policy or consent.

The target is the configured MO2 instance, read-only on this page and captured at Start.
Installation adds new `-nm-` trial/mod folders and records under `modops/new-installs`,
not just a profile. Existing profiles, mods and saves are not changed by autopilot;
MO2 itself may later add the new, unticked folders to other profiles' mod lists. Do not
use MO2 or Skyrim until the run ends. Downloads are read-only, top-level archives only.
The default is `<MO2>/downloads` only if it exists and `ModOrganizer.ini` has neither
`download_directory` nor `base_directory`; otherwise choose the folder yourself.
Managed 7-Zip must already exist (`MODOPS_7Z_ROOT` or LocalAppData
`SkyrimModOps/tools/7zip`). If missing, run `ensure-tools` in **Tools > custom command**;
that download is outside autopilot's network budget and never started by this page.

**Capped automatic series:** one user Start opens a fresh budget and at most five
runs (four automatic dispatches, including refused starts). Only observed exit 4,
DEFER with `NO_OBSERVATION_OWNER_ACTIVE` or `TOOLS_RUNNING`, a validated v3 FINAL
or REFUSED/reusable summary, formal saves PASS/NOT_CONFIGURED and no alarm can retry.
Missing summaries (including first-read owner activity), preflight-stage UNVERIFIED
saves, restored/orphan runs, STOPPED, LOOKUP_FAILED, STAGE_DEFER, locks, caps and all
other outcomes end the series. Every new member keeps the initial target/downloads
but gets new paths and a new label. The launcher passes all four zero spend flags for
the first member, then cumulative finalized counters; Python enforces the current
policy minus that spend. Requests persist before transport; only finalized bytes are
carried forward. The series list exists only in this window, not launcher.json.

Before an automatic start it needs two quiet minutes of guarded-process observations,
polled every 30 seconds; observation failure or six hours elapsed ends the series.
Durations use a monotonic clock. During waits **every launcher command that runs through the shared command gate is
blocked**: the update cycle, Tools, custom commands and autopilot status reads and the
Models page's Gemini check (the Claude sign-in check and the model listing and test
requests on the Models page are not gated; they never touch MO2). The page shows run k of 5 and the
next check. **Cancel series** ends the wait/series without a stop file or a kill;
a running member continues to its own end. Stop, Clear, recovery and window closure
also end the series immediately, even if writing Stop fails; Stop while waiting acts
as Cancel. Pending/unreadable stop entries end, never postpone, a retry.

Owner **decision (g)** still gates acceptance: the persisted budget is each member's
`series_spent` plus final counters under the policy in force; closing the window ends
the series, and a new user Start is a fresh budget. Durable cross-start budgeting is
not implemented. No policy enablement, runtime QA or acceptance is granted here.

Each member generates `run-<UTC yyyyMMddTHHmmssfffZ>-<8 hex>` and
`Auto-<UTC yyyyMMdd-HHmmss>-<4 hex>` from one instant. Runs and sibling `.summary.json`
files go below the LocalAppData known folder's `SkyrimModOps/autopilot`, never the
checkout or RoamingAppData. Both destinations must be absent. Progress is elapsed time
and **Details** only; the launcher does not poll the live journal.

While autopilot runs, **any Stop button** requests a stop by writing the plain
LocalAppData `SkyrimModOps/autopilot.stop` file if absent; an existing plain file is
only verified, never rewritten or truncated. It never kills the job. The current
stage must finish before the next check; a different terminal is still possible.
The page reports a failed write and offers Retry, never a kill fallback. Any existing
or unreadable stop entry blocks Start. **Clear stop request** is an explicit,
confirmed click, unavailable during a run; it deletes only a plain stop file, not a
directory or link. Clearing also allows CLI-started autopilots past their next check.
The request persists until you clear it, even if the run finished first.

Closing an owned run asks Yes/No (No default); No cancels closing without teardown.
Yes requests Stop first, then kills the job: an in-stage interruption is final
`HARD_STOP_INTERRUPTED`, never resumed, and partial folders and the install lock may
remain. Windows shutdown requests Stop without prompting or blocking the close.
During an observed launch the confirmation tells three cases apart: a confirmed close kills
MO2 and Skyrim and leaves the dedicated MO2 instance blocked until you press Restore, but only
when this launcher window owns the launch (a restored or unknown-ownership session neither
kills nor adopts the runtime, which may continue, and Restore refuses while it runs); if only
the launcher process is killed the launch may continue in the background and Restore refuses
until it has ended; a Windows shutdown, a PC crash or a killed Python process leaves an
interrupted run that needs Restore.
The page **never deletes or offers to clear the target MO2 lock**. Only remove
`<target>/modops/new-installs/.install-new-modlist.lock` by hand after confirming no
autopilot, installer or other launcher window is using that instance.

A lifetime `Local\SkyrimModOps.Launcher` mutex refuses a second window in the Windows
session. A crash can leave autopilot running in the background. Launcher state records
the run id, PID and process creation time; a replacement window blocks other starts
and stop clearing while the same process lives, polls it every five seconds, and can
request Stop but never kills it. An ambiguous reservation or inaccessible identity
is shown as an earlier automatic install that may still be running or was interrupted,
not as a process being polled. After manually checking that no autopilot is running,
click **I have checked: no autopilot is running** and confirm. This
clears only the launcher's record (`autopilot_run` in RoamingAppData
`SkyrimModOps/launcher.json`), never the stop file, target files or install lock.
A matching live process still blocks this recovery.

For a restored orphan only, the summary's valid terminal exit may differ from the
process exit (closing the launcher can break stdout). All other parser checks and the
saved pre-start absence binding still apply. The page discloses: "the launcher was
closed during this run; the result comes from its summary". If it left no valid summary:
"the run ended while the launcher was closed; no machine-readable result; see REPORT.md".

Only a valid summary (v3, or v2 for a session without series spend as described below;
agreeing with the actual exit except for that restored-orphan case) can show **trial profile installed
and statically audited — not a human review, not runtime QA, not FINAL_ACCEPT; quality
unassessed; nothing promoted or synced**. The summary's honesty, cap details, baseline
source and formal-save status are shown; `NOT_CONFIGURED` means saves were **not checked**,
`UNVERIFIED` means not verified, never protected. A bundle without a baseline warns
before Start. Rollback failures, safety codes and changed formal saves raise an error;
no update-cycle timer restarts autopilot; only the capped series above starts automatic
runs. A v2 summary is shown only for a session without series spend (a restored run,
whose launcher record does not carry series spend, or an older launcher's run), with its
alarm; it never continues a series.
Missing/unreadable summaries are normal for early refusals: read **Details** and
`REPORT.md`, not an invented success message. Outside the closed series retry table
above, DEFER/STOPPED requires a new user-started run. There is no localization on this
page and no runtime QA: the optional observed launch below is one launch for code signals
only. [Launcher details](docs/NEW-MODLIST-LAUNCHER.md#automatic-install-trial).

**Observed launch (single run; source only, off).** Scope: manual and legacy paths unchanged;
automated mode in the marked dedicated MO2 instance only, under exemption rule v1 (SHA256
230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6) and (e)-only NEEDS_HUMAN, that is, a
NEEDS_HUMAN audit goes on to the launch only when every human finding is one of the seven (e)
incomplete-analysis classes. Everything is off: the policy path `observed_launch` is false, and
marking the dedicated instance, the consent, enabling the path and Restore belong to the
owner. These launcher features were built and checked by synthetic non-UI tests and static pins
only and have not been exercised in a running launcher or against a real MO2. The checkbox
**Observed launch (code signals only)** starts ONE run (`autopilot ... --observed-launch`) in the
dedicated instance instead of Settings' MO2 root: never a series, never retried. Its v4 summary
ends at `TRIAL_CODE_SIGNALS_ONLY` (exit 3) only when the game process stayed up for the
observation window with no exit, crash log, crash dump or dialog (the main menu is not
verified, no screenshots are taken): not PASS, not runtime QA, not FINAL_ACCEPT. An interrupted or blocked launch leaves `launch-restore-pending.json` in the
instance; only the owner presses **Restore the dedicated MO2 instance after an interrupted
launch**, which runs `python tools/modops.py autopilot --recover-launch <dead run dir> --out
<new folder>`. Settings, results, alarm and Restore in detail:
[launcher page](docs/NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-off).

### S2 supply gates (diagnostic and autopilot admission)

`python -B tools/modops.py autonomy-inspect --archive PATH [--nexus-mod N --nexus-file N] [--scan] [--json OUT]`
inspects its own temporary quarantine copy and checks the original's hash before and after.
This is **diagnostic only; not admission evidence**: identity and scan outcomes are reported
separately, and inspection still runs. The last line is `INSPECT=PASS|EXCLUDE`; completed
inspection exits 0 even for EXCLUDE, internal errors or changed original bytes exit 1,
and usage errors exit 2 (never 3). JSON output must be a new file. No installation or
consent change occurs. Optional Nexus identification uses public GraphQL; optional
Defender scanning writes MpCmdRun.log, and PowerShell Add-Type can write temporary files.
The diagnostic never deletes the original or deletes on a threat result.

The separate admission gate requires a marked, single-link quarantine copy, a matching
recorded SHA256, a completed clean Defender scan and archive inspection, then re-hashes
before returning. Unknown-hash Nexus copies stop at `IDENTIFIED_AWAITING_REBIND` without
listing or extraction; S3 must bind the identified bytes through review → catalogue →
re-plan before inspection. Nexus MD5 is **identity only**, not cryptographic integrity;
the download transport was not observed. `fileSize` is recorded but not compared because
its GraphQL unit is not established in the toolkit. Premium route permission is not
Premium entitlement. Nexus retries still need S3's shared network-budget wrapper.

Only allowlisted data extensions pass. Nested archives, BA2, FOMOD scripts and unsafe
FOMOD destinations refuse, including extension-changing file renames and BSA destinations
without a listed, inspected BSA source. Namespaced file/folder directives refuse because
the installer does not model them. BSA/BA2 magic under another extension gives
`DISGUISED_ARCHIVE`: ZIP member headers are checked within the listing limits; 7z/RAR
checks only members already extracted for inspection, never extra members for this check.
ZIP/7z/RAR use installer path/count/expansion/ratio limits (200,000
entries, 64 GiB expanded, ratio 1000; native runs 1800 seconds); at most 64 BSAs are indexed
with a 96 MiB aggregate metadata budget. BSA indexing proves member names, not decoded
payload safety. Defender's signature version must be present and unchanged; a scan is
**not proof of safety**, and content beyond Defender's archive limits may not be scanned.
Native, Papyrus and SWF code is excluded by default; a native-code source allowlist entry
still gives `CODE_REVIEW_REQUIRED`, never automated PASS. "No code" does not mean "no
behaviour change": SPID/BOS/KID INIs, OAR JSON conditions, console batch TXT files and
plugins attaching existing scripts can drive engines already installed.

Gate PASS covers acquisition/personal installation only. Modification/translation is
always UNKNOWN (prohibited downstream) in S2, even with an owner allowlist entry;
redistribution is always excluded. The SPDX table lists **allowlistable licences**, not
permission grants. Modification needs a later evidence-bearing owner allowlist schema
bound to the exact release and affected files; current bare source entries grant nothing.
S3 must also re-check the final FOMOD placement map before staging. All autonomy paths
remain off until the owner enables them in the policy; runtime QA and localization
admission are later slices. The launcher's **Automatic install (trial)** page is
described above and also remains off until enabled.

## Packed translation files (existing modlist)

`zhtw-check --packed` and `zhtw-queue export|import --packed` opt into mod BSA MCM/UI text
(`interface/translate_english.txt` and `interface/translations/*_english.txt`, case-insensitive).
Without the flag, the existing loose-only output is unchanged. The optional rules boolean
`"zhtw_packed": true` makes the `zhtw` update-cycle stage pass the flag to **both** export and import
(including `auto` and the launcher's automatic update); it defaults to false when omitted.
Standalone commands still need the flag. `zhtw-translate` preserves packed bindings automatically.
Run `zhtw-check --packed` on the live profile before enabling `zhtw_packed`.

- Loose copies always beat packed copies. Same-named top-level `.bsa` files use MO2 mod priority;
  packed translation paths use plugin load order, not mod priority. Association uses the plugin stem
  or `<plugin stem> - Textures`. An active (starred) plugin with no enabled-mod or game-Data provider (`plugin missing`),
  two active associations, or two archives of one plugin supplying the same path produce
  `ZHTW_PACKED_AMBIGUOUS`: those packed copies supply neither a winner nor lost keys.
  Unambiguous packed copies sit below loose copies for authority/lost-key recovery and respect
  `translation_overlays`/`translation_mod`. The base-game `translate_english.txt` authority is retained.
- The shared `plugins-check` load-list helper uses its existing local five masters (Skyrim, Update,
  Dawnguard, HearthFires, Dragonborn), then installed CC plugins in the game-root `Skyrim.ccc` order,
  then starred `plugins.txt` entries not already implicit. Implicit plugins must actually be present.
  MO2 must write masters first; a listed `.esm`/`.esl` after an `.esp` emits `ZHTW_PACKED_MASTER_ORDER`.
  ESP header master flags and the engine's actual ordering are not reconstructed.
- Departures from the container audit model A1–A6: A1 uses existing loose discovery rather than the
  audit's full file/folder-clash inventory; A2 models only top-level mod BSAs and their visible MO2
  file winner; A3 keeps the same stem/multi-association logic but ranks with the shared implicit load
  list; A4 strictly parses the profile's `Skyrim.ini` and `SkyrimCustom.ini` with custom values taking
  precedence, but ignores `complete` (defaults name only base archives). An INI-listed top-level mod
  archive is scanned but its translation paths are unresolved (`ZHTW_PACKED_AMBIGUOUS`, `INI-listed`),
  never packed winners. No profile INI copies means no INI-listed archives; INI-named subfolder
  archives remain outside discovery. A5 still excludes game-Data/base/DLC/CC archives; CC archives
  installed as enabled MO2 mods can be seen, but base-master-named archives never get a mod rank.
  A6 excludes unassociated/inactive archives unless INI-listed (the audit instead says `LOAD_UNKNOWN`).
  The MO2 overwrite folder is not scanned. The existing game-authority reader still ignores an MO2
  override of `Skyrim - Interface.bsa` and supports only its uncompressed member.
- All visible top-level BSAs with an active association or an INI listing are metadata-scanned first,
  including unresolved ones. Every scan failure is collected in one `ZHTW_PACKED_UNREADABLE` refusal;
  extraction/decode/budget failures also abort the whole command before any queue or overlay write.
  Codec limits apply (v104 zlib/v105 LZ4, embedded names supported; malformed/unsupported formats and
  unsafe/non-ASCII member names refused). Run limits: 512 MiB metadata, 2 million indexed members,
  64 GiB total full-archive reads, 256 extracted members and 64 MiB extracted bytes (16 MiB per member).
  Needed members are grouped per archive: one initial hash pass plus one digest-bound extraction pass,
  with a run-only decoded-byte cache keyed by mod/path/size/mtime/SHA256. Each archive holding needed
  text is therefore read in full twice, even if the translation files are tiny; `- Textures` is not skipped.
- Packed rows carry `origin`, `archive` (mod, relative path, bytes, SHA256) and `member`. Import
  rediscovers the highest-priority copy **excluding the translation mod itself**, so remaining rows
  can be imported after its first loose overlay is written. A packed copy with no such baseline is refused.
  Missing/malformed bindings stay queued as
  `PACKED_BINDING_MISSING`; changed winners as `PACKED_WINNER_CHANGED`; changed archive bytes as
  `ARCHIVE_CHANGED`. Reserved packed fields without `--packed` give `PACKED_NEEDS_FLAG`. Loose rows
  keep their old shape (no `origin: loose`). `--from` overlay-log rows targeting a packed baseline are
  dropped at export with `PACKED_FROM_UNSUPPORTED`. Lost-key rows use the same baseline binding.
  Import merges into an existing translation-mod copy or writes a loose UTF-16LE/BOM/CRLF overlay
  at the member path. Any enabled translation mod outranks a packed winner, irrespective of its mod
  priority. Existing process guard, snapshot, validator and `VALIDATED_NOT_REVIEWED` rules still apply.

This is a **runtime-unqualified model**, not an observed in-game language or load-order verdict.
It adds no plugin string-table localization and writes no archives, plugins or saves.

## Mod sources

Candidates may come from any community or author. [The source policy](docs/MOD-SOURCE-POLICY.md) keeps eligibility separate from provenance, permission, compatibility and safety checks.

The full pre-renewal state (Go supervisor, contracts, receipts) is tagged `archive/pre-renewal-20260925`. Public delivery: `python -B scripts/export_public.py --out <empty dir> --forbid-owner <owner> --forbid-repository <owner/repo>` builds the allow-listed snapshot (public README and LICENSE from `release/public/`) and runs the privacy gate and the tests on it.
