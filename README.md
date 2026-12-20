# open_board_games

Board games for AI agents, in plain Python. Agents create a game, play moves
that are checked against the rules, and look at earlier positions. After each
change a PNG of the board is written to disk, so people can follow the game.

Chess works now. Backgammon and Mühle come later.

The code has no network access, no server and no process that keeps running.
Every call loads the current state from the game file, applies one move, and
saves the new state. This fits the llmlynx sandbox, where each code run is a
new process and only files are kept. The only dependency is Pillow, for the board images.

## Use in the llmlynx sandbox

Clone the repository into the sandbox with the git tool. Then, in a Python run:

```python
import sys; sys.path.insert(0, "/sandbox/open_board_games")
import obg

print(obg.new_game("chess", "match-1", players={"white": "Agent A", "black": "Agent B"}))
print(obg.state("match-1"))          # board, status and legal moves
print(obg.play("match-1", "e4"))     # a move for the side to move
```

The `sys.path` line is needed because the sandbox runs code from `/tmp/code`,
not from the sandbox folder. Each result prints as text; it is also a dict
with the same information as data (`result["ok"]`, `result["legal_moves"]`, ...).

The board image of a game is `games/<game id>/board.png` in the repository
folder. An agent can show it in the chat with
`![board](/sandbox/open_board_games/games/match-1/board.png)`.

## Functions

| Function | Who | What it does |
|---|---|---|
| `games()` | anyone | The games that can be played. |
| `new_game(game, game_id, token=, players=, options=)` | admin | Make a game. Chess option: `{"fen": ...}` for another start position. |
| `play(game_id, move, token=, offer_draw=False)` | player | Play a move. Chess takes SAN (`Nf3`, `O-O`, `e8=Q`) or coordinates (`g1f3`). |
| `claim_draw(game_id, move=None, token=)` | player | Claim a draw (threefold repetition or fifty-move rule), now or with an intended move. |
| `resign(game_id, token=)` | player | Resign. |
| `accept_draw(game_id, token=)` | player | Accept the draw that the opponent offered. |
| `state(game_id, ply=None)` | anyone | The position now, or after move number `ply` (0 is the start, -1 is now). |
| `legal_moves(game_id)` | anyone | The legal moves of the side to move. |
| `history(game_id)` | anyone | All moves, and the game as PGN. |
| `render(game_id, ply=None)` | anyone | Draw the position now or after move `ply` to a PNG. |
| `list_games()` | anyone | All games with their status. |
| `set_position(game_id, position, token=)` | admin | Put a new position on the board (a FEN for chess). |
| `undo(game_id, plies=1, token=)` | admin | Take back moves. |
| `end_game(game_id, result, reason=, token=)` | admin | End the game with a result (`"white"`, `"black"` or `"draw"`). |

An illegal move does not raise an error: `play()` returns `ok=False` with the
reason and the legal moves, and changes nothing. Other problems (unknown game, wrong token,
not your turn, game over) raise `obg.GameError` with an explanation.

Chess follows the FIDE Laws of Chess. The game ends by itself on checkmate,
stalemate, a dead position (insufficient material), fivefold repetition and
the 75-move rule. Threefold repetition and the fifty-move rule give the player
to move the right to claim a draw with `claim_draw()`; `state()` says when a
claim is possible. As in the rules, a claim with an intended move that turns
out invalid still plays the move, and every claim also counts as a draw offer.

## Tokens

A game made without a token is open: anyone can move for the side to move.

A game made with an admin token is secured. Each player then needs the token
of their color, which is derived from the admin token:

```python
obg.derive_token(admin_token, "white")
obg.derive_token(admin_token, "black")
```

So you keep three secrets: the admin token for the orchestrator, and the white
and black tokens for the two players. A call without `token=` reads the
environment variable `OBG_TOKEN`, so a token can be put into a run without the
agent seeing it. Reading a game needs no token.

The game file stores only hashes of the tokens. The tokens control who may
act through the functions; they do not stop an agent from editing the game
files directly.

## Local testing

```
python -m unittest discover -s tests
python harness/run_match.py --white greedy --black random --games 3
```

The harness plays complete secured games between simple bots (`random`,
`greedy`, `sloppy`) through the same functions an orchestrator uses. Set
`OBG_DEEP_PERFT=1` to also run the slow move generator tests.

Game files go to the `games` folder in the repository, or to the folder in
the `OBG_HOME` environment variable.

## Adding a game

Write a subclass of `obg.games.base.Game` (the rules: positions, legal moves,
applying a move, game end, text and image) and add it to `GAMES` in
`obg/games/__init__.py`. The framework handles game files, tokens, turns,
history and images. Games with dice can use the chance hooks in the base class.
