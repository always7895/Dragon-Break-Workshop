# Skyrim ModOps TW v4.5.0 RC12 DEV3

`0.2.0-preview.4.5.0.rc.12.dev.3` — **Event 62 Windows Evidence + Acceptance Seal Review**。

DEV3 延續 DEV2 的 exact Event 62 contract，但把「本機必須有 Go / git / gh」這個人工阻塞移除：新增 PowerShell 5.1 Windows evidence producer，可直接對**已建置完成的 exact RC11.1 package**執行 package verify、PowerShell compatibility、RC11 static failure regression、Event61/RC10 parent verify 與 RC11.1 read-only commit-path qualification，並自動組出 DEV2 verifier 所要求的三檔 Event 62 ZIP。

Windows evidence 入口：`Run-v450-RC11.1-Event62-Windows-Evidence.cmd <RC11.1-Package-Root> [Output-Directory]`。它要求 package version 必須精確為 `0.2.0-preview.4.5.0.rc.11.1`，所有 artifact 寫到 package root 之外，最後再次執行 package verification，防止 qualification 過程造成 package drift。

DEV3 另外新增 `Run-v450-RC12-DEV3-Event62-Seal-Review.cmd`。有效 evidence 只會得到 `event62-acceptance-seal-proposal.json` 與 `v450-rc11.1-windows-acceptance-lock.proposed.json`；proposal/lock candidate 會綁定 exact evidence SHA-256、size 與 qualification report SHA-256，但**不會**寫入 source acceptance lock、不會修改 pending state，也不提供 `--seal` / `--approve`。

Windows 開發入口：`Start-Here-v450-RC12-DEV3.cmd`。在真實 Event 62 evidence 尚未提供前，合法 gate 仍為 `BLOCKED_PENDING_EVENT62`。

安全邊界維持：`V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false`、`EVENT62_LOCK_CANDIDATE_COMMITTED=false`、`HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false`、`PRODUCTION_COMMIT_COMMAND_AVAILABLE=false`、`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`、`MOD_ACTIVATION=false`、`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`、`LOOT_CANDIDATE_SORT_AUTHORIZED=false`、`LOAD_ORDER_APPLY_AUTHORIZED=false`、`CLOUD_AUTOMATIC_INVOCATION=false`。

# Skyrim ModOps TW v4.5.0 RC12 DEV2

`0.2.0-preview.4.5.0.rc.12.dev.2` — **Event 62 Evidence Contract + Authorization Gate Preflight**。

RC12 DEV2 在 DEV1 的 fail-closed gate 上加入正式 Event 62 / RC11.1 Windows evidence contract。它只會驗證已由 RC11.1 Windows 測試執行器產生的 evidence ZIP，**不會**從 RC12 重跑 RC11.1 qualification，也不會因 evidence 驗證成功而自動 seal acceptance。

RC10 failure-injection 在 RC12 的 command dispatch 也已硬封鎖；即使舊 handler 原始碼仍保留作 regression/lineage 參考，RC12 binary 不可重新執行 Event 61 已採認的 RC10 matrix。Event 62 acceptance timestamp 另必須不早於 qualification timestamp。

Event 62 ZIP 必須只有三個 root member：`ARTIFACT-MANIFEST.json`、`formal-profile-activation-commit-path-qualification.json`、`event62-windows-acceptance.json`。Verifier 會綁定 RC11.1 candidate、Event 62、Event 61 / RC10 parent SHA `568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1`、8/8 matrix、2 recovery scenarios、`EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION`，並要求所有 production/rerun capability 仍為 false。

Windows 開發入口：`Start-Here-v450-RC12-DEV2.cmd`。Event 62 evidence 必須由人工明確提供給 `Run-v450-RC12-DEV2-Event62-Evidence-Verify.cmd <Event62-Evidence.zip>`；Start-Here 不會自動執行它。即使 verifier PASS，狀態也只能到 `READY_FOR_EXACT_EVENT62_SEAL_REVIEW`，且 `V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false`。

安全邊界仍為：`HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false`、`PRODUCTION_COMMIT_COMMAND_AVAILABLE=false`、`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`、`MOD_ACTIVATION=false`、`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`、`LOOT_CANDIDATE_SORT_AUTHORIZED=false`、`LOAD_ORDER_APPLY_AUTHORIZED=false`、`CLOUD_AUTOMATIC_INVOCATION=false`。

# Skyrim ModOps TW v4.5.0 RC12 DEV1

`0.2.0-preview.4.5.0.rc.12.dev.1` — **Production Formal Profile Write Authorization Gate Preflight**。

RC12 DEV1 是下一階段的 fail-closed 開發骨架，不是 production authorization。RC11 因 `SUPERVISOR_POLICY_VERSION_PIN_DRIFT` 永久拒絕；Event 61 / RC10 維持 immutable accepted parent；RC11.1 是 commit-path qualification corrective candidate，但 Event 62 Windows acceptance 尚未 sealed。

因此本版唯一合法 gate 結果是 `BLOCKED_PENDING_EVENT62`。它不接受 human authorization artifact、不提供 production commit command，也不會執行 RC10、Recovery、synthetic candidate、modlist transaction、Formal Profile write、MOD activation 或 LOOT apply。

安全邊界：`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`、`MOD_ACTIVATION=false`、`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`、`LOOT_CANDIDATE_SORT_AUTHORIZED=false`、`LOAD_ORDER_APPLY_AUTHORIZED=false`、`CLOUD_AUTOMATIC_INVOCATION=false`。

開發入口：`Start-Here-v450-RC12-DEV1.cmd`；preflight 命令：`Run-v450-RC12-DEV1-Authorization-Gate-Preflight.cmd`。

# Skyrim ModOps TW v4.5.0 RC11

`0.2.0-preview.4.5.0.rc.11` — **Formal Profile Activation Commit Path Qualification**。

RC11 以 Event 61 已採認的 RC10 Windows 證據 ZIP（SHA-256 `568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1`）作為 immutable parent。RC10、Recovery、synthetic candidate 與 modlist transaction 均不得重跑。

本版新增的是「證據綁定、唯讀」的正式 activation commit path qualification：驗證 RC10 8/8 failure/recovery matrix、2 個 recovery scenario、protected targets unchanged 與 production boundary，然後輸出 qualification report；**不對 MO2 執行 commit**。

Windows 起點：`Start-Here-v450-RC11.cmd`。正式資格驗證命令：`Run-v450-RC11-Formal-Profile-Activation-Commit-Path-Qualification.cmd`，必須由測試執行器在父鎖驗證完成後單獨執行。

安全邊界維持：`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`、`MOD_ACTIVATION=false`、`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`、LOOT sort/apply=false、cloud automatic invocation=false。

# Skyrim ModOps TW v4.5.0 RC10

`0.2.0-preview.4.5.0.rc.10` — **Formal Profile Activation Failure-Injection + Recovery Requalification**。

RC10 以 Event 60 的 RC9 Windows FAIL 作為 exact regression fixture，修正 RC9 在正常 rollback 已成功後仍由 deferred emergency cleanup 再次讀取已刪除 `modlist.before.bin` 的 double-cleanup 缺陷。RC9 不採認、不得重跑；真正的 Windows write parent 仍是已接受的 RC8 formal-profile activation canary。

RC10 重新執行相同 8 個正式 Profile activation injected-failure scenario；只有 `SIMULATED_PROCESS_INTERRUPTION` 與 `ROLLBACK_INTERRUPTION` 可使用 persisted-journal Recovery。每個 scenario 都必須回到正式 `modlist.txt`、Overwrite、MOD inventory 與 recovery/candidate artifact 的 accepted pre-transaction 狀態。

Production candidate installation、Production Formal Profile write、Production MOD activation、LOOT sort/apply、load-order apply 與 cloud calls 仍未授權。

Windows 官方入口：`Run-v450-RC10-Formal-Profile-Activation-Failure-Injection.cmd`。
