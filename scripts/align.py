"""Word timings for generated or recorded voice.

faster-whisper (small, CPU int8) is the local aligner. It runs once per process
and is only used on speech that the pipeline did not synthesise itself (an
ElevenLabs mp3 or a recorded WAV), because the TTS engine's own word boundaries
are not available for those. If the model cannot be loaded or the transcript
disagrees badly with the line, a deterministic silence-aware fallback spreads
the known words over the voiced span instead of shipping empty captions.

    python scripts/align.py --check          # is the aligner usable?
"""

import argparse
import re
import sys
import wave

import numpy as np

ROOT = None
MODEL = None
MODEL_ERROR = None
SAMPLE_RATE = 48000

_WORD = re.compile(r"[\w'-]+", re.UNICODE)


def _clean(word):
    return re.sub(r"^[^\w]+|[^\w]+$", "", word or "", flags=re.UNICODE)


def load_model():
    global MODEL, MODEL_ERROR
    if MODEL is not None or MODEL_ERROR is not None:
        return MODEL
    try:
        from faster_whisper import WhisperModel
        MODEL = WhisperModel("small", device="cpu",
                             compute_type="int8", cpu_threads=4)
    except Exception as exc:  # noqa: BLE001 - aligner is optional
        MODEL_ERROR = "%s: %s" % (type(exc).__name__, exc)
        MODEL = None
    return MODEL


def status():
    model = load_model()
    return MODEL_ERROR if model is None else "ok"


def read_wav(path):
    with wave.open(path, "rb") as fh:
        channels = fh.getnchannels()
        width = fh.getsampwidth()
        rate = fh.getframerate()
        frames = fh.readframes(fh.getnframes())
    if width != 2:
        raise ValueError("align.read_wav expects 16-bit PCM")
    data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def _trimmed_span(samples, rate):
    if len(samples) == 0:
        return 0.0, 0.0
    frame = max(1, rate // 100)
    n = len(samples) // frame
    if n == 0:
        return 0.0, len(samples) / float(rate)
    rms = np.sqrt((samples[:n * frame].reshape(n, frame) ** 2).mean(axis=1))
    peak = float(rms.max()) or 1.0
    voiced = np.where(rms > peak * 0.06)[0]
    if len(voiced) == 0:
        return 0.0, len(samples) / float(rate)
    return voiced[0] * frame / float(rate), (voiced[-1] + 1) * frame / float(rate)


def fallback(samples, rate, text):
    words = [w for w in (_clean(x) for x in text.split()) if w]
    if not words:
        return []
    start, end = _trimmed_span(samples, rate)
    if end <= start:
        end = start + max(0.3, len(samples) / float(rate))
    weights = [max(2, len(re.sub(r"[^\w]", "", w))) for w in words]
    total = float(sum(weights))
    out = []
    cursor = start
    span = end - start
    for word, weight in zip(words, weights):
        dur = span * weight / total
        out.append({"w": word, "s": round(cursor, 3),
                    "e": round(cursor + dur, 3), "fallback": True})
        cursor += dur
    return out


def _match(transcribed, expected):
    """Line up the transcript with the line; reject a bad match."""
    if not transcribed or not expected:
        return False
    got = {_clean(w["w"]).lower() for w in transcribed if _clean(w["w"])}
    want = {_clean(w).lower() for w in expected.split() if _clean(w)}
    if not want:
        return False
    return len(got & want) / float(len(want)) >= 0.35


def align_samples(samples, rate, text):
    """Return word timings [{w,s,e}] for one line, best effort."""
    model = load_model()
    if model is not None:
        audio = samples
        if rate != 16000:
            import math
            ratio = 16000 / float(rate)
            n = int(len(audio) * ratio)
            idx = np.clip((np.arange(n) / ratio).astype(int), 0, len(audio) - 1)
            audio = audio[idx]
            rate = 16000
        try:
            segments, _info = model.transcribe(
                audio, language="tl", word_timestamps=True,
                vad_filter=True, beam_size=1, condition_on_previous_text=False)
            words = []
            for seg in segments:
                for word in (seg.words or []):
                    clean = _clean(word.word)
                    if clean:
                        words.append({"w": clean,
                                      "s": round(float(word.start), 3),
                                      "e": round(float(word.end), 3)})
            if _match(words, text):
                return words
        except Exception:  # noqa: BLE001 - fall through to the spread fallback
            pass
    return fallback(samples, rate, text)


def align_file(path, text):
    samples, rate = read_wav(path)
    return align_samples(samples, rate, text)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if args.check:
        print(status())
        return 0 if status() == "ok" else 1
    print("usage: python scripts/align.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
