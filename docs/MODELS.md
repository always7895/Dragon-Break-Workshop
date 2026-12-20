# Connecting AI models

Models are optional: install, update and launch work without one, and model-only steps are skipped with a log line. Setup commands write only the `models` section of `config/local-settings.json`. `DragonBreak.exe` > **Tools -> AI Models & Harnesses** runs the same commands.

```powershell
python -B tools/modops.py models --auto-detect   # local engines, cloud key presence, CLI harnesses
python -B tools/modops.py models --diagnose      # one next step per unavailable backend
python -B tools/modops.py models --use-backend agy
```

`--auto-detect` also finds the local `basalt` launcher (`:8001`) and the CPU System One servers (`/v1/systemone`, 0 MiB VRAM, kept running while Skyrim plays): `nemotron-decision` (`127.0.0.1:9931`, text decisions, choice job) and `piccolo-vl` (`127.0.0.1:9932`, vision + OCR, choice and vision jobs). Extra loopback nodes go in `MODOPS_SYSTEMONE_URLS` (comma-separated). Decisions fail over between running nodes; with none, model steps are skipped.

## Backends

- **Local (free):** loopback servers only (`http://127.0.0.1:<port>`), never sent an API key. `--discover` scans the known ports; add one with `--add-provider ollama|lm-studio|llamacpp|vllm|strata|abyss|tabbyapi|custom-local --model <id>`. Auto-detected `openai-compatible:<port>` backends stay off while Skyrim owns the GPU unless listed in `models.cpu_only_models`.
- **Cloud (paid):** `openai`, `anthropic`, `gemini`, `openrouter`, `deepseek`. Settings store only the key's environment variable name. Calls need both `allow_paid` in settings and `MODOPS_ALLOW_PAID_API=1` plus the key in the environment; otherwise the backend shows `PAID_API_BLOCKED`. `--no-allow-paid` records a provider without paid approval.
- **CLI harnesses (subscription):** `claude-cli`, `omp` (`omp --profile=modops login openai-codex`) and `agy`. Run `python -B tools/modops.py models --agy-canary --profile-dir <MO2 profile path>` once per agy version. Other CLIs (`pi`, `opencode`, custom) run read-only with their no-tools flags; shells and permission-skipping flags are refused.

## Jobs

Jobs `translate`, `vision`, `screen`, `triage` and `choice` each try their backends in order. `--jobs` on an add command puts that backend first; `--set-job JOB --backends B1,B2` replaces one order; `models.jobs` can pin a model per step.

## Flags

| Flag | Does |
| --- | --- |
| `--auto-detect` / `--discover` | Read-only sweep / local ports only |
| `--diagnose` | One next step per unavailable backend |
| `--use-backend B` | Put one backend first for every job it serves |
| `--add-provider P` / `--add-harness H` | Add a backend (`--name`, `--base-url`, `--model`, `--api-key-env`, `--allow-paid`, `--jobs`) |
| `--set-executable B --executable PATH` | Record a CLI path |
| `--remove B` | Remove a backend |
| `--test [--backend B]` | Send a tiny test prompt |
