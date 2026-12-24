import numpy as np
from music.pitch import frequency_to_note

def detect_multiple_pitches(audio, sample_rate=48000, min_hz=75.0,
                            max_hz=1000.0, max_notes=5):
    """Estimate prominent simultaneous fundamentals from harmonic salience.

    This is an experimental choir-analysis foundation, not reliable polyphonic
    transcription. It returns a small set of plausible pitch candidates.
    """
    x = np.asarray(audio, dtype=np.float64).reshape(-1)
    if (x.size < 1024 or sample_rate <= 0 or max_notes <= 0
            or min_hz <= 0 or max_hz <= min_hz):
        return []
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    x = x - np.mean(x)
    if np.sqrt(np.mean(x*x)) < 0.0015:
        return []
    window = np.hanning(x.size)
    nfft = max(16384, 1 << (x.size - 1).bit_length())
    mag = np.abs(np.fft.rfft(x * window, n=nfft))
    freqs = np.fft.rfftfreq(nfft, 1.0 / sample_rate)
    if mag.size < 4:
        return []
    # Local maxima in the vocal range.
    band = np.where((freqs >= min_hz) & (freqs <= max_hz))[0]
    if band.size < 3:
        return []
    peaks = band[1:-1][
        (mag[band[1:-1]] > mag[band[1:-1]-1]) &
        (mag[band[1:-1]] >= mag[band[1:-1]+1])
    ]
    if not peaks.size:
        return []
    harmonic_numbers = np.array([1.0, 2.0, 3.0, 4.0])
    weights = np.array([1.0, 0.65, 0.4, 0.25])
    bin_width = sample_rate / nfft
    targets = freqs[peaks, None] * harmonic_numbers[None, :]
    bins = np.rint(targets / bin_width).astype(np.intp)
    valid = (
        (targets <= max_hz * 4)
        & (bins >= 1)
        & (bins < mag.size)
    )
    center = np.clip(bins, 0, mag.size - 1)
    lower = np.clip(bins - 1, 0, mag.size - 1)
    upper = np.clip(bins + 1, 0, mag.size - 1)
    local_energy = np.maximum.reduce((mag[lower], mag[center], mag[upper]))
    scores = np.sum(local_energy * weights[None, :] * valid, axis=1)
    candidates = list(zip(scores.tolist(), freqs[peaks].tolist()))
    candidates.sort(reverse=True)
    chosen = []
    for score, f in candidates:
        if any(abs(12*np.log2(f/old)) < 0.7 for old in chosen):
            continue
        # Avoid returning obvious octave harmonics of already selected notes.
        if any(abs(12*np.log2((f/old))) < 1.0 or
               abs(12*np.log2((f/(2*old)))) < 1.0 or
               abs(12*np.log2((f/(old/2))) < 1.0) for old in chosen):
            continue
        chosen.append(f)
        if len(chosen) >= max_notes:
            break
    return [
        {"frequency": f, "note": frequency_to_note(f)}
        for f in sorted(chosen)
    ]
