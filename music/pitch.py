import numpy as np

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_HANNING_CACHE = {}

def frequency_to_note(frequency: float):
    if not np.isfinite(frequency) or frequency <= 0:
        return None
    midi = int(round(69 + 12 * np.log2(frequency / 440.0)))
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"

def detect_pitch(audio, sample_rate=48000, min_hz=70.0, max_hz=1000.0, min_confidence=0.60):
    """FFT autocorrelation pitch estimate with confidence.
    
    Returns None for silence/uncertain frames.
    
    Args:
        audio: Audio numpy array
        sample_rate: Sample rate in Hz
        min_hz: Minimum detectable frequency
        max_hz: Maximum detectable frequency
    
    Returns:
        Dict with 'frequency', 'note', 'confidence' or None
    """
    x = np.asarray(audio, dtype=np.float64).reshape(-1)
    if x.size < 2048 or sample_rate <= 0:
        return None
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    x -= np.mean(x)
    peak = np.max(np.abs(x))
    if peak < 1e-5:
        return None
    x = x / peak
    window = _HANNING_CACHE.get(x.size)
    if window is None:
        window = np.hanning(x.size)
        _HANNING_CACHE[x.size] = window
    x *= window
    nfft = 1 << (2 * x.size - 1).bit_length()
    spec = np.fft.rfft(x, n=nfft)
    ac = np.fft.irfft(spec * np.conjugate(spec), n=nfft)[:x.size]
    if ac[0] <= 1e-12:
        return None
    ac /= ac[0]
    lo = max(2, int(sample_rate / max_hz))
    hi = min(x.size - 2, int(sample_rate / min_hz))
    if hi <= lo:
        return None
    segment = ac[lo:hi + 1]
    peaks = np.where((segment[1:-1] > segment[:-2]) &
                     (segment[1:-1] >= segment[2:]))[0] + 1
    if peaks.size == 0:
        return None
    # Prefer strong periodicity; lower-lag local maxima can represent harmonics.
    candidates = peaks + lo
    best = int(candidates[np.argmax(ac[candidates])])
    confidence = float(ac[best])
    if confidence < float(min_confidence):
        return None
    if 1 <= best < ac.size - 1:
        a, b, c = ac[best-1], ac[best], ac[best+1]
        denom = a - 2*b + c
        if abs(denom) > 1e-12:
            best = best + 0.5 * (a-c) / denom
    freq = float(sample_rate / best)
    if not min_hz <= freq <= max_hz:
        return None
    return {"frequency": freq, "note": frequency_to_note(freq),
            "confidence": confidence}


class PitchSmoothing:
    """Exponential smoothing for pitch estimates.
    
    Reduces jitter while preserving musical expression.
    """
    def __init__(self, smoothing_alpha=0.3):
        """Initialize smoothing.
        
        Args:
            smoothing_alpha: Smoothing factor (0-1, higher = less smoothing)
        """
        self.alpha = max(0.0, min(1.0, float(smoothing_alpha)))
        self._last_frequency = None
        self._last_note = None
    
    def smooth(self, pitch):
        """Apply smoothing to pitch estimate.
        
        Args:
            pitch: Pitch dict with 'frequency', 'note' or None
        
        Returns:
            Smoothed pitch dict or None
        """
        if not pitch or not pitch.get("frequency"):
            self._last_frequency = None
            self._last_note = None
            return None
        
        frequency = float(pitch["frequency"])
        prev_frequency = self._last_frequency

        if prev_frequency is not None and prev_frequency > 0:
            smoothed_freq = (
                self.alpha * frequency + (1.0 - self.alpha) * prev_frequency
            )
        else:
            smoothed_freq = frequency

        self._last_frequency = smoothed_freq
        pitch["frequency"] = smoothed_freq

        if prev_frequency is None or prev_frequency <= 0 or abs(np.log2(smoothed_freq / prev_frequency)) > 0.03:
            self._last_note = frequency_to_note(smoothed_freq)
        if self._last_note is not None:
            pitch["note"] = self._last_note

        return pitch
    
    def reset(self):
        """Reset smoothing state."""
        self._last_frequency = None
        self._last_note = None
