# Publisher metadata — follow-up observations

[Runtime matrix](modlist-runtime-support-2026-09-14.md) · [Initial candidates](modlist-optimization-2026-09-14.md)

這批補足先前 direct fetch 403／source-only 的部分缺口。Nexus 公開頁曾透過 Pi-managed browser 讀取；**不是 Windows 使用者 authenticated session 的驗證**。新的 [browser policy](../../.pi/BROWSER_POLICY.md) 已採用；目前桌面 foreground 拒絕另行 DEFER，沒有用 credential extraction 或隔離登入環境繞過。

以下是 author claims／公開 JSON manifest，不是已安裝清單、取得的 archive 或 runtime PASS。先前失敗與初稿保留；不要把新版觀察倒寫成舊步驟已成功。

## Evidence ledger

| ID | Publisher observation | Scope / limits |
|---|---|---|
| B01 | [Address Library 32444](https://www.nexusmods.com/skyrimspecialedition/mods/32444) / [files](https://www.nexusmods.com/skyrimspecialedition/mods/32444?tab=files)：v13，27 Aug 2026；All in One (1.7.104.0)，作者稱涵蓋至 1.7.104.0 | 公開 manifest 有 24 個 DB paths，包括 1.5.97、1.6.1170、1.6.1179、1.7.99、1.7.104；該檢視未見 1.4.15。不能因此宣稱 VR 已涵蓋，也不能證明 DLL reader 可讀 V5 |
| B02 | [OAR 92109](https://www.nexusmods.com/skyrimspecialedition/mods/92109) / [files](https://www.nexusmods.com/skyrimspecialedition/mods/92109?tab=files)：3.2.1，01 Sep 2026；changelog 明列 1.7.99+ | 新增 runtime 支援的作者聲明，不是本機 PASS；固定 source commit 與發布版本標記相符，不等於已驗證 build→binary 對應 |
| B03 | [Animation Queue Fix 82395](https://www.nexusmods.com/skyrimspecialedition/mods/82395)：1.0.2，01 Sep 2026；changelog 明列 1.7.99+；較舊 1.0.1 記錄 VR 修正 | 版本／支援 claims 已建立；exact archive bytes 未取得。作者也明說不保證完全消除所有 T-pose |
| B04 | [Paired Animation Improvements 99621](https://www.nexusmods.com/skyrimspecialedition/mods/99621)：1.0.3，01 Sep 2026；changelog 明列 1.7.99+ | OAR 若存在須 >=2.0.0；1.0.2 修正部分 paired animations，1.0.1 修正 VR offset。宣稱 SE/AE/VR 相容不等於 whole-modlist qualification |
| B05 | [FSMP 57339](https://www.nexusmods.com/skyrimspecialedition/mods/57339) / [files](https://www.nexusmods.com/skyrimspecialedition/mods/57339?tab=files)：4.1.1，27 Aug 2026；3.5.0 另列 main file | 3.5.0 是最後 MCM 版本，v4 使用 SKSE Menu Framework；不混用兩套 requirements。上游列出的翻譯包括 Simplified Chinese，不能把它當完整繁中 |
| B06 | [Engine Fixes 17230](https://www.nexusmods.com/skyrimspecialedition/mods/17230) / [files](https://www.nexusmods.com/skyrimspecialedition/mods/17230?tab=files)：main 7.0.20、另有 7.0.21 beta | beta 檔案明言 **1.7.99 only**。它不能直接當成 GitHub 7.0.21-beta5 的同一個 binary；也不能自動宣稱支援 1.7.104 |

## Dependency / conflict decisions

### OAR is a conditional dependency bundle

- SKSE、符合 runtime/storefront 的 Address Library，以及 VC++ runtime；不把 Visual Studio/CMake/vcpkg 等開發工具誤列為玩家必裝 SDK。
- OAR requirements：未使用 experimental skip-preloading 時需要 AQF；paired animation annotations 要正常工作時需要 PAI。不能為了少裝 dependency 就自動啟用 experimental skip-preloading；須先比較穩定性、T-pose 風險及效能。
- PAI 與 OAR <2.0.0 的衝突是明列條件；3.2.1 滿足該作者版本下限，但其他 API consumers 仍需分別驗證。
- 固定 OAR source 的 DAR co-load refusal、Conditions/UI V1 API 拒絕仍有效。不得改名 DLL 來避過偵測。
- Source description 的非英文 folder-name 警告與 3.1.4/3.1.5 的部分 non-ASCII fixes 必須分開理解：不能宣稱所有 Unicode 路徑都壞掉，也不能宣稱全部都已修好。翻譯 display strings 不等於可改寫 folder names、conditions、animation events 或其他 identifiers。
- 作者對單一 DLL mid-save 安全的說明，不替整組 animation/framework migration 保證無 save-risk。

### FSMP 3.5 / 4.x must not inherit each other's dependency list blindly

- v3.5 MCM：SkyUI、PapyrusUtil、JContainers、ConsoleUtilSSE NG；v4 menu：SKSE Menu Framework。還要依 runtime 選 Address Library 或 VR variant，以及符合實際 body/outfit/XML 的 skeleton；作者允許 XPMSSE alternatives，不能把品牌變永久要求。
- Crash Logger 在 requirements 的用途是取得支援／診斷，不應與每個 physics 功能的 runtime 依賴混成同一個無條件集合。
- Publisher 明言 FSMP 取代舊 HDT-SMP，不應共裝；實際替換仍需確認 file owner、所有 consumers、settings/XML 及 rollback，未做實際 REMOVE。
- 舊 MCM ESP 可能仍須保留 qualified stub。公開 manifest 宣告含該資產；大小或檔名不能驗證 ESP records/save references。
- [Wiki home](https://github.com/DaymareOn/hdtSMP64/wiki) 的舊 general save-safety 說明仍提到 2.+；一次 `/wiki/Changelog` 請求也只取回相同 home 內容，沒有取得當期 changelog。不能把它當 4.x legacy-MCM migration 無風險的證明。
- 3.5 留存現有已驗證 MCM、4.x 改用 native menu，兩條路都須按八項品質排序評估。自製的 [144-key zh_tw candidate](../../localization/candidates/fsmp-4.1.1/README.md) 不構成升級到 4.x 的理由或永久選型。

### Engine Fixes branch and write-risk gates

- Main 7.0.20 公開聲明 SE 1.5.97 / AE 1.6.1170+，需要另列的 preloader，且該 preloader 目的地是 **game root，不是 Data**。
- 7.0.21 beta 明列 1.7.99 only，該分支不需 preloader。不要拿較舊 open-ended `1.6.1170+` 宣稱 1.7.104 已受證明支持；目前該新 runtime 的此依賴仍不准升格。
- Beta manifest 雖有 AE/SE 子目錄及 `_preload.txt`，這些名稱不能蓋過作者明列的 runtime 限制，也不是必須啟用舊 preloader 的證明。Zero-byte marker 不等於可清理垃圾。
- 不要直接刪除 root DLL/preloader：先確認 exact owners、其他 consumers 及完整可還原材料。更不能從 FOMOD wrapper 直接全數展開進 Data。
- 7.0.19 changelog 指出 `bOverrideRenderPassCache` 與 CS <1.4.0 的衝突；該版本也處理 CS 載入時的 parallax fix overlap。CS 1.8.4 高於此下限，不等於整套配置已 PASS。
- 舊 description 提到啟動時清理無配對 co-saves、額外 INI 寫入等行為；新 changelog 又變更設定名稱／defaults。未取得並核對 exact configuration 前，不能沿用舊 prose 的 default 值或把啟動測試當成 read-only。沒有修改任何設定、存檔或 co-save。
- 停止 navmesh crash 不代表已修復 navmesh conflict；提高警告上限、轉 ESM flag、刪插件或清理存檔都不是自動修復方案。

## Public manifest bindings

| Package | Metadata URI | Publisher-declared original archive SHA256 | Declared files |
|---|---|---|---:|
| Address Library v13 | [manifest](https://mod-file-manifests.nexusmods.com/94/55/01/94550123-fd3b-48bb-8842-3a089e067487) | `be0c7c07fb63fd1c1403690d4797c7a8fdf8799118acceb605f285d7b0ee055f` | 24 |
| OAR 3.2.1 | [manifest](https://mod-file-manifests.nexusmods.com/5f/c6/ce/5fc6ce59-335f-4a7c-b33e-6c25b12b9416) | `970cb6c34045ee6a5ba7a5f0c598a8e398d0973cc81a9a6ee5dd303329907de8` | 2 |
| FSMP 4.1.1 | [manifest](https://mod-file-manifests.nexusmods.com/a6/3d/39/a63d39d7-5509-4b6a-a16a-d80720ddc87a) | `fae3659452e6df66ad7ede0a53d39832ac5636d62e0abcf8e01bd6a607dc5094` | 48 |
| Engine Fixes 7.0.21 beta | [manifest](https://mod-file-manifests.nexusmods.com/4f/07/aa/4f07aa4e-a6d1-4558-8043-3f9d4459b5e1) | `b6de89ec76d426e2f9701dce0cba44dd07619abe1ed885bfafd34cceb3225744` | 9 |

原 archive 與 repacked archive 是不同 bytes／hashes，不可互換。83 是這四份 metadata 的 entries 合計，不是 installed MOD／plugin 數。FSMP 的四種 CPU variant 不是四個可同時啟用的 physics providers；需要 installer selection 與 actual CPU evidence。

FSMP manifest 宣告的 `en.json`、`fomod/ModuleConfig.xml`、`LICENSE` SHA256 都與本批已凍結的公開 source 文字相符。這提高 source-to-published-metadata 對應可信度，但 archive 本體未下載；其真實內容、selected DLL／font 與 runtime 行為沒有在本機驗證。既有翻譯資料 PASS 沒有重跑。

## Remaining boundaries

真正 current modlist、storefront/runtime、DLL identities、plugin/asset winners、patch consumers、繁中覆蓋及 save-risk inputs 仍待合法 repository-held exports。BFCO／CS 的 exact publisher 支援缺口仍開放，不以目前桌面控制失敗宣稱所有公開研究已耗盡。

Authentication 不給 installation、purchase、runtime 或 release 權限。沒有讀取 cookies/password/token/profile store，沒有 MOD binary download、安裝、設定變更或 runtime QA；FREE_ONLY/USD0、ALL_FALSE、Draft/unmerged／independent checkpoint gates 保持不變。
