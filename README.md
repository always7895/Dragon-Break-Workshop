# Skyrim ModOps

Private tooling for the owner's Skyrim Special Edition modlist, run through Mod Organizer 2 (MO2). It covers mod updates for the current game runtime, Traditional Chinese localization, and runtime QA. This is not a release or an installation package.

[AGENTS.md](AGENTS.md) is the project contract: authority, roles, commands and delivery rules.

## Tools

| Tool | Use |
|---|---|
| `python tools/modops.py skse-scan` | Predict which SKSE plugin DLLs the loader refuses on the installed runtime |
| `python tools/modops.py nexus-check` | List newer Nexus files through the public API |
| `python tools/modops.py install` / `install-list` / `fetch-github` | Install archives into MO2 with fail-closed FOMOD selection, an SKSE gate and rollback; fetch digest-verified GitHub release assets |
| `python tools/modops.py plugins-check` | Find missing or late masters and plugins missing from `plugins.txt` |
| `python tools/modops.py overrides` / `retranslate` | Find stale overlay files after an update; rebuild a translated plugin on the new version, keeping only its text |
| `python tools/modops.py zhtw-check` | Report interface strings still in English or with Simplified-only characters |
| `python tools/modops.py snapshot` / `restore` | Copy profile lists, `ModOrganizer.ini` or mod files with a SHA256 manifest; restore only after the copies verify |
| `scripts/runtime/Invoke-QaLaunch.ps1` | One observed game launch: dialogs, SKSE logs, crash logs, formal-save check |
| `scripts/runtime/qa_pilot.py` | Drive the game from a pre-authored scenario with a local System-One vision model |

Procedures: `.claude/skills/skyrim-mod-update` and `.claude/skills/skyrim-runtime-qa`.

## Mod sources

Candidates may come from any community or author. [The source policy](docs/MOD-SOURCE-POLICY.md) keeps eligibility separate from provenance, permission, compatibility and safety checks.

The full pre-renewal state (Go supervisor, contracts, receipts) is tagged `archive/pre-renewal-20260925`. Public delivery needs a clean export and `python scripts/check_public_privacy.py --root <export dir>`.
