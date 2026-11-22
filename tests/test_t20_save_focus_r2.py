"""T20: only policy-checked natural/authorized focus return permits native postload read."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from modops_worldqa import ForegroundLost, save_native_state_with_focus_recovery

class Sender:
    def __init__(self, owner=False, permanent=False):
        self.n=0; self.owner=owner; self.permanent=permanent; self._last_injected_tick=123
    def guard(self):
        self.n+=1
        if self.n==1 or self.permanent:
            raise ForegroundLost("away",owner_input_at_loss=self.owner)
        return None

class Native:
    def __init__(self):
        self.calls=0
    def request(self,cmd,guard=None):
        if guard:guard()
        self.calls+=1
        return {"ok":True,"ready":True,"command":cmd}

class Recovery:
    def __init__(self,back=True,failed=None):
        self.calls=[];self.back=back;self.failed=failed
    def wait(self,**kwargs):
        self.calls.append(kwargs)
        return {"back":self.back,"failure":self.failed}

class SaveFocus(unittest.TestCase):
    def test_transient_focus_return_uses_policy_then_native(self):
        sender=Sender();native=Native();focus=Recovery()
        state=save_native_state_with_focus_recovery(sender,native,focus,lambda:False,lambda:7)
        self.assertEqual("state",state["command"])
        self.assertEqual(1,native.calls)
        self.assertEqual("save_check",focus.calls[0]["phase"])
        self.assertEqual(123,focus.calls[0]["injected_tick"])
    def test_owner_input_refuses_without_focus_activation(self):
        sender=Sender(owner=True);native=Native();focus=Recovery()
        with self.assertRaises(ForegroundLost):
            save_native_state_with_focus_recovery(sender,native,focus,lambda:False,lambda:7)
        self.assertEqual([],focus.calls)
        self.assertEqual(0,native.calls)
    def test_unrecovered_focus_fails_without_native_request(self):
        sender=Sender(permanent=True);native=Native();focus=Recovery(back=False)
        with self.assertRaises(ForegroundLost):
            save_native_state_with_focus_recovery(sender,native,focus,lambda:False,lambda:7)
        self.assertEqual(0,native.calls)
    def test_policy_failure_fails_without_native_request(self):
        sender=Sender();native=Native();focus=Recovery(back=True,failed="health")
        with self.assertRaises(ForegroundLost):
            save_native_state_with_focus_recovery(sender,native,focus,lambda:False,lambda:7)
        self.assertEqual(0,native.calls)

if __name__=="__main__":unittest.main()
