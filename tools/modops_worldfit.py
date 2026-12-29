import itertools, mmap, struct
from collections import Counter, defaultdict
from modops_conflict_rules import base_plugin
from modops_vfs_engine import (
    BASE_PLUGINS, COMPRESSED, _4SIII, _folded, _origin, _pk, _ranks, _u32, _up,
    decompress_record, iter_records, iter_subrecords, read_tes4,
)
from modops_shared import (
    ap, gt, lge, lgt, llt, mk, nany, nv, nx, push, sk, sub2, vapp, veq, vget, vin, vl, vne, vnin,
)
OFFICIAL = frozenset(_folded(BASE_PLUGINS))
OFF = 0x820
FULL = 4096
STEP = 24
NEAR = 150
CLOSE = 48
LARGE = 512
SOLID = (b"STAT", b"TREE", b"FLOR", b"CONT", b"FURN")
PLAIN = {b"EDID", b"NAME", b"DATA", b"XSCL"}
_OBND_DEF = _pk("<6h", 0, 0, 0, LARGE, 0, 0)
def _exterior(view, start):
    pos = start
    stack = [(len(view), 0, 0)]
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
            ap(stack, pos + size, a if b == 1 else world, a if b in (6, 8, 9) else cell)
            pos += 24
class World:
    def __init__(self, meta, order, masters):
        self.meta, self.masters, self.position, self.views, self.heights = meta, masters, _ranks(order), {}, {}
        self.cells, self.lands, self.navs, self.refs = {}, {}, {}, {}
        for pk in order:
            with open(sub2(meta, pk, "path"), "rb") as f: start = read_tes4(f, len(view := mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)))["start"]
            self.views[pk], key = view, self.key(pk)
            for tag, flags, form, pos, end, world, cell in _exterior(view, start):
                def row(): return (pk, pos, end, flags, cell and key(cell))
                if tag == b"REFR":
                    if vnin(k := key(form), 0, OFFICIAL): self.refs[k] = row()
                elif tag in (b"LAND", b"NAVM"): push(self.lands if tag == b"LAND" else self.navs, key(form), row())
                elif tag == b"CELL" and world and (grid := self.subs(row()).get(b"XCLC")): self.cells[key(form)] = key(world), _up("<ii", grid)
        self.grid = {self.cells[sub2(rows, -1, 4)]: k for k, rows in self.lands.items() if vin(rows[-1], 4, self.cells)}
    def __enter__(self): return self
    def __exit__(self, *_exc):
        for view in self.views.values(): view.close()
    def key(self, pk):
        names = [m.casefold() for m in sub2(self.meta, pk, "masters")] + [pk]
        return lambda form: (_origin(names, form), form & 0xffffff)
    def name(self, pk): return sub2(self.meta, pk, "name")
    def spots(self, cells): return sorted({sub2(self.cells, c, 1) for c in cells if c in self.cells})
    def related(self, a, b): return a == b or a in self.masters[b] or b in self.masters[a]
    def subs(self, row):
        body = self.views[row[0]][row[1] + 24:row[2]]
        return dict(iter_subrecords(decompress_record(body) if row[3] & COMPRESSED else body))
    def ground(self, row):
        if (k := row[:2]) not in self.heights:
            rows = self.heights[k] = []
            if raw := None if row[3] & 0x20 else self.subs(row).get(b"VHGT"):
                left = _up("<f", raw)[0]
                steps = _up("<1089b", raw, 4)
                for y in range(0, 1089, 33):
                    left += steps[y]
                    rows.append([h * 8 for h in itertools.accumulate((left, *steps[y + 1:y + 33]))])
        return self.heights[k] or None
def _height(ground, x, y):
    (i, y), (j, x) = divmod(y % FULL / 128, 1), divmod(x % FULL / 128, 1)
    a = ground[int(i)]
    b = ground[int(i) + 1]
    _c0 = int(j)
    return (a[_c0] * (1 - x) + a[_c0 + 1] * x) * (1 - y) + (b[_c0] * (1 - x) + b[_c0 + 1] * x) * y
def _changed(a, b): return sum(abs(p - q) > 8 for r, s in zip(a, b) for p, q in zip(r, s))
def landscape(w):
    grd, nm, cells, lands, masters = w.ground, w.name, w.cells, w.lands, w.masters
    several = {k: rows for k, rows in lands.items() if lgt(rows, 1) and vin(rows[-1], 4, cells)}
    objects, chance, taken, report, cset = defaultdict(list), {}, {}, [], {sub2(rows, -1, 4) for rows in several.values()}
    for k, row in w.refs.items():
        if vin(row, 4, cset) and not row[3] & OFF: vapp(objects, row[4], (k[0], row))
    for key, rows in several.items():
        if not grd(top := rows[-1]) or nv(objects, top[4]) and sum(vnin(r, 0, OFFICIAL) for r in rows) < 2: continue
        rows, lost, spot = [r for r in rows if grd(r)], Counter(), sub2(cells, top[4], 1)
        pks = [b[0] for b in rows]
        def edited(r): return _changed(grd(r), grd(next(b for b in rows if veq(b, 0, base_plugin(r[0], pks, masters, w.position))))) > 10
        edits = [
            r for i, r in enumerate(rows[1:-1], 2)
            if vnin(r, 0, OFFICIAL) and vnin(r, 0, masters[top[0]]) and nany((vin(r, 0, masters[m[0]]) for m in rows[i:])) and edited(r)
        ]
        for owner, row in objects[top[4]]:
            x, y, z = _up("<3f", w.subs(row).get(b"DATA", bytes(12)))
            own = [r for r in rows if veq(r, 0, owner) or vin(r, 0, masters[owner])]
            if not own or (x // FULL, y // FULL) != spot or abs(z - (level := _height(grd(own[-1]), x, y))) >= NEAR: continue
            for r in rows: lost[r[0], owner] += abs(_height(grd(r), x, y) - level) >= STEP
        def wrong(r): return sum(n for (land, _o), n in lost.items() if land == r[0])
        if (best := min(reversed(edits), key=wrong, default=None)) and not edited(top):
            chance[key] = best
            if wrong(best) < wrong(top): taken[key] = best
        elif wrong(top) >= 3:
            report.append(mk('cell ground_of objects_of objects',
                spot, nm(top[0]), sorted(nm(o) for (land, o), n in lost.items() if n and land == top[0]), wrong(top),
            ))
    def side(g, n): return ([r[-1] for r in g], [r[0] for r in g], g[-1], g[0])[n]
    def seams(row):
        world, (x, y) = cells[row[4]]
        for n, near in enumerate(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
            if (other := w.grid.get((world, near))) and (beside := grd(taken.get(other, sub2(lands, other, -1)))):
                yield other, max(abs(a - b) for a, b in zip(side(grd(row), n), side(beside, n ^ 1)))
    todo = list(taken)
    while todo:
        for other, gap in list(seams(row := taken[todo.pop()])):
            if gap > 16 and other not in taken and veq(chance.get(other, "?"), 0, row[0]):
                taken[other] = chance[other]
                todo.append(other)
    for key, row in list(taken.items()):
        if (gap := max((g for _o, g in seams(row)), default=0)) > max([16, *(g for _o, g in seams(sub2(lands, key, -1)))]):
            report.append(mk('cell ground_of objects_of gap', sub2(cells, row[4], 1), nm(sub2(lands[key], -1, 0)), [nm(taken.pop(key)[0])], gap))
    return taken, report
def furniture(w):
    nm = w.name
    cells = w.cells
    rel = w.related
    sub = w.subs
    mods, near, pairs, own, kinds, hide = defaultdict(set), defaultdict(list), defaultdict(list), defaultdict(list), {}, {}
    rows = [(k, r) for k, r in w.refs.items() if not r[3] & OFF and vin(r, 4, cells)]
    for key, row in rows: mods[row[4]].add(key[0])
    busy = {c for c, names in mods.items() if any(not rel(a, b) for a, b in itertools.combinations(names, 2))}
    for key, row in rows:
        if vnin(row, 4, busy) or b"NAME" not in (subs := sub(row)): continue
        at = _up("<3f", subs.get(b"DATA", bytes(12)))
        thing = key, row, w.key(row[0])(_u32(subs[b"NAME"])), at, subs
        vapp(own, (key[0], row[4]), thing)
        vapp(near, (sub2(cells, row[4], 0), *(int(p // CLOSE) for p in at)), thing)
    for (world, *at), here in near.items():
        for step in itertools.product((-1, 0, 1), repeat=3):
            for a, b in itertools.product(here, gt(near, (world, *map(sum, zip(at, step))))):
                _c0 = sub2(a, 0, 0)
                _c1 = sub2(b, 0, 0)
                if _c0 < _c1 and not rel(_c0, _c1) and max(abs(p - q) for p, q in zip(a[3], b[3])) < CLOSE:
                    vapp(pairs, (_c0, _c1), (a, b))
    wanted = {o[2] for both in pairs.values() for pair in both for o in pair}
    for origin in {k[0] for k in wanted} & set(w.views):
        view = w.views[origin]
        key = w.key(origin)
        for pos, tag, flags, form, end, _d in iter_records(view, len(view), 24 + _u32(view, 4), top=SOLID):
            if tag in SOLID and key(form) in wanted and b"marker" not in (subs := sub((origin, pos, end, flags))).get(b"EDID", b"").lower():
                box = _up("<6h", subs.get(b"OBND", _OBND_DEF))
                kinds[key(form)] = tag, max(box[3] - box[0], box[4] - box[1]), box[5] - box[2]
    pairs = {ns: solid for ns, both in pairs.items() if lge(solid := [pair for pair in both if all(vin(o, 2, kinds) for o in pair)], 5)}
    def size(o, n): return sub2(kinds, o[2], n) * _up("<f", vget(o, 4, b"XSCL", b"\0\0\x80?"))[0]
    todo = []
    for names, both in pairs.items():
        small = min(names, key=lambda m: sum(vl(own, (m, c)) for c in {sub2(o, 1, 4) for pair in both for o in pair}))
        todo.extend(sk(pair, lambda o: (vne(kinds[o[2]], 0, b"TREE"), vne(o[0], 0, small))) for pair in both)
    for loser, other in sk(todo, lambda pair: veq(kinds[pair[0][2]], 0, b"TREE")):
        if vnin(other, 0, hide) and vin(kinds[loser[2]], 0, SOLID[:3]) and size(loser, 1) < LARGE and set(loser[4]) <= PLAIN and not sub2(loser, 1, 3) & 0x400:
            hide.setdefault(loser[0], (loser, other))
    carries = lambda o, v: (
        vnin(v, 0, hide) and max(abs(p - q) for p, q in zip(o[3][:2], v[3])) <= size(o, 1) / 2 and abs(sub2(o, 3, 2) - sub2(v, 3, 2)) <= size(o, 2) + STEP
    )
    while kept := [k for k, (o, _other) in hide.items() if any(carries(o, v) for v in own[k[0], sub2(o, 1, 4)])]:
        for k in kept: del hide[k]
    report = [
        mk('mods cells overlaps left',
            [*map(nm, ns)], w.spots({sub2(o, 1, 4) for pair in both for o in pair}), len(both), sum(nany((vin(o, 0, hide) for o in pair)) for pair in both),
        )
        for ns, both in pairs.items()
    ]
    return [{"reference": f"{nm(k[0])}:{k[1]:06X}", "hidden_by": nm(sub2(other, 0, 0)), "shown_by": nm(k[0])} for k, (_o, other) in hide.items()], report
def navmesh(w):
    navs = w.navs
    known = {}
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
    def win(k): return navs.get(k, (None,))[-1]
    def first(k): return nx((r for r in reversed(gt(navs, k)) if vin(r, 0, OFFICIAL)))
    def around(keys, *picks): return {*keys, *(o for k in keys for pick in picks for o, _t in links(pick(k))[1] if o in navs)}
    ours = around({k for k in navs if vnin(win(k), 0, OFFICIAL)}, win, first)
    pairs = defaultdict(dict)
    report = []
    old = broken(ours, first)
    for (k, other), kind in broken(ours, win).items():
        if (k, other) not in old: pairs[tuple(sorted({win(k)[0], win(other)[0] if win(other) else other[0]}))][k, other] = kind
    for mods, bad in pairs.items():
        turned = {} if llt(mods, 2) or w.related(*mods) or {*mods} & OFFICIAL else {
            k: next(r for r in reversed(navs[k]) if vin(r, 0, mods) and vne(r, 0, win(k)[0]))
            for k in ours if vin(win(k), 0, mods) and {*mods} <= {r[0] for r in navs[k]}
        }
        def turn(k): return turned.get(k) or win(k)
        scope = around({*turned, *(k for pair in bad for k in pair if k in navs)}, win, turn)
        now, then = (len(broken(scope, pick).keys() - old.keys()) for pick in (win, turn))
        report.append({
            "mods": [*map(w.name, (m for m in mods if m in w.meta))], "borders": len(bad), **Counter(bad.values()),
            "cells": w.spots(win(k)[4] for k, _o in bad)[:8], "swap": then - now if turned else None,
        })
    return sk(report, lambda r: -r["borders"])
def check(meta, order, masters):
    with World(meta, order, masters) as w:
        (land, ground), (hide, places) = landscape(w), furniture(w)
        moved = sorted([*sub2(w.cells, row[4], 1), w.name(row[0])] for row in land.values())
        return land, hide, mk('ground_moved landscape furniture navmesh', moved, ground, places, navmesh(w))
