import datetime as dt, time, unittest
from unittest import mock
from fixture import FakeMO2
import modops_worldqa as wq

class SmokeArrivalTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.since = float(int(time.time()) - 100)
        self.command_at = self.since + 17

    def write_papyrus(self, counts):
        lines = [f"[{dt.datetime.fromtimestamp(self.command_at + off):%m/%d/%Y - %I:%M:%S%p}] a script initialized" for off, cnt in sorted(counts.items()) for _ in range(cnt)]
        log = self.ctx.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    @staticmethod
    def native_state(pid=4321):
        return {"pid": pid, "schema": "modops.qa-control.v1", "command": "state", "request_id": "b" * 32, "ok": True,
                "ready": True, "control_map_present": True, "movement_controls_enabled": True, "menu_blocked": False, "first_person": False, "third_person": True}

    def coc_row(self):
        return {"at": self.command_at, "line": f"[{dt.datetime.fromtimestamp(self.command_at):%Y-%m-%d %H:%M:%S}] [info] event=COC_SUBMITTED command[coc riverwood] execute[true]"}

    def run_followup(self, reply, now_offset):
        read, b = mock.Mock(return_value=reply), self.command_at
        with mock.patch.object(wq, "coc_command_rows", return_value=[self.coc_row()]), mock.patch.object(wq, "require_desktop_lease", return_value=None), \
             mock.patch.object(wq.time, "time", side_effect=[b + now_offset, b + now_offset + 0.5]):
            return wq._smoke_papyrus_followup(self.ctx, self.since, read, mock.Mock(), 4321), read

    def test_burst_acceptance_pid_mismatch_and_line_floor(self):
        self.write_papyrus({0: 20, 1: 5})
        reply = self.native_state()
        res, read = self.run_followup(reply, now_offset=20)
        read.assert_called_once_with()
        self.assertEqual(("native_state", 25, self.command_at, reply, 20.5), (res["followup_source"], res["burst_lines"], res["burst_at"], res["native_followup_state"], res["followup_delay"]))

        res2, read2 = self.run_followup(self.native_state(pid=1111), now_offset=20)
        read2.assert_called_once_with()
        self.assertIsNone(res2)

        self.write_papyrus({0: 10, 1: 14})
        read3 = mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[self.coc_row()]), mock.patch.object(wq, "require_desktop_lease", return_value=None):
            self.assertIsNone(wq._smoke_papyrus_followup(self.ctx, self.since, read3, mock.Mock(), 4321))
        read3.assert_not_called()

if __name__ == "__main__":
    unittest.main()
