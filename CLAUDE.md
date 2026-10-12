@AGENTS.md

## Claude Code

`AGENTS.md`, imported above, is the contract. This section only maps it onto Claude Code; it never relaxes it.

- **Controller.** The Opus 5.5 session named in `.pi/HANDOFF.md`. Read that file first; update its headline after every milestone.
- **Dispatch.** Use the Agent tool in the background:
  - `model: "sonnet"` for hard engineering and review repairs;
  - `model: "haiku"` for routine execution with exact commands and a file allowlist.
  - never `model: "fable"`, in an Agent call or a Workflow `agent()` call; Fable 5.1 is excluded (`AGENTS.md`, Roles), also as the advisor model.
  - Gemini through agy for read-only bulk work and the extra review lens: `pwsh -NoProfile -File private-evidence/reviews/gemini-review.ps1 -Task <task.md> -Out <result.json>` (local), in the background. The task asks for lens JSON with verbatim quotes, copying markdown characters exactly; convert the result with `private-evidence/reviews/gemini_to_lenses.py` (local) and check it with `verify_quotes.py`.
  - Sonnet writes mutation campaigns (mutants as data and a runner); Haiku runs them from fixed commands.

  Give each worker a task file under `private-evidence/reviews/<task>/` and ask for a one-line result. Continue the same worker with SendMessage for repair rounds; it keeps its context.
- **Independent review.** Invoke the `exact-review` skill. Its steps:
  1. one Workflow on `.claude/skills/exact-review/code-review.js` or `plan-review.js`, with lenses run as the read-only `exact-reviewer` agent on Opus, plus one Gemini lens through agy (review sets: `AGENTS.md`, Roles);
  2. `verify_quotes.py`;
  3. dispositions;
  4. a focused re-review.

  Start it from the Opus controller session. Never accept an unverified model claim as evidence.
- **JEV.** `node .pi/jev-relay/jev_call.mjs ask <request.json> <result.json>` (local, create-only result; the key comes from the environment and is never printed). Batch routing and risk-priority questions into one request, and log each call in `private-evidence/project-final/controller/jev-routing-cache/jev-accounting.jsonl`.
- **Concurrency.**
  - At most one engineering worker and one read-only review worker at a time.
  - Don't start a worker that edits files another active worker is editing.
  - Don't run two full test suites at once.
  - Don't run a full suite while a live MO2 or game run holds `Global\SkyrimModOps-TrialQaObservation-v1`.
- **Checks.** `private-evidence/reviews/make_checks.py` (local) generates each slice's check script. The script freezes the delta and runs the full checks (`summary.json` `all_pass`). Strip `CLAUDE*`/`ANTHROPIC*` variables and set `MODOPS_NO_MODEL_CONFIG=1` before tests, as CI's environment has neither.
- **Commits.**
  - Commit as `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit -- <explicit paths>`, with the `Co-Authored-By` trailer.
  - Never stage the inherited `release/public/*` or `scripts/export_public.py` changes.
  - Push only after the previous CI run has completed, then watch CI and confirm the remote SHA.
- **Permissions.**
  - A denied command stops that path. Don't vary its spelling or switch shells to get around it.
  - The owner's allow rules match exact command prefixes, for example `python -I private-evidence/reviews/autonomy-s5a-20261009/qs0a/first_run.py …`. Keep that exact spelling, with no extra interpreter flags.
- **Scratch.** Use the session scratchpad for temporary scripts. Evidence that must survive goes under `private-evidence/` (create-only, with SHA256).
- **Context.** The session-lifecycle rule in `AGENTS.md` applies. Its replacement is a fresh Claude Code session in a new project pane, and it verifies its own session id against the sealed predecessor (`.pi/SESSION_POLICY.md`). Keep `.pi/HANDOFF.md` sealed-ready at all times.
