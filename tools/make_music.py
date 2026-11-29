"""Composes the original background tracks in audio/ (royalty-free: they're generated here, not sampled).

    python tools/make_music.py        # writes audio/race.mp3, hype.mp3, tense.mp3, epic.mp3, chill.mp3

Each track is ~16 s, mixed and normalised for phone speakers. Needs numpy and ffmpeg.
"""
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "audio"
rng = np.random.default_rng(7)


def note(n):  # MIDI note -> Hz
    return 440.0 * 2 ** ((n - 69) / 12)


def env(length, a=0.005, d=0.1, s=0.6, r=0.1):
    n = int(length * SR)
    t = np.arange(n) / SR
    e = np.ones(n) * s
    e[t < a] = t[t < a] / a
    m = (t >= a) & (t < a + d)
    e[m] = 1 - (1 - s) * (t[m] - a) / d
    rel = t > length - r
    e[rel] *= np.clip((length - t[rel]) / r, 0, 1)
    return e


def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    try:
        from scipy.signal import lfilter
        return lfilter([1 - a], [1, -a], x)
    except ImportError:
        pass
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):  # one-pole filter
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def saw(f, length):
    t = np.arange(int(length * SR)) / SR
    return 2 * (t * f - np.floor(0.5 + t * f))


def square(f, length, duty=0.5):
    t = np.arange(int(length * SR)) / SR
    return np.where((t * f) % 1 < duty, 1.0, -1.0)


def sine(f, length):
    return np.sin(2 * np.pi * f * np.arange(int(length * SR)) / SR)


def kick(length=0.35, punch=1.0):
    t = np.arange(int(length * SR)) / SR
    f = 50 + 110 * np.exp(-t * 30)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 9) * punch


def snare(length=0.22):
    t = np.arange(int(length * SR)) / SR
    noise = rng.uniform(-1, 1, len(t))
    return (0.7 * noise * np.exp(-t * 22) + 0.4 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30))


def hat(length=0.05, open_=False):
    t = np.arange(int((0.25 if open_ else length) * SR)) / SR
    n = rng.uniform(-1, 1, len(t))
    n = n - lowpass(n, 6000)  # crude high-pass
    return n * np.exp(-t * (12 if open_ else 70))


def tom(f=110, length=0.6):
    t = np.arange(int(length * SR)) / SR
    return np.sin(2 * np.pi * (f + 40 * np.exp(-t * 12)) * t) * np.exp(-t * 6)


def clap(length=0.25):
    t = np.arange(int(length * SR)) / SR
    n = rng.uniform(-1, 1, len(t))
    n = n - lowpass(n, 900)
    e = np.zeros_like(t)
    for k, off in enumerate((0.0, 0.011, 0.022, 0.034)):  # a few hands, slightly apart
        m = t >= off
        e[m] += np.exp(-(t[m] - off) * (55 if k < 3 else 16))
    return lowpass(n * e, 7000)


def crash(length=1.8):
    t = np.arange(int(length * SR)) / SR
    n = rng.uniform(-1, 1, len(t))
    n = n - lowpass(n, 3500)
    metal = sum(np.sin(2 * np.pi * f * t) for f in (3200, 4870, 6110, 7330)) * 0.15
    return (n + metal) * np.exp(-t * 2.2)


def big_snare():
    a, b = snare(0.25), clap(0.25)
    n = min(len(a), len(b))
    return a[:n] * 0.8 + b[:n] * 0.7


def fill(t, at_beat, beats=1.0, gain=0.6, start_f=180):
    """Tom fill: 16ths falling in pitch, ending in a crash on the next downbeat."""
    steps = int(beats * 4)
    for k in range(steps):
        t.add(tom(start_f - k * (start_f * 0.5 / steps), 0.25), at_beat + k / 4, gain * (0.7 + 0.3 * k / steps))


def riser(length):
    t = np.arange(int(length * SR)) / SR
    n = rng.uniform(-1, 1, len(t))
    out = np.zeros_like(n)
    chunk = SR // 20
    for i in range(0, len(n), chunk):  # sweep the cutoff upward
        out[i:i + chunk] = lowpass(n[i:i + chunk], 300 + 9000 * (i / len(n)) ** 2)
    return out * (t / length) ** 2


class Track:
    def __init__(self, bpm, bars):
        self.beat = 60 / bpm
        self.buf = np.zeros(int(self.beat * 4 * bars * SR) + SR)

    def add(self, sig, at_beat, gain=1.0):
        i = int(at_beat * self.beat * SR)
        j = min(len(self.buf), i + len(sig))
        self.buf[i:j] += sig[: j - i] * gain

    def render(self, path, seconds=16):
        x = self.buf[: int(seconds * SR)]
        x = np.tanh(x * 1.2)  # gentle saturation / glue
        fade = int(1.5 * SR)
        x[-fade:] *= np.linspace(1, 0, fade)
        x[: int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR))
        x = x / (np.max(np.abs(x)) + 1e-9) * 0.89
        stereo = np.stack([x, np.roll(x, 90)], axis=1)  # tiny width
        wav = path.with_suffix(".wav")
        with wave.open(str(wav), "w") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((stereo * 32767).astype(np.int16).tobytes())
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-14:TP=-1.5",
                        "-c:a", "libmp3lame", "-b:a", "192k", str(path)], check=True)
        wav.unlink()


def chord(notes, length, kind="saw", cutoff=1800, gain=0.25):
    s = sum((saw if kind == "saw" else sine)(note(n), length) for n in notes) / len(notes)
    return lowpass(s, cutoff) * env(length, a=0.02, d=0.3, s=0.7, r=0.25) * gain


def hype():  # 128 BPM, driving four-on-the-floor, minor arpeggio: results & stat reveals
    t = Track(128, 9)
    prog = [57, 53, 60, 55]  # A F C G
    for bar in range(9):
        root = prog[bar % 4]
        for b in range(4):
            t.add(kick(), bar * 4 + b, 1.0)
            t.add(hat(), bar * 4 + b + 0.5, 0.35)
            t.add(hat(), bar * 4 + b + 0.75, 0.15)
            if b in (1, 3):
                t.add(big_snare(), bar * 4 + b, 0.5)
            bass = lowpass(saw(note(root - 24), t.beat * 0.45), 500) * env(t.beat * 0.45, d=0.1, s=0.5, r=0.05)
            t.add(bass, bar * 4 + b + 0.5, 0.55)
        for step in range(16):  # 16th-note arpeggio
            n = [root, root + 3 if root in (57,) else root + 4, root + 7, root + 12][step % 4]
            tone = lowpass(square(note(n + 12), t.beat / 4 * 0.9, 0.3), 2500) * env(t.beat / 4 * 0.9, d=0.05, s=0.4, r=0.03)
            t.add(tone, bar * 4 + step / 4, 0.16)
        t.add(chord([root, root + 4, root + 7], t.beat * 4, cutoff=1200), bar * 4, 0.5)
        if bar % 4 == 0:
            t.add(crash(), bar * 4, 0.35)
        if bar % 4 == 3:
            fill(t, bar * 4 + 3, 1.0, 0.5, 170)
    t.add(riser(t.beat * 4), 28, 0.25)
    return t


def tense():  # 100 BPM, ticking clock + pulsing low bass: qualifying, title fights
    t = Track(100, 7)
    for bar in range(7):
        for step in range(8):
            t.add(hat(), bar * 4 + step / 2, 0.3 if step % 2 == 0 else 0.15)
            pulse = lowpass(saw(note(33), t.beat / 2 * 0.8), 260 + bar * 60) * env(t.beat / 2 * 0.8, d=0.08, s=0.6, r=0.04)
            t.add(pulse, bar * 4 + step / 2, 0.7)
        t.add(kick(0.4, 0.9), bar * 4, 1.0)
        t.add(clap(), bar * 4 + 3, 0.35)
        if bar % 4 == 0:
            t.add(crash(2.4), bar * 4, 0.25)
        if bar % 4 == 3:
            fill(t, bar * 4 + 3.5, 0.5, 0.45, 150)
        t.add(kick(0.4, 0.7), bar * 4 + 2.5, 0.8)
        stab = [57, 60, 64] if bar % 2 == 0 else [56, 60, 63]
        t.add(chord(stab, t.beat * 0.5, cutoff=1500, gain=0.35), bar * 4 + 3, 1.0)
        t.add(sine(note(81 + (bar % 2)), t.beat * 2) * env(t.beat * 2, a=0.3, d=0.5, s=0.4, r=0.6) * 0.08, bar * 4, 1.0)
    t.add(riser(t.beat * 8), 16, 0.3)
    return t


def epic():  # 90 BPM, big toms and wide pads: previews, history, on-this-day
    t = Track(90, 6)
    prog = [[57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62]]
    for bar in range(6):
        ch = prog[bar % 4]
        pad = chord(ch + [ch[0] + 12], t.beat * 4, cutoff=1400, gain=0.45)
        t.add(pad, bar * 4, 1.0)
        t.add(lowpass(saw(note(ch[0] - 24), t.beat * 4), 300) * env(t.beat * 4, a=0.05, d=0.5, s=0.7, r=0.4), bar * 4, 0.6)
        t.add(kick(0.5, 1.0), bar * 4, 1.0)
        t.add(kick(0.5, 0.8), bar * 4 + 2, 0.9)
        for k, f in enumerate((140, 120, 100)):
            t.add(tom(f), bar * 4 + 3 + k / 3, 0.5)
        t.add(big_snare(), bar * 4 + 1, 0.35)
        t.add(big_snare(), bar * 4 + 3, 0.35)
        if bar % 2 == 0:
            t.add(crash(2.5), bar * 4, 0.3)
    return t


def chill():  # 85 BPM, soft lo-fi groove with electric-piano chords: standings & everyday stats
    t = Track(85, 6)
    prog = [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 60, 64, 67]]
    for bar in range(6):
        ch = prog[bar % 4]
        keys = sum(sine(note(n), t.beat * 3.5) + 0.3 * sine(note(n) * 2, t.beat * 3.5) for n in ch) / len(ch)
        keys *= env(t.beat * 3.5, a=0.01, d=1.2, s=0.3, r=0.8) * (1 + 0.15 * sine(5, t.beat * 3.5))
        t.add(keys, bar * 4, 0.45)
        t.add(lowpass(sine(note(ch[0] - 24), t.beat * 1.8), 400) * env(t.beat * 1.8, d=0.3, s=0.5, r=0.2), bar * 4, 0.6)
        t.add(lowpass(sine(note(ch[0] - 24 + 7), t.beat * 1.8), 400) * env(t.beat * 1.8, d=0.3, s=0.5, r=0.2), bar * 4 + 2, 0.5)
        for b in range(4):
            t.add(lowpass(kick(0.3, 0.8), 2000), bar * 4 + b * 1 if b in (0, 2) else bar * 4 + 2.5, 0.7 if b in (0, 2) else 0)
            if b in (1, 3):
                t.add(lowpass(snare(), 3500), bar * 4 + b, 0.35)
            t.add(lowpass(hat(), 7000), bar * 4 + b + 0.5, 0.2)
    vinyl = lowpass(rng.uniform(-1, 1, len(t.buf)), 3000) * 0.012
    t.buf += vinyl
    return t


def engine(segments):
    """F1-style engine: a buzzy multi-harmonic tone whose pitch climbs through the gears.
    segments: list of (seconds, start_hz, end_hz)."""
    freqs = np.concatenate([np.linspace(f0, f1, int(d * SR)) for d, f0, f1 in segments])
    ph = 2 * np.pi * np.cumsum(freqs) / SR
    x = sum(np.sin(ph * k + 0.3 * k) / k ** 0.8 for k in range(1, 9))
    x += 0.4 * np.sin(ph * 0.5)
    x = np.tanh(x * 2.5) * 0.5                      # gritty
    x = lowpass(x, 3800)
    x *= 1 + 0.25 * np.sin(2 * np.pi * 37 * np.arange(len(x)) / SR)  # cylinder flutter
    return x


def passby(length=1.4, f_center=220):
    """A car flying past: Doppler pitch drop with a volume swell."""
    n = int(length * SR)
    t = np.arange(n) / SR
    f = f_center * (1.35 - 0.6 / (1 + np.exp(-(t - length / 2) * 9)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.tanh(sum(np.sin(ph * k) / k for k in range(1, 7)) * 2) * 0.6
    noise = lowpass(rng.uniform(-1, 1, n), 2500) * 0.5
    swell = np.exp(-((t - length / 2) ** 2) / 0.06)
    return lowpass(x + noise, 4000) * swell


def beep(f, length):
    return sine(f, length) * env(length, a=0.003, d=0.05, s=0.8, r=0.03)


def race():  # 140 BPM: start lights -> engine rev -> lights out -> full-throttle drive. Made for F1.
    t = Track(140, 11)
    # 0-2.6 s: five start-light beeps, one per beat, engine idling and revving underneath
    for i in range(5):
        t.add(beep(880, 0.16), i * 1.0, 0.45)
    for k in range(8):  # tom roll building under the last start lights
        t.add(tom(95 + k * 9, 0.3), 2.0 + k * 0.25, 0.25 + 0.05 * k)
    for k in range(8):  # snare roll into lights out
        t.add(snare(0.12), 4.0 + k * 0.25, 0.12 + 0.05 * k)
    eng = engine([(0.9, 70, 95), (0.6, 95, 160), (0.25, 160, 120), (0.55, 120, 210), (0.25, 210, 150), (0.4, 150, 260)])
    t.add(eng * np.linspace(0.3, 1.0, len(eng)), 0, 0.55)
    t.add(riser(1.0 * t.beat * 5), 0, 0.15)
    drop = 6.0  # "lights out and away we go"
    t.add(beep(1320, 0.5), 5.0, 0.35)
    lead = [69, 72, 76, 74, 72, 76, 79, 77,  76, 74, 72, 74, 76, 72, 69, 69]   # original heroic motif (A minor)
    prog = [57, 53, 60, 55]  # Am F C G
    for bar in range(8):
        b0 = drop + bar * 4
        root = prog[bar % 4]
        if bar % 4 == 0:
            t.add(crash(), b0, 0.45)
            t.add(kick(0.4, 1.3), b0, 0.6)  # extra weight on the drop
        last_bar_of_phrase = bar % 4 == 3
        for b in range(4):
            t.add(kick(0.3, 1.2), b0 + b, 1.0)
            if bar % 2 == 1 and b == 3:
                t.add(kick(0.25, 1.0), b0 + b + 0.5, 0.7)  # syncopated push
            if last_bar_of_phrase and b == 3:
                fill(t, b0 + 3, 1.0, 0.65, 190)
                continue
            for q in (0.0, 0.25, 0.5, 0.75):  # 16th hats, accented on the offbeat
                t.add(hat(), b0 + b + q, 0.38 if q == 0.5 else 0.14)
            if b in (1, 3):
                t.add(big_snare(), b0 + b, 0.6)
            if b == 3 and bar % 2 == 0:
                t.add(hat(open_=True), b0 + b + 0.5, 0.2)
        for b in range(4):
            for e in (0.5, 0.75):  # galloping bass
                bl = t.beat * 0.22
                t.add(lowpass(saw(note(root - 24), bl), 700) * env(bl, d=0.05, s=0.6, r=0.03), b0 + b + e, 0.6)
        t.add(chord([root, root + 7, root + 12], t.beat * 4, cutoff=1600, gain=0.35), b0, 1.0)
        for k in range(2):  # lead: two notes per beat-pair
            n = lead[(bar * 2 + k) % len(lead)]
            ln = t.beat * 1.9
            tone = lowpass(saw(note(n), ln) + 0.5 * square(note(n + 12), ln, 0.25), 3200) * env(ln, a=0.01, d=0.3, s=0.6, r=0.2)
            vib = 1 + 0.02 * sine(6, ln)
            t.add(tone * vib, b0 + k * 2, 0.22)
        if bar in (1, 5):
            t.add(passby(1.4, 200 + bar * 10), b0 + 2, 0.5)
    return t


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, fn in (("race", race), ("hype", hype), ("tense", tense), ("epic", epic), ("chill", chill)):
        fn().render(OUT / f"{name}.mp3")
        print("wrote", OUT / f"{name}.mp3")
