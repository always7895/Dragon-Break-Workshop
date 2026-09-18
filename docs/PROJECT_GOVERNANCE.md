# Project governance and event allocation

This is the repository-level development sequencing source of truth under Event90 development-only policy. Historical runtime authorization and capability records are immutable evidence; current executable authority is only the effective-authority ceiling.

## Current adaptive selection strategy

[ADAPTIVE_BEST_AVAILABLE_POLICY](development/adaptive-best-available-policy.md) supersedes historical framework preferences for current planning: no PBR, BFCO, animation/material/UI framework or existing MOD is a permanent target. Each stage reassesses current mature candidates for the whole modlist in the documented priority order. Proven better options may replace old plans after dependency, conflict, save-risk, compatibility and snapshot/rollback review, within active authority only. Historical named-framework observations and Phase G identity requirements below retain their evidence/contract scope; they are not mandatory future technology selections. This strategy changes neither event allocation nor safety mirrors, and grants no runtime, installation, deletion, save or release authority.

## Canonical event allocation state

The machine-readable allocation and active runtime-policy authority is `config/project-event-registry.json`. Events 1–172 are closed historical identities and may not be reused. Event173 is fresh runtime-use authorization admission; Event174 runtime-operational-execution gate; Event175 Local Tool Registry and Toolbar Phase A; Event176 Creation Kit/Papyrus Capability Attestation Phase B; Event177 Unified Runtime Settings Contract Phase C; Event178 MCM and Config Adapter Engine Phase D; Event179 Isolated Game Canary Supervisor Phase E; Event180 Action and Animation Scenario Runner Phase F; and Event181 Visual and Lighting Configuration/QA Harness Phase G planning/model scope. Event182 is the next unallocated product identity; historical evidence cannot authorize its allocation, execution, or Phase H runtime action.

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

**Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling.** Historical capability evidence is not current executable authority. The active ceiling is exactly the registry `safety_boundary`; missing, malformed, duplicate-key, unknown-action, stale, or unbound input fails closed. No historical receipt, attestation, runtime PASS, model, prose, or former authorization widens it.

`CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE`. Every safety bit is false: Event182; Game/MO2 access/execution; SKSE/runtime launch; input/capture; installation; MOD activation/deletion; LOOT/load-order apply; filesystem/config/save/shader mutation; process termination; capacity; production merge; source promotion; cloud invocation; Formal Profile write; and public release. Event90 bounded source edits, branches, Draft PRs, workflows, tests, validation, and receipts are outside this runtime set and remain authorized. Allocation never means completion, runtime qualification, production, successor-event, or release authority.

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

## Accepted transition state

Event180 Phase F model-only evidence and its historical continuity receipt `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json` remain preserved. The strict source-of-truth repair `config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json`, successor-binding repair `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`, and Event181 allocation receipt `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json` retain independently revalidated receipt heads. Superseded, stale-lineage, failed, or non-ancestral checkpoints are diagnostic only.

Event181's accepted model remains `SYNTHETIC_ISOLATED_ONLY`. Phase B `OUTSTANDING_NOT_SUBSTITUTED` is immutable: its mixed real-local candidate records `papyrus_compile` and `archive_packaging` `SUPPORTED`, while `plugin_load_validate`, `plugin_authoring`, `quest_dialogue_authoring`, `navmesh_authoring`, and `facegen_generation` remain `UNKNOWN`; a local probe is neither an accepted predecessor nor continuing authority. Phase E and Phase F private real-runtime evidence are each `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`. Phase F observed locomotion, dodge, sprint, BFCO framework, combat, bounded healing, reversible interaction, camera, control-release, ghost-release, health-restoration, and final-position signals; the pre-existing third-party Papyrus baseline has 45 errors and 58 warnings and cannot be called clean. Phase G is `PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP`: four scenes, frame/FPS, VRAM/RAM, renderer, and anomaly signals passed observed bounds, but auditable draw-call and non-proxy shader-compilation-time measurements remain outstanding. Historical `RUNTIME_UNKNOWN` receipts remain immutable evidence. Static, synthetic, generic-hardware, or CI evidence cannot promote missing real runtime evidence.

## Post-Event181 closure and topology

Resolve the latest accepted predecessor dynamically from canonical private evidence: the most recent receipt-containing state whose bounded implementation passed first, whose single-parent receipt-only child is non-self-validating and binds implementation-parent bytes, and whose receipt head independently passed every required lane with nonzero, non-skipped successful steps. Post-Event181 fail-closed work covers branch/evidence retention, coverage/static analysis, dependency/SBOM/license/artifact attestation, clean-public-export, lifecycle/replacement/canary/pressure/resource/adaptive-proposal/acquisition/link-resolution/layout/materialization/dependency-master-source trust, and replacement-set/feature ontology, typed trust/freshness, scene-residency/bounded-solver, deterministic archive identity, progressive QA, localization, durable-PASS invalidation, and mod-set completeness. These close development trust gaps only; they grant no operational inventory, solver, audit, qualification, export, runtime, mutation, production, or release authority. Permanent branch/ruleset protection may be unavailable and is not a development-validation blocker.

Each bounded checkpoint must start at that predecessor, create a workflow-only routing child, exactly one bounded direct implementation child, validate it, create a single-parent receipt-only child after validation that never binds itself, independently validate the receipt head, and remain Draft/unmerged unless separately authorized. Preserve historical predecessor bytes and workflow-tree identity; chronology must prove validation before receipt and independent receipt-head validation. Replace failed direct implementations with corrected siblings, never stacked repairs.

## Phase B disclosures

Private Phase B evidence records an Authenticode-valid Creation Kit 1.7.99.0 toolchain, full official Papyrus headers, successful external Papyrus compilation with zero errors/warnings, isolated Archive.exe packaging, and independent reopen of one expected PEX. Repeated clean compilation produced different PEX bytes, so `papyrus_output_reproducible=false`; successful compilation may not be rewritten as reproducible. The isolated Creation Kit main window was responsive; minimal-shadow-root missing-model warnings remain evidence. No plugin load/save, plugin authoring, quest/dialogue, navmesh, or FaceGen work was completed, so those capabilities remain `UNKNOWN`. A native-root diagnostic overwrote one pre-existing noncritical preloader log; preferences/new logs moved to private evidence, game Data contents stayed unchanged, and its timestamp was restored. Private paths, identities, logs, and raw evidence stay outside the repository; sanitized historical attestations never substitute for the ceiling.

## Phase G model boundary

The model must fail closed around exact renderer/shader/weather/lighting/postprocess/PBR/upscaler/HDR/SDR/frame-generation/color-profile/display/monitor/DPI/UI-scale/resolution/refresh/window/driver-override identities; deterministic scene/cell/weather/time/camera/player/NPC/RNG/particle/warm-up fixtures and configuration/asset byte bindings; reviewed stability/balanced/quality/performance profiles without automatic aesthetic authority; PBR/material/normal/parallax/reflection/shadow/light consistency and missing-texture/black-face/seam/z-fighting/flicker/clipping/exposure/drift classification; repeated-sample tolerance/confidence/nondeterminism with warm-up separated from steady state; frame-time/FPS/VRAM/RAM/draw-call/shader-compilation budgets; ENB/ReShade/Community Shaders/upscaler/HDR/frame-generation/color-profile/driver mutual-exclusion and compatibility graphs; isolated cache planning requiring separate cleanup authority; privacy-redacted evidence and readback/before-after binding plans without capture/write authority; protected profile/real-save/driver/Formal Profile no-drift; replay/idempotency and independent signals only after separate authorization; and `RUNTIME_UNKNOWN`, context drift, low confidence, privacy risk, and ambiguous aesthetics. A screenshot, FPS sample, visual difference, or synthetic fixture is never automatic aesthetic or runtime PASS.

## Repository stop and Windows qualification

Non-event governance/quality receipts are not operational or release qualification. Further repository mutation requires a newly evidenced, non-overlapping governance defect, required topology, and may not manufacture lineage-only checkpoints.

Windows race V3 succeeds the historical `BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN` blockade: an isolated MSYS2 UCRT64 closure is pinned and attested; its PID-reuse-safe implementation completed `go test -race -count=1 ./...` with nonzero package/test results; the implementation and later receipt head each completed all three required self-hosted jobs. The accepted state is `QUALIFIED_PINNED_ATTESTED_UCRT64`, bound to `config/post-event181-windows-race-qualification-v3-validation-receipt.json`. Skips, startup failures, zero-step jobs, stale heads, failed jobs, or package-only runs never qualify; blockade and diagnostic evidence remain immutable. This grants no Event182 authority. Repository administration is outside receipt authority, and private raw runtime/Phase B evidence stays private.

## Public release and safety

No public snapshot is authorized. A future snapshot needs a clean export without Git history; exclusion of paths, profiles, accounts/owners, private repositories, installations, workflow/job/check-suite/artifact identities, internal heads, and secrets/`.env`; `scripts/check_public_privacy.py`; fail-closed handling of every privacy/secret finding; and a separate non-identifying owner if anonymity is required.

All-false policy controls every runtime mutation-capable path: it requires a separately active bit plus exact scope, ownership where applicable, preflight, rollback, post-write verification, replay safety, privacy controls, and independent evidence. It authorizes no source promotion or `main` modification, production merge, protected production/Formal Profile write, automatic production MOD deletion, credential entry, unrelated provider publishing/cloud invocation, destructive branch cleanup, Event182 execution, runtime action, or public release.
