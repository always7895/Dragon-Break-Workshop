## 0.2.0-preview.4.5.0.rc.11.1 — Commit Path Qualification Policy Parity Corrective Candidate

- Rejects delivered RC11 before Windows target execution as `SUPERVISOR_POLICY_VERSION_PIN_DRIFT`.
- Restores exact Go / `supervisor-policy.json` / PowerShell 5.1 version parity at `0.2.0-preview.4.5.0.rc.11.1`.
- Adds an actual package-root policy parity test so release drift cannot hide behind synthetic-only fixtures.
- Adds exact RC11 static-failure evidence/lock and a regression verifier; RC11 target execution is prohibited.
- Adds RC10 Event 61 acceptance verifier tests for byte drift, capability drift, unsafe ZIP members, case-fold duplicate ZIP members, and accepted-matrix production-boundary drift.
- Adds a command-level read-only qualification test proving no parent evidence mutation and no write/rerun authorization.
- Adds RC11.1 launchers to both Go entry-contract validation and the independent Windows PowerShell 5.1 launcher contract.
- Preserves `PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false` and `MOD_ACTIVATION=false`.

## 0.2.0-preview.4.5.0.rc.11 — Formal Profile Activation Commit Path Qualification

- Bind exact Event 61 / RC10 Windows acceptance evidence as an immutable parent.
- Add evidence-bound read-only commit-path qualification with no MO2 transaction execution.
- Prohibit RC10, Recovery, synthetic-candidate, and modlist reruns.
- Preserve production Formal Profile write and MOD activation authorization as false.

# Changelog

## 0.2.0-preview.4.5.0.rc.10 — Formal Profile Activation Failure-Injection Recovery Requalification

- Rejects RC9 as a Windows acceptance candidate and locks the exact Event 60 failure artifact (`807FE862...DFA5D1`) as a regression fixture.
- Fixes the RC9 double-cleanup defect: successful synchronous rollback is no longer followed by a second deferred recovery attempt against the already-deleted `modlist.before.bin`.
- Adds package-local RC9 failure classification `RC9_DUPLICATE_POST_ROLLBACK_EMERGENCY_CLEANUP` and prohibits RC9 rerun.
- Retains the accepted RC8 formal-activation canary as the clean Windows write parent.
- Re-runs the same eight formal activation injected-failure scenarios; exactly the two interruption scenarios may use persisted-journal Recovery.
- Production candidate install, production formal Profile write, production MOD activation, LOOT sort/apply, and cloud calls remain prohibited.

## 0.2.0-preview.4.5.0.rc.6 — Formal Profile Activation Preflight + Transaction Candidate

- Accepts exact Event 55 RC5 Windows 8/8 failure/recovery qualification as compact parent.
- Adds byte-canonical MO2 `modlist.txt` serialization validation and exact one-entry proposed activation bytes.
- Computes package-local harmless candidate repository/formal write-sets, recovery locations, conflict/plugin/path gates without writes.
- Formal Profile write, production activation, LOOT sort/apply and cloud calls remain prohibited.

## 0.2.0-preview.4.5.0.rc.5 — Activation Failure-Injection + Recovery Qualification

- Accepts the exact Event 54 RC4 Windows isolated-activation qualification artifact as a package-local parent lock.
- Adds exactly eight expected-failure activation scenarios across MOD creation/extraction, disposable Profile clone, activation serialization, validation, process interruption and rollback interruption.
- Requires exactly two recovery-used scenarios: `SIMULATED_PROCESS_INTERRUPTION` and `ROLLBACK_INTERRUPTION`.
- Binds recovery journals to the canonical MO2/mods/profiles roots and re-derives disposable paths from a 12-hex transaction id before deletion.
- Requires every scenario to remain within its precomputed disposable MO2 write set and to restore Formal Profile, Overwrite and mods top-level inventory digests.
- Keeps Formal Profile writes, production MOD activation, LOOT candidate sort/apply, xEdit writes and cloud calls prohibited.

## 0.2.0-preview.4.5.0.rc.4 — Isolated Activation Qualification Transaction

- Accepts exact RC3 Windows Activation Target Preflight evidence as a package-local parent lock.
- Adds a real-MO2 write-capable qualification path restricted to disposable qualification MOD/Profile objects.
- Clones the Profile with `saves` / `_saves` excluded, serializes exactly one `+` activation record, validates official `+/-/*` grammar, and mandates rollback.
- Keeps the formal Profile, Overwrite, existing MOD inventory, LOOT candidate sorting, load-order apply and production activation prohibited.
- Adds ownership markers, exact MO2 write-set proof, source identity stability and recovery-journal removal gates.
- Hardens qualification rollback by rejecting symlink/reparse content, requiring exact versioned ownership markers, and refusing recursive deletion of unowned trees.
- Revalidates every cloned Profile directory with the platform reparse/symlink guard before copying.

## 0.2.0-preview.4.5.0.rc.3
- Accept the official MO2 modlist writer prefixes `+`, `-`, `*`; unknown prefixes still fail closed.
- Add exact Event 52 RC2 target-preflight failure regression evidence and lock.
- Pin the reviewed MO2 `src/profile.cpp` upstream commit in a package-local format contract.
- Preserve RC1 policy-parity regression, sealed v4.4.0 Final parent, exact LOOT Bridge lock, and all read-only boundaries.

## 0.2.0-preview.4.5.0.rc.2
- Fixed RC1 deterministic PowerShell policy-version pin drift with three-way parity.

## 0.2.0-preview.4.5.0.rc.1
- Initial Activation Target Preflight candidate; rejected on Windows installer.
