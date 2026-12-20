"""open_board_games: board games for AI agents, in plain Python.

Typical use in a sandbox (each call can be a new process):

    import sys; sys.path.insert(0, "/sandbox/open_board_games")
    import obg

    obg.new_game("chess", "match-1", players={"white": "A", "black": "B"})
    print(obg.state("match-1"))          # board, status and legal moves
    print(obg.play("match-1", "e4"))     # play a move for the side to move
    print(obg.history("match-1"))        # all moves so far
    print(obg.state("match-1", ply=0))   # an earlier position

See obg.api for all functions and the token rules.
"""

from .api import (
    Result,
    accept_draw,
    claim_draw,
    end_game,
    games,
    history,
    legal_moves,
    list_games,
    new_game,
    play,
    render,
    resign,
    set_position,
    state,
    undo,
)
from .auth import derive as derive_token
from .errors import GameError

__all__ = [
    "GameError", "Result", "accept_draw", "claim_draw", "derive_token", "end_game", "games",
    "history", "legal_moves", "list_games", "new_game", "play", "render", "resign",
    "set_position", "state", "undo",
]
