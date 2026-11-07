---
name: skyrim-mod-update
description: Installs or updates the Skyrim SE 1.7.104 modlist in MO2 with tools/modops.py (go, update, conflicts, restore). Use for a fresh install, a modlist refresh or after a game or SKSE update.
---

1. Run `python tools/modops.py go --profile <name> --dry-run` and read the step list.
2. Run `python tools/modops.py go --profile <name>`.
   - It writes a Nexus click page. The owner clicks every Slow download; the command waits and continues once the archives arrive.
   - Never automate Nexus downloads (Nexus ToS section 11).
3. For updates, run `python tools/modops.py update --profile <name>` to see what changed, then add `--apply`. A failure rolls back from the snapshot.
4. To check conflicts, run `python tools/modops.py conflicts --profile <name> [--fix]`.
5. To undo, run `python tools/modops.py restore --snapshot <dir>`.

Every download is checked against its hash. Saves are backed up before each launch.
