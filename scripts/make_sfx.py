"""Make the board's sound effects (web/sounds/*.ogg) from scratch: dice, footsteps, sword hits, a door creak.

Issue #59 asked for short sound effects. The free CC0 packs could not be fetched from here, so these are
synthesised: noise, decaying partials and a little stone-hall reverb, written as small OGG files. We own them
outright. Any of them can be swapped for a recorded CC0 sound later: keep the file name (web/js/board/sfx.js
lists the names it plays), and a missing or broken file is simply silent.

    .venv\\Scripts\\python scripts\\make_sfx.py            # writes every sound
    .venv\\Scripts\\python scripts\\make_sfx.py hit door   # only these

Needs numpy and soundfile (both come with the voice extra: pip install -e ".[voice]"). The random seed is
fixed, so the same sounds come out every time.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "web" / "sounds"
rng = np.random.default_rng(59)


# ---------- Building blocks ----------
def t_of(sec: float) -> np.ndarray:
    return np.arange(int(sec * SR)) / SR


def noise(sec: float) -> np.ndarray:
    return rng.uniform(-1, 1, int(sec * SR))


def decay(sec: float, tau: float, attack: float = 0.002) -> np.ndarray:
    """An envelope that rises in `attack` seconds and dies away with time constant `tau`."""
    t = t_of(sec)
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / tau)


def lowpass(x: np.ndarray, hz: float) -> np.ndarray:
    """One-pole low-pass, run twice for a softer slope."""
    a = np.exp(-2 * np.pi * hz / SR)
    for _ in range(2):
        y = np.empty_like(x)
        acc = 0.0
        for i, v in enumerate(x):
            acc = (1 - a) * v + a * acc
            y[i] = acc
        x = y
    return x


def highpass(x: np.ndarray, hz: float) -> np.ndarray:
    return x - lowpass(x, hz)


def bandpass(x: np.ndarray, hz: float | np.ndarray, q: float) -> np.ndarray:
    """A resonant band-pass (RBJ biquad); `hz` may change sample by sample, for sweeps."""
    f = np.broadcast_to(np.asarray(hz, dtype=float), x.shape)
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x):
        w = 2 * np.pi * f[i] / SR
        alpha = np.sin(w) / (2 * q)
        b0, a0, a1, a2 = alpha, 1 + alpha, -2 * np.cos(w), 1 - alpha
        out = (b0 * v - b0 * x2 - a1 * y1 - a2 * y2) / a0
        x2, x1, y2, y1 = x1, v, y1, out
        y[i] = out
    return y


def partials(sec: float, freqs: list[float], taus: list[float], amps: list[float]) -> np.ndarray:
    """Struck metal or wood: sine partials, each dying away at its own rate."""
    t = t_of(sec)
    out = np.zeros_like(t)
    for f, tau, a in zip(freqs, taus, amps, strict=True):
        out += a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * np.exp(-t / tau)
    return out


def thud(sec: float, f0: float, f1: float, tau: float) -> np.ndarray:
    """A low body blow: a sine that drops in pitch from f0 to f1."""
    t = t_of(sec)
    f = f1 + (f0 - f1) * np.exp(-t / 0.03)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * decay(sec, tau, 0.001)


def place(into: np.ndarray, x: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(at * SR)
    n = min(len(x), len(into) - i)
    if n > 0:
        into[i:i + n] += gain * x[:n]


def hall(x: np.ndarray, wet: float = 0.16, sec: float = 0.7) -> np.ndarray:
    """A little stone-room reverb: the sound convolved with a short burst of dying noise."""
    ir = lowpass(noise(sec), 3500) * np.exp(-t_of(sec) / (sec / 5))
    ir[0] = 0
    n = len(x) + len(ir)
    size = 1 << (n - 1).bit_length()
    tail = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:n]
    tail /= (np.abs(tail).max() or 1)
    out = np.concatenate([x, np.zeros(len(ir))])
    return out + wet * tail * (np.abs(x).max() or 1)


def finish(x: np.ndarray, peak: float = 0.8, fade: float = 0.02) -> np.ndarray:
    x = x - x.mean()
    k = int(fade * SR)
    if k:
        x[-k:] *= np.linspace(1, 0, k)
    nz = np.nonzero(np.abs(x) > 1e-4 * (np.abs(x).max() or 1))[0]
    x = x[: (nz[-1] + 1) if len(nz) else len(x)]
    return x / (np.abs(x).max() or 1) * peak


# ---------- The sounds ----------
def dice() -> np.ndarray:
    """Dice thrown on a wooden table: a run of clicks that come closer together and quieter as they settle."""
    out = np.zeros(int(0.8 * SR))
    at, gap, g = 0.0, 0.075, 1.0
    for _ in range(11):
        click = bandpass(noise(0.04), rng.uniform(2200, 4200), 3) * decay(0.04, 0.004)
        tok = partials(0.04, [rng.uniform(1500, 2600), rng.uniform(3200, 4800)], [0.008, 0.005], [0.6, 0.3])
        place(out, click + tok, at, g)
        at += gap * rng.uniform(0.7, 1.3)
        gap *= 0.82
        g *= 0.83
    out += 0.08 * lowpass(noise(0.8), 500) * decay(0.8, 0.2, 0.01)    # the table under them
    return finish(hall(out, 0.1))


def swing() -> np.ndarray:
    """A blade cutting the air: noise through a band that sweeps up and down."""
    sec = 0.32
    t = t_of(sec)
    k = t / sec
    f = 350 + 1900 * np.sin(np.pi * k) ** 2
    env = np.sin(np.pi * np.minimum(1, k * 1.1)) ** 2
    return finish(bandpass(noise(sec), f, 2.2) * env, 0.55)


def hit() -> np.ndarray:
    """Steel on steel, with the weight of the blow under it."""
    sec = 1.0
    ring = partials(sec, [523, 1247, 1871, 2650, 3421, 4790, 6120],
                    [0.35, 0.28, 0.22, 0.16, 0.12, 0.08, 0.05], [1, 0.8, 0.7, 0.55, 0.45, 0.3, 0.2])
    crack = highpass(noise(sec), 2500) * decay(sec, 0.012)
    body = thud(sec, 160, 70, 0.09)
    return finish(hall(0.55 * ring + 0.7 * crack + 0.8 * body))


def block() -> np.ndarray:
    """A blow caught on a shield: a dull wooden knock with a short iron rim ring."""
    sec = 0.7
    wood = partials(sec, [210, 430, 690, 980], [0.05, 0.04, 0.03, 0.02], [1, 0.6, 0.4, 0.25])
    rim = partials(sec, [880, 1530, 2410], [0.12, 0.09, 0.06], [0.35, 0.25, 0.15])
    knock = lowpass(noise(sec), 1800) * decay(sec, 0.02)
    return finish(hall(wood + rim + 0.6 * knock + 0.7 * thud(sec, 140, 80, 0.07)))


def slay() -> np.ndarray:
    """A monster struck down: a heavy blow, then it crumbles."""
    out = np.zeros(int(1.1 * SR))
    place(out, thud(0.6, 120, 45, 0.18), 0)
    place(out, highpass(noise(0.05), 1500) * decay(0.05, 0.01), 0, 0.6)
    for _ in range(26):                                                  # the crumble: grit falling
        g = bandpass(noise(0.03), rng.uniform(600, 2400), 4) * decay(0.03, 0.006)
        place(out, g, rng.uniform(0.08, 0.8), rng.uniform(0.15, 0.5))
    out += 0.2 * lowpass(noise(1.1), 300) * decay(1.1, 0.3, 0.05)
    return finish(hall(out, 0.2))


def fall() -> np.ndarray:
    """A hero drops to the floor: a body thud and the clatter of kit."""
    out = np.zeros(int(1.0 * SR))
    place(out, thud(0.5, 110, 40, 0.15) + 0.5 * lowpass(noise(0.5), 600) * decay(0.5, 0.05), 0)
    for at in (0.12, 0.19, 0.31):
        place(out, partials(0.25, [rng.uniform(1200, 2000), rng.uniform(2600, 3800)], [0.05, 0.03], [0.5, 0.3]), at, 0.35)
    return finish(hall(out, 0.22))


def step(i: int) -> np.ndarray:
    """A booted foot on flagstones (three of them, so a walk does not sound like a metronome)."""
    sec = 0.18
    heel = lowpass(noise(sec), 900 + 200 * i) * decay(sec, 0.018)
    grit = highpass(noise(sec), 3000) * decay(sec, 0.01) * 0.25
    out = np.zeros(int(0.22 * SR))
    place(out, heel + grit + 0.4 * thud(sec, 140, 90, 0.025), 0)
    place(out, 0.35 * lowpass(noise(0.06), 1400) * decay(0.06, 0.012), 0.035 + 0.01 * i)  # the toe
    return finish(hall(out, 0.08, 0.4), 0.5)


def door() -> np.ndarray:
    """A heavy door creaks open on old hinges and bumps the wall."""
    sec = 1.3
    t = t_of(sec)
    # The creak is stick-slip: a train of tiny clicks whose rate wanders, rung through the wood's resonances.
    wander = 8 * rng.standard_normal(len(t)).cumsum() / 400
    rate = 55 + 35 * np.sin(2 * np.pi * 0.9 * t) + 12 * np.sin(2 * np.pi * 3.7 * t) + wander
    phase = np.cumsum(np.maximum(20, rate)) / SR
    clicks = (np.diff(np.floor(phase), prepend=0) > 0).astype(float)
    pulses = np.convolve(clicks, np.exp(-np.arange(80) / 12), "same")
    env = np.clip(t / 0.08, 0, 1) * np.clip((1.05 - t) / 0.2, 0, 1)
    creak = sum(bandpass(pulses, f, 9) * a for f, a in ((420, 1), (910, 0.7), (1650, 0.45), (2600, 0.2))) * env
    out = np.concatenate([creak, np.zeros(int(0.4 * SR))])
    place(out, thud(0.4, 120, 60, 0.07) + 0.3 * lowpass(noise(0.4), 900) * decay(0.4, 0.03), 1.08, 0.9)
    return finish(hall(out, 0.2))


def shot() -> np.ndarray:
    """A bowstring or crossbow released: a low twang and the bolt hissing away."""
    sec = 0.5
    t = t_of(sec)
    f = 95 + 60 * np.exp(-t / 0.02)
    twang = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * decay(sec, 0.07, 0.001)
    twang = lowpass(twang, 1200)
    hiss = bandpass(noise(sec), 2800, 1.5) * decay(sec, 0.12, 0.03) * 0.4
    return finish(hall(twang + hiss, 0.12))


def trap() -> np.ndarray:
    """A trap goes off: an iron snap, then stone grinding and settling."""
    out = np.zeros(int(1.1 * SR))
    snap = partials(0.4, [740, 1630, 2950], [0.08, 0.05, 0.03], [1, 0.6, 0.4])
    place(out, snap + highpass(noise(0.4), 2000) * decay(0.4, 0.01), 0)
    grind = bandpass(noise(0.7), 350, 1.2) * np.sin(np.pi * t_of(0.7) / 0.7) ** 2
    place(out, grind, 0.1, 0.7)
    place(out, thud(0.4, 100, 45, 0.12), 0.75, 0.8)
    return finish(hall(out, 0.22))


def click() -> np.ndarray:
    """A hotbar slot pressed (the 3D HUD, issue #200): a soft wooden tock with a little iron in it, short and quiet."""
    sec = 0.12
    tock = partials(sec, [620, 1340, 2450], [0.018, 0.012, 0.007], [1, 0.45, 0.2])
    tap = highpass(noise(sec), 2500) * decay(sec, 0.004) * 0.25
    return finish(tock + tap, peak=0.5, fade=0.01)


SOUNDS = {
    "dice": dice, "swing": swing, "hit": hit, "block": block, "slay": slay, "fall": fall,
    "step1": lambda: step(0), "step2": lambda: step(1), "step3": lambda: step(2),
    "door": door, "shot": shot, "trap": trap, "click": click,
}


def main(names: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in names or list(SOUNDS):
        x = SOUNDS[name]()
        path = OUT / f"{name}.ogg"
        sf.write(path, x.astype(np.float32), SR, format="OGG", subtype="VORBIS")
        print(f"{path.name:10} {len(x) / SR:4.2f} s  {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1:])
