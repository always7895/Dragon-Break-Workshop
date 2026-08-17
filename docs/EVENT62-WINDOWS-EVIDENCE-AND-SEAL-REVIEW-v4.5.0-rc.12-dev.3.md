# v4.5.0 RC12 DEV3 — Event 62 Windows Evidence + Acceptance Seal Review

RC12 DEV3 removes the local Go/git/gh prerequisite from the Event 62 handoff while preserving the existing fail-closed acceptance boundary.

## What DEV3 adds

1. `scripts/New-v450-RC11.1-Event62-Windows-Evidence.ps1`
   - Runs only the exact RC11.1 read-only qualification chain against an extracted RC11.1 package.
   - Requires `ModOpsSupervisor.exe version` to equal `0.2.0-preview.4.5.0.rc.11.1`.
   - Requires package verification, PowerShell 5.1 compatibility, RC11 static-failure regression, RC10/Event61 parent verification, and RC11.1 commit-path qualification to pass.
   - Writes the qualification artifact outside the package root, creates the exact Event 62 acceptance JSON and manifest, and packages exactly three root ZIP members.
   - Re-runs package verification after qualification so an accidental package mutation fails closed.
   - Does not run RC10 failure injection, Recovery, synthetic candidates, modlist mutation, Formal Profile writes, MOD activation, LOOT, or cloud providers.

2. `v450-rc11.1-event62-acceptance-seal-review`
   - Reuses the strict DEV2 Event 62 evidence verifier.
   - Produces a read-only `event62-acceptance-seal-proposal.json` and an exact `v450-rc11.1-windows-acceptance-lock.proposed.json` when `--out` is supplied.
   - The lock candidate is byte-bound to the evidence SHA-256/size and qualification-report SHA-256.
   - The command has no `--seal`, `--approve`, or production-write flag.
   - It never writes the package pending state, never commits the proposed lock, and always reports `V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false`.

## One-click Windows evidence production

From the RC12 DEV3 package, run:

```bat
Run-v450-RC11.1-Event62-Windows-Evidence.cmd "C:\path\to\exact\RC11.1-package" "C:\path\to\output"
```

The output directory receives:

- `ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip`
- `Event62-Evidence-Summary.txt`
- a temporary `work` directory containing the two payload JSON files and manifest used to create the ZIP.

The ZIP itself contains exactly:

- `ARTIFACT-MANIFEST.json`
- `formal-profile-activation-commit-path-qualification.json`
- `event62-windows-acceptance.json`

## DEV3 verification and seal review

Verify without sealing:

```bat
Run-v450-RC12-DEV3-Event62-Evidence-Verify.cmd "C:\path\to\ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip"
```

Generate a read-only seal proposal:

```bat
Run-v450-RC12-DEV3-Event62-Seal-Review.cmd "C:\path\to\ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip" "C:\path\to\review-output"
```

A valid seal review means only that the exact evidence is ready to be committed as a future source acceptance lock after review. It is **not** a seal operation.

## Hard boundary

DEV3 keeps all of the following false/unavailable:

- `V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false`
- `EVENT62_LOCK_CANDIDATE_COMMITTED=false`
- `HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false`
- `PRODUCTION_COMMIT_COMMAND_AVAILABLE=false`
- `PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`
- `PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`
- `LOOT_CANDIDATE_SORT_AUTHORIZED=false`
- `LOAD_ORDER_APPLY_AUTHORIZED=false`
- `CLOUD_AUTOMATIC_INVOCATION=false`

The RC11.1 qualification command remains version-pinned. RC12 DEV3 cannot use its own binary to rerun or manufacture RC11.1 qualification evidence.
