"""How she takes good and bad news."""

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing
from tricks import MUG, RED, side

BLOCK = 4 / 3


def dots(d, x, y, picture, color):  # one character of the picture is one block
    for row, text in enumerate(picture):
        for column, mark in enumerate(text):
            if mark != " ":
                box(d, x + column, y + row * BLOCK, 1, BLOCK, color)


def wide_eyes(d, pupil_x, pupil_y):
    for x in (4, 14):
        box(d, x, 8, 4, 4, EYE)
        box(d, x + pupil_x, 8 + pupil_y * BLOCK, 2, 2 * BLOCK, PUPIL)


# ---- a commit: her paw is the stamp
PRINT = ("  ## ##  ", "##     ##", "  #####  ", " ####### ", "  ## ##  ")


def stamp(pressed):
    def f(d):
        body(d)
        head(d, 11, 10, "right")
        shade(d, lambda m: m.rectangle([33 * S, 12 * S, 52 * S, 20 * S], fill=255))
        box(d, 34, 12, 18, 8, PAPER)
        if pressed:
            dots(d, 41, 12, PRINT, MUG)
        paw = (35, 16) if pressed else (42, 6.4)
        arm = [(26, 17), (31, 16 if pressed else 11), paw]
        shade(d, lambda m: line(m, arm, 5.8, 255))
        line(d, arm, 4, FUR)
        ell(d, *paw, 3, 2.4, CREAM)

    return f


# ---- a push: the rocket leaves through the top
def rocket(d, top):
    poly(d, [(47, top - 0.6), (44, top + 4), (50, top + 4)], RED)
    box(d, 44, top + 4, 6, 8, PAPER)
    box(d, 46, top + 5.33, 2, 2.67, SKY)
    poly(d, [(44, top + 8), (42, top + 12), (42, top + 13.33), (44, top + 13.33)], RED)
    poly(d, [(50, top + 8), (52, top + 12), (52, top + 13.33), (50, top + 13.33)], RED)
    box(d, 45, top + 12, 4, 1.33, STEEL)


def flame(d, top, length):
    poly(d, [(44, top), (50, top), (47, top + length)], FLAME)
    poly(d, [(45.6, top), (48.4, top), (47, top + length * 0.6)], GOLD)


def launch(top, length, look_up):
    def f(d):
        body(d)
        head(d, 11, 10, None if look_up else "right")
        if look_up:
            wide_eyes(d, 2, 0)
        if length:
            flame(d, top + 13.33, length)
        rocket(d, top)

    return f


# ---- a merge
def crown(sparkle):
    def f(d):
        tail(d, 0)
        body(d)
        head(d, 11, 10, "happy")
        dots(d, 6, 0, ("#   ##   #", "## #### ##", "##########", "##########"), GOLD)
        box(d, 10, 2 * BLOCK, 2, BLOCK, RED)
        dots(d, *sparkle, (" # ", "###", " # "), GOLD)

    return f


# ---- a failed command: the cat of Halloween
def startle(d):
    side(
        d,
        hip=(17, 9.4),
        chest=(27, 9.4),
        head=(36, 11),
        feet=(15, 19, 28, 31),
        tail_=((13, 9), (12, 9), (12, 9), (11, 9)),
        eye="wide",
        mouth="open",
        ears_=1,
        thin=4,
    )
    # The hump goes over the back, and its edge is a row of raised hair.
    hair = [(11, 5), (13, 5.4), (13, 1.4), (15, 3), (16, 0), (18, 2), (19, 0), (21, 2), (22, 0), (24, 3)]
    poly(d, [(12, 12), *hair, (25, 1.4), (27, 5), (29, 4.4), (32, 11)], FUR)
    stripes(d, [[(x, 4), (x + 0.4, 10.6)] for x in (15.5, 19.5, 23.5, 27.5)], 1.2)
    # The tail is a bottle brush, straight up.
    line(d, [(13, 11), (6, 10), (5, 8)], 2.7, FUR)
    dots(d, 1, 0, ("   ##   ", "  ####  ", " ###### "), DARK)
    dots(d, 1, 4, ("########", " ###### ", "########", " ###### "), FUR)


# ---- a stop: she stands on three legs
def frozen(d):
    line(d, [(41, 9), (50, 6.6)], 2.7, FUR)
    line(d, [(47.6, 7.2), (50, 6.6)], 2.7, DARK)
    for x, color in ((33, DARK), (39, FUR), (16, FUR)):
        line(d, [(x, 12), (x, 19)], 3, color)
        ell(d, x, 19, 2, 1.1, BELLY)
    poly(d, curve((14, 6), (22, 4.4), (34, 4.4), (42, 7)) + [(42.6, 12), (39, 15), (14, 15)], FUR)
    stripes(d, [curve((x, 4), (x + 1, 7), (x + 1, 9), (x, 11)) for x in (22, 26, 30, 34, 38)], 1.3)
    line(d, [(24, 14.6), (35, 14.6)], 1.3, BELLY)
    head(d, 11, 10, None)
    wide_eyes(d, 1, 0)
    arm = [(20, 13), (26, 14.6), (27, 10.6)]
    shade(d, lambda m: line(m, arm, 5, 255))
    line(d, arm, 3, FUR)
    ell(d, 27, 10, 2.6, 2.2, CREAM)


# ---- a long job is done
def trophy(d, x):
    shade(d, lambda m: m.rectangle([(x - 1) * S, 5.33 * S, (x + 13) * S, 20 * S], fill=255))
    dots(
        d,
        x,
        6.67,
        (
            "############",
            "# ######## #",
            "# ######## #",
            "############",
            "   ######   ",
            "     ##     ",
            "     ##     ",
            "   ######   ",
        ),
        GOLD,
    )
    box(d, x + 1, 17.33, 10, 2.67, DUNG)


def proud(lift):
    def f(d):
        tail(d, lift)
        body(d)
        head(d, 11, 10, "happy")
        trophy(d, 28)

    return f


# ---- told off: she shows her back
# The ears turn out to the sides. The dip between them keeps them ears.
BACK_OF_HEAD = (
    "##                 ##",
    "####             ####",
    "###### ####### ######",
    " ################### ",
    "  #################  ",
    "  #################  ",
    "  #################  ",
    "   ###############   ",
    "     ###########     ",
)


def sulk(thump):
    def f(d):
        l = curve((22, 18), (30, 19), (36, 19), (42, 18.4 - thump))
        line(d, l, 2.7, FUR)
        rings(d, l, (10, 14, 18))
        line(d, l[-3:], 2.7, DARK)
        poly(d, curve((15, 6), (24, 8), (29, 13), (28, 20)) + curve((2, 20), (1, 13), (6, 8), (15, 6)), FUR)
        stripes(d, [[(15, 14), (15, 18)]], 1.6)
        for y in (14.67, 17.33):
            stripes(d, [[(2, y + 1.33), (9, y)], [(21, y), (28, y + 1.33)]], 1.2)
        dots(d, 5, 0, BACK_OF_HEAD, FUR)
        for x, blocks in ((12, 3), (15, 5), (18, 3)):
            box(d, x, 2 * BLOCK, 1, blocks * BLOCK, DARK)

    return f


# ---- thanked
BIG_HEART = ("## ##", "#####", " ### ", "  #  ")
SMALL_HEART = ("# #", "###", " # ")


def purr(near, far):
    def f(d):
        tail(d, -4)
        body(d)
        head(d, 11, 10, "happy")
        dots(d, 45, near, BIG_HEART, MUG)
        dots(d, 20, far, SMALL_HEART, MUG)

    return f


POSES = {
    "stamp1": render(stamp(False)),
    "stamp2": render(stamp(True)),
    "rocket1": render(launch(5.33, 0, False)),
    "rocket2": render(launch(0, 7, True)),
    "rocket3": render(launch(-9.33, 12, True)),
    "crown1": render(crown((20, 0))),
    "crown2": render(crown((47, 4))),
    "startle": render(startle),
    "frozen": render(frozen),
    "proud1": render(proud(0)),
    "proud2": render(proud(4)),
    "sulk1": render(sulk(0)),
    "sulk2": render(sulk(5)),
    "purr1": render(purr(6.67, 1.33)),
    "purr2": render(purr(4, 0)),
}
