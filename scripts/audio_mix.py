"""Final audio: dialogue chain already applied per line; here we add a ducked
music bed, a very low ambience layer per venue, event sound effects, and a
-14 LUFS / -1 dBTP master.

    python scripts/audio_mix.py --part 1     # writes audio/<slug>-pN.m4a
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import wave

import numpy as np

import sfx
import story_schema as schema

ROOT = schema.ROOT
MUSIC_DIR = os.path.join(ROOT, "assets", "music")
SR = 48000
SFX_GAIN = 0.55
AMBIENCE_GAIN = 0.030
MUSIC_BASE = 0.22
MUSIC_END = 0.35
DEAD_AIR_WINDOW = 0.25
DEAD_AIR_DB = -40.0


def log(msg):
    print("[mix] %s" % msg, flush=True)


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ffmpeg not found in PATH")
    return exe


def write_wav(path, samples):
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes(pcm.tobytes())


def first_music():
    tracks = sorted(glob.glob(os.path.join(MUSIC_DIR, "*.mp3")))
    return tracks[0] if tracks else None


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# event grids
# ---------------------------------------------------------------------------
def build_events(plan, timing, venues):
    lines = {line["line_id"]: line for line in timing.get("lines", [])}
    events = []
    segments = []
    items = []
    for beat in plan.get("beats") or []:
        line = lines.get(beat.get("line_id")) or {}
        start = float(line.get("start", 0.0))
        end = float(line.get("end", start))
        items.append((beat, start, end))

    previous_venue = None
    for i, (beat, start, end) in enumerate(items):
        venue = beat.get("venue")
        spec = venues.get(venue) or {}
        layout = spec.get("layout") or "interior_wall"
        kind = sfx.ambience_kind(layout, beat.get("mood"))
        nxt = items[i + 1][1] if i + 1 < len(items) else float(
            timing.get("duration") or end)
        segments.append((kind, start, max(end, nxt)))
        if previous_venue is not None and venue != previous_venue:
            events.append(("whoosh", start, 0.55))
        previous_venue = venue

        cam = beat.get("camera") or {}
        if cam.get("move") == "snap_zoom":
            events.append(("whoosh", start, 0.45))
        prop = beat.get("prop")
        if isinstance(prop, dict) and prop.get("kind") == "phone":
            events.append(("notification", start + 0.35, 0.35))
        for fx in beat.get("effects") or []:
            kind = fx.get("type") if isinstance(fx, dict) else fx
            at = float(fx.get("at", 0.0) or 0.0) if isinstance(fx, dict) else 0.0
            when = start + at
            if kind == "exclaim":
                events.append(("ding", when, 0.42))
            elif kind == "question":
                events.append(("boing", when, 0.36))
            elif kind == "shake":
                events.append(("low_hit", when, 0.55))
            elif kind == "sweat_drop":
                events.append(("plip", when, 0.32))
            elif kind == "sparkle":
                events.append(("sparkle", when, 0.32))
            elif kind == "prop_glow":
                events.append(("heartbeat", when, 0.20))
    if items and len(items[-1]) >= 3:
        events.append(("whoosh", items[-1][1], 0.20))
    return events, segments


def build_beds(plan, timing, venues, tmp):
    duration = float(timing.get("duration") or 0.0)
    events, segments = build_events(plan, timing, venues)
    sfx_bed = sfx.build_sfx(events, duration)
    ambience = sfx.build_ambience(segments, duration)
    sfx_path = os.path.join(tmp, "sfx.wav")
    amb_path = os.path.join(tmp, "ambience.wav")
    write_wav(sfx_path, sfx_bed)
    write_wav(amb_path, ambience)
    return sfx_path, amb_path, len(events), duration


# ---------------------------------------------------------------------------
# mix
# ---------------------------------------------------------------------------
def build_mix(voice, music, sfx_path, ambience, out_m4a, duration):
    end = max(0.0, duration - 6.0)
    music_volume = ("if(gt(t,%.2f),%.2f,%.2f)" % (end, MUSIC_END, MUSIC_BASE))
    if music:
        inputs = ["-i", voice, "-stream_loop", "-1", "-i", music,
                  "-i", ambience, "-i", sfx_path]
        chain = (
            "[0:a]aresample=48000[voice];"
            "[1:a]volume='%s':eval=frame[music];"
            "[music][voice]sidechaincompress=threshold=0.045:ratio=4:"
            "attack=18:release=450:level_sc=0.7[duck];"
            "[2:a]volume=%.3f[amb];"
            "[3:a]volume=%.2f[fx];"
            "[voice][duck][amb][fx]amix=inputs=4:duration=first:normalize=0,"
            "loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.891[a]"
            % (music_volume, AMBIENCE_GAIN, SFX_GAIN))
        log("music: %s (ducked, swell in the last 6 s)"
            % os.path.basename(music))
    else:
        inputs = ["-i", voice, "-i", ambience, "-i", sfx_path]
        chain = (
            "[0:a]aresample=48000[voice];"
            "[1:a]volume=%.3f[amb];"
            "[2:a]volume=%.2f[fx];"
            "[voice][amb][fx]amix=inputs=3:duration=first:normalize=0,"
            "loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.891[a]"
            % (AMBIENCE_GAIN, SFX_GAIN))

    args = [ffmpeg(), "-y", "-v", "error"] + inputs + [
        "-filter_complex", chain, "-map", "[a]", "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-shortest", out_m4a]
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("audio mix failed:\n%s" % proc.stderr[-3000:])


def measure(path):
    """Return integrated LUFS / true peak via loudnorm's analysis pass."""
    proc = subprocess.run(
        [ffmpeg(), "-hide_banner", "-i", path, "-af",
         "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    text = proc.stderr
    start = text.rfind("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return {}
    return {
        "input_i": float(data.get("input_i", 0) or 0),
        "input_tp": float(data.get("input_tp", 0) or 0),
        "input_lra": float(data.get("input_lra", 0) or 0),
    }


def _decode_float(path):
    proc = subprocess.run(
        [ffmpeg(), "-v", "error", "-i", path, "-f", "f32le", "-ac", "1",
         "-ar", str(SR), "-"], capture_output=True)
    if proc.returncode != 0:
        raise SystemExit("could not decode %s for mastering" % path)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def dead_air(path, window=DEAD_AIR_WINDOW, threshold_db=DEAD_AIR_DB):
    """Return windows (>= window seconds) whose peak is below threshold_db.

    The mix is decoded once and reduced to a 100 Hz peak envelope first, so the
    sliding window is cheap even for a two-minute part.
    """
    samples = _decode_float(path)
    hop = max(1, SR // 100)
    n = len(samples) // hop
    if n == 0:
        return []
    env = np.max(np.abs(samples[:n * hop].reshape(n, hop)), axis=1)
    need = max(1, int(round(window * 100)))
    if n < need:
        return []
    peaks = np.lib.stride_tricks.sliding_window_view(env, need).max(axis=1)
    db = 20.0 * np.log10(np.maximum(peaks, 1e-6))
    bad = np.where(db < threshold_db)[0]
    out = []
    step = 10  # report at most one dip per 0.10 s
    last = -100
    for index in bad:
        if index - last < step:
            continue
        last = index
        out.append({"start": round(index / 100.0, 2),
                    "db": round(float(db[index]), 1)})
    return out


def master(path, target=-14.0, ceiling=0.80, attempts=3):
    """Converge on -14 LUFS and a true peak under -1 dBTP.

    AAC can overshoot a limiter by a few tenths, so the ceiling is a hard
    sample clip below -1 dBFS and the loop lowers it if the decoder still
    measures hotter. Short peaks only; the dialogue body is untouched.
    """
    for attempt in range(attempts):
        info = measure(path)
        if not info:
            return {}
        lufs, tp = info.get("input_i", target), info.get("input_tp", 0.0)
        if abs(lufs - target) <= 0.5 and tp <= -1.0:
            return info
        gain = 10 ** ((target - lufs) / 20.0)
        samples = _decode_float(path) * gain
        np.clip(samples, -ceiling, ceiling, out=samples)
        wav_tmp = path + ".master.wav"
        write_wav(wav_tmp, samples)
        tmp = path + ".master.m4a"
        proc = subprocess.run(
            [ffmpeg(), "-y", "-v", "error", "-i", wav_tmp, "-c:a", "aac",
             "-b:a", "192k", "-ar", "48000", tmp], capture_output=True,
            text=True)
        if proc.returncode != 0:
            raise SystemExit("master encode failed:\n%s" % proc.stderr[-2000:])
        shutil.move(tmp, path)
        for leftover in (wav_tmp,):
            try:
                os.remove(leftover)
            except OSError:
                pass
        if tp > -1.0:
            ceiling = max(0.55, ceiling - 0.05)
    return measure(path)


def mix_part(slug, part, story):
    paths = schema.plan_paths(slug, part)
    voice = os.path.join(paths["tmp"], "voice.wav")
    if not os.path.isfile(voice):
        raise SystemExit("missing voice.wav for part %d" % part)
    plan = load_json(paths["plan"])
    timing = load_json(paths["timing"])
    venues = load_json(paths["venues"])

    sfx_path, ambience, count, duration = build_beds(plan, timing, venues,
                                                     paths["tmp"])
    log("part %d: %d sfx events, ambience bed %.0f s" % (part, count, duration))

    os.makedirs(os.path.dirname(paths["audio"]), exist_ok=True)
    music_mode = getattr(story, "music", "off") or "off"
    music = None
    if music_mode == "auto":
        music = first_music()
        if not music:
            music = os.path.join(paths["tmp"], "music_bed.wav")
            write_wav(music, sfx.build_music(duration))
            log("procedural music bed %.0f s (assets/music/ is empty)"
                % duration)
    else:
        log("music: off (ambience + SFX only)")
    build_mix(voice, music, sfx_path, ambience, paths["audio"],
              duration)
    info = master(paths["audio"])
    if info:
        log("master: %.1f LUFS integrated, %.1f dBTP"
            % (info["input_i"], info["input_tp"]))
    return paths["audio"], info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="1")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    args = ap.parse_args(argv)
    story = schema.parse_story(args.story)
    slug = schema.slug_for(story.title)
    parts = ([p.number for p in story.parts] if args.part == "all"
             else [int(args.part)])
    for part in parts:
        mix_part(slug, part, story)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
