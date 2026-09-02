# Codex development guidance

Use the standing Event90 development-only policy and the repository root `AGENTS.md` as the controlling guidance.

## Current progression

Event181 remains allocated only to Phase G Visual and Lighting Configuration/QA Harness planning/model scope. Event182 remains unallocated. Historical continuing-runtime evidence recorded future Event182/Phase H authorization after prerequisites, but that earlier authorization state is not current executable authority.

Preserve Event180 and Event181 historical continuity markers at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`, `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`, and `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`. These identify immutable historical checkpoints, not the dynamically resolved current predecessor.

Post-Event181 governance/quality development has advanced beyond the original Event181 allocation sequence through multiple independently revalidated non-event checkpoints. Do not hardcode a historical checkpoint as the current predecessor. Resolve the latest accepted development predecessor from canonical private evidence: it must be the most recent receipt-containing state whose implementation passed first, whose receipt is non-self-validating and receipt-only, and whose receipt-containing head then independently passed all required validation lanes.

Phase B's historical predecessor status remains `OUTSTANDING_NOT_SUBSTITUTED`, with the later mixed real-local qualification preserved separately. Phase E now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`. Phase F now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`; the exact isolated acknowledgements pass, while pre-existing third-party Papyrus faults remain disclosed and the log is not called clean. Phase G is `PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP`: observed scene, frame/FPS, VRAM/RAM, renderer, and anomaly signals pass, but draw-call and non-proxy shader-compilation-time evidence remain outstanding. Accepted event models remain historical `SYNTHETIC_ISOLATED_ONLY` evidence and cannot substitute for runtime results. Historical receipts that recorded `RUNTIME_UNKNOWN` remain immutable evidence of their own earlier state.

Windows race qualification is `QUALIFIED_PINNED_ATTESTED_UCRT64`. The canonical non-self-validating receipt is `config/post-event181-windows-race-qualification-v3-validation-receipt.json`; it was created only after the exact implementation head passed all three required jobs, and its receipt-containing head then independently passed the same three jobs with real successful steps. The historical no-toolchain blockade and failed diagnostic attempts remain failure evidence and may not be reclassified as PASS. This qualification grants no Event182, runtime, Game/MO2, mutation, operational-capacity, merge, or release authority.

## Development behavior

- Continue development without per-gate human confirmation while fail-closed invariants hold.
- Use workflow-only routing, one direct bounded implementation child, implementation validation, receipt-only child, and independent receipt-head validation.
- Keep Draft checkpoints unmerged.
- On source, CI, or test failure, make the narrowest fail-closed development repair and rerun validation.
- Replace a failed direct implementation with a corrected sibling direct child when the topology contract requires one implementation child; do not stack a repair commit that falsifies topology.
- Do not reuse superseded, diagnostic, topology-invalid, stale-lineage, failed-receipt, or pre-governance checkpoints as accepted predecessors.
- Do not substitute static or synthetic evidence for missing real runtime evidence.
- Do not treat skipped, startup-failed, zero-step, partially successful, or unassigned-runner jobs as PASS.
- Preserve exact byte/evidence bindings and immutable historical receipt bytes.
- Keep exact private repository, development commit/head, workflow/job/check-suite/artifact, and installation identities in private evidence only; do not copy them into public-facing guidance or deliverables.

## Effective runtime authority ceiling (controlling)

Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling.

The exact active policy source is `config/project-event-registry.json`. Historical capability evidence is not current executable authority. Missing, malformed, duplicate-key, unknown-action, stale, or unbound active policy fails closed. `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` because the current registry safety boundary is all false.

Accordingly, current runtime execution, Skyrim/MO2/SKSE/CK/Papyrus access/launch, runtime input/capture, installation, filesystem/config/save/shader mutation, process termination, MOD activation/deletion, LOOT/load-order apply, operational-capacity consumption, Event182 allocation/execution, production actions, and public release are closed. Event90 development-only branch/commit/Draft-PR/workflow/test/receipt operations remain outside this runtime boundary.

## Current bounded runtime authority

Historical capability record only, non-authoritative for current execution: a prior explicit instruction authorized ongoing Phase E/F/G runtime work, Event182 and Phase H after prerequisites, Game/MO2/SKSE/CK/Papyrus access and launch, isolated profiles/saves, bounded automated input, runtime capture/logging, dependency installation, operational-capacity use, process termination, and reversible test-only filesystem/config/plugin/load-order/shader mutations. Those observations and receipts remain immutable evidence of their earlier state and do not override the active policy ceiling.

Do not independently enter credentials or reveal secret material.

## Privacy boundary

Do not introduce local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities into public-facing files or deliverables.

Before any future public snapshot, require a clean export without inherited Git history and run `scripts/check_public_privacy.py`; fail closed on every privacy or secret finding. If public owner anonymity is required, publish only from a separate non-identifying account or organization.
