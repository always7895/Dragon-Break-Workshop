# v4.4.0 RC1 provider routing reference

**Versioned interface, not execution permission.** The [active registry](../config/project-event-registry.json) and [agent contract](../AGENTS.md) control authority: `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE`. Coding-agent routing is separate; this page neither selects providers nor prohibits all development-model use.

## Discovery and readiness

Discovery separates `discovery_url`, `inference_base_url` and `chat_completions_url`. Models are canonicalized and deduplicated without losing source references. Readiness distinguishes catalogued, installed, reachable, authentication-context-present, adapter-validated and explicitly-enabled states. Credential values are never read or emitted.

Catalog requests accept documented shapes only, use no proxy and remain loopback-only. DNS must resolve exclusively to loopback at dial time; redirects cannot leave that origin. Attest requested model identity before and after inference; reject a non-empty response model that differs from the requested canonical identity.

## Capability is not authorization

- `live_invocation_enabled=false` disables background/production invocation.
- The historical `live_qualification_enabled=true` flag for `local-llama-cpp` describes an explicit-launch interface, not current permission to invoke it.
- Cloud providers are inventory/mock-contract interfaces by default. The historical hybrid interface requires an explicitly launched plan, pinned adapters and strict read-only receipts; none authorizes cloud calls without active policy permission. Discovery, installation, self-test, local attestation and default qualification make no cloud calls; listing them here does not authorize running them.

An explicit launch or readiness flag cannot override active policy. See the [pipeline reference](SUPERVISOR-PIPELINE.md) and [historical corrections](history/README.md).
