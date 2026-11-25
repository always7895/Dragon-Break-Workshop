import datetime as dt
import time
import unittest
from unittest import mock

from fixture import FakeMO2
import modops_worldqa as wq


class SmokeArrivalTests(FakeMO2, unittest.TestCase):
    """Smoke-tier arrival: the COC second counts toward the Papyrus burst, the native state decides."""

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.since = float(int(time.time()) - 100)
        self.command_at = self.since + 17

    def write_papyrus(self, counts):
        """counts: {offset_seconds_after_command: line_count}; lines use the Papyrus stamp format."""
        lines = []
        for offset, count in sorted(counts.items()):
            stamp = dt.datetime.fromtimestamp(self.command_at + offset).strftime("%m/%d/%Y - %I:%M:%S%p")
            lines.extend([f"[{stamp}] a script initialized"] * count)
        log = self.ctx.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    @staticmethod
    def native_state(pid=4321):
        return {"pid": pid, "schema": "modops.qa-control.v1", "command": "state",
                "request_id": "b" * 32, "ok": True, "ready": True,
                "control_map_present": True, "movement_controls_enabled": True,
                "menu_blocked": False, "first_person": False, "third_person": True}

    def coc_row(self):
        stamp = dt.datetime.fromtimestamp(self.command_at).strftime("%Y-%m-%d %H:%M:%S")
        return {"at": self.command_at,
                "line": f"[{stamp}] [info] event=COC_SUBMITTED command[coc riverwood] execute[true]"}

    def run_followup(self, reply, now_offset):
        """Run _smoke_papyrus_followup with the native read returning `reply` at burst+now_offset."""
        read, guard = mock.Mock(return_value=reply), mock.Mock()
        burst_at = self.command_at
        with mock.patch.object(wq, "coc_command_rows", return_value=[self.coc_row()]), \
             mock.patch.object(wq, "require_desktop_lease", return_value=None), \
             mock.patch.object(wq.time, "time", side_effect=[burst_at + now_offset,
                                                            burst_at + now_offset + 0.5]):
            result = wq._smoke_papyrus_followup(self.ctx, self.since, read, guard, 4321)
        return result, read

    def test_burst_mostly_in_coc_second_with_native_state_is_accepted(self):
        # 20 lines in the COC second, 5 a second later: 25 lines, only 5 strictly after COC.
        self.write_papyrus({0: 20, 1: 5})
        reply = self.native_state()
        result, read = self.run_followup(reply, now_offset=20)
        read.assert_called_once_with()
        self.assertIsNotNone(result)
        self.assertEqual(result["followup_source"], "native_state")
        self.assertEqual(result["burst_lines"], 25)
        self.assertEqual(result["burst_at"], self.command_at)
        self.assertEqual(result["native_followup_state"], reply)
        self.assertEqual(result["followup_delay"], 20.5)

    def test_same_burst_with_failing_native_state_is_rejected(self):
        self.write_papyrus({0: 20, 1: 5})
        result, read = self.run_followup(self.native_state(pid=1111), now_offset=20)
        read.assert_called_once_with()
        self.assertIsNone(result)

    def test_fewer_than_25_lines_including_coc_second_is_rejected(self):
        # 10 in the COC second + 14 a second later = 24 lines: below the burst threshold.
        self.write_papyrus({0: 10, 1: 14})
        read, guard = mock.Mock(), mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[self.coc_row()]), \
             mock.patch.object(wq, "require_desktop_lease", return_value=None):
            result = wq._smoke_papyrus_followup(self.ctx, self.since, read, guard, 4321)
        self.assertIsNone(result)
        read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
