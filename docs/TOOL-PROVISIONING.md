# Bounded tool provisioning

`python tools/modops.py ensure-tools` verifies the configured `MODOPS_7Z` executable, or bootstraps the pinned portable 7-Zip package needed by archive extraction. `MODOPS_7Z_ROOT` selects the private managed root; otherwise it is `%LOCALAPPDATA%\SkyrimModOps\tools\7zip` (falling back to `%APPDATA%`). `ensure-tools --root <path>` provisions to an explicit root. To have later commands use that root, also set `MODOPS_7Z_ROOT` to it. The configured `MODOPS_7Z` continues to win whenever it names an existing regular file.

The bootstrap is Windows-only. It downloads only the two pinned HTTPS assets from the official `ip7z/7zip` 26.03 release, with fixed sizes and SHA256 values in `tools/modops.py`. Requests carry no GitHub token or other credentials. Transfer is capped to the pinned byte count and 90 seconds. The pinned `7zr.exe` is invoked as a bounded native process solely to extract the installer payload; the installer is never executed. The extracted `7z.exe`, `7z.dll` and license are checked against independently qualified exact size/SHA256 pins. If the archive format, extracted content or hashes differ, provisioning stops without trying the installer.

The managed directory is built in a unique sibling staging directory and atomically renamed into place. Its receipt binds source and output sizes/hashes. Replay rechecks every pinned byte and rejects extra files; changed, poisoned or unmanaged roots are preserved and never overwritten. Failed/interrupted staging directories are retained as evidence. The package files are not an authenticated signature chain: the hashes are audited project data, and GitHub HTTPS supplies transport.

`install` / `install-list` and `install-new-modlist --execute` share this lookup; ZIP remains Python-native. Dry-run never bootstraps (`7ZIP_MISSING_DRY_RUN`); check-only/read-only commands acquire nothing. Missing tools on non-Windows refuse before creating paths.

Bounds: pinned download sizes, 600 s / 32 MiB per native extraction, exactly three qualified regular outputs. Refuse links, reparse points, ADS, traversal and extra files. Mod-archive extraction limits remain separate; this bootstrap provisions no generator or other tool.

## Fixed baseline

`config/tool-manifests/baseline.json` is the closed, candidate-agnostic minimum for hardware capture, source discovery, catalogue processing and plan calculation: the pinned 7-Zip above, plus the standard-library Python that runs the toolkit (the interpreter is not provisioned). Nothing else is in it: no sorter, SKSE plugin, xEdit, behaviour, LOD/TexGen, shader/cache, animation or other generator tool, and nothing is installed because a possible mod might need it. Tools that selected candidates need are provisioned only after selection.
- `tools/toolchain.py` loads the manifest only when its bytes equal the SHA256 pinned in that file, requires closed keys, exact types, version, source URL, size, SHA256, license evidence and a baseline role, refuses a mod-conditioned or unlisted tool, and checks that its pins equal the ones in `tools/modops.py`, which stay the only pins in code.
- Provisioning runs `python -I -B tools/modops.py ensure-tools --root <owned root>` as a bounded child (kill-on-close job, 900 s, minimal environment) in a working directory it owns, with `MODOPS_7Z` naming a file that does not exist there. It never adopts a configured 7-Zip or changes a `modops.py` global. The `fixed_baseline` capability stays disabled. S0 checks precede setup, child launch, rollback and cleanup.
- A guard refusal after setup retains state and the lock. Safety-fact codes and `STOPPED` preserve the original exception; every other guard Stop becomes `HARD_STOP`, with its original code in `toolchain_guard_code` and retained-state evidence in `toolchain_retained`, alongside the original details. Refusal advice names `.toolchain-baseline.lock` and requires inspection, not automatic replay; the run is not reusable.
- The toolchain's own lock blocks provisioning and use even if a valid payload is present. A bare forensic `.7zip-stage-*` left by `ensure-tools` blocks new provisioning, but not read-only `PRESENT` confirmation or offline use of an otherwise valid baseline. Failed child outputs are preserved: the existing CLI supplies no creation-time file identities, so matching names, hashes or a post-failure listing are not deletion authority. Rollback removes only directly owned empty setup paths. Partial-cleanup records list completed removals and all remaining known setup paths (marker, workspace, lock and created parents); an unreadable path remains retained and is also marked `unverified`. Retained state is never repaired or replayed automatically.
- Sibling snapshots use `lstat` file identities on Windows, not `DirEntry.stat`'s zero file index. Unknown preflight identities refuse before native execution; changed siblings or unproven postflight state retain the lock and outputs.
- The bounded tool-use adapter admits only the fixed read-only listing recipe for the pinned source archive, with no arbitrary switches, external inputs or output paths. Tool bytes are re-hashed before and after each run, including open-handle and path identity checks. Workspace name collisions preserve the existing directory; observed output files are never adopted for deletion.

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
