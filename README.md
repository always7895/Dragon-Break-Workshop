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
| `scripts/runtime/qa_pilot.py` | Drive the game from a pre-authored scenario with a local System-One vision model, only after the owner has been idle |

Machine folders (MO2 root, game Data, backup folder, decider) come from environment variables or the untracked `config/local-settings.json` (template `config/local-settings.example.json`).

Owner decisions (FOMOD answers, keep-disabled mods, preserved config keys, generators, performance baseline, stage order) are data in `config/modops-rules.json`.

Procedures: `.claude/skills/skyrim-mod-update` and `.claude/skills/skyrim-runtime-qa`.

## Mod sources

Candidates may come from any community or author. [The source policy](docs/MOD-SOURCE-POLICY.md) keeps eligibility separate from provenance, permission, compatibility and safety checks.

The full pre-renewal state (Go supervisor, contracts, receipts) is tagged `archive/pre-renewal-20260925`. Public delivery: `python -B scripts/export_public.py --out <empty dir> --forbid-owner <owner> --forbid-repository <owner/repo>` builds the allow-listed snapshot (public README and LICENSE from `release/public/`) and runs the privacy gate and the tests on it.
