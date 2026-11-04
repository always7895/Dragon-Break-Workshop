"""Pure S7 ordering. Callers supply sealed rules and the existing NTFS name key.

Asset priority is highest-first; plugin order is earliest-loaded-first. Neither
accepts category membership. No filesystem discovery or implicit base masters.
"""
import functools
import hashlib
import heapq
import json
import re


# Tool input bound for a plugin list (not an engine statement): a legal list holds 254 full and 4096 light
# plugins, and plugins.txt also lists disabled entries. Every other list keeps its own 4096 bound.
PLUGIN_ROWS_MAX = 8192


class SortError(ValueError):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def _need(condition, code, detail):
    if not condition:
        raise SortError(code, detail)


def _closed(function):
    """Malformed caller observations are refusals, never leaked low-level exceptions."""
    @functools.wraps(function)
    def guarded(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except SortError:
            raise
        except (TypeError, KeyError, AttributeError, IndexError, ValueError, RecursionError, OverflowError) as exc:
            raise SortError("SORT_INPUT", "malformed observation: " + type(exc).__name__) from exc
    return guarded


def _names(values, name_key, label, limit=4096):
    _need(type(values) is list and len(values) <= limit, "SORT_INPUT", label)
    result = {}
    for value in values:
        _need(type(value) is str and 0 < len(value) <= 255 and not any(
            ord(c) < 32 or c in '/\\:*?<>|"' for c in value), "SORT_INPUT", label)
        key = name_key(value)
        _need(key not in result, "SORT_DUPLICATE", value)
        result[key] = value
    return result


@_closed
def validate_rules(rules, mods, plugins, *, sealed_rules, name_key):
    """Validate closed rules against their exact sealed/evidence-bound projection.

    basis.kind is SEALED_DEPENDENCY/SEALED_OPTION for mod edges, or
    RUNTIME/MASTER/SEALED_OPTION for plugin edges; basis.sha256 binds its source.
    The caller obtains sealed_rules from verified input, never from rules itself.
    """
    mod_names = _names(mods, name_key, "mods")
    plugin_names = _names(plugins, name_key, "plugins", PLUGIN_ROWS_MAX)
    _need(type(rules) is list and len(rules) <= 16384, "SORT_RULE", "rules")
    seen = set()
    for rule in rules:
        _need(type(rule) is dict, "SORT_RULE", "object required")
        kind = rule.get("kind")
        _need(kind in ("mod_after", "plugin_after"), "SORT_RULE", "unknown rule kind")
        left, right = ("mod", "dependency") if kind == "mod_after" else ("plugin", "predecessor")
        _need(set(rule) == {"kind", left, right, "basis"}, "SORT_RULE", "rule keys")
        basis = rule["basis"]
        allowed = ("SEALED_DEPENDENCY", "SEALED_OPTION") if kind == "mod_after" else ("RUNTIME", "MASTER", "SEALED_OPTION")
        _need(type(basis) is dict and set(basis) == {"kind", "sha256"}
              and basis["kind"] in allowed and type(basis["sha256"]) is str
              and re.fullmatch(r"[0-9a-f]{64}", basis["sha256"]) is not None,
              "SORT_RULE", "unbound rule")
        nodes = mod_names if kind == "mod_after" else plugin_names
        for field in (left, right):
            _need(type(rule[field]) is str and name_key(rule[field]) in nodes,
                  "SORT_NODE", str(rule[field]))
        edge = (kind, name_key(rule[left]), name_key(rule[right]))
        _need(edge[1] != edge[2] and edge not in seen, "SORT_RULE", "self/duplicate edge")
        seen.add(edge)
    _need(rules == sealed_rules, "SORT_RULE_BINDING", "rules differ from sealed projection")
    return rules


def _dag(nodes, edges, key):
    successors = {n: [] for n in nodes}
    degree = {n: len(edges[n]) for n in nodes}
    for node, predecessors in edges.items():
        for predecessor in predecessors:
            successors[predecessor].append(node)
    ready = [(key(n), n) for n in nodes if not degree[n]]
    heapq.heapify(ready)
    result = []
    while ready:
        _, node = heapq.heappop(ready)
        result.append(node)
        for successor in successors[node]:
            degree[successor] -= 1
            if degree[successor] == 0:
                heapq.heappush(ready, (key(successor), successor))
    _need(len(result) == len(nodes), "SORT_CYCLE", "contradictory order constraints")
    return result


def _dependencies(selected, dependencies):
    _need(type(dependencies) is dict and set(dependencies) == set(selected),
          "SORT_DEPENDENCY", "complete selected dependency map required")
    edges = {}
    for node, values in dependencies.items():
        _need(type(values) is list and len(values) <= 4096 and all(type(v) is str for v in values),
              "SORT_DEPENDENCY", node)
        _need(len(set(values)) == len(values) and set(values) <= set(selected)
              and node not in values, "SORT_DEPENDENCY", node)
        edges[node] = set(values)
    _dag(selected, edges, lambda n: n)
    return edges


@_closed
def sort_mod_priority(selected, dependencies, rules, *, sealed_rules, name_key):
    """Dependents/explicit mod_after winners precede dependencies in MO2 priority."""
    _names(selected, name_key, "selected")
    validate_rules(rules, selected, [], sealed_rules=sealed_rules, name_key=name_key)
    deps = _dependencies(selected, dependencies)
    # Reverse the dependency edges, not the plugin order or the completed list.
    edges = {node: set() for node in selected}
    for node, predecessors in deps.items():
        for predecessor in predecessors:
            edges[predecessor].add(node)
    by_key = {name_key(n): n for n in selected}
    for rule in rules:
        edges[by_key[name_key(rule["dependency"])]].add(by_key[name_key(rule["mod"])] )
    rank = {n: i for i, n in enumerate(selected)}
    return _dag(selected, edges, lambda n: (rank[n], name_key(n), n))


@_closed
def sort_plugin_order(plugins, selected, dependencies, runtime_base, rules, *, sealed_rules, name_key):
    """Keep actual TES4 masters, master flags, and explicit base/CC nodes distinct."""
    _names(selected, name_key, "selected")
    _need(type(plugins) is list and len(plugins) <= PLUGIN_ROWS_MAX, "SORT_INPUT", "plugins")
    fields = {"name", "provider", "file", "masters", "esm", "light", "enabled", "base_or_cc"}
    for row in plugins:
        _need(type(row) is dict and set(row) == fields, "SORT_INPUT", "plugin fields")
        _need(all(type(row[k]) is bool for k in ("esm", "light", "enabled", "base_or_cc")),
              "SORT_INPUT", "plugin flags")
        _need(type(row["provider"]) is str, "SORT_INPUT", "provider")
        _need(type(row["file"]) is dict and type(row["file"].get("sha256")) is str
              and re.fullmatch(r"[0-9a-f]{64}", row["file"]["sha256"]) is not None,
              "SORT_INPUT", "actual plugin bytes required")
    names = _names([p["name"] for p in plugins], name_key, "plugin providers", PLUGIN_ROWS_MAX)
    base = _names(runtime_base, name_key, "runtime base sequence", PLUGIN_ROWS_MAX)
    rows = {name_key(p["name"]): p for p in plugins}
    _need(set(base) == {k for k, p in rows.items() if p["base_or_cc"]},
          "SORT_BASE", "exact observed base/CC sequence required")
    deps = _dependencies(selected, dependencies)
    closure = {}
    for node in _dag(selected, deps, lambda n: n):
        closure[node] = set(deps[node])
        for predecessor in deps[node]:
            closure[node].update(closure[predecessor])
    validate_rules(rules, [], list(names.values()), sealed_rules=sealed_rules, name_key=name_key)
    base_rank = {name_key(n): i for i, n in enumerate(runtime_base)}
    edges = {k: set() for k, p in rows.items() if p["enabled"]}
    for key, row in rows.items():
        _need(row["base_or_cc"] or row["provider"] in deps, "SORT_PROVIDER", row["name"])
        _need(not row["base_or_cc"] or row["enabled"], "SORT_BASE", "disabled base/CC")
        masters = _names(row["masters"], name_key, "TES4 masters")
        for master in masters:
            _need(master in rows and (not row["enabled"] or rows[master]["enabled"]),
                  "SORT_MISSING_MASTER", row["name"] + " -> " + masters[master])
            provider = rows[master]
            _need(provider["base_or_cc"] or provider["provider"] == row["provider"]
                  or provider["provider"] in closure.get(row["provider"], set()),
                  "SORT_UNDECLARED_MASTER", row["name"])
            _need(not row["esm"] or provider["esm"], "SORT_MASTER_CLASS", row["name"])
            _need(not row["base_or_cc"] or (provider["base_or_cc"] and base_rank[master] < base_rank[key]),
                  "SORT_BASE", "runtime base sequence contradicts " + row["name"] + " masters")
            if row["enabled"]:
                edges[key].add(master)
    # Class precedence is a hard constraint, not merely a ready-node tie break.
    masters = {k for k in edges if rows[k]["esm"]}
    for key in edges:
        if not rows[key]["esm"]:
            edges[key].update(masters)
    for rule in rules:
        node, pred = name_key(rule["plugin"]), name_key(rule["predecessor"])
        _need(node in edges and pred in edges, "SORT_NODE", "rule names disabled plugin")
        edges[node].add(pred)
    selected_rank = {n: i for i, n in enumerate(selected)}
    def key(n):
        row = rows[n]
        return (0, base_rank[n], n) if n in base_rank else (1, selected_rank[row["provider"]], n)
    return [rows[k]["name"] for k in _dag(list(edges), edges, key)]


@_closed
def verify_plugin_order(order, plugins, selected, dependencies, runtime_base, rules, *, sealed_rules, name_key):
    expected = sort_plugin_order(plugins, selected, dependencies, runtime_base, rules,
                                 sealed_rules=sealed_rules, name_key=name_key)
    _need(type(order) is list and order == expected, "SORT_ORDER_DRIFT", "plugin order differs")
    return order


@_closed
def order_bindings(asset_highest_first, plugin_earliest_first, rules, plugin_metadata):
    """Bind independently computed orders; validation remains with both sorters."""
    for label, values, limit in (("asset order", asset_highest_first, 4096), ("plugin order", plugin_earliest_first, PLUGIN_ROWS_MAX)):
        _need(type(values) is list and len(values) <= limit and all(type(v) is str for v in values)
              and len(set(values)) == len(values), "SORT_INPUT", label)
    _need(type(plugin_metadata) is list and len(plugin_metadata) <= PLUGIN_ROWS_MAX, "SORT_INPUT", "plugin metadata")
    return {"asset_highest_first": list(asset_highest_first),
            "plugin_earliest_first": list(plugin_earliest_first),
            "rules_sha256": hashlib.sha256(json.dumps(rules, sort_keys=True, separators=(",", ":"),
                                                        ensure_ascii=False, allow_nan=False).encode()).hexdigest(),
            "plugin_metadata": plugin_metadata, "capacity_status": "NOT_ADMITTED_S7A"}
