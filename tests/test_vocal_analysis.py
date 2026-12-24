"""Tests for vocal analysis module with enhanced VAD states."""
import unittest
import numpy as np
from music.vocal_analysis import VocalAnalyzer, VAD_STATE


class VocalAnalysisTests(unittest.TestCase):
    def test_silence_detected(self):
        analyzer = VocalAnalyzer()
        result = analyzer.analyze(None, 0.0001, None)
        
        self.assertEqual(result["state"], VAD_STATE["SILENCE"])
        self.assertFalse(result["likely_singing"])

    def test_background_noise_detected(self):
        analyzer = VocalAnalyzer()
        
        # Low amplitude but not silence
        audio = 0.0008 * np.random.randn(2048)
        rms = float(np.sqrt(np.mean(audio ** 2)))
        
        result = analyzer.analyze(None, rms, None)
        
        # Background noise or uncertain speech - both acceptable
        self.assertIn(result["state"], [
            VAD_STATE["BACKGROUND_NOISE"],
            VAD_STATE["UNCERTAIN_SPEECH"]
        ])

    def test_uncertain_speech_when_low_confidence_pitch(self):
        analyzer = VocalAnalyzer()
        
        pitch = {
            "note": "C4",
            "frequency": 261.63,
            "confidence": 0.3  # Low confidence
        }
        
        result = analyzer.analyze(pitch, 0.002, None)
        
        self.assertEqual(result["state"], VAD_STATE["UNCERTAIN_SPEECH"])

    def test_ordinary_speech_detected(self):
        analyzer = VocalAnalyzer()
        
        # Moderate confidence and RMS
        pitch = {
            "note": "C4",
            "frequency": 261.63,
            "confidence": 0.7
        }
        
        result = analyzer.analyze(pitch, 0.003, None)
        
        self.assertIn(result["state"], [VAD_STATE["ORDINARY_SPEECH"], VAD_STATE["UNCERTAIN_SPEECH"]])

    def test_sustained_singing_detected(self):
        analyzer = VocalAnalyzer()
        
        # High confidence and good RMS
        pitch = {
            "note": "C4",
            "frequency": 261.63,
            "confidence": 0.95
        }
        
        result = analyzer.analyze(pitch, 0.005, None)
        
        # Should be at least sustained singing
        self.assertIn(result["state"], [
            VAD_STATE["SUSTAINED singing"],
            VAD_STATE["MELODIC_singing"]
        ])

    def test_pitch_continuity_analysis(self):
        """Test that continuity analysis works correctly."""
        analyzer = VocalAnalyzer()
        
        # Create consistent pitch history
        pitch_history = [
            {"note": "C4", "frequency": 261.63, "confidence": 0.9},
            {"note": "D4", "frequency": 293.66, "confidence": 0.9},
            {"note": "E4", "frequency": 329.63, "confidence": 0.9},
        ]
        
        # Continuity should be high for melodic sequence
        result = analyzer.analyze(pitch_history[-1], 0.005, pitch_history)
        
        self.assertGreater(result["voiced_ratio"], 0.0)

    def test_voiced_ratio_calculates_correctly(self):
        """Test voiced ratio calculation over history."""
        analyzer = VocalAnalyzer(history_size=4)
        
        # Insert some voiced frames
        pitch = {
            "note": "C4",
            "frequency": 261.63,
            "confidence": 0.95
        }
        
        for _ in range(2):
            analyzer.analyze(pitch, 0.005, None)
        
        # Silence frames
        for _ in range(2):
            analyzer.analyze(None, 0.0001, None)
        
        # Final analysis
        result = analyzer.analyze(pitch, 0.005, None)
        
        # Voiced ratio should be 0.5
        self.assertAlmostEqual(result["voiced_ratio"], 0.5, delta=0.2)


class VocalAnalysisSyntheticTests(unittest.TestCase):
    def test_sustained_sine_becomes_singing(self):
        """Test that sustained tone is classified as singing."""
        analyzer = VocalAnalyzer()
        
        sample_rate = 48000
        freq = 440.0
        time = np.arange(2048) / sample_rate
        audio = 0.01 * np.sin(2 * np.pi * freq * time)
        
        from music.pitch import detect_pitch
        pitch = detect_pitch(audio, sample_rate)
        
        result = analyzer.analyze(pitch, 0.01, None)
        
        # Should eventually classify as singing
        self.assertIn(result["state"], [
            VAD_STATE["SUSTAINED singing"],
            VAD_STATE["MELODIC_singing"]
        ])

    def test_loud_broadband_noise_classified_as_background_noise(self):
        rng = np.random.default_rng(42)
        audio = 0.05 * rng.standard_normal(2048)
        rms = float(np.sqrt(np.mean(audio ** 2)))
        analyzer = VocalAnalyzer()
        result = analyzer.analyze(None, rms, None, audio=audio)
        self.assertEqual(result["state"], VAD_STATE["BACKGROUND_NOISE"])

    def test_solo_melodic_contour_becomes_melodic_singing(self):
        analyzer = VocalAnalyzer()
        melody = [
            {"note": "C4", "frequency": 261.63, "confidence": 0.92},
            {"note": "D4", "frequency": 293.66, "confidence": 0.91},
            {"note": "E4", "frequency": 329.63, "confidence": 0.93},
            {"note": "G4", "frequency": 392.00, "confidence": 0.92},
        ]
        result = None
        for frame in melody:
            result = analyzer.analyze(frame, 0.01, None)
        self.assertEqual(result["state"], VAD_STATE["MELODIC_singing"])

    def test_music_brain_plays_stable_tonic_chord_for_speech(self):
        import tempfile
        from pathlib import Path
        from engine.music_brain import MusicBrain
        from music.memory import MusicalMemory

        with tempfile.TemporaryDirectory() as tmp:
            memory = MusicalMemory(Path(tmp) / "mem.db")
            brain = MusicBrain(memory, stable_frames=2, key="C", mode="Major", genre="Pop")
            for _ in range(4):
                result = brain.process(
                    {"note": "E4", "frequency": 329.63, "confidence": 0.68},
                    vocal_state=VAD_STATE["ORDINARY_SPEECH"],
                )
            self.assertIsNotNone(result["chord"])
            self.assertEqual(result["chord"]["label"], "C")
            self.assertFalse(result["stable"])
            memory.close()


if __name__ == "__main__":
    unittest.main()
