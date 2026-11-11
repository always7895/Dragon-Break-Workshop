# Dragon Break Workshop
(formerly Skyrim-ModOps; the CLI is still tools/modops.py)

A Python standard-library toolkit installs the **1,057-entry** catalogue into portable Mod Organizer 2 (MO2).
It verifies archive identities, builds a deterministic profile, generates compatible outputs and checks startup.
Nexus website downloads always require the owner's clicks; passing offline tests does not prove CTD-free gameplay.

## Setup

- Windows, Python 3.12+, Skyrim SE **1.7.104**, compatible SKSE and portable MO2 are required.
- Copy `config/local-settings.example.json` to the untracked `config/local-settings.json`.
  Set `game_root` (containing `SkyrimSE.exe`), `mo2_root`, `backup_dir`, and paths as needed.
- The default quick-start profile is **ModOps-Main**. Direct CLI commands generally require `--profile`.
- Portable 7-Zip and Pandora use pinned releases and hashes. If SKSE root files are absent,
  obtain the official archive manually and set `MODOPS_SKSE_ARCHIVE` and `MODOPS_SKSE_SHA256`.
- Run from a normal Windows terminal or Explorer. A restrictive agent job can prevent MO2 child launches.
- The catalogue is `config/modlist-catalog.json`; FOMOD preferences are in `config/modops-rules.json`.

## Quick start

```powershell
python -B tools/modops.py go --profile ModOps-Main --dry-run
.\go.cmd
```

`go.cmd` builds **DragonBreak.exe** if missing/outdated, then opens its Nordic-style UI.
Click **Start** to run `go`; configure profile, MO2, game Data, backups and language in Settings.
The UI saves `logs/go-*.log`, tracks stages and requests owner-only Nexus download clicks.
Use `go.cmd --console` for the original elevated Python console; saves are backed up before launches.

## 自動驗證服務

在 Dragon Break Workshop 按 **自動驗證** 即開始監看佇列；再次按下可停止監看。
工作列通知區提供 **開啟 / 停止服務 / 結束 / 強制停止本次驗證**；
`DragonBreak.exe --service` 不顯示主視窗，按「開啟」才顯示。
驗證時關閉視窗僅隱藏；按「結束」預設 **結束於本次執行完成後**，
不會中斷 `go`。只有另行按「強制停止本次驗證」並再次確認，
才以 `taskkill /T /F` 終止程序樹；此操作無法回滾未完成的安裝或設定變更，
必須檢查 `runner.log`、當次 `run-*.log` 的 `[snapshot]` 記錄並視情況還原快照。
手動「開始」與佇列驗證共用程序內執行鎖；服務也持有
`service.lock` 跨工作階段的獨佔檔案鎖，檢查舊 `go-runner.ps1` 程序，
並原子改名 `request` 為 `request.<pid>` 後才啟動，避免重複消費。
若佇列日誌暫時鎖住或 `.exit` 無法寫入，保留請求／完成狀態並重試，
而非默默遺失。

預設監看 `D:\t\runner\request`（由控制端建立），並在
`D:\t\verify-wt` 執行 `python -B -u tools\modops.py go --profile ModOps-Main --wait-seconds 900`。
路徑、設定檔及等待秒數可在未追蹤的 `config/local-settings.json` 使用
`"service": {"queue": "...", "worktree": "...", "profile": "ModOps-Main", "wait_seconds": 900}`
調整。輸出保留在佇列資料夾的 `runner.log`、`run-<stamp>.log`
及 `run-<stamp>.exit`；控制端建立 `stop` 檔時，服務會在本次執行完成後停止。
原來的 `D:\t\runner\start-runner.cmd` / `go-runner.ps1` 保留作為備援，
請勿讓舊 runner 與新服務同時監看同一佇列。

在「設定」勾選 **登入 Windows 時自動啟動驗證服務** 才會為目前使用者建立
`DragonBreak Verification Service` 登入工作（最高權限、互動式登入、不儲存密碼）。
取消勾選會刪除該工作；設定視窗以非同步、唯讀的 `schtasks /Query /XML`
檢查工作命令是否與目前 `DragonBreak.exe` 路徑相符；路徑改變時顯示
**需要重新註冊**，按儲存才由使用者明確重新建立，不會在讀取時自行註冊。

## Modlist size

Sizes run from **1,000** (the 1,057-entry legacy baseline) to **10,000**, in 500-mod units.
Choose an available size in Settings or use `go --size N` to resize; omitting `--size` retains the profile's `modops-size.json` size.
Non-`go` commands cannot change it; downsizing with affected saves requires explicit `--allow-save-loss`.
`python -B tools/modops.py plan --sizes-json` lists built tiers without opening MO2.
`grow --add FILE` fills the current tier, then assigns 500-mod tiers; existing rows stay at 1,000.
Smaller sizes disable higher-tier mods without removing their folders or Nexus archives.
Engine limits stay fixed: 254 full (10 reserved) and 4,096 light (296 reserved, effective 3,800).

## Add mods by URL

Paste Skyrim SE Nexus or GitHub URLs into **加入模組 / Add mods** in Dragon Break Workshop.
Screen in CLI: `python -B tools/modops.py add URL [URL ...] --profile ModOps-Main`.
Review every candidate in `<profile>/modops-add-report.json`: each main mod, required mod, and translation has its own verdict, exact file ID, tier and checkbox.
Apply only owner-ticked rows: `python -B tools/modops.py add --apply --profile ModOps-Main --from-report <profile>/modops-add-report.json --select "<URL>#<file_id>" [--select "<URL>#<file_id>" ...]`.
A reviewed REVIEW row additionally requires `--include-review`; no unselected child or translation is added and no live Nexus data is re-queried when applying.
The report is tied to the original catalogue SHA256 and chosen profile size: a changed catalogue, file ID or profile size requires another Check.
Missing metadata, unverified FOMOD selections, DLL runtime evidence, conflicting overhauls and fixed plugin-capacity limits produce explicit REVIEW/REJECT reasons.
Translation candidates are separate catalogue entries rather than silently editing the parent's `cht`/`cht_fileid` fields, because each has a distinct approved Nexus file, version evidence and an independent owner checkbox; confirmed translations remain compatible with the existing `Translation` category.
After approved additions, the owner starts the normal `go`; all Nexus website download clicks remain manual.

## Go stages, in execution order

1. `tools` — validate runtime; provide verified 7-Zip/Pandora.
2. `plan` — read hardware, catalogue and install plan.
3. `disk-preflight` — estimate required capacity.
4. `acquire` — verify sources; create the manual Nexus click page.
5. `install` — stage archives and repair installed payloads.
6. `sort` — construct profile and fallback ordering.
7. `capacity` — measure full/light plugin budget; safely flag eligible ESPs.
8. `tune` — apply supported INIs, display settings and MCM presets.
9. `skse-scan` — check SKSE DLL evidence.
10. `loot` — sort through the pinned LOOT under MO2.
11. `conflicts` — apply declared fixes when configured.
12. `generate` — Pandora/other declared generators.
13. `grass` — inspect or build configured grass cache.
14. `localize` — enable existing CHT overlays.
15. `cht` — build dictionary-backed CHT fill.
16. `synthesis` — optional pinned Synthesis patchers.
17. `xedit-check` — optional native generated-plugin validation.
18. `baseline` — verify required stability components.
19. `soak` — main-menu startup and bounded DLL-dialog isolation.
20. `launch` — in-world QA (unless disabled), then final MO2/SKSE boot.

Following a successful final boot, `go` prunes unused folders/old backups and eligible archives.
The detailed run logs may repeat LOOT, capacity or grass checks when generated inputs change.

## Commands

Use `python -B tools/modops.py <command> --help` for all options.

| Command | Purpose |
| --- | --- |
| `go` | Install, repair and QA the entire selected profile (`--dry-run` previews stages). |
| `update` | Compare installed versions; `--apply` snapshots and updates. |
| `conflicts` | Inspect overrides, masters and record conflicts; `--fix` applies declared repairs. |
| `xedit-check` | Native check for one generated plugin; requires `--plugin`. |
| `baseline` | Check mandatory runtime components. |
| `capacity` | Measure full/light plugins; `--fix` safely flags eligible ESPs. |
| `compat` | Report installed version, DLL and payload compatibility; optional `--fix`. |
| `grass` | Inspect grass-cache evidence; `--execute` generates. |
| `loot` | Sort via MO2/LOOT; `--no-provision` avoids downloading LOOT. |
| `preflight` | Report disk, memory, VRAM and pagefile capacity. |
| `skse-scan` | Check plugin DLL headers/runtime logs; optional `--fix`. |
| `soak` | Main-menu QA with optional `--minutes` and disposable `--qa-save`. |
| `tune` | Apply supported runtime settings; `--dry-run` previews. |
| `grow` | Validate and add entries with `--add FILE` (`--dry-run` previews). |
| `plan` | Select 1K/2K/4K file IDs; `--apply` updates catalogue with backup. |
| `restore` | Restore a named `--snapshot DIR`. |
| `tools/modops_translate.py` | Standalone CHT coverage, glossary/dictionary harvest and optional fill. |

`tools/modops_mcm.py` is invoked internally by `go`, not a standalone CLI.
For a 4K plan, use `python -B tools/modops.py plan --profile ModOps-Main --tier 4K`
and inspect `modops-plan.json` before deciding on `--apply`. Applying changes catalogue file IDs;
a later install may need different owner-clicked Nexus archives.

## Manual Nexus download

`go` creates `<MO2 downloads>/modops-nexus-click.html` for missing archives.
The **owner** opens each exact Nexus file link and clicks **Slow Download**.
Do not script or automate the website download. `go` can wait for arrivals and match them
to Nexus public file metadata by MD5; GitHub/direct HTTPS require a verified SHA256.
`--wait-seconds 0` writes the click page and exits when required archives are missing.

## Optional features and qualification (all remain off)

**xEdit:** `xedit.enabled=false`. Test the parsing/isolation contract offline, then qualify
native MO2 loading with clean, broken and unresolved-FormID generated fixtures;
require matching logs, target-only results, auto-close and safe rollback before enabling.

```powershell
python -B -m unittest discover -s tests -p "test_smoke_xedit*.py"
python -B tools/modops.py xedit-check --profile ModOps-Main --plugin "Generated Patch.esp"
```

**SkyLink:** `qa_tools.skylink.enabled=false`. The owner must manually obtain the Nexus archive,
then supply its exact archive name, archive SHA256 and plugin DLL SHA256 in the catalogue.
Verify the runtime header and a QA-only DLL load; never enable it permanently in the profile.

```powershell
python -B -m unittest discover -s tests -p "test_smoke_worldqa.py"
python -B tools/modops.py skse-scan --profile ModOps-Main
.\go.cmd
```

**Synthesis:** `synthesis.enabled=false` with no patchers. Supply a fully pinned CLI/pipeline,
settings hashes, explicit outputs and a reviewed patcher map. Test the locked bundle
offline, then verify generated outputs and plugin-order evidence in a controlled native run.

```powershell
python -B -m unittest discover -s tests -p "test_smoke_synthesis*.py"
python -B -m unittest discover -s tests -p "test_synthesis_install.py"
.\go.cmd
```

The xEdit and `go.cmd` commands above are **live qualification commands**, not offline checks.
Keep all three switches off until the controller approves native qualification.
The current catalogue enables grass precache and the advisory `world_qa.advisor`;
`--no-world-review` overrides the advisor, and `--no-world-qa` skips in-world QA.

## Catalogue entries and compatibility patches

Entries have `name`, `kind` (`nexus`, `github`, `local`, `translation` or `generated`),
`enabled`, `priority` and `plugins`; downloaded entries pin `modid`/`fileid` or verified sources.
Optional fields include `requires`, `patch_for`, `after`, `variants` and runtime constraints.
At the catalogue root, `patches` may declare known compatibility archives:

```json
{
  "patches": [{
    "requires-all": ["Mod A", "Mod B"],
    "patch": {
      "name": "A+B Patch", "kind": "nexus",
      "modid": 123, "fileid": 456, "archive": "A+B-Patch.7z",
      "version": "1.0", "plugins": ["ABPatch.esp"],
      "after": ["Mod A", "Mod B"]
    }
  }]
}
```

Only list real, verified file IDs in a production catalogue. The current root `patches` list is empty.

## Outputs and troubleshooting

- `<MO2>/profiles/ModOps-Main/`: `modlist.txt`, `plugins.txt`, `loadorder.txt`,
  snapshots/receipts and `modops-*.json` status reports.
- Key reports: `modops-plan.json`, `modops-capacity.json`, `modops-loot.json`,
  `modops-compat.json`, `modops-baseline.json`, `modops-soak.json` and `modops-world.json`.
- CHT: `modops-translate/`, generated `ModOps - CHT Fill` mod and priority evidence.
  In-world QA: `modops-worldqa/` (window screenshots and bounded evidence).
- Missing Nexus files: open the generated click page and complete owner-only downloads.
  Incomplete payloads appear in `modops-compat.json`; rerunning `go` can repair arrivals.
- Plugin overflow: inspect `modops-capacity.json`; do not blindly light-flag masters.
- Soak status **PASS** means the startup probe completed; **BOOTED** means startup was observed
  but console/gameplay verification was not. Neither alone proves in-world stability.
- DLL or CTD: read `modops-skse-scan.json`, `modops-soak.json`, Crash Logger and
  `modops-world.json`; `UNVERIFIED` is not a CTD-free verdict.
- Failed install: use the snapshot recorded by the run and `restore --snapshot DIR`.
  Never assume a missing save backup was completed.

## Offline readiness and capacity

- Live `go` gates the **unflagged** full-plugin count before acquisition: 254 hard slots
  minus 10 reserved = 244 effective. The estimate is 240 full / 287 light;
  installed TES4 headers and generated outputs require separate post-install checks.
- For the RTX 5090, `plan --tier 4K` previews **63 file-ID swaps only**. They are
  **not applied**: the controller preserved the 671 already-downloaded catalogue files.

Remaining gaps:
- 132 local FOMOD manifests were found; 121 archives contain option groups without
  explicit owner-approved choices in `config/modops-rules.json`.
- 16 CHT Nexus mod IDs still lack verified translation archives/file IDs.
- xEdit, SkyLink and Synthesis stay disabled pending native qualification.
- MO2 Bridge is not cut over; profile writes remain direct until native safety tests pass.
  The dated detailed audit was moved to the task scratchpad, not retained in this repo.

## References

- [Localization pipeline](docs/LOCALIZATION.md)
- [Download/source rules](docs/MOD-SOURCE-POLICY.md)
- [Agent guide](AGENTS.md)
- [Nexus help](https://help.nexusmods.com/)
