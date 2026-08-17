# Security Audit — v4.4.0 RC1

- Parent is pinned by exact v4.3.1 Final Delivery size and SHA-256, not semantic version alone.
- Package-local synthetic archive is immutable-identity checked before and after extraction/transaction.
- ZIP rejects traversal, absolute/ADS separators, reserved device names, case collisions, symlink/special entries, oversized entries, oversized aggregate expansion and extreme expansion ratio.
- RC1 rejects all non-ASCII archive paths; Unicode NFC collision therefore cannot enter the accepted path set.
- FOMOD and installer executable/script payloads fail closed.
- Canary and transaction recovery delete only owner-marked paths with the expected transaction ID and artifact kind.
- Transaction writes are checked against a precomputed allow-list; unexpected writes fail immediately.
- Success is `PASS_ROLLED_BACK`, not installed state.
- Eight fixed failure-injection scenarios require rollback/recovery and protected-state equality.
- Real MO2 write and permanent MOD install are not available from the RC1 qualification entrypoints.
