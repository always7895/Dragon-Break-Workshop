# Traditional Chinese localization

`go` enables eligible existing Traditional Chinese (Taiwan) overlays, font resources, and the dictionary-backed `ModOps - CHT Fill` overlay after load-order checks. It scans winning plugin text and supported resource/string tables, consults `config/cht-dictionary.json`, and writes fill assets plus `cht-todo.json` for unresolved text. The source mod and working form IDs are preserved where translation is unsafe.

Audit an existing profile (writes reports, not an installation):

```powershell
python -B tools/modops_translate.py --profile ModOps-Main
```

Add `--fill-dir DIR` to write harvested dictionaries and generated fill assets to a separate directory. Review `<mo2_root>/profiles/<profile>/modops-translate/`, `modops-translate.json` and `cht-todo.json` before declaring coverage. Missing owner-created translation archives still require the owner to supply them.

Check the 30 stale translation plugins (read-only; needs the profile's `modops-cht-stale.json`): `python -B tools/modops_translate.py --profile ModOps-Main --stale-report --out DIR`. It counts the winning plugin strings still English after the fill; `go` also writes the same counts as `stale_cht` in `cht-fill-summary.json`. The fill carries each old Traditional Chinese string onto the original by FormID and subrecord when the text dictionary has no entry for that English text.

Known exceptions: **93 kept-original strings** (89 distinct: cipher-script, acronym, code and animation-tag texts, see `kept_source_entries` in `cht-todo.json`), **970 editor-style identifiers**, **2 skipped localization overrides** (the winning parent is a localized plugin), the Rainbows Remade startup line (an SKSE DLL message, not a script) and the SkyUI `MCM: Registered <N> new menu(s).` line. Dictionary conversion is not context-aware; it cannot guarantee every ambiguous phrase is correct. See [README](../README.md).
