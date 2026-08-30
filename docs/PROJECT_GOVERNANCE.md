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
- Event181 is allocated to Visual and Lighting Configuration/QA Harness Phase G planning/model scope.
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

Allocation alone never means product completion, runtime qualification, production authority, successor-event authority, or public-release authority.

## Current accepted transition state

Event180 Phase F has independently revalidated model-only evidence. The corrected historical non-overlap receipt remains preserved at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`. The strict source-of-truth governance repair at `config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json` and successor-binding repair at `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json` have independently revalidated receipt-containing heads.

Event181 allocation has independently revalidated implementation and receipt-containing heads. Its canonical allocation receipt is `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`; superseded or non-ancestral allocations are diagnostic evidence only and are not accepted predecessors.

Event181 remains `SYNTHETIC_ISOLATED_ONLY`. Phase B real local Creation Kit/Papyrus capability evidence remains `OUTSTANDING_NOT_SUBSTITUTED`; Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`. Static, synthetic, generic-hardware, or CI evidence may not promote missing real runtime evidence to supported.

Event182 is not authorized. The next development checkpoint after this dedicated canonical post-allocation governance sync is independently revalidated is an Event181 Phase G synthetic/isolated model implementation, not an Event182 allocation.

## Dedicated canonical post-allocation source-of-truth governance sync

This checkpoint synchronizes repository guidance with the independently revalidated canonical Event181 allocation. It consumes no event identity, does not alter `config/project-event-registry.json`, and grants no product, runtime, mutation, capacity, production, or release authority.

The sync is complete only after exact implementation-head validation, creation of a non-self-validating receipt-only child, and independent validation of the receipt-containing head. Until then, Event181 Phase G model implementation eligibility remains fail closed.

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

Historical predecessor receipt bytes and workflow-tree identity must remain immutable. Validation chronology must prove implementation validation completed before receipt creation and receipt-head validation is independent. Failed direct-child implementations must be replaced by corrected sibling direct children rather than hidden beneath stacked repair commits.

## Phase G bounded model requirements

The Event181 Phase G model must fail closed around:

- exact renderer, shader, weather, lighting, postprocess, PBR, upscaler, HDR/SDR, frame-generation, color-profile, display/monitor, DPI/UI-scale, resolution, refresh, window, and driver-override identities;
- deterministic scene/cell/weather/time/camera/player/NPC/RNG/particle/warm-up fixtures and configuration/asset byte bindings;
- reviewed stability/balanced/quality/performance profile models without automatic aesthetic authority;
- PBR/material/normal/parallax/reflection/shadow/light consistency and missing-texture/black-face/seam/z-fighting/flicker/clipping/exposure/drift classifications;
- repeated-sample tolerance, confidence, and nondeterminism policy with shader warm-up separated from steady-state measurement;
- bounded frame-time, FPS, VRAM, RAM, draw-call, and shader-compilation budget models;
- ENB/ReShade/Community Shaders/upscaler/HDR/frame-generation/color-profile/driver mutual-exclusion and compatibility graphs;
- isolated shader/cache output planning where cleanup requires separate evidence-bound authorization;
- privacy-redacted client-area evidence planning without runtime capture authority;
- configuration readback and before/after byte-binding planning without write authority;
- protected profile, real save, driver state, and Formal Profile no-drift;
- deterministic replay/idempotency and multiple independent runtime signals only after separate authorization;
- fail-closed `RUNTIME_UNKNOWN`, context drift, low confidence, privacy risk, and ambiguous aesthetic states.

A single screenshot, single FPS sample, visual difference, or synthetic fixture result never constitutes automatic aesthetic or runtime PASS.

## Repository engineering backlog

Development may continue on non-overlapping governance/release-engineering work, but it must not bypass Event181 model sequencing or allocate Event182 prematurely. Outstanding tracks include Windows race qualification, stable CI/ruleset planning, branch-retention governance, coverage/static-analysis baselines, dependency/SBOM/license/provenance/signing attestation, evidence trust/freshness, replacement-set/feature-ontology work, progressive QA, localization completeness, and clean public-export qualification.

Windows race evidence remains `DEFERRED_NO_GCC` until a separately qualified compatible Windows C toolchain is pinned and attested. No deferred race lane may be described as PASS.

## Public-release privacy boundary

No public snapshot is authorized. Before any future public snapshot:

- export a clean tree without inherited Git history;
- do not include local absolute paths/profile names, OS account names, development account/owner or private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities;
- do not include API keys, tokens, passwords, private keys, cookies, credentials, and `.env` values;
- run `scripts/check_public_privacy.py` against the clean export and fail closed on any privacy or secret finding;
- if public-owner anonymity is required, publish only from a separate non-identifying account or organization.

## Safety boundary

Neither the registry nor this document authorizes operational-capacity consumption, source promotion, production merge, Game/MO2/SKSE access or execution, Formal Profile or real-save access, installation, activation, deletion, LOOT/load-order application, patch application, runtime input/capture, config/driver/filesystem/save mutation, shader/postprocess injection, shader/cache cleanup, process termination, credential entry, provider publishing, cloud automatic invocation, destructive branch cleanup, Event182 allocation, or public release.

Any later mutation-capable runtime path requires a separate exact contract, exclusive ownership, preflight, rollback, post-write verification, replay safety, privacy controls, and independent validation.
