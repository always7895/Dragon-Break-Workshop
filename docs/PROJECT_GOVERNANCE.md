# Project governance and event allocation

This document is a development-only sequencing contract. It grants no production, runtime, installation, Game/MO2, destructive-cleanup, merge, cloud-automatic-invocation, or public-release authority.

## Canonical event identity

- Events 1–172 are occupied historical project identities and may not be reused.
- Event172 is the latest independently revalidated historical event. Its accepted fresh runtime-use authorization request evidence remains immutable and is referenced by the machine-readable registry and development-only validation artifacts rather than reproduced here.
- Event173 is an active allocation for `event173-runtime-operational-execution-fresh-runtime-use-authorization-admission`; its range is exactly Event173.
- The Event173 allocation is authorization-admission-only. It may support validation and admission of separately produced, independently reviewed, fresh external runtime-use authorization evidence that is exactly bound to the validated Event172 request, bounded operational capacity, planning subject, and authorization validity window. It may not mint external authorization, perform runtime operational execution, consume operational capacity, make capacity usable for installation, install or activate MODs, access or mutate Game/MO2 or filesystem state, apply LOOT/load order, write a Formal Profile, expand supervisor authority, invoke cloud automation, promote source, merge production changes, or create a public release.
- Event174 is an active allocation for `event174-runtime-operational-execution-gate`; its range is exactly Event174.
- The Event174 allocation is gate-implementation-only until a separately produced real Event173 authorization admission exists. Allocation alone cannot satisfy Event173 functional admission, cannot fabricate external authorization, cannot authorize or perform runtime operational execution, cannot consume operational capacity, and cannot make capacity usable for installation. Any later Event174 functional gate must fail closed unless it validates exact Event173 admission evidence, bounded capacity, freshness, ownership/exclusivity, preflight, rollback, post-write verification, and replay-safety requirements under a separately validated implementation contract.
- Event175 is the next unallocated project identity.
- An event identity may be allocated only after its exact predecessor receipt is independently validated, the scope is approved, and the machine-readable registry proves that no range overlaps an existing allocation.
- Every implementation and receipt checkpoint remains Draft and unmerged unless a later explicit production authorization changes that boundary.

The machine-readable authority is `config/project-event-registry.json`. Repository tests in `internal/projectgovernance` enforce duplicate-key and unknown-field rejection, closure of Events1–172 against reallocation, the canonical contiguous Event173 authorization-admission and Event174 runtime-operational-execution-gate allocations, Event175 as the next available identity, canonical input ordering, predecessor evidence continuity, canonical roadmap references, and the development-only safety boundary.

## Canonical roadmap records

- Issue #120 is the post-Event168 project-wide gap register.
- Issue #63 preserves the Creation Kit and isolated runtime-automation requirements as unnumbered phases.
- Neither issue reserves Event175 or any later event number.

## Required allocation sequence

1. Identify the exact latest independently validated receipt in development-only evidence.
2. Define one bounded successor scope and threat model.
3. Confirm that no other accepted or active allocation uses the requested number or range.
4. Update the machine registry on an isolated development branch.
5. Pass strict registry tests, full repository regression, canonical formatting, deterministic UTF-8/UTF-16 scans, `go vet`, and clean-tree verification.
6. Validate the exact implementation head before creating a non-self-validating receipt.
7. Add the receipt as a single-parent, receipt-only commit.
8. Independently validate the exact receipt-containing head.
9. Keep the checkpoint Draft and unmerged unless separately authorized.

## Event174 bounded threat model

The Event174 allocation exists only so development can implement and validate a separate runtime-operational-execution gate without weakening Event173 authorization-admission controls. The gate must fail closed against absent, synthetic, revoked, expired, partial, non-independent, widened, drifted, replayed, unknown-field, or evidence-reusing authorization/admission inputs. It must not treat unit-test fixtures as external authorization, must not infer runtime authority from allocation or implementation validation, and must not perform filesystem/Game/MO2 observation or mutation during development qualification. Any later mutation-capable runtime path remains separately evidence-gated and must preserve exclusive ownership, deterministic preflight, rollback, post-write verification, replay safety, and supervisor authority limits.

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

## Public-release privacy boundary

Development evidence may contain private validation identities needed for fail-closed internal continuity, but those identities are not public-release material. Before any future public snapshot:

- export a clean tree without inherited Git history;
- do not include local absolute paths or profile names, OS account names, development account/owner or private-repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities in public-facing files or deliverables;
- do not include API keys, tokens, passwords, private keys, cookies, credentials, or `.env` values;
- run `scripts/check_public_privacy.py` against the clean export and fail closed on any privacy or secret finding;
- if public owner anonymity is required, publish only from a separate non-identifying account or organization.

## Safety boundary

The registry and this document do not authorize:

- source promotion or production merge;
- Game, MO2, Formal Profile, or real-save access;
- installation, activation, deletion, LOOT, load-order application, patch generation, runtime action, or process termination;
- automatic branch deletion or destructive cleanup;
- credential entry, provider publishing, cloud automatic invocation, or public release.

Any later runtime mutation requires a separate exact contract, exclusive ownership, preflight, rollback, post-write verification, replay safety, and independent validation.
