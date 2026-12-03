"""T3: crash-capture preflight (WER LocalDumps + CrashLogger load line) is report-only WARN, with fakes."""
import sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import modops_stability as st  # noqa: E402
LOADED = "plugin CrashLogger.dll (00000001 CrashLogger 011B0000) loaded correctly (handle 31)\n"
OK_WER = {"DumpFolder": "<folder>", "DumpType": 1, "DumpCount": 5}
class CrashCapturePreflight(unittest.TestCase):
    def check(self, wer, log_text=None):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "dumps"
            folder.mkdir()
            if isinstance(wer, dict) and wer.get("DumpFolder") == "<folder>":
                wer = dict(wer, DumpFolder=str(folder))
            if log_text is not None:
                (Path(tmp) / "SKSE").mkdir()
                (Path(tmp) / "SKSE" / "skse64.log").write_text(log_text, encoding="utf-8")
            return st.crash_capture_preflight(SimpleNamespace(ini=Path(tmp)), wer_reader=lambda: wer)
    def test_crash_capture_preflight_cases_and_real_reader(self):
        self.assertEqual({"status": "PASS", "problems": []}, self.check(OK_WER, LOADED))
        for wer, needle in ((None, "LocalDumps"), ({"DumpFolder": "<folder>", "DumpType": 0, "DumpCount": 5}, "DumpType"), ({"DumpFolder": "<folder>", "DumpType": 1, "DumpCount": 0}, "DumpCount"), ({"DumpFolder": r"Z:\no\such\dir", "DumpType": 1, "DumpCount": 5}, "DumpFolder")):
            with self.subTest(needle=needle):
                row = self.check(wer, LOADED)
                self.assertEqual("WARN", row["status"])
                self.assertTrue(any(needle in p for p in row["problems"]), row["problems"])
        self.assertIn("load line missing", self.check(OK_WER, "")["problems"][0])
        bad = self.check(OK_WER, LOADED + "CrashLogger init failed: no memory\n")
        self.assertEqual("WARN", bad["status"])
        self.assertIn("init error", bad["problems"][0])
        self.assertIn(type(st._wer_localdumps()), (dict, type(None)))
if __name__ == "__main__":
    unittest.main()
