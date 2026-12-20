"""Errors that the API raises."""


class GameError(Exception):
    """A request that cannot be done, for example an unknown game id, a wrong
    token, a move out of turn, or a move after the game is over.

    An illegal move does not raise this error: play() returns a result with
    ok=False, the reason and the legal moves, so the player can try again.
    """
