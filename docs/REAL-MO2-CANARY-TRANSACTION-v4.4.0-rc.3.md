# v4.4.0 RC3 — Real MO2 Canary Transaction

RC3 is the first target-linked write-capable slice in v4.4.0. It does **not** install a real MOD permanently.

## Authority chain

1. Exact v4.3.1 sealed ancestor remains immutable.
2. Exact v4.4.0 RC1 Windows synthetic/failure acceptance remains package-local.
3. Exact v4.4.0 RC2 Delivery and Event 43 Real MO2 Target Preflight artifact are package-local and verified by size, SHA-256, artifact manifest and semantic gates.
4. The current MO2 target must still match the Event 43 Formal Profile, Overwrite, MOD top-level inventory, ModOrganizer.exe and ModOrganizer.ini identities before the first MO2 write.

## Only allowed target write

The only writable target paths are the preflight-pinned disposable paths:

- `MO2\mods\_ModOpsCanary-cf71e1dcdbd0`
- `MO2\profiles\_ModOpsCanary-cf71e1dcdbd0`

The payload is only `fixtures\v440\synthetic-harmless-mod.zip` with its pinned archive identity. No `--archive` override to a real MOD is accepted.

## Profile clone

The Canary Profile copies regular Profile files except `saves/` and `_saves/`. The formal Profile is never edited. Only the Canary `modlist.txt` is changed to enable the disposable Canary MOD.

## Mandatory rollback

Success is defined as `PASS_ROLLED_BACK`, not as a persistent installation. Owner markers must match the transaction ID before recursive deletion. Symlink/reparse/special-node trees are rejected before rollback.

After rollback RC3 must prove:

- Canary MOD absent;
- Canary Profile absent;
- recovery journal absent;
- Formal Profile digest unchanged and equal to Event 43;
- Overwrite digest unchanged and equal to Event 43;
- MOD top-level inventory unchanged and equal to Event 43;
- source archive identity stable;
- exact MO2 write-set matched;
- blocked process count remains zero.

## Still prohibited

Permanent MOD install, Formal Profile write/promotion, LOOT Apply/SetLoadOrder, xEdit write, Baseline replacement, Nexus automatic download, FOMOD automatic choice and AI write authority remain prohibited.
