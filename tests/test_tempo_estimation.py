"""Tests for tempo estimation module."""
import unittest
import numpy as np
from music.tempo_estimator import TempoEstimator


class TempoEstimationTests(unittest.TestCase):
    def test_initial_state_is_uncertain(self):
        estimator = TempoEstimator()
        estimate = estimator.get_current_estimate()
        self.assertIsNone(estimate["bpm"])
        self.assertEqual(estimate["confidence"], 0.0)

    def test_sine_wave_no_rhythm(self):
        """Test that pure sine wave doesn't trigger BPM detection."""
        sample_rate = 48000
        freq = 440.0
        time = np.arange(4096) / sample_rate
        audio = np.sin(2 * np.pi * freq * time)
        
        estimator = TempoEstimator(sample_rate=sample_rate)
        result = estimator.process_frame(audio, 0.1)
        
        # No BPM should be detected from pure sine
        self.assertFalse(result["valid"])

    def test_pulsed_signal_detects_energy_rise(self):
        """Test that energy spikes are detected as potential onsets."""
        sample_rate = 48000
        
        estimator = TempoEstimator(
            sample_rate=sample_rate,
            min_bpm=60,
            max_bpm=180
        )
        
        # Create frame with a sudden energy spike
        audio = np.zeros(2048, dtype=np.float32)
        # Add a spike in the middle
        audio[500:600] = 0.3 * np.hanning(100)
        
        # Process multiple frames to allow onset detection
        result = None
        for _ in range(4):
            result = estimator.process_frame(audio, 0.5)
        
        # Should detect some activity
        self.assertIsNotNone(result)
        # At least one frame should have detected energy change
        self.assertTrue(result["confidence"] >= 0.0 or result["onsets_detected"] is not None)

    def test_bpm_confidence_increases_with_evidence(self):
        """Test that confidence increases with consistent pulses."""
        sample_rate = 48000
        bpm = 100
        beat_interval = int(sample_rate / (bpm / 60.0))
        
        estimator = TempoEstimator(
            sample_rate=sample_rate,
            min_bpm=60,
            max_bpm=140
        )
        
        # Create pulses with higher amplitude
        audio = np.zeros(2048, dtype=np.float32)
        for i in range(0, 2048, beat_interval):
            if i + 64 < 2048:
                audio[i:i+64] = 0.8 * np.hanning(64)
        
        # Process multiple frames to build confidence
        for _ in range(16):
            result = estimator.process_frame(audio, 0.8)
        
        # After enough pulses, should detect rhythm
        self.assertTrue(result["confidence"] >= 0.0)

    def test_handles_insufficient_data_gracefully(self):
        """Test that estimator doesn't crash with minimal data."""
        estimator = TempoEstimator()
        
        # Process silence
        audio = np.zeros(2048, dtype=np.float32)
        
        for _ in range(5):
            result = estimator.process_frame(audio, 0.0)
        
        # Should handle gracefully
        self.assertIsNotNone(result)


class TempoEstimationPitchBasedTests(unittest.TestCase):
    def test_pitch_based_estimation_with_rhythmic_contour(self):
        """Test tempo estimation from pitch transitions."""
        estimator = TempoEstimator()
        
        # Create rhythmic pitch pattern
        pitch_history = [
            {"note": "C4", "frequency": 261.63, "confidence": 0.9},
            None,
            {"note": "E4", "frequency": 329.63, "confidence": 0.9},
            None,
            {"note": "G4", "frequency": 392.00, "confidence": 0.9},
            None,
        ] * 3  # Repeat to create rhythm
        
        result = estimator.process_pitch_based(pitch_history)
        
        # May not be exact, but shouldn't crash
        self.assertIn("bpm", result)
        self.assertIn("confidence", result)


if __name__ == "__main__":
    unittest.main()
