"""Tests of the Mühle rules."""

import os
import shutil
import tempfile
import unittest

import obg
from obg.games.base import IllegalAction, InvalidPosition
from obg.games.muhle import rules as mu

START = mu.start_state()


def pos(text):
    return mu.load(text)


def do(state, text):
    return mu.apply(state, mu.parse_action(state, text))


class TestPlacing(unittest.TestCase):
    def test_start(self):
        self.assertEqual(mu.ROLES[START.turn], "white")
        self.assertEqual(len(mu.legal_actions(START)), 24)
        s = do(START, "d1")
        self.assertEqual((s.hand, s.turn), ((8, 9), 1))
        with self.assertRaisesRegex(IllegalAction, "not empty"):
            mu.parse_action(s, "d1")
        with self.assertRaisesRegex(IllegalAction, "place"):
            mu.parse_action(s, "d1-d2")

    def test_mill_while_placing(self):
        s = pos("white=a1,d1 black=a4,b4 hand=7,7 turn=white")
        with self.assertRaisesRegex(IllegalAction, "closes a mill"):
            mu.parse_action(s, "g1")
        after = do(s, "g1xa4")
        self.assertEqual(after.board[mu.INDEX["a4"]], 0)
        self.assertEqual(after.quiet, 0)
        with self.assertRaisesRegex(IllegalAction, "does not close a mill"):
            mu.parse_action(s, "g4xa4")

    def test_pieces_in_mills_are_protected(self):
        s = pos("white=a1,d1 black=a7,d7,g7,b4 hand=6,5 turn=white")
        self.assertEqual({a for a in mu.legal_actions(s) if a.startswith("g1x")}, {"g1xb4"})
        with self.assertRaisesRegex(IllegalAction, "cannot be removed"):
            mu.parse_action(s, "g1xd7")
        # All black pieces stand in mills: then any of them may be removed.
        s = pos("white=a1,d1 black=a7,d7,g7 hand=6,6 turn=white")
        self.assertEqual({a for a in mu.legal_actions(s) if a.startswith("g1x")}, {"g1xa7", "g1xd7", "g1xg7"})

    def test_two_mills_remove_one_piece(self):
        s = pos("white=d1,g1,a4,a7 black=b6,d6,f4 hand=5,6 turn=white")    # a1 closes two mills
        actions = [a for a in mu.legal_actions(s) if a.startswith("a1")]
        self.assertTrue(actions and all(a.count("x") == 1 for a in actions))


class TestMoving(unittest.TestCase):
    def test_neighbors_and_jumping(self):
        s = pos("white=a1,d2,g7,b6 black=a7,d7,f2,c3 hand=0,0 turn=white")
        self.assertIn("a1-d1", mu.legal_actions(s))
        with self.assertRaisesRegex(IllegalAction, "neighbors"):
            mu.parse_action(s, "a1-g1")
        three = pos("white=a1,d2,g7 black=a7,d7,f2,c3 hand=0,0 turn=white")
        self.assertIn("a1-e5", mu.legal_actions(three))                  # jumping with 3 pieces

    def test_win_by_fewer_than_three(self):
        s = pos("white=a1,d1,f2 black=b6,f6,c3 hand=0,0 turn=white")
        out = mu.outcome(do(s, "f2-g1xc3"))
        self.assertEqual((out.result, out.reason), ("1-0", "black has fewer than 3 pieces"))

    def test_win_by_blocking(self):
        s = pos("white=d1,a4,g4,c4,e4,d2 black=a1,g1,c3,e3 hand=0,0 turn=white")
        after = do(s, "d2-d3")
        out = mu.outcome(after)
        self.assertEqual((out.result, out.reason), ("1-0", "black cannot move"))

    def test_draws(self):
        s = pos("white=a1,g1,b6,f6 black=a7,g7,b2,f2 hand=0,0 turn=white")
        for _ in range(2):
            for m in ["a1-d1", "a7-d7", "d1-a1", "d7-a7"]:
                self.assertIsNone(mu.outcome(s))
                s = do(s, m)
        self.assertEqual(mu.outcome(s).reason, "threefold repetition")
        quiet = pos("white=a1,g1,b6,f6 black=a7,g7,b2,f2 hand=0,0 turn=white quiet=39")
        self.assertEqual(mu.outcome(do(quiet, "a1-d1")).reason, "20 moves by each player without a mill")

    def test_text_form(self):
        s = do(do(START, "d1"), "d7")
        self.assertEqual(mu.dump(mu.load(mu.dump(s))), mu.dump(s))
        with self.assertRaises(InvalidPosition):
            mu.load("white=a1,a1 black=- hand=8,9 turn=black")
        with self.assertRaises(InvalidPosition):
            mu.load("white=a2 black=- hand=8,9 turn=black")


class TestMuhleGame(unittest.TestCase):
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

    def test_game_and_undo_keeps_repetitions(self):
        obg.new_game("muhle", "g")
        r = obg.set_position("g", "white=a1,g1,b6,f6 black=a7,g7,b2,f2 hand=0,0 turn=white")
        self.assertEqual(len(r["legal_moves"]), 8)
        for m in ["a1-d1", "a7-d7", "d1-a1", "d7-a7", "a1-d1", "a7-d7", "d1-a1"]:
            self.assertTrue(obg.play("g", m, image=False)["ok"])
        r = obg.play("g", "d7-a7", image=False)
        self.assertEqual((r["status"], r["reason"]), ("finished", "threefold repetition"))
        r = obg.undo("g", 1)
        self.assertEqual(r["status"], "ongoing")
        r = obg.play("g", "d7-a7", image=False)                          # the same move draws again
        self.assertEqual(r["reason"], "threefold repetition")
        self.assertIn("d7-a7", obg.history("g")["moves_text"])


if __name__ == "__main__":
    unittest.main()
