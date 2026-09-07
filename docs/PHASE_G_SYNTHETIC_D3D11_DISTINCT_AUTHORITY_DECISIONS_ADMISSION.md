# Phase G synthetic D3D11 distinct authority decisions admission

This development-only checkpoint defines the structure of distinct authority classes and strict non-bundling rules for Phase G synthetic D3D11 operations. It is rooted at independently revalidated predecessor receipt head `062e39f9e7972bda9d2fc20a2077236a4263d41d`.

## Distinct authority classes

Four separate and independent decisions are formally required. No decision may imply, bundle, inherit, or enable another:

1. `TARGET_EXECUTION_AUTHORIZED`: authorization to execute the purpose-built benign synthetic D3D11 triangle executable only.
2. `SYNTHETIC_TRACE_AUTHORIZED`: authorization to invoke the approved graphics trace tool against the target.
3. `RUNTIME_MEASUREMENT_AUTHORIZED`: authorization to read back and record runtime draw-call / shader-compilation metrics.
4. `EVENT182_AUTHORIZED`: allocation and operational execution under Event182 governance.

All four decisions currently remain `false`. Event182 remains unallocated.

## Non-bundling and fail-closed rules

- Bundled approval is strictly prohibited: an approval cannot combine multiple authority classes into a single action.
- Transitive authority is prohibited: granting one capability does not transitively grant any prerequisite or successor capability.
- Historical evidence does not grant current authority: past observations or qualification passes do not authorize live execution.
- Partial approval grants no unapproved authority.
- Missing, ambiguous, malformed, or stale decision inputs fail closed.

## Blocker set progression

With the formal admission of the distinct authority decisions structure, `DISTINCT_AUTHORITY_DECISIONS_NOT_ADMITTED` is resolved. The remaining blocker set is:

- `ACTIVE_POLICY_ALL_FALSE`
- `FILESYSTEM_MUTATION_AUTHORITY_FALSE`
- `OUTPUT_ALLOWLIST_NOT_MATERIALIZED_OR_OWNED`
- `RUNTIME_NO_NETWORK_POSTFLIGHT_NOT_AVAILABLE`
- `TRACE_TOOL_D3D11_CAPABILITY_UNPROVEN`

Current effective runtime authority remains `ALL_FALSE`. No target execution, trace invocation, runtime capture, process termination, Skyrim/MO2/SKSE access, MOD activation, load-order apply, Formal Profile write, Event182 allocation, source promotion, production merge, cloud automatic invocation, public snapshot, or public release is authorized.
