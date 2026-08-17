# Security Policy

## Supported line

The current `v4.3.1` release-candidate line receives security fixes. The accepted `v4.3.0` RC21 runtime is immutable and remains available as a regression baseline.

## Reporting

Do not publish exploitable details, credentials, private paths, or user data in a public issue. Report the affected version, exact reproducible steps, expected/actual behavior, and a minimal redacted artifact to the project owner through a private channel.

## Non-negotiable boundaries

- Cloud and local AI agents are advisory only.
- Deterministic hard failures cannot be overridden by an AI receipt.
- Formal MO2, Skyrim, profile, checkpoint, baseline, and control-state writes are prohibited unless a separately versioned transaction explicitly authorizes them.
- Credentials are never read into reports or logs.
- Executables and protected trees are hash-pinned and revalidated at execution boundaries.
