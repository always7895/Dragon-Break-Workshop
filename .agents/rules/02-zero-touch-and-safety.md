# Zero-Touch Boundaries and Safety Gates

## Mandatory Protections
- **Pre-launch save backup**: back up saves (`saves-*`) before every game launch.
- **Pre-install snapshot**: snapshot MO2 profile, INIs, and replaced game-root files (`snapshot-*`) before installing or modifying mods.
- **Archive integrity**: verify every downloaded archive against its expected **SHA-256** hash (or TOFU pin for verified data-only community archives).
- **Save-tier update lock**: existing player saves receive save-safe asset/DLL updates only; plugin-removing migrations lock until a new game or explicit owner upgrade.

## Non-Nexus & Binary Security
- Assets/ESPs from community platforms require domain allowlist + hash/TOFU + KR/JP/SC string leak gate in the CHT pipeline.
- Binaries (`.dll`, `.exe`, `.ps1`, `.bat`) are accepted **ONLY** from author releases or audited open-source recompiles, and must pass Windows Defender (`MpCmdRun`) scan + `1.7.104` PE / Address Library validation.

## Cost and Owner-Only Boundaries
- **Free only**: enforce `PAID_API_BLOCKED` dual-gate; use existing subscriptions only, never paid API keys or new billing.
- **Owner-only actions**: credentials/sign-in, CAPTCHA, payments/plan upgrades, and human Nexus website download clicks (`modops-nexus-click.html`). Never automate Nexus website clicks.

## Hard Stop Conditions
Stop and report immediately if:
- save backup or snapshot restore fails;
- CI fails and cannot be fixed;
- a payment, login, or CAPTCHA action is required;
- the game crashes with an unresolved root cause or repeats the same root cause twice.
