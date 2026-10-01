# Build a fresh trial from the launcher

The **建立新配單 / New modlist** page connects the existing hardware, planner, acquirer, new-trial installer and audit commands. It does not send a new-list plan through the legacy update cycle. The old **Automatic update** still maintains the configured existing QA profile.

## Inputs

1. Configure the MO2 and game Data paths in Settings.
2. Select a [reviewed candidate catalogue and request](NEW-MODLIST-PLANNER.md). Candidate intake produces an **unreviewed** catalogue; this page does not turn it into an approved recommendation or invent quality scores, rights, measured resources or compatibility evidence.
3. Optionally select a local download folder. Archive bytes are verified by the existing acquirer; filenames alone do not establish identity.
4. Give the new trial a label and choose **Plan and create new trial**.

The launcher creates a fresh run under its own evidence folder, `new-modlists/<id>/`. It records fixed source file paths and hashes, target MO2/game paths, trial label, hardware and successful intermediate artifact hashes. Every attempt receives new report/artifact paths; earlier reports are retained. `run.json` is the current resumable state; it is updated in place. Earlier per-attempt reports and artifacts are retained, not overwritten.

## What runs

| Step | Existing command | Automatic progression requires |
|---|---|---|
| Hardware | `hardware --json ...` | PASS report and matching hardware JSON output hash/schema |
| Plan | `plan-new-modlist --target-mo2 ...` | PASS and a SELECTED, hash-bound plan |
| Acquire | `acquire-new-modlist --execute ...` | PASS and a COMPLETE, hash-bound acquisition manifest |
| Install | `install-new-modlist --execute --trial ...` | PASS and a verified output receipt under the fixed target's `modops/new-installs/<id>/receipt.json` |
| Audit | `audit-new-trial --record-overrides ...` | No further automatic step; the real audit result and outstanding actions are displayed |

The child commands retain their own path guards, source/target verification, resource limits, exclusive install lock, transaction recovery and receipt replay checks. The launcher is a coordinator, not an alternative installer or a source of authorization. Long derived Windows cache filenames are opened internally through extended-length paths; external manifest/report spellings stay ordinary, and file type, link, size, digest and no-replace publication checks remain in place.

## Waiting, stop and resume

- NEEDS_HUMAN, DEFER, FAIL and ROLLBACK_FAILED stop the chain. Read **Details** for the actual report reasons. There is no busy retry loop.
- Non-Premium Nexus downloads, login, challenges, source entitlements or missing information are not bypassed. Supply permitted downloads in the selected local folder, then resume.
- Select the saved `run.json` (the latest selected run is remembered) and choose **Verify inputs and resume**. The target/game settings and frozen inputs/artifacts must still match. A changed catalogue/request is a new plan, not a silent revision of an old run.
- Successful hardware/planning stages are not repeated during normal resume. Installation retries use the backend's existing receipt/transaction replay, not a hand-built recovery routine.
- **Stop** or closing the window revokes later callbacks and ends the existing child job. A stopped step can be attempted again through resume, with new evidence paths.
- While the chain is active, another update/QA command cannot start between its steps. Changing settings does not silently redirect the running chain; it stops before the next stage.

## What completion means here

A terminal audit is **not full modlist completion**. An installed trial can still require record semantics, container inspection, patches, generators, Traditional Chinese coverage, measured frame-time/resource feedback and actual runtime/CTD validation. This page neither launches the game nor generates patches, promotes/synchronizes profiles, modifies formal saves or grants FINAL_ACCEPT. An audit's NEEDS_HUMAN result remains visible even after installation succeeds.

See [acquisition](NEW-MODLIST-ACQUISITION.md), [installation](NEW-MODLIST-INSTALL.md) and [audit](NEW-MODLIST-AUDIT.md) for the underlying artifact contracts and limitations. Tests use explicitly synthetic catalogues/archives and do not establish production rankings or runtime acceptance.
