@AGENTS.md

## Claude Code
`AGENTS.md`, imported above, is the contract. This section only maps it onto Claude Code; it never relaxes or restates it.
- **Controller.** The Opus 5.5 session named in `.pi/HANDOFF.md`. Read that file first; update its headline after every milestone and keep it sealed-ready. Its replacement is a fresh Claude Code session in a new project pane, which verifies its own session id against the sealed predecessor (`.pi/SESSION_POLICY.md`).
- **Dispatch.** Use the Agent tool in the background, with a task file under `private-evidence/reviews/<task>/` and a request for a one-line result. Continue the same worker with SendMessage for repair rounds; it keeps its context.
  - `model: "sonnet"` for hard engineering and review repairs; `model: "haiku"` for routine execution with exact commands and a file allowlist.
  - Never `model: "fable"`, in an Agent call or a Workflow `agent()` call, and never as the advisor model.
  - Gemini through agy for read-only bulk work and the extra review lens: `pwsh -NoProfile -File private-evidence/reviews/gemini-review.ps1 -Task <task.md> -Out <result.json>` (local), in the background. The task asks for lens JSON with verbatim quotes, copying markdown characters exactly; convert the result with `private-evidence/reviews/gemini_to_lenses.py` (local) and check it with `verify_quotes.py`.
  - Sonnet writes mutation campaigns (mutants as data and a runner); Haiku runs them from fixed commands.
- **Independent review.** Invoke the `exact-review` skill from the Opus controller session.
- **JEV.** `node .pi/jev-relay/jev_call.mjs ask <request.json> <result.json>` (local, create-only result; the key comes from the environment and is never printed). Batch routing and risk-priority questions into one request, and log each call in `private-evidence/project-final/controller/jev-routing-cache/jev-accounting.jsonl`.
- **Concurrency.** Don't start a worker that edits files another active worker is editing. Don't run two full test suites at once, nor a full suite while a live MO2 or game run holds `Global\SkyrimModOps-TrialQaObservation-v1`.
- **Checks.** `private-evidence/reviews/make_checks.py` (local) generates each slice's check script. The script freezes the delta and runs the full checks (`summary.json` `all_pass`). Strip `CLAUDE*`/`ANTHROPIC*` variables and set `MODOPS_NO_MODEL_CONFIG=1` before tests, as CI's environment has neither.
- **Commits.** Commit as `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit -- <explicit paths>`, with the `Co-Authored-By` trailer. Never stage the inherited `release/public/*` or `scripts/export_public.py` changes. Push only after the previous CI run has completed, then watch CI and confirm the remote SHA.
- **Permissions.** A denied command stops that path: don't vary its spelling or switch shells to get around it. The owner's allow rules match exact command prefixes, for example `python -I private-evidence/reviews/autonomy-s5a-20261009/qs0a/first_run.py …`; keep that exact spelling, with no extra interpreter flags.
- **Scratch.** Use the session scratchpad for temporary scripts. Evidence that must survive goes under `private-evidence/` (create-only, with SHA256).
