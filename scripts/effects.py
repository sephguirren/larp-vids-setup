"""Overlay effects: the punctuation of the drama.

Each effect is a small RGBA tile. It pops in with a scale overshoot over about
0.15 s, then holds. `vignette` and `shake` are not tiles — the renderer applies
them to the whole frame.
"""

import math

from PIL import Image, ImageDraw, ImageFilter

import backgrounds
import story_schema as schema

EFFECT_TYPES = schema.EFFECT_TYPES
POP_SECONDS = 0.15

RED = "#E03A3A"
WATER = "#8FD4E8"
GOLD = "#F2D48A"
OUTLINE = "#1E1424"

_CACHE = {}


def is_fullframe(kind):
    return kind in ("vignette", "shake")


def pop(t, duration=POP_SECONDS):
    """Scale factor for an effect `t` seconds after it spawns."""
    if t < 0:
        return 0.0
    u = min(1.0, t / duration)
    if u < 0.7:
        return 0.35 + (1.12 - 0.35) * (u / 0.7) ** 0.55
    return 1.12 - 0.12 * ((u - 0.7) / 0.3)


def _text_tile(kind, label, size, color):
    ss = 2
    img = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    text = label if kind == "label" else ("!" if kind == "exclaim" else "?")
    px = int(size * ss * (0.60 if kind != "label" else 0.22))
    f = backgrounds.font(px)
    bbox = d.textbbox((0, 0), text, font=f)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (img.width - tw) / 2 - bbox[0]
    y = (img.height - th) / 2 - bbox[1]
    if kind == "label":
        pad = int(size * ss * 0.10)
        d.rounded_rectangle([pad, pad, img.width - pad, img.height - pad],
                            radius=int(size * ss * 0.12),
                            fill="#D9B44A", outline=OUTLINE,
                            width=max(3, int(size * ss * 0.03)))
        d.text((x, y), text.upper(), font=f, fill="#241A10")
    else:
        d.text((x, y), text, font=f, fill=color,
               stroke_width=max(2, int(size * ss * 0.02)),
               stroke_fill=OUTLINE)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _glow(size, color=(224, 58, 58)):
    import numpy as np

    ss = 2
    n = 64
    ys, xs = np.mgrid[0:n, 0:n]
    cx = cy = (n - 1) / 2.0
    r = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / (n / 2.0)
    alpha = np.clip(1.0 - r, 0.0, 1.0) ** 1.8
    img = Image.new("RGBA", (n, n), color + (255,))
    img.putalpha(Image.fromarray((alpha * 150).astype("uint8")))
    return img.resize((size * ss, size * ss),
                      Image.Resampling.BILINEAR).resize(
        (size, size), Image.Resampling.LANCZOS)


def sprite(kind, label=None, size=220):
    key = (kind, label, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    if kind == "prop_glow":
        img = _glow(size)
        _CACHE[key] = img
        return img
    if kind in ("exclaim", "question", "label"):
        img = _text_tile(kind, label or "", size, RED if kind != "label" else GOLD)
        _CACHE[key] = img
        return img

    ss = 2
    w = h = size * ss
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    stroke = max(3, int(w * 0.035))

    if kind == "sweat_drop":
        cx, cy = w * 0.55, h * 0.60
        r = w * 0.26
        d.polygon([(cx, cy - r * 1.65), (cx - r * 0.95, cy),
                   (cx + r * 0.95, cy)], fill=WATER, outline=OUTLINE)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WATER,
                  outline=OUTLINE, width=stroke)
        d.ellipse([cx - r * 0.45, cy - r * 0.35, cx - r * 0.05, cy + r * 0.1],
                  fill="#DDF2FA")
    elif kind == "tears":
        for side in (-1, 1):
            x = w * (0.5 + side * 0.16)
            d.polygon([(x, h * 0.10), (x - w * 0.06, h * 0.45),
                       (x + w * 0.06, h * 0.45)], fill=WATER, outline=OUTLINE)
            d.ellipse([x - w * 0.07, h * 0.38, x + w * 0.07, h * 0.58],
                      fill=WATER, outline=OUTLINE, width=stroke)
    elif kind == "blush":
        for side in (-1, 1):
            x = w * (0.5 + side * 0.22)
            d.ellipse([x - w * 0.14, h * 0.42, x + w * 0.14, h * 0.60],
                      fill="#E8838E")
    elif kind == "anger_vein":
        cx, cy, s = w * 0.5, h * 0.5, w * 0.30
        for angle in (45, 135, 225, 315):
            dx = math.cos(math.radians(angle)) * s
            dy = math.sin(math.radians(angle)) * s
            d.line([(cx, cy), (cx + dx, cy + dy)], fill=RED,
                   width=int(stroke * 2.0))
        d.ellipse([cx - s * 0.22, cy - s * 0.22, cx + s * 0.22, cy + s * 0.22],
                  fill=RED)
    elif kind == "sparkle":
        cx, cy, s = w * 0.5, h * 0.5, w * 0.34
        d.polygon([(cx, cy - s), (cx + s * 0.22, cy - s * 0.22),
                   (cx + s, cy), (cx + s * 0.22, cy + s * 0.22),
                   (cx, cy + s), (cx - s * 0.22, cy + s * 0.22),
                   (cx - s, cy), (cx - s * 0.22, cy - s * 0.22)],
                  fill=GOLD, outline=OUTLINE)
    else:
        d.ellipse([w * 0.2, h * 0.2, w * 0.8, h * 0.8], fill=GOLD,
                  outline=OUTLINE, width=stroke)

    img = img.filter(ImageFilter.SMOOTH)
    img = img.resize((size, size), Image.Resampling.LANCZOS)
    _CACHE[key] = img
    return img


def clear_cache():
    _CACHE.clear()
