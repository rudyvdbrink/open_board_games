# open_board_games

Board games for AI agents, in plain Python. Agents create a game, play moves
that are checked against the rules, and look at earlier positions. After each
change a PNG of the board is written to disk, so people can follow the game.

Games: chess, backgammon and mühle.

The code has no network access, no server and no process that keeps running.
Every call loads the current state from the game file, applies one move, and
saves the new state. 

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
| `new_game(game, game_id, token=, players=, options=)` | admin | Make a game. Chess option: `{"fen": ...}` for another start position. Backgammon and Mühle have no options. |
| `play(game_id, move, token=, offer_draw=False)` | player | Play a move (see the notation per game below). |
| `claim_draw(game_id, move=None, token=)` | player | Chess: claim a draw (threefold repetition or fifty-move rule), now or with an intended move. |
| `resign(game_id, token=, level=None)` | player | Resign. Backgammon: only without contact, with `level` `"single"`, `"gammon"` or `"backgammon"`. |
| `accept_draw(game_id, token=)` | player | Accept the draw that the opponent offered (chess, Mühle). |
| `state(game_id, ply=None)` | anyone | The position now, or after move number `ply` (0 is the start, -1 is now). |
| `legal_moves(game_id)` | anyone | The legal moves of the side to move. |
| `history(game_id)` | anyone | All moves (and dice rolls), and for chess the game as PGN. |
| `render(game_id, ply=None)` | anyone | Draw the position now or after move `ply` to a PNG. |
| `list_games()` | anyone | All games with their status. |
| `set_position(game_id, position, token=)` | admin | Put a new position on the board, in the text form that `state()` shows as `position`. |
| `undo(game_id, plies=1, token=)` | admin | Take back moves. |
| `end_game(game_id, result, reason=, token=)` | admin | End the game with a result (`"white"`, `"black"` or `"draw"`). |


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

