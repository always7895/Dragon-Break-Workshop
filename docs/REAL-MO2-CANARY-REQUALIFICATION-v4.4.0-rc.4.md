# v4.4.0 RC4 — Portable Archive Identity Contract + Real MO2 Canary Requalification

RC4 corrects the RC3 fail-closed false drift observed on Windows before the first MO2 write.
The Event 45 artifact proved that the accepted RC2 archive and the RC3 package-local archive had the same filename, size, SHA-256 and deterministic install plan, while the host extraction path and filesystem mtime differed.

Cross-release archive acceptance is therefore content-addressed by filename + size + SHA-256 and the exact deterministic install plan. Host path and mtime are explicitly excluded from the cross-release lock.

Path and mtime remain mandatory within a single invocation: `Prepare()` and the final source-identity check still require the same concrete source path, size, SHA-256 and mtime before/after the transaction. A live source mutation still fails closed.

RC4 does not expand write authority. The only available write operation remains the package-local harmless synthetic archive into disposable `_ModOpsCanary-*` MOD/Profile paths followed by mandatory rollback. Permanent MOD install, formal Profile write, LOOT Apply/SetLoadOrder, xEdit write and cloud automatic invocation remain prohibited.
