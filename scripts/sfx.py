"""Procedural sound effects and ambience, built with numpy.

No downloads, no sample files: every sound is synthesised on the spot, so the
pipeline keeps its "never download media" rule. Files are cached under
cache/sfx/ as 48 kHz mono WAVs.
"""

import hashlib
import os
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache", "sfx")
SR = 48000


def _write(path, samples):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes(pcm.tobytes())


def _envelope(n, attack=0.01, decay=0.4):
    t = np.arange(n) / float(SR)
    a = np.clip(t / max(1e-4, attack), 0.0, 1.0)
    d = np.exp(-t / max(1e-4, decay))
    return a * d


def _noise(n, seed=1):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def _lowpass(x, cutoff_hz):
    a = np.exp(-2 * np.pi * cutoff_hz / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = a * acc + (1 - a) * v
        y[i] = acc
    return y


def _highpass(x, cutoff_hz):
    return x - _lowpass(x, cutoff_hz)


def _norm(x, peak=0.9):
    m = float(np.abs(x).max()) or 1.0
    return (x / m * peak).astype(np.float32)


def whoosh(dur=0.38, seed=11):
    n = int(SR * dur)
    noise = _noise(n, seed)
    t = np.arange(n) / float(SR)
    band = _highpass(_lowpass(noise, 2200), 350)
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    return _norm(band * env, 0.75)


def ding(dur=0.55):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    x = (np.sin(2 * np.pi * 1180 * t) + 0.5 * np.sin(2 * np.pi * 1770 * t)
         + 0.3 * np.sin(2 * np.pi * 2360 * t))
    return _norm(x * _envelope(n, 0.005, 0.18), 0.7)


def boing(dur=0.28):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    freq = 420 * np.exp(-t * 6.0) + 150
    phase = 2 * np.pi * np.cumsum(freq) / SR
    x = np.sin(phase) + 0.3 * np.sin(2 * phase)
    return _norm(x * _envelope(n, 0.005, 0.10), 0.65)


def low_hit(dur=0.42):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    x = np.sin(2 * np.pi * 58 * t) + 0.5 * _lowpass(_noise(n, 7), 300)
    return _norm(x * _envelope(n, 0.004, 0.16), 0.95)


def plip(dur=0.10):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    freq = 1000 + 900 * (t / dur)
    x = np.sin(2 * np.pi * freq * t)
    return _norm(x * _envelope(n, 0.002, 0.03), 0.55)


def phone_buzz(dur=0.50):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    x = np.sin(2 * np.pi * 160 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 24 * t))
    return _norm(x * _envelope(n, 0.01, 0.25), 0.45)


def notification(dur=0.34):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    freq = np.where(t < dur / 2, 880, 1320)
    x = np.sin(2 * np.pi * freq * t)
    return _norm(x * _envelope(n, 0.005, 0.10), 0.5)


def heartbeat(dur=0.55):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    thump = np.exp(-((t - 0.03) ** 2) / 0.0012) + 0.7 * np.exp(
        -((t - 0.24) ** 2) / 0.0010)
    x = np.sin(2 * np.pi * 55 * t) * thump
    return _norm(x, 0.8)


def sparkle(dur=0.65):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    x = np.zeros(n)
    for i, freq in enumerate((1568, 1976, 2637)):
        delay = i * 0.06
        env = np.where(t >= delay,
                       np.exp(-(np.maximum(0, t - delay)) / 0.18), 0.0)
        x += np.sin(2 * np.pi * freq * t) * env
    return _norm(x * _envelope(n, 0.004, 0.5), 0.5)


BUILDERS = {
    "whoosh": whoosh, "ding": ding, "boing": boing, "low_hit": low_hit,
    "plip": plip, "phone_buzz": phone_buzz, "notification": notification,
    "heartbeat": heartbeat, "sparkle": sparkle,
}


def sound(kind):
    """Return a cached mono float array for one effect."""
    builder = BUILDERS.get(kind)
    if builder is None:
        return None
    path = os.path.join(CACHE, "%s.wav" % kind)
    if not os.path.isfile(path):
        _write(path, builder())
    with wave.open(path, "rb") as fh:
        data = np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def build_sfx(events, duration):
    """events = [(kind, time_seconds, gain)] -> full-length mono track."""
    n = int(SR * max(0.1, duration))
    out = np.zeros(n, dtype=np.float32)
    for kind, at, gain in events:
        clip = sound(kind)
        if clip is None:
            continue
        start = int(max(0, at) * SR)
        end = min(n, start + len(clip))
        if end <= start:
            continue
        out[start:end] += clip[:end - start] * gain
    return out


# ---------------------------------------------------------------------------
# ambience
# ---------------------------------------------------------------------------
def _room_tone(dur, seed=3):
    n = int(SR * dur)
    base = _lowpass(_noise(n, seed), 400) * 0.35
    hum = np.sin(2 * np.pi * 52 * np.arange(n) / SR) * 0.12
    return _norm(base + hum, 0.35)


def _street(dur, seed=5):
    n = int(SR * dur)
    rumble = _lowpass(_noise(n, seed), 220) * 0.7
    hiss = _highpass(_noise(n, seed + 1), 1800) * 0.10
    return _norm(rumble + hiss, 0.35)


def _cafe(dur, seed=8):
    n = int(SR * dur)
    bed = _lowpass(_noise(n, seed), 900) * 0.4
    rng = np.random.default_rng(seed + 2)
    for _ in range(int(dur * 2)):
        at = int(rng.uniform(0, max(0.01, dur - 0.3)) * SR)
        length = int(0.12 * SR)
        env = np.exp(-np.arange(length) / (0.04 * SR))
        wav = np.sin(2 * np.pi * rng.uniform(300, 700)
                     * np.arange(length) / SR) * env
        end = min(n, at + length)
        bed[at:end] += wav[:end - at] * 0.10
    return _norm(bed, 0.30)


def _night(dur, seed=13):
    n = int(SR * dur)
    bed = _lowpass(_noise(n, seed), 500) * 0.25
    t = np.arange(n) / float(SR)
    chirp = (np.sin(2 * np.pi * 4200 * t)
             * (0.5 + 0.5 * np.sin(2 * np.pi * 7 * t)) ** 8)
    return _norm(bed + chirp * 0.05, 0.28)


def _engine(dur, seed=21):
    n = int(SR * dur)
    t = np.arange(n) / float(SR)
    x = np.sin(2 * np.pi * 74 * t) + 0.4 * np.sin(2 * np.pi * 148 * t)
    return _norm(x * 0.3 + _lowpass(_noise(n, seed), 200) * 0.4, 0.32)


def ambience_kind(layout, mood):
    if layout == "street":
        return "street"
    if layout == "storefront":
        return "cafe"
    if layout in ("outdoor_open",):
        return "night"
    if layout == "vehicle_interior":
        return "engine"
    if layout == "dark_room":
        return "room"
    return "night" if mood in ("gabi", "tension") else "room"


def build_ambience(segments, duration):
    """segments = [(kind, start, end)] -> full-length mono bed."""
    n = int(SR * max(0.1, duration))
    # A continuous, very quiet room tone keeps line/venue fades and gaps above
    # the -40 dB dead-air floor when no music bed is used.
    out = (_room_tone(max(0.1, duration), seed=101) * 1.30).astype(np.float32)
    builders = {"room": _room_tone, "street": _street, "cafe": _cafe,
                "night": _night, "engine": _engine}
    for kind, start, end in segments:
        a = int(max(0, start) * SR)
        b = min(n, int(max(start, end) * SR))
        if b <= a:
            continue
        builder = builders.get(kind, _room_tone)
        need = b - a
        clip = builder(need / float(SR), seed=sum(ord(c) for c in kind) + 1)
        if len(clip) < need:
            clip = np.pad(clip, (0, need - len(clip)))
        clip = clip[:need]
        fade = min(len(clip) // 2, int(0.5 * SR))
        if fade > 1:
            ramp = np.linspace(0.0, 1.0, fade).astype(np.float32)
            clip[:fade] *= ramp
            clip[-fade:] *= ramp[::-1]
        out[a:b] += clip[:b - a]
    return out


# ---------------------------------------------------------------------------
# continuous music bed
# ---------------------------------------------------------------------------
def build_music(duration, seed=31):
    """A soft, continuous pad + gentle arpeggio. Never silent, never a sting.

    The references keep music under every gap and transition, so this bed has a
    constant low drone plus slow chord changes; it is intentionally quiet and is
    ducked further under dialogue by the mixer.
    """
    n = int(SR * max(0.1, duration))
    t = np.arange(n, dtype=np.float64) / SR

    # A minor-family progression: Am, F, C, G (frequencies in Hz).
    chords = (
        (220.00, 261.63, 329.63),
        (174.61, 220.00, 261.63),
        (261.63, 329.63, 392.00),
        (196.00, 246.94, 293.66),
    )
    bar = 4.0
    out = np.zeros(n, dtype=np.float64)
    # Constant drone: no envelope can take this to zero.
    drift = 0.62 + 0.38 * np.sin(2 * np.pi * 0.071 * t + 0.4)
    out += 0.050 * drift * np.sin(2 * np.pi * 110.0 * t)
    out += 0.032 * drift * np.sin(2 * np.pi * 164.81 * t)

    # Slow pad per bar, with a soft crossfade at each boundary.
    for i, chord in enumerate(chords):
        start = i * bar
        while start < duration:
            a = int(start * SR)
            b = min(n, int((start + bar) * SR))
            if b <= a:
                break
            local = t[a:b] - start
            env = 0.5 - 0.5 * np.cos(np.pi * np.clip(local / bar, 0, 1))
            env = 0.25 + 0.75 * env
            for j, freq in enumerate(chord):
                out[a:b] += (0.030 / (j + 1)) * env * np.sin(
                    2 * np.pi * freq * t[a:b] + j * 0.6)
            start += len(chords) * bar

    # A sparse, very quiet arpeggio so it feels alive.
    step = 0.75
    idx = 0
    while idx * step < duration:
        note = chords[idx % len(chords)][idx % 3]
        start = int(idx * step * SR)
        length = min(n - start, int(0.9 * SR))
        if length > 0:
            local = np.arange(length) / SR
            env = np.exp(-local / 0.28) * np.minimum(1.0, local / 0.01)
            out[start:start + length] += 0.018 * env * np.sin(
                2 * np.pi * note * 2.0 * local)
        idx += 1

    # Normalise and leave headroom for the mix (the pad is already sine-only).
    peak = float(np.abs(out).max()) or 1.0
    out = (out / peak * 0.32).astype(np.float32)
    fade_in = min(n // 2, int(0.20 * SR))
    fade_out = min(n // 2, int(0.10 * SR))
    if fade_in > 1:
        out[:fade_in] *= np.linspace(0.0, 1.0, fade_in).astype(np.float32)
    if fade_out > 1:
        out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out).astype(np.float32)
    return out

