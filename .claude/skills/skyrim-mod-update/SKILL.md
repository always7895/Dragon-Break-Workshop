---
name: skyrim-mod-update
description: Finds and installs Skyrim mod updates for the current game runtime (1.7.104) — predicts which SKSE DLLs the loader will refuse, finds compatible builds on GitHub or Nexus, installs them with the right FOMOD option, fixes plugin lists and verifies in game. Use after a game or SKSE update, when mods stop loading, or when refreshing the modlist.
---

# Skyrim mod update

Tools: `python tools/modops.py <command>` (standard library only) and `scripts/runtime/*.ps1`. MO2 must be closed for anything that writes profiles or mods. Owner policy in `AGENTS.md` allows installs, replacements and deletions without asking; formal saves are never touched.

## 1. Find what is broken

- `modops.py skse-scan --profile <profile> --json scan.json` replays SKSE 2.3.1's loader rules for every SKSE DLL:
  - `REJECT`: SKSE will refuse it. The DLL was built before 2025-05-26 without the Address Library V5 flag, or it lists other runtimes only.
  - `LOADS`: fine.
  - `LOADS_UNVERIFIED`: passes the loader, but an old CommonLib may still fail at startup with "Unsupported address library format: 5", "failed to open address library file" or "newer version of Skyrim". Only a launch tells.
  - `OVERRIDDEN`: a higher-priority mod wins that file.
- To test the unverified ones, build a throwaway profile: `modops.py probe-profile --source <profile> --name "<probe>"`. Launch it with `scripts/runtime/Invoke-QaLaunch.ps1`, which captures error dialogs. Exclude the DLL named in each dialog and repeat until the main menu loads. Delete the probe profile afterwards and restore `selected_profile` in `ModOrganizer.ini`.

## 2. Find compatible builds

- `modops.py nexus-check --profile <profile> --json updates.json --newer-only` lists newer Nexus files through the public GraphQL API (no key needed) and flags files whose text mentions 1.7.x. A mod whose `meta.ini` has a `fileid` counts as outdated only when a newer MAIN/UPDATE/OPTIONAL file was uploaded after that file; version text decides only without a `fileid`.
- Look for a GitHub release first; it downloads without a login and has a SHA256 digest. powerofthree publishes every plugin at `github.com/powerof3/<Repo>/releases`. `modops.py fetch-github --repo <owner/name> --asset "<glob>" --out <dir> [--tag <tag>] [--sha256 <hex>]` downloads exactly one matching asset and keeps it only when it matches GitHub's digest or the pinned SHA256 (no digest and no pin: NEEDS_HUMAN). `GITHUB_TOKEN` is optional; a rate limit ends with DEFER.
- Other authors publishing on GitHub: CS (`community-shaders/skyrim-community-shaders`), Engine Fixes (`aers/EngineFixesSkyrim64`), PGPatcher (`hakasapl/PGPatcher`), Pandora (`Monitor221hz/Pandora-Behaviour-Engine-Plus`), QuickLoot IE, MapMarkerFramework.
- Nexus pages return 403 to scripts. Read file lists with the API:
  `modFiles(modId: N, gameId: 1704) { fileId name version date category description }`.
  The account is not Premium, so the owner downloads Nexus files by hand. Publish a checklist of exact file links for them, then run `install-list` on the downloads.
- Prefer the original author. An unofficial port is acceptable when its page states 1.7.99+ or 1.7.104 support; label it as a port.

## 3. Install

- Single archive: `modops.py install <archive> --name "<Mod> <version>" --choose 1.7.99 --replace "<old mod>" --profile <profile> --activate-plugins`.
  - `--choose` picks FOMOD options by substring; the first pattern that matches any option of a group wins. The installer stops before writing anything if a bundled DLL would be refused by SKSE.
  - A single-choice group that no recorded answer, preference, pattern or Required/Recommended option settles stops with `FOMOD_AMBIGUOUS` (exit 3, nothing written). Record the answer in `config/modops-rules.json`: `fomod_choices` keyed `"<mod id>:<file id>"` with `"Step / Group / Option"` strings (pass `--modid` and `--fileid`), or a `fomod_preferences` entry for a group across versions.
  - The install is staged under `mods/.modops-staging-<name>` and renamed into place; any failure (including `--force`) restores the previous state. `meta.ini` records `fileid`, `nexusFileVersion` and `archiveSha256`, and `<MO2>/modops/stock/<name>/` keeps the file hashes and the original config files for later merges.
  - `--replace` puts the new mod at the old one's priority and disables the old one.
- Batch from a list: `modops.py install-list <list.json> --profile <QA> <Formal> [--dry-run] --install-report install-report.json`. It matches Nexus downloads by mod id **and** the raw Nexus version, so older archives of the same mod are never picked up.
  - Entries: `old`, `name`, `mod_id`, `file_id`, `version`, `note`, plus optional `content_version`, `source` (`nexus` or `github` with `repo`, `asset`, `tag`, `sha256`), `lineage` (`same`/`different`) and `choose`. A version field without a dot (`"1"`) is replaced by the dotted version in the name (AMR 1.5.4), runtime numbers such as 1.7.104 excepted.
  - A missing download becomes a NEEDS_HUMAN action with the exact Nexus file link; the other entries still install. A folder installed from the same archive is skipped; a folder from a different archive needs a person. Exit code: 1 when any entry failed, 3 when only human actions remain.
  - Each profile replaces the old mod only if that profile lists it. Plugins are not activated here. `post_install` in the rules file deletes the used archive and clears paths such as `overwrite/ShaderCache` after a Community Shaders update, only after that entry passed.
- Check the result with `modops.py plugins-check --profile <profile>`. It reports:
  - missing or later-loading masters
  - malformed plugin headers
  - plugins that exist in mods but are missing from `plugins.txt`

  Fix list gaps with `modops.py activate <Plugin.esp> --profile <profile>`.

## 4. Keep the Traditional Chinese layer in step

The zh-TW overlays (`zz - FastLean V8 Unified Taiwan CHT Overlay`, `CHT - *`) ship translated copies of plugins, scripts and translation files. After an update those old copies silently win.

- `modops.py overrides "<new mod>" --profile <profile>` lists every file of the new mod that a higher-priority mod overrides.
- **Translated plugin (`.esp`):** run `modops.py retranslate <new.esp> <overlay.esp> --out <overlay.esp>` (back up first). It keeps every record of the new version and copies only the text fields (FULL, DESC and the other text subrecords). Afterwards, check that no non-text differences remain.
- **Old script (`.pex`) in an overlay:** hide it (`.mohidden`) so the new version runs. A mismatch shows in game, for example an MCM reporting the old script version next to the new DLL.
- **Translation file (`*_ENGLISH.txt`, UTF-16):** merge by the new file's keys. Keep the existing Chinese and translate the new keys.
- `modops.py zhtw-check --profile <profile>` reports winning interface strings still in English or containing Simplified-only characters. New translations go into `CHT - Updated Mod Translations <date>` at top priority, so the older overlays stay untouched.

## 5. Verify and clean up

- Run `scripts/runtime/Invoke-QaLaunch.ps1 -ProfileName <profile> -OutDir <evidence> -FormalSavesBaseline <FORMAL-SAVES.json>`. Require no error dialogs, the new DLLs under `loaded` in `result.json`, no `crash-*.log`, and formal saves unchanged. Then load a save with the `skyrim-runtime-qa` skill.
- Delete replaced or dead mod folders once the new version is verified. Git history and the Nexus/GitHub source are the only record needed.
- Community Shaders changes need an empty shader cache: delete `MO2\overwrite\ShaderCache` before the next launch.

## Known state (2026-09-25)

- **Community Shaders 1.9.1** (AIO, one mod) and **Engine Fixes 7.0.21-beta5** load on 1.7.104. CS requires `EngineFixes.dll`. With both loaded, PBR and parallax surfaces render correctly again, which fixes the white textures.
- **No 1.7.x build yet:** RaceMenu, Fuz Ro D-oh (use Silent Dialogue Universal), Light Placer, Skyrim Souls RE (fixed in source, not released), Seamless Saving, Skyrim Save Manager, Precision NPC Combat Fix, Bound Weapon Fix, Dialogue Movement Enabler, Immersive Equipment Displays, Loading Menu Overhaul, OneClickTravel. Keep these disabled until an update ships.
- **Research records:** `private-evidence/project-final/evidence/claude-modlist-117-01/`.
