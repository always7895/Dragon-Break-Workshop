# Traditional Chinese localization

`go` enables existing translated mods, font overlays and localized MO2 resources.
It also runs the current dictionary-backed CHT fill pipeline in `tools/modops_translate.py`.

- `config/cht-dictionary.json` is the hand-reviewed CHT dictionary.
- Scan the winning plugin text, loose resources and supported string tables.
- Harvest eligible existing CHT translations and consult official glossary entries.
- Fit-check dictionary replacements and emit a `ModOps - CHT Fill` overlay.
- Build fill plugins and loose Interface/Strings resources; report skipped entries.
- Keep fill plugins last in the profile, accounting for declared Synthesis output.
- Review `<profile>/modops-translate/` and `cht-todo.json` for remaining work.
- Missing owner-created translation mods must come from local backups or owner downloads.

In signed translation queues for long books, standalone bracketed editor's notes
are translatable. `[pagebreak]`, controls such as `[SURV=...]`, and surrounding
separators stay intact. If an older queue marks a book with such a note `stale`,
export to a new directory before translating it. Do not overwrite the old queue.

Inspect coverage without installing:

```powershell
python -B tools/modops_translate.py --profile ModOps-Main
```

`--fill-dir DIR` also writes harvested dictionaries, fill assets and todo reports
into that directory. It is not an online Nexus downloader.

See [README](../README.md) for installation and safety boundaries.
