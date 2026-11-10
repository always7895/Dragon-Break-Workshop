# Mod source policy

- **Nexus:** the owner clicks exact file links in `modops-nexus-click.html`. No automated website downloads.
  Arriving local archives are identified against Nexus public metadata using MD5.
- **GitHub releases:** only pinned releases with verified SHA256 may be acquired automatically.
- **Direct HTTPS:** requires an explicit, verified SHA256 in the catalogue.
- **Local, translation and generated:** use supplied files or locally generated assets;
  do not invent unavailable archives.
- **Runtime:** Skyrim SE 1.7.104; use `supported_runtimes`, `min_runtime` and `max_runtime`
  when a specific entry requires stricter gating.

Hash identity does not establish game compatibility or in-world stability.
See [README](../README.md) and [Nexus help](https://help.nexusmods.com/).
