# AI models

Nothing has to be set. The toolkit finds the AI programs and local model servers of the PC by itself and uses them for translation, screen checks and small decisions. Without any of them, install, update and play still work; new text keeps its original language.

| Order | What | Found by |
|---|---|---|
| 1 | A signed-in subscription: Claude Code, Codex, Antigravity, Copilot CLI, Oh My Pi | the program and its own sign-in status |
| 2 | A local model, carried by Pi, OpenCode or Claude Code | servers on this PC: Ollama, LM Studio, llama.cpp, vLLM, Jan and others |
| 3 | The local server itself | the same servers |
| 4 | A paid model in a program that already holds your key (Codex, Claude Code, OpenCode, Oh My Pi) | the program; at most 20 calls a day |

Translation asks Claude Opus first. Every program is started without tools, extensions or file access. Programs that cannot be locked that way are listed with the reason in `config/model-presets.json` and are not used. The toolkit never signs in, enters a key or calls a paid service directly.

```powershell
python -B tools/modops.py models
python -B tools/modops.py models --test
python -B tools/modops.py models --use-backend codex-cli
python -B tools/modops.py models --diagnose
```

`--test` forgets what is remembered and asks every free AI one tiny question. `--use-backend auto` returns to the order above. `--diagnose` prints everything that was found, for support.

---

## 繁體中文說明

不需手動設定。工具會自動偵測這台電腦已登入的 AI 訂閱工具與本機模型伺服器，用於翻譯、遊戲畫面判讀與輔助決策。沒有任何 AI 時，安裝、更新與遊玩仍完全正常，僅新文字會暫時保留原文。

偵測順序：
1. 已登入的免費／既有訂閱（Claude Code、Codex、Antigravity、Copilot CLI、Oh My Pi）。
2. 經由 Pi、OpenCode 或 Claude Code 呼叫的本機模型伺服器（Ollama、LM Studio、llama.cpp、vLLM、Jan 等）。
3. 本機模型伺服器本身。
4. 已有金鑰的付費模型（每日上限 20 次）。

翻譯優先詢問 Claude Opus。每次呼叫皆以無工具、無檔案存取權限的安全模式啟動；無法如此鎖定的程式列於 `config/model-presets.json` 並停用。本工具絕不自動登入、輸入金鑰或直接呼叫付費 API。常用指令：`models` 檢視狀態、`models --test` 測試免費後端、`models --use-backend auto` 恢復預設順序、`models --diagnose` 輸出診斷資訊。
