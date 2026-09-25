# Modlist optimization — public source ledger (2026-09-14)

本次只讀公開 metadata／README／文件；未取得 MOD binaries、登入、啟用付費 API 或下載安裝。日期／版本只代表擷取時該來源的狀態，不代表現行安裝版本或整體相容性。作者效能聲明不是本機 benchmark；GitHub `prerelease:false` 也不消除名稱中的 beta。

| ID | Source | Observed evidence / limit |
|---|---|---|
| S01 | [SKSE official](https://skse.silverlock.org/) | Current AE 2.3.1 / game 1.7.104；GOG 2.2.6 / 1.6.1179；SE 2.0.20 / 1.5.97；VR 2.0.12 / 1.4.15。頁面同時含舊 classic 1.9.32 段落，不得套用成 SE 的相容版本。未推定所有 DLL 已支援新 runtime。 |
| S02 | [CS latest API](https://api.github.com/repos/community-shaders/skyrim-community-shaders/releases/latest) | `v1.8.4`；2026-08-27；prerelease=false。這不是 modlist 穩定性認證。 |
| S03 | [CS releases](https://github.com/community-shaders/skyrim-community-shaders/releases) | `v1.9.0-rc.3`，2026-09-11，明列 pre-release；與 S02 分開，不默認選 newest RC。 |
| S04 | [ENB author news](http://enbdev.com/news.html) | 2026-08-05 發布 Skyrim SE 0.505；作者稱替換 shader compiler 略改善 startup，並提及 license 修訂。未測量效能或作法律相容結論。多次無改版號更新紀錄意味着日後須綁定檔案 bytes，不只版本字串。 |
| S05 | [Effects 11 author page](https://mod.pub/skyrim-se/415-effects-11) | 宣稱支援多數 ENB presets；requires CS、Particle Patch，Skylighting recommended；明確不相容 ENBSeries binary、KiLoader，Picta unsupported；SH2 特定功能另需 ENB Extender/Helper。未綁定實際檔案版本；不能把作者宣稱當 universal preset PASS。 |
| S06 | [True PBR developer wiki](https://modding.wiki/en/skyrim/developers/community-shaders/true-pbr-home) | CS 材質工作流來源；可與非 PBR／complex-material 候選比較。未確認任何特定 texture pack 的版本、coverage、轉換結果或 VRAM 成本。 |
| S07 | [Pandora latest API](https://api.github.com/repos/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/latest) | `v4.4.0-beta`；2026-08-11；API prerelease=false，但 tag 仍為 beta。 |
| S08 | [Pandora README](https://raw.githubusercontent.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/main/README.md) | 支援 FNIS／Nemesis patch formats；不等於每個 patch 組合皆已相容。描述獨立 output、patch priority 與避開直接安裝 Data。文件中的安裝／提權操作未執行。 |
| S09 | [OAR author README](https://raw.githubusercontent.com/ersh1/OpenAnimationReplacer/main/README.md) | Conditional animation framework、SE/AE/VR；使用者需對應 Address Library。列出的 CMake/VS 等是 build requirements，不是玩家安裝清單。GitHub releases/latest 回 404，未據此推斷停止維護，也未確認最新 binary。 |
| S10 | [BFCO author page](https://www.nexusmods.com/skyrimspecialedition/mods/117052) · [linked source](https://github.com/max-su-2019/BFCO) | Direct page 403；search 可見功能摘要及舊 3.3.13 filename，不把舊 indexed filename 稱 latest。Source README 404。BFCO／MCO 現行 release、完整 dependencies 及 1.7.104 support 均未建立。 |
| S11 | [Blade and Blunt DLL source README](https://raw.githubusercontent.com/colinswrath/BladeAndBlunt/master/README.md) | 明列 spell/stamina/block/injury 邏輯，以及掃描 weapons 並調整 stagger；支持衝突風險識別，不代表完整 mod package 最新版本或與任何戰鬥框架相容。 |
| S12 | [DynDOLOD generation](https://dyndolod.info/Generation-Instructions) · [Updating](https://dyndolod.info/Updating) | 官方生成／更新流程。每次只針對受影響的 derived inputs 決定再生成；未執行。猜測 URL `/Help/Requirements` 回 404，沒有以它作證據。 |
| S13 | [xTranslator source README](https://raw.githubusercontent.com/MGuffin/xTranslator/master/README.md) | Translation/editor workflow，包含 strings／PEX 相關內容；未證明任何 modlist 翻譯完成。只規劃 offline dictionaries/review，未啟用翻譯 API。 |
| S14 | [SkyUI Chinese Re-Translation](https://www.nexusmods.com/skyrimspecialedition/mods/45137) · [Chinese Translation for SkyUI](https://www.nexusmods.com/skyrimspecialedition/mods/1342) | Discovery snippets；後者直接 fetch 403。繁／簡體、檔案版本、字型及 UI 覆寫配對尚缺 package 證據。另發現 139844 版本，但不以人氣決定採用。 |
| S15 | [EasyNPC Next latest API](https://api.github.com/repos/Alaxouche/EasyNPC-Next/releases/latest) | `v1.3.0.0`；2026-08-28；列出 FaceGen／invisible head／hair verification 改善；API assets 為空。功能值得比較，但 package 來源、成熟度與整合仍需資格化，非自動優於既有 EasyNPC。 |
| S16 | [Engine Fixes latest API](https://api.github.com/repos/aers/EngineFixesSkyrim64/releases/latest) | `7.0.21-beta5`；2026-08-23；prerelease=false、body 空白。未證明 exact-runtime support；不採用搜尋到的第三方 TOML「修復」當成官方設定。 |
| S17 | [FSMP latest API](https://api.github.com/repos/DaymareOn/hdtSMP64/releases/latest) | `v4.1.1`；2026-08-26；release body 只有 automated build 摘要。不能從版本推導 hardware、runtime、skeleton/body/outfit/XML 相容性或 crowd FPS。 |
| S18 | [AOS–ISC Integration author page](https://www.nexusmods.com/skyrimspecialedition/mods/36761) | Search excerpt 明列 Audio Overhaul for Skyrim 與 Immersive Sounds Compendium 為 parents。未取得版本精確契約，不假定所有版本通用；也不強制同時採用兩套 audio suite。 |
| S19 | [SSE Display Tweaks author page](https://www.nexusmods.com/skyrimspecialedition/mods/34705) | Search excerpt 的 frame pacing／physics/performance 功能聲明；未綁定當前版本或 1.7.104 支援。 |
| S20 | [Meridian UI discovery](https://www.nexusmods.com/skyrimspecialedition/mods/190723) | Search 稱 GPU-rendered UI／experimental DLSS 5；direct fetch 403。只是新技術 watchlist，缺 maturity、GPU/runtime、MCM、input/font/CHT 證據；不替代 SkyUI 或推薦安裝。 |

## Repository inventory provenance

- `config/v450-mo2-modlist-format-lock.json`：MO2 writer prefix 規則（`+` enabled、`-` disabled、`*` foreign），**不是**目前 modlist。
- `config/event97-elastic-modlist-policy.json`：development/proposal-only，明載 `real_user_plan_completed:false`；850–1050 等歷史規劃值不是目前數量或本次目標。
- `config/post-event181-phase-f-real-runtime-qualification-v1-attestation.json`：歷史 attestation 指出 private evidence 在 repository 之外；本次未追讀外部路徑。治理保留的 BFCO 歷史觀察不建立現況。
- `examples/community-mod-catalog.json` 與兩個 `.pi/handoffs` 的 modlist/source scopes：明確 synthetic。未把它們灌入實際優化清單。
- 首輪 bounded repository metadata scan：3000 directories／41836 files 後達上限，588 directories 尚待；其原始記錄保留，不視為 absence proof。
- 後續 `inventory-discovery-v2.json` 與續接 `inventory-discovery-v3.json` 完成宣告範圍的檔名搜尋，累計 16101 directories／191790 files，pending=0；未跟隨 reparse points，略過 Git／node_modules／指定 caches。八個命名命中是原來七個 schemas/contracts/policy/format lock 加本次自製 candidate CSV；沒有可用現況匯出。這是非原子 metadata 觀察，沒有全內容搜尋或追讀外部 evidence，仍不等於「任何位置絕無清單」。

Raw tool evidence 與 scan scope 保存於 `.pi/autopilot-v2/modlist-optimization-v1/`。403/404、executor inventory timeout 均保留；沒有付費 fallback、登入、遊戲／MO2 存取或 routing 修復。
