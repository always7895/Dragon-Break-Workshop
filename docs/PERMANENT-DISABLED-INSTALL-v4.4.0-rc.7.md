# v4.4.0 RC7 — Permanent Disabled-MOD Install Engine

> **Historical capability reference, not a current execution procedure.** The [active registry](../config/project-event-registry.json) and [agent contract](../AGENTS.md) govern `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE`. Disabled-MOD installation, real-target qualification/failure injection, uninstall and recovery below are historical capabilities, not current access, mutation, installation or deletion permission.

## Scope

RC7 completes the v4.4.0 archive-install vertical slice at the **MO2 mods repository** boundary. A successful production install persists a new MOD directory, but deliberately does not activate it in any formal Profile.

## Qualification gate

The package-local synthetic archive is installed into the real MO2 `mods` repository as a reserved qualification MOD. RC7 validates the complete tree and ownership receipt, proves that only the expected top-level MOD was added, then removes it. It then executes eight injected failures; all must restore the original MOD inventory, and `SIMULATED_PROCESS_INTERRUPTION` plus `ROLLBACK_INTERRUPTION` must use recovery.

The resulting qualification ZIP is bound to the exact RC7 `ModOpsSupervisor.exe` SHA-256 and `PACKAGE-MANIFEST.json` SHA-256. A successful qualification also writes a per-user local qualification lock containing the exact qualification ZIP SHA-256/size and target identity. Production install rejects a qualification from any other bytes or without the matching local lock.

## Production install

Required inputs: local archive, exact SHA-256, one Windows-safe MOD name, qualification artifact, exact confirmation. The archive is securely staged, its deterministic plan is recomputed, and the engine writes to `_ModOpsStage-<txid>` below the canonical MO2 mods root before same-volume rename to the final MOD directory.

Final tree includes `.modops-owner.json` and `.modops-install.json`. The receipt records every payload file size and SHA-256 and marks activation state `DISABLED_NOT_IN_FORMAL_MODLIST`.

## Uninstall and recovery

Uninstall refuses if the formal modlist references the MOD, if ownership metadata is missing, if any tracked file changed, or if any untracked file exists. Removal must change the MOD top-level inventory by exactly one owned directory while Profile and Overwrite remain unchanged.

Recovery journals are confined to the canonical per-user SkyrimModOpsTW transaction directory. The journal schema binds the accepted canonical `mods_root`; `stage_path` must equal `<mods_root>/_ModOpsStage-<transaction_id>` and `final_path` must equal `<mods_root>/<mod_name>`. Recovery independently re-derives and verifies those paths before removing only trees carrying the exact matching owner transaction ID/artifact kind.

## Not in v4.4.0

Formal Profile activation, load-order/plugin enablement, FOMOD choice, installer executable execution, auto-download, LOOT Apply and xEdit writes are not implemented or authorized.
