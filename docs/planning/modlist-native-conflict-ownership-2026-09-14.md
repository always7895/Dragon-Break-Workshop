# modlist-native-conflict-ownership-2026-09-14 (companion)

Source-only companion to the [ownership CSV](modlist-native-conflict-ownership-2026-09-14.csv) and [migration batch](modlist-migration-batch-01.md). Sole [pinned source](https://raw.githubusercontent.com/community-shaders/skyrim-community-shaders/02646c3008dd7cae91fc790c67c0f342a29aa938/src/XSEPlugin.cpp): revision 02646c3008dd7cae91fc790c67c0f342a29aa938. No runtime, game, or profile access was used.

Rows: 13 native DLL edges. 11 conflict DLL names are extracted from the incompatibleDLLs initializer. 1 required row: EngineFixes.dll (missing DLL adds an error and suppresses hooks/features; Load still returns true). 1 conditional row: PrivateProfileRedirector.dll (if present, >= 0.6.2).

Interpretation limits:
- These are source-declared edges, not 11 installed conflicts. installed, owner, and consumers are UNKNOWN until authentic modlist and plugin exports are supplied.
- Native DLL edges are not fixed by plugin order; reordering plugins does not resolve them.
- Actual owners, consumers, and any feature replacement, including record and asset winners, need authentic exports plus snapshot/rollback before any change.
- No blanket deletion: nothing is removed on the strength of this table.
- Generic ReShade is not SSEReShadeHelper; only the named helper DLL is source-listed.
- No CS/PBR/BFCO framework is chosen as mandatory; EngineFixes.dll appears only as CS's own source requirement.

Runtime: ALL_FALSE. Cost: USD 0.
