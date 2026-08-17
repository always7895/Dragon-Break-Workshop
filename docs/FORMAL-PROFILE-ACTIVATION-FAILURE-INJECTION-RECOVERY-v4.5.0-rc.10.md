# v4.5.0 RC10 Formal Profile Activation Failure-Injection + Recovery Requalification

RC9 extends the accepted RC8 formal-profile activation canary with deterministic failure injection and recovery qualification. It uses only the package-local harmless synthetic candidate already accepted by RC6/RC8. Production MOD activation remains prohibited.

## Windows qualification matrix

1. `AFTER_CANDIDATE_MOD_DIRECTORY_CREATION`
2. `AFTER_FIRST_CANDIDATE_FILE`
3. `AFTER_CANDIDATE_MOD_EXTRACTION`
4. `AFTER_FORMAL_TEMP_PREPARE`
5. `AFTER_FORMAL_MODLIST_REPLACE`
6. `VALIDATION_FAILURE_AFTER_FORMAL_ACTIVATION`
7. `SIMULATED_PROCESS_INTERRUPTION`
8. `ROLLBACK_INTERRUPTION`

Exactly scenarios 7 and 8 require persisted-journal recovery. Every scenario must finish with the original formal `modlist.txt` bytes restored, all candidate/recovery artifacts removed, the allowed MO2 write set respected, and Formal Profile / Overwrite / top-level MOD inventory equality preserved.

## Safety boundary

- Candidate repository canary install: qualification-only.
- Formal Profile write: qualification-only, `modlist.txt` only, mandatory rollback.
- Production candidate install: prohibited.
- Production Formal Profile write: prohibited.
- Production MOD activation: prohibited.
- LOOT candidate sort / Apply: prohibited.
- xEdit write: prohibited.
- Cloud automatic invocation: prohibited.

RC8 is an exact accepted Windows parent and must not be rerun.
