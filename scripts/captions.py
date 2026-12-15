"""On-frame typography: title bar, dialogue captions, hook, scene labels,
end card. Drawn into the 1080x1920 frame, so no libass font gamble and the
same pixels are measured by QC.

Safe area: 90 px from the left/top/right, 150 px from the right in the lower
half, and everything above the bottom 360 px (TikTok/Reels UI).
"""

import math
import os
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import story_schema as schema

W, H = schema.FRAME_W, schema.FRAME_H
SAFE_L, SAFE_T, SAFE_R = 90, 90, 90
SAFE_B = 360
SAFE_R_LOWER = 150

YELLOW = (255, 212, 59)
WHITE = (255, 255, 255)
INK = (18, 16, 24)
PANEL = (22, 14, 30, 210)

FONT_PATHS = (
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-ExtraBold.ttf"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-Bold.ttf"),
    "arialbd.ttf", "segoeuib.ttf", "impact.ttf",
)
FONT_REGULAR_PATHS = (
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-Regular.ttf"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-Medium.ttf"),
    "segoeui.ttf", "arial.ttf", "segoeuib.ttf",
)
FONT_NARRATION_PATHS = (
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-ExtraBoldItalic.ttf"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-BoldItalic.ttf"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                 "Fonts", "Montserrat-Italic.ttf"),
    "arialbi.ttf", "ariali.ttf", "segoeuiz.ttf", "segoeuii.ttf",
    "arialbd.ttf",
)
NARRATION = (248, 240, 218)
SOFT_GOLD = (255, 224, 160)

_FONTS = {}
_FONTS_REGULAR = {}
_FONTS_NARRATION = {}


def font(size):
    size = max(10, int(size))
    if size in _FONTS:
        return _FONTS[size]
    chosen = None
    for path in FONT_PATHS:
        try:
            chosen = ImageFont.truetype(path, size)
            break
        except (OSError, ValueError):
            continue
    if chosen is None:
        chosen = ImageFont.load_default()
    _FONTS[size] = chosen
    return chosen


def font_regular(size):
    """Lighter weight for the BIDA's inner-voice captions."""
    size = max(10, int(size))
    if size in _FONTS_REGULAR:
        return _FONTS_REGULAR[size]
    chosen = None
    for path in FONT_REGULAR_PATHS:
        try:
            chosen = ImageFont.truetype(path, size)
            break
        except (OSError, ValueError):
            continue
    if chosen is None:
        chosen = font(size)
    _FONTS_REGULAR[size] = chosen
    return chosen


def font_narration(size):
    """Bold italic, visibly different from dialogue; soft-cream captions."""
    size = max(10, int(size))
    if size in _FONTS_NARRATION:
        return _FONTS_NARRATION[size]
    chosen = None
    for path in FONT_NARRATION_PATHS:
        try:
            chosen = ImageFont.truetype(path, size)
            break
        except (OSError, ValueError):
            continue
    if chosen is None:
        chosen = font(size)
    _FONTS_NARRATION[size] = chosen
    return chosen


def text_width(fnt, text):
    d = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    return d.textlength(text, font=fnt)


def wrap(text, fnt, max_w):
    words = text.split()
    lines, current = [], ""
    for word in words:
        trial = (current + " " + word).strip()
        if not current or text_width(fnt, trial) <= max_w:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def draw_line(draw, xy, text, fnt, fill, anchor="mm"):
    x, y = xy
    draw.text((x + 5, y + 7), text, font=fnt, fill=(8, 5, 12),
              anchor=anchor, stroke_width=6, stroke_fill=(8, 5, 12))
    draw.text((x, y), text, font=fnt, fill=fill, anchor=anchor,
              stroke_width=6, stroke_fill=INK)


def panel(draw, box, radius=26, fill=PANEL):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def easing(t, dur=0.22):
    if dur <= 0:
        return 1.0
    u = max(0.0, min(1.0, t / dur))
    return u * u * (3 - 2 * u)


class Captioner:
    def __init__(self, story, part, venues, duration, lines=None):
        self.story = story
        self.part = part
        self.venues = venues or {}
        self.duration = duration
        self.lines = {line.get("line_id"): line for line in (lines or [])}
        self.title = (story.title or "").upper()
        self.hook = story.hook or ""
        self.story_format = int(getattr(story, "story_format", 1) or 1)
        self.end_card = (getattr(story, "end_card", "") or "").lower()
        if self.end_card not in ("minimal", "full", "off"):
            self.end_card = "minimal" if self.story_format >= 2 else "full"
        self.violations = []
        self._seen = set()
        self._boxes = []

    def _add_box(self, kind, box, text=""):
        self._boxes.append({"kind": kind, "box": tuple(box), "text": text})

    # -- public ---------------------------------------------------------
    def draw(self, frame, t, item, words, venue_start, is_last, cta_text):
        self._boxes = []
        draw = ImageDraw.Draw(frame)
        if is_last:
            end = float(item.get("end") or 0.0)
            trigger = (0.25 if self.story_format >= 2
                       and self.end_card == "minimal" else 1.0)
            if t >= end + trigger:
                self._end_card(frame, draw, cta_text, t, end)
                return self._boxes
        self._title_bar(draw)
        hook_active = item.get("index") == 0 and bool(self.hook)
        if hook_active and t <= float(item.get("end") or 3.0) + 0.4:
            self._hook(frame, draw, t, item)
        else:
            self._scene_label(draw, t, venue_start, item)
            self._dialogue(frame, draw, t, words)
        return self._boxes

    def report(self):
        return self.violations

    # -- parts ----------------------------------------------------------
    def _title_bar(self, draw):
        label = "%s  •  PART %d" % (self.title, self.part)
        size = 34
        fnt = font(size)
        tw = text_width(fnt, label)
        x, y = W / 2, 124
        box = [x - tw / 2 - 26, y - 30, x + tw / 2 + 26, y + 30]
        panel(draw, box, radius=24)
        draw.text((x, y), label, font=fnt, fill=(245, 239, 230), anchor="mm")
        self._add_box("title", box, label)

    def _hook(self, frame, draw, t, item):
        if t > float(item.get("end") or 3.0) + 0.4:
            return
        size = 54
        fnt = font_narration(size)
        lines = wrap(self.hook, fnt, W - 2 * SAFE_L)
        while len(lines) > 3 and size > 36:
            size -= 4
            fnt = font_narration(size)
            lines = wrap(self.hook, fnt, W - 2 * SAFE_L)
        total = len(lines) * (size + 14)
        # Upper third, above the faces, with a dark backing so it never sits
        # directly on a face.
        y = max(SAFE_T + 72, H * 0.170 - total / 2)
        pad_x, pad_y = 30, 18
        widest = max(text_width(fnt, line) for line in lines)
        box = [W / 2 - widest / 2 - pad_x, y - pad_y,
               W / 2 + widest / 2 + pad_x, y + total + pad_y]
        panel(draw, box, radius=24, fill=(12, 9, 18, 214))
        for i, line in enumerate(lines):
            draw_line(draw, (W / 2, y + i * (size + 14) + size * 0.45), line,
                      fnt, NARRATION)
        self._add_box("hook", box, self.hook)

    def _scene_label(self, draw, t, venue_start, item):
        if t - venue_start > 2.0:
            return
        venue = self.venues.get(item.get("beat", {}).get("venue")) or {}
        label = venue.get("label") or item.get("beat", {}).get("venue") or ""
        mood = item.get("beat", {}).get("mood")
        suffix = {"gabi": "9:00 PM", "day": "Umaga", "hapon": "Hapon",
                  "tension": "9:00 PM", "blackout": "9:00 PM",
                  "red": "REC", "pov_lamp": "9:00 PM",
                  "flashback": "Alaala"}.get(mood, "")
        text = ("%s — %s" % (label, suffix)) if suffix else str(label)
        text = " ".join(text.split()[:5])
        size = 48
        fnt = font(size)
        tw = text_width(fnt, text)
        x = SAFE_L + tw / 2 + 28
        y = SAFE_T + 128
        box = [x - tw / 2 - 28, y - 34, x + tw / 2 + 28, y + 34]
        panel(draw, box, radius=24, fill=(14, 10, 20, 220))
        draw.text((x, y), text, font=fnt, fill=(240, 232, 220), anchor="mm")
        self._add_box("scene_label", box, text)

    def _dialogue(self, frame, draw, t, words):
        if not words:
            return
        chunk = None
        for group in chunk_words(words):
            start = group[0]["s"]
            end = group[-1]["e"] + 0.06
            if start - 0.05 <= t <= end:
                chunk = group
                break
        if not chunk:
            return
        line_id = chunk[0].get("line_id")
        line = self.lines.get(line_id) or {}
        narration = (line.get("speaker") or "").upper() == "NARRATOR"
        line_words = [w for w in words if w.get("line_id") == line_id]
        start_t, end_t = chunk[0]["s"], chunk[-1]["e"]
        idxs = [i for i, w in enumerate(line_words)
                if w["s"] >= start_t - 1e-3 and w["e"] <= end_t + 1e-3]
        start_i = min(idxs) if idxs else 0
        end_i = (max(idxs) + 1) if idxs else len(line_words)
        tokens = (line.get("text") or "").split()
        if tokens and line_words:
            n_t = float(len(line_words))
            n_o = float(len(tokens))
            o_start = int(round(start_i * n_o / n_t))
            o_end = int(round(end_i * n_o / n_t))
            o_end = max(o_start + 1, min(len(tokens), o_end))
            display = tokens[o_start:o_end]
        else:
            display = [w["w"] for w in chunk]
        joined = " ".join(display)
        size = 76 if not narration else 74
        fnt = font_narration(size) if narration else font(size)
        max_w = 2 * (W / 2 - SAFE_R_LOWER)
        while size > 44 and text_width(fnt, joined) > max_w:
            size -= 4
            fnt = (font_narration(size) if narration else font(size))
        if text_width(fnt, joined) > max_w:
            lines = wrap(joined, fnt, max_w)
        else:
            lines = [joined]

        current_i = None
        for i, w in enumerate(line_words):
            if w["s"] - 0.02 <= t <= w["e"] + 0.02:
                current_i = i
                break
        if current_i is None:
            current_i = max(0, end_i - 1)
        span = max(1, end_i - start_i - 1)
        local = (current_i - start_i) / float(span)
        if display:
            idx = int(round(local * (len(display) - 1)))
            idx = max(0, min(len(display) - 1, idx))
            current = display[idx]
        else:
            current = chunk[-1]["w"]

        pop = easing(t - chunk[0]["s"], 0.10)
        scale = 0.90 + 0.10 * pop
        fnt = font_narration(size * scale) if narration else font(size * scale)
        line_h = size * 1.40
        base_y = H - SAFE_B - size * 0.78 - (len(lines) - 1) * line_h
        clean_current = current.strip(".,!?;:\"'").lower()
        for i, line_text in enumerate(lines):
            y = base_y + i * line_h
            box = self._words(draw, line_text, fnt, y, clean_current,
                              narration)
            if box:
                self._add_box("narration_caption" if narration else "caption",
                              box, line_text)

    def _words(self, draw, line, fnt, y, current, narration=False):
        words = line.split()
        widths = [text_width(fnt, w) for w in words]
        space = text_width(fnt, " ")
        total = sum(widths) + space * max(0, len(words) - 1)
        x = W / 2 - total / 2
        left = x
        for word, width in zip(words, widths):
            clean = word.strip(".,!?;:\"'").lower()
            if clean == current:
                color = SOFT_GOLD if narration else YELLOW
            else:
                color = NARRATION if narration else WHITE
            draw_line(draw, (x, y), word, fnt, color, anchor="lm")
            self._measure(draw, (x + width / 2, y), word, fnt, y)
            x += width + space
        return (left, y - fnt.size * 0.65, x - space, y + fnt.size * 0.65)

    def _measure(self, draw, xy, text, fnt, y):
        tw = text_width(fnt, text)
        half = tw / 2
        left, right = xy[0] - half, xy[0] + half
        top, bottom = y - fnt.size * 0.65, y + fnt.size * 0.65
        right_limit = W - (SAFE_R_LOWER if y > H / 2 else SAFE_R)
        if (left < SAFE_L or right > right_limit or top < SAFE_T
                or bottom > H - SAFE_B):
            key = (text, int(left), int(right), int(top), int(bottom))
            if key not in self._seen:
                self._seen.add(key)
                self.violations.append({"text": text, "l": round(left, 1),
                                        "r": round(right, 1),
                                        "t": round(top, 1),
                                        "b": round(bottom, 1)})

    def _end_card(self, frame, draw, cta_text, t, end=None):
        if self.story_format >= 2:
            if self.end_card == "off":
                return
            if self.end_card == "minimal":
                self._minimal_end_card(frame, draw, t, end)
                return
        self._full_end_card(frame, draw, cta_text, t)

    def _minimal_end_card(self, frame, draw, t, end=None):
        overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rectangle([0, 0, W, H], fill=(8, 5, 12, 96))
        frame.paste(overlay, (0, 0), overlay)

        # The pill holds for about 2 seconds, then the dimmed frame stays.
        if end is not None and t - end > 2.60:
            return

        label = "Katapusan" if self.part >= 5 else "Part %d" % (self.part + 1)
        fnt = font(52)
        tw = text_width(fnt, label)
        pad_x, pad_y = 42, 20
        cx, cy = W / 2, H * 0.74
        top = cy - fnt.size / 2 - pad_y
        bottom = cy + fnt.size / 2 + pad_y
        box = [cx - tw / 2 - pad_x, top, cx + tw / 2 + pad_x, bottom]
        panel(draw, box, radius=int((bottom - top) / 2), fill=(8, 5, 12, 214))
        draw.text((cx, cy), label, font=fnt, fill=(248, 240, 218), anchor="mm")
        self._add_box("end_pill", box, label)

    def _full_end_card(self, frame, draw, cta_text, t):
        overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rectangle([0, 0, W, H], fill=(8, 5, 12, 205))
        frame.paste(overlay, (0, 0), overlay)

        # Opaque dark panel: the title/follow message never sits on a face.
        panel(draw, [W * 0.07, H * 0.44, W * 0.93, H * 0.70],
              radius=36, fill=(8, 5, 12, 238))

        if self.part >= 5:
            line1 = "I-COMMENT KUNG ANO ANG GAGAWIN MO"
        else:
            line1 = "ABANGAN ANG PART %d" % (self.part + 1)
        fnt = font(68)
        while text_width(fnt, line1) > W * 0.80 and fnt.size > 42:
            fnt = font(fnt.size - 4)
        draw_line(draw, (W / 2, H * 0.52), line1, fnt, (248, 240, 218))
        self._add_box("end_title",
                      (W / 2 - text_width(fnt, line1) / 2,
                       H * 0.52 - fnt.size * 0.75,
                       W / 2 + text_width(fnt, line1) / 2,
                       H * 0.52 + fnt.size * 0.75), line1)

        line2 = "i-follow para hindi mo ma-miss"
        fnt2 = font(40)
        draw_line(draw, (W / 2, H * 0.60), line2, fnt2, WHITE)
        self._add_box("end_sub",
                      (W / 2 - text_width(fnt2, line2) / 2,
                       H * 0.60 - fnt2.size * 0.75,
                       W / 2 + text_width(fnt2, line2) / 2,
                       H * 0.60 + fnt2.size * 0.75), line2)

        labels = ("LIKE", "FOLLOW", "COMMENT")
        bw, bh, gap = 240, 92, 24
        total = len(labels) * bw + (len(labels) - 1) * gap
        x0 = (W - total) / 2
        y0 = H * 0.72
        colors = ((224, 58, 58), (58, 140, 224), (232, 178, 62))
        for i, label in enumerate(labels):
            x = x0 + i * (bw + gap)
            bounce = 5 * math.sin(t * 6.5 + i * 1.9)
            panel(draw, [x, y0 + bounce, x + bw, y0 + bh + bounce], radius=46,
                  fill=colors[i] + (255,))
            draw.text((x + bw / 2, y0 + bh / 2 + bounce), label, font=font(38),
                      fill=(255, 255, 255), anchor="mm",
                      stroke_width=3, stroke_fill=INK)
            self._add_box("button",
                          (x, y0 + bounce, x + bw, y0 + bh + bounce), label)


def chunk_words(words):
    out, cur = [], []
    for word in words:
        if cur and word.get("line_id") != cur[-1].get("line_id"):
            out.append(cur)
            cur = []
        elif cur and float(word["s"]) - float(cur[-1]["e"]) > 0.30:
            out.append(cur)
            cur = []
        cur.append(word)
        text = " ".join(w["w"] for w in cur)
        ends = bool(re.search(r"[.!?,;:]$", word["w"]))
        if len(cur) >= 3 or len(text) >= 16 or ends:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out
