---
description: Write a new original 5-part Tagalog hugot drama into STORY_PROMPT.md, create its story folder, then propose cast voices and stop.
agent: build
---

# /write-story-drama — Write a new 5-part Tagalog hugot drama and propose its voices

Write an original 5-part Tagalog drama into `STORY_PROMPT.md`, create its story
folder, then run the voice-mapping step and stop. Do not plan, voice, render, or
spend credits.

`$ARGUMENTS` is an optional hint (theme, situation, object, or emotion). If it is
empty, choose an original theme from the genre guide.

## 1. Genre guide

- **Major topic: couples and romantic relationships.** The story is about two
  people in love: a love that ended or could not be, a reunion after years,
  letting go, a promise made long ago, a partner's secret, a long-distance or
  OFW relationship, someone who chose a calling or duty over love, a marriage
  under strain, an ex who returns, unspoken feelings, or loving someone who
  loves someone else.
- **Minor topic: family.** Parents, siblings, children, and in-laws appear only
  as pressure or background around the couple, never as the main story.
- **Tone:** sad or bittersweet by default; hope is allowed. Keep it gentle: no
  graphic violence, abuse, or sexual content; no self-harm depiction.
- **Title:** a small object or everyday phrase, 1-4 words, in Tagalog or
  Taglish. The title must carry the story.
- **Planted detail:** put one ordinary detail in Part 1 (an object, phrase, or
  habit) that looks unimportant. Reframe it at the Part 4/5 reveal so it means
  something new.
- **Cast:** 2-4 speaking characters: the two leads plus 1-2 supporting. Exactly
  one is `BIDA`; the BIDA narrates in first person. The BIDA may be male or
  female; vary it across stories.
- **Language:** simple, natural spoken Tagalog. Light Taglish is fine. Short
  sentences. No textbook formality, no copied lyrics or dialogue.
- **Pacing:** exactly 5 parts, 240-290 Tagalog words each (about 110-125 s when
  voiced). Follow the five-part arc in section 2. Parts 2-5 open with a 1-2
  sentence recap starting `Noong nakaraan...`.
- **Originality:** never reuse an existing viral title, plot, or character.
  Check every existing `output/*/story.md` before writing so the title and
  theme do not repeat. If an example story is supplied, use it only as a
  reference for tone and structure: quiet first-person narration, a surprise
  relationship reversal, a reflective lesson paragraph, and a closing question
  to the audience. Never copy its plot, names, setting, or sentences.

## 2. The five-part arc

Each part is 240-290 Tagalog words, about 110-125 s when voiced.

| Part | Role | What happens |
|---|---|---|
| 1 | **Hook + setup** | A spoken hook in the first 3 seconds. Introduce the couple, the planted detail, and the first crack. End on an unresolved moment. |
| 2 | **Rising action** | The relationship is tested. Complications grow, and the reader learns something that changes what Part 1 meant. End on a turn. |
| 3 | **Climax** | The biggest confrontation or revelation. The decision is made. End on the immediate aftermath, still unresolved. |
| 4 | **Falling action** | The consequences. The characters live with the choice, and the planted detail comes back with a new meaning. |
| 5 | **Resolution + reflection** | A quiet resolution, a short reflective lesson about love, and a closing question to the audience (see Endings below). |

### Endings (format 2)

- **Parts 1-4** end on a story line that leaves the moment unresolved: a line of
  dialogue, a discovery, or a narration beat. Do not write a call to action.
  The last 3 spoken lines must not contain `Abangan`, `i-follow`, `follow`,
  `like`, `comment`, `Part 2`, or `susunod`.
- **Part 5** ends with a short reflective lesson (2-4 sentences, in the BIDA's
  voice, about what this love taught them) and then one closing question to the
  audience, in the form
  `Ikaw, kung ikaw si <BIDA name>, kaya mo bang...?`
  The final spoken line must end with a question mark. Use the safe-filename
  rule so the `?` never breaks a filename.

## 3. Protect the previous story

Before overwriting `STORY_PROMPT.md`, read its current `PAMAGAT:` and derive the
old slug (lowercase, accents stripped, spaces to hyphens). If
`output/<old-slug>/story.md` does not exist, copy the current `STORY_PROMPT.md`
there first. Never overwrite an existing saved `story.md`.

## 4. Write the story

Write `STORY_PROMPT.md` with exactly this schema (markers verbatim):

```markdown
MODE: FIVE_PART
STORY_FORMAT: 2
END_CARD: minimal
PAMAGAT: <title>
VOICE_ENGINE: elevenlabs
ELEVENLABS_PLAN: paid
CAPTIONS: on
HOOK: <one spoken first-person line from the BIDA, max 15 words, heard in the first 3 seconds>

TAUHAN:
- <Name> | BIDA | <age> | <lalaki/babae> | voice_id=<id> voice_name=<label> | <hair_style, skin, shirt, accessories> | <personality>
- <Name> | <age> | <lalaki/babae> | voice_id=<different id> voice_name=<label> | <hair_style, skin, shirt, accessories> | <personality>

BAHAGI 1:
NARRATOR: <first-person hook line>
<Name>: [direction] <line>
...

BAHAGI 2:
NARRATOR: Noong nakaraan, <short first-person recap>.
...

BAHAGI 3:
...

BAHAGI 4:
...

BAHAGI 5:
...
```

`STORY_FORMAT: 2` selects the couples rules. A story with no `STORY_FORMAT`
header is legacy format 1 and keeps the old spoken CTAs and old end card.
`END_CARD` is `minimal` (default for format 2), `full`, or `off`.

Rules:

- Exactly one `BIDA`. The narrator reuses the BIDA's `voice_id`; every other
  character has a different `voice_id`. Use the unique IDs proposed by the
  `/voices` mapping step; they may change only at audition approval.
- Narration is first person. `NARRATOR` lines use the BIDA's voice and a softer
  delivery. Other characters never narrate.
- Each line starts with the speaker name and a colon. Stage directions go in
  `[brackets]` and are never spoken.
- Use only these direction tokens: expressions (`neutral`, `nervous`,
  `shocked`, `smug`, `angry`, `sad`, `crying`, `happy`, `suspicious`, `tired`,
  `embarrassed`); shots (`CU`, `ECU`, `TWO_SHOT`, `LINEUP`, `WIDE`,
  `ESTABLISH`, `MED`, `OTS`, `DUTCH`, `POV`); moves (`hold`, `slow_push_in`,
  `snap_zoom`, `pan_lineup`, `tilt_down`); effects (`sweat_drop`, `tears`,
  `blush`, `anger_vein`, `exclaim`, `question`, `sparkle`, `prop_glow`,
  `label`, `vignette`, `shake`); poses (`stand`, `sit`, `walk`, `tied`);
  hands (`hold_front`, `hold_side`, `point`, `raise`, `on_table`,
  `hands_clasped`); moods (`day`, `hapon`, `gabi`, `tension`, `blackout`,
  `red`, `pov_lamp`, `flashback`); and `pause`.
- **Shot guidance:** `MED` for natural dialogue (waist up, one or two people);
  `OTS` for a tense exchange over a listener's shoulder; `POV` for a first-person
  look at a phone, paper or object the viewer holds; `DUTCH` only on a shock or
  tension beat (max 2 per part). Use at least one `MED` or `OTS` per scene and
  never repeat the same shot more than three beats in a row. `LOW` and `HIGH`
  are not supported; the planner substitutes `CU` and `ESTABLISH`.
- **Props:** `phone`, `envelope`, `letter`, `payslip`, `ring`, `money`, `key`,
  `ball`, `photo`, `cup`, `bag`, `ticket`, `jacket`, `plane`, `calendar`,
  `bouquet`, `candy_tin`, `candy`, `small_box`. The bouquet uses `hold_front`
  and stays below the face.
- Do not add shot lists, timing notes, scene headings, or Markdown headings
  inside the story body.

### Venues

Use a venue id from this list, with a `_day` or `_gabi` variant, e.g.
`sala_gabi`, `karinderya_gabi`. Each venue already has three layers, a light
source and a foreground edge; signs and posters appear only when the story
mentions them.

- General: `sala`, `kusina`, `kwarto`, `classroom`, `cafe`, `office`,
  `city_street`, `park`, `convenience_store`, `mrt_station`.
- Filipino: `sari_sari`, `karinderya`, `jeepney`, `barangay_court`,
  `hospital_hallway`, `boarding_house`, `ph_street`, `simbahan`,
  `parish_office`, `pawnshop`.

`simbahan` is a church interior (pews, aisle runner, arched windows, cross and
altar); `parish_office` is a wood-paneled office with a desk, chair, shelf and a
framed cross. `pawnshop` is a grilled counter window, shelves of icon-only items
and a hanging bulb. Use `simbahan_gabi` for a quiet night scene and
`simbahan_day` for a wedding.

An unknown venue id falls back to the closest builder venue and logs a warning;
never reuse another story's venue.

### Design version 2 looks

New stories use design version 2 automatically. `python scripts/story_schema.py
--assets` writes `design_version: 2` into the new `cast.json`; never add that
field by hand and never ask the owner to choose a version.

Pick hairstyles and accessories in the `hitsura` field:

- `bob_sidebangs` for adult women (soft side-swept fringe, shoulder-framing
  locks).
- `parted_crop` for men (structured side-part, contrasts with female shapes).
- `pigtails` only for a girl with `scale < 0.85` (age 12 or under). It is a
  hairstyle, not an accessory.
- Other hairstyles: `bowl`, `long_straight`, `straight_fringe`, `bob`, `pixie`,
  `bun`, `ponytail`, `spiky`, `messy`, `curly`, `undercut`, `cap`.
- `badge_card` only with `lanyard`; `polo_collar` for office or older male
  characters; `eyebags_tired` for overworked or sleepless characters;
  `pocket_seam` for a shirt/uniform chest pocket.
- `clerical_collar` for a priest (white throat tab over a dark shirt);
  `suit_tie` for a groom or formal male (suit V, white inner shirt and tie).
- `ring_pendant` is a small ring on a thin chain at the chest. Add it to
  `hitsura` with `ring_pendant_from=<part>` to switch it on from that part, e.g.
  `ring_pendant_from=3` for Parts 3-5 only. A plan beat may also override it
  with `accessories`, `accessory_add`, or `accessory_remove`.
- `wedding_dress` + `bridal_veil` for a bride. The dress is ivory and keeps its
  dark outline; the veil sits behind the hair and shoulders, never over the
  face. Avoid pale cream walls behind her.
- `bouquet` is a prop, used with `hold_front` for a bride.
- Existing accessories remain: `cap`, `sunglasses`, `round_glasses`,
  `hair_clip`, `lanyard`, `hoodie_strings`, `collar`, `blush`.

The asymmetric brows, `teary`/`half_lidded` eyes and sleeve/mitten edge shadow
are automatic in version 2. Do not add accessory tags for them. If a look omits
`hair_style`, version 2 defaults to `bob_sidebangs` for an adult woman,
`parted_crop` for a man, and `pigtails` for a girl with `scale < 0.85`.

## 5. Create the story state

Derive the slug from `PAMAGAT:`.

Create `output/<slug>/story_state.json`:

```json
{
  "slug": "<slug>",
  "title": "<title>",
  "story_file": "story.md",
  "voices_approved": false,
  "voice_map": {},
  "parts": {
    "1": {"planned": false, "voiced": false, "rendered": false, "qc": "", "duration_s": 0, "caption": false},
    "2": {"planned": false, "voiced": false, "rendered": false, "qc": "", "duration_s": 0, "caption": false},
    "3": {"planned": false, "voiced": false, "rendered": false, "qc": "", "duration_s": 0, "caption": false},
    "4": {"planned": false, "voiced": false, "rendered": false, "qc": "", "duration_s": 0, "caption": false},
    "5": {"planned": false, "voiced": false, "rendered": false, "qc": "", "duration_s": 0, "caption": false}
  }
}
```

Then save a copy of `STORY_PROMPT.md` as `output/<slug>/story.md`.

## 6. Voice mapping, validate, then stop

Run the same voice-mapping step as `/voices`: list the workspace voices, write
`output/<slug>/voices.json`, and propose one unique voice per character
(narrator = BIDA's voice, matched to age and gender). If there is a child
character, follow the child-voice rule.

Match the BIDA's gender when choosing narration: a male BIDA prefers a calm
male narration voice (for example Pepe or Luigi in this workspace); a female
BIDA prefers Nene or Cielle. Always confirm the actual IDs through `/voices`.
Keep every character on a unique voice and the narrator on the BIDA's voice.
The couple's two voices must be easy to hear apart (different gender or clearly
different pitch); if two leads would sound alike, say so in the proposal.

Put the proposed `voice_id` and `voice_name` into each `TAUHAN` line, then run
`python scripts/story_schema.py --validate` and fix every `PROBLEMS` line.
Recopy the final `STORY_PROMPT.md` to `output/<slug>/story.md`. Do not generate
any audio.

Stop and show:

- the title, slug, spoken hook, and `STORY_FORMAT` / `END_CARD` values
- the cast with BIDA marker, age, and proposed voice, and whether the two leads
  are easy to tell apart
- the planted Part 1 detail and where it reframes
- words per part and how each part ends (Parts 1-4 unresolved, Part 5 reflective
  lesson plus closing question)
- anything invented because the premise was thin

Then tell the owner to run `/audition`. Do nothing else.
