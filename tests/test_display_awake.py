"""Tests for unattended display wake lock and desktop isolation probe."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import modops_stability as st


def _fake_k32(*, first=0x80000000, fail=False):
    calls = []
    def set_state(flags):
        calls.append(flags)
        if fail:
            raise OSError("execution state failed")
        return first if len(calls) == 1 else 0x80000000
    ns = type("FakeK32", (), {})()
    ns.calls, ns.SetThreadExecutionState, ns.GetCurrentThreadId = calls, set_state, lambda: 77
    return ns


def _fake_u32(thread_name, input_name):
    closed, names = [], {101: thread_name, 202: input_name}
    def query(handle, index, buf, size, needed):
        if index != 2 or handle not in names:
            return False
        buf.value = names[handle]
        return True
    ns = type("FakeU32", (), {})()
    ns.closed = closed
    ns.GetThreadDesktop = lambda tid: 101 if tid == 77 else 0
    ns.OpenInputDesktop = lambda flags, inherit, access: 202
    ns.GetUserObjectInformationW = query
    ns.CloseDesktop = lambda h: closed.append(h) or True
    return ns


class DisplayAwakeTests(unittest.TestCase):
    def test_display_awake_sets_and_restores_on_normal_and_exception(self):
        k1 = _fake_k32()
        with st.display_awake(kernel32=k1) as active:
            self.assertTrue(active)
        self.assertEqual([0x80000003, 0x80000000], k1.calls)
        k2 = _fake_k32()
        with self.assertRaises(RuntimeError):
            with st.display_awake(kernel32=k2) as active:
                self.assertTrue(active)
                raise RuntimeError("boom")
        self.assertEqual([0x80000003, 0x80000000], k2.calls)

    def test_display_awake_skips_restore_when_zero_or_error(self):
        k_zero = _fake_k32(first=0)
        with st.display_awake(kernel32=k_zero) as active:
            self.assertFalse(active)
        self.assertEqual([0x80000003], k_zero.calls)
        k_err = _fake_k32(fail=True)
        with st.display_awake(kernel32=k_err) as active:
            self.assertFalse(active)
        self.assertEqual([0x80000003], k_err.calls)

    def test_desktop_isolation_status_reports_and_closes(self):
        u_iso = _fake_u32("exebox-TEST", "Default")
        self.assertEqual({"thread_desktop": "exebox-TEST", "input_desktop": "Default", "isolated": True}, st.desktop_isolation_status(user32=u_iso, kernel32=_fake_k32()))
        self.assertEqual([202], u_iso.closed)
        u_same = _fake_u32("Default", "Default")
        self.assertEqual({"thread_desktop": "Default", "input_desktop": "Default", "isolated": False}, st.desktop_isolation_status(user32=u_same, kernel32=_fake_k32()))
        self.assertEqual([202], u_same.closed)


if __name__ == "__main__":
    unittest.main()
