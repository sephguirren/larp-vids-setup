"""Render the design-v2 character review sheet.

    python scripts/preview_cast.py

Writes _test/character_sheet.png. This is a pure sprite preview: no render,
no voice, no credits, no story part is touched.
"""

import json
import math
import os
import types

from PIL import Image, ImageDraw, ImageFont

import backgrounds
import characters
import render_2d
import story_schema as schema

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "_test")
OUT = os.path.join(OUT_DIR, "character_sheet.png")
WIDTH, HEIGHT = 2000, 7200
MARGIN = 70
BG = "#F4F5F7"
PANEL = "#FFFFFF"
BORDER = "#E2E5EA"
INK = "#26232E"
MUTED = "#6B6875"
GREEN = "#2E7D5A"
RED = "#B33A3A"


def font(size, bold=False):
    names = ("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf",
                                                          "arial.ttf")
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for name in names:
        path = os.path.join(windir, "Fonts", name)
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def look(name, hair_style, shirt, accessories, version=2, scale=1.0,
         age=26, gender="babae", skin="#E8C9A0", hair="#1E1424"):
    return {
        "skin": skin,
        "hair_style": hair_style,
        "hair_color": hair,
        "shirt": shirt,
        "accessories": list(accessories),
        "scale": scale,
        "edad": age,
        "kasarian": gender,
        "design_version": version,
        "_name": name,
    }


JESSA_V2 = look("Jessa", "bob_sidebangs", "#1E7E85",
                ["lanyard", "badge_card", "eyebags_tired"], age=26)
MARCO_V2 = look("Marco", "parted_crop", "#DDA527",
                ["polo_collar", "pocket_seam"], age=27, gender="lalaki",
                skin="#F2E6D0", hair="#3A2412")
MIA_V2 = look("Mia", "pigtails", "#C47A87", ["hair_clip"], scale=0.72,
              age=6)
JESSA_V1 = look("Jessa", "long_straight", "#1E7E85", ["lanyard"],
                version=1, age=26)


class Sheet:
    def __init__(self):
        self.img = Image.new("RGBA", (WIDTH, HEIGHT), BG)
        self.d = ImageDraw.Draw(self.img)
        self.y = 52

    def paste(self, img, x, y):
        x, y = int(round(x)), int(round(y))
        sx, sy = max(0, -x), max(0, -y)
        dx, dy = max(0, x), max(0, y)
        w = min(img.width - sx, self.img.width - dx)
        h = min(img.height - sy, self.img.height - dy)
        if w <= 0 or h <= 0:
            return
        if sx or sy or w != img.width or h != img.height:
            img = img.crop((sx, sy, sx + w, sy + h))
        self.img.alpha_composite(img, (dx, dy))

    def title(self, text, sub=""):
        self.d.text((MARGIN, self.y), text, font=font(42, True), fill=INK)
        self.y += 46
        if sub:
            self.d.text((MARGIN, self.y), sub, font=font(21), fill=MUTED)
            self.y += 28
        self.y += 10

    def section(self, title, sub=""):
        self.y += 20
        self.d.text((MARGIN, self.y), title, font=font(30, True), fill=INK)
        self.y += 38
        if sub:
            self.d.text((MARGIN, self.y), sub, font=font(19), fill=MUTED)
            self.y += 28
        self.y += 8

    def row(self, specs, head_px, label_size=20, panel=True):
        frames = []
        for spec in specs:
            look_data = spec["look"]
            sprite, _head, meta = characters.draw(
                look_data, spec.get("expression", "neutral"),
                head_px=head_px, head_only=spec.get("head_only", False),
                mouth_level=spec.get("mouth_level"),
                hand_pose=spec.get("hand_pose", "none"))
            frames.append((spec, sprite, meta))

        n = len(frames)
        gap = 18
        cell_w = (WIDTH - 2 * MARGIN - gap * (n - 1)) // n
        has_prop = any(spec.get("prop") for spec in specs)
        row_h = max(f[1].height for f in frames) + (78 if has_prop else 46)
        top = self.y
        if panel:
            self.d.rounded_rectangle(
                [MARGIN - 22, top - 8, WIDTH - MARGIN + 22, top + row_h],
                radius=16, fill=PANEL, outline=BORDER, width=2)
        for index, (spec, sprite, meta) in enumerate(frames):
            left = MARGIN + index * (cell_w + gap)
            x = left + (cell_w - sprite.width) // 2
            y = top + 6
            self.paste(sprite, x, y)
            prop_note = ""
            if spec.get("prop"):
                kind, label = spec["prop"]
                factor = 0.55 if kind == "bouquet" else 0.44
                min_size = 28 if kind in (
                    "candy_tin", "candy", "small_box") else 48
                size = int(max(min_size, factor * head_px))
                prop, _label_box = backgrounds.prop_sprite(kind, label, size)
                anchor = meta.get("prop_anchor")
                px = x + (anchor[0] if anchor else sprite.width / 2.0)
                py = y + (anchor[1] if anchor else sprite.height * 0.72)
                ptop = (px - prop.width / 2.0, py - prop.height / 2.0)
                self.paste(prop, ptop[0], ptop[1])
                face = meta.get("face_box")
                if face:
                    fbox = (x + face[0], y + face[1],
                            x + face[2], y + face[3])
                    pbox = (ptop[0], ptop[1],
                            ptop[0] + prop.width, ptop[1] + prop.height)
                    clear = not (pbox[0] < fbox[2] and fbox[0] < pbox[2]
                                 and pbox[1] < fbox[3] and fbox[1] < pbox[3])
                    prop_note = "clear of face_box" if clear else "OVERLAPS FACE"
                    self.d.text((left, top + sprite.height + 38), prop_note,
                                font=font(16), fill=GREEN if clear else RED)
            if meta.get("hands") is not None:
                self.paste(meta["hands"], x, y)
            label = spec["label"]
            tw = self.d.textlength(label, font=font(label_size))
            self.d.text((left + (cell_w - tw) / 2.0, top + sprite.height + 12),
                        label, font=font(label_size), fill=INK)
        self.y = top + row_h + 14

    def phone_row(self, pairs, full_px, small_px):
        top = self.y
        panels = []
        cursor = MARGIN
        for look_data, expression, label in pairs:
            full, _h, _m = characters.draw(look_data, expression,
                                           head_px=full_px, head_only=True)
            small, _h, _m = characters.draw(look_data, expression,
                                            head_px=small_px, head_only=True)
            pair_w = full.width + small.width + 26
            panels.append((cursor, full, small, label, pair_w))
            cursor += pair_w + 34
        used = cursor - 34
        row_h = max(p[1].height for p in panels) + 58
        self.d.rounded_rectangle([MARGIN - 22, top - 8, used + 22,
                                  top + row_h], radius=16, fill=PANEL,
                                 outline=BORDER, width=2)
        for x, full, small, label, pair_w in panels:
            self.paste(full, x, top + 8)
            sx = x + full.width + 22
            sy = top + 8 + full.height - small.height
            self.paste(small, sx, sy)
            self.d.text((x, top + 12 + full.height),
                        label, font=font(20), fill=INK)
            sw = self.d.textlength("25%", font=font(16))
            self.d.text((sx + (small.width - sw) / 2.0, sy + small.height + 4),
                        "25%", font=font(16), fill=MUTED)
        self.y = top + row_h + 14


def _legacy_character_sheet():
    os.makedirs(OUT_DIR, exist_ok=True)
    sheet = Sheet()
    sheet.title("Larp-Vid character sheet",
                "Design v2 preview - light neutral sheet, phone-size readability, "
                "and version 1 comparison")

    sheet.section("1. Jessa - bob_sidebangs, lanyard + badge_card + eyebags_tired",
                  "neutral, tired, nervous, crying, happy (mouth level 2)")
    sheet.row([
        {"look": JESSA_V2, "expression": "neutral", "label": "neutral"},
        {"look": JESSA_V2, "expression": "tired", "label": "tired"},
        {"look": JESSA_V2, "expression": "nervous", "label": "nervous"},
        {"look": JESSA_V2, "expression": "crying", "label": "crying"},
        {"look": JESSA_V2, "expression": "happy", "label": "happy",
         "mouth_level": 2},
    ], head_px=230)

    sheet.section("2. Marco - parted_crop, polo_collar + pocket_seam",
                  "neutral, suspicious, shocked, sad, angry")
    sheet.row([
        {"look": MARCO_V2, "expression": "neutral", "label": "neutral"},
        {"look": MARCO_V2, "expression": "suspicious", "label": "suspicious"},
        {"look": MARCO_V2, "expression": "shocked", "label": "shocked"},
        {"look": MARCO_V2, "expression": "sad", "label": "sad"},
        {"look": MARCO_V2, "expression": "angry", "label": "angry"},
    ], head_px=230)

    sheet.section("3. Mia - child, scale 0.72, pigtails + hair_clip",
                  "happy and neutral; pigtails are hairstyle-only")
    sheet.row([
        {"look": MIA_V2, "expression": "happy", "label": "happy",
         "mouth_level": 2},
        {"look": MIA_V2, "expression": "neutral", "label": "neutral"},
    ], head_px=230)

    sheet.section("4. Prop-holding test - hold_front + payslip",
                  "hands and prop layer cleanly; the prop stays below face_box")
    sheet.row([
        {"look": JESSA_V2, "expression": "neutral",
         "label": "hold_front + payslip", "hand_pose": "hold_front",
         "prop": ("payslip", "PAYSLIP")},
    ], head_px=290, label_size=22)

    sheet.section("4b. Sleeve and mitten edge shadow - hold_side + payslip",
                  "the inner-edge stroke keeps the arm and hand clear of the torso")
    sheet.row([
        {"look": MARCO_V2, "expression": "neutral",
         "label": "hold_side + payslip", "hand_pose": "hold_side",
         "prop": ("payslip", "PAYSLIP")},
    ], head_px=260, label_size=22)

    sheet.section("5. Phone-size readability - full close-up vs 25%",
                  "hair, brows and eyes must still read when small")
    sheet.phone_row([
        (JESSA_V2, "neutral", "Jessa neutral"),
        (JESSA_V2, "suspicious", "Jessa suspicious"),
        (MARCO_V2, "neutral", "Marco neutral"),
        (MARCO_V2, "suspicious", "Marco suspicious"),
    ], full_px=260, small_px=65)

    sheet.section("6. Version comparison - Jessa v1 vs v2",
                  "v1 stays exactly as shipped; v2 adds hair, brows, eyes, "
                  "accessories and sleeve shadow")
    sheet.row([
        {"look": JESSA_V1, "expression": "neutral",
         "label": "design_version 1 (legacy)"},
        {"look": JESSA_V2, "expression": "neutral",
         "label": "design_version 2 (default)"},
    ], head_px=260, label_size=22)

    sheet.section("7. Eye and brow close-ups",
                  "half_lidded vs teary, and asymmetric suspicious/worried brows")
    sheet.row([
        {"look": JESSA_V2, "expression": "tired", "label": "Jessa tired",
         "head_only": True},
        {"look": JESSA_V2, "expression": "crying", "label": "Jessa crying",
         "head_only": True},
        {"look": MARCO_V2, "expression": "suspicious",
         "label": "Marco suspicious", "head_only": True},
        {"look": MARCO_V2, "expression": "neutral", "label": "Marco neutral",
         "head_only": True},
    ], head_px=270, label_size=20)

    final = sheet.img.crop((0, 0, WIDTH, min(HEIGHT, int(sheet.y + 50))))
    final.convert("RGB").save(OUT, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(OUT, ROOT),
                                final.width, final.height))


# ---------------------------------------------------------------------------
# pipeline preview sheets: venues and shots
# ---------------------------------------------------------------------------
SHEET_BG = "#F4F5F7"
SHEET_PANEL = "#FFFFFF"
SHEET_BORDER = "#E2E5EA"
SHEET_INK = "#26232E"
SHEET_MUTED = "#6B6875"


def _label(draw, x, y, text, size=20, color=SHEET_INK, bold=False):
    draw.text((x, y), text, font=font(size, bold), fill=color)


def _paste(sheet, img, x, y):
    x, y = int(round(x)), int(round(y))
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w = min(img.width - sx, sheet.width - dx)
    h = min(img.height - sy, sheet.height - dy)
    if w <= 0 or h <= 0:
        return
    if sx or sy or w != img.width or h != img.height:
        img = img.crop((sx, sy, sx + w, sy + h))
    sheet.alpha_composite(img, (dx, dy))


def venues_sheet():
    """Every builder venue, day and gabi, as 9:16 thumbnails."""
    thumb_w, thumb_h = 270, 480
    cols, gap, margin = 5, 18, 44
    entries = []
    for base, entry in schema.VENUE_CATALOG.items():
        for variant in schema.VENUE_VARIANTS:
            entries.append(("%s_%s" % (base, variant), entry["label"], variant))
    custom = []
    image_dir = os.path.join(ROOT, "assets", "venues")
    if os.path.isdir(image_dir):
        for name in sorted(os.listdir(image_dir)):
            if name.lower().endswith((".png", ".jpg", ".jpeg")):
                custom.append(os.path.join(image_dir, name))

    rows = int(math.ceil(len(entries) / float(cols)))
    extra = 1 if custom else 0
    width = margin * 2 + cols * thumb_w + (cols - 1) * gap
    height = margin + 92 + rows * (thumb_h + 56) + extra * (thumb_h + 70) + 30
    sheet = Image.new("RGBA", (width, height), SHEET_BG)
    d = ImageDraw.Draw(sheet)
    d.text((margin, margin - 6), "Larp-Vid venues - day and gabi",
           font=font(40, True), fill=SHEET_INK)
    d.text((margin, margin + 42),
           "Three layers, a light source and a foreground edge in our dark "
           "flat style. Labels show the exact venue id.",
           font=font(20), fill=SHEET_MUTED)
    top = margin + 92
    for index, (vid, label, variant) in enumerate(entries):
        col, row = index % cols, index // cols
        x = margin + col * (thumb_w + gap)
        y = top + row * (thumb_h + 56)
        spec = schema.derive_venue(vid)
        thumb = backgrounds.background(spec, variant, (thumb_w, thumb_h))
        _paste(sheet, thumb.convert("RGBA"), x, y)
        d.rounded_rectangle([x - 1, y - 1, x + thumb_w, y + thumb_h],
                            radius=8, outline=SHEET_BORDER, width=2)
        _label(d, x, y + thumb_h + 6, vid, 17, SHEET_INK, True)
        _label(d, x, y + thumb_h + 30, label, 14, SHEET_MUTED)
    if custom:
        y = top + rows * (thumb_h + 56) + 10
        d.text((margin, y), "Custom background example (assets/venues/)",
               font=font(26, True), fill=SHEET_INK)
        y += 38
        for index, path in enumerate(custom[:1]):
            base = os.path.splitext(os.path.basename(path))[0]
            spec = schema.derive_venue(base + "_gabi")
            spec["background_image"] = os.path.relpath(
                path, ROOT).replace("\\", "/")
            spec.setdefault("image_source", "")
            thumb = backgrounds.background(spec, "gabi", (thumb_w, thumb_h))
            x = margin + index * (thumb_w + gap)
            _paste(sheet, thumb.convert("RGBA"), x, y)
            _label(d, x, y + thumb_h + 8, os.path.basename(path), 18,
                   SHEET_INK, True)
    out = os.path.join(OUT_DIR, "venues_sheet.png")
    sheet.convert("RGB").save(out, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(out, ROOT),
                                sheet.width, sheet.height))


def _preview_story():
    return types.SimpleNamespace(title="Larp-Vid preview", hook="", parts=[])


def _shot_plan():
    venue_id = "sala_gabi"
    shots = ("ESTABLISH", "WIDE", "MED", "CU", "ECU", "TWO_SHOT",
             "OTS", "POV", "DUTCH")
    beats = []
    for i, shot in enumerate(shots):
        subjects = ["Marco", "Jessa"] if shot in ("TWO_SHOT", "OTS") else ["Marco"]
        background = (["Jessa"] if shot in ("CU", "ECU", "OTS")
                      and shot != "TWO_SHOT" else [])
        beat = {
            "beat": i + 1, "line_id": "p1_l%02d" % (i + 1),
            "speaker": "Marco", "text": "",
            "venue": venue_id,
            "mood": "tension" if shot == "DUTCH" else "gabi",
            "shot": shot, "subject": subjects, "background_chars": background,
            "camera": {"move": "slow_push_in", "from": 1.0, "to": 1.06},
            "expressions": {name: "neutral" for name in set(subjects + background)},
            "effects": [], "prop": None,
        }
        if shot == "DUTCH":
            beat["expressions"]["Marco"] = "shocked"
        if shot == "POV":
            beat["prop"] = {"kind": "phone", "label": "MESSAGE"}
        beats.append(beat)
    starts = [i * 4.0 for i in range(len(beats))]
    lines = [{"line_id": b["line_id"], "speaker": b["speaker"], "text": "",
              "start": starts[i], "end": starts[i] + 3.6}
             for i, b in enumerate(beats)]
    plan = {"part": 1, "beats": beats}
    timing = {"duration": len(beats) * 4.0, "lines": lines, "words": []}
    return shots, plan, timing, starts, venue_id


def shots_sheet():
    """Jessa and Marco in one venue, every supported shot, plus 25% row."""
    shots, plan, timing, starts, venue_id = _shot_plan()
    look = {"Jessa": dict(JESSA_V2), "Marco": dict(MARCO_V2)}
    venues = {venue_id: schema.derive_venue(venue_id)}
    renderer = render_2d.Renderer(_preview_story(), 1, plan, timing, look,
                                   venues)
    sprites = render_2d.Sprites()
    frames = []
    for i, shot in enumerate(shots):
        t = starts[i] + 2.2
        frames.append(renderer.render_frame(t, int(t * render_2d.FPS), sprites))

    thumb_w, thumb_h = 340, 604
    phone_w, phone_h = 270, 480
    cols, phone_cols, gap, margin = 3, 5, 22, 44
    rows = int(math.ceil(len(frames) / float(cols)))
    phone_rows = int(math.ceil(len(frames) / float(phone_cols)))
    width = margin * 2 + max(cols * thumb_w + (cols - 1) * gap,
                             phone_cols * phone_w + (phone_cols - 1) * 14)
    height = (margin + 100 + rows * (thumb_h + 44) + 60
              + phone_rows * (phone_h + 56) + 70)
    sheet = Image.new("RGBA", (width, height), SHEET_BG)
    d = ImageDraw.Draw(sheet)
    d.text((margin, margin - 6), "Larp-Vid shot sheet - Jessa and Marco",
           font=font(40, True), fill=SHEET_INK)
    d.text((margin, margin + 42),
           "Every supported shot in one venue. Captions and labels stay upright, "
           "including DUTCH.", font=font(20), fill=SHEET_MUTED)
    top = margin + 100
    for index, (shot, frame) in enumerate(zip(shots, frames)):
        col, row = index % cols, index // cols
        x = margin + col * (thumb_w + gap)
        y = top + row * (thumb_h + 44)
        thumb = frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        _paste(sheet, thumb.convert("RGBA"), x, y)
        d.rounded_rectangle([x - 1, y - 1, x + thumb_w, y + thumb_h],
                            radius=8, outline=SHEET_BORDER, width=2)
        _label(d, x, y + thumb_h + 8, shot, 20, SHEET_INK, True)

    y = top + rows * (thumb_h + 44) + 12
    d.text((margin, y), "25% phone-size readability", font=font(28, True),
           fill=SHEET_INK)
    y += 42
    for index, (shot, frame) in enumerate(zip(shots, frames)):
        col, row = index % phone_cols, index // phone_cols
        x = margin + col * (phone_w + 14)
        py = y + row * (phone_h + 56)
        thumb = frame.resize((phone_w, phone_h), Image.Resampling.LANCZOS)
        _paste(sheet, thumb.convert("RGBA"), x, py)
        d.rounded_rectangle([x - 1, py - 1, x + phone_w, py + phone_h],
                            radius=6, outline=SHEET_BORDER, width=2)
        _label(d, x, py + phone_h + 6, shot, 15, SHEET_MUTED, True)

    out = os.path.join(OUT_DIR, "shots_sheet.png")
    sheet.convert("RGB").save(out, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(out, ROOT),
                                sheet.width, sheet.height))


def _render_wedding_scene(look_map, venue_id, shot, subjects, background,
                          expressions, pose="stand", moment=2.6):
    beat = {
        "beat": 1, "line_id": "p1_l01", "speaker": subjects[0], "text": "",
        "venue": venue_id,
        "mood": "day" if venue_id.endswith("_day") else "gabi",
        "shot": shot, "subject": subjects, "background_chars": background,
        "camera": {"move": "slow_push_in", "from": 1.0, "to": 1.04},
        "expressions": expressions, "effects": [], "prop": None, "pose": pose,
    }
    plan = {"part": 1, "beats": [beat]}
    timing = {"duration": 6.0,
              "lines": [{"line_id": "p1_l01", "speaker": subjects[0],
                         "text": "", "start": 0.0, "end": 5.5}],
              "words": []}
    venues = {venue_id: schema.derive_venue(venue_id)}
    renderer = render_2d.Renderer(_preview_story(), 1, plan, timing, look_map,
                                  venues)
    return renderer.render_frame(moment, int(moment * render_2d.FPS),
                                 render_2d.Sprites())


def _wedding_phone_row(sheet, pairs, full_px=250, small_px=62):
    top = sheet.y
    entries = []
    cursor = MARGIN
    for look_data, expression, label in pairs:
        full, _h, _m = characters.draw(look_data, expression, head_px=full_px)
        small, _h, _m = characters.draw(look_data, expression,
                                        head_px=small_px)
        pair_w = full.width + small.width + 34
        entries.append((cursor, full, small, label, pair_w))
        cursor += pair_w + 40
    used = cursor - 40
    row_h = max(e[1].height for e in entries) + 64
    sheet.d.rounded_rectangle([MARGIN - 22, top - 8, used + 22, top + row_h],
                              radius=16, fill=PANEL, outline=BORDER, width=2)
    for x, full, small, label, pair_w in entries:
        sheet.paste(full, x, top + 10)
        sx = x + full.width + 26
        sy = top + 10 + full.height - small.height
        sheet.paste(small, sx, sy)
        sheet.d.text((x, top + 14 + full.height), label, font=font(20),
                     fill=INK)
        sw = sheet.d.textlength("25%", font=font(16))
        sheet.d.text((sx + (small.width - sw) / 2.0, sy + small.height + 4),
                     "25%", font=font(16), fill=MUTED)
    sheet.y = top + row_h + 14


def _bride_dark_tile(bride_look, head_px, size=(320, 569)):
    """Bride with veil and bouquet on the dark church, at any head size."""
    venue = schema.derive_venue("simbahan_gabi")
    bg = backgrounds.background(venue, "gabi", size).convert("RGBA")
    sprite, _head, meta = characters.draw(
        bride_look, "happy", head_px=head_px, hand_pose="hold_front")
    x = (size[0] - sprite.width) // 2
    y = size[1] - sprite.height - int(size[1] * 0.05)
    x, y = max(0, x), max(0, y)
    bg.alpha_composite(sprite, (x, y))
    prop, _label_box = backgrounds.prop_sprite(
        "bouquet", None, int(max(24, 0.55 * head_px)))
    anchor = meta.get("prop_anchor")
    px = x + (anchor[0] if anchor else sprite.width / 2.0)
    py = y + (anchor[1] if anchor else sprite.height * 0.72)
    bg.alpha_composite(prop, (int(px - prop.width / 2.0),
                              int(py - prop.height / 2.0)))
    if meta.get("hands") is not None:
        bg.alpha_composite(meta["hands"], (x, y))
    return bg.convert("RGB")


def wedding_cast_sheet():
    os.makedirs(OUT_DIR, exist_ok=True)
    sheet = Sheet()
    sheet.title("Larp-Vid wedding cast sheet",
                "Reusable church and wedding vocabulary at phone size: "
                "priest, bride, groom, venues and the polo-collar tuck fix")

    priest = look("Priest", "parted_crop", "#1F2026", ["clerical_collar"],
                  age=48, gender="lalaki", skin="#E8C9A0", hair="#C9C4CC")
    bride = look("Bride", "bob_sidebangs", "#F8F6F0",
                 ["wedding_dress", "bridal_veil"], age=27, gender="babae",
                 skin="#F2E6D0", hair="#3A2412")
    groom = look("Groom", "undercut", "#263042", ["suit_tie"], age=29,
                 gender="lalaki", skin="#E8C9A0", hair="#1E1424")
    groom_pew = dict(groom)
    groom_pew["_skip_chair"] = True
    looks = {"Priest": priest, "Bride": bride, "Groom": groom,
             "GroomPew": groom_pew}

    sheet.section("1. Priest - parted_crop, clerical_collar",
                  "neutral, sad, crying, happy, and a praying hands_clasped pose")
    sheet.row([
        {"look": priest, "expression": "neutral", "label": "neutral"},
        {"look": priest, "expression": "sad", "label": "sad"},
        {"look": priest, "expression": "crying", "label": "crying"},
        {"look": priest, "expression": "happy", "label": "happy",
         "mouth_level": 2},
        {"look": priest, "expression": "neutral", "label": "praying",
         "hand_pose": "hands_clasped"},
    ], head_px=230)

    sheet.section("2. Bride - wedding_dress + bridal_veil",
                  "happy holding the bouquet with hold_front, and crying")
    sheet.row([
        {"look": bride, "expression": "happy", "label": "happy + bouquet",
         "mouth_level": 2, "hand_pose": "hold_front",
         "prop": ("bouquet", None)},
        {"look": bride, "expression": "crying", "label": "crying"},
    ], head_px=280, label_size=22)

    sheet.section("3. Groom - undercut, suit_tie",
                  "happy and crying")
    sheet.row([
        {"look": groom, "expression": "happy", "label": "happy",
         "mouth_level": 2},
        {"look": groom, "expression": "crying", "label": "crying"},
    ], head_px=260, label_size=22)

    sheet.section("4. Scene thumbnails (9:16)",
                  "parish office day; church day OTS with the priest as the "
                  "listener; church night MED alone on a pew")
    scenes = [
        ("parish_office_day · TWO_SHOT",
         _render_wedding_scene(looks, "parish_office_day", "TWO_SHOT",
                               ["Priest", "Groom"], [],
                               {"Priest": "neutral", "Groom": "happy"})),
        ("simbahan_day · OTS",
         _render_wedding_scene(looks, "simbahan_day", "OTS", ["Bride"],
                               ["Priest"], {"Bride": "happy",
                                            "Priest": "neutral"})),
        ("simbahan_gabi · MED",
         _render_wedding_scene(looks, "simbahan_gabi", "MED", ["GroomPew"],
                               [], {"GroomPew": "sad"}, pose="sit")),
    ]
    thumb_w, thumb_h, gap = 320, 569, 24
    top = sheet.y
    row_h = thumb_h + 62
    sheet.d.rounded_rectangle(
        [MARGIN - 22, top - 8, WIDTH - MARGIN + 22, top + row_h],
        radius=16, fill=PANEL, outline=BORDER, width=2)
    for i, (label, frame) in enumerate(scenes):
        x = MARGIN + i * (thumb_w + gap)
        thumb = frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb.convert("RGBA"), x, top + 8)
        sheet.d.rounded_rectangle([x - 1, top + 7, x + thumb_w,
                                   top + 8 + thumb_h], radius=8,
                                  outline=BORDER, width=2)
        sheet.d.text((x, top + thumb_h + 16), label, font=font(20), fill=INK)
    sheet.y = top + row_h + 14

    sheet.section("5. 25% phone-size row",
                  "collar, veil and tie must still read when small")
    _wedding_phone_row(sheet, [
        (priest, "neutral", "Priest neutral"),
        (bride, "happy", "Bride happy"),
        (groom, "happy", "Groom happy"),
    ], full_px=250, small_px=62)

    sheet.section("5b. Bride on dark church",
                  "100% and 25% character size on simbahan_gabi: the veil "
                  "and bouquet must still read")
    tiles = [("100%", _bride_dark_tile(bride, 250)),
             ("25%", _bride_dark_tile(bride, 62))]
    top = sheet.y
    tile_w, tile_h, gap = 320, 569, 24
    row_h = tile_h + 58
    sheet.d.rounded_rectangle(
        [MARGIN - 22, top - 8, MARGIN + 2 * tile_w + gap + 22,
         top + row_h], radius=16, fill=PANEL, outline=BORDER, width=2)
    for i, (label, tile) in enumerate(tiles):
        x = MARGIN + i * (tile_w + gap)
        sheet.paste(tile.convert("RGBA"), x, top + 8)
        sheet.d.rounded_rectangle([x - 1, top + 7, x + tile_w,
                                   top + 8 + tile_h], radius=8,
                                  outline=BORDER, width=2)
        sheet.d.text((x, top + tile_h + 16), label, font=font(20), fill=INK)
    sheet.y = top + row_h + 14

    polo_after = look("Polo after", "parted_crop", "#263042",
                      ["polo_collar"], age=32, gender="lalaki")
    polo_before = dict(polo_after)
    polo_before["_polo_legacy"] = True
    polo_before["_name"] = "Polo before"
    sheet.section("6. polo_collar before/after",
                  "the v2 collar top now tucks under the chin")
    sheet.row([
        {"look": polo_before, "expression": "neutral",
         "label": "before: floating collar"},
        {"look": polo_after, "expression": "neutral",
         "label": "after: tucked under chin"},
    ], head_px=300, label_size=22)

    out = os.path.join(OUT_DIR, "wedding_cast_sheet.png")
    final = sheet.img.crop((0, 0, WIDTH, min(HEIGHT, int(sheet.y + 50))))
    final.convert("RGB").save(out, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(out, ROOT), final.width,
                                final.height))


def huling_kendi_sheet():
    """Production review sheet for Huling Kendi.

    Shows Ely with and without the ring pendant, the other two leads, the three
    new props in hand, the taxi dashboard with the candy tin, the pawnshop
    thumbnail, and a 25% readability row. No render, voice or credits.
    """
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, "huling_kendi_sheet.png")
    sheet = Sheet()
    sheet.title("Huling Kendi production sheet",
                "ring_pendant part switch, new props, taxi dashboard, pawnshop, "
                "and 25% readability")

    cast = schema.cast_locked(schema.parse_story())["characters"]
    ely = dict(cast["Ely"]["look"])
    ely["design_version"] = 2
    ely_no = dict(ely)
    ely_no["accessories"] = [
        a for a in (ely.get("accessories") or ()) if a != "ring_pendant"]
    ely_no.pop("accessory_schedule", None)
    mercy = dict(cast["Mercy"]["look"])
    mercy["design_version"] = 2
    jomar = dict(cast["Jomar"]["look"])
    jomar["design_version"] = 2

    sheet.section("1. Ely - ring_pendant off / on",
                  "off in Parts 1-2, on from Part 3 via ring_pendant_from=3")
    sheet.row([
        {"look": ely_no, "expression": "neutral",
         "label": "Ely - no pendant"},
        {"look": ely, "expression": "neutral",
         "label": "Ely - ring_pendant"},
    ], head_px=260, label_size=20)

    sheet.section("2. Mercy and Jomar",
                  "the wife and the passenger; Jomar keeps his cap")
    sheet.row([
        {"look": mercy, "expression": "happy", "label": "Mercy"},
        {"look": jomar, "expression": "neutral", "label": "Jomar + cap"},
    ], head_px=240, label_size=20)

    sheet.section("3. New props - hold_front",
                  "candy_tin, candy and small_box must stay clear of face_box")
    sheet.row([
        {"look": ely, "expression": "neutral",
         "label": "candy_tin", "hand_pose": "hold_front",
         "prop": ("candy_tin", "KENDI")},
        {"look": mercy, "expression": "neutral",
         "label": "candy", "hand_pose": "hold_front",
         "prop": ("candy", None)},
        {"look": jomar, "expression": "neutral",
         "label": "small_box", "hand_pose": "hold_front",
         "prop": ("small_box", None)},
    ], head_px=290, label_size=22)

    def thumb_pair(items):
        top = sheet.y
        x = MARGIN
        max_h = 0
        for img, label, note in items:
            sheet.d.rounded_rectangle(
                [x - 16, top - 8, x + img.width + 16,
                 top + img.height + 70],
                radius=14, fill=PANEL, outline=BORDER, width=2)
            sheet.paste(img, x, top + 6)
            sheet.d.text((x, top + img.height + 14), label,
                         font=font(22, True), fill=INK)
            if note:
                sheet.d.text((x, top + img.height + 40), note,
                             font=font(17), fill=MUTED)
            max_h = max(max_h, img.height + 70)
            x += img.width + 42
        sheet.y = top + max_h + 14

    sheet.section("4. Taxi dashboard and pawnshop",
                  "kotse_gabi dashboard with candy_tin; pawnshop_gabi thumbnail")
    taxi = schema.derive_venue("kotse_gabi")
    taxi_img = backgrounds.base(taxi, "gabi", (360, 640)).convert("RGBA")
    taxi_img.alpha_composite(backgrounds.front(taxi, "gabi", (360, 640)))
    tin, _tin_box = backgrounds.prop_sprite("candy_tin", None, 78)
    taxi_img.alpha_composite(
        tin, (180 - tin.width // 2, int(640 * 0.842) - tin.height // 2))
    pawn = schema.derive_venue("pawnshop_gabi")
    pawn_img = backgrounds.base(pawn, "gabi", (360, 640)).convert("RGBA")
    pawn_img.alpha_composite(backgrounds.front(pawn, "gabi", (360, 640)))
    thumb_pair([
        (taxi_img, "kotse_gabi", "dashboard, mirror, tin spot"),
        (pawn_img, "pawnshop_gabi", "grille, shelves, hanging bulb"),
    ])

    sheet.section("5. 25% characters",
                  "faces and the pendant must still read at phone size")
    sheet.row([
        {"look": ely, "expression": "neutral", "label": "Ely + pendant"},
        {"look": ely_no, "expression": "neutral", "label": "Ely"},
        {"look": mercy, "expression": "neutral", "label": "Mercy"},
        {"look": jomar, "expression": "neutral", "label": "Jomar"},
    ], head_px=65, label_size=16)

    sheet.section("6. 25% props",
                  "the three new props at phone size in hold_front")
    sheet.row([
        {"look": ely, "expression": "neutral", "label": "tin",
         "hand_pose": "hold_front", "prop": ("candy_tin", "KENDI")},
        {"look": mercy, "expression": "neutral", "label": "candy",
         "hand_pose": "hold_front", "prop": ("candy", None)},
        {"look": jomar, "expression": "neutral", "label": "box",
         "hand_pose": "hold_front", "prop": ("small_box", None)},
    ], head_px=65, label_size=16)

    final = sheet.img.crop((0, 0, WIDTH, min(HEIGHT, int(sheet.y + 50))))
    final.convert("RGB").save(out_path, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(out_path, ROOT),
                                final.width, final.height))


def main(argv=None):
    argv = argv if argv is not None else __import__("sys").argv[1:]
    if argv and argv[0] == "--venues":
        venues_sheet()
        return
    if argv and argv[0] == "--shots":
        shots_sheet()
        return
    if argv and argv[0] == "--wedding":
        wedding_cast_sheet()
        return
    if argv and argv[0] in ("--huling-kendi", "--huling_kendi"):
        huling_kendi_sheet()
        return
    _character_sheet()


def _character_sheet():
    os.makedirs(OUT_DIR, exist_ok=True)
    sheet = Sheet()
    sheet.title("Larp-Vid character sheet",
                "Design v2 preview - light neutral sheet, phone-size readability, "
                "and version 1 comparison")

    sheet.section("1. Jessa - bob_sidebangs, lanyard + badge_card + eyebags_tired",
                  "neutral, tired, nervous, crying, happy (mouth level 2)")
    sheet.row([
        {"look": JESSA_V2, "expression": "neutral", "label": "neutral"},
        {"look": JESSA_V2, "expression": "tired", "label": "tired"},
        {"look": JESSA_V2, "expression": "nervous", "label": "nervous"},
        {"look": JESSA_V2, "expression": "crying", "label": "crying"},
        {"look": JESSA_V2, "expression": "happy", "label": "happy",
         "mouth_level": 2},
    ], head_px=230)

    sheet.section("2. Marco - parted_crop, polo_collar + pocket_seam",
                  "neutral, suspicious, shocked, sad, angry")
    sheet.row([
        {"look": MARCO_V2, "expression": "neutral", "label": "neutral"},
        {"look": MARCO_V2, "expression": "suspicious", "label": "suspicious"},
        {"look": MARCO_V2, "expression": "shocked", "label": "shocked"},
        {"look": MARCO_V2, "expression": "sad", "label": "sad"},
        {"look": MARCO_V2, "expression": "angry", "label": "angry"},
    ], head_px=230)

    sheet.section("3. Mia - child, scale 0.72, pigtails + hair_clip",
                  "happy and neutral; pigtails are hairstyle-only")
    sheet.row([
        {"look": MIA_V2, "expression": "happy", "label": "happy",
         "mouth_level": 2},
        {"look": MIA_V2, "expression": "neutral", "label": "neutral"},
    ], head_px=230)

    sheet.section("4. Prop-holding test - hold_front + payslip",
                  "hands and prop layer cleanly; the prop stays below face_box")
    sheet.row([
        {"look": JESSA_V2, "expression": "neutral",
         "label": "hold_front + payslip", "hand_pose": "hold_front",
         "prop": ("payslip", "PAYSLIP")},
    ], head_px=290, label_size=22)

    sheet.section("4b. Sleeve and mitten edge shadow - hold_side + payslip",
                  "the inner-edge stroke keeps the arm and hand clear of the torso")
    sheet.row([
        {"look": MARCO_V2, "expression": "neutral",
         "label": "hold_side + payslip", "hand_pose": "hold_side",
         "prop": ("payslip", "PAYSLIP")},
    ], head_px=260, label_size=22)

    sheet.section("5. Phone-size readability - full close-up vs 25%",
                  "hair, brows and eyes must still read when small")
    sheet.phone_row([
        (JESSA_V2, "neutral", "Jessa neutral"),
        (JESSA_V2, "suspicious", "Jessa suspicious"),
        (MARCO_V2, "neutral", "Marco neutral"),
        (MARCO_V2, "suspicious", "Marco suspicious"),
    ], full_px=260, small_px=65)

    sheet.section("6. Version comparison - Jessa v1 vs v2",
                  "v1 stays exactly as shipped; v2 adds hair, brows, eyes, "
                  "accessories and sleeve shadow")
    sheet.row([
        {"look": JESSA_V1, "expression": "neutral",
         "label": "design_version 1 (legacy)"},
        {"look": JESSA_V2, "expression": "neutral",
         "label": "design_version 2 (default)"},
    ], head_px=260, label_size=22)

    sheet.section("7. Eye and brow close-ups",
                  "half_lidded vs teary, and asymmetric suspicious/worried brows")
    sheet.row([
        {"look": JESSA_V2, "expression": "tired", "label": "Jessa tired",
         "head_only": True},
        {"look": JESSA_V2, "expression": "crying", "label": "Jessa crying",
         "head_only": True},
        {"look": MARCO_V2, "expression": "suspicious",
         "label": "Marco suspicious", "head_only": True},
        {"look": MARCO_V2, "expression": "neutral", "label": "Marco neutral",
         "head_only": True},
    ], head_px=270, label_size=20)

    # Current story cast: teary eyes and the jacket cutaway at close-up size.
    cast_path = os.path.join(ROOT, "output", "ang-jacket-mo", "plans",
                             "cast.json")
    if os.path.isfile(cast_path):
        with open(cast_path, encoding="utf-8-sig") as fh:
            cast = json.load(fh)
        nica = dict(cast["characters"]["Nica"]["look"])
        bea = dict(cast["characters"]["Bea"]["look"])
        nica["design_version"] = 2
        bea["design_version"] = 2

        sheet.section("8. Ang Jacket Mo - teary eyes at close-up",
                      "normal eyes, thin water crescent and small outer drops; "
                      "no blue ring")
        sheet.row([
            {"look": nica, "expression": "crying",
             "label": "Nica crying (teary)", "head_only": True},
            {"look": bea, "expression": "crying",
             "label": "Bea crying (teary)", "head_only": True},
        ], head_px=520, label_size=22)

        sheet.section("9. Ang Jacket Mo - jacket cutaway",
                      "flat lapels, zipper, chest pocket and safety pin")
        top = sheet.y
        prop, _label_box = backgrounds.prop_sprite("jacket", None, 700)
        x = MARGIN + 32
        y = top + 12
        sheet.d.rounded_rectangle(
            [MARGIN - 22, top - 8, WIDTH - MARGIN + 22,
             y + prop.height + 28], radius=16, fill=PANEL,
            outline=BORDER, width=2)
        sheet.paste(prop, x, y)
        sheet.d.text((x + prop.width + 42, y + 30), "jacket prop",
                     font=font(28, True), fill=INK)
        sheet.d.text((x + prop.width + 42, y + 72),
                     "navy body, flat lapel flaps, zipper teeth,",
                     font=font(20), fill=MUTED)
        sheet.d.text((x + prop.width + 42, y + 100),
                     "chest pocket outline and safety pin",
                     font=font(20), fill=MUTED)
        sheet.y = y + prop.height + 46

    final = sheet.img.crop((0, 0, WIDTH, min(HEIGHT, int(sheet.y + 50))))
    final.convert("RGB").save(OUT, "PNG")
    print("wrote %s (%dx%d)" % (os.path.relpath(OUT, ROOT),
                                final.width, final.height))


if __name__ == "__main__":
    main()
