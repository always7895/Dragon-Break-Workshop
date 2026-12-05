"""T20 additional Skyrim action samples — offline no game or actual input."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_actions_extra as extra

class FakeNative:
    def __init__(self, *, bow=True, target=True, shout=True, combat=False):
        self.combat, self.bow, self.target, self.shout, self.commands = combat, bow, target, shout, []
        self.state = {"ok": True, "ready": True, "pitch": -1.2, "aim_known": True, "aim_actor": False, "sword_right": True,
                      "bow_right": False, "arrow_current": False, "weapon_drawn": True, "attack_state": 0, "healing_left": False,
                      "casting_healing": False, "sneaking": False, "shout_ready": False, "activate_safe": False, "book_available": False,
                      "shout_equipped": False, "shield_worn": False, "container_menu_open": False, "menu_blocked": False}
    def request(self, command, **kwargs):
        self.commands.append(command)
        if command == "combat_quiet": self.combat = False
        elif self.combat and command in ("bow", "healing", "shout", "equip"): return dict(self.state, ok=False, in_combat=True)
        if command == "bow" and self.bow: self.state.update(bow_right=True, arrow_current=True)
        elif command == "healing": self.state.update(healing_left=True)
        elif command == "book": self.state.update(book_available=True)
        elif command == "shout" and self.shout: self.state.update(shout_equipped=True)
        elif command == "equip": self.state.update(shield_worn=True)
        elif command == "activate":
            if not self.target: return dict(self.state, ok=False)
            self.state.update(container_menu_open=True, menu_blocked=True)
        return dict(self.state)

class FakeSender:
    def __init__(self, native): self.native, self.keys, self.buttons, self.mouse_moves = native, [], [], []
    def guard(self): pass
    def key(self, name, ms=80, **kwargs):
        self.keys.append(name)
        if name == "LCtrl": self.native.state["sneaking"] = not self.native.state["sneaking"]
        elif name == "Escape": self.native.state.update(container_menu_open=False, menu_blocked=False)
    def button(self, name, ms=80, **kwargs):
        self.buttons.append((name, ms))
        cb = kwargs.get("during")
        if cb:
            if name == "left": self.native.state["attack_state"] = 1
            elif name == "right": self.native.state["casting_healing"] = True
            cb()
            self.native.state.update(attack_state=0, casting_healing=False)
    def mouse(self, dx, dy, steps=4): self.mouse_moves.append((dx, dy))

class ExtraActionOffline(unittest.TestCase):
    def run_sample(self, *, bow=True, health=lambda: False, clock=None, target=True, shout=True, combat=False, hung=False, sender_key=None):
        native = FakeNative(bow=bow, target=target, shout=shout, combat=combat)
        sender, rows, vclk = FakeSender(native), [], [0.0]
        if sender_key: sender.key = sender_key
        clk_fn = (lambda: vclk[0]) if clock is None else clock
        slp_fn = (lambda _s: None) if clock is not None else (lambda s: vclk.__setitem__(0, vclk[0] + max(float(s or 0), 0.1)))
        value = extra.run_extra(sender, native, lambda l: (rows.append(l), {"path": f"fake/{l}.png"})[1], health_check=health,
                                window_state=lambda: {"hung": hung}, sleep=slp_fn, clock=clk_fn)
        return value, native, sender, rows

    def test_every_category_passes_with_native_proof(self):
        result, native, sender, images = self.run_sample()
        self.assertEqual("PASS", result["status"], result)
        groups = {row["name"]: row for row in result["groups"]}
        for name in ("bow_shot", "restoration_healing", "sneak", "shout", "activate_door_or_container", "equip_from_inventory", "book_prep"):
            self.assertEqual("PASS", groups[name]["status"], groups[name])
        for cmd in ("bow", "healing", "shout", "activate", "equip"): self.assertIn(cmd, native.commands)
        self.assertTrue("Escape" in sender.keys and not native.state["container_menu_open"] and {"action-bow_shot", "action-activate"}.issubset(images))

    def test_no_target_or_shout_keeps_documented_native_reason(self):
        result, _native, sender, _images = self.run_sample(target=False, shout=False)
        self.assertEqual("PASS_WITH_NATIVE_EXCEPTIONS", result["status"], result)
        groups = {row["name"]: row for row in result["groups"]}
        for name in ("shout", "activate_door_or_container"):
            self.assertTrue(groups[name]["status"] == "NATIVE_UNAVAILABLE" and groups[name]["native_reason"].startswith("NATIVE_"), groups[name])
        self.assertTrue(groups["equip_from_inventory"]["status"] == "PASS" and "Escape" not in sender.keys)

    def test_unclosed_container_and_missing_bow_stay_unverified(self):
        result, _, _, _ = self.run_sample(sender_key=lambda name, ms=80, **kw: None)
        result2, _, sender2, _ = self.run_sample(bow=False)
        self.assertEqual(("UNVERIFIED", "UNVERIFIED", "UNVERIFIED", "UNVERIFIED"),
                         (next(g for g in result["groups"] if g["name"] == "activate_door_or_container")["status"], result["status"],
                          result2["status"], next(g for g in result2["groups"] if g["name"] == "bow_shot")["status"]))
        self.assertNotIn("left", [n for n, _ in sender2.buttons])

    def test_commands_refused_in_combat_are_quieted_and_retried(self):
        result, native, _, _ = self.run_sample(combat=True)
        self.assertEqual("PASS", result["status"], result)
        self.assertIn("combat_quiet", native.commands)
        self.assertLess(native.commands.index("combat_quiet"), native.commands.index("bow", native.commands.index("bow") + 1))

    def test_health_or_window_hang_never_sends_combat_input(self):
        for name, kw in (("health", {"health": lambda: True}), ("hung", {"hung": True})):
            with self.subTest(name=name):
                result, _, sender, _ = self.run_sample(**kw)
                self.assertEqual(("UNVERIFIED", []), (result["status"], sender.buttons))

    def test_fast_ipc_multi_sample_bow_and_healing_passes(self):
        native = FakeNative()
        bow_reads, heal_reads, hold_tag = [0], [0], [None]
        orig_req = native.request
        def req(cmd, **kw):
            rep = orig_req(cmd, **kw)
            if cmd == "state" and hold_tag[0] == "left":
                bow_reads[0] += 1
                rep["attack_state"] = 1 if bow_reads[0] >= 3 else 0
            elif cmd == "state" and hold_tag[0] == "right":
                heal_reads[0] += 1
                rep["casting_healing"] = heal_reads[0] >= 8
            return rep
        native.request = req
        sender = FakeSender(native)
        def fast_btn(name, ms=80, **kw):
            sender.buttons.append((name, ms))
            hold_tag[0] = name
            try:
                if kw.get("during"): kw["during"]()
            finally:
                hold_tag[0] = None
        sender.button = fast_btn
        res = extra.run_extra(sender, native, lambda l: {"path": f"fake/{l}.png"}, health_check=lambda: False, window_state=lambda: {"hung": False}, sleep=lambda _s: None)
        groups = {g["name"]: g for g in res["groups"]}
        self.assertGreaterEqual(extra.HEALING_SAMPLES, 12)
        self.assertEqual(("PASS", 3, "PASS", 8), (groups["bow_shot"]["status"], bow_reads[0], groups["restoration_healing"]["status"], heal_reads[0]))

    def test_bow_waits_for_control_outage_and_retries_r(self):
        t = [0.0]
        native = FakeNative()
        native.state["weapon_drawn"] = False
        orig_req = native.request
        def req(cmd, **kw):
            rep = orig_req(cmd, **kw)
            rep["ready_weapon_input_enabled"] = t[0] >= 9.0
            return rep
        native.request = req
        sender, r_calls = FakeSender(native), [0]
        orig_key = sender.key
        def key_hook(name, ms=80):
            if name == "R":
                r_calls[0] += 1
                if r_calls[0] == 1:
                    sender.keys.append(name)
                    return
                native.state["weapon_drawn"] = True
            orig_key(name, ms)
        sender.key = key_hook
        res = extra.run_extra(sender, native, lambda l: {"path": f"fake/{l}.png"}, health_check=lambda: False, window_state=lambda: {"hung": False},
                              clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
        bow_row = next(g for g in res["groups"] if g["name"] == "bow_shot")
        self.assertEqual(("PASS", "PASS", 2), (res["status"], bow_row["status"], r_calls[0]))

if __name__ == "__main__":
    unittest.main()
