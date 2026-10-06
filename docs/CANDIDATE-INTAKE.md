# Captured candidate intake (`candidate-intake`)

This is the first data-entry step for comparing different mods of a proposed function, not an automatic community crawler or a replacement decision. It reads saved Nexus or GitHub observations, imports exact identities into [`plan-new-modlist`](NEW-MODLIST-PLANNER.md), and deliberately leaves that catalogue **unreviewed and BLOCKED**. No network requests, downloads, installs, profile changes, or native tools run.

```powershell
python tools/modops.py --report intake-report.json candidate-intake --observations observations.json --out candidates.json
python tools/modops.py --report plan-report.json plan-new-modlist --candidates candidates.json --request request.json --hardware hardware.json --out plan.json
```

Both commands normally exit **3 (NEEDS_HUMAN)** for these unreviewed inputs; that status means missing evidence, not a successful replacement. The plan selects nothing and `acquire-new-modlist --execute` refuses it without creating a cache. An authorized controller can research missing evidence; intake never invents it to make an unattended run advance.

## Observations

The working-copy [`discover-candidates`](CANDIDATE-DISCOVERY.md) feature can now collect and refresh this metadata. Intake also accepts its complete snapshot when the snapshot contains a valid `intake` object from explicit file selections; the complete snapshot bytes remain the evidence binding. This integration is not yet tested or accepted and does not upgrade an imported catalogue's review status.

GitHub discovery snapshots and `modops.github-candidate-observations.v1` observations use the same command. See [discovery requests](CANDIDATE-DISCOVERY.md) for explicit release-asset selection.

To combine sources, supply a `modops.candidate-observation-batch.v1` object with `id` and `sources`: each of 1–32 source entries is `{"observation": <complete source snapshot or observations object>}`. Nested batches are rejected. The entire batch bytes become the evidence binding; no referenced files are fetched. Every source must have complete explicit selections. Duplicate ids, install names, archive names or hashes refuse the whole combined catalogue rather than silently preferring a provider. The merged catalogue remains unreviewed. [Lifecycle proposals](CANDIDATE-LIFECYCLE.md) compare declared selections without live replacement.

Use the read-only Nexus tools to discover names, then capture `nexus_mod` and `nexus_mod_files` for each mod. Save their **decoded JSON payloads**, not the MCP `content` wrapper, into the following envelope. Choose an exact file id explicitly; intake never guesses a successor or picks the most downloaded/latest file. The same proposed `family`/`categories` can group different mods for comparison, but does not establish compatibility, functional equivalence, or safe removal of either mod.

Synthetic shape example (not real source evidence or a recommendation):

```json
{
 "schema": "modops.nexus-candidate-observations.v1",
 "id": "example-discovery",
 "observed_on": "2026-10-01",
 "entries": [{
  "mod": {
   "modId": 11,
   "name": "Example Map",
   "status": "published",
   "url": "https://www.nexusmods.com/skyrimspecialedition/mods/11"
  },
  "files": {
   "mod_id": 11,
   "files": [{
    "fileId": 22,
    "version": "1.0",
    "category": "MAIN",
    "date": "2026-09-29",
    "archive": null,
    "url": "https://www.nexusmods.com/skyrimspecialedition/mods/11?tab=files&file_id=22"
   }]
  },
  "file_id": 22,
  "family": "world-map",
  "categories": ["world-map"]
 }]
}
```

Retain the complete captured payloads when available. Additional mod/file metadata is not promoted to planner judgments: download counts are not quality scores, archive size is not peak VRAM, and a blank requirements list is not proof of no dependencies. The input SHA256 in catalogue evidence/report binds the exact parsed bytes, including that unused metadata; keep those bytes alongside the output. It is not a signature, source authentication, currency check, or proof of a review. `observed_on` is a caller-stated capture date, not `reviewed_on`.

Inputs use the planner's bounded strict UTF-8 JSON reader (no BOM, duplicate keys, nonfinite numbers, control characters or excessive nesting), allowing null in the captured metadata. Envelope/entry fields are closed. Maximum 50 selections and 5,000 files per listing. Ids are positive integers; mod/listing ids, canonical Skyrim SE URLs and the selected file id must agree. Only published mods and current file categories are imported. Duplicate file ids and catalogue identities are refused. Missing/invalid versions, dates or names are not silently repaired. An absent/null archive name becomes `unknown`; a storage path supplied as an archive name is refused, not reduced to a guessed basename.

Output/report protection is shared with the planner: inputs cannot be overwritten, reports cannot alias the catalogue, and links/hard-linked destinations are refused. Supply `--target-mo2` to forbid either output inside that instance. This is an output guard, not discovery of every installed MO2 instance or a live-write authorization.

## Planner connection and remaining evidence

Output is `modops.new-modlist-candidates.v1`, not a second candidate database:

- Catalogue `qualification: unreviewed`, `reviewed_on: unknown`; planner always reports `CATALOGUE_UNREVIEWED`, even if someone fills the candidate scores.
- Exact Nexus mod/file retrieval ids and the **file's version**, not the mod page's version.
- Unknown archive names, SHA256/trust, rights, cost, runtime, SKSE presence/status, FOMOD answers, resource costs, zh-TW coverage, dependencies, conflicts and generators. Ranking stays `unreviewed`.
- Family/category membership and file selection are caller proposals only. No installed baseline, removal list, save migration, patch closure or rollback authorization is inferred.

The planner also refuses each unknown dependency/conflict/generator list, archive name or SKSE status independently, including when pinned or copied into a reviewed catalogue. `[]` still means a reviewed declaration of none, distinct from `unknown`.

The [candidate review bridge](CANDIDATE-REVIEW.md) (`prepare-candidate-review`, then `review-candidates`) can record a person's explicit, hash-bound review of this catalogue as a new `owner-reviewed` catalogue. It binds exact source rows and evidence bytes, refuses unknown facts and partial coverage, and does not authenticate the declarations or verify what the evidence says. It is source-only and unverified.

Before any usable plan, evidence must establish the actual archive/hash, permissions and cost, runtime/DLL support, FOMOD choices, complete dependencies/conflicts/generators, resources and reviewed ranking. Complete those under the existing catalogue review policy; never relabel real observations `synthetic` or claim an owner review that did not occur. Cross-mod replacement additionally needs the source/mod selection policy, dependency/removal/patch assessment, save-risk and rollback plan, and isolated runtime tests. Fresh metadata or engineering tests do not establish a safe replacement, best hardware fit or runtime PASS.
