# Native-validation readiness

[Documentation index](../README.md) · [Contribution rules](../../CONTRIBUTING.md)

Status: **SCOPED_LOCAL_CHECKS_PASS — INDEPENDENT_AND_RELEASE_QUALIFICATION_PENDING**. This is development-only evidence, not a runtime procedure or independently accepted toolchain/checkpoint. Keep the active registry's ALL_FALSE ceiling and USD0 policy.

## Local follow-up (2026-09-12)

Fresh owned `off` and `local` telemetry contexts both completed with empty pre/final job queries. The canonical executor then passed the outputx package tests and vet. The full Go suite exposed two missing historical receipt references in `.codex/AGENTS.md`; restoring the references and only their candidate byte bindings made the focused governance regressions, full Go suite and vet pass. Skipped tests remain skips. Historical cleanup failures were not reproduced or reclassified.

A separate Windows PowerShell launch failure was resolved by process-local Desktop module-path isolation: the inherited path searched PowerShell 7 Core modules first. Pin the approved Desktop manifests/assemblies, verify actual loaded modules, and restore `PSModulePath` afterward. Initialize child output as strict UTF-8 for readable failures; do not relax the executor's decoder or change execution policy. No global module or telemetry setting was changed.

Further local checks passed scanner regressions and two fresh-cache builds; the resulting EXEs were not executed. The legacy PS5 verifier also passed for 20 repository-owned scripts in a private, byte-bound source fixture. Its direct working-tree run still fails when it discovers an npm-generated `node_modules` shim without BOM. No third-party shim, historical verifier or BOM assertion was changed. Source-fixture success must not be described as direct-worktree success or clean-export privacy qualification.

The subsequent [second-move retention implementation](../ARTIFACT-PUBLICATION-FAILURE-CONTRACT.md) passed full Go tests/vet and a new pair of identical builds. Scanner regressions test the scanner, not a public export; PS5 evidence applies to the unchanged source scripts, not game/runtime behavior.

## Findings and limits

The bounded executor in [Bounded-Native.ps1](../../scripts/development/Bounded-Native.ps1) distinguishes a successful root exit from job cleanup. Its `Empty(job)` requires both a successful job-accounting query and zero active processes. A failed query and a non-empty job therefore share the false result.

After a successful root exit it retains a 200 ms settle gate; final cleanup separately waits up to 2,000 ms. Thus `ExitCode=0` and final `ProcessTreeClean=true` do **not** override an earlier `CLEANUP_UNPROVEN`. Do not widen those windows, remove job ownership or accept only the exit code to make a run pass. [Microsoft's Job Objects documentation](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) explains default child membership; root completion alone is not whole-job completion.

### Go telemetry is a concrete investigation lead

Official [Go telemetry documentation](https://go.dev/doc/telemetry) distinguishes `local` from `off`: local collects on disk without uploading; off disables both. `GOTELEMETRY` and `GOTELEMETRYDIR` are **read-only reported values**, not settings to change with `go env -w` or invented environment overrides.

The inspected [go1.26.5 main](https://github.com/golang/go/blob/go1.26.5/src/cmd/go/main.go) calls telemetry startup before normal subcommand dispatch. Its [telemetry parent](https://github.com/golang/go/blob/go1.26.5/src/cmd/vendor/golang.org/x/telemetry/start.go) can start a sidecar in local mode to prepare local reports when its daily token is acquired. Consequently:

- Neither `go env` nor `go version` is guaranteed to be a no-child control.
- `GOPROXY=off`, `GOSUMDB=off` and `GOTOOLCHAIN=local` do not by themselves disable telemetry collection or that sidecar.
- A sidecar's detached-console flag is not proof that it escaped a Windows Job Object.
- Local mode makes a child possible, not certain. The prior failure records lack per-query outcomes and child identities, so telemetry, job-accounting convergence and query failure remain distinguishable hypotheses—not established causes.

## Next bounded development work

1. Requalify changed executable/OS inputs with separately reviewed provenance and exact byte bindings. A valid catalog signature or Microsoft version-resource text alone does not replace old pins or prove when/why servicing changed files. Retain historical pins and failures.
2. Before any authorized diagnostic run, bind the exact helper, toolchain, source, working directory and owned output scope. Reuse the unchanged committed executor; do not automatically run archived probes or substitute another helper.
3. If cleanup failure recurs, observe the distinction actually missing: query success/error, active-process count and owned child identity at the failing gate. A final clean flag or repeated uninstrumented run does not supply that evidence. Any extra instrumentation requires its own bounded review; none is supplied or authorized by this note.
4. For any future telemetry-isolated run, first qualify the pinned toolchain's directory/mode semantics, use only a new owned disposable location and verify environment restoration and postflight bytes. Do not modify global/user/runner telemetry settings or spoof internal child variables. A changed isolation setup is a new experiment, not a replay-equivalent retry.
5. Reuse only checks whose exact consumed bytes and declared scope still apply. Local Go, source-only PS5, scanner-regression and reproducible-build evidence do not complete race/platform, actual export privacy or independent checkpoint gates. Missing verified free CI capacity remains a separate constraint.

No game/profile access, runtime operation, installation, service change or source promotion was performed. Upstream source matching does not qualify a local executable or prove the observed cleanup failure's cause.
