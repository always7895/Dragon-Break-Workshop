# Skyrim ModOps development agent contract

This repository is governed by the standing Event90 development-only policy. Development work may continue without per-gate human confirmation while all fail-closed evidence, privacy, and runtime-safety invariants remain satisfied.

## Current validated development state

- Event180 Phase F Action and Animation Scenario Runner has an independently revalidated model-only receipt.
- The corrected Event180 Phase F to Phase G non-overlap determination has an independently revalidated non-self-validating receipt.
- The canonical accepted determination receipt is `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`.
- Event181 is the next unallocated product event and is reserved only for a later bounded Phase G Visual and Lighting Configuration/QA Harness model checkpoint.
- Phase B real local Creation Kit/Papyrus capability evidence remains `OUTSTANDING_NOT_SUBSTITUTED`.
- Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`.
- Phase E, Phase F, and any future Phase G development model remain `SYNTHETIC_ISOLATED_ONLY` until separately authorized real runtime evidence exists.
- Superseded or diagnostic determination/allocation checkpoints are not accepted predecessors and may not be used to bypass the canonical receipt chain.

## Required development sequencing

1. Keep routing, implementation, receipt, and receipt-head validation separated.
2. Routing must be a workflow-only direct child of the exact accepted predecessor receipt.
3. Implementation must be exactly one direct child of routing and contain only the bounded checkpoint delta.
4. Validate the exact implementation head before creating a receipt.
5. Create a non-self-validating, single-parent, receipt-only child that binds implementation-parent bytes and never binds itself.
6. Independently validate the exact receipt-containing head.
7. Keep the checkpoint Draft and unmerged.
8. Never treat allocation, static tests, synthetic fixtures, skipped jobs, startup failures, zero-step jobs, or unassigned-runner jobs as runtime evidence or PASS.

The next product checkpoint after successful independent validation of the dedicated source-of-truth governance sync is Event181 Phase G bounded model-only allocation. That allocation may not claim runtime authorization, runtime evidence, Game/MO2 access, or operational capacity.

## Local executor / subagent role

Local executors are validation and evidence-reporting agents. They may run approved read-only validation entry points and collect bounded evidence, but they must not independently mutate protected production state, guess uninspected source changes, enter credentials, or widen runtime authority.

Source changes and fail-closed repairs are performed only through the controlled development workflow. On source, CI, or test failure, apply the narrowest development repair and rerun the affected validation plus required regressions.

## Runtime supervisor invariants

Do not weaken `pipeline_not_autorun`, `live_write_prohibited`, authorization freshness, exclusive ownership, rollback, replay safety, post-write verification, or background/cloud invocation restrictions.

Development validation does not authorize Game, MO2, or SKSE launch; runtime input injection; runtime screenshot/video/log/GPU-trace capture; filesystem/config/driver/save mutation; process termination; installation; MOD activation/deletion; LOOT or load-order apply; Formal Profile writes; or operational capacity consumption.

## Production and public-release boundary

The Event90 policy does not authorize source promotion to `main`, production merge, production writes, public release, or cloud automatic invocation.

Before any future public snapshot:

- create a clean export without inherited Git history;
- exclude local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, and project-internal development commit/head identities;
- exclude API keys, tokens, passwords, private keys, cookies, credentials, and `.env` values;
- run `scripts/check_public_privacy.py` on the clean export and fail closed on any privacy or secret finding;
- use a separate non-identifying public account or organization if public-owner anonymity is required.

Next behavior: `CONTINUE_DEVELOPMENT_AUTOMATICALLY_WITH_FAIL_CLOSED_PRODUCTION_AND_RUNTIME_BOUNDARIES`.
