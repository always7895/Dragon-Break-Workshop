# Project governance and event allocation

This document is the repository-level development sequencing source of truth under the standing Event90 development-only policy. It grants no production, runtime, installation, Game/MO2, destructive-cleanup, merge, cloud-automatic-invocation, or public-release authority.

## Canonical event allocation state

The machine-readable allocation authority is `config/project-event-registry.json`.

- Events 1–172 are closed historical identities and may not be reused.
- Event173 is allocated to fresh runtime-use authorization admission.
- Event174 is allocated to the runtime-operational-execution gate.
- Event175 is allocated to Local Tool Registry and Toolbar Phase A.
- Event176 is allocated to Creation Kit/Papyrus Capability Attestation Phase B.
- Event177 is allocated to Unified Runtime Settings Contract Phase C.
- Event178 is allocated to MCM and Config Adapter Engine Phase D.
- Event179 is allocated to Isolated Game Canary Supervisor Phase E.
- Event180 is allocated to Action and Animation Scenario Runner Phase F.
- Event181 is allocated to the model-only Visual and Lighting Configuration/QA Harness Phase G.
- Event182 is the next unallocated product identity; this state grants no Event182 authority.

<!-- BEGIN MACHINE-READABLE EVENT REGISTRY MIRROR -->
latest_independently_validated_event=172
active_allocation=173..173:event173-runtime-operational-execution-fresh-runtime-use-authorization-admission
active_allocation=174..174:event174-runtime-operational-execution-gate
active_allocation=175..175:event175-local-tool-registry-toolbar-phase-a
active_allocation=176..176:event176-creation-kit-papyrus-capability-attestation-phase-b
active_allocation=177..177:event177-unified-runtime-settings-contract-phase-c
active_allocation=178..178:event178-mcm-config-adapter-engine-phase-d
active_allocation=179..179:event179-isolated-game-canary-supervisor-phase-e
active_allocation=180..180:event180-action-animation-scenario-runner-phase-f
active_allocation=181..181:event181-visual-lighting-qa-harness-phase-g
next_unallocated_event=182
<!-- END MACHINE-READABLE EVENT REGISTRY MIRROR -->

Allocation alone never means product completion, runtime qualification, production authority, or public-release authority.

## Current accepted transition state

Event180 Phase F has an independently revalidated model-only receipt. The historical corrected non-overlap determination remains recorded at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`, but it is not the current allocation predecessor. The source-of-truth strict-governance repair remains recorded at `config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json`; the independently revalidated successor-binding repair at `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json` is the current allocation predecessor.

That successor-binding V4 receipt is the only accepted predecessor for the bounded Event181 Phase G allocation. Superseded, diagnostic, topology-invalid, or allocation-only checkpoints may not be used as alternate predecessors.

The following evidence states remain fail-closed:

- Phase B real local Creation Kit/Papyrus capability evidence: `OUTSTANDING_NOT_SUBSTITUTED`.
- Phase E runtime evidence: `RUNTIME_UNKNOWN`.
- Phase F runtime evidence: `RUNTIME_UNKNOWN`.
- Phase G runtime evidence: `RUNTIME_UNKNOWN`.
- Phase E, Phase F, and future Phase G development models: `SYNTHETIC_ISOLATED_ONLY`.

Static, synthetic, generic-hardware, or CI evidence may not promote any missing real runtime evidence to supported.

## Dedicated source-of-truth governance sync

This governance checkpoint is intentionally separate from the Phase G product allocation. It synchronizes repository guidance only and consumes no event identity.

The source-of-truth governance and successor-binding checkpoints have completed independent receipt-head validation. The current legal product checkpoint is the bounded Event181 Phase G Visual and Lighting Configuration/QA Harness allocation. Event181 must remain model-only and synthetic/isolated. It may not grant Game/MO2 access, runtime launch or execution, capture, input, filesystem/config/driver/save writes, shader/postprocess injection, operational capacity consumption, production promotion, or public release. Event182 remains unauthorized.

## Required checkpoint topology

Every bounded development checkpoint must preserve this sequence:

1. Start from the exact independently revalidated predecessor receipt.
2. Create a workflow-only routing child.
3. Create exactly one direct implementation child containing only the bounded implementation delta.
4. Validate the exact implementation head.
5. Create a single-parent, receipt-only child after implementation validation succeeds.
6. Bind implementation-parent bytes in the receipt; the receipt may not bind itself.
7. Independently validate the exact receipt-containing head.
8. Keep the checkpoint Draft and unmerged unless separately authorized.

Historical predecessor receipt bytes and workflow-tree identity must remain immutable. Validation chronology must prove that implementation validation completed before receipt creation and that receipt-head validation is independent.

## Phase G bounded model requirements

The Event181 Phase G model checkpoint must fail closed around:

- exact renderer, shader, weather, lighting, postprocess, PBR, display, HDR, DPI/UI-scale, resolution, refresh, and window-context identity;
- deterministic reference scenes, weather, time-of-day, interior/exterior, camera fixtures, and configuration/asset byte bindings;
- PBR material, normal, parallax, reflection, shadow, light, seam, z-fighting, flicker, missing-texture, overbright/underbright, and color-shift classification;
- bounded frametime, VRAM, draw-call, and shader-compilation budget modelling;
- deterministic replay/idempotency and protected profile/save/driver no-drift;
- privacy-redacted evidence planning without runtime capture authority;
- multiple independent runtime visual/performance signals only when separately authorized later;
- fail-closed `RUNTIME_UNKNOWN`, context drift, missing authorization, and ambiguous aesthetic outcomes.

No synthetic visual difference may be promoted to an aesthetic or runtime PASS.

## Repository engineering backlog

Development may continue on non-overlapping governance/release-engineering work, but it must not treat `next_unallocated_event=182` as Event182 authorization or bypass the Event181 validation and receipt sequence. Outstanding tracks include Windows race qualification, stable CI/ruleset planning, branch-retention governance, coverage/static-analysis baselines, dependency/SBOM/license/provenance/signing attestation, evidence trust/freshness, replacement-set/feature-ontology work, progressive QA, localization completeness, and clean public-export qualification.

Windows race evidence remains `DEFERRED_NO_GCC` until a separately qualified compatible Windows C toolchain is pinned and attested. No deferred race lane may be described as PASS.

## Public-release privacy boundary

No public snapshot is authorized. Before any future public snapshot:

- export a clean tree without inherited Git history;
- do not include local absolute paths/profile names, OS account names, development account/owner or private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities;
- do not include API keys, tokens, passwords, private keys, cookies, credentials, or `.env` values;
- run `scripts/check_public_privacy.py` against the clean export and fail closed on any privacy or secret finding;
- if public-owner anonymity is required, publish only from a separate non-identifying account or organization.

## Safety boundary

Neither the registry nor this document authorizes source promotion or production merge; Game/MO2/SKSE execution; Formal Profile or real-save access; installation, activation, deletion, LOOT/load-order application, patch application, runtime input/capture, config/driver/filesystem/save mutation, or process termination; credential entry; provider publishing; cloud automatic invocation; destructive branch cleanup; or public release.

Any later mutation-capable runtime path requires a separate exact contract, exclusive ownership, preflight, rollback, post-write verification, replay safety, privacy controls, and independent validation.
