"""Fresh Scaleform CHT fonts from the owner's official game assets only."""
from modops_archive_refs import _member, bsa_inventory
from modops_shared import hash_file, inherited_temp_dir, read_json
FONT_MOD = "ModOps - CHT Fonts"
RECEIPT = ".modops-cht-fonts.json"
SCHEMA = "modops.cht-fonts.v1"
_WANTED = {"interface/fontconfig_cn.txt": "Interface/fontconfig.txt", "interface/fonts_cn.swf": "Interface/fonts_cn.swf"}
def _plain(path):
    return not (path.is_symlink() or getattr(path, "is_junction", lambda: False)())
def owned_fonts(folder):
    try:
        if not folder.is_dir() or not _plain(folder):
            return False
        rec = read_json(folder / RECEIPT)
        exp = rec.get("outputs", {})
        if rec.get("schema") != SCHEMA or rec.get("mod") != FONT_MOD or set(exp) != set(_WANTED.values()):
            return False
        paths = list(folder.rglob("*"))
        return all(_plain(p) for p in paths) and exp == {p.relative_to(folder).as_posix(): hash_file(p) for p in paths if p.is_file() and p.name != RECEIPT}
    except (OSError, ValueError, TypeError, AttributeError):
        return False
def ensure_fonts(ctx, snapshot, write_json):
    from modops_conflicts import ordered_mods
    output = ctx.mo2 / "mods" / FONT_MOD
    if output.exists() or output.is_symlink() or not _plain(output):
        if not owned_fonts(output):
            raise ValueError("refusing to replace unowned/modified CHT fonts")
        return False
    gdata = ctx.game / "Data" if ctx.game else None
    roots = ([gdata] if gdata else []) + [ctx.mo2 / "mods" / n for n in ordered_mods(ctx.profile_dir) if n.casefold() != FONT_MOD.casefold()
    ] + [ctx.mo2 / "overwrite"]
    if any((r / "Interface/fontconfig.txt").is_file() or (r != gdata and any(x["name"].casefold() == "interface/fontconfig.txt"
                               for b in r.glob("*.bsa") for x in bsa_inventory(b))) for r in roots):
        return False
    if not ctx.game:
        raise ValueError("required CHT fonts unavailable: official game path unavailable")
    archive = gdata / "Skyrim - Interface.bsa"
    try:
        before = hash_file(archive)
    except FileNotFoundError:
        raise ValueError(f"required CHT fonts unavailable: official Interface BSA absent: {archive}") from None
    payloads = {}
    with archive.open("rb") as h:
        total = archive.stat().st_size
        for r in bsa_inventory(archive):
            dest = _WANTED.get(r["name"].casefold())
            if dest:
                sz, fl = r["length"], r["flags"]
                payloads[dest] = _member(h, r["offset"], sz & 0x3fffffff, total, bool(fl & 4) ^ bool(sz & 0x40000000),
                                         bsa=True, embedded=bool(fl & 0x100), version=r["version"])
    missing = sorted(set(_WANTED.values()) - set(payloads))
    if missing:
        raise ValueError("required CHT fonts unavailable: official font entries absent: " + ", ".join(missing))
    cfg = payloads["Interface/fontconfig.txt"]
    if (hash_file(archive) != before or b"fonts_cn.swf" not in cfg
            or b"DFMing-B5 Otf W9" not in cfg or payloads["Interface/fonts_cn.swf"][:3] not in (b"FWS", b"CWS")):
        raise ValueError("official CHT font assets changed or invalid")
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(ctx.mo2 / "mods", ".modops-fonts-") as stage:
        pkg = stage / "package"
        for rel, data in payloads.items():
            (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
            (pkg / rel).write_bytes(data)
        write_json(pkg / RECEIPT, {"schema": SCHEMA, "mod": FONT_MOD, "source": str(archive),
                                   "source_sha256": before, "outputs": {k: hash_file(pkg / k) for k in payloads}})
        pkg.rename(output)
    print("[localize] installed official Traditional Chinese Scaleform fonts")
    return True
