---
name: skyrim-runtime-qa
description: Checks that the installed modlist launches and plays without CTD, using tools/modops.py soak, capacity, skse-scan, tune and preflight. Use after an install or update, or when the game crashes.
---

1. Run `python tools/modops.py preflight --profile <name>`. It reports disk, RAM, VRAM and pagefile, and never changes Windows settings.
2. Fix plugin limits and DLL problems:
   - `python tools/modops.py capacity --profile <name> --fix`
   - `python tools/modops.py skse-scan --profile <name>`
   - `python tools/modops.py tune --profile <name>`
3. Run `python tools/modops.py soak --profile <name> [--minutes N]`. It:
   - backs up saves and launches through MO2 and SKSE;
   - visits heavy cells using QA saves only;
   - on a crash, reads the newest Crash Logger log, disables the suspect or bisects, up to 8 launches;
   - writes `<profile>/modops-soak.json`.
4. A PASS here is runtime evidence. Synthetic tests alone are not.
