# Automation coverage — CI-qualified source, runtime-unqualified

**Full end-to-end automation is not established.** The earlier fresh-list source is committed and CI-qualified on `develop/full-modlist-bootstrap-20260929` (`ed3b5b92` through `ef0384a8`), with tests run on every commit and runner21 CI PASS. Autonomy has the separate source range and delivery evidence described in its section below. This page describes source coverage, not end-to-end qualification or a promise that a path works. The functionality remains runtime-unqualified and unaccepted; static/synthetic checks do not close the implementation gaps below.

## Autonomy (S0–S6b and S5a source)

**Implemented source path.**
- Policy/consent, supply gates, automated-policy synthesis and downloads-only `autopilot`; fixed launcher-baseline protection, known-folder STOP, failure precedence and guarded summaries.
- S3-4n adds exact game-default Skyrim.ini plus empty SkyrimCustom.ini seeding, receipt/audit binding and pre-install file/folder clash facts.
- S6b adds capped automatic new runs with shared spent-baseline budgets and summary v3 (legacy CLI v2 unchanged).
- S5a adds, in source only, the observed launch of one trial in a marked dedicated MO2 instance (`--observed-launch`, run schema v3, summary v4, report v2): dedicated-instance identity and exemption rule v1, the launch snapshot/restore engine with its recovery guard, the shared audit launch gate (`audit_launch_gate`) and the seeded-INI launch binding (`seed_ini_launch_problem`), the automated owned mode of `Invoke-QaLaunch.ps1`, the runtime stages `runtime-prepare`, `runtime` and `runtime-feedback`, the owner-started `autopilot --recover-launch`, and, in the launcher, the Observed launch checkbox, the dedicated-instance settings and the Restore button (built and checked by synthetic non-UI tests and static pins only; not exercised in a running launcher or against a real MO2).
- Synthetic and static qualification only

**Remaining boundary or functionality.**
- **Every code path remains off. Owner decision 4 (INI seed source) and decision (g) (persisted series budget) remain open.**
- No runtime or owner acceptance.
- The NXM-1 run-mode path (the one close of MO2's nxm-registration box inside an automated observed launch) is unproven at runtime: QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`), and only the first start of the dedicated copy (QS0a attempt 2) has closed one.
- The observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for elevation, in `runtime-prepare` and again beside the Steam check before the marker: an application manifest level of `requireAdministrator` or `highestAvailable`, a `uiAccess` of `true`, an external `<binary>.manifest` file or folder beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` compatibility layer in the registry (either hive, either view, by the binary's full path or by its file name in any folder) or in `__COMPAT_LAYER`, or a binary, manifest, registry key or listing that cannot be judged ends the run as HARD_STOP `RUNTIME_ELEVATION_REQUESTED` (row DG7b), because MO2 would answer the request with a box that only a human click resolves; the PowerShell producer and the manual launch are unchanged.
- EXCLUDABLE stays empty; no exclude/replan/reinstall loop.
- S5a is in source and off: the policy code path `observed_launch` is false, the policy key `observed_launch_exemption_rule_sha256` is null, and marking the dedicated instance, the consent, enabling the path and Restore belong to the owner.
- S3a is in source: the System-One calibration schema, evaluator and binding check in `tools/system_one.py`; no gate is configured in the policy and no calibration exists, so every System-One question is FAIL (`NO_GATE`), and the labels and the limits are owner decisions.
- SX1 is in source: the System-One sidecar is now xor 1.2 (owner change 2026-10-17, Qwen3.6-35B-A3B with its vision projector in a loopback llama-server, CPU only), `tools/system_one_client.py` is the only code that talks to it, `qa_vision.py` and `qa_pilot.py` run on it with the toolkit's Python and the standard library only, `Invoke-QaLaunch.ps1` leaves `vision: UNAVAILABLE` (and fails a pilot scenario) unless `python tools/system_one_client.py status --require-folder` exits 0 (a bound System-One folder is required: no folder, no weights hash, no answers document), and `modops.py status` reports `system_one` instead of `decider`; it has not run against the real sidecar, and CPU latency per frame is measured only at runtime.
- SX2 is in source (built and checked by the launcher's non-UI tests and source pins only, never run in a running launcher): the launcher's Settings page, model page (with a read-only Check sidecar button), check row, QA buttons and observed-launch token use the System One folder and loopback URL (`system_one_dir`, `system_one_url`; an old `decider_dir` is ignored) and the static precondition `Settings.SystemOneOk` in place of the decider folder, and its bundle carries `tools/system_one_client.py`.
- Next: S5b, S4.
- No resume, native generation, promotion or release authority

## Existing-list updates

**Implemented source path.** Existing `auto` / update-cycle / launcher resume

**Remaining boundary or functionality.** Human, deferred, rollback and runtime failures still stop; this is not the fresh-list pipeline

## Public source discovery

**Implemented source path.** Nexus/GitHub single-source and bounded cross-source capture, retained watches, explicit asset selections

**Remaining boundary or functionality.** Other community adapters and exhaustive coverage are not implemented; no login or CAPTCHA automation

## Intake/provenance

**Implemented source path.** Source-bound unreviewed catalogues; exact-row composition; explicit evidence/byte-bound generated-package admission into a separate trial

**Remaining boundary or functionality.** Review assertions are not authenticated and cannot be fabricated

## Catalogue review

**Implemented source path.**
- [Scoped bridge](CANDIDATE-REVIEW.md): non-authorizing draft, then an explicit, hash-bound, all-candidate, eight-topic review recorded as an owner-reviewed catalogue; CLI, launcher and payload source.
- Limited source-provenance handover: an optional index of saved observations/owner-reviewed catalogues plus a new evidence folder makes the draft carry the exact source bytes, evidence entries and per-row provenance ids (offline, row-hash checked, create-only bundle with manifest, launcher verifies it before adopting paths)

**Remaining boundary or functionality.**
- Source-only, never run.
- The review bridge itself does no research: nothing in it finds, fetches or reads sources for meaning, and the index is written by hand (the separate research row captures author text but also reads nothing for meaning).
- A person must still write the real review documents, assessments and declarations (the draft stays blank and unattested); declarations are unauthenticated and evidence meaning is unverified; no ranking or rights inference; not installation or runtime authority; not overall completion

## Author-source research

**Implemented source path.** [`research-candidates`](CANDIDATE-RESEARCH.md) (explicit `--fetch`; CLI, v2 draft/bundle/review integration, bilingual launcher control and payload source): bounded public GitHub release notes and README/licence at the tag's resolved commit, Nexus summary, selected-file description and requirements, kept as exact, passage-addressable author text bound to catalogue rows, with unavailable, identity-only, unsupported, pending, partial and mismatch rows listed (CAPTURED only when every row is captured with a confirmed source identity, otherwise PARTIAL), the contents answer's own returned ref bound to the resolved commit, an unpublished asset digest reported as a gap rather than a mismatch, the commit read by the documented SHA-only media type, copies of research or provenance bytes refused as review documents, and strict offline re-derivation

**Remaining boundary or functionality.**
- Source-only, never run.
- Author assertions only: not provenance, not a review document, no rights, compatibility or ranking judgment, no semantic reading of the text; a licence file grants nothing for a packaged mod, fonts or native payloads.
- Local and other-community candidates, topics beyond these fields and exhaustive coverage remain manual; a person still writes the review documents and the declaration; no coherence acceptance

## Replacement lifecycle

**Implemented source path.** Declared comparisons plus exact-selection new-game-trial continuation through the existing installer; independent run-namespaced mod folders

**Remaining boundary or functionality.** No in-place replacement/removal executor or existing-save migration is authorized; facts/review gates still apply

## Fresh-list planning/acquisition/install

**Implemented source path.** Existing guarded commands coordinated by launcher

**Remaining boundary or functionality.** Missing downloads, rights or evidence remain visible stops; no payment or entitlement bypass

## Trial audit

**Implemented source path.**
- Receipt-bound diagnostics and separately typed exact table/native/inline-plugin intent matched to installed providers/bytes/priority (the inline-plugin intent also lets the audit accept exactly the reviewed duplicate plugin pairs and repeats their proof from installed bytes); launcher still requires audit PASS before producer stages.
- An opt-in, source-only container layer (`--container-layer`) reports a runtime-unqualified BSA precedence model and never relaxes the human gate.
- Ancestry-checked reads and inspections cover the documented installed-content, facts, generation/record/inline/container, profile, overwrite, INI and listing accesses and their second-reading rechecks, anchored at the target MO2 folder (see [audit scope](NEW-MODLIST-AUDIT.md)).
- Source-only, untested, runtime-unqualified

**Remaining boundary or functionality.**
- The ancestry checks are path-based, not race-free; the anchor's ancestors, receipt/state/supplied-input reads, loose-intent recheck and installed-byte readers in artifact intake/continuation are outside this hardening.
- Other loose/record/container conflicts remain unresolved; explicit intent is not runtime readiness; base-game/CC archives, INI defaults, unresolved or ambiguous archive order, comparison limits and runtime qualification remain open

## Isolated generator inputs

**Implemented source path.**
- Optional launcher progression into guarded lexical materialization after audit PASS.
- Optional, default-off, explicit **game-Data loose provider** (`--game-data-provider`; receipt `modops.trial-winning-inputs.v2` without packed inputs; launcher box frozen per run as a strict boolean in a v3 run state with this option alone; CLI, launcher and docs source): the plain loose files of Nemesis_Engine, Pandora_Engine and meshes below the target's own `ModOrganizer.ini` gamePath `Data` folder join as a lowest-ranked `game-data` provider (not a mod, never in `receipt.mods`) under one invocation-wide entry/byte/time budget, with strict root parsing, plain-folder chain, overlap guards, bound INI/folder/listing identities rechecked at every second reading, pre-publication and replay, differing bytes or ambiguous spellings refused, and the mode, observation and gaps carried through identity, context, execution bindings, package manifest and launcher checks (see [the materializer page](TRIAL-WINNING-INPUTS.md#optional-game-data-loose-provider---game-data-provider-receipt-v2-source-only-unqualified)).
- Optional, default-off `--packed-inputs` materializes in-scope members of top-level trial-mod BSA v104/v105 archives under `skyrim-se-archive-precedence.v1`; receipt v3 without the game-Data provider, v4 with it.
- The launcher freezes this choice in the v6 umbrella (also used by packed Interface translation), repeats the flag at materialization and native steps and uses the default 256 MiB packed limit.
- The packed-input gate is fixed and end-to-end-tested synthetically (T1); display bounds no longer block materialization (D1), and overlaps are judged by materialization relevance (D2).
- Source/CI-qualified, runtime-unqualified

**Remaining boundary or functionality.**
- This does not execute a generator or activate generated outputs.
- The default view and the game-Data provider remain **physical loose files only**; game-Data packed resources, BA2 contents and base-game/CC archives are not read as packed inputs.
- Unresolved packed winners and unsupported containers refuse; modelled trial-mod BSA extraction does not establish engine archive/INI priority or generator read semantics.
- The MO2/USVFS merged view, the missing Pandora API/HKX2E source, real disk contents and vanilla provenance stay unresolved gaps.
- Every game-Data row has UNKNOWN rights: no rights class exists and any nonempty external row (shadowed or byte-identical ones too) refuses native execution before any invocation; only an inspected-empty loose scope proceeds under the unchanged review.
- Real Data often spells `Meshes` where mods spell `meshes`; the existing case-spelling refusal is kept, so such an installation refuses rather than being normalized

## Semantic patch production

**Implemented source path.** Explicit WRLD forwarding; private ZIP/catalogue plus reviewed admission through the ordinary new-trial installer; over a trial installed from an inline-plugin admission, an exactly byte-proven source/overlay pair is seen once as its overlay (effective view with the raw pair evidence in the manifest)

**Remaining boundary or functionality.** Not general semantic conflict resolution; external/unbound master closure and post-install conflict-policy/runtime qualification remain open; unproven, third or competing duplicate providers still refuse

## Verified admission continuation

**Implemented source path.**
- `admit-generated-artifact --admission`: the source trial is audited with its admission, and the successor carries every earlier admission byte for byte plus the exact private packages, validated again with each kind's own proofs (tables, string tables, inline-plugin pairs, native intent) at install and audit; native outputs are never waived (changed generator inputs fail the audit until regenerated and re-reviewed); launcher frozen source-admission input, bound bundle and `--local` wiring.
- A native archive above the 16 MiB reader bound is carried by a separate typed streaming flow (v2 continuation block, `native_archive.verify` proofs under the shared hash budget, bounded copy through the shared publisher, launcher stream hashing; at most 4 archives and 2 GiB, about 1 GiB per archive).
- Source-only, never run (no test, build or live execution of any of it)

**Remaining boundary or functionality.** Same-target layering/re-translation, third-provider chains, a carried member another admission claims, non-native packages over the 16 MiB per-package copy bound or beyond the reader's input/total limits (explicit unsupported NEEDS_HUMAN stop), native carry beyond its own bounds, more than one native package (shared name), depth beyond 8 documents and missing original packages or native evidence stop explicitly; the carry is not evidence migration, a native format/rights/runtime verdict or a priority redesign; embedded documents are unauthenticated declarations; no new review authority, no runtime acceptance

## Generator execution

**Implemented source path.**
- [Scoped native candidate execution](GENERATION-EXECUTION.md), completed-root reobservation, private ZIP/catalogue and reviewed separate-trial admission with streaming archive checks and distinct exact native intent; CLI/launcher/payload plus gated fresh-list stage orchestration source.
- `prepare-generation-context`, `run-generation-context` and `package-generation-output` accept materializer v3/v4 only with repeated explicit `--packed-inputs` and the same effective `--max-packed-mib` (default 256), plus `--game-data-provider` for v4; replay re-decodes the packed winners.
- Source-only, untested, runtime-unqualified

**Remaining boundary or functionality.**
- None executed/qualified.
- The host admission registry remains empty; packed-schema acceptance does not authorize native execution.
- `pipeline_not_autorun` remains enforced by real-review and separate one-invocation stops.
- Full game/VFS closure remains unfinished.
- Native format admission is explicit review evidence, not computed Havok semantics; runtime acceptance remains absent

## Traditional Chinese localization

**Implemented source path.**
- Receipt-bound loose-table translation; per-source packages and frozen rules; exact source-key/ZIP revalidation and explicit-review separate-trial installation entry.
- Explicit opt-in (`--binary-strings` with a closed source encoding; launcher box/list and `run.json` state): receipt-known plugin STRINGS/DLSTRINGS/ILSTRINGS tables from loose files or from `<plugin>.bsa` / `<plugin> - Textures.bsa` (BSA v104/v105; standard-library codec with zlib, LZ4 frame/block, XXH32 and verified TES5 lookup hashes; exact data aliases accepted (C1); strict UTF-8 first with an optional Windows-1252 per-string fallback; rebuilt tables entirely UTF-8), v2 queue/artifact schemas, create-only loose `Strings/` overrides, a distinct exact string-table admission path and audit binding.
- A second explicit opt-in, a separate run from string tables (`--inline-plugin-text` with a closed source encoding; launcher box and `run.json` state): the allowlisted inline text (names, descriptions, book text, quest log/objective text, dialogue responses/prompts) of receipt-known non-localized plugins, with multi-line values queued per line, through a strict standard-library plugin codec (24-byte record/GRUP framing, bounded zlib decompression, XXXX framing, master context, lock-step rebuild proof), v3 queue/artifact schemas, same-name private plugin overlays (never in place, never a patch plugin), a distinct typed inline-plugin admission and byte-exact intent that `install-new-modlist --admission` and `audit-new-trial --admission` honor for exactly the reviewed source/overlay pairs (the install re-proves the text-only change on the staged bytes before publishing and the audit repeats the proof from installed bytes; the overlay of a proven pair holds no plugin slot of its own, so admission requires its reviewed plugin counts to be 0; header versions HEDR 0.94/1.70/1.71, source plugins up to 8 MiB and overlays up to 16 MiB, and with `--record-overrides` the proven overlay is projected once into the raw record chains).
- A third explicit opt-in (`--packed-precedence`, valid only with `--binary-strings`, refused with `--inline-plugin-text`, frozen as the `packed_precedence` option, with a default-off launcher box and v4/v5 saved-run state unless a v6 packed option selects the umbrella; source/CI-qualified, runtime-unqualified): the loose-plus-packed and multi-archive string-table ties are broken only by the runtime-unqualified `skyrim-se-archive-precedence.v1` container model re-verified against the audited inventory bytes, every such source is marked with a `precedence` field and a `STRING_TABLE_PRECEDENCE_MODELLED` gap row, an unresolved key keeps its original gap plus `model_outcome`, and a model that could not be run says so once with `PACKED_PRECEDENCE_NOT_ANALYSED`.
- Optional `--packed-interface` on both export and build additionally selects receipt-mod BSA `Interface/Translations` files through the same runtime-unqualified model, independently of packed string-table precedence, and produces private loose overlays with source/rights/admission rechecks, never repacked archives.
- It is available in all three modes: v2 string tables, v3 inline plugins and v4 loose-plus-packed Interface text (no plugin encoding or plugin collection).
- The always-enabled default-off launcher box freezes `localization_packed_interface` in the v6 umbrella.
- Packed-origin overlays use dedicated, at-most-256 `interface_bindings` with no fictitious plugin; string-table bindings retain their separate strict 256-item bound.
- V4 packages are typed interface text; packed-only v3 output can use catalogue-only admission only without inline output or loose decisions.
- Existing-list `zhtw-check --packed` / `zhtw-queue --packed` optionally include packed translation files (`zhtw_packed` in rules, default false).
- After C1, the live read-only check scanned all 8 previously refused archives and found MCM Helper's packed `interface/translations/mcmhelper_english.txt`: 28 files and 50 English strings, versus 27 files and 48 English strings loose-only.
- No MO2 write, translation import or runtime validation was performed; formal saves were untouched.
- Source/CI-qualified, runtime-unqualified

**Remaining boundary or functionality.** Inline text outside the explicit allowlist (conditional/union fields, aliases, scripts), source plugins over 8 MiB, overlays over 16 MiB (the run fails, nothing is published) or whose provider package passes 16 MiB, localized plugins in an inline run, the 10,000-row queue cap (an optional explicit `--inline-plugin` subset, source-only and never run, narrows which plugins are read, canonical in the v3 options and, in the launcher, a v2 saved-run state; it is ASCII-only, leaves every unselected plugin a `INLINE_PLUGIN_NOT_SELECTED` gap, does not raise the cap and is not full-list coverage; the reviewed admission path accepts the optional `inline_plugins` option key and re-derives the selection through the collector, with every rights, review and intent requirement unchanged), whether the game renders UTF-8 text from a non-localized plugin, later plugins overriding translated records (raw chains only, no semantic or VFS verdict), a later localization run on a trial with inline pairs working only with the same `--admission` for its source audit (the duplicated plugins stay `PLUGIN_AMBIGUOUS` gaps and are never re-translated or layered), base-game/CC/external providers (the game's own `Data` archives are neither inventoried nor read; only a receipt mod's own `<base master>.bsa` / `<base master> - Textures.bsa` is scanned, scan-only, and its tables count as foreign), fonts and rendered output, the game's archive/VFS precedence (the conservative string-table path keeps loose-plus-packed, multi-archive, overridden or unexamined-archive sources as gaps; the optional packed modes above supply only model-dependent choices, source/CI-qualified but runtime-unqualified, not engine-verified winners or complete archive coverage), linguistic review and post-install conflict/runtime qualification remain incomplete; original artifacts remain unaccepted

## Static font code-table membership (optional)

**Implemented source path.**
- Explicit `--font-selection` on `export-trial-localization` / `build-trial-localization` (launcher field, frozen in `run.json`; CLI, launcher and payload source): `tools/font_coverage.py` (standard library) resolves ONE named receipt-relative `Interface/` fontconfig and its `fontlib` libraries as receipt-known loose winners by receipt priority (grounded subset only: quoted `fontlib`, `map ... Normal`, `validNameChars`; literal backslashes), frames SWF/GFX containers (FWS/CWS/GFX/CFX, bounded inflation, exact tag framing), reads DefineFont2/3 and DefineCompactedFont (1005) UCS-2 code tables, and reports per selected alias the missing code points of a bounded corpus (export: advisory SOURCE strings; build: the exact accepted translated rows plus the merged values of written loose tables).
- With `--packed-interface` as well, a separate uncached font-only model additionally resolves receipt-mod BSA config/library providers (never changes the translation model/filter), requires exact loose/model agreement, binds extracted member and container bytes plus unqualified precedence, and batches library extraction per container; every recheck runs the model and extraction afresh.
- The selection bytes, config/library identities and inspector bytes are frozen into queue/artifact manifests, rechecked before publication and retained as `font-selection.json`; admission re-derives the frozen observation and both coverage results (source from the producer's queue rows, target from the admitted output bytes) and compares them exactly; every acceptance flag is fixed false.
- Source-only, untested, runtime-unqualified, never run

**Remaining boundary or functionality.**
- Without both options packed fonts remain unresolved.
- Base-game, Creation Club, INI-listed, BA2 and external providers remain unqualified/unresolved; a base-master-named packed winner (including ` - Textures`) is refused.
- Stored or decoded packed members above the codec's 16 MiB bound (common for large CJK libraries) give `TOO_LARGE`, not coverage; size-valid decode errors invalidate the whole requested container batch, and the shared audit budget can refuse with `LIMIT` across fresh inspections.
- Other fontconfig styles and directives, DefineFont1/DefineFontInfo, DefineFont4/CFF, LZMA/encrypted containers are explicit unsupported gaps, a texture-backed library keeps a dependency gap that keeps its aliases out of the summary flags, and an unresolved library, a family-less unparsed tag, ImportAssets or a case/whitespace-variant family make the alias winner unknown (never a membership result); glyph shapes, rendering and layout, the game's real font selection, the text-to-alias mapping (every alias is checked against the whole corpus), unchanged string-table and inline-plugin text, translation quality and runtime behavior are not established; same-family duplicates are ambiguous, never merged; an empty corpus is never a pass; no font candidate is selected, acquired, licensed or installed, and membership is neither review, rights, admission nor full-language acceptance

## Runtime/optimization/CTD feedback

**Implemented source path.**
- Existing runtime tooling and evidence gates.
- Producer-side trial binding (source only): `scripts/runtime/Invoke-QaLaunch.ps1` takes optional `-TrialReceipt` (and `-TrialAdmission`, valid only with a receipt); without them every legacy launch behavior is unchanged.
- With them it refuses before the output folder exists unless the receipt, admission, formal-save baseline, scenarios and output folder pass bounded, link-free path checks, the configured game root is known, the baseline covers the exact preflight scope below and `-AutoFrames`, `-Frames` and `-KeepRunning` are absent.
- Paths are normalized for IO and also compared by device: a fixed local drive whose single current DOS mapping is `\Device\HarddiskVolume<digits>` is supported (queried with `QueryDosDeviceW`/`GetDriveTypeW` through one fixed, bounded P/Invoke type declared only when trial mode runs); SUBST, network, removable and unmodelled drives, `~digit` short names, trailing dots or spaces, streams, device names and unreadable metadata are refused, so two drive letters of one device cannot hide an overlap, and a changed mapping refuses at every re-check.
- The profile folder must exist exactly once under `profiles\`, spelled exactly like `-ProfileName` and the receipt's profile name.
- After the formal-save pre-check and before any game call it runs one recorded, bounded `audit-new-trial` of that exact receipt in the configured MO2 root, checks the stage report and nested audit with exact scalar types, the receipt/admission/baseline/scenario bytes, the bound toolkit set (top-level `tools/*.py`, this script, `SkyrimQa.ps1`, `Bounded-Native.ps1`, `qa_pilot.py`, `qa_vision.py`; at most 64 files, 32 MiB each, 64 MiB together, same file set before and after) and the profile list hashes, and writes `trial_binding` into `result.json` before the launch point and on an owner-idle deferral.
- After the launch the baseline hash is verified again before the stray-save move and around the formal postflight; a changed baseline skips the dependent step, records a lifecycle error and keeps the verdict from PASS, while owned-process cleanup still runs.
- Preflight failures (paths, options, local-saves check, formal pre-check) may throw without writing a result; only failures inside the binding catch record `not_started=TRIAL_BINDING_FAILED` and end without starting the game.
- Consumer-side (source only): `python tools/modops.py trial-feedback` is an explicit, offline, Windows-only [reader](TRIAL-FEEDBACK.md) of one such launch folder.
- In its ordinary pinned mode it needs the caller's SHA256 of `result.json`; the opt-in `--locally-observed-inputs` (exactly one of the two) instead only observes `result.json` and any `verdict.json` when read, takes no digest and writes a distinct `modops.trial-feedback.v2` document with an `input_observation` record and the unresolved `CALLER_INPUTS_UNPINNED` gap, so it is never a clean result and never exits 0.
- It reads only that folder's fixed files, the one install receipt, the explicit baseline (read first and bound to the binding's bytes), an optional rules file and, once and within its byte budget, its own running source for provenance hashing only, and writes a new `modops.trial-feedback.v1` document in pinned mode or a `modops.trial-feedback.v2` document with `--locally-observed-inputs` (and optionally the stage report) into an existing folder below this checkout's `private-evidence/` (or, only on the explicit `--launcher-evidence-root`, below exactly the `%LOCALAPPDATA%` environment value's `SkyrimModOps\evidence` folder: an existing plain folder, never created, disjoint from the running toolkit, the sibling `SkyrimModOps\app` payload tree and every gameplay and formal-save tree, with destinations still guarded against the launch tree and every input; that value is not an authenticated Windows Known Folder, a launcher whose own known-folder derivation differs is refused and never adopted, a root inside any `SkyrimModOps\app` payload ancestry or any detected Skyrim-ModOps toolkit root (`tools\modops.py`, found by metadata probes only, other code folders are not identified) is refused when selected and before every publication, and the same ancestry check also runs on the folder of each actual `--out` and `--report` destination, so a nested folder below the root (for example under `evidence\archive\SkyrimModOps\app\<version>` or another checkout holding `tools\modops.py`) is refused too; there is no lock between these metadata checks and the write, and arbitrary code is not detected; the document records the selected output domain and the root as the normalized spelling supplied; backend source prerequisite only, see [TRIAL-FEEDBACK.md](TRIAL-FEEDBACK.md)).
- Launcher-side (a separate source-only card, never built/tested/run): **Read trial feedback (diagnostics only)** on the fresh-list page passes your explicit receipt, launch folder, baseline and either your own `result.json`/`verdict.json` digests (the ordinary pinned mode) or, only when you tick an ephemeral, default-off locally observed option with both digest fields blank (a stale value is refused, not ignored), `--locally-observed-inputs` into that reader with fixed option names, derives two fresh random output names only inside the existing output subfolder you select strictly below the launcher's own evidence folder (the required root is shown on the page as text and is never itself a destination; creating no folder, reading/hashing/checking no file, attaching nothing to a saved run; an absent selected subfolder is refused by the toolkit before writing, never auto-created), and in a packaged launcher passes the launcher's evidence root (not the selected output subfolder) as `--launcher-evidence-root` only when its known-folder-derived spelling equals the `LOCALAPPDATA` environment value's `SkyrimModOps\evidence`, refusing otherwise.
- It keeps the original verdict and an unqualified reassessment (the unchanged `judge_launch` on validated recorded bytes) apart, lists the exact bytes read, and derives deterministic leads only for names the receipt declares (unmatched modules and a missing SKSE log yield none); it never reads the current modlist, mods, game, saves, payloads or VFS and never proposes a rule or remediation.
- Saved-run inspection (source only, never built, tested or run): `python tools/modops.py inspect-trial-feedback` and the launcher button **Inspect saved-run feedback (read-only)** check one saved `trial-feedback` document and its stage report against one saved launcher run state (`new-modlists\<32 hex>\run.json`, the resume card's field) and the install receipt it names.
- The command writes nothing (no document, no stage report, no folder; the global `--report` is refused), reads the explicit baseline first and checks the other inputs against its roots, its folder and the default baseline folder before opening them, opens only the run state, the report, the document and, through the unchanged `tf_receipt`, that one receipt (the only read inside a gameplay tree, and only inside its own target MO2 tree), and opens no source, log, payload, pilot or other file the document declares.
- It validates the exact key sets, types, byte and path cross-bindings and branch shapes, re-derives the report's findings and the leads (against the receipt just read), prints one bounded, escaped diagnostic only after every check and a final re-observation, and labels it `RECORD_ASSOCIATION_CHECKED`, unsigned, unauthenticated, not runtime verification or acceptance and no state adoption.
- Exit 0 means only that the checked bindings agree: a recorded FAIL can be consistently associated, v2 stays unpinned and never clean, and the report and the document come from one unsigned process, so a consistent forgery of both is not excluded.
- The launcher passes a fixed argument list and shows only the process diagnostics log; it opens, hashes and parses nothing.
- Producer-side launcher entry (source only, never built, tested or run; no launch was made to write it): the explicit, bilingual-warned button **Run one trial-bound observed launch (not full QA)** on the same card **really starts the game** once through one `Invoke-QaLaunch.ps1` run with `-TrialReceipt` (and optional `-TrialAdmission`); no automatic start after install, audit or resume, no native continuation. Inputs, command, environment, output folder and limits: [launcher page](NEW-MODLIST-LAUNCHER.md#trial-feedback-reader-entry-diagnostics-only).
- Environment: the shared `Start()` drops inherited `MODOPS_*` path overrides, the MO2 root is pinned to the Settings value and the game Data and vision folders come only from the same settings file.
- The page checks spelling only (plus `Settings.SystemOneOk`); the producer's receipt/profile match, audit PASS, baseline coverage, local-saves and fresh-folder guards stay authoritative and unchanged.
- It pins the explicit baseline in the child environment for nested Python commands as well as passing it to PowerShell.
- On completion it logs neutral exit/path diagnostics only (the requested folder is not claimed to exist); callbacks never change the reader's launch-folder field, without reading or hashing any output, inventing a digest, enabling the unpinned mode or running the reader or inspector; it is not full runtime QA, T1-T6, a performance measurement, promotion or acceptance.
- Connected path (source only, never built, tested or run): `python tools/modops.py observe-trial-feedback --target-mo2 … --run-state … --formal-baseline … --profile … --session-id <32 lowercase hex> --execute --locally-observed-inputs [--admission …] [--launcher-evidence-root …]` carries ONE completed saved run in one explicit invocation: it starts the actual game through MO2 with the backend's own bounded `NativeSession` (at most four held input pins, charged rereads, a 60-second pin deadline; producer bounds 900 s, 64 KiB per stream, 15-second settle, fixed System32 Windows PowerShell, prescribed argv, only nonsecret environment overrides logged), then the same invocation consumes the unpinned v2 feedback evidence and retains a checked, unsigned association under the existing saved-run folder, with create-only per-step intent/outcome/association/terminal documents under the prescribed session names.
- Preconditions: supported saved schema v1/v2/v3 with the correct frozen-mode flags, the actual `phase == "complete"` and `active == {}`, a historical attempt and a completed native-invocation intent permitted, the actual receipt/profile/target/admission bound against the run state, the explicit baseline read first under the unchanged protected-path guards, frozen input handles, and every session destination initially absent (even an orphan blocks reuse).
- Native descendants must exit naturally and the capture must be complete before feedback continuation; a forced, partial or unproven cleanup stops it.
- Terminals: `DIAGNOSTICS_ATTACHED_NEEDS_HUMAN` 3, `RECORDED_FAILURE_ATTACHED` 1, `DEFERRED_ATTACHED` 4, `INCOMPLETE_ATTACHED` 3, `REFUSED`/`NATIVE_INCOMPLETE`/`ATTACHMENT_INCOMPLETE` 1, and a missing terminal means interrupted or ambiguous.
- `--inspect-session` (same required fields, both execution switches replaced) writes nothing and launches nothing, needs no consent or vision-model availability because it starts no native activity, and returns 0 only for complete checked record consistency, 3 for interrupted/incomplete chains, 1 for refusal/inconsistency/native or attachment failure.
- The v2 `CALLER_INPUTS_UNPINNED` gap is never clean, the association is a checked unsigned record with every authority flag false, `run.json` is never mutated, job coordinates name only the new path while the owner's handle exists (no guaranteed name lifetime after close, no arbitrary manual or legacy launcher), and only the original invocation is covered.
- Launcher pair (source only, never built, tested or run): **Observe saved trial and retain UNPINNED feedback** and **Inspect retained trial observation (read-only)** on the same card; execute really starts the game, logs neutral exit/id diagnostics only, never returns runtime PASS, and any retry needs a new explicit click and a fresh id. Inputs, command, consent and limits: [launcher page](NEW-MODLIST-LAUNCHER.md#trial-feedback-reader-entry-diagnostics-only).
- Initial-consent exception (source only, never compiled, built, tested or run; no game was started to write it): the fresh-list card's default-off observe-once checkbox and formal-save baseline field beside **Plan and create new trial** let that one uninterrupted ordinary fresh-list invocation hand over the connected `observe-trial-feedback` command once after its own installation completes and only for a run that really reached complete: in-memory token only, no serialized run schema or field changed, no `run.json` writeback or adoption, no runtime PASS. The paired `--initial-owner-*` handover protocol, the expiry outcomes and the job semantics: [launcher page](NEW-MODLIST-LAUNCHER.md#initial-observe-once-consent-the-sole-default-off-initial-consent-exception).

**Remaining boundary or functionality.**
- Complete new-trial feedback/remediation automation is not connected: `trial-feedback` is not registered in `update-cycle`/`next`, the connected observe path below is a single explicit action and is not registered there either, the initial-consent hand-over above is the sole default-off exception inside one uninterrupted fresh-list invocation and is equally unregistered and source-only (the explicit standalone observe/inspect entries are unchanged, the generic `update-cycle` is unchanged, nothing launches automatically on Load/Resume or replay, and long installs, native stages and localization stops still need a fresh explicit manual action - this is not full automation completion), and the launcher's manual read entries are only that explicit manual command card (caller-supplied digests in the pinned mode or the explicit unpinned locally observed option, derived fresh output names, raw process diagnostics only) and the separate read-only saved-run inspection (process diagnostics log only); for those two manual entries there is no durable attachment or adoption into a saved run, no remediation and no automatic continuation, all source-only and never run (the connected observe path retains its own checked, unsigned association under the saved-run folder and still adopts no run state, remediates nothing and promotes nothing); the separate explicit single trial-bound observed-launch button is a producer entry, not an orchestration, and is equally source-only and never run; it covers the finalized producer binding v1 only (no manifest or provenance was added to the producer, so the original verdict and its supporting files stay unsigned and not hash-bound to the result), produces leads and no remediation, and its output is never runtime verification or acceptance.
- Nothing here was executed, tested, compiled or runtime-qualified.
- The binding is unsigned local evidence (hashes of bytes the script read, never authenticity), the pre-audit and the re-checks are not exclusive locks so the profile or mappings can change in between, the toolkit hashes cover the listed bundled files only (not Python, .NET, the OS or site-packages; the run is not hermetic), and `runtime_ready`, `accepted` and `authorizes_write` are fixed false.
- Unsupported preconditions, refused on purpose and never waived: the preflight scope is the global `Saves` folder, every existing immediate `My Games\Skyrim Special Edition\__MO_Saves*` folder and the `saves` folder of every existing profile except the trial, and the supplied baseline must cover all of it without covering the trial's own saves, so an existing QA or older trial profile with local saves that the baseline does not cover is refused (never widened, exempted by name or downgraded to a warning); an audit that needs a human decision (for example several plugins or packed BSA/BA2 containers) is refused.
- Scope of these two statements: they describe the manual and legacy paths, which are unchanged.
- The automated observed-launch mode of the autopilot (`--observed-launch`; source only and off: the policy code path `observed_launch` is false and the policy key `observed_launch_exemption_rule_sha256` is null) works in the marked dedicated MO2 instance only and applies exemption rule v1 ([dedicated-instance-exemption.md](development/dedicated-instance-exemption.md), SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6, bound by that policy key) solely to other pipeline-created trial profiles whose automated-policy receipts prove them, never to a formal, QA, hand-made or other-instance profile.
- Its audit gate (`audit_launch_gate`, S5a-1, in source) lets a NEEDS_HUMAN audit through to the launch only when every human finding is one of the seven (e) incomplete-analysis classes (`AUDIT_LAUNCH_PASSABLE`); every other finding blocks.
- It reaches the game through the automated owned mode of `Invoke-QaLaunch.ps1` (`-TrialAutomatedInputs`, built only by `tools/autopilot.py`; a manual or legacy launch never binds it): a run that passes the preflight Table P continues into the pipeline and, after a launchable audit, into the runtime stages (S5a-4b replaced the temporary row P24, HARD_STOP `OBSERVED_LAUNCH_NOT_IMPLEMENTED`), a run that asked for a launch never exits 0 (`TRIAL_CODE_SIGNALS_ONLY` exits 3), an interrupted or blocked launch keeps `launch-restore-pending.json` in the dedicated instance, and only the owner starts the rollback (`autopilot --recover-launch`, the launcher's Restore button; see [the launcher page](NEW-MODLIST-LAUNCHER.md#observed-launch-single-run-source-only-off)).
- On the manual and legacy paths only the baseline-covered, audit-PASS subset is handled, not general readiness of the user's current trial; further baseline-policy and semantic-audit work is a separate owner and safety decision.
- Old results are not retrofitted; measurements and runtime operations are currently prohibited

The launcher explicitly records `fully_automated: false` and `runtime_qualified: false` for new runs.
- Its terminal state means only the selected limited pipeline ended.
- A failed/missing audit report cannot mark that pipeline complete.
- Materializer completion must bind the trial and private destination.
- A semantic artifact is retained by manifest/plugin hashes with `NEEDS_HUMAN`, not promoted as accepted.
- Optional native stages prepare a private tool/context and describe real bindings, stop for a real review, perform read-only admission, then stop again for a distinct one-invocation action.
- That action expires after five minutes and is not inherited on restart.
- Invocation intent is persisted before launch; an ambiguous restart can only inspect completed output, never replay native execution.
- Only verified unaccepted output may continue to private packaging/other selected isolated producers; installation needs its own separate-trial review.

The optional game-Data loose provider is a separate, default-off, explicit input; nothing opts into it, and it never starts native admission or invocation or changes any formal-save or protection rule.

## S6b launcher series boundary

A user Start permits at most five fresh runs, counting even refused automatic dispatches.
- All members pass four `--series-spent-*` values: zero initially, then cumulative finalized counters.
- Python enforces current policy caps minus this baseline; run.json v2 and report.json retain `series_spent` while the bounded `modops.autopilot-summary.v3` carries counters only for FINAL.
- Unflagged CLI contracts stay run.json v1 / summary v2.
- No policy or consent changes are made by this slice.

Only observed DEFER/4 with NO_OBSERVATION_OWNER_ACTIVE or TOOLS_RUNNING, accepted FINAL or REFUSED/reusable v3 evidence, PASS/NOT_CONFIGURED formal saves and no alarm can retry.
- Missing summaries, preflight UNVERIFIED, LOOKUP_FAILED, STAGE_DEFER, STOPPED, locks, caps and other outcomes end the series.
- It needs two quiet minutes of process observations, checked every 30 seconds; failures or six hours elapsed end it.
- **Cancel series** never kills or writes Stop; a running member continues.
- Commands through the shared launcher gate (update cycle, Tools, custom commands, autopilot status, the Models-page Gemini check) are blocked while waiting; the Claude sign-in check and Models-page model listing/test requests are not.
- Stop/Clear/recovery/closing also end the series.
- Restored/orphan runs never restart it.
- Target/downloads stay pinned.

The list lives only in this window: closing it ends the series, so no further automatic run starts; a member already running (Windows shutdown, crash) may continue to its own end and is then shown only as a restored run.
- Owner decision (g) gates acceptance of the interpretation that each member's persisted `series_spent` plus final counters is the shared budget under the policy in force, and a user Start opens a fresh budget.
- Durable cross-start budgeting is not implemented.

## S5 observed-launch precondition: trial INI binding

S3-4n's recommended seed copies the game's `Skyrim_Default.ini` exactly into trial `Skyrim.ini` and seeds `SkyrimCustom.ini` empty.
- Source, SHA256 and size are recorded; Skyrim.ini values are game defaults, not the owner's.
- Since S5a-PREFS the install also seeds SkyrimPrefs.ini as a byte copy of the owner's global My Games SkyrimPrefs.ini, read once and bounded (seed record `modops.autopilot-ini-seed.v2`; v1 records, which left it unseeded, stay readable).
- Missing/unsafe or strictly unreadable/incomplete defaults, or an absent, non-plain, oversized, unreadable or unresolved global SkyrimPrefs.ini (`PREFS_*`), remain unseeded with a closed report gap.
- Every preflight check of a path under Documents or of a formal-save baseline root walks the unresolved path root down from directory metadata (`root_down_walk`) before anything resolves it, so a link or cloud placeholder in the ancestry is refused before it is followed or its host contacted.
- The seed-source decision remains open; enabling autopilot does not decide it.

**S5 must refuse an observed launch unless Skyrim.ini and SkyrimCustom.ini are `SEEDED_UNCHANGED` before the launch and, after it, still the seed or exactly the state MO2's launch measurably leaves them in.**
- Container-layer results hold only for those audited INI bytes.
- A complete seed can move a BSA trial to `TRIAL_INSTALLED_AUDIT_INCOMPLETE` (item (e)); it does not make the container model runtime-qualified or suppress real archive findings.
- That enforcement is in source (S5a-1 `seed_ini_launch_problem`: before the launch, at row DG8b, the two files must equal the receipt's seed byte for byte; after the launch, called by the automated assessor with `after_launch=True` (S5a-3m), it also accepts exactly MO2's measured launch rewrite, Skyrim.ini = the seed followed by MO2's fixed `[Launcher]` append (`MO2_SKYRIM_INI_APPEND`; the seed ends in CRLF or is empty) and SkyrimCustom.ini = MO2's fixed content (`MO2_SKYRIM_CUSTOM_INI`) over an empty seed, and any other change fails with a `*_CHANGED` reason; `Invoke-QaLaunch.ps1` has a PowerShell mirror of the pre-launch check, `Test-QaTrialSeedIniBinding`) and stays off with the observed-launch code path; the seed itself authorizes nothing.
- The binding covers Skyrim.ini and SkyrimCustom.ini only, because the game rewrites SkyrimPrefs.ini.
- Formal-save hashing, receipt binding, consent and all other launch gates remain required.

## Current development boundary

- Runtime PASS, save safety, full automation and final acceptance must not be inferred from these source changes or static/synthetic checks; live operations still require their applicable safety and acceptance gates.
- The live packed zh-TW check is read-only evidence, not translation-import or runtime qualification.
- Cancelled telemetry is not part of this work.

The remaining implementation work includes automated evidence gathering for catalogue review (the [review bridge](CANDIDATE-REVIEW.md) only records a person's explicit review, its optional provenance bundle only copies and hash-binds saved source bytes that a person lists, and [author-source research](CANDIDATE-RESEARCH.md) only keeps exact public author text for a person to read: real semantic interpretation, other communities and a coherent composition acceptance are not implemented) and composition orchestration, broader semantic/tool/generator coverage, complete language coverage/overlay integration and runtime-feedback orchestration beyond the connected observe path (written, unverified), and eventual qualified promotion/cleanup beyond isolated lifecycle trials.
- The generated-package/composition bridge, [explicit review admission](GENERATED-ARTIFACT-ADMISSION.md), isolated lifecycle-trial entry and bounded loose-table and (explicitly selected, separately) plugin string-table or inline-plugin-text localization chains, and the optional explicit static font code-table membership check of their aliases (`--font-selection`; membership only), are written but unverified.
- Admission can feed the actual existing guarded installer through a separate namespaced trial; optional explicit intent recognizes only exact members of its separately reviewed table/native type, not unrelated conflicts, record semantics or runtime gates.
- A further artifact admitted from such a trial carries those proofs forward through the [continuation](GENERATED-ARTIFACT-ADMISSION.md#continuation-admitting-from-a-trial-that-was-installed-from-an-admission) (written, unverified).
- Launcher report sections were corrected to consume the backend's flat report shape; no execution has confirmed the integration.
- These are actual missing capabilities, not merely missing validation of otherwise completed functionality.
