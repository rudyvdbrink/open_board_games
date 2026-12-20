"""Mühle (Nine Men's Morris) rules, as in the tournament rules.

The federation's own text (WMD) could not be found; these rules follow the
tournament rules as secondary sources describe them (German Wikipedia,
Deep Mühle, spielregeln.de):

- Each player has 9 pieces; White starts. Players first place their pieces one
  at a time on empty points, then move a piece along a line to an adjacent
  empty point. A player with exactly 3 pieces may jump to any empty point.
- Three own pieces in a line form a mill. Who closes a mill removes one
  opponent piece (one piece, also when two mills close at once). A piece in a
  mill may only be removed if all opponent pieces stand in mills.
- A player with fewer than 3 pieces, or who cannot move, loses.
- The game is drawn when a position occurs for the third time, or after 20
  moves by each player (40 in all) without a mill.

Points are named by column a to g and row 1 to 7, as in "a1", "d2" or "g7".
Notation: place "d1"; move "d1-d2" (a jump is written the same way); after a
move that closes a mill add the piece to remove: "d1xa4" or "d1-d2xa4".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache

from ..base import IllegalAction, InvalidPosition, Outcome

ROLES = ("white", "black")
NAMES = ("White", "Black")
PIECES = 9
QUIET_LIMIT = 40          # plies without a mill: 20 moves by each player

POINTS = ("a1", "d1", "g1", "b2", "d2", "f2", "c3", "d3", "e3", "a4", "b4", "c4",
          "e4", "f4", "g4", "c5", "d5", "e5", "b6", "d6", "f6", "a7", "d7", "g7")
INDEX = {p: i for i, p in enumerate(POINTS)}
LINES = (("a7", "d7", "g7"), ("b6", "d6", "f6"), ("c5", "d5", "e5"), ("a4", "b4", "c4"),
         ("e4", "f4", "g4"), ("c3", "d3", "e3"), ("b2", "d2", "f2"), ("a1", "d1", "g1"),
         ("a1", "a4", "a7"), ("b2", "b4", "b6"), ("c3", "c4", "c5"), ("d1", "d2", "d3"),
         ("d5", "d6", "d7"), ("e3", "e4", "e5"), ("f2", "f4", "f6"), ("g1", "g4", "g7"))
MILLS = tuple(tuple(INDEX[p] for p in line) for line in LINES)
MILLS_AT = tuple(tuple(m for m in MILLS if i in m) for i in range(24))
NEIGHBORS = tuple(tuple(sorted({j for m in MILLS for k, j in enumerate(m)
                                if i in m and abs(m.index(i) - k) == 1}))
                  for i in range(24))


@dataclass(frozen=True)
class MState:
    """A Mühle position.

    board: 24 entries in POINTS order: 0 empty, 1 White, 2 Black.
    hand: (White, Black) pieces not yet placed.
    turn: 0 for White, 1 for Black.
    quiet: plies since the last mill was closed (or since the start).
    keys: the positions since the last placement or removal, current last (for repetition).
    """

    board: tuple
    hand: tuple = (PIECES, PIECES)
    turn: int = 0
    quiet: int = 0
    keys: tuple = ()


def key(state: MState) -> str:
    return "".join(".WB"[v] for v in state.board) + "wb"[state.turn]


def start_state() -> MState:
    s = MState((0,) * 24)
    return replace(s, keys=(key(s),))


def count(state: MState, side: int) -> int:
    return state.board.count(side + 1)


def in_mill(board: tuple, i: int) -> bool:
    return any(all(board[j] == board[i] for j in m) for m in MILLS_AT[i])


def closes_mill(board: tuple, to: int, who: int) -> bool:
    return any(all(board[j] == who for j in m) for m in MILLS_AT[to])


def removable(board: tuple, victim: int) -> list[int]:
    """Return the opponent pieces that may be removed: those outside mills, or any if all stand in mills."""
    theirs = [i for i in range(24) if board[i] == victim]
    free = [i for i in theirs if not in_mill(board, i)]
    return free or theirs


@lru_cache(maxsize=256)
def legal(state: MState) -> tuple:
    """Return the legal actions as (from, to, remove) tuples of point indexes (from and remove may be None)."""
    me = state.turn + 1
    board = state.board
    empty = [i for i in range(24) if not board[i]]
    if state.hand[state.turn]:
        steps = [(None, t) for t in empty]
    else:
        mine = [i for i in range(24) if board[i] == me]
        jumping = len(mine) == 3
        steps = [(f, t) for f in mine for t in (empty if jumping else NEIGHBORS[f]) if not board[t]]
    out = []
    for f, t in steps:
        b = list(board)
        if f is not None:
            b[f] = 0
        b[t] = me
        if closes_mill(b, t, me):
            victims = removable(tuple(b), 3 - me)
            out += [(f, t, r) for r in victims] or [(f, t, None)]
        else:
            out.append((f, t, None))
    return tuple(out)


def notation(action: tuple) -> str:
    f, t, r = action
    text = POINTS[t] if f is None else f"{POINTS[f]}-{POINTS[t]}"
    return text + (f"x{POINTS[r]}" if r is not None else "")


def legal_actions(state: MState) -> list[str]:
    return sorted(notation(a) for a in legal(state))


ACTION_RE = re.compile(r"^([a-g][1-7])(?:[-:]?([a-g][1-7]))?(?:x([a-g][1-7]))?$")


def parse_action(state: MState, text: str) -> tuple:
    if not isinstance(text, str):
        raise IllegalAction("A move must be text, such as 'd1', 'd1-d2' or 'd1-d2xa4'.")
    s = re.sub(r"\s+", "", text.lower())
    m = ACTION_RE.match(s)
    if not m or any(p and p not in INDEX for p in m.groups()):
        raise IllegalAction(f"'{text}' cannot be read. Write a placement such as 'd1', a move such as 'd1-d2', "
                            "and add 'x' and a point to remove a piece after a mill: 'd1-d2xa4'. Points are "
                            + ", ".join(POINTS) + ".")
    a, b, r = m.groups()
    f, t = (None, INDEX[a]) if b is None else (INDEX[a], INDEX[b])
    r = INDEX[r] if r else None
    actions = legal(state)
    if (f, t, r) in actions:
        return (f, t, r)
    name = NAMES[state.turn]
    placing = state.hand[state.turn] > 0
    if placing and f is not None:
        raise IllegalAction(f"{name} still has {state.hand[state.turn]} pieces to place: write the point only, such as 'd1'.")
    if not placing and f is None:
        raise IllegalAction(f"{name} has placed all pieces: move a piece, such as 'd1-d2'.")
    same = [x for x in actions if x[0] == f and x[1] == t]
    if not same:
        if f is not None and state.board[f] != state.turn + 1:
            raise IllegalAction(f"There is no {name} piece on {POINTS[f]}.")
        if state.board[t]:
            raise IllegalAction(f"{POINTS[t]} is not empty.")
        raise IllegalAction(f"{POINTS[f]} and {POINTS[t]} are not neighbors; {name} can only jump with 3 pieces.")
    if r is None:
        raise IllegalAction(f"'{text}' closes a mill: add the piece to remove, such as '{notation(same[0])}'.")
    if same[0][2] is None:
        raise IllegalAction(f"'{notation(same[0])}' does not close a mill, so no piece is removed.")
    raise IllegalAction(f"{POINTS[r]} cannot be removed. Remove one of: "
                        + ", ".join(POINTS[x[2]] for x in same) + " (pieces in a mill are protected while "
                        "the opponent has pieces outside mills).")


def apply(state: MState, action: tuple) -> MState:
    f, t, r = action
    me = state.turn + 1
    board = list(state.board)
    hand = list(state.hand)
    if f is None:
        hand[state.turn] -= 1
    else:
        board[f] = 0
    board[t] = me
    if r is not None:
        board[r] = 0
    new = MState(tuple(board), tuple(hand), 1 - state.turn, 0 if r is not None else state.quiet + 1)
    k = key(new)
    irreversible = f is None or r is not None
    return replace(new, keys=(k,) if irreversible else state.keys + (k,))


def outcome(state: MState) -> Outcome | None:
    for side in (0, 1):
        if count(state, side) + state.hand[side] < 3:
            winner = ROLES[1 - side]
            return Outcome("1-0" if winner == "white" else "0-1", winner, f"{ROLES[side]} has fewer than 3 pieces")
    if not legal(state):
        winner = ROLES[1 - state.turn]
        return Outcome("1-0" if winner == "white" else "0-1", winner, f"{ROLES[state.turn]} cannot move")
    if state.keys.count(state.keys[-1]) >= 3:
        return Outcome("1/2-1/2", None, "threefold repetition")
    if state.quiet >= QUIET_LIMIT:
        return Outcome("1/2-1/2", None, "20 moves by each player without a mill")
    return None


# -- text form -----------------------------------------------------------------

def dump(state: MState) -> str:
    def side(v: int) -> str:
        return ",".join(POINTS[i] for i in range(24) if state.board[i] == v) or "-"
    return (f"white={side(1)} black={side(2)} hand={state.hand[0]},{state.hand[1]} "
            f"turn={ROLES[state.turn]} quiet={state.quiet}")


def load(text: str) -> MState:
    if not isinstance(text, str):
        raise InvalidPosition("A Mühle position must be text.")
    fields = dict(part.split("=", 1) for part in text.split() if "=" in part)
    missing = [k for k in ("white", "black", "hand", "turn") if k not in fields]
    if missing:
        raise InvalidPosition(f"Missing fields: {', '.join(missing)}. Example: {dump(start_state())}")
    board = [0] * 24
    for v, k in ((1, "white"), (2, "black")):
        if fields[k] == "-":
            continue
        for p in fields[k].split(","):
            if p not in INDEX:
                raise InvalidPosition(f"Unknown point {p!r}. Points are {', '.join(POINTS)}.")
            if board[INDEX[p]]:
                raise InvalidPosition(f"Point {p} is given twice.")
            board[INDEX[p]] = v
    try:
        hand = tuple(int(x) for x in fields["hand"].split(","))
        turn = ROLES.index(fields["turn"])
        quiet = int(fields.get("quiet", "0"))
    except ValueError as e:
        raise InvalidPosition(f"The Mühle position cannot be read: {e}") from e
    if len(hand) != 2 or any(not 0 <= h <= PIECES for h in hand):
        raise InvalidPosition("hand gives the pieces still to place for White and Black, each 0 to 9.")
    for side in (0, 1):
        if board.count(side + 1) + hand[side] > PIECES:
            raise InvalidPosition(f"{NAMES[side]} has more than {PIECES} pieces.")
    if quiet < 0:
        raise InvalidPosition("quiet must be 0 or more.")
    state = MState(tuple(board), hand, turn, quiet)
    return replace(state, keys=(key(state),))


def restore(positions: list[str]) -> MState:
    """Return the state at the last position, with the repetition history of the
    positions since the last placement or removal."""
    states = [load(p) for p in positions]
    last = states[-1]
    keys = [key(last)]
    for prev in reversed(states[:-1]):
        if prev.hand != last.hand or sum(1 for v in prev.board if v) != sum(1 for v in last.board if v):
            break
        keys.insert(0, key(prev))
    return replace(last, keys=tuple(keys))


ROWS = (
    "{a7}-----------{d7}-----------{g7}",
    "|           |           |",
    "|   {b6}-------{d6}-------{f6}   |",
    "|   |       |       |   |",
    "|   |   {c5}---{d5}---{e5}   |   |",
    "|   |   |       |   |   |",
    "{a4}---{b4}---{c4}       {e4}---{f4}---{g4}",
    "|   |   |       |   |   |",
    "|   |   {c3}---{d3}---{e3}   |   |",
    "|   |       |       |   |",
    "|   {b2}-------{d2}-------{f2}   |",
    "|           |           |",
    "{a1}-----------{d1}-----------{g1}",
)


def describe(state: MState) -> str:
    cells = {p: ".WB"[state.board[i]] for p, i in INDEX.items()}
    lines = []
    for n, row in enumerate(ROWS):
        label = str(7 - n // 2) if n % 2 == 0 else " "
        lines.append(f"{label}  {row.format(**cells)}")
    lines.append("   a   b   c   d   e   f   g")
    lines.append("")
    lines.append("W is a White piece, B a Black piece, . an empty point.")
    for side in (0, 1):
        on, hand = count(state, side), state.hand[side]
        stage = ("placing" if hand else "jumping: may move to any empty point" if on == 3 else "moving")
        lines.append(f"{NAMES[side]}: {on} on the board, {hand} to place ({stage}).")
    lines.append(f"{NAMES[state.turn]} to move. Moves without a mill: {state.quiet} of {QUIET_LIMIT} "
                 f"(then the game is a draw).")
    lines.append("Write a placement as 'd1', a move as 'd1-d2'; after closing a mill add the piece to "
                 "remove: 'd1xa4' or 'd1-d2xa4'.")
    return "\n".join(lines)
