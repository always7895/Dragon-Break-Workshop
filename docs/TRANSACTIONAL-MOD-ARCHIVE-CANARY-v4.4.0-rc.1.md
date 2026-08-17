# Skyrim ModOps TW v4.4.0 RC1 — Transactional MOD Archive Canary Installer

## Scope

RC1 implements one bounded local archive transaction. The first Windows qualification uses the package-local harmless synthetic ZIP and a synthetic MO2-shaped environment under temporary storage. It never targets the real MO2 tree.

Pipeline:

`immutable archive identity -> secure extraction -> deterministic install plan -> synthetic Canary MOD -> disposable Canary Profile -> validation -> mandatory rollback -> byte equality proof`

## Accepted archive layouts

RC1 accepts only unambiguous layouts:

- `Data/...`
- one wrapper folder containing `Data/...`
- direct Data contents using known game-data roots or root plugin/BSA files

FOMOD, executable/script payloads, multiple/ambiguous roots and non-ASCII archive paths fail closed. Non-ASCII paths are intentionally rejected in RC1, which conservatively prevents Unicode normalization collisions until a later normalization-qualified release.

## Archive formats

- ZIP: in-process preflight and extraction.
- 7z: explicit installed 7-Zip adapter only; 7-Zip 25.01 or newer is required and missing/older tools fail closed. No automatic 7-Zip download or installation occurs.

## Write boundary

RC1's Windows acceptance path writes only inside the generated synthetic transaction sandbox. It does not write:

- real MO2 `mods` or `profiles`
- Skyrim
- formal `current.json`, Checkpoint, Baseline or `LOCKED_MANIFEST.csv`
- LOOT load order
- xEdit output

Permanent MOD installation remains prohibited.

## Fixed failure injection

Eight target scenarios are required:

1. after Canary MOD directory creation
2. after first file
3. extraction halfway
4. after complete extraction
5. after Canary modlist write
6. validation failure
7. simulated process interruption + recovery
8. rollback interruption + recovery

Every scenario must finish with rollback/recovery and protected synthetic formal-state equality.
