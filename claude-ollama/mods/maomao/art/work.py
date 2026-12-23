"""What she does while Claude works."""

from shapes import *  # noqa: F403 - every shape and color is a word of this drawing
from tricks import CARTON, MUG, R, SAND, side

EYE_LEFTS = (4, 14)


def cat(d, eyes, tail_lift=None):  # no tail when the prop needs its place
    if tail_lift is not None:
        tail(d, tail_lift)
    body(d)
    head(d, 11, 10, eyes)


def arm(d, points):  # a dark edge keeps the leg apart from the body
    shade(d, lambda mask: line(mask, points, 5, 255))
    line(d, points, 3.2, FUR)
    ell(d, *points[-1], 2.4, 1.9, CREAM)


def halo(d, points):  # the same dark edge, for a prop in front of the body
    shade(d, lambda mask: mask.polygon(pts(points), fill=255))


def reading(turning):
    def draw(d):
        cat(d, None)
        for x in EYE_LEFTS:
            box(d, x - 1, 5 * R, 6, 5 * R, MUG)
            box(d, x, 6 * R, 4, 3 * R, EYE)
            box(d, x + 2, 7 * R, 2, 2 * R, PUPIL)
        box(d, 9, 7 * R, 4, R, MUG)
        halo(d, [(18, 13.33), (48, 12), (48, 20), (18, 20)])
        box(d, 20, 10 * R, 26, 5 * R, SKY)
        for x in (20, 34):
            box(d, x, 9 * R, 12, 5 * R, PAPER)
            box(d, x + 2, 10 * R, 8, R, STEEL)
        if turning:
            halo(d, [(34, 18), (36, 7), (42, 5), (40, 18)])
            poly(d, [(32, 18.67), (34, 7), (40, 5.4), (38, 18.67)], PAPER)

    return draw


def typing(left_down):
    def draw(d):
        cat(d, "right")
        halo(d, [(24, 8), (42, 8), (42, 20), (24, 20)])
        poly(d, [(44, 18.6), (48, 6.67), (51, 6.67), (47, 18.6)], STEEL)
        poly(d, [(43, 17.33), (46, 6.67), (48, 6.67), (45, 17.33)], SKY)
        box(d, 24, 12 * R, 22, 3 * R, STEEL)
        box(d, 26, 6 * R, 16, 6 * R, FUR)
        box(d, 34, 7 * R, 1, 5 * R, SHADE)
        for x, down in ((28, left_down), (36, not left_down)):
            if down:
                box(d, x, 10 * R, 4, 3 * R, CREAM)
                continue
            box(d, x, 8 * R, 4, 2 * R, CREAM)
            box(d, x, 10 * R, 4, 2 * R, SHADE)

    return draw


def sniffing(step):
    def draw(d):
        cat(d, "right")
        x = 34 + step * 2  # even, so the rim and the glass share no cell with a third color
        arm(d, [(25, 18), (33, 18), (x + 5, 18)])
        for down in range(5):  # the handle, clear of her body
            box(d, x + 6 + down * 2, (9 + down) * R, 4, 2 * R, DUNGL)
        for inset, top in ((0, 3), (2, 1), (4, 0)):
            box(d, x - 8 + inset, top * R, 16 - inset * 2, (11 - top * 2) * R, GOLD)
        box(d, x - 4, 2 * R, 8, 7 * R, PAPER)
        box(d, x - 6, 3 * R, 12, 5 * R, PAPER)
        box(d, x - 2, 6 * R, 4, 2 * R, DUNG)  # a paw print: the clue
        for toe, row in ((-5, 4), (-1, 3), (3, 4)):
            box(d, x + toe, row * R, 2, 2 * R, DUNG)

    return draw


def testing(rise):
    def draw(d):
        cat(d, None)
        box(d, 2, 7 * R, 18, R, STEEL)
        for x in EYE_LEFTS:
            box(d, x - 1, 5 * R, 6, 5 * R, STEEL)
            box(d, x, 6 * R, 4, 3 * R, SKY)
            box(d, x + 2, 7 * R, 2, 2 * R, PUPIL)
        halo(d, [(41, 9), (47, 9), (47, 12), (52, 20), (36, 20), (41, 12)])
        poly(d, [(43, 10), (47, 10), (47, 13), (52, 20), (38, 20), (43, 13)], PAPER)
        box(d, 42, 7 * R, 6, R, PAPER)
        poly(d, [(42.6, 14.67), (47.4, 14.67), (50, 18.67), (40, 18.67)], LEAF)
        for x, row in ((44, 3), (46, 5)) if rise else ((46, 4), (44, 6)):
            box(d, x, row * R, 2, R, LEAF)
        box(d, 43 if rise else 46, 12 * R, 1, R, PAPER)

    return draw


def globe(turned):
    def draw(d):
        cat(d, "right")
        shade(d, lambda mask: ell(mask, 42, 10, 8.6, 7.2, 255))
        ell(d, 42, 10, 7.4, 6, SKY)
        lands = ((37, 6, 4, 3), (39, 9, 3, 2), (45, 7, 3, 3)) if turned else ((40, 5, 5, 3), (42, 8, 4, 3))
        for x, row, wide, high in lands:
            box(d, x, row * R, wide, high * R, LEAF)
        box(d, 40, 12 * R, 4, 2 * R, GOLD)
        box(d, 38, 14 * R, 8, R, GOLD)
        arm(d, [(27, 18), (31, 16), (36, 12 if turned else 14.6)])

    return draw


def unpacking(is_open):
    def draw(d):
        cat(d, "right")
        halo(d, [(25, 12), (50, 12), (50, 20), (25, 20)])
        if is_open:
            halo(d, [(27, 3), (50, 9), (50, 12), (27, 12)])
            line(d, [(29, 6), (49, 11)], 1.8, DUNGL)
        box(d, 28, 9 * R, 20, 6 * R, CARTON)
        box(d, 36, 9 * R, 4, 6 * R, PAPER)
        if not is_open:
            box(d, 26, 9 * R, 24, R, DUNGL)
        arm(d, [(23, 18), (24, 14), (28, 6.4 if is_open else 11)])

    return draw


def thinking(count):
    def draw(d):
        cat(d, None, 0)
        for x in EYE_LEFTS:
            box(d, x, 6 * R, 4, 3 * R, EYE)
            box(d, x + 2, 6 * R, 2, R, PUPIL)
        elbow = [(27, 18.6), (22, 18.6), (17, 16)]
        shade(d, lambda mask: line(mask, elbow, 5.4, 255))
        line(d, elbow, 3.6, FUR)
        shade(d, lambda mask: ell(mask, 16, 15, 4.2, 3.4, 255))
        ell(d, 16, 15, 3.1, 2.4, CREAM)
        for x, row, wide, high in ((21, 5, 1, 1), (22, 3, 2, 1), (22, 0, 4, 2))[:count]:
            box(d, x, row * R, wide, high * R, PAPER)

    return draw


def sweeping(swing):
    def draw(d):
        cat(d, "right")
        foot = 47 - swing * 5
        halo(d, [(foot - 3, 11), (foot + 3, 11), (foot + 6, 20), (foot - 6, 20)])
        arm(d, [(30, 17), (35, 12), (41, 8)])
        halo(d, [(40, 9), (46, 9), (foot + 2, 14), (foot - 2, 14)])
        line(d, [(43, 4.8), (foot, 14)], 2, MUG)
        ell(d, 42, 7.6, 2, 1.6, CREAM)
        poly(d, [(foot - 2, 13.33), (foot + 2, 13.33), (foot + 5, 20), (foot - 5, 20)], GOLD)
        for x in (-2, 2):
            box(d, foot + x, 13 * R, 1, 2 * R, DUNGL)
        for x, row in ((49, 12), (51, 14)) if swing else ():
            box(d, x, row * R, 1, R, SAND)

    return draw


POSES = {
    "read1": render(reading(False)),
    "read2": render(reading(True)),
    "type1": render(typing(True)),
    "type2": render(typing(False)),
    "sniff1": render(sniffing(0)),
    "sniff2": render(sniffing(1)),
    "lab1": render(testing(False)),
    "lab2": render(testing(True)),
    "web1": render(globe(False)),
    "web2": render(globe(True)),
    "unpack1": render(unpacking(False)),
    "unpack2": render(unpacking(True)),
    "think1": render(thinking(2)),
    "think2": render(thinking(3)),
    "tidy1": render(sweeping(0)),
    "tidy2": render(sweeping(1)),
}
