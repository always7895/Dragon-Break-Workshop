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

**單次遊戲啟動驗證：** 預設 `go` 現在只啟動 Skyrim 一次，依序確認目前 SKSE 主選單載入（不是六分鐘獨立 soak）、以 QA 專用 COC On Load 進入 Riverwood、步行及閒置，最後關閉遊戲並還原 QA 設定；只有啟動、世界與清理都通過的 `VERIFY_PASS` 才清除過期資料，結果寫入 `modops-verify.json`。`--no-world-qa` 僅執行一次乾淨設定的啟動檢查；`--play` 僅啟動一次正式遊戲並持續附掛安全焦點守護與遊戲視窗 IME 控制直到關閉，不會進行 QA COC、步行或自動清理。System One 預設關閉，只有 `--world-review` 明確啟用；獨立 soak 仍可作為故障診斷單獨執行。

## 自動驗證服務

**預設自動啟動，完全不需人工，也不需系統管理員權限或 UAC。** go 只寫入
使用者可寫的 MO2、遊戲與存檔資料夾，所以 DragonBreak.exe 以一般權限執行。
任何一次啟動 DragonBreak.exe（UI、--service，或無視窗的
`DragonBreak.exe --install-service`）都會自動為目前 Windows 使用者建立
**DragonBreak Verification Service** 登入工作；往後每次該使用者登入 Windows，
排程工作自動啟動內建的 DragonBreak.exe --service。當 UI 開啟且
服務的獨立 Mutex 尚未被持有，UI 也會透過 schtasks /Run 啟動工作。
服務不依附 UI 行程，因此關閉 UI 不會終止服務。
工作排程器把動作放在禁止脫離的 Windows job 中，而 MO2 需要脫離 job 才能啟動工具；
因此排程器啟動的 --service 會經由 Explorer 開啟捷徑，以 --service-detached 重新啟動自己，
確認新行程持有服務 Mutex 後才結束（最多重試 12 次，失敗則原地執行並在 runner.log 註明）。
go 直接以 python.exe 執行，不經過會加上另一個 job 的 py.exe。

登入工作從暫存 XML 註冊：使用者 LogonTrigger、LeastPrivilege 一般權限（不是提權途徑）、
InteractiveToken（不儲存密碼）、IgnoreNew 重複執行政策、
ExecutionTimeLimit PT0S（**沒有 72 小時執行上限**）、
電池供電允許啟動與繼續執行，失敗時每 1 分鐘重新啟動（最多 3 次），
並使用目前 DragonBreak.exe 的絕對路徑及其所在資料夾作為工作目錄。
日後啟動若發現工作遺失或路徑、設定不相符，會自動重新註冊，
不需要點選修復或手動建立工作；若排程器回報權限或未知錯誤，
顯示原因，不會刪除既有工作。

在「設定」中，**登入 Windows 時自動啟動驗證服務** 預設勾選。
取消勾選時刪除登入工作，並將 service_autostart: false 保存在未追蹤的
config/local-settings.json；之後啟動不會再自動註冊或執行該工作。
重新勾選會建立工作並儲存 true。只有已確認的工作狀態才會執行刪除；
查詢失敗時保留現狀並顯示原因。

排程工作建立後，同一位 Windows 使用者可直接從**不需提權**的命令提示字元啟動，
不會再跳出 UAC：

    schtasks /Run /TN "DragonBreak Verification Service"

工作列通知區提供 **開啟 / 停止服務 / 結束 / 強制停止本次驗證**；
--service 預設不顯示主視窗。強制停止可能留下未回滾的快照，
必須查閱當次日誌。程式仍保留手動 **自動驗證** 控制，
供故障排除使用；同一佇列只能有一個持有獨佔鎖的監看者。

控制端仍只需要在 D:\t\runner\request 建立請求；既有
D:\t\runner 的 request、stop、service.lock、runner.log、
run-<stamp>.log、run-<stamp>.exit 格式保持不變。服務在
D:\t\verify-wt 執行
python -B -u tools\modops.py go --profile ModOps-Main --wait-seconds 900；
路徑與等待設定可在 config/local-settings.json 的 service 區塊覆寫：
queue、worktree、profile、wait_seconds。停用訊號 stop 會在本次驗證完成後
停止監看；如檢查到舊 go-runner.ps1 行程，內建服務會避免同時消費佇列。
既有日誌鎖住或 .exit 無法寫入時會保留請求與完成狀態，稍後重試。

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
Requirement-audit budgets default to 400 calls / 600 seconds (local-settings overrides); the time limit is checked between Nexus calls, so one retrying call can overrun it by about 10 minutes.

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
