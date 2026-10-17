# Skyrim-ModOps agent guide

Skyrim-ModOps is the owner's private Python and PowerShell toolkit for planning, validating and running Skyrim Special Edition modlist operations through Mod Organizer 2 (MO2). The project also covers work on the owner's modlist itself: installation, patching, generators, Traditional Chinese localization and runtime QA.

This file is the single project contract for every coding agent (Claude Code through `CLAUDE.md`, which imports it, and Pi). Tool-specific files may add detail but never contradict it. Historical Event90/Event180/Event181 governance, receipts, failures and routing decisions are immutable evidence only. They restrict current work only where an active safety boundary or acceptance gate says so.

- **Language.** Talk to the owner in Traditional Chinese (owner 2026-10-08: 「用中文回應，寫進AGENT.md」). Code, commits, plans and evidence stay in English.
- **Speed (owner priority 2026-10-10: 「以最快完成此專案為第一要務」).** Finish the project as fast as the boundaries in this file allow:
  - continue automatically after every routine PASS;
  - batch related work, and overlap implementation with review where Roles allows it;
  - when one path is blocked, keep every independent path moving;
  - act on your own recommendation instead of asking, unless a decision belongs to the owner.

  Speed never relaxes a safety, review, cost or owner-only boundary.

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
| `tools/codex_mcp.py` | Retired with Codex/GPT-6 Astra (owner 2026-10-09); kept for history. It was the Codex CLI read-only review of a diff file. It is still registered as `codex` in `.mcp.json`, but its tools must not be used as the independent review |
| `tools/autopilot.py`, `tools/autonomy*.py`, `tools/trial_qa_native.py` and the other pipeline modules | The automatic pipeline (`modops.py autopilot`, the launcher's "Full automatic"): run engine and stage tables, policy and consent layers, supply chain, and the observed-launch session owner. Everything is disabled until the owner enables it (see "Autonomy amendment") |
| `tools/Launcher/` | Windows launcher (C#, the compiler that ships with Windows): `Build-Launcher.ps1` embeds the toolkit into `bin/SkyrimModOps.exe`, `Test-Launcher.ps1` tests its non-UI logic |
| `config/modops-rules.json` | Owner decisions as data (mod names, globs and choices only, tracked in Git), read by `modops.py`: FOMOD answers, keep-disabled mods, preserved keys, generators, performance baseline, `update_cycle` stage order |
| `scripts/runtime/` | MO2/Skyrim QA: `SkyrimQa.ps1` (library), `Invoke-QaLaunch.ps1` (observed launch), `qa_pilot.py` + `scenarios/` (System-One scenario driver), `qa_vision.py` (visual verdicts), `Probe-Mo2Vfs.ps1` |
| `scripts/development/` | `Bounded-Native.ps1` runs native commands with limits, plus its test |
| `scripts/check_public_privacy.py` | Privacy gate for public exports, plus its regression test |
| `tests/` | `test_modops*.py` and the synthetic MO2 builder `mo2fixture.py` |
| `docs/` | Mod source and best-available selection policies |
| `localization/candidates/` | Staged Traditional Chinese localization candidates |
| `.claude/skills/` | Project skills, also loaded by Pi: `project-maintenance`, `exact-review` (the independent review procedure and its scripts), `skyrim-runtime-qa`, `skyrim-mod-update` |

The Go supervisor, contracts, schemas, fixtures and receipts were retired on 2026-09-25; they remain in Git history and under the archive tag.

## Build and test

```powershell
python -B -m unittest discover -s tests -p "test_modops*.py"
python -B scripts/test_check_public_privacy.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/development/Test-Bounded-Native.ps1
```

- CI (`.github/workflows/ci.yml`, runner21 only) also parses every tracked `.ps1` with the PowerShell 5.1 parser, requires its UTF-8 BOM, rejects `Invoke-Expression`, and byte-compiles every `.py`.
- The System-One scripts (`qa_pilot.py`, `qa_vision.py`) use only the standard library and talk to the xor 1.2 sidecar's loopback llama-server through `tools/system_one_client.py`.
- Run native tools (xEdit, generators, game helpers) through `Bounded-Native.ps1` or MO2's `run` command. Keep the original argv and results before asserting, and check exit code, process cleanup and postflight errors.
- Use deterministic tools, never model judgment, for SHA256, byte equality, file counts, Git ancestry, exit status, CI status and remote SHA equality.

## Local model

- `python tools/modops.py auto` runs the whole update: hardware, settings check, Nexus update list, then `update-cycle`; rerun it after exit 3 or 4 to resume. The launcher (`tools/Launcher`, built by `Build-Launcher.ps1` into `SkyrimModOps.exe`, Traditional Chinese or English) runs `auto` and resumes it after exit 3 or 4, checks a Nexus mod before it is installed (`mod-check`: facts and a verdict from code) and installs it into the QA profile or a separate trial profile, chooses the text model or the System-One folder (`%APPDATA%\SkyrimModOps\model.json`; tests set `MODOPS_NO_MODEL_CONFIG=1`), edits the machine settings and runs the other commands. Outside a checkout it carries its own copy of the toolkit and keeps its settings in `%APPDATA%\SkyrimModOps`.
- A local agent or the owner can also drive a cycle step by step with `python tools/modops.py next --cycle <evidence>/cycle.json`, executing the one command it prints and stopping on exit 3 (NEEDS_HUMAN), 4 (DEFER) or 5 (ROLLBACK_FAILED). Every verdict comes from code; no planning judgment is needed.
- The local text model only translates. Set `MODOPS_LLM_BASE_URL` and `MODOPS_LLM_MODEL` to any OpenAI-compatible server on loopback (a LAN or remote endpoint needs `--allow-remote`). Any model may be used; translation waits while SkyrimSE runs, and every returned string must pass the deterministic validator before it is imported. The xor 1.2 sidecar's llama-server serves `/v1/chat/completions` on loopback, so `MODOPS_LLM_BASE_URL=http://127.0.0.1:30001/v1`, `MODOPS_LLM_MODEL=xor` and `MODOPS_LLM_NO_THINKING=1` (no reasoning block) make it the free local translator.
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
- Also owner-only (SAFETY-15): marking the dedicated MO2 instance, writing a consent, enabling a code path in `config/autonomy-policy.json` and starting launch recovery (Restore). Agents prepare, document and test these only in synthetic temporary folders.

## Roles

```text
CONTROLLER=EXISTING_CONTROLLER_SESSION
LEGACY_DECIDER_RESTORE_ALLOWED=false
```

The controller is the single existing current session. Today that is the Claude Code Opus 5.5 session named in `.pi/HANDOFF.md`. Never start a second controller.
- **Its work:** high-value work only. That means decomposition and architecture, risk and root-cause decisions, plans, dispositions of review findings, exact-byte independent review of bytes it did not write, and integration and acceptance judgment short of `FINAL_ACCEPT`.
- **Delegation:** it defines scope and supervises delegated execution, and the deterministic proof it relies on is actual tool output.
- **Running commands itself:** it may run deterministic checks and already-approved fixed commands when delegating them would only add latency. It does not do routine bulk implementation or repetitive extraction.
- **Helpers:** the optional helpers are listed below. Use them when they save effort; their absence never blocks work.

Owner work allocation (2026-10-08, amending 2026-10-04: 「分工sonnet5.5難題處理，haiku5.5執行」, then 「加入jev、herdr分工」) divides work by value, not by clock time or quota. Concrete model IDs and dispatch forms live in `.pi/MODEL_ROUTING.md` (Pi) and `CLAUDE.md` (Claude Code), not here. It supersedes the earlier timed (21:10) routing, the recovered-bridge "Sonnet implements everything" allocation and the 2026-10-04 "Qwen executes" default; historical receipts and preimages stay unchanged.

- **Haiku5.5** is the primary executor: bounded concrete implementation from an agreed plan, routine edits, batch and repetitive reading, extraction and evidence organization, and it actually runs the routine commands and deterministic checks when the current phase permits. Give it exact commands or controller-written fixed scripts, an exact file allowlist and a result file. Haiku's own assertions are not proof; deterministic proof is actual tool output. No costly model re-verifies routine work merely because Haiku did it. **Qwen** (the local server, when it runs) remains an optional executor for the same work.
- **Opus5.5** works with the controller at the high-value end: exact-byte independent code review, high-risk plan review, architecture and root-cause judgment. Not routine bulk labour. An independent reviewer never reviews its own implementation as independent.
- **Fable 5.1 is excluded** (owner 2026-10-12: 「剔除fable 5.1」). No worker, review lens, Workflow agent, fallback or Claude Code advisor (`advisorModel`) uses it.
- **Sonnet5.5** (or Opus 5.5 when Sonnet is unavailable) takes bounded genuinely difficult engineering, debugging, cross-module design or repairs beyond a concrete Haiku task, including the P1/P2 repairs from an independent review that need design judgment; it is not the default for routine execution. When Haiku hits a real difficulty, narrow the plan once, escalate only the hard part and return the mechanical remainder to Haiku. Don't run both models on the same issue by default.
- **Independent review.** GPT-6 Astra and Codex are retired (owner 2026-10-09: 「codex已過期並淘汰」).
  - **Route.** Read-only Opus 5.5 lenses, run as one Workflow, plus one Gemini 3.8 Flash lens through agy (owner 2026-10-13: 「加入agy的gemini到工作流，最大程度減少消耗token，善用jev」). Every claim is quoted verbatim and the quotes are verified mechanically (`.claude/skills/exact-review/`); a lens with any quote that is not found is discarded, whichever model wrote it.
  - **Review sets:**
    - normal change: 1-2 Opus lenses and 1 Gemini lens;
    - high-risk change: 2 Opus lenses and 1 Gemini lens; Gemini is never the only review of a high-risk change;
    - focused re-review: 1 Opus lens and 1 Gemini lens.
  - **Its tasks:**
    1. the review of every code diff before it is committed;
    2. the independent review of high-risk changes: SKSE/DLL, save, profile-sync, restore and rollback code, and any change to a safety boundary;
    3. root-cause analysis of a runtime crash or regression when crash-triage and the logs leave it open;
    4. the review of a written plan, and of its tool, before a high-risk operation on live data, before anything runs. Live-data operations include deleting or moving profiles, saves or mod folders, changing the formal-save baseline, DLL swaps, and provisioning or launching an MO2 instance.

       The operation waits until every actionable finding is fixed in the plan or rebutted with evidence. A clean plan review never overrides formal-save protection or Runtime safety.
  - **Fallbacks, in order:**
    - Gemini 3.8 Flash alone. Every identifier it cites is grep-verified before the review counts, and it is never the only review of a high-risk change.
    - ChatGPT in the browser (`tools/chatgpt_review.py`: answer tier Pro, 极高 only when Pro is out of quota, on its own Chrome profile). This is owner decision 2026-09-26, taken knowing that OpenAI's Terms of Use restrict programmatic use of the chat. Send only real review prompts, never a probe, test or follow-up.
- **Gemini 3.8 Flash** (existing Google AI Pro subscription; owner 2026-10-13) is the default for read-only bulk work and adds one lens to every review round. It never runs commands or edits files.
  - It runs through agy (`gemini-3.8-flash-high`) or as a read-only Pi worker (`antigravity/gemini-3.8-flash`) in a Herdr pane.
  - Use it for bulk read-only inspection, fact sheets, requirement extraction from long plans, gap lists of task files, log triage, source and config lookups and evidence compression, in place of a Claude reading phase that needs no design judgment.
  - Its answers use the review lens format with verbatim quotes, which are verified mechanically.
  - Give it bounded tasks sized to its quota, bundle related reads, and check any fact you build on. Dispatch details are in `.pi/MODEL_ROUTING.md`.
- **Pi workers** started through Herdr take a bounded hard task under the allocation above, or a long read-only job such as a crash investigation across many logs, instead of a single review call. Implementation is not assigned to a general-purpose worker by default; the allocation above decides.
- **JEV** (`pi-typesafe@0.7.1 -> jev-latest`; from a Claude Code controller through the local relay `.pi/jev-relay/jev_call.mjs`, which calls the pinned SDK directly with no host model, or through a Herdr Pi relay pane): optional governance adviser in the working split (owner decisions 2026-10-04 and 2026-10-08). The controller may consult it for meaningful routing or risk-priority decisions, batching related typed questions and a minimal fact state into one request and reusing the result while relevant facts remain unchanged. Do not call it for routine PASS results. `JEV_VERDICT=PROCEED|HOLD|REPAIR` is advisory only: HOLD/REPAIR has no independent veto, and neither a call nor PROCEED is required for planning, dispatch, implementation or commit. Unavailability or client/authorization failure alone does not block project work; do not bypass provider limits or credentials. The controller evaluates concrete findings against the existing safety and acceptance requirements, records their disposition with evidence, and stops for any independently established blocker, not for the label alone. Don't repeat unchanged questions; when calling, record request count, token usage and estimated cost. Preserve all historical reviews, verdicts and accounting unchanged; they are evidence, not continuing JEV authority. This amendment does not waive formal-save protection, rights/license/consent, privacy, cost controls, independent code/high-risk-plan review, tests, CI, runtime safety or owner-only acceptance/release.
- **Herdr** hosts the workers in visible project panes next to the controller: read-only reviewers (Claude Code with `--tools Read,Grep,Glob --permission-mode plan`, or Pi with read-only tools), the JEV relay (Pi), and Pi executors. A Claude Code executor pane runs commands only under a permission rule the owner has set; no agent changes permission settings or restarts a worker in a wider permission mode to get around a denial. When the owner explicitly instructs it and names the exact rule, the controller may write that rule verbatim into `.claude/settings.local.json` and record the instruction. It never widens or adds a rule on its own. Command-running Haiku work may use an in-process subagent only within already owner-authorized controller permissions and the task's explicit scope. This route must not bypass an applicable permission denial. If proceeding requires broader permissions, preserve the denial and stop the affected command pending owner authorization. Capture each pane's session into the task's evidence before closing the pane.
- **System-One sidecar** xor 1.2 (Qwen3.6-35B-A3B with its vision projector, served by llama.cpp on loopback from `D:\AI\system-one\xor-35b`; owner change 2026-10-17, replacing `Mapika/decider-2b-vision`; fallback: Von 1.2; CPU-first, so the game keeps the GPU; one sidecar at a time). Owner 2026-10-17: 「把xor加入工作中所有必要節點，用system one幫助整個專案」. Its uses: bounded visual micro-decisions in runtime QA (`qa_vision.py`, `qa_pilot.py`, the observed launch), an optional free local translator (every string still passes the deterministic validator), and read-only screenshot or log triage for any agent (`python tools/system_one_client.py ask`), which is advice whose claims are checked like Gemini's. Only `tools/system_one_client.py` talks to it, never through a fallback. It never authorizes save or DLL mutation, Git push or merge, scope expansion, credential or payment actions, release, `FINAL_ACCEPT`, or waiving independent review or any safety/acceptance requirement.

Any model, local or cloud, may be used; the owner lifted the earlier Qwen/Terra ban on 2026-09-26. Cloud models are the owner's explicit choice and may cost money. Don't restore the deleted legacy Decider stack: decider-v8, old Decider services or configs, the TabbyAPI Decider integration, or `system_one_decide` routing.

Keep one controller session, at most one active engineering worker, and at most one active read-only review worker (owner priority 2026-10-10). One multi-lens Workflow counts as one review worker. A reviewer reads only frozen bytes that no active worker edits. Work that depends on bytes under review waits for their commit, or runs in its own git worktree. Close workers after capturing their evidence, and don't run several models over the same evidence. Model selection never changes safety, tool or phase permissions: reviewers default to exact read-only tools, execution tools only as a bounded task requires, and no broad filesystem searching. Pi-specific routing, exact registered model IDs and dispatch forms live in `.pi/MODEL_ROUTING.md`.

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
- Before committing a code change, two things must hold. The checks under "Build and test" pass on the exact tree. The independent review of the exact diff (Roles) has no unresolved actionable finding (procedure: `.claude/skills/exact-review/SKILL.md`). Commit only explicit paths, and verify that the committed diff hashes to the reviewed and checked patch.
- Push only after the previous push's CI run has completed: `ci.yml` cancels an in-progress run on a new push.
- Push each verified change so GitHub stays current, either with `git -c credential.helper= -c "credential.helper=!gh auth git-credential" push origin <branch>` or through the GitHub MCP server in `.mcp.json`, which reads its token from `GITHUB_PAT` (Pi takes it from `gh auth token`; see `.pi/MODEL_ROUTING.md`).
- `ci.yml` runs only on runner21 and cover every development branch, so a task needs no workflow of its own. Skipped, zero-step, unassigned, stale or unfinished jobs are not PASS. Confirm that the remote SHA equals the tested SHA.
- Keep branches and pull requests Draft and unmerged unless the owner authorizes a merge.

When a delivery needs an accepted checkpoint: start from the exact accepted predecessor, make one bounded implementation commit, qualify it with CI PASS, then add one receipt-only child commit that binds the implementation bytes (never itself), get CI PASS on the receipt head and verify the remote SHA. Don't create empty commits. On failure keep the history and make the narrowest sibling repair. Report working-copy changes separately from accepted checkpoints.

## Maintenance discipline

Prioritize working guidance, project skills, user documentation and workspace entry points. Don't grow unrelated helper or test frameworks unless a concrete failure blocks the next deliverable. Use the smallest relevant checks, preserve failures, and don't turn a narrow failure into a new programme. Keep linked worktrees and unique evidence until a move or removal is proven safe. Details: `.claude/skills/project-maintenance/SKILL.md`.

Owner session-lifecycle rule (2026-10-05): when compaction leaves the controller context bloated and actual current context usage exceeds 80%, automatically seal `.pi/HANDOFF.md`, renew the session, verify the replacement identity, and resume work without routine owner confirmation or waiting for a fixed compaction count. Use live current-controller context usage, not cumulative usage, catalogue changes, a worker's footer or inherited counts. Procedure: `.pi/SESSION_POLICY.md`.

Owner's latest renewal method: because same-pane `/new` failed, open a fresh controller session in a new project pane, then close the old pane. The session is Claude Code, or Pi through claude-bridge (`.pi/MODEL_ROUTING.md`). This is a sequential controller replacement, not parallel controllers: finish atomic work, capture/close helpers, seal state and cease old-controller project work; start the replacement in handoff-only standby; it verifies its fresh identity and the sealed predecessor, closes/verifies removal of the old pane, and only then assumes sole control and automatically continues. Never resume/fork the bloated transcript into the replacement or leave two controllers doing project work.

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

A blocker stops only the path it blocks. Record it with its evidence, report it, and keep every independent path moving. Some blockers block every mutation, launch and commit path until they are resolved; only read-only analysis and docs work on files unrelated to the blocker continue. These are:
- a formal-save hash change;
- a rollback or protection failure;
- a runtime crash or regression;
- a reviewed-byte or remote-SHA mismatch;
- an unexpected worktree change.

Don't reopen qualified work without changed bytes, changed dependencies, new evidence or a concrete defect.

## Release and privacy

Historical evidence is not release permission. Unresolved supply-chain, license, privacy, signing, provenance or release-integrity gates fail closed. A public snapshot needs a clean export without Git history that excludes private absolute paths; profile, OS-account, owner, repository, install, workflow, job, artifact and internal-head identities; credentials, secrets and `.env` values. Run `python scripts/check_public_privacy.py --root <export dir>` on the export; any finding blocks publication. Use a separate non-identifying public owner when anonymity is required.

## Autonomy amendment

Owner decision (2026-10-08). This section amends "Authority", "Roles" (catalogue, admission and runtime-document review only), "Runtime safety" and "Choosing mods" for the automatic pipeline (`modops.py autopilot` and the launcher's "Full automatic" entry), and nothing else. Every boundary not named here is unchanged, including "When to stop", formal-save protection, "Cost", and "Release and privacy".

- **Scope.** The pipeline works only on disposable trial profiles that it creates.
  - It never changes the formal profile, formal saves or the formal-save baseline.
  - It never promotes, merges or releases, never sets FINAL_ACCEPT, never enters credentials, never solves challenges and never makes payments.
  - Native generation (`run-generation-context`) remains excluded from this automatic pipeline. Enabling it requires a separate owner amendment and satisfaction of all host-admission, invocation-consent and technical safety gates.
  - Other native or DLL operations require an independently reviewed, exact-input-bound operation plan in addition to every existing safety requirement.
  - Disposable profiles are not security sandboxes.
- **Two layers.** A code path runs only when both of these hold:
  - `config/autonomy-policy.json` enables it, committed and bound to this section's SHA256;
  - the user of that installation has granted the matching consent on the launcher consent page.

  No agent or command writes that consent.
- **(a) Automated-policy review.**
  - **What it replaces.** Documents with `review_kind: "automated-policy"` and the policy SHA256 replace only these requirements, and only for trial profiles:
    - the trial catalogue review;
    - the artifact-admission review;
    - the runtime-document review.
  - **What it never replaces:**
    - independent review under Roles items (2) and (4);
    - rights evidence;
    - technical safety checks.
  - **What it never claims:** a human or owner reviewer, an attestation, or measured quality, stability, performance or compatibility.
  - **Selection rules.** For trial profiles only, this amends `docs/MOD-SOURCE-POLICY.md` (「未知值不能被選入」), `docs/development/adaptive-best-available-policy.md` and the new-list planner contract:
    - candidates whose quality, stability, performance and integration quality are `UNASSESSED_AUTOMATED` may be selected;
    - unknown game, SKSE or ABI requirements, unknown dependencies and unknown installation safety still exclude a candidate;
    - unassessed integration ranks below recorded compatibility and is never filled with zero;
    - an unknown resource cost fails the budget;
    - exact ties are resolved only by owner pins, otherwise the tied candidates are excluded;
    - popularity, endorsements and recency are never ranking inputs.
- **(b) Network capture.**
  - Public author pages and API facts (GitHub, Nexus) may be fetched for discovery and rights checks without asking each run.
  - One finite network budget, in requests and bytes, covers every route together with all retries and redirects. It persists across resume and replan.
  - A new run that the launcher starts automatically after a `DEFER` or `STOPPED` run is a retry: it counts against the same persisted budget, and the number of such automatic runs is capped.
  - The stage-time, disk, download, attempt and exclusion caps are enforced.
- **(c) Standing observed launch.** The trial profile may be launched through MO2 for automated runtime checks without asking at each launch. Each launch:
  - is receipt-bound;
  - covers the full baseline;
  - re-hashes the formal saves before and after.

  `CALLER_INPUTS_UNPINNED` evidence is never PASS. Owner-activity deferral applies before every mutation, launch and rollback. Snapshots, rollback and exclusive ownership of the MO2 instance while writing remain mandatory.
- **(d) Localization admission.**
  - Machine translations from a loopback local model may be admitted into the trial, labelled `QUALITY_UNVERIFIED`, when they pass the deterministic validator and the static font check.
  - They are allowed only where the modification permission below exists.
  - The Claude and Gemini subscriptions are never a fallback.
- **(e) Audit incomplete analysis.**
  - Findings of the listed global incomplete-analysis classes do not block the observed launch of a trial profile. The listed classes are exactly `AUDIT_RECORD_SEMANTICS_NOT_ANALYSED`, `AUDIT_RECORD_ORDER_UNQUALIFIED`, `AUDIT_RECORD_ORIGIN_GAPS`, `AUDIT_RECORDS_NOT_ANALYSED`, `AUDIT_CONTAINERS_NOT_PARSED`, `AUDIT_CONTAINER_ORDER_UNQUALIFIED` and `AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED`.
  - They remain reported and are never PASS. A launch never turns them into a result about the analysis they lack.
  - Any other audit finding still stops the run before launch.
- **(f) Dependency basis.**
  - For trial selection, the author-declared Nexus requirement list, plus plugin masters, is the automated dependency basis. It is labelled declared, not verified (`DEPENDENCIES_AUTHOR_DECLARED`).
  - An empty list is recorded as "author declared no requirements", never as "no dependencies".
  - A missing or unreadable requirement list, a requirement that does not map to exactly one candidate, and every route without a declared list (including GitHub) remain unknown dependencies, which exclude the candidate.
  - A candidate counts as a master's provider only when the plugin lands in the Data root under the bound installer answers.
- **Supply chain.**
  - **GitHub acquisition** requires its published SHA256 digest.
  - **Nexus acquisition** is a separate identity-verification route, in this order:
    1. quarantine the bytes;
    2. require an unambiguous match to the planned mod and file;
    3. record their SHA256;
    4. re-bind the plan before any extraction or installation.

    Nexus MD5 identification is not an independently trusted SHA256 integrity proof.
  - **Inspection.** Every container, and every BSA or BA2 inside it, must be completely inspectable within enforced limits on expansion, member count, paths and size.
    - Unreadable or unlistable content is always excluded.
    - Content outside the policy's data-extension allowlist is excluded. That covers DLL, EXE, Papyrus `pex`/`psc`, SWF and other scripts.
    - A native-code allowlist entry may permit identified code content. It never waives inspection, extraction protections, scanning, rights checks or independent high-risk review.
  - **Scanning.** A Windows Defender on-demand scan is required: `scan` must be `"required"`, and `not_performed_accepted` cannot authorize acquisition or admission. An unknown scan result means exclusion.
- **Rights.**
  - `acquire` and `install_personal` are allowed only for routes the user's own account can download.
  - **Modification or translation, including derived patches and generated output,** requires retained permission evidence that applies to the exact release and the affected files.
    - An owner allowlist entry records that evidence. Owner approval alone does not grant third-party rights.
    - Repository default-branch metadata alone is not enough where it is unresolved whether the licence applies to that release or to bundled files.
    - Unknown permission prohibits the corresponding modification or derived output.
  - **Redistribution** of third-party bytes is never allowed.
- **Failures.**
  - Before `classify` is called, each stage adapter validates a closed set of expected result schemas, codes and required evidence. Unknown combinations are HARD_STOP, whatever the exit code.
  - A `classify` PASS is only a stage-control result. It is never enough evidence for `TRIAL_POLICY_PASSED`.
  - These stop the run with no further mutation:
    - rollback failure;
    - a formal-save hash change;
    - a protection or preflight failure;
    - an ambiguous durable intent;
    - a privacy-gate failure;
    - ledger corruption;
    - a runtime crash or regression;
    - any unknown outcome.
  - Identifying one implicated mod does not authorize automatic exclusion and continuation after a crash.
  - Pre-runtime exclusions are allowed only for reviewed outcomes attributed to a single mod. They are monotonic, cascade to dependents, and are capped.
- **System-One.**
  - Each gating question must pass thresholds declared in advance, measured on disjoint, real held-out frames. Defect questions must also meet the policy's false-negative limit.
  - At runtime, the model-weights hash, resolution and UI scale must match the qualified configuration.
  - Any of these is FAIL:
    - a configuration mismatch;
    - a missing threshold;
    - a failed calibration;
    - an UNSURE answer;
    - an error.
  - Reports disclose sample counts and statistical uncertainty.
  - Code signals come first: process exit, crash logs, timers and frame time.
  - Overall visual quality is never judged.
- **Terminal results.**
  - `TRIAL_POLICY_PASSED` means only that the observed-launch scenarios passed. It is not full QA and not FINAL_ACCEPT.
  - Without System-One, the run ends at `TRIAL_CODE_SIGNALS_ONLY`, which is never PASS.
  - `TRIAL_INSTALLED_AUDITED` means that the trial profile was installed and its static audit returned `0/PASS`, before any runtime check. `TRIAL_INSTALLED_AUDIT_INCOMPLETE` means that the trial profile was installed and its static audit returned `3/NEEDS_HUMAN`, with every human finding belonging to the item (e) classes; it does not mean the audit passed. Both report `runtime: NOT_RUN` and neither terminal is PASS.
  - Every other terminal result is not PASS. These include `NOTHING_ELIGIBLE`, `COVERAGE_LOST`, `CAP_REACHED`, `STOPPED`, `AUDIT_FINDINGS`, `OVER_BUDGET`, `PINS_CONTRADICT`, `PIN_INVALID`, `ROUTE_WOULD_FETCH`, `TOOL_MISSING`, `AUTONOMY_DISABLED`, `FAIL`, `HARD_STOP` and `ROLLBACK_FAILED`.
  - A run interrupted inside a stage (an active intent without an outcome) is final with `HARD_STOP`; it is never replayed or continued. S3-3 implements no resume: existing run directories are inspected read-only, and continuing after DEFER or STOPPED requires a new run directory and trial label. Resume may be added only under a separately reviewed S3-3c plan, limited to clean DEFER or STOPPED boundaries with no active intent and with every input and protection re-checked.
- **Review and binding.**
  - Every slice that implements this section gets the independent exact-diff review.
  - A committed change to this section invalidates its existing policy binding until the owner-approved section hash is re-bound.
  - The binding is to the committed section and is procedural, not authentication. It does not detect changes that exist only in the working copy.
  - **Accepted residual.** Captured API observations and gate records are authenticated only by the toolkit run that wrote them. The run accepts only files its own run state listed, with the SHA256 recorded when it wrote them. A process running as the same user can still forge the run directory, the same procedural limit as for consent.
