"""The mod list in two files: config/modlist-catalog.json ships with the program, modlist-changes.json beside MO2's list holds what this PC changed.
Run it to write the shipped list from the list this PC plays; --check fails when both differ."""
import argparse, collections, json, os, sys
from pathlib import Path
import modops
from modops_shared import (
    hash_file, is_dict, profile_text, read_json, read_json_or, read_modlist_lines, write_json, ga, gmap, gseq, is_list, text_of, pf, load_consts, gnum,
    gt, mp, scf, g2,
)
from modops_size import size_policy, smoke_names
load_consts(globals(), "catalog_c")
REPO, SYNC, CHANGES, BASE = (
    modops.ROOT / 'config/modlist-catalog.json',
    modops.ROOT / 'config/catalog-sync.json',
    "modlist-changes.json",
    ".modops-shipped-base.json",
)
ON = FILE + """name enabled nexus_alias_modids plugins plugins_unscanned disabled_plugins archive_plugin_inventory light category purpose_zh why cht tier priority
requires patch_for dependencies after before auto_requirement_of game_files variants fomod_choice_fileid install_transform exclude_files required_files reinstall
runtime_incompatible_dlls supported_runtimes min_runtime max_runtime protected_framework generated_output generation_policy profile_disabled""".split()
def key(row): return row["name"].casefold()
def links(row): return [n.casefold() for k in _QT3 for n in gseq(row, k)]
def in_order(rows): return sorted(rows, key=lambda e: (e.get("enabled") is False, gnum(e, "priority"), key(e)))
def note(text): return " ".join(s for s in _QR100.split(TICKET.sub("", text_of(text))) if not PRIVATE.search(s))
def game_files(folder, off=()):
    found = [p for p in folder.glob("*.es[mpl]") if p.name not in off]
    needs = [{m.casefold() for m in modops.plugin_masters(p) if _QR101.match(m)} for p in found]
    return sorted(set.intersection(*needs)) if needs else []
def levels(rows, first, votes, base=1000, unit=500):
    by, order = {key(r): r for r in rows}, {}
    def place(r):
        if key(r) in order: return
        order[key(r)] = None
        for n in links(r): place(by[n])
        order[key(r)] = order.pop(key(r))
    for r in sorted(rows, key=lambda r: (key(r) not in first, r["kind"] == "nexus", -votes.get(str(r.get("modid")), 0), key(r))): place(r)
    return {name: max(base, -(-(i + 1) // unit) * unit) for i, name in enumerate(order)}
def export(live, repo, sync, mods=None):
    before, on, off, left = {e["name"]: e for e in repo["entries"]}, [], [], {}
    for e in live["entries"]:
        name = e["name"]
        if e.get("enabled") is False or name in sync["gone"]:
            why = (sync["gone"].get(name), *(note(e.get(k)) for k in _QT2), "Not part of this list.")
            by = [n for n in gseq(e, "superseded_by") if not n.startswith("evicted-")]
            e = {**e, "enabled": False, "exclude_reason": next(filter(None, why)), "superseded_by": by}
            off.append({k: e[k] for k in OFF if e.get(k) not in (None, [])})
            continue
        if e.get("owner_off"): e = {k: v for k, v in e.items() if k != "profile_disabled"}  # this PC's choice, not the list's
        e = {**e, "why": note(e.get("why")), "kind": "generated" if e.get("generated_output") and e["kind"] == "local" else e["kind"], **sync["obtain"].get(name, {})}
        if e["kind"] in _QT1:
            left[name] = e["kind"]
            continue
        known = g2(before, name, "game_files")
        here = mods and e["kind"] != "generated" and (mods / name).is_dir()
        e["game_files"] = game_files(mods / name, gseq(e, "disabled_plugins")) if here else known
        on.append({k: e[k] for k in ON if e.get(k) not in (None, "", {}) and (e[k] != [] or k in _QT0)})
    names = {key(e) for e in on}
    if lost := sorted({f"{e['name']} needs {n}" for e in on for n in links(e) if n not in names}): raise SystemExit("no source for a required mod: " + "; ".join(lost))
    first = {key(e) for e in on if e["kind"] == "generated" or e.get("modid") in sync["tools"]} | {key(b) for b in repo["stability_baseline"]} | smoke_names()
    level = levels(on, first, sync["votes"])
    for e in on: e["tier"] = level[key(e)]
    scale = {k: v for k, v in repo["scale"].items() if k != "tier_status"}  # tested levels: tier-expansion.json, written from receipts
    size_policy({"scale": scale})
    return {k: scale if k == "scale" else in_order(on + off) if k == "entries" else (repo if k in OURS else live).get(k, repo[k]) for k in repo}, left
_FILE_SIG = ("fileid", "sha256", "archive", "fomod_inputs")
_FILE_ALL = tuple(dict.fromkeys((*FILE, "fomod_inputs")))
def _fsig(row): return tuple(row.get(k) for k in _FILE_SIG)
def _seq_enabled(entries, other):
    return [key(e) for e in in_order(entries) if e.get("enabled") is not False and other.get(key(e), {}).get("enabled") is not False and key(e) in other]
def changes_of(mine, shipped):
    base, mine_by, rows, last = {key(e): e for e in shipped["entries"]}, {key(e): e for e in mine["entries"]}, {}, None
    moved = _seq_enabled(mine["entries"], base) != _seq_enabled(shipped["entries"], mine_by)
    for e in in_order(mine["entries"]):
        was = base.pop(key(e), None)
        row = {
            k: v for k, v in e.items()
            if v != (was or {}).get(k) and (k != "name" or not was) and (k != "priority" or moved and was)
        } | {k: None for k in (was or {}).keys() - e.keys() - {"priority", "name"}}
        if was is None: row["follows"] = last
        elif "fileid" in row: row["was"] = was.get("fileid")
        if row: rows[e["name"]] = row
        last = e["name"]
    return {
        "rows": rows | {e["name"]: None for e in base.values()},
        "top": {k: v for k, v in mine.items() if k not in (*OURS, "entries") and k in shipped and v != shipped[k]},
    }
def merged(shipped, changes):
    own_cf = {k.casefold(): (k, v) for k, v in changes["rows"].items()}
    out = []
    for e in in_order(shipped["entries"]):
        _, row = own_cf.pop(key(e), (None, {}))
        if row is None: continue
        pinned = bool(row.get("pinned") or row.get("user_pinned_fileid") or row.get("_keep_file"))
        newer = "fileid" in row and row.get("was") != e.get("fileid") and (row["fileid"] or 0) <= (gnum(e, "fileid")) and not pinned
        merged_row = {**e, **{k: v for k, v in row.items() if not (newer and k in _FILE_ALL)}}
        out.append({k: v for k, v in merged_row.items() if v is not None and k not in ("was", "_keep_file")})
    out = in_order(out)
    for name, row in own_cf.values():
        if row and (row.get("name") or "").casefold() == name.casefold():  # else: a change to a mod that is no longer shipped
            at = next((i for i, e in enumerate(out, 1) if key(e) == row["follows"].casefold()), len(out)) if row.get("follows") else 0
            out.insert(at, {k: v for k, v in row.items() if v is not None and k not in ("follows", "_keep_file", "was")})
    return {**shipped, **changes["top"], "entries": [{**e, "priority": i} for i, e in enumerate(out)]}
def remember(path, catalogue, changes=None):
    if (at := path.with_name(CHANGES)).is_file() or changes:
        write_json(at, {"shipped": hash_file(REPO), "list": hash_file(path),
                        "changes": changes or changes_of(catalogue, read_json(REPO))})
        modops.atomic_replace_bytes(path.with_name(BASE), REPO.read_bytes(), make_parents=True)
def _rebase_local(shipped, local, base_ch, old_shipped=None):
    ship_by, local_by = {key(e): e for e in shipped["entries"]}, {key(e): e for e in local["entries"]}
    has_base = is_dict(old_shipped) and is_list(old_shipped.get("entries"))
    base_by = {key(e): e for e in old_shipped["entries"]} if has_base else {}
    base_rows = {} if has_base else {k.casefold(): v for k, v in gmap(base_ch, "rows").items()}
    diff = changes_of(local, old_shipped if has_base else shipped)
    rows = {k: (dict(v) if is_dict(v) else None) for k, v in diff["rows"].items()}
    r_cf, warnings = {k.casefold(): k for k in rows}, []
    fdict = lambda e: dict(zip(_FILE_SIG, _fsig(e))) if e else None
    moved_sh = _seq_enabled(local["entries"], ship_by) != _seq_enabled(shipped["entries"], local_by)
    for k, rk in list(r_cf.items()):
        if has_base and k in base_by and k not in ship_by: rows.pop(rk, None)
    for k, loc_e in local_by.items():
        if k not in ship_by: continue
        ship_e, base_e, rk = ship_by[k], base_by.get(k), r_cf.get(k, loc_e["name"])
        row = rows.get(rk) if is_dict(rows.get(rk)) else {}
        if has_base and base_e is None:
            row = {
                fk: fv for fk, fv in loc_e.items()
                if fk != "name" and fv != ship_e.get(fk) and (fk != "priority" or moved_sh)
            } | {fk: None for fk in ship_e.keys() - loc_e.keys() - {"priority", "name"} - set(_FILE_ALL)}
        else: row.pop("name", None)
        prev = None if has_base else (base_rows.get(k) if is_dict(base_rows.get(k)) else None)
        if not has_base: row = {fk: fv for fk, fv in row.items() if fv is not None or (prev is not None and prev.get(fk) is None and fk in prev)}
        pinned = any(d and (d.get("user_pinned_fileid") or d.get("pinned")) for d in (loc_e, prev))
        has_pf = bool(prev and any(fk in prev for fk in _FILE_ALL))
        if has_base:
            unedited, ship_same = base_e is not None and _fsig(loc_e) == _fsig(base_e), base_e is not None and _fsig(ship_e) == _fsig(base_e)
        else:
            unedited = not has_pf and "fileid" in row and (gnum(loc_e, "fileid")) < gnum(ship_e, "fileid")
            old_fid = prev["was"] if (prev and "was" in prev) else (ship_e.get("fileid") if not (prev and "fileid" in prev) else None)
            ship_same = (
                (not has_pf and not unedited)
                or (has_pf and old_fid == ship_e.get("fileid")
                    and all(loc_e.get(fk) == ship_e.get(fk) for fk in _FILE_SIG if fk not in prev))
            )
        fsnap = lambda: {**row, **{fk: loc_e.get(fk) for fk in _FILE_ALL if fk in loc_e or fk in ship_e}}
        if (unedited and not pinned) or _fsig(loc_e) == _fsig(ship_e):
            row = {fk: fv for fk, fv in row.items() if fk not in _FILE_ALL and fk not in ("was", "_keep_file", "follows")}
        elif ship_same: row.pop("follows", None)
        elif unedited and pinned:
            row = fsnap()
            row.pop("follows", None)
        else:
            row = {**fsnap(), "_keep_file": True}
            row.pop("follows", None)
            warnings.append({"kind": "rebase_conflict", "name": loc_e["name"], "local": fdict(loc_e), "shipped": fdict(ship_e), "base": fdict(base_e)})
        if row: rows[rk] = row
        else: rows.pop(rk, None)
    return {"rows": rows, "top": diff["top"] if has_base else {**gmap(base_ch, "top"), **diff["top"]}, **({"warnings": warnings} if warnings else {})}
def own_list(path, mo2, s):
    same_mo2 = s.get("mo2_root") and os.path.normcase(os.path.abspath(mo2)) == os.path.normcase(os.path.abspath(s["mo2_root"]))
    if path.resolve() == REPO and same_mo2 and (mo2 / "ModOrganizer.exe").is_file():
        path = mo2 / "modops" / REPO.name
        doc = read_json_or(path.with_name(CHANGES)) or {"shipped": None, "changes": {"rows": {}, "top": {}}}
    elif not (doc := read_json_or(path.with_name(CHANGES)) if path.resolve() != REPO else None): return path
    fresh = doc["shipped"] != hash_file(REPO) or not path.is_file()
    same = path.is_file() and doc.get("list") == hash_file(path)
    if fresh:
        shipped = read_json(REPO)
        ch = (_rebase_local(shipped, read_json(path), doc["changes"], read_json_or(path.with_name(BASE)))
              if path.is_file() and not same else doc["changes"])
        out = merged(shipped, ch)
        modops.atomic_replace_bytes(path, modops.catalogue_bytes(out), make_parents=True, durable=True)
        remember(path, out, changes_of(out, shipped))
    elif not same: remember(path, read_json(path))  # not same: a rollback put an older list back
    return path
def _last(ctx): return pf(ctx, ".modops-last-modlist.json")  # what the last run left in MO2: rows, and which of them are not ours
def _listed(ctx): return (read_json_or(at) if (at := ga(ctx, "catalogue")) else None) or {}
def owner_rows(ctx, rows):
    last, base = read_json_or(_last(ctx)) or {}, lambda n: _QR102.split(n)[0]
    if not rows or not last and "# Generated by Dragon Break" in profile_text(pf(ctx, "modlist.txt")): return []
    known = {key(e) for e in gt(_listed(ctx), "entries")}
    known |= {n.casefold() for n in gt(last, "rows") if n not in last["owner"]}
    bases = () if last else {base(n) for n in known}  # an old version of a listed mod, from before this record existed
    def theirs(n):
        if n.casefold() in known or base(n.casefold()) in bases or n.startswith("ModOps "): return False
        return (at := mp(ctx, n)).is_dir() and not any(at.glob(".modops*"))
    return [r for r in rows if theirs(r[1:].strip())]
def carry(lines, old, own):
    floor = 0
    name = lambda row: scf(row[1:])
    for i, row in ((i, r) for i, r in enumerate(old) if r in own):
        at = {name(l): k for k, l in enumerate(lines, 1)}
        floor = max(floor, next((at[name(o)] for o in reversed(old[:i]) if name(o) in at), 0)) + 1
        lines.insert(floor - 1, row + "\n")
def seal(ctx, done, own=None):
    rows = read_modlist_lines(ctx.profile_dir)
    name = lambda r: r[1:].strip()
    if not rows or not _last(ctx).with_name(".modops-minimal-profile.json").is_file(): return  # not a profile of ours
    own = owner_rows(ctx, rows) if own is None else own
    write_json(_last(ctx), {"done": done, "rows": {name(r): r[0] for r in rows}, "owner": [*map(name, own)]})
def owner_switches(ctx):
    last = read_json_or(_last(ctx)) or {}
    now = {r[1:].strip(): r[0] for r in read_modlist_lines(ctx.profile_dir)}
    cat = _listed(ctx)
    was = last["rows"] if last.get("done") else {}  # a killed run may have left switches of its own
    ours = [e for e in gt(cat, "entries") if e.get("enabled", True) and e.get("kind") != "generated"]
    off = [e for e in ours if was.get(e["name"]) == "+" and now.get(e["name"]) == "-"]
    back = [e for e in ours if e.get("owner_off") and now.get(e["name"]) == "+"]
    for e in off: e.update(profile_disabled=True, owner_off=True)
    for e in back: del e["profile_disabled"], e["owner_off"]
    if off or back: modops.write_catalogue(ctx.catalogue, cat)
    seal(ctx, False)
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    s = modops.read_local_settings()
    parser.add_argument("--live", type=Path, default=modops.settings_catalog(s))
    parser.add_argument("--mods", type=Path, default=Path(s["mo2_root"], "mods") if s.get("mo2_root") else None)
    parser.add_argument("--out", type=Path, default=REPO)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    made, left = export(read_json(args.live), read_json(REPO), read_json(SYNC), args.mods if args.live.resolve() != REPO else None)
    changed = made != read_json(args.out) if args.check else modops.write_catalogue(args.out, made)
    count = collections.Counter(e["kind"] for e in made["entries"] if e.get("enabled") is not False)
    print(json.dumps({"mods": count.total(), **count, "only_here": left, "differs": bool(changed)}, ensure_ascii=False, indent=1))
    return int(bool(changed))
if __name__ == "__main__": sys.exit(main())
