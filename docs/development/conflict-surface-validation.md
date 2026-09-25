# Event138 衝突表面驗證指南（conflict-surface-validation）

> 本文屬 DEVELOPMENT/PLANNING ONLY：僅描述介面與驗證流程，**不授權任何執行**。
> 模式為 ALL_FALSE / FREE_ONLY。

## 定位與範圍

- Event138 CLI 只讀取「六份已提供的 JSON 控制文件」，**不對實際 plugin／封存檔內容做掃描**。
- 不具備勝者選擇（winner selection）、patch 產生、遊戲／MO2 讀取、安裝、LOOT 或載入順序規劃／套用、runtime、promote 或 release 權限；上述事項全部分別獨立閘控。
- 記錄中繼資料一致性修復（record-metadata identity repair）在重試耗盡後仍為 deferred；不可宣稱已修復，亦不得重啟該作業。

## 必要參數（六個旗標）

來源：[main.go](../../cmd/modops-plugin-asset-conflict-surface/main.go)

| 旗標 | 用途 |
|---|---|
| `--event135-attestation` | Event135 capability／compatibility 證明文件 |
| `--event136-input` | Event136 batch-install planner 輸入文件 |
| `--event136-plan` | Event136 決定性 batch-install plan 文件 |
| `--event137-input` | Event137 installer／generator contract 輸入文件 |
| `--event137-contracts` | Event137 installer／generator contracts 文件 |
| `--input` | Event138 plugin／asset conflict 輸入文件 |

## 結束碼

- 缺少任一必要旗標：exit 2。
- 讀檔、build 或 encode 錯誤：exit 1。
- 成功輸出 JSON：exit 0。
- **重要**：exit 0 僅代表 CLI 執行成功；輸出中可能包含 `conflict_surface_admissible=false`，**不等於相容性 PASS**。

## 控制檔讀取（readStableRegularFile）

- 先以 Lstat 檢查為一般檔案且非 symlink；開啟後比對 identity（SameFile）與大小。
- 以 `MaxControlDocumentBytes+1` 上限讀取，讀完再執行最終 identity／大小／長度比對。
- `MaxControlDocumentBytes = 64<<20`，即**每檔 64MiB**；並非其他 CLI 的 16MiB，也不是總記憶體上限。
- 此機制**不是**路徑所有權、無競態（race freedom）或六檔原子快照的證明。

## BuildFromRaw 與重建

- 以提供的 135／136／137 輸入決定性地重建 Event137，將解碼結果與提供的 137 文件比較，並要求 `ContractSetAdmissible`。
- 這是決定性重建，**不是**獨立檢查點（checkpoint）驗證。
- `source_event137_document_sha256` 與 `input_document_sha256` 綁定各自的原始文件位元組；`source_event137_contract_set_sha256` 則引用已比對的 Event137 contract-set 雜湊，不是另一個原始文件雜湊。
- `conflict_surface_sha256` 是將輸出文件自身的 hash 欄位清空後，再由既有序列化函式計算的雜湊；不是直接對含該欄位的 CLI 顯示輸出做 SHA。

## 輸出欄位

`asset_conflicts`（classes：loose_loose／loose_archive／archive_archive）、`plugin_record_conflicts`、`risks`、`blocked_mods`、`global_blockers`、`counts`、`conflict_surface_admissible`、`safety`。

- 「相同（identical）」目前僅比較提供的 content／record SHA 字串，**不是**獨立讀取實際位元組，也非完整記錄中繼資料（record metadata）相等性。
- `conflict_surface_admissible=true` 僅當：不存在內容雜湊相異的 asset／plugin 衝突、無 blocked mods、無 global blockers。
- 該值**不保證**可信清單完整性、實際相容性或安全性。

## 相關來源

- [cmd/modops-plugin-asset-conflict-surface/main.go](../../cmd/modops-plugin-asset-conflict-surface/main.go)
- [internal/conflictsurface/types.go](../../internal/conflictsurface/types.go)
- [internal/conflictsurface/build.go](../../internal/conflictsurface/build.go)
- [internal/conflictsurface/strict_json.go](../../internal/conflictsurface/strict_json.go)
- [AGENTS.md](../../AGENTS.md)
- [native-validation-readiness.md](./native-validation-readiness.md)
