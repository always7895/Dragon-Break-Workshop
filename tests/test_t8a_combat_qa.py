"""T8a: combat group, face close-ups, perf gate and Face Discoloration Fix check, all with a faked native reply."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import modops_combat_qa as cq  # noqa: E402
import modops_worldqa as wq  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


class World:
    """A tiny native world: replies carry every field the group reads; flags inject failures."""
    late_s = 2.1   # late_dead: seconds from the swing to the death read

    def __init__(self, clock, **fail):
        self.clock, self.fail, self.calls = clock, set(fail), []
        self.s = dict(ok=True, ready=True, protected=True, menu_blocked=False, staggered=False, attack_state=0,
                      weapon_drawn=True, ready_weapon_input_enabled=True, third_person=True, first_person=False,
                      pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"], pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"],
                      stamina_current=100.0, shout_equipped=False, dummy_present=False, dummy_loaded=False,
                      dummy_dead=False, dummy_health=100.0, dummy_distance=140.0, dummy_staggered=False,
                      dummy_ragdoll=False, dummy_stagger_latched=False, dummy_stagger_events=0,
                      dummy_ai_held=False, dummy_ref=0, horse_present=False, horse_loaded=False, mounted=False,
                      tdm_lock_known=True, tdm_target_lock=False, tk_dodging=False, tk_dodge_events=0,
                      dodge_notify=-1, last_graph_event="", shout_recovery=0.0, right_weapon_type=1,
                      right_is_sword=True, right_empty=False, face_loaded=False, face_distance=0.0,
                      face_camera=False, perf_frames=0)
        if "rehold_cancels" in self.fail:
            self.fail.add("dies_on_release")
        self.last_input = None
        self.swing_distances = []   # the dummy distance at every attack button press
        self.dead_at = None   # late_dead: the killing blow registers after the swing window
        self.aimed = False   # an unheld (engaged) dummy circles: only a swing at a re-placed, held dummy can hit
        if "combat" in self.fail or "combat_sticky" in self.fail:
            self.s["in_combat"] = True
        if "lock_unknown" in self.fail:
            self.s["tdm_lock_known"] = False

    # native side -------------------------------------------------------------------------------
    def request(self, command, guard=None, timeout=6.0):
        s = self.s
        self.calls.append(command)
        self.clock.t += 0.05
        if getattr(self, "armed", False):
            if command == "combat_spawn":
                self.armed = False          # re-placed and re-frozen before the death was processed
            elif command == "state":
                s.update(dummy_dead=True, dummy_ragdoll=True)
                self.armed = False
        if self.dead_at is not None and self.clock.t >= self.dead_at:
            s["dummy_dead"] = True
            if "killmove" in self.fail:
                s.update(attack_state=0, third_person=True)
        elif self.dead_at is not None and "killmove" in self.fail:
            s.update(attack_state=1, third_person=False)   # the kill-move camera and animation
        ok = True
        if command == "spot":
            ok = "spot_refused" not in self.fail
            s.update(pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"], pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"])
            if "spot" in self.fail or ("spot_once" in self.fail and self.calls.count("spot") == 2):
                s["pos_x"] += 900   # spot_once: only the first return after an aimed row misses (L1 run 7)
        elif command == "combat_spawn":
            if "spawn" in self.fail:
                ok = False
            elif ("hold" in self.fail and s["dummy_present"]) or ("late_dead" in self.fail and s["dummy_dead"]) or ("killmove" in self.fail and self.dead_at is not None) or ("dies_on_release" in self.fail and s["dummy_dead"]):
                pass   # an engaged dummy is never re-placed or held again
            else:
                s.update(dummy_present=True, dummy_loaded=True, dummy_ai_held=True, dummy_dead=False,
                         dummy_distance=140.0, dummy_ref=0 if "noref" in self.fail else (s["dummy_ref"] or 0x0010AB12))
                self.aimed = True   # placed in reach in front of the player and frozen
        elif command == "combat_quiet":
            self.quiets = getattr(self, "quiets", 0) + 1
            if "combat_sticky" not in self.fail or self.quiets > 1:
                s["in_combat"] = False
        elif command == "shout":
            if s.get("in_combat"):
                ok = False      # L1 r28: the native shout is refused while the player is in combat
            else:
                s["shout_equipped"] = "shout_arm" not in self.fail
                ok = s["shout_equipped"]
        elif command == "combat_engage":
            if getattr(self, "pending_death", False):
                if "rehold_cancels" in self.fail:
                    self.armed = True       # dies on the next plain state read, not on a re-place
                else:
                    s.update(dummy_dead=True, dummy_ragdoll=True)   # the released AI plays the kill reaction
            s["dummy_ai_held"] = False
            self.aimed = False
        elif command == "combat_heal":
            if s["dummy_dead"] and "lingering_kill" in self.fail:
                ok = False      # L1 r28: heal refuses a dead dummy
            else:
                s.update(dummy_health=20.0 if "stuck" in self.fail else 100.0, dummy_stagger_latched=False,
                         dummy_staggered=False)
        elif command == "combat_hp1":
            if "newref" in self.fail:
                s["dummy_ref"] += 1     # another actor answers the hp1 (reference form id changed)
            if "drift" in self.fail:
                self.fail.discard("drift")
                s["dummy_distance"] = 232.0   # L1 run 10: the held dummy ended 232 units away, reach is 140
            if "hp1_never" in self.fail:
                s["dummy_health"] = 29.0      # healed back every time
            elif "hp1_once" in self.fail:
                self.fail.discard("hp1_once")   # the first hp1 does not stick (L1 run 5), the next does
            else:
                s["dummy_health"] = 1.0
        elif command == "combat_weapon_1h":
            s.update(right_weapon_type=1, right_is_sword=True, right_empty=False)
        elif command == "combat_weapon_2h":
            s.update(right_weapon_type=5 if "2h" not in self.fail else 1, right_is_sword=False, right_empty=False)
        elif command == "combat_weapon_unarmed":
            s.update(right_weapon_type=-1, right_is_sword=False, right_empty=True)
        elif command == "combat_dodge":
            s["dodge_notify"] = 0 if "dodge_refused" in self.fail else 1
            ok = s["dodge_notify"] == 1
            if "dodge_noanim" not in self.fail:
                s["tk_dodge_events"] += 1
            if "dodge_stamina" not in self.fail:
                s["stamina_current"] = 85.0
        elif command.startswith("face_") and command != "face_end":
            ok = "face" not in self.fail
            if "face_slip" in self.fail and command == "face_sigrid":   # the subject turns away once during the settle
                self.slips = getattr(self, "slips", 0) + 1
                ok = self.slips != 3
            s.update(face_loaded=ok, face_camera=ok, first_person=ok, third_person=not ok, face_distance=90.0)
            if command == "face_dummy":
                s["pos_x"] += 300   # the player is placed next to the circling dummy, off the QA spot
        elif command == "face_end":
            s.update(face_camera=False, first_person=False, third_person=True)
        elif command == "combat_remove":
            s.update(dummy_present=False, horse_present=False, dummy_ref=0)
            self.fresh = True
        elif command == "combat_horse":
            if not s["horse_present"]:
                self.horses = getattr(self, "horses", 0) + 1
            s.update(horse_present=True, horse_loaded="horse" not in self.fail)
        elif command == "combat_mount":
            refused = "mount_first_refused" in self.fail and getattr(self, "horses", 0) < 2
            s["mounted"] = "mount" not in self.fail and not refused and wq.qa_at_spot(s)   # the horse is placed ahead of the player
        reply = dict(s, ok=ok, command=command)
        if guard:
            guard()
        return reply

    # input side --------------------------------------------------------------------------------
    def guard(self):
        return None

    def key(self, name, ms=80, during=None):
        s = self.s
        if during:
            during()
        if name == "Z":
            aimed, self.aimed = self.aimed, False
            if "shout_cd" not in self.fail:
                s["shout_recovery"] = 15.0
            if "shout_stagger" not in self.fail and aimed:
                s["dummy_stagger_latched"] = True
        elif name == "E" and s["mounted"] and "dismount" not in self.fail:
            s["mounted"] = False

    def button(self, name, ms, during=None, first_ms=600):
        s = self.s
        if name == "middle":
            self.presses = getattr(self, "presses", 0) + 1
            if "lock" not in self.fail and not ("lock_second" in self.fail and self.presses == 1):
                s["tdm_target_lock"] = not s["tdm_target_lock"]
            return
        aimed, self.aimed = self.aimed, False
        if "stuck" in self.fail and s["dummy_health"] <= 1.0 and not getattr(self, "fresh", False):
            aimed = False    # L1 r32: the dummy that survived the kill-move takes no damage until it is replaced
        self.swing_distances.append(s["dummy_distance"])
        s["attack_state"] = 2 if "no_attack_state" not in self.fail and "events_only" not in self.fail else 0
        if "no_attack_state" not in self.fail:
            s["attack_events"] = s.get("attack_events", 0) + 1
        if during:
            during()
        s["attack_state"] = 0
        if ms >= 1000:
            if "power" not in self.fail and aimed:
                if "stagger_only" in self.fail:     # a stagger flag with no damage: must not pass
                    s["dummy_staggered"] = True
                else:                               # L1 run 8: the health drop is the landed evidence
                    s["dummy_health"] -= 12.0
                    if "lingering_kill" in self.fail:
                        s.update(dummy_health=-5.0, dummy_dead=True)   # L1 r28: the swing in flight kills it
        elif "light" not in self.fail and aimed:
            s["dummy_health"] = max(0.0, s["dummy_health"] - 8.0)
            if s["dummy_health"] <= 1.0 + (0.0 if "kill" not in self.fail else -1) and s["dummy_health"] < 1.5 \
                    and "kill" not in self.fail and "dies_on_release" not in self.fail:
                s["dummy_dead"] = True
            if s["dummy_health"] <= 0 and "kill" not in self.fail and "dies_on_release" not in self.fail:
                s["dummy_dead"] = True
        if aimed and s["dummy_health"] <= 1.0 and "kill" not in self.fail:
            if "dies_on_release" in self.fail:
                self.pending_death = True
            elif "killmove" in self.fail:
                self.dead_at = self.clock.t + 4.0
            elif "late_dead" in self.fail:
                self.dead_at = self.clock.t + self.late_s
            else:
                s["dummy_dead"] = True


def run(**fail):
    clock = Clock()
    world = World(clock, **fail)
    shots = []
    result = cq.run_combat(world, world, capture=lambda label: shots.append(label) or {"path": label + ".png"},
                           health_check=lambda: None, window_state=lambda: {"hung": False},
                           clock=clock.monotonic, sleep=clock.sleep)
    return result, world, shots


def rows(result):
    return {r["name"]: r for r in result["groups"]}


class CombatGroupTests(unittest.TestCase):
    def test_face_settles_and_retries_once_when_the_frame_slips(self):
        result, world, shots = run(face_slip=1)
        self.assertEqual("PASS", rows(result)["face_sigrid"]["status"])
        self.assertGreaterEqual(world.calls.count("face_sigrid"), 3 + 5)   # slip, then a full 2 s settle again
        self.assertEqual(1, shots.count("combat-face-sigrid"))
        self.assertEqual(cq.FACE_SHOTS, len([x for x in shots if x.startswith("combat-face-sigrid")]))

    def test_face_judge_takes_first_pass_of_several_frames(self):
        seen = []

        def judge(path, *_a, **_k):
            seen.append(path)
            return {"status": "PASS" if path == "b.png" else "FAIL"}
        self.assertEqual("PASS", cq.judge_face(["a.png", "b.png", "c.png"], judge)["status"])
        self.assertEqual(["a.png", "b.png"], seen)
        self.assertEqual("FAIL", cq.judge_face(["a.png", "c.png"], judge)["status"])
        self.assertEqual("PASS", cq.judge_face("b.png", judge)["status"])

    def test_all_rows_pass_and_world_is_cleaned(self):
        result, world, shots = run()
        r = rows(result)
        self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
        for name in ("spot", "dummy_spawn", "face_dummy", "shout_arm", "light_attack", "power_attack",
                     "tdm_lock_on", "tk_dodge", "shout_cast", "two_handed", "unarmed", "kill", "dummy_removed",
                     "mount_dismount", "face_alvor", "face_sigrid"):
            self.assertEqual("PASS", r[name]["status"], name)
        self.assertEqual(["dummy", "alvor", "sigrid"], [f["subject"] for f in result["faces"]])
        self.assertEqual({"midswing", "shout", "mounted"},
                         {f["label"] for f in result["frames"] if f["label"] in ("midswing", "shout", "mounted")})
        self.assertFalse(world.s["dummy_present"] or world.s["horse_present"])
        self.assertTrue(world.s["third_person"])
        self.assertEqual("combat_remove", [c for c in world.calls if c == "combat_remove"][-1])
        self.assertTrue(r["tk_dodge"]["stamina_dropped"])

    def test_failure_paths(self):
        cases = (("spot", "spot", "QA_SPOT_UNVERIFIED"), ("light", "light_attack", "LIGHT_ATTACK_NO_HEALTH_DROP"),
                 ("power", "power_attack", "POWER_ATTACK_NO_STAGGER"), ("lock", "tdm_lock_on", "TDM_LOCK_ON_NOT_OBSERVED"),
                 ("dodge_refused", "tk_dodge", "TK_DODGE_EVENT_REFUSED"),
                 ("dodge_noanim", "tk_dodge", "TK_DODGE_ANIMATION_NOT_OBSERVED"),
                 ("2h", "two_handed", None), ("no_attack_state", "two_handed", "TWO_HANDED_NO_ATTACK_STATE"),
                 ("kill", "kill", "DUMMY_NOT_DEAD"), ("mount", "mount_dismount", "MOUNT_NOT_OBSERVED"),
                 ("dismount", "mount_dismount", "DISMOUNT_NOT_OBSERVED"), ("face", "face_alvor", "FACE_NOT_FRAMED"),
                 ("shout_arm", "shout_arm", "SHOUT_NOT_EQUIPPED"))
        for flag, name, reason in cases:
            with self.subTest(flag):
                result, world, _ = run(**{flag: True})
                row = rows(result)[name]
                self.assertNotEqual("PASS", row["status"], row)
                if reason:
                    self.assertEqual(reason, row["reason"])
                # R22: report-only rows are recorded but never fail the group
                self.assertEqual("PASS" if name in cq.REPORT_ONLY_ROWS else "UNVERIFIED", result["status"])
                self.assertFalse(world.s["dummy_present"] or world.s["horse_present"])
                self.assertTrue(world.s["third_person"])

    def test_swings_hold_the_dummy_first_and_never_pass_without_a_hit(self):
        result, world, _ = run()
        row = rows(result)["light_attack"]
        self.assertEqual(("PASS", 140.0), (row["status"], row["dummy_distance"]))
        self.assertIn("combat_spawn", world.calls[world.calls.index("combat_engage"):])
        result, world, _ = run(hold=True)    # the dummy cannot be re-held: unverified, not a pass, no swing at air
        for name in ("light_attack", "power_attack", "kill"):
            row = rows(result)[name]
            self.assertEqual("UNVERIFIED", row["status"], name)
            self.assertIn("DUMMY_HOLD_UNVERIFIED", row["reason"], name)

    def test_contact_rows_never_move_the_player_and_mount_returns_to_the_spot(self):
        result, world, _ = run(hp1_once=True)
        self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
        self.assertEqual(2, world.calls.count("combat_hp1"))
        self.assertTrue(wq.qa_at_spot(world.s))
        # row, back before the horse, cleanup; no aim, no teleport after each swing (L1 runs 4-8)
        self.assertEqual(3, world.calls.count("spot"))

    def test_kill_asserts_the_same_actor_reference_and_passes_only_on_dead(self):
        result, world, _ = run()
        row = rows(result)["kill"]
        self.assertEqual(("PASS", "DUMMY_KILLED_SAME_ACTOR", 0x0010AB12), (row["status"], row["reason"], row["dummy_ref"]))
        row = rows(run(newref=True)[0])["kill"]      # a different reference id after the hp1: never a pass
        self.assertEqual(("FAIL", "DUMMY_ACTOR_CHANGED"), (row["status"], row["reason"]))
        row = rows(run(noref=True)[0])["kill"]       # an old DLL without the field proves nothing
        self.assertEqual(("UNVERIFIED", "DUMMY_REF_UNVERIFIED"), (row["status"], row["reason"]))

    def test_kill_places_the_dummy_again_when_it_drifted_out_of_reach(self):
        result, world, _ = run(drift=True)
        self.assertEqual("PASS", rows(result)["kill"]["status"], rows(result)["kill"])
        self.assertTrue(world.swing_distances)
        self.assertLessEqual(max(world.swing_distances), cq.DUMMY_MELEE_REACH)   # no swing at air
        self.assertEqual(1, [r for r in result["groups"] if r["name"] == "kill"].__len__())

    def test_kill_gives_five_real_swings_alternating_with_power_attacks(self):
        result, world, _ = run(kill=True)      # nothing ever kills it: the whole budget, then FAIL with evidence
        row = rows(result)["kill"]
        self.assertEqual(("FAIL", "DUMMY_NOT_DEAD", cq.KILL_SWINGS), (row["status"], row["reason"], row["swings"]))
        self.assertEqual([2], row["attack_states"])

    def test_kill_one_health_is_resent_three_times_then_unverified_and_the_run_is_not_a_pass(self):
        result, world, _ = run(hp1_never=True)
        row = rows(result)["kill"]
        self.assertEqual(("UNVERIFIED", "DUMMY_ONE_HEALTH_UNVERIFIED"), (row["status"], row["reason"]))
        self.assertEqual(3, world.calls.count("combat_hp1"))
        self.assertEqual("PASS", result["status"])    # R22: kill is report-only, recorded in rows
        self.assertTrue(rows(result)["kill"]["report_only"])
        self.assertEqual("UNVERIFIED", result["rows"]["kill"])    # every row is listed with its status
        self.assertEqual(16, len(result["rows"]))

    def test_power_attack_passes_on_a_health_drop_and_a_stagger_alone_never_passes(self):
        result, _, _ = run()
        row = rows(result)["power_attack"]
        self.assertEqual(("PASS", False), (row["status"], row["dummy_staggered"]))
        self.assertLess(row["health_after"], row["health_before"])
        row = rows(run(stagger_only=True)[0])["power_attack"]     # stagger flag, no damage: FAIL, still recorded
        self.assertEqual(("FAIL", "POWER_ATTACK_NO_STAGGER"), (row["status"], row["reason"]))
        self.assertTrue(row["dummy_staggered"])
        row = rows(run(power=True)[0])["power_attack"]
        self.assertEqual(("FAIL", "POWER_ATTACK_NO_STAGGER"), (row["status"], row["reason"]))

    def test_return_to_spot_is_placed_again_and_the_miss_is_recorded(self):
        result, world, _ = run(spot_once=True)
        self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
        self.assertEqual(1, len(result["spot_misses"]))
        self.assertEqual(wq.QA_SPOT["x"] + 900, result["spot_misses"][0]["pos_x"])

    def test_refused_spot_is_unverified_with_the_state_recorded(self):
        result, _, _ = run(spot_refused=True)
        row = rows(result)["spot"]
        self.assertEqual(("FAIL", "QA_SPOT_REFUSED"), (row["status"], row["reason"]))
        self.assertTrue(result["spot_misses"][0]["refused"])
        self.assertIn("in_combat", result["spot_misses"][0])

    def test_shout_row_passes_only_on_real_cast_evidence(self):
        result, _, _ = run()
        self.assertEqual("PASS", rows(result)["shout_cast"]["status"])
        for fail in ({"shout_cd": True}, {"shout_stagger": True}):   # one signal is enough
            self.assertEqual("PASS", rows(run(**fail)[0])["shout_cast"]["status"])
        result, _, _ = run(shout_cd=True, shout_stagger=True)       # no evidence of a cast
        row = rows(result)["shout_cast"]
        self.assertNotEqual("PASS", row["status"])
        self.assertEqual("SHOUT_NOT_CAST_NO_EVIDENCE", row["reason"])
        self.assertTrue(row["report_only"])
        self.assertEqual("PASS", rows(result)["shout_arm"]["status"])   # taught + equipped stays proven
        self.assertEqual("PASS", result["status"])                      # report-only: the group is not failed

    def test_shout_arm_quiets_a_lingering_combat_first_and_again_if_it_returns(self):
        for flag in ("combat", "combat_sticky"):
            with self.subTest(flag):
                result, world, _ = run(**{flag: True})
                self.assertEqual("PASS", rows(result)["shout_arm"]["status"], rows(result)["shout_arm"])
                self.assertEqual("PASS", rows(result)["shout_cast"]["status"])
                self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
                self.assertLess(world.calls.index("combat_quiet"), world.calls.index("shout"))

    def test_dead_dummy_after_the_power_row_is_replaced_not_a_cascade(self):
        result, world, _ = run(lingering_kill=True)
        self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
        self.assertEqual("PASS", rows(result)["tdm_lock_on"]["status"])
        self.assertGreaterEqual(world.calls.count("combat_remove"), 2)   # the replacement plus the dummy_removed row

    def test_dodge_movement_alone_is_not_a_dodge(self):
        result, world, _ = run(dodge_noanim=True)
        self.assertEqual("TK_DODGE_ANIMATION_NOT_OBSERVED", rows(result)["tk_dodge"]["reason"])

    def test_stamina_is_recorded_not_asserted_for_the_event_path(self):
        result, _, _ = run(dodge_stamina=True)
        row = rows(result)["tk_dodge"]
        self.assertEqual("PASS", row["status"])
        self.assertFalse(row["stamina_dropped"])

    def test_tdm_lock_is_retried_once_with_a_held_dummy(self):
        result, world, _ = run(lock_second=True)
        self.assertEqual("PASS", rows(result)["tdm_lock_on"]["status"], rows(result)["tdm_lock_on"])
        self.assertEqual(2, world.presses - 1)     # the second press locked, the third released

    def test_kill_registering_after_the_swing_window_is_not_a_hold_failure(self):
        for late in (2.1, 3.55):
            with self.subTest(late=late):
                World.late_s = late
                try:
                    result, world, _ = run(late_dead=True)
                finally:
                    World.late_s = 2.1
                row = rows(result)["kill"]
                self.assertEqual("PASS", row["status"], row)

    def test_kill_replaces_a_dummy_that_survived_the_kill_move_and_kills_it_by_damage(self):
        # run 32: health stayed 1 after the first swing and four more swings did nothing (66 s, DUMMY_NOT_DEAD)
        result, world, _ = run(stuck=True)
        row = rows(result)["kill"]
        self.assertEqual(("PASS", True), (row["status"], row["fresh_dummy"]), row)
        self.assertEqual(1, world.calls.count("combat_hp1"))        # no second hp1 swing at the stuck actor
        self.assertLess(row["swings"], cq.KILL_SWINGS)
        self.assertEqual("PASS", result["status"], [(x["name"], x["reason"]) for x in result["groups"]])
        row = rows(run()[0])["kill"]
        self.assertFalse(row["fresh_dummy"])                         # the normal kill-move path is unchanged

    def test_kill_move_is_waited_out_and_counts_as_one_swing(self):
        result, world, _ = run(killmove=True)
        row = rows(result)["kill"]
        self.assertEqual(("PASS", 1), (row["status"], row["swings"]), row)

    def test_mount_is_retried_with_a_new_horse_after_a_refusal(self):
        result, world, _ = run(mount_first_refused=True)
        row = rows(result)["mount_dismount"]
        self.assertEqual("PASS", row["status"], row)
        self.assertEqual(2, world.horses)

    def test_two_handed_and_unarmed_accept_a_graph_event_when_the_attack_state_stays_zero(self):
        result, _, _ = run(events_only=True)
        for name in ("two_handed", "unarmed"):
            row = rows(result)[name]
            self.assertEqual("PASS", row["status"], row)
            self.assertTrue(row["attack_event_seen"])
            self.assertEqual(0, row["attack_states"][0])

    def test_kill_move_on_a_held_dummy_that_dies_when_released_is_a_kill(self):
        result, _, _ = run(dies_on_release=True)
        row = rows(result)["kill"]
        self.assertEqual("PASS", row["status"], row)
        self.assertTrue(row["dummy_dead"])

    def test_dummy_is_released_and_watched_not_re_placed_after_the_kill_move(self):
        result, world, _ = run(rehold_cancels=True)
        row = rows(result)["kill"]
        self.assertEqual("PASS", row["status"], row)
        self.assertEqual(1, row["swings"])

    def test_tdm_signal_unreadable_is_unverified(self):
        result, _, _ = run(lock_unknown=True)
        self.assertEqual("TDM_GRAPH_VARIABLE_UNREADABLE", rows(result)["tdm_lock_on"]["reason"])

    def test_spawn_failure_skips_dummy_rows(self):
        result, _, _ = run(spawn=True)
        r = rows(result)
        self.assertEqual("DUMMY_NOT_READY", r["dummy_spawn"]["reason"])
        self.assertEqual("SKIPPED_NO_DUMMY", r["light_attack"]["reason"].split(":")[-1])

    def test_horse_not_loaded_is_unverified(self):
        result, _, _ = run(horse=True)
        self.assertEqual("HORSE_NOT_LOADED", rows(result)["mount_dismount"]["reason"])

    def test_budget_exhaustion_is_reported(self):
        clock = Clock()
        world = World(clock)
        result = cq.run_combat(world, world, capture=lambda l: {"path": l}, health_check=lambda: None,
                               window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep,
                               budget_s=0.2)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertTrue(any(r["reason"] == "COMBAT_ACTION_BUDGET" for r in result["groups"]))

    def test_lost_protection_is_unverified(self):
        clock = Clock()
        world = World(clock)
        world.s["protected"] = False
        result = cq.run_combat(world, world, capture=lambda l: {"path": l}, health_check=lambda: None,
                               window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
        self.assertIn("QA_PROTECTION_LOST", rows(result)["spot"]["reason"])
        self.assertEqual(1, len(result["groups"]))   # fatal: no later row runs

    def test_fatal_error_on_a_report_only_row_is_not_report_only_and_stops_the_run(self):
        clock = Clock()
        world = World(clock)
        request = world.request

        def lose_protection(command, **kw):
            if command == "combat_hp1":   # the report-only kill row
                world.s["protected"] = False
            return request(command, **kw)
        world.request = lose_protection
        result = cq.run_combat(world, world, capture=lambda l: {"path": l}, health_check=lambda: None,
                               window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
        kill = rows(result)["kill"]
        self.assertNotIn("report_only", kill)
        self.assertIn("QA_PROTECTION_LOST", kill["reason"])
        self.assertEqual("kill", result["groups"][-1]["name"])
        self.assertEqual("UNVERIFIED", result["status"])


class PerfAndGateTests(unittest.TestCase):
    def monitor(self, base, peak):
        m = cq.VramMonitor(query=lambda: None)
        m.baseline_mib, m.peak_mib, m.samples = base, peak, 3
        return m

    def frames(self, **kw):
        d = dict(frames=9000, seconds=95.0, median_fps=120.0, p1_low_fps=80.0, avg_fps=118.0, max_frame_ms=30.0)
        d.update(kw)
        return d

    def test_native_perf_parses_reply(self):
        reply = dict(ok=True, perf_frames=10, perf_seconds=1.0, perf_median_fps=100.0, perf_p1_low_fps=70.0,
                     perf_avg_fps=99.0, perf_max_frame_ms=20.0)
        self.assertEqual(100.0, cq.native_perf(reply)["median_fps"])
        self.assertIsNone(cq.native_perf(dict(reply, perf_frames=None)))
        self.assertIsNone(cq.native_perf(dict(reply, ok=False)))
        self.assertIsNone(cq.native_perf(None))

    def test_gates(self):
        m = self.monitor(2000, 20000)
        self.assertEqual("PASS", cq.evaluate_perf(self.frames(), m)["status"])
        r = cq.evaluate_perf(self.frames(median_fps=89.9), m)
        self.assertEqual(("FAIL", "PERF_MEDIAN_FPS_BELOW_90"), (r["status"], r["reason"]))
        r = cq.evaluate_perf(self.frames(p1_low_fps=59.0), m)
        self.assertEqual("PERF_P1_LOW_FPS_BELOW_60", r["reason"])
        r = cq.evaluate_perf(self.frames(), self.monitor(2000, 2000 + 27 * 1024))
        self.assertEqual(("FAIL", "PERF_VRAM_DELTA_ABOVE_27GB"), (r["status"], r["reason"]))
        self.assertEqual("PASS", cq.evaluate_perf(self.frames(), self.monitor(2000, 2000 + 27 * 1024 - 1))["status"])

    def test_frame_generation_selects_the_rendered_frame_floors(self):
        m = self.monitor(2000, 20000)
        slow = self.frames(median_fps=70.0, p1_low_fps=50.0)   # rendered 70 / 50: FG passes, no FG fails
        r = cq.evaluate_perf(slow, m, frame_generation=True)
        self.assertEqual(("PASS", (60.0, 45.0)), (r["status"], (r["gates"]["median_fps_min"], r["gates"]["p1_low_fps_min"])))
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_90", cq.evaluate_perf(slow, m, frame_generation=False)["reason"])
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_90", cq.evaluate_perf(slow, m)["reason"])   # unknown: strict
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_60",
                         cq.evaluate_perf(self.frames(median_fps=59.9), m, frame_generation=True)["reason"])
        self.assertEqual("PERF_P1_LOW_FPS_BELOW_45",
                         cq.evaluate_perf(self.frames(p1_low_fps=44.0), m, frame_generation=True)["reason"])

    def test_hitch_ceiling_fails_one_long_frame(self):
        m = self.monitor(2000, 20000)
        self.assertEqual("PASS", cq.evaluate_perf(self.frames(max_frame_ms=50.0), m)["status"])
        r = cq.evaluate_perf(self.frames(max_frame_ms=50.1), m)
        self.assertEqual(("FAIL", "PERF_HITCH_ABOVE_50MS"), (r["status"], r["reason"]))

    def test_vista_gate_and_merge(self):
        locked = {"ok": True, "vista_locked": True, "vista_weather": 1, "vista_hour": 12.0}
        frames = self.frames(seconds=24.0)
        r = cq.evaluate_vista_perf(frames, locked, frame_generation=False)
        self.assertEqual(("PASS", "PERF_VISTA_GATES_MET", 12.0), (r["status"], r["reason"], r["game_hour"]))
        self.assertEqual("PERF_VISTA_MEDIAN_FPS_BELOW_90",
                         cq.evaluate_vista_perf(self.frames(seconds=24.0, median_fps=80.0), locked)["reason"])
        self.assertEqual("PERF_VISTA_MEDIAN_FPS_BELOW_60",
                         cq.evaluate_vista_perf(self.frames(seconds=24.0, median_fps=55.0), locked, True)["reason"])
        self.assertEqual("PASS", cq.evaluate_vista_perf(self.frames(seconds=24.0, median_fps=65.0), locked, True)["status"])
        self.assertEqual("PERF_VISTA_HITCH_ABOVE_50MS",
                         cq.evaluate_vista_perf(self.frames(seconds=24.0, max_frame_ms=80.0), locked)["reason"])
        self.assertEqual("PERF_VISTA_SAMPLE_TOO_SHORT", cq.evaluate_vista_perf(self.frames(seconds=5.0), locked)["reason"])
        self.assertEqual("PERF_VISTA_SAMPLE_UNAVAILABLE", cq.evaluate_vista_perf(None, locked)["reason"])
        for bad in (None, {"ok": True, "vista_locked": False}, {"ok": False, "vista_locked": True}):
            self.assertEqual("PERF_VISTA_LOCK_UNCONFIRMED", cq.evaluate_vista_perf(frames, bad)["reason"])
        perf = {"status": "PASS", "reason": "PERF_GATES_MET"}
        cq.merge_vista(perf, {"status": "FAIL", "reason": "PERF_VISTA_HITCH_ABOVE_50MS"})
        self.assertEqual(("FAIL", "PERF_VISTA_HITCH_ABOVE_50MS"), (perf["status"], perf["reason"]))
        perf = {"status": "FAIL", "reason": "PERF_MEDIAN_FPS_BELOW_90"}
        cq.merge_vista(perf, {"status": "UNVERIFIED", "reason": "PERF_VISTA_LOCK_UNCONFIRMED"})
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_90", perf["reason"])   # an earlier failure survives
        perf = {"status": "PASS", "reason": "PERF_GATES_MET"}
        cq.merge_vista(perf, {"status": "PASS", "reason": "PERF_VISTA_GATES_MET"})
        self.assertEqual("PASS", perf["status"])

    def test_run_vista_perf_sequence_budget_and_release(self):
        sent, waits = [], []
        sample = dict(ok=True, perf_frames=2000, perf_seconds=24.0, perf_median_fps=100.0, perf_p1_low_fps=70.0,
                      perf_avg_fps=99.0, perf_max_frame_ms=20.0)

        def request(command):
            sent.append(command)
            if command == "vista_lock":
                return {"ok": True, "vista_locked": True, "vista_weather": 7, "vista_hour": 12.0}
            return sample if command == "perf_stop" else {"ok": True}

        r = wq.run_vista_perf(request, lambda s: waits.append(s) or False, None, False)
        self.assertEqual("PASS", r["status"])
        self.assertEqual(["vista_lock", "perf_reset", "perf_start", "perf_stop", "vista_release"], sent)
        self.assertEqual([cq.PERF_VISTA_SETTLE_S, cq.PERF_VISTA_SECONDS], waits)
        sent.clear()
        self.assertIsNone(wq.run_vista_perf(request, lambda s: True, None, False))   # a recorded failure stops it
        self.assertEqual("vista_release", sent[-1])
        sent.clear()
        r = wq.run_vista_perf(lambda c: sent.append(c) or None, lambda s: False, None, False)   # lost reply
        self.assertEqual(("UNVERIFIED", "PERF_VISTA_LOCK_UNCONFIRMED", ["vista_lock", "vista_release"]),
                         (r["status"], r["reason"], sent))
        budget = wq.NativeSessionBudget(end=100.0, clock=lambda: 99.0)   # one second left: nothing fits
        sent.clear()
        r = wq.run_vista_perf(request, lambda s: False, budget, False)
        self.assertEqual(("UNVERIFIED", "PERF_VISTA_NATIVE_SESSION_BUDGET", []), (r["status"], r["reason"], sent))

    def test_vista_native_source_locks_and_releases(self):
        src = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ("sky->ForceWeather(weather, true)", "ReleaseWeatherOverride()", "calendar->gameHour->value = 12.0f",
                       '"vista_locked":{}', "Vista(false);"):
            self.assertIn(needle, src)

    def test_gate_uses_the_lower_of_whole_and_active_median(self):
        m = self.monitor(2000, 20000)
        active = dict(self.frames(median_fps=85.0, seconds=30.0))
        r = cq.evaluate_perf(self.frames(median_fps=130.0), m, active=active)
        self.assertEqual(("FAIL", "PERF_MEDIAN_FPS_BELOW_90"), (r["status"], r["reason"]))
        self.assertEqual(85.0, r["median_fps_active"])
        r = cq.evaluate_perf(self.frames(median_fps=100.0), m, active=self.frames(median_fps=120.0))
        self.assertEqual(("PASS", 100.0), (r["status"], r["median_fps_gated"]))
        self.assertEqual("PASS", cq.evaluate_perf(self.frames(), m, active=None)["status"])

    def test_unavailable_and_short_samples_are_unverified(self):
        m = self.monitor(2000, 3000)
        self.assertEqual("PERF_SAMPLE_UNAVAILABLE", cq.evaluate_perf(None, m)["reason"])
        self.assertEqual("PERF_SAMPLE_UNAVAILABLE", cq.evaluate_perf(self.frames(frames=0), m)["reason"])
        self.assertEqual("PERF_SAMPLE_TOO_SHORT", cq.evaluate_perf(self.frames(seconds=20.0), m)["reason"])
        r = cq.evaluate_perf(self.frames(), self.monitor(None, 3000))
        self.assertEqual(("UNVERIFIED", "PERF_VRAM_UNAVAILABLE"), (r["status"], r["reason"]))

    def test_vram_monitor_tracks_peak_and_nvidia_smi_parse(self):
        values = iter([1000, 5000, 3000])
        m = cq.VramMonitor(query=lambda: next(values))
        self.assertEqual(1000, m.take_baseline())
        m.sample()
        m.sample()
        self.assertEqual((1000, 5000), (m.baseline_mib, m.peak_mib))

        class Out:
            returncode, stdout = 0, "1200\n31000\n"
        self.assertEqual(31000, cq.nvidia_smi_used_mib(run=lambda *a, **k: Out()))

        def broken(*a, **k):
            raise OSError("no nvidia-smi")
        self.assertIsNone(cq.nvidia_smi_used_mib(run=broken))


class FaceFixAndWorldGateTests(unittest.TestCase):
    def scan(self, dlls):
        d = Path(tempfile.mkdtemp())
        (d / "modops-skse-scan.json").write_text(json.dumps({"dlls": dlls}), encoding="utf-8")
        return d

    def test_face_fix_dll(self):
        ok = self.scan([{"dll": "FaceGenFixes.dll", "effective": True, "mod": "Face Discoloration Fix SE 1.0.4",
                         "log_evidence": {"status": "LOADED"}}])
        self.assertEqual(("PASS", "LOADED"), (cq.face_fix_check(ok)["status"], cq.face_fix_check(ok)["log_status"]))
        off = self.scan([{"dll": "FaceGenFixes.dll", "effective": False}])
        self.assertEqual("FACE_FIX_DLL_NOT_EFFECTIVE", cq.face_fix_check(off)["reason"])
        self.assertEqual("FACE_FIX_DLL_MISSING", cq.face_fix_check(self.scan([{"dll": "x.dll"}]))["reason"])
        self.assertEqual("SKSE_SCAN_MISSING", cq.face_fix_check(Path(tempfile.mkdtemp()))["reason"])

    def good(self):
        vision = {"face-dummy": {"status": "PASS"}, "face-alvor": {"status": "PASS"}, "face-sigrid": {"status": "PASS"},
                  "tpose-mounted": {"status": "PASS"}}
        return {"combat_qa": {"status": "PASS"}, "perf": {"status": "PASS"},
                "face_discoloration_fix": {"status": "PASS"}, "combat_vision": vision}

    def test_world_gate(self):
        self.assertIsNone(cq.world_gate(self.good()))
        r = self.good()
        r["combat_qa"] = {"status": "UNVERIFIED", "reason": "COMBAT_ROW_KILL_DUMMY_NOT_DEAD"}
        self.assertEqual("COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD", cq.world_gate(r))
        r = self.good()
        r["perf"] = {"status": "FAIL", "reason": "PERF_MEDIAN_FPS_BELOW_90"}
        self.assertEqual("PERF_MEDIAN_FPS_BELOW_90", cq.world_gate(r))
        r = self.good()
        del r["perf"]
        self.assertEqual("PERF_MISSING", cq.world_gate(r))
        r = self.good()
        r["face_discoloration_fix"] = {"status": "FAIL", "reason": "FACE_FIX_DLL_MISSING"}
        self.assertEqual("FACE_FIX_FACE_FIX_DLL_MISSING", cq.world_gate(r))
        r = self.good()
        r["combat_vision"]["face-alvor"] = {"status": "FAIL"}
        del r["combat_vision"]["face-sigrid"]
        self.assertIsNone(cq.world_gate(r))   # R22: face closeups are report-only
        r = self.good()
        r["combat_vision"]["tpose-mounted"] = {"status": "FAIL"}
        self.assertEqual("COMBAT_T_POSE_DETECTED_MOUNTED", cq.world_gate(r))
        r = self.good()
        r["combat_vision"]["tpose-mounted"] = {"status": "UNVERIFIED"}
        self.assertIsNone(cq.world_gate(r))

    def test_world_gate_lists_perf_even_when_a_combat_row_failed(self):
        r = self.good()
        r["combat_qa"] = {"status": "UNVERIFIED", "reason": "COMBAT_ROW_KILL_DUMMY_NOT_DEAD"}
        r["perf"] = {"status": "FAIL", "reason": "PERF_P1_LOW_FPS_BELOW_60"}
        self.assertEqual("COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD;PERF_P1_LOW_FPS_BELOW_60", cq.world_gate(r))

    def test_vision_judges_use_the_required_question(self):
        seen = []

        def judge(path, question, choices, expected, profile_dir=None):
            seen.append((path, question, expected))
            return {"status": "PASS"}
        self.assertEqual("PASS", cq.judge_face("a.png", judge)["status"])
        self.assertIn("match the neck", seen[0][1])
        self.assertEqual("match", seen[0][2])
        self.assertEqual("UNVERIFIED", cq.judge_face(None, judge)["status"])
        self.assertEqual("UNVERIFIED", cq.judge_tpose("a.png", lambda *a, **k: 1 / 0)["status"])


class WiringTests(unittest.TestCase):
    def test_commands_exist_natively_and_in_python(self):
        src = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        new = {"combat_spawn", "combat_engage", "combat_heal", "combat_hp1", "combat_remove", "combat_horse",
               "combat_mount", "combat_dodge", "combat_weapon_1h", "combat_weapon_2h", "combat_weapon_unarmed",
               "face_dummy", "face_alvor", "face_sigrid", "face_end", "perf_start", "perf_stop", "perf_sample",
               "perf_reset", "vista_lock", "vista_release"}
        self.assertTrue(new <= wq.NativeQAControl.COMMANDS)
        for command in new:
            self.assertIn('command != "%s"' % command, src)
        for old in ("state", "spot", "camera_frame", "yaw_step", "prepare", "restore"):
            self.assertIn(old, wq.NativeQAControl.COMMANDS)
        for needle in ("kBanditBase = 0x1BCD8", "kAlvorRef = 0x13482", "kSigridRef = 0x13483", "TDM_TargetLock",
                       "NotifyAnimationGraph(kTkDodgeEvent)", "BSTimer::GetSingleton", '"dummy_ref":{}'):
            self.assertIn(needle, src)

    def test_middle_button_is_sendable(self):
        sent = []
        sender = wq.InputSender(1, foreground_pid=lambda: 1, send_scan=lambda *a: None, send_mouse=lambda *a: None,
                                send_button=lambda name, up: sent.append((name, up)), sleep=lambda s: None)
        self.assertIn("middle", cq.COMBAT_KEYS["tdm_lock_on"]["button"])
        self.assertIsNotNone(sender)


if __name__ == "__main__":
    unittest.main()
