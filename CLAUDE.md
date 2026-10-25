@AGENTS.md

## Claude Code mapping

`AGENTS.md` is the contract. Read `.pi/HANDOFF.md` for the existing Opus 5.5 controller; never start a second controller. Keep its headline current and sealed-ready. Renewal uses a fresh project pane and verifies session identity against `.pi/SESSION_POLICY.md`.

- **Dispatch:** bounded task file in `private-evidence/reviews/<task>/`, exact file allowlist/commands, one-line result. Continue the same worker for repairs. Serena is available to every agent.
  - GPT execution: `python -I private-evidence/reviews/omp_exec.py <gpt-6-luna|gpt-6-astra|gpt-6.1-sol> <thinking> <cwd> <session-dir> <message.md> <out-dir> <label> [timeout] [--continue] [--write-scope=<dir>]`; Luna uses `max` for `<thinking>`. Use Luna for design/plans/hard root cause; Astra for code, tests, PowerShell and mutation campaigns with full tools in its assigned worktree; Sol for bulk edits/docs/fixed commands/routine checks.
  - Read-only bulk inspection: Gemini 3.8 Flash through agy, using the local wrapper `pwsh -NoProfile -File private-evidence/reviews/gemini-review.ps1 -Task <task.md> -Out <result.json>`.
  - Review: Opus 5.5 exact-review lenses on `opus` (1 normal/focused, 2 hard/high-risk), plus the controller's own exact-byte review of bytes it did not write. Use the exact-review Workflow route; fallbacks are Gemini through agy, then the restricted browser route. Convert agy output with local `private-evidence/reviews/gemini_to_lenses.py`; mechanically verify every lens with `verify_quotes.py`. Never substitute self-review.
  - Never use Fable 5.1 in Agent, Workflow or `advisorModel`. Do not restore Codex CLI MCP. Engineering writes mutation campaigns; Sol runs fixed commands.
- **JEV adviser:** `node .pi/jev-relay/jev_call.mjs ask <request.json> <result.json>`; create-only result, environment key never printed. Batch meaningful routing/risk questions; account requests, tokens and cost in `private-evidence/project-final/controller/jev-routing-cache/jev-accounting.jsonl`. This is not a replacement for the shared review gate.
- **Concurrency:** Roles worker limits apply. Never edit another worker's files, run concurrent full suites, or run one while live MO2/game work holds `Global\SkyrimModOps-TrialQaObservation-v1`.
- **Checks:** local `private-evidence/reviews/make_checks.py` generates the slice check script; executing that script freezes the delta, runs the full checks and writes `summary.json`, which must have `all_pass: true`. Strip `CLAUDE*`/`ANTHROPIC*`, set `MODOPS_NO_MODEL_CONFIG=1`.
- **Commit identity:** `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit -- <explicit paths>` with `Co-Authored-By`. Never stage inherited `release/public/*` or `scripts/export_public.py` changes. Wait for previous CI before push; watch CI and verify remote SHA.
- **Permissions:** a denial stops that path; never change spelling, flags or shells to bypass it. Owner prefix rules require exact commands, e.g. `python -I private-evidence/reviews/autonomy-s5a-20261009/qs0a/first_run.py …`.
- **Scratch:** session scratchpad for temporary scripts; durable evidence in `private-evidence/`, create-only and SHA256-bound.
