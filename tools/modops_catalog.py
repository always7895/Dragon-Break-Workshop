"""The mod list in two files: config/modlist-catalog.json ships with the program, modlist-changes.json beside MO2's list holds what this PC changed.
Run it to write the shipped list from the list this PC plays; --check fails when both differ."""
import argparse, collections, json, re, sys
from pathlib import Path
import modops
from modops_shared import hash_file, profile_text, read_json, read_json_or, read_modlist_lines, write_json
from modops_size import size_policy, smoke_names
REPO, SYNC, CHANGES, BASE = (
    modops.ROOT / "config" / "modlist-catalog.json",
    modops.ROOT / "config" / "catalog-sync.json",
    "modlist-changes.json",
    ".modops-shipped-base.json",
)
OURS = ("schema", "profile", "scale", "stability_baseline", "qa_tools", "grass_generator", "lod_generation", "easynpc_generation")  # pinned with the code
FILE = """kind modid fileid repo tag url archive archive_size_bytes sha256 md5 version file_name file_version file_category file_date_epoch platform
preferred_source auto_download""".split()
ON = FILE + """name enabled nexus_alias_modids plugins plugins_unscanned disabled_plugins archive_plugin_inventory light category purpose_zh why cht tier priority
requires patch_for dependencies after before auto_requirement_of game_files variants fomod_choice_fileid install_transform exclude_files required_files reinstall
runtime_incompatible_dlls supported_runtimes min_runtime max_runtime protected_framework generated_output generation_policy profile_disabled""".split()
OFF = "name enabled kind modid fileid repo keep_installed superseded_by exclude_reason".split()
PRIVATE = re.compile(r"(?i)\bowner|\btier-\d+ |global-first|\b[a-z]:[\\/]")
TICKET = re.compile(r"^(?:[CTW]\d+\b[^:]{0,40}|T3_CLASSIFY|STRICT_17104_VET): ")
def key(row): return row["name"].casefold()
def links(row): return [n.casefold() for k in ("requires", "patch_for", "dependencies") for n in row.get(k) or ()]
def in_order(rows): return sorted(rows, key=lambda e: (e.get("enabled") is False, e.get("priority") or 0, key(e)))
def note(text): return " ".join(s for s in re.split(r"(?<=\.) ", TICKET.sub("", str(text or ""))) if not PRIVATE.search(s))
def game_files(folder, off=()):
    """Creation Club files without which no plugin of the mod can load; one plugin that needs none keeps the mod."""
    found = [p for p in folder.glob("*.es[mpl]") if p.name not in off]
    needs = [{m.casefold() for m in modops.plugin_masters(p) if re.match(r"(?i)cc\w{6}\d{3}-|_ResourcePack\.esl$", m)} for p in found]
    return sorted(set.intersection(*needs)) if needs else []
def levels(rows, first, votes, base=1000, unit=500):
    """Level N holds exactly N mods (the last one: all of them): what downloads by itself, then the best liked, each after what it needs."""
    by, order = {key(r): r for r in rows}, {}
    def place(r):
        if key(r) in order: return
        order[key(r)] = None
        for n in links(r): place(by[n])
        order[key(r)] = order.pop(key(r))
    for r in sorted(rows, key=lambda r: (key(r) not in first, r["kind"] == "nexus", -votes.get(str(r.get("modid")), 0), key(r))): place(r)
    return {name: max(base, -(-(i + 1) // unit) * unit) for i, name in enumerate(order)}
def export(live, repo, sync, mods=None):
    """(the shipped list, {row only this PC has: its kind})"""
    before, on, off, left = {e["name"]: e for e in repo["entries"]}, [], [], {}
    for e in live["entries"]:
        name = e["name"]
        if e.get("enabled") is False or name in sync["gone"]:
            why = (sync["gone"].get(name), *(note(e.get(k)) for k in ("disabled_reason", "exclude_reason", "evicted")), "Not part of this list.")
            by = [n for n in e.get("superseded_by") or () if not n.startswith("evicted-")]
            e = {**e, "enabled": False, "exclude_reason": next(filter(None, why)), "superseded_by": by}
            off.append({k: e[k] for k in OFF if e.get(k) not in (None, [])})
            continue
        if e.get("owner_off"): e = {k: v for k, v in e.items() if k != "profile_disabled"}  # this PC's choice, not the list's
        e = {**e, "why": note(e.get("why")), "kind": "generated" if e.get("generated_output") and e["kind"] == "local" else e["kind"], **sync["obtain"].get(name, {})}
        if e["kind"] in ("local", "translation"):
            left[name] = e["kind"]
            continue
        known, here = (before.get(name) or {}).get("game_files"), mods and e["kind"] != "generated" and (mods / name).is_dir()
        e["game_files"] = game_files(mods / name, e.get("disabled_plugins") or ()) if here else known
        on.append({k: e[k] for k in ON if e.get(k) not in (None, "", {}) and (e[k] != [] or k in ("plugins", "requires", "patch_for"))})
    names = {key(e) for e in on}
    if lost := sorted({f"{e['name']} needs {n}" for e in on for n in links(e) if n not in names}): raise SystemExit("no source for a required mod: " + "; ".join(lost))
    first = {key(e) for e in on if e["kind"] == "generated" or e.get("modid") in sync["tools"]} | {key(b) for b in repo["stability_baseline"]} | smoke_names()
    level = levels(on, first, sync["votes"])
    for e in on: e["tier"] = level[key(e)]
    scale = {k: v for k, v in repo["scale"].items() if k != "tier_status"}  # tested levels: tier-expansion.json, written from receipts
    size_policy({"scale": scale})
    return {k: scale if k == "scale" else in_order(on + off) if k == "entries" else (repo if k in OURS else live).get(k, repo[k]) for k in repo}, left
def changes_of(mine, shipped):
    """What this PC changed: fields of shipped mods (None: removed), whole rows of its own mods with the mod they follow."""
    base, rows, last = {e["name"]: e for e in shipped["entries"]}, {}, None
    seq = lambda entries, other: [e["name"] for e in in_order(entries) if e.get("enabled") is not False and other.get(e["name"], {}).get("enabled") is not False and e["name"] in other]
    moved = seq(mine["entries"], base) != seq(shipped["entries"], {e["name"]: e for e in mine["entries"]})
    for e in in_order(mine["entries"]):
        was = base.pop(e["name"], None)
        row = {k: v for k, v in e.items() if v != (was or {}).get(k) and (k != "priority" or moved and was)} | {k: None for k in (was or {}).keys() - e.keys() - {"priority"}}
        if was is None: row["follows"] = last
        elif "fileid" in row: row["was"] = was.get("fileid")
        if row: rows[e["name"]] = row
        last = e["name"]
    return {"rows": rows | dict.fromkeys(base), "top": {k: v for k, v in mine.items() if k not in (*OURS, "entries") and k in shipped and v != shipped[k]}}
def merged(shipped, changes):
    """The shipped list with this PC's changes. This PC wins, except over a newer file of the same mod."""
    own, out = dict(changes["rows"]), []
    for e in in_order(shipped["entries"]):
        if (row := own.pop(e["name"], {})) is None: continue
        newer = "fileid" in row and row.get("was") != e.get("fileid") and (row["fileid"] or 0) <= (e.get("fileid") or 0) and not row.get("pinned")
        out.append({k: v for k, v in {**e, **{k: v for k, v in row.items() if not (newer and k in FILE)}}.items() if v is not None and k != "was"})
    out = in_order(out)
    for name, row in own.items():
        if row and row.get("name") == name:  # else: a change to a mod that is no longer shipped
            at = next((i for i, e in enumerate(out, 1) if e["name"] == row["follows"]), len(out)) if row["follows"] else 0
            out.insert(at, {k: v for k, v in row.items() if k != "follows"})
    return {**shipped, **changes["top"], "entries": [{**e, "priority": i} for i, e in enumerate(out)]}
def remember(path, catalogue, changes=None):
    """After a write: the changes file follows, where this PC has one."""
    if (at := path.with_name(CHANGES)).is_file() or changes:
        write_json(at, {"shipped": hash_file(REPO), "list": hash_file(path),
                        "changes": changes or changes_of(catalogue, read_json(REPO))})
        modops.atomic_replace_bytes(path.with_name(BASE), REPO.read_bytes(), make_parents=True)
def _rebase_local(shipped, local, base_ch, old_shipped=None):
    if isinstance(old_shipped, dict) and isinstance(old_shipped.get("entries"), list): return changes_of(local, old_shipped)
    base_rows, ship_by = (base_ch.get("rows") or {}), {e["name"]: e for e in shipped["entries"]}
    diff = changes_of(local, shipped)
    rows = {k: None for k, v in diff["rows"].items() if v is None}
    for name, row in diff["rows"].items():
        if row is None: continue
        if name in ship_by:
            prev = base_rows.get(name) if isinstance(base_rows.get(name), dict) else {}
            row = {k: v for k, v in row.items() if v is not None or prev.get(k) is None and k in prev}
            if ("fileid" in row and prev.get("was", row.get("fileid")) != ship_by[name].get("fileid")
                    and (row["fileid"] or 0) < (ship_by[name].get("fileid") or 0) and not row.get("pinned")):
                row = {k: v for k, v in row.items() if k not in FILE and k != "was"}
        if row: rows[name] = row
    return {"rows": rows, "top": {**(base_ch.get("top") or {}), **diff["top"]}}
def own_list(path, mo2, s):
    """The list this PC plays: made beside its MO2 on the first run, renewed when the program ships another list."""
    if path.resolve() == REPO and s.get("mo2_root") and mo2.resolve() == Path(s["mo2_root"]).resolve() and (mo2 / "ModOrganizer.exe").is_file():
        path = mo2 / "modops" / REPO.name
        doc = read_json_or(path.with_name(CHANGES)) or {"shipped": None, "changes": {"rows": {}, "top": {}}}
    elif not (doc := read_json_or(path.with_name(CHANGES)) if path.resolve() != REPO else None): return path
    fresh, same = doc["shipped"] != hash_file(REPO) or not path.is_file(), path.is_file() and doc.get("list") == hash_file(path)
    if fresh:
        shipped = read_json(REPO)
        ch = (_rebase_local(shipped, read_json(path), doc["changes"], read_json_or(path.with_name(BASE)))
              if path.is_file() and not same else doc["changes"])
        out = merged(shipped, ch)
        modops.atomic_replace_bytes(path, modops.catalogue_bytes(out), make_parents=True, durable=True)
        remember(path, out, changes_of(out, shipped))
    elif not same: remember(path, read_json(path))  # not same: a rollback put an older list back
    return path
def _last(ctx): return Path(ctx.profile_dir) / ".modops-last-modlist.json"  # what the last run left in MO2: rows, and which of them are not ours
def _listed(ctx): return (read_json_or(at) if (at := getattr(ctx, "catalogue", None)) else None) or {}
def owner_rows(ctx, rows):
    """The mods and separators somebody else put into MO2: on no list, without a mark of ours, and not left there by an earlier run."""
    last, base = read_json_or(_last(ctx)) or {}, lambda n: re.split(r"[\s_-]*v?\d+\.\d", n)[0]
    if not rows or not last and "# Generated by Dragon Break" in profile_text(Path(ctx.profile_dir) / "modlist.txt"): return []
    known = {key(e) for e in _listed(ctx).get("entries", ())}
    known |= {n.casefold() for n in last.get("rows", ()) if n not in last["owner"]}
    bases = () if last else {base(n) for n in known}  # an old version of a listed mod, from before this record existed
    def theirs(n):
        if n.casefold() in known or base(n.casefold()) in bases or n.startswith("ModOps "): return False
        return (at := ctx.mo2 / "mods" / n).is_dir() and not any(at.glob(".modops*"))
    return [r for r in rows if theirs(r[1:].strip())]
def carry(lines, old, own):
    """Puts the owner's rows back, each below the row it stood under, in their own order."""
    floor = 0
    name = lambda row: row[1:].strip().casefold()
    for i, row in ((i, r) for i, r in enumerate(old) if r in own):
        at = {name(l): k for k, l in enumerate(lines, 1)}
        floor = max(floor, next((at[name(o)] for o in reversed(old[:i]) if name(o) in at), 0)) + 1
        lines.insert(floor - 1, row + "\n")
def seal(ctx, done, own=None):
    rows, name = read_modlist_lines(ctx.profile_dir), lambda r: r[1:].strip()
    if not rows or not _last(ctx).with_name(".modops-minimal-profile.json").is_file(): return  # not a profile of ours
    own = owner_rows(ctx, rows) if own is None else own
    write_json(_last(ctx), {"done": done, "rows": {name(r): r[0] for r in rows}, "owner": [*map(name, own)]})
def owner_switches(ctx):
    """Before a run changes anything: a mod of ours the owner switched in MO2 since the last run stays as the owner left it."""
    last, now = read_json_or(_last(ctx)) or {}, {r[1:].strip(): r[0] for r in read_modlist_lines(ctx.profile_dir)}
    cat = _listed(ctx)
    was = last["rows"] if last.get("done") else {}  # a killed run may have left switches of its own
    ours = [e for e in cat.get("entries", ()) if e.get("enabled", True) and e.get("kind") != "generated"]
    off = [e for e in ours if was.get(e["name"]) == "+" and now.get(e["name"]) == "-"]
    back = [e for e in ours if e.get("owner_off") and now.get(e["name"]) == "+"]
    for e in off: e.update(profile_disabled=True, owner_off=True)
    for e in back: del e["profile_disabled"], e["owner_off"]
    if off or back: modops.write_catalogue(ctx.catalogue, cat)
    seal(ctx, False)
def main(argv=None):
    parser, s = argparse.ArgumentParser(description=__doc__), modops.read_local_settings()
    parser.add_argument("--live", type=Path, default=modops.settings_catalog(s))
    parser.add_argument("--mods", type=Path, default=Path(s["mo2_root"]) / "mods" if s.get("mo2_root") else None)
    parser.add_argument("--out", type=Path, default=REPO)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    made, left = export(read_json(args.live), read_json(REPO), read_json(SYNC), args.mods if args.live.resolve() != REPO else None)
    changed = made != read_json(args.out) if args.check else modops.write_catalogue(args.out, made)
    count = collections.Counter(e["kind"] for e in made["entries"] if e.get("enabled") is not False)
    print(json.dumps({"mods": count.total(), **count, "only_here": left, "differs": bool(changed)}, ensure_ascii=False, indent=1))
    return int(bool(changed))
if __name__ == "__main__": sys.exit(main())
