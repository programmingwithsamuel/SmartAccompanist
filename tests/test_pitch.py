import unittest
import numpy as np
from music.pitch import PitchSmoothing, detect_pitch, frequency_to_note

class PitchTests(unittest.TestCase):
    def test_note_conversion(self):
        self.assertEqual(frequency_to_note(440.0), "A4")
        self.assertEqual(frequency_to_note(261.6256), "C4")

    def test_sine_pitch(self):
        sr, frequency = 48000, 440.0
        t = np.arange(4096) / sr
        result = detect_pitch(np.sin(2*np.pi*frequency*t), sr)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["frequency"], frequency, delta=3.0)

    def test_silence(self):
        self.assertIsNone(detect_pitch(np.zeros(4096), 48000))

    def test_pitch_smoothing_updates_note_on_step_change(self):
        smoother = PitchSmoothing(smoothing_alpha=0.8)
        first = smoother.smooth({"frequency": 261.63, "note": "C4", "confidence": 0.9})
        self.assertEqual(first["note"], "C4")
        second = smoother.smooth({"frequency": 392.00, "note": "G4", "confidence": 0.9})
        self.assertNotEqual(second["note"], "C4")
        self.assertIsNone(smoother.smooth(None))

if __name__ == "__main__":
    unittest.main()
