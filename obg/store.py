"""Game records on disk: one folder per game, with game.json and board images.

The folder for all games is the OBG_HOME environment variable, or else the
"games" folder next to the obg package (the repository root). That place does
not depend on the current folder, so every call finds the same games.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .errors import GameError

HOME_ENV = "OBG_HOME"
RECORD = "game.json"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def home() -> Path:
    """Return the folder that holds all games."""
    env = os.environ.get(HOME_ENV)
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parent.parent / "games"


def check_id(game_id: str) -> str:
    if not isinstance(game_id, str) or not ID_RE.match(game_id):
        raise GameError(f"A game id has 1 to 64 letters, digits, '.', '_' or '-', and starts "
                        f"with a letter or digit. {game_id!r} is not valid.")
    return game_id


def game_dir(game_id: str) -> Path:
    return home() / check_id(game_id)


def exists(game_id: str) -> bool:
    return (game_dir(game_id) / RECORD).is_file()


def load(game_id: str) -> dict:
    path = game_dir(game_id) / RECORD
    if not path.is_file():
        known = list_ids()
        hint = f" Known games: {', '.join(known)}." if known else " There are no games yet."
        raise GameError(f"There is no game {game_id!r}.{hint}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GameError(f"The record of game {game_id!r} cannot be read: {e}") from e


def save(record: dict) -> None:
    """Write the record. A temporary file and a rename make sure a reader never sees half a file."""
    folder = game_dir(record["id"])
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (RECORD + ".tmp")
    tmp.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, folder / RECORD)


def list_ids() -> list[str]:
    root = home()
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if (p / RECORD).is_file())


def next_id(prefix: str) -> str:
    """Return the first free id of the form prefix-1, prefix-2, ..."""
    n = 1
    while exists(f"{prefix}-{n}"):
        n += 1
    return f"{prefix}-{n}"


def clear_images(game_id: str) -> None:
    """Remove the board images of a game (when a game id is used again)."""
    folder = game_dir(game_id)
    if folder.is_dir():
        for p in folder.glob("*.png"):
            p.unlink()
