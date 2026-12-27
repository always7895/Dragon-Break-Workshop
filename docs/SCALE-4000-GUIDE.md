# Scale guide: 1,500 to 5,000 mods

Start from a profile passing `VERIFY_PASS` at 1,500. Connect an AI model first if desired ([AI models](MODELS.md)).

1. Curate (direct non-Nexus sources first; Nexus 429 saves progress and reruns resume):

   ```powershell
   python -B tools/modops.py tier-expand --profile ModOps-Main --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply
   ```

2. Open `modops-nexus-click*.html`, click each link into `%USERPROFILE%\Downloads`, and let `go` match archives by hash (GraphQL, or REST with MO2 key on rate limit).
3. Step up by 500 across `config/tier-expansion.json` targets (`2000`, `2500`, `3000`, `3500`, `4000`, `4500`, `5000`) using the same `--size` in both commands:

   ```powershell
   python -B tools/modops.py go --profile ModOps-Main --size 2000
   python -B tools/modops.py doctor --profile ModOps-Main
   python -B tools/modops.py tier-expand --profile ModOps-Main --promote --size 2000 --execute
   ```

A failed `go` keeps installed mods and resumes on rerun. Stop on any crash `doctor` cannot explain.

---

## 繁體中文（1,500 擴充至 5,000 模組）

從通過 1,500 模組 `VERIFY_PASS` 的設定檔開始（AI 設定見 [AI models](MODELS.md)）。

1. **清單擴充**：執行 `tier-expand --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply`（遇 Nexus 限流自動存檔，重跑接續）。
2. **手動下載**：開啟 `modops-nexus-click*.html` 下載至 `%USERPROFILE%\Downloads`，由 `go` 驗證雜湊安裝。
3. **每次 +500 逐步驗證**：依 `config/tier-expansion.json`（`2000` 至 `5000`）逐步執行 `go --size <N>`、`doctor` 與 `tier-expand --promote --size <N> --execute`。

失敗會保留已裝模組供接續；`doctor` 無法解釋的當機請先停止排查。
