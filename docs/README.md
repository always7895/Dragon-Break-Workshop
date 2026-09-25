# 文件總覽 / Documentation

[專案簡介](../README-zh-TW.md) · [English overview](../README.md)

本索引只協助導航，不新增權限。現行權限、角色與交付規則只以 [AGENTS.md](../AGENTS.md) 為準；歷史 PASS、舊登錄檔與產品介面都不是發布授權。完整的汰舊前狀態保存在 tag `archive/pre-renewal-20260925`。

## 依任務閱讀

| 目的 | 文件 | 性質 |
|---|---|---|
| 參與開發 | [Contributing](../CONTRIBUTING.md) | 現行開發與驗證規則 |
| 理解繁中覆蓋檢查 | [Localization validation](development/localization-validation.md) | 必要輸入、字串規則與 PASS 的限制；不代表實際翻譯 QA 完成 |
| 理解衝突盤點（非修補） | [Conflict surface](development/conflict-surface-validation.md) | 六份 JSON 輸入、64 MiB／檔及 admissible 的界線；不選 winner、不產生 patch |
| 理解載入順序候選（非套用） | [Load-order planning](development/load-order-planning.md) | 八份 JSON 輸入、完整候選與可接受計畫的區別；patch 需求不是修補檔 |
| 確認政策與 checkpoint | [AGENTS](../AGENTS.md) | 唯一現行契約；[Governance](PROJECT_GOVERNANCE.md) 為歷史機器鏡像與證據脈絡 |
| 代理作業程序 | [project-maintenance skill](../.claude/skills/project-maintenance/SKILL.md) | 文件、技能、交接與汰舊流程；Claude Code 與 Pi 共用 |
| 執行遊戲 QA | [skyrim-runtime-qa skill](../.claude/skills/skyrim-runtime-qa/SKILL.md) | 透過 MO2 啟動 QA profile、鍵盤操作、存讀檔、截圖與正式存檔保護檢查 |
| 通報安全問題 | [Security](../SECURITY.md) | 私下通報及發布限制 |
| 理解精簡策略 | [Maintenance rationale](development/documentation-maintenance.md) | 最新來源、覆核範圍與未採用項目 |
| 選擇／替換 MOD 與框架 | [自適應最佳可用方案](development/adaptive-best-available-policy.md) | 每階段重新比較，不固定 PBR／BFCO／品牌；重大替換須風險評估及 snapshot／rollback，權限不擴張 |
| 評估 MOD 來源 | [不限社群的來源政策](MOD-SOURCE-POLICY.md) | 任何社群可提候選；出處、權利、安全與 adapter 支援仍分開驗證 |
| 承接後續開發 | [Native-validation readiness](development/native-validation-readiness.md) | 本機 Go 回歸已恢復；其餘資格與歷史 cleanup 原因仍須區分 |
| 檢視 Windows CI 條件 | [Development runner](SELF-HOSTED-RUNNER-WINDOWS-DEVELOPMENT.md) | 已備妥 runner 的限制，非安裝程序 |
| 理解產品模型介面 | [Provider routing](PROVIDER-ROUTING.md)、[Supervisor pipeline](SUPERVISOR-PIPELINE.md) | 版本化參考，不配置目前代理或授權呼叫 |
| 檢視尚未完成的出版失敗處理 | [Artifact failure contract](ARTIFACT-PUBLICATION-FAILURE-CONTRACT.md) | 診斷與第二次移動失敗保留為局部實作；完整契約與獨立資格未完成 |
| 查找舊版本、Phase G 或驗證工具說明 | [歷史分類與勘誤](history/README.md) | 保留證據；不得直接重播 |
| 查閱版本紀錄 | [RC4 Notice](../NOTICE.md)、[Changelog](../CHANGELOG.md) | 歷史資料，不是現行資格清單或授權條款 |

## 維護方式

README 只保留定位與入口；現行規則在契約／治理維護，歷史限制在原紀錄保留。新增或變更文件時同步此索引及受影響的綁定，避免在多處複製即時測試總數、HEAD、費用餘額或硬編碼 predecessor。

目前不提供可直接執行的遊戲安裝／調校教學。文件更新、原始碼驗證、獨立 checkpoint 採認與公開交付是不同狀態，不能互相代替。
