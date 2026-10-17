# Candidate catalogue review bridge (`prepare-candidate-review`, `review-candidates`)

**Working-copy source, unverified, untested and unbuilt.**
- This bridge records a person's explicit review of an **unreviewed** catalogue (from [`candidate-intake`](CANDIDATE-INTAKE.md) or [`compose-candidates`](CANDIDATE-COMPOSITION.md)) as a new `owner-reviewed` catalogue that the planner can read.
- It does not research sources, fetch anything, infer facts, rank mods, install, activate or accept anything; an optional, separately captured [author-source research snapshot](CANDIDATE-RESEARCH.md) can be copied into a v2 evidence bundle and referenced, but it never stands in for provenance, a review document or the declaration.
- The existing planner, acquisition, installation, audit and runtime gates all still apply to its output.

```text
unreviewed catalogue [+ optional provenance index of saved sources]
   └─ prepare-candidate-review  → incomplete draft dossier (attestation false, exit 3 NEEDS_HUMAN)
        │                         [+ with the index: a new evidence bundle holding the exact source bytes, and the draft's
        │                            evidence entries and per-row provenance ids filled from them]
        └─ a person gathers real review documents and completes the dossier by hand
             └─ review-candidates → new owner-reviewed catalogue (exit 0)
                  └─ plan-new-modlist and the ordinary gates
```

## Commands

```powershell
python tools/modops.py --report draft-report.json prepare-candidate-review --candidates candidates.json --out review-draft.json
python tools/modops.py --report draft-report.json prepare-candidate-review --candidates candidates.json --out review-draft.json --provenance-index sources/index.json --evidence-out evidence-bundle
python tools/modops.py --report review-report.json review-candidates --candidates candidates.json --review review.json --evidence-root evidence --out reviewed-candidates.json
```

`--target-mo2` optionally protects an MO2 instance from output/report writes. Both commands are offline: no network, download, login, profile read, native tool or game launch.

### Draft (`prepare-candidate-review`)

Only `--candidates` and `--out` are needed. The draft is a **non-authorizing** dossier. It binds the exact source catalogue SHA256 and the exact hash of each source row, copies each row with its evidence lists emptied, and leaves reviewer, date, provenance, evidence and all eight topic assessments blank. `owner_review_attested` is `false`. It invents no facts. The stage report is `prepare-candidate-review` with status **NEEDS_HUMAN** (exit 3) and a `candidate_review` section whose status is `DRAFT_REVIEW`; this is the only expected exit 3 for a successful draft and means "a person must finish this", not success of a review. `review-candidates` refuses an unattested dossier.

The draft is a shape and hash helper only. The placeholder values are not runnable: do not submit one as a review, and never set the attestation without having performed the review it declares.

### Optional source-provenance bundle (`--provenance-index` + `--evidence-out`)

Without these two options the draft is exactly the blank draft described above. They are a **matched pair**: giving one without the other is refused (`CANDIDATE_REVIEW_PROVENANCE_PAIR`), and only `prepare-candidate-review` accepts them. With both, the command also builds a local, source-bound bundle and fills in **only** the draft's evidence entries and each row's `provenance` id, so nobody retypes ids, paths, sizes or hashes of saved source captures.

**Index.** `--provenance-index` is a closed JSON object with the schema `modops.candidate-provenance-inputs.v1`. This is the whole shape and not an approval of anything:

```json
{
 "schema": "modops.candidate-provenance-inputs.v1",
 "sources": [
  {"kind": "observations", "path": "captures/nexus-2026-10-01.json"},
  {"kind": "reviewed-catalogue", "path": "reviewed/earlier-review.json"}
 ]
}
```

- `kind` is `observations` (a saved Nexus/GitHub observation, snapshot or batch that `candidate-intake` accepts) or `reviewed-catalogue` (an `owner-reviewed` catalogue). Nothing else, and no caller-supplied ids or hashes.
- `path` is a strict relative, slash-separated file **below the index file's own folder**: no absolute path, drive, backslash, colon, `..`, empty or dot-leading component, reserved Windows name, trailing dot or space, link, reparse point or hard-linked file. It is 180 characters at most, and the same path (case-folded) may not appear twice.
- The whole index folder is protected: the draft, the report and the bundle may not lie inside it or contain it, nor overlap each other or the candidates file. Keep the index and its sources in a dedicated folder, not a drive root.

**Bounds.**
- The index is at most 1 MiB and lists at most 127 sources.
- Each source is at most 16 MiB, and all sources together at most 80 MiB.
- Against the dossier's own bounds (128 evidence entries, 96 MiB of evidence) this reserves capacity for one real review document of up to 16 MiB.
- It is a reservation only: the review document must still exist and every evidence, fact and eligibility check of `review-candidates` still applies, so the bundle is never promised to be recordable.
- The existing 128 MiB snapshot budget covers the candidates, the index and the sources of one run.
- Index, sources and their folder chains are read as bounded plain-file snapshots with pinned folder and file identities, and are rechecked before the bundle is written and again before the draft is.

**Offline logic.** Everything happens before any write. Each distinct source is imported again exactly as `review-candidates` will import it: observations through `candidate_source_intake` from saved data (never a fetch), a reviewed catalogue only if it is `owner-reviewed`. Every input candidate must then be reproduced by exactly one source row under the structural canonical `row_hash` (raw digests bind files; the canonical digest binds structure only, see *Digests* below). The command refuses, and writes nothing, when:

- a candidate has **no** matching source row (`PROVENANCE_MISSING`);
- a source row with the candidate's id **differs** from the input row (`PROVENANCE_CONFLICT`, even if another source matches);
- a candidate is reproduced by **more than one distinct** source (`PROVENANCE_AMBIGUOUS`): list only one, the tool never picks a file for you;
- the same bytes are declared with two kinds, a source is the index itself, or a limit is exceeded.

The input rows are never changed. Byte-identical sources collapse into one reference whatever their paths. A distinct source that reproduces no candidate is not copied and is listed as `unused_sources` in the report; it is not an error.

**Bundle.** `--evidence-out` names a folder that must be **entirely absent**, with an existing plain parent and a plain name. It is created exclusively and never adopted, completed, overwritten or cleaned. It contains:

| Entry | Content |
|---|---|
| `provenance-<sha256>.json` | The exact source bytes that cover candidates, one file per distinct source. The id is `provenance.<sha256>` and both use the **full** 64-hex raw SHA256 of the file, so no truncated display id can collide |
| `.provenance-bundle.json` | Create-only manifest `modops.candidate-provenance-bundle.v1`, status `COMPLETE`, `created_by`, directory identity, the candidates SHA256, the draft's raw SHA256, the index binding, and each member's id, name, bytes, sha256, kind, declared index paths and covered candidate ids; `network`, `semantic_review`, `owner_review_attested` and `authorizes_install` are all `false` |

The manifest name starts with a dot, so it can never be named as evidence (evidence names cannot start with one), and it is published by an exclusive rename of a verified pending file. Nothing later rewrites it: `review-candidates` only reads an evidence root.

**Draft content.**
- The draft's `evidence` list gets one `{id, path, bytes, sha256, kind}` entry per member (path is the member name, relative to the bundle, so the bundle is the `--evidence-root`), and each row's `provenance` becomes its member id.
- Everything else stays as in the blank draft: `reviewer` and `reviewed_on` empty, `owner_review_attested` **false**, all eight topic assessments and references empty, row evidence lists empty, unknown facts unchanged.
- Collecting provenance is metadata plumbing, not review.
- People still supply the genuine review documents and declarations: add them to the bundle folder (or a copy) under new plain names, add their `review-document` entries and topic references by hand, and only then set the attestation.

**Write order and failure.**
- Preflight (sources, coverage, every destination) → mark the report incomplete, then create the bundle folder → copy each member exclusively, reading it back and comparing identity and bytes → manifest → re-list the folder (exactly the members and the manifest) and re-verify every member → only then the draft → the report.
- The report's `candidate_review.status` is `BUNDLE_INCOMPLETE` from just before the folder is created, with the attempted path, `directory_id` null and `retained` `"unknown"`; the directory identity is filled in (and `retained` becomes true) only once the folder helper has returned.
- A failure at or after the folder creation, including inside the helper's own checks, keeps whatever exists and adds the error finding `CANDIDATE_REVIEW_BUNDLE_RETAINED`; if the helper did not return, creation and ownership are not established and the attempted path may hold retained partial or unknown state, to be inspected by hand (nothing is cleaned, adopted or retried).
- The original error code and status are preserved (so the stage is never NEEDS_HUMAN or PASS once the retained finding exists; writer and pin failures keep their own codes and statuses, including ROLLBACK_FAILED).
- A retained folder is not valid evidence and is never retried in place: use a new `--evidence-out`.
- No draft exists unless the complete bundle was written and verified, so a successful `DRAFT_REVIEW` always binds complete bundle bytes and references.
- Exit 3 alone is not proof: a refusal before any write (for example missing provenance) is also exit 3, so check for status `DRAFT_REVIEW`.

**Report.** On success `candidate_review.provenance` records `status: BUNDLE_COMPLETE`, the index binding (`file`, `bytes`, raw `sha256` and the structural `canonical_sha256`), the bundle path and directory identity, the manifest name, bytes and raw SHA256, every member's id, name, bytes, sha256 and kind, `unused_sources`, and `network: false`, `semantic_review: false`. `output_sha256` stays the raw SHA256 of the draft file. The report's `outputs` also list the bundle files and the draft.

### Optional author-source research (`--research`, v2)

`prepare-candidate-review --research <snapshot>` accepts one snapshot written by [`research-candidates --fetch`](CANDIDATE-RESEARCH.md). It needs `--provenance-index` and `--evidence-out` as well (`CANDIDATE_REVIEW_RESEARCH_PAIR` otherwise): research never replaces source provenance, and without `--research` everything above is **v1 and unchanged**. The command stays offline; the snapshot is only read.

Before anything is written the snapshot is strictly re-validated against the exact input catalogue (stale catalogue hash, changed rows, foreign or missing candidates, edited passages, fabricated attribution, an edited fixed label or limit and an offline `PLANNED` status are all refused; see CANDIDATE-RESEARCH.md).
- Then the bundle gets one more member, `research-<sha256>.json` (the exact snapshot bytes, id `research.<sha256>`, kind `source-research`), and the manifest becomes `modops.candidate-provenance-bundle.v2` with a `research` summary.
- The draft becomes `modops.candidate-review.v2`: a top-level `research` object (`{evidence}`) and, per candidate, a `research` reference holding the evidence id, the structural hash of that candidate's research record, its status and each referenced document's id, kind, scope, SHA256 and passage count.
- A reviewer can cite a document or passage (`doc.<id>#p<n>`) in their own review document.
- Nothing else is filled: `reviewer`, `reviewed_on`, `owner_review_attested` (**false**), all topic assessments and references, every rights/runtime/SKSE/resources/ranking field and every manual review-document reference stay blank.
- The code never manufactures a review document.

`source-research` is its own evidence kind: it cannot be a candidate's `provenance` (that needs `observations` or an owner-reviewed `reviewed-catalogue`) and it cannot be cited by a topic (topics need `review-document`). A v1 dossier that lists it is refused.

### Record (`review-candidates`)

The dossier schema is `modops.candidate-review.v1` (or `modops.candidate-review.v2`, which adds the required top-level `research` object and a per-candidate `research` reference), a closed object (unknown or missing fields are refused):

| Field | Meaning |
|---|---|
| `schema`, `id`, `catalogue_id` | Schema name, dossier id, and the **new** catalogue id (must differ from the input catalogue's) |
| `catalogue_sha256` | SHA256 of the exact input catalogue bytes; any change to the catalogue is refused |
| `reviewer`, `reviewed_on` | Reviewer text and a date that is not in the future |
| `owner_review_attested` | Must be `true`: an explicit owner/controller declaration, never inferred |
| `evidence` | 1–128 entries `{id, path, bytes, sha256, kind}`; `kind` is `observations`, `reviewed-catalogue` or `review-document`; a v2 dossier lists exactly one more entry of kind `source-research` (id `research.<its full SHA256>`) |
| `candidates` | One entry per input candidate: `{id, source_row_sha256, provenance, candidate, topics}` |

Rules enforced by `candidate_review.py`:

- **Source catalogue.** Only a catalogue whose qualification is `unreviewed` enters. Its SHA256 is bound by the dossier.
- **Full coverage.** The dossier covers every input candidate exactly once. There is no partial or subset review; compose the subset first.
- **Exact source provenance.** Each candidate names an evidence entry (`provenance`) of kind `observations` (saved Nexus/GitHub observations, re-imported offline by the same intake code, never fetched) or `reviewed-catalogue` (an `owner-reviewed` catalogue). The row re-imported from it must equal the input row structurally (same canonical row hash, so key order and whitespace do not matter), and `source_row_sha256` must equal that hash. A `reviewed-catalogue` that is `unreviewed` or synthetic is refused, as is provenance dated after the review.
- **Digests.** Three kinds are kept apart.
  - *Raw file digests* are SHA256 of the exact file bytes: the source catalogue, the dossier and every evidence file (`catalogue_sha256`, evidence `sha256`).
  - *The canonical row/index digest* covers `source_row_sha256`, the provenance row comparison and the evidence index digest in the output's catalogue evidence. It is the SHA256 of `json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)` encoded as UTF-8, with no trailing newline, so it depends on structure and values, not on key order or formatting.
  - *Output digests* (`output_sha256` in the draft and recorded reports) are the SHA256 of the exact bytes written to the output file, which are the planner's `plan_json_bytes` encoding (insertion-order keys, `indent=1`, UTF-8, trailing newline). They are not canonical row hashes, because the launcher compares them with the SHA256 of the file on disk.
- **Immutable identity.** The reviewed row cannot change `id`, `name`, `version`, `family`, `categories`, the source `community`, `page_url`, `release`, `file_id` or `retrieval`, and cannot change an archive `file_name` or `sha256` that the source already knew. A review may only fill what was `unknown`.
- **Eight topics.** Each candidate's `topics` object has exactly `archive`, `rights`, `compatibility`, `installation`, `relationships`, `resources`, `localization` and `ranking`. Each topic is `{references, assessment}`: 1–16 evidence ids of kind `review-document`, plus an assessment string (at most 2048 characters). Observations and reviewed catalogues cannot stand in for review documents.
- **Evidence-list binding.** In the replacement row, the `evidence` lists of `rights`, `runtime`, `skse`, `resources` and `ranking` must be `[]`. The tool fills them with `review-evidence:<id>:sha256:<digest>` references taken from the bound topics (`rights`, `compatibility` for runtime/SKSE, `resources`, `ranking`). Free-form evidence strings are refused rather than trusted.
- **Unknowns refuse promotion.** If any archive name or hash, hash trust, right (acquire, modify, translate, redistribute), cost, runtime or SKSE status/plugin list, FOMOD answer, resources, zh-TW coverage, dependency/conflict/generator list is still `unknown`, or the ranking is still `unreviewed`, the whole review is refused. `[]` is a reviewed "none". The ranking must carry this review's date.
- **No laundering of captured bytes (v1 and v2).**
  - A `review-document` entry is refused (`CANDIDATE_REVIEW_REVIEW_DOCUMENT_LAUNDERED`) when its SHA256 equals that of any `source-research`, `observations` or `reviewed-catalogue` entry of the dossier, or when its bytes parse as a recognized research or provenance bundle schema (`modops.candidate-research…`, `modops.candidate-provenance…`: the top-level schema of the snapshot, the provenance index and the bundle manifests; a stage report that merely embeds a research result section is not recognized), whatever its path or declared kind.
  - Bytes are decoded like the other input readers (a UTF-16 byte order mark, otherwise UTF-8 with or without a BOM), so a BOM-prefixed copy is still caught, and a copied file cannot evade the check through its physical identity.
  - This is a narrow guard: it does not detect a semantically empty or bogus review document, it does not authenticate the reviewer, and the declaration and topic gates still apply.
- **No detached evidence.** Every supplied evidence entry must be used by a provenance or topic reference (in a v2 dossier the research entry is used by the dossier's and every candidate's research reference).
- **v2 research checks.**
  - The research evidence file is parsed and re-validated against the exact input catalogue bytes and rows by the same shared validator; each candidate's `research` reference must equal the one re-derived from that snapshot, so a stale, edited, mixed or foreign reference or a missing bundle member fails closed (`CANDIDATE_REVIEW_RESEARCH_STALE`, `_RESEARCH_EVIDENCE`).
  - The capture must not postdate the review.
  - The output catalogue gains one evidence string naming the research SHA256 as unverified author text; the report's `candidate_review.research` section says `is_provenance`, `is_review_document` and `semantic_review` are false.
  - The `owner_review_attested` declaration, every topic's `review-document` citations, the eight assessments and the no-`unknown` completeness rule are unchanged and still required.

### Evidence files

Evidence paths are relative, slash-separated names under `--evidence-root`, at most 180 characters, with no drive, backslash, colon, leading slash or ambiguous trailing characters. Each file must match its declared byte count and SHA256 (raw bytes), entries cannot alias the same physical file, and ids and case-folded paths are unique. The evidence root and every parent are plain directories (no link or reparse point). Files are read as bounded plain-file snapshots; the dossier, catalogue and evidence are rechecked for identity and digest before the output is written, so a file changed during the run fails the review.

Source observation failures are not rollbacks.
- Nothing has been written while sources are read, so a missing, linked, hard-linked, oversize (including larger than the dossier's declared byte count), unreadable or changed dossier, catalogue or evidence file, or a changed source folder, is refused as `CANDIDATE_REVIEW_SOURCE_UNREADABLE` or `CANDIDATE_REVIEW_SOURCE_CHANGED` with status NEEDS_HUMAN (exit 3), not as `MATERIALIZE_STATE_UNKNOWN` / ROLLBACK_FAILED (exit 5).
- Failures of the output writer (exclusive create, post-write readback) and of the folder-pin check the writer runs just before it writes are unchanged and keep their own codes; a failed write is retained, never retried or cleaned up.

Fixed bounds: 16 MiB per file, 128 MiB across one run's snapshot, 128 evidence entries, 5,000 candidates, 16 references per topic.

### Output and destinations

The output is a `modops.new-modlist-candidates.v1` catalogue with qualification `owner-reviewed`, the dossier's reviewer date and catalogue evidence strings recording the source catalogue SHA256, dossier SHA256, evidence index digest and the statement that assertions are unauthenticated. Candidates keep the input order. The stage report's `candidate_review` section has status `REVIEW_RECORDED`, scope `catalogue-metadata-only`, input bindings, the output SHA256 and these flags, all `false`: `review_assertions_authenticated`, `evidence_semantics_verified`, `authorizes_install`, `runtime_ready`, `accepted`.

The output and `--report` are **create-only**: both must be new `.json` files in existing plain parent directories, must differ from each other, and may not overlap the inputs, the evidence root, the target MO2 or protected roots. An existing file is never overwritten, and a failed write is retained rather than deleted.

## What this does not claim

- Declarations are **not authenticated** and the evidence is **not semantically verified**. The tool checks bytes, hashes, structure and consistency; it does not read a licence, judge compatibility, or confirm that a review document says what the assertion says. Owner-reviewed means an owner/controller asserted it.
- Success is catalogue metadata only. It is not installation permission, runtime acceptance, save safety or `FINAL_ACCEPT`.
- Generated-artifact admission remains its own gate ([GENERATED-ARTIFACT-ADMISSION.md](GENERATED-ARTIFACT-ADMISSION.md)); this bridge does not replace it.
- A v2 research reference is a pointer to captured author text, not a reading of it: no code checks that a review document agrees with, or even cites, that text.
- The provenance bundle does no network access, source discovery, semantic review, scoring, rights, compatibility or performance claim, and no owner attestation. It only proves which saved bytes reproduce each input row. Gaps that remain: the index is written by hand (nothing finds sources for you), identical rows in two distinct sources must be resolved by pruning the index, and every review document, assessment and declaration is still a person's work.
- Nothing here has been run. This page describes source, not a qualified path.

## Launcher

The **New modlist** page's fresh-list card has a dossier path, an evidence folder, an optional provenance-index picker (with the relative-path and kind rules explained on the page), **Prepare non-authorizing review draft** and **Record review and select new catalogue**.
- With an index chosen the draft action adds `--provenance-index <index>` and `--evidence-out <run folder>\evidence`, a fresh folder inside its own new run folder; after exit 3 it additionally requires the report's `BUNDLE_COMPLETE` binding, the manifest and every member's raw SHA256 and size, the draft's evidence entries and per-row provenance ids, and an exact folder listing before it also fills the evidence-folder field, and only if both that field and the dossier field were empty and untouched.
- With a selected research snapshot (see below) the draft action also adds `--research <snapshot>`, only after the snapshot is confirmed as a captured snapshot of the exact selected catalogue, and then additionally verifies the v2 manifest, the research member's bytes, and the v2 dossier's and every row's research reference before adopting paths; research without an index is refused before anything runs.
- Without an index the behaviour below is unchanged.
- The draft action needs only the catalogue; it writes into a new `candidate-review-draft-…` folder under the launcher's evidence directory, accepts exit 3 only when the report is the `prepare-candidate-review` stage with status NEEDS_HUMAN and `DRAFT_REVIEW`, and the draft is unattested and bound to the selected catalogue's current bytes.
- It then fills the dossier path only if that field was empty and untouched; it never sets an attestation, switches the catalogue or starts anything else.
- The record action selects the new catalogue only after exit 0, a `review-candidates` PASS report with all flags false, and a matching output SHA256, and does not overwrite a selection the user changed while it ran.
- See [the launcher page](NEW-MODLIST-LAUNCHER.md).
