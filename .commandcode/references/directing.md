# Directing: a line becomes a shot

The camera does almost all the motion. Characters do not walk around; they are
framed, cut, pushed in on, and reacted to. This is a comic strip that talks.

## One beat = one line = one shot

Cut on almost every line. A beat lasts exactly as long as its TTS line plus the
pause that follows it. Typical shot length: **2-5 s**. If a line is under about
1.2 s, either merge it into the previous beat as a second sentence or give it a
`hold` with no move, so the cut does not flicker.

## Choosing the shot

| shot | framing | use it for |
|---|---|---|
| `CU` | head fills ~60% of frame width, upper body visible | default for dialogue and reactions |
| `ECU` | a prop, or just the eyes | a reveal: the ring, the payslip, the message on the phone |
| `TWO_SHOT` | two characters overlapping, both readable | confrontations, confessions, arguments |
| `LINEUP` | 3+ characters, cropped at the frame edges | a group reaction, a family, a barkada |
| `WIDE` | the room or street, people small | establishing a place, or a beat that needs air. Rare |
| `ESTABLISH` | a 2-4 s exterior, full-body characters small | open a new location: house at night, skyline, van, staircase |
| `MED` | waist up, heads ~35-45% of frame height | natural dialogue; one or two people, less pressure than `CU` |
| `OTS` | listener's back-of-head at the lower edge, speaker facing camera | tense exchanges, secrets, "he is talking to me" irony |
| `POV` | the viewer's hands hold a phone/paper/object in the foreground | a message, a letter, a reveal the audience is holding |
| `DUTCH` | the whole frame tilted 8-15°, eased in and out | shock, chaos, a threat landing. Max 2 per part |

Do not use `ECU` twice in a row. Do not use `WIDE` or `ESTABLISH` for an
emotional line. Never use `ESTABLISH` on an empty interior.

`LOW` and `HIGH` are not supported by the flat cast. If a plan asks for them,
the planner substitutes `CU` (slow upward push) or `ESTABLISH`/`WIDE` and logs a
warning. Never crash on an unsupported token.

### Shot variety

- No more than three consecutive shots of the same type.
- Each scene uses at least one `MED` or `OTS`.
- Use `DUTCH` only on a shock or tension beat.
- Every shot still moves (drift, push-in or pan). No static frames.
- In `DUTCH`, captions, the title bar and labels are drawn after the camera
  tilt, so they stay upright and inside the safe area. The scene rotates; the
  text does not.
- In `OTS`, the back-of-head silhouette may cross the frame edge but must never
  cover the speaker's face. In `POV`, the prop must stay clear of the subject's
  face box.

## Choosing the move

| move | what it does | use it for |
|---|---|---|
| `hold` | static | filler lines, jokes, deadpan |
| `slow_push_in` | 1.00 → ~1.15 across the shot | pressure, realisation, intimacy |
| `snap_zoom` | fast punch-in on the first frame | a reveal or a shock, never twice in a row |
| `pan_lineup` | slides across faces | showing a room's reaction |
| `tilt_down` | head → prop | "look at what is in his hand" |

All moves are smoothstep-eased. No whip pans, no zooms that reverse mid-shot.

## Blocking inside the frame

- The speaker is the `subject`. In a two-shot, the speaker is still first.
- `background_chars` go behind and to the sides, cropped by the frame edge.
- A character's position is implied by `subject` order and the shot type. Do not
  write coordinates in the plan; the camera module blocks the scene.
- Props attach to a hand at chest/belly height, layered body → prop → hand, never
  at the chin or in front of a face. `hand` chooses `hold_front`, `hold_side`,
  `point`, `raise`, `on_table` or `hands_clasped`. The `bouquet` prop uses
  `hold_front` and stays below the face.
- `pose` chooses `stand`, `sit` (chair/bench visible), `walk` (bob + alternating
  legs) or `tied`. A prop `ECU` is a torso-only composition: prop and hands with
  the body behind and the face out of frame.

## Wedding and church vocabulary

- `clerical_collar` — a priest at a church or parish office; white throat tab
  over a dark shirt.
- `suit_tie` — a groom or a formal male guest; suit V, white inner shirt, tie.
- `wedding_dress` — a bride; ivory torso with a neckline seam and waist fold.
- `bridal_veil` — a bride; soft veil behind the hair and shoulders. It never
  covers the face or `face_box`.
- `hands_clasped` — praying, pleading or a quiet vow at chest height.
- Prop `bouquet` — a bride holding flowers with `hold_front`.
- Venues `simbahan_day`/`simbahan_gabi` (church) and
  `parish_office_day`/`parish_office_gabi` (parish office). Keep a bride in
  white against the mid-to-dark church wall, never a pale cream wall.

## Expressions per beat

Every visible character needs an expression. Speakers get the mouth animation
automatically; listeners do not move, so their expression is the acting.

- reveal → `shocked`, `suspicious`
- lie → `smug`, `suspicious`
- threat → `angry`, `tired`
- grief → `sad`, `crying`
- relief → `happy`, `neutral`
- shame → `embarrassed` (blush), `tired`

Never leave the same listener on `neutral` for consecutive beats.

## Effects as punctuation

One or two per dramatic line, none on setup lines.

| moment | effect |
|---|---|
| caught lying | `sweat_drop` on the liar |
| a threat lands | `anger_vein` on the aggressor, `shake` on the frame |
| the penny drops | `exclaim` or `question` above the head |
| a prop is the point | `prop_glow` + `ECU` |
| a whispered secret | `vignette`, `gabi` mood |
| a gift or a good turn | `sparkle` |
| someone is recording | `label` with text `REC` |

`shake` is 4-6 px and belongs to one frame of a shock, not to a whole scene.

## Pacing a 2-minute part

- 30-45 beats per part.
- First beat: the hook, already on screen and speaking. No establishing shot,
  no logo, no title card.
- Change something every beat: framing, expression, or an entering effect.
- Put the biggest visual event (the reveal, the hit, the slap) at about 70-80%
  of the part, so the last beats are the aftermath.
- Parts 1-4 end on an unresolved story beat: a reaction shot, a discovery, or a
  line that hangs, not over a title card and never with a spoken call to action.
- Part 5 ends on the reflective lesson and the closing question: `CU`, `hold`,
  no effect but maybe a slow push-in, and let the question sit for the full line
  plus its pause.

## End card

`END_CARD` in the story header is `minimal` (the default for format 2), `full`,
or `off`. Format 1 stories always keep the old Like/Follow/Comment card.

- `minimal`: the last frame dims slightly. Parts 1-4 show a small pill reading
  `Part N+1` for about 2 seconds; Part 5 shows a small `Katapusan` pill. No
  Like/Follow/Comment buttons and no follow text. The pill sits in the lower
  third, inside the safe area, and never covers a face.
- `full`: the old card with the title line, follow text, and three buttons.
- `off`: show nothing; hold the last frame.

End-card text is drawn after the camera tilt and crop, so it stays upright and
inside the safe area.

## Anti-patterns

- Two static beats in a row.
- Same subject, same shot, same move, twice.
- A `WIDE` in the middle of an argument.
- Effects on every beat, so nothing lands.
- A beat whose text does not match the script line.
