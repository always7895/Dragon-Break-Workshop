# Skyrim ModOps

[English](README.md) · [文件總覽](docs/README.md)

用於規劃 Skyrim MOD 操作、檢查輸入及蒐集驗證證據的開發工具。目前原始碼樹**不是已取得正式資格的生產版本**，也不是安裝套件。

## 現行邊界

權限以[現行登錄檔](config/project-event-registry.json)為準：執行階段安全旗標目前全部為 false。歷史能力、舊操作說明與開發測試通過，都不授權遊戲／Profile 操作或發布。

## MOD 來源

候選來源可來自**任何社群或作者**，不限 Nexus Mods、GitHub。[來源政策](docs/MOD-SOURCE-POLICY.md)將來源開放與出處、授權、相容性及安全門檻分開；來源中立的離線規劃不代表已實作下載器或取得執行權限。

## 從這裡開始

- [貢獻規則](CONTRIBUTING.md)：有界開發與必要檢查。
- [Agent 契約](AGENTS.md)、[專案治理](docs/PROJECT_GOVERNANCE.md)：政策與 checkpoint 流程。
- [安全政策](SECURITY.md)：私下通報及匯出限制。
- [歷史說明與勘誤](docs/history/README.md)：證據，不是現行操作程序。

Go 模組未宣告第三方模組相依，但不代表整個工作區沒有相依工具；詳見[維護依據](docs/development/documentation-maintenance.md)。公開交付仍須另行完成乾淨匯出、隱私檢查與發布資格驗證。
