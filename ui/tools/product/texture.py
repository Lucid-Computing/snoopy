"""The texture of the product: writes assets/product/img/mosaic-{night,paper,cobalt}.png, a
halftone of small squares and dots made from a soft field of folds, strongest in the top right
corner. From ui/:

    uv run --with numpy --with pillow python tools/product/texture.py

One drawing, three grounds: night (the dark theme's blocks), paper (the light theme's) and cobalt
(the block that needs you). A cell's size says how strong the field is there; so does its colour,
which goes from cobalt to periwinkle to white. Each file holds two pictures, one over the other:
the ground, and the few bright cells that breathe while a run is under way (parts.css, group 6).
Drawn at two pixels a CSS pixel, on a grid of 9 CSS pixels."""

from pathlib import Path

import numpy as np
from PIL import Image

W, H, PITCH, SCALE = 540, 306, 9, 2  # the picture and the grid in CSS pixels, pixels for each
OUT = Path(__file__).resolve().parents[2] / "assets/product/img"
SIZES = (0, 2, 3, 4, 5, 6)  # the side of a cell, in CSS pixels; up to 3 it is a dot
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 + 1 / 32
# From the weakest cells to the strongest: hex and opacity. Then the bright cells.
GROUNDS = {
    "night": ((("1b3bff", 0.6), ("1b3bff", 0.95), ("3a56ff", 1), ("93a5ff", 1)), ("ffffff", 0.95)),
    "paper": (
        (("1b3bff", 0.22), ("1b3bff", 0.4), ("1b3bff", 0.68), ("1b3bff", 0.9)),
        ("0a1fa8", 1),
    ),
    "cobalt": ((("93a5ff", 0.35), ("93a5ff", 0.6), ("93a5ff", 0.95), ("dbe0ff", 1)), ("ffffff", 1)),
}


def noise(cell: int, seed: int) -> np.ndarray:
    """Smooth noise, 0 to 1, whose hills are about ``cell`` pixels wide."""
    grid = np.random.default_rng(seed).random((H // cell + 3, W // cell + 3))
    y, x = np.mgrid[0:H, 0:W] / cell
    i, j = y.astype(int), x.astype(int)
    v, u = (t * t * t * (t * (t * 6 - 15) + 10) for t in (y - i, x - j))
    top = grid[i, j] * (1 - u) + grid[i, j + 1] * u
    low = grid[i + 1, j] * (1 - u) + grid[i + 1, j + 1] * u
    return top * (1 - v) + low * v


def field() -> np.ndarray:
    y, x = np.mgrid[0:H, 0:W].astype(float)
    bend = noise(210, 11) - 0.5
    u, v = (x + 110 * bend) / W, (y + 90 * (noise(140, 5) - 0.5)) / H
    folds = 0.5 + 0.5 * np.cos(2 * np.pi * (1.9 * (1.1 * u - 0.6 * v) + 0.9 * bend + 0.12))
    fall = np.clip((u - 0.08) / 0.92, 0, 1) ** 1.5 * np.clip(1.08 - 0.75 * v, 0, 1)
    return np.clip(fall * (0.22 + 1.0 * folds), 0, 1) * np.clip(x / 120, 0, 1)


def cells() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For each cell of the grid: its size, how strong its colour is (0 to 3), if it is bright."""
    rows, columns = H // PITCH, W // PITCH
    tone = field()[: rows * PITCH, : columns * PITCH]
    tone = tone.reshape(rows, PITCH, columns, PITCH).mean((1, 3))
    threshold = np.tile(BAYER, (rows // 4 + 1, columns // 4 + 1))[:rows, :columns]
    size = np.floor(tone * (len(SIZES) - 1) + threshold).clip(0, len(SIZES) - 1).astype(int)
    chance = np.random.default_rng(3).random((2, rows, columns))
    colour = np.floor(tone * 3.4 + (chance[0] - 0.5) * 1.5).clip(0, 3).astype(int)
    bright = (chance[1] < 0.16 * np.clip(tone * 1.5, 0, 1)) & (size > 1)
    return size, colour, bright


def shape(side: int) -> np.ndarray:
    """A cell of ``side`` CSS pixels, as opacity: a dot when it is small, else a square."""
    n = side * SCALE
    if side > 3:
        return np.ones((n, n))
    y, x = np.mgrid[0:n, 0:n] + 0.5 - n / 2
    return np.clip(n / 2 + 0.5 - np.hypot(x, y), 0, 1)


def draw(ground: str) -> None:
    inks, light = GROUNDS[ground]
    picture = np.zeros((2 * H * SCALE, W * SCALE, 4), np.uint8)
    size, colour, bright = cells()
    for row, column in zip(*size.nonzero(), strict=True):
        side = SIZES[size[row, column]]
        ink, opacity = light if bright[row, column] else inks[colour[row, column]]
        top = (row * PITCH * SCALE) + (PITCH - side) * SCALE // 2 + bright[row, column] * H * SCALE
        left = (column * PITCH * SCALE) + (PITCH - side) * SCALE // 2
        spot = picture[top : top + side * SCALE, left : left + side * SCALE]
        spot[..., :3] = [int(ink[k : k + 2], 16) for k in (0, 2, 4)]
        spot[..., 3] = np.round(255 * opacity * shape(side))
    path = OUT / f"mosaic-{ground}.png"
    indexed = Image.fromarray(picture).quantize(64, method=Image.Quantize.FASTOCTREE)
    indexed.save(path, optimize=True)
    print(path.name, path.stat().st_size, "bytes")


for name in GROUNDS:
    draw(name)
