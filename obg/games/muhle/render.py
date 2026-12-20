"""Draw a Mühle position as a PNG image with Pillow."""

from __future__ import annotations

import re

from ... import draw
from .rules import INDEX, LINES, POINTS, MState, count

STEP = 90           # distance between grid columns
MARGIN = 75
R = 28              # piece radius

BACKGROUND = (38, 36, 33)
WOOD = (222, 184, 135)
LINE_COLOR = (60, 40, 25)
WHITE_FILL, WHITE_EDGE = (245, 243, 236), (70, 70, 70)
BLACK_FILL, BLACK_EDGE = (35, 35, 35), (200, 200, 200)
LAST = (230, 60, 50)
TEXT = (235, 235, 235)


def _xy(point: str, top: int) -> tuple[int, int]:
    col = "abcdefg".index(point[0])
    row = int(point[1])
    return MARGIN + col * STEP, top + MARGIN + (7 - row) * STEP


def render_board(state: MState, path: str, *, last_action: str | None = None,
                 caption: list[str] | None = None) -> None:
    from PIL import Image, ImageDraw

    size = 2 * MARGIN + 6 * STEP
    label = draw.text_font(18)
    caption = list(caption or [])
    caption.append(f"To place: White {state.hand[0]}, Black {state.hand[1]}   "
                   f"On the board: White {count(state, 0)}, Black {count(state, 1)}")
    caption = draw.wrap(caption, label, size - 40)
    cap_h = 10 + 26 * len(caption)
    img = Image.new("RGB", (size, cap_h + size), BACKGROUND)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(caption):
        d.text((20, 8 + i * 26), line, font=label, fill=TEXT)

    top = cap_h
    d.rectangle((10, top + 10, size - 10, top + size - 10), fill=WOOD)
    for line in LINES:
        d.line([_xy(line[0], top), _xy(line[2], top)], fill=LINE_COLOR, width=5)
    for p in POINTS:
        x, y = _xy(p, top)
        d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=LINE_COLOR)

    small = draw.text_font(15)
    for i, c in enumerate("abcdefg"):
        d.text((MARGIN + i * STEP, top + size - 24), c, font=small, fill=LINE_COLOR, anchor="mm")
        d.text((28, top + MARGIN + i * STEP), str(7 - i), font=small, fill=LINE_COLOR, anchor="mm")

    moved, removed = set(), None
    if last_action:
        names = re.findall(r"[a-g][1-7]", last_action.split("x")[0])
        moved = {n for n in names if n in INDEX}
        if "x" in last_action:
            removed = last_action.split("x")[1]

    for p, i in INDEX.items():
        x, y = _xy(p, top)
        if p in moved:
            d.ellipse((x - R - 6, y - R - 6, x + R + 6, y + R + 6), outline=LAST, width=4)
        v = state.board[i]
        if v:
            fill, edge = (WHITE_FILL, WHITE_EDGE) if v == 1 else (BLACK_FILL, BLACK_EDGE)
            d.ellipse((x - R, y - R, x + R, y + R), fill=fill, outline=edge, width=3)
    if removed in INDEX:
        x, y = _xy(removed, top)
        d.line([(x - 16, y - 16), (x + 16, y + 16)], fill=LAST, width=5)
        d.line([(x - 16, y + 16), (x + 16, y - 16)], fill=LAST, width=5)

    img.save(path, "PNG", optimize=True)
