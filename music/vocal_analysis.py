"""Speech, noise, sustained-singing, and melodic-singing classifier."""
from collections import deque
import numpy as np

# Voice activity state enumeration (keys preserved for backward compatibility)
VAD_STATE = {
    "SILENCE": "Silence",
    "BACKGROUND_NOISE": "Background noise",
    "UNCERTAIN_SPEECH": "Uncertain speech",
    "ORDINARY_SPEECH": "Ordinary speech",
    "SUSTAINED singing": "Sustained singing",
    "MELODIC_singing": "Melodic singing",
}


class VocalAnalyzer:
    """Granular voice-activity and singing classifier.

    Combines periodicity confidence, RMS energy, adaptive noise floor,
    zero-crossing rate / spectral flatness (when audio is provided),
    pitch continuity, and melodic interval movement to distinguish:
    - Silence
    - Background noise
    - Uncertain speech
    - Ordinary speech
    - Sustained singing
    - Melodic singing
    """

    def __init__(self, history_size=8, min_confidence=0.66, min_rms=0.002):
        self.history = deque(maxlen=max(8, int(history_size)))
        self.min_confidence = float(min_confidence)
        self.min_rms = float(min_rms)
        self._last_vad_state = VAD_STATE["SILENCE"]
        self._stable_voiced_frames = 0
        self._pitch_continuity_history = deque(maxlen=12)
        self._min_rms_history = deque(maxlen=16)
        self._noise_floor = 0.001

    def _compute_rms(self, audio):
        """Compute RMS energy of audio frame."""
        if not isinstance(audio, np.ndarray) or audio.size == 0:
            return 0.0
        try:
            return float(np.sqrt(np.mean(audio.astype(np.float64) ** 2) + 1e-12))
        except Exception:
            return 0.0

    @staticmethod
    def _audio_noise_features(audio):
        """Return (zero_crossing_rate, spectral_flatness) for unpitched noise detection."""
        if audio is None or not isinstance(audio, np.ndarray) or audio.size < 64:
            return None, None
        x = np.asarray(audio, dtype=np.float64).reshape(-1)
        x = x - np.mean(x)
        if np.max(np.abs(x)) < 1e-7:
            return 0.0, 1.0
        zcr = float(np.mean(np.abs(np.diff(np.signbit(x)))))
        mag = np.abs(np.fft.rfft(x)) + 1e-12
        power = mag * mag
        geo_mean = float(np.exp(np.mean(np.log(power))))
        arith_mean = float(np.mean(power))
        flatness = geo_mean / max(arith_mean, 1e-12)
        return zcr, flatness

    def _analyze_continuity(self, pitch_history):
        """Analyze pitch continuity for singing detection (0.0 to 1.0)."""
        if len(pitch_history) < 3:
            return 0.0

        continuity_scores = []
        for i in range(1, len(pitch_history)):
            prev = pitch_history[i - 1]
            curr = pitch_history[i]
            if not prev or not curr:
                continue
            prev_freq = prev.get("frequency", 0)
            curr_freq = curr.get("frequency", 0)
            if prev_freq > 0 and curr_freq > 0:
                semitone_jump = abs(12.0 * np.log2(curr_freq / prev_freq))
                # Stepwise singing intervals (<= 5 semitones) score high; large jumps score low
                continuity_scores.append(max(0.0, 1.0 - semitone_jump / 12.0))

        return float(np.mean(continuity_scores)) if continuity_scores else 0.0

    def _analyze_pitch_stability(self, pitch_history):
        """Analyze pitch stability (0.0 to 1.0)."""
        frequencies = [
            p["frequency"]
            for p in pitch_history
            if p and p.get("frequency")
        ]
        if len(frequencies) < 3:
            return 0.0
        cents = 1200.0 * np.log2(np.asarray(frequencies) / np.median(frequencies))
        variance = float(np.var(cents))
        return float(max(0.0, min(1.0, 1.0 / (1.0 + variance / 2500.0))))

    def _has_melodic_motion(self):
        """Detect smooth multi-note melodic contour across recent voiced frames."""
        freqs = [
            p["frequency"]
            for p in self._pitch_continuity_history
            if p and p.get("frequency")
        ]
        if len(freqs) < 3:
            return False
        semitones = [12.0 * np.log2(f / freqs[0]) for f in freqs]
        span = max(semitones) - min(semitones)
        continuity = self._analyze_continuity(list(self._pitch_continuity_history))
        return span >= 1.2 and continuity >= 0.72

    def analyze(self, pitch, rms, multiple_pitches=None, audio=None):
        """Analyze audio for voice activity, noise, speech, and singing classification."""
        rms_val = float(rms) if rms else 0.0
        self._min_rms_history.append(rms_val)

        if pitch and pitch.get("frequency"):
            self._pitch_continuity_history.append(pitch)
        else:
            self._pitch_continuity_history.append(None)

        vad_state = self._determine_vad_state(pitch, rms_val, audio)

        # Update adaptive noise floor only during silence/noise
        if vad_state in (VAD_STATE["SILENCE"], VAD_STATE["BACKGROUND_NOISE"]):
            self._noise_floor = 0.85 * self._noise_floor + 0.15 * rms_val

        if vad_state in (VAD_STATE["SUSTAINED singing"], VAD_STATE["MELODIC_singing"]):
            self._stable_voiced_frames += 1
        else:
            self._stable_voiced_frames = max(0, self._stable_voiced_frames - 1)

        likely_singing = vad_state in (VAD_STATE["SUSTAINED singing"], VAD_STATE["MELODIC_singing"])
        is_speech = vad_state in (VAD_STATE["ORDINARY_SPEECH"], VAD_STATE["UNCERTAIN_SPEECH"])

        if likely_singing and (len(multiple_pitches or []) >= 2 or self._has_melodic_motion()):
            final_state = VAD_STATE["MELODIC_singing"]
        else:
            final_state = vad_state

        confidence = self._compute_singing_confidence(pitch, rms_val, final_state)

        self.history.append({
            "state": final_state,
            "likely_singing": likely_singing,
            "confidence": confidence,
            "pitch": pitch,
        })

        voiced_count = sum(
            1 for h in self.history
            if h["likely_singing"] or h["state"] == VAD_STATE["ORDINARY_SPEECH"]
        )
        voiced_ratio = voiced_count / max(1, len(self.history))
        self._last_vad_state = final_state

        return {
            "state": final_state,
            "likely_singing": likely_singing,
            "is_speech": is_speech,
            "voiced_ratio": voiced_ratio,
            "confidence": confidence,
            "stable_voiced_frames": self._stable_voiced_frames,
        }

    def _determine_vad_state(self, pitch, rms, audio=None):
        """Determine voice activity state using pitch, RMS, and spectral noise cues."""
        zcr, flatness = self._audio_noise_features(audio)

        if not pitch or not pitch.get("note"):
            if rms < 0.0005:
                return VAD_STATE["SILENCE"]
            # High spectral flatness or high ZCR without pitch indicates broadband noise
            if flatness is not None and (flatness > 0.35 or (zcr is not None and zcr > 0.28)):
                return VAD_STATE["BACKGROUND_NOISE"]
            if rms < max(0.002, self._noise_floor * 1.6):
                return VAD_STATE["BACKGROUND_NOISE"]
            return VAD_STATE["UNCERTAIN_SPEECH"]

        confidence = float(pitch.get("confidence", 0.0))
        frequency = float(pitch.get("frequency", 0.0))

        if not (75.0 <= frequency <= 1000.0):
            if rms > max(0.002, self._noise_floor * 1.8):
                return VAD_STATE["UNCERTAIN_SPEECH"]
            return VAD_STATE["BACKGROUND_NOISE"]

        if flatness is not None and flatness > 0.55 and confidence < 0.65:
            return VAD_STATE["BACKGROUND_NOISE"]

        if confidence < 0.45 or rms < 0.001:
            return VAD_STATE["UNCERTAIN_SPEECH"]

        continuity = self._analyze_continuity(list(self._pitch_continuity_history))
        stability = self._analyze_pitch_stability(list(self._pitch_continuity_history))

        # Singing: high periodicity + steady/musical pitch contour
        if confidence >= 0.80 and rms >= 0.003:
            if len(self._pitch_continuity_history) >= 3 and continuity < 0.45 and stability < 0.35:
                return VAD_STATE["ORDINARY_SPEECH"]
            return VAD_STATE["SUSTAINED singing"]

        if confidence >= 0.55 and rms >= 0.0018:
            return VAD_STATE["ORDINARY_SPEECH"]

        return VAD_STATE["UNCERTAIN_SPEECH"]

    def _compute_singing_confidence(self, pitch, rms, vad_state):
        """Compute singing confidence score."""
        if vad_state == VAD_STATE["MELODIC_singing"]:
            return 0.9
        if vad_state == VAD_STATE["SUSTAINED singing"]:
            return 0.75
        if vad_state == VAD_STATE["ORDINARY_SPEECH"]:
            return 0.4
        if vad_state == VAD_STATE["UNCERTAIN_SPEECH"]:
            return 0.2
        return 0.0
