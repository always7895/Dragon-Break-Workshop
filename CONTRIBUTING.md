# Contributing

Follow [AGENTS.md](AGENTS.md). It holds the authority, roles, build and test commands, and delivery rules; this page only summarizes the workflow.

## Small, reviewable changes

- Work on a topic branch under `develop/`, `routing/` or `validation/`. Never commit to `main` or force-push.
- Preserve other people's work, immutable receipts and failure evidence (for example the RC21 Windows evidence in `fixtures/rc21/`). Add new evidence instead of editing old evidence.
- Documentation: update the [documentation index](docs/README.md), use relative links, and keep current guidance separate from [historical records](docs/history/README.md).
- Format changed Go files. Keep Windows-facing PowerShell 5.1-compatible and keep the UTF-8 BOM on shipped launchers.
- Pin new GitHub Actions to full 40-character commit SHAs.

## Validation

Before each commit run `go vet ./...` and `go test -count=1 ./...`, plus the PowerShell compatibility and privacy tests listed in AGENTS.md. Run native commands through `scripts/development/Bounded-Native.ps1`; exit code zero does not override a failed cleanup gate.

CI runs only on the owner's self-hosted runner. Skipped, unassigned or unfinished runs are not PASS, and selected tests never replace the full suite.

## Cost and security

FREE_ONLY: no paid services, plan upgrades or GitHub-hosted runner minutes. Follow [SECURITY.md](SECURITY.md) for private reporting and export rules. Never log credentials.
