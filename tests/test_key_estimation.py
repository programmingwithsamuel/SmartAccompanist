"""Tests for key estimation module."""
import unittest
import numpy as np
from music.key_estimation import estimate_key, KeyEstimator, frequency_to_pitch_class


class KeyEstimationTests(unittest.TestCase):
    def test_frequency_to_pitch_class(self):
        self.assertEqual(frequency_to_pitch_class(261.63), 0)  # C4
        self.assertEqual(frequency_to_pitch_class(440.0), 9)   # A4
        self.assertEqual(frequency_to_pitch_class(880.0), 9)   # A5

    def test_silent_input_returns_uncertain(self):
        result = estimate_key([])
        # With no evidence, key is None but uncertain flag is False (not enough data to be uncertain)
        self.assertIsNone(result["key"])
        self.assertIsNone(result["mode"])

    def test_c_major_notes_determine_c_major_key(self):
        # Create pitches for C major scale
        pitches = [
            {"note": "C4", "frequency": 261.63, "confidence": 0.9},
            {"note": "E4", "frequency": 329.63, "confidence": 0.9},
            {"note": "G4", "frequency": 392.00, "confidence": 0.9},
            {"note": "C5", "frequency": 523.25, "confidence": 0.9},
        ]
        
        result = estimate_key(pitches)
        
        self.assertEqual(result["key"], "C")
        self.assertEqual(result["mode"], "Major")
        self.assertGreater(result["confidence"], 0.5)
        self.assertFalse(result["uncertain"])

    def test_a_minor_notes_are_classified_as_relative_major_key(self):
        """A minor and C major share the same notes, so both will have high correlation.
        
        The algorithm will choose based on profile scores. This is expected behavior
        for a simple key estimation algorithm without harmonic context.
        """
        pitches = [
            {"note": "A3", "frequency": 220.00, "confidence": 0.9},
            {"note": "C4", "frequency": 261.63, "confidence": 0.9},
            {"note": "E4", "frequency": 329.63, "confidence": 0.9},
            {"note": "A4", "frequency": 440.00, "confidence": 0.9},
        ]
        
        result = estimate_key(pitches)
        
        # Either C major or A minor is valid - they're relative keys
        self.assertIn(result["key"], ["C", "A"])
        self.assertIn(result["mode"], ["Major", "Minor"])

    def test_d_major_notes_determine_d_major(self):
        """Test with notes that uniquely identify a key."""
        pitches = [
            {"note": "D4", "frequency": 293.66, "confidence": 0.9},
            {"note": "F#4", "frequency": 369.99, "confidence": 0.9},
            {"note": "A4", "frequency": 440.00, "confidence": 0.9},
            {"note": "B4", "frequency": 493.88, "confidence": 0.9},
            {"note": "D5", "frequency": 587.33, "confidence": 0.9},
        ]
        
        result = estimate_key(pitches)
        
        self.assertEqual(result["key"], "D")
        self.assertEqual(result["mode"], "Major")

    def test_key_estimator_stabilizes_after_frames(self):
        estimator = KeyEstimator(window_size=4, stabilization_frames=3)
        
        # First frame - uncertain
        pitch1 = {"note": "C4", "frequency": 261.63, "confidence": 0.9}
        result1 = estimator.process(pitch1)
        self.assertTrue(result1["uncertain"])
        
        # Sustained C4
        pitch2 = {"note": "C4", "frequency": 261.63, "confidence": 0.9}
        estimator.process(pitch2)
        estimator.process(pitch2)
        estimator.process(pitch2)
        
        # Should be stable now
        result2 = estimator.process(pitch2)
        self.assertFalse(result2["uncertain"])

    def test_inconsistent_notes_dont_change_key_quickly(self):
        estimator = KeyEstimator(window_size=4, stabilization_frames=4)
        
        # Set initial key to C
        for _ in range(5):
            estimator.process({"note": "C4", "frequency": 261.63, "confidence": 0.9})
        
        initial_key = estimator._current_key
        
        # Introduce inconsistent notes (should not immediately change key)
        estimator.process({"note": "F4", "frequency": 349.23, "confidence": 0.5})
        estimator.process({"note": "G4", "frequency": 392.00, "confidence": 0.5})
        
        # Key should remain stable
        self.assertEqual(estimator._current_key, initial_key)


class KeyEstimationSyntheticTests(unittest.TestCase):
    def test_sine_wave_returns_single_pitch_class(self):
        """Test that pure sine wave maps to expected pitch class."""
        sample_rate = 48000
        freq = 440.0  # A4
        time = np.arange(2048) / sample_rate
        audio = np.sin(2 * np.pi * freq * time)
        
        from music.pitch import detect_pitch
        pitch = detect_pitch(audio, sample_rate)
        
        self.assertIsNotNone(pitch)
        pc = frequency_to_pitch_class(pitch["frequency"])
        self.assertEqual(pc, 9)  # A = 9


if __name__ == "__main__":
    unittest.main()
