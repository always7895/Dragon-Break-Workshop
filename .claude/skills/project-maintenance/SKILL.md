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
| Procedures for agents | `.claude/skills/<name>/SKILL.md` (Pi loads the same directory) |
| Current state, blockers, next action | `.pi/HANDOFF.md` (local) |
| Pi, Herdr and JEV routing details | `.pi/MODEL_ROUTING.md` (local) |
| Mod source and selection policy | `docs/` |
| Workspace navigation | `../README.md` and `../WORKSPACE.json` at the workspace root |

Don't copy live numbers (test counts, HEAD SHAs, spend totals, predecessor hashes) into several files. Tool-specific entry files such as `.codex/AGENTS.md` only point to `AGENTS.md`.

## Workflow

1. Name the deliverable and the exact files. Prefer updating current docs, skills and entry points over creating another framework.
2. Inspect before changing: tracked or untracked, ignored, third-party, or immutable evidence. Preserve other people's uncommitted work; commit it on a branch first if it would otherwise be at risk.
3. Back up local-only files you will replace into `.pi/handoffs/<task>/preimages/`. Tracked files need no copy; Git history is the backup.
4. Edit on a topic branch (`develop/<task>-<yyyymmdd>`). A local edit is not an accepted checkpoint.
5. Run the smallest checks that can fail for the change:
   - Markdown: relative links resolve and each policy fact exists in one place.
   - Python or PowerShell changes: the commands under "Build and test" in `AGENTS.md`.
   - Workflow changes: actions pinned to full commit SHAs, `runs-on` limited to runner21, then a CI run.
   - Skills: frontmatter `name` matches the directory, uses lowercase and hyphens, at most 64 characters; the description is at most 1024 characters and says what the skill does and when to use it.
6. Independent review gate for code changes and safety-boundary policy changes (ordinary docs-only edits skip it):
   - Write the exact diff to a file with `git diff --output=private-evidence/reviews/<task>/diff.patch` (PowerShell's `>` re-encodes it), and record its SHA256.
   - Astra reviews it (GPT-6 Astra at xhigh). Write the review prompt to `private-evidence/reviews/<task>/prompt.md` (the diff path and SHA256, what changed, the reporting rules, and the final `REVIEW_VERDICT` paragraph), then run `pi.cmd -p --no-session --model openai-codex/gpt-6-astra --thinking xhigh --tools read,grep,find,ls @<prompt.md> "Review as the attached file instructs."` from the checkout and keep its stdout next to the prompt. Astra reads the repository read-only. With the Codex CLI installed, `python -B tools/codex_mcp.py review <diff>` (MCP: `codex_review_start` / `codex_review_result`) runs the same model. The review ends with `REVIEW_VERDICT`; a missing verdict counts as not clean. High-risk changes (SKSE/DLL, saves, profile-sync, restore, safety boundaries) always get this review, however small.
   - When Codex has no quota, ChatGPT reviews in the browser: `python -B tools/chatgpt_review.py review <diff>` (answer tier Pro, 极高 only when the page offers no Pro; one real prompt per review, nothing else is sent). Evidence under `private-evidence/reviews/chatgpt/<job>/`. It runs its own Chrome on the copied profile `~/.chatgpt-web-mcp-skyrim` (other projects use chatgpt-web-mcp's default profile and must never share its page), keeps that browser at one ChatGPT tab, and reads the answer over DevTools. A prompt left in the composer as a draft makes the next review refuse to change pages: clear it in that browser, never by sending it. Don't run it during a runtime QA session: the browser window can take the foreground.
   - If both routes fail, Gemini 3.8 Flash reviews in the Herdr pane (`herdr agent prompt gemini "..." --wait`), started with `pi --model antigravity/gemini-3.8-flash --thinking low --tools read,grep,find,ls`; without Herdr, `pi -p --no-session` with the same model. Ask for actionable findings only, each with file, line and a reproduction.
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
