"""Composes the original background tracks in audio/ (royalty-free: generated here, nothing sampled).

    python tools/make_music.py        # writes audio/race.mp3, hype.mp3, tense.mp3, epic.mp3, chill.mp3

Modern production: detuned stereo supersaws, sidechain pumping, 808 sub-bass, layered drums,
trap hi-hat rolls, convolution reverb, ping-pong delay, cinematic impacts and risers.
Needs numpy, scipy and ffmpeg. Each track is ~16 s, loudness-normalised for phones.
"""
import subprocess
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "audio"
rng = np.random.default_rng(11)


# ----------------------------------------------------------------------------- basics
def hz(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def tt(dur):
    return np.arange(int(dur * SR)) / SR


def lp(x, f, order=2):
    return sosfilt(butter(order, min(f, SR / 2 - 100), "low", fs=SR, output="sos"), x, axis=0)


def hp(x, f, order=2):
    return sosfilt(butter(order, f, "high", fs=SR, output="sos"), x, axis=0)


def bp(x, lo, hi):
    return sosfilt(butter(2, [lo, min(hi, SR / 2 - 100)], "band", fs=SR, output="sos"), x, axis=0)


def adsr(dur, a=0.005, d=0.15, s=0.7, r=0.15):
    t = tt(dur)
    e = np.full(len(t), s)
    e[t < a] = t[t < a] / a
    m = (t >= a) & (t < a + d)
    e[m] = 1 - (1 - s) * (t[m] - a) / d
    tail = t > dur - r
    e[tail] *= np.clip((dur - t[tail]) / r, 0, 1)
    return e


def stereo(x, pan=0.0):
    l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    return np.stack([x * l, x * r], axis=1) * 1.41


def saw_osc(f, dur, phase=0.0):
    p = (tt(dur) * f + phase) % 1.0
    return 2 * p - 1


# ----------------------------------------------------------------------------- synths
def supersaw(notes, dur, voices=7, detune=0.18, cutoff=4000, env=None, width=0.9):
    """Detuned saw stack spread across the stereo field: the modern EDM/cinematic pad and lead."""
    out = np.zeros((int(dur * SR), 2))
    for n in notes:
        for v in range(voices):
            spread = (v - (voices - 1) / 2) / ((voices - 1) / 2)
            out += stereo(saw_osc(hz(n + spread * detune), dur, rng.random()), spread * width) / voices
    out = lp(out / len(notes), cutoff)
    return out * (env if env is not None else adsr(dur, 0.02, 0.3, 0.8, 0.2))[:, None]


def pluck(n, dur, cutoff=5000):
    return supersaw([n, n + 12], dur, voices=5, detune=0.12, cutoff=cutoff, env=adsr(dur, 0.002, 0.18, 0.15, 0.1))


def sub808(n, dur, glide_from=None):
    t = tt(dur)
    f0 = hz(n)
    f = np.full(len(t), f0) if glide_from is None else f0 + (hz(glide_from) - f0) * np.exp(-t * 18)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR)
    x = np.tanh(x * 2.2) * adsr(dur, 0.003, 0.4, 0.75, 0.15)  # saturation adds harmonics phones can play
    return stereo(x)


def keys(notes, dur):
    """Soft electric piano (2-op FM) with tremolo."""
    t = tt(dur)
    x = sum(np.sin(2 * np.pi * hz(n) * t + 1.3 * np.exp(-t * 3) * np.sin(2 * np.pi * hz(n) * 2 * t)) for n in notes)
    x = x / len(notes) * adsr(dur, 0.005, 1.0, 0.35, 0.6) * (1 + 0.12 * np.sin(2 * np.pi * 4.5 * t))
    return stereo(x, -0.2) * 0.6 + stereo(x, 0.2) * 0.6


# ----------------------------------------------------------------------------- drums
def kick(punch=1.0, dur=0.45):
    t = tt(dur)
    f = 45 + 140 * np.exp(-t * 35)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)
    click = hp(rng.uniform(-1, 1, len(t)), 2500) * np.exp(-t * 250) * 0.6
    return stereo(np.tanh((body + click) * 1.8 * punch))


def snare(dur=0.35):
    t = tt(dur)
    noise = bp(rng.uniform(-1, 1, len(t)), 1500, 9000) * np.exp(-t * 16)
    body = np.sin(2 * np.pi * (180 + 60 * np.exp(-t * 40)) * t) * np.exp(-t * 25)
    clapn = hp(rng.uniform(-1, 1, len(t)), 1000)
    ce = sum(np.exp(-np.clip(t - o, 0, None) * 60) * (t >= o) for o in (0, 0.009, 0.019, 0.03))
    x = noise * 0.7 + body * 0.6 + clapn * ce * 0.5
    return np.stack([x, np.roll(x, 40)], axis=1)


def hat(open_=False, pan=0.25):
    dur = 0.3 if open_ else 0.06
    t = tt(dur)
    x = hp(rng.uniform(-1, 1, len(t)), 7000, 4) * np.exp(-t * (14 if open_ else 90))
    return stereo(x, pan)


def tom(n=45, dur=0.5):
    t = tt(dur)
    f = hz(n) * (1 + 0.6 * np.exp(-t * 20))
    x = np.tanh(np.sin(2 * np.pi * np.cumsum(f) / SR) * 1.5) * np.exp(-t * 6)
    return stereo(x)


def impact(dur=2.5):
    """Cinematic boom: sub drop + noise burst (reverb added on the send)."""
    t = tt(dur)
    boom = np.sin(2 * np.pi * np.cumsum(60 * np.exp(-t * 2) + 28) / SR) * np.exp(-t * 2.2)
    burst = lp(rng.uniform(-1, 1, len(t)), 3000) * np.exp(-t * 9)
    return stereo(np.tanh((boom * 1.5 + burst * 0.5) * 1.5))


def riser(dur, top=9000):
    t = tt(dur)
    n = rng.uniform(-1, 1, (len(t), 2))
    out = np.zeros_like(n)
    seg = SR // 25
    for i in range(0, len(t), seg):
        out[i:i + seg] = bp(n[i:i + seg], 200, 400 + top * (i / len(t)) ** 2)
    return out * (t / dur)[:, None] ** 2


def engine(segments):
    """Racing engine climbing through the gears; panned across the stereo field."""
    freqs = np.concatenate([np.linspace(f0, f1, int(d * SR)) for d, f0, f1 in segments])
    ph = 2 * np.pi * np.cumsum(freqs) / SR
    x = sum(np.sin(ph * k + 0.4 * k) / k ** 0.7 for k in range(1, 10)) + 0.4 * np.sin(ph * 0.5)
    x = lp(np.tanh(x * 2.2), 5000) * 0.5
    pan = np.linspace(-0.7, 0.7, len(x))
    return np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], axis=1) * 1.41


def passby(dur=1.5, fc=230):
    t = tt(dur)
    f = fc * (1.3 - 0.55 / (1 + np.exp(-(t - dur / 2) * 9)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = lp(np.tanh(sum(np.sin(ph * k) / k for k in range(1, 8)) * 2) + 0.4 * lp(rng.uniform(-1, 1, len(t)), 3000), 5000)
    x *= np.exp(-((t - dur / 2) ** 2) / 0.07)
    pan = np.tanh((t - dur / 2) * 4)
    return np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], axis=1) * 1.2


def light_tick(f=1200):
    t = tt(0.25)
    x = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2.01 * t)) * np.exp(-t * 18)
    return stereo(x)


# ----------------------------------------------------------------------------- mixing
def reverb_ir(seconds=2.2, damp=6000):
    t = tt(seconds)
    ir = rng.uniform(-1, 1, (len(t), 2)) * np.exp(-t * 6.9 / seconds)[:, None]
    return lp(ir, damp) * 0.12


class Track:
    """Separate buses: drums, music (sidechained to the kick), fx; plus reverb and delay sends."""

    def __init__(self, bpm, seconds=16.5):
        self.beat = 60 / bpm
        n = int(seconds * SR)
        self.bus = {k: np.zeros((n, 2)) for k in ("drums", "music", "fx", "verb", "delay")}
        self.kicks = []

    def add(self, sig, beat, gain=1.0, bus="music", verb=0.0, delay=0.0):
        i = int(beat * self.beat * SR)
        if i >= len(self.bus[bus]):
            return
        j = min(len(self.bus[bus]), i + len(sig))
        self.bus[bus][i:j] += sig[: j - i] * gain
        if verb:
            self.bus["verb"][i:j] += sig[: j - i] * gain * verb
        if delay:
            self.bus["delay"][i:j] += sig[: j - i] * gain * delay

    def kick(self, beat, gain=1.0, punch=1.0):
        self.add(kick(punch), beat, gain, "drums")
        self.kicks.append(beat * self.beat)

    def render(self, path, seconds=16):
        n = len(self.bus["music"])
        t = np.arange(n) / SR
        duck = np.ones(n)
        for k in self.kicks:  # sidechain pump
            m = t >= k
            duck[m] = np.minimum(duck[m], 1 - 0.75 * np.exp(-(t[m] - k) / 0.11))
        music = self.bus["music"] * duck[:, None]
        verb = fftconvolve(self.bus["verb"], reverb_ir(), axes=0)[:n]
        dl = self.bus["delay"]
        d = int(self.beat * 0.75 * SR)
        echo = np.zeros_like(dl)
        for k in range(1, 5):  # dotted-8th ping-pong
            if d * k < n:
                echo[d * k:, 0 if k % 2 else 1] += dl[: n - d * k].sum(axis=1) * (0.45 ** k)
        mix = self.bus["drums"] + music + self.bus["fx"] + verb * duck[:, None] + lp(echo, 6000) * 0.5
        mix = hp(mix, 30)
        x = np.tanh(mix[: int(seconds * SR)] * 0.9)  # bus glue / soft clip
        fade = int(1.2 * SR)
        x[-fade:] *= np.linspace(1, 0, fade)[:, None]
        x /= np.max(np.abs(x)) + 1e-9
        x *= 0.89
        wav = path.with_suffix(".wav")
        with wave.open(str(wav), "w") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((x * 32767).astype(np.int16).tobytes())
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-13:TP=-1.2:LRA=9",
                        "-c:a", "libmp3lame", "-b:a", "192k", str(path)], check=True)
        wav.unlink()


def trap_hats(t, start, bars, density=1.0):
    """16th hats with modern 32nd and triplet rolls."""
    for bar in range(bars):
        b0 = start + bar * 4
        for s in range(16):
            beat = b0 + s / 4
            if bar % 2 == 1 and s in (12, 13):  # 32nd roll
                for k in range(4):
                    t.add(hat(pan=0.3), beat + k / 8, 0.12 + 0.04 * k, "drums")
                continue
            if bar % 4 == 3 and s >= 14:  # triplet roll into the next phrase
                for k in range(3):
                    t.add(hat(pan=-0.3), beat + k / 6, 0.15, "drums")
                continue
            t.add(hat(pan=0.25 if s % 2 else -0.15), beat, (0.22 if s % 4 == 2 else 0.1) * density, "drums")


# ----------------------------------------------------------------------------- tracks
AM = [[57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62]]  # Am F C G


def race():
    """F1: start lights + engine rev through the gears -> impact -> hybrid trap/EDM drop."""
    t = Track(140)
    for i in range(5):  # five lights
        t.add(light_tick(1200), i * 1.0, 0.45, "fx", verb=0.08)
    eng = engine([(0.9, 70, 95), (0.6, 95, 165), (0.22, 165, 125), (0.55, 125, 215), (0.22, 215, 155), (0.5, 155, 270)])
    t.add(eng * np.linspace(0.25, 1.0, len(eng))[:, None], 0, 0.45, "fx", verb=0.2)
    t.add(riser(t.beat * 6), 0, 0.35, "fx", verb=0.3)
    t.add(supersaw([45, 52, 57], t.beat * 6, cutoff=900, env=adsr(t.beat * 6, 1.5, 0.5, 0.9, 0.3)), 0, 0.35, "music", verb=0.4)
    for k in range(8):  # snare build
        t.add(snare(), 4.0 + k * 0.25, 0.15 + 0.06 * k, "drums", verb=0.2)
    drop = 6.0  # lights out
    t.add(impact(), drop, 0.9, "fx", verb=0.8)
    lead = [76, 74, 72, 74, 76, 79, 77, 76]
    for bar in range(8):
        b0 = drop + bar * 4
        ch = AM[bar % 4]
        for kb in (0, 1.5, 2.75 if bar % 2 else 3.5):  # half-time trap groove
            t.kick(b0 + kb, 1.0, 1.15)
        t.add(snare(), b0 + 2, 0.75, "drums", verb=0.25)
        if bar % 4 == 3:
            for k in range(4):
                t.add(snare(), b0 + 3 + k / 4, 0.2 + 0.1 * k, "drums", verb=0.2)
        prev = AM[(bar - 1) % 4][0] - 24 if bar else None
        t.add(sub808(ch[0] - 24, t.beat * 1.4, glide_from=prev), b0, 0.75, "music")
        t.add(sub808(ch[0] - 24, t.beat * 1.0), b0 + 1.5, 0.6, "music")
        t.add(supersaw([c + 12 for c in ch] + [ch[0]], t.beat * 4, cutoff=5200), b0, 0.42, "music", verb=0.35)
        for k in range(4):
            n = lead[(bar * 4 + k) % len(lead)] if k % 2 == 0 else ch[(k // 2) % 3] + 24
            t.add(pluck(n, t.beat * 0.9), b0 + k, 0.32, "music", verb=0.3, delay=0.5)
        if bar in (1, 5):
            t.add(passby(1.5, 210 + bar * 8), b0 + 2.4, 0.55, "fx", verb=0.25)
        if bar == 3:
            t.add(riser(t.beat * 4), b0, 0.25, "fx")
        if bar == 4:
            t.add(impact(1.6), b0, 0.5, "fx", verb=0.6)
    trap_hats(t, drop, 8)
    return t


def hype():
    """Modern festival EDM: 128 BPM four-on-the-floor, sidechained supersaw stabs, delayed plucks."""
    t = Track(128)
    t.add(riser(t.beat * 4), 0, 0.35, "fx", verb=0.3)
    t.add(impact(), 4, 0.7, "fx", verb=0.7)
    for bar in range(8):
        b0 = 4 + bar * 4
        ch = AM[bar % 4]
        for b in range(4):
            t.kick(b0 + b, 1.0)
            t.add(hat(open_=True, pan=0.2), b0 + b + 0.5, 0.22, "drums")
            t.add(hat(pan=-0.3), b0 + b + 0.25, 0.08, "drums")
            t.add(hat(pan=0.3), b0 + b + 0.75, 0.08, "drums")
        t.add(snare(), b0 + 1, 0.55, "drums", verb=0.25)
        t.add(snare(), b0 + 3, 0.55, "drums", verb=0.25)
        for s in (0, 0.75, 1.5, 2.5, 3.25):  # off-grid stab rhythm
            t.add(supersaw([c + 12 for c in ch], t.beat * 0.45, cutoff=6000,
                           env=adsr(t.beat * 0.45, 0.003, 0.15, 0.4, 0.08)), b0 + s, 0.45, "music", verb=0.3)
        t.add(sub808(ch[0] - 24, t.beat * 4), b0, 0.55, "music")
        for k in range(8):
            t.add(pluck([ch[0], ch[1], ch[2], ch[1]][k % 4] + 24, t.beat * 0.4), b0 + k / 2, 0.2, "music", delay=0.5, verb=0.2)
        if bar % 4 == 3:
            t.add(riser(t.beat * 4, 7000), b0, 0.25, "fx")
    return t


def tense():
    """Cinematic tension: ticking clock, low braams, pulsing 808, string-like pad. Title fights, quali."""
    t = Track(100)
    for bar in range(7):
        b0 = bar * 4
        ch = [[45, 52, 57], [44, 51, 56]][bar % 2]
        t.add(supersaw(ch, t.beat * 4, voices=9, detune=0.1, cutoff=700 + bar * 250,
                       env=adsr(t.beat * 4, 0.6, 0.5, 0.9, 0.4)), b0, 0.45, "music", verb=0.5)
        for s in range(8):  # clock
            t.add(tom(96 if s % 2 == 0 else 91, 0.06), b0 + s / 2, 0.22, "drums", verb=0.2)
            t.add(sub808(ch[0] - 12, t.beat * 0.4), b0 + s / 2, 0.35, "music")
        t.kick(b0, 0.9)
        t.kick(b0 + 2.5, 0.7)
        t.add(snare(), b0 + 3, 0.35, "drums", verb=0.5)
        if bar % 2 == 0:
            t.add(impact(1.8), b0, 0.45, "fx", verb=0.6)
    t.add(riser(t.beat * 8), 16, 0.35, "fx", verb=0.3)
    return t


def epic():
    """Trailer-style: taiko-like toms, huge pads, impacts. Previews and history."""
    t = Track(90)
    for bar in range(6):
        b0 = bar * 4
        ch = AM[bar % 4]
        t.add(supersaw(ch + [ch[0] + 12, ch[0] - 12], t.beat * 4, voices=9, cutoff=3200,
                       env=adsr(t.beat * 4, 0.3, 0.5, 0.85, 0.3)), b0, 0.5, "music", verb=0.6)
        t.add(sub808(ch[0] - 24, t.beat * 4), b0, 0.55, "music")
        t.kick(b0, 1.0, 1.2)
        t.kick(b0 + 2, 0.8)
        for k, n in enumerate((43, 40, 38, 36, 43, 40)):
            t.add(tom(n, 0.7), b0 + 2.5 + k * 0.25, 0.45, "drums", verb=0.5)
        t.add(snare(), b0 + 1, 0.4, "drums", verb=0.6)
        t.add(snare(), b0 + 3, 0.4, "drums", verb=0.6)
        if bar % 2 == 0:
            t.add(impact(), b0, 0.6, "fx", verb=0.8)
    return t


def chill():
    """Modern lo-fi / future-bass: soft FM keys, gentle 808, swung hats, sidechained pad."""
    t = Track(85)
    prog = [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 60, 64, 67]]
    for bar in range(6):
        b0 = bar * 4
        ch = prog[bar % 4]
        t.add(keys(ch, t.beat * 3.8), b0, 0.6, "music", verb=0.4)
        t.add(supersaw(ch, t.beat * 4, voices=5, detune=0.08, cutoff=1500,
                       env=adsr(t.beat * 4, 0.4, 0.5, 0.7, 0.4)), b0, 0.18, "music", verb=0.5)
        t.add(sub808(ch[0] - 24, t.beat * 2.5), b0, 0.5, "music")
        t.kick(b0, 0.7, 0.8)
        t.kick(b0 + 2.5, 0.55, 0.8)
        t.add(lp(snare(), 5000), b0 + 1, 0.4, "drums", verb=0.3)
        t.add(lp(snare(), 5000), b0 + 3, 0.4, "drums", verb=0.3)
        for s in range(8):
            swing = 0.08 if s % 2 else 0
            t.add(lp(hat(pan=0.2), 9000), b0 + s / 2 + swing, 0.12 if s % 2 else 0.07, "drums")
    t.bus["fx"] += lp(rng.uniform(-1, 1, t.bus["fx"].shape), 2500) * 0.01  # vinyl air
    return t


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, fn in (("race", race), ("hype", hype), ("tense", tense), ("epic", epic), ("chill", chill)):
        fn().render(OUT / f"{name}.mp3")
        print("wrote", OUT / f"{name}.mp3")
