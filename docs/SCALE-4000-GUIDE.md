# Scale guide: 0 to 4,000 mods

The shortest path from a clean Skyrim SE 1.7.104 install to a 4,000-mod profile. Every step runs
from `DragonBreak.exe` or `python -B tools/modops.py`. Owner-only steps: Nexus sign-in, CAPTCHA and
the Nexus download click (Nexus ToS section 11).

## 1. OAuth subscription agents (no paid API keys)

Open `DragonBreak.exe` > **AI Models & Harnesses**. The dialog auto-detects agents and shows only
the rows you can pick now. Select one and press **Use Selected** (`設為預設 Agent`).

```powershell
python -B tools/modops.py models --auto-detect          # read-only sweep: engines, CLIs, key presence
python -B tools/modops.py models --use-backend agy      # or claude-cli, omp, codex-cli, pi, provider:<id>
python -B tools/modops.py models --agy-canary --profile-dir <MO2 profile>   # agy only, once per agy version
```

- `--use-backend` puts the chosen backend first for `translate`, `screen`, `triage`, `choice` and,
  when it supports images, `vision`. The previous order stays behind it as fallback.
- The **Billing** column shows who pays:
  - `OAUTH_SUBSCRIPTION`: `claude-cli`, `agy`, `omp`, `codex-cli`. These use the subscription you
    signed in with.
  - `LOCAL_FREE`: loopback engines and System One.
  - `LOCAL_OR_SUBSCRIPTION`: `pi` and custom harnesses.
  - `PAID_API`: cloud providers.
- `_safe_environment` passes only an allowlist (`PATH`, `TEMP`, `APPDATA`, ...) to every agent
  subprocess. No `*_API_KEY`, `HF_TOKEN` or `GITHUB_TOKEN` reaches a CLI, so OAuth CLIs cannot fall
  back to paid API billing.
- Paid cloud providers need two gates: `allow_paid` on the provider, plus `MODOPS_ALLOW_PAID_API=1`
  and the key variable in the environment. Otherwise `--use-backend provider:<id>` refuses with
  `PAID_API_DUAL_GATE_BLOCKED`.
- **Advanced ▸** opens the manual Local, Cloud and CLI forms. **Show All** lists every probed row.

## 2. Download sources, global first

| Tier | Sources | How |
|------|---------|-----|
| 1 | GitHub, GitLab, Codeberg, SourceForge, ModDB, Hugging Face, CurseForge CDN, Google Drive | Direct HTTPS, SHA-256 pinned in `config/global-sources.json` |
| 2 | Nexus Mods | GraphQL metadata curation only; no scripted downloads |
| 3 | Nexus files | Owner clicks links on the generated `modops-nexus-click*.html` page |

Tier 1 always runs first. A tier 2 mod gets a tier 3 click link only when no tier 1 source exists.

## 3. Curate up to 4,000

```powershell
python -B tools/modops.py tier-expand --profile ModOps-Main --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply
```

- Curation runs in waves (`--max-calls-per-wave`, default 120). Every wave shares one metadata
  cache, so a rerun resumes where it stopped.
- On a Nexus 429 the run saves its progress, writes the click page and stops. Rerun the same
  command later to continue.
- Texture tiers follow the hardware (1K, 2K or 4K by VRAM). `--texture-tier` or `--include-4k`
  overrides this. `--zero-full-slots` admits no new full (non-ESL) plugin, so full slots stay free.

## 4. Owner-click download harvest

1. Open the click page and click each Nexus link (sign in and solve any CAPTCHA yourself).
2. Leave the archives in `%USERPROFILE%\Downloads` (or set `MODOPS_BROWSER_DOWNLOADS`).
3. The next `go` picks them up. Each archive is matched by Nexus MD5 metadata or by its recorded
   hash, then copied into `MO2\downloads` and the `DBW-Cache` archive cache. An archive that fails
   the check stays put. Unfinished browser downloads are ignored.

## 5. Staged installs, +500 at a time

Grow in steps: `1500 -> 2000 -> 2500 -> 3000 -> 3500 -> 4000`. For each step:

```powershell
python -B tools/modops.py go --profile ModOps-Main --size 2000
```

`go` backs up saves and snapshots the profile, INIs and replaced game-root files before installing.
It then runs, in order:

- `skse-scan` for SKSE plugins built for runtime 1.7.104;
- `loot` for load order;
- `conflicts` with a Conflict Patch for every detected conflict;
- generators (Pandora behaviours, BodySlide, grass, LOD);
- Synthesis patches from the pinned bundle;
- CHT Fill and FinalScan, with 0 English strings left in the Traditional Chinese overlay;
- `verify`.

A failed `go` keeps the mods it already installed and restores only the profile, INIs and
game-root files. The next `go` resumes.

After each step passes:

```powershell
python -B tools/modops.py optimize --profile ModOps-Main --apply --fix-autohdr
python -B tools/modops.py doctor --profile ModOps-Main
python -B tools/modops.py tier-expand --profile ModOps-Main --promote --execute
```

- `optimize --apply --fix-autohdr` tunes the OS and INIs. The Auto HDR write is reversible (HKCU).
- `doctor` checks crash logs, save health and capacity in one report.
- `tier-expand --promote --execute` promotes the verified tier so the next +500 builds on it.
- Stop on any crash `doctor` cannot explain. `restore` returns the last snapshot.

## 6. Checklist per step

- [ ] Save backup written (`go` stops if it fails)
- [ ] `skse-scan` and `loot` pass
- [ ] Conflict Patch and Synthesis outputs regenerated
- [ ] CHT FinalScan reports 0 English strings
- [ ] `doctor` reports no blocking findings
- [ ] Game launches to the main menu and loads a save
