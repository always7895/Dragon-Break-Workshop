# v4.4.0 RC1 supervisor pipeline reference

**Versioned product design, not a current run procedure.** Follow the [active registry](../config/project-event-registry.json) intersected with the [agent contract](../AGENTS.md) for runtime authority. This page does not configure the coding-agent harness. Current task ownership follows the single [model-routing contract](../.pi/MODEL_ROUTING.md): Astra controls architecture/integration/final acceptance; Herdr dispatches Luna for routine work, Terra for bounded implementation and Sol for difficult/high-risk review. Historical product councils below do not grant current delegation or runtime authority.

Historical pipeline: deterministic core → executor → tests → optional sequential local advisory council → read-only reviewer → PASS/FAIL. AI output cannot override pin/test failures, protected-state drift, timeout, process residue or policy violations.

## Evidence and identity

Each `modops.agent-receipt.v2` advisory receipt binds job ID, agent/provider/model/role, deterministic evidence-context and prompt SHA-256, deterministic request ID, read-only and no-formal-write assertions. Reject another job/context/prompt/role/model's receipt even if its JSON shape is valid.

Local OpenAI-compatible inference attests the catalog before and after each bounded request. The requested model must be present and not failed. A reported response model must match; absent response metadata is only catalog-attested, not directly echoed.

## Historical quorum and invocation

Quorum counts unique canonical models, not routes or repeated prompts. Three models require three advisory receipts and a two-of-three majority. Legacy totals include the deterministic core: four receipts, three agreeing votes. One model in multiple roles is still one advisory identity; missing quorum cannot fall back to deterministic PASS.

The interface disabled background local and automatic cloud invocation and offered explicitly launched loopback-only qualification. These are historical capabilities, **not current permission**. Manual provider-neutral arbitration cannot override hard failures. Neither an explicit launch nor advisory quorum grants runtime authority or independent checkpoint acceptance.
