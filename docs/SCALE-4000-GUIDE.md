# Scale guide: 0 to 4,000 mods

From a clean Skyrim SE 1.7.104 install to a 4,000-mod profile. Owner-only: Nexus sign-in, CAPTCHA and the Nexus download click (Nexus ToS section 11).

## 1. Agents (no paid API keys)

```powershell
python -B tools/modops.py models --auto-detect
python -B tools/modops.py models --use-backend agy   # or claude-cli, omp, codex-cli, pi, provider:<id>
```

Billing `OAUTH_SUBSCRIPTION` covers `claude-cli`, `agy`, `omp` and `codex-cli`. `_safe_environment` passes no `*_API_KEY` to agent subprocesses. Paid providers need `allow_paid` plus `MODOPS_ALLOW_PAID_API=1`; otherwise `--use-backend` refuses with `PAID_API_DUAL_GATE_BLOCKED`.

## 2. Sources

Tier 1: GitHub, GitLab, Codeberg, SourceForge, ModDB, Hugging Face, CurseForge CDN, Google Drive (direct HTTPS, SHA-256 pinned). Tier 2: Nexus GraphQL metadata only. Tier 3: owner clicks on `modops-nexus-click*.html`, used only when no tier 1 source exists.

## 3. Curate

```powershell
python -B tools/modops.py tier-expand --profile ModOps-Main --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply
```

Waves share one metadata cache, so a rerun resumes. On Nexus 429 the run saves progress, writes the click page and stops.

## 4. Harvest

Click the links, leave archives in `%USERPROFILE%\Downloads`. The next `go` matches each by Nexus MD5 or recorded hash and copies it to `MO2\downloads` and `DBW-Cache`.

## 5. Grow +500 at a time

`1500 -> 2000 -> 2500 -> 3000 -> 3500 -> 4000`:

```powershell
python -B tools/modops.py go --profile ModOps-Main --size 2000
```

`go` backs up saves and snapshots first, then runs `skse-scan`, `loot`, a Conflict Patch per conflict, generators (Pandora, BodySlide, grass, LOD), Synthesis, CHT Fill and FinalScan, and `verify`. A failed `go` keeps installed mods and the next `go` resumes. After each step passes:

```powershell
python -B tools/modops.py optimize --profile ModOps-Main --apply --fix-autohdr
python -B tools/modops.py doctor --profile ModOps-Main
python -B tools/modops.py tier-expand --profile ModOps-Main --promote --execute
```

Stop on any crash `doctor` cannot explain; `restore` returns the last snapshot.
