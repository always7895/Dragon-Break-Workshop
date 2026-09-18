# Security Policy

## Development and historical releases

This checkout is development source, not a qualified production release. Consult the [agent contract](AGENTS.md) and [project governance](docs/PROJECT_GOVERNANCE.md) for current boundaries.

The existing support policy designates the `v4.3.1` release-candidate line for security fixes and preserves the immutable `v4.3.0` RC21 runtime as a regression baseline. This documentation update neither broadens nor withdraws that support commitment. It does not certify the current checkout as a release or grant executable authority; confirm any additional supported lines with the maintainer.

## Reporting

Do not publish exploitable details, credentials, private paths, or user data in public issues. Privately report the affected version, reproducible steps, expected/actual behavior, and a minimal redacted artifact to the project owner. Never include credentials in reports or logs.

## Non-negotiable boundaries

- Event90 permits bounded repository development by agents. AI advice or receipts cannot override deterministic failures or authorize runtime actions.
- `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` remains controlling. A historical authorization or separately versioned transaction alone cannot authorize Formal MO2, Skyrim, profile, checkpoint, baseline, or control-state writes. Future runtime actions require active policy permission and all applicable scope, ownership, preflight, rollback, replay, and verification gates.
- Executables and protected trees remain hash-pinned and revalidated at execution boundaries. No unauthorized automatic cloud invocation or credential logging.
- Privacy or secret findings block publication. A future public snapshot requires a qualified clean export without inherited Git history; this policy grants no publication authority.
