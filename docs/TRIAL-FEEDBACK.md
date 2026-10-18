# Trial feedback reader (`trial-feedback`) — source only

`python tools/modops.py trial-feedback` is an explicit, offline, read-only reader of the evidence that one trial-bound `scripts/runtime/Invoke-QaLaunch.ps1` run (`-TrialReceipt`, optionally `-TrialAdmission`) left in its output folder.
- It writes a `modops.trial-feedback.v1` document (in the opt-in locally observed mode a `modops.trial-feedback.v2` one, see *Input modes*) that keeps the **original verdict** and an **unqualified reassessment** apart, lists every byte it read, and derives deterministic, receipt-owned leads.
- It is the consumer half of the producer-side trial binding described in [AUTOMATION-STATUS.md](AUTOMATION-STATUS.md).
- It is written, reviewed by reading only, and **not tested, compiled, built, probed or run**; nothing in this page is a qualification.

It is not a feedback orchestration: it is not registered in `update-cycle` or `next`, and the only launcher entries are explicit manual cards and buttons: the reader (*Read trial feedback (diagnostics only)*), its read-only saved-run inspection, the separate producer-side button *Run one trial-bound observed launch (not full QA)*, which starts one `Invoke-QaLaunch.ps1` run for you (it really launches the game; see [NEW-MODLIST-LAUNCHER.md](NEW-MODLIST-LAUNCHER.md)), the connected pair *Observe saved trial and retain UNPINNED feedback* / *Inspect retained trial observation (read-only)* of [Connected observation](#connected-observation-observe-trial-feedback--source-only-unqualified-unexecuted) below (its execute action also really starts the game once, through the backend's own native session), and one DEFAULT-OFF exception to that blanket statement: the fresh-list card's initial observe-once consent, whose same uninterrupted ordinary fresh-list invocation may hand over the connected command once under its own click-time authorization (source-only; see [NEW-MODLIST-LAUNCHER.md](NEW-MODLIST-LAUNCHER.md)).
- The reader card: the caller supplies every path and, in the ordinary pinned mode, every digest (or ticks the unpinned locally observed option instead), the page reads, hashes and creates nothing, derives its own fresh output names, and reports raw process diagnostics only - that card has no attachment, verification or adoption into a saved run and no orchestration.
- A separate read-only command, `inspect-trial-feedback` (see *Saved-run inspection*), checks one saved document and report against one saved run; for its own entry it adds no durable adoption, remediation or native continuation either (the connected command below is a third, separate entry with its own checked, unsigned association).
- The producer `trial-feedback` and every helper it uses are unchanged by that command; the connected `observe-trial-feedback` command below does not reuse or change the reader's own path, it drives the unchanged producer guards with its own bounded native session.
- It proposes no rule, disable, update, removal or remediation, and a successful exit means only that recorded bytes agree with each other.
- It is never runtime verification, acceptance, full-list qualification or permission to write anything.

## Use

```powershell
python tools/modops.py trial-feedback `
  --target-mo2 <MO2 instance> --receipt <MO2>\modops\new-installs\<12 hex>\receipt.json `
  --launch-dir <Invoke-QaLaunch -OutDir> (--expect-result-sha256 <64 lowercase hex of result.json> | --locally-observed-inputs) `
  --formal-baseline <the baseline the launch used> --out <new .json below private-evidence> `
  [--expect-verdict-sha256 <64 hex of verdict.json>] [--reassess-rules <explicit .json>] [--report <new .json below private-evidence>] `
  [--launcher-evidence-root <exactly %LOCALAPPDATA%\SkyrimModOps\evidence>]
```

`--report` is the existing global option (before the command name, as for every command).
- Exactly one of `--expect-result-sha256` and `--locally-observed-inputs` is required (both, neither, a malformed boolean or an expected digest together with the observed option are refused before any file is read; `--expect-verdict-sha256` belongs to the pinned mode only).
- In the pinned mode the caller's SHA256 of `result.json` is compared before any byte of the file is used.
- `--launch-dir` must be at the path the binding records for its pre-audit files (a moved folder is refused, not adopted).
- Limits are fixed (no option raises them): 512 MiB read in total, a 120 s monotonic deadline, 64 MiB per native record, 32 MiB for the baseline and pilot summaries, 16 MiB for the result, verdict, pre-audit report, receipt and logs, 1 MiB for the rules, at most 32 scenarios, 16 crash logs, 4096 top-level entries, 200000 parsed values and depth 32.

## Producing the launch folder from the launcher (explicit, source only)

The launcher's card has a producer button, *Run one trial-bound observed launch (not full QA)*, which invokes the existing `Invoke-QaLaunch.ps1` once with the card's receipt and baseline fields, an explicit trial profile name, an optional admission manifest and a fresh `trial-launch-<guid>` folder below the launcher evidence root (no scenario, frame, keep-running or other switch).
- It is explicit, runs no reader, never reads or hashes the output and is not full QA or acceptance.
- The requested output folder is logged only as an unverified hint, never put into the reader's *Launch output folder* field by a callback: user edits are preserved, the folder is not claimed to exist or to hold a binding, and the card neither supplies a `result.json` digest nor ticks the locally observed option for you.
- The explicit baseline is also pinned in the child environment for nested Python commands; a refusal can retain evidence because some producer checks run after output-folder creation.
- To read it, supply your own digest or explicitly choose `--locally-observed-inputs`, select an existing output subfolder and the baseline, and press the reader button yourself.
- Every producer-side refusal (receipt, profile, audit, baseline coverage, local saves, fresh folder) stays in the script.
- Source only, never built, tested or run.

## Input modes

- **Pinned (default, schema v1):** the caller's digest of `result.json` (and optionally of `verdict.json`) is compared before any byte is used; behavior, fields and statuses are unchanged, including exit 0 for consistent recorded bytes.
- **Locally observed (opt-in `--locally-observed-inputs`, schema `modops.trial-feedback.v2`):**
  - an explicit, lower-provenance diagnostic.
  - `result.json` and an existing `verdict.json` are read once through the same bounded reader, with no caller expectation, after the unchanged baseline and protected-path checks; the digest and size are taken only from that one captured read (never a second read) and recorded in the ledger as locally observed, unpinned.
  - The document carries a required `input_observation` (`modops.trial-feedback-input-observation.v1`: mode `locally-observed`, `caller_pinned` false, `independent_verification` false, the `result` and `verdict` digest and size or `verdict` null, and a fixed note), `caller.expect_*` stay null, and the gap `CALLER_INPUTS_UNPINNED` is present in every branch.
  - A complete observation is therefore never `CONSISTENT_RECORDED_EVIDENCE`, never outer `PASS` and never exit 0: an original or reassessment FAIL stays `FAIL_RECORDED` (exit 1), an owner deferral stays exit 4, and anything else is `NEEDS_HUMAN_REVIEW` or the incomplete form (exit 3).
  - The `not_judged_result_hash` limit is reworded for this mode (the bytes were locally observed with no prior caller expectation) and `binding.validated` says the digest is an unpinned read-time observation, never that a caller hash matched.
  - All flags stay false.
  - Nothing proves that the observed bytes are the ones the producer wrote or the caller reviewed.

## Paths and what is read

- Windows only.
  - Every path is an ordinary absolute drive path (no UNC, device, extended-length, drive-relative, stream, trailing dot or space, wildcard, control or reserved name, no `~digit` short name), must equal its own resolved path (a SUBST, short-name, junction or network alias is refused, never adopted) and every existing ancestor must be a plain folder, not a link or reparse point.
  - Inaccessible metadata is a refusal, not an absence.
  - No drive is manipulated and the reader starts no external native process and launches no game.
  - The one operating-system lookup it makes beyond file metadata and reads is the existing Windows Known Folder lookup of the Documents folder (`documents_dir`), used only to locate and protect the game's saves and settings tree; no new native API is added to reconcile `LOCALAPPDATA`.
- Read, each once, by metadata first and then bytes: the launch folder's fixed files (`result.json`, `trial-preaudit.json`, `trial-preaudit.native.json`, `verdict.json`, `verdict.native.json`, `launch-identity.json`, `launch-identity.json.game.json`, `skse64.log`, the crash logs the result lists, and for each bound scenario `pilot-<stem>/pilot.json` and `pilot-N.native.json`), the one install receipt at its exact location, the explicit formal-save baseline, and an optional explicit rules file.
  - The baseline is read first, after the argument and gameplay-tree checks and before `result.json`: its roots, its folder and the default baseline folder are checked against the launch folder, and only then is `result.json` opened; the baseline bytes are later compared with the binding's size and SHA256 from that one read, not read again.
  - The running `tools/modops.py` is also read once, through the same bounded reader, only to hash it for the "same build" provenance field; if it cannot pass the path, size and budget checks it is not read and the field says so.
  - Paths recorded inside those files are compared, never opened, and no declared toolkit code path is opened, imported or executed.
  - Not read: the current modlist or profile contents, mod folders, the game, saves (the baseline's roots are used only for protection and never listed), payloads, the VFS, scenario files, screenshots, frames, recordings, the admission or `--install-report`.
- Output: one new `.json` (and optionally one report) in an **existing** folder **below** this checkout's `private-evidence/`.
  - This deliberately narrow domain avoids trusting an unrecorded target-game setting for arbitrary writes; it is not a portable launcher path.
  - The destinations must be fresh, distinct, outside the target and configured MO2 instances, the configured game folder, the game's saves/settings tree, the formal-save baseline folder and roots, the launch folder, every input, and any marker folder (cache, Pandora, generation, MO2-like, game).
  - No folder is created.
  - Each file is published independently (a same-folder O_EXCL temporary, fsync, a no-replace rename after every destination and input observation is checked again); only the temporary this call created is removed on failure and an existing file is never replaced.
  - There is no claim of an atomic two-file transaction.
  - Missing configured protection paths (`MODOPS_MO2_ROOT`, `MODOPS_GAME_DATA`) refuse rather than guess.
- Output domain.
  - Without `--launcher-evidence-root` the behavior is exactly the one above: this checkout's `private-evidence/` (which must exist) is the only root.
  - With the explicit `--launcher-evidence-root PATH` the single output root is instead the launcher evidence folder, and nothing else is a root: there is no arbitrary `--out-root`, no fallback to a temp, app or checkout folder, and no folder is created (it must already exist as a plain folder).
  - `PATH` must equal, after normalization and case-insensitively only (nothing is resolved or adopted), `<LOCALAPPDATA environment value>\SkyrimModOps\evidence`; the value must be set, non-empty and an ordinary absolute path, and the same alias, reparse-point and inaccessible-path refusals apply to the whole ancestry.
  - That environment value is **not** an authenticated Windows Known Folder and proves nothing about who owns the folder; it is a constrained, configurable location only.
  - The launcher (C#) derives its own folder from the Windows known-folder API, which may differ from the environment (for example a redirected profile or a changed `LOCALAPPDATA`): the reader does not read the registry or call a native API to reconcile them, so a different path is **refused**, never adopted or repaired by the reader.
  - A launcher integration must pass exactly the environment-derived folder or stop.
  - Both `--out` and `--report` must then be distinct fresh `.json` files in existing plain folders strictly below that one root; mixing the two domains in one call is impossible.
  - The launcher root must be disjoint, in both directions, from the running toolkit, from the sibling payload tree `<LOCALAPPDATA>\SkyrimModOps\app`, from the target and configured MO2 instances, the configured game folder, the game's saves/settings tree, the default formal-save baseline folder and every root listed by the explicit baseline; these are checked before the root is used, the baseline roots before `result.json` is opened.
  - Launch evidence and individual inputs are looser, because retained launch folders normally live below the same shared storage: the root must not equal or lie inside the launch folder or the baseline's own folder and must not be an input file, but it may be a common ancestor of them in a separate branch.
  - Every actual `--out` and `--report` destination is still fully guarded against the launch tree, the baseline folder and every named input.
  - The root's identity and plain ancestry are pinned and compared again, with every protected boundary and the absent destination, before each independent create-only publication.
  - Nothing is deleted, moved or migrated, and a refusal before the writer is released writes no failure report in an unvalidated root.
- Why never a payload folder.
  - The launcher unpacks its payload to `<LOCALAPPDATA>\SkyrimModOps\app\<manifest id>` and may delete and replace that folder when verification fails; retained feedback evidence must never live where a payload replacement can remove it, so the payload tree is excluded as a root and as an ancestor of the root.
  - Because the `LOCALAPPDATA` value is unauthenticated, this is also enforced on the exact ancestry of the selected root, when the root is selected and again before every publication (`tf_root_check`), and on the exact ancestry of the folder of each actual `--out` and `--report` destination, in `tf_destination` right before each publication, so every folder between the selected root and the destination is inspected as well, not only the root itself.
  - A folder (root or destination folder) is refused when it, or any ancestor, has a `SkyrimModOps` folder name directly followed by an `app` folder name (case-insensitive, whichever payload version it names), or holds a `tools` folder that contains `modops.py` (a Skyrim-ModOps toolkit root, whichever version or checkout).
  - For example, a destination in an existing folder such as `<root>\archive\SkyrimModOps\app\<version>\subdir`, or below another toolkit checkout kept under the root, is refused even though the root itself passes.
  - These are metadata probes only: no file content is read, imported or executed, a link or reparse point at `tools` or `tools\modops.py` is not followed and refuses, and a probe that cannot be inspected refuses.
  - This detects exactly the Skyrim-ModOps toolkit and payload layouts; it does not identify arbitrary other code folders or arbitrary code and it does not authenticate the environment value.
  - The checks are not locks: a folder can still change between the last metadata probe and the create-only rename.
  - The default (checkout `private-evidence`) domain does not run this extra destination-ancestry check.
- The new output is private data, not export permission, and this domain is a backend prerequisite only.
  - The launcher's reader card is a separate **source-only** UI change (never built, tested or run): it passes exactly its own evidence folder as `--launcher-evidence-root` only when that folder equals the `LOCALAPPDATA` environment value's `SkyrimModOps\evidence` spelling, and otherwise refuses before any child process starts, with no environment override and no payload fallback.
  - The connected observe/inspect pair on the same card is a separate **source-only** UI change too, also never built, tested or run.
  - Its two derived names are placed only in an **existing** subfolder **strictly below** that root, which you select in a required folder picker (the root itself is shown on the page as text and is never a destination: `tf_destination` refuses a parent equal to the root, as it always did).
  - The page compares that choice as text only (one string-only normalizer, no `Path.GetFullPath`: separators normalized, case kept and compared case-insensitively, `.`/`..`, empty components, trailing dot or space, wildcard characters and `~digit` short names refused, nothing expanded, resolved or probed by IO; it is not a filesystem proof), creates no folder, and never claims an output exists; the toolkit proves the selected folder's real path, plain non-link ancestry, markers and protected trees immediately before each write and refuses if it is absent, aliased, protected or a marker folder, and, in the launcher domain only, a toolkit or payload folder (the checkout domain sits inside its own toolkit and makes no such exclusion).
  - An evidence root with no usable subfolder is an explicit unsupported precondition, never auto-created.
  - No successful or qualified packaged-launcher integration is claimed.
- The report writer is withheld until every protected root, including the baseline's own, is known and both destinations passed; an earlier refusal prints its error and writes no failure report. A refusal after that point exits 1 with a failure report and no feedback document.

## Evidence checks (any contradiction refuses; nothing is coerced)

Strict UTF-8 JSON (one leading byte order mark only on PowerShell-written or bounded-input files; the installer receipt is exactly its canonical serialization), no duplicate key, no non-finite or oversize number, no booleans as integers, objects at the root.
- Then: the producer's exact `modops.qa-trial-binding.v1` key set and types, with `profile_lists_match_audit` true and `runtime_ready`, `accepted`, `authorizes_write` false; the target, receipt, baseline and launch folder against the arguments; the receipt against the binding's size/hash, `audit_receipt_problem` (a pure structural check) and the binding's profile name and `dir_id` (an exact integer pair; a rounded value is refused); the pre-audit report and native record against the binding (a PASS `audit-new-trial` stage report with a PASS `modops.new-trial-audit.v1`, three false flags, the exact receipt, attempt, trial and journal, the admission intent digest when an admission is bound and none otherwise, the producer's closed `-B modops --mo2 … audit-new-trial …` argv, timeout 900, exit 0, a cleanly finished tree; the pre-audit and verdict native records stay strictly clean); the result's lists against the audit's lists; and an exact result schema (unmodelled keys, frames, scene, handoff and fallback telemetry refuse).
- Process identities are cross-bound as recorded values only; no process is queried.
- A pilot's native record must have the exact outer keys of `Invoke-QaRecordedNative`, a runner result containing a known `Reason`, an integer `ExitCode` and boolean process flags, and the producer's exact argv; one that records a timeout, start failure, limit or uncleaned process tree is not refused but reported as the consumer finding `PILOT_NATIVE_UNCLEAN` with its recorded reason, exit code and cleanup flags (never marked clean), and only its exit-code/outcome cross-check is skipped.
- A malformed or contradictory record or argv still refuses.
- An owner-deferral result (`not_started` `OWNER_ACTIVE`) must be exactly the producer's deferral form, with no dialogs or screenshots, before anything else is decided; extra fields refuse even when no `verdict.json` exists.

## Outcomes and exit codes

| `feedback_status` | When | Exit |
|---|---|---|
| `NO_OBSERVATION_OWNER_ACTIVE` | the producer deferred because the owner was at the PC; its DEFER verdict validates; no rejudging, no leads | 4 |
| `INCOMPLETE_NO_AUTHORITATIVE_VERDICT` | no final `finished`/`verdict`, no `verdict.json`, a leftover `verdict.pending.json` or verdict `INVALID`; nothing is rejudged, no lead, no clean flag; the recorded `lifecycle_errors`, `target_capture_error`, `dialogs`, `crash_logs`, `game_stop`, `game_exit_code` and `formal_saves_after` are kept (bounded, clipped text, labelled recorded and not judged, absent keys listed) | 3 |
| `FAIL_RECORDED` | the original verdict or the reassessment is FAIL; neither is downgraded | 1 |
| `NEEDS_HUMAN_REVIEW` | any other discrepancy, consumer finding, gap or non-PASS status (including a game that was not cleanly closed) | 3 |
| `CONSISTENT_RECORDED_EVIDENCE` | original and reassessment PASS, no consumer finding or gap, a clean close, and equal finding sets | 0 |

A launch with no binding (including `TRIAL_BINDING_FAILED`), a malformed binding or identity, or a contradicting native record is a refusal (exit 1) and publishes no feedback or lead document. The original and reassessed statuses and findings are never ranked against each other.

## Reassessment

The existing `judge_launch` is called unchanged on the validated result, the recorded SKSE log (or none), every bound scenario (one the run never reached, or that left no summary, appears as a missing pilot and a consumer finding), no frames, and rules that are either the explicit `--reassess-rules` file (through `load_rules(data=...)`) or a fresh copy of the built-in defaults with an empty `known_rejected`; the global `--rules` and `MODOPS_RULES` are ignored.
- Expected DLLs come from the receipt's SKSE plugins with a loading verdict and from `--expect-loaded` of the recorded `qa-verdict` argv, each labelled by source.
- A recorded `--install-report` is not read and stays an explicit unreproduced gap.
- The reassessment judges the final `result.json` (rewritten after `qa-verdict` judged an earlier copy), so differences from the original are listed, not hidden; `LISTS_CHANGED_SINCE_LAUNCH` is labelled as a current-state finding the reader cannot reproduce.

## Leads

Only from SKSE-log refusal lines, unmet DLL expectations and the non-system modules of probable crash-log frames, and only when the name matches a file the receipt declares.
- A name the receipt does not declare is not a lead (the SKSE log, the crash logs and the original findings still carry that evidence); with no readable SKSE log there is no expectation lead, because a missing log does not show that a DLL failed to load (`SKSE_LOG_MISSING` stays a finding).
- `SYSTEM_MODULES` are excluded and listed; ambiguity and every matching mod are kept.
- The logs are time-window copies, so a lead is not a cause.
- There is no provider lookup, ranking, proposed rule or remediation.

## Document

`modops.trial-feedback.v1`: `feedback_status`, `outer_status`, `flags` (`runtime_qualified`, `runtime_ready`, `accepted`, `authorizes_write`, `full_list_qualified`, `authenticated`, `live_identity_verified`, `public_export_permitted`, all exactly false), `caller` (the caller's digests, null in the locally observed mode, the rules path and `output_domain`: the selected domain name, `toolkit-private-evidence` or `launcher-localappdata-evidence`, with its root as the normalized path spelling that was supplied (the default may already be a resolved path; it is not a promise of the on-disk letter case) and how it was selected; metadata inside schema v1 or v2, not authority), `binding` (validated checks, declared toolkit hashes, same-build provenance boolean), `lifecycle`, `original`, `reassessment`, `comparison`, `pilots`, `crash_logs`, `skse_log`, `leads`, `sidecar_notes` (relayed vision answers only), `consumer_findings`, `gaps`, `limits` and `bytes_read` (role, path, size, SHA256, the caller's digest and what bound the file).
- The locally observed mode writes schema `modops.trial-feedback.v2` with the same sections plus `input_observation`.
- Tables are bounded; diagnostic text is cut with a flag, names and paths never.

## Saved-run inspection (`inspect-trial-feedback`)

**Source only: never compiled, tested or run.**
- A read-only command that checks the consistency of ONE saved `trial-feedback` document and its stage report against ONE saved launcher run state and the install receipt that run names.
- It writes **nothing**: no document, no stage report, no folder.
- The global `--report` is refused (`ARGS_INVALID`), and the report writer is withheld before anything else, so even a refusal publishes nothing.

```powershell
python tools/modops.py --mo2 <settings MO2> inspect-trial-feedback `
  --target-mo2 <MO2 instance> --run-state <evidence>\new-modlists\<32 hex>\run.json `
  --document <folder>\trial-feedback-<32 hex>.json --feedback-report <same folder>\trial-feedback-<same id>.report.json `
  --formal-baseline <the baseline the launch used> [--launcher-evidence-root <exactly %LOCALAPPDATA%\SkyrimModOps\evidence>]
```

The report option is `--feedback-report` so that it cannot clash with the global `--report`.
- The command is Windows only.
- The evidence domain is the same one the producer uses (this checkout's `private-evidence`, or the fixed launcher evidence folder on the explicit root); the run state must be exactly `<evidence>\new-modlists\<32 hex>\run.json` and the document and report two files named by one 32-hex id in one existing plain folder strictly below the evidence root (they need not be in the run folder, so the manual card's output is accepted).

**Order: protection first, content last.**

1. Arguments only: Windows, ordinary spellings, four different files, no global `--report`.
2. Metadata only: the four inputs and the target are plain, un-aliased and present; the protected gameplay trees are those of the producer (the target, the configured MO2, the game folder, the saves tree, `--mo2` if different) plus the default baseline folder. None of the four inputs (the baseline too) may lie inside a gameplay tree; each passes the marker ancestry guard; in the launcher domain each input's folder also passes the toolkit/payload ancestry check and the root checks (`root_bounds`, `root_inside`, which are what `tf_root_check` really tests) run before any read.
3. **The baseline is read first** (`tf_baseline`, one bounded `tf_read`).
   - Only then are the run state, document and report checked against every baseline root, the baseline's own folder and the default baseline folder; the baseline itself is never checked against its own folder or roots.
   - In the launcher domain the baseline's roots and folder are added to `root_bounds` and `root_inside` and `tf_root_check` is repeated before any other read.
4. The run state is read (`run_state`), validated (supported launcher schema, `target_mo2` equal to `--target-mo2`, a receipt path of the form `<target>\modops\new-installs\<12 hex>\receipt.json`, a 64-hex receipt digest, `runtime_qualified` and `fully_automated` absent or false), and the receipt scope is proven **before** the report, document or receipt is read.
5. The report, then the document are read (`feedback_report`, `feedback_document`) as strict canonical JSON: each must equal `plan_json_bytes` of itself.
6. The document and report are validated, then the unchanged `tf_receipt` reads the receipt (see below), and the leads are re-derived.
7. A bounded diagnostic is built completely in memory, the budget, deadline and root checks run and `tf_recheck` re-observes every file and pinned folder (a re-observation, not a lock), and only then is anything printed. A refusal prints the usual error on stderr and nothing on stdout.

**The receipt exception.**
- Nothing in a gameplay tree is generally readable.
- Only the receipt derived from the validated run state, in exactly the form above and matching the document's binding, is read through `tf_receipt`, and only after it is proven to lie inside its own target MO2 tree and in no other gameplay tree, no baseline protection (default baseline folder, baseline folder, baseline roots), not in the evidence root and on or under no input; the ancestors above the target pass the marker guard, and in the launcher domain the receipt's folder passes the toolkit/payload ancestry check.
- No other file the document declares is opened: no source, log, crash log, payload, pilot summary, scenario, identity file or admission.

**What is validated (any inconsistency refuses; nothing is coerced).** The actual producer code is the authority for every field:

- Report: the exact `StageReport.to_json` key set, stage `trial-feedback`, an empty rollback, the document as its only output with the SHA256 of the document bytes read now, inputs equal to the document's byte ledger, and the findings or human action `finish()` derives from the outer status (the original FAIL is never shown as PASS).
- Document: schema v1 or v2 and their fixed pair of `feedback_status` and `outer_status`; the exact top-level keys of its branch (owner deferral, incomplete, complete); all flags false; `caller` and `output_domain` against this inspection's domain and root; the document's `binding` section (the producer's `binding_doc`, not the raw launch binding) with exact types; the byte ledger (unique paths, roles, per-role caller digest and `bound_by`, recorded file names and places, total and budget); the limit codes of its mode; consumer findings and gaps; for v2 the `input_observation` record equal to the ledger and the unresolved `CALLER_INPUTS_UNPINNED` gap, and never `CONSISTENT_RECORDED_EVIDENCE`.
- Saved-run schema: `modops.launcher-new-modlist.v1`–`.v6` are supported (**source-only, unbuilt and untested**).
  - V6 applies if and only if `materializer_packed_inputs` or `localization_packed_interface` is exactly true.
  - Each key, if present, must be exactly true; both must be absent in v1–v5, never false or non-boolean.
  - The interface key requires `localization_rules` to be a nonempty string (a configured localization run in any of the three modes), not `localization_binary` or `localization_inline`.
  - V6 also requires `game_data_provider` present as a strict boolean (true or false); v3/v5 still require it exactly true, and v1/v2/v4 require it absent or exactly false.
  - V4/v5 require `localization_packed_precedence` exactly true and `localization_binary` exactly true (string tables); v1/v2/v3 require the precedence key absent.
  - In v6 that key is optional, but if present must be exactly true with `localization_binary` exactly true; stored false or non-booleans refuse.
  - The accepted asymmetry remains: dropping the precedence key inside v6 is not detected by schema; string-table mode does not require it.
  - V6 carries any otherwise valid combination of the other frozen options through their own keys.
  - This checks the frozen modes only (input-preparation validation remains in the launcher); all existing target/receipt bindings and false runtime/full-automation flags remain required.
  - Accepting a schema grants no native execution, external-file rights or engine-verified packed precedence.
- Association: the baseline read now equals the baseline the document's binding names (path, bytes, SHA256); the receipt read now equals the run state's digest, the document's binding and its ledger row, and its install id equals its folder name; the receipt is structurally valid by `audit_receipt_problem` and matches the binding's profile.
- Branch bodies: each status is re-derived from its own findings, the comparison table is recomputed (`tf_compare`), the feedback status is re-derived from the recorded statuses, findings and clean close, and the SKSE log, crash-log and pilot tables must match the ledger.
  - An early branch (owner deferral or incomplete) does not require the optional rules or any file it never read.
  - A complete document whose reassessment findings reach the producer's 500-row cap is refused with `INSPECT_FINDINGS_AT_LIMIT`: the producer computes status/comparison from the full findings but stores only their prefix.
  - Exactly 500 rows is also ambiguous because no truncation flag distinguishes it.
  - This is an unsupported observation, not evidence that the pair is inconsistent; no status or lead is printed and the check is not relaxed.
- Leads: every lead module must be a file the receipt declares (`tf_declared_skse`), with exactly the receipt's matching mods (at most 16, the total and the ambiguity flag recomputed), and its evidence must name the SKSE or crash log row the ledger holds. A declared receipt digest or a declared lead is never merely trusted.

**Output.**
- One bounded block (at most 200 lines of 400 characters; every evidence-derived text is escaped to one ASCII line and cut) that starts with `RECORD_ASSOCIATION_CHECKED` and states: unsigned, unauthenticated, not runtime verification or acceptance, no state adoption, and that exit 0 is not a feedback PASS.
- It shows the three SHA256 values read now (observation only), the install id, schema and mode, the recorded statuses (original and reassessment labelled unqualified), the counts and codes of consumer findings and gaps, the incomplete reasons or the owner-deferral statement and the re-derived leads ("a lead, not a cause").
- Each lead puts its ambiguity flag, total match count and non-causality label before variable text; any whole-line detail cut is marked with `...`, so long module/mod names cannot hide those labels.

**Exit codes.**
- 0 means only that the checked bindings agree (a recorded `FAIL_RECORDED` may be consistently associated; v2 is never clean). 1 is any refusal.
- These are this manual inspection command's own codes; the connected command's terminals and codes are in [Connected observation](#connected-observation-observe-trial-feedback--source-only-unqualified-unexecuted), and neither command changes the other.

**Limits.**
- The report and the document are written by the same unsigned process, so a consistent forgery of both, or an old pair replayed with their matching run state, is not detected: this is consistency evidence, not authenticity, and status-only agreement is not claimed to authenticate anything.
- `tf_read` is a single-handle read with identity and size comparison and `tf_recheck` a re-observation, neither a lock or a snapshot.
- No directory is enumerated: an orphan document, a report without a document and a refusal-only report are not supported, and both files must be named.
- The launch folder is not bound to the run, so the association is through the receipt only.
- The producer's `limits` code lists must match, so a document from another producer revision is refused, and a baseline kept in a toolkit or payload tree is refused in the launcher domain.
- The launcher's existing strict parser is not used by this Python-side path and is not claimed to be integrated.
- The launcher button shows only the process diagnostics log: no durable attachment, no automatic QA production, no remediation and no native continuation.
- Never compiled, tested or run.
- That last sentence is scoped to this manual reader and inspection entry: the connected entry below retains a checked, unsigned association of its own under the saved-run folder, and it changes nothing described here.

## Connected observation (`observe-trial-feedback`) — source only, unqualified, unexecuted

**Source only: never compiled, tested, built, probed or run, and no game was started to write this.**
- A connected command that carries one completed saved launcher run through one explicit invocation: it starts the **actual game through MO2**, then the **same invocation** consumes the unpinned v2 feedback evidence and retains a **checked, unsigned association** after the backend guards.
- It is not full QA, not scenario automation, not performance measurement, not acceptance, not promotion and not remediation, and it is not registered in `update-cycle` or `next`.
- The launcher wiring is described in [NEW-MODLIST-LAUNCHER.md](NEW-MODLIST-LAUNCHER.md#trial-feedback-reader-entry-diagnostics-only).

```powershell
python tools/modops.py --mo2 <settings MO2> observe-trial-feedback `
  --target-mo2 <MO2 instance> --run-state <evidence>\new-modlists\<32 hex>\run.json `
  --formal-baseline <the baseline that run names> --profile <the trial profile name> --session-id <32 lowercase hex> `
  --execute --locally-observed-inputs [--admission <that run's admission manifest>] `
  [--launcher-evidence-root <exactly %LOCALAPPDATA%\SkyrimModOps\evidence>]
```

Inspection of a retained observation uses the **same required fields and the same optional admission/root**, replacing both execution switches with **`--inspect-session`**; it requires no consent and no vision-model availability because it starts no native activity, writes nothing and launches nothing. The global `--report` is refused without releasing its writer.

**Initial-consent hand-over (the paired `--initial-owner-*` arguments) — source only, never compiled, built, tested or run; no game was started to write this.**
- The fresh-list card's default-off observe-once consent is the sole explicit-initial-consent exception to the former blanket no-launch-after-install statement: the same uninterrupted ordinary fresh-list invocation may hand over this connected command once, after its own installation completes and only for a run that really reached `complete`.
- The child command then carries the paired `--initial-owner-utc` (canonical `yyyy-MM-ddTHH:mm:ss.fffZ`) and `--initial-owner-tick-ms` (kernel32 `GetTickCount64` uptime) options - an internal handover protocol, both or neither, with the original 300000 ms lifetime measured from the click and never renewed; the freshness check runs before any bootstrap/evidence IO, before the initial intent publication and before the producer runs.
- Never copy an old pair of arguments to replay a launch: a new start needs a new explicit tick.
- `--inspect-session` of a recorded paired variant rebuilds the same command from the recorded intent, validates only the exact spellings, requires the session id to equal the run folder's own id, and applies no present-day expiry.
- Historical journals remain unsigned and carry no authority.
- An early expiry launches nothing and is visibly logged as such.
- A late expiry inside `Invoke-QaLaunch.ps1` records an unbound `TRIAL_BINDING_FAILED` (the existing `Stop-QaTrialBinding` path, fixed `OWNER_AUTHORIZATION_EXPIRED:` prefix, exit 1, no game call) and the consumer then ends in the existing `ATTACHMENT_INCOMPLETE` exit-1 terminal with no association - **not** `RECORDED_FAILURE_ATTACHED`; the bounded child-log tail rendered for this variant only is unverified escaped text (a fixed last-bytes budget, control-escaped), never parsed for a phase, exit or authorization.
- Attached statuses keep the existing 3 / 1 / 4 mapping; no runtime PASS.
- The explicit standalone observe/inspect entries remain unchanged, the generic `update-cycle` is unchanged, and nothing launches automatically on Load/Resume or replay; long installs, native stages and localization stops still need a fresh explicit manual action.

**Preconditions (a completed saved run only).**
- Saved schemas v1–v6 are supported (**source-only, unbuilt and untested**), with the same frozen-mode rules as saved-run inspection above: v6 if and only if `materializer_packed_inputs` or `localization_packed_interface` is exactly true.
- Each present key must be exactly true, both must be absent in v1–v5, and the interface key requires `localization_rules` to be a nonempty string, not a plugin mode.
- V6 requires `game_data_provider` present as a strict boolean.
- V3/v5 still require the provider true; v1/v2/v4 require it absent or exactly false.
- V4/v5 require `localization_packed_precedence` and `localization_binary` both true; v1/v2/v3 forbid the precedence key, while v6 permits it only as true with string tables true, retaining the dropped-key asymmetry above.
- Every present frozen boolean, including both v6 packed keys, is type-checked.
- Inline-selection rules are unchanged: v1 forbids a selector, v2 requires it, and v6 validates any selection through its own marker, canonical list, digest and inline option.
- The actual `phase == "complete"` and `active == {}` are required; a historical `attempt` and a completed `native_invocation_intent=true` are permitted.
- The **actual** receipt, profile, target and (when that run carries one) admission are bound against the saved run state, and the explicit baseline must be the one that run names.
- Input handles are frozen once, and the **baseline is read first** under the unchanged baseline-first, protected-path, alias/device/reparse and marker guards.
- The producer's own unsupported cases stay unsupported: a baseline that does not cover the required scope, and an audit that needs a human decision, still refuse here as they always did.
- This describes the manual and legacy paths, which are unchanged.
- The automated observed-launch mode of the autopilot (`--observed-launch`, source only; enabled in the committed policy since 2026-10-18 and needing the user's consent) is separate: it works in the marked dedicated MO2 instance only, applies exemption rule v1 to other pipeline-created trial profiles, and lets a NEEDS_HUMAN audit through to its launch only when every human finding is one of the seven (e) incomplete-analysis classes (`audit_launch_gate`); see [AUTOMATION-STATUS.md](AUTOMATION-STATUS.md).

**Artifacts.**
- All destinations are derived inside the **existing saved-run folder** using the prescribed session names, and every session destination must initially be **absent** — even an orphan blocks reuse, and no destination is ever replaced.
- Per-step intent, outcome, association and terminal documents are create-only.
- There is **no `run.json` mutation**, no replay, no automatic repair and no state adoption.
- Native descendants must exit naturally on their own and the capture must be complete before feedback continuation: a forced, partial or unproven cleanup stops the feedback rather than continuing it.
- Only the original invocation is covered; a later invocation needs a fresh session id and the full checks again.
- A job coordinate names only the new path while the owner's handle exists: there is no guaranteed name lifetime after that handle is closed, and no arbitrary manual or legacy launcher is addressed.

**Execute terminal/exit contract:**

| Terminal | Exit |
|---|---:|
| `DIAGNOSTICS_ATTACHED_NEEDS_HUMAN` | 3 |
| `RECORDED_FAILURE_ATTACHED` | 1 |
| `DEFERRED_ATTACHED` | 4 |
| `INCOMPLETE_ATTACHED` | 3 |
| `REFUSED`, `NATIVE_INCOMPLETE`, `ATTACHMENT_INCOMPLETE` | 1 |

A **missing terminal means the observation is interrupted or ambiguous**, not that nothing ran; a negative or otherwise unexpected exit is not "no code". Inspection returns **0 only for complete checked record consistency**, 3 for interrupted or incomplete chains, and 1 for a refusal, an inconsistency or a native or attachment failure.

**What it never means.**
- The v2 `CALLER_INPUTS_UNPINNED` gap is never clean; the association is a checked **unsigned** record, not authenticated provenance, and the evidence is attach-time, not original.
- Every authority flag stays false.
- Neither mode ever returns runtime PASS, runtime verification, full-QA or acceptance, and neither one promotes, remediates, adopts run state, or grants any native, rights or write authority.
- The manual v1/v2 feedback-document reader and the saved-run inspection protections above are retained; saved-run schemas v1–v6 follow the strict frozen-mode rules above, without changing the feedback-document schemas.

### L3b saved-run test-phase notes (NOT RUN)

The launcher validator and both Python saved-run readers (`ti_capture` / `to_state`) use the same `localization_rules` nonempty-string requirement for `localization_packed_interface`.
- Check loose-only packed runs with rules, and refuse missing, empty or non-string rules even with a plugin mode set.
- Keep the exact v6 schema/key coupling, strict booleans and every target, receipt, baseline and authority check unchanged.
- This is source-only, untested and runtime-unqualified; the separate localization v4 export/build-with-package, admission, launcher manifest and flag-absent v1 identity checks remain deferred.
- No feedback-document schema or runtime permission changes.

## Limits (also written into every document)

Nothing is locked: observations are compared again before publication, but a file can change in between.
- The evidence is unsigned; the hashes bind the bytes read now, not the moment or process that wrote them, and the original verdict and its supporting files are not hash-bound by the producer's result (no manifest was retrofitted into producer v1).
- The admission proof is the recorded pre-audit assertion, not independently reverified.
- The toolkit hashes bind the listed bundled files only and the recorded runs were not hermetic; the "same build" boolean compares the hash of this running file (read explicitly and charged to the byte budget, never imported or executed) with the declared `tools/modops.py` as provenance only, with no authenticity or same-build authority.
- The document holds private paths and is not permitted for public export.
