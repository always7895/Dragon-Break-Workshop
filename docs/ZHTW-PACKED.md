# Packed translation files (existing modlist)

Opt-in handling of translation text that lives inside mod BSA archives, for the existing modlist's `zhtw-check` and `zhtw-queue`. The same machinery for a fresh trial is in [TRIAL-LOCALIZATION.md](TRIAL-LOCALIZATION.md#optional-packed-translation-files---packed-interface).

## Switches

- `zhtw-check --packed` and `zhtw-queue export|import --packed` opt into mod BSA MCM/UI text (`interface/translate_english.txt` and `interface/translations/*_english.txt`, case-insensitive).
- Without the flag, the existing loose-only output is unchanged.
- The optional rules boolean `"zhtw_packed": true` makes the `zhtw` update-cycle stage pass the flag to **both** export and import (including `auto` and the launcher's automatic update); it defaults to false when omitted.
- Standalone commands still need the flag.
- `zhtw-translate` preserves packed bindings automatically.
- Run `zhtw-check --packed` on the live profile before enabling `zhtw_packed`.

## Association and priority

- Loose copies always beat packed copies.
- Same-named top-level `.bsa` files use MO2 mod priority; packed translation paths use plugin load order, not mod priority.
- Association uses the plugin stem or `<plugin stem> - Textures`.
- An active (starred) plugin with no enabled-mod or game-Data provider (`plugin missing`), two active associations, or two archives of one plugin supplying the same path produce `ZHTW_PACKED_AMBIGUOUS`: those packed copies supply neither a winner nor lost keys.
- Unambiguous packed copies sit below loose copies for authority/lost-key recovery and respect `translation_overlays`/`translation_mod`.
- The base-game `translate_english.txt` authority is retained.

## Load list and master order

- The shared `plugins-check` load-list helper uses its existing local five masters (Skyrim, Update, Dawnguard, HearthFires, Dragonborn), then installed CC plugins in the game-root `Skyrim.ccc` order, then starred `plugins.txt` entries not already implicit.
- Implicit plugins must actually be present.
- MO2 must write masters first; a listed `.esm`/`.esl` after an `.esp` emits `ZHTW_PACKED_MASTER_ORDER`.
- ESP header master flags and the engine's actual ordering are not reconstructed.

## Departures from the container audit model

- Departures from the container audit model A1–A6:
  - A1 uses existing loose discovery rather than the audit's full file/folder-clash inventory;
  - A2 models only top-level mod BSAs and their visible MO2 file winner;
  - A3 keeps the same stem/multi-association logic but ranks with the shared implicit load list;
  - A4 strictly parses the profile's `Skyrim.ini` and `SkyrimCustom.ini` with custom values taking precedence, but ignores `complete` (defaults name only base archives).
    - An INI-listed top-level mod archive is scanned but its translation paths are unresolved (`ZHTW_PACKED_AMBIGUOUS`, `INI-listed`), never packed winners.
    - No profile INI copies means no INI-listed archives; INI-named subfolder archives remain outside discovery.
  - A5 still excludes game-Data/base/DLC/CC archives; CC archives installed as enabled MO2 mods can be seen, but base-master-named archives never get a mod rank.
  - A6 excludes unassociated/inactive archives unless INI-listed (the audit instead says `LOAD_UNKNOWN`).
- The MO2 overwrite folder is not scanned.
- The existing game-authority reader still ignores an MO2 override of `Skyrim - Interface.bsa` and supports only its uncompressed member.

## Scanning, limits and failure

- All visible top-level BSAs with an active association or an INI listing are metadata-scanned first, including unresolved ones.
- Every scan failure is collected in one `ZHTW_PACKED_UNREADABLE` refusal; extraction/decode/budget failures also abort the whole command before any queue or overlay write.
- Codec limits apply (v104 zlib/v105 LZ4, embedded names supported; malformed/unsupported formats and unsafe/non-ASCII member names refused).
- Run limits: 512 MiB metadata, 2 million indexed members, 64 GiB total full-archive reads, 256 extracted members and 64 MiB extracted bytes (16 MiB per member).
- Needed members are grouped per archive: one initial hash pass plus one digest-bound extraction pass, with a run-only decoded-byte cache keyed by mod/path/size/mtime/SHA256.
- Each archive holding needed text is therefore read in full twice, even if the translation files are tiny; `- Textures` is not skipped.

## Queue rows and import

- Packed rows carry `origin`, `archive` (mod, relative path, bytes, SHA256) and `member`.
- Import rediscovers the highest-priority copy **excluding the translation mod itself**, so remaining rows can be imported after its first loose overlay is written.
- A packed copy with no such baseline is refused.
- Missing/malformed bindings stay queued as `PACKED_BINDING_MISSING`; changed winners as `PACKED_WINNER_CHANGED`; changed archive bytes as `ARCHIVE_CHANGED`.
- Reserved packed fields without `--packed` give `PACKED_NEEDS_FLAG`.
- Loose rows keep their old shape (no `origin: loose`).
- `--from` overlay-log rows targeting a packed baseline are dropped at export with `PACKED_FROM_UNSUPPORTED`.
- Lost-key rows use the same baseline binding.
- Import merges into an existing translation-mod copy or writes a loose UTF-16LE/BOM/CRLF overlay at the member path.
- Any enabled translation mod outranks a packed winner, irrespective of its mod priority.
- Existing process guard, snapshot, validator and `VALIDATED_NOT_REVIEWED` rules still apply.

## Status

- This is a **runtime-unqualified model**, not an observed in-game language or load-order verdict.
- It adds no plugin string-table localization and writes no archives, plugins or saves.
