"""The functions that agents call to create, play and look at games.

The game file holds the current state of the game and the position after each
move. A call loads the current state, checks the request, applies it, and saves
the new state. Nothing stays in memory between calls, so each call can run in a
new process, as in the llmlynx sandbox.

Tokens: a game made with an admin token is secured. Then each call that changes
the game needs a token: the admin token, or the token of a player (see
obg.auth.derive). A call without a token argument reads the environment
variable OBG_TOKEN. Calls that only read (state, history, legal_moves, render,
list_games) need no token. A game made without a token is open: anyone can act.
"""

from __future__ import annotations

import datetime as _dt
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import auth, store
from .errors import GameError
from .games import game_names, get_game
from .games.base import Game, IllegalAction, InvalidPosition, Outcome

TOKEN_ENV = "OBG_TOKEN"
FORMAT = 1
BOARD_IMAGE = "board.png"


class Result(dict):
    """The answer of an API call: a dict, whose str() is its "text" entry.

    So print(result) shows the text for people and agents, and result["ok"]
    and the other keys give the details.
    """

    def __str__(self) -> str:
        return str(self.get("text", ""))


# -- the game file ------------------------------------------------------------

@dataclass
class _Game:
    """A loaded game: the file contents, the rules, and the current state."""

    record: dict
    rules: Game
    state: Any

    @property
    def id(self) -> str:
        return self.record["id"]

    @property
    def history(self) -> list[dict]:
        return self.record["history"]

    @property
    def ply(self) -> int:
        return len(self.history) - 1

    @property
    def outcome(self) -> Outcome | None:
        o = self.record.get("outcome")
        return Outcome(o["result"], o.get("winner"), o["reason"]) if o else None

    @outcome.setter
    def outcome(self, value: Outcome | None) -> None:
        self.record["outcome"] = ({"result": value.result, "winner": value.winner, "reason": value.reason}
                                  if value else None)


def _load(game_id: str) -> _Game:
    record = store.load(game_id)
    rules = get_game(record.get("game"))
    try:
        state = rules.from_data(record["state"])
    except (InvalidPosition, KeyError, TypeError, ValueError) as e:
        raise GameError(f"The file of game {game_id!r} cannot be used: {e}") from e
    return _Game(record, rules, state)


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _push(g: _Game, state: Any, move: dict) -> None:
    """Make state the current state and add it to the history."""
    g.state = state
    g.record["state"] = g.rules.to_data(state)
    g.history.append({"position": g.rules.dump_state(state), "move": move})


def _start(g: _Game, state: Any) -> None:
    """Make state the current state and start a new history from it."""
    g.state = state
    g.record["state"] = g.rules.to_data(state)
    g.record["history"] = [{"position": g.rules.dump_state(state), "move": None}]


def _settle(g: _Game, by: str) -> None:
    """Make the random events that are due (such as dice rolls), then set the
    outcome if the position ends the game."""
    rng = random.SystemRandom()
    while not g.rules.outcome(g.state) and g.rules.chance_pending(g.state):
        value = g.rules.roll(g.state, rng)
        notation = g.rules.chance_notation(g.state, value)
        _push(g, g.rules.apply_chance(g.state, value),
              {"role": None, "by": by, "action": value, "notation": notation, "time": _now()})
    g.outcome = g.rules.outcome(g.state)


# -- tokens and checks ------------------------------------------------------

def _token(token: str | None) -> str | None:
    if token is None:
        token = os.environ.get(TOKEN_ENV) or None
    if token is not None and not isinstance(token, str):
        raise GameError("A token must be a string.")
    return token


def _actor(g: _Game, token: str | None) -> str | None:
    """Return who the token belongs to: "admin", a role, or None in an open game."""
    hashes = g.record.get("auth")
    if not hashes:
        return None
    if not token:
        raise GameError(f"Game {g.id!r} is secured: pass token=... or set the environment variable {TOKEN_ENV}.")
    name = auth.match(token, hashes)
    if name is None:
        raise GameError(f"This token is not valid for game {g.id!r}.")
    return name


def _require_admin(g: _Game, token: str | None) -> str:
    actor = _actor(g, token)
    if actor not in (None, "admin"):
        raise GameError(f"Only the admin (the orchestrator) can do this in game {g.id!r}.")
    return actor or "open"


def _require_ongoing(g: _Game) -> None:
    if g.outcome:
        raise GameError(f"Game {g.id!r} is over: {g.outcome.result} ({g.outcome.reason}).")


def _require_turn(g: _Game, actor: str | None, what: str) -> str:
    """Return the role to move; raise if the token belongs to the other player."""
    role = g.rules.to_move(g.state)
    if role is None:
        raise GameError(f"Nobody can act in game {g.id!r} now.")
    if actor not in (None, "admin", role):
        raise GameError(f"It is {role}'s turn in game {g.id!r}, and your token is for {actor}. "
                        f"Only the player to move can {what}.")
    return role


# -- text and images ---------------------------------------------------------

def _name(role: str | None) -> str:
    return role.capitalize() if role else "Nobody"


def _player_line(g: _Game) -> str:
    players = g.record.get("players") or {}
    return ", ".join(f"{_name(role)}: {players.get(role, _name(role))}" for role in g.rules.roles)


def _status(g: _Game) -> dict:
    out = g.outcome
    if out:
        return {"status": "finished", "result": out.result, "winner": out.winner, "reason": out.reason,
                "to_move": None}
    return {"status": "ongoing", "result": None, "winner": None, "reason": None,
            "to_move": g.rules.to_move(g.state)}


def _status_line(g: _Game) -> str:
    out = g.outcome
    if out:
        who = f"{_name(out.winner)} wins" if out.winner else "Draw"
        return f"Game over: {out.result}, {who} ({out.reason})."
    return f"{_name(g.rules.to_move(g.state))} to move."


def _state_at(g: _Game, index: int) -> Any:
    return g.state if index == g.ply else g.rules.load_state(g.history[index]["position"])


def _image_path(g: _Game, index: int | None = None) -> Path:
    name = BOARD_IMAGE if index is None or index == g.ply else f"ply-{index:03d}.png"
    return store.game_dir(g.id) / name


def _caption(g: _Game, index: int) -> list[str]:
    move = g.history[index]["move"]
    last = f"   Last: {move['notation']}" if move else ""
    second = f"Ply {index}{last}   {_status_line(g)}" if index == g.ply else f"Ply {index} of {g.ply}{last}"
    return [f"{g.id}   {_player_line(g)}", second]


def _draw(g: _Game, index: int, path: Path) -> str:
    move = g.history[index]["move"]
    path.parent.mkdir(parents=True, exist_ok=True)
    g.rules.render(_state_at(g, index), str(path), last_action=move["action"] if move else None,
                   caption=_caption(g, index))
    return str(path)


def _render_current(g: _Game) -> tuple[str | None, str | None]:
    """Draw the current board to board.png. Return (path, None) or (None, error)."""
    try:
        return _draw(g, g.ply, _image_path(g)), None
    except ImportError:
        return None, "Pillow is not installed, so no image was made."
    except Exception as e:      # an image must never break a move
        return None, f"The image could not be made: {e}"


def _view(g: _Game, index: int | None = None) -> Result:
    """Return the full view of a position: what a player needs for a move."""
    index = g.ply if index is None else index
    entry = g.history[index]
    move = entry["move"]
    current = index == g.ply
    rules = g.rules
    st = _state_at(g, index)
    info = Result(game_id=g.id, game=g.record["game"], players=g.record.get("players"), ply=index,
                  plies=g.ply, current=current, position=entry["position"],
                  last_move=move and {k: move[k] for k in ("role", "by", "notation", "action")})
    lines = [f"Game {g.id} ({rules.title}). {_player_line(g)}."]
    if current:
        info.update(_status(g))
        ongoing = not g.outcome
        legal = rules.legal_actions(st) if ongoing else []
        claim = rules.draw_claim(st) if ongoing else None
        offer = g.record.get("draw_offer") if ongoing else None
        info.update(legal_moves=legal, draw_claim=claim, draw_offer=offer)
        lines.append(f"Ply {index}. {_status_line(g)}")
    else:
        info.update(status="history", to_move=rules.to_move(st), legal_moves=None, draw_claim=None, draw_offer=None)
        lines.append(f"This is an earlier position: ply {index} of {g.ply}.")
    if move:
        lines.append(f"Last move: {move['notation']}" + (f" by {_name(move['role'])}." if move["role"] else "."))
    if current and info["draw_offer"]:
        lines.append(f"{_name(info['draw_offer'])} offers a draw. {_name(rules.opponent(info['draw_offer']))} "
                     "can accept with accept_draw(), or decline by playing a move.")
    if current and info["draw_claim"]:
        lines.append(f"{_name(info['to_move'])} can claim a draw now ({info['draw_claim']}) with claim_draw().")
    lines += ["", rules.describe(st), ""]
    if current and not g.outcome:
        legal = info["legal_moves"]
        sep = ", " if any(" " in a for a in legal) else " "
        lines.append(f"Legal moves for {_name(info['to_move'])} ({len(legal)}): {sep.join(legal)}")
    image = _image_path(g, index)
    if image.is_file():
        info["image"] = str(image)
        lines.append(f"Board image: {image}")
    info["text"] = "\n".join(lines).rstrip()
    return info


def _index(g: _Game, ply: int | None) -> int:
    if ply is None:
        return g.ply
    if not isinstance(ply, int) or isinstance(ply, bool):
        raise GameError("ply must be a whole number.")
    index = ply if ply >= 0 else g.ply + 1 + ply
    if not 0 <= index <= g.ply:
        raise GameError(f"ply must be from 0 (the start) to {g.ply} (now), or negative to count back from now.")
    return index


def _changed(g: _Game, message: str, image: bool = True) -> Result:
    """Save the game and return the result of a call that changed it."""
    store.save(g.record)
    path, error = _render_current(g) if image else (None, None)
    view = _view(g)
    view["ok"] = True
    view["message"] = message
    view["text"] = message + "\n" + view["text"]
    if error:
        view["image_error"] = error
        view["text"] += "\n" + error
    return view


def _rejected(g: _Game, error: str) -> Result:
    """Return the result of a request that the rules do not allow."""
    view = _view(g)
    view.update(ok=False, error=error, message=error)
    view["text"] = error + "\n" + view["text"]
    return view


# -- creating games ---------------------------------------------------------

def games() -> list[str]:
    """Return the names of the games that can be played, such as ["chess"]."""
    return game_names()


def new_game(game: str = "chess", game_id: str | None = None, *, token: str | None = None,
             players: dict[str, str] | None = None, options: dict | None = None,
             overwrite: bool = False, image: bool = True) -> Result:
    """Create a game and write its start position and board image.

    game: the game name, see games().
    game_id: the id of the new game, or None for the next free id such as "chess-1".
    token: the admin token. With a token (or OBG_TOKEN set) the game is secured,
        and players need their derived tokens. Without one the game is open.
    players: names to show, by role, such as {"white": "Agent A", "black": "Agent B"}.
    options: game options. For chess: {"fen": "<start position>"}.
    overwrite: replace an existing game with this id (needs its admin token).
    """
    rules = get_game(game)
    token = _token(token)
    game_id = store.next_id(game) if game_id is None else store.check_id(game_id)
    if store.exists(game_id):
        if not overwrite:
            raise GameError(f"Game {game_id!r} already exists. Use another id, or overwrite=True.")
        _require_admin(_load(game_id), token)
        store.clear_images(game_id)
    try:
        game_options = rules.validate_options(dict(options or {}))
    except (ValueError, InvalidPosition) as e:
        raise GameError(str(e)) from e
    players = dict(players or {})
    unknown = set(players) - set(rules.roles)
    if unknown:
        raise GameError(f"Unknown player roles: {', '.join(sorted(unknown))}. The roles are: {', '.join(rules.roles)}.")

    record = {"format": FORMAT, "game": game, "id": game_id, "created": _now(),
              "players": {role: str(players.get(role) or _name(role)) for role in rules.roles},
              "options": game_options, "auth": None,
              "state": None, "history": [], "outcome": None, "draw_offer": None}
    if token:
        record["auth"] = {"admin": auth.digest(token),
                          **{role: auth.digest(auth.derive(token, role)) for role in rules.roles}}
    g = _Game(record, rules, None)
    _start(g, rules.initial_state(game_options))
    _settle(g, "admin" if token else "open")
    mode = "secured (players need their tokens)" if token else "open (no tokens needed)"
    return _changed(g, f"Created game {game_id} ({rules.title}), {mode}.", image)


# -- playing ------------------------------------------------------------------

def _apply(g: _Game, role: str, by: str, move: str) -> tuple[Any, dict] | str:
    """Return (new state, history entry) for a move text, or the error text if it is illegal."""
    try:
        action = g.rules.parse_action(g.state, move)
    except IllegalAction as e:
        return f"Illegal move: {e}"
    new, info = g.rules.apply(g.state, action)
    return new, {"role": role, "by": by, "action": info["action"], "notation": info["notation"], "time": _now()}


def play(game_id: str, move: str, *, token: str | None = None, offer_draw: bool = False,
         image: bool = True) -> Result:
    """Play one move for the side to move.

    move: the move as text. Chess takes SAN ("e4", "Nf3", "O-O", "e8=Q") or
        coordinates ("e2e4", "e7e8q").
    token: the player's token (or the admin token) in a secured game.
    offer_draw: offer a draw together with this move.

    An illegal move returns ok=False with the reason and the legal moves, and
    changes nothing.
    """
    g = _load(game_id)
    actor = _actor(g, _token(token))
    _require_ongoing(g)
    role = _require_turn(g, actor, "move")
    if offer_draw and not g.rules.draw_offers:
        raise GameError(f"{g.rules.title} has no draw offers.")
    applied = _apply(g, role, actor or role, move)
    if isinstance(applied, str):
        return _rejected(g, applied)
    new, entry = applied
    _push(g, new, entry)
    offer = g.record.get("draw_offer")
    if offer and offer != role:
        offer = None                      # a move declines the opponent's offer
    g.record["draw_offer"] = role if offer_draw else offer
    _settle(g, actor or role)
    note = " and offers a draw" if offer_draw else ""
    result = _changed(g, f"{_name(role)} played {entry['notation']} ({entry['action']}){note}.", image)
    result["move"] = {k: entry[k] for k in ("role", "notation", "action")}
    return result


def claim_draw(game_id: str, move: str | None = None, *, token: str | None = None,
               image: bool = True) -> Result:
    """Claim a draw, as the player to move (FIDE Laws of Chess 9.2, 9.3, 9.5).

    Without move: the claim is about the position on the board. For chess it
    is valid if this position has appeared three times (threefold repetition),
    or if the last 50 moves of each player had no capture and no pawn move.

    With move: the claim is about the position after that move. If the claim is
    valid, the move is made and the game is a draw. If it is not valid, the move
    is still played, as the rules require (9.5.3).

    A claim also counts as a draw offer (9.1.2.4): if the claim is not valid,
    the opponent can still accept it with accept_draw().
    The result has claim_valid True or False.
    """
    g = _load(game_id)
    actor = _actor(g, _token(token))
    _require_ongoing(g)
    rules = g.rules
    if not rules.draw_claims:
        raise GameError(f"{rules.title} has no draw claims.")
    role = _require_turn(g, actor, "claim a draw")
    if move is None:
        reason = rules.draw_claim(g.state)
        if not reason:
            g.record["draw_offer"] = role
            store.save(g.record)
            result = _rejected(g, f"The draw claim is not valid: {_name(role)} has no right to claim a draw "
                                  "in this position. By the rules the claim counts as a draw offer.")
            result["claim_valid"] = False
            return result
        g.outcome = Outcome(rules.draw_result, None, f"{reason}, claimed by {role}")
        g.record["draw_offer"] = None
        result = _changed(g, f"{_name(role)} claimed a draw: {reason}.", image)
        result["claim_valid"] = True
        return result

    applied = _apply(g, role, actor or role, move)
    if isinstance(applied, str):
        result = _rejected(g, applied)
        result["claim_valid"] = False
        return result
    new, entry = applied
    reason = rules.draw_claim(new)
    ended = rules.outcome(new)
    _push(g, new, entry)
    if ended or not reason:
        _settle(g, actor or role)
    if ended:
        g.record["draw_offer"] = None
        message = f"{_name(role)} played {entry['notation']}, which ends the game ({ended.reason})."
    elif reason:
        g.outcome = Outcome(rules.draw_result, None, f"{reason}, claimed by {role}")
        g.record["draw_offer"] = None
        message = f"{_name(role)} played {entry['notation']} and claimed a draw: {reason}."
    else:
        g.record["draw_offer"] = role
        message = (f"The draw claim is not valid: the position after {entry['notation']} gives no right to a "
                   f"draw. As the rules require, the move {entry['notation']} was played, and the claim counts "
                   "as a draw offer.")
    result = _changed(g, message, image)
    result["claim_valid"] = bool(reason) and not ended
    result["move"] = {k: entry[k] for k in ("role", "notation", "action")}
    return result


def resign(game_id: str, *, token: str | None = None, role: str | None = None,
           level: str | None = None) -> Result:
    """Resign the game. In a secured game the token says who resigns; in an open
    game, role does (default: the side to move).

    Backgammon: only allowed when no contact remains (WBGF rule 4.5), and level
    says what is conceded: "single", "gammon" or "backgammon".
    """
    g = _load(game_id)
    actor = _actor(g, _token(token))
    _require_ongoing(g)
    if actor in g.rules.roles:
        if role not in (None, actor):
            raise GameError(f"Your token is for {actor}, so you cannot resign for {role}.")
        role = actor
    role = role or g.rules.to_move(g.state)
    if role not in g.rules.roles:
        raise GameError(f"role must be one of: {', '.join(g.rules.roles)}.")
    try:
        outcome = g.rules.resign(g.state, role, level)
    except IllegalAction as e:
        return _rejected(g, f"Cannot resign: {e}")
    g.outcome = outcome
    g.record["draw_offer"] = None
    return _changed(g, f"{_name(role)} resigned: {outcome.result} ({outcome.reason}).")


def accept_draw(game_id: str, *, token: str | None = None) -> Result:
    """Accept the draw that the opponent offered."""
    g = _load(game_id)
    actor = _actor(g, _token(token))
    _require_ongoing(g)
    offer = g.record.get("draw_offer")
    if not offer:
        raise GameError(f"There is no draw offer in game {game_id!r}.")
    role = g.rules.opponent(offer)
    if actor not in (None, "admin", role):
        raise GameError(f"Only {role} can accept the draw that {offer} offered.")
    g.outcome = Outcome(g.rules.draw_result, None, "draw agreed")
    g.record["draw_offer"] = None
    return _changed(g, f"{_name(role)} accepted the draw.")


# -- reading ---------------------------------------------------------------

def state(game_id: str, ply: int | None = None) -> Result:
    """Return the position now, or after ply number ply.

    ply: 0 is the start, 1 the position after the first move, and so on.
    Negative numbers count back as in a Python list: -1 is now, -2 the
    position before the last move.
    The text has the board, the status and the legal moves; the dict has the
    same as data.
    """
    g = _load(game_id)
    return _view(g, _index(g, ply))


def legal_moves(game_id: str) -> list[str]:
    """Return the legal moves of the side to move (empty when the game is over)."""
    g = _load(game_id)
    return [] if g.outcome else g.rules.legal_actions(g.state)


def history(game_id: str) -> Result:
    """Return all moves of the game so far, and the game in a standard format (PGN for chess)."""
    g = _load(game_id)
    rules = g.rules
    moves = [{"ply": i, **{k: e["move"][k] for k in ("role", "by", "notation", "action", "time")},
              "position": e["position"]}
             for i, e in enumerate(g.history) if e["move"]]
    notations = [m["notation"] for m in moves]
    start = rules.load_state(g.history[0]["position"])
    out = g.outcome
    players = g.record.get("players") or {}
    headers = {"event": f"open_board_games {g.id}", "date": g.record["created"][:10].replace("-", "."),
               **{role: players.get(role, _name(role)) for role in rules.roles}}
    if out:
        headers["termination"] = out.reason
    moves_text = rules.format_moves(start, moves) if moves else "No moves yet."
    return Result(game_id=g.id, moves=moves, start=g.history[0]["position"], moves_text=moves_text,
                  export=rules.export(start, notations, headers, out.result if out else None), **_status(g),
                  text="\n".join([f"Game {g.id} ({rules.title}). {_player_line(g)}.", _status_line(g), moves_text]))


def render(game_id: str, ply: int | None = None, path: str | None = None) -> Result:
    """Draw the position now (board.png) or after ply number ply (ply-NNN.png) and return the image path."""
    g = _load(game_id)
    index = _index(g, ply)
    try:
        written = _draw(g, index, Path(path) if path else _image_path(g, index))
    except ImportError as e:
        raise GameError("Pillow is not installed, so no image can be made.") from e
    return Result(ok=True, game_id=g.id, ply=index, image=written, text=f"Board image: {written}")


def list_games() -> Result:
    """Return all games with their status."""
    rows, lines = [], []
    for game_id in store.list_ids():
        try:
            g = _load(game_id)
        except GameError as e:
            rows.append({"game_id": game_id, "status": "damaged", "error": str(e)})
            lines.append(f"{game_id}: damaged ({e})")
            continue
        rows.append({"game_id": game_id, "game": g.record["game"], "plies": g.ply, "created": g.record["created"],
                     "players": g.record.get("players"), "secured": bool(g.record.get("auth")), **_status(g)})
        lines.append(f"{game_id} ({g.record['game']}): ply {g.ply}, {_status_line(g)}")
    return Result(games=rows, text="\n".join(lines) if lines else "There are no games yet.")


# -- admin ------------------------------------------------------------------

def set_position(game_id: str, position: str, *, token: str | None = None) -> Result:
    """Put the game in a new position (for chess, a FEN string). Admin only.

    The move history starts again from this position; a finished game goes on.
    """
    g = _load(game_id)
    by = _require_admin(g, _token(token))
    try:
        new = g.rules.load_state(position)
    except InvalidPosition as e:
        raise GameError(f"The position is not valid: {e}") from e
    _start(g, new)
    g.record["draw_offer"] = None
    _settle(g, by)
    return _changed(g, "The position was set.")


def undo(game_id: str, plies: int = 1, *, token: str | None = None) -> Result:
    """Take back the last moves (plies). Admin only. A finished game goes on.

    Dice rolls count as plies. Taking back a roll means the dice are rolled again.
    """
    g = _load(game_id)
    by = _require_admin(g, _token(token))
    if not isinstance(plies, int) or isinstance(plies, bool) or plies < 1:
        raise GameError("plies must be a whole number of 1 or more.")
    if plies > g.ply:
        raise GameError(f"Game {game_id!r} has only {g.ply} plies to take back.")
    del g.history[-plies:]
    g.state = g.rules.restore([e["position"] for e in g.history])
    g.record["state"] = g.rules.to_data(g.state)
    g.record["draw_offer"] = None
    _settle(g, by)
    return _changed(g, f"Took back {plies} {'ply' if plies == 1 else 'plies'}.")


def end_game(game_id: str, result: str, *, reason: str = "ended by the organizer",
             token: str | None = None) -> Result:
    """End the game with a result. Admin only.

    result: a role that wins (such as "white"), "draw", or a result text such as "1-0".
    """
    g = _load(game_id)
    _require_admin(g, _token(token))
    _require_ongoing(g)
    rules = g.rules
    by_text = {rules.win_result(r): r for r in rules.roles}
    if result in rules.roles:
        winner, text = result, rules.win_result(result)
    elif result in ("draw", rules.draw_result):
        winner, text = None, rules.draw_result
    elif result in by_text:
        winner, text = by_text[result], result
    else:
        raise GameError(f"result must be one of: {', '.join(rules.roles)}, draw, "
                        f"{', '.join(by_text)}, {rules.draw_result}.")
    g.outcome = Outcome(text, winner, str(reason)[:200])
    g.record["draw_offer"] = None
    return _changed(g, f"The game was ended: {text}.")
