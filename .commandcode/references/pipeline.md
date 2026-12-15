# Pipeline

Six stages, one folder per story. No build step, no server, no GPU.

## Flow

```
STORY_PROMPT.md              VOICE_ENGINE, ELEVENLABS_PLAN, CAPTIONS
   │  story_schema.py --validate
   ▼
plans/<slug>-pN.json         ← you write these (one per part)
   │  story_schema.py --assets
   ▼
plans/cast.json, plans/venues.json   ← locked look and places
   │  voice_lines.py --part N --manifest
   ▼
_tmp/voice/<slug>-pN-lines.json      ← elevenlabs handoff / recorded export
   │  agent (MCP) or recordings
   ▼
_tmp/voice/pN/<line_id>.mp3|wav
   │  voice_lines.py --part N --build
   ▼
_tmp/pN/voice.wav + plans/<slug>-pN.timing.json
   │  render_2d.py --part N
   ▼
_tmp/pN/render.mp4 (captions already in-frame)
   │  output_cleanup.py --part N
   ▼
videos/<slug>-pN.mp4, audio/<slug>-pN.m4a, logs/<slug>-pN-qc.json, contact.jpg
   │  qc.py --part N
```

## Scripts

### `story_schema.py`

```
python scripts/story_schema.py --validate
python scripts/story_schema.py --assets
```

Parses `STORY_PROMPT.md` into `Story / Part / Line / Character`. Reads
`VOICE_ENGINE` (`elevenlabs | recorded | edge`) and `ELEVENLABS_PLAN`
(`free | paid`). Enforces exactly one `BIDA`, a unique `voice_id` per character,
and narrator voice == BIDA voice. Derives the locked look and fallback voice per
character, the deterministic 3-layer venue spec per venue id, and validates
plans (including `pose` and `hand`). Preserves a chosen provider voice across
regenerations of `cast.json`. Exit code 1 means the story or a plan is wrong.

### `voice_lines.py`, `align.py`, `tts_tagalog.py`

```
python scripts/voice_lines.py --part 1 --manifest | --status | --build
python scripts/voice_lines.py --part 1 --export-script
```

One per-line contract for all three engines:

- **elevenlabs** — writes the tagged/plain line manifest for the MCP TTS tool,
  then assembles the files by line id. Missing lines are reported by name; never
  regenerate an existing line. Prints total characters so the agent can compare
  to the account's credits before spending any.
- **recorded** — exports a numbered script, consumes one WAV per line, trims
  silence, high-passes 70 Hz, compresses, de-esses and normalises.
- **edge** — the two Filipino voices, rate only (max ±6%), no pitch shifting.
  Long lines split at commas and ellipses into natural pauses.

`align.py` uses faster-whisper small on CPU int8 for word timings on audio the
pipeline did not synthesise; a silence-aware fallback keeps captions populated
if the model is unavailable. Duration is fitted with pauses only (including up
to 2 s at a scene change) and a longer final hold, never a global rate nudge.

### `characters.py`, `backgrounds.py`, `effects.py`, `camera.py`, `captions.py`

Pure drawing modules, no I/O:

- `characters.py` — bean body under a 15%-overlapping head, stick legs, curved
  hairlines with fringe/shadow/highlight, always-visible eyebrows, three-level
  talking mouths per expression, and at least 8 hairstyle templates.
- `backgrounds.py` — far/mid/foreground venue layers, light pool, darker
  corners, mood palettes tuned for night/contrast, and a cached 1080-px
  foreground+vignette overlay.
- `effects.py` — pop-in punctuation.
- `camera.py` — placements with 30%+ face height, non-static moves, and
  parallax crop boxes.
- `captions.py` — title bar, hook, 2 s scene labels, word chunk with a yellow
  current word, safe-area measurement, end card with animated CTA buttons.

### `render_2d.py`

```
python scripts/render_2d.py --part 1 --workers 3
```

Loops beats at 1080x1920/30 fps. Background plates render at 1.5x and are
cropped with parallax (40/100/130), then downsampled once. The acting layer adds
breathing, randomized blinks, docked tilt, speaker gaze, shock squash, fear
shrink and anger lean. Frames are piped as raw RGB into `ffmpeg`; no PNG
sequence. Writes `logs/render-pN.json` (`seconds`, `peak_mb`, QC lists).

### `output_cleanup.py`, `audio_mix.py`, `sfx.py`

```
python scripts/output_cleanup.py --part 1
```

Mixes voice + ducked music from `assets/music/` (warned and skipped if empty) +
procedural venue ambience + event SFX, masters to −14 LUFS / −1 dBTP with a
hard sample ceiling, muxes, removes `_tmp/pN/`.

### `qc.py`

```
python scripts/qc.py --part 1
```

Checks face size, establishing-shot length/venue, static frames, text safe area,
prop-over-face, text-over-text, text cropped by the frame, loudness/true peak,
no dead air (no 0.25 s window below -40 dB), caption word coverage, render time
and peak RAM, plus a 3-case self-test (prop over face, overlapping text, cropped
sign) that must all fail. Writes `logs/<slug>-pN-qc.json` and the contact sheet
`logs/<slug>-pN-contact.jpg`. Non-zero exit on failure.

## Folder layout

```
output/
  <slug>/
    videos/   <slug>-p1.mp4 … p5.mp4
    audio/    <slug>-p1.m4a … p5.m4a
    plans/    <slug>-p1.json …, cast.json, venues.json, timing.json
    logs/     render-pN.json, <slug>-pN-qc.json, <slug>-pN-contact.jpg
    recording/<slug>-pN-script.txt, pN/*.wav   (recorded engine)
    <slug>-caption.txt                          (free ElevenLabs attribution)
    _tmp/     p1/ … p5/   (deleted after a successful mux)
cache/
  tts/          Edge line audio, hash-addressed
  sfx/          procedurally generated effects
assets/
  music/        optional .mp3 beds, looped and ducked
```

`output/` contains nothing loose at its top level except story folders and
`output/_test/`.

## Captions

`CAPTIONS: on` by default. Drawn into the 1080 frame, not burned with ASS:
title bar, hook, scene labels, 1-3 word chunks with the current word in yellow
and a quick bounce, and a LIKE/FOLLOW/COMMENT end card. Everything stays 90 px
from the left/top/right, 150 px from the lower-right edge, and above the bottom
360 px.

## Budget

| stage | target per 2-minute part |
|---|---|
| TTS (first run) | network bound |
| render | **under 240 s** |
| peak RSS | **under 1536 MB** |
| mux + master | under 60 s |
