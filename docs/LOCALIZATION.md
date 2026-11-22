# Traditional Chinese localization

`go` enables eligible existing Traditional Chinese (Taiwan) overlays, font resources, and the dictionary-backed `ModOps - CHT Fill` overlay after load-order checks. It scans winning plugin text and supported resource/string tables, consults `config/cht-dictionary.json`, and writes fill assets plus `cht-todo.json` for unresolved text. The source mod and working form IDs are preserved where translation is unsafe.

Audit an existing profile (writes reports, not an installation):

```powershell
python -B tools/modops_translate.py --profile ModOps-Main
```

Add `--fill-dir DIR` to write harvested dictionaries and generated fill assets to a separate directory. Review `<mo2_root>/profiles/<profile>/modops-translate/`, `modops-translate.json` and `cht-todo.json` before declaring coverage. Missing owner-created translation archives still require the owner to supply them.

Known exceptions: **87 kept-original strings**, **2 skipped localization overrides**, and one English Rainbows `.pex` notice. Dictionary conversion is not context-aware; it cannot guarantee every ambiguous phrase is correct. See [README](../README.md).
