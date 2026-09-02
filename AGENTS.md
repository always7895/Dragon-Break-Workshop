# Skyrim ModOps development agent contract

This repository is governed by the standing Event90 development-only policy. Development may continue without per-gate human confirmation while fail-closed evidence, privacy, topology, and runtime-safety invariants remain satisfied.

## Current validated development state

- Event180 Phase F Action and Animation Scenario Runner has independently revalidated model-only evidence.
- Historical Event180 Phase F to Phase G continuity remains bound to `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`.
- Historical Event180 source-of-truth successor binding remains bound to `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`.
- Event181 is allocated only to Phase G Visual and Lighting Configuration/QA Harness planning/model scope; the corrected Phase G model source-of-truth and Phase G to Phase H non-overlap evidence have independently revalidated.
- Historical Event181 allocation continuity remains bound to `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`.
- Event182 remains unallocated. Historical continuing-runtime evidence recorded a broader authorization state, but current executable authority is controlled by the active policy ceiling and is presently closed.
- Post-Event181 development has advanced through independently revalidated governance/quality checkpoints covering evidence retention, coverage/static analysis, dependency/SBOM/license/attestation blockades, clean-public-export qualification, progressive-QA trust/freshness, lifecycle/replacement/canary/pressure/resource/admission/enrichment/acquisition/link-resolution evidence trust, and adaptive-proposal downstream trust.
- The latest accepted development predecessor is determined dynamically: it is the most recent receipt-containing development state whose non-self-validating receipt was created only after implementation-first qualification and whose receipt-containing head then independently passed the required validation lanes. Exact private development identities belong only in canonical private evidence, not public-facing guidance or deliverables.
- Phase B's historical predecessor status `OUTSTANDING_NOT_SUBSTITUTED` remains immutable. A mixed, non-substituting real-local qualification candidate now records `papyrus_compile` and `archive_packaging` as `SUPPORTED`; `plugin_load_validate`, `plugin_authoring`, `quest_dialogue_authoring`, `navmesh_authoring`, and `facegen_generation` remain `UNKNOWN`. The candidate is accepted only from its own non-self-validating receipt-containing head after independent revalidation; local probe success alone is not an accepted predecessor and grants no ongoing access, execution, capture, mutation, capacity, promotion, merge, release, or Event182 authority.
- Phase E now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`. Phase F now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`: the isolated V4 harness observed exact locomotion, dodge, sprint, BFCO framework, combat, bounded healing, reversible interaction, camera, release, and final-state acknowledgements; 45 errors and 58 warnings from the pre-existing third-party Papyrus baseline remain disclosed and are not called clean. Phase G is `PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP`: four scene classes, PresentMon frame/FPS, VRAM/RAM telemetry, renderer logs, and visual anomaly review passed their observed bounds, but auditable draw-call and non-proxy shader-compilation-time measurements remain outstanding. Accepted Event179–181 models remain historical synthetic/model evidence and do not substitute for these runtime results. Historical receipts that recorded `RUNTIME_UNKNOWN` remain immutable evidence of their own earlier state.
- Windows race qualification V3 is `QUALIFIED_PINNED_ATTESTED_UCRT64`. Its canonical non-self-validating receipt is `config/post-event181-windows-race-qualification-v3-validation-receipt.json`; the receipt was created only after the exact implementation head completed all three required jobs, and the later receipt-containing head independently completed the same three jobs with no skipped, startup-failed, zero-step, stale-head, or non-success result. Historical no-toolchain and failed diagnostic attempts remain failure evidence and are not accepted PASS states.
- The current development source tree remains `PUBLIC_SNAPSHOT_BLOCKED` / `EXPECTED_FAIL_CLOSED` for public privacy qualification.
- Superseded, diagnostic, topology-invalid, stale-lineage, failed-receipt, or pre-governance checkpoints are not accepted predecessors.

## Effective runtime authority ceiling (controlling)

Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling.

The active policy ceiling is the exact `safety_boundary` in `config/project-event-registry.json`. Historical capability evidence is not current executable authority. Missing, malformed, duplicate-key, unknown-action, stale, or unbound active-policy input fails closed. Never infer current runtime authority from an older receipt, attestation, runtime PASS, model, or prose instruction preserved as history.

`CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` because every current registry safety-boundary bit is false. Event182 allocation/execution, Skyrim/MO2/SKSE/CK/Papyrus access or launch, runtime input/capture, installation, filesystem/config/save/shader mutation, process termination, MOD activation/deletion, LOOT/load-order apply, operational-capacity consumption, source promotion, production merge, Formal Profile write, cloud automatic invocation, and public release are therefore not currently executable-authorized.

Event90 development-only repository actions—bounded source edits, branches, Draft PRs, workflows, tests, receipts, and validation—are outside this runtime safety-boundary action set and remain authorized by the standing development policy.

## Required development sequencing

1. Root each new checkpoint at the latest independently revalidated accepted predecessor that contains all canonical evidence needed by the checkpoint.
2. Keep routing, implementation, receipt, and receipt-head validation separated.
3. Routing must be a workflow-only direct child of the exact accepted predecessor receipt.
4. Implementation must be exactly one direct child of routing and contain only the bounded checkpoint delta.
5. Validate the exact implementation head before creating a receipt.
6. Create a non-self-validating, single-parent, receipt-only child that binds implementation-parent bytes and never binds itself.
7. Independently validate the exact receipt-containing head.
8. Keep checkpoints Draft and unmerged.
9. Never treat allocation, static tests, synthetic fixtures, skipped jobs, startup failures, zero-step jobs, unassigned-runner jobs, or stale lineage as runtime evidence or PASS.
10. On a fail-closed validation failure, preserve historical evidence and rebuild the narrowest valid sibling lineage rather than rewriting an accepted receipt or weakening a regression.

Historical record, non-authoritative for current executable authority: a prior explicit instruction separately authorized continuing Phase E/F/G runtime work, future Event182 allocation, Phase H, and bounded operational actions after prerequisites. That record remains immutable evidence of its own earlier state but cannot override the active policy ceiling.

## Phase G model boundary

The accepted Event181 Phase G model may describe deterministic renderer/shader/weather/lighting/postprocess/PBR identity, display/HDR/DPI/window context, reference scenes and camera fixtures, visual anomaly classification, repeated-sample tolerance/confidence policy, shader warm-up versus steady-state measurement, bounded frame-time/FPS/VRAM/RAM/draw-call budgets, compatibility graphs, privacy-redacted evidence plans, readback/byte-binding plans, and replay/no-drift semantics.

It remains planning/model-only and `SYNTHETIC_ISOLATED_ONLY`. It does not authorize Game/MO2/SKSE access or launch, runtime execution, input, screenshot/video/log/GPU-trace capture, config/driver/save/filesystem mutation, shader/postprocess injection, shader/cache cleanup, process termination, or automatic aesthetic PASS. Ambiguous visual quality remains reviewed and fail closed.

## Post-Event181 release-engineering boundary

- Branch-retention classification is evidence/governance only; a deletion candidate is not deletion authority.
- Coverage/static-analysis evidence is a development non-regression baseline, not release authority.
- Dependency/SBOM/license/provenance evidence remains fail closed where license, vulnerability-scanner, advisory-database, signing, or attestation requirements are unresolved.
- The current development tree is not a publishable snapshot. A future public snapshot must come from a clean export without inherited Git history and must pass `scripts/check_public_privacy.py`.
- Any privacy or secret finding blocks publication.

## Local executor behavior

Current local executors are limited to Event90 development-only repository actions and read-only validation that does not cross the all-false runtime authority ceiling. Any future runtime or mutation action requires a separately active policy bit and all applicable preflight, ownership, rollback, replay, post-write, privacy, and evidence gates.

Historical capability evidence, non-authoritative for current execution: local executors previously operated Skyrim, MO2, SKSE, Creation Kit, Papyrus, isolated profiles/saves, bounded test input, runtime capture, dependency installation, and reversible test-only filesystem/config/load-order/plugin mutations. Those observations remain evidence and do not grant current authority.

On source, CI, or test failure, apply the narrowest fail-closed development repair and rerun the affected validation plus required regressions. Preserve historical receipt bytes and topology; rebuild a sibling direct implementation child when needed rather than stacking a repair that invalidates a one-child checkpoint contract.

## Runtime supervisor invariants

Do not weaken `pipeline_not_autorun`, `live_write_prohibited`, authorization freshness, exclusive ownership, rollback, replay safety, post-write verification, or background/cloud invocation restrictions.

## Production and public-release boundary

Current active policy authorizes none of the runtime, mutation, production, or release safety-boundary actions. Historical evidence of bounded operational-capacity use or isolated runtime/profile/MOD/load-order testing is not current authority.

Before any future public snapshot:

- create a clean export without inherited Git history;
- exclude local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, and project-internal development commit/head identities;
- exclude API keys, tokens, passwords, private keys, cookies, credentials, and `.env` values;
- run `scripts/check_public_privacy.py` on the clean export and fail closed on any privacy or secret finding;
- use a separate non-identifying public account or organization if public-owner anonymity is required.

Next behavior: `CONTINUE_EVENT90_DEVELOPMENT_ONLY_WITH_EFFECTIVE_RUNTIME_AUTHORITY_ALL_FALSE`.
