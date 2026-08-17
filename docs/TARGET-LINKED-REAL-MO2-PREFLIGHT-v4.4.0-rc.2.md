# Skyrim ModOps TW v4.4.0 RC2 — Target-Linked Real MO2 Canary Preflight

RC2 is a **read-only target qualification** between RC1's accepted synthetic transaction and any future real-MO2 Canary write. It deliberately implements no real MO2 transaction command.

## Accepted parent

RC2 requires the exact RC1 Desktop-test Delivery and the exact two Event 42 Windows evidence artifacts. Package-local parent/evidence bytes are verified by size, SHA-256, ZIP manifest, and acceptance semantics.

## What RC2 observes

- automatic Skyrim SE / MO2 / selected Profile identity;
- canonical `MO2\\mods`, `MO2\\profiles\\<selected>`, and `MO2\\overwrite` containment;
- exact `ModOrganizer.exe` and `ModOrganizer.ini` identities;
- full selected-Profile hash snapshot;
- full Overwrite hash snapshot;
- bounded top-level MOD repository inventory (not a recursive MOD-content hash);
- package-local synthetic harmless archive identity and deterministic install plan;
- prospective Canary MOD/Profile paths and collision absence;
- Windows process inventory for MO2, Skyrim, SKSE, LOOT, xEdit, Pandora, BodySlide, EasyNPC, DynDOLOD and TexGen.

## Hard boundary

RC2 writes only its evidence artifact and temporary archive staging outside MO2. It does not create a Canary MOD or Profile. `WRITE_TRANSACTION_AVAILABLE=false` is part of the acceptance contract.

A future RC3 may implement a real-MO2 Canary write only after RC2 target evidence is accepted and pinned. Permanent MOD installation and formal Profile writes remain prohibited.
