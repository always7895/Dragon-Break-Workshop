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
