<p align="center"><img src="tools/launcher/emblem.png" width="260" alt="A broken dragon ring"></p>

# Dragon Break Workshop / 龍破工坊

Installs, sorts, patches, translates (Traditional Chinese, Taiwan) and tests a mod list for Steam Skyrim Special Edition **1.7.104** in a portable Mod Organizer 2 (MO2). Live-verified tiers: 1000, 1500.

按一次，自動為 Steam 版 Skyrim Special Edition **1.7.104** 在可攜式 MO2 內安裝、排序、修補衝突、繁體中文化並實機測試；完成後開 MO2 執行 **SKSE** 即可遊玩。

![The window: the ring shows the state, three words are the menu](docs/window.jpg)

## Every day / 日常使用

1. When the tray message asks for downloads, open the page and click the listed files.
2. Wait for the tray message that the game can be played from MO2.
3. Open MO2 and run **SKSE**.

The background service starts with Windows, checks every five minutes, installs new files, tests while idle, and resumes interrupted runs. Close MO2 when done playing so tests can run. While playing, it unloads local AI models from VRAM without force-killing programs that refuse.

背景服務隨 Windows 啟動、每 5 分鐘檢查一次，閒置時自動安裝、驗證與接續中斷任務。遊玩後請關閉 MO2 以便自動測試；遊玩時會自動釋放本機 AI 佔用的顯示記憶體，絕不強制結束拒絕卸載的程式。

## First installation / 首次安裝

1. **Open `DragonBreak.exe`** from the zip; it moves itself into your user profile with Desktop/Start shortcuts (SmartScreen blue warning: *More info* -> *Run anyway*).
2. **Start:** click **Install and test** (安裝並測試). It reports which tier and texture size fit this PC before downloading.
3. **Three owner actions:** Windows UAC *Yes*, Steam sign-in, and clicking listed Nexus files (free account works). A 14-entry base list installs and verifies first so you can play the same evening; the list grows in the background as you click files. Steam, game 1.7.104 (with Steam console downgrade commands if needed), prerequisites, page file, and graphics tuning are automated.

打開壓縮包內的 `DragonBreak.exe`（若遇 SmartScreen 點「其他資訊 → 仍要執行」），按 **安裝並測試** 即可自動完成環境、可攜式 MO2、排序與驗證；僅需親自同意一次 Windows 權限、登入 Steam 並在 Nexus 網頁點擊免費下載（先裝 14 個基本清單通過當晚即可遊玩，後續背景擴充；程式絕不自動點擊 Nexus，下載皆經 SHA-256 校驗與 Windows Defender 掃描）。

| List / 規模 | RAM / 記憶體 | Graphics memory / 顯示記憶體 | Free disk / 可用空間 |
|---|---|---|---|
| 1500 | 32 GB | 10 GB | 220 GB |
| 1000 | 16 GB | 6 GB | 150 GB |
| Small base list / 基本清單 | 8 GB | any DirectX 11 card / 任一 DX11 顯示卡 | 45 GB |

Requires Windows 10 (1809+) or 11 on Intel/AMD (MO2 does not support ARM), Steam Skyrim SE (+20 GB if not installed yet). Never clicks Nexus downloads automatically; every file is hash-verified before install.

需 Windows 10（1809+）或 11 之 Intel／AMD 電腦（MO2 不支援 ARM），尚未安裝遊戲請額外預留 20 GB；若 Steam 載到非 1.7.104 版本，程式會開啟 Steam 主控台並備妥還原指令。

## Updates and removal / 自動更新與移除

Idle self-updates verify SHA-256, trial-launch the new binary before replacing, roll back automatically on startup failure, and keep settings/modlists untouched. To remove: exit from the tray and double-click `%LOCALAPPDATA%\Programs\DragonBreak\uninstall.cmd` (restores Windows tweaks; keeps MO2, mods, backups, and saves).

閒置時自動驗證雜湊、試跑並替換新版，啟動失敗即退回舊版並保留設定與模組。移除時先從系統匣結束程式，再雙擊 `%LOCALAPPDATA%\Programs\DragonBreak\uninstall.cmd`（還原 Windows 設定，保留 MO2、模組、備份與存檔）。

Licence / 授權：[LICENSE](LICENSE) (GPL-3.0-or-later) and [LICENSE-THIRD-PARTY.md](LICENSE-THIRD-PARTY.md). Changelog / 更新紀錄：[docs/CHANGELOG.md](docs/CHANGELOG.md).

## Command line / 命令列

```powershell
python -B tools/modops.py go --profile ModOps-Main --size 1500
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

`go --dry-run` prints the plan only. Verified runs end with `VERIFY_PASS`. `restore` restores profile/INI/mod/game files from `<backup_dir>/snapshot-*/`; pre-launch saves in `<backup_dir>/saves-*/` are untouched.

`DragonBreak.exe --install-service` registers/starts the service (skips when `service_autostart` is `false`). `DragonBreak.exe --service` runs manually, reading `request` in `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`), writing `run-<stamp>.log`, `run-<stamp>.exit`, and `runner.log`, and stopping on `stop`. All keys: `config/local-settings.example.json`.

常用指令：`go --dry-run` 預覽計畫；`restore` 還原快照（不動每次啟動前另備份的 `saves-*`）；完整設定見 `config/local-settings.example.json`。

## Controls

Edit in MCM or INI/TOML (see `config/hotkey-defaults-v2.json`；可於 MCM 或對應 INI／TOML 修改).

| Feature | Key | Scan code |
|---|---|---|
| Photo Mode: open photo mode | F7 | 65 |
| Photo Mode: open gallery | F8 | 66 |
| Photo Mode: take photo | Numpad 0 | 82 |
| Follower Stats: open window | F6 | 64 |
| True Directional Movement: switch target left | Numpad 4 | 75 |
| True Directional Movement: switch target right | Numpad 6 | 77 |
| True Directional Movement: lock behind target | Numpad 8 | 72 |
| BFCO: power attack | Numpad 1 | 79 |
| BFCO: combo power attack | Numpad 3 | 81 |
| TK Dodge RE: dodge | G | 34 |
| Wheeler: open wheel | H | 35 |
| Wheeler: edit hints | U | 22 |
| Swift Potion: health | Numpad 7 | 71 |
| Swift Potion: stamina | Numpad - | 74 |
| No Follower Attack Collision: toggle | Home | 199 |
| Toggle Compass Hotkey | K | 37 |
| Wheeler: ammo wheel | B | 48 |
| Dialogue More NPC Info, in dialogue | L | 38 |

Unchanged defaults: Swift Potion magicka (Numpad .), TDM lock-on (middle mouse), Compare Equipment (V), JunkIt (M, N, B), Animation Replacer UI (Shift+O), Immersive Equipment Displays (Backspace).

## Limits / 限制

- Untested sizes have no live proof yet.（未驗證規模尚無實機驗證紀錄。）
- If another window steals focus during QA, recovery tries three times then stops as `UNVERIFIED`.（測試途中若焦點被搶走，最多切回 3 次，失敗標為 `UNVERIFIED`。）

More / 更多：[AI models](docs/MODELS.md), [scaling to 4,000 mods](docs/SCALE-4000-GUIDE.md). Tests / 測試：`python -B tests/run_parallel.py`.
