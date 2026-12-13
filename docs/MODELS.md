# Connecting AI models

Dragon Break Workshop can use AI models to translate text, judge screenshots,
triage crash logs and answer yes/no choices. This page shows how to connect one
after you download the toolkit.

## 1. Models are optional

Install, update and launch work with no model at all. Without one, the
toolkit skips model-only steps and says so in its log. Connect a model only
if you want those extras.

All setup commands below write only the `models` section of
`config/local-settings.json`. Your other settings stay as they are.

In `DragonBreak.exe`, open **Tools -> AI Models & Harnesses** to do the same
with buttons. The dialog runs `python tools/modops.py models` with the flags
listed in section 6. In a terminal, `tools/modops_models.py` and
`tools/modops.py models` take the same setup flags.

See what is connected and what to do next:

```powershell
python -B tools/modops_models.py              # table of backends
python -B tools/modops_models.py --diagnose   # one next step per unavailable backend
```

## 2. Local model (free, stays on your PC)

Start your local server first: Ollama, LM Studio, llama.cpp (`llama-server`)
or vLLM. Then find it:

```powershell
python -B tools/modops_models.py --discover
```

This scans ports 11434, 1234, 8080, 8000, 8095 and 5000 on 127.0.0.1 and lists
the models each server reports. Add one with a preset:

```powershell
python -B tools/modops_models.py --add-provider ollama --model qwen2.5:14b --jobs translate screen
python -B tools/modops_models.py --add-provider lm-studio --model <id from --discover>
python -B tools/modops_models.py --add-provider llamacpp --model <id>
python -B tools/modops_models.py --add-provider vllm --model <id>
```

Custom inference engines have presets too. Each one runs on any loopback
port: override the port with `--base-url`.

| Preset | Default endpoint | Notes |
| --- | --- | --- |
| `strata` | `http://127.0.0.1:8080/v1` | Also serves the Anthropic API: add `--protocol anthropic --base-url http://127.0.0.1:8080` |
| `abyss` | `http://127.0.0.1:8095/v1` | Vision capable |
| `tabbyapi` | `http://127.0.0.1:5000/v1` | Text only |
| `custom-local` | `http://127.0.0.1:8080/v1` | Any other OpenAI, Anthropic or Ollama engine (vLLM, llama.cpp, Project Maya) |

```powershell
python -B tools/modops_models.py --probe-url http://127.0.0.1:8080 --protocol anthropic
python -B tools/modops_models.py --add-provider strata --name strata-a --protocol anthropic --base-url http://127.0.0.1:8080 --model <id>
python -B tools/modops_models.py --add-provider custom-local --name mine --base-url http://127.0.0.1:5001/v1 --model <id>
```

Reasoning engines may wrap their answer in `<think>...</think>` or a
```` ```json ```` fence. The toolkit strips one of each and still requires a
JSON object. Local endpoints must be `http://127.0.0.1:<port>`. They never
receive an API key.

The GPU belongs to Skyrim while it runs, so auto-detected
`openai-compatible:<port>` backends stay off unless you list them in
`models.cpu_only_models`. A provider you add yourself is used as configured.

## 3. Cloud model (paid, your own key)

Presets: `openai`, `anthropic`, `gemini`, `openrouter`, `deepseek`.

```powershell
python -B tools/modops_models.py --add-provider openai --jobs vision
python -B tools/modops_models.py --add-provider anthropic --model claude-sonnet-5-5
python -B tools/modops_models.py --add-provider custom --name corp --protocol openai --base-url https://llm.example.com/v1 --api-key-env CORP_API_KEY --model my-model --allow-paid
```

Keys never go into a file. The settings record only the name of an
environment variable (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`,
`OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`). A value that looks like a key, such
as `sk-...` or `AIza...`, is refused.

Cloud calls cost money, so they pass a dual gate:

1. In the settings: `models.allow_paid` and the provider's `allow_paid` are
   `true`. Cloud presets and `--allow-paid` set both. `--no-allow-paid`
   records the provider without paid approval, and `models.allow_paid` stays
   `true` only while at least one provider is approved.
2. In the environment, for the session that runs the toolkit: the key
   variable is set and `MODOPS_ALLOW_PAID_API=1`.

```powershell
$env:OPENAI_API_KEY = "<your key>"
$env:MODOPS_ALLOW_PAID_API = "1"
```

Until both gates are open the backend shows `PAID_API_BLOCKED` or
`API_KEY_ENV_MISSING`, and no request leaves your PC. Only `https` endpoints
on public addresses are accepted.

## 4. CLI harness (uses a subscription you already have)

Built-in harnesses need no settings when the program is on PATH:

- `claude-cli`: install Claude Code and sign in.
- `agy`: run `python -B tools/modops.py models --agy-canary --profile-dir <MO2 profile path>`
  once. It proves agy runs read-only before the toolkit uses it. `go` reads
  the record from that MO2 profile folder, so pass the profile you play.
- `omp`: run `omp --profile=modops login openai-codex` once. The toolkit uses
  its own isolated `modops` profile.

If a CLI is not on PATH, record its program file (not a `.cmd` wrapper,
except `pi.cmd`, see below):

```powershell
python -B tools/modops_models.py --set-executable claude-cli --executable "C:\path\to\claude.exe"
```

Other CLIs (`opencode`, `gemini-cli`, `aider`, or your own) run as read-only
harnesses. Each needs a no-tools flag that the CLI documents. Before you add
one, check that your CLI version supports the preset's flag.

```powershell
python -B tools/modops_models.py --add-harness opencode --model <model>
python -B tools/modops_models.py --add-harness custom --name mytool --executable "C:\Tools\mytool.exe"
```

`pi` is a read-only preset. It runs `pi -p --mode json` with `--no-tools`,
`--no-mcp`, `--no-extensions`, `--no-skills`, `--no-context-files` and
`--no-approve`, and reads the prompt from a file. Without `--model`, pi uses
its own default model. On Windows the toolkit never runs `pi.cmd` or
`pi.ps1`: it starts `node` on the `pi-launcher.js` next to them.

```powershell
python -B tools/modops_models.py --add-harness pi --jobs vision
python -B tools/modops_models.py --add-harness pi --name pi-sonnet --model sonnet:high
```

Shells (`cmd`, `powershell`, `bash`) and permission-skipping flags
(`--yolo`, `--dangerously-skip-permissions`) are refused. Remove any backend
with `--remove provider:<id>`, `--remove harness:<name>` or `--remove claude-cli`.

## 5. Test and route jobs

Send a tiny test prompt:

```powershell
python -B tools/modops_models.py --test translate --backend provider:ollama --model qwen2.5:14b
python -B tools/modops.py models --test    # every available backend, providers and harnesses included
python -B tools/modops.py models --test --backend harness:pi --json    # one backend
```

Each job tries its backends in order and uses the first available one:

| Job | Used for |
| --- | --- |
| `translate` | Traditional Chinese text |
| `vision` | Screenshot checks (needs a vision model) |
| `screen` | Text checks of screen state |
| `triage` | Crash and log triage |
| `choice` | Yes/no decisions |

`--jobs` on `--add-provider` or `--add-harness` puts that backend first for
those jobs. To set a whole order:

```powershell
python -B tools/modops.py models --set-job vision --backends provider:openai,harness:pi claude-cli
```

To pin a model per step, edit `models.jobs`, for example:

```json
"jobs": {"vision": [{"backend": "provider:openai", "model": "gpt-5"}, {"backend": "claude-cli"}]}
```

A job you leave out uses the built-in order.

## 6. Command flags

`tools/modops.py models` and `tools/modops_models.py` share these flags.

| Flag | Does |
| --- | --- |
| `--json` | Print the backend list as JSON |
| `--discover` | Scan the known local ports |
| `--probe-url URL [--protocol P]` | List the models one loopback server reports |
| `--diagnose` | One next step per unavailable backend |
| `--add-provider PRESET` | Add a provider: `--name`, `--protocol`, `--base-url`, `--model`, `--api-key-env`, `--allow-paid` or `--no-allow-paid`, `--vision` or `--no-vision`, `--jobs` |
| `--add-harness PRESET` | Add a read-only CLI: `--name`, `--executable`, `--argv-json '["--no-tools"]'`, `--model`, `--vision` or `--no-vision`, `--jobs` |
| `--set-executable BACKEND --executable PATH` | Record a CLI's absolute path |
| `--set-job JOB --backends B1,B2` | Replace one job's order |
| `--remove BACKEND` | Remove a provider, harness or path override |
| `--test` | Test backends (`modops.py`: all, or one with `--backend` and `--model`; `modops_models.py`: `--test JOB`) |
| `--config PATH` | Settings file to read and write |

`modops.py models` also takes `--agy-canary` and `--profile-dir`.
