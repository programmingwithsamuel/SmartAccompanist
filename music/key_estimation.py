"""Lightweight real-time key estimation using Krumhansl-Schmuckler algorithm.

This module implements a rolling profile correlation approach to estimate
the musical key of incoming audio. It uses 12-bin pitch-class distributions
and compares them to major and minor key profiles.

Key features:
- Rolling analysis window (configurable)
- Confidence scoring
- Gradual key updates (prevents jitter)
- Handles onset ambiguity
"""
import numpy as np

# Krumhansl-Schmuckler key profiles (normalized)
# These represent the average pitch-class distribution for each key
_MAJOR_PROFILES = {
    "C": [0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24, 0.85, 0.35, 0.67, 0.24, 0.71],
    "C#": [0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24, 0.85, 0.35, 0.67, 0.24],
    "D": [0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24, 0.85, 0.35, 0.67],
    "D#": [0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24, 0.85, 0.35],
    "E": [0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24, 0.85],
    "F": [0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61, 0.24],
    "F#": [0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86, 0.61],
    "G": [0.85, 0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22, 0.86],
    "G#": [0.35, 0.85, 0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64, 0.22],
    "A": [0.67, 0.35, 0.85, 0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12, 0.64],
    "A#": [0.24, 0.67, 0.35, 0.85, 0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93, 0.12],
    "B": [0.71, 0.24, 0.67, 0.35, 0.85, 0.86, 0.22, 0.61, 0.64, 0.67, 0.71, 0.93],
}

_MINOR_PROFILES = {
    "C": [0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24, 0.61, 0.85, 0.35, 0.47, 0.24],
    "C#": [0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24, 0.61, 0.85, 0.35, 0.47],
    "D": [0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24, 0.61, 0.85, 0.35],
    "D#": [0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24, 0.61, 0.85],
    "E": [0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24, 0.61],
    "F": [0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46, 0.24],
    "F#": [0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22, 0.46],
    "G": [0.61, 0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64, 0.22],
    "G#": [0.35, 0.61, 0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45, 0.64],
    "A": [0.47, 0.35, 0.61, 0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12, 0.45],
    "A#": [0.24, 0.47, 0.35, 0.61, 0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93, 0.12],
    "B": [0.45, 0.24, 0.47, 0.35, 0.61, 0.22, 0.64, 0.46, 0.45, 0.47, 0.24, 0.93],
}

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def frequency_to_pitch_class(frequency):
    """Convert frequency to pitch class (0-11)."""
    if not frequency or frequency <= 0:
        return None
    midi = int(round(69 + 12 * np.log2(frequency / 440.0)))
    return midi % 12


def compute_pitch_class_distribution(pitches, sample_rate=None, window_frames=16):
    """Compute a 12-bin pitch-class distribution from pitch estimates.
    
    Args:
        pitches: List of pitch dicts with 'note' and 'confidence' keys
        sample_rate: Not used, kept for API compatibility
        window_frames: Number of frames to aggregate (default 16 = ~340ms at 48kHz)
    
    Returns:
        12-element numpy array representing pitch-class distribution
    """
    distribution = np.zeros(12, dtype=np.float64)
    total_weight = 0.0
    
    for pitch in pitches[-window_frames:] if isinstance(pitches, list) else [pitches]:
        if not pitch or not pitch.get("note"):
            continue
        
        pc = frequency_to_pitch_class(pitch.get("frequency"))
        if pc is None:
            continue
        
        confidence = float(pitch.get("confidence", 0.5))
        # Weight by confidence to prioritize reliable estimates
        distribution[pc] += confidence
        total_weight += confidence
    
    if total_weight > 0:
        distribution /= total_weight
    
    return distribution


def correlate_with_profile(distribution, profile):
    """Compute correlation between distribution and key profile."""
    if len(distribution) != 12 or len(profile) != 12:
        return 0.0
    return float(np.dot(distribution, profile))


def estimate_key(pitches, sample_rate=None, min_confidence=0.6):
    """Estimate the musical key using Krumhansl-Schmuckler algorithm.
    
    Args:
        pitches: List of recent pitch dictionaries
        sample_rate: Sample rate (kept for API compatibility)
        min_confidence: Minimum average confidence for valid estimate
    
    Returns:
        Dict with 'key', 'mode', 'confidence', 'evidence_frames', 'uncertain'
    """
    if not pitches:
        return {
            "key": None,
            "mode": None,
            "confidence": 0.0,
            "evidence_frames": 0,
            "uncertain": True,
        }
    
    # Compute pitch-class distribution
    distribution = compute_pitch_class_distribution(pitches)
    
    # Find best matching major key
    major_scores = {}
    for key_name in NOTE_NAMES:
        profile = _MAJOR_PROFILES.get(key_name, _MAJOR_PROFILES["C"])
        score = correlate_with_profile(distribution, profile)
        major_scores[key_name] = score
    
    best_major_key = max(major_scores, key=major_scores.get)
    best_major_score = major_scores[best_major_key]
    
    # Find best matching minor key
    minor_scores = {}
    for key_name in NOTE_NAMES:
        profile = _MINOR_PROFILES.get(key_name, _MINOR_PROFILES["C"])
        score = correlate_with_profile(distribution, profile)
        minor_scores[key_name] = score
    
    best_minor_key = max(minor_scores, key=minor_scores.get)
    best_minor_score = minor_scores[best_minor_key]
    
    # Determine if major or minor is better
    if best_major_score > best_minor_score:
        best_key = best_major_key
        best_mode = "Major"
        best_score = best_major_score
    else:
        best_key = best_minor_key
        best_mode = "Minor"
        best_score = best_minor_score
    
    # Count evidence frames (pitches with confidence >= min_confidence)
    evidence_frames = sum(
        1 for p in pitches 
        if p and p.get("confidence", 0) >= min_confidence
    )
    
    # Confidence is the correlation score, scaled to 0-1 range
    # Typical correlation scores range from ~0.3 (random) to ~0.8 (strong)
    confidence = min(1.0, max(0.0, (best_score - 0.3) / 0.5))
    
    # Require minimum evidence for reliable estimate
    uncertain = evidence_frames < 4 or confidence < 0.4
    
    return {
        "key": best_key,
        "mode": best_mode,
        "confidence": confidence,
        "evidence_frames": evidence_frames,
        "uncertain": uncertain,
    }


class KeyEstimator:
    """Rolling key estimator with smoothing and state management.
    
    This class maintains a history of pitch estimates and computes
    key estimates using a rolling window approach.
    """
    
    def __init__(self, window_size=16, min_confidence=0.6, stabilization_frames=8):
        """Initialize the key estimator.
        
        Args:
            window_size: Number of frames to consider (default 16 = ~340ms)
            min_confidence: Minimum confidence for pitch inclusion
            stabilization_frames: Number of consistent frames before key update
        """
        self.window_size = max(4, int(window_size))
        self.min_confidence = float(min_confidence)
        self.stabilization_frames = max(2, int(stabilization_frames))
        
        self._pitch_history = []
        self._current_key = None
        self._current_mode = None
        self._current_confidence = 0.0
        self._consistent_frames = 0
        self._last_update_frame = 0
        self._frame_count = 0
    
    def process(self, pitch):
        """Process a pitch estimate and return current key estimate.
        
        Args:
            pitch: Pitch dictionary with 'note', 'frequency', 'confidence' keys
        
        Returns:
            Dict with 'key', 'mode', 'confidence', 'evidence_frames', 'uncertain'
        """
        self._frame_count += 1
        
        if pitch and pitch.get("note"):
            # Add to history
            self._pitch_history.append(pitch.copy())
            # Keep only recent frames
            if len(self._pitch_history) > self.window_size:
                self._pitch_history = self._pitch_history[-self.window_size:]
        
        # Get current distribution
        key_estimate = estimate_key(
            self._pitch_history,
            min_confidence=self.min_confidence
        )
        
        # Check if key is consistent with current estimate
        if key_estimate["key"] == self._current_key and key_estimate["mode"] == self._current_mode:
            self._consistent_frames += 1
        else:
            self._consistent_frames = 0
        
        # Update current key if stable
        if self._consistent_frames >= self.stabilization_frames:
            self._current_key = key_estimate["key"]
            self._current_mode = key_estimate["mode"]
            self._current_confidence = key_estimate["confidence"]
            self._last_update_frame = self._frame_count
            self._consistent_frames = 0
        
        return {
            "key": self._current_key,
            "mode": self._current_mode,
            "confidence": self._current_confidence,
            "evidence_frames": key_estimate["evidence_frames"],
            "uncertain": key_estimate["uncertain"] and self._consistent_frames < 2,
        }
    
    def reset(self):
        """Reset the estimator state."""
        self._pitch_history = []
        self._current_key = None
        self._current_mode = None
        self._current_confidence = 0.0
        self._consistent_frames = 0
        self._last_update_frame = 0
