"""Draw a backgammon position as a PNG image with Pillow.

White's home board is at the bottom right. The point numbers are White's;
Black's number for a point is 25 minus White's.
"""

from __future__ import annotations

from ... import draw
from .rules import BGState

PW = 50            # point width
BW = 50            # bar width
PH = 200           # point height
HALF = 230         # height of each half of the board
LEFT = 70          # room for the cube
TRAY = 70          # room for borne off checkers
TOP_MARGIN = 30
R = 22             # checker radius

BACKGROUND = (38, 36, 33)
FELT = (34, 94, 60)
LIGHT = (226, 205, 160)
DARK = (150, 62, 48)
BAR_COLOR = (92, 60, 38)
WHITE_FILL, WHITE_EDGE = (242, 240, 232), (70, 70, 70)
BLACK_FILL, BLACK_EDGE = (36, 36, 36), (190, 190, 190)
TEXT = (235, 235, 235)


def _point_x(a: int) -> tuple[int, bool]:
    """Return the left x of point a (White's numbering) and whether it is in the top row."""
    if a >= 13:
        idx, top = a - 13, True
    else:
        idx, top = 12 - a, False
    return LEFT + idx * PW + (BW if idx >= 6 else 0), top


def _checker(d, cx: float, cy: float, white: bool) -> None:
    fill, edge = (WHITE_FILL, WHITE_EDGE) if white else (BLACK_FILL, BLACK_EDGE)
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=fill, outline=edge, width=2)


def _stack(d, cx: float, y0: float, n: int, white: bool, down: bool, font) -> None:
    """Draw n checkers from y0 (the board edge) toward the middle; more than 5 show a count."""
    for i in range(min(n, 5)):
        cy = y0 + (R + i * 2 * R) * (1 if down else -1)
        _checker(d, cx, cy, white)
    if n > 5:
        cy = y0 + (R + 4 * 2 * R) * (1 if down else -1)
        d.text((cx, cy), str(n), font=font, fill=(200, 30, 30) if white else (250, 220, 90), anchor="mm")


def _die(d, x: int, y: int, value: int, white: bool, size: int = 40) -> None:
    fill, pip = ((245, 245, 240), (20, 20, 20)) if white else ((30, 30, 30), (240, 240, 240))
    d.rounded_rectangle((x, y, x + size, y + size), radius=6, fill=fill, outline=(120, 120, 120), width=2)
    spots = {1: [(2, 2)], 2: [(1, 1), (3, 3)], 3: [(1, 1), (2, 2), (3, 3)], 4: [(1, 1), (1, 3), (3, 1), (3, 3)],
             5: [(1, 1), (1, 3), (2, 2), (3, 1), (3, 3)], 6: [(1, 1), (1, 2), (1, 3), (3, 1), (3, 2), (3, 3)]}
    r = size // 10
    for gx, gy in spots[value]:
        cx, cy = x + gx * size / 4, y + gy * size / 4
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pip)


def render_board(state: BGState, path: str, *, caption: list[str] | None = None) -> None:
    from PIL import Image, ImageDraw

    board_w = 12 * PW + BW
    width = LEFT + board_w + TRAY + 20
    label = draw.text_font(18)
    caption = draw.wrap(caption or [], label, width - 40)
    cap_h = 10 + 26 * len(caption) if caption else 0
    top = cap_h + TOP_MARGIN
    height = top + 2 * HALF + TOP_MARGIN
    img = Image.new("RGB", (width, height), BACKGROUND)
    d = ImageDraw.Draw(img)
    small = draw.text_font(14)
    for i, line in enumerate(caption):
        d.text((20, 8 + i * 26), line, font=label, fill=TEXT)

    bottom = top + 2 * HALF
    d.rectangle((LEFT, top, LEFT + board_w, bottom), fill=FELT)
    bar_x = LEFT + 6 * PW
    d.rectangle((bar_x, top, bar_x + BW, bottom), fill=BAR_COLOR)

    for a in range(1, 25):
        x, is_top = _point_x(a)
        color = LIGHT if a % 2 else DARK
        if is_top:
            d.polygon([(x, top), (x + PW, top), (x + PW / 2, top + PH)], fill=color)
            d.text((x + PW / 2, top - 14), str(a), font=small, fill=TEXT, anchor="mm")
        else:
            d.polygon([(x, bottom), (x + PW, bottom), (x + PW / 2, bottom - PH)], fill=color)
            d.text((x + PW / 2, bottom + 14), str(a), font=small, fill=TEXT, anchor="mm")
        n = state.points[a]
        if n:
            _stack(d, x + PW / 2, top if is_top else bottom, abs(n), n > 0, is_top, label)

    # The bar: White's checkers in the bottom half, Black's in the top half.
    cx = bar_x + BW / 2
    if state.bar[0]:
        _stack(d, cx, top + HALF + 2, state.bar[0], True, True, label)
    if state.bar[1]:
        _stack(d, cx, top + HALF - 2, state.bar[1], False, False, label)

    # Borne off checkers, as thin bars in the tray: White at the bottom, Black at the top.
    tray_x = LEFT + board_w + 10
    for side, white in ((0, True), (1, False)):
        fill, edge = (WHITE_FILL, WHITE_EDGE) if white else (BLACK_FILL, BLACK_EDGE)
        for i in range(state.off[side]):
            y = bottom - 6 - i * 12 if white else top + 6 + i * 12
            d.rectangle((tray_x, y - 5, tray_x + TRAY - 20, y + 5), fill=fill, outline=edge)
        if state.off[side]:
            y = bottom - 6 - state.off[side] * 12 - 8 if white else top + 6 + state.off[side] * 12 + 8
            d.text((tray_x + (TRAY - 20) / 2, y), str(state.off[side]), font=small, fill=TEXT, anchor="mm")

    # The dice, in the half of the player who rolled them.
    if state.dice and state.turn is not None:
        white = state.turn == 0
        base_x = bar_x + BW + 3 * PW - 45 if white else LEFT + 3 * PW - 45
        for i, value in enumerate(state.dice):
            _die(d, base_x + i * 50, top + HALF - 20, value, white)

    # The cube: in the middle, or on the side of its owner.
    size = 40
    cube_y = top + HALF - size / 2 if state.owner is None else (bottom - size - 10 if state.owner == 0 else top + 10)
    d.rounded_rectangle((15, cube_y, 15 + size, cube_y + size), radius=6, fill=(250, 250, 250),
                        outline=(90, 90, 90), width=2)
    d.text((15 + size / 2, cube_y + size / 2), str(state.cube if state.cube > 1 else 64), font=label,
           fill=(20, 20, 20), anchor="mm")

    img.save(path, "PNG", optimize=True)
