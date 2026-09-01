# Codex development guidance

Use the standing Event90 development-only policy and the repository root `AGENTS.md` as the controlling guidance.

## Current progression

Event181 remains allocated only to Phase G Visual and Lighting Configuration/QA Harness planning/model scope. Event182 remains unallocated and unauthorized.

Preserve Event180 and Event181 historical continuity markers at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`, `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`, and `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`. These identify immutable historical checkpoints, not the dynamically resolved current predecessor.

Post-Event181 governance/quality development has advanced beyond the original Event181 allocation sequence through multiple independently revalidated non-event checkpoints. Do not hardcode a historical checkpoint as the current predecessor. Resolve the latest accepted development predecessor from canonical private evidence: it must be the most recent receipt-containing state whose implementation passed first, whose receipt is non-self-validating and receipt-only, and whose receipt-containing head then independently passed all required validation lanes.

Phase B real local Creation Kit/Papyrus evidence remains `OUTSTANDING_NOT_SUBSTITUTED`. Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`; accepted phase models remain `SYNTHETIC_ISOLATED_ONLY`.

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

## Prohibited authority widening

Do not authorize or perform Game/MO2/SKSE access or launch, runtime execution, input injection, runtime screenshot/video/log/GPU-trace capture, filesystem/config/driver/save mutation, shader/postprocess injection, shader/cache cleanup, process termination, installation, MOD activation/deletion, LOOT/load-order apply, Formal Profile write, operational-capacity consumption, source promotion, production merge, cloud automatic invocation, Event182 allocation, or public release.

Do not independently enter credentials or reveal secret material.

## Privacy boundary

Do not introduce local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities into public-facing files or deliverables.

Before any future public snapshot, require a clean export without inherited Git history and run `scripts/check_public_privacy.py`; fail closed on every privacy or secret finding. If public owner anonymity is required, publish only from a separate non-identifying account or organization.
