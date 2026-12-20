"""Backgammon: the Game class that connects the backgammon rules to the framework."""

from __future__ import annotations

from ..base import Game, Outcome
from . import rules
from .rules import BGState


class Backgammon(Game):
    """A single game of backgammon with the doubling cube.

    Actions, in the player's own numbering of the points:
        "roll" or "double" at the start of a turn (only "roll" is asked when
        the player cannot double: then the dice are rolled at once);
        "take" or "pass" after the opponent doubles;
        a play of the dice such as "24/18 13/11", "bar/22 6/off" or "6/2(2)".
    The game is played to the end, or ended by passing a double. A player may
    concede only when no contact remains (resign with level "single", "gammon"
    or "backgammon"). There are no draws.

    Options: none.
    """

    name = "backgammon"
    title = "Backgammon"
    roles = ("white", "black")
    draw_offers = False

    def validate_options(self, options: dict) -> dict:
        if options:
            raise ValueError("Backgammon has no options.")
        return {}

    def initial_state(self, options: dict) -> BGState:
        return rules.start_state()

    def load_state(self, text: str) -> BGState:
        return rules.load(text)

    def dump_state(self, state: BGState) -> str:
        return rules.dump(state)

    def to_move(self, state: BGState) -> str | None:
        return rules.to_move(state)

    def legal_actions(self, state: BGState) -> list[str]:
        return rules.legal_actions(state)

    def parse_action(self, state: BGState, text: str):
        return rules.parse_action(state, text)

    def apply(self, state: BGState, action) -> tuple[BGState, dict]:
        return rules.apply(state, action)

    def outcome(self, state: BGState) -> Outcome | None:
        return rules.outcome(state)

    def win_result(self, winner: str) -> str:
        return rules.result_text(winner, 1)

    def resign(self, state: BGState, role: str, level: str | None = None) -> Outcome:
        return rules.resign(state, role, level)

    def chance_pending(self, state: BGState) -> bool:
        return rules.chance_pending(state)

    def roll(self, state: BGState, rng) -> str:
        return f"{rng.randint(1, 6)}-{rng.randint(1, 6)}"

    def apply_chance(self, state: BGState, value: str) -> BGState:
        return rules.apply_chance(state, value)

    def chance_notation(self, state: BGState, value: str) -> str:
        return rules.chance_notation(state, value)

    def describe(self, state: BGState) -> str:
        return rules.describe(state)

    def render(self, state: BGState, path: str, *, last_action: str | None = None,
               caption: list[str] | None = None) -> None:
        from .render import render_board
        render_board(state, path, caption=caption)

    def format_moves(self, start: BGState, moves: list[dict]) -> str:
        return "\n".join(m["notation"] if m["role"] is None else f"{m['role'].capitalize()}: {m['notation']}"
                         for m in moves)


__all__ = ["Backgammon", "BGState"]
