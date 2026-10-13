---
name: project-maintenance
description: Maintains Skyrim-ModOps guidance, documentation and workspace layout, and retires or reorganizes files with minimal sufficient validation while preserving evidence, runtime boundaries and Git topology. Use when editing AGENTS.md, project skills, docs or the handoff, cleaning up or retiring files, reorganizing the workspace, or handing work to another session.
---

# Project maintenance

AGENTS.md is the contract; this skill is the procedure. It grants no runtime, release or deletion permission of its own.

## Where guidance lives

Keep each fact in one place and link to it everywhere else.

| Topic | Single source |
|---|---|
| Policy, authority, roles, commands, delivery rules | `AGENTS.md` |
| Claude Code entry (imports `AGENTS.md`, then Claude-only dispatch notes) | `CLAUDE.md` |
| Procedures for agents | `.claude/skills/<name>/SKILL.md` (Pi loads the same directory) |
| Independent review procedure and its scripts | `.claude/skills/exact-review/` |
| Current state, blockers, next action | `.pi/HANDOFF.md` (local) |
| Pi, Herdr and JEV routing details | `.pi/MODEL_ROUTING.md` (local) |
| Mod source and selection policy | `docs/` |
| Workspace navigation | `../README.md` and `../WORKSPACE.json` at the workspace root |

Don't copy live numbers (test counts, HEAD SHAs, spend totals, predecessor hashes) into several files. Tool-specific entry files (`CLAUDE.md`) import `AGENTS.md` and add only tool-specific mapping; they never restate or relax policy.

## Workflow

1. Name the deliverable and the exact files. Prefer updating current docs, skills and entry points over creating another framework.
2. Inspect before changing: tracked or untracked, ignored, third-party, or immutable evidence. Preserve other people's uncommitted work; commit it on a branch first if it would otherwise be at risk.
3. Back up local-only files you will replace into `.pi/handoffs/<task>/preimages/`. Tracked files need no copy; Git history is the backup.
4. Edit on a topic branch (`develop/<task>-<yyyymmdd>`). A local edit is not an accepted checkpoint.
5. Run the smallest checks that can fail for the change:
   - Markdown: relative links resolve and each policy fact exists in one place.
   - Python or PowerShell changes: the commands under "Build and test" in `AGENTS.md`.
   - Workflow changes: actions pinned to full commit SHAs, `runs-on` limited to runner21, then a CI run.
   - Skills: frontmatter `name` matches the directory, uses lowercase and hyphens, at most 64 characters. The description puts the key use case first, says what the skill does and when to use it, and is at most 1024 characters (Claude Code truncates description plus `when_to_use` at 1536). The body stays under 500 lines; move detail into supporting files. Reference scripts through `${CLAUDE_SKILL_DIR}`, or by a checkout-root path such as `.claude/skills/<name>/<script>` when the skill runs from `w/`; a Workflow `scriptPath` needs the literal path.
   - Instruction files: `AGENTS.md` is the shared contract and `CLAUDE.md` imports it with `@AGENTS.md`. Never add text after the "Autonomy amendment" section; its bytes are hash-bound by `config/autonomy-policy.json`. After any edit, run `python -B -m unittest test_modops_autonomy test_modops_audit_gate test_modops_cycle.DocumentationTests` from `tests/`. These tests pin the amendment hash, item (e) and the commands the docs name. The owner can run `/doctor prompt-audit` for an audit of stale or conflicting instructions.
6. Independent review gate for code changes and safety-boundary policy changes (ordinary docs-only edits skip it). Follow the `exact-review` skill.
   - **Route.** Read-only Opus 5.5 lenses on the frozen exact diff, in one Workflow. Every claim is quoted verbatim, and `verify_quotes.py` checks the quotes; a fabricated quote discards the lens. Then dispositions, a repair by the same executor and a focused re-review of the interdiff, until no actionable finding is left.
   - **Scope.** High-risk changes (SKSE/DLL, saves, profile-sync, restore, safety boundaries, live-data plans) always get this review, however small.
   - **Fallbacks:**
     - Gemini 3.8 Flash through agy in a Herdr pane, with every cited identifier grep-verified before it counts. It is never the only review of a high-risk change.
     - ChatGPT in the browser (`python -B tools/chatgpt_review.py review <diff>`, answer tier Pro; one real prompt per review; its own Chrome profile `~/.chatgpt-web-mcp-skyrim`; never during a runtime QA session).
   - **Retired.** Codex/GPT-6 Astra was retired on 2026-10-09 (owner); `tools/codex_mcp.py` stays only for history.
   - Fix or rebut each finding with evidence, then re-review only the changed hunks.
   - Optional JEV consultation, under AGENTS.md's advisory-only role: if useful, supply the plan/diff SHA256, changed paths, actual check results and independent review outcome. No call or PROCEED is required; HOLD/REPAIR and client/authorization failures are not independent commit or dispatch blockers. Assess concrete findings under the unchanged safety/acceptance requirements and record their evidence-backed disposition. Preserve historical results and record any new request, tokens and cost in `private-evidence/project-final/controller/jev-routing-cache/`; never retry an unchanged question to obtain a preferred label.
7. Commit with an agent identity, push, and wait for CI on runner21. Report changed paths, observed results, remaining blockers and the next deliverable.

## Retiring or moving files

Identical bytes, age, clean `git status` or a missing text reference alone never prove a file is safe to remove.

1. Tag the current state first, push the tag and confirm the remote tag SHA.
2. Build the candidate list from code references, not names: a file is still needed if any kept `.ps1`, `.py`, `.cmd`, workflow or JSON consumer mentions its path or unique basename. Manifests, docs and indexes don't count as consumers. Repeat until the kept set stops growing.
3. Remove the candidates, then run the checks under "Build and test" in `AGENTS.md`. Restore whatever a failure points to.
4. Never remove linked worktrees, the shared `.git`, `private-evidence/` or unique evidence with filesystem commands. Prune a worktree only with `git worktree remove` after confirming its branch is pushed and clean.
5. The owner pre-approves deleting unneeded files (AGENTS.md standing grant). Still list what went, what stayed and why, and how to restore it.

## Owner-only actions

Agents prepare, document and test these but never perform them on a real instance or for the owner: FINAL_ACCEPT, merging to `main`, public release, enabling a code path in `config/autonomy-policy.json`, writing a consent, marking the dedicated MO2 instance, and starting launch recovery (Restore). Tests do them only in synthetic temp folders.

## Handoff

Rewrite `.pi/HANDOFF.md` instead of appending to it. Keep it under about 60 lines:

- current branch, pushed SHA and CI result
- what is done, what is running, what is blocked (with evidence paths)
- the single next action and its prerequisites
- open owner decisions

Link to detailed evidence instead of pasting it. Earlier handoffs stay in `.pi/handoffs/` as history.

## Scope drift

- Before another helper or test iteration, name the deliverable it unblocks; if there is none, defer it and keep its evidence.
- Repeated helper failures call for a smaller approach, not relaxed safety or a growing test matrix.
- Local updates, checkpoint qualification, physical consolidation and release are separate states. A PASS in one never implies another.
- The latest explicit owner instruction wins over old handoffs or reviewer suggestions.
