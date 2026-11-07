# Skyrim-ModOps agent guide

A small Python toolkit that takes Skyrim Special Edition (runtime 1.7.104) from zero to a launched, modded game through Mod Organizer 2, with optional Traditional Chinese localization. Owner chat is in Traditional Chinese. Code, commits and docs are in English.

Owner decision 2026-11-08: keep the project minimal, install as fast as possible and take only necessary actions. This file replaces every earlier governance rule.

## Layout
- `tools/modops.py`: the CLI (`go`, `update`, `restore`, MO2 helper commands).
- `config/modlist-catalog.json`: the modlist.
- `tests/`: offline smoke tests.
- `README.md`: the user guide.

## Build and test
```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```
CI (`.github/workflows/ci.yml`) runs only on the self-hosted runner `Skyrim-ModOps-Dev-Windows`. It byte-compiles Python, parses `.ps1` files with PowerShell 5.1 and runs the smoke tests.

## Conventions
- Python: standard library only.
- PowerShell: 5.1-compatible, UTF-8 BOM, no `Invoke-Expression`.
- Text files use LF line endings.
- GitHub Actions are pinned to full commit SHAs.

## Authority
The owner authorizes everything inside Skyrim-ModOps without asking: MO2, profiles, mods, plugins, SKSE and DLLs, generators, INIs, localization, launching the game and deleting files.

The only protections kept:
- back up saves before each launch;
- snapshot the profile, the INIs and any replaced game-root files before installing;
- verify every download against its hash;
- run CI on each push.

Owner-only actions:
- credentials, sign-in and CAPTCHA;
- payments and plan upgrades;
- the Nexus website download click. Nexus ToS section 11 forbids automated download tools, so the toolkit writes a click page and installs automatically once the files arrive.

Cost: free only. Use the existing subscriptions; no paid API keys and no new billing.

## Agents
- Controller: the current Claude Code Opus session, named in `.pi/HANDOFF.md`. It plans, integrates and commits.
- Implementation executor: ChatGPT through the @deskmcp connector. Gemini through agy is optional.
- Executors never commit and never touch the Git index.
- There is no extra review gate. CI must pass.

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
