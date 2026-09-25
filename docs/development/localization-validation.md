# 本地化驗證：event95 zh-TW 覆蓋檢查

本文件僅描述介面與語意，**不構成執行授權**；原生（native）檢查與就緒狀態一律依循[原生驗證就緒說明](native-validation-readiness.md)。

## CLI 介面

`modops-localization-coverage-validate` 必填 `--policy`、`--inventory`、`--coverage` 三個旗標。退出碼：缺旗標（missing flags）exit 2；讀取／驗證錯誤（read/validation error）exit 1；成功（success）exit 0，並輸出：

```
LOCALIZATION_COVERAGE=PASS locale=zh-TW total=... translated=... approved_preserve=... coverage_percent=100
```

## 相關檔案

- [cmd/modops-localization-coverage-validate/main.go](../../cmd/modops-localization-coverage-validate/main.go)（CLI 進入點）
- [internal/localizationcoverage/coverage.go](../../internal/localizationcoverage/coverage.go)（覆蓋計算）
- [config/event95-zh-tw-localization-policy.json](../../config/event95-zh-tw-localization-policy.json)（政策檔）
- [schemas/event95-localization-source-inventory.schema.json](../../schemas/event95-localization-source-inventory.schema.json)（來源清單 schema）
- [schemas/event95-zh-tw-localization-coverage.schema.json](../../schemas/event95-zh-tw-localization-coverage.schema.json)（覆蓋 schema）

列出 JSON／schema 連結只是指向本專案檔案，**不代表**此工具依賴通用 JSON Schema engine。

## 原始清單 SHA 綁定

覆蓋清單的 `source_inventory_sha256` 必須等於**來源清單原始位元組**的大寫 SHA-256。即使 JSON 語意不變，格式或換行變更仍會改變綁定值。

## canonical 需求（不可縮減）

- 所需 origins 固定為 `base_game`、`official_content`、`mods`；
- 十個所需 surfaces 不可縮減（cannot be narrowed）；
- 比對與順序無關（order independent），清單內容以來源政策（source canonical policy）為準。

## translated 語意

`translated` 拒絕 source 與 target「空白修剪後等值」（whitespace-trim-equivalent）的條目；此為等值性檢查，**不是**一般英文偵測。

`translated` 目標亦須至少包含一個不屬於 Unicode 空白、控制字元（Cc）或格式字元（Cf）的 rune；例如只有 NUL、ESC、U+200B，或僅混合上述類別的字串，會回傳錯誤及零值報告。這項檢查不剝除或正規化字元；含格式字元的其他文字仍沿用既有規則。`approved-preserve` 的精確來源與理由規則不變。

這只是**文字內容存在性**的局部檢查，不保證其餘字元可見、有可用字形、符合台灣繁中語意，亦不判定內嵌控制字元或引擎替換是否安全。只有格式字元且符合既有規則的 approved-preserve 計數，仍不是實際顯示品質認證。

另由 [Alias／Global 檢查](../../internal/localizationcoverage/alias_global.go) 比對精確的 `<Alias=...>`、`<Global=...>` token：大小寫敏感、內容非空且限單行，內容不得含角括號或 CR／LF。來源與譯文的 token 字串及各自出現次數必須相同；可重排，不可遺失、新增、改名或減少重複次數。比對不做正規化，失配回傳錯誤及零值報告。

這是**局部 token 保留檢查**，不解讀引擎替換、修飾符或跳脫語意，也未涵蓋其他 placeholder／控制字元家族；不得視為完整 placeholder、glyph 或 runtime QA。

## approved-preserve 語意

`target_text` 必須與已解碼的來源字串完全相同，並提供非空白 `preserve_reason` 及已審查的條目。此處**不做空白正規化**。

## 政策位元組與描述性欄位

驗證器可直接接受儲存庫隨附的原始政策位元組，不必預先刪除描述性欄位。可選、具型別的描述性欄位 `target_language_name`、`player_visible_scope`、`non_player_visible_exemptions` **不授予任何權限**，僅供描述。

## 100% 覆蓋的意涵

`coverage_percent=100` 僅是所提供清單的覆蓋計數結果：非語意完成、非台灣用語（Taiwan terminology）完成、非 placeholder／glyph 完成、非 UI／runtime QA 完成，亦不代表所給清單是受信的真實完整清單（trusted real inventory completeness）。

## 執行環境

本說明屬 ALL_FALSE runtime：不觸及遊戲／profile，不啟用／安裝 mod，不套用 load-order，不公開發布（public release）。

另參見 [AGENTS.md](../../AGENTS.md) 與 [config/project-event-registry.json](../../config/project-event-registry.json)。
