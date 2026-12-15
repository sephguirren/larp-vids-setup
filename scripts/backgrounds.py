"""Procedural venues as three parallax layers, with light and depth.

    layers(spec, mood, size) -> {"far": RGB, "mid": RGBA, "fg": RGBA}

The far layer is the wall/sky and anything fixed to it, plus the venue's light
pool and darker corners. The mid layer is furniture. The foreground layer is a
table edge, counter or plant that fills the bottom of the frame, so a shot never
shows bare floor. The renderer moves far at 40% of camera, mid at 100%, and
foreground at 130%.
"""

import math
import os
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import story_schema as schema

LAYOUTS = schema.LAYOUTS
MOODS = schema.MOODS
SCENE_W, SCENE_H = schema.SCENE_W, schema.SCENE_H

FONT_CANDIDATES = (
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-ExtraBold.ttf"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-Bold.ttf"),
    "arialbd.ttf", "segoeuib.ttf", "arial.ttf", "segoeui.ttf",
)
_FONTS = {}
_LAYERS = {}
_BASE = {}
_FRONT = {}
_FRONT_VIG = {}
CACHE_LIMIT = 1


def _evict_layers():
    """Bound the per-process venue cache; four full plates is too much RAM."""
    while len(_LAYERS) > CACHE_LIMIT:
        old = next(iter(_LAYERS))
        _LAYERS.pop(old, None)
        _BASE.pop(old, None)
        _FRONT.pop(old, None)
        _FRONT_VIG.pop(old, None)

BASE_PALETTE = {
    "interior_wall": ("#4A3C4E", "#2E2434", "#1E1624", "#C06A4A"),
    "interior_window": ("#3E4256", "#262634", "#1A1A28", "#E08A4A"),
    "storefront": ("#4E3A2C", "#32241A", "#22180F", "#E0A046"),
    "street": ("#262C40", "#181C2C", "#0E1020", "#4E8AD9"),
    "outdoor_open": ("#2E4038", "#1E2A24", "#141C18", "#6AA06A"),
    "vehicle_interior": ("#3A3444", "#24202C", "#16121C", "#C08A5A"),
    "dark_room": ("#1C1A24", "#121018", "#0A0810", "#A03A4A"),
}

MOOD_MIX = {
    "day": ((255, 228, 196), 0.16, 1.0, 1.10),
    "hapon": ((255, 150, 70), 0.24, 1.02, 0.98),
    "gabi": ((22, 34, 74), 0.34, 0.90, 0.72),
    "tension": ((70, 14, 30), 0.30, 0.82, 0.62),
    "blackout": ((6, 5, 12), 0.76, 0.55, 0.30),
    "red": ((130, 18, 30), 0.44, 0.82, 0.72),
    "pov_lamp": ((44, 38, 50), 0.32, 0.80, 0.74),
    "flashback": ((150, 148, 150), 0.60, 0.35, 1.02),
}

MOOD_ACCENT = {
    "day": "#E8A85A", "hapon": "#E07A3A", "gabi": "#5A9AE0",
    "tension": "#D0405A", "blackout": "#2A2030", "red": "#E03A3A",
    "pov_lamp": "#F2D48A", "flashback": "#9A9AA0",
}


def font(size):
    size = max(8, int(size))
    if size in _FONTS:
        return _FONTS[size]
    chosen = None
    for name in FONT_CANDIDATES:
        try:
            chosen = ImageFont.truetype(name, size)
            break
        except (OSError, ValueError):
            continue
    if chosen is None:
        chosen = ImageFont.load_default()
    _FONTS[size] = chosen
    return chosen


def hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def dark(color, amount=0.2):
    return mix(hex_rgb(color), (0, 0, 0), amount)


def hex_of(rgb):
    return "#%02X%02X%02X" % rgb


class Scene:
    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.img = Image.new("RGB", (width, height), (0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def rect(self, x0, y0, x1, y1, fill, outline=None, width=0):
        self.d.rectangle([int(x0 * self.w), int(y0 * self.h),
                          int(x1 * self.w), int(y1 * self.h)],
                         fill=fill, outline=outline, width=width)

    def ellipse(self, cx, cy, rx, ry, fill, outline=None, width=0):
        self.d.ellipse([int((cx - rx) * self.w), int((cy - ry) * self.h),
                        int((cx + rx) * self.w), int((cy + ry) * self.h)],
                       fill=fill, outline=outline, width=width)

    def polygon(self, points, fill):
        self.d.polygon([(int(x * self.w), int(y * self.h)) for x, y in points],
                       fill=fill)

    def line(self, points, fill, width=4):
        self.d.line([(int(x * self.w), int(y * self.h)) for x, y in points],
                    fill=fill, width=width)

    def text(self, x, y, label, color, size_px, anchor="mm"):
        self.d.text((int(x * self.w), int(y * self.h)), label,
                    font=font(size_px), fill=color, anchor=anchor)


class Layer:
    """RGBA drawing helper for the mid and foreground layers."""

    def __init__(self, size):
        self.w, self.h = size
        self.img = Image.new("RGBA", size, (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def rect(self, x0, y0, x1, y1, fill, outline=None, width=0, radius=0):
        box = [int(x0 * self.w), int(y0 * self.h),
               int(x1 * self.w), int(y1 * self.h)]
        if radius:
            self.d.rounded_rectangle(box, radius=int(radius * self.w),
                                     fill=fill, outline=outline, width=width)
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=width)

    def ellipse(self, cx, cy, rx, ry, fill, outline=None, width=0):
        self.d.ellipse([int((cx - rx) * self.w), int((cy - ry) * self.h),
                        int((cx + rx) * self.w), int((cy + ry) * self.h)],
                       fill=fill, outline=outline, width=width)

    def polygon(self, points, fill, outline=None, width=0):
        pts = [(int(x * self.w), int(y * self.h)) for x, y in points]
        self.d.polygon(pts, fill=fill, outline=outline, width=width)

    def line(self, points, fill, width=4):
        self.d.line([(int(x * self.w), int(y * self.h)) for x, y in points],
                    fill=fill, width=width)


def _palette(spec, mood):
    layout = spec.get("layout") or "interior_wall"
    built = bool(spec.get("built") and spec.get("palette"))
    if built:
        colors = spec["palette"]
        wall = colors.get("wall")
        floor = colors.get("floor")
        ceiling = colors.get("ceiling")
        accent = colors.get("accent")
        # A day/gabi variant already carries its own light level; only stack a
        # different mood on top of it. Matching mood is not applied twice.
        if mood == spec.get("variant"):
            tint, strength, sat, value = (255, 255, 255), 0.0, 1.0, 1.0
        else:
            tint, strength, sat, value = MOOD_MIX.get(mood, MOOD_MIX["day"])
    else:
        wall, floor, ceiling, accent = BASE_PALETTE.get(
            layout, BASE_PALETTE["interior_wall"])
        tint, strength, sat, value = MOOD_MIX.get(mood, MOOD_MIX["day"])
    out = {}
    for key, color in (("wall", wall), ("floor", floor),
                       ("ceiling", ceiling), ("accent", accent)):
        rgb = mix(hex_rgb(color), tint, strength)
        rgb = tuple(max(0, min(255, int(c * value))) for c in rgb)
        if mood == "flashback":
            luma = int(0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2])
            rgb = (luma, luma, luma)
        out[key] = hex_of(rgb)
    out["accent"] = MOOD_ACCENT.get(mood, out["accent"])
    out["outline"] = "#141018"
    return out


def _cover_image(path, size):
    """Crop-to-cover, never stretch. The image is only used when the owner
    supplies it in assets/venues/."""
    src = Image.open(path).convert("RGB")
    tw, th = size
    sw, sh = src.size
    if not sw or not sh:
        return Image.new("RGB", size, (12, 9, 18))
    scale = max(tw / float(sw), th / float(sh))
    nw, nh = max(tw, int(round(sw * scale))), max(th, int(round(sh * scale)))
    src = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - tw) // 2, (nh - th) // 2
    return src.crop((left, top, left + tw, top + th))


def _tint_image(img, mood):
    tint, strength, sat, value = MOOD_MIX.get(mood, MOOD_MIX["day"])
    if strength > 0:
        overlay = Image.new("RGB", img.size, tint)
        img.paste(Image.blend(img, overlay, min(0.42, strength * 0.72)), (0, 0))
    if sat != 1.0:
        img.paste(ImageEnhance.Color(img).enhance(sat), (0, 0))
    if value != 1.0:
        img.paste(ImageEnhance.Brightness(img).enhance(value), (0, 0))
    if mood == "flashback":
        img.paste(img.convert("L").convert("RGB"), (0, 0))
    return img


def _light_pool(img, source, color, strength=0.55, radius=0.75):
    import numpy as np

    w, h = img.size
    sw = 120
    sh = max(2, int(sw * h / w))
    ys, xs = np.mgrid[0:sh, 0:sw]
    nx = xs / float(sw - 1)
    ny = ys / float(sh - 1)
    dist = np.sqrt((nx - source[0]) ** 2 + (ny - source[1]) ** 2 * 1.2)
    alpha = np.clip(1.0 - dist / radius, 0.0, 1.0) ** 1.7
    glow = Image.new("RGB", (sw, sh), color)
    mask = Image.fromarray((alpha * 255 * strength).astype("uint8"))
    mask = mask.resize(img.size, Image.Resampling.BILINEAR)
    img.paste(glow.resize(img.size, Image.Resampling.BILINEAR), (0, 0), mask)


def _corners(img, mood):
    import numpy as np

    w, h = img.size
    sw = 96
    sh = max(2, int(sw * h / w))
    ys, xs = np.mgrid[0:sh, 0:sw]
    nx = xs / float(sw - 1) * 2.0 - 1.0
    ny = ys / float(sh - 1) * 2.0 - 1.0
    radius = np.sqrt(nx * nx * 0.78 + ny * ny)
    darkness = np.clip((radius - 0.42) / 0.9, 0.0, 1.0) ** 1.5
    amount = 0.45 if mood in ("gabi", "tension") else 0.22
    if mood == "blackout":
        amount = 0.80
    elif mood in ("red", "pov_lamp"):
        amount = 0.58
    elif mood == "flashback":
        amount = 0.28
    mask = Image.fromarray((darkness * 255 * amount).astype("uint8"))
    mask = mask.resize(img.size, Image.Resampling.BILINEAR)
    img.paste(Image.new("RGB", img.size, (6, 4, 10)), (0, 0), mask)


def _wall_and_floor(s, palette, layout, floor_y=0.68):
    s.rect(0, 0, 1, 1, palette["floor"])
    s.rect(0, 0, 1, floor_y, palette["wall"])
    s.rect(0, 0, 1, 0.05, dark(palette["ceiling"], 0.12))
    s.rect(0, floor_y - 0.010, 1, floor_y + 0.004,
           dark(palette["wall"], 0.42))
    if layout == "street":
        s.rect(0, 0, 1, 0.28, dark(palette["ceiling"], 0.08))
        s.rect(0, 0.56, 1, 1.0, dark(palette["floor"], 0.12))
        for i in range(9):
            x = 0.03 + i * 0.115
            s.rect(x, 0.86, x + 0.05, 0.878, "#C9C2B2")
    elif layout == "outdoor_open":
        s.rect(0, 0, 1, 0.54, dark(palette["wall"], 0.05))
        s.rect(0, 0.54, 1, 1.0, dark(palette["floor"], 0.18))
    elif layout == "vehicle_interior":
        s.rect(0, 0, 1, 1, dark(palette["floor"], 0.18))
        s.rect(0, 0.70, 1, 1.0, dark(palette["floor"], 0.34))
    elif layout == "dark_room":
        s.rect(0, 0, 1, 1, dark(palette["floor"], 0.30))
    elif layout == "storefront":
        s.rect(0, 0.60, 1, 0.70, dark(palette["wall"], 0.30))


def _wall_detail(s, spec, palette, layout):
    """A few dark, calm shapes only: wall seams, a window/door is drawn as an
    element. No random signs or posters — those appear only when the story asks.
    """
    w, h = s.w, s.h
    wall = palette["wall"]
    accent = palette["accent"]
    stroke = max(3, int(w * 0.0035))
    s.rect(0, 0.13, 1, 0.136, dark(wall, 0.18))
    if layout in ("street",):
        # a dark skyline with tiny bokeh lights, no floating rectangles
        for i in range(4):
            bx = 0.06 + i * 0.26
            s.rect(bx, 0.20, bx + 0.20, 0.52, dark(wall, 0.10))
            for row in range(3):
                for col in range(4):
                    if (i + row * 2 + col) % 3:
                        continue
                    s.ellipse(bx + 0.04 + col * 0.045,
                              0.25 + row * 0.08, 0.008, 0.011,
                              "#C9A45A")
        for i, (bx, by, br, col) in enumerate((
                (0.12, 0.16, 0.014, "#E8C05A"),
                (0.46, 0.13, 0.010, "#D98A6A"),
                (0.72, 0.17, 0.012, "#8AB8E0"))):
            s.ellipse(bx, by, br, br, col)
        s.line([(0.86, 0.0), (0.86, 0.30)], dark(wall, 0.4), stroke)
        s.ellipse(0.86, 0.315, 0.028, 0.018, "#F2D48A")
    elif layout == "outdoor_open" and spec.get("house", True):
        # a house at night with lit windows and a fence
        house_w, house_h = 0.46, 0.34
        hx, hy = 0.5, 0.52
        s.rect(hx - house_w / 2, hy - house_h, hx + house_w / 2, hy,
               dark(wall, 0.16))
        s.polygon([(hx - house_w * 0.58, hy - house_h),
                   (hx + house_w * 0.58, hy - house_h),
                   (hx, hy - house_h - 0.12)], dark(wall, 0.34))
        for side in (-1, 1):
            for row in (0.22, 0.54):
                wx0 = hx + side * 0.08
                wx1 = hx + side * 0.18
                y0 = hy - house_h + row * house_h
                y1 = hy - house_h + (row + 0.16) * house_h
                s.rect(min(wx0, wx1), y0, max(wx0, wx1), y1, "#E8B45A",
                       dark(wall, 0.48), stroke)
        s.rect(hx - 0.045, hy - 0.18, hx + 0.045, hy, dark(wall, 0.30))
        for i in range(9):
            x = i / 8.0
            s.rect(x - 0.008, 0.62, x + 0.008, 0.70, dark(wall, 0.44))
        s.line([(0.0, 0.635), (1.0, 0.635)], dark(wall, 0.44), stroke)
        s.line([(0.0, 0.675), (1.0, 0.675)], dark(wall, 0.44), stroke)
    elif layout == "dark_room":
        s.rect(0, 0, 1, 0.05, dark(palette["ceiling"], 0.30))



def color_of(palette):
    return palette.get("accent") or "#4E8AD9"


def _element_far(s, spec, palette, variant=None):
    kind = spec["kind"]
    ex = 0.5 + spec["x"]
    ey = min(0.66, max(0.20, 0.42 + spec["y"] * 0.55))
    ew, eh = spec["w"], spec["h"]
    color = spec["color"]
    accent = palette["accent"]
    stroke = max(3, int(s.w * 0.004))
    if kind == "window":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#2A3A5A", dark(palette["wall"], 0.6), stroke)
        s.line([(ex, ey - eh / 2), (ex, ey + eh / 2)],
               dark(palette["wall"], 0.6), stroke)
        s.line([(ex - ew / 2, ey), (ex + ew / 2, ey)],
               dark(palette["wall"], 0.6), stroke)
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey - eh / 2 + eh * 0.35,
               "#3E567E")
    elif kind == "arch_window":
        frame = dark(palette["wall"], 0.55)
        day = variant == "day"
        glass = "#E8C05A" if day else "#22304A"
        x0, x1 = ex - ew / 2, ex + ew / 2
        y0, y1 = ey - eh / 2, ey + eh / 2
        rad = ew / 2
        ry = rad * s.w / s.h
        s.rect(x0, y0 + ry, x1, y1, glass, frame, stroke)
        s.ellipse(ex, y0 + ry, rad, ry, glass, frame, stroke)
        s.line([(ex, y0 + ry), (ex, y1)], frame, max(2, stroke // 2))
        s.line([(x0, y0 + eh * 0.58), (x1, y0 + eh * 0.58)], frame,
               max(2, stroke // 2))
        if not day:
            s.ellipse(ex, y1 - eh * 0.08, ew * 0.10, eh * 0.04, "#F2D48A")
    elif kind == "cross":
        col = "#C9A24A"
        width = max(3, int(s.w * 0.003))
        s.rect(ex - ew * 0.10, ey - eh * 0.50, ex + ew * 0.10,
               ey + eh * 0.50, col, dark(col, 0.45), width)
        s.rect(ex - ew * 0.50, ey - eh * 0.12, ex + ew * 0.50,
               ey + eh * 0.04, col, dark(col, 0.45), width)
    elif kind == "framed_cross":
        s.rect(ex - ew * 0.55, ey - eh * 0.55, ex + ew * 0.55,
               ey + eh * 0.55, dark(palette["wall"], 0.10),
               dark(palette["wall"], 0.55), stroke)
        col = "#C9A24A"
        width = max(2, stroke // 2)
        s.rect(ex - ew * 0.08, ey - eh * 0.34, ex + ew * 0.08,
               ey + eh * 0.34, col, dark(col, 0.45), width)
        s.rect(ex - ew * 0.32, ey - eh * 0.10, ex + ew * 0.32,
               ey + eh * 0.02, col, dark(col, 0.45), width)
    elif kind == "altar":
        wood = hex_of(dark(palette["wall"], 0.28))
        cloth = "#E8DCC4"
        s.rect(ex - ew / 2, ey - eh * 0.10, ex + ew / 2, ey + eh * 0.60,
               wood, dark(wood, 0.45), stroke)
        s.rect(ex - ew * 0.44, ey - eh * 0.10, ex + ew * 0.44,
               ey + eh * 0.04, cloth, dark(cloth, 0.45), max(2, stroke // 2))
        s.rect(ex - ew * 0.40, ey + eh * 0.08, ex + ew * 0.40,
               ey + eh * 0.14, dark(wood, 0.35))
        for side in (-1, 1):
            x = ex + side * ew * 0.36
            s.rect(x - ew * 0.03, ey + eh * 0.10, x + ew * 0.03,
                   ey + eh * 0.52, "#F2D48A")
    elif kind == "aisle_runner":
        top = ey - eh * 0.5
        bottom = ey + eh * 0.5
        s.polygon([(ex - ew * 0.22, top), (ex + ew * 0.22, top),
                   (ex + ew * 0.70, bottom), (ex - ew * 0.70, bottom)],
                  "#8E2A34")
        s.polygon([(ex - ew * 0.16, top), (ex + ew * 0.16, top),
                   (ex + ew * 0.52, bottom), (ex - ew * 0.52, bottom)],
                  "#A83A46")
    elif kind == "poster":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2, color,
               dark(color, 0.5), stroke)
        s.rect(ex - ew * 0.36, ey - eh * 0.3, ex + ew * 0.36, ey + eh * 0.1,
               dark(color, 0.35))
    elif kind == "clock":
        s.ellipse(ex, ey, ew * 0.5, ew * 0.5, "#EDEAE4", dark(color, 0.4),
                  stroke)
        s.line([(ex, ey), (ex, ey - ew * 0.32)], dark(color, 0.6), stroke)
        s.line([(ex, ey), (ex + ew * 0.2, ey + ew * 0.12)],
               dark(color, 0.6), stroke)
    elif kind == "facade":
        s.rect(ex - ew / 2, 0.18, ex + ew / 2, 0.72,
               dark(palette["wall"], 0.2))
        for row in range(3):
            for col in range(3):
                wx = ex - ew * 0.33 + col * ew * 0.33
                wy = 0.24 + row * 0.15
                s.rect(wx - ew * 0.07, wy, wx + ew * 0.07, wy + 0.08,
                       "#3D4A66")
    elif kind == "horizon":
        s.rect(0, 0.50, 1, 0.53, dark(palette["accent"], 0.45))
    elif kind == "sky_orb":
        s.ellipse(ex, 0.20, 0.075, 0.035, "#F2D48A")
    elif kind in ("tree", "bush"):
        s.rect(ex - ew * 0.06, 0.56, ex + ew * 0.06, 0.80,
               dark(palette["floor"], 0.45))
        s.ellipse(ex, 0.48, ew * 0.52, eh * 0.52,
                  dark(palette["wall"], 0.42))
        s.ellipse(ex, 0.41, ew * 0.40, eh * 0.40,
                  dark(palette["wall"], 0.30))
    elif kind == "banderitas":
        s.line([(0.0, 0.08), (0.35, 0.13), (0.7, 0.08), (1.0, 0.12)],
               "#8A8A94", stroke)
        for i in range(7):
            x = 0.06 + i * 0.14
            y = 0.10 + (0.02 if i % 2 else 0)
            s.polygon([(x - 0.03, y), (x + 0.03, y), (x, y + 0.05)],
                      "#D9B44A" if i % 2 else "#B33A3A")
    elif kind == "pipe":
        s.rect(ex - ew * 0.06, 0.0, ex + ew * 0.06, 1.0,
               dark(palette["wall"], 0.5))
    elif kind == "lamp_cone":
        s.polygon([(ex, 0.03), (ex + ew * 0.55, 0.66),
                   (ex - ew * 0.55, 0.66)], dark(accent, 0.10))
    elif kind == "wires":
        for i in range(3):
            y0 = 0.05 + i * 0.032
            s.line([(0.0, y0), (0.25, y0 + 0.020), (0.5, y0 + 0.030),
                    (0.75, y0 + 0.012), (1.0, y0 + 0.036)],
                   dark(palette["wall"], 0.52), max(2, int(stroke * 0.7)))
        for i in range(4):
            s.ellipse(0.16 + i * 0.22, 0.115 + (0.012 if i % 2 else 0),
                      0.008, 0.008, "#F2D48A")
    elif kind == "blackboard":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#26382F", dark(palette["wall"], 0.62), stroke)
        s.rect(ex - ew * 0.44, ey - eh * 0.36, ex + ew * 0.44,
               ey + eh * 0.36, "#2F453A")
        for i in range(3):
            y = ey - eh * 0.20 + i * eh * 0.20
            s.line([(ex - ew * 0.34, y), (ex + ew * (0.10 - i * 0.08), y)],
                   "#D8E0D4", max(2, int(stroke * 0.55)))
    elif kind == "cross_sign":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#E8E4DA", dark(palette["wall"], 0.5), stroke)
        s.rect(ex - ew * 0.12, ey - eh * 0.34, ex + ew * 0.12, ey + eh * 0.34,
               "#B33A3A")
        s.rect(ex - ew * 0.34, ey - eh * 0.12, ex + ew * 0.34, ey + eh * 0.12,
               "#B33A3A")
    elif kind == "ceiling_light":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#E8E4D8", "#141018", stroke)
        s.ellipse(ex, ey, ew * 0.55, eh * 0.55, "#F2D48A")
        s.ellipse(ex - ew * 0.34, ey, ew * 0.16, eh * 0.18, "#FFF0C0")
        s.ellipse(ex + ew * 0.34, ey, ew * 0.16, eh * 0.18, "#FFF0C0")
    elif kind == "icon_sign":
        s.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#22304A", "#141018", stroke)
        s.rect(ex - ew * 0.44, ey - eh * 0.38, ex + ew * 0.44,
               ey + eh * 0.38, "#2A3A58", "#4A5A78",
               max(2, stroke // 2))
        s.polygon([(ex - ew * 0.30, ey + eh * 0.02),
                   (ex + ew * 0.26, ey - eh * 0.20),
                   (ex + ew * 0.30, ey - eh * 0.06),
                   (ex + ew * 0.02, ey + eh * 0.08),
                   (ex - ew * 0.26, ey + eh * 0.20)],
                  "#D8E0EA")
        s.ellipse(ex + ew * 0.28, ey + eh * 0.20, ew * 0.018, ew * 0.018,
                  "#D9B44A")
    elif kind == "platform_line":
        s.rect(0.0, 0.800, 1.0, 0.826, "#D9B44A")
        for i in range(17):
            s.rect(i / 17.0, 0.838, i / 17.0 + 0.040, 0.852, "#C9A227")
    elif kind == "court_lines":
        s.rect(0.04, 0.70, 0.96, 0.715, "#C9C2B2")
        s.ellipse(0.5, 0.82, 0.14, 0.055, None, "#C9C2B2",
                  max(2, int(stroke * 0.9)))
        s.line([(0.5, 0.715), (0.5, 0.98)], "#C9C2B2",
               max(2, int(stroke * 0.9)))
    elif kind == "path":
        # A light park path, not a building or fence.
        s.polygon([(0.34, 1.0), (0.46, 0.66), (0.54, 0.66), (0.70, 1.0)],
                  dark(palette["floor"], 0.06))
        for i in range(4):
            y = 0.70 + i * 0.075
            s.line([(0.44 + i * 0.012, y), (0.50 + i * 0.012, y)],
                   "#C9C2B2", max(2, int(stroke * 0.5)))


def _element_mid(spec, palette, size, layout=None, variant=None):
    layer = Layer(size)
    kind = spec["kind"]
    ex = 0.5 + spec["x"]
    ey = min(0.68, max(0.28, 0.44 + spec["y"] * 0.55))
    ew, eh = spec["w"], spec["h"]
    color = spec["color"]
    accent = palette["accent"]
    stroke = max(3, int(size[0] * 0.004))
    d = layer
    if kind in ("shelf", "cabinet"):
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               dark(palette["wall"], 0.16), dark(palette["wall"], 0.55), stroke)
        for i in (0.33, 0.66):
            y = ey - eh / 2 + eh * i
            d.line([(ex - ew / 2, y), (ex + ew / 2, y)],
                   dark(palette["wall"], 0.55), stroke)
        for i in range(3):
            bx = ex - ew / 2 + ew * (0.18 + i * 0.28)
            d.rect(bx - ew * 0.07, ey - eh / 2 + eh * 0.08,
                   bx + ew * 0.07, ey - eh / 2 + eh * 0.26, color)
    elif kind == "pawn_shelf":
        # Shelves of pawned items, drawn as icons only: rings, watches, phones.
        wood = hex_of(dark(palette["wall"], 0.20))
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               wood, dark(wood, 0.55), stroke)
        for row, y in enumerate((ey - eh * 0.18, ey + eh * 0.22)):
            d.line([(ex - ew / 2, y), (ex + ew / 2, y)],
                   dark(wood, 0.55), max(2, stroke // 2))
            for col in range(3):
                cx = ex - ew * 0.30 + col * ew * 0.30
                if (row + col) % 3 == 0:
                    # ring icon
                    d.ellipse(cx, y - eh * 0.08, ew * 0.055, eh * 0.06,
                              None, "#C9A227", max(2, stroke // 2))
                elif (row + col) % 3 == 1:
                    # watch icon
                    d.rect(cx - ew * 0.055, y - eh * 0.15,
                           cx + ew * 0.055, y - eh * 0.03,
                           "#D8D4CC", "#8A8070", max(2, stroke // 3))
                    d.line([(cx, y - eh * 0.15), (cx, y - eh * 0.23)],
                           "#8A8070", max(2, stroke // 3))
                else:
                    # phone icon
                    d.rect(cx - ew * 0.035, y - eh * 0.16,
                           cx + ew * 0.035, y - eh * 0.02,
                           "#22202A", "#141018", max(2, stroke // 3))
                    d.rect(cx - ew * 0.025, y - eh * 0.13,
                           cx + ew * 0.025, y - eh * 0.06,
                           "#6A9AB8")
    elif kind == "glass_door":
        d.rect(ex - ew / 2, ey, ex + ew / 2, 0.98,
               "#1A2438", "#0E1420", stroke)
        d.rect(ex - ew * 0.44, ey + 0.04, ex + ew * 0.44, 0.94,
               "#2A3A58", "#4A5A78", max(2, stroke // 2))
        d.line([(ex - ew * 0.34, 0.92), (ex + ew * 0.06, ey + 0.12)],
               "#8AA0C0", max(2, stroke // 2))
        d.line([(ex - ew * 0.12, 0.94), (ex + ew * 0.30, ey + 0.16)],
               "#6A82A8", max(2, stroke // 3))
        d.ellipse(ex + ew * 0.34, ey + (0.98 - ey) * 0.52, ew * 0.035,
                  ew * 0.035, accent)
    elif kind == "door":
        d.rect(ex - ew / 2, ey, ex + ew / 2, 1.0,
               dark(palette["wall"], 0.30), dark(palette["wall"], 0.62), stroke)
        d.rect(ex - ew * 0.34, ey + 0.05, ex + ew * 0.34, 0.94,
               dark(palette["wall"], 0.24))
        d.ellipse(ex + ew * 0.32, ey + (1.0 - ey) * 0.5, ew * 0.04, ew * 0.04,
                  accent)
    elif kind == "curtain":
        for side in (-1, 1):
            x = ex + side * ew * 0.42
            d.rect(x - ew * 0.09, ey - eh / 2, x + ew * 0.09, ey + eh / 2,
                   color)
            d.line([(x - ew * 0.04, ey - eh / 2), (x - ew * 0.04, ey + eh / 2)],
                   dark(color, 0.35), max(2, stroke - 1))
    elif kind in ("table", "counter", "bench"):
        top = ey if kind != "bench" else 0.64
        d.rect(ex - ew / 2, top, ex + ew / 2, top + eh * 0.16,
               color, dark(color, 0.5), stroke)
        d.rect(ex - ew / 2, top + eh * 0.16, ex - ew * 0.42,
               top + eh * 0.72, dark(color, 0.35))
        d.rect(ex + ew * 0.42, top + eh * 0.16, ex + ew / 2,
               top + eh * 0.72, dark(color, 0.35))
    elif kind == "pew":
        wood = hex_of(mix(dark(palette["wall"], 0.10), (44, 30, 22), 0.62))
        wood_dark = dark(wood, 0.38)
        back_y = ey - eh * 0.55
        d.rect(ex - ew / 2, back_y, ex + ew / 2, back_y + eh * 0.22,
               wood, wood_dark, stroke)
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh * 0.18,
               wood, wood_dark, stroke)
        for side in (-1, 1):
            x = ex + side * ew * 0.42
            d.rect(x - ew * 0.035, ey + eh * 0.18, x + ew * 0.035,
                   ey + eh * 0.62, wood_dark)
        d.line([(ex - ew / 2, back_y + eh * 0.10),
                (ex + ew / 2, back_y + eh * 0.10)],
               dark(accent, 0.35), max(2, stroke // 3))
    elif kind in ("chair", "stool"):
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh * 0.14, color)
        d.rect(ex - ew * 0.42, ey + eh * 0.14, ex - ew * 0.34,
               ey + eh * 0.62, dark(color, 0.4))
        d.rect(ex + ew * 0.34, ey + eh * 0.14, ex + ew * 0.42,
               ey + eh * 0.62, dark(color, 0.4))
    elif kind == "lamp":
        if layout in ("street", "outdoor_open"):
            ground = 0.92
            top = max(0.28, ey - eh * 1.1)
            d.rect(ex - ew * 0.035, top, ex + ew * 0.035, ground,
                   dark(palette["wall"], 0.55))
            d.line([(ex, top), (ex + ew * 0.42, top)],
                   dark(palette["wall"], 0.55), stroke)
            d.ellipse(ex + ew * 0.42, top + eh * 0.08, ew * 0.08,
                      ew * 0.08, "#F2D48A")
        else:
            d.line([(ex, 0.0), (ex, ey - eh * 0.4)],
                   dark(palette["wall"], 0.6), stroke)
            d.polygon([(ex - ew * 0.42, ey + eh * 0.5),
                       (ex + ew * 0.42, ey + eh * 0.5),
                       (ex + ew * 0.2, ey - eh * 0.4),
                       (ex - ew * 0.2, ey - eh * 0.4)], accent)
    elif kind == "street_lamp":
        ground = 0.92
        top = max(0.28, ey - eh * 1.1)
        d.rect(ex - ew * 0.035, top, ex + ew * 0.035, ground,
               dark(palette["wall"], 0.55))
        d.line([(ex, top), (ex + ew * 0.42, top)],
               dark(palette["wall"], 0.55), stroke)
        d.ellipse(ex + ew * 0.42, top + eh * 0.08, ew * 0.08, ew * 0.08,
                  "#F2D48A")
    elif kind in ("bed", "sofa"):
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh, color,
               dark(color, 0.5), stroke)
        d.rect(ex - ew * 0.42, ey + eh * 0.05, ex - ew * 0.02,
               ey + eh * 0.4, "#EDEAE4")
        d.rect(ex + ew * 0.04, ey + eh * 0.05, ex + ew * 0.42,
               ey + eh * 0.34, dark(color, 0.12))
    elif kind == "signboard":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               dark(accent, 0.22), "#1E1424", stroke)
        label = (spec.get("text") or "").strip()
        if label:
            label = " ".join(label.split()[:5]).upper()
            size_px = int(eh * size[1] * 0.34)
            while size_px > 12:
                fnt = font(size_px)
                if d.d.textlength(label, font=fnt) <= ew * size[0] * 0.86:
                    break
                size_px -= 2
            d.d.text((int(ex * size[0]), int(ey * size[1])), label,
                     font=font(size_px), fill="#F5EFE6", anchor="mm")
    elif kind == "awning":
        d.polygon([(ex - ew / 2, ey), (ex + ew / 2, ey),
                   (ex + ew * 0.36, ey + eh), (ex - ew * 0.36, ey + eh)],
                  accent)
        for i in range(4):
            x = ex - ew / 2 + ew * (i / 4 + 0.125)
            d.line([(x, ey), (x, ey + eh)], dark(accent, 0.35), stroke)
    elif kind in ("crate", "sari_sari"):
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2, color,
               dark(color, 0.5), stroke)
        d.line([(ex - ew / 2, ey), (ex + ew / 2, ey)],
               dark(color, 0.45), stroke)
    elif kind == "pole":
        d.rect(ex - ew * 0.06, 0.0, ex + ew * 0.06, 0.90,
               dark(palette["wall"], 0.42))
        d.line([(ex - ew * 0.5, 0.12), (ex + ew * 0.5, 0.12)],
               dark(palette["wall"], 0.42), stroke)
    elif kind == "fence":
        d.line([(0, 0.60), (1, 0.60)], dark(palette["wall"], 0.4), stroke * 2)
        for i in range(10):
            x = i / 9.0
            d.line([(x, 0.60), (x, 0.68)], dark(palette["wall"], 0.4), stroke)
    elif kind == "window_strip":
        d.rect(0.04, 0.10, 0.96, 0.34, "#22304A", "#141018", stroke)
        for i in range(3):
            d.rect(0.08 + i * 0.3, 0.13, 0.28 + i * 0.3, 0.31,
                   "#4A6A9A" if i % 2 else "#3A4E72")
        if variant == "gabi" and layout == "vehicle_interior":
            # Passing street lights smear across the taxi windshield at night.
            for x0, width, alpha in ((0.10, 0.10, 40), (0.42, 0.07, 30),
                                     (0.70, 0.12, 36)):
                d.polygon([(x0, 0.10), (x0 + width, 0.10),
                           (x0 + width + 0.18, 0.34),
                           (x0 + 0.18, 0.34)],
                          fill=(242, 212, 138, alpha))
            d.line([(0.15, 0.12), (0.36, 0.33)],
                   fill=(255, 245, 220, 70), width=max(2, stroke // 2))
            d.line([(0.58, 0.12), (0.76, 0.30)],
                   fill=(255, 245, 220, 55), width=max(2, stroke // 3))
    elif kind in ("seat", "rearview"):
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh, color,
               dark(color, 0.5), stroke)
    elif kind == "headrest":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               dark(color, 0.18), dark(color, 0.55), stroke)
    elif kind == "charm":
        d.line([(ex, 0.02), (ex, 0.10)], "#C9A227", stroke)
        d.ellipse(ex, 0.115, 0.02, 0.012, "#C9A227")
    elif kind == "handrail":
        d.line([(0, 0.30), (1, 0.30)], dark(color, 0.4), stroke * 2)
    elif kind == "hanging_bulb":
        d.line([(ex, 0.0), (ex, ey)], dark(palette["wall"], 0.5), stroke)
        d.ellipse(ex, ey + 0.02, 0.02, 0.02, "#F2D48A")
    elif kind == "jacket_hook":
        navy = "#2C3A5A"
        d.line([(ex, 0.08), (ex, ey - eh * 0.18)],
               dark(palette["wall"], 0.62), stroke)
        d.line([(ex - ew * 0.28, ey - eh * 0.18),
                (ex + ew * 0.28, ey - eh * 0.18)],
               dark(palette["wall"], 0.62), stroke)
        d.line([(ex - ew * 0.22, ey - eh * 0.18),
                (ex, ey - eh * 0.02), (ex + ew * 0.22, ey - eh * 0.18)],
               dark(palette["wall"], 0.55), stroke)
        d.rect(ex - ew * 0.44, ey, ex + ew * 0.44,
               ey + eh * 1.45, navy, "#141018", stroke)
        d.rect(ex - ew * 0.24, ey, ex + ew * 0.24, ey + eh * 0.10,
               "#22304A", "#141018", stroke)
        d.rect(ex - ew * 0.24, ey + eh * 0.08,
               ex - ew * 0.04, ey + eh * 0.30,
               "#2A3852", "#141018", max(2, stroke // 2))
        d.rect(ex + ew * 0.04, ey + eh * 0.08,
               ex + ew * 0.24, ey + eh * 0.30,
               "#2A3852", "#141018", max(2, stroke // 2))
        d.line([(ex, ey + eh * 0.22), (ex, ey + eh * 1.30)],
               "#C9C4CC", max(2, stroke))
        for i in range(5):
            y = ey + eh * (0.30 + i * 0.16)
            d.line([(ex - ew * 0.04, y), (ex + ew * 0.04, y)],
                   "#8A98B8", max(1, stroke // 2))
        d.rect(ex - ew * 0.38, ey + eh * 0.40,
               ex - ew * 0.16, ey + eh * 0.62,
               None, "#9AA8C4", max(2, stroke))
        d.ellipse(ex + ew * 0.20, ey + eh * 0.22,
                  ew * 0.035, ew * 0.035, "#D8D4CC")
    elif kind == "luggage_cart":
        d.line([(ex - ew * 0.34, ey), (ex - ew * 0.34, ey + eh * 0.62)],
               "#8A9296", max(2, stroke))
        d.line([(ex - ew * 0.34, ey), (ex + ew * 0.30, ey)],
               "#8A9296", max(2, stroke))
        d.rect(ex - ew * 0.30, ey + eh * 0.18,
               ex + ew * 0.32, ey + eh * 0.62,
               "#6A7276", "#141018", stroke)
        d.rect(ex - ew * 0.24, ey + eh * 0.08,
               ex - ew * 0.02, ey + eh * 0.34,
               "#3A6EA8", "#141018", max(2, stroke // 2))
        d.rect(ex + ew * 0.02, ey + eh * 0.04,
               ex + ew * 0.24, ey + eh * 0.34,
               "#B33A3A", "#141018", max(2, stroke // 2))
        for offset in (-0.22, 0.24):
            d.ellipse(ex + offset * ew, ey + eh * 0.70,
                      ew * 0.055, ew * 0.055, "#141018", "#141018",
                      max(2, stroke // 2))
    elif kind == "taxi":
        body_top = ey
        body_bottom = ey + eh * 0.72
        d.rect(ex - ew / 2, body_top, ex + ew / 2, body_bottom, color,
               dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.40, body_top + eh * 0.10,
               ex + ew * 0.38, body_top + eh * 0.38,
               "#22304A", dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.08, body_top - eh * 0.10,
               ex + ew * 0.08, body_top + eh * 0.04,
               "#D9B44A", "#141018", max(2, stroke // 2))
        for side in (-1, 1):
            checker = side * ew * 0.32
            d.rect(ex + checker - ew * 0.04, body_top + eh * 0.16,
                   ex + checker + ew * 0.04, body_top + eh * 0.24,
                   "#EDEAE4")
        for offset in (-0.34, 0.34):
            d.ellipse(ex + offset * ew, body_bottom, ew * 0.12, eh * 0.12,
                      "#141018", "#141018", max(2, stroke // 2))
        d.ellipse(ex - ew * 0.44, body_top + eh * 0.40, ew * 0.035,
                  ew * 0.035, "#F2D48A")
    elif kind == "tricycle":
        body_top = ey
        body_bottom = ey + eh * 0.72
        d.rect(ex - ew / 2, body_top, ex + ew / 2, body_bottom, color,
               dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.46, body_top + eh * 0.10, ex + ew * 0.10,
               body_top + eh * 0.36, "#2A3A52", dark(color, 0.55), stroke)
        d.polygon([(ex - ew * 0.40, body_top),
                   (ex + ew * 0.18, body_top),
                   (ex + ew * 0.06, ey - eh * 0.20),
                   (ex - ew * 0.30, ey - eh * 0.20)],
                  dark(accent, 0.18), dark(color, 0.55), stroke)
        for offset in (-0.34, 0.34):
            d.ellipse(ex + offset * ew, body_bottom, ew * 0.13, eh * 0.13,
                      "#141018", "#141018", max(2, stroke // 2))
        d.rect(ex + ew * 0.20, body_top + eh * 0.06, ex + ew * 0.44,
               body_top + eh * 0.36, dark(color, 0.22), dark(color, 0.55),
               stroke)
    elif kind == "hoop":
        d.rect(ex - ew * 0.06, ey - eh * 0.30, ex + ew * 0.06, 0.92,
               dark(palette["wall"], 0.50), dark(palette["wall"], 0.70),
               stroke)
        d.rect(ex - ew * 0.36, ey - eh * 0.62, ex + ew * 0.36, ey,
               "#D8D2C5", dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.16, ey - eh * 0.46, ex + ew * 0.16,
               ey - eh * 0.14, "#B8C0C4", dark(color, 0.55),
               max(2, stroke // 2))
        d.ellipse(ex, ey + eh * 0.10, ew * 0.18, ew * 0.045, "#D9772E",
                  "#8A3A22", max(2, stroke))
        for side in (-1, 1):
            d.line([(ex + side * ew * 0.09, ey + eh * 0.16),
                    (ex + side * ew * 0.04, ey + eh * 0.34)],
                   "#E8E2D6", max(1, stroke // 2))
    elif kind == "stove":
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh, color,
               dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.40, ey + eh * 0.20, ex + ew * 0.40,
               ey + eh * 0.48, "#2A2430")
        for side in (-1, 1):
            d.ellipse(ex + side * ew * 0.22, ey + eh * 0.34,
                      ew * 0.11, ew * 0.05, "#C4583A")
        d.rect(ex - ew * 0.36, ey + eh * 0.62, ex + ew * 0.36,
               ey + eh * 0.84, dark(color, 0.30))
    elif kind == "pots":
        d.line([(ex - ew / 2, ey - eh * 0.30), (ex + ew / 2, ey - eh * 0.30)],
               dark(palette["wall"], 0.55), stroke)
        for i, (dx, s_) in enumerate(((-0.28, 0.16), (0.0, 0.20), (0.28, 0.14))):
            bx = ex + dx * ew
            d.line([(bx, ey - eh * 0.30), (bx, ey - eh * 0.08)],
                   dark(palette["wall"], 0.55), max(2, stroke // 2))
            d.ellipse(bx, ey, ew * s_, eh * 0.30, color,
                      dark(color, 0.55), stroke)
    elif kind == "fridge":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#B8C0C4", dark(palette["wall"], 0.55), stroke)
        d.rect(ex - ew * 0.44, ey - eh * 0.40, ex + ew * 0.44,
               ey + eh * 0.44, "#C9D2D6")
        d.line([(ex - ew * 0.20, ey - eh * 0.44), (ex - ew * 0.20, ey + eh * 0.44)],
               "#8A9296", max(2, stroke // 2))
        for y in (ey - eh * 0.16, ey + eh * 0.10):
            d.rect(ex + ew * 0.30, y, ex + ew * 0.38, y + eh * 0.10, "#7A8286")
    elif kind == "monitor":
        d.rect(ex - ew / 2, ey - eh * 0.55, ex + ew / 2, ey + eh * 0.20,
               "#22202A", dark(color, 0.55), stroke)
        d.rect(ex - ew * 0.38, ey - eh * 0.38, ex + ew * 0.38,
               ey + eh * 0.08, "#6A9AB8")
        d.rect(ex - ew * 0.08, ey + eh * 0.20, ex + ew * 0.08,
               ey + eh * 0.34, dark(color, 0.45))
        d.rect(ex - ew * 0.30, ey + eh * 0.34, ex + ew * 0.30,
               ey + eh * 0.40, dark(color, 0.50))
    elif kind == "grille":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#2A3A52", dark(palette["wall"], 0.6), stroke)
        for i in range(5):
            x = ex - ew * 0.38 + i * ew * 0.19
            d.line([(x, ey - eh / 2), (x, ey + eh / 2)],
                   dark(palette["wall"], 0.65), max(2, stroke // 2))
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey - eh * 0.34,
               "#C9A24A")
    elif kind == "sachets":
        d.line([(ex - ew / 2, ey - eh * 0.40), (ex + ew / 2, ey - eh * 0.40)],
               dark(palette["wall"], 0.55), max(2, stroke // 2))
        colors = ("#D98A3A", "#C4586A", "#6AA06A", "#4E8AD9", "#C9A227")
        for i in range(5):
            x = ex - ew * 0.36 + i * ew * 0.18
            d.line([(x, ey - eh * 0.40), (x, ey - eh * 0.10)],
                   dark(palette["wall"], 0.55), max(2, stroke // 3))
            d.rect(x - ew * 0.07, ey - eh * 0.10, x + ew * 0.07,
                   ey + eh * 0.18, colors[i % len(colors)],
                   dark(colors[i % len(colors)], 0.45), max(2, stroke // 2))
    elif kind == "food_tray":
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh * 0.55, "#8A9296",
               "#5A6266", stroke)
        d.rect(ex - ew * 0.42, ey + eh * 0.10, ex + ew * 0.42,
               ey + eh * 0.42, color)
        for i in range(3):
            x = ex - ew * 0.24 + i * ew * 0.24
            cy = ey - eh * 0.08
            rx, ry = ew * 0.10, eh * 0.28
            box = [int((x - rx) * size[0]), int((cy - ry) * size[1]),
                   int((x + rx) * size[0]), int((cy + ry) * size[1])]
            d.d.arc(box, 200, 340, fill="#D8D0C0",
                    width=max(2, int(stroke * 0.6)))
    elif kind == "fridge_doors":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#9AA4A8", dark(palette["wall"], 0.55), stroke)
        for side in (-1, 1):
            x0 = ex + side * ew * 0.06
            x1 = ex + side * ew * 0.46
            d.rect(min(x0, x1), ey - eh * 0.44, max(x0, x1),
                   ey + eh * 0.44, "#C9D2D6", "#6A7276", max(2, stroke // 2))
            d.line([(x0, ey - eh * 0.36), (x0, ey + eh * 0.36)],
                   "#6A7276", max(2, stroke // 2))
    elif kind == "driver_back":
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh * 0.70, "#2A2430")
        d.ellipse(ex, ey - eh * 0.08, ew * 0.30, eh * 0.30,
                  dark(palette["floor"], 0.45), "#141018", stroke)
        d.rect(ex - ew * 0.34, ey + eh * 0.10, ex + ew * 0.34,
               ey + eh * 0.34, dark(color, 0.30))
    elif kind == "stretcher":
        d.rect(ex - ew / 2, ey, ex + ew / 2, ey + eh * 0.34, "#C9D2D6",
               "#5A6266", stroke)
        d.rect(ex - ew * 0.42, ey + eh * 0.34, ex + ew * 0.42,
               ey + eh * 0.46, "#8A9296")
        for side in (-1, 1):
            x = ex + side * ew * 0.38
            d.line([(x, ey + eh * 0.46), (x, ey + eh * 0.80)],
                   "#5A6266", max(2, stroke))
            d.ellipse(x, ey + eh * 0.84, ew * 0.06, eh * 0.06, "#141018")
    elif kind == "iv_pole":
        d.line([(ex, ey - eh * 0.40), (ex, ey + eh * 0.70)],
               "#8A9296", max(2, stroke))
        d.line([(ex - ew * 0.40, ey + eh * 0.70), (ex + ew * 0.40, ey + eh * 0.70)],
               "#8A9296", max(2, stroke))
        d.rect(ex - ew * 0.28, ey - eh * 0.46, ex + ew * 0.28,
               ey - eh * 0.08, "#D8E4EA", "#6A7276", max(2, stroke // 2))
        d.line([(ex, ey - eh * 0.08), (ex, ey + eh * 0.30)],
               "#8FD4E8", max(2, stroke // 3))
    elif kind == "wardrobe":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               color, dark(color, 0.55), stroke)
        d.line([(ex, ey - eh / 2), (ex, ey + eh / 2)],
               dark(color, 0.55), stroke)
        for side in (-1, 1):
            x = ex + side * ew * 0.10
            d.rect(x - ew * 0.02, ey - eh * 0.02, x + ew * 0.02,
                   ey + eh * 0.16, "#C9A227")
    elif kind == "train_door":
        d.rect(ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2,
               "#3A4258", "#141018", stroke)
        for side in (-1, 1):
            x0 = ex + side * ew * 0.03
            x1 = ex + side * ew * 0.46
            d.rect(min(x0, x1), ey - eh * 0.44, max(x0, x1),
                   ey + eh * 0.44, "#6A7A9A", "#141018", max(2, stroke // 2))
        d.rect(ex - ew * 0.44, ey - eh * 0.46, ex + ew * 0.44,
               ey - eh * 0.38, "#D9B44A")
        d.rect(ex - ew * 0.30, ey - eh * 0.26, ex + ew * 0.30,
               ey + eh * 0.06, "#8FB8D8")
    return layer.img


def _foreground(layout, palette, size, spec=None):
    """A dark front band that fills the bottom, plus edge dressing."""
    layer = Layer(size)
    d = layer
    accent = palette["accent"]
    wall = palette["wall"]
    wood = hex_of(mix(dark(wall, 0.10), (44, 30, 22), 0.62))
    wood_dark = hex_of(mix(dark(wall, 0.45), (26, 17, 12), 0.5))
    venue_id = (spec or {}).get("id") or ""
    if venue_id.startswith("simbahan"):
        # A dark pew rail across the bottom, low enough to leave the OTS
        # listener's head and shoulders visible at the lower corner.
        d.rect(-0.05, 0.905, 1.05, 1.05, wood_dark)
        d.rect(-0.05, 0.885, 1.05, 0.922, wood)
        d.rect(-0.05, 0.880, 1.05, 0.890, dark(accent, 0.35))
        for i in range(7):
            x = -0.02 + i * 0.17
            d.rect(x - 0.018, 0.922, x + 0.018, 0.99,
                   dark(wood, 0.30))
        d.rect(-0.05, 0.990, 1.05, 1.02, dark(wood, 0.45))
    elif venue_id.startswith("parish_office"):
        # A plain dark desk edge.
        d.rect(-0.05, 0.885, 1.05, 1.05, wood_dark)
        d.rect(-0.05, 0.872, 1.05, 0.900, wood)
        d.rect(-0.05, 0.868, 1.05, 0.876, dark(accent, 0.30))
    elif layout in ("interior_wall", "interior_window", "dark_room"):
        # a table edge with a warm rim light, not a flat wall
        d.rect(-0.05, 0.885, 1.05, 1.05, wood_dark)
        d.rect(-0.05, 0.872, 1.05, 0.900, wood)
        d.rect(-0.05, 0.868, 1.05, 0.876, dark(accent, 0.30))
        d.rect(-0.05, 0.900, 1.05, 0.906, dark(wood, 0.35))
    elif layout == "storefront":
        d.rect(-0.05, 0.845, 1.05, 1.05, wood_dark)
        d.rect(-0.05, 0.832, 1.05, 0.860, wood)
        d.rect(-0.05, 0.828, 1.05, 0.836, dark(accent, 0.30))
        d.ellipse(0.84, 0.822, 0.07, 0.025, dark(accent, 0.20))
        d.rect(0.78, 0.786, 0.94, 0.826, dark(accent, 0.35))
    elif layout in ("street", "outdoor_open"):
        # kerb and a plant at the right edge
        d.rect(-0.05, 0.905, 1.05, 1.05, dark(wall, 0.42))
        d.rect(-0.05, 0.898, 1.05, 0.912, dark(accent, 0.45))
        for dx, dy, rx, ry in ((0.94, 0.72, 0.10, 0.08),
                               (0.88, 0.78, 0.08, 0.06),
                               (1.0, 0.80, 0.08, 0.06)):
            d.ellipse(dx, dy, rx, ry, dark(wall, 0.12))
        d.rect(0.90, 0.82, 0.98, 1.0, dark(accent, 0.45))
    elif venue_id.startswith("kotse"):
        # Taxi front cockpit: dashboard foreground, a recess where the candy
        # tin sits, and a rear-view mirror. The back-seat seating stays in the
        # mid layer so passenger shots keep their existing angle.
        dash = hex_of(dark(wall, 0.46))
        dash_lip = hex_of(dark(accent, 0.38))
        d.rect(-0.05, 0.785, 1.05, 1.05, dash)
        d.rect(-0.05, 0.780, 1.05, 0.802, dash_lip)
        d.rect(-0.05, 0.802, 1.05, 0.812, dark(dash, 0.28))
        d.line([(0.16, 0.870), (0.38, 0.870)], dark(dash, 0.42),
               max(2, int(d.w * 0.003)))
        d.ellipse(0.50, 0.842, 0.095, 0.018, dark(accent, 0.44))
        d.ellipse(0.50, 0.839, 0.078, 0.013, dark(accent, 0.18))
        d.line([(0.50, 0.0), (0.50, 0.052)], dark(wall, 0.55),
               max(2, int(d.w * 0.004)))
        d.rect(0.425, 0.050, 0.575, 0.132, "#2A2430", "#141018",
               max(3, int(d.w * 0.004)))
        d.rect(0.438, 0.060, 0.562, 0.122, "#6A7A8A", "#3A3444",
               max(2, int(d.w * 0.0025)))
        d.line([(0.445, 0.068), (0.555, 0.116)], "#A8C0D0",
               max(2, int(d.w * 0.003)))
    elif layout == "vehicle_interior":
        d.rect(-0.05, 0.885, 1.05, 1.05, dark(wall, 0.40))
        d.rect(0.0, 0.878, 1.0, 0.902, dark(accent, 0.40))
    else:
        d.rect(-0.05, 0.885, 1.05, 1.05, wood_dark)
    # soft shadow where foreground meets the scene
    d.rect(-0.05, 0.855, 1.05, 0.885, (10, 6, 16, 100), radius=0)
    return layer.img


def layers(spec, mood, size=(SCENE_W, SCENE_H)):
    key = (spec.get("id"), mood, size)
    cached = _LAYERS.get(key)
    if cached is not None:
        return cached
    palette = _palette(spec, mood)
    layout = spec.get("layout") or "interior_wall"
    w, h = size

    far = Scene(w, h)
    custom = spec.get("background_image")
    if custom and os.path.isfile(custom):
        far.img = _tint_image(_cover_image(custom, size), mood)
    else:
        custom = None
        _wall_and_floor(far, palette, layout)
        _wall_detail(far, spec, palette, layout)
    far_kinds = ("window", "poster", "clock", "facade", "horizon", "sky_orb",
                 "tree", "bush", "banderitas", "pipe", "lamp_cone", "wires",
                 "blackboard", "cross_sign", "icon_sign", "ceiling_light",
                 "platform_line", "court_lines", "path", "arch_window",
                 "cross", "framed_cross", "altar", "aisle_runner")
    for element in spec.get("elements") or []:
        if element["kind"] in far_kinds:
            if not custom:
                _element_far(far, element, palette, spec.get("variant"))

    source = (0.72, 0.30)
    for element in spec.get("elements") or []:
        if element["kind"] in ("window", "arch_window"):
            source = (0.5 + element["x"], max(0.18, 0.42 + element["y"] * 0.55))
            break
    if mood == "pov_lamp":
        source = (0.5, -0.04)
        _light_pool(far.img, source, hex_rgb(palette["accent"]),
                    strength=0.78, radius=1.35)
    elif mood == "blackout":
        _light_pool(far.img, source, hex_rgb(palette["accent"]),
                    strength=0.05, radius=0.50)
    elif mood == "red":
        _light_pool(far.img, (0.5, 0.46), hex_rgb(palette["accent"]),
                    strength=0.30, radius=0.90)
    elif mood == "flashback":
        _light_pool(far.img, source, hex_rgb(palette["accent"]),
                    strength=0.18, radius=0.85)
    else:
        day_glow = (spec.get("built") and spec.get("variant") == "day"
                    and mood in ("day", "hapon"))
        day_strength = float(spec.get("day_glow") or 0.62)
        _light_pool(far.img, source, hex_rgb(palette["accent"]),
                    strength=day_strength if day_glow else
                    (0.42 if mood in ("day", "hapon") else 0.30),
                    radius=0.95 if day_glow else 0.85)
    _corners(far.img, mood)

    far_kinds = ("window", "poster", "clock", "facade", "horizon", "sky_orb",
                 "tree", "bush", "banderitas", "pipe", "lamp_cone", "wires",
                 "blackboard", "cross_sign", "icon_sign", "ceiling_light",
                 "platform_line", "court_lines", "path", "arch_window",
                 "cross", "framed_cross", "altar", "aisle_runner")
    mid = Image.new("RGBA", size, (0, 0, 0, 0))
    for element in spec.get("elements") or []:
        if element["kind"] in far_kinds:
            continue
        mid.alpha_composite(_element_mid(element, palette, size, layout,
                                         spec.get("variant")))

    fg = _foreground(layout, palette, size, spec)
    result = {"far": far.img, "mid": mid, "fg": fg}
    _LAYERS[key] = result
    _evict_layers()
    return result


def base(spec, mood, size=(SCENE_W, SCENE_H)):
    """far + mid pre-composited; this is the 40% parallax plate."""
    key = (spec.get("id"), mood, size)
    cached = _BASE.get(key)
    if cached is not None:
        return cached
    built = layers(spec, mood, size)
    out = built["far"].copy()
    out.paste(built["mid"], (0, 0), built["mid"])
    _BASE[key] = out
    _evict_layers()
    return out


def front(spec, mood, size=(1080, 1920)):
    """Foreground band drawn directly at delivery resolution (130% layer)."""
    key = (spec.get("id"), mood, size)
    cached = _FRONT.get(key)
    if cached is not None:
        return cached
    palette = _palette(spec, mood)
    layout = spec.get("layout") or "interior_wall"
    img = _foreground(layout, palette, size, spec)
    _FRONT[key] = img
    _evict_layers()
    return img


def front_overlay(spec, mood, size=(1080, 1920)):
    """Foreground band with the vignette baked in: one paste per frame."""
    key = (spec.get("id"), mood, size)
    cached = _FRONT_VIG.get(key)
    if cached is not None:
        return cached
    img = front(spec, mood, size).copy()
    img.alpha_composite(vignette(size))
    _FRONT_VIG[key] = img
    _evict_layers()
    return img


def background(spec, mood, size=(SCENE_W, SCENE_H)):
    built = layers(spec, mood, size)
    out = base(spec, mood, size).copy()
    out.paste(built["fg"], (0, 0), built["fg"])
    return out


def vignette(size=(SCENE_W, SCENE_H), strength=0.42):
    import numpy as np

    w, h = size
    sw, sh = 96, max(2, int(96 * h / w))
    ys, xs = np.mgrid[0:sh, 0:sw]
    nx = (xs / float(sw - 1)) * 2.0 - 1.0
    ny = (ys / float(sh - 1)) * 2.0 - 1.0
    radius = np.sqrt(nx * nx * 0.85 + ny * ny)
    alpha = np.clip((radius - 0.55) / 0.85, 0.0, 1.0) ** 1.6
    mask = Image.fromarray((alpha * 255.0 * strength).astype(np.uint8))
    mask = mask.resize(size, Image.Resampling.BILINEAR)
    layer = Image.new("RGBA", size, (10, 6, 16, 255))
    layer.putalpha(mask)
    return layer


# ---------------------------------------------------------------------------
# props
# ---------------------------------------------------------------------------
PROP_KINDS = schema.PROP_KINDS

PROP_ALIASES = {
    "singsing": "ring", "pera": "money", "susi": "key", "bola": "ball",
    "cellphone": "phone", "selpon": "phone", "sobre": "envelope",
    "liham": "letter", "larawan": "photo", "baso": "cup", "bagahe": "bag",
    "resibo": "payslip", "receipt": "payslip", "bus_ticket": "ticket",
    "dyaket": "jacket", "jacket_navy": "jacket", "airplane": "plane",
    "boarding_pass": "plane", "kalendaryo": "calendar",
    "bulaklak": "bouquet", "flowers": "bouquet", "bridal_bouquet": "bouquet",
    "kendi": "candy", "candy_wrapper": "candy", "lata": "candy_tin",
    "kahon": "small_box", "jewelry_box": "small_box",
}


def prop_sprite(kind, label=None, height_px=240):
    """Draw a prop and, if given, its text on the prop itself.

    Returns (image, label_box) where label_box is in image pixels. There is no
    separate label pill, so a prop label can be measured and cannot float over
    a face or a caption.
    """
    kind = PROP_ALIASES.get((kind or "").lower(), (kind or "").lower())
    text = " ".join((label or "").strip().split()[:5]).upper()
    ss = 2
    h = int(height_px * ss)
    w = int(h * 0.78)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    outline = "#1E1424"
    stroke = max(2, int(w * 0.035))

    def rrect(box, fill, radius=0.12):
        d.rounded_rectangle(box, radius=int(min(w, h) * radius), fill=fill,
                            outline=outline, width=stroke)

    if kind == "phone":
        rrect([w * 0.30, h * 0.06, w * 0.70, h * 0.94], "#22202A", 0.10)
        d.rectangle([w * 0.35, h * 0.14, w * 0.65, h * 0.80], fill="#8FD4E8")
    elif kind in ("envelope", "letter", "payslip"):
        rrect([w * 0.12, h * 0.28, w * 0.88, h * 0.74], "#EDE4D2", 0.04)
        d.line([(w * 0.12, h * 0.28), (w * 0.5, h * 0.56), (w * 0.88, h * 0.28)],
               fill=outline, width=stroke)
        if kind in ("letter", "payslip"):
            for i in range(3 if kind == "letter" else 5):
                y = h * (0.60 + i * 0.07)
                d.line([(w * 0.2, y), (w * 0.8, y)], fill="#8A8070",
                       width=stroke)
    elif kind == "money":
        rrect([w * 0.10, h * 0.30, w * 0.90, h * 0.70], "#7FA86A", 0.03)
        d.rectangle([w * 0.10, h * 0.44, w * 0.90, h * 0.56], fill="#5E7A50")
    elif kind == "ring":
        d.ellipse([w * 0.28, h * 0.38, w * 0.72, h * 0.82], outline="#C9A227",
                  width=int(stroke * 2.2))
        d.polygon([(w * 0.5, h * 0.18), (w * 0.62, h * 0.34),
                   (w * 0.5, h * 0.44), (w * 0.38, h * 0.34)],
                  fill="#9FD8E8", outline=outline)
    elif kind == "key":
        d.ellipse([w * 0.20, h * 0.20, w * 0.52, h * 0.52], outline="#C9A227",
                  width=int(stroke * 2))
        d.line([(w * 0.46, h * 0.46), (w * 0.82, h * 0.82)],
               fill="#C9A227", width=int(stroke * 2))
    elif kind == "ball":
        d.ellipse([w * 0.16, h * 0.30, w * 0.84, h * 0.86], fill="#D9772E",
                  outline=outline, width=stroke)
    elif kind == "photo":
        rrect([w * 0.14, h * 0.18, w * 0.86, h * 0.82], "#EDE4D2", 0.03)
        d.rectangle([w * 0.22, h * 0.26, w * 0.78, h * 0.74], fill="#8AA0B8")
    elif kind == "cup":
        rrect([w * 0.26, h * 0.32, w * 0.66, h * 0.82], "#EDE4D2", 0.10)
        d.arc([w * 0.58, h * 0.42, w * 0.86, h * 0.68], -90, 90,
              fill=outline, width=stroke * 2)
    elif kind == "candy_tin":
        # A squat round tin with a cream label, sized to read on a dashboard.
        d.rectangle([w * 0.14, h * 0.48, w * 0.86, h * 0.76],
                    fill="#B9D2CC", outline=outline, width=stroke)
        d.ellipse([w * 0.14, h * 0.36, w * 0.86, h * 0.60],
                  fill="#D8E6E2", outline=outline, width=stroke)
        d.ellipse([w * 0.24, h * 0.40, w * 0.76, h * 0.56],
                  fill="#EDE4D2", outline=outline,
                  width=max(2, stroke // 2))
        d.arc([w * 0.14, h * 0.66, w * 0.86, h * 0.86], 0, 180,
              fill=outline, width=stroke)
        d.line([(w * 0.33, h * 0.48), (w * 0.67, h * 0.48)],
               fill="#6E8F86", width=max(2, int(stroke * 0.8)))
        d.ellipse([w * 0.40, h * 0.43, w * 0.60, h * 0.53],
                  fill="#C47A87", outline=None)
        d.line([(w * 0.43, h * 0.48), (w * 0.57, h * 0.48)],
               fill="#F7F2EA", width=max(1, int(stroke * 0.6)))
    elif kind == "candy":
        # A wrapped menthol candy: oval body, twisted wrapper ends.
        d.polygon([(w * 0.06, h * 0.40), (w * 0.28, h * 0.50),
                   (w * 0.06, h * 0.60)], fill="#8FD4E8", outline=outline)
        d.polygon([(w * 0.94, h * 0.40), (w * 0.72, h * 0.50),
                   (w * 0.94, h * 0.60)], fill="#8FD4E8", outline=outline)
        d.ellipse([w * 0.22, h * 0.35, w * 0.78, h * 0.65],
                  fill="#F7F2EA", outline=outline, width=stroke)
        d.arc([w * 0.34, h * 0.40, w * 0.66, h * 0.60], 200, 340,
              fill="#6AA8A0", width=max(2, int(stroke * 1.2)))
        d.line([(w * 0.32, h * 0.44), (w * 0.68, h * 0.56)],
               fill="#6AA8A0", width=max(2, int(stroke * 0.7)))
        for x in (w * 0.08, w * 0.90):
            d.line([(x, h * 0.44), (x, h * 0.56)], fill=outline,
                   width=max(2, stroke // 2))
    elif kind == "small_box":
        # A small lidded box, readable as a keepsake box at chest height.
        rrect([w * 0.18, h * 0.46, w * 0.82, h * 0.82], "#C47A87", 0.05)
        rrect([w * 0.13, h * 0.32, w * 0.87, h * 0.49], "#D98BA4", 0.04)
        d.line([(w * 0.18, h * 0.49), (w * 0.82, h * 0.49)],
               fill=outline, width=max(2, int(stroke * 0.9)))
        d.rectangle([w * 0.45, h * 0.39, w * 0.55, h * 0.45],
                    fill="#C9A227", outline=outline,
                    width=max(2, stroke // 2))
        d.line([(w * 0.50, h * 0.39), (w * 0.50, h * 0.45)],
               fill=outline, width=max(1, stroke // 3))
    elif kind == "bag":
        rrect([w * 0.18, h * 0.34, w * 0.82, h * 0.90], "#7A5238", 0.08)
    elif kind == "ticket":
        # A navy jacket-pocket edge behind the paper; the ticket is pulled
        # from Nica's jacket, so the close-up shows both at once.
        rrect([w * 0.10, h * 0.66, w * 0.90, h * 0.94], "#2C3A5A", 0.06)
        rrect([w * 0.08, h * 0.16, w * 0.92, h * 0.74], "#EDE4D2", 0.03)
        d.line([(w * 0.80, h * 0.18), (w * 0.80, h * 0.72)],
               fill="#C9C0A8", width=stroke)
        for i in range(5):
            y = h * (0.22 + i * 0.09)
            d.ellipse([w * 0.805, y, w * 0.825, y + h * 0.018],
                      fill="#2A2430")
        d.rectangle([w * 0.16, h * 0.22, w * 0.36, h * 0.34],
                    fill="#3A6EA8", outline=outline, width=max(2, stroke // 2))
        d.rectangle([w * 0.19, h * 0.25, w * 0.33, h * 0.30], fill="#8FD4E8")
        d.ellipse([w * 0.19, h * 0.34, w * 0.23, h * 0.38], fill="#2A2430")
        d.ellipse([w * 0.29, h * 0.34, w * 0.33, h * 0.38], fill="#2A2430")
    elif kind == "plane":
        rrect([w * 0.08, h * 0.20, w * 0.92, h * 0.80], "#EDE4D2", 0.03)
        rrect([w * 0.08, h * 0.20, w * 0.92, h * 0.34], "#3A6EA8", 0.03)
        d.polygon([(w * 0.18, h * 0.58), (w * 0.46, h * 0.44),
                   (w * 0.42, h * 0.54), (w * 0.56, h * 0.64),
                   (w * 0.36, h * 0.60), (w * 0.24, h * 0.70)],
                  fill="#2C3A5A")
        d.line([(w * 0.62, h * 0.42), (w * 0.86, h * 0.42)],
               fill="#2C3A5A", width=max(2, stroke // 2))
        d.line([(w * 0.62, h * 0.50), (w * 0.86, h * 0.50)],
               fill="#2C3A5A", width=max(2, stroke // 2))
    elif kind == "calendar":
        rrect([w * 0.10, h * 0.12, w * 0.90, h * 0.88], "#EDE4D2", 0.03)
        rrect([w * 0.10, h * 0.12, w * 0.90, h * 0.24], "#B33A3A", 0.03)
        for row in range(4):
            for col in range(5):
                x0 = w * (0.16 + col * 0.14)
                y0 = h * (0.30 + row * 0.13)
                d.rectangle([x0, y0, x0 + w * 0.09, y0 + h * 0.085],
                            outline="#8A8070", width=max(1, stroke // 2))
        d.ellipse([w * 0.44, h * 0.43, w * 0.54, h * 0.53],
                  outline="#B33A3A", width=max(3, stroke))
    elif kind == "jacket":
        rrect([w * 0.12, h * 0.08, w * 0.88, h * 0.92], "#2C3A5A", 0.08)
        # flat collar band and lapel flaps on either side of the zipper
        d.rectangle([w * 0.30, h * 0.08, w * 0.70, h * 0.15],
                    fill="#22304A", outline=outline, width=stroke)
        d.rectangle([w * 0.30, h * 0.13, w * 0.45, h * 0.31],
                    fill="#2A3852", outline=outline,
                    width=max(2, stroke // 2))
        d.rectangle([w * 0.55, h * 0.13, w * 0.70, h * 0.31],
                    fill="#2A3852", outline=outline,
                    width=max(2, stroke // 2))
        d.line([(w * 0.30, h * 0.31), (w * 0.45, h * 0.31)],
               fill="#141018", width=max(2, stroke // 2))
        d.line([(w * 0.55, h * 0.31), (w * 0.70, h * 0.31)],
               fill="#141018", width=max(2, stroke // 2))
        # zipper line with teeth
        d.line([(w * 0.50, h * 0.22), (w * 0.50, h * 0.88)],
               fill="#C9C4CC", width=max(2, stroke))
        for i in range(7):
            y = h * (0.26 + i * 0.082)
            d.line([(w * 0.47, y), (w * 0.53, y)], fill="#8A98B8",
                   width=max(1, stroke // 2))
        # chest pocket outline and flap
        d.rectangle([w * 0.17, h * 0.38, w * 0.39, h * 0.55],
                    outline="#9AA8C4", width=max(2, stroke))
        d.line([(w * 0.17, h * 0.38), (w * 0.39, h * 0.38)],
               fill="#9AA8C4", width=max(2, stroke))
        d.line([(w * 0.19, h * 0.41), (w * 0.37, h * 0.41)],
               fill="#7A88A8", width=max(1, stroke // 2))
        # safety pin at the collar
        d.ellipse([w * 0.60, h * 0.18, w * 0.66, h * 0.24],
                  outline="#D8D4CC", width=max(2, stroke // 2))
        d.line([(w * 0.60, h * 0.21), (w * 0.67, h * 0.21)],
               fill="#D8D4CC", width=max(2, stroke // 2))
    elif kind == "bouquet":
        # A small wrapped cone under clusters of white and blush blossoms.
        for dx in (-0.12, 0.0, 0.12):
            d.line([(w * (0.5 + dx * 0.35), h * 0.58),
                    (w * (0.5 + dx), h * 0.34)],
                   fill="#5E7A50", width=max(2, stroke // 2))
        d.polygon([(w * 0.32, h * 0.52), (w * 0.68, h * 0.52),
                   (w * 0.58, h * 0.90), (w * 0.42, h * 0.90)],
                  fill="#E8DEC8", outline=outline)
        d.line([(w * 0.37, h * 0.58), (w * 0.63, h * 0.58)],
               fill="#C9BCA6", width=stroke)
        d.line([(w * 0.40, h * 0.64), (w * 0.60, h * 0.64)],
               fill="#F2B8C6", width=max(2, int(stroke * 1.2)))
        blossoms = ((-0.20, 0.30, 0.14, "#FFFDF9"),
                    (0.20, 0.30, 0.14, "#FFFDF9"),
                    (-0.05, 0.18, 0.13, "#F2B8C6"),
                    (0.12, 0.16, 0.13, "#FFFDF9"),
                    (-0.16, 0.12, 0.11, "#E8C24A"),
                    (0.24, 0.12, 0.10, "#F2B8C6"),
                    (0.02, 0.30, 0.12, "#E8C24A"))
        for dx, dy, rad, col in blossoms:
            d.ellipse([w * (0.5 + dx - rad), h * dy,
                       w * (0.5 + dx + rad), h * (dy + rad * 2.0)],
                      fill=col, outline=outline,
                      width=max(2, stroke // 2))
            d.ellipse([w * (0.5 + dx - rad * 0.24),
                       h * (dy + rad * 0.55),
                       w * (0.5 + dx + rad * 0.24),
                       h * (dy + rad * 1.05)],
                      fill="#E8C24A", outline=None)
    else:
        rrect([w * 0.16, h * 0.26, w * 0.84, h * 0.76], "#8A8A94", 0.06)

    label_box = None
    if text:
        if kind == "photo":
            area = (w * 0.16, h * 0.64, w * 0.84, h * 0.79)
        elif kind in ("envelope", "letter", "payslip"):
            area = (w * 0.16, h * 0.57, w * 0.84, h * 0.72)
        elif kind == "phone":
            area = (w * 0.36, h * 0.20, w * 0.64, h * 0.72)
        elif kind == "ticket":
            area = (w * 0.18, h * 0.38, w * 0.78, h * 0.64)
        elif kind == "plane":
            area = (w * 0.16, h * 0.56, w * 0.84, h * 0.72)
        elif kind == "calendar":
            area = (w * 0.16, h * 0.74, w * 0.84, h * 0.86)
        else:
            area = (w * 0.20, h * 0.32, w * 0.80, h * 0.72)
        area_w = area[2] - area[0]
        area_h = area[3] - area[1]
        if kind in ("envelope", "letter", "payslip", "photo"):
            # a clean paper patch on the prop, so the flap/rule lines never
            # cross the label text
            d.rounded_rectangle([int(v) for v in area],
                                radius=int(min(area_w, area_h) * 0.10),
                                fill="#E6DAC4", outline=outline,
                                width=max(2, stroke // 2))
        size = max(8, int(area_h * 0.40))
        lines = [text]
        while size > 7:
            fnt = font(size)
            words = text.split()
            lines, current = [], ""
            for word in words:
                trial = (current + " " + word).strip()
                if not current or d.textlength(trial, font=fnt) <= area_w * 0.92:
                    current = trial
                else:
                    lines.append(current)
                    current = word
            if current:
                lines.append(current)
            if (len(lines) <= 3
                    and all(d.textlength(line, font=fnt) <= area_w * 0.92
                            for line in lines)):
                break
            size -= 1
        fnt = font(size)
        line_h = size * 1.10
        total_h = len(lines) * line_h
        top = area[1] + (area_h - total_h) / 2.0
        light = kind in ("phone", "bag", "jacket") or kind not in (
            "envelope", "letter", "payslip", "photo", "cup", "money",
            "ticket", "plane", "calendar")
        ink = "#F7F1E4" if light else "#2A1A12"
        max_right = area[0]
        for i, line in enumerate(lines):
            tw = d.textlength(line, font=fnt)
            cx = area[0] + area_w / 2.0
            cy = top + line_h * (i + 0.5)
            d.text((cx, cy), line, font=fnt, fill=ink, anchor="mm",
                   stroke_width=2 if light else 0, stroke_fill=outline)
            max_right = max(max_right, cx + tw / 2.0)
        label_box = (area[0], top, min(area[2], max_right), top + total_h)

    out = img.resize((max(1, w // ss), max(1, h // ss)),
                     Image.Resampling.LANCZOS)
    if label_box:
        label_box = tuple(round(v / ss, 1) for v in label_box)
    return out, label_box


def clear_cache():
    _LAYERS.clear()
    _BASE.clear()
    _FRONT.clear()
    _FRONT_VIG.clear()
