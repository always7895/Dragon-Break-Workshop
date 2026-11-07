"""Deterministic topological MO2 load ordering with the Python standard library."""

def topological(nodes, predecessors, rank=None):
    """Return every node after its predecessors, or raise on a cycle."""
    nodes = list(nodes)
    if len(nodes) != len(set(nodes)):
        raise ValueError("duplicate entries")
    available = set(nodes)
    dep = {node: set(predecessors.get(node, ())) for node in nodes}
    if any(node in sources or not sources <= available for node, sources in dep.items()):
        raise ValueError("invalid dependency reference")
    positions = {n: i for i, n in enumerate(nodes)}
    rank = rank or {}
    ordered = []
    while dep:
        ready = [n for n, requirements in dep.items() if not requirements]
        if not ready:
            raise ValueError("dependency cycle")
        picked = min(ready, key=lambda n: (rank.get(n, positions[n]), positions[n], str(n).casefold()))
        ordered.append(picked)
        del dep[picked]
        for requirements in dep.values():
            requirements.discard(picked)
    return ordered


def sort_mod_priority(selected, dependencies, rules=(), *, sealed_rules=None, name_key=str.casefold):
    """Highest-first MO2 asset priority: dependents precede their dependencies."""
    selected = list(selected)
    deps = {node: list(dependencies.get(node, ())) for node in selected}
    # Validate the dependency graph for cycles in its normal direction first.
    topological(selected, deps)
    reverse = {node: [] for node in selected}
    for node, parents in deps.items():
        for parent in parents:
            reverse[parent].append(node)
    for rule in rules:
        if rule.get("kind") == "mod_after":
            reverse[rule["dependency"]].append(rule["mod"])
    return topological(selected, reverse)


def sort_plugin_order(plugins, masters, rank=None):
    """Earliest-first plugin load order, preserving observed TES4 MAST dependencies."""
    return topological(plugins, masters, rank)
