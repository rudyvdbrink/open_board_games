"""Tokens: who may act in a secured game.

A game made with an admin token is secured. The tokens of the players are
derived from the admin token, one per role (see derive()). So the user keeps
three secrets, for example in llmlynx: the admin token for the orchestrator,
and one token for each player. The game file stores only SHA-256 hashes of
the tokens.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets


def digest(token: str) -> str:
    """Return the hash of a token that the game file stores."""
    return hashlib.sha256(("obg-token:" + token).encode()).hexdigest()


def derive(admin_token: str, role: str) -> str:
    """Return the token of a role (such as "white"), derived from the admin token."""
    return hmac.new(admin_token.encode(), ("obg-role:" + role).encode(), hashlib.sha256).hexdigest()


def new_admin_token() -> str:
    """Return a new random admin token."""
    return secrets.token_urlsafe(32)


def match(token: str, hashes: dict[str, str]) -> str | None:
    """Return the name (such as "admin" or "white") whose stored hash fits token, or None."""
    value = digest(token)
    for name, stored in hashes.items():
        if isinstance(stored, str) and hmac.compare_digest(stored, value):
            return name
    return None
