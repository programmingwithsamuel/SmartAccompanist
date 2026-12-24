import tempfile
import unittest
from pathlib import Path

from engine.music_brain import MusicBrain
from music.harmony import chord_candidates_for_note
from music.memory import MusicalMemory
from music.progression_model import MarkovProgressionModel


class ProgressionModelTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory = MusicalMemory(Path(self.temp_dir.name) / "memory.db")

    def tearDown(self):
        self.memory.close()
        self.temp_dir.cleanup()

    def test_learned_transition_ranks_compatible_chord_first(self):
        model = MarkovProgressionModel(self.memory)
        candidates = chord_candidates_for_note("E4", "C", "Major", "Pop")
        self.assertEqual(candidates[0]["label"], "Em")

        model.observe("C", "Am", "C", "Major", "Pop")
        selected = model.choose(candidates, "C", "C", "Major", "Pop")
        self.assertEqual(selected["label"], "Am")

    def test_music_brain_holds_harmony_and_changes_after_sustained_evidence(self):
        self.memory.remember_chord_transition(
            "C", "Major", "Pop", "C", "Dm"
        )
        brain = MusicBrain(self.memory, key="C", mode="Major", genre="Pop")

        def pitch(note, frequency):
            return {"note": note, "frequency": frequency, "confidence": 0.9}

        brain.process(pitch("C4", 261.63))
        first_chord = brain.process(pitch("C4", 261.63))["chord"]
        self.assertEqual(first_chord["label"], "C")

        brain.process(pitch("E4", 329.63))
        brain.process(pitch("E4", 329.63))
        self.assertEqual(brain.last_result["chord"]["label"], "C")

        for _ in range(brain.chord_change_frames):
            result = brain.process(pitch("D4", 293.66))
        self.assertEqual(result["chord"]["label"], "C")
        result = brain.process(pitch("D4", 293.66))
        self.assertEqual(result["chord"]["label"], "Dm")
        self.assertEqual(
            self.memory.chord_transition_counts("C", "Major", "Pop", "C")["Dm"],
            2,
        )

    def test_short_silence_sustains_current_harmony(self):
        brain = MusicBrain(self.memory, key="C", mode="Major", genre="Pop")
        note = {"note": "C4", "frequency": 261.63, "confidence": 0.9}
        brain.process(note)
        brain.process(note)

        for _ in range(brain.silence_release_frames - 1):
            result = brain.process(None)
            self.assertEqual(result["chord"]["label"], "C")
        result = brain.process(None)
        self.assertIsNone(result["chord"])

if __name__ == "__main__":
    unittest.main()
