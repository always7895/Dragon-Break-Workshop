# Skyrim ModOps TW v4.5.0 RC4 — Isolated Activation Qualification Transaction

## Parent Gate

RC4 requires the exact Event 53 RC3 Windows acceptance artifact:

- `ModOps-v450-RC3-Activation-Target-Preflight-20260816-210007.886.zip`
- 10,072 bytes
- SHA-256 `9AC6F507CACE0D79CC58D807B04EFB1E629231589C1879D1D6E9354552892D58`
- RC3 report `passed=true`
- MOD list: 209 entries, including 8 official MO2 `*` foreign entries
- LOOT bridge exact identity: PASS
- protected target equality: PASS
- MO2 writes: none

## Qualification write scope

RC4 derives the already accepted qualification MOD name and a matching disposable Profile name. Only those owned paths may be created. The selected formal Profile is read-only.

The package-local harmless archive remains `fixtures/v440/synthetic-harmless-mod.zip` (852 bytes, SHA-256 `C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF`). The disposable Profile clone excludes both `saves` and `_saves`.

The disposable `modlist.txt` must preserve the accepted official MO2 grammar and add exactly one enabled `+_ModOpsActivationQualification-...` record. `plugins.txt` and `loadorder.txt` are copied but never changed.

## PASS contract

A successful Windows qualification requires:

- accepted RC3 target lock matched before first write;
- archive content/install plan lock matched;
- exact LOOT bridge identity matched;
- exact precomputed MO2 write set matched;
- disposable modlist parses with zero problems and exactly one enabled qualification entry;
- qualification MOD/Profile removed;
- recovery journal removed;
- formal Profile / Overwrite / MOD top-level inventory return to their accepted RC3 digests;
- source archive identity remains stable;
- no formal Profile write, production activation, LOOT candidate sort, load-order apply, or cloud call;
- `TRANSACTION_RESULT=PASS_ROLLED_BACK`.

## Rollback hardening

- Recursive cleanup requires an exact `modops.v450-activation-owner.v1` marker with the current RC4 version, transaction ID and artifact kind.
- Symlink/reparse content is rejected before recursive removal.
- A root created before its owner marker exists may only be removed with non-recursive `os.Remove`, so a non-empty unowned tree is never recursively deleted.
- Every directory traversed while cloning the disposable Profile is revalidated as a real non-reparse directory.
