"""Shot framing, eased moves and layer parallax.

Faces fill the frame: every non-establishing shot keeps the head at >=30% of
frame height so a character is never a speck in an empty room. `WIDE` is only
an establishing shot and the renderer caps it at 2 s. No shot is static: every
move drifts at least 1.5% in scale or position.
"""

import random

import story_schema as schema

SHOTS = schema.SHOTS
MOVES = schema.MOVES
FRAME_W, FRAME_H = schema.FRAME_W, schema.FRAME_H
DESIGN_W, DESIGN_H = schema.DESIGN_W, schema.DESIGN_H
PX_PER_UNIT = schema.PX_PER_UNIT
OFFSET_X, OFFSET_Y = schema.OFFSET_X, schema.OFFSET_Y
SCENE_SCALE = schema.SCENE_SCALE

HEAD_FRACTION = {
    "CU": 0.92,       # ~52% of frame height: tight
    "ECU": 1.10,
    "TWO_SHOT": 0.60,
    "LINEUP": 0.60,
    "WIDE": 0.32,     # ~18% of frame height: full body + floor
    "ESTABLISH": 0.16,
    "MED": 0.66,      # ~37% of frame height: waist up
    "DUTCH": 0.82,    # keep the full face inside the tilted frame
    "POV": 0.55,      # subject face ~31% (rule floor for POV is 25%)
    "OTS": 0.62,      # speaker faces camera; listener is a back silhouette
}

FRAME_Y = {
    "CU": 0.44,
    "ECU": 0.38,
    "TWO_SHOT": 0.42,
    "LINEUP": 0.44,
    "WIDE": 0.60,
    "ESTABLISH": 0.66,
    "MED": 0.50,
    "DUTCH": 0.44,
    "POV": 0.44,
    "OTS": 0.42,
}

ESTABLISHING = ("WIDE", "ESTABLISH")


def smoothstep(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def clamp(value, low, high):
    return max(low, min(high, value))


def ots_listener(subjects, background=()):
    """The person whose back is nearest camera in an OTS shot."""
    if len(subjects or []) > 1:
        return subjects[1]
    return (background or [None])[0]


def ots_side(listener):
    """Deterministic lower-left/lower-right choice per listener."""
    total = sum(ord(c) for c in str(listener or "listener"))
    return -1 if total % 2 == 0 else 1


def placements(shot, subjects, background=()):
    """Return [(name, x_frac, y_frac, head_fraction)] in frame coordinates."""
    shot, _warning = schema.resolve_shot(shot)
    shot = shot if shot in SHOTS else "CU"
    head = HEAD_FRACTION[shot]
    y = FRAME_Y[shot]
    out = []

    if shot == "LINEUP":
        names = list(subjects) + list(background)
        names = names[:4]
        n = max(1, len(names))
        xs = {1: (0.5,), 2: (0.30, 0.74), 3: (0.12, 0.5, 0.88),
              4: (0.08, 0.36, 0.64, 0.92)}[n]
        for name, x in zip(names, xs):
            out.append((name, x, y, head))
        return out

    if shot in ("CU", "ECU"):
        first = subjects[0] if subjects else None
        if first:
            out.append((first, 0.5, y, head))
        # A tight CU head is almost the full frame width, so a background face
        # must sit fully outside it rather than intruding on the speaker.
        for i, name in enumerate(background[:2]):
            x = -0.56 if i == 0 else 1.56
            out.append((name, x, y + 0.10, head))
        return out

    if shot == "TWO_SHOT":
        names = list(subjects[:2])
        positions = {1: (0.5,), 2: (0.26, 0.76)}[max(1, len(names))]
        for i, (name, x) in enumerate(zip(names, positions)):
            out.append((name, x, y, head if i == 0 else head * 0.96))
        for i, name in enumerate(background[:2]):
            x = -0.05 if i == 0 else 1.05
            out.append((name, x, y + 0.06, head))
        return out

    if shot == "MED":
        names = list(subjects[:2])
        positions = {1: (0.5,), 2: (0.30, 0.70)}[max(1, len(names))]
        for i, (name, x) in enumerate(zip(names, positions)):
            out.append((name, x, y, head if i == 0 else head * 0.97))
        for i, name in enumerate(background[:2]):
            x = -0.06 if i == 0 else 1.06
            out.append((name, x, y + 0.05, head))
        return out

    if shot == "POV":
        first = subjects[0] if subjects else None
        if first:
            out.append((first, 0.5, y, head))
        for i, name in enumerate(background[:1]):
            out.append((name, 1.06, y + 0.08, head * 0.9))
        return out

    if shot == "OTS":
        first = subjects[0] if subjects else None
        listener = ots_listener(subjects, background)
        side = ots_side(listener)
        speaker_x = 0.58 if side < 0 else 0.42
        if first:
            out.append((first, speaker_x, y, head))
        if listener and listener != first:
            # Low at the edge: the silhouette may cross the frame edge but its
            # box sits below the speaker's face box. Kept far enough out that
            # the shoulder/head box never touches the speaker's face.
            out.append((listener, -0.12 if side < 0 else 1.12, 0.66,
                        head * 1.15))
        for i, name in enumerate(background[:2]):
            if name == listener:
                continue
            x = 1.06 if side < 0 else -0.06
            out.append((name, x, y + 0.05, head * 0.9))
        return out

    if shot == "ESTABLISH":
        names = list(subjects) + list(background)
        names = names[:4]
        xs = {1: (0.46,), 2: (0.34, 0.68), 3: (0.22, 0.50, 0.78),
              4: (0.14, 0.38, 0.62, 0.86)}[max(1, len(names))]
        for i, (name, x) in enumerate(zip(names, xs)):
            out.append((name, x, 0.70 + (0.02 if i % 2 else 0.0),
                        0.16 if i == 0 else 0.13))
        return out

    first = subjects[0] if subjects else None
    if first:
        out.append((first, 0.5, y, head))
    for i, name in enumerate(background[:2]):
        x = 0.18 if i == 0 else 0.82
        out.append((name, x, y + 0.04, head))
    return out


def focus_of(placed):
    if not placed:
        return 0.5, 0.42
    take = placed[:2] if len(placed) > 1 else placed[:1]
    x = sum(p[1] for p in take) / float(len(take))
    y = sum(p[2] for p in take) / float(len(take))
    return x, y


def camera_at(beat, t, duration):
    """Return (zoom, focus_x, focus_y) for a beat at local time t."""
    cam = beat.get("camera") or {}
    move = cam.get("move") or "hold"
    if move not in MOVES:
        move = "hold"
    start = float(cam.get("from", 1.0) or 1.0)
    end = float(cam.get("to", start) or start)
    u = clamp(t / duration, 0.0, 1.0) if duration > 0 else 1.0
    e = smoothstep(u)

    placed = placements(beat.get("shot", "CU"),
                        beat.get("subject") or [],
                        beat.get("background_chars") or [])
    n = max(1, min(2, len(beat.get("subject") or []) or 1))
    fx, fy = focus_of(placed[:n] if placed else placed)

    if move == "slow_push_in":
        if abs(end - start) < 0.02:
            end = start + 0.10
        zoom = start + (end - start) * e
        fx += 0.008 * math.sin(e * math.pi)
    elif move == "snap_zoom":
        if abs(end - start) < 0.02:
            end = start + 0.16
        fast = smoothstep(min(1.0, u / 0.12))
        creep = 0.022 * max(0.0, u - 0.12)
        zoom = start + (end - start) * fast + creep
    elif move == "pan_lineup":
        zoom = max(start, 1.02)
        fx = fx + (-0.075 + 0.15 * e)
    elif move == "tilt_down":
        zoom = max(start, 1.02)
        fy = fy + (-0.12 + 0.24 * e)
    else:
        # hold is never frozen: a slow 2.5% drift plus a tiny pan
        zoom = start + 0.025 * e
        fx = fx + (-0.008 + 0.016 * e)
    # Plan-level left/right framing without changing the shot vocabulary.
    fx = clamp(fx + float(cam.get("pan", 0.0) or 0.0), 0.05, 0.95)
    return zoom, fx, fy


FACE_FLOOR = {
    "CU": 0.30,
    "MED": 0.30,
    "OTS": 0.30,
    "POV": 0.25,
}


def is_establishing(shot):
    return shot in ESTABLISHING


def film_box(zoom, fx, fy, parallax=1.0):
    """Scene-pixel crop box for one parallax layer."""
    zoom = max(0.5, zoom)
    visible_w = FRAME_W / zoom * SCENE_SCALE
    visible_h = FRAME_H / zoom * SCENE_SCALE

    base_x = DESIGN_W / 2.0
    base_y = DESIGN_H / 2.0
    center_x = base_x + (OFFSET_X + fx * FRAME_W * SCENE_SCALE - base_x) * parallax
    center_y = base_y + (OFFSET_Y + fy * FRAME_H * SCENE_SCALE - base_y) * parallax

    left = clamp(center_x - visible_w / 2.0, 0.0, DESIGN_W - visible_w)
    top = clamp(center_y - visible_h / 2.0, 0.0, DESIGN_H - visible_h)
    return (int(round(left)), int(round(top)),
            int(round(left + visible_w)), int(round(top + visible_h)))


def frame_box(zoom, fx, fy):
    return film_box(zoom, fx, fy, 1.0)


def scene_point(x_frac, y_frac):
    """Frame fraction -> scene pixel."""
    return (OFFSET_X + x_frac * FRAME_W * SCENE_SCALE,
            OFFSET_Y + y_frac * FRAME_H * SCENE_SCALE)


def shake_offset(strength, frame_index):
    rng = random.Random(frame_index * 7919 + 17)
    return (rng.uniform(-strength, strength),
            rng.uniform(-strength, strength))


import math  # noqa: E402  (kept at the end so the module's constants read first)
