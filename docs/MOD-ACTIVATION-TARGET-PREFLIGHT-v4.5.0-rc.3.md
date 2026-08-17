# Skyrim ModOps TW v4.5.0 RC3 — Activation Target Preflight + LOOT Bridge Lock

RC1 begins the v4.5 activation line without granting Profile-write authority.

It performs only target-linked read-only checks:

1. Verifies the sealed v4.4.0 Final checkpoint using the retained Final Landing evidence.
2. Resolves the canonical Skyrim SE, MO2 and selected formal Profile.
3. Snapshots the formal Profile, Overwrite and MOD top-level inventory before and after the preflight.
4. Validates `modlist.txt`, `plugins.txt` and `loadorder.txt` for deterministic parsing and case-insensitive uniqueness.
5. Reserves a package-defined activation-qualification MOD name and proves the path and formal `modlist.txt` entry are absent.
6. Computes the prospective formal write-set. RC1 records only the future `modlist.txt` write; it performs no write.
7. Verifies exact accepted LOOT bridge bytes:
   - lootcli 1.8.0
   - libloot 0.29.6
   - Qt6Core.dll
   - `pluginListOutputPath` contract string.
8. Does not invoke LOOT candidate sorting in RC1 and never calls SetLoadOrder.

## RC1 hard boundary

```text
FORMAL_PROFILE_WRITE_AUTHORIZED=false
MOD_ACTIVATION_AUTHORIZED=false
LOOT_APPLY_SETLOADORDER_AUTHORIZED=false
CANDIDATE_SORT_EXECUTION_AUTHORIZED=false
REAL_MO2_WRITE_ATTEMPTED=false
CLOUD_AUTOMATIC_INVOCATION=false
```

The next phase may build an isolated activation qualification transaction only after the RC1 Windows Target Preflight artifact is accepted.


## RC1 installer regression closure

RC2 adds an exact package-local RC1 failure evidence lock and a Go-enforced build/config/PowerShell supervisor-policy version parity contract. RC1 failed before the v4.5 target preflight command executed and is not eligible for rerun.


RC3 note: `modlist.txt` accepts exactly `+`, `-`, and `*` writer prefixes; unknown prefixes remain fail-closed.
