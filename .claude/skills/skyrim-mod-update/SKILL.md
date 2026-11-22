---
name: skyrim-mod-update
description: Installs or updates the Skyrim SE 1.7.104 catalogue in MO2. Use when setting up or refreshing a modlist.
---

1. Preview: `python -B tools/modops.py go --profile ModOps-Main --dry-run`.
2. Evaluate texture IDs: `python -B tools/modops.py plan --profile ModOps-Main --tier 4K`;
   use `--apply` only after inspecting the plan.
3. Add approved entries: `python -B tools/modops.py grow --add candidates.json --dry-run`;
   omit `--dry-run` to update the catalogue with a backup.
4. Install: `python -B tools/modops.py go --profile ModOps-Main` or double-click `DragonBreak.exe`.
   - Missing files appear in `<downloads>/modops-nexus-click.html`.
   - The owner alone clicks Nexus **Slow Download**; never automate the website.
   - `go` continues after archives arrive and pass identity checks.
5. Updates: `python -B tools/modops.py update --profile ModOps-Main`, then `--apply` if approved.
6. Conflicts: `python -B tools/modops.py conflicts --profile ModOps-Main`; `--fix` repairs declared rules.
7. Undo a snapshot: `python -B tools/modops.py restore --snapshot <dir>`.
8. Back up saves before launch; inspect offline and native QA reports separately.
9. A separate subscribed Claude Code Opus 5.5 reviewer uses its own Herdr pane, read-only.
