---
description: Generate exactly one short audition MP3 per speaking character, once each, after the credit check.
agent: build
---

# /audition — Generate one short audition line per character

Create one audition MP3 per speaking character so the owner can approve the
voices. This is the only voice generation allowed before `voices_approved` is
true. Generate exactly one line per character, once, with no retries.

## 1. Preconditions

- Require an open story with `PAMAGAT:` and `TAUHAN:`.
- Use the proposed map in `output/<slug>/voices.json`; if it is missing, run the
  `/voices` mapping step first and stop.
- Require `output/<slug>/story_state.json`.
- Call `elevenlabs_check_subscription`. If the account is on the free plan,
  stop. Print the total audition characters needed and the remaining balance;
  stop if there are not enough characters.

## 2. Pick one line per character

For each character except `NARRATOR`, choose the most characteristic short line
from the story, at most about 15 words. `NARRATOR` is not a separate audition:
the BIDA's voice covers narration.

If a chosen line contains any of `? : * " < > | / \` (or other Windows-illegal
filename characters), keep the spoken text but use a safe filename.
Sanitize `<character>` to a safe filename and report any rename.

## 3. Generate once

For each character, make exactly one ElevenLabs text-to-speech call using
`eleven_v3` and the proposed `voice_id`. Save it as:

```
output/<slug>/auditions/<character>.mp3
```

No second takes. If a call fails, stop immediately and report which characters
are complete and which are missing. Never regenerate a completed file.

Print the characters billed, the total characters sent, and the credits used
(account balance before vs. after, or the character count if the balance is not
reported).

## 4. Stop and wait

Stop after the auditions. Do not generate story lines, plan, render, or mux.

When the owner says the voices are approved:

1. Set `voices_approved: true` in `output/<slug>/story_state.json`.
2. Write the final `voice_map` there:
   `{"<character>": {"name": "<voice name>", "id": "<voice_id>"}}`.
3. Write the same mapping into `output/<slug>/plans/cast.json` (`voice_id`,
   `voice_name`, `model_id: eleven_v3`, `engine: elevenlabs`), and point the
   narrator voice at the BIDA's voice. Do not change any look fields.
