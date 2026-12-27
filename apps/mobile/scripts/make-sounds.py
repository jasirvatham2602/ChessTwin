"""Makes the app's sounds: assets/sounds/*.wav. Needs numpy. Run again after changing something here.

Everything is calculated, so there is nothing to license: a piece on a wooden board is a short click plus a few tones
of the wood that die away quickly.
"""

import wave
from pathlib import Path

import numpy as np

RATE = 44_100
OUT = Path(__file__).parent.parent / "assets" / "sounds"
rng = np.random.default_rng(7)


def knock(length=0.16, pitch=1.0, hard=1.0, wood=((210, 1.0, 38), (415, 0.55, 55), (790, 0.35, 85), (1480, 0.16, 130))):
    t = np.arange(int(length * RATE)) / RATE
    body = sum(a * np.sin(2 * np.pi * f * pitch * t) * np.exp(-d * t) for f, a, d in wood)
    noise = rng.normal(size=t.size)
    click = np.convolve(noise, np.ones(9) / 9, "same") * np.exp(-t * 420)
    return body + 1.5 * hard * click


def tone(f, length, decay, second=0.25):
    t = np.arange(int(length * RATE)) / RATE
    return (np.sin(2 * np.pi * f * t) + second * np.sin(4 * np.pi * f * t)) * np.exp(-decay * t) * np.minimum(1, t / 0.004)


def mix(*parts):
    n = max(int(at * RATE) + len(x) for at, x, _ in parts)
    out = np.zeros(n)
    for at, x, gain in parts:
        i = int(at * RATE)
        out[i : i + len(x)] += gain * x
    return out


SOUNDS = {
    "move": (knock(), 0.42),
    "capture": (mix((0, knock(0.1, 1.5, 1.9), 0.8), (0.035, knock(0.18, 0.86, 1.4), 1.0)), 0.6),
    "castle": (mix((0, knock(), 0.9), (0.11, knock(0.16, 1.12), 1.0)), 0.45),
    "check": (mix((0, knock(0.16, 1.1, 1.2), 1.0), (0.03, tone(740, 0.3, 14), 0.5)), 0.5),
    "end": (mix((0, knock(0.2, 0.8, 1.2), 0.9), (0.06, tone(392, 0.9, 5), 0.5), (0.2, tone(523.25, 0.9, 5), 0.5), (0.34, tone(659.25, 1.0, 4.5), 0.5)), 0.5),
    "low": (mix((0, tone(880, 0.12, 30), 1.0), (0.16, tone(880, 0.14, 28), 1.0)), 0.4),
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (x, peak) in SOUNDS.items():
        fade = min(len(x), int(0.012 * RATE))
        x = x.copy()
        x[:20] *= np.linspace(0, 1, 20)
        x[-fade:] *= np.linspace(1, 0, fade)
        pcm = np.round(x / np.abs(x).max() * peak * 32767).astype("<i2")
        with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes(pcm.tobytes())
