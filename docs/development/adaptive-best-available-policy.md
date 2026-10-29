# 自適應最佳可用方案政策

政策識別：`ADAPTIVE_BEST_AVAILABLE_POLICY`。

[專案說明](../../README.md) · [來源政策](../MOD-SOURCE-POLICY.md) · [開發契約與權限](../../AGENTS.md) · [新清單規劃器](../NEW-MODLIST-PLANNER.md)

## 目標與適用範圍

目標：整體 modlist 的畫質、穩定性、效能、相容性、完整繁中、低維護負擔與可回滾。不是所有指標同時絕對最大；取捨須揭露證據。

動畫、戰鬥、光影、材質、LOD、NPC、UI、繁中、音效、天候、物理與效能工具均適用。不綁品牌、作者、平台、PBR、BFCO 或既有框架；不能為保留舊方案犧牲較佳選項。

每階段及重大版本、維護／安全／相容性變動或新候選出現時重評。最新、人氣與宣傳不代表成熟或整合證據；不因偏好拒絕新技術，也不為追新無證據換模組。

## 比較順序

使用相同整體 modlist、目標環境與明確版本／設定假設比較現行方案及候選，依序評估：

1. 品質。
2. 穩定性。
3. 相容性。
4. 效能。
5. 維護／更新狀態。
6. patch 複雜度。
7. 繁中支援。
8. 視覺／玩法整體一致性。

記錄評估日期、版本、證據來源、上述各項結果、未知事項與取捨。比較順序不豁免安全、權利、相依性、成本或回滾門檻；繁中須評估實際字串、字型／字形、介面與相依內容，未知或部分覆蓋不得稱完整。未經 runtime 驗證時只能做規劃／來源證據評估，不得捏造實機畫質、效能或相容性 PASS。

`plan-new-modlist` 依此順序逐項比較候選的審查分數，不看名稱、框架或人氣；分數完全相同時不自動決定，須以 pin、排除或有證據的審查差異處理。

S4 `select-candidates` applies the same lexicographic order to summed evidence scores across required categories, subject to exact S1/S1b binding and measured baseline/variant resource ceilings. Missing compatibility, operation rights, installation safety, pagefile or per-volume peak costs excludes; an exact feasible-set tie selects neither without an eligible owner pin. Its `SELECTED_UNSEALED` proposal binds options and projections, not tool manifests, installation permission or runtime acceptance. See the [S4 request contract](../NEW-MODLIST-PLANNER.md#hardware-bound-selection-proposal-s4).

## 重大替換前的必要評估

- **Dependency**：列出直接／間接相依、版本要求、被替換元件的所有消費者及必須同時遷移的項目。
- **Conflict**：評估 records、assets、scripts、行為、設定與 patch 互動；不能把單一 MOD 的優勢當作整體優勢。
- **Save-risk**：評估既有存檔、持久腳本／狀態及移除風險，區分可遷移、僅新遊戲適用與未知；不得假設卸載即安全。
- **Compatibility**：評估引擎／工具版本、各系統整合、繁中、效能與穩定性證據，以及剩餘 patch／維護成本。
- **Snapshot / rollback**：在重大變更前保留版本化 snapshot、設定／相依／patch 清單與必要的 byte/hash 綁定；明定還原材料、步驟、觸發條件及還原後驗證。規劃文件不等於已完成實際 snapshot 或 rollback 演練。

缺少關鍵證據或可用 rollback 時，不得把候選提升為已證明更佳的可執行替換。需要新遊戲或可能不可逆的方案應明示限制，不能對既有存檔直接套用。

## 自動演進與證據保留

評估完成、證據顯示整體明顯較佳且符合當期權限時，控制者可自動替換、淘汰或重構舊規劃。記錄理由、影響、snapshot／rollback 與驗證；審查、分工及 `FINAL_ACCEPT` 委派與驗收門檻一律依 AGENTS.md 的 Roles／Authority，不由本政策授權。

單一資格化階段內凍結被測版本與設定；版本、相依或內容改變時只重新資格化受影響範圍，不重跑無變更的既有 PASS，也不把舊 PASS 轉授給新 bytes。歷史 PBR／BFCO 等 receipts、失敗與 canaries 保留原樣：它們描述當時證據，不是未來必選清單。既有模型若不支援新方案，須另行有界修改與驗證，不能為選型偏好偽造符合既有 contract 的輸入或弱化回歸。

## 當期執行界線

本策略是選型與規劃政策，本身不是 runtime 授權。實際權限以 AGENTS.md 的 Authority、Cost 與 Runtime safety 為準；FREE_ONLY、最大 paid spend **USD0** 不變。

執行已評估的替換仍須 snapshot、rollback 路徑、有界執行、寫入後驗證及適用的 runtime 驗證，並保留 `pipeline_not_autorun`、MO2 寫入時的獨占 ownership、replay safety 與正式存檔保護。局部文件更新不是 accepted checkpoint；規劃結果（包括 `plan-new-modlist` 的 SELECTED）也不是下載、安裝或 runtime 授權。
