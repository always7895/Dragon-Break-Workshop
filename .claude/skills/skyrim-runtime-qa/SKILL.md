---
name: skyrim-runtime-qa
description: >-
  Checks MO2 startup and in-world stability for Skyrim SE 1.7.104.
  Use when validating an install, update or crash.
---

1. Run `python -B tools/modops.py preflight --profile <name>` for disk, RAM, VRAM and pagefile evidence.
2. Inspect and, only when justified, repair:
   - `python -B tools/modops.py capacity --profile <name> --fix`
   - `python -B tools/modops.py skse-scan --profile <name>`
   - `python -B tools/modops.py tune --profile <name>`
   - `python -B tools/modops.py compat --profile <name>`
3. Run `python -B tools/modops.py soak --profile <name> [--minutes N]`.
   - Back up saves before launch; inspect `modops-soak.json` and Crash Logger.
   - One launch; at most two relaunches only when an error dialog identifies a suspect DLL.
   - No broad mod bisection. The upper bound is three launches.
4. The `go` pipeline also performs Riverwood in-world QA after soak unless `--no-world-qa`;
   inspect `modops-world.json` and `modops-worldqa/` for PASS/CRASH/UNVERIFIED evidence.
5. An offline test or mere boot cannot prove CTD-free gameplay.
6. A separate subscribed Claude Code Opus 5.5 reviewer uses its own Herdr pane, read-only.
