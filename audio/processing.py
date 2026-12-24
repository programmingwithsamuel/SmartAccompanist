import numpy as np

class AudioPreprocessor:
    """Lightweight real-time audio cleanup using only NumPy.

    This is a conservative band-pass and adaptive noise gate, not source
    separation. It reduces low rumble and quiet background noise while
    preserving the original sample rate and frame length.
    """
    def __init__(self, sample_rate=48000, low_hz=75.0, high_hz=5000.0,
                 gate_floor=0.0015):
        self.sample_rate = int(sample_rate)
        self.low_hz = float(low_hz)
        self.high_hz = float(high_hz)
        self.gate_floor = float(gate_floor)
        self.noise_rms = 0.0005
        self._mask_cache = {}

    def process(self, audio):
        x = np.asarray(audio, dtype=np.float32).reshape(-1)
        if x.size < 32:
            return x.copy(), 0.0
        x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
        x = x - float(np.mean(x))
        rms = float(np.sqrt(np.mean(x * x) + 1e-12))

        # Track the background floor slowly; rise quickly, fall gradually.
        if rms < max(self.noise_rms * 2.5, self.gate_floor * 2.0):
            self.noise_rms = 0.92 * self.noise_rms + 0.08 * rms
        else:
            self.noise_rms = 0.995 * self.noise_rms + 0.005 * min(rms, 0.05)

        spectrum = np.fft.rfft(x)
        cache_key = (x.size, self.sample_rate)
        mask = self._mask_cache.get(cache_key)
        if mask is None:
            freqs = np.fft.rfftfreq(x.size, 1.0 / self.sample_rate)
            # Smooth transitions avoid ringing from a hard spectral cutoff.
            mask = np.clip((freqs - self.low_hz) / 35.0, 0.0, 1.0)
            mask *= np.clip((self.high_hz - freqs) / 500.0, 0.0, 1.0)
            self._mask_cache[cache_key] = mask
        filtered = np.fft.irfft(spectrum * mask, n=x.size).astype(np.float32)

        floor = max(self.gate_floor, self.noise_rms * 2.2)
        filtered_rms = float(np.sqrt(np.mean(filtered * filtered) + 1e-12))
        if filtered_rms < floor:
            gain = max(0.0, min(1.0, filtered_rms / max(floor, 1e-9)))
            filtered *= gain
        return filtered, rms
