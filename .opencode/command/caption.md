---
description: Generate copy-paste captions, hashtags, and titles for rendered parts. No render, no voice, no credits.
agent: build
---

# /caption — Generate copy-paste captions, hashtags, and titles for rendered parts

Create one platform-ready caption file per part from the story and its beat plan.
Do not render, generate voice, or spend credits.

```
/caption        # latest rendered part
/caption 3      # Part 3
/caption all    # every rendered part
```

`$ARGUMENTS` selects the part: empty means the latest rendered part, `N` means
only Part 1-5, and `all` means every rendered part.

## 1. Pick the part(s)

Read `output/<slug>/story_state.json`.

- No argument: the highest-numbered part with `rendered: true`.
- `N`: Part 1-5 only, and it must be rendered.
- `all`: every part with `rendered: true`.

If nothing is rendered, say so and stop.

Read `output/<slug>/story.md` (fall back to `STORY_PROMPT.md`) and
`output/<slug>/plans/<slug>-pN.json`. The plan gives the exact beats; the story
gives the title, cast, and BIDA name. Read `BRAND_HASHTAG:` from
`STORY_PROMPT.md` if present.

Read `STORY_FORMAT` from the same header. A missing header means format 1
(legacy); format 1 captions keep the old rules. Format 2 captions use the
couples rules below.

## 2. Write the file

Path: `output/<slug>/captions/<slug>-pN.txt`. Create `captions/` if needed.
Plain UTF-8 text, exactly this shape:

```
CAPTION:
<1-3 short natural Tagalog lines, including "Part N/5">

HASHTAGS:
#tag1 #tag2 #tag3 #tag4 #tag5

YOUTUBE TITLE:
<under 70 characters, includes the story title and Part N>

POSTING CHECKLIST:
- Turn on the AI-generated content label on TikTok and YouTube if the platform asks for it.
- <the posting line for this part>
```

Posting line:

- Parts 1-4: `Post Part <N+1> within 24 hours.`
- Part 5: `Post the final part, then pin Part 1 of this story to your profile.`

## 3. Caption rules

- Write from this part's actual story and plan. Open with a hook line (question
  or feeling, not a summary) that makes people want to watch.
- **Format 2 (couples stories):**
  - Remove `I-follow para sa Part N+1` completely.
  - Parts 1-4: end with one short teaser or closing line taken from the story:
    an unresolved line or a question that makes people want the next part.
  - Part 5: end with the same closing question as the story
    (`Ikaw, kung ikaw si <BIDA name>, kaya mo bang...?`).
  - Do not use `Abangan`, `i-follow`, or `follow` in the caption.
- **Format 1 (legacy):** keep the old endings:
  - Parts 1-4: end with a cliffhanger and exactly
    `I-follow para sa Part <N+1>.`
  - Part 5: end with exactly
    `I-comment kung ano ang gagawin mo kung ikaw si <BIDA name>.`
- Keep `Part N/5` in the first line, a YouTube title under 70 characters, and
  the posting checklist.
- Never reveal a later part's planted-detail reframe. No spoilers.
- Simple spoken Tagalog; light Taglish is fine. No clickbait lies, no
  misleading claims, no engagement bait such as "comment 1 to see Part 2".
- Never copy a viral title or caption.

## 4. Hashtag rules

- Maximum 5 hashtags total. Count them.
- 1 story hashtag in CamelCase from the title, e.g.
  `Ang Lihim ni Jessa` -> `#AngLihimNiJessa`.
- 1 channel hashtag only if `BRAND_HASHTAG:` is set in `STORY_PROMPT.md`.
- Format 2: fill the rest from `#pagibig #hugot #relationship
  #kwentongpinoy #sadstory #lovestory #moveon #animatedstory`, chosen to fit
  this part's theme.
- Format 1: fill the rest from `#hugot #kwentongpinoy #pinoystory #sadstory
  #pamilya #pagibig #animatedstory`, chosen to fit this part's theme.
- No banned, misleading, unrelated, or spam tags.

## 5. Replace and record

- `/caption` and `/caption N` replace that part's existing file and say
  `replaced <path>`.
- `/caption all` replaces every rendered part's file and says so for each.
- Creating a new file says `created <path>`.
- Set `parts.N.caption = true` in `story_state.json` for every file written.
