# FSMP 4.1.1 — 繁中選單資料候選

**LOCAL_DATA_CHECK_PASS / NOT_INSTALLED / NOT_RUNTIME_QUALIFIED**。

[zh_tw.json](zh_tw.json) · [非執行式安裝準備](preparation.json) · [字形需求](glyph-requirements.json) · [上游授權原文](LICENSE.upstream.txt) · [版本／相容性研究](../../../docs/planning/modlist-runtime-support-2026-09-14.md)

這是針對 FSMP v4.1.1 公開英文 catalog 的 repo-only 翻譯準備，不是採用 FSMP 的決定。若整體 modlist 選型不採用 FSMP，便不安裝本候選。未讀取遊戲、MO2、存檔或當期 MOD 檔案。

## 已完成的資料工作

- 來源：[DaymareOn/hdtSMP64 v4.1.1 en.json](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/configs/localization/en.json)，Git blob `d7bd4bddf76511df96306443f4826c392c51a4a0`，原始 12073 bytes。
- 四個各 36-key 的來源切片由 Qwen 翻譯；Astra 逐項覆核並指定 18 處窄修正，包含把 physics culling 說清楚為減少模擬中的 NPC，而非刪除角色，以及翻譯 gear/player 等一般標籤。
- 候選保留 **144/144 個 source keys**及原始 key 順序；檢查 UTF-8、JSON/string 形狀、重複／缺漏 keys、數值、格式符、ASCII %、換行及指定 technical tokens。
- 七個刻意保留的原文值是 `ERP` 與六個 console command：`smp reset`、`smp list`、`smp detail`、`smp QueryOverride`、`smp report`、`smp report gear`。它們是識別符，不是漏譯；指令說明已翻譯。
- 首次資料檢查把 `% of` 的散文百分比誤辨成 printf `% o`。保留原 FAIL，將這份固定 catalog 的四個百分比案例明確分為兩個 literal-% 與兩個 `%d` 後修正一次；沒有改動正確翻譯以迎合錯誤 checker。上游 UI 的 tooltip 使用 `SetTooltip("%s", tr(...))`，也支持此區分。

這裡的 144/144 是 **固定英文檔的 key coverage**，不是完整遊戲繁中百分比，也不是所有 FSMP 動態輸出、字型或畫面測試已通過。

後續 [publisher metadata](../../../docs/planning/modlist-publisher-observations-2026-09-14.md) 的 en.json、ModuleConfig.xml、LICENSE 宣告 SHA256 與已凍結 source 相符；沒有因此重跑翻譯資料 PASS。這只是 source-to-published-metadata 對應，並未下載／檢查 archive 本體，也未驗證實際 binary、font 或 installed asset winner。

## Loader / 安裝準備，不是現在的操作指令

上游 [Localization.cpp](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/src/UI/Localization.cpp) 的相對語言資料目錄為 `data/skse/plugins/hdtSkinnedMeshConfigs/localization`。候選名稱是小寫 `zh_tw.json`；loader 的 locale override 預期 **`zh_tw`（底線）**，不是任意等價的 `zh-TW`。來源沒有把連字號轉成底線的正規化。

Auto 跟隨遊戲語言；`chinese` 變成 `zh`，可能先選已排序的 `zh_cn`。日後若獲准採用，需核對實際選到 `zh_tw`，不能只看到「中文」就宣稱繁中。語言下拉選單來源預期顯示 `中文 (zh_tw)`；這不是已觀察的 UI 結果。

上游 [UI source](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/src/UI/FSMPMenu.cpp) 說明：選語言會寫入 `userConfigs.json`，left navigation labels 要到下一次 game launch 才重新註冊；可用語言清單也會在 session 內快取。不得把語言切換、slider、reset 或 report 按鈕當成無副作用的 read-only 測試。

現在不執行上述安裝、設定變更、重啟、report 或 runtime 操作；相關 lane 為 **BLOCKED_BY_ACTIVE_CEILING**。

## 未完成／必須保留的 QA gates

1. 實際 FSMP binary、所選 runtime／SKSE／SKSE Menu Framework 版本與其 font/export 能力尚未資格化。
2. `glyph-requirements.json` 只列此候選**翻譯值**需用的 codepoints，不能證明任何 font 真的涵蓋它們；不含整個 modlist 的 NPC 名稱、icon font 或其他動態內容。
3. 仍需繁中字形、字距、截斷、換行、字級、搜尋輸入、tooltip／left navigation 的實際 QA。來源的自動 label-width 設計不是實測保證。
4. 原生 locale 名稱、原始 log／console／validator output 及外部 strings 並不全經過此 dictionary；本檔不會翻譯 `TextUnformatted` 顯示的診斷內容。不得稱整個 FSMP UI 已完全繁中。
5. 舊 FSMP MCM ESP 的 save-preserving stub 是獨立 migration gate；新選單已有翻譯不等於可安全刪除舊 ESP。
6. 真正套用前須保留 exact original translation/assets/settings 的 snapshot／rollback，確認 overwrite owner；沒做實際 snapshot，也沒做 rollback rehearsal。

## Attribution / license / release

Derived from FSMP `en.json`, upstream **DaymareOn/hdtSMP64 and contributors**, tag v4.1.1. 本目錄保留上游 repository 的 GPL-3.0 license 原文，且新檔明確標為本地翻譯候選；未作公開散布或整包重授權認定。未複製或取得 FSMP DLL、fonts、MOD archives，未下載任何付費內容。正式 redistribution／release 仍 DEFER，須維持來源、授權及專案 privacy/release gates。

Private provenance/checks：`.pi/autopilot-v2/modlist-optimization-v2/source-bindings.json`、`translation-data-review.json`、原始失敗、translation-preimages 與 Qwen evidence。既有 UTF-8/native PASS 未重跑。
