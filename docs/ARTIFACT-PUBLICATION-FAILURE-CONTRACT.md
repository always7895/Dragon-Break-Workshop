# Artifact publication failure contract

Status: **PARTIALLY_IMPLEMENTED_DIAGNOSTICS_AND_SECOND_MOVE_RETENTION — FULL_CONTRACT_NOT_IMPLEMENTED**.

This document selects the failure-reporting and caller-migration contract for a bounded `outputx` repair. Only the diagnostic subset and bounded second-move failure retention below are implemented in the local working copy; the full contract is not a current guarantee. The post-check rename race, ownership-safe cleanup, platform qualification and two-output atomicity remain unresolved. The [development contract](../AGENTS.md) and [active registry](../config/project-event-registry.json) remain controlling: Event90 development only, runtime authority ALL_FALSE, no runtime or release permission.

## Implemented diagnostic subset

[TransactionFailure](../internal/outputx/failure.go) is a value error returned for non-nil errors from `Commit`. Use `var failure outputx.TransactionFailure; errors.As(err, &failure)` to obtain a copy, then `failure.Snapshot()` for recorded phase, publication progress, cleanup disposition and frozen primary/secondary message strings. `Unwrap()` returns a copied cause slice; input/returned slices cannot replace stored causes. Underlying error objects retain their identities for `errors.Is`/`errors.As` and are **not deep-frozen**. Recognized metadata labels are not proofs or permissions; missing/unrecognized states normalize to unknown/unproven.

Primary error text and the empty `Published` failure result are preserved. The concrete error type changes: callers must use `errors.Is`/`errors.As`, not direct `*os.PathError` assertions or legacy non-general-unwrapping predicates such as `os.IsNotExist`. Diagnostic text can contain private paths and is not automatically safe for public persistence. `Begin` and standalone verifier errors are outside this wrapper.

The diagnostic wrapper runs after the abort defer. For failures where cleanup may have run, its disposition is `UNPROVEN`, even if cleanup happened to succeed. A second-move failure now skips pathname cleanup and records `RETAINED`; this means cleanup was deliberately withheld, not that current output identities or presence were verified. Nil/already-closed admission errors report `NOT_ATTEMPTED` and unknown publication progress. An empty secondary list does **not** mean no cleanup error occurred: this slice does not collect ignored cleanup errors. Progress after a successful first move records that transition, not the current destination identity or the later rollback outcome.

`Abort()` retains its `func()` callback shape. On second-move failure, `Commit` now closes the same handle without removing the final directory or partial ZIP; this also prevents its defer and existing deferred `Abort()` callers from starting another pathname cleanup. Repeated Commit on that handle still returns an admission error, not a persistent copy of the original failure. An unexported per-call renamer supports deterministic fault tests; production still uses `os.Rename`, with no global hook or no-replace primitive.

`AbortChecked`, a persistent transaction failure accessor, shared/copy-safe lifecycle ownership, checked cleanup, caller migration and safe rollback elsewhere are **not implemented**. Other failure branches and successful publication behavior are unchanged. Tests model replacement paths in isolated fixtures, without discovery/runtime entry points. This retention slice does not close rename races, qualify all cleanup, or prove two-output atomicity.

## Current behavior and concrete compatibility constraints

In [outputx](../internal/outputx/outputx.go), `Commit() (Published, error)` prepares and audits a ZIP, moves the directory, then moves the ZIP. On failure it returns an empty `Published`; that empty value does **not** prove that no output became visible. The second-move failure branch now retains candidate outputs and reports failure without pathname removal. `Abort()` outside that closed-handle path and other ZIP-failure cleanup still ignore some close/removal failures. These observations are not claims that every failure leaves residue.

The observed direct call sites have three error-handling shapes:

| Source | Direct Commit sites | Observed handling |
|---|---:|---|
| `internal/adapter/adapter.go` | 1 | Empty wrapper result on error; error propagated |
| `internal/discovery/artifact.go` | 1 | Empty wrapper result on error; error propagated |
| `internal/qualification/qualification.go` | 1 | Empty wrapper result on error; error propagated |
| `internal/supervisor/pipeline.go` | 2 | One empty wrapper; one direct publication/error forwarder |
| `cmd/modops-supervisor/main.go` | 8 | Commit error returned before success output |
| `cmd/modops-supervisor/v440_permanent.go` | 4 | Commit error returned; install additionally attempts domain rollback |
| `cmd/modops-supervisor/v450_activation.go` | 6 | Commit error returned before success output |

This is a bounded inventory of23 direct textual sites across seven source files, not a complete alias/interface/dynamic consumer proof or runtime command qualification. The permanent-install error branch discards its domain-rollback error. Some commands perform their domain operation before artifact publication: artifact failure does not establish that the domain operation never happened or was rolled back. Reading those sources grants no authority to execute them.

All23 sites use deferred `Abort()`. The [test helper](../internal/outputx/partial_ownership_test.go) also passes `tx.Abort` to `t.Cleanup`, whose callback type is `func()`. Changing `Abort` to return `error` would break that method-value use. Merely returning a nonempty `Published` on error would lose failure details at the wrapper sites.

## Selected API direction

The following requirements define the full target contract. Only the diagnostics and same-handle second-move retention explicitly identified above are implemented; the remaining requirements are future work:

1. **Keep `Published` success-only.** Preserve the existing method shape and empty `Published` on error. Nil error is reserved for a fully verified successful publication, not a successful first move, a pre-move ZIP audit, or an ignored cleanup failure.
2. **Carry failure evidence in a typed error.** A proposed `TransactionFailure` travels through the `error` return and remains discoverable with `errors.As`; underlying operation and cleanup causes remain discoverable with `errors.Is`. Wrappers must preserve it rather than flattening it to text or discarding secondary failures. Do not rely on a nonempty success result to report residue.
3. **Retain `Abort()` as the compatibility callback.** Add a separate proposed `AbortChecked() error` and a defensive-copy failure snapshot accessor. The legacy void wrapper may delegate, but its return is never evidence of clean rollback. Callers requiring complete diagnostics must migrate to checked cleanup; adding the method alone does not close the gap.
4. **Record terminal outcomes once.** Repeated abort/commit observations must not silently retry cleanup, erase a recorded failure or promote an unproven outcome. Copied handles must not acquire a second cleanup/publish capability; lifecycle ownership needs shared private state, not copied public path strings. Concurrent lifecycle use is not implicitly supported.

A failure snapshot includes operation phase, recorded publication progress, cleanup disposition, primary cause and any secondary causes. Path hints are diagnostics only, not deletion capabilities. Snapshots must not expose mutable internal slices/maps or let callers rewrite state. Persistent diagnostics need privacy-redacted output; exact local identities belong only in authorized private evidence.

### Progress and cleanup are separate axes

Recorded publication progress:

- `NOT_PUBLISHED`: no successful final transition was recorded; does not mean no staging write or no unrelated destination exists.
- `DIRECTORY_TRANSITION_RECORDED`: directory move returned success; not proof that the current pathname still refers to the same object.
- `BOTH_TRANSITIONS_RECORDED`: both moves returned success; does not by itself establish final verification, durability or atomic visibility as a pair.
- `UNKNOWN`: the operation outcome could not be established. Preserve prior observations without inventing current presence or absence.

Cleanup disposition:

- `NOT_ATTEMPTED`: no cleanup attempted; never equivalent to verified clean.
- `VERIFIED_CLEAN`: the applicable ownership-safe cleanup and required postconditions were actually established.
- `RETAINED`: cleanup intentionally withheld and candidate evidence retained for review; not permission to retry or delete.
- `UNPROVEN`: cleanup failed or ownership/postconditions are uncertain; fail closed and retain all available causes/evidence.

Unknown/missing state, an underlying error or an unproven required cleanup must not yield success. Current path absence, an empty success struct or `closed == true` alone proves none of these postconditions.

## Non-destructive failure policy

| Failure point | Required response and bounded implementation status |
|---|---|
| Admission, preparation or ZIP creation/audit | Non-nil error; record preparation effects. Attempt only cleanup covered by a valid ownership capability; otherwise retain/unproven. Preserve unowned destination and partial-path conflicts. |
| First final transition | Report its actual outcome; never infer rollback solely from a syscall error. Do not use a replace/copy/delete fallback. |
| Directory transition recorded, ZIP transition fails | Return typed failure with the recorded first transition. **Do not automatically remove the final-directory pathname.** The current slice closes the same handle and skips final/partial/deferred pathname cleanup. Shared lifecycle ownership remains future work; retained evidence is not proof of current output identity. |
| Both transitions recorded, final verification fails | Failure, not `Published` success. Do not delete outputs by unqualified path lookup; preserve evidence and report verification/cleanup uncertainty. |
| Checked abort or cleanup fails | Preserve both the original operation error and cleanup failure; do not report a clean rollback or launch an automatic retry. |

A successful `Begin` must establish private lifecycle ownership; a manually constructed/zero transaction or reassigned exported field supplies no cleanup capability. Public `WorkDir` may remain a caller convenience, but cleanup/publication must not trust its mutable value. Private path snapshots are necessary for field-redirection resistance and **insufficient for path-swap safety**. Metadata comparisons or `Lstat` rechecks are not exclusive ownership of filesystem objects/ancestors. If that ownership cannot be established, retain and fail closed rather than deleting a guessed target.

## Caller migration and qualification

- Migrate all observed direct sites, then re-enumerate aliases, method values and other consumers. Pre-Commit write errors must retain checked-abort failures even when a wrapper otherwise returns early. Commit failure must not trigger a second destructive cleanup through an existing defer. Preserve the primary error and deterministic secondary-cause reporting.
- Keep command success output gated on successful artifact publication. Separately report domain-operation/rollback state; never equate an artifact error with successful MOD/profile rollback. No runtime command is needed or authorized for this source migration.
- Keep existing success shape, error-path empty `Published`, partial-conflict preservation and destination-admission regressions. Add deterministic coverage for typed-error propagation through wrappers, `func()` callback compatibility, pre-Commit failure cleanup, idempotent terminal errors, unowned/copied/redirected handles, first/second-transition failures and unknown cleanup outcomes. A test seam must not add a mutable global production hook.
- A platform no-replace primitive requires its own API/filesystem review and qualification. Shared `atomicx.replaceFile` is a replacement contract and must stay unchanged. Unsupported capability fails closed without falling back to `os.Rename` or copy/delete. Two separately qualified moves still do not make an atomic directory-plus-ZIP pair; stronger pair visibility requires a different reader/commit protocol.
- Implement error/snapshot and compatibility semantics with focused tests first; integrate checked cleanup and caller propagation as a separate bounded slice; integrate ownership-safe transitions only with qualified capabilities. Do not claim deletion safety or rename-race closure from an error-type-only change.

The document itself grants no implementation qualification, source test result, accepted checkpoint or runtime authority. The diagnostics and second-move retention changes do not establish the remaining contract or mutation guarantees. Local checks remain distinct from required independent implementation and receipt-head validation. Keep Draft/unmerged status and the governed checkpoint sequence; do not commit a mixed checkout onto an invalid lineage.
