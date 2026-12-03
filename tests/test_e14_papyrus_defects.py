"""E14: Completionist is allowlisted per script, the SKI alias per quest; Pilgrim and SOS stay unlisted."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_loggates as gates

ALLOW = gates.load_allowlists()
STAMP = "[11/25/2026 - 08:11:46PM] error: "
SKI = "Cannot call OnGameReload() on a None object"


def block(message, frm):
    return f"{STAMP}{message}, aborting function call\nstack:\n\t{frm}\n"


def frame(script, fn, owner="alias PlayerAlias on quest Q (FE063800)"):
    return f'[{owner}].{script}.{fn}() - "{script}.psc" Line ?'


class LiveDefects(unittest.TestCase):
    def g(self, text):
        return gates.gate_papyrus("[11/25/2026 - 08:06:23PM] Papyrus log opened (PC)\n" + text, ALLOW)

    def test_script_and_quest_scoped_allowlists(self):
        c_msg = "Cannot add a None inventory event filter to this reference alias"
        self.assertEqual(0, self.g(block(c_msg, frame("Completionist_LoadScript", "OnPlayerLoadGame")))["unlisted_stack_blocks"])
        r_oth = self.g(block(c_msg, frame("SomeOtherScript", "OnPlayerLoadGame")))
        self.assertEqual(("PASS", 1), (r_oth["status"], r_oth["unlisted_stack_blocks"]))
        for m, s, fn in (("Cannot call AddToFaction() on a None object", "MAG_PriestFactionScript", "OnInit"),
                         ("Cannot call MoveTo() on a None object", "REL_CellChangeScript", "OnEffectStart")):
            self.assertEqual(1, self.g(block(m, frame(s, fn)))["unlisted_stack_blocks"], s)

        mhiyh = "alias Player on quest vvvMarkHomeQuest (41000D62)"
        self.assertEqual(0, self.g(block(SKI, frame("SKI_PlayerLoadGameAlias", "OnPlayerLoadGame", mhiyh)))["unlisted_stack_blocks"])
        for own in ("alias Player on quest OtherModQuest (41000D63)", "alias Player on quest vvvMarkHomeQuest2 (41000D64)", "SKI_PlayerLoadGameAlias (41000D65)"):
            r = self.g(block(SKI, frame("SKI_PlayerLoadGameAlias", "OnPlayerLoadGame", own)))
            self.assertEqual(("PASS", 1), (r["status"], r["unlisted_stack_blocks"]), own)
        self.assertEqual(1, self.g(block(SKI, frame("SomeOtherAlias", "OnPlayerLoadGame", mhiyh)))["unlisted_stack_blocks"])

        fav_m, fav_o = "Cannot access an element of a None array", "SKI_FavoritesManagerInstance (FE02882A)"
        self.assertEqual(0, self.g(block(fav_m, frame("ski_favoritesmanager", "GetGroupHotkeys", fav_o)))["unlisted_stack_blocks"])
        for s, w in (("SomeOtherScript", fav_o), ("ski_favoritesmanager", "OtherQuest (FE02882B)")):
            self.assertEqual(1, self.g(block(fav_m, frame(s, "GetGroupHotkeys", w)))["unlisted_stack_blocks"], s)

        ui_m, ui_o = "UICosmeticMenu.OnGameReload() being called on an invalid object", "alias Player on quest UICosmeticMenu (6E000E06)"
        self.assertEqual(0, self.g(block(ui_m, frame("UIMenuLoad", "OnPlayerLoadGame", ui_o)))["unlisted_stack_blocks"])
        for s, w in (("SomeOtherScript", ui_o), ("UIMenuLoad", "alias Player on quest OtherQuest (6E000E07)")):
            self.assertEqual(1, self.g(block(ui_m, frame(s, "OnPlayerLoadGame", w)))["unlisted_stack_blocks"], s)

        ad_m = "Unable to call RegisterForSingleUpdate - no native object bound to the script object, or object is of incorrect type"
        self.assertEqual(0, self.g(block(ad_m, frame("MAG_ResistanceTracker_Script", "OnEffectStart", "None")))["unlisted_stack_blocks"])
        for txt in (block(ad_m, frame("SomeOtherScript", "OnEffectStart", "None")),
                    block("Cannot call Enable() on a None object", frame("MAG_ResistanceTracker_Script", "OnEffectStart", "None")),
                    STAMP + SKI + "\nstack:\n"):
            self.assertEqual(1, self.g(txt)["unlisted_stack_blocks"])


if __name__ == "__main__":
    unittest.main()
