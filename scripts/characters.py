"""Shape-built cartoon cast, version 2.

Head is the largest shape and overlaps the bean body by ~15% of its height.
Legs are thin sticks. Hair is a shaped silhouette with a real hairline, a
fringe, an inner shadow and one highlight stroke. Every expression keeps its
identity while talking: each preset owns a three-level talking mouth instead of
swapping to a generic pink O.

    draw(look, expression, mouth_level=0..3, blink=False, head_px=..., ...)
        -> (RGBA sprite, head centre in sprite pixels)
"""

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import story_schema as schema

OUTLINE = "#1E1424"
SUPERSAMPLE = 2
SKIN_TONES = schema.SKIN_TONES
EYE_STYLES = schema.EYE_STYLES
MOUTH_STYLES = schema.MOUTH_STYLES

HAIR_STYLES = ("bowl", "long_straight", "straight_fringe", "bob",
               "bob_sidebangs", "pixie", "parted_crop", "bun", "ponytail",
               "pigtails", "spiky", "messy", "curly", "undercut", "cap")
HAND_POSES = schema.HAND_POSES
POSES = schema.POSES

# eye, brow, closed mouth, talking shape, extras
EXPRESSIONS = {
    "neutral": ("dot", "relaxed", "line", "line", ()),
    "nervous": ("dot", "worried", "squiggle", "nervous", ()),
    "shocked": ("ring", "raised", "open_o", "shock", ()),
    "smug": ("half_lidded", "skeptic", "smirk", "smirk", ()),
    "angry": ("angry", "angry", "frown", "shout", ("anger",)),
    "sad": ("sad", "sad", "frown", "frown", ()),
    "crying": ("teary", "sad", "frown", "cry", ("tears",)),
    "happy": ("dot", "relaxed", "smile", "smile", ("blush",)),
    "suspicious": ("half_lidded", "skeptic", "line", "smirk", ()),
    "tired": ("half_lidded", "tired", "line", "tired", ()),
    "embarrassed": ("dot", "worried", "squiggle", "nervous", ("blush",)),
}

assert set(EXPRESSIONS) == set(schema.PRESET_NAMES)


def hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def shade(color, amount=0.18):
    return "#%02X%02X%02X" % mix(hex_rgb(color), (0, 0, 0), amount)


def lighten(color, amount=0.18):
    return "#%02X%02X%02X" % mix(hex_rgb(color), (255, 255, 255), amount)


def design_version_of(look):
    try:
        version = int(look.get("design_version", 1))
    except (TypeError, ValueError):
        version = 1
    return version if version >= 2 else 1


def body_shirt(look, version=2):
    """The visible torso colour: the ivory dress covers the shirt when worn."""
    if version >= 2 and "wedding_dress" in (look.get("accessories") or ()):
        return "#F8F6F0"
    return look.get("shirt") or "#2E8B8B"


def default_hair(look):
    female = (look.get("kasarian") or "").lower().startswith("b")
    try:
        scale = float(look.get("scale") or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    if female:
        return "pigtails" if scale < 0.85 else "bob_sidebangs"
    return "bowl" if scale < 0.85 else "parted_crop"


class Frame:
    """Drawing helper on a supersampled canvas, coordinates in head diameters."""

    def __init__(self, width, height, unit):
        self.unit = unit
        self.img = Image.new("RGBA", (int(width), int(height)), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.stroke = max(2, int(0.021 * unit))

    def px(self, *values):
        return [int(round(v * self.unit)) for v in values]

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=True, width=None):
        box = self.px(cx - rx, cy - ry, cx + rx, cy + ry)
        self.d.ellipse(box, fill=fill,
                       outline=OUTLINE if outline else None,
                       width=width or self.stroke)

    def rect(self, x0, y0, x1, y1, fill=None, outline=True, radius=0.0,
             width=None):
        box = self.px(x0, y0, x1, y1)
        if radius:
            self.d.rounded_rectangle(
                box, radius=int(radius * self.unit), fill=fill,
                outline=OUTLINE if outline else None,
                width=width or self.stroke)
        else:
            self.d.rectangle(box, fill=fill,
                             outline=OUTLINE if outline else None,
                             width=width or self.stroke)

    def polygon(self, points, fill=None, outline=True, close=True):
        pts = [tuple(self.px(x, y)) for x, y in points]
        self.d.polygon(pts, fill=fill,
                       outline=OUTLINE if outline and not close else None)
        if outline and close:
            self.d.line(pts + [pts[0]], fill=OUTLINE, width=self.stroke,
                        joint="curve")

    def line(self, points, fill=OUTLINE, width=None):
        pts = [tuple(self.px(x, y)) for x, y in points]
        self.d.line(pts, fill=fill, width=width or self.stroke, joint="curve")

    def arc(self, cx, cy, rx, ry, start, end, fill=OUTLINE, width=None):
        box = self.px(cx - rx, cy - ry, cx + rx, cy + ry)
        self.d.arc(box, start, end, fill=fill, width=width or self.stroke)

    def pie(self, cx, cy, rx, ry, start, end, fill=None, outline=True):
        box = self.px(cx - rx, cy - ry, cx + rx, cy + ry)
        self.d.pieslice(box, start, end, fill=fill,
                        outline=OUTLINE if outline else None)


# ---------------------------------------------------------------------------
# hair
# ---------------------------------------------------------------------------
def _hair_back(f, style, color, cx, cy, r):
    hair = shade(color, 0.10)
    if style == "bob_sidebangs":
        for side in (-1, 1):
            pts = [(cx + side * 0.72 * r, cy - 0.10 * r),
                   (cx + side * 0.92 * r, cy + 0.12 * r),
                   (cx + side * 1.18 * r, cy + 0.86 * r),
                   (cx + side * 1.02 * r, cy + 1.32 * r),
                   (cx + side * 0.70 * r, cy + 1.18 * r),
                   (cx + side * 0.62 * r, cy + 0.38 * r)]
            f.polygon(pts, fill=hair)
    elif style == "pigtails":
        tie = shade(color, 0.30)
        for side in (-1, 1):
            px = cx + side * 1.02 * r
            top = cy + 0.02 * r
            pts = [(px, top),
                   (px + 0.18 * r, cy + 0.24 * r),
                   (px + 0.15 * r, cy + 0.46 * r),
                   (px, cy + 0.58 * r),
                   (px - 0.15 * r, cy + 0.46 * r),
                   (px - 0.18 * r, cy + 0.24 * r)]
            f.polygon(pts, fill=hair)
            f.ellipse(px, cy + 0.35 * r, 0.12 * r, 0.16 * r,
                      fill=lighten(hair, 0.05), outline=False)
            f.ellipse(px, top + 0.03 * r, 0.075 * r, 0.055 * r,
                      fill=tie, outline=False)
    elif style in ("long_straight", "straight_fringe", "bob", "ponytail"):
        length = 1.7 * r if style != "bob" else 0.9 * r
        if style == "ponytail":
            f.ellipse(cx + 1.02 * r, cy + 0.15 * r, 0.26 * r, 0.55 * r,
                      fill=hair)
            f.polygon([(cx + 0.72 * r, cy - 0.06 * r),
                       (cx + 1.30 * r, cy + 0.18 * r),
                       (cx + 1.44 * r, cy + 0.74 * r),
                       (cx + 1.08 * r, cy + 0.96 * r),
                       (cx + 0.88 * r, cy + 0.38 * r)],
                      fill=hair)
            f.ellipse(cx + 1.10 * r, cy + 0.10 * r, 0.18 * r, 0.20 * r,
                      fill=lighten(hair, 0.06), outline=False)
            f.ellipse(cx + 0.88 * r, cy + 0.02 * r, 0.10 * r, 0.07 * r,
                      fill="#C9A227", outline=False)
        side_length = 0.55 * r if style == "ponytail" else length
        for side in (-1, 1):
            x0 = cx + side * 0.74 * r
            x1 = cx + side * 1.16 * r
            f.rect(min(x0, x1), cy - 0.12 * r, max(x0, x1),
                   cy + side_length, fill=hair, radius=0.24 * r)
    elif style == "curly":
        for side in (-1, 1):
            for i in range(3):
                f.ellipse(cx + side * (0.53 + 0.17 * i) * r,
                          cy + (0.1 * i + 0.25) * r,
                          0.32 * r, 0.30 * r, fill=hair)


def _veil_back(f, cx, cy, r, body_bottom):
    """Soft semi-transparent veil behind the head and shoulders.

    It is drawn on its own RGBA layer and alpha-composited, so the
    supersampled sprite cache sees one normal RGBA sprite and the face is
    still painted on top afterwards.
    """
    veil = Frame(f.img.width, f.img.height, f.unit)
    top = cy - 0.08 * r
    bottom = cy + 0.85 * (body_bottom - cy)
    outer = [(cx - 0.52 * r, top), (cx + 0.52 * r, top),
             (cx + 1.45 * r, bottom), (cx + 1.05 * r, bottom + 0.10 * r),
             (cx, bottom + 0.16 * r), (cx - 1.05 * r, bottom + 0.10 * r),
             (cx - 1.45 * r, bottom)]
    veil.polygon(outer, fill=(232, 226, 214, 160), outline=False)
    inner = [(cx - 0.34 * r, top + 0.05 * r),
             (cx + 0.34 * r, top + 0.05 * r),
             (cx + 0.92 * r, bottom - 0.02 * r),
             (cx, bottom + 0.05 * r),
             (cx - 0.92 * r, bottom - 0.02 * r)]
    veil.polygon(inner, fill=(244, 239, 229, 110), outline=False)
    edge = (190, 182, 168, 153)
    veil.line(outer + [outer[0]], fill=edge,
              width=max(2, int(veil.stroke * 0.55)))
    veil.line([(cx - 1.05 * r, bottom + 0.10 * r),
               (cx, bottom + 0.16 * r),
               (cx + 1.05 * r, bottom + 0.10 * r)],
              fill=edge, width=max(2, int(veil.stroke * 0.55)))
    for side in (-1, 1):
        veil.line([(cx + side * 0.28 * r, top + 0.08 * r),
                   (cx + side * 0.52 * r, bottom - 0.04 * r)],
                  fill=(200, 192, 178, 120),
                  width=max(2, int(veil.stroke * 0.6)))
    f.img.alpha_composite(veil.img)


def _hair_cap(f, style, color, cx, cy, r):
    """Front hair with a shaped, curved hairline, fringe and side strands."""
    g = Frame(f.img.width, f.img.height, f.unit)
    hair = shade(color, 0.05)
    hair_dark = shade(color, 0.34)
    hair_light = lighten(color, 0.24)

    if style == "bob_sidebangs":
        peak, side, sweep = 0.60, 0.32, 0.10
    elif style in ("straight_fringe", "bowl", "bob"):
        peak, side, sweep = 0.54, 0.27, 0.20
    elif style == "parted_crop":
        peak, side, sweep = 0.62, 0.38, 0.12
    elif style in ("pixie", "undercut"):
        peak, side, sweep = 0.58, 0.25, 0.14
    elif style in ("spiky", "messy"):
        peak, side, sweep = 0.56, 0.25, 0.12
    elif style in ("bun", "ponytail", "long_straight", "curly", "pigtails"):
        peak, side, sweep = 0.55, 0.26, 0.16
    else:
        peak, side, sweep = 0.54, 0.26, 0.14

    def curve_y(x):
        u = min(1.0, abs(x - cx) / (1.10 * r))
        base = peak + (side - peak) * (u ** 1.7)
        bump = sweep * math.exp(-(((x - (cx + 0.42 * r)) / (0.40 * r)) ** 2))
        return cy - (base - bump) * r

    if style == "spiky":
        pts = [(cx - 1.04 * r, curve_y(cx - 1.04 * r))]
        for i in range(5):
            x = cx - 0.92 * r + (1.84 * r) * i / 5.0
            pts.append((x + 0.08 * r, cy - 1.03 * r))
            pts.append((x + 0.30 * r, cy - 0.58 * r))
        pts.append((cx + 1.04 * r, curve_y(cx + 1.04 * r)))
        g.polygon(pts, fill=hair)
    elif style == "curly":
        g.ellipse(cx, cy - 0.10 * r, 1.06 * r, 1.02 * r, fill=hair)
        for i in range(7):
            angle = math.pi * (1.0 + i / 6.0)
            g.ellipse(cx + math.cos(angle) * 0.86 * r,
                      cy + math.sin(angle) * 0.76 * r - 0.06 * r,
                      0.22 * r, 0.21 * r, fill=hair, outline=False)
    elif style == "messy":
        g.ellipse(cx, cy - 0.10 * r, 1.04 * r, 0.98 * r, fill=hair)
        for dx, dy, rx_, ry_ in ((-0.64, -0.46, 0.22, 0.17),
                                 (0.52, -0.58, 0.24, 0.19),
                                 (-0.04, -0.80, 0.20, 0.16),
                                 (0.82, -0.18, 0.16, 0.14)):
            g.ellipse(cx + dx * r, cy + dy * r, rx_ * r, ry_ * r,
                      fill=hair, outline=False)
    elif style == "bun":
        g.ellipse(cx, cy - 0.10 * r, 1.02 * r, 1.00 * r, fill=hair)
        g.ellipse(cx, cy - 1.10 * r, 0.30 * r, 0.29 * r, fill=hair)
    elif style == "undercut":
        g.ellipse(cx, cy - 0.16 * r, 1.02 * r, 0.84 * r, fill=hair)
    elif style == "parted_crop":
        g.polygon([(cx - 1.06 * r, cy - 0.08 * r),
                   (cx - 1.00 * r, cy - 0.58 * r),
                   (cx - 0.54 * r, cy - 0.92 * r),
                   (cx + 0.24 * r, cy - 0.98 * r),
                   (cx + 0.92 * r, cy - 0.80 * r),
                   (cx + 1.06 * r, cy - 0.26 * r),
                   (cx + 0.98 * r, cy + 0.02 * r),
                   (cx - 0.98 * r, cy + 0.02 * r)],
                  fill=hair)
        g.polygon([(cx + 0.18 * r, cy - 0.96 * r),
                   (cx + 0.87 * r, cy - 0.74 * r),
                   (cx + 0.42 * r, cy - 0.62 * r),
                   (cx - 0.34 * r, cy - 0.72 * r)],
                  fill=hair, outline=False)
        g.line([(cx + 0.19 * r, cy - 1.00 * r),
                (cx + 0.19 * r, cy - 0.50 * r)],
               fill=hair_dark, width=max(2, int(f.stroke * 0.8)))
    elif style == "bob_sidebangs":
        g.ellipse(cx, cy - 0.10 * r, 1.02 * r, 1.00 * r, fill=hair)
        g.polygon([(cx - 0.90 * r, cy - 0.80 * r),
                   (cx + 0.60 * r, cy - 0.76 * r),
                   (cx + 0.42 * r, cy - 0.52 * r),
                   (cx - 0.42 * r, cy - 0.56 * r)],
                  fill=lighten(hair, 0.06), outline=False)
        g.line([(cx - 0.48 * r, cy - 0.57 * r),
                (cx + 0.34 * r, cy - 0.58 * r),
                (cx + 0.64 * r, cy - 0.74 * r)],
               fill=hair_dark, width=max(2, int(f.stroke * 0.8)))
    elif style == "ponytail":
        g.ellipse(cx, cy - 0.10 * r, 1.02 * r, 0.99 * r, fill=hair)
    else:
        g.ellipse(cx, cy - 0.10 * r, 1.03 * r, 1.00 * r, fill=hair)

    mask = Image.new("L", g.img.size, 0)
    md = ImageDraw.Draw(mask)
    top = int(max(0, cy - 1.25 * r) * f.unit)
    pts = [(-4, top), (g.img.width + 4, top)]
    steps = 26
    for i in range(0, steps + 1):
        x = cx + 1.12 * r - (2.24 * r) * i / steps
        pts.append((int(x * f.unit), int(curve_y(x) * f.unit)))
    md.polygon(pts, fill=255)
    if style == "parted_crop":
        notch = [(cx + 0.12 * r, cy - 1.30 * r),
                 (cx + 0.30 * r, cy - 1.30 * r),
                 (cx + 0.21 * r, cy - 0.46 * r)]
        md.polygon([tuple(g.px(x, y)) for x, y in notch], fill=0)
    alpha = ImageChops.multiply(g.img.getchannel("A"), mask)
    g.img.putalpha(alpha)

    shadow = Image.new("RGBA", g.img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    shadow_pts = []
    for i in range(0, steps + 1):
        x = cx - 1.08 * r + (2.16 * r) * i / steps
        shadow_pts.append((int(x * f.unit),
                           int((curve_y(x) + 0.10 * r) * f.unit)))
    for i in range(steps, -1, -1):
        x = cx - 1.08 * r + (2.16 * r) * i / steps
        shadow_pts.append((int(x * f.unit),
                           int((curve_y(x) - 0.01 * r) * f.unit)))
    sd.polygon(shadow_pts, fill=hex_rgb(hair_dark) + (110,))
    shadow.putalpha(ImageChops.multiply(shadow.getchannel("A"), mask))
    g.img.alpha_composite(shadow)

    # a lighter rim keeps near-black hair from sinking into the night wall
    hair_alpha = g.img.getchannel("A")
    edge = hair_alpha.filter(ImageFilter.MaxFilter(5))
    rim = ImageChops.subtract(edge, hair_alpha)
    rim_layer = Image.new("RGBA", g.img.size, hex_rgb(lighten(color, 0.42)) + (255,))
    rim_layer.putalpha(rim)
    g.img.alpha_composite(rim_layer)

    g.arc(cx - 0.10 * r, cy - 0.60 * r, 0.52 * r, 0.40 * r, 205, 300,
          fill=hair_light, width=max(2, int(f.stroke * 1.1)))
    if style in ("long_straight", "straight_fringe", "bob", "bob_sidebangs",
                 "bowl", "bun", "ponytail", "pixie"):
        g.line([(cx - 0.42 * r, cy - 0.86 * r),
                (cx - 0.24 * r, curve_y(cx - 0.24 * r))],
               fill=hair_dark, width=max(2, int(f.stroke * 0.8)))

    f.img.alpha_composite(g.img)

    if style in ("messy", "spiky", "pixie"):
        for dx, dy in ((-0.55, -0.95), (0.10, -1.02), (0.62, -0.90)):
            x = cx + dx * r
            f.line([(x, cy + dy * r), (x + 0.06 * r, cy + (dy + 0.22) * r)],
                   fill=hair, width=max(2, int(f.stroke * 0.7)))


# ---------------------------------------------------------------------------
# face
# ---------------------------------------------------------------------------
def _brows(f, style, cx, cy, r, version=1):
    y = cy - 0.23 * r
    dx = 0.36 * r
    for side in (-1, 1):
        x = cx + side * dx
        if version >= 2 and style in ("skeptic", "worried"):
            if style == "skeptic":
                if side < 0:
                    f.line([(x - 0.20 * r, y - 0.11 * r),
                            (x + 0.18 * r, y - 0.01 * r)],
                           width=max(2, int(f.stroke * 1.12)))
                else:
                    f.line([(x - 0.18 * r, y + 0.03 * r),
                            (x + 0.20 * r, y + 0.11 * r)],
                           width=max(2, int(f.stroke * 1.12)))
            else:
                if side < 0:
                    f.line([(x - 0.18 * r, y + 0.08 * r),
                            (x + 0.20 * r, y - 0.02 * r)],
                           width=max(2, int(f.stroke * 1.05)))
                else:
                    f.line([(x - 0.20 * r, y - 0.06 * r),
                            (x + 0.18 * r, y + 0.05 * r)],
                           width=max(2, int(f.stroke * 1.05)))
        elif style == "raised":
            f.line([(x - 0.20 * r, y - 0.05 * r), (x + 0.20 * r, y - 0.02 * r)],
                   width=max(2, int(f.stroke * 1.1)))
        elif style == "angry":
            inner, outer = y + 0.07 * r, y - 0.06 * r
            if side < 0:
                f.line([(x + 0.22 * r, inner), (x - 0.18 * r, outer)],
                       width=max(2, int(f.stroke * 1.2)))
            else:
                f.line([(x - 0.22 * r, inner), (x + 0.18 * r, outer)],
                       width=max(2, int(f.stroke * 1.2)))
        elif style == "sad":
            inner, outer = y + 0.06 * r, y - 0.02 * r
            if side < 0:
                f.line([(x - 0.18 * r, inner), (x + 0.20 * r, outer)],
                       width=max(2, int(f.stroke * 1.1)))
            else:
                f.line([(x + 0.18 * r, inner), (x - 0.20 * r, outer)],
                       width=max(2, int(f.stroke * 1.1)))
        elif style == "worried":
            f.line([(x - 0.18 * r, y + 0.03 * r), (x + 0.18 * r, y - 0.01 * r)],
                   width=max(2, int(f.stroke * 1.05)))
        elif style == "skeptic":
            f.line([(x - 0.20 * r, y), (x + 0.18 * r, y - 0.04 * r)],
                   width=max(2, int(f.stroke * 1.05)))
        elif style == "tired":
            f.line([(x - 0.18 * r, y + 0.02 * r), (x + 0.18 * r, y)],
                   width=max(2, f.stroke))
        else:
            f.line([(x - 0.20 * r, y + 0.02 * r), (x + 0.20 * r, y)],
                   width=max(2, int(f.stroke * 1.05)))


def _eyes(f, style, cx, cy, r, gaze=(0.0, 0.0), blink=False, version=1,
          skin=None, expression="neutral"):
    dx, ry = 0.36 * r, (0.071 if version >= 2 else 0.062) * r
    lx, rx = cx - dx, cx + dx
    ey = cy + 0.02 * r
    lid = max(2, int(ry * f.unit * 0.30))
    gx = max(-0.35, min(0.35, gaze[0])) * ry
    gy = max(-0.35, min(0.35, gaze[1])) * ry
    if blink or style == "closed_line":
        f.arc(lx, ey, ry, ry * 0.8, 20, 160, width=f.stroke)
        f.arc(rx, ey, ry, ry * 0.8, 20, 160, width=f.stroke)
        return
    for x in (lx, rx):
        if version >= 2 and style == "teary":
            # Normal eye; the water crescent and drops are a separate overlay
            # drawn after accessories so they stay visible on skin.
            f.ellipse(x, ey, ry, ry, fill="#FFFFFF", width=lid)
            f.ellipse(x + gx, ey + gy + ry * 0.08, ry * 0.40, ry * 0.40,
                      fill=OUTLINE, outline=False)
            f.ellipse(x + gx - ry * 0.16, ey + gy - ry * 0.06,
                      ry * 0.10, ry * 0.10, fill="#FFFFFF", outline=False)
        elif version >= 2 and style == "half_lidded":
            f.ellipse(x, ey, ry, ry, fill="#FFFFFF", width=lid)
            f.ellipse(x + gx, ey + ry * 0.30, ry * 0.40, ry * 0.36,
                      fill=OUTLINE, outline=False)
            lid_skin = skin or "#E8C9A0"
            f.polygon([(x - ry * 1.04, ey - ry * 1.02),
                       (x + ry * 1.04, ey - ry * 1.02),
                       (x + ry * 1.02, ey - ry * 0.30),
                       (x, ey - ry * 0.22),
                       (x - ry * 1.02, ey - ry * 0.30)],
                      fill=lid_skin, outline=False)
            f.line([(x - ry * 1.0, ey - ry * 0.31),
                    (x, ey - ry * 0.23),
                    (x + ry * 1.0, ey - ry * 0.31)],
                   fill=OUTLINE, width=max(2, int(f.stroke * 1.1)))
        elif style == "ring":
            f.ellipse(x, ey, ry, ry, fill="#FFFFFF", width=lid)
            f.ellipse(x + gx, ey + gy, ry * 0.40, ry * 0.40, fill=OUTLINE,
                      outline=False)
        elif style == "teary":
            f.ellipse(x, ey, ry, ry, fill="#FFFFFF", width=lid)
            f.ellipse(x + gx, ey + gy + ry * 0.1, ry * 0.38, ry * 0.38,
                      fill=OUTLINE, outline=False)
            f.ellipse(x - ry * 0.35, ey - ry * 0.45, ry * 0.22, ry * 0.3,
                      fill="#BFE4F5", outline=False)
        elif style == "half_lidded":
            f.ellipse(x + gx, ey + ry * 0.24, ry * 0.52, ry * 0.40,
                      fill=OUTLINE, outline=False)
            f.line([(x - ry, ey - ry * 0.16), (x + ry, ey - ry * 0.16)],
                   width=f.stroke)
        elif style == "angry":
            s = 1 if x == lx else -1
            f.ellipse(x + gx, ey + ry * 0.28, ry * 0.60, ry * 0.48,
                      fill=OUTLINE, outline=False)
            f.line([(x - ry * 1.25 * s, ey - ry * 0.88),
                    (x + ry * 1.05 * s, ey - ry * 0.12)], width=f.stroke)
        elif style == "sad":
            s = -1 if x == lx else 1
            f.ellipse(x + gx, ey + ry * 0.25, ry * 0.55, ry * 0.55,
                      fill=OUTLINE, outline=False)
            f.line([(x - ry * 1.1 * s, ey - ry * 0.88),
                    (x + ry * 1.0 * s, ey - ry * 0.32)], width=f.stroke)
        else:
            f.ellipse(x + gx, ey + gy, ry, ry, fill=OUTLINE, outline=False)


def _tear_overlay(f, cx, cy, r):
    """Thin water crescent and 1-2 drops, drawn above accessories."""
    ey = cy + 0.02 * r
    ry = 0.071 * r
    for x, side in ((cx - 0.36 * r, -1), (cx + 0.36 * r, 1)):
        outer, inner = [], []
        for deg in range(25, 156, 13):
            a = math.radians(deg)
            outer.append((x + math.cos(a) * ry * 1.18,
                          ey + math.sin(a) * ry * 1.18))
            inner.append((x + math.cos(a) * ry * 0.88,
                          ey + math.sin(a) * ry * 0.88))
        f.polygon(outer + list(reversed(inner)), fill="#8FD4E8",
                  outline=False)
        f.ellipse(x + side * ry * 0.95, ey + ry * 1.55,
                  ry * 0.10, ry * 0.16, fill="#8FD4E8", outline=False)
        f.ellipse(x + side * ry * 1.05, ey + ry * 1.84,
                  ry * 0.055, ry * 0.09, fill="#8FD4E8", outline=False)


def _cry_flush(f, cx, cy, r):
    d = ImageDraw.Draw(f.img, "RGBA")
    for x in (cx - 0.36 * r, cx + 0.36 * r):
        box = f.px(x - 0.18 * r, cy - 0.02 * r,
                   x + 0.18 * r, cy + 0.20 * r)
        d.ellipse(box, fill=(226, 122, 132, 52))
    box = f.px(cx - 0.09 * r, cy + 0.10 * r,
               cx + 0.09 * r, cy + 0.32 * r)
    d.ellipse(box, fill=(226, 122, 132, 34))


def _closed_mouth(f, style, cx, cy, r):
    w, h = 0.30 * r, 0.12 * r
    stroke = f.stroke
    if style == "smile":
        f.arc(cx, cy - h * 0.3, w, h * 1.1, 15, 165, width=stroke)
    elif style == "smirk":
        f.line([(cx - w * 0.7, cy + h * 0.25),
                (cx + w * 0.55, cy - h * 0.28)], width=stroke)
    elif style == "frown":
        f.arc(cx, cy + h * 0.6, w * 0.9, h, 200, 340, width=stroke)
    elif style == "squiggle":
        pts = [(cx - w, cy)]
        for i in range(1, 5):
            pts.append((cx - w + (2 * w) * i / 4.0,
                        cy + (h * 0.55 if i % 2 else -h * 0.55)))
        f.line(pts, width=stroke)
    elif style == "open_o":
        f.ellipse(cx, cy + h * 0.1, w * 0.46, h * 0.85, fill="#4A2230",
                  width=max(2, int(stroke * 0.6)))
    else:
        f.line([(cx - w * 0.6, cy), (cx + w * 0.6, cy)], width=stroke)


def _open_mouth(f, style, cx, cy, r, level):
    level = max(1, min(3, int(level)))
    w = 0.30 * r
    h = (0.075 + 0.050 * level) * r
    stroke = max(2, int(f.stroke * 0.6))
    if style == "shout":
        w *= 1.15
        h *= 1.18
    if style in ("smile", "smirk"):
        cy = cy - 0.02 * r
    if style in ("frown", "cry", "tired"):
        cy = cy + 0.03 * r
    f.ellipse(cx, cy + h * 0.12, w * (0.52 + 0.09 * level),
              h * (0.55 + 0.10 * level), fill="#4A2230", width=stroke)
    f.ellipse(cx, cy + h * 0.52, w * (0.28 + 0.04 * level),
              h * (0.20 + 0.05 * level), fill="#C4586A", outline=False)
    if style in ("shout", "shock") and level >= 2:
        f.rect(cx - w * 0.34, cy - h * 0.28, cx + w * 0.34,
               cy - h * 0.10, fill="#F5EFE6", outline=False)
    if style == "smirk":
        f.line([(cx + w * 0.30, cy - h * 0.5), (cx + w * 0.48, cy - h * 0.1)],
               width=stroke)


def _accessories(f, look, cx, cy, r, body_top, body_w, head_only=False,
                 version=1, hide_card=False):
    acc = set(look.get("accessories") or ())
    if "cap" in acc and version >= 2 and look.get("hair_style") != "cap":
        # A baseball cap worn over an existing hairstyle. The dome and brim sit
        # above the brows, so the eyes and expression stay fully visible.
        cap = "#2C3A5A"
        cap_dark = "#1A2438"
        f.pie(cx, cy - 0.52 * r, 0.74 * r, 0.56 * r, 180, 360, fill=cap)
        f.rect(cx - 0.78 * r, cy - 0.58 * r, cx + 0.42 * r,
               cy - 0.44 * r, fill=cap, radius=0.055 * r)
        f.line([(cx - 0.72 * r, cy - 0.45 * r),
                (cx + 0.38 * r, cy - 0.45 * r)],
               fill=cap_dark, width=max(2, int(f.stroke * 0.8)))
        f.line([(cx, cy - 1.06 * r), (cx, cy - 0.54 * r)],
               fill=cap_dark, width=max(2, int(f.stroke * 0.7)))
        f.ellipse(cx, cy - 1.08 * r, 0.055 * r, 0.045 * r,
                  fill="#C9A227", outline=False)
    if "sunglasses" in acc:
        for x in (cx - 0.36 * r, cx + 0.36 * r):
            f.rect(x - 0.25 * r, cy - 0.11 * r, x + 0.25 * r, cy + 0.12 * r,
                   fill="#1E1424", radius=0.05 * r, outline=False)
        f.line([(cx - 0.12 * r, cy), (cx + 0.12 * r, cy)],
               width=max(2, f.stroke))
    if "round_glasses" in acc:
        for x in (cx - 0.36 * r, cx + 0.36 * r):
            f.ellipse(x, cy + 0.02 * r, 0.28 * r, 0.28 * r,
                      fill=None, width=max(2, f.stroke))
        f.line([(cx - 0.08 * r, cy), (cx + 0.08 * r, cy)],
               width=max(2, f.stroke))
    if "blush" in acc:
        for x in (cx - 0.52 * r, cx + 0.52 * r):
            f.ellipse(x, cy + 0.42 * r, 0.15 * r, 0.085 * r, fill="#E8838E",
                      outline=False)
    if "eyebags_tired" in acc and version >= 2:
        skin = look.get("skin") or "#E8C9A0"
        bag = shade(skin, 0.20)
        for x in (cx - 0.36 * r, cx + 0.36 * r):
            f.arc(x, cy + 0.12 * r, 0.17 * r, 0.060 * r, 20, 160,
                  fill=bag, width=max(2, int(f.stroke * 0.8)))
    if "eyebags_heavy" in acc and version >= 2:
        skin = look.get("skin") or "#E8C9A0"
        bag = shade(skin, 0.34)
        deep = shade(skin, 0.46)
        for x in (cx - 0.36 * r, cx + 0.36 * r):
            f.arc(x, cy + 0.14 * r, 0.20 * r, 0.075 * r, 20, 160,
                  fill=bag, width=max(3, int(f.stroke * 1.1)))
            f.arc(x, cy + 0.19 * r, 0.16 * r, 0.052 * r, 20, 160,
                  fill=deep, width=max(2, int(f.stroke * 0.9)))
    if "hair_clip" in acc:
        f.rect(cx + 0.62 * r, cy - 0.62 * r, cx + 0.92 * r, cy - 0.49 * r,
               fill="#E8C24A", radius=0.03 * r)
    if head_only:
        return
    # Everything below sits on the visible body, under the head's overlap, so
    # straps and collars never read as whiskers or a beard.
    neck_y = cy + r + 0.05
    if "wedding_dress" in acc and version >= 2:
        seam = "#D8D2C5"
        f.arc(cx, neck_y, 0.30 * r, 0.11 * r, 15, 165, fill=seam,
              width=max(2, int(f.stroke * 0.8)))
        f.arc(cx, neck_y + 0.56 * r, 0.27 * r, 0.09 * r, 20, 160, fill=seam,
              width=max(2, int(f.stroke * 0.7)))
    if "lanyard" in acc:
        card_top = neck_y + 0.38
        card_bottom = neck_y + (0.66 if version >= 2 and "badge_card" in acc
                                else 0.60)
        strap_x = 0.16 if version >= 2 and "badge_card" in acc else 0.10
        for side in (-1, 1):
            f.line([(cx + side * 0.24 * r, neck_y),
                    (cx + side * strap_x * r, card_top)],
                   width=max(2, f.stroke))
        if hide_card:
            pass
        elif version >= 2 and "badge_card" in acc:
            f.rect(cx - 0.20 * r, card_top, cx + 0.20 * r,
                   card_bottom, fill="#F7F2EA", radius=0.025 * r)
            f.rect(cx - 0.16 * r, card_top + 0.045,
                   cx - 0.07 * r, card_top + 0.135,
                   fill="#6E8FBF", radius=0.010 * r, outline=False)
            for y in (card_top + 0.070, card_top + 0.125):
                f.line([(cx - 0.045 * r, y), (cx + 0.155 * r, y)],
                       fill="#5E564C", width=max(1, int(f.stroke * 0.55)))
            f.line([(cx - 0.16 * r, card_top + 0.200),
                    (cx + 0.14 * r, card_top + 0.200)],
                   fill="#8A8070", width=max(1, int(f.stroke * 0.5)))
        else:
            f.rect(cx - 0.09 * r, card_top, cx + 0.09 * r,
                   card_bottom, fill="#EDEAE4", radius=0.02 * r)
            f.line([(cx - 0.05 * r, neck_y + 0.44),
                    (cx + 0.05 * r, neck_y + 0.44)],
                   width=max(1, int(f.stroke * 0.6)))
    if "hoodie_strings" in acc:
        for x in (cx - 0.12 * r, cx + 0.12 * r):
            f.line([(x, neck_y + 0.02), (x, neck_y + 0.32)],
                   width=max(2, f.stroke))
    shirt = look.get("shirt") or "#2E8B8B"
    # A v2 collar top sits at the head overlap, so it reads as tucked under the
    # chin instead of floating mid-chest. The private _polo_legacy flag is only
    # used by the preview sheet's before/after row.
    collar_top = (cy + r - 0.005) if version >= 2 else (neck_y + 0.01)
    if "suit_tie" in acc and version >= 2:
        f.polygon([(cx - 0.18 * r, collar_top), (cx + 0.18 * r, collar_top),
                   (cx, collar_top + 0.30 * r)], fill="#F7F5F0")
        lapel = shade(shirt, 0.35)
        for side in (-1, 1):
            f.polygon([(cx + side * 0.34 * r, collar_top),
                       (cx + side * 0.04 * r, collar_top + 0.24 * r),
                       (cx + side * 0.14 * r, collar_top + 0.54 * r),
                       (cx + side * 0.40 * r, collar_top + 0.10 * r)],
                      fill=lapel)
        f.polygon([(cx - 0.055 * r, collar_top + 0.08 * r),
                   (cx + 0.055 * r, collar_top + 0.08 * r),
                   (cx + 0.040 * r, collar_top + 0.48 * r),
                   (cx, collar_top + 0.60 * r),
                   (cx - 0.040 * r, collar_top + 0.48 * r)],
                  fill="#1E1424")
    elif "clerical_collar" in acc and version >= 2:
        tab_w, tab_h = 0.40 * r, 0.17 * r
        f.rect(cx - tab_w / 2, collar_top, cx + tab_w / 2,
               collar_top + tab_h, fill="#F7F5F0", radius=0.02 * r)
        shirt_line = collar_top + tab_h + 0.02 * r
        f.line([(cx - tab_w * 0.44, shirt_line),
                (cx + tab_w * 0.44, shirt_line)],
               fill="#F7F5F0", width=max(2, int(f.stroke * 0.8)))
        f.line([(cx, shirt_line), (cx, shirt_line + 0.12 * r)],
               width=max(2, int(f.stroke * 0.9)))
    elif "polo_collar" in acc and version >= 2:
        collar = shade(shirt, 0.34)
        if look.get("_polo_legacy"):
            for side in (-1, 1):
                f.polygon([(cx + side * 0.35 * r, neck_y + 0.01),
                           (cx + side * 0.03 * r, neck_y + 0.21),
                           (cx + side * 0.10 * r, neck_y + 0.30),
                           (cx + side * 0.28 * r, neck_y + 0.09)],
                          fill=collar)
            f.line([(cx - 0.35 * r, neck_y + 0.02),
                    (cx, neck_y + 0.23),
                    (cx + 0.35 * r, neck_y + 0.02)],
                   fill=shade(shirt, 0.22), width=max(2, int(f.stroke * 0.8)))
        else:
            for side in (-1, 1):
                f.polygon([(cx + side * 0.38 * r, collar_top),
                           (cx + side * 0.03 * r, collar_top + 0.24 * r),
                           (cx + side * 0.11 * r, collar_top + 0.36 * r),
                           (cx + side * 0.30 * r, collar_top + 0.12 * r)],
                          fill=collar)
            f.line([(cx - 0.38 * r, collar_top + 0.01),
                    (cx, collar_top + 0.26 * r),
                    (cx + 0.38 * r, collar_top + 0.01)],
                   fill=shade(shirt, 0.22), width=max(2, int(f.stroke * 0.8)))
    elif "collar" in acc:
        for side in (-1, 1):
            f.line([(cx + side * 0.26 * r, neck_y + 0.02),
                    (cx + side * 0.05 * r, neck_y + 0.20)],
                   fill=shade(shirt, 0.34),
                   width=max(2, int(f.stroke * 1.2)))
    if "pocket_seam" in acc and version >= 2:
        seam = shade(shirt, 0.28)
        box = f.px(cx + 0.18 * r, neck_y + 0.42,
                   cx + 0.48 * r, neck_y + 0.66)
        f.d.rounded_rectangle(box, radius=int(0.018 * f.unit),
                              outline=seam, width=max(2, int(f.stroke * 0.75)))
    if "ring_pendant" in acc and version >= 2:
        # A small gold ring on a thin chain, low on the chest. The chain starts
        # under the head overlap; the ring sits well below the face box so it
        # stays readable at phone size without ever touching the mouth.
        chain = "#C9C4CC"
        gold = "#C9A227"
        pendant_y = neck_y + 0.58 * r
        for side in (-1, 1):
            f.line([(cx + side * 0.22 * r, neck_y + 0.02),
                    (cx + side * 0.04 * r, pendant_y - 0.13 * r)],
                   fill=chain, width=max(2, int(f.stroke * 0.65)))
        box = f.px(cx - 0.135 * r, pendant_y - 0.135 * r,
                   cx + 0.135 * r, pendant_y + 0.135 * r)
        f.d.ellipse(box, outline=gold, width=max(2, int(f.stroke * 1.1)))
        f.ellipse(cx - 0.045 * r, pendant_y - 0.045 * r,
                  0.022 * r, 0.022 * r, fill="#F2D48A", outline=False)


# ---------------------------------------------------------------------------
# body
# ---------------------------------------------------------------------------
def _bean(f, cx, top, bottom, top_w, bottom_w, fill):
    h = bottom - top
    pts = [(cx - top_w, top + 0.16 * h),
           (cx - top_w * 0.98, top + 0.04 * h),
           (cx - top_w * 0.62, top),
           (cx + top_w * 0.62, top),
           (cx + top_w * 0.98, top + 0.04 * h),
           (cx + top_w, top + 0.16 * h),
           (cx + bottom_w, bottom - 0.10 * h),
           (cx + bottom_w * 0.82, bottom),
           (cx - bottom_w * 0.82, bottom),
           (cx - bottom_w, bottom - 0.10 * h)]
    f.polygon(pts, fill=fill, outline=True)


def _shadow(f, cx, top, bottom, width):
    d = ImageDraw.Draw(f.img, "RGBA")
    box = f.px(cx - width, top, cx + width, bottom)
    d.ellipse(box, fill=(18, 10, 24, 26))


# ---------------------------------------------------------------------------
# pose, hands and props
# ---------------------------------------------------------------------------
def _neckline(f, cx, cy, r, shirt):
    """A shallow shirt neckline on the visible body, below the head overlap."""
    neck_y = cy + r + 0.035
    f.arc(cx, neck_y, 0.22, 0.075, 15, 165,
          fill=shade(shirt, 0.30), width=max(2, int(f.stroke * 0.9)))


def _mitten(g, cx, cy, size, fill, open_hand=False, wrapping=False,
            version=1, flip=False):
    """Rounded mitten hand in sleeve colour, with a cuff and finger marks."""
    g.ellipse(cx, cy, size, size * 0.84, fill=fill)
    side = 1 if flip else -1
    g.ellipse(cx + side * size * 0.96, cy - size * 0.18,
              size * 0.34, size * 0.30, fill=fill, outline=False)
    if version >= 2:
        g.arc(cx, cy + size * 0.02, size * 0.94, size * 0.80, 95, 255,
              fill=shade(fill, 0.24), width=max(2, int(g.stroke * 0.9)))
    cuff = shade(fill, 0.30)
    g.line([(cx + side * size * 0.92, cy - size * 0.55),
            (cx + side * size * 0.62, cy + size * 0.55)],
           fill=cuff, width=max(2, int(g.stroke * 0.9)))
    if open_hand:
        g.line([(cx + size * 0.15, cy - size * 0.42),
                (cx + size * 0.72, cy - size * 0.58)],
               width=max(2, int(g.stroke * 0.8)))
        g.line([(cx + size * 0.18, cy - size * 0.08),
                (cx + size * 0.80, cy - size * 0.08)],
               width=max(2, int(g.stroke * 0.8)))
    if wrapping:
        for i in (-1, 1):
            g.line([(cx + i * size * 0.34, cy - size * 0.18),
                    (cx + i * size * 0.30, cy + size * 0.46)],
                   width=max(2, int(g.stroke * 0.75)))


def _prayer_hands(g, cx, cy, size, fill):
    """Two palms pressed together, fingers up, thumbs inward."""
    for side in (-1, 1):
        px = cx + side * size * 0.42
        g.ellipse(px, cy, size * 0.58, size * 1.00, fill=fill)
        g.ellipse(px - side * size * 0.40, cy + size * 0.18,
                  size * 0.26, size * 0.40, fill=fill)
        for i in range(3):
            fx = px + (i - 1) * size * 0.26
            g.line([(fx, cy - size * 0.90),
                    (fx - side * size * 0.10, cy - size * 0.30)],
                   fill=shade(fill, 0.28),
                   width=max(2, int(g.stroke * 0.7)))
        g.arc(px, cy + size * 0.06, size * 0.54, size * 0.92, 20, 160,
              fill=shade(fill, 0.18), width=max(2, int(g.stroke * 0.6)))


def _grip_hand(g, cx, cy, size, fill, thumb_right=False):
    """A rounded palm gripping a prop, with short finger lines."""
    g.ellipse(cx, cy, size * 0.80, size * 0.96, fill=fill)
    for i in range(3):
        x0 = cx + (i - 1) * size * 0.50
        y0 = cy - size * 0.82
        x1 = x0 + (size * 0.08 if thumb_right else -size * 0.08)
        g.line([(x0, y0), (x1, cy - size * 0.26)],
               fill=shade(fill, 0.26),
               width=max(2, int(g.stroke * 0.7)))
    tx = cx + (size * 0.64 if thumb_right else -size * 0.64)
    g.ellipse(tx, cy + size * 0.16, size * 0.30, size * 0.42, fill=fill)
    g.arc(cx, cy + size * 0.06, size * 0.76, size * 0.90, 20, 160,
          fill=shade(fill, 0.18), width=max(2, int(g.stroke * 0.6)))


def _sleeve(f, x0, y0, x1, y1, fill, width, version=1):
    """A tapered sleeve from a shoulder to a hand anchor."""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    w0 = width * 0.60
    w1 = width * 0.38
    pts = [(x0 + nx * w0, y0 + ny * w0),
           (x1 + nx * w1, y1 + ny * w1),
           (x1 - nx * w1, y1 - ny * w1),
           (x0 - nx * w0, y0 - ny * w0)]
    f.polygon(pts, fill=fill, outline=True)
    if version >= 2:
        f.line([(x0 + nx * w0 * 0.58, y0 + ny * w0 * 0.58),
                (x1 + nx * w1 * 0.58, y1 + ny * w1 * 0.58)],
               fill=shade(fill, 0.24), width=max(2, int(f.stroke * 0.7)))


def hand_geometry(cx, body_top, body_bottom):
    return {
        "hold_front": (cx, body_top + 0.66),
        "hold_side": (cx + 0.52, body_top + 0.65),
        "point": (cx + 0.64, body_top + 0.40),
        "raise": (cx + 0.50, body_top - 0.18),
        "on_table": (cx, body_bottom - 0.10),
        "hands_clasped": (cx, body_top + 0.52),
    }


def _draw_hands(g, look, hand_pose, anchor, cx, body_top, body_bottom,
                hand_scale=1.0, version=1):
    shirt = look.get("shirt") or "#2E8B8B"
    hand = look.get("skin") or shade(shirt, 0.12)
    size = 0.095 * hand_scale
    ax, ay = anchor
    if hand_pose == "hold_front":
        for side, thumb_right in ((-1, True), (1, False)):
            _grip_hand(g, cx + side * 0.15 * hand_scale,
                       ay + 0.18 * hand_scale, size * 1.18, hand,
                       thumb_right=thumb_right)
    elif hand_pose == "on_table":
        for side in (-1, 1):
            _mitten(g, cx + side * 0.20, ay, size, hand, wrapping=True,
                    version=version)
    elif hand_pose == "hold_side":
        _mitten(g, ax, ay + 0.08 * hand_scale, size, hand, wrapping=True,
                version=version)
    elif hand_pose == "point":
        _mitten(g, ax, ay, size, hand, open_hand=True, version=version)
        g.line([(ax + size * 0.72, ay - size * 0.06),
                (ax + size * 1.55, ay - size * 0.20)],
               width=max(2, int(g.stroke * 0.85)))
    elif hand_pose == "raise":
        _mitten(g, ax, ay, size, hand, open_hand=True, version=version)
    elif hand_pose == "hands_clasped":
        _prayer_hands(g, cx, ay, size * 1.08, hand)


def _draw_arms(f, look, hand_pose, anchor, cx, body_top, version=1):
    if hand_pose not in ("hold_side", "point", "raise"):
        return
    shirt = look.get("shirt") or "#2E8B8B"
    shoulder = (cx + 0.30, body_top + 0.22)
    if hand_pose == "raise":
        shoulder = (cx + 0.28, body_top + 0.18)
    _sleeve(f, shoulder[0], shoulder[1], anchor[0], anchor[1], shirt, 0.16,
             version=version)


def draw_back(look, head_px=648.0):
    """Back-of-head silhouette from the same hairstyle vocabulary.

    No face, shoulders in the shirt colour, one dark hair mass plus the real
    back silhouette (side locks, pigtails, ponytail, bun, spikes). Used for an
    over-the-shoulder listener. Returns (sprite, head_centre, meta) with
    `face_box` empty and `back_box` set for QC.
    """
    version = design_version_of(look)
    ss = 1.0 if head_px >= 300 else SUPERSAMPLE
    unit = head_px * ss
    width_u, height_u = 1.70, 2.10
    cx, cy = 0.85, 0.60
    f = Frame(width_u * unit, height_u * unit, unit)
    r = 0.5

    skin = look.get("skin") or "#E8C9A0"
    torso_color = body_shirt(look, version)
    hair = look.get("hair_color") or "#1E1424"
    style = look.get("hair_style")
    if style not in HAIR_STYLES:
        style = default_hair(look) if version >= 2 else "bowl"

    body_top = cy + 0.35 * r
    body_bottom = body_top + 1.12
    body_w = 0.92
    _shadow(f, cx + 0.05, body_top - 0.05, body_bottom + 0.30, 0.52)
    if version >= 2 and "bridal_veil" in (look.get("accessories") or ()):
        _veil_back(f, cx, cy, r, body_bottom)
    _hair_back(f, style, hair, cx, cy, r)
    dome_scale = 1.02 if style != "undercut" else 0.92
    f.ellipse(cx, cy - 0.06 * r, 1.04 * r * dome_scale,
              1.00 * r, fill=shade(hair, 0.05))
    if style == "bun":
        f.ellipse(cx, cy - 1.02 * r, 0.32 * r, 0.30 * r,
                  fill=shade(hair, 0.02))
    if style in ("spiky", "messy"):
        for dx, dy in ((-0.62, -0.86), (-0.08, -1.00), (0.48, -0.90),
                        (0.82, -0.58)):
            f.polygon([(cx + dx * r, cy + dy * r),
                       (cx + (dx + 0.16) * r, cy + (dy - 0.24) * r),
                       (cx + (dx + 0.30) * r, cy + (dy + 0.04) * r)],
                      fill=shade(hair, 0.02))
    f.arc(cx - 0.12 * r, cy - 0.42 * r, 0.50 * r, 0.42 * r, 200, 300,
          fill=lighten(hair, 0.30), width=max(2, int(f.stroke * 1.0)))
    # thin rim light so the back silhouette reads against a dark venue
    f.arc(cx, cy - 0.08 * r, 1.02 * r, 0.98 * r, 205, 335,
          fill=lighten(hair, 0.52), width=max(2, int(f.stroke * 0.9)))
    _bean(f, cx, body_top, body_bottom, body_w * 0.52, body_w * 0.36,
          torso_color)
    _neckline(f, cx, cy, r, torso_color)
    # a soft seam so the back of the shirt reads as cloth, not a flat bean
    f.line([(cx - body_w * 0.30, body_top + 0.24),
            (cx - body_w * 0.16, body_bottom - 0.10)],
           fill=shade(torso_color, 0.24), width=max(2, int(f.stroke * 0.9)))

    box = f.img.getbbox()
    if box:
        full = f.img.crop(box)
    else:
        full = f.img
    small = full.resize((max(1, int(full.width / ss)),
                         max(1, int(full.height / ss))),
                        Image.Resampling.LANCZOS)
    scale = 1.0 / ss
    ox, oy = (box[0], box[1]) if box else (0, 0)
    head_center = ((cx * unit - ox) * scale, (cy * unit - oy) * scale)
    back_box = (0.0, 0.0, float(small.width), float(small.height))
    meta = {"hands": None, "prop_anchor": None, "face_box": None,
            "back_box": back_box, "head_center": head_center,
            "head_px": head_px}
    return small, head_center, meta


def draw_pov_hands(look, size, prop_box=None):
    """Viewer hands from the bottom corners, holding a foreground prop.

    Drawn at delivery resolution and composited after the prop so the fingertips
    wrap the front, matching the body -> prop -> hand order used elsewhere.
    """
    width, height = size
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    shirt = look.get("shirt") or "#2E8B8B"
    hand = look.get("skin") or shade(shirt, 0.10)
    cuff = shade(shirt, 0.30)
    stroke = max(3, int(width * 0.004))
    if prop_box is None:
        prop_box = (width * 0.32, height * 0.68,
                    width * 0.68, height * 0.90)
    px0, py0, px1, py1 = prop_box

    def arm(x0, y0, x1, y1, w0, w1):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        pts = [(x0 + nx * w0, y0 + ny * w0),
               (x1 + nx * w1, y1 + ny * w1),
               (x1 - nx * w1, y1 - ny * w1),
               (x0 - nx * w0, y0 - ny * w0)]
        d.polygon(pts, fill=shirt, outline=OUTLINE)
        d.line([(x0 + nx * w0 * 0.60, y0 + ny * w0 * 0.60),
                (x1 + nx * w1 * 0.60, y1 + ny * w1 * 0.60)],
               fill=shade(shirt, 0.24), width=max(2, int(stroke * 0.8)))

    arm(-width * 0.02, height * 1.00,
        px0 + (px1 - px0) * 0.12, py1 - (py1 - py0) * 0.10,
        width * 0.16, width * 0.050)
    arm(width * 1.02, height * 1.00,
        px1 - (px1 - px0) * 0.12, py1 - (py1 - py0) * 0.10,
        width * 0.16, width * 0.050)

    reach = (px1 - px0) * 0.12
    knuckle_w = max(24, int(width * 0.045))
    knuckle_h = max(30, int(width * 0.060))
    for cx, sign in ((px0 + reach, 1), (px1 - reach, -1)):
        d.ellipse([cx - knuckle_w, py1 - knuckle_h,
                   cx + knuckle_w, py1 + knuckle_h],
                  fill=hand, outline=OUTLINE, width=stroke)
        d.ellipse([cx - sign * knuckle_w * 1.45 - knuckle_w * 0.55,
                   py1 - knuckle_h * 0.45,
                   cx - sign * knuckle_w * 1.45 + knuckle_w * 0.55,
                   py1 + knuckle_h * 0.55],
                  fill=hand, outline=OUTLINE, width=stroke)
        d.line([(cx, py1 - knuckle_h * 0.55),
                (cx, py1 + knuckle_h * 0.55)], fill=cuff,
               width=max(2, int(stroke * 0.8)))
    return img


def _chair(f, cx, body_bottom, body_w):
    wood = "#6A4A34"
    # Side posts and a back bar sit outside the body silhouette so the chair
    # reads even when the bean covers the middle.
    for side in (-1, 1):
        x0 = cx + side * body_w * 0.70
        x1 = cx + side * body_w * 0.56
        f.rect(min(x0, x1), body_bottom - 0.74,
               max(x0, x1), body_bottom + 0.06, fill=wood, radius=0.03)
    f.rect(cx - body_w * 0.70, body_bottom - 0.74,
           cx + body_w * 0.70, body_bottom - 0.64, fill=shade(wood, 0.16))
    f.rect(cx - body_w * 0.64, body_bottom - 0.12,
           cx + body_w * 0.64, body_bottom + 0.04, fill=wood, radius=0.03)


def _legs_stand(f, cx, top, bottom, skin):
    for x in (cx - 0.135, cx + 0.135):
        f.rect(x - 0.055, top, x + 0.055, bottom,
               fill=shade(skin, 0.10), radius=0.025)


def _legs_walk(f, cx, top, bottom, skin, phase):
    swing = math.sin(phase * 2 * math.pi) * 0.075
    for x, stride, lift in ((cx - 0.135, swing, 0.0),
                            (cx + 0.135, -swing, 0.035)):
        hip = (x, top)
        foot = (x + stride, bottom - lift)
        f.line([hip, foot], fill=shade(skin, 0.10),
               width=max(3, int(0.105 * f.unit)))
        f.ellipse(foot[0], foot[1], 0.055, 0.030, fill=shade(skin, 0.10))


def _legs_sit(f, cx, top, bottom, skin):
    for side in (-1, 1):
        hip = (cx + side * 0.135, top)
        knee = (cx + side * 0.34, top + 0.20)
        foot = (cx + side * 0.38, bottom + 0.03)
        f.line([hip, knee], fill=shade(skin, 0.10),
               width=max(3, int(0.105 * f.unit)))
        f.line([knee, foot], fill=shade(skin, 0.10),
               width=max(3, int(0.105 * f.unit)))
        f.ellipse(foot[0], foot[1], 0.055, 0.030, fill=shade(skin, 0.10))


def _ropes(f, cx, body_top, body_bottom, body_w):
    rope = "#B98A4A"
    for i, y in enumerate((body_top + 0.34, body_top + 0.66, body_top + 0.98)):
        f.line([(cx - body_w * 0.56, y + 0.03),
                (cx - body_w * 0.20, y - 0.01),
                (cx + body_w * 0.20, y + 0.02),
                (cx + body_w * 0.56, y - 0.02)],
               fill=rope, width=max(3, int(f.stroke * 1.3)))
    f.ellipse(cx, body_top + 0.66, 0.085, 0.060, fill=rope)


def draw(look, expression="neutral", mouth_open=False, blink=False,
         head_px=648.0, head_only=False, mouth_level=None, gaze=(0.0, 0.0),
         tilt=0.0, pose="stand", hand_pose="none", walk_phase=0.0,
         torso_only=False, hand_scale=1.0):
    """Render one character pose. `head_px` is the head diameter in scene px.

    Returns (sprite, head_centre, meta). meta holds a separate hands overlay,
    the prop anchor, and the face box for QC. `torso_only` is used by a prop
    ECU: body and hands, no head or face.
    """
    version = design_version_of(look)
    eyes, brow, mouth, talk, extras = EXPRESSIONS.get(
        expression, EXPRESSIONS["neutral"])
    if mouth_level is None:
        mouth_level = 2 if mouth_open else 0
    if mouth_level and mouth == "line":
        talk = "line"
    if mouth_level and talk == "line":
        talk = "smile" if expression == "happy" else "nervous"

    if pose not in POSES:
        pose = "stand"
    if hand_pose not in HAND_POSES:
        hand_pose = "none"

    # The scene is already rendered at 1.5x, so only small heads need an extra
    # supersample pass; big ones would otherwise cost gigabytes of sprite cache.
    ss = 1.0 if head_px >= 300 else SUPERSAMPLE
    unit = head_px * ss
    if head_only:
        width_u, height_u = 1.24, 1.22
        cx, cy = 0.62, 0.60
    else:
        width_u, height_u = 1.55, 2.32
        cx, cy = 0.775, 0.62
    f = Frame(width_u * unit, height_u * unit, unit)
    r = 0.5

    skin = look.get("skin") or "#E8C9A0"
    torso_color = body_shirt(look, version)
    body_look = dict(look)
    body_look["shirt"] = torso_color
    hair = look.get("hair_color") or "#1E1424"
    style = look.get("hair_style")
    if style not in HAIR_STYLES:
        style = default_hair(look) if version >= 2 else "bowl"

    bob = 0.0
    if pose == "walk":
        bob = 0.012 * math.sin(walk_phase * 2 * math.pi)
    cy += bob
    body_top = cy + 0.35 * r
    body_bottom = body_top + 1.12
    body_w = 0.92

    hands_frame = None
    if not head_only and hand_pose != "none":
        hands_frame = Frame(f.img.width, f.img.height, unit)

    if not head_only:
        _shadow(f, cx + 0.05, body_top - 0.05, body_bottom + 0.30, 0.52)
        if version >= 2 and "bridal_veil" in (look.get("accessories") or ()):
            _veil_back(f, cx, cy, r, body_bottom)
        if pose == "sit" and not look.get("_skip_chair"):
            _chair(f, cx, body_bottom, body_w)
        _hair_back(f, style, hair, cx, cy, r)
        legs_top = body_bottom - 0.06
        legs_bottom = 2.12
        if pose == "sit":
            _legs_sit(f, cx, legs_top, body_bottom, skin)
        elif pose == "walk":
            _legs_walk(f, cx, legs_top, legs_bottom, skin, walk_phase)
        else:
            _legs_stand(f, cx, legs_top, legs_bottom, skin)
        _bean(f, cx, body_top, body_bottom, body_w * 0.52, body_w * 0.36,
              torso_color)
        _neckline(f, cx, cy, r, torso_color)
        if pose == "tied":
            _ropes(f, cx, body_top, body_bottom, body_w)
        if hand_pose != "none":
            anchor = hand_geometry(cx, body_top, body_bottom)[hand_pose]
            _draw_arms(f, body_look, hand_pose, anchor, cx, body_top,
                       version=version)

    if not torso_only:
        f.ellipse(cx, cy, r, r, fill=skin)
        _hair_cap(f, style, hair, cx, cy, r)
        _brows(f, brow, cx, cy, r, version)
        _eyes(f, eyes, cx, cy, r, gaze, blink, version=version, skin=skin,
              expression=expression)
        mouth_y = cy + 0.30 * r
        if mouth_level:
            _open_mouth(f, talk, cx, mouth_y, r, mouth_level)
        else:
            _closed_mouth(f, mouth, cx, mouth_y, r)
        if "blush" in extras:
            for x in (cx - 0.52 * r, cx + 0.52 * r):
                f.ellipse(x, cy + 0.42 * r, 0.15 * r, 0.085 * r, fill="#E8838E",
                          outline=False)
        hide_card = version >= 2 and hand_pose == "hold_front"
        _accessories(f, body_look, cx, cy, r, body_top, body_w,
                     head_only=head_only, version=version,
                     hide_card=hide_card)
        if version >= 2 and eyes == "teary" and expression == "crying":
            _tear_overlay(f, cx, cy, r)
    elif not head_only:
        torso_look = dict(body_look)
        torso_look["accessories"] = [
            a for a in (look.get("accessories") or ())
            if a in ("lanyard", "badge_card", "hoodie_strings", "collar",
                     "polo_collar", "pocket_seam", "clerical_collar",
                     "suit_tie", "wedding_dress", "ring_pendant")]
        _accessories(f, torso_look, cx, cy, r, body_top, body_w,
                     head_only=False, version=version,
                     hide_card=version >= 2 and hand_pose == "hold_front")

    prop_anchor = None
    if hands_frame is not None:
        anchors = hand_geometry(cx, body_top, body_bottom)
        anchor = anchors[hand_pose]
        if hand_pose == "on_table":
            prop_anchor = (cx, anchor[1] - 0.08)
        else:
            prop_anchor = anchor
        _draw_hands(hands_frame, body_look, hand_pose, anchor, cx, body_top,
                    body_bottom, hand_scale=hand_scale, version=version)
    if hand_pose == "hands_clasped" and hands_frame is not None:
        # No prop is expected in a praying pose, so bake the hands into the
        # body sprite. A separate overlay would never be pasted without a prop.
        f.img.alpha_composite(hands_frame.img)
        hands_frame = None

    box = f.img.getbbox()
    if hands_frame is not None:
        hbox = hands_frame.img.getbbox()
        if box is None:
            box = hbox
        elif hbox is not None:
            box = (min(box[0], hbox[0]), min(box[1], hbox[1]),
                   max(box[2], hbox[2]), max(box[3], hbox[3]))
    if box:
        full = f.img.crop(box)
        hands_full = (hands_frame.img.crop(box)
                      if hands_frame is not None else None)
    else:
        full = f.img
        hands_full = hands_frame.img if hands_frame is not None else None

    small = full.resize(
        (max(1, int(full.width / ss)), max(1, int(full.height / ss))),
        Image.Resampling.LANCZOS)
    hands_small = None
    if hands_full is not None:
        hands_small = hands_full.resize(
            (max(1, int(hands_full.width / ss)),
             max(1, int(hands_full.height / ss))),
            Image.Resampling.LANCZOS)

    scale = 1.0 / ss
    ox, oy = (box[0], box[1]) if box else (0, 0)
    head_center = ((cx * unit - ox) * scale, (cy * unit - oy) * scale)
    anchor_small = None
    if prop_anchor is not None:
        anchor_small = ((prop_anchor[0] * unit - ox) * scale,
                        (prop_anchor[1] * unit - oy) * scale)
    face_box = (head_center[0] - head_px / 2.0,
                head_center[1] - head_px / 2.0,
                head_center[0] + head_px / 2.0,
                head_center[1] + head_px / 2.0)
    meta = {"hands": hands_small, "prop_anchor": anchor_small,
            "face_box": face_box, "head_center": head_center,
            "head_px": head_px}

    if abs(tilt) > 0.2:
        small = small.rotate(-tilt, resample=Image.Resampling.BICUBIC,
                             expand=True)
        if hands_small is not None:
            hands_small = hands_small.rotate(
                -tilt, resample=Image.Resampling.BICUBIC, expand=True)
            meta["hands"] = hands_small
        head_center = (small.width / 2.0, small.height * 0.30)
        meta["head_center"] = head_center
        meta["prop_anchor"] = None
        radius = head_px / 2.0
        meta["face_box"] = (head_center[0] - radius, head_center[1] - radius,
                            head_center[0] + radius, head_center[1] + radius)
    return small, head_center, meta
