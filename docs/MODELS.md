# Connecting AI models

Models are optional: install, update and launch work without one, and model-only steps are skipped with a log line. The **AI Models** badge on the launcher's main window runs the same commands, and `python -B tools/modops.py models --help` lists every engine, provider, harness and flag.

```powershell
python -B tools/modops.py models --auto-detect
python -B tools/modops.py models --auto-connect
python -B tools/modops.py models --use-backend agy
python -B tools/modops.py models --diagnose
python -B tools/modops.py models --agy-canary --profile-dir <MO2 profile path>
```

Run the canary once per agy version. Local engines are loopback only and never get an API key. Paid clouds stay `PAID_API_BLOCKED` until `allow_paid` is set, `MODOPS_ALLOW_PAID_API=1` and the key's environment variable exists; `--no-allow-paid` records a provider without that approval.
