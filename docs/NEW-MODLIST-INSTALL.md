# New modlist install (`install-new-modlist`)

`python tools/modops.py install-new-modlist` consumes a `COMPLETE` [acquisition](NEW-MODLIST-ACQUISITION.md) into **new** mod folders and a **new disposable trial profile** in the named MO2 instance. Never adopts/replaces existing folders/profiles, touches/copies saves, changes another profile or `ModOrganizer.ini`, runs generators, launches or syncs. Conflict analysis, generators, zh-TW, runtime QA and promotion remain separate; `COMPLETE` is not runtime-ready or accepted.

**No production catalogue exists.** `tests/test_modops_newinstall.py` uses synthetic candidates, archives, plugins and MO2 instances.

## S7 pure contracts (library, not CLI integration)

`tools/new_modlist.py` and `tools/modops_sort.py` implement the read-only S7
contract over bounded observations. They do not install, extract, inspect a live
instance, start a process, publish evidence, or authorize writes. The CLI behavior
documented below is unchanged by this library slice. Guarded S7 installation,
live ownership and deployed-view inspection are separate integration work.

- Supply the existing `modops.name_key` as `name_key`; the library does not replace
  NTFS name comparison with Python case folding. Tests use ASCII-only names.
- Supply exact independently validated sealed/current observations through
  `expected`, `sealed_rules`, `sealed_binding` and runner `current`. Passing a
  document as its own trusted observation does not establish provenance.
- Plugin lists (sorter plugin rows, runtime base sequence, plugin order and metadata,
  `Plugin[]` and the order's plugin names) accept up to `PLUGIN_ROWS_MAX = 8192`
  rows: a legal list holds 254 full plus 4096 light plugins and plugins.txt also
  lists disabled entries. This is a tool input bound, not an engine statement;
  every other list keeps its 4096 bound.
- `evidence` maps safe evidence-root-relative names to already bounded exact bytes.
  Reference size/SHA256, canonical JSON, closed keys/types and document self-hashes
  are checked in memory. The caller owns fresh no-follow reads, ancestry,
  single-link/plain-file checks, process sensors, resource accounting and guards.
- `sort_mod_priority` returns **highest-first** MO2 asset priority.
  `sort_plugin_order` returns **earliest-loaded-first** plugins. The graphs are
  independent: dependency/option rules govern assets; actual TES4 master edges,
  master flags and explicit plugin rules govern plugins. Base/CC nodes and their
  exact runtime sequence must be supplied. Missing/undeclared masters, replacement
  providers, cycles and unbound rules refuse. Category membership is not an input
  to either sorter. `verify_plugin_order` checks the exact deterministic result.
  The supplied runtime base sequence must itself respect the actual master edges
  between base/CC nodes; a contradiction refuses instead of silently reordering.
- Rules are closed `mod_after` or `plugin_after` records with exact endpoints and
  a source-kind/SHA256 basis, compared with the independently sealed projection.
  Pass each sorter its own rule set. Ready-node ties use runtime base order,
  selected-mod order, then the supplied canonical name.
- `build_category_map` resolves sealed feature labels against the qualified
  existing category-name/ID interpretation. Its code-owned taxonomy is:
  `interface` → User Interface; `weather` → Weather and Lighting;
  `sound` → Audio; `textures` → Models and Textures; `animation` → Animation;
  `combat` → Combat; `bugfix` → Bug Fixes; `utility` → Utilities.
  Unknown features or missing IDs refuse; there is no category-zero fallback.
  Membership is numerically sorted, with its lowest ID the deterministic primary.
  The exact `categories.dat` file identity/bytes are bound, never rewritten.
- `bind_fomod_answers` binds the strict evaluator's complete visible groups,
  explicit selections, XML/archive/runtime/environment digests and full selected
  source/destination mapping. It does not interpret XML or choose defaults.
  Every visible group must be explicitly represented; ambiguous/unknown
  predicates refuse. Supply the complete provenance-bound inert handoff;
  a selection refusal exposes it as `InstallError.handoff`, without writing it.
- `build_file_winner_map` covers single-provider paths as well as collisions,
  honors enablement and highest-first asset ranks, excludes mod-root `meta.ini`,
  and refuses file/folder clashes or nonempty overwrite. It does not resolve
  record conflicts or fabricate packed-archive precedence.
- Intent, journal, staged binding and receipt validators keep pre-write evidence
  distinct from post-stage identities. Receipt validation preserves
  `runtime_ready=false`, `accepted=false` and `NOT_ADMITTED_S7A`.
  Game/CC inventory equality includes archives and manifest bytes. An UNKNOWN or
  UNSUPPORTED archive row (every BA2 is UNSUPPORTED, never enabled or disabled by
  name) stays inventory evidence, but refuses NOT_QUALIFIED when its provider is a
  selected mod or an associated plugin is in the final plugin order.
  Journal validation also couples the evidence it can see (a stage write names the Intent work parent for `new_work_root` and otherwise a directory the journal created): the bound Intent and
  EntryReceipt, one lease pair that must be released before any resolving
  terminal, recovery proofs that name the open intent, the recoverer's own actor
  and the matching kind, exclusively created extraction roots, EXTRACTED listing
  equality, scratch ownership and TREE completion equal to its prebound plan.
  Closed documents also carry their semantic invariants (resolution/view,
  slot-release phases, tail snapshots, sorted category rows, highest-enabled
  winners). Every public validator turns a malformed observation into its closed
  refusal (`InstallError`/`SortError`), never a leaked low-level exception.
- `bind_extraction_listing` retains the existing extractor's parsed path, kind,
  size and CRC observations. ZIP integer CRCs retain their value. Only a zero-byte
  native FILE may map an absent/empty CRC to `00000000`; malformed nonempty CRCs
  always refuse. `validate_extraction_listing` distinguishes complete equality
  from the explicit aborted-extraction subset rule, including directory closure.
- Extraction and intent recovery validators require the original actor and
  process/job-end evidence. Partial FILE/TREE copies must match exact bound
  source prefixes; DIR tails never admit files, even plan-named files. Removal
  tails admit only exact remaining recorded identities/hashes. Lease/slot
  replacement refuses, and a vanished TREE root is not recoverable evidence.
  Path spellings with either separator compare equal under the supplied
  `name_key`. These validators do not perform cleanup or resume work.
- Runner admission adds current full-runner and three function pins to the
  original independently revalidated S5 admission/seal; it never replaces S5.
  Production requires a Windows-qualified runner contract and its fixture Ref.
  Synthetic observations establish no Windows or runtime qualification.
- The pure pending gate validates literal absence, qualified-clear and
  target-free-acquire observations. It rejects serialized `OWN_OPERATION`:
  only the integrating live invocation can possess that capability. A qualified
  ledger binding fixes its anchor at `<target>/modops/s7`, and an absence witness
  must lie on the literal `modops/s7` or `modops/s5a-qualification.json` chain.
  Pending-temp validation binds complete original bytes, creator, identity, the
  embedded EntryReceipt to its Intent and the gap-free
  PREPARED/remove-intent/removed chain; it never deletes a temporary.

No result from these libraries establishes a successful S7 install or a resolved
pending operation. Live sensor freshness, guarded mutation, full S5/S5a admission,
ViewReceipt verification and the runtime/acceptance gates remain mandatory.

### S5a B2 qualification and staging interlocks

Before any acquisition network or cache write, and before any new modlist
installation or trial dispatch:
- A matching, current S5a `QUALIFIED` sidecar receipt must exist, proving both
  successful synthetic SKSE staging/rollback and live qualified VFS probe
  execution (`vfs_status=QUALIFIED`, NXM-1 single-close verified, exact profile
  lists and unchanged protected roots).
- `require_no_pending_rollback` is enforced at run startup, ownership handoffs,
  acquisition dispatches, and trial launch boundaries. An unsettled staging
  ledger entry (`STAGED_AWAITING_ROLLBACK` or `ROLLBACK_DEFERRED`) blocks all new
  acquisition, staging, and launch across instances sharing that game root.



```powershell
# check (the default): nothing is extracted or written except the report
python tools/modops.py --report install-check.json install-new-modlist --manifest acquisition.json --plan plan.json --candidates candidates.json --request request.json --hardware hardware.json --target-mo2 <MO2> --trial "<label>"
# install
python tools/modops.py --report install-report.json install-new-modlist ... --execute [--ini-file <Skyrim.ini> ...] [--max-extract-mib 65536] [--max-files 200000] [--max-ratio 1000] [--deadline-s 1800] [--min-free-mib 4096]
```

| Exit | Meaning |
|---|---|
| 0 | `--execute`: the install stage is `COMPLETE` and its bytes are verified, or an earlier install of the same trial is verified unchanged (a no-op that writes nothing). Check mode: `SKIPPED`, nothing extracted or written |
| 3 | NEEDS_HUMAN: the plan is `BLOCKED` |
| 1 | FAIL: a refused input, path or archive, a FOMOD or plugin check, a changed target, drift from an earlier install. Nothing of this attempt stays published |
| 5 | ROLLBACK_FAILED: something that cannot be proven to be this installation's own bytes is in the way (an earlier interrupted attempt's changed or unreadable leftover, a published folder that changed, became unreadable or cannot be inspected before it could be taken back, a destination that cannot be inspected, a `receipt.json` that cannot be proven to be this attempt's at the commit point, an unreadable, invalid, unbound or tampered journal or receipt, a `receipt.json` that is not a JSON object). It is kept and never deleted; a person inspects it |

## What must hold before any write

Everything below is read-only and happens before the first write to the target, in check mode too:

- **Plan.**
  - Its install order and install input ids and names must be strings before anything uses them (`INSTALL_PLAN_TAMPERED` otherwise).
  - It is read strictly and recomputed from the current candidate, request and hardware bytes and the target (see below).
  - It must be byte-identical: `INSTALL_PLAN_STALE`, `INSTALL_PLAN_TAMPERED`, `INSTALL_PLAN_BLOCKED` and `INSTALL_PLAN_INCOMPLETE` work as in acquisition.
  - The plan must have been made with `plan-new-modlist --target-mo2 <this instance>` (`INSTALL_PLAN_NO_TARGET` otherwise).
  - The plan binds the target only by its mod folder count and name collisions, not by path.
  - `--target-mo2` names the instance explicitly, and the installation identity binds its resolved path.
- **Tool bytes.** The plan binds the SHA256 of `modops.py`, so a new tool build makes every earlier plan and manifest stale. Make the plan again and rerun `acquire-new-modlist --execute`: it takes every archive from the verified cache without a request and writes a new manifest. Old plans are never accepted.
- **Manifest** (`modops.new-modlist-acquisition.v1`). It must be `COMPLETE` for exactly this plan (id, bytes, SHA256), with the same input bindings, acquirer build and catalogue, exactly the acquirer's fields, and every item `ACQUIRED` with the plan's id, name, version, archive, SHA256, trust and route. `install_inputs` must be exactly the plan's with their cache paths. Otherwise it is refused (`INSTALL_MANIFEST_*`). Manifest text never authorizes anything by itself: each archive path is computed from the cache root, the expected SHA256 and the file name.
- **Cache and archives.** The cache root must be canonical and carry the acquirer's marker, no folder on the way may be a link, and each archive must be a plain single-name file of the manifest's size whose SHA256 is the plan's. Nothing is downloaded again. Archives are hashed again right before and right after they are unpacked, and they stay in the cache.
- **Synthetic catalogue.** A `synthetic` catalogue can be checked, never installed (`INSTALL_CATALOGUE_SYNTHETIC`).
- **Target.** `--target-mo2`, its `mods` and `profiles` folders, and any `modops` state folders must be plain folders (no link or reparse point). The cache and the instance must not overlap.

## Names, identity and what is written

- The installation id is the first 12 hex digits of SHA256 over the plan bytes, the exact `--trial` label and the target path. Each candidate goes to `mods/<candidate name> -nm-<id>`, and the trial profile is `profiles/<label> -nm-<id>`. `--trial` is 1 to 40 letters, digits, spaces, dots, dashes or underscores, starting and ending with a letter or digit.
- A destination that exists is never adopted or replaced (`INSTALL_DESTINATION_EXISTS`). The only exceptions are folders this installation provably made: its receipt, or an interrupted attempt's journal, recorded them, and their bytes still match.
- **Absent means proven absent.** A path counts as absent only when looking it up (`lstat`) reports that it does not exist. When it cannot be inspected (access denied, for example), whether it exists and who made it is unknown. It is never skipped as absent. A destination with no record of this installation that cannot be inspected refuses the run before any write (`INSTALL_DESTINATION_UNKNOWN`, ROLLBACK_FAILED). One the installation recorded is unproven: recovery refuses (`INSTALL_RECOVERY_UNSAFE`) and rollback keeps it (`ROLLBACK_FAILED`), as described below.
- Another trial of the same plan is not possible once one is installed: its new folders change the target's folder count, so the plan is stale. The same applies to any unrelated folder added to `mods` later (`INSTALL_PLAN_STALE`). Make a new plan.
- **The trial profile** holds `modlist.txt` (first every other folder of `mods` as a disabled `-` line, in descending case-insensitive name order, so Mod Organizer has nothing to add at launch; then the new folders, later install order first, so dependents win; a folder name that cannot be listed, such as one starting with `+`, `-` or `*` or holding a control character, refuses the install with `INSTALL_MOD_FOLDER_UNLISTABLE` before any write), `plugins.txt` and `loadorder.txt` (the checked load order below), and `settings.ini` with `LocalSaves=true`, `LocalSettings=true` and `AutomaticArchiveInvalidation=false`.
  - It also gets an empty `saves` folder.
  - No list, INI or save is inherited from another profile.
  - `--ini-file` may seed only `Skyrim.ini`, `SkyrimPrefs.ini` and `SkyrimCustom.ini`: each a plain single-name file of at most 1 MiB, bound by SHA256 in the receipt.
  - Without them MO2 creates the local INI files from the global ones, with a warning, when it first opens the profile.
  - `ModOrganizer.ini` (and its `selected_profile`) is not changed.
- **State** lives in `modops/new-installs/<id>/`. Each attempt gets its own folder with `prestate.json` (the protection record below) and an append-only `journal.jsonl`. `receipt.json` is written once, never replaced. The instance-wide cooperative lock is `modops/new-installs/.install-new-modlist.lock`.

### S5a first-run inspection is a separate contract

The installer is unchanged. The [S5a inspector](TOOL-PROVISIONING.md#dedicated-instance-inspection-and-evidence-qualification-s5a)
accepts only a separately provisioned, marker-bound portable instance with the
complete existing dedicated-instance check. Its roots are the fixed existing
portable children, not custom `*_directory` settings or host defaults (controller
decision `DECISION-S5a-A-Q1.md`).

S5a's profile name is the installer's `<trial_id> -nm-<12 lowercase hex>` form,
using a separate `profile_name` schema definition. Its trial part must match
`trial_id`, pass Windows-component checks and be proved by the genuine current
installer receipt through unchanged P16. This is the correction authorized by
`DECISION-S5a-A-Q2.md`; both decisions are retained in the private
`auto-all-20261024/exec-s5a` evidence set. The generic run/trial/operation `id`
grammar does not change. An arbitrary existing profile, a plausible suffix, or
a second profile sharing this instance's mods is not proof of ownership or
isolation.

The inspector does not install, seed missing local INIs/lists, create a saves
directory or repair an existing instance. A successful read-only `inspect`
returns `NOT_QUALIFIED / INSPECTION_ONLY`, not runtime readiness. Complete
externally observed VFS and synthetic stage/restore evidence are separate
qualification prerequisites; neither installation nor inspection permits live
game-root staging.

## Install

In install order, each archive is unpacked into the attempt's private work folder.

- **Zip** uses Python's `zipfile`. Every entry is checked first: no encrypted entry; no link, device or reparse entry; and no unsafe or colliding path. Entry count, unpacked size, ratio and free space above `--min-free-mib` (twice the unpacked size) must fit. Files are created new, their bytes counted against the declared sizes and CRC-checked.
- **7z and rar** use 7-Zip (`MODOPS_7Z`, else Program Files) through the bounded runner that the subscription translators also use. It runs in a kill-on-close job with a hard deadline (`--deadline-s`), and a process tree that cannot be proven gone is an error.
  - First `7z l -slt -sccUTF-8 [-t7z] -- <archive>`. The type must be 7z for `.7z` and Rar/Rar5 for `.rar`. Entries with links, alternate streams, encryption, split or anti flags, or attributes other than plain Windows letters and a plain Unix file or folder mode are refused.
  - Then `7z x -y -bd -sccUTF-8 -sns- -snl- -t<type> -o<new folder> -- <archive>`.
  - The unpacked tree must be exactly the listed files with the listed sizes. Links, reparse points, hard links or unlisted files refuse it.
  - Only computed paths and fixed switches reach 7-Zip; nothing from a candidate is passed as a command or option.
- **Unsafe paths** are refused everywhere (archive entries, FOMOD sources and destinations). This covers absolute or drive paths, `..` and `.`, empty parts, colons (streams), reserved device names (`CON`, `COM1`, `CONOUT$`, …), trailing dots or spaces, control or wildcard characters, `~digit` short-name forms, two names that NTFS treats as one (case), and a name that is both a file and a folder.

The mod folder's content then follows the plan exactly:

- `install.fomod: none`: the archive must have no `fomod/ModuleConfig.xml`. The content is the one shallowest folder that looks like a Data folder (a known Data subfolder, or a plugin or archive at its top), or the archive root when none does. Two such folders at the same depth are ambiguous (`INSTALL_LAYOUT_AMBIGUOUS`), never guessed.
- `install.fomod: answers`: the archive must have exactly one shallowest FOMOD installer. The installer runs with only the plan's `install.choose`, each written exactly `Step / Group / Option` or `Step / Group / (none)`.
  - Every visible group needs its own answer; a SelectAll group may omit it. Required options must be named, NotUsable ones never. A single-choice group takes one answer, and `(none)` only fits SelectAny and SelectAtMostOne.
  - Every answer must be used by a visible group.
  - No rules-file preference, pattern, Required/Recommended default or profile plugin state decides anything.
    - Conditions on other files or plugins remain unmodelled.
    - An unknown option-type condition is harmless only when every declared alternative/default is exactly Optional or Recommended and the entire installer contains neither `conditionFlags` nor `flag`: both advisory types permit the same already fixed selection or omission.
    - Duplicate, nested or malformed type declarations cannot use this exception; restrictive or unknown alternatives still refuse even if unreachable.
    - Missing type/default elements or name attributes keep the parser's existing Optional meaning, but empty, whitespace or differently cased names do not.
    - Module dependencies, step visibility and conditional-file predicates remain unchanged: an unknown result still refuses, as do module dependencies that do not hold for the plan's runtime.
  - Also refused: DTDs or entities, `alwaysInstall`/`installIfUsable` files (XML Schema booleans: `true` or `1`, surrounding whitespace allowed, is unmodelled; `false`, `0` or no attribute is accepted; any other value is `INSTALL_FOMOD_INVALID`), a step order that differs from the document order, duplicate `Step / Group` labels, one step setting a flag to two values, and two different files of the highest priority for one destination.
- **Staging bound.** Before the first byte is copied, the expanded mapping (one unpacked file may go to many destinations) is bounded like an archive: its file count (with `meta.ini`) by `--max-files`, its bytes by `--max-extract-mib` and `--max-ratio` of the archive size, and its bytes must fit above the `--min-free-mib` reserve (`INSTALL_ARCHIVE_LIMIT`, `INSTALL_DISK_SPACE`).
- A root `meta.ini` in the archive is refused. The installer writes `meta.ini` itself: version, archive name and SHA256, installation id and candidate id.

The staged folder is then checked:

- **Inventory.** It is walked again and must equal what was copied.
- **SKSE DLLs.** `SKSE/Plugins/*.dll` must agree with the candidate's `skse.plugins`. A DLL that SKSE 2.3.1 would refuse on 1.7.104 (`REJECT`, `LEGACY_SE_ONLY`) refuses the install. `LOADS_UNVERIFIED` and unreadable DLLs are listed as gaps.
- **Plugins.** Root plugins must have readable TES4 headers. Their full and light counts may not exceed the plan's declared figures, and must equal them when the figures are `measured`.

Across all mods, before anything is published:

- A plugin name may come from one mod only. A mod that ships a base game master (`Skyrim.esm`, `Update.esm` or a DLC master, in any case) is refused (`INSTALL_BASE_MASTER_OVERRIDE`): replacing the game's own masters is not modelled here.
- Every master must be a base game master (`Skyrim.esm`, `Update.esm`, the three DLC) or an installed plugin of the same mod or of one of its plan dependencies (`INSTALL_MISSING_MASTER`, `INSTALL_MASTER_UNDECLARED`).
- A master-flagged plugin may not need a non-master (`INSTALL_MASTER_ORDER`), and masters may not form a cycle (`INSTALL_MASTER_CYCLE`).
- The load order is master-flagged plugins first, every master before its dependents, then install order.
- Final paths under `mods` must stay within 259 characters.

These plugin checks are header facts. They are not conflict analysis and not a runtime PASS.

## Transaction, rollback and recovery

- **Preflight under the lock.** `require_tools_closed()` first: no MO2, game, SKSE, Pandora, PGPatcher, xEdit, DynDOLOD or TexGen process. It is a process snapshot, not a guarantee. Then the exclusive lock file. A lock left by a killed run stays until a person removes it after checking that no run is active (`INSTALL_LOCKED`). The lock is cooperative: only `install-new-modlist` runs honour it. Other commands and tools are not excluded by it.
- **Recheck.** Under the lock, the target's folder names and the installation's state are read again. The protection record (`prestate.json`) is then taken: every other mod folder name, every other profile's top-level files by SHA256, everything below them (saves included) by name, size and time, `ModOrganizer.ini`, and the file ids of `mods` and `profiles`.
- **Publish.** Every mod folder and the profile are staged completely under the attempt folder first. Before publishing, the protection record and the parent folder ids must be unchanged (`INSTALL_TARGET_CHANGED`: nothing is published, and the other change is left alone). Each folder is then moved to its new name with a rename that never replaces (Windows `MoveFileExW` without replace), mods first, the profile last. A path that appeared meanwhile is kept (`INSTALL_DESTINATION_RACED`). Before each move the journal records the intent: name, folder file id and full file inventory with SHA256.
- **Verify and commit.** After publishing, every folder is compared with its staged inventory and folder id, plugin headers are read again, and the protection record is compared once more. The journal then records `VERIFIED` with the SHA256 of the one receipt that may be published, `receipt.json` is written once (a move that never replaces), and the journal records `COMMITTED` with the same SHA256.
- **The commit point** is the moment `receipt.json` holds those bytes. A failure or interruption after it (including one immediately after the rename, before `COMMITTED` is recorded) never takes anything back: the install stands, the run reports `INSTALL_COMMIT_UNRECORDED`, and the next run verifies the receipt through the journal's `VERIFIED` SHA256. When a failure leaves a `receipt.json` whose bytes cannot be proven to be this attempt's (other bytes, a link, unreadable), every published folder and the receipt are kept (`ROLLBACK_FAILED`).
- **Failure or interruption** before the commit point (Ctrl-C included) takes back only this attempt's folders.
  - Each one must still be exactly what was published (same folder id, same files and bytes, no link or hard link).
  - A file that cannot be read or hashed, or a published folder that cannot be inspected, makes that folder unproven: it is kept and recorded, the other folders are still checked and taken back, and the run ends `ROLLBACK_FAILED`.
  - It is moved into the attempt's `rollback` folder, out of MO2's view, checked once more, and deleted there.
  - Anything else is kept in place and the run ends `ROLLBACK_FAILED`.
  - The journal ends `ROLLED_BACK` or `ROLLBACK_FAILED`, and the failed attempt's folder stays as evidence.
- **A killed process** leaves an unresolved journal (and the lock).
  - The next `--execute` run takes back each folder the journal recorded, but only when its bytes and folder id still match.
  - It records `RECOVERED` with the old journal's SHA256 in its own journal, never rewriting the old one, and installs again.
  - Check mode reports `INSTALL_RECOVERY_PENDING` (and `INSTALL_LOCK_PRESENT` while a lock exists) and changes nothing.
  - A leftover that changed or cannot be read (an added file, a second name, an unreadable file) refuses the run before any write (`INSTALL_RECOVERY_UNSAFE`, ROLLBACK_FAILED) and is kept.
  - The interrupted attempt's work folder is never deleted (`INSTALL_WORK_KEPT`): nothing records its identity and complete contents, so it stays, outside MO2's view, for a person to delete once no run is active.
- **Records are kept per namespace.** The journal, the receipt and recovery key every folder by kind and name, so a mod folder and the trial profile may share one name (for example `--trial "Example ex.ui"`).
- **Replay.** A rerun is a no-op PASS that writes nothing, the lock included, only when all of these hold, in this order:
  1. `receipt.json` is a receipt of this installation (`INSTALL_STATE_INVALID` otherwise), with `runtime_ready` and `accepted` exactly `false` (`INSTALL_RECEIPT_INVALID`). A `receipt.json` that exists is never read as no receipt, whatever it holds. JSON `null`, `false`, a number, a string, a list, or a file that cannot be inspected or read, is `INSTALL_STATE_INVALID` before any recovery or write, also in the window after the receipt was published and before `COMMITTED`.
  2. It was made from this plan and manifest (`INSTALL_RECEIPT_OTHER_INPUT`).
  3. Its SHA256 is the one its attempt's journal bound: `VERIFIED` and then `COMMITTED` with that SHA256, or a journal that ends at `VERIFIED` with it (the commit point interrupted before `COMMITTED`, reported as `INSTALL_COMMIT_UNRECORDED`). Anything else is `INSTALL_RECEIPT_UNBOUND`. A `VERIFIED` or `COMMITTED` event whose `receipt_sha256` is not a lowercase 64-digit SHA256 string (missing, `null`, a number, a list or an object included) makes the journal invalid (`INSTALL_STATE_INVALID`).
  4. The `--ini-file` inputs of this run, normalized (sorted by profile file name, with source name, size and SHA256), equal the receipt's. An added, removed or changed INI file is `INSTALL_RECEIPT_OTHER_INPUT`.
  5. Every mod folder and the profile still match byte for byte. Missing, changed or unreadable bytes are `INSTALL_DRIFT` and nothing is removed.
  6. The receipt is byte-identical to the one the installer derives again from the plan, the inputs and those verified bytes (plugin headers, SKSE verdicts, load order, choices, dependencies, gaps). Otherwise `INSTALL_RECEIPT_INVALID`.

  Failures of 1, 3 and 6 are ROLLBACK_FAILED (exit 5): the receipt and the folders are kept. MO2 rewrites profile lists (and may rewrite `meta.ini`) when it opens a profile, so a trial that was opened reports drift, not a no-op.

## Report and paths

- Every path is checked before the report writer exists, with the planner's rules: ordinary spellings, and one local or UNC namespace, the implicit roots included. The implicit roots are the target's game folder, the configured MO2 instance and game, the game's `My Games` folder and the formal saves baseline folder.
- `--report` must be a `.json` file that is none of the inputs (plan, candidates, request, hardware, manifest, INI files), and no link or hard-linked file.
- It must also be outside the target, those roots and the manifest's cache. The last is read leniently for this check, even from a malformed manifest. Any folder above it that looks like an acquisition cache (its marker), an MO2 instance (`ModOrganizer.ini`, or `mods` and `profiles`) or a game folder (`SkyrimSE.exe`) refuses it as well. Both supplied and resolved ancestors are checked, so an outward junction cannot erase an instance boundary. An inaccessible implicit root, marker or directory-type probe is unknown, not absent: it refuses the report before any writer exists. A refused report is never written.
- Inside the target, only computed new paths are written: `mods/<name> -nm-<id>`, `profiles/<label> -nm-<id>` and `modops/new-installs/`.
- The checks cannot close every race with another process changing folders between a check and a write. Publication never replaces anything, and every take-back re-verifies ownership, but a process that replaces a parent folder with a junction between checks is outside what this tool can prove.

## Receipt (`modops.new-modlist-install.v1`)

The receipt has the following fields:

- `stage: install`, `status: COMPLETE`, `runtime_ready: false`, `accepted: false`.
- The installation id, attempt and trial label.
- The target path and the mod folder names it had before.
- Plan (id, bytes, SHA256), manifest (bytes, SHA256), input bindings, installer SHA256 and catalogue.
- The profile: name, folder id, local saves and settings, INI bindings (sorted by name) and file inventory.
- Per candidate:
  - id, name, version and new folder, with its folder id;
  - archive name and SHA256;
  - FOMOD mode and the exact answers;
  - its plan dependencies (`after`);
  - plugins with masters and flags;
  - SKSE DLL verdicts;
  - the full file inventory with SHA256.
- The MO2 priority, the load order, the open gaps and the plan's gaps.

[`audit-new-trial`](NEW-MODLIST-AUDIT.md) consumes this receipt without install replay. Required gaps: `RUNTIME_NOT_QUALIFIED`, `CONFLICTS_NOT_ANALYSED`, `GENERATORS_NOT_RUN`, `ZH_TW_NOT_VERIFIED`, `PROFILE_NOT_PROMOTED`, `MO2_REWRITES_LISTS`, `CATALOGUE_REVIEW_DECLARED`, `HASH_IS_NOT_AUTHENTICITY`; when applicable also `PROFILE_INI_NOT_SEEDED`, `SKSE_NOT_PROVEN`, `SKSE_VERDICT_RUNTIME`.

## Limits of the ownership records

- Journals, receipts and markers are files inside the target instance that any process with write access can change. They never authorize a deletion by themselves: a folder is taken back only when its folder id and complete file inventory with SHA256 still match what this installation published, and anything unproven is kept.
- The journal's receipt SHA256 binds the receipt to what the attempt verified, and replay derives the receipt again from the plan and the installed bytes. Fields that cannot be derived again (the attempt name and `target.prestate_mod_folders`) are bound only by that SHA256, so someone who rewrites both the receipt and the journal can change them. This detects accidental or partial edits, not a deliberate forger with write access.
- The running attempt's own work folder is still removed when the attempt ends (after success it is empty; after a failure it holds partial staging). It is this run's folder, but no inventory of it is recorded, so a concurrent writer's file inside it would be removed with it. An interrupted attempt's work folder is never removed.

## Not covered yet

- Conflict and patch analysis between the installed mods (records, scripts, archives), generators, zh-TW, runtime QA, and promotion to the QA or formal profile. [`audit-new-trial`](NEW-MODLIST-AUDIT.md) reads a published trial read-only and lists its loose-file overlaps; it resolves none of them.
- A live install into a real MO2 instance: that needs a reviewed operation plan first. Tests use synthetic instances and an offline fake 7-Zip; the real 7-Zip binary was exercised only on a synthetic archive outside the suite.
- The launcher's [New modlist page](NEW-MODLIST-LAUNCHER.md) now connects hardware, planning, acquisition, this installer and audit. It does not add runtime readiness or promotion.

## S5a B1 pending-staging interlock (synthetic-only)

This installation workflow does not stage an SKSE DLL into the real Skyrim
folder. S5a B1 adds a separate, guarded transaction for a toolkit-owned
synthetic TEMP fixture; real game-root staging needs a newly reviewed S12 plan,
exact fresh admission and full verified rollback before any trial result counts.

A durable pending SKSE obligation is keyed by the identity of the bound game root
(not its path spelling, the modlist run or the selected profile), in one fixed
per-user ledger (`<local app-data known folder>\Skyrim-ModOps\state\skse-stage-ledger`). The existing autopilot and direct
acquisition/launch routes consult that shared ledger independently of their
launch-restore marker. A `STAGED_AWAITING_ROLLBACK` record is not general
permission to start: it is limited to one claimed launch of the same
run/trial/operation/`R_stage`. After rollback DEFER, the pre-armed record
remains and every new run, acquisition, stage or launch refuses. Missing,
modified or incorrectly bound ledger/journal/resolution evidence is never
treated as restored.

Only the explicitly invoked `mo2_instance_qualification.py recover` CLI can
attempt a protective, exact-receipt synthetic rollback. It repeats the owner
activity/formal-save gate, rechecks all recorded node identities and compares
the complete pre/post snapshots before publishing a create-only `resolved`
companion. Recovery does not restart an installation, clear a game crash or
protection stop, grant a consent, modify the real MO2 or game, or override the
separate launch-restore marker. Do not use a generic launcher Restore button for
an SKSE pending ledger.

A legacy non-launch startup or offline cache acquisition without a provable
MO2 gamePath checks the *entire* B1 ledger: it may proceed only when no operation has ever been
recorded; an unreadable or nonempty ledger refuses even after a resolved
operation. This conservative compatibility branch grants no staging or launch.
