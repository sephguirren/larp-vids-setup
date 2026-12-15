# Troubleshooting

## `story_schema.py` exits 1

Read the `PROBLEMS` block. The usual causes:

- `MODE must be 'FIVE_PART'` — an old mode line is still in the file.
- `BAHAGI N is missing or empty` — a header is misspelled (`BAHAGI 3 :` with a
  space, or `BAGAHI`). Headers are `BAHAGI <n>:` at the start of a line.
- `part N is missing the 'Abangan ang Part N+1' CTA` — the CTA must be in the
  spoken text of the last line, with that exact phrase.
- `part 5 is missing the closing comment CTA` — needs
  `I-comment kung ano ang gagawin mo kung ikaw si <Name>.`
- `part N does not open with 'Noong nakaraan'` — the recap phrase goes in the
  first 600 characters of the part.
- `speaker 'X' is not in TAUHAN` — a name was misspelled in a line.
- `VOICE_ENGINE` not one of the three values, or `ELEVENLABS_PLAN` not free /
  paid — fix the header.

## Voice

**Missing lines.** `voice_lines.py --build` names every missing line id. Create
only those files in `_tmp/voice/pN/` and re-run. Never regenerate a line that
already exists.

**Credits.** `--manifest` prints the part's tagged/plain character count. Check
the ElevenLabs account's remaining credits before generating. If the part would
exceed them, stop and tell the owner.

**Voice Design is paywalled.** On the free plan `text_to_voice` returns
`feature_not_available`, and shared-library voices only work after the owner
adds them to the workspace. Do not silently drop to Edge; ask. Premade voices
work but may carry an English accent on Tagalog.

**Alignment model missing.** `align.py --check` says what failed. The silence-
aware fallback still writes word timings, but captions are coarser. Reinstall
`faster-whisper` for the small CPU int8 model.

**Part is 1:40 and will not grow.** Pauses already go up to 2 s at scene
changes. Add words to the script — the voice report says how many. Do not lower
the 110-125 s window and do not ship a 1:30 part.

**Part is 2:10.** Cut lines, then re-run. A global rate nudge is not part of
this pipeline.

**A character sounds wrong.** Change that character's provider voice id in
`plans/cast.json` (it is preserved across `--assets`) or their `rate` in
`TAUHAN`. Edge only, max ±6%, no pitch shifting.

## Render

**Faces too big / cropped.** Check `camera.HEAD_FRACTION`; every shot must keep
the head at 30%+ of frame height. The age scale is floored at 0.92 on screen.

**Frames are soft.** Layers render at 1.5x (`SCENE_SCALE`) and are downsampled
once. Do not lower it to fix speed; use `--workers` instead.

**Render is slow.** Workers default to 3 (`RENDER_WORKERS`). Each worker holds a
venue cache; four is the practical ceiling on 8 GB shared RAM.

**Peak memory over 1.5 GB.** Too many workers, or a full frame sequence is being
held. Frames must go straight to ffmpeg stdin.

**ffmpeg exits immediately.** 1080×1920×3 bytes must match
`-s 1080x1920 -pix_fmt rgb24 -f rawvideo`.

**Mouths do not move.** Re-run `voice_lines.py --part N --build`; the plan's
timing carries the envelopes.

**Static frames / text out of bounds.** These are in `logs/render-pN.json` under
`qc`; fix the plan (move, shot) or the caption text, then re-render that part.

**A character changes clothes.** `cast.json` was regenerated from a changed
`TAUHAN`. Revert the `hitsura` line; it is locked across all five parts.

## Mux and master

**Video and audio drift apart.** The render used the beat durations, the mix
used the timing file. They both come from the same `voice_lines.py` run.

**Music drowns the voice.** Ducking is sidechain-based. Lower `MUSIC_BASE` in
`audio_mix.py` rather than raising the voice.

**True peak still over −1 dBTP.** `audio_mix.master()` converges in up to three
passes with a hard sample ceiling; if it cannot, the source has near-continuous
peaks. Check the SFX/ambience gains.

**`_tmp/` is still there.** The mux failed or the part number was wrong. Nothing
is deleted until the mp4 is written and probed.

## Verification

```
python scripts/qc.py --part N
python scripts/verify_pipeline.py
python scripts/verify_pipeline.py --strict
```

`qc.py` is the per-part gate and also writes the contact sheet. `--strict`
turns every `SKIP` into a failure, so run it only when all five parts exist.
