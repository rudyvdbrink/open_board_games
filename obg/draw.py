"""Shared helpers for board images: finding fonts on the machine.

No font files are included in this project. The helpers look for a font in
this order: the file in the OBG_FONT environment variable, the DejaVu Sans font
that matplotlib ships (present in the llmlynx sandbox), and common system fonts.
If none is found, Pillow's built-in font is used.
"""

from __future__ import annotations

import importlib.util
import os
from functools import lru_cache
from pathlib import Path

FONT_ENV = "OBG_FONT"

# Fonts that have the chess symbols U+2654 to U+265F.
SYMBOL_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/seguisym.ttf",
    "/System/Library/Fonts/Apple Symbols.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
]

# Fonts for labels and captions.
TEXT_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
]


def _matplotlib_font(name: str) -> str | None:
    """Return the path of a font that matplotlib ships, without importing matplotlib."""
    try:
        spec = importlib.util.find_spec("matplotlib")
    except (ImportError, ValueError):
        return None
    if not spec or not spec.submodule_search_locations:
        return None
    for base in spec.submodule_search_locations:
        path = Path(base) / "mpl-data" / "fonts" / "ttf" / name
        if path.is_file():
            return str(path)
    return None


def font_candidates(kind: str) -> list[str]:
    """Return the font files to try, best first. kind is "symbols" or "text"."""
    found = []
    env = os.environ.get(FONT_ENV)
    if env:
        found.append(env)
    mpl = _matplotlib_font("DejaVuSans.ttf")
    if mpl:
        found.append(mpl)
    found += SYMBOL_FONTS if kind == "symbols" else TEXT_FONTS
    return [p for p in found if Path(p).is_file()]


@lru_cache(maxsize=32)
def _truetype(path: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, size)


def _ink(font, char: str) -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("L", (64, 64), 0)
    ImageDraw.Draw(img).text((4, 4), char, font=font, fill=255)
    return img.tobytes()


def _has_glyph(font, char: str) -> bool:
    """Return True if the font draws char, and not its "missing glyph" box."""
    try:
        drawn = _ink(font, char)
        return any(drawn) and drawn != _ink(font, "\u0378")   # U+0378 is not assigned
    except Exception:
        return False


def symbol_font_path(probe: str = "\u265a") -> str | None:
    """Return the path of a font that has the character probe, or None."""
    for path in font_candidates("symbols"):
        try:
            if _has_glyph(_truetype(path, 40), probe):
                return path
        except OSError:
            continue
    return None


def text_font(size: int):
    """Return a font for labels at the given pixel size."""
    from PIL import ImageFont
    for path in font_candidates("text"):
        try:
            return _truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                   # Pillow before 10.1
        return ImageFont.load_default()


def wrap(lines: list[str], font, width: int) -> list[str]:
    """Return the lines, broken at spaces so that each fits in width pixels."""
    out = []
    for line in lines:
        words, current = line.split(" "), ""
        for word in words:
            test = f"{current} {word}" if current else word
            if current and font.getlength(test) > width:
                out.append(current)
                current = word.lstrip()
            else:
                current = test
        out.append(current)
    return out


def truetype(path: str, size: int):
    """Return the font file at path at the given pixel size (cached)."""
    return _truetype(path, size)
