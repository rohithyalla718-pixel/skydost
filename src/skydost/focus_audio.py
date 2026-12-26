"""Per-turn noise estimate and pitch-change warning. No speaker identification.

RC25 fix: real logs showed calibration capturing early user speech (threshold
1456-3500 RMS) and spectral subtraction wiping out speech frequencies. During
calibration (first 3 frames), detect harmonic/peaked speech-band energy
(280-3600 Hz, low spectral flatness) versus flat broadband fan/static noise.
When early speech lands in calibration, protect speech frequencies and pass
clean raw audio to STT; otherwise apply full noise suppression as before."""
import numpy as np


class Focus:
    def __init__(self):
        self.background = []
        self.levels = []
        self.pitch = []
        self.changed = False
        self.speech_polluted = False
        self.window = np.hanning(400)
        self._low_bins = 7  # 0..240 Hz @ 16 kHz / 400

    def process(self, chunk):
        x = np.frombuffer(chunk, dtype='<i2').astype(float)
        padded = np.pad(x, 200, mode='reflect')
        frames = np.lib.stride_tricks.sliding_window_view(padded, 400)[::200]
        spec = np.fft.rfft(frames * self.window)
        mag = np.abs(spec)
        rms = float(np.sqrt(np.mean(x * x)))
        if len(self.background) < 3:
            med_mag = np.median(mag, axis=0)
            self.background.append(med_mag)
            self.levels.append(rms)
            band = med_mag[self._low_bins:90] + 1e-6
            total_e = float(np.sum(med_mag ** 2)) + 1e-6
            speech_e = float(np.sum(band ** 2))
            # Spectral flatness: white/broadband noise ~0.6-0.9, harmonic speech <0.45
            flatness = float(np.exp(np.mean(np.log(band))) / (np.mean(band) + 1e-6))
            if rms > 700.0 and (speech_e / total_e) > 0.25 and flatness < 0.45:
                self.speech_polluted = True
            return chunk, False
        noise = np.median(self.background, axis=0)
        if self.speech_polluted:
            scale = np.ones_like(mag)
            scale[:, :self._low_bins] = np.clip(
                1.0 - 0.9 * noise[:self._low_bins] / (mag[:, :self._low_bins] + 1e-6), 0.25, 1.0
            )
            scale[:, :2] = 0.08
            floor = max(95.0, min(650.0, float(np.median(self.levels)) * 0.25))
            active = rms > floor
            out_y = np.fft.irfft(spec * scale)
            y = np.zeros_like(padded)
            for i, frame in enumerate(out_y):
                y[i * 200:i * 200 + 400] += frame
            y = y[200:-200]
            clean_out = chunk
        else:
            scale = np.clip(1 - 1.15 * noise / (mag + 1e-6), .18, 1.)
            scale[:, :2] = .05
            signal = np.fft.irfft(spec * scale)
            y = np.zeros_like(padded)
            for i, frame in enumerate(signal):
                y[i * 200:i * 200 + 400] += frame
            y = y[200:-200]
            floor = max(95.0, min(3500.0, float(np.median(self.levels)) * .85))
            active = np.sqrt(np.mean(y * y)) > floor
            clean_out = np.clip(y, -32768, 32767).astype('<i2').tobytes()
        if active:
            z = y[400:1200] - y[400:1200].mean()
            ac = np.correlate(z, z, 'full')[799:]
            lag = int(np.argmax(ac[45:210])) + 45
            if ac[lag] > .65 * ac[0]:
                self.pitch.append(16000 / lag)
                if len(self.pitch) >= 12:
                    ratio = np.median(self.pitch[-5:]) / np.median(self.pitch[:5])
                    if ratio > 2.05 or ratio < .49:
                        self.changed = True
        return clean_out, bool(active)
