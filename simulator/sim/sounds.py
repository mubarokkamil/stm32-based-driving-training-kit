"""Generates the simulator's sound effects as .wav files (no downloads needed)."""
import math
import os
import random
import struct
import wave

RATE = 22050


def _write(path, samples):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, s)) * 30000)) for s in samples))


def _engine():
    # 0.5 s loop, firing frequency 40 Hz (= 1200 rpm for a 4-cylinder)
    n = RATE // 2
    rnd = random.Random(1)
    out = []
    f = 40.0
    harm = [(1, 0.55), (2, 0.45), (3, 0.25), (4, 0.22), (6, 0.12), (8, 0.08), (0.5, 0.25)]
    for i in range(n):
        t = i / RATE
        s = sum(a * math.sin(2 * math.pi * f * k * t + k) for k, a in harm)
        s += 0.08 * (rnd.random() * 2 - 1)
        out.append(s * 0.45)
    return out


def _tone(freqs, dur, decay=6.0, vol=0.5, square=False):
    out = []
    for i in range(int(RATE * dur)):
        t = i / RATE
        s = 0.0
        for f in freqs:
            v = math.sin(2 * math.pi * f * t)
            s += (1 if v > 0 else -1) * 0.5 if square else v
        out.append(vol * s / len(freqs) * math.exp(-decay * t))
    return out


def _tick():
    rnd = random.Random(2)
    return [0.6 * (rnd.random() * 2 - 1) * math.exp(-t / 0.004) for t in (i / RATE for i in range(int(RATE * 0.03)))]


def _noise(dur, vol, decay, ring=0.0, seed=3):
    rnd = random.Random(seed)
    out = []
    for i in range(int(RATE * dur)):
        t = i / RATE
        s = rnd.random() * 2 - 1
        if ring:
            s = 0.5 * s + 0.5 * math.sin(2 * math.pi * ring * t) * (rnd.random() > 0.5)
        out.append(vol * s * math.exp(-decay * t))
    return out


def _stall():
    out = []
    for i in range(int(RATE * 0.9)):
        t = i / RATE
        f = 30 * (1 - t)
        s = math.sin(2 * math.pi * f * t) * (0.6 + 0.4 * math.sin(2 * math.pi * 7 * t))
        out.append(0.6 * s * math.exp(-3 * t))
    return out


def _starter():
    out = []
    for i in range(int(RATE * 0.7)):
        t = i / RATE
        s = math.sin(2 * math.pi * 18 * t) * math.sin(2 * math.pi * 180 * t)
        out.append(0.35 * s)
    return out


SOUNDS = {
    'engine.wav': _engine,
    'tick.wav': _tick,
    'ding.wav': lambda: _tone([880, 1320], 0.5, decay=5, vol=0.35),
    'fault.wav': lambda: _tone([180, 190], 0.35, decay=4, vol=0.4, square=True),
    'stall.wav': _stall,
    'grind.wav': lambda: _noise(0.45, 0.5, 4, ring=1800),
    'horn.wav': lambda: _tone([400, 500], 0.5, decay=0, vol=0.4, square=True),
    'start.wav': _starter,
    'finish.wav': lambda: _tone([523, 659, 784], 1.2, decay=2.5, vol=0.4),
    'crash.wav': lambda: _noise(0.6, 0.8, 6, seed=5),
}


def ensure_sounds(folder):
    os.makedirs(folder, exist_ok=True)
    for name, fn in SOUNDS.items():
        p = os.path.join(folder, name)
        if not os.path.exists(p):
            _write(p, fn())
    return folder
