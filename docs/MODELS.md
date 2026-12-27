# AI models

Auto-detected with zero setup for translation, screen checks, and small choices. Without AI, install/update/play still work; new text stays in its source language.

| Order | Source | Discovery |
|---|---|---|
| 1 | Signed-in subscription: Claude Code, Codex, Antigravity, Copilot CLI, Oh My Pi | CLI auth status |
| 2 | Local model via Pi, OpenCode, or Claude Code | Local servers (Ollama, LM Studio, llama.cpp, vLLM, Jan, etc.) |
| 3 | Local server directly | Same local servers |
| 4 | Paid model in an already-configured CLI (Codex, Claude Code, OpenCode, Oh My Pi) | CLI; at most 20 calls a day |

Translation asks Claude Opus first. Every CLI runs locked without tools, extensions, or file access; harnesses that cannot be locked are disabled in `config/model-presets.json`. The toolkit never signs in, enters keys, or calls paid APIs directly.

```powershell
python -B tools/modops.py models
python -B tools/modops.py models --test
python -B tools/modops.py models --use-backend codex-cli
python -B tools/modops.py models --diagnose
```

`--test` clears cache and probes every free backend; `--use-backend auto` restores default order; `--diagnose` dumps discovery details.

---

## 繁體中文說明

免手動設定，自動偵測本機已登入訂閱工具與本機模型伺服器，用於翻譯、畫面判讀與決策；無 AI 時安裝與遊玩仍正常（僅新文字保留原文）。順序：1. 已登入免費訂閱（Claude Code、Codex、Antigravity、Copilot CLI、Oh My Pi）→ 2. 經由 Pi／OpenCode／Claude Code 呼叫本機伺服器（Ollama、LM Studio、llama.cpp、vLLM、Jan 等）→ 3. 本機伺服器本身 → 4. 已有金鑰的付費模型（每日上限 20 次）。翻譯優先 Claude Opus；所有呼叫皆鎖定無工具與無檔案存取（停用清單見 `config/model-presets.json`），絕不自動登入或直連付費 API。常用指令：`models`、`models --test`、`models --use-backend auto`、`models --diagnose`。
