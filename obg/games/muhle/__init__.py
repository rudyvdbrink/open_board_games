"""Mühle (Nine Men's Morris): the Game class that connects the rules to the framework."""

from __future__ import annotations

from dataclasses import replace

from ..base import Game, Outcome
from . import rules
from .rules import MState


class Muhle(Game):
    """Mühle with 9 pieces each, jumping with 3 pieces, and the tournament draw
    rules (threefold repetition, 20 moves by each player without a mill).

    Moves: place "d1"; move or jump "d1-d2"; after closing a mill add the piece
    to remove: "d1xa4" or "d1-d2xa4".

    Options: none.
    """

    name = "muhle"
    title = "Mühle"
    roles = ("white", "black")

    def validate_options(self, options: dict) -> dict:
        if options:
            raise ValueError("Mühle has no options.")
        return {}

    def initial_state(self, options: dict) -> MState:
        return rules.start_state()

    def load_state(self, text: str) -> MState:
        return rules.load(text)

    def dump_state(self, state: MState) -> str:
        return rules.dump(state)

    def to_data(self, state: MState) -> dict:
        return {"position": rules.dump(state), "keys": list(state.keys)}

    def from_data(self, data: dict) -> MState:
        return replace(rules.load(data["position"]), keys=tuple(data["keys"]))

    def restore(self, positions: list[str]) -> MState:
        return rules.restore(positions)

    def to_move(self, state: MState) -> str:
        return rules.ROLES[state.turn]

    def legal_actions(self, state: MState) -> list[str]:
        return rules.legal_actions(state)

    def parse_action(self, state: MState, text: str) -> tuple:
        return rules.parse_action(state, text)

    def apply(self, state: MState, action: tuple) -> tuple[MState, dict]:
        text = rules.notation(action)
        return rules.apply(state, action), {"action": text, "notation": text}

    def outcome(self, state: MState) -> Outcome | None:
        return rules.outcome(state)

    def describe(self, state: MState) -> str:
        return rules.describe(state)

    def render(self, state: MState, path: str, *, last_action: str | None = None,
               caption: list[str] | None = None) -> None:
        from .render import render_board
        render_board(state, path, last_action=last_action, caption=caption)


__all__ = ["Muhle", "MState"]
