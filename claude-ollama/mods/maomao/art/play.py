"""What she does when nobody asks."""

from PIL import Image, ImageDraw, ImageOps

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing
from tricks import MUG, RED, R, rear, side

INK = {"S": SKY, "P": PUPIL, "G": GOLD, "E": EYE}


def sprite(d, column, row, picture):  # one letter is one block, so small props stay sharp
    for down, letters in enumerate(picture):
        for across, letter in enumerate(letters):
            if letter in INK:
                box(d, column + across, (row + down) * R, 1, R, INK[letter])


def placed(d, paint, right=0, mirror=False):  # a whole drawing, moved or mirrored
    layer = Image.new("RGB", d._image.size, NONE)
    pen = ImageDraw.Draw(layer)
    pen._image = layer
    paint(pen)
    if mirror:
        layer = ImageOps.mirror(layer)
    d._image.paste(layer, (right * S, 0), layer.convert("L").point(lambda v: 255 if v else 0))


def eye_pair(d, left, right, row=6):
    sprite(d, 4, row, left)
    sprite(d, 14, row, right)


# ---- butterfly: from her back to her nose
WINGS_OPEN = ("SS....SS", "SSS..SSS", "SSSGGSSS", ".SSGGSS.", "SSSGGSSS", "SS....SS")
WINGS_UP = ("SS..SS", "SSSSSS", ".SSSS.", "..GG..")
ON_NOSE = (".S....S.", ".SS..SS.", "SSSGGSSS", "SSSGGSSS", ".SS..SS.")


def butterfly(column, row, wings):
    def f(d):
        body(d)
        head(d, 11, 10, "right")
        sprite(d, column, row, wings)

    return f


def butterfly_lands(d):
    body(d)
    head(d, 11, 10, None)
    eye_pair(d, ("EEEE", "EEPP", "EEPP"), ("EEEE", "PPEE", "PPEE"))
    sprite(d, 7, 7, ON_NOSE)


# ---- yarn
def yarn_ball(d, x, radius):
    y = 20 - radius
    ell(d, x, y, radius, radius, RED)
    for down in (-1, 1):
        for step in (-1, 0, 1):
            box(d, round(x) + step * 2 - 1, (round(y / R) + down - step) * R, 2, R, MUG)


def yarn_push(d):
    yarn_ball(d, 42, 5)
    low_cat(d, paw=36)


def yarn_roll(d):
    line(d, curve((32, 19), (38, 10), (37, 25), (46, 17)), 1.5, RED)
    yarn_ball(d, 47, 4.6)
    low_cat(d, paw=31)


def yarn_tangle(d):
    body(d)
    head(d, 11, 10, "open")
    for thread in (
        curve((3, 6), (8, 3), (15, 8), (20, 6)),
        curve((20, 6), (28, 12), (34, 14), (43, 11)),
        curve((22, 18), (28, 14), (32, 8), (36, 5)),
        curve((12, 18.6), (22, 14), (34, 20), (46, 18)),
    ):
        line(d, thread, 1.4, RED)
    yarn_ball(d, 48, 3)


def low_cat(d, paw=None, eye="open"):  # low, so her ears stay out of the speech row
    side(
        d,
        hip=(12, 12),
        chest=(23, 13.4),
        head=(29, 12.4),
        feet=(11, 15, paw or 24, 26),
        up=(0, 0, 2 if paw else 0, 0),
        tail_=((9, 12), (5, 12), (3, 10), (4, 6)),
        eye=eye,
        thin=4.8,
    )


# ---- after her own tail: right, front, left, back
def chase_side(d):
    side(
        d,
        hip=(11, 13),
        chest=(21, 13.4),
        head=(26, 12.4),
        feet=(8, 14, 20, 27),
        up=(0, 2, 2, 0),
        tail_=((8, 13), (-2, 11), (2, 2.4), (18, 6)),
        eye="wide",
        thin=4.6,
    )


def chase_front(d):
    ell(d, 16, 15, 10, 5, FUR)
    tip = curve((24, 18), (32, 18), (32, 10), (25, 7))
    line(d, tip, 2.7, FUR)
    rings(d, tip, (8, 12, 16))
    line(d, tip[-3:], 2.7, DARK)
    head(d, 14, 10, "right")
    for x in (10, 19):
        ell(d, x, 19, 2.6, 1.2, CREAM)


def chase_back(d):
    placed(d, rear(1), right=-10, mirror=True)


# ---- loaf
def loaf(breath):
    def f(d):
        top = 5.4 - breath * R
        front = curve((9, 20), (8, top), (18, top), (28, top))
        poly(d, front + curve((28, top), (43, top), (46, 9), (45, 20)), FUR)
        stripes(
            d,
            [curve((x, 2), (x + 1.6, 7), (x + 1.6, 9), (x + 0.4, 13)) for x in (22, 26, 30, 34, 38, 42)],
            1.25,
        )
        line(d, [(14, 19.4), (44, 19.4)], 1.4, BELLY)
        head(d, 11, 10, "shut")

    return f


# ---- fish bowl
FISH_RIGHT = ("G.GGG.", "GGGGGG", "G.GGG.")


def fish_bowl(column, fish):
    def f(d):
        ell(d, 45, 13.3, 7, 6.7, PAPER)
        ell(d, 45, 13.3, 6, 5.4, SKY)
        box(d, 41, 5.33, 8, 1.33, PAPER)
        sprite(d, column, 9, fish)
        low_cat(d, eye="wide")

    return f


# ---- keyboard
def keyboard(eyes, flying):
    def f(d):
        body(d)
        head(d, 11, 10, eyes)
        box(d, 2, 16, 46, 4, STEEL)
        for x in range(4, 46, 3):
            if not (flying and x > 30 and x % 2):
                box(d, x, 13 * R, 2, R, PAPER)
        for x, row in ((40, 3), (46, 4), (50, 7), (44, 8), (48, 10)) if flying else ():
            box(d, x, row * R, 2, 2 * R, PAPER)

    return f


# ---- slow blink
def slow_blink(closed):
    lids = ("....", "P..P", ".PP.") if closed else ("PPPP", "EPPE", "EPPE")

    def f(d):
        tail(d, 1)
        body(d)
        head(d, 11, 10, None)
        eye_pair(d, lids, lids)
        for x in (4, 16):
            box(d, x, 9 * R, 2, R, NOSE)

    return f


# ---- sneeze
DROPS = (
    *((37, 11), (39, 9), (39, 13), (42, 11), (43, 7), (43, 14)),
    *((46, 9), (46, 12), (49, 6), (50, 10), (49, 14)),
)


def sneeze_back(d):
    side(
        d,
        hip=(10, 13.4),
        chest=(20, 11.4),
        head=(20, 8.6),
        feet=(10, 14, 21, 25),
        tail_=((8, 15), (5, 18), (3, 18), (1, 18)),
        eye="shut",
        mouth="open",
    )


def sneeze_out(d):
    side(
        d,
        hip=(10, 13),
        chest=(21, 12.8),
        head=(28, 12.8),
        feet=(10, 14, 21, 25),
        tail_=((8, 13), (4, 12), (3, 9), (1, 7)),
        eye="shut",
        mouth="open",
    )
    for x, row in DROPS:
        box(d, x, row * R, 1, R, SKY)


# ---- dream
def dream(rise):
    def f(d):
        curled(0)(d)
        up = rise * R
        ell(d, 36, 6 - up, 9.4, 5, PAPER)
        box(d, 22, (4 - rise) * R, 3, 2 * R, PAPER)
        box(d, 19, 5 * R, 2, R, PAPER)
        sprite(d, 33, 3 - rise, ("S.SSS.", "SSSSSS", "S.SSS."))

    return f


POSES = {
    "butterfly1": render(butterfly(44, 4, WINGS_OPEN)),
    "butterfly2": render(butterfly(24, 3, WINGS_UP)),
    "butterfly3": render(butterfly_lands),
    "yarn1": render(yarn_push),
    "yarn2": render(yarn_roll),
    "yarn3": render(yarn_tangle),
    "chase1": render(chase_side),
    "chase2": render(chase_front),
    "chase3": render(lambda d: placed(d, chase_side, right=-17, mirror=True)),
    "chase4": render(chase_back),
    "loaf1": render(loaf(0)),
    "loaf2": render(loaf(1)),
    "fish1": render(fish_bowl(40, [row[::-1] for row in FISH_RIGHT])),
    "fish2": render(fish_bowl(44, FISH_RIGHT)),
    "sit1": render(keyboard("open", False)),
    "sit2": render(keyboard("left", True)),
    "slow1": render(slow_blink(False)),
    "slow2": render(slow_blink(True)),
    "sneeze1": render(sneeze_back),
    "sneeze2": render(sneeze_out),
    "dream1": render(dream(0)),
    "dream2": render(dream(1)),
}
