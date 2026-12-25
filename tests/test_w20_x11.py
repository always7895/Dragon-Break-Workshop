"""W2-X11: what must still hold after the unused half of the toolkit is gone."""
import argparse, ast, contextlib, io, json, re, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT, modops, put
import modops_autogen, modops_hostlock as hostlock, modops_rules, modops_stability as stability, modops_vfs_engine as vfs
TOOLS = sorted((ROOT / "tools").glob("*.py"))

class NothingPointsAtDeletedCode(unittest.TestCase):
    def test_every_name_taken_from_another_module_exists(self):
        trees = {p.stem: ast.parse(p.read_text(encoding="utf-8")) for p in TOOLS}
        for name, tree in trees.items():
            for node in (n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module in trees):
                module = __import__(node.module)
                with self.subTest(user=name, module=node.module): self.assertEqual([], [a.name for a in node.names if not hasattr(module, a.name)])
    def test_every_config_file_and_registry_pin_has_a_reader(self):
        text = "".join(p.read_text(encoding="utf-8") for p in TOOLS) + (ROOT / "config/tool-registry.json").read_text(encoding="utf-8")
        self.assertEqual([], [p.name for p in (ROOT / "config/tools").glob("*.json") if not re.search(rf'"{p.stem}"', text)])
    def test_every_command_the_window_and_the_guides_name_is_known(self):
        with contextlib.redirect_stdout(out := io.StringIO()), self.assertRaises(SystemExit): modops.main(["--help"])
        known = set(re.search(r"\{([\w,-]+)\}", out.getvalue())[1].split(","))
        files = [*(ROOT / "tools/launcher").glob("*.cs"), *(ROOT / "docs").glob("*.md"), ROOT / "README.md", ROOT / "AGENTS.md"]
        self.assertEqual(set(), {m for f in files for m in re.findall(r"modops\.py ([a-z][\w-]+)", f.read_text(encoding="utf-8-sig"))} - known)
        self.assertFalse(known & {"soak", "xedit-check", "owner-click-list", "pin-cache", "build-pipeline", "pack-bsa", "save-health", "diagnose-crash", "compact-esl"})

class RealProgramsAreSafe(unittest.TestCase):
    def test_a_test_that_replaces_nothing_stops_no_program(self):
        with mock.patch.object(hostlock, "_tasklist_csv", return_value='"llama-server.exe","4242"\n"abyss.exe","4243"\n'), mock.patch.object(hostlock, "_loopback_json", side_effect=AssertionError("asked a real server")):
            self.assertEqual(([], None, None), (hostlock.stop_llm_servers(), hostlock.stop_comfy(), hostlock.evict_ollama(11434, ["m"])))
            with mock.patch.object(hostlock, "terminate_tree") as kill, mock.patch.object(hostlock, "_cpu_only_llm_pids", return_value=set()), mock.patch.object(hostlock, "stop_abyss", return_value="stopped"):
                self.assertEqual([4242, 4243], sorted(hostlock.stop_llm_servers()))  # a live go still frees the GPU
            self.assertEqual({4242, 4243}, {c.args[0] for c in kill.call_args_list})

class Lists(FakeMO2, unittest.TestCase):
    def test_plugin_and_mod_lists_in_the_system_code_page_survive(self):
        path = self.ctx.profile_dir / "plugins.txt"
        put(path, "".join(f"*{n}\r\n" for n in ("Skyrim.esm", "Café.esp")).encode("cp1252"))
        with mock.patch("modops_shared.ANSI", "cp1252"): self.assertEqual(["Skyrim.esm", "Café.esp"], vfs.read_plugin_list(path, active_only=True))
        rows = put(self.ctx.profile_dir / "modlist.txt", "+漢化\r\n+B\r\n")
        self.assertEqual((["漢化"], "-漢化\r\n+B\r\n".encode()), (modops_autogen._disable_rows(rows, "+漢化\r\n+B\r\n", {"漢化"}), rows.read_bytes()))
    def test_a_new_loot_rule_makes_loot_run_again(self):
        self.profile_files(modlist="", plugins="")
        seen = []
        with mock.patch.object(stability, "_loot_seed", return_value=("", "", [], [])), mock.patch.object(modops_rules, "inputs", side_effect=lambda _c, _t, data=(), **_k: seen.append(list(data)) or {}):
            for text in (stability.LOOT_USERLIST, json.dumps({"plugins": []})):
                with mock.patch.object(stability, "LOOT_USERLIST", text), contextlib.suppress(Exception): stability.loot_reuse(self.ctx)
        self.assertEqual([True, True], [text in row for text, row in zip((stability.LOOT_USERLIST, json.dumps({"plugins": []})), seen, strict=True)])

if __name__ == "__main__": unittest.main()
