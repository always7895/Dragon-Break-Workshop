# Phase G synthetic D3D11 target implementation and offline qualification

This development-only checkpoint implements the previously reviewed purpose-built benign D3D11 triangle target and qualifies only its source and reproducible Windows build path. The predecessor plan receipt has already been independently revalidated. This checkpoint does not execute the target and does not invoke NVIDIA Nsight Systems or any other runtime capture tool.

The target is a self-contained C17 Windows GUI program under `tools/phaseg-synthetic-d3d11-target`. It creates a D3D11 device and swap chain, compiles embedded vertex and pixel shaders, uploads three in-memory vertices, and contains a bounded draw loop capped at 300 frames and 15 seconds. It requires no external assets, network access, administrator rights, persistent configuration, Skyrim, MO2, SKSE, MOD profile, save, cosave, or production load order.

Offline qualification must use the exact pinned and attested `UCRT64_GCC_16_2_0` toolchain. The build script accepts only GCC 16.2.0 targeting `x86_64-w64-mingw32`, treats warnings as errors, strips nondeterministic PE/COFF timestamps, builds into two fresh temporary directories, and requires byte-identical executables. It records source, build-script, and binary byte bindings and verifies the expected D3D11, D3DCompiler, DXGI, Kernel32, and User32 imports without launching the executable.

A successful compile-only qualification establishes only that the reviewed source compiles and links reproducibly into the expected bounded synthetic D3D11 target. It does not establish that the target ran, that a trace was captured, that the exact admitted instrumentation tool can capture D3D11 events, that draw-call counts or native shader-compilation durations are available, or that Skyrim runtime budgeting is accepted.

Current effective runtime authority remains all false. No target execution, trace invocation, runtime capture, process termination, Skyrim/MO2/SKSE access, MOD activation, load-order application, Formal Profile write, Event182 allocation, source promotion, production merge, cloud automatic invocation, public snapshot, or public release is authorized by this checkpoint.

After implementation validation passes, a direct receipt-only non-self-validating child must record the exact compile-only evidence. That receipt-containing head must then pass an independent exact-head revalidation before any separate synthetic-trace execution authorization request may be considered.

Before any future public snapshot, create a clean export without inherited Git history, exclude private evidence and development identities, and run `scripts/check_public_privacy.py`. Any privacy or secret finding blocks publication.
