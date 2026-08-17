# v4.4.0 RC1 Supervisor Pipeline

```text
Deterministic core
→ Executor
→ Automated tests
→ Optional sequential local advisory council
→ Read-only reviewer
→ PASS / FAIL
```

The deterministic core remains authoritative. AI output is advisory and cannot override executable-pin failures, test failures, protected-state drift, timeout, process residue, policy violations, or any other deterministic hard failure.

## Evidence-bound receipts

Every advisory receipt uses `modops.agent-receipt.v2` and is bound to:

- job ID;
- agent/provider/model/role identity;
- deterministic evidence-context SHA-256;
- prompt SHA-256;
- deterministic request ID;
- fixed read-only and no-formal-write assertions.

A receipt from another job, context, prompt, role, or model is rejected even when its JSON shape is otherwise valid.

## Model attestation

Local OpenAI-compatible inference performs model-catalog attestation before and after each bounded request. The requested model must be present and not failed. If the response reports a model identity, it must match the requested canonical identity. Missing response-model metadata is recorded as catalog-attested rather than silently claimed as directly echoed.

## Council quorum

Council quorum counts unique canonical model identities, not routes or repeated prompts. Three unique local models require three advisory receipts and a two-of-three advisory majority. Legacy total bounds include the deterministic core, so the equivalent total is four receipts and three agreeing votes.

A single model may perform several roles sequentially, but it remains one independent advisory identity. Required advisory quorum may not silently fall back to deterministic PASS.

## Invocation policy

- background local invocation: disabled;
- explicitly launched, loopback-only local qualification: allowed;
- automatic cloud invocation: disabled;
- exception arbitration: manual, provider-neutral, and unable to override hard failures.
