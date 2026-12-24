import tempfile
import unittest
from pathlib import Path

import mido
from engine.music_brain import MusicBrain
from engine.song_recognizer import SongRecognizer
from music.harmony import parse_chord_label
from music.importers import import_midi
from music.library import MusicLibrary
from music.melody_fingerprint import LiveMelodyCapture, MelodyFingerprinter
from music.memory import MusicalMemory


class SongRecognitionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.library = MusicLibrary(self.root / "library.db")
        self.fingerprinter = MelodyFingerprinter(self.root / "library.db")
        self.recognizer = SongRecognizer(self.root / "library.db")

    def tearDown(self):
        self.recognizer.close()
        self.fingerprinter.close()
        self.library.close()
        self.temp_dir.cleanup()

    @staticmethod
    def melody():
        pitches = [60, 62, 64, 67, 65, 64, 62, 60]
        durations = [0.5, 0.25, 0.25, 0.5, 0.5, 0.25, 0.25, 1.0]
        notes = []
        time = 0.0
        for pitch, duration in zip(pitches, durations):
            notes.append({"pitch": pitch, "start": time, "duration": duration})
            time += duration
        return notes

    def add_song(self, title, notes):
        song_id = self.library.add(
            title, file_format="MIDI",
            representation={"melody": notes, "confidence": 1.0},
        )
        self.fingerprinter.fingerprint_song(song_id, notes)
        self.recognizer.refresh_index()
        return song_id

    def test_imported_melody_recognizes_transposition_and_tempo_change(self):
        expected = self.melody()
        song_id = self.add_song("Test Tune", expected)
        live = [
            {
                "pitch": note["pitch"] + 5,
                "start": note["start"] * 0.65,
                "duration": note["duration"] * 0.65,
            }
            for note in expected
        ]

        matches = self.recognizer.recognize(live)
        self.assertTrue(matches)
        self.assertEqual(matches[0]["song_id"], song_id)
        self.assertEqual(matches[0]["title"], "Test Tune")
        self.assertGreaterEqual(
            matches[0]["confidence"], self.recognizer.MIN_MATCH_CONFIDENCE
        )

    def test_midi_import_to_fingerprint_to_local_recognition(self):
        midi_path = self.root / "recognizable.mid"
        midi = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name="Lead Melody", time=0))
        track.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
        for pitch in [60, 62, 64, 67, 65, 64, 62, 60]:
            track.append(mido.Message("note_on", note=pitch, velocity=80, time=0))
            track.append(mido.Message("note_off", note=pitch, velocity=0, time=240))
            track.append(mido.Message("note_on", note=pitch, velocity=0, time=240))
        midi.save(str(midi_path))

        representation = import_midi(midi_path)
        self.assertEqual(len(representation["melody"]), 8)
        self.assertGreater(representation["melody"][1]["start"], 0.0)
        song_id = self.library.add(
            representation["title"], midi_path, "MIDI", representation
        )
        self.assertGreater(
            self.fingerprinter.fingerprint_song(song_id, representation["melody"]), 0
        )
        self.recognizer.refresh_index()

        matches = self.recognizer.recognize(representation["melody"])
        self.assertEqual(matches[0]["song_id"], song_id)
        self.assertEqual(matches[0]["title"], "recognizable")

    def test_short_or_unrelated_melody_does_not_create_confident_match(self):
        expected = self.melody()
        self.add_song("Test Tune", expected)
        self.assertEqual(self.recognizer.recognize(expected[:7]), [])

        unrelated = [
            {"pitch": pitch, "duration": 0.3}
            for pitch in [60, 67, 61, 70, 59, 72, 58, 74]
        ]
        self.assertEqual(self.recognizer.recognize(unrelated), [])

    def test_live_capture_tracks_note_onsets_and_phrase_breaks(self):
        capture = LiveMelodyCapture(max_notes=16)
        capture.add_note({"note": "C4", "frequency": 261.6, "confidence": 0.9}, 1.0)
        capture.add_note({"note": "C4", "frequency": 261.6, "confidence": 0.9}, 1.5)
        capture.add_note({"note": "D4", "frequency": 293.7, "confidence": 0.9}, 2.0)
        capture.break_phrase(2.5)
        capture.add_note({"note": "D4", "frequency": 293.7, "confidence": 0.9}, 3.0)

        sequence = capture.get_sequence(min_notes=3)
        self.assertEqual([note["pitch"] for note in sequence], [60, 62, 62])
        self.assertEqual(sequence[0]["start"], 1.0)
        self.assertAlmostEqual(sequence[0]["duration"], 1.0)
        self.assertEqual(capture.event_count, 3)

    def test_fingerprinting_replaces_stale_rows_when_song_changes(self):
        notes = self.melody()
        song_id = self.library.add("Replaceable", file_format="MIDI")
        initial_count = self.fingerprinter.fingerprint_song(song_id, notes)
        self.assertGreater(initial_count, 0)

        short_count = self.fingerprinter.fingerprint_song(song_id, notes[:4])
        self.assertEqual(short_count, 0)
        self.assertEqual(self.fingerprinter.get_song_fingerprint_count(song_id), 0)

    def test_chord_parser_rejects_unknown_suffixes(self):
        self.assertIsNone(parse_chord_label("C-not-a-chord"))
        self.assertEqual(parse_chord_label("Am7")["quality"], "minor7")

    def test_known_song_position_loops_at_end(self):
        memory = MusicalMemory(self.root / "memory.db")
        try:
            brain = MusicBrain(memory)
            loaded = brain.load_song({
                "title": "Looping tune",
                "duration": 4.0,
                "loop": True,
                "chords": [{"time": 0.0, "duration": 4.0, "chord": "C"}],
            })
            self.assertTrue(loaded)
            brain.update_song_position(5.0)
            self.assertAlmostEqual(brain.song_position, 1.0)
            brain.song_loop = False
            brain.update_song_position(5.0)
            self.assertAlmostEqual(brain.song_position, 4.0)
        finally:
            memory.close()

    def test_music_brain_known_song_requires_a_chord_timeline(self):
        memory = MusicalMemory(self.root / "memory.db")
        try:
            brain = MusicBrain(memory)
            self.assertFalse(brain.load_song({"title": "No chords", "chords": []}))
            self.assertTrue(brain.load_song({
                "title": "Known tune",
                "key": "C",
                "mode": "Major",
                "chords": [{"time": 0.0, "duration": 2.0, "chord": "C"}],
            }))
            result = brain.process({
                "note": "C4", "frequency": 261.63, "confidence": 0.9,
            })
            self.assertEqual(result["mode"], MusicBrain.MODE_KNOWN_SONG)
            self.assertEqual(result["chord"]["label"], "C")
        finally:
            memory.close()


if __name__ == "__main__":
    unittest.main()
