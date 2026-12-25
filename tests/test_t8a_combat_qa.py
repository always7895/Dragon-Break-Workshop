"""T8a: combat group, face close-ups, perf gate and Face Discoloration Fix check, all with a faked native reply."""
import ast, contextlib, inspect, json, sys, tempfile, textwrap, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT
import modops, modops_combat_qa as cq, modops_stability as st, modops_worldqa as wq

class Clock:
    def __init__(self): self.t = 0.0
    def monotonic(self): return self.t
    def sleep(self, s): self.t += s

class World:
    late_s = 2.1
    def __init__(self, clock, **fail):
        self.clock, self.fail, self.calls = clock, set(fail), []
        self.s = dict(ok=True, ready=True, protected=True, menu_blocked=False, staggered=False, attack_state=0, weapon_drawn=True,
                      ready_weapon_input_enabled=True, third_person=True, first_person=False, pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"],
                      pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"], stamina_current=100.0, shout_equipped=False, dummy_present=False,
                      dummy_loaded=False, dummy_dead=False, dummy_health=100.0, dummy_distance=140.0, dummy_staggered=False, dummy_ragdoll=False,
                      dummy_stagger_latched=False, dummy_stagger_events=0, dummy_ai_held=False, dummy_ref=0, horse_present=False, horse_loaded=False,
                      mounted=False, tdm_lock_known=True, tdm_target_lock=False, tk_dodging=False, tk_dodge_events=0, dodge_notify=-1,
                      last_graph_event="", shout_recovery=0.0, right_weapon_type=1, right_is_sword=True, right_empty=False,
                      face_loaded=False, face_distance=0.0, face_camera=False, perf_frames=0)
        if "rehold_cancels" in self.fail: self.fail.add("dies_on_release")
        self.misses = {"light_retry": 4, "power_retry": 3}  # swings that miss before a retried attack lands
        self.last_input, self.swing_distances, self.dead_at, self.aimed, self.mouses, self.keys, self.events = None, [], None, False, [], [], []
        if "combat" in self.fail or "combat_sticky" in self.fail: self.s["in_combat"] = True
        if "lock_unknown" in self.fail: self.s["tdm_lock_known"] = False
        if "sheathed" in self.fail: self.s["weapon_drawn"] = False
        if "shield" in self.fail: self.s.update(shield_worn=True, weapon_drawn=False, right_empty=True, right_is_sword=False)  # Run 10 1H+Shield graph desync
        self.r_drops = 2 if "drop_draw_twice" in self.fail else 10 ** 6 if "drop_draw_all" in self.fail else 0  # lost R edges
    def request(self, command, guard=None, timeout=6.0):
        s, ok = self.s, True
        self.calls.append(command)
        self.events.append(("cmd", command))
        self.clock.t += 0.05
        if getattr(self, "auto_drawn_at", None) is not None and self.clock.t >= self.auto_drawn_at: s["weapon_drawn"], self.auto_drawn_at = True, None
        if getattr(self, "dismount_at", None) is not None and self.clock.t >= self.dismount_at: (s.update(mounted=False), setattr(self, "dismount_at", None)) if self.__dict__.pop("dismount_seen", False) else setattr(self, "dismount_seen", True)  # lands just after the 3.5 s poll
        if getattr(self, "sit_at", None) is not None and self.clock.t >= self.sit_at: (s.update(sitting=True), setattr(self, "sit_at", None), self.events.append(("sit",)))
        if command == "state" and getattr(self, "_dodge_ticks", 0) > 0:
            self._dodge_ticks -= 1
            if self._dodge_ticks == 0: s["tk_dodging"] = False
        if getattr(self, "armed", False):
            if command == "combat_spawn": self.armed = False
            elif command == "state":
                s.update(dummy_dead=True, dummy_ragdoll=True)
                self.armed = False
        if self.dead_at is not None and self.clock.t >= self.dead_at:
            s["dummy_dead"] = True
            if "killmove" in self.fail: s.update(attack_state=0, third_person=True)
        elif self.dead_at is not None and "killmove" in self.fail: s.update(attack_state=1, third_person=False)
        if command == "spot":
            ok = "spot_refused" not in self.fail
            s.update(pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"], pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"])
            if "spot" in self.fail or ("spot_once" in self.fail and self.calls.count("spot") == 2): s["pos_x"] += 900
        elif command == "combat_spawn":
            if "spawn" in self.fail: ok = False
            elif not (("hold" in self.fail and s["dummy_present"]) or ("late_dead" in self.fail and s["dummy_dead"]) or ("killmove" in self.fail and self.dead_at is not None) or ("dies_on_release" in self.fail and s["dummy_dead"])):
                s.update(dummy_present=True, dummy_loaded=True, dummy_ai_held=True, dummy_dead=False, dummy_distance=140.0, dummy_ref=0 if "noref" in self.fail else (s["dummy_ref"] or 0x0010AB12))
                self.aimed = True
        elif command == "combat_quiet":
            self.quiets = getattr(self, "quiets", 0) + 1
            if "combat_stuck" not in self.fail and ("combat_sticky" not in self.fail or self.quiets > 1): s["in_combat"] = False
        elif command == "draw":
            if (ok := not s.get("in_combat") and "draw_refused" not in self.fail): s["weapon_drawn"] = True
        elif command == "shout":
            if s.get("in_combat"): ok = False
            else: s["shout_equipped"] = ok = "shout_arm" not in self.fail
        elif command == "combat_engage":
            if getattr(self, "pending_death", False):
                if "rehold_cancels" in self.fail: self.armed = True
                else: s.update(dummy_dead=True, dummy_ragdoll=True)
            s["dummy_ai_held"] = self.aimed = False
        elif command == "combat_heal":
            if s["dummy_dead"] and "lingering_kill" in self.fail: ok = False
            else: s.update(dummy_health=20.0 if "stuck" in self.fail else 100.0, dummy_stagger_latched=False, dummy_staggered=False)
        elif command == "combat_hp1":
            if "newref" in self.fail: s["dummy_ref"] += 1
            if "drift" in self.fail:
                self.fail.discard("drift")
                s["dummy_distance"] = 232.0
            if "hp1_never" in self.fail: s["dummy_health"] = 29.0
            elif "hp1_once" in self.fail: self.fail.discard("hp1_once")
            else: s["dummy_health"] = 1.0
        elif command == "combat_weapon_1h":
            s.update(right_weapon_type=1, right_is_sword=True, right_empty=False, in_combat=True if "aggro" in self.fail else s.get("in_combat"))
            if "late_auto_draw" in self.fail: s["weapon_drawn"], self.auto_drawn_at = False, self.clock.t + 0.9  # bow/shield swap redraws late
        elif command == "combat_weapon_2h": s.update(right_weapon_type=5 if "2h" not in self.fail else 1, right_is_sword=False, right_empty=False, shield_worn=False)
        elif command == "combat_weapon_unarmed": s.update(right_weapon_type=-1, right_is_sword=False, right_empty=True)
        elif command == "combat_dodge":
            if "dodge_refused_once" in self.fail:
                self.fail.remove("dodge_refused_once")
                s["dodge_notify"], ok = 0, False
            else:
                s["dodge_notify"] = 0 if "dodge_refused" in self.fail else 1
                ok = s["dodge_notify"] == 1
                if "dodge_noanim" not in self.fail: s["tk_dodge_events"] += 1
                if "dodge_stamina" not in self.fail: s["stamina_current"] = 85.0
                if ok and "dodge_drift" in self.fail:
                    s["pos_x"] -= 117.7
                    s["tk_dodging"] = True
                    self._dodge_ticks = 3
        elif command.startswith("face_") and command != "face_end":
            ok = "face" not in self.fail
            if "face_slip" in self.fail and command == "face_sigrid":
                self.slips = getattr(self, "slips", 0) + 1
                ok = self.slips != 3
            self.held = getattr(self, "held", s["weapon_drawn"])
            s.update(face_loaded=ok, face_camera=ok, first_person=ok, third_person=not ok, weapon_drawn=False, face_distance=43.0 if "face_close" in self.fail else 90.0)
            if command == "face_dummy": s["pos_x"] = wq.QA_SPOT["x"] + 90.0 if "face_dummy_small_drift" in self.fail else s["pos_x"] + 300
        elif command == "face_end":
            s.update(face_camera=False, first_person=False, third_person=True, weapon_drawn=self.__dict__.pop("held", s["weapon_drawn"]))
            if not hasattr(self, "face_dummy_end_x"): self.face_dummy_end_x = s["pos_x"]
        elif command == "combat_remove":
            if "roadside" in self.fail and not hasattr(self, "sit_at"): (s.update(in_combat=True, sitting=False), setattr(self, "sit_at", None))  # Run 10 horse entry
            s.update(dummy_present=False, horse_present=False, dummy_ref=0)
            self.fresh = True
        elif command == "combat_horse":
            if not s["horse_present"]: self.horses = getattr(self, "horses", 0) + 1
            s.update(horse_present=True, horse_loaded="horse" not in self.fail)
        elif command == "combat_mount":
            s["mounted"] = "mount" not in self.fail and not ("mount_first_refused" in self.fail and getattr(self, "horses", 0) < 2) and wq.qa_at_spot(s)
            if "roadside" in self.fail: self.sit_at = self.clock.t + 1.0  # saddle settle
        reply = dict(s, ok=ok, command=command)
        if guard: guard()
        return reply
    def guard(self): return None
    def mouse(self, dx, dy, steps=10): (self.mouses.append((dx, dy)), self.events.append(("mouse", dx, dy)))
    def key(self, name, ms=80, during=None):
        s = self.s
        self.keys.append((name, ms))
        self.events.append(("key", name, ms))
        if during: during()
        if name == "Z":
            aimed, self.aimed = self.aimed, False
            if "shout_cd" not in self.fail: s["shout_recovery"] = 15.0
            if "shout_stagger" not in self.fail and aimed: s["dummy_stagger_latched"] = True
        elif name == "E" and s["mounted"] and "slow_dismount" in self.fail: self.dismount_at = self.clock.t + 3.5
        elif name == "E" and s["mounted"] and "dismount" not in self.fail and not ("roadside" in self.fail and s["pos_x"] < wq.QA_SPOT["x"] + 100): s["mounted"] = False  # boulder blocks
        elif name == "R" and getattr(self, "auto_drawn_at", None) is not None: self.auto_drawn_at = None  # R mid auto-draw cancels it
        elif name == "R" and self.r_drops > 0: self.r_drops -= 1
        elif name == "R" and s.get("shield_worn"): pass  # 1H+Shield desync ignores R
        elif name == "R": s["weapon_drawn"] = not s["weapon_drawn"]
        elif name == "W": s["pos_x"] += ms * 0.25
    def button(self, name, ms, during=None, first_ms=600):
        s = self.s
        self.events.append(("button", name, ms))
        if name == "middle":
            self.presses = getattr(self, "presses", 0) + 1
            if "lock" not in self.fail and not ("lock_second" in self.fail and self.presses == 1): s["tdm_target_lock"] = not s["tdm_target_lock"]
            return
        aimed, self.aimed = self.aimed, False
        if (miss := "power_retry" if ms >= 1000 else "light_retry") in self.fail and self.misses[miss] > 0: self.misses[miss], aimed = self.misses[miss] - 1, False
        if "stuck" in self.fail and s["dummy_health"] <= 1.0 and not getattr(self, "fresh", False): aimed = False
        self.swing_distances.append(s["dummy_distance"])
        if s["right_empty"] and ("drop_unarmed_once" in self.fail or "drop_unarmed_all" in self.fail):
            self.fail.discard("drop_unarmed_once")
            s["attack_state"] = 0
            if during: during()
            return
        s["attack_state"] = 2 if "no_attack_state" not in self.fail and "events_only" not in self.fail else 0
        if "no_attack_state" not in self.fail: s["attack_events"] = s.get("attack_events", 0) + 3  # recorded swings add three or more; a lone one is an attackStop
        if during: during()
        s["attack_state"] = 0
        if ms >= 1000:
            if "power" not in self.fail and aimed:
                if "stagger_only" in self.fail: s["dummy_staggered"] = True
                else:
                    s["dummy_health"] -= 12.0
                    if "lingering_kill" in self.fail: s.update(dummy_health=-5.0, dummy_dead=True)
        elif "light_once" in self.fail:
            self.fail.discard("light_once")
        elif "light" not in self.fail and aimed:
            s["dummy_health"] = max(0.0, s["dummy_health"] - 8.0)
            if s["dummy_health"] <= 1.0 + (0.0 if "kill" not in self.fail else -1) and s["dummy_health"] < 1.5 and "kill" not in self.fail and "dies_on_release" not in self.fail: s["dummy_dead"] = True
            if s["dummy_health"] <= 0 and "kill" not in self.fail and "dies_on_release" not in self.fail: s["dummy_dead"] = True
        if aimed and s["dummy_health"] <= 1.0 and "kill" not in self.fail:
            if "dies_on_release" in self.fail: self.pending_death = True
            elif "killmove" in self.fail: self.dead_at = self.clock.t + 4.0
            elif "late_dead" in self.fail: self.dead_at = self.clock.t + self.late_s
            else: s["dummy_dead"] = True

def run(**fail):
    clock, shots = Clock(), []
    world = World(clock, **fail)
    return cq.run_combat(world, world, capture=lambda l: shots.append(l) or {"path": l + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep), world, shots
rows = lambda result: {r["name"]: r for r in result["groups"]}

class CombatGroupTests(unittest.TestCase):
    def test_face_all_pass_and_failures(self):
        result, world, shots = run(face_slip=1)
        self.assertTrue((rows(result)["face_sigrid"]["status"], shots.count("combat-face-sigrid"), len([x for x in shots if x.startswith("combat-face-sigrid")])) == ("PASS", 1, cq.FACE_SHOTS) and world.calls.count("face_sigrid") >= 6 + cq.FACE_SHOTS)
        seen = []
        judge = lambda p, *_a, **_k: (seen.append(p), {"status": "PASS" if p == "b.png" else "FAIL"})[1]
        self.assertEqual(("PASS", ["a.png", "b.png"], "FAIL", "PASS"), (cq.judge_face(["a.png", "b.png", "c.png"], judge)["status"], list(seen), cq.judge_face(["a.png", "c.png"], judge)["status"], cq.judge_face("b.png", judge)["status"]))
        res, w, _ = run()
        r = rows(res)
        self.assertEqual("PASS", res["status"], [(x["name"], x["reason"]) for x in res["groups"]])
        self.assertTrue(all(r[n]["status"] == "PASS" for n in ("spot", "dummy_spawn", "face_dummy", "shout_arm", "light_attack", "power_attack", "tdm_lock_on", "tk_dodge", "shout_cast", "two_handed", "unarmed", "kill", "dummy_removed", "mount_dismount", "face_alvor", "face_sigrid", "face_khajiit"))
                        and ([f["subject"] for f in res["faces"]], {f["label"] for f in res["frames"] if f["label"] in ("midswing", "shout", "mounted")}, [c for c in w.calls if c == "combat_remove"][-1]) == (["dummy", "alvor", "sigrid", "khajiit"], {"midswing", "shout", "mounted"}, "combat_remove")
                        and not (w.s["dummy_present"] or w.s["horse_present"]) and w.s["third_person"] and r["tk_dodge"]["stamina_dropped"])
        res_dr, w_dr, _ = run(dodge_refused_once=True)
        self.assertEqual(("PASS", 2), (rows(res_dr)["tk_dodge"]["status"], w_dr.calls.count("combat_dodge")))
        for flag, name, reason in (("spot", "spot", "QA_SPOT_UNVERIFIED"), ("light", "light_attack", "LIGHT_ATTACK_NO_HEALTH_DROP"), ("power", "power_attack", "POWER_ATTACK_NO_STAGGER"),
                                  ("lock", "tdm_lock_on", "TDM_LOCK_ON_NOT_OBSERVED"), ("dodge_refused", "tk_dodge", "TK_DODGE_EVENT_REFUSED"), ("dodge_noanim", "tk_dodge", "TK_DODGE_ANIMATION_NOT_OBSERVED"),
                                  ("2h", "two_handed", None), ("no_attack_state", "two_handed", "TWO_HANDED_NO_ATTACK_STATE"), ("kill", "kill", "DUMMY_NOT_DEAD"),
                                  ("mount", "mount_dismount", "MOUNT_NOT_OBSERVED"), ("dismount", "mount_dismount", "DISMOUNT_NOT_OBSERVED"), ("face", "face_alvor", "FACE_NOT_FRAMED"),
                                  ("shout_arm", "shout_arm", "SHOUT_NOT_EQUIPPED"), ("lock_unknown", "tdm_lock_on", "TDM_GRAPH_VARIABLE_UNREADABLE"), ("horse", "mount_dismount", "HORSE_NOT_LOADED")):
            res_f, w_f, _ = run(**{flag: True})
            row = rows(res_f)[name]
            self.assertTrue(row["status"] != "PASS" and (not reason or row["reason"] == reason) and res_f["status"] == ("PASS" if name in cq.REPORT_ONLY_ROWS else "UNVERIFIED")
                            and not (w_f.s["dummy_present"] or w_f.s["horse_present"]) and w_f.s["third_person"], row)
    def test_combat_behaviors_and_budget_losses(self):
        res, world, _ = run(hp1_once=True)
        rk = rows(res)["kill"]
        self.assertTrue((res["status"], world.calls.count("combat_hp1"), wq.qa_at_spot(world.s), world.calls.count("spot"), (rows(res)["light_attack"]["status"], rows(res)["light_attack"]["dummy_distance"]),
                         (rk["status"], rk["reason"], rk["dummy_ref"], rk["fresh_dummy"])) == ("PASS", 2, True, 6, ("PASS", 140.0), ("PASS", "DUMMY_KILLED_SAME_ACTOR", 0x0010AB12, False))
                        and "combat_spawn" in world.calls[world.calls.index("combat_engage"):])
        res_hold, _, _ = run(hold=True)
        self.assertTrue(all(rows(res_hold)[n]["status"] == "UNVERIFIED" and "DUMMY_HOLD_UNVERIFIED" in rows(res_hold)[n]["reason"] for n in ("light_attack", "power_attack", "kill")))
        self.assertEqual(("FAIL", "DUMMY_ACTOR_CHANGED", "UNVERIFIED", "DUMMY_REF_UNVERIFIED"), (rows(run(newref=True)[0])["kill"]["status"], rows(run(newref=True)[0])["kill"]["reason"], rows(run(noref=True)[0])["kill"]["status"], rows(run(noref=True)[0])["kill"]["reason"]))
        res_d, w_d, _ = run(drift=True)
        rk_fail = rows(run(kill=True)[0])["kill"]
        res_hp1, w_hp1, _ = run(hp1_never=True)
        rk_hp1, rp = rows(res_hp1)["kill"], rows(run()[0])["power_attack"]
        self.assertTrue(rows(res_d)["kill"]["status"] == "PASS" and sum(r["name"] == "kill" for r in res_d["groups"]) == 1 and w_d.swing_distances and max(w_d.swing_distances) <= cq.DUMMY_MELEE_REACH
                        and (rk_fail["status"], rk_fail["reason"], rk_fail["swings"], rk_fail["attack_states"]) == ("FAIL", "DUMMY_NOT_DEAD", cq.KILL_SWINGS, [2])
                        and (rk_hp1["status"], rk_hp1["reason"], w_hp1.calls.count("combat_hp1"), res_hp1["status"], rk_hp1["report_only"], res_hp1["rows"]["kill"], len(res_hp1["rows"])) == ("UNVERIFIED", "DUMMY_ONE_HEALTH_UNVERIFIED", 3, "PASS", True, "UNVERIFIED", 17)
                        and rp["status"] == "PASS" and not rp["dummy_staggered"] and rp["health_after"] < rp["health_before"])
        for flag, exp_stag in (("stagger_only", True), ("power", False)):
            r = rows(run(**{flag: True})[0])["power_attack"]
            self.assertEqual(("FAIL", "POWER_ATTACK_NO_STAGGER", exp_stag), (r["status"], r["reason"], r["dummy_staggered"]))
        r_so, r_sr = run(spot_once=True)[0], run(spot_refused=True)[0]
        self.assertEqual(("PASS", 1, wq.QA_SPOT["x"] + 900, "FAIL", "QA_SPOT_REFUSED", True, True), (r_so["status"], len(r_so["spot_misses"]), r_so["spot_misses"][0]["pos_x"], rows(r_sr)["spot"]["status"], rows(r_sr)["spot"]["reason"], r_sr["spot_misses"][0]["refused"], "in_combat" in r_sr["spot_misses"][0]))
        for fail in ({}, {"shout_cd": True}, {"shout_stagger": True}): self.assertEqual("PASS", rows(run(**fail)[0])["shout_cast"]["status"])
        r_sc, _, _ = run(shout_cd=True, shout_stagger=True)
        self.assertEqual(("SHOUT_NOT_CAST_NO_EVIDENCE", None, "PASS", "UNVERIFIED", "FAIL"), (rows(r_sc)["shout_cast"]["reason"], rows(r_sc)["shout_cast"].get("report_only"), rows(r_sc)["shout_arm"]["status"], r_sc["status"], rows(r_sc)["shout_cast"]["status"]))
        for flag in ("combat", "combat_sticky"):
            res_c, w_c, _ = run(**{flag: True})
            self.assertTrue((rows(res_c)["shout_arm"]["status"], rows(res_c)["shout_cast"]["status"], res_c["status"]) == ("PASS", "PASS", "PASS") and w_c.calls.index("combat_quiet") < w_c.calls.index("shout"))
        r_lk, w_lk, _ = run(lingering_kill=True)
        self.assertTrue(r_lk["status"] == "PASS" and rows(r_lk)["tdm_lock_on"]["status"] == "PASS" and w_lk.calls.count("combat_remove") >= 2)
        self.assertEqual(("PASS", False, "PASS", 2), (rows(run(dodge_stamina=True)[0])["tk_dodge"]["status"], rows(run(dodge_stamina=True)[0])["tk_dodge"]["stamina_dropped"], rows(run(lock_second=True)[0])["tdm_lock_on"]["status"], run(lock_second=True)[1].presses - 1))
        for late in (2.1, 3.55):
            World.late_s = late
            try: self.assertEqual("PASS", rows(run(late_dead=True)[0])["kill"]["status"])
            finally: World.late_s = 2.1
        r_st, w_st, _ = run(stuck=True)
        self.assertTrue(rows(r_st)["kill"]["status"] == "PASS" and rows(r_st)["kill"]["fresh_dummy"] and w_st.calls.count("combat_hp1") == 1 and r_st["status"] == "PASS" and rows(r_st)["kill"]["swings"] < cq.KILL_SWINGS)
        r_ev, _, _ = run(events_only=True)
        self.assertEqual(("PASS", 1, "PASS", 2, "PASS", True, "PASS", 1), (rows(run(killmove=True)[0])["kill"]["status"], rows(run(killmove=True)[0])["kill"]["swings"],
                         rows(run(mount_first_refused=True)[0])["mount_dismount"]["status"], run(mount_first_refused=True)[1].horses, rows(run(dies_on_release=True)[0])["kill"]["status"],
                         rows(run(dies_on_release=True)[0])["kill"]["dummy_dead"], rows(run(rehold_cancels=True)[0])["kill"]["status"], rows(run(rehold_cancels=True)[0])["kill"]["swings"]))
        for name in ("two_handed", "unarmed"): self.assertEqual(("PASS", True, 0), (rows(r_ev)[name]["status"], rows(r_ev)[name]["attack_event_seen"], rows(r_ev)[name]["attack_states"][0]))
        r_sp = rows(run(spawn=True)[0])
        self.assertEqual(("DUMMY_NOT_READY", "SKIPPED_NO_DUMMY"), (r_sp["dummy_spawn"]["reason"], r_sp["light_attack"]["reason"].split(":")[-1]))
        clock, w2, w3 = Clock(), World(Clock()), World(Clock())
        w1 = World(clock)
        res1 = cq.run_combat(w1, w1, capture=lambda l: {"path": l}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep, budget_s=0.2)
        w2.s["protected"] = False
        res2 = cq.run_combat(w2, w2, capture=lambda l: {"path": l}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=w2.clock.monotonic, sleep=w2.clock.sleep)
        orig = w3.request
        w3.request = lambda cmd, **kw: (w3.s.__setitem__("protected", False) if cmd == "combat_hp1" else None, orig(cmd, **kw))[1]
        res3 = cq.run_combat(w3, w3, capture=lambda l: {"path": l}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=w3.clock.monotonic, sleep=w3.clock.sleep)
        kill = rows(res3)["kill"]
        self.assertTrue(res1["status"] == "UNVERIFIED" and any(r["reason"] == "COMBAT_ACTION_BUDGET" for r in res1["groups"]) and "QA_PROTECTION_LOST" in rows(res2)["spot"]["reason"] and len(res2["groups"]) == 1 and "report_only" not in kill and "QA_PROTECTION_LOST" in kill["reason"] and (res3["groups"][-1]["name"], res3["status"]) == ("kill", "UNVERIFIED"))
        for fail_n, exp_st in ((1, "PASS"), (2, "UNVERIFIED")):
            w4, hits = World(Clock()), [0]
            o4 = w4.request
            def flaky(cmd, **kw):
                if cmd == "combat_weapon_1h" and hits[0] < fail_n:
                    hits[0] += 1
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
                return o4(cmd, **kw)
            w4.request = flaky
            r4 = cq.run_combat(w4, w4, capture=lambda l: {"path": l}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=w4.clock.monotonic, sleep=w4.clock.sleep)
            self.assertEqual((exp_st, fail_n == 1), (rows(r4)["light_attack"]["status"], bool(rows(r4)["light_attack"].get("native_retry"))))
class PerfFaceAndWiringTests(unittest.TestCase):
    def monitor(self, base, peak):
        m = cq.VramMonitor(query=lambda: None)
        m.baseline_mib, m.peak_mib, m.samples = base, peak, 3
        return m
    def frames(self, **kw): return {**dict(frames=9000, seconds=95.0, median_fps=120.0, p1_low_fps=80.0, avg_fps=118.0, max_frame_ms=30.0), **kw}
    def test_perf_vista_vram_face_and_wiring(self):
        reply = dict(ok=True, perf_frames=10, perf_seconds=1.0, perf_median_fps=100.0, perf_p1_low_fps=70.0, perf_avg_fps=99.0, perf_max_frame_ms=20.0)
        self.assertEqual(100.0, cq.native_perf(reply)["median_fps"])
        for bad in (dict(reply, perf_frames=None), dict(reply, ok=False), None): self.assertIsNone(cq.native_perf(bad))
        m = self.monitor(2000, 20000)
        self.assertEqual(("PASS", "FAIL", "PERF_MEDIAN_FPS_BELOW_30", "PERF_P1_LOW_FPS_BELOW_30", "FAIL", "PERF_VRAM_DELTA_ABOVE_27GB", "PASS", "PASS", "FAIL", "PERF_HITCH_ABOVE_100MS"),
                         (cq.evaluate_perf(self.frames(), m)["status"], cq.evaluate_perf(self.frames(median_fps=29.9), m)["status"], cq.evaluate_perf(self.frames(median_fps=29.9), m)["reason"],
                          cq.evaluate_perf(self.frames(p1_low_fps=29.0, avg_fps=29.0), m)["reason"], cq.evaluate_perf(self.frames(), self.monitor(2000, 2000 + 27 * 1024))["status"],
                          cq.evaluate_perf(self.frames(), self.monitor(2000, 2000 + 27 * 1024))["reason"], cq.evaluate_perf(self.frames(), self.monitor(2000, 2000 + 27 * 1024 - 1))["status"],
                          cq.evaluate_perf(self.frames(max_frame_ms=100.0), m)["status"], cq.evaluate_perf(self.frames(max_frame_ms=100.1, avg_fps=29.5), m)["status"], cq.evaluate_perf(self.frames(max_frame_ms=120.0, avg_fps=29.5), m)["reason"]))
        slow = self.frames(median_fps=25.0, p1_low_fps=20.0)
        rfg, ra, rb, rv = cq.evaluate_perf(slow, m, frame_generation=True), cq.evaluate_perf(self.frames(median_fps=130.0), m, active=self.frames(median_fps=25.0, seconds=30.0)), cq.evaluate_perf(self.frames(median_fps=100.0), m, active=self.frames(median_fps=120.0)), cq.evaluate_perf(self.frames(), self.monitor(None, 3000))
        self.assertEqual(("FAIL", (30.0, 30.0), "PERF_MEDIAN_FPS_BELOW_30", "PERF_MEDIAN_FPS_BELOW_30", "PERF_MEDIAN_FPS_BELOW_30", "PERF_P1_LOW_FPS_BELOW_30"),
                         (rfg["status"], (rfg["gates"]["median_fps_min"], rfg["gates"]["p1_low_fps_min"]), cq.evaluate_perf(slow, m, frame_generation=False)["reason"],
                          cq.evaluate_perf(slow, m)["reason"], cq.evaluate_perf(self.frames(median_fps=29.9), m, frame_generation=True)["reason"], cq.evaluate_perf(self.frames(p1_low_fps=29.0, avg_fps=29.0), m, frame_generation=True)["reason"]))
        self.assertEqual(("FAIL", "PERF_MEDIAN_FPS_BELOW_30", 25.0, "PASS", 100.0, "PASS", "PERF_SAMPLE_UNAVAILABLE", "PERF_SAMPLE_UNAVAILABLE", "PERF_SAMPLE_TOO_SHORT", "UNVERIFIED", "PERF_VRAM_UNAVAILABLE"),
                         (ra["status"], ra["reason"], ra["median_fps_active"], rb["status"], rb["median_fps_gated"], cq.evaluate_perf(self.frames(), m, active=None)["status"],
                          cq.evaluate_perf(None, m)["reason"], cq.evaluate_perf(self.frames(frames=0), m)["reason"], cq.evaluate_perf(self.frames(seconds=20.0), m)["reason"], rv["status"], rv["reason"]))
        locked, frames = {"ok": True, "vista_locked": True, "vista_weather": 1, "vista_hour": 12.0}, self.frames(seconds=24.0)
        r = cq.evaluate_vista_perf(frames, locked, frame_generation=False)
        self.assertEqual(("PASS", "PERF_VISTA_GATES_MET", 12.0, "PASS"), (r["status"], r["reason"], r["game_hour"], cq.evaluate_vista_perf(self.frames(seconds=24.0, median_fps=65.0), locked, True)["status"]))
        for f, fg, exp in ((self.frames(seconds=24.0, median_fps=25.0), False, "PERF_VISTA_MEDIAN_FPS_BELOW_30"), (self.frames(seconds=24.0, median_fps=25.0), True, "PERF_VISTA_MEDIAN_FPS_BELOW_30"),
                           (self.frames(seconds=24.0, max_frame_ms=120.0, avg_fps=29.5), False, "PERF_VISTA_HITCH_ABOVE_100MS"), (self.frames(seconds=5.0), False, "PERF_VISTA_SAMPLE_TOO_SHORT"), (None, False, "PERF_VISTA_SAMPLE_UNAVAILABLE")):
            self.assertEqual(exp, cq.evaluate_vista_perf(f, locked, fg)["reason"])
        for bad in (None, {"ok": True, "vista_locked": False}, {"ok": False, "vista_locked": True}): self.assertEqual("PERF_VISTA_LOCK_UNCONFIRMED", cq.evaluate_vista_perf(frames, bad)["reason"])
        spiky = self.frames(avg_fps=89.3, median_fps=93.1, p1_low_fps=20.6, max_frame_ms=954.1)  # loading spikes under a sustained 89 FPS stay report-only
        self.assertEqual([("PASS", True), ("PASS", True), ("PASS", False)], [(r["status"], r.get("spike_exempted", False)) for r in (cq.evaluate_perf(spiky, m), cq.evaluate_vista_perf(dict(spiky, seconds=24.0), locked), cq.evaluate_perf(self.frames(), m))])
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_30", cq.evaluate_perf(self.frames(avg_fps=29.0), m)["reason"])  # a low sustained average fails without spikes
        p1, p2, p3 = {"status": "PASS", "reason": "PERF_GATES_MET"}, {"status": "FAIL", "reason": "PERF_MEDIAN_FPS_BELOW_30"}, {"status": "PASS", "reason": "PERF_GATES_MET"}
        cq.merge_vista(p1, {"status": "FAIL", "reason": "PERF_VISTA_HITCH_ABOVE_100MS"})
        cq.merge_vista(p2, {"status": "UNVERIFIED", "reason": "PERF_VISTA_LOCK_UNCONFIRMED"})
        cq.merge_vista(p3, {"status": "PASS", "reason": "PERF_VISTA_GATES_MET"})
        self.assertEqual(("FAIL", "PERF_VISTA_HITCH_ABOVE_100MS", "PERF_MEDIAN_FPS_BELOW_30", "PASS"), (p1["status"], p1["reason"], p2["reason"], p3["status"]))
        sent, waits = [], []
        sample = dict(ok=True, perf_frames=2000, perf_seconds=24.0, perf_median_fps=100.0, perf_p1_low_fps=70.0, perf_avg_fps=99.0, perf_max_frame_ms=20.0)
        req = lambda c: (sent.append(c), {"ok": True, "vista_locked": True, "vista_weather": 7, "vista_hour": 12.0} if c == "vista_lock" else sample if c == "perf_stop" else {"ok": True})[1]
        for cmd_list, cond_fn, exp in (
            (["vista_lock", "perf_reset", "perf_start", "perf_stop", "vista_release"], lambda s: False, ("PASS", cq.PERF_VISTA_SETTLE_S)),
        ):
            rv = wq.run_vista_perf(req, lambda s: waits.append(s) or cond_fn(s), None, False)
            self.assertEqual((exp[0], cmd_list, [exp[1], cq.PERF_VISTA_SECONDS]), (rv["status"], sent, waits))
        for r_call, check_fn in (
            (lambda: wq.run_vista_perf(req, lambda s: True, None, False), lambda rv0: rv0 is None and sent[-1] == "vista_release"),
            (lambda: wq.run_vista_perf(lambda c: sent.append(c) or None, lambda s: False, None, False), lambda rv0: (rv0["status"], rv0["reason"], sent) == ("UNVERIFIED", "PERF_VISTA_LOCK_UNCONFIRMED", ["vista_lock", "vista_release"])),
            (lambda: wq.run_vista_perf(req, lambda s: False, wq.NativeSessionBudget(end=100.0, clock=lambda: 99.0), False), lambda rv0: (rv0["status"], rv0["reason"], sent) == ("UNVERIFIED", "PERF_VISTA_NATIVE_SESSION_BUDGET", [])),
        ):
            sent.clear()
            self.assertTrue(check_fn(r_call()))
        src, values = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8"), iter([1000, 5000, 3000])
        for needle in ("sky->ForceWeather(weather, true)", "ReleaseWeatherOverride()", "float hour = 12.0f", "calendar->gameHour->value = hour", '"vista_locked":{}', "Vista(false);"): self.assertIn(needle, src)
        vm = cq.VramMonitor(query=lambda: next(values))
        self.assertEqual((1000, 5000, 3000), (vm.take_baseline(), vm.sample(), vm.sample()))
        self.assertTrue((vm.baseline_mib, vm.peak_mib, cq.nvidia_smi_used_mib(run=lambda *a, **k: type("O", (), {"returncode": 0, "stdout": "1200\n31000\n"})())) == (1000, 5000, 31000) and cq.nvidia_smi_used_mib(run=lambda *a, **k: (_ for _ in ()).throw(OSError("no nvidia-smi"))) is None)
        scan = lambda dlls: (d := Path(tempfile.mkdtemp()), (d / "modops-skse-scan.json").write_text(json.dumps({"dlls": dlls}), encoding="utf-8"), d)[2]
        good = lambda: {"combat_qa": {"status": "PASS"}, "perf": {"status": "PASS"}, "face_discoloration_fix": {"status": "PASS"}, "combat_vision": {"face-dummy": {"status": "PASS"}, "face-alvor": {"status": "PASS"}, "face-sigrid": {"status": "PASS"}, "tpose-mounted": {"status": "PASS"}}}
        ok = scan([{"dll": "FaceGenFixes.dll", "effective": True, "mod": "Face Discoloration Fix SE 1.0.4", "log_evidence": {"status": "LOADED"}}])
        self.assertEqual(("PASS", "LOADED", "FACE_FIX_DLL_NOT_EFFECTIVE", "FACE_FIX_DLL_MISSING", "SKSE_SCAN_MISSING", None),
                         (cq.face_fix_check(ok)["status"], cq.face_fix_check(ok)["log_status"], cq.face_fix_check(scan([{"dll": "FaceGenFixes.dll", "effective": False}]))["reason"],
                          cq.face_fix_check(scan([{"dll": "x.dll"}]))["reason"], cq.face_fix_check(Path(tempfile.mkdtemp()))["reason"], cq.world_gate(good())))
        r1 = good()
        r1["combat_qa"] = {"status": "UNVERIFIED", "reason": "COMBAT_ROW_KILL_DUMMY_NOT_DEAD"}
        self.assertEqual("COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD", cq.world_gate(r1))
        r1["perf"] = {"status": "FAIL", "reason": "PERF_P1_LOW_FPS_BELOW_30"}
        self.assertEqual("COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD;PERF_P1_LOW_FPS_BELOW_30", cq.world_gate(r1))
        for mut, exp in ((lambda r: r["perf"].update(status="FAIL", reason="PERF_MEDIAN_FPS_BELOW_30"), "PERF_MEDIAN_FPS_BELOW_30"), (lambda r: r.pop("perf"), "PERF_MISSING"),
                         (lambda r: r["face_discoloration_fix"].update(status="FAIL", reason="FACE_FIX_DLL_MISSING"), "FACE_FIX_FACE_FIX_DLL_MISSING"),
                         (lambda r: (r["combat_vision"].__setitem__("face-alvor", {"status": "FAIL"}), r["combat_vision"].pop("face-sigrid")), None),
                         (lambda r: r["combat_vision"].__setitem__("tpose-mounted", {"status": "FAIL"}), "COMBAT_T_POSE_DETECTED_MOUNTED"),
                         (lambda r: r["combat_vision"].__setitem__("tpose-mounted", {"status": "UNVERIFIED"}), None)):
            r = good()
            mut(r)
            self.assertEqual(exp, cq.world_gate(r))
        seen = []
        self.assertTrue((cq.judge_face("a.png", lambda p, q, c, e, profile_dir=None: (seen.append((p, q, e)), {"status": "PASS"})[1])["status"],
                         cq.judge_face(None, lambda *a, **k: {"status": "PASS"})["status"], cq.judge_tpose("a.png", lambda *a, **k: 1 / 0)["status"]) == ("PASS", "UNVERIFIED", "UNVERIFIED") and "match the neck" in seen[0][1] and seen[0][2] == "match")
        new = {"combat_spawn", "combat_engage", "combat_heal", "combat_hp1", "combat_remove", "combat_horse", "combat_mount", "combat_dodge", "combat_weapon_1h", "combat_weapon_2h", "combat_weapon_unarmed", "face_dummy", "face_alvor", "face_sigrid", "face_end", "perf_start", "perf_stop", "perf_sample", "perf_reset", "vista_lock", "vista_release"}
        self.assertTrue(new <= wq.NativeQAControl.COMMANDS and all(f'command != "{c}"' in src for c in new) and all(o in wq.NativeQAControl.COMMANDS for o in ("state", "spot", "camera_frame", "yaw_step", "prepare", "restore"))
                        and all(n in src for n in ("kBanditBase = 0x1BCD8", "kAlvorRef = 0x13482", "kSigridRef = 0x13483", "TDM_TargetLock", "NotifyAnimationGraph(kTkDodgeEvent)", "BSTimer::GetSingleton", '"dummy_ref":{}'))
                        and "middle" in cq.COMBAT_KEYS["tdm_lock_on"]["button"] and wq.InputSender(1, foreground_pid=lambda: 1, send_scan=lambda *a: None, send_mouse=lambda *a: None, send_button=lambda n, u: None, sleep=lambda _s: None) is not None)
class M2PerfPauseMidswingTposeTests(unittest.TestCase):
    def combat(self, **fail):
        clock, paused, log, shots = Clock(), [False], [], []
        world = World(clock, **fail)
        orig = world.request
        world.request = lambda cmd, **kw: (log.append((cmd, paused[0])), orig(cmd, **kw))[1]
        @contextlib.contextmanager
        def pause():
            paused[0] = True
            try: yield
            finally: paused[0] = False
        cap = lambda l: (shots.append((l, paused[0], wq.qa_at_spot(world.s))), {"path": l + ".png"})[1]
        res = cq.run_combat(world, world, capture=cap, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep, perf_pause=pause)
        self._last_world = world
        return res, log, shots
    def test_perf_pause_scope_recenter_and_unique_midswing(self):
        res, log, shots = self.combat()
        mouses = list(self._last_world.mouses)
        cmds = [c for c, _ in log]
        self.assertEqual("PASS", res["status"], [(x["name"], x["reason"]) for x in res["groups"]])
        cleanup = len(cmds) - 1 - cmds[::-1].index("combat_killmove_restore")
        self.assertTrue(all(p for c, p in log[:cleanup] if c.startswith("face_")) and sum(c.startswith("face_") for c, _ in log[:cleanup]) >= 6 and all(p for l, p, _ in shots if l.startswith("combat-face-")))
        self.assertFalse(any(p for c, p in log if c in ("combat_engage", "combat_hp1", "combat_dodge", "combat_mount")) or any(p for l, p, _ in shots if not l.startswith(("combat-face-", "combat-midswing", "combat-shout"))))
        self.assertTrue(all(p for c, p in log if c == "yaw_step") and all(p for l, p, _ in shots if l.startswith(("combat-midswing", "combat-shout"))))  # C18: camera snap plus PrintWindow stay out of perf
        equips = {c for c, p in log if c.startswith("combat_weapon_") or c == "shout"}  # C14: weapon/shout setup asset loads are QA setup
        self.assertTrue(cq.COMBAT_BUDGET_S == 420 and equips == {"combat_weapon_1h", "combat_weapon_2h", "combat_weapon_unarmed", "shout"} and all(p for c, p in log if c in equips))
        setup = [p for c, p in log[:cleanup] if c in ("spot", "combat_horse", "combat_remove")] + [p for c, p in log[:cmds.index("combat_engage")] if c == "combat_spawn"]
        self.assertTrue(all(setup) and len(setup) >= 7 and {"combat-midswing", "combat-shout"} <= {l for l, p, _ in shots if p} and "combat-mounted" in {l for l, p, _ in shots if not p})
        cleanup_cmds = ("combat_killmove_restore", "face_end", "camera_unframe", "combat_remove", "combat_weapon_1h", "spot")
        self.assertEqual([(c, True) for c in cleanup_cmds], log[cleanup:])
        self.assertTrue(all(p for c, p in log if c in ("spot", "combat_horse", "combat_remove", "face_end")))
        recenter = cmds.index("spot", cmds.index("face_dummy"))
        self.assertTrue(recenter < cmds.index("camera_frame", recenter) < cmds.index("yaw_step") and cmds.count("spot") == 6)
        self.assertEqual([("combat-midswing", True), ("combat-midswing-2", True)], [(l, at) for l, _, at in shots if l.startswith("combat-midswing")])
        self.assertEqual(["combat-midswing.png", "combat-midswing-2.png"], [f["path"] for f in res["frames"] if f["label"] == "midswing"])
        res_p, log_p, _ = self.combat(power=True)
        cmds_p = [c for c, _ in log_p]
        self.assertEqual(([f"combat-midswing{'' if i == 1 else f'-{i}'}.png" for i in range(1, 7)], False), ([f["path"] for f in res_p["frames"] if f["label"] == "midswing"], any(c == "yaw_step" for c, _ in log_p[:cmds_p.index("combat_dodge")])))
        self.assertEqual({"midswing": ["a", "b"], "shout": "s", "mounted": "m"}, cq.tpose_frames([{"label": "midswing", "path": "a"}, {"label": "face-x", "path": "f"}, {"label": "shout", "path": "s"}, {"label": "midswing", "path": "b"}, {"label": "mounted", "path": "m"}, {"label": "killmove", "path": "k"}]))
        self.assertEqual({}, cq.tpose_frames(None))
        mounted_paths = ["combat-mounted.png", "combat-mounted-2.png", "combat-mounted-3.png"]
        self.assertEqual(mounted_paths, [f["path"] for f in res["frames"] if f["label"] == "mounted"])
        self.assertEqual(mounted_paths, cq.tpose_frames(res["frames"])["mounted"])
        self.assertTrue({"combat-mounted", "combat-mounted-2", "combat-mounted-3"} <= {l for l, p, _ in shots if not p} and mouses == [(900, 0), (900, 0)])
        res_m, _, _ = self.combat(mount=True)
        self.assertEqual(([], []), ([f for f in res_m["frames"] if f["label"] == "mounted"], self._last_world.mouses))
        v3 = {"normal": {"status": "PASS", "answer": {"choice": "normal"}}, "unclear": {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "unclear"}}, "t_pose": {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "t_pose"}}}
        self.assertEqual(("PASS", "FAIL", "UNVERIFIED"), (cq.judge_tpose(["unclear", "normal", "unclear"], lambda p, *a, **k: v3[p])["status"], cq.judge_tpose(["unclear", "t_pose", "normal"], lambda p, *a, **k: v3[p])["status"], cq.judge_tpose(["unclear", "unclear", "unclear"], lambda p, *a, **k: v3[p])["status"]))
    def test_perf_pause_heal_respawn_horse_retry_and_cleanup_error_safety(self):
        cleanup_cmds = ("combat_killmove_restore", "face_end", "camera_unframe", "combat_remove", "combat_weapon_1h", "spot")
        for flag in ("stuck", "lingering_kill"):
            res, log, _ = self.combat(**{flag: True})
            cmds = [c for c, _ in log]
            cleanup = len(cmds) - 1 - cmds[::-1].index("combat_killmove_restore")
            engage_idx = cmds.index("combat_engage")
            self.assertEqual("PASS", res["status"], flag)
            self.assertTrue(all(p for c, p in log if c in ("combat_remove", "spot", "combat_horse", "face_end")))
            self.assertTrue(all(p for i, (c, p) in enumerate(log) if c == "combat_spawn" and (i < engage_idx or log[i - 1][0] == "combat_remove")))
            self.assertTrue(any(cmds[i] == "combat_remove" and cmds[i + 1] == "combat_spawn" and log[i][1] and log[i + 1][1] for i in range(cleanup - 1)))
            self.assertTrue(any(c == "combat_heal" and not p for c, p in log) and not any(p for c, p in log if c in ("combat_heal", "combat_engage", "combat_hp1", "combat_dodge", "combat_mount")))
            self.assertEqual([(c, True) for c in cleanup_cmds], log[cleanup:])
        res_h, log_h, _ = self.combat(mount_first_refused=True)
        self.assertTrue(res_h["status"] == "PASS" and sum(c == "combat_horse" for c, _ in log_h) >= 2 and all(p for c, p in log_h if c in ("combat_horse", "combat_remove")))
        self.assertTrue(any(c == "combat_mount" for c, _ in log_h) and not any(p for c, p in log_h if c == "combat_mount"))
        for when in ("enter", "exit"):
            clock, paused, log = Clock(), [False], []
            box = {"last_row": False, "after_last": False, "tail_idx": None, "tripped": False}
            world = World(clock)
            orig = world.request
            def req(cmd, _orig=orig, _box=box, _log=log, _paused=paused, **kw):
                _log.append((cmd, _paused[0]))
                if cmd == "combat_remove" and any(c == "combat_mount" for c, _ in _log): _box["last_row"] = True  # mount_dismount is the last row
                return _orig(cmd, **kw)
            world.request = req
            class CleanupErrPause:
                def __enter__(self, _box=box, _paused=paused, _when=when):
                    if _box["after_last"] and _when == "enter" and not _box["tripped"]:
                        _box["tripped"] = True
                        raise RuntimeError("pause_enter_err")
                    _paused[0] = True
                def __exit__(self, *exc, _box=box, _paused=paused, _log=log, _when=when):
                    _paused[0] = False
                    if _box["after_last"] and _when == "exit" and not _box["tripped"]:
                        _box["tripped"] = True
                        raise RuntimeError("pause_exit_err")
                    if _box["last_row"] and not _box["after_last"]: _box["after_last"], _box["tail_idx"] = True, len(_log)
            res_e = cq.run_combat(world, world, capture=lambda l: {"path": l + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep, perf_pause=CleanupErrPause)
            self.assertTrue(box["tripped"] and res_e["status"] == "PASS" and list(res_e["cleanup"]) == list(cleanup_cmds) and all(v is True for v in res_e["cleanup"].values()))
            self.assertEqual([(c, when == "exit") for c in cleanup_cmds], log[box["tail_idx"]:])
    def test_judge_tpose_list_is_fail_closed(self):
        v = {"normal": {"status": "PASS", "answer": {"choice": "normal"}}, "unclear": {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "unclear"}},
             "t_pose": {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "t_pose"}}, "low": {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "normal"}},
             "low_tpose": {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "t_pose"}}}
        for paths, exp, judged in ((["normal"], "PASS", ["normal"]), (["unclear", "normal"], "PASS", ["unclear", "normal"]), (["t_pose", "normal"], "FAIL", ["t_pose"]),
                                   (["unclear", "unclear"], "UNVERIFIED", ["unclear", "unclear"]), (["low", "normal"], "PASS", ["low", "normal"]), (["low_tpose", "t_pose"], "FAIL", ["low_tpose", "t_pose"]),
                                   (["low", "unclear"], "UNVERIFIED", ["low", "unclear"]), (["unclear", "low"], "UNVERIFIED", ["unclear", "low"]), ("normal", "PASS", ["normal"]), ([], "UNVERIFIED", [])):
            seen = []
            out = cq.judge_tpose(paths, lambda p, *a, **k: (seen.append(p), v[p])[1])
            self.assertEqual((exp, judged), (out["status"], seen), paths)
        self.assertEqual("t_pose", cq.judge_tpose(["unclear", "t_pose", "normal"], lambda p, *a, **k: v[p])["answer"]["choice"])
    def test_mounted_player_never_gets_a_face_teleport(self):
        class Rider(World):
            def request(self, command, **kw):
                self.s["mounted"] = self.s["mounted"] or "dummy_removed_seen" in self.__dict__
                if command == "combat_remove": self.dummy_removed_seen = True
                return super().request(command, **kw)
        clock = Clock()
        world = Rider(clock)
        res = cq.run_combat(world, world, capture=lambda l: {"path": l + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
        for who in ("alvor", "sigrid"): self.assertEqual(("UNVERIFIED", "FACE_SKIPPED_MOUNTED", True), (rows(res)["face_" + who]["status"], rows(res)["face_" + who]["reason"], rows(res)["face_" + who]["elapsed_s"] < 1.0))
        self.assertTrue(not {"face_alvor", "face_sigrid"} & set(world.calls) and res["groups"][-1]["name"] == "mount_dismount")
    def test_native_dummy_and_face_contracts(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        cut = lambda a, b: cpp[cpp.index(a):cpp.index(b, cpp.index(a))]
        engage, face, end, quiet, spot = cut("bool EngageDummy(", "bool HealDummy("), cut("bool FrameFace(", "void EndFaceCamera("), cut("void EndFaceCamera(", "std::mutex perfMutex;"), cut('command == "combat_quiet"', "QA_COMBAT_ALREADY_QUIET"), cut('command == "spot"', 'command == "camera_frame"')
        for needle in ("dummy->RemoveFromFaction(bandits);", "dummy->AddToFaction(enemy, 0);", "kBanditFaction = 0x1BCC0, kPlayerEnemyFaction = 0x1DD0F", "aggressive ? 1.0f : 0.0f", "kAssistance, 0.0f", "kSpeedMult, 0.0f", "dummy->VisitFactions("): self.assertIn(needle, cpp)
        self.assertNotIn("dummyAiHeld = false", engage)
        self.assertTrue(face.count("subject->MoveTo(player);") == 1 and face.index("faceMovedFor != subject->GetFormID()") < face.index("subject->MoveTo(player);") and face.index("now <= kFaceKeepDistance") < face.index("SetPosition(") and "faceMovedFor = faceFramedFor = 0;" in end)
        self.assertIn("CombatAllowed(ui) && !player->IsOnMount() &&\n                 FrameFace(", cpp)
        self.assertTrue(quiet.index("if (!hostile) return;") < quiet.index("QA_COMBAT_CANDIDATE") and quiet.index("actor != ActorFromHandle(dummyHandle)") < quiet.index("kAggression, 0.0f") < quiet.index("actor->StopCombat();"))
        self.assertLess(spot.index("QA_SPOT_KEPT"), spot.index("player->SetPosition("))
    def test_face_detail_check_is_separate_and_report_only(self):
        seen = []
        out = cq.judge_face_detail(["a.png", "b.png"], lambda p, q, c, e, profile_dir=None: (seen.append((p, sorted(c), e)), {"status": "FAIL", "answer": {"choice": "hair"}})[1])
        self.assertEqual(([("a.png", ["eyes", "hair", "mouth", "ok", "unclear"], "ok")], "FAIL", True, ["match", "dark", "unclear"]), (seen, out["status"], out["report_only"], list(cq.FACE_CHOICES)))
        self.assertEqual([], wq.visual_blocking_defects({"combat_vision": {"facedetail-alvor": out, "facedetail-sigrid": out}}))
        run_src = inspect.getsource(wq._run)
        self.assertLess(run_src.rindex("owned_game.close()"), run_src.rindex("_try_or(settle_vision"))  # the game is closed before the last verdicts are awaited
        self.assertNotIn("\n        settle_vision()\n", run_src)
    def test_run_wiring_pause_reentrant_and_ce2_order(self):
        run_src = inspect.getsource(wq._run)
        stop_idx = run_src.rindex('perf_request("perf_stop")')
        self.assertTrue(run_src.index("def pause_perf(") < stop_idx < run_src.index("run_vista_perf(", stop_idx) < run_src.index('vision_jobs["submit"]()', stop_idx))
        self.assertTrue(all(n in run_src for n in ("capture=combat_cap", "perf_pause=pause_perf", "with pause_perf(): return ui_cap(label)", 'combat_qa.tpose_frames(combat_res.get("frames"))', "DesktopLeaseError, ForegroundLost")))
        node = next(n for n in ast.walk(ast.parse(textwrap.dedent(run_src))) if isinstance(n, ast.FunctionDef) and n.name == "pause_perf")
        body = textwrap.indent(textwrap.dedent("\n".join(textwrap.dedent(run_src).splitlines()[node.decorator_list[0].lineno - 1:node.end_lineno])), "    ")
        drains = []
        scope = {"contextlib": contextlib, "PERF_RESUME_SETTLE_S": 0.12, "time": mock.Mock(sleep=drains.append)}
        exec("def make(perf_request, perf_running):\n" + body + "\n    return pause_perf, lambda: perf_running\n", scope)
        for running, exp in ((True, ["perf_stop", "perf_start"]), (False, [])):
            sent = []
            pause, now = scope["make"](sent.append, running)
            with pause():
                with pause(): self.assertFalse(now())
            self.assertEqual((exp, running), (sent, now()))
        self.assertEqual([], drains)  # the native sampler drops the first 0.4 s after a resume
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertTrue("kPerfResumeSettleMs = 400;" in cpp and "SteadyMs() >= perfDiscardUntilMs.load()" in cpp and cpp.index("perfDiscardUntilMs.store(") < cpp.index("perfActive.store(true);"))
        pause_stop_err, now_stop = scope["make"](lambda cmd: (_ for _ in ()).throw(RuntimeError("stop_err")), True)
        with self.assertRaisesRegex(RuntimeError, "stop_err"):
            with pause_stop_err(): pass
        self.assertTrue(now_stop())
        pause_both, now_both = scope["make"](lambda cmd: (_ for _ in ()).throw(RuntimeError("start_err")) if cmd == "perf_start" else None, True)
        with self.assertRaisesRegex(RuntimeError, "body_fatal"):
            with pause_both(): raise RuntimeError("body_fatal")
        self.assertTrue(now_both())
        pause_start_err, now_start = scope["make"](lambda cmd: (_ for _ in ()).throw(RuntimeError("start_err")) if cmd == "perf_start" else None, True)
        with self.assertRaisesRegex(RuntimeError, "start_err"):
            with pause_start_err(): pass
        self.assertTrue(now_start())
    def test_hold_dummy_spawn_paused_and_unarmed_retry(self):
        for flag in ({}, {"drift": True}):
            res, log, _ = self.combat(**flag)
            cmds = [c for c, _ in log]
            engage_idx = cmds.index("combat_engage")
            self.assertEqual("PASS", res["status"])
            self.assertTrue(any(c == "combat_spawn" for c, _ in log[engage_idx:]))
            self.assertTrue(all(p for c, p in log if c == "combat_spawn"))
            self.assertFalse(any(p for c, p in log if c == "combat_engage"))
        res_once, _, _ = run(drop_unarmed_once=True)
        u_once = rows(res_once)["unarmed"]
        self.assertEqual(("PASS", "PASS", [0, 2], True), (res_once["status"], u_once["status"], u_once["attack_states"], u_once["attack_event_seen"]))
        self.assertGreater(u_once["attack_events"][1], u_once["attack_events"][0])
        res_all, _, _ = run(drop_unarmed_all=True)
        u_all = rows(res_all)["unarmed"]
        self.assertEqual(("UNVERIFIED", "FAIL", "UNARMED_NO_ATTACK_STATE", [0, 0, 0], False),
                         (res_all["status"], u_all["status"], u_all["reason"], u_all["attack_states"], u_all["attack_event_seen"]))
    def test_shout_waits_dodge_recenters_forced_and_captures_two_angles(self):
        clock, paused, trace = Clock(), [False], []
        world = World(clock, dodge_drift=True)
        orig = world.request
        def req(cmd, **kw):
            reply = orig(cmd, **kw)
            trace.append((cmd, paused[0], reply.get("pos_x"), reply.get("tk_dodging")))
            return reply
        world.request = req
        @contextlib.contextmanager
        def pause():
            paused[0] = True
            try: yield
            finally: paused[0] = False
        cap = lambda l: (trace.append((l, paused[0], world.s["pos_x"], world.s["tk_dodging"])), {"path": l + ".png"})[1]
        res = cq.run_combat(world, world, capture=cap, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep, perf_pause=pause)
        self.assertEqual("PASS", res["status"])
        dodge_idx = next(i for i, e in enumerate(trace) if e[0] == "combat_dodge")
        tail = trace[dodge_idx:]
        clear_idx = next(i for i, e in enumerate(tail) if e[0] == "state" and e[3] is False)
        spot_idx = next(i for i, e in enumerate(tail) if e[0] == "spot")
        cam_idx = next(i for i, e in enumerate(tail) if e[0] == "camera_frame")
        s1_idx = next(i for i, e in enumerate(tail) if e[0] == "combat-shout")
        yaw_idx = next(i for i, e in enumerate(tail) if e[0] == "yaw_step")
        s2_idx = next(i for i, e in enumerate(tail) if e[0] == "combat-shout-2")
        self.assertLess(tail[0][2], wq.QA_SPOT["x"])
        self.assertTrue(tail[0][3] is True and clear_idx < spot_idx < cam_idx < s1_idx < yaw_idx < s2_idx)
        self.assertTrue(tail[spot_idx][1] is True and tail[cam_idx][1] is False and all(tail[i][1] is True for i in (s1_idx, yaw_idx, s2_idx)))
        self.assertTrue(tail[s1_idx][1:] == (True, wq.QA_SPOT["x"], False) and tail[s2_idx][1:] == (True, wq.QA_SPOT["x"], False))
        self.assertEqual(["combat-shout.png", "combat-shout-2.png"], cq.tpose_frames(res["frames"])["shout"])
        clock2, log2 = Clock(), []
        w2 = World(clock2)
        orig2 = w2.request
        w2.request = lambda cmd, **kw: (log2.append(cmd), orig2(cmd, **kw))[1]
        res2 = cq.run_combat(w2, w2, capture=lambda l: {} if l == "combat-shout" else {"path": l + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock2.monotonic, sleep=clock2.sleep)
        self.assertNotIn("shout", cq.tpose_frames(res2["frames"]))
        self.assertNotIn("yaw_step", log2[log2.index("combat_dodge"):])
    def test_light_attack_recenters_equips_before_engage_and_steps_on_retry(self):
        res, world, _ = run(face_dummy_small_drift=True, sheathed=True)
        self.assertEqual("PASS", rows(res)["light_attack"]["status"])
        self.assertEqual(wq.QA_SPOT["x"] + 90.0, world.face_dummy_end_x)
        self.assertLess(abs(world.face_dummy_end_x - wq.QA_SPOT["x"]), wq.QA_SPOT_XY_TOLERANCE)
        after_face = world.events.index(("cmd", "face_end"))
        spot_i = world.events.index(("cmd", "spot"), after_face)
        eq_i = world.events.index(("cmd", "combat_weapon_1h"), after_face)
        draw_i = world.events.index(("key", "R", 80), after_face)
        eng_i = world.events.index(("cmd", "combat_engage"), after_face)
        self.assertTrue(after_face < spot_i < eq_i < draw_i < eng_i)
        self.assertFalse(any(k == "W" for k, _ in world.keys))
        res_once, w_once, _ = run(light_once=True)
        r_once = rows(res_once)["light_attack"]
        self.assertEqual(("PASS", "PASS", 2), (res_once["status"], r_once["status"], len(r_once["attack_states"])))
        self.assertEqual([("W", 100)], [k for k in w_once.keys if k[0] == "W"])
        sw1 = w_once.events.index(("button", "left", 300))
        w1 = w_once.events.index(("key", "W", 100), sw1)
        sw2 = w_once.events.index(("button", "left", 300), w1)
        post_spot = w_once.events.index(("cmd", "spot"), sw2)
        post_cam = w_once.events.index(("cmd", "camera_frame"), post_spot)
        pa = w_once.events.index(("button", "left", 1400), post_cam)
        self.assertTrue(sw1 < w1 < sw2 < post_spot < post_cam < pa)
        res_fail, w_fail, _ = run(light=True)
        r_fail = rows(res_fail)["light_attack"]
        self.assertEqual(("UNVERIFIED", "FAIL", "LIGHT_ATTACK_NO_HEALTH_DROP", 12),  # 4 swings, then two recentred retries of 4
                         (res_fail["status"], r_fail["status"], r_fail["reason"], len(r_fail["attack_states"])))
        self.assertEqual([("W", 100), ("W", 140), ("W", 180)] * 3, [k for k in w_fail.keys if k[0] == "W"])
        self.assertEqual("PASS", rows(res_fail)["power_attack"]["status"])
        w3 = w_fail.events.index(("key", "W", 180))
        last_sw = w_fail.events.index(("button", "left", 300), w3)
        fail_spot = w_fail.events.index(("cmd", "spot"), last_sw)
        fail_cam = w_fail.events.index(("cmd", "camera_frame"), fail_spot)
        fail_pa = w_fail.events.index(("button", "left", 1400), fail_cam)
        self.assertTrue(w3 < last_sw < fail_spot < fail_cam < fail_pa)
    def test_light_and_power_attack_pass_after_recentred_retry(self):
        for flag, name, swing, misses in (("light_retry", "light_attack", ("button", "left", 300), 4), ("power_retry", "power_attack", ("button", "left", 1400), 3)):
            res, w, _ = run(**{flag: True})
            self.assertEqual(("PASS", "PASS"), (res["status"], rows(res)[name]["status"]), flag)
            start = w.events.index(("cmd", "combat_weapon_1h"))
            hits = [i for i, e in enumerate(w.events) if e == swing and i > start]
            between = w.events[hits[misses - 1]:hits[misses]]  # attempt 0 missed every swing; attempt 1 lands on its first
            self.assertTrue(all(c in between for c in (("cmd", "spot"), ("cmd", "combat_engage"), ("cmd", "combat_spawn"))), flag)
        self.assertEqual([f"combat-midswing{'' if i == 1 else f'-{i}'}.png" for i in range(1, 6)], [f["path"] for f in res["frames"] if f["label"] == "midswing"])  # 3 misses, the hit, the extra angle
        self.assertIn(("cmd", "yaw_step"), w.events[hits[misses]:])

class C16DrawRetryAndDwmThrottleTests(unittest.TestCase):
    def light_taps(self, world):
        start = world.events.index(("cmd", "combat_weapon_1h"), world.events.index(("cmd", "face_end")))
        tail = world.events[start:]
        end = next((i for i, e in enumerate(tail) if e in (("cmd", "combat_engage"), ("button", "left", 1400))), len(tail))
        return tail[:end].count(("key", "R", 80))
    def test_ensure_drawn_retries_dropped_r_and_fails_closed(self):
        for flags, taps in (({}, 0), ({"sheathed": True}, 1), ({"sheathed": True, "drop_draw_twice": True}, 3)):
            res, world, _ = run(**flags)
            self.assertEqual(("PASS", "PASS", taps), (res["status"], rows(res)["light_attack"]["status"], self.light_taps(world)), flags)
        res, world, _ = run(sheathed=True, drop_draw_all=True)
        row = rows(res)["light_attack"]
        self.assertEqual(("UNVERIFIED", "UNVERIFIED", 3), (res["status"], row["status"], self.light_taps(world)))
        self.assertIn("WEAPON_NOT_DRAWN", row["reason"])
        res, world, _ = run(late_auto_draw=True)  # an R tap before the late auto-draw lands would cancel it
        self.assertEqual(("PASS", 0), (rows(res)["light_attack"]["status"], self.light_taps(world)))
        for flags in ({"combat": True}, {"combat_sticky": True}, {"aggro": True}):  # Run 10: native draw after 3 dropped R taps, quieting combat first
            res, world, _ = run(sheathed=True, drop_draw_all=True, **flags)
            self.assertEqual(("PASS", 3, True), (rows(res)["light_attack"]["status"], self.light_taps(world), "draw" in world.calls), flags)
        self.assertLess(world.calls.index("combat_quiet", world.calls.index("combat_weapon_1h")), world.calls.index("draw"))
        for flags in ({"combat": True, "draw_refused": True}, {"combat": True, "combat_stuck": True}):
            res, world, _ = run(sheathed=True, drop_draw_all=True, **flags)
            self.assertIn("WEAPON_NOT_DRAWN", rows(res)["light_attack"]["reason"], flags)
            self.assertEqual("combat_stuck" not in flags, "draw" in world.calls, flags)
    def test_shield_flushes_through_2h_and_roadside_horse_walks_clear(self):
        res, log, _ = M2PerfPauseMidswingTposeTests.combat(self, shield=True)
        cmds, w = [c for c, _ in log], self._last_world
        self.assertEqual(("PASS", "PASS"), (res["status"], rows(res)["light_attack"]["status"]))
        two, one = cmds.index("combat_weapon_2h"), cmds.index("combat_weapon_1h")
        self.assertTrue(two < one < cmds.index("combat_engage") and log[two][1] and log[one][1])
        self.assertEqual(["combat_weapon_2h"], [c for c in cmds[:one] if c.startswith("combat_weapon_")])
        self.assertIn("WEAPON_EQUIP_UNVERIFIED", rows(run(shield=True, **{"2h": True})[0])["light_attack"]["reason"])  # unverified BothHands flush fails closed
        res, w, _ = run(roadside=True)
        ev, row = w.events, rows(res)["mount_dismount"]
        self.assertEqual(("PASS", "MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED", False), (row["status"], row["reason"], w.s["horse_present"]))
        horse = ev.index(("cmd", "combat_horse"))
        self.assertTrue(ev.index(("cmd", "combat_quiet"), ev.index(("cmd", "combat_remove"))) < ev.index(("key", "R", 80), ev.index(("cmd", "combat_remove"))) < horse)
        self.assertTrue(ev.index(("cmd", "combat_mount")) < ev.index(("sit",)) < ev.index(("mouse", 900, 0)))
        self.assertEqual([("E", 120), ("W", 750), ("E", 360)], [k for k in w.keys[w.keys.index(("E", 120)):] if k[0] in "EWS"])
        self.assertEqual([(900, 0), (900, 0)], w.mouses)
        res, w, _ = run(slow_dismount=True)  # late dismount must not re-tap E and re-mount
        self.assertEqual(("PASS", [("E", 120)]), (rows(res)["mount_dismount"]["status"], [k for k in w.keys[w.keys.index(("E", 120)):] if k[0] in "EWS"]))
    def test_unarmed_wedged_draw_recovers_via_1h_cycle_and_fails_closed(self):
        for permanent in (False, True):
            clock = Clock()
            world = World(clock)
            orig_req, orig_key, wedged = world.request, world.key, [False]
            def req(cmd, **kw):
                if cmd == "combat_weapon_unarmed":
                    wedged[0] = permanent or (world.calls.count("combat_weapon_unarmed") == 0)
                    world.s["weapon_drawn"] = False if wedged[0] else True
                elif cmd == "combat_weapon_1h": wedged[0] = False
                out = orig_req(cmd, **kw)
                if wedged[0]: out["weapon_drawn"] = world.s["weapon_drawn"] = False
                return out
            def key(*a, **kw):
                orig_key(*a, **kw)
                if wedged[0]: world.s["weapon_drawn"] = False
            world.request, world.key = req, key
            res = cq.run_combat(world, world, lambda name: {"path": f"{name}.png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
            u = rows(res)["unarmed"]
            if not permanent: self.assertEqual(("PASS", "PASS", True, True, 2), (res["status"], u["status"], u["right_empty"], u["weapon_drawn"], world.calls.count("combat_weapon_unarmed")))
            else: self.assertEqual(("UNVERIFIED", "UNVERIFIED", "RuntimeError:WEAPON_NOT_DRAWN"), (res["status"], u["status"], u["reason"]))
        res, w, _ = run(roadside=True, dismount=True)
        self.assertEqual(("FAIL", "DISMOUNT_NOT_OBSERVED"), (rows(res)["mount_dismount"]["status"], rows(res)["mount_dismount"]["reason"]))
        self.assertEqual([("E", 120), ("W", 750), ("E", 360), ("S", 750), ("E", 360), ("W", 850), ("E", 360), ("Space", 150), ("W", 750), ("E", 360), ("E", 360)], [k for k in w.keys if k[0] in ("E", "W", "S", "Space")][-11:])
    def test_dwm_flush_hz_discards_warmup_and_fails_to_none(self):
        def probe(steps, hresults=(), **kw):
            clock, left, codes = Clock(), list(steps), list(hresults)
            def flush():
                clock.sleep(left.pop(0))
                return codes.pop(0) if codes else 0
            return wq.dwm_flush_hz(dwm=mock.Mock(DwmFlush=flush), clock=clock.monotonic, **kw)
        self.assertEqual(240.0, probe([0.001] + [1 / 240] * 5))
        self.assertEqual(32.22, probe([0.03] + [1 / 32.22] * 5))
        self.assertIsNone(probe([0.001] * 6, [-2144980991]))  # composition disabled, at warmup and mid-sample
        self.assertIsNone(probe([0.001] * 6, [0, 0, -2144980991]))
        self.assertIsNone(probe([0.0] * 6))
        self.assertIsNone(wq.dwm_flush_hz(dwm=mock.Mock(DwmFlush=mock.Mock(side_effect=OSError))))
        self.assertIsNone(wq.dwm_flush_hz(dwm=object()))
        flush = mock.Mock(return_value=0)
        for bad in (0, True, 1.5, "5"): self.assertEqual((None, 0), (wq.dwm_flush_hz(samples=bad, dwm=mock.Mock(DwmFlush=flush)), flush.call_count))
    def prepare(self, *hz, refresh=240, combat=(32.22,), med=32.22, p1=31.5, max_ms=34.0, stop=False, budget_s=10 ** 6, mouse_error=None):
        self.cmds, self.waits, self.evidence, readings = [], [], {}, list(hz)
        self.sender, self.budget = mock.Mock(), wq.NativeSessionBudget(budget_s, clock=lambda: 0.0)
        self.sender.mouse.side_effect = mouse_error
        self.dwm = mock.Mock(side_effect=lambda: readings.pop(0) if len(readings) > 1 else readings[0])
        def request(cmd):
            self.cmds.append(cmd)
            return dict(ok=True, perf_frames=9000, perf_seconds=280.0, perf_median_fps=med, perf_p1_low_fps=p1, perf_avg_fps=med, perf_max_frame_ms=max_ms)
        out = wq.prepare_walk_perf(refresh, list(combat), perf_request=request, sender=self.sender, wait=lambda s: (self.waits.append(s), stop)[1], budget=self.budget, evidence=self.evidence, dwm_fn=self.dwm)
        self.assertEqual([], self.budget.skipped)
        return out
    def test_prepare_walk_perf_wakes_dwm_and_resets_capped_frames(self):
        self.assertIs(False, self.prepare(32.22, 32.22, 240.0))
        self.sender.mouse.assert_called_once_with(0, 0, steps=1)
        self.assertEqual(([2.0, 2.0], ["perf_sample", "perf_reset"]), (self.waits, self.cmds))
        self.assertEqual({"refresh_hz": 240, "combat_hz": [32.22], "before_hz": 32.22, "after_hz": 240.0, "waited_s": 4.0}, self.evidence["dwm_vblank_recovery"])
        self.assertEqual({"combat_median_fps": 32.22, "combat_p1_low_fps": 31.5, "combat_max_frame_ms": 34.0, "dwm_hz": 240.0}, self.evidence["perf_reset_after_dwm_throttle"])
        self.assertIs(False, self.prepare(240.0))  # already awake again: no nudge, the capped combat frames still go
        self.assertEqual(([], 0, ["perf_sample", "perf_reset"]), (self.waits, self.sender.mouse.call_count, self.cmds))
        self.assertIs(False, self.prepare(32.22, 240.0, mouse_error=wq.ForegroundLost("lost")))
        self.assertIn("perf_reset", self.cmds)
    def test_prepare_walk_perf_never_masks_real_slowdowns(self):
        for refresh in (True, 60, None, float("nan"), "240"):
            self.assertIs(False, self.prepare(32.22, refresh=refresh))
            self.assertEqual((0, [], {}), (self.dwm.call_count, self.cmds, self.evidence), refresh)
        self.assertIs(False, self.prepare(240.0, combat=(240.0,), med=38.0, p1=35.0, max_ms=42.0))
        self.assertEqual(([], {}), (self.cmds, self.evidence))
        for flags in ({"max_ms": 120.0}, {"p1": 18.0}, {"med": 95.0, "p1": 90.0}, {"med": 0.0, "p1": 0.0}, {"p1": float("nan")}):
            self.assertIs(False, self.prepare(240.0, **flags))
            self.assertEqual((["perf_sample"], {}), (self.cmds, self.evidence), flags)
        self.assertIs(True, self.prepare(32.22, 240.0, stop=True))
        self.assertEqual(([2.0], []), (self.waits, self.cmds))
        self.assertIs(False, self.prepare(32.22, budget_s=60.0))
        self.assertEqual(([], []), (self.waits, self.cmds))
        self.assertIs(False, self.prepare(32.22))  # never wakes: bounded wait, frames kept, the FPS floor still fails
        self.assertEqual((30.0, []), (sum(self.waits), self.cmds))
        self.assertIs(False, self.prepare(32.22, None))
        self.assertEqual(([2.0], []), (self.waits, self.cmds))
    def test_dwm_probe_wiring_order(self):
        src = inspect.getsource(wq._run)
        walk = src.index('mark("walk_start")')
        self.assertTrue(walk < src.index("if prepare_walk_perf(", walk) < src.index('perf_request("perf_start")', walk) < src.index("walk = walk_phase(", walk))
        combat = src[src.index('mark("combat_start")'):src.index('evidence["world_run_s_at_combat_end"]')]
        probe = "if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())"
        self.assertTrue(combat.count(probe) == 2 and combat.index(probe) < combat.index('perf_request("perf_start")') and combat.rindex('perf_request("perf_stop")') < combat.rindex(probe))
    def test_go_holds_display_awake_only_when_live(self):
        for flags, held in (([], True), (["--dry-run"], False)):
            log = []
            @contextlib.contextmanager
            def awake(_log=log):
                _log.append("awake")
                try: yield True
                finally: _log.append("released")
            with mock.patch.object(st, "display_awake", awake), mock.patch.object(modops, "run_go", side_effect=lambda args, _log=log: _log.append("go") or 7):
                self.assertEqual(7, modops.main(["go", "--profile", "Smoke", *flags]))
            self.assertEqual(["awake", "go", "released"] if held else ["go"], log)
