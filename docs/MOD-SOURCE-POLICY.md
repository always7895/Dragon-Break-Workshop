# Mod source policy

Only pinned or verified sources may enter the MO2 installation.

- **Nexus Mods:** the owner signs in and clicks the exact file links on `modops-nexus-click.html`. No scripted website downloads. Arriving archives are checked against recorded hashes or Nexus file metadata before installation.
- **GitHub releases:** automatic acquisition requires a selected release asset and verified publisher SHA256.
- **Direct HTTPS:** automatic acquisition requires an explicit catalogue SHA256.
- **Local, translation and generated content:** use verified local files and named generators. Never fabricate a missing archive.
- **Runtime:** catalogue runtime limits and the actual Skyrim SE **1.7.104** binary govern compatibility checks.

A hash verifies file identity, not game stability. Preserve backups and inspect the current run's evidence. See [README](../README.md).
