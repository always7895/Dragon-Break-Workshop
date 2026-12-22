# Scale guide: 1,500 to 4,000 mods

Start from a profile that passes `VERIFY_PASS` at 1,500. Connect a model first if you want one ([AI models](MODELS.md)).

1. Curate. Direct non-Nexus sources come first. A Nexus 429 saves progress and stops, and a rerun resumes.

   ```powershell
   python -B tools/modops.py tier-expand --profile ModOps-Main --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply
   ```

2. Click the links on `modops-nexus-click*.html` and leave the archives in `%USERPROFILE%\Downloads`; the next `go` matches them by hash (Nexus GraphQL, or REST with the MO2 key when GraphQL is rate limited).
3. Grow 500 at a time. Run these for 2000, then repeat with 2500, 3000, 3500 and 4000 in both `--size` values:

   ```powershell
   python -B tools/modops.py go --profile ModOps-Main --size 2000
   python -B tools/modops.py doctor --profile ModOps-Main
   python -B tools/modops.py tier-expand --profile ModOps-Main --promote --size 2000 --execute
   ```

A failed `go` keeps installed mods and the next `go` resumes. Stop on any crash `doctor` cannot explain.
