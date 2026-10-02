"""Functional regressions for CPU-only System-One's optional GPU kernels (no model dependency)."""
import ast
import importlib
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qa_cpu_vision_test", ROOT / "scripts/runtime/qa_vision.py")
vision = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vision)
OPTIONAL = ("fla", "causal_conv1d")


class CpuKernelTests(unittest.TestCase):
    def test_cpu_uses_reference_fallback_imports(self):
        with patch.dict(sys.modules):
            for name in list(sys.modules):
                if any(name == p or name.startswith(p + ".") for p in OPTIONAL):
                    del sys.modules[name]
            vision.configure_cpu_kernels("cpu")
            vision.configure_cpu_kernels("cpu:0")  # repeated CPU setup is harmless
            for name in OPTIONAL:
                self.assertIsNone(sys.modules[name])
                with self.assertRaises(ModuleNotFoundError):
                    importlib.import_module(name)
                with self.assertRaises(ModuleNotFoundError):
                    importlib.import_module(name + ".ops")

    def test_cuda_does_not_change_optional_extensions(self):
        modules = {name: types.ModuleType(name) for name in OPTIONAL}
        with patch.dict(sys.modules, modules):
            vision.configure_cpu_kernels("cuda")
            vision.configure_cpu_kernels("cuda:0")
            for name, module in modules.items():
                self.assertIs(sys.modules[name], module)

    def test_late_cpu_configuration_requires_fresh_process(self):
        module = types.ModuleType("fla.ops")
        with patch.dict(sys.modules, {"fla": None, "fla.ops": module, "causal_conv1d": None}):
            before = dict(sys.modules)
            with self.assertRaisesRegex(RuntimeError, "fresh sidecar"):
                vision.configure_cpu_kernels("cpu")
            self.assertEqual(sys.modules, before)

    def test_qa_capture_entrypoints_bind_window_and_launcher_passes_observed_target(self):
        runtime = ROOT / "scripts/runtime"
        pilot = ast.parse((runtime / "qa_pilot.py").read_text("utf-8"))
        capture_calls = [node for node in ast.walk(pilot) if isinstance(node, ast.Call) and
                         isinstance(node.func, ast.Attribute) and node.func.attr == "PrintWindow"]
        self.assertTrue(any(len(call.args) == 3 and isinstance(call.args[0], ast.Name) and
                            call.args[0].id == "TARGET_HWND" and isinstance(call.args[2], ast.Constant) and
                            call.args[2].value == 2 for call in capture_calls))
        called = {node.func.attr for node in ast.walk(pilot) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        self.assertNotIn("BitBlt", called)
        self.assertNotIn("GetDC", called)
        self.assertNotIn("GetWindowDC", called)
        for filename in ("qa_pilot.py", "qa_keys.py"):
            source = (runtime / filename).read_text("utf-8")
            self.assertIn('"--pid"', source)
            self.assertIn('"--hwnd"', source)
            self.assertIn('"--creation-filetime"', source)
        launcher = (runtime / "Invoke-QaLaunch.ps1").read_text("utf-8-sig")
        self.assertIn("'--pid',[string]$game.Id,'--hwnd',('0x{0:X}' -f $gameWindow.ToInt64())", launcher)
        self.assertIn("'--creation-filetime',[string]$result.creation_filetime", launcher)
        self.assertIn("-NativeArgs $pilotArgs", launcher)
        self.assertIn("ToFileTimeUtc()", launcher)
        self.assertIn("Save-QaScreenBounded", launcher)
        self.assertTrue((runtime / "Capture-QaWindow.ps1").is_file())
        self.assertIn('"--capture-worker"', (runtime / "qa_pilot.py").read_text("utf-8"))
        library = (runtime / "SkyrimQa.ps1").read_text("utf-8-sig")
        self.assertIn("Capture-QaWindow.ps1", library)
        self.assertIn("Invoke-BoundedNative", library)
        self.assertIn("-TimeoutSeconds 8", library)
        self.assertIn("scripts/development/Bounded-Native.ps1", (ROOT / "tools/Launcher/Build-Launcher.ps1").read_text("utf-8-sig"))
        self.assertIn("CaptureWindow($Window, [uint32]$Process.Id, $dc", library)
        self.assertIn("PrintWindow(h, dst, 2)", library)
        self.assertNotIn("GetWindowDC", library)
        self.assertNotIn("BitBlt", library)
        self.assertNotIn("CopyFromScreen", library)

    def test_required_recording_waits_for_ordinary_capture_completion(self):
        # Six ordinary one-second captures must complete before an action can advance; no game or failure injection.
        import time
        tree = ast.parse((ROOT / "scripts/runtime/qa_pilot.py").read_text("utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_action")
        env = {"time": time, "CAPTURE_TIMEOUT": 4}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "qa_pilot.run_action", "exec"), env)
        log = {}
        def record(count, every_ms, *, stop):
            frames = []
            for index in range(count):
                time.sleep(1)
                frames.append(f"normal-{index}.png")
            log["recorded"] = frames
        env["run_action"]({"record": [6, 0]}, log, record)
        self.assertEqual(log["recorded"], [f"normal-{i}.png" for i in range(6)])
        self.assertNotIn("record_error", log)

    def test_both_entrypoints_configure_before_model_imports(self):
        for filename in ("qa_vision.py", "qa_pilot.py"):
            with self.subTest(filename=filename):
                tree = ast.parse((ROOT / "scripts/runtime" / filename).read_text("utf-8"))
                main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
                calls = [node for node in ast.walk(main) if isinstance(node, ast.Call) and
                         isinstance(node.func, ast.Name) and node.func.id == "configure_cpu_kernels"]
                imports = [node for node in ast.walk(main) if isinstance(node, ast.ImportFrom) and
                           (node.module or "").startswith("decider.")]
                self.assertEqual(len(calls), 1)
                self.assertTrue(imports)
                self.assertLess(calls[0].lineno, min(node.lineno for node in imports))


if __name__ == "__main__":
    unittest.main()
