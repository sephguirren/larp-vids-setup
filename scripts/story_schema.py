"""STORY_PROMPT.md schema, slug, cast/venue derivation and plan validation.

Single source of truth for the drama pipeline's vocabulary:

    python scripts/story_schema.py --validate
    python scripts/story_schema.py --assets

`parse_story()` turns STORY_PROMPT.md into Story/Part/Line/Character objects.
`derive_cast()` and `derive_venue()` are deterministic: the same TAUHAN line and
the same venue id always produce the same look, so a place or a face cannot
drift between Part 1 and Part 5.

`STORY_FORMAT: 2` selects the couples/relationship rules: a complete 5-part arc,
no follow-for-next-part plea in Parts 1-4, a closing question in Part 5, and a
minimal end card by default. A missing `STORY_FORMAT` is legacy format 1 and
keeps the old spoken CTAs and the old Like/Follow/Comment card.

Everything the planner may ask for lives in the constants below. The renderer
modules import them, so a typo in a plan is caught here instead of at frame 4
of a 2-minute render.
"""

import argparse
import hashlib
import json
import os
import random
import re
import sys
import unicodedata
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORY_PROMPT = os.path.join(ROOT, "STORY_PROMPT.md")
OUTPUT = os.path.join(ROOT, "output")

PART_COUNT = 5
MODE = "FIVE_PART"
CAPTION_DEFAULT = "on"
VOICE_ENGINES = ("elevenlabs", "recorded", "edge")
VOICE_ENGINE_DEFAULT = "elevenlabs"
ELEVENLABS_PLANS = ("free", "paid")

# Story format. A header without STORY_FORMAT is legacy format 1 and keeps the
# original spoken CTAs and the Like/Follow/Comment end card. Format 2 is the
# couples/relationship format: 5-part arc, no follow-for-next-part plea, and a
# minimal end card by default.
STORY_FORMAT_DEFAULT = 1
STORY_FORMAT_COUPLES = 2
STORY_FORMATS = (STORY_FORMAT_DEFAULT, STORY_FORMAT_COUPLES)
END_CARDS = ("minimal", "full", "off")
END_CARD_DEFAULT_LEGACY = "full"
END_CARD_DEFAULT_COUPLES = "minimal"
# Call-to-action phrases a format 2 story must not speak in the last 3 lines of
# Parts 1-4. Whole words/phrases only: normal dialogue such as "I like you" or
# "follow your heart" must pass. "Part N" is matched separately so
# "Abangan ang Part 2" is caught.
CTA_PHRASES = ("abangan", "i-follow", "follow para", "follow mo", "i-like",
               "i-comment", "comment kung", "susunod na part")
CTA_PART_RE = re.compile(r"\bpart\s*\d+\b", re.I)

FRAME_W, FRAME_H = 1080, 1920
FPS = 30
SCENE_SCALE = 1.5          # layers render at 1.5x so a 1.5x zoom stays sharp
COVER = 1.25               # camera movement margin around the frame
DESIGN_W, DESIGN_H = int(FRAME_W * SCENE_SCALE * COVER), int(FRAME_H * SCENE_SCALE * COVER)
SCENE_W, SCENE_H = DESIGN_W, DESIGN_H
PX_PER_UNIT = SCENE_SCALE
OFFSET_X = (DESIGN_W - FRAME_W * SCENE_SCALE) / 2.0
OFFSET_Y = (DESIGN_H - FRAME_H * SCENE_SCALE) / 2.0

CTA_CLIFFHANGER = "Abangan ang Part"
CTA_CLOSING = "I-comment kung ano ang gagawin mo"
RECAP_OPENING = "Noong nakaraan"

VOICES = {
    "ANGELO": "fil-PH-AngeloNeural",
    "BLESSICA": "fil-PH-BlessicaNeural",
}

MOODS = ("day", "hapon", "gabi", "tension", "blackout", "red", "pov_lamp",
         "flashback")
SHOTS = ("CU", "ECU", "TWO_SHOT", "LINEUP", "WIDE", "ESTABLISH",
         "MED", "DUTCH", "POV", "OTS")
# True low/high angles cannot be drawn with flat front-facing characters, so
# they resolve to the closest supported framing instead of crashing.
SHOT_ALIASES = {
    "LOW": ("CU", "LOW is not supported by the flat 2D cast; using CU with a "
                  "slow upward push"),
    "HIGH": ("ESTABLISH", "HIGH is not supported by the flat 2D cast; using "
                           "ESTABLISH/WIDE"),
}
MOVES = ("hold", "slow_push_in", "snap_zoom", "pan_lineup", "tilt_down")
HAND_POSES = ("none", "hold_front", "hold_side", "point", "raise",
              "on_table", "hands_clasped")
POSES = ("stand", "sit", "walk", "tied")

PROP_KINDS = ("phone", "envelope", "ring", "money", "payslip", "key", "ball",
              "letter", "photo", "cup", "bag", "ticket", "jacket", "plane",
              "calendar", "bouquet", "candy_tin", "candy", "small_box")


def nearest_token(token, choices):
    """Closest valid token, for a clear PROBLEMS line instead of a crash."""
    import difflib
    text = str(token or "")
    match = difflib.get_close_matches(text, list(choices), n=1, cutoff=0.0)
    return match[0] if match else (list(choices)[0] if choices else "")


def resolve_shot(token):
    """Return (supported token, warning) for a plan's shot token."""
    token = str(token or "CU")
    if token in SHOTS:
        return token, None
    if token in SHOT_ALIASES:
        target, warning = SHOT_ALIASES[token]
        return target, warning
    target = nearest_token(token, SHOTS)
    return target, ("shot %r is unknown; using closest supported shot %r"
                    % (token, target))

EYE_STYLES = ("dot", "ring", "half_lidded", "closed_line", "angry", "sad", "teary")
MOUTH_STYLES = ("line", "smile", "smirk", "frown", "squiggle", "open_o",
                "open_talk", "grin")

PRESET_NAMES = ("neutral", "nervous", "shocked", "smug", "angry", "sad",
                "crying", "happy", "suspicious", "tired", "embarrassed")

EFFECT_TYPES = ("sweat_drop", "tears", "blush", "anger_vein", "exclaim",
                "question", "sparkle", "prop_glow", "label", "vignette", "shake")

LAYOUTS = ("interior_wall", "interior_window", "storefront", "street",
           "outdoor_open", "vehicle_interior", "dark_room")

SKIN_TONES = {
    "light": "#F2E6D0", "maputi": "#F2E6D0", "fair": "#F2E6D0",
    "tan": "#E8C9A0", "kayumanggi": "#E8C9A0", "morena": "#E8C9A0",
    "brown": "#B97A4A", "itim": "#B97A4A", "dark": "#B97A4A",
}

SHIRT_COLORS = {
    "teal": "#2E8B8B", "orange": "#D9772E", "dusty pink": "#C47A87",
    "purple": "#7A5AA8", "mustard": "#C9A227", "red": "#B33A3A",
    "blue": "#3A6EA8", "green": "#3E8E5E", "gray": "#8A8A94",
    "grey": "#8A8A94", "white": "#EDEAE4", "black": "#2A2430",
    "yellow": "#D9B44A", "pink": "#D98BA4", "maroon": "#7A2E3A",
    "brown": "#7A5238", "cream": "#E8DCC4", "navy": "#2C3A5A",
}

HAIR_STYLES = ("bowl", "long_straight", "straight_fringe", "bob",
               "bob_sidebangs", "pixie", "parted_crop", "bun", "ponytail",
               "pigtails", "spiky", "messy", "curly", "undercut", "cap")
HAIR_COLORS = {
    "black": "#1E1424", "brown": "#3A2412", "dark brown": "#4A2A1C",
    "chestnut": "#4A2A1C", "gray": "#C9C4CC", "grey": "#C9C4CC",
    "blonde": "#B98A3A", "red": "#8A3A22",
}

ACCESSORIES = ("cap", "sunglasses", "round_glasses", "hair_clip", "lanyard",
               "hoodie_strings", "collar", "blush", "badge_card",
               "polo_collar", "eyebags_tired", "eyebags_heavy",
               "pocket_seam", "clerical_collar", "suit_tie", "wedding_dress",
               "bridal_veil", "ring_pendant")

DESIGN_VERSION_DEFAULT = 2
DESIGN_VERSION_LEGACY = 1

LAYOUT_KEYWORDS = (
    (("opisina", "office", "trabaho", "meeting", "company"), "interior_wall"),
    (("bahay", "kwarto", "silid", "boarding", "apartment", "kusina", "sala"),
     "interior_window"),
    (("karinderya", "tindahan", "store", "canteen", "kainan", "cafe",
      "meryenda", "pawnshop"), "storefront"),
    (("kalsada", "street", "labas", "barangay", "plaza", "court", "eskinita",
      "tawiran", "sakayan"), "street"),
    (("parke", "park", "bukid", "dalampasigan", "beach", "bakuran", "hardin"),
     "outdoor_open"),
    (("jeep", "kotse", "bus", "sasakyan", "van", "tricycle", "taxi"), "vehicle_interior"),
    (("bodega", "storage", "madilim", "cellar", "pintuan", "likod"), "dark_room"),
)

STATE_DIRS = re.compile(r"^\s*\[(.*?)\]\s*")
SPEAKER_LINE = re.compile(r"^([A-Za-z0-9 .'\-]+?):\s*(.*)$")
TAG_SPLIT = re.compile(r"[,\s]+")


class StoryError(Exception):
    pass


@dataclass
class Line:
    speaker: str
    text: str
    directions: list = field(default_factory=list)

    def spoken_words(self):
        return len(re.findall(r"[\w'-]+", self.text))


@dataclass
class Part:
    number: int
    text: str
    lines: list = field(default_factory=list)

    def spoken_words(self):
        return sum(line.spoken_words() for line in self.lines)


@dataclass
class Character:
    name: str
    edad: int
    kasarian: str
    boses: str
    hitsura: str
    ugali: str = ""
    voice: dict = field(default_factory=dict)
    look: dict = field(default_factory=dict)
    bida: bool = False


@dataclass
class Story:
    path: str
    mode: str
    title: str
    hook: str
    captions: str
    cast: list
    parts: list
    warnings: list = field(default_factory=list)
    voice_engine: str = VOICE_ENGINE_DEFAULT
    elevenlabs_plan: str = "free"
    music: str = "off"
    story_format: int = STORY_FORMAT_DEFAULT
    end_card: str = END_CARD_DEFAULT_LEGACY


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------
def _header(text):
    out = {}
    for raw in text.splitlines():
        m = re.match(r"^([A-Z_]+):\s*(.*)$", raw.strip())
        if m and m.group(1) in ("MODE", "PAMAGAT", "HOOK", "CAPTIONS",
                                "VOICE_ENGINE", "ELEVENLABS_PLAN", "MUSIC",
                                "STORY_FORMAT", "END_CARD"):
            out[m.group(1)] = m.group(2).strip()
    return out


def _block(text, start_re, end_re):
    m = re.search(start_re, text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    n = re.search(end_re, rest, re.M)
    return (rest[:n.start()] if n else rest).strip()


def _parse_cast(block, warnings):
    cast = []
    for raw in block.splitlines():
        raw = raw.strip()
        if not raw.startswith("-"):
            continue
        fields = [f.strip() for f in raw.lstrip("-").split("|")]
        # The BIDA marker may be its own field ("- Jessa | BIDA | 26 | ...")
        # or appended to the voice field. Strip it, then parse the six fields.
        bida = False
        kept = []
        for value in fields:
            if value.upper() == "BIDA":
                bida = True
                continue
            kept.append(value)
        fields = kept
        if len(fields) < 5:
            warnings.append("TAUHAN line skipped (needs 6 fields): %s" % raw)
            continue
        fields += [""] * (6 - len(fields))
        name, edad, kasarian, boses, hitsura, ugali = fields[:6]
        if "BIDA" in boses.upper().split():
            bida = True
        try:
            age = int(re.sub(r"[^0-9]", "", edad) or 30)
        except ValueError:
            age = 30
        char = Character(name=name, edad=age, kasarian=kasarian.lower(),
                         boses=boses, hitsura=hitsura, ugali=ugali, bida=bida)
        char.voice = derive_voice(char)
        char.look = derive_look(char)
        cast.append(char)
    return cast


def _parse_lines(part_text):
    lines = []
    for raw in part_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        directions = []
        m = STATE_DIRS.match(line)
        if m:
            directions.extend(t for t in TAG_SPLIT.split(m.group(1)) if t)
            line = line[m.end():].strip()
        m = SPEAKER_LINE.match(line)
        if not m:
            if lines:
                lines[-1].text = (lines[-1].text + " " + line).strip()
            continue
        speaker, text = m.group(1).strip(), m.group(2).strip()
        tail = re.search(r"\[(.*?)\]\s*$", text)
        if tail:
            directions.extend(t for t in TAG_SPLIT.split(tail.group(1)) if t)
            text = text[:tail.start()].strip()
        lines.append(Line(speaker=speaker, text=text, directions=directions))
    return lines


def parse_story(path=None):
    path = path or STORY_PROMPT
    with open(path, "r", encoding="utf-8-sig") as fh:
        text = fh.read()
    head = _header(text)
    if head.get("MODE", "").upper() != MODE:
        raise StoryError("MODE must be '%s' (found %r)"
                         % (MODE, head.get("MODE", "")))

    warnings = []
    title = head.get("PAMAGAT", "").strip()
    hook = head.get("HOOK", "").strip()
    if not title:
        raise StoryError("PAMAGAT is missing")
    if not hook:
        warnings.append("HOOK is empty - the first 3 seconds will have no hook")

    cast_block = _block(text, r"^TAUHAN:\s*$", r"^BAHAGI\s+1:")
    cast = _parse_cast(cast_block, warnings)
    if not cast:
        raise StoryError("TAUHAN block has no characters")

    parts = []
    for n in range(1, PART_COUNT + 1):
        start = r"^BAHAGI\s+%d:\s*$" % n
        end = r"^BAHAGI\s+%d:" % (n + 1) if n < PART_COUNT else r"\Z"
        block = _block(text, start, end)
        if not block:
            warnings.append("BAHAGI %d is missing or empty" % n)
            block = ""
        part = Part(number=n, text=block, lines=_parse_lines(block))
        if not part.lines:
            warnings.append("BAHAGI %d has no speaker lines" % n)
        parts.append(part)

    names = {c.name for c in cast}
    for part in parts:
        for line in part.lines:
            if line.speaker not in names and line.speaker not in ("NARRATOR",):
                warnings.append("part %d: speaker %r is not in TAUHAN"
                                % (part.number, line.speaker))

    engine = (head.get("VOICE_ENGINE") or VOICE_ENGINE_DEFAULT).strip().lower()
    if engine not in VOICE_ENGINES:
        warnings.append("VOICE_ENGINE %r is not one of %s - using %s"
                        % (engine, ", ".join(VOICE_ENGINES),
                           VOICE_ENGINE_DEFAULT))
        engine = VOICE_ENGINE_DEFAULT
    plan = (head.get("ELEVENLABS_PLAN") or "free").strip().lower()
    if plan not in ELEVENLABS_PLANS:
        warnings.append("ELEVENLABS_PLAN must be free or paid - using free")
        plan = "free"
    music = (head.get("MUSIC") or "off").strip().lower()
    if music not in ("off", "auto"):
        warnings.append("MUSIC must be off or auto - using off")
        music = "off"

    raw_format = (head.get("STORY_FORMAT") or "").strip()
    try:
        story_format = int(re.sub(r"[^0-9]", "", raw_format) or STORY_FORMAT_DEFAULT)
    except ValueError:
        story_format = STORY_FORMAT_DEFAULT
    if story_format not in STORY_FORMATS:
        warnings.append("STORY_FORMAT must be 1 or 2 - using 1 (legacy)")
        story_format = STORY_FORMAT_DEFAULT

    default_card = (END_CARD_DEFAULT_COUPLES
                    if story_format >= STORY_FORMAT_COUPLES
                    else END_CARD_DEFAULT_LEGACY)
    end_card = (head.get("END_CARD") or "").strip().lower()
    if not end_card:
        end_card = default_card
    elif end_card not in END_CARDS:
        warnings.append("END_CARD must be minimal, full, or off - using %s"
                        % default_card)
        end_card = default_card

    return Story(path=path, mode=MODE, title=title, hook=hook,
                 captions=(head.get("CAPTIONS") or CAPTION_DEFAULT).lower(),
                 cast=cast, parts=parts, warnings=warnings,
                 voice_engine=engine, elevenlabs_plan=plan, music=music,
                 story_format=story_format, end_card=end_card)


def validate_look(look, name="character"):
    """Validate one locked look against the drawable design vocabulary."""
    problems = []
    style = look.get("hair_style")
    if style and style not in HAIR_STYLES:
        problems.append("%s: unknown hair_style %r (allowed: %s)"
                        % (name, style, ", ".join(HAIR_STYLES)))
    try:
        scale = float(look.get("scale") or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    if style == "pigtails" and scale >= 0.85:
        problems.append("%s: pigtails is only allowed when scale < 0.85 "
                        "(found %.2f)" % (name, scale))
    accessories = list(look.get("accessories") or ())
    unknown = [a for a in accessories if a not in ACCESSORIES]
    if unknown:
        problems.append("%s: unknown accessory tag(s): %s"
                        % (name, ", ".join(sorted(set(unknown)))))
    if "badge_card" in accessories and "lanyard" not in accessories:
        problems.append("%s: badge_card requires lanyard" % name)
    return problems


def cta_hits(lines):
    """CTA phrases found in the given lines (Line objects or plain strings)."""
    hits = []
    for item in lines:
        text = item.text if hasattr(item, "text") else str(item)
        low = text.lower()
        for phrase in CTA_PHRASES:
            pattern = r"(?<!\w)%s(?!\w)" % re.escape(phrase)
            if re.search(pattern, low):
                hits.append(phrase)
        if CTA_PART_RE.search(low):
            hits.append("part N")
    return sorted(set(hits))


CAPTION_LABELS = {
    "CAPTION:": "caption",
    "HASHTAGS:": "hashtags",
    "YOUTUBE TITLE:": "youtube",
    "POSTING CHECKLIST:": "checklist",
}


def split_caption_sections(text):
    out = {key: "" for key in CAPTION_LABELS.values()}
    current = None
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if line.upper() in CAPTION_LABELS:
            current = CAPTION_LABELS[line.upper()]
            continue
        if current:
            out[current] += line + "\n"
    return {key: value.strip() for key, value in out.items()}


def caption_problems(text, part, story_format=STORY_FORMAT_DEFAULT):
    """Format 2 caption rules. Format 1 captions keep their old rules."""
    if story_format < STORY_FORMAT_COUPLES:
        return []
    sections = split_caption_sections(text)
    problems = []
    caption = " ".join(sections["caption"].split())
    low = caption.lower()
    if ("part %d/5" % part) not in low:
        problems.append("caption must include 'Part %d/5'" % part)
    if "i-follow" in low or "i follow" in low:
        problems.append("caption must not contain an 'I-follow' plea")
    if part == PART_COUNT and not caption.endswith("?"):
        problems.append("part 5 caption must end with the closing question")
    tags = re.findall(r"#[A-Za-z0-9_]+", sections["hashtags"])
    if not tags:
        problems.append("caption has no hashtags")
    elif len(tags) > 5:
        problems.append("caption has %d hashtags (max 5)" % len(tags))
    youtube = " ".join(sections["youtube"].split())
    if not 0 < len(youtube) < 70:
        problems.append("YouTube title must be 1-69 characters (found %d)"
                        % len(youtube))
    return problems


def validate_story(story):
    problems = list(story.warnings)
    story_format = getattr(story, "story_format", STORY_FORMAT_DEFAULT)
    if story_format not in STORY_FORMATS:
        problems.append("STORY_FORMAT must be 1 or 2 (found %r)"
                        % story_format)
    end_card = getattr(story, "end_card", "")
    if end_card not in END_CARDS:
        problems.append("END_CARD must be minimal, full, or off (found %r)"
                        % end_card)
    if len(story.parts) != PART_COUNT:
        problems.append("expected %d BAHAGI, found %d"
                        % (PART_COUNT, len(story.parts)))
    if story_format >= STORY_FORMAT_COUPLES:
        empty = [p.number for p in story.parts if not p.lines]
        if empty:
            problems.append("format 2 needs a complete 5-part arc "
                            "(empty part(s): %s)"
                            % ", ".join(str(n) for n in empty))
    if not 2 <= len(story.cast) <= 5:
        problems.append("TAUHAN needs 2-5 recurring characters, found %d"
                        % len(story.cast))
    bida = [c for c in story.cast if c.bida]
    if len(bida) != 1:
        problems.append("TAUHAN must mark exactly one character as BIDA "
                        "(found %d)" % len(bida))
    if len(story.hook.split()) > 15:
        problems.append("HOOK is %d words (max 15)" % len(story.hook.split()))
    voices = {}
    bida_voice = bida[0].voice.get("voice_id") if len(bida) == 1 else None
    for char in story.cast:
        vid = (char.voice or {}).get("voice_id") or ""
        if not vid:
            problems.append("%s has no voice_id (ElevenLabs library voice)"
                            % char.name)
            continue
        if vid in voices:
            problems.append("voice_id %s is shared by %s and %s"
                            % (vid, voices[vid], char.name))
        voices[vid] = char.name
        if not char.bida and vid == bida_voice:
            problems.append("%s reuses the BIDA voice" % char.name)
    for char in story.cast:
        problems.extend(validate_look(char.look, char.name))
    for part in story.parts:
        low = part.text.lower()
        if story_format >= STORY_FORMAT_COUPLES:
            if part.number < PART_COUNT:
                hits = cta_hits(part.lines[-3:])
                if hits:
                    problems.append(
                        "part %d ends with a call to action (%s); end on an "
                        "unresolved story line" % (part.number,
                                                   ", ".join(hits)))
            elif not part.lines:
                problems.append("part 5 has no spoken lines")
            elif not part.lines[-1].text.strip().endswith("?"):
                problems.append("part 5 must end its last spoken line with a "
                                "question mark")
        else:
            if part.number < PART_COUNT:
                if CTA_CLIFFHANGER.lower() not in low:
                    problems.append("part %d is missing the '%s %d' CTA"
                                    % (part.number, CTA_CLIFFHANGER,
                                       part.number + 1))
            elif CTA_CLOSING.lower() not in low:
                problems.append("part 5 is missing the closing comment CTA")
        if part.number > 1 and RECAP_OPENING.lower() not in low[:600]:
            problems.append("part %d does not open with 'Noong nakaraan'"
                            % part.number)
    return problems


# ---------------------------------------------------------------------------
# voice
# ---------------------------------------------------------------------------
def derive_voice(char):
    raw = (char.boses or "").upper()
    speaker_text = char.boses or ""
    narrator = "NARRATOR" in raw
    if "BLESSICA" in raw:
        voice = VOICES["BLESSICA"]
    elif "ANGELO" in raw:
        voice = VOICES["ANGELO"]
    else:
        voice = VOICES["BLESSICA"] if char.kasarian.startswith("babae") else VOICES["ANGELO"]

    rate = re.search(r"([+-]\d+)\s*%", raw)
    pitch = re.search(r"([+-]\d+)\s*HZ", raw)
    if rate is None:
        bare = re.search(r"(\d+)\s*%", raw)
        rate_value = ("-" + bare.group(1)) if bare else "+0"
    else:
        rate_value = rate.group(1)
    pitch_value = pitch.group(1) if pitch else "+0"

    voice_id = ""
    match = re.search(r"voice_id\s*=\s*([A-Za-z0-9_-]+)", speaker_text, re.I)
    if match:
        voice_id = match.group(1)
    voice_name = ""
    match = re.search(r"voice_name\s*=\s*(.+?)(?=\s+voice_id\s*=|$)", speaker_text,
                      re.I)
    if match:
        voice_name = match.group(1).strip()
    model_id = "eleven_v3"
    match = re.search(r"model_id\s*=\s*([A-Za-z0-9_.-]+)", speaker_text, re.I)
    if match:
        model_id = match.group(1)

    return {
        "voice": voice,
        "rate": rate_value + "%",
        "pitch": pitch_value + "Hz",
        "narrator": narrator,
        "voice_id": voice_id,
        "voice_name": voice_name or voice_id,
        "model_id": model_id,
        "language": "fil",
    }


# ---------------------------------------------------------------------------
# look
# ---------------------------------------------------------------------------
def _seed(text):
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def _pick(seq, seed):
    return seq[seed % len(seq)]


def derive_look(char):
    """Map the free-text <hitsura> field onto locked, drawable attributes."""
    text = (char.hitsura or "").lower()
    rng = random.Random(_seed(char.name.lower()))

    skin = None
    skin_key = None
    for segment in re.split(r"[,;|]", text):
        if re.search(r"\b(skin|balat)\b", segment):
            m = re.search(r"\b(itim|brown|morena|kayumanggi|tan|maputi|light)\b",
                          segment)
            if m:
                skin_key = m.group(1)
                break
    if skin_key:
        skin = SKIN_TONES[skin_key]
    if skin is None:
        bare = re.search(r"\b(itim|morena|kayumanggi|maputi)\b", text)
        if bare:
            skin = SKIN_TONES[bare.group(1)]
    if skin is None:
        skin = _pick(sorted(set(SKIN_TONES.values())), rng.randrange(1000))
    # An explicit hex in <hitsura> wins over the named tones, so a cast line can
    # ask for a deeper morena without adding a new named palette entry.
    hex_match = re.search(r"#([0-9a-f]{6})\b", text)
    if hex_match:
        skin = "#" + hex_match.group(1).upper()

    hair_style = None
    for key, style in (("bob_sidebangs", "bob_sidebangs"),
                       ("side bangs", "bob_sidebangs"),
                       ("sidebangs", "bob_sidebangs"),
                       ("parted_crop", "parted_crop"),
                       ("parted crop", "parted_crop"),
                       ("side part", "parted_crop"),
                       ("pigtails", "pigtails"), ("pigtail", "pigtails"),
                       ("twin tails", "pigtails"), ("twintails", "pigtails"),
                       ("bun", "bun"), ("bowl", "bowl"),
                       ("fringe", "straight_fringe"), ("bangs", "straight_fringe"),
                       ("straight", "long_straight"), ("mahaba", "long_straight"),
                       ("bob", "bob"), ("pixie", "pixie"),
                       ("ponytail", "ponytail"), ("nakatali", "ponytail"),
                       ("curly", "curly"), ("kulot", "curly"),
                       ("undercut", "undercut"),
                       ("spiky", "spiky"), ("tusok", "spiky"),
                       ("messy", "messy"), ("gulo", "messy"),
                       ("cap", "cap"), ("sumbrero", "cap")):
        if key in text:
            hair_style = style
            break
    if hair_style is None:
        female = char.kasarian.lower().startswith("b")
        if female and char.edad <= 12:
            hair_style = "pigtails"
        elif female:
            hair_style = "bob_sidebangs"
        elif char.edad <= 12:
            hair_style = "bowl"
        else:
            hair_style = "parted_crop"

    hair_color = None
    for key in ("gray", "grey", "puting-buhok", "uban"):
        if key in text:
            hair_color = HAIR_COLORS["gray"]
            break
    if hair_color is None:
        for key in ("blonde", "red", "dark brown", "chestnut", "brown", "black"):
            if re.search(r"\b%s\b" % re.escape(key), text):
                hair_color = HAIR_COLORS[key]
                break
    if hair_color is None:
        hair_color = HAIR_COLORS["gray"] if char.edad >= 58 else HAIR_COLORS["black"]

    shirt = None
    garment_segments = [seg for seg in re.split(r"[,;|]", text)
                        if re.search(r"\b(shirt|tee|t-shirt|hoodie|blouse|"
                                     r"polo|damit|top|uniform)\b", seg)]
    for seg in garment_segments:
        for key in sorted(SHIRT_COLORS, key=len, reverse=True):
            if re.search(r"\b%s\b" % re.escape(key), seg):
                shirt = SHIRT_COLORS[key]
                break
        if shirt:
            break
    if shirt is None:
        for key in sorted(SHIRT_COLORS, key=len, reverse=True):
            if re.search(r"\b%s\b" % re.escape(key), text):
                shirt = SHIRT_COLORS[key]
                break
    if shirt is None:
        shirt = _pick(sorted(SHIRT_COLORS.values()), rng.randrange(1000))

    accessories = []

    def add_accessory(acc):
        if acc not in accessories:
            accessories.append(acc)

    for key, acc in (
            ("cap", "cap"),
            ("badge_card", "badge_card"), ("badge card", "badge_card"),
            ("id badge", "badge_card"),
            ("polo_collar", "polo_collar"), ("polo collar", "polo_collar"),
            ("eyebags_heavy", "eyebags_heavy"),
            ("eyebags_tired", "eyebags_tired"), ("eyebags", "eyebags_tired"),
            ("eye bags", "eyebags_tired"), ("puyat", "eyebags_tired"),
            ("tired eyes", "eyebags_tired"),
            ("pocket_seam", "pocket_seam"), ("pocket seam", "pocket_seam"),
            ("chest pocket", "pocket_seam"),
            ("sunglasses", "sunglasses"), ("shades", "sunglasses"),
            ("round glasses", "round_glasses"), ("eyeglasses", "round_glasses"),
            ("salamin", "round_glasses"), ("hair clip", "hair_clip"),
            ("clip", "hair_clip"), ("lanyard", "lanyard"),
            ("id lace", "lanyard"), ("hoodie", "hoodie_strings"),
            ("clerical_collar", "clerical_collar"),
            ("clerical collar", "clerical_collar"),
            ("suit_tie", "suit_tie"), ("suit tie", "suit_tie"),
            ("wedding_dress", "wedding_dress"),
            ("wedding dress", "wedding_dress"),
            ("bridal_veil", "bridal_veil"), ("bridal veil", "bridal_veil"),
            ("ring_pendant", "ring_pendant"), ("ring pendant", "ring_pendant"),
            ("blush", "blush")):
        if key in text:
            add_accessory(acc)
    if "eyebags_heavy" in accessories and "eyebags_tired" in accessories:
        accessories.remove("eyebags_tired")
    if ("collar" in text and "polo_collar" not in accessories
            and "clerical_collar" not in accessories):
        add_accessory("collar")
    if "badge_card" in accessories:
        add_accessory("lanyard")
    if char.edad >= 58:
        add_accessory("round_glasses")
    if hair_style == "cap":
        accessories.insert(0, "cap")

    if char.edad <= 12:
        scale = 0.7
    elif char.edad <= 17:
        scale = 0.85
    elif char.edad >= 60:
        scale = 0.92
    else:
        scale = 1.0

    look = {
        "skin": skin,
        "hair_style": hair_style,
        "hair_color": hair_color,
        "shirt": shirt,
        "accessories": accessories,
        "scale": scale,
        "edad": char.edad,
        "kasarian": char.kasarian,
    }
    # An accessory may switch on at a later part, e.g. `ring_pendant_from=3`.
    # The renderer applies this schedule per part; beat-level overrides can add
    # or remove the same tag for a single shot.
    schedule = {}
    match = re.search(r"ring_pendant(?:_from|@)\s*=?\s*(\d+)", text)
    if match:
        schedule["ring_pendant"] = {"from_part": int(match.group(1))}
    if schedule:
        look["accessory_schedule"] = schedule
    return look


def cast_locked(story):
    bida = next((c for c in story.cast if c.bida), None)
    characters = {
        c.name: {"voice": dict(c.voice), "look": c.look, "ugali": c.ugali,
                 "bida": c.bida}
        for c in story.cast
    }
    out = {
        "story": story.title,
        "bida": bida.name if bida else "",
        "design_version": DESIGN_VERSION_DEFAULT,
        "characters": characters,
    }
    if bida:
        narrator_voice = dict(bida.voice)
        narrator_voice["narrator"] = True
        out["narrator"] = {"name": bida.name, "voice": narrator_voice}
        out["narrator_voice"] = narrator_voice
    return out


# ---------------------------------------------------------------------------
# slug and output folders
# ---------------------------------------------------------------------------
def slug_for(title):
    text = unicodedata.normalize("NFKD", title)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " at ")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:40].strip("-") or "story"


def story_dir(slug):
    return os.path.join(OUTPUT, slug)


def plan_paths(slug, part):
    base = story_dir(slug)
    return {
        "base": base,
        "plan": os.path.join(base, "plans", "%s-p%d.json" % (slug, part)),
        "cast": os.path.join(base, "plans", "cast.json"),
        "venues": os.path.join(base, "plans", "venues.json"),
        "audio": os.path.join(base, "audio", "%s-p%d.m4a" % (slug, part)),
        "video": os.path.join(base, "videos", "%s-p%d.mp4" % (slug, part)),
        "log": os.path.join(base, "logs", "render-p%d.json" % part),
        "timing": os.path.join(base, "plans", "%s-p%d.timing.json" % (slug, part)),
        "manifest": os.path.join(base, "_tmp", "voice",
                                 "%s-p%d-lines.json" % (slug, part)),
        "voice_dir": os.path.join(base, "_tmp", "voice", "p%d" % part),
        "audition_dir": os.path.join(base, "_tmp", "voice", "audition"),
        "caption": os.path.join(base, "%s-caption.txt" % slug),
        "contact": os.path.join(base, "logs", "%s-p%d-contact.jpg" % (slug, part)),
        "qc": os.path.join(base, "logs", "%s-p%d-qc.json" % (slug, part)),
        "tmp": os.path.join(base, "_tmp", "p%d" % part),
    }


# ---------------------------------------------------------------------------
# venues
# ---------------------------------------------------------------------------
VENUE_PALETTES = {
    "interior_wall": ("#3A3340", "#2A2430", "#1E1424", "#6A5A78"),
    "interior_window": ("#3E3646", "#2C2634", "#22303A", "#8A7A98"),
    "storefront": ("#4A3B32", "#32281F", "#2A2A38", "#C08A4A"),
    "street": ("#2A2A38", "#242430", "#3A4258", "#4A6A9A"),
    "outdoor_open": ("#2E3A34", "#26302A", "#4A5A78", "#6A9A6A"),
    "vehicle_interior": ("#3A3440", "#2A2630", "#1E1A24", "#7A6A5A"),
    "dark_room": ("#1E1A22", "#16131A", "#120F16", "#5A3A4A"),
}

ELEMENT_POOLS = {
    "interior_wall": ("door", "table", "lamp", "clock"),
    "interior_window": ("window", "curtain", "door", "lamp", "chair"),
    "storefront": ("counter", "shelf", "awning", "stool"),
    "street": ("roadline", "tree"),
    "outdoor_open": ("tree", "fence", "sky_orb", "bush"),
    "vehicle_interior": ("window_strip", "seat", "rearview", "charm"),
    "dark_room": ("door", "crate", "lamp_cone", "hanging_bulb"),
}

# ---------------------------------------------------------------------------
# venue catalog (day / gabi variants)
# ---------------------------------------------------------------------------
# Each entry is a simple three-layer set: far wall detail, mid furniture and a
# foreground edge. `elements` list 6-12 outlined shapes. Palette is derived
# from the layout and darkened for the gabi variant. These are additive: a
# venue id that is not in this catalog keeps the legacy deterministic builder,
# so existing stories and their saved venues.json render exactly as before.
VENUE_VARIANTS = ("day", "gabi")
LEGACY_BARE_VENUES = {"panaderya", "likod_ng_panaderya", "tindahan",
                      "bahay", "kusina"}

VENUE_CATALOG = {
    "sala": {
        "label": "Sala", "layout": "interior_window", "accent": "#C99A5A",
        "elements": [
            ("window", -0.34, 0.05, 0.34, 0.30),
            ("clock", 0.32, 0.10, 0.16, 0.10),
            ("curtain", -0.36, 0.06, 0.24, 0.30),
            ("sofa", 0.10, 0.20, 0.36, 0.16),
            ("shelf", 0.38, 0.12, 0.22, 0.26),
            ("table", 0.06, 0.30, 0.28, 0.12),
            ("lamp", -0.44, 0.10, 0.12, 0.16),
        ],
    },
    "kusina": {
        "label": "Kusina", "layout": "interior_window", "accent": "#C9824A",
        "elements": [
            ("window", -0.36, 0.06, 0.30, 0.26),
            ("stove", -0.02, 0.31, 0.28, 0.14),
            ("pots", 0.02, 0.04, 0.18, 0.16),
            ("fridge", 0.34, 0.16, 0.24, 0.34),
            ("counter", 0.10, 0.28, 0.44, 0.16),
            ("shelf", -0.30, 0.16, 0.22, 0.26),
            ("chair", -0.16, 0.38, 0.14, 0.10),
            ("lamp", -0.42, 0.00, 0.10, 0.14),
        ],
    },
    "kwarto": {
        "label": "Kwarto", "layout": "interior_window", "accent": "#8A7AA8",
        "elements": [
            ("window", 0.32, 0.04, 0.26, 0.26),
            ("curtain", 0.34, 0.05, 0.20, 0.26),
            ("bed", -0.10, 0.26, 0.44, 0.20),
            ("wardrobe", -0.38, 0.14, 0.22, 0.36),
            ("lamp", 0.38, 0.12, 0.10, 0.14),
            ("door", -0.02, 0.10, 0.18, 0.24),
            ("clock", 0.04, 0.00, 0.14, 0.08),
        ],
    },
    "classroom": {
        "label": "Classroom", "layout": "interior_wall", "accent": "#6A8A9A",
        "elements": [
            ("blackboard", 0.0, 0.02, 0.44, 0.22),
            ("window", -0.40, 0.04, 0.24, 0.20),
            ("table", -0.20, 0.32, 0.24, 0.10),
            ("chair", -0.28, 0.38, 0.12, 0.09),
            ("table", 0.16, 0.34, 0.24, 0.10),
            ("chair", 0.26, 0.40, 0.12, 0.09),
            ("clock", 0.36, 0.00, 0.14, 0.08),
            ("lamp", -0.46, 0.0, 0.10, 0.14),
        ],
    },
    "cafe": {
        "label": "Café", "layout": "storefront", "accent": "#C08A4A",
        "elements": [
            ("window", -0.24, 0.06, 0.30, 0.26),
            ("awning", 0.0, 0.06, 0.44, 0.12),
            ("counter", 0.10, 0.24, 0.46, 0.16),
            ("stool", -0.18, 0.36, 0.12, 0.10),
            ("shelf", 0.36, 0.10, 0.20, 0.16),
            ("lamp", 0.02, 0.0, 0.10, 0.14),
        ],
    },
    "office": {
        "label": "Office", "layout": "interior_wall", "accent": "#5A8AB8",
        "elements": [
            ("window", 0.34, 0.04, 0.28, 0.22),
            ("door", -0.42, 0.08, 0.18, 0.26),
            ("table", -0.12, 0.30, 0.32, 0.10),
            ("chair", -0.22, 0.36, 0.13, 0.09),
            ("monitor", -0.12, 0.24, 0.16, 0.11),
            ("table", 0.24, 0.34, 0.28, 0.10),
            ("chair", 0.34, 0.40, 0.13, 0.09),
            ("monitor", 0.24, 0.28, 0.16, 0.11),
            ("shelf", 0.36, 0.10, 0.20, 0.18),
            ("clock", -0.30, 0.00, 0.14, 0.08),
            ("lamp", -0.46, 0.0, 0.10, 0.14),
        ],
    },
    "city_street": {
        "label": "City Street", "layout": "street", "accent": "#4E8AD9",
        "elements": [
            ("facade", -0.34, 0.0, 0.34, 0.30),
            ("facade", 0.30, 0.0, 0.36, 0.30),
            ("tree", 0.82, 0.16, 0.18, 0.22),
            ("pipe", 0.10, 0.0, 0.10, 1.0),
            ("pole", -0.30, 0.0, 0.10, 0.90),
            ("sky_orb", 0.0, 0.0, 0.10, 0.10),
        ],
    },
    "park": {
        "label": "Park", "layout": "outdoor_open", "accent": "#6AA06A",
        "house": False,
        "elements": [
            ("tree", -0.34, 0.16, 0.22, 0.24),
            ("tree", 0.34, 0.14, 0.20, 0.22),
            ("bush", -0.06, 0.32, 0.18, 0.12),
            ("bench", 0.08, 0.32, 0.30, 0.12),
            ("path", 0.0, 0.0, 0.34, 0.10),
            ("lamp", -0.44, 0.02, 0.10, 0.14),
            ("sky_orb", 0.0, 0.0, 0.12, 0.12),
        ],
    },
    "convenience_store": {
        "label": "Convenience Store", "layout": "storefront",
        "accent": "#D9A046",
        "elements": [
            ("window", -0.40, 0.06, 0.28, 0.24),
            ("awning", 0.06, 0.06, 0.42, 0.12),
            ("shelf", 0.10, 0.18, 0.34, 0.22),
            ("shelf", 0.10, 0.34, 0.34, 0.16),
            ("fridge_doors", 0.40, 0.16, 0.18, 0.34),
            ("counter", -0.22, 0.26, 0.30, 0.16),
            ("crate", 0.36, 0.40, 0.14, 0.10),
            ("lamp", 0.22, 0.0, 0.10, 0.14),
        ],
    },
    "mrt_station": {
        "label": "MRT Station", "layout": "interior_wall", "accent": "#7A8AB8",
        "elements": [
            ("window_strip", 0.0, 0.0, 0.40, 0.10),
            ("platform_line", 0.0, 0.0, 0.40, 0.10),
            ("train_door", 0.34, 0.08, 0.24, 0.34),
            ("handrail", 0.0, 0.0, 0.40, 0.10),
            ("bench", -0.10, 0.32, 0.38, 0.12),
            ("lamp", -0.30, 0.0, 0.10, 0.14),
            ("clock", 0.12, 0.0, 0.14, 0.08),
        ],
    },
    "sari_sari": {
        "label": "Sari-Sari Store", "layout": "storefront", "accent": "#D9A046",
        "elements": [
            ("grille", 0.32, 0.06, 0.26, 0.24),
            ("awning", -0.02, 0.05, 0.42, 0.12),
            ("sachets", 0.32, 0.00, 0.20, 0.12),
            ("sari_sari", -0.24, 0.22, 0.30, 0.22),
            ("shelf", 0.20, 0.20, 0.30, 0.22),
            ("shelf", 0.20, 0.36, 0.30, 0.14),
            ("counter", -0.02, 0.30, 0.36, 0.14),
            ("crate", 0.38, 0.42, 0.14, 0.10),
            ("lamp", 0.12, 0.0, 0.10, 0.14),
        ],
    },
    "pawnshop": {
        "label": "Pawnshop", "layout": "storefront", "accent": "#C9A24A",
        "elements": [
            ("grille", 0.02, 0.10, 0.40, 0.30),
            ("counter", 0.0, 0.28, 0.48, 0.16),
            ("pawn_shelf", -0.34, 0.12, 0.24, 0.26),
            ("pawn_shelf", 0.36, 0.10, 0.22, 0.24),
            ("hanging_bulb", 0.42, 0.0, 0.06, 0.10),
            ("door", -0.42, 0.10, 0.16, 0.26),
            ("lamp", -0.44, 0.0, 0.10, 0.14),
        ],
    },
    "karinderya": {
        "label": "Karinderya", "layout": "storefront", "accent": "#D98A3A",
        "elements": [
            ("window", -0.40, 0.06, 0.26, 0.22),
            ("awning", 0.02, 0.05, 0.40, 0.12),
            ("counter", 0.02, 0.26, 0.46, 0.16),
            ("food_tray", -0.16, 0.22, 0.18, 0.10),
            ("food_tray", 0.16, 0.22, 0.18, 0.10),
            ("table", -0.20, 0.36, 0.22, 0.09),
            ("bench", 0.28, 0.36, 0.20, 0.10),
            ("shelf", 0.38, 0.10, 0.16, 0.18),
            ("lamp", -0.16, 0.0, 0.10, 0.14),
        ],
    },
    "jeepney": {
        "label": "Jeepney", "layout": "vehicle_interior", "accent": "#C08A5A",
        "elements": [
            ("window_strip", 0.0, 0.0, 0.40, 0.10),
            ("seat", -0.40, 0.28, 0.22, 0.12),
            ("seat", 0.40, 0.28, 0.22, 0.12),
            ("driver_back", 0.02, 0.18, 0.16, 0.20),
            ("rearview", 0.02, 0.04, 0.14, 0.10),
            ("charm", 0.02, 0.0, 0.06, 0.10),
            ("handrail", 0.0, 0.0, 0.40, 0.10),
            ("hanging_bulb", 0.24, 0.04, 0.06, 0.10),
        ],
    },
    "barangay_court": {
        "label": "Barangay Court", "layout": "outdoor_open",
        "accent": "#C9A24A",
        "elements": [
            ("hoop", 0.34, 0.10, 0.20, 0.22),
            ("court_lines", 0.0, 0.0, 0.40, 0.10),
            ("bench", -0.28, 0.32, 0.26, 0.10),
            ("tree", -0.38, 0.16, 0.20, 0.22),
            ("pole", 0.46, 0.0, 0.10, 0.90),
            ("sky_orb", 0.0, 0.0, 0.12, 0.12),
            ("lamp", -0.06, 0.0, 0.10, 0.14),
        ],
    },
    "hospital_hallway": {
        "label": "Hospital Hallway", "layout": "interior_wall",
        "accent": "#8AA8C9",
        "elements": [
            ("door", -0.34, 0.08, 0.16, 0.24),
            ("door", 0.34, 0.08, 0.16, 0.24),
            ("cross_sign", 0.02, 0.00, 0.12, 0.12),
            ("stretcher", -0.04, 0.36, 0.34, 0.14),
            ("iv_pole", 0.26, 0.16, 0.08, 0.24),
            ("handrail", 0.0, 0.0, 0.40, 0.10),
            ("bench", -0.34, 0.34, 0.22, 0.10),
            ("window", 0.0, 0.04, 0.18, 0.16),
            ("clock", 0.18, 0.0, 0.14, 0.08),
            ("lamp", -0.16, 0.0, 0.10, 0.14),
        ],
    },
    "boarding_house": {
        "label": "Boarding House", "layout": "interior_window",
        "accent": "#8A7A98",
        "elements": [
            ("window", -0.40, 0.06, 0.24, 0.22),
            ("curtain", -0.42, 0.06, 0.20, 0.24),
            ("bed", 0.14, 0.24, 0.38, 0.18),
            ("wardrobe", 0.40, 0.14, 0.18, 0.34),
            ("door", -0.02, 0.10, 0.16, 0.24),
            ("lamp", -0.20, 0.02, 0.10, 0.14),
            ("table", -0.12, 0.34, 0.22, 0.10),
            ("chair", -0.22, 0.40, 0.12, 0.10),
        ],
    },
    "ph_street": {
        "label": "Philippine Street", "layout": "street", "accent": "#D9A046",
        "elements": [
            ("facade", -0.32, 0.0, 0.32, 0.30),
            ("facade", 0.28, 0.0, 0.34, 0.30),
            ("tree", 0.84, 0.16, 0.18, 0.22),
            ("wires", 0.0, 0.0, 0.40, 0.10),
            ("tricycle", 0.0, 0.30, 0.26, 0.16),
            ("pole", -0.38, 0.0, 0.10, 0.90),
            ("pipe", 0.12, 0.0, 0.08, 1.0),
            ("sky_orb", 0.0, 0.0, 0.10, 0.10),
        ],
    },
    "airport_arrival": {
        "label": "Sa Airport", "layout": "interior_wall",
        "accent": "#7A8AB8",
        "elements": [
            ("glass_door", -0.30, 0.08, 0.18, 0.34),
            ("glass_door", 0.30, 0.08, 0.18, 0.34),
            ("window_strip", 0.0, 0.0, 0.44, 0.10),
            ("ceiling_light", -0.18, 0.0, 0.24, 0.06),
            ("ceiling_light", 0.18, 0.0, 0.24, 0.06),
            ("icon_sign", 0.24, 0.02, 0.16, 0.09),
            ("counter", 0.16, 0.30, 0.32, 0.12),
            ("luggage_cart", -0.26, 0.32, 0.22, 0.18),
            ("platform_line", 0.0, 0.50, 0.44, 0.08),
            ("bench", -0.30, 0.34, 0.16, 0.10),
        ],
    },
    "airport_curb": {
        "label": "Sa Airport", "layout": "street", "accent": "#6A86B8",
        "elements": [
            ("facade", -0.22, 0.0, 0.32, 0.32),
            ("taxi", 0.18, 0.30, 0.36, 0.18),
            ("pole", -0.36, 0.0, 0.10, 0.88),
            ("sky_orb", 0.0, 0.0, 0.10, 0.10),
            ("path", 0.0, 0.52, 0.46, 0.10),
            ("lamp", -0.36, 0.02, 0.10, 0.14),
            ("bench", 0.30, 0.34, 0.16, 0.10),
        ],
    },
    "simbahan": {
        "label": "Simbahan", "layout": "interior_wall", "accent": "#D9A84A",
        "wall": "#202A2C", "floor": "#141A1B", "ceiling": "#0E1314",
        "day_glow": 0.40,
        "elements": [
            ("arch_window", -0.32, -0.12, 0.18, 0.44),
            ("arch_window", -0.10, -0.15, 0.18, 0.48),
            ("arch_window", 0.12, -0.15, 0.18, 0.48),
            ("arch_window", 0.34, -0.12, 0.18, 0.44),
            ("cross", 0.0, -0.30, 0.10, 0.18),
            ("altar", 0.0, 0.00, 0.36, 0.16),
            ("aisle_runner", 0.0, 0.66, 0.24, 0.35),
            ("pew", -0.30, 0.30, 0.34, 0.16),
            ("pew", -0.30, 0.42, 0.30, 0.14),
            ("pew", 0.30, 0.30, 0.34, 0.16),
            ("pew", 0.30, 0.42, 0.30, 0.14),
        ],
    },
    "parish_office": {
        "label": "Parish Office", "layout": "interior_wall",
        "accent": "#C99A5A", "wall": "#3A2A22", "floor": "#241A14",
        "ceiling": "#1A120E",
        "elements": [
            ("window", -0.32, -0.10, 0.24, 0.22),
            ("framed_cross", 0.40, -0.14, 0.12, 0.16),
            ("shelf", 0.36, 0.12, 0.20, 0.26),
            ("cabinet", 0.36, 0.34, 0.18, 0.22),
            ("table", -0.06, 0.28, 0.36, 0.12),
            ("chair", -0.20, 0.36, 0.14, 0.10),
            ("lamp", -0.42, 0.00, 0.10, 0.14),
        ],
    },
    "kotse": {
        "label": "Sa Taxi", "layout": "vehicle_interior", "accent": "#C08A5A",
        "elements": [
            ("window_strip", 0.0, 0.02, 0.42, 0.12),
            ("seat", -0.28, 0.30, 0.22, 0.12),
            ("seat", 0.28, 0.30, 0.22, 0.12),
            ("headrest", -0.28, 0.24, 0.12, 0.08),
            ("headrest", 0.28, 0.24, 0.12, 0.08),
            ("driver_back", 0.0, 0.18, 0.18, 0.20),
            ("rearview", 0.0, 0.04, 0.14, 0.10),
            ("hanging_bulb", 0.36, 0.04, 0.06, 0.10),
            ("door", -0.30, 0.12, 0.14, 0.28),
        ],
    },
    "bahay_bacoor": {
        "label": "Sa Bahay", "layout": "interior_window",
        "accent": "#C99A5A",
        "elements": [
            ("window", -0.34, 0.04, 0.20, 0.24),
            ("curtain", -0.36, 0.05, 0.16, 0.24),
            ("door", 0.28, 0.12, 0.16, 0.28),
            ("jacket_hook", -0.02, 0.06, 0.16, 0.26),
            ("table", -0.10, 0.34, 0.24, 0.10),
            ("lamp", -0.34, 0.02, 0.10, 0.14),
            ("clock", 0.34, 0.0, 0.12, 0.08),
            ("chair", -0.26, 0.38, 0.14, 0.10),
        ],
    },
}


def split_venue_id(venue_id):
    """'karinderya_gabi' -> ('karinderya', 'gabi'); 'tindahan' -> ('tindahan', None)."""
    text = str(venue_id or "")
    base, sep, suffix = text.rpartition("_")
    if sep and suffix in VENUE_VARIANTS:
        return base, suffix
    return text, None


def is_catalog_venue(venue_id):
    base, suffix = split_venue_id(venue_id)
    if base in VENUE_CATALOG and (base not in LEGACY_BARE_VENUES or suffix):
        return True
    return False


def catalog_venue_ids():
    out = []
    for base in VENUE_CATALOG:
        for suffix in VENUE_VARIANTS:
            out.append("%s_%s" % (base, suffix))
    return out


def _shift_hex(value, toward, amount):
    value = value.lstrip("#")
    rgb = tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    out = tuple(int(round(c + (t - c) * amount)) for c, t in zip(rgb, toward))
    return "#%02X%02X%02X" % out


def _catalog_venue(base, variant, venue_id, label=None):
    entry = VENUE_CATALOG[base]
    layout = entry["layout"]
    wall, floor, ceiling, accent = VENUE_PALETTES[layout]
    wall = entry.get("wall") or wall
    floor = entry.get("floor") or floor
    ceiling = entry.get("ceiling") or ceiling
    if entry.get("accent"):
        accent = entry["accent"]
    if variant == "gabi":
        wall = _shift_hex(wall, (8, 6, 14), 0.34)
        floor = _shift_hex(floor, (6, 5, 10), 0.30)
        ceiling = _shift_hex(ceiling, (4, 3, 8), 0.30)
        accent = _shift_hex(accent, (255, 224, 180), 0.05)
    else:
        # Day is clearly brighter and warmer than gabi, while still muted.
        wall = _shift_hex(wall, (255, 226, 186), 0.18)
        floor = _shift_hex(floor, (255, 214, 170), 0.13)
        ceiling = _shift_hex(ceiling, (255, 238, 210), 0.10)
        accent = _shift_hex(accent, (255, 214, 150), 0.14)
    palette = {"wall": wall, "floor": floor, "ceiling": ceiling,
               "accent": accent}
    elements = []
    head_sensitive = {"clock", "lamp", "lamp_cone", "street_lamp", "window",
                      "poster", "hanging_bulb", "monitor", "cross_sign",
                      "iv_pole", "sachets", "pots"}
    outdoor_layouts = ("street", "outdoor_open")
    for i, (kind, x, y, w, h) in enumerate(entry["elements"]):
        # An indoor pendant must never hang in the open air. Use a street lamp.
        if kind == "lamp" and layout in outdoor_layouts:
            kind = "street_lamp"
        # Keep small wall objects out of the close-up head zone. Move them to
        # the nearest edge instead of deleting them.
        if kind in head_sensitive and w <= 0.40 and -0.34 < x < 0.34:
            if y > -0.10 and y < 0.42:
                x = -0.42 if x < 0 else 0.42
        elements.append({
            "kind": kind, "x": x, "y": y, "w": w, "h": h,
            "color": accent if i % 2 == 0 else wall,
            "text": None,
        })
    word = entry["label"]
    label = label or word
    spec = {
        "id": venue_id,
        "label": label,
        "layout": layout,
        "variant": variant,
        "built": True,
        "palette": palette,
        "elements": elements,
    }
    if entry.get("house") is False:
        spec["house"] = False
    if entry.get("day_glow") is not None:
        spec["day_glow"] = entry["day_glow"]
    return spec


def layout_for(venue_id):
    text = venue_id.lower()
    for keys, layout in LAYOUT_KEYWORDS:
        if any(k in text for k in keys):
            return layout
    return "interior_wall"


def humanize(venue_id):
    return " ".join(w.capitalize() for w in re.split(r"[_\-]+", venue_id) if w)


def derive_venue(venue_id, label=None):
    """Deterministic venue spec: same id -> same place in every part."""
    base, suffix = split_venue_id(venue_id)
    if is_catalog_venue(venue_id):
        variant = suffix or "day"
        return _catalog_venue(base, variant, venue_id, label)
    rng = random.Random(_seed("venue:" + venue_id))
    layout = layout_for(venue_id)
    wall, floor, ceiling, accent = VENUE_PALETTES[layout]
    palette = {"wall": wall, "floor": floor, "ceiling": ceiling, "accent": accent}

    pool = list(ELEMENT_POOLS[layout])
    rng.shuffle(pool)
    count = rng.randint(3, max(3, min(6, len(pool))))
    elements = []
    for i in range(count):
        kind = pool[i % len(pool)]
        if kind == "lamp" and layout in ("street", "outdoor_open"):
            kind = "street_lamp"
        elements.append({
            "kind": kind,
            "x": round(rng.uniform(-0.40, 0.40), 3),
            "y": round(rng.uniform(-0.05, 0.36), 3),
            "w": round(rng.uniform(0.12, 0.30), 3),
            "h": round(rng.uniform(0.10, 0.26), 3),
            "color": accent if i % 2 == 0 else wall,
            "text": label or humanize(venue_id) if kind == "signboard" else None,
        })
    return {
        "id": venue_id,
        "label": label or humanize(venue_id),
        "layout": layout,
        "palette": palette,
        "elements": elements,
    }


def resolve_venue_id(venue_id):
    """Resolve a requested venue id to the closest builder venue.

    Returns (resolved_id, warning). Legacy bare ids keep their old generic
    builder so existing stories never change. Unknown *variant* ids (the
    `_day`/`_gabi` set) fall back to the nearest catalog builder and warn.
    """
    venue_id = str(venue_id or "kalsada")
    if is_catalog_venue(venue_id):
        return venue_id, None
    base, suffix = split_venue_id(venue_id)
    if suffix:
        target = nearest_token(base, list(VENUE_CATALOG))
        resolved = "%s_%s" % (target, suffix)
        return resolved, ("venue %r is unknown; using closest builder venue %r "
                          "(never another story's saved venue)"
                          % (venue_id, resolved))
    return venue_id, None


def venue_asset_image(venue_id):
    """Optional `assets/venues/<base>.png` far layer. Never downloaded."""
    base, _suffix = split_venue_id(venue_id)
    path = os.path.join(ROOT, "assets", "venues", "%s.png" % base)
    return path if os.path.isfile(path) else None


def collect_venues(plans, overrides=None, warnings=None):
    overrides = overrides or {}
    venues = {}
    for plan in plans:
        for beat in plan.get("beats", []):
            for key in ("venue", "after_venue"):
                vid = beat.get(key)
                if key == "venue" and not vid:
                    vid = plan.get("venue") or "kalsada"
                if not vid or vid in venues:
                    continue
                resolved, warning = resolve_venue_id(vid)
                if warning and warnings is not None:
                    warnings.append(warning)
                spec = derive_venue(resolved, overrides.get(vid)
                                    or overrides.get(resolved))
                if resolved != vid:
                    spec["fallback_from"] = vid
                    spec["id"] = vid
                image = venue_asset_image(resolved)
                if image:
                    spec["background_image"] = os.path.relpath(
                        image, ROOT).replace("\\", "/")
                    spec.setdefault("image_source", "")
                    if warnings is not None and not spec.get("image_source"):
                        warnings.append(
                            "venue %r uses %s but image_source is empty - add a "
                            "source/license note to venues.json"
                            % (resolved, spec["background_image"]))
                venues[vid] = spec
    return venues


# ---------------------------------------------------------------------------
# plan validation
# ---------------------------------------------------------------------------
REQUIRED_BEAT = ("beat", "line_id", "speaker", "text", "venue", "mood",
                 "shot", "camera")


def _shot_variety_warnings(beats, warnings):
    """Soft planner rules. Not hard problems, so old plans still validate."""
    run_shot, run = None, 0
    dutch = 0
    for i, beat in enumerate(beats):
        shot = beat.get("shot") or "CU"
        if shot == run_shot:
            run += 1
        else:
            run_shot, run = shot, 1
        if run == 4:
            warnings.append("beats %d-%d are four %s shots in a row (max 3)"
                            % (i - 2, i + 1, shot))
        if shot == "DUTCH":
            dutch += 1
            mood = (beat.get("mood") or "").lower()
            shocked = any(str(expr).lower() == "shocked"
                          for expr in (beat.get("expressions") or {}).values())
            if mood not in ("tension", "red", "blackout") and not shocked:
                warnings.append("beat %d uses DUTCH off a shock/tension beat"
                                % (beat.get("beat") or i + 1))
    if dutch > 2:
        warnings.append("plan uses DUTCH %d times (max 2 per part)" % dutch)
    if beats and not any((b.get("shot") or "") in ("MED", "OTS") for b in beats):
        warnings.append("scene has no MED or OTS shot")


def validate_plan(plan, story, venues, warnings=None):
    problems = []
    warnings = warnings if warnings is not None else []
    cast_names = {c.name for c in story.cast}
    venue_ids = set(venues)
    beats = plan.get("beats") or []
    if not beats:
        problems.append("plan has no beats")
    for i, beat in enumerate(beats):
        tag = "beat %d (%s)" % (i + 1, beat.get("line_id", "?"))
        for key in REQUIRED_BEAT:
            if key not in beat:
                problems.append("%s: missing %r" % (tag, key))
        speaker = beat.get("speaker")
        if speaker and speaker != "NARRATOR" and speaker not in cast_names:
            problems.append("%s: speaker %r not in TAUHAN" % (tag, speaker))
        for key in ("venue", "after_venue"):
            vid = beat.get(key)
            if not vid or vid in venue_ids:
                continue
            resolved, warning = resolve_venue_id(vid)
            if warning:
                warnings.append("%s: %s" % (tag, warning))
            if resolved not in venue_ids:
                problems.append("%s: %s %r not in venues.json "
                                "(nearest builder: %r)"
                                % (tag, key, vid, resolved))
        if beat.get("mood") and beat["mood"] not in MOODS:
            problems.append("%s: mood %r not in %s (nearest: %r)"
                            % (tag, beat["mood"], ", ".join(MOODS),
                               nearest_token(beat["mood"], MOODS)))
        shot = beat.get("shot")
        if shot and shot not in SHOTS:
            if shot in SHOT_ALIASES:
                target, warning = resolve_shot(shot)
                warnings.append("%s: %s" % (tag, warning))
            else:
                problems.append("%s: shot %r not in %s (nearest: %r)"
                                % (tag, shot, ", ".join(SHOTS),
                                   nearest_token(shot, SHOTS)))
        cam = beat.get("camera") or {}
        if cam.get("move") and cam["move"] not in MOVES:
            problems.append("%s: camera move %r not in %s (nearest: %r)"
                            % (tag, cam["move"], ", ".join(MOVES),
                               nearest_token(cam["move"], MOVES)))
        pose = beat.get("pose")
        if pose and pose not in POSES:
            problems.append("%s: pose %r not in %s (nearest: %r)"
                            % (tag, pose, ", ".join(POSES),
                               nearest_token(pose, POSES)))
        hand = beat.get("hand")
        if hand and hand not in HAND_POSES:
            problems.append("%s: hand %r not in %s (nearest: %r)"
                            % (tag, hand, ", ".join(HAND_POSES),
                               nearest_token(hand, HAND_POSES)))
        for name in (beat.get("subject") or []) + (beat.get("background_chars") or []):
            if name not in cast_names:
                problems.append("%s: character %r not in TAUHAN" % (tag, name))
        for name, expr in (beat.get("expressions") or {}).items():
            if name not in cast_names:
                problems.append("%s: expression for unknown %r" % (tag, name))
            if expr not in PRESET_NAMES:
                problems.append("%s: expression %r not in presets (nearest: %r)"
                                % (tag, expr, nearest_token(expr, PRESET_NAMES)))
        for fx in beat.get("effects") or []:
            kind = fx.get("type") if isinstance(fx, dict) else fx
            if kind not in EFFECT_TYPES:
                problems.append("%s: effect %r not in EFFECT_TYPES (nearest: %r)"
                                % (tag, kind,
                                   nearest_token(kind, EFFECT_TYPES)))
            on = fx.get("on") if isinstance(fx, dict) else None
            if on and on not in cast_names:
                problems.append("%s: effect on unknown %r" % (tag, on))
        prop = beat.get("prop")
        if prop and not isinstance(prop, dict):
            problems.append("%s: prop must be an object" % tag)
        elif isinstance(prop, dict) and prop.get("kind"):
            kind = prop.get("kind")
            if kind not in PROP_KINDS:
                problems.append("%s: prop kind %r not in PROP_KINDS "
                                "(nearest: %r)"
                                % (tag, kind,
                                   nearest_token(kind, PROP_KINDS)))
    _shot_variety_warnings(beats, warnings)
    return problems


VOICE_CAST_KEYS = ("voice_id", "voice_name", "model_id", "design_id",
                   "engine_voice", "rate", "pitch", "language")


def _merge_voice(existing, default):
    """Keep a chosen provider voice across regenerations of cast.json."""
    merged = dict(default)
    for key in VOICE_CAST_KEYS:
        if existing.get(key):
            merged[key] = existing[key]
    merged["engine"] = existing.get("engine") or default.get("engine")
    return merged


def write_assets(story, plans, out_dir=None):
    slug = slug_for(story.title)
    base = out_dir or os.path.join(OUTPUT, slug, "plans")
    os.makedirs(base, exist_ok=True)
    cast = cast_locked(story)
    cast["engine"] = story.voice_engine

    previous = {}
    path = os.path.join(base, "cast.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                previous = json.load(fh)
        except (OSError, ValueError):
            previous = {}

    if "design_version" in previous:
        try:
            design_version = int(previous["design_version"])
        except (TypeError, ValueError):
            design_version = DESIGN_VERSION_DEFAULT
        if design_version not in (DESIGN_VERSION_LEGACY, DESIGN_VERSION_DEFAULT):
            design_version = DESIGN_VERSION_DEFAULT
    elif previous:
        # A pre-versioning cast.json is version 1. Never silently upgrade it.
        design_version = DESIGN_VERSION_LEGACY
    else:
        design_version = DESIGN_VERSION_DEFAULT
    cast["design_version"] = design_version

    old_chars = previous.get("characters") or {}
    for name, entry in cast["characters"].items():
        old = (old_chars.get(name) or {}).get("voice") or {}
        entry["voice"] = _merge_voice(old, entry["voice"])
        entry["voice"]["engine"] = story.voice_engine

    bida = cast.get("bida") or ""
    if not bida or bida not in cast["characters"]:
        raise StoryError("TAUHAN needs exactly one BIDA character")
    bida_voice = dict(cast["characters"][bida]["voice"])
    bida_voice["engine"] = story.voice_engine
    bida_voice["narrator"] = True
    cast["narrator"] = {"name": bida, "voice": bida_voice}
    cast["narrator_voice"] = dict(bida_voice)

    cast["elevenlabs_plan"] = story.elevenlabs_plan
    venues = collect_venues(plans)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cast, fh, indent=2, ensure_ascii=False)
    with open(os.path.join(base, "venues.json"), "w", encoding="utf-8") as fh:
        json.dump(venues, fh, indent=2, ensure_ascii=False)
    return slug, cast, venues


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--assets", action="store_true")
    ap.add_argument("--story", default=STORY_PROMPT)
    args = ap.parse_args(argv)

    story = parse_story(args.story)
    problems = validate_story(story)
    slug = slug_for(story.title)
    print("title : %s" % story.title)
    print("slug  : %s" % slug)
    print("cast  : %s" % ", ".join("%s (%s)" % (c.name, c.voice["voice"].split("-")[2])
                                   for c in story.cast))
    for part in story.parts:
        print("part %d: %d lines, %d spoken words"
              % (part.number, len(part.lines), part.spoken_words()))

    plans = []
    for part in story.parts:
        path = plan_paths(slug, part.number)["plan"]
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                plans.append(json.load(fh))
    plan_warnings = []
    if plans:
        venues = collect_venues(plans, warnings=plan_warnings)
        for plan in plans:
            label = plan.get("part") or "?"
            for problem in validate_plan(plan, story, venues,
                                         warnings=plan_warnings):
                problems.append("p%s: %s" % (label, problem))

    if problems:
        print("\nPROBLEMS (%d):" % len(problems))
        for p in problems:
            print("  - %s" % p)
    if plan_warnings:
        print("\nWARNINGS (%d):" % len(plan_warnings))
        for w in plan_warnings:
            print("  - %s" % w)

    if args.assets:
        slug, cast, venues = write_assets(story, plans)
        print("\nwrote plans/cast.json (%d characters) and plans/venues.json "
              "(%d venues) for %s" % (len(cast["characters"]), len(venues), slug))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
