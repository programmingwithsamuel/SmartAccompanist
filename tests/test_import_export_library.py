import tempfile
import unittest
import wave
import zipfile
from unittest.mock import patch
from pathlib import Path

import mido
import numpy as np

from music.export import export_midi, export_wav
from music.harmony import build_chord
from music.importers import (
    _import_musicxml,
    estimate_key_from_notes,
    import_midi,
    import_pdf,
    import_wav,
    import_docx,
    import_music,
    learn_chord_transitions,
)
from music.library import MusicLibrary
from music.memory import MusicalMemory


class ImportExportLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_build_supported_chord_qualities(self):
        for quality in ("major", "minor", "diminished", "augmented",
                        "sus2", "sus4", "dominant7", "major7", "minor7",
                        "diminished7", "half-diminished", "add9", "sixth",
                        "ninth", "major9", "minor9"):
            with self.subTest(quality=quality):
                chord = build_chord("C", quality)
                self.assertTrue(chord["frequencies"])
                self.assertEqual(chord["root"], "C")
                self.assertIn(chord["quality"], quality)

    def test_midi_import_extracts_notes_tracks_and_tempo(self):
        midi_path = self.root / "sample.mid"
        midi = mido.MidiFile()
        midi.ticks_per_beat = 480
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name="Lead", time=0))
        track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(120), time=0))
        track.append(mido.Message("note_on", note=60, velocity=80, time=0))
        track.append(mido.Message("note_off", note=60, velocity=0, time=480))
        midi.save(str(midi_path))

        result = import_midi(midi_path)
        self.assertEqual(result["file_format"], "MIDI")
        self.assertEqual(result["tempo"], 120)
        self.assertEqual(len(result["notes"]), 1)
        self.assertEqual(result["notes"][0]["pitch"], 60)
        self.assertAlmostEqual(result["notes"][0]["start"], 0.0)
        self.assertAlmostEqual(result["notes"][0]["duration"], 0.5)
        self.assertEqual(result["instrument_tracks"][0]["name"], "Lead")

    def test_midi_import_converts_tempo_changes_to_note_seconds(self):
        midi_path = self.root / "tempo_map.mid"
        midi = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
        track.append(mido.Message("note_on", note=60, velocity=80, time=0))
        track.append(mido.Message("note_off", note=60, velocity=0, time=480))
        track.append(mido.MetaMessage("set_tempo", tempo=1000000, time=0))
        track.append(mido.Message("note_on", note=62, velocity=80, time=0))
        track.append(mido.Message("note_off", note=62, velocity=0, time=480))
        midi.save(str(midi_path))

        result = import_midi(midi_path)
        self.assertAlmostEqual(result["notes"][0]["duration"], 0.5)
        self.assertAlmostEqual(result["notes"][1]["start"], 0.5)
        self.assertAlmostEqual(result["notes"][1]["duration"], 1.0)

    def test_wav_import_reports_duration_and_estimated_tempo(self):
        wav_path = self.root / "tone.wav"
        rate = 8000
        samples = (np.sin(2 * np.pi * 440 * np.arange(rate) / rate) * 8000).astype("<i2")
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(samples.tobytes())

        result = import_wav(wav_path)
        self.assertEqual(result["file_format"], "WAV")
        self.assertAlmostEqual(result["duration"], 1.0, places=2)
        self.assertEqual(result["confidence"], 0.7)

    def test_pdf_import_reports_local_omr_requirement(self):
        with patch.dict("os.environ", {}, clear=True), patch(
            "music.importers.shutil.which", return_value=None
        ):
            result = import_pdf(self.root / "score.pdf")
        self.assertEqual(result["learning_status"], "blocked")
        self.assertEqual(result["analysis_status"], "limited")
        self.assertIn("Audiveris", result["limitation"])
        library = MusicLibrary(self.root / "library.db")
        library.add("score", self.root / "score.pdf", "PDF", result)
        self.assertEqual(library.list_entries()[0]["analysis_status"], "limited")
        library.close()

    def test_musicxml_score_becomes_pdf_melody_for_training(self):
        score_path = self.root / "score.musicxml"
        notes = []
        pitches = (("C", 4), ("D", 4), ("E", 4), ("F", 4),
                   ("G", 4), ("A", 4), ("B", 4), ("C", 5))
        for step, octave in pitches:
            notes.append(
                f"<note><pitch><step>{step}</step><octave>{octave}</octave>"
                "</pitch><duration>1</duration><type>quarter</type></note>"
            )
        score_path.write_text(
            "<score-partwise><part-list><score-part id='P1'><part-name>Lead</part-name>"
            "</score-part></part-list><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions><key><fifths>0</fifths><mode>major</mode>"
            "</key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
            + "".join(notes)
            + "</measure></part></score-partwise>",
            encoding="utf-8",
        )

        result = _import_musicxml(score_path, self.root / "score.pdf")
        self.assertEqual(result["file_format"], "PDF")
        self.assertEqual(result["key"], "C")
        self.assertEqual(result["time_signature"], "4/4")
        self.assertEqual(len(result["notes"]), 8)
        self.assertEqual(len(result["melody"]), 8)
        self.assertEqual(result["melody"][0]["pitch"], 60)
        self.assertAlmostEqual(result["melody"][-1]["start"], 3.5)

    def test_musicxml_harmony_symbols_are_preserved_as_source_chords(self):
        score_path = self.root / "harmony.musicxml"
        score_path.write_text(
            "<score-partwise><part-list><score-part id='P1'><part-name>Keys</part-name>"
            "</score-part></part-list><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions><time><beats>4</beats>"
            "<beat-type>4</beat-type></time></attributes>"
            "<harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>"
            "<note><pitch><step>C</step><octave>4</octave></pitch>"
            "<duration>4</duration></note></measure></part></score-partwise>",
            encoding="utf-8",
        )
        result = _import_musicxml(score_path, self.root / "harmony.pdf")
        self.assertEqual(len(result["chords"]), 1)
        self.assertEqual(result["chords"][0]["chord"], "C")
        self.assertEqual(result["chords"][0]["source"], "musicxml-harmony")
        self.assertGreaterEqual(result["chords"][0]["confidence"], 0.9)

    def test_compressed_musicxml_score_is_supported(self):
        score_path = self.root / "score.mxl"
        with zipfile.ZipFile(score_path, "w") as archive:
            archive.writestr(
                "META-INF/container.xml",
                "<container><rootfiles><rootfile full-path='score.xml'/>"
                "</rootfiles></container>",
            )
            archive.writestr(
                "score.xml",
                "<score-partwise><part id='P1'><measure number='1'>"
                "<attributes><divisions>1</divisions></attributes>"
                "<note><pitch><step>C</step><octave>4</octave></pitch>"
                "<duration>1</duration></note></measure></part></score-partwise>",
            )
        result = _import_musicxml(score_path, self.root / "score.pdf")
        self.assertEqual(len(result["notes"]), 1)
        self.assertEqual(result["notes"][0]["pitch"], 60)

    def test_docx_extracts_lyrics_sections_and_chord_lines(self):
        docx_path = self.root / "hymn.docx"
        with zipfile.ZipFile(docx_path, "w") as archive:
            archive.writestr(
                "word/document.xml",
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:body>
                  <w:p><w:r><w:t>Verse 1</w:t></w:r></w:p>
                  <w:p><w:r><w:t>C G Am F</w:t></w:r></w:p>
                  <w:p><w:r><w:t>Amazing grace how sweet the sound</w:t></w:r></w:p>
                </w:body></w:document>""",
            )

        result = import_docx(docx_path)
        self.assertEqual(result["file_format"], "DOCX")
        self.assertEqual(len(result["sections"]), 1)
        self.assertEqual(result["sections"][0]["name"], "Verse 1")
        self.assertEqual(len(result["lyrics"]), 2)
        self.assertEqual(result["lyrics"][0]["chords"], ["C", "G", "Am", "F"])
        self.assertEqual(result["melody"], [])

    def test_direct_musicxml_dispatch_has_musicxml_format(self):
        score_path = self.root / "direct.musicxml"
        score_path.write_text(
            "<score-partwise><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions></attributes>"
            "<note><pitch><step>D</step><octave>4</octave></pitch>"
            "<duration>1</duration></note></measure></part></score-partwise>",
            encoding="utf-8",
        )
        result = import_music(score_path)
        self.assertEqual(result["file_format"], "MusicXML")
        self.assertEqual(result["notes"][0]["pitch"], 62)

    def test_library_saves_and_retrieves_representations(self):
        library = MusicLibrary(self.root / "library.db")
        entry_id = library.add(
            "Test Song", self.root / "test.wav", "WAV",
            {"duration": 10.0, "tempo": 100.0, "confidence": 0.8},
        )
        entries = library.list_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Test Song")
        stored = library.get(entry_id)
        self.assertEqual(stored["representation"]["tempo"], 100.0)

        library.save_corrections(entry_id, {"chords": ["C", "G"]})
        stored = library.get(entry_id)
        self.assertEqual(stored["corrections"]["chords"], ["C", "G"])
        library.close()

    def test_wav_and_midi_export_create_files(self):
        wav_path = self.root / "export.wav"
        midi_path = self.root / "export.mid"
        export_wav(wav_path, np.zeros(8000, dtype=np.float32), sample_rate=8000)
        export_midi(
            midi_path,
            [{"start": 0.0, "duration": 0.5, "notes": [60, 64, 67]}],
            bpm=120,
        )
        self.assertGreater(wav_path.stat().st_size, 40)
        self.assertGreater(midi_path.stat().st_size, 10)

    def test_key_estimation_and_chord_transition_learning_from_import(self):
        g_major_notes = [
            {"pitch": p, "duration": 0.5}
            for p in (67, 69, 71, 72, 74, 76, 78, 79, 67, 71, 74)
        ]
        key, mode = estimate_key_from_notes(g_major_notes)
        self.assertEqual((key, mode), ("G", "Major"))

        memory = MusicalMemory(self.root / "mem.db")
        learned = learn_chord_transitions(
            memory,
            {
                "key": "G",
                "mode": "Major",
                "chords": [
                    {"chord": "G"},
                    {"chord": "D"},
                    {"chord": "Em"},
                    {"chord": "C"},
                ],
            },
        )
        self.assertEqual(learned, 3)
        self.assertEqual(memory.chord_transition_counts("G", "Major", "Auto", "G").get("D"), 1)
        memory.close()

    def test_musicxml_slash_bass_and_fallback_chord_inference(self):
        slash_path = self.root / "slash.musicxml"
        slash_path.write_text(
            "<score-partwise><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions></attributes>"
            "<harmony><root><root-step>G</root-step></root><kind>major</kind>"
            "<bass><bass-step>B</bass-step></bass></harmony>"
            "<note><pitch><step>G</step><octave>4</octave></pitch><duration>4</duration></note>"
            "</measure></part></score-partwise>",
            encoding="utf-8",
        )
        slash_rep = _import_musicxml(slash_path, self.root / "slash.pdf")
        self.assertEqual(slash_rep["chords"][0]["chord"], "G/B")
        self.assertAlmostEqual(slash_rep["chords"][0]["duration"], 2.0)

        triad_path = self.root / "triad.musicxml"
        triad_path.write_text(
            "<score-partwise><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions></attributes>"
            "<note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>"
            "<note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration></note>"
            "<note><chord/><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration></note>"
            "</measure></part></score-partwise>",
            encoding="utf-8",
        )
        inferred_rep = _import_musicxml(triad_path, self.root / "triad.pdf")
        self.assertTrue(inferred_rep["chords"])
        self.assertEqual(inferred_rep["chords"][0]["chord"], "C")
        self.assertEqual(inferred_rep["key"], "C")


if __name__ == "__main__":
    unittest.main()
