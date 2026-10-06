# Skyrim-ModOps agent guide

Skyrim-ModOps is the owner's private Python and PowerShell toolkit for planning, validating and running Skyrim Special Edition modlist operations through Mod Organizer 2 (MO2). The project also covers work on the owner's modlist itself: installation, patching, generators, Traditional Chinese localization and runtime QA.

This file is the single project contract for every coding agent (Claude Code, Codex, Pi). Tool-specific files may add detail but never contradict it. Historical Event90/Event180/Event181 governance, receipts, failures and routing decisions are immutable evidence only. They restrict current work only where an active safety boundary or acceptance gate says so.

## Workspace

- Workspace root is `D:\Skyrim-ModOps-Codex-Workspace`. Edit only in the primary checkout `w/`. `repository/Skyrim-ModOps/` is the shared Git directory and `worktrees/` holds linked worktrees; never move or delete either with filesystem commands.
- Remote: private `github.com/always7895/Skyrim-ModOps`. `main` is far behind; active work lives on `develop/**`, `routing/**` and `validation/**` branches.
- Current state and next action: `.pi/HANDOFF.md`. Runtime evidence: `private-evidence/`. Both are local and untracked.
- Complete pre-renewal state (Event-era governance, workflows, receipts): tag `archive/pre-renewal-20260925`.

| Path | Contents |
|---|---|
| `tools/modops.py` | Modlist CLI (Python standard library only): SKSE loader prediction, Nexus update check, pre-install mod check (`mod-check`), FOMOD-aware installer, reconcile, carry-over, config merge, zh-TW overlays and queue, generators, runtime verdict, profile sync, cleanup, snapshot/restore, and the `update-cycle` / `next` / `status` orchestrator; every command can write a `--report` stage report |
| `tools/nexus_mcp.py` | Read-only Nexus MCP server (stdio, standard library): mod search, requirements, files, the author's update chain of a file, archive identification by MD5, and the downloads the open `auto` cycle waits for. `.mcp.json` registers it as `nexus` next to the GitHub MCP server `github` |
| `tools/chatgpt_review.py` | Code review by ChatGPT in the browser (standard library): sends the exact bytes of a diff file through the owner's local chatgpt-web-mcp server (`D:\chatgpt-web-mcp`, registered as `chatgpt` in `.pi/mcp.json`), answer tier Pro first and 极高 only when Pro is out of quota, on its own Chrome profile (`~/.chatgpt-web-mcp-skyrim`), and reads the answer from that browser over DevTools; `python tools/chatgpt_review.py review <diff>` |
| `tools/codex_mcp.py` | Code review as an MCP server (stdio, standard library): runs the ChatGPT app's Codex CLI read-only on the exact bytes of a diff file, GPT-6 Astra at xhigh on the owner's ChatGPT plan; `python tools/codex_mcp.py review <diff>` does the same from a shell. `.mcp.json` registers it as `codex` |
| `tools/Launcher/` | Windows launcher (C#, the compiler that ships with Windows): `Build-Launcher.ps1` embeds the toolkit into `bin/SkyrimModOps.exe`, `Test-Launcher.ps1` tests its non-UI logic |
| `config/modops-rules.json` | Owner decisions as data (mod names, globs and choices only, tracked in Git), read by `modops.py`: FOMOD answers, keep-disabled mods, preserved keys, generators, performance baseline, `update_cycle` stage order |
| `scripts/runtime/` | MO2/Skyrim QA: `SkyrimQa.ps1` (library), `Invoke-QaLaunch.ps1` (observed launch), `qa_pilot.py` + `scenarios/` (System-One scenario driver), `qa_vision.py` (visual verdicts), `Probe-Mo2Vfs.ps1` |
| `scripts/development/` | `Bounded-Native.ps1` runs native commands with limits, plus its test |
| `scripts/check_public_privacy.py` | Privacy gate for public exports, plus its regression test |
| `tests/` | `test_modops*.py` and the synthetic MO2 builder `mo2fixture.py` |
| `docs/` | Mod source and best-available selection policies |
| `localization/candidates/` | Staged Traditional Chinese localization candidates |
| `.claude/skills/` | Project skills, also loaded by Pi: `project-maintenance`, `skyrim-runtime-qa`, `skyrim-mod-update` |

The Go supervisor, contracts, schemas, fixtures and receipts were retired on 2026-09-25; they remain in Git history and under the archive tag.

## Build and test

```powershell
python -B -m unittest discover -s tests -p "test_modops*.py"
python -B scripts/test_check_public_privacy.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/development/Test-Bounded-Native.ps1
```

- CI (`.github/workflows/ci.yml`, runner21 only) also parses every tracked `.ps1` with the PowerShell 5.1 parser, requires its UTF-8 BOM, rejects `Invoke-Expression`, and byte-compiles every `.py`.
- The System-One scripts (`qa_pilot.py`, `qa_vision.py`) run with the decider's own environment, `D:\AI\system-one\decider-2b-vision\.venv\Scripts\python.exe`; everything else needs only the standard library.
- Run native tools (xEdit, generators, game helpers) through `Bounded-Native.ps1` or MO2's `run` command. Keep the original argv and results before asserting, and check exit code, process cleanup and postflight errors.
- Use deterministic tools, never model judgment, for SHA256, byte equality, file counts, Git ancestry, exit status, CI status and remote SHA equality.

## Local model

- `python tools/modops.py auto` runs the whole update: hardware, settings check, Nexus update list, then `update-cycle`; rerun it after exit 3 or 4 to resume. The launcher (`tools/Launcher`, built by `Build-Launcher.ps1` into `SkyrimModOps.exe`, Traditional Chinese or English) runs `auto` and resumes it after exit 3 or 4, checks a Nexus mod before it is installed (`mod-check`: facts and a verdict from code) and installs it into the QA profile or a separate trial profile, chooses the text model or the System-One folder (`%APPDATA%\SkyrimModOps\model.json`; tests set `MODOPS_NO_MODEL_CONFIG=1`), edits the machine settings and runs the other commands. Outside a checkout it carries its own copy of the toolkit and keeps its settings in `%APPDATA%\SkyrimModOps`.
- A local agent or the owner can also drive a cycle step by step with `python tools/modops.py next --cycle <evidence>/cycle.json`, executing the one command it prints and stopping on exit 3 (NEEDS_HUMAN), 4 (DEFER) or 5 (ROLLBACK_FAILED). Every verdict comes from code; no planning judgment is needed.
- The local text model only translates. Set `MODOPS_LLM_BASE_URL` and `MODOPS_LLM_MODEL` to any OpenAI-compatible server on loopback (a LAN or remote endpoint needs `--allow-remote`). Any model may be used; translation waits while SkyrimSE runs, and every returned string must pass the deterministic validator before it is imported.
- The owner may instead translate on their Claude subscription through the official Claude Code CLI (owner decision 2026-09-28): endpoint `claude-code:subscription`, models `haiku` (default) or `sonnet` only, chosen on the launcher's model page. It runs only after the owner's saved statement there that usage credits are off at claude.ai Settings > Usage, with the residual risk accepted. No agent sets that statement for the owner or sends live probe requests. It never stores or falls back to an API key, and stops at any sign of tools, another model or usage credits.
- The owner may also translate with their Google account through the official Gemini CLI, pinned to 0.61.0 (owner request 2026-09-28): endpoint `gemini-cli:google-account`, models `flash` (default) or `pro` only. It runs from a toolkit-owned home (`%APPDATA%\SkyrimModOps\providers\gemini`) with locked settings (no tools, untrusted workspace, no hooks or skills, `billing.overageStrategy` never, Google sign-in enforced) that the owner connects once by hand; no agent signs in, copies credentials or sends live probe requests, and a saved sign-in counts as unverified until a real translation. A Codex (ChatGPT subscription) translator is not implemented: its isolation (host skills, workspace-managed cloud config, a complete tool exclusion) is not yet qualified, and the bounded follow-up is in `private-evidence/reviews/multi-subscription-20260928/PROVIDER-DECISION.md`. Never present Codex as implemented.

## Conventions

- Python: standard library only for `tools/` and tests; fail closed on malformed input.
- PowerShell: stay 5.1-compatible, keep the UTF-8 BOM on shipped `.ps1` launchers, never use `Invoke-Expression`.
- Text files use LF (`.gitattributes`). Pin every GitHub Action to a full 40-character commit SHA.
- Add new receipts or evidence rather than editing historical ones. Never weaken an existing regression to make a change pass.

## Authority

```text
CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=OWNER_FULL_SKYRIM_AUTHORIZED
OWNER_AUTHORIZATION_SCOPE=SKYRIM_MODOPS_ONLY
SKYRIM_ACCESS=true
MO2_ACCESS=true
SKSE_ACCESS=true
PROFILE_MUTATION=true
MOD_MUTATION=true
GENERATOR_EXECUTION=true
PATCH_WRITE=true
GAME_LAUNCH=true
RUNTIME_QA=true
CURRENT_RUNTIME_BEHAVIOR=CONTINUE_SKYRIM_MODOPS_FULL_AUTOPILOT
AUTO_CONTINUE=true
OWNER_CONFIRMATION_REQUIRED=false
DLL_LOCK=false
FINAL_ACCEPT=true
```

Within Skyrim-ModOps the owner authorizes: launching SkyrimSE.exe; MO2 read/write; SKSE and SKSE plugin inspection; profile read/write; mod install, update, replace, remove, enable and disable; native DLL and SKSE plugin changes; plugin and load-order changes; modlist configuration edits; xEdit, patchers and generators (animation, behavior, LOD, shader, cache, textures); Traditional Chinese localization, fonts, UI and MCM; runtime logging and crash analysis; performance, stability and visual QA; snapshot, rollback and restore; deleting unneeded or corrupt files.

- Standing owner grant (2026-09-25): don't ask before deletions, mod or DLL changes, generator runs or profile edits. Act, verify, then report.
- Snapshot what you change when it is cheap (profile lists, INIs, replaced files) so a bad change can be undone; corrupt generated files may be deleted or regenerated without a backup.
- Formal saves (baseline `private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json`) are never modified or deleted; re-hash them before and after each runtime session. QA saves are disposable.
- `FINAL_ACCEPT`, merging to `main` and public release belong to the owner. The owner gave FINAL_ACCEPT and the merge to `main` on 2026-09-28 for the runtime acceptance of `cb1372d8` (T1-T6 PASS); later changes need their own acceptance. The owner also approved a public release, which still has to pass the gates under "Release and privacy".

## Roles

```text
CONTROLLER=EXISTING_CONTROLLER_SESSION
LEGACY_DECIDER_RESTORE_ALLOWED=false
```

The controller is the single existing current session (an existing Pi/Astra session where one already controls); never start a second controller. It does high-value work only: decomposition and architecture, risk and root-cause decisions, exact-byte independent review, and integration and acceptance judgment short of `FINAL_ACCEPT`. It defines scope and supervises delegated execution: the deterministic proof it relies on is actual tool output, and it does not itself run the routine commands. It does not do routine bulk implementation or repetitive extraction. Optional helpers are listed below. Use them when they save effort; their absence never blocks work.

Owner work allocation (2026-10-04) divides work by value, not by clock time or quota. Concrete model IDs and dispatch forms live in `.pi/MODEL_ROUTING.md`, not here. It supersedes the earlier timed (21:10) routing and the recovered-bridge "Sonnet implements everything" allocation; historical receipts and preimages stay unchanged.

- **Qwen** is the primary executor: bounded concrete implementation from an agreed plan, routine edits, batch and repetitive reading, extraction and evidence organization, and it actually runs the routine commands and deterministic checks when the current phase permits. Qwen's own assertions are not proof; deterministic proof is actual tool output. No costly model re-verifies routine work merely because Qwen did it.
- **Opus5.5** works with the controller at the high-value end: exact-byte independent code review, high-risk plan review, architecture and root-cause judgment. Not routine bulk labour. An independent reviewer never reviews its own implementation as independent.
- **Sonnet5.5** or **Sol6.1** take bounded genuinely difficult engineering, debugging, cross-module design or repairs beyond a concrete Qwen task; they are not the default for routine execution. When Qwen hits a real difficulty, narrow the plan once, escalate only the hard part and return the mechanical remainder to Qwen. Don't run both models on the same issue by default.
- **GPT-6 Astra** (reasoning xhigh; owner decision 2026-09-27), the reviewer, run through Pi (`openai-codex/gpt-6-astra`, read-only tools) or the Codex CLI (`tools/codex_mcp.py`) when that is installed. Its tasks: (1) the review of every code diff before it is committed; (2) the independent review of high-risk changes: SKSE/DLL, save, profile-sync, restore and rollback code, and any change to a safety boundary; (3) root-cause analysis of a runtime crash or regression when crash-triage and the logs leave it open; (4) the review of a written plan before a high-risk operation on live data (deleting or moving profiles, saves or mod folders, changing the formal-save baseline, DLL swaps), before anything runs; the operation waits until every actionable finding is fixed in the plan or rebutted with evidence, and a clean plan review never overrides formal-save protection or Runtime safety. It works in a standing read-only Herdr pane `astra` next to the Gemini pane; the controller hands it one task at a time. Give it the exact diff, plan or evidence files and ask for findings with reproductions; it reads the repository read-only and never edits. When Codex has no quota, ChatGPT in the browser reviews (`tools/chatgpt_review.py`: answer tier Pro, 极高 only when Pro is out of quota, on its own Chrome profile; owner decision 2026-09-26, taken knowing that OpenAI's Terms of Use restrict programmatic use of the chat; only real review prompts, never a probe, test or follow-up), and when that fails too, Gemini 3.8 Flash.
- **Gemini 3.8 Flash** (`antigravity/gemini-3.8-flash`, existing Google AI Pro subscription) is a previously authorized fallback, not a primary executor: run as a read-only Pi worker in a Herdr pane for bulk read-only inspection, log triage, source and config lookups and evidence compression when an actual need and its reason are recorded. Give it bounded tasks sized to its quota, bundle related reads, and check any fact you build on.
- **Codex/Pi workers** started through Herdr take a bounded hard task under the allocation above, or a long read-only job such as a crash investigation across many logs as a read-only Pi worker (`openai-codex/gpt-6-astra`) instead of a single review call. Implementation is not assigned to a general-purpose worker by default; the allocation above decides.
- **JEV** (`pi-typesafe@0.7.1 -> typesafe_evaluate -> jev-latest`): optional governance adviser (owner decision 2026-10-04). `JEV_VERDICT=PROCEED|HOLD|REPAIR` is advisory only: HOLD/REPAIR has no independent veto, and neither a call nor PROCEED is required for planning, dispatch, implementation or commit. Unavailability or client/authorization failure alone does not block project work; do not bypass provider limits or credentials. The controller evaluates concrete findings against the existing safety and acceptance requirements, records their disposition with evidence, and stops for any independently established blocker, not for the label alone. Don't repeat unchanged questions; when calling, record request count, token usage and estimated cost. Preserve all historical reviews, verdicts and accounting unchanged; they are evidence, not continuing JEV authority. This amendment does not waive formal-save protection, rights/license/consent, privacy, cost controls, independent code/high-risk-plan review, tests, CI, runtime safety or owner-only acceptance/release.
- **System-One sidecar** `Mapika/decider-2b-vision` in `D:\AI\system-one\decider-2b-vision` (fallback: Von 1.2, CPU-first; one sidecar at a time): bounded visual micro-decisions only. It never authorizes save or DLL mutation, Git push or merge, scope expansion, credential or payment actions, release, `FINAL_ACCEPT`, or waiving independent review or any safety/acceptance requirement.

Any model, local or cloud, may be used; the owner lifted the earlier Qwen/Terra ban on 2026-09-26. Cloud models are the owner's explicit choice and may cost money. Don't restore the deleted legacy Decider stack: decider-v8, old Decider services or configs, the TabbyAPI Decider integration, or `system_one_decide` routing.

Keep one controller session and at most one active engineering or review worker. Close workers after capturing their evidence, and don't run several models over the same evidence. Model selection never changes safety, tool or phase permissions: reviewers default to exact read-only tools, execution tools only as a bounded task requires, and no broad filesystem searching. Pi-specific routing, exact registered model IDs and dispatch forms live in `.pi/MODEL_ROUTING.md`.

## Cost

```text
FREE_ONLY=true
DEFAULT_INCREMENTAL_PAID_SPEND_USD=0
```

No purchases, new payment methods, plan upgrades, paid overages, extra quota, paid Gemini API keys or new external CI billing. The following are already authorized and are not blocked by FREE_ONLY:

- The existing Google AI Pro / Antigravity subscription quota for Gemini development use.
- Skyrim-ModOps JEV calls through pi-typesafe. There is no project budget cap, but record usage for audit.
- The owner's self-hosted runner `Skyrim-ModOps-Dev-Windows` (id 21, labels `self-hosted, Windows, X64, skyrim-modops-dev`). GitHub-hosted runners are not authorized.

Provider, rate-limit and billing limits still apply. Stop and report if a new monetary or account action becomes necessary. The shipped product must work with local or self-hosted inference; using external cloud inference in production needs a separate owner decision.

## Runtime safety

- High-risk or irreversible changes: snapshot, then rollback path, bounded execution, post-write verification, and runtime verification where it applies.
- Keep `pipeline_not_autorun`, authorization freshness, exclusive ownership of the MO2 instance while writing, replay safety and post-write verification. `live_write_prohibited` applies only where an active safety boundary names that scope.
- Static or synthetic results never establish runtime PASS. Ambiguous visual-quality results fail closed.
- Never automate credential entry or CAPTCHA and challenge pages such as the Nexus login; ask the owner.

## Choosing mods

Follow `docs/development/adaptive-best-available-policy.md`. PBR, BFCO and any named animation, material or UI system are replaceable candidates. Rank options by quality, stability, compatibility, performance, maintenance, patch complexity, Traditional Chinese support, then visual and gameplay coherence. Before a replacement, assess dependencies, conflicts, save risk, compatibility, rollback and snapshot needs. Approved replacements may then be installed, activated, removed, patched and runtime-validated. Candidates may come from any community (`docs/MOD-SOURCE-POLICY.md`).

## Git, CI and delivery

- Work on a topic branch under `develop/`, `routing/` or `validation/`, which trigger CI. Never commit to `main`, force-push, or rewrite pushed or accepted commits.
- Commit with an explicit agent identity, for example `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit`.
- Before committing a code change: the checks under "Build and test" pass, the Astra review of the exact diff (ChatGPT Pro in the browser, then Gemini 3.8 Flash, when Codex has no quota) has no unresolved actionable finding (procedure: `.claude/skills/project-maintenance/SKILL.md`).
- Push each verified change so GitHub stays current, either with `git -c credential.helper= -c "credential.helper=!gh auth git-credential" push origin <branch>` or through the GitHub MCP server in `.mcp.json`, which reads its token from `GITHUB_PAT` (Pi takes it from `gh auth token`; see `.pi/MODEL_ROUTING.md`).
- `ci.yml` runs only on runner21 and cover every development branch, so a task needs no workflow of its own. Skipped, zero-step, unassigned, stale or unfinished jobs are not PASS. Confirm that the remote SHA equals the tested SHA.
- Keep branches and pull requests Draft and unmerged unless the owner authorizes a merge.

When a delivery needs an accepted checkpoint: start from the exact accepted predecessor, make one bounded implementation commit, qualify it with CI PASS, then add one receipt-only child commit that binds the implementation bytes (never itself), get CI PASS on the receipt head and verify the remote SHA. Don't create empty commits. On failure keep the history and make the narrowest sibling repair. Report working-copy changes separately from accepted checkpoints.

## Maintenance discipline

Prioritize working guidance, project skills, user documentation and workspace entry points. Don't grow unrelated helper or test frameworks unless a concrete failure blocks the next deliverable. Use the smallest relevant checks, preserve failures, and don't turn a narrow failure into a new programme. Keep linked worktrees and unique evidence until a move or removal is proven safe. Details: `.claude/skills/project-maintenance/SKILL.md`.

Owner session-lifecycle rule (2026-10-05): when compaction leaves the controller context bloated and actual current context usage exceeds 80%, automatically seal `.pi/HANDOFF.md`, renew the session, verify the replacement identity, and resume work without routine owner confirmation or waiting for a fixed compaction count. Use live current-controller context usage, not cumulative usage, catalogue changes, a worker's footer or inherited counts. Procedure: `.pi/SESSION_POLICY.md`.

Owner's latest renewal method: because same-pane `/new` failed, open a fresh Pi session in a new project pane, then close the old pane. This is a sequential controller replacement, not parallel controllers: finish atomic work, capture/close helpers, seal state and cease old-controller project work; start the replacement in handoff-only standby; it verifies its fresh identity and the sealed predecessor, closes/verifies removal of the old pane, and only then assumes sole control and automatically continues. Never resume/fork the bloated transcript into the replacement or leave two controllers doing project work.

Close completed or confirmed-unneeded Skyrim-ModOps panes after preserving evidence. Retain necessary active work and unrelated projects; close the predecessor controller pane only as part of the verified ownership transfer. Preserve old session logs, handoffs and failures. Model/quota changes alone are not renewal triggers; all phase, safety, review, cost and owner-acceptance boundaries travel with the handoff.

## When to stop

Continue automatically after routine PASS results: deterministic checks, CI, SHA matches and receipt binding. Stop and report only for a hard blocker:

- an engineering defect you cannot fix within scope
- a reviewed-byte or remote-SHA mismatch, or unexpected changes in the worktree
- CI failure, or CI that would need new billing or an unqualified runner
- a runtime crash or regression, or a rollback or protection failure
- a supply-chain, license, signing or privacy blocker
- a payment or account action that becomes necessary, or quota failure with no fallback
- ambiguity that changes acceptance

Don't reopen qualified work without changed bytes, changed dependencies, new evidence or a concrete defect.

## Release and privacy

Historical evidence is not release permission. Unresolved supply-chain, license, privacy, signing, provenance or release-integrity gates fail closed. A public snapshot needs a clean export without Git history that excludes private absolute paths; profile, OS-account, owner, repository, install, workflow, job, artifact and internal-head identities; credentials, secrets and `.env` values. Run `python scripts/check_public_privacy.py --root <export dir>` on the export; any finding blocks publication. Use a separate non-identifying public owner when anonymity is required.
