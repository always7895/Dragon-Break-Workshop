# New modlist planner (`plan-new-modlist`)

`python tools/modops.py plan-new-modlist` selects a **new** modlist from a reviewed catalogue, request and hardware description. It writes a plan, not an install list or download/install permission. [Acquisition](NEW-MODLIST-ACQUISITION.md) and [trial installation](NEW-MODLIST-INSTALL.md) are separate; conflict/patch analysis and runtime qualification remain unfinished.

`plan-modlist` instead plans only an existing `config/modlist-catalog.json` catalogue's enabled entries for a hardware tier; disabled entries are skipped.

**No production catalogue exists.** `tests/test_modops_newplan.py` contains synthetic solver data, not real recommendations, compatibility facts or material for filling an actual catalogue.

S3 discovery records use `modops.source-candidate.v1` ([source policy](MOD-SOURCE-POLICY.md), `config/modlist-catalog.schema.json`), not the legacy planner input schema below. `tools/mod_catalog.py` and the disabled `autonomy_supply.catalog_intake` gate preserve unknowns and scoped rights; an intake `ELIGIBLE` observation is neither a reviewed production catalogue nor selection, acquisition, installation or runtime permission. S4 `select-candidates` ranks explicit variants without converting them to the legacy installable plan.

The discovery schema requires `rights.license_evidence`, `rights.basis` and `rights.verification_sha256` even when the evidence list is empty and verification is unknown. These fields belong only to S3 intake, not the planner schema below. Unbound publisher evidence and `owner-verified` claims without a retained verification store yield an owner handoff rather than eligibility; conflicting mirror observations are all excluded. The source policy defines known shared-host publisher binding and the origin-path boundary required on every other host.

## Hardware-bound selection proposal (S4)

`python -B tools/modops.py select-candidates --input request.json` reads one UTF-8 JSON document (16 MiB maximum, no duplicate keys/nonfinite constants or overflowing floats such as `1e999`) and prints canonical JSON only. No output file, `--report`, discovery, network request, install, provisioning or launch is supported. Exit 0 is `SELECTED_UNSEALED`; 3 is an evidence/budget refusal; 1 is malformed/unreadable input, including invalid object shapes. Missing or ambiguous evidence, unresolved ties and pins are `UNKNOWN`; only OS/game/runtime matrix failures are `NOT_QUALIFIED`. A caller retains stdout in its own approved evidence directory.

The closed `modops.selection-request.v1` object contains `inventory` (S1), `supported` (S1b), the exact `matrix`, `baseline`, `variants`, unique required `categories`, `pins` (category to variant SHA256, empty normally), and `search_limit` (1–100000). It rechecks runtime qualification and S1/S1b digests rather than trusting a supplied status. Every dependency category must be included. Bounded exhaustive search maximizes the sum of category scores lexicographically in policy order; resource projections are conservative additive baseline-plus-candidate costs, not predicted T6 PASS. A search-limit hit returns no selection, never a partial best result.

Matrix structure and its S1b-bound SHA256 are checked before runtime qualification: malformed matrices exit 1; a valid but unbound matrix yields `UNKNOWN` / `MACHINE_BINDING_MISMATCH`, not `NOT_QUALIFIED`. `supported`, `baseline.volumes`, and resource `volumes` must be objects (otherwise exit 1). Well-formed but unqualified supported evidence remains `MACHINE_NOT_QUALIFIED`; an empty baseline volume map remains `VOLUMES_UNKNOWN` (both `UNKNOWN`, exit 3).

`baseline` binds `machine_sha256`, `runtime_row_sha256`, `evidence_sha256`, `status: measured`, `resources`, `volumes` (opaque volume SHA256 to `free_bytes` and `evidence_sha256`), and `pagefile` (`configuration_sha256`, measured `available_bytes`, `evidence_sha256`). Configured/system-managed maximum is not available pagefile capacity. Resource objects contain nonnegative `frame_ms`, `ram_bytes`, `vram_bytes`, `pagefile_bytes` and every bound volume's byte costs for `partial_downloads`, `quarantine`, `extraction`, `tool_install`, `mo2_mods`, `generated_outputs`, `snapshots`, `rollback`. All components are summed at simultaneous peak on each volume; disks are never pooled. Unknown is not zero. Limits use S1's effective frame budget, RAM/VRAM ceilings and these measured pagefile/volume facts.

Each variant contains the exact S3 `source`, `category`, `family`, `options`, `compatibility`, `rights`, `operations`, `safety`, `ranking`, `costs`, `dependencies`, `conflicts`, and `sha256` (canonical digest of all other fields). Options explicitly name `texture` (0 means no texture payload; otherwise 1024/2048/4096/8192), `language`, `animation`, `physics`, `configuration_sha256` and `content_sha256`. Compatibility requires `status: qualified`, publisher/measured `basis` (never a guide), exact `runtime_row_sha256`, `evidence_sha256` and `native_mappings` (digests of qualified row mappings; empty explicitly declares none).

S4 admits a source only when S3 `report(source)` returns `ELIGIBLE`. An unsupported/manual retrieval route or other source handoff is excluded as `SOURCE_NOT_ELIGIBLE`; intake assessment alone does not qualify an adapter. Inventory and required nested objects are shape-checked before S1 helpers run.

Variant rights bind `source_sha256`, publisher-scoped `evidence` (`url`, `sha256`) and separate `decisions` for retrieve/install/modify/translate/patch/generate/repack/redistribute. `operations` declares required operations, including retrieve/install; each must be allowed, S3's applicable rights must agree, and redistribution is never admitted. `safety` requires `status: qualified`, `evidence_sha256`, `cost: free`. `ranking` contains eight policy `scores` (0–100, higher is better), `reviewed_on`, `evidence_sha256`; popularity fields are rejected.

`costs` provides one row per measured machine: `machine_sha256`, `runtime_row_sha256`, `options_sha256`, `baseline_sha256`, `evidence_sha256`, `status: measured`, `resources`. Only the exact current machine/baseline/options row can qualify. Dependencies pair each exact S3 `requirement` with `variant_sha256`; unmatched/cyclic requirements exclude dependents. `conflicts` lists variant digests. One variant per family/category is permitted. Conflicting source mirrors exclude even when one observation is itself ineligible. Exact score ties return no selected variants and identify the tied alternatives for an explicit pin; pins never bypass eligibility or budgets.

Evidence digests bind claims, not their truth. Retain and verify the underlying measurements, source permissions and safety reviews separately. Reordering candidate/category inputs preserves proposal bytes; changing a variant, runtime row, machine, baseline or owner pin invalidates the proposal digest. S4 is not consumed by legacy acquisition/installation, never emits `PLAN_SEALED`, and does not enable any automatic-pipeline capability.

## Standalone post-selection seal (S5)

The [selected-tool route](TOOL-PROVISIONING.md#selected-tools-and-standalone-plan-sealing-s5)
stores and recomputes the S4 request/proposal; it does not convert or overwrite the
legacy planner format below. Only exact selected variants and their operation
mappings determine tools. Unselected alternatives cannot add tools, and an absent
mapping or unqualified platform/tool dependency blocks admission rather than
becoming an empty requirement.

The full `modops.plan-seal.v1` evidence binds the proposal, ready baseline,
runtime-specific tool/component closure, manifests and schemas, scans, installed
hashes and identities, process adapter, executor/wrapper bytes and current
policy/amendment/consent/formal-protection bindings. Ordered lifecycle receipts
bind the provision evidence and the full seal, not a summary. Detected tool drift
durably invalidates the seal even if the bytes are restored; explicit invalidation
can list dependent receipt digests. Verification therefore requires a fresh write guard.

The shipped selected manifest/map are empty and the capability is disabled.
S5 does not alter legacy acquisition/installation; S6 owns that consumer cutover.
A `PLAN_SEALED` record is local toolchain evidence, never download/install consent,
generation readiness, runtime PASS or FINAL_ACCEPT.


## Legacy planner invocation
```powershell
python tools/modops.py --report plan-report.json plan-new-modlist --candidates candidates.json --request request.json --hardware hardware.json --out plan.json [--target-mo2 <empty MO2 instance>]
```

| Exit | Meaning |
|---|---|
| 0 | `SELECTED`: every required category is filled and the plan is written. Its gaps are listed as report warnings |
| 3 | `BLOCKED` (NEEDS_HUMAN): the plan is written with `status: BLOCKED`, empty `selected`, `install_order`, `acquisition` and `install_inputs`, and the reasons in `blocked` |
| 1 | An input or destination was refused (`PLAN_PATH_UNSUPPORTED`, `PLAN_INPUT_INVALID`, `PLAN_TARGET_INVALID`, `PLAN_OUT_IN_TARGET`, `PLAN_OUTPUT_UNSAFE`); no plan is written |

The planner writes only `--out` (and `--report`). It reads the MO2 instance given by `--target-mo2` only to list the names of its mod folders. Without `--target-mo2` it reads no MO2 instance at all.

Every path (`--out`, `--report`, `--target-mo2` and the three inputs) must be spelled as an ordinary drive, relative or UNC path.
- A Windows device or extended-length namespace prefix (two slashes of either kind, then `?` or `.` and a slash; or `\??\`), a colon after the drive (an alternate data stream) or a name ending in a dot or space (which Windows drops) is refused (`PLAN_PATH_UNSUPPORTED`) before either destination is checked, so neither file is written, not even the report; the refusal goes to stderr only.
- Such a spelling could name the target, an input or the other destination while comparing as a different path.
- After resolving links and mapped paths, all six paths must be local-drive paths, or all must use the same UNC server/share root (case-insensitive).
- Mixing local and UNC paths, or distinct UNC roots, is refused before either writer exists, including absent destinations.
- Share aliases cannot otherwise be proved different from local inputs, the target or the other output.
- A mapped or unknown drive whose resolution does not identify its share is also refused.
- Use one consistent namespace; ordinary local paths on different drives and same-root UNC paths remain supported.

Both destinations are checked before any input is read.
- Each is refused when it is inside the `--target-mo2` instance (`PLAN_OUT_IN_TARGET`), is the same file as an input or as the other destination (compared after resolving links and case), or already exists as something other than a plain file with a single name: a folder, a symbolic link or reparse point, or a file with more than one hard link (`PLAN_OUTPUT_UNSAFE`).
- A refused `--report` is never written, not even by the final stage report; the refusal goes to stderr only.
- When only `--out` is refused, the report records why.
- An existing file at a refused destination keeps its bytes, and an absent one stays absent.
- Otherwise an existing plan or report file is replaced.
- Each file is written to a new, uniquely named temporary file in the same folder, created exclusively so it never opens or overwrites an existing file, and then moved over the destination after one more check.
- On failure only that temporary file is removed.
- The checks can't close every race with another process changing the folder between the check and the move.

## Input rules (all three files)

- Each file is read once, up to 16 MiB. The plan and the stage report bind the SHA256 of the exact bytes parsed, so the same data with different whitespace has a different input hash and `plan_id`.
- The file must be strict UTF-8 JSON with one value: no BOM, duplicate key, NaN, Infinity or number beyond a double, no `null` anywhere, no unpaired surrogate or control character in any string, at most 32 levels deep.
- Every object has a fixed set of fields. An unknown field (popularity counts such as endorsements or downloads included), a missing field, a wrong type (`true` or `1.0` where an integer is needed) or a value outside its range refuses the file.
- Unknown facts are written as explicit statuses (`"unknown"`, `"unverified"`, `"unreviewed"`), never as zero, `true` or `null`. A candidate with an unknown key fact stays in the catalogue but can never be selected, and the plan says why.

### Candidates (`modops.new-modlist-candidates.v1`)

```json
{"schema": "modops.new-modlist-candidates.v1",
 "catalogue": {"id": "...", "qualification": "synthetic | owner-reviewed | unreviewed", "reviewed_on": "YYYY-MM-DD or unknown", "evidence": ["..."]},
 "candidates": [ ...1 to 5000 candidates... ]}
```

An `owner-reviewed` catalogue must name its review evidence. The planner records that claim; it does not verify it. An `unreviewed` catalogue must carry evidence references and `reviewed_on: unknown`; it always produces `CATALOGUE_UNREVIEWED` and selects nothing, even with filled candidate scores.

| Candidate field | Content |
|---|---|
| `id` | Unique candidate id, `[a-z0-9][a-z0-9._:-]*`. A local name, not a platform whitelist |
| `name` | MO2 folder name to install into (plain folder name, not a reserved device name); unique ignoring case |
| `version` | One exact version (no range, wildcard or word such as `latest`) |
| `family` | Variant family: at most one candidate per family is selected (for example 1K/2K/4K files of one mod) |
| `categories` | Categories this candidate can fill |
| `source` | `community` (any id: a site, forum or author page), `page_url` (https release page, no credentials or signed-link parameters), `release`, `file_id`, `file_name` (plain `.7z`/`.zip`/`.rar`, unique, or `unknown`), `sha256` (64 lowercase hex, unique, or `unknown`), `hash_trust` (`publisher-digest`, `owner-verified`, `unverified`), and optionally `retrieval` (below) |
| `rights` | `acquire`, `modify`, `translate`, `redistribute`: `allowed`, `restricted` or `unknown`, plus `evidence` for any determination |
| `cost` | `free`, `paid` or `unknown` (FREE_ONLY: only `free` can be selected) |
| `runtime` | `supports` (exact runtimes such as `1.7.104`), `status` (`documented`, `tested`, `unknown`), `evidence` |
| `skse` | `plugins` (true/false or `unknown`, which requires status `unknown`), `status` (`not-applicable` exactly when there is no plugin, else `documented`, `tested` or `unknown`), `evidence` |
| `install` | `fomod` (`none`, `answers`, `unknown`) and `choose` (the FOMOD answers, exactly when `answers`) |
| `resources` | `"unknown"` or `disk_mib`, `vram_mib`, `ram_mib`, `full_plugins`, `light_plugins`, `basis` (`declared-estimate`, `measured`), `evidence` |
| `ranking` | `"unreviewed"` or the reviewed scores 0-100 in policy order `quality`, `stability`, `compatibility`, `performance`, `maintenance`, `patch_complexity` (higher is simpler), `zh_tw`, `coherence`, plus `reviewed_on` and `evidence` |
| `localization` | `zh_tw`: `complete`, `partial`, `none`, `unknown` or `not-applicable` |
| `dependencies` | `kind` (`required` or `optional`), `any_of` (one or more `{id, version}` alternatives, each bound to an exact catalogue version), `reason` |
| `conflicts` | `{candidate}` or `{family}` plus `reason`; applied in both directions |
| `generators` | Generator ids the candidate needs after install (listed in the plan, not run) |

`source.retrieval` says how [`acquire-new-modlist`](NEW-MODLIST-ACQUISITION.md) may fetch the archive; without it the route is `manual`. It is one of `{"route": "manual"}`, `{"route": "https", "url": ...}` (a reviewed public https URL on a DNS host and the default port, without credentials, fragment or signed-link parameters), `{"route": "github-release", "repo": "owner/name", "tag": ...}` (the asset named `file_name`) or `{"route": "nexus", "game": ..., "mod_id": N, "file_id": N}` (then `file_id` must be that Nexus file id). It is a locator, not a platform whitelist: any community can use `manual`.

Typed owner-file re-entry is separate from this legacy candidate schema. Only the owned S4/S5 path accepts the closed `modops.source-candidate.v2`, with its complete `modops.owner-supplied-source.v1` record and exact file size. Its sealed v3 projection emits an `owner_supplied` acquisition row while retaining the original provenance and the separate local content identity. Generic manual candidates and this legacy planner gain no acquisition authority. See [Fresh owner-file continuation](NEW-MODLIST-ACQUISITION.md#fresh-owner-file-continuation).

`dependencies`, `conflicts` and `generators` may each be `"unknown"` instead of a list; that independently prevents selection, including pins. An empty list declares none and is not equivalent to unknown. An unknown archive name likewise prevents selection.

Duplicate candidate ids, folder names, known archive names, known archive hashes or retrieval locators (https URL, Nexus game and file id) refuse the whole file. Repeated `unknown` archive names/hashes are not duplicate identities.

### Request (`modops.new-modlist-request.v1`)

| Field | Content |
|---|---|
| `game_runtime` | Exact target runtime, for example `1.7.104` |
| `target_resolution` | `width`, `height` the plan assumes |
| `required_categories` | Categories that must all be filled, in priority order |
| `optional_categories` | Filled when a compatible candidate fits, after the required ones |
| `optional_dependencies` | Candidate ids to include where a selected candidate declares them as optional; other optional dependencies are listed as not included |
| `pins` | `{category, candidate}`: the owner's explicit choice for a category |
| `exclude` | Candidate ids never to select |
| `exact_selection` (optional) | Nonempty unique candidate ids that must comprise the complete selection; other candidates are ineligible. Every requested id goes through the normal dependency/conflict/family/budget solver, not an unchecked append. |
| `budgets` | `disk_mib`, `vram_mib`, `ram_mib` (each at most the hardware's figure), `full_plugins` (at most 254), `light_plugins` (at most 4096). The plugin budgets cover only the planned mods; keep room for the base game and generated outputs |
| `search_limit` | Maximum number of search attempts (1 to 1,000,000) |

The optional `exact_selection` extension and lifecycle-trial continuation are unverified working-copy additions. An unknown/ineligible exact id or a required dependency outside the exact set blocks; the final chosen set must match exactly. Omitting the field preserves ordinary category-driven selection. It is not a review, rights or runtime bypass.

### Hardware

Either `modops.new-modlist-hardware.v1`:

```json
{"schema": "modops.new-modlist-hardware.v1", "origin": "detected | owner-declared",
 "gpu": {"name": "...", "vram_mib": 0}, "ram_mib": 0, "disk_free_mib": 0,
 "display": {"width": 0, "height": 0, "refresh_hz": 0}}
```

or the `hardware --json` output (`modops.hardware.v1`). Its GiB values are rounded to 0.1, so the planner subtracts 0.05 GiB before converting. A value that detection could not read (`null`, an empty display) refuses the file. The fields the planner doesn't use (`other_gpus`, `cpu`, `tier`, `recommended`, `notes`) are still checked exactly as `hardware` writes them: types, nested fields and allowed values.

### Hardware inventory and default objective

`python tools/modops.py hardware-inventory [--out <new file>] [--pin-ms <ms>]` reads this PC and writes only `--out` and, when given, `--report`: each a new file that is never replaced and never placed inside a game folder, MO2 instance, saves folder or tool cache (a `--report` is also a `.json` in an existing folder and not the `--out` file). The stage report names the output by role (`inventory`), content SHA256, path SHA256 and the redacted display form, and no error text carries a raw path (a report that could not be written says its partial file may remain, never that it was removed). It records the GPU adapters and displays, RAM, CPU, GPU driver and OS build, the game build, the game, Downloads and tool folders, a machine fingerprint and the default objective. The tier is `hardware_profile`'s; the primary GPU is the adapter that drives the primary display.
- **Fingerprint.** SHA256 over GPU name, VRAM and driver version, RAM, CPU name and cores, and the primary display mode only: no serial number, account, host name or path. Paths in the file keep only fixed folder names (`Downloads`, `steamapps`, `Skyrim Special Edition` and a few more) and the user profile as `%USERPROFILE%`; every other folder name, host and share is `*`. A path is identified by its SHA256.
- **Objective** (`modops.performance-objective.v1`, version 1): `frame_budget_ms = 1000 / primary display refresh rate`, with the machine's VRAM and RAM limits. A T6 p95 frame time at or below it and no crash or regression are needed; the owner is not asked for a target. `--pin-ms` may only tighten it; a looser or invalid pin is refused.
- **UNKNOWN, never a fallback.** An unreadable or ambiguous value is `null` or `UNKNOWN`, never 0, a default refresh rate or a guessed folder. A refresh rate outside 24 to 1000 Hz (Windows reports 0 or 1 for the hardware default), a primary GPU that is not unique (another adapter is larger or unreadable) or a missing VRAM, RAM, CPU, driver, resolution or storage reading (storage is measured for the game and Downloads folders and every folder found) makes the objective `UNKNOWN`: `effective_budget_ms` is `null`, no plan can be bound to it and the verdict is `NOT_QUALIFIED`, never a pass. Figures that were read on their own stay informative but cannot qualify anything: `frame_budget_ms` (refresh read), the tier (VRAM and RAM read), the limits and the observed storage.
- **Paths.** The game and Downloads folders are used when exactly one candidate exists (the configured Data folder alone, else the single Steam or Bethesda install). Absent, several or unreadable (an unreadable file or registry key, or a registry value that is not an absolute path as written, whitespace around it included, is a failure; an absent key or an empty or blank value is not; a share root such as server and share counts as absolute) ends with exit 3 and an exact handoff listing what was checked and what to supply.
- **Plan binding.** A plan carries the fingerprint and objective digests; a changed refresh rate, resolution, driver, GPU or memory makes it stale. Free storage is observed, not bound.

### Exact runtime qualification (S1b)

`python tools/modops.py supported-runtime` captures a separate
`modops.supported-runtime.v1` admission document on stdout. It does not alter S1's
inventory schema, write game/Steam/OS settings, install, launch, or create a run.
Optional `--report` uses the inventory command's existing no-replace destination
guard. Exit 3 means unsupported or unknown inputs; exit 1 means a hard stop.

The public source export and launcher payload both carry
`tools/hardware_inventory.py` and `config/runtime-support-matrix.json`.
The launcher build refuses either missing asset rather than shipping an incomplete
runtime check. Packaging these files does not broaden the matrix or enable the
automatic pipeline.

- `config/runtime-support-matrix.json` is closed: exact Windows x64 build **and UBR**,
  game store/edition/runtime/file-version, executable and game-data SHA256, language,
  official SKSE mapping and qualification receipt hashes. Its qualification scope
  is `BASE_GAME_SKSE`, not the selected modlist.
  The default Steam AE row pins observed Windows x64 10.0.26300/UBR 9711 and file
  version 1.7.104.0 with executable/data/language hashes. The [official SKSE page](https://skse.silverlock.org/),
  captured 2026-10-26, maps AE 1.7.104 to SKSE 2.3.1 and directs current Steam users
  to AE. Those exact pins and the retained mapping qualify the base row.
  Crash-logger/plugin-ABI entries remain unknown unless separately evidenced:
  base qualification never admits an unknown selected component, proves rights,
  authenticates downloaded binaries or establishes runtime acceptance.
  GOG, downgraded Steam, Windows Store and Epic receive no inferred support.
- The binding includes S1's machine/objective, the matrix digest, OS/build/UBR,
  redacted install root and its identity hash, executable bytes/version, language,
  relevant top-level game masters/archives and `Skyrim.ccc`/`Skyrim.ini` hashes.
  Game-data filenames are hashed, not exposed as personal mod names.
- Steam app-manifest capture retains only build/update indicators and language.
  Account identifiers, login/configuration files and raw manifests are not
  published. An update in progress or incomplete indicators refuse qualification.
- Explicit selection inputs include texture resolutions, INI alternatives, native
  display mode, driver, RAM/VRAM and configured pagefile sizes. Measured VRAM
  headroom, CPU bottleneck and pagefile allocation stay `UNKNOWN` until measured;
  no GPU-name guess, selected texture tier, resource-cost PASS or OS mutation is
  implied. Alternatives remain `UNSELECTED` and require exact variant bytes/costs
  before later selection.
- `autopilot.supported_machine_preflight(previous=...)` compares a retained
  document (including unqualified/unknown observations) with fresh observations. Executable/runtime/data drift is
  `HARD_STOP`; other machine/matrix/update/configuration changes are
  `NOT_QUALIFIED`. Both invalidate dependent plans, acquisition/installation
  receipts, QA and promotion. Missing evidence remains `UNKNOWN`. The handoff
  names observed identity, failed prerequisites and the expected matrix.
  No refusal retries: a separate explicit new run requires changed evidence.
- The owned pipeline records identity before its run claim and retains it in a
  hash-listed `machine-identity.json` sidecar. Planning, acquisition, installation
  and audit do not refuse merely because the row is `NOT_QUALIFIED` or `UNKNOWN`.
  A changed binding invalidates every dependent; stale work stops with
  `AUTOPILOT_INPUTS_CHANGED` (`HARD_STOP`, exit 1). Full identity hashing runs at
  stage entry and immediately before launch; mutation and completion boundaries
  compare executable/data file IDs, sizes and modification times, including the
  Steam manifest. The stat check detects changes but never grants qualification.
  If no stat identity could be bound, an `UNKNOWN` run skips that comparison for
  non-launch work; it stays unknown and cannot pass launch admission. A previously
  bound stat is still enforced, including identical-byte executable recreation.
  Identity checks have a separate bounded clock and stop reason; drift or a slow
  hash never changes a recorded formal-save PASS into UNVERIFIED. Formal protection
  and final read-only identity observations still run after STOP without clearing
  it; sidecar replacement/rebinding is refused. Post-launch identity observations
  retain the active guard mode and do not resume ordinary pre-launch STOP/target
  checks while cleanup and the recorded outcome are being assessed.
  Post-launch drift is a separate hash-listed fact: classification and Restore
  settlement still run. Crash, outside-write, restore-failure and restore-deferral
  rows keep their priority with `AUTOPILOT_INPUTS_CHANGED` alongside them; the
  journal's completion input check also preserves the restore deferral. Outcome
  codes are unique in first-seen order, with the primary code first. An otherwise
  clean settled launch stops for the identity change after recording the outcome,
  before feedback. Its verified restoration is reported as
  `STOPPED / OBSERVATION_REFUSED` with primary code `AUTOPILOT_INPUTS_CHANGED`,
  not as a failed restore.
- Only the observed-launch entry requires `QUALIFIED`, after existing authorization
  and formal-protection checks and before native-session construction. An unchanged
  unsupported/unknown prerequisite maps to existing `TOOL_MISSING` (exit 3).
  Backend details retain the exact cause and expected/observed handoff.
  A second guard-mode stat screen runs after native input pinning and before the
  producer starts. Drift takes the existing N2 refusal path, verifies the instance
  snapshot read-only, and retains the pending marker without starting the producer.
- The launcher terminal schema is unchanged; its legacy summary details remain
  CAP-only. Dedicated S1b presentation is separate launcher work, not an implied
  UI success. Qualification never grants consent or rights. Steam/account/install/
  update/downgrade actions remain owner-only. T1-T6 remain the only full-modlist
  runtime acceptance.


## How candidates are chosen

1. **Static eligibility.** A candidate can't be selected when it is excluded, lacks the right to acquire, is not free, has no trusted expected hash, doesn't support the target runtime or has unknown runtime or SKSE status, has undecided FOMOD answers, unknown resources or unreviewed scores, exceeds a budget on its own, or has a required (or requested optional) dependency that is missing, bound to another version, ineligible, or part of a dependency loop with no alternative.
2. **Ranking.** Options are ordered by the reviewed scores in the order of the [selection policy](development/adaptive-best-available-policy.md), compared criterion by criterion. Names, frameworks and popularity play no part. At identical scores an option that is already selected comes first, because it installs nothing more.
3. **Search.**
   - A depth-first search fills pending dependencies first, then the categories in request order, and tries the best-ranked option first.
   - It gives up a better option only when no complete plan can use it, and then takes the next compatible one.
   - It enforces families, declared conflicts in both directions, the summed budgets and an acyclic dependency order.
   - Every dependency names one chosen alternative from its `any_of` (possibly one already selected for another reason).
   - The dependency order, cycle checks, `dependencies` and `after` follow these chosen alternatives only, so an alternative that is merely also selected adds no edge.
   - A requested optional dependency counts only as the chosen alternative of an optional dependency that a selected candidate declares; a combination without that isn't complete, and the search goes on to the next one.
   - The first complete assignment is the plan, so earlier categories in the request have priority.
4. **Ties.**
   - The search then tries the other options with identical scores at each choice of the plan, and at each choice of every complete plan found that way.
   - Where the chosen option is new, these are the other new options; where a dependency's chosen alternative was already selected, they are its other already-selected alternatives, because another dependency edge can change which later choices fit and so which candidates the plan needs.
   - Plans are compared only once they are complete.
   - A complete plan whose candidates strictly include another one's is dropped, because it only adds something nothing needs (`EQUAL_RANK_NOT_NEEDED`).
   - Plans with the same candidates are equivalent: they differ only in which candidate is credited with a category or a dependency.
   - If exactly one set of candidates remains, its first plan is used.
   - If more remain, the choice is `AMBIGUOUS_CHOICE` until a pin, an exclusion or a reviewed difference decides.
   - An option with identical scores that can't complete a plan is no ambiguity.
   - These tie attempts count against `search_limit` too.
5. **Fail closed.** A required category with no candidate (`CATEGORY_ABSENT`) or no eligible candidate, an exhausted search (`NO_COMPATIBLE_SELECTION`), an ambiguous choice, a budget above the hardware, an unknown pin, exclusion or optional dependency, or a requested optional dependency that no complete selection uses (`REQUESTED_OPTIONAL_UNUSED`) blocks the plan. So does the search limit (`SEARCH_LIMIT_REACHED`), even when a plan was already found but its ties were not all checked. A partial or unchecked plan is never used.

## The plan (`modops.new-modlist-plan.v1`)

- `search`: status, attempts (the tie check included), limit, and `tie_check` (complete plans found and distinct candidate sets among them).
- `status` (`SELECTED` or `BLOCKED`), `authorizes_download_or_install: false`, `plan_id` (SHA256 over the planner's own hash, the input bindings and the target summary), `inputs` (file name, byte count and SHA256 of each input), `planner` (the SHA256 of `modops.py`).
- `assumptions`: runtime, target resolution, the normalized hardware, budgets, category priority and ranking order.
- `categories` (the choice for each requested category), `selected` (with the reasons for each choice and its scores), `install_order` (dependencies first, then by id), `dependencies` (each from a candidate to the chosen alternative of one of its dependencies), `optional_dependencies_not_included`, `resource_totals`, and `rejected` (every other candidate with its reasons).
- `acquisition` (source identity, retrieval route and expected hash per item, all `NOT_ACQUIRED`) and `install_inputs` (folder name, archive, expected hash, FOMOD answers, `after` dependencies), both in `install_order`, for a later downloader and installer.
- `stages`: `acquire` (NOT_AUTHORIZED), `verify-archives`, `install`, `skse-scan`, `plugins-check`, `conflict-review` (NOT_IMPLEMENTED), `generators`, `localization` and `runtime-qa`.
- `gaps`: what the plan does not establish. There is always an acquisition, artifact, conflict and runtime gap, plus the synthetic catalogue, documented-only runtime support, estimated resources, incomplete zh-TW and target findings.

The same input bytes and the same `modops.py` produce byte-identical plans. Resource totals add up the declared per-candidate figures: they prove neither frame time nor VRAM use nor a runtime PASS.

## Not covered yet

- Downloading is the separate [`acquire-new-modlist`](NEW-MODLIST-ACQUISITION.md), which re-verifies the plan first; login, CAPTCHA, payment, a missing Nexus Premium entitlement and unclear rights stop for the owner.
- Installing is the separate [`install-new-modlist`](NEW-MODLIST-INSTALL.md), into a new trial profile only; it needs a plan made with `--target-mo2` and a `COMPLETE` acquisition. `install` / `install-list` do not read plans.
- Record, asset and script conflicts and patch generation: only declared conflicts, families and dependencies are applied.
- Runtime: frame time, stability, visuals and zh-TW coverage need runtime QA on the installed files.
