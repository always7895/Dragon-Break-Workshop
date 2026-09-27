# 自適應最佳可用方案政策

政策識別：`ADAPTIVE_BEST_AVAILABLE_POLICY`。

[文件總覽](../README.md) · [來源政策](../MOD-SOURCE-POLICY.md) · [開發契約](../../AGENTS.md) · [治理與權限](../PROJECT_GOVERNANCE.md)

## 目標與適用範圍

唯一長期目標是：最佳畫質、最佳穩定性、最佳效能、最佳相容性、完整繁中、最低維護負擔及可回滾。這是整體 modlist 的多目標選型方向，不是對所有指標同時達到絕對最大值的保證；必要取捨須有證據並明確揭露。

PBR、BFCO、特定動畫框架、材質系統、UI 或任何現有 MOD 都不是永久硬性方向。動畫、戰鬥、光影、材質、LOD、NPC、UI、繁中、音效、天候、物理及效能工具全部適用；不綁定品牌、作者、來源平台或框架。PBR 僅在當期整體評估仍是最佳可用選項時採用，不得為保留 PBR 犧牲更好的方案。

每一階段開始，以及重大版本、維護狀態、安全／相容性問題或新候選出現時，重新評估當時最新、成熟且適合整體 modlist 的方案。最新不等於最好；發布日期、人氣或宣傳不能代替成熟度及整合證據。不得因歷史偏好拒絕較佳新技術，也不為追新而無證據反覆更換。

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

記錄評估日期、版本、證據來源、上述各項結果、未知事項與取捨。比較順序不豁免安全、權利、相依性、成本或回滾門檻；繁中須評估實際字串、字型／字形、介面與相依內容，未知或部分覆蓋不得稱完整。無 runtime 權限時只能做規劃／來源證據評估，不得捏造實機畫質、效能或相容性 PASS。

## 重大替換前的必要評估

- **Dependency**：列出直接／間接相依、版本要求、被替換元件的所有消費者及必須同時遷移的項目。
- **Conflict**：評估 records、assets、scripts、行為、設定與 patch 互動；不能把單一 MOD 的優勢當作整體優勢。
- **Save-risk**：評估既有存檔、持久腳本／狀態及移除風險，區分可遷移、僅新遊戲適用與未知；不得假設卸載即安全。
- **Compatibility**：評估引擎／工具版本、各系統整合、繁中、效能與穩定性證據，以及剩餘 patch／維護成本。
- **Snapshot / rollback**：在重大變更前保留版本化 snapshot、設定／相依／patch 清單與必要的 byte/hash 綁定；明定還原材料、步驟、觸發條件及還原後驗證。規劃文件不等於已完成實際 snapshot 或 rollback 演練。

缺少關鍵證據或可用 rollback 時，不得把候選提升為已證明更佳的可執行替換。需要新遊戲或可能不可逆的方案應明示限制，不能對既有存檔直接套用。

## 自動演進與證據保留

在上述評估完成、證據顯示整體明顯較佳且符合當期權限後，Astra 可自動選擇替換、淘汰或重構舊規劃，不因舊框架品牌或歷史偏好要求保留。記錄採用理由、影響範圍、snapshot／rollback 與驗證結果；依唯一現行 MODEL_ROUTING 契約，由 Herdr 分派 Luna 做研究／盤點、Terra 做有界實作／診斷、Sol 做高風險或獨立審查；Astra 整合與最終驗收。禁止 Qwen-family 執行、備援及審查。

單一資格化階段內凍結被測版本與設定；版本、相依或內容改變時只重新資格化受影響範圍，不重跑無變更的既有 PASS，也不把舊 PASS 轉授給新 bytes。歷史 PBR／BFCO 等 receipts、失敗與 canaries 保留原樣：它們描述當時證據，不是未來必選清單。既有模型若不支援新方案，須另行有界修改與驗證，不能為選型偏好偽造符合既有 contract 的輸入或弱化回歸。

## 當期執行界線

本策略更新的是選型與規劃政策，不是 runtime 授權。實際權限依 AGENTS.md 的 active owner authorization 與 `config/project-event-registry.json` safety boundary 交集判定；此文件不再以歷史 ALL_FALSE 記錄覆蓋當期契約。FREE_ONLY、最大 paid spend **USD0** 不變。真實環境 snapshot／backup 本身也需要對應權限，不得以回滾準備為由繞過限制。

將來執行已評估替換仍必須有相符的 active authority、精確 scope、獨占 ownership、preflight、snapshot／rollback、post-write verification 及 replay safety。保留 `pipeline_not_autorun`、`live_write_prohibited`、Formal Profile／真實存檔保護與獨立 checkpoint 門檻。局部文件更新不是 accepted checkpoint；本政策不重啟已耗盡的 record-metadata lane，不改變 runtime／install／release DEFER。