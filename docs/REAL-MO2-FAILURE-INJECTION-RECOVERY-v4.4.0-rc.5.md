# v4.4.0 RC5 — Real MO2 Failure-Injection / Recovery Qualification

RC5 directly follows the accepted RC4 `PASS_ROLLED_BACK` Windows evidence.

## Scope

The only write-capable command is `v440-real-mo2-failure-injection`, exposed through the explicit launcher `Run-v440-RC5-Real-MO2-Failure-Injection.cmd`.

It uses only `fixtures/v440/synthetic-harmless-mod.zip` and runs eight fixed scenarios:

1. `AFTER_MOD_DIRECTORY_CREATION`
2. `AFTER_FIRST_FILE`
3. `EXTRACTION_HALFWAY`
4. `AFTER_COMPLETE_EXTRACTION`
5. `AFTER_CANARY_MODLIST_WRITE`
6. `VALIDATION_FAILURE`
7. `SIMULATED_PROCESS_INTERRUPTION`
8. `ROLLBACK_INTERRUPTION`

Every scenario must prove:

- accepted target preflight lock matched before the first MO2 write;
- observed MO2 writes stayed within the deterministic allowlist;
- source archive identity stayed stable during the scenario;
- owner-marked Canary MOD/Profile trees were removed;
- recovery journal was removed;
- Formal Profile, Overwrite, and top-level MOD inventory returned to accepted digests;
- blocked-process inventory was empty before and after;
- no Permanent MOD installation, Formal Profile write, or cloud call occurred.

`SIMULATED_PROCESS_INTERRUPTION` and `ROLLBACK_INTERRUPTION` must exercise the recovery path.

## Still prohibited

- Permanent MOD install
- Formal Profile write
- LOOT Apply / SetLoadOrder
- xEdit write
- Baseline / Checkpoint / current.json / LOCKED_MANIFEST replacement
- Nexus automatic download
- FOMOD automatic selection
- Installer EXE execution
- AI write authority or hard-gate override
