# Security Policy

## Development and historical releases

This checkout is development source, not a qualified production release. The [agent contract](AGENTS.md) defines current boundaries; [project governance](docs/PROJECT_GOVERNANCE.md) is historical.

The existing support policy designates the `v4.3.1` release-candidate line for security fixes and preserves the immutable `v4.3.0` RC21 runtime as a regression baseline. This documentation update neither broadens nor withdraws that support commitment. It does not certify the current checkout as a release or grant executable authority; confirm any additional supported lines with the maintainer.

## Reporting

Do not publish exploitable details, credentials, private paths, or user data in public issues. Privately report the affected version, reproducible steps, expected/actual behavior, and a minimal redacted artifact to the project owner. Never include credentials in reports or logs.

## Non-negotiable boundaries

- Runtime work follows the owner authorization in [AGENTS.md](AGENTS.md) and its snapshot, rollback and post-write verification rules. AI advice or receipts never override deterministic failures.
- Native DLL changes stay locked and formal saves stay protected unless the owner explicitly authorizes a specific operation.
- Executables and protected trees are hash-pinned and revalidated at execution boundaries. No unauthorized automatic cloud invocation and no credential logging.
- Privacy or secret findings block publication. A public snapshot requires a qualified clean export without inherited Git history; this policy grants no publication authority.
