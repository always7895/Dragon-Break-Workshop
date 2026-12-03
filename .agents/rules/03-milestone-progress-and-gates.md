# Milestone Order, Phase B Sequence, and Verification Gates

## Canonical Milestone Order
`M1 (v1.1.0)` -> `M2a (Core Engine Refactor)` -> `M2 (v1.2.0 Bare-PC Zero-Touch)` -> `M3 (v1.3.0 Phase S+R Hybrid AI)` -> `M4 (v1.4.0+ 2000/2500/3000 Tier)`.
Nothing from `M2a`/`M2`/`M3`/`M4` merges before `v1.1.0` ships.

## M1 Phase B Sequence
Execute strictly in order (never run `B1a` and `B2` in parallel; both require MO2 idle and `DynDOLOD` depends on grass):
1. `T1-T3` fixes -> `B2` (`grass --execute`) -> `B1a` (`lod`) -> full `go` (`B1` `VERIFY_PASS`).
2. `B3` (`tune --c1` + readback) -> `B5` (`go --l3`) -> full `go` -> `B6` (`L2` fastpath second `go`).
3. `B8` (docs rewrite + CI green) -> `B7` (cold install on isolated `E:` root) -> `B9` (`v1.1.0` tag/release/rename) -> `B10` (cleanup).

## Receipt-Only Truth Criteria
- Offline tests, `go.log` lines, or a bare game boot **never** prove live PASS.
- Live acceptance requires structured receipts: `modops-verify.json` (`VERIFY_PASS`), `modops-c1.json` (`>= 60` median / `>= 45` 1% low FPS, FG `<= 1.25x`, readback PASS), `modops-world.json` (`l3` 8 cells, 8 loads, `>= 6` cell changes, 0 crashes, 0 VM dumps), and `modops-second-go.json` (`rebuilt=[]`).

## Test Suites, CI, and Mutual Exclusion
- Before every commit, run `tests/run_parallel.py` **twice**: normal `TEMP` and `8.3` short `TEMP`, plus `< 90s` `test_smoke_model_translate`.
- **Strict CI/local mutual exclusion**: never run local live/heavy suites while self-hosted CI (`Skyrim-ModOps-Dev-Windows`) is active.
- Push only after the previous CI run finishes; after push, wait for CI green and confirm remote SHA via `git ls-remote`.
