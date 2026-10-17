---
name: exact-review
description: Runs the project's independent exact-byte review. Read-only Opus 5.5 lenses quote every claim verbatim, and a script verifies the quotes mechanically. The skill also covers dispositions, repair and the focused re-review. Use before committing any code diff, before a high-risk live operation (a plan and its tool), and after each repair, until no actionable finding is left.
---

# Exact review

This is the Roles review gate of `AGENTS.md`: an independent review of every code diff before commit, and of every high-risk plan before it runs. The route is a read-only Opus 5.5 Workflow with mechanical quote verification, plus one Gemini lens (review sets: `AGENTS.md`, Roles; the Gemini form for Claude Code: `CLAUDE.md`, Dispatch).

Start every review from the Opus controller session, in the checkout root `w/`. Never accept an unverified model claim as evidence: a Gemini review once cited 9 identifiers that do not exist.

## Procedure

1. **Freeze the bytes.**
   - Code: `git diff --binary --output=<ev>/<slice>-delta.patch <base> -- <paths>`, with `git add -N` for new files first. Record the SHA256. The slice's check script usually does this.
   - Plans and tools: hash every input file.
   - Hash every input outside the diff that the lenses judge, such as untracked or ignored `.pi/*.md` files.
   - Record `git status --porcelain` and all these hashes **before the run**.
2. **Run the lenses**: the Opus lenses as one Workflow, which counts as one review worker, and the Gemini lens (review sets: `AGENTS.md`, Roles).
   - Code: `Workflow({scriptPath: ".claude/skills/exact-review/code-review.js", args: {slice, author, base, delta, deltaSha, plan, planSection, taskFile, resultFile, evidenceIndex, context, lenses: [{key, focus}]}})`. For a re-review, also pass `interdiff`, `interdiffSha` and `dispositions`.
   - Plan or tool: `.claude/skills/exact-review/plan-review.js` with `{subject, inputs: [..], context, lenses}`.
   - **Lens agents:** each lens runs as the agent `exact-reviewer` (`.claude/agents/`), which has only the tools Read, Grep and Glob and is pinned to Opus. A session started before that file existed must pass `agentType: "general-purpose"`. In that case the read-only rule is prompt-only, and step 3's comparison is the guard.
   - **Lens design:** write 2-5 lenses, each naming exact contracts to check and adversarial scenarios. A focused re-review needs only 1-2 lenses.
   - **Gemini lens:** run it as well (dispatch form: `CLAUDE.md`, Dispatch; Pi: `.pi/MODEL_ROUTING.md`), then convert its answer with `python -B private-evidence/reviews/gemini_to_lenses.py <agy result.json> <gemini-lens-results.json>`, which extracts the lens JSON and is create-only (local), and verify it with `verify_quotes.py` in step 4 like every Opus lens. It is never the only review of a high-risk change.
3. **Collect and check that the review is complete.** Run `python -B .claude/skills/exact-review/journal_to_lenses.py <workflow journal.jsonl> <ev>/<review>/lens-results.json`. It is create-only, and prints the non-PASS checks and the findings as `LiFj`.
   - **Missing lenses:** the Workflow result lists `missing` lens keys. Re-run any missing lens; never treat a partial set as complete.
   - **Bytes changed during the run:** re-run the step 1 freeze into a new file (the same `git diff --binary <base> -- <paths>`, plus the hashes of untracked inputs). Compare its SHA256 with the recorded one, and compare `git status --porcelain` too. A change during the run discards the review.
4. **Verify the quotes**, for the Opus lenses and for the converted Gemini lens alike. `python -B .claude/skills/exact-review/verify_quotes.py <lens-results.json> <quote-verification.json>`.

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
6. **Repair** through the executor that wrote the bytes, usually by `SendMessage` to the same Sonnet agent, which keeps its context. Save a byte copy of the reviewed revision first, for example `<file>.rN.py`.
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

Used only when the primary route is unavailable (order: `AGENTS.md`, Roles).
- **Gemini 3.8 Flash alone**, through agy in a Herdr pane. Every identifier it cites is grep-verified before the review counts, and it is never the only review of a high-risk slice.
- **ChatGPT in the browser:** `python -B tools/chatgpt_review.py review <diff>` sends the exact bytes of the diff file through the owner's local chatgpt-web-mcp server (`D:/chatgpt-web-mcp`, registered as `chatgpt` in `.pi/mcp.json`) on its own Chrome profile (`~/.chatgpt-web-mcp-skyrim`), and reads the answer from that browser over DevTools. The answer tier is Pro first, and 极高 only when Pro is out of quota. The owner decided this on 2026-09-26, knowing that OpenAI's Terms of Use restrict programmatic use of the chat. Send one real prompt per review, never a probe, test or follow-up, and never during a runtime QA session.
