"""What a grass cache was built from, and how the game log names it."""
from modops_shared import hash_file, sha256_json
from modops_stability import _try
CACHE_ENABLED_LINE, CACHE_INDEX_RE = "Grass Cache is Enabled", r"Indexed (\d+) grass cache files for (\d+) worldspaces"
def fingerprint(ctx):
    import modops_stability as st
    if fp := _try(lambda: st._grass_inputs(ctx, st._grass_config(ctx))[0], None, (OSError, ValueError, KeyError)): return fp
    return sha256_json({"game": str(ctx.game), **{n: hash_file(p) if (p := ctx.profile_dir / n).is_file() else None for n in ("modlist.txt", "plugins.txt")}})
