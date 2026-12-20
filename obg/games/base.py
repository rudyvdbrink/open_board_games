"""The interface that each game implements.

The framework (obg.api) keeps the game file, checks tokens and turns, and
writes images. A game only knows its rules: positions, legal actions, how an
action changes a position, and when the game is over. Game states are treated
as immutable: apply() returns a new state and leaves the old one unchanged.

The game file holds the current state (to_data) and the position after each
move (dump_state). A call loads the current state, applies one action, and
saves the new state. Nothing is replayed.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar


class IllegalAction(Exception):
    """An action that the rules do not allow. The message is shown to the player."""


class InvalidPosition(ValueError):
    """A position (for example a FEN string) that cannot be used."""


@dataclass(frozen=True)
class Outcome:
    """How a game ended.

    result: the score text, for example "1-0", "0-1" or "1/2-1/2".
    winner: the winning role, or None for a draw.
    reason: a short explanation, for example "checkmate".
    """

    result: str
    winner: str | None
    reason: str


class Game(ABC):
    """The rules of one game."""

    #: The name used in new_game(), for example "chess".
    name: ClassVar[str]
    #: The display name, for example "Chess".
    title: ClassVar[str]
    #: The player roles in turn order, for example ("white", "black").
    roles: ClassVar[tuple[str, ...]]
    #: True if players can offer and accept draws.
    draw_offers: ClassVar[bool] = True
    #: True if the player to move can claim a draw (see draw_claim).
    draw_claims: ClassVar[bool] = False
    #: The result text for a draw.
    draw_result: ClassVar[str] = "1/2-1/2"

    # -- positions --------------------------------------------------------
    @abstractmethod
    def initial_state(self, options: dict) -> Any:
        """Return the start position for the game options."""

    @abstractmethod
    def load_state(self, text: str) -> Any:
        """Return a state from its text form. Raise InvalidPosition if it is not valid."""

    @abstractmethod
    def dump_state(self, state: Any) -> str:
        """Return the text form of a state (for chess, a FEN string)."""

    def to_data(self, state: Any) -> dict:
        """Return everything about the current state that the rules need later,
        as JSON data. Override this if the position text is not enough (chess
        also needs the earlier positions, for repetitions)."""
        return {"position": self.dump_state(state)}

    def from_data(self, data: dict) -> Any:
        """Return the state that to_data() saved."""
        return self.load_state(data["position"])

    def restore(self, positions: list[str]) -> Any:
        """Return the full state at the last of these positions (the text forms
        from the start of the game). Used when moves are taken back."""
        return self.load_state(positions[-1])

    def validate_options(self, options: dict) -> dict:
        """Return the game options with defaults filled in. Raise ValueError if they are not valid."""
        return dict(options)

    # -- turns ------------------------------------------------------------
    @abstractmethod
    def to_move(self, state: Any) -> str | None:
        """Return the role that acts next, or None if nobody can act."""

    @abstractmethod
    def legal_actions(self, state: Any) -> list[str]:
        """Return all legal actions in the notation that players use."""

    @abstractmethod
    def parse_action(self, state: Any, text: str) -> Any:
        """Return the action that the text means. Raise IllegalAction if it is not legal."""

    @abstractmethod
    def apply(self, state: Any, action: Any) -> tuple[Any, dict]:
        """Apply a legal action.

        Return the new state and a dict with two strings:
        "action", the exact form that is stored in the record (for chess, UCI),
        and "notation", the form that is shown to people (for chess, SAN).
        """

    @abstractmethod
    def outcome(self, state: Any) -> Outcome | None:
        """Return the outcome if the position ends the game, else None."""

    def draw_claim(self, state: Any) -> str | None:
        """Return the reason if the player to move can claim a draw in this
        position (for chess: threefold repetition or the fifty-move rule), else None."""
        return None

    def win_result(self, winner: str) -> str:
        """Return the result text for a win by this role."""
        return "1-0" if winner == self.roles[0] else "0-1"

    def opponent(self, role: str) -> str:
        return self.roles[(self.roles.index(role) + 1) % len(self.roles)]

    def resign(self, state: Any, role: str, level: str | None = None) -> Outcome:
        """Return the outcome when role resigns. Raise IllegalAction if the rules
        do not allow it now. level is for games that resign at a value (backgammon)."""
        if level is not None:
            raise IllegalAction(f"{self.title} has no resignation levels.")
        winner = self.opponent(role)
        return Outcome(self.win_result(winner), winner, f"{role} resigned")

    # -- chance (for games with dice) ------------------------------------
    def chance_pending(self, state: Any) -> bool:
        """Return True if the next step is a random event, such as a dice roll."""
        return False

    def roll(self, state: Any, rng: Any) -> str:
        """Return the text of a new random event, made with rng (random.Random)."""
        raise NotImplementedError

    def apply_chance(self, state: Any, value: str) -> Any:
        """Return the state after the random event value."""
        raise NotImplementedError

    def chance_notation(self, state: Any, value: str) -> str:
        """Return the text that the history shows for the random event value in state."""
        return value

    # -- text and images ------------------------------------------------
    @abstractmethod
    def describe(self, state: Any) -> str:
        """Return a text view of the position, for players and logs."""

    @abstractmethod
    def render(self, state: Any, path: str, *, last_action: str | None = None,
               caption: list[str] | None = None) -> None:
        """Write an image of the position to path (PNG)."""

    def format_moves(self, start: Any, moves: list[dict]) -> str:
        """Return the moves as text. Each move is a history entry with "role"
        (None for a random event) and "notation"."""
        return " ".join(m["notation"] for m in moves)

    def export(self, start: Any, notations: list[str], headers: dict, result: str | None) -> str | None:
        """Return the game in a standard file format (for chess, PGN), or None if there is none."""
        return None
