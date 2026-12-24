"""Music processing modules for SmartAccompanist."""
from music.pitch import detect_pitch, frequency_to_note, PitchSmoothing
from music.vocal_analysis import VocalAnalyzer, VAD_STATE
from music.harmony import chord_candidates_for_note, chord_for_note
from music.voicing import voice_lead_chord
from music.multipitch import detect_multiple_pitches
from music.key_estimation import estimate_key, KeyEstimator
from music.tempo_estimator import TempoEstimator

__all__ = [
    'detect_pitch',
    'frequency_to_note',
    'PitchSmoothing',
    'VocalAnalyzer',
    'VAD_STATE',
    'chord_candidates_for_note',
    'chord_for_note',
    'voice_lead_chord',
    'detect_multiple_pitches',
    'estimate_key',
    'KeyEstimator',
    'TempoEstimator',
]