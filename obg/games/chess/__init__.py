"""Chess: the Game class that connects the chess rules to the framework."""

from __future__ import annotations

from ..base import Game, InvalidPosition, Outcome
from . import movegen as mg
from . import rules
from .rules import START_FEN, ChessState


class Chess(Game):
    """Standard chess (FIDE rules).

    The game ends by itself on checkmate, stalemate, a dead position, fivefold
    repetition and the 75-move rule. Threefold repetition and the fifty-move
    rule give the player to move the right to claim a draw. Players write moves
    in SAN ("Nf3") or coordinates ("g1f3").

    Options:
        fen: the start position as a FEN string (default: the normal start position).
    """

    name = "chess"
    title = "Chess"
    roles = ("white", "black")
    draw_claims = True

    def validate_options(self, options: dict) -> dict:
        unknown = set(options) - {"fen"}
        if unknown:
            raise ValueError(f"Unknown chess options: {', '.join(sorted(unknown))}. The only option is 'fen'.")
        fen = options.get("fen") or START_FEN
        rules.parse_fen(fen)
        return {"fen": " ".join(fen.split())}

    def initial_state(self, options: dict) -> ChessState:
        return rules.parse_fen(options.get("fen") or START_FEN)

    def load_state(self, text: str) -> ChessState:
        return rules.parse_fen(text)

    def dump_state(self, state: ChessState) -> str:
        return rules.to_fen(state)

    def to_data(self, state: ChessState) -> dict:
        return {"fen": rules.to_fen(state), "keys": list(state.keys)}

    def from_data(self, data: dict) -> ChessState:
        state = rules.parse_fen(data["fen"])
        state.keys = tuple(data["keys"])
        return state

    def restore(self, positions: list[str]) -> ChessState:
        return rules.restore(positions)

    def to_move(self, state: ChessState) -> str:
        return rules.ROLES[state.side]

    def legal_actions(self, state: ChessState) -> list[str]:
        return rules.legal_sans(state)

    def parse_action(self, state: ChessState, text: str) -> tuple:
        return rules.parse_move(state, text)

    def apply(self, state: ChessState, action: tuple) -> tuple[ChessState, dict]:
        notation = rules.san(state, action)
        return rules.apply_move(state, action), {"action": mg.move_to_uci(action), "notation": notation}

    def outcome(self, state: ChessState) -> Outcome | None:
        return rules.outcome(state)

    def draw_claim(self, state: ChessState) -> str | None:
        return rules.draw_claim(state)

    def describe(self, state: ChessState) -> str:
        return rules.describe(state)

    def render(self, state: ChessState, path: str, *, last_action: str | None = None,
               caption: list[str] | None = None) -> None:
        from .render import render_board
        render_board(state, path, last_action=last_action, caption=caption)

    def format_moves(self, start: ChessState, moves: list[dict]) -> str:
        return rules.format_moves(start, [m["notation"] for m in moves])

    def export(self, start: ChessState, notations: list[str], headers: dict, result: str | None) -> str:
        return rules.pgn(start, notations, headers, result)


__all__ = ["Chess", "ChessState", "InvalidPosition", "START_FEN"]
