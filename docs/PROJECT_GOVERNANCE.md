# Project governance and event allocation

This document is the repository-level development sequencing source of truth under the standing Event90 development-only policy. Historical runtime authorization and capability records remain immutable evidence, while current executable runtime authority is controlled only by the effective-authority ceiling described below.

## Canonical event allocation state

The machine-readable allocation and active runtime-policy authority is `config/project-event-registry.json`.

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
- Event182 is the next unallocated product identity. Historical evidence recorded a later authorization state, but the current active policy ceiling does not authorize Event182 allocation, execution, or Phase H runtime action.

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

<!-- BEGIN MACHINE-READABLE SAFETY BOUNDARY MIRROR -->
safety_boundary=automatic_mod_deletion_authorized:false
safety_boundary=cloud_automatic_invocation_authorized:false
safety_boundary=config_or_driver_write_authorized:false
safety_boundary=event182_authorized:false
safety_boundary=filesystem_mutation_authorized:false
safety_boundary=formal_profile_write_authorized:false
safety_boundary=game_or_mo2_access_authorized:false
safety_boundary=game_or_mo2_execution_authorized:false
safety_boundary=installation_authorized:false
safety_boundary=loot_or_load_order_apply_authorized:false
safety_boundary=mod_activation_authorized:false
safety_boundary=operational_capacity_consumption_authorized:false
safety_boundary=process_termination_authorized:false
safety_boundary=production_merge_authorized:false
safety_boundary=public_release_authorized:false
safety_boundary=runtime_action_authorized:false
safety_boundary=runtime_capture_authorized:false
safety_boundary=runtime_input_authorized:false
safety_boundary=runtime_launch_authorized:false
safety_boundary=runtime_operational_execution_authorized:false
safety_boundary=save_or_cosave_write_authorized:false
safety_boundary=shader_or_postprocess_injection_authorized:false
safety_boundary=skse_launch_authorized:false
safety_boundary=source_promotion_authorized:false
<!-- END MACHINE-READABLE SAFETY BOUNDARY MIRROR -->

## Effective runtime authority ceiling (controlling)

Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling.

The active policy ceiling is exactly `config/project-event-registry.json` `safety_boundary`. Historical capability evidence is not current executable authority. Missing, malformed, duplicate-key, unknown-action, stale, or unbound active policy fails closed. No historical receipt, attestation, runtime PASS, model, prose instruction, or former authorization state can widen the active policy ceiling.

`CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE`. Every current safety-boundary bit is false, including Event182, Game/MO2 access/execution, SKSE/runtime launch, input/capture, installation, MOD activation/deletion, LOOT/load-order apply, filesystem/config/save/shader mutation, process termination, operational-capacity consumption, production merge, source promotion, cloud automatic invocation, Formal Profile write, and public release.

Event90 development-only repository actions—bounded source edits, branches, Draft PRs, workflows, tests, validation, and receipts—are outside the runtime safety-boundary action set and remain authorized by the standing development policy.

Allocation alone never means product completion, runtime qualification, production authority, successor-event authority, or public-release authority.

<!-- BEGIN MACHINE-READABLE CONTINUING USER AUTHORITY MIRROR -->
# HISTORICAL_NON_AUTHORITATIVE_CAPABILITY_AND_AUTHORIZATION_EVIDENCE
authority=ongoing_until_explicitly_revoked:true
authority=phase_e_runtime:true
authority=phase_f_runtime:true
authority=phase_g_runtime:true
authority=event182:true
authority=phase_h:true
authority=game_mo2_skse_ck_papyrus_access_and_launch:true
authority=isolated_profile_and_save:true
authority=automated_input:true
authority=runtime_capture_and_logs:true
authority=reversible_mutation:true
authority=dependency_installation:true
authority=process_termination:true
authority=operational_capacity_consumption:true
authority=repository_branch_commit_pr_workflow_actions:true
authority=main_modification:false
authority=production_merge:false
authority=public_release:false
<!-- END MACHINE-READABLE CONTINUING USER AUTHORITY MIRROR -->

## Current accepted transition state

Event180 Phase F has independently revalidated model-only evidence. The corrected historical non-overlap receipt remains preserved at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`. The strict source-of-truth governance repair at `config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json` and successor-binding repair at `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json` have independently revalidated receipt-containing heads.

Event181 allocation, its corrected Phase G synthetic/isolated model source of truth, and the Phase G to Phase H non-overlap determination have independently revalidated implementation and receipt-containing heads. The canonical allocation receipt remains `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`; superseded, stale-lineage, failed, or non-ancestral checkpoints are diagnostic evidence only and are not accepted predecessors.

Event181's committed model remains `SYNTHETIC_ISOLATED_ONLY`. Phase B's historical predecessor status `OUTSTANDING_NOT_SUBSTITUTED` remains immutable. Phase B now has a real-local mixed qualification candidate: `papyrus_compile` and `archive_packaging` are `SUPPORTED`, while `plugin_load_validate`, `plugin_authoring`, `quest_dialogue_authoring`, `navmesh_authoring`, and `facegen_generation` remain `UNKNOWN`. Phase E now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`. Phase F now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`: the isolated V4 harness observed exact locomotion, dodge, sprint, BFCO framework, combat, bounded healing, reversible interaction, camera, control-release, ghost-release, health-restoration, and final-position signals. The pre-existing third-party Papyrus baseline still reports 45 errors and 58 warnings, so a clean-log claim is prohibited. Phase G is `PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP`: the observed four-scene sequence, frame/FPS, VRAM/RAM, renderer, and anomaly signals pass, while auditable draw-call and non-proxy shader-compilation-time measurements remain outstanding. Historical receipts that recorded `RUNTIME_UNKNOWN` remain immutable evidence of their own earlier state. Static, synthetic, generic-hardware, or CI evidence may not promote missing real runtime evidence to supported.

Historical Event182/Phase H authorization evidence remains preserved but is not current executable authority. Event182 remains unallocated and unauthorized by the active policy ceiling.

## Post-Event181 development closure state

The latest accepted development predecessor is resolved dynamically from canonical private evidence. It must be the most recent receipt-containing state whose bounded implementation passed first, whose single-parent receipt-only child is non-self-validating, and whose receipt-containing head then independently passed every required validation lane with nonzero, non-skipped successful steps.

Post-Event181 development has independently revalidated fail-closed, selection-trusted governance/quality boundaries for:

- branch/evidence retention planning, coverage/static-analysis baselines, dependency/SBOM/license/artifact-attestation qualification, and clean-public-export qualification;
- lifecycle, replacement, canary, pressure/resource, adaptive proposal, acquisition, link-resolution, layout/materialization, and dependency/master-source trust propagation;
- replacement-set/feature ontology, typed evidence trust/freshness, scene-residency and bounded-solver evidence, deterministic archive identity, progressive QA, localization completeness, durable-PASS invalidation, and mod-set completeness audits.

Those checkpoints close development trust-propagation gaps only. They do not claim that operational inventory, solver, audit, qualification, export, runtime, mutation, production, or release actions occurred, and they grant no current authority to perform them.

Permanent branch/ruleset protection may remain unavailable under the repository plan and is not a blocker for development validation. Phase B real-local qualification was separately executed historically, and the resulting mixed evidence remains bound to its own receipt. A pinned and attested isolated UCRT64 toolchain exists, and Windows race qualification V3 has independently revalidated both its implementation head and its later receipt-containing head. Local execution evidence by itself remains insufficient to grant current runtime authority.

## Phase B real-local mixed qualification

The private evidence set records an Authenticode-valid Creation Kit 1.7.99.0 toolchain, a full official Papyrus header manifest, successful external Papyrus compilation with zero errors and zero warnings, isolated Archive.exe packaging, and an independent reopen that observed the single expected PEX entry. The Papyrus compiler emitted different PEX bytes across repeated clean compilations, so `papyrus_output_reproducible=false`; this does not invalidate the exact successful compile evidence and may not be rewritten as reproducible.

The isolated Creation Kit main window was reached and responsive. Missing-model warnings caused by the intentionally minimal shadow root are retained as evidence. No plugin load/save, plugin authoring, quest/dialogue authoring, navmesh authoring, or FaceGen generation was completed, so those five capabilities remain `UNKNOWN`. A native-root diagnostic attempt overwrote one pre-existing noncritical preloader log; preferences and new logs were moved to private evidence, the game Data contents remained unchanged, and the Data directory timestamp was restored. This side effect is retained rather than hidden.

Private paths, account identifiers, diagnostic logs, and raw local evidence remain outside the repository. Historical Phase B and continuing-runtime attestations bind sanitized evidence identities and retain their original classifications; neither is a substitute for the current active policy ceiling.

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

## Repository engineering stop boundary

The bounded non-event governance/quality tracks listed above have development receipts, but their receipts are not operational or release qualification. Further repository mutation must address a newly evidenced, non-overlapping governance defect and must use the required checkpoint topology; it may not manufacture another checkpoint solely to advance lineage.

## Windows race qualification state

Post-Event181 Windows race qualification V3 is the accepted successor to the historical `BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN` blockade. The isolated MSYS2 UCRT64 closure is pinned and attested, and the PID-reuse-safe implementation completed exact `go test -race -count=1 ./...` with non-zero package and test results. The exact implementation head then completed all three required self-hosted jobs before its single-parent receipt-only child was created; the receipt-containing head independently completed the same three required jobs.

The accepted state is therefore `QUALIFIED_PINNED_ATTESTED_UCRT64`, bound to `config/post-event181-windows-race-qualification-v3-validation-receipt.json`. Skipped steps, startup failures, zero-step jobs, stale heads, failed jobs, or an isolated package-only run never qualify the lane. Historical blockade, failed diagnostic attempts, and receipt bytes remain immutable and retain their original classifications.

Permanent branch/ruleset protection remains a repository-administration action outside development receipt authority. Phase B and runtime raw local evidence remains private; only sanitized attestations and evidence-index bindings may enter repository history. Event182 remains unallocated and currently unauthorized by the active policy ceiling.

## Public-release privacy boundary

No public snapshot is authorized. Before any future public snapshot:

- export a clean tree without inherited Git history;
- do not include local absolute paths/profile names, OS account names, development account/owner or private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities;
- do not include API keys, tokens, passwords, private keys, cookies, credentials, and `.env` values;
- run `scripts/check_public_privacy.py` against the clean export and fail closed on any privacy or secret finding;
- if public-owner anonymity is required, publish only from a separate non-identifying account or organization.

## Safety boundary

The controlling safety boundary is the all-false active registry policy. Historical evidence of broader runtime capability or authorization remains non-authoritative for current execution. Every future mutation-capable path requires a separately active policy bit plus exact scope, exclusive ownership where applicable, preflight, rollback, post-write verification, replay safety, privacy controls, and independent evidence.

Current active policy grants no source promotion or modification of `main`, production merge, protected production or Formal Profile writes, automatic production MOD deletion, credential entry, unrelated provider publishing/cloud invocation, destructive branch cleanup, Event182 execution, runtime action, or public release.
