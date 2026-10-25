---
name: project-maintenance
description: Maintains project guidance, documentation and workspace layout while preserving evidence, runtime boundaries and Git topology. Use for docs or skills, file retirement, worker panes, accepted checkpoints, handoffs and controller renewal.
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

Keep live state/numbers in the handoff and evidence, not copied across guidance. `CLAUDE.md` adds tool mapping only.

## Workflow

1. Name the deliverable and the exact files. Prefer updating current docs, skills and entry points over creating another framework.
2. Inspect before changing: tracked or untracked, ignored, third-party, or immutable evidence. Preserve other people's uncommitted work; commit it on a branch first if it would otherwise be at risk.
3. Back up local-only files you will replace into `.pi/handoffs/<task>/preimages/`. Tracked files need no copy; Git history is the backup.
4. Edit on a topic branch (`develop/<task>-<yyyymmdd>`). A local edit is not an accepted checkpoint.
5. Run the smallest checks that can fail for the change:
   - Markdown: relative links resolve and each policy fact exists in one place.
   - Python or PowerShell changes: the commands under "Build and test" in `AGENTS.md`.
   - Workflow changes: actions pinned to full commit SHAs, `runs-on` limited to runner21, then a CI run.
   - Instruction files: keep `AGENTS.md` plus `CLAUDE.md` under 200 lines and load the contract in full. Keep the hash-bound amendment in `docs/AUTONOMY-AMENDMENT.md`; moving it needs the owner. Keep only cross-cutting facts in entry files, task procedures in skills, one level deep.
   - Skills: `name` matches its directory, 1–64 lowercase letters/digits/hyphens, no leading/trailing or consecutive hyphens. `description` states what and when, in third person, at most 1024 characters. Body under 500 lines; use forward slashes and stable instructions rather than live numbers.
   - Script references: `${CLAUDE_SKILL_DIR}` or a checkout-root path when run from `w/`; Workflow `scriptPath` needs the literal path.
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

The controller performs FINAL_ACCEPT, merging to `main` and public release only after the gates in `AGENTS.md`, Authority, pass, recording each with its evidence. Marking the dedicated MO2 instance, writing a consent, starting launch recovery (Restore) and pressing Start run only through the launcher's delegated route, except the exact standing controller GUI exception in `docs/AUTONOMY-AMENDMENT.md`; until that route is committed, actions outside the exception stay owner clicks, like Clear stop, and no agent drives the launcher's pages to do them. Enabling a code path in `config/autonomy-policy.json` is a reviewed controller commit, only after the delegated route is committed. Stop provenance and controller-clear restrictions are defined in [AGENTS.md, Authority](../../../AGENTS.md#authority). Tests use synthetic temp folders only.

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

Renewal follows `AGENTS.md` and `.pi/SESSION_POLICY.md`: a fresh Claude Code or Pi/claude-bridge session in a new project pane, sequentially replacing the old controller:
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
