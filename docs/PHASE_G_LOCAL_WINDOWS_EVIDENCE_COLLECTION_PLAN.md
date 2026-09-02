# Phase G local Windows evidence-collection plan

This development-only component prepares a static, human-reviewable plan for a later interactive Phase G measurement. It does not install an instrumentation tool, launch a game or mod manager, start a script extender, collect a trace, modify active policy, or perform any runtime action.

## Current status

The current status is `BLOCKED_PENDING_EXACT_TOOL_QUALIFICATION` until one exact instrumentation tool is independently qualified. Qualification must bind the tool identifier, version, executable bytes, distribution bytes, and provenance bytes. The tool must support D3D11 and produce both `API_EVENT_COUNT_NON_PROXY` draw-call evidence and `DRIVER_OR_RUNTIME_COMPILE_DURATION_NON_PROXY` shader-compilation evidence. Proxy counters and inferred timing are not acceptable substitutes.

## Required collection envelope

A future plan must contain at least four distinct reviewed scenes and no more than sixteen. It must use opaque identifiers rather than local paths or machine identities. Output must remain private, have a manifest and byte bindings, and prohibit network transfer. A visible preflight and an explicit interactive start are mandatory; background or cloud invocation is prohibited.

Rollback evidence must prove that the disposable workspace was removed or isolated, original and final configuration hashes match, driver state is unchanged, shader and post-processing state is unchanged, save and co-save state is unchanged, and no persistent service remains. Any missing proof keeps the plan blocked.

## Authority boundary

Producing `READY_FOR_SEPARATE_AUTHORIZATION` means only that a complete static request can be presented to a later authorization gate. It never means that installation, launch, input, capture, termination, or filesystem mutation is currently permitted. MOD activation or deletion, load-order application, Formal Profile writes, production merge, source promotion, Event182, automatic cloud invocation, and public release remain closed.

Before any future public snapshot, create a clean export without inherited Git history and run `scripts/check_public_privacy.py`. Any privacy or secret finding blocks publication.
