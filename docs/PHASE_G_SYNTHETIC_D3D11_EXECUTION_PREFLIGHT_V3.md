# Phase G synthetic D3D11 execution preflight V3

## Scope

This development-only planning checkpoint advances execution preflight specifications for the purpose-built benign synthetic D3D11 triangle target. It is rooted at independently revalidated predecessor receipt head `324b31c98bd7206c9c706f3339a09e087918a56b`.

## Admitted prerequisite integration

Execution Preflight V3 incorporates two critical previously admitted identities:
1. **DXGI Target Adapter LUID**: Qualified at `00000000:0000CCFC` for the RTX 5090 device (`VEN_10DE`, `DEV_2B85`), ensuring unambiguous adapter targeting.
2. **Distinct Authority Decisions Structure**: Explicitly defines four separate authority decisions (`TARGET_EXECUTION_AUTHORIZED`, `SYNTHETIC_TRACE_AUTHORIZED`, `RUNTIME_MEASUREMENT_AUTHORIZED`, `EVENT182_AUTHORIZED`), prohibiting bundled or transitive authority.

## Active blocker set

The deterministic remaining blocker set is:

- `ACTIVE_POLICY_ALL_FALSE`
- `FILESYSTEM_MUTATION_AUTHORITY_FALSE`
- `OUTPUT_ALLOWLIST_NOT_MATERIALIZED_OR_OWNED`
- `RUNTIME_NO_NETWORK_POSTFLIGHT_NOT_AVAILABLE`
- `TRACE_TOOL_D3D11_CAPABILITY_UNPROVEN`

## Execution bounds and fail-closed safety

The purpose-built benign target remains capped at 300 frames and a 15,000 ms hard execution deadline. The Nsight Systems trace collection remains capped at 15,000 ms, with an independent 30,000 ms watchdog observation window. Timeout never authorizes process termination and cannot be retried as PASS.

Current effective runtime authority remains `ALL_FALSE`. No target execution, trace invocation, runtime capture, process termination, Skyrim/MO2/SKSE access, MOD activation, load-order apply, Formal Profile write, Event182 allocation, source promotion, production merge, cloud automatic invocation, public snapshot, or public release is authorized.
