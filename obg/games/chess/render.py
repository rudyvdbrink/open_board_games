"""Draw a chess position as a PNG image with Pillow.

The pieces are the chess symbols of a font on the machine (see obg.draw). If
no font has them, each piece is drawn as a disc with its letter.
"""

from __future__ import annotations

from functools import lru_cache

from ... import draw
from . import movegen as mg
from .rules import ChessState

SQUARE = 80
BORDER = 30
LINE = 26

BACKGROUND = (38, 36, 33)
LIGHT = (240, 217, 181)
DARK = (181, 136, 99)
LAST_LIGHT = (246, 234, 113)
LAST_DARK = (218, 195, 80)
CHECK = (226, 84, 70)
TEXT = (235, 235, 235)
COORD = (190, 190, 190)

OUTLINE = {mg.KING: "♔", mg.QUEEN: "♕", mg.ROOK: "♖",
           mg.BISHOP: "♗", mg.KNIGHT: "♘", mg.PAWN: "♙"}
SOLID = {mg.KING: "♚", mg.QUEEN: "♛", mg.ROOK: "♜",
         mg.BISHOP: "♝", mg.KNIGHT: "♞", mg.PAWN: "♟"}
LETTER = {mg.KING: "K", mg.QUEEN: "Q", mg.ROOK: "R", mg.BISHOP: "B", mg.KNIGHT: "N", mg.PAWN: "P"}


def _glyph_mask(font_path: str, char: str, size: int):
    """Return an L image of char, centered in a size x size tile by its ink."""
    from PIL import Image, ImageDraw
    font = draw.truetype(font_path, int(size * 0.84))
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    left, top, right, bottom = d.textbbox((0, 0), char, font=font)
    x = (size - (right - left)) / 2 - left
    y = (size - (bottom - top)) / 2 - top
    d.text((x, y), char, font=font, fill=255)
    return mask


@lru_cache(maxsize=32)
def _piece_tile(ptype: int, color: int, size: int, font_path: str | None):
    """Return an RGBA tile of one piece."""
    from PIL import Image, ImageDraw, ImageFilter
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    if font_path is None:
        d = ImageDraw.Draw(tile)
        pad = size // 8
        fill, ink = ((250, 250, 250), (20, 20, 20)) if color == mg.WHITE else ((25, 25, 25), (245, 245, 245))
        d.ellipse((pad, pad, size - pad, size - pad), fill=fill, outline=(20, 20, 20), width=2)
        font = draw.text_font(size // 2)
        d.text((size / 2, size / 2), LETTER[ptype], font=font, fill=ink, anchor="mm")
        return tile
    if color == mg.WHITE:
        # The outline symbol, with its inside filled white. The inside is every
        # pixel that a flood fill from the tile corner cannot reach.
        stroke = _glyph_mask(font_path, OUTLINE[ptype], size)
        regions = stroke.point(lambda v: 255 if v > 90 else 0)
        ImageDraw.floodfill(regions, (0, 0), 128)
        inside = regions.point(lambda v: 255 if v == 0 else 0).filter(ImageFilter.MaxFilter(3))
        tile.paste((255, 255, 255, 255), mask=inside)
        tile.paste((0, 0, 0, 255), mask=stroke)
    else:
        body = _glyph_mask(font_path, SOLID[ptype], size)
        tile.paste((10, 10, 10, 255), mask=body)
    return tile


def _square_xy(sq: int, top: int) -> tuple[int, int]:
    return BORDER + (sq & 7) * SQUARE, top + (7 - (sq >> 4)) * SQUARE


def render_board(state: ChessState, path: str, *, last_action: str | None = None,
                 caption: list[str] | None = None) -> None:
    """Write a PNG of the position to path, White at the bottom.

    last_action: the last move in UCI (such as "e2e4"); its squares are highlighted.
    caption: lines of text above the board.
    """
    from PIL import Image, ImageDraw

    b = state.board
    width = 2 * BORDER + 8 * SQUARE
    label = draw.text_font(18)
    caption = draw.wrap(caption or [], label, width - 2 * BORDER)
    cap_h = 10 + LINE * len(caption) if caption else 0
    height = cap_h + 2 * BORDER + 8 * SQUARE
    img = Image.new("RGB", (width, height), BACKGROUND)
    d = ImageDraw.Draw(img)

    for i, line in enumerate(caption):
        d.text((BORDER, 8 + i * LINE), line, font=label, fill=TEXT)

    top = cap_h + BORDER
    last = set()
    if last_action and len(last_action) >= 4:
        try:
            last = {mg.str_to_sq(last_action[0:2]), mg.str_to_sq(last_action[2:4])}
        except ValueError:
            last = set()
    check_sq = b.king_sq[b.side] if state.in_check() else None
    font_path = draw.symbol_font_path()

    for sq in mg.VALID_SQUARES:
        x, y = _square_xy(sq, top)
        light = ((sq & 7) + (sq >> 4)) % 2 == 1
        color = (LAST_LIGHT if light else LAST_DARK) if sq in last else (LIGHT if light else DARK)
        d.rectangle((x, y, x + SQUARE - 1, y + SQUARE - 1), fill=color)
        if sq == check_sq:
            pad = 4
            d.ellipse((x + pad, y + pad, x + SQUARE - pad, y + SQUARE - pad), fill=CHECK)
        piece = b.board[sq]
        if piece:
            tile = _piece_tile(piece & 7, piece >> 3, SQUARE, font_path)
            img.paste(tile, (x, y), tile)

    coord = draw.text_font(15)
    for f in range(8):
        cx = BORDER + f * SQUARE + SQUARE // 2
        d.text((cx, top + 8 * SQUARE + BORDER // 2), "abcdefgh"[f], font=coord, fill=COORD, anchor="mm")
    for r in range(8):
        cy = top + (7 - r) * SQUARE + SQUARE // 2
        d.text((BORDER // 2, cy), str(r + 1), font=coord, fill=COORD, anchor="mm")

    img.save(path, "PNG", optimize=True)

