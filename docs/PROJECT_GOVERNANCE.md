# Project governance and event allocation

This document is a development-only sequencing contract. It grants no production, runtime, installation, Game/MO2, destructive-cleanup, merge, or public-release authority.

## Canonical event identity

- Events 1–168 are occupied historical project identities and may not be reused.
- The latest independently revalidated development receipt is Event168 at `da1362f750411e70c9edca2c8df7fadbb1d05157`.
- Event169 is the sole active allocation for `event169-runtime-operational-execution-policy-change-request`; its range is exactly Event169. It is development-only and grants no runtime, installation, filesystem, or production authority.
- An event identity may be allocated only after its exact predecessor receipt is independently validated, the scope is approved, and the machine-readable registry proves that no range overlaps an existing allocation.
- Every implementation and receipt checkpoint remains Draft and unmerged unless a later explicit production authorization changes that boundary.

The machine-readable authority is `config/project-event-registry.json`. The repository test in `internal/projectgovernance` enforces strict JSON admission, closure of Events1–168 against reallocation, the sole canonical Event169 allocation, Event170 as the next available identity, canonical input ordering and contiguous allocation ranges, canonical roadmap references, and the development-only safety boundary.

## Canonical roadmap records

- Issue #120 is the post-Event168 project-wide gap register.
- Issue #63 preserves the Creation Kit and isolated runtime-automation requirements as unnumbered phases.
- Neither issue reserves Event169 or any later event number.

## Required allocation sequence

1. Identify the exact latest independently validated receipt.
2. Define one bounded successor scope and threat model.
3. Confirm that no other accepted or active allocation uses the requested number or range.
4. Update the machine registry on an isolated development branch.
5. Pass strict registry tests, full repository regression, canonical formatting, deterministic UTF-8/UTF-16 scans, `go vet`, and clean-tree verification.
6. Validate the exact implementation head before creating a non-self-validating receipt.
7. Add the receipt as a single-parent, receipt-only commit.
8. Independently validate the exact receipt-containing head.
9. Keep the checkpoint Draft and unmerged unless separately authorized.

## Work intentionally left unallocated

The following tracks retain requirements but have no event identities until sequencing is approved:

- Creation Kit/Papyrus tool discovery and capability attestation;
- unified settings, MCM/config adapters, canary supervision, animation scenarios, visual QA, and runtime E2E qualification;
- Windows race-runner maintenance;
- branch-retention and destructive-cleanup governance;
- coverage/static-analysis baseline;
- vulnerability, SBOM, license, signing, and artifact attestation;
- replacement-set graph and feature ontology;
- evidence trust/freshness and scene-residency modelling;
- acquisition/progressive-QA residuals;
- production promotion and public export.

## Safety boundary

The registry and this document do not authorize:

- source promotion or production merge;
- Game, MO2, Formal Profile, or real-save access;
- installation, activation, deletion, LOOT, load-order application, patch generation, runtime action, or process termination;
- automatic branch deletion or destructive cleanup;
- credential entry, provider publishing, cloud automatic invocation, or public release.

Any later mutation requires a separate exact contract, exclusive ownership, preflight, rollback, post-write verification, replay safety, and independent validation.
