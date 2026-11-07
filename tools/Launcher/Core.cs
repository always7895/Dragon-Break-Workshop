// Skyrim ModOps launcher, non-UI part: languages, where things live, machine detection, the Python runtime and the
// embedded toolkit. Built with the C# 5 compiler that ships with Windows (.NET Framework 4.x); no third-party packages.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace SkyrimModOps
{
    // Every visible string in both languages. Keys are English identifiers; T() falls back to the key.
    public static class Lang
    {
        public static bool English;
        static readonly Dictionary<string, string[]> Text = new Dictionary<string, string[]> {
            { "title", new[] { "Skyrim ModOps 啟動器", "Skyrim ModOps Launcher" } },
            { "brand.sub", new[] { "模組清單管理", "Modlist manager" } },
            { "nav.home", new[] { "首頁", "Home" } }, { "nav.advisor", new[] { "安裝模組", "Add a mod" } }, { "nav.newlist", new[] { "建立新配單", "New modlist" } }, { "nav.tools", new[] { "工具", "Tools" } },
            { "nav.models", new[] { "模型", "Models" } }, { "nav.qa", new[] { "實機測試", "Runtime QA" } }, { "nav.settings", new[] { "設定", "Settings" } },
            { "nav.autonomy", new[] { "自動化同意", "Automation consent" } },
            { "nav.autopilot", new[] { "自動安裝（試用）", "Automatic install (trial)" } },
            { "ap.intro", new[] { "每次開始執行一次新的試用安裝與靜態稽核；因活動而延後時，再按開始會以新的執行沿用共用累計預算。不是首頁的全自動更新；不做實機 QA、翻譯或升格。遊戲版本使用工具預設 1.7.104。", "Each Start runs one new trial install and static audit; after a deferral because of activity, Start again begins a fresh run that carries the shared cumulative budget. Not Home's automatic update; no runtime QA, localization or promotion. Uses the toolkit's default game version 1.7.104." } },
            { "ap.series.run", new[] { "系列：第 {0} 次（延後即結束，不自動重試）", "Series: run {0} (a deferral ends it; nothing retries by itself)" } },
            { "ap.continuation.invalid", new[] { "不能開始新的執行（{0}）：停止紀錄無法讀取，或延後系列所保留的共用預算無法讀取、寫入或結算。請修復啟動器資料夾中 delegation\\presses、autopilot\\continuation.json 或 autopilot\\transfer.json，或按「取消系列」放棄保留的預算。", "A run cannot start ({0}): the Stop history cannot be read, or the carried shared budget of the deferred series cannot be read, written or settled. Repair delegation\\presses, autopilot\\continuation.json or autopilot\\transfer.json in the launcher data folder, or press Cancel series to drop the carried budget." } },
            { "ap.series.ended", new[] { "系列已結束；需要時請自行開始新的執行。", "The series has ended; start a new run yourself when needed." } },
            { "ap.series.cancel", new[] { "取消系列", "Cancel series" } },
            { "ap.series.cancel.note", new[] { "取消系列會放棄這個系列保留的共用預算，不寫停止檔也不終止程序。目前執行仍會自行結束；若要停止它請按「停止」。關閉視窗即結束系列。", "Cancel series drops the shared budget that this series carries; it writes no stop file and kills nothing. A running member continues to its own end; press Stop to stop it. Closing the window ends the series." } },
            { "ap.series.rules", new[] { "每次明確按「開始」都建立全新的執行與試用標籤，重新驗證所有保護。有效的 DEFER、NEEDS_OWNER_ACTION、RATE_LIMITED、NOT_QUALIFIED 與 UNKNOWN 結果會保留已綁定的累計預算及證據；無法讀取的結果不會重設預算。不等待、不自動重試，絕不接續舊執行。停止或取消系列仍依既有明確取消規則處理。", "Each explicit Start creates a fresh run and trial label and revalidates every protection. Valid DEFER, NEEDS_OWNER_ACTION, RATE_LIMITED, NOT_QUALIFIED and UNKNOWN outcomes retain the bound cumulative budget and evidence; unreadable results never reset spending. Nothing waits or retries automatically, and an earlier run is never resumed. Stop and Cancel series retain their existing explicit cancellation rules." } },
            { "ap.target", new[] { "此執行會在這個 MO2 實例新增試用設定檔 <MO2>\\profiles\\<label> -nm-<id>、模組資料夾 <MO2>\\mods\\<name> -nm-<id>，以及 <MO2>\\modops\\new-installs\\ 內的安裝紀錄；無論結果如何都會保留。它不更改其他設定檔、其模組或你的存檔；MO2 本身會在所有設定檔中列出新資料夾（未勾選），下次開啟時可能寫入該設定檔的模組清單。中斷可能留下安裝鎖，只有你能移除。執行結束前請勿使用 MO2 或遊戲。", "A run adds a new trial profile <MO2>\\profiles\\<label> -nm-<id>, its new mod folders <MO2>\\mods\\<name> -nm-<id> and installer records under <MO2>\\modops\\new-installs\\ to this MO2 instance and leaves them there after any result. It never changes your other profiles, their mods or your saves; MO2 itself lists the new folders (unticked) in every profile and may write them into a profile's mod list when it next opens it. An interrupted run may leave the installer lock, which only you remove. Do not use MO2 or the game until the run ends." } },
            { "ap.downloads", new[] { "下載資料夾（只讀取直接在此資料夾的壓縮檔，絕不寫入）", "Downloads folder (only archives directly in this folder are used; never written)" } },
            { "ap.label", new[] { "每次開始時產生新的 Auto-UTC-隨機碼試用標籤與執行資料夾，不能編輯。", "Start generates a fresh Auto-UTC-random trial label and run folder; they cannot be edited." } },
            { "ap.start", new[] { "開始新的試用安裝", "Start a new trial install" } },
            { "ap.formal.prestart", new[] { "NOT_CONFIGURED：未設定正式存檔基準；執行時將不會檢查正式存檔雜湊。", "NOT_CONFIGURED: no formal-save baseline is configured; a run will not hash-check formal saves." } },
            { "ap.downloads.invalid", new[] { "請先選擇存在的下載資料夾。", "Choose an existing downloads folder first." } },
            { "ap.start.failed", new[] { "無法開始試用安裝，請查看下列原因。", "The trial install could not start; see the reason below." } },
            { "ap.owner.continue", new[] { "已提供指定檔案：建立新的執行與試用", "Supplied exact file: start a fresh run and trial" } },
            { "ap.owner.guidance", new[] { "以下為驗證過雜湊的唯讀交接資料。網址僅顯示文字；請自行下載指定檔案。繼續仍須重新驗證大小、雜湊、權利、掃描與預算，不會恢復舊執行或啟動遊戲。", "Digest-verified handoff, displayed as inert text. Download the exact file yourself. Continue rechecks size, hashes, rights, scan and budget; it never resumes the old run or launches the game." } },
            { "ap.owner.invalid", new[] { "交接或配額證據無法驗證；不顯示未驗證資料，也不開始執行。", "Handoff or quota evidence could not be verified; unverified data is not displayed and no run starts." } },
            { "ap.clear.failed", new[] { "無法清除停止要求；只能在沒有執行時清除一般檔案。", "Could not clear the stop request; only a plain file can be cleared, with no active run." } },
            { "ap.status.busy", new[] { "另一項工作仍在執行，未檢查政策狀態；結束後請重新讀取狀態。", "Another task is running; policy status was not checked. Refresh when it ends." } },
            { "ap.disabled", new[] { "尚未啟用", "Not enabled" } },
            { "ap.reason.bundle", new[] { "此啟動器版本未綁定擁有者政策，無法在此版本啟用。", "This launcher build is not bound to the owner's policy; it cannot be enabled in this build." } },
            { "ap.reason.policy", new[] { "擁有者尚未在政策中啟用此功能。", "The owner has not enabled this in the policy." } },
            { "ap.reason.consent", new[] { "請在「自動化同意」頁授予對應同意（automated_review 也使用 autopilot 同意）。", "Grant the matching consent on the Automation consent page (automated_review also uses the autopilot consent)." } },
            { "ap.reason.enabled", new[] { "政策與同意皆生效。", "Policy and consent are honoured." } },
            { "ap.reason.other", new[] { "尚未啟用（{0}）。", "Not enabled ({0})." } },
            { "ap.tools", new[] { "缺少受管理的 7-Zip：請在「工具」的自訂指令執行 ensure-tools（它會在 autopilot 的網路預算之外下載固定版本的 7-Zip）。", "Managed 7-Zip is missing: run ensure-tools from Tools > custom command (it downloads the pinned 7-Zip outside autopilot's network budget)." } },
            { "ap.pending", new[] { "有待處理或無法讀取的停止要求，不能開始。", "A stop request is pending or unreadable; Start is refused." } },
            { "ap.stage.pending", new[] { "SKSE 根目錄仍有待復原的階段作業或無法驗證的狀態；無法開始。", "SKSE root staging has an unresolved or unreadable rollback obligation; Start is refused." } },
            { "ap.stage.recover", new[] { "僅能依原始 R_stage 收據使用獨立的保護性 recover 指令；本頁的「還原」只處理 MO2 啟動標記，不可用於此義務。", "Only the original R_stage receipt-bound protective recover command may resolve this; the MO2 Restore button must not handle this obligation." } },
            { "ap.observed.off.STAGING_PENDING", new[] { "SKSE 階段還原義務未結清或無法讀取；禁止觀察式啟動。", "SKSE staging rollback is pending or unreadable; observed launch is disabled." } },
            { "ap.stop.requested", new[] { "已要求停止：目前階段結束後，在下一個檢查點停止（可能需要該階段的時間上限）；結果也可能是其他終止狀態。若本次執行先結束，停止要求會保留到你清除。", "Stop requested: the run stops at its next check after the current stage finishes (this can take up to the stage time limit); it may still end with another result. If the run finishes first, the request stays until you clear it." } },
            { "ap.stop.failed", new[] { "無法記錄停止要求，執行仍在進行。請重試。", "The stop request could not be recorded; the run continues. Retry." } },
            { "ap.stop.retry", new[] { "停止／重試停止要求", "Stop / retry stop request" } },
            { "ap.clear", new[] { "清除停止要求", "Clear stop request" } },
            { "ap.clear.confirm", new[] { "只清除此停止檔案？這也會讓在此視窗以外啟動的 autopilot 通過下一個檢查點繼續執行。", "Clear only this stop file? This also lets any autopilot started outside this window continue past its next check." } },
            { "ap.close", new[] { "關閉會立即結束執行。若在階段內結束，該執行即為最終狀態 HARD_STOP_INTERRUPTED，絕不接續，並可能留下部分安裝的 -nm- 資料夾及 MO2 的 modops\\new-installs\\.install-new-modlist.lock；之後執行會以 AUTOPILOT_TARGET_LOCKED 延後。請改用「停止」讓執行在檢查點結束。觀察式啟動期間：若此視窗擁有該次啟動，關閉會強制結束 MO2 與 Skyrim，並使獨立 MO2 實例保持封鎖，直到你按下「還原」；關閉還原的或擁有者不明的工作階段既不會強制結束也不會接管它，執行可能繼續，且在它結束之前還原會拒絕執行；若只有此啟動器被強制終止，啟動可能在背景繼續，在它結束之前還原會拒絕執行；Windows 關機或電腦當機會留下需要還原的中斷執行。確定要關閉並終止嗎？", "Closing ends the run now. If ended inside a stage, it is final (HARD_STOP_INTERRUPTED, never resumed) and may leave partially installed -nm- folders and the MO2 instance's modops\\new-installs\\.install-new-modlist.lock; later runs DEFER with AUTOPILOT_TARGET_LOCKED. Stop instead lets the run end at a check. During an observed launch: if this window owns the launch, closing kills MO2 and Skyrim and leaves the dedicated MO2 instance blocked until you press Restore; closing a restored or unknown-ownership session neither kills nor adopts it, so the runtime may continue and Restore refuses while it runs; if only this launcher is killed, the launch may continue in the background and Restore refuses until it has ended; a Windows shutdown or a PC crash leaves an interrupted run that needs Restore. Close and terminate?" } },
            { "ap.window", new[] { "已有另一個 Skyrim ModOps 啟動器視窗，不能再啟動。", "Another Skyrim ModOps launcher window is already open; a second cannot start." } },
            { "ap.orphan", new[] { "先前啟動器留下的執行仍在背景。禁止其他工作與清除停止要求；可按停止。每 5 秒檢查一次已記錄的程序，絕不依 PID 終止它。", "A run from an earlier launcher continues in the background. Other work and clearing Stop are blocked; you may request Stop. The recorded process is checked every 5 seconds and is never killed by PID." } },
            { "ap.orphan.unknown", new[] { "先前的自動安裝可能仍在執行或已中斷，無法確認程序身分。請先自行確認沒有 autopilot 執行，再清除啟動器紀錄。", "An earlier automatic install run may still be running or was interrupted; its process identity cannot be confirmed. Check that no autopilot is running before clearing the launcher record." } },
            { "ap.recovery", new[] { "我已確認：沒有 autopilot 執行", "I have checked: no autopilot is running" } },
            { "ap.recovery.confirm", new[] { "你已自行確認沒有 autopilot 執行？這只會清除啟動器的執行紀錄，不會清除停止檔、目標檔案或安裝鎖。", "Have you checked that no autopilot is running? This clears only the launcher's run record, never the stop file, target files or install lock." } },
            { "ap.orphan.close", new[] { "此視窗不擁有背景執行，絕不終止它。關閉會先要求停止，執行仍可能在背景繼續到下一個檢查點。要關閉嗎？", "This window does not own the background run and never kills it. Closing requests Stop first; the run may continue in the background until its next check. Close?" } },
            { "ap.orphan.result", new[] { "此執行期間啟動器曾關閉；結果來自其摘要。", "The launcher was closed during this run; the result comes from its summary." } },
            { "ap.orphan.noresult", new[] { "此執行在啟動器關閉期間結束；沒有可讀取的機器結果，請查看 REPORT.md。", "The run ended while the launcher was closed; no machine-readable result; see REPORT.md." } },
            { "ap.running", new[] { "執行中，已經過 {0}。進度僅顯示於詳細紀錄。", "Running, elapsed {0}. Progress is limited to the Details log." } },
            { "ap.noresult", new[] { "沒有可讀取的機器結果。", "No machine-readable result." } },
            { "ap.seelog", new[] { "請查看詳細紀錄與 REPORT.md。", "See the log and REPORT.md." } },
            { "ap.exit.0", new[] { "指令結束代碼為 0，但沒有機器可讀結果；不顯示為已通過稽核的試用安裝。", "The command exited 0 but wrote no machine-readable result; this is not shown as an audited trial." } },
            { "ap.exit.1", new[] { "硬性停止或失敗：請查看紀錄。", "Hard stop or failure: see the log." } },
            { "ap.exit.2", new[] { "參數錯誤：請查看紀錄。", "Usage error: see the log." } },
            { "ap.exit.3", new[] { "在結果記錄前已被拒絕或停止：請查看紀錄。", "Refused or stopped before a result was recorded: see the log." } },
            { "ap.exit.4", new[] { "已延後：請關閉 MO2／Skyrim／工具，然後開始新的執行。", "Deferred: close MO2/Skyrim/tools and start a new run." } },
            { "ap.exit.5", new[] { "還原失敗：請立即查看紀錄。", "Rollback failed: read the log now." } },
            { "ap.exit.other", new[] { "未預期的結束代碼 {0}；無法開始或當機：請查看紀錄。", "Unexpected exit {0}; could not start or crashed: see the log." } },
            { "ap.safety", new[] { "安全錯誤：{0}；{1}。請立即查看紀錄，勿開始其他工作。", "Safety error: {0}; {1}. Read the log now; do not start other work." } },
            { "ap.earlier", new[] { "執行資料夾已有先前執行，本次沒有開始新的執行。先前執行的終止狀態：{0}。", "The run folder already held a run; nothing new was started. Earlier run's recorded terminal: {0}." } },
            { "ap.marker", new[] { "曾開始執行，現在為最終狀態；試用設定檔、模組資料夾與安裝鎖可能仍保留。", "A run was started and is final; its trial profile, mod folders and the install lock may remain." } },
            { "ap.lock", new[] { "AUTOPILOT_TARGET_LOCKED：確認此 MO2 沒有任何 autopilot、安裝程式或其他啟動器視窗執行後，才可自行手動刪除下列安裝鎖。本頁絕不碰觸它。", "AUTOPILOT_TARGET_LOCKED: you may delete the install lock below by hand only after confirming that no autopilot, installer or other launcher window is running on this MO2 instance. This page never touches it." } },
            { "ap.report", new[] { "開啟 REPORT.md", "Open REPORT.md" } },
            { "ap.formal.PASS", new[] { "正式存檔雜湊未變", "Formal saves unchanged (hash check)" } },
            { "ap.formal.NOT_CONFIGURED", new[] { "未設定正式存檔基準：未檢查正式存檔", "No formal-save baseline configured: formal saves were not checked" } },
            { "ap.formal.UNVERIFIED", new[] { "正式存檔：未驗證", "Formal saves: not verified" } },
            { "ap.formal.CHANGED", new[] { "正式存檔已變更：立即停止其他工作並查看紀錄", "Formal saves CHANGED: stop other work and read the log now" } },
            { "ap.source.series", new[] { "結果記錄的正式存檔基準來源：{0}；run_reusable={1}（僅供參考；按「開始」是沿用共用預算的全新執行）。", "Summary's formal baseline source: {0}; run_reusable={1} (information only; Start begins a fresh run that carries the shared budget)." } },
            { "ap.source", new[] { "結果記錄的正式存檔基準來源：{0}；run_reusable={1}（僅供參考，仍須新執行）。", "Summary's formal baseline source: {0}; run_reusable={1} (information only; still start a new run)." } },
            { "ap.result.TRIAL_INSTALLED_AUDITED", new[] { "自動政策試用安裝：試用設定檔已安裝並通過靜態稽核——不是人工審查、不是執行期 QA、不是最終驗收（FINAL_ACCEPT），品質未評估；正式設定檔與存檔未被升格或同步，試用設定檔留在 MO2 供你檢查。", "Automated-policy trial install: trial profile installed and statically audited — not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed. Nothing was promoted or synced; the trial profile stays in MO2 for you to inspect." } },
            { "ap.result.TRIAL_INSTALLED_AUDIT_INCOMPLETE", new[] { "試用設定檔已安裝，靜態稽核未完成；不是 PASS，未執行實機 QA。", "Trial profile installed, static audit incomplete; not PASS, runtime QA not run." } },
            { "ap.result.TRIAL_CODE_SIGNALS_ONLY", new[] { "觀察式啟動只看程式訊號：試用設定檔已啟動並還原執行個體，沒有視覺判斷——不是 PASS、不是完整 QA、不是最終驗收（FINAL_ACCEPT）。", "Observed launch ended on code signals only: the trial profile was launched and the instance restored, with no visual verdict — not PASS, not full QA, not FINAL_ACCEPT." } },
            { "ap.result.ROLLBACK_FAILED", new[] { "還原失敗：試用安裝可能沒有完整還原，請立即查看紀錄。", "Rollback failed: the trial install may not have been rolled back; read the log now." } },
            { "ap.result.HARD_STOP", new[] { "硬性停止：請查看紀錄，勿自動重試。", "Hard stop: see the log; do not retry automatically." } },
            { "ap.result.FAIL", new[] { "失敗：請查看紀錄。", "Failed: see the log." } },
            { "ap.result.DEFER", new[] { "已延後：請處理紀錄中的原因，再開始新的執行。", "Deferred: resolve the logged reason and start a new run." } },
            { "ap.result.DEFER.series", new[] { "已延後：這次執行在此結束；按「開始」會是沿用共用預算的全新執行。", "Deferred: this run ends here; Start begins a fresh run that carries the shared budget." } },
            { "ap.result.RATE_LIMITED", new[] { "已達提供者的速率上限，這次執行已停止；之後的執行要等到紀錄的重置時間才會開始，不會自動重試。", "The provider rate limit was reached and the run stopped; a later run waits for the recorded reset and nothing is retried automatically." } },
            { "ap.result.STOPPED", new[] { "已停止：若要繼續，請自行清除停止要求後開始新的執行。", "Stopped: to continue, clear the stop request yourself and start a new run." } },
            { "ap.result.AUDIT_FINDINGS", new[] { "靜態稽核發現問題，請查看報告。", "Static audit findings: inspect the report." } },
            { "ap.result.NOTHING_ELIGIBLE", new[] { "沒有符合資格的候選。", "Nothing eligible." } },
            { "ap.result.NEEDS_OWNER_ACTION", new[] { "需要人工處理；共用預算已保留，不會自動重試。", "Owner action is required; shared spend is retained, with no automatic retry." } },
            { "ap.result.NOT_QUALIFIED", new[] { "資格未通過；新執行必須提供已變更的資格證據。", "Not qualified; a fresh run requires changed qualification evidence." } },
            { "ap.result.UNKNOWN", new[] { "資格證據不足；共用預算已保留，不能以重複開始代替證據更新。", "Qualification is unknown; spend is retained and another Start cannot substitute for changed evidence." } },
            { "ap.result.OVER_BUDGET", new[] { "超出預算，沒有完成試用安裝。", "Over budget; trial install not completed." } },
            { "ap.result.PINS_CONTRADICT", new[] { "固定候選互相矛盾，請查看紀錄。", "Candidate pins contradict; see the log." } },
            { "ap.result.PIN_INVALID", new[] { "固定候選無效，請查看紀錄。", "Invalid candidate pin; see the log." } },
            { "ap.result.ROUTE_WOULD_FETCH", new[] { "此路徑需要擷取，已拒絕。", "The route would fetch; refused." } },
            { "ap.result.TOOL_MISSING", new[] { "缺少工具：請查看紀錄；若為 7-Zip，請到「工具」執行 ensure-tools。", "Tool missing: see the log; for 7-Zip, run ensure-tools from Tools." } },
            { "ap.result.CAP_REACHED", new[] { "已達上限，未完成。", "Cap reached; not completed." } },
            { "ap.result.AUTONOMY_DISABLED", new[] { "自動化尚未啟用；請查看政策與同意原因。", "Autonomy disabled; inspect the policy and consent reasons." } },
            { "ap.observed", new[] { "觀察式啟動（只看程式訊號）", "Observed launch (code signals only)" } },
            { "ap.observed.notstarted", new[] { "觀察式啟動沒有發生：檢查未完成，或設定在啟動前已變更。沒有啟動任何執行。", "The observed start did not happen: a check did not finish, or a setting changed before the launch was requested. No run was started." } },
            { "ap.observed.idle", new[] { "安裝與稽核完成後會立即啟動遊戲，不會等待電腦閒置。請讓電腦保持未鎖定、Steam 保持執行；遊戲執行的約兩分鐘內請勿使用鍵盤或滑鼠，否則結果會延後。", "The game starts right after the install and audit; the run does not wait for the PC to be idle. Keep the PC unlocked with Steam running, and do not use the keyboard or mouse during the roughly two minutes the game runs: input then makes the result deferred." } },
            { "ap.observed.off.BUSY", new[] { "有執行、系列或其他工作進行中時，無法使用觀察式啟動。", "Observed launch is unavailable while a run, a series or another task is active." } },
            { "ap.observed.off.STATUS", new[] { "無法使用觀察式啟動：讀不到政策狀態。請重新讀取狀態。", "Observed launch is unavailable: the policy status could not be read. Refresh the status." } },
            { "ap.observed.off.NOT_HONOURED", new[] { "無法使用觀察式啟動：其政策或同意尚未生效（見上方狀態與「自動化同意」頁）。", "Observed launch is unavailable: its policy path or consent is not in effect (see the status above and the Automation consent page)." } },
            { "ap.observed.off.DEDICATED_UNSET", new[] { "無法使用觀察式啟動：尚未設定獨立 MO2 實例。請到「設定」設定並標記。", "Observed launch is unavailable: no dedicated MO2 instance is set. Set and mark one under Settings." } },
            { "ap.observed.off.DEDICATED_INVALID", new[] { "無法使用觀察式啟動：獨立 MO2 實例的 dedicated-instance check 失敗（標記缺失或無效、有待處理的還原，或其他檢查項目失敗）。請查看紀錄。", "Observed launch is unavailable: the dedicated MO2 instance failed dedicated-instance check (marker missing or invalid, a restore pending, or another row failed). See the log." } },
            { "ap.observed.off.BASELINE", new[] { "無法使用觀察式啟動：尚未建立正式存檔基準。請到「設定」建立。", "Observed launch is unavailable: no formal-save baseline exists. Create it under Settings." } },
            { "ap.start.observed", new[] { "開始一次試用安裝與觀察式啟動", "Start one trial install and observed launch" } },
            { "ap.intro.observed", new[] { "一次開始只執行一次新的試用安裝與靜態稽核，之後僅在你標記的獨立 MO2 實例中進行一次只看程式訊號的 Skyrim 觀察式啟動。這是單次執行：不是系列，也不會自動重試。不是實機 QA，結果絕不是 PASS。遊戲版本使用工具預設 1.7.104。", "One Start runs ONE new trial install and static audit, then, only in the dedicated MO2 instance you marked, one observed launch of Skyrim for code signals only. It is a single run: never a series, never retried. It is not runtime QA and never ends in PASS. Uses the toolkit's default game version 1.7.104." } },
            { "ap.target.observed", new[] { "此執行會在下方顯示的獨立 MO2 實例（絕不是你自己的 MO2 實例）新增試用設定檔 <MO2>\\profiles\\<label> -nm-<id>、其模組資料夾與安裝紀錄，然後透過它啟動 Skyrim。啟動正常結束後，會還原該實例自身的 MO2 檔案，並刪除 overwrite、logs、webcache 與 crash dumps 中新增的檔案（新的記錄檔與當機傾印會保留有上限的副本作為證據）；試用設定檔本身不會還原，會保留新的存檔與設定。發生當機、回歸、保護失敗、證據格式錯誤或未知結果時，不還原也不刪除任何檔案，實例會保持封鎖，直到你按下「還原」。SKSE 及其外掛也會在你的 My Games SKSE 資料夾寫入檔案；這些既不檢查也不還原。MO2、Steam 與遊戲可能在工具的預算之外使用網路。執行結束前請勿使用 MO2、Skyrim 或這台電腦。", "The run adds a new trial profile <MO2>\\profiles\\<label> -nm-<id>, its mod folders and installer records to the dedicated MO2 instance shown below (never your own MO2 instance), then launches Skyrim through it. After a clean launch it restores that instance's own MO2 files and deletes new files in overwrite, logs, webcache and crash dumps (bounded copies of new logs and crash dumps are kept as evidence); the trial profile itself is not restored and keeps its new saves and settings. After a crash, a regression, a protection failure, malformed evidence or an unknown outcome nothing is restored or deleted, and the instance stays blocked until you press Restore. SKSE and its plugins also write files in your My Games SKSE folder; those are neither checked nor restored. MO2, Steam and the game may use the network outside the toolkit's budget. Do not use MO2, Skyrim or this PC until the run ends." } },
            { "ap.dedicated.root", new[] { "觀察式啟動專用的獨立 MO2 實例（autopilot_mo2_root；絕不是你自己的 MO2 實例）", "Dedicated MO2 instance for observed launches (autopilot_mo2_root; never your own MO2 instance)" } },
            { "ap.dedicated.root.bad", new[] { "獨立 MO2 實例必須是以磁碟機代號開頭的完整資料夾路徑，不能是你自己的 MO2 實例，也不能包含它或位於它之內。", "The dedicated MO2 instance must be a full folder path that starts with a drive letter, is not your own MO2 instance, and neither contains it nor lies inside it." } },
            { "ap.dedicated.root.busy", new[] { "有指令或自動執行正在進行時，無法變更或清除獨立 MO2 實例；請等它結束後再試。", "The dedicated MO2 instance cannot be changed or cleared while a command or an autopilot run is active; try again after it has ended." } },
            { "ap.dedicated.root.pending", new[] { "目前的獨立 MO2 實例有待處理的啟動還原標記；請先還原，再變更或清除此設定。", "The current dedicated MO2 instance holds a pending launch-restore marker; restore it before changing or clearing this setting." } },
            { "ap.dedicated.mark", new[] { "標記為獨立實例", "Mark as dedicated instance" } },
            { "ap.dedicated.confirm.head", new[] { "要把這個資料夾標記為獨立 MO2 實例嗎？\n{0}\n", "Mark this folder as the dedicated MO2 instance?\n{0}\n" } },
            { "ap.dedicated.confirm", new[] { "不要在這個實例中遊玩；其中可拋棄試用設定檔的存檔不受正式存檔基準涵蓋（規則 v1）；它會成為唯一的自動啟動目標。", "Never play in this instance; saves of disposable trial profiles here are exempt from formal-save baseline coverage (rule v1); it becomes the only automatic launch target." } },
            { "ap.dedicated.state.marked", new[] { "已標記為獨立實例。", "Marked as the dedicated instance." } },
            { "ap.dedicated.state.unmarked", new[] { "尚未標記。", "Not marked." } },
            { "ap.dedicated.state.pending", new[] { "此實例有待處理的啟動還原標記；請先還原。", "A launch-restore marker is pending in this instance; restore it first." } },
            { "ap.dedicated.marked", new[] { "已標記獨立 MO2 實例：{0}", "The dedicated MO2 instance is marked: {0}" } },
            { "ap.dedicated.mark.failed", new[] { "未標記獨立 MO2 實例：{0}", "The dedicated MO2 instance was not marked: {0}" } },
            { "ap.restoreinstance", new[] { "在啟動中斷後還原獨立 MO2 實例", "Restore the dedicated MO2 instance after an interrupted launch" } },
            { "ap.restoreinstance.confirm", new[] { "要還原在執行 {0} 的啟動中斷後留下的獨立 MO2 實例嗎？這是由你啟動的回復：它會依該次執行的快照還原實例自身的 MO2 檔案，並在最後移除待處理標記。啟動仍在執行時它會拒絕，也不會更動你的正式存檔。紀錄會寫入 {1}。", "Restore the dedicated MO2 instance after the interrupted launch of run {0}? This is the owner-started rollback: it restores the instance's own MO2 files from that run's snapshot and removes the pending marker last. It refuses while a launch is still running and never touches your formal saves. A record is written to {1}." } },
            { "ap.restoreinstance.RECOVERED", new[] { "還原完成：指令回報 RECOVERED。", "Restore finished: the command reported RECOVERED." } },
            { "ap.restoreinstance.HARD_STOP", new[] { "還原已停止（HARD_STOP）：沒有再變更任何內容。請查看原因與紀錄。", "Restore stopped (HARD_STOP): nothing further was changed. Read the reasons and the log." } },
            { "ap.restoreinstance.DEFER", new[] { "還原已延後：請關閉 MO2、Skyrim 與工具，再按一次「還原」。", "Restore deferred: close MO2, Skyrim and the tools, then press Restore again." } },
            { "ap.restoreinstance.held", new[] { "還原被拒絕：仍有啟動程序持有還原守衛（較早的啟動器視窗或其他程序留下的執行）。沒有變更任何內容。請在該執行結束後再試。", "Restore refused: a launch process still holds the recovery guard (a run from an earlier launcher window or another process). Nothing was changed. Try again after that runtime has ended." } },
            { "ap.restoreinstance.ROLLBACK_FAILED", new[] { "還原失敗（ROLLBACK_FAILED）：獨立 MO2 實例可能只還原了一部分，並保持封鎖。請立即查看紀錄。", "Restore failed (ROLLBACK_FAILED): the dedicated MO2 instance may be partly restored and stays blocked. Read the log now." } },
            { "ap.restoreinstance.usage", new[] { "還原未開始（結束代碼 2）：命令列或獨立實例設定被拒絕。請查看紀錄。", "Restore did not start (exit 2): the command line or the dedicated-instance setting was refused. See the log." } },
            { "ap.restoreinstance.out", new[] { "還原未開始：存放其紀錄的資料夾被拒絕（{0}）。沒有變更任何內容。", "Restore did not start: the folder for its record was refused ({0}). Nothing was changed." } },
            { "ap.restoreinstance.unparsed", new[] { "還原結束時的結果無法讀取（結束代碼 {0}）。在還原回報 RECOVERED 之前，實例保持封鎖；在重新啟動啟動器之前，此視窗也會一直封鎖新的執行。請查看紀錄。", "Restore ended with a result that could not be read (exit {0}). The instance stays blocked until a restore reports RECOVERED, and new runs stay blocked in this launcher window until it is restarted. See the log." } },
            { "ap.restoreinstance.blocked", new[] { "在你檢查過獨立 MO2 實例與正式存檔之前，此視窗已封鎖新的執行；重新啟動啟動器即可解除封鎖。", "New runs are blocked in this launcher window until you have checked the dedicated MO2 instance and the formal saves; restarting the launcher clears the block." } },
            { "ap.restoreinstance.formalstop", new[] { "還原已停止（HARD_STOP），並回報了正式存檔的狀況：獨立 MO2 實例可能已有部分變更。請查看原因與紀錄。", "Restore stopped (HARD_STOP) with a formal-save fact: the dedicated MO2 instance may be partly changed. Read the reasons and the log." } },
            { "ap.restoreinstance.formal", new[] { "在你檢查過正式存檔並重新啟動啟動器之前，此視窗已停用新的執行。", "New runs are disabled in this window until you have checked the formal saves and restarted the launcher." } },
            { "ap.restoreinstance.marker.unreadable", new[] { "launch-restore-pending.json 存在但無法讀取，因此不提供「還原」。請自行檢查獨立 MO2 實例。", "launch-restore-pending.json exists but cannot be read, so Restore is not offered. Inspect the dedicated MO2 instance by hand." } },
            { "ap.guidance.pending", new[] { "launch-restore-pending.json 存在：請勿清除鎖定；請先執行「還原獨立 MO2 實例」。", "launch-restore-pending.json exists: do not clear the lock; run Restore the dedicated MO2 instance first." } },
            { "ap.guidance.unknown", new[] { "launch-restore-pending.json 可能存在：若存在，請勿清除鎖定；請先執行「還原獨立 MO2 實例」。", "launch-restore-pending.json may exist: if it does, do not clear the lock; run Restore the dedicated MO2 instance first." } },
            { "ap.guidance.notverified", new[] { "待處理啟動標記已移除，但還原後的實例未能驗證：開始下一次執行前請先檢查獨立 MO2 實例。", "The pending-launch marker was removed but the restored instance did not verify: inspect the dedicated MO2 instance before another run." } },
            { "ap.guidance.next", new[] { "獨立 MO2 實例已還原，其待處理標記已移除。中斷的執行維持最終狀態。還原從不清除鎖定：若 modops/new-installs/.install-new-modlist.lock 仍然存在，請在確認沒有 autopilot 或安裝程式在執行後自行清除。新的執行需要新的執行資料夾與新的試用標籤。", "The dedicated MO2 instance is restored and its pending marker is removed. The interrupted run stays final. Recovery never clears a lock: if modops/new-installs/.install-new-modlist.lock still exists, clear it yourself only after confirming that no autopilot or installer is running. A new run needs a new run directory and a new trial label." } },
            { "ap.guidance.formal", new[] { "獨立 MO2 實例已還原，其待處理標記已移除，但事後正式存檔已變更或無法驗證。在你檢查過正式存檔之前，請勿開始新的執行，也不要變更 MO2 或遊戲中的任何內容。", "The dedicated MO2 instance is restored and its pending marker is removed, but the formal saves changed or could not be verified afterwards. Start no new run and change nothing in MO2 or the game until the owner has checked the formal saves." } },
            { "ap.runtime", new[] { "執行期：{0}（{1}）", "Runtime: {0} ({1})" } },
            { "ap.defer.notlaunched", new[] { "試用設定檔已安裝並稽核，但沒有啟動遊戲。這不是 PASS。重新開始會建立新的安裝。", "The trial was installed and audited but not launched. This is not PASS. A new Start creates a new installation." } },
            { "ap.defer.interfered", new[] { "試用設定檔已啟動；因為記錄到擁有者干擾，觀察被延後。這不是 PASS。重新開始會建立新的安裝。", "The trial was launched; observation was deferred because owner interference was recorded. This is not PASS. A new Start creates a new installation." } },
            { "ap.defer.restore", new[] { "還原已延後：MO2、Skyrim 或工具仍在執行。待還原標記仍保留，沒有寫入任何內容。這不是 PASS。請先關閉它們，再按「還原」。", "Restore was deferred: MO2, Skyrim or a tool was still running. The pending marker is kept and nothing was written. This is not PASS. Close them, then press Restore." } },
            { "ap.defer.unknown", new[] { "無法確定是否已啟動 Skyrim。這不是 PASS；請先查看 REPORT.md 再重新開始。", "Whether Skyrim was launched is unknown. This is not PASS; read REPORT.md before starting again." } },
            { "ap.restore.generic", new[] { "獨立 MO2 實例可能仍保留這次啟動的變更。請勿開始其他執行；若下方出現「還原獨立 MO2 實例」，請使用它。", "The dedicated MO2 instance may still hold this launch's changes. Start no other run; use Restore the dedicated MO2 instance, below, if it is offered." } },
            { "ap.summary.unreadable", new[] { "沒有可讀取的機器結果；觀察式啟動的摘要無法使用。這不是結果，請查看 REPORT.md 與紀錄。", "No readable machine result; the observed launch's summary is unusable. This is not a result; see REPORT.md and the log." } },
            { "ap.restore.unrecorded", new[] { "這次還原的結果沒有被記錄。在控制端開始任何動作之前，請先告訴它。", "This Restore's result was not recorded. Tell the controller before it starts anything." } },
            { "ap.stop.unrecorded.entry", new[] { "已按下停止，但停止檔案無法寫入。控制端的路徑不會再開始任何動作；請告訴控制端。", "Stop was pressed but could not be written. Nothing more starts from the controller's route; tell the controller." } },
            { "ap.stop.unrecorded.record", new[] { "停止或清除已生效，但沒有被記錄。在控制端開始任何動作之前，請先告訴它。", "Stop or Clear is in force, but it was not recorded. Tell the controller before it starts anything." } },
            { "ap.child.unrecorded", new[] { "已啟動的程序沒有被記錄（子程序紀錄）；程序仍在執行。", "A started process was not recorded (child record); it keeps running." } },
            { "ap.anchor.none", new[] { "這次執行沒有寫入路徑錨點（{0}）。", "No route anchor was written for this run ({0})." } },
            { "ap.anchor.failed", new[] { "無法寫入路徑錨點；在下一次有錨點的執行之前，控制端的路徑會拒絕。", "The route anchor could not be written; the controller's route refuses until the next anchored run." } },
            { "ap.route.window", new[] { "委派請求 {0}", "Delegated request {0}" } },
            { "ap.route.result.failed", new[] { "無法寫入委派請求的結果", "The delegated request's result could not be written" } },
            { "autonomy.intro", new[] { "所有自動化功能預設停用；同意不等於啟用。autopilot 的同意也涵蓋 automated_review。擁有者已核准自動化修正案；每個功能仍須擁有者在政策中啟用。", "All autonomy paths ship disabled; consent is not enablement. The autopilot consent also covers automated_review. The owner approved the autonomy amendment; each path still needs the owner to enable it in the policy." } },
            { "autonomy.save", new[] { "儲存同意", "Save consent" } },
            { "autonomy.withdraw", new[] { "全部撤回", "Withdraw all" } },
            { "autonomy.refresh", new[] { "重新讀取狀態", "Refresh status" } },
            { "autonomy.confirm", new[] { "同意上方英文原文：{0}", "Consent to the English text above: {0}" } },
            { "autonomy.translation", new[] { "繁體中文說明翻譯（非同意原文）：", "Traditional Chinese explanatory translation (not the consented text): " } },
            { "autonomy.translation.missing", new[] { "(無對應翻譯；以英文原文為準)", "(translation unavailable; the English text is authoritative)" } },
            { "autonomy.unreadable", new[] { "無法驗證狀態或聲明；不可儲存同意。", "Status or statements could not be verified; saving consent is disabled." } },
            { "autonomy.path", new[] { "無法解析使用者同意的絕對路徑；不可儲存或撤回。", "The consent path is not rooted; Save and Withdraw are disabled." } },
            { "autonomy.honoured", new[] { "生效", "honoured" } },
            { "autonomy.not_honoured", new[] { "未生效", "not honoured" } },
            { "autonomy.write_failed", new[] { "無法寫入同意：", "Could not write consent: " } },
            { "log.toggle", new[] { "詳細紀錄", "Details" } },
            { "auto.title", new[] { "全自動更新", "Automatic update" } },
            { "home.gosettings", new[] { "前往設定修正", "Fix in Settings" } },
            { "tools.title", new[] { "常用工具", "Tools" } },
            { "qa.title", new[] { "一鍵自動檢查（部分實機測試）", "One-click automated checks (partial runtime test)" } },
            { "settings.paths", new[] { "資料夾", "Folders" } }, { "settings.profiles", new[] { "設定檔", "Profiles" } },
            { "settings.other", new[] { "Nexus", "Nexus" } },
            { "settings.profiles.note", new[] { "正式設定檔不會被直接修改：更新先套用到測試用設定檔，實機測試通過後才同步。測試用設定檔使用自己的存檔資料夾。",
                                                "The main profile is never changed directly: updates go to the QA profile and are synced only after runtime QA passes. The QA profile keeps its own saves." } },
            { "advisor.ask", new[] { "想安裝哪個模組？", "Which mod do you want to add?" } },
            { "advisor.intro", new[] { "貼上 Nexus 模組網址或編號。程式會檢查需求模組是否已安裝、是否註明支援遊戲 1.7、是否被你的規則停用、作者多久沒有更新，再依固定規則給出建議；不由 AI 判斷。",
                                       "Paste a Nexus mod URL or number. The toolkit checks whether its requirements are installed, whether it names game 1.7, whether your rules hold it and how long it has gone without updates, then recommends by fixed rules; no AI decides." } },
            { "advisor.check", new[] { "檢查", "Check" } },
            { "advisor.checkreq", new[] { "檢查需求模組：{0}", "Check requirement: {0}" } }, { "trial.notisolated", new[] { "已有名為 {0} 的設定檔，但它沒有使用自己的存檔，因此不會使用它", "A profile named {0} exists but does not keep its own saves, so it is not used" } }, { "trial.ready", new[] { "試用設定檔 {0} 已準備好：在 MO2 選擇它，用 MO2 安裝這個模組並只在此設定檔啟用；它使用自己的存檔，正式設定檔不受影響", "The trial profile {0} is ready: select it in MO2, install the mod with MO2 and enable it there only; it keeps its own saves and the main profile is untouched" } }, { "rec.enable_in_profile", new[] { "MO2 裡已經有這個模組（其他設定檔安裝的）：在 MO2 選擇測試用設定檔，勾選它並啟用它的外掛，到「實機測試」執行一次測試，通過後按該頁的「同步到正式設定檔」", "MO2 has this mod already (another profile installed it): select the QA profile in MO2, tick it and enable its plugins, run Runtime QA, and when it passes press \"Sync to the main profile\" on that page" } },
            { "advisor.install", new[] { "安裝到測試用設定檔", "Install into the QA profile" } },
            { "advisor.trial", new[] { "建立試用設定檔", "Prepare a trial profile" } },
            { "advisor.open", new[] { "開啟 Nexus 頁面", "Open on Nexus" } },
            { "advisor.gohome", new[] { "到首頁用全自動更新", "Update it from Home" } },
            { "advisor.note", new[] { "安裝到測試用設定檔會走完整流程：安裝、修補、重新生成、實機測試，通過後才同步到正式設定檔；需要在 Nexus 網頁按下載的檔案會自動開頁面，下載完成後自動接續。試用設定檔是正式設定檔的複製（不含存檔、使用自己的存檔資料夾），請在 MO2 中把模組只安裝並啟用到它。", "Installing into the QA profile runs the whole cycle: install, patch, regenerate, runtime QA, and only then the sync to the main profile; files Nexus hands out only on its website open in the browser and the install resumes once they are downloaded. A trial profile is a copy of the main profile (no saves, its own save folder); install the mod into it with MO2 itself and enable it there only." } },
            { "verdict.OK", new[] { "適合", "Suitable" } }, { "verdict.CAUTION", new[] { "需注意", "Caution" } }, { "verdict.BLOCKED", new[] { "不建議", "Not recommended" } },
            { "rec.install_qa", new[] { "建議：安裝到測試用設定檔（實機測試通過才同步到正式設定檔）", "Recommended: install into the QA profile (synced to the main profile only after runtime QA passes)" } },
            { "rec.trial_profile", new[] { "建議：先在獨立的試用設定檔試玩", "Recommended: try it in a separate trial profile first" } },
            { "rec.update", new[] { "已安裝：用首頁的全自動更新保持最新", "Installed already: keep it current with the automatic update on Home" } },
            { "rec.requirements_first", new[] { "建議：先處理需求模組（未安裝或未啟用）——逐一按下方按鈕檢查並處理，完成後再回來安裝這個模組", "Recommended: resolve the requirements first (missing or disabled); check each with the buttons below, then come back to this mod" } },
            { "rec.none", new[] { "不建議安裝", "Not recommended to install" } },
            { "reason.MOD_NOT_PUBLISHED", new[] { "Nexus 上的狀態是 {status}（已下架或隱藏）", "Nexus lists it as {status} (removed or hidden)" } },
            { "reason.NO_MAIN_FILE", new[] { "Nexus 沒有主要檔案", "Nexus lists no main file" } },
            { "reason.HELD_BY_RULES", new[] { "被你的規則設為停用：{reason}", "Your rules keep it disabled: {reason}" } },
            { "reason.ALREADY_INSTALLED", new[] { "已安裝為 {folder}", "Installed as {folder}" } },
            { "reason.REQUIREMENT_OK", new[] { "需求模組 {name}：已安裝並啟用", "Requirement {name}: installed and enabled" } },
            { "reason.REQUIREMENT_DISABLED", new[] { "需求模組 {name}：已安裝但在設定檔中停用（{folder}）", "Requirement {name}: installed but disabled in the profile ({folder})" } },
            { "reason.REQUIREMENT_MISSING", new[] { "需求模組 {name}：尚未安裝", "Requirement {name}: not installed" } },
            { "reason.REQUIREMENT_EXTERNAL_PRESENT", new[] { "外部需求 {name}：已在遊戲資料夾找到", "External requirement {name}: found in the game folder" } },
            { "reason.REQUIREMENT_EXTERNAL", new[] { "外部需求 {name}：不在 Nexus 上，請自行確認", "External requirement {name}: not on Nexus; check it yourself" } },
            { "reason.RUNTIME_NOTE", new[] { "檔案 {file} 註明支援遊戲 1.7", "The file {file} names game 1.7" } },
            { "reason.NO_RUNTIME_NOTE", new[] { "SKSE 模組的檔案沒有註明支援 1.7；安裝時會自動檢查 DLL 相容性", "An SKSE mod whose files name no 1.7 build; the installer checks its DLLs" } },
            { "reason.STALE", new[] { "作者已 {years} 年沒有更新", "Not updated for {years} years" } },
            { "reason.ADULT", new[] { "Nexus 標記為成人內容", "Marked as adult content on Nexus" } },
            { "reason.TRIAL_CATEGORY", new[] { "分類「{category}」會改變玩法或動作，建議先試玩", "Category {category} changes how the game plays; try it first" } },
            { "reason.SEVERAL_MAIN_FILES", new[] { "有 {count} 個主要檔案，預設選最新的 {file}", "{count} main files; the newest ({file}) is proposed" } },
            { "trial.created", new[] { "已建立試用設定檔 {0}（複製自 {1}，不含存檔）", "Created the trial profile {0} (copied from {1}, without saves)" } },
            { "model.text", new[] { "翻譯用文字模型", "Text model (translation)" } },
            { "model.text.intro", new[] { "工具只用文字模型做翻譯，每句譯文都要通過固定規則檢查才會匯入。可選本機伺服器、使用你自己 API 金鑰的雲端服務（可能產生費用）、透過官方 Claude Code 使用你的 Claude 訂閱，或透過官方 Gemini CLI 使用你的 Google 帳號（兩者都是雲端，不需 API 金鑰）。",
                                          "The toolkit uses a text model only to translate, and every translated line must pass fixed checks before it is imported. Pick a local server, a cloud provider with your own API key (it may cost money), your Claude subscription through the official Claude Code, or your Google account through the official Gemini CLI (both cloud, no API key)." } },
            { "model.probe", new[] { "偵測", "Probe" } }, { "model.custom.local", new[] { "其他本機端點", "Other local endpoint" } },
            { "model.customsrc", new[] { "自訂本機端點", "Custom local endpoint" } },
            { "model.notlocal", new[] { "只接受本機位址（127.0.0.1 或 localhost）。", "Only local addresses (127.0.0.1 or localhost) count as local." } },
            { "model.vision", new[] { "System One 視覺模型（實機測試）", "System One vision model (runtime QA)" } },
            { "model.vision.intro", new[] { "實機測試時由 xor 1.2（Qwen3.6-35B-A3B 加視覺投影檔，由 llama.cpp 在本機回送位址提供服務，以 CPU 為主，讓遊戲保有 GPU）看畫面回答固定的問題（例如是否顯示血條），據此操作遊戲；它不做任何決定，判定一律由程式完成。",
                                            "During runtime QA, xor 1.2 (Qwen3.6-35B-A3B with its vision projector, served by llama.cpp on loopback, CPU-first so the game keeps the GPU) looks at the screen and answers fixed questions (is the health bar showing?) to drive the game; it decides nothing, every verdict comes from code." } },
            { "model.vision.dir", new[] { "資料夾", "Folder" } },
            { "model.vision.models", new[] { "models 資料夾（模型檔與視覺投影檔 mmproj）", "models folder (a model file and its vision projector, mmproj)" } },
            { "model.vision.nomodels", new[] { "沒有 models 資料夾", "no models folder" } }, { "model.vision.nomodel", new[] { "沒有模型檔", "no model file" } },
            { "model.vision.noprojector", new[] { "沒有視覺投影檔", "no vision projector" } },
            { "model.vision.url", new[] { "本機網址", "Loopback URL" } }, { "model.vision.default", new[] { "預設", "default" } },
            { "model.vision.pick", new[] { "選擇資料夾…", "Choose folder…" } }, { "model.vision.qa", new[] { "前往實機測試", "Go to runtime QA" } },
            { "model.vision.check", new[] { "檢查 sidecar 狀態", "Check sidecar" } },
            { "model.vision.check.note", new[] { "只讀取狀態：不會啟動、停止或結束伺服器，也不會傳送畫面。伺服器是否在執行，只在這裡和實機測試啟動時檢查。",
                                                 "Reads the status only: it never starts, stops or kills the server and sends no image. Whether the server runs is checked only here and when a runtime QA launch starts." } },
            { "model.vision.checking", new[] { "正在檢查 System One sidecar…（最多 20 秒）", "Checking the System One sidecar… (20 seconds at most)" } },
            { "sidecar.ready", new[] { "System One sidecar 已就緒，模型：{0}", "The System One sidecar is ready, model: {0}" } },
            { "sidecar.unavailable", new[] { "System One sidecar 無法使用：{0}", "The System One sidecar is unavailable: {0}" } },
            { "sidecar.timeout", new[] { "{0} 秒內沒有回應", "no answer within {0} seconds" } },
            { "sidecar.unreadable", new[] { "狀態輸出無法讀取", "the status output could not be read" } },
            { "sidecar.exit", new[] { "程式結束碼 {0}", "exit code {0}" } },
            { "sidecar.noclient", new[] { "找不到 tools/system_one_client.py", "tools/system_one_client.py was not found" } },
            { "language", new[] { "語言", "Language" } },
            { "auto.start", new[] { "開始全自動更新", "Start full automatic update" } },
            { "auto.stop", new[] { "停止", "Stop" } },
            { "auto.runtime", new[] { "包含實機測試（需要視覺模型與正式存檔基準）", "Include runtime QA (needs the vision model and a formal-save baseline)" } },
            { "auto.watch", new[] { "等待下載時自動接續", "Resume automatically when downloads arrive" } },
            { "auto.repeat", new[] { "每隔幾小時自動檢查更新（0 = 關閉）", "Check for updates every N hours (0 = off)" } },
            { "auto.intro", new[] { "偵測硬體、檢查 Nexus 與 GitHub 上的新版本，然後安裝、修補、重新生成、翻譯並（可選）實機驗證。每個判定都由程式決定；失敗的步驟會自動還原。Nexus 對非 Premium 帳號只能在網頁上按下載，這一步會為你開好頁面，下載完成後自動接續。",
                                    "Detects the hardware, checks Nexus and GitHub for newer files, then installs, patches, regenerates, translates and (optionally) verifies in game. Code makes every verdict; a failed step rolls back. Nexus only hands files to accounts without Premium through its website: the pages open for you and the update resumes when the downloads arrive." } },
            { "state.ready", new[] { "準備就緒", "Ready" } }, { "state.running", new[] { "執行中…", "Running…" } },
            { "state.waitdl", new[] { "等待你在 Nexus 網頁按下載；檔案一到就自動接續", "Waiting for you to click Download on Nexus; resumes as soon as the files arrive" } },
            { "state.defer", new[] { "延後（遊戲或你正在使用電腦），{0} 分鐘後重試", "Deferred (the game or you are busy); retrying in {0} minutes" } },
            { "state.done", new[] { "完成：模組已是最新", "Done: the modlist is up to date" } },
            { "state.failed", new[] { "失敗：請看下方訊息（已自動還原）", "Failed: see the messages below (rolled back)" } },
            { "state.rollback", new[] { "還原失敗：請立即查看下方訊息", "Rollback failed: read the messages below now" } },
            { "state.next", new[] { "下次自動檢查：{0}", "Next automatic check: {0}" } },
            { "check.title", new[] { "環境檢查", "Environment" } },
            { "check.python", new[] { "Python 3.11 以上", "Python 3.11 or newer" } }, { "check.mo2", new[] { "MO2 實例", "MO2 instance" } },
            { "check.game", new[] { "遊戲 Data 資料夾", "Game Data folder" } }, { "check.profiles", new[] { "測試與正式設定檔", "QA and main profiles" } },
            { "check.system_one", new[] { "System One 視覺模型 xor 1.2（實機測試用，可選）", "System One vision model xor 1.2 (runtime QA, optional)" } },
            { "check.baseline", new[] { "正式存檔基準（實機測試用）", "Formal-save baseline (runtime QA)" } },
            { "check.nexus", new[] { "Nexus API 金鑰（檢查更新用）", "Nexus API key (update checks)" } },
            { "nexus.mo2", new[] { "使用 MO2 登入的 Nexus 帳號", "from the Nexus account MO2 is logged into" } },
            { "ok", new[] { "正常", "OK" } }, { "missing", new[] { "未設定", "not set" } }, { "notfound", new[] { "找不到", "not found" } },
            { "optional", new[] { "未安裝（可選）", "not installed (optional)" } },
            { "python.missing", new[] { "找不到 Python 3.11 以上。要從 python.org 下載官方可攜版（約 11 MB，會核對 SHA256）到本機使用者資料夾嗎？",
                                        "Python 3.11 or newer was not found. Download the official embeddable Python from python.org (about 11 MB, SHA256-verified) into your user folder?" } },
            { "python.get", new[] { "下載 Python", "Download Python" } },
            { "python.bad", new[] { "下載的檔案 SHA256 不符，已刪除：", "The download's SHA256 does not match and was deleted: " } },
            { "settings.mo2", new[] { "MO2 實例資料夾（含 ModOrganizer.exe 的可攜版）", "MO2 instance folder (portable, with ModOrganizer.exe)" } },
            { "settings.game", new[] { "遊戲 Data 資料夾", "Game Data folder" } },
            { "settings.backup", new[] { "備份資料夾（MO2 與本程式以外）", "Backup folder (outside MO2 and this program)" } },
            { "settings.system_one", new[] { "System One 資料夾（xor 1.2，內含 models 資料夾；可選）", "System One folder (xor 1.2, holds the models folder; optional)" } },
            { "settings.system_one_url", new[] { "System One 本機網址（可留空，預設 http://127.0.0.1:30001）", "System One loopback URL (may stay empty; default http://127.0.0.1:30001)" } },
            { "settings.system_one_url.bad", new[] { "System One 網址只接受 http://127.0.0.1:<埠>、http://[::1]:<埠> 或 http://localhost:<埠>（埠 1 到 65535）。未儲存任何設定。",
                                                     "The System One URL must be http://127.0.0.1:<port>, http://[::1]:<port> or http://localhost:<port> (port 1 to 65535). Nothing was saved." } },
            { "settings.qa", new[] { "測試用設定檔（會被修改）", "QA profile (gets changed)" } },
            { "settings.formal", new[] { "正式設定檔（測試通過後才同步）", "Main profile (synced only after QA passes)" } },
            { "settings.nexus", new[] { "Nexus API 金鑰（nexusmods.com → 帳號設定 → API Keys；以 Windows DPAPI 加密保存）", "Nexus API key (nexusmods.com → Settings → API Keys; stored encrypted with Windows DPAPI)" } },
            { "settings.detect", new[] { "自動偵測", "Detect" } }, { "settings.browse", new[] { "瀏覽…", "Browse…" } },
            { "settings.save", new[] { "儲存設定", "Save settings" } }, { "settings.saved", new[] { "已儲存：", "Saved: " } },
            { "settings.baseline", new[] { "建立正式存檔基準", "Create formal-save baseline" } },
            { "settings.devmode", new[] { "開發模式：使用專案資料夾 {0}", "Developer mode: using the project folder {0}" } },
            { "settings.packaged", new[] { "工具程式：{0}", "Toolkit: {0}" } },
            { "settings.mo2bad", new[] { "這個資料夾沒有 ModOrganizer.exe 和 profiles（只支援可攜版實例）。", "That folder has no ModOrganizer.exe and profiles (portable instances only)." } },
            { "settings.needprofiles", new[] { "請先選擇測試與正式設定檔（兩者不可相同）。", "Choose the QA and main profiles first (they must differ)." } },
            { "tools.custom", new[] { "進階：直接輸入指令（給熟悉命令列的人，一般使用不需要）", "Advanced: type a command (for command-line users; not needed normally)" } }, { "tools.run", new[] { "執行", "Run" } },
            { "qa.intro", new[] { "按一下執行自動化的實機檢查。遊戲會在測試用設定檔上啟動兩次：第一次讀取最新存檔、走動並存檔；第二次接續第一次的存檔，檢查讀檔、走動、戰鬥動作與約 10 分鐘的穩定遊玩，最後核對第二次確實接續了第一次的存檔。每一步都由程式依結束代碼和報告一起判定，啟動前後都核對正式存檔沒有被改動；全部通過才算通過，任何一步沒通過就停止並說明原因。這不是完整的實機驗收。",
                                  "One button runs the automated runtime checks. The game starts twice on the QA profile: the first launch loads the newest save, walks and saves; the second continues that save and checks loading, walking, combat moves and about 10 minutes of stable play, then the toolkit confirms the second launch really continued the first launch's save. Code judges every step from its exit code and its report together, and formal saves are checked before and after each launch; the run passes only when every step passes, and it stops at the first step that does not. This is not the full runtime acceptance." } },
            { "qa.mo2running", new[] { "請先關閉 MO2（它結束時會改寫設定檔）。", "Close MO2 first (it rewrites profile files when it exits)." } },
            { "qa.exists", new[] { "設定檔 {0} 已存在，不會覆蓋。", "Profile {0} already exists and is not replaced." } },
            { "qa.created", new[] { "已建立測試用設定檔：{0}（複製自 {1}，不含存檔，使用獨立存檔資料夾）", "Created the QA profile {0} (copied from {1}, without saves, with its own save folder)" } },
            { "qa.create", new[] { "從正式設定檔建立測試用設定檔", "Create a QA profile from the main profile" } },
            { "first.detected", new[] { "第一次使用：已自動偵測 {0} = {1}", "First run: detected {0} = {1}" } },
            { "first.nomo2", new[] { "第一次使用：找不到可攜版 MO2，請到「設定」選擇 MO2 資料夾。", "First run: no portable MO2 found; choose the MO2 folder under Settings." } },
            { "first.pickprofile", new[] { "第一次使用：MO2 有多個設定檔，請到「設定」選擇正式設定檔，再按「從正式設定檔建立測試用設定檔」。", "First run: MO2 has several profiles; choose the main one under Settings, then press \"Create a QA profile from the main profile\"." } },
            { "state.parked", new[] { "測試用設定檔已更新；實機測試未啟用，所以沒有同步到正式設定檔（安裝視覺模型並建立正式存檔基準後再按開始）", "The QA profile is updated; runtime QA is off, so nothing was synced to the main profile (install the vision model and create the formal-save baseline, then press Start)" } },
            { "check.isolated", new[] { "測試用設定檔使用獨立存檔（LocalSaves）", "QA profile keeps its own saves (LocalSaves)" } },
            { "qa.notisolated", new[] { "測試用設定檔沒有使用獨立存檔，實機測試可能寫入正式存檔的位置，已拒絕。請用「從正式設定檔建立測試用設定檔」。", "The QA profile does not keep its own saves, so runtime QA could write where formal saves live; refused. Use \"Create a QA profile from the main profile\"." } },
            { "settings.invalid", new[] { "設定檔格式錯誤（必須是 UTF-8 的 JSON 物件，值都是文字）：", "The settings file is not valid (a UTF-8 JSON object of strings is required): " } },
            { "stop.left", new[] { "仍有 {0} 個程序未結束，請用工作管理員確認。", "{0} processes are still running; check Task Manager." } },
            { "qa.sync.title", new[] { "同步到正式設定檔", "Sync to the main profile" } }, { "qa.sync.intro", new[] { "把測試用設定檔的模組與外掛清單複製到正式設定檔；只用最近一次通過的實機測試，且測試後清單有變就會拒絕。正式存檔不受影響。", "Copies the QA profile's mod and plugin lists to the main profile, bound to the newest runtime QA that passed; it refuses when the lists changed after that test. Formal saves are not touched." } }, { "qa.sync", new[] { "同步到正式設定檔（依最近一次實機測試）", "Sync to the main profile (newest runtime QA)" } }, { "qa.nopass", new[] { "最近一次實機測試沒有通過、沒有結果，或不是這個 MO2 與這組設定檔的測試，不會同步。", "The newest runtime QA did not pass, has no result, or was not run for this MO2 instance and these profiles; nothing is synced." } },
            { "qa.run", new[] { "開始一鍵自動檢查", "Start the automated checks" } },
            { "qa.idle", new[] { "按下後請離開電腦：兩次啟動都要看到電腦 10 分鐘沒人操作才會開始（每 5 分鐘再確認一次，每次啟動最多等 3 小時，每次嘗試都寫入新的紀錄資料夾）；測試中你動了滑鼠或切走視窗，測試會延後而不是誤判。",
                                 "After pressing it, step away: each of the two launches starts only after 10 minutes without input (checked again every 5 minutes, for at most 3 hours per launch, each attempt in a new evidence folder); if you take the mouse or switch windows during the test, it defers instead of misjudging." } },
            { "qa.notcovered", new[] { "不包含：介面／MCM／繁體中文畫面的檢查、幀數效能量測（沒有擷取幀數）、戰鬥畫面的人工逐格確認（手上的劍、翻滾、鎖定）。所以這不是完整的實機驗收，通過也不能單獨用來同步到正式設定檔；這些項目仍需另外進行。",
                                       "Not covered: UI / MCM / Traditional Chinese screens, frame-time measurement (no frames are captured) and a person's frame-by-frame look at combat (sword in hand, dodge, lock-on). So this is not the full runtime acceptance, and passing it does not by itself allow a sync to the main profile; those checks still need to be done separately." } },
            { "qa.suitenosync", new[] { "最近一次是一鍵自動檢查：它不是完整的實機驗收，不能單獨用來同步到正式設定檔，不會同步。",
                                        "The newest run is the one-click automated checks: they are not the full runtime acceptance and do not by themselves allow a sync to the main profile; nothing is synced." } },
            { "qa.attempt", new[] { "（第 {0} 次嘗試）", " (attempt {0})" } },
            { "qa.folderexists", new[] { "紀錄已存在，不會覆蓋：{0}", "Evidence already exists and is not replaced: {0}" } },
            { "qa.step.1", new[] { "第 1 次啟動：讀檔、走動、存檔", "Launch 1: load, walk, save" } },
            { "qa.step.2", new[] { "第 2 次啟動：接續存檔、戰鬥動作、穩定遊玩", "Launch 2: continue the save, combat moves, stable play" } },
            { "qa.step.3", new[] { "核對第 2 次確實接續第 1 次的存檔", "Check that launch 2 continued launch 1's save" } },
            { "qa.waitidle", new[] { "等你離開電腦（需要 10 分鐘沒有操作），5 分鐘後再試", "Waiting for you to step away (10 minutes without input); trying again in 5 minutes" } },
            { "qa.result", new[] { "一鍵自動檢查：{0}（紀錄：{1}）", "Automated checks: {0} (evidence: {1})" } },
            { "qa.status.PASS", new[] { "通過", "passed" } }, { "qa.status.FAIL", new[] { "未通過", "failed" } },
            { "qa.status.NOT_STARTED", new[] { "沒有開始（你正在使用電腦）", "not started (you were using the PC)" } },
            { "qa.status.DEFER", new[] { "延後（你正在使用電腦或遊戲視窗被切走）", "deferred (you were using the PC or the game lost focus)" } },
            { "qa.status.NEEDS_HUMAN", new[] { "需要你處理", "needs you" } }, { "qa.status.STOPPED", new[] { "已停止", "stopped" } },
            { "qa.status.NOT_RUN", new[] { "未執行", "not run" } },
            { "qa.needs", new[] { "實機測試需要：System One 資料夾（xor 1.2 的模型檔與視覺投影檔）、正式存檔基準、測試用設定檔。", "Runtime QA needs the System One folder (the xor 1.2 model and its vision projector), a formal-save baseline and the QA profile." } },
            { "qa.legacy.title", new[] { "進階：舊版單次觀察啟動", "Advanced: legacy single observed launch" } },
            { "qa.legacy.show", new[] { "▸ 顯示進階選項", "▸ Show advanced options" } }, { "qa.legacy.hide", new[] { "▾ 隱藏進階選項", "▾ Hide advanced options" } },
            { "qa.legacy.intro", new[] { "舊版的單次觀察啟動：在測試用設定檔上啟動遊戲一次，不執行任何情境腳本（不走動、不存檔、不戰鬥），只觀察啟動、對話框、SKSE 與當機紀錄和正常關閉，再由程式判定；啟動前後一樣核對正式存檔沒有被改動。按下後遊戲會立刻啟動並佔用畫面，不會等你離開電腦。這只是觀察，不是完整的實機驗收，也不取代上面的一鍵自動檢查。它的紀錄是單次啟動，所以同步按鈕仍依原本的規則判斷它（這個 MO2 與這組設定檔、判定為通過、之後清單沒有變）；規則沒有放寬，同步前請自行完成其餘的檢查。",
                                         "The legacy single observed launch: starts the game once on the QA profile without any scenario (no walking, saving or combat), observes only the start, dialogs, SKSE and crash logs and a clean close, then code judges it; formal saves are still checked before and after. The game starts at once and takes the screen; it does not wait for you to step away. This is an observation only, not the full runtime acceptance, and it does not replace the automated checks above. Its folder is a single launch, so the sync button judges it by the same rules as before (this MO2 instance and these profiles, a PASS verdict, lists unchanged since); those rules are not widened, so finish the remaining checks yourself before you sync." } },
            { "qa.legacy.run", new[] { "只啟動一次遊戲並觀察（舊版）", "Start one observed launch (legacy)" } },
            { "exit.0", new[] { "完成", "done" } }, { "exit.1", new[] { "失敗", "failed" } }, { "exit.2", new[] { "參數錯誤", "usage error" } },
            { "exit.3", new[] { "需要你處理", "needs you" } }, { "exit.4", new[] { "延後", "deferred" } }, { "exit.5", new[] { "還原失敗", "rollback failed" } },
            { "exit.code", new[] { "（結束代碼 {0}：{1}）", "(exit code {0}: {1})" } },
            { "busy", new[] { "已有工作在執行中。", "Something is already running." } },
            { "stopped", new[] { "已停止。", "Stopped." } },
            { "extracting", new[] { "解開內建工具程式到 {0}", "Unpacking the built-in toolkit to {0}" } },
            { "model.local", new[] { "本機模型（自動偵測）", "Local models (detected)" } },
            { "model.cloud", new[] { "雲端模型（使用你自己的 API 金鑰，可能產生費用）", "Cloud models (your own API key; may cost money)" } },
            { "model.redetect", new[] { "重新偵測", "Detect again" } },
            { "model.key", new[] { "API 金鑰", "API key" } },
            { "model.list", new[] { "載入模型清單", "Load models" } },
            { "model.usecloud", new[] { "選用此雲端模型", "Use this cloud model" } }, { "model.test", new[] { "測試連線", "Test" } },
            { "model.save", new[] { "儲存為目前模型", "Save as current model" } },
            { "model.col.source", new[] { "來源", "Source" } }, { "model.col.endpoint", new[] { "端點", "Endpoint" } }, { "model.col.model", new[] { "模型", "Model" } },
            { "model.current", new[] { "目前選擇：", "Current: " } }, { "model.none", new[] { "（無）", "(none)" } },
            { "model.cloudtag", new[] { "（雲端）", "(cloud)" } }, { "model.localtag", new[] { "（本機）", "(local)" } },
            { "model.found", new[] { "偵測到 {0} 個本機模型。", "Found {0} local models." } },
            { "model.pick", new[] { "請先選擇模型。", "Choose a model first." } }, { "model.fill", new[] { "請先填寫端點並選擇模型。", "Fill in the endpoint and choose a model first." } },
            { "model.ok", new[] { "連線成功（{0} ms）：", "Connected ({0} ms): " } }, { "model.fail", new[] { "連線失敗：", "Connection failed: " } },
            { "model.saved", new[] { "已儲存：", "Saved: " } }, { "model.custom", new[] { "自訂（OpenAI 相容）", "Custom (OpenAI-compatible)" } },
            { "model.prompt", new[] { "把 Iron Sword 翻成繁體中文，只回答譯名。", "Translate Iron Sword into Traditional Chinese; answer with the name only." } },
            { "model.claude", new[] { "Claude 訂閱（官方 Claude Code，雲端）", "Claude subscription (official Claude Code, cloud)" } },
            { "model.claude.intro", new[] { "用你已登入的 Claude Pro 或 Max 訂閱翻譯，不需要 API 金鑰，也不會儲存任何金鑰。會用掉訂閱的 5 小時與每週用量（和你自己使用 Claude 共用），用量到上限時翻譯會延後，不會改用 API。只提供 Haiku（預設，最省用量）與 Sonnet；Fable、Opus、快速模式與 1M 內容可能動用額外付費的用量點數，一律不提供。每批約 30 句，譯文仍要通過固定規則檢查才會匯入。登入請自己在終端機執行 claude 並用 /login 登入，本程式不會替你登入。",
                                            "Translates with the Claude Pro or Max subscription you are signed in to; no API key is used or stored. It draws on the subscription's 5-hour and weekly limits (shared with your own Claude use); at a limit translation is deferred and never switches to the API. Only Haiku (default, lightest on limits) and Sonnet are offered; Fable, Opus, fast mode and 1M context can bill paid usage credits and are never offered. About 30 strings per request, and every translation still has to pass the fixed checks before it is imported. Sign in yourself: run claude in a terminal and use /login; this program never signs in for you." } },
            { "model.claude.attest", new[] { "我已在 claude.ai 的 Settings > Usage 關閉用量點數（usage credits），並了解本程式無法在每次請求前確認這一點；若仍被計費由我承擔。每次請求後若回報動用了用量點數，翻譯會立即停止。",
                                             "I have turned usage credits off at claude.ai Settings > Usage, and I accept that this program cannot check that before each request and that any charge is mine. If a request reports that it used usage credits, translation stops at once." } },
            { "model.claude.check", new[] { "檢查登入狀態", "Check sign-in" } }, { "model.claude.use", new[] { "選用 Claude 訂閱", "Use the Claude subscription" } },
            { "model.claude.attestbox", new[] { "確認上述聲明", "Confirm the statement above" } },
            { "model.claude.needattest", new[] { "請先勾選關於用量點數的聲明。", "Tick the usage-credit statement first." } },
            { "model.claude.ok", new[] { "Claude Code 已用 claude.ai 訂閱登入（方案：{0}）。這只讀取登入狀態，沒有送出任何模型請求。", "Claude Code is signed in with a claude.ai subscription (plan: {0}). Only the sign-in state was read; no model request was sent." } },
            { "claude.missing", new[] { "找不到官方 Claude Code（npm 套件 @anthropic-ai/claude-code 或原生安裝程式）。", "The official Claude Code CLI is not installed (npm package @anthropic-ai/claude-code or the native installer)." } },
            { "claude.signin", new[] { "Claude Code 尚未登入。請自己在終端機執行 claude，用 /login 以你的 Claude Pro 或 Max 帳號登入。", "Claude Code is not signed in. Run claude in a terminal and sign in yourself with /login using your Claude Pro or Max account." } },
            { "claude.notsub", new[] { "Claude Code 不是用 claude.ai 的 Pro 或 Max 訂閱登入（可能是 API 金鑰、其他雲端服務或其他方案），不能用來翻譯。", "Claude Code is not signed in with a claude.ai Pro or Max subscription (an API key, another cloud provider or another plan); it cannot translate." } },
            { "claude.env", new[] { "環境變數中有 ANTHROPIC_*、CLAUDE_CODE_USE_*、CLAUDE_CODE_OAUTH_TOKEN 或 MODOPS_LLM_API_KEY，可能改用 API 金鑰或其他服務計費；請先移除。", "An ANTHROPIC_*, CLAUDE_CODE_USE_*, CLAUDE_CODE_OAUTH_TOKEN or MODOPS_LLM_API_KEY variable is set and could bill an API key or another provider; remove it first." } },
            { "claude.unreadable", new[] { "讀不懂 claude auth status 的輸出。", "The output of claude auth status could not be read." } },
            { "claude.policy", new[] { "這台電腦有 Claude Code 的受管理原則（登錄檔 SOFTWARE\\Policies\\ClaudeCode 或 %ProgramFiles%\\ClaudeCode），或無法確認沒有；它可能執行 hook、輔助程式或 API 金鑰，因此不使用 Claude 訂閱。", "Claude Code has a managed policy on this computer (registry SOFTWARE\\Policies\\ClaudeCode or %ProgramFiles%\\ClaudeCode), or its absence cannot be checked; it can run hooks, helpers or an API key, so the Claude subscription is not used." } },
            { "claude.timeout", new[] { "claude auth status 沒有在 30 秒內結束。", "claude auth status did not finish within 30 seconds." } },
            { "model.gemini", new[] { "Gemini（Google 帳號，官方 Gemini CLI，雲端）", "Gemini (Google account, official Gemini CLI, cloud)" } },
            { "model.gemini.intro", new[] { "用你連接到官方 Gemini CLI 0.61.0 的 Google 帳號翻譯（Google AI Pro／Ultra 或免費額度），不使用也不儲存 API 金鑰。本程式使用自己的 Gemini 資料夾 %APPDATA%\\SkyrimModOps\\providers\\gemini，與你平常的 Gemini 設定分開，因此需要你自己在官方 CLI 裡連接帳號一次（按「準備並檢查」後會列出步驟）；本程式不會替你登入，也無法事先確認登入是否仍有效，要等第一次實際翻譯才知道。付費 AI 點數一律關閉（billing.overageStrategy never），API 金鑰、Vertex AI 與 Cloud 專案一律拒絕；額度用完時翻譯會延後。CLI 執行時沒有任何工具、MCP 伺服器、擴充、hook 或技能。只提供 Flash（預設）與 Pro。每批約 30 句，未翻譯的原文會送到 Google，譯文仍要通過固定規則檢查才會匯入。",
                                            "Translates with the Google account you connect to the official Gemini CLI 0.61.0 (Google AI Pro/Ultra or the free quota); no API key is used or stored. This program keeps its own Gemini folder, %APPDATA%\\SkyrimModOps\\providers\\gemini, apart from your usual Gemini setup, so you connect your account there once yourself in the official CLI (Prepare and check lists the steps). This program never signs in for you and cannot confirm beforehand that the sign-in is still valid; only the first real translation shows that. Paid AI credits are always off (billing.overageStrategy never), and API keys, Vertex AI and Cloud projects are refused; at the quota limit translation is deferred. The CLI runs with no tools, MCP servers, extensions, hooks or skills. Only Flash (default) and Pro. About 30 strings per request; the untranslated text goes to Google, and every translation still has to pass the fixed checks before it is imported." } },
            { "model.gemini.check", new[] { "準備並檢查", "Prepare and check" } }, { "model.gemini.use", new[] { "選用 Gemini", "Use Gemini" } },
            { "model.codex.none", new[] { "Codex（ChatGPT 訂閱）：安全的訂閱轉接尚未完成，目前不能選。官方 Codex CLI 0.158.0 還沒有經過驗證，能在送出前確定不執行任何工具、不帶入你個人的技能（%USERPROFILE%\\.agents\\skills）或商務方案的雲端管理設定；驗證通過前不會提供。",
                                          "Codex (ChatGPT subscription): a safe subscription adapter is pending and cannot be chosen yet. It has not yet been verified that the official Codex CLI 0.158.0 can be run so that, before a request, no tool runs and neither your own skills (%USERPROFILE%\\.agents\\skills) nor workspace-managed cloud settings of business plans are added; it is not offered until that is verified." } },
        };

        public static string T(string key)
        {
            string[] pair;
            return Text.TryGetValue(key, out pair) ? pair[English ? 1 : 0] : key;
        }

        // The English text whatever language is on (an exact comparison with a fixed English line the toolkit prints).
        public static string En(string key)
        {
            string[] pair;
            return Text.TryGetValue(key, out pair) ? pair[1] : key;
        }

        // The zh-TW text whatever language is on (the other half of En: a stored result text of either language can be recognised).
        public static string Zh(string key)
        {
            string[] pair;
            return Text.TryGetValue(key, out pair) ? pair[0] : key;
        }

        public static string Both(string key)
        {
            string[] pair;
            return Text.TryGetValue(key, out pair) ? pair[0] + "\n" + pair[1] : key;
        }

        public static string F(string key, params object[] args) { return string.Format(T(key), args); }
    }

    // Pixel sizes in the UI code are for 96 DPI; the process is DPI-aware and every size goes through these, so the window
    // is sharp and correctly sized on any screen (Control.Scale lost undocked controls inside table layouts).
    public static class Ui
    {
        public static float K = 1f;
        public static int S(int v) { return (int)Math.Round(v * K); }
        public static System.Drawing.Size Sz(int w, int h) { return new System.Drawing.Size(S(w), S(h)); }
        public static System.Drawing.Point Pt(int x, int y) { return new System.Drawing.Point(S(x), S(y)); }
        public static System.Windows.Forms.Padding Pd(int all) { return new System.Windows.Forms.Padding(S(all)); }
        public static System.Windows.Forms.Padding Pd(int l, int t, int r, int b) { return new System.Windows.Forms.Padding(S(l), S(t), S(r), S(b)); }
    }

    // Where everything lives. Developer mode (the EXE inside a project checkout) uses the checkout and its own settings;
    // the packaged EXE unpacks its toolkit per user and keeps settings in %APPDATA%\SkyrimModOps.
    public static class Places
    {
        public static readonly string Config = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "SkyrimModOps");
        public static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SkyrimModOps");
        public static readonly string LauncherJson = Path.Combine(Config, "launcher.json");
        public static string Root;       // the toolkit folder (tools\modops.py lives under it)
        public static bool DevMode;

        public static string SettingsFile { get { return DevMode ? Path.Combine(Root, "config", "local-settings.json") : Path.Combine(Config, "local-settings.json"); } }
        public static string RulesFile { get { return DevMode ? Path.Combine(Root, "config", "modops-rules.json") : Path.Combine(Config, "modops-rules.json"); } }
        public static string Baseline
        {
            get
            {
                if (DevMode)
                {
                    string env = Environment.GetEnvironmentVariable("MODOPS_FORMAL_SAVES_BASELINE");
                    return !string.IsNullOrEmpty(env) ? env : Path.Combine(Root, "private-evidence", "project-final", "runtime-preflight", "FORMAL-SAVES.json");
                }
                return Path.Combine(Config, "FORMAL-SAVES.json");
            }
        }
        public static string Evidence { get { return DevMode ? Path.Combine(Root, "private-evidence") : Path.Combine(Data, "evidence"); } }
        // Where a launch-recovery record goes. The CLI refuses any folder inside %LOCALAPPDATA%\SkyrimModOps or %APPDATA%\SkyrimModOps, so the installed
        // folder is a sibling of Data, not inside it; a checkout keeps it beside its other evidence (only private-evidence\project-final is protected there).
        public static string RecoveryRoot { get { return RecoveryRootFor(DevMode, Evidence, Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)); } }

        public static string RecoveryRootFor(bool devMode, string evidence, string localAppData)
        {
            return devMode ? Path.Combine(evidence, "launch-recovery") : Path.Combine(localAppData, "SkyrimModOps-LaunchRecovery");
        }

        public static string FindCheckout()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory;
            for (int i = 0; i < 6 && dir != null; i++)
            {
                // .git is a folder in a clone and a file in a linked worktree
                string git = Path.Combine(dir, ".git");
                if (File.Exists(Path.Combine(dir, "tools", "modops.py")) && (Directory.Exists(git) || File.Exists(git))) { return dir; }
                DirectoryInfo parent = Directory.GetParent(dir.TrimEnd('\\'));
                dir = parent == null ? null : parent.FullName;
            }
            return null;
        }
    }

    // Procedural user decisions only. No load/build path writes consent; the UI's two explicit clicks call Save.
    public static class AutonomyConsent
    {
        public static readonly string[] Names = { "autopilot", "network_capture", "observed_launch", "localization_admission" };
        public static string Path { get { return System.IO.Path.Combine(Places.Config, "autonomy-consent.json"); } }
        const string Schema = "modops.autonomy-consent.v1";
        static readonly Dictionary<string, string> Translations = new Dictionary<string, string>(StringComparer.Ordinal) {
            { "1f0dae46af7c922c8eaa1b32335ab5e2b0b3f525b5b67b81e85a5cc22ada9c63", "我允許 Skyrim-ModOps 不逐步詢問，僅在新建的可拋棄試用設定檔中執行自動流程（自動政策候選審查、規劃、取得、安裝與稽核）。取得來源僅限位元組符合已公布 SHA256 的 GitHub 檔案、已下載或可由我的 Premium 帳號透過其 API 金鑰下載的 Nexus 檔案，或我自己放進其下載資料夾、來自任何模組網站的壓縮檔；Nexus 檔案使用前會隔離、透過 Nexus 核對規劃的模組與檔案身分（這是身分檢查，不是密碼學完整性證明），並計算雜湊；我自己提供的壓縮檔會被隔離，且僅以其 SHA256 識別（若有 MO2 .meta 檔，則附上其中所記的來源），這既不能證明發布者是誰，也不能證明它是真品，並視為我自己下載、僅供個人使用。它也可在後續全新試用中安裝在本機依我已安裝模組自行產生的修補檔或產生器套件；該套件僅以 SHA256 與產生執行的收據辨識，不宣稱發布者身分，且絕不離開本機。自動審查不宣稱人工審查或實測品質。絕不更動正式設定檔或存檔、不升格、不合併、不發行，也不輸入憑證。" },
            { "c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e", "我允許 Skyrim-ModOps 在設定的請求次數與位元組上限內，為尋找候選及確認權利而擷取公開作者頁面與 API 事實（GitHub、Nexus），不逐次詢問。絕不登入、解決驗證挑戰或購買任何項目。" },
            { "9741e5f725f29fd05014c07c4bbdd3addc4d33459674041ff9432f9782d8bd48", "我允許 Skyrim-ModOps 不逐次詢問，透過 Mod Organizer 2 啟動 Skyrim 進行自動程式訊號檢查；僅限其自動流程建立的可拋棄試用設定檔，且僅限我為此標記的獨立 MO2 實例，絕不在我自己的 MO2 實例或正式設定檔上啟動。每次啟動前後都會重新計算正式存檔雜湊，絕不更動正式存檔。它會在安裝與稽核完成後立即啟動；若使用字型庫檔案，會先執行一個短暫的本機步驟，將先前依我的在地化同意所建立的機器翻譯納入試用設定檔；不會等我停止使用鍵盤或滑鼠。我正在使用 Skyrim 或 MO2、工作階段已鎖定，或 Steam 未執行時，不會開始啟動；在這些情況下，該次執行改為延後結束、不重用已安裝內容，也絕不啟動 Steam。遊戲啟動後會在桌面前景執行約兩分鐘，不擷取畫面；這段期間若使用鍵盤或滑鼠，原本正常的執行會改為延後結束；啟動期間開啟的 Steam 程序會隨遊戲一併關閉。每次啟動前會複製標記實例中 MO2 或遊戲可能變更的 MO2 自身檔案（例如 ModOrganizer.ini 與記錄檔）；僅在啟動正常結束時，才會在結束後還原這些檔案，並刪除 overwrite、logs、webcache 與 crash dumps 中新增的檔案，新的記錄檔與當機傾印會保留有上限的副本作為證據。若發生當機、回歸、保護失敗、證據格式錯誤或未知結果，則不還原也不刪除任何檔案、保留證據，標記實例會保持封鎖，直到我執行還原。不會還原被啟動的試用設定檔，它會保留新的存檔與設定；每次啟動時 MO2 與遊戲都會改寫其清單與 INI 檔。標記實例中可拋棄試用設定檔的存檔不受我的正式存檔基準保護（豁免規則 v1，SHA256 230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6）。每次啟動時，SKSE 及其外掛也會在我的 My Games SKSE 資料夾中寫入檔案（例如記錄檔與資料），其變更不受檢查也不會被還原；每次嘗試啟動後，自該次嘗試開始以來寫入該資料夾最上層的檔案（即使是我自己啟動的遊戲所寫入）會保留有上限的副本作為證據。除了下述 SKSE 暫存之外，不會還原標記實例以外的檔案：若啟動變更了 My Games 中的 Skyrim INI、Mod Organizer 登錄設定或 MO2 應用程式資料，會停止並交由我處理。若還原失敗或中斷（包括啟動器擁有該次啟動時我確認關閉啟動器（這會強制結束 MO2 與 Skyrim；關閉還原的或擁有者不明的工作階段既不會強制結束也不會接管它），或電腦關機或當機），標記實例會保持封鎖，直到我執行還原。若只有啟動器被強制終止，啟動可能在背景繼續，在它結束之前還原會拒絕執行。MO2、Steam 與遊戲可能在工具的網路預算之外使用網路。需要 Skyrim Script Extender 的情境執行時，可在啟動前立即將收據所屬的 SKSE 檔案寫入 Skyrim 遊戲資料夾原本不存在的位置，並在遊戲結束後立即移除；移除後核對遊戲資料夾全域清單與首次寫入前完全一致。若因我正在使用電腦而延後移除，或移除失敗，檔案將留在遊戲資料夾，啟動器會持續警告，直到完成按收據約束的保護性回復。只回報程式訊號，絕不回報 PASS。" },
            { "0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e", "我允許 Skyrim-ModOps 僅將由本機回送（loopback）模型產生的機器翻譯加入可拋棄試用設定檔，供我個人非商業使用，不需取得模組作者的許可。這些翻譯絕不分享、提交或匯出，標示為 QUALITY_UNVERIFIED，且未經語言審校。此外，它也可能僅在該設定檔中安裝我的政策依確切 SHA256 列出的字型庫 SWF 檔案，其中包含一個其固定的 ActionScript 字型存根不被分析的檔案。我也同意在之後由它於我標記的獨立 MO2 實例中進行的一次啟動中，透過啟動前一個短暫的本機步驟，將同一安裝先前非啟動執行所建立的機器翻譯介面表納入新的可拋棄試用設定檔；不轉移其他內容。" }
        };

        // Review S0-1 D4: a grant is bound to the amendment section it was given under and to the consent revision, both taken from the status document whose statements the user
        // saw (Statements records them) and written into every row. A status without a bound amendment or a revision leaves the binding null, which Python reads as not granted.
        static string boundAmendment;
        static long boundRevision;
        public static string BoundAmendment { get { return boundAmendment; } }
        public static long BoundRevision { get { return boundRevision; } }

        public static string Translation(string sha256)
        {
            string text;
            return sha256 != null && Translations.TryGetValue(sha256, out text) ? text : Lang.T("autonomy.translation.missing");
        }

        public static string StatementHash(string text)
        {
            using (SHA256 hash = SHA256.Create()) { return Payload.Hex(hash.ComputeHash(new UTF8Encoding(false, true).GetBytes(text))); }
        }

        public static Dictionary<string, object> Build(Dictionary<string, string> statements, ISet<string> granted, DateTime utcNow)
        {
            if (statements == null || statements.Count == 0 || granted == null) { throw new ArgumentException("Statements and choices are required."); }
            HashSet<string> keys = new HashSet<string>(statements.Keys, StringComparer.Ordinal);
            foreach (string name in granted) { if (!keys.Contains(name)) { throw new ArgumentException("Grant has no statement."); } }
            if (utcNow.Kind != DateTimeKind.Utc) { throw new ArgumentException("UTC timestamp required."); }
            Dictionary<string, object> consents = new Dictionary<string, object>();
            foreach (KeyValuePair<string, string> entry in statements)
            {
                if (Array.IndexOf(Names, entry.Key) < 0 || string.IsNullOrEmpty(entry.Value)) { throw new ArgumentException("Invalid consent statement."); }
                consents[entry.Key] = new Dictionary<string, object> {
                    { "granted", granted.Contains(entry.Key) }, { "statement_sha256", StatementHash(entry.Value) },
                    { "at", utcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture) },
                    { "amendment_sha256", boundAmendment }, { "revision", boundRevision > 0 ? (object)boundRevision : null }
                };
            }
            return new Dictionary<string, object> { { "schema", Schema }, { "consents", consents } };
        }

        public static Dictionary<string, object> Withdraw()
        {
            return new Dictionary<string, object> { { "schema", Schema }, { "consents", new Dictionary<string, object>() } };
        }

        public static void Save(string path, Dictionary<string, object> doc)
        {
            if (string.IsNullOrEmpty(path) || !System.IO.Path.IsPathRooted(path)) { throw new ArgumentException("Consent path must be rooted."); }
            Json.WriteObject(path, doc);
        }

        public sealed class State
        {
            public bool Checked;
            public string Reason;
        }

        public static Dictionary<string, object> Object(Dictionary<string, object> parent, string key)
        {
            object value;
            return parent != null && parent.TryGetValue(key, out value) ? value as Dictionary<string, object> : null;
        }

        public static Dictionary<string, State> InitialState(Dictionary<string, object> statusDoc)
        {
            Dictionary<string, object> consents = Object(statusDoc, "consents");
            Dictionary<string, State> result = new Dictionary<string, State>();
            foreach (string name in Names)
            {
                Dictionary<string, object> row = Object(consents, name);
                object granted;
                string reason = row == null ? "" : Json.Str(row, "reason");
                bool valid = row != null && row.TryGetValue("granted", out granted) && granted is bool && reason.Length > 0;
                result[name] = new State { Checked = valid && (bool)row["granted"] && reason == "CONSENT_GRANTED",
                    Reason = valid ? reason : "STATUS_UNREADABLE" };
            }
            return result;
        }

        // Only Python's complete, current text/hash set is displayable. No local English statement copies.
        public static Dictionary<string, string> Statements(Dictionary<string, object> statusDoc)
        {
            Dictionary<string, object> rows = Object(statusDoc, "consent_statements");
            if (rows == null || rows.Count != Names.Length) { throw new FormatException("Missing or extra consent statements."); }
            object bound, revision;
            string section = statusDoc.TryGetValue("amendment_bound", out bound) && bound is bool && (bool)bound ? Json.Str(statusDoc, "amendment_section_sha256") : "";
            long number;
            Json.StrictNumber rev = statusDoc.TryGetValue("consent_revision", out revision) ? revision as Json.StrictNumber : null;
            boundAmendment = section.Length == 64 ? section : null;
            boundRevision = rev != null && rev.TryGetInt64(out number) && number > 0 ? number : 0;
            Dictionary<string, string> result = new Dictionary<string, string>();
            foreach (string name in Names)
            {
                Dictionary<string, object> row = Object(rows, name);
                object text, hash;
                if (row == null || row.Count != 2 || !row.TryGetValue("text", out text) || !(text is string) || ((string)text).Length == 0 ||
                    !row.TryGetValue("sha256", out hash) || !(hash is string) || StatementHash((string)text) != (string)hash)
                { throw new FormatException("Invalid consent statement hash."); }
                result[name] = (string)text;
            }
            return result;
        }
    }

    // The toolkit files are embedded as resources named "payload/<relative path>" plus "payload.manifest" (path TAB sha256
    // per line), written by Build-Launcher.ps1. They unpack once per payload version and are re-verified on every start.
    public static class Payload
    {
        public static string Unpack(Action<string> log)
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            string manifest;
            using (Stream s = asm.GetManifestResourceStream("payload.manifest"))
            {
                if (s == null) { throw new InvalidOperationException("this EXE carries no toolkit (payload.manifest missing)"); }
                using (StreamReader r = new StreamReader(s, Encoding.UTF8)) { manifest = r.ReadToEnd(); }
            }
            string version = Hex(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(manifest))).Substring(0, 16);
            string root = Path.Combine(Places.Data, "app", version);
            List<string[]> entries = new List<string[]>();
            foreach (string line in manifest.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string[] parts = line.TrimEnd('\r').Split('\t');
                if (parts.Length != 2 || parts[0].Contains("..") || parts[0].Contains(":") || parts[0].StartsWith("/")) { throw new InvalidDataException("bad manifest line: " + line); }
                entries.Add(parts);
            }
            if (Verified(root, entries)) { return root; }
            log(Lang.F("extracting", root));
            string temp = root + ".tmp-" + Process.GetCurrentProcess().Id;
            if (Directory.Exists(temp)) { Directory.Delete(temp, true); }
            foreach (string[] e in entries)
            {
                string target = Path.Combine(temp, e[0].Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                using (Stream s = asm.GetManifestResourceStream("payload/" + e[0]))
                using (FileStream f = File.Create(target)) { s.CopyTo(f); }
            }
            if (!Verified(temp, entries)) { throw new InvalidDataException("the unpacked toolkit does not match its manifest"); }
            if (Directory.Exists(root)) { Directory.Delete(root, true); }
            Directory.Move(temp, root);
            return root;
        }

        static bool Verified(string root, List<string[]> entries)
        {
            if (!Directory.Exists(root)) { return false; }
            foreach (string[] e in entries)
            {
                string path = Path.Combine(root, e[0].Replace('/', '\\'));
                if (!File.Exists(path) || !string.Equals(Sha256(path), e[1], StringComparison.OrdinalIgnoreCase)) { return false; }
            }
            return true;
        }

        public static string Sha256(string path)
        {
            using (FileStream f = File.OpenRead(path)) { return Hex(SHA256.Create().ComputeHash(f)); }
        }

        public static string Hex(byte[] b)
        {
            StringBuilder sb = new StringBuilder();
            foreach (byte x in b) { sb.Append(x.ToString("x2")); }
            return sb.ToString();
        }
    }

    // Python 3.11+ for tools\modops.py: MODOPS_PYTHON, the Python launcher's registry entries, PATH, or the embeddable
    // Python this launcher downloaded into %LOCALAPPDATA%. The download is pinned to one release and its SHA256.
    public static class PythonRuntime
    {
        const string EmbedUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip";
        const string EmbedSha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3";  // python.org MD5 fe8ef205f2e9c3ba44d0cf9954e1abd3 matched
        public static string Embedded { get { return Path.Combine(Places.Data, "python", "python.exe"); } }

        public static string Find()
        {
            List<string> candidates = new List<string>();
            string env = Environment.GetEnvironmentVariable("MODOPS_PYTHON");
            if (!string.IsNullOrEmpty(env)) { candidates.Add(env); }
            foreach (RegistryKey hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                using (RegistryKey core = hive.OpenSubKey(@"SOFTWARE\Python\PythonCore"))
                {
                    if (core == null) { continue; }
                    string[] versions = core.GetSubKeyNames();
                    Array.Sort(versions, (a, b) => VersionOf(b).CompareTo(VersionOf(a)));
                    foreach (string v in versions)
                    {
                        using (RegistryKey install = core.OpenSubKey(v + @"\InstallPath"))
                        {
                            object exe = install == null ? null : install.GetValue("ExecutablePath");
                            object dir = install == null ? null : install.GetValue(null);
                            if (exe != null) { candidates.Add(exe.ToString()); }
                            else if (dir != null) { candidates.Add(Path.Combine(dir.ToString(), "python.exe")); }
                        }
                    }
                }
            }
            foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                if (dir.Length == 0 || dir.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0) { continue; }  // the Store stub opens the Store
                try { candidates.Add(Path.Combine(dir.Trim('"'), "python.exe")); } catch (ArgumentException) { }
            }
            candidates.Add(Embedded);
            foreach (string c in candidates)
            {
                if (File.Exists(c) && IsUsable(c)) { return c; }
            }
            return null;
        }

        static Version VersionOf(string tag)
        {
            string digits = tag.Split('-')[0];
            Version v;
            return Version.TryParse(digits, out v) ? v : new Version(0, 0);
        }

        static bool IsUsable(string exe)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(exe, "-c \"import sys; print(sys.version_info >= (3, 11))\"") {
                    UseShellExecute = false, RedirectStandardOutput = true, CreateNoWindow = true };
                using (Process p = Process.Start(psi))
                {
                    string output = p.StandardOutput.ReadToEnd();
                    p.WaitForExit(10000);
                    return output.Trim() == "True";
                }
            }
            catch (Exception) { return false; }
        }

        public static string Download(Action<string> log)
        {
            string dir = Path.GetDirectoryName(Embedded);
            string zip = Path.Combine(Places.Data, "python-embed.zip");
            Directory.CreateDirectory(Places.Data);
            log("> " + EmbedUrl);
            ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072;  // TLS 1.2 on .NET 4.x
            using (WebClient web = new WebClient()) { web.DownloadFile(EmbedUrl, zip); }
            string sha = Payload.Sha256(zip);
            if (!string.Equals(sha, EmbedSha256, StringComparison.OrdinalIgnoreCase))
            {
                File.Delete(zip);
                throw new InvalidDataException(Lang.T("python.bad") + sha);
            }
            if (Directory.Exists(dir)) { Directory.Delete(dir, true); }
            ZipFile.ExtractToDirectory(zip, dir);
            File.Delete(zip);
            return IsUsable(Embedded) ? Embedded : null;
        }
    }

    // Machine settings: the same keys and file tools/modops.py reads (a JSON object of strings, UTF-8).
    public class Settings
    {
        // SystemOneDir / SystemOneUrl: the xor 1.2 sidecar's folder and loopback URL (keys system_one_dir and system_one_url; empty URL = the client's default).
        // An old decider_dir stays in the file as an unknown string key (see Save): it is never read and never deleted.
        public string Mo2Root = "", GameData = "", BackupDir = "", SystemOneDir = "", SystemOneUrl = "", AutopilotMo2Root = "";
        public bool Invalid;  // the file exists but is not a UTF-8 JSON object of strings; every command would refuse it

        public static Settings Load()
        {
            Settings s = new Settings();
            if (!File.Exists(Places.SettingsFile)) { return s; }
            Dictionary<string, object> d = Json.ReadStringObject(Places.SettingsFile);
            if (d == null) { s.Invalid = true; return s; }
            s.Mo2Root = Json.Str(d, "mo2_root"); s.GameData = Json.Str(d, "game_data");
            s.BackupDir = Json.Str(d, "backup_dir"); s.SystemOneDir = Json.Str(d, "system_one_dir"); s.SystemOneUrl = Json.Str(d, "system_one_url");
            s.AutopilotMo2Root = Json.Str(d, "autopilot_mo2_root");
            return s;
        }

        public void Save() { Save(false); }

        // A save that would leave the dedicated instance equal to, inside or around the real one, or that would orphan a pending launch-restore marker,
        // throws InvalidOperationException whose message is the code (ABSOLUTE, EQUAL, NESTED, CONTAINS, PENDING_MARKER, BUSY) before anything is written.
        // busy: the host is occupied (a command or an autopilot run is active). While it is, the dedicated root can neither change nor be cleared: an observed
        // run may be about to write its pending marker there, and Restore reads the saved root. Any exception of the path code is ABSOLUTE, never another type.
        public void Save(bool busy)
        {
            string dedicated = AutopilotMo2Root ?? "";
            string problem = AutopilotRootProblem(Mo2Root, dedicated);
            if (problem != null) { throw new InvalidOperationException(problem); }
            // other keys survive only when they are strings, so the written file is always one every reader accepts
            Dictionary<string, object> d = new Dictionary<string, object>();
            Dictionary<string, object> old = Json.ReadStringObject(Places.SettingsFile);
            if (old != null) { foreach (KeyValuePair<string, object> kv in old) { if (kv.Value is string) { d[kv.Key] = kv.Value; } } }
            string previous = old == null ? "" : Json.Str(old, "autopilot_mo2_root");
            try
            {
                if (busy && RootMoves(previous, dedicated)) { throw new InvalidOperationException("BUSY"); }
                if (previous.Length > 0 && (dedicated.Length == 0 || Relation(previous, dedicated) != 1) && HoldsPendingMarker(previous)) { throw new InvalidOperationException("PENDING_MARKER"); }
            }
            catch (InvalidOperationException) { throw; }
            catch (Exception) { throw new InvalidOperationException("ABSOLUTE"); }
            d["mo2_root"] = Mo2Root; d["game_data"] = GameData; d["backup_dir"] = BackupDir; d["system_one_dir"] = SystemOneDir; d["system_one_url"] = SystemOneUrl; d["autopilot_mo2_root"] = dedicated;
            List<string> empty = new List<string>();
            foreach (KeyValuePair<string, object> kv in d) { if (kv.Value is string && ((string)kv.Value).Length == 0) { empty.Add(kv.Key); } }
            foreach (string k in empty) { d.Remove(k); }
            Json.WriteObject(Places.SettingsFile, d);
        }

        static string[] Components(string path)
        {
            return Path.GetFullPath(path).Replace('/', '\\').Split(new[] { '\\' }, StringSplitOptions.RemoveEmptyEntries);
        }

        // How two folders relate, component-wise (never a string-prefix test): 0 apart, 1 the same folder, 2 a lies inside b, 3 a contains b.
        // An empty or unusable path is "apart" only for the caller that tests emptiness first; here it throws, so nothing is silently accepted.
        public static int Relation(string a, string b)
        {
            string[] x = Components(a), y = Components(b);
            int common = 0;
            while (common < x.Length && common < y.Length && string.Equals(x[common], y[common], StringComparison.OrdinalIgnoreCase)) { common++; }
            if (common < x.Length && common < y.Length) { return 0; }
            return x.Length == y.Length ? 1 : x.Length > y.Length ? 2 : 3;
        }

        public static bool Overlaps(string a, string b) { return Relation(a, b) != 0; }

        // true when saving `next` over `previous` changes or clears the dedicated root (the same folder in another spelling is no change)
        static bool RootMoves(string previous, string next)
        {
            if (previous.Length == 0 && next.Length == 0) { return false; }
            return previous.Length == 0 || next.Length == 0 || Relation(previous, next) != 1;
        }

        // A full local drive path: a drive letter, ':' and a separator, and nothing the Windows path code refuses (a quote, a second ':', an over-long path).
        // A relative path, a drive-relative D:x, a root-relative \x, a UNC or network share and a quoted path never qualify. Never throws.
        static bool FullLocalPath(string path)
        {
            try
            {
                Path.GetFullPath(path);
                if (path.Length < 3 || path.IndexOf(':', 2) >= 0) { return false; }
                bool letter = (path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z');
                if (!letter || path[1] != ':' || (path[2] != '\\' && path[2] != '/')) { return false; }
                return true;
            }
            catch (Exception) { return false; }
        }

        // null when the dedicated root is acceptable (an empty value means unset), else ABSOLUTE (anything but a full local drive path, or a path the path code
        // refuses), EQUAL, NESTED or CONTAINS. The CLI's file-identity check stays the authority; this is the first line.
        public static string AutopilotRootProblem(string mo2Root, string autopilotRoot)
        {
            if (string.IsNullOrEmpty(autopilotRoot)) { return null; }
            if (!FullLocalPath(autopilotRoot)) { return "ABSOLUTE"; }
            if (string.IsNullOrEmpty(mo2Root)) { return null; }
            int relation;
            try { relation = Relation(autopilotRoot, mo2Root); } catch (Exception) { return "ABSOLUTE"; }
            return relation == 0 ? null : relation == 1 ? "EQUAL" : relation == 2 ? "NESTED" : "CONTAINS";
        }

        // Any entry at the path counts, whatever its kind; an entry that cannot be inspected counts too (like Python's launch_restore_pending).
        static bool EntryPresent(string path)
        {
            try { File.GetAttributes(path); return true; }
            catch (FileNotFoundException) { return false; }
            catch (DirectoryNotFoundException) { return false; }
            catch (Exception) { return true; }
        }

        public static bool HoldsPendingMarker(string dir) { return EntryPresent(Path.Combine(dir, "modops", "launch-restore-pending.json")); }

        public static bool HoldsMarker(string dir)
        {
            return EntryPresent(Path.Combine(dir, "modops", "dedicated-instance.json")) || HoldsPendingMarker(dir);
        }

        // A folder that DetectMo2 and AutoConfigure must never offer as the user's own MO2: the dedicated root itself, or any folder holding a marker.
        public static bool Excluded(string dir, string autopilotRoot)
        {
            if (!string.IsNullOrEmpty(autopilotRoot) && Path.IsPathRooted(autopilotRoot) && Relation(dir, autopilotRoot) == 1) { return true; }
            return HoldsMarker(dir);
        }

        public static bool IsMo2(string dir)
        {
            return !string.IsNullOrEmpty(dir) && File.Exists(Path.Combine(dir, "ModOrganizer.exe")) && Directory.Exists(Path.Combine(dir, "profiles"));
        }

        // Portable MO2 instances this PC knows about: the nxm:// handler MO2 registers, and any running MO2.
        public static List<string> DetectMo2()
        {
            List<string> found = new List<string>();
            string dedicated = Load().AutopilotMo2Root;
            foreach (RegistryKey hive in new[] { Registry.CurrentUser, Registry.ClassesRoot })
            {
                string sub = hive == Registry.CurrentUser ? @"Software\Classes\nxm\shell\open\command" : @"nxm\shell\open\command";
                using (RegistryKey k = hive.OpenSubKey(sub))
                {
                    string cmd = k == null ? null : k.GetValue(null) as string;
                    string exe = FirstQuoted(cmd);
                    if (exe != null) { AddIf(found, Path.GetDirectoryName(exe), dedicated); }
                }
            }
            foreach (Process p in Process.GetProcessesByName("ModOrganizer"))
            {
                try { AddIf(found, Path.GetDirectoryName(p.MainModule.FileName), dedicated); } catch (Exception) { }
            }
            return found;
        }

        static void AddIf(List<string> list, string dir, string dedicated)
        {
            if (IsMo2(dir) && !Excluded(dir, dedicated) && !list.Exists(x => string.Equals(x, dir, StringComparison.OrdinalIgnoreCase))) { list.Add(dir); }
        }

        static string FirstQuoted(string cmd)
        {
            if (string.IsNullOrEmpty(cmd)) { return null; }
            cmd = cmd.Trim();
            if (cmd.StartsWith("\"")) { int end = cmd.IndexOf('"', 1); return end > 1 ? cmd.Substring(1, end - 1) : null; }
            int space = cmd.IndexOf(' ');
            return space > 0 ? cmd.Substring(0, space) : cmd;
        }

        // The game's Data folder: MO2's own record of the game (ModOrganizer.ini gamePath), else Steam's install entry.
        public static string DetectGameData(string mo2)
        {
            string ini = string.IsNullOrEmpty(mo2) ? null : Path.Combine(mo2, "ModOrganizer.ini");
            if (ini != null && File.Exists(ini))
            {
                foreach (string line in File.ReadAllLines(ini))
                {
                    if (!line.StartsWith("gamePath=", StringComparison.OrdinalIgnoreCase)) { continue; }
                    string v = line.Substring(9).Trim();
                    if (v.StartsWith("@ByteArray(") && v.EndsWith(")")) { v = v.Substring(11, v.Length - 12); }
                    v = v.Replace("\\\\", "\\");
                    if (Directory.Exists(Path.Combine(v, "Data"))) { return Path.Combine(v, "Data"); }
                }
            }
            using (RegistryKey k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\WOW6432Node\Bethesda Softworks\Skyrim Special Edition"))
            {
                string path = k == null ? null : k.GetValue("installed path") as string;
                if (path != null && Directory.Exists(Path.Combine(path, "Data"))) { return Path.Combine(path.TrimEnd('\\'), "Data"); }
            }
            return null;
        }

        public static string DefaultBackup()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "SkyrimModOps-Backups");
        }

        // The static precondition of every runtime-QA action and of the observed launch: the System One folder holds a models folder with a model and a vision
        // projector, that is, at least one *.gguf that is not mmproj* and at least one mmproj*.gguf directly in <dir>\models. It says nothing about whether the
        // server is running: that is checked at run time (Invoke-QaLaunch.ps1 runs `system_one_client.py status --require-folder`; without a ready sidecar
        // `vision` stays UNAVAILABLE and the verdict fails closed). The model page's Check sidecar button runs plain `status`, which checks that the server
        // is ready and reads images and, when a folder is configured, that it serves a model from that folder; it needs no folder and never hashes;
        // this precondition is what the folder lines on the same card show. Any path the file system refuses is "not ok".
        public static bool SystemOneOk(string dir)
        {
            bool folder, model, projector;
            SystemOneParts(dir, out folder, out model, out projector);
            return folder && model && projector;
        }

        // The three parts of that precondition, for the model page's lines: <dir>\models is a folder, it holds a model (a *.gguf that is not mmproj*) and it
        // holds a vision projector (mmproj*.gguf). Names are compared case-insensitively, as Windows does; nothing in a sub-folder counts.
        public static void SystemOneParts(string dir, out bool modelsFolder, out bool model, out bool projector)
        {
            modelsFolder = model = projector = false;
            if (string.IsNullOrEmpty(dir)) { return; }
            try
            {
                string models = Path.Combine(dir, "models");
                if (!Directory.Exists(models)) { return; }
                bool anyModel = false, anyProjector = false;
                foreach (string file in Directory.GetFiles(models))
                {
                    string name = Path.GetFileName(file);
                    if (name.Length <= 5 || !name.EndsWith(".gguf", StringComparison.OrdinalIgnoreCase)) { continue; }
                    if (name.StartsWith("mmproj", StringComparison.OrdinalIgnoreCase)) { anyProjector = true; } else { anyModel = true; }
                }
                modelsFolder = true; model = anyModel; projector = anyProjector;
            }
            catch (Exception) { modelsFolder = model = projector = false; }
        }

        // A QA profile next to the main one: its lists and INIs, no saves, and LocalSaves=true so the QA character's saves
        // stay in the QA profile instead of the global Saves folder the formal saves live in. Never overwrites anything and
        // refuses while MO2 runs (MO2 rewrites profile files on exit).
        public static string CreateQaProfile(string mo2, string formal)
        {
            return CreateProfileCopy(mo2, formal, formal + " - ModOps QA");
        }

        // The same copy for trying a mod: the main profile's lists and INIs, no saves, its own save folder.
        public static string CreateProfileCopy(string mo2, string formal, string name)
        {
            if (Process.GetProcessesByName("ModOrganizer").Length > 0) { throw new InvalidOperationException(Lang.T("qa.mo2running")); }
            if (name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || name.Trim().Length == 0) { throw new ArgumentException(name); }
            string source = Path.Combine(mo2, "profiles", formal);
            string target = Path.Combine(mo2, "profiles", name);
            if (!Directory.Exists(source)) { throw new DirectoryNotFoundException(source); }
            if (Directory.Exists(target)) { throw new IOException(Lang.F("qa.exists", name)); }
            string temp = target + ".tmp-" + Process.GetCurrentProcess().Id;
            Directory.CreateDirectory(temp);
            foreach (string file in Directory.GetFiles(source))
            {
                string leaf = Path.GetFileName(file);
                string ext = Path.GetExtension(leaf).ToLowerInvariant();
                // savepath.ini points a profile at its own save folder; the copy must not share it
                if ((ext == ".txt" || ext == ".ini") && !leaf.Equals("savepath.ini", StringComparison.OrdinalIgnoreCase)) { File.Copy(file, Path.Combine(temp, leaf)); }
            }
            Directory.CreateDirectory(Path.Combine(temp, "saves"));
            string settings = Path.Combine(temp, "settings.ini");
            List<string> lines = File.Exists(settings) ? new List<string>(File.ReadAllLines(settings)) : new List<string> { "[General]" };
            int general = lines.FindIndex(l => l.Trim().Equals("[General]", StringComparison.OrdinalIgnoreCase));
            if (general < 0) { lines.Insert(0, "[General]"); general = 0; }
            string ignored;
            lines.RemoveAll(l => IsLocalSavesKey(l, out ignored));  // every spelling, such as "LocalSaves = false"
            general = lines.FindIndex(l => l.Trim().Equals("[General]", StringComparison.OrdinalIgnoreCase));
            lines.Insert(general + 1, "LocalSaves=true");
            File.WriteAllLines(settings, lines.ToArray(), new UTF8Encoding(false));
            Directory.Move(temp, target);
            return name;
        }

        // True when the profile keeps its own saves (settings.ini [General] LocalSaves=true), as scripts/runtime/SkyrimQa.ps1
        // Test-QaLocalSaves checks: a QA profile without it would load and save in the global Saves folder.
        public static bool UsesLocalSaves(string mo2, string profile)
        {
            if (string.IsNullOrEmpty(mo2) || string.IsNullOrEmpty(profile)) { return false; }
            string ini = Path.Combine(mo2, "profiles", profile, "settings.ini");
            if (!File.Exists(ini)) { return false; }
            // every entry counts: MO2 reads the last one, so a later "LocalSaves = false" must not pass (review 2026-09-28)
            List<string> values = LocalSavesValues(File.ReadAllLines(ini));
            return values.Count > 0 && values.TrueForAll(v => string.Equals(v, "true", StringComparison.OrdinalIgnoreCase));
        }

        static bool IsLocalSavesKey(string line, out string value)
        {
            value = null;
            string t = line.Trim();
            int eq = t.IndexOf('=');
            if (eq <= 0 || !string.Equals(t.Substring(0, eq).Trim(), "LocalSaves", StringComparison.OrdinalIgnoreCase)) { return false; }
            value = t.Substring(eq + 1).Trim();
            return true;
        }

        static List<string> LocalSavesValues(IEnumerable<string> lines)
        {
            List<string> values = new List<string>();
            string section = "";
            foreach (string raw in lines)
            {
                string t = raw.Trim(), v;
                if (t.StartsWith("[") && t.EndsWith("]")) { section = t.Substring(1, t.Length - 2).Trim(); continue; }
                if (string.Equals(section, "General", StringComparison.OrdinalIgnoreCase) && IsLocalSavesKey(t, out v)) { values.Add(v); }
            }
            return values;
        }

        public static List<string> Profiles(string mo2)
        {
            List<string> names = new List<string>();
            string dir = string.IsNullOrEmpty(mo2) ? null : Path.Combine(mo2, "profiles");
            if (dir != null && Directory.Exists(dir)) { foreach (string p in Directory.GetDirectories(dir)) { names.Add(Path.GetFileName(p)); } }
            names.Sort(StringComparer.OrdinalIgnoreCase);
            return names;
        }
    }

    // Every process a command starts, however deep, runs in one Windows job; Stop ends the job and waits until it is empty.
    // taskkill /T loses grandchildren whose parent already exited (review 2026-09-28). A command that finishes normally only
    // closes the handle: what it started on purpose, such as a browser with the Nexus pages, keeps running.
    public sealed class JobObject : IDisposable
    {
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
        struct Accounting { public long TotalUserTime, TotalKernelTime, ThisPeriodTotalUserTime, ThisPeriodTotalKernelTime; public uint TotalPageFaultCount, TotalProcesses, ActiveProcesses, TotalTerminatedProcesses; }
        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
        static extern IntPtr CreateJobObjectW(IntPtr attributes, string name);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool QueryInformationJobObject(IntPtr job, int infoClass, out Accounting info, int length, IntPtr returned);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool TerminateJobObject(IntPtr job, uint exitCode);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
        struct Limits
        {
            public long UserTime, JobTime; public uint Flags; public UIntPtr MinWorkingSet, MaxWorkingSet; public uint ActiveLimit; public UIntPtr Affinity;
            public uint Priority, Scheduling; public ulong Reads, Writes, Others, ReadBytes, WriteBytes, OtherBytes; public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
        }
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        static extern bool SetInformationJobObject(IntPtr job, int infoClass, ref Limits info, int length);

        IntPtr handle;

        public JobObject() : this(false) { }

        // killOnClose: every process in the job ends when the last handle closes, also when the launcher itself exits or is killed.
        public JobObject(bool killOnClose)
        {
            handle = CreateJobObjectW(IntPtr.Zero, null);
            if (handle == IntPtr.Zero) { throw new System.ComponentModel.Win32Exception(); }
            Limits limits = new Limits { Flags = 0x2000 };  // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if (killOnClose && !SetInformationJobObject(handle, 9, ref limits, System.Runtime.InteropServices.Marshal.SizeOf(typeof(Limits))))
            {
                int error = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
                Dispose();
                throw new System.ComponentModel.Win32Exception(error);
            }
        }

        public void Assign(Process p) { Assign(p.Handle); }

        public void Assign(IntPtr process) { if (!AssignProcessToJobObject(handle, process)) { throw new System.ComponentModel.Win32Exception(); } }

        public int Active
        {
            get
            {
                Accounting a;
                return QueryInformationJobObject(handle, 1, out a, System.Runtime.InteropServices.Marshal.SizeOf(typeof(Accounting)), IntPtr.Zero) ? (int)a.ActiveProcesses : -1;
            }
        }

        // Ends every process in the job and waits up to timeoutMs until none is left; true when the job is empty.
        public bool Terminate(int timeoutMs)
        {
            if (handle == IntPtr.Zero) { return true; }
            TerminateJobObject(handle, 1);
            for (int waited = 0; waited < timeoutMs; waited += 100)
            {
                if (Active == 0) { return true; }
                System.Threading.Thread.Sleep(100);
            }
            return Active == 0;
        }

        public void Dispose()
        {
            if (handle != IntPtr.Zero) { CloseHandle(handle); handle = IntPtr.Zero; }
        }
    }

    // A command's process, created suspended and put into the job before its first instruction, so nothing it starts can
    // escape Stop (Process.Start runs the child before it can be assigned; review 2026-09-28). stdout and stderr are pipes.
    public sealed class ChildProcess : IDisposable
    {
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
        struct SecurityAttributes { public int Length; public IntPtr Descriptor; public bool Inherit; }
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
        struct StartupInfo
        {
            public int cb; public string Reserved, Desktop, Title; public int X, Y, XSize, YSize, XCountChars, YCountChars, FillAttribute, Flags;
            public short ShowWindow, Reserved2; public IntPtr Reserved3, StdInput, StdOutput, StdError;
        }
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
        struct ProcessInformation { public IntPtr Process, Thread; public int ProcessId, ThreadId; }
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        static extern bool CreatePipe(out Microsoft.Win32.SafeHandles.SafeFileHandle read, out Microsoft.Win32.SafeHandles.SafeFileHandle write, ref SecurityAttributes sa, int size);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        static extern bool SetHandleInformation(Microsoft.Win32.SafeHandles.SafeFileHandle handle, int mask, int flags);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true, CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
        static extern bool CreateProcessW(string application, StringBuilder commandLine, IntPtr processAttributes, IntPtr threadAttributes, bool inherit,
                                          int flags, IntPtr environment, string directory, ref StartupInfo startup, out ProcessInformation info);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        static extern int ResumeThread(IntPtr thread);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool TerminateProcess(IntPtr process, int code);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern int WaitForSingleObject(IntPtr handle, int ms);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool GetExitCodeProcess(IntPtr process, out int code);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);

        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        static extern bool GetProcessTimes(IntPtr process, out long created, out long exited, out long kernel, out long user);

        public DateTime CreationTimeUtc
        {
            get
            {
                long created, exited, kernel, user;
                if (!GetProcessTimes(process, out created, out exited, out kernel, out user)) { throw new System.ComponentModel.Win32Exception(); }
                return DateTime.FromFileTimeUtc(created);
            }
        }
        public bool HasExited { get { return process != IntPtr.Zero && WaitForSingleObject(process, 0) == 0; } }

        IntPtr process;
        public readonly int Id;
        public readonly StreamReader Output, Error;

        ChildProcess(IntPtr process, int id, StreamReader output, StreamReader error) { this.process = process; Id = id; Output = output; Error = error; }

        public static ChildProcess Start(string exe, string arguments, string directory, System.Collections.Specialized.StringDictionary environment, JobObject job)
        {
            SecurityAttributes sa = new SecurityAttributes { Length = System.Runtime.InteropServices.Marshal.SizeOf(typeof(SecurityAttributes)), Inherit = true };
            Microsoft.Win32.SafeHandles.SafeFileHandle outRead, outWrite, errRead, errWrite;
            if (!CreatePipe(out outRead, out outWrite, ref sa, 0) || !CreatePipe(out errRead, out errWrite, ref sa, 0)) { throw new System.ComponentModel.Win32Exception(); }
            SetHandleInformation(outRead, 1, 0); SetHandleInformation(errRead, 1, 0);  // only the child's ends are inherited
            List<string> names = new List<string>();
            foreach (string key in environment.Keys) { names.Add(key); }
            names.Sort(StringComparer.OrdinalIgnoreCase);
            StringBuilder block = new StringBuilder();
            foreach (string key in names) { block.Append(key).Append('=').Append(environment[key]).Append('\0'); }
            block.Append('\0');
            IntPtr env = System.Runtime.InteropServices.Marshal.StringToHGlobalUni(block.ToString());
            StartupInfo si = new StartupInfo { cb = System.Runtime.InteropServices.Marshal.SizeOf(typeof(StartupInfo)), Flags = 0x100,  // STARTF_USESTDHANDLES
                                               StdOutput = outWrite.DangerousGetHandle(), StdError = errWrite.DangerousGetHandle() };
            ProcessInformation pi;
            const int flags = 0x4 | 0x8000000 | 0x400;  // CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT
            bool created;
            try { created = CreateProcessW(null, new StringBuilder("\"" + exe + "\" " + arguments), IntPtr.Zero, IntPtr.Zero, true, flags, env, directory, ref si, out pi); }
            finally { System.Runtime.InteropServices.Marshal.FreeHGlobal(env); outWrite.Dispose(); errWrite.Dispose(); }
            if (!created) { outRead.Dispose(); errRead.Dispose(); throw new System.ComponentModel.Win32Exception(); }
            try { job.Assign(pi.Process); }
            catch (Exception)
            {
                TerminateProcess(pi.Process, 1);  // never let an untracked process run
                CloseHandle(pi.Thread); CloseHandle(pi.Process); outRead.Dispose(); errRead.Dispose();
                throw;
            }
            if (ResumeThread(pi.Thread) == -1)  // (DWORD)-1: the thread never ran, so the start did not happen
            {
                int resumeError = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
                // Only the handle this call created, which already lies in the job: never a name or PID lookup and no wait. The caller's own job accounting
                // decides whether anything is left; a failed start is never reported as a proven clean one.
                TerminateProcess(pi.Process, 1);
                CloseHandle(pi.Thread); CloseHandle(pi.Process); outRead.Dispose(); errRead.Dispose();
                throw new System.ComponentModel.Win32Exception(resumeError);
            }
            CloseHandle(pi.Thread);
            return new ChildProcess(pi.Process, pi.ProcessId, new StreamReader(new FileStream(outRead, FileAccess.Read), Encoding.UTF8),
                                    new StreamReader(new FileStream(errRead, FileAccess.Read), Encoding.UTF8));
        }

        public int WaitForExit() { return WaitForExit(-1); }

        // The exit code, or 259 (STILL_ACTIVE) when the process has not ended within ms.
        public int WaitForExit(int ms)
        {
            WaitForSingleObject(process, ms);
            int code;
            return GetExitCodeProcess(process, out code) ? code : -1;
        }

        // Closes the process handle only: Output and Error belong to the threads reading them, which close them at EOF.
        public void Dispose()
        {
            if (process != IntPtr.Zero) { CloseHandle(process); process = IntPtr.Zero; }
        }

        // Reads a stream to its end on a background thread, line by line, and closes it; never throws out of the thread.
        public static Thread Pump(StreamReader reader, Action<string> line)
        {
            Thread t = new Thread(delegate()
            {
                try { string text; while ((text = reader.ReadLine()) != null) { line(text); } }
                catch (Exception) { }
                finally { try { reader.Dispose(); } catch (Exception) { } }
            }) { IsBackground = true };
            t.Start();
            return t;
        }
    }

    // The official Claude Code CLI on the owner's Claude subscription as the translator; tools/modops.py sends the requests
    // and repeats every check below before each run. The launcher only reads `claude auth status --json` (never a model
    // request), never signs in (the owner signs in to the CLI by hand) and keeps only the four status fields, never the
    // email or organisation. The choice needs the owner's statement that usage credits are off at claude.ai Settings >
    // Usage and that the remaining risk is accepted: no documented control lets a program check that before a request.
    public static class ClaudeSubscription
    {
        public const string Endpoint = "claude-code:subscription";
        public static readonly string[] Models = { "haiku", "sonnet" };  // Fable, Opus, fast mode and 1M context can bill usage credits
        static readonly string[] Plans = { "pro", "max" };
        static readonly string[] Fields = { "loggedIn", "authMethod", "apiProvider", "subscriptionType" };
        // Managed policy can run hooks, helpers and an API key that restricted and safe mode leave on (tools/modops.py refuses the
        // same places); tests replace these.
        public static string PolicyKey = @"SOFTWARE\Policies\ClaudeCode";
        public static string PolicyDir = Path.Combine(Environment.GetEnvironmentVariable("ProgramW6432") ?? Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "ClaudeCode");
        // auth probes still running; the launcher ends them when it closes
        static readonly List<JobObject> Probes = new List<JobObject>();

        // The npm package (checked by name) or the native installer's claude.exe; never a .cmd/.ps1 shim or a PATH lookup.
        public static string FindExe()
        {
            string pkg = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "npm", "node_modules", "@anthropic-ai", "claude-code");
            Dictionary<string, object> meta = Json.ReadObject(Path.Combine(pkg, "package.json"));
            string exe = Path.Combine(pkg, "bin", "claude.exe");
            if (meta != null && Json.Str(meta, "name") == "@anthropic-ai/claude-code" && File.Exists(exe)) { return exe; }
            string native = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".local", "bin", "claude.exe");
            return File.Exists(native) ? native : null;
        }

        // Variables that could send requests to an API key, a token or another provider instead of the subscription.
        public static List<string> Overrides(System.Collections.IDictionary env)
        {
            List<string> bad = new List<string>();
            foreach (System.Collections.DictionaryEntry e in env)
            {
                string k = e.Key.ToString().ToUpperInvariant();
                if (e.Value != null && e.Value.ToString().Length > 0 && (k.StartsWith("ANTHROPIC_") || k.StartsWith("CLAUDE_CODE_USE_")
                    || k == "CLAUDE_CODE_OAUTH_TOKEN" || k == "MODOPS_LLM_API_KEY")) { bad.Add(e.Key.ToString()); }
            }
            bad.Sort(StringComparer.OrdinalIgnoreCase);
            return bad;
        }

        // The four fields the check needs; null when the output is not a JSON object.
        public static Dictionary<string, object> ParseStatus(string json)
        {
            Dictionary<string, object> root;
            try { root = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(json); }
            catch (Exception) { return null; }
            if (root == null) { return null; }
            Dictionary<string, object> s = new Dictionary<string, object>();
            foreach (string k in Fields) { object v; s[k] = root.TryGetValue(k, out v) ? v : null; }
            return s;
        }

        // null when the CLI is signed in on claude.ai (first party) with a Pro or Max plan; otherwise the Lang key of the problem.
        public static string Problem(Dictionary<string, object> s)
        {
            if (s == null) { return "claude.unreadable"; }
            if (!(s["loggedIn"] is bool) || !(bool)s["loggedIn"]) { return "claude.signin"; }
            if (Json.Str(s, "authMethod") != "claude.ai" || Json.Str(s, "apiProvider") != "firstParty" || Array.IndexOf(Plans, Json.Str(s, "subscriptionType")) < 0)
            {
                return "claude.notsub";
            }
            return null;
        }

        // The model.json entry. Refused without the owner's statement (the box starts unchecked) or for a model outside the
        // list; never carries an API key.
        public static Dictionary<string, object> Choice(string model, bool attested, DateTime utcNow)
        {
            if (!attested) { throw new InvalidOperationException("the usage-credit statement is missing"); }
            if (Array.IndexOf(Models, model) < 0) { throw new ArgumentException("model not allowed: " + model); }
            return new Dictionary<string, object> {
                { "schema", "modops.model-choice.v1" }, { "provider", "claude-subscription" }, { "source", "Claude subscription (Claude Code)" },
                { "base_url", Endpoint }, { "model", model }, { "remote", true }, { "usage_credits_disabled_attested", true },
                { "residual_risk_accepted", true }, { "attested_at", utcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture) } };
        }

        // The managed policy places that exist or cannot be checked (64-bit registry view); empty when there is none.
        public static List<string> ManagedPolicy()
        {
            List<string> found = new List<string>();
            foreach (Microsoft.Win32.RegistryHive hive in new[] { Microsoft.Win32.RegistryHive.LocalMachine, Microsoft.Win32.RegistryHive.CurrentUser })
            {
                try
                {
                    using (Microsoft.Win32.RegistryKey root = Microsoft.Win32.RegistryKey.OpenBaseKey(hive, Microsoft.Win32.RegistryView.Registry64))
                    using (Microsoft.Win32.RegistryKey key = root.OpenSubKey(PolicyKey)) { if (key != null) { found.Add(hive + @"\" + PolicyKey); } }
                }
                catch (Exception) { found.Add(hive + @"\" + PolicyKey + " (unreadable)"); }
            }
            foreach (string name in new[] { "managed-settings.json", "managed-settings.d", "managed-mcp.json" })
            {
                try { File.GetAttributes(Path.Combine(PolicyDir, name)); found.Add(name); }  // throws when missing, unlike FileInfo
                catch (FileNotFoundException) { }
                catch (DirectoryNotFoundException) { }
                catch (Exception) { found.Add(name + " (unreadable)"); }
            }
            return found;
        }

        // Ends the auth probes still running (the launcher is closing); their jobs also end them if the launcher dies.
        public static void StopProbes()
        {
            lock (Probes) { foreach (JobObject job in Probes) { job.Terminate(0); } }
        }

        // Runs `claude auth status --json` in its own kill-on-close job from an empty folder, with the environment rules
        // tools/modops.py uses, for at most 30 s; stderr is discarded. problem is null when the sign-in suits the translator
        // and the CLI exited 0.
        public static Dictionary<string, object> ReadStatus(string exe, out string problem)
        {
            System.Collections.IDictionary vars = Environment.GetEnvironmentVariables();
            if (Overrides(vars).Count > 0) { problem = "claude.env"; return null; }
            if (ManagedPolicy().Count > 0) { problem = "claude.policy"; return null; }
            System.Collections.Specialized.StringDictionary env = new System.Collections.Specialized.StringDictionary();
            foreach (System.Collections.DictionaryEntry e in vars)
            {
                string k = e.Key.ToString().ToUpperInvariant();
                if (!(k.StartsWith("ANTHROPIC_") || k.StartsWith("CLAUDE_CODE_") || k.StartsWith("CLAUDECODE") || k.StartsWith("CLAUDE_AGENT_SDK"))) { env[e.Key.ToString()] = e.Value == null ? "" : e.Value.ToString(); }
            }
            env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1";
            env["CLAUDE_CODE_DISABLE_FAST_MODE"] = "1";
            // as for the requests: only managed settings (refused above) are read, so a key or credential helper in the user's
            // settings cannot stand in for the subscription sign-in
            env["CLAUDE_CODE_RESTRICTED"] = "1";
            env["CLAUDE_CODE_SAFE_MODE"] = "1";
            string dir = Path.Combine(Path.GetTempPath(), "modops-claude-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(dir);
            StringBuilder output = new StringBuilder();
            bool finished;
            int code;
            try
            {
                using (JobObject job = new JobObject(true))
                {
                    lock (Probes) { Probes.Add(job); }
                    try
                    {
                        using (ChildProcess p = ChildProcess.Start(exe, "auth status --json", dir, env, job))
                        {
                            Thread o = ChildProcess.Pump(p.Output, delegate(string line) { lock (output) { if (output.Length < 65536) { output.AppendLine(line); } } });
                            ChildProcess.Pump(p.Error, delegate(string line) { });
                            finished = o.Join(30000);
                            code = p.WaitForExit(finished ? 5000 : 0);
                        }
                        if (!job.Terminate(5000)) { finished = false; }
                    }
                    finally { lock (Probes) { Probes.Remove(job); } }
                }
            }
            finally { try { Directory.Delete(dir, true); } catch (Exception) { } }
            Dictionary<string, object> s;
            lock (output) { s = finished ? ParseStatus(output.ToString()) : null; }
            // the CLI exits 0 only when signed in; valid-looking fields with another exit do not count
            problem = !finished ? "claude.timeout" : Problem(s) ?? (code == 0 ? null : "claude.signin");
            return s;
        }
    }

    // The official Gemini CLI on the owner's Google account as the translator. tools/modops.py owns its Gemini home, repeats
    // every check before each run and sends the requests; the launcher only runs `modops.py gemini-status`, which starts no
    // CLI and sends nothing, and never signs in (the owner connects that home once in the official CLI). No usage-credit
    // statement is asked for: the locked settings request no paid AI credits (billing.overageStrategy "never").
    public static class GeminiSubscription
    {
        public const string Endpoint = "gemini-cli:google-account";
        public static readonly string[] Models = { "flash", "pro" };  // the CLI's aliases; "auto" adds a routing request

        // The model.json entry: a listed model and remote consent, never an API key.
        public static Dictionary<string, object> Choice(string model)
        {
            if (Array.IndexOf(Models, model) < 0) { throw new ArgumentException("model not allowed: " + model); }
            return new Dictionary<string, object> {
                { "schema", "modops.model-choice.v1" }, { "provider", "gemini-subscription" }, { "source", "Gemini (Google account, Gemini CLI)" },
                { "base_url", Endpoint }, { "model", model }, { "remote", true } };
        }
    }

    // The loopback rule for the System One URL, mirrored from tools/system_one_client.py (URL_PATTERN and validate_url) so that a URL the client would refuse is
    // refused when it is saved on the Settings page. The Python client stays authoritative: it applies its own rule at every run and refuses anything it does not
    // accept, so this mirror only moves the refusal forward. Accepted: http://127.0.0.1:<port>, http://[::1]:<port> or http://localhost:<port>; at most 64
    // characters; scheme and host in any ASCII case; a port of one to five ASCII digits with a value from 1 to 65535 (leading zeros allowed); at most one trailing
    // "/". The whole string must match, so no space or newline is accepted around it, and a string with any non-ASCII character is refused (the client matches with
    // re.ASCII after an isascii pre-check, so U+017F is no "s" and no Unicode digit is a port digit). The accepted set is meant to equal the client's exactly;
    // the campaign folder's url_diff.py compares the two on a few hundred thousand strings.
    public static class SystemOneUrl
    {
        // The client's default when no URL is configured (DEFAULT_URL in tools/system_one_client.py; a Python pin keeps the two literals equal).
        public const string Default = "http://127.0.0.1:30001";
        public const int MaxLength = 64;
        static readonly string[] Hosts = { "127.0.0.1", "[::1]", "localhost" };

        // The Settings page's URL field, the whole rule of that field in one place: "" when the text is empty or only white space (the client's default applies),
        // otherwise Normalize of the RAW text, so white space around a URL (for example a U+3000 that an IME inserts) is refused like the client refuses it. Null
        // when the text is refused. The page keeps no trim of its own.
        public static string FromField(string text)
        {
            if (string.IsNullOrWhiteSpace(text)) { return ""; }
            return Normalize(text);
        }

        // The normalised base URL (lower-case host, port without leading zeros, no trailing slash), or null when the text is refused.
        public static string Normalize(string url)
        {
            if (url == null || url.Length > MaxLength) { return null; }
            StringBuilder lower = new StringBuilder(url.Length);
            foreach (char c in url) { lower.Append(c >= 'A' && c <= 'Z' ? (char)(c + 32) : c); }   // ASCII letters only, never a culture or Unicode fold
            string text = lower.ToString();
            if (!text.StartsWith("http://", StringComparison.Ordinal)) { return null; }
            string rest = text.Substring(7);
            if (rest.EndsWith("/", StringComparison.Ordinal)) { rest = rest.Substring(0, rest.Length - 1); }
            foreach (string host in Hosts)
            {
                if (!rest.StartsWith(host + ":", StringComparison.Ordinal)) { continue; }
                string port = rest.Substring(host.Length + 1);
                if (port.Length < 1 || port.Length > 5) { return null; }
                foreach (char c in port) { if (c < '0' || c > '9') { return null; } }   // ASCII digits only, never a Unicode digit
                int number;
                if (!int.TryParse(port, NumberStyles.None, CultureInfo.InvariantCulture, out number) || number < 1 || number > 65535) { return null; }
                return "http://" + host + ":" + number.ToString(CultureInfo.InvariantCulture);
            }
            return null;
        }
    }

    // The path overrides every child of the launcher loses from its inherited environment before the launcher sets what this window shows (review 2026-09-28):
    // an inherited variable would silently point a child at another instance, folder or sidecar. Nothing reads the three MODOPS_DECIDER_* names any more; they stay
    // in the list so that a stale environment can never reach a child.
    public static class ChildEnvironment
    {
        public static readonly string[] Removed = { "MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR",
                                                    "MODOPS_DECIDER_DIR", "MODOPS_DECIDER_PYTHON", "MODOPS_DECIDER_VISION", "MODOPS_LOCAL_SETTINGS", "MODOPS_RULES",
                                                    "MODOPS_EVIDENCE", "MODOPS_AUTOPILOT_MO2_ROOT", "MODOPS_PROVIDER_STOP_DIR" };

        public static void Scrub(System.Collections.Specialized.StringDictionary environment)
        {
            foreach (string name in Removed) { environment.Remove(name); }
        }
    }

    // The model page's Check sidecar button: runs the toolkit's Python on `tools/system_one_client.py status` in its own kill-on-close job, from the toolkit
    // folder, waits at most TimeoutMs for its one JSON line (stderr is discarded) and reports ready or unavailable. It starts, stops and kills nothing of the
    // sidecar and sends no image; the client alone talks to the server and applies its own loopback and identity rules. The child reads exactly the settings this
    // window shows: every inherited path override is removed and MODOPS_LOCAL_SETTINGS names the launcher's settings file.
    public static class SystemOneSidecar
    {
        public const int TimeoutMs = 20000;
        const int OutputLimit = 65536;

        public sealed class Status
        {
            public bool Ready, TimedOut;
            public string Kind = "unreadable";   // ready, refused (the client said ok:false), exit, timeout, noclient, start or unreadable
            public string ModelPath = "", Code = "", Detail = "";
            public int ExitCode = -1;

            // One localized line for the log and the card.
            public string Text()
            {
                if (Ready) { return Lang.F("sidecar.ready", ModelPath); }
                string why = Kind == "refused" ? Code + (Detail.Length > 0 ? ": " + Detail : "")
                    : Kind == "timeout" ? Lang.F("sidecar.timeout", TimeoutMs / 1000)
                    : Kind == "exit" ? Lang.F("sidecar.exit", ExitCode)
                    : Kind == "noclient" ? Lang.T("sidecar.noclient")
                    : Kind == "start" ? Detail
                    : Lang.T("sidecar.unreadable");
                return Lang.F("sidecar.unavailable", why);
            }
        }

        // Control characters never reach the log or a label from the server's own text.
        static string Clean(string text, int limit)
        {
            StringBuilder b = new StringBuilder();
            foreach (char c in text) { if (b.Length >= limit) { break; } b.Append(c < 32 || c == 127 ? '?' : c); }
            return b.ToString();
        }

        // `status` prints exactly one JSON object and exits 0 only when the server is ready and reads images. Ready needs both: exit code 0 and an object with
        // ok true and a model_path. A client refusal ({"ok": false, "code": ..., "detail": ...}), another exit code, more than one line or anything unreadable is
        // not ready: valid-looking fields with a nonzero exit do not count.
        public static Status Parse(string output, int exitCode)
        {
            Status s = new Status { ExitCode = exitCode };
            List<string> lines = new List<string>();
            foreach (string raw in (output ?? "").Split('\n')) { string line = raw.Trim(); if (line.Length > 0) { lines.Add(line); } }
            Dictionary<string, object> d = null;
            if (lines.Count == 1)
            {
                try { d = Json.ParseStrictObject(Encoding.UTF8.GetBytes(lines[0]), OutputLimit, 8, 200); } catch (Exception) { d = null; }
            }
            object ok;
            if (d == null || !d.TryGetValue("ok", out ok) || !(ok is bool))
            {
                s.Kind = exitCode != 0 && lines.Count == 0 ? "exit" : "unreadable";
                return s;
            }
            if (!(bool)ok)
            {
                s.Kind = "refused"; s.Code = Clean(Json.Str(d, "code"), 64); s.Detail = Clean(Json.Str(d, "detail"), 200);
                return s;
            }
            string path = Json.Str(d, "model_path");
            if (exitCode != 0) { s.Kind = "exit"; return s; }
            if (path.Length == 0) { return s; }
            s.Ready = true; s.Kind = "ready"; s.ModelPath = Clean(path, 300);
            return s;
        }

        // The child's environment: the inherited one without any path override (ChildEnvironment.Removed), then the launcher's settings file and Python's UTF-8 mode.
        public static System.Collections.Specialized.StringDictionary ChildVariables(System.Collections.IDictionary inherited, string settingsFile)
        {
            System.Collections.Specialized.StringDictionary env = new System.Collections.Specialized.StringDictionary();
            foreach (System.Collections.DictionaryEntry e in inherited) { env[e.Key.ToString()] = e.Value == null ? "" : e.Value.ToString(); }
            ChildEnvironment.Scrub(env);
            env["MODOPS_LOCAL_SETTINGS"] = settingsFile;
            env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"; env["PYTHONUNBUFFERED"] = "1";
            return env;
        }

        // The bounded run: timeoutMs may not exceed TimeoutMs. After a timeout, or whenever the job cannot be proven empty, the answer is "not ready".
        public static Status Check(string exe, string arguments, string workDir, System.Collections.Specialized.StringDictionary env, int timeoutMs)
        {
            if (timeoutMs < 1 || timeoutMs > TimeoutMs) { throw new ArgumentOutOfRangeException("timeoutMs"); }
            StringBuilder output = new StringBuilder();
            bool finished;
            int code;
            try
            {
                using (JobObject job = new JobObject(true))
                {
                    using (ChildProcess p = ChildProcess.Start(exe, arguments, workDir, env, job))
                    {
                        Thread o = ChildProcess.Pump(p.Output, delegate(string line) { lock (output) { if (output.Length < OutputLimit) { output.AppendLine(line); } } });
                        ChildProcess.Pump(p.Error, delegate(string line) { });
                        finished = o.Join(timeoutMs);
                        code = p.WaitForExit(finished ? 5000 : 0);
                    }
                    if (!job.Terminate(5000)) { finished = false; }
                }
            }
            catch (Exception ex) { return new Status { Kind = "start", Detail = Clean(ex.Message, 200) }; }
            if (!finished) { return new Status { Kind = "timeout", TimedOut = true }; }
            lock (output) { return Parse(output.ToString(), code); }
        }

        // `python -B tools\system_one_client.py status` from the toolkit folder with the launcher's settings.
        public static Status Run(string python, string toolkitRoot, string settingsFile)
        {
            string script = Path.Combine(toolkitRoot, "tools", "system_one_client.py");
            if (!File.Exists(script)) { return new Status { Kind = "noclient" }; }
            return Check(python, "-B " + CommandLine.Quote(script) + " status", toolkitRoot, ChildVariables(Environment.GetEnvironmentVariables(), settingsFile), TimeoutMs);
        }
    }

    // Local Windows-session mutex, held on the UI thread for the window's entire lifetime.
    public sealed class LauncherMutex : IDisposable
    {
        public const string Name = @"Local\SkyrimModOps.Launcher";
        readonly Mutex mutex;
        public readonly bool Acquired;
        public LauncherMutex() : this(Name) { }
        public LauncherMutex(string name)
        {
            mutex = new Mutex(false, name);
            try { Acquired = mutex.WaitOne(0); }
            catch (AbandonedMutexException) { Acquired = true; }
        }
        public void Dispose() { if (Acquired) { mutex.ReleaseMutex(); } mutex.Dispose(); }
    }

    // The launcher's own state: language and the Nexus key (DPAPI, current Windows user only).
    public static class LauncherState
    {
        [System.Runtime.InteropServices.DllImport("advapi32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern bool CredReadW(string target, int type, int flags, out IntPtr credential);
        [System.Runtime.InteropServices.DllImport("advapi32.dll")]
        static extern void CredFree(IntPtr buffer);

        // MO2 keeps the key of the Nexus account it is logged into in the Credential Manager; tools/modops.py reads it there.
        public static bool Mo2HasNexusKey()
        {
            IntPtr cred;
            if (!CredReadW("ModOrganizer2_APIKEY", 1, 0, out cred)) { return false; }
            CredFree(cred);
            return true;
        }

        public static Dictionary<string, object> Load() { return Json.ReadObject(Places.LauncherJson) ?? new Dictionary<string, object>(); }
        public static void Save(Dictionary<string, object> d) { Json.WriteObject(Places.LauncherJson, d); }

        // Persist a reservation before dispatch, then replace PID=0 with the real child identity.
        // A crash in that small interval is ambiguous and blocks all starts, rather than losing ownership.
        public static Dictionary<string, object> AutopilotRecord(AutopilotRun.Session s, int pid, DateTime created)
        {
            Dictionary<string, object> record = new Dictionary<string, object> { { "run_id", s.RunId }, { "pid", pid },
                { "created_utc", created.ToUniversalTime().ToString("o", CultureInfo.InvariantCulture) },
                { "started_utc", s.StartedUtc.ToString("o", CultureInfo.InvariantCulture) },
                { "label", s.Label }, { "target", s.Target }, { "downloads", s.Downloads }, { "summary_absent", s.SummaryAbsent } };
            if (s.ObservedLaunch) { record["observed_launch"] = true; }  // written only for an observed run, so every other record keeps its bytes
            if (s.SeriesSpent != null) { record["series_member"] = true; }
            return record;
        }

        public static AutopilotRun.Session AutopilotSession(Dictionary<string, object> record, string dataRoot)
        {
            string id = Json.Str(record, "run_id");
            if (!System.Text.RegularExpressions.Regex.IsMatch(id, @"\Arun-\d{8}T\d{9}Z-[0-9a-f]{8}\z")) { throw new InvalidDataException("Invalid saved run identity."); }
            DateTime started;
            if (!DateTime.TryParseExact(Json.Str(record, "started_utc"), "o", CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out started)
                || started.Kind != DateTimeKind.Utc) { throw new InvalidDataException("Invalid saved start time."); }
            object absent;
            if (!record.TryGetValue("summary_absent", out absent) || !(absent is bool) || !(bool)absent) { throw new InvalidDataException("Unbound summary destination."); }
            object observed;
            bool observedLaunch = false;  // a missing key means false; a present key must be a real bool
            if (record.TryGetValue("observed_launch", out observed))
            {
                if (!(observed is bool)) { throw new InvalidDataException("Invalid saved observed-launch flag."); }
                observedLaunch = (bool)observed;
            }
            object seriesMember;
            if (record.TryGetValue("series_member", out seriesMember))
            {
                if (!(seriesMember is bool) || !(bool)seriesMember || observedLaunch) { throw new InvalidDataException("Invalid saved series flag."); }
                AutopilotRun.Session transfer;
                if (AutopilotRun.ReadTransfer(dataRoot, out transfer) != null || transfer == null || transfer.RunId != id ||
                    transfer.Label != Json.Str(record, "label") || transfer.Target != Json.Str(record, "target") ||
                    transfer.Downloads != Json.Str(record, "downloads") || transfer.StartedUtc != started)
                { throw new InvalidDataException("Saved session does not match its durable transfer."); }
                return transfer;
            }
            return new AutopilotRun.Session { ObservedLaunch = observedLaunch, RunId = id, RunDir = Path.Combine(dataRoot, "autopilot", id),
                SummaryPath = Path.Combine(dataRoot, "autopilot", id + ".summary.json"), StartedUtc = started,
                Label = Json.Str(record, "label"), Target = Json.Str(record, "target"), Downloads = Json.Str(record, "downloads"),
                SummaryAbsent = true, Orphan = true };
        }

        // Holding a handle lets the replacement window obtain the actual exit code without PID-reuse guesses.
        // An inaccessible/ambiguous record throws: callers retain the exclusion and do not read a summary.
        public static Process AutopilotProcess(Dictionary<string, object> record)
        {
            object value;
            DateTime created;
            if (!record.TryGetValue("pid", out value) || !(value is int) || (int)value <= 0 ||
                !DateTime.TryParseExact(Json.Str(record, "created_utc"), "o", CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out created))
            { throw new InvalidDataException("Ambiguous saved process identity; inspect the launcher state and running processes before proceeding."); }
            Process p;
            try { p = Process.GetProcessById((int)value); }
            catch (ArgumentException) { return null; }
            try
            {
                IntPtr handle = p.Handle;
                if (p.StartTime.ToUniversalTime() != created.ToUniversalTime()) { p.Dispose(); return null; }
                return p;
            }
            catch { p.Dispose(); throw; }
        }

        public static string Protect(string secret)
        {
            return Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(secret), null, DataProtectionScope.CurrentUser));
        }

        public static string Unprotect(string blob)
        {
            try { return Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(blob), null, DataProtectionScope.CurrentUser)); }
            catch (Exception) { return null; }
        }
    }

    public static class Rules
    {
        // The two profile names in the rules file; the rest of the owner's decisions stay as they are.
        public static string[] Profiles()
        {
            Dictionary<string, object> d = Json.ReadObject(Places.RulesFile);
            return d == null ? new[] { "", "" } : new[] { Json.Str(d, "qa_profile"), Json.Str(d, "formal_profile") };
        }

        public static void SetProfiles(string qa, string formal)
        {
            Dictionary<string, object> d = Json.ReadObject(Places.RulesFile);
            if (d == null) { throw new InvalidDataException(Places.RulesFile + ": unreadable"); }
            d["qa_profile"] = qa; d["formal_profile"] = formal;
            Json.WriteObject(Places.RulesFile, d);
        }
    }

    // The one-click automated checks: the two launches and the save round trip of the 2026-09-27 final acceptance (R15, R16,
    // qa-roundtrip) in one run folder. They are not the full runtime acceptance: T5 (UI/MCM/zh-TW), frame-time performance and
    // a person's review of the combat frames are not covered, so a folder of these checks never lets the launcher sync the
    // formal profile (SyncVerdict). A step's status comes from its exit code and its own report together, never from one alone.
    public static class QaSuite
    {
        public static readonly string[] FirstPilots = { "continue-walk-save.json" };
        public static readonly string[] SecondPilots = { "continue-walk-save.json", "reset-riverwood-noon.json", "t4-combat-features.json", "t6-stability.json" };
        public const string FirstDir = "launch-1", SecondDir = "launch-2", RoundtripFile = "roundtrip.json", SummaryFile = "suite.json";
        public static readonly string[] Steps = { FirstDir, SecondDir, "roundtrip" };
        public static readonly string[] Covers = { "T1 launch", "T2 in-game load", "T3 save round trip", "T4 combat scenario (pilot verdict only)", "T6 stability" };
        public static readonly string[] NotCovered = { "T5 UI/MCM/zh-TW", "frame-time performance (no frame capture)",
                                                       "manual review of the combat frames (sword in hand, dodge, lock-on)" };
        // a launch the owner's presence kept from starting is tried again every 5 minutes, for at most 3 hours per step
        public const int MaxAttempts = 36, RetryMinutes = 5;
        // the exit code each status comes with (Invoke-QaLaunch.ps1, tools/modops.py EXIT_CODES)
        static readonly string[] Known = { "PASS", "FAIL", "NEEDS_HUMAN", "DEFER" };
        static readonly int[] Codes = { 0, 1, 3, 4 };

        // Every attempt writes its own folder, so a retry never overwrites an earlier attempt's evidence.
        public static string AttemptDir(string step, int attempt)
        {
            return attempt <= 1 ? step : step + "-attempt-" + attempt.ToString(CultureInfo.InvariantCulture);
        }

        static bool Agrees(string status, int exitCode)
        {
            int i = Array.IndexOf(Known, status);
            return i >= 0 && Codes[i] == exitCode;
        }

        static bool SamePath(string a, string b)
        {
            if (string.IsNullOrEmpty(a) || string.IsNullOrEmpty(b)) { return false; }
            try { return string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase); }
            catch (ArgumentException) { return false; }
            catch (NotSupportedException) { return false; }
            catch (PathTooLongException) { return false; }
        }

        // One launch's status. Its verdict.json must be a qa-verdict of this profile for this folder's result.json, and its
        // status must agree with Invoke-QaLaunch's exit code; anything else (a PASS report with a failing exit, a stopped or
        // crashed script, a foreign verdict) is FAIL. NOT_STARTED is the DEFER of a launch the owner's presence kept from
        // starting (result.json: not_started OWNER_ACTIVE): nothing ran, so the step may be tried again.
        public static string LaunchStatus(string launchDir, string profile, int exitCode)
        {
            Dictionary<string, object> v = Json.ReadObject(Path.Combine(launchDir, "verdict.json"));
            if (v == null || Json.Str(v, "schema") != "modops.qa-verdict.v1" || Json.Str(v, "profile") != profile
                || !SamePath(Json.Str(v, "launch"), Path.Combine(launchDir, "result.json"))) { return "FAIL"; }
            string status = Json.Str(v, "status");
            if (!Agrees(status, exitCode)) { return "FAIL"; }
            Dictionary<string, object> r = status == "DEFER" ? Json.ReadObject(Path.Combine(launchDir, "result.json")) : null;
            return r != null && Json.Str(r, "not_started") == "OWNER_ACTIVE" ? "NOT_STARTED" : status;
        }

        // The round trip's status: roundtrip.json must name the two launches it was asked about and agree with qa-roundtrip's
        // exit code; anything else is FAIL.
        public static string RoundtripStatus(string file, string before, string after, int exitCode)
        {
            Dictionary<string, object> v = Json.ReadObject(file);
            if (v == null || !SamePath(Json.Str(v, "before"), before) || !SamePath(Json.Str(v, "after"), after)) { return "FAIL"; }
            string status = Json.Str(v, "status");
            return Agrees(status, exitCode) ? status : "FAIL";
        }

        // True for a run folder of these checks (its summary is written when the run starts).
        public static bool IsSuite(string runDir)
        {
            return File.Exists(Path.Combine(runDir, SummaryFile)) || Directory.Exists(Path.Combine(runDir, FirstDir));
        }

        // The verdict a profile sync may use from one run folder, or null. A folder of these automated checks never counts,
        // whatever it passed. A folder of a single observed launch keeps its own verdict.json, as before.
        public static string SyncVerdict(string runDir)
        {
            if (IsSuite(runDir)) { return null; }
            string file = Path.Combine(runDir, "verdict.json");
            Dictionary<string, object> v = Json.ReadObject(file);
            return v != null && Json.Str(v, "status") == "PASS" ? file : null;
        }
    }

    // The legacy single observed launch (advanced, QA page): one Invoke-QaLaunch on the QA profile without scenarios in its own
    // run folder, as the QA card ran it before the automated checks (7ff06f03 RunQa with no scenario picked). It observes the
    // start, dialogs, logs and a clean close only; it is not the full runtime acceptance. Its folder has no suite.json, so the
    // sync judges it exactly as before: this binding and its own verdict.json with status PASS (QaSuite.SyncVerdict).
    public static class QaObserved
    {
        public const string BindingFile = "launcher-binding.json";

        // which instance and profiles a run judges, so a later sync never applies it anywhere else (review 2026-09-28)
        public static Dictionary<string, object> Binding(string mo2Root, string qaProfile, string formalProfile)
        {
            return new Dictionary<string, object> { { "mo2_root", Path.GetFullPath(mo2Root) }, { "qa_profile", qaProfile }, { "formal_profile", formalProfile } };
        }

        // True when a run folder's binding names this MO2 instance and these two profiles, as the sync requires.
        public static bool Bound(Dictionary<string, object> binding, string mo2Root, string qaProfile, string formalProfile)
        {
            return binding != null && !string.IsNullOrEmpty(mo2Root) && !string.IsNullOrEmpty(qaProfile) && !string.IsNullOrEmpty(formalProfile)
                   && string.Equals(Json.Str(binding, "mo2_root"), Path.GetFullPath(mo2Root), StringComparison.OrdinalIgnoreCase)
                   && Json.Str(binding, "qa_profile") == qaProfile && Json.Str(binding, "formal_profile") == formalProfile;
        }

        // Invoke-QaLaunch's arguments: no -Pilot, so no scenario runs; the formal-save check is mandatory there.
        public static string Arguments(string script, string profile, string outDir, string baseline)
        {
            return "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"" + script + "\" -ProfileName \"" + profile + "\" -OutDir \"" + outDir +
                   "\" -FormalSavesBaseline \"" + baseline + "\"";
        }
    }

    // One run of the automated checks: the step that runs, the folder its attempt writes, and what follows its exit. MainForm
    // starts the processes; this class only decides, so the decisions are tested (tests/CoreTests.cs).
    public sealed class QaSuiteRun
    {
        public readonly string Dir, Profile, Mo2Root;
        readonly List<string> statuses = new List<string>();  // one per finished step
        readonly List<string> passed = new List<string>();    // the folder of each launch that passed
        readonly List<object> attempts = new List<object>();  // every attempt: step, path, exit code, status
        int attempt = 1;

        public QaSuiteRun(string dir, string profile, string mo2Root) { Dir = dir; Profile = profile; Mo2Root = mo2Root; }

        public bool Stopped { get; private set; }
        public bool Finished { get; private set; }
        public string LastStatus { get; private set; }
        public int Step { get { return Math.Min(statuses.Count, QaSuite.Steps.Length - 1); } }  // index into QaSuite.Steps
        public int Attempt { get { return attempt; } }

        // Where the current attempt writes: a new launch folder, or roundtrip.json.
        public string Current
        {
            get { return Step == 2 ? Path.Combine(Dir, QaSuite.RoundtripFile) : Path.Combine(Dir, QaSuite.AttemptDir(QaSuite.Steps[Step], attempt)); }
        }

        // result.json of the attempt of launch 0 or 1 that passed; the round trip compares these two.
        public string LaunchResult(int step) { return Path.Combine(passed[step], "result.json"); }

        // What follows the current attempt's exit: "retry" (the same step in a new folder, after the wait), "next" or "done"
        // (Status says how the run ended). A stopped run ends STOPPED whatever the step reported.
        public string AfterExit(int exitCode)
        {
            if (Finished) { return "done"; }
            string status = Stopped ? "STOPPED"
                            : Step == 2 ? QaSuite.RoundtripStatus(Current, LaunchResult(0), LaunchResult(1), exitCode)
                            : QaSuite.LaunchStatus(Current, Profile, exitCode);
            attempts.Add(new Dictionary<string, object> { { "step", QaSuite.Steps[Step] }, { "path", Current }, { "exit_code", exitCode }, { "status", status } });
            LastStatus = status;
            if (status == "NOT_STARTED")
            {
                if (attempt < QaSuite.MaxAttempts) { attempt++; return "retry"; }
                status = "DEFER";  // the owner never stepped away long enough
            }
            return Record(status);
        }

        // The current step could not be started (the slot was taken, Python is missing, its folder already exists).
        public string CouldNotStart()
        {
            if (Finished) { return "done"; }
            attempts.Add(new Dictionary<string, object> { { "step", QaSuite.Steps[Step] }, { "path", Current }, { "status", "FAIL" }, { "not_started", "COULD_NOT_START" } });
            LastStatus = "FAIL";
            return Record("FAIL");
        }

        // Stop: with a step running, its exit ends the run (AfterExit); with nothing running, the run ends now.
        public void Stop(bool stepRunning)
        {
            if (Finished) { return; }
            Stopped = true;
            if (!stepRunning) { LastStatus = "STOPPED"; Record("STOPPED"); }
        }

        string Record(string status)
        {
            if (status == "PASS" && statuses.Count < 2) { passed.Add(Current); }
            statuses.Add(status);
            attempt = 1;
            if (status != "PASS" || statuses.Count == QaSuite.Steps.Length) { Finished = true; return "done"; }
            return "next";
        }

        // RUNNING until the run ends; then STOPPED, PASS when every step ran and passed, or the first step that did not pass.
        public string Status
        {
            get
            {
                if (!Finished) { return "RUNNING"; }
                if (Stopped) { return "STOPPED"; }
                foreach (string s in statuses) { if (s != "PASS") { return s; } }
                return "PASS";
            }
        }

        public Dictionary<string, object> Summary()
        {
            List<object> steps = new List<object>();
            for (int i = 0; i < QaSuite.Steps.Length; i++)
            {
                steps.Add(new Dictionary<string, object> { { "step", QaSuite.Steps[i] }, { "status", i < statuses.Count ? statuses[i] : "NOT_RUN" } });
            }
            return new Dictionary<string, object> {
                { "schema", "modops.qa-suite.v1" }, { "kind", "automated-checks" }, { "status", Status }, { "profile", Profile },
                { "full_runtime_acceptance", false }, { "grants_profile_sync", false }, { "steps", steps }, { "attempts", attempts },
                { "covers", QaSuite.Covers }, { "not_covered", QaSuite.NotCovered } };
        }
    }


    // S5a-B2: read-only, game-wide staging rollback interlock. It is independent
    // from the launch-restore marker and NEVER invokes generic Restore. Unknown
    // bytes, inaccessible files, links, stale bindings and caps all block Start.
    public static class StagingPending
    {
        public sealed class Result
        {
            public readonly bool Blocked;
            public readonly string Reason;
            internal Result(bool blocked, string reason) { Blocked = blocked; Reason = reason; }
        }

        public struct LiveState
        {
            public bool StartEnabled;
            public bool ObservedEnabled;
            public bool ObservedChecked;
            public bool RestoreDispatched;
        }

        // This seam is called only from the explicit launch-recovery button, not
        // from the staging ledger. It exposes the real UI dispatch invocation.
        public static bool DispatchExplicitLaunchRecovery(Action dispatch)
        {
            if (dispatch == null) { return false; }
            dispatch();
            return true;
        }

        public static LiveState EvaluateLiveState(bool checking, bool occupied, bool starting, bool pendingStop,
                                                  Result staging, Dictionary<string, object> policyStatus,
                                                  bool newRunsBlocked, bool observedChecked, string guard,
                                                  bool restoreDispatched = false)
        {
            bool stagingBlocked = staging != null && staging.Blocked;
            bool obsChecked = observedChecked;
            if (obsChecked && guard != null && !starting) { obsChecked = false; }
            if (stagingBlocked) { obsChecked = false; }
            bool obsEnabled = guard == null;
            if (checking || starting || stagingBlocked) { obsEnabled = false; }
            bool startEnabled = !checking && !occupied && !starting && !pendingStop && !stagingBlocked &&
                                AutopilotRun.StartAllowed(policyStatus) && !newRunsBlocked && (!obsChecked || guard == null);
            return new LiveState
            {
                StartEnabled = startEnabled,
                ObservedEnabled = obsEnabled,
                ObservedChecked = obsChecked,
                RestoreDispatched = restoreDispatched
            };
        }

        public static string FixedLedgerRoot
        {
            get
            {
                string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                return string.IsNullOrEmpty(local) ? "" : Path.Combine(local, "Skyrim-ModOps", "state", "skse-stage-ledger");
            }
        }

        static readonly HashSet<string> Allowed = new HashSet<string>(StringComparer.Ordinal)
        {
            "pending.json", "game.json", "resolved.json", "launch-claim.json",
            "snapshot.json", "restored-journal.json", "recovery.json", "post-snapshot.json"
        };
        static readonly string[] Companions = {
            "snapshot.json", "restored-journal.json", "recovery.json", "post-snapshot.json"
        };
        static readonly UTF8Encoding StrictUtf8 = new UTF8Encoding(false, true);
        static bool IsSha(string text)
        {
            if (text == null || text.Length != 64) { return false; }
            foreach (char c in text) { if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) { return false; } }
            return true;
        }
        static bool Name(string text)
        {
            if (string.IsNullOrEmpty(text) || text.Length > 128 || !char.IsLetterOrDigit(text[0])) { return false; }
            foreach (char c in text) { if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
                || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-')) { return false; } }
            return true;
        }
        static string S(Dictionary<string, object> data, string key)
        {
            object value;
            if (data == null || !data.TryGetValue(key, out value) || !(value is string)) { throw new FormatException("S5a ledger field"); }
            return (string)value;
        }
        static Dictionary<string, object> D(Dictionary<string, object> data, string key)
        {
            object value;
            if (data == null || !data.TryGetValue(key, out value) || !(value is Dictionary<string, object>))
            { throw new FormatException("S5a ledger object"); }
            return (Dictionary<string, object>)value;
        }
        static List<object> A(Dictionary<string, object> data, string key)
        {
            object value;
            if (data == null || !data.TryGetValue(key, out value) || !(value is List<object>))
            { throw new FormatException("S5a ledger array"); }
            return (List<object>)value;
        }
        static void Need(bool ok)
        {
            if (!ok) { throw new FormatException("S5a ledger proof invalid"); }
        }
        static void Keys(Dictionary<string, object> doc, params string[] keys)
        {
            Need(doc != null && doc.Count == keys.Length);
            foreach (string key in keys) { Need(doc.ContainsKey(key)); }
        }
        static string Escape(string value)
        {
            StringBuilder sb = new StringBuilder("\"");
            foreach (char c in value)
            {
                if (c == '"') { sb.Append("\\\""); }
                else if (c == '\\') { sb.Append("\\\\"); }
                else if (c == '\b') { sb.Append("\\b"); }
                else if (c == '\f') { sb.Append("\\f"); }
                else if (c == '\n') { sb.Append("\\n"); }
                else if (c == '\r') { sb.Append("\\r"); }
                else if (c == '\t') { sb.Append("\\t"); }
                else if (c < ' ' || c == '\u007f') { sb.Append("\\u").Append(((int)c).ToString("x4")); }
                else { sb.Append(c); }
            }
            return sb.Append('"').ToString();
        }
        internal static string Canon(object value)
        {
            if (value == null) { return "null"; }
            if (value is string) { return Escape((string)value); }
            if (value is bool) { return (bool)value ? "true" : "false"; }
            if (value is int || value is long)
            { return Convert.ToInt64(value).ToString(CultureInfo.InvariantCulture); }
            if (value is Json.StrictNumber)
            {
                long number;
                Need(((Json.StrictNumber)value).TryGetInt64(out number));
                return number.ToString(CultureInfo.InvariantCulture);
            }
            if (value is List<object>)
            { return "[" + string.Join(",", ((List<object>)value).ConvertAll(x => Canon(x)).ToArray()) + "]"; }
            if (value is Dictionary<string, object>)
            {
                Dictionary<string, object> values = (Dictionary<string, object>)value;
                List<string> names = new List<string>(values.Keys);
                names.Sort(StringComparer.Ordinal);
                List<string> parts = new List<string>();
                foreach (string key in names) { parts.Add(Escape(key) + ":" + Canon(values[key])); }
                return "{" + string.Join(",", parts.ToArray()) + "}";
            }
            throw new FormatException("S5a ledger noncanonical JSON");
        }
        internal static string Hash(object value)
        {
            using (SHA256 sha = SHA256.Create()) { return Payload.Hex(sha.ComputeHash(StrictUtf8.GetBytes(Canon(value)))); }
        }
        static bool Same(string a, string b)
        { return string.Equals(a, b, StringComparison.Ordinal); }
        static void Plain(string path, bool directory)
        {
            FileAttributes attr = File.GetAttributes(path);
            Need((attr & FileAttributes.ReparsePoint) == 0);
            Need(((attr & FileAttributes.Directory) != 0) == directory);
            Need((attr & (FileAttributes.Offline | FileAttributes.Encrypted)) == 0);
        }
        static bool Exists(string path)
        {
            try { File.GetAttributes(path); return true; }
            catch (FileNotFoundException) { return false; }
            catch (DirectoryNotFoundException) { return false; }
        }
        static string[] Entries(string dir, Stopwatch clock, int limit)
        {
            Need(clock.ElapsedMilliseconds <= 10000);
            Plain(dir, true);
            string[] entries = Directory.GetFileSystemEntries(dir);
            Need(entries.Length <= limit && clock.ElapsedMilliseconds <= 10000);
            return entries;
        }
        static Dictionary<string, object> Read(string path, Stopwatch clock, ref long charged)
        {
            Need(clock.ElapsedMilliseconds <= 10000);
            Plain(path, false);
            FileInfo info = new FileInfo(path);
            Need(info.Length >= 2 && info.Length <= 16 * 1024 * 1024 - charged);
            byte[] bytes = File.ReadAllBytes(path);
            charged += bytes.Length;
            Need(charged <= 16 * 1024 * 1024 && clock.ElapsedMilliseconds <= 10000);
            Dictionary<string, object> doc = Json.ParseStrictObject(bytes, 16 * 1024 * 1024, 64, 1000000);
            Need(bytes.Length >= 2 && !(bytes[0] == 0xEF && bytes[1] == 0xBB));
            Need(Same(StrictUtf8.GetString(bytes), Canon(doc)));
            Need(IsSha(S(doc, "sha256")));
            Dictionary<string, object> body = new Dictionary<string, object>(doc);
            body.Remove("sha256");
            Need(Same(Hash(body), S(doc, "sha256")));
            return doc;
        }
        static Dictionary<string, object> ReadAs(string path, Stopwatch clock, ref long charged, string schema)
        {
            Dictionary<string, object> doc = Read(path, clock, ref charged);
            Need(Same(S(doc, "schema"), schema));
            return doc;
        }
        static void Match(Dictionary<string, object> a, Dictionary<string, object> b, params string[] keys)
        {
            foreach (string key in keys) { Need(Same(Canon(a[key]), Canon(b[key]))); }
        }
        static void CheckResolved(string dir, Dictionary<string, object> pending,
                                  Dictionary<string, object> resolved, Stopwatch clock, ref long charged)
        {
            Keys(resolved, "schema", "pending_sha256", "restored_journal_sha256",
                 "recovery_receipt_sha256", "post_snapshot_sha256", "sha256");
            Need(Same(S(resolved, "pending_sha256"), S(pending, "sha256")));
            Dictionary<string, object> before = ReadAs(Path.Combine(dir, "snapshot.json"), clock, ref charged,
                "modops.skse-root-snapshot.v1");
            Dictionary<string, object> restored = ReadAs(Path.Combine(dir, "restored-journal.json"), clock, ref charged,
                "modops.skse-root-journal.v1");
            Dictionary<string, object> recovery = ReadAs(Path.Combine(dir, "recovery.json"), clock, ref charged,
                "modops.skse-recovery-result.v1");
            Dictionary<string, object> post = ReadAs(Path.Combine(dir, "post-snapshot.json"), clock, ref charged,
                "modops.skse-root-snapshot.v1");
            Keys(before, "schema", "target_root", "target_identity", "entries", "hashed_bytes",
                 "elapsed_ms", "complete", "inventory_sha256", "sha256");
            Keys(post, "schema", "target_root", "target_identity", "entries", "hashed_bytes",
                 "elapsed_ms", "complete", "inventory_sha256", "sha256");
            Keys(restored, "schema", "run_id", "trial_id", "operation_id", "sequence",
                 "phase", "target_kind", "target_root", "target_identity", "bindings",
                 "capability", "entry", "entry_receipt_sha256", "intent_sha256",
                 "previous_sha256", "pre_snapshot_sha256", "inventory_sha256",
                 "file_plan", "owned_nodes", "sha256");
            Keys(recovery, "schema", "run_id", "trial_id", "exit_code", "status", "code",
                 "reason", "entry", "entry_receipt_sha256", "pending_sha256",
                 "restored_journal_sha256", "post_snapshot_sha256", "sha256");
            Need(Same(S(before, "sha256"), S(pending, "pre_snapshot_sha256"))
                 && Same(S(restored, "sha256"), S(resolved, "restored_journal_sha256"))
                 && Same(S(recovery, "sha256"), S(resolved, "recovery_receipt_sha256"))
                 && Same(S(post, "sha256"), S(resolved, "post_snapshot_sha256")));
            Match(before, pending, "target_root", "target_identity");
            Match(before, post, "target_root", "target_identity", "entries", "inventory_sha256");
            object complete;
            Need(before.TryGetValue("complete", out complete) && complete is bool && (bool)complete
                 && post.TryGetValue("complete", out complete) && complete is bool && (bool)complete);
            Need(Same(S(restored, "phase"), "RESTORED") && A(restored, "owned_nodes").Count == 0);
            Match(restored, pending, "run_id", "trial_id", "operation_id", "target_identity",
                  "intent_sha256", "entry_receipt_sha256", "pre_snapshot_sha256", "target_root");
            Need(Same(S(recovery, "status"), "RECOVERED") &&
                 Same(S(recovery, "code"), "RECOVERED") &&
                 Same(Canon(recovery["exit_code"]), "0") &&
                 Same(S(recovery, "pending_sha256"), S(pending, "sha256")) &&
                 Same(S(recovery, "restored_journal_sha256"), S(restored, "sha256")) &&
                 Same(S(recovery, "entry_receipt_sha256"), S(pending, "entry_receipt_sha256")) &&
                 Same(S(recovery, "post_snapshot_sha256"), S(post, "sha256")));
            Need(Same(S(restored, "inventory_sha256"), S(before, "inventory_sha256")));
        }
        public static Result Query() { return Query(FixedLedgerRoot); }

        // A caller may supply a fixture root only for read-only synthetic tests.
        // The launcher itself always calls Query() with the single fixed root.
        public static Result Query(string root)
        {
            try
            {
                Need(!string.IsNullOrEmpty(root) && Path.IsPathRooted(root) &&
                     Path.GetFullPath(root).Equals(root, StringComparison.OrdinalIgnoreCase));
                string path = root;
                if (!Exists(path))
                {
                    // A missing ledger is clear only under plain existing ancestry.
                    string ancestor = Path.GetDirectoryName(path);
                    while (!string.IsNullOrEmpty(ancestor))
                    {
                        if (Exists(ancestor)) { Plain(ancestor, true); }
                        string upper = Path.GetDirectoryName(ancestor);
                        if (upper == ancestor) { break; }
                        ancestor = upper;
                    }
                    return new Result(false, "CLEAR");
                }
                Stopwatch clock = Stopwatch.StartNew();
                Plain(path, true);
                string marker = Path.Combine(path, ".modops-s5a-ledger");
                Plain(marker, false);
                Need(new FileInfo(marker).Length == StrictUtf8.GetByteCount("modops.s5a.pending-ledger.v1\n"));
                Need(Same(File.ReadAllText(marker, StrictUtf8), "modops.s5a.pending-ledger.v1\n"));
                long charged = 0;
                int operations = 0;
                foreach (string group in Entries(path, clock, 4097))
                {
                    string key = Path.GetFileName(group);
                    if (key == ".modops-s5a-ledger") { continue; }
                    Need(IsSha(key));
                    Plain(group, true);
                    foreach (string dir in Entries(group, clock, 4096))
                    {
                        operations++;
                        Need(operations <= 4096 && Name(Path.GetFileName(dir)));
                        Plain(dir, true);
                        string[] list = Entries(dir, clock, 8);
                        HashSet<string> names = new HashSet<string>(StringComparer.Ordinal);
                        foreach (string file in list)
                        {
                            string n = Path.GetFileName(file);
                            Need(Allowed.Contains(n) && names.Add(n));
                            Plain(file, false);
                        }
                        Need(names.Contains("game.json") && names.Contains("pending.json"));
                        Dictionary<string, object> pending = ReadAs(Path.Combine(dir, "pending.json"), clock, ref charged,
                            "modops.skse-pending-rollback.v1");
                        Keys(pending, "schema", "run_id", "trial_id", "operation_id", "target_root",
                             "target_identity", "instance_doc_sha256", "entry_receipt_sha256",
                             "intent_sha256", "pre_snapshot_sha256", "journal_root", "sha256");
                        Need(Same(S(pending, "operation_id"), Path.GetFileName(dir)));
                        Dictionary<string, object> game = ReadAs(Path.Combine(dir, "game.json"), clock, ref charged,
                            "modops.skse-stage-game-identity.v1");
                        Keys(game, "schema", "operation_id", "game_root", "game_identity", "sha256");
                        Need(Same(S(game, "operation_id"), S(pending, "operation_id")) &&
                             Same(Hash(new Dictionary<string, object> {
                                {"schema", "modops.skse-game-key.v1"}, {"identity", A(game, "game_identity")}
                             }), key));
                        // Any incomplete obligation blocks, including a marker left
                        // behind after a crash/restart or after the trial changes.
                        if (!names.Contains("resolved.json"))
                        { return new Result(true, "S5A_PENDING_ROLLBACK"); }
                        foreach (string name in Companions) { if (!names.Contains(name)) { return new Result(true, "S5A_COMPANIONS_MISSING"); } }
                        Dictionary<string, object> resolved = ReadAs(Path.Combine(dir, "resolved.json"), clock, ref charged,
                            "modops.skse-rollback-resolved.v1");
                        CheckResolved(dir, pending, resolved, clock, ref charged);
                        if (names.Contains("launch-claim.json"))
                        {
                            Dictionary<string, object> claim = ReadAs(Path.Combine(dir, "launch-claim.json"), clock, ref charged,
                                "modops.skse-stage-launch-claim.v1");
                            Need(Same(S(claim, "pending_sha256"), S(pending, "sha256")));
                            Match(claim, pending, "run_id", "trial_id", "operation_id", "entry_receipt_sha256");
                        }
                    }
                }
                return new Result(false, "CLEAR");
            }
            catch (Exception)
            {
                return new Result(true, "S5A_INTERLOCK_UNKNOWN");
            }
        }
    }


    public static class Json
    {
        // Parse captured bytes, never a path. This additive reader does not change the legacy file readers below.
        // Callers retain responsibility for byte capture/hash binding and schema/provenance checks.
        public static Dictionary<string, object> ParseStrictObject(byte[] bytes, int maxBytes, int maxDepth, int maxValues)
        {
            if (maxBytes <= 0 || maxBytes > 16 * 1024 * 1024) { throw new ArgumentOutOfRangeException("maxBytes"); }
            if (maxDepth <= 0 || maxDepth > 64) { throw new ArgumentOutOfRangeException("maxDepth"); }
            if (maxValues <= 0 || maxValues > 1000000) { throw new ArgumentOutOfRangeException("maxValues"); }
            if (bytes == null || bytes.Length > maxBytes) { throw new FormatException("Invalid JSON byte buffer."); }
            if (bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF)
            { throw new FormatException("JSON BOM is not permitted."); }
            string text;
            try { text = new UTF8Encoding(false, true).GetString(bytes); }
            catch (DecoderFallbackException) { throw new FormatException("Invalid JSON UTF-8."); }
            return new StrictParser(text, maxDepth, maxValues).ReadRoot();
        }

        // No floating point coercion: retain the exact validated source lexeme, including exponent and negative zero.
        public sealed class StrictNumber
        {
            readonly string text;
            internal StrictNumber(string value) { text = value; }
            public string Text { get { return text; } }
            public bool TryGetInt64(out long value)
            {
                value = 0;
                if (text.IndexOf('.') >= 0 || text.IndexOf('e') >= 0 || text.IndexOf('E') >= 0) { return false; }
                return long.TryParse(text, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out value);
            }
        }

        sealed class StrictParser
        {
            readonly string text;
            readonly int maxDepth;
            int remaining, position;
            const int MaxString = 1024 * 1024, MaxMembers = 4096, MaxNumber = 64;

            internal StrictParser(string source, int depth, int values)
            { text = source; maxDepth = depth; remaining = values; }

            // Errors never quote source strings, keys, values or private paths.
            static FormatException Invalid() { return new FormatException("Invalid or over-limit JSON document."); }
            void Charge() { if (remaining <= 0) { throw Invalid(); } remaining--; }
            void White()
            {
                while (position < text.Length)
                {
                    char c = text[position];
                    if (c != ' ' && c != '\t' && c != '\r' && c != '\n') { break; }
                    position++;
                }
            }
            bool Take(char c)
            {
                if (position < text.Length && text[position] == c) { position++; return true; }
                return false;
            }
            void Need(char c) { if (!Take(c)) { throw Invalid(); } }

            internal Dictionary<string, object> ReadRoot()
            {
                White();
                if (position >= text.Length || text[position] != '{') { throw Invalid(); }
                Dictionary<string, object> result = (Dictionary<string, object>)Value(1);
                White();
                if (position != text.Length) { throw Invalid(); }
                return result;
            }

            object Value(int depth)
            {
                // Check before recursive descent or creating a container/scalar.
                if (depth > maxDepth) { throw Invalid(); }
                Charge(); White();
                if (position >= text.Length) { throw Invalid(); }
                char c = text[position];
                if (c == '{') { return ObjectValue(depth); }
                if (c == '[') { return ArrayValue(depth); }
                if (c == '"') { return StringValue(); }
                if (c == 't') { Literal("true"); return true; }
                if (c == 'f') { Literal("false"); return false; }
                if (c == 'n') { Literal("null"); return null; }
                if (c == '-' || Digit(c)) { return NumberValue(); }
                throw Invalid();
            }

            Dictionary<string, object> ObjectValue(int depth)
            {
                Need('{'); White();
                Dictionary<string, object> result = new Dictionary<string, object>(StringComparer.Ordinal);
                if (Take('}')) { return result; }
                while (true)
                {
                    if (result.Count >= MaxMembers) { throw Invalid(); }
                    Charge(); // Object keys count separately from values, even when duplicate or invalid.
                    string key = StringValue();
                    if (result.ContainsKey(key)) { throw Invalid(); }
                    White(); Need(':');
                    object value = Value(depth + 1);
                    result.Add(key, value);
                    White();
                    if (Take('}')) { return result; }
                    Need(','); White(); // A trailing comma cannot start another string key.
                }
            }

            List<object> ArrayValue(int depth)
            {
                Need('['); White();
                List<object> result = new List<object>();
                if (Take(']')) { return result; }
                while (true)
                {
                    result.Add(Value(depth + 1));
                    White();
                    if (Take(']')) { return result; }
                    Need(','); White();
                }
            }

            void Literal(string value)
            {
                for (int i = 0; i < value.Length; i++) { Need(value[i]); }
                // Container/root delimiters are checked by the enclosing reader.
            }

            static bool Digit(char c) { return c >= '0' && c <= '9'; }
            void NumberAdvance(int start)
            {
                if (position - start >= MaxNumber) { throw Invalid(); }
                position++;
            }
            StrictNumber NumberValue()
            {
                int start = position;
                if (text[position] == '-') { NumberAdvance(start); }
                if (position >= text.Length) { throw Invalid(); }
                if (text[position] == '0') { NumberAdvance(start); }
                else
                {
                    if (text[position] < '1' || text[position] > '9') { throw Invalid(); }
                    do { NumberAdvance(start); } while (position < text.Length && Digit(text[position]));
                }
                if (position < text.Length && text[position] == '.')
                {
                    NumberAdvance(start);
                    if (position >= text.Length || !Digit(text[position])) { throw Invalid(); }
                    do { NumberAdvance(start); } while (position < text.Length && Digit(text[position]));
                }
                if (position < text.Length && (text[position] == 'e' || text[position] == 'E'))
                {
                    NumberAdvance(start);
                    if (position < text.Length && (text[position] == '+' || text[position] == '-')) { NumberAdvance(start); }
                    if (position >= text.Length || !Digit(text[position])) { throw Invalid(); }
                    do { NumberAdvance(start); } while (position < text.Length && Digit(text[position]));
                }
                return new StrictNumber(text.Substring(start, position - start));
            }

            int HexUnit()
            {
                int value = 0;
                for (int i = 0; i < 4; i++)
                {
                    if (position >= text.Length) { throw Invalid(); }
                    char c = text[position++];
                    int n = c >= '0' && c <= '9' ? c - '0' :
                        c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
                    if (n < 0) { throw Invalid(); }
                    value = value * 16 + n;
                }
                return value;
            }

            string StringValue()
            {
                Need('"');
                StringBuilder value = new StringBuilder();
                bool high = false;
                while (position < text.Length)
                {
                    char c = text[position++];
                    if (c == '"')
                    {
                        if (high) { throw Invalid(); }
                        return value.ToString();
                    }
                    if (c < 0x20) { throw Invalid(); }
                    if (c == '\\')
                    {
                        if (position >= text.Length) { throw Invalid(); }
                        c = text[position++];
                        switch (c)
                        {
                            case '"': case '\\': case '/': break;
                            case 'b': c = '\b'; break;
                            case 'f': c = '\f'; break;
                            case 'n': c = '\n'; break;
                            case 'r': c = '\r'; break;
                            case 't': c = '\t'; break;
                            case 'u': c = (char)HexUnit(); break;
                            default: throw Invalid();
                        }
                    }
                    // Validate decoded UTF-16, including pairs split across escape spellings.
                    if (high)
                    {
                        if (!char.IsLowSurrogate(c)) { throw Invalid(); }
                        high = false;
                    }
                    else
                    {
                        if (char.IsLowSurrogate(c)) { throw Invalid(); }
                        high = char.IsHighSurrogate(c);
                    }
                    if (value.Length >= MaxString) { throw Invalid(); }
                    value.Append(c);
                }
                throw Invalid();
            }
        }

        // UTF-8 only (with or without BOM), like tools/modops.py; null when the file is missing or not a JSON object.
        public static Dictionary<string, object> ReadObject(string path)
        {
            if (!File.Exists(path)) { return null; }
            byte[] bytes = File.ReadAllBytes(path);
            if (Array.IndexOf(bytes, (byte)0) >= 0) { return null; }
            int skip = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF ? 3 : 0;
            try
            {
                string text = new UTF8Encoding(false, true).GetString(bytes, skip, bytes.Length - skip);
                JavaScriptSerializer js = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
                return js.Deserialize<Dictionary<string, object>>(text);
            }
            catch (ArgumentException) { return null; }
            catch (InvalidOperationException) { return null; }
        }

        public static void WriteObject(string path, Dictionary<string, object> d)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string text = new JavaScriptSerializer { MaxJsonLength = int.MaxValue }.Serialize(d);
            string temp = path + ".tmp";
            File.WriteAllText(temp, text + "\n", new UTF8Encoding(false));
            if (File.Exists(path)) { File.Replace(temp, path, null); } else { File.Move(temp, path); }
        }

        // Strict RFC 8259 reading of a JSON object whose values are all strings, the settings file's only valid shape; null
        // otherwise. JavaScriptSerializer also takes single quotes and bare words, which Python refuses (review 2026-09-28).
        public static Dictionary<string, object> ReadStringObject(string path)
        {
            if (!File.Exists(path)) { return null; }
            byte[] bytes = File.ReadAllBytes(path);
            if (Array.IndexOf(bytes, (byte)0) >= 0) { return null; }
            int skip = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF ? 3 : 0;
            string s;
            try { s = new UTF8Encoding(false, true).GetString(bytes, skip, bytes.Length - skip); } catch (ArgumentException) { return null; }
            int i = 0;
            Dictionary<string, object> d = new Dictionary<string, object>();
            Space(s, ref i);
            if (i >= s.Length || s[i++] != '{') { return null; }
            Space(s, ref i);
            if (i < s.Length && s[i] == '}') { i++; }
            else
            {
                while (true)
                {
                    string key = JsonString(s, ref i);
                    Space(s, ref i);
                    if (key == null || i >= s.Length || s[i++] != ':') { return null; }
                    Space(s, ref i);
                    string value = JsonString(s, ref i);
                    if (value == null) { return null; }
                    d[key] = value;  // a repeated key: the last one wins, as in Python
                    Space(s, ref i);
                    if (i >= s.Length) { return null; }
                    char c = s[i++];
                    if (c == '}') { break; }
                    if (c != ',') { return null; }
                    Space(s, ref i);
                }
            }
            Space(s, ref i);
            return i == s.Length ? d : null;
        }

        static void Space(string s, ref int i) { while (i < s.Length && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) { i++; } }

        static string JsonString(string s, ref int i)
        {
            if (i >= s.Length || s[i] != '"') { return null; }
            StringBuilder sb = new StringBuilder();
            for (i++; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '"') { i++; return sb.ToString(); }
                if (c < 0x20) { return null; }
                if (c != '\\') { sb.Append(c); continue; }
                if (++i >= s.Length) { return null; }
                switch (s[i])
                {
                    case '"': sb.Append('"'); break; case '\\': sb.Append('\\'); break; case '/': sb.Append('/'); break;
                    case 'b': sb.Append('\b'); break; case 'f': sb.Append('\f'); break; case 'n': sb.Append('\n'); break;
                    case 'r': sb.Append('\r'); break; case 't': sb.Append('\t'); break;
                    case 'u':
                        int code;
                        if (i + 4 >= s.Length || !int.TryParse(s.Substring(i + 1, 4), NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out code)) { return null; }
                        sb.Append((char)code); i += 4; break;
                    default: return null;
                }
            }
            return null;
        }

        public static bool AllStrings(Dictionary<string, object> d)
        {
            foreach (object v in d.Values) { if (!(v is string)) { return false; } }
            return true;
        }

        public static string Str(Dictionary<string, object> d, string key)
        {
            object v;
            return d.TryGetValue(key, out v) && v is string ? (string)v : "";
        }
    }
}
