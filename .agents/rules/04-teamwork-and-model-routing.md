# Teamwork, Delegation, and Model Routing

## Delegation and Git Discipline
- **Disjoint file ownership**: every delegated agent receives an explicit, non-overlapping file list; never assign two agents to the same file.
- **No git mutations by executors**: subagents and executors **never** run `git add`, `git commit`, `git push`, or touch the Git index. Only the designated controller commits explicit paths with an agent identity.
- **Language split**: communicate with the owner in **Traditional Chinese**; write all code, commit messages, rules, and docs in **English** (except approved bilingual P8 planning docs).

## Mandatory Model Roster
- **Antigravity**: **prioritize `claude-opus-5-5` whenever quota is available** (recovered quota takes immediate precedence for planning, architecture, integration, code review, and complex execution). If `claude-opus-5-5` hits its 5-hour or weekly quota cap, pause/wait for reset and **resume prioritizing `claude-opus-5-5` immediately upon recovery**; only use `gemini-4-carbon` or `gemini-4-hydrogen` for parallel/fast helper tasks or temporary continuity while waiting.
  - **Never** use quota-exhausted `claudeAgent/*` (`claude-cli` outside active Antigravity quota) or `antigravity/gemini-4-neon`.
- **Gemini Web via Ego Lite**:
  - `4 Neon`: mandatory adversarial audit before commits.
  - `4 Carbon`: architecture design and JSON/data schemas.
  - `4 Hydrogen`: source screening and catalog tables.
  - **Task mode rule**: always enable **Task (`任務`) mode** (`role:button[name="任務"]`, verified active) on every Gemini Web dispatch, click Task confirm buttons (`開始研究`, `繼續`, `執行`, `Start research`, `Continue`) during collection, attach plain-text context via `上傳檔案` when needed, and always release TaskSpace 4 via `task.finish({ keep })` in `finally`.
  - **Reasoning tier rule**: default to the **highest reasoning level** (`4 Neon` / `深入分析`, plus the highest thinking/reasoning toggle if exposed in the UI) for both **Chat** and **Task (`任務`)** modes across all Gemini Web dispatches, falling back to `4 Carbon` then `4 Hydrogen` only if `4 Neon` hits a rate or quota cap.
  - **Prompt rule**: send **plain-English prose only** (no code blocks, diffs, or URLs) to avoid Gemini Web code-review refusals.

## Failure and Escalation
- If an external reviewer fails to respond 3 times, restart the session or fall back to an independent `claude-opus-5-5` review.
- Keep responses concise and evidence-backed; report exact file paths, receipt fields, and command exit codes.
