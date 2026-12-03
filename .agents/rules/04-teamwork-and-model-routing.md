# Teamwork, Delegation, and Model Routing

## Delegation and Git Discipline
- **Disjoint file ownership**: every delegated agent receives an explicit, non-overlapping file list; never assign two agents to the same file.
- **No git mutations by executors**: subagents and executors **never** run `git add`, `git commit`, `git push`, or touch the Git index. Only the designated controller commits explicit paths with an agent identity.
- **Language split**: communicate with the owner in **Traditional Chinese**; write all code, commit messages, rules, and docs in **English** (except approved bilingual P8 planning docs).

## Mandatory Model Roster
- **Antigravity**: use `claude-opus-5-5`, `gemini-4-carbon`, or `gemini-4-hydrogen`.
  - **Never** use quota-exhausted `claudeAgent/*` or `antigravity/gemini-4-neon`.
- **Gemini Web via Ego Lite**:
  - `4 Neon`: mandatory adversarial audit before commits.
  - `4 Carbon`: architecture design and JSON/data schemas.
  - `4 Hydrogen`: source screening and catalog tables.
  - **Prompt rule**: send **plain-English prose only** (no code blocks, diffs, or URLs) to avoid Gemini Web code-review refusals.

## Failure and Escalation
- If an external reviewer fails to respond 3 times, restart the session or fall back to an independent `claude-opus-5-5` review.
- Keep responses concise and evidence-backed; report exact file paths, receipt fields, and command exit codes.
