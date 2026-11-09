# Mod sources (minimal)

- **Nexus:** the owner clicks exact mod/file links in the generated HTML page and chooses Slow Download. The tool never automates Nexus website downloads. The Nexus public metadata API matches each completed local archive's MD5 to its mod ID and file ID.
- **GitHub:** a release asset may download automatically only after pinning a release tag and verifying SHA256 (from a local pin or GitHub's published asset digest).
- **Direct HTTPS:** an explicit expected SHA256 is required in the catalogue.
- **Local, translation, generated:** reuse files provided by the owner or generated locally. An absent local mod is not fabricated.
- **Runtime:** target 1.7.104; add supported_runtimes, min_runtime and max_runtime fields to catalogue rows that need precise compatibility gating.

Hashes verify file identity; they do not guarantee game compatibility. See the [user guide](../README.md) and [Nexus help](https://help.nexusmods.com/).
