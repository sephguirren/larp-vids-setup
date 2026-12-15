"""One per-line voice contract for three engines.

    python scripts/voice_lines.py --part 1 --manifest
    python scripts/voice_lines.py --part 1 --status
    python scripts/voice_lines.py --part 1 --build
    python scripts/voice_lines.py --part 1 --export-script

`elevenlabs` is a handoff: this script writes the line manifest and, once the
agent has created every file in it, `--build` assembles the part. `recorded`
exports a numbered script and consumes one WAV per line. `edge` synthesises
locally with the two Filipino voices, rate only, no pitch shifting.

All three produce the same thing:
    _tmp/pN/voice.wav
    plans/<slug>-pN.timing.json
    the duration/line metadata in the plan
so render_2d.py cannot tell which engine was used.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave

import numpy as np

import align
import story_schema as schema

ROOT = schema.ROOT
OUTPUT = schema.OUTPUT
SAMPLE_RATE = 48000
FPS = 30
TARGET_SECONDS = 118.0
MIN_SECONDS = 110.0
MAX_SECONDS = 125.0
EDGE_MAX_RATE = 6
ILLEGAL_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def unsafe_filename_chars(text):
    """Characters Windows forbids in a filename. The MCP tool names its output
    file from the spoken text, so an unsafe line must be given a safe
    `voice_text` override before any credits are spent."""
    return sorted(set(ILLEGAL_FILENAME.findall(text or "")))


TAGS = {
    "nervous": "[nervous]", "embarrassed": "[nervous]",
    "crying": "[crying]", "angry": "[angry]",
    "tired": "[sighs]", "sad": "[sighs]",
    "whisper": "[whispers]", "whispers": "[whispers]",
    "laughs": "[laughs]", "laugh": "[laughs]",
}
EMOTION_WORDS = set(TAGS) | {
    "happy", "smug", "shocked", "suspicious", "teary", "gabi", "tension",
    "day", "hapon", "vignette", "shake", "pause", "sweat_drop", "tears",
    "exclaim", "question", "sparkle", "slow_push_in", "snap_zoom", "hold",
    "pan_lineup", "tilt_down", "interrupts", "interrupt",
}
SHOTS = set(schema.SHOTS)


class VoiceError(Exception):
    pass


def log(msg):
    print("[voice] %s" % msg, flush=True)


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise VoiceError("ffmpeg not found in PATH")
    return exe


# ---------------------------------------------------------------------------
# plan / cast
# ---------------------------------------------------------------------------
def load_part(story_path, part_no):
    story = schema.parse_story(story_path)
    slug = schema.slug_for(story.title)
    paths = schema.plan_paths(slug, part_no)
    if not os.path.isfile(paths["plan"]):
        raise VoiceError("missing plan %s" % os.path.relpath(paths["plan"], ROOT))
    with open(paths["plan"], encoding="utf-8-sig") as fh:
        plan = json.load(fh)
    cast_path = paths["cast"]
    if not os.path.isfile(cast_path):
        raise VoiceError("missing %s - run story_schema.py --assets first"
                         % os.path.relpath(cast_path, ROOT))
    with open(cast_path, encoding="utf-8-sig") as fh:
        cast = json.load(fh)
    return story, slug, paths, plan, cast


def speaker_voice(cast, speaker):
    if (speaker or "NARRATOR").upper() == "NARRATOR":
        return (cast.get("narrator") or {}).get("voice") or {}
    return (((cast.get("characters") or {}).get(speaker) or {})
            .get("voice") or {})


def emotions(beat):
    out = []
    speaker = beat.get("speaker") or "NARRATOR"
    hint = (beat.get("expressions") or {}).get(speaker)
    hints = list(beat.get("directions") or [])
    if hint:
        hints.append(hint)
    text = (beat.get("text") or "").lower()
    if any(word in text for word in ("bulong", "banyo", "hinihinaan")):
        hints.append("whisper")
    for direction in hints:
        low = str(direction).strip().lower()
        if low in TAGS and TAGS[low] not in out:
            out.append(TAGS[low])
    return out


def narration_tags(beat):
    """Calmer v3 tags for the BIDA's inner voice. Never shouted."""
    out = []
    hints = {str(d).strip().lower() for d in (beat.get("directions") or [])}
    text = (beat.get("text") or "").lower()
    if any(word in text for word in ("bulong", "banyo", "hininaan")):
        out.append("[whispers]")
    elif hints & {"sad", "crying", "gabi", "vignette", "tension", "hikbi"}:
        out.append("[sighs]")
    if "[softly]" not in out:
        out.insert(0, "[softly]")
    return out


def tagged_text(beat, model_id):
    override = (beat.get("voice_text") or "").strip()
    if override:
        return override
    text = (beat.get("text") or "").strip()
    if not text:
        return ""
    if "v3" not in (model_id or ""):
        return re.sub(r"\[[^\]]*\]", "", text).strip()
    if (beat.get("speaker") or "").upper() == "NARRATOR":
        tags = narration_tags(beat)
    else:
        tags = emotions(beat)
    custom = [str(t).strip() for t in (beat.get("voice_tags") or [])
              if str(t).strip().startswith("[")]
    tags = custom + [t for t in tags if t not in custom]
    return (" ".join(tags) + " " + text).strip() if tags else text


def source_name(line_id, engine):
    return "%s.wav" % line_id if engine == "recorded" else "%s.mp3" % line_id


def build_manifest(story, slug, paths, plan, cast):
    engine = story.voice_engine
    lines = []
    for i, beat in enumerate(plan.get("beats") or [], start=1):
        text = (beat.get("text") or "").strip()
        if not text:
            continue
        line_id = beat.get("line_id") or "p%d_l%02d" % (plan.get("part", 0), i)
        speaker = beat.get("speaker") or "NARRATOR"
        voice = speaker_voice(cast, speaker)
        model_id = voice.get("model_id") or "eleven_v3"
        spoken = tagged_text(beat, model_id)
        save_as = "%s.%s" % (line_id, "wav" if engine == "recorded" else "mp3")
        unsafe = unsafe_filename_chars(spoken)
        lines.append({
            "line_id": line_id,
            "beat": beat.get("beat", i),
            "speaker": speaker,
            "voice_name": voice.get("voice_name") or voice.get("voice_id") or "",
            "voice_id": voice.get("voice_id") or "",
            "model_id": model_id,
            "language": voice.get("language") or "fil",
            "text": spoken,
            "plain_text": text,
            "file": source_name(line_id, engine),
            "save_as": save_as,
            "filename_safe": not unsafe,
            "unsafe_chars": unsafe,
            "chars": len(spoken),
            "voice_tags": beat.get("voice_tags") or [],
            "speed": float(beat.get("speed") or voice.get("speed") or 1.0),
            "directions": beat.get("directions") or [],
        })
    manifest = {
        "part": plan.get("part"),
        "slug": slug,
        "engine": engine,
        "voice_dir": os.path.relpath(paths["voice_dir"], ROOT).replace("\\", "/"),
        "total_chars": sum(line["chars"] for line in lines),
        "total_plain_chars": sum(len(line["plain_text"]) for line in lines),
        "unsafe_lines": [line["line_id"] for line in lines
                         if not line["filename_safe"]],
        "lines": lines,
    }
    os.makedirs(os.path.dirname(paths["manifest"]), exist_ok=True)
    with open(paths["manifest"], "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    return manifest


def status_of(paths, manifest):
    present, missing = [], []
    for line in manifest["lines"]:
        name = line.get("save_as") or line["file"]
        path = os.path.join(paths["voice_dir"], name)
        if os.path.isfile(path) and os.path.getsize(path) > 512:
            present.append(line["line_id"])
        else:
            missing.append(line["line_id"])
    return present, missing


# ---------------------------------------------------------------------------
# audio
# ---------------------------------------------------------------------------
def decode(path):
    out = subprocess.run(
        [ffmpeg(), "-v", "error", "-i", path, "-f", "s16le", "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True)
    if out.returncode != 0:
        raise VoiceError("could not decode %s: %s"
                         % (os.path.basename(path),
                            out.stderr.decode("utf-8", "replace")[:200]))
    return np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def clean_line(path):
    """high-pass -> gentle compression -> de-ess, as 48 kHz mono float."""
    out = subprocess.run(
        [ffmpeg(), "-v", "error", "-i", path,
         "-af", "highpass=f=70,acompressor=threshold=0.09:ratio=3:"
                "attack=6:release=120,equalizer=f=6500:t=q:w=1.2:g=-3.5",
         "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True)
    if out.returncode != 0:
        raise VoiceError("could not process %s: %s"
                         % (os.path.basename(path),
                            out.stderr.decode("utf-8", "replace")[:300]))
    return np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def trim(samples, pad=0.045):
    if len(samples) == 0:
        return samples
    frame = max(1, SAMPLE_RATE // 100)
    n = len(samples) // frame
    rms = np.sqrt((samples[:n * frame].reshape(n, frame) ** 2).mean(axis=1))
    peak = float(rms.max()) or 1.0
    voiced = np.where(rms > peak * 0.05)[0]
    if len(voiced) == 0:
        return samples
    start = max(0, voiced[0] * frame - int(pad * SAMPLE_RATE))
    end = min(len(samples), (voiced[-1] + 1) * frame + int(pad * SAMPLE_RATE))
    return samples[start:end]


def normalize(samples, target_rms=0.13):
    if len(samples) == 0:
        return samples
    rms = float(np.sqrt((samples ** 2).mean())) or 1e-6
    gain = target_rms / rms
    peak = float(np.abs(samples).max()) or 1e-6
    gain = min(gain, 0.97 / peak)
    return np.clip(samples * gain, -0.98, 0.98)


def silence(seconds):
    return np.zeros(max(0, int(SAMPLE_RATE * seconds)), dtype=np.float32)


def write_wav(path, samples):
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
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


# ---------------------------------------------------------------------------
# pacing
# ---------------------------------------------------------------------------
def word_count(text):
    return len(re.findall(r"[\w'-]+", text or ""))


def gap_after(beat, next_beat, is_last):
    dirs = {str(d).lower() for d in (beat.get("directions") or [])}
    text = (beat.get("text") or "").strip()
    if "interrupts" in dirs or "interrupt" in dirs:
        return -0.05
    if beat.get("pause"):
        return 0.75
    if is_last:
        return 0.55
    if text.endswith("?"):
        return 0.42
    next_dirs = {str(d).lower() for d in ((next_beat or {}).get("directions") or [])}
    next_fx = {str((f.get("type") if isinstance(f, dict) else f)).lower()
               for f in ((next_beat or {}).get("effects") or [])}
    if (next_dirs & {"tension", "shocked", "reveal"}
            or next_fx & {"shake", "exclaim"}):
        return 0.80
    if beat.get("speaker") != (next_beat or {}).get("speaker"):
        if word_count(text) <= 6 and word_count((next_beat or {}).get("text")) <= 6:
            return 0.11
        return 0.18
    return 0.22


# ---------------------------------------------------------------------------
# edge
# ---------------------------------------------------------------------------
def edge_line(text, voice, rate):
    import tts_tagalog

    percent = int(re.search(r"([+-]?\d+)", rate or "").group(1)) if re.search(
        r"([+-]?\d+)", rate or "") else 0
    percent = max(-EDGE_MAX_RATE, min(EDGE_MAX_RATE, percent))
    mp3, words = tts_tagalog.synth(text, voice, "%+d%%" % percent, "+0Hz")
    samples = trim(decode(mp3))
    local = [{"w": w["w"], "s": round(float(w["s"]), 3),
              "e": round(float(w["e"]), 3)} for w in words]
    return normalize(samples), local


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def build_part(story, slug, paths, plan, cast):
    engine = story.voice_engine
    manifest = build_manifest(story, slug, paths, plan, cast)
    if manifest.get("unsafe_lines"):
        raise VoiceError(
            "these lines would create illegal Windows filenames: %s\n"
            "Add a safe `voice_text` override in the plan before generating."
            % ", ".join(manifest["unsafe_lines"]))
    present, missing = status_of(paths, manifest)
    if engine != "edge" and missing:
        raise VoiceError(
            "part %s is missing %d voice line(s): %s\n"
            "Generate them into %s and re-run --build."
            % (plan.get("part"), len(missing), ", ".join(missing),
               os.path.relpath(paths["voice_dir"], ROOT)))

    beats = [b for b in (plan.get("beats") or [])
             if (b.get("text") or "").strip()]
    by_id = {line["line_id"]: line for line in manifest["lines"]}
    entries = []
    for i, beat in enumerate(beats):
        line_id = by_id_line(beat, plan, i)
        entry = by_id.get(line_id) or {}
        text = entry.get("plain_text") or beat.get("text") or ""
        if engine == "edge":
            voice = speaker_voice(cast, beat.get("speaker"))
            samples, local = edge_line(text, voice.get("engine_voice")
                                       or schema.VOICES["ANGELO"],
                                       voice.get("rate") or "+0%")
        else:
            source = os.path.join(paths["voice_dir"], entry.get("file", ""))
            samples = normalize(trim(clean_line(source)))
            local = align.align_samples(samples, SAMPLE_RATE, text)
        is_last = i == len(beats) - 1
        gap = gap_after(beat, beats[i + 1] if i + 1 < len(beats) else None,
                        is_last)
        nxt = beats[i + 1] if i + 1 < len(beats) else None
        entries.append({"beat": beat, "line_id": line_id, "entry": entry,
                        "text": text, "samples": samples, "local": local,
                        "gap": gap,
                        "venue_change": bool(nxt and nxt.get("venue")
                                             != beat.get("venue"))})

    # Fit the part with pauses first (never a global rate nudge).
    speech = sum(len(e["samples"]) for e in entries) / float(SAMPLE_RATE)
    gaps = [max(0.0, e["gap"]) for e in entries]
    tail = 2.30
    total0 = speech + sum(gaps) + tail
    extra = max(0.0, 113.0 - total0)
    weights = [2.0 if e["gap"] >= 0.6 else 1.4 if e["gap"] >= 0.3 else 1.0
               for e in entries]
    capacity = [max(0.0, (2.00 if e["venue_change"] else 1.15) - g)
                for e, g in zip(entries, gaps)]
    add = min(extra, sum(capacity))
    if add > 0 and sum(weights) > 0:
        for i, cap in enumerate(capacity):
            limit = 2.00 if entries[i]["venue_change"] else 1.15
            gaps[i] = min(limit, gaps[i] + add * weights[i] / sum(weights))
        extra -= add
    tail += min(extra, 3.50)

    pieces, lines, all_words = [], [], []
    cursor = 0.0
    for i, item in enumerate(entries):
        beat = item["beat"]
        samples, local = item["samples"], item["local"]
        dur = len(samples) / float(SAMPLE_RATE)
        start = cursor
        pieces.append(samples)
        cursor += dur
        gap = gaps[i]
        if gap > 0:
            pieces.append(silence(gap))
            cursor += gap
        for word in local:
            all_words.append({"w": word["w"], "s": round(start + word["s"], 3),
                              "e": round(start + word["e"], 3),
                              "line_id": item["line_id"]})
        lines.append({
            "line_id": item["line_id"],
            "speaker": beat.get("speaker") or "NARRATOR",
            "text": item["text"],
            "start": round(start, 3),
            "end": round(start + dur, 3),
            "gap_after": round(gap, 3),
            "engine": engine,
            "voice": (item["entry"] or {}).get("voice_name") or "",
            "envelope": envelope(samples),
        })

    pieces.append(silence(tail if lines else 0.35))
    audio = np.concatenate(pieces) if pieces else silence(0.35)
    duration = len(audio) / float(SAMPLE_RATE)

    tmp = paths["tmp"]
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(os.path.dirname(paths["timing"]), exist_ok=True)
    voice_wav = os.path.join(tmp, "voice.wav")
    write_wav(voice_wav, audio)
    with open(paths["timing"], "w", encoding="utf-8") as fh:
        json.dump({"part": plan.get("part"), "duration": round(duration, 3),
                   "engine": engine, "lines": lines, "words": all_words},
                  fh, indent=1)

    plan.setdefault("audio", {})
    plan["audio"].update({
        "duration": round(duration, 3),
        "words": len(all_words),
        "engine": engine,
        "voice": os.path.relpath(voice_wav, ROOT).replace("\\", "/"),
        "timing": os.path.relpath(paths["timing"], ROOT).replace("\\", "/"),
        "manifest": os.path.relpath(paths["manifest"], ROOT).replace("\\", "/"),
    })
    with open(paths["plan"], "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2, ensure_ascii=False)

    if engine == "elevenlabs":
        write_attribution(story, slug, paths)

    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        log("WARNING part %s is %.1f s (target %.0f-%.0f s); adjust pauses or "
            "trim lines, never the target." % (plan.get("part"), duration,
                                               MIN_SECONDS, MAX_SECONDS))
    log("part %s: %.1f s, %d lines, %d words, %d/%d voice files"
        % (plan.get("part"), duration, len(lines), len(all_words),
           len(present), len(present) + len(missing)))
    return duration


def by_id_line(beat, plan, index):
    return beat.get("line_id") or "p%d_l%02d" % (plan.get("part", 0), index + 1)


def write_attribution(story, slug, paths):
    if story.elevenlabs_plan == "paid":
        if os.path.isfile(paths["caption"]):
            os.remove(paths["caption"])
        return
    title = story.title
    hook = story.hook
    text = (
        "%s\n\n%s\n\nVoice: ElevenLabs (free-plan, non-commercial use).\n"
        "#TagalogDrama #KwentongPilipino #Shorts\n" % (title, hook))
    with open(paths["caption"], "w", encoding="utf-8") as fh:
        fh.write(text)


# ---------------------------------------------------------------------------
# recorded script
# ---------------------------------------------------------------------------
def export_script(story, slug, paths, plan, cast):
    out_dir = os.path.join(paths["base"], "recording")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "%s-p%d-script.txt" % (slug, plan.get("part")))
    beats = [b for b in (plan.get("beats") or []) if (b.get("text") or "").strip()]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("%s - Part %d recording script\n" % (story.title,
                                                      plan.get("part")))
        fh.write("Record one WAV per line into %s\n\n"
                 % os.path.relpath(paths["voice_dir"], ROOT).replace("\\", "/"))
        for i, beat in enumerate(beats, start=1):
            line_id = by_id_line(beat, plan, i - 1)
            dirs = ", ".join("[" + str(d) + "]" for d in
                             (beat.get("directions") or []))
            fh.write("%s | %s | %s %s\n" % (line_id,
                                            beat.get("speaker") or "NARRATOR",
                                            dirs, beat.get("text") or ""))
    log("wrote %s" % os.path.relpath(out, ROOT))


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="1")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    ap.add_argument("--engine", default=None,
                    choices=list(schema.VOICE_ENGINES))
    ap.add_argument("--manifest", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--export-script", action="store_true")
    args = ap.parse_args(argv)

    try:
        story, slug, paths, plan, cast = load_part(args.story, int(args.part))
    except VoiceError as exc:
        print("ERROR %s" % exc, file=sys.stderr)
        return 2
    if args.engine:
        story.voice_engine = args.engine

    manifest = build_manifest(story, slug, paths, plan, cast)
    present, missing = status_of(paths, manifest)

    if args.export_script:
        export_script(story, slug, paths, plan, cast)
        return 0

    if args.manifest or args.status:
        print("engine : %s" % story.voice_engine)
        print("part   : %s" % plan.get("part"))
        print("chars  : %d tagged / %d plain" % (manifest["total_chars"],
                                                 manifest["total_plain_chars"]))
        print("lines  : %d present, %d missing" % (len(present), len(missing)))
        if missing:
            print("missing: %s" % ", ".join(missing))
        if manifest.get("unsafe_lines"):
            print("UNSAFE FILENAMES: %s" % ", ".join(manifest["unsafe_lines"]))
            print("Add a safe voice_text override in the plan; do not generate "
                  "these lines yet.")
        print("manifest: %s" % os.path.relpath(paths["manifest"], ROOT))
        if manifest.get("unsafe_lines"):
            return 4
        return 0 if not missing else 3

    if args.build:
        try:
            build_part(story, slug, paths, plan, cast)
        except VoiceError as exc:
            print("ERROR %s" % exc, file=sys.stderr)
            return 1
        return 0

    ap.error("choose --manifest, --status, --build or --export-script")


if __name__ == "__main__":
    sys.exit(main())
