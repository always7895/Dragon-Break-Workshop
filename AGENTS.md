# Skyrim ModOps full runtime agent contract

This repository operates under OWNER_FULL_SKYRIM_AUTHORIZED policy.

Historical Event90/Event180/Event181 governance, receipts and evidence remain preserved as historical evidence only and do not restrict current owner-authorized Skyrim runtime execution.

Current owner authorization explicitly permits Skyrim/MO2/SKSE access, profile and MOD mutation, installation/update/removal, load-order changes, generators, patches, game launch and runtime QA within the Skyrim-ModOps project scope.

## Maintenance delivery discipline

Current owner execution policy: `MULTI_AGENT_COLLABORATION=ENABLED`, `PRIMARY_ORCHESTRATOR=ASTRA`, `TASK_COORDINATOR=HERDR`. Astra is the sole controller, architect, integrator and final acceptance authority. Herdr is the default delegation layer. Worker routing is explicit: Luna handles low-cost read/search/inventory/log/research/repetitive validation work; Terra handles bounded implementation, diagnosis and moderate review; Sol handles difficult root cause analysis, high-risk changes and independent checkpoint review. Qwen-family models are not permitted for Skyrim-ModOps execution, fallback or review. Any prior model-routing assignment is superseded and has no current authority. A local `.pi/MODEL_ROUTING.md` may be used only when it matches this policy; conflicting local routing must be rewritten before dispatch. Required independent checkpoint evidence is not waived or replaced by model review.

During project modernization, prioritize the actual working guidance, project-owned skills, user documentation, and workspace entry points. Do not expand an unadopted helper or test framework unless a concrete failure blocks the next deliverable. Use the smallest relevant deterministic checks and one focused review where needed; preserve failures without turning them into an unrelated development programme.

Report local working-copy updates separately from independently accepted checkpoints. Keep the checkpoint sequence below intact: an uncommitted documentation edit is not canonical acceptance. Unify the workspace entry, not the physical Git topology; preserve linked worktrees and unique evidence until each move or removal is proven safe.

## Adaptive selection strategy

Use [ADAPTIVE_BEST_AVAILABLE_POLICY](docs/development/adaptive-best-available-policy.md) at each stage. PBR, BFCO, named animation/material/UI systems and any existing MOD are replaceable candidates, never permanent requirements. Reassess current mature options for the whole modlist using the documented quality → stability → compatibility → performance → maintenance → patch complexity → Traditional Chinese → visual/gameplay coherence order. Prefer demonstrably better integrated solutions over historical brand preferences, after dependency/conflict/save-risk/compatibility and snapshot/rollback assessment. Under OWNER_FULL_SKYRIM_AUTHORIZED, approved replacement may proceed through snapshot/rollback assessment, installation, activation, removal, patching and runtime validation. Preserve historical receipts and required regressions.

## Controlling authority

**Effective Runtime Authority = Active Owner Authorization ∩ Active safety_boundary**

Current controlling owner policy:

CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=OWNER_FULL_SKYRIM_AUTHORIZED
OWNER_AUTHORIZATION_SCOPE=SKYRIM_MODOPS_ONLY

SKYRIM_ACCESS=true
MO2_ACCESS=true
SKSE_ACCESS=true
PROFILE_MUTATION=true
MOD_MUTATION=true
GENERATOR_EXECUTION=true
PATCH_WRITE=true
GAME_LAUNCH=true
RUNTIME_QA=true

The owner explicitly authorizes Skyrim-ModOps runtime execution.

Permitted actions include:
- Skyrim / SkyrimSE.exe access and launch
- MO2 read/write operation
- SKSE and SKSE plugin inspection and operation
- current profile read/write
- MOD install/update/replace/remove
- MOD enable/disable
- plugin/load-order modification
- configuration edits required by the modlist
- xEdit/patcher/generator execution
- animation/behavior generation
- LOD/shader/cache/generated-output generation
- Traditional Chinese localization deployment
- font/UI/MCM modification
- runtime logging and crash analysis
- performance/stability/visual QA
- snapshot, rollback and restore

Historical Event90 development-only restrictions are SUPERSEDED for current Skyrim-ModOps execution.

Historical receipts remain immutable evidence but are not current operational restrictions.

Runtime work must preserve rollback, post-write verification, evidence, and project scope boundaries.

CURRENT_RUNTIME_BEHAVIOR=CONTINUE_SKYRIM_MODOPS_FULL_AUTOPILOT
## Required checkpoint sequence

1. Root at the exact accepted predecessor receipt; create a workflow-only routing direct child.
2. Create one bounded implementation direct child only.
3. Qualify the exact implementation **before** receipt creation.
4. Create one single-parent, receipt-only child binding implementation-parent bytes—never itself.
5. Independently validate the receipt-containing head; retain Draft/unmerged status.

Skips, startup failures, zero-step or unassigned-runner jobs, and stale evidence are not PASS. Static tests and synthetic fixtures can pass only their declared development scope; neither those results nor allocation establish runtime evidence or runtime PASS. On failure preserve history and make the narrowest sibling repair; never rewrite accepted receipts or weaken regressions.

## Runtime and model safeguards

Retain `pipeline_not_autorun`, `live_write_prohibited`, authorization freshness, exclusive ownership, rollback, replay safety, post-write verification, and background/cloud restrictions. Formal Profile and real saves remain protected.

Phase G models remain planning/model-only `SYNTHETIC_ISOLATED_ONLY`, not operational permission or automatic aesthetic PASS. Ambiguous visual quality fails closed. OWNER_FULL_SKYRIM_AUTHORIZED permits Skyrim-ModOps runtime access, execution, configuration/filesystem mutation, shader/generator operations and runtime QA when required for the project.

High-risk or irreversible changes require snapshot/rollback protection and verification. process termination, or visual-quality promotion.

## Release and privacy

Historical branch, dependency, and coverage evidence is not deletion or release permission. Unresolved supply-chain, license, scanner, or signing gates fail closed. Never simplify away historical failures, frozen evidence, or canaries.

Any future public snapshot requires a clean export without inherited Git history; exclude private absolute paths, profile/OS-account/development-owner/private repository/install/workflow/job/check-suite/artifact/internal-head identities and all secrets or `.env` values. Run `scripts/check_public_privacy.py`; any finding blocks publication. Use a separate non-identifying public owner when anonymity is required.
