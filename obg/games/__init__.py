"""The games that the framework knows, by name.

To add a game, write a subclass of obg.games.base.Game and add it to GAMES.
"""

from __future__ import annotations

import importlib

from ..errors import GameError
from .base import Game

# name -> "module:class". Modules are imported only when the game is used.
GAMES = {
    "backgammon": "obg.games.backgammon:Backgammon",
    "chess": "obg.games.chess:Chess",
    "muhle": "obg.games.muhle:Muhle",
}

_loaded: dict[str, Game] = {}


def game_names() -> list[str]:
    """Return the names of all games, for new_game()."""
    return sorted(GAMES)


def get_game(name: str) -> Game:
    """Return the rules of the game with this name."""
    if name not in GAMES:
        raise GameError(f"Unknown game {name!r}. Available games: {', '.join(game_names())}.")
    if name not in _loaded:
        module, cls = GAMES[name].split(":")
        _loaded[name] = getattr(importlib.import_module(module), cls)()
    return _loaded[name]
