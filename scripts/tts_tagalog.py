"""Tagalog voice, word timings, mouth envelopes and duration fitting.

    python scripts/tts_tagalog.py --part 1
    python scripts/tts_tagalog.py --part all

Edge-TTS with the two Filipino voices, synthesised **line by line** and cached
by hash(text, voice, rate, pitch) under ``cache/tts/``. Requests word boundaries
explicitly (7.x defaults to sentence boundaries), inserts 0.25 s between lines
and 0.6 s after a ``pause`` beat, and refuses to hand back a part outside
110-125 s without saying how many words to cut or add.

Writes, per part:
    output/<slug>/_tmp/pN/voice.wav          mixed narration track
    output/<slug>/_tmp/pN/captions.ass       only when CAPTIONS: on
    output/<slug>/plans/<slug>-pN.timing.json  starts, word timings, envelopes
and updates ``audio`` in the plan with the measured duration.

Needs internet. There is no offline fallback by design.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave

import numpy as np

import story_schema as schema

ROOT = schema.ROOT
OUTPUT = schema.OUTPUT
CACHE = os.path.join(ROOT, "cache", "tts")

SAMPLE_RATE = 24000
FPS = 30
LINE_GAP = 0.25
DRAMATIC_GAP = 0.60
TAIL_GAP = 0.30
MIN_SECONDS = 110.0
MAX_SECONDS = 125.0
TARGET_SECONDS = 118.0
MAX_RATE_DELTA = 8
FIT_ATTEMPTS = 2

NARRATOR = {"voice": schema.VOICES["ANGELO"], "rate": "-4%", "pitch": "-2Hz"}
VOICES = schema.VOICES

CAPTION_CHUNK_WORDS = 3
CAPTION_CHUNK_CHARS = 18
CAPTION_MARGIN_V = 380


class TTSError(Exception):
    pass


def log(msg):
    print("[tts] %s" % msg, flush=True)


# ---------------------------------------------------------------------------
# cache
# ---------------------------------------------------------------------------
def line_key(text, voice, rate, pitch):
    raw = "\x1f".join((text, voice, rate, pitch))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def cached_paths(key):
    base = os.path.join(CACHE, key)
    return base + ".mp3", base + ".json"


# ---------------------------------------------------------------------------
# edge-tts
# ---------------------------------------------------------------------------
async def _stream(text, voice, rate, pitch):
    import edge_tts

    communicate = edge_tts.Communicate(
        text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    audio = bytearray()
    words = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            start = chunk["offset"] / 1e7
            dur = chunk["duration"] / 1e7
            words.append({"w": chunk["text"], "s": round(start, 3),
                          "e": round(start + dur, 3)})
    return bytes(audio), words


def synth(text, voice, rate, pitch):
    mp3, meta = cached_paths(line_key(text, voice, rate, pitch))
    if os.path.isfile(mp3) and os.path.isfile(meta):
        with open(meta, encoding="utf-8") as fh:
            return mp3, json.load(fh)["words"]
    try:
        audio, words = asyncio.run(_stream(text, voice, rate, pitch))
    except Exception as exc:  # noqa: BLE001 - offline is the common case
        raise TTSError(
            "Edge-TTS failed for %r (%s: %s)\n"
            "The Filipino voices are hosted, so this step needs internet. "
            "Connect and re-run." % (text[:40], type(exc).__name__, exc))
    if not audio:
        raise TTSError("Edge-TTS returned no audio for %r" % text[:40])
    os.makedirs(CACHE, exist_ok=True)
    with open(mp3, "wb") as fh:
        fh.write(audio)
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump({"text": text, "voice": voice, "rate": rate, "pitch": pitch,
                   "words": words}, fh, indent=2)
    return mp3, words


# ---------------------------------------------------------------------------
# audio
# ---------------------------------------------------------------------------
def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise TTSError("ffmpeg not found in PATH")
    return exe


def decode(mp3_path):
    out = subprocess.run(
        [ffmpeg_exe(), "-v", "error", "-i", mp3_path, "-f", "s16le",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True)
    if out.returncode != 0:
        raise TTSError("could not decode %s: %s"
                       % (os.path.basename(mp3_path),
                          out.stderr.decode("utf-8", "replace")[:200]))
    return np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def write_wav(path, samples):
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SAMPLE_RATE)
        fh.writeframes(pcm.tobytes())


def envelope(samples):
    frame = max(1, SAMPLE_RATE // FPS)
    n = len(samples) // frame
    if n == 0:
        return []
    block = samples[:n * frame].reshape(n, frame)
    rms = np.sqrt((block * block).mean(axis=1))
    peak = float(rms.max()) or 1.0
    return [round(float(v / peak), 3) for v in rms]


def silence(seconds):
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


# ---------------------------------------------------------------------------
# rates
# ---------------------------------------------------------------------------
def rate_percent(text):
    m = re.search(r"([+-]?\d+)", text or "")
    return int(m.group(1)) if m else 0


def rate_string(percent):
    return "%+d%%" % int(percent)


def voice_for(beat, cast):
    name = beat.get("speaker") or "NARRATOR"
    if name == "NARRATOR":
        return dict(NARRATOR)
    entry = cast.get(name) or {}
    voice = entry.get("voice") or {}
    return {
        "voice": voice.get("voice") or schema.VOICES["ANGELO"],
        "rate": voice.get("rate") or "+0%",
        "pitch": voice.get("pitch") or "+0Hz",
    }


def shifted(spec, delta):
    return {
        "voice": spec["voice"],
        "rate": rate_string(rate_percent(spec["rate"]) + delta),
        "pitch": spec["pitch"],
    }


def rate_delta_for(total, target=TARGET_SECONDS):
    raw = 100.0 * ((total / target) - 1.0)
    return int(round(max(-MAX_RATE_DELTA, min(MAX_RATE_DELTA, raw))))


# ---------------------------------------------------------------------------
# one pass over a part
# ---------------------------------------------------------------------------
def build_part(story, plan, part_no, delta):
    slug = schema.slug_for(story.title)
    cast = schema.cast_locked(story)["characters"]
    beats = plan.get("beats") or []
    if not beats:
        raise TTSError("part %d plan has no beats" % part_no)

    pieces = []
    lines = []
    all_words = []
    cursor = 0.0
    for i, beat in enumerate(beats, start=1):
        text = (beat.get("text") or "").strip()
        if not text:
            continue
        line_id = beat.get("line_id") or "p%d_l%02d" % (part_no, i)
        spec = shifted(voice_for(beat, cast), delta)
        mp3, words = synth(text, spec["voice"], spec["rate"], spec["pitch"])
        samples = decode(mp3)
        dur = len(samples) / float(SAMPLE_RATE)

        start = cursor
        pieces.append(samples)
        cursor += dur
        gap = DRAMATIC_GAP if beat.get("pause") else LINE_GAP
        if i < len(beats):
            pieces.append(silence(gap))
            cursor += gap

        for w in words:
            all_words.append({"w": w["w"], "s": round(start + w["s"], 3),
                              "e": round(start + w["e"], 3)})
        lines.append({
            "line_id": line_id,
            "speaker": beat.get("speaker") or "NARRATOR",
            "text": text,
            "start": round(start, 3),
            "end": round(start + dur, 3),
            "voice": spec["voice"],
            "rate": spec["rate"],
            "pitch": spec["pitch"],
            "envelope": envelope(samples),
        })

    pieces.append(silence(TAIL_GAP))
    audio = np.concatenate(pieces) if pieces else silence(TAIL_GAP)
    duration = len(audio) / float(SAMPLE_RATE)
    return {
        "slug": slug,
        "audio": audio,
        "duration": duration,
        "lines": lines,
        "words": all_words,
        "beat_words": sum(len(re.findall(r"[\w'-]+", (b.get("text") or "")))
                          for b in beats),
    }


def fit_part(story, plan, part_no):
    delta = 0
    last = None
    for attempt in range(FIT_ATTEMPTS):
        last = build_part(story, plan, part_no, delta)
        total = last["duration"]
        log("part %d attempt %d: %.1f s at rate delta %+d%%"
            % (part_no, attempt + 1, total, delta))
        if MIN_SECONDS <= total <= MAX_SECONDS:
            last["rate_delta"] = delta
            return last
        proposed = rate_delta_for(total)
        if proposed == delta:
            proposed = delta + (1 if proposed > 0 else -1)
        delta = max(-MAX_RATE_DELTA, min(MAX_RATE_DELTA, proposed))
        if attempt == FIT_ATTEMPTS - 1:
            delta = max(-MAX_RATE_DELTA, min(MAX_RATE_DELTA, rate_delta_for(total)))

    total = last["duration"]
    wps = (last["beat_words"] / total) if total else 2.4
    words_delta = int(round((total - TARGET_SECONDS) * wps))
    if total < MIN_SECONDS:
        raise TTSError(
            "part %d is %.1f s, under %.0f s even at %+d%% rate. "
            "Add about %d words to the script (target ~%.0f s)."
            % (part_no, total, MIN_SECONDS, delta, max(1, -words_delta),
               TARGET_SECONDS))
    raise TTSError(
        "part %d is %.1f s, over %.0f s even at %+d%% rate. "
        "Cut about %d words from the script (target ~%.0f s)."
        % (part_no, total, MAX_SECONDS, delta, max(1, words_delta),
           TARGET_SECONDS))


# ---------------------------------------------------------------------------
# captions
# ---------------------------------------------------------------------------
ASS_HEADER = """[Script Info]
Title: {title} - Part {part}
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,Arial Black,78,&H00FFFFFF,&H00FFFFFF,&H00121018,&H00000000,-1,0,0,0,100,100,1,0,1,7,3,2,70,70,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_time(seconds):
    cs = int(round(max(0.0, seconds) * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)


def ass_escape(text):
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def chunks(words):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        ends = bool(re.search(r"[.!?,;:]$", w["w"]))
        if (len(cur) >= CAPTION_CHUNK_WORDS or len(text) >= CAPTION_CHUNK_CHARS
                or ends or i == len(words) - 1):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def write_captions(path, title, part_no, words, duration):
    lines = []
    groups = chunks(words)
    for i, group in enumerate(groups):
        start = group[0]["s"]
        end = groups[i + 1][0]["s"] if i + 1 < len(groups) else duration
        if end - start < 0.08:
            end = start + 0.08
        text = ass_escape(" ".join(w["w"] for w in group))
        pop = r"{\fscx92\fscy92\t(0,70,\fscx100\fscy100)}"
        lines.append("Dialogue: 0,%s,%s,Word,,0,0,0,,%s%s"
                     % (ass_time(start), ass_time(end), pop, text))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(ASS_HEADER.format(title=title, part=part_no,
                                   mv=CAPTION_MARGIN_V))
        fh.write("\n".join(lines))
        fh.write("\n")


# ---------------------------------------------------------------------------
# part runner
# ---------------------------------------------------------------------------
def run_part(story, part_no):
    slug = schema.slug_for(story.title)
    paths = schema.plan_paths(slug, part_no)
    if not os.path.isfile(paths["plan"]):
        raise TTSError("missing plan %s - write it with /make-story first"
                       % os.path.relpath(paths["plan"], ROOT))

    with open(paths["plan"], encoding="utf-8-sig") as fh:
        plan = json.load(fh)

    result = fit_part(story, plan, part_no)
    tmp = paths["tmp"]
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(os.path.dirname(paths["plan"]), exist_ok=True)

    voice_wav = os.path.join(tmp, "voice.wav")
    write_wav(voice_wav, result["audio"])

    timing_path = os.path.join(os.path.dirname(paths["plan"]),
                               "%s-p%d.timing.json" % (slug, part_no))
    with open(timing_path, "w", encoding="utf-8") as fh:
        json.dump({"part": part_no, "duration": round(result["duration"], 3),
                   "rate_delta": result["rate_delta"],
                   "lines": result["lines"]}, fh, indent=1)

    if story.captions == "on":
        write_captions(os.path.join(tmp, "captions.ass"), story.title, part_no,
                       result["words"], result["duration"])
        log("part %d: captions on" % part_no)

    plan.setdefault("audio", {})
    plan["audio"].update({
        "duration": round(result["duration"], 3),
        "words": len(result["words"]),
        "rate_delta": result["rate_delta"],
        "voice": os.path.relpath(voice_wav, ROOT).replace("\\", "/"),
        "timing": os.path.relpath(timing_path, ROOT).replace("\\", "/"),
        "engine": "edge-tts",
    })
    with open(paths["plan"], "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2, ensure_ascii=False)

    log("part %d: %.1f s, %d lines, %d words, cached line audio in cache/tts"
        % (part_no, result["duration"], len(result["lines"]),
           len(result["words"])))
    return result["duration"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="1")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    args = ap.parse_args(argv)

    story = schema.parse_story(args.story)
    problems = schema.validate_story(story)
    if problems:
        for p in problems:
            print("ERROR %s" % p, file=sys.stderr)
        return 2

    if args.part == "all":
        parts = [p.number for p in story.parts]
    else:
        try:
            parts = [int(args.part)]
        except ValueError:
            print("--part must be a number or 'all'", file=sys.stderr)
            return 2

    failed = []
    for part_no in parts:
        try:
            run_part(story, part_no)
        except TTSError as exc:
            failed.append(part_no)
            print("\nPART %d FAILED\n  %s\n" % (part_no, exc), file=sys.stderr)
    if failed:
        log("failed parts: %s" % ", ".join(str(p) for p in failed))
        return 1
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
