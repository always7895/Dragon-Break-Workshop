# Security Audit — v4.4.0 RC2

- RC1 Windows parent and Event 42 evidence are package-local and byte pinned.
- Real MO2 target preflight is read-only.
- Only the package-local synthetic harmless archive is accepted by the RC2 target command.
- Real MOD archive input is rejected.
- Active MO2/Skyrim/tool processes fail the target gate closed.
- Reparse/symlinked canonical target roots fail closed.
- Planned Canary MOD/Profile paths must be absent.
- No Canary write command exists in RC2.
- Permanent install, formal Profile write, LOOT Apply/SetLoadOrder, xEdit write, Baseline replacement, cloud automatic invocation and AI write authority remain prohibited.
