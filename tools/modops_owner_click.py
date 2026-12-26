"""The one page of Nexus files the owner still has to click."""
import collections, html, json, re, time
from pathlib import Path
import modops
from modops_shared import atomic_replace_bytes, hash_file, read_json, read_json_or
OWNER_CLICK_PAGE = "modops-nexus-click.html"
OWNER_CLICK_STATE = ".modops-owner-click-state.json"
PAGE = read_json(Path(__file__).resolve().parents[1] / "config" / "ready-messages.json")["page"]
CARDS = PAGE["zh"]["cards"]  # kind: (heading, purpose when the row names none, what happens without the file)
OPTIONAL_LISTS = ("optional_4k", "reinstalls", "repicks", "renewals", "expansions")
_VERIFIED = {}
_STYLE = '<style>body{font:16px/1.65 system-ui,"Microsoft JhengHei",sans-serif;max-width:960px;margin:1.5em auto;padding:0 1.2em;color:#1f2328;background:#fafbfc}.cards{padding-left:1.6em}.cards li{margin:.7em 0;padding:.6em .8em;border:1px solid #d0d7de;border-radius:8px;background:#fff;overflow-wrap:anywhere}.cards a:link,.cards a:visited{display:inline-block;background:#0b57d0;color:#fff;border-radius:6px;padding:4px 12px;text-decoration:none;font-weight:600}.cards .done a:link,.cards .done a:visited{background:#e6f4ea;color:#3c4043;text-decoration:line-through}.unmark{display:none}.done .unmark{display:inline-block}#dbw-bar{position:sticky;top:0;background:#fafbfc;padding:.4em 0}</style>'  # :visited looks unclicked: browser history from older pages must not fake a click
_CLICK_JS = Path(__file__).resolve().parents[1].joinpath("config", "owner-click.js").read_text(encoding="utf-8")
_COMPAT_KEYS = ("status", "file_check", "patch_check", "needs_pin", "nexus_modid", "file_id", "file_name", "patch_plugins", "patch_files", "patch_for", "trigger_plugin", "url_text", "size_bytes", "file_version", "file_category", "checked_at")
def _exact_id(value): return type(value) is int and value > 0
def _file_url(modid, fileid): return modops.nexus_link({"modid": modid, "fileid": fileid})
def _esc(value): return html.escape(str(value), quote=True)
def _text(value): return html.escape(html.unescape(str(value)), quote=False)  # Nexus names arrive entity-encoded (CC&#39;s)
def _meta(e):
    size = next((v for k in ("size_bytes", "archive_size_bytes") if _exact_id(v := e.get(k))), None)
    return {"kind": e.get("kind") if e.get("kind") in CARDS else None, "size_bytes": size, "version": e.get("file_version") or e.get("version"), **{k: e.get(k) for k in ("purpose", "purpose_zh", "why", "replaces")}, "gain": e.get("gain") or 0}
def _a(url, text): return f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{_esc(text)}</a>'
def _cache_index_map(roots):
    found = collections.defaultdict(list)
    for root in map(Path, roots):
        if not root.is_dir(): continue
        for fn, row in modops.cache_index(root).items():
            if isinstance(fn, str) and isinstance(row, dict) and row.get("kind") == "nexus":
                try: found[(int(row["modid"]), int(row["fileid"]))].append((root / Path(fn).name, row))
                except (KeyError, TypeError, ValueError): continue
    return found
def _verified_in_cache(index, key):
    for path, row in index.get(key, ()):
        try:
            if not path.is_file(): continue
            info = path.stat()
            if info.st_size != row.get("size"): continue
            stamp = (str(path), info.st_size, info.st_mtime_ns, row.get("sha256"), row.get("md5"))
            if stamp not in _VERIFIED: _VERIFIED[stamp] = hash_file(path) == row.get("sha256") and modops.md5(path) == row.get("md5")
            if _VERIFIED[stamp]: return path
        except OSError: continue
    return None
def compat_download_ok(item):
    return isinstance(item, dict) and (item.get("enabled") is not False and item.get("profile_disabled") is not True and item.get("status") == "PENDING_OWNER_CLICK" and item.get("file_check") == "MATCH" and item.get("patch_check") != "MISMATCH" and not item.get("needs_pin") and _exact_id(item.get("file_id")) and _exact_id(item.get("nexus_modid")))
def owner_click_plan(*, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k")):
    """One card per file in its most urgent group; a file that arrived or sits verified in the cache needs none."""
    cards, url_only, pins = {}, {}, {}
    for pin in needs_fomod_pin:
        if not (_exact_id(pin.get("modid")) and _exact_id(pin.get("fileid"))): raise ValueError("needs_fomod_pin row lacks exact modid/fileid")
        pins[pin["modid"], pin["fileid"]] = {"modid": pin["modid"], "name": str(pin.get("name") or "")}
    def wanted(rows): return [e for e in rows or () if isinstance(e, dict) and e.get("enabled") is not False and e.get("profile_disabled") is not True]
    def take(group, e, mid, fid, name, patch_for):
        if not _exact_id(mid): raise ValueError(f"{group} download lacks modid: {name}")
        if not _exact_id(fid): return url_only.update({(mid, name): {"name": name, "modid": mid}})
        if group == "compat" and (mid, fid) in pins: return None
        meta, file = _meta(e), str(e.get("archive") or e.get("file_name") or "")
        row = cards.setdefault((mid, fid), {"modid": mid, "fileid": fid, "mod_name": name, "file_name": file, "url": _file_url(mid, fid), "group": group, "patch_for": [], "entry": e, "meta": meta})
        row.update(file_name=row["file_name"] or file, patch_for=list(dict.fromkeys([*row["patch_for"], *([patch_for] if isinstance(patch_for, str) else patch_for or ())])), meta={**meta, **{k: v for k, v in row["meta"].items() if v}})
    for e in wanted(required):
        if e.get("kind", "nexus") == "nexus": take("required", e, e.get("modid"), e.get("fileid"), str(e.get("name") or ""), e.get("patch_for"))
    for e in wanted(compat_candidates):
        if e.get("status") in ("PENDING_OWNER_CLICK", "NEEDS_FILE", "MASTERLIST_URL_ONLY") and _exact_id(e.get("nexus_modid")):
            lbl = (e.get("patch_plugins") or ([e["file_name"]] if e.get("file_name") else []) or [Path(p).name for p in e.get("patch_files") or ()] or [e.get("trigger_plugin") or ""])[0]
            take("compat", e, e["nexus_modid"], e["file_id"] if compat_download_ok(e) else None, str(lbl), e.get("patch_for"))
    for e in wanted(optional_4k): take("4k", e, e.get("modid"), e.get("fileid"), str(e.get("name") or ""), e.get("patch_for"))
    index, done = _cache_index_map(cache_roots), {(int(a), int(b)) for a, b in arrived}
    open_ = [r for k, r in cards.items() if k not in done and not (r["group"] in cache_groups and _verified_in_cache(index, k))]
    open_.sort(key=lambda r: (-(r["meta"].get("gain") or 0), int(r["entry"].get("priority") or 0), r["mod_name"].casefold(), r["fileid"]))
    by_name = lambda rows: sorted(rows.values(), key=lambda r: (r["name"].casefold(), r["modid"]))
    return {"groups": {g: [r for r in open_ if r["group"] == g] for g in ("required", "compat", "4k")}, "url_only": by_name(url_only), "needs_fomod_pin": by_name(pins), "overall": {"total": sum(r["group"] == "required" for r in cards.values())}}
def _mb(size): return f"{size / 2**30:,.1f} GB" if size >= 2**30 else f"{size / 2**20:,.1f} MB"
def _names(t, names): return t["comma"].join(t["name"].format(_text(n)) for n in names[:3]) + (t["more"].format(len(names)) if len(names) > 3 else "")
def _card(t, row):
    g, meta, entry, pairs = row["group"], row["meta"], row.get("entry") or {}, row["patch_for"]
    kind, zh = meta.get("kind") or "optional" if g == "4k" else g, t is PAGE["zh"]
    reason = meta.get("purpose") if zh or str(meta.get("purpose")).isascii() else None
    does = reason or meta.get("replaces") and t["replaces"].format(t["name"].format(meta["replaces"])) or meta.get("purpose_zh" if zh else "why")
    why = [t["match"].format(t["and"].join(t["name"].format(_text(p)) for p in pairs[:3]))] if len(pairs) > 1 else [t["patch"].format(_names(t, pairs))] if pairs else [_text(does)] if does else []
    if entry.get("needed_by"): why.append(t["needed"].format(_names(t, entry["needed_by"])))
    size, attr = meta.get("size_bytes"), f' data-kind="{kind}"' if g == "4k" and kind != "optional" else ""
    file = t["file"].format(_text(row["file_name"] or row["mod_name"]), _text(meta.get("version") or t["no_version"]), t["size"].format(_mb(size)) if size else t["no_size"])
    return (f'<li data-group="{g}"{attr}>{_a(row["url"], t["get"].format(html.unescape(str(row["mod_name"]))))} <button class="unmark" type="button">{t["unmark"]}</button>'
            f'<div>{file}</div><div>{t["purpose"].format(t["semi"].join(why) or t["cards"][kind][1])}</div><div>{t["without"].format(t["cards"][kind][2])}</div></li>')
def _total(t, rows):
    sizes = [r["meta"].get("size_bytes") for r in rows]
    return t["files"].format(len(rows)) + (t["sum"].format(_mb(sum(filter(None, sizes)))) if any(sizes) else "") + (t["unknown"].format(n) if (n := sizes.count(None)) else "")
def render_owner_download_html(plan, lang="zh"):
    t, groups, pins = PAGE[lang], plan["groups"], {r["modid"] for r in plan["needs_fomod_pin"]}
    todo, optional, card = groups["required"] + groups["compat"], groups["4k"], lambda row: _card(t, row)
    out = ['<!doctype html>', f'<html lang="{t["html"]}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">', '<meta http-equiv="refresh" content="30">' * (max(plan["overall"]["total"], len(todo)) > 25), f'<title>{t["title"]}</title>', _STYLE, f'<h1>{t["title"]}</h1>',
           f'<p>{t["todo"].format(_total(t, todo)) if todo else t["nothing"]}{t["optional"].format(_total(t, optional)) if optional else ""}{t["time"].format(time.strftime("%m/%d %H:%M"))}</p>']
    if todo or optional:
        out.append(f'<p>{t["steps"]}</p>')
        out.append(f'<div id="dbw-bar"><span id="dbw-prog" role="status" data-text="{t["clicked"]}"></span> <input id="dbw-q" type="search" placeholder="{t["search"]}..." aria-label="{t["search"]}"> <label><input id="dbw-hide" type="checkbox"> {t["hide"]}</label> <button id="dbw-reset" type="button">{t["reset"]}</button></div>')
    for key in ("required", "compat"):
        if groups[key]: out += [f"<h2>{t['groups'][key]}</h2>", '<ol class="cards">', *map(card, groups[key]), "</ol>"]
    if optional: out.append(f"<h2>{t['groups']['4k']}</h2>")
    for head in dict.fromkeys(t["cards"][r["meta"].get("kind") or "optional"][0] for r in optional):  # the most valuable card decides which heading comes first
        if rows := [r for r in optional if t["cards"][r["meta"].get("kind") or "optional"][0] == head]: out += [f"<h3>{t['heading'].format(head, _total(t, rows))}</h3>", '<ol class="cards">', *map(card, rows), "</ol>"]
    wait = [t["options"].format(_names(t, [r["name"]])) for r in plan["needs_fomod_pin"]] + [t["no_file"].format(_names(t, [r["name"]])) for r in plan["url_only"] if r["modid"] not in pins]
    if wait: out += [f"<h2>{t['wait']}</h2>", "<ul>", *(f"<li>{w}</li>" for w in wait), "</ul>"]
    out.append((f'<script id="dbw-click">{_CLICK_JS}</script>\n' if todo or optional else "") + '</html>')
    return "\n".join(filter(None, out)) + "\n"
def write_owner_page(page, *, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=("required", "compat", "4k"), lang="zh"):
    page = Path(page)
    plan = owner_click_plan(required=required, optional_4k=optional_4k, compat_candidates=compat_candidates, needs_fomod_pin=needs_fomod_pin, cache_roots=cache_roots, arrived=arrived, cache_groups=cache_groups)
    atomic_replace_bytes(page, render_owner_download_html(plan, lang).encode("utf-8"), make_parents=True)
    plan["target"], plan["page"] = str(page.parent), str(page)
    if page.name == OWNER_CLICK_PAGE:  # the state file is the record; the page only shows it
        save_state(page.parent, required=[{"name": r["mod_name"], "kind": "nexus", "modid": r["modid"], "fileid": r["fileid"], "archive": r["file_name"], "patch_for": r["patch_for"], **{k: v for k, v in r["meta"].items() if v and k in ("size_bytes", "version")}} for r in plan["groups"]["required"]])
    return plan
def load_state(downloads):  # a locked file is not an empty one
    try: data = modops._retry_locked(lambda: read_json(Path(downloads) / OWNER_CLICK_STATE))
    except (FileNotFoundError, ValueError): return {}
    return data if isinstance(data, dict) else {}
def save_state(downloads, **changes):
    changes = {k: [{ck: i.get(ck) for ck in _COMPAT_KEYS} for i in v if isinstance(i, dict) and i.get("enabled") is not False and i.get("profile_disabled") is not True] if k == "compat_candidates" else v for k, v in changes.items() if v is not None}
    try:
        state = {**load_state(downloads), **changes}
        state.pop("tier_expansions", None)
        atomic_replace_bytes(Path(downloads) / OWNER_CLICK_STATE, (json.dumps(state, indent=1, sort_keys=True) + "\n").encode("utf-8"), make_parents=True)
    except OSError: return changes
    return state
def save_optional(downloads, group, rows):  # GitHub-only rows need no click
    kind = "optional" if group == "optional_4k" else group.removesuffix("s")
    return save_state(downloads, **{group: [{"kind": kind, **r} for r in rows if _exact_id(r.get("modid"))]})
def _installed_files(ctx):  # (modid, fileid) of enabled mods: MO2's meta.ini first, else our receipt
    from modops_vfs_engine import ordered_mods
    found, mods = set(), Path(ctx.mo2) / "mods"
    for name in ordered_mods(ctx.profile_dir):
        try: ini = (mods / name / "meta.ini").read_text(encoding="utf-8-sig", errors="replace")
        except OSError: ini = ""
        ids = {**(read_json_or(mods / name / ".modops-install.json", {}) or {}), **{k.lower(): int(v) for k, v in re.findall(r'(?im)^(?:1\\)?(modid|fileid)[ \t]*=[ \t]*"?(\d+)', ini)[::-1] if int(v)}}
        if type(mid := ids.get("modid")) is int and mid > 0 and type(fid := ids.get("fileid")) is int and fid > 0: found.add((mid, fid))
    return found
def _wanted(ctx, rows):  # the catalogue decides what is still wanted, how big it is and who needs it
    cat = [e for e in (read_json_or(getattr(ctx, "catalogue", None) or "", {}) or {}).get("entries", ()) if isinstance(e, dict)]
    on, users = [e for e in cat if e.get("enabled", True) and not e.get("keep_disabled") and not e.get("profile_disabled")], collections.defaultdict(list)
    for e in on:
        for name in e.get("requires") or (): users[str(name).casefold()].append(e["name"])
    known, ids = {(e.get("modid"), e.get("fileid")): e for e in on}, {e.get("modid") for e in on}
    for e in on: ids |= {(e.get("modid"), v.get("fileid") if isinstance(v, dict) else v) for v in (e.get("fileid"), *(e.get("variants") or {}).values())}  # a remembered card needs its exact file; this run's own list may be ahead of the catalogue
    sizes = (read_json_or(Path(getattr(ctx, "mo2", None) or "") / "modops" / "renewal-scan-state.json", {}) or {}).get("sizes", {})
    return [{"size_bytes": sizes.get(f"{r.get('modid')}:{r.get('fileid')}"), **known.get((r.get("modid"), r.get("fileid")), {}), **{k: v for k, v in r.items() if v}, "needed_by": users[str(r.get("name")).casefold()]} for r in rows if not cat or r.get("kind", "nexus") != "nexus" or ((r.get("modid"), r["fileid"]) if r.get("pending") and r.get("fileid") else r.get("modid")) in ids]
def write_page_with_state(ctx, required, *, arrived=(), optional=None, compat=None, pins=None):
    state = save_state(downloads := Path(ctx.downloads), optional_4k=None if optional is None else list(optional), compat_candidates=compat, needs_fomod_pin=pins)
    roots = [p for p in (getattr(ctx, "download_cache", None), downloads) if p]
    extra, patches = [e for k in OPTIONAL_LISTS for e in state.get(k) or () if isinstance(e, dict)], list(state.get("compat_candidates") or ())
    cat_doc = read_json_or(getattr(ctx, "catalogue", None) or "", {}) or {}
    cat_rows = [e for e in cat_doc.get("entries", ()) if isinstance(e, dict)]
    if cat_rows:
        cur_size = getattr(ctx, "size", None)
        if not isinstance(cur_size, int):
            try: cur_size = __import__("modops_size").selected_size(ctx, cat_doc)
            except Exception: cur_size = None
        def _active_at_size(e):
            if not e.get("enabled", True) or e.get("keep_disabled") or e.get("profile_disabled"): return False
            return not (isinstance(cur_size, int) and isinstance(e.get("tier"), int) and e["tier"] > cur_size)
        on_rows = [e for e in cat_rows if _active_at_size(e)]
        on_mids = {e.get("modid") for e in on_rows if _exact_id(e.get("modid"))}
        on_names = {str(e.get("name") or "").casefold() for e in on_rows}
        off_rows = [e for e in cat_rows if not _active_at_size(e)]
        off_mids = {e.get("modid") for e in off_rows if _exact_id(e.get("modid"))} - on_mids
        off_pairs = {(e.get("modid"), e.get("fileid")) for e in off_rows if _exact_id(e.get("modid")) and _exact_id(e.get("fileid"))}
        off_names = {str(e.get("name") or "").casefold() for e in off_rows} - on_names
        import modops_sources as _src
        blocked = _src.blocked_fn()
        def _keep_extra(e):
            if _src._NON_MOD.search(str(e.get("name") or "")) or blocked(e): return False
            mid, fid = e.get("modid"), e.get("fileid")
            if mid in off_mids or (mid, fid) in off_pairs: return False
            if e.get("old_fileid") and (mid, e.get("old_fileid")) in off_pairs: return False
            if e.get("kind") == "renewal" and str(e.get("replaces") or "").casefold() in off_names: return False
            return True
        extra = [e for e in extra if _keep_extra(e)]
        def _keep_patch(c):
            mid = c.get("nexus_modid")
            if mid in off_mids or blocked({"modid": mid, "name": str(c.get("file_name") or "")}): return False
            if c.get("status") == "MASTERLIST_URL_ONLY" and mid in on_mids and not c.get("patch_plugins") and not c.get("patch_files"): return False
            return True
        patches = [c for c in patches if _keep_patch(c)]
    inst_have = _installed_files(ctx) if (extra or patches) and getattr(ctx, "mo2", None) and getattr(ctx, "profile_dir", None) else set()
    cached = read_json_or(downloads / ".modops-nexus-cache.json", {}) or {}  # files already on disk are used, never asked for again
    disk_have = {(int(m["modId"]), int(m["fileId"])) for k, r in cached.items() if isinstance(r, dict) and r.get("matches") and Path(k.rsplit("|", 2)[0]).is_file() for m in r["matches"]}
    have = inst_have | disk_have
    extra = [e for e in extra if ((e.get("modid"), e.get("fileid")) not in disk_have if e.get("kind") == "reinstall" else (e.get("modid"), e.get("fileid")) not in have)]
    patches = [c for c in patches if (c.get("nexus_modid"), c.get("file_id")) not in have]
    try: write_owner_page(page := downloads / OWNER_CLICK_PAGE, required=_wanted(ctx, required), optional_4k=extra, compat_candidates=patches, needs_fomod_pin=state.get("needs_fomod_pin") or (), cache_roots=roots, arrived=set(arrived), cache_groups=("compat", "4k"), lang=getattr(ctx, "lang", "zh"))
    except ValueError as exc: raise modops.ModopsError(str(exc)) from exc
    for old in (p for d in (downloads, Path(getattr(ctx, "mo2", None) or downloads) / "modops") for ext in ("html", "json") for p in d.glob(f"modops-nexus-*.{ext}") if p != page):
        try: old.unlink()  # one current page: older lists only mislead
        except OSError: continue
    return page
def arrived(ctx, want=()):  # {(modid, fileid): path} of wanted pages' files; a browser leaves no .meta, so Nexus names each one by MD5
    if not getattr(ctx, "downloads", None): return {}
    want = {m for m in (*want, *(r.get("modid") for k in OPTIONAL_LISTS for r in load_state(ctx.downloads).get(k) or ())) if type(m) is int}
    cache, found = read_json_or(path := Path(ctx.downloads) / ".modops-nexus-cache.json", {}) or {}, {}
    for f in modops._nexus_watch_files(ctx) if want else ():
        if f.is_file() and modops._archive_ext(f) and want & {int(n) for n in re.findall(r"\d+", f.stem)}:
            st = f.stat()
            row = cache.setdefault(f"{f}|{st.st_size}|{st.st_mtime_ns}", {"md5": None, "matches": None})
            found[f], row["md5"] = row, row["md5"] or modops.md5(f)
    new = sorted({r["md5"] for r in found.values() if r.get("matches") is None or not r["matches"] and time.time() - r.get("checked", 0) > 3600})  # Nexus may learn a new file later
    for i in range(0, len(new), 12):
        try: hits = modops.nexus_hash_batch(new[i:i + 12])
        except modops.ModopsError as exc:
            import modops_nexus_api as nx
            if "rate limited" in str(exc).casefold() and (sec := nx.read_credential()) is not None:
                with sec:
                    br = nx.Breaker(cap=max(nx.MAX_KEYED_CALLS, len(new) + 10))
                    mc = nx.MetaCache(Path(ctx.mo2) / "modops" / "nexus-meta.json" if getattr(ctx, "mo2", None) else None)
                    for d in new[i:]:
                        if not br.allow(): break
                        try: rows = nx.md5_search(d, secret=sec, breaker=br, cache=mc)
                        except nx.NexusApiError: break
                        for r in found.values():
                            if r["md5"] == d: r.update({"matches": rows, "checked": time.time()})
            break
        for r in found.values(): r.update({"matches": hits[r["md5"]], "checked": time.time()} if r["md5"] in hits else {})
    if new: modops.write_json(path, cache)
    return {(int(m["modId"]), int(m["fileId"])): f for f, r in found.items() for m in r.get("matches") or ()}
def publish_optional(ctx, group, rows, output=None, save=True):  # on the one owner page; an explicit output gets its own copy
    from modops_add import pending_nexus_click_entries
    kind = "optional" if group == "optional_4k" else group.removesuffix("s")
    for r in rows if save else ():
        if not r.get("modid"): print(f"[plan] GitHub release to check by hand: {r.get('name')} {r.get('url')}")
    if save: save_optional(ctx.downloads, group, rows)
    if output: return write_owner_page(output, optional_4k=[{**r, "kind": kind} for r in rows if r.get("modid")], lang=getattr(ctx, "lang", "zh"))["page"]
    return str(write_page_with_state(ctx, pending_nexus_click_entries(Path(ctx.downloads) / OWNER_CLICK_PAGE))) if save else None
