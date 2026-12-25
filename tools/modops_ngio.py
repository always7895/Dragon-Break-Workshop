"""What a grass cache was built from, and how the game log names it."""
from modops_shared import hash_file, sha256_json
from modops_stability import _try
CACHE_ENABLED_LINE, CACHE_INDEX_RE = "Grass Cache is Enabled", r"Indexed (\d+) grass cache files for (\d+) worldspaces"
_CLIFFS = "13303 B8D38 5092D 24E48 B018B B018C 56AD2 10A7F5 5B82C 55A69 5C164 97065 135E2 BAD90 4D709 B018A B018D 56AD5 22763 5B7E1 D37C0 55A6B 8976D 897C5 16D5F 50928 3ACD3 39A8E B0187 B018E 56ACD 1EF4A 5B7E2 61924 55A6D 197C2 5C107 8976E 56ADC 60095 B018F B0190 58EF5 8B025 60096 D37B7 B8A78 B9528 13976 46186 4D715 B425E B425F 1EF3F 56AD7 5B887 1EF3C 61925 6A8C8 19845 5C16E 9707C 8976F 5092B 13A5B BC5CB 6E0DD 56AD8 1EF4B 5B7DE 61923 6A8C9 19856 659EE 50931 B0189 98BE2 998C9 13974 DFA3A 42A88 39B63 B0188 B0191 56AD9 D1EC2 5B7E3 D1EC3 8A03E 19885 43947 8976C 897C6"
# NGIO writes the whole GrassControl.ini at its first start; these are the values it adds
DEFAULTS = {
    ("debug", "debug-log-enable"): "false",
    ("debug", "asked-enable-raycast-warning"): "true",
    ("raycastconfig", "ray-cast-enabled"): "true",
    ("raycastconfig", "ray-cast-height"): "150.000000",
    ("raycastconfig", "ray-cast-depth"): "5.000000",
    ("raycastconfig", "ray-cast-collision-layers"): "1 2 13 20 31",
    ("raycastconfig", "ray-cast-ignore-forms"): "",
    ("raycastconfig", "ray-cast-texture-forms"): "",
    ("raycastconfig", "ray-cast-ignore-grass-forms"): "",
    ("raycastconfig", "ray-cast-texture-width"): "5.000000",
    ("raycastconfig", "grass-cliffs-enabled"): "true",
    ("raycastconfig", "grass-cliffs-forms"): ";".join(i + ":Skyrim.esm" for i in _CLIFFS.split()),
    ("raycastconfig", "ray-cast-mode"): "1",
    ("raycastconfig", "ray-cast-width"): "0.000000",
    ("raycastconfig", "ray-cast-width-multiplier"): "0.300000",
    ("raycastconfig", "ray-cast-error-message"): "true",
    ("grassconfig", "super-dense-grass"): "false",
    ("grassconfig", "super-dense-mode"): "8",
    ("grassconfig", "profiler-report"): "false",
    ("grassconfig", "extend-grass-count"): "true",
    ("grassconfig", "ensure-max-grass-types-setting"): "-1",
    ("grassconfig", "overwrite-grass-distance"): "-1.000000",
    ("grassconfig", "overwrite-grass-fade-range"): "-1.000000",
    ("grassconfig", "overwrite-min-grass-size"): "-1",
    ("grassconfig", "overwrite-grass-fade-in-time"): "0.000000",
    ("grassconfig", "global-grass-scale"): "1.000000",
    ("grassconfig", "skip-pregenerate-world-spaces"): "DLC2ApocryphaWorld;DLC01Boneyard;WindhelmPitWorldspace",
    ("grassconfig", "only-pregenerate-world-spaces"): "",
    ("grassconfig", "max-failures"): "2",
    ("grassconfig", "freeze-check-enabled"): "true",
    ("grassconfig", "freeze-check-time"): "90000",
    ("grassconfig", "updating-cache"): "false",
    ("grassconfig", "load-from-bsa"): "false",
    ("grassconfig", "threaded-grass-placement"): "true",
    ("grassconfig", "collision-preload-grid"): "11",
    ("grassconfig", "smooth-grass-placement"): "true"}
_LOG_ONLY = {("raycastconfig", "ray-cast-error-message"), ("grassconfig", "profiler-report")}
def _plain(value): return _try(lambda: float(value), " ".join(value.split()).casefold(), ValueError)
def settings(values, policy=()):
    """GrassControl.ini as the cache sees it: a missing key counts as its default, and number format or log switches change nothing."""
    out = {k: v for k, v in DEFAULTS.items() if k not in policy}
    out.update((k, v) for k, v in values.items() if k not in policy and k[0] != "debug" and k not in _LOG_ONLY and (k not in out or _plain(v) != _plain(out[k])))
    return sorted([list(k), v] for k, v in out.items())
def fingerprint(ctx):
    import modops_stability as st
    if fp := _try(lambda: st._grass_inputs(ctx, st._grass_config(ctx), start=None)[0], None, (OSError, ValueError, KeyError)): return fp
    return sha256_json({"game": str(ctx.game), **{n: hash_file(p) if (p := ctx.profile_dir / n).is_file() else None for n in ("modlist.txt", "plugins.txt")}})
