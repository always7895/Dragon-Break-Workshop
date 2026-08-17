# v4.5.0 RC6 Test Executor Contract

The official Windows target action for RC6 is read-only.

1. Install the exact RC6 Desktop-test Delivery to a new `C:\Users\moon9\Desktop\test\ModOps-v450-RC6` target.
2. Require Installer/package/Supervisor/PowerShell and RC5 parent verification PASS.
3. Run only `Run-v450-RC6-Formal-Profile-Activation-Preflight.cmd`.
4. Return only `ModOps-v450-RC6-Formal-Profile-Activation-Preflight-*.zip`.

Do not install a real MOD, do not write `modlist.txt`, `plugins.txt`, `loadorder.txt`, or `archives.txt`, do not run LOOT Sort/Apply, and do not invoke AI/cloud providers.

RC6 must report `FORMAL_PROFILE_WRITE_AUTHORIZED=false`, `PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`, and `FORMAL_WRITE_TRANSACTION_AVAILABLE=false`.
