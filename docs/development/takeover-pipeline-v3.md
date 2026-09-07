# Takeover Pipeline V3

Scope: Event90 development-only. `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` remains controlling.

## Purpose

`scripts/development/Run-TakeoverPipelineV3.ps1` generalizes takeover revalidation beyond the single-checkpoint scope of V2. It dynamically extracts the routed workflow from the routing commit delta, enforces four required validation lanes (the routed workflow plus CI, CodeQL, and Reproducible Windows Build), checks single-parent Git topology, verifies registry immutability and fail-closed all-false boundary, and executes `modops-workflow-acceptance` to qualify both implementation and receipt roles.

## Parameters

- `-ReceiptPath <path>`: Path to the target validation receipt JSON.
- `-ImplementationPolicyPath <path>`: Path to the private policy JSON for the implementation role.
- `-ReceiptPolicyPath <path>`: Path to the private policy JSON for the receipt role.
- `-Repository <owner/repo>`: GitHub repository path.
- `-GoExecutable <path>`: Optional path to Go executable.
- `-TimeoutSeconds <int>`: Bounded native execution timeout (60..1800 s).

## Invariants

- Worktree must be clean.
- Active policy must remain all false.
- Zero runtime actions or target/trace launches are authorized.
- Bounded native execution owns process trees and enforces strict UTF-8 stdout/stderr.
