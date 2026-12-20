# Dragon Break Workshop

Skyrim Special Edition (`1.7.104`) Mod Organizer 2 (`MO2`) toolkit. Owner chat: Traditional Chinese; code, commits, docs: English.

## Verification
- Run `python -B tests/run_parallel.py`. Executable gates in `tests/test_counterexamples_invariants.py` and `tests/test_formal_invariants_proofs.py` enforce stdlib-only Python, PowerShell BOM/safety, SHA-pinned Actions, LF endings, zero `;` tokens, privacy, and size budgets.

## Live Authority & Boundaries
- Owner-only: credentials/sign-in, CAPTCHA, payments (`PAID_API_BLOCKED`), and manual Nexus clicks (`modops-nexus-click.html`, Nexus ToS section 11).
- Back up saves before launch, snapshot profiles/INIs/game-root before mutations, and require current profile receipts (`modops-verify.json`, `modops-done.json`) before claiming live PASS. Do not interfere with host input/GPU while live `go` runs.

## Git & Stop Conditions
- Commit explicit paths on `develop/**`, wait for prior CI before pushing, never force-push, and confirm remote SHA.
- Stop and report on backup/restore failure, unfixable CI or crash, or any account/payment gate.
