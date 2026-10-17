# Native generation candidates — source-only, unqualified

**The new code has not been imported, parsed, compiled, built, tested or executed.** [Automation coverage](AUTOMATION-STATUS.md) remains incomplete. The commands and launcher controls below are source additions, not evidence that they work.

## Original managed host source variant (unavailable admission)

The original `tools/GenerationHost/` console project is a **distinct producer**, not the official executable and not v5. It targets `net10.0`, `win-x64`, non-single-file self-contained deployment. Explicit separately qualified source-root/project properties are required; no build, restore, download or provisioning occurs in product operations. Its framework/runtime and all transitive dependencies still require real closure qualification. No package lock or compiled hash has been invented.

Preparation, execution and packaging accept only the **paired** `--engine-host-root` and `--engine-host-admission` inputs. They select the fixed `pandora-4.4.0-beta-modops-host-v1` recipe. `ensure-pandora` remains the unchanged official-v4 asset authority. The separate admission registry in `generation_host.py` is intentionally **empty**: unknown admission refuses before context/report creation, clone, intent or launch. There is no approval flag, environmental host default, old executable admission inheritance or automatic READY upgrade.

Host preparation has its own identity and exact receipt schema, binding the asset receipt, materialization/source-mode observation, separate admission/deployment/build/loader identity and original producer source bytes. It preserves the existing ABSENT/owned-transaction/READY-replay grammar. READY means only file-context completeness. The deployment is bound during preparation and staged separately as `run/host` only in a fresh execution. Assets remain `run/app`; the immutable facade uses the explicit owned paths, never process identity, desktop bootstrap or mutable defaults.

The host verifies all four direct provider lists against metadata bytes and the complete canonical catalogue before assigning active/priorities.
- Its fixed ordering is asset built-ins followed by private Data entries, each canonical within its provider group.
- It sets invariant culture, constructs only the public scoped patch graph and release exporter, awaits initial preload and exactly one real `EngineRunner.RunAsync`, captures the typed boolean plus nullable diagnostic Message and diagnostic Duration, then finalizes factory/container/evidence before exclusively publishing a durable terminal.
- No desktop UI finish or detached post-run preload is observed or claimed.
- `diagnostics_complete` covers the bounded owned console sink and returned Message, not desktop/global logger lifecycle.
- Diagnostic strings never authorize completion.

The outer transport pins all deployment and resolution-affecting files through deny-write/delete handles and hashes **through those handles** before child creation.
- Separate streaming limits preserve the small request/helper lock bound.
- File and ancestor identity pins remain held through owned-tree cleanup and independent unconditional protection/control postflight; postflight runs even when raw host evidence cannot be parsed.
- If owned cleanup cannot be proved, jobs and producer handles are retained for the coordinator's remaining lifetime rather than knowingly unlocked; process-shutdown/kill-on-close behavior remains an explicit runtime-qualification gate.
- The clean environment and Windows jobs are not a sandbox.
- A manifest's self-declared qualification does not qualify optional probing or pre-managed-entry loading: exact registered loader-closure and Windows-system dependency qualification remain prerequisites, currently unavailable.

Raw `engine-outcome` stage/diagnostic/partial/terminal files are retained outside generated output. The same strict typed-outcome predicate gates fresh output publication, completed reobservation, package capture and host-native provenance reobservation. Torn, missing, duplicate, mismatched or oversized evidence, false engine result, exception, interrupted/forced termination, disposal or diagnostic failure refuses completion and retains the attempt. Success is only `HOST_SEQUENCE_COMPLETE_OUTPUT_UNQUALIFIED`; every generation/runtime/acceptance/authority flag remains false. Lower-level silent skips and all existing graph/input/table/format/rights gaps remain.

Host execution/package schemas are distinct.
- Artifact intake explicitly recognizes the host package, applies the existing separate native-format/native-intent review gates, and passes its unchanged manifest to strict native provenance validation; schema recognition is routing, not approval.
- Native provenance reconstructs both host inputs and their protected roots, independently preserving `--game-data-provider` and the explicit `--packed-inputs` / effective `--max-packed-mib` choice.
- Carry authority still comes only from the freshly reverified typed source manifest and unchanged streaming proofs.
- Legacy execution is refused before launch and old receipts are historical/outcome-unqualified, not new package sources; recognizing the legacy native tag does not synthesize the host outcome required by initial admission.
- Existing launcher/other consumers are not automatically upgraded by this source slice.

**Mechanical pin check:** the pins `WRAPPER_SIZE`/`WRAPPER_SHA256` and `HELPER_SIZE`/`HELPER_SHA256` in `generation_native.py` equal the current `Generation-Native.ps1` and `Bounded-Native.ps1` files (a deterministic measurement). Matching pins and passing static/synthetic checks do not qualify SDK/restore/source/runtime/build identities, rights, loader behavior, output semantics or owned-process runtime behavior. The host remains runtime-unqualified and unaccepted.

## Historical desktop design — not current execution authority

The following retained descriptions document the earlier desktop candidate design. They do not override the original-host branch above or restore legacy launch/package authority.

## Separate preparation, execution and inspection

`ensure-pandora` provisions the pinned tool without running it. `prepare-generation-context` creates a receipt-bound lexical `game/Data` projection and an empty game stub; its receipt still does **not** authorize execution or establish full game/VFS closure. Its optional `--admission` forwards the exact generated-table intent to the source materializer audit.

`run-generation-context` adds a **separate, scoped candidate-execution transaction**:

- Inputs: `--target-mo2`, `--receipt`, the exact `--candidates`, optional original `--plan` and source `--admission`, `--materialized-root`, `--pandora-root`, `--gen-root`, `--execution-review`, `--formal-baseline`, and a short, absent `--execution-root` with an existing parent.
- `--describe-admission` (without a review, `--execute` or `--inspect-completed`) reads real prepared source/protection facts and reports the exact required review bindings. It creates no execution root, review or evidence. Its state is `REVIEW_REQUIRED`, not an approval; this avoids needing fabricated placeholder review input just to learn the required hashes.
- Otherwise, without `--execute`, it checks an actual source/review/protection set without creating an execution root or spawning a native process.
- With `--execute`, it exclusively creates a new private root and copies the pinned tool and receipt-known inputs there. It never runs in or modifies the committed preparation tree, original tool payload, installed trial or formal saves.
- `--inspect-completed` reobserves a completed root read-only. It cannot be combined with `--execute`; it never repairs, resumes or replays a native process. A lock, interrupted/retained journal, changed source/protection bytes or changed output refuses inspection.

The launcher has a separate card for provisioning, context preparation, review-binding description, admission inspection, candidate execution, completed-output reobservation and private output packaging. These are fixed commands, not editable shell text. They do not automatically retry a failed/retained native attempt or advance the fresh-list pipeline into installation. New source modules and the wrapper are on the build payload's required-file allowlist; no build has run.

## Built-in mod code collisions are refused

The pinned Pandora app loads its own mods first and keeps the first of two mods with equal codes (`ModService.RefreshModsAsync`, `DistinctBy(Code, OrdinalIgnoreCase)`), so a materialized mod whose code equals a built-in code would be dropped silently. In the shared `gx_inputs` path, which every context creation, check, replay and execution consumer uses, `gx_code_collision_guard` therefore refuses such an input with `GENERATION_CODE_BUILTIN_COLLISION` before any context is created or accepted. Nothing is renamed, disabled or selected.

The built-in codes are the real loader identities, never a folder-name guess (`gx_builtin_identities`).
- The files are found by the loader's folder rules in the pinned source text (a direct child folder of `Nemesis_Engine/mod` holding `info.ini`, or of `Pandora_Engine/mod` holding `info.xml`) in the selected pinned recipe's own inventory, and each one is then read by future product code from the already verified tool payload (`tool["payload"]`): only the recipe-listed path, below plain folders, as a plain single-link file, once, at most 4096 bytes each and 8 files in all, charged to a byte budget (32768 bytes for these reads alone; `gx_inputs` creates one shared allowance with the template graph and conditional animation-table reads, see the guard sections below, or takes the optional `budget` and `deadline` arguments, whose positional signature is unchanged) and a 60 second deadline, and its size and SHA-256 must equal the recipe's.
- A missing, changed, oversize or unmodelled file, a recipe that names no such file and a malformed inventory are refused with `GENERATION_BUILTIN_CODES_UNKNOWN`; an empty set is never assumed and nothing is skipped.

- **Pandora format** (`PandoraModInfo`, `PandoraModInfoProvider`): the code is the XML attribute `code` of the root `<mod>`, and `"Default"` when the attribute is absent; the folder name plays no part. The modelled domain is UTF-8 (optionally with a BOM, and an XML declaration of version 1.0 with UTF-8), no DTD or entity declaration (the loader prohibits DTDs), a root `<mod>` in no namespace with no attribute but `code`, and at most one text-only `<name>`, `<author>` and `<site>` child each. Any other structure, namespace, attribute, nesting or encoding is refused rather than guessed.
- **Nemesis format** (`NemesisModInfo.ParseMetadata`): the code is the folder name only when `name`, `author` and `site` are all present; a built-in `info.ini` that lacks one is refused, since the loader would code it `"Default"`.
- **Materialized Nemesis inputs**: the same rule is enforced by `gx_expected_mods`, which every creation, replay and execution consumer runs over the copied `info.ini` files: a missing `name`, `author` or `site` is refused with `GENERATION_INFO_IDENTITY` (a mod without one would silently become `"Default"` and could merge with another), and so is a duplicate key (the loader throws and drops the folder's mods).
- **`info.ini` syntax** (`gx_ini_parse`): lines end at CR, LF or CRLF only; the key is the text before `=`, trimmed and lowercased. Refused instead of guessed: a NUL byte, invalid UTF-8, a line with more than one `=` (the loader cuts the value there), a key outside printable ASCII or holding an uppercase `I` (the loader's `ToLower` and `Trim` follow the culture and Unicode whitespace), and a repeated key. The value is trimmed with the .NET whitespace set. Translated display names are not restricted.

Code identities are compared only on one domain: 1 to 64 printable ASCII characters, case-insensitively, over the validated built-in codes and the validated materialized folder codes.
- A code outside it, built-in or materialized, is refused with `GENERATION_CODE_IDENTITY_UNSUPPORTED`; no equivalence between the engine's `OrdinalIgnoreCase` and Python's Unicode tables is claimed.
- This restricts code identifiers only.
- The recipe digest and the toolkit hash, which pins this parser, enter the context identity (unchanged), so earlier contexts are not reused.
- The metadata files' paths, sizes and hashes are not bound by the recipe digest: they are bound by the toolkit hash, which contains the pinned recipe table, and by the inventory hash of the verified tool receipt.
- The validated built-in rows (`cin["builtin"]`: format, path, size, SHA-256, code) are an in-memory input, re-derived and re-verified on every invocation; they are not stored in `context.json`.

This source remains runtime-unqualified.
- Invalid metadata and syntax remain explicit refusal tests; no guard or regression was weakened.
- Passing checks are not evidence of real payload suitability or runtime PASS.
- Known open limits: a key with an uppercase `I`, a line with two `=`, a non-ASCII code and any other unmodelled structure are refused, so some inputs the loader would accept are refused here too.
- The whole new-modlist flow is not complete.
- The guard changes no provider, rights, schema, permission or admission rule.

## Admission is not inferred from preparation

The distinct review schema is `modops.generation-execution-review.v1`, with exactly `schema`, `scope`, `bindings`, `residual_risks` and nonempty hash-bound `evidence`. Scope is `isolated-lexical-generator-candidate-only`. Bindings include the preparation receipt/identity, tool receipt, source inventory, recipe, immutable formal-save baseline, producer source files, receipt-known source modification rights, the exact private execution root and execution/resource bounds. A review for one destination/bound set cannot authorize a different-root retry. The command reports its required bindings; it never manufactures the review or rights evidence.

Every contributing source candidate must have modification rights allowed with evidence in the original receipt-bound catalogue. An execution review cannot override unknown/denied source rights. The review retains explicit residual risks: lexical inputs are not full game/VFS closure; the pinned binary is unsigned and not reproduced; its third-party licenses/redistribution remain unverified; environment/job controls are not a sandbox; output needs separate format, rights and runtime admission. Review declarations are explicit inputs, **not authenticated signatures or runtime verdicts**.

## Owned execution and protection

`tools/generation_execution.py` checks guarded processes through bounded OS enumeration, snapshots protected MO2/game/source/user namespaces and compares every formal save against the existing baseline. It never replaces that baseline. A shared protection hash budget must reserve the complete postflight before execution starts. The snapshots include absent paths and empty directories and reject links, hard links, special entries, case collisions and unstable observations. These are detection inventories, not rollback copies.

One exclusively created root owns one attempt. A lock, creation ledger and journal precede native execution. The `NATIVE_INTENT` event is durable before the spawn attempt. The private run is ledgered and verified before execution. Raw host stdout/stderr and exit/accounting facts are persisted before success assertions. Postflight still runs after native failure or timeout with its own bounded time allowance. Every post-creation failure retains the attempt; only its identity-and-byte-checked lock may be removed. No failed root is automatically reused or deleted.

The marker name is shared with generation-root protection, but its execution schema differs from preparation. Existing report/root guards therefore protect the new tree while the preparation reader cannot mistake it for a preparation receipt. `execution.json` is written after its evidence bindings; inspection also requires the exact terminal journal and no lock.

## Native transport

`scripts/development/Generation-Native.ps1` pins the official Pandora entry executable and the unchanged `Bounded-Native.ps1`. `tools/generation_native.py` pins the wrapper/helper/request with deny-write/delete handles, starts fresh Windows PowerShell with `-NoProfile` suspended, assigns the existing kill-on-close job and resumes it. Compiler work is inside the outer job too.

Both host and native child use a closed environment rooted in the disposable run. The wrapper clears its own environment **before** loading the helper/compiler. OS paths come from OS APIs, not inherited `PATH`. The fixed native argv is:

```text
--tesv <run>\game --output <run>\output --auto_run --auto_close
```

The working directory is `<run>\cwd`. `--auto_close` is separately source-grounded; the old non-authorizing preparation argv snapshot is not silently rewritten into execution permission.

Inner timeout: 1–1,800 seconds, with each output stream capped at 1 MiB. Outer startup/compiler allowance: 120 seconds; outer stdout cap 16 MiB for JSON escaping, stderr cap 1 MiB, plus bounded cleanup waits. A sampled live tree/free-space monitor terminates the job on exceeded bounds, links or unsupported entries; **sampling is not a hard disk quota and can be overshot between observations**. Natural empty-job observation is distinct from forced final cleanup.

## Post-native observations

`tools/generation_output.py` observes output twice under bounded hashing, identity and exact-membership checks. It caps output at 200,000 entries, 2 GiB and 150 UTF-16 units per relative path, rejecting unmodelled empty directories and drift. Scratch namespaces are separately bounded and retained.

The retained upstream source establishes that Pandora serializes `Settings.json` and `ActiveMods.json`. Only identical parsed controls, plus the explicit default `app.theme = 0`, are admitted after serialization; membership, priority, activation, paths and other settings cannot change. Original and resulting control hashes are both recorded. The only extra app-side file allowed is the source-modelled `Engine.log`; all original payload/input-copy identities and bytes remain checked.

The output `Engine.log` must have no error/fatal diagnostics and must contain the expected success-branch mod observations. The UI-only `Launch finished ...` message is **not** required in the file log: the retained NLog configuration excludes it. `Pandora_Engine/PreviousOutput.txt` must name exactly the observed nonempty set of exported `meshes/*.hkx` candidates, never external paths. These observations do **not** validate Havok semantics or animation correctness.

Completed output is `BUILT_UNVERIFIED`; read-only reobservation is `REOBSERVED_UNVERIFIED`. Readiness/acceptance flags remain false and the command retains an output-admission human-action gate. It does not install, activate, promote or claim runtime PASS.

## Mandatory animation-table semantic reobservation (source only)

Execution calls `gx_inputs(..., native_output_expectations=True)`: the already-built graph and routed groups are reused, both pinned templates are parsed, and the existing input guards optionally collect private ordered baseline and injection projections.
- Ordinary preparation retains conditional reads; it does not start reading both templates unconditionally.
- Header/assets, clip and motion fields, triggers, set paths/names, conditions, attacks and every baseline CRC triplet are retained in order, including unloaded animation projects and duplicate baseline records.
- These projections are transient `cin` data, not a new receipt/schema/report, CLI, permission or giant serialized record.
- The integer return contract of `gx_animation_set_entries` and the populated-input/zero-recipient refusal remain intact.

`generation_output.collect` now requires that verified context and **both exact** rewritten members:

- `meshes/animationdatasinglefile.txt`
- `meshes/animationsetdatasinglefile.txt`

After exclusive cleanup/protection checks and the quiescent double inventory, each table is freshly reread as a bounded plain single-link file against its observed size/SHA-256, below a complete pinned/check-before-and-after ancestor chain.
- Owner-kind/root/path/size/hash cache keys keep template, source and actual-output bytes separate.
- The consumer parses and compares before returning an observation, writing its observation evidence or committing the native terminal receipt.
- It is mandatory at both fresh native collection and completed-run inspection sites; no semantic opt-out or caller PASS flag exists.
- Package capture traverses that same **fresh** completed-run reobservation and requires both members before any package write; a stored receipt cannot lend a previous comparison result.

The input phase retains its existing shared budget/deadline.
- The later collector reserves 64 MiB from its supplied total alongside the existing two-tree hash allowance, once, without refilling either bucket.
- A fresh post-native/reobservation table state then enforces 4 MiB/file (also checked before the first inventory hash), 64 MiB local reads, aggregate 200,000 lines/100,000 records and 60 seconds or the caller's earlier deadline; it is not an expired pre-native timer carried across a long native run.
- Counts are bounded before loops, scans/records are charged, CRC byte work and comparisons are capped and deadline-checked, and logical recipient-triplet expansion is reserved before constructing it.
- Entry paths remain data only, never filesystem lookups.

### Strict native writer framing

The actual-output parsers deliberately do not inherit arbitrary template inter-section/trailing-blank tolerance. Equivalent CR, LF and CRLF endings are accepted as line-ending normalization, not byte-identical writer certification; no other unexplained separators or trailing blank lines are accepted.

Animation output retains project names/order with `.txt` and complete headers.
- At least one asset is required.
- Animation counts must account for `3 + A` header lines and `7 + T` lines per clip including its one empty separator.
- Flag `0` is supported only with zero clips and no motion section.
- Flag `1` supports clips and its bound motion section; zero clips require exactly one extra empty join line **outside** the declared animation count.
- Each motion contributes `4 + nT + nR` content lines and one counted empty separator; a zero-block motion section declares `0` and requires exactly one empty line outside that count.
- Translation/rotation strings remain exact syntax-domain text, not validated geometry.

Known zero-asset headers and flag-`0` headers with clips refuse as `UNSUPPORTED_WRITER_LAYOUT` in expectation construction, before clone/native work: the known source writer emits inconsistent framing for those shapes. The consumer neither repairs their output nor tolerates miscounts. Set output retains project paths/order, set names/order, exact `V3` and the complete nested trigger/condition/attack/info grammar, with **no extra record separators**. Zero sets emit only their count; empty opaque strings still occupy a line, including zero-clip attack framing.

### Exact numeric and CRC projection

A shared original integer/rational converter projects template, source and observed numeric fields directly to finite binary32 bits, without Python float/binary64 double rounding, float packing or epsilon comparison.
- Input decimal syntax remains unchanged.
- Output additionally permits bounded `E`/`e` exponent notation with optional exponent sign: total lexeme/coefficient bounds are 128 characters/digits, exponent width is at most three digits and absolute explicit exponent at most 128, checked before integer/power construction.
- Nearest/ties-even rounding handles carry, subnormal boundaries, underflow and overflow explicitly.
- Lexical minus is retained for exact zero and underflow-to-zero; positive and negative float zero compare **different bits**.
- Integer `-0` normalizes to integer `0`.
- Legitimate decimal/exponent spelling differences may compare equal only through identical binary32 representations.
- NaN, Infinity, leading plus, surrounding whitespace, commas and nonfinite rounding refuse.

Nonempty modeled set injections are supported; there is **no CRC-only blanket refusal**. Original direct reflected CRC-32 arithmetic uses width 32, initializer `0`, reflected polynomial `0xEDB88320` (normal `0x04C11DB7`), input/output reflection enabled and final XOR `0`. Source-bound little-endian result bytes and Windows x64 uint conversion yield that numerical remainder without another reflection, complement or byte swap. No library tables, generator or default ZIP-CRC convention is substituted.

For each validated entry, split at the last backslash, exclude that separator from the directory, remove only the final filename extension (preserving earlier dots), ASCII-lowercase directory and stem separately, and encode each as ASCII without BOM/terminator.
- The appended triplet is directory CRC, stem CRC and fixed extension integer `7891816`; no prefix, path resolution or alternate extension value is invented.
- Each recipient retains its exact ordered baseline triplet prefix and then the source file's ordered appended triplets.
- Duplicate CRC values and multiplicity are preserved, even when distinct paths collide or a new value equals a baseline value.
- Neither ordinary set equality nor unordered multiset equality substitutes for the required order.
- CRC equality is encoded-table equality, not unique path identity, collision resistance, path existence or binary correspondence.
- The pinned dependency's source facts close this arithmetic model, not resolved-package/bundled-DLL identity or whole-project licensing.

### Preservation and failure scope

Baseline project/set membership and order, complete baseline clip/motion prefixes, integer IDs, bit-projected floats and opaque strings must remain intact. Modeled added clips match unique project/name and complete content; their append order or allocated values are not predicted. Each observed injected clip must share its ID with its matching motion, use a globally unique new ID in `0..32767`, and avoid **all** baseline clip and motion IDs. Added motions are matched through those paired IDs, not incidental order. Header assets, triggers, motion text and baseline set content cannot change. Source-entry order controls each recipient's CRC append sequence, including repeats.

Missing/changed baseline or modeled records refuse with `GENERATION_OUTPUT_TABLE_MISMATCH`; unsupported syntax/framing and unexplained additions/transformations use `GENERATION_OUTPUT_TABLE_UNSUPPORTED`; bounded-phase exhaustion uses `GENERATION_OUTPUT_TABLE_LIMIT`.
- Well-framed extras never bypass modeled-preservation checks and are never presumed to be FNIS/OAR activity.
- Semantic failure prevents observation publication/terminal commit/package writes and follows existing retained-attempt or inspection-only failure behavior; raw native/postflight evidence and cleanup rules are unchanged.
- Existing `PRODUCERS` already binds every changed Python module's exact source hash; no new identity formula or old-context waiver is introduced.

All observation/receipt schemas, inventory hashes, journal/replay/ownership/protection/durable-intent invariants, native environments, rights and retained gaps remain unchanged. `format_qualified`, generation/runtime readiness and acceptance remain false; states remain unqualified. This bounded table comparison is not complete animation/engine/Havok correctness, clip-to-behavior binding, full game/VFS closure, source/binary correspondence, license/rights admission, runtime usability or owner acceptance. This is source implementation only, not an executed/tested/qualified result or clean-room/legal certification.

## Private package bridge

`package-generation-output` uses the same source/review/context arguments plus an absent `--package-root`. It first performs the complete read-only reobservation above, never native replay. Without `--execute` it reports package scope only. With `--execute` it creates a separate root, deterministic ZIP_STORED archive, unreviewed catalogue and manifest-last `modops.native-generation-artifact.v1` record. It never changes the completed execution root.

Only the exact registered `meshes/*.hkx` candidate set and **both mandatory, freshly semantically reobserved** animation-data text tables are packaged.
- Logs, control files and the absolute-path export registry are excluded.
- Unexpected output files refuse packaging.
- The bounds are 4,096 members and 1 GiB of member bytes (below the standard library's non-ZIP64 threshold), with streamed source hashing, bounded ZIP framing before parsing, and member readback.
- Exact source id/version dependencies are retained, capped at the existing catalogue's 64 dependency rows; unknown rights, runtime facts, resources and rankings remain unknown.
- Packaging does not assert Havok format validity or redistribution permission.

## Gated fresh-list stage orchestration (source only)

An optional immutable formal-baseline input enables private native stages in the existing launcher run. The original full audit still must report PASS before materialization; no audit blockers are silently removed. Stages provision a private tool, prepare the context and describe real review bindings, then stop. A real review can be attached for read-only backend admission; this still cannot launch native code.

`pipeline_not_autorun` remains true. A **separate explicit one-invocation action** is required after admission. Its authorization expires after five minutes and an unconsumed authorization is revoked on load/restart. Invocation intent is saved before attempting to start Python. An ambiguous interrupted attempt may only request completed-output inspection, never automatically invoke again. Failed/retained attempts remain stopped, not repaired or retried.

Exact verified `BUILT_UNVERIFIED`/`REOBSERVED_UNVERIFIED` observations may advance only to private packaging and other selected isolated producers. Their NEEDS_HUMAN status is retained, not renamed runtime PASS. Package selection copies the source receipt/catalogue/request paths into the separate-trial review form, clears the old artifact review and does not inherit native invocation authority. There is no automatic activation or original-profile promotion. These C#/Python connections are unbuilt, untested and under bounded source review.

## Advisory input coverage in the preparation report (source only)

`prepare-generation-context` adds an `input_coverage` object to the `generation` section of its stage report. It is computed in memory from the already verified tool and source inventories, before the context is prepared, and reads no file, hashes nothing and parses no content. It is an **inventory**, not a semantic closure: `status` is `INVENTORY_ONLY`, `semantic_closure` is `UNVERIFIED`, and `authorizes_generation` and `runtime_verified` are false.

- `binding` repeats the existing gid and the tool and materializer receipt hashes; it adds no identity, path or provenance.
- `tool_inventory` is the file and byte count of the full selected-tool inventory. It is not a count of template inputs.
- `trial_inventory` has one row per trial root (`Nemesis_Engine/mod`, `Pandora_Engine/mod`, `meshes`) with file and byte counts of the source inventory under that exact root plus a slash, so a sibling such as `meshes2` is not counted. A count may be zero and says nothing about content.
- Four semantic rows (tool-template-dependent input, HKX project and FNIS discovery, alternate animation and OAR optional slots, external game, archive and USVFS inputs) are all `UNVERIFIED`. The optional-slot row is `UPSTREAM_OPTIONAL_OR_CONTEXT_DEPENDENT`; the others are `UNRESOLVED`. No row can read as present, missing, required or complete from an inventory alone, because the tool derives some file names from content and may skip missing optional animations without an error.
- `gaps` repeats the existing context gaps unchanged, and the top-level report gaps are unchanged.

A check-only `ABSENT` state only analyses the verified inputs supplied to it; it is not proof that a context exists. No readiness flag, receipt, journal or identity formula changes. Editing `tools/modops.py` changes the toolkit self-hash and therefore every future gid, so an existing context is not assumed reusable. This code is source-only: it has not been executed, tested or qualified at runtime.

## First-level template references in the preparation report (source only)

`prepare-generation-context` also adds a `template_references` object next to `input_coverage` in the `generation` section. It comes from a separate small helper (`gx_template_references`); the pure `gx_input_coverage` helper above is unchanged and still parses nothing. The helper runs after the tool, source and input checks and before the context is prepared, so a refusal happens before any context write. This report helper is used only by the preparation report; the separate template graph guard described below runs in the shared input path of every consumer. The report is never part of a context receipt, identity formula, replay match, native review or readiness rule.

What it reads: only the one list the pinned recipe names, `Pandora_Engine/Skyrim/Template/vanilla_projectpaths.txt` (declared size 1908 bytes, no fallback name, archive or default), from the already verified tool payload.
- The recipe entry must have a bounded size (at most 65,536 bytes) and a canonical SHA-256.
- This helper reads the file once through the existing plain single-link reader below plain folders, with the folder identities checked before and after, and its length and SHA-256 must equal the recipe **before** anything is parsed.
- This helper does not stat, open or read any referenced HKX file, run any selected-tool executable or mutate anything; these statements are about the inspection helper only, not about the whole command.
- The earlier full selected-tool verification in the same `prepare-generation-context` run hashes every payload inventory entry, including this list and the Template HKX files; those hashes are byte-integrity checks, not reference parsing or a semantic closure.
- The built-in metadata reads, template graph reads, conditional animation-table reads and this one list share a budget of `GX_BUILTIN_BUDGET + GX_GRAPH_BUDGET + GX_TABLE_BUDGET + 65536` bytes and a deadline of the built-in 60 seconds plus the graph's 60 seconds plus the tables' 60 seconds.
- The graph and table phases additionally enforce their own tighter 60-second bounds; parsing and inventory lookup check the deadline too.
- A supplied tighter allowance is never replenished; no existing whole-tree, copy or native limit changes.

Supported subset, derived from the pinned loader's observed behaviour and not copied from it: UTF-8 with an optional initial BOM, decoded strictly and then required to be ASCII; lines split at CRLF, LF and CR only; lines of only ASCII space, tab, vertical tab or form feed are skipped; no comment markers and no trimming of other lines.
- Each nonblank line is one relative `.hkx` path with slash or backslash separators, at most 259 characters; at most 1,024 lines and 1,024 references.
- Absolute, drive, UNC, traversal, stream, device-name, wildcard, short-name (`~digit`), dot, empty-component, control-character, leading or trailing space and trailing-separator forms are refused, as is a repeated normalized target.
- Anything outside the subset **refuses preparation** with a clear error; that is a support refusal of this inspection, not a proven upstream format error.
- A missing, malformed or oversized recipe entry, or a list that is missing, unsafe or changed on disk, refuses the same way.

What it reports: `status` is `FIRST_LEVEL_INVENTORY_ONLY`, `semantic_closure` is `UNVERIFIED`, and `authorizes_generation` and `runtime_verified` are false, even for an empty or all-present list (an empty supported list says so explicitly and stays `UNVERIFIED`).
- It binds the gid, the tool receipt hash and the list path, size and SHA-256, and keeps the recipe's declaration separate from what was observed.
- Each row keeps the source line number, the original text, the normalized relative target and an `inventory` value, `PRESENT_IN_VERIFIED_INVENTORY` (with the matched inventory path, size and SHA-256) or `NOT_IN_VERIFIED_INVENTORY`, plus counts.
- References are resolved lexically below `Pandora_Engine/Skyrim/Template` against the verified recipe inventory only, with ASCII-only case-insensitive matching; two inventory names that differ only in ASCII case refuse, and a non-ASCII inventory name is never promoted to a match (it is only counted as outside the match domain).
- Membership in the inventory is **not** presence on disk and not a native result.

Remaining gaps stay explicit: the character, skeleton and behavior files an HKX project names, the behavior-directory graph enumeration, FNIS and OAR content-dependent discovery, project identifier collisions and transitive semantics (path uniqueness is not evidence of them), external game, archive and USVFS inputs, and runtime. None of this is closed by a text-list inspector. The existing `input_coverage` rows and context gaps are unchanged, and no check result authorizes native execution or weakens a review gate.

A check-only `ABSENT` state still means no built context; this report observes the supplied verified tool inventory and one byte-bound list, and is computed before preparation, so it is an input observation and not proof of post-native state. Existing clone verification still checks bytes on publication, and the report grants no replay, ownership or permission. Editing `tools/modops.py` changes the toolkit self-hash and therefore every future gid, so an old context is not assumed reusable. This code is source-only: it has not been executed, tested or qualified at runtime, and the overall functionality is incomplete.

## Template graph guard in the shared input path (source only)

`gx_inputs`, which every context creation, check, replay and execution consumer uses, now runs `gx_template_graph` and `gx_graph_target_guard` right after `gx_code_collision_guard`.
- A refusal is raised before any context writer runs; nothing is skipped, renamed or selected, and a malformed, missing or unsupported project is never turned into success.
- The result is in memory only and is not stored or returned: no schema, journal, receipt, permission, gap, readiness flag or identity formula changes (the toolkit self-hash changes, so an older context is not valid under it).
- The report above (`template_references`) stays a separate first-level inventory report with its own gaps; this guard does not close any of them.

- **Reader (`gx_hkx_strings`).**
  - An original bounded standard-library reader written from described format facts, never from another implementation, over bytes that were already verified against the pinned recipe's size and SHA-256.
  - It runs no native program and builds no objects.
  - It follows only the string chain of one project file (root container, first variant, project data, project string data, one character file name) or one character file (the same, then character data, character string data, rig name and behavior file name), and checks only what that chain needs.
  - Supported: the 8-byte magic, file version 8 or 11, 8-byte pointers, little endian, three sections, layout string `hk_2010.2.0-r1`, a section table offset of -1, 0 or 16, a section table and extents `[data start, data start + export offset)` that fit the file without overlap, ordered offsets, local fixup records of 8 bytes and global and virtual records of 12 bytes (`floor(length / size)` records, the remainder and any suffix of whole-`0xff` records being padding, a repeated source refused, the import and end words never used), a class name table of signature, `0x09` and a NUL-terminated printable ASCII name of at most 128 bytes followed only by `0xff` padding, a root object at offset 0 named `hkRootLevelContainer`, an 8-byte prefix before every followed object body, zero pointer slots with the required fixups (a string slot that is not followed may carry only a local fixup, never a global or virtual one), array headers whose capacity word equals the count with bit `0x80000000` set, exactly one root variant and exactly one character file name, and string slots that reach a NUL within 259 bytes of printable ASCII without edge spaces.
  - Fixed limits: 8 MiB per file, 64 MiB of graph reads (also charged to the caller's shared budget), at most 100,000 fixup and class records per graph, at most 2 x 1,024 project and character reads and a 60-second graph deadline.
  - These are policy limits, not measured payload suitability.
  - Any other layout refuses with `GENERATION_TEMPLATE_GRAPH_UNSUPPORTED`; that is a support refusal, not a proven upstream format error.
- **Graph (`gx_template_graph`).**
  - Every line of the pinned project list must name an inventory member (an absent entry is refused, not skipped) and the supported list must name at least one project.
  - The project identifier is the list file's stem with its case kept, the project folder name is the line's parent component, and the character, rig and behavior files are all joined below the project's own folder and must each be exactly one inventory member.
  - The per-project table is built in the order: the behavior folder's direct `.hkx` children by lowercase stem, then the skeleton and character stems only when absent, then `<identifier>_skeleton` and `<identifier>_character` exactly, where a collision refuses.
  - A repeated identifier (ASCII case-insensitive), more than two projects with the same project-file folder, a non-ASCII name in a behavior folder, an extension that starts with `.hkx` but is longer, and two keys of one project that are equal under ASCII folding refuse.
  - Projects that only share a folder name or a file key are not an error: they are claimants, listed in list order, and are compared only when an input uses that key.
  - An uppercase ASCII `I` in a list file or folder name, a resolved character, rig or behavior name, a behavior folder file name or a mod folder name refuses, because the engine's lowercasing follows the process culture and is not emulated (the same limit as the `info.ini` key rule).
- **Target guard (`gx_graph_target_guard`).**
  - Every file of the materialized inventory below `Nemesis_Engine/mod/<code>/` is accounted for or refused with its exact path: a mod-root file other than `info.ini` refuses.
  - For each top-level mod folder, the pack-file branch applies when its lowercase name is an exact key of the first project in list order that holds that folded key (a later project that alone holds the exact key refuses); all projects holding the key must resolve it to the same template file.
  - Otherwise the project-folder branch applies when the name is a known project folder name: every child folder must be an exact, case-sensitive key resolving to one template file for all projects of that folder name, and a file placed directly in the project folder refuses.
  - Only after both graph branches fail, exact lowercase `animationdata` and `animationsetdata` prefixes are grouped for the conditional checks below (set-data prefix first); a fold-only match refuses because the loader drops it.
  - Files and represented directories, including empty children, are accounted for.
  - Plugin folders, names with `~` and every other unmatched folder still refuse as unmodelled.
  - Inside a resolved target only direct files are accepted, as "target resolved, contents not read"; a deeper folder refuses.
  - FNIS, OAR and meshes inputs stay unmodelled and keep their gaps.
- **What a pass means.** Only that no unresolved or ambiguous target was found in the modelled domain. The pinned engine fully deserializes every behavior folder file, the skeleton and the other objects reachable from character data; this reader parses none of that, so a pass is not byte-semantic closure, not upstream success, not runtime or format acceptance. The engine may log a missing or truncated read and stop loading further projects without raising an error to its caller, so no result here relies on a loud native failure. Every earlier gap stays.
- **Provenance and rights.** The code is original and written from described interoperability facts (class names, offsets and magic values); no third-party source was copied, translated or vendored. That is a statement about this code, not a license grant: the third-party tool's license, redistribution and `source_rights` status stay UNKNOWN, the release gates are unchanged, and nothing here claims clean-room certification or legal clearance.
- **Status.** Source only: this has not been imported, compiled, executed or tested, and no real payload file was read. Fixtures and tests must be built later from the facts above, never from the payload. Whether the pinned template files fall inside the supported subset is unknown until the reader first runs on them; if they do not, preparation refuses loudly.

## Conditional animation-table input guards (source only)

After the graph target guard, the ordinary preparation `gx_inputs` path checks both table branches before any context writer.
- Each template is read **only when its own fallback branch has source inputs**; no-table preparation retains the previous graph checks and does not read either table.
- The separate explicit native-output-expectation mode above reads both templates and reuses the same input guards with optional private projections.
- The existing graph's identifiers are reused, not reparsed.
- Groups and derived facts remain in memory: no receipt, schema, identity formula, rights rule, gap or readiness flag changes.
- The toolkit self-hash still changes future gids.
- These additions have not been imported, parsed, compiled, built, tested or executed; template suitability is unknown.

### Readers, text and numeric domain

Only the exact recipe entries `Pandora_Engine/Skyrim/Template/animationdatasinglefile.txt` and `Pandora_Engine/Skyrim/Template/animationsetdatasinglefile.txt` are read, through the existing pinned template-file reader with a tighter size bound.
- Source table files are read only below the verified materialized `source["final"]` root.
- Both readers pin the **complete** anchor-through-parent chain of plain directories and check those pins before and after the read, use the existing bounded plain single-link reader, and require bytes to equal their inventory size and SHA-256 before parsing; a partial, repeated or out-of-order ancestor chain refuses before any read (a parent that was missing when pinned and later replaced by a link to an outside directory is never left unpinned).
- Missing, changed, unsafe or malformed entries refuse; no fallback file is searched for.
- An invocation cache reads each path once, but every reparse still charges its lines and records.
- Paths inside set entry text are **data only** and are never opened, copied or used to discover arbitrary files.

Fixed aggregate table bounds: 64 MiB of reads, 4 MiB per text file checked before reading, 200,000 lines, 100,000 records, and 60 seconds or the caller's earlier deadline.
- Reads charge both the shared allowance and this local allowance before reading; neither is replenished.
- Incremental line scanning charges lines before storing them; every project, section, block, set, condition, attack, triplet and input entry charges a record.
- Counts must fit the remaining lines of their file or section before loops, with no declared-count preallocation.
- Deadlines are checked in member/input/template loops, at every record and every scanned line.
- The default `gx_inputs` and explicit preparation allowances include the extra fixed table budget/time; native expectation construction uses that default, while its later output phase reserves its own allowance; neither native environment block changes.
- Exceeding a bound raises `GENERATION_TABLE_LIMIT`; template and input support refusals use `GENERATION_TEMPLATE_TABLE_UNSUPPORTED` and `GENERATION_TABLE_INPUT_UNSUPPORTED` respectively.

All four text kinds require strict UTF-8 with at most one initial BOM, then printable ASCII only, except CR/LF line endings.
- TAB, NUL, DEL, other controls and non-ASCII text refuse.
- CR, LF and CRLF terminate lines; a final terminator adds no extra line, and an empty file has zero lines.
- Lines are not trimmed.
- Where non-empty text is required, empty and space-only lines refuse; otherwise opaque lines may be empty.
- Counts use canonical 1–9 decimal digits without signs or leading zeroes (except `0`).
- Signed values use an optional minus with that same count-form magnitude and must also be int32-range; uint32 values allow 1–10 canonical digits through 4294967295.
- Decimals allow only optional minus, digits and an optional dot followed by digits, at most 128 characters, and must project to **finite binary32 bits** through the exact integer/rational converter above, never binary64.
- Plus signs, exponent notation, grouping commas, surrounding whitespace, named values and overflow refuse in numeric fields.
- Translation/rotation text instead has the separate syntax-only token domain below; it is not numerical motion validation.

The source-level startup premise is invariant numeric culture before engine initialization; this changes neither native environment block. It does not establish binary/source correspondence or rule out plugin culture changes. These input guards alone establish no output equivalence, CRC algorithm result, path existence or output fidelity; the separate mandatory consumer above defines its bounded bit/CRC comparison without granting binary or whole-engine qualification.

### Animation-data template and inputs

The template requires count N at least 1, exactly N unique ASCII-folded names with exact `.txt` suffix (non-empty, no edge spaces, slash, backslash, colon or dot in the name), then exactly one animation section per project in order.
- Only zero-length lines may separate sections or follow the final section; every other unconsumed line refuses.
- Each section has an exact declared line count.
- Animation headers are signed lead value, asset count and opaque assets, then exactly flag `0` or `1`.
- Clip blocks are opaque name, canonical count-form ID, three finite float32 decimals, trigger count and non-empty triggers, followed by exactly one zero-length separator.
- Flag `1` requires a motion section; flag `0` has none.
- Motion sections may declare zero blocks, otherwise contain blocks with unique count-form IDs, finite float32 duration, positive translation/rotation counts and their text, each followed by one zero-length separator.
- Translation lines require exactly four tokens and rotation lines five, separated by single spaces; each token contains only digits, dot, minus, plus, `e` or `E`, without numeric interpretation.
- Miscounts, bad headers/blocks/separators, duplicate motion IDs, missing sections and every grammar deviation refuse the whole branch.

All sections, including unloaded projects, contribute template clip IDs and motion IDs. The stale active-project assignment is modelled: an unloaded project can overwrite the last loaded project's assignment. A source target is accepted only when its final assignment is its **own** named section, flag is `1`, and motion parsed. Template clip names are compared under ASCII folding.

An unclaimed top-level folder must be ASCII and start exactly lowercase `animationdata`.
- No direct files or deeper folders are accepted.
- Every child must be `<ident>` or `<ident>~<non-empty suffix>` and resolve case-insensitively to a valid target above, including represented empty children.
- A clip file contains a tilde and ends `.txt` under ASCII folding: the selection is `*~*.txt`, not a literal `~.txt` suffix.
- A longer `.txt`-prefixed extension refuses because of wildcard behavior; any tilde file with another extension refuses.
- Clip content uses the same block grammar, except the name must be non-empty and the ID must be a plain single name component without a tilde; `<ID>.txt` must pass the existing plain-path guard.
- Exactly one ASCII-folded sibling non-tilde motion file must exist and may be claimed by only one clip.
- Its first line is opaque/discarded; the rest uses the motion grammar.
- Only zero-length trailing lines are accepted in either file.
- Every unclaimed file refuses.

A clip name duplicating a template clip or another input clip of its project refuses, as do animation-data inputs from more than one mod code (unlocked allocator). For k new clips, a bounded preflight checks the first k free slots descending from 32767, skipping **all** template clip IDs: exhaustion below zero or collision with **any** template motion ID refuses. This is collision/range preflight only, not a prediction of actual allocated IDs or order. Other allocator callers, including the retained FNIS/OAR discovery paths, are not modelled.

The materializer's existing `~digit` protection remains unchanged: conventional `Project~1` layouts explicitly **over-refuse**. The tool-only `pd_member` exemption is never used for source paths. Source-volume short names are not modelled: if a generated short name makes a motion file match the clip wildcard, its fourth line (four-token translation text) cannot be the required float under the invariant premise, so that attempted clip parse fails; this is not a filesystem alias or runtime proof.

### Set-data template and inputs

The set template requires count N at least 1, exactly N relative backslash-separated project paths ending in non-empty `<stem>.txt`, with no empty components, edge spaces, colon or slash.
- Keys (last-component stems) must be unique under ASCII folding, stricter than upstream case-sensitive uniqueness.
- Each project has count S, S opaque set names unique under ASCII folding, then those S sets.
- Every set is exact version `V3`, trigger count/opaque triggers, condition count with opaque name and two signed values per condition, attack count with opaque trigger/signed value/clip count/opaque clip names per attack, then info count with three uint32 values per triplet.
- Set names, triggers, condition names, attack triggers and clip names may be empty.
- All nested counts and values must satisfy the strict numeric domain.
- CRC triplets are not interpreted.
- Only zero-length lines may follow the last project; any deviation refuses the whole branch.

An unclaimed top-level folder must be ASCII and start exactly lowercase `animationsetdata`. Its child folder names must be **exact**, case-sensitive template keys, not merely graph identifiers; full file names including extensions must match a project's template set names under ASCII folding. Deeper folders refuse. At most one direct top-level file is accepted, with exact lowercase `.txt` suffix and an exact template-key stem. A second file, longer `.txt`-prefixed extension, other file or unknown/case-mismatched key refuses; multi-top-level-file snusnu-style layouts explicitly over-refuse.

In each input file, zero-length lines are skipped, space-only lines refuse, and all other lines must pass the existing plain-path guard, use only backslashes with no repeated/trailing separator, have at least a directory and a non-empty `.hkx` stem (ASCII-folded extension).
- Duplicate entry lines within a file under ASCII folding refuse.
- A top-level file feeds every set of its project; a child file feeds the one matching set.
- A populated top-level input file whose project has **zero** sets refuses with an explicit zero-recipient refusal rather than discarding its entries; an empty input file keeps the existing behavior.
- A set fed by more than one file or mod code refuses, even if the files contain no entries, avoiding unlocked concurrent appends.
- Disjoint sets may come from different codes.
- These routing guards alone assert only deterministic ASCII lowercasing under the source invariant premise, not output correctness.
- Native expectation mode separately constructs the bounded ordered CRC additions described above.

### Remaining limits

A pass establishes only that the supplied table inputs fit this conservative syntax/target/collision domain.
- It does not establish patch semantics, clip-name binding to behavior graphs, output-table semantic equality, actual native IDs, complete engine/game/VFS closure, upstream success, Havok correctness or runtime PASS.
- The previous graph uppercase-`I` limits remain, even though the table numeric premise is now source-grounded.
- Templates may exceed the aggregate line cap (especially animation data); that is an honest limit refusal, not a reason to widen it silently.
- All previous whole-game, FNIS/OAR, binary, license, rights, output-semantic and runtime gaps and review/invocation gates remain.
- Output and package consumers now enforce the mandatory bounded table comparison above; it is source-only and does not remove whole-output semantic or runtime gaps.
- Original standard-library code from format facts is not license clearance, clean-room certification or permission to change UNKNOWN `source_rights`.

## Opt-in game-Data loose source (`--game-data-provider`, source only)

`prepare-generation-context`, `run-generation-context` and `package-generation-output` accept `--game-data-provider`, default off. It must repeat the choice made when the inputs were materialized with `materialize-trial-inputs --game-data-provider` (receipt `modops.trial-winning-inputs.v2` without packed inputs, see [the materializer page](TRIAL-WINNING-INPUTS.md)): the materializer is replayed in exactly that mode, so a v1 root is never read as v2, a v2 root is never read as v1 and nothing is upgraded silently. With neither source option, schema, behavior and checks stay v1; code hashes change as with any edit. Combining the options selects v4 as described below.

- **What is carried.**
  - For v2 the source mode and the game-Data observation digest enter the context identity (`gid`), the journal `BEGIN` source reference and the context receipt (`source.mode` and the `game_data` block with its fixed non-claims), and the context's retained gaps become the fixed set plus exactly the game-Data gaps of the materializer receipt (`GAME_DATA_LOOSE_VIEW_NOT_USVFS_VIEW`, `PACKED_RESOURCES_NOT_READ`, `ENGINE_ARCHIVE_INI_PRIORITY_NOT_MODELLED`, `PANDORA_API_READS_UNVERIFIED`, `GAME_DATA_PROVENANCE_NOT_ESTABLISHED`, `GAME_DATA_OBSERVATION_BOUNDED_NOT_COMPLETE`, and `EXTERNAL_PROVIDER_RIGHTS_UNKNOWN` while any external row exists).
  - The execution review's required bindings add `source_mode`, `game_data_observation_sha256` and `game_data_external_rows`; the native receipt's gaps, the replay of a completed run and the package manifest keep and compare them, and the manifest records the mode (`execution_inputs.game_data_provider: true`, absent for v1) so a later admission reobserves in the same mode.
  - The advisory input coverage says that only the loose files of the three scope folders were read.
- **Rights stop.** A game-Data row has UNKNOWN rights and no rights class is added. `source_rights` refuses with `NEEDS_HUMAN` as soon as any provider row of any entry is neither `mod` nor `archive`, even a shadowed or byte-identical one, before any clone, review use or native invocation; `--describe-admission` refuses the same way. No review, checkbox or approval changes this. Only a v2/v4 source with zero external rows (an inspected-empty loose scope) proceeds under the unchanged review requirements, and the review's residual risks are unchanged.
- **Built-in Pandora codes.** The existing source-derived `GENERATION_CODE_BUILTIN_COLLISION` guard (`gx_builtin_identities`, pinned recipe, `DistinctBy(Code)`) runs over every materialized code regardless of provider, so a game-Data mod whose code equals a built-in code is refused instead of being dropped silently, and `Pandora_Engine` paths stay refused as unsupported-format input.
- **Not changed.** No automatic opt-in, native invocation or admission, no formal-save or protection policy change, and no claim about engine, archive, USVFS or runtime behavior. This is source that has not been imported, parsed, built or tested.

## Opt-in packed sources v3/v4 (source only)

All three commands (`prepare-generation-context`, `run-generation-context`, `package-generation-output`) accept `--packed-inputs [--max-packed-mib N]`, default off. Repeat the materializer's explicit choices on **every** command, including inspection/replay; nothing is inferred from a receipt. The accepted materializer schema is exactly:

| `--game-data-provider` | `--packed-inputs` | Receipt | Exact receipt and identity mode |
|---|---|---|---|
| absent | absent | `modops.trial-winning-inputs.v1` | absent |
| present | absent | `modops.trial-winning-inputs.v2` | `"game-data-provider.v2"` |
| absent | present | `modops.trial-winning-inputs.v3` | `["packed-inputs.v1"]` |
| present | present | `modops.trial-winning-inputs.v4` | `["game-data-provider.v2", "packed-inputs.v1"]` |

The generation guards normalize an omitted packed limit to **256 MiB before forwarding**. It must equal the materialization's effective limit because the value is in the identity; a different value normally gives `GENERATION_SOURCE_NOT_MATERIALIZED`. Range/type validation remains in the nested materializer (integer 1–4096 MiB); an invalid value surfaces in the report as `GENERATION_SOURCE_REFUSED:MATERIALIZE_ARGS_INVALID`, with outer error `GENERATION_SOURCE_REFUSED`. Supplying `--max-packed-mib` without the flag refuses as `GENERATION_ARGS_INVALID` at preparation and `GENERATION_EXECUTION_ARGS` at execution/packaging. All other guards still apply.

Cross-mode receipts are **refused, never accepted**, normally as `GENERATION_SOURCE_NOT_MATERIALIZED` or a nested `GENERATION_SOURCE_REFUSED:*`, because nested replay selects a different identity.
- `GENERATION_SOURCE_INVALID` remains the defensive shape check, not a new flag-absent pre-check.
- V3/v4 require the exact mode lists in both receipt and identity, matching identity/receipt schemas and strict typed equality of their `packed_inputs` blocks.
- That block must name `skyrim-se-archive-precedence.v1`, with `model_qualified`, `runtime_ready`, `accepted` and `authorizes_generation` exactly false.
- All four `TM_PACKED_GAPS` must be present and `CONTAINERS_REFUSED_NOT_ANALYSED` absent.
- V4 also applies the unchanged v2 game-Data block checks: block mode, observation/identity digest equality, nonnegative integer external rows, rights gap iff nonzero rows and all game-Data gaps.

- **Bindings.** `gx_source_modes` uses the accepted schema, not the presence of a mode field. `source_mode` retains the receipt's exact value (scalar v2, list v3/v4); the context receipt keeps it as `source.mode`. Packed sources add `packed_inputs_sha256` to the context identity, journal source reference, context receipt's source and execution-review bindings. It is `tm_inventory_sha(receipt["packed_inputs"])`: SHA256 of UTF-8 JSON with sorted keys, compact separators and `ensure_ascii=False`, the materializer identity serializer. Game-Data observations, external-row bindings and the context's game-Data block occur only for v2/v4. No such keys are added to v1.
- **Coverage and gaps.**
  - V3 advisory coverage says "trial-mod BSA members resolved by the runtime-unqualified archive precedence model, opt-in v3/v4".
  - V4 additionally names the game-Data loose files and their unknown rights; game-Data archives remain unread.
  - In the context's fixed gap set, `TM_PACKED_GAPS` replaces `CONTAINERS_REFUSED_NOT_ANALYSED` **in place**, in order: `PACKED_INPUTS_MODELLED_UNQUALIFIED`, `BASE_GAME_ARCHIVES_NOT_INVENTORIED`, `ENGINE_ARCHIVE_INI_PRIORITY_MODELLED_NOT_VERIFIED`, `GENERATOR_PACKED_READ_SEMANTICS_UNVERIFIED`.
  - The model's own `packed_inputs.gaps` follow the fixed set, then the existing game-Data gaps; stable deduplication keeps the first occurrence.
  - In v4, game-Data `PACKED_RESOURCES_NOT_READ` / `ENGINE_ARCHIVE_INI_PRIORITY_NOT_MODELLED` coexist with the trial-mod packed gaps: they describe different providers.
  - Execution receipts, replay comparisons and package `retained_gaps` carry these gaps unchanged.
- **Rights.** An `archive` provider's `mod_id` needs exactly the same receipt-bound catalogue modification rights as a `mod` provider, including losing archive providers beside loose winners. An absent kind still means `mod`. Game-Data and every other kind still stop with `GENERATION_EXECUTION_RIGHTS` / `NEEDS_HUMAN`; a nonzero game-Data external count also stops. No new rights claim, waiver or native permission is created.
- **Package/admission replay.** A packed package stores `execution_inputs.packed_inputs: true` and always the effective integer `max_packed_mib`; neither key is stored without the flag. Native admission's closed input set accepts only exact `true` for the packed option, requires its paired integer limit in 1–4096, and refuses malformed, unpaired or extra inputs with `NATIVE_ADMISSION_INPUTS`. Reconstruction and every reobservation preserve both values, independently of the game-Data choice. Changed identities or bindings still refuse.
- **Repeated decoding.** Every `gx_source` call reruns packed materializer replay and re-decodes the winning members within the per-pass `--max-packed-mib`: preparation, execution, packaging twice when publishing, and each native admission/recheck `observe`. Existing receipts do not cache a successful decode or provide stale authority. The materializer now checks each batch's reservation against the remaining decoded allowance before calling the extractor.
- **Compatibility.** With `--packed-inputs` absent, keys, values, errors and gaps are unchanged except toolkit self-digests (`materializer_sha256`, `materializer.sha256`, `modops_sha256`, `producers`) and their derived identities/bindings. Packed-only receipt gap deduplication changes earlier M1-byte v3/v4 receipts, which no longer replay (none exist outside tests); no old identity is repaired or migrated. The launcher is unchanged and accepts only v1/v2 until M3.

This is **source-only, untested and runtime-unqualified**; no import, syntax check, test, build or execution was run for M2. Packed-schema acceptance is not execution authorization. The host admission registry remains empty, native execution remains gated, HKX/format and review gates are unchanged, and all generation/runtime/acceptance authority flags remain false.

## Still unfinished

The native schema now has a source-only [reviewed admission bridge](GENERATED-ARTIFACT-ADMISSION.md): bounded streaming archive verification, repeated completed-run reobservation, exact source/rights bindings, explicit format-review evidence and a distinct native loose-intent scope.
- The existing namespaced new-trial coordinator and its resume checks accept that bridge's additional typed evidence.
- This has not run; package creation alone is never installation permission.
- Native format admission remains a review declaration, not a computed Havok semantic validator.
- Full game/VFS input closure, additional generator recipes, runtime feedback and promotion remain separate unfinished functionality.
- The new gated stage graph is source implementation only, not qualification or permission to remove its explicit review/invocation stops.
- Environment closure and job objects are **not a filesystem or network sandbox**: same-user native code can still reach other paths or the network.
- Neither a process exit nor these observations grants source trust, licenses, redistribution rights or acceptance.
