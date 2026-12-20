"""Play complete games between simple bots on this machine.

This tests the framework the way an orchestrator will use it: it makes a
secured game with an admin token and lets each bot move with its own player
token through the public functions. The bots see only what an agent sees:
the result of obg.state(). A bot claims a draw when the rules allow it.

Usage (from the repository root):
    python harness/run_match.py --game chess --white greedy --black random --games 3
    python harness/run_match.py --game backgammon --games 3
    python harness/run_match.py --game muhle --games 3

Bots:
    random   plays a random legal move (in backgammon it mostly rolls, and
             takes most doubles).
    greedy   chess only: mates if it can, else takes the most valuable piece,
             else gives check, else plays a random move.
    sloppy   like random, but writes an illegal move 1 time in 5.
"""

from __future__ import annotations

import argparse
import os
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import obg  # noqa: E402

VALUES = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}


def board_from_fen(fen: str) -> dict[str, str]:
    """Return {square: piece letter} from the board part of a FEN."""
    squares = {}
    for i, row in enumerate(fen.split()[0].split("/")):
        f = 0
        for ch in row:
            if ch.isdigit():
                f += int(ch)
            else:
                squares["abcdefgh"[f] + str(8 - i)] = ch
                f += 1
    return squares


class RandomBot:
    def __init__(self, rng: random.Random):
        self.rng = rng

    def choose(self, view: dict) -> str:
        moves = view["legal_moves"]
        if moves == ["roll", "double"]:
            return "double" if self.rng.random() < 0.05 else "roll"
        if moves == ["take", "pass"]:
            return "take" if self.rng.random() < 0.75 else "pass"
        return self.rng.choice(moves)


class GreedyBot(RandomBot):
    def choose(self, view: dict) -> str:
        moves = view["legal_moves"]
        mates = [m for m in moves if m.endswith("#")]
        if mates:
            return mates[0]
        board = board_from_fen(view["position"])
        best, best_value = [], 0
        for m in moves:
            if "x" not in m:
                continue
            target = re.findall(r"[a-h][1-8]", m)[-1]
            value = VALUES.get(board.get(target, "p").lower(), 1)   # empty target: en passant
            if value > best_value:
                best, best_value = [m], value
            elif value == best_value:
                best.append(m)
        if best:
            return self.rng.choice(best)
        checks = [m for m in moves if m.endswith("+")]
        return self.rng.choice(checks or moves)


class SloppyBot(RandomBot):
    def choose(self, view: dict) -> str:
        if self.rng.random() < 0.2:
            return self.rng.choice(["Ke9", "Qz4", "e5e4", "O-O-O-O", "hello"])
        return super().choose(view)


BOTS = {"random": RandomBot, "greedy": GreedyBot, "sloppy": SloppyBot}


def play_game(game: str, game_id: str, bots: dict, admin: str, images: bool, quiet: bool) -> dict:
    obg.new_game(game, game_id, token=admin,
                 players={role: type(bot).__name__ for role, bot in bots.items()}, image=images)
    tokens = {role: obg.derive_token(admin, role) for role in bots}
    calls, started = 0, time.perf_counter()
    while True:
        view = obg.state(game_id)
        if view["status"] != "ongoing":
            break
        role = view["to_move"]
        if view.get("draw_claim"):
            result = obg.claim_draw(game_id, token=tokens[role], image=images)
        else:
            result = obg.play(game_id, bots[role].choose(view), token=tokens[role], image=images)
        calls += 1
        if not quiet:
            print(f"  {result['message']}")
    seconds = time.perf_counter() - started
    history = obg.history(game_id)
    record = obg.store.game_dir(game_id) / ("game.pgn" if history["export"] else "moves.txt")
    record.write_text(history["export"] or history["moves_text"], encoding="utf-8")
    return {"id": game_id, "result": view["result"], "reason": view["reason"], "plies": view["ply"],
            "calls": calls, "seconds": seconds, "record": str(record), "image": view.get("image")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", choices=sorted(obg.games.GAMES), default="chess")
    parser.add_argument("--white", choices=BOTS, default="random")
    parser.add_argument("--black", choices=BOTS, default="random")
    parser.add_argument("--games", type=int, default=1)
    parser.add_argument("--seed", type=int, default=None, help="seed for the bots, for repeatable games")
    parser.add_argument("--home", help="folder for the game records (default: the games folder)")
    parser.add_argument("--no-images", action="store_true", help="skip the board image after each move")
    parser.add_argument("--quiet", action="store_true", help="do not print each move")
    args = parser.parse_args()

    if args.game != "chess" and "greedy" in (args.white, args.black):
        parser.error("the greedy bot plays chess only")
    if args.home:
        os.environ["OBG_HOME"] = args.home
    rng = random.Random(args.seed)
    admin = obg.auth.new_admin_token()
    bots = {"white": BOTS[args.white](rng), "black": BOTS[args.black](rng)}
    summary = []
    run = time.strftime("%Y%m%d-%H%M%S")
    for n in range(1, args.games + 1):
        game_id = f"{args.game}-{run}-{n}"
        print(f"Game {game_id}: {args.white} (white) vs {args.black} (black)")
        g = play_game(args.game, game_id, bots, admin, not args.no_images, args.quiet)
        per_call = g["seconds"] / max(1, g["calls"]) * 1000
        print(f"  {g['result']} ({g['reason']}) after {g['plies']} plies, "
              f"{per_call:.0f} ms per call.")
        print(f"  Moves: {g['record']}")
        summary.append(g)
    if len(summary) > 1:
        tally = {}
        for g in summary:
            tally[g["result"]] = tally.get(g["result"], 0) + 1
        print("Results: " + ", ".join(f"{k}: {v}" for k, v in sorted(tally.items())))


if __name__ == "__main__":
    main()
