# v4.5.0 RC2 Target Preflight Failure Regression

Event 52 RC2 failed closed before LOOT Bridge verification and before any MO2 write. The artifact recorded eight `modlist.txt` lines rejected solely because RC2 accepted only `+` and `-` prefixes.

Pinned upstream MO2 `Profile::doWriteModlist` emits:
- `+` for enabled regular MODs;
- `-` for disabled regular MODs;
- `*` for foreign MODs.

RC3 therefore accepts exactly `+`, `-`, `*`, preserves case-insensitive duplicate detection across prefixes, and continues to reject all unknown state prefixes. The exact RC2 Windows artifact remains package-local regression evidence.
