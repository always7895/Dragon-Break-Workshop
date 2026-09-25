# Skyrim ModOps full runtime agent contract

This repository operates under `OWNER_FULL_SKYRIM_AUTHORIZED`.

Historical Event90/Event180/Event181 governance, receipts, failures, routing decisions and evidence remain immutable historical evidence only. They do not restrict current owner-authorized Skyrim-ModOps execution unless an active safety boundary or current acceptance gate explicitly says otherwise.

## Current runtime authority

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

CURRENT_RUNTIME_BEHAVIOR=CONTINUE_SKYRIM_MODOPS_FULL_AUTOPILOT

The owner authorizes Skyrim-ModOps runtime execution including:

- Skyrim / SkyrimSE.exe launch and access
- MO2 read/write operations
- SKSE and SKSE plugin inspection/operation
- current profile read/write
- MOD install/update/replace/remove
- MOD enable/disable
- plugin/load-order changes
- configuration edits required by the modlist
- xEdit / patcher / generator execution
- animation and behavior generation
- LOD / shader / cache / generated-output generation
- Traditional Chinese localization deployment
- font / UI / MCM changes
- runtime logging and crash analysis
- performance / stability / visual QA
- snapshot, rollback and restore

Historical Event90 development-only restrictions are superseded for current Skyrim-ModOps execution.

Runtime work must preserve rollback, evidence integrity, post-write verification and project-scope boundaries.

---

## Multi-agent governance

MULTI_AGENT_COLLABORATION=ENABLED
PRIMARY_ORCHESTRATOR=ASTRA
TASK_COORDINATOR=HERDR

ASTRA=openai-codex/gpt-6-astra
PRIMARY_BULK_READ_ONLY=antigravity/gemini-3.8-flash
PRIMARY_IMPLEMENTATION_PRECISION_RUNTIME=openai-codex/gpt-6-luna
IMPLEMENTATION_MODEL=openai-codex/gpt-6-luna
LUNA_READ_ONLY_ONLY=false
INDEPENDENT_REVIEW_MODEL=openai-codex/gpt-6-sol
SOL_FALLBACK=openai-codex/gpt-5.6-sol
TERRA_ALLOWED=false

Astra is the sole controller, architect, orchestrator, integrator and final acceptance authority.

Herdr is the default worker lifecycle and delegation layer.

### Roles

Astra:
- architecture
- orchestration
- governance
- integration
- checkpoint authority
- final acceptance authority

Gemini 3.8 Flash:
- broad read-only repository inspection
- log triage
- topology/workflow inspection
- documentation cross-check
- evidence compression
- Web packet drafting
- repetitive read-only work

Gemini development use is authorized through the existing authenticated Google AI Pro / Antigravity subscription/account. Normal consumption of that development entitlement/quota requires no per-request USD0 proof. Development tooling usage is separate from the final product's inference architecture and cost.

Luna:
- primary implementation and precise technical repair
- source / PowerShell / Python / configuration changes
- tests, scripting, diagnosis and patching
- bounded Git delivery when the active task authorizes it
- Windows operations
- Computer Use
- Skyrim / MO2 GUI and runtime execution
- local System-One installation and qualification
- precision cross-check and ambiguity resolution when needed

Terra:
- prohibited for new Skyrim-ModOps work
- historical Terra evidence remains immutable historical evidence only

Sol:
- difficult root cause analysis
- genuinely high-risk engineering changes
- independent checkpoint review
- disputed evidence adjudication

QWEN_SKYRIM_ALLOWED=false

Qwen-family models are not permitted for Skyrim-ModOps execution, fallback, governance or review.

---

## System-One / legacy-Decider policy

LEGACY_DECIDER_PROSPECTIVE_AUTHORITY=false
LEGACY_DECIDER_RESTORE_ALLOWED=false
SYSTEM_ONE_DECIDE_ALLOWED=false

The deleted legacy Decider stack remains prohibited. Do not restore or reuse:

- decider-v8
- old Decider / Decider-System-One services
- old Decider configs
- old TabbyAPI Decider integration
- historical `system_one_decide` routing authority

Historical Decider outputs remain immutable historical evidence only.

A NEW isolated visual System-One sidecar is explicitly authorized:

NEW_ISOLATED_SYSTEM_ONE_ALLOWED=true
AUTHORIZED_SYSTEM_ONE=Mapika/decider-2b-vision
SYSTEM_ONE_ROLE=LOCAL_VISUAL_REFLEX_SYSTEM_ONE
SYSTEM_ONE_INSTALL_ROOT=D:\AI\system-one\decider-2b-vision

This authorization is only for a fresh isolated installation and does not restore legacy Decider authority.

The visual System-One sidecar may assist bounded micro-decisions, but it must never independently authorize:

- formal-save mutation
- DLL mutation
- Git push / merge
- scope expansion
- credentials / payment actions
- public release
- `FINAL_ACCEPT`
- override of JEV or Sol

If `decider-2b-vision` fails Windows, VRAM, latency, stability or safety qualification, disable it and use `Von 1.2` CPU-first as the fallback candidate. Do not run multiple System-One sidecars concurrently by default.

---

## JEV governance

JEV_CURRENT_LINEAGE_EXCEPTION=true

JEV is the prospective governance/evidence critic.

Approved integration:

JEV=pi-typesafe@0.7.1 -> typesafe_evaluate -> jev-latest

JEV_BRIDGE=pi-typesafe@0.7.1
JEV_TOOL=typesafe_evaluate
JEV_BACKEND=jev-latest

pi-typesafe is the transport/extension layer; jev-latest is the JEV backend/model.

A standalone pi-jev package or jev executable is not required.

JEV does not replace:

- owner authority
- Astra authority
- deterministic tests
- Luna implementation / precision / runtime work
- Gemini bulk read-only work
- Sol independent review
- CI
- Web review

Model-role selection is deterministic from the active owner/harness contract. JEV must not probabilistically override an already owner-pinned Gemini/Luna/Sol role.

JEV may filter optional skills, extensions and tools, and is used for:

- routing critique
- risk classification
- contradiction detection
- stale-binding detection
- evidence consistency
- scope-overclaim detection
- promotion-precondition review
- next-action recommendation

Preferred JEV result:

JEV_VERDICT=PROCEED|HOLD|REPAIR
BLOCKERS=
CONTRADICTIONS=
STALE_BINDINGS=
SCOPE_OVERCLAIMS=
NEXT_ACTION=

Keep JEV prompts compact. Do not feed complete project history when exact hashes, diffs, paths and PASS/FAIL state are sufficient.

---

## Controlling cost policy

DEFAULT_INCREMENTAL_PAID_SPEND_USD=0
FREE_ONLY=true

The default does not block the separately authorized existing Gemini development subscription/quota or the Skyrim-ModOps JEV lineage exception described below. It does not authorize unrelated purchases, new payment methods, plans, explicit paid overage, extra quota or unrelated account/project spending.

The current-lineage JEV exception is explicitly authorized without a project-local cumulative spend or request ceiling:

JEV_CURRENT_LINEAGE_EXCEPTION=true
JEV_PROJECT_BUDGET_ENFORCED=false
JEV_TOTAL_BUDGET_CAP_USD=NONE
JEV_PROJECT_REQUEST_LIMIT=NONE
JEV_PROJECT_SPEND_STOP=false

This applies only to Skyrim-ModOps lineage JEV calls through:

pi-typesafe@0.7.1 -> typesafe_evaluate -> jev-latest

Continue recording JEV request count, estimated usage/cost, token usage and actual billing status for audit. Historical USD0.05 policy/accounting remains immutable historical evidence only and is not a prospective stop condition.

Real provider/account/rate-limit/billing constraints remain mandatory. This JEV authorization does NOT authorize unrelated purchases, new payment methods, plan upgrades, paid CI, paid Gemini API usage, unrelated external APIs, unrelated TypeSafe usage, unrelated projects or new credentials.

### Authorized self-hosted development CI

DEVELOPMENT_SELF_HOSTED_CI_AUTHORIZED=true
DEVELOPMENT_CI_ZERO_COST_PROOF_REQUIRED=false
NO_NEW_EXTERNAL_CI_BILLING=true

The existing owner-controlled Skyrim-ModOps development runner is authorized for normal development CI:

runner_id=21
runner_name=Skyrim-ModOps-Dev-Windows
runner_labels=self-hosted,Windows,X64,skyrim-modops-dev

Normal use of this existing runner does not require proof that electricity, hardware or subscription economic cost is literally USD0. This is not authorization for new external CI billing. Without separate authorization, prohibit GitHub-hosted paid runner minutes, new paid CI providers, new payment methods, plan upgrades, paid overages and purchased extra runner capacity. Verify the intended private destination, runner identity/capacity and exact CI SHA; do not substitute an unqualified executor. Historical CI-cost HOLDs remain immutable evidence, not a prospective literal-USD0 admission gate for this authorized development runner.

### Authorized Gemini development usage

GEMINI_DEVELOPMENT_USE_AUTHORIZED=true
GEMINI_ZERO_COST_PROOF_REQUIRED=false
GEMINI_INCREMENTAL_COST_GATE_REQUIRED=false
GEMINI_PROVIDER=antigravity
GEMINI_MODEL=gemini-3.8-flash
GEMINI_ROUTE=EXISTING_AUTHENTICATED_GOOGLE_AI_PRO_ANTIGRAVITY

The existing authenticated subscription/account and available quota are intentionally authorized for Skyrim-ModOps development. Subscription value, quota consumption, or inability to translate entitlement into a per-request USD0 proof are not admission blockers. Do not require EXPECTED_INCREMENTAL_GEMINI_COST_USD=0 or NO_METERED_API_KEY_ROUTE=true as development role-qualification prerequisites.

This does not authorize a new payment method, another plan, explicit paid overage, purchased extra quota, an unrelated API account or unrelated project spending. Stop if such a new monetary/account action is actually required; report it separately. Luna is the primary implementation/precision/runtime worker; do not use Luna to duplicate Gemini bulk read-only work without a concrete precision or implementation need.

### Separate production inference policy

PRODUCTION_TARGET_INCREMENTAL_INFERENCE_COST_USD=0
PRODUCTION_DEFAULT_INFERENCE=LOCAL_OR_SELF_HOSTED
PRODUCTION_EXTERNAL_INFERENCE_REQUIRES_SEPARATE_AUTHORIZATION=true

The eventual product should support local/self-hosted inference without mandatory recurring external inference cost. Development Gemini use does not select Gemini or another external service for production. External cloud inference in production requires a separate explicit architecture/authorization decision. Never use production USD0 goals to block authorized development Gemini usage.

Reuse valid unchanged JEV route/gate results when possible. Do not answer-fish or repeat unchanged JEV calls merely because project-local JEV usage is uncapped.

---

## Token-efficient routing

Preferred workflow:

ASTRA
-> JEV compact governance / optional-resource critique when needed
-> GEMINI 3.8 FLASH bulk read-only
-> deterministic Git/PowerShell/Python checks
-> LUNA when bytes, precise repair, installation or runtime/GUI execution are needed
-> affected deterministic validation
-> JEV evidence consistency gate where required
-> SOL only for genuinely difficult/high-risk independent review
-> CI / Web boundaries

Use deterministic tools rather than LLM reasoning for:

- SHA256
- exact byte equality
- file counts
- Git parent relationships
- exact diffs
- process exit status
- CI terminal status
- receipt-parent binding
- remote SHA equality

Do not routinely run Gemini + Luna + Sol over the same evidence.

---

## Maintenance delivery discipline

During project modernization:

- prioritize actual working guidance, project-owned skills, user documentation and workspace entry points
- do not expand an unrelated helper/test framework unless a concrete failure blocks the next deliverable
- use the smallest relevant deterministic checks
- use one focused independent review where required
- preserve failures
- do not turn a narrow failure into an unrelated development programme
- report working-copy changes separately from accepted checkpoints
- an uncommitted documentation edit is not canonical acceptance
- preserve linked worktrees and unique evidence until move/removal safety is proven

---

## Adaptive selection strategy

Use `docs/development/adaptive-best-available-policy.md`.

PBR, BFCO, named animation/material/UI systems and existing MODs are replaceable candidates.

Selection priority:

quality
-> stability
-> compatibility
-> performance
-> maintenance
-> patch complexity
-> Traditional Chinese
-> visual/gameplay coherence

Before replacement assess:

- dependencies
- conflicts
- save risk
- compatibility
- rollback
- snapshot requirements

Approved replacements may proceed through installation, activation, removal, patching and runtime validation under OWNER_FULL_SKYRIM_AUTHORIZED.

---

## Required checkpoint sequence

1. Root at the exact accepted predecessor receipt.
2. Determine the active repository-required routing topology.
3. Create a workflow-only routing direct child when required by the active contract.
4. Create exactly one bounded implementation direct child.
5. Qualify the exact implementation before receipt creation.
6. Require implementation CI PASS before receipt creation.
7. Create exactly one single-parent receipt-only child binding implementation-parent bytes, never itself.
8. Independently validate the receipt-containing head.
9. Require receipt CI PASS.
10. Verify exact remote SHA.
11. Retain Draft/unmerged state unless separately authorized.
12. Perform required independent/Web review at the defined boundary.

Do not manufacture meaningless empty commits.

Skips, startup failures, zero-step jobs, unassigned-runner jobs, stale evidence and non-terminal CI are not PASS.

Static/synthetic results apply only to their declared scope and do not establish runtime PASS.

On failure:

- preserve history
- make the narrowest sibling repair
- requalify only affected evidence where legitimate
- never rewrite accepted receipts
- never weaken regressions

---

## Runtime safeguards

Retain applicable:

- pipeline_not_autorun
- authorization freshness
- exclusive ownership
- rollback
- replay safety
- post-write verification
- background/cloud restrictions
- protected formal profiles
- protected real saves

`live_write_prohibited` applies only where an active safety boundary specifically declares a scope prohibited. It is not a blanket contradiction of OWNER_FULL_SKYRIM_AUTHORIZED.

High-risk or irreversible changes require:

snapshot
-> rollback path
-> bounded execution
-> post-write verification
-> runtime verification where applicable

Formal saves remain protected unless the current task explicitly includes an owner-authorized operation with required snapshot/rollback controls.

Ambiguous visual-quality acceptance fails closed.

---

## Worker/session safeguards

ACTIVE_CONTROLLER_TARGET=1
MAX_ACTIVE_ENGINEERING_OR_REVIEW_WORKERS=1

Keep exactly one Astra controller.

Do not overlap controllers.

Close workers after evidence capture unless explicitly justified.

Do not /new merely because:

- model catalogs change
- Gemini quota refreshes
- JEV becomes available
- Pi patch version changes
- displayed CH is high

Use actual context utilization and observed reliability.

If actual controller context approaches approximately 90% or repeated compaction materially harms reliability:

seal migration checkpoint
-> stop old controller
-> start one successor Astra
-> reload authoritative state
-> verify ACTIVE_CONTROLLER_COUNT=1

Keep current SoL-Pi defaults during an active acceptance lane unless separately qualified:

actionFusion=true
observationPack=true
evidencePreservingReducer=false
onlineContextCompact=false

---

## Automation policy

AUTO_CONTINUE=true

Do not request owner confirmation after routine:

- deterministic PASS
- Gemini read-only PASS
- JEV PROCEED
- CI PASS
- exact SHA match
- receipt binding PASS

Stop only for a concrete hard blocker such as:

- engineering defect
- reviewed-byte mismatch
- unexpected worktree mutation
- JEV HOLD / REPAIR
- JEV authorization/client failure
- a new Gemini payment/account action actually required, or actual runtime/quota failure without valid fallback
- CI requiring unauthorized new external billing or an unqualified/unavailable runner; not the absence of literal USD0 economic-cost proof for the authorized development runner
- CI FAIL
- remote SHA mismatch
- supply-chain/license/signing/privacy blocker
- Web REPAIR / ESCALATE
- runtime crash/regression
- rollback/protection failure
- ambiguity materially affecting acceptance

Do not reopen previously qualified engineering without changed bytes, changed dependencies, new evidence or a concrete defect.

---

## Release and privacy

Historical evidence is not release permission.

Unresolved supply-chain, license, privacy scanner, signing, provenance or release-integrity gates fail closed.

Any future public snapshot requires a clean export without inherited Git history.

Exclude:

- private absolute paths
- profile identities
- OS-account identities
- development-owner identities
- private repository identities
- install identities
- workflow/job/check-suite identities
- artifact identities
- internal-head identities
- credentials
- secrets
- .env values

Run:

scripts/check_public_privacy.py

Any finding blocks publication.

Use a separate non-identifying public owner when anonymity is required.

---

## Current policy summary

OWNER_FULL_SKYRIM_AUTHORIZED=true
CURRENT_RUNTIME_BEHAVIOR=CONTINUE_SKYRIM_MODOPS_FULL_AUTOPILOT

PRIMARY_ORCHESTRATOR=ASTRA
TASK_COORDINATOR=HERDR

ASTRA=openai-codex/gpt-6-astra
PRIMARY_BULK_READ_ONLY=antigravity/gemini-3.8-flash
PRIMARY_IMPLEMENTATION_PRECISION_RUNTIME=openai-codex/gpt-6-luna
IMPLEMENTATION_MODEL=openai-codex/gpt-6-luna
LUNA_READ_ONLY_ONLY=false
INDEPENDENT_REVIEW_MODEL=openai-codex/gpt-6-sol
TERRA_ALLOWED=false

LEGACY_DECIDER_PROSPECTIVE_AUTHORITY=false
LEGACY_DECIDER_RESTORE_ALLOWED=false
NEW_ISOLATED_SYSTEM_ONE_ALLOWED=true
AUTHORIZED_SYSTEM_ONE=Mapika/decider-2b-vision
SYSTEM_ONE_ROLE=LOCAL_VISUAL_REFLEX_SYSTEM_ONE
SYSTEM_ONE_INSTALL_ROOT=D:\AI\system-one\decider-2b-vision

JEV_CURRENT_LINEAGE_EXCEPTION=true
JEV_BRIDGE=pi-typesafe@0.7.1
JEV_TOOL=typesafe_evaluate
JEV_BACKEND=jev-latest
JEV_PROJECT_BUDGET_ENFORCED=false
JEV_TOTAL_BUDGET_CAP_USD=NONE
JEV_PROJECT_REQUEST_LIMIT=NONE
JEV_PROJECT_SPEND_STOP=false

DEFAULT_INCREMENTAL_PAID_SPEND_USD=0

GEMINI_DEVELOPMENT_USE_AUTHORIZED=true
GEMINI_ZERO_COST_PROOF_REQUIRED=false
GEMINI_INCREMENTAL_COST_GATE_REQUIRED=false
GEMINI_PROVIDER=antigravity
GEMINI_MODEL=gemini-3.8-flash
GEMINI_ROUTE=EXISTING_AUTHENTICATED_GOOGLE_AI_PRO_ANTIGRAVITY

PRODUCTION_TARGET_INCREMENTAL_INFERENCE_COST_USD=0
PRODUCTION_DEFAULT_INFERENCE=LOCAL_OR_SELF_HOSTED
PRODUCTION_EXTERNAL_INFERENCE_REQUIRES_SEPARATE_AUTHORIZATION=true

QWEN_SKYRIM_ALLOWED=false

DLL_LOCK=true
FINAL_ACCEPT=false

AUTO_CONTINUE=true