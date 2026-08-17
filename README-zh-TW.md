# Skyrim ModOps TW v4.5.0 RC11.1

`0.2.0-preview.4.5.0.rc.11.1` — **Formal Profile Activation Commit Path Qualification — Policy Parity Corrective Candidate**。

RC11 在交付後 source-level 稽核中被判定 `STATIC_FAIL_CLOSED / SUPERVISOR_POLICY_VERSION_PIN_DRIFT`：Go `buildinfo` 已升至 `rc.11`，但 `config/supervisor-policy.json` 與 Windows PowerShell 5.1 compatibility gate 仍鎖在 `rc.10`。RC11 **不得執行 Windows target acceptance**，也不得作為任何後續 acceptance parent。

RC11.1 修復 Go / packaged policy / PowerShell 5.1 三方版本 identity parity，並新增實際 package-root parity test、RC11 static-failure regression lock、RC10 Event 61 acceptance verifier 邊界測試，以及 RC11.1 Windows launcher contract。

正式 Windows 起點：`Start-Here-v450-RC11.1.cmd`。它只執行 package/self-test、RC11 failure regression lock 與 Event 61 / RC10 accepted-parent verification；commit-path qualification **不自動執行**。需要測試時再單獨執行 `Run-v450-RC11.1-Formal-Profile-Activation-Commit-Path-Qualification.cmd`。

安全邊界不變：`PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false`、`MOD_ACTIVATION=false`、`PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false`、LOOT sort/apply=false、cloud automatic invocation=false。RC10、Recovery、synthetic candidate、modlist transaction 均不得重跑。

# Skyrim ModOps TW v4.5.0 RC11 — REJECTED PRE-TARGET

`0.2.0-preview.4.5.0.rc.11` — **Formal Profile Activation Commit Path Qualification（拒絕執行）**。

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
