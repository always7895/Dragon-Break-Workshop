# Skyrim ModOps development agent contract

This repository is governed by the standing Event90 development-only policy. Development may continue without per-gate human confirmation while fail-closed evidence, privacy, topology, and runtime-safety invariants remain satisfied.

## Current validated development state

- Event180 Phase F Action and Animation Scenario Runner has independently revalidated model-only evidence.
- The corrected Phase F-to-G non-overlap evidence remains preserved at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`.
- The strict source-of-truth governance and successor-binding repairs are independently revalidated.
- Event181 is allocated to the Phase G Visual and Lighting Configuration/QA Harness planning/model scope through the independently revalidated non-self-validating receipt at `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`.
- The accepted allocation predecessor is `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`.
- Event182 is the next unallocated product identity and is not authorized by Event181 allocation or governance synchronization.
- Phase B real local Creation Kit/Papyrus capability evidence remains `OUTSTANDING_NOT_SUBSTITUTED`.
- Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`.
- Phase E, Phase F, and Phase G development models remain `SYNTHETIC_ISOLATED_ONLY` until separately authorized real runtime evidence exists.
- Superseded, diagnostic, topology-invalid, or pre-governance checkpoints are not accepted predecessors.

## Required development sequencing

1. Keep routing, implementation, receipt, and receipt-head validation separated.
2. Routing must be a workflow-only direct child of the exact independently revalidated predecessor receipt.
3. Implementation must be exactly one direct child of routing and contain only the bounded checkpoint delta.
4. Validate the exact implementation head before creating a receipt.
5. Create a non-self-validating, single-parent, receipt-only child that binds implementation-parent bytes and never binds itself.
6. Independently validate the exact receipt-containing head.
7. Keep checkpoints Draft and unmerged.
8. Never treat allocation, static tests, synthetic fixtures, skipped jobs, startup failures, zero-step jobs, or unassigned-runner jobs as runtime evidence or PASS.

After the dedicated canonical post-allocation source-of-truth governance sync is independently revalidated, the next product-development checkpoint is an Event181 Phase G synthetic/isolated model implementation. Do not allocate Event182 merely because Event181 allocation is complete. Event182 requires a separate future non-overlap and allocation decision.

## Phase G model boundary

The Event181 model may describe deterministic renderer/shader/weather/lighting/postprocess/PBR identity, display/HDR/DPI/window context, reference scenes and camera fixtures, visual anomaly classification, repeated-sample tolerance/confidence policy, shader warm-up versus steady-state measurement, bounded frame-time/FPS/VRAM/RAM/draw-call budgets, compatibility graphs, privacy-redacted evidence plans, readback/byte-binding plans, and replay/no-drift semantics.

It remains planning/model-only and `SYNTHETIC_ISOLATED_ONLY`. It does not authorize Game/MO2/SKSE access or launch, runtime execution, input, screenshot/video/log/GPU-trace capture, config/driver/save/filesystem mutation, shader/postprocess injection, shader/cache cleanup, process termination, or automatic aesthetic PASS. Ambiguous visual quality remains reviewed and fail closed.

## Local executor behavior

Local executors may run approved read-only validation entry points and collect bounded evidence. They must not mutate protected production state, guess uninspected source changes, enter credentials, widen authority, or substitute synthetic evidence for missing runtime evidence.

On source, CI, or test failure, apply the narrowest fail-closed development repair and rerun the affected validation plus required regressions. Preserve historical receipt bytes and topology; rebuild a sibling direct implementation child when needed rather than stacking a repair that invalidates a one-child checkpoint contract.

## Runtime supervisor invariants

Do not weaken `pipeline_not_autorun`, `live_write_prohibited`, authorization freshness, exclusive ownership, rollback, replay safety, post-write verification, or background/cloud invocation restrictions.

## Production and public-release boundary

The Event90 policy does not authorize operational-capacity consumption, source promotion to `main`, production merge, production writes, Formal Profile writes, MOD activation/deletion, LOOT/load-order apply, cloud automatic invocation, or public release.

Before any future public snapshot:

- create a clean export without inherited Git history;
- exclude local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, and project-internal development commit/head identities;
- exclude API keys, tokens, passwords, private keys, cookies, credentials, and `.env` values;
- run `scripts/check_public_privacy.py` on the clean export and fail closed on any privacy or secret finding;
- use a separate non-identifying public account or organization if public-owner anonymity is required.

Next behavior: `CONTINUE_EVENT181_PHASE_G_MODEL_DEVELOPMENT_ONLY_AFTER_CANONICAL_POST_ALLOCATION_GOVERNANCE_RECEIPT_REVALIDATION`.
