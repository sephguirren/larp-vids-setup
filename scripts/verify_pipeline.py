"""Verification for the 2D Tagalog drama pipeline.

    python scripts/verify_pipeline.py            # tolerant: not-yet-built = SKIP
    python scripts/verify_pipeline.py --strict   # final gate: SKIP is a failure

The suite is incremental on purpose: it runs after every build phase, so
checks whose inputs do not exist yet report SKIP instead of FAIL. At the end
of the migration run it with --strict, where nothing may be skipped.

Sections
  A  layout, project instructions, and slash commands
  B  repo hygiene (no 3D leftovers, no banned strings, nothing unreferenced)
  C  STORY_PROMPT.md schema (MODE: FIVE_PART, 5 BAHAGI, CTAs)
  D  Tagalog TTS module
  E  2D renderer modules + style test clip
  F  delivered parts (1080x1920, 30 fps, audio, 110-125 s, log targets)
  G  output isolation, temp cleanup, two-story separation
  H  per-story state (story_state.json + saved story.md)
"""

import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import types

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
COMMANDS = os.path.join(ROOT, ".opencode", "command")
OUTPUT = os.path.join(ROOT, "output")
STORY = os.path.join(ROOT, "STORY_PROMPT.md")
COMMAND_NAMES = ("write-story-drama", "make-story", "voices", "audition",
                 "story-status", "caption")

if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

WIDTH, HEIGHT, FPS = 1080, 1920, 30
MIN_SECONDS, MAX_SECONDS = 110.0, 125.0
MAX_RENDER_SECONDS = 360.0
MAX_PEAK_MB = 1536.0

# built from pieces so this file never matches its own banned-string scan
BANNED = [
    "In " + "this town",
    "ONE" + "_SHOT",
    "TWO" + "_PART",
    "write-story-" + "kids",
    "ko" + "koro",
    "lod" + "smith",
    "Bl" + "ender",
    "R1" + "5",
]

results = {"pass": 0, "fail": 0, "skip": 0}
fails = []


def check(label, cond, detail=""):
    if cond:
        results["pass"] += 1
        print("  PASS  %s" % label)
    else:
        results["fail"] += 1
        fails.append("%s%s" % (label, (" (%s)" % detail) if detail else ""))
        print("  FAIL  %s%s" % (label, (" (%s)" % detail) if detail else ""))


def skip(label, reason):
    results["skip"] += 1
    print("  SKIP  %s - %s" % (label, reason))


def section(name):
    print("\n%s" % name)


def read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def exists(rel):
    return os.path.isfile(os.path.join(ROOT, rel))


def command_description(name):
    """First non-frontmatter, non-empty line of a custom command file."""
    path = os.path.join(COMMANDS, "%s.md" % name)
    if not os.path.isfile(path):
        return ""
    lines = read(path).splitlines()
    index = 0
    if lines and lines[0].strip() == "---":
        index = 1
        while index < len(lines) and lines[index].strip() != "---":
            index += 1
        index += 1
    for line in lines[index:]:
        text = line.strip()
        if text:
            return re.sub(r"^#{1,6}\s*", "", text).strip()
    return ""


def present_or_skip(label, rels):
    """True when every rel exists; SKIP the label and return False otherwise."""
    missing = [r for r in rels if not exists(r)]
    if missing:
        skip(label, "not built yet: %s" % ", ".join(missing))
        return False
    return True


def load_module(name):
    try:
        return __import__(name)
    except Exception as exc:  # noqa: BLE001 - a missing dep is a SKIP, not a crash
        skip("import %s" % name, "%s" % exc)
        return None


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True)


def ffprobe(path):
    out = run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
               "-of", "json", path])
    try:
        return json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def stream(info, kind):
    return next((s for s in info.get("streams", [])
                 if s.get("codec_type") == kind), {})


def fps_of(stream_info):
    raw = stream_info.get("r_frame_rate") or stream_info.get("avg_frame_rate")
    try:
        num, den = raw.split("/")
        return float(num) / float(den or 1)
    except (ValueError, AttributeError, ZeroDivisionError):
        return 0.0


def caption_sections(path):
    """Split a captions/<slug>-pN.txt file into its four labelled sections."""
    labels = {
        "CAPTION:": "caption",
        "HASHTAGS:": "hashtags",
        "YOUTUBE TITLE:": "youtube",
        "POSTING CHECKLIST:": "checklist",
    }
    out = {key: "" for key in labels.values()}
    current = None
    for raw in read(path).splitlines():
        line = raw.strip()
        if line.upper() in labels:
            current = labels[line.upper()]
            continue
        if current:
            out[current] += line + "\n"
    return {key: value.strip() for key, value in out.items()}


def story_slug():
    if not exists("STORY_PROMPT.md"):
        return None
    try:
        mod = __import__("story_schema")
        return mod.slug_for(mod.parse_story(STORY).title)
    except Exception:  # noqa: BLE001 - schema module lands in phase 2
        return None


def story_dirs():
    if not os.path.isdir(OUTPUT):
        return []
    return sorted(d for d in os.listdir(OUTPUT)
                  if os.path.isdir(os.path.join(OUTPUT, d))
                  and not d.startswith("_") and not d.startswith("."))


# ---------------------------------------------------------------------------
# A. layout and commands
# ---------------------------------------------------------------------------
def verify_layout():
    section("A. Layout, instructions, and slash commands")
    check("STORY_PROMPT.md exists", exists("STORY_PROMPT.md"))
    check("README.md exists", exists("README.md"))
    check("Project_Summary___Handoff.md exists",
          exists("Project_Summary___Handoff.md"))
    check("requirements.txt exists", exists("requirements.txt"))

    # Command Code 1.96.1 loads <root>/AGENTS.md (and <root>/.commandcode/AGENTS.md);
    # OpenCode loads <root>/AGENTS.md, falling back to CLAUDE.md. One root
    # AGENTS.md is the shared standing-rules file for both.
    check("AGENTS.md exists at project root (Command Code + OpenCode)",
          exists("AGENTS.md"))
    if exists("AGENTS.md"):
        rules = read(os.path.join(ROOT, "AGENTS.md")).lower()
        rule_checks = (
            ("voice approval gate", "voices_approved: true"),
            ("one generation per line", "no automatic retries"),
            ("free-plan check", "not on the free plan"),
            ("line-ID filenames", "p{n}_l{nn}.mp3"),
            ("Windows-safe text", "illegal in windows filenames"),
            ("secret handling", "stays in `.gitignore`"),
            ("one BIDA and unique voices", "exactly one character is `bida`"),
            ("first-person narration", "narration is in first person"),
            ("3-4 speaking characters", "3-4 speaking characters"),
            ("110-125 second parts", "110-125 seconds"),
            ("child-voice rule", "never try to design or clone a child's voice"),
            ("delete confirmation", "wait for the owner's ok"),
            ("stop points", "unless the owner said `all`"),
            ("originality", "always original"),
        )
        for label, needle in rule_checks:
            check("AGENTS.md: %s" % label, needle in rules)
    else:
        skip("AGENTS.md rules", "file missing")

    alt_rules = os.path.join(ROOT, ".opencode", "AGENTS.md")
    if os.path.isfile(alt_rules):
        alt = read(alt_rules).lower()
        check(".opencode/AGENTS.md points to or repeats AGENTS.md rules",
              "agents.md" in alt or "voices_approved" in alt)
    else:
        check("no separate .opencode/AGENTS.md needed", True)

    for name in COMMAND_NAMES:
        rel = ".opencode/command/%s.md" % name
        check("/%s command exists" % name, exists(rel))
        description = command_description(name)
        check("/%s has a description" % name, bool(description),
              "add a one-line heading after optional frontmatter")
        check("/%s description names the command" % name,
              description.lower().startswith("/%s" % name),
              description[:72])
    check("/write-story-kids removed",
          not exists(".opencode/command/write-story-kids.md"))

    wrong_key = "PAMA" + "TAG"
    key_files = ["STORY_PROMPT.md", "scripts/story_schema.py"] + [
        ".opencode/command/%s.md" % name for name in COMMAND_NAMES]
    bad_keys = [rel for rel in key_files
                if os.path.isfile(os.path.join(ROOT, rel))
                and wrong_key in read(os.path.join(ROOT, rel))]
    check("title key is PAMAGAT everywhere", bad_keys == [],
          ", ".join(bad_keys))
    check("STORY_PROMPT.md declares PAMAGAT",
          exists("STORY_PROMPT.md") and "PAMAGAT:" in read(STORY))

    for mod in ("story_schema", "voice_lines", "align", "sfx", "audio_mix",
                "captions", "characters", "backgrounds", "effects", "camera",
                "render_2d", "output_cleanup", "qc"):
        if not exists("scripts/%s.py" % mod):
            skip("script %s.py" % mod, "not built yet")
            continue
        check("script %s.py present" % mod, True)
    check("preview_cast.py present", exists("scripts/preview_cast.py"))
    if exists("scripts/story_schema.py"):
        check("cast generator source defaults to design_version 2",
              "DESIGN_VERSION_DEFAULT = 2" in
              read(os.path.join(SCRIPTS, "story_schema.py")))

    if exists(".opencode/command/write-story-drama.md"):
        src = read(os.path.join(COMMANDS, "write-story-drama.md"))
        check("drama command writes FIVE_PART", "MODE: FIVE_PART" in src)
        check("drama command defines TAUHAN", "TAUHAN" in src)
        check("drama command defines BAHAGI", "BAHAGI" in src)
        check("drama command targets couples/relationships",
              "couples" in src.lower() and "romantic relationships" in src.lower())
        check("drama command writes STORY_FORMAT 2",
              "STORY_FORMAT: 2" in src)
        check("drama command documents END_CARD modes",
              "END_CARD:" in src and all(mode in src for mode in
                                         ("minimal", "full", "off")))
        check("drama command documents the five-part arc",
              all(role in src for role in
                  ("Hook + setup", "Rising action", "Climax",
                   "Falling action", "Resolution + reflection")))
        check("drama command bans CTA words in Parts 1-4",
              all(word in src for word in
                  ("Abangan", "i-follow", "follow", "like", "comment",
                   "susunod")))
        check("drama command documents the closing question",
              "Ikaw, kung ikaw si" in src and "kaya mo bang" in src)
        check("drama command documents narration voice examples",
              all(name in src for name in ("Pepe", "Luigi", "Nene", "Cielle")))
        check("drama command saves previous story.md", "story.md" in src)
        check("drama command creates story_state.json",
              "story_state.json" in src)
        check("drama command template has a caption flag",
              '"caption": false' in src)
        check("drama command documents new hair styles",
              all(style in src for style in
                  ("bob_sidebangs", "parted_crop", "pigtails")))
        check("drama command documents new accessories",
              all(tag in src for tag in
                  ("badge_card", "polo_collar", "eyebags_tired",
                   "pocket_seam", "ring_pendant")))
        check("drama command documents new props and pawnshop",
              all(tag in src for tag in
                  ("candy_tin", "candy", "small_box", "pawnshop")))
        check("drama command writes design_version 2",
              "design_version: 2" in src)
        check("drama command documents new shot tokens",
              all(token in src for token in ("MED", "OTS", "DUTCH", "POV")))
        check("drama command documents new venues",
              all(name in src for name in ("sari_sari", "karinderya",
                                            "barangay_court", "ph_street")))
        check("drama command uses $ARGUMENTS", "$ARGUMENTS" in src)

    if exists(".opencode/command/make-story.md"):
        src = read(os.path.join(COMMANDS, "make-story.md"))
        check("make-story requires approved voices", "voices_approved" in src)
        check("make-story mentions voice_lines.py", "voice_lines.py" in src)
        check("make-story mentions render_2d.py", "render_2d.py" in src)
        check("make-story mentions output_cleanup.py", "output_cleanup.py" in src)
        check("make-story mentions qc.py", "qc.py" in src)
        check("make-story routes output by slug", "<slug>" in src)
        check("make-story saves by line ID", "line_id" in src)
        check("make-story handles plan mode", "plan" in src.lower())
        check("make-story handles all mode", "all" in src.lower())
        check("make-story checks credits",
              "elevenlabs_check_subscription" in src)
        check("make-story updates story_state.json",
              "story_state.json" in src)
        check("make-story creates a caption after QC", "/caption" in src)
        check("make-story never overwrites a caption",
              "never overwrite" in src.lower())
    else:
        skip("make-story command", "command not rewritten yet")


# ---------------------------------------------------------------------------
# B. repo hygiene
# ---------------------------------------------------------------------------
def verify_hygiene():
    section("B. Repo hygiene")
    dead = ["assets/master_town.blend", "assets/rig/r15_ik.blend",
            "assets/tts/kokoro-v1.0.onnx", "tools/lodsmith",
            "scripts/render_part.py", "scripts/build_master_town.py",
            "scripts/make_faces.py", "scripts/tts_and_captions.py",
            "scripts/mux_final.py", "%D%", "%S%", "assets/venues",
            "assets/faces", "assets/city", "assets/materials"]
    leftovers = [d for d in dead if os.path.exists(os.path.join(ROOT, d))]
    check("no 3D pipeline files/folders left", leftovers == [], ", ".join(leftovers))

    stray_assets = []
    for base, _dirs, files in os.walk(os.path.join(ROOT, "assets")):
        rel = os.path.relpath(base, ROOT).replace("\\", "/")
        if rel == "assets/music":
            continue
        if files:
            stray_assets.append(rel)
    check("assets/ holds only music/", stray_assets == [], ", ".join(stray_assets))

    scan = []
    for pattern in ("scripts/*.py", ".opencode/command/*.md"):
        scan.extend(glob.glob(os.path.join(ROOT, pattern)))
    hits = []
    for path in scan:
        if os.path.basename(path) == "verify_pipeline.py":
            continue
        text = read(path)
        for token in BANNED:
            if token.lower() in text.lower():
                hits.append("%s: %s" % (os.path.basename(path), token))
    check("no 3D / kids / one-shot strings in active code", hits == [],
          ", ".join(hits[:6]))

    ref_root = ROOT
    referenced = set()
    for pattern in ("*.md", "scripts/*.py", ".opencode/command/*.md",
                    "requirements.txt", ".gitignore"):
        for path in glob.glob(os.path.join(ref_root, pattern)):
            referenced.add(read(path))
    blob = "\n".join(referenced)
    orphans = []
    for base, dirs, files in os.walk(os.path.join(ROOT, "scripts")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if name.endswith(".pyc"):
                continue
            others = [p for p in glob.glob(os.path.join(ROOT, "scripts", "*.py"))
                      if os.path.basename(p) != name]
            body = "\n".join(read(p) for p in others)
            if name not in body and name not in blob.replace(name, "", 1):
                if name not in ("verify_pipeline.py",):
                    orphans.append(name)
    check("every script is referenced", orphans == [], ", ".join(orphans))

    loose_pyc = [p for p in glob.glob(os.path.join(ROOT, "**", "*.pyc"),
                                      recursive=True)
                 if "__pycache__" not in p]
    check("no loose .pyc files", loose_pyc == [], ", ".join(loose_pyc[:3]))

    ignore_lines = read(os.path.join(ROOT, ".gitignore")).splitlines() \
        if exists(".gitignore") else []
    check(".env is in .gitignore",
          any(line.strip() == ".env" for line in ignore_lines))


# ---------------------------------------------------------------------------
# C. story schema
# ---------------------------------------------------------------------------
def verify_story():
    section("C. STORY_PROMPT.md schema")
    if not exists("STORY_PROMPT.md"):
        skip("story schema", "STORY_PROMPT.md missing")
        return
    text = read(STORY)
    if "MODE: FIVE_PART" not in text:
        skip("story schema", "MODE: FIVE_PART not written yet")
        return

    check("MODE is FIVE_PART", True)
    if not exists("scripts/story_schema.py"):
        skip("story schema details", "story_schema.py not built yet")
        return
    mod = load_module("story_schema")
    if mod is None:
        return
    try:
        story = mod.parse_story(STORY)
    except Exception as exc:  # noqa: BLE001
        check("story parses", False, str(exc))
        return

    check("story parses", True)
    check("exactly 5 BAHAGI", len(story.parts) == 5, "%d" % len(story.parts))
    check("cast has 2-5 recurring characters",
          2 <= len(story.cast) <= 5, "%d" % len(story.cast))
    bida = [c for c in story.cast if c.bida]
    check("exactly one BIDA", len(bida) == 1, "%d" % len(bida))
    voice_ids = [(c.voice or {}).get("voice_id") for c in story.cast]
    check("every character has a voice_id", all(voice_ids),
          "%d blank" % sum(1 for v in voice_ids if not v))
    check("all character voices are unique",
          len(set(voice_ids)) == len(voice_ids), "%d unique" % len(set(voice_ids)))
    if len(bida) == 1:
        check("non-BIDA characters do not reuse the BIDA voice",
              all((c.voice or {}).get("voice_id")
                  != (bida[0].voice or {}).get("voice_id")
                  for c in story.cast if not c.bida))
    check("ELEVENLABS_PLAN is paid", story.elevenlabs_plan == "paid",
          story.elevenlabs_plan)
    check("hook is one short line",
          bool(story.hook) and len(story.hook.split()) <= 15,
          "%d words" % len(story.hook.split()))
    check("title present", bool(story.title.strip()))
    check("VOICE_ENGINE is declared", story.voice_engine == "elevenlabs",
          story.voice_engine)
    check("captions are on by default", story.captions == "on",
          story.captions)
    check("free-plan attribution declared", story.elevenlabs_plan in
          ("free", "paid"), story.elevenlabs_plan)
    story_format = int(getattr(story, "story_format", 1) or 1)
    check("STORY_FORMAT is 1 or 2", story_format in (1, 2),
          str(story_format))
    check("END_CARD is minimal/full/off",
          getattr(story, "end_card", "") in mod.END_CARDS,
          str(getattr(story, "end_card", "")))
    check("format 2 validator helpers available",
          hasattr(mod, "cta_hits") and hasattr(mod, "caption_problems"))

    for i, part in enumerate(story.parts, start=1):
        words = part.spoken_words()
        if story_format >= 2:
            check("part %d word count 240-290" % i, 240 <= words <= 290,
                  "%d" % words)
        else:
            check("part %d word count 220-320" % i, 220 <= words <= 320,
                  "%d" % words)
    if story_format >= 2:
        check("five-part arc has all 5 parts",
              all(part.lines for part in story.parts),
              "empty: %s" % ", ".join(str(p.number) for p in story.parts
                                      if not p.lines))
        for i, part in enumerate(story.parts[:4], start=1):
            hits = mod.cta_hits(part.lines[-3:])
            check("part %d last 3 lines have no CTA" % i, hits == [],
                  ", ".join(hits))
        if len(story.parts) == 5 and story.parts[4].lines:
            last = story.parts[4].lines[-1].text.strip()
            check("part 5 last spoken line ends with a question",
                  last.endswith("?"), last[-60:])
    else:
        for i, part in enumerate(story.parts[:4], start=1):
            check("part %d ends with 'Abangan ang Part' CTA" % i,
                  "abangan ang part" in part.text.lower())
            check("part %d CTA names part %d" % (i, i + 1),
                  re.search(r"abangan ang part\s*%d" % (i + 1),
                            part.text.lower()) is not None)
        if len(story.parts) == 5:
            check("part 5 has closing comment CTA",
                  "i-comment kung ano ang gagawin mo"
                  in story.parts[4].text.lower())
    for i, part in enumerate(story.parts[1:], start=2):
        check("part %d opens with a recap" % i,
              "noong nakaraan" in part.text.lower()[:400])

    names = {c.name for c in story.cast}
    unknown = sorted({line.speaker for part in story.parts
                      for line in part.lines
                      if line.speaker not in names and line.speaker != "NARRATOR"})
    check("every speaker is in TAUHAN", unknown == [], ", ".join(unknown))

    check("design v2 hair styles available",
          all(style in mod.HAIR_STYLES for style in
              ("bob_sidebangs", "parted_crop", "pigtails")))
    check("design v2 accessory tags available",
          all(tag in mod.ACCESSORIES for tag in
              ("badge_card", "polo_collar", "eyebags_tired", "pocket_seam")))
    check("ring_pendant and cap accessories available",
          all(tag in mod.ACCESSORIES for tag in ("ring_pendant", "cap")))
    check("new candy props available",
          all(kind in mod.PROP_KINDS for kind in
              ("candy_tin", "candy", "small_box")))
    check("pawnshop venue available", "pawnshop" in mod.VENUE_CATALOG)
    check("wedding and church accessories available",
          all(tag in mod.ACCESSORIES for tag in
              ("clerical_collar", "suit_tie", "wedding_dress",
               "bridal_veil")))
    check("hands_clasped pose available",
          "hands_clasped" in mod.HAND_POSES)
    check("bouquet prop kind available", "bouquet" in mod.PROP_KINDS)
    check("church and parish venues available",
          all(base in mod.VENUE_CATALOG for base in
              ("simbahan", "parish_office")))
    check("cast generator defaults new casts to design_version 2",
          mod.cast_locked(story).get("design_version") == 2)
    check("CTA detector accepts normal romance dialogue",
          mod.cta_hits(["I like you", "follow your heart"]) == [],
          ", ".join(mod.cta_hits(["I like you", "follow your heart"])))
    check("CTA detector rejects follow/part phrases",
          all(hit in mod.cta_hits([line]) for line, hit in
              (("I-follow para sa Part 2", "i-follow"),
               ("Abangan ang Part 2", "abangan"),
               ("susunod na part", "susunod na part"),
               ("comment kung gusto mo", "comment kung"))))
    look_cases = (
        ("badge_card requires lanyard",
         {"hair_style": "bob_sidebangs", "scale": 1.0,
          "accessories": ["badge_card"]}, True),
        ("badge_card with lanyard",
         {"hair_style": "bob_sidebangs", "scale": 1.0,
          "accessories": ["badge_card", "lanyard"]}, False),
        ("pigtails reject adult scale",
         {"hair_style": "pigtails", "scale": 1.0, "accessories": []}, True),
        ("pigtails allow child scale",
         {"hair_style": "pigtails", "scale": 0.72, "accessories": []}, False),
        ("unknown accessory tag",
         {"hair_style": "bob", "scale": 1.0,
          "accessories": ["laser_eyes"]}, True),
        ("unknown hair style",
         {"hair_style": "mullet", "scale": 1.0, "accessories": []}, True),
        ("valid v2 male office look",
         {"hair_style": "parted_crop", "scale": 1.0,
          "accessories": ["polo_collar", "pocket_seam"]}, False),
    )
    for label, look, should_fail in look_cases:
        problems = mod.validate_look(look, "test")
        check("look validator: %s" % label,
              bool(problems) == should_fail, "; ".join(problems))


# ---------------------------------------------------------------------------
# D. TTS
# ---------------------------------------------------------------------------
def verify_tts():
    section("D. Voice engines")
    mods = ["scripts/voice_lines.py", "scripts/align.py",
            "scripts/tts_tagalog.py"]
    if not present_or_skip("voice modules", mods):
        return
    vl = load_module("voice_lines")
    if vl is None:
        return
    try:
        import numpy  # noqa: F401
        check("numpy importable", True)
    except Exception as exc:  # noqa: BLE001
        check("numpy importable", False, str(exc))
    try:
        import edge_tts  # noqa: F401
        check("edge-tts importable (fallback)", True)
    except Exception as exc:  # noqa: BLE001
        check("edge-tts importable (fallback)", False, str(exc))
    try:
        import faster_whisper  # noqa: F401
        check("faster-whisper aligner importable", True)
    except Exception as exc:  # noqa: BLE001
        check("faster-whisper aligner importable", False, str(exc))

    check("edge fallback capped at 6 percent", vl.EDGE_MAX_RATE == 6,
          str(vl.EDGE_MAX_RATE))
    src = read(os.path.join(SCRIPTS, "voice_lines.py"))
    check("line manifest written", "lines.json" in src or "manifest" in src)
    check("missing lines are reported by id", "missing" in src.lower())
    check("no pitch shifting in voice engine", 'get("pitch")' not in src)
    check("pause fitting before script trims", "capacity" in src)
    check("per-line audio chain", "highpass=f=70" in src
          and "acompressor" in src)
    check("free-plan attribution caption", "Voice: ElevenLabs" in src)
    check("recorded script export", "export_script" in src)
    check("duration window 110-125 s", "110" in src and "125" in src)
    check("first-person narration tags", "narration_tags" in src)
    check("caption words carry line ids", '"line_id": item["line_id"]' in src)
    check("filename safety guard", "unsafe_filename_chars" in src)
    check("safe voice_text override", "voice_text" in src)
    check("manifest saves by line id", "save_as" in src)

    align_src = read(os.path.join(SCRIPTS, "align.py"))
    check("aligner falls back safely", "fallback" in align_src)
    check("aligner uses CPU int8", "compute_type=\"int8\"" in align_src)


# ---------------------------------------------------------------------------
# E. renderer
# ---------------------------------------------------------------------------
def verify_renderer():
    section("E. 2D renderer")
    mods = ["scripts/render_2d.py", "scripts/characters.py",
            "scripts/backgrounds.py", "scripts/effects.py", "scripts/camera.py"]
    if not present_or_skip("renderer modules", mods):
        return
    r = load_module("render_2d")
    if r is not None:
        check("frame is 1080x1920", (getattr(r, "WIDTH", 0),
                                     getattr(r, "HEIGHT", 0)) == (WIDTH, HEIGHT),
              "%sx%s" % (getattr(r, "WIDTH", "?"), getattr(r, "HEIGHT", "?")))
        check("30 fps", getattr(r, "FPS", 0) == FPS, "%s" % getattr(r, "FPS", "?"))
        src = read(os.path.join(SCRIPTS, "render_2d.py"))
        check("frames piped to ffmpeg stdin", "stdin" in src)
        check("libx264 veryfast crf 20",
              all(t in src for t in ("libx264", "veryfast", "20")))
        check("yuv420p output", "yuv420p" in src)
        check("no PNG sequence written", "imwrite" not in src and ".png" not in src)
        check("static layers cached per shot", "cache" in src.lower())
        check("renderer injects cast design_version into looks",
              "design_version" in src and "cast_doc.get" in src)

    c = load_module("characters")
    if c is not None:
        shots = getattr(c, "EXPRESSIONS", {})
        wanted = {"neutral", "nervous", "shocked", "smug", "angry", "sad",
                  "crying", "happy", "suspicious", "tired", "embarrassed"}
        check("11 expression presets", wanted.issubset(set(shots)),
              "missing %s" % sorted(wanted - set(shots)))
        check("skin tones defined", len(getattr(c, "SKIN_TONES", {})) >= 3)
        check("at least 8 hairstyle templates",
              len(getattr(c, "HAIR_STYLES", ())) >= 8,
              "%d" % len(getattr(c, "HAIR_STYLES", ())))
        check("new v2 hairstyles are drawable",
              all(style in getattr(c, "HAIR_STYLES", ()) for style in
                  ("bob_sidebangs", "parted_crop", "pigtails")))
        c_src = read(os.path.join(SCRIPTS, "characters.py"))
        check("v2 body accessories are drawable",
              all(tag in c_src for tag in
                  ("badge_card", "polo_collar", "eyebags_tired",
                   "pocket_seam")))
        check("wedding/church accessories are drawable",
              all(tag in c_src for tag in
                  ("clerical_collar", "suit_tie", "wedding_dress",
                   "bridal_veil")))
        check("clasped hands are drawable", "hands_clasped" in c_src)
        check("veil uses alpha compositing", "_veil_back" in c_src
              and "alpha_composite" in c_src)
        priest_look = {"skin": "#E8C9A0", "hair_style": "parted_crop",
                       "hair_color": "#C9C4CC", "shirt": "#1F2026",
                       "accessories": ["clerical_collar"], "scale": 1.0,
                       "edad": 48, "kasarian": "lalaki",
                       "design_version": 2}
        small, _head, small_meta = c.draw(priest_look, "neutral", head_px=62)
        pixels = small.load()
        head_y = small_meta["head_center"][1]
        white_rows = []
        for y in range(max(0, int(head_y + 0.30 * 62)), small.height):
            for x in range(small.width):
                r, g, b, a = pixels[x, y]
                if a > 200 and r > 235 and g > 230 and b > 220:
                    white_rows.append(y)
                    break
        collar_px = (max(white_rows) - min(white_rows) + 1
                     if white_rows else 0)
        check("25% clerical collar white mark >= 3 px tall",
              collar_px >= 3, "%d px" % collar_px)
        check("v2 sleeve/mitten shadow is gated",
              "shade(fill, 0.24)" in c_src)
        check("bouquet prop is drawable",
              "bouquet" in read(os.path.join(SCRIPTS, "backgrounds.py")))
        check("wedding preview sheet generator",
              "wedding_cast_sheet" in read(os.path.join(SCRIPTS,
                                                        "preview_cast.py")))
        check("eye styles include ring and half_lidded",
              {"ring", "half_lidded"}.issubset(
                  set(getattr(c, "EYE_STYLES", ()))))
        check("mouth styles include squiggle and open_talk",
              {"squiggle", "open_talk"}.issubset(
                  set(getattr(c, "MOUTH_STYLES", ()))))
        csrc = read(os.path.join(SCRIPTS, "characters.py"))
        check("eyebrows drawn separately", "_brows" in csrc)
        check("three talking mouth levels", "level" in csrc
              and "_open_mouth" in csrc)

    b = load_module("backgrounds")
    if b is not None:
        layouts = set(getattr(b, "LAYOUTS", ()))
        need = {"interior_wall", "interior_window", "storefront", "street",
                "outdoor_open", "vehicle_interior", "dark_room"}
        check("7 base venue layouts", need.issubset(layouts),
              "missing %s" % sorted(need - layouts))
        check("4 mood tints", set(getattr(b, "MOODS", ())) >=
              {"day", "hapon", "gabi", "tension"})

    e = load_module("effects")
    if e is not None:
        kinds = set(getattr(e, "EFFECT_TYPES", ()))
        need = {"sweat_drop", "tears", "blush", "anger_vein", "exclaim",
                "question", "sparkle", "prop_glow", "label", "vignette",
                "shake"}
        check("drama effect set", need.issubset(kinds),
              "missing %s" % sorted(need - kinds))
        check("effects pop with overshoot", "overshoot" in
              read(os.path.join(SCRIPTS, "effects.py")).lower())

    cam = load_module("camera")
    if cam is not None:
        need_shots = {"CU", "ECU", "TWO_SHOT", "LINEUP", "WIDE"}
        need_moves = {"hold", "slow_push_in", "snap_zoom", "pan_lineup",
                      "tilt_down"}
        new_shots = {"MED", "DUTCH", "POV", "OTS"}
        check("5 shot types", need_shots.issubset(set(getattr(cam, "SHOTS", ()))),
              "missing %s" % sorted(need_shots - set(getattr(cam, "SHOTS", ()))))
        check("4 new shot types", new_shots.issubset(
            set(getattr(cam, "SHOTS", ()))),
            "missing %s" % sorted(new_shots - set(getattr(cam, "SHOTS", ()))))
        check("5 camera moves", need_moves.issubset(set(getattr(cam, "MOVES", ()))),
              "missing %s" % sorted(need_moves - set(getattr(cam, "MOVES", ()))))
        check("smoothstep easing", "smoothstep" in
              read(os.path.join(SCRIPTS, "camera.py")).lower())
        check("layer parallax exposed", "parallax" in
              read(os.path.join(SCRIPTS, "camera.py")).lower())

    schema_mod = load_module("story_schema")
    if schema_mod is not None:
        check("LOW aliases to CU without crashing",
              schema_mod.resolve_shot("LOW")[0] == "CU")
        check("HIGH aliases to a wide shot without crashing",
              schema_mod.resolve_shot("HIGH")[0] in ("ESTABLISH", "WIDE"))
        check("unknown shot token suggests nearest",
              schema_mod.nearest_token("MEDX", schema_mod.SHOTS) in
              schema_mod.SHOTS)
        check("day and gabi venue catalog",
              len(schema_mod.catalog_venue_ids()) >= 34,
              "%d ids" % len(schema_mod.catalog_venue_ids()))
        specs = [schema_mod.derive_venue(v) for v in
                 ("sala_gabi", "karinderya_day", "ph_street_gabi")]
        check("new venues are built three-layer specs",
              all(s.get("built") and s.get("palette") and
                  len(s.get("elements") or []) >= 6 for s in specs))
        resolved, warning = schema_mod.resolve_venue_id("spaceship_gabi")
        check("unknown venue warns and falls back",
              bool(warning) and resolved != "spaceship_gabi",
              "%s -> %s" % ("spaceship_gabi", resolved))
        legacy = schema_mod.derive_venue("tindahan")
        check("legacy venue ids keep the old builder",
              not legacy.get("built"))
        church_specs = [schema_mod.derive_venue(v) for v in
                        ("simbahan_day", "simbahan_gabi",
                         "parish_office_day", "parish_office_gabi")]
        check("church and parish venues are built three-layer specs",
              all(s.get("built") and s.get("palette") and
                  len(s.get("elements") or []) >= 6 for s in church_specs))
        outdoor = ("park_gabi", "barangay_court_day", "city_street_gabi",
                   "ph_street_day", "airport_curb_gabi")
        pendant = [vid for vid in outdoor
                   if any(e["kind"] == "lamp"
                          for e in schema_mod.derive_venue(vid)["elements"])]
        check("outdoor venues use street lamps, not pendant lamps",
              pendant == [], ", ".join(pendant))
        check("new church venue element kinds exist",
              all(kind in read(os.path.join(SCRIPTS, "backgrounds.py"))
                  for kind in ("arch_window", "cross", "altar",
                               "aisle_runner", "pew", "framed_cross")))

    r = load_module("render_2d")
    if r is not None:
        solid = Image.new("RGB", (360, 640), (255, 0, 0))
        tilted = r.dutch_cover(solid, 12)
        corners = [tilted.getpixel(p) for p in
                   ((0, 0), (359, 0), (0, 639), (359, 639))]
        check("DUTCH leaves no empty corners",
              all(c == (255, 0, 0) for c in corners), str(corners[:2]))
        if schema_mod is not None:
            story = types.SimpleNamespace(title="QC", hook="", parts=[])
            jessa = {"skin": "#E8C9A0", "hair_style": "bob_sidebangs",
                     "hair_color": "#1E1424", "shirt": "#1E7E85",
                     "accessories": ["eyebags_tired"], "scale": 1.0,
                     "edad": 26, "kasarian": "babae", "design_version": 2}
            venue = schema_mod.derive_venue("sala_gabi")
            beat = {"beat": 1, "line_id": "p1_l01", "speaker": "Jessa",
                    "text": "Test.", "venue": "sala_gabi", "mood": "tension",
                    "shot": "DUTCH", "subject": ["Jessa"],
                    "background_chars": [], "expressions": {"Jessa": "shocked"},
                    "camera": {"move": "slow_push_in", "from": 1.0, "to": 1.06},
                    "effects": [], "prop": None}
            plan = {"part": 1, "beats": [beat]}
            timing = {"duration": 4.0, "words": [], "lines": [
                {"line_id": "p1_l01", "speaker": "Jessa", "text": "Test.",
                 "start": 0.0, "end": 3.6}]}
            renderer = r.Renderer(story, 1, plan, timing,
                                  {"Jessa": jessa}, {"sala_gabi": venue})
            frame = renderer.render_frame(1.8, 54, r.Sprites())
            boxes = renderer.captioner._boxes
            safe = (not renderer.captioner.report()
                    and all(0 <= b["box"][0] and b["box"][2] <= r.WIDTH
                            and 0 <= b["box"][1] and b["box"][3] <= r.HEIGHT
                            for b in boxes))
            check("DUTCH renders, text stays upright and in safe area",
                  frame.size == (r.WIDTH, r.HEIGHT) and safe
                  and bool(renderer.qc.get("dutch")),
                  "%d text box(es)" % len(boxes))

    schema_src = read(os.path.join(SCRIPTS, "story_schema.py"))
    check("establishing shot type", '"ESTABLISH"' in schema_src)
    check("new lighting moods",
          all(m in schema_src for m in ("blackout", "red", "pov_lamp",
                                        "flashback")))
    check("hand and pose vocabulary",
          all(t in schema_src for t in ("hold_front", "on_table", "tied")))
    check("END_CARD modes defined",
          'END_CARDS = ("minimal", "full", "off")' in schema_src)
    check("STORY_FORMAT defaults to legacy 1",
          "STORY_FORMAT_DEFAULT = 1" in schema_src)

    rsrc = read(os.path.join(SCRIPTS, "render_2d.py"))
    check("acting layer: breathing", "breath" in rsrc.lower())
    check("acting layer: randomized blinks", "blink_at" in rsrc)
    check("acting layer: head tilt", "tilt" in rsrc.lower())
    check("listener gaze toward speaker", "speaker_x" in rsrc)
    check("shock squash and stretch", "shock" in rsrc.lower())
    check("per-shot supersampled layers", "SCENE_SCALE" in read(
        os.path.join(SCRIPTS, "story_schema.py")))
    check("venue transition", "venue_changed" in rsrc)
    check("prop attaches to a hand anchor", "prop_anchor" in rsrc)
    check("prop ECU uses a torso only", "torso_only" in rsrc)
    check("per-frame box QC", "_check_boxes" in rsrc)

    cap = load_module("captions")
    if cap is not None:
        check("captions drawn into the frame", hasattr(cap, "Captioner"))
        csrc = read(os.path.join(SCRIPTS, "captions.py"))
        check("safe area 90/150/360", all(t in csrc for t in
              ("SAFE_L", "SAFE_R_LOWER", "SAFE_B")))
        check("yellow current word", "YELLOW" in csrc)
        check("end card buttons", "LIKE" in csrc and "FOLLOW" in csrc
              and "COMMENT" in csrc)
        check("minimal end card has a pill and no buttons",
              "Katapusan" in csrc and "end_pill" in csrc)
        check("end card is story-format aware",
              "story_format" in csrc and "self.end_card" in csrc)
        check("scene labels and title bar", "scene_label" in csrc
              and "title_bar" in csrc)
        check("caption chunks never cross a line", "line_id" in csrc)
        check("narration caption style", "font_regular" in csrc)

    qsrc = read(os.path.join(SCRIPTS, "qc.py"))
    check("QC self-test present", "self_test" in qsrc)
    check("QC dead-air check present", "dead_air" in qsrc)
    check("QC text overlap and crop checks",
          "text_overlap" in qsrc and "text_cropped" in qsrc)

    clip = os.path.join(OUTPUT, "_test", "test_style.mp4")
    if not os.path.isfile(clip):
        skip("style test clip", "not rendered yet")
    else:
        info = ffprobe(clip)
        v = stream(info, "video")
        dur = float(info.get("format", {}).get("duration") or 0)
        check("style clip 1080x1920", (v.get("width"), v.get("height")) ==
              (WIDTH, HEIGHT), "%sx%s" % (v.get("width"), v.get("height")))
        check("style clip 30 fps", abs(fps_of(v) - FPS) < 0.5, "%.2f" % fps_of(v))
        check("style clip ~10 s", 8.0 <= dur <= 12.0, "%.1f" % dur)


# ---------------------------------------------------------------------------
# F. delivered parts
# ---------------------------------------------------------------------------
def verify_outputs():
    section("F. Delivered parts")
    dirs = story_dirs()
    if not dirs:
        skip("story outputs", "nothing rendered yet")
        return
    schema_mod = load_module("story_schema")
    for slug in dirs:
        base = os.path.join(OUTPUT, slug)
        fmt = 1
        story_path = os.path.join(base, "story.md")
        if os.path.isfile(story_path) and schema_mod is not None:
            try:
                fmt = int(getattr(schema_mod.parse_story(story_path),
                                  "story_format", 1) or 1)
            except Exception:  # noqa: BLE001 - keep legacy checks on a bad file
                fmt = 1
        plans = sorted(glob.glob(os.path.join(base, "plans",
                                              "%s-p[1-5].json" % slug)))
        if len(plans) == 5:
            check("%s: 5 plans" % slug, True)
        else:
            skip("%s: 5 plans" % slug, "%d of 5 planned" % len(plans))
        if plans:
            check("%s: cast.json exists" % slug,
                  os.path.isfile(os.path.join(base, "plans", "cast.json")))
            check("%s: venues.json exists" % slug,
                  os.path.isfile(os.path.join(base, "plans", "venues.json")))
            cast_path = os.path.join(base, "plans", "cast.json")
            if os.path.isfile(cast_path):
                cast = json.loads(read(cast_path))
                bida = cast.get("bida")
                b_chars = cast.get("characters") or {}
                nv = (cast.get("narrator_voice") or {}).get("voice_id")
                bv = ((b_chars.get(bida) or {}).get("voice") or {}).get(
                    "voice_id")
                check("%s: narrator voice equals BIDA voice" % slug,
                      bool(nv) and nv == bv, "%s vs %s" % (nv, bv))
                version = cast.get("design_version")
                check("%s: cast.json has design_version" % slug,
                      version in (1, 2), str(version))
                if slug == "ang-lihim-ni-jessa":
                    check("%s: legacy story uses design_version 1" % slug,
                          version == 1, str(version))
                if schema_mod is not None:
                    bad_style, bad_acc, bad_badge, bad_pig = [], [], [], []
                    look_problems = []
                    for name, entry in b_chars.items():
                        look = entry.get("look") or {}
                        style = look.get("hair_style")
                        accs = list(look.get("accessories") or ())
                        if style and style not in schema_mod.HAIR_STYLES:
                            bad_style.append("%s:%s" % (name, style))
                        unknown = [a for a in accs
                                   if a not in schema_mod.ACCESSORIES]
                        if unknown:
                            bad_acc.append("%s:%s" % (name, ",".join(unknown)))
                        if "badge_card" in accs and "lanyard" not in accs:
                            bad_badge.append(name)
                        try:
                            scale = float(look.get("scale") or 1.0)
                        except (TypeError, ValueError):
                            scale = 1.0
                        if style == "pigtails" and scale >= 0.85:
                            bad_pig.append("%s:%.2f" % (name, scale))
                        look_problems.extend(
                            schema_mod.validate_look(look, name))
                    check("%s: hairstyles are valid" % slug,
                          bad_style == [], ", ".join(bad_style))
                    check("%s: accessory tags are valid" % slug,
                          bad_acc == [], ", ".join(bad_acc))
                    check("%s: badge_card requires lanyard" % slug,
                          bad_badge == [], ", ".join(bad_badge))
                    check("%s: pigtails only on scale < 0.85" % slug,
                          bad_pig == [], ", ".join(bad_pig))
                    check("%s: cast looks pass validation" % slug,
                          look_problems == [],
                          "; ".join(look_problems[:4]))
            cast_snaps = []
            for p in plans:
                data = json.loads(read(p))
                cast_snaps.append(hashlib.sha256(json.dumps(
                    data.get("cast"), sort_keys=True).encode()).hexdigest())
            check("%s: cast identical across all plans" % slug,
                  len(set(cast_snaps)) == 1)

        for n in range(1, 6):
            manifest_path = os.path.join(base, "_tmp", "voice",
                                         "%s-p%d-lines.json" % (slug, n))
            if os.path.isfile(manifest_path):
                manifest = json.loads(read(manifest_path))
                unsafe = manifest.get("unsafe_lines") or []
                bad_save = [line.get("line_id")
                            for line in manifest.get("lines", [])
                            if line.get("save_as")
                            != "%s.mp3" % line.get("line_id")]
                check("%s-p%d manifest is filename-safe" % (slug, n),
                      not unsafe and not bad_save,
                      "unsafe=%s save_as=%s" % (unsafe, bad_save))
            else:
                skip("%s-p%d manifest filename safety" % (slug, n),
                     "manifest not present")
            video = os.path.join(base, "videos", "%s-p%d.mp4" % (slug, n))
            if not os.path.isfile(video):
                skip("%s-p%d" % (slug, n), "not rendered yet")
                continue
            info = ffprobe(video)
            v, a = stream(info, "video"), stream(info, "audio")
            dur = float(info.get("format", {}).get("duration") or 0)
            check("%s-p%d is 1080x1920" % (slug, n),
                  (v.get("width"), v.get("height")) == (WIDTH, HEIGHT),
                  "%sx%s" % (v.get("width"), v.get("height")))
            check("%s-p%d is 30 fps" % (slug, n),
                  abs(fps_of(v) - FPS) < 0.5, "%.2f" % fps_of(v))
            check("%s-p%d has audio" % (slug, n), bool(a))
            check("%s-p%d is 110-125 s" % (slug, n),
                  MIN_SECONDS <= dur <= MAX_SECONDS, "%.1f" % dur)

            plan = os.path.join(base, "plans", "%s-p%d.json" % (slug, n))
            if os.path.isfile(plan):
                beats = json.loads(read(plan)).get("beats", [])
                text = " ".join(b.get("text", "").lower() for b in beats)
                if fmt >= 2:
                    if n < 5:
                        hits = (schema_mod.cta_hits(
                            [b.get("text", "") for b in beats[-3:]])
                            if schema_mod is not None else [])
                        check("%s-p%d last 3 lines have no CTA" % (slug, n),
                              hits == [], ", ".join(hits))
                    else:
                        last = (beats[-1].get("text", "") if beats else "").strip()
                        check("%s-p5 ends with a question" % slug,
                              last.endswith("?"), last[-60:])
                elif n < 5:
                    check("%s-p%d carries the Abangan CTA" % (slug, n),
                          "abangan ang part" in text)
                else:
                    check("%s-p5 carries the comment CTA" % slug,
                          "i-comment kung ano ang gagawin mo" in text)

            log = os.path.join(base, "logs", "render-p%d.json" % n)
            if os.path.isfile(log):
                rec = json.loads(read(log))
                check("%s-p%d render under %.0f s" % (slug, n, MAX_RENDER_SECONDS),
                      float(rec.get("seconds", 1e9)) <= MAX_RENDER_SECONDS,
                      "%.0f s" % float(rec.get("seconds", 0)))
                check("%s-p%d peak RSS under %.0f MB" % (slug, n, MAX_PEAK_MB),
                      float(rec.get("peak_mb", 1e9)) <= MAX_PEAK_MB,
                      "%.0f MB" % float(rec.get("peak_mb", 0)))
            else:
                skip("%s-p%d render log" % (slug, n), "log missing")

            qc_path = os.path.join(base, "logs", "%s-p%d-qc.json" % (slug, n))
            contact = os.path.join(base, "logs", "%s-p%d-contact.jpg" % (slug, n))
            if os.path.isfile(qc_path):
                qc = json.loads(read(qc_path))
                check("%s-p%d QC all checks pass" % (slug, n),
                      int(qc.get("failed", 1)) == 0,
                      "%s failed" % qc.get("failed"))
                check("%s-p%d contact sheet exists" % (slug, n),
                      os.path.isfile(contact))
                engine = qc.get("engine") or "?"
                check("%s-p%d reports a voice engine" % (slug, n),
                      engine in ("elevenlabs", "recorded", "edge"), engine)
                self_cases = qc.get("self_test") or []
                check("%s-p%d QC self-test passed" % (slug, n),
                      bool(self_cases) and all(c.get("pass")
                                               for c in self_cases),
                      "%d case(s)" % len(self_cases))
            else:
                skip("%s-p%d QC" % (slug, n), "not run yet")

            caption_path = os.path.join(base, "captions",
                                        "%s-p%d.txt" % (slug, n))
            if not os.path.isfile(caption_path):
                check("%s-p%d has a caption file" % (slug, n), False)
            else:
                check("%s-p%d has a caption file" % (slug, n), True)
                sec = caption_sections(caption_path)
                check("%s-p%d caption sections complete" % (slug, n),
                      all(sec[key] for key in
                          ("caption", "hashtags", "youtube", "checklist")))
                tags = re.findall(r"#[A-Za-z0-9_]+", sec["hashtags"])
                check("%s-p%d caption has at most 5 hashtags" % (slug, n),
                      0 < len(tags) <= 5, "%d" % len(tags))
                check("%s-p%d caption includes Part %d/5" % (slug, n, n),
                      ("part %d/5" % n) in sec["caption"].lower())
                if fmt >= 2:
                    cap_problems = (schema_mod.caption_problems(
                        read(caption_path), n, fmt)
                        if schema_mod is not None else [])
                    check("%s-p%d caption follows format 2 rules"
                          % (slug, n), not cap_problems,
                          "; ".join(cap_problems))
                elif n < 5:
                    check("%s-p%d caption mentions Part %d" % (slug, n, n + 1),
                          re.search(r"\bpart\s+%d\b" % (n + 1),
                                    sec["caption"].lower()) is not None)
                else:
                    check("%s-p5 caption has the comment CTA" % slug,
                          "i-comment kung ano ang gagawin mo"
                          in sec["caption"].lower())
                youtube = " ".join(sec["youtube"].split())
                check("%s-p%d YouTube title under 70 characters" % (slug, n),
                      0 < len(youtube) < 70, "%d chars" % len(youtube))

        rendered = glob.glob(os.path.join(base, "videos", "%s-p*.mp4" % slug))
        tmp = os.path.join(base, "_tmp")
        if rendered:
            leftover = []
            if os.path.isdir(tmp):
                leftover = [os.path.join(d, f) for d, _s, fs in os.walk(tmp)
                            for f in fs]
            check("%s: no _tmp leftovers" % slug, leftover == [],
                  "%d file(s) still in _tmp" % len(leftover))


# ---------------------------------------------------------------------------
# G. isolation and cleanup
# ---------------------------------------------------------------------------
def verify_isolation():
    section("G. Isolation and cleanup")
    dirs = story_dirs()
    top = []
    if os.path.isdir(OUTPUT):
        top = [n for n in os.listdir(OUTPUT)
               if os.path.isfile(os.path.join(OUTPUT, n))
               and n not in (".gitkeep",)]
    check("output/ has no loose files at top level", top == [], ", ".join(top))
    check("output/ holds only story folders and _test",
          all(os.path.isdir(os.path.join(OUTPUT, n)) for n in
              os.listdir(OUTPUT) if not n.startswith(".")))

    if len(dirs) >= 2:
        sigs = {}
        for slug in dirs:
            cast = os.path.join(OUTPUT, slug, "plans", "cast.json")
            venues = os.path.join(OUTPUT, slug, "plans", "venues.json")
            if os.path.isfile(cast) and os.path.isfile(venues):
                sigs[slug] = hashlib.sha256(
                    (read(cast) + read(venues)).encode()).hexdigest()
        check("two stories have different casts/venues",
              len(set(sigs.values())) == len(sigs) and len(sigs) >= 2,
              "%d story signature(s)" % len(set(sigs.values())))
    else:
        skip("two-story isolation", "%d story folder(s) so far" % len(dirs))

    mod = load_module("output_cleanup") if exists("scripts/output_cleanup.py") else None
    if mod is not None:
        check("output_cleanup exposes mux", hasattr(mod, "mux_part"))
        check("output_cleanup sweeps _tmp", "clean_tmp" in dir(mod))


# ---------------------------------------------------------------------------
# H. per-story state
# ---------------------------------------------------------------------------
def verify_story_state():
    section("H. Per-story state")
    dirs = story_dirs()
    if not dirs:
        skip("per-story state", "no story folders yet")
        return

    for slug in dirs:
        base = os.path.join(OUTPUT, slug)
        story_md = os.path.join(base, "story.md")
        state_path = os.path.join(base, "story_state.json")
        check("%s: story.md saved in its folder" % slug,
              os.path.isfile(story_md))
        if not os.path.isfile(state_path):
            check("%s: story_state.json exists" % slug, False)
            continue
        check("%s: story_state.json exists" % slug, True)
        try:
            state = json.loads(read(state_path))
        except (ValueError, OSError) as exc:
            check("%s: story_state.json parses" % slug, False, str(exc))
            continue
        check("%s: story_state.json parses" % slug, True)
        check("%s: state slug matches folder" % slug,
              state.get("slug") == slug, str(state.get("slug")))
        check("%s: state title present" % slug,
              bool(str(state.get("title", "")).strip()))
        check("%s: story_file is story.md" % slug,
              state.get("story_file") == "story.md",
              str(state.get("story_file")))
        check("%s: voices_approved is boolean" % slug,
              isinstance(state.get("voices_approved"), bool))
        check("%s: voice_map is an object" % slug,
              isinstance(state.get("voice_map"), dict))
        parts = state.get("parts") or {}
        check("%s: parts 1-5 present" % slug,
              all(str(i) in parts for i in range(1, 6)))
        missing = []
        for i in range(1, 6):
            part = parts.get(str(i)) or {}
            for key in ("planned", "voiced", "rendered", "qc", "duration_s",
                        "caption"):
                if key not in part:
                    missing.append("parts.%d.%s" % (i, key))
        check("%s: part fields complete" % slug, missing == [],
              ", ".join(missing[:6]))
        bad_caption = [i for i in range(1, 6)
                       if not isinstance((parts.get(str(i)) or {}).get("caption"),
                                         bool)]
        check("%s: every part has a boolean caption flag" % slug,
              bad_caption == [], "parts %s" % bad_caption)
        wrong_key = "PAMA" + "TAG"
        check("%s: story.md uses PAMAGAT" % slug,
              os.path.isfile(story_md) and wrong_key not in read(story_md))


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="treat SKIP as failure (final gate)")
    args = ap.parse_args(argv)

    verify_layout()
    verify_hygiene()
    verify_story()
    verify_tts()
    verify_renderer()
    verify_outputs()
    verify_isolation()
    verify_story_state()

    print("\n%d passed, %d failed, %d skipped"
          % (results["pass"], results["fail"], results["skip"]))
    if fails:
        print("FAILURES:")
        for f in fails:
            print("  - %s" % f)
    if results["fail"] or (args.strict and results["skip"]):
        if args.strict and results["skip"]:
            print("STRICT: %d skipped check(s) must be built before release"
                  % results["skip"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
