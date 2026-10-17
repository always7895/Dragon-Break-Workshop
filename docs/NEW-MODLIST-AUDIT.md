# New trial audit (`audit-new-trial`)

`python tools/modops.py audit-new-trial` is a **read-only** consumer of one trial that [`install-new-modlist`](NEW-MODLIST-INSTALL.md) published. It reads the install receipt and its journal, the installed bytes and the trial profile as it is now, and it lists where the trial's mods overlap as loose files, by the profile's actual MO2 priority. It writes only its report.

**Working-copy extension (unverified):** optional `--admission` can recognize explicitly reviewed generated translation-table intent. It is bounded to the exact installed provider bytes and current winner, not a general conflict waiver. See [generated-artifact admission](GENERATED-ARTIFACT-ADMISSION.md). No tests or runtime results qualify this addition yet.

It does **not** change anything. It takes no lock, extracts nothing, installs, generates, launches, promotes and cleans nothing. Its report says `accepted: false`, `runtime_ready: false` and `authorizes_write: false` in every case. Its report is evidence for later stages (conflict review, generators, zh-TW, runtime QA, promotion), never permission to act.

**No production catalogue exists.** Every trial in `tests/test_modops_newaudit.py` is installed by the real planner, acquirer and installer from invented synthetic archives in a temporary folder.

```powershell
python tools/modops.py --report audit.json audit-new-trial --target-mo2 <MO2> --receipt <MO2>\modops\new-installs\<id>\receipt.json [--plan plan.json] [--candidates candidates.json] [--max-files 2000000] [--max-hash-mib 1048576] [--record-overrides]
```

| Exit | Meaning |
|---|---|
| 0 | PASS: the receipt, its journal, every installed byte and the trial profile agree, no loose-file overlap needs a person, and every conflict layer the audit cannot analyse is proven not to apply. Still not a conflict-resolution, runtime or acceptance PASS |
| 3 | NEEDS_HUMAN: integrity holds, but something needs a decision: differing loose-file overlaps, BSA/BA2 archives or two or more plugins (record semantics remain unanalysed; optional raw override chains are diagnostic only), a rewritten `meta.ini`, files in `overwrite`, an unknown profile entry, and similar. `human_actions` lists each kind once with its count |
| 1 | FAIL: an input, the receipt, its journal, an installed byte, the profile or the plugin order is not what the receipt says, cannot be read, or changed during the audit |

The audit never exits 5: it rolls nothing back.

## Why a separate reader

`install-new-modlist` replays only for its own build. Its plan binds the SHA256 of `modops.py`, so any later tool edit makes the plan stale and the installer refuses it, which is intended and stays unchanged. Later stages still need to read a trial that an older build installed. The audit does not run the planner again or execute any archived code. It checks the receipt's own shape, its journal binding and the installed bytes directly.

- The receipt's `installer.sha256` is kept as **provenance** (`producer`). It is a claim of the receipt, not authentication.
- The audit records its own SHA256 separately (`auditor`) and says whether the two builds match.
- A later build can audit an old receipt. The same later build still refuses to replay that install (`INSTALL_PLAN_STALE`); a test proves both with a copied, edited `modops.py`.

## Inputs and where they may be

- `--target-mo2` and `--receipt` are required. The receipt must be exactly `<target>/modops/new-installs/<id>/receipt.json`, compared after resolution. `<id>` is 12 lowercase hex digits. `mods`, `profiles`, `modops`, `modops/new-installs` and `<id>` must be plain folders (no link or reparse point). A receipt anywhere else is never read (`AUDIT_RECEIPT_LOCATION`). The audit reads only this instance's computed paths and the optional inputs below.
- `--plan` and `--candidates` are optional. Each is read strictly (planner rules: UTF-8 without BOM, one JSON value, no duplicate keys, 16 MiB). Its **exact bytes and SHA256** must be the ones the receipt binds (`receipt.plan`, `receipt.inputs.candidates`). Otherwise it is refused (`AUDIT_PLAN_OTHER`, `AUDIT_CANDIDATES_OTHER`), and nothing of it is used.
  - Neither is ever solved again.
  - Only the fields the checks need are read, each with its own strict shape.
  - Without them, the report lists the checks that did not happen (`PLAN_MAPPING_NOT_CROSS_CHECKED`, `CANDIDATE_DECLARATIONS_NOT_CHECKED`). Nothing is inferred for an input that was not given.
- `--max-files` bounds the folder entries each reading inspects. `--max-hash-mib` bounds every byte the audit reads from a file, in both readings together (`AUDIT_LIMIT`). An out-of-range value is refused before anything is read.
  - Charged: the receipt, every attempt journal, `--plan` and `--candidates`, every profile file, every installed file, the SKSE DLLs and plugin headers read again for facts, a rewritten `meta.ini` read again for its identity, and `ModOrganizer.ini`. The one uncharged read is the auditor's own `modops.py`, hashed for provenance.
  - A read is charged at the size inspected just before it, and refused without opening the file when that would exceed the budget. A 2 MiB `archives.txt` with `--max-hash-mib 1` is never opened.
  - The read itself is bounded to that size. It uses one handle that must be the inspected file object and must keep that size. A file that grows, shrinks or is replaced while it is read is `AUDIT_SNAPSHOT_CHANGED` and is never read past its size.
  - The first reading stops at `AUDIT_LIMIT`. A second reading that would exceed the budget cannot confirm the first, so it fails the audit with `AUDIT_LIMIT` and invalidates what it could not confirm (see step 10).
  - Plugin facts are parsed from one bounded read of the full plugin file. That read is charged at the verified file size, and its SHA256 must still match the inventory. A file that grows between inspection and reading is never read past the charged size and fails closed.

**Source-only, untested ancestry hardening:**
- Hardened reads and inspections are limited to: content digests; `meta.ini`; SKSE/plugin facts; generation metadata; record projection reads and rereads; inline-plugin proof reads; container-layer reads (`audit_open_verified`); the profile folder, files and `saves` tree (names, sizes and times only for saves); `overwrite`; `ModOrganizer.ini`; `mods`/`profiles` listings; and second-reading rechecks of the items above (mod trees, record plugins, BSA/BA2 containers, generation metadata, profile, overwrite, `ModOrganizer.ini`, listings).
- For these accesses, the audit re-checks the applicable chain from the target MO2 folder, including `mods`/`profiles`, the recorded mod/profile folder identity and folders below it where applicable, refusing link/reparse ancestry observed at access time.
- The receipt, state folder and supplied inputs (`--plan`, `--candidates`, admission files) and the loose-intent recheck are re-read without this chain check.
- Installed-byte readers in `artifact_intake` / `admission_continuation` were not part of this change.
- The target MO2 folder is the trust anchor; its own ancestors are out of scope.
- These path-based checks are not race-free.

## Report destination

The report is checked before any input is read and before a report writer exists. The rules and code are shared with `install-new-modlist` (`ni_report_guard`); only the error prefix differs (`AUDIT_OUTPUT_*`).

- It must be an ordinary spelling in one namespace, the implicit roots included.
- It must be a `.json` file that is none of the inputs (receipt, plan, candidates) and no link or hard-linked file.
- It must be outside the target, its game folder, the configured MO2 instance and game, the game's `My Games` folder and the formal saves baseline folder.
  - Containment is checked for every one of these roots, whether or not it holds a marker file. Each root is compared as written (normalized) and resolved.
  - Three spellings of the report are compared: its normalized logical path, its resolved path, and every logical ancestor, each as written and resolved.
  - So a junction below a protected folder that points outward never removes that folder's boundary, and neither does an alias spelling above it, such as an 8.3 short name.
- It must also be outside any folder whose supplied **or** resolved ancestry holds an acquisition cache marker, an MO2 instance (`ModOrganizer.ini`, or `mods` and `profiles`) or `SkyrimSE.exe`. The resolved form of each logical ancestor is probed too.
- A probe that cannot be inspected (access denied) is unknown, not absent, and refuses the report. Protected-game-root discovery reads `ModOrganizer.ini` through a bounded read charged to `--max-hash-mib` before inspecting the receipt; if discovery cannot safely complete, the report writer is not enabled. This holds even when the receipt is malformed.

A refused report is never written. After the guard, refusals of the receipt or inputs are written into the report with structured codes, never as a traceback.

## What is checked, in order

1. **Receipt.** It must be a plain file with one name, at most 256 MiB, strict JSON, and a `modops.new-modlist-install.v1` document (`AUDIT_RECEIPT_UNSUPPORTED` otherwise). Its bytes must be the installer's exact serialization. Every field is checked with exact key sets and types (`AUDIT_RECEIPT_INVALID`):
   - `stage: install`, `status: COMPLETE`, and `runtime_ready` and `accepted` exactly `false`;
   - an owner-reviewed catalogue;
   - the installation id recomputed from the plan SHA256, the trial label and this target, equal to its folder;
   - every mod folder and the profile name recomputed (`<name> -nm-<id>`, `<trial> -nm-<id>`);
   - dependencies (`after`) only on earlier mods;
   - the MO2 priority, which is the install order reversed;
   - a load order that is exactly the plugins;
   - inventories: sorted, plain relative Windows paths (no `..`, streams, device names or case twins), with every parent folder listed.
2. **Profile, first snapshot.** The trial profile must be the plain folder the receipt published (its folder id): no link or reparse point, and not another folder with the same contents (`AUDIT_PROFILE_REPLACED`). This is checked before the folder is listed, again after listing and again after its files are read, in both readings. A link there is never listed or followed. Its top level is read once, without following anything. Files are kept as their bytes (at most 64 MiB each), `saves` by name, size and time, other folders by their presence.
3. **State and journal.** The state folder is read by the audit's own journal reader. It is stricter than the installer's replay reader, which is unchanged:
   - one JSON object per line, UTF-8, with no duplicate key, no NaN or Infinity and no empty line;
   - `BEGIN` first and only first, for this installation and attempt;
   - every event with exactly the fields install-new-modlist writes, with their types and SHA256 digests;
   - `PUBLISH` only for this installation's folder names;
   - `RECOVERED` only directly after `BEGIN`, naming another attempt folder of this installation (`attempt-<time>-<hex>`, never a path) with the SHA256 of that attempt's journal and the list of removed folders.

   Anything else is `AUDIT_STATE_INVALID`. A last line without its newline (a crash while writing it) is dropped, as the installer drops it, and reported (`AUDIT_JOURNAL_TORN`).
   - No attempt of this installation may be unresolved (`AUDIT_ATTEMPT_UNRESOLVED`). An attempt counts as resolved when its journal ends with `COMMITTED` or `ROLLED_BACK`, when it is the receipt's attempt, or when a `RECOVERED` record names it together with the exact SHA256 of its journal as present now.
   - A `RECOVERED` record whose attempt is present with other journal bytes, or with none, refuses the audit (`AUDIT_STATE_INVALID`). One whose attempt is not in the state folder proves nothing and is reported (`AUDIT_RECOVERY_UNREFERENCED`). The report lists every journal's SHA256 and which attempt recovered which (`state`).
   - The receipt's attempt journal must be exactly: `BEGIN` for this plan, manifest, installer build, profile and folders; `RECOVERED` records only; one `PUBLISH`/`PUBLISHED` pair per folder in install order and the profile last, each with the receipt's folder id and inventory; `VERIFIED` with the receipt's SHA256; then `COMMITTED` with it, or nothing, which is the commit point interrupted, reported as `AUDIT_COMMIT_UNRECORDED`.
   - Any other shape is `AUDIT_JOURNAL_MISMATCH` or `AUDIT_RECEIPT_UNBOUND`.
   - Unknown entries in the state folder are reported and never read or adopted.
4. **Optional original inputs** (see above). The plan must agree with the receipt on its id, status, planner build, input bindings, catalogue, gaps, install order, every install input (name, version, archive, SHA256, FOMOD answers, dependencies), dependency edges and selections (`AUDIT_PLAN_MISMATCH`).
5. **Installed bytes.** Every mod folder is checked in full. Anything below is `AUDIT_ASSET_*` or `AUDIT_FOLDER_REPLACED`, content integrity FAIL:
   - it must be the published folder object;
   - it must hold exactly the receipt's folders and files, with no link, reparse point or hard link;
   - every byte is hashed.
   - A folder or file that cannot be inspected or read is `AUDIT_ASSET_UNREADABLE`: inaccessible is never absent.
6. **Profile against the receipt.** See the next section.
7. **Facts derived again from the bytes.**
   - Plugin headers and SKSE loader verdicts are derived again by this auditor. If they differ from what the receipt recorded, the difference is reported (`AUDIT_FACTS_DIFFER`) and the auditor's facts are used.
   - SKSE DLL and plugin facts are derived from bounded reads of the files, and those bytes must still have the inventory's SHA256. A file changed since verification (even with the same size and time) is not judged; it is `AUDIT_SNAPSHOT_CHANGED`, content integrity FAIL.
   - A DLL SKSE would refuse, or an unreadable plugin header, fails (`AUDIT_SKSE_REJECT`, `AUDIT_PLUGIN_MALFORMED`).
   - **The active plugin set against the auditor's own discovery**, before any dependency or order check. Every plugin found in the installed bytes must be active in `plugins.txt` (`AUDIT_PLUGIN_NOT_ACTIVE`). Every active non-base plugin must be one of them (`AUDIT_PLUGIN_NOT_INSTALLED`). This holds whatever the receipt lists: a receipt and journal forged to leave a plugin out cannot make that installed plugin inactive and pass, even with the bound originals.
   - Against the active order: one mod per plugin name, no base master replacement, and every master a base master or a trial plugin of the same mod or one of its plan dependencies, active before its dependent. A master-flagged plugin may not need a non-master.
   - With the bound originals: declared `skse_plugins` and plugin counts (plan), and declared SKSE plugins, variant families and declared conflicts (candidates) against what is installed (`AUDIT_DECLARATION_MISMATCH`, `AUDIT_DECLARED_CONFLICT`).
   - With `--record-overrides`, bounded full-plugin reads (charged to the same hash budget and checked against inventory SHA256) parse records from uniquely receipt-known active trial plugins in actual profile order. Game/CCC/external plugin files and BSA/BA2 contents are not parsed. Each plugin is limited to 128 MiB, each decompressed record to 64 MiB and total decoded record payload to 256 MiB. A shared 250,000-occurrence budget is checked before allocating record/group headers or subrecord entries. Size/count limits and unsupported or malformed records stop the projection diagnostically; they are not silently skipped.
   - Chains group by canonical origin plugin plus 24-bit object ID, resolving on-disk FormID high-byte indices through each file's TES4 MAST list (not runtime FE/light indices).
     - The report gives provider plugin/mod, digest, record type, full flags and deleted flag, raw differing subrecord signatures and last observed trial provider; flag and type differences are named in `raw_differing_fields` as `record_flags` and `record_type`; changed subrecord ordering is `subrecord_order`.
     - They are diagnostic only.
     - It does not disclose field values.
     - At most 2,000 chains are returned; `chain_count`, `returned_chain_count` and `truncated` make coverage explicit.
     - Ordered raw subrecord occurrences are compared; embedded FormIDs/string IDs are not normalized, and byte differences do not establish semantic conflict.
   - The projection status is `RAW_CHAINS_ONLY`; it never makes `record_layer` PASS or broadens audit acceptance. `AUDIT_RECORD_SEMANTICS_NOT_ANALYSED` remains a NEEDS_HUMAN action. Origins outside the receipt-known active trial, including base-game/CCC/external files, are explicit gaps. This does not name a complete game winner, establish compatibility or CTD cause, validate a patch, or establish runtime readiness.
8. **Loose-file layer** (below).
9. **The rest of the instance.**
   - Files in `overwrite` sit above every mod in MO2 (`AUDIT_OVERWRITE_ACTIVE`, with how many cover a trial file).
   - `ModOrganizer.ini` settings that move `mods`, `profiles` or `overwrite` elsewhere are reported (`AUDIT_MO2_PATHS_CUSTOM`).
   - Folders that carry this installation's suffix without a receipt record are listed by name only and never adopted (`AUDIT_FOREIGN_SUFFIX`).
10. **Second reading.** Everything the verdict rests on is read again, charged again, and must match the first reading:
    - the profile, with its folder id checked first;
    - every verified mod folder: the same plain folder object, names, sizes and times; any separately parsed record plugin is also re-read and re-hashed against its first inventory-verified digest;
    - the receipt;
    - the state folder: its id, every entry name, every attempt folder's id, and the SHA256 of every attempt journal, or its absence. An attempt that appears, a journal that appears, and a changed journal of another attempt are all changes;
    - the optional `--plan` and `--candidates`;
    - `overwrite`: absent, not inspectable, not a plain folder, or its id and every file's size and time. A folder or file that appears is a change;
    - `ModOrganizer.ini`: absent, not inspectable, or its SHA256;
    - the names in `mods` and `profiles`.

    Anything that changed, or cannot be read again, fails the audit (`AUDIT_SNAPSHOT_CHANGED`; `AUDIT_LIMIT` when the budget ran out) and invalidates what rests on it. Nothing stays `PASS` under an overall `FAIL`:

    | What changed | Set to FAIL | Set to `INVALIDATED` (unless already FAIL, not evaluated or not supplied) |
    |---|---|---|
    | receipt, journals, state folder, `--plan`, `--candidates` | `input_integrity` | `content_integrity`, `profile`, `plugin_order`, `loose_layer`, `container_layer`, `record_layer`, `plan_mapping`, `candidate_declarations`, any `record_overrides` projection and any `container_layer` report |
    | a mod folder, or a file changed after verification | `content_integrity` | `plugin_order`, `loose_layer`, `container_layer`, `record_layer`, `plan_mapping`, `candidate_declarations`, any `record_overrides` projection and any `container_layer` report |
    | `ModOrganizer.ini` | none | `content_integrity`, `profile`, `plugin_order`, `loose_layer`, `container_layer`, `record_layer` and any `record_overrides` projection and any `container_layer` report |
    | the profile | `profile` | `plugin_order`, `loose_layer`, `record_layer` and any `record_overrides` projection or `container_layer` report; `container_layer` only where `--container-layer` was given |
    | `overwrite` | none | `loose_layer`, any `record_overrides` projection or `container_layer` report; `container_layer` only where `--container-layer` was given |
    | the `mods` or `profiles` listing | none | none (the overall result is still FAIL) |

    The first observations stay in the report as diagnostics only. `invalidated` names what changed and the statuses before invalidation, and the gaps add `OBSERVATIONS_INVALIDATED`.

    This detects a change made while the audit runs. It is not a guarantee against a hostile process that restores sizes and times, or changes the namespace between two reads.

## The profile is observed mutable state

MO2 rewrites profile lists when it opens a profile. The audit accepts only MO2's own well-defined rewrites:

- **Accepted.** In `modlist.txt`: comments, a byte order mark, CRLF or LF line endings, `-` entries for other mods (disabled, including separators), and `*` entries for the base DLC (`DLC: Dawnguard`, `DLC: HearthFires`, `DLC: Dragonborn`). In `plugins.txt`: inactive entries for other plugins and base masters. In `loadorder.txt`: other entries around the trial's plugins.
- **Refused (FAIL).**
  - A mod or plugin enabled that the receipt did not install (`AUDIT_PROFILE_EXTRA_ACTIVE`).
  - A trial mod or plugin no longer enabled.
  - Another mod priority, or another plugin order in `plugins.txt` or `loadorder.txt`: order is compared, not only the set.
  - A duplicate or malformed entry.
  - A missing list.
  - `settings.ini` without `LocalSaves=true` and `LocalSettings=true`: the trial would use the global saves or INI files (`AUDIT_PROFILE_NOT_LOCAL`).
  - A link or hard-linked file in the profile.
- **Needs a person.** Other `*` (unmanaged) entries: game Data content outside the trial, which is not inventoried. Any file or folder that neither MO2 nor the installer keeps in a profile: it is not read or trusted.
- **Reported only.**
  - Profile INI files: seeded ones as unchanged or changed; others as created after install, because MO2 makes them from the global ones. Their values are not qualified (`PROFILE_INI_UNQUALIFIED`).
  - The number of QA saves. Saves are never read.

## `meta.ini`: no blanket exemption

MO2 may rewrite a mod's `meta.ini`. The audit never treats a changed `meta.ini` as unchanged, and it never ignores new files.

- **Identity lost (FAIL).** A rewritten `meta.ini` must still carry this installation's identity keys exactly: `[modops] newModlistInstall` and `candidate`, and `[General] archiveSha256` (a double-quoted value counts). Otherwise the folder's ownership is no longer provable (`AUDIT_META_IDENTITY_LOST`).
- **Identity kept (needs a person).** Content integrity becomes `METADATA_REWRITTEN` (`AUDIT_META_REWRITTEN`, `METADATA_REWRITE_UNQUALIFIED`). Every other byte is verified, but no reviewed rule qualifies what MO2 changed.
- **Any other file** added, missing or changed in a mod folder fails the audit.

A later stage can close this gap in one of two ways:

- a reviewed allowlist of the `meta.ini` keys MO2 writes, with their exact forms;
- a new receipt-bound record of the rewritten file.

Either way, the rule applies only to `meta.ini` and never to asset files. The installer's replay stays strict: an opened trial still reports drift there, and the installer's rules are not relaxed for the audit.

## Loose-file layer

Every file of every verified mod except the root `meta.ini`, which MO2 keeps out of the virtual Data folder, is placed by the profile's actual priority, highest first. Every path that more than one mod provides is listed with every provider, its bytes and SHA256, the winner, and a class (`skse-dll`, `skse-config`, `script`, `native`, `plugin`, `container`, `interface`, `meshes`, `textures`, `sound`, `music`, `seq`, `strings`, `config`, `other`). Paths compare as NTFS does (case-insensitive by Windows' own table).

- **`IDENTICAL`**: every provider has the same bytes. It is redundant at the loose layer and needs nothing.
- **`DIFFERS`**: different bytes without exact reviewed intent. It needs a person (`AUDIT_LOOSE_DIFFERS`). Filename/type/order alone never permits an override.
- **`REVIEWED_GENERATED_TABLE`**: only an explicitly supplied generated loose-table intent matched every installed provider's identity/size/digest and the actual winner. Raw differences remain in `differing`; `reviewed_differing` separately counts recognized intent. Missing/stale/unobserved policy entries refuse the audit. This does not apply to records, scripts, DLLs, containers or file/folder clashes.
- **`FILE_FOLDER_CLASH`**: a file in one mod and a folder of the same name in another. It needs a person.

Each overlap records its ordering evidence: whether the winner depends on the loser in the plan, the reverse, or neither (`undeclared`). **A dependency is evidence, not permission.** A mod that depends on another and wins by priority is not thereby allowed to replace its bytes. This holds above all for scripts, SKSE DLLs and SKSE configuration, where order says nothing about safety. The optional generated-table policy is explicit and byte/provider-bound; a catalogue-only review supplies no such permission. Other policies remain unimplemented.

## Container layer (optional, source-only, runtime-unqualified model)

`--container-layer` adds a packed-archive (BSA) precedence report to the same audit; `--max-container-compare-mib` (default 256) bounds the decoded bytes reserved per comparison batch. The launcher's audit step passes `--container-layer`. `tools/container_layer.py` is data-only and standard-library-only: every input (the ranked verified mods, the profile's INI snapshot bytes, the openers, the budget callbacks, the codec module) is injected by the audit. It reads no path of its own, writes nothing and runs nothing.

The report is a **model, never an observation**: `model` is `skyrim-se-archive-precedence.v1`, `model_qualified`, `runtime_ready` and `accepted` are always false, and it lists the assumptions it rests on.

- **A0** one canonical key (the key the loose layer uses) for loose inventory paths and archive member paths.
- **A1** a non-clashing loose file shadows packed members at that key; a key at or below a loose `FILE_FOLDER_CLASH` - taken from the complete inventories and directory lists, never from truncated entries - leaves its packed members unresolved.
- **A2** an archive file is a loose file: the archive the game could open is the loose winner of that name by actual MO2 priority, lower providers are `SHADOWED_ARCHIVE_FILE`, and an archive name at or below a loose clash is `ARCHIVE_NAME_CLASH`.
- **A3** plugin association (`<stem>.bsa`, `<stem> - Textures.bsa`) is mapped over every active plugin before any decision: exactly one active trial plugin is `LOADED` with its load rank, more than one is `MULTI_ASSOCIATED`, two archives of one plugin providing one key are `AMBIGUOUS_SAME_PLUGIN`, and a later trial plugin's member over an earlier one is `PACKED_OVERRIDE`.
- **A4** the three `[Archive]` lists (`sResourceArchiveList`, `sResourceArchiveList2`, `sArchiveToLoadInMemoryList`) are parsed strictly from the current profile snapshot, `SkyrimCustom.ini` over `Skyrim.ini`, the `[Archive]` section is found by its case-insensitive name (two sections that differ only by case refuse the audit), and only an option declared in that section itself counts - ConfigParser's special `[DEFAULT]` inheritance is disabled, so a literal `[DEFAULT]` section is an ordinary section and a key declared only there is absent from `[Archive]`; a named receipt archive is `INI_LISTED`; if any key is absent `ini_lists` is `INCOMPLETE`, every indexed archive carries `INI_DEFAULTS_UNKNOWN` and its keys stay unresolved (the plugin-rank result appears only as a `diagnostic_winner`, never as an outcome).
- **A5** base-game, Creation Club, DLC and game-Data content is never inventoried; winners are among receipt-known providers only.
- **A6** no archive is excluded because a plugin is absent from `plugins.txt`: anything not `LOADED`, `INI_LISTED` or `MULTI_ASSOCIATED` is `POTENTIALLY_LOADED` and indexed. The only positive exclusion is a Data-subfolder archive that no INI key names while the INI lists are complete: `NOT_LOADED_BY_MODEL`, reported as a gap.
- **A7** `.ba2` archives and format refusals are `UNSUPPORTED_CONTAINER`; their member keys are never listed.
- **A8** one deterministic primary state per archive (`UNSUPPORTED_CONTAINER` > `ARCHIVE_NAME_CLASH` > `SHADOWED_ARCHIVE_FILE` > `INI_LISTED` > `MULTI_ASSOCIATED` > `POTENTIALLY_LOADED` > `LOADED` > `NOT_LOADED_BY_MODEL`) and one per key (`UNRESOLVED_LOOSE_CLASH` > `LOOSE_OVER_PACKED` > `UNRESOLVED_INI_LISTED` > `UNRESOLVED_LOAD_ORDER` > `AMBIGUOUS_SAME_PLUGIN` > `PACKED_OVERRIDE` > `PACKED_SINGLE`), each with its complete reason set: every applicable fact is collected first and the first state or outcome in that order whose condition holds is the reported one. `counts` are per primary outcome, per reason, per archive state and per not-compared reason; where more than one provider exists the entry carries a comparison of `IDENTICAL`, `DIFFERS` or `NOT_COMPARED` and, for every packed provider of that key with no decoded digest, its reason (`BUDGET`, `RESERVATION`, `MEMBER_TOO_LARGE`, `MEMBER_MALFORMED:<code>`, or `NOT_SELECTED` when the 4,096-member cap stopped the selection).

`statuses.container_layer` takes `NOT_APPLICABLE`, `NOT_ANALYSED` or `INVALIDATED`, or the layer's own result `NO_COLLISION`, `IDENTICAL_COLLISIONS_ONLY` or `NEEDS_HUMAN`.

Bounds: 512 MiB of archive metadata over all archives, 2,000,000 members retained over all archives, at most one codec index in flight, every byte charged to `--max-hash-mib` (each pass charges its own header pre-read and the codec's own header read), at most 4,096 packed members selected for comparison, and each batch's decoded reservation kept under `--max-container-compare-mib` (a member that does not fit even an empty batch is never enqueued: it is `NOT_COMPARED` with reason `RESERVATION`). Listed entries use the audit's existing 20,000-key cap, with `listed_all` and a truncation warning.

The failure classes stay apart.
- An **observed change** (a size that differs while the file is read, a short read before the verified size, an open or read failure, or the codec's `ARCHIVE_CHANGED`) is content drift: it enters the second-reading drift of step 10, so the audit invalidates the layers as usual and the layer is `INVALIDATED`; the detail of a codec error names the phase and the codec code (`PRE-DIGEST ARCHIVE_MISSING: ...`).
- A **structural** format refusal is `UNSUPPORTED_CONTAINER` - including an archive shorter than its 36-byte header, which is never read - or in a comparison batch of an already-indexed archive `NOT_COMPARED` with `MEMBER_MALFORMED:<code>`.
- An exhausted bound or an unparseable profile INI is `NOT_ANALYSED`, with nothing partial reported as analysed.
- Every archive the layer indexed is re-read and re-hashed in the second reading through the same verified no-link opener the layer reads with: the target MO2 folder and its `mods` folder are both checked to be plain folders and the mod folder must be one folder directly inside that `mods` folder; the mod folder must still be the same plain folder object, every folder below it a plain folder, and the file a plain file of exactly the verified size and the same object.
- The checked chain is the MO2 folder, its `mods` folder, the mod folder, every folder below it and the leaf: a link or reparse point anywhere on it - including a junction above the mod folder - is refused, never followed.

**The verdict gate is unchanged.** Whenever containers exist and `--container-layer` is given, `AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED` is always a human note, so an audit with containers stays NEEDS_HUMAN exactly as before. Without the flag the output is what it was (`NOT_ANALYSED`, `AUDIT_CONTAINERS_NOT_PARSED`). With no container the layer is `NOT_APPLICABLE`; with a profile or plugin order that is not PASS it is `NOT_ANALYSED` and receipt order is never substituted.

Gaps that stay open: base-game/CC/DLC archives are not inventoried, INI defaults outside the profile are unknown, the order within one plugin's archives and of unresolved archives is not modelled, and nothing here is runtime-qualified.

## Statuses and what they do not claim

The `audit` section of the report keeps these apart:

| Status | Values |
|---|---|
| `input_integrity` | `PASS`, `FAIL` (receipt, journal, state, optional inputs, also when any of them changed during the audit) |
| `content_integrity` | `PASS`, `METADATA_REWRITTEN`, `FAIL`, `NOT_EVALUATED`, `INVALIDATED` |
| `profile` | `PASS`, `NEEDS_HUMAN`, `FAIL`, `NOT_EVALUATED`, `INVALIDATED` |
| `plugin_order` | `PASS`, `FAIL`, `NOT_EVALUATED`, `INVALIDATED` |
| `loose_layer` | `NO_OVERLAP`, `IDENTICAL_OVERLAPS_ONLY`, `REVIEWED_GENERATED_OVERLAPS`, `NEEDS_HUMAN`, `NOT_EVALUATED` (not evaluated when any content check failed), `INVALIDATED` |
| `container_layer` | `NOT_APPLICABLE` (the verified inventories hold no `.bsa`/`.ba2`), `NOT_ANALYSED` (they do and `--container-layer` is absent, or the actual profile/plugin order is not qualified, a bound was exhausted or a profile INI is unreadable), `NO_COLLISION`, `IDENTICAL_COLLISIONS_ONLY` or `NEEDS_HUMAN` (with `--container-layer`; never a runtime verdict; the audit stays NEEDS_HUMAN whenever containers exist), `INVALIDATED` (only where `--container-layer` was given: profile or `overwrite` drift never changes this status without the flag) |
| `record_layer` | `NOT_APPLICABLE` (at most one trial plugin), `NOT_ANALYSED` (record semantics remain unanalysed, even when raw diagnostics are enabled), `INVALIDATED` |
| `plan_mapping`, `candidate_declarations` | `CHECKED`, `NOT_SUPPLIED`, `INVALIDATED` |
| `global_conflict_analysis` | always `INCOMPLETE` |
| `runtime` | always `NOT_QUALIFIED` |

`INVALIDATED` means that something the verdict rests on changed, or could not be read again, during the audit (step 10). The earlier verdict is kept only under `invalidated.statuses_before`, and it may not be relied on.

With `--record-overrides`, `record_overrides.status` is `RAW_CHAINS_ONLY`, `NOT_ANALYSED`, or `INVALIDATED`; it never changes audit acceptance. Profile, content, input, MO2.ini or overwrite drift invalidates the projection. `result` is `PASS`, `NEEDS_HUMAN`, `FAIL`, or `STOPPED` when a refusal ended the audit early. The section also holds the receipt and journal binding, producer and auditor builds, per-mod file counts and `meta.ini` state, the profile observation, the active plugin order, every overlap (up to 20,000, with counts over all of them), archives found and the instance observations.

The gaps always include `RUNTIME_NOT_QUALIFIED`, `CONFLICT_RESOLUTION_NOT_PERFORMED`, `GAME_DATA_NOT_INVENTORIED` (the game's own Data folder is the lowest layer and is not read), `RECEIPT_NOT_AUTHENTICATED` and `HASH_IS_NOT_AUTHENTICITY`. Where they apply, they also include `CONTAINERS_NOT_PARSED`, `RECORDS_NOT_ANALYSED`, `SCRIPT_SEMANTICS_NOT_ANALYSED`, `NATIVE_BEHAVIOUR_NOT_ANALYSED`, the two optional-input gaps, `METADATA_REWRITE_UNQUALIFIED`, `PROFILE_INI_UNQUALIFIED` and `PROFILE_INI_NOT_SEEDED`. An unanalysed layer is never read as "last one wins"; it blocks any claim about that layer.

### `generation_inputs` diagnostics

`generation_inputs` remains `status: NOT_READY`, `verification: UNVERIFIED`, with no generation authority. Its `blockers` list contains at most `AUDIT_SHOWN` (100) sorted, unique diagnostics. Counts are exact over the full receipt-bound inventories, computed before display truncation:

- `container_blocker_count`: diagnostics of the exact form `container input unresolved: <folder>/<rel>; archive contents are not inventoried as loose generator inputs`, for every `.bsa` or `.ba2`, including nested paths.
- `other_blocker_count`: all remaining semantic blockers, including metadata, duplicate codes, collisions and native patch directories.
- `blocker_count`: total, equal to `container_blocker_count + other_blocker_count`.
- `truncated_lists`: sorted labels of lists exceeding `AUDIT_SHOWN`: `candidate`, `collision`, `directory`, `discovery`, `duplicate code`. The five displayed lists remain capped at 100; each associated count stays exact. Display truncation alone is not a blocker.

Collision diagnostics use the complete internal set of unreviewed `DIFFERS` and `FILE_FOLDER_CLASH` keys, not the loose layer's capped `entries`. That internal set is never serialized in the report. Every key touching a generator candidate (equal, ancestor or descendant) contributes its per-item semantic blocker, including candidates outside the materialized roots and overlaps beyond `AUDIT_OVERLAPS`. There is no separate loose-listing-truncation blocker. Reviewed generated overlaps remain excluded from this set; no new overlap permission is granted. `status` and `readiness` remain `NOT_READY`.

The opt-in [packed materializer gate](TRIAL-WINNING-INPUTS.md#optional-packed-inputs---packed-inputs-source-only-unqualified) requires exact integer counts, zero `other_blocker_count`, and a `container_blocker_count` equal to the receipt-mod top-level `.bsa` set size (never game Data).
- The total must equal their sum; every listed blocker must exactly match that set, without duplicates.
- It does not require the truncated display to be complete.
- Nested `.bsa`, `.ba2`, excess containers and unrelated blockers still refuse.
- Without `--packed-inputs`, all three counts must be zero and the blocker list empty.
- Both modes require the counts and a well-typed, sorted, unique `truncated_lists` containing only the five labels above; missing or malformed fields refuse.
- More than 100 collision-free candidates or valid discovery directories alone does not block either mode.

## Threat limits

- **Local forgery.** The receipt and journal are files inside the instance. Someone with write access who changes both consistently (a receipt and journal digests that agree) passes the binding checks. The audit still catches such a forgery where something independent contradicts it:
  - the installed bytes, including the folder ids and inventories the journal recorded;
  - plugin headers against the receipt's dependencies (a forged dependency list fails `AUDIT_MASTER_UNDECLARED`);
  - the bound original `--plan` or `--candidates`. For example, forged FOMOD answers fail `AUDIT_PLAN_MISMATCH` once the plan is given.

  Without those, a self-consistent forgery of fields that nothing else derives (FOMOD answers, for example) is not detected. The SHA256 values bind bytes, not authorship.
- **Concurrent writers.** The two readings detect changes made during the audit. They cannot rule out a hostile process that restores sizes and times of mod files, or swaps folders or files in the moment between a check and a read. Close MO2 and every tool before auditing.
  - The receipt, journals, profile files, `ModOrganizer.ini` and the originals are compared by their bytes, and folder objects by their ids.
  - Installed files are compared by size and time after their one hashing pass. SKSE DLLs are also bound to their verified bytes when their facts are derived.
- **No authentication.** The strict journal reader refuses malformed, duplicated or misplaced records. It proves no authorship: SHA256 binds bytes, and a local writer can still write a consistent journal (see Local forgery).
- **Coverage.** Packaged archives, plugin records, script semantics, SKSE behaviour, the game's own Data folder and anything at runtime are outside this audit.

## Not covered yet

- BA2 contents, base-game/CC/DLC archives and a runtime-qualified archive precedence (the optional container layer indexes receipt-known BSA v104/v105 archives under an unqualified model only), record-level semantic conflict analysis, and reviewed overlap policies beyond the exact generated-table path.
- Trial-scoped generator and translation outputs, a fresh-list orchestrator, runtime QA and promotion. The first building block towards generator inputs is [`materialize-trial-inputs`](TRIAL-WINNING-INPUTS.md), a private, receipt-bound copy of the winning loose behavior inputs of an audited trial; it is not generation readiness.
- The launcher's [New modlist page](NEW-MODLIST-LAUNCHER.md) runs this audit with `--record-overrides` after a successful fresh-trial installation, and displays the real result without claiming semantic or runtime acceptance.
