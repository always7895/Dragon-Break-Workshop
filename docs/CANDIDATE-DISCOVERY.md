# Community candidate discovery and tracking

`discover-candidates` adds source discovery before `candidate-intake` and the new-modlist planner. It searches the public Nexus Skyrim SE catalogue or GitHub repositories, observes explicitly watched releases/files, and compares metadata across captures. It does not download a mod, log in, install, score quality or approve compatibility.

**Current implementation status (2026-10-06):** the AGENTS checks pass on this source, committed to the develop branch. It remains runtime-unqualified and unaccepted; static/synthetic checks are not live discovery or end-to-end qualification.

## Request

```json
{
  "schema": "modops.candidate-discovery-request.v1",
  "id": "world-map-discovery",
  "queries": [{"id": "world-maps", "query": "*world*map*", "count": 10}],
  "watch_mod_ids": [],
  "selections": [],
  "max_calls": 31,
  "deadline_s": 180
}
```

Queries have unique lowercase ids, wildcard query text up to 200 characters, and count 1–50. At most 20 queries and 50 explicit watched mod ids/selections are accepted. A request needs at least one query, watched id or selection. `max_calls` is 1–121 (default 31), counting search/info/file-list calls. Each discovery call uses one credential-free GraphQL POST with no redirects or automatic retries, an 8 MiB accepted JSON-body limit checked before parsing, and a 30-second network deadline. Optional `deadline_s` is 10–600 (default 180) and bounds the combined network work through shared DNS/TLS/socket budgets. This bounded adapter is specific to discovery; existing standalone Nexus operations retain their transport. A capture observes at most 50 mods and retains at most 1000 tracking fingerprints. Unobserved work is queued before the next refresh's already-observed ids, so a bounded capture can resume instead of repeatedly reading only its first page. Scope overflow is listed explicitly, never called a mod removal.

When actual mod/file ids have been examined, a selection is:

```text
{"id":"an-explicit-choice", "mod_id":<observed mod id>, "file_id":<observed current file id>,
 "family":"world-maps", "categories":["world-maps"]}
```

The angle-bracket values must be replaced with real positive integers; this is a shape illustration, not a fabricated observation. Family/categories are proposals, not proof that mods are equivalent or compatible. No first-file/latest-file guess is made.

## GitHub request

Use a separate request and snapshot chain for each source:

```json
{
  "schema": "modops.github-discovery-request.v1",
  "id": "github-skyrim-candidates",
  "github": {
    "queries": [{"id": "skyrim", "query": "skyrim special edition", "count": 10}],
    "watch_repos": [],
    "selections": [],
    "max_calls": 11,
    "deadline_s": 180
  }
}
```

A watched entry has `repo` (`owner/repository`) and optional `tag` (default `latest`). An explicit selection additionally has `id`, positive numeric `asset_id`, `family` and `categories`. Use observed asset ids, not release ids or filenames. Intake requires a published, non-prerelease release and a matching release asset; it never selects a source-code archive or first asset implicitly. Repository search is not Skyrim compatibility evidence.

GitHub uses public unauthenticated metadata with bounded calls/deadlines, no credential lookup and no asset download. `MODOPS_GITHUB_OFFLINE=1` refuses GitHub fetches. Previous snapshots must match the source and request id. Partial captures retain pending work and fingerprints; unavailable releases never mean deletion. Both source snapshot types use the same launcher controls and `candidate-intake` command. GitHub-provided asset digests remain unverified claims, not locally verified archive hashes.

## Cross-source batch capture

A `modops.candidate-discovery-batch-request.v1` request has `id`, `sources` (1–8 complete Nexus/GitHub request objects) and optional `max_calls` (default121, maximum121). Source ids must be unique. Each source retains its own call budget; their sum must fit the batch cap. Nested discovery batches are not accepted. This uses the same CLI and launcher controls, without separate manually assembled intake files.

All request shapes and prior tracking snapshots are validated before the first fetch. The batch stops contacting later sources after a provider error, retaining their planned pending work. A refresh uses the previous complete batch snapshot; source membership must remain the same so tracked watches cannot silently disappear. Partial snapshots preserve each child's observations and pending work. Nexus discovery does not retry within a logical call; every child retains its bounded network budget.

Only sources with explicit selections contribute to batch intake. Every such source must have complete, valid selections, and the combined catalogue must pass collision validation. The emitted `intake` is a cross-source observation envelope; importing the complete batch binds the complete snapshot bytes. Search-only sources may remain as discovery evidence without fabricated file choices. Total serialized output remains bounded by the existing input-size ceiling. Metadata capture, even when CAPTURED, does not authorize review, installation or replacement.

## Commands

These are usage examples, not recorded executions:

```text
python tools/modops.py discover-candidates --request request.json --out discovery-proposal.json
python tools/modops.py discover-candidates --request request.json --fetch --out discovery-001.json
python tools/modops.py discover-candidates --request request.json --previous discovery-001.json --fetch --out discovery-002.json
python tools/modops.py candidate-intake --observations discovery-002.json --out unreviewed-candidates.json
```

Add `--target-mo2 <instance>` to protect that instance from output writes. The request, previous snapshot, output and stage report cannot alias one another; use a new output for each capture. `MODOPS_NEXUS_OFFLINE=1` refuses `--fetch`. Without `--fetch`, only a no-network proposal is produced.

`CAPTURED` means the requested bounded source work finished, not that a candidate is approved. `PARTIAL` preserves observed data, the error and unobserved ids; it never interprets absence as a deletion. Per-mod fingerprints survive partial captures, and popularity counters are excluded from change detection. `new` means newly observed by this request, not a newly published release. Only public source metadata is used; no Nexus API key or credential lookup is needed.

The snapshot contains input byte bindings, capture time, query matches, observed records, changes, retained fingerprints and explicit gaps. Full normalized public response objects are retained as base64 UTF-8 JSON with SHA256. They are not original HTTP bytes, a trusted publisher signature or an archive digest. Encoding preserves multiline descriptions without turning them into invalid strict planner strings.

If all explicit selections pass the existing intake shape/identity/current-file rules, an `intake` object is provided. `candidate-intake` can consume the complete snapshot directly and binds its full bytes. Unknown archive names remain unknown; hashes, rights, resource budgets, runtime compatibility, semantic dependencies and quality rankings are never invented. The resulting catalogue remains `unreviewed`, so planning still refuses installation until real review evidence is supplied.

## Launcher

Single-source and batch captures use the same fresh-modlist discovery card: request, optional previous snapshot, selected source snapshot, offline proposal, explicit fetch/refresh and explicit unreviewed intake. Every action uses a new evidence directory. The latest capture can be reused for refresh after restarting the launcher. Import never automatically selects the catalogue for installation or starts another stage.

These are bounded source connectors, not exhaustive community coverage or a daemon. Other community connectors and remaining automation are separate follow-ups. The launcher packages the GitHub adapter with the Nexus and semantic-patch siblings; modops loads these by absolute bundled path, including under isolated embedded Python, without broadening the module search path. Runtime acceptance and actual performance tuning are not established by source metadata.
