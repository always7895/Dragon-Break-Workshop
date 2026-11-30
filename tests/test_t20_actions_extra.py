"""T20 additional Skyrim action samples — offline no game or actual input."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import modops_actions_extra as extra


class FakeNative:
    def __init__(self, *, bow=True, target=True, shout=True, combat=False):
        self.combat=combat
        self.bow=bow
        self.target=target
        self.shout=shout
        self.commands=[]
        self.state={
            "ok":True,"ready":True,"pitch":-1.2,"aim_known":True,"aim_actor":False,
            "sword_right":True,"bow_right":False,"arrow_current":False,
            "weapon_drawn":True,"attack_state":0,
            "healing_left":False,"casting_healing":False,
            "sneaking":False,"shout_ready":False,"activate_safe":False,
            "book_available":False,"shout_equipped":False,"shield_worn":False,
            "container_menu_open":False,"menu_blocked":False}
    def request(self,command,**kwargs):
        self.commands.append(command)
        if command=="combat_quiet":
            self.combat=False
        elif self.combat and command in ("bow","healing","shout","equip"):
            return dict(self.state,ok=False,in_combat=True)   # L1 r28: refused while in combat
        if command=="bow":
            if self.bow:self.state.update(bow_right=True,arrow_current=True)
        if command=="healing":
            self.state.update(healing_left=True)
        if command=="book":
            self.state.update(book_available=True)
        if command=="shout" and self.shout:
            self.state.update(shout_equipped=True)
        if command=="equip":
            self.state.update(shield_worn=True)
        if command=="activate":
            reply=dict(self.state)
            if not self.target:
                reply["ok"]=False
                return reply
            self.state.update(container_menu_open=True,menu_blocked=True)
        return dict(self.state)


class FakeSender:
    def __init__(self,native):
        self.native=native
        self.keys=[]
        self.buttons=[]
        self.mouse_moves=[]
    def guard(self): pass
    def key(self,name,ms=80,**kwargs):
        self.keys.append(name)
        if name=="LCtrl":
            self.native.state["sneaking"]=not self.native.state["sneaking"]
        if name=="Escape":
            self.native.state.update(container_menu_open=False,menu_blocked=False)
    def button(self,name,ms=80,**kwargs):
        self.buttons.append((name,ms))
        callback=kwargs.get("during")
        if callback:
            if name=="left":self.native.state["attack_state"]=1
            if name=="right":self.native.state["casting_healing"]=True
            callback()
            self.native.state["attack_state"]=0
            self.native.state["casting_healing"]=False
    def mouse(self,dx,dy,steps=4):
        self.mouse_moves.append((dx,dy))


class ExtraActionOffline(unittest.TestCase):
    def run_sample(self,*,bow=True,health=lambda:False,clock=None,target=True,shout=True):
        native=FakeNative(bow=bow,target=target,shout=shout)
        sender=FakeSender(native)
        rows=[]
        def capture(label):
            rows.append(label)
            return {"path":"fake/"+label+".png"}
        kw={} if clock is None else {"clock":clock}
        value=extra.run_extra(sender,native,capture,health_check=health,
            window_state=lambda:{"hung":False},
            sleep=lambda seconds:None,**kw)
        return value,native,sender,rows

    def test_every_category_passes_with_native_proof(self):
        result,native,sender,images=self.run_sample()
        self.assertEqual("PASS",result["status"],result)
        groups={row["name"]:row for row in result["groups"]}
        for name in ("bow_shot","restoration_healing","sneak","shout",
                     "activate_door_or_container","equip_from_inventory"):
            self.assertEqual("PASS",groups[name]["status"],groups[name])
        self.assertTrue(groups["book_prep"]["status"]=="PASS")
        for command in ("bow","healing","shout","activate","equip"):
            self.assertIn(command,native.commands)
        self.assertIn("Escape",sender.keys)
        self.assertFalse(native.state["container_menu_open"])
        self.assertIn("action-bow_shot",images)
        self.assertIn("action-activate",images)

    def test_no_target_or_shout_keeps_documented_native_reason(self):
        result,native,sender,images=self.run_sample(target=False,shout=False)
        self.assertEqual("PASS_WITH_NATIVE_EXCEPTIONS",result["status"],result)
        groups={row["name"]:row for row in result["groups"]}
        for name in ("shout","activate_door_or_container"):
            self.assertEqual("NATIVE_UNAVAILABLE",groups[name]["status"],groups[name])
            self.assertTrue(groups[name]["native_reason"].startswith("NATIVE_"))
        self.assertEqual("PASS",groups["equip_from_inventory"]["status"])
        self.assertNotIn("Escape",sender.keys)

    def test_unclosed_container_menu_is_never_a_pass(self):
        native=FakeNative()
        sender=FakeSender(native)
        sender.key=lambda name,ms=80,**kw:None   # Escape never closes the menu
        result=extra.run_extra(sender,native,lambda l:{"path":"fake/"+l+".png"},
            health_check=lambda:False,window_state=lambda:{"hung":False},
            sleep=lambda _:None)
        group=next(g for g in result["groups"] if g["name"]=="activate_door_or_container")
        self.assertEqual("UNVERIFIED",group["status"])
        self.assertEqual("UNVERIFIED",result["status"])

    def test_commands_refused_in_combat_are_quieted_and_retried(self):
        native=FakeNative(combat=True)
        sender=FakeSender(native)
        result=extra.run_extra(sender,native,lambda label:{"path":label},health_check=lambda:False,
            window_state=lambda:{"hung":False},sleep=lambda seconds:None)
        self.assertEqual("PASS",result["status"],result)
        self.assertIn("combat_quiet",native.commands)
        self.assertLess(native.commands.index("combat_quiet"),native.commands.index("bow",native.commands.index("bow")+1))

    def test_missing_supported_native_bow_is_not_waived(self):
        result,native,sender,images=self.run_sample(bow=False)
        self.assertEqual("UNVERIFIED",result["status"])
        bow=next(g for g in result["groups"] if g["name"]=="bow_shot")
        self.assertEqual("UNVERIFIED",bow["status"])
        self.assertNotIn("left",[n for n,_ in sender.buttons])

    def test_health_failure_never_sends_combat_input(self):
        result,native,sender,images=self.run_sample(health=lambda:True)
        self.assertEqual("UNVERIFIED",result["status"])
        self.assertEqual([],sender.buttons)

    def test_window_hang_never_sends_combat_input(self):
        native=FakeNative()
        sender=FakeSender(native)
        result=extra.run_extra(sender,native,lambda _:{"path":"fake.png"},
            health_check=lambda:False,window_state=lambda:{"hung":True},
            sleep=lambda _:None)
        self.assertEqual("UNVERIFIED",result["status"])
        self.assertEqual([],sender.buttons)


if __name__=="__main__":unittest.main()
