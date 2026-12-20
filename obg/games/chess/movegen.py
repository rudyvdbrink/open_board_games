# Vendored unchanged from chess-perft, https://github.com/Wasserpuncher/chess-perft
# (commit bb51847678530b6610ca9bd66ff46f4f5c3da7a0, file chess_perft.py).
#
# MIT License
#
# Copyright (c) 2026 Kai Pfister
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

#!/usr/bin/env python3
"""chess_perft - a legal chess move generator verified by perft node counts.

Pure standard-library Python.  The whole point of this module is *correctness*:
the move generator is proven right by reproducing the canonical, published
perft numbers (Chess Programming Wiki, "Perft Results") to the last digit.

Board representation is 0x88 (a 128-entry mailbox).  A square is on the board
iff ``sq & 0x88 == 0``.  ``sq = rank * 16 + file`` with rank 0 == rank "1" and
file 0 == file "a".

Usage:
    python chess_perft.py "<FEN>" <depth>
    python chess_perft.py --divide "<FEN>" <depth>
"""

from __future__ import annotations

import sys

# ---------------------------------------------------------------------------
# Piece encoding
# ---------------------------------------------------------------------------
# White pieces: 1..6.  Black pieces: 9..14 (white | 8).
# type = code & 7 ; color = code >> 3 (0 = white, 1 = black).
EMPTY = 0
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6

WP, WN, WB, WR, WQ, WK = 1, 2, 3, 4, 5, 6
BP, BN, BB, BR, BQ, BK = 9, 10, 11, 12, 13, 14

WHITE, BLACK = 0, 1

PIECE_FROM_CHAR = {
    "P": WP, "N": WN, "B": WB, "R": WR, "Q": WQ, "K": WK,
    "p": BP, "n": BN, "b": BB, "r": BR, "q": BQ, "k": BK,
}
CHAR_FROM_PIECE = {v: k for k, v in PIECE_FROM_CHAR.items()}

# ---------------------------------------------------------------------------
# 0x88 geometry
# ---------------------------------------------------------------------------
KNIGHT_OFFSETS = (33, 31, 18, 14, -33, -31, -18, -14)
KING_OFFSETS = (16, -16, 1, -1, 17, 15, -15, -17)
BISHOP_DIRS = (17, 15, -15, -17)
ROOK_DIRS = (16, -16, 1, -1)

VALID_SQUARES = [s for s in range(128) if not (s & 0x88)]

# Castling right bits.
C_WK, C_WQ, C_BK, C_BQ = 1, 2, 4, 8

# Home squares (0x88 indices).
A1, E1, H1 = 0, 4, 7
A8, E8, H8 = 112, 116, 119

# Applying this mask on both the origin and destination of every move keeps
# castling rights consistent for king moves, rook moves and rook captures.
CASTLE_MASK = [15] * 128
CASTLE_MASK[A1] = 15 & ~C_WQ
CASTLE_MASK[H1] = 15 & ~C_WK
CASTLE_MASK[E1] = 15 & ~(C_WK | C_WQ)
CASTLE_MASK[A8] = 15 & ~C_BQ
CASTLE_MASK[H8] = 15 & ~C_BK
CASTLE_MASK[E8] = 15 & ~(C_BK | C_BQ)

# Move flags.
F_NORMAL = 0
F_DOUBLE = 1   # double pawn push (sets the en-passant target)
F_EP = 2       # en-passant capture
F_CASTLE = 3   # castling (king two-square move)
F_PROMO = 4    # promotion (promo field holds the new piece type)

NO_EP = -1


def sq_to_str(s: int) -> str:
    return "abcdefgh"[s & 7] + "12345678"[s >> 4]


def str_to_sq(text: str) -> int:
    return ("abcdefgh".index(text[0])) + (("12345678".index(text[1])) << 4)


def move_to_uci(move) -> str:
    frm, to, flag, promo = move
    s = sq_to_str(frm) + sq_to_str(to)
    if flag == F_PROMO:
        s += CHAR_FROM_PIECE[promo].lower()
    return s


class Board:
    """A chess position with 0x88 board, make/unmake and move generation."""

    __slots__ = ("board", "side", "ep", "castling", "king_sq", "pieces")

    def __init__(self):
        self.board = [EMPTY] * 128
        self.side = WHITE
        self.ep = NO_EP
        self.castling = 0
        self.king_sq = [-1, -1]
        # Occupied squares per color (sets, order irrelevant).
        self.pieces = [set(), set()]

    # -- FEN --------------------------------------------------------------
    @classmethod
    def from_fen(cls, fen: str) -> "Board":
        b = cls()
        parts = fen.split()
        if len(parts) < 4:
            raise ValueError("FEN needs at least 4 fields: %r" % fen)
        placement, active, castling, ep = parts[0], parts[1], parts[2], parts[3]

        rank = 7
        file = 0
        for ch in placement:
            if ch == "/":
                rank -= 1
                file = 0
            elif ch.isdigit():
                file += int(ch)
            else:
                piece = PIECE_FROM_CHAR[ch]
                s = rank * 16 + file
                b.board[s] = piece
                color = piece >> 3
                b.pieces[color].add(s)
                if (piece & 7) == KING:
                    b.king_sq[color] = s
                file += 1

        b.side = WHITE if active == "w" else BLACK

        rights = 0
        if "K" in castling:
            rights |= C_WK
        if "Q" in castling:
            rights |= C_WQ
        if "k" in castling:
            rights |= C_BK
        if "q" in castling:
            rights |= C_BQ
        b.castling = rights

        b.ep = NO_EP if ep == "-" else str_to_sq(ep)
        return b

    # -- attack detection -------------------------------------------------
    def attacked(self, target: int, by_color: int) -> bool:
        """Is ``target`` attacked by any piece of ``by_color``?"""
        board = self.board

        # Pawns.  A white pawn on t-15/t-17 attacks t; a black pawn on
        # t+15/t+17 attacks t.
        if by_color == WHITE:
            s = target - 15
            if not (s & 0x88) and board[s] == WP:
                return True
            s = target - 17
            if not (s & 0x88) and board[s] == WP:
                return True
        else:
            s = target + 15
            if not (s & 0x88) and board[s] == BP:
                return True
            s = target + 17
            if not (s & 0x88) and board[s] == BP:
                return True

        # Knights.
        kn = WN if by_color == WHITE else BN
        for d in KNIGHT_OFFSETS:
            s = target + d
            if not (s & 0x88) and board[s] == kn:
                return True

        # King.
        kg = WK if by_color == WHITE else BK
        for d in KING_OFFSETS:
            s = target + d
            if not (s & 0x88) and board[s] == kg:
                return True

        # Bishops / queens (diagonals).
        if by_color == WHITE:
            b_pc, q_pc = WB, WQ
        else:
            b_pc, q_pc = BB, BQ
        for d in BISHOP_DIRS:
            s = target + d
            while not (s & 0x88):
                p = board[s]
                if p:
                    if p == b_pc or p == q_pc:
                        return True
                    break
                s += d

        # Rooks / queens (orthogonals).
        r_pc = WR if by_color == WHITE else BR
        for d in ROOK_DIRS:
            s = target + d
            while not (s & 0x88):
                p = board[s]
                if p:
                    if p == r_pc or p == q_pc:
                        return True
                    break
                s += d

        return False

    # -- pseudo-legal move generation ------------------------------------
    def generate_pseudo(self):
        board = self.board
        color = self.side
        moves = []
        add = moves.append

        if color == WHITE:
            forward, start_rank, promo_rank = 16, 1, 7
            cap_dirs = (15, 17)
            own_pawn = WP
        else:
            forward, start_rank, promo_rank = -16, 6, 0
            cap_dirs = (-15, -17)
            own_pawn = BP

        ep = self.ep

        for frm in self.pieces[color]:
            piece = board[frm]
            ptype = piece & 7

            if ptype == PAWN:
                # Single push.
                to = frm + forward
                if board[to] == EMPTY:
                    if (to >> 4) == promo_rank:
                        add((frm, to, F_PROMO, QUEEN))
                        add((frm, to, F_PROMO, ROOK))
                        add((frm, to, F_PROMO, BISHOP))
                        add((frm, to, F_PROMO, KNIGHT))
                    else:
                        add((frm, to, F_NORMAL, 0))
                        # Double push.
                        if (frm >> 4) == start_rank:
                            to2 = to + forward
                            if board[to2] == EMPTY:
                                add((frm, to2, F_DOUBLE, 0))
                # Captures.
                for d in cap_dirs:
                    to = frm + d
                    if to & 0x88:
                        continue
                    tp = board[to]
                    if tp and (tp >> 3) != color:
                        if (to >> 4) == promo_rank:
                            add((frm, to, F_PROMO, QUEEN))
                            add((frm, to, F_PROMO, ROOK))
                            add((frm, to, F_PROMO, BISHOP))
                            add((frm, to, F_PROMO, KNIGHT))
                        else:
                            add((frm, to, F_NORMAL, 0))
                    elif to == ep and ep != NO_EP:
                        add((frm, to, F_EP, 0))

            elif ptype == KNIGHT:
                for d in KNIGHT_OFFSETS:
                    to = frm + d
                    if to & 0x88:
                        continue
                    tp = board[to]
                    if tp == EMPTY or (tp >> 3) != color:
                        add((frm, to, F_NORMAL, 0))

            elif ptype == KING:
                for d in KING_OFFSETS:
                    to = frm + d
                    if to & 0x88:
                        continue
                    tp = board[to]
                    if tp == EMPTY or (tp >> 3) != color:
                        add((frm, to, F_NORMAL, 0))
                self._gen_castles(add)

            else:
                # Sliding pieces.
                if ptype == BISHOP:
                    dirs = BISHOP_DIRS
                elif ptype == ROOK:
                    dirs = ROOK_DIRS
                else:  # QUEEN
                    dirs = KING_OFFSETS
                for d in dirs:
                    to = frm + d
                    while not (to & 0x88):
                        tp = board[to]
                        if tp == EMPTY:
                            add((frm, to, F_NORMAL, 0))
                        else:
                            if (tp >> 3) != color:
                                add((frm, to, F_NORMAL, 0))
                            break
                        to += d

        return moves

    def _gen_castles(self, add):
        board = self.board
        color = self.side
        opp = color ^ 1
        rights = self.castling

        if color == WHITE:
            if rights & C_WK:
                # e1->g1: f1,g1 empty; e1,f1,g1 not attacked; rook on h1.
                if (board[5] == EMPTY and board[6] == EMPTY
                        and board[H1] == WR
                        and not self.attacked(4, opp)
                        and not self.attacked(5, opp)
                        and not self.attacked(6, opp)):
                    add((4, 6, F_CASTLE, 0))
            if rights & C_WQ:
                # e1->c1: b1,c1,d1 empty; e1,d1,c1 not attacked; rook on a1.
                if (board[1] == EMPTY and board[2] == EMPTY and board[3] == EMPTY
                        and board[A1] == WR
                        and not self.attacked(4, opp)
                        and not self.attacked(3, opp)
                        and not self.attacked(2, opp)):
                    add((4, 2, F_CASTLE, 0))
        else:
            if rights & C_BK:
                if (board[117] == EMPTY and board[118] == EMPTY
                        and board[H8] == BR
                        and not self.attacked(116, opp)
                        and not self.attacked(117, opp)
                        and not self.attacked(118, opp)):
                    add((116, 118, F_CASTLE, 0))
            if rights & C_BQ:
                if (board[113] == EMPTY and board[114] == EMPTY
                        and board[115] == EMPTY
                        and board[A8] == BR
                        and not self.attacked(116, opp)
                        and not self.attacked(115, opp)
                        and not self.attacked(114, opp)):
                    add((116, 114, F_CASTLE, 0))

    # -- make / unmake ----------------------------------------------------
    def make(self, move):
        board = self.board
        color = self.side
        opp = color ^ 1
        frm, to, flag, promo = move
        piece = board[frm]

        captured = board[to]
        cap_sq = to
        # Undo record captures everything needed to restore the position.
        undo = (captured, cap_sq, self.ep, self.castling, self.king_sq[color])

        own = self.pieces[color]
        enemy = self.pieces[opp]

        # Move the piece off its origin.
        board[frm] = EMPTY
        own.discard(frm)

        if flag == F_EP:
            # Remove the pawn that is captured en passant.
            capsq = to - 16 if color == WHITE else to + 16
            captured = board[capsq]
            cap_sq = capsq
            board[capsq] = EMPTY
            enemy.discard(capsq)
            undo = (captured, cap_sq, undo[2], undo[3], undo[4])
            board[to] = piece
            own.add(to)
            new_ep = NO_EP
        elif flag == F_PROMO:
            if captured:
                enemy.discard(to)
            board[to] = (color << 3) | promo
            own.add(to)
            new_ep = NO_EP
        elif flag == F_CASTLE:
            if captured:  # never happens, but keep sets consistent
                enemy.discard(to)
            board[to] = piece
            own.add(to)
            self.king_sq[color] = to
            # Move the rook.
            if to == 6:      # white king side
                board[7] = EMPTY; board[5] = WR; own.discard(7); own.add(5)
            elif to == 2:    # white queen side
                board[0] = EMPTY; board[3] = WR; own.discard(0); own.add(3)
            elif to == 118:  # black king side
                board[119] = EMPTY; board[117] = BR; own.discard(119); own.add(117)
            elif to == 114:  # black queen side
                board[112] = EMPTY; board[115] = BR; own.discard(112); own.add(115)
            new_ep = NO_EP
        else:
            if captured:
                enemy.discard(to)
            board[to] = piece
            own.add(to)
            if (piece & 7) == KING:
                self.king_sq[color] = to
            new_ep = (frm + to) // 2 if flag == F_DOUBLE else NO_EP

        self.castling = self.castling & CASTLE_MASK[frm] & CASTLE_MASK[to]
        self.ep = new_ep
        self.side = opp
        return undo

    def unmake(self, move, undo):
        captured, cap_sq, prev_ep, prev_castling, prev_king = undo
        frm, to, flag, promo = move
        self.side ^= 1
        color = self.side
        opp = color ^ 1
        board = self.board
        own = self.pieces[color]
        enemy = self.pieces[opp]

        self.ep = prev_ep
        self.castling = prev_castling
        self.king_sq[color] = prev_king

        if flag == F_EP:
            piece = board[to]
            board[frm] = piece
            own.add(frm)
            board[to] = EMPTY
            own.discard(to)
            board[cap_sq] = captured
            enemy.add(cap_sq)
        elif flag == F_PROMO:
            board[frm] = (color << 3) | PAWN
            own.add(frm)
            board[to] = captured
            own.discard(to)
            if captured:
                enemy.add(to)
        elif flag == F_CASTLE:
            piece = board[to]
            board[frm] = piece
            own.add(frm)
            board[to] = EMPTY
            own.discard(to)
            if to == 6:
                board[5] = EMPTY; board[7] = WR; own.discard(5); own.add(7)
            elif to == 2:
                board[3] = EMPTY; board[0] = WR; own.discard(3); own.add(0)
            elif to == 118:
                board[117] = EMPTY; board[119] = BR; own.discard(117); own.add(119)
            elif to == 114:
                board[115] = EMPTY; board[112] = BR; own.discard(115); own.add(112)
        else:
            piece = board[to]
            board[frm] = piece
            own.add(frm)
            board[to] = captured
            own.discard(to)
            if captured:
                enemy.add(to)

    # -- legal moves ------------------------------------------------------
    def generate_legal(self):
        legal = []
        side = self.side
        for m in self.generate_pseudo():
            undo = self.make(m)
            if not self.attacked(self.king_sq[side], self.side):
                legal.append(m)
            self.unmake(m, undo)
        return legal

    # -- perft ------------------------------------------------------------
    def perft(self, depth: int) -> int:
        if depth == 0:
            return 1
        nodes = 0
        side = self.side
        moves = self.generate_pseudo()
        if depth == 1:
            for m in moves:
                undo = self.make(m)
                if not self.attacked(self.king_sq[side], self.side):
                    nodes += 1
                self.unmake(m, undo)
            return nodes
        for m in moves:
            undo = self.make(m)
            if not self.attacked(self.king_sq[side], self.side):
                nodes += self.perft(depth - 1)
            self.unmake(m, undo)
        return nodes

    def perft_divide(self, depth: int):
        """Return (list of (uci, nodes), total) for the top-level moves."""
        results = []
        total = 0
        side = self.side
        for m in self.generate_pseudo():
            undo = self.make(m)
            if not self.attacked(self.king_sq[side], self.side):
                n = 1 if depth <= 1 else self.perft(depth - 1)
                results.append((move_to_uci(m), n))
                total += n
            self.unmake(m, undo)
        results.sort()
        return results, total


def perft(board: Board, depth: int) -> int:
    return board.perft(depth)


def _main(argv):
    args = list(argv)
    divide = False
    if args and args[0] == "--divide":
        divide = True
        args = args[1:]
    if len(args) != 2:
        prog = "chess_perft.py"
        sys.stderr.write(
            "usage: python %s [--divide] \"<FEN>\" <depth>\n" % prog)
        return 2
    fen, depth_s = args
    depth = int(depth_s)
    board = Board.from_fen(fen)
    if divide:
        results, total = board.perft_divide(depth)
        for uci, n in results:
            print("%s: %d" % (uci, n))
        print("Total: %d" % total)
    else:
        print(board.perft(depth))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
