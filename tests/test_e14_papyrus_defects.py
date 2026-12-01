"""E14: Completionist is allowlisted per script, the SKI alias per quest; Pilgrim and SOS stay unlisted."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_loggates as gates

ALLOW = gates.load_allowlists()
STAMP = "[11/25/2026 - 08:11:46PM] error: "


def block(message, frame):
    return STAMP + message + ", aborting function call\nstack:\n\t" + frame + "\n"


def frame(script, fn, owner="alias PlayerAlias on quest Q (FE063800)"):
    return '[%s].%s.%s() - "%s.psc" Line ?' % (owner, script, fn, script)


COMPLETIONIST = ("Cannot add a None inventory event filter to this reference alias",
                 "Completionist_LoadScript", "OnPlayerLoadGame")
SKI = "Cannot call OnGameReload() on a None object"


class LiveDefects(unittest.TestCase):
    def run_gate(self, text):
        return gates.gate_papyrus("[11/25/2026 - 08:06:23PM] Papyrus log opened (PC)\n" + text, ALLOW)

    def test_completionist_is_listed_only_for_its_script(self):
        message, script, fn = COMPLETIONIST
        self.assertEqual(0, self.run_gate(block(message, frame(script, fn)))["unlisted_stack_blocks"])
        row = self.run_gate(block(message, frame("SomeOtherScript", fn)))
        self.assertEqual(("PASS", 1), (row["status"], row["unlisted_stack_blocks"]))  # R22: report-only

    def test_pilgrim_and_sos_are_not_allowlisted(self):
        for message, script, fn in (("Cannot call AddToFaction() on a None object", "MAG_PriestFactionScript", "OnInit"),
                                    ("Cannot call MoveTo() on a None object", "REL_CellChangeScript", "OnEffectStart")):
            row = self.run_gate(block(message, frame(script, fn)))
            self.assertEqual(1, row["unlisted_stack_blocks"], script)

    def test_ski_alias_listed_for_its_quest_only(self):
        mhiyh = "alias Player on quest vvvMarkHomeQuest (41000D62)"
        row = self.run_gate(block(SKI, frame("SKI_PlayerLoadGameAlias", "OnPlayerLoadGame", mhiyh)))
        self.assertEqual(0, row["unlisted_stack_blocks"])
        for owner in ("alias Player on quest OtherModQuest (41000D63)", "alias Player on quest vvvMarkHomeQuest2 (41000D64)",
                      "SKI_PlayerLoadGameAlias (41000D65)"):
            row = self.run_gate(block(SKI, frame("SKI_PlayerLoadGameAlias", "OnPlayerLoadGame", owner)))
            self.assertEqual(("PASS", 1), (row["status"], row["unlisted_stack_blocks"]), owner)

    def test_ski_message_from_other_script_under_same_quest_fails(self):
        mhiyh = "alias Player on quest vvvMarkHomeQuest (41000D62)"
        row = self.run_gate(block(SKI, frame("SomeOtherAlias", "OnPlayerLoadGame", mhiyh)))
        self.assertEqual(1, row["unlisted_stack_blocks"])

    def test_skyui_favorites_none_array_listed_for_its_script_and_quest_only(self):
        msg = "Cannot access an element of a None array"
        owner = "SKI_FavoritesManagerInstance (FE02882A)"
        self.assertEqual(0, self.run_gate(block(msg, frame("ski_favoritesmanager", "GetGroupHotkeys", owner)))["unlisted_stack_blocks"])
        for script, who in (("SomeOtherScript", owner), ("ski_favoritesmanager", "OtherQuest (FE02882B)")):
            row = self.run_gate(block(msg, frame(script, "GetGroupHotkeys", who)))
            self.assertEqual(1, row["unlisted_stack_blocks"], script)

    def test_uiextensions_cosmetic_menu_listed_for_its_script_and_quest_only(self):
        msg = "UICosmeticMenu.OnGameReload() being called on an invalid object"
        owner = "alias Player on quest UICosmeticMenu (6E000E06)"
        self.assertEqual(0, self.run_gate(block(msg, frame("UIMenuLoad", "OnPlayerLoadGame", owner)))["unlisted_stack_blocks"])
        for script, who in (("SomeOtherScript", owner), ("UIMenuLoad", "alias Player on quest OtherQuest (6E000E07)")):
            row = self.run_gate(block(msg, frame(script, "OnPlayerLoadGame", who)))
            self.assertEqual(1, row["unlisted_stack_blocks"], script)

    def test_adamant_resistance_tracker_listed_for_its_script_and_message_only(self):
        msg = "Unable to call RegisterForSingleUpdate - no native object bound to the script object, or object is of incorrect type"
        listed = block(msg, frame("MAG_ResistanceTracker_Script", "OnEffectStart", "None"))
        self.assertEqual(0, self.run_gate(listed)["unlisted_stack_blocks"])
        other_script = block(msg, frame("SomeOtherScript", "OnEffectStart", "None"))
        other_message = block("Cannot call Enable() on a None object", frame("MAG_ResistanceTracker_Script", "OnEffectStart", "None"))
        for text in (other_script, other_message):
            self.assertEqual(1, self.run_gate(text)["unlisted_stack_blocks"])

    def test_quest_field_never_matches_a_framesless_block(self):
        row = self.run_gate(STAMP + SKI + "\nstack:\n")
        self.assertEqual(1, row["unlisted_stack_blocks"])


if __name__ == "__main__":
    unittest.main()
