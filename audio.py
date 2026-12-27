"""30 s stereo score and effects, synthesised from scratch (no samples)."""
import wave
import numpy as np

SR, DUR = 48000, 30.0
t = np.arange(int(SR * DUR)) / SR
rng = np.random.default_rng(7)


def noise_band(lo, hi):
    spec = np.fft.rfft(rng.standard_normal(t.size))
    f = np.fft.rfftfreq(t.size, 1 / SR)
    spec *= np.exp(-((np.log(f + 1) - np.log((lo * hi) ** 0.5)) / np.log(hi / lo)) ** 2 * 3)
    x = np.fft.irfft(spec, t.size)
    return x / np.abs(x).max()


def env(start, rise, fall):
    x = t - start
    return np.where(x < 0, 0, np.where(x < rise, x / rise, np.exp(-(x - rise) / fall)))


L, R = np.zeros_like(t), np.zeros_like(t)
for i, f in enumerate((55.0, 82.41, 110.0, 164.81, 220.0)):  # slow A drone, detuned per ear
    swell = 0.55 + 0.45 * np.sin(2 * np.pi * t / (11 + 3 * i) + i)
    amp = 0.16 / (1 + i * 0.7)
    L += amp * swell * np.sin(2 * np.pi * (f - 0.13 * (i + 1)) * t)
    R += amp * swell * np.sin(2 * np.pi * (f + 0.13 * (i + 1)) * t)
for ch, phase in ((L, 0.0), (R, 2.1)):  # wind
    ch += noise_band(150, 900) * 0.10 * (0.6 + 0.4 * np.sin(2 * np.pi * t / 7.3 + phase))
for start, gain in ((0.05, 0.5), (9.0, 0.22), (15.0, 0.3), (27.0, 0.55)):  # low hits on key cuts
    hit = gain * np.sin(2 * np.pi * 42 * t) * env(start, 0.02, 0.9)
    L += hit; R += hit
pan = np.clip((t - 15.0) / 3.0, 0, 1)  # skiff pass, shot 6, left to right
whoosh = (noise_band(200, 2500) * 0.45 + 0.12 * np.sin(2 * np.pi * (130 * t - 6 * np.clip(t - 16.5, 0, None) ** 2)))
whoosh *= np.exp(-((t - 16.6) / 0.85) ** 2)
L += whoosh * np.cos(pan * np.pi / 2); R += whoosh * np.sin(pan * np.pi / 2)

out = np.stack([L, R], 1) * np.minimum(1, np.minimum(t / 1.0, (DUR - t) / 1.5))[:, None]
out = (out / np.abs(out).max() * 0.85 * 32767).astype("<i2")
with wave.open("audio.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(out.tobytes())
