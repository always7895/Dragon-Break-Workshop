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
- One COC submission per launch: after `kDataLoaded`, wait for a positively opened
  Main Menu with a valid GFx movie and no LoadWaitSpinner, queue a console show,
  await a visible Console and valid GFx movie, set `coc riverwood` and send
  exactly one synthetic Enter on the SKSE UI task queue. No sleeping in
  game/UI tasks, no blind Escape/Grave, no retry.
- Before that COC, the VERIFY plugin marks the vanilla Survival first-use
  prompt as already shown when its global exists. It checks that Survival is
  off without changing the mode globals; absent creation data is skipped.
  `QA_SURVIVAL_PROMPT_MARKED` or `QA_SURVIVAL_PROMPT_ABSENT` is retained in
  the QA event evidence. Unknown or enabled Survival state stops the COC.
- During the prepared VERIFY action window, a capped keyboard event sink records
  down/up events and sampled held events with their device, scan code, user
  event, value, event time and duration. Callbacks use a non-waiting bounded
  buffer; a separate trace writer writes `SKSE/ModOpsQACoc.trace.log` and reports dropped events. The writer never shares the control logger or blocks the poster; a stalled writer can delay or lose trace evidence. The sink
  is removed on restoration, failure or expiry. Native state samples include ActorState movement
  flags (`ActorState1.running` bit 7 and `ActorState1.sprinting` bit 8), control
  availability and current/max stamina; these are diagnostic
  observations, not proof of the engine's complete sprint-blocking logic. Player
  stamina and movement state use CommonLib runtime-aware subobject accessors.
- **Scheduling:** an external poster sleeps 100 ms between checks. It reads
  and validates requests, queues state work to `AddUITask`, and publishes
  completed replies; it never reads game objects. SKSE callbacks may run on
  different thread IDs. A later nonce supersedes a stalled older task, which
  must not execute after supersession. Request-seen, queue, execution and
  publication timestamps expose queue and reply delay. The menu poll runs on
  the SKSE task queue without re-queuing from inside itself; one pending check
  stays eligible until it runs. The COC
  state machine expires after 180 seconds; the timer stops after 900 seconds
  and queues a failsafe restoration on the SKSE task queue.
- Fail closed after 180 seconds with `QA_MENU_NOT_READY` or
  `QA_CONSOLE_NOT_READY`. The Python guarded rescue remains separately gated.
- Every transition is logged via SKSE to `SKSE/ModOpsQACoc.log` with timestamps
  and thread ids. The `COC_SUBMITTED command[coc riverwood]` line alone does
  not prove arrival; Papyrus/world-frame calibration remains authoritative.
- Fixed PID/nonce-correlated `prepare`, `state`, `flames`, `equipment_restore`
  and `restore` requests use `SKSE/ModOpsQACoc-<pid>.request` and unique
  `SKSE/ModOpsQACoc-<pid>.reply.<request-id>` files. Only SKSE
  main-thread tasks access player state. No arbitrary console text or form IDs
  are accepted. Setup captures original god/tutorial/equipment/inventory/spell
  values, explicitly enables protection and disables tutorials, equips a right
  iron sword with empty left hand for blocking, then equips left Flames on
  request. Each step and readback is logged; restoration verifies the original
  values before owned-process shutdown. Original equipment uses form IDs so
  the disposable save/reload cannot leave stale pointers.
- Python exercises actions at arrival, restores native state, then walks. Inputs require the
  owned main window and standard non-sprint bindings; the sprint scan code is
  read from the runtime control map. Attacks/casting require skyward
  aim away from actor targets and no combat. Native readbacks, responsive/alive
  process, fresh runtime logs and a short frame sequence establish observed
  stability. Animation appearance remains `REVIEW_REQUIRED`; damage, stamina
  and magicka balance are outside this protected QA run.

### RC15: RC14 prepare-reply crash

In `run-20261118-072544`, Skyrim 1.7.104 reached Riverwood and logged
`QA_PREPARE_VERIFIED` and input-trace start, but no control reply. Crash Logger
and the matching RC14 DLL put the fault at `ModOpsQACoc.dll+0x1552E`: the
current-stamina getter dispatched through `[rax+0x08]` after loading a supposed
vtable from `PlayerCharacter + 0x98`. That yielded `0x20064`, not a vtable.

RC15 calls the getter through CommonLib's `AsActorValueOwner()` (`+0xB8` on
1.7.104). `Actor::GetActorValueMax()` already uses that accessor internally.
Equipment capture/restore and movement readbacks use `AsActorState()` (`+0xC0`
on 1.7.104) rather than the compile-time inherited base. The reply schema and
input trace are unchanged. Runtime recovery and sprint behavior are unverified.

## Reproducible inputs

- CommonLibSSE-NG (GPL-3.0): `alandtse/CommonLibSSE-NG`,
  tag `v16.5.0`, commit `786b514953853a9a75bd8fe990d1e6b977d7809d`.
- MSVC CMake prebuilt bundle
  `commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake.zip`, SHA-256
  `8e3aedbd037fa0de9500676fb580544cd9bc7f7df1cad23e4506846c2f2426bb`.
- Microsoft vcpkg registry baseline commit
  `ee12231b20c95013c6638d845d04c91559a1d1ff`; library package versions
  are resolved from this immutable registry and constrained in `vcpkg.json`.
- Toolchain: Visual Studio Build Tools 2022 (17.14), MSVC compiler
  `19.44.35228.0` / VC tools `14.44.35207`, CMake `3.31.6-msvc6`,
  Ninja `1.12.1`, Windows SDK `10.0.26100.0`, x64. The build fails before
  dependency installation if these recorded versions differ. No paid tools.
- `x64-windows-static-md` triplet: fmt/spdlog are linked statically so
  the plugin does not depend on `fmt.dll` or `spdlog.dll` at runtime.
  The downloaded prebuilt CommonLib bundle targets MSVC 19.51 whereas the
  local compiler is MSVC 19.44; the verified source is built locally to
  avoid ABI mismatch.
- Built artifact SHA-256:
  `d756e25f0a725a38dbc11b437e71b9c4407ffb9959b9374c390ed64e391aba85`.
  Source SHA-256:
  `1850a02cfd170f94cc9e197aa1a8c43bda544e11bc024d12e3c91647fc048787`.

Build: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/qa_coc/build.ps1`.
Dependencies are cached outside the Git working tree at
`D:/AI/temp/qa_coc_deps`. The build validates the source commit, zip checksum,
and output file before publishing `dist/ModOpsQACoc.dll`. The Python installer
checks its separate SHA-256 catalogue pin on every VERIFY run.

Compiler and static/shared linker inputs use `/Brepro`. MSVC also requires
`/experimental:deterministic` to honor `/pathmap`; mappings cover this source
tree, generated source/PCH files and the dependency cache, including CommonLib's
`std::source_location` strings, under fixed `Q:/modops/{qa_coc,build,deps}` names.
The linker uses `/INCREMENTAL:NO`, `/DEBUG:NONE` and the fixed relative
`/PDBALTPATH:ModOpsQACoc.pdb`; no absolute PDB location is embedded. Ambient
`CL`, `_CL_`, `LINK` and `_LINK_` flags are cleared in the build process.

For independent reproductions, copy the source tree to different folders and
pass separate `-BuildRoot <folder>` values. `-CacheRoot <folder>` can relocate
the same pinned dependency cache contents as well. The default build root is
`<CacheRoot>/build-msvc-repro`. Dependency installation is explicit and checked;
CMake's redundant automatic manifest installation is disabled afterwards.
Only the dependency source/bundle pins and matching toolchain are accepted;
`vcpkg.json` must agree with the script's immutable registry baseline.

The `ready_weapon_input_enabled` readback checks the keyboard Ready Weapon
binding, the fighting controls and the binding's enabled event groups, including
groups registered by mods. It does not change controls or prove that an input
was dispatched; only the subsequent native weapon state confirms the transition.
`jump_input_enabled` checks the Space mapping and jumping controls;
`sprint_input_enabled` checks both W and the mapped Sprint key plus movement
controls. Each checks keyboard suppression and the per-binding event groups.
Running forward is not sprint evidence: the actor's sprinting flag must be
observed while the chord is held.

**Do not launch Skyrim as part of building or testing.**
