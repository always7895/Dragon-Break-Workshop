<p align="center"><img src="tools/launcher/emblem.png" width="260" alt="A broken dragon ring"></p>

# Dragon Break Workshop

Installs, sorts, patches, translates (Traditional Chinese, Taiwan) and tests a mod list for Steam Skyrim Special Edition **1.7.104** in a portable Mod Organizer 2 (MO2). Live-verified tiers: 1000, 1500.

![The window: the ring shows the state, three words are the menu](docs/window.jpg)

## Every day

1. When the tray message asks for downloads, open the page and click the listed files.
2. Wait for the tray message that the game can be played from MO2.
3. Open MO2 and run **SKSE**.

Everything between is automatic. The service starts with Windows, checks every five minutes, installs new files, tests the game while the PC is idle and repeats a run that a restart cut short. Close MO2 when you stop playing: a test needs it closed. While you play, the service unloads local AI models from the graphics card; it never kills a program that refuses.

## First installation

1. **Open `DragonBreak.exe`** in the downloaded zip. It moves to its own folder in your user profile and puts a shortcut on the desktop and in the Start menu; the download can go afterwards. If Windows shows a blue warning, choose *More info*, then *Run anyway*: the program is not signed.
2. **Start:** click **Install and test** (安裝並測試). Before anything is downloaded, the program says which list and texture size this PC gets, or why the PC cannot run it.
3. **Answer three things while you are there:** *Yes* in the one Windows permission window, your sign-in in the Steam window, and the listed files on the Nexus page (a free account is enough). A small base list, about 12 files, is installed and tested first, so you can play the same evening; the list then grows in the background with every file you click. Steam, the game, the Windows components, folders, page file and graphics settings are handled for you.

| List | RAM | Graphics memory | Free disk |
|---|---|---|---|
| 1500 | 32 GB | 10 GB | 220 GB |
| 1000 | 16 GB | 6 GB | 150 GB |
| Small base list | 8 GB | any DirectX 11 card | 45 GB |

Add 20 GB when the game is not installed yet. Windows 10 (1809 or newer) or 11 on an Intel or AMD processor; Mod Organizer 2 cannot start Skyrim on ARM. Mods go to the largest fast internal drive. You must own Skyrim Special Edition on Steam. If Steam delivers a version other than 1.7.104, the program opens the Steam console and you paste one prepared line per part.

The toolkit never clicks a Nexus download itself; the site forbids that. Every file is checked against its hash before it is installed.

## Updates and removal

A newer release installs itself while nothing runs. Its hash is checked, it must start before the old one is replaced, and the old one comes back when the new window does not appear. Your settings stay in place, and your mod list is kept beside Mod Organizer 2, where no update writes. The program looks once a day, while you are away. Without network or access to the release page nothing happens.

To remove the program, end it from its tray icon and double-click `uninstall.cmd` in `%LOCALAPPDATA%\Programs\DragonBreak`. It first lists what goes: the program, its settings, its shortcuts and its changes to Windows (Defender exclusions, page file, power plan). Windows asks for permission once at most; without it nothing is removed. Mod Organizer 2, mods, backups and saves stay.

Licences: [LICENSE-THIRD-PARTY.md](LICENSE-THIRD-PARTY.md). What changed: [更新紀錄](docs/CHANGELOG.md).

## Command line

```powershell
python -B tools/modops.py go --profile ModOps-Main --size 1500
python -B tools/modops.py restore --snapshot "D:\path\to\snapshot-folder"
```

`go --dry-run` only prints the plan. A run that proves the game ends with `VERIFY_PASS`. `restore` puts back the profile, INI, mod and game files from `<backup_dir>/snapshot-*/`; saves are copied to `<backup_dir>/saves-*/` before every launch and are not touched by it.

`DragonBreak.exe --install-service` adds the Startup shortcut and starts the service; it does nothing but say so when `service_autostart` is `false`. `DragonBreak.exe --service` runs it by hand. It reads a `request` file in `service.queue` (default `%LOCALAPPDATA%\DragonBreak\runner`), writes `run-<stamp>.log`, `run-<stamp>.exit` and `runner.log` there, and ends when it finds a `stop` file. All settings: `config/local-settings.example.json`.

## Controls

Change these in the mod's MCM or, for the last seven, in its INI file.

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

## Limits

- Sizes that the size list marks as untested have no live proof yet.
- If another window takes the focus during a test, the run tries to get it back three times and then stops as `UNVERIFIED`.

More: [AI models](docs/MODELS.md), [scaling to 4,000 mods](docs/SCALE-4000-GUIDE.md). Tests: `python -B tests/run_parallel.py`.
