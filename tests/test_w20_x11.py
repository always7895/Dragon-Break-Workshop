import ast, contextlib, io, json, re, unittest
from unittest import mock

from fixture import FakeMO2, ROOT, modops, put, pn, po, rbytes, rtxt, ae
import modops_autogen, modops_hostlock as hostlock, modops_rules, modops_stability as stability, modops_vfs_engine as vfs
TOOLS = sorted((ROOT / "tools").glob("*.py"))

class NothingPointsAtDeletedCode(unittest.TestCase):
    def test_every_name_taken_from_another_module_exists(self):
        trees = {p.stem: ast.parse(rtxt(p)) for p in TOOLS}
        for name, tree in trees.items():
            for node in (n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module in trees):
                module = __import__(node.module)
                with self.subTest(user=name, module=node.module): ae([], [a.name for a in node.names if not hasattr(module, a.name)])
    def test_every_config_file_and_registry_pin_has_a_reader(self):
        text = "".join(rtxt(p) for p in TOOLS) + rtxt(ROOT / "config/tool-registry.json")
        ae([], [p.name for p in (ROOT / "config/tools").glob("*.json") if not re.search(rf'"{p.stem}"', text)])
    def test_every_command_the_window_and_the_guides_name_is_known(self):
        with contextlib.redirect_stdout(out := io.StringIO()), self.assertRaises(SystemExit): modops.main(["--help"])
        known = set(re.search(r"\{([\w,-]+)\}", out.getvalue())[1].split(","))
        files = [*(ROOT / "tools/launcher").glob("*.cs"), *(ROOT / "docs").glob("*.md"), ROOT / "README.md", ROOT / "AGENTS.md"]
        ae(set(), {m for f in files for m in re.findall(r"modops\.py ([a-z][\w-]+)", f.read_text("utf-8-sig"))} - known)
        self.assertFalse(known & {"soak", "xedit-check", "owner-click-list", "pin-cache", "build-pipeline", "pack-bsa", "save-health", "diagnose-crash", "compact-esl"})

class RealProgramsAreSafe(unittest.TestCase):
    def test_a_test_that_replaces_nothing_stops_no_program(self):
        with po(hostlock, "_tasklist_csv", '"llama-server.exe","4242"\n"abyss.exe","4243"\n'), po(hostlock, "_loopback_json",
            se=AssertionError("asked a real server")):
            ae(([], None, None), (hostlock.stop_llm_servers(), hostlock.stop_comfy(), hostlock.evict_ollama(11434, ["m"])))
            with po(hostlock, "terminate_tree") as kill, po(hostlock, "_cpu_only_llm_pids", set()), po(hostlock, "stop_abyss", "stopped"):
                ae([4242, 4243], sorted(hostlock.stop_llm_servers()))  # a live go still frees the GPU
            ae({4242, 4243}, {c.args[0] for c in kill.call_args_list})

class Lists(FakeMO2, unittest.TestCase):
    def test_plugin_and_mod_lists_in_the_system_code_page_survive(self):
        path = self.pf("plugins.txt")
        put(path, "".join(f"*{n}\r\n" for n in ("Skyrim.esm", "Café.esp")).encode("cp1252"))
        with mock.patch("modops_shared.ANSI", "cp1252"): ae(["Skyrim.esm", "Café.esp"], vfs.read_plugin_list(path, active_only=True))
        rows = put(self.pf("modlist.txt"), "+漢化\r\n+B\r\n")
        ae((["漢化"], "-漢化\r\n+B\r\n".encode()), (modops_autogen._disable_rows(rows, "+漢化\r\n+B\r\n", {"漢化"}), rbytes(rows)))
    def test_a_new_loot_rule_makes_loot_run_again(self):
        self.profile_files(modlist="", plugins="")
        seen = []
        with po(stability, "_loot_seed", ("", "", [], [])), po(modops_rules, "inputs", se=lambda _c, _t, data=(), **_k: seen.append(list(data)) or {}):
            for text in (stability.LOOT_USERLIST, json.dumps({"plugins": []})):
                with pn(stability, "LOOT_USERLIST", text), contextlib.suppress(Exception): stability.loot_reuse(self.ctx)
        ae([True, True], [text in row for text, row in zip((stability.LOOT_USERLIST, json.dumps({"plugins": []})), seen, strict=True)])
