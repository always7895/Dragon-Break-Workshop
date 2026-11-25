---
name: skyrim-runtime-qa
description: Check Skyrim SE 1.7.104 startup and world QA evidence in a Dragon Break Workshop MO2 profile.
---

1. Inspect preflight: `python -B tools/modops.py preflight --profile ModOps-Main`. Use `capacity`, `skse-scan` and `compat` for specific blockers. Mutating `--fix` actions require a deliberate install/repair run.
2. Default GUI **Verify** (or `python -B tools/modops.py go --profile ModOps-Main`) prepares the installation, backs up saves, then attempts **one** SKSE startup and Riverwood world QA. A successful boot alone is insufficient.
3. `python -B tools/modops.py soak --profile ModOps-Main --minutes 6` is a **separate** live diagnostic, not an automatic `go` stage. Its guarded repair path can relaunch in limited cases; real-crash repair is unproven.
4. Inspect `modops-verify.json`, `modops-world.json`, `modops-worldqa/`, crash logs and the backup manifest. Require an actual `VERIFY_PASS` with closed game and restored profile before making a live-verification claim.
5. The 1,000 tier has prior live evidence; fresh-PC setup and tiers above 1,000 remain unverified. Never infer long-term crash-free play from offline tests.

See [README](../../../README.md).
