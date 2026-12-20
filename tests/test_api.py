"""Tests of the framework functions: game files, tokens, turns, draws, history and images."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

import obg
from obg import GameError

ADMIN = "test-admin-token"
WHITE = obg.derive_token(ADMIN, "white")
BLACK = obg.derive_token(ADMIN, "black")
SHUFFLE = ["Nf3", "Nf6", "Ng1", "Ng8"]


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="obg-test-")
        self.old_env = {k: os.environ.get(k) for k in ("OBG_HOME", "OBG_TOKEN")}
        os.environ["OBG_HOME"] = self.home
        os.environ.pop("OBG_TOKEN", None)

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.home, ignore_errors=True)

    def record_path(self, game_id):
        return Path(self.home) / game_id / "game.json"

    def moves(self, game_id, moves, **kw):
        for m in moves:
            r = obg.play(game_id, m, image=False, **kw)
            self.assertTrue(r["ok"], r.get("error"))
        return r


class TestOpenGame(ApiTest):
    def test_new_game_and_moves(self):
        r = obg.new_game("chess", players={"white": "Alpha", "black": "Beta"})
        self.assertEqual(r["game_id"], "chess-1")
        self.assertEqual(r["to_move"], "white")
        self.assertEqual(len(r["legal_moves"]), 20)
        self.assertTrue(Path(r["image"]).is_file())
        self.assertEqual(obg.new_game("chess")["game_id"], "chess-2")

        r = obg.play("chess-1", "e4")
        self.assertTrue(r["ok"])
        self.assertEqual(r["move"], {"role": "white", "notation": "e4", "action": "e2e4"})
        self.assertEqual(r["to_move"], "black")
        self.assertIn("Alpha", str(r))

    def test_illegal_move(self):
        obg.new_game("chess", "g")
        before = self.record_path("g").read_text()
        for _ in range(5):
            r = obg.play("g", "e5")
            self.assertFalse(r["ok"])
            self.assertIn("not a legal move", r["error"])
            self.assertIn("e4", r["legal_moves"])
            self.assertEqual(r["to_move"], "white")
        self.assertEqual(self.record_path("g").read_text(), before)    # nothing changed
        self.assertTrue(obg.play("g", "e4")["ok"])

    def test_checkmate_and_history(self):
        obg.new_game("chess", "g")
        r = self.moves("g", ["f3", "e5", "g4", "Qh4"])
        self.assertEqual((r["status"], r["result"], r["reason"]), ("finished", "0-1", "checkmate"))
        h = obg.history("g")
        self.assertEqual(h["moves_text"], "1. f3 e5 2. g4 Qh4#")
        self.assertIn('[Result "0-1"]', h["export"])
        self.assertTrue(obg.state("g", ply=0)["position"].startswith("rnbqkbnr/pppppppp/8/8/8/8/"))
        self.assertEqual(obg.state("g", ply=-3)["last_move"]["notation"], "e5")
        self.assertEqual(obg.state("g", ply=2)["status"], "history")
        with self.assertRaises(GameError):
            obg.state("g", ply=5)
        with self.assertRaises(GameError):
            obg.play("g", "e4")
        r = obg.render("g", ply=2)
        self.assertTrue(r["image"].endswith("ply-002.png"))
        self.assertTrue(Path(r["image"]).is_file())

    def test_resign(self):
        obg.new_game("chess", "g")
        r = obg.resign("g")                       # open game: the side to move resigns
        self.assertEqual((r["result"], r["winner"], r["reason"]), ("0-1", "black", "white resigned"))

    def test_draw_offer(self):
        obg.new_game("chess", "g")
        obg.play("g", "e4", offer_draw=True)
        self.assertEqual(obg.state("g")["draw_offer"], "white")
        obg.play("g", "e5")                       # a move declines the offer
        self.assertIsNone(obg.state("g")["draw_offer"])
        with self.assertRaises(GameError):
            obg.accept_draw("g")
        obg.play("g", "Nf3", offer_draw=True)
        r = obg.accept_draw("g")
        self.assertEqual((r["result"], r["reason"]), ("1/2-1/2", "draw agreed"))


class TestDrawClaims(ApiTest):
    def test_threefold_claim(self):
        obg.new_game("chess", "g")
        r = self.moves("g", SHUFFLE * 2)
        self.assertEqual(r["draw_claim"], "threefold repetition")
        self.assertIn("can claim a draw", str(r))
        self.assertEqual(r["status"], "ongoing")         # no automatic draw at three
        r = obg.claim_draw("g")
        self.assertTrue(r["claim_valid"])
        self.assertEqual((r["result"], r["reason"]), ("1/2-1/2", "threefold repetition, claimed by white"))

    def test_claim_with_intended_move(self):
        obg.new_game("chess", "g")
        self.moves("g", SHUFFLE + ["Nf3", "Nf6", "Ng1"])
        r = obg.claim_draw("g", "Ng8")                  # Ng8 makes the start position appear a third time
        self.assertTrue(r["claim_valid"])
        self.assertEqual(r["move"]["notation"], "Ng8")
        self.assertEqual(r["status"], "finished")

    def test_invalid_claims(self):
        obg.new_game("chess", "g")
        r = obg.claim_draw("g")                          # without a move: nothing on the board changes
        self.assertFalse(r["ok"])
        self.assertFalse(r["claim_valid"])
        self.assertEqual(r["ply"], 0)
        self.assertEqual(r["draw_offer"], "white")       # the claim counts as a draw offer
        r = obg.claim_draw("g", "e4")                    # with a move: the move must be played
        self.assertTrue(r["ok"])
        self.assertFalse(r["claim_valid"])
        self.assertEqual((r["ply"], r["status"], r["draw_offer"]), (1, "ongoing", "white"))
        r = obg.accept_draw("g")                         # the opponent may accept the offer
        self.assertEqual(r["reason"], "draw agreed")

    def test_fifty_move_claim_and_automatic_draws(self):
        obg.new_game("chess", "g", options={"fen": "4k3/8/8/8/8/8/8/R3K3 w - - 99 80"})
        r = self.moves("g", ["Ra2"])
        self.assertEqual(r["draw_claim"], "fifty-move rule")
        obg.new_game("chess", "h", options={"fen": "4k3/8/8/8/8/8/8/R3K3 w - - 149 80"})
        r = self.moves("h", ["Ra2"])
        self.assertEqual((r["status"], r["reason"]), ("finished", "75-move rule"))
        obg.new_game("chess", "i")
        r = self.moves("i", SHUFFLE * 4)
        self.assertEqual((r["status"], r["reason"]), ("finished", "fivefold repetition"))

    def test_only_player_to_move_can_claim(self):
        obg.new_game("chess", "s", token=ADMIN)
        with self.assertRaisesRegex(GameError, "turn"):
            obg.claim_draw("s", token=BLACK)


class TestAdmin(ApiTest):
    def test_undo_set_position_end(self):
        obg.new_game("chess", "g")
        self.moves("g", ["e4", "e5"])
        r = obg.undo("g", 2)
        self.assertEqual((r["ply"], r["to_move"]), (0, "white"))
        r = obg.set_position("g", "4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        self.assertEqual(r["ply"], 0)
        self.assertIn("Ra8+", r["legal_moves"])
        r = obg.end_game("g", "white", reason="adjudicated")
        self.assertEqual((r["result"], r["reason"]), ("1-0", "adjudicated"))
        with self.assertRaises(GameError):              # nothing to take back after set_position
            obg.undo("g", 1)

    def test_undo_keeps_repetitions_and_reopens(self):
        obg.new_game("chess", "g")
        r = self.moves("g", SHUFFLE * 4)
        self.assertEqual(r["status"], "finished")        # fivefold repetition
        r = obg.undo("g", 1)
        self.assertEqual(r["status"], "ongoing")
        self.assertEqual(r["draw_claim"], "threefold repetition")   # this position appeared 4 times

    def test_errors(self):
        with self.assertRaises(GameError):
            obg.new_game("checkers")
        with self.assertRaises(GameError):
            obg.new_game("chess", "../escape")
        with self.assertRaises(GameError):
            obg.new_game("chess", options={"fen": "not a fen"})
        with self.assertRaises(GameError):
            obg.state("missing")
        obg.new_game("chess", "g")
        with self.assertRaises(GameError):
            obg.new_game("chess", "g")
        obg.new_game("chess", "g", overwrite=True)

    def test_list_games(self):
        obg.new_game("chess", "a")
        obg.new_game("chess", "b")
        r = obg.list_games()
        self.assertEqual([g["game_id"] for g in r["games"]], ["a", "b"])


class TestSecuredGame(ApiTest):
    def setUp(self):
        super().setUp()
        obg.new_game("chess", "s", token=ADMIN)

    def test_turns_and_tokens(self):
        with self.assertRaisesRegex(GameError, "secured"):
            obg.play("s", "e4")
        with self.assertRaisesRegex(GameError, "not valid"):
            obg.play("s", "e4", token="wrong")
        with self.assertRaisesRegex(GameError, "turn"):
            obg.play("s", "e4", token=BLACK)
        self.assertTrue(obg.play("s", "e4", token=WHITE)["ok"])
        os.environ["OBG_TOKEN"] = BLACK          # the token can come from the environment
        self.assertTrue(obg.play("s", "e5")["ok"])
        with self.assertRaisesRegex(GameError, "admin"):
            obg.undo("s", 1)
        with self.assertRaisesRegex(GameError, "resign for white"):
            obg.resign("s", role="white")
        self.assertEqual(obg.state("s")["to_move"], "white")   # reading needs no token
        self.assertTrue(obg.undo("s", 1, token=ADMIN)["ok"])

    def test_tokens_not_in_file(self):
        text = self.record_path("s").read_text()
        for token in (ADMIN, WHITE, BLACK):
            self.assertNotIn(token, text)

    def test_overwrite_needs_admin(self):
        with self.assertRaises(GameError):
            obg.new_game("chess", "s", overwrite=True, token=WHITE)
        obg.new_game("chess", "s", overwrite=True, token=ADMIN)


if __name__ == "__main__":
    unittest.main()
