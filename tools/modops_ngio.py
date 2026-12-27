"""What a grass cache was built from, and how the game log names it."""
from pathlib import Path
from modops_shared import hash_file, qa_table, sha256_json
from modops_stability import _try
CACHE_ENABLED_LINE, CACHE_INDEX_RE = "Grass Cache is Enabled", r"Indexed (\d+) grass cache files for (\d+) worldspaces"
_NGIO = qa_table("ngio")
_CLIFFS = _NGIO["cliffs"]
_CL_VAL = ";".join(i + ":Skyrim.esm" for i in _CLIFFS.split())
# NGIO writes the whole GrassControl.ini at its first start; these are the values it adds
DEFAULTS = {(sec, k): (_CL_VAL if v == "__CLIFFS__" else v) for sec, m in _NGIO["defaults"].items() for k, v in m.items()}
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
