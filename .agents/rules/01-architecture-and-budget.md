# Architecture, Worktrees, and Code-Size Budget

## Language and Formatting
- Python: **standard library only**; never add third-party `pip` runtime dependencies.
- PowerShell: **5.1-compatible**, **UTF-8 with BOM**, and **never** use `Invoke-Expression`.
- Line endings: **LF (`\n`) only** across text files (`.py`, `.md`, `.json`, `.yml`).
- Statement separators: **`0` semicolon (`;`)** statement separators in Python or shell scripts.

## Worktree Isolation
- Edit **only** inside `D:\t\dbw-plan\wt-P8-R22` (plus approved planning docs outside git).
- **Never** edit `D:\Skyrim-ModOps-Codex-Workspace\w` directly.
- Flow: edit in `wt-P8-R22` -> pass local suites + CI green -> sync `verify-wt`.

## Hard Code-Size Budget
- **M1 (`v1.1.0`) ceiling**: `tools/*.py <= 32,500` lines; total (`tools/*.py + tests/*.py`) `<= 74,000` lines.
- **M2a refactor target**: consolidate `tools/*.py` into 4 core engines (`VFS Index`, `Declarative Tool Engine`, `Unified Config+Readback`, `Hybrid Decision Engine`) at `<= 20,000` lines, enforced by a CI line-count gate.

## Design Invariants
- **Data-driven first**: prefer `config/*.json` tables and rules over hardcoded Python branches.
- **Declarative tool plugins**: add new external Skyrim tools via `config/tools/*.json` + `modops_tool_engine.py`, not bespoke Python wrappers.
- **Hybrid AI boundary**: AI may emit structured sort/merge/translation JSON proposals, which deterministic Python compilers validate and `xEdit`-check; AI **never** writes raw binary `.esp`/`.esm`/`.esl` edits.
