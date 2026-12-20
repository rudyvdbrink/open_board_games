"""Backgammon rules for a single game, with the doubling cube.

The rules follow the standard rules of backgammon (as published by the USBGF
and Backgammon Galore) and the WBGF tournament rules where they apply to a
single game. Optional money-game rules (the Jacoby rule, beavers, automatic
doubles) are not used.

Board: points are numbered 1 to 24 from White's side. White moves from 24
toward 1 and bears off from points 1 to 6; Black moves the other way. Players
write moves in their own numbering, where their home board is 1 to 6, the bar
is "bar" and bearing off is "off": "24/18 13/11", "bar/22 6/off", "6/2(2)".

A turn: the player may double before rolling (if the cube is in the middle or
theirs); the opponent then takes or passes. Then the dice are rolled and the
player plays the roll. When a player cannot double, the dice are rolled at
once. A roll that cannot be played passes the turn.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product

from ..base import IllegalAction, InvalidPosition, Outcome

ROLES = ("white", "black")
NAMES = ("White", "Black")
START = {24: 2, 13: 5, 8: 3, 6: 5}
BAR, OFF = 25, 0
PHASES = ("opening", "decide", "rolling", "take", "move", "over")
CUBE_ACTIONS = ("roll", "double", "take", "pass")
SYNONYMS = {"drop": "pass", "accept": "take", "decline": "pass", "refuse": "pass"}


@dataclass(frozen=True)
class BGState:
    """A backgammon position.

    points: 26 numbers by point in White's numbering (index 1 to 24; 0 and 25
        unused): White checkers as positive counts, Black checkers as negative.
    bar, off: (White, Black) checkers on the bar and borne off.
    turn: 0 for White, 1 for Black, None before the opening roll.
    phase: "opening" (opening roll due), "decide" (roll or double),
        "rolling" (dice due), "take" (opponent of turn takes or passes),
        "move" (play the dice), "over".
    dice: the two dice of the roll to play, or ().
    cube: the cube value; owner: who may double next (None: either player).
    result: (winner, points, reason) when the game is over.
    """

    points: tuple
    bar: tuple = (0, 0)
    off: tuple = (0, 0)
    turn: int | None = None
    phase: str = "opening"
    dice: tuple = ()
    cube: int = 1
    owner: int | None = None
    result: tuple | None = None


def start_state() -> BGState:
    points = [0] * 26
    for p, n in START.items():
        points[p] += n
        points[25 - p] -= n
    return BGState(tuple(points))


# -- one player's view ---------------------------------------------------------

def view(state: BGState, side: int) -> tuple[list, list, int]:
    """Return (mine, theirs, their_bar) in the numbering of side.

    mine[0] is borne off, mine[1..24] are points, mine[25] is the bar.
    theirs[1..24] are the opponent's checkers on those points.
    """
    mine, theirs = [0] * 26, [0] * 26
    for a in range(1, 25):
        v = state.points[a]
        p = a if side == 0 else 25 - a
        if (v > 0) == (side == 0) and v:
            mine[p] = abs(v)
        elif v:
            theirs[p] = abs(v)
    mine[BAR], mine[OFF] = state.bar[side], state.off[side]
    return mine, theirs, state.bar[1 - side]


def unview(state: BGState, side: int, mine: list, theirs: list, their_bar: int) -> BGState:
    points = [0] * 26
    sign = 1 if side == 0 else -1
    for p in range(1, 25):
        a = p if side == 0 else 25 - p
        points[a] = sign * mine[p] - sign * theirs[p]
    bar, off = [0, 0], list(state.off)
    bar[side], bar[1 - side] = mine[BAR], their_bar
    off[side] = mine[OFF]
    return replace(state, points=tuple(points), bar=tuple(bar), off=tuple(off))


def step(mine: list, theirs: list, their_bar: int, frm: int, die: int):
    """Move one checker from frm by die. Return (mine, theirs, their_bar, to, hit) or None if not legal."""
    if not mine[frm] or (mine[BAR] and frm != BAR):
        return None
    to = frm - die
    if to >= 1:
        if theirs[to] >= 2:
            return None
        mine2 = mine[:]
        mine2[frm] -= 1
        mine2[to] += 1
        if theirs[to] == 1:
            theirs2 = theirs[:]
            theirs2[to] = 0
            return mine2, theirs2, their_bar + 1, to, True
        return mine2, theirs, their_bar, to, False
    # Bearing off: all checkers must be in the home board.
    if any(mine[p] for p in range(7, 26)):
        return None
    if to < 0 and any(mine[p] for p in range(frm + 1, 7)):
        return None
    mine2 = mine[:]
    mine2[frm] -= 1
    mine2[OFF] += 1
    return mine2, theirs, their_bar, OFF, False


def _search(mine, theirs, their_bar, dice, path, out, doubles):
    moved = False
    tried = set()
    for i, die in enumerate(dice):
        if die in tried:
            continue
        tried.add(die)
        rest = dice[:i] + dice[i + 1:]
        for frm in range(BAR, 0, -1):
            # With doubles every order gives the same plays, so moves go from high to low points.
            if doubles and path and frm > path[-1][0]:
                continue
            r = step(mine, theirs, their_bar, frm, die)
            if r is None:
                continue
            moved = True
            m2, t2, b2, to, hit = r
            _search(m2, t2, b2, rest, path + ((frm, to, hit, die),), out, doubles)
    if not moved:
        out.append((path, mine, theirs, their_bar))


@dataclass(frozen=True)
class Play:
    """One legal way to play a roll: its notation, its steps, and the position after it."""

    notation: str
    steps: tuple
    after: BGState
    forms: frozenset          # every accepted way to write it, without hit marks


@lru_cache(maxsize=256)
def legal_plays(state: BGState) -> tuple[Play, ...]:
    """Return the legal plays of the roll in state.dice. As many dice as possible
    must be used; if only one die of a non-double can be used, it must be the
    larger one when that is possible. Plays that end in the same position are one play."""
    if state.phase != "move" or not state.dice:
        return ()
    side = state.turn
    a, b = state.dice
    doubles = a == b
    mine, theirs, their_bar = view(state, side)
    out = []
    _search(mine, theirs, their_bar, (a,) * 4 if doubles else (a, b), (), out, doubles)
    longest = max(len(o[0]) for o in out)
    if longest == 0:
        return ()
    found = [o for o in out if len(o[0]) == longest]
    if longest == 1 and not doubles and any(o[0][0][3] == max(a, b) for o in found):
        found = [o for o in found if o[0][0][3] == max(a, b)]
    groups: dict = {}
    for path, m, t, tb in found:
        groups.setdefault((tuple(m), tuple(t), tb), []).append(path)
    plays = []
    for (m, t, tb), paths in groups.items():
        after = unview(state, side, list(m), list(t), tb)
        forms = frozenset(f for p in paths for f in _forms(p))
        plays.append(Play(_notation(paths[0]), paths[0], after, forms))
    return tuple(sorted(plays, key=lambda p: _sort_key(p.notation)))


# -- notation -----------------------------------------------------------------

def _pt(p: int) -> str:
    return "bar" if p == BAR else "off" if p == OFF else str(p)


def _chains(path) -> list[list]:
    """Group the steps of a play into the paths of single checkers: [[(point, hit), ...], ...]."""
    chains: list[list] = []
    for frm, to, hit, _ in path:
        for chain in reversed(chains):
            if chain[-1][0] == frm and frm != OFF:
                chain.append((to, hit))
                break
        else:
            chains.append([(frm, False), (to, hit)])
    return chains


def _notation(path) -> str:
    """Return the standard notation: one token per checker, intermediate points
    only where a checker was hit, "*" for a hit, "(n)" for repeated tokens."""
    tokens = []
    for chain in _chains(path):
        parts = [_pt(chain[0][0])]
        for i, (p, hit) in enumerate(chain[1:], start=1):
            if hit or i == len(chain) - 1:
                parts.append(_pt(p) + ("*" if hit else ""))
        tokens.append("/".join(parts))
    counts: dict[str, int] = {}
    for tok in tokens:
        counts[tok] = counts.get(tok, 0) + 1
    out = [tok if n == 1 else f"{tok}({n})" for tok, n in counts.items()]
    return " ".join(sorted(out, key=_sort_key))


def _sort_key(text: str):
    def num(t: str) -> int:
        head = t.split("/")[0]
        return BAR if head.startswith("bar") else int(re.sub(r"\D", "", head) or 0)
    tokens = text.split()
    return [-num(t) for t in tokens] + [0] * (4 - len(tokens)), text


def _forms(path) -> list[tuple]:
    """Return all ways to write a play as a sorted tuple of (from, to) pairs: every
    checker path may be written whole or split at any point it passed."""
    per_chain = []
    for chain in _chains(path):
        pts = [p for p, _ in chain]
        links = len(pts) - 1
        options = []
        for cuts in product((False, True), repeat=max(0, links - 1)):
            pairs, start = [], pts[0]
            for i in range(1, links):
                if cuts[i - 1]:
                    pairs.append((start, pts[i]))
                    start = pts[i]
            pairs.append((start, pts[-1]))
            options.append(pairs)
        per_chain.append(options)
    return [tuple(sorted(sum(combo, []))) for combo in product(*per_chain)]


TOKEN_RE = re.compile(r"^((?:bar|off|\d{1,2})\*?(?:/(?:bar|off|\d{1,2})\*?)+)(?:\((\d)\))?$")


def parse_pairs(text: str) -> tuple:
    """Return the (from, to) pairs that a written play means, sorted; hit marks are ignored."""
    pairs = []
    for tok in re.split(r"[\s,]+", text.strip().lower()):
        if not tok:
            continue
        m = TOKEN_RE.match(tok.replace("-", "/"))
        if not m:
            raise IllegalAction(f"'{tok}' cannot be read. Write each checker move as from/to in your own "
                                "numbering, such as '24/18 13/11', 'bar/22', '6/off' or '6/2(2)'.")
        names = [p.rstrip("*") for p in m.group(1).split("/")]
        pts = [BAR if n == "bar" else OFF if n == "off" else int(n) for n in names]
        if any(not 0 <= p <= 25 for p in pts):
            raise IllegalAction(f"'{tok}': points go from 1 to 24.")
        pairs += [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)] * int(m.group(2) or 1)
    return tuple(sorted(pairs))


# -- turns -----------------------------------------------------------------

def can_double(state: BGState) -> bool:
    return state.phase == "decide" and (state.owner is None or state.owner == state.turn)


def to_move(state: BGState) -> str | None:
    if state.phase in ("decide", "move"):
        return ROLES[state.turn]
    if state.phase == "take":
        return ROLES[1 - state.turn]
    return None


def legal_actions(state: BGState) -> list[str]:
    if state.phase == "decide":
        return ["roll", "double"] if can_double(state) else []
    if state.phase == "take":
        return ["take", "pass"]
    if state.phase == "move":
        return [p.notation for p in legal_plays(state)]
    return []


def parse_action(state: BGState, text: str):
    if not isinstance(text, str):
        raise IllegalAction("An action must be text.")
    word = text.strip().lower()
    word = SYNONYMS.get(word, word)
    if state.phase == "decide":
        if word == "roll" or (word == "double" and can_double(state)):
            return (word,)
        if word == "double":
            raise IllegalAction(f"{NAMES[state.owner]} owns the cube, so only {NAMES[state.owner]} may double.")
        raise IllegalAction("Choose 'roll' (roll the dice) or 'double' (offer a double before rolling).")
    if state.phase == "take":
        if word in ("take", "pass"):
            return (word,)
        raise IllegalAction(f"{NAMES[state.turn]} doubled. Choose 'take' (play on at cube {state.cube * 2}) "
                            f"or 'pass' (lose {state.cube} point{'s' if state.cube > 1 else ''} now).")
    if state.phase != "move":
        raise IllegalAction("Nobody can act now.")
    if word in CUBE_ACTIONS:
        raise IllegalAction(f"The dice are rolled ({state.dice[0]}-{state.dice[1]}): play them, such as "
                            f"'{legal_plays(state)[0].notation}'.")
    pairs = parse_pairs(text)
    plays = legal_plays(state)
    hits = [p for p in plays if pairs in p.forms]
    if len(hits) > 1:
        wanted = " ".join(sorted(text.lower().split(), key=_sort_key))
        exact = [p for p in hits if p.notation == wanted]
        if len(exact) == 1:
            return ("play", exact[0])
        raise IllegalAction(f"'{text}' could mean more than one play: {', '.join(p.notation for p in hits)}. "
                            "Write one of these.")
    if hits:
        return ("play", hits[0])
    reason = f"'{text}' is not a legal play of {state.dice[0]}-{state.dice[1]} for {NAMES[state.turn]}."
    if view(state, state.turn)[0][BAR] and not any(p[0] == BAR for p in pairs):
        reason += " A checker on the bar must enter first."
    longest = max(len(p.steps) for p in plays)
    reason += f" A play must use as many dice as possible: here {longest}."
    raise IllegalAction(reason)


def apply(state: BGState, action) -> tuple[BGState, dict]:
    kind = action[0]
    turn = state.turn
    if kind == "roll":
        return replace(state, phase="rolling"), {"action": "roll", "notation": "roll"}
    if kind == "double":
        return (replace(state, phase="take"),
                {"action": "double", "notation": f"double (cube to {state.cube * 2})"})
    if kind == "take":
        return (replace(state, phase="rolling", cube=state.cube * 2, owner=1 - turn),
                {"action": "take", "notation": f"take (cube {state.cube * 2})"})
    if kind == "pass":
        result = (ROLES[turn], state.cube, "double passed")
        return replace(state, phase="over", result=result), {"action": "pass", "notation": "pass"}
    play: Play = action[1]
    after = play.after
    if after.off[turn] == 15:
        points, reason = _score(after, turn)
        after = replace(after, phase="over", dice=(), result=(ROLES[turn], points * after.cube, reason))
    else:
        after = replace(after, turn=1 - turn, phase="decide", dice=())
    return after, {"action": play.notation, "notation": play.notation}


def _score(state: BGState, winner: int) -> tuple[int, str]:
    loser = 1 - winner
    if state.off[loser]:
        return 1, "single game"
    mine, _, _ = view(state, loser)
    if mine[BAR] or any(mine[p] for p in range(19, 25)):    # the winner's home board, in the loser's numbering
        return 3, "backgammon"
    return 2, "gammon"


# -- dice --------------------------------------------------------------------

def chance_pending(state: BGState) -> bool:
    return state.phase in ("opening", "rolling") or (state.phase == "decide" and not can_double(state))


def apply_chance(state: BGState, value: str) -> BGState:
    a, b = (int(x) for x in value.split("-"))
    if state.phase == "opening":
        if a == b:
            return state                       # a tie: both roll again
        turn = 0 if a > b else 1
        state = replace(state, turn=turn, phase="move", dice=(a, b))
    else:
        state = replace(state, phase="move", dice=(a, b))
    if not legal_plays(state):                 # the roll cannot be played: the turn passes
        state = replace(state, turn=1 - state.turn, phase="decide", dice=())
    return state


def chance_notation(state: BGState, value: str) -> str:
    a, b = (int(x) for x in value.split("-"))
    if state.phase == "opening":
        text = f"Opening roll: White {a}, Black {b}"
        return text + (", a tie: both roll again" if a == b else f", {NAMES[0 if a > b else 1]} starts with {a}-{b}")
    text = f"{NAMES[state.turn]} rolls {a}-{b}"
    after = apply_chance(state, value)
    return text + (", no legal move" if after.turn != state.turn else "")


# -- end of game -----------------------------------------------------------

def outcome(state: BGState) -> Outcome | None:
    if state.phase != "over" or not state.result:
        return None
    winner, points, reason = state.result
    return Outcome(result_text(winner, points), winner, reason)


def result_text(winner: str, points: int) -> str:
    return f"{points}-0" if winner == "white" else f"0-{points}"


def contact(state: BGState) -> bool:
    """Return True if a White checker still has to pass a Black checker (or the reverse)."""
    white = [a for a in range(1, 25) if state.points[a] > 0] + ([25] if state.bar[0] else [])
    black = [a for a in range(1, 25) if state.points[a] < 0] + ([0] if state.bar[1] else [])
    return bool(white and black) and max(white) > min(black)


LEVELS = {"single": 1, "gammon": 2, "backgammon": 3}


def resign(state: BGState, role: str, level: str | None) -> Outcome:
    """Concede a game in a position without contact (WBGF tournament rules 4.5)."""
    if contact(state):
        raise IllegalAction("Backgammon games are played to the end (WBGF rule 4.5). A player may only "
                            "concede when no contact remains, or pass a double.")
    if level not in LEVELS:
        raise IllegalAction("Say what you concede: level='single', 'gammon' or 'backgammon'.")
    side = ROLES.index(role)
    mine, _, _ = view(state, side)
    if level != "single" and mine[OFF]:
        raise IllegalAction(f"{NAMES[side]} has borne off checkers, so only a single game can be lost.")
    if level == "backgammon" and not (mine[BAR] or any(mine[p] for p in range(19, 25))):
        raise IllegalAction(f"{NAMES[side]} has no checker in the opponent's home board, so a backgammon "
                            "is not possible.")
    winner = ROLES[1 - side]
    return Outcome(result_text(winner, LEVELS[level] * state.cube), winner, f"{role} conceded a {level.replace('single', 'single game')}")


# -- text form -----------------------------------------------------------------

def _side_text(mine: list) -> str:
    items = [f"{p}x{mine[p]}" for p in range(24, 0, -1) if mine[p]]
    return ",".join(items) or "-"


def dump(state: BGState) -> str:
    """Return the text form: each side's points in its own numbering, then bar, off, turn and cube."""
    sides = [view(state, s)[0] for s in (0, 1)]
    turn = ROLES[state.turn] if state.turn is not None else "none"
    dice = f"{state.dice[0]}-{state.dice[1]}" if state.dice else "none"
    owner = ROLES[state.owner] if state.owner is not None else "none"
    text = (f"white={_side_text(sides[0])} black={_side_text(sides[1])} bar={state.bar[0]},{state.bar[1]} "
            f"off={state.off[0]},{state.off[1]} turn={turn} phase={state.phase} dice={dice} "
            f"cube={state.cube} owner={owner}")
    if state.result:
        text += f" result={state.result[0]},{state.result[1]},{state.result[2].replace(' ', '_')}"
    return text


def load(text: str) -> BGState:
    """Return the state of a text form made by dump(). Raise InvalidPosition if it is not valid."""
    if not isinstance(text, str):
        raise InvalidPosition("A backgammon position must be text.")
    fields = dict(part.split("=", 1) for part in text.split() if "=" in part)
    need = ("white", "black", "bar", "off", "turn", "phase", "dice", "cube", "owner")
    missing = [k for k in need if k not in fields]
    if missing:
        raise InvalidPosition(f"Missing fields: {', '.join(missing)}. Example: {dump(start_state())}")
    try:
        points = [0] * 26
        for side, key in ((0, "white"), (1, "black")):
            if fields[key] == "-":
                continue
            for item in fields[key].split(","):
                p, n = (int(x) for x in item.split("x"))
                if not 1 <= p <= 24 or n < 1:
                    raise InvalidPosition(f"Bad point entry {item!r}.")
                a = p if side == 0 else 25 - p
                if points[a] and (points[a] > 0) != (side == 0):
                    raise InvalidPosition(f"White and Black both have checkers on point {a} (White's numbering).")
                points[a] += n if side == 0 else -n
        bar = tuple(int(x) for x in fields["bar"].split(","))
        off = tuple(int(x) for x in fields["off"].split(","))
        turn = None if fields["turn"] == "none" else ROLES.index(fields["turn"])
        phase = fields["phase"]
        dice = () if fields["dice"] == "none" else tuple(int(x) for x in fields["dice"].split("-"))
        cube = int(fields["cube"])
        owner = None if fields["owner"] == "none" else ROLES.index(fields["owner"])
        result = None
        if "result" in fields:
            w, pts, reason = fields["result"].split(",", 2)
            result = (w, int(pts), reason.replace("_", " "))
    except (ValueError, IndexError) as e:
        raise InvalidPosition(f"The backgammon position cannot be read: {e}") from e
    for side in (0, 1):
        total = sum(abs(v) for v in points if (v > 0) == (side == 0) and v) + bar[side] + off[side]
        if total != 15:
            raise InvalidPosition(f"{NAMES[side]} must have 15 checkers in all, not {total}.")
    if phase not in PHASES:
        raise InvalidPosition(f"phase must be one of: {', '.join(PHASES)}.")
    if (turn is None) != (phase == "opening"):
        raise InvalidPosition("turn is 'none' exactly when the phase is 'opening'.")
    if (phase == "move") != bool(dice) or (dice and (len(dice) != 2 or not all(1 <= d <= 6 for d in dice))):
        raise InvalidPosition("The phase 'move' needs two dice (such as dice=5-3); other phases have none.")
    if cube < 1 or cube & (cube - 1):
        raise InvalidPosition("The cube value must be 1, 2, 4, 8, ...")
    if (phase == "over") != (result is not None):
        raise InvalidPosition("A finished game needs a result, and only a finished game has one.")
    return BGState(tuple(points), bar, off, turn, phase, dice, cube, owner, result)


def pips(state: BGState, side: int) -> int:
    mine, _, _ = view(state, side)
    return sum(p * mine[p] for p in range(1, 26))


def describe(state: BGState) -> str:
    """Return the position as text, numbered for the player who acts next."""
    acting = to_move(state)
    side = ROLES.index(acting) if acting else (state.turn or 0)
    other = 1 - side
    mine, theirs, their_bar = view(state, side)
    me, them = NAMES[side], NAMES[other]
    lines = [f"Points are numbered for {me}: {me} moves from 24 down to 1 and bears off from the home "
             f"board, points 1 to 6. {them} moves the other way ({them}'s own number for a point is 25 minus this).",
             f"{me}: " + (" ".join(f"{p}:{mine[p]}" for p in range(24, 0, -1) if mine[p]) or "none on the board")
             + f" | bar {mine[BAR]} | borne off {mine[OFF]} | pip count {pips(state, side)}",
             f"{them}: " + (" ".join(f"{p}:{theirs[p]}" for p in range(24, 0, -1) if theirs[p]) or "none on the board")
             + f" | bar {their_bar} | borne off {state.off[other]} | pip count {pips(state, other)}"]
    if state.owner is None:
        lines.append(f"Cube: {state.cube}, in the middle (either player may double).")
    else:
        lines.append(f"Cube: {state.cube}, owned by {NAMES[state.owner]} (only {NAMES[state.owner]} may double).")
    if state.phase == "decide":
        lines.append(f"{me} to act: 'roll' the dice, or 'double' first.")
    elif state.phase == "take":
        lines.append(f"{them} doubles. {me} must 'take' (play on with the cube at {state.cube * 2}, owned by {me}) "
                     f"or 'pass' (lose {state.cube} point{'s' if state.cube > 1 else ''} now).")
    elif state.phase == "move":
        a, b = state.dice
        lines.append(f"{me} to play the roll {a}-{b}" + (" (doubles: four moves)." if a == b else "."))
    elif state.phase == "over" and state.result:
        won = state.result[1]
        lines.append(f"Game over: {state.result[0].capitalize()} wins {won} point{'s' if won > 1 else ''} "
                     f"({state.result[2]}).")
    return "\n".join(lines)
