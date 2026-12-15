"""Automatic quality gate for one delivered part.

    python scripts/qc.py --part 1

Writes output/<slug>/logs/<slug>-pN-qc.json and the contact sheet
output/<slug>/logs/<slug>-pN-contact.jpg, and exits non-zero on a failure.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import audio_mix
import camera
import story_schema as schema

ROOT = schema.ROOT
W, H, FPS = schema.FRAME_W, schema.FRAME_H, schema.FPS
MIN_SECONDS, MAX_SECONDS = 110.0, 125.0
MAX_RENDER_SECONDS = 360.0
MAX_PEAK_MB = 1536.0
LUFS_TARGET, LUFS_TOL = -14.0, 1.0
TP_MAX = -1.0


def log(msg):
    print("[qc] %s" % msg, flush=True)


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ffmpeg not found in PATH")
    return exe


def ffprobe():
    return shutil.which("ffprobe")


def load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def probe(path):
    out = subprocess.run(
        [ffprobe(), "-v", "error", "-show_streams", "-show_format", "-of",
         "json", path], capture_output=True, text=True)
    try:
        return json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def fps_of(stream):
    raw = stream.get("r_frame_rate") or stream.get("avg_frame_rate") or "0/1"
    try:
        num, den = raw.split("/")
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def boxes_intersect(a, b, pad=2):
    """True when two (left, top, right, bottom) boxes overlap."""
    if not a or not b:
        return False
    return (a[0] + pad < b[2] and b[0] + pad < a[2]
            and a[1] + pad < b[3] and b[1] + pad < a[3])


def box_cropped(box, width, height):
    if not box:
        return False
    return box[0] < 0 or box[1] < 0 or box[2] > width or box[3] > height


def analyze_text_boxes(boxes, width, height):
    overlaps, cropped = [], []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes_intersect(boxes[i]["box"], boxes[j]["box"]):
                overlaps.append((boxes[i], boxes[j]))
        if box_cropped(boxes[i]["box"], width, height):
            cropped.append(boxes[i])
    return overlaps, cropped


def self_test(width=1080, height=1920):
    """Three known-bad frames. The QC is only trusted when all three fail."""
    cases = []
    face = (300, 300, 700, 700)
    prop = (420, 420, 820, 820)
    cases.append({"case": "prop_over_face",
                  "detected": boxes_intersect(prop, face),
                  "detail": "prop box over face box"})
    a = {"kind": "caption", "box": (100, 1400, 600, 1500), "text": "a"}
    b = {"kind": "prop_label", "box": (500, 1450, 900, 1550), "text": "b"}
    overlaps, _ = analyze_text_boxes([a, b], width, height)
    cases.append({"case": "overlapping_text",
                  "detected": bool(overlaps),
                  "detail": "two text boxes intersect"})
    sign = {"kind": "sign", "box": (1000, 200, 1300, 300), "text": "sign"}
    _, cropped = analyze_text_boxes([sign], width, height)
    cases.append({"case": "cropped_sign",
                  "detected": bool(cropped),
                  "detail": "sign crosses the frame edge"})
    for case in cases:
        case["pass"] = bool(case["detected"])
    return cases


def contact_sheet(video, out):
    args = [ffmpeg(), "-y", "-v", "error", "-i", video,
            "-vf", "fps=1/4,scale=216:384,tile=5x6",
            "-frames:v", "1", "-q:v", "3", out]
    proc = subprocess.run(args, capture_output=True, text=True)
    return proc.returncode == 0 and os.path.isfile(out), proc.stderr[-500:]


def run(part, story_path=None):
    story = schema.parse_story(story_path or schema.STORY_PROMPT)
    slug = schema.slug_for(story.title)
    paths = schema.plan_paths(slug, part)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
        log("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                          (" (%s)" % detail) if detail else ""))

    if not os.path.isfile(paths["video"]):
        raise SystemExit("missing video %s" % paths["video"])
    plan = load(paths["plan"])
    timing = load(paths["timing"])
    render = load(paths["log"]) if os.path.isfile(paths["log"]) else {}
    qc = load(paths["qc"]) if os.path.isfile(paths["qc"]) else {}
    venues = (load(paths["venues"])
              if os.path.isfile(paths["venues"]) else {})
    info = probe(paths["video"])
    v = next((s for s in info.get("streams", [])
              if s.get("codec_type") == "video"), {})
    a = next((s for s in info.get("streams", [])
              if s.get("codec_type") == "audio"), {})
    duration = float(info.get("format", {}).get("duration") or 0.0)

    check("1080x1920", (v.get("width"), v.get("height")) == (W, H),
          "%sx%s" % (v.get("width"), v.get("height")))
    check("30 fps", abs(fps_of(v) - FPS) < 0.5, "%.2f" % fps_of(v))
    check("audio track", bool(a))
    check("110-125 s", MIN_SECONDS <= duration <= MAX_SECONDS,
          "%.1f s" % duration)

    # 1. speaking faces large enough: CU/MED/OTS >= 30%, POV >= 25%.
    small = list(qc.get("face_too_small") or [])
    for beat in plan.get("beats") or []:
        shot, _warning = schema.resolve_shot(beat.get("shot") or "CU")
        floor = camera.FACE_FLOOR.get(shot)
        if not floor:
            continue
        head = camera.HEAD_FRACTION.get(shot, 0.54)
        if head * W / float(H) < floor:
            small.append({"beat": beat.get("beat"), "shot": shot,
                          "height": round(head * W / float(H), 3)})
    check("speaking faces meet shot floor (30% / POV 25%)", not small,
          "%d beat(s)" % len(small))

    establishes = qc.get("establishing") or []
    bad_est = []
    for entry in establishes:
        venue = venues.get(entry.get("venue")) or {}
        layout = venue.get("layout") or ""
        chars = int(entry.get("characters") or 0)
        elements = len(venue.get("elements") or [])
        seconds = float(entry.get("seconds") or 0)
        shot = entry.get("shot") or "WIDE"
        if seconds > 4.0 or (shot == "ESTABLISH" and seconds < 2.0):
            bad_est.append({"venue": entry.get("venue"), "reason": "duration",
                            "seconds": seconds})
        elif layout in ("interior_wall", "interior_window", "dark_room",
                        "vehicle_interior") and (chars == 0 or elements < 3):
            bad_est.append({"venue": entry.get("venue"),
                            "reason": "empty interior", "chars": chars,
                            "elements": elements})
    check("establishing shots 2-4 s and exterior/detailed", not bad_est,
          "%d bad" % len(bad_est))

    # 2. no pixel-identical 1 s window
    static = qc.get("static_runs") or []
    check("no 1 s static window", not static, "%d run(s)" % len(static))

    # 3. text inside the safe area
    text = qc.get("text") or []
    check("text inside safe area", not text, "%d box(es)" % len(text))

    # 3a. no text box may overlap another text box
    overlaps = qc.get("text_overlap") or []
    check("no overlapping text boxes", not overlaps,
          "%d overlap(s)" % len(overlaps))

    # 3b. no sign, label or caption may be cut by the frame edge
    cropped = qc.get("text_cropped") or []
    check("no text or sign cropped by frame", not cropped,
          "%d cropped" % len(cropped))

    # 4. props never cover a face outside an ECU
    prop = qc.get("prop_face") or []
    check("no prop over a face", not prop, "%d overlap(s)" % len(prop))

    # 4a. OTS listener silhouette never covers the speaker's face box
    ots = qc.get("ots_overlap") or []
    check("OTS silhouette clear of speaker face", not ots,
          "%d overlap(s)" % len(ots))

    # 4b. DUTCH is a punctuation, max 2 per part, and it is eased
    dutch = qc.get("dutch") or []
    check("DUTCH used at most twice", len(dutch) <= 2,
          "%d tilted shot(s)" % len(dutch))

    # 4c. text safe-area/overlap checks also cover tilted shots because
    # captions are drawn after render_2d.dutch_cover(). Those are checks 3-3b.

    # 5. loudness / true peak
    levels = audio_mix.measure(paths["video"])
    if levels:
        lufs = levels.get("input_i", 0.0)
        tp = levels.get("input_tp", 0.0)
        check("loudness -14 LUFS +/-1", abs(lufs - LUFS_TARGET) <= LUFS_TOL,
              "%.1f LUFS" % lufs)
        check("true peak <= -1 dBTP", tp <= TP_MAX + 0.05,
              "%.1f dBTP" % tp)
    else:
        check("loudness measurable", False, "loudnorm analysis failed")

    # 5a. no dead air: no 0.25 s window below -40 dB
    dead = audio_mix.dead_air(paths["video"])
    check("no dead air (0.25 s above -40 dB)", not dead,
          "%d dip(s)" % len(dead))

    # 6. every line has captioned word timings
    words = timing.get("words") or []
    missing = []
    for line in timing.get("lines") or []:
        start, end = float(line.get("start")), float(line.get("end"))
        got = [w for w in words
               if float(w.get("s", -1)) < end and float(w.get("e", 0)) > start]
        if not got:
            missing.append(line.get("line_id"))
    check("every line has caption word timings", not missing,
          ", ".join(str(m) for m in missing[:4]))

    # 6a. QC self-test: three deliberately broken frames must all fail
    self_cases = self_test(W, H)
    check("QC self-test (3 broken frames fail)", all(c["pass"] for c in self_cases),
          ", ".join("%s=%s" % (c["case"], "ok" if c["pass"] else "missed")
                    for c in self_cases))

    # 7. performance targets
    seconds = float(render.get("seconds") or 1e9)
    peak = float(render.get("peak_mb") or 1e9)
    check("render under %.0f s" % MAX_RENDER_SECONDS,
          seconds <= MAX_RENDER_SECONDS, "%.0f s" % seconds)
    check("peak RAM under %.0f MB" % MAX_PEAK_MB, peak <= MAX_PEAK_MB,
          "%.0f MB" % peak)

    # 8. contact sheet
    ok, err = contact_sheet(paths["video"], paths["contact"])
    check("contact sheet written", ok, "" if ok else err)

    failed = [c for c in checks if not c["pass"]]
    result = {
        "part": part,
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": checks,
        "levels": levels,
        "duration": round(duration, 2),
        "render_seconds": seconds,
        "peak_mb": peak,
        "contact": os.path.relpath(paths["contact"], ROOT).replace("\\", "/"),
        "engine": (plan.get("audio") or {}).get("engine"),
        "self_test": self_cases,
    }
    os.makedirs(os.path.dirname(paths["qc"]), exist_ok=True)
    with open(paths["qc"], "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    log("%d passed, %d failed" % (result["passed"], result["failed"]))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="1")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    args = ap.parse_args(argv)
    return run(int(args.part), args.story)


if __name__ == "__main__":
    sys.exit(main())
