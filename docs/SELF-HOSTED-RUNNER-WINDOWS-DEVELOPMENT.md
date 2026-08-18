# Windows self-hosted runner for development continuity

This runner is development infrastructure only. It does not authorize Formal Profile writes, MOD activation, LOOT/load-order application, source promotion to `main`, or cloud automatic invocation.

## Repository runner setup

1. Open the repository on GitHub and go to `Settings > Actions > Runners > New self-hosted runner`.
2. Select `Windows` and `x64`.
3. On the Windows development machine, open **Windows PowerShell as Administrator**.
4. Use the exact download/extract commands shown by GitHub. Install the runner under `C:\actions-runner`.
5. When running the GitHub-provided `config.cmd --url ... --token ...` command, add the custom label:

   `--labels skyrim-modops-dev`

   A recommended runner name is `Skyrim-ModOps-Dev-Windows`.
6. Configure the runner as a Windows service so it can accept development jobs after reboot.
7. Confirm GitHub shows the runner as `Idle`/online with the labels `self-hosted`, `windows`, `x64`, and `skyrim-modops-dev`.

The registration token displayed by GitHub is short-lived. Do not commit it, store it in repository files, or paste it into issue/PR/chat history.

## Security boundary

The ModOps self-hosted workflow is triggered by pushes to internal `develop/**` branches, explicit `workflow_dispatch`, and pull requests. Pull-request jobs are allowed to reach the self-hosted runner only when the PR head repository is exactly the same `always7895/Skyrim-ModOps` repository and the head branch is under `develop/`. A fork PR is skipped before runner assignment.

Jobs require the custom `skyrim-modops-dev` label so unrelated self-hosted machines cannot accept them accidentally.

The development workflow is allowed to:

- checkout repository source;
- install/use the pinned Go toolchain through GitHub Actions;
- run formatting, unit tests, vet, deterministic secret scans, Event95/Event96/Event97 development gates, and CodeQL export;
- build development Win64 binaries and compare them to the accepted Event89 byte identities;
- run the Event96 hardware collector, which is required to remain read-only, make no network/cloud calls, read no credential material, and perform no Skyrim/MO2 writes;
- upload development evidence artifacts to the workflow run.

The development workflow is not allowed to:

- write a Formal Profile;
- enable or disable Skyrim MODs;
- mutate `plugins.txt`, `modlist.txt`, `loadorder.txt`, `ModOrganizer.ini`, LOOT state, or `_ModOpsBackup` production state;
- apply LOOT or load-order changes;
- invoke cloud AI automatically;
- merge or promote source to `main`.

## Validation status model

A successful self-hosted Windows suite is sufficient for **development continuity** while GitHub-hosted runner execution is unavailable. It is not a replacement for the hosted Ubuntu/race/platform-parity evidence required before any future source promotion or release decision.

The self-hosted suite also provides real Windows hardware evidence for Event96/Event97 planning. This allows the planner to derive the machine-specific CPU/GPU/VRAM/RAM/display/storage performance envelope without a separate manually downloaded acceptance package.
