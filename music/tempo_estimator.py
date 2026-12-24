"""Lightweight real-time tempo estimator using beat interval detection.

This module provides a simple but effective tempo/BPM estimation algorithm
designed for live singing. It uses onset detection and interval analysis
to estimate beats per minute.

Key features:
- Lightweight autocorrelation-based onset detection
- Interval histogram for BPM estimation
- Confidence scoring based on interval consistency
- Handles free-tempo and uncertain rhythm gracefully
- Low CPU usage, suitable for real-time processing
"""
import numpy as np
from collections import deque


class TempoEstimator:
    """Real-time tempo estimator using beat interval detection.
    
    This class estimates BPM by detecting rhythmic pulses in audio.
    It uses a combination of energy analysis and interval clustering
    to provide stable tempo estimates.
    
    The algorithm works by:
    1. Detecting onset events (energy spikes)
    2. Computing intervals between onsets
    3. Building an interval histogram
    4. Finding the dominant interval cluster
    5. Converting to BPM
    """
    
    def __init__(self, sample_rate=48000, min_bpm=30, max_bpm=240, window_frames=64):
        """Initialize the tempo estimator.
        
        Args:
            sample_rate: Audio sample rate in Hz
            min_bpm: Minimum detectable BPM (default 30)
            max_bpm: Maximum detectable BPM (default 240)
            window_frames: Number of frames to analyze (default 64 = ~1.4s at 48kHz)
        """
        self.sample_rate = int(sample_rate)
        self.min_bpm = float(min_bpm)
        self.max_bpm = float(max_bpm)
        self.window_frames = max(16, int(window_frames))
        
        # Convert BPM to frame intervals
        self.min_interval = int(sample_rate / (max_bpm / 60.0))
        self.max_interval = int(sample_rate / (min_bpm / 60.0))
        
        # Bounded buffers
        self._onset_times = deque(maxlen=32)  # Last 32 onsets
        self._intervals = deque(maxlen=64)    # Last 64 intervals
        self._frame_count = 0
        self._last_energy = 0.0
        self._current_bpm = None
        self._current_confidence = 0.0
        self._interval_histogram = {}
        
        # State
        self._tempo_change_frames = 0
        self._stability_threshold = 4  # Frames of consistent BPM before updating
    
    def _detect_onset(self, audio_frame, energy_threshold=1.5):
        """Detect onset events in audio frame using energy comparison.
        
        Args:
            audio_frame: Audio numpy array
            energy_threshold: Multiplier for energy increase (default 1.5)
        
        Returns:
            True if onset detected, False otherwise
        """
        if not isinstance(audio_frame, np.ndarray):
            return False
        
        current_energy = float(np.sqrt(np.mean(audio_frame ** 2) + 1e-12))
        
        if current_energy < 0.001:  # Silence
            self._last_energy = current_energy
            return False
        
        if self._last_energy > 0:
            energy_ratio = current_energy / self._last_energy
            if energy_ratio >= energy_threshold and current_energy > 0.005:
                self._onset_times.append(self._frame_count)
                return True
        
        self._last_energy = current_energy
        return False
    
    def _update_interval_histogram(self):
        """Update BPM histogram from interval data."""
        if len(self._intervals) < 4:
            return
        
        self._interval_histogram = {}
        
        # Convert intervals to BPM
        for interval in self._intervals:
            if interval <= 0:
                continue
            
            bpm = 60.0 * self.sample_rate / interval
            
            # Round to nearest BPM
            bpm_rounded = int(round(bpm))
            
            # Only count BPM in valid range
            if self.min_bpm <= bpm_rounded <= self.max_bpm:
                self._interval_histogram[bpm_rounded] = self._interval_histogram.get(bpm_rounded, 0) + 1
    
    def _estimate_bpm(self):
        """Estimate BPM from interval histogram.
        
        Returns:
            Dict with 'bpm', 'confidence', 'valid'
        """
        if not self._interval_histogram:
            return {"bpm": None, "confidence": 0.0, "valid": False}
        
        # Find most common BPM
        most_common_bpm = max(self._interval_histogram, key=self._interval_histogram.get)
        count = self._interval_histogram[most_common_bpm]
        total = sum(self._interval_histogram.values())
        
        # Confidence based on consistency
        confidence = count / max(total, 1)
        
        # Require minimum support
        valid = count >= 3 and confidence >= 0.25
        
        return {
            "bpm": most_common_bpm if valid else None,
            "confidence": confidence,
            "valid": valid,
        }
    
    def process_frame(self, audio_frame, raw_rms):
        """Process an audio frame for tempo estimation.
        
        Args:
            audio_frame: Audio numpy array
            raw_rms: Pre-computed RMS energy
        
        Returns:
            Dict with 'bpm', 'confidence', 'beat_phase', 'onsets_detected'
        """
        self._frame_count += 1
        
        # Detect onsets
        onset_detected = self._detect_onset(audio_frame)
        
        # Compute intervals between consecutive onsets
        if len(self._onset_times) >= 2:
            # Calculate interval in samples
            interval_samples = self._onset_times[-1] - self._onset_times[-2]
            
            # Only count intervals in valid BPM range
            if self.min_interval <= interval_samples <= self.max_interval:
                self._intervals.append(interval_samples)
        
        # Update histogram
        self._update_interval_histogram()
        
        # Estimate BPM
        estimate = self._estimate_bpm()
        
        # Update current estimate with stabilization
        if estimate["valid"]:
            if self._current_bpm == estimate["bpm"]:
                self._tempo_change_frames += 1
            else:
                self._tempo_change_frames = 0
            
            if self._tempo_change_frames >= self._stability_threshold:
                self._current_bpm = estimate["bpm"]
                self._current_confidence = estimate["confidence"]
                self._tempo_change_frames = 0
        else:
            # Decay confidence when no valid estimate
            self._current_confidence *= 0.9
        
        # Compute beat phase (0-1, where 0 = beat, 0.5 = offbeat)
        beat_phase = 0.0
        if self._current_bpm and len(self._onset_times) >= 2:
            # Estimate beat period in frames
            beat_period_samples = 60.0 * self.sample_rate / self._current_bpm
            # Find recent onset
            last_onset = self._onset_times[-1] if self._onset_times else 0
            # Compute phase
            frames_since_onset = self._frame_count - last_onset
            beat_phase = (frames_since_onset % beat_period_samples) / beat_period_samples
        
        return {
            "bpm": self._current_bpm,
            "confidence": self._current_confidence,
            "beat_phase": beat_phase,
            "onsets_detected": onset_detected,
            "valid": estimate["valid"],
        }
    
    def process_pitch_based(self, pitch_history):
        """Alternative tempo estimation using pitch-based onsets.
        
        This method detects tempo from pitch transitions (melodic contours)
        rather than energy-based onsets. Useful when rhythm is weak but
        melody is present.
        
        Args:
            pitch_history: List of recent pitch dictionaries
        
        Returns:
            Dict with 'bpm', 'confidence', 'valid'
        """
        if len(pitch_history) < 8:
            return {"bpm": None, "confidence": 0.0, "valid": False}
        
        # Find pitch transition points (changes in pitch direction)
        transition_times = []
        prev_slope = 0
        prev_freq = None
        
        for i, pitch in enumerate(pitch_history):
            if not pitch or not pitch.get("frequency"):
                continue
            
            freq = pitch["frequency"]
            
            if prev_freq is not None:
                slope = freq - prev_freq
                
                if prev_slope != 0 and slope * prev_slope < 0:
                    # Zero-crossing in slope = local extremum
                    transition_times.append(i)
                
                prev_slope = slope
            
            prev_freq = freq
        
        # Compute intervals between transitions
        if len(transition_times) >= 4:
            intervals = []
            for i in range(1, len(transition_times)):
                interval = transition_times[i] - transition_times[i - 1]
                if 2 <= interval <= 64:  # Reasonable musical interval
                    intervals.append(interval)
            
            # Estimate BPM from interval distribution
            if intervals:
                avg_interval = np.mean(intervals)
                # Assuming ~48kHz / 1024 hop = ~47 Hz frame rate
                frame_rate = self.sample_rate / 1024
                bpm = 60.0 * frame_rate / avg_interval
                
                # Validate
                if 30 <= bpm <= 240:
                    confidence = min(1.0, len(intervals) / 8.0)
                    return {"bpm": int(round(bpm)), "confidence": confidence, "valid": True}
        
        return {"bpm": None, "confidence": 0.0, "valid": False}
    
    def get_current_estimate(self):
        """Get the current BPM estimate.
        
        Returns:
            Dict with 'bpm', 'confidence'
        """
        return {
            "bpm": self._current_bpm,
            "confidence": self._current_confidence,
        }
    
    def reset(self):
        """Reset the estimator state."""
        self._onset_times.clear()
        self._intervals.clear()
        self._frame_count = 0
        self._last_energy = 0.0
        self._current_bpm = None
        self._current_confidence = 0.0
        self._interval_histogram = {}
        self._tempo_change_frames = 0
