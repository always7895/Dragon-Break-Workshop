# Author-source research (`research-candidates`)

**Working-copy source, unverified, untested, unbuilt and never run.** `research-candidates` keeps the public text an author wrote about the exact file a catalogue row selects, bound to that row, so a reviewer can find and cite it. It does **not** read that text for meaning, review anything, infer rights or compatibility, rank, download a mod, install, activate or accept anything. Its output is **unreviewed author assertion**, not evidence of any fact the text claims.

```text
unreviewed catalogue
   └─ research-candidates            offline default: a PLANNED status only (not evidence)
        └─ --fetch                   the only network consent: bounded public reads of exact selectors
             └─ research snapshot    CAPTURED / PARTIAL, bound to the catalogue bytes and every row hash
                  └─ prepare-candidate-review --research  → v2 draft + v2 evidence bundle (see CANDIDATE-REVIEW.md)
                       └─ a person writes the real review documents and the declaration
```

## Command

```powershell
python tools/modops.py --report plan-report.json research-candidates --candidates candidates.json --out research-plan.json
python tools/modops.py --report research-report.json research-candidates --candidates candidates.json --out research.json --fetch --max-calls 60 --deadline-s 240
```

`--candidates` is an unreviewed intake or composition catalogue; its bytes, identity and every row hash are bound, never changed.
- `--out` and `--report` are create-only `.json` files outside the inputs and protected roots, checked exactly as the [review bridge](CANDIDATE-REVIEW.md) checks its outputs; `--target-mo2` optionally protects an MO2 instance.
- Without `--fetch` nothing is contacted and the output is a `PLANNED` snapshot whose rows are all `pending` (or `unsupported`): it holds no text, is refused as research evidence, and can never be mistaken for a capture.
- `--fetch` is the only network consent.
- `MODOPS_GITHUB_OFFLINE=1` / `MODOPS_NEXUS_OFFLINE=1` refuse it for that source, as for discovery.

Exit codes follow the other source-capture commands: a `CAPTURED` snapshot (every row captured, see the status words below) ends with the human action `CANDIDATE_RESEARCH_REVIEW_REQUIRED` (exit 3, NEEDS_HUMAN: a person still has to review the text), a `PARTIAL` or `PLANNED` one additionally with `CANDIDATE_RESEARCH_INCOMPLETE` (exit 4, DEFER). Neither exit is approval. A catalogue with any unsupported, unavailable, identity-only, partial, pending or mismatch row, a `--fetch` run that makes zero calls, and a catalogue of only unsupported rows are always `PARTIAL`, never `CAPTURED`; a `PARTIAL` snapshot may still be kept and used for a draft, but only as labelled partial, unreviewed material.

## What is read

Only the exact selectors of the catalogue rows; nothing is guessed from a latest release, a page or a search.

| Source | Reads (documented endpoints only) | Document kinds, labelled scope |
|---|---|---|
| Public GitHub release candidate (`github-release` retrieval with the exact tag) | the repository, the release for the exact tag, the tag's commit (`commits/tags/<tag>` with the documented `Accept: application/vnd.github.sha` media type: a tiny bounded ASCII body that must be exactly 40 lowercase hex characters, never the commit's JSON with its file diffs), then `readme` and `license` with `ref` set to that full commit SHA | `github-release-notes` (release tag), `github-readme` and `github-license` (repository at that commit) |
| Nexus candidate (`nexus` retrieval, Skyrim Special Edition) | one credential-free GraphQL query per mod using the field set `mod_check` already uses (mod summary and requirements, selected file description), plus the `modFiles` `uri` field `nexus_mcp` already reads | `nexus-mod-summary` and `nexus-requirements` (mod level, **current page**), `nexus-file-description` (**selected file only**) |

Everything else is an explicit gap, never dropped: local files, other communities, rows without the exact selector, a tag literally named `latest`, a non-numeric asset id, and rows beyond the per-run limit are listed as `unsupported` or `pending`.

Identity is validated before any text is kept.
- For GitHub: the repository is public, its `full_name` equals the selector and, when the candidate id `github.<repo id>.<asset id>` binds a repository id, that id matches; the release is the exact non-draft tag; the selected asset id is listed on it, uploaded, with the catalogue's file name and, when the catalogue knows a SHA256 and GitHub publishes a comparable `sha256:` digest, the same digest.
- A digest that GitHub does not publish (missing or null) is the honest `DIGEST_NOT_PUBLISHED` gap, **not** a mismatch and not a verification; an unsupported or malformed digest form is the `ASSET_DIGEST_UNSUPPORTED` gap, never equal to anything.
- Only a published, comparable, different digest is `ASSET_DIGEST_MISMATCH`.
- In both gap cases the archive binding stays unverified: no asset is downloaded and no licence or rights are inferred.
- For Nexus: the mod id answers, the file id is listed exactly once, its `version` equals the catalogue version and, when both are plain archive names, its archive equals the catalogue file name.
- A mismatch records an `identity` gap (`mismatch` status) and **no** text.
- An upstream mod id alone is not an identity: the Nexus observation exists only after the selected file id, version and archive were confirmed from the answer.
- The mod's current version is allowed to differ from the selected old file's version.

No asset, archive, binary or repository is downloaded or cloned.
- Links found in author text, `download_url`/`html_url` fields and redirects are never followed (a redirect is recorded as an `absent` gap).
- No account, API key, V1 endpoint, scraping or challenge handling is involved.
- An HTTP error, rate limit or transport/deadline failure stops the whole bounded capture at that point without retry or probe: the current candidate is `partial`, every later one `pending`.
- A GraphQL-level answer problem is an `error` gap for that mod only, and so is an oversize or unusable answer for one GitHub source (the answer is not read, the capture continues with the next source); that never swallows a rate limit or the overall deadline.

**Server binding of README and licence text.**
- The contents answer is untrusted metadata.
- Its own returned `url` is parsed (never fetched) and must be `https://api.github.com/repos/<the catalogue repository>/contents/<the answer's path, correctly percent-encoded>?ref=<the exact resolved full commit SHA>`: a fixed host, the repository segment, the payload path, and a query that is exactly one `ref` equal to that SHA.
- An absent, duplicate, foreign, default-branch or different `ref`, or a differing repository or path, is a `*_REF_UNBOUND` gap and **no text is kept**.
- Requesting a ref is not enough, because the endpoint's behaviour for a commit SHA is documented only as "a Git reference" and a silent fallback to the default branch must not be recorded as the repository at that commit.
- The returned `url` is kept as `response_url` in the document source, and the offline validator applies the same check again.

## Snapshot (`modops.candidate-research.v1`)

A closed, strictly validated JSON object with no null values:

- `status` `PLANNED` / `CAPTURED` / `PARTIAL`; `qualification` is always `unreviewed`; all of `credentials_used`, `asset_downloaded`, `links_followed`, `semantic_review`, `rights_inferred`, `authorizes_install`, `accepted` are `false`.
- `input`: the catalogue's raw SHA256, byte count, id and candidate count. `limits`, `calls.logical` and `stop` record the bounds and any source stop.
- `candidates`: exactly one record per catalogue row, in catalogue order: `candidate_id`, the canonical `source_row_sha256`, the `selector` (exact repo/tag/asset or mod/file identity, or the unsupported community and route), `status` (`captured`, `identity-only`, `partial`, `unavailable`, `unsupported`, `pending`, `mismatch`), `observed` normalized facts (including the asset's `digest` and `digest_status`, and the `commit_request` that names the commit-SHA media type and the ASCII-text representation), `documents` references, `requirements` and `gaps`.
- `documents`: deterministic ids, the document kind and its **scope**, a source object (request, repo/tag/commit or mod/file ids, blob SHA, upstream-detected licence labels), `observed_at`, exact byte count and SHA256, line count, the exact text as `text_base64` and bounded `passages` (id, line range, character offsets and SHA256 of the exact passage text).
- `scope_view`: counts by status, community and document kind, how many rows have a confirmed source identity (`identity_confirmed`), the unsupported/pending/mismatch/partial/unavailable/identity-only ids, the requirement counts and the list of requirements **not** matched to a catalogue mod. Counts describe only the researched catalogue; no requirement is resolved and nothing is selected or ranked.

**Status words.**
- Every status is re-derived by the validator from the retained gaps, documents and response-derived observation, never from a flag the writer asserts.
- A candidate is `captured` only when its selected source identity was confirmed from the answers (a non-empty observation) **and** at least one author document was kept and no read failed; optional documents the source honestly lacks (no release notes, no README at that commit, an empty requirement list) are `absent` gaps that stay visible.
- `identity-only` means the identity was confirmed but no author text was kept (there is always a gap saying why), which is not meaningful complete research.
- `unavailable` means the source, repository, release, mod, publication or selected file could not be confirmed (not public, redirected, no such release, mod missing or unpublished, selected file no longer listed); that is not evidence of deletion, and no text is kept.
- `partial` means a read failed, an answer was invalid or oversize, a text exceeded a bound, a digest form was unsupported or a source stop interrupted it.
- `mismatch` means the selected identity disagreed with the catalogue (no text is kept), `unsupported` means no exact reader exists, and `pending` means it was not attempted (offline plan, an earlier stop, or the per-run limit).
- The snapshot is `CAPTURED` only when **every** row is `captured`; any other row, including unsupported ones, a zero-call `--fetch` and an all-unsupported catalogue, makes it `PARTIAL`, and `PLANNED` offline.
- Confirmed identity with zero author documents is never reported as complete research.

**Representation labels.** Document text is *a decoded UTF-8 representation of normalized API JSON*: a base64 file body decoded from the contents answer, or one exact string field of a JSON answer (and, for requirements, sorted-key JSON lines). It is **not raw HTTP bytes** and not authenticated by the provider; observed metadata strings are normalized (control characters replaced, length bounded) and are not exact. README and licence bytes are checked against the returned Git blob SHA by recomputing it. Absent or unavailable text is a gap, never proof of permission, deletion or incompatibility; an empty Nexus requirement list is a gap, never "no dependencies".

**Author claims stay author claims.**
- A repository licence marker is recorded as *upstream-detected* metadata and its text as author evidence about that repository at one commit; it grants nothing for a packaged mod, fonts or native payloads (GitHub's own detection does not account for dependencies or other asset licences).
- File-level text (`nexus-file-description`) and mod-level current text are different scopes and different document kinds.
- Requirement entries link a Nexus mod id to a catalogue candidate only when exactly one same-game Nexus candidate matches (`catalogue-mod-match`); `unmatched`, `ambiguous`, `external` and `no-id` stay visible, and even a match is an id match, never a satisfied dependency.

**Bounds.** At most 32 candidates are researched per run (the rest are `pending` with `CANDIDATE_LIMIT`), 1–200 logical calls, a 10–900 s wall-clock deadline, 30 s per answer, 256 KiB and 8,000 lines per document, 2 MiB of distinct text, 4 MiB of serialized documents and 12 MiB for the snapshot; larger text is a `too-large` gap and is never silently truncated. Transport is the shared public-host, no-redirect, deadline-bounded reader.

**Offline re-derivation.**
- The same validator (`candidate_research.validate`) re-derives a snapshot from its own bytes: document ids, byte counts, digests, line counts, every passage, Git blob SHAs, selector bindings, statuses, requirement links and the scope view.
- Given the catalogue it also refuses a stale input hash, a changed row, a candidate missing from or foreign to the catalogue, wrong ordering, a document attributed to a selector it does not belong to, an edited fixed label or limit, an offline plan used as capture, an unbound or foreign contents `url`, a source-absence gap beside a confirmed identity, a missing-digest or unsupported-digest gap that does not match the retained digest, and any serialized snapshot above the bound.
- It trusts no reported count or status.

## What this does not claim

- Not source provenance (it cannot satisfy `provenance`), not a `review-document` (it cannot satisfy a topic reference), not a rights, compatibility, resource or ranking judgment, and not a statement that the author's text is true.
- No semantic interpretation of any text is implemented: reading a README or requirement for meaning, conflicts between texts, and turning them into reviewed facts remain a person's or controller's work, captured in their own review document.
- Not a coherent composition acceptance, dependency solver, installation or runtime evidence, and not complete source coverage: unsupported communities and topics (local files, other communities, rights beyond licence text, changelog history beyond the selected release, Nexus requirement details beyond the public fields) remain manual gaps.
- Nothing here has been run, built or tested; this page describes source, not a qualified path.
