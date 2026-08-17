# v4.5.0 RC5 Activation Failure-Injection + Recovery Qualification

RC5 is a Windows-target qualification phase. It inherits the exact RC4 isolated-activation PASS and deliberately injects failures at eight deterministic points. The package-local `synthetic-harmless-mod.zip` is the only payload.

Acceptance requires 8/8 `EXPECTED_FAILURE_ROLLED_BACK`, exactly two recovery-used scenarios, no write outside the disposable MOD/Profile set, source archive identity stability, no blocked tool process, complete cleanup, and exact protected-target digest equality.

Recovery does not trust journal paths. The journal must match the accepted canonical MO2 root, mods root, profiles root and formal Profile; the disposable MOD/Profile paths are re-derived from the 12-hex transaction id and owner markers must match the current RC5 version and artifact kind.

Formal Profile writes, production activation, LOOT candidate sorting/apply, xEdit writes and cloud calls are not authorised in RC5.
