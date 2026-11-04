"""S7 pure graph behavior and shared in-memory evidence fixtures; no live roots."""
import copy
import hashlib
import sys
import unittest
from pathlib import Path

DRIVE = "C" + ":"  # no drive-path literal in the source (the public-export privacy gate)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_sort as sort
import new_modlist as s7


def digest(data=b"fixture"):
    return hashlib.sha256(data).hexdigest()


def root(name="instance", identity="10"):
    return {"path": DRIVE + "/fixture/" + name, "identity": ["1", identity]}


def file(path, data=b"payload", identity="11"):
    return {"path": path, "bytes": len(data), "sha256": digest(data), "identity": ["1", identity]}


def plugin(name, provider, masters=(), esm=False, base=False):
    return {"name": name, "provider": provider, "file": file(name), "masters": list(masters),
            "esm": esm, "light": False, "enabled": True, "base_or_cc": base}


def rule(kind, left, right):
    a, b = ("mod", "dependency") if kind == "mod_after" else ("plugin", "predecessor")
    return {"kind": kind, a: left, b: right, "basis": {"kind": "SEALED_OPTION", "sha256": digest()}}


class PureFixture(unittest.TestCase):
    """Raw bytes and sensors are bounded synthetic observations, not fake installs."""
    def setUp(self):
        self.evidence = {}
        self.content = {}
        self.name_key = str.upper  # ASCII-only fixture; production injects modops.name_key.
        self.reference = self.ref(b"qualified observation", "observation")
        self.actor = {"installer": {"pid": 123, "creation_filetime": "999"}, "job": None}
        self.next_actor = {"installer": {"pid": 124, "creation_filetime": "1000"}, "job": None}
        bindings = {k: self.reference for k in "plan seal acquisition qualification runtime_row toolchain policy amendment consent instance_doc formal_baseline".split()}
        bindings.update(implementation_commit="a" * 40, implementation_tree_sha256=digest(), schema_sha256=digest())
        self.protection = {k: self.reference for k in "formal real_mo2 game nxm_ini nxm_registry".split()}
        self.intent = s7.seal({"schema": "modops.s7-install-intent.v1", "run_id": "run", "trial_id": "trial", "operation_id": "operation",
            "bindings": bindings, "instance": root(), "mods_root": root("instance/mods", "20"),
            "profiles_root": root("instance/profiles", "21"), "work_parent": root("work", "22"),
            "new_work_root": DRIVE + "/fixture/work/new", "new_mod_paths": ["mods/visual", "mods/core"],
            "new_profile_path": "profiles/trial", "category_taxonomy": file("categories.dat"),
            "normalization_qualification": self.reference, "pre_snapshot": self.reference, "protection": self.protection})
        self.intent_ref = self.ref(self.intent, "intent")
        self.entry = s7.seal({"schema": "modops.entry-receipt.v1", "entry": "install_publish", "capability": "install_categorize_sort",
                             "run_id": "run", "evidence_sha256": self.intent["sha256"], "decision": "PROCEED"})
        self.entry_ref = self.ref(self.entry, "entry")
        self.archive = {"path": DRIVE + "/fixture/archive.zip", "identity": ["1", "30"], "bytes": 7, "sha256": digest(b"archive")}
        self.listing = s7.seal({"schema": "modops.s7-extraction-listing.v1", "archive": self.archive, "format": "ZIP", "entries": [
            {"path": "meshes/a.nif", "kind": "FILE", "bytes": 7, "crc32": "12345678"},
            {"path": "empty", "kind": "DIR", "bytes": None, "crc32": None}]})
        self.tree = self.tree_doc()
        self.extract = {"archive": self.archive, "listing": self.ref(self.listing, "listing"), "root": self.tree["root"],
                        "installer": self.actor["installer"], "backend": "ZIP_STDLIB", "argv": [], "cwd": root("work", "22"),
                        "timeout_ms": None, "toolchain": self.reference, "job": None}
        self.categories = {"User Interface": 3, "Models and Textures": 9, "Utilities": 4}
        self.features = {"visual": ["textures", "interface"], "core": ["utility"]}
        self.category = self.category_map()
        self.game = s7.seal({"schema": "modops.s7-game-inventory.v1", "runtime_row_sha256": digest(), "game_data": root("game/Data", "31"),
                            "masters": [plugin("Base.esm", "base", esm=True, base=True), plugin("CC.esl", "cc", ["Base.esm"], True, True)],
                            "archives": [], "cc_manifest": self.reference, "complete": True})

    def ref(self, document, label=None):
        data = document if type(document) is bytes else s7.canonical(document)
        known = next((path for path, stored in self.evidence.items() if stored == data), None)
        path = known or (label or "evidence-" + str(len(self.evidence))) + ".json"
        self.evidence[path] = data
        return {"path": path, "bytes": len(data), "sha256": digest(data)}

    def tree_doc(self):
        f = file("meshes/a.nif")
        f["crc32"] = "12345678"
        return s7.seal({"schema": "modops.s7-tree-inventory.v1", "root": root("work/new/extract", "40"),
                        "dirs": [{"path": "meshes", "identity": ["1", "41"]}, {"path": "empty", "identity": ["1", "42"]}], "files": [f]})

    def category_map(self, **updates):
        args = dict(selected=["visual", "core"], features=self.features, categories=self.categories, plan_sha256=digest(),
                    categories_file=file("categories.dat"), expected_categories_file=file("categories.dat"), name_key=self.name_key)
        args.update(updates)
        return s7.build_category_map(**args)

    def event(self, phase, previous=None, **payload):
        value = {k: None for k in "intent_recovery staged_binding stage_write created extract_intent extracted extract_aborted scratch lease_intent lease_held receipt result_code".split()}
        value.update(schema="modops.s7-install-journal.v1", run_id="run", trial_id="trial", operation_id="operation",
                     sequence=0 if previous is None else previous["sequence"] + 1,
                     previous_sha256=None if previous is None else previous["sha256"], phase=phase, actor=self.actor,
                     intent=self.intent_ref, entry_receipt=self.entry_ref, nodes=[])
        value.update(payload)
        return s7.seal(value)

    def process_query(self, actor=None, **updates):
        actor = actor or self.actor
        value = dict(schema="modops.s7-process-end.v1", expected=actor["installer"], observed=actor["installer"],
                     state="EXITED", signaled=True, win32_error=None)
        value.update(updates)
        return s7.seal(value)

    def recovery(self, event, observation, kind="DIR", **updates):
        value = dict(schema="modops.s7-intent-recovery.v1", intent_event=self.ref(event), kind=kind, installer=event["actor"]["installer"],
                     process_query=self.ref(self.process_query(event["actor"])), job=event["actor"]["job"], job_query=None,
                     observation=self.ref(observation), actor=self.next_actor)
        value.update(updates)
        return s7.seal(value)

    def work_root(self, held):
        """Journal events that create new_work_root under the Intent's work parent (identity 22); children then name identity 23."""
        write = self.event("STAGE_WRITE_INTENT", held, stage_write=self.stage_write(path=self.intent["new_work_root"], parent_identity=["1", "22"]))
        done = self.event("STAGE_WRITTEN", write, created=dict(kind="DIR", path=self.intent["new_work_root"], identity=["1", "23"],
                                                              bytes=None, sha256=None, inventory=None))
        return write, done

    def stage_write(self, kind="DIR", **updates):
        value = dict(kind=kind, path=DRIVE + "/fixture/work/new/target", parent_identity=["1", "23"], expected_root_identity=None,
                     expected_bytes=None, expected_sha256=None, inventory=None, expected_content=None, absent_before=True)
        value.update(updates)
        return value

    def tail(self, write, **updates):
        value = dict(schema="modops.s7-tail-snapshot.v1", path=write["path"], parent={"path": DRIVE + "/fixture/work/new", "identity": write["parent_identity"]},
                     kind="FILE" if write["kind"] == "FILE" else "DIR", absent=True, identity=None, bytes=None, file_sha256=None, tree=None)
        value.update(updates)
        return s7.seal(value)

    def validate_tail(self, recovery, event, observation):
        return s7.validate_intent_recovery(recovery, source_event=event, observation=observation, evidence=self.evidence,
                                          content=self.content, name_key=self.name_key)

    def staged(self, rows=()):
        nodes = []
        for i, dest in enumerate(self.intent["new_mod_paths"] + [self.intent["new_profile_path"]]):
            r = root("work/new/" + str(i), str(50 + i))
            names = ["settings.ini", "modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt", "Skyrim.ini"] if dest.startswith("profiles/") else ["meta.ini"]
            files = [{**file(n, identity=str(100 + i * 10 + j)), "crc32": "12345678"} for j, n in enumerate(names)]
            tree = s7.seal({"schema": "modops.s7-tree-inventory.v1", "root": r, "dirs": [], "files": files})
            nodes.append({"kind": "PROFILE" if dest.startswith("profiles/") else "MOD", "staged_path": r["path"],
                          "destination": dest, "identity": r["identity"], "inventory": self.ref(tree)})
        norm = s7.seal({"schema": "modops.s7-normalization.v1", "instance": self.intent["instance"], "profile_path": self.intent["new_profile_path"],
                       "mod_paths": self.intent["new_mod_paths"], "rows": list(rows)})
        winners = s7.build_file_winner_map([], ["visual", "core"], plan_sha256=digest(), modlist_sha256=digest(),
                                         base_inventory=self.reference, name_key=self.name_key)
        return s7.seal(dict(schema="modops.s7-staged-binding.v1", run_id="run", trial_id="trial", operation_id="operation",
            intent=self.intent_ref, stage_complete_journal=self.ref(self.event("STAGING_COMPLETE")), staged_inventory=self.reference,
            nodes=nodes, categories=self.ref(self.category), fomod=[], winners=self.ref(winners), game_inventory=self.ref(self.game),
            orders=sort.order_bindings(["visual", "core"], ["Base.esm", "CC.esl"], [], self.game["masters"]), normalization=self.ref(norm)))

    def receipt(self, binding):
        bound_ref = self.ref(binding)
        profile_node = next(n for n in binding["nodes"] if n["kind"] == "PROFILE")
        inventory = s7._resolve(profile_node["inventory"], self.evidence, "TreeInventory")
        files = [{k: v for k, v in f.items() if k != "crc32"} for f in inventory["files"]]
        mods = [dict(kind="MOD", path=n["destination"], identity=n["identity"], inventory=n["inventory"])
                for n in binding["nodes"] if n["kind"] == "MOD"]
        return s7.seal(dict(schema="modops.s7-install-receipt.v1", run_id="run", trial_id="trial", operation_id="operation",
            intent=self.intent_ref, staged_binding=bound_ref, base_install_receipt=self.reference,
            journal_verified=self.ref(self.event("VERIFIED", staged_binding=bound_ref)),
            categories=binding["categories"], winners=binding["winners"], fomod=binding["fomod"], game_inventory=binding["game_inventory"], orders=binding["orders"],
            profile=dict(root={"path": DRIVE + "/fixture/instance/profiles/trial", "identity": profile_node["identity"]},
                         files=files, local_saves=True, local_settings=True,
                         saves_root=root("instance/profiles/trial/saves", "61"), save_files=[], ini_sources=[self.reference]),
            mods=mods, protection_before=self.protection, runtime_ready=False, accepted=False))


class SortTests(PureFixture):
    def graph(self):
        return (["visual", "core"], {"visual": ["core"], "core": []},
                [plugin("Visual.esp", "visual", ["Core.esm"]), plugin("Core.esm", "core", ["CC.esl"], True),
                 *self.game["masters"]])

    def refused(self, code, detail, call):
        try:
            call()
        except sort.SortError as error:
            self.assertEqual(error.code, code)
            self.assertIn(detail, error.detail)
        except Exception as error:  # a leaked low-level exception is a failed refusal, not an error
            self.fail("leaked " + type(error).__name__ + " instead of " + code)
        else:
            self.fail("accepted instead of " + code)

    def plugin_order(self, rows, selected, dependencies, runtime=("Base.esm", "CC.esl"), rules=()):
        return sort.sort_plugin_order(rows, selected, dependencies, list(runtime), list(rules), sealed_rules=list(rules), name_key=self.name_key)

    def test_mod_priority_and_plugin_order_are_distinct(self):
        selected, deps, plugins = self.graph()
        assets = sort.sort_mod_priority(selected, deps, [], sealed_rules=[], name_key=self.name_key)
        order = sort.sort_plugin_order(plugins, selected, deps, ["Base.esm", "CC.esl"], [], sealed_rules=[], name_key=self.name_key)
        self.assertEqual(assets, ["visual", "core"])
        self.assertEqual(order, ["Base.esm", "CC.esl", "Core.esm", "Visual.esp"])
        providers = [dict(kind="MOD", id=cid, file=file("textures/shared.dds", cid.encode()), enabled=True, asset_rank=i) for i, cid in enumerate(assets)]
        winners = s7.build_file_winner_map(providers, assets, plan_sha256=digest(), modlist_sha256=digest(), base_inventory=self.reference, name_key=self.name_key)
        self.assertEqual(winners["entries"][0]["providers"][winners["entries"][0]["winner"]]["id"], "visual")
        self.assertEqual(sort.verify_plugin_order(order, plugins, selected, deps, ["Base.esm", "CC.esl"], [], sealed_rules=[], name_key=self.name_key), order)

    def test_master_order_and_plugin_rules_hold(self):
        selected, deps, plugins = self.graph()
        plugins += [plugin("Other.esp", "visual", ["Core.esm"])]
        rules = [rule("plugin_after", "Other.esp", "Visual.esp")]
        def order(rows=plugins, dependencies=deps, ruleset=rules):
            return sort.sort_plugin_order(rows, selected, dependencies, ["Base.esm", "CC.esl"], ruleset, sealed_rules=ruleset, name_key=self.name_key)
        self.assertEqual(order(), ["Base.esm", "CC.esl", "Core.esm", "Visual.esp", "Other.esp"])
        self.assertEqual(order(ruleset=[]), ["Base.esm", "CC.esl", "Core.esm", "Other.esp", "Visual.esp"])
        # An actual TES4 master edge outranks the selected-sequence tie break, and master flags outrank both.
        chained = plugins + [plugin("Early.esp", "core"), plugin("Late.esp", "visual", ["Early.esp"]), plugin("Free.esp", "visual")]
        ordered = order(chained, ruleset=[])
        self.assertLess(ordered.index("Early.esp"), ordered.index("Late.esp"))
        self.assertLess(ordered.index("Core.esm"), ordered.index("Free.esp"))
        self.assertLess(ordered.index("Core.esm"), ordered.index("Early.esp"))
        changed = copy.deepcopy(plugins)
        changed[0]["masters"] = ["Absent.esm"]
        for code, label, rows, dependencies in (
                ("SORT_UNDECLARED_MASTER", "dependency not declared", plugins, {"visual": [], "core": []}),
                ("SORT_DUPLICATE", "duplicate provider", plugins[:-1] + [plugins[0]], deps),
                ("SORT_BASE", "CC missing", [p for p in plugins if p["name"] != "CC.esl"], deps),
                ("SORT_DUPLICATE", "base replacement", plugins + [plugin("Base.esm", "visual")], deps),
                ("SORT_MISSING_MASTER", "absent master", changed, deps)):
            with self.subTest(label):
                self.refused(code, "", lambda: order(rows, dependencies))

    def test_ready_ties_follow_base_sequence_then_selected_sequence_then_name(self):
        selected, deps = ["visual", "core"], {"visual": ["core"], "core": []}
        rows = [plugin("Base.esm", "base", esm=True, base=True), plugin("CC.esl", "cc", ["Base.esm"], True, True),
                plugin("Alpha.esm", "base", esm=True, base=True), plugin("Core.esm", "core", ["CC.esl"], True),
                plugin("Free.esp", "visual"), plugin("B.esp", "visual"), plugin("A.esp", "visual"),
                plugin("Early.esp", "core"), plugin("Late.esp", "visual", ["Early.esp"])]
        runtime = ("Base.esm", "CC.esl", "Alpha.esm")
        expected = ["Base.esm", "CC.esl", "Alpha.esm", "Core.esm", "A.esp", "B.esp", "Free.esp", "Early.esp", "Late.esp"]
        self.assertEqual(self.plugin_order(rows, selected, deps, runtime), expected)
        self.assertEqual(self.plugin_order(rows[::-1], selected, deps, runtime), expected)
        self.assertEqual(sort.verify_plugin_order(expected, rows, selected, deps, list(runtime), [], sealed_rules=[], name_key=self.name_key), expected)
        swapped = ["Base.esm", "CC.esl", "Alpha.esm", "Core.esm", "B.esp", "A.esp", "Free.esp", "Early.esp", "Late.esp"]
        self.refused("SORT_ORDER_DRIFT", "differs", lambda: sort.verify_plugin_order(swapped, rows, selected, deps, list(runtime), [], sealed_rules=[], name_key=self.name_key))
        self.refused("SORT_ORDER_DRIFT", "differs", lambda: sort.verify_plugin_order(tuple(expected), rows, selected, deps, list(runtime), [], sealed_rules=[], name_key=self.name_key))

    def test_load_order_cycle_or_unknown_rule_stops(self):
        selected, deps, plugins = self.graph()
        bad_rules = [[rule("plugin_after", "Core.esm", "Visual.esp")],
                     [{**rule("plugin_after", "Visual.esp", "Core.esm"), "kind": "popularity"}],
                     [rule("plugin_after", "Missing.esp", "Core.esm")]]
        for rules in bad_rules:
            with self.subTest(rules=rules), self.assertRaises(sort.SortError):
                sort.sort_plugin_order(plugins, selected, deps, ["Base.esm", "CC.esl"], rules, sealed_rules=rules, name_key=self.name_key)
        self.refused("SORT_CYCLE", "contradictory", lambda: sort.sort_plugin_order(
            plugins, selected, deps, ["Base.esm", "CC.esl"], bad_rules[0], sealed_rules=bad_rules[0], name_key=self.name_key))
        self.refused("SORT_CYCLE", "contradictory", lambda: sort.sort_mod_priority(
            selected, {"visual": ["core"], "core": ["visual"]}, [], sealed_rules=[], name_key=self.name_key))
        invalid = copy.deepcopy(plugins)
        invalid[0]["masters"] = []
        invalid[1]["masters"] = ["Visual.esp"]
        self.refused("SORT_MASTER_CLASS", "Core.esm", lambda: sort.sort_plugin_order(
            invalid, selected, {"visual": [], "core": ["visual"]}, ["Base.esm", "CC.esl"], [], sealed_rules=[], name_key=self.name_key))
        ghost = [rule("mod_after", "ghost", "core")]
        self.refused("SORT_NODE", "ghost", lambda: sort.validate_rules(ghost, selected, [], sealed_rules=ghost, name_key=self.name_key))
        disabled = copy.deepcopy(plugins)
        disabled[0]["enabled"] = False
        ruleset = [rule("plugin_after", "Visual.esp", "Core.esm")]
        self.refused("SORT_NODE", "disabled plugin", lambda: sort.sort_plugin_order(
            disabled, selected, deps, ["Base.esm", "CC.esl"], ruleset, sealed_rules=ruleset, name_key=self.name_key))

    def test_validate_rules_reports_each_refusal_family(self):
        mods, plugins = ["a", "b"], ["A.esp", "B.esp"]
        good = rule("mod_after", "a", "b")
        def check(rules, sealed=None, nodes=(mods, plugins)):
            return lambda: sort.validate_rules(rules, nodes[0], nodes[1], sealed_rules=rules if sealed is None else sealed, name_key=self.name_key)
        self.assertEqual(check([good])(), [good])
        self.assertEqual(check([rule("plugin_after", "B.esp", "A.esp")])()[0]["kind"], "plugin_after")
        wrong_basis = {**good, "basis": {"kind": "RUNTIME", "sha256": digest()}}
        plugin_basis = {**rule("plugin_after", "B.esp", "A.esp"), "basis": {"kind": "SEALED_DEPENDENCY", "sha256": digest()}}
        for code, detail, call in (
                ("SORT_RULE", "unknown rule kind", check([{**good, "kind": "popularity"}])),
                ("SORT_RULE", "rule keys", check([{**good, "weight": 1}])),
                ("SORT_RULE", "rule keys", check([{k: v for k, v in good.items() if k != "basis"}])),
                ("SORT_RULE", "unbound rule", check([wrong_basis])),
                ("SORT_RULE", "unbound rule", check([plugin_basis])),
                ("SORT_RULE", "unbound rule", check([{**good, "basis": {"kind": "SEALED_OPTION", "sha256": digest().upper()}}])),
                ("SORT_RULE", "unbound rule", check([{**good, "basis": {"kind": "SEALED_OPTION"}}])),
                ("SORT_RULE", "object required", check([None])),
                ("SORT_RULE", "rules", check(None)),
                ("SORT_RULE", "rules", check([good] * 16385)),
                ("SORT_NODE", "ghost", check([rule("mod_after", "ghost", "b")])),
                ("SORT_NODE", "ghost", check([rule("mod_after", "a", "ghost")])),
                ("SORT_NODE", "a", check([rule("plugin_after", "a", "A.esp")])),
                ("SORT_NODE", "5", check([{**good, "mod": 5}])),
                ("SORT_RULE", "self/duplicate edge", check([rule("mod_after", "a", "A")])),
                ("SORT_RULE", "self/duplicate edge", check([good, good])),
                ("SORT_RULE_BINDING", "sealed projection", check([good], [])),
                ("SORT_RULE_BINDING", "sealed projection", check([good, rule("mod_after", "b", "a")], [rule("mod_after", "b", "a"), good])),
                ("SORT_DUPLICATE", "A", check([], None, (["a", "A"], plugins))),
                ("SORT_DUPLICATE", "a.ESP", check([], None, (mods, ["A.esp", "a.ESP"]))),
                ("SORT_INPUT", "mods", check([], None, ("a", plugins))),
                ("SORT_INPUT", "plugins", check([], None, (mods, ["x/y"]))),
                ("SORT_INPUT", "mods", check([], None, (["a:b"], plugins))),
                ("SORT_INPUT", "mods", check([], None, ([""], plugins))),
                ("SORT_INPUT", "mods", check([], None, (["x" * 256], plugins))),
                ("SORT_INPUT", "mods", check([], None, (["a"] * 4097, plugins)))):
            with self.subTest(detail=detail, code=code):
                self.refused(code, detail, call)

    def test_mod_after_rule_reorders_assets_and_requires_exact_sealed_binding(self):
        selected = ["a", "b", "c"]
        deps = {"a": [], "b": [], "c": []}
        def order(rules, sealed=None, nodes=selected, dependencies=deps):
            return sort.sort_mod_priority(nodes, dependencies, rules, sealed_rules=rules if sealed is None else sealed, name_key=self.name_key)
        self.assertEqual(order([]), ["a", "b", "c"])
        self.assertEqual(order([rule("mod_after", "c", "a")]), ["b", "c", "a"])
        self.assertEqual(order([], dependencies={"a": [], "b": ["a"], "c": []}), ["b", "a", "c"])
        self.assertEqual(order([rule("mod_after", "c", "a")], dependencies={"a": [], "b": ["a"], "c": []}), ["b", "c", "a"])
        sealed = [rule("mod_after", "c", "a")]
        self.refused("SORT_NODE", "c", lambda: order([rule("plugin_after", "c", "a")]))
        self.refused("SORT_RULE_BINDING", "sealed", lambda: order(sealed, []))
        self.refused("SORT_DUPLICATE", "A", lambda: order([], nodes=["a", "A"], dependencies={"a": [], "A": []}))
        self.refused("SORT_DEPENDENCY", "complete", lambda: order([], dependencies={"a": [], "b": []}))
        self.refused("SORT_DEPENDENCY", "complete", lambda: order([], dependencies=[]))
        self.refused("SORT_DEPENDENCY", "a", lambda: order([], dependencies={"a": ["zz"], "b": [], "c": []}))
        self.refused("SORT_DEPENDENCY", "a", lambda: order([], dependencies={"a": ["a"], "b": [], "c": []}))
        self.refused("SORT_DEPENDENCY", "b", lambda: order([], dependencies={"a": [], "b": ["a", "a"], "c": []}))
        self.refused("SORT_DEPENDENCY", "b", lambda: order([], dependencies={"a": [], "b": [1], "c": []}))
        self.refused("SORT_DEPENDENCY", "b", lambda: order([], dependencies={"a": [], "b": "a", "c": []}))
        self.refused("SORT_CYCLE", "contradictory", lambda: order([rule("mod_after", "a", "c"), rule("mod_after", "c", "a")]))

    def test_plugin_provider_base_and_runtime_sequence_fail_closed(self):
        selected, deps, plugins = self.graph()
        base = ["Base.esm", "CC.esl"]
        def order(rows=plugins, dependencies=deps, runtime=base):
            return sort.sort_plugin_order(rows, selected, dependencies, runtime, [], sealed_rules=[], name_key=self.name_key)
        self.assertEqual(order()[:2], base)
        orphan = [plugin("Orphan.esp", "unselected")]
        disabled_base = copy.deepcopy(plugins)
        disabled_base[2]["enabled"] = False
        disabled_master = copy.deepcopy(plugins)
        disabled_master[1]["enabled"] = False
        malformed = copy.deepcopy(plugins)
        malformed[0]["esm"] = "yes"
        wrong_provider = copy.deepcopy(plugins)
        wrong_provider[0]["provider"] = 5
        extra_field = [{**plugins[0], "priority": 1}] + plugins[1:]
        base_over_selected = copy.deepcopy(plugins)
        base_over_selected[0]["esm"] = True
        base_over_selected[2]["provider"] = "visual"
        base_over_selected[2]["masters"] = ["Visual.esp"]
        for code, detail, args in (
                ("SORT_PROVIDER", "Orphan.esp", (plugins + orphan,)),
                ("SORT_INPUT", "provider", (wrong_provider,)),
                ("SORT_BASE", "disabled base", (disabled_base,)),
                ("SORT_MISSING_MASTER", "Visual.esp", (disabled_master,)),
                ("SORT_BASE", "contradicts", (plugins, deps, ["CC.esl", "Base.esm"])),
                ("SORT_BASE", "contradicts", (base_over_selected,)),
                ("SORT_BASE", "exact observed", (plugins, deps, ["Base.esm"])),
                ("SORT_CYCLE", "contradictory", (plugins, {"visual": ["core"], "core": ["visual"]})),
                ("SORT_INPUT", "plugin flags", (malformed,)),
                ("SORT_INPUT", "plugin fields", (extra_field,)),
                ("SORT_INPUT", "plugins", ({"Visual.esp": 1},)),
                ("SORT_INPUT", "provider", ([{**plugins[0], "provider": None}] + plugins[1:],)),
                ("SORT_INPUT", "actual plugin bytes", ([{**plugins[0], "file": {}}] + plugins[1:],)),
                ("SORT_INPUT", "actual plugin bytes", ([{**plugins[0], "file": {"sha256": "x"}}] + plugins[1:],)),
                ("SORT_INPUT", "actual plugin bytes", ([{**plugins[0], "file": None}] + plugins[1:],)),
                ("SORT_INPUT", "TES4 masters", ([{**plugins[0], "masters": "Core.esm"}] + plugins[1:],))):
            with self.subTest(detail=detail):
                self.refused(code, detail, lambda: order(*args))

    def test_orders_stay_independent_and_malformed_input_is_a_refusal(self):
        selected, deps, plugins = self.graph()
        assets = sort.sort_mod_priority(selected, deps, [], sealed_rules=[], name_key=self.name_key)
        order = sort.sort_plugin_order(plugins, selected, deps, ["Base.esm", "CC.esl"], [], sealed_rules=[], name_key=self.name_key)
        bound = sort.order_bindings(assets, order, [], plugins)
        self.assertEqual((bound["asset_highest_first"], bound["plugin_earliest_first"], bound["capacity_status"]), (assets, order, "NOT_ADMITTED_S7A"))
        self.assertNotEqual(bound["asset_highest_first"], bound["plugin_earliest_first"])
        self.assertNotEqual(sort.order_bindings(assets, order, [rule("plugin_after", "Visual.esp", "Core.esm")], plugins)["rules_sha256"], bound["rules_sha256"])
        for detail, call in (("asset order", lambda: sort.order_bindings(["a", "a"], order, [], plugins)),
                             ("plugin order", lambda: sort.order_bindings(assets, [1], [], plugins)),
                             ("asset order", lambda: sort.order_bindings(tuple(assets), order, [], plugins)),
                             ("plugin metadata", lambda: sort.order_bindings(assets, order, [], None)),
                             ("selected", lambda: sort.sort_mod_priority(None, {}, [], sealed_rules=[], name_key=self.name_key)),
                             ("selected", lambda: sort.sort_mod_priority([1], {1: []}, [], sealed_rules=[], name_key=self.name_key)),
                             ("runtime base", lambda: sort.sort_plugin_order(plugins, selected, deps, None, [], sealed_rules=[], name_key=self.name_key))):
            with self.subTest(detail=detail):
                self.refused("SORT_INPUT", detail, call)
        self.refused("SORT_INPUT", "malformed", lambda: sort.sort_mod_priority(["a"], {"a": []}, [], sealed_rules=[], name_key=None))
        self.refused("SORT_RULE", "unbound", lambda: sort.validate_rules(
            [{"kind": "mod_after", "mod": ["x"], "dependency": "a", "basis": 1}], ["a"], [], sealed_rules=[], name_key=self.name_key))


    def test_plugin_lists_accept_a_legal_list_beyond_4096_and_refuse_8193(self):
        # C1 (controller): 254 full + 4096 light plugins plus disabled entries is legal; PLUGIN_ROWS_MAX is a tool input bound.
        self.assertEqual((sort.PLUGIN_ROWS_MAX, s7.PLUGIN_ROWS_MAX), (8192, 8192))
        selected, deps = ["visual"], {"visual": []}
        rows = lambda count: [plugin("P%05d.esp" % i, "visual") for i in range(count)]
        names = lambda count: ["P%05d.esp" % i for i in range(count)]
        ordered = self.plugin_order(rows(4097), selected, deps, runtime=())
        self.assertEqual((len(ordered), ordered[0], ordered[-1]), (4097, "P00000.esp", "P04096.esp"))
        for count in (4097, 8192):
            self.assertEqual(len(sort.validate_rules([], [], names(count), sealed_rules=[], name_key=self.name_key)), 0)
            self.assertEqual(len(sort.order_bindings([], names(count), [], rows(count))["plugin_earliest_first"]), count)
        self.assertEqual(len(self.plugin_order(rows(8192), selected, deps, runtime=())), 8192)
        for detail, call in (
                ("plugins", lambda: self.plugin_order(rows(8193), selected, deps, runtime=())),
                ("plugins", lambda: sort.validate_rules([], [], names(8193), sealed_rules=[], name_key=self.name_key)),
                ("runtime base sequence", lambda: self.plugin_order(rows(2), selected, deps, runtime=names(8193))),
                ("plugin order", lambda: sort.order_bindings([], names(8193), [], [])),
                ("plugin metadata", lambda: sort.order_bindings([], [], [], rows(8193)))):
            with self.subTest(detail=detail):
                self.refused("SORT_INPUT", detail, call)
        # every other 4096 bound is unchanged
        for detail, call in (
                ("mods", lambda: sort.validate_rules([], ["m%d" % i for i in range(4097)], [], sealed_rules=[], name_key=self.name_key)),
                ("selected", lambda: self.plugin_order([], ["m%d" % i for i in range(4097)], {}, runtime=())),
                ("asset order", lambda: sort.order_bindings(["m%d" % i for i in range(4097)], [], [], []))):
            with self.subTest(detail=detail):
                self.refused("SORT_INPUT", detail, call)
        legal = plugin("A.esp", "visual")
        s7._check([legal] * 8192, "Plugin[]")
        s7._check(names(8192), "PluginNames")
        orders = dict(asset_highest_first=["visual"], plugin_earliest_first=names(4097), rules_sha256=digest(), plugin_metadata=[legal], capacity_status="NOT_ADMITTED_S7A")
        s7._check(orders, "Orders")
        for spec, value in (("Plugin[]", [legal] * 8193), ("PluginNames", names(8193)), ("Orders", {**orders, "plugin_earliest_first": names(8193)}),
                            ("Orders", {**orders, "plugin_metadata": [legal] * 8193}), ("S[]", names(4097)), ("ID[]", ["a"] * 4097)):
            with self.subTest(spec=spec, count=len(value)), self.assertRaises(s7.InstallError):
                s7._check(value, spec)


if __name__ == "__main__":
    unittest.main()
