# Explicit semantic override artifacts

**Qualification status (2026-10-06):** the AGENTS checks pass on this source, committed to the develop branch. It remains runtime-unqualified and unaccepted; static/synthetic checks do not establish artifact correctness in the game.

`patch-trial-overrides` produces an actual isolated ESP from explicit, source-bound WRLD field-forwarding rules. It does not decide which mod's intent is preferable, install/enable the output, run xEdit/generators/the game, or promote a profile.

## Supported operation

The current trial's receipt, journals, installed bytes, actual profile order and original candidate declarations must be readable and consistent. Every active trial plugin must have one receipt-known provider. The parser walks the complete original record/group framing and strictly decodes requested canonical identities; unrelated record payloads are **not** declared semantically valid. A later provider cannot be skipped merely because its record signature differs.

Every active trial plugin must have one receipt-known provider **or be exactly one byte-proven inline-plugin pair** of the checked `--admission` (see below). Rules name the origin plugin and six-digit object id, exact donor and expected last observed provider with SHA256, and fields to forward. Different winning plugins need separate requests so their master namespaces are never mixed. Initial support:

| WRLD fields | Operation |
|---|---|
| `ICON` | Copy one bounded relative resource-path string |
| `MNAM` + `ONAM` | Copy together: TES5 map dimensions/cell/camera data and four-float map scale/offset |
| `NAMA` | Copy one finite positive LOD multiplier |
| `TNAM` + `UNAM` | Copy the HD LOD diffuse/normal resource-path pair together |

No field is inserted when absent or chosen heuristically. Requested fields must occur exactly once in both records. Existing parent-map/LOD inheritance is not silently disabled. Unchanged requested bytes keep their original framing; unchanged records do not generate redundant overrides. If nothing differs, no output directory/ESP is created.

The winner must be non-light and non-localized, with ordinary file-local FormIDs and supported SSE form-version44 records directly in a top-level WRLD group. Its ordered masters are preserved and its own plugin is appended, so untouched ordinary references retain their namespace. Master/output names must be unambiguous ASCII names within the supported ordinary index capacity. Unsupported WRLD extensions and cloud-model fields currently stop the operation rather than being guessed safe.

`RNAM`, `MHDT` and `OFST` spatial caches are omitted, not forwarded: pinned TES5Edit definitions explicitly mark them `NoCopyAsOverride`. All other supported, unselected subrecord spans are preserved, including extended framing. No child world/CELL/reference groups are copied. A new regular, non-localized header and one WRLD group are serialized; record compression state is retained.

Both donor and winner need modification permission and evidence in the receipt-bound catalogue. That is not permission to redistribute generated content.

## Trials installed from an admission: the effective inline-plugin view

**Source-only and untested.** `patch-trial-overrides --admission <manifest.json>` (and the launcher's standalone action, whose **Source admission** field is passed through) audits a trial that was installed from an admission with that admission's typed proofs ([continuation](GENERATED-ARTIFACT-ADMISSION.md#continuation-admitting-from-a-trial-that-was-installed-from-an-admission)). A plugin name that two receipt mods provide is still refused (`PROVIDER_UNKNOWN`) **except** exactly one source plus its same-name inline-plugin overlay whose installed bytes the audit just proved against the checked intent (the same proof the `--record-overrides` projection uses). That name is then seen once, as the overlay, with the same plugin name, FormIDs and masters; the overlay's bytes are what the rules' `winner`/`donor` digests must equal, the shadowed source's digest is refused as a changed source, and records are read from the overlay only. Modification rights must be `allowed` with evidence for both the pair's original source candidate and its actual overlay holder, because the new package is derived from the overlay's bytes (one check when they are the same candidate; no right is inferred from the other candidate or assumed for the generated overlay); the pair is **not** ordinary duplicate acceptance: unproven pairs, third or competing providers, bytes other than the intent's, and every limit above stay refusals.

The manifest keeps the raw evidence in `inputs`: `effective_inline_pairs` (plugin, source and overlay mod, bytes and SHA-256), `effective_view_sha256` (the helper `tools/admission_continuation.py`) and `effective_intent_sha256` (the source admission); admission re-derives them from the source trial and refuses any difference. The packaged candidate's provider is the overlay mod, and its reviewed dependencies must retain both the overlay and its source (the plugin's master order depends on the source's position).

## Rules

Shape illustration only — replace the placeholder names, canonical id and SHA256 values with observed source facts; this is not a mod recommendation or an executable recipe:

```json
{
  "schema": "modops.semantic-override-rules.v1",
  "plugin_name": "MyMapOverride.esp",
  "rules": [{
    "id": "explicit-map-fields",
    "origin": "Origin.esm",
    "object_id": "000123",
    "type": "WRLD",
    "donor": {"plugin":"MapDonor.esp", "sha256":"<64 lowercase hex characters>"},
    "winner": {"plugin":"CurrentWinner.esp", "sha256":"<64 lowercase hex characters>"},
    "fields": ["MNAM", "ONAM", "ICON"]
  }]
}
```

At most128 rules; unique rule ids and record/field assignments. Donor digests and winner expectations must still match current source bytes. A requested winner is a precondition, not a way to disregard later providers.

## CLI and launcher

Usage examples, **not recorded executions**:

```text
python tools/modops.py --report preview-report.json patch-trial-overrides --target-mo2 <instance> --receipt <trial-receipt> --candidates <original-catalogue> --patch-rules patch-rules.json --out-root <existing-parent>/new-artifact
python tools/modops.py --report build-report.json patch-trial-overrides --target-mo2 <instance> --receipt <trial-receipt> --candidates <original-catalogue> --patch-rules patch-rules.json --out-root <existing-parent>/different-new-artifact --execute
```

`--plan` optionally cross-checks the original receipt-bound plan. The existing audit file/hash budgets apply across source reads and rechecks. The output's parent must already exist; its directory must be new. MO2/game/save roots, formal baseline root declarations, protected tool namespaces and input/output aliases are excluded. Unknown links/identities fail closed. Baseline declarations are only read, never regenerated or saves altered.

The new-modlist launcher page exposes receipt/rule selection and separate compute/write/package actions, using the candidate catalogue above. It creates a new evidence location per action and never starts installation or activation afterward. The optional fresh-list pipeline step freezes rules at run creation and requests the private package automatically, only after preceding PASS stages.

## Private acquisition package

`--package` with `--execute` additionally writes a deterministic local ZIP containing only the generated ESP, plus `unreviewed-candidate.json`. No source plugins, absolute paths or receipt files are placed inside the ZIP. The ZIP uses a fixed entry timestamp and stored compression. Package bytes are exclusively written and read back, and the final manifest binds their names, sizes and digests. Another source recheck precedes the completion marker. A NO_CHANGE result creates neither patch nor package.

The candidate catalogue is deliberately **unreviewed**. Its generated identity/version derives from the plugin digest; category/family are proposals. Its source page is the winning source candidate's provenance, not a claim that the upstream author publishes this generated archive. ZIP hash is recorded but hash trust remains unverified. Rights, dependencies, ranking, resources, runtime support and compatibility are not invented; exact master requirements remain in the artifact manifest for review.

Integration uses a reviewed combined catalogue and a new plan/acquisition/new-trial install through the existing guarded commands. Supply the private ZIP as a local acquisition file. Do not edit the producing trial's receipt, append to its profile lists, or treat this catalogue as a review bypass. The package grants no redistribution right or installation permission. The launcher retains package/report bindings on NEEDS_HUMAN and starts no later mutation.

## Artifact contract

- The ESP is written exclusively, read back and compared with the constructed bytes.
- Rules, builder source, trial snapshot and inspected plugin bytes are checked again before publishing completion.
- A verified pending manifest is published under `manifest.json` without replacing another file. That filename is the completion marker; an interrupted directory is not a completed artifact and is retained, not adopted/cleaned automatically.
- Manifest inputs bind the receipt, rules, observed plugin order/digests and builder sources. Field details retain before/after hashes, donor/winner identities, unchanged choices and removed spatial-cache hashes.
- `BUILT_UNVERIFIED`, `activated:false`, `runtime_ready:false`, `accepted:false` are intentional. No full-game/VFS winner, external/base-game/CCC closure, resource existence or runtime compatibility is asserted. Stage reports retain the auditor's unresolved findings and may return NEEDS_HUMAN.

This is a bounded initial semantic producer, not universal conflict resolution. More record families, light-winning/master contexts, automatic rule selection, controlled artifact activation, generators and full orchestration remain separate work.

## Format provenance

Layout facts were read from TES5Edit commit `9fb016884bec138ea6c7b872cec831537d464c3e`, [common definitions](https://github.com/TES5Edit/TES5Edit/blob/9fb016884bec138ea6c7b872cec831537d464c3e/Core/wbDefinitionsCommon.pas) and [TES5 definitions](https://github.com/TES5Edit/TES5Edit/blob/9fb016884bec138ea6c7b872cec831537d464c3e/Core/wbDefinitionsTES5.pas). The toolkit implementation is independently authored. Source research is not artifact or runtime qualification.
