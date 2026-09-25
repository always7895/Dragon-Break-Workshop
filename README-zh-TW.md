# Skyrim ModOps

[English](README.md) · [文件總覽](docs/README.md)

透過 Mod Organizer 2 規劃、驗證並執行 Skyrim Special Edition MOD 清單作業的私人工具，涵蓋繁體中文在地化與執行階段 QA。目前原始碼樹**不是已取得正式資格的生產版本**，也不是安裝套件。

## 現行邊界

[AGENTS.md](AGENTS.md) 是唯一的專案契約。擁有者授權 Skyrim-ModOps 執行階段作業（`OWNER_FULL_SKYRIM_AUTHORIZED`），但須遵守 snapshot、rollback 與寫入後驗證規則。原生 DLL 變更維持鎖定、正式存檔維持保護，最終採認、合併與公開發布由擁有者決定。歷史 receipt 與舊版說明只是證據，不是現行程序。

## MOD 來源

候選來源可來自**任何社群或作者**，不限 Nexus Mods、GitHub。[來源政策](docs/MOD-SOURCE-POLICY.md)將來源開放與出處、授權、相容性及安全門檻分開處理。

## 從這裡開始

- [Agent 契約](AGENTS.md)：權限、角色、建置與測試指令、交付規則。
- [貢獻規則](CONTRIBUTING.md)：變更與驗證流程。
- [安全政策](SECURITY.md)：私下通報及匯出限制。
- [歷史說明](docs/history/README.md)：證據，不是現行程序。完整的汰舊前狀態保存在 tag `archive/pre-renewal-20260925`。

Go 模組沒有第三方模組相依。公開交付仍須另行完成乾淨匯出、隱私檢查與發布資格驗證。
