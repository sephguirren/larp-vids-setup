# Larp-Vid — local 2D Tagalog drama factory

A 100% local, GPU-free pipeline that turns a five-part Tagalog drama into
vertical 1080x1920 / 30 fps shorts with acted vector characters, three-layer
backgrounds, word-level captions and a mastered mix.

Built for: Acer Aspire 3, Ryzen 5 7520U, Radeon integrated, 8 GB shared RAM.
No 3D, no CUDA, no cloud renderer. Voice can come from ElevenLabs (agent MCP
handoff), your own recordings, or the free Edge-TTS Filipino fallback.

## Quick start

1. Write the story with `/write-story-drama` (it writes `STORY_PROMPT.md`).
2. Run `/make-story` (or `/make-story 1`, `/make-story voice 1`,
   `/make-story record 1`).
3. Collect `output/<slug>/videos/<slug>-p1.mp4` … `p5.mp4`, the mixes in
   `output/<slug>/audio/`, the contact sheets and QC logs in
   `output/<slug>/logs/`.

## Story contract

`STORY_PROMPT.md` holds the mode, title, hook, cast, and BAHAGI 1-5. Also at the
top:

- `VOICE_ENGINE: elevenlabs | recorded | edge`
- `ELEVENLABS_PLAN: free | paid`
- `CAPTIONS: on | off` (on by default)

One character is marked `BIDA` and narrates in first person; the narrator voice
is the BIDA's voice. Every other character has a different ElevenLabs library
voice in `TAUHAN` (`voice_id=...`). Parts 1-4 end with
`Abangan ang Part N+1... i-follow para hindi mo ma-miss!`; Part 5 ends with
`I-comment kung ano ang gagawin mo kung ikaw si <Name>.`. Parts 2-5 open with
`Noong nakaraan...`. The voice step fits 110-125 s.

## Pipeline

```
story_schema.py         parse story, lock cast + unique voices + venues, validate plans
voice_lines.py          manifest → per-line audio (3 engines) → voice.wav/timing
align.py                faster-whisper word timings for generated/recorded audio
render_2d.py            acted vector frames → ffmpeg stdin, one frame at a time
captions.py             title bar, hook, scene labels, word captions, end card
backgrounds.py          far / mid / foreground venue plates, light, vignette, props
characters.py           bean body, hair, brows, mouths, hands/arms, poses
camera.py               faces, establishing exteriors, non-static moves, parallax
audio_mix.py + sfx.py   ducked music/ambience, SFX, -14 LUFS / -1 dBTP master
output_cleanup.py       mux and clean _tmp
qc.py                   face, static-frame, safe-text, prop/text boxes, dead air
verify_pipeline.py      repo, story, engine, renderer, delivery checks
```

Slash commands and references live in `.opencode/` (`opencode.json` holds the
permissions copied from the old Command Code settings). `assets/music/` is
optional and never downloaded; when it is empty a continuous procedural music
bed is synthesised so there is no dead air.

## Voice engines

- **elevenlabs (default).** `/make-story voice N` writes a line manifest; the
  agent creates one MP3 per line with the ElevenLabs MCP tool, model
  `eleven_v3`, once per line and never regenerating an existing line. Library
  voices work by voice ID; the BIDA's voice is also the narrator. A `paid` plan
  produces no attribution caption.
- **recorded.** Export a numbered script, record one WAV per line, and the
  pipeline trims, cleans and aligns it.
- **edge.** Free Filipino fallback with rate-only differences and natural
  pause splitting. Hosted, not offline.

## Targets

| stage | target per part |
|---|---|
| render | under 240 s, 3 workers |
| peak RAM | under 1536 MB total |
| delivery | 1080x1920, 30 fps, audio, 110-125 s |
| mix | -14 LUFS ±1, true peak ≤ -1 dBTP |

## Requirements

- Python 3.10+ with `numpy`, `pillow`
- `ffmpeg` / `ffprobe` on PATH
- optional: `edge-tts` (edge engine), `faster-whisper` (word alignment)

## Verify

```
python scripts/qc.py --part 1          # per-part gate + contact sheet
python scripts/verify_pipeline.py      # whole repo, tolerant of unbuilt parts
python scripts/verify_pipeline.py --strict
```
