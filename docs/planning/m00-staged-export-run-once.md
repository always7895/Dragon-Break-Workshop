# M00 Staged Export — Run-Once Invocation Card

STATUS: FUTURE ONLY — NOT RUN. PLACEHOLDER paths below are not real exports.

Prereqs before use: legally supplied same-batch repo text; owner-approved stable exclusive no-link staging; confinement review must be resolved before any real-input run (real-link probe remains DEFER: WinError1314). No game/MO2/save collection under ALL_FALSE.

Run protocol: record original bytes/hashes of the six inputs, replace the PLACEHOLDER paths with those verified inputs, then run the single command below exactly once; record the exact command, stdout, stderr, and exit in a NEW run record; never overwrite an existing run record; stop after one failed attempt.

Exit semantics: 2 = invalid args; 3 = BLOCKED_INPUT; 0 = byte-presence only, NOT authentic M00/snapshot/runtime PASS.

## Single command (verified syntax, placeholders only)

```
python -B scripts/prepare_m00_exports.py --check-staged export_metadata=PLACEHOLDER/metadata.json modlist_txt=PLACEHOLDER/modlist.txt plugins_txt=PLACEHOLDER/plugins.txt loadorder_txt=PLACEHOLDER/loadorder.txt runtime_dll_inventory=PLACEHOLDER/runtime.csv same_snapshot_provenance=PLACEHOLDER/provenance.json
```

Original state at creation: ABSENT (0 bytes, sha256=NONE); no prior record overwritten. Command not executed; no stdout/stderr/exit yet.

Links: [scripts/prepare_m00_exports.py](../../scripts/prepare_m00_exports.py) · [modlist-migration-batch-01.md](modlist-migration-batch-01.md). All source/checklist background remains there.
