# v4.5.0 RC11.1 Formal Profile Activation Commit Path Qualification

RC11.1 is the corrective candidate for the delivered RC11 package. RC11 itself is rejected before Windows target execution because its Go build identity was `0.2.0-preview.4.5.0.rc.11` while both the packaged supervisor policy and the PowerShell 5.1 compatibility gate remained pinned to RC10.

## RC11 rejection lock

- Rejected candidate: `0.2.0-preview.4.5.0.rc.11`
- Classification: `SUPERVISOR_POLICY_VERSION_PIN_DRIFT`
- Windows target execution: `PROHIBITED`
- Protected-environment write attempted during detection: `false`
- Superseded by: `0.2.0-preview.4.5.0.rc.11.1`

RC11.1 ships a compact, hash-locked regression evidence document under `fixtures/v450-rc11-failure/` and verifies it before the accepted RC10 parent.

## Event 61 parent lock

- Event: `61`
- Accepted candidate: `0.2.0-preview.4.5.0.rc.10`
- Evidence SHA-256: `568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1`
- RC10 matrix: `8/8 PASS`
- Recovery-used scenarios: `2`
- Protected targets unchanged: `true`

## Qualification model

`ACCEPTED_RC8_ATOMIC_MODLIST_REPLACE_PLUS_RC10_FAILURE_RECOVERY_PROOF`

The qualification command consumes the exact Event 61 RC10 evidence as immutable input and emits a package-external or explicitly requested package-local report. It does not execute the formal activation commit path against MO2.

## Mandatory order on Windows

1. Run `Start-Here-v450-RC11.1.cmd`.
2. Confirm package verification, PowerShell 5.1 compatibility, RC11 static-failure regression, and RC10 Windows acceptance-parent lock all pass.
3. Do **not** rerun RC10, Recovery, synthetic candidate, or modlist transactions.
4. Run `Run-v450-RC11.1-Formal-Profile-Activation-Commit-Path-Qualification.cmd` only as the explicit Event 62 qualification step.
5. Return the resulting evidence; no production authorization follows automatically.

## Safety boundary

- `PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`
- `MOD_ACTIVATION=false`
- `PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`
- `LOOT_CANDIDATE_SORT_AUTHORIZED=false`
- `LOAD_ORDER_APPLY_AUTHORIZED=false`
- `CLOUD_AUTOMATIC_INVOCATION=false`
- `RC10_RERUN=PROHIBITED`
- `RECOVERY_RERUN=PROHIBITED`
- `SYNTHETIC_CANDIDATE_RERUN=PROHIBITED`
- `MODLIST_RERUN=PROHIBITED`

A separate human-reviewed authorization gate is required before any production Formal Profile write can be considered.
