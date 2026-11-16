# ModOpsQACoc — VERIFY-only SKSE QA plugin

ModOpsQACoc is a narrowly-scoped fork of the *concept* of [CocOnLoad](https://github.com/Dylbill-Iroh/Skyrim_CocOnLoad),
based on the pinned upstream version **7b27b1c44659d5e67e94e733d0800eda02b6ac49**
(© Dylbill-Iroh, GPL-3.0). It does **not** import upstream's detached thread,
or its unsafe direct `ExecuteCommand` / `CenterOnCell` paths. The `LICENSE`
file retains upstream's GPL-3.0 license, and this work is made available under
GPL-3.0-or-later.

## Runtime contract

- Only the temporary VERIFY MO2 mod `ModOps QA - ModOpsQACoc` carries this DLL.
  PLAY and BOOT_ONLY use `prepare_plain_launch_qa` to disable it.
- One action per launch: after `kDataLoaded`, wait for a positively opened
  Main Menu with a valid GFx movie and no LoadWaitSpinner, queue a console show,
  await a visible Console and valid GFx movie, set `coc riverwood` and send
  exactly one synthetic Enter on the SKSE UI task queue. No sleeping in
  game/UI tasks, no blind Escape/Grave, no retry.
- **fix1 scheduling:** SKSE64's `BSTaskPool::ProcessTasks` drains its task
  queue **until empty** (see
  [Hooks_Threads.cpp](https://github.com/ianpatt/skse64/blob/25b72352/skse64/Hooks_Threads.cpp)).
  Therefore `Poll()` must **never enqueue itself**. A
  `MenuOpenCloseEvent` sink gives positive MainMenu/Console opening signals,
  and one narrowly scoped detached clock-poster sleeps 100 ms between checks.
  That poster only reads atomics and enqueues at most one outstanding SKSE
  `AddTask(Poll)`; it never touches game state or UI/movie objects. Each
  callback returns control to the game before another clock interval.
  The timer stops at terminal state or after the bounded 180-second window.
- Fail closed after 180 seconds with `QA_MENU_NOT_READY` or
  `QA_CONSOLE_NOT_READY`. The Python guarded rescue remains separately gated.
- Every transition is logged via SKSE to `SKSE/ModOpsQACoc.log` with timestamps
  and thread ids. The `COC_SUBMITTED command[coc riverwood]` line alone does
  not prove arrival; Papyrus/world-frame calibration remains authoritative.

## Reproducible inputs

- CommonLibSSE-NG (GPL-3.0): `alandtse/CommonLibSSE-NG`,
  tag `v16.5.0`, commit `786b514953853a9a75bd8fe990d1e6b977d7809d`.
- MSVC CMake prebuilt bundle
  `commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake.zip`, SHA-256
  `8e3aedbd037fa0de9500676fb580544cd9bc7f7df1cad23e4506846c2f2426bb`.
- Microsoft vcpkg registry baseline commit
  `ee12231b20c95013c6638d845d04c91559a1d1ff`; library package versions
  are resolved from this immutable registry and constrained in `vcpkg.json`.
- Toolchain: Visual Studio Build Tools 2022, CMake 3.31.6 and Ninja 1.12.1
  shipped by Build Tools. No external paid software.
- `x64-windows-static-md` triplet: fmt/spdlog are linked statically so
  the plugin does not depend on `fmt.dll` or `spdlog.dll` at runtime.
  The downloaded prebuilt CommonLib bundle targets MSVC 19.51 whereas the
  local compiler is MSVC 19.44; the verified source is built locally to
  avoid ABI mismatch.
- Built artifact SHA-256:
  `435b9140ded50469aa35e97be23eb96faad8335bae0aa928d8f5e1e670395c06`.
  Source SHA-256:
  `f3a7005ff0e434783601380f145f3059d7f7cfe576281a2bc524b74dc182ae64`.

Build: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/qa_coc/build.ps1`.
Dependencies are cached outside the Git working tree at
`D:/AI/temp/qa_coc_deps`. The build validates the source commit, zip checksum,
and output file before publishing `dist/ModOpsQACoc.dll`. The Python installer
checks its separate SHA-256 catalogue pin on every VERIFY run.

**Do not launch Skyrim as part of building or testing.**
