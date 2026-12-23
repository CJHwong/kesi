#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Draw every pose, then write ../hooks/art.ts and, on request, a preview image.

Usage: build.py [--preview poses.png] [--check]
       build.py --module work --preview work.png   (one module; art.ts stays as it is)

--check writes nothing and exits 1 when art.ts differs from the drawings.
"""

import argparse
import importlib
import pathlib
import sys

from PIL import Image, ImageDraw

import shapes
import tricks

ART_FILE = pathlib.Path(__file__).parent.parent / "hooks" / "art.ts"
# The name of each drawing color. hooks/coats.ts gives the name its real color.
SHADES = {
    shapes.FUR: "fur",
    shapes.DARK: "stripe",
    shapes.SHADE: "shade",
    shapes.CREAM: "cream",
    shapes.BELLY: "belly",
    shapes.EYE: "eye",
    shapes.PUPIL: "pupil",
    shapes.NOSE: "nose",
    shapes.DUNG: "dung",
    shapes.DUNGL: "dungLight",
    tricks.CARTON: "carton",
    tricks.SAND: "sand",
    tricks.MUG: "mug",
    tricks.RED: "laser",
    tricks.STINK: "stink",
    tricks.MOUSE: "mouse",
    shapes.PAPER: "paper",
    shapes.GOLD: "gold",
    shapes.STEEL: "steel",
    shapes.LEAF: "leaf",
    shapes.SKY: "sky",
    shapes.FLAME: "flame",
}
# Each module holds the poses of one kind of scene, as POSES.
MODULES = ("shapes", "tricks", "work", "news", "company", "play", "seasons")
HEADER = """import type { Pose } from '../types'
import type { Shade } from './coats'

// Written by art/build.py. Change the drawings there, not this file.
// Every row is a list of runs, 26 cells wide in all, in one shade over another;
// the first row ends at its last block. A coat gives each shade its color.
export type Run = readonly [text: string, shade?: Shade, background?: Shade]
"""


def constant(shade):
    return "DUNG_LIGHT" if shade == "dungLight" else shade.upper()


def run_text(run):
    text, *colors = run
    names = [constant(SHADES[color]) for color in colors if color is not None]
    return "[" + ", ".join([f"'{text}'", *names]) + "]"


def pose_text(name, rows):
    top, *others = rows
    if top and top[-1][1] is None:
        top = top[:-1]
    lines = [f"    [{', '.join(map(run_text, row))}]," for row in [top, *others]]
    return "\n".join([f"  {name}: [", *lines, "  ],"])


def art_text(poses):
    constants = [f"const {constant(shade)} = '{shade}'" for shade in SHADES.values()]
    drawn = [pose_text(name, rows) for name, rows in poses.items()]
    opening = "export const POSES: Record<Pose, readonly (readonly Run[])[]> = {"
    return "\n".join([HEADER, *constants, "", opening, *drawn, "}", ""])


def paint_pose(pen, rows, left, top):
    for row, runs in enumerate(rows):
        cells = [(glyph, color, back) for text, color, back in runs for glyph in text]
        for column, cell in enumerate(cells):
            paint_cell(pen, cell, left + column * 12, top + row * 28)


def paint_cell(pen, cell, left, top):
    glyph, color, back = cell
    bits = shapes.value(glyph)
    for block in range(6):
        shown = color if bits >> block & 1 else back
        if shown is None:
            continue
        x, y = left + block % 2 * 6, top + block // 2 * 28 // 3
        pen.rectangle([x, y, x + 5, y + 9], fill=shown)


def write_preview(poses, path):
    columns, width, height = 4, 328, 168
    sheet = Image.new("RGB", (columns * width, -(-len(poses) // columns) * height), (38, 40, 48))
    pen = ImageDraw.Draw(sheet)
    for index, (name, rows) in enumerate(poses.items()):
        left, top = index % columns * width + 8, index // columns * height + 20
        pen.text((left, top - 14), name, fill=(170, 170, 170))
        paint_pose(pen, rows, left, top)
    sheet.save(path)


def poses_of(modules):
    poses = {}
    for name in modules:
        added = importlib.import_module(name).POSES
        twice = poses.keys() & added.keys()
        if twice:
            sys.exit(f"{name}.py names a pose again: {', '.join(sorted(twice))}")
        poses |= added
    return poses


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preview", metavar="FILE")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--module", choices=MODULES)
    options = parser.parse_args()
    poses = poses_of([options.module] if options.module else MODULES)
    text = art_text(poses)

    if options.preview:
        write_preview(poses, options.preview)
    if options.module:
        return
    if options.check:
        sys.exit(0 if ART_FILE.read_text() == text else "art.ts differs from the drawings")
    ART_FILE.write_text(text)


if __name__ == "__main__":
    main()
