# ModOpsQACoc

VERIFY-only SKSE world-QA plugin for Skyrim SE 1.7.104, adapted from [CocOnLoad](https://github.com/Dylbill-Iroh/Skyrim_CocOnLoad) (Dylbill-Iroh, GPL-3.0, upstream commit `7b27b1c44659d5e67e94e733d0800eda02b6ac49`). This fork is GPL-3.0-or-later; see [LICENSE](LICENSE).

Only the VERIFY profile loads it. It submits one `coc riverwood` through the SKSE UI task queue once the main menu is ready, never accepts arbitrary console commands, and fails closed on timeouts or unsafe state.

Rebuild (never launches Skyrim):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/qa_coc/build.ps1
```
