## 0.2.0-preview.4.5.0.rc.12.dev.3 — Event 62 Windows Evidence + Acceptance Seal Review

- Add a PowerShell 5.1-compatible offline Windows Event 62 evidence producer that runs only the exact RC11.1 read-only qualification chain and requires the exact RC11.1 version identity.
- Remove the local Go/git/gh prerequisite for Event 62 evidence generation; the runner consumes an already-built exact RC11.1 Windows package and writes all artifacts outside that package.
- Re-verify the RC11.1 package after qualification and emit exactly the three DEV2-contracted ZIP members with report/acceptance SHA binding.
- Add a strict Event 62 seal policy and a read-only seal-review command that produces an exact proposed evidence path and acceptance-lock candidate without committing either.
- Bind the lock candidate to the verified evidence SHA-256/size and qualification-report SHA-256.
- Reject any direct seal/approval flag in DEV3; evidence verification and seal review remain `NOT_SEALED`.
- Keep human authorization, production commit command, Formal Profile write, MOD activation, LOOT sort/apply, and cloud automatic invocation unavailable.

## 0.2.0-preview.4.5.0.rc.12.dev.2 — Event 62 Evidence Contract + Rerun Isolation

- Add an exact, strict Event 62 / RC11.1 Windows evidence ZIP contract and read-only verifier.
- Bind Event 62 evidence to the RC11.1 qualification version, Event 61 / RC10 parent SHA, 8/8 accepted failure matrix, recovery count 2, and protected-target invariance.
- Reject traversal, Windows-drive paths, case-colliding members, special ZIP entries, duplicate/unknown JSON fields, payload hash drift, malformed timestamps, rerun claims, and any production capability grant.
- Parse and hash the same stable evidence bytes to remove the prior hash-then-reopen TOCTOU window.
- Require Event 62 acceptance timestamps to be RFC3339 UTC and not precede the qualification report timestamp.
- Hard-disable the RC10 formal-profile failure-injection dispatch after Event 61 so RC12 cannot rerun the accepted failure matrix.
- Version-pin the RC11.1 qualification command so the RC12 binary cannot rerun RC11.1 or manufacture cross-version Event 62 evidence.
- Keep verified evidence as `VERIFIED_NOT_SEALED`; exact Event 62 sealing and human authorization remain separate later gates.
- Extend GitHub push CI/CodeQL branch coverage to `develop/**`, matching the actual development-branch convention.

## 0.2.0-preview.4.5.0.rc.12.dev.1 — Production Formal Profile Write Authorization Gate Preflight

- Start the post-RC11.1 authorization-gate development line without granting any production capability.
- Add strict pending Event 62 state with duplicate-key and unknown-field rejection.
- Add a read-only authorization-gate preflight that can only return `BLOCKED_PENDING_EVENT62` until exact RC11.1 Windows acceptance is sealed.
- Add RC12 DEV1 Windows launcher contracts and policy-version parity.
- Keep human authorization artifact acceptance, production commit command, Formal Profile write, MOD activation, LOOT sort/apply, and cloud automatic invocation disabled.

## 0.2.0-preview.4.5.0.rc.11.1 — Policy Parity Corrective Candidate

- Reject delivered RC11 before target execution because the Go identity was RC11 while supervisor policy and PowerShell compatibility gate remained pinned to RC10.
- Restore Go / supervisor-policy / PowerShell identity parity at RC11.1.
- Lock exact Event 61 / RC10 acceptance and RC11 static failure regression.
- Preserve evidence-bound, read-only commit-path qualification with no production write authorization.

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
