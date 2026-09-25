# Skyrim ModOps

[繁體中文](README-zh-TW.md) · [Documentation](docs/README.md)

Private tooling for planning, validating and running Skyrim Special Edition modlist operations through Mod Organizer 2, including Traditional Chinese localization and runtime QA. This checkout is **not a qualified production release** or an installation package.

## Current boundary

[AGENTS.md](AGENTS.md) is the single project contract. The owner authorizes Skyrim-ModOps runtime work (`OWNER_FULL_SKYRIM_AUTHORIZED`) under snapshot, rollback and post-write verification rules. Native DLL changes stay locked, formal saves stay protected, and final acceptance, merging and public release belong to the owner. Historical receipts and older instructions are evidence, not current procedure.

## MOD sources

Candidates may come from **any community or author**, not only Nexus Mods or GitHub. The [source policy](docs/MOD-SOURCE-POLICY.md) keeps open eligibility separate from provenance, permission, compatibility and safety checks.

## Start here

- [Agent contract](AGENTS.md): authority, roles, build and test commands, delivery rules.
- [Contributing](CONTRIBUTING.md): change and validation workflow.
- [Security](SECURITY.md): private reporting and export restrictions.
- [Historical notes](docs/history/README.md): evidence, not current procedure. The full pre-renewal state is tagged `archive/pre-renewal-20260925`.

The Go module has no third-party module dependencies. Public delivery needs a separate clean export, privacy check and release qualification.
