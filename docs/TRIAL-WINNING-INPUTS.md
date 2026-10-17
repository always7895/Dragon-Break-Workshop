# Private winning-input materialization (`materialize-trial-inputs`)

`python tools/modops.py materialize-trial-inputs` by default turns **one audited [`install-new-modlist`](NEW-MODLIST-INSTALL.md) trial** into a **physical, private, receipt-bound copy of the winning loose behavior-generator inputs** in a new toolkit-owned folder. A later generator stage can be pointed at that folder instead of MO2's live VFS.

It is one building block, not a backend:

- It **generates nothing**, launches no tool, MO2 or game, provisions no tool and publishes nothing into a trial. It writes **nothing** into the target MO2 instance (no profile, mod, `overwrite`, `modops/` or `ModOrganizer.ini`, and no lock there).
- Its default output is a **lexical, incomplete projection** of the trial's loose files. The explicit, source-only `--packed-inputs` exception below models selected trial-mod BSA inputs, not archive closure. It is not a game Data folder and never claims to be: base-game files, BSA/BA2 contents, Creation Club content, templates, the tool bundle and Pandora's complete read set are not closed. Every receipt lists these as gaps and sets `generation_ready`, `runtime_ready`, `accepted` and `authorizes_generation` to `false`.
- **No production catalogue exists.** `install-new-modlist` refuses a `synthetic` catalogue and no reviewed real catalogue exists yet, so only synthetic test trials can be materialized today. Nothing here is runtime evidence or acceptance.

```powershell
python tools/modops.py --report mat.json materialize-trial-inputs --target-mo2 <MO2> --receipt <MO2>\modops\new-installs\<id>\receipt.json --out-root <private folder> [--plan plan.json] [--candidates candidates.json] [--execute] [--max-files 2000000] [--max-hash-mib 1048576] [--max-copy-mib 65536] [--min-free-mib 4096] [--packed-inputs [--max-packed-mib N]]
```

Without `--execute` it is a read-only check: it does everything up to the projection, creates nothing (no out-root, marker, lock or state) and exits 0 with report status `SKIPPED`.

| Exit | Meaning |
|---|---|
| 0 | `COMPLETE`, a verified no-op replay of an already committed identity, or a check-mode `SKIPPED` |
| 1 | Refused or failed. Nothing of this attempt stays published, or nothing was written |
| 5 | `ROLLBACK_FAILED`: something that is not provably this attempt's is kept, a receipt, journal, marker or managed folder is foreign, linked, hard-linked, unknown or changed, or a retained stage or rollback output blocks. Nothing is deleted; a person resolves it |

There is no exit 3: every human decision is a refusal.

## What must be true first

1. **The unchanged audit passes.** These are the default-mode gates; the narrow `--packed-inputs` container exception is described below. The command runs `audit-new-trial`'s own entry points unchanged (twice, before and after copying) and refuses on any of: an error finding, a result other than `PASS`/`NEEDS_HUMAN`, `input_integrity`, `content_integrity`, `profile` or `plugin_order` not `PASS`, `container_layer` not `NOT_APPLICABLE`, an invalidated audit, generation diagnostics other than `NOT_READY` with no blockers, or a profile whose enabled order differs from the receipt. `--plan` and `--candidates` are forwarded to the audit.
   - A refusal that rests on the audit's outcome is repeated in the outer report as `MATERIALIZE_AUDIT_REFUSED:<audit code>` (a raised audit refusal keeps its own code too), with the full nested audit embedded as evidence.
   - Only a closed list of non-error audit codes is tolerated: `AUDIT_COMMIT_UNRECORDED`, `AUDIT_ATTEMPT_ABANDONED`, `AUDIT_RECORDS_NOT_ANALYSED`, and the conditionally accepted loose-overlap codes and truncation notices below.
     - For both findings and human actions, `AUDIT_LOOSE_DIFFERS` requires a nonempty complete receipt-derived differs set with no materialization-relevant key: a key classified `copy` or `refuse`, a file at or above a scope root, or a top-level `.bsa` container in packed mode is relevant and refuses.
     - `AUDIT_LOOSE_FILE_FOLDER_CLASH` remains conservative: its complete clash set must be nonempty and contain no key at, above or below a scope root, because a clash can hide whole input folders.
     - Every other code, including future ones, refuses (`MATERIALIZE_AUDIT_CODE`).
     - `AUDIT_META_REWRITTEN` in particular refuses.
   - Generation diagnostics require exact integer `blocker_count`, `container_blocker_count` and `other_blocker_count`, all zero in default mode, with an empty `blockers` list.
     - Both modes require `truncated_lists` as a sorted, unique list of the audit's five display labels (`candidate`, `collision`, `directory`, `discovery`, `duplicate code`); missing or malformed fields refuse with `MATERIALIZE_GENERATION_BLOCKER`.
     - These generation display bounds alone do not block: more than 100 candidates or valid discovery directories can pass.
     - Every semantic blocker remains effective, even beyond the display cap.
     - Generator-candidate collisions are computed from the complete loose-overlap set and refuse in both modes, even outside the materialized roots or for an excluded `meshes/animationdata/x.nif` candidate.
     - `AUDIT_OVERLAPS_TRUNCATED` is accepted in both modes only when the receipt-derived complete differs set has no materialization-relevant key and its complete clash set has no key intersecting a scope root.
     - Empty sets are valid here (all overlaps may be identical); the capped listing is never proof.
     - `_AuditNotes.close()` also emits `AUDIT_FINDINGS_TRUNCATED` when more than 100 findings share a code, naming that code as its subject.
     - In both modes this notice is accepted only for subject `AUDIT_LOOSE_DIFFERS` or `AUDIT_LOOSE_FILE_FOLDER_CLASH`, with the corresponding nonempty complete receipt-derived proof above (no relevant differing key, or no clash intersecting scope).
     - Any other, missing or ill-typed subject refuses with `MATERIALIZE_AUDIT_CODE`; displayed findings alone never establish the proof.
   - Differing excluded `.nif`, `.dds`, `.tri`, `.egm`, `.btr` and `.bto` files under `meshes/` can therefore pass the overlap gate in either mode, subject to all other gates. Excluded files never enter the projection, so which provider wins cannot change the materialized output. This does **not** prove their irrelevance to generators: `SCOPE_LEXICAL_INCOMPLETE` remains. In-scope copied types (including non-candidate `.txt`/`.json`), unknown extensions, files at scope-root ancestors and forbidden tool payloads still refuse when they differ; a harmless excluded difference cannot hide one of these. Projection-level differing-provider, clash and spelling checks are unchanged.
2. The install lock is absent (`MATERIALIZE_INSTALL_LOCKED`) and guarded tools are closed (`MATERIALIZE_TOOLS_RUNNING`).
3. `--out-root` is required, its parent exists, every existing ancestor is a plain folder, and it lies outside every protected root: the target, its game folder, the configured MO2 and game folders, `My Games\Skyrim Special Edition`, the formal-save baseline folder, acquisition caches and MO2-like folders, by every spelling (case, resolved, ancestors).
   - `--report`, `--receipt`, `--plan` and `--candidates` must not lie inside it, and `--report` must not lie below **any** folder that holds a materializer marker (another output root, its receipt, journal or published files), whether or not it is this run's root.
   - All of this is checked before any writer is authorized; a refused report is never written.

## Scope `pandora-behavior.v1` (lexical, incomplete)

- In-scope roots: `Nemesis_Engine/mod/`, `Pandora_Engine/mod/`, `meshes/`.
- **Copied** inside a root: `.hkx`, `.txt`, `.xml`, `.ini`, `.json`.
- **Excluded and counted** (only under `meshes/`): `.nif`, `.tri`, `.egm`, `.btr`, `.bto`, `.dds`. Everything outside the roots is excluded and counted by audit class. An exclusion means "not copied", never "proven irrelevant" (`SCOPE_LEXICAL_INCOMPLETE`).
- **Refused:** any other extension or none under an in-scope root; any file under `Nemesis_Engine/` or `Pandora_Engine/` outside `mod/`; any `Pandora_Engine/mod/<name>/native` folder or file; any `.bsa`/`.ba2` anywhere in the trial unless the explicit packed-input exception below applies.

## Winner semantics

Computed from the receipt's complete inventories after the audit proved every installed byte and the profile's enabled order. Providers are ranked by the **actual profile order** (rank 0 is MO2's winner), never by folder name or receipt order.

- `SINGLE`: one provider. `IDENTICAL`: several providers with the same SHA256 **and** the same path spelling; the rank-0 provider's bytes are copied.
- **Differing bytes for projected inputs are refused** (`MATERIALIZE_OVERLAP_REFUSED`), whatever the rank; nothing is decided or resolved. So are a file-versus-folder clash across providers (including an empty folder), a file spelled with different case by two providers, and a shared ancestor folder spelled two ways by two in-scope files (`MATERIALIZE_SCOPE_REFUSED`, the first 20 keys listed with the exact count).
- Each entry of the receipt records the destination, size, SHA256, outcome, winner (`mod_id`, `folder`, `src_rel`, `rank`) and every provider.

This is loose-file precedence only. Pandora's own provider precedence (`DistinctBy(Code)`, priority-driven patch order) stays the generator's semantics (`PROVIDER_PRECEDENCE_NOT_RESOLVED`).

## The output root

```
<out-root>/SKYRIM-MODOPS-TRIAL-INPUTS           marker (exact bytes)
<out-root>/.materialize.lock                    exclusive lock, only during --execute
<out-root>/<install_id>-<mid>/                  the published inputs
<out-root>/.state/<install_id>-<mid>/receipt.json
<out-root>/.state/<install_id>-<mid>/attempt-<stamp>-<hex>/journal.jsonl, stage/, rollback/
```

- `mid` is the first 12 hex digits of a digest of the full identity: install id, receipt and journal SHA256, the SHA256 of the three profile lists **as the audit read them now** (not the installation receipt's historical hashes, so a rewrite the audit tolerates, such as a BOM, gives a new identity and is never replayed under the old one), the scope and the SHA256 of `modops.py`. A different tool build or source therefore gives a new `mid`; an old root is left untouched, never repaired or replaced.
- An absent out-root is created; an empty plain folder is adopted; a non-empty folder without the marker is refused. Only the marker, the lock, `.state` and `<12hex>-<12hex>` folders may exist at the top. Any unknown entry in the root, `.state`, an identity folder or an attempt refuses with exit 5: the marker never authorizes adopting foreign content.
- Every managed folder must be a plain folder (no link, junction or reparse point) and every managed file a plain single-link regular file, checked before it is followed.
  - The identities of the out-root, its parents, `.state`, the identity folder, the attempt folder and an existing `rollback/` folder are pinned and re-checked before and after every mutation; the pins recorded by the read-only preflight are validated and kept through bootstrap and the lock, and only an explicitly created root, folder or marker adds to them (a `.state` or identity folder replaced by an identical copy is exit 5); every folder the attempt itself created is re-checked against its recorded identity before a file or folder is created below it.
  - A swapped folder stops the attempt (exit 5) before anything is written through it.

## Transaction

1. Read-only preflight: paths, nested audit #1, gate, projection, bounds (`--max-files`, `--max-copy-mib`, `--min-free-mib` reserved for the projected copy once, and every path of the complete managed layout, final, staging, rollback and journal below the absolute out-root, within 259 UTF-16 code units, the count Windows applies, so a non-BMP character counts twice), identity, existing-state classification. A present or unreadable lock refuses (`MATERIALIZE_LOCKED`) in check mode too. A committed identity is replay-verified read-only here.
2. `--execute` only: bootstrap the root, take the exclusive lock, revalidate that only this attempt's own lock object appeared, journal `BEGIN`, recover an earlier published-but-uncommitted attempt if it can be proven (below), create `stage/`, journal `STAGE_CREATED`.
3. Copy each winner with the bounded copier: the size is charged to the hash and copy budgets and the free-space reserve is checked **before the source is opened**; the source must be a plain single-link file of exactly the receipt's size; at most that many bytes are read; identity, size and SHA256 are re-checked after copying. A source that grows, shrinks, is replaced, hard-linked, linked or unreadable refuses, and the added bytes are never read or written.
4. Nested audit #2 (the full audit again), then free space after the copy must still be at least `--min-free-mib` (the copy is not reserved a second time) and all bindings must equal audit #1's: receipt, journals, state, profile file hashes, enabled order, active plugins, `--plan`/`--candidates` digests, generation-input discovery and the MO2 instance observation taken before and after. Any difference refuses (`MATERIALIZE_SOURCE_CHANGED`) and rolls back.
5. Verify the stage exactly (bounded verifier), journal `PUBLISH`, rename `stage` to the final folder (never replacing), journal `PUBLISHED`, verify the final folder, journal `VERIFIED`, write `receipt.json` exclusively (**the commit point**), journal `COMMITTED`, release the lock only if it is still the same file object with the same bytes (otherwise `MATERIALIZE_LOCK_LEFT`).

Bounded verifier: it enumerates with a hard entry bound, charges each expected file's exact size before opening it, reads at most that size, and rejects unknown entries, links, hard links and size, identity or digest changes. The final recheck of each folder's entry set is bounded by the entry count already seen, so a flood of new entries is refused at the first surplus one. It is used for the stage, the final folder, replay, rollback and recovery; no unbounded inventory helper is involved.

`--max-hash-mib` is **one budget per invocation** for every materializer-owned reader: protected-root discovery, the instance observations, the receipt reads, the managed-state reads (marker, lock, journals and committed receipt, each still under its own size cap), recovery, the copy, the stage and final proofs, replay and rollback.
- It is never replenished for a later phase: when it is exhausted, unproven output is retained (exit 5) rather than proven again with a fresh allowance.
- A journal, receipt or lock larger than what remains is refused (`AUDIT_LIMIT`) before it is read; when that happens on the failure path the retained state is reported as unproven and the lock may be left in place.
- The unchanged audit runs keep the audit's own per-run budget, documented separately.

### Journal grammar

Any prefix of `BEGIN RECOVERED* STAGE_CREATED PUBLISH PUBLISHED VERIFIED COMMITTED`, optionally ending in one `ROLLED_BACK` or `ROLLBACK_FAILED` after any prefix short of `COMMITTED`. Payloads are exact (keys, types, digests, identity, attempt name). A malformed, torn, empty, reordered or oversized journal is **unknown state** (exit 5): nothing is guessed, deleted or repaired.

### Receipt precedence

A receipt whose SHA256 equals a `VERIFIED` digest of this identity's journal is **committed**, whether or not `COMMITTED` was recorded (`MATERIALIZE_COMMIT_UNRECORDED`); nothing of that attempt is ever taken back. A receipt that is present but malformed, foreign, unbound, linked, hard-linked or uninspectable is unknown state (exit 5). Only a proven-absent receipt permits any take-back.

### Rollback, retention and recovery

- Before `PUBLISH`, only entries in the attempt's creation ledger are removed, by matching file identity, children before parents. Anything foreign, any identity mismatch or anything that cannot be inspected keeps the stage and exits 5 (`ROLLBACK_FAILED` journaled).
- After `PUBLISH` and before the receipt, the final folder is taken back only after the bounded verifier proves its journaled identity and exact inventory: it is moved into `rollback/`, re-proven, then deleted by identity. Otherwise it is kept, exit 5.
- After process death a retained `stage/`, a non-empty `rollback/`, a `stage/` or `rollback/` whose presence cannot be inspected (only proven absence counts), or an attempt that ended `ROLLBACK_FAILED` **blocks every later check and run with exit 5** and is never auto-deleted.
  - A `PUBLISH`ed final folder with no receipt is recovered only under `--execute`, only when exactly one journaled attempt owns it, only after the verifier proves its journaled identity and inventory, and is journaled as `RECOVERED`; a foreign folder with the final name, a second candidate owner, a changed byte or an added file exits 5 and is left alone.
  - Check mode reports `MATERIALIZE_RECOVERY_REQUIRED` and never recovers.
- A committed receipt whose final folder is missing, changed or linked is a replay failure or unknown state; it is never repaired.

## Manual resolution (deliberately not automated)

- **Stale lock.** A present lock always refuses; it is never removed by age, PID or process list. A person establishes that no process is running and deletes `.materialize.lock` by hand. A lock that another owner replaced during a run is left in place and reported.
- **Retained stage, rollback output or failed attempt.** Inspect it, keep what you need as evidence elsewhere, then remove the attempt folder by hand. Until then every check and run exits 5.
- **Torn or malformed journal or receipt.** Restore the exact bytes or remove the whole attempt or out-root after keeping the evidence.

## Replay

A second `--execute` for a committed identity writes nothing (and takes no lock).
- It re-reads the receipt (exact serialization, key set and value types: `0` is not `false`, `10.0` is not `10`, a malformed `attempt` is a mismatch) and every attempt journal, checks the full stored identity against the freshly computed one, **reconstructs** the whole receipt (scope, every entry with winner, providers and ranks, exclusion counts, destination inventory, gaps and the false readiness flags) from the fresh audit and the receipt inventories, and compares it field by field, then verifies the final folder with the bounded verifier.
- Any difference is `MATERIALIZE_REPLAY_MISMATCH` and nothing is changed.
- This checks every materializer claim, including a receipt forged consistently with its journal; it does not defeat a consistent forgery of the *source* receipt and journal (see the audit's threat limits).

## Limits

- **No source exclusivity.** The source is read twice with drift detection, not snapshotted atomically. Another toolkit writer is not excluded (`SOURCE_EXCLUSIVITY_NOT_ESTABLISHED`, `snapshot: TWO_READINGS_NOT_ATOMIC`). Close MO2 and every tool first.
- Windows offers no anchored `openat` here: a hostile local writer that races between a check and its use is narrowed by the identity pins and re-checks above, not excluded.
- `RECEIPT_NOT_AUTHENTICATED`, `HASH_IS_NOT_AUTHENTICITY` and `CATALOGUE_CLAIM_NOT_AUTHENTICATED` apply as in the audit.
- Default-mode gaps (the packed-input mode replaces the container gap as described below): `BASE_GAME_CLOSURE_NOT_QUALIFIED`, `TEMPLATE_CLOSURE_NOT_QUALIFIED`, `CONTAINERS_REFUSED_NOT_ANALYSED`, `SCOPE_LEXICAL_INCOMPLETE`, `PROVIDER_PRECEDENCE_NOT_RESOLVED`, `SOURCE_EXCLUSIVITY_NOT_ESTABLISHED`, `TOOL_BUNDLE_NOT_PROVISIONED`, `CATALOGUE_CLAIM_NOT_AUTHENTICATED`, `RECEIPT_NOT_AUTHENTICATED`, `HASH_IS_NOT_AUTHENTICITY`, `NOT_GENERATION_READY` (plus `RECORDS_NOT_ANALYSED` where the audit did not analyse records).

## Optional game-Data loose provider (`--game-data-provider`, receipt v2; source only, unqualified)

`materialize-trial-inputs --game-data-provider` is an **explicit opt-in, off by default**.
- Without it none of the following runs.
- With neither source option the receipt stays `modops.trial-winning-inputs.v1` with its schema, behavior and protections (the producer and tool hashes change with every code change; byte-identical receipts across code versions are not promised).
- With only this option, the plain **loose files** of the three scope folders below the game's own `Data` folder join the projection as one more provider, and the receipt becomes `modops.trial-winning-inputs.v2`; combining it with `--packed-inputs` selects v4 below.
- It is a physical loose-file input, **not** engine, archive or USVFS closure.

- **Provider kind.** `game-data` at the lowest nominal rank. It is not a catalogue mod or candidate, is never added to `receipt.mods` and is given no rights. Mod providers keep their behavior; in a v2 receipt every provider row and winner carries `kind` (`mod` or `game-data`; a game-Data row has no `mod_id` or `folder`). The copy source is chosen by the validated kind, never by interpolating an identifier from a document.
- **Where the root comes from.**
  - Only the exact target's `ModOrganizer.ini` (one bounded, charged read of a plain single-link file, identity-checked before and after) and its `gamePath`: a single key in `[General]` (or before any section), plain or `@ByteArray(...)`, strict UTF-8, the only escape a doubled backslash, an absolute drive-letter path of plain Windows names.
  - A repeated or differently spelled key, another section, a quoted or `@Variant` value, any other escape, UNC, device, extended or relative forms refuse (`MATERIALIZE_GAME_DATA_INI`).
  - The result must equal what the protected-root reader names (the first-match reader is not proof of an unambiguous selection by itself) and a configured `GAME_DATA` must be the `Data` folder below it.
  - No registry, Steam or default location is tried.
  - Every ancestor, the game folder and `Data` must be plain folders (no link, junction or reparse point, `MATERIALIZE_GAME_DATA_UNSAFE`), and `SkyrimSE.exe` must be present as a plain file (an `lstat` only: no PE or runtime identity is claimed).
- **Overlap, before any new read.**
  - The game folder may not contain or lie inside, by any spelling, the target or configured MO2, the saves/settings folder, the formal-save baseline folder, `--out-root`, `--report`, `--receipt`/`--plan`/`--candidates`/`--admission` and the native artifact/execution folders of an admission (`MATERIALIZE_GAME_DATA_OVERLAP`); the game folder itself is the one protected root it may equal.
  - The INI bytes and identity, the root, the pinned folder chain and the executable's presence are bound and compared again at every later reading (`MATERIALIZE_GAME_DATA_CHANGED`).
  - Native workspace roots and execution roots are guarded by the existing generation guards, which protect the game folder in both directions.
- **The bounded walk.**
  - Unrelated top-level `Data` entries are only listed by name; no archive is ever opened or listed as a resource.
  - `Nemesis_Engine` and `Pandora_Engine` are enumerated completely, so payload outside `mod/`, `native` folders, containers, unknown extensions, links, hard links, special entries and names Windows stores as one keep refusing exactly as for mods (one shared classifier, `tm_classify`).
  - In `meshes` only the current copy extensions are hashed (the size is charged **before** each read, with a 64 MiB per-file cap) and the allowed exclusions are counted without reading their bytes.
  - Every visited entry, every hashed byte and the clock are charged to the invocation's shared budgets: `--max-files` is one entry budget for all game-Data walks of the invocation (the first reading, the post-copy second reading and the metadata-only pre-publication recheck), `--max-hash-mib` stays the one byte budget, and a fixed 1800 s deadline applies (`MATERIALIZE_LIMIT`, `MATERIALIZE_VERIFY_DEADLINE`).
  - An absent scope folder is a bounded observation, not proof of absence.
- **Winner semantics are unchanged.** The game-Data rows take part in every filename, ancestor, file/folder and identical-byte check. Differing bytes between a mod and the game Data refuse (`MATERIALIZE_OVERLAP_REFUSED`); identical bytes give `IDENTICAL` and the mod's row wins (the game-Data row stays listed as a provider); no precedence between them is ever inferred. The existing case-spelling refusals are **not** relaxed or normalized: a game folder spelled `Meshes` against a mod's `meshes` refuses (`case-spelling-collision`), which real installations may hit.
- **Receipt v2.**
  - Adds `mode: game-data-provider.v2` and a `game_data` block: `view: LOOSE_FILESYSTEM_ONLY`, `packed_resources: PACKED_RESOURCES_NOT_READ`, `rights: UNKNOWN_RIGHTS`, `native_invocation: REFUSED_IF_ANY_EXTERNAL_ROW`, `accepted`, `authorizes_generation` and `authorizes_redistribution` all `false`, the bound source (INI sha256, size and file id, game root, `Data`, the folder chain and ids, the executable presence), the scope, the observed scope roots, the walk counts, the entry/hash totals, a listing digest (every directory and file with size and file id) and an inventory digest, an `observation_sha256` and `external_rows` (rows that have any game-Data provider, shadowed or byte-identical ones included).
  - Its identity binds the mode and the observation, so a changed INI byte, folder, file id or file gives a **new** identity; an existing root is never upgraded, repaired or replaced, and a v1 root is never read as v2 or the reverse (`GENERATION_SOURCE_NOT_MATERIALIZED`/`GENERATION_SOURCE_INVALID`).
  - Replay rebuilds the whole receipt from a fresh INI read and full walk and compares it field by field.
  - Before `PUBLISH` the INI, the folder chain, the scope roots and the whole listing are compared once more (metadata only).
- **Gaps (all kept, plus):** `GAME_DATA_LOOSE_VIEW_NOT_USVFS_VIEW`, `PACKED_RESOURCES_NOT_READ`, `ENGINE_ARCHIVE_INI_PRIORITY_NOT_MODELLED`, `PANDORA_API_READS_UNVERIFIED`, `GAME_DATA_PROVENANCE_NOT_ESTABLISHED` (a `gamePath` is not a vanilla or Bethesda claim) and `GAME_DATA_OBSERVATION_BOUNDED_NOT_COMPLETE`; `EXTERNAL_PROVIDER_RIGHTS_UNKNOWN` as well whenever `external_rows` is not zero.
- **Rights.** No rights class exists for these files and none is granted. The feature only inspects and copies into the toolkit-owned private root. The native stage refuses (`NEEDS_HUMAN`, before any clone or invocation) as soon as **any** provider row is neither `mod` nor `archive`, even a shadowed or byte-identical one, whatever a review says; archive members need their receipt mod's modification rights, not a new rights claim; an empty inspected scope passes the existing stages with the unchanged review requirements.
- **Rollback and ownership.** Only the toolkit's own output is ever rolled back or deleted; the game folder is read only, its handles are never ownership-ledger entries and nothing is written, locked or moved there.
- **Built-in Pandora codes.** The existing source-derived refusal of a Nemesis code equal to a built-in code of the pinned recipe (`GENERATION_CODE_BUILTIN_COLLISION`: the engine's `DistinctBy(Code)` would silently drop the later mod) applies to game-Data rows like any other, and a `Pandora_Engine` path is still refused as an unsupported format at the context stage. This is a finding of the pinned source, not a generator change.

`prepare-generation-context`, `run-generation-context` and `package-generation-output` take the same explicit `--game-data-provider` and must repeat it; the choice is never inferred. The launcher freezes it per run (see [the launcher page](NEW-MODLIST-LAUNCHER.md)). All of this is new, **unqualified** source: no test, build or live read has been run, and nothing here resolves the missing Pandora API source, MO2/USVFS merging, engine archive/INI precedence, the real disk contents or the external-file rights question.

## Optional packed inputs (`--packed-inputs`), source-only, unqualified

This is an explicit opt-in, never inferred from an archive or a receipt. `materialize-trial-inputs --packed-inputs [--max-packed-mib 256]` models **top-level trial-mod `.bsa` files only**, using `skyrim-se-archive-precedence.v1` and the hash-bound BSA v104/v105 reader in `localization_binary.py`. It is **source-only, untested and runtime-unqualified**. No tests, build, live read or runtime qualification is claimed for this slice.

Without `--packed-inputs`, the existing paths, container refusals and v1/v2 receipt formats remain unchanged (tool hashes still change with source bytes). `--max-packed-mib` without the flag refuses; with it the default is 256, range 1–4096 MiB. It bounds **decoded winning-member bytes per pass**, separately for projection 1, staging and projection 2; check-only and replay each have one projection pass. It is not a whole-invocation decoding allowance. The hash budget remains invocation-wide.

### What is read and what can win

- The nested audit is still run **without `--container-layer`**, with the same exception mapping and destination guards.
  - Its existing capture mode supplies the verified inventories in actual profile order, active plugins and the snapshot bytes of `Skyrim.ini` / `SkyrimCustom.ini`; no extra audit is run to obtain them.
  - Under the flag only, the gate accepts `container_layer` of `NOT_APPLICABLE` or `NOT_ANALYSED` and the non-error code `AUDIT_CONTAINERS_NOT_PARSED`.
  - Generation-input blockers are accepted only under this flag when the exact integer counts satisfy `other_blocker_count == 0`, `container_blocker_count` equals the number of receipt-mod top-level `.bsa` diagnostics (case-insensitive suffix, counted mods only, never game Data), and `blocker_count == container_blocker_count + other_blocker_count`.
  - Every listed blocker must be an exact member of that receipt-derived set, with no duplicates.
  - The audit displays at most `AUDIT_SHOWN` (100) blockers; a truncated list is allowed because the counts cover all blockers, not just the display.
  - Missing or ill-typed counts or `truncated_lists`, nested `.bsa`, `.ba2`, any excess container count, and unrelated, altered or duplicate listed blockers refuse with `MATERIALIZE_GENERATION_BLOCKER`.
  - `truncated_lists` is display metadata only, validated as above; no additional blocker string is allowed.
  - Every other gate stays closed.
  - Packed model/index/extraction reads start only after that gate passes; the audit itself still verifies installed archive bytes as ordinary inventory files.
- Top-level trial-mod `.bsa` files are counted in `excluded_counts.containers`, not copied as files. Nested `.bsa`, every `.ba2`, and containers encountered in the game-Data scope still refuse. Base-game, CC and DLC archives are not inventoried as packed providers. Game Data stays `LOOSE_FILESYSTEM_ONLY` / `PACKED_RESOURCES_NOT_READ`.
- The model uses the audited mod order, plugin load order, `BASE_MASTERS`, snapshot `[Archive]` INI lists and ancestry-checked `audit_open_verified` handles.
  - Every archive registered by the model is rehashed against its audited inventory digest before the model result is used.
  - Its assumptions and own gap lists remain in the receipt: members in archives it does not index (`NOT_LOADED`, `SHADOWED`, etc.) are **not inspected**.
  - Packed keys classified as `exclude` are not counted.
  - A reported packed key classified as `refuse` refuses with `MATERIALIZE_SCOPE_REFUSED` and the same loose-scope reason, even if it loses or has an unresolved model outcome.
  - The first 20 diagnostic keys use original member spelling (with `/`) when recovered from digest-bound member indexes.
  - For each sampled key the first archive provider by mod id/path supplies that spelling; the additional index/full-digest reads are charged to the invocation hash budget, without decoding refused payloads.
  - As the sole exception to the cumulative-budget rule below, `MATERIALIZE_LIMIT` during this spelling-only lookup stops the diagnostics and falls back to canonical keys for the entire sample, retaining `MATERIALIZE_SCOPE_REFUSED`.
  - An observed changed archive still takes precedence as `MATERIALIZE_SOURCE_CHANGED`; it is never hidden by the spelling fallback.
- `PACKED_SINGLE` / `PACKED_OVERRIDE` supply archive winners. `LOOSE_OVER_PACKED` must match the loose projection winner's kind, mod and normalized source path exactly; its loose outcome stays unchanged and archive providers are appended. Other outcomes, including `UNRESOLVED_*` and `AMBIGUOUS_SAME_PLUGIN`, refuse as `MATERIALIZE_PACKED_UNRESOLVED`, naming the key. Incomplete `[Archive]` INI lists leave packed-only keys `UNRESOLVED_LOAD_ORDER`, so they refuse rather than guessing defaults; an already resolved loose-over-packed winner still follows the model's loose rule.
- The model's own allowance/entry bounds, unreadable INIs, a truncated key listing, `UNSUPPORTED_CONTAINER` or `ARCHIVE_NAME_CLASH` refuse as `MATERIALIZE_PACKED_UNRESOLVED`. Cumulative budget exhaustion is `MATERIALIZE_LIMIT`; observed changes, `late`/`INVALIDATED`, missing extracted members and unreadable or changed audited sources are `MATERIALIZE_SOURCE_CHANGED`. Codec decode/name/format errors are packed-unresolved, with archive/member context. Plain `ValueError`, `KeyError`, `IndexError` or `struct.error` from the scan, prefix, extraction or member-callback path map to `MATERIALIZE_SOURCE_CHANGED`, naming the archive and member/batch. No diagnostic winner is promoted.
- If a key has any packed provider and any game-Data loose provider, it refuses as `MATERIALIZE_PACKED_UNRESOLVED`. The model does not include game Data in its loose view; no engine precedence for that combination is claimed.

### Bound extraction, spelling and staging

For each archive holding a winner, a charged metadata-only scan maps canonical keys to codec member keys. Duplicate canonical keys, a member-count disagreement with the model or a missing winning key refuse. After **every** digest-bound extraction batch, the returned archive must match the scan's version, flags and **whole ordered member list** (count, exact path spelling, stored size, compression and offset); the decoded dictionary must contain exactly the requested keys. A disagreement is `MATERIALIZE_SOURCE_CHANGED`. Destination/member spelling is taken only after the member's own batch passes this check.

Both the original member path and the destination pass `ni_member` at projection time and immediately before the exclusive destination open. Packed destinations adopt ancestor spellings already established by loose destinations, otherwise keeping their member spelling; `winner.member` always keeps the original archive spelling with `/`. Case/ancestor and file/folder collisions apply to the **written winners together**, including packed-versus-packed and empty loose folders; losing packed providers are listed but never spelling-checked. The existing 259-UTF-16-unit managed-path bound applies after the merge.

Extraction is grouped by archive, canonical-key sorted and deterministically packed into batches of at most **4096 members and 512 MiB**.
- A member with more than the codec's **16 MiB stored-byte limit** refuses before any batch.
- Uncompressed members reserve their stored size (an upper bound when an embedded name is removed).
- Compressed members reserve the original-size prefix: with `ARCHIVE_EMBED_NAMES`, read the charged one-byte name length `n`, require `1 + n + 4 <= stored`, then read the charged four-byte prefix at `offset + 1 + n`; otherwise read it at `offset`.
- Zero or more than `TABLE_LIMIT` (16 MiB) refuses.
- The bound decoded length must equal that compressed reservation.
- Packing charges `max(stored, reservation)` per member, and every batch gets a fresh explicit `Budget(4096, 512 MiB)`.
- Before each extraction call, the sum of that batch's decoded reservations must fit the remaining per-pass `--max-packed-mib`, otherwise `MATERIALIZE_LIMIT` refuses before decoding.
- Actual decoded bytes are still checked and charged after the bound extraction.

Projection retains only decoded size/SHA256, not decoded bytes across archives.
- Staging uses the same extractor, then a member writer with copy/hash and free-space checks, path checks, exclusive creation, immediate ownership registration, bounded writes, flush/fsync and destination identity/size plus written-byte SHA256 checks.
- It never sends an archive winner to the loose source resolver.
- Packed decoded bytes count toward projected bytes, file count, inventory, `--max-copy-mib`, space reservation and the writer's copy/hash budgets.
- Projection 2 reruns the model and extraction; its entire projection, **including `packed_inputs`**, must equal projection 1.
- Tree verification, publication, replay and rollback ownership remain unchanged.

**Read and memory cost:**
- per extraction pass and winning archive, the full-read cost is the **number of batches of the deterministic packing** (at least `max(ceil(total reservation / 512 MiB), ceil(members / 4096))`) full archive reads, plus index/prefix reads and one rehash.
- There are three extraction passes for a new executed materialization.
- In projection passes the rehash is the model's registered-archive recheck; staging performs its own.
- In addition, each model run performs its own full archive indexing reads, each extraction batch rereads metadata, the two unchanged audits have their own inventory-reading budgets, and decoded hashes/copies/output verification consume materializer budget.
- Size `--max-hash-mib` for all of these materializer reads, not just output bytes.
- `TM_PACKED_COMPARE = 0` disables ordinary comparisons, but zero-stored members may still be enqueued by the model and trigger extra full reads that exhaust the budget as `MATERIALIZE_LIMIT`.

Normal peak batch payload memory is approximately stored spans **<= 512 MiB** plus decoded bytes **<= 512 MiB**, in addition to metadata. A hostile change between prefix observation and digest-bound extraction that returns to the exact audited digest can temporarily cause decoding up to `4096 × 16 MiB` before the post-check rejects it; source exclusivity is not established.

### Receipt, identity and downstream boundary

- **v3:** `modops.trial-winning-inputs.v3` without game Data; `mode: ["packed-inputs.v1"]`.
- **v4:** `modops.trial-winning-inputs.v4` with the explicit game-Data option; `mode: ["game-data-provider.v2", "packed-inputs.v1"]`. The game-Data block, gaps and unknown-rights rule remain.
- Even a flagged run with no archives produces v3/v4, with an empty archive list. Every provider/winner has `kind`: `mod`, `archive`, or (v4 only) `game-data`. An archive winner records mod id/folder, archive path/size/SHA256, original member spelling, integer mod-priority `rank` and the model's separate `load_rank`. Archive provider rows identify the canonical `member_key`. Packed entry size/SHA256 describes **decoded** bytes and carries the model id and packed outcome.
- `packed_inputs` records the model; `model_qualified`, `runtime_ready`, `accepted`, `authorizes_generation` all false; assumptions, reported `ini_lists`, external INI archives and model gaps; archive folder/path/bytes/SHA256/state; packed and loose-over-packed entry counts; both module SHA256s; `max_packed_mib`; each INI's SHA256 or `absent`; the fixed model allowance **4 TiB**, comparison allowance **0**, entry cap **200000**, and batch byte/member caps. Budget-dependent model status, comparison fields, notes and `counts.not_compared_reasons` are not retained.
- Identity binds this block and the explicit mode/schema, including option values, INI hashes, archive digests, module hashes and constants. Replay reruns the model/extraction and reconstructs the complete receipt for strict typed comparison. A v1/v2 identity is never read as v3/v4 or upgraded, nor the reverse.
- `scope.refused` retains `.ba2`, nested `.bsa` and game-Data scope containers; top-level trial-mod `.bsa` is listed as modelled. `CONTAINERS_REFUSED_NOT_ANALYSED` is replaced by `PACKED_INPUTS_MODELLED_UNQUALIFIED`, `BASE_GAME_ARCHIVES_NOT_INVENTORIED`, `ENGINE_ARCHIVE_INI_PRIORITY_MODELLED_NOT_VERIFIED`, `GENERATOR_PACKED_READ_SEMANTICS_UNVERIFIED` and the model's own gaps, appended without duplicates in stable order only in the packed branch. Extracting engine-input members into loose files is **not** proof that the live generator would read them that way.

**The three generation commands now accept v3/v4 only with repeated explicit options:**
- `prepare-generation-context`, `run-generation-context` and `package-generation-output` must each repeat `--packed-inputs [--max-packed-mib N]`, and `--game-data-provider` for v4.
- The generation guard normalizes an omitted packed limit to 256 before forwarding and packaging; the effective value must equal the materialization's value because it is part of the identity.
- A different limit normally gives `GENERATION_SOURCE_NOT_MATERIALIZED`.
- Cross-mode sources are **refused, never accepted**: normally `GENERATION_SOURCE_NOT_MATERIALIZED` or nested `GENERATION_SOURCE_REFUSED:*`; `GENERATION_SOURCE_INVALID` remains the defensive receipt-shape check.
- No flag-absent pre-check or implicit upgrade is added.

Every `gx_source` call reruns materializer replay and re-decodes the packed winners within the same per-pass `--max-packed-mib`: preparation, execution, packaging twice when publishing, and each native admission/recheck `observe`. Budget for these repeated reads; a prior receipt or decode is not a cache. Generation bindings add `packed_inputs_sha256` using `tm_inventory_sha` on the complete receipt block, and retain the exact mode list. Archive providers, including losing providers beside loose winners, require the same receipt-bound catalogue modification rights as `mod` providers. Game-Data and all other provider kinds still stop native execution.

Earlier M1-byte v3/v4 receipts (none exist outside tests) no longer replay under these bytes: packed gap deduplication changes the reconstructed receipt and toolkit self-digests change with the edit.
- There is no migration or repair of old identities.
- D1 also changes `generation_inputs` in both modes: display truncation moves to `truncated_lists` and semantic collision counts cover the full loose-overlap set.
- `tm_source_binding` copies that whole section into the bound projection, so source-binding bytes change as well as toolkit self-digests (`materializer_sha256`, `materializer.sha256`, `modops_sha256`, `producers`) and the identities/bindings derived from them.
- Byte-identical receipts across these tool versions are not promised.

**The launcher now offers a default-off packed-input option (M3: source-only, unbuilt and untested).**
- It freezes `materializer_packed_inputs: true` before the first stage, uses launcher run schema v6, accepts materializer receipts v3/v4 only with that choice and repeats `--packed-inputs` at every generation/native step (default 256 MiB, no limit override).
- Off leaves the key absent and the existing launcher v1–v5 behavior unchanged.
- The standalone native card has its own explicit v3/v4-root checkbox for every action except provision; v4 also requires its game-Data box, and the root's effective limit must be 256 MiB.
- Nothing is inferred, upgraded or engine-verified; see [launcher wiring](NEW-MODLIST-LAUNCHER.md#optional-materializer-packed-inputs-runtime-unqualified).
- This source grants no generation, runtime, acceptance or redistribution authority, and native execution remains gated by the empty host admission registry.
- See [generation execution](GENERATION-EXECUTION.md#opt-in-packed-sources-v3v4-source-only) for the acceptance matrix and retained context gaps.

## Generation context (`prepare-generation-context`, phase A: files only)

`python tools/modops.py prepare-generation-context` builds, from the committed private [Pandora payload](TOOL-PROVISIONING.md) and the committed, replay-verified materialized inputs above, **one fresh, run-owned context** in a new marked folder: a verified 1:1 copy of the pinned payload (`run\app`, plus one authored `Settings.json`), a `run\game` folder holding a 0-byte `SkyrimSE.exe` stub and a fresh copy of the inputs literally named `Data`, a seeded `run\output\Pandora_Engine\ActiveMods.json`, and empty `cwd`, `temp`, `home\local`, `home\roaming` and `bundle` folders.
- **Nothing is executed**: no payload program, .NET host, compiler, probe, generator, MO2, game or network.
- The launcher has source-only preparation wiring, including the explicit packed-input option above; delivery through a built installed launcher is not claimed.

```powershell
python tools/modops.py --report gx.json prepare-generation-context --target-mo2 <MO2> --receipt <MO2>\modops\new-installs\<id>\receipt.json --materialized-root <the out-root of materialize-trial-inputs> --pandora-root <ensure-pandora root> --gen-root <new private folder> [--plan p.json] [--candidates c.json] [--execute] [--deadline-s 1800] [--max-files 200000] [--audit-max-files 2000000] [--max-hash-mib 1048576] [--max-copy-mib 16384] [--min-free-mib 4096] [--packed-inputs [--max-packed-mib N]]
```

Without `--execute` it is a read-only check: a context that exists is replayed completely (nothing written, exit 0), an absent one exits 0 with report status `SKIPPED`. Exit 0 READY/created/check, 1 refused or drifted (`GENERATION_CONTEXT_DRIFT`, never repaired), 5 an unknown, locked, retained or interrupted state (nothing is deleted, resumed or repaired).

- **Honest scope.**
  - `generation_ready`, `runtime_ready`, `accepted`, `authorizes_generation`, `executed` and `published_into_trial` are `false` in every receipt (`context_complete` says only that the folder exists and verified).
  - The `Data` copy is the lexical projection above, **not GameData**; base-game, template, container, precedence and Pandora-format closure stay gaps (`PROJECTION_DATA_NOT_GAMEDATA`, `BASE_GAME_CLOSURE_NOT_QUALIFIED`, `SYNTHETIC_OR_UNCATALOGUED_TRIAL`, `PANDORA_FORMAT_MODS_UNSUPPORTED`, `ENVIRONMENT_CONTRACT_SNAPSHOT_NOT_APPLIED` and the tool gaps).
  - No production catalogue exists, so only synthetic trials can reach this command.
  - A materialized inventory with a `Pandora_Engine` path, a container destination, a folder without `info.ini`, a short-name path or more than 4096 Pandora codes is refused before anything is created.
  - Packed winners are extracted loose files, never container destinations.
- **A0 pins (read only, no shipped-binary claim).** The authored `Settings.json` is exactly `{"app": {}, "games": {"SkyrimSE": {"gameDataPath": <run\game\Data>, "outputPath": <run\output>}}}` (camelCase, indent 2, UTF-8, LF, final newline) and the stub name is `SkyrimSE.exe`; both come from eight blob-verified source files whose git blob SHA-1 and SHA-256 are pinned in `GX_A0_PINS` (digest `b0d10ac1...dc12d68`). `ActiveMods.json` uses the MO2 generator's byte form (indent 2, CRLF) with every code active.
- **Environment and argument contract (snapshot only).** The receipt records the exact future argv tokens and the closed child-environment contract (system keys by name, run-owned folders, two constants; every other key dropped) as data with digests. Nothing is applied; the later native phase owns, observes and re-decides it. A changed pin gives a new identity.
- **Identity.** `gid` is 12 hex digits over the tool receipt and executable digests, the materializer receipt digest and `mid`, the recipe digest and the SHA-256 of `modops.py`; an old root is never reused or repaired under a new identity. The receipt holds no absolute path (`Settings.json` does, so its digest is per attempt).
- **Ownership.** `<gen-root>\SKYRIM-MODOPS-GENERATION` (exact marker), `.gen.lock`, `.state\<gid>\context.json` and `.state\<gid>\a<8hex>\{journal.jsonl,run\}`. The root is adopted only when absent or empty and unmarked. The marker, `.state`, the context folder, the attempt folder and its journal are durable; everything below `run\` is created with its identity registered in a cleanup ledger **before** anything is created below it or any byte is written (`gx_mkdir_owned`, `gx_write_owned`, `gx_copy_bounded`; a registration that fails leaves an uncertain artifact that is retained, never a rollback pass). At most 8 attempt folders exist per identity.
- **Volume proof in three stages.**
  - (1) Before anything is created: the existing ancestry of `--gen-root` (the root itself when it exists) is a pinned chain of plain folders on a local NTFS volume; nothing absent is inspected.
  - (2) After ledgered creation and before any payload copy: every real context directory (root, `.state`, context and attempt folders, `run` and each required root) is a plain folder of this attempt on the pinned volume, and the pinned ancestry is unchanged.
  - (3) At final verification: the same again, plus the full alias proof of the **copy** (canonical paths, distinct file ids, every alternate 8.3 name resolving to its own entry); a proof of the source never stands in for it.
  - `Data` is verified by the generic rule, which already refuses `~digit` names.
- **Exact byte budget.**
  - One shared content budget is charged before each read and never replenished: `H2 = 2T + 2S + Z + A + I` (payload copy and verify, inputs copy and verify, authored `Settings.json` and `ActiveMods.json`, one read of each `info.ini`).
  - It must equal the bytes actually spent, per phase, or the build fails before the receipt; a budget one byte short, a copy budget below `T+S` or a free-space reserve (`T+S` plus the later bundle and output caps plus `--min-free-mib`) refuse **before anything is created**.
  - Metadata reads use a separate 4 MiB budget.
  - The `info.ini` reader is bounded (64 KiB), strict (invalid UTF-8 or NUL refused, never replaced) and reads each file once, then requires its inventory size and SHA-256.
- **Journal and receipt windows.**
  - `BEGIN`, `STAGED`, `CONTEXT_VERIFIED`, `CONTEXT_COMMITTED`; terminals `ROLLED_BACK` (legal only right after `BEGIN` or `STAGED`) and `RETAINED`.
  - Before `CONTEXT_VERIFIED` (the receipt opener) a failure removes only identity-proved entries of this attempt; anything foreign keeps the attempt `RETAINED` (exit 5).
  - From the opener on nothing is ever deleted: a failure appends, best effort, `RETAINED{CONTEXT_COMMIT_UNCERTAIN}`.
  - A valid receipt bound by a journal that ends at `CONTEXT_VERIFIED` is observed as READY with `journal_tail: COMMITTED_EVENT_MISSING` and **zero writes**; only a library prerequisite of the later run phase (`gx_close_context`, not reachable from the command line) may, under the exclusive lock, re-verify the receipt and the exact tree and append the missing event.
  - A `RETAINED` event is terminal even beside a valid receipt (reported as `RETAINED` with receipt validity as a separate fact): no later event is legal, and a torn, oversize, linked or unbound `context.json` is unknown state, kept as it is.
  - Events of the later run phase are not interpreted here and read as unknown state.
- **Protection.** `--gen-root`, `--report` and any output root of the other commands may not lie inside a folder holding the new marker (one more probe in the shared ancestry guard and one more check of the global `--report`); `--gen-root` may not overlap, in either direction and by every spelling, the target, its game folder, the configured MO2 and game folders, the saves and formal-saves folders, the materialized inputs, the tool root or any input file. The target MO2, the tool root and the materialized inputs are read only. No qualified helper is changed.
- **Not built here** (separate, separately reviewed phases): the native runner and its environment parameter, the verdict, protection snapshots, derived receipts and publication (whose read-budget reservation correction is recorded in the plan), real-volume qualification of this phase and any use of a real catalogue.

Tests: `tests/test_modops_generation.py` (synthetic only: an invented payload and invented inputs, plus the real planner, installer and materializer over invented archives for the command tests); it also pins the byte-identity of every qualified helper.

## Not covered yet

Official tool provisioning beyond the private [Pandora archive](TOOL-PROVISIONING.md) (which is only provisioned, never run; the generation-context command above copies it, binds its receipt and still runs nothing), the derived-output (generation) stage and its receipts, publication of derived output into a trial, and a real reviewed catalogue. The launcher now has source-only, unbuilt and untested materialization and generation-context wiring; that is not runtime qualification.

Tests: `tests/test_modops_materialize.py` builds every trial with the real planner, acquirer and installer from invented archives in a temporary folder, including the adversarial cases above; none reads or writes a real MO2 instance, game, profile or save.
