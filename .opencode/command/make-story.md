---
description: Build the next unbuilt story part, a named part, a plan only, or all remaining parts. Stops after each render for review.
agent: build
---

# /make-story — Build the next unbuilt part, a named part, or all remaining parts

Build a finished 2D Tagalog drama part from `STORY_PROMPT.md`.
`scripts/` is the crew: you write the plan, they draw it.

```
/make-story          # build the next unbuilt part, then stop
/make-story 3        # build Part 3
/make-story plan     # plan the next unbuilt part only; no voice, no render
/make-story all      # build all remaining parts in order, report after each
```

`$ARGUMENTS` selects the mode: empty means the next unbuilt part, `N` means only
Part 1-5, `plan` means plan only, and `all` means every remaining part in order.

This command is the only place that may spend voice credits, and only after
`voices_approved: true`.

## 0. Read first

1. `STORY_PROMPT.md` — confirm `MODE: FIVE_PART`.
2. `.opencode/references/style.md`, `directing.md`, `pipeline.md`, and
   `troubleshooting.md`.

## 1. Validate and choose the part

```powershell
python scripts/story_schema.py --validate
```

Fix every `PROBLEMS` line before planning. Derive `output/<slug>/`.

- No argument: the lowest-numbered part whose `rendered` flag is not true.
- `N`: only Part 1-5.
- `plan`: the next unbuilt part only.
- `all`: every part still not rendered, one at a time.

If every part is already rendered, print `/story-status` and stop.

Never render two parts at the same time.

## 2. Plan the part

Write `output/<slug>/plans/<slug>-pN.json` from the script: one line per beat,
one shot per beat, with `line_id` `pN_lMM`, exact spoken text, venue, mood,
shot, subject, camera, expressions, effects, and prop. Never invent a look;
looks are locked in `plans/cast.json`.

```powershell
python scripts/story_schema.py --assets
```

Update `output/<slug>/story_state.json`: `parts.N.planned = true`.

For `plan` mode, stop here and report the plan path.

## 3. Require approved voices and check credits

- Require `voices_approved: true` in `story_state.json`. If false, stop and
  tell the owner to run `/audition`.
- Run `python scripts/voice_lines.py --part N --manifest`.
- Call `elevenlabs_check_subscription`. Stop if the account is on the free plan.
- Print the part's total characters needed vs. the remaining balance. Stop if
  there are not enough characters.
- If the manifest reports unsafe filename characters, add a safe voice-text
  override in the plan for those line IDs before generating. On Windows, the
  illegal set is `? : * " < > | / \`.

## 4. Voice once per line

For each missing line in the manifest, make exactly one ElevenLabs MCP call with
`eleven_v3` and the line's `voice_id`. Save it as:

```
output/<slug>/_tmp/voice/pN/<line_id>.mp3
```

- Never regenerate an existing line. No second takes.
- If a call fails or the MCP disappears, stop and report every completed and
  missing line ID.
- Verify the set: every manifest line has exactly one non-empty MP3 with the
  right line ID and voice, with no missing or extra files. Stop on a mismatch.
- Assemble and align:

```powershell
python scripts/voice_lines.py --part N --status
python scripts/voice_lines.py --part N --build
```

Update `parts.N.voiced = true` only after the build succeeds.

## 5. Fit 110-125 seconds

Read the built timing. The part must land in 110-125 s.

- If short: write real added story lines into both `STORY_PROMPT.md` and
  `output/<slug>/story.md`, show them to the owner, plan only those beats,
  generate only the new line IDs, and rebuild.
- If long: trim lines or pauses in the same two story files, show the change,
  and rebuild without regenerating unchanged line IDs.
- Never lower the 110-125 s target.

## 6. Render, mux, QC

```powershell
python scripts/render_2d.py --part N
python scripts/output_cleanup.py --part N
python scripts/qc.py --part N
```

QC includes the 3-case self-test and writes the contact sheet
`output/<slug>/logs/<slug>-pN-contact.jpg`. If QC fails, stop and report; do not
ship the part.

## 7. Caption after QC

Create the platform caption only after this part passes QC. This step needs only
the story and plan: no render, no voice, no credits.

- If `output/<slug>/captions/<slug>-pN.txt` does not exist, create it now using
  the `/caption` format and rules.
- Never overwrite an existing caption file; the owner may have edited it.
- Set `parts.N.caption = true` in `story_state.json`.
- Print the caption path and whether it was created or kept unchanged.

## 8. Update state and report

Set in `output/<slug>/story_state.json`:
`parts.N.rendered = true`, `parts.N.qc = "pass"` or the real result, and
`parts.N.duration_s` from the timing.

Report:

- contact sheet path
- caption path
- QC results
- voice engine
- credits used and remaining
- duration
- render time from `logs/render-pN.json`

Then stop for review. In `all` mode, continue with the next part after the full
report, one part at a time.
