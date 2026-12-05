# Dragon Break Workshop agent guide

Dragon Break Workshop uses a Python standard-library toolkit and C# launcher to take Skyrim Special Edition (runtime `1.7.104`) from zero to a modded launch through Mod Organizer 2 (`MO2`), with optional Traditional Chinese (`CHT`) localization. Owner chat is in Traditional Chinese; code, commits, rules, and docs are in English.

Detailed workspace rules live in `.agents/rules/01-architecture-and-budget.md` through `.agents/rules/05-ultra-lean-lifecycle-and-precision.md`.

## Layout
- `tools/modops.py`: CLI for `go`, `update`, `restore` and 24 other subcommands (27 total).
- `tools/modops_bootstrap.py`: first-run Steam `1.7.104` discovery, preflight checks, portable MO2/SKSE/Engine Fixes Part 2/VC++ provisioning, and resumable owner download page (Python `3.13.15` itself is provisioned by `DragonBreak.exe`, not `modops_bootstrap.py`).
- `tools/modops_{compat,conflicts,conflict_patch,mcm,mo2,sort,size,stability,requirements}.py`: VFS/plugin checks, conflict patcher, MCM Helper presets, size policy, LOOT, grass, and hardware tuning.
- `tools/modops_{autogen,build_pipeline,gui_run,lod,ngio,pandora,synthesis,synthesis_install,toolpins,uia}.py`: pinned BodySlide (`3BA` + `HIMBO`), Pandora, EasyNPC, `FasterNGIO`, `TexGen`/`xLODGen`/`DynDOLOD`, and Synthesis orchestration.
- `tools/modops_{worldqa,uiqa,combat_qa,c1,l3,newgame,first_run,done,fastpath,loggates,autodebug}.py`: native + vision runtime QA (including non-smoke bare-PC `modops_worldqa.py::deterministic_vision_fallback`), `C1` quality ladder, `L3` soak, `E3` new-game cycle, `L2` fastpath, `done` gate, and crash triage.
- `tools/modops_{translate,model_translate,models,vision,lstring,s2twp,finalscan,fonts}.py`: CHT fill pipeline, universal free-subscription model/vision connector, and `0`-English final winner scan.
- `tools/modops_shared.py`, `tools/modops_hostlock.py`: hashing, atomic file writes, process-tree cleanup, and host mutual-exclusion lock.
- `tools/launcher/`: C# 5 WinForms GUI (`DragonBreak.exe`), `asInvoker` manifest, embeddable Python `3.13.15` provisioner (`Bootstrap.cs`), background verification service, and offline `build.ps1`.
- `tools/qa_coc/`, `tools/first_run/`, `tools/uia/`: pinned `1.7.104` SKSE native plugins (`ModOpsQACoc.dll`, `ModOpsFirstRun.dll`) and UI Automation driver (`Drive-Window.ps1`).
- `config/modlist-catalog.json`: 1,581-entry catalogue (`1,072` at tier `1000`, `509` at tier `1500`; `1,577` enabled across `1000` and `1500` with `scale.tier_status["1500"] = "VERIFIED"`; `4` `keep_installed` disabled; tiers above `1500` are `UNVERIFIED`); `config/modops-rules.json`: FOMOD rules.
- `config/bootstrap-lock.json`, `config/c1-presets.json`, `config/cht-dictionary.json`, `config/hotkey-defaults.json`, `config/mcm-presets.json`, `config/first-run-policy.json`, `config/synthesis-*-lock.json`: pins and data tables.
- `config/local-settings.json`: untracked overrides; path keys and derived defaults are listed in `config/local-settings.example.json`; options not listed there: `lod_after_verify` (default true; false skips the post-verify LOD run), `browser` (absolute browser path for owner download pages; env `MODOPS_BROWSER`), `service_autostart`, `models.executables`.
- `README.md`, `docs/`: guidance; `tests/`: 218 offline smoke and property files (`38,913` LOC; `tools/*.py`: 76 flat files / `32,497` LOC; combined `71,410` LOC, `78.27` mean bytes/line).

## Build, test, and size budget
```powershell
python -B tests/run_parallel.py
python -B -m unittest discover -s tests -p "test_*.py"
```
- Before committing, run `tests/run_parallel.py` under both normal `TEMP` and `8.3` short `TEMP` (Rule 05 dual-`TEMP` `<= 33.0s` gate, `0` repository `__pycache__` directories; `891` tests, including `7` precision tests in `tests/test_precision_required_settings.py`), plus `test_smoke_model_translate` (`< 90s`).
- Never run local heavy/live suites while self-hosted CI (`Skyrim-ModOps-Dev-Windows`, `.github/workflows/ci.yml`) is active (latest green `develop` baseline: `e5b1817fd5a8d7eb40de337a87440333360258b9`, CI run `47522456489`: `success`).
- Hard M1 (`v1.1.0`) ceiling: `tools/*.py <= 32,500` lines (`76` flat files / `32,497` LOC at `e5b1817fd5a8d7eb40de337a87440333360258b9`); combined `tools/*.py + tests/*.py <= 74,000` lines (`218` test files / `38,913` LOC, `71,410` combined LOC, `<= 83.3` mean bytes/line gate).
- LOC ceiling governance (`4 Hydrogen` and unanimous 3-model ruling): `M1` (`v1.1.0`) keeps `tools/*.py <= 32,500`; the post-`v1.1.0` `M2+` 6-engine consolidation may use `tools/*.py <= 36,000`. The `36,000` ceiling applies only after the `v1.1.0` tag; never merge `M2+` engine code into `M1`.

## Conventions
- Python: standard library only (`0` third-party `pip` runtime packages).
- PowerShell: 5.1-compatible, UTF-8 with BOM, never `Invoke-Expression`.
- Text files (`.py`, `.md`, `.json`, `.yml`) use LF (`\n`) line endings.
- `0` semicolon (`;`) statement separators in Python or shell scripts.
- GitHub Actions are pinned to full 40-char commit SHAs.

## Authority and safety gates
The owner authorizes all Dragon Break Workshop actions without asking: MO2, profiles, mods, plugins, SKSE/DLLs, generators, INIs, localization, game launches, and file deletion.

Mandatory protections:
- back up saves (`saves-*`) before every game launch;
- snapshot the profile, INIs, and replaced game-root files (`snapshot-*`) before installing or modifying mods;
- verify every archive and binary against its hash pin (SHA-256 / MD5, plus `1.7.104` PE/Address Library checks for SKSE binaries);
- enforce `PAID_API_BLOCKED` (free existing subscriptions only; zero paid API keys or new billing);
- require structured live receipts (`modops-verify.json`, `modops-done.json`, `modops-c1.json`, `modops-world.json`, `modops-second-go.json`) before claiming live PASS;
- run CI on each push.

Owner-only actions:
- credentials, sign-in, and CAPTCHA;
- payments and plan upgrades;
- manual Nexus website download clicks (`modops-nexus-click.html`), per Nexus ToS section 11.

## Agents and delegation
- Primary controller: Antigravity `claude-opus-5-5` whenever quota is available (tracks state, plans, reviews, integrates, and commits explicit paths).
- Parallel/continuity helpers: `gemini-4-carbon` and `gemini-4-hydrogen` with strictly disjoint file ownership; subagents and executors never run `git add`, `git commit`, `git push`, or touch the Git index.
- External review via Gemini Web (Ego Lite, plain-English prose prompts with no code blocks, diffs, or URLs): always enable Task (`任務`) mode and default to the highest reasoning level (`4 Neon` / `深入分析`) for both Chat and Task modes (`4 Carbon` architecture/schemas and `4 Hydrogen` source screening only if `4 Neon` hits a rate or quota cap).

## Git
- Edit and commit inside the designated worktree on `develop/**` branches; never edit the bare/main workspace checkout directly.
- Commit explicit file paths with an agent identity after CI mutual-exclusion check.
- Push only after the previous CI run finishes, wait for CI green, and confirm the remote SHA via `git ls-remote`.
- No force-push. Merge to `main` and tag `v1.1.0` only after B1-B8 and B7 cold-install `VERIFY_PASS` complete.

## Stop
Stop and report immediately when:
- a save backup or snapshot restore fails;
- CI fails and cannot be fixed;
- a login, CAPTCHA, or payment/account action becomes necessary;
- the game crashes with an unresolved root cause or repeats the same root cause twice.
