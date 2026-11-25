---
name: skyrim-mod-update
description: Install or update a pinned Skyrim SE 1.7.104 MO2 profile with Dragon Break Workshop.
---

Use `DragonBreak.exe` for the normal workflow; a source checkout can start it through `go.cmd`.

1. Preview without installation: `python -B tools/modops.py go --profile ModOps-Main --dry-run`.
2. Inspect candidate requirements and texture changes with `requirements --profile ModOps-Main --dry-run` or `plan --profile ModOps-Main --tier 4K`. `plan --apply` changes settings.
3. Only add reviewed entries using `grow --add candidates.json --dry-run`; remove `--dry-run` to update the catalogue with a backup.
4. Start through the GUI or `python -B tools/modops.py go --profile ModOps-Main` on a configured installation. The owner alone signs in and clicks missing Nexus archives on `modops-nexus-click.html`. Every archive must pass identity checks.
5. Preview updates with `update --profile ModOps-Main`; use `--apply` only after review. For rollback, use `restore --snapshot <dir>`.
6. Check the save backup and the current `modops-verify.json` and `modops-world.json` before declaring a tier verified. Tiers above 1,000 remain unverified.

See [README](../../../README.md) and [source policy](../../../docs/MOD-SOURCE-POLICY.md).
