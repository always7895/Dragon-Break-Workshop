# Skyrim-ModOps Minimal (runtime 1.7.104)

One Python standard-library command takes a verified mod catalogue to a running Skyrim session in the existing portable Mod Organizer 2. The retained protections are **formal save backups before launches**, **CI smoke tests** and **download hash verification**.

## Setup

Requirements: Windows 11, Python 3.12+, Skyrim 1.7.104, compatible [SKSE](https://skse.silverlock.org/), and portable MO2 at E:\Modding\Skyrim\MO2. Existing owner-created/local mods and Chinese localization overlays are reused rather than downloaded automatically.

Copy config/local-settings.example.json to the untracked config/local-settings.json and supply the game root (the folder containing SkyrimSE.exe), MO2 root, backup directory and optional downloads/tools directories. The equivalent MODOPS_MO2_ROOT, MODOPS_GAME_ROOT, MODOPS_BACKUP_DIR, MODOPS_DOWNLOADS, MODOPS_7Z, MODOPS_PANDORA_EXE and MODOPS_PGPATCHER_EXE environment variables are supported.

Portable 7-Zip **26.06** is pinned to a GitHub release SHA256; Pandora **v5.0.0-beta** is pinned to its GitHub release tag and validated against the publisher's SHA256 asset digest. The corresponding already-installed programs can be used. SKSE is author-distributed: if missing from the game root, obtain its official archive manually and set MODOPS_SKSE_ARCHIVE and MODOPS_SKSE_SHA256 (64 hex characters). Replacement root files are snapshotted first.

## Commands

Double-click `go.cmd` (profile ModOps-Main) or run `go` from a normal terminal. MO2 cannot start tools or the game from a shell inside a Windows job that blocks breakaway, such as an agent shell; `go` stops early with a clear message there.

    python -B tools/modops.py go --profile "Skyrim Minimal" --dry-run
    python -B tools/modops.py go --profile "Skyrim Minimal"
    python -B tools/modops.py conflicts --profile "Skyrim Minimal"
    python -B tools/modops.py conflicts --profile "Skyrim Minimal" --fix
    python -B tools/modops.py capacity --profile "Skyrim Minimal" --fix
    python -B tools/modops.py tune --profile "Skyrim Minimal" --dry-run
    python -B tools/modops.py skse-scan --profile "Skyrim Minimal" --fix
    python -B tools/modops.py compat --profile "Skyrim Minimal"
    python -B tools/modops.py loot --profile "Skyrim Minimal"
    python -B tools/modops.py baseline --profile "Skyrim Minimal"
    python -B tools/modops.py preflight --profile "Skyrim Minimal"
    python -B tools/modops.py grass --profile "Skyrim Minimal"
    python -B tools/modops.py soak --profile "Skyrim Minimal" --minutes 6
    python -B tools/modops.py update --profile "Skyrim Minimal"
    python -B tools/modops.py update --profile "Skyrim Minimal" --apply
    python -B tools/modops.py restore --snapshot "E:\Modding\Skyrim\ModOps-Backups\snapshot-YYYYMMDDTHHMMSSZ-XXXXXX"

The go stages are **tools → plan → disk-preflight → acquire → install → sort → capacity → tune → skse-scan → loot → conflicts → generate → grass → localize → baseline → soak → launch → prune**. Every go prints `[build] commit <sha> clean|dirty` first. Dry-run prints the plan without writes; subsequent runs skip already-installed mod directories. The catalogue is config/modlist-catalog.json. Entries can supply supported_runtimes, min_runtime and max_runtime for explicit runtime filtering.

**Nexus download is always manual.** The program creates one modops-nexus-click.html file in the MO2 downloads folder with exact file links; open it and click each file's **Slow Download** button yourself. No browser download automation is used. The program identifies completed archives by MD5 through the official Nexus metadata API. Add --wait-seconds 0 to exit after writing the click page when some files are missing, then rerun go.

GitHub and direct HTTPS assets may be fetched automatically only with SHA256. Install/update creates a timestamped snapshot; restore puts back the captured profile, game INIs, affected mod directories and SKSE root files. Immediately before every launch, formal My Games saves and MO2-profile saves are copied to a timestamped backup folder.

modlist.txt is written highest priority first, as MO2 expects, so patches and translations win their file conflicts.

## Conflict checks and compatibility patches

After sorting, go runs conflicts. To inspect without changing mod order, run conflicts --profile "Skyrim Minimal": the report is written to MO2/profiles/<profile>/modops-conflicts.json. It lists loose-file overrides and their winning/losing mods, missing plugin masters, master-order errors, and record-level FormID conflicts with the winning/losing plugins. Compressed record payloads are skipped; BSA/BA2 internals, ESL light-index remapping and semantic record merges are outside this minimal scanner. Declared file_winners mismatches are warnings, not fatal.

conflicts --fix takes a timestamped snapshot, applies catalogue after/before priorities, installs declared compatibility patch archives when all prerequisite mods are installed, and runs configured generators. It does not invent patches; the default catalogue patch list is empty. Add rules to config/modlist-catalog.json, for example:

    "patches": [{
      "requires-all": ["Mod A", "Mod B"],
      "patch": {"name": "A+B Compatibility Patch", "kind": "nexus",
                "modid": 123, "fileid": 456, "archive": "Patch.7z",
                "version": "1.0", "plugins": ["Patch.esp"], "after": ["Mod A", "Mod B"]}
    }]

For HTTPS patches use kind "direct" with url and pinned sha256; for GitHub use kind "github" with repo, tag, and exact archive asset. Nexus patches join the manually clicked Nexus file page and are identified by MD5; the program never downloads from the Nexus website.

For headless Synthesis, set synthesis.enabled: true, synthesis.pipeline to an existing PipelineSettings.json, and optionally profile_identifier and output_mod. The run uses official Synthesis.CLI.exe run-pipeline --OutputDirectory --PipelineSettingsPath through MO2 run --arguments. **Upstream packaging limitation:** [Synthesis 0.36.6](https://github.com/Mutagen-Modding/Synthesis/releases/tag/0.36.6) publishes GUI Synthesis.zip but no separate CLI. Compile Synthesis.Bethesda.CLI from official release-tagged source and set MODOPS_SYNTHESIS_CLI; the tool checks .NET 10 SDK and runtime and never substitutes GUI for CLI. Automatic CLI provisioning is not available from the current upstream release assets.

For identified dirty plugins, add names under dirty_plugins. The tool finds SSEEdit64.exe or SSEEdit.exe under MO2/tools/xEdit* (or MODOPS_XEDIT_EXE), then runs xEdit with -quickautoclean -autoexit -D:<Data> -I:<Skyrim.ini> through MO2. If xEdit is missing or a plugin is not in a managed MO2 mod folder, it reports and skips that cleanup; it never cleans the game's base masters automatically.

## Large lists: capacity, stability and unattended QA (Addendum 2)

The catalogue has **385 entries**, all enabled; `go` deletes MO2 mod folders and backups it no longer needs (keeping the newest 3 backups) once the soak passes and the final launch boots, and, after a verified soak with nothing quarantined, deletes every download archive except the Nexus archives of catalogue mods, so a later reinstall needs no click. FOMOD installers follow the installer's own order, Recommended options, flags and conditional files; a runtime picker without a rule takes the build whose SKSE header fits 1.7.104. The soak detects Win32 dialogs; Scaleform in-game message boxes are not detected yet. Its **12-component mandatory stability baseline** includes SKSE 2.3.1, Address Library 13, SSE Engine Fixes 7.0.21-beta5 and Part 2 root preloader, Crash Logger 1.27.0, Display Tweaks 0.5.25, powerofthree's Tweaks 1.17.1, Papyrus Tweaks NG 4.2.1, Actor Limit Fix 9, NGIO 2.0.3, Grass Cache Helper NG 1.0.3 and Bug Fixes SSE 10. Versions and official source pages are in config/modlist-catalog.json under stability_baseline.

**In-world QA (`go`, stage after the soak).** After the main-menu soak, `go` launches Skyrim once more and enters Riverwood without loading any save: `sStartingConsoleCommand = coc riverwood` is set in the profile's `Skyrim.ini` for this launch only (the console is the fallback, only after a world timeout, with Skyrim already in the foreground and an English keyboard layout). Saves are backed up first; engine autosaves are switched off for the launch (a mod-driven autosave such as My Minimalistic AutoSave Mod is not, and the stage stays under its 10-minute timer). The in-world stage never activates Skyrim: keys and mouse are sent only while the Skyrim window is already in the foreground; otherwise the walk is skipped and the run is UNVERIFIED. The run waits for the Papyrus "VM is freezing... / VM is thawing..." pair, walks and turns for about two minutes, idles for one minute and stops. Results are in `modops-world.json` and `modops-worldqa/` (screenshots of the Skyrim window only). Status: CRASH (process exit, a new Crash Logger log or an error dialog; go fails and names the probable mod from the log, marking stack-scan clues), UNVERIFIED (anything else, go continues) or PASS. Until one supervised calibration run confirms the world signal (`WORLD_SIGNAL_CALIBRATED` in `tools/modops_worldqa.py`), the stage never reports PASS. Archives are deleted only when the soak passed with no mod disabled, the in-world stage did not crash and the final launch started. `--no-world-qa` skips the stage; `--world-review` adds a System One advisory on the screenshots (advisory only, human sign-off still required). If a go is killed during this stage, run `go`, `tune` or `soak` before starting Skyrim from MO2; until then the profile still starts in Riverwood with engine autosaves off.
**Compatibility qualification is not assumed:** Engine Fixes beta 7.0.21 remains UNVERIFIED for the exact 1.7.104 native runtime; Papyrus Tweaks NG is experimental. Missing, disabled, version-mismatched or unidentifiable mandatory installed components prevent go from launching. Engine Fixes Part 2 must place d3dx9_42.dll in the game root; for an owner-supplied archive set MODOPS_ENGINE_PART2_ARCHIVE and MODOPS_ENGINE_PART2_SHA256. The pipeline is resumable when a prerequisite is missing; do not mistake dry-run or passing smoke tests for a working 3000-mod game.

**capacity** counts full and ESL/light plugins (254/4096 limits). --fix sets the light header flag on ESPs only if fewer than 2048 *new* records have object IDs 0x800..0xFFF, without compacting FormIDs. The original plugin file is snapshotted. If the full-plugin count remains over 254, it stops and lists small independent merge candidates. **tune** backs up and writes installed EngineFixes.toml, SSEDisplayTweaks.ini, profile settings.ini, Skyrim.ini and SkyrimPrefs.ini. In Engine Fixes 7.x the correct documented setting is bMaxStdIO=true (8192 effective handles on modern Windows), **not** MaxStdio=8192; it also enables the memory manager and iSaveGameMaxSize=128. It reads the primary display's resolution and refresh rate and writes each setting into the file MO2 actually serves (Display Tweaks _Custom.ini keys win over the base file; Community Shaders SettingsUser.json Upscaling block). Policy: borderless at the display resolution; with refresh >= 200 Hz, DLAA (NVIDIA RTX) plus Community Shaders frame generation over a render cap of refresh/2 (minus 3 with VRR); otherwise a cap of refresh (minus 3 with VRR) with VSync. VRR cannot be read without driver access, so catalogue scale.vrr records it (override with --vrr on|off|unknown); --fps N sets the real-frame render cap (ignored when the refresh rate cannot be read). bAlwaysActive=1 so unattended launches do not stall. --dry-run prints the planned changes; modops-tune.json records every file, key, old and new value. Frame generation, VRR and latency are not verified in game. Papyrus budgets stay at 1.2 ms, not inflated. Profile-local INIs and saves are enabled.

**compat** writes `modops-compat.json` and `modops-compat.md` in the profile: for every enabled catalogue mod, in MO2 priority order, it reports installed version evidence, the winning SKSE DLL's load result in the latest matching-runtime skse64.log (used only when newer than the installed DLL) or its SKSEPlugin_Version header, plugin masters, load order and ESL limits, Address Library presence, duplicate DLLs and catalogue version drift, with a verdict of FITS, FITS_UNVERIFIED, DOES_NOT_FIT or UNVERIFIED_UNREADABLE. FITS describes the checked files, not gameplay. `--fix` quarantines only mods with a current log rejection or a proven missing master; header doubts never disable anything. go writes this report after install. **skse-scan** uses the same evidence and the official SKSE64 header layout and only reports; with --fix it acts on log rejections alone. Installs stage in folders that inherit the MO2 ACL; an elevated go resets inheritance under MO2/mods once (receipt `MO2/modops/acl-reset.json`). **loot** uses [LOOT 0.29.2](https://github.com/loot/loot/releases/tag/0.29.2), portable asset pinned to SHA256 10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0, through MO2 run; deterministic sort remains the fallback. Its dirty-plugin and missing-requirement log messages are reported and forwarded to the optional xEdit stage.

**grass** recognizes pre-generated .cgid cache as ready. For missing NGIO cache, go requires an owner-supplied [NGIO Automation Suite](https://www.nexusmods.com/skyrimspecialedition/mods/159499) executable via MODOPS_GRASS_PRECACHE_EXE and calls its documented --season all --unattended mode through MO2, or the user can run MO2's official Precache Grass plugin and install the resulting files. No Nexus website downloads are automated. The catalogue enables this grass requirement by default. It never treats an absent helper or missing output files as a completed cache; installed mod files are retained for a resumed go.

**soak** launches the game once through MO2, plus at most two relaunches after an error box names a DLL (quarantining its provider). It never bisects by relaunching or retries a crash based on stack suspects; crashes report suspects and candidate mods as UNRESOLVED data. It uses no gameplay input and no save loading; --qa-save is not supported. Before each launch it backs up formal and local saves. It waits up to 900 seconds for the SKSE main-menu marker (kDataLoaded) plus 10 seconds; if loading stalls, it records CPU use, fresh SKSE log details and attempts Crash Logger thread dumps at 300 and 345 seconds in the same launch, falling back to process minidumps in the backup root if necessary. A load that never reaches the menu, including a process exit after stalling, is reported as UNRESOLVED without relaunching. It then observes the game at the main menu for the configured minutes (default six), checking for process exit, dialogs and a new Crash Logger file. A startup `coc` through sStartingConsoleCommand stalled loading on this modlist, so it is off (START_COMMAND in modops_stability.py). The QA process is closed before a permitted dialog retry or normal launch. Results: modops-soak.json.

A GitHub-sourced mod whose folder lost its files, or any downloaded mod whose DLLs, scripts, meshes or textures sit in its root folder (an archive holding only SKSE/ was once flattened), is reinstalled on the next go. Soak status **PASS** means the game reached the main menu and stayed alive for N minutes with no blocking dialog or new crash log; it does not load a cell. **BOOTED** means a custom probe reported a live process without verification. `go` accepts either before its final boot check.

**preflight** reports free RAM/VRAM, pagefile (warn below 40 GB or system-managed on a small drive), free space and SSD/HDD status where Windows reports it, without changing Windows settings. It warns when free space is below 2.5× known compressed archive sizes; missing size metadata is reported as UNKNOWN, not zero. For large installs the downloader batches Nexus metadata requests, caches identified MD5 hashes, respects daily/hourly quota and HTTP 429 backoff, and leaves a per-mod completion receipt for resume.

The game and native mod ecosystem remain external variables: **neither 3000+ compatibility nor absence of CTDs can be guaranteed without a real end-to-end run**. See the controller's RESULT-MINIMAL.md for offline test evidence, limitations and exact baseline versions.

## Troubleshooting

A runtime mismatch requires a game version correction, not automatic downgrading. Missing SKSE requires the official archive. Missing Nexus assets require manual browser clicks. Missing local/translation mods require the owner's original files or backups; no installer can derive these from catalogue names. Pandora needs a configured executable and its documented .NET runtime. PGPatcher runs through MO2 when its executable is available; prebuilt DynDOLOD, TexGen, xLODGen and BodySlide output mods must be supplied by the owner. On launch failure, inspect MO2 logs and the newest Crash Logger summary. For complex load-order conflicts, use LOOT manually.

## Official references

[Mod Organizer 2 wiki](https://github.com/ModOrganizer2/modorganizer/wiki), [MO2 command-line source](https://github.com/ModOrganizer2/modorganizer/blob/master/src/commandline.cpp), [SKSE readme](https://github.com/ianpatt/skse64/blob/master/skse64_readme.txt), [Pandora README](https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/blob/main/README.md), [LOOT docs](https://loot.github.io/docs/), [Nexus help](https://help.nexusmods.com/).
