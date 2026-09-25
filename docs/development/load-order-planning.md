# 載入順序候選與修補規劃（Event139）

本文為 `modops-load-order-candidate-patch-plan` 的開發／規劃用途介面說明。介面描述不等於執行許可；目前有效 runtime 權限維持 ALL_FALSE，成本政策為 FREE_ONLY。此介面不授予真實遊戲、插件或封存檔掃描、安裝、LOOT 執行、載入順序套用、修補檔產出、覆寫勝出者（winner）選擇或發布授權。

## 必要旗標（共 8 個）

| 旗標 | 用途 |
| --- | --- |
| `--event135-attestation` | Event135 能力／相容性認證文件 |
| `--event136-input` | Event136 批次安裝規劃器輸入文件 |
| `--event136-plan` | Event136 確定性批次安裝計畫文件 |
| `--event137-input` | Event137 安裝器／產生器合約輸入文件 |
| `--event137-contracts` | Event137 安裝器／產生器合約文件 |
| `--event138-input` | Event138 插件／資產衝突輸入文件 |
| `--event138-surface` | Event138 插件／資產衝突表面文件 |
| `--input` | Event139 載入順序候選與修補規劃輸入文件 |

任一旗標缺失時以 exit 2 結束；檔案讀取、建構或 JSON 編碼錯誤以 exit 1 結束；成功輸出 JSON 時以 exit 0 結束。exit 0 僅代表介面執行成功，JSON 仍可能描述不完整或不可受理的計畫，並非相容性 PASS。

## 輸入讀取限制

既有有界讀取器將每份控制文件上限設為 64 MiB（64<<20 位元組）；先檢查一般檔案且非符號連結，再比對開啟與讀取前後的檔案識別、大小及實際讀取長度。這不是總記憶體上限，也不是八份文件原子快照或無競態的證明。

## Event139 JSON 解碼邊界

[Event139 的直接解碼器](../../internal/loadorderplan/strict_json.go) 在 empty／size 檢查後、JSON 解析前拒絕無效 raw UTF-8，包括截斷序列、overlong encoding 與無效位元組；拒絕時回傳錯誤與零值 document。有效 ASCII／多位元組 UTF-8 不做正規化，輸入 bytes 保持不變，SHA256 綁定原始 bytes。

這項修正不改變 duplicate／noncanonical keys、unknown fields、trailing JSON 或既有 surrogate escape／字面 U+FFFD 行為，也不是完整 Unicode 規範驗證。此處的資格化範圍是直接 decoder 與其 controls，不代表八份文件的端到端 CLI／BuildFromRaw 資格化，更不授予 runtime／apply 權限。

## BuildFromRaw 語意

`BuildFromRaw` 依提供的上層文件重建 Event138、比對解碼輸出，並檢查 `safety` 宣告欄位是否符合預期值；不是實際相容性或安全性認證。這並非獨立檢查點、執行時資格驗證或認證。

## 插件審查要求

插件審查必須精確涵蓋所提供的規劃插件：預先採用 canonical 小寫識別、相符的 mod ID／content SHA、`review_completed=true` 與有效審查 SHA；`internal_masters`／`after`／`before` 等約束僅能引用規劃內插件。這些是輸入端斷言，並非獨立檢查或完整性證明。

## 相依圖與可受理性

相依圖形成拓撲候選；出現環會加入 `plugin_order_cycle` 阻擋器。`candidate_order_complete` 要求完整圖排序涵蓋所有提供的插件。`load_order_plan_admissible` 另要求 `patch_requirements`、`blocked_mods` 與 `global_blockers` 皆為零。完整候選不一定可受理，也不一定可安全套用。

## 輸出欄位

輸出含 `candidate_order`、`patch_requirements`、`advisories`、`blocked_mods`、`global_blockers`、`counts`、`candidate_order_complete`、`load_order_plan_admissible`、`safety` 與 `load_order_plan_sha256`。`patch_requirements` 是需求，不是已產出的修補檔或已選定的覆寫勝出者。

## 安全性欄位

`safety.load_order_planning_authorized=true` 僅描述此模型專用的規劃能力，不覆蓋目前政策上限，也不授權 runtime／apply。其他 runtime／apply／patch 權限欄位為 false。因此不可將整個 `safety` 物件概括為所有布林值皆 false。

## 信任界線

沿用衝突盤點的信任與記錄中繼資料（record metadata）限制；輸入雜湊及審查宣告不證明真實清單完整或記錄語意一致。中繼資料一致性修正仍為延期工作，本文不構成該修正或新的測試 PASS。

## 參考

- [conflict-surface-validation.md](conflict-surface-validation.md)
- [native-validation-readiness.md](native-validation-readiness.md)
- [main.go](../../cmd/modops-load-order-candidate-patch-plan/main.go)
- [types.go](../../internal/loadorderplan/types.go)
- [build.go](../../internal/loadorderplan/build.go)
- [AGENTS.md](../../AGENTS.md)

歷史性、非授權參考（不授予任何許可）：

- [PERMANENT-INSTALL-PREFLIGHT-v4.4.0-rc.6.md](../PERMANENT-INSTALL-PREFLIGHT-v4.4.0-rc.6.md)
- [PERMANENT-DISABLED-INSTALL-v4.4.0-rc.7.md](../PERMANENT-DISABLED-INSTALL-v4.4.0-rc.7.md)
