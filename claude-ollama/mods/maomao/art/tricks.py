"""The poses of the tricks. Side views face right; a name that ends in L is the mirror."""

from PIL import Image, ImageDraw, ImageOps

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing

SAND = (215, 215, 175)
MUG = (215, 95, 95)
RED = (255, 0, 0)
STINK = (135, 175, 95)


# ---- side view: hip and shoulder heights bend the back, feet are x offsets
def leg(d, x, y, foot, c=FUR, w=2.7, ground=19.2):
    l = [(x, y), ((x + foot) / 2 + 0.4, (y + ground) / 2), (foot, ground)]
    line(d, l, w, c)
    if c == FUR:
        stripes(d, [[(l[1][0] - 2, l[1][1] + h), (l[1][0] + 2, l[1][1] + h)] for h in (-1.6, 1.2)], 1.1)


def side(
    d,
    hip=(16, 10),
    chest=(33, 10),
    head=(40, 8),
    feet=(13, 19, 31, 36),
    up=(0, 0, 0, 0),
    tail_=((14, 9), (8, 9), (5, 6), (7, 2)),
    eye="open",
    mouth="calm",
    ears_=0,
    thin=5.2,
):
    hx, hy = hip
    sx, sy = chest
    l = curve(*tail_)
    line(d, l, 2.5, FUR)
    line(d, l[-3:], 2.5, DARK)
    rings(d, l, (8, 12, 16))
    for (x, y), f, u in (((hx + 1.5, hy + 1), feet[1], up[1]), ((sx - 1.5, sy + 1), feet[3], up[3])):
        leg(d, x, y, f, DARK, 2.6, 19.2 - u)
    poly(
        d,
        curve((hx - 4, hy), (hx - 2, hy - thin - 1.5), (sx, sy - thin - 1), (sx + 4, sy - 1))
        + curve((sx + 4, sy + 1), (sx + 2, sy + thin + 0.6), (hx, hy + thin), (hx - 4, hy + 2)),
        FUR,
    )
    ell(d, hx, hy + 0.6, 4.6, 4.8, FUR)
    ell(d, sx, sy + 0.4, 4.6, 4.8, FUR)
    m = lambda t: (hx + (sx - hx) * t, hy + (sy - hy) * t)
    line(d, [(hx + 3, hy + thin - 0.2), (sx - 3, sy + thin - 0.2)], 1.5, BELLY)
    stripes(
        d,
        [
            curve((x - 0.4, y - 7), (x + 0.8, y - 4), (x + 0.8, y - 1), (x, y + 2.4))
            for x, y in map(m, (-0.1, 0.11, 0.32, 0.53, 0.74, 0.95))
        ],
        1.2,
    )
    stripes(
        d,
        [
            curve(
                (hx - 3, hy - thin + 0.6),
                (hx + 3, hy - thin - 1.2),
                (sx - 3, sy - thin - 1),
                (sx + 3, sy - thin),
            )
        ],
        1.4,
    )
    for (x, y), f, u in (((hx, hy + 2), feet[0], up[0]), ((sx, sy + 2), feet[2], up[2])):
        leg(d, x, y, f, FUR, 2.9, 19.2 - u)
        ell(d, f + 0.8, 19 - u, 1.9, 1.1, BELLY)
    cx, cy = head
    line(d, [(sx + 1, sy - 1), (cx - 1, cy + 1)], 6, FUR)
    if ears_:
        poly(d, [(cx - 6, cy - 1), (cx - 8, cy - 5), (cx - 1, cy - 4)], FUR)
    else:
        poly(d, [(cx - 5.4, cy - 1), (cx - 4.6, cy - 8.4), (cx - 0.4, cy - 4)], FUR)
        poly(d, [(cx + 0.2, cy - 4), (cx + 3.2, cy - 8), (cx + 4.6, cy - 2)], FUR)
        poly(d, [(cx + 1.6, cy - 4), (cx + 3, cy - 6.4), (cx + 3.7, cy - 3)], NOSE)
    ell(d, cx, cy, 6.2, 5.2, FUR)
    line(d, [(cx - 2.6, cy - 4.6), (cx + 1, cy - 4.8)], 1.3, DARK)
    line(d, [(cx - 2, cy - 5), (cx - 1.4, cy - 2.6)], 1, DARK)
    line(d, [(cx - 5, cy + 1.4), (cx - 2, cy + 1.8)], 0.9, DARK)
    ell(d, cx + 2, cy + 2.2, 3, 1.8, BELLY)
    ell(d, cx + 4, cy + 2.4, 3, 2.1, CREAM)
    ey = round((cy - 1.4) / (4 / 3)) * 4 / 3
    ex = round((cx + 1) / 2) * 2
    if eye == "open":
        box(d, ex, ey, 2, 2.67, EYE)
        box(d, ex + 2, ey, 1, 2.67, PUPIL)
    elif eye == "shut":
        box(d, ex, ey + 1.33, 3, 1.33, PUPIL)
    elif eye == "wide":
        box(d, ex, ey - 1.33, 2, 4, EYE)
        box(d, ex + 2, ey - 1.33, 1, 4, PUPIL)
    box(d, round(cx + 6), ey + 2.67, 1.5, 1.33, NOSE)
    if mouth == "open":
        box(d, round(cx + 4), ey + 4, 3, 2.67, SHADE)
        box(d, round(cx + 4), ey + 5.33, 2, 1.33, NOSE)


S1 = dict(feet=(12, 21, 30, 38))
S2 = dict(feet=(16, 16, 34, 33), up=(0, 1.5, 0, 1.5), hip=(16, 9.6), chest=(33, 9.6))
S3 = dict(feet=(20, 12, 38, 30))
S4 = dict(feet=(16, 17, 33, 35), up=(1.5, 0, 1.5, 0), hip=(16, 9.6), chest=(33, 9.6))
TU = ((14, 9), (8, 9), (5, 6), (7, 1.6))
TW = ((14, 9), (8, 8), (6, 5), (3.6, 2.4))


def walk(k, t):
    return lambda d: side(d, tail_=t, **k)


RUNT = ((14, 9), (9, 7), (5, 8), (1, 6))


def run1(d):
    side(
        d,
        hip=(16, 11),
        chest=(33, 10.5),
        head=(42, 9.6),
        feet=(6, 9, 43, 46),
        up=(3, 4, 3, 4),
        tail_=RUNT,
        ears_=1,
        eye="wide",
        thin=4.4,
    )


def run2(d):
    side(
        d,
        hip=(18, 9),
        chest=(31, 9.4),
        head=(40, 9),
        feet=(27, 30, 22, 25),
        up=(1, 2, 2, 3),
        tail_=((15, 8), (10, 5), (6, 5), (2, 8)),
        ears_=1,
        eye="wide",
        thin=5.6,
    )


def stretch(d):
    side(
        d,
        hip=(15, 8.4),
        chest=(32, 15),
        head=(40, 13.4),
        feet=(13, 18, 42, 45),
        tail_=((13, 7), (9, 5), (8, 2), (12, 1)),
        eye="shut",
        mouth="open",
        thin=4.8,
    )


def squat(shake, eye):
    def f(d):
        side(
            d,
            hip=(16 + shake, 13),
            chest=(30 + shake, 9.6),
            head=(37 + shake, 8),
            feet=(20, 22, 31, 33),
            tail_=((12 + shake, 12), (7, 10), (4, 7), (5 + shake * 2, 2)),
            eye=eye,
        )

    return f


def pile(d, x):
    ell(d, x, 18.6, 4.2, 1.7, DUNG)
    ell(d, x, 16.4, 2.9, 1.5, DUNGL)
    ell(d, x + 0.3, 14.6, 1.6, 1.4, DUNG)


def squatPlop(d):
    squat(0, "shut")(d)
    pile(d, 7)


def digging(k):
    def f(d):
        side(
            d,
            hip=(26, 9.6),
            chest=(41, 9.8),
            head=(47, 8),
            feet=((19, 29) if k else (25, 22)) + (41, 44),
            up=(2.5 if k else 0, 0 if k else 2, 0, 0),
            tail_=((24, 8), (19, 8), (17, 5), (19, 1.6)),
            eye="open",
        )
        pile(d, 7)
        for x, y in (
            ((15, 16), (11, 12.6), (14, 9.6), (5, 10)) if k else ((17, 17.4), (13, 14.6), (9, 11), (17, 12))
        ):
            ell(d, x, y, 0.9, 0.9, SAND)

    return f


def pileOnly(d):
    pile(d, 7)


def pileStink(k):
    def f(d):
        pile(d, 7)
        for x in (3.4, 7, 10.6):
            line(
                d,
                curve((x, 11.6), (x + (1.6 if k else -1.6), 9.6), (x - (1.6 if k else -1.6), 7.6), (x, 5.4)),
                0.9,
                STINK,
            )

    return f


# ---- sitting: front view of draw3 with one limb moved
def hindleg(d, knee, paw):  # the hind leg rises over the back, so its outline shows
    l = curve((37, 15), (37, 8), knee, paw)
    shade(d, lambda m: line(m, l, 5, 255))
    line(d, l, 3.2, FUR)
    ell(d, paw[0], paw[1], 2.6, 1.9, CREAM)


def scratch(k):
    def f(d):
        tail(d, 0)
        body(d)
        head(d, 11, 10, "shut", flat=1 if k else 0, mouth="open" if k else "calm")
        hindleg(d, (28, -3) if k else (30, -1), (19.4, 4) if k else (21.6, 7.4))

    return f


def lick(k):
    def f(d):
        tail(d, 2)
        body(d)
        head(d, 11, 10, "happy" if k else "shut")
        y = 11.4 if k else 14
        l = [(25, 18.6), (21, 18), (17, y + 1)]
        shade(d, lambda m: line(m, l, 5.4, 255))
        line(d, l, 3.6, FUR)
        shade(d, lambda m: ell(m, 16, y, 4, 3.2, 255))
        ell(d, 16, y, 3.1, 2.4, CREAM)
        if k:
            box(d, 11, 12, 3, 2.67, NOSE)

    return f


def yawn(d):
    tail(d, 2)
    body(d)
    head(d, 11, 10, "shut")
    ell(d, 11, 15, 3.2, 3.4, PUPIL)
    box(d, 10, 16, 2, 2.67, NOSE)


def knead(k):
    def f(d):
        tail(d, k * 2)
        body(d)
        head(d, 11, 10, "happy")
        poly(d, [(9, 15.6), (28, 15.6), (28, 20), (9, 20)], FUR)
        for x, u in ((14, k), (23, 1 - k)):
            shade(d, lambda m: ell(m, x, 18 - u * 1.6, 4, 2.6, 255))
            ell(d, x, 18 - u * 1.6, 3.2, 1.9, CREAM)

    return f


def mug(d, x, y):
    box(d, x, y, 6, 6.67, MUG)
    box(d, x + 6, y + 1.33, 2, 1.33, MUG)
    box(d, x + 7, y + 1.33, 1, 4, MUG)
    box(d, x + 6, y + 4, 2, 1.33, MUG)
    box(d, x + 1, y, 4, 1.33, DUNG)


# he sits right of the mug, facing it: the mirror of the sitting cat
def pushing(eyes, reach, x):
    def f(d):
        body(d)
        head(d, 11, 10, eyes)
        if reach:
            l = [(27, 18), (33, 15.4), (reach, 15.4)]
            shade(d, lambda m: line(m, l, 5, 255))
            line(d, l, 3.2, FUR)
            ell(d, reach, 15.4, 2.2, 1.8, CREAM)
        if x is not None:
            mug(d, x, 13.33)

    return f


def hack(k):
    def f(d):
        side(
            d,
            hip=(16, 13),
            chest=(30, 11.4 if k else 12.6),
            head=(38, 9.6 if k else 13),
            feet=(18, 20, 31, 34),
            tail_=((13, 14), (8, 17), (5, 18), (2, 18)),
            eye="shut",
            mouth="open" if k else "calm",
            thin=6.2 if k else 5,
        )

    return f


def hairball(d):
    side(
        d,
        hip=(16, 12),
        chest=(30, 10.4),
        head=(38, 8),
        feet=(18, 20, 31, 34),
        tail_=((13, 14), (8, 17), (5, 18), (2, 18)),
        eye="open",
    )
    ell(d, 46.6, 18.4, 3, 1.6, DARK)
    line(d, [(43, 17.4), (41.8, 16.4)], 0.9, DARK)
    line(d, [(49, 17), (50.4, 16)], 0.9, DARK)


def dot(d):
    box(d, 48, 17.33, 2, 2.67, RED)


def stalk(k):
    return lambda d: (
        dot(d),
        side(
            d,
            hip=(15 + k, 12),
            chest=(30, 14.4),
            head=(37, 12.6),
            feet=(15, 19, 33, 36),
            tail_=((12 + k, 12), (8, 12), (5, 10 - k * 3), (6 + k * 3, 6)),
            eye="open",
            thin=4.8,
        ),
    )


# Before the jump: chest on the floor, rear up. Only the rear sways, never the head.
def wiggle(sway, target):
    def f(d):
        target(d)
        side(
            d,
            hip=(12 + sway, 8.6),
            chest=(27, 15.2),
            head=(34, 13.4),
            feet=(11, 17, 32, 35),
            tail_=((9 + sway, 6), (6 + sway, 4), (5 - sway, 2.5), (8 - sway * 2, 0.8)),
            eye="wide",
            thin=4.6,
        )

    return f


def pounce(d):
    side(
        d,
        hip=(17, 11),
        chest=(33, 7.4),
        head=(41, 6.8),
        feet=(8, 12, 44, 47),
        up=(0, 1, 5, 8),
        tail_=((14, 12), (9, 12), (5, 14), (2, 17)),
        eye="wide",
        thin=4.6,
    )


def rear(k):
    def f(d):
        l = curve((26, 9), (26, 5), (26 + k * 3, 4), (30 + k * 3, 1.2))
        line(d, l, 2.7, FUR)
        rings(d, l, (12, 17))
        line(d, l[-3:], 2.7, DARK)
        ell(d, 26, 14, 11, 6.4, FUR)
        ell(d, 26, 9.6, 7, 4, FUR)
        stripes(
            d,
            [
                [(26, 4), (26, 9)],
                [(18, 9), (21, 12)],
                [(34, 9), (31, 12)],
                [(16, 12), (20, 15)],
                [(36, 12), (32, 15)],
                [(16, 15.4), (19, 17.4)],
                [(36, 15.4), (33, 17.4)],
            ],
            1.2,
        )
        for x in (19, 33):
            ell(d, x, 19, 3.4, 1.5, CREAM)
        for t in (-1, 1):
            poly(d, [(26 + t * 7, 8), (26 + t * 6.6, 2.4), (26 + t * 2.4, 6)], FUR)
        box(d, 26, 10.67, 2, 1.33, NOSE)

    return f


def flee(k):  # he runs off and the pile stays
    def f(d):
        im = d._image
        cat = Image.new("RGB", im.size, NONE)
        pen = ImageDraw.Draw(cat)
        pen._image = cat
        (run1 if k % 2 else run2)(pen)
        pile(d, 7)
        at = (10 + 12 * k) * S
        part = cat.crop((0, 0, im.width - at, im.height))
        im.paste(part, (at, 0), part.convert("L").point(lambda v: 255 if v else 0))

    return f


CARTON = (210, 160, 60)


def carton(look, drop=0):  # her head behind the front of a box, lower by `drop`
    def f(d):
        im = d._image
        box(d, 6, 10.67, 36, 9.33, DUNG)
        if look:
            cat = Image.new("RGB", im.size, NONE)
            pen = ImageDraw.Draw(cat)
            pen._image = cat
            head(pen, 23, 10, look)
            im.paste(cat, (0, drop * S), cat.convert("L").point(lambda v: 255 if v else 0))
        box(d, 4, 13.33, 40, 6.67, CARTON)
        poly(d, [(4, 13.33), (0, 16), (0, 17.33), (4, 16)], CARTON)
        poly(d, [(44, 13.33), (48, 16), (48, 17.33), (44, 16)], CARTON)
        box(d, 28, 16, 8, 1.33, DUNGL)

    return f


R = 4 / 3


def heart(d, x, big):
    for row, cols in enumerate(((0, 1, 3, 4), (0, 1, 2, 3, 4), (1, 2, 3)) if big else ((), (1, 3), (2,))):
        for c in cols:
            box(d, x + c, row * R, 1, R, NOSE)


def cute(k):
    def f(d):
        tail(d, k * 3)
        body(d)
        head(d, 11, 10, None)
        for s in (-1, 1):
            x = 11 + s * 5 - 2
            box(d, x, 5 * R, 4, 4 * R, PUPIL)
            box(d, x + 1, 6 * R, 1, R, CREAM)
            box(d, x + 2, 8 * R, 2, R, EYE)
            box(d, 11 + s * 6 - 1, 9 * R, 2, R, NOSE)
        box(d, 10, 11 * R, 2, R, PUPIL)
        heart(d, 22, k)

    return f


def bad(gaze, brow, mouth):  # the everyday head: only lids, brows, gaze and mouth change
    def f(d):
        tail(d, 3 if brow else 0)
        body(d)
        head(d, 11, 10, None)
        ell(d, 11, 13.6, 5.6, 2.7, CREAM)
        box(d, 10, 7 * R, 2, 2 * R, NOSE)
        for x in (4, 14):
            box(d, x, 6 * R, 4, R, PUPIL)
            box(d, x, 7 * R, 4, 2 * R, EYE)
            box(d, x + (2 if gaze == "right" else 0), 7 * R, 2, 2 * R - (R if gaze == "shut" else 0), PUPIL)
        box(d, 4, 5 * R, 2, R, PUPIL)
        if brow:
            box(d, 12, 4 * R, 4, R, PUPIL)
        else:
            box(d, 16, 5 * R, 2, R, PUPIL)
        if mouth == "flat":
            box(d, 8, 10 * R, 6, R, PUPIL)
        elif mouth == "smirk":
            box(d, 8, 10 * R, 4, R, PUPIL)
            box(d, 12, 9 * R, 4, R, PUPIL)
        else:
            box(d, 6, 10 * R, 2, R, PUPIL)
            box(d, 8, 11 * R, 4, R, PUPIL)
            box(d, 12, 10 * R, 2, R, PUPIL)
            box(d, 14, 9 * R, 2, R, PUPIL)
            box(d, 16, 9 * R, 1, R, PUPIL)

    return f


MOUSE = (176, 176, 176)


def wall(d, x=43):  # a board with a round hole, at the right edge
    box(d, x, 6.67, 52 - x, 13.33, CARTON)
    box(d, x, 6.67, 52 - x, 1.33, DUNGL)
    ell(d, x + 5, 15, 3, 3.6, PUPIL)
    box(d, x + 2, 15, 6, 5, PUPIL)


def mouse_in_wall(d):
    wall(d)
    ell(d, 48, 17.6, 2, 2, MOUSE)
    box(d, 47, 16, 1, 1.33, PUPIL)
    box(d, 45, 17.33, 1, 1.33, NOSE)


def waiting(k, peek=False):  # low in front of the hole; only the tail moves
    def f(d):
        (mouse_in_wall if peek else wall)(d)
        side(
            d,
            hip=(12, 12),
            chest=(27, 14.4),
            head=(34, 12.6),
            feet=(12, 16, 30, 33),
            tail_=((9 + k, 12), (5, 12), (3, 10 - k * 3), (3 + k * 3, 6)),
            eye="wide" if peek else "open",
            thin=4.8,
        )

    return f


def caught(k):  # the mouse hangs from her mouth, and its tail swings
    def f(d):
        side(
            d,
            hip=(12, 10.6),
            chest=(25, 9.6),
            head=(33, 7.4),
            feet=(10, 15, 24, 28),
            tail_=((10, 9), (5, 9), (3, 6), (5 + k * 2, 2)),
            eye="shut",
        )
        ell(d, 42.6, 13, 4.6, 3, MOUSE)
        ell(d, 40, 9.8, 1.6, 1.6, MOUSE)
        box(d, 39, 12, 1, 1.33, PUPIL)
        line(d, curve((46.6, 13.4), (50, 13.4), (50 - k * 3, 16), (50 - k * 3, 19)), 1.3, NOSE)

    return f


T = {
    "hole1": waiting(0),
    "hole2": waiting(1),
    "holePeek": waiting(0, True),
    "caught1": caught(0),
    "caught2": caught(1),
    "cute1": cute(0),
    "cute2": cute(1),
    "badLeft": bad("left", 0, "flat"),
    "badRight": bad("right", 0, "flat"),
    "badSmirk": bad("right", 0, "wide"),
    "badBrow": bad("right", 1, "wide"),
    "box": carton(None),
    "boxEars": carton("shut", 4),
    "boxEyes": carton("open"),
    "boxLeft": carton("left"),
    "boxRight": carton("right"),
    "walk1": walk(S1, TU),
    "walk2": walk(S2, TW),
    "walk3": walk(S3, TU),
    "walk4": walk(S4, TW),
    "run1": run1,
    "run2": run2,
    "stretch": stretch,
    "squat": squat(0, "open"),
    "strain1": squat(-0.5, "shut"),
    "strain2": squat(0.5, "shut"),
    "plop": squatPlop,
    "bury1": digging(0),
    "bury2": digging(1),
    "pile1": pileStink(0),
    "pile2": pileStink(1),
    "scratch1": scratch(0),
    "scratch2": scratch(1),
    "lick1": lick(0),
    "lick2": lick(1),
    "yawn": yawn,
    "knead1": knead(0),
    "knead2": knead(1),
    "mug": pushing("right", 0, 43),
    "mugPaw": pushing("right", 40, 43),
    "mugEye": pushing("open", 40, 43),
    "mugPush": pushing("open", 43, 46),
    "mugGone": pushing("open", 44, None),
    "hack1": hack(0),
    "hack2": hack(1),
    "hairball": hairball,
    "stalk1": stalk(0),
    "stalk2": stalk(1),
    "wiggle1": wiggle(0, dot),
    "wiggle2": wiggle(4, dot),
    "aim1": wiggle(0, mouse_in_wall),
    "aim2": wiggle(4, mouse_in_wall),
    "pounce": pounce,
    "rear1": rear(0),
    "rear2": rear(1),
    "flee1": flee(0),
    "flee2": flee(1),
    "flee3": flee(2),
}


def render2(fn, mirror=False):
    if not mirror:
        return render(fn)

    def g(d):
        im = d._image
        fn(d)
        im.paste(ImageOps.mirror(im.copy()))

    return render(g)


POSES = {k: render2(f) for k, f in T.items()}
for k in ("walk1", "walk2", "walk3", "walk4", "run1", "run2"):
    POSES[k + "L"] = render2(T[k], True)
