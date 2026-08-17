# v4.4.0 RC1 Provider and Model Routing

Discovery separates `discovery_url`, `inference_base_url`, and `chat_completions_url`. Model records are canonicalized and deduplicated while preserving every source reference.

## Provider readiness

Provider inventory distinguishes catalogued, installed, reachable, authentication-context-present, adapter-validated, explicitly-enabled, and final readiness state. Credential values are never read or emitted.

## Local invocation permissions

- `live_invocation_enabled=false`: background/production invocation is disabled.
- `live_qualification_enabled=true` only for `local-llama-cpp`: bounded local inference is permitted only after the user explicitly launches a qualification or advisory-enabled plan.

## Catalog and identity controls

- model discovery accepts only documented catalog shapes;
- model catalog requests are loopback-only and proxy-free;
- DNS must resolve exclusively to loopback addresses at dial time;
- redirects cannot leave the original loopback origin;
- requested model identity is attested before and after inference;
- a non-empty response model that differs from the requested canonical identity is rejected.

## Cloud interfaces

Cloud providers remain inventory/mock-contract interfaces unless an explicit hybrid plan is launched with pinned adapters and strict read-only receipts. Discovery, installation, self-test, local attestation, and the default qualification path make no cloud calls.
