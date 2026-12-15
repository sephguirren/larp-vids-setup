"""2D renderer: beats in, raw RGB frames out to ffmpeg.

    python scripts/render_2d.py --part 1

1080x1920, 30 fps. Layers render at 1.5x for camera supersampling, are cropped
with parallax (far 40%, cast 100%, foreground 130%), then downsampled once to
1080. Characters act: breathing, randomized blinks, head tilt and gaze, shock
squash, listener reactions, three-level talking mouths. Every shot moves.
"""

import argparse
import ctypes
import ctypes.wintypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

import backgrounds
import camera
import captions
import characters
import effects
import qc
import story_schema as schema

WIDTH, HEIGHT, FPS = schema.FRAME_W, schema.FRAME_H, schema.FPS
SS = schema.SCENE_SCALE

MAX_SPRITES = 6
BLINK_SECONDS = 0.11
DEFAULT_HEAD = 0.54
MOUTH_LEVELS = (0.16, 0.42, 0.68)  # thresholds for levels 1, 2, 3


def log(msg):
    print("[render] %s" % msg, flush=True)


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ffmpeg not found in PATH")
    return exe


def peak_memory_mb():
    try:
        class Counter(ctypes.Structure):
            _fields_ = [("cb", ctypes.wintypes.DWORD),
                        ("PageFaultCount", ctypes.wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        counter = Counter()
        counter.cb = ctypes.sizeof(Counter)
        fn = ctypes.windll.kernel32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(Counter),
                       ctypes.wintypes.DWORD]
        fn.restype = ctypes.wintypes.BOOL
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if not fn(handle, ctypes.byref(counter), counter.cb):
            return 0.0
        return counter.PeakWorkingSetSize / (1024.0 * 1024.0)
    except Exception:  # noqa: BLE001 - logging must never break a render
        return 0.0


def seed_of(name):
    return int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:12], 16)


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def effect_list(beat):
    out = []
    for entry in beat.get("effects") or []:
        if isinstance(entry, dict):
            out.append(entry)
        elif isinstance(entry, str):
            out.append({"type": entry})
    return out


# ---------------------------------------------------------------------------
# timeline
# ---------------------------------------------------------------------------
def timeline(plan, timing):
    beats = plan.get("beats") or []
    lines = {line["line_id"]: line for line in timing.get("lines", [])}
    duration = float(timing.get("duration") or 0.0)
    out = []
    venue = None
    venue_start = 0.0
    for i, beat in enumerate(beats):
        line = lines.get(beat.get("line_id")) or {}
        start = float(line.get("start", 0.0))
        end = float(line.get("end", start))
        if beat.get("venue") != venue:
            venue = beat.get("venue")
            venue_start = start
        out.append({"index": i, "beat": beat, "line": line, "start": start,
                    "end": end, "venue_start": venue_start})
    for i, item in enumerate(out):
        nxt = out[i + 1]["start"] if i + 1 < len(out) else duration
        item["until"] = max(nxt, item["end"])
    return out, duration


def beat_at(items, t):
    current = items[0] if items else None
    for item in items:
        if item["start"] <= t:
            current = item
        else:
            break
    return current


def mouth_level(item, name, t):
    if not item or item["beat"].get("speaker") != name:
        return 0
    env = item.get("line", {}).get("envelope") or []
    if not env:
        return 0
    idx = int((t - item["start"]) * FPS)
    if idx < 0 or idx >= len(env):
        return 0
    value = env[idx]
    level = 0
    for i, threshold in enumerate(MOUTH_LEVELS):
        if value >= threshold:
            level = i + 1
    return level


def blink_at(name, t):
    seed = seed_of(name)
    period = 2.5 + (seed % 25) / 10.0
    phase = (seed % 997) / 997.0
    local = (t + phase * period) % period
    if local < BLINK_SECONDS:
        return True
    if seed % 3 == 0 and 0.18 < local < 0.18 + BLINK_SECONDS:
        return True
    return False


# ---------------------------------------------------------------------------
# sprites
# ---------------------------------------------------------------------------
class Sprites:
    def __init__(self):
        self.cache = {}
        self.built = 0

    def begin_shot(self):
        # Keep the sprite cache across shots: the same face and expression
        # recur constantly, and MAX_SPRITES bounds memory.
        return

    def get(self, name, look, expression, level, blink, head_px, head_only,
            gaze, tilt=0.0, dim=False, pose="stand", hand_pose="none",
            walk_phase=0.0, torso_only=False, hand_scale=1.0):
        head_key = max(64, int(round(head_px / 16.0)) * 16)
        tilt_key = int(round(tilt / 2.0)) * 2
        walk_key = int(round(walk_phase * 8.0)) % 8 if pose == "walk" else 0
        key = (name, expression, level, bool(blink), head_key, bool(head_only),
               round(gaze[0] * 2) / 2.0, round(gaze[1] * 2) / 2.0, tilt_key,
               dim, pose, hand_pose, walk_key, bool(torso_only),
               round(hand_scale, 2),
               tuple(sorted(look.get("accessories") or ())))
        sprite = self.cache.get(key)
        if sprite is not None:
            return sprite
        if len(self.cache) >= MAX_SPRITES:
            self.cache.clear()
        sprite = characters.draw(look, expression, mouth_level=level,
                                 blink=blink, head_px=head_key,
                                 head_only=head_only, gaze=gaze,
                                 tilt=tilt_key, pose=pose,
                                 hand_pose=hand_pose,
                                 walk_phase=walk_key / 8.0,
                                 torso_only=torso_only,
                                 hand_scale=hand_scale)
        if dim:
            rgba = sprite[0].copy()
            rgba = ImageEnhance.Brightness(rgba).enhance(0.82)
            meta = dict(sprite[2])
            if meta.get("hands") is not None:
                meta["hands"] = ImageEnhance.Brightness(
                    meta["hands"]).enhance(0.82)
            sprite = (rgba, sprite[1], meta)
        self.cache[key] = sprite
        self.built += 1
        return sprite


def transform(sprite, head_center, sx, sy, meta=None):
    img, (hx, hy) = sprite, head_center
    if abs(sx - 1.0) > 0.02 or abs(sy - 1.0) > 0.02:
        nw = max(1, int(img.width * sx))
        nh = max(1, int(img.height * sy))
        img = img.resize((nw, nh), Image.Resampling.BILINEAR)
        hx, hy = hx * sx, hy * sy
        if meta:
            meta = dict(meta)
            hands = meta.get("hands")
            if hands is not None:
                meta["hands"] = hands.resize(
                    (max(1, int(hands.width * sx)),
                     max(1, int(hands.height * sy))),
                    Image.Resampling.BILINEAR)
            if meta.get("prop_anchor"):
                ax, ay = meta["prop_anchor"]
                meta["prop_anchor"] = (ax * sx, ay * sy)
            face = meta.get("face_box")
            if face:
                meta["face_box"] = (face[0] * sx, face[1] * sy,
                                    face[2] * sx, face[3] * sy)
            meta["head_center"] = (hx, hy)
    else:
        meta = dict(meta) if meta else None
    return img, (hx, hy), meta


# ---------------------------------------------------------------------------
# acting
# ---------------------------------------------------------------------------
def acting(name, t, item, expression, speaker, speaker_x, char_x, head_px):
    seed = seed_of(name)
    phase = (seed % 628) / 100.0
    breath = math.sin(t * (2 * math.pi / 3.0) + phase)
    sx = 1.0
    sy = 1.0
    ox = 0.0
    oy = head_px * 0.004 * breath
    tilt = 0.0

    age = t - item["start"]
    if expression == "shocked" and age < 0.16:
        u = age / 0.16
        squash = 1.0 - 0.12 * math.sin(u * math.pi)
        sx *= 1.0 + (1.0 - squash)
        sy *= squash
    if expression == "shocked" and age < 0.30:
        oy -= head_px * 0.05 * math.sin(min(1.0, age / 0.30) * math.pi)
    if expression in ("nervous", "embarrassed", "sad", "crying", "tired"):
        sx *= 0.985
        sy *= 0.985
        oy += head_px * 0.01
        away = -1.0 if char_x >= 0.5 else 1.0
        ox += away * head_px * 0.008
    if expression in ("angry", "smug"):
        sx *= 1.015
        sy *= 1.015
        toward = 1.0 if char_x >= 0.5 else -1.0
        ox += toward * head_px * 0.010

    question = (item["beat"].get("text") or "").strip().endswith("?")
    if expression == "suspicious" or question:
        tilt = 4.0
    elif expression in ("nervous", "embarrassed"):
        tilt = -2.0

    if name == speaker:
        gaze = (0.0, 0.0)
    else:
        dx = max(-0.35, min(0.35, (speaker_x - char_x) * 1.4))
        gaze = (dx, 0.05)
    return sx, sy, ox, oy, tilt, gaze


# ---------------------------------------------------------------------------
# frame
# ---------------------------------------------------------------------------
def final_point(scene_xy, box):
    """Scene pixel -> final frame pixel for a parallax crop box."""
    sx, sy = scene_xy
    left, top, right, bottom = box
    return ((sx - left) * WIDTH / float(right - left),
            (sy - top) * HEIGHT / float(bottom - top))


def paste(canvas, img, x, y):
    x, y = int(round(x)), int(round(y))
    sx = max(0, -x)
    sy = max(0, -y)
    dx = max(0, x)
    dy = max(0, y)
    w = min(img.width - sx, canvas.width - dx)
    h = min(img.height - sy, canvas.height - dy)
    if w <= 0 or h <= 0:
        return
    if sx or sy or w != img.width or h != img.height:
        img = img.crop((sx, sy, sx + w, sy + h))
    canvas.paste(img, (dx, dy), img)


EFFECT_SIZE = {
    "sweat_drop": 0.34, "tears": 0.70, "blush": 0.62,
    "anger_vein": 0.36, "exclaim": 0.50, "question": 0.50,
    "sparkle": 0.46, "prop_glow": 1.20, "label": 0.95,
}

FACE_FLOOR = {"CU": 0.30, "MED": 0.30, "OTS": 0.30, "POV": 0.25}


def dutch_cover(img, angle_deg):
    """Rotate the scene and crop back to size with no empty corners.

    The source is enlarged by the cover factor for the tilt, rotated with an
    expanded canvas, then centre-cropped. Scenes are rotated; captions are
    drawn after this call so text stays upright.
    """
    if abs(angle_deg) < 0.05:
        return img
    w, h = img.size
    angle = math.radians(abs(angle_deg))
    need_w = w * math.cos(angle) + h * math.sin(angle)
    need_h = w * math.sin(angle) + h * math.cos(angle)
    scale = max(1.0, need_w / float(w), need_h / float(h))
    big = img.resize((int(math.ceil(w * scale)), int(math.ceil(h * scale))),
                     Image.Resampling.BILINEAR)
    big = big.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)
    left = max(0, (big.width - w) // 2)
    top = max(0, (big.height - h) // 2)
    return big.crop((left, top, left + w, top + h))


class Renderer:
    def __init__(self, story, part, plan, timing, look, venues):
        self.story = story
        self.part = part
        self.plan = plan
        self.timing = timing
        self.look = look
        self.venues = venues
        self.items, self.duration = timeline(plan, timing)
        self.words = timing.get("words") or []
        self.captioner = captions.Captioner(story, part, venues, self.duration,
                                            timing.get("lines") or [])
        self.vignette = backgrounds.vignette((WIDTH, HEIGHT))
        self.prev_frame = None
        self.qc = {"face_too_small": [], "static_runs": [], "text": [],
                   "prop_face": [], "text_overlap": [], "text_cropped": [],
                   "establishing": [], "ots_overlap": [], "dutch": [],
                   "shot_fallback": []}
        self._est_seen = set()
        self._shot_warnings = set()
        self._dutch_seen = set()
        self._prop_face_seen = set()
        self._text_overlap_seen = set()
        self._text_crop_seen = set()
        self._hash = None
        self._hash_since = 0.0

    def _spec(self, venue_id):
        return self.venues.get(venue_id) or schema.derive_venue(venue_id)

    def _look_for(self, name, beat=None):
        """Apply part schedules and optional per-beat accessory overrides."""
        look = self.look.get(name)
        if not look:
            return None
        out = dict(look)
        acc = list(out.get("accessories") or ())
        schedule = out.get("accessory_schedule") or {}
        for tag, rule in schedule.items():
            try:
                from_part = int(rule.get("from_part") or 1)
            except (TypeError, ValueError):
                from_part = 1
            if self.part >= from_part:
                if tag not in acc:
                    acc.append(tag)
            elif tag in acc:
                acc.remove(tag)
        if beat:
            overrides = beat.get("accessories") or {}
            if name in overrides:
                acc = list(overrides[name] or [])
            adds = (beat.get("accessory_add") or {}).get(name) or []
            removes = (beat.get("accessory_remove") or {}).get(name) or []
            for tag in adds:
                if tag not in acc:
                    acc.append(tag)
            acc = [tag for tag in acc if tag not in removes]
        out["accessories"] = acc
        return out

    def render_frame(self, t, frame_index, sprites):
        item = beat_at(self.items, t)
        beat = item["beat"]
        venue_id = beat.get("venue") or "bahay_sampalok"
        establish_venue_id = venue_id
        mood = beat.get("mood") or "gabi"
        raw_shot = beat.get("shot", "CU")
        base_shot, warning = schema.resolve_shot(raw_shot)
        if warning:
            key = ("base", beat.get("beat"), str(raw_shot))
            if key not in self._shot_warnings:
                self._shot_warnings.add(key)
                self.qc["shot_fallback"].append(
                    {"beat": beat.get("beat"), "shot": raw_shot,
                     "used": base_shot, "warning": warning})
                log("beat %s: %s" % (beat.get("beat"), warning))
        est_seconds = float(beat.get("establish_seconds") or 0.0)
        shot = base_shot
        if (est_seconds and base_shot == "ESTABLISH"
                and (t - item["start"]) >= est_seconds):
            shot, warning = schema.resolve_shot(beat.get("after_shot") or "CU")
            venue_id = beat.get("after_venue") or venue_id
            if warning:
                key = ("after", beat.get("beat"), str(beat.get("after_shot")))
                if key not in self._shot_warnings:
                    self._shot_warnings.add(key)
                    self.qc["shot_fallback"].append(
                        {"beat": beat.get("beat"), "shot": beat.get("after_shot"),
                         "used": shot, "warning": warning})
                    log("beat %s: %s" % (beat.get("beat"), warning))
        cam_beat = beat if shot == base_shot else dict(beat, shot=shot)
        placed = camera.placements(shot, beat.get("subject") or [],
                                   beat.get("background_chars") or [])
        zoom, fx, fy = camera.camera_at(cam_beat, t - item["start"],
                                        max(0.1, item["until"] - item["start"]))
        mid_box = camera.film_box(zoom, fx, fy, 1.0)
        base_box = camera.film_box(zoom, fx, fy, 0.40)

        spec = self._spec(venue_id)
        frame = backgrounds.base(spec, mood).crop(base_box).resize(
            (WIDTH, HEIGHT), Image.Resampling.BOX)

        speaker = beat.get("speaker") or "NARRATOR"
        speaker_x = 0.5
        for name, x, _y, _h in placed:
            if name == speaker:
                speaker_x = x

        prop_ecu = bool(shot == "ECU" and beat.get("prop"))
        subject_name = (beat.get("subject") or [None])[0]
        pose = beat.get("pose") or "stand"
        hand_pose = beat.get("hand") or ("hold_front" if beat.get("prop") else "none")
        faces = {}
        prop_info = None
        if prop_ecu and subject_name and self.look.get(subject_name):
            look = self._look_for(subject_name, beat)
            age_scale = max(0.92, float(look.get("scale") or 1.0))
            head_px = 0.82 * WIDTH * zoom * age_scale
            expression = (beat.get("expressions") or {}).get(subject_name,
                                                             "neutral")
            sprite, _head, meta = sprites.get(
                subject_name, look, expression, 0, blink_at(subject_name, t),
                head_px, False, (0.0, 0.0), tilt=0.0, pose="stand",
                hand_pose=hand_pose, torso_only=True, hand_scale=1.7)
            prop_info = self._draw_prop_ecu(frame, item, meta, sprite, mid_box)
            by_name = {}
        else:
            by_name = {}
            listener = (camera.ots_listener(beat.get("subject") or [],
                                           beat.get("background_chars") or [])
                        if shot == "OTS" else None)
            face_name = (speaker if any(p[0] == speaker for p in placed)
                         else subject_name)
            if (base_shot == "ESTABLISH"
                    and beat.get("beat") not in self._est_seen):
                self._est_seen.add(beat.get("beat"))
                total = item["end"] - item["start"]
                seconds = min(est_seconds, total) if est_seconds else total
                self.qc["establishing"].append(
                    {"beat": beat.get("beat"),
                     "seconds": round(seconds, 2),
                     "venue": establish_venue_id, "shot": base_shot,
                     "characters": len(placed)})
            for name, px, py, head_fraction in placed:
                look = self._look_for(name, beat)
                if not look or name == listener:
                    continue
                age_scale = max(0.92, float(look.get("scale") or 1.0))
                head_px = head_fraction * WIDTH * zoom * age_scale
                char_hand = hand_pose if name == subject_name else "none"
                prop_worn = (isinstance(beat.get("prop"), dict)
                             and bool(beat["prop"].get("worn")))
                if (beat.get("prop") and name == subject_name
                        and char_hand == "none" and shot != "POV"
                        and not prop_worn):
                    char_hand = "hold_front"
                floor = FACE_FLOOR.get(shot)
                if (floor and name == face_name
                        and head_px / float(HEIGHT) < floor):
                    self.qc["face_too_small"].append(
                        {"beat": beat.get("beat"), "name": name,
                         "shot": shot,
                         "head": round(head_px / float(HEIGHT), 3)})
                expression = (beat.get("expressions") or {}).get(name, "neutral")
                level = mouth_level(item, name, t)
                sx, sy, ox, oy, tilt, gaze = acting(
                    name, t, item, expression, speaker, speaker_x, px, head_px)
                if char_hand != "none" or beat.get("prop"):
                    tilt = 0.0
                dim = name in (beat.get("background_chars") or [])
                sprite, (hx, hy), meta = sprites.get(
                    name, look, expression, level, blink_at(name, t), head_px,
                    head_only=(shot == "ECU"), gaze=gaze, tilt=tilt, dim=dim,
                    pose=pose, hand_pose=char_hand,
                    walk_phase=(t * 1.6 if pose == "walk" else 0.0))
                sprite, (hx, hy), meta = transform(sprite, (hx, hy), sx, sy,
                                                   meta)
                ax, ay = camera.scene_point(px + ox / float(WIDTH * zoom), py)
                fxp, fyp = final_point((ax, ay), mid_box)
                top = (fxp - hx, fyp - hy)
                paste(frame, sprite, top[0], top[1])
                by_name[name] = {"x": px, "y": py, "head": head_px,
                                 "top": top, "meta": meta,
                                 "hand_pose": char_hand}
                if meta and meta.get("face_box"):
                    fb = meta["face_box"]
                    faces[name] = (top[0] + fb[0], top[1] + fb[1],
                                   top[0] + fb[2], top[1] + fb[3])
            prop_info = (None if shot == "POV"
                         else self._draw_prop(frame, item, shot, placed,
                                              by_name, mid_box))

        self._draw_effects(frame, t, item, by_name, mid_box)

        # The vignette belongs to the camera, not the 130% foreground layer.
        # Shift only the foreground band; pasting the vignette shifted caused a
        # hard light/dark vertical seam when the focus was off-centre.
        front = backgrounds.front(spec, mood, (WIDTH, HEIGHT))
        fg_shift = int(round((fx - 0.5) * WIDTH * 0.9))
        frame.paste(front, (fg_shift, 0), front)
        frame.paste(self.vignette, (0, 0), self.vignette)
        if beat.get("parked_taxi"):
            self._draw_parked_taxi(frame)
        corner_prop = (beat.get("prop")
                       if isinstance(beat.get("prop"), dict) else None)
        if corner_prop and corner_prop.get("corner"):
            self._draw_corner_prop(frame, corner_prop)

        if shot == "OTS" and listener:
            self._draw_ots_listener(frame, item, sprites, t, placed,
                                    listener, faces.get(face_name), mid_box)

        if shot == "POV":
            prop_info = self._draw_pov_prop(frame, item, by_name, mid_box)

        if shot == "DUTCH":
            total = max(0.1, item["until"] - item["start"])
            u = max(0.0, min(1.0, (t - item["start"]) / total))
            direction = 1 if (item.get("index", 0) % 2 == 0) else -1
            angle = direction * 8.0 * math.sin(math.pi * u)
            frame = dutch_cover(frame, angle)
            if beat.get("beat") not in self._dutch_seen:
                self._dutch_seen.add(beat["beat"])
                self.qc["dutch"].append({"beat": beat["beat"],
                                         "max_angle": 8.0})

        frame = self._transition(frame, item, t)
        caption_boxes = self.captioner.draw(
            frame, t, item, self.words, item["venue_start"],
            item["index"] == len(self.items) - 1,
            beat.get("text") if item["index"] == len(self.items) - 1 else "")
        self._check_boxes(beat, faces, prop_info, prop_ecu, caption_boxes)
        return frame

    def _draw_parked_taxi(self, frame):
        """A simple parked-taxi back view with red tail lights at the curb."""
        d = ImageDraw.Draw(frame)
        w, h = frame.size
        top = int(h * 0.845)
        d.rectangle([0, int(h * 0.97), w, h], fill=(18, 16, 24))
        d.rounded_rectangle(
            [int(w * 0.32), top, int(w * 0.68), int(h * 1.02)],
            radius=int(w * 0.025), fill=(36, 32, 44),
            outline=(20, 16, 26), width=max(3, int(w * 0.004)))
        d.rounded_rectangle(
            [int(w * 0.37), top + int(h * 0.012),
             int(w * 0.63), top + int(h * 0.075)],
            radius=int(w * 0.012), fill=(52, 70, 96),
            outline=(20, 16, 26), width=max(2, int(w * 0.003)))
        d.rounded_rectangle(
            [int(w * 0.455), top - int(h * 0.028),
             int(w * 0.545), top - int(h * 0.002)],
            radius=int(w * 0.006), fill=(240, 210, 90),
            outline=(120, 90, 30), width=max(2, int(w * 0.002)))
        for x0 in (0.345, 0.615):
            d.rounded_rectangle(
                [int(w * x0), top + int(h * 0.09),
                 int(w * (x0 + 0.04)), top + int(h * 0.125)],
                radius=int(w * 0.008), fill=(220, 50, 50),
                outline=(120, 20, 20), width=max(2, int(w * 0.002)))
            d.rectangle(
                [int(w * (x0 + 0.008)), top + int(h * 0.098),
                 int(w * (x0 + 0.032)), top + int(h * 0.117)],
                fill=(255, 120, 110))
        d.rectangle(
            [int(w * 0.465), top + int(h * 0.115),
             int(w * 0.535), top + int(h * 0.145)],
            fill=(232, 224, 196), outline=(120, 110, 90),
            width=max(2, int(w * 0.002)))

    def _draw_ots_listener(self, frame, item, sprites, t, placed, listener,
                           speaker_face, mid_box):
        beat = item["beat"]
        look = self._look_for(listener, beat)
        if not look:
            return
        spot = next((p for p in placed if p[0] == listener), None)
        if not spot:
            return
        _name, px, py, head_fraction = spot
        age_scale = max(0.92, float(look.get("scale") or 1.0))
        head_px = head_fraction * WIDTH * age_scale
        sprite, (hx, hy), meta = characters.draw_back(
            look, head_px=int(round(head_px)))
        sprite = ImageEnhance.Brightness(sprite).enhance(0.68)
        ax, ay = camera.scene_point(px, py)
        fxp, fyp = final_point((ax, ay), mid_box)
        top = (fxp - hx, fyp - hy)
        radius = head_px / 2.0
        head_box = (top[0] + hx - radius, top[1] + hy - radius,
                    top[0] + hx + radius, top[1] + hy + radius)
        if speaker_face and qc.boxes_intersect(head_box, speaker_face):
            # Lower the silhouette until its head clears the speaker's face.
            # The shoulders may overlap the speaker's body; only the face
            # matters, and moving outward would push the head off-frame.
            for _ in range(4):
                py += (speaker_face[3] - head_box[1] + 20) / float(HEIGHT)
                ax, ay = camera.scene_point(px, py)
                fxp, fyp = final_point((ax, ay), mid_box)
                top = (fxp - hx, fyp - hy)
                head_box = (top[0] + hx - radius, top[1] + hy - radius,
                            top[0] + hx + radius, top[1] + hy + radius)
                if not qc.boxes_intersect(head_box, speaker_face):
                    break
        paste(frame, sprite, top[0], top[1])
        if speaker_face and qc.boxes_intersect(head_box, speaker_face):
            self.qc["ots_overlap"].append(
                {"beat": beat.get("beat"), "listener": listener})
        return (top[0], top[1], top[0] + sprite.width, top[1] + sprite.height)

    def _draw_pov_prop(self, frame, item, by_name, mid_box):
        beat = item["beat"]
        prop = beat.get("prop") or {"kind": "phone", "label": None}
        if not isinstance(prop, dict):
            prop = {"kind": str(prop)}
        look = None
        for name in (beat.get("subject") or []):
            look = self._look_for(name, beat)
            if look:
                break
        size = int(max(120, 0.30 * WIDTH))
        sprite, label_box = backgrounds.prop_sprite(
            prop.get("kind") or "phone", prop.get("label"), size)
        cx = WIDTH * 0.5
        cy = HEIGHT * 0.82
        top = (cx - sprite.width / 2.0, cy - sprite.height / 2.0)
        prop_box = (top[0], top[1], top[0] + sprite.width,
                    top[1] + sprite.height)
        owner_face = None
        owner = next(iter(by_name.values()), None)
        if owner and owner.get("meta") and owner["meta"].get("face_box"):
            fb = owner["meta"]["face_box"]
            owner_face = (owner["top"][0] + fb[0], owner["top"][1] + fb[1],
                          owner["top"][0] + fb[2], owner["top"][1] + fb[3])
        if owner_face and qc.boxes_intersect(prop_box, owner_face):
            cy += owner_face[3] - prop_box[1] + 24
            top = (cx - sprite.width / 2.0, cy - sprite.height / 2.0)
            prop_box = (top[0], top[1], top[0] + sprite.width,
                        top[1] + sprite.height)
        paste(frame, sprite, top[0], top[1])
        if look:
            hands = characters.draw_pov_hands(look, (WIDTH, HEIGHT), prop_box)
            frame.paste(hands, (0, 0), hands)
        label_final = None
        if label_box:
            label_final = (top[0] + label_box[0], top[1] + label_box[1],
                           top[0] + label_box[2], top[1] + label_box[3])
        return {"owner": (beat.get("subject") or [None])[0], "box": prop_box,
                "label_box": label_final, "face_box": None,
                "kind": prop.get("kind")}

    def _corner_prop_geometry(self, prop):
        kind = prop.get("kind") or "candy_tin"
        scale = float(prop.get("size") or 0.10)
        size = int(max(48, scale * WIDTH))
        sprite, label_box = backgrounds.prop_sprite(
            kind, prop.get("label"), size)
        corner = str(prop.get("corner") or "").lower()
        if corner == "bottom_right":
            x_frac = 0.88
        elif corner == "bottom_center":
            x_frac = 0.50
        else:
            x_frac = 0.12
        x_frac = float(prop.get("corner_x") or x_frac)
        y_frac = float(prop.get("corner_y") or 0.75)
        cx, cy = WIDTH * x_frac, HEIGHT * y_frac
        top = (cx - sprite.width / 2.0, cy - sprite.height / 2.0)
        label_final = None
        if label_box:
            label_final = (top[0] + label_box[0], top[1] + label_box[1],
                           top[0] + label_box[2], top[1] + label_box[3])
        return kind, sprite, top, label_final

    def _draw_corner_prop(self, frame, prop):
        _kind, sprite, top, _label = self._corner_prop_geometry(prop)
        if prop.get("effect") == "glow":
            glow = effects.sprite("prop_glow", size=int(sprite.width * 1.5))
            cx = top[0] + sprite.width / 2.0
            cy = top[1] + sprite.height / 2.0
            paste(frame, glow, cx - glow.width / 2, cy - glow.height / 2)
        paste(frame, sprite, top[0], top[1])

    def _draw_prop(self, frame, item, shot, placed, by_name, mid_box):
        beat = item["beat"]
        if shot == "POV":
            return self._draw_pov_prop(frame, item, by_name, mid_box)
        if not beat.get("prop"):
            return None
        prop = (beat["prop"] if isinstance(beat["prop"], dict)
                else {"kind": str(beat["prop"])})
        worn = bool(prop.get("worn"))
        corner = str(prop.get("corner") or "").lower()
        if corner:
            # A small foreground prop in a screen corner, with no hand and no
            # character anchor. It is drawn after the foreground layer so it
            # can sit on the dashboard, but its box is returned here for QC.
            kind, sprite, top, label_final = self._corner_prop_geometry(prop)
            return {"owner": None,
                    "box": (top[0], top[1], top[0] + sprite.width,
                            top[1] + sprite.height),
                    "label_box": label_final, "face_box": None, "kind": kind}
        owner = (beat.get("subject") or [None])[0]
        info = by_name.get(owner) or next(iter(by_name.values()), None)
        if not info:
            return None
        meta = info.get("meta") or {}
        anchor = meta.get("prop_anchor")
        if anchor is None:
            px = info["top"][0] + info["head"] * 0.5
            py = info["top"][1] + info["head"] * 1.55
        else:
            px = info["top"][0] + anchor[0]
            py = info["top"][1] + anchor[1]
        factor = 0.36 if info.get("hand_pose") == "hold_side" else 0.44
        if prop.get("kind") == "bouquet":
            factor = 0.55
        min_size = 28 if prop.get("kind") in (
            "candy_tin", "candy", "small_box") else 48
        size = int(max(min_size, factor * info["head"]))
        sprite, label_box = backgrounds.prop_sprite(
            prop.get("kind"), prop.get("label"), size)
        top = (px - sprite.width / 2.0, py - sprite.height / 2.0)
        paste(frame, sprite, top[0], top[1])
        if prop.get("effect") == "glow":
            glow = effects.sprite("prop_glow", size=int(sprite.width * 1.5))
            paste(frame, glow, px - glow.width / 2, py - glow.height / 2)
        if meta.get("hands") is not None and (not worn or prop.get("hands")):
            paste(frame, meta["hands"], info["top"][0], info["top"][1])
        prop_box = (top[0], top[1], top[0] + sprite.width,
                    top[1] + sprite.height)
        label_final = None
        if label_box:
            label_final = (top[0] + label_box[0], top[1] + label_box[1],
                           top[0] + label_box[2], top[1] + label_box[3])
        face = None
        fb = meta.get("face_box")
        if fb:
            face = (info["top"][0] + fb[0], info["top"][1] + fb[1],
                    info["top"][0] + fb[2], info["top"][1] + fb[3])
        return {"owner": owner, "box": prop_box, "label_box": label_final,
                "face_box": face, "kind": prop.get("kind")}

    def _draw_prop_ecu(self, frame, item, meta, sprite, mid_box):
        beat = item["beat"]
        prop = (beat["prop"] if isinstance(beat["prop"], dict)
                else {"kind": str(beat["prop"])})
        worn = bool(prop.get("worn"))
        cx, cy = final_point(camera.scene_point(0.5, 0.37), mid_box)
        size = int(0.62 * WIDTH)
        prop_sprite, label_box = backgrounds.prop_sprite(
            prop.get("kind"), prop.get("label"), size)
        anchor = (meta or {}).get("prop_anchor")
        if anchor is not None:
            top = (cx - anchor[0], cy - anchor[1])
        else:
            top = (cx - sprite.width / 2.0, cy - sprite.height / 2.0)
        body = ImageEnhance.Brightness(sprite).enhance(0.90 if worn else 0.55)
        paste(frame, body, top[0], top[1])
        ptop = (cx - prop_sprite.width / 2.0, cy - prop_sprite.height / 2.0)
        paste(frame, prop_sprite, ptop[0], ptop[1])
        if prop.get("effect") == "glow":
            glow = effects.sprite("prop_glow", size=int(prop_sprite.width * 1.4))
            paste(frame, glow, cx - glow.width / 2, cy - glow.height / 2)
        if (meta and meta.get("hands") is not None
                and (not worn or prop.get("hands"))):
            hands = ImageEnhance.Brightness(meta["hands"]).enhance(0.72)
            paste(frame, hands, top[0], top[1])
        label_final = None
        if label_box:
            label_final = (ptop[0] + label_box[0], ptop[1] + label_box[1],
                           ptop[0] + label_box[2], ptop[1] + label_box[3])
        return {"owner": (beat.get("subject") or [None])[0],
                "box": (ptop[0], ptop[1], ptop[0] + prop_sprite.width,
                        ptop[1] + prop_sprite.height),
                "label_box": label_final, "face_box": None,
                "kind": prop.get("kind")}

    def _check_boxes(self, beat, faces, prop_info, prop_ecu, caption_boxes):
        if prop_info and not prop_ecu:
            prop_box = prop_info.get("box")
            for name, face in faces.items():
                if prop_box and qc.boxes_intersect(prop_box, face):
                    key = (beat.get("beat"), name, prop_info.get("kind"))
                    if key not in self._prop_face_seen:
                        self._prop_face_seen.add(key)
                        self.qc["prop_face"].append(
                            {"beat": beat.get("beat"), "name": name,
                             "prop": prop_info.get("kind")})
        boxes = list(caption_boxes or [])
        if prop_info and prop_info.get("label_box"):
            boxes.append({"kind": "prop_label",
                          "box": prop_info["label_box"],
                          "text": "prop"})
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if qc.boxes_intersect(boxes[i]["box"], boxes[j]["box"]):
                    key = (beat.get("beat"),
                           boxes[i].get("kind"), boxes[i].get("text"),
                           boxes[j].get("kind"), boxes[j].get("text"))
                    if key not in self._text_overlap_seen:
                        self._text_overlap_seen.add(key)
                        self.qc["text_overlap"].append(
                            {"beat": beat.get("beat"),
                             "a": boxes[i].get("kind", boxes[i].get("text")),
                             "b": boxes[j].get("kind", boxes[j].get("text"))})
        for item in boxes:
            if qc.box_cropped(item["box"], WIDTH, HEIGHT):
                key = (beat.get("beat"), item.get("kind"),
                       item.get("text", ""))
                if key not in self._text_crop_seen:
                    self._text_crop_seen.add(key)
                    self.qc["text_cropped"].append(
                        {"beat": beat.get("beat"), "kind": item.get("kind"),
                         "text": item.get("text", "")})

    def _draw_effects(self, frame, t, item, by_name, mid_box):
        beat = item["beat"]
        head = max([v["head"] for v in by_name.values()] or [HEIGHT * 0.4])
        for spec in effect_list(beat):
            kind = spec.get("type")
            if not kind:
                continue
            at = float(spec.get("at", 0.0) or 0.0)
            age = t - (item["start"] + at)
            if age < 0:
                continue
            if kind in ("vignette", "shake"):
                continue
            scale = effects.pop(age)
            if scale <= 0:
                continue
            size = max(16, int(EFFECT_SIZE.get(kind, 0.4) * head))
            tile = effects.sprite(kind, spec.get("text"), size=size)
            if abs(scale - 1.0) > 0.01:
                tile = tile.resize((max(1, int(tile.width * scale)),
                                    max(1, int(tile.height * scale))),
                                   Image.Resampling.BILINEAR)
            name = spec.get("on")
            info = by_name.get(name)
            if info:
                ax, ay = camera.scene_point(info["x"], info["y"])
                fxp, fyp = final_point((ax, ay), mid_box)
                if kind == "sweat_drop":
                    fxp += info["head"] * 0.45
                    fyp -= info["head"] * 0.30
                elif kind == "tears":
                    fyp += info["head"] * 0.20
                elif kind in ("exclaim", "question"):
                    fxp += info["head"] * 0.34
                    fyp -= info["head"] * 0.72
                elif kind == "anger_vein":
                    fxp += info["head"] * 0.36
                    fyp -= info["head"] * 0.52
                elif kind == "blush":
                    fyp += info["head"] * 0.26
                else:
                    fyp += info["head"] * 0.28
            else:
                fxp, fyp = WIDTH * 0.5, HEIGHT * 0.34
            paste(frame, tile, fxp - tile.width / 2, fyp - tile.height / 2)

    def _transition(self, frame, item, t):
        beat = item["beat"]
        prev = self.prev_frame
        if prev is not None:
            prev_item = beat_at(self.items, max(0.0, t - 1.0 / FPS))
            venue_changed = (prev_item["beat"].get("venue")
                             != beat.get("venue") and t - item["start"] < 0.24)
            if venue_changed:
                u = max(0.0, min(1.0, (t - item["start"]) / 0.24))
                out = Image.new("RGB", (WIDTH, HEIGHT), (6, 4, 10))
                out.paste(prev, (int(-WIDTH * 0.28 * u), 0))
                out.paste(frame, (int(WIDTH * (1.0 - u)), 0))
                return out.filter(ImageFilter.GaussianBlur(radius=2.5 * u))
            text = (beat.get("text") or "").lower()
            if (t - item["start"] < 0.30
                    and any(word in text for word in ("kinabukasan",
                                                      "ilang buwan",
                                                      "sa susunod",
                                                      "makalipas"))):
                u = (t - item["start"]) / 0.30
                black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
                return Image.blend(black, frame, min(1.0, u * 1.3))
        return frame

    def track_static(self, frame, t):
        small = frame.convert("L").resize((48, 85), Image.Resampling.BOX)
        digest = hashlib.md5(small.tobytes()).hexdigest()
        if digest != self._hash:
            self._hash = digest
            self._hash_since = t
        elif t - self._hash_since >= 1.0:
            self.qc["static_runs"].append(
                {"start": round(self._hash_since, 2), "end": round(t, 2)})
            self._hash_since = t


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------
def load_part(story_path, part_no):
    story = schema.parse_story(story_path)
    slug = schema.slug_for(story.title)
    paths = schema.plan_paths(slug, part_no)
    if not os.path.isfile(paths["plan"]):
        raise SystemExit("part %d: missing plan %s" % (part_no, paths["plan"]))
    if not os.path.isfile(paths["timing"]):
        raise SystemExit("part %d: missing timing - run voice_lines.py first"
                         % part_no)
    plan = load_json(paths["plan"])
    timing = load_json(paths["timing"])
    cast_doc = load_json(paths["cast"])
    try:
        design_version = int(cast_doc.get("design_version", 1))
    except (TypeError, ValueError):
        design_version = 1
    if design_version not in (1, 2):
        design_version = 1
    cast = cast_doc["characters"]
    look = {name: dict(entry.get("look") or {},
                       design_version=design_version)
            for name, entry in cast.items()}
    venues = load_json(paths["venues"])
    return story, slug, paths, plan, timing, look, venues


def render_range(story, part, plan, timing, look, venues, start, end, out_path):
    renderer = Renderer(story, part, plan, timing, look, venues)
    total = max(1, int(round(renderer.duration * FPS)))
    end = min(end, total)
    cmd = [ffmpeg_exe(), "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "%dx%d" % (WIDTH, HEIGHT), "-r", str(FPS), "-i", "-",
           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    sprites = Sprites()
    started = time.perf_counter()
    current = None
    try:
        for frame_index in range(start, end):
            t = frame_index / float(FPS)
            item = beat_at(renderer.items, t)
            if item is not current:
                current = item
                sprites.begin_shot()
                log("frame %d/%d  beat %s  %s  %s"
                    % (frame_index, end, item["beat"].get("beat"),
                       item["beat"].get("shot"), item["beat"].get("venue")))
            frame = renderer.render_frame(t, frame_index, sprites)
            renderer.track_static(frame, t)
            proc.stdin.write(frame.tobytes())
            renderer.prev_frame = frame
            if frame_index % 90 == 0 and frame_index > start:
                elapsed = time.perf_counter() - started
                done = frame_index - start + 1
                log("  %d/%d frames, %.2f fps, %.0f MB"
                    % (done, end - start, done / elapsed,
                       peak_memory_mb()))
    except BrokenPipeError:
        err = proc.stderr.read().decode("utf-8", "replace")
        raise SystemExit("ffmpeg closed the pipe early:\n%s" % err[-2000:])
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        code = proc.wait()
    if code != 0:
        raise SystemExit("ffmpeg failed (exit %s):\n%s" % (code, err[-3000:]))
    renderer.qc["text"] = renderer.captioner.report()
    return {"frames": end - start,
            "seconds": time.perf_counter() - started,
            "peak_mb": peak_memory_mb(),
            "sprites": sprites.built,
            "qc": renderer.qc,
            "duration": renderer.duration}


def _segment_task(task):
    story_path, part_no, start, end, out_path = task
    story, slug, paths, plan, timing, look, venues = load_part(story_path,
                                                               part_no)
    return render_range(story, part_no, plan, timing, look, venues,
                        start, end, out_path)


def concat_segments(segments, out_path, tmp):
    listing = os.path.join(tmp, "segments.txt")
    with open(listing, "w", encoding="utf-8") as fh:
        for path in segments:
            fh.write("file '%s'\n" % path.replace("\\", "/"))
    proc = subprocess.run(
        [ffmpeg_exe(), "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", listing, "-c", "copy", "-movflags", "+faststart", out_path],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("segment concat failed:\n%s" % proc.stderr[-3000:])


def merge_qc(records):
    merged = {"face_too_small": [], "static_runs": [], "text": [],
              "prop_face": [], "text_overlap": [], "text_cropped": [],
              "establishing": [], "ots_overlap": [], "dutch": [],
              "shot_fallback": []}
    seen = {key: set() for key in merged}
    for record in records:
        qc = record.get("qc") or {}
        for key in merged:
            for item in qc.get(key) or []:
                if isinstance(item, dict):
                    sig = tuple(sorted((k, str(v)) for k, v in item.items()))
                else:
                    sig = str(item)
                if sig in seen[key]:
                    continue
                seen[key].add(sig)
                merged[key].append(item)
    return merged


def run_part(story_path, part_no, workers=3):
    story, slug, paths, plan, timing, look, venues = load_part(story_path,
                                                               part_no)
    total_frames = max(1, int(round(float(timing.get("duration") or 0) * FPS)))
    tmp = paths["tmp"]
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(os.path.dirname(paths["log"]), exist_ok=True)
    out_video = os.path.join(tmp, "render.mp4")

    started = time.perf_counter()
    if workers <= 1:
        record = render_range(story, part_no, plan, timing, look, venues,
                              0, total_frames, out_video)
        peak = record["peak_mb"]
        sprites = record["sprites"]
        qc = record["qc"]
        duration = record["duration"]
    else:
        worker_count = max(1, min(workers, total_frames))
        segment_count = worker_count
        edges = [int(round(total_frames * i / float(segment_count)))
                 for i in range(segment_count + 1)]
        tasks, segments = [], []
        for i in range(segment_count):
            seg = os.path.join(tmp, "seg_%02d.mp4" % i)
            segments.append(seg)
            tasks.append((story_path, part_no, edges[i], edges[i + 1], seg))
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=worker_count) as pool:
            records = list(pool.map(_segment_task, tasks))
        concat_segments(segments, out_video, tmp)
        for seg in segments:
            try:
                os.remove(seg)
            except OSError:
                pass
        peaks = sorted((r["peak_mb"] for r in records), reverse=True)
        peak = sum(peaks[:worker_count])
        sprites = sum(r["sprites"] for r in records)
        qc = merge_qc(records)
        duration = records[0]["duration"]
        workers = worker_count
    elapsed = time.perf_counter() - started

    log_record = {
        "part": part_no, "frames": total_frames,
        "seconds": round(elapsed, 1),
        "fps": round(total_frames / elapsed, 2) if elapsed else 0,
        "peak_mb": round(peak, 1),
        "sprites": sprites,
        "duration": round(duration, 2),
        "workers": workers,
        "qc": qc,
    }
    with open(paths["log"], "w", encoding="utf-8") as fh:
        json.dump(log_record, fh, indent=2)
    with open(paths["qc"], "w", encoding="utf-8") as fh:
        json.dump(qc, fh, indent=2)
    log("part %d: %d frames in %.0f s (%.1f fps), peak %.0f MB, %d sprites"
        % (part_no, total_frames, elapsed, log_record["fps"], peak, sprites))
    return log_record


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="1")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    ap.add_argument("--workers", type=int,
                    default=int(os.environ.get("RENDER_WORKERS", "3")))
    args = ap.parse_args(argv)

    story = schema.parse_story(args.story)
    if args.part == "all":
        parts = [p.number for p in story.parts]
    else:
        parts = [int(args.part)]

    failed = []
    for part_no in parts:
        try:
            run_part(args.story, part_no, workers=args.workers)
        except SystemExit as exc:
            failed.append(part_no)
            print("PART %d FAILED: %s" % (part_no, exc), file=sys.stderr)
    if failed:
        log("failed parts: %s" % ", ".join(str(p) for p in failed))
        return 1
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
