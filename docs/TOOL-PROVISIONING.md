# Bounded tool provisioning

`python tools/modops.py ensure-tools` verifies the configured `MODOPS_7Z` executable, or bootstraps the pinned portable 7-Zip package needed by archive extraction. `MODOPS_7Z_ROOT` selects the private managed root; otherwise it is `%LOCALAPPDATA%\SkyrimModOps\tools\7zip` (falling back to `%APPDATA%`). `ensure-tools --root <path>` provisions to an explicit root. To have later commands use that root, also set `MODOPS_7Z_ROOT` to it. The configured `MODOPS_7Z` continues to win whenever it names an existing regular file.

The bootstrap is Windows-only. It downloads only the two pinned HTTPS assets from the official `ip7z/7zip` 26.03 release, with fixed sizes and SHA256 values in `tools/modops.py`. Requests carry no GitHub token or other credentials. Transfer is capped to the pinned byte count and 90 seconds. The pinned `7zr.exe` is invoked as a bounded native process solely to extract the installer payload; the installer is never executed. The extracted `7z.exe`, `7z.dll` and license are checked against independently qualified exact size/SHA256 pins. If the archive format, extracted content or hashes differ, provisioning stops without trying the installer.

The managed directory is built in a unique sibling staging directory and atomically renamed into place. Its receipt binds source and output sizes/hashes. Replay rechecks every pinned byte and rejects extra files; changed, poisoned or unmanaged roots are preserved and never overwritten. Failed/interrupted staging directories are retained as evidence. The package files are not an authenticated signature chain: the hashes are audited project data, and GitHub HTTPS supplies transport.

`install` / `install-list` and `install-new-modlist --execute` share this lookup; ZIP remains Python-native. Dry-run never bootstraps (`7ZIP_MISSING_DRY_RUN`); check-only/read-only commands acquire nothing. Missing tools on non-Windows refuse before creating paths.

Bounds: pinned download sizes, 600 s / 32 MiB per native extraction, exactly three qualified regular outputs. Refuse links, reparse points, ADS, traversal and extra files. Mod-archive extraction limits remain separate; this bootstrap provisions no generator or other tool.

## Fixed baseline

`config/tool-manifests/baseline.json` is the closed, candidate-agnostic minimum for hardware capture, source discovery, catalogue processing and plan calculation: the pinned 7-Zip above, plus the standard-library Python that runs the toolkit (the interpreter is not provisioned). Nothing else is in it: no sorter, SKSE plugin, xEdit, behaviour, LOD/TexGen, shader/cache, animation or other generator tool, and nothing is installed because a possible mod might need it. Tools that selected candidates need are provisioned only after selection.
- `tools/toolchain.py` loads the manifest only when its bytes equal the SHA256 pinned in that file, requires closed keys, exact types, version, source URL, size, SHA256, license evidence and a baseline role, refuses a mod-conditioned or unlisted tool, and checks that its pins equal the ones in `tools/modops.py`, which stay the only pins in code.
- Pipeline provisioning runs `python -I -B tools/toolchain.py ensure-tools --root <owned root>` as an internal bounded child (kill-on-close job, 3,000 s including two Defender scans, minimal environment) in its parent's owned working directory. It downloads the same pinned assets, scans them before executing the extractor, and scans the extracted files before publication. It never executes the installer, adopts a configured 7-Zip, or changes a `modops.py` global. The standalone `modops.py ensure-tools` command above is unchanged; it is not the pipeline's scan-first route. The `fixed_baseline` capability stays disabled. S0 checks precede setup, child launch, rollback and cleanup.
- A guard refusal after setup retains state and the lock. Safety-fact codes and `STOPPED` preserve the original exception; every other guard Stop becomes `HARD_STOP`, with its original code in `toolchain_guard_code` and retained-state evidence in `toolchain_retained`, alongside the original details. Refusal advice names `.toolchain-baseline.lock` and requires inspection, not automatic replay; the run is not reusable.
- The toolchain's own lock blocks provisioning and use even if a valid payload is present. A bare forensic `.7zip-stage-*` blocks new provisioning, but not read-only `PRESENT` confirmation or offline use of an otherwise admitted baseline. Failed child outputs are preserved: the child does not transfer creation-time file identities, so matching names, hashes or a post-failure listing are not deletion authority. Rollback removes only directly owned empty setup paths. Partial-cleanup records list completed removals and all remaining known setup paths (marker, workspace, lock and created parents); an unreadable path remains retained and is also marked `unverified`. Retained state is never repaired or replayed automatically.
- Sibling snapshots use `lstat` file identities on Windows, not `DirEntry.stat`'s zero file index. Unknown preflight identities refuse before native execution; changed siblings or unproven postflight state retain the lock and outputs.
- The bounded tool-use adapter admits only the fixed read-only listing recipe for the pinned source archive, with no arbitrary switches, external inputs or output paths. Tool bytes are re-hashed before and after each run, including open-handle and path identity checks. Workspace name collisions preserve the existing directory; observed output files are never adopted for deletion.

### Supply-chain and path admission

- `baseline.json` and its accepted digest are unchanged. The separately versioned `config/tool-manifests/baseline-supply-chain.json` binds that digest; `baseline-supply-chain.schema.json` documents its closed format. Code pins the sidecar's exact bytes and validates component identity, dependency closure, release-scoped license evidence, local-use terms, binary redistribution status, supported runtime and the sole adapter/argv separately.
- The inventory covers every admitted source/output file and the license-declared unRAR, LZFSE, ZSTD and XXH64 implementations embedded in `7z.dll`. Embedded components are identified explicitly by the containing binary's release/version/hash, not by a fabricated standalone binary or upstream version. The exact bundled `License.txt` is the applicability evidence. The installer is an input container, never executed; unselected installer members are not admitted. Windows system libraries and the existing interpreter are host prerequisites, not tools provisioned by this manifest.
- Official-release HTTPS provenance and audited hashes are not authenticated signatures or a reproduced build. Signing is `NOT_VERIFIED`; SHA256 is `BYTE_IDENTITY_ONLY`. Unknown provenance or local-use/license applicability refuses the tool; local use never grants binary redistribution. This route neither changes terms nor supplies owner acceptance.
- `tools/path_preflight.py` calculates a conservative simultaneous peak per actual local NTFS volume. Partial downloads, quarantine, bounded expansion, installed tool files, MO2 mods, generated outputs, snapshots and rollback are all explicit. The baseline uses zero only for operations it does not perform (mods, generation, snapshots), reserves the extraction ceiling rather than expected output size, and includes a 16 MiB rollback/metadata allowance. Shared-volume paths accumulate; another drive's surplus cannot cover a deficit. These are capacity checks, not an OS disk-space lease; the child repeats them before staging.
- Path admission is read-only: actual caller-available space, allocation-unit rounding, filesystem/read-only state, effective list/add-file/add-directory rights on the existing ancestor, ancestor identity, reparse/junction, registered cloud roots, OS-managed folders and bounded UTF-16 path length. No probe file, hydration, ACL edit, Defender policy change or exclusion is made. A failed/unknown observation refuses before a bootstrap write. Delete-child authority over foreign files is not requested; rollback remains creation-identity-bound and fails closed.
- Bootstrap path allowance is derived in UTF-16 units from the actual stage, workspace, scanner-output and published-file layouts, including the deepest output-scan PowerShell profile file. Both parent and child apply that allowance before staging; the generic 96-unit inspector default is not the bootstrap budget.
- Defender uses only `scripts/development/Defender-Scan.ps1`, with its bounded on-demand, no-remediation recipe. The two downloaded files must pass before `7zr.exe` executes; all three extracted outputs must pass before publication. Files are rehashed around scans and before use. An error, unknown result, changed signature during a scan, unproven process cleanup, or detection refuses with tool/release/source/file hashes and a vendor/owner handoff. An apparent false positive is not permission to retry, disable protection or add an exclusion.
- The provisioning child keeps its minimal environment. Only the scanner receives Windows directories from system-directory APIs and literal Program Files/ProgramData paths from the 64-bit machine registry, never inherited path variables or environment-expanded known-folder defaults; `windir`, `SystemDrive` and `ALLUSERSPROFILE` are explicit. Its isolated temporary profile and known log/profile files are created before dispatch and removed only with matching creation identities after a clean scan. Unknown or replaced outputs remain evidence. Missing system locations or process-start errors still refuse with the exact scan/start handoff; no broader environment, retry or policy exception is used.
- Scanner scratch creation errors also produce `TOOLCHAIN_DEFENDER_REFUSED` with `SCRATCH_SETUP_FAILED`, the original error code in `scan_error_details`, source identities and an unstarted-dispatch handoff. This includes workspace creation refusals as well as direct filesystem errors. No scan or downloaded executable starts after that refusal; any partial owned scratch remains evidence.
- Receipts bind both clean scans to the sidecar, every source/output hash, the exact scanner argv and the closed environment-key list. The wrapper is identified by the fixed repository-relative `scripts/development/Defender-Scan.ps1` name and its SHA256, not the toolkit's absolute installation directory. A relocated or versioned toolkit with identical wrapper bytes admits the receipt while retaining the original argv as evidence; different wrapper bytes refuse. Admission still checks the exact executable/switches and related source/output scan roots. `PRESENT`, offline lookup and the closed listing adapter require these receipts. Older receipts lacking the wrapper identity or dispatch metadata are preserved and refused, not upgraded or adopted silently. No successful runtime qualification is implied by static inventory or synthetic tests.


## Selected tools and standalone plan sealing (S5)

S5 is separate from the legacy autopilot plan/acquire path. `selected_tools`
remains disabled; this change creates no consent and enables no native generation.
The shipped `selected-tools.json` and `selected-requirements.json` contain no
qualified tools or requirement mappings. A missing row is unknown, not tool-free.
No production candidate-tool provision or positive candidate runtime is claimed.

```powershell
python -B tools/modops.py selected-tools --run-root "<existing owned selected run>" --action validate
python -B tools/modops.py selected-tools --run-root "<existing owned selected run>" --action provision
python -B tools/modops.py selected-tools --run-root "<existing owned selected run>" --action seal
python -B tools/modops.py selected-tools --run-root "<existing owned selected run>" --action verify
```

- The CLI accepts only those actions and fixed stored artifact names, not arbitrary
  executables, switches, input/output paths or `--report`. Output is redacted JSON.
  `validate` is read-only. Other actions require fresh capability/consent, Stop,
  owner-activity and formal-protection checks. A caller must first use
  `create_selected_run` with the verified S4 request/proposal, five complete
  predecessor lifecycle receipts, current bindings, optional extra protected roots and
  an already admitted `baseline_root`. Creation derives the configured MO2/game roots
  and formal-save roots itself, using the configured formal-baseline source shared
  with the CLI guard. Caller extras only extend protection; labels from the configured
  root list are not paths. Non-ASCII owned roots refuse. Hand-created or copied run
  folders are not adopted.
- The two manifests and their closed schemas are independently code-pinned.
  Resolution recomputes S4, then includes only exact selected-variant/operation
  mappings and the exact runtime's platform prerequisites. Explicit `NONE` needs
  evidence. The fixed baseline's receipt, root identity, files and clean scans are
  reverified; selection never widens its manifest or listing adapter.
- Each selected file and embedded component has release-scoped identity, a closed
  dependency graph, applicable local-use terms, separate binary-redistribution
  status and exact runtime-row binding. Signing is explicitly `NOT_VERIFIED`.
  Official HTTPS and SHA256 do not establish authenticity or redistribution rights.
  Normalized tool/component ids, publishers and release/source identities exclude
  ENB/enbdev/Boris Vorontsov and Root Builder aliases. Unknown license/provenance/runtime
  evidence and `UNLICENSED`, `NOASSERTION`, `NONE`, `PROPRIETARY-UNKNOWN` licences refuse.
  `AUTHORIZED` redistribution additionally requires `redistribution_evidence` with a
  separate inventory `file`/`sha256`, exact `release`, and sorted `binaries` rows naming
  every `.exe`/`.dll` and its SHA256. Its canonical JSON must contain exactly `schema:
  modops.binary-redistribution.v1`, that release and binaries list, and `permission:
  ALLOW_BINARY_REDISTRIBUTION`. The local-use licence file/digest never substitutes
  for it. Reviewed evidence remains necessary; a digest does not prove a permission's truth.
- The only adapter admits final portable release files, with identical source and
  output inventories. It does not extract archives or execute installers.
  Each exact file set is scanned before publication; those same bytes are both
  the downloaded inputs and installed outputs. Existing Defender no-remediation,
  signature-stability, process-cleanup and wrapper-identity checks are retained.
- Before writes, per-volume preflight accounts for every reservation kind:
  partial downloads, quarantine and installation use exact file bounds; extraction,
  mods, generation and snapshots are zero because this adapter performs none;
  rollback/metadata reserves 128 MiB. Capacity observations are not a disk lease.
  Seal, run and invalidation each repeat path/metadata preflight before their first write.
  Downloads have pinned public release URLs, size/hash caps and no retry.
- Publication is one rename from a unique owned stage into an absent `toolchain`.
  Files, root identities, graph, scans and preflight are bound by the receipt.
  Replay is verification only. Failed/unknown attempts retain a durable intent;
  rollback deletes only unchanged files and empty directories whose creation
  identities and ancestors still match. Nothing adopts or repairs foreign bytes.
- A sealed tool can run only its fixed `--version` probe in an owned empty workspace.
  A fixed `Bounded-Native.ps1 -File -SelectedVersionProbe` entry passes paths as argv,
  never PowerShell source text. The existing `Invoke-BoundedNative` supplies timeout/output/process-tree evidence;
  the outer Windows job caps the complete tree at three active processes, including
  PowerShell and the CLR/resource compilers needed to load the wrapper. The same
  bound remains armed during the payload probe. Every executable/library/script
  is rehashed before and after. Deny-write/deny-delete handles remain open on every
  inventoried file and its path ancestors through process exit; pre-dispatch hashes
  are computed on those held file handles.
  Unexpected outputs, failed cleanup or ambiguous execution retain the intent and
  invalidate use. This is neither a generator adapter nor MO2 execution permission.
  The owned-output API rejects external paths and retains unexpected links/outputs
  without following or deleting them. This is not an OS sandbox against arbitrary
  native writes outside that API; no unqualified executable is admitted.
- `seal_selected_plan` emits `TOOLCHAIN_READY` then `PLAN_SEALED`, binding the full
  proposal, baseline, manifests, runtime, component inventories, scan/provision
  evidence, executor/wrapper hashes, policy/amendment/consent/formal-baseline
  bindings and ownership. Verification requires `before_mutation`: detected tool
  drift appends `invalidation.json` with `TOOL_DRIFT` and the sealed digest before
  refusal. Restoring bytes does not revive the seal. Explicit invalidation can also
  bind dependent receipt digests. Old evidence is preserved; no automatic reseal
  or replay. Provisioning or sealing does not establish runtime acceptance.


## Dedicated-instance inspection and evidence qualification (S5a)

`tools/mo2_instance_qualification.py` is a separate read-only first-run inspector
and closed evidence validator. It does not provision MO2, mark an existing
directory, create profiles, change consent, launch a probe, or stage SKSE files.
The executable probe and synthetic staging adapters belong to Slice B; a
successful inspection is **not** qualification or runtime acceptance.

```powershell
python -B tools/mo2_instance_qualification.py inspect --instance instance.json --context inspection-context.json
python -B tools/mo2_instance_qualification.py qualify --instance instance.json --context inspection-context.json --receipt observed-qualification.json --evidence evidence-index.json --out qualification.json
```

The input and receipt contracts are in
[`config/mo2-instance.schema.json`](../config/mo2-instance.schema.json). The
standard-library validator rejects additional fields, duplicate JSON keys,
floats, boolean integers, malformed paths and inconsistent terminal combinations.
Inspection context contains `provisioning`, `copy_inventory` and
`original_marker` references (each an exact `path`/raw-file `sha256` pair),
`selected_run` and `formal_baseline`. Those references must resolve to the original
copy/marker evidence, never replacement receipts made to adopt an existing root.

First-run requirements:

- The complete existing `dedicated_check`, including P13 and P16, must pass.
  Portable mode has a readable strict `ModOrganizer.ini` and an original
  identity-bound marker. `base` is the instance itself; downloads, mods, profiles
  and overwrite are its fixed, existing children. No explicit custom
  `*_directory` keys, registry lookup or host-default fallback is admitted.
- Those roots have distinct identities. The sole profile is a child of profiles;
  `profile_ini` is that profile and `saves` is its existing `saves` child. Evidence
  is outside the instance, game, real MO2 and protected-save roots. Managed/cloud
  folders, aliases, reparse points, unreadable ancestry and unproven ownership
  refuse. Several profiles do not isolate shared mods/downloads/overwrite.
- The profile name is `<trial_id> -nm-<12 lowercase hex>`, at most 160 characters.
  Its trial part must equal the input's `trial_id`. The separate `profile_name`
  grammar leaves run/trial/operation `id` unchanged. Name/component checks alone
  are insufficient: unchanged P16 must prove the exact installer receipt, profile
  name, root and identity. Profile-local settings/INIs and all four profile lists
  are observed, not seeded or repaired.
- Program/dependency/USVFS/extension bytes must match original provisioning and
  the sealed S5 admission for MO2 2.5.2. S1b runtime/executable, schema,
  policy/amendment/consent and formal-baseline bindings must agree. A version
  string or a marker by itself is not admission.

The portable-root and profile-name readings are controller decisions
`DECISION-S5a-A-Q1.md` and `DECISION-S5a-A-Q2.md`, retained under the private
`auto-all-20261024/exec-s5a` evidence set. Q2's acceptance fixture uses the real
automated installer and unchanged ownership validator, not a fabricated proof.

`inspect` writes only its JSON result to stdout and exits 2 with
`NOT_QUALIFIED`, code `S5A_NOT_QUALIFIED`, reason `INSPECTION_ONLY` on success.
`qualify` consumes complete external evidence; it does not manufacture missing
observations. `evidence-index.json` maps each digest to an existing absolute
file path. Canonical receipt references use their self-hash (the canonical object
without its own `sha256`); raw payload references use the raw-byte SHA256. Each
reference is re-read and checked.

Publication uses the existing `launch` / `observed_launch` guard, checking policy,
Stop, owner activity and formal saves before qualification and again immediately
before exclusive creation. A destination collision never overwrites or selects
another destination. `DEFER`, `NEEDS_OWNER_ACTION`, `HARD_STOP`, `STOPPED` and
`AUTONOMY_DISABLED` do not publish a receipt; the result is returned on stdout.
Guard refusals preserve their original reason. Missing external pre-dispatch
evidence is `UNKNOWN`; an unknown outcome after a dispatched operation is
`HARD_STOP`, not retryable `UNKNOWN`.
Inspection also checks owner activity before reading formal saves: active or
unobservable activity defers without writing. A detected save delta is a
`HARD_STOP`. After exclusive receipt creation, any write or read-back failure
is a `HARD_STOP`; a possibly unverified receipt is retained, not retried.
Once VFS has run, only `QUALIFIED`, clean `NOT_QUALIFIED`, or `HARD_STOP`
is admitted; pre-dispatch terminal states cannot describe a dispatched run.
Owner activity discovered during read-only re-inspection also returns `DEFER`
without publication, including when the receipt records earlier dispatch.
A validated `HARD_STOP` receipt can record pending rollback or a protection
delta and retains its own reason; it never authorizes continuation.

Only complete matching VFS evidence, an exactly restored **synthetic** staging
journal, checked-tree/test-run evidence and a complete read-only real-game
snapshot can produce `QUALIFIED`. Protection pairs must be non-null/equal and
pending rollback must be `CLEAR`; `NOT_RUN`, failed staging and live-stage claims
never qualify. Even `QUALIFIED` is only an S5a sidecar: it does not grant policy
enablement, consent, live S12 staging, T1-T6 acceptance, promotion or release.

## Official Pandora Behaviour Engine archive (`ensure-pandora`)

`python tools/modops.py ensure-pandora [--root <folder>] [--archive <file>] [--execute] [--deadline-s 1800] [--min-free-mib 2048]` provisions the pinned official `Pandora_Behaviour_Engine_v4.4.0-beta_win-x64_net.zip` (53,458,080 bytes, SHA256 `bf7c5ae96482908c5b78c2b0558d37dbf956229e77aa8f91ae557e541b966c13`) into a private, toolkit-owned root (`MODOPS_PANDORA_ROOT`, default `%LOCALAPPDATA%\SkyrimModOps\tools\pandora`).
- **It executes nothing:** no Pandora binary, bundled DLL or installer is started, and the published folder is never a working directory.
- Without `--execute` it is a read-only check (exit 0, report status `SKIPPED` while nothing is provisioned); `ensure_pandora(allow_bootstrap=False)` is the consumer call that re-verifies the payload completely, never downloads and never writes.

- **Exactly the official archive.** All 298 files (140,229,209 bytes) of the pinned archive are installed verbatim from an embedded, digest-pinned inventory; nothing is filtered, renamed or repackaged. The archive comes from the pinned GitHub release URL (HTTPS, at most five redirects, every address public, exactly the pinned size within `--deadline-s`) or from one explicit `--archive` file, which is only read, never copied, moved or deleted. There is no shared cache and no folder scan; the downloaded archive stays in its attempt folder.
- **Bounded, admitted before parsed.** The archive is hashed on one handle that must stay the same plain single-link file of the pinned size. Its end record and central directory are read within fixed bounds and compared with the pins before `zipfile` sees any of it; `zipfile` then reads only those proven bytes, and each member is served from its own armed window. Extraction writes nothing through `zipfile`: every file is created exclusively, recorded by file identity at once, hashed while streamed, compared with the inventory and fsynced.
- **The short-name recipe.** The generic installer guard that refuses `~digit` path components is unchanged and still refuses this archive. The recipe admits exactly eight pinned member paths under one folder, `FirstPerson~1`, by validating a copy with only that tilde neutralised; any ninth name, other spelling or other clause is refused. Because a short name could alias another entry, every published tree also passes a Windows proof on the real volume (local NTFS; identical folder listings; metadata-only handles; canonical paths; every alternate name must resolve to its own entry). Non-Windows and non-NTFS volumes are refused.
- **Budgets are constants.** One fixed hash budget per call (512 MiB for an execute, 144 MiB for a check or replay), a 600 s extraction and verification deadline and a 3,600 s run deadline; none can be raised by an option. Every managed path stays within 259 UTF-16 units (root at most 125).

```
<root>\SKYRIM-MODOPS-PANDORA-TOOL        marker (exact bytes)
<root>\.provision.lock                   exclusive, only during --execute
<root>\.state\bf7c5ae9\receipt.json      committed receipt (outside the payload)
<root>\.state\bf7c5ae9\a<8hex>\journal.jsonl, archive.zip, stage\
<root>\bf7c5ae9\                         the published payload
```

**Transaction.**
- Root and marker, lock, a second observation under the owned lock, attempt folder and journal `BEGIN`, archive, verification, extraction into an owned `stage\`, `STAGED`, `VERIFIED`, `PUBLISH` (intent, before the rename), one rename into an absent destination, verification of the published folder, the receipt (the commit point), a shape check, `COMMITTED`.
- A failure before `PUBLISH` removes only what this attempt created and can still prove by identity (no hashing).
- **After a failure at or after `PUBLISH`, recovery never verifies, moves or deletes the stage, archive or published folder**: everything is retained (`RETAINED`, exit 5) and only the ownership-checked lock is released.
- The scheduled success path still renames, verifies and commits after `PUBLISH`.
- If a failure before `PUBLISH` cannot even be recorded in the journal (`ROLLED_BACK` or `RETAINED`), the attempt is left as interrupted: exit 5, never a retryable exit.
- A present payload folder or receipt is never success by itself: every other attempt must be provably inert, the receipt must equal the receipt recomputed from the recipe and be bound by the journal, and only then the full replay decides (`COMMITTED`, or `PANDORA_ROOT_DRIFT` with exit 1, nothing repaired).

| Exit | Meaning |
|---|---|
| 0 | committed (provisioned or replay verified), or check-only `SKIPPED` |
| 1 | refused: digest, drift, unsafe input, unsupported platform or volume |
| 3 | access refused by the source (needs a person) |
| 4 | network or deadline: rerun later |
| 5 | retained, interrupted, unknown, locked or failed cleanup; nothing is deleted |

**Manual resolution (deliberately not automated).** Interrupted, retained, unknown or locked states are never repaired by the tool. After checking that no process uses the root, either choose a new `--root` or remove this toolkit-owned private root by hand. A stale lock is removed by hand, never by age or process id. Up to 32 attempt folders are kept; more ask for a new root.

**Protection.** Any folder that holds the marker `SKYRIM-MODOPS-PANDORA-TOOL` (by logical or resolved ancestry) refuses the reports of `install-new-modlist` and `audit-new-trial`, and the global `--report` of every command, independent of configuration and checked again immediately before the report is written. A tool root may not lie in an MO2 or game folder, a cache, another tool root, or the configured MO2, game, saves and formal-saves folders.

**Not claimed.**
- A SHA256 is not authenticity: the executable is unsigned, the release is not immutable, no attestation was verified, the binary was not reproduced from source, and the embedded .NET runtime and 78 NuGet packages carry licenses that this project has not verified.
- The receipt records these as gaps (`HASH_IS_NOT_AUTHENTICITY`, `THIRD_PARTY_LICENSES_UNVERIFIED`, `RUNTIME_NOT_QUALIFIED`, `NOT_GENERATION_READY`, and more).
- Redistribution of the payload is not cleared and is out of scope.
- The [fresh-list launcher](NEW-MODLIST-LAUNCHER.md) now has a source-only provisioning entry that invokes `ensure-pandora --execute`; that entry has not been built, tested or run, and is not a qualified binary feature.
- Provisioning still does not invoke Pandora or establish generation readiness.

## S5a B1 — Synthetic SKSE staging and pending rollback

S5a B1 contains **no live game-root staging adapter**. The staging transaction
in `tools/skse_root_staging.py` accepts only a marker-owned synthetic root under
TEMP, with an S5-bound file plan and separate verified install-rights, Defender
CLEAN and native-admission receipts per file. It refuses occupied destinations
(including identical bytes), ambiguous paths or root identities, aliases,
unknown inventory entries and all target/protected-root overlap. The read-only
snapshot walker has fixed entry, byte and time caps and cannot claim a partial
snapshot was complete.

The dedicated `guard_skse_staging` requests
`autonomy.guarded_entry("launch", "observed_launch", ...)`. A distinct immutable
`R_stage` binds the staging intent, run, trial, operation, target identity,
snapshot and complete file plan. On PROCEED only, it writes a create-only
hash-chained journal and pre-arms the game-wide pending ledger **before the first
target write**. The journal records exact directory and file identities.
Rollback/recovery accepts only that `R_stage`, checks the full current
inventory, removes recorded exact-hash files and then only its own empty
identity-matched directories in reverse order. A missing event, a foreign child
or a changed identity leaves everything unproven and stops; no broad cleanup.

An outstanding stage cannot be bypassed by choosing a new trial, run or MO2
instance. `STAGED_AWAITING_ROLLBACK` can issue one durable, create-only trial
launch claim **only** for the same in-process run/trial/operation/`R_stage`.
`ROLLBACK_DEFERRED`, a used claim or any corrupt or ambiguous ledger blocks
all new acquisition, staging and launch. The generic launch-restore marker is a
separate guard and is never used to settle SKSE staging. An initial S5a
installation with no ledger container has no S5a live-staging capability;
once the stable ledger exists, the consumers require its exact marker and
resolved companions. S12 must provision and pin that same ledger before its
first separately reviewed live write.

The game-wide ledger has exactly one location,
`<local app-data known folder>\Skyrim-ModOps\state\skse-stage-ledger`, resolved
through the known-folder API (as the STOP file is), never an environment variable
(an unresolved or relative folder refuses with `S5A_INTERLOCK_UNKNOWN`). It does not depend on the
checkout, and staging, recovery and every interlock require that exact home; a
test redirects it only through a module-level hook that production never sets.
Operations are grouped by the game root's `[st_dev, st_ino]` identity, recorded
in each operation's `game.json`, never by path spelling. A resolved operation is
settled from ledger evidence alone: the snapshot, restored journal, recovery
receipt and post-snapshot are copied into its ledger folder before
`resolved.json`, so neither the TEMP journal nor the current target is read again.
`journal_dir` and the ledger home may not overlap the game root, real MO2,
instance, saves or profile roots, nor the formal-save baseline and the save
folders it names (unresolvable formal roots refuse), and the journal lies
strictly inside TEMP. Stage and the explicit recovery apply the same checks.
A game root replaced by a new inode cannot hide an unresolved operation: when the
identity group is clear, every other group is scanned for an unresolved operation
that recorded this very path (`STAGE_GAME_ROOT_REPLACED`). A settled row compares
its recorded paths lexically only.
Every refusal of a pending obligation surfaces as `S5A_PENDING_ROLLBACK` with the
underlying cause as its detail. An explicit `recover` also finishes a `RESTORED`
journal that has no companion yet (re-snapshot, equality with the pre-snapshot,
create-only writes, no deletion).

The legacy `update-cycle` route is covered too: `cmd_update_cycle` checks at
startup and `CycleRun.stage_runtime` checks immediately before its
Invoke-QaLaunch dispatch (a legacy MO2 with no bound game gets the strict
acquisition reading). `run_mo2_tool` starts generator tools, not the game, and
is not a launch. The launcher payload and required-module lists carry
`tools/mo2_instance_qualification.py`, `config/mo2-instance.schema.json` and
`tools/skse_root_staging.py`.

The qualification CLI has an explicit protective `recover` route, with
`--instance`, `--context`, exact `--receipt` (the staging entry receipt),
`--journal` and `--state-root`. It accepts only the configured toolkit-private
ledger and the synthetically owned root. A proven recovery prints
`modops.skse-recovery-result.v1` with `RECOVERED`; a DEFER returns a receipt
without a new journal write. An unproven input refuses without inventing a
recovery receipt. Neither a synthetic journal nor a recovery terminal grants
S5a QUALIFIED, a live staging claim, runtime acceptance or consent.

The B1 consumer additions in `modops.py` and `autopilot.py` re-read the
game-wide pending state at run startup, ownership handoffs, acquisition
dispatches and observed-launch boundaries. S5 runner and S5a checked-tree
bindings must be renewed on the final reviewed commit before any live plan.

For a legacy **non-launch startup or offline acquisition** whose MO2 has no observed gamePath,
B1 permits only a globally empty staging ledger (absent before the first
S5a operation, or present with exactly its original ownership marker).
Any ledger operation, including a resolved one, or any unreadable entry
refuses the acquisition. Missing game identity never admits staging or launch.

## S5a B2 — Owned VFS probe, NXM-1 exact gate, and launcher pending interlock

Slice B2 delivers the guarded, owned live VFS probe adapter, NXM-1 single-close
micro-handler validation, and the read-only launcher pending staging interlock.

### Owned VFS probe adapter (`run_owned_vfs_probe`)

- `run_owned_vfs_probe(instance_doc_path, observations)` in
  `tools/mo2_instance_qualification.py` operates under the strict owned-job
  contract through `trial_qa_native.NativeSession`:
  - Pins the four immutable inputs: wrapper script, `SkyrimQa.ps1`, probe
    script, and canonical instance document.
  - Separately binds the S5-pinned Windows PowerShell 5.1 executable image.
  - Spawns the producer in a new Windows job object (`CREATE_NEW`, kill-on-close,
    no breakaway) with a 150 s producer deadline, 60 s settle cap, and 1 MiB per
    stdout/stderr stream.
  - Rechecks all input pins upon completion and requires producer exit 0.
- `scripts/runtime/Invoke-Mo2Tool.ps1` adds the closed `QualificationProbe`
  parameter set accepting exclusively `InstanceDoc`, `InstanceDocSha256`, and
  `Out`. Arbitrary executable/tool arguments remain forbidden.
- `scripts/runtime/SkyrimQa.ps1` adds `Invoke-QaQualifiedVfsProbe`, which
  enforces dedicated root kind/id binding and reuses the named owned-mode
  primitives (`Enable-QaOwnedMode`, `Start-QaLineage`, `Start-QaOwnedMo2Process`,
  `Register-QaOwnedProcess`, `New-QaNxmState`, `Step-QaNxm`). It never invokes
  `Start-QaGame` or polls for a game process.
- `scripts/runtime/Probe-Mo2Vfs.ps1` requires mandatory explicit `-GameData`;
  registry game path discovery is completely removed. All outputs (`Out`,
  `Out.started`, `Out.error`) are opened exclusively with `FileMode.CreateNew`;
  any pre-existing file causes a pre-dispatch refusal (`VFS_OUTPUT_COLLISION`),
  never an overwrite.

### NXM-1 exact preflight gate and single close

- Before the owned producer is launched, `api.nxmhandler_error` must return
  exactly `2` (the absent handler state). A present handler (-1), other codes
  (3, 5), or unreadable registry state refuses immediately with zero children.
- In `SkyrimQa.ps1`, immediately before `Start-QaOwnedMo2Process`, the handler
  error state and applicability are re-checked; any drift refuses before MO2 starts.
- Only exact NXM-1 window criteria (matching dialog class, title, owner, and
  dedicated applicability) are permitted to issue a single `WM_CLOSE`. Unrelated
  dialogs, secondary closes, or fallback handler copies are forbidden.

### Terminal states and qualification

- Clean VFS probe execution produces `modops.mo2-vfs-receipt.v1` (`QUALIFIED`),
  binding exact process IDs, creation filetimes, image SHA256 hashes, bounded
  2-process lineage, profile list digests, and identical before/after protection
  inventories (`game`, `real_mo2`, `formal`, `nxm_ini`, `nxm_registry`).
- Pre-dispatch mismatches emit `NOT_QUALIFIED` (exit 2). Post-dispatch
  uncertainties, protection deltas, or cleanup failures emit `HARD_STOP` (exit 1).

### Launcher staging-pending interlock

- `tools/Launcher/Core.cs` (`StagingPending.Query`) provides an independent,
  fail-closed, read-only query against the game-wide staging ledger.
- `tools/Launcher/AutopilotPage.cs` consumes the query:
  - If a pending rollback exists, Start is disabled, the observed launch checkbox
    is disabled, and recovery guidance is displayed.
  - The interlock remains visible across launcher restarts.
  - A changed trial remains blocked until proven recovery completes.
  - Staging pending records are never routed to generic launch Restore.
