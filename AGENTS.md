# Dragon Break Workshop agent guide

Dragon Break Workshop uses a small Python toolkit to take Skyrim Special Edition (runtime 1.7.104)
from zero to a modded launch
through Mod Organizer 2, with optional Traditional Chinese localization. Owner chat is in
Traditional Chinese; code, commits and docs are in English.

Owner decision 2026-11-08: keep the project minimal, install quickly and take only necessary actions.
This file replaces all earlier governance rules.

## Layout
- `tools/modops.py`: CLI for `go`, `update`, `restore` and 13 other subcommands.
- `tools/modops_{compat,conflicts,mcm,mo2,sort,stability}.py`: installed-file, profile, MCM and safety helpers.
- `tools/modops_{skylink,worldqa,xedit,translate}.py`: QA, optional native checks and CHT pipeline.
- `tools/modops_{synthesis,synthesis_install}.py`: pinned optional patch generation.
- `tools/modops_shared.py`: common hashing, JSON, atomic file writes and owned process cleanup.
- `tools/launcher/`: local C# 5 WinForms GUI, administrator manifest and offline build script.
- `config/modlist-catalog.json`: 1,557-entry catalogue (tiers above 1500 are UNVERIFIED); `config/modops-rules.json`: FOMOD rules.
- `config/cht-dictionary.json`, `config/mcm-presets.json`, `config/synthesis-*-lock.json`: data and pins.
- `config/local-settings.json`: untracked paths and options (`lod_after_verify`, default true: false skips the post-verify LOD run; `browser`, optional absolute path of the browser that opens owner download pages, env `MODOPS_BROWSER`); `README.md`/`docs/`: guidance; `tests/`: offline smoke tests.

## Build and test
```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```
CI (`.github/workflows/ci.yml`) runs only on self-hosted `Skyrim-ModOps-Dev-Windows`.
It byte-compiles Python, parses `.ps1` files with PowerShell 5.1 and runs the smoke tests.

## Conventions
- Python: standard library only.
- PowerShell: 5.1-compatible, UTF-8 BOM, no `Invoke-Expression`.
- Text files use LF line endings.
- GitHub Actions are pinned to full commit SHAs.

## Authority
The owner authorizes all Dragon Break Workshop actions without asking: MO2, profiles, mods, plugins,
SKSE/DLLs, generators, INIs, localization, game launches and file deletion.

The only protections kept:
- back up saves before each launch;
- snapshot the profile, the INIs and any replaced game-root files before installing;
- verify every download against its hash;
- run CI on each push.

Owner-only actions:
- credentials, sign-in and CAPTCHA;
- payments and plan upgrades;
- the Nexus website download click. Nexus ToS section 11 forbids automated download tools.
  The toolkit writes a click page and installs after verified files arrive.

Cost: free only. Use the existing subscriptions; no paid API keys and no new billing.

## Agents
- Controller: subscribed Claude Code Opus 5.5, tracked in `.pi/HANDOFF.md`; plans with Fable 5.2 in plain text, integrates and commits.
- Executors: Claude Sonnet 5.5 and Haiku 5.5 subagents. Executors never commit or touch the Git index.
- Reviewer: Carbon; without quota, a separate subscribed Claude Code Opus 5.5 session in its own Herdr pane, read-only; no extra review gate.
- If no executor is available, execution returns to the controller; CI must pass.

## Git
- Work on `develop/**` branches.
- Commit explicit paths with an agent identity.
- Push only after the previous CI run has finished, then confirm the remote SHA.
- No force-push.
- Merge to `main` once the game launches with the modlist.

## Stop
Stop and report only when:
- a save backup or restore fails;
- CI fails and you cannot fix it;
- a payment or account action becomes necessary;
- the game crashes and you cannot fix it.
