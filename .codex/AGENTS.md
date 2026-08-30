# Codex development guidance

Use the standing Event90 development-only policy and the repository root `AGENTS.md` as the controlling guidance.

## Current progression

Event181 is allocated to Phase G Visual and Lighting Configuration/QA Harness planning/model scope through the independently revalidated allocation receipt at `config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json`.

Event180 Phase F and the corrected non-overlap evidence at `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json` remain preserved historical continuity evidence.

The accepted allocation predecessor is the independently revalidated successor-binding receipt at `config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json`. Event182 is the next unallocated product identity and is not authorized.

After the dedicated canonical post-allocation source-of-truth governance sync independently revalidates, continue with an Event181 Phase G synthetic/isolated model implementation; do not allocate Event182 as a shortcut.

Phase B real local Creation Kit/Papyrus evidence remains `OUTSTANDING_NOT_SUBSTITUTED`. Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`. Phase G remains `SYNTHETIC_ISOLATED_ONLY`.

## Development behavior

- Continue development without per-gate human confirmation while fail-closed invariants hold.
- Use workflow-only routing, one direct bounded implementation child, implementation validation, receipt-only child, and independent receipt-head validation.
- Keep Draft checkpoints unmerged.
- On source, CI, or test failure, make the narrowest fail-closed development repair and rerun validation.
- Replace a failed direct implementation with a corrected sibling direct child when the topology contract requires one implementation child; do not stack a repair commit that falsifies topology.
- Do not reuse superseded, diagnostic, topology-invalid, or pre-governance checkpoints as accepted predecessors.
- Do not substitute static or synthetic evidence for missing real runtime evidence.
- Do not treat skipped, startup-failed, zero-step, or unassigned-runner jobs as PASS.
- Preserve exact byte/evidence bindings and immutable historical receipt bytes.

## Prohibited authority widening

Do not authorize or perform Game/MO2/SKSE access or launch, runtime execution, input injection, runtime screenshot/video/log/GPU-trace capture, filesystem/config/driver/save mutation, shader/postprocess injection, shader/cache cleanup, process termination, installation, MOD activation/deletion, LOOT/load-order apply, Formal Profile write, operational-capacity consumption, source promotion, production merge, cloud automatic invocation, Event182 allocation, or public release.

Do not independently enter credentials or reveal secret material.

## Privacy boundary

Do not introduce local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities into public-facing files or deliverables.

Before any future public snapshot, require a clean export without inherited Git history and run `scripts/check_public_privacy.py`; fail closed on every privacy or secret finding.
