# The look

Flat-vector cartoon, drawn entirely in code. No image assets, no textures, no
3D. The reference is a vertical Tagalog drama cartoon: big heads, thick
outlines, flat colour, three parallax layers, and faces that carry the acting.

## Character construction

| part | rule |
|---|---|
| head | circle, **45-55% of total height**, the largest shape |
| body | bean that tapers toward the bottom, **overlaps the head by ~15% of head height** |
| legs | two thin sticks, ~6% of head width, slightly apart, no shoes |
| arms | **none by default**. A prop adds one or two rounded mitten hands in the sleeve colour, at chest/belly height. A simple tapered sleeve may appear for pointing, waving or holding a cup |
| outline | `#1E1424`, stroke ≈ **2.1% of head diameter** on every shape |
| fill | flat only. One soft drop shadow behind the character |
| shading | none on the character. No gradients, ever |

Hands and props: body → prop → hand, so fingers wrap the front of the prop.
Never place a prop at the chin or in front of the face. A prop ECU shows the
prop and hands with the body behind and the face out of frame. Text on a prop
is drawn on the prop itself, never as a separate floating label.

## Hair and face

- At least 8 silhouettes: bowl, long straight, straight fringe, bob, pixie,
  bun, ponytail, spiky, messy, curly, undercut, cap.
- Every hairstyle has a shaped hairline, a fringe/bangs dip, a side part, a
  darker inner shadow and one highlight stroke. No uniform domes and no
  horizontal helmet edge.
- **Eyebrows are always visible.** Neutral faces use relaxed brows; expressions
  move and angle them.
- Each expression owns a talking mouth set (`smile_open`, `frown_open`,
  `smirk_open`, `nervous_open`, `shout_open`, …) with **three openness levels**
  driven by the line's audio envelope. Never swap to a generic pink O.
- Tilt the head up to ±4° on questions and suspicion.

## Idle life (always on)

- Breathing scale 1.0↔1.01 over ~3 s.
- Blink every 2.5-5 s with randomized per-character timing; occasional double
  blinks.
- Gaze toward the speaker; listeners shift eyes and micro-react between lines.
- Shock squash-and-stretch (0.12 s), small hop, fear shrink/lean back, anger
  lean in. Ease everything; instant pops only on deliberate comedic snaps.

## Palette

Skin: `#F2E6D0` light, `#E8C9A0` tan, `#B97A4A` brown.
Shirts are saturated but muted: teal `#2E8B8B`, orange `#D9772E`, dusty pink
`#C47A87`, purple `#7A5AA8`, mustard `#C9A227`, plus red, blue, green, navy,
maroon, cream, white, black. Never neon, never a pure primary.
Hair is near-black for most people, brown for warmth, `#C9C4CC` for elders.
Night/tension scenes are deep navy-black with saturated accent lights; day
scenes are warm and slightly muted. Characters are always the highest-contrast
element.

## Identity comes from cheap details

Hair shape and colour, shirt colour, skin tone, and accessories distinguish
people. Two characters in a shot must differ in at least three of those. Age is
scale and detail: 12 and under `0.7x`, teens `0.85x`, elders `0.92x` with gray
hair and glasses. On screen a child still keeps a 30%+ frame height.

## Backgrounds

- Three layers: far (wall/sky, fixed detail), mid (furniture, doors, signs),
  foreground (table edge/counter/plant) that fills the bottom so bare floor is
  never visible.
- Every venue has a light source with a soft radial pool and darker corners.
- 6-12 outlined shapes: wall seams, a window, a door, a lamp, shelves, plants.
  Signs or posters only when the story explicitly mentions them, fully in
  frame, and never repeated across unrelated venues.
- Foreground moves at 130% of camera, background 40%, cast 100%.
- Establishing shots are allowed: 2-4 s exteriors (a house at night with lit
  windows and a fence, a skyline, a van, a staircase) with small full-body
  characters. Never an empty interior with tiny characters.

## Faces are the animation

Eyes: `dot`, `ring`, `half_lidded`, `closed_line`, `angry`, `sad`, `teary`.
Mouths: `line`, `smile`, `smirk`, `frown`, `squiggle`, `open_o`, `open_talk`,
`grin`. Presets: `neutral`, `nervous`, `shocked`, `smug`, `angry`, `sad`,
`crying`, `happy`, `suspicious`, `tired`, `embarrassed`.

## Composition

1080x1920, vertical. Faces fill the frame: every non-establishing shot keeps
the head at ≥30% of frame height, characters overlap and crop at the edges. At
most one establishing shot per venue, ≤2 s. Every shot moves (drift, push-in or
pan) by at least 1.5%. Hard cuts within a scene, whip-pan between venues,
dip-to-black for time skips, snap-zoom on the cliffhanger. Top 120 px and bottom
360 px never carry faces or essential text.

## Effects

`sweat_drop`, `tears`, `blush`, `anger_vein`, `exclaim`, `question`,
`sparkle`, `prop_glow`, `label`, `vignette`, `shake`. Every tile pops in with a
0.15 s overshoot; one or two per dramatic line, none on filler.

## What is not allowed

- Gradients on characters.
- Thin hairline outlines.
- Photo textures, patterns, or noise.
- More than 5 characters in one frame.
- A static frame, an empty wide room, or a prop over a face.
- Camera moves that the move list does not define.
