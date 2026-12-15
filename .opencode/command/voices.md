---
description: List the ElevenLabs voices in the workspace and propose one unique voice per character. No audio, no credits.
agent: build
---

# /voices — List workspace voices and propose a unique voice map

List the ElevenLabs voices in this workspace, then propose a voice for each
character in the current story. Do not generate audio and do not spend credits.

## 1. List the voices

Use the ElevenLabs MCP to list the voices already in the owner's voice library.
If the MCP is unavailable, say so and stop.

Write `output/<slug>/voices.json` (or `voices.json` in the project root when no
story is open) with one entry per voice:

```json
{
  "voices": [
    {
      "name": "Nene",
      "id": "voice_id",
      "gender": "female",
      "age": "adult",
      "style": "warm, calm",
      "filipino": true,
      "used_by": ["Jessa", "NARRATOR"]
    }
  ]
}
```

Put Filipino voices first. Use `used_by: []` for voices the current story does
not use. Print a short table: name, ID, gender/age, style, used by.

## 2. Propose the mapping

If a story is open, read its `PAMAGAT:` and `TAUHAN:`. Inside
`output/<slug>/voices.json`, add a `proposed_map` object keyed by character:

```json
"proposed_map": {
  "Jessa": {"name": "Nene", "id": "voice_id", "role": "BIDA + NARRATOR"},
  "Marco": {"name": "Luigi", "id": "voice_id", "role": "support"}
}
```

Rules:

- One unique voice per character. Never reuse a voice across characters.
- The narrator is not a separate voice: `NARRATOR` uses the BIDA's voice.
- Match apparent age and gender. A child uses a short, young-sounding adult
  voice or is relayed by the narrator; never design or clone a child's voice.
- Match the BIDA's gender for narration: a male BIDA prefers a calm male voice
  (for example Pepe or Luigi); a female BIDA prefers Nene or Cielle. Confirm the
  actual IDs in the workspace voice list.
- The couple's two leads must be easy to tell apart (different gender or clearly
  different pitch). If two leads would sound alike, say so and propose an
  alternative.
- If there are not enough suitable voices, say so and stop. Never reuse one as
  a fallback.

Print the proposed map and the reason for each choice. This is a proposal only:
`voices_approved` stays `false` and `story_state.json` is not changed until the
owner approves auditions. No audio is generated here.
