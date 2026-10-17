# Reviewed generated artifacts into a separate trial

**Source-only, unverified implementation. No tests, builds, provider probes or live operations have qualified this path.**

`admit-generated-artifact` bridges the private outputs of [semantic patch production](SEMANTIC-OVERRIDE-PATCHES.md), [trial localization](TRIAL-LOCALIZATION.md) and [native generation](GENERATION-EXECUTION.md) into ordinary planning, acquisition and new-trial installation. It does not append to the producing trial, rewrite its receipt or approve runtime behavior. A package's original `unreviewed` catalogue and false acceptance/activation flags are never changed.

## Native generation packages (new source-only path)

`modops.native-generation-artifact.v1` packages retain exact `execution_inputs`. Admission reobserves their completed execution without spawning, repairing or retrying native code. Producing receipt, archive/version/modification rights, producer bytes, protected snapshots, controls, output membership and diagnostic/export evidence stay bound; drift refuses admission.

Native ZIPs use a **separate streaming verifier**: 1–4,096 ZIP_STORED members, at most1 GiB of member bytes, no ZIP64/encryption/compression/descriptors/extras/comments, exact producer metadata and contiguous local/central framing.
- Full archive SHA256 precedes framing interpretation, then every member's size/SHA256/CRC is checked.
- All reads charge the shared hash budget and deadline; no extraction.
- The old16 MiB/file and128 MiB Reader limits remain unchanged.
- Separately typed native evidence/archive bindings are capped at 32 rows and 2 GiB aggregate and rechecked by installed-trial audit and launcher continuation.
- A successor admission may carry such an archive above the 16 MiB Reader bound only through the separate typed streaming copy described in the continuation section (source flow written, NOT_RUN: nothing was tested, built or executed).

Native reviews also require `native_format_scope: "tes5se-generated-behavior-candidate"` and nonempty `native_format_evidence` referring only to the review's verified `sha256:<digest>` evidence. This is a review declaration, **not computed Havok validation or authenticated reviewer identity**. Suffixes, registration, ZIP integrity or process exit alone do not prove valid behavior semantics.

Catalogue-only native review grants no loose exception.
- Overrides need the distinct scope `separate-new-game-native-catalogue-and-loose-intent`, the exact complete differing `loose_paths` (max4,096; no duplicates) and bound `loose_evidence`.
- The resulting `modops.native-generated-loose-intent.v1` is **not** the table policy.
- Paths are exact admitted registered HKX members or the two known animation-data text tables; every original provider and its bytes, rights, archive/version and actual priority remain bound.
- Source aliases/file-folder clashes refuse.
- Identical/new paths receive no declaration.
- The builder caps source traversal at 2 million entries, provider rows at 65,536 and source dependencies at 64; output metadata still must fit the existing document cap.

Installed audit recognizes only an exact full provider/byte/actual-winner match and labels it `REVIEWED_GENERATED_BEHAVIOR`, retaining raw differing counts. Containers, record conflicts, other loose files, full game/VFS closure and runtime gates are not waived. Readiness/acceptance remain false. No new code was imported, tested, built or run; Herdr helper completion and dispatch-only JEV PROCEED do not qualify it.

## Inputs and outputs

Required arguments:

- `--target-mo2`, `--receipt`, `--candidates`, `--request`: the producing target, published install receipt and **exact original** catalogue/request bytes bound by that receipt. The catalogue must already be owner-reviewed; synthetic/unreviewed bases cannot gain approval through this command.
- `--artifact-root`: completed private semantic, localization or native artifact directory, including its manifest and packaged ZIP/catalogue files (semantic/localization also retain their loose outputs).
- `--review`: explicit review declarations described below. This command does not invent or obtain those declarations.
- `--namespace`: 1–40 lowercase ASCII letters/digits/underscores/hyphens, starting with a letter/digit. Use a new namespace for each independent trial.
- `--out-root`: a fresh private output directory with an existing parent.

Optional `--plan` binds the original producing plan as an additional audit input. Optional `--admission <manifest.json>` is the **source admission**: the ADMITTED admission manifest the producing trial was installed from, when it was installed from one (see the continuation section; it is a different file from `--review` and from the `--artifact-root` manifest, and it is refused as a destination of any output). `--max-files` and `--max-hash-mib` retain the source auditor's bounded inspection settings. `--report` is the global CLI report option.

Without `--execute`, inspection yields a `PLANNED` section and SKIPPED report, not usable output. With it, exclusive publication writes `catalogue.json`, `request.json` and, last, `manifest.json` (`modops.generated-artifact-admission.v1`, status `ADMITTED`). PASS means only that the explicit declarations and package/source byte bindings were admitted for ordinary planner checks. It is not installation, general conflict resolution, language acceptance or runtime PASS.

The combined catalogue contains exactly the producing receipt's candidates plus all reviewed package candidates. Base rows retain their facts; every installation folder label becomes `ModOps.<namespace>.<candidate-id-sha256-prefix>`. The complete original catalogue metadata/evidence is retained in the admission manifest; full16-reference lists are neither overflowed nor silently lost. The combined header cites the new explicit combined review, not inherited discovery approval.

The derived request retains the original runtime, categories, budgets, resolution and constraints.
- Its `exact_selection` names the entire combined set.
- Existing exact-selection constraints must equal the producing or combined set; contradictory pins/exclusions refuse.
- Exclusions already proven absent from the selected-only derived catalogue are omitted to avoid the normal planner's `EXCLUDE_UNKNOWN`; the original request remains hash-bound and the manifest records `excluded_ids_omitted_from_subset`.
- Exact selection prevents those ids from re-entering.
- The normal solver still checks family conflicts, dependencies, resources, rights, eligibility and target collisions.
- Source-bound admission is not a shortcut around that solver.

## Explicit review document

The strict root object has these fields, with no unknown keys:

| Field | Meaning |
|---|---|
| `schema` | `modops.generated-artifact-review.v1` |
| `id`, `reviewer`, `reviewed_on` | Safe planner id, nonempty reviewer description and ISO date |
| `scope` | `separate-new-game-catalogue-declarations`, the localization-only loose-intent scope below, the separately typed string-table scope below, the separately typed inline-plugin scope below, or the separately typed native scope above |
| `artifact_sha256` | Exact source artifact `manifest.json` digest |
| `generated_catalogue_sha256` | Exact packaged unreviewed catalogue digest |
| `source_catalogue_sha256`, `source_receipt_sha256`, `request_sha256` | Exact original producing input digests |
| `selected_ids` | Unique ids of precisely the producing selection plus every generated candidate |
| `evidence` | 1–64 objects containing only `file` and `sha256` |
| `combined_evidence` | Nonempty evidence references for the combined selection review |
| `candidates` | One object per generated candidate, containing only `id` and `facts` |

Evidence files are canonical relative paths under the review file's parent: no traversal or linked ancestors/files. Each must be nonempty, at most1 MiB and match its lowercase SHA256. Every review-fact `evidence` list and `combined_evidence` must use `sha256:<digest>` references to these exact files. Existing planner evidence-list limits still apply. A checksum proves which document was supplied, **not that its factual/legal assertions are true or that a particular person authored it**. No cryptographic authentication is claimed.

Each generated candidate's `facts` object explicitly supplies all of: `rights`, `cost`, `runtime`, `resources`, `ranking`, `localization`, `dependencies`, `conflicts`, `generators`, using the existing [candidate schema](NEW-MODLIST-PLANNER.md). It can fill unknown fields, not alter known identity, source page, version, archive name/digest, family, categories, SKSE or installer facts. Known dependency obligations cannot be removed/weakened. Complete free-acquisition/resource/ranking/dependency/conflict/generator declarations are required; other eligibility checks remain the planner's responsibility. No paid acquisition is enabled.

Required dependency alternatives must each be exactly one original id/version:

- Localization: the original source and every receipt provider of a packaged table, so the new overlay can be ordered after all its source-path providers.
- Semantic: the unique active winning provider, field donors and uniquely receipt-known plugin-master providers. External/unbound masters refuse this initial path; it does not infer base-game closure or assign a fabricated candidate id.

Dependencies bind versions for the solver, while admission separately checks original archive SHA256 values against the receipt, refusing same-version rebuilds. Upstream modification/translation rights cannot be overridden by a generated candidate's review.

### Optional exact loose-table intent

Catalogue approval alone is not permission to suppress conflicts. For localization packages only, an explicit `scope: separate-new-game-catalogue-and-loose-intent` additionally requires `loose_paths` (precisely every generated table path) and `loose_evidence` (nonempty verified evidence references). The catalogue-only scope refuses these additional fields instead of guessing intent.

Admission derives `loose_policy` (`modops.generated-loose-intent.v1`) from verified files, not caller-selected arbitrary hashes: each path, generated winner and complete source/provider byte set. It retains raw byte differences and false runtime/acceptance flags. Semantic record changes, other loose assets, folders and containers have no exemption through this policy.

`audit-new-trial --admission <manifest.json>` checks this trial's exact catalogue/request hashes, selected ids, folder namespace, generated/source archive identities and actual complete profile priority. Each reviewed path must have exactly the declared provider bytes and generated winner. Missing, stale, additional or differently ordered winning providers refuse the policy. The proof file is pinned and rechecked; all declared entries must actually be observed.

Recognized entries are labeled `REVIEWED_GENERATED_TABLE` and counted separately as `reviewed_differing`; the total `differing` count is unchanged. Other conflicts still require action. A valid policy is an explicit declaration of intent, not a claim of cryptographic reviewer authentication or semantic/runtime correctness. Record diagnostics with zero installed plugins are NOT_APPLICABLE; nonempty plugin streams keep their independent semantic-analysis gates.

### Optional exact string-table intent (v2 localization artifacts)

**Source-only and untested.** A `modops.trial-localization-artifact.v2` artifact (built with the explicit `--binary-strings` option, see [trial localization](TRIAL-LOCALIZATION.md)) takes a distinct validation path; the v1 loose-text path above is unchanged and a v1 artifact refuses any string-table field, including a `content` key on its package archives.

- The producer, guard **and codec** byte hashes, the closed `options` object and the complete string-table projection are rechecked: admission runs the same collection again over the receipt-bound installed bytes (loose tables, every applicable archive scan bound to its inventory SHA-256, extracted members, plugin localized flags, gaps) and requires `binary_sources`, `binary_containers` and `binary_gaps` to equal it exactly. Upstream modification and translation rights of each provider must be allowed with evidence.
- Each output `Strings/<plugin>_english.<kind>` is parsed strictly.
  - It must keep the original id set and order, carry for every untouched id exactly its decoded source value as canonical UTF-8 (the explicit source rule is bound in `options`; the rewritten untouched strings are recomputed and must equal the receipt-bound `normalized` count and `normalized_sha256` of the queue and of the output entry), change exactly the queued ids (no more, no fewer), carry UTF-8 targets that pass the artifact's **exact frozen rules snapshot** plus the escape-sequence equality check, and equal the codec's rebuild of the frozen source table byte for byte; the rebuild is reparsed and compared id by id, and the whole table must be valid UTF-8.
  - ZIP members, archive digests, package membership per provider and content type (`interface-text` / `string-tables`), required dependencies (source provider, lower loose providers and the owning plugin's provider) and the unreviewed catalogue are checked as for loose tables.
- A string table is intent-typed separately from loose Interface text.
  - Overlap exemption needs the distinct scope `separate-new-game-catalogue-and-string-table-intent` with the exact complete `loose_paths` of the generated members that overlap lower **loose** providers with other bytes, and verified `loose_evidence`.
  - The derived `modops.generated-string-table-intent.v1` has entries typed `interface-text` or `string-table` (a string-table entry must be exactly `Strings/<stem>_english.strings|dlstrings|ilstrings`; no plugin, script, DLL or other binary member can be named), the complete provider byte set, and `string_tables` bindings.
  - A catalogue-only review of a v2 artifact grants no exemption; the loose-intent scope is refused for v2 and the string-table scope for anything else.
- A packed-source table has no loose provider to conflict with, so it needs no exemption; its admission result carries `string_table_bindings` (container mod/path/size/SHA-256, member path/sizes/codec/SHA-256, owning plugin and its digest, generated output size/SHA-256).
  - `audit-new-trial --admission` checks `string_table_bindings` whenever the admission result carries them, whatever the loose scope (so a packed-only artifact reviewed catalogue-only is checked too), against the installed receipt inventories (container, plugin and generated member bytes), and requires the container and plugin to be in the same installed mod.
  - Under the string-table scope the policy's `string_tables` must equal those checked bindings exactly.
  - The bindings authorize nothing and observe no game behavior.
- Packed-origin Interface/Translations outputs in v2, v3 or v4 carry top-level `interface_bindings` (container/member and generated output bytes, without plugin identity; see [optional packed translation files](TRIAL-LOCALIZATION.md#optional-packed-translation-files---packed-interface)).
  - `audit-new-trial --admission` rechecks them against installed receipt inventories whenever present, under every loose policy, including `{}`.
  - They are refused alongside native bindings or native candidate review.
  - The string-table and inline-plugin policies (`modops.generated-string-table-intent.v1` / `modops.generated-inline-plugin-intent.v1`) accept an optional `interface_bindings` copy, but its presence and value must match the top-level bindings exactly; missing or differing copies refuse.
  - These bindings never populate loose-overlap entries and grant no exemption or runtime authority.
- Recognized loose-overlap entries are labeled `REVIEWED_GENERATED_TABLE` like loose text; archives, record conflicts, other files, the game's archive load order, fonts and runtime remain unwaived: the audit still reports archive contents as not parsed and a packed override is not a verified in-game winner. The replayed collection also scans, scan-only, a receipt mod's top-level archive named exactly like a base master (`<base master>.bsa` or `<base master> - Textures.bsa`); its tables are foreign copies, the game's own `Data` archives are not read, and an unexaminable one blocks selection.

### Loose-only packed Interface translation (v4 localization artifacts)

**L3b source-only, untested and runtime-unqualified.**
- `modops.trial-localization-artifact.v4` is loose translation text plus `--packed-interface`, with neither plugin mode.
- The shared producer mode validator requires options exactly `{"packed_interface": "skyrim-se-archive-precedence.v1"}` before admission accepts the required `codec_sha256` and `container_layer_sha256` pins or uses the packed view.
- Binary/inline fields are refused.
- V4 archives must have `content: "interface-text"`; string-table, inline-plugin, missing or other content types refuse.
- V1 remains untyped and has no options.
- The producer hashes exactly `{"files": manifest["files"]}` for the v4 catalogue inventory, never a `binary_files` key.

The ordinary loose checks and packed source/gap/member/output re-derivation apply, as do rights, complete ZIP coverage, fresh publication rechecks and optional font re-derivation with the same v4 options.
- Packed-origin members yield `interface_bindings` and are skipped when deriving loose-overlap decisions.
- Loose-origin decisions stay exactly `{path, winner, providers}`, **without `kind`**, like v1.
- V4 uses `separate-new-game-catalogue-and-loose-intent` and the ordinary `modops.generated-loose-intent.v1` tables policy, not STRING_POLICY or INLINE_POLICY.
- Because that policy's key set is closed, interface bindings are **top-level only**; policy-copy equality remains string/inline only.
- The existing `check_interface_bindings` rechecks the top-level list under every policy, including `{}`, without adding loose-conflict permissions.

Catalogue-only scope follows v1: it grants no loose-conflict exemption. A defensive guard requires nonempty interface bindings if a catalogue-only v4 artifact has no loose decisions; every member of a valid nonempty package necessarily yields a decision or a binding, so this guard cannot fail for valid output. V4 emits no string-table or inline-plugin bindings. The launcher admission reader remains unchanged: an ordinary tables policy or `{}` with no inline bindings grants no inline duplicate permission. Packed-model gap wording applies to v4 as well; nothing establishes engine priority, rendering or acceptance.

**Test phase NOT RUN:** v4 export/build with `--package` and admission (packed-only and mixed sources, with/without font selection), option/pin/field/content tampering, untyped ordinary-policy decisions and top-level binding rechecks; flag-absent v1 identity. No build or runtime qualification is claimed.

### Optional exact inline-plugin intent (v3 localization artifacts; same-name plugin overlays)

**Source-only and untested.**
- A `modops.trial-localization-artifact.v3` artifact (built with the explicit `--inline-plugin-text` option, see [trial localization](TRIAL-LOCALIZATION.md)) can carry same-name private plugin overlays: copies of receipt-known plugins under their original file names with only allowlisted inline text fields changed.
- Its admission is a **distinct, narrowly typed kind**, not permission for duplicate plugins in general.
- A v1/v2/v4 artifact refuses any inline field (and a v3 one any string-table field); the inline scope belongs only to v3.
- V3 requires it except for a narrowly bounded `separate-new-game-catalogue-declarations` review: `options` must be an object with `packed_interface: "skyrim-se-archive-precedence.v1"`, `inline_files` must be `[]`, there must be no derived loose-overlap decisions, and the re-derived `interface_bindings` must be nonempty (only packed-origin interface outputs).
- Without that option the original early scope refusal remains; catalogue-only review grants no loose-overlap exemption and carries no inline-plugin bindings.

- Admission re-runs the inline collection over the receipt-bound installed bytes (`tools/trial_localization.py` `collect_inline`: unique active providers, audited digests, strict framing, allowlisted fields, queued lines, gaps) and requires `inline_sources` and `inline_gaps` to equal it exactly; the producer, guard, **inline codec and inline intent** byte hashes and the closed `options` object are rechecked.
  - It then reconstructs every overlay from the **exact source plugin bytes** and the targets it reads out of the overlay: the same supported fields in the same order, a lock-step structural proof against the source (headers, masters, FormIDs, flags, versions, group labels, order, parent sizes, every non-target subrecord unchanged), exactly the queued lines changed (separators and unqueued lines unchanged, no field changed without a queued translation), each target passing the artifact's **exact frozen rules snapshot** plus the tab-escape equality check, the `normalized_fields`, change counts and `fields_sha256` equal to the producer's, and an independent rebuild from the source with the same content (compressed records compare by decompressed content, because a compressed stream is only a representation).
  - Upstream modification **and** translation rights of the source provider must be allowed with evidence.
  - Nothing is taken from a hash the artifact supplies.
  - Sizes: a source plugin is bound to 8 MiB and an overlay to 16 MiB (the codec's two explicit limits; an overlay beyond 16 MiB cannot be admitted).
- Overlap exemption needs the distinct scope `separate-new-game-catalogue-and-inline-plugin-intent` with the exact complete `loose_paths` (every overlapping generated member: plugin names and loose tables) and verified `loose_evidence`.
  - The derived `modops.generated-inline-plugin-intent.v1` has entries typed `interface-text` or `inline-plugin`, the complete provider byte set (the overlay winning, then its one source) and `inline_plugins` bindings.
  - Per plugin a binding names the overlay candidate, the source candidate with its bytes and SHA-256, the overlay bytes/SHA-256, the encoding rule, the changed-field count and digest, the supported-field digest, the normalized-field count, the masters and the codec and allowlist digests.
  - No plugin can be named that is not one of the bound pairs; no script, DLL or other binary is covered.
  - Readiness/acceptance flags stay false; no reviewer is authenticated.
  - **Plugin slots:** the overlay of a bound pair holds no slot of its own, because the same-name source plugin does; admission therefore requires the reviewed `resources.full_plugins` and `resources.light_plugins` of every inline-plugin overlay candidate to be 0 (`REVIEW_RESOURCES`, NEEDS_HUMAN otherwise), so the planner's sum counts each plugin once, e.g. 200 source plugins plus their 200 translations count 200, not 400.
- `install-new-modlist` has an optional `--admission <manifest.json>` for **only this** intent.
  - Without it every duplicate plugin name still refuses the install (`INSTALL_PLUGIN_COLLISION`), as do duplicates the intent does not name, a competing third provider, a source/overlay pair in the wrong install order, bytes other than the intent's and different header facts; an intent that does not bind this plan's catalogue and request, selection, folder names and generated archives, one of another kind, or one that names a pair that is not installed, fails closed.
  - A covered pair is accepted only after its staged bytes and plugin header facts are checked **and the text-only proof is run again on those staged bytes** (the same proof as admission: both files are the intent's bytes, the overlay is exactly its source with only allowlisted text fields changed, and the changed-field, supported-field, master and allowlist digests are the admitted ones; `INSTALL_INLINE_PROOF` fails before anything is published, so the admission file's byte bindings are not trusted on their own); the plugin is listed once in the profile at its source's position (the overlay is not a second entry), and the receipt gets an `INLINE_PLUGIN_OVERLAYS` gap that counts the pairs.
  - Plugin slots agree with the planner: the declared-count check leaves out exactly the bound overlay plugins of the intent's winner mod (name, winner and the intent's exact output bytes), so the pair counts once; the same check without an intent, or for any other plugin, is unchanged, and an overlay named by the intent that is not matched by a proven pair still fails the install (`INSTALL_INLINE_UNMATCHED`).
  - A receipt shape that lists a plugin name twice is accepted by `audit-new-trial` only with that count-bearing gap, two different mods and equal header facts; this is a shape check, not authority.
- `audit-new-trial --admission <manifest.json>` checks the bindings against the installed receipt inventories (both mods, both files' exact bytes, equal plugin facts, the current allowlist digest), treats only the exact reviewed pair as an intentional duplicate (`doc.plugin_order.intentional_duplicates`; any other duplicate is still `AUDIT_PLUGIN_COLLISION`, a named pair that is not duplicated is an error), labels the winning overlap `REVIEWED_GENERATED_INLINE` (raw differing counts stay visible) and **repeats the whole proof from the installed bytes** (`doc.inline_plugins`): the overlay is provably the admitted change of its source.
  - Plan plugin-count declarations (`--plan`) leave out the bound overlay plugins as at install.
  - With `--record-overrides`, an exact pair whose installed bytes were just proven is projected once, by its overlay (the VFS winner) under the plugin's own name, origin and master context (`record_overrides.projected_inline_overlays`), so its records take part in the raw chains; every other duplicate stays a `duplicate provider` gap, and the existing base-master origin and semantic-analysis gaps are unchanged.
  - This is raw field bytes only, not VFS/runtime acceptance.
  - A catalogue-only review of a v3 artifact grants no exemption.
  - A later localization run on a trial that contains such pairs works only with the same `--admission` for its source audit (without it the audit reports `AUDIT_PLUGIN_COLLISION` and the run stops), and the duplicated plugins are `PLUGIN_AMBIGUOUS` gaps of any later inline queue.
  - A later admission or semantic run over such a trial uses the same `--admission` through the [continuation](#continuation-admitting-from-a-trial-that-was-installed-from-an-admission) below; without it the source audit still stops with `AUDIT_PLUGIN_COLLISION` (and `TRIAL_UNQUALIFIED`), and a semantic collection still refuses any plugin with two providers that is not a byte-proven pair of the checked intent (`PROVIDER_UNKNOWN`).
- Not established: that a later plugin does not override a translated record, that the game renders UTF-8 text from a non-localized plugin (fonts, engine), full game/VFS/INI precedence, linguistic quality and runtime behavior.

## Continuation: admitting from a trial that was installed from an admission

**Source-only and untested.** A trial installed from an admission carries that admission's reviewed, byte-proven intent (inline-plugin pairs, generated loose or string-table members, native behavior files). A further artifact produced from that trial (for example a semantic WRLD patch over a translated plugin) is admitted with `admit-generated-artifact --admission <that admission's manifest.json>`, and the new admission is installable and auditable as a fresh separate trial that keeps the earlier proofs. The helper is `tools/admission_continuation.py` (shipped in the launcher payload and the public export, and bound by hash into any semantic artifact that uses it).

- **Source audit with the intent.**
  - The producing trial is audited exactly as `audit-new-trial --admission` does: every typed proof is repeated against its installed bytes.
  - A source trial that already contains generated candidates and is given no `--admission` is refused (`PARENT_REQUIRED`), so reviewed intent is never dropped and its artifacts are never passed on as ordinary mods.
  - The source admission's own bytes are pinned, rechecked before publication, and refused as an output/report destination together with its bundle folder.
  - The embedded members and retained packages of that bundle are input-guarded the same way for the `--report` of `prepare-generation-context`, `run-generation-context` and `package-generation-output` when they are given `--admission` (checked before any report is published, not detected afterwards).
- **Chain.**
  - A successor manifest gains `inputs.source_admission` (the source admission's binding) and a `continuation` block (`modops.admission-continuation.v1`): `components` (1-7 earlier admissions, oldest first, each `{index, member, bytes, sha256, policy, generated}` with `policy` one of `none`, `tables`, `string-table`, `inline-plugin`, `native`) and `packages` (the exact private ZIP of every generated candidate they admitted, `{candidate, name, bytes, sha256}`).
  - Every component is a complete earlier `modops.generated-artifact-admission.v1` manifest copied **byte for byte** into the successor's private bundle as `continuation/<index>-<sha256 prefix>.json`; each embeds exactly the components before it, so the chain is linear, hash-chained and cannot repeat a document or a generated candidate.
  - The package ZIPs are copied create-only beside `manifest.json` (found beside the source admission or in the original artifact folder, verified against the catalogue's recorded name and SHA-256, each at most 16 MiB, at most 64, within the admission reader's 128 MiB total; the failures are typed and are not folded into one: a package that is really absent from both places stops as `PACKAGE_MISSING` (NEEDS_HUMAN: restore the exact file; nothing is regenerated or substituted); a file of that name with other size or bytes is `PACKAGE_CHANGED`; a link or special file, an unreadable location and a read failure of a present file propagate as their own refusals; a recorded package above the 16 MiB bound that is not the typed native archive of the next bullet, or one that the reader's 1024-input or 128 MiB total limits (or the `--max-hash-mib` budget) cannot take is an explicit NEEDS_HUMAN stop (`PACKAGE_UNSUPPORTED`, `PACKAGE_INPUT_COUNT`, `PACKAGE_BUDGET`) that says the continuation over that trial is not supported, and no workaround is offered because a single admission is refused for a trial that already holds generated candidates (`PARENT_REQUIRED`); a colliding package name is `PACKAGE_COLLISION`).
  - Earlier bundles and review declarations are never edited.
  - `files` still lists exactly `catalogue.json` and `request.json`.
- **Large native package carry (source written, NOT_RUN).**
  - A native archive above the 16 MiB bound is carried only when it is the one `generated-native.zip` of a native admission component whose native source (`recheck_bindings`: original source manifest, exact execution evidence, archive binding) the same source audit fully re-validated; the carry is derived from that typed source (`native_admission.carry_descriptor`: candidate, name, size, SHA-256, member inventory, original path), never from a `native` label, the document's own archive row or a generic path.
  - It never goes through the ordinary Reader (16 MiB per file, 128 MiB total, 1024 inputs stay unchanged) and is never read into memory: the archive is looked for beside the source admission and in its original native artifact folder and proven by the streaming `native_archive.verify` (full archive SHA-256 first, then framing and every member's size, SHA-256 and CRC against the inventory) under the shared `--max-hash-mib` budget and finite deadlines.
  - The successor manifest then uses a **v2** block (`modops.admission-continuation.v2`) with the v1 fields plus `native_packages` (at most 4 rows and 2 GiB in all, each `{candidate, name, bytes, sha256, type: "native-archive", component, members_sha256}` with `bytes` above 16 MiB and at most the verifier's fixed archive bound, owned by a native component that generated that candidate) and `proof` (SHA-256 of the copy primitive in `modops.py`, the continuation helper, the typed descriptor, the streaming verifier and the shared publisher the run read, each rechecked before publication).
  - A v1 block keeps its closed shape and the 16 MiB bound exactly, so every earlier no-parent, single and small chain reads and installs as before; a v2 row with a forged candidate, name, size, digest, inventory digest or owner, or a v1 block holding one, fails at the loader and at audit (`PACKAGES`, `NATIVE_ROW`).
  - The shared publisher (`trial_localization.publish`) takes the copy as a separate internally constructed typed list beside its byte outputs: names, collisions, bounds, source identity and free space are checked before the output folder is created; the file is then created exclusively under the same owned ledger (`gx_copy_bounded`: bounded 1 MiB chunks, shared hash budget, separate 2 GiB copy budget, finite deadline, 256 MiB free-space reserve, source identity/size/SHA-256 proven again by the copy), and before the exclusive completion marker the source and the written copy are each proven again with `native_archive.verify` and the copy's file identity is checked.
  - Any failure leaves an incomplete owned output without a completion marker (kept as evidence, nothing accepted or activated, originals untouched, a new `--out-root` needed); an exhausted budget, deadline or free space stops under its own code (`PACKAGE_BUDGET`, `NATIVE_BUDGET`, `NATIVE_DEADLINE`, `NATIVE_SPACE`) and is never reported as a regeneration.
  - The hash budget a carry charges is about 11 archive-sized passes (source proof, four source rechecks, the copy, and the final source and destination proofs) on top of the audits' own reads.
  - This is a streamed exact copy of one existing package: the original native evidence and artifact folders stay required (source written, NOT_RUN: the destination and report guards of `install-new-modlist`, `materialize-trial-inputs`, the generation commands, `audit-new-trial` and the `semantic_patch` family protect, for every native admission of a source chain, own or embedded, small or large archive, exactly what its native bindings name: the artifact folder `local_archive_root` as a protected root with its `manifest.json` and archive as input files, the execution-evidence files as input files, and the execution folder that holds the generation root marker as a protected root, so `--report` or `--out-root` on any of them is refused before a writer exists; one malformed row never unprotects the valid ones, and strict consumers still reject invalid metadata. Nothing broader is protected: not the parent run folder, not a sibling report or output folder, not any historical folder a source admission does not name. Like every protected root these folders must lie in the same local-drive or UNC namespace as the named paths, otherwise the guard refuses before anything is written), and it is not evidence migration, a new generator, a rights grant, a native format or game/VFS/runtime verdict, a multi-native replacement (two native packages share the name `generated-native.zip` and collide) or a priority redesign.
  - Producers whose helper bytes are bound into artifacts (`trial_localization.py` for localization artifacts, `admission_continuation.py` for semantic artifacts) must be regenerated before admission after this change, as for any change to those files.
- **Typed composition, no waiver.**
  - `audit-new-trial --admission <successor manifest.json>` and `install-new-modlist --admission` read the embedded documents from the successor's bundle and validate **every** component with its original kind-specific validator against the installed receipt (selection a subset of this trial's, generated archive identities, source archives and versions, native byte bindings read again from disk, string-table and inline-plugin bindings against the receipt inventories, exact provider sets and winners).
  - Nothing in a component is accepted as a verdict.
  - The merged intent refuses duplicate or unknown kinds, a member, inline plugin name or generated candidate claimed twice, a generated winner masked by another generated mod, and a component that is not an earlier part of the selection.
  - The audit labels each recognized member by its own kind, repeats the inline-plugin proofs from the installed bytes for every carried pair, and requires every carried declaration to be observed.
  - A new third provider of a carried member, a changed winner or changed bytes stop as `POLICY_DRIFT`; the new package's own member names are checked at admission too (`SAME_TARGET`: layered overlays and re-translation of a reviewed output are not supported).
- **Native outputs are never waived.** A carried native output stays valid only while the mods added after it cannot change its generator inputs. At admission the new package's member names, and in the audit every file of every mod outside the native component's selection, are checked against the generator's roots (Nemesis/Pandora layout, the copy extensions under `meshes`, and any BSA/BA2); a hit stops (`NATIVE_INPUTS`, NEEDS_HUMAN; `AUDIT_NATIVE_INPUTS_INVALIDATED`, audit FAIL) with the instruction to generate the native output again from the new trial and review it again. A parent document never replaces that regeneration.
- **New review, new approval only.** The review of the successor admission covers the new candidates only (`selected_ids` is still the producing selection plus the new candidates, and `candidates` only the new ones); it neither re-approves nor changes any carried content. The combined catalogue keeps every earlier reviewed candidate (renamed into the new namespace) with its facts, including `resources` of 0 for the overlay of a proven inline pair, so the zero additional plugin slots apply only to those exact pairs; the new package's declared dependencies must retain the exact overlay **and** its source for any effective pair it uses.
- **Semantic collection over an inline pair.**
  - `patch-trial-overrides --admission` sees a plugin name held by exactly one byte-proven pair of the checked intent once, as its overlay, under the same name, FormIDs and masters (the same installed-byte proof the record projection uses).
  - Donor/winner digests must be those effective bytes (the shadowed source's digest is refused as changed); the modification right must be `allowed` with evidence for **both** the original source candidate and the actual overlay holder (checked once when they are the same candidate; neither is inferred from the other and no owner decision is assumed for the generated overlay), at semantic collection and again at artifact admission; the manifest records `effective_inline_pairs` (plugin, source and overlay mod/bytes/SHA-256), the SHA-256 of the helper and of the source admission, and admission re-derives and requires equality.
  - Unproven pairs, third or competing providers, localized or light winners and every other semantic limit are unchanged.
- **What this does not establish.**
  - The embedded documents are exact copies of owner/controller declarations, not authenticated signatures; the original review evidence is carried by hash, not re-reviewed; native evidence and original artifact folders must still exist (they are re-read, never copied); retranslating or layering over a carried member and third-provider chains are not supported, and a package above the 16 MiB per-package bound that is not that typed native archive, or beyond the reader's input and total limits, or a native carry beyond its own bounds, stops continuation explicitly; runtime, game/VFS precedence and language quality remain unestablished.
  - Nothing here installs, activates or accepts anything: the guarded installer and every later gate remain separate, and the pipeline is not autorun.

## Byte, source and publication checks

- Re-audit the producing receipt, current installed bytes, complete priority, plugin order and declarations; retain diagnostics separately. Other audit findings are not converted into approval.
- Require the recognized completed producer manifest, matching current producer/toolkit/guard hashes where applicable, exact source provider inventories and false activation/runtime/acceptance flags.
- Verify every declared loose output, catalogue and archive by size/digest. Verify ZIP members against the exact loose bytes; only bounded, contiguous, comment-free, unencrypted ZIP_STORED files from these producers are admitted. No links, directory entries, hidden members, prefixes, unsupported metadata, duplicates or traversal. Bound the central directory/count before parsing it.
- For localization, recompute actual winning providers, reject file/folder clashes, check upstream rights and use the artifact's **exact frozen translation-rules snapshot** to revalidate targets. Unqueued values, keys/order and the exact copied-table merge must remain unchanged. The rules snapshot is private provenance, never an installed ZIP member.
- Keep all inspected source/evidence file identities and bytes stable, repeat source audits/rechecks before completion, and record their bindings. This is repeated observation, not an atomic/exclusive VFS snapshot.
- Bound JSON/files to 16 MiB, package members to 256, evidence files to 64, all admission input files to 1024 and cached input bytes to 128 MiB, in addition to source audit budgets.
- Reuse the isolated artifact path/ownership guards: MO2/game/save/formal-baseline roots and source inputs/artifact roots are protected from output/report writes. Completion is manifest-last; failures leave partial private directories as evidence, without adopting or deleting them.

## Launcher and actual installation path

The new-modlist page's **Admit reviewed artifact into a separate trial** card takes the producing receipt, artifact directory and review file, together with the exact original catalogue/request and a new trial label. It freezes those inputs and runs:

`hardware → admission → ordinary plan → acquire → separate-trial install → audit → selected optional stages`

A trial that was itself installed from an admission also needs that admission's `manifest.json` in the card's **Source admission** field (a separate input, frozen with the others and passed to the admission stage as `--admission`; the **Select this run's trial and artifact** button of the resume card fills the receipt, catalogue, request, source admission and, when exactly one generated artifact folder was retained, that folder, but never the review).
- The accepted successor's bundle (embedded admissions and retained packages) is bound, hashed and rechecked at every stage, and its folder is added to the same `--local` list.
- A retained native package above 16 MiB (a v2 block's `native_packages`: at most 4 files, 2 GiB in all, each a plain non-reparse file of exactly the recorded length) is hashed by the launcher as a stream with an exact length check before and after, never read as JSON or a byte array, and its report binding is the backend's proven digest (source written, NOT_RUN).

The generated artifact directory is appended alongside the optional download directory in **one** `--local` argument list. Existing acquisition verifies exact archive bytes and performs only its already-authorized retrieval routes for other inputs. Missing originals remain a download/entitlement stop.

The coordinator validates the admission manifest, source bindings, exact selected ids, derived file hashes and false authority flags. Resume rechecks all retained source/evidence/package file bindings. Changed inputs require a new run; no stale declaration or partial admission advances the chain.

The existing guarded installer, not this command or the UI, performs the separate installation.
- Original profiles/mods/saves are not reused or overwritten.
- The coordinator passes its bound admission manifest to audit and selected materialization/localization/semantic stages, and, only when the admission or a carried earlier admission carries the inline-plugin intent, to `install-new-modlist` as well (`admission_inline_intent` in the run state; `admission_continuation` marks a continuation).
- Optional intent recognizes only the exact reviewed members of its own table/native type; **a combined catalogue declaration alone is not an audit conflict-policy waiver**.
- Unrelated loose and all unresolved record/container conflicts still stop progression.
- Runtime, complete language coverage, generator execution, promotion and final acceptance remain separate unfinished/qualification boundaries.
