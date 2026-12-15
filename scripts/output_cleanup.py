"""Mux a rendered part with its finished mix, then clean up.

    python scripts/output_cleanup.py --part 1
    python scripts/output_cleanup.py --part all

In   output/<slug>/_tmp/pN/render.mp4   video only (captions already in-frame)
Out  output/<slug>/videos/<slug>-pN.mp4
     output/<slug>/audio/<slug>-pN.m4a   voice + ducked music + ambience + SFX
     output/<slug>/_tmp/pN/              deleted after a successful mux
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import audio_mix
import story_schema as schema

ROOT = schema.ROOT
RENDER_NAME = "render.mp4"


def log(msg):
    print("[mux] %s" % msg, flush=True)


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ffmpeg not found in PATH")
    return exe


def ffprobe_exe():
    return shutil.which("ffprobe")


def probe(path):
    exe = ffprobe_exe()
    if not exe:
        return {}
    out = subprocess.run(
        [exe, "-v", "error", "-show_streams", "-show_format", "-of", "json",
         path], capture_output=True, text=True)
    try:
        return json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def run_ffmpeg(args, label):
    proc = subprocess.run([ffmpeg_exe(), "-y", "-v", "error"] + args,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr[-3000:], file=sys.stderr)
        raise SystemExit("%s failed" % label)


def mux_part(slug, part, story):
    paths = schema.plan_paths(slug, part)
    tmp = paths["tmp"]
    render = os.path.join(tmp, RENDER_NAME)
    if not os.path.isfile(render):
        raise SystemExit("part %d: missing render (%s)"
                         % (part, os.path.relpath(render, ROOT)))

    os.makedirs(os.path.dirname(paths["audio"]), exist_ok=True)
    os.makedirs(os.path.dirname(paths["video"]), exist_ok=True)

    audio_mix.mix_part(slug, part, story)

    args = ["-i", render, "-i", paths["audio"],
            "-c:v", "copy", "-c:a", "copy",
            "-shortest", "-movflags", "+faststart", paths["video"]]
    run_ffmpeg(args, "mux")

    info = probe(paths["video"])
    v = next((s for s in info.get("streams", [])
              if s.get("codec_type") == "video"), {})
    a = next((s for s in info.get("streams", [])
              if s.get("codec_type") == "audio"), {})
    dur = float(info.get("format", {}).get("duration") or 0.0)
    size_mb = os.path.getsize(paths["video"]) / 1024 / 1024
    log("part %d: %s  %sx%s  %.1f s  %.1f MB  audio=%s"
        % (part, os.path.basename(paths["video"]), v.get("width"),
           v.get("height"), dur, size_mb, bool(a)))

    if not a:
        raise SystemExit("part %d: muxed file has no audio track" % part)
    if dur < 100.0:
        raise SystemExit("part %d: muxed file is only %.1f s" % (part, dur))

    clean_tmp(slug, part)
    return paths["video"]


def clean_tmp(slug, part):
    paths = schema.plan_paths(slug, part)
    tmp = paths["tmp"]
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
        log("part %d: removed _tmp/p%d" % (part, part))
    voice_dir = os.path.dirname(paths["manifest"])
    for leftover in (os.path.join(voice_dir, "p%d" % part),
                     paths["manifest"],
                     os.path.join(voice_dir, "design")):
        if os.path.isdir(leftover):
            shutil.rmtree(leftover, ignore_errors=True)
        elif os.path.isfile(leftover):
            try:
                os.remove(leftover)
            except OSError:
                pass
    if os.path.isdir(voice_dir) and not os.listdir(voice_dir):
        os.rmdir(voice_dir)
    parent = os.path.dirname(tmp)
    if os.path.isdir(parent) and not os.listdir(parent):
        os.rmdir(parent)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="all")
    ap.add_argument("--story", default=schema.STORY_PROMPT)
    args = ap.parse_args(argv)

    story = schema.parse_story(args.story)
    slug = schema.slug_for(story.title)
    if args.part == "all":
        parts = [p.number for p in story.parts]
    else:
        parts = [int(args.part)]

    failed = []
    for part in parts:
        try:
            mux_part(slug, part, story)
        except SystemExit as exc:
            failed.append(part)
            print("PART %d FAILED: %s" % (part, exc), file=sys.stderr)
    if failed:
        log("failed parts: %s" % ", ".join(str(p) for p in failed))
        return 1
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
