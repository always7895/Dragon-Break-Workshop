# AI models

Auto-detected with zero setup for translation, screen checks, and small choices. Without AI, install/update/play still work; new text stays in its source language.

Discovery order (configured in `config/model-presets.json`): signed-in subscription CLIs -> local servers (Ollama, LM Studio, llama.cpp, vLLM, Jan, etc.) via locked harness or direct HTTP -> already-configured paid CLI (at most 20 calls a day). Translation asks Claude Opus first. Every CLI runs locked without tools, extensions, or file access; harnesses that cannot be locked stay disabled in `config/model-presets.json`. The toolkit never signs in, enters keys, or calls paid APIs directly.

```powershell
python -B tools/modops.py models
python -B tools/modops.py models --test
python -B tools/modops.py models --use-backend codex-cli
python -B tools/modops.py models --diagnose
```

`--test` clears cache and probes every free backend; `--use-backend auto` restores default order; `--diagnose` dumps discovery details.

---

## 繁體中文說明

免手動設定，自動依 `config/model-presets.json` 偵測已登入訂閱 CLI、本機伺服器（Ollama、LM Studio、llama.cpp、vLLM、Jan 等）與既有付費 CLI（每日上限 20 次）；無 AI 時安裝與遊玩仍正常，僅新文字保留原文。翻譯優先 Claude Opus；所有呼叫皆鎖定無工具與無檔案存取，絕不自動登入或直連付費 API。常用指令見上方 `models` 範例。
