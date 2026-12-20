"""Chess rules on top of the vendored move generator (movegen.py).

movegen.py finds the legal moves. This module adds what a full game needs:
FEN with move counters, SAN (standard algebraic notation, such as "Nf3"),
reading moves in the forms that players write, check, checkmate, stalemate,
and the draw rules (insufficient material, fifty moves, threefold repetition).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import movegen as mg
from ..base import IllegalAction, InvalidPosition, Outcome

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
DRAW = "1/2-1/2"

ROLES = ("white", "black")
COLOR_NAMES = ("White", "Black")
FILES = "abcdefgh"
RANKS = "12345678"

LETTERS = {mg.KNIGHT: "N", mg.BISHOP: "B", mg.ROOK: "R", mg.QUEEN: "Q", mg.KING: "K"}
TYPES = {"N": mg.KNIGHT, "B": mg.BISHOP, "R": mg.ROOK, "Q": mg.QUEEN, "K": mg.KING, "P": mg.PAWN}
PIECE_NAMES = {mg.PAWN: "pawn", mg.KNIGHT: "knight", mg.BISHOP: "bishop",
               mg.ROOK: "rook", mg.QUEEN: "queen", mg.KING: "king"}

# Moves that players write. Trailing check marks and comments are removed first.
SAN_RE = re.compile(r"^([NBRQK])?([a-h])?([1-8])?(x)?([a-h][1-8])(?:=?([NBRQ]))?$")
COORD_RE = re.compile(r"^[KQRBNP]?([a-h][1-8])[-x:]?([a-h][1-8])(?:=?([qrbnQRBN]))?$")
CASTLES = {"O-O": 6, "OO": 6, "O-O-O": 2, "OOO": 2}


def file_of(sq: int) -> int:
    return sq & 7


def rank_of(sq: int) -> int:
    return sq >> 4


@dataclass(eq=False)
class ChessState:
    """A chess position with its move counters and repetition history.

    board: the movegen board (side to move, castling rights, en passant).
    halfmove: plies since the last capture or pawn move (fifty-move rule).
    fullmove: the move number, which goes up after each Black move.
    keys: position keys since the last capture or pawn move, current last.
    """

    board: mg.Board
    halfmove: int
    fullmove: int
    keys: tuple = ()
    _legal: list | None = field(default=None, repr=False)

    def legal(self) -> list:
        """Return the legal moves as movegen tuples (from, to, flag, promo)."""
        if self._legal is None:
            self._legal = self.board.generate_legal()
        return self._legal

    @property
    def side(self) -> int:
        return self.board.side

    def in_check(self) -> bool:
        b = self.board
        return b.attacked(b.king_sq[b.side], b.side ^ 1)


# -- positions ---------------------------------------------------------------

def copy_board(b: mg.Board) -> mg.Board:
    n = mg.Board()
    n.board = b.board[:]
    n.side = b.side
    n.ep = b.ep
    n.castling = b.castling
    n.king_sq = b.king_sq[:]
    n.pieces = [set(b.pieces[0]), set(b.pieces[1])]
    return n


def placement(b: mg.Board) -> str:
    rows = []
    for r in range(7, -1, -1):
        row, empty = "", 0
        for f in range(8):
            p = b.board[r * 16 + f]
            if p:
                if empty:
                    row += str(empty)
                    empty = 0
                row += mg.CHAR_FROM_PIECE[p]
            else:
                empty += 1
        if empty:
            row += str(empty)
        rows.append(row)
    return "/".join(rows)


def castling_text(rights: int) -> str:
    text = "".join(ch for bit, ch in ((mg.C_WK, "K"), (mg.C_WQ, "Q"), (mg.C_BK, "k"), (mg.C_BQ, "q"))
                   if rights & bit)
    return text or "-"


def position_key(state: ChessState) -> str:
    """Return the key that decides if two positions are the same (for repetition).

    The en passant square only counts when an en passant capture is legal.
    """
    b = state.board
    ep = "-"
    if b.ep != mg.NO_EP and any(m[2] == mg.F_EP for m in state.legal()):
        ep = mg.sq_to_str(b.ep)
    return f"{placement(b)} {'wb'[b.side]} {castling_text(b.castling)} {ep}"


def to_fen(state: ChessState) -> str:
    b = state.board
    ep = mg.sq_to_str(b.ep) if b.ep != mg.NO_EP else "-"
    return (f"{placement(b)} {'wb'[b.side]} {castling_text(b.castling)} {ep} "
            f"{state.halfmove} {state.fullmove}")


def parse_fen(fen: str) -> ChessState:
    """Return the position of a FEN string. Raise InvalidPosition if it is not a legal position."""
    if not isinstance(fen, str):
        raise InvalidPosition("A FEN must be a string.")
    parts = fen.split()
    if len(parts) not in (4, 6):
        raise InvalidPosition(f"A FEN has 6 fields (or 4 without the move counters), not {len(parts)}: {fen!r}")
    place, side, castling, ep = parts[:4]
    half, full = (parts[4], parts[5]) if len(parts) == 6 else ("0", "1")

    rows = place.split("/")
    if len(rows) != 8:
        raise InvalidPosition(f"The board part of a FEN has 8 ranks, not {len(rows)}.")
    for row in rows:
        count = 0
        for ch in row:
            if ch in "12345678":
                count += int(ch)
            elif ch in mg.PIECE_FROM_CHAR:
                count += 1
            else:
                raise InvalidPosition(f"Unknown character {ch!r} in the FEN board.")
        if count != 8:
            raise InvalidPosition(f"The FEN rank {row!r} does not have 8 squares.")
    if side not in ("w", "b"):
        raise InvalidPosition("The side to move must be 'w' or 'b'.")
    if castling != "-" and (not set(castling) <= set("KQkq") or len(set(castling)) != len(castling)):
        raise InvalidPosition(f"Castling rights must be '-' or letters from KQkq, not {castling!r}.")
    if ep != "-" and not re.fullmatch(r"[a-h][36]", ep):
        raise InvalidPosition(f"The en passant square must be '-' or a square on rank 3 or 6, not {ep!r}.")
    if not (half.isdigit() and full.isdigit()) or int(full) < 1:
        raise InvalidPosition("The move counters must be whole numbers, and the move number at least 1.")

    b = mg.Board.from_fen(" ".join((place, side, castling, ep)))
    for color in (mg.WHITE, mg.BLACK):
        kings = [s for s in b.pieces[color] if b.board[s] & 7 == mg.KING]
        if len(kings) != 1:
            raise InvalidPosition(f"{COLOR_NAMES[color]} must have exactly one king.")
        if any(b.board[s] & 7 == mg.PAWN and rank_of(s) in (0, 7) for s in b.pieces[color]):
            raise InvalidPosition("Pawns cannot stand on the first or last rank.")
    if b.attacked(b.king_sq[b.side ^ 1], b.side):
        raise InvalidPosition(f"{COLOR_NAMES[b.side ^ 1]} is in check, but it is not their move.")
    homes = {mg.C_WK: (mg.E1, mg.WK, mg.H1, mg.WR), mg.C_WQ: (mg.E1, mg.WK, mg.A1, mg.WR),
             mg.C_BK: (mg.E8, mg.BK, mg.H8, mg.BR), mg.C_BQ: (mg.E8, mg.BK, mg.A8, mg.BR)}
    for bit, (king_sq, king, rook_sq, rook) in homes.items():
        if b.castling & bit and (b.board[king_sq] != king or b.board[rook_sq] != rook):
            raise InvalidPosition(f"Castling right {castling_text(bit)} needs the king and rook on their start squares.")
    if b.ep != mg.NO_EP:
        if b.side == mg.WHITE:
            ok = rank_of(b.ep) == 5 and b.board[b.ep - 16] == mg.BP and not b.board[b.ep] and not b.board[b.ep + 16]
        else:
            ok = rank_of(b.ep) == 2 and b.board[b.ep + 16] == mg.WP and not b.board[b.ep] and not b.board[b.ep - 16]
        if not ok:
            raise InvalidPosition(f"The en passant square {ep} does not match a pawn that just moved two squares.")

    state = ChessState(b, int(half), int(full))
    state.keys = (position_key(state),)
    return state


# -- moves -----------------------------------------------------------------

def apply_move(state: ChessState, move: tuple) -> ChessState:
    """Return the position after a legal move. The given state does not change."""
    frm, to, flag, _ = move
    old = state.board
    reset = old.board[frm] & 7 == mg.PAWN or old.board[to] != mg.EMPTY or flag == mg.F_EP
    b = copy_board(old)
    b.make(move)
    new = ChessState(b, 0 if reset else state.halfmove + 1,
                     state.fullmove + (1 if old.side == mg.BLACK else 0))
    key = position_key(new)
    new.keys = (key,) if reset else state.keys + (key,)
    return new


def san(state: ChessState, move: tuple) -> str:
    """Return the SAN of a legal move, with + for check and # for checkmate."""
    b = state.board
    frm, to, flag, promo = move
    if flag == mg.F_CASTLE:
        text = "O-O" if file_of(to) == 6 else "O-O-O"
    else:
        ptype = b.board[frm] & 7
        capture = b.board[to] != mg.EMPTY or flag == mg.F_EP
        if ptype == mg.PAWN:
            text = (FILES[file_of(frm)] + "x" if capture else "") + mg.sq_to_str(to)
            if flag == mg.F_PROMO:
                text += "=" + LETTERS[promo]
        else:
            text = LETTERS[ptype]
            rivals = [m[0] for m in state.legal()
                      if m[1] == to and m[0] != frm and b.board[m[0]] & 7 == ptype]
            if rivals:
                if all(file_of(r) != file_of(frm) for r in rivals):
                    text += FILES[file_of(frm)]
                elif all(rank_of(r) != rank_of(frm) for r in rivals):
                    text += RANKS[rank_of(frm)]
                else:
                    text += mg.sq_to_str(frm)
            if capture:
                text += "x"
            text += mg.sq_to_str(to)
    undo = b.make(move)
    try:
        if b.attacked(b.king_sq[b.side], b.side ^ 1):
            text += "+" if b.generate_legal() else "#"
    finally:
        b.unmake(move, undo)
    return text


def _clean(text: str) -> str:
    s = text.strip()
    s = re.sub(r"^\d+\s*\.+\s*", "", s)          # a move number, such as "12." or "12..."
    s = re.sub(r"[+#!?]+$", "", s)                # check marks and comments
    s = re.sub(r"\s*\(?e\.?p\.?\)?$", "", s)      # "e.p." after an en passant capture
    s = s.replace(" ", "")
    if re.search(r"[18]=?[qrbn]$", s):           # a promotion written in lowercase
        s = s[:-1] + s[-1].upper()
    return s


def _san_forms(s: str) -> list[str]:
    forms = [s]
    if s[:1] in "nrqk":
        forms.append(s[0].upper() + s[1:])
    if s[:1] == "b":                               # a pawn on the b file, or a bishop
        forms.append("B" + s[1:])
    if s[:1] in "Pp" and len(s) > 1 and s[1] in FILES:
        forms.append(s[1:])
    return forms


def _find(state: ChessState, s: str, moves: list) -> tuple[list, str | None]:
    """Return the moves in `moves` that s can mean, and a hint when s is incomplete."""
    b = state.board
    castle = s.upper().replace("0", "O")
    if castle in CASTLES:
        return [m for m in moves if m[2] == mg.F_CASTLE and file_of(m[1]) == CASTLES[castle]], None

    m = COORD_RE.match(s)
    if m:
        frm, to = mg.str_to_sq(m.group(1)), mg.str_to_sq(m.group(2))
        hits = [mv for mv in moves if mv[0] == frm and mv[1] == to]
        if hits and hits[0][2] == mg.F_PROMO:
            if not m.group(3):
                return [], (f"Say which piece the pawn becomes, such as {m.group(1)}{m.group(2)}q "
                            f"or {mg.sq_to_str(to)}=Q.")
            want = TYPES[m.group(3).upper()]
            return [mv for mv in hits if mv[3] == want], None
        if m.group(3):
            return [], None
        return hits, None

    for form in _san_forms(s):
        mm = SAN_RE.match(form)
        if not mm:
            continue
        letter, from_file, from_rank, _, dest, promo = mm.groups()
        ptype = TYPES[letter] if letter else mg.PAWN
        to = mg.str_to_sq(dest)
        hits, needs_promo = [], False
        for mv in moves:
            if mv[1] != to or b.board[mv[0]] & 7 != ptype or mv[2] == mg.F_CASTLE:
                continue
            if from_file and FILES[file_of(mv[0])] != from_file:
                continue
            if from_rank and RANKS[rank_of(mv[0])] != from_rank:
                continue
            if ptype == mg.PAWN and not from_file and file_of(mv[0]) != file_of(to):
                continue
            if mv[2] == mg.F_PROMO:
                if not promo:
                    needs_promo = True
                    continue
                if mv[3] != TYPES[promo]:
                    continue
            elif promo:
                continue
            hits.append(mv)
        if hits:
            return hits, None
        if needs_promo:
            return [], f"Say which piece the pawn becomes, such as {dest}=Q."
    return [], None


def parse_move(state: ChessState, text: str) -> tuple:
    """Return the legal move that a player's text means.

    Accepted forms: SAN ("e4", "Nf3", "exd5", "O-O", "e8=Q"), with or without
    check marks, and coordinates ("e2e4", "e2-e4", "g1f3", "e7e8q").
    Raise IllegalAction with an explanation if the text is not one legal move.
    """
    if not isinstance(text, str):
        raise IllegalAction("A move must be text, such as 'e4', 'Nf3' or 'e2e4'.")
    s = _clean(text)
    color = COLOR_NAMES[state.side]
    if not s:
        raise IllegalAction("The move is empty. Write a move such as 'e4', 'Nf3' or 'e2e4'.")
    hits, hint = _find(state, s, state.legal())
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        options = ", ".join(sorted(san(state, h) for h in hits))
        raise IllegalAction(f"'{text}' could mean more than one move: {options}. Write one of these.")
    if hint:
        raise IllegalAction(hint)
    reason = f"'{text}' is not a legal move for {color} in this position."
    if not (SAN_RE.match(s) or COORD_RE.match(s) or s.upper().replace("0", "O") in CASTLES
            or any(SAN_RE.match(f) for f in _san_forms(s))):
        reason = (f"'{text}' is not a move that can be read. Write SAN such as 'e4', 'Nf3', 'exd5', "
                  "'O-O', 'e8=Q', or coordinates such as 'e2e4'.")
    elif _find(state, s, state.board.generate_pseudo())[0]:
        reason += f" It would leave the {color} king in check."
    elif state.in_check():
        reason += f" {color} is in check, so the move must stop the check."
    raise IllegalAction(reason)


# -- game end ---------------------------------------------------------------

def insufficient_material(b: mg.Board) -> bool:
    """Return True if neither side can ever checkmate: only kings, or kings and one
    minor piece, or kings and bishops that all stand on squares of one color."""
    minors = []
    for color in (mg.WHITE, mg.BLACK):
        for s in b.pieces[color]:
            t = b.board[s] & 7
            if t in (mg.PAWN, mg.ROOK, mg.QUEEN):
                return False
            if t != mg.KING:
                minors.append((t, s))
    if len(minors) <= 1:
        return True
    return (all(t == mg.BISHOP for t, _ in minors)
            and len({(file_of(s) + rank_of(s)) % 2 for _, s in minors}) == 1)


def outcome(state: ChessState) -> Outcome | None:
    """Return the outcome if the position ends the game by itself (FIDE Laws of Chess).

    Checkmate and stalemate (5.1.1, 5.2.1); a dead position (5.2.2), here the
    cases where neither side has the material to checkmate; fivefold repetition
    (9.6.1); and 75 moves by each player without a capture or pawn move (9.6.2),
    unless the last move gave checkmate. Threefold repetition and the fifty-move
    rule do not end the game by themselves: the player to move can claim them
    (see draw_claim).
    """
    if not state.legal():
        if state.in_check():
            winner = ROLES[state.side ^ 1]
            return Outcome("1-0" if winner == "white" else "0-1", winner, "checkmate")
        return Outcome(DRAW, None, "stalemate")
    if insufficient_material(state.board):
        return Outcome(DRAW, None, "dead position (insufficient material)")
    if state.keys.count(state.keys[-1]) >= 5:
        return Outcome(DRAW, None, "fivefold repetition")
    if state.halfmove >= 150:
        return Outcome(DRAW, None, "75-move rule")
    return None


def draw_claim(state: ChessState) -> str | None:
    """Return the reason if the player to move can claim a draw now (FIDE 9.2, 9.3).

    Threefold repetition: this position has appeared at least three times, with
    the same player to move, castling rights and en passant possibilities.
    Fifty-move rule: the last 50 moves by each player had no capture and no pawn move.
    """
    if state.keys.count(state.keys[-1]) >= 3:
        return "threefold repetition"
    if state.halfmove >= 100:
        return "fifty-move rule"
    return None


def restore(fens: list[str]) -> ChessState:
    """Return the state at the last FEN, with its repetition history rebuilt
    from the positions since the last capture or pawn move."""
    last = parse_fen(fens[-1])
    recent = fens[-(last.halfmove + 1):-1]
    last.keys = tuple(position_key(parse_fen(f)) for f in recent) + last.keys
    return last


# -- text ------------------------------------------------------------------

SORT_ORDER = {"O": 0, "K": 1, "Q": 2, "R": 3, "B": 4, "N": 5}


def legal_sans(state: ChessState) -> list[str]:
    """Return the legal moves in SAN: castling, then king, queen, rook, bishop,
    knight and pawn moves, each group in alphabetical order."""
    moves = [san(state, m) for m in state.legal()]
    return sorted(moves, key=lambda t: (SORT_ORDER.get(t[0], 6), t))


def describe(state: ChessState) -> str:
    """Return a text diagram of the board with the FEN and the side to move."""
    b = state.board
    lines = ["    a b c d e f g h"]
    for r in range(7, -1, -1):
        cells = [mg.CHAR_FROM_PIECE[b.board[r * 16 + f]] if b.board[r * 16 + f] else "."
                 for f in range(8)]
        lines.append(f" {r + 1}  {' '.join(cells)}  {r + 1}")
    lines.append("    a b c d e f g h")
    lines.append("")
    lines.append("Uppercase letters are White pieces and lowercase letters are Black pieces: "
                 "K king, Q queen, R rook, B bishop, N knight, P pawn.")
    lines.append(f"FEN: {to_fen(state)}")
    color = COLOR_NAMES[state.side]
    if not state.legal():
        lines.append(f"{color} is checkmated." if state.in_check() else f"{color} has no legal move: stalemate.")
    else:
        lines.append(f"{color} to move, move {state.fullmove}." + (f" {color} is in check." if state.in_check() else ""))
    return "\n".join(lines)


def format_moves(start: ChessState, notations: list[str]) -> str:
    """Return moves with move numbers, such as "1. e4 e5 2. Nf3"."""
    number, side, out = start.fullmove, start.side, []
    for i, move in enumerate(notations):
        if side == mg.WHITE:
            out.append(f"{number}. {move}")
        else:
            out.append(f"{number}... {move}" if i == 0 else move)
            number += 1
        side ^= 1
    return " ".join(out)


def _tag(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def pgn(start: ChessState, notations: list[str], headers: dict, result: str | None) -> str:
    """Return the game as PGN text."""
    result = result or "*"
    tags = [("Event", headers.get("event", "open_board_games")),
            ("Site", headers.get("site", "open_board_games")),
            ("Date", headers.get("date", "????.??.??")),
            ("Round", headers.get("round", "-")),
            ("White", headers.get("white", "White")),
            ("Black", headers.get("black", "Black")),
            ("Result", result)]
    fen = to_fen(start)
    if fen != START_FEN:
        tags += [("SetUp", "1"), ("FEN", fen)]
    if headers.get("termination"):
        tags.append(("Termination", headers["termination"]))
    head = "\n".join(f'[{k} "{_tag(v)}"]' for k, v in tags)
    words = (format_moves(start, notations) + " " + result).split()
    lines, line = [], ""
    for w in words:
        if line and len(line) + 1 + len(w) > 79:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    lines.append(line)
    return head + "\n\n" + "\n".join(lines) + "\n"
