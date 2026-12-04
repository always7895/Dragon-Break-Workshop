# Ultra-Lean Lifecycle, Gap Closure, and Precision Gate

## 100x-Lean Budgets
- Maintain M1 baseline `tools/*.py <= 32,500` LOC and combined `tools/*.py + tests/*.py <= 74,000` LOC with `<= 83.3` mean bytes per line.
- During M2a through M4, keep `tools/*.py` flat (`0` nested packages) and strictly within `<= 20,000` LOC across `<= 85` files, factoring shared helpers before adding features.
- Eliminate duplicate code, unused helpers, stale scratch directories, and dead work artifacts before closing any milestone.

## Zero-Regression Gap Closure
- Never add silent exception fallbacks, mock leaks into production code, or unpinned URLs, hashes, or commits.
- Never relax, skip, or delete an existing assertion to gain speed or green status, and never claim an unexecuted check as verified.
- Cover every core mod pin, in-game setting constraint, MCM ownership rule, and cache-invalidation path with deterministic offline tests.

## Test-Speed and Precision Gate
- Every commit must keep `tests/run_parallel.py` at or below `33.0` seconds on dual `TEMP` runs with zero relaxed assertions and `0` repository `__pycache__` directories.
- Keep `tests/test_smoke_model_translate.py` under `90.0` seconds and require `tests/test_precision_required_settings.py` to pass in full.
- Use LF line endings (`0` CR bytes) and zero semicolon statement separators in all Python files and rule documents.

## Canonical Order and Execution Loop
- Follow the strict Rule 03 sequence: `M1 B8 -> B7 -> v1.1.0 -> M2a -> M2 -> M3 -> M4`.
- Stage future milestone docs, specs, and kits outside the tracked repo until their prerequisite gate passes and CI is green.
- Advance multi-lane work through `/teamwork` disjoint ownership and iterate `/goal` verification gates until every milestone check exits `0`.
