# Slash Commands — Larp-Vid

Custom commands live in `.opencode/command/`. Each file is one command; opencode
loads the body as the command template and substitutes `$ARGUMENTS`.

| Command | File | What it does |
|---|---|---|
| `/write-story-drama [idea]` | `write-story-drama.md` | Writes a new original 5-part Tagalog hugot drama into `STORY_PROMPT.md`, saves the previous story, creates `output/<slug>/story_state.json` and `story.md`, then proposes the cast voices and stops. Optional `idea` is a theme or situation hint. |
| `/voices` | `voices.md` | Lists the ElevenLabs voices in the workspace, writes `voices.json`, and proposes one unique voice per character. No audio is generated. |
| `/audition` | `audition.md` | Generates one short audition sample per character to `output/<slug>/auditions/`, once each, after the credit check. On approval it sets `voices_approved: true` and writes the final `voice_map` to `story_state.json` and `plans/cast.json`. |
| `/make-story` | `make-story.md` | Builds the next unbuilt part, then stops. |
| `/make-story N` | `make-story.md` | Builds only Part N (1-5). |
| `/make-story plan` | `make-story.md` | Writes the plan for the next unbuilt part only; no voice, no render. |
| `/make-story all` | `make-story.md` | Builds all remaining parts in order, one at a time, with a report after each. |
| `/story-status [slug]` | `story-status.md` | Prints a read-only table of every part's planned/voiced/rendered/QC/duration/caption state, voice approval, credits, and the next suggested command. |
| `/caption` | `caption.md` | Creates a caption for the latest rendered part. |
| `/caption N` | `caption.md` | Creates or replaces the caption for Part N. |
| `/caption all` | `caption.md` | Creates or replaces captions for every rendered part. |

## Build flow

```
/write-story-drama  →  /voices  →  /audition  →  approval
→  /make-story plan  →  /make-story 1  →  review
→  /make-story 2 …  →  /story-status  →  /caption
```

## Safety gates

- `/audition` and `/make-story` are the only commands that may generate voice audio.
- `/make-story` refuses to voice anything unless `voices_approved: true`.
- Every voice line is generated once, by line ID (`p{N}_l{NN}.mp3`), with no retries.
- Part builds stop for review after each render unless `/make-story all` is used.
- No renders run in parallel.
