# 歷史分類與勘誤 / Historical records

[返回文件總覽](../README.md)

以下分類涵蓋原有歷史／版本化文件；本次不搬移或改寫其原始位元組。舊文中的「Run」「allowed」「next」或 PASS 只描述當時範圍，不是現行操作程序。權限仍由[登錄檔](../../config/project-event-registry.json)及[契約](../../AGENTS.md)控制。

## 文件族群

| 位置／命名 | 用途與讀法 |
|---|---|
| [中文 RC 原文](README-zh-TW-rc-history.md)、[Changelog](../../CHANGELOG.md) | 各版本當時的變更與交付說明；保留原文，不當作最新版安裝指南 |
| `docs/*-v4.*.md` | MO2 canary、安裝／activation preflight、復原、Event62／89、sealed-source 與安全稽核等歷史紀錄；[RC6 packaging](../../packaging/README.md)同屬歷史描述 |
| [RC11 policy-parity failure](../RC11-POLICY-PARITY-FAILURE.md)、[RC2 failure regression](../V450-RC2-TARGET-PREFLIGHT-FAILURE-REGRESSION.md) | 不可刪除或改寫為通過的失敗證據 |
| [Event90 continuation](../EVENT90-AUTONOMOUS-DEVELOPMENT-CONTINUATION.md) | 常設開發授權的歷史來源；以目前契約收窄後的範圍執行 |
| `docs/PHASE_G_*.md` | admission、probe、離線／synthetic preflight 與 trace 計畫，不代表 Event182、runtime 或輸出寫入已獲授權 |
| [Takeover V3](../development/takeover-pipeline-v3.md)、[workflow chronology hardening](../development/workflow-chronology-timeout-hardening-v1.md) | 版本化開發工具／契約參考；須另驗來源、工具釘選、執行前提及證據，不因列出命令就可重跑 |

## 現行閱讀勘誤

- **歷史版本 ≠ 現行支援／資格。** RC 名稱、日期、套件驗證與歷史 release notes 不證明目前工作樹可安裝、發布或操作遊戲。安全支援承諾另見 [Security](../../SECURITY.md)。
- **Capability ≠ authority。** 舊 provider/pipeline 的 explicit-launch、hybrid-plan、local qualification 或 council 敘述不得越過現行政策；也不配置 coding-agent harness。現行代理執行規則在根契約。
- **已接受 Windows race ≠ 目前工具鏈完整。** 歷史 qualification 保留；執行前若工具雜湊變動、cleanup 不明或平台 lane 缺失，當次驗證仍受阻。不得直接換 pin 或沿用歷史 PASS。
- **配置事件 ≠ 完成事件。** Phase B 未補足的能力、Phase G 模型與 runtime 缺口依治理原狀保留，不把計畫或 synthetic 結果改稱實測。
- **舊路徑 ≠ 可重播路徑。** 歷史絕對路徑、內部識別碼及原始證據仍屬私人資料。需要引用時使用清楚的歷史標示；未另驗路徑、所有權與權限前不可重播。

法律文件、原始碼清單與 checksum ledger 不是可隨手重產的文件快取；不因精簡文件就刪除、改 pin 或宣稱它們已無消費者。
