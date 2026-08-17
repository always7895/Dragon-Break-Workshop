# v4.5.0 RC12 DEV2 — Event 62 Evidence Contract

RC12 DEV2 defines the first exact machine-verifiable contract for the Windows evidence returned after the RC11.1 commit-path qualification. This contract is read-only and does not seal acceptance.

## Required ZIP member set

Exactly these three root members are permitted:

1. `ARTIFACT-MANIFEST.json`
2. `formal-profile-activation-commit-path-qualification.json`
3. `event62-windows-acceptance.json`

Directories, special entries, traversal/absolute/Windows-drive paths, backslashes, extra members and case-colliding duplicate names fail closed.

## Lineage requirements

- Candidate: `0.2.0-preview.4.5.0.rc.11.1`
- Event: `62`
- Phase: `FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION`
- Parent Event: `61`
- Parent candidate: `0.2.0-preview.4.5.0.rc.10`
- Parent evidence SHA-256: `568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1`
- Parent matrix: `8/8 PASS`
- Recovery-used scenarios: `2`
- Mode: `EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION`

The qualification report must say no commit execution, Formal Profile write, MOD activation, RC10 rerun, Recovery rerun, synthetic-candidate rerun or modlist rerun was attempted.

## Windows acceptance summary

`event62-windows-acceptance.json` must include a UTC RFC3339 `generated_at`, use schema `modops.v450-rc11.1-event62-windows-acceptance.v1`, reference the exact SHA-256 of the qualification report and assert PASS for package verification, PowerShell compatibility, RC11 static-failure regression, RC10 parent verification and commit-path qualification.

The executor state must be:

`WAITING_FOR_V450_POST_RC11_HUMAN_AUTHORIZATION_DECISION`

All production-write / activation / LOOT / cloud authorization fields must remain false.

## RC12 behavior

Use:

`Run-v450-RC12-DEV2-Event62-Evidence-Verify.cmd <Event62-Evidence.zip>`

A valid bundle produces `PASS_VERIFIED_NOT_SEALED`. It does not change `config/v450-rc11.1-windows-acceptance-pending.json`, does not create an acceptance lock, and does not accept a human authorization artifact.

RC12 DEV2 also version-pins the RC11.1 qualification command. Running the RC11.1 qualification command from an RC12 binary fails before any artifact is emitted.

Machine-readable JSON Schemas are shipped under `schemas/event62-artifact-manifest.schema.json`, `schemas/v450-formal-activation-commit-path-qualification.schema.json`, and `schemas/v450-rc11.1-event62-windows-acceptance.schema.json`. Runtime verification remains authoritative and additionally rejects duplicate case-folded JSON keys.
