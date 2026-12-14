# Invariants

Eleven rules the toolkit must never break. Each one has an executable proof in
[`tests/test_formal_invariants_proofs.py`](../tests/test_formal_invariants_proofs.py); fixed bug classes are locked in as
seeded property tests in [`tests/test_property_bug_regressions.py`](../tests/test_property_bug_regressions.py)
(replay a run with `MODOPS_PROPERTY_SEED=<seed>`).

| # | Invariant | Proof |
|---|---|---|
| INV1 | A save backup precedes every game launch. | AST: the three `moshortcut://:SKSE` sites (`launch`, `live_soak_probe`, worldqa `_run`) are the only ones, and each is reached only after `game_save_backup`/`backup_saves`. Runtime: `GameLaunchBudget` refuses a launch without a backup manifest. |
| INV2 | Game-root files are replaced atomically; LOD recovery runs after the go snapshot. | AST: `ensure_skse` and `ensure_engine_part2` copy only through `_root_copy`, which calls `atomic_replace_bytes(..., durable=True)`. Source order: `snapshot(` before `recover_killed_lod(`/`load_pending_lod(` in `run_go`. Runtime: a truncated DLL is repaired with `shutil.copy2` forbidden. |
| INV3 | `renew --execute` installs nothing without a matching sha256 or Nexus md5 pin. | Runtime matrix over sha256/md5 pins (missing, empty, wrong, right, upper case): `_unpack_candidate` extracts only on a match, else raises `UNVERIFIED_ARCHIVE_REFUSED` and writes nothing. AST: it is the only renew install path. |
| INV4 | No automated Nexus download (ToS section 11). | AST: no tool calls `auto_download_pending` or `download_premium_archive`; `premium_download_url` is called only inside the API module (by the uncalled `download_premium_archive` and by `leak_audit` with a non-Premium account). Runtime: `auto_download_pending` returns `NEXUS_TOS_OWNER_ONLY` with sockets disabled. |
| INV5 | 254 full / 4096 light plugins; ESL ranges follow HEDR; sorting is sound and idempotent; `DynDOLOD.esm` precedes its dependants. | Constants; `eligibility` over random HEDR versions and FormIDs (HEDR < 1.71 allows only 0x800-0xFFF); `topological` over 200 random DAGs (edges kept, `sort(sort(x)) == sort(x)`, cycles raise); `place_lod_plugins` over 200 random lists. |
| INV6 | `ready_to_play` is never true on a missing profile, null evidence, future mtimes or `ERROR` checks. | 120 random profiles through `_stale_evidence` and `_ready_to_play`: only fully clean evidence gives `ready: true`. |
| INV7 | A paid API key leaves the process only through both gates. | Exhaustive 11,520-case matrix of `enforce_paid_api_dual_gate` (URL scheme/loopback, both allow flags, env opt-in, runtime opt-in, key env name and value) against an exact oracle. |
| INV8 | One heavy job per host: GUI go holds the host lock; dead or empty locks recover at once; takeover never deletes a live lock. | AST: the bootstrap `__main__` wraps `main()` in `modops_hostlock.held`. Runtime: empty, truncated and dead-owner locks are taken in under 2 s with no `.stale` leftovers; a live lock refuses. AST: takeover renames before it unlinks, and the live lock is unlinked only by its token holder. |
| INV9 | Every regex in `config/*.json` runs in linear time. | Child process (`-I`, 60 s timeout) compiles every regex-valued key (at least 100) and runs each on eight adversarial 5,000-character inputs; worst case under 0.25 s. |
| INV10 | CHT output never leaks kana, Hangul, Simplified Chinese or mojibake, and keeps format specifiers and page breaks. | `batch_problems` rejects half-width and phonetic-extension katakana, Hangul, Big5 `嚙踝蕭` mojibake, Simplified text, reordered `%d/%s` and a dropped `[pagebreak]`, and accepts the clean controls. |
| INV11 | A downloaded archive is deleted only when its installed mod is verified; the newest 5 save backups and 5 profile snapshots stay. | `prune_installed_archives` (the last step of `prune`, so only after VERIFY_PASS) deletes an archive only when an enabled entry's non-empty folder records it in `.modops-install.json` or `meta.ini`, its receipt sha256 matches, its install rules are current and `requires_install` is false. It skips `.crdownload`/`.part`/`.tmp`, files under 30 s old, core tools (SKSE, Pandora, BodySlide, DynDOLOD, xEdit, LOOT, MO2) and the pinned SkyLink archive, and records `modops-archive-prune.json`. Runtime: each case keeps the archive. |

## Live-run counterexample gates (CE-L1..CE-L7)

`modops_vfs_engine.audit_live_counterexamples` checks the winning files of the enabled mods before launch; `doctor` reports
them as `live_counterexamples`. Each class failed a live run (Runs 1-18) and has a caught-then-fixed test.

| # | Failure | Gate |
|---|---|---|
| CE-L1 | FOMOD companion files missing | `SmoothCam.dll` without `SmoothCam_FollowBones_Default.txt`; `PrismaUI.dll` without `PrismaUI/libs`. |
| CE-L2 | EVLaS with Community Shaders | `EVLaS.dll` and `CommunityShaders.dll` both active. |
| CE-L3 | SkyPatcher English names over CHT | A winning `SKSE/Plugins/SkyPatcher/**/*.ini` keeps an English `fullName=~...~`. `modops_translate.strip_skypatcher_english_names` writes the overlay that clears it. |
| CE-L4 | OAR "Major issue detected" banner | A submod `config.json` names a `PRESET` absent from the winning parent `config.json` `conditionPresets`. |
| CE-L5 | Esc locked in menus, right mouse button hijacked | The winning `controlmap.txt` lacks the Creations context or Esc (`0x01` or `Pause`) on `Cancel`; `ForHonorPowerAttack.dll` or `SimplePowerAttack.dll` active. |
| CE-L6 | NND "Male/Female" names | `NPCsNamesDistributor.dll` with no name pack and no `bObscurity = false`. |
| CE-L7 | Startup popups and debug overlays | `Paraglider.dll` without `Paragliding.esp`; `Accuracy.dll` without `CoreImpactFramework.dll`; `NavmeshInfoCrashFix.ini` with the visual debugger, status banner or HUD notice on. |

## Bug classes under property test

C01 SKSE log keyword in a DLL path, C02 Pandora ActiveMods casefold and priority types, C03 Pandora allowlist anchors and
ERROR/FATAL blocking, C04 UAC result-file reparse points, C05 mixed-slash UNC refused before `resolve()`, C08 paid dual gate
(random sample; INV7 is exhaustive), C10 corrupt/empty/null/future evidence, C11 owner-click `None`/non-dict/disabled rows,
C12 corrupt `local-settings.json` raises `ModopsError`, C13 `--json` stdout purity, C14 renewal pattern linear time,
C15 dual-edition titles kept, C17 invalid premium CDN links skipped, C18 reserved device names (`COM¹`, `CON .7z`, `CONIN$`),
C22 INI round trip, C24 full-slot count and md5 pass-through, C26 click-page escaping and https-only links, C33 atomic write
cleanup, C35 modal dialogs never activated, C39 Community Shaders frame-generation fallback, the post-load console retry
(Run 18) and T15 quality-first ranking and supersession.
