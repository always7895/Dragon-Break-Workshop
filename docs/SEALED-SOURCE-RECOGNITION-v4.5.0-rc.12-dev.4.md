# v4.5.0 RC12 DEV4 — Sealed-Source Recognition Integration

RC12 DEV4 consumes the exact Event 62 source acceptance lock committed by Event 87 without granting any production capability.

## Explicit recognition gate

The existing command remains the authorization preflight:

```text
v450-production-formal-profile-write-authorization-gate-preflight
```

DEV4 adds the explicit flag:

```text
--recognize-source-seal
```

Without that flag, the DEV2/DEV3 preflight behavior is preserved. This prevents a source file from silently advancing the gate merely because it exists in the package.

With the flag, DEV4 verifies:

- `config/v450-rc11.1-windows-acceptance-lock.json` exists and has the exact RC11.1/Event 62 identity;
- the lock is marked `acceptance_sealed=true`;
- the lock points only to `fixtures/v450-rc11.1-event62/ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip`;
- the evidence ZIP is re-read and re-verified through the strict Event 62 evidence verifier;
- evidence size/SHA-256 and qualification-report SHA-256 match the committed lock;
- phase, qualification mode, executor state, and protected-target invariants match the Event 62 contract;
- human authorization is still absent;
- production authorization, Formal Profile writes, MOD activation, LOOT sort/apply, and cloud automatic invocation remain disabled.

A valid DEV4 recognition result advances only to:

```text
READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT
```

and the next gate is:

```text
REQUIRE_SEPARATE_HUMAN_AUTHORIZATION_ARTIFACT_BEFORE_ANY_PRODUCTION_WRITE
```

## One-click Windows preflight

Run:

```bat
Run-v450-RC12-DEV4-Authorization-Gate-Preflight.cmd
```

Expected marker:

```text
MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT
```

The following must remain false/unavailable:

- `HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false`
- `PRODUCTION_COMMIT_COMMAND_AVAILABLE=false`
- `PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`
- `MOD_ACTIVATION=false`
- `PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`
- `LOOT_CANDIDATE_SORT_AUTHORIZED=false`
- `LOAD_ORDER_APPLY_AUTHORIZED=false`
- `CLOUD_AUTOMATIC_INVOCATION=false`

DEV4 does not create, accept, or infer a human authorization artifact.
