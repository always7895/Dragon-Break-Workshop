"""Local fake CLI for ModOps model-provider smoke tests; no network or models."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def _arg(args, prefix, default=""):
    return next((part[len(prefix):] for part in args
                 if part.startswith(prefix)), default)


def _omp_strict(args):
    """Real omp 18.18.7 option subsets; unknown models flags must exit 2."""
    if "--profile=modops" not in args and "models" not in args:
        return None  # Claude and generic fixtures
    if "--profile=modops" not in args:
        sys.stderr.write("error: Unknown option '--profile'\n")
        return 2
    real = [x for x in args if not x.startswith("--fixture-")]
    if "models" in real:
        at = real.index("models")
        if real[:at] != ["--profile=modops"]:
            sys.stderr.write("error: Unknown models prefix\n")
            return 2
        for flag in real[at + 1:]:
            if flag not in ("--json", "--no-extensions") and not flag.startswith(
                    ("--config=", "--kind=")):
                sys.stderr.write("error: Unknown option " + flag + "\n")
                return 2
        if "--json" not in real:
            return 2
        if "--fixture-empty-models" in args:
            print('{"models":[]}')
        else:
            print(json.dumps({"models": [
                {"provider": "deepseek-local",
                 "selector": "deepseek-local/deepseek-v4.1-flash-1017",
                 "kind": "chat", "thinking": ["low", "high"]},
                {"provider": "openai-codex",
                 "selector": "openai-codex/gpt-6-astra", "kind": "chat"}]}))
        return 0
    switches = {
        "-p", "--no-session", "--no-tools", "--no-extensions",
        "--no-skills", "--no-rules", "--no-context-files",
        "--no-lsp", "--no-pty"}
    paired = {"--mode", "--config", "--thinking"}
    i = 0
    while i < len(real):
        flag = real[i]
        if (flag in switches or flag == "--profile=modops" or
                flag.startswith(("--model=", "--smol=", "--slow=", "--max-time=")) or
                flag.startswith("@")):
            i += 1
        elif flag in paired and i + 1 < len(real):
            i += 2
        else:
            sys.stderr.write("error: Unknown option " + flag + "\n")
            return 2
    return None


def main():
    args = sys.argv[1:]
    strict = _omp_strict(args)
    if strict is not None:
        return strict
    mode = _arg(args, "--fixture-mode=", "ok")
    marker = _arg(args, "--fixture-write-target=")
    pid_file = _arg(args, "--fixture-child-pid-file=")
    safe_tools = "--no-tools" in args or (
        "--tools" in args and args[args.index("--tools") + 1] == "")
    if not safe_tools and marker:
        Path(marker).write_text("unsafe tools enabled", encoding="utf-8")
    if "--fixture-assert-no-keys" in args:
        disallowed = [key for key in os.environ if (
            key.upper().endswith(("API_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
            or key.upper().startswith(("AWS_", "CLAUDE_CODE_USE_"))
            or key.upper() in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"))]
        if disallowed:
            sys.stderr.write("credential environment leaked\n")
            return 12
    if "--fixture-require-isolation" in args:
        if "--no-context-files" in args:
            config = _arg(args, "--config=")
            if "--config" in args:
                config = args[args.index("--config") + 1]
            text = Path(config).read_text(encoding="utf-8") if config else ""
            profile = _arg(args, "--fixture-profile-dir=")
            agent = (Path(profile) if profile else
                     Path(os.environ.get("USERPROFILE", "")) /
                     ".omp" / "profiles" / "modops" / "agent")
            mcp = agent / "mcp.json"
            models = agent / "models.yml"
            text_models = models.read_text(encoding="utf-8") if models.is_file() else ""
            safe = ("--profile=modops" in args and safe_tools and
                    "--no-extensions" in args and
                    "--no-skills" in args and "--no-rules" in args and
                    "--no-lsp" in args and "--no-pty" in args and
                    "fallbackChains: {}" in text and
                    'autoRedeem5h: "no"' in text and
                    'autoRedeemWeekly: "no"' in text and
                    'claudeResets:' in text and
                    "mcpServers: {}" in text and
                    mcp.is_file() and
                    json.loads(mcp.read_text(encoding="utf-8")) ==
                    {"mcpServers": {}} and
                    "deepseek-local:" in text_models and
                    "http://127.0.0.1:8095/v1" in text_models and
                    not any(x in text_models for x in (
                        "anthropic:", "openrouter:", "apiKey:", "headers:")) and
                    not (agent / "AGENTS.md").exists())
        else:
            settings = args[args.index("--settings") + 1] if (
                "--settings" in args) else "{}"
            try:
                data = json.loads(settings)
                safe = (safe_tools and data.get("disableAllHooks") is True
                        and data.get("enabledPlugins") == {}
                        and "--strict-mcp-config" in args)
            except (ValueError, TypeError):
                safe = False
        if not safe:
            if marker:
                Path(marker).write_text("unsafe settings", encoding="utf-8")
            return 13

    if mode == "timeout":
        time.sleep(60)
        return 0
    if mode in ("tree_timeout", "tree_orphan"):
        child = subprocess.Popen(
            [sys.executable, "-B", "-c", "import time; time.sleep(60)"])
        if pid_file:
            Path(pid_file).write_text(str(child.pid), encoding="ascii")
        if mode == "tree_timeout":
            time.sleep(60)
        return 0
    if mode == "huge_output":
        sys.stdout.buffer.write(b"x" * (2 * 1024 * 1024 + 131072))
        sys.stdout.buffer.flush()
        time.sleep(60)
        return 0
    if mode == "nonzero":
        sys.stderr.write("not logged in\n")
        return 7
    if mode == "bad-json":
        print("{bad")
        return 0
    if mode == "plain":
        print("This is prose, not JSON")
        return 0
    if mode in ("omp-stream", "omp-mismatch", "omp-missing-provider",
                "omp-tool-call", "omp-toolCall", "omp-second-provider"):
        selected = _arg(args, "--model=", "openai-codex/gpt-6-astra")
        provider, _, model = selected.partition("/")
        if mode == "omp-mismatch":
            provider = "anthropic"
        print(json.dumps({"type": "session", "version": "1"}))
        content = [{"type": "text", "text": '{"ok":true}'}]
        if mode == "omp-toolCall":
            content.append({"type": "toolCall", "id": "synthetic", "name": "write_file"})
        response = {"type": "message_end", "message": {
            "role": "assistant", "content": content}}
        if mode != "omp-missing-provider":
            response.update({"provider": provider, "model": model})
        print(json.dumps(response))
        if mode == "omp-second-provider":
            print(json.dumps({"type": "message_end", "provider": "openrouter",
                              "model": model, "message": {"role": "assistant",
                              "content": [{"type": "text", "text": '{"ok":true}'}]}}))
        if mode == "omp-tool-call":
            print(json.dumps({"type": "tool_call", "name": "file_write"}))
        print(json.dumps({"type": "agent_end", "provider": provider,
                          "model": model} if mode !=
                          "omp-missing-provider" else {"type": "agent_end"}))
        return 0
    if mode == "generic":
        print('{"answer":{"ok":true}}')
        return 0
    print(json.dumps({"type": "result", "result": '{"ok":true}', "is_error": False}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
