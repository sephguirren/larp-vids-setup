# Project Summary — Handoff

## What this is

A local 2D Tagalog cartoon-drama factory. `STORY_PROMPT.md` holds a 5-part
series; `/write-story-drama` writes it, `/make-story` plans, voices, renders and
muxes it into five vertical videos (1080x1920, 30 fps, 110-125 s each).

No 3D, no GPU, no cloud render. Characters, venues and props are drawn from
shapes in Python. Frames are piped straight into ffmpeg — no PNG sequences, no
full part held in memory. Captions are drawn into the frame.

## Hardware target

Acer Aspire 3, Ryzen 5 7520U, Radeon integrated, 8 GB shared RAM.
Render budget: < 240 s and < 1536 MB total peak per part (3 workers).
Mix budget: −14 LUFS ±1, true peak ≤ −1 dBTP.

## Flow

```
/write-story-drama  →  STORY_PROMPT.md (MODE: FIVE_PART, VOICE_ENGINE, TAUHAN, BAHAGI 1-5)
/make-story         →  plans → cast.json/venues.json → voice → render → mix/mux → qc
```

Per part:

1. `output/<slug>/plans/<slug>-pN.json` — beat plan (one line, one shot).
2. `python scripts/story_schema.py --assets` — locks `cast.json` + `venues.json`
   (keeps an already-chosen provider voice).
3. `python scripts/voice_lines.py --part N --manifest` — line ids, voice ids,
   character count. The agent generates any missing line with the ElevenLabs
   MCP tool (or records WAVs, or runs Edge).
4. `python scripts/voice_lines.py --part N --build` — per-line chain, local
   alignment, pause-based duration fit, `voice.wav` + `timing.json`.
5. `python scripts/render_2d.py --part N --workers 3` — acted frames → ffmpeg.
6. `python scripts/output_cleanup.py --part N` — music/ambience/SFX master, mux,
   delete `_tmp/`.
7. `python scripts/qc.py --part N` — 15 checks + contact sheet.

## Where things live

| path | purpose |
|---|---|
| `scripts/story_schema.py` | parse/validate story, slug, cast + venue derivation, plan validation |
| `scripts/voice_lines.py` | one per-line contract for elevenlabs / recorded / edge |
| `scripts/align.py` | faster-whisper small, CPU int8 word timings; safe fallback |
| `scripts/tts_tagalog.py` | Edge-TTS synthesis backend (fallback engine) |
| `scripts/characters.py` | bean body, 12 hair templates, brows, 3-level talking mouths |
| `scripts/backgrounds.py` | 7 venues, 3 parallax layers, light pools, foreground band |
| `scripts/effects.py` | overlay effects with pop-in overshoot |
| `scripts/camera.py` | framing, non-static moves, parallax crop boxes |
| `scripts/captions.py` | title bar, hook, scene labels, yellow-word captions, end card |
| `scripts/render_2d.py` | beat loop, acting layer, frame pipe, QC records |
| `scripts/audio_mix.py` | ducked music, ambience, SFX, −14 LUFS master |
| `scripts/sfx.py` | procedural SFX and ambience with numpy |
| `scripts/output_cleanup.py` | mux voice/music, clean `_tmp/` |
| `scripts/qc.py` | per-part gate + contact sheet |
| `scripts/verify_pipeline.py` | whole-repo gate (`--strict` for release) |
| `.opencode/command/` | `/write-story-drama`, `/make-story` |
| `.opencode/references/` | style, directing, pipeline, troubleshooting |
| `opencode.json` | permissions migrated from Command Code settings |
| `assets/music/` | optional music beds (never downloaded) |
| `cache/tts/`, `cache/sfx/` | hash-addressed Edge lines, generated effects |

## Voices

`VOICE_ENGINE: elevenlabs | recorded | edge` at the top of `STORY_PROMPT.md`.
ElevenLabs is a handoff: the pipeline writes
`_tmp/voice/<slug>-pN-lines.json`, the agent calls the MCP text-to-speech tool
per line with `eleven_v3`, and `--build` assembles and aligns. Library voices
work directly by `voice_id`; every character has a unique one, and the `BIDA`
character's voice is also the narrator. `ELEVENLABS_PLAN: paid` removes the
"Voice: ElevenLabs" attribution caption. Generate once per line, never retry,
and check the account's character count before spending.

Recorded mode exports a numbered script and consumes one WAV per line. Edge is
the free Filipino fallback (rate only, no pitch shifting). Edge-TTS and
ElevenLabs both need internet; there is no offline neural TTS.

## Story contract

- `MODE: FIVE_PART`, `PAMAGAT`, `VOICE_ENGINE`, `ELEVENLABS_PLAN`, `CAPTIONS`
  (on), `HOOK` (≤15 words, first person), `TAUHAN` (2-5 characters, exactly one
  `BIDA`, unique `voice_id` per character), `BAHAGI 1` … `BAHAGI 5`.
- Narration is the BIDA's first person; `NARRATOR` uses the BIDA's voice.
- Parts 1-4 end with `Abangan ang Part N+1... i-follow para hindi mo ma-miss!`
- Part 5 ends with `I-comment kung ano ang gagawin mo kung ikaw si <Name>.`
- Parts 2-5 open with `Noong nakaraan...`.
- 240-290 words per part; `voice_lines.py` fits 110-125 s with pauses only.

## Verification

```powershell
python scripts/qc.py --part 1                # 15 checks + contact sheet
python scripts/verify_pipeline.py            # during the build
python scripts/verify_pipeline.py --strict   # release gate
```

QC requires: 1080x1920/30 fps/audio/110-125 s, every head ≥30% frame height,
≤2 s establishing shots, no 1 s static window, text inside the safe area, no
prop over a face, −14 LUFS ±1, true peak ≤ −1 dBTP, captions for every line,
render under 240 s, peak RAM under 1536 MB.

## Current state — Part 1 delivered

Round 2 is implemented and Part 1 is rendered with ElevenLabs `eleven_v3`:
**112.0 s**, 1080x1920 / 30 fps, audio present, **QC 19/19 pass** including the
3-case self-test and **0 dead-air dips**. Render: **171 s, 1349 MB peak**.
Mix: **−14.0 LUFS / −1.1 dBTP**. Cast: Jessa/narrator Nene, Marco Luigi,
Perlita Aila Comla, Dennis Arcel, Mia Cielle (speed 1.05, `[giggles]`).

Narration is first person (Jessa as `BIDA`), narrator voice == BIDA voice,
hands/props use body → prop → hand, the prop ECU has no face, and there is a
4 s house establishing exterior. Captions never cross a line, preserve the
script's original text, and the end card is still `ABANGAN ANG PART 2`.

The five audition files are kept in `output/ang-lihim-ni-jessa/auditions/`.
Account usage after Part 1: **743 / 40,000** characters. Do not render Parts 2-5
until the owner approves Part 1.

