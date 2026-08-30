# Codex development guidance

Use the standing Event90 development-only policy and the repository root `AGENTS.md` as the controlling guidance.

## Current progression

The accepted development chain has independently revalidated Event180 Phase F model evidence and a corrected Phase F to Phase G non-overlap determination. The canonical determination receipt is `config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json`.

A dedicated source-of-truth governance sync must independently validate before the next product checkpoint. After that governance receipt is independently revalidated, Event181 may be allocated only to the bounded Phase G Visual and Lighting Configuration/QA Harness model scope.

Phase B real local Creation Kit/Papyrus evidence remains `OUTSTANDING_NOT_SUBSTITUTED`. Phase E, Phase F, and Phase G runtime evidence remains `RUNTIME_UNKNOWN`. Phase E, Phase F, and any future Phase G development model remains `SYNTHETIC_ISOLATED_ONLY`.

## Development behavior

- Continue development without per-gate human confirmation while fail-closed invariants hold.
- Use workflow-only routing, one direct bounded implementation child, implementation validation, receipt-only child, and independent receipt-head validation.
- Keep Draft checkpoints unmerged.
- On source/CI/test failure, make the narrowest fail-closed development repair and rerun validation.
- Do not reuse superseded or diagnostic checkpoints as predecessors.
- Do not substitute static/synthetic evidence for missing real runtime evidence.
- Do not treat skipped, startup-failed, zero-step, or unassigned-runner jobs as PASS.
- Preserve exact byte/evidence bindings and immutable historical receipt bytes.

## Prohibited authority widening

Do not authorize or perform Game/MO2/SKSE launch, runtime input injection, runtime screenshot/video/log/GPU-trace capture, filesystem/config/driver/save mutation, process termination, installation, MOD activation/deletion, LOOT/load-order apply, Formal Profile write, operational-capacity consumption, source promotion, production merge, cloud automatic invocation, or public release.

Do not independently enter credentials or reveal secret material.

## Privacy boundary

Do not introduce local absolute paths/profile names, OS account names, development account/owner identity, private repository identity, installation identifiers, workflow/job/check-suite/artifact identifiers, or project-internal development commit/head identities into public-facing files or deliverables.

Before any future public snapshot, require a clean export without inherited Git history and run `scripts/check_public_privacy.py`; fail closed on every privacy or secret finding.
