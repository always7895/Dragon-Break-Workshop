---
name: project-maintenance
description: Maintains Skyrim-ModOps guidance, documentation and workspace layout, and retires or reorganizes files with minimal sufficient validation while preserving evidence, runtime boundaries and Git topology. Also holds the procedures for Herdr worker panes, accepted-checkpoint delivery and controller session renewal. Use when editing AGENTS.md, project skills, docs or the handoff, cleaning up or retiring files, reorganizing the workspace, delivering a checkpoint, hosting a worker pane, or handing work to another session.
---

# Project maintenance

AGENTS.md is the contract; this skill is the procedure. It grants no runtime, release or deletion permission of its own.

## Where guidance lives

Keep each fact in one place and link to it everywhere else.

| Topic | Single source |
|---|---|
| Policy, authority, roles, commands, delivery rules | `AGENTS.md` |
| Claude Code mapping (dispatch, commits, permissions) | `CLAUDE.md`, which imports `AGENTS.md` |
| Procedures for agents | `.claude/skills/<name>/SKILL.md` (Pi loads the same directory) |
| Independent review procedure and its scripts | `.claude/skills/exact-review/` |
| Repository layout, user documentation | `README.md`, `docs/` |
| Mod source and selection policy | `docs/` |
| Current state, blockers, next action | `.pi/HANDOFF.md` (local) |
| Pi model IDs and dispatch forms, Herdr and JEV routing details | `.pi/MODEL_ROUTING.md` (local) |
| Workspace navigation | `../README.md` and `../WORKSPACE.json` at the workspace root |

Don't copy live numbers (test counts, HEAD SHAs, spend totals, predecessor hashes) into several files. Tool-specific entry files (`CLAUDE.md`) add only tool-specific mapping; they never restate or relax policy.

## Workflow

1. Name the deliverable and the exact files. Prefer updating current docs, skills and entry points over creating another framework.
2. Inspect before changing: tracked or untracked, ignored, third-party, or immutable evidence. Preserve other people's uncommitted work; commit it on a branch first if it would otherwise be at risk.
3. Back up local-only files you will replace into `.pi/handoffs/<task>/preimages/`. Tracked files need no copy; Git history is the backup.
4. Edit on a topic branch (`develop/<task>-<yyyymmdd>`). A local edit is not an accepted checkpoint.
5. Run the smallest checks that can fail for the change:
   - Markdown: relative links resolve and each policy fact exists in one place.
   - Python or PowerShell changes: the commands under "Build and test" in `AGENTS.md`.
   - Workflow changes: actions pinned to full commit SHAs, `runs-on` limited to runner21, then a CI run.
   - Instruction files: `AGENTS.md` loads in full (about 175 lines) and no longer carries the hash-bound Autonomy amendment, which lives in `docs/AUTONOMY-AMENDMENT.md` and is read only for work on the automatic pipeline. Keep `CLAUDE.md` plus `AGENTS.md` under 200 lines; moving the amendment again needs an owner decision. For each line ask whether removing it would cause a mistake; move what matters for only part of the work into the skill that uses it, one level deep.
   - Skills, frontmatter: `name` matches the directory, lowercase letters and hyphens, at most 64 characters. `description` is third person, puts the key use case first, says what the skill does and when to use it, and is at most 1024 characters (Claude Code truncates description plus `when_to_use` at 1536).
   - Skills, body: under 500 lines, forward slashes, consistent terms, and no time-sensitive text outside an "Old patterns" section; move detail into supporting files. Reference scripts through `${CLAUDE_SKILL_DIR}`, or by a checkout-root path such as `.claude/skills/<name>/<script>` when the skill runs from `w/`; a Workflow `scriptPath` needs the literal path.
   - Never add text after the `## Autonomy amendment` section of `docs/AUTONOMY-AMENDMENT.md`; its bytes, from that heading to the end of the file, are hash-bound by `config/autonomy-policy.json`. `AGENTS.md` only points at that file. After any edit to instruction files, run `python -B -m unittest test_modops_autonomy test_modops_audit_gate test_modops_autopilot.LauncherSummaryDriftPinTests test_modops_cycle.DocumentationTests` from `tests/`. These tests pin the amendment hash, item (e), the owner-only lists and the phrases of the runtime-QA skill, the launcher claims in `README.md` and the docs, and the commands the docs name. Find every test that reads `AGENTS.md`, `CLAUDE.md` or a `SKILL.md` with `grep` over `tests/` and add any new one to this command. The owner can run `/doctor prompt-audit` for an audit of stale or conflicting instructions.
6. Independent review gate for code changes and safety-boundary policy changes (ordinary docs-only edits skip it). High-risk changes (SKSE/DLL, saves, profile-sync, restore, safety boundaries, live-data plans) always get it, however small. Follow the `exact-review` skill, which also holds the fallbacks.
   - Optional JEV consultation (advisory only, `AGENTS.md`, Roles): supply the plan/diff SHA256, changed paths, actual check results and the independent review outcome. Record any new request, tokens and cost in `private-evidence/project-final/controller/jev-routing-cache/`, and never retry an unchanged question to obtain a preferred label.
7. Commit with an agent identity, push, and wait for CI on runner21. Report changed paths, observed results, remaining blockers and the next deliverable.

## Retiring or moving files

Identical bytes, age, clean `git status` or a missing text reference alone never prove a file is safe to remove.

1. Tag the current state first, push the tag and confirm the remote tag SHA.
2. Build the candidate list from code references, not names: a file is still needed if any kept `.ps1`, `.py`, `.cmd`, workflow or JSON consumer mentions its path or unique basename. Manifests, docs and indexes don't count as consumers. Repeat until the kept set stops growing.
3. Remove the candidates, then run the checks under "Build and test" in `AGENTS.md`. Restore whatever a failure points to.
4. Never remove linked worktrees, the shared `.git`, `private-evidence/` or unique evidence with filesystem commands. Prune a worktree only with `git worktree remove` after confirming its branch is pushed and clean.
5. The owner pre-approves deleting unneeded files (AGENTS.md standing grant). Still list what went, what stayed and why, and how to restore it.

## Delegated owner actions

Since the owner delegation of 2026-10-19 (`AGENTS.md`, Authority), the controller performs FINAL_ACCEPT, merging to `main` and public release, each only after its gates pass, and records each with its evidence. Marking the dedicated MO2 instance, writing a consent, starting launch recovery (Restore) and pressing Start run only through the launcher's delegated route; until that route is committed they stay owner clicks, like Clear stop, and no agent drives the launcher's pages to do them. After it is committed, the controller clears a stop through it only on the owner's word in chat. Enabling a code path in `config/autonomy-policy.json` is a reviewed commit by the controller, only after the delegated route is committed. Tests do them only in synthetic temp folders.

## Worker panes (Herdr)

Rules and permission limits: `AGENTS.md`, Roles. Pane forms:
- Read-only reviewers: Claude Code started with `--tools Read,Grep,Glob --permission-mode plan`, or Pi with read-only tools.
- The JEV relay: a Pi pane (a Claude Code controller calls `.pi/jev-relay/jev_call.mjs` directly, see `CLAUDE.md`).
- Pi executors for a bounded hard task, or a long read-only job such as a crash investigation across many logs.

Capture each pane's session into the task's evidence before closing the pane. Close completed or confirmed-unneeded Skyrim-ModOps panes after preserving evidence. Retain necessary active work and unrelated projects, and close the predecessor controller pane only as part of the verified ownership transfer. Preserve old session logs, handoffs and failures.

## Delivering an accepted checkpoint

1. Start from the exact accepted predecessor.
2. Make one bounded implementation commit and qualify it with CI PASS.
3. Add one receipt-only child commit that binds the implementation bytes (never itself), get CI PASS on the receipt head and verify the remote SHA.

Don't create empty commits. On failure keep the history and make the narrowest sibling repair. Report working-copy changes separately from accepted checkpoints.

## Controller session renewal

The trigger is the owner's session-lifecycle rule in `AGENTS.md`. Because same-pane `/new` failed, the owner's latest method opens a fresh controller session in a new project pane, then closes the old pane. The session is Claude Code, or Pi through claude-bridge (`.pi/MODEL_ROUTING.md`). This is a sequential controller replacement, not parallel controllers:
1. The old controller finishes atomic work, captures and closes its helpers, seals `.pi/HANDOFF.md` and ceases project work.
2. The replacement starts in handoff-only standby and verifies its fresh identity and the sealed predecessor (`.pi/SESSION_POLICY.md`).
3. It closes the old pane and verifies its removal, only then assumes sole control, and automatically continues.

Never resume or fork the bloated transcript into the replacement, and never leave two controllers doing project work. Model or quota changes alone are not renewal triggers; all phase, safety, review, cost and owner-acceptance boundaries travel with the handoff.

## Handoff

Rewrite `.pi/HANDOFF.md` instead of appending to it. Keep it under about 60 lines:

- current branch, pushed SHA and CI result
- what is done, what is running, what is blocked (with evidence paths)
- the single next action and its prerequisites
- open owner decisions

Link to detailed evidence instead of pasting it. Earlier handoffs stay in `.pi/handoffs/` as history.

## Scope drift

- Before another helper or test iteration, name the deliverable it unblocks; if there is none, defer it and keep its evidence.
- Use the smallest relevant checks, preserve failures, and don't turn a narrow failure into a new programme. Repeated helper failures call for a smaller approach, not relaxed safety or a growing test matrix.
- Local updates, checkpoint qualification, physical consolidation and release are separate states. A PASS in one never implies another.
- The latest explicit owner instruction wins over old handoffs or reviewer suggestions.
