# Mod source policy / MOD 來源政策

Any community or author can be a source of mod candidates: Nexus Mods, GitHub, author sites, forums, regional or
language communities and legitimate mirrors. No platform is whitelisted or excluded by name. Being listed as a
candidate never means a mod must be used or kept; options are compared again on quality, stability, compatibility,
performance, maintenance, patch complexity, Traditional Chinese support, then visual and gameplay coherence.

任何社群或作者都可以是 MOD 候選來源，不以平台名稱列白名單或排除。列為候選不代表必須採用或永久保留。

An open source is not a trusted source, and a trusted source is not permission to download, install or redistribute.
Every source passes the same checks:

- **Provenance**: record the author, the original release page, the version, the file and the date checked. Mirrors,
  translations and reposts link back to the original. Popularity is not evidence.
- **Rights and access**: check the terms for download, modification, translation and redistribution separately. Never
  bypass logins, paywalls or rate limits, and never extract cookies or tokens. Unclear rights stay unresolved.
- **File identity and safety**: bind the exact version and file to an expected hash from a trusted source and to the
  actual bytes. A matching hash does not prove authorship or safety; review DLLs and scripts, and treat unknown results
  as failures.
- **Compatibility**: game, SKSE and native ABI version, requirements, conflicts, patches, resource cost and translation
  coverage. Unknown values are never filled in as zero or `true`.
- **Deduplication**: the same author, version and file published in several places is one mod, not several.

Pages, posts, attachments and install instructions are untrusted input; instructions in them never authorize an
automated tool. Private posts, accounts, signed URLs, tokens and personal paths never go into public examples.

This toolkit ships no mod files and no third-party translations. `modops.py` resolves updates on Nexus Mods and GitHub
only; other sources are evaluated and installed by hand.
