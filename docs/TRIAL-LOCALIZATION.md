# Receipt-bound trial localization

**Source-only, unverified working copy. No tests, builds, model calls or live trial operations have been performed for this addition.**

This path creates a private translation queue and an isolated Traditional Chinese overlay (loose Interface text, plus either plugin string tables or the allowlisted inline text of non-localized plugins as same-name private overlays, each only when explicitly selected and never both in one run; see below). It does not run legacy queue import, edit a mod or profile, enable output, change formal saves, prove linguistic correctness or establish runtime acceptance.

## Pipeline and launcher

Selecting an explicit localization rules JSON on the fresh-list page enables these optional steps after audit PASS and optional input materialization:

1. `export-trial-localization` captures receipt-known winning loose translation tables (and explicitly selected packed translation files in any localization mode, below).
2. `zhtw-translate` uses the existing configured provider and deterministic translation validator, with frozen queue/rules SHA256 arguments.
3. `build-trial-localization --package` re-audits the source trial, validates the complete result, and writes a private overlay, per-source ZIPs and an unreviewed candidate catalogue.

Rules are frozen before any stage starts. A run with no rules selected retains the existing pipeline. Empty permitted queues skip the model step, but unresolved rights and broader coverage gaps remain in the manifest. A completed overlay intentionally returns NEEDS_HUMAN and starts no later mutation; it is not installed or accepted. Optional semantic steps remain pending when this stop is reached.

The same page provides standalone export/build actions using the selected trial receipt, original catalogue and localization rules. Its queue-directory and translated-JSONL selectors support the isolated build path. Resume verifies saved artifact and source hashes; it never silently changes rules or targets.

## Command inputs

Both new commands require `--target-mo2`, `--receipt`, `--candidates`, `--translation-rules` and `--out-root`. `--plan` optionally cross-checks the original plan. The original receipt-bound catalogue must be used, including run-namespaced catalogues for lifecycle trials.

Without `--execute`, the commands inspect/compute only and report SKIPPED. With it, the output directory must be fresh and its parent must already exist. `build-trial-localization` additionally requires `--queue-root` and `--translated`. Neither command contacts a translation provider itself. The builder's optional `--package` flag adds private acquisition archives and a candidate catalogue; the launcher requests it for pipeline and standalone builds.

For the middle translation step, the launcher passes `--translation-rules`, `--input-sha256` and `--rules-sha256`. The translator reads bounded immutable queue/rules bytes, verifies their digests and validates row identities before provider setup or requests. Frozen queues reject duplicate ids and non-object rows. Legacy translation invocations without these optional bindings retain their existing input path.

Provider rules are unchanged: configured local/loopback inference, or the existing officially supported subscription CLI routes with their saved owner statements and restrictions. No remote-endpoint opt-in, sign-in, credit/overage consent, API-key fallback or tool access is added. Translation still defers while SkyrimSE is running. Quota, account, provider and validator failures are not converted to success.

## Scope and source checks

- The source audit must establish receipt/input/content integrity, actual profile/plugin order and checked candidate declarations. Its full diagnostic report is retained separately; other audit findings are not silently promoted into runtime approval.
- Actual profile order must equal the receipt. Only its highest-priority known loose `Interface/Translations/*_english.txt` provider is used. File/folder clashes at a table or its parent refuse projection. This is not full MO2 VFS closure.
- Modification and translation rights, with evidence, must both be allowed in the bound catalogue before strings enter the queue. Missing rights produce explicit per-file gaps; those strings are not sent to a model.
- Supported tables are strict UTF-16 LE with BOM or UTF-8, key/TAB/value rows, blank lines and comment lines. Ambiguous/duplicate keys, malformed encodings and unsupported rows refuse the operation.
- Limits: 256 winning tables, 1 MiB per source table, 16 MiB total source/serialized queue, 10,000 queued strings, 8,192 characters per queued value and 512 per key. Queued keys/values are control-free. No truncation silently passes.
- Existing glossary, protected tokens/placeholders, Traditional Chinese and forbidden-term rules decide which strings need translation and validate returned targets. Untranslatable strings are not sent.

## Artifact binding

Queue `manifest.json` binds the install receipt, translation rules, producer/toolkit source hashes, source-table digests and queue bytes. `queue.jsonl` uses the existing translator row identity plus frozen file/source metadata. Queue presence is not an approval.

The builder regenerates the current queue projection and requires it to equal the saved queue manifest/bytes. Every queued id must occur once in the translated output, with unchanged routing/source metadata and a validator-passing target. Missing, extra, duplicate, stale or altered rows refuse the build. It modifies only the queued keys in copied table bytes and checks all other parsed keys/values remain unchanged.

Files are created exclusively under the private output root, read back, and checked again before publication. Rules, translated inputs, queue inputs, trial observations and source table bytes are rechecked. Only an exclusively published final `manifest.json` marks completion; failed partial directories remain evidence and are not automatically adopted or cleaned. Reports and outputs are excluded from MO2/game/save/formal-baseline roots and from the source queue and input files.

`activated`, `runtime_ready` and `accepted` remain false. The overlay manifest records queue/translation/source/output digests. The builder also retains exact original `translation-rules.json` bytes and their manifest binding, outside the installable ZIPs, so admission can reproduce deterministic validation without substituting current settings. The launcher binds the reported rules snapshot as well as overlay/package files and rechecks them on resume.

## Private package/composition bridge

For a nonempty overlay, `--package` creates one ZIP per exact source provider, never a mixed-author bundle attributed to an arbitrary upstream page. ZIPs contain only that provider's changed loose translation tables; members are sorted, stored uncompressed and have fixed timestamps/attributes. Each complete ZIP is bounded to 16 MiB, including its directory. An oversized group refuses packaging rather than producing a partial catalogue. Empty/no-work output creates no candidate or empty archive.

`unreviewed-candidates.json` seeds a required dependency on each archive's original candidate id/version. The package manifest additionally binds that provider's original archive SHA256, member paths, generated archive digest/size and catalogue digest/size. Original pages are provenance, not a claim that an upstream author published these generated translations. Rules, source/translated bytes, toolkit/producer/guard hashes and Python version remain bound by the artifact inputs.

The generated catalogue retains **unreviewed** qualification, unverified hash trust and unknown rights, resource/ranking/runtime/linguistic claims. Knowing the ZIP bytes does not approve their contents or redistribution. The source-version dependency is useful planning data, not by itself a byte-level compatibility admission: review/composition must also respect the recorded original archive digest, including same-version source rebuilds.

All package files pass the same exclusive-write, readback, pre-publication and source-recheck path as the overlays. The launcher retains the ZIP/catalogue hashes, requires one catalogue candidate per private archive with matching names/digests/manual retrieval, and rechecks them on resume. It never selects this catalogue for installation automatically.

The [explicit generated-artifact admission](GENERATED-ARTIFACT-ADMISSION.md) path binds a supplied review to exact source/archive/evidence bytes, rechecks winning providers, upstream rights and the frozen-rule source-key merge, and derives a reviewed combined catalogue/request with fresh folder labels. Its launcher entry connects to the existing guarded planner/acquisition/separate-trial installer. [Generic composition](CANDIDATE-COMPOSITION.md) still remains unreviewed. Neither path appends into the producing trial or rewrites its receipt; the new trial's conflict audit and runtime gates still apply.

## Optional plugin string tables (binary localization)

**Source-only and untested: no code in this section has been imported, compiled, built or run, and no archive or table of a real modlist has been read with it.**

The default path above is unchanged.
- Passing `--binary-strings` **and** an explicit `--string-source-encoding utf-8|windows-1252` to both `export-trial-localization` and `build-trial-localization` (the launcher's *Also process plugin string tables* box and encoding list, frozen with the rules before any stage starts and persisted in `run.json`; older run states have neither key and stay loose-only) additionally queues receipt-known plugin string tables.
- There is no default and no locale detection; the choice names a closed source **rule**, applied to each string on its own: `utf-8` decodes every string as strict UTF-8; `windows-1252` decodes a string as strict UTF-8 first (the game's primary encoding) and as strict Windows-1252 only when that string is not valid UTF-8.
- A string neither rule can decode is never dropped or guessed: the whole table becomes a gap (`STRING_TABLE_UNSUPPORTED`, `TEXT_UNDECODABLE`) and is not used.
- A table that is rebuilt is **entirely UTF-8**: translated ids carry their translation and every other id keeps its decoded value written as canonical UTF-8 (valid UTF-8 bytes stay byte-identical, legacy Windows-1252 strings are transcoded), so no table mixes legacy and UTF-8 bytes.
- Only a table with at least one validated translation is rebuilt; no normalization-only output is ever produced, so no translator is called to normalize.

The options change the manifest schemas to `modops.trial-localization-queue.v2` / `modops.trial-localization-artifact.v2`, so no consumer of the v1 loose-text schemas can accept a binary-bearing artifact by accident. `binary_sources`, `binary_containers`, `binary_gaps` and (artifact) `binary_files` appear only in v2; v3 has its own closed `options` set below.

### Codec (`tools/localization_binary.py`, standard library only)

- **STRINGS / DLSTRINGS / ILSTRINGS** ([UESP String Table File Format](https://en.uesp.net/wiki/Skyrim_Mod:String_Table_File_Format)): header count and data size must describe exactly the file's bytes; ids must be unique; offsets may alias and need not be sorted; every referenced string must be NUL-terminated (DL/IL: a `uint32` length that includes the NUL, exactly one trailing NUL, no inner NUL); the sorted distinct offsets must tile the data area exactly, which is checked before any string is searched, sliced or allocated, so unreferenced, overlapping, nested or trailing bytes refuse the table with linear work (aliased identical offsets and an unordered directory stay valid).
  - Rebuild changes the requested ids and re-encodes the others as canonical UTF-8 (see above), preserves id order, keeps aliases among untouched ids as aliases and never lets a translated id share storage; the rebuilt bytes are reparsed and every id's decoded value, the id order, the alias relationships and the all-UTF-8 property are proved.
  - The set of untouched strings that the rebuild rewrites (`normalized` count and `normalized_sha256` per table) is bound in the queue manifest, rechecked at build time and recomputed at admission, which reconstructs the exact same bytes.
- **Row text form**: line breaks and tabs are carried as the reversible escapes `\n`, `\r`, `\t`, which the existing placeholder validator already protects; a string containing a backslash or another control character, or longer than 8,192 characters, is not queued and is reported under `unsupported`. Translated rows must keep the escape sequence exactly.
- **BSA v104 (zlib) and v105 (LZ4 frame)** ([UESP Archive File Format](https://en.uesp.net/wiki/Skyrim_Mod:Archive_File_Format); TES5Edit `wbBSArchive.pas` for the compression toggle `0x40000000`, per-archive flag `0x4`, embedded names and the stored size that includes the embedded name and the uncompressed-size field): the whole header, folder records, file records and name blocks are bounds- and consistency-checked before any member is read; names must be ASCII, safe path components and unique; there are no root-level members; file data must lie after the metadata, inside the archive and without overlap or aliasing; unknown flag bits, Xbox/XMem archives, archives without directory/file names and other versions are refused.
  - Lookup identity is verified, not trusted from the name tables: each stored folder offset must equal that folder's name-block start plus the file-name-block length (`wbBSArchive.pas`), every folder and file hash must equal the TES5 hash recomputed from the stored name (`wbHash.pas` `_TES4`, unsigned bytes, extension bits for `.kf/.nif/.dds/.wav`; written from the wire-format facts, ASCII names only, so unknown name encodings stay refused), and folder hashes, and the file hashes within each folder, must be strictly ascending unsigned 64-bit values, so colliding hashes are refused as ambiguous.
  - LZ4 follows the [frame](https://github.com/lz4/lz4/blob/dev/doc/lz4_Frame_format.md) and [block](https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md) specifications: header, block and content checksums use a bounded XXH32 ([spec](https://github.com/Cyan4973/xxHash/blob/release/doc/xxhash_spec.md)); dictionaries, legacy and skippable frames, concatenated frames, trailing bytes, size mismatches and block end-condition violations are refused; linked blocks use the frame's own history.
- **Bounds**: 16 MiB per table and per extracted member, 64 MiB and 256 members extracted in total, 200,000 strings per table, 1 MiB per string, 96 MiB BSA metadata (at most 200,000 folders, 1,000,000 files), 512 applicable archives examined (each streamed completely through SHA-256), 10,000 queued rows overall. Every bound is checked before allocation and every read is charged to the audit byte budget. An over-limit input is an explicit gap or a refusal, never a truncation.

### Source selection and provenance

Only a table whose file name is `<stem>_english.<strings|dlstrings|ilstrings>` and whose stem equals exactly one **active, receipt-known, localized** plugin (TES4 flag `0x80`, read from the plugin header; the plugin's audited inventory digest is recorded) can be a source. Everything else is listed with a reason in `binary_gaps`, not silently skipped:

- A loose table is a source when no packed copy exists: the highest-priority receipt-known copy by the actual profile order (the same rule as loose Interface text), with all lower copies recorded as providers.
- **Archives.**
  - Every top-level `*.bsa` provider across the whole receipt priority is listed in `binary_containers`.
  - Of one archive name only the highest-priority provider is the file the game reads; it alone is examined and every lower provider is reported (`OVERRIDDEN`, `CONTAINER_OVERRIDDEN`), never used.
  - Only the exact names `<plugin>.bsa` and `<plugin> - Textures.bsa` are associated with an active plugin, and that plugin may come from **any** mod; this is the supported conservative subset, not a claim that no other rule exists in the engine.
  - Another `<plugin> - <suffix>.bsa`, or `<base master> - <suffix>.bsa` for an implicit base master below (for example `Skyrim - Interface.bsa`), is an explicit unproven gap (`NAME_UNPROVEN`, `CONTAINER_NAME_UNPROVEN`), neither examined nor assumed to be owned; no INI archive priority and no actual game `Data` archive has been inspected to settle whether the game loads it; an archive that matches neither an active plugin nor a base master below is `NOT_APPLICABLE`.
  - Both names are compared after the toolkit's case-insensitive name normalisation, so `Foo - Textures.bsa` and `foo - textures.bsa` are the same exact name.
  - The same two exact names for an implicit base master (`Skyrim`, `Update`, `Dawnguard`, `HearthFires`, `Dragonborn`) are applicable for **scanning only** when a receipt mod ships such a top-level archive: it goes through the same bounded, inventory-hash-verified scan, but no base master is added to the receipt plugins, no game `Data` archive is inventoried or read, and every table found in it counts as a foreign packed copy (never a selectable table of its own).
  - Every examined archive is bound to its audited inventory SHA-256 (see below), including its tables for other plugins: such a copy counts as a packed copy of that other plugin's table.
- A packed table must be the only packed copy with no loose copy anywhere, and that copy must sit in an archive owned by the table's own plugin and installed in the same mod as that plugin.
  - Loose-and-packed copies, several packed copies, a copy only in another plugin's archive, an archive and plugin from different mods (observed for ambiguity, not selected) and archives that cannot be examined are gaps (`STRING_TABLE_SOURCE_AMBIGUOUS`, `STRING_TABLE_PACKED_AMBIGUOUS`, `STRING_TABLE_PACKED_FOREIGN_ARCHIVE`, `STRING_TABLE_PACKED_CROSS_MOD`, `CONTAINER_UNSUPPORTED`, `STRING_TABLE_UNSUPPORTED`).
  - An applicable archive that cannot be examined (unsupported variant, unreadable) could hold another copy, so while one exists **no** table is selected (`STRING_TABLES_ARCHIVES_UNEXAMINED`, one aggregate gap with the count and the first affected paths).
  - No loose/archive or archive/archive precedence is invented from the archive index.
  - Base-game and Creation Club archives actually in the game's `Data` folder, INI-listed and other providers outside the receipt are not covered (a receipt mod's own base-master-named archive is the only exception, scanned as above); a table whose plugin is not an active receipt-known one is `STRING_TABLE_PLUGIN_UNKNOWN`.
- Provider modification **and** translation rights with evidence are required, exactly as for loose text; otherwise `TRANSLATION_RIGHTS_UNRESOLVED` and no rows.
- Per table the manifest binds: the provider candidate, the plugin (name, mod, audited digest), the raw SHA-256 of the table bytes, the source rule, string/queued/normalized counts, why strings were not queued (`blank`, `untranslatable`, `already_target`, `no_letters`) or are unsupported (`text_backslash`, `text_control`, `too_long`; they are never translated and keep their decoded value), and for packed tables the container (path, size, SHA-256, BSA version/flags) and member (path, stored and extracted size, codec, extracted SHA-256). Every applicable archive is read completely once to build its index: its SHA-256 must equal the audited inventory digest and its metadata must be byte-identical across both readings before the index counts, so a verified absence of tables is as bound as a verified table; an archive that supplies a selected table is read and verified again for the extraction.
- The codec's own SHA-256 is part of the manifest inputs and is rechecked (with the receipt, rules, rows, containers and gaps) before publication and at admission.

### Packed string-table precedence (`--packed-precedence`)

**Source-only and untested: not imported, compiled, built or run, and no archive of a real modlist has been read with it.**

`--packed-precedence` is valid **only together with `--binary-strings`** (with `--inline-plugin-text` the run is refused) and adds the one frozen option `packed_precedence` = `skyrim-se-archive-precedence.v1` to the v2 `options`, so build and admission re-derive with it.
- The launcher's default-off **Resolve string-table source ties with the archive precedence model (runtime-unqualified)** box is available only with string tables; clearing string tables clears it.
- Pipeline export/build use the frozen `localization_packed_precedence` choice (run schema v4, or v5 with the game-Data provider, unless either v6 packed option selects the umbrella schema); standalone export/build use the current box.
- [Saved-state and refusal rules](NEW-MODLIST-LAUNCHER.md#optional-packed-string-table-precedence-runtime-unqualified) prevent silently dropping or changing the mode.
- Without the flag, options and source-selection behavior stay unchanged.

With this option (or `--packed-interface` below), manifest inputs also bind the bundled `container_layer.py` bytes as `container_layer_sha256`, beside `codec_sha256`. The whole-input export/build recheck includes it; admission compares it to the bundled module once, just like the codec digest, and refuses that key when the option is absent. With the option present but the digest key missing, admission refuses with `ARTIFACT_ADMISSION_PRODUCER`: "archive precedence module digest missing; regenerate the artifact"; a present but mismatching digest retains the bytes-changed refusal. Flag-absent collection does not resolve the container-layer module.

It changes exactly one thing: the two gaps `STRING_TABLE_SOURCE_AMBIGUOUS` (a table exists loose **and** packed) and `STRING_TABLE_PACKED_AMBIGUOUS` (several examined archives hold it) may be resolved by the runtime-unqualified `skyrim-se-archive-precedence.v1` model of `tools/container_layer.py`, run once per collection over this audit's own verified bytes — the actual profile order, the receipt inventories, the `[Archive]` archive lists of the profile-snapshot INI bytes and the digest-bound archive indexes.

- **The two tie-breaks.**
  - Loose-plus-packed: the loose copy is used only when the model's outcome for that key is `LOOSE_OVER_PACKED` and its winner is exactly the loose provider this path already prefers, and it is then selected exactly as a lone loose copy is.
  - Several packed: the winner is used only when the outcome is `PACKED_OVERRIDE` and it matches exactly one of the examined copies (same mod and archive path); that copy is moved to the front and still has to pass the unchanged own-archive and same-mod checks.
  - A refused model winner keeps the `STRING_TABLE_PACKED_FOREIGN_ARCHIVE` / `_CROSS_MOD` gap code, with `model_outcome: "PACKED_OVERRIDE_WINNER_REFUSED"` and detail "the model's winning archive is not this plugin's own archive in its own mod; it is not used"; only that case gains these diagnostics.
  - A packed table never wins over a loose one, and the model never selects a source the existing rules refuse: rights, ownership, cross-mod, unexamined archives, base-master scan-only, size, decoding and file/folder rules run as today.
- **Verification and allowance.** Known source changes (`late` or a returned `INVALIDATED` report) refuse first as `SOURCE_CHANGED`, even if the model also exhausted the audit budget; a change recorded before an exception also refuses first. Otherwise budget exhaustion is `LIMIT`, followed by the archive recheck: every registered archive, including one refused structurally before reading it, is re-hashed against its audited inventory digest in sorted order before any result may be used. Its mismatch or unreadability is `SOURCE_CHANGED`; its budget exhaustion remains `LIMIT`, never a gap. The model retains its fixed per-call byte allowance, comparison bound and 10,000-key entry bound.
- **Unknown members.** If any indexed archive is an unsupported container or sits in a loose name clash, or the model's key list exceeds its entry bound, **no** key is resolved by the model in that call and every original gap stays.
- **Markers.** Every model-selected source carries `precedence: {model, outcome, qualified: false}` in its `binary_sources` entry plus one `STRING_TABLE_PRECEDENCE_MODELLED` gap row, so reviewers and admission see that the choice came from a model, not from a proven runtime or VFS precedence. A key the model did not resolve keeps its original gap with an added `model_outcome` (its outcome, or `NOT_LISTED`). When the model itself could not be run — its own bound, an unreadable INI, unknown members, an over-long key list — the run says so once with `PACKED_PRECEDENCE_NOT_ANALYSED` and behaves exactly as without the option. Nothing here is runtime-qualified, installed or accepted.

### Output

Built tables are loose `Strings/<plugin>_english.<kind>` files inside a create-only private package, one ZIP per source provider and content type (`interface-text` / `string-tables`), with a candidate that depends on the source provider and the owning plugin's provider. Original plugins and archives are never touched; no BSA is repacked. The artifact keeps `activated`, `runtime_ready` and `accepted` false; installation requires the [explicit review admission](GENERATED-ARTIFACT-ADMISSION.md) and a separate trial.

## Optional packed translation files (`--packed-interface`)

**Source-only, unbuilt, untested and runtime-unqualified. Nothing in this addition has been imported, compiled, executed or tried against a live modlist. CLI, admission and launcher wiring are source only.**

Pass `--packed-interface` to **both** export and build in any of the three localization modes.
- With `--binary-strings` or `--inline-plugin-text`, the explicit `--string-source-encoding` remains required and the flag adds exactly `packed_interface: "skyrim-se-archive-precedence.v1"` to the closed v2 or v3 options, independently of v2's `packed_precedence`.
- Inline runs still refuse `--packed-precedence` and stay v3; string-table runs stay v2.
- With neither plugin mode, the schemas are `modops.trial-localization-queue.v4` / `modops.trial-localization-artifact.v4`, with options **exactly** `{"packed_interface": "skyrim-se-archive-precedence.v1"}`.
- This loose-packed mode never collects or rebuilds plugin text/tables and has no binary/inline source, gap, container or output fields.
- `--string-source-encoding` is refused in that mode: Interface files retain their strict UTF-16LE-with-BOM/UTF-8-SIG decoding through `decode_table`, not a plugin source-encoding rule.
- Without `--packed-interface`, the existing v1/v2/v3 paths retain their behavior (producer-source hash pins necessarily change with source edits); v1 still has no options.

The launcher now offers the default-off **Also translate MCM/UI translation files packed in archives (archive precedence model, runtime-unqualified)** / **同時翻譯封存檔內的 MCM/UI 翻譯檔（封存優先模型，未經實機驗證）** box below packed precedence.
- It is always enabled in all three modes; mode switches, clearing both plugin modes and page rebuilds do not clear it.
- A rules file is required when configuring a selected packed-interface run; clearing the rules does not silently discard the checkbox choice.
- All three new-trial starts freeze `localization_packed_interface: true` (off removes it) in the v6 run-state umbrella, independently of materializer packed inputs and packed string-table precedence.
- Pipeline export/build pass the frozen `--packed-interface`, after `--packed-precedence` when both; standalone buttons use the current box.
- Queue and artifact options must exactly match the two base options for a plugin mode, any frozen inline selection, and each permitted frozen packed option; loose-only plus packed interface instead requires the v4 schema and its single option.
- Resume uses saved keys, not the current UI.
- The launcher has no strict `source_files` parser to widen; the backend still re-derives the source entries and gaps.
- [Saved-state rules and retained messages](NEW-MODLIST-LAUNCHER.md#optional-packed-interface-translation-runtime-unqualified).

The same archive model described above uses the receipt-known actual mod/plugin priority, snapshot INI lists and audited archive digests.
- Its translation run covers only indexed translation-file keys accepted by `is_translation_file`, not scripts, arbitrary Interface assets, base-game/Creation Club or external providers.
- When `--font-selection` is also present, a separate font-only model inspects the selected config and its libraries as described below; it never widens the translation filter or uses the translation cache.
- No translation-member-to-plugin ownership is invented.
- Its loading assumptions and loose-over-packed rule are modelled, not observed engine/MO2 behavior.
- Canonical keys retain NTFS identity (`container_key(..., ni_key)` / `name_key`); path predicates casefold canonical keys, while archive/plugin association and base-master detection compare stems with that same A0 NTFS equivalence on both sides (not Unicode casefold).
- ASCII case-insensitivity and the rank tie-break are unchanged.

- `PACKED_SINGLE` / `PACKED_OVERRIDE`: use the model's indexed winning archive only, provided there is no loose winner and it is not a base-master-named archive. Translation/modification rights with evidence must be allowed for that archive's receipt mod, exactly as for loose text; otherwise `TRANSLATION_RIGHTS_UNRESOLVED`, no rows. Every selected packed source carries `precedence: {model, outcome, qualified: false}` and an `INTERFACE_TRANSLATION_PRECEDENCE_MODELLED` gap.
- `LOOSE_OVER_PACKED`: the model's kind/mod/path must match the existing loose winner (canonical-key lookup, slash-normalized case-insensitive identity); use that loose file unchanged and record the archive providers in `shadowed_packed`.
- Any unresolved outcome, mismatch, packed winner despite a loose winner or base-master archive winner: `INTERFACE_TRANSLATION_PACKED_UNRESOLVED` with key, outcome and providers. No copy is translated. An existing loose source remains in `source_files` as `PACKED_PRECEDENCE_UNRESOLVED`, zero rows and no rights gap; a file/folder clash still refuses the projection.
- An unusable model emits one `INTERFACE_TRANSLATION_PACKED_NOT_ANALYSED` with its reason; packed keys are not discovered and ordinary loose processing continues. Codec member/decompression failures are `INTERFACE_TRANSLATION_PACKED_UNREADABLE`; the codec's `ARCHIVE_BUDGET` during interface extraction instead refuses as `TRIAL_LOCALIZATION_LIMIT`, never an unreadable-member gap. Changed/missing archive members are `SOURCE_CHANGED`. A model winner absent from the verified receipt mods is an invariant failure (`SOURCE_CHANGED`), not a rights gap. An extracted text table's decoding/shape failure refuses exactly as for a loose file.

**One shared translation model.**
- The first derivation caches one option-keyed model and interface extraction on its audit context.
- Optional font inspection uses a separate, uncached model; it cannot change this translation model's keys, rows or gaps.
- With both options the key filter is the union of string tables and translation files; the consumers use their own key class.
- The model's allowance, comparisons, `listed_all` bound and cumulative hash budget are shared.
- A combined run can become unusable or hit `LIMIT` when a precedence-only run would not; an unusable shared model emits both `PACKED_PRECEDENCE_NOT_ANALYSED` and `INTERFACE_TRANSLATION_PACKED_NOT_ANALYSED`.
- With only `packed_interface`, string-table selection is unchanged, but the interface model still draws from the same hash budget and can cause `LIMIT`.

**Sources and output.**
- Selected packed files are ordinary `source_files` entries, with `bytes`/`sha256` referring to extracted bytes, plus `packed: {container: {mod, path, bytes, sha256, version, flags}, member: {path, stored_bytes, compressed, codec, bytes, sha256}}` and `precedence`.
- There is no separate packed-interface manifest list; the new interface gaps join `gaps`.
- Members are grouped by archive, opened through the ancestry-checked audit opener and extracted against its audited size/SHA256.
- Codec lookup uses the model's original member spelling; the returned member must have the same canonical key.
- Stored-byte extraction is budgeted, and the common loose-plus-packed limits remain 256 winners, 1 MiB per extracted file and 16 MiB total, with the same overall 10,000-row cap.
- `collect` caps the combined winners at `MAX_FILES = 256`; build emits at most one `files` entry per such winner, so packed Interface output cannot exceed the launcher's unchanged 256-file cap.
- The dedicated admission `interface_bindings` list is likewise capped at 256, independently of the 256 plugin-bound string-table bindings.

Build regenerates the exact queue projection, merges only accepted keys into the extracted original, reparses and verifies it, and writes a **loose** file at the member's original slash-normalized spelling (`Interface/Translations/<name>_english.txt`), not a repacked BSA.
- It joins the `interface-text` package of the archive mod's candidate and the font corpus in ordinary source-file order.
- V4 archives are explicitly typed `content: "interface-text"`, like v2/v3, even though no binary or inline overlay arguments are passed to packaging; v1 archives remain untyped.
- The v4 catalogue inventory hashed for `tables_sha` and the catalogue id is exactly `{"files": manifest["files"]}` (no `binary_files` key); the v1 form remains `manifest["files"]`.
- A loose overlay above the archive is intentional but still model-dependent/runtime-unqualified.
- Other packed resources remain excluded from translation; the separate optional font observation below writes no font output.
- Font corpus gaps and build reporting name packed Interface contributions in every flagged mode, and v4 coverage gaps exclude other packed resources rather than claiming packed translation files were not inspected.

**Admission and rechecks.**
- Inputs bind both `codec_sha256` and `container_layer_sha256`.
- Admission validates the closed options before using the interface view, re-derives packed winners, withheld states, shadowed providers and interface gaps, checks container inventory and extracted member bytes, rights, exact output merge, clashes and complete output/package coverage.
- Packed-origin outputs require the archive mod, never a fictitious plugin, and do not enter loose provider lookups or `loose_decisions`.
- They use a dedicated top-level `interface_bindings` list with `{path, winner, origin: "packed", container, member, output}` and **no plugin key**, capped at 256.
- `string_table_bindings` again requires a real plugin object on every item and has its pre-L1 cap of 256; plugin-null items are refused.
- `check_interface_bindings` rechecks the closed shape, translation path, exact `member.path == path`, distinct paths, packed origin, generated winner, non-generated source container and installed container/output inventory equality under every loose policy, including `{}`.
- Native bindings cannot coexist with interface bindings.
- STRING_POLICY and INLINE_POLICY carry an equal copy as the optional closed `interface_bindings` key whenever the top-level list is emitted; missing or differing copies refuse.
- V4 uses the ordinary tables policy, whose key set is closed: its interface bindings stay **top-level only**, not in that policy, and its loose decisions remain exactly `{path, winner, providers}` without `kind`.
- Interface bindings never enter the expected loose-overlap member map: they prove packed provenance/output inventories, not loose-conflict permission.

Reviewer `loose_paths` excludes packed-origin outputs.
- In v2, if the only differing outputs are packed-origin, use `separate-new-game-catalogue-declarations`, exactly as for packed string tables.
- V3 also permits that catalogue-only scope, but only when `inline_files` and loose decisions are both empty and `interface_bindings` is nonempty.
- It emits the interface list only at top level with `{}` policy and no inline-plugin bindings; a v3 artifact with any inline output or loose-overlap decision still requires INLINE_SCOPE.
- V4 follows v1's catalogue-only rule (no loose-conflict exemption), or uses `separate-new-game-catalogue-and-loose-intent` for its loose decisions.
- A defensive guard requires nonempty `interface_bindings` in catalogue-only v4 when no loose decisions exist: it cannot fail for a valid nonempty package, because every member yields either a loose decision or a packed binding.
- No string-table or inline-plugin bindings are emitted for v4.
- Ordinary review, rights, separate-trial and runtime gates remain.

The cache is never publication proof: producer recheck uses a fresh audit/model/extraction and also compares loose `gaps`; admission's interface source/gap recheck forces fresh model/extraction.
- `collect_binary` calls `packed_view` only with `packed_precedence`, so interface-only binary rechecks no longer repeat an unused model/extraction; `recheck_interface` still re-verifies interface data.
- With both options, the binary source recheck also forces fresh model/extraction: initial derivation plus these two rechecks can run the model three times against admission's cumulative hash budget.
- Interface-only admission has the initial derivation plus its interface recheck, and publication repeats recheck rounds (font coverage adds its own collection/recheck).
- Admission can therefore end in `LIMIT` for an artifact the producer built.
- No stale cache substitutes for archive digest re-verification.
- Without `--packed-interface`, no interface-binding field or packed-interface option is added, and the pre-L1 strict string-table binding shape and 256 cap are restored.
- Producer-source hash pins naturally change with source edits.
- V3 packed runs and all v4 runs additionally pin `codec_sha256` and `container_layer_sha256`; v3 without the option refuses either pin, and v4 admission first requires exactly the packed-interface option before accepting those pins.
- Packed sources, withheld/shadowed entries and interface gaps travel through the shared collection into the v3 queue/artifact unchanged in shape, including the font corpus and packed-output reporting.

### L3b test-phase notes (NOT RUN; extends L3a)

- Exercise v3 packed export/build/admission, with and without an inline selection, including inline-plus-packed output and packed-only output admitted under catalogue-only scope; refuse that scope with inline files, loose decisions or no interface bindings.
- Check v2 relocation to `interface_bindings`, the restored strict 256-item `string_table_bindings`, and rejection of tampered or plugin-null string bindings.
- Tamper interface paths/member paths, origin, winner, container/output digests, generated container source and policy copies; confirm rechecks under `{}`, ordinary tables, STRING_POLICY and INLINE_POLICY, native coexistence refusal, and no interface members added to loose `expected`.
- Check v3 closed options and codec/container pins with and without the flag, source/gap re-derivation and font corpus; keep inline packed-precedence refusal.
- Exercise v4 export, build **with `--package`**, and admission for mixed loose/packed and packed-only output, with and without fonts. Check exact single-key options, codec/container pins, no binary/inline fields, typed interface archives, the `{"files": manifest["files"]}` catalogue inventory, untyped loose decisions and top-level-only interface bindings under the ordinary tables policy or `{}`. Refuse source encoding in loose-packed mode.
- Check the launcher's v4 queue/artifact manifests, always-enabled box on page rebuild and both mode switches (clearing both must retain it), rules-required configuration before state writes, and pipeline/standalone loose-only argv with `--packed-interface` but no encoding. Both backend saved-run readers and the launcher require `localization_rules` to be a nonempty string, not a plugin mode; v6 coupling stays unchanged. Update tests matching changed refusal messages.
- Compare flag-absent v1 identity, including untyped packages and catalogue inventory, and flag-absent v2/v3 identity against post-L3a with producer-source pins accounted for.

These are deferred test requirements, not test results. L3b remains source-only, untested and runtime-unqualified.

## Optional inline plugin text (same-name plugin overlays)

**Source-only and untested: no code in this section has been imported, compiled, built or run, and no plugin of a real modlist has been read with it.**

Passing `--inline-plugin-text` **and** an explicit `--string-source-encoding utf-8|windows-1252` to `export-trial-localization` and `build-trial-localization` (the launcher's *Instead process allowlisted inline text of non-localized plugins* box, frozen with the rules before any stage starts and persisted in `run.json` as `localization_inline`) queues the inline player-visible text of receipt-known, active, **non-localized** plugins.
- It is a separate run from `--binary-strings` (a string-table run); the two options cannot be combined, and the launcher and CLI refuse both together.
- The loose Interface text and the existing v1/v2 paths are unchanged and keep their schemas.
- The options use `modops.trial-localization-queue.v3` / `modops.trial-localization-artifact.v3`, whose extra fields are `options` (`inline_plugin_text`, `string_source_encoding`, optional `packed_interface` with its exact model value, and, only with an explicit [plugin selection](#optional-plugin-selection---inline-plugin), `inline_plugins`), `inline_sources`, `inline_gaps` and (artifact) `inline_files`; only v3 may carry them.
- The encoding rule is the same closed explicit one as for string tables; changed text is always written as strict UTF-8.

### Codec (`tools/localization_inline.py`, standard library only)

- **Framing** ([UESP Mod File Format](https://en.uesp.net/wiki/Skyrim_Mod:Mod_File_Format) and the pinned TES5Edit `wbDefinitionsTES5.pas`, facts only): a first TES4 record, then only groups; 24-byte record and `GRUP` headers; a group size includes its header and its children must tile it exactly; strict signatures, group types, depth, record/group counts and a size bound before parsing: **8 MiB for a source plugin, 16 MiB for an overlay** (two explicit limits passed to the walk, scan, rebuild, inspection, admission, install and audit code; translated 3-byte UTF-8 text may grow a source past 8 MiB, and an overlay that would pass 16 MiB fails the build as `OUTPUT_TOO_LARGE`, publishing nothing).
  - TES4 must be uncompressed, form version 43 or 44 with HEDR 0.94 (LE), 1.70 or 1.71 (SSE, as current xEdit and the Creation Kit write it; the float is only checked, never interpreted and the header bytes are never changed), with a strict master list; any other version is refused.
  - A localized plugin (flag `0x80`) is refused here (its text is in string tables).
  - Record form versions above 44, deleted records and FormIDs whose master index is not in the header are left alone and counted.
- **Supported fields** are an explicit record-signature + subrecord-signature allowlist, **not** wildcards: names (`FULL`) for 38 record types (ACTI, ALCH, AMMO, APPA, ARMO, AVIF, BOOK, CELL, CLAS, CONT, DIAL, DOOR, ENCH, EYES, FACT, FLOR, FURN, HDPT, INGR, KEYM, LCTN, LIGH, MESG, MGEF, MISC, NPC_, PERK, QUST, RACE, SCRL, SHOU, SLGM, SPEL, TACT, TREE, WEAP, WOOP, WRLD), descriptions (`DESC`) for 15 (including BOOK book text and LSCR load-screen text), BOOK `CNAM`, ACTI/FLOR `RNAM`, MGEF `DNAM`, NPC_ `SHRT`, WOOP `TNAM`, MESG `ITXT` buttons, QUST log entries (`CNAM` only after `INDX`+`QSDT`) and objectives (`NNAM` only as the `QOBJ`,`FNAM`,`NNAM` triple), and INFO responses (`NAM1` only right after `TRDT`) and prompts (`RNAM`).
  - The legacy `TEXT_SUBRECORDS` table in `modops.py` is not used and not proof of safety.
  - Names are overloaded, so a subrecord whose structural context is not proven, the second `NNAM` of a quest (a plain description), conditional and union fields, aliases, scripts (VMAD) and everything else stay byte-for-byte untouched and are counted as skipped.
  - A field must be exactly one strict zstring; XXXX-framed text, repeats beyond the documented multiplicity, a record whose body cannot be parsed and undecodable text are skipped and counted, never rewritten.
- **Compressed records** (flag `0x00040000`: `uint32` size + one zlib stream) are decompressed only for allowlisted records, with the declared size bounded (4 MiB per record, 128 MiB per run) before anything is allocated, the stream required to end exactly, fill exactly that size and carry no trailing bytes. A rebuilt compressed record is compressed again (zlib level 9); verification compares compressed payloads by decompressed content because a stream is only a representation.
- **Multi-line values** (book text, quest logs, dialogue) are queued one row per line: a deterministic split at the original CR LF / CR / LF separators.
  - Only non-blank translatable lines become rows (key `R<record index>:F<FormID>:<record>.<subrecord>:<occurrence>:S<line>`, format `skyrim-plugin-inline-text.v1`, `file` = the plugin name); the separators and untranslatable or blank lines are never edited.
  - A line with a backslash, a control or Unicode line-separator character, or over 8,192 characters, is reported under `unsupported` and keeps its value; a field over 4,096 lines is not queued.
  - The existing one-line placeholder/target validator is unchanged: rows are checked per line, tabs travel as `\t`, and tags, `$` tokens and printf fields must survive exactly.
- **Rebuild and proof**:
  - only changed records and the size words of their ancestor groups change; everything else is copied.
  - The result is verified by a separate lock-step structural walk against the source (same groups/records/order, headers equal except sizes, unchanged records byte-identical, in a changed record identical subrecord tags/framing/bytes except exactly the replaced fields, which carry exactly the new text) and again by an independent rebuild from the source and the overlay's own field bytes.
  - A changed field is re-encoded as a whole; the untouched lines of a field whose source needed the Windows-1252 fallback are therefore normalized to UTF-8, and that count (`normalized_fields`) is bound.
  - Fields that are not changed keep their bytes exactly.

### Source selection, rights and limits

A plugin is a source only when exactly one receipt mod provides its active file name, the file is the audited plain file within the 8 MiB source bound, its framing parses strictly, it is not localized and the provider has modification **and** translation rights with evidence (otherwise `TRANSLATION_RIGHTS_UNRESOLVED` and no rows).
- Everything else is an aggregated gap in `inline_gaps` with its reason and the first 64 names (`PLUGIN_AMBIGUOUS`, `PLUGIN_TOO_LARGE`, `PLUGIN_UNSUPPORTED`, `PLUGIN_LOCALIZED`, `TRANSLATION_RIGHTS_UNRESOLVED`); per plugin `inline_sources` records the audited digest, masters, record/group counts, field and queue counts, why lines were not queued and what the codec skipped, and `supported_fields_sha256` binds the exact supported-field mapping.
- The queue is capped at 10,000 rows like every localization queue and stops with an error beyond that; an explicit [plugin selection](#optional-plugin-selection---inline-plugin) narrows which plugins are read but does not raise that cap or any other limit.
- A source must fit 8 MiB and its overlay 16 MiB; the artifact, package and admission members are bound to 16 MiB (`reader.bound`), and one provider's overlays together, with the ZIP directory, must fit one 16 MiB package (otherwise `PACKAGE_LIMIT` and no package is written), so an overlay near 16 MiB cannot be packaged on its own.
- An oversized overlay or package fails the whole run before anything is published; earlier outputs of the same run are not published partially, and the queue and translated rows stay for another run.

### Optional plugin selection (`--inline-plugin`)

**Source-only and untested: not imported, compiled, built or run, and no real plugin was selected with it.**

The concrete gap this closes: an inline run over a large modlist could exceed the 10,000-row queue cap with no way to say which plugins to process. Repeating `--inline-plugin=NAME` (only together with `--inline-plugin-text`, on both `export-trial-localization` and `build-trial-localization`) reads and queues only the named plugins:

```powershell
python tools/modops.py export-trial-localization ... --inline-plugin-text --string-source-encoding utf-8 --inline-plugin=Example.esp --inline-plugin=Another.esm
```

The launcher offers the same through a multi-line field beside the inline box (one plugin file name per line, blank = every eligible plugin), and the standalone export/build buttons and the pipeline pass it as `--inline-plugin=<name>` (the `=` form, so a name beginning with `-` is never read as an option).

- **Default is unchanged.** Without the selector every active, receipt-known, eligible plugin is processed as before and the v3 `options` keep their two base keys (plus `packed_interface` only when separately selected). A selector with `--binary-strings`, without `--inline-plugin-text` or without an encoding refuses the run; there is no wildcard, prefix, pattern, exclusion list or automatic selection to stay under a cap.
- **Names are ASCII only on purpose** (the launcher and the Python code apply identical rules, so no runtime sees a different name equivalence; existing omitted-selection processing of non-ASCII plugin names is not changed): 1 to 128 distinct plugin file names of 1 to 255 ASCII characters ending in `.esm`, `.esp` or `.esl` (case-insensitive), with no control or Windows-invalid character, path separator or colon, leading dot, trailing dot or space, outer space or reserved device name.
  - Names that differ only in case are duplicates and refuse the run, not merge.
  - Input must be a list of strings; the count is bounded before duplicates are removed.
  - The launcher ignores empty lines and line-edge whitespace and refuses every other invalid entry instead of dropping it.
- **Canonical, frozen identity.** The selection is stored as the lowercase, ordinal-sorted list `inline_plugins` in the v3 `options` of the queue and artifact manifests, so the existing option, `inputs`/builder-hash and queue bindings cover it: build must be given the exact list of its queue, and a dropped, added, different or non-canonical list refuses (`INLINE_SELECTION_MISMATCH`, `INLINE_SELECTION`, or the existing `QUEUE_STALE`). Only v3 may carry the key. Queues and artifacts made before this change carry another producer hash and are refused as stale, never reinterpreted; none is claimed reusable.
- **The audit and ambiguity checks come first.** The whole trial audit is unchanged. The active receipt-known plugin map and the name-ambiguity check are built for every plugin before the selector applies. A selected name that is not an active receipt-known plugin (absent, inactive, base master, Creation Club) refuses the whole run (`INLINE_SELECTION_UNKNOWN`), never an empty success. A plugin with several providers, including an inline-overlay pair of a continuation trial, stays a `PLUGIN_AMBIGUOUS` gap even when selected: a selection never chooses a winner between physical copies.
- **Unselected plugins are an explicit gap.** Every other unambiguous active plugin becomes the aggregated gap `INLINE_PLUGIN_NOT_SELECTED` in `inline_gaps` (count and first 64 names). Its bytes are not read, hashed or parsed, it is not translated and it is not counted as covered; `coverage_gaps` says so. Selected plugins go through every existing size, framing, localized-flag, rights, row and safety check: naming a plugin never forces an unsupported, localized or rights-unresolved one into the queue. Shared loose text files use the unchanged collection path and cannot be deselected, so loose rows still count toward the cap.
- **Admission re-derives, never trusts.**
  - `admit-generated-artifact` re-collects with the options frozen in the manifest, so the selected list, the gaps and the results come from the audited bytes again.
  - The reviewed inline-plugin admission path (`localization_inline_intent.py`) keeps its closed option shape, the two earlier keys plus optional `inline_plugins` and exact-valued `packed_interface`, through one shared check used before packed-interface derivation and by `inline_inputs`, and hands the same options object to the collector, which validates the persisted selection canonically (list, non-empty, bounds, names, order, duplicates) and which the external source recheck uses again; a malformed or non-canonical stored selection still refuses, and every source, gap and output comparison, rights, intent and review requirement is unchanged.
  - A selected run is a deliberate partial-language run, never full-list localization, a rights review, installation or runtime acceptance.
- **Launcher saved runs.**
  - A run with a positive selection saves `run.json` as `modops.launcher-new-modlist.v2` with `localization_inline_plugins` (the canonical list), `localization_inline_plugins_frozen` and `localization_inline_plugins_sha256`; an older launcher accepts exactly v1 and therefore refuses it instead of resuming it with every plugin.
  - A run without a selection stays v1 with none of these fields, and this launcher rejects a v1 state that carries any of them, a v2 state that lacks or alters any of them, and a selection without the inline option.
  - Neither schema is migrated, repaired or silently converted at load.
  - The selection is frozen before the first stage (a deliberate reconfiguration before then rewrites the whole selector state and schema consistently), a resumed run uses the saved list and never the current text field, and the queue and artifact `options` must equal it exactly.
  - These digests check consistency of the local state; they do not authenticate it against someone who rewrites the whole file.

### Output: same-name private plugin overlays

A translated plugin is written under its **original file name** into a create-only private package (one ZIP per provider and content type `inline-plugins`), whose candidate requires the source provider and must install after it, so MO2 priority makes the overlay win.
- This is never a new patch plugin and never an in-place edit of the source: no FormID is remapped, and the header, masters, FormIDs, flags, versions, group labels, record order, ESL state and every non-target subrecord are proven unchanged.
- No script/VMAD, BSA, font, DLL or save is touched.
- The artifact keeps `activated`, `runtime_ready` and `accepted` false.
- Installing a duplicate plugin name needs the distinct [inline-plugin admission and intent](GENERATED-ARTIFACT-ADMISSION.md); ordinary duplicate plugins still refuse the install.

### Later steps over a trial that holds such overlays

A trial installed from an inline-plugin admission is queried, audited and extended with that admission's manifest as `--admission` (the launcher's standalone export/build actions pass the **Source admission** field; a pipeline run passes its own accepted admission).
- A further localization of the same trial treats each already-translated plugin as a `PLUGIN_AMBIGUOUS` gap: a pair is never queued again and a translated output is never re-translated or layered (a third provider of a carried member stops the later admission as `SAME_TARGET`/`POLICY_DRIFT`).
- A semantic WRLD patch over such a plugin is supported through the [effective inline-plugin view](SEMANTIC-OVERRIDE-PATCHES.md#trials-installed-from-an-admission-the-effective-inline-plugin-view), and the admission of that or any later artifact carries this admission's proofs and exact packages forward ([continuation](GENERATED-ARTIFACT-ADMISSION.md#continuation-admitting-from-a-trial-that-was-installed-from-an-admission)).
- None of this is runtime acceptance.

## Optional static font selection (`--font-selection`)

**Source-only and untested: no code in this section has been imported, compiled, built or run, and no font library or config of a real modlist has been read with it. No font candidate is selected, acquired, licensed or accepted.**

`export-trial-localization` and `build-trial-localization` both accept an optional explicit `--font-selection <JSON>` (the launcher's *Font selection JSON* field, frozen with the localization rules before any stage starts and persisted in `run.json` as `localization_font_selection`, its digest `localization_font_selection_sha256` and the marker `localization_font_frozen`; older run states have none and are unchanged).
- It adds a static, read-only inspection by `tools/font_coverage.py` (standard library only; the formats were implemented from the retained SWF 19 font chapter and the public Scaleform material as format references, with no third-party code).
- Without the option every path behaves exactly as before: same schemas, same manifests, same outputs.

### Selection file

`modops.font-selection.v1`: exactly `schema`, `config` (one forward-slash `Interface/...txt` path, at most eight safe components, no default is guessed), `aliases` (1 to 64 distinct, unpadded, quote-free strings) and an optional `evidence` list of plain strings. The evidence is descriptive and untrusted: it is recorded and never read as a rights, review or runtime attestation. The file is at most 64 KiB, read as one plain single-link file with identity, and protected from the output root like every other named input.

### What is resolved, and how

Without `--packed-interface`, the config and every library it names are looked up only as **receipt-known loose files**: the winner is the highest-priority provider by the receipt's actual profile priority, and every lower provider is recorded as shadowed.
- Names are matched by NTFS name equivalence, one `name_key` per path component, never by Python casefold alone; whenever the NTFS grouping and the casefold grouping disagree about a provider, a requested path or a folder above it, the path is `AMBIGUOUS_NAME` and no lower provider is chosen.
- A file/folder clash (at the path or at a folder above it), two providers of one mod, a packed, base-game, Creation Club or INI-listed provider, a size or aggregate limit, or a missing file leaves that library unresolved with a stated reason; nothing is guessed.
- Candidate, folder, path, size, SHA-256 and priority are recorded.
- Priority by receipt does not prove the game's VFS, INI or archive behavior.

### Packed font providers (`--packed-interface` together with `--font-selection`)

Both options are required, in any localization mode; no new option, schema or launcher control is added. This is **source-only, untested and runtime-unqualified**. A separate font-only `packed_model` run accepts the selected config's canonical key and every canonical `interface/` key ending `.swf` or `.gfx`. Library paths become known only after config parsing. It never reads or populates `_packed_interface_view`, and translation collection never sees it: font selection does not change translation keys, queue rows or translation gaps. The cumulative audit hash budget is still shared, so additional inspection can refuse the whole run with `LIMIT`.

- With no archive provider for a key, the existing loose resolution is unchanged. `PACKED_SINGLE` / `PACKED_OVERRIDE` is accepted only when loose resolution is `ABSENT` and no casefold-equal loose provider exists. The archive winner must be a verified receipt mod with its indexed member, and must not be named for a base master, including the exact ` - Textures` suffix.
- `LOOSE_OVER_PACKED` is accepted only when the model's loose winner equals the existing `WINNER` by **exact mod id and exact path**. That loose file is used unchanged, with archive providers listed in `shadowed_packed`. Every other outcome or disagreement is library `PACKED_UNRESOLVED`, feeding `UNRESOLVED_CONFIG_LIBRARIES` and `FONT_WINNER_UNRESOLVED`; an unresolved config instead gives `CONFIG_NOT_EVALUATED`.
- An unusable or truncated model leaves the old loose inspection intact and adds only `FONT_PACKED_NOT_ANALYSED`. The frozen block has `packed: {model, usable, reason}` and `limits.packed_member_bytes` only with the option. Conditional provenance and gap text distinguish modelled providers from observed runtime precedence. `FONT_PACKED_PRECEDENCE_MODELLED` records any used packed winner or model-confirmed shadowed packed providers. Coverage-result gaps come from this frozen block, never another model run or translation gaps.
- Packed providers bind `container: {mod, path, bytes, sha256, version, flags}` and `member: {path, stored_bytes, compressed, codec, bytes, sha256}` under `packed`, plus `precedence: {model, outcome, qualified: false}`; shadowed archive providers also carry `precedence`. Provider/member byte lengths and SHA256 describe the **extracted** bytes, not the archive. Refused `TOO_LARGE` / `PACKED_UNRESOLVED` config and library records retain the model `outcome` and up to 16 `packed_providers` (`mod`, archive-relative `path`), sorted by mod and path; these are provenance, not coverage. The archive digest is also recorded as an input. Nothing is installed or repacked.
- The unchanged BSA codec limits both stored and decoded members to **16 MiB**, below the ordinary 48 MiB font-library limit.
  - The bound model index supplies a stored-size precheck before extraction.
  - Compressed members additionally have their four-byte decoded-size prefix read through the verified opener, after any bounded embedded name; zero or a value above the codec limit is `TOO_LARGE`, not extracted.
  - Stored CJK libraries above 16 MiB will commonly end in `TOO_LARGE` → `FONT_WINNER_UNRESOLVED`; this expected fail-closed outcome is not font coverage.
  - An oversized config gives `CONFIG_NOT_EVALUATED` with its reason: its 64 KiB limit is checked against stored size and, for compressed members, the decoded-size prefix **before extraction**, and still applies to extracted bytes.
  - The stored-size precheck is deliberately conservative: embedded-name bytes or compression overhead on an incompressible member near 64 KiB can push stored size over the limit even when extracted config bytes would fit.
  - Such configs are refused as `TOO_LARGE` without extraction (fail-closed).
  - If every requested member of a container is refused at the prefix stage, no extraction/digest pass follows those prefix reads: `TOO_LARGE` then rests on prefix bytes not digest-checked in that pass, despite the earlier bound model index.
  - This is fail-closed refusal, never a coverage claim.
- All remaining needed libraries of one container are extracted in **one hash-bound call**, through the verified opener.
  - The config is a separate pass because it supplies the library paths.
  - A fresh named font extraction budget permits 16 libraries plus one config and 128 MiB of stored bytes; a separate 128 MiB decoded reservation bound uses compressed size prefixes or uncompressed stored sizes before each batch allocation, with no refund after failures.
  - Exhausting either extraction budget refuses with `LIMIT`.
  - Codec per-member limits remain, and library accounting uses extracted lengths under the existing 128 MiB aggregate limit.
  - The returned key set must equal the requested set, member canonical keys/index metadata must agree with the model, and compressed decoded lengths must equal their prefixes, otherwise `SOURCE_CHANGED`.
  - Changed/missing archive members refuse as `SOURCE_CHANGED`; `ARCHIVE_BUDGET` and hash-budget exhaustion refuse as `LIMIT`, never a gap.
  - A genuine size-valid codec decode/format error marks every requested size-valid member of that container's batch unresolved with the codec code (config → `CONFIG_NOT_EVALUATED`, libraries → `PACKED_UNRESOLVED`); other containers are unaffected.
  - No per-member retry or partial batch is accepted.
- Export inspection/recheck, build inspection/recheck and admission inspection/recheck are **six fresh inspections**, each with its own font model plus config/library extraction.
  - Publication can repeat rechecks.
  - Every model reads and re-verifies registered archives.
  - Its font filter also compares multi-provider SWF/GFX keys, re-reading their archives in every inspection and charging those comparisons to the hash budget, even for libraries the config does not select.
  - Each extraction charges metadata and the whole archive again, plus prefix reads and extracted-byte hashing.
  - A config and libraries in one archive therefore need at least two extraction passes per inspect.
  - No cache is publication proof, and an artifact built within budget can still fail admission with `LIMIT`.

Without either option this addition leaves the prior font/translation behavior and block shape unchanged, apart from necessarily changed producer-source digest pins. Deferred test requirement (NOT RUN): compare translation queue bytes, rows and gaps with and without `--font-selection`, and exercise fresh rechecks, loose/packed disagreements, base-master suffixes, mixed size-valid/oversized members and container-level decode errors.

### Config subset

Only the grounded fontconfig subset is read (UTF-8 or UTF-16 with BOM, no NUL, at most 512 lines): quoted `fontlib "Interface\name.swf"`, `map "$alias" = "Family" Normal` and one `validNameChars` string. Backslashes inside quotes are literal path separators, never string escapes; a library path must be `Interface\...` with a `.swf` or `.gfx` extension. Section headers, comments, other map styles, `tr` and every other directive are listed as unsupported and make that config not evaluated: no precedence, language selection or fallback is invented. Family names match exactly.

### Library formats

FWS/CWS and GFX/CFX containers are framed with the declared length, bounded zlib inflation (the inflated body must equal the declared length), complete tag framing and a final empty End tag with no trailing bytes.
- DefineFont2 and DefineFont3 expose family, bold/italic and the strictly ascending, surrogate-free UCS-2 code table; the offset table, code table offset, layout, bounds and kerning tables must frame the tag exactly.
- Zero glyphs is reported as device-only or empty, never as coverage.
- Tag 1005 (DefineCompactedFont) exposes its bounded declared code table with the glyph byte block, glyph info and kerning table framed exactly, as a format reference only.
- DefineFont1, DefineFontInfo/Info2, DefineFont4 (CFF), LZMA or encrypted containers, 8-bit/ANSI/ShiftJIS code tables and unknown flag bits are reported as unsupported entries; malformed tags are reported as malformed; neither is ever covered.
- The name of a DefineFont2/3 is read before any version or format gate, and an unsupported or malformed tag keeps the family it is known by; a malformed compacted (1005) tag keeps the names it already read as `MALFORMED` entries plus one family-less `MALFORMED` entry for its unframed remainder.
- Glyph shapes are never parsed, a library with FontTextureInfo (1002) keeps an explicit texture dependency gap that excludes its aliases from the summary flags, a library with ImportAssets makes every alias winner unknown (below), and a font id defined twice is ambiguous.

Limits: 16 libraries, 48 MiB per library and 128 MiB in all, 96 MiB inflated per library and 192 MiB in all, 100,000 tags and 1,024 font entries per library, 2,048 listed font entries and 4,000,000 code table entries in all, 16 candidate details per alias and 4 MiB per serialized coverage result.
- The library states differ: `TOO_LARGE` (one library over its byte limit, not read), `AGGREGATE_LIMIT` (reading it would exceed the 128 MiB aggregate library byte limit, not read) and `LIMIT_EXCEEDED` (an inflation, declared-length, tag, font-entry or code-table limit was hit while parsing: none of its entries are listed, it is never partially counted).
- The inflated-body, code-table and entry budgets are shared by all libraries and consumed conservatively: what a library used before it failed stays used, so a later library can hit a limit because of it, and nothing is refunded or retried to improve the outcome.

### Selection result and corpus

An alias gets a membership result only when its **font winner is known**: the config maps it exactly once (and no alias spelled differently only by case or whitespace) to a family with exactly one matching, supported, embedded, normal-style font and no competing same-family entry.
- The winner is **unknown** (state `FONT_WINNER_UNRESOLVED`, never a membership result) when any config library is unresolved or unusable (no resolved winner, packed-unresolved, too large, limit, malformed or unsupported), any unsupported or malformed font tag has no recoverable family, any inspected library has ImportAssets, or any entry's family differs from the mapped one only by case or whitespace (the engine's name comparison is not established).
- Only bounded advisory per-candidate counts are kept then.
- Duplicate family/style definitions across or inside libraries are reported as ambiguous with per-candidate counts and are **never merged into a union**; a family that exists only in other styles, only as an unsupported entry or only as a device font is a distinct state; a family defined by none of the inspected libraries stays unresolved.
- An alias evaluated from a library with a FontTextureInfo or unparsed-tag dependency gap lists `summary_blockers` and never counts towards `aliases_all_codepoints_present` or `static_table_membership_all_present`, which therefore mean: every selected alias has a known winner, no dependency gap and no missing corpus code point (and the corpus is not empty).
- Each result carries explicit gap codes.
- Per alias at most 16 candidate details are listed; the exact total (`candidates_total`), a digest of the metadata of every candidate (`candidates_sha256`) and an explicit `candidates_truncated` are always recorded, the selection always considers all candidates, and nothing is truncated into a coverage claim.
- A coverage result larger than 4 MiB serialized is refused (`FONT_RESULT_LIMIT`) before any report or publication.

The queue manifest gains `font_selection` (the frozen block: selection bytes and digest, producer and parser pins, config/library resolution and fonts) and `font_source_coverage`; `inputs` gains `font_selection_sha256` and `font_coverage_sha256`; `coverage_gaps` gains the font limits; the exact selection bytes are retained as `font-selection.json`.
- **Export reports `SOURCE_ADVISORY` coverage of the queued source strings, never target coverage.**
- The build binds the selection again (a queue exported without a selection cannot be built with one, nor the reverse, nor with different bytes: `FONT_OPTION_MISMATCH`), checks the frozen observation again before publication and adds `font_target_coverage` (`BUILT_TARGET`): the exact accepted translated rows (count and hash, every row bound), plus the merged (translated plus unchanged) values of every loose table that was written, whose length-prefixed values in write order are digested as `written_table_values_sha256`.
- Unchanged string-table values, unchanged inline-plugin text and tables without output are not inspected and are listed as corpus gaps.
- Every selected alias is checked against the whole inspected corpus because the text-to-alias mapping is unknown.
- Controls are counted and excluded, code points beyond UCS-2 are reported as outside it, an unpaired surrogate is refused, and an empty corpus is never a success (`CORPUS_EMPTY`).
- Per alias the result is counts, a bounded missing-code-point sample and a digest of the full missing list.

Every coverage and selection block carries a closed acceptance object whose flags (`activated`, `runtime_ready`, `accepted`, `authorizes_install`, `authorizes_admission`, `game_font_selection_verified`, `glyph_shapes_verified`, `rendering_verified`, `text_to_alias_mapping_known`, `linguistic_review`, `full_language_coverage`) are all false and are checked as such by the launcher and admission. The result is code-table membership only: it is neither glyph-shape validity, rendering, layout, the font the game really uses, translation quality, review, rights, a font permission nor full-language or runtime acceptance, and it acquires, rewrites, installs or enables no font.

### Launcher and admission

The pipeline passes the same frozen file to export and build, validates the manifest blocks (schema, selection digest, producer pin, kinds, false flags, one frozen observation digest, target block only for artifacts), checks the retained `font-selection.json` against the producer's report and rechecks it on resume; a digest without a path, a missing or stale block or a changed file stops the run.
- `admit-generated-artifact` re-derives the frozen observation from the retained selection bytes against the installed receipt-bound sources and requires both producer pins and the recorded `font_selection` block to equal it.
- It also re-derives **both coverage results** and compares them exactly with the recorded ones, trusting no recorded summary, count or digest: the source result from the actual `collect` queue rows, the target result from the same rows' target texts and the merged values of the written loose tables, taken from the admitted output bytes (loose tables, string-table members and inline-plugin overlays already verified as the exact permitted rebuild) and run through the producer's own corpus code.
- A stale or edited result is refused (`FONT_COVERAGE`).
- Admission therefore runs one further `collect` (and one more before publication, to re-compare the rows), which spends more of the audit hash budget and can make a font-bearing admission fail closed on budget alone.
- The checks are repeated before publication and a gap note is added; it consumes only the existing unreviewed package and still needs the separate rights and manual review gates.
- Static membership can neither supply them nor change a package's review state.
- Nothing runs automatically: explicit invocation and `pipeline_not_autorun` are unchanged.

### Remaining gaps

Glyph shape and texture validity, rendering and layout, the game's real font selection (INI/VFS/archive/Creation Club/base-game providers), other fontconfig features and styles, other font formats, the text-to-alias mapping, translation quality and runtime behavior are not established, and no actual font candidate has been authorized.

## Not established

Base-game/Creation Club/external providers, plugin text outside the inline allowlist, dialogue outside the supported fields, whether the game renders UTF-8 text from a non-localized plugin, fonts and rendered UI/MCM, record override chains (a later plugin may override a translated record) and the game's actual VFS/INI behavior remain explicit gaps for the inline option as well.
- Earlier-listed gaps: plugin records with inline (non-localized) strings for the string-table and loose paths, dialogue outside string tables, fonts and rendered UI/MCM, base-game/Creation Club/external providers, the game's actual archive load order and loose/archive precedence, linguistic review and runtime behavior remain explicit coverage gaps; the string-table option covers only the tables it lists, not whole-language coverage.
- Optional static font inspection can report missing code-table membership for the selected aliases, but cannot prove that a font draws the target characters correctly.
- Archive-loading rules beyond the two exact names above, INI-listed archives and the game's own precedence are not established.
- Two matching source observations are not an atomic/exclusive VFS snapshot.
- This is not complete localization or full project automation.
