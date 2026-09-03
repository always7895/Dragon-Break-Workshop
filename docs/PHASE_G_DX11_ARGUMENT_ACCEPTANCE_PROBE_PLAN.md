# Phase G exact DX11 argument-acceptance probe plan

This development-only checkpoint defines a bounded, human-started local probe for one question: does the exact previously admitted Nsight Systems command-line parser distinguish the reviewed `dx11` trace token from a deliberately invalid control token?

The positive command is `profile --trace=dx11 --help`. The negative control is `profile --trace=modops-invalid-trace-token --help`. Neither command contains a target application, requests trace capture, uses administrator privileges, or authorizes network access. Raw command output remains in memory and is reduced to exit codes, byte counts, line counts, durations, and SHA-256 values.

A disposable empty workspace must be measured before and after both commands. Any file delta is a failure requiring review. The workspace must then be removed. The only retained file is one privacy-scrubbed JSON evidence record.

`DX11_ARGUMENT_ACCEPTED` requires all of the following: exact tool-identity continuity, a zero exit code for the reviewed token, a nonzero exit code for the invalid control, distinct output hashes, and no workspace file delta. Even that result proves only command-line argument acceptance. It does not qualify D3D11 tracing, prove draw-call counts, prove native shader-compilation durations, authorize a synthetic trace, or authorize runtime measurement.

The plan and bundled script do not run during repository validation. They remain `READY_FOR_SEPARATE_LOCAL_EVIDENCE_COLLECTION` until a person explicitly starts the private local probe.

Current effective runtime authority remains all false. No Skyrim, mod manager, script extender, target process, installation, capture, driver/configuration/shader/save mutation, MOD activation/deletion, load-order application, Formal Profile write, Event182 allocation, source promotion, production merge, cloud automatic invocation, public snapshot, or public release is authorized.

Before any future public snapshot, create a clean export without inherited Git history, exclude private evidence and development-only identities, and run `scripts/check_public_privacy.py`. Any privacy or secret finding blocks publication.
