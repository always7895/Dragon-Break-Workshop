# Autonomy amendment

This file holds the owner's Autonomy amendment of 2026-10-08. It is part of the `AGENTS.md` contract and has the same force as the rest of that file. The section names it cites ("Authority", "Roles", "Runtime safety", "Choosing mods", "When to stop", "Cost" and "Release and privacy") are sections of `AGENTS.md`.

Its bytes from the `## Autonomy amendment` line to the end of this file are bound by `config/autonomy-policy.json` `owner_amendment.sha256`, so an edit needs an owner decision and a re-bound hash. Add nothing after that section.

## Autonomy amendment

Owner decision (2026-10-08). This section amends "Authority", "Roles" (catalogue, admission and runtime-document review only), "Runtime safety" and "Choosing mods" for the automatic pipeline (`modops.py autopilot` and the launcher's "Full automatic" entry), and nothing else. Every boundary not named here is unchanged, including "When to stop", formal-save protection, "Cost", and "Release and privacy".

- **Scope.** The pipeline works only on disposable trial profiles that it creates.
  - It never changes the formal profile, formal saves or the formal-save baseline.
  - It never promotes, merges or releases, never sets FINAL_ACCEPT, never enters credentials, never solves challenges and never makes payments.
  - Native generation (`run-generation-context`) remains excluded from this automatic pipeline. Enabling it requires a separate owner amendment and satisfaction of all host-admission, invocation-consent and technical safety gates.
  - Other native or DLL operations require an independently reviewed, exact-input-bound operation plan in addition to every existing safety requirement.
  - Disposable profiles are not security sandboxes.
- **Two layers.** A code path runs only when both of these hold:
  - `config/autonomy-policy.json` enables it, committed and bound to this section's SHA256;
  - the user of that installation grants the matching consent on the launcher consent page, or the controller grants it through the launcher's delegated route.

  Only the launcher writes that consent. Its delegated route (owner decision 2026-10-19: 「AGENTS.md 規定中只能由我做的全部改成自動化」) works only while `config/autonomy-policy.json` enables `owner_delegation`, runs the same checks as the page and leaves an audit record for every write.
- **(a) Automated-policy review.**
  - **What it replaces.** Documents with `review_kind: "automated-policy"` and the policy SHA256 replace only these requirements, and only for trial profiles:
    - the trial catalogue review;
    - the artifact-admission review;
    - the runtime-document review.
  - **What it never replaces:**
    - independent review under Roles items (2) and (4);
    - rights evidence;
    - technical safety checks.
  - **What it never claims:** a human or owner reviewer, an attestation, or measured quality, stability, performance or compatibility.
  - **Selection rules.** For trial profiles only, this amends `docs/MOD-SOURCE-POLICY.md` (「未知值不能被選入」), `docs/development/adaptive-best-available-policy.md` and the new-list planner contract:
    - candidates whose quality, stability, performance and integration quality are `UNASSESSED_AUTOMATED` may be selected;
    - unknown game, SKSE or ABI requirements and unknown installation safety still exclude a candidate; dependencies follow item (f);
    - unassessed integration ranks below recorded compatibility and is never filled with zero;
    - an unknown resource cost fails the budget;
    - exact ties are resolved only by owner pins, otherwise the tied candidates are excluded;
    - popularity, endorsements and recency are never ranking inputs.
- **(b) Network capture.**
  - Public author pages and API facts (GitHub, Nexus) may be fetched for discovery and rights checks without asking each run.
  - One finite network budget, in requests and bytes, covers every route together with all retries and redirects. It persists across resume and replan.
  - A new run that the launcher starts automatically after a `DEFER` or `STOPPED` run is a retry: it counts against the same persisted budget, and the number of such automatic runs is capped.
  - The stage-time, disk, download, attempt and exclusion caps are enforced.
- **(c) Standing observed launch.** The trial profile may be launched through MO2 for automated runtime checks without asking at each launch. Each launch:
  - is receipt-bound;
  - covers the full baseline;
  - re-hashes the formal saves before and after.

  `CALLER_INPUTS_UNPINNED` evidence is never PASS. Owner-activity deferral applies before every mutation, launch and rollback. Snapshots, rollback and exclusive ownership of the MO2 instance while writing remain mandatory.
- **(d) Localization admission.**
  - Machine translations from a loopback local model may be admitted into the trial, labelled `QUALITY_UNVERIFIED`, when they pass the deterministic validator and the static font check.
  - They are allowed only where the modification permission below exists.
  - The Claude and Gemini subscriptions are never a fallback.
- **(e) Audit incomplete analysis.**
  - Findings of the listed global incomplete-analysis classes do not block the observed launch of a trial profile. The listed classes are exactly `AUDIT_RECORD_SEMANTICS_NOT_ANALYSED`, `AUDIT_RECORD_ORDER_UNQUALIFIED`, `AUDIT_RECORD_ORIGIN_GAPS`, `AUDIT_RECORDS_NOT_ANALYSED`, `AUDIT_CONTAINERS_NOT_PARSED`, `AUDIT_CONTAINER_ORDER_UNQUALIFIED` and `AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED`.
  - They remain reported and are never PASS. A launch never turns them into a result about the analysis they lack.
  - Any other audit finding still stops the run before launch.
- **(f) Dependency basis.**
  - For trial selection, the author-declared Nexus requirement list, plus plugin masters, is the automated dependency basis. It is labelled declared, not verified (`DEPENDENCIES_AUTHOR_DECLARED`).
  - An empty list is recorded as "author declared no requirements", never as "no dependencies".
  - A declared requirement that does not map to exactly one candidate excludes the candidate.
  - Where no author-declared list exists or it cannot be read (an owner-supplied archive, or a Nexus list that cannot be read), the plugin masters alone are the dependency basis, labelled masters only (`DEPENDENCIES_MASTERS_ONLY`): masters are checked and every other dependency is unknown and not verified. Such a candidate ranks below one with a declared list.
  - A candidate counts as a master's provider only when the plugin lands in the Data root under the bound installer answers.
- **Supply chain.**
  - **GitHub acquisition** requires its published SHA256 digest.
  - **Nexus acquisition** is a separate identity-verification route, in this order:
    1. quarantine the bytes;
    2. require an unambiguous match to the planned mod and file;
    3. record their SHA256;
    4. re-bind the plan before any extraction or installation.

    Nexus MD5 identification is not an independently trusted SHA256 integrity proof.
  - **Owner-supplied archives** (owner decision 2026-10-18: 「開放GitHub 來源、各大網站的MOD都開放權限」). An archive that the user placed in the downloads folder, from GitHub, Nexus or any other mod site, and that no route above identifies, may be used in this order:
    1. quarantine the bytes;
    2. record their SHA256;
    3. record the source that the MO2 download metadata names, otherwise `SOURCE_UNVERIFIED`;
    4. bind that SHA256 into the plan before any extraction or installation.

    This is identity by content hash only. It never claims authenticity, authorship or the integrity of a publisher's release.
  - **Inspection.** Every container, and every BSA or BA2 inside it, must be completely inspectable within enforced limits on expansion, member count, paths and size.
    - Unreadable or unlistable content is always excluded.
    - Content outside the policy's data-extension allowlist is excluded. That covers DLL, EXE, Papyrus `pex`/`psc`, SWF and other scripts.
    - A native-code allowlist entry may permit identified code content. It never waives inspection, extraction protections, scanning, rights checks or independent high-risk review.
    - **Font-library SWF files for personal-use localization** (owner decisions 2026-10-19: 「放行不只一份都可以，以大學漢化為主」; for the
      pinned bytes of item 5, D1 「b. 只放行這些固定位元組」 for the Futura/WenQuanYi file and
      D2 「同樣只放行這兩段固定位元組」 for the two text fields).
      Notwithstanding the SWF exclusion and the code-content refusal above, a SWF file is admitted without a native-code allowlist entry only
      under the conditions below, and only for the files that a font row of the policy names exactly:
      1. Scope. Only in a non-launch run of the automatic pipeline in which the clause "Personal-use machine translation" holds, for the font
         library that the user's own disposable trial profile uses to display the translation. A launch-requested run, and any run in which that
         clause does not hold, keep the refusal unchanged.
      2. Rows. The policy key `acquisition.font_swf_allowlist` is a closed list. Every row pins its `fontconfig.txt` and every `.swf` member by
         path and SHA256, and each `.swf` member must be loaded by a `fontlib` line of a pinned `fontconfig.txt`. A row is either a Nexus row
         (mod id and file id) or a local row for a library without a Nexus identity, which is identified by its pinned member hashes alone.
         Any other `.swf` or `.gfx` file of the same archive stays code content, a SWF inside a BSA or BA2 stays refused, and one changed byte
         is a refusal.
      3. Check. A member must be an uncompressed or zlib-compressed SWF whose declared length matches and which has no trailing bytes, and
         every tag must be one of a closed list of font and text tags: End, ShowFrame, SetBackgroundColor, FileAttributes (ActionScript 3 and
         network flags clear), Metadata, DefineFont2, DefineFont3, DefineFontAlignZones, DefineFontName, ExportAssets, and, with its clip-actions
         flag clear, PlaceObject2, and CSMTextSettings. Any script, bytecode, action, sprite, button, import, binary data, text field, debugger or
         unknown tag, and any GFX, CFX or LZMA container, is refused unless item 5 admits that exact tag. The check and the hash comparison run
         at the supply gate, at synthesis, at installation and in the post-install audit.
      4. Provenance. A local row is recorded as `OWNER_SUPPLIED`: identity by SHA256 only. The record claims no authenticity, authorship or
         release integrity, and no permission of any author or third party. The font bytes are never modified, translated or redistributed.
      5. Pinned tags. Exactly the following tags, in exactly the following files, are admitted although item 3 does not list them. A file is
         identified by its whole-file SHA256, a tag by its position in the tag sequence (0-based, after the header), its tag code, its body length
         in bytes, its header form (short or long) and the SHA256 of its body (rows: position, code, length, form, SHA256). This includes script bytecode (DoABC 82, SymbolClass 76, FileAttributes 69 with ActionScript 3 and network flags,
         ProductInfo 41, FrameLabel 43, ScriptLimits 65) and two text fields (DefineEditText 37). Every other tag of those files must pass item 3,
         the file must hold no tag with the same code and body at another position, and one changed byte refuses the file.
         File 35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2:
           0 69 4 short 0623ccb9b1619bd388284a438034d8cb6431964ba727d8b1c450303105735488
           2 65 4 short 1fd6f3f462ab087f59033a9831ed96c8cae01b3b3f83959f81578f0e2ae4514b
           4 41 26 short 8c79ba29a403027c8ea94c214cfa711d337dca739a75f95ddf1c3e95d540dec4
           5 43 12 short 55f7e70e0241db31eefb481f7088c6b35b6356261b0126953af4992233b7654c
           10 82 942 long 294a06a8f3f5e7a53839d68ac67a6d96ac2b16db46ba1c661ed94b4645bf51c2
           11 76 66 long 0843b2b3dc4f10bb8a1b50c38d47a4ca44a0a15975f0395339f7e2c563967585
         File 3982e64f7700ba8942b0190039e70da16537ff41bef803241ef9ad3aba1a6e70:
           6 37 460 long a47f9f7bd583d7c53a6c9b43323a82d7b04476ffb6cf88681ec6374c9b8db752
         File 787f419241366287d75abc3f45ae2c20aa8713ed748d7c2773d4234c1daac8f0:
           6 37 469 long f644e9df455fbc6792dc369758842a7e313843b63690897f4cd200a9eec3dd58
         No policy row can add to this list. Pinning any other file, body or tag code needs a new owner decision and an edit of this section.
         No check of what the bytecode does is made or claimed: the admission is identity by exact bytes only.
      6. This lifts nothing else: the scan, the extraction protections, the rights checks and the independent high-risk review all stay.
      7. It binds only to this committed section: automation honours it only when this section's SHA256 is in the font-route set pinned in the
         toolkit's code. Any later edit of the section fails closed until a reviewed commit updates that set.
  - **Scanning.** A Windows Defender on-demand scan is required: `scan` must be `"required"`, and `not_performed_accepted` cannot authorize acquisition or admission. An unknown scan result means exclusion.
- **Rights.**
  - `acquire` and `install_personal` are allowed only for routes the user's own account can download; an owner-supplied archive counts as downloaded by the user for personal use.
  - **Modification or translation, including derived patches and generated output,** requires retained permission evidence that applies to the exact release and the affected files.
    - An owner allowlist entry records that evidence. Owner approval alone does not grant third-party rights.
    - Repository default-branch metadata alone is not enough where it is unresolved whether the licence applies to that release or to bundled files.
    - Unknown permission prohibits the corresponding modification or derived output.
  - **Redistribution** of third-party bytes is never allowed.
  - **Personal-use machine translation** (owner decision 2026-10-19: 「我的翻譯全程自用，沒有任何商業行為，請核准許可，並開啟自動化」).
    Notwithstanding item (d) and the Modification-or-translation bullet above, under the conditions below this clause satisfies item (d)'s
    condition that modification permission exists, and it replaces the permission-evidence requirement of that bullet for an `unknown` right only:
    1. Scope. The text is made by the item (d) loopback local model, only for receipt-known loose `Interface/Translations/*_english.txt` tables of a
       disposable trial profile of the user's own installation, in the automatic pipeline's localization mode, for the user's own non-commercial
       play. It applies only while the bound policy has `rights.personal_use_translation` literally `true` and `localization_admission` is enabled
       and consented. It does not cover plugin string tables, inline plugin text, packed sources, package archives, derived patches or generated
       output; for those the rules above stay.
    2. A recorded `restricted` modify or translate right still excludes the file. This clause replaces only `unknown`.
    3. Archives the user supplied count as the user's own download for personal use (see above) and are covered like any other archive.
    4. It is the owner's own acceptance of risk. It grants no right of any mod author or third party. The record says `OWNER_PERSONAL_USE`, never
       author permission.
    5. The output never leaves this machine: it is never committed, exported, uploaded, packaged, shared, published, included in a launcher bundle
       or public export, or sent to a non-loopback endpoint, and the public-export privacy gate refuses it. Redistribution of third-party bytes
       stays forbidden.
    6. It binds only to this committed section: automation honours it only when this section's SHA256 is in the approved set pinned in the
       toolkit's code. Any later edit of the section fails closed until a reviewed commit updates that set.
    The output is labelled `QUALITY_UNVERIFIED`, is never PASS, and the subscriptions are never a fallback.
- **Failures.**
  - Before `classify` is called, each stage adapter validates a closed set of expected result schemas, codes and required evidence. Unknown combinations are HARD_STOP, whatever the exit code.
  - A `classify` PASS is only a stage-control result. It is never enough evidence for `TRIAL_POLICY_PASSED`.
  - These stop the run with no further mutation:
    - rollback failure;
    - a formal-save hash change;
    - a protection or preflight failure;
    - an ambiguous durable intent;
    - a privacy-gate failure;
    - ledger corruption;
    - a runtime crash or regression;
    - any unknown outcome.
  - Identifying one implicated mod does not authorize automatic exclusion and continuation after a crash.
  - Pre-runtime exclusions are allowed only for reviewed outcomes attributed to a single mod. They are monotonic, cascade to dependents, and are capped.
- **System-One.**
  - Each gating question must pass thresholds declared in advance, measured on disjoint, real held-out frames. Defect questions must also meet the policy's false-negative limit.
  - At runtime, the model-weights hash, resolution and UI scale must match the qualified configuration.
  - Any of these is FAIL:
    - a configuration mismatch;
    - a missing threshold;
    - a failed calibration;
    - an UNSURE answer;
    - an error.
  - Reports disclose sample counts and statistical uncertainty.
  - Code signals come first: process exit, crash logs, timers and frame time.
  - Overall visual quality is never judged.
- **Terminal results.**
  - `TRIAL_POLICY_PASSED` means only that the observed-launch scenarios passed. It is not full QA and not FINAL_ACCEPT.
  - Without System-One, the run ends at `TRIAL_CODE_SIGNALS_ONLY`, which is never PASS.
  - `TRIAL_INSTALLED_AUDITED` means that the trial profile was installed and its static audit returned `0/PASS`, before any runtime check. `TRIAL_INSTALLED_AUDIT_INCOMPLETE` means that the trial profile was installed and its static audit returned `3/NEEDS_HUMAN`, with every human finding belonging to the item (e) classes; it does not mean the audit passed. Both report `runtime: NOT_RUN` and neither terminal is PASS.
  - Every other terminal result is not PASS. These include `NOTHING_ELIGIBLE`, `COVERAGE_LOST`, `CAP_REACHED`, `STOPPED`, `AUDIT_FINDINGS`, `OVER_BUDGET`, `PINS_CONTRADICT`, `PIN_INVALID`, `ROUTE_WOULD_FETCH`, `TOOL_MISSING`, `AUTONOMY_DISABLED`, `FAIL`, `HARD_STOP` and `ROLLBACK_FAILED`.
  - A run interrupted inside a stage (an active intent without an outcome) is final with `HARD_STOP`; it is never replayed or continued. S3-3 implements no resume: existing run directories are inspected read-only, and continuing after DEFER or STOPPED requires a new run directory and trial label. Resume may be added only under a separately reviewed S3-3c plan, limited to clean DEFER or STOPPED boundaries with no active intent and with every input and protection re-checked.
- **Review and binding.**
  - Every slice that implements this section gets the independent exact-diff review.
  - A committed change to this section invalidates its existing policy binding until the owner-approved section hash is re-bound.
  - The binding is to the committed section and is procedural, not authentication. It does not detect changes that exist only in the working copy.
  - **Accepted residual.** Captured API observations and gate records are authenticated only by the toolkit run that wrote them. The run accepts only files its own run state listed, with the SHA256 recorded when it wrote them. A process running as the same user can still forge the run directory, the same procedural limit as for consent.
