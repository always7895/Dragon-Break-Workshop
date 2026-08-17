# RC11 Policy-Parity Failure Classification

The originally delivered RC11 candidate is not eligible for Windows target execution.

## Observed drift

- Go build identity: `0.2.0-preview.4.5.0.rc.11`
- `config/supervisor-policy.json`: `0.2.0-preview.4.5.0.rc.10`
- `scripts/Test-PowerShell-Compatibility.ps1`: `0.2.0-preview.4.5.0.rc.10`

This violates the three-way version identity parity introduced after the RC1 installer failure. If executed, the supervisor self-test/PowerShell compatibility path must fail closed before any qualified production write.

## Disposition

- Classification: `SUPERVISOR_POLICY_VERSION_PIN_DRIFT`
- RC11 target execution: `PROHIBITED`
- RC11 acceptance: `REJECTED_PRE_TARGET`
- RC11 parent eligibility: `false`
- Corrective candidate: `0.2.0-preview.4.5.0.rc.11.1`

No RC10, Recovery, synthetic-candidate, or modlist transaction rerun is required or authorized as part of this correction.
