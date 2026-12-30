"""시상식 음악과 효과음. 악기 소리도 곡도 모두 계산으로 만든다. python3.13 sound.py <내보낼 폴더>

반복 곡은 앞뒤에 한 조각씩 더 이어 붙여, 화면이 그 안쪽만 되풀이해도 끊기지 않게 한다(EDGE초).
"""

import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

RATE = 48000
EDGE = 0.5
rng = np.random.default_rng(12)
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(note: str) -> float:
    step = NAMES[note[0]] + note.count("#") - note.count("b")
    return 440 * 2 ** ((step - 9) / 12 + int(note[-1]) - 4)


def clock(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * RATE)) / RATE


def wave(f: float, shape) -> np.ndarray:
    """배음의 세기로 만든 한 주기."""
    k = np.arange(1, max(2, int(min(16000 / f, 90))))
    parts = np.zeros(2049, complex)
    parts[k] = shape(k, k * f) * np.exp(1j * rng.random(len(k)) * math.tau)
    table = np.fft.irfft(parts, 4096)
    return table / np.abs(table).max()


def sing(table: np.ndarray, pitch: np.ndarray) -> np.ndarray:
    place = (np.cumsum(pitch) / RATE + rng.random()) % 1 * 4096
    low = place.astype(int)
    return table[low] + (table[(low + 1) % 4096] - table[low]) * (place - low)


def hold(t: np.ndarray, length: float, rise: float, fall: float) -> np.ndarray:
    return np.clip(t / rise, 0, 1) ** 1.4 * np.clip((length + fall - t) / fall, 0, 1) ** 1.6


class Mix:
    def __init__(self, seconds: float) -> None:
        self.dry = np.zeros((int(seconds * RATE), 2))
        self.wet = np.zeros_like(self.dry)

    def add(self, at: float, sound: np.ndarray, loud: float = 1, pan: float = 0, hall: float = 0.35) -> None:
        start = int(at * RATE)
        sound = sound[: max(0, len(self.dry) - start)]
        both = sound[:, None] * loud * np.array([math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)]) * 1.414
        self.dry[start : start + len(sound)] += both
        self.wet[start : start + len(sound)] += both * hall

    def finish(self, size: float = 2.6, loop: bool = False, peak: float = 0.8) -> np.ndarray:
        t = clock(size * 1.4)
        room = rng.normal(0, 1, (len(t), 2)) * np.exp(-6.9 * t / size)[:, None]
        soft, bright = (signal.sosfilt(signal.butter(2, f, output="sos", fs=RATE), room, axis=0) for f in (1800, 7000))
        room = bright * np.exp(-t * 5)[:, None] + soft
        room = np.vstack([np.zeros((int(0.022 * RATE), 2)), room]) / np.sqrt((room**2).sum(0))
        n = len(self.dry)
        full = np.vstack([self.dry, np.zeros((len(room), 2))])
        wet = np.stack([signal.fftconvolve(self.wet[:, c], room[:, c]) for c in (0, 1)], 1)[: len(full)]
        full[: len(wet)] += wet * 1.5
        if loop:  # 울림의 꼬리를 처음으로 되돌린다.
            tail = full[n:]
            full = full[:n]
            for start in range(0, len(tail), n):
                piece = tail[start : start + n]
                full[: len(piece)] += piece
        full = signal.sosfilt(signal.butter(2, 28, "highpass", output="sos", fs=RATE), full, axis=0)
        return np.tanh(full / np.abs(full).max() * 1.25) / math.tanh(1.25) * peak


def strings(f: float, length: float, soft: float = 0.35, bright: float = 2600) -> np.ndarray:
    t = clock(length + 0.9)
    table = wave(f, lambda k, h: 1 / k * np.exp(-h / bright) * (1 + 0.5 * np.exp(-(((h - 1200) / 500) ** 2))))
    voices = [sing(table, f * (1 + rng.normal(0, 0.0028) + 0.0032 * np.sin(math.tau * (rng.uniform(4.8, 6) * t + rng.random())) * np.clip(t / 0.6, 0, 1))) for _ in range(6)]
    return sum(voices) / 6 * hold(t, length, soft, 0.8)


def brass(f: float, length: float, power: float = 1, rise: float = 0.09) -> np.ndarray:
    t = clock(length + 0.35)
    shape = hold(t, length, rise, 0.3) * (0.80 + 0.20 * np.exp(-t * 3) + 0.16 * np.clip(t / max(length, 0.5), 0, 1))
    dark, light = wave(f, lambda k, h: np.exp(-h / 520)), wave(f, lambda k, h: np.exp(-h / 1900) * (1 + 0.8 * np.exp(-(((h - 1100) / 420) ** 2))))
    out = 0
    for _ in range(3):
        pitch = f * (1 + rng.normal(0, 0.0016) - 0.012 * np.exp(-t * 26) + 0.0022 * np.sin(math.tau * 5.1 * t + rng.random() * 6) * np.clip((t - 0.35) / 0.5, 0, 1))
        state = rng.bit_generator.state
        a = sing(dark, pitch)
        rng.bit_generator.state = state
        out = out + a + (sing(light, pitch) - a) * np.clip(shape * power, 0, 1) ** 1.5
    return out / 3 * shape


def choir(f: float, length: float, rise: float = 0.5) -> np.ndarray:
    t = clock(length + 1.0)
    mouth = lambda k, h: 1 / k**0.7 * (np.exp(-(((h - 720) / 190) ** 2)) + 0.55 * np.exp(-(((h - 1150) / 210) ** 2)) + 0.16 * np.exp(-(((h - 2750) / 420) ** 2)) + 0.10 * np.exp(-h / 900))  # noqa: E731
    table = wave(f, mouth)
    voices = [sing(table, f * (1 + rng.normal(0, 0.005) + 0.006 * np.sin(math.tau * (rng.uniform(4.6, 5.8) * t + rng.random())) * np.clip(t / 0.7, 0, 1))) for _ in range(9)]
    breath = signal.sosfilt(signal.butter(2, (900, 3800), "bandpass", output="sos", fs=RATE), rng.normal(0, 0.05, len(t)))
    return (sum(voices) / 5 + breath * 0.5) * hold(t, length, rise, 0.9)


def timpani(f: float, loud: float = 1) -> np.ndarray:
    t = clock(2.4)
    skin = sum(a * np.sin(math.tau * f * r * t * (1 + 0.012 * np.exp(-t * 30)) + r) * np.exp(-t * d) for r, a, d in ((1, 1, 2.3), (1.5, 0.55, 3.4), (1.98, 0.34, 4.6), (2.44, 0.2, 6)))
    thump = signal.sosfilt(signal.butter(2, 900, output="sos", fs=RATE), rng.normal(0, 1, len(t))) * np.exp(-t * 55)
    return (skin * np.clip(t / 0.002, 0, 1) + thump * 1.2) * loud


def roll(f: float, length: float, start: float = 0.15, end: float = 1) -> np.ndarray:
    out = np.zeros(int((length + 2.5) * RATE))
    at, n = 0.0, 0
    while at < length:
        hit = timpani(f, (start + (end - start) * (at / length) ** 1.6) * rng.uniform(0.85, 1) * 0.5)
        spot = int(at * RATE)
        out[spot : spot + len(hit)] += hit[: len(out) - spot]
        at += 0.062 + rng.uniform(-0.004, 0.004)
        n += 1
    return out


def cymbal(length: float, swell: bool = False) -> np.ndarray:
    t = clock(length)
    noise = signal.sosfilt(signal.butter(2, (3200, 15000), "bandpass", output="sos", fs=RATE), rng.normal(0, 1, len(t)))
    metal = sum(np.sin(math.tau * f * t + f) for f in rng.uniform(2600, 9000, 24)) / 24
    body = noise * 0.7 + metal * 0.5
    return body * ((t / length) ** 3.2 * np.clip((length - t) / 0.05, 0, 1) if swell else np.exp(-t * 3.4 / length * 1.6) * np.clip(t / 0.003, 0, 1))


def pluck(f: float, ring: float = 1.6, bright: float = 0.62) -> np.ndarray:
    t = clock(ring)
    return sum(bright ** (k - 1) * np.sin(math.tau * f * k * (1 + 0.00025 * k * k) * t) * np.exp(-t * (2.2 + 1.5 * k) / ring * 1.4) for k in range(1, 9) if f * k < 15000) * np.clip(t / 0.003, 0, 1) * 0.6


def bell(f: float, ring: float = 2.2) -> np.ndarray:
    t = clock(ring)
    return sum(a * np.sin(math.tau * f * r * t) * np.exp(-t * d / ring) for r, a, d in ((1, 1, 4), (2.76, 0.42, 7), (5.4, 0.18, 12), (8.9, 0.06, 18)) if f * r < 17000) * np.clip(t / 0.002, 0, 1)


def noise_hit(low: float, high: float, fade: float) -> np.ndarray:
    t = clock(fade * 6)
    return signal.sosfilt(signal.butter(2, (low, high), "bandpass", output="sos", fs=RATE), rng.normal(0, 1, len(t))) * np.exp(-t / fade)


def chord(mix: Mix, player, notes: str, at: float, length: float, loud: float, spread: float = 0.6, hall: float = 0.4, **how) -> None:
    all_ = notes.split()
    for i, note in enumerate(all_):
        mix.add(at, player(hz(note), length, **how), loud / len(all_) ** 0.6, spread * (2 * i / max(1, len(all_) - 1) - 1), hall)


# ---- 영화 ----
def movie_open() -> np.ndarray:
    m = Mix(13.6)
    parts = ((0.0, 2.2, "D2 A2 D3 F3 A3 E4"), (2.2, 2.2, "Bb1 F2 Bb2 D3 F3 D4"), (4.4, 1.2, "F2 C3 F3 A3 C4 F4"), (5.6, 1.3, "G2 D3 G3 B3 D4 G4"), (6.9, 0.6, "A2 E3 A3 D4 E4 A4"), (7.6, 0.6, "A2 E3 A3 C#4 E4 A4"), (8.3, 3.6, "D2 A2 D3 A3 D4 F#4 A4 D5"))
    for n, (at, length, notes) in enumerate(parts):
        chord(m, strings, notes, at, length, 0.42 + n * 0.09, soft=0.9 if n == 0 else 0.25, bright=1500 + 420 * n)
    for at, length, note, loud in ((2.2, 1.0, "D4", 0.30), (3.3, 0.5, "F4", 0.32), (3.85, 0.5, "G4", 0.34), (4.4, 1.1, "A4", 0.40), (5.6, 0.6, "B4", 0.44), (6.25, 0.6, "D5", 0.46), (6.9, 1.3, "E5", 0.50), (8.3, 0.55, "F#5", 0.55), (8.9, 2.6, "A5", 0.50)):
        m.add(at, brass(hz(note) / 2, length, 0.55 + loud), loud, -0.25, 0.5)
        if at > 4:
            m.add(at, brass(hz(note), length, 0.6 + loud), loud * 0.55, 0.2, 0.5)
    chord(m, brass, "G2 D3 B3", 5.6, 1.2, 0.42, power=0.7)
    chord(m, brass, "A2 E3 D4", 6.9, 0.7, 0.48, power=0.8)
    chord(m, brass, "A2 E3 C#4", 7.6, 0.65, 0.52, power=0.9)
    chord(m, brass, "D2 A2 D3 F#3 A3 D4", 8.3, 3.1, 0.95, power=1.1)
    chord(m, choir, "D4 F4 A4", 2.2, 2.1, 0.10)
    chord(m, choir, "G3 D4 G4 B4", 5.5, 1.4, 0.26)
    chord(m, choir, "A3 E4 A4", 6.9, 0.7, 0.28)
    chord(m, choir, "A3 E4 A4 C#5", 7.6, 0.7, 0.34, rise=0.2)
    chord(m, choir, "D4 A4 D5 F#5", 8.25, 3.3, 0.55, rise=0.15)
    figure = {4.4: "F4 A4 C5 A4", 5.6: "G4 B4 D5 B4", 6.9: "A4 D5 E5 D5 A4 C#5 E5 C#5"}
    for start, notes in figure.items():  # 현의 잰걸음
        end = {4.4: 5.6, 5.6: 6.9, 6.9: 8.25}[start]
        step = (end - start) / 8
        for i in range(8):
            m.add(start + i * step, strings(hz((notes.split() * 2)[i]), step * 0.7, soft=0.02, bright=3600)[: int(0.5 * RATE)], 0.10 + start * 0.012, 0.4 if i % 2 else -0.4)
    for at, note, loud in ((2.2, "D2", 0.35), (4.4, "F2", 0.42), (5.6, "G2", 0.5), (6.9, "A2", 0.55), (8.3, "D2", 1.0), (8.72, "A2", 0.5), (9.14, "D2", 0.7)):
        m.add(at, timpani(hz(note)), loud * 0.72, 0.1, 0.5)
    m.add(6.9, roll(hz("A2"), 1.35, 0.08, 0.75), 0.5, 0.1, 0.4)
    m.add(6.0, cymbal(2.3, swell=True), 0.16)
    m.add(8.3, cymbal(4.2), 0.26, 0.2)
    for i, note in enumerate("D5 F#5 A5 D6 F#6 A6 D7".split()):
        m.add(8.3 + i * 0.07, pluck(hz(note), 2.2), 0.13, i / 4 - 0.8, 0.6)
    return m.finish(3.2)


def movie_loop() -> np.ndarray:
    bar, bars = 3.0, ("D3 A3 D4 F#4", "C#3 A3 C#4 E4", "B2 F#3 B3 D4", "G2 D3 B3 D4", "F#2 D3 A3 D4", "E2 B2 G3 D4", "A2 E3 G3 D4", "A2 E3 G3 C#4")
    tune = ((0, 2, "F#5"), (2, 1, "E5"), (3, 3, "C#5"), (6, 2, "D5"), (8, 1, "F#5"), (9, 3, "B4"), (12, 2, "A5"), (14, 1, "F#5"), (15, 2, "G5"), (17, 1, "E5"), (18, 3, "D5"), (21, 2, "C#5"), (23, 1, "E5"))
    m = Mix(bar * 8)
    for n, notes in enumerate(bars):
        chord(m, strings, notes, n * bar, bar - 0.1, 0.42, soft=0.7, bright=1300)
        chord(m, choir, " ".join(notes.split()[1:]), n * bar, bar - 0.2, 0.09, rise=1.0)
        climb = notes.split()[:1] + notes.split()[1:] + [notes.split()[2], notes.split()[3]]
        for i, k in enumerate((0, 1, 2, 3, 2, 3, 2, 1)):
            note = climb[k]
            m.add(n * bar + i * bar / 8, pluck(hz(note) * 2, 2.0, 0.5), 0.085, math.sin(i) * 0.6, 0.6)
    for at, length, note in tune:
        m.add(at, strings(hz(note), length * 0.94, soft=0.35, bright=1900), 0.12, 0.25, 0.7)
        m.add(at, brass(hz(note) / 2, length * 0.9, 0.35, rise=0.2), 0.10, -0.3, 0.7)
    return m.finish(3.0, loop=True, peak=0.62)


def movie_announce() -> np.ndarray:
    m = Mix(3.6)
    for i, note in enumerate("A3 D4 E4 A4 D5 E5 A5 D6".split()):
        m.add(i * 0.055, pluck(hz(note), 1.8), 0.2, i / 5 - 0.7, 0.6)
    m.add(0.35, brass(hz("A3"), 0.5, 0.5), 0.34, -0.2, 0.6)
    m.add(0.88, brass(hz("D4"), 1.5, 0.6), 0.38, -0.2, 0.6)
    chord(m, brass, "D3 A3", 0.88, 1.5, 0.22, power=0.4)
    m.add(0.88, timpani(hz("D2")), 0.4, 0.1, 0.5)
    return m.finish(2.6, peak=0.6)


def movie_reveal() -> np.ndarray:
    m = Mix(5.4)
    m.add(0, roll(hz("A2"), 1.0, 0.12, 0.8), 0.62, 0.1)
    m.add(0, cymbal(1.05, swell=True), 0.16)
    chord(m, strings, "A3 E4 A4 C#5", 0, 0.98, 0.3, soft=0.7, bright=2600)
    chord(m, brass, "D3 A3 D4 F#4 A4", 1.0, 0.42, 0.8, power=1)
    chord(m, brass, "G3 B3 D4 G4 B4", 1.5, 0.42, 0.75, power=1)
    chord(m, brass, "D3 A3 D4 F#4 A4 D5", 2.0, 2.0, 0.95, power=1.1)
    chord(m, choir, "D4 A4 D5", 1.0, 0.45, 0.36, rise=0.08)
    chord(m, choir, "D4 F#4 A4 D5", 2.0, 2.0, 0.44, rise=0.1)
    chord(m, strings, "D2 D3 A3 D5", 1.0, 0.45, 0.5, soft=0.05, bright=3000)
    chord(m, strings, "D2 D3 A3 F#4 D5", 2.0, 2.1, 0.6, soft=0.05, bright=3000)
    for at, note, loud in ((1.0, "D2", 1.0), (1.5, "G2", 0.6), (2.0, "D2", 0.9)):
        m.add(at, timpani(hz(note)), loud * 0.7, 0.1, 0.5)
    m.add(1.0, cymbal(3.6), 0.24, 0.2)
    for i, note in enumerate("A5 D6 F#6 A6 D7".split()):
        m.add(1.0 + i * 0.06, bell(hz(note), 1.8), 0.05, i / 3 - 0.7, 0.7)
    return m.finish(2.8)


def movie_end() -> np.ndarray:
    m = Mix(9.6)
    m.add(0, cymbal(3.6), 0.2, -0.2)
    for at, length, low, high in ((0, 1.15, "G2 D3 G3 B3 D4", "G4 B4 D5"), (1.2, 1.15, "A2 E3 A3 C#4 E4", "A4 C#5 E5"), (2.4, 1.05, "B2 F#3 B3 D4 F#4", "B4 D5 F#5"), (3.5, 1.2, "G2 D3 B3 D4 G4", "B4 D5 G5"), (4.75, 3.4, "D2 A2 D3 A3 D4 F#4", "A4 D5 F#5 A5")):
        chord(m, strings, low + " " + high, at, length, 0.85, soft=0.1, bright=3000)
        chord(m, brass, low, at, length * 0.95, 0.75, power=0.95)
        chord(m, choir, high, at, length, 0.36, rise=0.15)
        m.add(at, timpani(hz(low.split()[0])), 0.55, 0.1, 0.5)
    for at, length, note in ((0, 0.75, "B4"), (0.8, 0.35, "D5"), (1.2, 1.1, "E5"), (2.4, 0.7, "F#5"), (3.1, 0.35, "A5"), (3.5, 1.15, "G5"), (4.75, 3.2, "F#5")):
        m.add(at, brass(hz(note), length, 1), 0.36, 0.2, 0.5)
        m.add(at, bell(hz(note) * 2, 2.4), 0.05, 0.4, 0.8)
    m.add(3.7, roll(hz("A2"), 1.05, 0.1, 0.8), 0.45, 0.1)
    m.add(4.75, cymbal(4.6), 0.28, 0.2)
    for i, note in enumerate("D5 F#5 A5 D6 F#6 A6 D7".split()):
        m.add(4.75 + i * 0.07, pluck(hz(note), 2.4), 0.12, i / 4 - 0.8, 0.6)
    return m.finish(3.4)


# ---- 캐릭터 ----
def friends_band(m: Mix, start: float, beat: float, chords: list[str], tune: list, calm: float = 1) -> None:
    """통통 튀는 반주와 가락. chords는 두 박자마다 하나, tune은 (박, 길이, 음)."""
    for n, notes in enumerate(chords):
        at = start + n * beat * 2
        low, *rest = notes.split()
        m.add(at, pluck(hz(low), 0.9, 0.35), 0.42 * calm, -0.1, 0.12)
        for off in (0.5, 1.0, 1.5):
            for i, note in enumerate(rest):
                m.add(at + off * beat + i * 0.009, pluck(hz(note), 0.55, 0.55), (0.13 if off != 1.0 else 0.17) * calm, 0.35, 0.18)
        m.add(at + beat, noise_hit(1100, 5200, 0.035), 0.16 * calm, 0.1, 0.2)
        for k in range(4):
            m.add(at + k * beat / 2, noise_hit(6500, 14000, 0.014), 0.05 * calm, -0.4, 0.05)
    for at, length, note in tune:
        m.add(start + at * beat, bell(hz(note), 0.7 + 0.4 * length), 0.20, 0.12, 0.3)
        m.add(start + at * beat, pluck(hz(note) / 2, 0.8, 0.45), 0.16, -0.15, 0.2)


def friends_open() -> np.ndarray:
    m, beat = Mix(9.6), 0.5
    friends_band(m, 0, beat, "C3 E4 G4 C5|F2 F4 A4 C5|G2 D4 G4 B4|C3 E4 G4 C5|A2 E4 A4 C5|F2 F4 A4 C5|G2 D4 G4 B4|C3 E4 G4 C5".split("|"), [(0, 1, "G5"), (1, 0.5, "E5"), (1.5, 0.5, "G5"), (2, 1, "A5"), (3, 0.5, "C6"), (3.5, 0.5, "A5"), (4, 0.5, "G5"), (4.5, 0.5, "A5"), (5, 1, "B5"), (6, 2, "C6"),
        (8, 1, "E5"), (9, 0.5, "C5"), (9.5, 0.5, "E5"), (10, 1, "F5"), (11, 0.5, "A5"), (11.5, 0.5, "F5"), (12, 0.5, "G5"), (12.5, 0.5, "A5"), (13, 1, "B5"), (14, 2, "C6")])
    for i, note in enumerate("C6 E6 G6 C7".split()):
        for at in (3.0, 7.0):
            m.add(at + i * 0.06, bell(hz(note), 1.4), 0.07, i / 3 - 0.5, 0.4)
    return m.finish(1.1, peak=0.75)


def friends_loop() -> np.ndarray:
    m, beat = Mix(16.0), 0.5
    friends_band(m, 0, beat, "C3 E4 G4 C5|A2 E4 A4 C5|F2 F4 A4 C5|G2 D4 G4 B4|C3 E4 G4 C5|E3 E4 G4 B4|F2 F4 A4 C5|G2 D4 F4 B4|A2 E4 A4 C5|E3 E4 G4 B4|F2 F4 A4 C5|C3 E4 G4 C5|D3 D4 F4 A4|G2 D4 F4 B4|C3 E4 G4 C5|G2 D4 F4 B4".split("|"),
        [(0, 1, "E5"), (1, 1, "G5"), (2, 1.5, "A5"), (3.5, 0.5, "G5"), (4, 1, "F5"), (5, 1, "A5"), (6, 2, "G5"), (8, 1, "E5"), (9, 1, "C5"), (10, 1.5, "B4"), (11.5, 0.5, "D5"), (12, 1, "C5"), (13, 0.5, "D5"), (13.5, 0.5, "E5"), (14, 2, "D5"), (16, 1, "A5"), (17, 0.5, "G5"), (17.5, 0.5, "A5"), (18, 1.5, "B5"), (19.5, 0.5, "G5"), (20, 1, "A5"), (21, 1, "F5"), (22, 2, "E5"), (24, 1, "F5"), (25, 0.5, "E5"), (25.5, 0.5, "D5"), (26, 1, "G5"), (27, 1, "F5"), (28, 2.5, "E5"), (31, 0.5, "D5"), (31.5, 0.5, "D5")], 0.8)
    return m.finish(1.0, loop=True, peak=0.55)


def friends_announce() -> np.ndarray:
    m = Mix(1.6)
    for i, note in enumerate("G4 C5 E5 G5".split()):
        m.add(i * 0.11, bell(hz(note), 1.0), 0.3, i / 4 - 0.4, 0.3)
        m.add(i * 0.11, pluck(hz(note) / 2, 0.8), 0.25, 0, 0.2)
    return m.finish(1.0, peak=0.6)


def friends_reveal() -> np.ndarray:
    m = Mix(3.6)
    for i in range(18):
        m.add(i * 0.055, noise_hit(220, 2600, 0.03), 0.10 + 0.018 * i, 0, 0.1)
    for at, notes in ((1.0, "C4 E4 G4 C5"), (1.25, "C4 E4 G4 C5"), (1.5, "F4 A4 C5 F5"), (1.75, "G4 B4 D5 G5"), (2.0, "C4 G4 C5 E5 G5 C6")):
        for note in notes.split():
            m.add(at, pluck(hz(note), 1.2, 0.6), 0.2, rng.uniform(-0.5, 0.5), 0.25)
            m.add(at, bell(hz(note) * 2, 1.0), 0.06, rng.uniform(-0.5, 0.5), 0.3)
    m.add(1.0, cymbal(1.4), 0.12)
    m.add(2.0, cymbal(1.6), 0.14)
    return m.finish(1.2, peak=0.8)


def friends_end() -> np.ndarray:
    m, beat = Mix(6.0), 0.44
    friends_band(m, 0, beat, ["F2 F4 A4 C5", "G2 D4 G4 B4", "E3 E4 G4 C5", "A2 E4 A4 C5", "G2 D4 G4 B4"], [(0, 0.5, "A5"), (0.5, 0.5, "A5"), (1, 1, "C6"), (2, 0.5, "B5"), (2.5, 0.5, "B5"), (3, 1, "D6"), (4, 1, "C6"), (5, 1, "G5"), (6, 0.5, "A5"), (6.5, 0.5, "C6"), (7, 1, "E6"), (8, 1, "D6"), (9, 1, "B5")])
    for note in "C3 G3 C4 E4 G4 C5 E5 C6".split():
        m.add(10 * beat, pluck(hz(note), 1.8, 0.6), 0.22, rng.uniform(-0.6, 0.6), 0.3)
    m.add(10 * beat, cymbal(1.6), 0.14)
    return m.finish(1.3, peak=0.8)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for work in (movie_open, movie_loop, movie_announce, movie_reveal, movie_end, friends_open, friends_loop, friends_announce, friends_reveal, friends_end):
        name = work.__name__.replace("_", "-")
        sound = work()
        if name.endswith("loop"):
            edge = int(EDGE * RATE)
            sound = np.vstack([sound[-edge:], sound, sound[:edge]])
        else:  # 들리지 않는 꼬리를 자른다.
            loud = np.flatnonzero(np.abs(sound).max(1) > 0.0012)
            sound = sound[: loud[-1] + 1] * np.clip((loud[-1] - np.arange(loud[-1] + 1)) / (0.3 * RATE), 0, 1)[:, None]
        with tempfile.NamedTemporaryFile(suffix=".wav") as wav:
            wavfile.write(wav.name, RATE, (np.clip(sound, -1, 1) * 32767).astype("<i2"))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav.name, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(folder / f"{name}.m4a")], check=True)
        print(name, round(len(sound) / RATE, 2), "초", flush=True)
