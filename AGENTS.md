# Larp-Vid — Standing Rules

These rules apply to every session in this project. They override convenience.

## Voice credits

- Never generate a story voice line (`p{N}_l{NN}.mp3`) unless the story's voices are approved: `voices_approved: true` in `output/<slug>/story_state.json`. The one exception is `/audition`, which makes one short sample per character to obtain that approval, once each and after the credit check.
- Before any voice generation, confirm the ElevenLabs account is not on the free plan. Print the total characters needed and the remaining balance. Stop if there are not enough characters.
- Generate each line exactly once. No automatic retries, no second takes.
- If a line fails, stop and report which line IDs are complete and which failed. Never regenerate a line unless the owner explicitly asks.
- Save every voice file by line ID: `p{N}_l{NN}.mp3`.
- Before generating, check each line's text for characters illegal in Windows filenames (`? : * " < > | / \`). If found, use a safe voice text override for that line.
- If the ElevenLabs MCP is unavailable mid-part, stop and report the completed and missing line IDs.

## Keys and secrets

- Never print, log, or commit API keys, tokens, or `.env` values.
- `.env` stays in `.gitignore`.
- Redact any secret that appears in output as `***REDACTED***`.

## Story rules

- Exactly one character is `BIDA`.
- The narrator uses the BIDA's voice.
- Narration is in first person.
- Every other character has a unique voice. Never reuse a voice across characters.
- Use 3-4 speaking characters.
- Write exactly 5 parts, each 110-125 seconds when voiced.

## Voices for children

- ElevenLabs Voice Design blocks child-voice prompts. Never try to design or clone a child's voice.
- For a child character, use a short, young-sounding adult voice, or let the narrator relay the child's lines.

## Destructive actions

- Before deleting files, list exactly what will be deleted and wait for the owner's OK.
- The only exception is temp files in `_tmp/` after a successful build.

## Render budget

- A part render must finish under 360 s and peak under 2 GB. Render time is machine dependent; never trade story quality or the 110-125 s part length for it.

## Stop points

- Stop after each part's render for the owner's review unless the owner said `all`.
- Do not render multiple parts at the same time.

## Originality

- Never reuse existing viral titles, plots, or characters.
- Titles and plots are always original.
