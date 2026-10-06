# Candidate replacement and lifecycle proposals

**Source-only, unverified implementation.** This command compares declared catalogue selections; it neither observes an installed MO2 inventory nor authorizes changes. No tests, builds, probes or live operations have been performed for this implementation.

The launcher fresh-modlist page includes before/after catalogue selectors, a lifecycle request selector and a proposal-only action. The equivalent CLI is `plan-candidate-lifecycle`, with required `--before`, `--after`, `--request`, `--out` and optional `--target-mo2` (output protection only).

## Request shape

```json
{
  "schema": "modops.candidate-lifecycle-request.v1",
  "id": "replacement-proposal",
  "before_ids": [],
  "after_ids": [],
  "game_runtime": "1.7.104",
  "save_policy": "new-game"
}
```

Populate selection arrays with exact ids in the corresponding `modops.new-modlist-candidates.v1` catalogue. Both catalogues must still be valid, nonempty catalogues even when a selection is empty. `save_policy` is `new-game` or `existing-saves`; the latter does not supply migration approval. The request and both catalogue byte hashes are bound into the output. Outputs cannot alias inputs or protected MO2 locations.

## New-game trial continuation

`prepare-lifecycle-trial` accepts `--before`, `--after`, `--lifecycle-request`, a normal planner `--request` template, and `--out`. It derives a normal planner request with `exact_selection` equal to the desired lifecycle ids. The template's runtime, budgets, categories, pins and other constraints are retained. Runtime mismatch, conflicting pins/exclusions, empty desired selections or an existing-saves policy refuse preparation. Preparing a request grants no installation or live-replacement permission; lifecycle issues remain in the stage report.

The launcher action **Create new trial from desired selection** freezes before/after catalogues, lifecycle request and the planner template. After hardware capture it prepares the derived request, then automatically uses it for planning/acquisition/installation. Every stage retains its existing gates. It never routes this work into in-place removal, carry-over or formal-profile synchronization.

The launcher additionally requests `--catalogue-out` with a fresh run `--namespace`. This creates a copy of the desired catalogue whose MO2 folder labels are `ModOps.<namespace>.<candidate-id digest>`. Candidate ids, versions, archives, rights, dependencies, scores and all other facts remain unchanged. Existing qualification and its complete evidence list are retained, never upgraded or truncated. Original/derived catalogue digests and namespace provenance are recorded in the bound preparation report, so a valid catalogue already carrying16 evidence references can still be namespaced. Unreviewed/synthetic inputs stay unreviewed/synthetic.

This installs independent archive copies into unique folder labels instead of reusing or overwriting mods belonging to the old trial. Original catalogue files and source profiles remain untouched. The installer still refuses existing destination collisions. The namespace is 1–40 lowercase ASCII letters/digits/underscores/hyphens, starting with a letter/digit. Partial derived-output writes are evidence only: the launcher requires both report-bound artifacts and source/namespace bindings before progression.

`exact_selection` is enforced as root obligations inside the normal conflict/family/dependency/budget solver. Candidates outside the desired set are ineligible, missing required dependencies block, and the final selection must match exactly. There is no unchecked append of requested candidates and no automatic extra mod selection. This is a new-game trial path, not a proof of migration safety or final acceptance.

## Decisions and limits

- Same candidate id with changed version, source identity or install choices produces a byte-replacement proposal. No version ordering or downgrade safety is guessed.
- Removed and added candidates sharing a family produce a family-replacement proposal; unmatched groups produce additions/removals. A family is a proposed functional grouping, not proof of same lineage. Carry-over is always disabled in these proposals.
- Required dependencies use exact candidate/version alternatives. Missing alternatives and present candidate/family conflicts are reported. Unknown dependency, conflict or generator metadata is not an empty list.
- Changes invalidate dependent candidates transitively using both old and desired dependency graphs, including optional alternatives conservatively. Known affected generators from both graphs are listed for regeneration; unknown inventories remain issues.
- Unreviewed catalogues/rankings, unverified archives, unresolved free acquisition rights, runtime support and native-plugin compatibility remain explicit issues. A catalogue review is not runtime acceptance.
- Any proposed change needs an actual inventory binding, snapshot/rollback plan and independent high-risk plan review before live work. Existing-save changes additionally report unproven migration. Formal saves remain protected; no cleaning or migration recipe is generated.

The result is `BLOCKED` when issues exist, otherwise `REVIEW_REQUIRED`, never an execution permit. It includes operations, impacted candidates, regeneration requirements and next-step guidance. This is not the new-modlist selection solver, does not silently select a better replacement, and does not establish filesystem conflicts, performance, save safety or CTD resolution. Actual installation, generated-output integration and runtime qualification retain their separate gates.
