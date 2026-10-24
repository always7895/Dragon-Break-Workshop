---
name: exact-review
description: Runs independent exact-byte code and high-risk-plan review with read-only lenses, mechanically verified verbatim quotes, finding dispositions, repairs and focused re-review. Use before committing code, before a high-risk live operation and after repairs.
---

# Exact review

Implements `AGENTS.md`, Roles. Model routing and review sets live there; dispatch forms live in `CLAUDE.md` and `.pi/MODEL_ROUTING.md`. Start from the existing Opus controller in `w/`. Never accept an unverified model claim.

## Procedure

1. **Freeze the bytes.**
   - Code: `git diff --binary --output=<ev>/<slice>-delta.patch <base> -- <paths>`, with `git add -N` for new files first. Record the SHA256. The slice's check script usually does this.
   - Plans and tools: hash every input file.
   - Hash every input outside the diff that the lenses judge, such as untracked or ignored `.pi/*.md` files.
   - Record `git status --porcelain` and all these hashes **before the run**.
2. **Run the independent lenses** required by Roles, using frozen inputs and exact read-only tools.
   - Primary route: one GPT-6.1 Sol lens for normal changes/plans; GPT-6 Astra + Sol for hard/high-risk work. Sol-authored work gets Astra instead of Sol; Sonnet never reviews. Dispatch through local `python -B private-evidence/reviews/omp_review.py <model> <task.md> <out-dir>`, then mechanically verify the returned quotes. Never substitute self-review.
   - Opus fallback: one `Workflow({scriptPath: ".claude/skills/exact-review/code-review.js", args: {slice, author, base, delta, deltaSha, plan, planSection, taskFile, resultFile, evidenceIndex, context, lenses: [{key, focus}]}})`. Re-review also passes `interdiff`, `interdiffSha`, `dispositions`.
   - Plan/tool fallback: `.claude/skills/exact-review/plan-review.js` with `{subject, inputs: [..], context, lenses}`.
   - Workflow lens agent `exact-reviewer` has only Read/Grep/Glob and is pinned to Opus. An older session may need `agentType: "general-purpose"`; then read-only behavior is prompt-only, guarded by step 3's byte comparison.
   - Give each lens exact contracts and concrete adversarial scenarios; use Roles' normal/high-risk/focused set, not extra duplicate reviews.
   - Convert agy results with local create-only `python -B private-evidence/reviews/gemini_to_lenses.py <agy result.json> <gemini-lens-results.json>` and verify them like every other lens. Gemini is never the sole high-risk review.
3. **Collect the complete required set.** For omp use the local runner's lens output. For Workflow use create-only `python -B .claude/skills/exact-review/journal_to_lenses.py <workflow journal.jsonl> <ev>/<review>/lens-results.json`, which prints non-PASS checks and findings as `LiFj`.
   - Re-run missing lens keys; a partial required set is never complete.
   - **Bytes changed during the run:** re-run the step 1 freeze into a new file (the same `git diff --binary <base> -- <paths>`, plus the hashes of untracked inputs). Compare its SHA256 with the recorded one, and compare `git status --porcelain` too. A change during the run discards the review.
4. **Verify every lens's quotes:** `python -B .claude/skills/exact-review/verify_quotes.py <lens-results.json> <quote-verification.json>`.

   | Result | Meaning | What to do |
   |---|---|---|
   | `NOT_FOUND`, `NO_FILE` | the quote is not in the file | discard the **whole lens** |
   | `WRONG_LINE` | the text is in the file, at another line | keep the lens and note it |
   | `TOO_SHORT` (under 20 characters) | the quote cannot be checked | keep the lens only after the controller confirms the line verbatim and records that it did |
   | listed in `pass_without_quote` | a PASS without a quote | treat it as UNVERIFIED |
5. **Disposition.** Write `<SLICE>-DISPOSITIONS.md`.
   - Decide every finding: accept with the exact fix, or rebut with evidence.
   - Merge duplicates across lenses.
   - Severity: P1 and P2 block the commit; P3 is fixed or explicitly accepted.
6. **Repair** through the original executor, retaining its context. Save the reviewed revision's bytes first, e.g. `<file>.rN.py`.
7. **Re-review the interdiff.**
   - Build it from `w/`: `python -B .claude/skills/exact-review/make_interdiff.py <base> <reviewed.patch> <paths.txt> <out> <scratch>`, with a new `<out>` and `<scratch>` each round (both are create-only), or use `diff -u` for single files.
   - Run a focused lens with `interdiff`/`dispositions`, or, for a small P3-only interdiff, a controller check written up as `R<n>-CONTROLLER-REVIEW.md`. The controller must not have written the bytes, and the check rests on the tests and mutation output as deterministic evidence.
   - Repeat until no actionable finding remains.
8. **Bind and commit.**
   - Code: run the final checks on the exact tree (label `<slice>-<n>`). Commit only the explicit paths. Verify that `git diff --binary <base> HEAD -- <paths>` hashes to the reviewed and checked patch. Push only after the previous CI run completed, then watch CI.
   - Plans and tools: write an `APPROVED-*-BYTES.sha256` file, and re-check it (`sha256sum -c`) before each live command.

## Rules

- **Lenses are read-only.** They use only the Read, Grep and Glob tools and never run anything.
- **Independence.** An independent reviewer never reviews its own implementation. If the controller wrote the bytes, a fresh lens reviews them.
- **Synthetic tests are not runtime PASS.**

## Fallbacks

Fallback order: Opus exact-review lenses, then Gemini 3.8 Flash through agy with mechanically verified identifiers, then the browser route below. Required sets are in `AGENTS.md`, Roles; Gemini alone never qualifies high-risk work.
- **ChatGPT in the browser:** `python -B tools/chatgpt_review.py review <diff>` sends the exact bytes of the diff file through the owner's local chatgpt-web-mcp server (`D:/chatgpt-web-mcp`, registered as `chatgpt` in `.pi/mcp.json`) on its own Chrome profile (`~/.chatgpt-web-mcp-skyrim`), and reads the answer from that browser over DevTools. The answer tier is Pro first, and 极高 only when Pro is out of quota. The owner decided this on 2026-09-26, knowing that OpenAI's Terms of Use restrict programmatic use of the chat. Send one real prompt per review, never a probe, test or follow-up, and never during a runtime QA session.
