# Scale guide: 1,500 to 4,000 mods

Start from a profile that passes `VERIFY_PASS` at 1,500. Connect a model first if you want one ([AI models](MODELS.md)).

1. Curate. Direct non-Nexus sources come first. A Nexus 429 saves progress and stops, and a rerun resumes.

   ```powershell
   python -B tools/modops.py tier-expand --profile ModOps-Main --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply
   ```

2. Click the links on `modops-nexus-click*.html` and leave the archives in `%USERPROFILE%\Downloads`; the next `go` matches them by hash (Nexus GraphQL, or REST with the MO2 key when GraphQL is rate limited).
3. Grow 500 at a time. Run these for 2000, then repeat with 2500, 3000, 3500 and 4000 in both `--size` values:

   ```powershell
   python -B tools/modops.py go --profile ModOps-Main --size 2000
   python -B tools/modops.py doctor --profile ModOps-Main
   python -B tools/modops.py tier-expand --profile ModOps-Main --promote --size 2000 --execute
   ```

A failed `go` keeps installed mods and the next `go` resumes. Stop on any crash `doctor` cannot explain.

---

## 繁體中文說明（從 1,500 擴充至 4,000 模組）

請從已通過 1,500 模組 `VERIFY_PASS` 的設定檔開始；若需要 AI 翻譯或畫面判讀，請先確認模型設定（[AI models](MODELS.md)）。

1. **清單擴充（優先使用非 Nexus 自動來源）**：執行 `tier-expand --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply`；遇 Nexus 限流會自動保存進度，重跑即可接續。
2. **手動點擊下載**：開啟生成的 `modops-nexus-click*.html` 並將檔案存至 `%USERPROFILE%\Downloads`，下一次 `go` 會依雜湊自動比對安裝。
3. **每次增加 500 模組逐步驗證**：依序以 `2000`、`2500`、`3000`、`3500`、`4000` 執行 `go`、`doctor` 與 `tier-expand --promote --execute`。

中途失敗會完整保留已安裝的模組，下次重跑自動接續；若 `doctor` 出現無法解釋的當機請先停下排查。
