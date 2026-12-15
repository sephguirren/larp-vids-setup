---
description: Print a read-only table of every part's planned/voiced/rendered/QC/duration/caption state, voice approval, credits, and the next suggested command.
agent: build
---

# /story-status — Show one story's build state, credits, and next command

Print a read-only status report. Do not plan, generate voice, render, or edit any
file.

`$ARGUMENTS` may name a story by slug or title. With no argument, use the slug
from the current `STORY_PROMPT.md`; if that is absent and only one story folder
exists, use it; otherwise ask which story.

## 1. Read the state

Read `output/<slug>/story_state.json`. If it is missing, say so and stop; suggest
running `/write-story-drama` only if the story has no folder yet.

## 2. Print the table

Show:

```
Story: <title> (<slug>)
Voices approved: yes/no

Part  Planned  Voiced  Rendered  QC      Duration  Caption
1     yes      yes     yes       pass    112.0 s   yes
2     no       no      no        -       -         no
...
```

Use `-` for missing values. Then show:

- **Credits:** call `elevenlabs_check_subscription` and print used and
  remaining. If the MCP is unavailable, print `unknown (MCP unavailable)`.
- **Next command:** derive it from the state:
  - voices not approved → `/audition`
  - a rendered part has no caption → `/caption N` (or `/caption all`)
  - next part not planned → `/make-story` (or `/make-story N`)
  - next part planned but not voiced/rendered → `/make-story N`
  - latest rendered part not reviewed → review it
  - all five rendered → `/make-story all` is done; choose a new story with
    `/write-story-drama`

Keep it to one table and a few short lines.
