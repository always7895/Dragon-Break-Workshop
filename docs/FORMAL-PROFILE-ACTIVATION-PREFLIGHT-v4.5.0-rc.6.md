# v4.5.0 RC6 — Formal Profile Activation Preflight + Transaction Candidate

RC6 is a **read-only Windows target qualification**. It does not install a MOD and does not write the formal MO2 Profile.

## Parent

The direct behavioral parent is the exact Event 55 RC5 Windows artifact. The package verifies its ZIP identity, artifact manifest, 8/8 failure matrix, exactly two recovery scenarios, protected-target equality, and the RC5 build/release compact checkpoint.

## What RC6 computes

RC6 rechecks the current `Skyrim CHT BFCO` target, requires exact equality with the accepted RC3 target baseline, and then computes a deterministic package-local harmless formal-activation candidate.

It requires the current `modlist.txt` to be byte-canonical with the official MO2 writer contract:

- exact canonical header;
- CRLF line endings;
- no BOM;
- only `+`, `-`, `*` state prefixes;
- no duplicate MOD names;
- current entry order and state preserved exactly.

The proposed formal modlist is **not written**. It adds exactly one enabled synthetic candidate as the first status entry after the canonical header. This models MO2's new-regular-MOD high-priority behavior and reverse-priority writer order locked to `ModOrganizer2/modorganizer` commit `4907704797c66b64aab98a8bc4643109e784633e`, `src/profile.cpp`.

RC6 also computes the prospective candidate repository write-set, formal temp + `modlist.txt` write-set, recovery journal/backup locations outside MO2, path-length safety, asset conflicts, and plugin candidate count.

## Hard boundary

```text
CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false
FORMAL_PROFILE_WRITE_AUTHORIZED=false
PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false
FORMAL_WRITE_TRANSACTION_AVAILABLE=false
LOOT_CANDIDATE_SORT_AUTHORIZED=false
LOAD_ORDER_APPLY_AUTHORIZED=false
REAL_MO2_WRITE_ATTEMPTED=false
FORMAL_PROFILE_WRITE_ATTEMPTED=false
MOD_ACTIVATION_ATTEMPTED=false
CLOUD_CALLS_MADE=false
```

A successful RC6 report only qualifies a deterministic transaction candidate for a later version. It does not authorize the later write.
