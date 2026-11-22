# Build pipeline

Use the offline status command first. It checks Skyrim SE **1.7.104** game-root DLLs, Engine Fixes, Address Library, .NET SDK/runtime and VC++ prerequisites. A file present on disk does not prove that the game loaded it.

```powershell
python -B tools/modops.py build-pipeline --profile ModOps-Main
```

`--execute` runs only explicitly configured, hash-pinned generators. BodySlide uses the pinned executable, source sliders, preset and output receipt; it refuses to overwrite owner-managed meshes. `--execute --verify-live --evidence PATH` tests BodySlide in isolated temporary directories without publishing its meshes. Synthesis requires a pinned CLI, V2 pipeline, patcher bundles and settings; its execution uses MO2's run channel. An absent configuration is `NOT_CONFIGURED`, not PASS. Grass caching is a separate `grass` command and can fall back to live grass.

A separate game-root operation requires `--root-manifest PATH --execute`. Only `d3dx9_42.dll`, `skse64_loader.exe` and `skse64_1_7_104.dll` are allowed, each with an absolute source and SHA256. The action snapshots the previous files and verifies replacements. Restore only that deployment with:

```powershell
python -B tools/modops.py build-pipeline --root-restore "D:\path\to\snapshot-folder"
```

The restore checks that the live after-state is unchanged and that prior bytes or absence are restored. None of these offline receipts proves a successful game launch. Do not execute generators, MO2 or Skyrim during a documentation-only review. See [README](../README.md).
