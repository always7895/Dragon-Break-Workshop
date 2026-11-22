# ModOpsQACoc

ModOpsQACoc is the temporary, **VERIFY-only** SKSE world-QA plugin for Skyrim SE 1.7.104. It adapts the concept of [CocOnLoad](https://github.com/Dylbill-Iroh/Skyrim_CocOnLoad) (Dylbill-Iroh, GPL-3.0; pinned upstream commit `7b27b1c44659d5e67e94e733d0800eda02b6ac49`) without its direct, unsafe console/COC thread paths. See [LICENSE](LICENSE); this fork is GPL-3.0-or-later.

The VERIFY profile loads `ModOps QA - ModOpsQACoc`; PLAY and plain boot disable it. After a real main menu and console are ready, it submits one `coc riverwood` through the SKSE UI task queue. It fails closed on timeouts, invalid UI state, or unsafe Survival state. It never accepts arbitrary console commands.

A bounded request/reply protocol samples player, equipment, input-permission and control states. The Python QA checks arrival, movement, action readbacks, restoration, and a responsive world. A submitted command or synthetic keypress alone is **not** proof of a successful world action. Logs and traces are written under the active profile's SKSE log folder; the controller's `modops-world.json` and `modops-worldqa/` records determine the final QA status.

To rebuild the plugin for a pinned matching toolchain, use:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/qa_coc/build.ps1
```

The build script pins CommonLibSSE-NG, vcpkg, toolchain and expected archive hashes. The installed DLL and source must match their catalogue SHA256 pins. Building or offline testing must **not** launch Skyrim. A successful build is not live-crash-repair or gameplay proof.
