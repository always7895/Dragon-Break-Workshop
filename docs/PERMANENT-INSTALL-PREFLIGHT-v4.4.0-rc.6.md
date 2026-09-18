# v4.4.0 RC6 — Permanent MOD Install Preflight

> **Historical capability reference, not a current execution procedure.** The [active registry](../config/project-event-registry.json) and [agent contract](../AGENTS.md) govern `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE`. The read-only target qualification below still accesses real MO2/Profile state and is not authorized under the current ceiling. Its historical plan PASS grants neither current execution nor write authority.

RC6 is a **read-only target qualification** stage. It does not install a MOD and
does not write the formal MO2 Profile.

## Parent

The direct parent is the accepted v4.4.0 RC5 Windows result. To prevent recursive
package growth, RC6 uses a compact attested checkpoint:

- exact RC5 Delivery / Win64 / Source / EXE SHA-256 pins;
- exact RC5 Build Validation and FINAL-SHA256SUMS bytes;
- exact Event 47 8/8 Real MO2 failure-injection Artifact bytes.

The full 125 MB RC5 Delivery is not re-embedded. Its cryptographic identity remains
pinned and cross-checked through the immutable release checkpoint.

## Scope

RC6 accepts only the package-local harmless synthetic archive. It:

1. revalidates the real MO2 / selected Profile identity;
2. proves the protected Profile, Overwrite and mods top-level inventory still match
   the accepted target;
3. binds archive bytes to the accepted deterministic install plan;
4. computes a deterministic prospective permanent MOD directory and complete write-set;
5. confirms that directory and the prospective modlist entry do not already exist;
6. performs read-only asset-provider conflict discovery for every planned payload path;
7. requires the synthetic candidate to contain no ESP/ESM/ESL plugin;
8. rechecks all protected hashes, source archive stability and blocked-process inventory.

## Explicitly unavailable

```text
PERMANENT_INSTALL_AUTHORIZED=false
FORMAL_PROFILE_WRITE_AUTHORIZED=false
WRITE_TRANSACTION_AVAILABLE=false
REAL_MO2_WRITE_ATTEMPTED=false
PERMANENT_MOD_INSTALL_ATTEMPTED=false
FORMAL_PROFILE_WRITE_ATTEMPTED=false
CLOUD_CALLS_MADE=false
```

A PASS only qualifies the **plan** for the next phase. It does not grant a write.
