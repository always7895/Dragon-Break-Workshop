<p align="center"><img src="tools/launcher/emblem.png" width="260" alt="A broken dragon ring"></p>

# Dragon Break Workshop / 龍破工坊

Installs, sorts, patches, translates (Traditional Chinese, Taiwan) and tests a mod list for Steam Skyrim Special Edition **1.7.104** in a portable Mod Organizer 2 (MO2). Live-verified tiers: 1000, 1500.

按一次，自動為 Steam 版 Skyrim Special Edition **1.7.104** 在可攜式 Mod Organizer 2（MO2）內安裝、排序、修補衝突、繁體中文化並實機測試整套模組清單；完成後只要開 MO2 執行 **SKSE** 即可遊玩。

![The window: the ring shows the state, three words are the menu](docs/window.jpg)

## Every day / 日常使用

1. When the tray message asks for downloads, open the page and click the listed files.
2. Wait for the tray message that the game can be played from MO2.
3. Open MO2 and run **SKSE**.

系統常駐背景服務會隨 Windows 啟動、每 5 分鐘檢查狀態，在電腦閒置時自動安裝新檔、執行遊戲驗證與接續中斷的任務。遊玩結束後請關閉 MO2 以利後續自動測試；遊玩期間服務會自動釋放本機 AI 模型佔用的顯示記憶體，且絕不強制結束拒絕卸載的程式。

Everything between is automatic. The service starts with Windows, checks every five minutes, installs new files, tests the game while the PC is idle and repeats a run that a restart cut short. Close MO2 when you stop playing: a test needs it closed. While you play, the service unloads local AI models from the graphics card; it never kills a program that refuses.

## First installation / 首次安裝

1. **Open `DragonBreak.exe`** in the downloaded zip. It moves to its own folder in your user profile and puts a shortcut on the desktop and in the Start menu; the download can go afterwards. If Windows shows a blue warning, choose *More info*, then *Run anyway*: the program is not signed.
2. **Start:** click **Install and test** (安裝並測試). Before anything is downloaded, the program says which list and texture size this PC gets, or why the PC cannot run it.
3. **Answer three things while you are there:** *Yes* in the one Windows permission window, your sign-in in the Steam window, and the listed files on the Nexus page (a free account is enough). A small base list, about 12 files, is installed and tested first, so you can play the same evening; the list then grows in the background with every file you click. Steam, the game, the Windows components, folders, page file and graphics settings are handled for you.

從下載的壓縮包打開 `DragonBreak.exe` 後，程式會自動搬至使用者目錄並建立桌面與開始功能表捷徑（若出現 Windows SmartScreen 藍色警告，點「其他資訊 → 仍要執行」即可），按下 **安裝並測試** 就會自動完成 Steam、遊戲元件、可攜式 MO2、排序與測試。過程中僅需你親自處理三件事：一次 Windows 權限「是」、登入 Steam 帳號，以及在 Nexus 網頁點擊免費下載（先裝 12 個基本清單測試通過當晚就能玩，之後再隨點擊在背景擴充；程式絕不自動點擊 Nexus 網頁，每個檔案皆先經 SHA-256 校驗與 Windows Defender 掃描）。需 Windows 10（1809 以上）或 11 的 Intel／AMD 電腦（MO2 不支援 ARM），尚未安裝遊戲請額外預留 20 GB；若 Steam 下載到非 1.7.104 版本，程式會開啟 Steam 主控台並備妥指令供貼上還原。

| List / 規模 | RAM / 記憶體 | Graphics memory / 顯示記憶體 | Free disk / 可用空間 |
|---|---|---|---|
| 1500 | 32 GB | 10 GB | 220 GB |
| 1000 | 16 GB | 6 GB | 150 GB |
| Small base list / 基本清單 | 8 GB | any DirectX 11 card / 任一 DX11 顯示卡 | 45 GB |

Add 20 GB when the game is not installed yet. Windows 10 (1809 or newer) or 11 on an Intel or AMD processor; Mod Organizer 2 cannot start Skyrim on ARM. Mods go to the largest fast internal drive. You must own Skyrim Special Edition on Steam. If Steam delivers a version other than 1.7.104, the program opens the Steam console and you paste one prepared line per part.

The toolkit never clicks a Nexus download itself; the site forbids that. Every file is checked against its hash before it is installed.

## Updates and removal / 自動更新與移除

A newer release installs itself while nothing runs. Its hash is checked, it must start before the old one is replaced, and the old one comes back when the new window does not appear. Your settings stay in place, and your mod list is kept beside Mod Organizer 2, where no update writes. The program looks once a day, while you are away. Without network or access to the release page nothing happens.

To remove the program, end it from its tray icon and double-click `uninstall.cmd` in `%LOCALAPPDATA%\Programs\DragonBreak`. It first lists what goes: the program, its settings, its shortcuts and its changes to Windows (Defender exclusions, page file, power plan). Windows asks for permission once at most; without it nothing is removed. Mod Organizer 2, mods, backups and saves stay.

新版會在閒置時自動驗證雜湊、試跑並無縫替換，啟動失敗則自動退回舊版且保留個人設定與模組清單。移除時請先從系統匣結束程式，再雙擊 `%LOCALAPPDATA%\Programs\DragonBreak\uninstall.cmd`，改過的 Windows 設定會一併還原，MO2、模組、備份與存檔全部保留。

Licence / 授權：[LICENSE](LICENSE) (GPL-3.0-or-later) and [LICENSE-THIRD-PARTY.md](LICENSE-THIRD-PARTY.md). What changed / 更新紀錄：[docs/CHANGELOG.md](docs/CHANGELOG.md).

## Command line / 命令列

```powershell
python -B tools/modops.py go --profile ModOps-Main --size 1500
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

`go --dry-run` only prints the plan. A run that proves the game ends with `VERIFY_PASS`. `restore` puts back the profile, INI, mod and game files from `<backup_dir>/snapshot-*/`; saves are copied to `<backup_dir>/saves-*/` before every launch and are not touched by it.

`DragonBreak.exe --install-service` adds the Startup shortcut and starts the service; it does nothing but say so when `service_autostart` is `false`. `DragonBreak.exe --service` runs it by hand. It reads a `request` file in `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`), writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log` there, and ends when it finds a `stop` file. All settings: `config/local-settings.example.json`.

常用指令：`go --dry-run` 僅預覽計畫；`restore` 可從快照還原設定檔、INI、模組與遊戲檔（存檔每次啟動前另行備份於 `saves-*`，不受還原影響）；所有設定選項見 `config/local-settings.example.json`。

## Controls

Change these in the mod's MCM or in its INI / TOML config file (see `config/hotkey-defaults-v2.json`；可於各模組的 MCM 或對應 INI／TOML 設定檔修改).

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

Unchanged mod defaults: Swift Potion magicka (Numpad .), TDM lock-on (middle mouse), Compare Equipment (V), JunkIt (M, N, B), Animation Replacer UI (Shift+O), Immersive Equipment Displays (Backspace).

## Limits / 限制

- Sizes that the size list marks as untested have no live proof yet.（清單標記未驗證的規模尚未有實機驗證紀錄。）
- If another window takes the focus during a test, the run tries to get it back three times and then stops as `UNVERIFIED`.（測試途中若其他視窗搶走焦點，最多嘗試切回 3 次，失敗即標為 `UNVERIFIED`。）

More / 更多文件：[AI models / AI 模型設定](docs/MODELS.md), [scaling to 4,000 mods / 擴充至 4,000 模組指南](docs/SCALE-4000-GUIDE.md). Tests / 測試：`python -B tests/run_parallel.py`.
