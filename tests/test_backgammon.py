"""Tests of the backgammon rules."""

import os
import shutil
import tempfile
import unittest

import obg
from obg import GameError
from obg.games.base import IllegalAction, InvalidPosition
from obg.games.backgammon import rules as bg

START = bg.start_state()


def pos(text):
    return bg.load(text)


def plays(state):
    return [p.notation for p in bg.legal_plays(state)]


def do(state, text):
    return bg.apply(state, bg.parse_action(state, text))[0]


class TestOpening(unittest.TestCase):
    def test_opening_roll(self):
        self.assertEqual(bg.apply_chance(START, "4-4"), START)          # a tie: roll again
        s = bg.apply_chance(START, "3-1")
        self.assertEqual((s.turn, s.phase, s.dice), (0, "move", (3, 1)))
        self.assertEqual(len(plays(s)), 16)
        self.assertIn("8/5 6/5", plays(s))
        s = bg.apply_chance(START, "2-6")
        self.assertEqual(s.turn, 1)                                       # Black rolled higher
        self.assertIn("24/18 13/11", plays(s))                           # in Black's own numbering

    def test_text_form_round_trip(self):
        s = bg.apply_chance(START, "6-5")
        self.assertEqual(bg.load(bg.dump(s)), s)
        with self.assertRaises(InvalidPosition):
            bg.load(bg.dump(START).replace("24x2", "24x3"))              # 16 checkers


class TestMoves(unittest.TestCase):
    def test_ways_to_write_a_play(self):
        s = bg.apply_chance(START, "6-5")
        for text in ["24/13", "24/18/13", "24/18 18/13", "24-13"]:
            with self.subTest(text=text):
                self.assertEqual(bg.parse_action(s, text)[1].notation, "24/13")
        s = pos("white=24x2,13x5,8x3,6x5 black=24x2,13x5,8x3,6x5 bar=0,0 off=0,0 turn=white "
                "phase=move dice=4-4 cube=1 owner=none")
        self.assertEqual(bg.parse_action(s, "13/9(2) 6/2(2)")[1].notation, "13/9(2) 6/2(2)")
        self.assertEqual(bg.parse_action(s, "6/2 13/9 6/2 13/9")[1].notation, "13/9(2) 6/2(2)")

    def test_both_dice_and_doubles(self):
        s = bg.apply_chance(START, "6-5")
        self.assertTrue(all(len(p.steps) == 2 for p in bg.legal_plays(s)))
        with self.assertRaisesRegex(IllegalAction, "as many dice"):
            bg.parse_action(s, "13/7")

    def test_larger_die_when_only_one_can_be_played(self):
        # White's last checker on 24; Black holds point 13. 24/18 or 24/19 can be played, not both.
        s = pos("white=24x1 black=12x2 bar=0,0 off=14,13 turn=white phase=move dice=6-5 cube=1 owner=none")
        self.assertEqual(plays(s), ["24/18"])
        with self.assertRaises(IllegalAction):
            bg.parse_action(s, "24/19")

    def test_bar_first(self):
        s = pos("white=13x5,8x3,6x5,24x1 black=24x2,13x5,8x3,6x5 bar=1,0 off=0,0 turn=white "
                "phase=move dice=6-1 cube=1 owner=none")
        self.assertTrue(all(p.startswith("bar/") for p in plays(s)))
        with self.assertRaisesRegex(IllegalAction, "bar"):
            bg.parse_action(s, "13/7 8/7")

    def test_blocked_and_hit(self):
        s = pos("white=24x2,13x5,8x3,6x5 black=24x2,13x5,8x3,6x4,20x1 bar=0,0 off=0,0 turn=white "
                "phase=move dice=6-1 cube=1 owner=none")
        self.assertIn("13/7 6/5*", plays(s))                             # Black's blot on its 20 is White's 5
        after = do(s, "13/7 6/5*")
        self.assertEqual(after.bar, (0, 1))
        self.assertEqual((after.turn, after.phase), (1, "decide"))
        blocked = pos("white=24x2,13x5,8x3,6x5 black=7x2,13x5,8x3,6x5 bar=0,0 off=0,0 turn=white "
                      "phase=move dice=6-6 cube=1 owner=none")
        self.assertFalse(any(p.startswith("24/") for p in plays(blocked)))   # Black holds White's 18

    def test_bearing_off(self):
        s = pos("white=3x1,1x1 black=13x5,8x5,6x5 bar=0,0 off=13,0 turn=white phase=move dice=6-5 "
                "cube=1 owner=none")
        self.assertEqual(plays(s), ["3/off 1/off"])                       # higher dice bear off the highest
        s = pos("white=7x1,3x1 black=13x5,8x5,6x5 bar=0,0 off=13,0 turn=white phase=move dice=6-5 "
                "cube=1 owner=none")
        self.assertEqual(sorted(plays(s)), ["7/1 3/off", "7/2 3/off"])    # 7 must come home first

    def test_no_legal_move_passes_the_turn(self):
        closed = ("white=13x5,8x3,7x2,6x4 black=6x2,5x2,4x2,3x2,2x2,1x2,13x3 bar=1,0 off=0,0 turn=white "
                  "phase=rolling dice=none cube=1 owner=none")
        s = bg.apply_chance(pos(closed), "6-5")
        self.assertEqual((s.turn, s.phase, s.dice), (1, "decide", ()))
        self.assertEqual(bg.chance_notation(pos(closed), "6-5"), "White rolls 6-5, no legal move")


class TestCubeAndScore(unittest.TestCase):
    def test_double_take_pass(self):
        s = pos("white=24x2,13x5,8x3,6x5 black=24x2,13x5,8x3,6x5 bar=0,0 off=0,0 turn=white "
                "phase=decide dice=none cube=1 owner=none")
        self.assertEqual(bg.legal_actions(s), ["roll", "double"])
        offered = do(s, "double")
        self.assertEqual((offered.phase, bg.to_move(offered)), ("take", "black"))
        taken = do(offered, "take")
        self.assertEqual((taken.cube, taken.owner, taken.phase), (2, 1, "rolling"))
        passed = do(offered, "drop")
        self.assertEqual(bg.outcome(passed).result, "1-0")
        self.assertEqual(bg.outcome(passed).reason, "double passed")
        # Black owns the cube: White cannot double, so the dice are rolled at once.
        owned = pos(bg.dump(s).replace("owner=none", "owner=black").replace("cube=1", "cube=2"))
        self.assertTrue(bg.chance_pending(owned))
        self.assertEqual(bg.legal_actions(owned), [])

    def test_single_gammon_backgammon(self):
        tail = "bar=0,0 turn=white phase=move dice=2-1 cube=2 owner=white"
        cases = [("black=23x5,22x5,13x4 off=14,1", "2-0", "single game"),
                 ("black=18x5,17x5,13x5 off=14,0", "4-0", "gammon"),
                 ("black=23x5,22x5,13x5 off=14,0", "6-0", "backgammon")]
        for black, result, reason in cases:
            with self.subTest(reason=reason):
                s = pos(f"white=1x1 {black} {tail}")
                out = bg.outcome(do(s, "1/off"))
                self.assertEqual((out.result, out.winner, out.reason), (result, "white", reason))

    def test_concession_only_without_contact(self):
        with self.assertRaisesRegex(IllegalAction, "WBGF"):
            bg.resign(START, "black", "single")
        race = pos("white=6x5,5x5,4x5 black=6x5,5x5,4x5 bar=0,0 off=0,0 turn=white phase=decide "
                   "dice=none cube=2 owner=black")
        self.assertFalse(bg.contact(race))
        self.assertEqual(bg.resign(race, "black", "gammon").result, "4-0")
        with self.assertRaisesRegex(IllegalAction, "backgammon is not possible"):
            bg.resign(race, "black", "backgammon")
        with self.assertRaisesRegex(IllegalAction, "level"):
            bg.resign(race, "black", None)


class TestBackgammonGame(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="obg-test-")
        self.old = os.environ.get("OBG_HOME")
        os.environ["OBG_HOME"] = self.home

    def tearDown(self):
        if self.old is None:
            os.environ.pop("OBG_HOME", None)
        else:
            os.environ["OBG_HOME"] = self.old
        shutil.rmtree(self.home, ignore_errors=True)

    def test_full_game(self):
        r = obg.new_game("backgammon", "g")
        self.assertEqual(r["status"], "ongoing")
        self.assertIn(r["to_move"], ("white", "black"))
        with self.assertRaises(GameError):
            obg.play("g", r["legal_moves"][0], offer_draw=True)
        with self.assertRaises(GameError):
            obg.claim_draw("g")
        for _ in range(3000):
            v = obg.state("g")
            if v["status"] != "ongoing":
                break
            moves = v["legal_moves"]
            action = "roll" if "roll" in moves else "take" if "take" in moves else moves[0]
            self.assertTrue(obg.play("g", action, image=False)["ok"])
        self.assertEqual(obg.state("g")["status"], "finished")
        self.assertIn("Opening roll", obg.history("g")["moves_text"])


if __name__ == "__main__":
    unittest.main()
