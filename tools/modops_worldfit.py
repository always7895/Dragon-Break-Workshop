"""Exterior cells where two mods do not fit together: ground, furniture overlaps, broken navmesh borders."""
import itertools, mmap, struct
from collections import Counter, defaultdict
from modops_conflict_rules import base_plugin
from modops_vfs_engine import (
    BASE_PLUGINS, COMPRESSED, _4SIII, _folded, _origin, _pk, _ranks, _u32, _up,
    decompress_record, iter_records, iter_subrecords, read_tes4,
)
OFFICIAL, OFF, FULL = frozenset(_folded(BASE_PLUGINS)), 0x820, 4096
STEP, NEAR, CLOSE, LARGE = 24, 150, 48, 512
SOLID, PLAIN = (b"STAT", b"TREE", b"FLOR", b"CONT", b"FURN"), {b"EDID", b"NAME", b"DATA", b"XSCL"}
_OBND_DEF = _pk("<6h", 0, 0, 0, LARGE, 0, 0)
def _exterior(view, start):
    """(tag, flags, form, pos, end, world form, cell form) of every record below a worldspace."""
    pos, stack = start, [(len(view), 0, 0)]
    while stack:
        end, world, cell = stack[-1]
        if pos >= end:
            stack.pop()
            continue
        tag, size, a, b = _4SIII(view, pos)
        if tag != b"GRUP":
            yield tag, a, b, pos, pos + 24 + size, world, cell
            pos += 24 + size
        elif b == 0 and view[pos + 8:pos + 12] != b"WRLD": pos += size
        else:
            stack.append((pos + size, a if b == 1 else world, a if b in (6, 8, 9) else cell))
            pos += 24
class World:
    """Exterior records of the active plugins in load order. A row is (plugin, pos, end, flags, cell)."""
    def __init__(self, meta, order, masters):
        self.meta, self.masters, self.position, self.views, self.heights = meta, masters, _ranks(order), {}, {}
        self.cells, self.lands, self.navs, self.refs = {}, {}, {}, {}
        for pk in order:
            with open(meta[pk]["path"], "rb") as f: start = read_tes4(f, len(view := mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)))["start"]
            self.views[pk], key = view, self.key(pk)
            for tag, flags, form, pos, end, world, cell in _exterior(view, start):
                row = lambda: (pk, pos, end, flags, cell and key(cell))
                if tag == b"REFR":
                    if (k := key(form))[0] not in OFFICIAL: self.refs[k] = row()
                elif tag in (b"LAND", b"NAVM"): (self.lands if tag == b"LAND" else self.navs).setdefault(key(form), []).append(row())
                elif tag == b"CELL" and world and (grid := self.subs(row()).get(b"XCLC")): self.cells[key(form)] = key(world), _up("<ii", grid)
        self.grid = {self.cells[rows[-1][4]]: k for k, rows in self.lands.items() if rows[-1][4] in self.cells}
    def __enter__(self): return self
    def __exit__(self, *_exc):
        for view in self.views.values(): view.close()
    def key(self, pk):
        names = [m.casefold() for m in self.meta[pk]["masters"]] + [pk]
        return lambda form: (_origin(names, form), form & 0xffffff)
    def name(self, pk): return self.meta[pk]["name"]
    def spots(self, cells): return sorted({self.cells[c][1] for c in cells if c in self.cells})
    def related(self, a, b): return a == b or a in self.masters[b] or b in self.masters[a]
    def subs(self, row):
        body = self.views[row[0]][row[1] + 24:row[2]]
        return dict(iter_subrecords(decompress_record(body) if row[3] & COMPRESSED else body))
    def ground(self, row):
        """33 rows of 33 heights, south-west first, or None."""
        if (k := row[:2]) not in self.heights:
            rows = self.heights[k] = []
            if raw := None if row[3] & 0x20 else self.subs(row).get(b"VHGT"):
                left, steps = _up("<f", raw)[0], _up("<1089b", raw, 4)
                for y in range(0, 1089, 33):
                    left += steps[y]
                    rows.append([h * 8 for h in itertools.accumulate((left, *steps[y + 1:y + 33]))])
        return self.heights[k] or None
def _height(ground, x, y):
    (i, y), (j, x) = divmod(y % FULL / 128, 1), divmod(x % FULL / 128, 1)
    a, b = ground[int(i)], ground[int(i) + 1]
    return (a[int(j)] * (1 - x) + a[int(j) + 1] * x) * (1 - y) + (b[int(j)] * (1 - x) + b[int(j) + 1] * x) * y
def _changed(a, b): return sum(abs(p - q) > 8 for r, s in zip(a, b) for p, q in zip(r, s))
def landscape(w):
    """(LAND records to take from another plugin {key: row}, report rows)."""
    grd, nm, cells, lands, masters = w.ground, w.name, w.cells, w.lands, w.masters
    several = {k: rows for k, rows in lands.items() if len(rows) > 1 and rows[-1][4] in cells}
    objects, chance, taken, report, cset = defaultdict(list), {}, {}, [], {rows[-1][4] for rows in several.values()}
    for k, row in w.refs.items():
        if row[4] in cset and not row[3] & OFF: objects[row[4]].append((k[0], row))
    for key, rows in several.items():
        if not grd(top := rows[-1]) or not objects[top[4]] and sum(r[0] not in OFFICIAL for r in rows) < 2: continue
        rows, lost, spot = [r for r in rows if grd(r)], Counter(), cells[top[4]][1]
        pks = [b[0] for b in rows]
        edited = lambda r: _changed(grd(r), grd(next(b for b in rows if b[0] == base_plugin(r[0], pks, masters, w.position)))) > 10
        edits = [
            r for i, r in enumerate(rows[1:-1], 2)
            if r[0] not in OFFICIAL and r[0] not in masters[top[0]] and not any(r[0] in masters[m[0]] for m in rows[i:]) and edited(r)
        ]
        for owner, row in objects[top[4]]:
            x, y, z = _up("<3f", w.subs(row).get(b"DATA", bytes(12)))
            own = [r for r in rows if r[0] == owner or r[0] in masters[owner]]
            if not own or (x // FULL, y // FULL) != spot or abs(z - (level := _height(grd(own[-1]), x, y))) >= NEAR: continue
            for r in rows: lost[r[0], owner] += abs(_height(grd(r), x, y) - level) >= STEP
        wrong = lambda r: sum(n for (land, _o), n in lost.items() if land == r[0])
        if (best := min(reversed(edits), key=wrong, default=None)) and not edited(top):
            chance[key] = best
            if wrong(best) < wrong(top): taken[key] = best
        elif wrong(top) >= 3:
            report.append({
                "cell": spot, "ground_of": nm(top[0]),
                "objects_of": sorted(nm(o) for (land, o), n in lost.items() if n and land == top[0]), "objects": wrong(top),
            })
    side = lambda g, n: ([r[-1] for r in g], [r[0] for r in g], g[-1], g[0])[n]
    def seams(row):
        world, (x, y) = cells[row[4]]
        for n, near in enumerate(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
            if (other := w.grid.get((world, near))) and (beside := grd(taken.get(other, lands[other][-1]))):
                yield other, max(abs(a - b) for a, b in zip(side(grd(row), n), side(beside, n ^ 1)))
    todo = list(taken)
    while todo:
        for other, gap in list(seams(row := taken[todo.pop()])):
            if gap > 16 and other not in taken and chance.get(other, "?")[0] == row[0]:
                taken[other] = chance[other]
                todo.append(other)
    for key, row in list(taken.items()):
        if (gap := max((g for _o, g in seams(row)), default=0)) > max([16, *(g for _o, g in seams(lands[key][-1]))]):
            report.append({"cell": cells[row[4]][1], "ground_of": nm(lands[key][-1][0]), "objects_of": [nm(taken.pop(key)[0])], "gap": gap})
    return taken, report
def furniture(w):
    """(plain decoration to hide, report rows) where unrelated mods put solid objects at the same spots, five or more times."""
    nm, cells, rel, sub = w.name, w.cells, w.related, w.subs
    mods, near, pairs, own, kinds, hide = defaultdict(set), defaultdict(list), defaultdict(list), defaultdict(list), {}, {}
    rows = [(k, r) for k, r in w.refs.items() if not r[3] & OFF and r[4] in cells]
    for key, row in rows: mods[row[4]].add(key[0])
    busy = {c for c, names in mods.items() if any(not rel(a, b) for a, b in itertools.combinations(names, 2))}
    for key, row in rows:
        if row[4] not in busy or b"NAME" not in (subs := sub(row)): continue
        at = _up("<3f", subs.get(b"DATA", bytes(12)))
        thing = key, row, w.key(row[0])(_u32(subs[b"NAME"])), at, subs
        own[key[0], row[4]].append(thing)
        near[cells[row[4]][0], *(int(p // CLOSE) for p in at)].append(thing)
    for (world, *at), here in near.items():
        for step in itertools.product((-1, 0, 1), repeat=3):
            for a, b in itertools.product(here, near.get((world, *map(sum, zip(at, step))), ())):
                if a[0][0] < b[0][0] and not rel(a[0][0], b[0][0]) and max(abs(p - q) for p, q in zip(a[3], b[3])) < CLOSE:
                    pairs[a[0][0], b[0][0]].append((a, b))
    wanted = {o[2] for both in pairs.values() for pair in both for o in pair}
    for origin in {k[0] for k in wanted} & set(w.views):
        view, key = w.views[origin], w.key(origin)
        for pos, tag, flags, form, end, _d in iter_records(view, len(view), 24 + _u32(view, 4), top=SOLID):
            if tag in SOLID and key(form) in wanted and b"marker" not in (subs := sub((origin, pos, end, flags))).get(b"EDID", b"").lower():
                box = _up("<6h", subs.get(b"OBND", _OBND_DEF))
                kinds[key(form)] = tag, max(box[3] - box[0], box[4] - box[1]), box[5] - box[2]
    pairs = {ns: solid for ns, both in pairs.items() if len(solid := [pair for pair in both if all(o[2] in kinds for o in pair)]) >= 5}
    size = lambda o, n: kinds[o[2]][n] * _up("<f", o[4].get(b"XSCL", b"\0\0\x80?"))[0]
    todo = []
    for names, both in pairs.items():
        small = min(names, key=lambda m: sum(len(own[m, c]) for c in {o[1][4] for pair in both for o in pair}))
        todo.extend(sorted(pair, key=lambda o: (kinds[o[2]][0] != b"TREE", o[0][0] != small)) for pair in both)
    for loser, other in sorted(todo, key=lambda pair: kinds[pair[0][2]][0] == b"TREE"):
        if other[0] not in hide and kinds[loser[2]][0] in SOLID[:3] and size(loser, 1) < LARGE and set(loser[4]) <= PLAIN and not loser[1][3] & 0x400:
            hide.setdefault(loser[0], (loser, other))
    carries = lambda o, v: (
        v[0] not in hide and max(abs(p - q) for p, q in zip(o[3][:2], v[3])) <= size(o, 1) / 2 and abs(o[3][2] - v[3][2]) <= size(o, 2) + STEP
    )
    while kept := [k for k, (o, _other) in hide.items() if any(carries(o, v) for v in own[k[0], o[1][4]])]:
        for k in kept: del hide[k]
    report = [
        {"mods": [*map(nm, ns)], "cells": w.spots({o[1][4] for pair in both for o in pair}), "overlaps": len(both),
         "left": sum(not any(o[0] in hide for o in pair) for pair in both)}
        for ns, both in pairs.items()
    ]
    return [{"reference": f"{nm(k[0])}:{k[1]:06X}", "hidden_by": nm(other[0][0]), "shown_by": nm(k[0])} for k, (_o, other) in hide.items()], report
def navmesh(w):
    """Broken exterior navmesh borders per pair of mods, beyond those of the official files."""
    navs, known = w.navs, {}
    def links(row):
        if row and row[:2] not in known:
            raw, known[row[:2]] = b"" if row[3] & 0x20 else w.subs(row).get(b"NVNM", b""), (0, ())
            if raw:
                at = 20 + 12 * _u32(raw, 16)
                size = _u32(raw, at)
                at += 8 + 16 * size
                known[row[:2]] = size, [(w.key(row[0])(form), tri) for form, tri in struct.iter_unpack("<4xIh", raw[at:at + 10 * _u32(raw, at - 4)])]
        return known[row[:2]] if row else (0, ())
    def broken(keys, pick):
        out = {}
        for k in keys:
            for other, tri in links(pick(k))[1]:
                size, back = links(pick(other))
                if not 0 <= tri < size or all(k != b for b, _t in back):
                    out[k, other] = "missing" if not size else "one way" if 0 <= tri < size else "triangle"
        return out
    win = lambda k: navs.get(k, (None,))[-1]
    first = lambda k: next((r for r in reversed(navs.get(k, ())) if r[0] in OFFICIAL), None)
    around = lambda keys, *picks: {*keys, *(o for k in keys for pick in picks for o, _t in links(pick(k))[1] if o in navs)}
    ours, pairs, report = around({k for k in navs if win(k)[0] not in OFFICIAL}, win, first), defaultdict(dict), []
    old = broken(ours, first)
    for (k, other), kind in broken(ours, win).items():
        if (k, other) not in old: pairs[tuple(sorted({win(k)[0], win(other)[0] if win(other) else other[0]}))][k, other] = kind
    for mods, bad in pairs.items():
        turned = {} if len(mods) < 2 or w.related(*mods) or {*mods} & OFFICIAL else {
            k: next(r for r in reversed(navs[k]) if r[0] in mods and r[0] != win(k)[0])
            for k in ours if win(k)[0] in mods and {*mods} <= {r[0] for r in navs[k]}
        }
        turn = lambda k: turned.get(k) or win(k)
        scope = around({*turned, *(k for pair in bad for k in pair if k in navs)}, win, turn)
        now, then = (len(broken(scope, pick).keys() - old.keys()) for pick in (win, turn))
        report.append({
            "mods": [*map(w.name, (m for m in mods if m in w.meta))], "borders": len(bad), **Counter(bad.values()),
            "cells": w.spots(win(k)[4] for k, _o in bad)[:8], "swap": then - now if turned else None,
        })
    return sorted(report, key=lambda r: -r["borders"])
def check(meta, order, masters):
    """({LAND key: row to forward}, decoration to hide, report) of these plugins."""
    with World(meta, order, masters) as w:
        (land, ground), (hide, places) = landscape(w), furniture(w)
        moved = sorted([*w.cells[row[4]][1], w.name(row[0])] for row in land.values())
        return land, hide, {"ground_moved": moved, "landscape": ground, "furniture": places, "navmesh": navmesh(w)}
