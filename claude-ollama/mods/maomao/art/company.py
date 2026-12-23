"""Her kittens, letters and you."""

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing
from tricks import MUG, RED, R, side

INK = {"F": FUR, "D": DARK, "C": CREAM, "E": EYE, "P": PUPIL, "N": NOSE, "B": BELLY, "M": MUG}

# One letter is one block. A kitten moves by whole cells, so its face never blurs.
KITTEN = """
F......F..
FF.DD.FF..
FFFDDFFF.D
FEPFFEPF.D
FEPFFEPF.F
FFFFFFFF.F
.FCNNCF.FF
..FCCFFFF.
..CFFC....
"""
KITTEN_FLIP = "\n".join(row[::-1] for row in KITTEN.split())
# For a crowd: no tail, and narrow ears that leave a gap to the next kitten.
KITTEN_FRONT = """
.F....F.
.FF..FF.
.FFDDFF.
FEPFFEPF
FEPFFEPF
FFFFFFFF
.FCNNCF.
..FCCF..
..CFFC..
"""
KITTEN_SIDE = """
.F..F.........
.FFFFF......DD
.FFDFF......FF
FPEFFF......FF
FPEFFFFFDFDFFF
FFFFFFFFDFDFF.
NCCFFFFFDFDFF.
.CCFF.FF.FFFF.
...CC.CC.CC.CC
"""
HEART = """
NN.NN
NNNNN
.NNN.
"""
BALL = """
.MMMM.
MMMMMM
MMMMMM
.MMMM.
"""
PAW = """
.CCCCCCCC.
CCNCNNCNCC
CCCCCCCCCC
CCCNNNNCCC
CCCNNNNCCC
.CCCCCCCC.
"""


def sprite(d, picture, x, row):
    for down, letters in enumerate(picture.split()):
        for across, letter in enumerate(letters):
            if letter != ".":
                box(d, x + across, (row + down) * R, 1, R, INK[letter])


def mother(d, eyes):  # her sitting body, cut short to leave the right half free
    poly(d, curve((12, 9), (17, 4), (26, 4), (27, 12)) + [(27, 20), (10, 20)], FUR)
    stripes(d, [curve((x, 4), (x + 1.4, 7), (x + 1.4, 10), (x, 13)) for x in (21, 24.4)], 1.25)
    poly(d, [(11, 16.6), (25, 17), (26, 20), (10, 20)], BELLY)
    box(d, 14, 16, 1, R, DARK)
    box(d, 21, 13 * R, 3, R, DARK)  # folded paws
    shade(d, lambda m: line(m, [(18.5, 17.8), (18.5, 20)], 1, 255))
    head(d, 11, 10, eyes)


def family(eyes, *kittens):
    def f(d):
        mother(d, eyes)
        for picture, x, row in kittens:
            sprite(d, picture, x, row)

    return f


def noses(d):
    side(
        d,
        hip=(13, 11),
        chest=(24, 11.6),
        head=(30, 12.6),
        feet=(11, 15, 24, 27),
        tail_=((10, 10), (5, 10), (3, 8), (5, 5)),
        eye=None,
    )
    box(d, 31, 8 * R, 3, R, PUPIL)
    sprite(d, KITTEN_SIDE, 38, 6)
    sprite(d, HEART, 36, 3)


def letter(k):
    def f(d):
        side(
            d,
            hip=(13, 11),
            chest=(26, 11),
            head=(32, 12.6),
            feet=(11, 16, 25, 29),
            tail_=((10, 10), (5, 10), (2, 9 - k * 2), (3 + k * 4, 5)),
        )
        box(d, 38, 8 * R, 14, 6 * R, PAPER)
        for step in range(3):  # the flap
            box(d, 38 + step * 2, (8 + step) * R, 2, R, STEEL)
            box(d, 50 - step * 2, (8 + step) * R, 2, R, STEEL)
        box(d, 44, 10 * R, 2, 2 * R, RED)

    return f


def ask(k):
    def f(d):
        tail(d, 0)
        body(d)
        head(d, 11, 10, "open")
        row = 6 if k else 3  # a whole cell, so the pads stay sharp
        shade(d, lambda m: box(m, 23, (row + 1) * R, 12, 5 * R, 255))
        shade(d, lambda m: box(m, 25, (row + 6) * R, 8, (9 - row) * R, 255))
        box(d, 26, (row + 6) * R, 6, (9 - row) * R, FUR)
        sprite(d, PAW, 24, row)

    return f


def perk(k):
    def f(d):
        tail(d, k * 3)
        body(d)
        head(d, 11, 10, None)
        for x in (4, 14):
            box(d, x, 5 * R, 4, 4 * R, EYE)
            box(d, x + 2, 7 * R, 2, 2 * R, PUPIL)

    return f


def bat(k):
    def f(d):
        body(d)
        head(d, 11, 10, "right")
        box(d, 48, 9 * R, 2, 6 * R, STEEL if k else PAPER)
        paw = (45, 16) if k else (46, 8)
        arm = [(30, 18), (38, 15 if k else 13), paw]
        shade(d, lambda m: line(m, arm, 5, 255))
        line(d, arm, 3.2, FUR)
        ell(d, *paw, 2.4, 2, CREAM)

    return f


POSES = {
    "kittenA1": render(family("right", (KITTEN, 30, 6), (BALL, 44, 11))),
    "kittenA2": render(family("right", (KITTEN, 34, 3), (BALL, 46, 11))),
    "kittenB1": render(family("right", (KITTEN, 28, 6), (KITTEN_FLIP, 42, 3))),
    "kittenB2": render(family("right", (KITTEN, 28, 3), (KITTEN_FLIP, 42, 6))),
    "kittenC1": render(family("right", (KITTEN_FRONT, 28, 6), (KITTEN_FRONT, 36, 3), (KITTEN_FRONT, 44, 6))),
    "kittenC2": render(family("right", (KITTEN_FRONT, 28, 3), (KITTEN_FRONT, 36, 6), (KITTEN_FRONT, 44, 3))),
    "kittenHome": render(noses),
    "letter1": render(letter(0)),
    "letter2": render(letter(1)),
    "ask1": render(ask(0)),
    "ask2": render(ask(1)),
    "perk1": render(perk(0)),
    "perk2": render(perk(1)),
    "bat1": render(bat(0)),
    "bat2": render(bat(1)),
}
