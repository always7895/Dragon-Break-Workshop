# Skyrim ModOps

[繁體中文](README-zh-TW.md) · [Documentation](docs/README.md)

Development tooling for planning Skyrim mod operations, checking inputs and collecting validation evidence. This checkout is **not a qualified production release** or an installation package.

## Current boundary

The [active registry](config/project-event-registry.json) controls authority: its runtime safety-boundary flags are currently all false. Historical capabilities, old instructions and passing development tests do not authorize game/profile operations or release.

## MOD sources

Candidates may originate from **any community or author**, not only Nexus Mods or GitHub. The [source policy](docs/MOD-SOURCE-POLICY.md) separates open eligibility from provenance, permission, compatibility and safety checks. Source-neutral offline planning does not imply an implemented downloader or execution authorization.

## Start here

- [Contributing](CONTRIBUTING.md): bounded development and required checks.
- [Agent contract](AGENTS.md) and [governance](docs/PROJECT_GOVERNANCE.md): policy and checkpoint requirements.
- [Security](SECURITY.md): private reporting and export restrictions.
- [Historical notes and corrections](docs/history/README.md): evidence, not current procedures.

The Go module declares no third-party module dependencies; this is not a claim that the whole workspace is dependency-free. See the [maintenance rationale](docs/development/documentation-maintenance.md). Public delivery requires separate clean-export, privacy and release qualification.
