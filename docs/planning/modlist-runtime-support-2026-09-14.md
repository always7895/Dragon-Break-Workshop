# Runtime / DLL support — source-qualified matrix

[版本矩陣 CSV](modlist-runtime-support-2026-09-14.csv) · [第一批候選](modlist-optimization-2026-09-14.md) · [FSMP 繁中候選](../../localization/candidates/fsmp-4.1.1/README.md)

初批十一個 component／資料候選，後續加入 FSMP 的 native-menu dependency 後為十二個條目、六個 runtime 分支。**不是**十二個已相容 MOD，也不是現況安裝盤點；所有 binary／runtime qualification 仍未執行。[Publisher follow-up ledger](modlist-publisher-observations-2026-09-14.md) 定義 B01–B06，補充以下 T01–T13 的 source-only 觀察。

## 如何讀矩陣

- `AUTHOR_PAIR`：官網明列的配對；`SOURCE_PAIR`：固定 source revision 的版本標記。兩者都不是本機安裝或實測。
- `FAMILY_CLAIM_ONLY`：SE/AE/VR 之類廣義標籤，尚未建立 exact DLL/runtime 支援。
- `DECLARED_IN_INSPECTED_AE_SOURCE`：只在該 source branch 明列；`NOT_EXPLICITLY_DECLARED` **不等於**已證明不相容。
- `BUILD_VARIANT_UNBOUND`：還缺 installer branch、build flags 與實際檔案對應；不能推定最新一包適合所有舊 runtime。
- `NON_DLL_INPUT_GATE`：Pandora 是 generator，不應套用 SKSE DLL 的版本格子；它仍須符合實際 behavior/patch inputs。
- `LOCAL_DATA_ONLY`：繁中 JSON 的資料檢查，不是 FSMP binary、字型、選單或完整 modlist 資格。

## 新的具體發現與決策

### 1. SKSE 版本標籤與 source 常數必須分開

T01 的官方當期配對為 Steam 1.7.104 / SKSE 2.3.1；其固定 revision 的 version header 也一致。Steam 1.6.1170 / 2.2.6 有固定 source 標記；GOG 1.6.1179 / 2.2.6 以官方 GOG 配對為準，不能把共用 header 的 Steam `CURRENT_RELEASE_RUNTIME` 當成 GOG binary 契約。

**保留一項 source 矛盾：** v2.3.0 的 inspected header 將 `CURRENT_RELEASE_RUNTIME` 命名為 `RUNTIME_VERSION_1_7_99`，卻把該 macro 定義成 `MAKE_EXE_VERSION(1, 6, 318)`。所以矩陣沒有把 2.3.0/1.7.99 寫成無條件 verified pair。這是 source 常數／標記矛盾，不是已證明官方發布 binary 壞掉；需要 release/build provenance 才能下該結論。也不因此建議自動升級或降版。

Header 裡有某個 storefront/version 常數，也不等於該平台受支援。第一批引用的官網明載 Windows Store/Game Pass／Epic 不受 SKSE 支援，不能以 enum 名稱反推相容性。

### 2. Address Library 存在，不代表 DLL 可讀新格式

T02 明確定義 `AddressLibraryV5` 為 1.7.99+ encoding 支援標記。T03 的 loader 也說明 encoding change，並有歷史 build-time fallback。**通過 loader gate、檔案存在或 DLL 很新，不等於該 DLL 自己的 reader 支援 V5。**

T10 的 SkyrimNet issue 577 是第三方 open report（作者 association NONE），可作需排查的症狀線索，不能當所有 DLL 的相容性證明，也不把 SkyrimNet 加入候選安裝清單。不要改名／複製 address database 來偽裝支援或避過錯誤。原先 Address Library direct fetch 403 與其他作者的 v13+ snippet 均保留。後續 B01 已取得 publisher v13 與 24-file manifest，其中包括 1.7.99/1.7.104 DB entries；這不是實際 archive／DLL reader 資格，也沒有證明 VR package 已涵蓋。

### 3. OAR 的 dependency gate 不只包含 OAR 本體

T05 固定 commit 的訊息標記為 3.2.1；後續 B02 publisher file 也列 3.2.1，changelog 明列 1.7.99+。兩者版本標記相符，**還不是已取得的 binary 或已驗證的 build 對應**。B03/B04 補出 AQF preload、PAI paired-annotation 及 PAI/OAR >=2.0.0 的條件依賴；完整說明見 publisher ledger。其 source 明確在載入及 post-load 時偵測 `DynamicAnimationReplacer.dll` 並拒絕繼續；因此若選擇 OAR，DAR 與 OAR 的同時載入是具體需解決的分支衝突，而不是一般「可能覆寫」。

同一來源對 Conditions API V1／UI API V1 回傳 null，接受 V2/V3。Animation API 的版本行為另有定義，不能混為一談。新增 patch gate：列出所有 OAR API consumers、需要的 interface version 及其 fallback；不能只檢查 animation JSON／Address Library。保留原 animation packs、conditions、priority、DLL consumers 與 rollback set 後，才評估是否替換現有 DAR。

### 4. Engine Fixes 的 source branch 與 installer variant 必須對上

T04 inspected AE source 的 `CompatibleVersions` 明列 `RUNTIME_SSE_1_7_99`；preload 使用 `VAR_NUM(...)` 與 build conditional。未綁定 macro/build/installer branch 前，不把這份 source 對所有 runtime 一概判成支持或不支持。尤其不能拿 7.0.21-beta5 的 latest metadata 去覆蓋舊 1.6.x 安裝；也不能從該 list 缺 1.7.104 就斷言實際 binary 必然不相容。

後續 B06 有更窄的 publisher 限制：main 7.0.20 的舊 runtime 分支與 beta 7.0.21 分開；beta 明言 **1.7.99 only**，故目前不准把它升格為 1.7.104 方案。Source beta5 與 publisher beta 的 binary 對應仍未建立。Main 所需 preloader 的 game-root 位置、beta 的不同要求及 settings/write-risk 另見 publisher ledger。

### 5. FSMP 4 的 UI 遷移有真實 save-risk 及繁中分支

T06 的 v4.1.1 installer：FSMP 4 轉向 SKSE Menu Framework menu；偵測到 `FSMPM - The FSMP MCM.esp` 時提供 recommended legacy stub，無 stub 的選項限新 playthrough。這形成具體 conditional KEEP：**若現況清單／存檔引用舊 MCM，不可因新 UI 已取代它就直接刪除該 ESP。** 尚未知道此專案是否安裝它。

這裡採納的是該次 migration 的作者警告；不泛化成「任何 ESP 移除都必定毀掉任何存檔」，也不聲稱保存 stub 就能豁免其他 save-risk。

Installer 另有 No-AVX／AVX／AVX2／AVX512 variants。記錄 exact chosen variant 與 CPU feature 證據；不把 installer 內廣泛的 CPU 降頻敘述當普遍硬體定律，亦不假設更寬指令集一定更快。沒有探測 CPU、改 BIOS 或安裝任何 variant。

T07 的 locale loader 掃描 JSON 檔並排序，`chinese` 正規化為 `zh`，再選可用的 regional variant。若同時有 `zh_cn` 和 `zh_tw`，Auto／zh 可能先選 `zh_cn`；需在日後獲准的環境明確選擇 `zh_tw`。T08 的固定樹有 en/zh_cn 等十二個 catalog，未見 zh_tw；因此本批補出 [144-key 繁中資料候選](../../localization/candidates/fsmp-4.1.1/README.md)，不把它當成整個遊戲翻譯完成。B05 的 publisher manifest 宣告 en.json、ModuleConfig.xml、LICENSE digests 與已凍結 source 文字相符；其 archive、DLL 與 fonts 未取得／驗證。3.5 MCM 和 4.x Menu Framework 的 dependencies 不能混用。

### 6. CS / BFCO source closure is narrower than package qualification

[CS / BFCO follow-up](modlist-cs-bfco-source-closure-2026-09-14.md) 的 C01/C02 在 CSV 以 `CS-BFCO-C01`／`CS-BFCO-C02` 引用。CS v1.8.4 固定 source 要求 EngineFixes.dll，並列出 11 個衝突 DLL；這不是現況已偵測到 11 個衝突。PrivateProfileRedirector 若存在須 >=0.6.2，不是新增無條件依賴。

CS 綁定 CommonLib reader 的 inspected source 使用 AE format 2／SE format 1，未建立 V5 支援；build 又有 prebuilt／source fallback，故不能僅憑此宣判所有 publisher binaries 不相容。1.7.99 的 reader/build provenance 仍未閉合，1.7.104 還受 B06 Engine Fixes 的 1.7.99-only 限制。不要更新／降版 runtime、改名 DB/DLL 或用 stub 繞過。CS 的 LoadLibrary、theme/log/cache writes 也使載入測試不等於只讀。

BFCO 固定公開 source 標記 **3.0.9**，不是當期 publisher package；環境路徑提供的 CommonLib/DKUtil revisions 未綁定，generic Address Library flags 不證明 exact runtime 支援。SCAR annotation 分支是 consumer 審查線索，不等於必裝 SCAR 或整套 behavior 相容。

CS source tree 的九個 locales 中未見 zh_TW；2211 個 English string entries 只是工作量估計。自動語系可由 zh_TW fallback 到 zh_CN；missing keys 可 fallback English／inline defaults，不能算完整繁中。先綁定實際 renderer/version，再處理它自己的 `zh_TW` locale、字型與 player-visible coverage；不複製 FSMP `zh_tw` contract 或重跑 FSMP PASS。

### 7. Native-menu dependency and CHT surfaces remain separate

[Menu Framework source note](modlist-native-menu-dependencies-2026-09-14.md) 定義 N01–N04。FSMP header 的 DLL 存在檢查不證明 loaded API/runtime qualification；Menu Framework 固定 master 的 project 3.14.0.0、framework 3.8f、API 1 是不同訊號，不冒充 current publisher version。其 CommonLib override／vendored branch、VR helper 及控制器 icon consumers 都需精確綁定。

該 framework 自己有 33 個字串，讀固定 `SKSEMenuFrameworkStrings.json`；missing keys 顯示 `missing translation`。它不共用 FSMP／CS locale 規則。Chinese glyph ranges 受 `EnableChinese` 控制，仍不是實際字型／glyph PASS；U+F0D7 icon 也需保留。這些只補 M01/M05 prerequisites，不重跑 FSMP 的 144-key PASS。

N04 再確認 FSMP 在 kPostPostLoad 註冊九頁與 overlay；檢視的 main/menu path 沒有 numeric framework/API minimum check。缺 AddSectionItem export 可 no-op，缺 AddWindow export 回 null，所以不能稱缺 native-menu 必定使全部物理失效，也不能把沒有 UI 當成 PASS。PushFont export 的 optional fallback 與實際 FSMPMono 字型／glyph coverage 分開；存在 export 不證明字型載入成功。

## Patch / migration refinement

| Gate | 新增具體檢查 | 現在可完成 / 仍缺 |
|---|---|---|
| V01 Runtime choice | storefront/runtime/SKSE pairing；source 常數與 release/binary 分開 | 版本矩陣已備；現況 tuple 與檔案身份缺失 |
| V02 Native closure | database identity + reader encoding + structs/ABI + actual DLL provenance | V5/loader gate 已查；各實際 consumers 需匯出 |
| V03 OAR replacement | DAR co-load 禁止、OAR Conditions/UI interfaces、AQF preload／PAI paired annotations 與 OAR >=2.0.0 | source/publisher rules 已備；actual consumer graph 缺失 |
| V04 FSMP legacy migration | old MCM ESP presence、save references、stub branch、SKSE Menu Framework menu version | installer rule 已備；現況與存檔風險證據缺失 |
| V05 FSMP language | exact v4.1.1 English keys、zh_tw file、explicit locale、fonts、left-nav refresh、raw diagnostic scope | 144-key 候選與資料檢查已交付；字型與 runtime/layout 尚未資格化 |
| V06 Controlled deployment | dependencies/conflicts/save-risk/compatibility + snapshot/rollback | 只完成準備；全部真實存取／安裝／替換／QA 為 BLOCKED_BY_ACTIVE_CEILING |

以上細化第一批 M01/M03/M04/M05，不修改其歷史結果，也不重跑任何已 PASS 的 UTF-8/native checks。資料候選不讓 FSMP 成為必選框架；若整體選型不採用 FSMP，就不安裝該候選。

## Sources / evidence identifiers

| ID | Exact reference / scope |
|---|---|
| T01 | [SKSE official pairing](https://skse.silverlock.org/)；[2.3.1 header at 7ff865f](https://raw.githubusercontent.com/ianpatt/skse64/7ff865f4a27d6dc936ab5fd0533ff2d706c8f857/skse64_common/skse_version.h)；[2.2.6 at 9398d04](https://raw.githubusercontent.com/ianpatt/skse64/9398d04592a7eb9d754f2997701116df1022f1b4/skse64_common/skse_version.h)；[GOG header at b49300e](https://raw.githubusercontent.com/ianpatt/skse64/b49300e7fca63ac686eb680a1d94d3f85534c620/skse64_common/skse_version.h)；[2.3.0 conflicting macro at d880387](https://raw.githubusercontent.com/ianpatt/skse64/d8803874aa35b61d22014bab7bb58c3ab3aab80a/skse64_common/skse_version.h) |
| T02 | [SKSE PluginAPI.h, same 2.3.1 commit](https://raw.githubusercontent.com/ianpatt/skse64/7ff865f4a27d6dc936ab5fd0533ff2d706c8f857/skse64/PluginAPI.h) |
| T03 | [SKSE PluginManager.cpp, same commit](https://raw.githubusercontent.com/ianpatt/skse64/7ff865f4a27d6dc936ab5fd0533ff2d706c8f857/skse64/PluginManager.cpp) |
| T04 | [Engine Fixes main.cpp, tag 7.0.21-beta5](https://raw.githubusercontent.com/aers/EngineFixesSkyrim64/7.0.21-beta5/src/main.cpp)；observed Git blob `93e94d0637410530b7c6c241531444611ada157d` |
| T05 | [OAR main.cpp, commit 4d8c0f1](https://raw.githubusercontent.com/ersh1/OpenAnimationReplacer/4d8c0f1b0822e0c979256180e066f3a8f1c26786/src/main.cpp)；[commit metadata](https://api.github.com/repos/ersh1/OpenAnimationReplacer/commits/4d8c0f1b0822e0c979256180e066f3a8f1c26786) |
| T06 | [FSMP v4.1.1 ModuleConfig.xml](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/fomod%20tree/fomod/ModuleConfig.xml)；Git blob `198d96e123c1815e3f8033d713fcb9c7b9ea6017` |
| T07 | [FSMP Localization.cpp](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/src/UI/Localization.cpp)；Git blob `49439cd0e98e867ad5506a83c7611092ca7f66ba` |
| T08 | [FSMP en.json](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/configs/localization/en.json)；Git blob `d7bd4bddf76511df96306443f4826c392c51a4a0`；[fixed-tag tree observation](https://api.github.com/repos/DaymareOn/hdtSMP64/git/trees/v4.1.1?recursive=1) |
| T09 | [CS v1.8.4 README](https://raw.githubusercontent.com/community-shaders/skyrim-community-shaders/v1.8.4/README.md)；User Requirements 與 build tooling 分開，不安裝 VS/CMake 當玩家 dependencies |
| T10 | [Address Library source page, fetch 403](https://www.nexusmods.com/skyrimspecialedition/mods/32444)；[third-party open report 577](https://api.github.com/repos/MinLL/SkyrimNet-GamePlugin/issues/577) |
| T11 | 第一批 [S10 evidence](modlist-optimization-sources-2026-09-14.md)：BFCO author page 403／package version unbound，未補假資料 |
| T12 | 第一批 [S07/S08 evidence](modlist-optimization-sources-2026-09-14.md)：Pandora beta及 generator patch scope，未重查已綁定 metadata |
| T13 | [FSMP v4.1.1 UI source](https://raw.githubusercontent.com/DaymareOn/hdtSMP64/v4.1.1/src/UI/FSMPMenu.cpp)；Git blob `0f5914582f8d4f2a8423bb12897ae570f7c00e67`。Tooltip 經 `SetTooltip("%s", tr(...))`；language 選擇會 persist settings；left labels 下次 launch 才更新；raw log/output 使用 `TextUnformatted`，不屬於 144-key dictionary |

來源皆只讀。沒有修改 upstream source、觸發 build/workflow、取得 binaries、登入或付費 fallback。Source-review 與實際 binary／save／runtime evidence 分開保留。
