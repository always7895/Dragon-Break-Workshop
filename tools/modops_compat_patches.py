"""Compatibility patch report from the pinned LOOT masterlist (T12c-1)."""
import os, re, struct, time, zlib
from pathlib import Path
import modops_bashtags as B
from modops_bashtags import UNKNOWN
from modops_conflicts import is_master_plugin
from modops_vfs_engine import _tes4, ordered_mods
from modops_shared import _unverified, active_plugins_list, pmap, read_json_or, scan_tree, sha256_bytes, write_json
SCHEMA, REPORT_NAME, NEXUS_MOD_URL = 1, "modops-compat-patches.json", "https://www.nexusmods.com/skyrimspecialedition/mods/{}"
_OBSOLETE = re.compile(r"^\s*(obsolete|delete\b|remove\b)|no longer (needed|required|necessary)|already included|is (now )?obsolete|can (now )?be (deleted|removed)|not (needed|required) (any ?more|with)|this patch is outdated", re.I)
_INCOMPATIBLE, _PATCHISH, _SKIP_TEXT, _EXE_SUFFIX = re.compile(r"incompatib|has compatibility issues with", re.I), re.compile(r"patch|compatib", re.I), ("It is recommended that you read", "A Bashed Patch tweak", "Use only one "), (".exe", ".dll")
_ACTIVE = re.compile(r'\b(not)\b|\b(?:and|or)\b|\(|\)|active\("([^"]+)"\)|file\("([^"]+)"\)', re.I)
_OVERLAY, _MAIN_HINT = re.compile(r"\bCHT\b|Traditional Chinese|^zz\b|^ModOps - ", re.I), re.compile(r"update|anniversary|edition|overhaul|remastered", re.I)
_PATCHER_ADVISORY = re.compile(
    r"\b(?:patcher\s+script|patch\s+generator|(?:sseedit|xedit|tes5edit|zedit|synthesis|skyproc)(?:\]\([^)]*\))?\s+(?:patcher|generator))\b"
    r"|none is currently available for download", re.I,
)
_RUNTIME_PATCHER = re.compile(r"\b(?:skypatcher|spid|kid|bos)\b", re.I)
_SCRIPT_HINT = re.compile(r"\b(?:script|patcher|generator|xedit|sseedit|tes5edit|zedit|synthesis)\b", re.I)
def _is_patcher_advisory(row, owner_name=""):
    text, urls = str(row.get("text") or ""), row.get("urls") or ()
    if _PATCHER_ADVISORY.search(text): return True
    if any(u.get("nexus_mod_id") == 164 for u in urls) and _SCRIPT_HINT.search(text): return True
    return bool(_RUNTIME_PATCHER.search(str(owner_name or "")) and _SCRIPT_HINT.search(text))
def _cond_clauses(condition):
    """Return (pos_plugins, neg_plugins, neg_files) honoring parenthesized `not (...)` groups."""
    pos, neg, nfiles, stack, flip = [], [], [], [], False
    for m in _ACTIVE.finditer(condition or ""):
        tok = m.group(0).lower()
        if m.group(1):
            flip = not flip
        elif tok in ("and", "or"):
            flip = False
        elif tok == "(":
            stack.append(flip)
            flip = False
        elif tok == ")":
            flip = False
            if stack: stack.pop()
        elif (pl := m.group(2)):
            (neg if (sum(stack) + flip) % 2 else pos).append(pl)
            flip = False
        elif (fp := m.group(3)):
            negated = bool((sum(stack) + flip) % 2)
            if "/" not in fp and re.search(r"\\?\.es[pml]$", fp, re.I) and (B.is_regex_name(fp) or "\\" not in fp):
                (neg if negated else pos).append(fp)
            elif negated:
                nfiles.append(fp if B.is_regex_name(fp) else fp.replace("\\", "/").casefold())
            flip = False
    return pos, neg, nfiles
_TOKEN, _NOISE, _OLD = re.compile(r"[a-z0-9]+"), {"esp", "esm", "esl", "patch", "patches", "compatibility", "compat", "for", "the", "and", "a"}, {"ARCHIVED", "OLD_VERSION", "DELETED", "REMOVED"}
_HUB_CATEGORIES, _EDITIONS = {"MAIN", "OPTIONAL", "MISCELLANEOUS", "UPDATE"}, {"final", "updated"}
def pe_version(path):
    from modops_compat import dll_file_version
    try: return dll_file_version(Path(path)) or None
    except OSError: return None
def pe_product_version(path):
    try:
        if (path := Path(path)).stat().st_size <= 128 * 1024 * 1024 and (at := (data := path.read_bytes()).find(key := "ProductVersion".encode("utf-16-le") + b"\0\0")) >= 0:
            pos = at + len(key)
            while pos < len(data) and data[pos] == 0 and pos - at - len(key) < 4: pos += 1
            end = pos
            while end + 1 < len(data) and data[end:end + 2] != b"\0\0" and end - pos < 128: end += 2
            if re.fullmatch(r"\d+(?:[.,]\s*\d+){1,3}[A-Za-z0-9._-]*", text := data[pos:end].decode("utf-16-le", "ignore").strip()): return re.sub(r"[,]\s*", ".", text)
    except OSError: return None
    return pe_version(path)
def make_versions(visible, facts, game_root):
    def real_path(path):
        norm = str(path).replace("\\", "/")
        if norm.startswith("../"): return Path(game_root) / norm[3:] if game_root else None
        if facts is None: return None
        facts.files(norm)
        return Path(found) if (found := (facts.index or {}).get(norm.casefold())) else None
    def exe_for(path):
        norm = str(path).replace("\\", "/")
        return real if norm.casefold().endswith(_EXE_SUFFIX) and (real := real_path(norm)) is not None and real.is_file() else None
    def versions(path):
        if (item := visible.get(str(path).casefold())) is not None:
            try: return B.description_version(item["path"]) or ""
            except (OSError, ValueError, zlib.error): return None
        return pe_version(real) if (real := exe_for(path)) else None
    return versions, (lambda path: pe_product_version(real) if (real := exe_for(path)) else None)
def make_context(order, visible, facts, game_root):
    def is_master(name): return bool(is_master_plugin(name, item["path"])) if (item := visible.get(str(name).casefold())) else False
    versions, product_versions = make_versions(visible, facts, game_root)
    return B.ConditionContext(active=order, files=facts.files if facts else None, list_dir=facts.list_dir if facts else None, checksums=facts.checksums if facts else None, is_master=is_master, versions=versions, product_versions=product_versions)
def is_overlay(entry): return entry.get("kind") in ("translation", "generated") or bool(_OVERLAY.search(str(entry.get("name", ""))))
def catalogue_index(catalogue):
    entries = [e for e in (catalogue or {}).get("entries", []) if isinstance(e, dict)]
    by_plugin, by_modid = {}, {}
    for entry in sorted(entries, key=lambda e: (is_overlay(e), e.get("kind") != "nexus")):
        if is_overlay(entry): continue
        if (modid := entry.get("modid")) and isinstance(modid, int) and modid > 0: by_modid.setdefault(modid, entry.get("name", ""))
        for plugin in list(entry.get("plugins") or []) + [i if isinstance(i, str) else (i or {}).get("name", "") for i in (entry.get("archive_plugin_inventory") or [])]:
            if plugin: by_plugin.setdefault(str(plugin).casefold(), entry)
    return by_plugin, by_modid
def _classify(text):
    if any(text.startswith(s) for s in _SKIP_TEXT): return None
    return "OBSOLETE" if _OBSOLETE.search(text) else "INCOMPATIBLE" if _INCOMPATIBLE.search(text) else "PATCH_AVAILABLE" if _PATCHISH.search(text) else None
def _state_name(state): return "UNKNOWN" if state is UNKNOWN else ("TRUE" if state else "FALSE")
def _squash(text): return re.sub(r"\s+", " ", text).strip()
def _tally(rows, field):
    out = {}
    for row in rows: out[row[field]] = out.get(row[field], 0) + 1
    return dict(sorted(out.items()))
def _masters(path):
    try: return list(_tes4(path)["masters"])
    except (OSError, ValueError, struct.error): return []
def _shares_stem(name, trigger):
    if _MAIN_HINT.search(name): return False
    a, b = re.sub(r"\.es[pml]$", "", str(name).casefold()), re.sub(r"\.es[pml]$", "", str(trigger).casefold())
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return n >= 8 and (n >= len(a) or n == len(b) or not a[n - 1].isalnum() or not a[n].isalnum())
def _patch_names(condition, text, urls, by_plugin, by_name, trigger=""):
    link_ids, (pos, negated, _) = {u["nexus_mod_id"] for u in urls if u.get("nexus_mod_id")}, _cond_clauses(condition)
    t_init = "".join(w[0] for w in _TOKEN.findall(re.sub(r"\.es[pml]$", "", str(trigger).casefold())))
    pos_toks = {t for p in pos for t in _tokens(p)} | {t for b in re.findall(r"\*\*([^*]+)\*\*", text) for t in _tokens(b)}
    def _matches(n, owner):
        stem = re.sub(r"\.es[pml]$", "", n.casefold())
        return (len({x.casefold() for x in negated}) == 1 or _looks_like_patch(n, owner) or stem in text.casefold()
                or _shares_stem(n, trigger) or (len(t_init) >= 2 and re.match(rf"{re.escape(t_init)}[-_ ]", stem))
                or bool(pos_toks and (_tokens(stem) & pos_toks)) or (owner and link_ids and owner.get("modid") in link_ids))
    return list(dict.fromkeys(n for n in negated if _matches(n, by_plugin.get(n.casefold()))))
def _looks_like_patch(name, owner): return bool(re.search(r"patch|compat|integration|merged?|synergy|\bfix(?:es)?\b", name, re.I) or (owner and (owner.get("patch_for") or owner.get("category") == "patch")))
def _target_gone(catalogue, enabled_mods):
    if enabled_mods is None: return []
    enabled, out = {str(m).casefold() for m in enabled_mods}, []
    for entry in (catalogue or {}).get("entries", []):
        if not isinstance(entry, dict): continue
        targets = [entry.get("patch_for")] if isinstance(entry.get("patch_for"), str) else entry.get("patch_for")
        if targets and str(entry.get("name", "")).casefold() in enabled and not any(str(t).casefold() in enabled for t in targets):
            out.append({"plugin": entry.get("name", ""), "mod": entry.get("name"), "reason": "TARGET_NOT_ENABLED", "text": "patch_for " + ", ".join(map(str, targets)), "action": "REMOVE_REVIEW"})
    return out
def _candidates(rows, by_plugin, by_modid, active_keys, cover=None):
    out, seen, (cov_plugin, cov_modid) = [], set(), cover or (by_plugin, by_modid)
    for row in rows:
        if row["class"] != "PATCH_AVAILABLE": continue
        patch_names = [p for p in row["patch_plugins"] if p.casefold() not in active_keys]
        if row["patch_plugins"] and not patch_names: continue
        nexus = [u for u in row["urls"] if u["nexus_mod_id"] and u["nexus_game"] == "skyrimspecialedition" and u["nexus_mod_id"] != 164]
        modid, source = None, None
        if nexus:
            ae = [u for u in nexus if re.search(r"(?i)\b(?:ae|1\.6|1\.7)\b", row["text"][max(0, (idx := row["text"].find(u["url"])) - 40):idx + len(u["url"]) + 20])]
            modid, source = (ae[0] if ae else nexus[0])["nexus_mod_id"], "masterlist"
        elif (owner := by_plugin.get(row["plugin"].casefold())) and isinstance(owner.get("modid"), int) and owner["modid"] > 0 and re.search(r"mod page|page of|on the .* page", row["text"], re.I):
            modid, source = owner["modid"], "catalogue:" + str(owner.get("name"))
        in_cat = sorted({cov_plugin[p.casefold()].get("name") for p in patch_names if p.casefold() in cov_plugin} | ({cov_modid[modid]} if modid and source == "masterlist" and not patch_names and cov_modid.get(modid) else set()))
        key = (tuple(p.casefold() for p in patch_names), modid, row["plugin"].casefold(), row["text"])
        if key in seen: continue
        seen.add(key)
        pf = next((names for g in (row["target_plugins"], [row["plugin"]]) if (names := list(dict.fromkeys(o["name"] for p in g if (o := by_plugin.get(p.casefold())) and o.get("name"))))), [])
        mo = {}
        for p in (row["plugin"], *row["target_plugins"]): mo.setdefault(p, (by_plugin.get(p.casefold()) or {}).get("name"))
        trig_owner = (by_plugin.get(row["plugin"].casefold()) or {}).get("name") or row.get("mod") or ""
        if in_cat: status = "COVERED_BY_CATALOGUE"
        elif _is_patcher_advisory(row, trig_owner): status = "PATCHER_ADVISORY"
        elif modid and (patch_names or row.get("patch_files")): status = "NEEDS_FILE"
        else: status = "MASTERLIST_URL_ONLY" if modid else "MASTERLIST_TEXT_ONLY"
        out.append({"id": sha256_bytes(repr(key).encode("utf-8"))[:12], "trigger_plugin": row["plugin"], "target_plugins": row["target_plugins"], "patch_plugins": patch_names, "patch_files": row.get("patch_files") or [], "state": row["state"], "nexus_modid": modid, "modid_source": source, "nexus_url": NEXUS_MOD_URL.format(modid) if modid else None, "file_hint": patch_names[0] if patch_names else None, "file_id": None, "file_name": None, "file_check": None, "url_text": [u["url"] for u in row["urls"]], "catalogue_entries": in_cat, "status": status, "patch_for": pf, "master_owners": mo, "masterlist_text": row["text"]})
    return out
def build_report(masterlist, order, visible, ctx, catalogue=None, enabled_mods=None):
    by_plugin, by_modid = catalogue_index(catalogue)
    active_keys, rows, unknown_rows, removals, seen_pairs, unknown_total = {str(n).casefold() for n in order}, [], [], [], set(), 0
    by_name, provider = {str(e.get("name", "")).casefold(): e for e in (catalogue or {}).get("entries", []) if isinstance(e, dict)}, lambda name: (visible.get(str(name).casefold()) or {}).get("provider")
    def note_unknown(plugin, kind, label, cond):
        nonlocal unknown_total
        unknown_total += 1
        unknown_rows.append({"plugin": plugin, "kind": kind, "label": label, "condition": cond})
    for name in order:
        shown = provider(name)
        owner = (by_name.get(str(shown).casefold()) if shown else None) or by_plugin.get(str(name).casefold())
        shown = shown or (owner or {}).get("name")
        for entry in masterlist.entries_for(name):
            for tag in entry.tags:
                if B.evaluate(tag.condition, ctx) is UNKNOWN: note_unknown(name, "tag", tag.name, tag.condition)
            for msg in entry.messages:
                if (st := B.evaluate(msg.condition, ctx)) is False: continue
                text = _squash(msg.text)
                if st is UNKNOWN: note_unknown(name, "message", text[:120], msg.condition)
                if (cls := _classify(text)) is None or (k := (name.casefold(), cls, text, msg.condition or "")) in seen_pairs: continue
                seen_pairs.add(k)
                cond, urls = msg.condition or "", B.message_urls(msg.text)
                pos_pl, _, neg_files = _cond_clauses(cond)
                rows.append({"plugin": name, "mod": shown, "class": cls, "state": _state_name(st), "kind": msg.kind, "text": text, "condition": cond, "target_plugins": pos_pl, "patch_plugins": _patch_names(cond, text, urls, by_plugin, by_name, name), "patch_files": neg_files, "urls": urls})
                if cls == "OBSOLETE" and st is True: removals.append({"plugin": name, "mod": shown, "reason": "MASTERLIST_OBSOLETE", "text": text, "action": "REMOVE_REVIEW"})
            for kind, items in (("inc", entry.inc), ("req", entry.req)):
                for item in items:
                    if (st := B.evaluate(item["condition"], ctx)) is UNKNOWN: note_unknown(name, kind, item["name"], item["condition"])
                    elif st is not False and ((kind == "inc") == (item["name"].casefold() in active_keys or ctx.exists(item["name"]) is True)):
                        if kind == "inc": rows.append({"plugin": name, "mod": shown, "class": "INCOMPATIBLE", "state": "TRUE", "kind": "inc", "text": f"{name} is incompatible with {item['name']}", "condition": item["condition"] or "", "target_plugins": [], "patch_plugins": [], "urls": [], "incompatible_with": item["name"], "both_active": item["name"].casefold() in active_keys, "display": item["display"]})
                        else:
                            rows.append({"plugin": name, "mod": shown, "class": "MISSING_REQUIREMENT", "state": "TRUE", "kind": "req", "text": f"{name} requires {item['name']}", "condition": item["condition"] or "", "target_plugins": [], "patch_plugins": [item["name"]], "urls": [], "display": item["display"]})
                            if _looks_like_patch(name, owner): removals.append({"plugin": name, "mod": shown, "reason": "REQUIREMENT_MISSING", "text": f"requires {item['name']}", "action": "REMOVE_REVIEW"})
    patch_set = {n.casefold() for entry in masterlist.plugins for msg in entry.messages if _classify(_squash(msg.text)) == "PATCH_AVAILABLE" and msg.condition for n in _patch_names(msg.condition, _squash(msg.text), B.message_urls(msg.text), by_plugin, by_name, entry.name)}
    for name in order:
        item, owner = visible.get(str(name).casefold()), by_name.get(str(provider(name)).casefold()) or by_plugin.get(str(name).casefold())
        if item is not None and (name.casefold() in patch_set or _looks_like_patch(name, owner)):
            for master in _masters(item["path"]):
                if master.casefold() not in active_keys: removals.append({"plugin": name, "mod": provider(name) or (owner or {}).get("name"), "reason": "MASTER_INACTIVE", "master": master, "text": f"master {master} is not active", "action": "REMOVE_REVIEW"})
    removals = list({(r["plugin"].casefold(), r["reason"]): r for r in reversed(removals + _target_gone(catalogue, enabled_mods))}.values())[::-1]
    candidates = _candidates(rows, by_plugin, by_modid, active_keys, None if enabled_mods is None else catalogue_index({"entries": [e for e in (catalogue or {}).get("entries", []) if isinstance(e, dict) and e.get("enabled") is not False and e.get("profile_disabled") is not True]}))
    return {"schema": SCHEMA, "masterlist_sha256": getattr(masterlist, "sha256", None), "active_plugins": len(order), "counts": {"by_class": _tally(rows, "class"), "by_state": _tally(rows, "state"), "removals": len(removals), "candidates": len(candidates), "unknown": unknown_total}, "rows": rows, "candidates": candidates, "removals": removals, "unknown": unknown_rows}
def _tokens(text): return {t for t in _TOKEN.findall(str(text).casefold()) if t not in _NOISE}
def _name_score(name, hints):
    compact = "".join(re.sub(r"[^a-z0-9]", "", h.casefold()) for h in hints)
    return sum(len(w) for w in _tokens(name) if len(w) >= 3 and w in compact)
def _plugin_hit(have, hints):
    for h in hints:
        if B.is_regex_name(h):
            try:
                if any(re.fullmatch(h, p, re.I) for p in have): return True
            except re.error: continue
        elif h.casefold() in have: return True
    return False
def choose_patch_file(modid, hints, files, contents, *, limit=20, local=(), file_hints=(), extra_hints=(), drop_tokens=()):  # local: this page's files already on disk
    import modops_add
    f_wanted = [h if B.is_regex_name(h) else h.replace("\\", "/").casefold().strip("/") for h in file_hints if h]
    drop = {t.casefold() for t in drop_tokens}
    score_hints = [w for s in [*hints, *(Path(h).name for h in f_wanted if not B.is_regex_name(h)), *extra_hints] for w in _tokens(s) if w not in drop] or list(hints)
    rows = sorted((f for f in files or [] if isinstance(f, dict) and type(f.get("fileId")) is int and str(f.get("category", "")).upper() not in _OLD), key=lambda f: (f["fileId"] not in local, -_name_score(f.get("name", ""), score_hints), -int(f.get("date") or 0)))
    known_any, tried = False, rows[:limit]
    for row in tried:
        if (idx := contents(modid, row["fileId"])) is None: continue
        known_any = True
        if hints and _plugin_hit({p.casefold() for p in modops_add.manifest_paths(idx)["plugins"]}, hints): return row, "MATCH"
        if f_wanted:
            paths = [str(x.get("filePath") or x.get("fileName") or x.get("path") if isinstance(x, dict) else x).replace("\\", "/") for x in idx]
            for w in f_wanted:
                if B.is_regex_name(w):
                    try:
                        if any(re.search(w, p, re.I) for p in paths): return row, "MATCH"
                    except re.error: continue
                elif any(w in p.casefold() for p in paths): return row, "MATCH"
    return (tried[0], "NAME_ONLY") if (not known_any and tried and _name_score(tried[0].get("name", ""), score_hints)) else (None, "NO_MATCH")
def _fetch_contents(fn, modid, fileid):
    try: return fn(modid, fileid, raise_on_api_error=True)
    except TypeError: return fn(modid, fileid)
def _file_rows(modid):
    import modops, modops_sources
    try: return modops_sources._batch_mod_files([modid], query_fn=modops.nexus_query, files_fn=None, calls=[0], cap=1).get(modid) or []
    except modops.ModopsError as exc:
        if "rate limited" not in str(exc).casefold(): raise
        import modops_nexus_api as nx
        if (sec := nx.read_credential()) is None: raise
        try:
            with sec: data = nx._get(f"games/{nx.GAME}/mods/{modid}/files.json", sec, breaker=nx.Breaker(cap=5))
        except nx.NexusApiError as nerr: raise modops.ModopsError(str(nerr)) from nerr
        return [
            {
                "fileId": f["file_id"], "name": f.get("name") or f.get("file_name") or "",
                "version": str(f.get("version") or ""), "category": str(f.get("category_name") or "").upper(),
                "date": int(f.get("uploaded_timestamp") or 0), "sizeInBytes": int(f.get("size_in_bytes") or 0) or None,
            }
            for f in (data or {}).get("files") or () if isinstance(f, dict) and isinstance(f.get("file_id"), int)
        ]
def _file_fields(modid, row, check): return {"file_id": row["fileId"], "file_name": str(row.get("name") or ""), "file_check": check, "status": "PENDING_OWNER_CLICK", "size_bytes": row.get("sizeInBytes"), "file_version": row.get("version"), "file_category": row.get("category"), "nexus_url": NEXUS_MOD_URL.format(modid) + "?tab=files&file_id=" + str(row["fileId"])}
def _local(report, modid): return {f for m, f in report.get("on_disk", ()) if m == modid}
def resolve_files(report, *, files=None, contents=None):
    import modops, modops_add
    default_contents = contents is None
    files, contents, cache = files or _file_rows, contents or modops_add.nexus_file_contents, {}
    for item in report["candidates"]:
        if item["status"] != "NEEDS_FILE": continue
        modid = item["nexus_modid"]
        try:
            if modid not in cache: cache[modid] = files(modid)
            bold = re.findall(r"\*\*([^*]+)\*\*", str(item.get("masterlist_text") or ""))
            drop = _tokens(item.get("trigger_plugin") or "") if str(item.get("modid_source") or "").startswith("catalogue:") else ()
            pfiles = item.get("patch_files") or ()
            need_full = default_contents and any(not str(p).lower().endswith(modops_add.CONTENT_EXTENSIONS) for p in pfiles)
            raw_fn = modops_add.file_rows if need_full else contents
            c_fn = (lambda m, f, _fn=raw_fn: _fetch_contents(_fn, m, f)) if default_contents else raw_fn
            row, check = choose_patch_file(modid, item["patch_plugins"], cache[modid], c_fn, local=_local(report, modid), file_hints=pfiles, extra_hints=bold, drop_tokens=drop)
        except (modops.ModopsError, OSError, ValueError): row, check = None, "API_UNAVAILABLE"
        item["file_check"] = check
        if row is not None: item.update(_file_fields(modid, row, check))
        elif check == "NO_MATCH": item["status"] = "CHECKED_NO_MATCH"
    report["counts"]["candidates_by_status"] = _tally(report["candidates"], "status")
    return report
def _hub_key(text): return frozenset(_tokens(str(text).replace("'", "")) - _EDITIONS)
def _hub_targets(order, by_plugin):  # {tokens: {owner: plugin}}: exact plugin tokens, camelCase split, clean mod name, or initials (RDO)
    from modops_sources import _VER, _spaced
    out = {}
    for plugin, name in ((p, str(o["name"])) for p in order if (o := by_plugin.get(p.casefold())) and o.get("name")):
        stem = re.sub(r"\.es[pml]$", "", plugin)
        initials = {"".join(w[0] for w in _TOKEN.findall(stem.casefold()))} & {w for w in _TOKEN.findall(name.casefold()) if len(w) > 2}
        for key in {_hub_key(plugin), _hub_key(_spaced(stem)), _hub_key(_VER.sub("", name)), frozenset(initials)} - {frozenset()}:
            out.setdefault(key, {}).setdefault(name, plugin)
    return out
def _hub_owners(text, targets):  # every "A + B" segment needs one enabled owner, else None
    if "+" not in text and (hit := targets.get(_hub_key(text))): return hit if len(hit) == 1 else None
    found = [_hub_owners(p, targets) for p in parts] if len(parts := re.split(r"\+" if "+" in text else r"\s-\s|&|_", text)) > 1 else []
    return {k: v for f in found for k, v in f.items()} if found and all(found) else None
def _hub_match(plugin, names, targets):  # names: how this hub spells its own mod (the trigger, else the common prefix)
    parts = re.split(r"\s+-\s+|_", re.sub(r"\.es[pml]$", "", plugin, flags=re.I))
    cut = next(((i, j) for key in filter(None, map(_hub_key, names)) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1) if _hub_key(" ".join(parts[i:j])) == key), None)
    return _hub_owners(" - ".join(parts[:cut[0]] + parts[cut[1]:]), targets) if cut else None
def _hub_rows(hub, files, contents, cache, now, *, default_contents=False):  # raw file index per hub, so later runs re-match a new load order without the API
    old, modid = row if isinstance((row := cache.get(_cache_key(hub))), dict) and isinstance(row.get("files"), list) else {}, hub["nexus_modid"]
    known = {r["fileId"]: r for r in old.get("files", ()) if r["plugins"] is not None}
    if old and now - float(old.get("at") or 0) < (MATCH_SECONDS if len(known) == len(old["files"]) else FILE_CACHE_MISS_SECONDS): return old
    fetch = (lambda m, f: _fetch_contents(contents, m, f)) if default_contents else contents
    try:
        raw = [f for f in files(modid) or () if isinstance(f, dict) and _exact(f.get("fileId")) and str(f.get("category", "")).upper() in _HUB_CATEGORIES]
        raw.sort(key=lambda f: (str(f.get("category", "")).upper() != "MAIN", -int(f["fileId"])))
        rows = [{**(known.get(f["fileId"]) or ({"plugins": man["plugins"] if man["known"] else None, "fomod": man["fomod"]} if (man := __import__("modops_add").manifest_paths(fetch(modid, f["fileId"]))) else {})), **{k: f.get(k) for k in ("fileId", "name", "version", "category", "sizeInBytes")}} for f in raw[:60]]
    except (__import__("modops").ModopsError, OSError, ValueError): return hub.update(file_check="API_UNAVAILABLE") or old
    return cache.update({_cache_key(hub): (new := {"check": "HUB", "files": rows, "at": now})}) or new
def _hub_pick(group, by_plugin, local=()):  # several editions of one patch: the downloaded one, else the catalogue's own edition; anything else stays URL-only
    own = {o: p for _, hits in group for m in hits.values() for o, p in m.items()}
    want, tags = _EDITIONS & _tokens(" ".join(f"{o} {e.get('version')} {e.get('file_name')}" for o, p in own.items() for e in [by_plugin[p.casefold()]])), [_EDITIONS & _tokens(" ".join([str(r["name"]), *r["plugins"]])) for r, _ in group]
    pick = ([g for g, t in zip(group, tags) if t == want] or [g for g, t in zip(group, tags) if not t]) if len(want) == 1 else group if not want and not any(tags) else []
    pick = [g for g in group if g[0]["fileId"] in local][:1] or pick
    return [(*pick[0], own)] if len(pick) == 1 else []
def resolve_hub_files(report, order, by_plugin, files=None, contents=None, *, cache=None, now=0, rules=None, rejected=()):  # rejected: pages the catalogue already refused
    out, pins, targets, have = [], report.setdefault("needs_fomod_pin", []), _hub_targets(order, by_plugin), {p.casefold() for p in order} | set(by_plugin)
    default_contents = contents is None
    for hub in report["candidates"]:
        groups, modid, any_hits = {}, hub["nexus_modid"], False
        found = _hub_rows(hub, files or _file_rows, contents or __import__("modops_add").nexus_file_contents, {} if cache is None else cache, now, default_contents=default_contents) if hub["status"] == "MASTERLIST_URL_ONLY" and _exact(modid) else {}
        found_files = found.get("files") or ()
        names = hub["trigger_plugin"], os.path.commonprefix(list(stems)).rpartition(" - ")[0] if len(stems := {p.casefold() for r in found_files for p in r["plugins"] or ()}) > 1 else ""
        for row in found_files:
            if not (hits := {p: m for p in row["plugins"] or () if p.casefold() not in have and (m := _hub_match(p, names, targets))}): continue
            any_hits = True
            if needs_pin({"manifest": row, "entry": {"modid": modid, "fileid": row["fileId"]}}, rules): pins.append({"modid": modid, "fileid": row["fileId"], "name": str(row["name"] or ""), "patches": sorted(hits)})
            elif row["fomod"] or len(hits) == len(row["plugins"]): groups.setdefault(frozenset(o for m in hits.values() for o in m), []).append((row, hits))  # a loose archive installs every plugin, so each one needs its masters
        picked = [{**hub, **_file_fields(modid, row, "MATCH"), "id": sha256_bytes(f"{hub['id']}|{row['fileId']}".encode())[:12], "checked_at": found["at"], "patch_plugins": sorted(hits), "file_hint": min(hits), "target_plugins": sorted(own.values()), "patch_for": sorted(own), "master_owners": {**hub["master_owners"], **{p: o for o, p in own.items()}}} for g in groups.values() for row, hits, own in _hub_pick(g, by_plugin, _local(report, modid))]
        if picked: out += picked
        elif modid in rejected and hub["status"] in ("MASTERLIST_URL_ONLY", "NEEDS_FILE"): continue
        elif (
            hub["status"] == "MASTERLIST_URL_ONLY" and not hub.get("patch_plugins") and not hub.get("patch_files")
            and found_files and hub.get("file_check") != "API_UNAVAILABLE" and not any_hits
            and any(r.get("plugins") is not None for r in found_files)
        ):
            out.append({**hub, "status": "HUB_CHECKED_NONE_NEEDED", "file_check": "HUB_NONE_NEEDED", "checked_at": found.get("at")})
        else: out.append(hub)
    report["candidates"] = out
    if isinstance(report.get("counts"), dict): report["counts"].update(candidates=len(out), candidates_by_status=_tally(out, "status"))
    return report
def add_urls(report): return list(dict.fromkeys(i["nexus_url"] for i in report["candidates"] if i["status"] == "PENDING_OWNER_CLICK" and i["file_id"]))
def screen_candidates(report, catalogue, *, screen, **kwargs): return screen(urls, catalogue, additional_file=True, **kwargs) if (urls := add_urls(report)) else []
def _items_for(report, modid, fileid=None):
    page = [i for i in report["candidates"] if i["nexus_modid"] == modid]
    if fileid is None: return page
    return [i for i in page if i["file_id"] == fileid] or [i for i in page if i["file_id"] is None and i["status"] not in ("TARGET_NOT_SELECTED", "REFUSED_BY_GATE")]
def patch_check(items, row):
    if not (hints := [p for item in items for p in item["patch_plugins"]]): return "NO_HINT"
    manifest = row.get("manifest") or {}
    if manifest.get("known"):
        have = {str(p).casefold() for p in manifest.get("plugins", [])}
        return "MATCH" if _plugin_hit(have, hints) else "MISMATCH"
    return "UNVERIFIED"
def needs_pin(row, rules=None):
    entry = row.get("entry") or {}
    if not (row.get("manifest") or {}).get("fomod"): return False
    r, key = rules if isinstance(rules, dict) else {}, f"{entry.get('modid')}:{entry.get('fileid')}"
    locks = r.get("fomod_locks", {}) if isinstance(r.get("fomod_locks"), dict) else {}
    return not ((r.get("fomod_choices") or {}).get(key) or locks.get(key) or locks.get(entry.get("name")))
def prepare_rows(report, results, rules=None):
    out = []
    for row in results or []:
        if not isinstance(entry := row.get("entry"), dict) or not isinstance(entry.get("modid"), int):
            out.append(row)
            continue
        related, entry = _items_for(report, entry["modid"], entry.get("fileid")), dict(entry)
        if (pf := sorted({t for i in related for t in i["patch_for"]})): entry["patch_for"] = pf
        if not entry.get("plugins") and (pp := sorted({p for i in related for p in i.get("patch_plugins") or ()})): entry["plugins"] = pp
        if (needs := [o for o in sorted({o for i in related for o in (i.get("master_owners") or {}).values() if o}) if o != entry.get("name")]):
            entry["requires"] = list(dict.fromkeys([*entry.get("requires", ()), *needs]))
        out.append({**row, "entry": entry, "patch_check": patch_check(related, row), "needs_pin": needs_pin(row, rules)})
    return out
def mismatches(report, results):
    return [{"url": r.get("url"), "modid": r["entry"]["modid"], "fileid": r["entry"].get("fileid"), "archive_plugins": (r.get("manifest") or {}).get("plugins", []), "wanted": sorted({p for i in _items_for(report, r["entry"]["modid"], r["entry"].get("fileid")) for p in i["patch_plugins"]})} for r in prepare_rows(report, results) if r.get("patch_check") == "MISMATCH"]
def _size_of(ctx, catalogue):
    try:
        from modops_size import selected_size
        return selected_size(ctx, catalogue)
    except Exception: return None
def publish_candidates(ctx, catalogue, report, results, *, apply_fn=None, per_row_fallback=False):
    import modops_add
    rules = getattr(ctx, "rules", None)
    prepared = prepare_rows(report, results, rules)
    keys = [r["selection_key"] for r in modops_add.screened_rows(prepared) if r.get("selection_key") and r.get("verdict") in ("ACCEPT", "REVIEW") and isinstance((r.get("entry") or {}).get("fileid"), int) and r.get("patch_check") != "MISMATCH" and not r.get("needs_pin")]
    pins = [{"modid": r["entry"]["modid"], "fileid": r["entry"].get("fileid"), "name": r["entry"].get("name")} for r in prepared if r.get("needs_pin")]
    pins = list({(p["modid"], p["fileid"]): p for p in [*pins, *report.get("needs_fomod_pin", ())]}.values())  # hub pins name their patches
    for r in prepared:
        if (entry := r.get("entry") or {}).get("modid"):
            for item in _items_for(report, entry.get("modid"), entry.get("fileid")):
                if item["file_id"] == entry.get("fileid"): item["patch_check"], item["needs_pin"] = r.get("patch_check"), bool(r.get("needs_pin"))
    if (downloads := getattr(ctx, "downloads", None)) is not None:
        import modops_owner_click as owner_click
        owner_click.save_state(downloads, compat_candidates=report["candidates"], needs_fomod_pin=[p for p in pins if isinstance(p["fileid"], int)])
    applied, refused = None, []
    if keys:
        import modops
        apply = apply_fn or modops_add.apply_selected
        try: applied = apply(ctx, catalogue, prepared, include_review=True, selected_keys=keys)
        except modops.ModopsError as exc:
            if not per_row_fallback or "owner-click page" in str(exc): raise
            done = []
            for key in keys:
                try: done += list((apply(ctx, fresh := modops.load_json(ctx.catalogue), prepared, include_review=True, selected_keys=[key]) or {}).get("applied") or [])
                except modops.ModopsError as one:
                    row = next((r for r in prepared if r.get("selection_key") == key or (r.get("entry") and modops_add.selection_key(r) == key)), None)
                    refused.append({"key": key, "reason": explain_refusal(one, (row or {}).get("entry") or {}, fresh, _size_of(ctx, fresh))[:400]})
            applied = {"applied": done}
    return {"selected": keys, "applied": applied, "mismatches": mismatches(report, results), "needs_fomod_pin": pins, "refused": refused}
FILE_CACHE, FILE_CACHE_MISS_SECONDS, MATCH_SECONDS, _TRANSIENT = "modops-compat-file-cache.json", 24 * 3600, 7 * 24 * 3600, ("API_UNAVAILABLE", "NAME_ONLY")
def _cache_key(item):
    parts = [*sorted(p.casefold() for p in item["patch_plugins"]), *sorted(f"f:{p}" for p in item.get("patch_files") or ())]
    return f"{item['nexus_modid']}|{str(item['trigger_plugin']).casefold()}|" + "|".join(parts)
def _exact(value): return type(value) is int and value > 0
def _cache_match(row): return row.get("check") == "MATCH" and _exact(row.get("file_id"))
def _cache_apply(report, cache, now, *, stale=False):  # stale: offline or rate limited, the last confirmed file and its time stand
    for item in report["candidates"]:
        if not (item["status"] == "NEEDS_FILE" or stale and item["file_check"] in _TRANSIENT) or not isinstance((row := cache.get(_cache_key(item))), dict): continue
        if row.get("check") in ("HUB", *_TRANSIENT): continue
        if _cache_match(row) and (stale or now - float(row.get("at", 0) or 0) < MATCH_SECONDS):
            item.update(_file_fields(item["nexus_modid"], {"fileId": row["file_id"], "name": row.get("file_name"), "sizeInBytes": row.get("size_bytes"), "version": row.get("file_version"), "category": row.get("file_category")}, "MATCH"), checked_at=row.get("at"))
        elif not stale and not _cache_match(row) and now - float(row.get("at", 0) or 0) < FILE_CACHE_MISS_SECONDS: item["file_check"], item["cached_miss"] = row.get("check"), True
    return report
def _cache_store(report, cache, now, tried):
    for item in report["candidates"]:
        if item["id"] not in tried or item.get("cached_miss") or item.get("file_check") in _TRANSIENT or not item.get("file_check"): continue
        item["checked_at"], cache[_cache_key(item)] = now, {"check": item["file_check"], "at": now, **{k: item.get(k) for k in ("file_id", "file_name", "size_bytes", "file_version", "file_category")}}
    return cache
def _tier_text(catalogue, name):
    from modops_size import size_policy, tier_of
    if (e := next((e for e in (catalogue or {}).get("entries", ()) if isinstance(e, dict) and str(e.get("name", "")).casefold() == str(name).casefold()), None)) is None: return "not in the catalogue"
    try: return f"tier {tier_of(e, size_policy(catalogue))}"
    except Exception: return "tier unknown"
def not_selected_reason(item, selected, catalogue, size):
    parts = [f"{'trigger' if p == item['trigger_plugin'] else 'target'} plugin {p} is owned by '{o}' ({_tier_text(catalogue, o)}), not selected at size {size}" for p, o in (item.get("master_owners") or {}).items() if o and o.casefold() not in selected]
    if (targets := item["patch_for"]) and not any(t.casefold() in selected for t in targets) and not parts:
        parts.append("patch target " + ", ".join(f"'{t}' ({_tier_text(catalogue, t)})" for t in targets) + f" not selected at size {size}")
    return "; ".join(parts) or None
def explain_refusal(exc, entry, catalogue, size):
    if "require size" not in (text := str(exc)): return text
    from modops_size import size_policy, tier_of
    policy, high, names = size_policy(catalogue), [], {str(e.get("name", "")).casefold(): e for e in (catalogue or {}).get("entries", ()) if isinstance(e, dict)}
    for field in ("requires", "patch_for"):
        for ref in entry.get(field, ()):
            try: tier = tier_of(owner, policy) if (owner := names.get(str(ref).casefold())) else None
            except Exception: tier = None
            if tier is not None and size is not None and tier > size: high.append(f"{field} '{ref}' is tier {tier}")
    return f"{text} ({', '.join(high) if high else f'no requires/patch_for entry is above size {size}; the tier came from the plugin capacity of this batch or the page’s own requirement list'})"
def adopt_repicks(ctx, cat):
    """Downloaded better files take their catalogue row (a missing base gets its own); the normal install follows. Returns the names."""
    import modops, modops_add, modops_owner_click as oc, modops_sources as src
    done, choices = [], (getattr(ctx, "rules", None) or {}).get("fomod_choices", {})
    for r in oc.load_state(ctx.downloads).get("repicks") or ():
        path = src._dl_index(ctx)["by_id"].get((r["modid"], r["fileid"]))
        held = [e for e in cat["entries"] if (e.get("modid"), e.get("fileid")) == (r["modid"], r["old_fileid"]) and e.get("enabled", True)]
        if not path or not held or any((e.get("modid"), e.get("fileid")) == (r["modid"], r["fileid"]) for e in cat["entries"]): continue
        row = held[0]
        if r.get("plugins") is None:  # Nexus had no file list yet: the archive itself tells
            try: r["plugins"] = modops_add.manifest_paths(modops_add.archive_rows(ctx, path))["plugins"]
            except (modops_add.Verdict, OSError, ValueError): continue
            if r["code"] != "ADDON_ONLY" and not {p.casefold() for e in held for p in e.get("plugins") or ()} <= {p.casefold() for p in r["plugins"]}: continue
        meta = {"file_name": r["file_name"], "file_version": str(r.get("file_version") or ""), "version": str(r.get("file_version") or row.get("version") or ""), "archive": path.name}
        if r["code"] == "ADDON_ONLY":
            name = src._safe_name(f"{row['name']} - {r['file_name']}", r["modid"], {str(e.get("name")).casefold() for e in cat["entries"]})
            try: grown = modops.grow_plan(cat, {"entries": [{**{k: row[k] for k in ("kind", "modid", "category", "tier") if k in row}, "name": name, "fileid": r["fileid"], **meta, "plugins": r["plugins"], "requires": [], "light": None, "cht": None, "runtime_evidence": "Nexus file list", "why": "missing base file of " + row["name"]}]}, ctx=ctx)[0]
            except modops.ModopsError as exc:
                print(f"[plan] base file {name} not added: {exc}")
                continue
            cat["entries"] = [{**e, "requires": [*(e.get("requires") or ()), name]} if e.get("name") == row["name"] else e for e in grown["entries"]]  # the base loads first
        else:
            for row in held:  # a settings row can share the file
                modops._apply_variant_row(row, r["fileid"], meta, r["old_fileid"], choices)
                for k in ("sha256", "md5", "variants"): row.pop(k, None)
            held[0]["plugins"] = [*(held[0].get("plugins") or ()), *r.get("added", ())]
        done.append(r["name"])
    if done: modops._backup_write_catalogue(Path(ctx.catalogue), cat)
    return done
def adds_files(ctx, contents):
    from modops_add import DATA_PATH, overlaps
    names = {fid: [str(p.get("filePath") if isinstance(p, dict) else p).replace("\\", "/").casefold() for p in paths] for fid, paths in contents.items() if paths is not None}
    files = {fid: {m[1] if (m := DATA_PATH.search(n)) else n for n in ns if DATA_PATH.search(n) or n.endswith(".bsa")} for fid, ns in names.items()}
    mods = ordered_mods(ctx.profile_dir) if (Path(ctx.profile_dir) / "modlist.txt").is_file() else ()
    seen, useful = set().union(*overlaps(Path(ctx.mo2) / "mods", mods, set().union(*files.values())).values()), set()
    for fid, own in files.items():
        if own - seen or not names[fid]: useful.add(fid)
        seen |= own
    return useful
_CONFLICTS_MEMO = {}
def _conflicts_overrides(path):
    try: key = (os.path.abspath(path), (st := path.stat()).st_size, st.st_mtime_ns)
    except OSError: return ()
    if (hit := _CONFLICTS_MEMO.get(key)) is not None: return hit
    rows = [(r["file"].casefold(), r["winner"], tuple(r["losers"])) for r in (read_json_or(path) or {}).get("file_overrides") or ()]
    if len(_CONFLICTS_MEMO) >= 4: _CONFLICTS_MEMO.clear()
    return _CONFLICTS_MEMO.setdefault(key, rows)
def _scan_mod_unused(root, mod, want_payload, doc_sfxs):
    folder, dlls, bsas, payload = root / mod, [], [], []
    if not folder.is_dir(): return mod, dlls, bsas, payload
    if not want_payload: return mod, [r for r, _ in scan_tree(folder / "SKSE" / "Plugins", recurse=False) if r.endswith(".dll")], bsas, payload
    for rel, e in scan_tree(folder):
        lo = e.name.casefold()
        if "/" not in rel and lo.endswith(".bsa"): bsas.append(e.name)
        if rel.startswith("skse/plugins/") and rel.count("/") == 2 and lo.endswith(".dll"): dlls.append(lo)
        if lo != "meta.ini" and not lo.startswith(".modops") and os.path.splitext(lo)[1] not in doc_sfxs: payload.append(rel)
    return mod, dlls, bsas, payload
def unused_mods(ctx, cat):
    import modops, modops_add
    from collections import Counter
    root, order = Path(ctx.mo2) / "mods", {m: i for i, m in enumerate(ordered_mods(ctx.profile_dir))}
    ours = {n for e in cat["entries"] if e.get("kind") in ("nexus", "github", "direct") and (n := e.get("name")) in order and not modops_add.CHINESE.search(n)}
    data = Path(ctx.game) / "Data" if getattr(ctx, "game", None) else root
    active = {p.casefold() for p in (*active_plugins_list(ctx.profile_dir), *(q.name for q in data.glob("*.es[mpl]")))}
    inis = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace").casefold() for p in Path(ctx.profile_dir).glob("*.ini"))
    keyed = re.compile(r"(?:sound/voice|(?:meshes|textures)/actors/character/facegendata/face(?:geom|tint))/([^/]+\.es[mpl])/|skse/plugins/([^/]+)\.(?:ini|toml)$")
    lost, by, out, doc_sfxs = {}, {}, {"no_winning_file": [], "few_winning_textures": [], "archive_without_loader": [], "addon_without_base": []}, modops.DOC_SUFFIXES
    for rel, winner, losers_all in _conflicts_overrides(Path(ctx.profile_dir) / "modops-conflicts.json"):
        if not (group := ({winner, *losers_all} & ours)): continue
        *losers, top = sorted(group, key=order.get)
        for m in losers:
            lost.setdefault(m, set()).add(rel)
            by.setdefault(m, Counter()).update([top])
    dlls, per_mod = set(), {}
    for mod, mdlls, mbsas, mpay in pmap(lambda m: _scan_mod_unused(root, m, m in ours, doc_sfxs), order):
        dlls.update(mdlls)
        if mod in ours: per_mod[mod] = (mbsas, mpay)
    known = active | dlls
    for m in sorted(ours):
        mbsas, mpay = per_mod.get(m, ((), ()))
        if m in lost:
            mine = set(mpay)
            imgs = {f for f in mine if f.endswith(".dds")}
            if (idle := not mine - lost[m]) or imgs and 5 * len(imgs - lost[m]) < len(imgs):
                out["no_winning_file" if idle else "few_winning_textures"].append({"mod": m, "beaten_by": [n for n, _ in by[m].most_common(3)]})
        for bn in mbsas:
            if not {re.sub(r" - textures$", "", os.path.splitext(bn)[0].casefold()) + x for x in (".esp", ".esm", ".esl")} & active and bn.casefold() not in inis:
                out["archive_without_loader"].append({"mod": m, "archive": bn})
        keys = set()
        for f in mpay:
            if not (k := keyed.match(f)) or (key := k[1] or k[2] + ".dll") in known: break
            keys.add(key)
        else:
            if keys: out["addon_without_base"].append({"mod": m, "missing": sorted(keys)})
    return out
PAGES_PER_RUN = 350  # ten batched calls
def plan_review(ctx, entries):  # use better files that arrived, look for more, list mods that do nothing; finds are optional downloads
    import modops, modops_owner_click as oc, modops_size as size, modops_sources as src
    cat, names, path, now = read_json_or(ctx.catalogue), {e["name"] for e in entries}, Path(ctx.mo2) / "modops" / "renewal-scan-state.json", time.time()
    from modops_tool_engine import load_tool_registry
    tools, out = {t["source"].get("modid") for t in load_tool_registry().values()}, {"adopted": adopt_repicks(ctx, cat), **unused_mods(ctx, cat)}  # tool versions are pinned by hand
    idle = {r["mod"]: k for k in ("no_winning_file", "few_winning_textures") for r in out[k]}
    rows = [e for e in cat["entries"] if e.get("kind") == "nexus" and idle.get(e["name"]) != "no_winning_file" and e.get("name") in names and type(e.get("modid")) is type(e.get("fileid")) is int and e["modid"] not in tools]
    stop, seen, calls, got, ids = [], (doc := read_json_or(path) or {}).get("files", {}), [0], {}, {e["modid"] for e in rows}
    due = sorted((m for m in ids if now - seen.get(str(m), 0) > size.PAGE_FRESH), key=lambda m: (seen.get(str(m), 0), m))[:PAGES_PER_RUN]
    def ask(fn, keys, sink, cap):  # what arrived before a rate limit counts
        try: stop or sink.update(fn(keys, query_fn=modops.nexus_query, sink=sink, calls=calls, cap=cap, **{"files_fn" if fn is src._batch_mod_files else "contents_fn": None}) or {})
        except modops.ModopsError as exc: stop.append(str(exc))
        return sink
    def contents(pairs):
        known = ask(src._batch_mod_contents, pairs, {}, 40)
        for mid in {m for m, fid in pairs if fid not in known}: got.pop(mid, None)  # not finished: asked again
        return known
    ask(src._batch_mod_files, due, got, 20)
    sizes = doc.get("sizes", {}) | {f"{m}:{f['fileId']}": f["sizeInBytes"] for m, fs in got.items() for f in fs if f.get("sizeInBytes")}
    picks = [p for p in size.repick(rows, dict(got), contents, src._resolve_texture_tier(ctx) or "2K") if p["code"] != "LOWRES" or p["name"] not in idle]  # a texture nobody would see is no gain
    current, fresh = {(e["modid"], e["fileid"]) for e in rows}, {(p["modid"], p["old_fileid"]) for p in picks}
    kept = lambda r: (r["modid"], r["old_fileid"]) in current - fresh and any(f["fileId"] == r["fileid"] and f.get("category") == "MAIN" for f in got.get(r["modid"], [{"fileId": r["fileid"], "category": "MAIN"}]))
    oc.save_optional(ctx.downloads, "repicks", [r for r in oc.load_state(ctx.downloads).get("repicks") or () if kept(r)] + picks)  # a card stays until its row or its file changes
    write_json(path, {**doc, "schema": "modops.renewal-scan-state.v1", "files": (seen := {k: v for k, v in seen.items() if int(k) in ids} | {str(m): now for m in got}), "sizes": {k: v for k, v in sizes.items() if tuple(map(int, k.split(":"))) in current}})
    try:
        if stop: raise modops.ModopsError(stop[0])
        spec = src.discover_renewal_spec(ctx, discover=True, write=True)
        ctx._plan_review_renewal_spec = ("active_save", spec)
        out.update(renewals=len(spec["owner_click_needed"]), ready=sorted(s for s, r in spec["plan"].items() if r["decision"] == "UPGRADE_REPLACE"), progress=spec["progress"])
        print(f"[renew] checked {spec['progress']['checked']} of {spec['progress']['old']} old files; {len(out['ready'])} replacement(s) ready for update --renew, {out['renewals']} on the download page")
    except modops.ModopsError as exc: print(f"[plan] Nexus lookup stopped: {exc}; the next plan goes on from here")
    out["repicks"] = oc.load_state(ctx.downloads).get("repicks") or []
    print(f"[plan] better files: checked {len(seen)} of {len(ids)} Nexus pages; {len(out['repicks'])} on the download page, {len(out['adopted'])} downloaded and used")
    print("[plan] " + ", ".join(f"{len(out[k])} {text}" for k, text in (("no_winning_file", "mods without a winning file"), ("archive_without_loader", "archives nothing loads"), ("addon_without_base", "add-ons without their mod"))) + ": modops-plan-review.json")
    write_json(Path(ctx.profile_dir) / "modops-plan-review.json", {"schema": "modops.plan-review.v1", **out})
    return out
def go_stage(ctx, entries, *, report_fn=None, resolve=None, screen=None, apply_fn=None, clock=None, files=None, contents=None):
    import modops, modops_add, modops_owner_click as owner_click
    clock, catalogue = clock or time.time, (modops.load_json(ctx.catalogue) if getattr(ctx, "catalogue", None) else {})
    if isinstance(scale := catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}, dict) and scale.get("compat_patches") is False: return {"status": "DISABLED"}
    report = (report_fn or compat_patch_report)(ctx)
    if report.get("status") == "NO_MASTERLIST" or "candidates" not in report: return _unverified("pinned masterlist not available")
    import modops_sources as sources
    selected, reasons = {str(e.get("name", "")).casefold() for e in entries or ()}, []
    size = _size_of(ctx, catalogue) if catalogue else None
    for item in report["candidates"]:
        if (why := not_selected_reason(item, selected, catalogue, size)) and item["status"] not in ("COVERED_BY_CATALOGUE", "PATCHER_ADVISORY"):
            item["status"], item["not_selected_reason"] = "TARGET_NOT_SELECTED", why
            reasons.append(why)
    report["on_disk"] = sorted(sources._dl_index(ctx, [c["nexus_modid"] for c in report["candidates"] if c["status"] in ("NEEDS_FILE", "MASTERLIST_URL_ONLY")])["by_id"])
    rows = [e for e in (catalogue or {}).get("entries", ()) if isinstance(e, dict)]
    now, before = clock(), dict(cache := d if isinstance((d := read_json_or(cache_path := Path(ctx.profile_dir) / FILE_CACHE, {}, encoding="utf-8")), dict) else {})
    for k in [k for k, v in cache.items() if isinstance(v, dict) and v.get("check") in _TRANSIENT]: cache.pop(k, None)
    resolve_hub_files(report, active_plugins_list(ctx.profile_dir), {p: e for p, e in catalogue_index(catalogue)[0].items() if str(e.get("name", "")).casefold() in selected}, files, contents, cache=cache, now=now, rules=getattr(ctx, "rules", None), rejected={e.get("modid") for e in rows if e.get("exclude_reason")} - {e.get("modid") for e in rows if e.get("enabled", True)})
    if isinstance(report.get("counts"), dict): report["counts"]["candidates"] = len(report["candidates"])
    summary = {"status": "OK", "candidates": len(report["candidates"]), "target_not_selected": len(reasons), "target_not_selected_reasons": reasons}
    _cache_apply(report, cache, now)
    if (todo := [c for c in report["candidates"] if c["status"] == "NEEDS_FILE" and not c.get("cached_miss")]):
        try: (resolve or resolve_files)(report)
        except (modops.ModopsError, OSError, ValueError) as exc: summary["status"], summary["reason"] = "UNVERIFIED", f"file list unavailable: {type(exc).__name__}"
        else: _cache_store(report, cache, now, {c["id"] for c in todo})
        _cache_apply(report, cache, now, stale=True)
    try: cache == before or write_json(cache_path, cache, indent=1)
    except OSError: pass
    if any(c.get("file_check") == "API_UNAVAILABLE" for c in report["candidates"] if c["status"] == "NEEDS_FILE"):
        summary["status"], summary["reason"] = "UNVERIFIED", "Nexus file list unavailable (offline or no API access)"
    write_report(ctx.profile_dir, report)
    results = []
    if add_urls(report):
        try: results = screen_candidates(report, catalogue, screen=screen or modops_add.screen_urls, ctx=ctx)
        except (modops.ModopsError, OSError, ValueError) as exc: summary["status"], summary["reason"] = "UNVERIFIED", f"screening failed: {type(exc).__name__}: {exc}"
    try: published = publish_candidates(ctx, catalogue, report, results, apply_fn=apply_fn, per_row_fallback=True)
    except modops.ModopsError as exc:
        summary["status"], summary["reason"] = "UNVERIFIED", f"add gate refused: {exc}"
        published = {"selected": [], "applied": None, "mismatches": [], "needs_fomod_pin": [], "refused": []}
    if published.get("refused"):
        summary["status"], summary["refused"] = "UNVERIFIED", published["refused"]
        summary["reason"] = f"{len(published['refused'])} row(s) refused by the add gate: " + "; ".join(r["reason"] for r in published["refused"][:2])
        for refusal in published["refused"]:
            m = re.search(r"/mods/(\d+).*#(\d+)$", str(refusal.get("key") or ""))
            if not m: continue
            rmid, fileid = int(m[1]), int(m[2])
            for item in report["candidates"]:
                if item["nexus_modid"] == rmid and item["file_id"] == fileid: item["status"], item["refused_reason"] = "REFUSED_BY_GATE", refusal["reason"]
        owner_click.save_state(ctx.downloads, compat_candidates=report["candidates"])
    summary.update(applied=list((published.get("applied") or {}).get("applied") or []), selected=len(published["selected"]), mismatches=len(published["mismatches"]), needs_fomod_pin=len(published["needs_fomod_pin"]), by_status=_tally(report["candidates"], "status"))
    if isinstance(report.get("counts"), dict): report["counts"].update(candidates=len(report["candidates"]), candidates_by_status=summary["by_status"])
    write_report(ctx.profile_dir, report)
    try: plan_review(ctx, entries)  # runs after compat resolution so optional sweeps never starve patch lookups of API quota
    except (modops.ModopsError, OSError, ValueError, KeyError, TypeError) as exc: print(f"[plan] review of better files unavailable: {type(exc).__name__}: {exc}")
    page_path = Path(ctx.downloads) / owner_click.OWNER_CLICK_PAGE  # always rewritten: with nothing pending no later step would clear an old card
    if page_path.is_file() or (state := owner_click.load_state(ctx.downloads)).get("compat_candidates") or state.get("needs_fomod_pin"):
        owner_click.write_page_with_state(ctx, modops_add.pending_nexus_click_entries(page_path) if page_path.is_file() else [])
    return summary
def summary_line(summary):
    if summary.get("status") in ("SKIPPED", "DISABLED"): return summary["status"]
    text = summary["status"] + (f" ({summary['reason']})" if summary.get("reason") else "")
    return text + (f"; candidates {summary['candidates']}, " + ", ".join(f"{k} {v}" for k, v in summary["by_status"].items()) + f"; added to the catalogue {len(summary['applied'])}" if "by_status" in summary else "")
def write_report(profile_dir, report): return (path := Path(profile_dir) / REPORT_NAME) if (write_json(Path(profile_dir) / REPORT_NAME, report, indent=1) or True) else path
_ORIG_LOAD_ML = B.load_masterlist
def _load_masterlist(path, expected_sha256, cache_path=None):
    if B.load_masterlist is not _ORIG_LOAD_ML: return B.load_masterlist(path, expected_sha256)
    import marshal, sys
    raw = Path(path).read_bytes()
    digest = sha256_bytes(raw)
    if expected_sha256 and digest.casefold() != str(expected_sha256).casefold():
        raise B.MasterlistError(f"masterlist sha256 {digest} does not match the pin {expected_sha256}")
    key = f"{digest}:{sys.version_info[0]}.{sys.version_info[1]}"
    if cache_path and cache_path.is_file():
        try:
            cached = marshal.loads(cache_path.read_bytes())
            if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == key: return B.Masterlist(cached[1], digest)
        except Exception: pass
    parsed = B.parse_yaml(raw.decode("utf-8-sig"))
    if cache_path:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_bytes(marshal.dumps((key, parsed), 4))
        except OSError: pass
    return B.Masterlist(parsed, digest)
def compat_patch_report(ctx, entries=None, *, masterlist_path=None):
    import modops, modops_conflict_patch as cp, modops_conflicts as conflicts, modops_translate as tr
    from modops_stability import LOOT_MASTERLIST_PIN
    path = Path(masterlist_path) if masterlist_path else (ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml")
    cpath = (Path(ctx.mo2) / "modops" / "tool-inputs" / "masterlist-parsed.marshal") if getattr(ctx, "mo2", None) else None
    try: masterlist = _load_masterlist(path, LOOT_MASTERLIST_PIN["sha256"], cpath)
    except (B.MasterlistError, OSError, ValueError, KeyError): return {"status": "NO_MASTERLIST"}
    enabled = list(conflicts.ordered_mods(ctx.profile_dir))
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
    names = list(dict.fromkeys([*modops.BASE_MASTERS, *tr.active_plugins(ctx.profile_dir)]))
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx)) if p.casefold() in visible]
    game, cat_path = getattr(ctx, "game", None), getattr(ctx, "catalogue", None)
    roots = ([Path(game) / "Data"] if game else []) + [ctx.mo2 / "mods" / m for m in enabled]
    report = build_report(masterlist, order, visible, make_context(order, visible, cp.FileFacts(roots, game), game), read_json_or(Path(cat_path)) if cat_path and Path(cat_path).is_file() else None, enabled)
    report["game_exe_version"] = pe_version(Path(game) / "SkyrimSE.exe") if game else None
    write_report(ctx.profile_dir, report)
    return report
