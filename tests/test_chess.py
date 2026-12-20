"""Tests of the chess rules: move generation, notation, game end and draws."""

import os
import unittest

from obg.games.base import IllegalAction, InvalidPosition
from obg.games.chess import movegen as mg
from obg.games.chess import rules
from obg.games.chess.rules import parse_fen, parse_move, apply_move, outcome, draw_claim, START_FEN

# Published perft counts (Chess Programming Wiki, "Perft Results").
PERFT = [
    (START_FEN, [20, 400, 8902, 197281]),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039, 97862]),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486, 62379]),
    ("r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", [46, 2079, 89890]),
]
DEEP = [(START_FEN, 5, 4865609), (PERFT[1][0], 4, 4085603), (PERFT[2][0], 5, 674624)]


def play(fen, *moves):
    state = parse_fen(fen)
    for m in moves:
        state = apply_move(state, parse_move(state, m))
    return state


class TestMoveGenerator(unittest.TestCase):
    def test_perft(self):
        for fen, counts in PERFT:
            for depth, expected in enumerate(counts, start=1):
                with self.subTest(fen=fen, depth=depth):
                    self.assertEqual(mg.Board.from_fen(fen).perft(depth), expected)

    @unittest.skipUnless(os.environ.get("OBG_DEEP_PERFT"), "set OBG_DEEP_PERFT=1 for the slow perft tests")
    def test_perft_deep(self):
        for fen, depth, expected in DEEP:
            with self.subTest(fen=fen, depth=depth):
                self.assertEqual(mg.Board.from_fen(fen).perft(depth), expected)


class TestNotation(unittest.TestCase):
    def sans(self, fen):
        return set(rules.legal_sans(parse_fen(fen)))

    def test_start_moves(self):
        moves = self.sans(START_FEN)
        self.assertEqual(len(moves), 20)
        self.assertIn("Nf3", moves)
        self.assertIn("e4", moves)

    def test_disambiguation(self):
        # Knights on b1 and f1 can both go to d2; rooks on a1 and a5 both reach a3.
        moves = self.sans("4k3/8/8/R7/8/8/8/RN2KN2 w - - 0 1")
        self.assertIn("Nbd2", moves)
        self.assertIn("Nfd2", moves)
        self.assertIn("R1a3", moves)
        self.assertIn("R5a3", moves)
        # Three queens: file and rank are both needed.
        moves = self.sans("7k/8/8/8/Q1Q5/8/Q7/4K3 w - - 0 1")
        self.assertIn("Qa4b3", moves)

    def test_castling_promotion_check_mate(self):
        moves = self.sans("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        self.assertTrue({"O-O", "O-O-O"} <= moves)
        moves = self.sans("8/1P2k3/8/8/8/8/8/4K3 w - - 0 1")
        self.assertTrue({"b8=Q", "b8=R", "b8=B", "b8=N"} <= moves)
        self.assertIn("Rh8+", self.sans("4k3/8/8/8/8/8/8/4K2R w K - 0 1"))
        self.assertIn("Ra8#", self.sans("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"))

    def test_en_passant(self):
        state = play(START_FEN, "e4", "a6", "e5", "d5")
        self.assertIn("exd6", rules.legal_sans(state))
        after = apply_move(state, parse_move(state, "exd6"))
        self.assertEqual(rules.to_fen(after).split()[0], "rnbqkbnr/1pp1pppp/p2P4/8/8/8/PPPP1PPP/RNBQKBNR")

    def test_input_forms(self):
        state = parse_fen(START_FEN)
        for text in ["Nf3", "nf3", "g1f3", "g1-f3", "Ng1f3", "Ng1-f3", " Nf3+ ", "1. Nf3"]:
            with self.subTest(text=text):
                self.assertEqual(mg.move_to_uci(parse_move(state, text)), "g1f3")
        state = parse_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        for text in ["O-O", "0-0", "o-o", "e1g1"]:
            self.assertEqual(mg.move_to_uci(parse_move(state, text)), "e1g1")
        self.assertEqual(mg.move_to_uci(parse_move(state, "0-0-0")), "e1c1")
        state = parse_fen("8/1P2k3/8/8/8/8/8/4K3 w - - 0 1")
        for text in ["b8=Q", "b8Q", "b8q", "b7b8q", "b7b8Q"]:
            self.assertEqual(mg.move_to_uci(parse_move(state, text)), "b7b8q")
        self.assertEqual(mg.move_to_uci(parse_move(state, "b8=N")), "b7b8n")

    def test_bishop_or_b_pawn(self):
        # bxc3 is the pawn; Bxc3 is the bishop.
        state = parse_fen("4k3/8/8/8/8/2n5/1P6/4KB2 w - - 0 1")
        self.assertEqual(mg.move_to_uci(parse_move(state, "bxc3")), "b2c3")
        state = parse_fen("4k3/8/8/8/8/2n5/8/B3K3 w - - 0 1")
        self.assertEqual(mg.move_to_uci(parse_move(state, "bxc3")), "a1c3")

    def test_bad_input(self):
        state = parse_fen("4k3/8/8/8/8/8/8/RN2KN2 w - - 0 1")
        with self.assertRaisesRegex(IllegalAction, "more than one move"):
            parse_move(state, "Nd2")
        with self.assertRaisesRegex(IllegalAction, "not a legal move"):
            parse_move(state, "Nc4")
        with self.assertRaisesRegex(IllegalAction, "can be read"):
            parse_move(state, "hello")
        with self.assertRaisesRegex(IllegalAction, "which piece"):
            parse_move(parse_fen("8/1P2k3/8/8/8/8/8/4K3 w - - 0 1"), "b8")
        pinned = parse_fen("4r1k1/8/8/8/8/8/4N3/4K3 w - - 0 1")
        with self.assertRaisesRegex(IllegalAction, "leave the White king in check"):
            parse_move(pinned, "Nc3")


class TestGameEnd(unittest.TestCase):
    def test_checkmate(self):
        out = outcome(play(START_FEN, "f3", "e5", "g4", "Qh4#"))
        self.assertEqual((out.result, out.winner, out.reason), ("0-1", "black", "checkmate"))

    def test_stalemate(self):
        out = outcome(parse_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"))
        self.assertEqual((out.result, out.reason), ("1/2-1/2", "stalemate"))

    def test_insufficient_material(self):
        for fen in ["4k3/8/8/8/8/8/8/4K3 w - - 0 1", "4k3/8/8/8/8/8/8/2B1K3 w - - 0 1",
                    "4k3/8/8/8/8/8/8/1N2K3 w - - 0 1", "2b1k3/8/8/8/8/8/8/3BK3 w - - 0 1"]:
            with self.subTest(fen=fen):
                self.assertEqual(outcome(parse_fen(fen)).reason, "dead position (insufficient material)")
        for fen in ["3bk3/8/8/8/8/8/8/3BK3 w - - 0 1", "4k3/8/8/8/8/8/8/1NN1K3 w - - 0 1",
                    "4k3/8/8/8/8/8/P7/4K3 w - - 0 1"]:
            with self.subTest(fen=fen):
                self.assertIsNone(outcome(parse_fen(fen)))

    def test_repetition(self):
        shuffle = ["Nf3", "Nf6", "Ng1", "Ng8"]
        state = play(START_FEN, *shuffle)              # the start position for the second time
        self.assertIsNone(draw_claim(state))
        state = play(START_FEN, *(shuffle * 2))         # third time: a draw can be claimed
        self.assertEqual(draw_claim(state), "threefold repetition")
        self.assertIsNone(outcome(state))
        state = play(START_FEN, *(shuffle * 4))         # fifth time: the game is drawn
        self.assertEqual(outcome(state).reason, "fivefold repetition")

    def test_restore_keeps_repetitions(self):
        shuffle = ["Nf3", "Nf6", "Ng1", "Ng8"]
        fens, state = [START_FEN], parse_fen(START_FEN)
        for m in shuffle * 2:
            state = apply_move(state, parse_move(state, m))
            fens.append(rules.to_fen(state))
        self.assertEqual(rules.restore(fens).keys, state.keys)

    def test_fifty_and_seventy_five_moves(self):
        state = play("4k3/8/8/8/8/8/8/R3K3 w - - 99 80", "Ra2")
        self.assertEqual(draw_claim(state), "fifty-move rule")
        self.assertIsNone(outcome(state))
        state = play("4k3/8/8/8/8/8/P7/R3K3 w - - 99 80", "a3")
        self.assertIsNone(draw_claim(state))
        state = play("4k3/8/8/8/8/8/8/R3K3 w - - 149 80", "Ra2")
        self.assertEqual(outcome(state).reason, "75-move rule")
        # Checkmate on the 75th move counts as checkmate.
        state = play("6k1/5ppp/8/8/8/8/8/R5K1 w - - 149 80", "Ra8")
        self.assertEqual(outcome(state).reason, "checkmate")


class TestFen(unittest.TestCase):
    def test_round_trip(self):
        for fen, _ in PERFT:
            self.assertEqual(rules.to_fen(parse_fen(fen)), fen)

    def test_counters(self):
        state = play(START_FEN, "Nf3", "Nf6", "e4")
        self.assertTrue(rules.to_fen(state).endswith(" 0 2"))
        state = play(START_FEN, "Nf3", "Nf6", "Ng1")
        self.assertTrue(rules.to_fen(state).endswith(" 3 2"))

    def test_invalid(self):
        bad = [
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1",            # 7 ranks
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",   # side
            "rnbq1bnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ - 0 1",     # no black king
            "4k3/8/8/8/8/8/8/4K2R w Kk - 0 1",                            # castling right without rook
            "4k3/8/8/8/8/8/8/4K2r b - - 0 1",                             # white in check, black to move
            "P3k3/8/8/8/8/8/8/4K3 w - - 0 1",                             # pawn on rank 8
            "4k3/8/8/8/8/8/8/4R1K1 w - - 0 1",                            # black in check, white to move
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e3 0 1",  # bad en passant square
        ]
        for fen in bad:
            with self.subTest(fen=fen):
                with self.assertRaises(InvalidPosition):
                    parse_fen(fen)


if __name__ == "__main__":
    unittest.main()
