import unittest

import numpy as np

from music.multipitch import detect_multiple_pitches


class MultiPitchTests(unittest.TestCase):
    def test_sine_returns_finite_pitch_candidates(self):
        sample_rate = 48000
        time = np.arange(4096) / sample_rate
        audio = np.sin(2 * np.pi * 220 * time)

        pitches = detect_multiple_pitches(audio, sample_rate)

        self.assertTrue(pitches)
        self.assertTrue(any(pitch["note"] == "A3" for pitch in pitches))
        self.assertTrue(all(np.isfinite(pitch["frequency"]) for pitch in pitches))

    def test_invalid_sample_rate_returns_no_candidates(self):
        pitches = detect_multiple_pitches(np.ones(2048), sample_rate=0)
        self.assertEqual(pitches, [])


if __name__ == "__main__":
    unittest.main()
