"""Her body, the hour and the calendar."""

from PIL import Image, ImageDraw

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing
from tricks import MUG, RED

B = 4 / 3  # the height of one block


def sprite(d, x, y, rows, colors):  # one letter is one block; y counts blocks
    for down, row in enumerate(rows):
        for right, letter in enumerate(row):
            if letter in colors:
                box(d, x + right, (y + down) * B, 1, B, colors[letter])


def lowered(d, paint, drop):  # the face has fixed rows, so a lower head is a moved layer
    im = d._image
    layer = Image.new("RGB", im.size, NONE)
    pen = ImageDraw.Draw(layer)
    pen._image = layer
    paint(pen)
    im.paste(layer, (0, drop * S), layer.convert("L").point(lambda v: 255 if v else 0))


def small_tail(d):
    l = curve((27, 18.4), (35, 20), (38, 15), (33.5, 11))
    line(d, l, 2.5, FUR)
    rings(d, l, (8, 12, 16))
    line(d, l[-3:], 2.5, DARK)


def small_body(d):  # a narrow sit, so the right half stays free for a prop
    poly(d, curve((12, 8), (20, 5), (30, 8), (30.5, 20)) + [(8, 20), (8, 15)], FUR)
    stripes(
        d,
        [curve((x, 5), (x + 1.6, 8), (x + 1.6, 10), (x + 0.6, 13)) for x in (20.6, 24, 27.4)],
        1.25,
    )
    poly(d, [(8, 16.8), (21, 17), (22, 20), (7, 20)], BELLY)
    shade(d, lambda m: line(m, [(14.5, 17.6), (14.5, 20)], 1, 255))


def sad_eyes(d):
    for x in (4, 14):
        box(d, x, 5 * B, 4, 4 * B, PUPIL)
        box(d, x + 1, 6 * B, 1, B, CREAM)
        box(d, x + 2, 8 * B, 2, B, EYE)


def sleepy_eyes(d):
    for x in (4, 14):
        box(d, x, 7 * B, 4, B, PUPIL)
        box(d, x, 8 * B, 4, B, EYE)
        box(d, x + 1, 8 * B, 2, B, PUPIL)


# ---- the jar: cats are liquid
def in_jar(level, eyes, lift):  # `level` is the block row where the fur stops, like water
    def f(d):
        l = curve((25, 14), (25, 9), (22, 7 - lift), (25, 5 - lift))
        line(d, l, 2.5, FUR)
        rings(d, l, (12, 17))
        line(d, l[-3:], 2.5, DARK)
        box(d, 2, level * B, 26, 20 - level * B, FUR)
        stripes(d, [[(x, 5), (x, 14)] for x in (22.5, 25.5)], 1.2)
        head(d, 11, 10, eyes)
        box(d, 2, 12 * B, 26, 2 * B, FUR)
        box(d, 6, 12 * B, 14, 2 * B, BELLY)
        for x in (0, 28):
            box(d, x, 4 * B, 2, 11 * B, SKY)
        box(d, 0, 14 * B, 30, B, SKY)
        box(d, 30, 4 * B, 2, B, SKY)  # the rim

    return f


def out_of_jar(d):  # the jar lies on its side, and the tail is still in it
    small_body(d)
    line(d, curve((27, 14), (33, 14.4), (36, 13.4), (42, 13.4)), 2.5, FUR)
    line(d, [(42, 13.4), (45, 13.6)], 2.5, DARK)
    head(d, 11, 10, "happy", mouth="open")
    for y in (6, 14):
        box(d, 34, y * B, 18, B, SKY)
    box(d, 50, 6 * B, 2, 9 * B, SKY)
    box(d, 34, 5 * B, 2, B, SKY)


# ---- a full memory: overfed, on her back
def stuffed(breath):
    def f(d):
        l = curve((44, 18), (48, 19.4), (51, 18), (50, 13))
        line(d, l, 2.5, FUR)
        line(d, l[-3:], 2.5, DARK)
        for x in (38, 44):  # the hind feet point at the ceiling
            box(d, x, 6, 4, 8, FUR)
            box(d, x, 4, 4, 3 * B, CREAM)
        ell(d, 30, 13.8, 15.6, 7.4 + breath * 1.4, FUR)
        stripes(d, [curve((x, 5), (x + 2, 9), (x + 2, 14), (x, 20)) for x in (38.5, 42)], 1.3)
        ell(d, 28.5, 13.8, 9.5, 5.4 + breath * 1.4, CREAM)
        box(d, 28, 10 * B, 2, B, BELLY)
        head(d, 11, 10, "shut", mouth="open" if breath else "calm")

    return f


# ---- the usage limit is near
def bowl(looks_up):
    def f(d):
        small_tail(d)
        small_body(d)
        head(d, 11, 10, None if looks_up else "right")
        if looks_up:
            sad_eyes(d)
        rows = (
            "  MMMMMMMMMM  ",
            "MMSSSSSSSSSSMM",
            "MMMMMMMMMMMMMM",
            "MMMMMMMMMMMMMM",
            " MMMMMMMMMMMM ",
            "  MMMMMMMMMM  ",
        )
        sprite(d, 38, 9, rows, {"M": MUG, "S": SHADE})

    return f


# ---- the hour
def moonlit(bright):
    def f(d):
        ell(d, 46, 10, 6, 6, GOLD)
        ell(d, 43, 8.6, 5, 5, NONE)
        rows = ("  W  ", "  W  ", "WWWWW", "  W  ", "  W  ") if bright else ("", "", "  W  ")
        sprite(d, 35, 3, rows, {"W": PAPER})
        small_tail(d)
        small_body(d)
        head(d, 11, 10, "right")

    return f


def coffee(k):
    def f(d):
        small_body(d)
        head(d, 11, 10, None)
        sleepy_eyes(d)
        box(d, 26, 9 * B, 14, 8, MUG)
        box(d, 28, 9 * B, 10, B, DUNG)
        sprite(d, 40, 10, ("MMM", "  M", "  M", "MMM"), {"M": MUG})
        rows = ("W   W   W", " W   W   W", " W   W   W", "W   W   W", "W   W   W")
        shifted = (" W   W   W", "W   W   W", "W   W   W", " W   W   W", " W   W   W")
        sprite(d, 28, 3, shifted if k else rows, {"W": PAPER})

    return f


# ---- the calendar
def santa(k):
    def f(d):
        tail(d, k * 3)
        body(d)
        lowered(d, lambda pen: head(pen, 11, 10, "happy"), 4)
        poly(d, [(4, 8), (18, 8), (17, 2), (11, 0), (6, 3)], RED)
        poly(d, [(11, 0), (18, 1), (22, 6), (17, 7)], RED)
        box(d, 4, 5 * B, 14, 2 * B, PAPER)
        box(d, 20 + k * 2, 4 * B, 4, 2 * B, PAPER)

    return f


SPARKS = (
    ("",) * 8 + ("      WW", "      GG", "      FF", "      FF", "      R", "       R"),
    (
        "      GG",
        "RR    GG    RR",
        " RR   GG   RR",
        "   FF WW FF",
        "GGGGGGWWGGGGGG",
        "   FF WW FF",
        " RR   GG   RR",
        "RR    GG    RR",
        "      GG",
    ),
    (
        "      G",
        "R           R",
        "",
        "   F     F",
        "",
        "G           G",
        "",
        "   F     F",
        "",
        "R           R",
        "",
        "      G",
    ),
)


def firework(step):
    def f(d):
        small_tail(d)
        small_body(d)
        head(d, 11, 10, ("right", "open", "happy")[step], mouth="open" if step == 1 else "calm")
        sprite(d, 38, 0, SPARKS[step], {"G": GOLD, "R": RED, "F": FLAME, "W": PAPER})

    return f


def envelope(k):
    def f(d):
        small_body(d)
        head(d, 11, 10, "happy", mouth="open" if k else "calm")
        paw = (24.5, 6.6) if k else (26, 10)
        l = [(25, 16), (27, 12), paw]
        shade(d, lambda m: line(m, l, 5, 255))
        line(d, l, 3, FUR)
        ell(d, *paw, 2.6, 2.2, CREAM)
        box(d, 30, 6 * B, 12, 9 * B, RED)
        sprite(d, 34, 8, (" GG ", "GGGG", "GGGG", " GG "), {"G": GOLD})
        ell(d, 30, 17.4, 2.8, 1.9, CREAM)  # the other paw holds it

    return f


GLOW = (
    ("", "  GGGG      GGGG", "", "", "    GGGGGGGGGG"),
    ("   GG        GG", "  GGGG      GGGG", "", "  GG  GG  GG  GG", "  GGGGGGGGGGGGGG"),
)


def pumpkin(k):
    def f(d):
        tail(d, 0)
        body(d)
        head(d, 11, 10, "open")
        box(d, 20, 7 * B, 2, 3 * B, LEAF)
        box(d, 22, 7 * B, 2, B, LEAF)
        ell(d, 14, 15.6, 12, 4.8, FLAME)
        ell(d, 28, 15.6, 12, 4.8, FLAME)
        ell(d, 21, 15.6, 12, 5.4, FLAME)
        box(d, 10, 18, 28, 2, FLAME)
        for x in (7, 35):
            box(d, x, 10 * B, 1, 4 * B, DUNGL)
        sprite(d, 13, 9, GLOW[k], {"G": GOLD})

    return f


POSES = {
    "jar1": render(in_jar(9, "open", 0)),
    "jar2": render(in_jar(4, "happy", 3)),
    "jar3": render(out_of_jar),
    "full1": render(stuffed(0)),
    "full2": render(stuffed(1)),
    "bowl1": render(bowl(False)),
    "bowl2": render(bowl(True)),
    "moon1": render(moonlit(False)),
    "moon2": render(moonlit(True)),
    "coffee1": render(coffee(0)),
    "coffee2": render(coffee(1)),
    "santa1": render(santa(0)),
    "santa2": render(santa(1)),
    "firework1": render(firework(0)),
    "firework2": render(firework(1)),
    "firework3": render(firework(2)),
    "envelope1": render(envelope(0)),
    "envelope2": render(envelope(1)),
    "pumpkin1": render(pumpkin(0)),
    "pumpkin2": render(pumpkin(1)),
}
