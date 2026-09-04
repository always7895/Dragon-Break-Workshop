# Phase G synthetic D3D11 runtime-authorization prerequisite admission

## Scope

This checkpoint is development-only and receipt-rooted at `3bccb0c43b9e3651d4538bf7c667a7513007ca5e`. It prepares and validates available prerequisites without launching a target or trace tool and without changing the active policy. Its expected decision is `BLOCKED_BY_MACHINE_AUTHORITY`, not runtime authorization.

The unvalidated planning content at `45eafb3aae1f724f789f563dcab7fa8087d27ffa` is a content reference only. It is not an accepted predecessor. This sibling corrects that draft's tool-family and timeout conflicts: the accepted plan requires Nsight Systems, the `dx11` selector, `.nsys-rep` output, and a 15,000 ms maximum trace duration.

## Automatically completed read-only evidence

Targeted read-only inspection bound the existing Nsight Systems 2026.1.3.425 executable and signer identities, a fresh target-Windows directory manifest, the NVIDIA RTX 5090 PCI identity and VRAM observation, and the installed NVIDIA display-driver INF, kernel, catalog, signer, and package-manifest identities. The current validation process was not Administrator or LocalSystem, and the bounded prohibited-process name filter returned zero candidates.

The canonical synthetic target source, build script, uncommitted binary hash, UCRT64 compiler hashes, and toolchain manifests remain byte-bound to the accepted offline-qualification receipt. The synthetic binary remains absent from Git and is not uploaded.

Identity admission is not capability admission. Existing Nsight Systems identity continuity does not prove D3D11 trace capability, draw-call collection, shader-compilation timing, or runtime-measurement fitness.

## Separate authority classes

A future admission must decide each class independently:

- `TARGET_EXECUTION_AUTHORIZED` maps to the applicable exact registry runtime-action and runtime-launch actions;
- `SYNTHETIC_TRACE_AUTHORIZED` separately requires runtime-action, runtime-launch, and runtime-capture actions;
- `RUNTIME_MEASUREMENT_AUTHORIZED` separately requires runtime-action and runtime-capture actions; and
- `EVENT182_AUTHORIZED` maps only to the exact Event182 registry action and never follows from the other three.

These names are decision classes, not additional registry keys. Blanket prose, historical evidence, or one admitted class cannot transitively open another class.

## Output, timeout, and cleanup design

The private evidence binds one exact private output path. The path has been selected but is not created, empty-qualified, or exclusively owned because filesystem mutation remains unauthorized. Any future creation must occur only after applicable machine authority exists.

The target remains bounded to 300 frames and 15,000 ms. Trace duration remains bounded to 15,000 ms, with a 30,000 ms observation-only watchdog ceiling. Timeout never grants process-termination authority and cannot be retried as PASS.

A future authorized run must require no network and no administrator token, make no persistent configuration change, and interact with unrelated runtime-sensitive processes only through bounded read-only observation. Cleanup may remove only exact manifest-listed files created inside the admitted directory; no pre-existing or outside file may be changed.

## Active blockers

The deterministic blocker set is:

- `ACTIVE_POLICY_ALL_FALSE`
- `DISTINCT_AUTHORITY_DECISIONS_NOT_ADMITTED`
- `DXGI_TARGET_ADAPTER_LUID_UNRESOLVED`
- `FILESYSTEM_MUTATION_AUTHORITY_FALSE`
- `OUTPUT_ALLOWLIST_NOT_MATERIALIZED_OR_OWNED`
- `RUNTIME_NO_NETWORK_POSTFLIGHT_NOT_AVAILABLE`
- `TRACE_TOOL_D3D11_CAPABILITY_UNPROVEN`

No development-only repair may relabel these blockers as runtime PASS. Skyrim, MO2, SKSE, LOOT, MOD operations, load-order operations, Formal Profile operations, Event182 allocation, process termination, target launch, and trace invocation remain prohibited.
