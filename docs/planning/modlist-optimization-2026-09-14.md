# Modlist optimization — 第一批研究與決策

日期：2026-09-14。狀態：**RESEARCH_AND_CONDITIONAL_PLAN_READY**，不是已修改／已驗證的實際 modlist。

[24 項候選矩陣](modlist-candidate-matrix-2026-09-14.csv) · [公開來源與版本 ledger](modlist-optimization-sources-2026-09-14.md) · [Migration batch 01](modlist-migration-batch-01.md)

## 1. 現況盤點：已知與不能冒充已知的部分

| 輸入 | 本次可建立的狀態 | 對優化的影響 |
|---|---|---|
| 當前 modlist.txt／plugins.txt／loadorder.txt | **未建立可信現況匯出**。完成宣告範圍的 repo 檔名／metadata 搜尋：16101 directories／191790 files；不跟隨 reparse points，排除 Git／指定 caches。沒有找到可用的當期匯出；這不是全磁碟或全內容搜尋，也不是零 MOD 結論 | 無法列出真實 enabled 數量、priority、plugin 次序或最終 winners |
| MOD 版本／file IDs／content hashes | 未取得完整當期清單 | 不可把網站 latest 當作 installed，不可直接產生 remove 名單 |
| Dependency／patch graph | 現行 plugin masters、assets winners、patch parent versions 缺失 | 下列為公開來源可證實／可提出的候選關係，不是已掃描的實際 conflict report |
| 歷史 BFCO | Repository 歷史 runtime 敘述有 BFCO；private evidence 在 repo 外，未追讀 | 列為 NEED_MORE_EVIDENCE；不以歷史偏好保留，也不假定現在仍安裝 |
| PBR／ENB／CS | 有歷史模型／planning，不能建立目前 renderer／material stack | 三條 renderer/material 分支公平比較，沒有固定 PBR 目標 |
| Hardware／storefront／runtime／SKSE | 當期可信目標組合未知 | 不捏造 FPS、VRAM headroom，先做 exact-version 閘門 |
| 繁中及存檔 | 當期 source strings、font coverage、save/co-save/持久腳本狀態未知 | 不能宣稱完整繁中或 mid-save 安全 |

現有 schema、`real_user_plan_completed:false` 的 Event97 proposal、合成 community catalog、舊範圍數量都不是目前安裝清單。真實遊戲／MO2／存檔讀取、匯出、snapshot 與 runtime/install execution lane 為 **BLOCKED_BY_ACTIVE_CEILING**。已提供在 repo 的合法匯出可繼續分析；public research、候選比較、衝突／繁中與 migration preparation 並未停工。

## 2. 本次最重要的新發現

1. **先處理 runtime transition，不先升級 renderer。** SKSE 官網 S01 現列 Steam AE 2.3.1 對應 1.7.104；GOG／SE／VR 是其他組合。這不代表目前遊戲已更新，也不代表舊 SKSE DLL 已支援。第一優先是綁定 storefront/runtime/SKSE/Address Library 與每個 DLL 的支援版本，不能盲目升級或降版。
2. **CS release 和 preview 必須分開。** S02 的 latest 為 1.8.4（2026-08-27）；S03 的 1.9.0-rc.3 明列 preview。先以已發布基線比較，RC 留在 NEED_MORE_EVIDENCE，不以「更新」代替「成熟」。
3. **ENB preset 不必永久綁 ENB binary。** S05 的 Effects 11 是新的比較候選，作者宣稱承接多數 presets；但不能與 ENBSeries binary 共用，Picta 尚不支援，KiLoader 亦有明確不相容警示。這是具體 migration graph，不是宣稱它必然優於 ENB。
4. **Beta label 不被 API flag 消除。** Pandora 4.4.0-beta、Engine Fixes 7.0.21-beta5 的 API 都是 prerelease=false，但 tag 仍 beta。兩者不能直接冠上 modlist 穩定資格。
5. **NPC 可比較新工具，而不只壓掉症狀。** EasyNPC Next 1.3.0.0 提供具體 FaceGen/override 檢查改善；值得測試，但發布 API 無 binary assets，還不能建立可取得檔案／整合成熟度。不可把「修黑臉」等同保留正確 AI／quest／faction records。
6. **新的 UI 技術值得看，但不為新而換。** Meridian UI 的 GPU／experimental DLSS 宣稱僅 discovery，原頁 403；MCM/input/字型繁中及成熟度皆未建立。暫不取代現有 UI。

## 3. KEEP / REPLACE / REMOVE / NEW_CANDIDATE / NEED_MORE_EVIDENCE

矩陣共有 **24 項**，每項均填入八個優先欄位；未量測欄位直接寫 unknown／no benchmark，不偽造 numeric score。

| Action | 數量 | 此批決策的含義 |
|---|---:|---|
| KEEP | 4 | **有條件保留 proposal**：只有 current manifest 證明已存在且仍合適時，保留 runtime/DLL baseline、ENB 比較基線、非 PBR assets、既有合適 Display Tweaks。不是宣稱已安裝或永久保留 |
| REPLACE | 3 | **有條件替換 proposal**：Pandora 對舊 generator、OAR 對已存在 DAR、變動後的 derived LOD output；每項都有 patch/version/ownership 前提 |
| REMOVE | 3 | **條件衝突處理 proposal**：只有選定 Effects 11 分支時才考慮 ENBSeries binary／KiLoader；舊 generated outputs 只在被新資格化輸出精確取代後處理。沒有刪除任何 MOD |
| NEW_CANDIDATE | 7 | CS 1.8.4、Effects 11、Blade and Blunt、EasyNPC Next、xTranslator、FSMP、AOS–ISC integration 的具體候選研究 |
| NEED_MORE_EVIDENCE | 7 | CS RC、True PBR pipeline、BFCO、MCO/ADXP、SkyUI 翻譯、Engine Fixes beta、Meridian UI。保留比較資格，不冒稱應採用 |

**目前沒有任何 MOD-specific KEEP/REPLACE/REMOVE 已獲得 runtime 執行資格。** 所有 `current_installation` 均為 UNKNOWN；沒有拿 conditional 分類冒充已完成的實際優化。

## 4. 第一批 dependency / conflict 分析

| 關係 | 類型 | 證據／後續檢查 |
|---|---|---|
| runtime ↔ SKSE ↔ 各 native DLL ↔ Address Library | exact-version closure | S01/S09；每個 binary 都要獨立 support 證據。不能以「SE/AE」標籤概括所有 patch versions |
| Effects 11 → CS + Particle Patch | author-declared dependency | S05；Skylighting 是 recommended，不錯寫成 mandatory |
| Effects 11 × ENBSeries binary；Effects 11 × KiLoader | author-declared incompatible branch | S05；先辨識 exact installed owner，再規劃分支移除；不混淆 ENB preset 檔與 ENB binary |
| Effects 11 × Picta | explicitly unsupported preset | S05；不要嘗試用整體「支援多數」覆蓋該例外 |
| SH2 under Effects 11 → special helper requirement | conditional dependency | S05；確切 package、功能與授權需確認；未提供繞過保護的操作 |
| BFCO / MCO attack behavior ↔ animation packs ↔ generator patches | proposed conflict-review edge | 攻擊行為擁有者與版本 coverage 未建立；不可直接疊兩套。未假稱已發現當前檔案衝突 |
| OAR ↔ conditional animations；Pandora ↔ behavior generation | different layers | S08/S09；OAR 不是 generator 替代品，換 generator 也不代表換戰鬥風格 |
| Blade and Blunt ↔ stagger/stamina/perks | concrete overlapping-function risk | S11 說明全 weapons stagger 及 stamina/perk 邏輯；查出最後擁有者後才判定是否要 patch，不概括與所有框架不相容 |
| NPC plugin winners ↔ FaceGen/headparts/tints ↔ AI/quest/faction edits | coupled data/asset winner risk | S15；視覺 merge 必須同時保持非視覺語意，不能只以沒有黑臉為 PASS |
| FSMP ↔ skeleton/body/outfit/physics XML ↔ CPU budget | proposed compatibility closure | S17 未證明完整支援；不以「Faster」名稱假設 crowd FPS 改善 |
| AOS–ISC patch → both exact parents | conditional integration | S18；只有兩個 parent 都被選定才納入。單 audio suite 也是較低 patch 成本比較分支 |
| final worldspace/trees/materials/assets → generated LOD | derived artifact dependency | S12；晚於相關資產選型，不用 stale outputs 遮掩新衝突 |
| source plugin/UI bytes → zh-TW translation → font/layout | localization closure | S13/S14；翻譯版本與同名檔案覆寫優先次序須一致，不能只看 translation title |

天候／光影與材質被當作 renderer 分支的相依整合，不獨立追求最亮或最多功能；音效、NPC、物理與 UI 也不能用單 MOD 分數取代整體一致性。

## 5. 八項評估的實際決策方式

依序：品質 → 穩定性 → 相容性 → 效能 → 維護 → patch 成本 → 繁中 → 整體一致性。先比較可取得的版本化證據，再於取得權限後做同場景／同目標環境 A/B。目前不選定單一全面 winner：缺 actual inventory、硬體與 binary support，不足以宣稱「已證明明顯更好」。

視覺分支至少包含：A) 合適的既有非 PBR/complex materials；B) CS 1.8.4 與必要 features，可選不轉 PBR；C) 合適 ENB 0.505/preset 分支。Effects 11 是 B 的條件子分支；PBR 是材質子分支，兩者都不是必裝清單。天候、水、草、LOD、NPC 視覺應在同一選定分支做一致性檢查。

## 6. 下一批交付與剩餘缺口

[Batch 01](modlist-migration-batch-01.md) 已把每批的 dependencies、停止條件、save-risk、snapshot、rollback 及驗證證據列明；它是可交接的執行規格，**不是目前可無條件執行的腳本**。

仍有高價值安全工作：對新提供的 repo 匯出建立真實 plugin/asset/translation graph；取得被 403 或空 release metadata 阻斷的確切版本文件；補齊各 DLL 對目標 runtime 的官方 support 證據。不得用合成清單、任意 fallback 翻譯或猜測版本填補。沒有停在 routing／治理整理，也未聲稱全部安全研究已耗盡。
