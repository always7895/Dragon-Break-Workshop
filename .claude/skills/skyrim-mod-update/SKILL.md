---
name: skyrim-mod-update
description: Finds and installs Skyrim mod updates for game runtime 1.7.104: predicts which SKSE DLLs the loader will refuse, finds compatible builds on GitHub or Nexus, installs them with the right FOMOD option, fixes plugin lists and verifies in game. Use after a game or SKSE update, when mods stop loading, or when refreshing the modlist.
---

# Skyrim mod update

Tools: `python tools/modops.py <command>` (standard library only) and `scripts/runtime/*.ps1`. MO2 must be closed for anything that writes profiles or mods. Owner policy in `AGENTS.md` allows installs, replacements and deletions without asking; formal saves are never touched. Owner decisions live as data in `config/modops-rules.json`.

## 0. The update cycle (default path)

`python tools/modops.py auto` is the whole job in one command:
- It detects the hardware, checks the display settings, runs `nexus-check --list-out` and `github-check` on the QA profile's enabled mods (a GitHub rate limit only skips the GitHub part) and starts `update-cycle` on the unambiguous updates.
- Profiles come from `rules.qa_profile` / `formal_profile`, evidence goes under `private-evidence/auto/<UTC stamp>/`, and the formal-saves baseline is found automatically.
- Run it again after exit 3 or 4 and it resumes the open cycle. `open-downloads` opens the Nexus page of each file the cycle waits for.

Nexus downloads: owner decision (2026-09-26, accepting the risk under Nexus ToS §11), the controller clicks the download itself through computer-use.
- Open the exact `file_id` URL (`launch_app` with `urls`), check that the page names the listed file, click **Slow download** once (files over 500 MB ask again: choose **Standard download**), one file at a time, and confirm with `cycle_downloads` before running `auto` again.
- Then close the tab you opened (Ctrl+W, foreground delivery, after the window title shows that Nexus page), so only the owner's own tabs stay.
- Never log in or fill a form; a login, CAPTCHA or challenge page goes to the owner.

Update lookup:
- Nexus files it cannot pin to the installed file's successor (another edition, config or patch on the same page) come back as `UPDATE_AMBIGUOUS` warnings for a person.
- When the installed file was retired, `nexus-check` first follows the author's declared update chain (Nexus v1 `file_updates`, read with the owner's API key from `NEXUS_API_KEY` or MO2's login); only one unforked chain ending at a current file counts.
- The `nexus` MCP server (`tools/nexus_mcp.py`) answers the same questions interactively: `nexus_file_successor`, `nexus_mod_files`, `nexus_mod` for requirements, `nexus_identify_archive` and `modops_pending_downloads`.
- Before adding a new mod, `python tools/modops.py mod-check <Nexus URL or id>` reports its requirements in the QA profile, game-1.7 notes, rules holds and a verdict; its `--list-out` list goes to `update-cycle --list`. The launcher's (`tools/Launcher`) 安裝模組 page does the same, and its 開始全自動更新 button runs the same command and resumes it by itself after exit 3 or 4.

With a hand-made download list (section 2), one command runs every stage in `rules.update_cycle` order, each with `--report`:

```text
python tools/modops.py update-cycle --list <list.json> --qa-profile <QA> --formal-profile <Formal> --evidence <dir> [--formal-baseline <FORMAL-SAVES.json>] [--no-runtime]
```

Stages: preflight (tool guard, formal saves, free disk) → snapshot → install-list → reconcile → carry-over → config-merge → overlay-sync → zhtw → generate-pandora → generate-pgpatcher → runtime (Invoke-QaLaunch with the pilot scenarios, then qa-verdict) → profile-sync → cleanup-mods.

- FAIL stops the chain and restores the snapshot the failing stage recorded. ROLLBACK_FAILED (exit 5) needs a person.
- NEEDS_HUMAN from a missing Nexus download or the zhtw queue continues, unless install-list installed nothing (then it stops there); any other NEEDS_HUMAN (FOMOD ambiguity, config conflict, carry review, overlay binary, unresolved executable) stops before runtime.
- DEFER (owner at the PC, `--no-runtime`, rate limit) parks the cycle. `update-cycle --resume <dir>/cycle.json` keeps PASS stages whose recorded inputs are unchanged and reruns the rest.
- profile-sync runs only after a runtime PASS and cleanup-mods only after a profile-sync PASS.
- Driving it: run `python tools/modops.py next --cycle <dir>/cycle.json`, execute the one command it prints, and stop on exit 3, 4 or 5. `python tools/modops.py status --cycle <dir>/cycle.json` prints a short JSON summary. The sections below describe what each stage does and how to run it alone.
- Local mods: `python tools/modops.py backup-local --apply` mirrors the enabled local and translation mods to `E:/Skyrim-ModOps-Backups` (the owner's chosen place); run it after a cycle changes them. A rebuild on another machine is `plan-modlist` → `update-cycle --list <plan>` → `restore-local --apply`.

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
  The account is not Premium, so Nexus files come through the website's Slow download (section 0), never through API download links. Then run `install-list` on the downloads.
- Mods disabled for lack of a 1.7.104 build are listed in `.pi/HANDOFF.md`. `auto` checks only enabled mods, so look for their builds with `python tools/modops.py nexus-check --profile <QA> --newer-only` (without `--enabled-only` it includes disabled mods) or by hand on GitHub, and run the loader prediction (section 1) before enabling one.
- Prefer the original author. An unofficial port is acceptable when its page states 1.7.99+ or 1.7.104 support; label it as a port.

## 3. Install

- Single archive: `modops.py install <archive> --name "<Mod> <version>" --choose 1.7.99 --replace "<old mod>" --profile <profile> --activate-plugins`.
  - `--choose` picks FOMOD options by substring; the first pattern that matches any option of a group wins. The installer stops before writing anything if a bundled DLL would be refused by SKSE.
  - A single-choice group that no recorded answer, preference, pattern or Required/Recommended option settles stops with `FOMOD_AMBIGUOUS` (exit 3, nothing written). Record the answer in `config/modops-rules.json`: `fomod_choices` keyed `"<mod id>:<file id>"` with `"Step / Group / Option"` strings (pass `--modid` and `--fileid`), or a `fomod_preferences` entry for a group across versions.
  - The install is staged under `mods/.modops-staging-<name>` and renamed into place; any failure (including `--force`) restores the previous state. `meta.ini` records `fileid`, `nexusFileVersion` and `archiveSha256`, and `<MO2>/modops/stock/<name>/` keeps the file hashes and the original config files for later merges.
  - `--replace` puts the new mod at the old one's priority and disables the old one.
- Batch from a list: `modops.py install-list <list.json> --profile <QA> <Formal> [--dry-run] --install-report install-report.json`. It matches Nexus downloads by mod id **and** the raw Nexus version, so older archives of the same mod are never picked up, and then by file: the entry's `archive` or, with the owner's API key, the listed file's Nexus download name (a browser copy `name (1).7z` counts). A page often has several files of one version (SkyPatcher AE/SE/VR, Better Jumping NG SE/AE); a download named for another of them is never installed and comes back as `ARCHIVE_UNCONFIRMED` (non-blocking, like a missing download). A differently named download (or any download without a key) counts only when the mod has exactly one Nexus file of that version and it is the listed one; while Nexus cannot answer, nothing is assumed (rerun when it can).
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
- `modops.py overlay-sync --profile <QA> --install-report install-report.json --apply` does the three steps above for every updated mod; binary conflicts it cannot merge stop as NEEDS_HUMAN.
- `modops.py zhtw-queue export --profile <QA> --out queue.jsonl`, then `modops.py zhtw-translate --in queue.jsonl --out done.jsonl` (only with `MODOPS_LLM_BASE_URL` and `MODOPS_LLM_MODEL` set to a local OpenAI-compatible server; translators and their limits: `AGENTS.md`, "System-One sidecar and text models") and `modops.py zhtw-queue import --profile <QA> --in done.jsonl --apply`. Every string passes the deterministic validator first.
- `modops.py zhtw-check --profile <profile>` reports winning interface strings still in English, containing Simplified-only characters or Mainland terms (`rules.zhtw_terms`, for example 默認, 菜單, 圖標; phrases in `rules.zhtw_terms_ok` such as 地圖標記 are correct Taiwan usage). It also reports keys the winning copy of a translation file lacks although the mod in use (its own, non-overlay copy) or, for `translate_english.txt`, the game's own file in `Skyrim - Interface.bsa` has them (`ZHTW_KEYS_LOST`; the game shows those raw, as `$CREATIONS` once did because Nordic UI ships an older `translate_english.txt`). Keys a mod retired stay dropped. Translation mods must match `rules.translation_overlays`, or they count as the mod in use. `zhtw-queue export` queues all of these, a lost key with the lower copy's text, and the validator rejects a translation with a Mainland term (`MAINLAND:<term>`). New translations go into `CHT - Updated Mod Translations <date>` at top priority, so the older overlays stay untouched.

## 5. Verify, sync and clean up

- Run `scripts/runtime/Invoke-QaLaunch.ps1 -ProfileName <QA> -OutDir <evidence> -FormalSavesBaseline <FORMAL-SAVES.json> -InstallReport install-report.json -Pilot <scenario.json>`. It ends with `python tools/modops.py qa-verdict`, writes `verdict.json` and exits with its code. PASS needs no error dialogs, every new loading DLL under SKSE's loaded plugins, no refusal outside `rules.known_rejected`, no `crash-*.log`, formal saves unchanged before and after, vision verdicts present with no white textures, and every pilot PASS. A crash log goes to `python tools/modops.py crash-triage <crash-*.log> --profile <QA> --install-report install-report.json`, which names the suspect mod and at most proposes a `keep_disabled` rule.
- `python tools/modops.py profile-sync --from <QA> --to <Formal> --verdict verdict.json --apply` copies the QA lists to the formal profile only for a PASS verdict whose recorded list hashes still match QA. It snapshots the formal lists first (`restore` undoes it) and never touches saves.
- `python tools/modops.py cleanup-mods --install-report install-report.json --sync-report <profile-sync report> --apply` deletes the replaced old folders that no profile enables and no MO2 executable uses (`rules.never_delete` protects others).
- Community Shaders changes need an empty shader cache: `post_install.clear_paths` in the rules file clears `overwrite/ShaderCache` after a CS install.

## Old patterns

Historical state kept for context. Check `.pi/HANDOFF.md` and the profile before relying on any of it.

- **Known state (2026-09-25).** Community Shaders 1.9.1 (AIO, one mod) and Engine Fixes 7.0.21-beta5 load on 1.7.104. CS requires `EngineFixes.dll`. With both loaded, PBR and parallax surfaces render correctly again, which fixes the white textures.
- **No 1.7.x build then:** RaceMenu, Fuz Ro D-oh (use Silent Dialogue Universal), Light Placer, Skyrim Souls RE (fixed in source, not released), Seamless Saving, Skyrim Save Manager, Precision NPC Combat Fix, Bound Weapon Fix, Dialogue Movement Enabler, Immersive Equipment Displays, Loading Menu Overhaul, OneClickTravel. They stay disabled until an update ships.
- **Research records:** `private-evidence/project-final/evidence/claude-modlist-117-01/`.
