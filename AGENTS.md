# v4.5.0 RC12 DEV3 Test Executor Contract

The RC12 DEV3 line exists to obtain and review exact Event 62 / RC11.1 Windows acceptance evidence without granting any production capability.

1. Event 61 / RC10 acceptance is immutable. RC10 failure-injection and Recovery reruns are prohibited.
2. RC11.1 commit-path qualification is version-pinned to the exact RC11.1 binary and is evidence-bound/read-only; RC12 must not rerun it.
3. `scripts/New-v450-RC11.1-Event62-Windows-Evidence.ps1` may run only against an exact RC11.1 package and may produce only the Event 62 evidence bundle outside that package root.
4. RC12 DEV3 may verify a returned Event 62 bundle and create a seal proposal / proposed lock. It must not commit a seal, mutate the pending state, or accept human production authorization.
5. A committed Event 62 acceptance lock is a later-revision action and requires the exact real Windows evidence bundle to be present and reverified.
6. Do not write a production MO2 Profile, activate a production MOD, run LOOT Sort/Apply, change load order files, or invoke cloud/AI providers automatically.

Required boundaries remain:
`V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false`,
`HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false`,
`PRODUCTION_COMMIT_COMMAND_AVAILABLE=false`,
`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`,
`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`,
`LOOT_CANDIDATE_SORT_AUTHORIZED=false`,
`LOAD_ORDER_APPLY_AUTHORIZED=false`, and
`CLOUD_AUTOMATIC_INVOCATION=false`.
