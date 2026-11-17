"""Fresh Scaleform CHT fonts from the owner's official game assets only."""
from modops_archive_refs import bsa_inventory, _member
from modops_shared import hash_file, inherited_temp_dir, read_json

FONT_MOD = "ModOps - CHT Fonts"
RECEIPT = ".modops-cht-fonts.json"
SCHEMA = "modops.cht-fonts.v1"


def _plain(path):
    return not (path.is_symlink() or getattr(path, "is_junction", lambda: False)())


def owned_fonts(folder):
    """Never adopt or silently replace owner edits to a generated overlay."""
    try:
        if not folder.is_dir() or not _plain(folder):
            return False
        receipt = read_json(folder / RECEIPT)
        expected = receipt.get("outputs", {})
        if (receipt.get("schema") != SCHEMA or receipt.get("mod") != FONT_MOD
                or set(expected) != {"Interface/fontconfig.txt", "Interface/fonts_cn.swf"}):
            return False
        paths = list(folder.rglob("*"))
        if any(not _plain(p) for p in paths):
            return False
        actual = {p.relative_to(folder).as_posix(): hash_file(p)
                  for p in paths if p.is_file() and p.name != RECEIPT}
        return actual == expected
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def ensure_fonts(ctx, snapshot, write_json):
    """Require CHT fonts before localization succeeds; preserve owner fonts/state."""
    from modops_conflicts import ordered_mods
    output = ctx.mo2 / "mods" / FONT_MOD
    if output.exists() or output.is_symlink() or not _plain(output):
        if not owned_fonts(output):
            raise ValueError("refusing to replace unowned/modified CHT fonts")
        return False
    # A loose owner config (including overwrite/Data) already controls fonts.
    roots = [ctx.game / "Data"] if ctx.game else []
    roots += [ctx.mo2 / "mods" / n for n in ordered_mods(ctx.profile_dir)
              if n.casefold() != FONT_MOD.casefold()]
    roots.append(ctx.mo2 / "overwrite")
    for root in roots:
        if (root / "Interface" / "fontconfig.txt").is_file():
            return False
        # Do not supersede an enabled mod's archived custom configuration.
        if root != (ctx.game / "Data" if ctx.game else None):
            for archive in root.glob("*.bsa"):
                if any(r["name"].casefold() == "interface/fontconfig.txt"
                       for r in bsa_inventory(archive)):
                    return False
    if not ctx.game:
        raise ValueError("required CHT fonts unavailable: official game path unavailable")
    archive = ctx.game / "Data" / "Skyrim - Interface.bsa"
    wanted = {"interface/fontconfig_cn.txt": "Interface/fontconfig.txt",
              "interface/fonts_cn.swf": "Interface/fonts_cn.swf"}
    payloads = {}
    try:
        before = hash_file(archive)
    except FileNotFoundError:
        raise ValueError(f"required CHT fonts unavailable: official Interface BSA absent: {archive}") from None
    with archive.open("rb") as handle:
        for row in bsa_inventory(archive):
            key = row["name"].casefold()
            if key not in wanted:
                continue
            size, flags = row["length"], row["flags"]
            payloads[wanted[key]] = _member(
                handle, row["offset"], size & 0x3fffffff, archive.stat().st_size,
                bool(flags & 4) ^ bool(size & 0x40000000), bsa=True,
                embedded=bool(flags & 0x100), version=row["version"])
    missing = sorted(set(wanted.values()) - set(payloads))
    if missing:
        raise ValueError("required CHT fonts unavailable: official font entries absent: " + ", ".join(missing))
    if (hash_file(archive) != before
            or b"fonts_cn.swf" not in payloads["Interface/fontconfig.txt"]
            or b"DFMing-B5 Otf W9" not in payloads["Interface/fontconfig.txt"]
            or payloads["Interface/fonts_cn.swf"][:3] not in (b"FWS", b"CWS")):
        raise ValueError("official CHT font assets changed or invalid")
    # Snapshot absence as well as the profile before publishing/enabling.
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(ctx.mo2 / "mods", ".modops-fonts-") as stage:
        package = stage / "package"
        for rel, data in payloads.items():
            target = package / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        write_json(package / RECEIPT, {
            "schema": SCHEMA, "mod": FONT_MOD, "source": str(archive),
            "source_sha256": before,
            "outputs": {rel: hash_file(package / rel) for rel in payloads}})
        # Windows rename refuses a collision; never overwrite another folder.
        package.rename(output)
    print("[localize] installed official Traditional Chinese Scaleform fonts")
    return True
