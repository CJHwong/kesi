"""The cat as shapes, and the sampler that turns a drawing into block characters.

A cell is 2 units wide and 4 high, and holds 2 x 3 blocks. `d` is the pen.
A block takes the color that covers most of it, and a cell holds two colors.
"""

from PIL import Image, ImageDraw

COLS, ROWS, S = 26, 5, 12
W, H = COLS * 2, ROWS * 4
NONE = (0, 0, 0)
FUR = (155, 122, 72)
DARK = (88, 88, 88)
CREAM = (240, 216, 168)
BELLY = (215, 160, 100)
EYE = (140, 200, 160)
NOSE = (200, 120, 100)
SHADE = (48, 48, 48)
PUPIL = (28, 28, 28)
DUNG = (100, 50, 20)
DUNGL = (160, 76, 20)
# Props, for the scenes.
PAPER = (238, 238, 238)
GOLD = (255, 215, 0)
STEEL = (135, 135, 175)
LEAF = (95, 175, 95)
SKY = (95, 175, 215)
FLAME = (255, 135, 0)


def pts(p):
    return [(x * S, y * S) for x, y in p]


def ell(d, cx, cy, rx, ry, c):
    d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], fill=c)


def poly(d, p, c):
    d.polygon(pts(p), fill=c)


def box(d, x, y, w, h, c):
    d.rectangle([x * S, y * S, (x + w) * S - 1, (y + h) * S - 1], fill=c)


def line(d, p, w, c):
    p = pts(p)
    d.line(p, fill=c, width=int(w * S), joint="curve")
    for x, y in (p[0], p[-1]):
        r = w * S / 2
        d.ellipse([x - r, y - r, x + r, y + r], fill=c)


def curve(a, b, c, e, n=24):
    return [
        tuple(
            (1 - t) ** 3 * p + 3 * (1 - t) ** 2 * t * q + 3 * (1 - t) * t * t * r + t**3 * s
            for p, q, r, s in zip(a, b, c, e)
        )
        for t in [i / n for i in range(n + 1)]
    ]


def shade(d, paint):
    from PIL import ImageChops

    im = d._image
    mask = Image.new("L", im.size, 0)
    paint(ImageDraw.Draw(mask))
    drawn = im.convert("L").point(lambda v: 255 if v else 0)
    im.paste(SHADE, (0, 0), ImageChops.multiply(mask, drawn))


def stripes(d, lines, w):
    # Only on fur, so a stripe never leaves the outline.
    im = d._image
    mask = Image.new("L", im.size, 0)
    m = ImageDraw.Draw(mask)
    for l in lines:
        line(m, l, w, 255)
    fur = im.convert("RGB").point(lambda v: v)
    px = Image.new("L", im.size, 0)
    bands = [b.point(lambda v, t=t: 255 if v == t else 0) for b, t in zip(im.split(), FUR)]
    from PIL import ImageChops

    keep = ImageChops.multiply(ImageChops.multiply(bands[0], bands[1]), ImageChops.multiply(bands[2], mask))
    im.paste(DARK, (0, 0), keep)


def rings(d, l, spots, reach=1.7):  # bars across the tail, so rings never merge
    for q in spots:
        (x0, y0), (x1, y1) = l[q - 1], l[q + 1]
        n = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        X, Y = -(y1 - y0) / n * reach, (x1 - x0) / n * reach
        stripes(d, [[(l[q][0] - X, l[q][1] - Y), (l[q][0] + X, l[q][1] + Y)]], 1.25)


def tail(d, lift):
    l = curve((40, 18), (48, 20.5), (52, 16 - lift), (47.5, 10.5 - lift))
    line(d, l, 2.7, FUR)
    rings(d, l, (9, 13, 17))
    line(d, l[-2:], 2.7, DARK)


def body(d):
    poly(
        d,
        curve((14, 9), (22, 4.5), (35, 4.5), (41, 10))
        + curve((41, 10), (44, 13), (44, 17), (42, 20))
        + [(12, 20), (11, 15)],
        FUR,
    )
    ell(d, 24, 17.4, 5.4, 2.6, BELLY)
    stripes(
        d,
        [
            curve((x, 4), (x + 1.6, 7), (x + 1.6, 9), (x + 0.4, b))
            for x, b in ((21, 13), (24.4, 14), (27.8, 14), (31.2, 10.5), (34.6, 10), (38, 10))
        ],
        1.25,
    )
    stripes(d, [curve((20, 6.2), (26, 4.4), (34, 4.4), (40, 9))], 1.5)
    stripes(
        d,
        [
            curve((34, 13.6), (37, 13), (39, 14), (40.4, 16)),
            curve((34, 16.4), (36.6, 15.8), (38.4, 16.4), (39.6, 18.4)),
        ],
        1.2,
    )
    shade(d, lambda m: line(m, curve((32, 19), (29.5, 13.5), (33, 10.5), (37.5, 12)), 1, 255))  # haunch
    poly(d, [(11, 16.6), (26, 17), (27, 20), (10, 20)], BELLY)
    box(d, 14, 16, 1, 1.33, DARK)
    box(d, 21, 17.33, 3, 1.33, DARK)  # folded paws
    shade(
        d, lambda m: (line(m, [(18.5, 17.8), (18.5, 20)], 1, 255), line(m, [(33, 19.4), (39, 19.4)], 1, 255))
    )


def ears(d, cx, cy, flat):
    for s in (-1, 1):
        if flat:
            poly(d, [(cx + s * 8.4, cy), (cx + s * 10.6, cy - 5.4), (cx + s * 3, cy - 5)], FUR)
            continue
        poly(
            d,
            [
                (cx + s * 8.8, cy - 1.5),
                (cx + s * (7.4 + flat), cy - 10 + flat * 2.6),
                (cx + s * 1.6, cy - 4.8),
            ],
            FUR,
        )
        poly(
            d,
            [(cx + s * 7.2, cy - 3.6), (cx + s * (6.8 + flat), cy - 8 + flat * 2), (cx + s * 3.6, cy - 4.6)],
            NOSE,
        )


def head(d, cx, cy, eyes, flat=0, mouth="calm"):
    shade(d, lambda m: ell(m, cx, cy, 9.7, 7.6, 255))
    ears(d, cx, cy, flat)
    ell(d, cx, cy, 8.7, 6.4, FUR)
    line(d, [(cx - 2.6, cy - 5.8), (cx + 2.6, cy - 5.8)], 1.5, DARK)
    for x in (-2.6, 0, 2.6):
        line(d, [(cx + x, cy - 6), (cx + x * 0.8, cy - 3.4)], 1, DARK)
    for s in (-1, 1):
        ell(d, cx + s * 3.4, cy + 2.6, 2.6, 1.6, BELLY)
        line(d, [(cx + s * 8.4, cy + 0.8), (cx + s * 7, cy + 1.2)], 1, DARK)
        line(d, [(cx + s * 7.6, cy + 3.4), (cx + s * 6, cy + 3.4)], 0.9, DARK)
    ell(d, cx - 2, cy + 3.9, 2.7, 2.2, CREAM)
    ell(d, cx + 2, cy + 3.9, 2.7, 2.2, CREAM)
    y = 8  # one row of cells
    for s in (-1, 1):
        x = cx + s * 5 - 2
        if eyes in ("open", "left", "right"):
            box(d, x, 8, 4, 4, EYE)
            box(d, x + {"open": 1, "left": 0, "right": 2}[eyes], 8, 2, 4 if eyes != "open" else 2.7, PUPIL)
        elif eyes == "shut":
            box(d, x, 10.67, 4, 1.33, PUPIL)
        elif eyes == "happy":
            box(d, x + 1, 8, 2, 1.33, PUPIL)
            box(d, x, 9.33, 1, 1.33, PUPIL)
            box(d, x + 3, 9.33, 1, 1.33, PUPIL)
        elif eyes == "hurt":
            near, far = (3, 0) if s < 0 else (0, 3)
            box(d, x + far, 8, 1, 1.33, PUPIL)
            box(d, x + 1, 9.33, 2, 1.33, PUPIL)
            box(d, x + near, 9.33, 1, 1.33, PUPIL)
            box(d, x + far, 10.67, 1, 1.33, PUPIL)
    box(d, cx - 1, 12, 2, 1.33, NOSE)
    if mouth == "open":
        box(d, cx - 1, 13.33, 2, 2.67, PUPIL)
    else:
        box(d, cx - 1, 14.67, 2, 1.33, PUPIL)


def sit(eyes, lift=0, flat=0, mouth="calm"):
    def f(d):
        tail(d, lift)
        body(d)
        head(d, 11, 10, eyes, flat, mouth)

    return f


def curled(breath):
    def f(d):
        poly(
            d,
            curve((8, 20), (6, 6 - breath), (24, 3 - breath), (35, 6 - breath))
            + curve((35, 6 - breath), (47, 9), (47, 18), (43, 20)),
            FUR,
        )
        stripes(
            d,
            [
                curve((x, 3), (x + 2, 7), (x + 2.4, 9), (x + 1, b))
                for x, b in ((21, 11), (24.6, 12), (28.2, 12), (31.8, 12), (35.4, 12), (39, 13))
            ],
            1.25,
        )
        stripes(d, [curve((16, 5.4), (24, 3.4 - breath), (34, 4.6 - breath), (43, 9))], 1.4)
        l = curve((43, 18.4), (36, 18.6), (28, 18.6), (21, 18.4))
        shade(d, lambda m: line(m, l, 4.8, 255))
        line(d, l, 2.6, FUR)
        rings(d, l, (5, 9, 13, 17))
        line(d, l[22:], 2.6, DARK)
        cx, cy = 11, 14
        shade(d, lambda m: ell(m, cx, cy, 9.2, 6.2, 255))
        for s in (-1, 1):
            poly(d, [(cx + s * 7.6, cy - 1), (cx + s * 6.4, cy - 7.6), (cx + s * 1.4, cy - 3.6)], FUR)
            poly(d, [(cx + s * 6, cy - 3), (cx + s * 5.8, cy - 5.6), (cx + s * 3.8, cy - 3.4)], NOSE)
        ell(d, cx, cy, 8, 5, FUR)
        line(d, [(cx - 2.2, cy - 4.6), (cx + 2.2, cy - 4.6)], 1.3, DARK)
        for x in (-2.2, 0, 2.2):
            line(d, [(cx + x, cy - 5), (cx + x * 0.8, cy - 3)], 1, DARK)
        ell(d, cx, cy + 3.4, 3.6, 1.9, CREAM)
        for s in (-1, 1):
            x = cx + s * 4 - 2
            box(d, x, 13.33, 4, 1.33, PUPIL)
        box(d, cx - 1, 16, 2, 1.33, NOSE)

    return f


def glyph(n):
    if n in (0, 21, 42, 63):
        return {0: " ", 21: "\u258c", 42: "\u2590", 63: "\u2588"}[n]
    return chr(0x1FB00 + n - 1 - (n > 21) - (n > 42))


def render(fn):
    im = Image.new("RGB", (W * S, H * S), NONE)
    pen = ImageDraw.Draw(im)
    pen._image = im
    fn(pen)
    rows = []
    bh = 4 * S // 3
    for r in range(ROWS):
        runs = []
        for c in range(COLS):
            blocks = []
            for y in range(3):
                for x in range(2):
                    X, Y = (c * 2 + x) * S, r * 4 * S + y * bh
                    blocks.append(max((n, k) for n, k in im.crop((X, Y, X + S, Y + bh)).getcolors())[1])
            tally = {
                k: blocks.count(k) * {EYE: 1.6, PUPIL: 1.6, NOSE: 1.6, SHADE: 1.2}.get(k, 1) for k in blocks
            }
            solid = sorted((k for k in tally if k != NONE), key=lambda k: -tally[k])
            fg = solid[0] if solid else None
            bg = None
            if NONE in tally:
                n = sum(1 << i for i, k in enumerate(blocks) if k != NONE)
            elif len(solid) > 1:
                bg = solid[1]
                near = lambda k: min((fg, bg), key=lambda q: sum((a - b) ** 2 for a, b in zip(k, q)))
                n = sum(1 << i for i, k in enumerate(blocks) if near(k) == fg)
            else:
                n = 63
            ch = glyph(n)
            if runs and runs[-1][1:] == [fg, bg]:
                runs[-1][0] += ch
            else:
                runs.append([ch, fg, bg])
        rows.append(runs)
    return rows


def value(ch):
    for n in range(64):
        if glyph(n) == ch:
            return n


POSES = {
    "calm": render(sit("open")),
    "left": render(sit("left")),
    "right": render(sit("right", lift=2)),
    "blink": render(sit("shut")),
    "happy": render(sit("happy", lift=4, mouth="open")),
    "hurt": render(sit("hurt", flat=1.4)),
    "nap": render(curled(0)),
    "napOut": render(curled(1)),
}
