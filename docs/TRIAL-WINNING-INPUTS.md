# Private winning-input materialization (`materialize-trial-inputs`)

`python tools/modops.py materialize-trial-inputs` turns **one audited [`install-new-modlist`](NEW-MODLIST-INSTALL.md) trial** into a **physical, private, receipt-bound copy of the winning loose behavior-generator inputs** in a new toolkit-owned folder. A later generator stage can be pointed at that folder instead of MO2's live VFS.

It is one building block, not a backend:

- It **generates nothing**, launches no tool, MO2 or game, provisions no tool and publishes nothing into a trial. It writes **nothing** into the target MO2 instance (no profile, mod, `overwrite`, `modops/` or `ModOrganizer.ini`, and no lock there).
- Its output is a **lexical, incomplete projection** of the trial's loose files. It is not a game Data folder and never claims to be: base-game files, BSA/BA2 contents, Creation Club content, templates, the tool bundle and Pandora's complete read set are not closed. Every receipt lists these as gaps and sets `generation_ready`, `runtime_ready`, `accepted` and `authorizes_generation` to `false`.
- **No production catalogue exists.** `install-new-modlist` refuses a `synthetic` catalogue and no reviewed real catalogue exists yet, so only synthetic test trials can be materialized today. Nothing here is runtime evidence or acceptance.

```powershell
python tools/modops.py --report mat.json materialize-trial-inputs --target-mo2 <MO2> --receipt <MO2>\modops\new-installs\<id>\receipt.json --out-root <private folder> [--plan plan.json] [--candidates candidates.json] [--execute] [--max-files 2000000] [--max-hash-mib 1048576] [--max-copy-mib 65536] [--min-free-mib 4096]
```

Without `--execute` it is a read-only check: it does everything up to the projection, creates nothing (no out-root, marker, lock or state) and exits 0 with report status `SKIPPED`.

| Exit | Meaning |
|---|---|
| 0 | `COMPLETE`, a verified no-op replay of an already committed identity, or a check-mode `SKIPPED` |
| 1 | Refused or failed. Nothing of this attempt stays published, or nothing was written |
| 5 | `ROLLBACK_FAILED`: something that is not provably this attempt's is kept, a receipt, journal, marker or managed folder is foreign, linked, hard-linked, unknown or changed, or a retained stage or rollback output blocks. Nothing is deleted; a person resolves it |

There is no exit 3: every human decision is a refusal.

## What must be true first

1. **The unchanged audit passes.** The command runs `audit-new-trial`'s own entry points unchanged (twice, before and after copying) and refuses on any of: an error finding, a result other than `PASS`/`NEEDS_HUMAN`, `input_integrity`, `content_integrity`, `profile` or `plugin_order` not `PASS`, `container_layer` not `NOT_APPLICABLE`, an invalidated audit, generation diagnostics other than `NOT_READY` with no blockers, or a profile whose enabled order differs from the receipt. `--plan` and `--candidates` are forwarded to the audit.
   - A refusal that rests on the audit's outcome is repeated in the outer report as `MATERIALIZE_AUDIT_REFUSED:<audit code>` (a raised audit refusal keeps its own code too), with the full nested audit embedded as evidence.
   - Only a closed list of non-error audit codes is tolerated: `AUDIT_COMMIT_UNRECORDED`, `AUDIT_ATTEMPT_ABANDONED`, `AUDIT_RECORDS_NOT_ANALYSED`, and `AUDIT_LOOSE_DIFFERS` / `AUDIT_LOOSE_FILE_FOLDER_CLASH` **only** when the receipt's complete inventories prove every such key is outside the scope and is neither an ancestor nor a descendant of an in-scope key. Every other code, including future ones, refuses (`MATERIALIZE_AUDIT_CODE`). `AUDIT_META_REWRITTEN` in particular refuses.
2. The install lock is absent (`MATERIALIZE_INSTALL_LOCKED`) and guarded tools are closed (`MATERIALIZE_TOOLS_RUNNING`).
3. `--out-root` is required, its parent exists, every existing ancestor is a plain folder, and it lies outside every protected root: the target, its game folder, the configured MO2 and game folders, `My Games\Skyrim Special Edition`, the formal-save baseline folder, acquisition caches and MO2-like folders, by every spelling (case, resolved, ancestors). `--report`, `--receipt`, `--plan` and `--candidates` must not lie inside it, and `--report` must not lie below **any** folder that holds a materializer marker (another output root, its receipt, journal or published files), whether or not it is this run's root. All of this is checked before any writer is authorized; a refused report is never written.

## Scope `pandora-behavior.v1` (lexical, incomplete)

- In-scope roots: `Nemesis_Engine/mod/`, `Pandora_Engine/mod/`, `meshes/`.
- **Copied** inside a root: `.hkx`, `.txt`, `.xml`, `.ini`, `.json`.
- **Excluded and counted** (only under `meshes/`): `.nif`, `.tri`, `.egm`, `.btr`, `.bto`, `.dds`. Everything outside the roots is excluded and counted by audit class. An exclusion means "not copied", never "proven irrelevant" (`SCOPE_LEXICAL_INCOMPLETE`).
- **Refused:** any other extension or none under an in-scope root; any file under `Nemesis_Engine/` or `Pandora_Engine/` outside `mod/`; any `Pandora_Engine/mod/<name>/native` folder or file; any `.bsa`/`.ba2` anywhere in the trial.

## Winner semantics

Computed from the receipt's complete inventories after the audit proved every installed byte and the profile's enabled order. Providers are ranked by the **actual profile order** (rank 0 is MO2's winner), never by folder name or receipt order.

- `SINGLE`: one provider. `IDENTICAL`: several providers with the same SHA256 **and** the same path spelling; the rank-0 provider's bytes are copied.
- **Differing bytes are refused** (`MATERIALIZE_OVERLAP_REFUSED`), whatever the rank; nothing is decided or resolved. So are a file-versus-folder clash across providers (including an empty folder), a file spelled with different case by two providers, and a shared ancestor folder spelled two ways by two in-scope files (`MATERIALIZE_SCOPE_REFUSED`, the first 20 keys listed with the exact count).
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
- Every managed folder must be a plain folder (no link, junction or reparse point) and every managed file a plain single-link regular file, checked before it is followed. The identities of the out-root, its parents, `.state`, the identity folder, the attempt folder and an existing `rollback/` folder are pinned and re-checked before and after every mutation; the pins recorded by the read-only preflight are validated and kept through bootstrap and the lock, and only an explicitly created root, folder or marker adds to them (a `.state` or identity folder replaced by an identical copy is exit 5); every folder the attempt itself created is re-checked against its recorded identity before a file or folder is created below it. A swapped folder stops the attempt (exit 5) before anything is written through it.

## Transaction

1. Read-only preflight: paths, nested audit #1, gate, projection, bounds (`--max-files`, `--max-copy-mib`, `--min-free-mib` reserved for the projected copy once, and every path of the complete managed layout, final, staging, rollback and journal below the absolute out-root, within 259 UTF-16 code units, the count Windows applies, so a non-BMP character counts twice), identity, existing-state classification. A present or unreadable lock refuses (`MATERIALIZE_LOCKED`) in check mode too. A committed identity is replay-verified read-only here.
2. `--execute` only: bootstrap the root, take the exclusive lock, revalidate that only this attempt's own lock object appeared, journal `BEGIN`, recover an earlier published-but-uncommitted attempt if it can be proven (below), create `stage/`, journal `STAGE_CREATED`.
3. Copy each winner with the bounded copier: the size is charged to the hash and copy budgets and the free-space reserve is checked **before the source is opened**; the source must be a plain single-link file of exactly the receipt's size; at most that many bytes are read; identity, size and SHA256 are re-checked after copying. A source that grows, shrinks, is replaced, hard-linked, linked or unreadable refuses, and the added bytes are never read or written.
4. Nested audit #2 (the full audit again), then free space after the copy must still be at least `--min-free-mib` (the copy is not reserved a second time) and all bindings must equal audit #1's: receipt, journals, state, profile file hashes, enabled order, active plugins, `--plan`/`--candidates` digests, generation-input discovery and the MO2 instance observation taken before and after. Any difference refuses (`MATERIALIZE_SOURCE_CHANGED`) and rolls back.
5. Verify the stage exactly (bounded verifier), journal `PUBLISH`, rename `stage` to the final folder (never replacing), journal `PUBLISHED`, verify the final folder, journal `VERIFIED`, write `receipt.json` exclusively (**the commit point**), journal `COMMITTED`, release the lock only if it is still the same file object with the same bytes (otherwise `MATERIALIZE_LOCK_LEFT`).

Bounded verifier: it enumerates with a hard entry bound, charges each expected file's exact size before opening it, reads at most that size, and rejects unknown entries, links, hard links and size, identity or digest changes. The final recheck of each folder's entry set is bounded by the entry count already seen, so a flood of new entries is refused at the first surplus one. It is used for the stage, the final folder, replay, rollback and recovery; no unbounded inventory helper is involved.

`--max-hash-mib` is **one budget per invocation** for every materializer-owned reader: protected-root discovery, the instance observations, the receipt reads, the managed-state reads (marker, lock, journals and committed receipt, each still under its own size cap), recovery, the copy, the stage and final proofs, replay and rollback. It is never replenished for a later phase: when it is exhausted, unproven output is retained (exit 5) rather than proven again with a fresh allowance. A journal, receipt or lock larger than what remains is refused (`AUDIT_LIMIT`) before it is read; when that happens on the failure path the retained state is reported as unproven and the lock may be left in place. The unchanged audit runs keep the audit's own per-run budget, documented separately.

### Journal grammar

Any prefix of `BEGIN RECOVERED* STAGE_CREATED PUBLISH PUBLISHED VERIFIED COMMITTED`, optionally ending in one `ROLLED_BACK` or `ROLLBACK_FAILED` after any prefix short of `COMMITTED`. Payloads are exact (keys, types, digests, identity, attempt name). A malformed, torn, empty, reordered or oversized journal is **unknown state** (exit 5): nothing is guessed, deleted or repaired.

### Receipt precedence

A receipt whose SHA256 equals a `VERIFIED` digest of this identity's journal is **committed**, whether or not `COMMITTED` was recorded (`MATERIALIZE_COMMIT_UNRECORDED`); nothing of that attempt is ever taken back. A receipt that is present but malformed, foreign, unbound, linked, hard-linked or uninspectable is unknown state (exit 5). Only a proven-absent receipt permits any take-back.

### Rollback, retention and recovery

- Before `PUBLISH`, only entries in the attempt's creation ledger are removed, by matching file identity, children before parents. Anything foreign, any identity mismatch or anything that cannot be inspected keeps the stage and exits 5 (`ROLLBACK_FAILED` journaled).
- After `PUBLISH` and before the receipt, the final folder is taken back only after the bounded verifier proves its journaled identity and exact inventory: it is moved into `rollback/`, re-proven, then deleted by identity. Otherwise it is kept, exit 5.
- After process death a retained `stage/`, a non-empty `rollback/`, a `stage/` or `rollback/` whose presence cannot be inspected (only proven absence counts), or an attempt that ended `ROLLBACK_FAILED` **blocks every later check and run with exit 5** and is never auto-deleted. A `PUBLISH`ed final folder with no receipt is recovered only under `--execute`, only when exactly one journaled attempt owns it, only after the verifier proves its journaled identity and inventory, and is journaled as `RECOVERED`; a foreign folder with the final name, a second candidate owner, a changed byte or an added file exits 5 and is left alone. Check mode reports `MATERIALIZE_RECOVERY_REQUIRED` and never recovers.
- A committed receipt whose final folder is missing, changed or linked is a replay failure or unknown state; it is never repaired.

## Manual resolution (deliberately not automated)

- **Stale lock.** A present lock always refuses; it is never removed by age, PID or process list. A person establishes that no process is running and deletes `.materialize.lock` by hand. A lock that another owner replaced during a run is left in place and reported.
- **Retained stage, rollback output or failed attempt.** Inspect it, keep what you need as evidence elsewhere, then remove the attempt folder by hand. Until then every check and run exits 5.
- **Torn or malformed journal or receipt.** Restore the exact bytes or remove the whole attempt or out-root after keeping the evidence.

## Replay

A second `--execute` for a committed identity writes nothing (and takes no lock). It re-reads the receipt (exact serialization, key set and value types: `0` is not `false`, `10.0` is not `10`, a malformed `attempt` is a mismatch) and every attempt journal, checks the full stored identity against the freshly computed one, **reconstructs** the whole receipt (scope, every entry with winner, providers and ranks, exclusion counts, destination inventory, gaps and the false readiness flags) from the fresh audit and the receipt inventories, and compares it field by field, then verifies the final folder with the bounded verifier. Any difference is `MATERIALIZE_REPLAY_MISMATCH` and nothing is changed. This checks every materializer claim, including a receipt forged consistently with its journal; it does not defeat a consistent forgery of the *source* receipt and journal (see the audit's threat limits).

## Limits

- **No source exclusivity.** The source is read twice with drift detection, not snapshotted atomically. Another toolkit writer is not excluded (`SOURCE_EXCLUSIVITY_NOT_ESTABLISHED`, `snapshot: TWO_READINGS_NOT_ATOMIC`). Close MO2 and every tool first.
- Windows offers no anchored `openat` here: a hostile local writer that races between a check and its use is narrowed by the identity pins and re-checks above, not excluded.
- `RECEIPT_NOT_AUTHENTICATED`, `HASH_IS_NOT_AUTHENTICITY` and `CATALOGUE_CLAIM_NOT_AUTHENTICATED` apply as in the audit.
- Always-present gaps: `BASE_GAME_CLOSURE_NOT_QUALIFIED`, `TEMPLATE_CLOSURE_NOT_QUALIFIED`, `CONTAINERS_REFUSED_NOT_ANALYSED`, `SCOPE_LEXICAL_INCOMPLETE`, `PROVIDER_PRECEDENCE_NOT_RESOLVED`, `SOURCE_EXCLUSIVITY_NOT_ESTABLISHED`, `TOOL_BUNDLE_NOT_PROVISIONED`, `CATALOGUE_CLAIM_NOT_AUTHENTICATED`, `RECEIPT_NOT_AUTHENTICATED`, `HASH_IS_NOT_AUTHENTICITY`, `NOT_GENERATION_READY` (plus `RECORDS_NOT_ANALYSED` where the audit did not analyse records).

## Generation context (`prepare-generation-context`, phase A: files only)

`python tools/modops.py prepare-generation-context` builds, from the committed private [Pandora payload](TOOL-PROVISIONING.md) and the committed, replay-verified materialized inputs above, **one fresh, run-owned context** in a new marked folder: a verified 1:1 copy of the pinned payload (`run\app`, plus one authored `Settings.json`), a `run\game` folder holding a 0-byte `SkyrimSE.exe` stub and a fresh copy of the inputs literally named `Data`, a seeded `run\output\Pandora_Engine\ActiveMods.json`, and empty `cwd`, `temp`, `home\local`, `home\roaming` and `bundle` folders. **Nothing is executed**: no payload program, .NET host, compiler, probe, generator, MO2, game or network. It is **checkout-only** (it is in `tools/modops.py` but has no launcher page, and delivery through the installed launcher is not claimed).

```powershell
python tools/modops.py --report gx.json prepare-generation-context --target-mo2 <MO2> --receipt <MO2>\modops\new-installs\<id>\receipt.json --materialized-root <the out-root of materialize-trial-inputs> --pandora-root <ensure-pandora root> --gen-root <new private folder> [--plan p.json] [--candidates c.json] [--execute] [--deadline-s 1800] [--max-files 200000] [--audit-max-files 2000000] [--max-hash-mib 1048576] [--max-copy-mib 16384] [--min-free-mib 4096]
```

Without `--execute` it is a read-only check: a context that exists is replayed completely (nothing written, exit 0), an absent one exits 0 with report status `SKIPPED`. Exit 0 READY/created/check, 1 refused or drifted (`GENERATION_CONTEXT_DRIFT`, never repaired), 5 an unknown, locked, retained or interrupted state (nothing is deleted, resumed or repaired).

- **Honest scope.** `generation_ready`, `runtime_ready`, `accepted`, `authorizes_generation`, `executed` and `published_into_trial` are `false` in every receipt (`context_complete` says only that the folder exists and verified). The `Data` copy is the lexical projection above, **not GameData**; base-game, template, container, precedence and Pandora-format closure stay gaps (`PROJECTION_DATA_NOT_GAMEDATA`, `BASE_GAME_CLOSURE_NOT_QUALIFIED`, `SYNTHETIC_OR_UNCATALOGUED_TRIAL`, `PANDORA_FORMAT_MODS_UNSUPPORTED`, `ENVIRONMENT_CONTRACT_SNAPSHOT_NOT_APPLIED` and the tool gaps). No production catalogue exists, so only synthetic trials can reach this command. A trial with a `Pandora_Engine` path, a container, a folder without `info.ini`, a short-name path or more than 4096 Pandora codes is refused before anything is created.
- **A0 pins (read only, no shipped-binary claim).** The authored `Settings.json` is exactly `{"app": {}, "games": {"SkyrimSE": {"gameDataPath": <run\game\Data>, "outputPath": <run\output>}}}` (camelCase, indent 2, UTF-8, LF, final newline) and the stub name is `SkyrimSE.exe`; both come from eight blob-verified source files whose git blob SHA-1 and SHA-256 are pinned in `GX_A0_PINS` (digest `b0d10ac1...dc12d68`). `ActiveMods.json` uses the MO2 generator's byte form (indent 2, CRLF) with every code active.
- **Environment and argument contract (snapshot only).** The receipt records the exact future argv tokens and the closed child-environment contract (system keys by name, run-owned folders, two constants; every other key dropped) as data with digests. Nothing is applied; the later native phase owns, observes and re-decides it. A changed pin gives a new identity.
- **Identity.** `gid` is 12 hex digits over the tool receipt and executable digests, the materializer receipt digest and `mid`, the recipe digest and the SHA-256 of `modops.py`; an old root is never reused or repaired under a new identity. The receipt holds no absolute path (`Settings.json` does, so its digest is per attempt).
- **Ownership.** `<gen-root>\SKYRIM-MODOPS-GENERATION` (exact marker), `.gen.lock`, `.state\<gid>\context.json` and `.state\<gid>\a<8hex>\{journal.jsonl,run\}`. The root is adopted only when absent or empty and unmarked. The marker, `.state`, the context folder, the attempt folder and its journal are durable; everything below `run\` is created with its identity registered in a cleanup ledger **before** anything is created below it or any byte is written (`gx_mkdir_owned`, `gx_write_owned`, `gx_copy_bounded`; a registration that fails leaves an uncertain artifact that is retained, never a rollback pass). At most 8 attempt folders exist per identity.
- **Volume proof in three stages.** (1) Before anything is created: the existing ancestry of `--gen-root` (the root itself when it exists) is a pinned chain of plain folders on a local NTFS volume; nothing absent is inspected. (2) After ledgered creation and before any payload copy: every real context directory (root, `.state`, context and attempt folders, `run` and each required root) is a plain folder of this attempt on the pinned volume, and the pinned ancestry is unchanged. (3) At final verification: the same again, plus the full alias proof of the **copy** (canonical paths, distinct file ids, every alternate 8.3 name resolving to its own entry); a proof of the source never stands in for it. `Data` is verified by the generic rule, which already refuses `~digit` names.
- **Exact byte budget.** One shared content budget is charged before each read and never replenished: `H2 = 2T + 2S + Z + A + I` (payload copy and verify, inputs copy and verify, authored `Settings.json` and `ActiveMods.json`, one read of each `info.ini`). It must equal the bytes actually spent, per phase, or the build fails before the receipt; a budget one byte short, a copy budget below `T+S` or a free-space reserve (`T+S` plus the later bundle and output caps plus `--min-free-mib`) refuse **before anything is created**. Metadata reads use a separate 4 MiB budget. The `info.ini` reader is bounded (64 KiB), strict (invalid UTF-8 or NUL refused, never replaced) and reads each file once, then requires its inventory size and SHA-256.
- **Journal and receipt windows.** `BEGIN`, `STAGED`, `CONTEXT_VERIFIED`, `CONTEXT_COMMITTED`; terminals `ROLLED_BACK` (legal only right after `BEGIN` or `STAGED`) and `RETAINED`. Before `CONTEXT_VERIFIED` (the receipt opener) a failure removes only identity-proved entries of this attempt; anything foreign keeps the attempt `RETAINED` (exit 5). From the opener on nothing is ever deleted: a failure appends, best effort, `RETAINED{CONTEXT_COMMIT_UNCERTAIN}`. A valid receipt bound by a journal that ends at `CONTEXT_VERIFIED` is observed as READY with `journal_tail: COMMITTED_EVENT_MISSING` and **zero writes**; only a library prerequisite of the later run phase (`gx_close_context`, not reachable from the command line) may, under the exclusive lock, re-verify the receipt and the exact tree and append the missing event. A `RETAINED` event is terminal even beside a valid receipt (reported as `RETAINED` with receipt validity as a separate fact): no later event is legal, and a torn, oversize, linked or unbound `context.json` is unknown state, kept as it is. Events of the later run phase are not interpreted here and read as unknown state.
- **Protection.** `--gen-root`, `--report` and any output root of the other commands may not lie inside a folder holding the new marker (one more probe in the shared ancestry guard and one more check of the global `--report`); `--gen-root` may not overlap, in either direction and by every spelling, the target, its game folder, the configured MO2 and game folders, the saves and formal-saves folders, the materialized inputs, the tool root or any input file. The target MO2, the tool root and the materialized inputs are read only. No qualified helper is changed.
- **Not built here** (separate, separately reviewed phases): the native runner and its environment parameter, the verdict, protection snapshots, derived receipts and publication (whose read-budget reservation correction is recorded in the plan), real-volume qualification of this phase and any use of a real catalogue.

Tests: `tests/test_modops_generation.py` (synthetic only: an invented payload and invented inputs, plus the real planner, installer and materializer over invented archives for the command tests); it also pins the byte-identity of every qualified helper.

## Not covered yet

Official tool provisioning beyond the private [Pandora archive](TOOL-PROVISIONING.md) (which is only provisioned, never run; the generation-context command above copies it, binds its receipt and still runs nothing), the derived-output (generation) stage and its receipts, publication of derived output into a trial, and a real reviewed catalogue. The launcher has no page for either command.

Tests: `tests/test_modops_materialize.py` builds every trial with the real planner, acquirer and installer from invented archives in a temporary folder, including the adversarial cases above; none reads or writes a real MO2 instance, game, profile or save.
