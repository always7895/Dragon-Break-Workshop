# Source-bound candidate composition

**Working-copy implementation, unverified and unbuilt.** `compose-candidates` combines exact candidate rows from two catalogue files. It does not fetch, install, enable, approve or rewrite either source catalogue.

Inputs: `--base`, `--addon`, `--request`; output: `--out`; optional `--target-mo2` protects the instance from output/report writes. The launcher uses its main catalogue selector as the base, with separate addon and composition-request selectors.

A composition request has:

- `schema`: `modops.candidate-composition-request.v1`
- `id`: the combined catalogue id
- `base_sha256`, `addon_sha256`: exact source-file SHA256 values
- `base_ids`, `addon_ids`: explicit candidate ids selected from the corresponding source (an array may be empty, but the combined catalogue may not)

The source hashes must match before composition. Each selected row is copied unchanged. Candidate-id, folder-name, archive-name, archive-hash and retrieval-identity collisions remain errors under the existing catalogue validator; there is no silent last-source-wins merge. Output/report paths cannot alias the sources or protected target.

The result always has catalogue qualification **unreviewed**, even if individual source catalogues were reviewed.
- Their provenance and source qualification are recorded by digest; combined compatibility/approval is not inferred.
- Per-candidate facts remain intact for evidence review.
- The launcher never selects this output for installation automatically.
- To review the combined catalogue, use the [candidate review bridge](CANDIDATE-REVIEW.md), which requires a dossier covering every composed candidate with provenance bound to the exact source rows; compose first when only a subset should be reviewed.
- When the saved observations (or an owner-reviewed catalogue) that the composed rows came from are still available, the draft step can take an optional [provenance index](CANDIDATE-REVIEW.md) and copy the exact source bytes into a new evidence bundle, filling only the draft's evidence and provenance references; composition copies rows exactly, so a source row that reproduces the original row still reproduces the composed one.
- Collecting provenance is not review.

## Author-source research of a composed catalogue

A composed catalogue can be passed to [`research-candidates`](CANDIDATE-RESEARCH.md) (explicit `--fetch`) to keep the public author text of each row's exact selector, bound to the composed catalogue's bytes and row hashes.
- Its `scope_view` lists, over the composed rows only, which rows are unsupported (local or other-community), pending, partial, unavailable (the source could not be confirmed), identity-only (confirmed but no text kept) or an identity mismatch, how many have a confirmed source identity, and which Nexus requirements match no composed candidate, so a person comparing the composition can see what the authors say about prerequisites.
- A requirement that shares a Nexus mod id with exactly one composed candidate is shown only as an id match; it never means that the selected file satisfies it, that the combination is compatible, or that a dependency is resolved, and no row is selected, removed or ranked.
- The snapshot is `CAPTURED` only when every composed row is captured; any other row makes it `PARTIAL`, which is kept only as labelled partial, unreviewed material.
- A snapshot is bound to one exact catalogue: change the composition and the stale snapshot is refused.
- Research is author assertion, not review; the combined catalogue stays unreviewed and the composition's coherence, conflicts, rights and runtime behaviour remain a person's review and the separate planner/runtime gates.

## Generated artifact bridge

The addon may be `unreviewed-candidate.json` produced by [`patch-trial-overrides --package`](SEMANTIC-OVERRIDE-PATCHES.md). Preserve its plugin-only ZIP for local acquisition. After evidence-based review of the composed catalogue, a [lifecycle trial](CANDIDATE-LIFECYCLE.md) can plan its exact desired candidate set and install a separate new-game trial through existing guarded commands. Composition does not modify the producing trial, repair its receipt, establish save compatibility, or grant redistribution permission.
